# -*- coding:utf-8 -*-
"""伤害延后结算账本（象兵口径，2026-11-24）。

- 记账：持有者受到伤害时，最终减伤序列里的延后条目（特殊状态原语
  ``damage_deferral``）走到自己所在的位置，按**当时的伤害值**拆出 ``rate``
  交 :func:`record_deferred_damage`。拆出量在那一刻定格：排在它后面的最终
  减伤条目只作用于即时结算的剩余部分，不再削减延后部分。
- 结算：持有者随后 N 次行动开始时各结算一期（:func:`settle_deferred_damage`，
  由框架在行动开始阶段调用）。每期结算量 = ceil(记账额 × 结算系数 ÷ N)，
  结算系数 = 1 − reduction − 蛮族加成（统领为蛮族时，部队每多 1 名蛮族武将
  加一次；按阵容计，阵亡仍算）。
- 结算走“非伤害扣兵”通道（100% 进伤兵池），不走伤害管线、不计算任何其他
  增减伤，也不发布 DAMAGE_DEALT（不触发“受到伤害时”类效果）。
- 持有者阵亡或战斗结束时，未结算的部分作废（致死的那次伤害不记账、
  不打印记账行；扣兵致死时账本随即清空）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from sgs_v2.battle_core.events import EventType

# 延后账本：{持有者 unit_id: [DeferredEntry, ...]}。
LEDGER_KEY = "arena_deferred_damage"
# 蛮族武将的 unit_id 集合（builder 按“蛮族”标签写入）。
BARBARIANS_KEY = "arena_general_barbarians"
# 已记账、等该次伤害的 DAMAGE_DEALT 事件落地后再打印的战报备注。
PENDING_NOTES_KEY = "arena_deferred_damage_notes"

DEFAULT_INSTALLMENTS = 3
DEFAULT_LABEL = "象兵"


@dataclass
class DeferredEntry:
    """一条延后记账：折算后的每期结算量与剩余期数。"""

    amount: int
    per_installment: int
    installments_left: int
    installments: int
    label: str
    source_skill_id: str | None = None
    source_skill_slot: Any = None
    captured_round: int = 0


def settlement_coefficient(context, holder, instance, effect) -> Fraction:
    """延后伤害的结算系数（精确分数）。

    ``1 − reduction``；统领（施加该状态的单位，即兵种战法携带者）为蛮族时，
    部队里每多 1 名蛮族武将再减 ``barbarian_bonus``（按阵容计，阵亡仍算）。
    """

    coefficient = 1 - Fraction(str(float(effect.reduction or 0.0)))
    bonus = Fraction(str(float(effect.barbarian_bonus or 0.0)))
    if bonus > 0:
        barbarians = context.metadata.get(BARBARIANS_KEY) or frozenset()
        carrier_id = instance.source_id
        if carrier_id in barbarians:
            extra = sum(
                1
                for unit in context.units.values()
                if unit.team_id == holder.team_id
                and unit.unit_id in barbarians
                and unit.unit_id != carrier_id
            )
            coefficient -= bonus * extra
    return max(Fraction(0), coefficient)


def record_deferred_damage(context, instance, effect, amount: float) -> int:
    """把最终减伤阶段拆出的延后伤害记入持有者账本，返回记账额（0 = 未记账）。"""

    if amount <= 0.0:
        return 0
    holder = context.units.get(instance.owner_id)
    if holder is None:
        return 0
    recorded = math.ceil(amount)
    installments = max(1, int(effect.installments or DEFAULT_INSTALLMENTS))
    coefficient = settlement_coefficient(context, holder, instance, effect)
    per_installment = math.ceil(recorded * coefficient / installments)
    entry = DeferredEntry(
        amount=recorded,
        per_installment=per_installment,
        installments_left=installments,
        installments=installments,
        label=effect.report_note or DEFAULT_LABEL,
        source_skill_id=instance.source_skill_id,
        source_skill_slot=instance.source_skill_slot,
        captured_round=int(context.current_round or 0),
    )
    ledger = context.metadata.setdefault(LEDGER_KEY, {})
    ledger.setdefault(holder.unit_id, []).append(entry)
    # 战报备注等这次伤害的 DAMAGE_DEALT 事件落地后再打印（见 flush_capture_notes），
    # 保证战报里“伤害行”在“延后记账行”之前。
    context.metadata.setdefault(PENDING_NOTES_KEY, {}).setdefault(
        holder.unit_id, []
    ).append(entry)
    return recorded


def pending_total(context, unit_id: str) -> int:
    """该单位账本里尚未结算的伤害总量（供战报显示）。"""

    return sum(
        entry.per_installment * entry.installments_left
        for entry in (context.metadata.get(LEDGER_KEY) or {}).get(unit_id, ())
    )


def drop_ledger(context, unit_id: str) -> None:
    """持有者阵亡：未结算的延后伤害作废（账本与未打印的记账战报行一并清掉）。"""

    ledger = context.metadata.get(LEDGER_KEY)
    if ledger:
        ledger.pop(unit_id, None)
    pending = context.metadata.get(PENDING_NOTES_KEY)
    if pending:
        pending.pop(unit_id, None)


def flush_capture_notes(context, target_id: str) -> None:
    """某单位受到的这次伤害已落地：打印它本次的延后记账战报行。

    这次伤害直接打死持有者时，延后部分随之作废，不打印记账行。
    """

    pending = (context.metadata.get(PENDING_NOTES_KEY) or {}).pop(target_id, None)
    if not pending:
        return
    unit = context.units.get(target_id)
    if unit is not None and not unit.is_alive:
        drop_ledger(context, target_id)
        return
    name = str(getattr(unit, "name", "") or "")
    for entry in pending:
        message = (
            f"{name} 的{entry.label}将 {entry.amount} 点伤害延后结算"
            f"（分 {entry.installments} 期，每期 {entry.per_installment} 点，"
            f"待结算 {pending_total(context, target_id)} 点）"
        )
        context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=target_id,
            target_id=target_id,
            payload={"message": message},
        )


def settle_deferred_damage(context, systems, actor) -> int:
    """持有者行动开始时结算一期延后伤害，返回本次实际扣除的兵力。

    走“非伤害扣兵”通道（与伤害分担 / 分散同一条：100% 进伤兵池）；持有者
    已阵亡则账本作废。
    """

    ledger = context.metadata.get(LEDGER_KEY) or {}
    entries = ledger.get(actor.unit_id)
    if not entries:
        return 0
    total_loss = 0
    kept: list[DeferredEntry] = []
    for entry in entries:
        loss = apply_non_damage_loss(
            context, systems, actor, entry.per_installment,
            source_skill_id=entry.source_skill_id,
            defeat_source=entry.label,
        )
        total_loss += loss
        entry.installments_left -= 1
        name = str(getattr(actor, "name", "") or "")
        if actor.is_alive:
            left = pending_total(context, actor.unit_id)
            tail = f"（剩余 {left} 点待结算）" if left > 0 else "（已全部结算）"
        else:
            # 这一期扣兵打死了持有者：其余未结算部分作废。
            tail = "（持有者阵亡，未结算部分作废）"
        context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=actor.unit_id,
            target_id=actor.unit_id,
            payload={
                "message": (
                    f"{name} 的{entry.label}延后伤害结算，损失 {loss} 点兵力" + tail
                )
            },
        )
        if not actor.is_alive:
            break
        if entry.installments_left > 0:
            kept.append(entry)
    if kept and actor.is_alive:
        ledger[actor.unit_id] = kept
    else:
        drop_ledger(context, actor.unit_id)
    return total_loss


def apply_non_damage_loss(
    context,
    systems,
    unit,
    amount: int,
    *,
    source_skill_id: str | None = None,
    defeat_source: str | None = None,
) -> int:
    """非伤害扣兵：不经伤害管线直接移除兵力（100% 进伤兵池）。

    扣兵导致阵亡时走引擎的阵亡清理（移除状态；主将阵亡由后续屏障的终局
    检查判定）。返回实际扣除的兵力。
    """

    if amount <= 0 or not unit.is_alive:
        return 0
    troops_before = unit.troops
    was_alive = unit.is_alive
    troop_system = getattr(systems, "troop_system", None)
    if troop_system is None:
        return 0
    troop_system.apply_direct_loss(unit, int(amount))
    actual = troops_before - unit.troops
    if was_alive and not unit.is_alive:
        defeat_cleanup = getattr(systems, "defeat_cleanup_port", None)
        if defeat_cleanup is not None:
            defeat_cleanup.commit_defeat(
                context,
                defeated_unit_id=unit.unit_id,
                defeat_source_ref=defeat_source or source_skill_id or "NON_DAMAGE_LOSS",
            )
        # 扣兵致死：该单位自己账上的延后伤害作废。
        ledger = context.metadata.get(LEDGER_KEY)
        if ledger:
            ledger.pop(unit.unit_id, None)
    return actual

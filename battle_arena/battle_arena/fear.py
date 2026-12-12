# -*- coding: utf-8 -*-
"""恐惧（fear，v4.92）：压制持有者一切「初始概率 < 1.0」的主动效果。

口径（2026-12-07 用户确认）：
- 判据读**声明/初始概率**，不计 bonus 与发动率增减（锦囊妙计、竭力佐谋类
  加成不改变判定：初始 35% 被加成后仍被压；初始 1.0 被降率后不受影响）；
- 覆盖三层：主动/突击战法整体（含准备）、触发器级 chance、动作级 chance；
- 生效概率（FearStateParams.probability）：持有者每次尝试发动概率性效果时
  掷骰，成功 → 阻止该次效果（其自带骰不掷）；无恐惧实例时零随机消耗。

战报：阻止成功时出 BATTLE_NOTE「因为{持有者}的恐惧效果，{战法}无法发动」
（与伪报/威慑句式族一致；主动/突击侧由 cast 记录 DENIED_FEAR 行呈现）。
"""
from __future__ import annotations

from sgs_v2.battle_core.events import EventType

from .special_states import FearStateParams  # noqa: F401  (re-export)

FEAR_STATE_ID = "fear"


def fear_blocks(context, systems, owner_id: str) -> bool:
    """持有者处于恐惧时掷生效骰；True=阻止本次概率性效果。

    无恐惧实例时不掷任何骰（保证未含恐惧的对局随机流与旧版一致）。
    多实例取第一个有效实例（单恐惧来源即满足；不做叠乘）。
    """

    policy = getattr(systems, "state_effectiveness_policy", None)
    if policy is not None:
        instances = policy.effective_instances(
            context, owner_id, FEAR_STATE_ID
        )
    else:
        instances = sorted(
            context.states.find(owner_id=owner_id, state_id=FEAR_STATE_ID),
            key=lambda item: item.application_sequence,
        )
    if not instances:
        return False
    params = instances[0].runtime_params
    probability = getattr(params, "probability", None)
    if probability is None or probability <= 0.0:
        return False
    return bool(context.random.chance(float(probability)))


def fear_block_note(context, owner_id: str, skill_name: str) -> None:
    """阻止成功的战报提示（同一持有者×战法×回合只提示一次）。"""

    owner = context.units.get(owner_id)
    owner_name = str(getattr(owner, "name", "") or owner_id)
    seen = context.metadata.setdefault("arena_fear_notes", set())
    dedup_key = (owner_id, skill_name, context.current_round)
    if dedup_key in seen:
        return
    seen.add(dedup_key)
    context.event_bus.publish(
        event_type=EventType.BATTLE_NOTE,
        phase=context.current_phase,
        round_no=context.current_round,
        actor_id=owner_id,
        target_id=owner_id,
        payload={
            "message": (
                f"因为{owner_name}的恐惧效果，{skill_name}无法发动"
            )
        },
    )


__all__ = [
    "FEAR_STATE_ID",
    "FearStateParams",
    "fear_blocks",
    "fear_block_note",
]

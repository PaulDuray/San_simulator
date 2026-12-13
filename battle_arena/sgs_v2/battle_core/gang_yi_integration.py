# -*- coding:utf-8 -*-
"""刚毅（gang_yi）状态集成：概率免疫敌军负面状态 + 施加时净化已有负面。

语义口径（2026-11-15 用户确认）：

- 拦截：持有有效刚毅时，敌军来源负面状态的**准入阶段**按 ``block_chance``
  掷骰（每次施加判定一次）：成功 → 此次施加失败；失败 → 施加成功，
  且该负面状态后续生效不再判定（拦截只发生在准入，DOT tick 等生效路径
  天然不经过准入）。
- 净化：刚毅被施加（含刷新）时，对持有者**已有的敌军来源负面状态**逐个
  按同一概率掷骰：成功 → 移除（STATE_REMOVED，reason=GANG_YI_PURGE）；
  失败 → 保留且照常生效。**捕获不可被刚毅净化**（拦截新施加不受影响）。
- 负面范围：控制（含伪报/捕获）+ 威慑 + 持续伤害及其预备形态 + 遇袭
  + 铁索连环 + 虎嗔/掠阵/枪舞标记/长焰 + 受伤提升/造成伤害降低类 arena
  状态 + ``runtime_attribute_bonus`` 负值实例。
- 敌军限定：仅来源为敌军的负面被拦截/净化；``source_id`` 缺失的引擎
  内部施加不参与判定。
- 伪报兼容：刚毅实例若来自指挥/被动战法，被伪报压制后
  ``effective_instances`` 不再返回它，拦截与净化随之自动失效。
- 洞察复用同一净化（范围=控制白名单、概率=100%），持有期压制机制废除
  （见 insight_integration）。
"""

from __future__ import annotations

from dataclasses import dataclass

from .official_state_catalog import OfficialStateId
from .state_application import (
    AdmissionDecision,
    AdmissionStatus,
    StateCandidate,
)
from .state_runtime_params import StateRuntimeParams


GANG_YI_STATE_ID = "gang_yi"
GANG_YI_ADMISSION_RULE_ID = "GA_YI_NEGATIVE_ADMISSION_ROLL"
GANG_YI_PURGE_REMOVAL_REASON = "GANG_YI_PURGE"
INSIGHT_PURGE_REMOVAL_REASON = "INSIGHT_PURGE"

# 净化豁免：捕获不可被驱散/净化（用户口径），刚毅净化跳过；
# 拦截其新施加不受影响。
PURGE_IMMUNE_STATE_IDS: frozenset[str] = frozenset({"capture"})

ATTRIBUTE_BONUS_STATE_ID = "runtime_attribute_bonus"

# 刚毅的负面状态范围（静态 id 部分）。控制 9 态复用洞察白名单。
GANG_YI_NEGATIVE_STATE_IDS: frozenset[str] = frozenset(
    {
        # 控制（洞察 9 态白名单 + 伪报/捕获）
        OfficialStateId.SILENCE.value,
        OfficialStateId.DISARM.value,
        OfficialStateId.CONFUSION.value,
        OfficialStateId.WEAKNESS.value,
        OfficialStateId.HEALING_BAN.value,
        OfficialStateId.TAUNT.value,
        OfficialStateId.PROVOKE.value,
        OfficialStateId.EQUIPMENT_DISABLE.value,
        OfficialStateId.STUN.value,
        OfficialStateId.FALSE_REPORT.value,
        OfficialStateId.CAPTURE.value,
        # 特殊减益
        OfficialStateId.INTIMIDATION.value,
        OfficialStateId.AMBUSH.value,
        # v4.97 本地补丁：恐惧（框架 v4.92 状态，2026-12-13 用户口径——
        # 恐惧属控制/负面，刚毅一并拦截与净化）。
        OfficialStateId.FEAR.value,
        # 持续伤害及预备形态
        OfficialStateId.BURN.value,
        OfficialStateId.FLOOD.value,
        OfficialStateId.POISON.value,
        OfficialStateId.ROUT.value,
        OfficialStateId.SANDSTORM.value,
        OfficialStateId.REBELLION.value,
        "burn_prepared",
        "flood_prepared",
        "poison_prepared",
        "rout_prepared",
        "sandstorm_prepared",
        "rebellion_prepared",
        # 其余负面标记/状态
        OfficialStateId.CHAIN_LINK.value,
        "hu_chen",
        "lve_zhen",
        "chang_yan",
        "qiang_wu_mark",
        # 受伤提升 / 造成伤害降低类 arena 状态（对持有者恒为负面）
        "arena_incoming_up",
        "arena_final_incoming_up",
        "arena_outgoing_down",
        "arena_final_down",
    }
)


@dataclass(frozen=True, slots=True)
class GangYiStateParams(StateRuntimeParams):
    """刚毅参数：拦截与净化共用概率（施加时由框架冻结智力缩放）。"""

    block_chance: float

    def __post_init__(self) -> None:
        if isinstance(self.block_chance, bool) or not isinstance(
            self.block_chance, (int, float)
        ):
            raise TypeError("block_chance must be an int or float")
        value = float(self.block_chance)
        if value < 0.0 or value > 1.0:
            raise ValueError("block_chance must be in [0, 1]")
        object.__setattr__(self, "block_chance", value)


def _negative_amount(params) -> bool:
    amount = getattr(params, "amount", None)
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        return False
    return amount < 0


def candidate_is_negative(context, candidate: StateCandidate) -> bool:
    """刚毅口径：候选是否为负面状态（属性修饰按符号判定）。"""

    del context
    if candidate.state_id == ATTRIBUTE_BONUS_STATE_ID:
        return _negative_amount(candidate.runtime_params_candidate)
    return candidate.state_id in GANG_YI_NEGATIVE_STATE_IDS


def instance_is_negative_in_scope(context, instance, scope_ids) -> bool:
    """净化口径：实例是否在给定负面范围内。

    ``scope_ids=None`` 时使用刚毅完整负面集合；``runtime_attribute_bonus``
    仅负值实例算负面（正值为增益，不属于任何范围）。
    """

    del context
    if instance.state_id == ATTRIBUTE_BONUS_STATE_ID:
        return scope_ids is None and _negative_amount(instance.runtime_params)
    if scope_ids is not None:
        return instance.state_id in scope_ids
    return instance.state_id in GANG_YI_NEGATIVE_STATE_IDS


def _is_enemy_source(context, owner_id: str, source_id: str | None) -> bool:
    if not source_id:
        return False
    owner = context.units.get(owner_id)
    source = context.units.get(source_id)
    if owner is None or source is None:
        return False
    return source.team_id != owner.team_id


def gang_yi_blocks_application(
    context,
    state_effectiveness_policy,
    owner_id: str,
    state_id: str,
    source_id: str | None,
    runtime_params=None,
):
    """刚毅拦截判定：返回拦截成立的刚毅实例，否则 None。

    供两条路径共用：lifecycle.apply 直连路径（框架/引擎主要施加路径）
    与 state_application_coordinator 准入路径（状态转移等）。
    ``runtime_params``：调用方已持有的候选参数（可选；未提供时按
    state_id 静态清单判定，属性修饰类负面在此路径跳过——直连路径总是
    携带 runtime_params）。
    """

    if state_id == ATTRIBUTE_BONUS_STATE_ID:
        if runtime_params is None or not _negative_amount(runtime_params):
            return None
    elif state_id not in GANG_YI_NEGATIVE_STATE_IDS:
        return None
    if not _is_enemy_source(context, owner_id, source_id):
        return None
    effective = state_effectiveness_policy.effective_instances(
        context, owner_id, GANG_YI_STATE_ID
    )
    if not effective:
        return None
    holder = effective[0]
    chance = getattr(holder.runtime_params, "block_chance", None)
    if chance is None:
        return None
    if chance >= 1.0 or context.random.chance(chance):
        return holder
    # 判定失败：正常施加；该负面后续生效不再判定（无标记需要）。
    return None


def insight_blocks_application(
    context,
    state_effectiveness_policy,
    owner_id: str,
    state_id: str,
):
    """洞察拦截判定：控制白名单内、持有有效洞察 → 100% 拦截。"""

    from .insight_integration import INSIGHT_PROTECTED_STATE_IDS

    if state_id not in INSIGHT_PROTECTED_STATE_IDS:
        return None
    effective = state_effectiveness_policy.effective_instances(
        context, owner_id, OfficialStateId.INSIGHT.value
    )
    if not effective:
        return None
    return effective[0]


# 施加组判定缓存：{(持有者, 标签, 批次): (拦截者实例或 None, 原因或 None)}。
# 生命周期 = 一次施加动作的执行期间：框架在动作开始时开新批次（新批次号
# 天然不会命中旧缓存），缓存随动作结束由框架清理（见 battle_arena/
# action_executor 的 admission scope）。
ADMISSION_VERDICTS_KEY = "arena_admission_group_verdicts"


def admission_verdict(
    context,
    state_effectiveness_policy,
    *,
    owner_id: str,
    state_id: str,
    source_id: str | None,
    runtime_params,
    admission_group: str | None = None,
    admission_batch: int | None = None,
):
    """施加组（2026-11-26）的准入判定入口：同组同批次只判定一次。

    返回 ``(blocked, reason)``：``blocked`` 为拦截者实例（刚毅/洞察）或
    None；``reason`` 取 ``GANG_YI_PROTECTION`` / ``INSIGHT_PROTECTION`` /
    ``IMMUNITY_PROTECTION`` / None。未分组（标签或批次为 None）的申请
    各实例独立判定（原行为不变）。

    - 组内首个申请执行完整判定（刚毅 → 洞察 → 免疫），结果写入缓存；
    - 组内后续申请直接复用：首个被拦截则整组失败，首个放行则整组生效。
    """

    from .immunity_integration import immunity_blocks_application

    verdicts = None
    verdict_key = None
    if admission_group is not None and admission_batch is not None:
        verdict_key = (owner_id, admission_group, admission_batch)
        verdicts = context.metadata.get(ADMISSION_VERDICTS_KEY)
        if verdicts is not None and verdict_key in verdicts:
            return verdicts[verdict_key]

    blocked = gang_yi_blocks_application(
        context, state_effectiveness_policy, owner_id, state_id, source_id,
        runtime_params=runtime_params,
    )
    reason = "GANG_YI_PROTECTION" if blocked is not None else None
    if blocked is None:
        blocked = insight_blocks_application(
            context, state_effectiveness_policy, owner_id, state_id
        )
        if blocked is not None:
            reason = "INSIGHT_PROTECTION"
    if (
        blocked is None
        and immunity_blocks_application(
            context, state_effectiveness_policy, owner_id, state_id
        )
    ):
        reason = "IMMUNITY_PROTECTION"
    verdict = (blocked, reason)
    if verdict_key is not None:
        if verdicts is None:
            verdicts = context.metadata.setdefault(ADMISSION_VERDICTS_KEY, {})
        verdicts[verdict_key] = verdict
    return verdict


def make_gang_yi_admission_adapter(state_effectiveness_policy):
    """敌军负面准入适配器（coordinator 路径，如状态转移）。"""

    def gang_yi_admission_adapter(context, candidate: StateCandidate):
        holder = gang_yi_blocks_application(
            context,
            state_effectiveness_policy,
            candidate.owner_id,
            candidate.state_id,
            candidate.source_id,
            runtime_params=candidate.runtime_params_candidate,
        )
        if holder is None:
            return None
        return AdmissionDecision(
            AdmissionStatus.REJECT_SPECIAL_PROTECTION,
            GANG_YI_ADMISSION_RULE_ID,
            reason_state_instance_id=holder.instance_id,
        )

    return gang_yi_admission_adapter


def run_gang_yi_purge(lifecycle, context, instance) -> None:
    """刚毅落地（含刷新）后的净化：对已有敌军负面逐个掷骰移除。"""

    chance = getattr(instance.runtime_params, "block_chance", None)
    if chance is None:
        chance = 1.0
    _run_purge(
        lifecycle,
        context,
        instance,
        scope_ids=None,
        chance=chance,
        enemy_only=True,
        removal_reason=GANG_YI_PURGE_REMOVAL_REASON,
    )


def run_insight_purge(lifecycle, context, instance) -> None:
    """洞察落地（含刷新）后的净化：移除已有控制状态（100%）。"""

    from .insight_integration import INSIGHT_PROTECTED_STATE_IDS

    _run_purge(
        lifecycle,
        context,
        instance,
        scope_ids=INSIGHT_PROTECTED_STATE_IDS,
        chance=1.0,
        enemy_only=False,
        removal_reason=INSIGHT_PURGE_REMOVAL_REASON,
    )


def run_post_apply_purge(lifecycle, context, instance) -> None:
    """state_lifecycle.apply 落地后的净化入口（刚毅/洞察）。"""

    if instance.state_id == GANG_YI_STATE_ID:
        run_gang_yi_purge(lifecycle, context, instance)
    elif instance.state_id == OfficialStateId.INSIGHT.value:
        run_insight_purge(lifecycle, context, instance)


def _run_purge(
    lifecycle,
    context,
    holder_instance,
    *,
    scope_ids,
    chance,
    enemy_only,
    removal_reason,
) -> None:
    owner_id = holder_instance.owner_id
    # 施加组（2026-11-26）：同标签同批次的实例是"同一个状态"——整组只掷
    # 一次骰，命中则整组移除、否则整组保留（不会出现一批四维降低被清一半）。
    # 未分组实例各算一组。组内只要有一个成员不符合净化条件（如捕获豁免、
    # 非敌军来源），整组都不净化，避免拆散同一个状态。
    units: dict[tuple, list] = {}
    order: list[tuple] = []
    for inst in sorted(
        list(context.states.find(owner_id=owner_id)),
        key=lambda item: item.instance_id,
    ):
        if inst.instance_id == holder_instance.instance_id:
            continue
        if inst.state_id in PURGE_IMMUNE_STATE_IDS:
            continue
        if not instance_is_negative_in_scope(context, inst, scope_ids):
            continue
        if enemy_only and not _is_enemy_source(
            context, owner_id, inst.source_id
        ):
            continue
        key = (
            (inst.admission_group, inst.admission_batch)
            if inst.admission_group is not None and inst.admission_batch is not None
            else ("__solo__", inst.instance_id)
        )
        if key not in units:
            units[key] = []
            order.append(key)
        units[key].append(inst)
    for key in order:
        if chance < 1.0 and not context.random.chance(chance):
            continue
        for inst in units[key]:
            lifecycle.remove(
                context, inst.instance_id, reason=removal_reason
            )


def register_gang_yi_integration(
    *,
    state_admission_policy,
    state_effectiveness_policy,
) -> None:
    """把刚毅准入适配器装进状态申请管线。"""

    state_admission_policy.register_rule_adapter(
        make_gang_yi_admission_adapter(state_effectiveness_policy)
    )

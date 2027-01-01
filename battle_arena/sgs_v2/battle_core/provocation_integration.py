from __future__ import annotations

from .official_state_catalog import OfficialStateId
from .skill_target_policy import (
    SkillTargetPolicy,
    TargetPolicyContribution,
)
from .state_application import (
    ApplicationDisposition,
    StateConflictDecision,
)
from .state_effectiveness import StateEffectivenessPolicy
from .target_operation import (
    TargetCardinality,
    TargetOperation,
    TargetOperationDomain,
    TargetPurpose,
    TargetRelation,
)


PROVOCATION_TARGET_RULE_ID = "690108_PROVOCATION_REQUIRED_SOURCE"
# 2027-01-01（v5.41）挑拨重施裁决：该常量现在作为引擎原生路径的
# REJECT_CONFLICT 规则 id（见 provocation_conflict_adapter）。
PROVOCATION_REAPPLICATION_BOUNDARY_RULE_ID = (
    "690108_PROVOCATION_REAPPLICATION_REJECTED"
)

# Existing TargetEligibilityContext.restriction_keys is the frozen generic seam
# for operation-specific arbitration metadata. The presence of this key means
# Confusion owns the current target decision; Provocation must not add Source.
PROVOCATION_CONFUSION_PREEMPTION_KEY = "CONFUSION_CONTROLS_TARGET_DECISION"

# 框架施加声明登记表（battle_arena.reapplication.DECLARATIONS_KEY）：键
# (source_id, source_skill_id, state_id) → {"refreshable": bool, ...}。
_REAPPLY_DECLARATIONS_KEY = "arena_reapply_declarations"


def _reapply_declaration_allows_refresh(context, candidate) -> bool:
    """该次施加是否像虎踞零陵一样声明了 ``refreshable``（描述写明会刷新）。"""

    table = (getattr(context, "metadata", None) or {}).get(
        _REAPPLY_DECLARATIONS_KEY
    ) or {}
    declaration = table.get(
        (candidate.source_id, candidate.source_skill_id, candidate.state_id)
    ) or {}
    return bool(declaration.get("refreshable"))


def provocation_conflict_adapter(context, candidate, residents):
    """挑拨重施规则（2027-01-01 用户裁决，逐字）：

    「一个目标已有挑拨时，不允许再被施加挑拨，除非像虎踞零陵一样描述里
    写明会刷新，那么就是新的挑拨覆盖旧的挑拨，一个目标不允许存在两个
    挑拨状态。」

    - 声明 ``refreshable``：``REPLACE`` 最近施加的实例——旧实例移除、
      新实例生效（施加者 = 新来源、时长按新施加计），任何时刻至多一个
      生效实例。同来源单实例返回 ``None``，沿用既有刷新路径（虎踞零陵
      连续命中的 ``STATE_REFRESHED`` 行为不变）。
    - 未声明 ``refreshable``：``REJECT_CONFLICT``——引擎原生路径的明确
      拒绝；JSON 施加路径在进入引擎之前已由框架 ``reapply_blocked``
      以既有「已持有 / 再施加无效」句式先行拒绝（``REAPPLY_ALREADY_HELD``），
      战报句式不变。
    旧存档 / 测试构造出的多实例由目标策略适配器兜底（取最近施加），
    不再作为 UNSUPPORTED 边界崩溃。
    """

    if candidate.state_id != OfficialStateId.PROVOKE.value:
        return None
    if not residents:
        return None
    same_source_single = (
        len(residents) == 1
        and residents[0].source_id == candidate.source_id
    )
    if same_source_single:
        return None
    if not _reapply_declaration_allows_refresh(context, candidate):
        return StateConflictDecision(
            ApplicationDisposition.REJECT_CONFLICT,
            PROVOCATION_REAPPLICATION_BOUNDARY_RULE_ID,
            existing_instance_id=residents[0].instance_id,
        )
    latest = max(residents, key=lambda item: item.application_sequence)
    return StateConflictDecision(
        ApplicationDisposition.REPLACE,
        PROVOCATION_REAPPLICATION_BOUNDARY_RULE_ID,
        existing_instance_id=latest.instance_id,
    )


def make_provocation_target_adapter(
    state_effectiveness_policy: StateEffectivenessPolicy,
):
    """Build the zero-RNG, zero-event SkillTargetPolicy contribution.

    The adapter only constrains a fresh canonical Skill TargetOperation. Source
    legality remains owned by the operation-local candidate/exclusion pipeline.
    """

    if not isinstance(state_effectiveness_policy, StateEffectivenessPolicy):
        raise TypeError("state_effectiveness_policy must be StateEffectivenessPolicy")

    def provocation_target_adapter(
        context,
        operation: TargetOperation,
        raw_candidate_ids: tuple[str, ...],
    ) -> TargetPolicyContribution | None:
        if operation.eligibility_context.domain is not TargetOperationDomain.SKILL:
            return None
        if operation.relation is not TargetRelation.ENEMY:
            return None
        if operation.eligibility_context.purpose is not TargetPurpose.HOSTILE:
            return None

        active = state_effectiveness_policy.effective_instances(
            context,
            operation.actor_id,
            OfficialStateId.PROVOKE.value,
        )
        if not active:
            return None

        # v5.41（2027-01-01 裁决）：单实例由施加层（REPLACE / REJECT_CONFLICT）
        # 保证；这里只兜底旧存档 / 测试构造出的多实例——取最近施加的生效
        # 实例，不再作为 UNSUPPORTED 边界崩溃。
        provocation = max(
            active, key=lambda item: item.application_sequence
        )
        source_id = provocation.source_id
        if source_id is None or source_id not in raw_candidate_ids:
            return None

        # FIXED_ALL already contains every legal eligible target. Provocation
        # must not collapse or mutate the set.
        if operation.cardinality is TargetCardinality.FIXED_ALL:
            return None

        # v5.14（本地补丁）：混乱压过挑拨——施放者处于生效中的混乱时挑拨
        # 不参与目标决策（目标维持原模式选取）。原判定要求 restriction_keys
        # 带 CONFUSION_CONTROLS_TARGET_DECISION 标记，而该标记从未被任何生产
        # 代码写入，等同死码。
        if state_effectiveness_policy.has_effective(
            context,
            operation.actor_id,
            OfficialStateId.CONFUSION.value,
        ):
            return None

        # 2026-11-16 用户口径（BU-P09 废除）：候选数不足时回落到存活候选数
        # （候选只剩施加者 → 目标 = [施加者]；候选 2 人而战法要 3 人 →
        # [施加者 + 随机 1 人]），数量由基类回落——不再作为 UNSUPPORTED
        # 边界崩溃（v5.41 复现：seed 146 挑拨 + 五兵之烈候选不足）。
        return TargetPolicyContribution(
            required_target_ids=(source_id,),
            preserve_cardinality=True,
        )

    return provocation_target_adapter


def register_provocation_integration(
    *,
    state_conflict_policy,
    state_effectiveness_policy: StateEffectivenessPolicy,
    skill_target_policy: SkillTargetPolicy,
) -> None:
    """Install 690108 into the canonical Stage12 owner graph."""

    if not isinstance(state_effectiveness_policy, StateEffectivenessPolicy):
        raise TypeError("state_effectiveness_policy must be StateEffectivenessPolicy")
    if not isinstance(skill_target_policy, SkillTargetPolicy):
        raise TypeError("skill_target_policy must be SkillTargetPolicy")

    state_conflict_policy.register_rule_adapter(provocation_conflict_adapter)
    skill_target_policy.register_rule_adapter(
        make_provocation_target_adapter(state_effectiveness_policy)
    )

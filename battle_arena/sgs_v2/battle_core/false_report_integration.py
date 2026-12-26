from __future__ import annotations

from .equipment_effectiveness import (
    EquipmentContributionRef,
    EquipmentEffectivenessContribution,
    EquipmentEffectivenessPolicy,
)
from .official_state_catalog import OfficialStateId
from .provider_identity import SkillProviderRef
from .provider_validity import ProviderValidityPolicy
from .skill_definition import SkillType
from .skill_runtime import EQUIPMENT_SKILL_SLOTS, is_equipment_slot
from .state_application import (
    AdmissionDecision,
    AdmissionStatus,
    ApplicationDisposition,
    StateCandidate,
    StateConflictDecision,
)
from .state_effectiveness import (
    StateCauseRef,
    StateEffectivenessContribution,
    StateEffectivenessPolicy,
    SuppressionCause,
)
from .state_removal import (
    CLEANSE_OPERATIONS,
    RemovalDecision,
    RemovalDecisionStatus,
    RemovalOperation,
    StateRemovalPolicy,
)


FALSE_REPORT_SOURCE_SUPPRESSION_RULE_ID = (
    "690107_FALSE_REPORT_SOURCE_SUPPRESSION"
)
FALSE_REPORT_PROVIDER_SUPPRESSION_RULE_ID = (
    "690107_FALSE_REPORT_PROVIDER_SUPPRESSION"
)
FALSE_REPORT_EQUAL_REAPPLICATION_RULE_ID = (
    "690107_FALSE_REPORT_EQUAL_REAPPLICATION_REJECT"
)
FALSE_REPORT_STRENGTH_BOUNDARY_RULE_ID = (
    "690107_FALSE_REPORT_STRENGTH_UNSUPPORTED"
)
FALSE_REPORT_ENGINE_BOUNDARY_RULE_ID = (
    "690107_FALSE_REPORT_ENGINE_BOUNDARY_UNSUPPORTED"
)
FALSE_REPORT_EQUIPMENT_SUPPRESSION_RULE_ID = (
    "690107_FALSE_REPORT_TESTED_EQUIPMENT_SPECIAL_SUPPRESSION"
)
FALSE_REPORT_EQUIPMENT_BOUNDARY_RULE_ID = (
    "690107_FALSE_REPORT_EQUIPMENT_SPECIAL_UNSUPPORTED"
)

FALSE_REPORT_SUPPRESSED_SKILL_TYPES: frozenset[SkillType] = frozenset(
    {SkillType.PASSIVE, SkillType.COMMAND}
)

# 本地扩展（2026-12-26，对应 v5.33 装备系统；v5.34 起扩到 8 槽并统一走
# is_equipment_slot 判定）：装备特技槽。来自这些槽的战法（装备特技，
# PASSIVE 等）不受伪报压制（用户裁决：特技不受伪报影响）。本常量保留为
# EQUIPMENT_SKILL_SLOTS 的别名（唯一事实源在 skill_runtime）。
FALSE_REPORT_EXEMPT_SKILL_SLOTS: frozenset[SkillSlot] = EQUIPMENT_SKILL_SLOTS

# Research-confirmed persistent Equipment Specials.  They remain equipment
# identities; they are deliberately not reclassified as PASSIVE/COMMAND.
FALSE_REPORT_TESTED_EQUIPMENT_SPECIAL_KEYS: frozenset[str] = frozenset(
    {
        "踩踏",
        "刚毅",
        "天公",
        "妖气",
        "忍让",
        "躲闪",
        "祝福",
        "忠诚",
        "集智",
        "周旋",
    }
)

# The frozen contract explicitly records these nearby specials as observed only
# after their relevant effect had already been consumed/expired/completed.  They
# therefore provide a concrete UNSUPPORTED_BOUNDARY discriminator without
# turning every unrelated equipment contribution into an unknown special.
FALSE_REPORT_BOUNDED_EQUIPMENT_SPECIAL_KEYS: frozenset[str] = frozenset(
    {"灵动", "援助", "无双", "雄烈"}
)


def false_report_admission_adapter(_context, candidate: StateCandidate):
    """Reject only the unfrozen explicit strength dimension.

    Ordinary Insight is intentionally absent from this adapter.  Insight's own
    frozen protected set explicitly excludes FALSE_REPORT.
    """

    if candidate.state_id != OfficialStateId.FALSE_REPORT.value:
        return None
    if candidate.strength is None:
        return None
    return AdmissionDecision(
        AdmissionStatus.REJECT_UNSUPPORTED_BOUNDARY,
        FALSE_REPORT_STRENGTH_BOUNDARY_RULE_ID,
    )


def false_report_conflict_adapter(_context, candidate: StateCandidate, residents):
    """All admitted FALSE_REPORT instances use the standard equal-strength lane."""

    if candidate.state_id != OfficialStateId.FALSE_REPORT.value:
        return None
    if not residents:
        return None
    # Explicit numeric strength never reaches this point because admission marks
    # that stronger/weaker dimension unsupported.  Every supported resident is
    # therefore the frozen equal-strength case, independent of source identity.
    return StateConflictDecision(
        ApplicationDisposition.REJECT_CONFLICT,
        FALSE_REPORT_EQUAL_REAPPLICATION_RULE_ID,
        existing_instance_id=residents[0].instance_id,
    )


def make_false_report_source_effectiveness_adapter(
    state_effectiveness_policy: StateEffectivenessPolicy,
):
    """伪报：压制"来源施加者被伪报"的指挥/被动状态（按状态来源判定）。

    - A 被伪报后，A 的指挥/被动战法施加给任何人（含队友与自身）的状态失效；
    - 他人施加给 A 的状态不受 A 的伪报影响（与"按持有者"旧口径相反）；
    - 仅匹配 source_skill_type ∈ {COMMAND, PASSIVE}；
    - 伪报自身不参与压制（避免自引用）；
    - v5.33 本地口径：来源槽位为装备特技槽的状态豁免（特技不受伪报影响；
      v5.34 起统一走 is_equipment_slot 判定）。
    """

    if not isinstance(state_effectiveness_policy, StateEffectivenessPolicy):
        raise TypeError("state_effectiveness_policy must be StateEffectivenessPolicy")

    suppressed_types = frozenset(
        item.value for item in FALSE_REPORT_SUPPRESSED_SKILL_TYPES
    )

    def false_report_source_effectiveness_adapter(context, instance, _session):
        if instance.state_id == OfficialStateId.FALSE_REPORT.value:
            return StateEffectivenessContribution()
        if instance.source_skill_type not in suppressed_types:
            return StateEffectivenessContribution()
        if is_equipment_slot(getattr(instance, "source_skill_slot", None)):
            return StateEffectivenessContribution()

        causes: list[SuppressionCause] = []
        for false_report in state_effectiveness_policy.effective_instances(
            context,
            instance.source_id,
            OfficialStateId.FALSE_REPORT.value,
        ):
            generation_id = false_report.current_generation_id
            if generation_id is None:
                raise RuntimeError(
                    "resident FALSE_REPORT must have application generation identity"
                )
            causes.append(
                SuppressionCause(
                    FALSE_REPORT_SOURCE_SUPPRESSION_RULE_ID,
                    StateCauseRef(false_report.instance_id, generation_id),
                )
            )
        return StateEffectivenessContribution(
            suppression_causes=tuple(causes)
        )

    return false_report_source_effectiveness_adapter


def make_false_report_provider_suppression_adapter(
    state_effectiveness_policy: StateEffectivenessPolicy,
):
    """伪报：压制持有者身上的指挥/被动战法（provider 渠道）。

    被压制战法无法发动（发动准入拦截）、静态贡献失效；伪报解除后经
    EffectivenessTransitionCoordinator 自动恢复。
    v5.33 本地口径：装备特技槽的战法豁免（特技不受伪报影响；v5.34 起
    统一走 is_equipment_slot 判定）。
    """

    if not isinstance(state_effectiveness_policy, StateEffectivenessPolicy):
        raise TypeError("state_effectiveness_policy must be StateEffectivenessPolicy")

    def false_report_provider_suppression_adapter(context, provider_ref, _session):
        if not isinstance(provider_ref, SkillProviderRef):
            return ()
        runtime = context.skill_runtimes.get(
            provider_ref.owner_id,
            provider_ref.skill_slot,
        )
        if runtime is None or runtime.definition.skill_id != provider_ref.skill_id:
            return ()
        if is_equipment_slot(runtime.skill_slot):
            return ()
        if runtime.definition.skill_type not in FALSE_REPORT_SUPPRESSED_SKILL_TYPES:
            return ()

        causes: list[SuppressionCause] = []
        for false_report in state_effectiveness_policy.effective_instances(
            context,
            provider_ref.owner_id,
            OfficialStateId.FALSE_REPORT.value,
        ):
            generation_id = false_report.current_generation_id
            if generation_id is None:
                raise RuntimeError(
                    "resident FALSE_REPORT must have application generation identity"
                )
            causes.append(
                SuppressionCause(
                    FALSE_REPORT_PROVIDER_SUPPRESSION_RULE_ID,
                    StateCauseRef(false_report.instance_id, generation_id),
                )
            )
        return tuple(causes)

    return false_report_provider_suppression_adapter


# 旧实现（已移除）：按"战法归属者"压制 provider 及其依赖状态。
# 2026-11-21 起状态压制改为按"状态来源施加者"判定（source adapter），
# 战法本身经 provider adapter 压制；两者共同覆盖官方口径。


def _equipment_special_key(contribution_ref: EquipmentContributionRef) -> str | None:
    for value in (
        contribution_ref.provider_ref.provider_key,
        contribution_ref.contribution_key,
    ):
        if value in FALSE_REPORT_TESTED_EQUIPMENT_SPECIAL_KEYS:
            return value
        if value in FALSE_REPORT_BOUNDED_EQUIPMENT_SPECIAL_KEYS:
            return value
    return None


def make_false_report_equipment_effectiveness_adapter(
    state_effectiveness_policy: StateEffectivenessPolicy,
):
    if not isinstance(state_effectiveness_policy, StateEffectivenessPolicy):
        raise TypeError("state_effectiveness_policy must be StateEffectivenessPolicy")

    def false_report_equipment_effectiveness_adapter(
        context,
        contribution_ref: EquipmentContributionRef,
    ):
        if not isinstance(contribution_ref, EquipmentContributionRef):
            raise TypeError("contribution_ref must be EquipmentContributionRef")

        false_reports = state_effectiveness_policy.effective_instances(
            context,
            contribution_ref.provider_ref.owner_id,
            OfficialStateId.FALSE_REPORT.value,
        )
        if not false_reports:
            return None

        key = _equipment_special_key(contribution_ref)
        if key in FALSE_REPORT_BOUNDED_EQUIPMENT_SPECIAL_KEYS:
            return EquipmentEffectivenessContribution(unsupported_boundary=True)
        if key not in FALSE_REPORT_TESTED_EQUIPMENT_SPECIAL_KEYS:
            # No typed "Equipment Special" classifier exists in the Shared
            # Foundation.  Unknown unrelated equipment contributions are left to
            # their own owners rather than being silently generalized by FR.
            return None

        causes_list: list[SuppressionCause] = []
        for item in false_reports:
            generation_id = item.current_generation_id
            if generation_id is None:
                raise RuntimeError(
                    "resident FALSE_REPORT must have application generation identity"
                )
            causes_list.append(
                SuppressionCause(
                    FALSE_REPORT_EQUIPMENT_SUPPRESSION_RULE_ID,
                    StateCauseRef(item.instance_id, generation_id),
                )
            )
        causes = tuple(causes_list)
        return EquipmentEffectivenessContribution(suppression_causes=causes)

    return false_report_equipment_effectiveness_adapter


def false_report_removal_adapter(_context, operation, state_instance):
    """伪报：不提供净化特批，按框架通用规则（可移除性 + 施放者等级）处理。

    旧契约对“普通净化”无条件放行；2026-11 起统一由玩法净化规则判定，
    因此净化类操作返回 None 交给下一个 adapter（框架兜底）。
    转移/转换同样交回框架规则；只有特殊净化/脚本移除此类引擎边界保持不支持。
    """

    if state_instance.state_id != OfficialStateId.FALSE_REPORT.value:
        return None
    if operation in CLEANSE_OPERATIONS:
        return None
    if operation in (
        RemovalOperation.SPECIALIZED_CLEANSE,
        RemovalOperation.SCRIPTED_GAMEPLAY_REMOVE,
    ):
        return RemovalDecision(
            RemovalDecisionStatus.UNSUPPORTED_BOUNDARY,
            operation,
            FALSE_REPORT_ENGINE_BOUNDARY_RULE_ID,
        )
    return None


def register_false_report_integration(
    *,
    state_admission_policy,
    state_conflict_policy,
    state_effectiveness_policy: StateEffectivenessPolicy,
    provider_validity_policy: ProviderValidityPolicy,
    equipment_effectiveness_policy: EquipmentEffectivenessPolicy,
    state_application_coordinator,
    state_removal_policy: StateRemovalPolicy,
) -> None:
    """Install 690107 adapters into the canonical Stage12 owner graph."""

    if not isinstance(state_effectiveness_policy, StateEffectivenessPolicy):
        raise TypeError("state_effectiveness_policy must be StateEffectivenessPolicy")
    if not isinstance(provider_validity_policy, ProviderValidityPolicy):
        raise TypeError("provider_validity_policy must be ProviderValidityPolicy")
    if not isinstance(equipment_effectiveness_policy, EquipmentEffectivenessPolicy):
        raise TypeError("equipment_effectiveness_policy must be EquipmentEffectivenessPolicy")
    if not isinstance(state_removal_policy, StateRemovalPolicy):
        raise TypeError("state_removal_policy must be StateRemovalPolicy")

    state_admission_policy.register_rule_adapter(false_report_admission_adapter)
    state_conflict_policy.register_rule_adapter(false_report_conflict_adapter)
    state_effectiveness_policy.register_rule_adapter(
        make_false_report_source_effectiveness_adapter(state_effectiveness_policy)
    )
    provider_validity_policy.register_rule_adapter(
        make_false_report_provider_suppression_adapter(state_effectiveness_policy)
    )
    equipment_effectiveness_policy.register_rule_adapter(
        make_false_report_equipment_effectiveness_adapter(
            state_effectiveness_policy
        )
    )
    state_removal_policy.register_rule_adapter(false_report_removal_adapter)

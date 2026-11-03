from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .context import BattleContext
from .dependency_evaluation import ProviderNode, StateNode
from .enums import BattlePhase, TroopType
from .provider_identity import SkillProviderRef
from .skill_definition import SkillType
from .skill_runtime import SkillRuntime
from .unit import UnitRuntime
from .troop_skill_config import TroopSkillConfig
from .state_modifiers import register_modifier_state_definitions
from .selective_state_immunity import register_selective_immunity_definition
from .damage_received_reaction import register_damage_received_reaction_definition
from .pre_attack_reaction import register_pre_attack_reaction_definition
from .state_application_reaction import register_application_reaction_definitions
from .normal_attack_followup import register_followup_state_definition


class TroopAdmissionStatus(str, Enum):
    SUCCESS = "SUCCESS"
    REJECTED_PHASE_ILLEGAL = "REJECTED_PHASE_ILLEGAL"
    REJECTED_ALREADY_INSTALLED = "REJECTED_ALREADY_INSTALLED"
    REJECTED_BASELINE_DISABLED = "REJECTED_BASELINE_DISABLED"
    REJECTED_INVALID_TROOP = "REJECTED_INVALID_TROOP"
    REJECTED_TEAM_INVARIANT_VIOLATION = "REJECTED_TEAM_INVARIANT_VIOLATION"
    REJECTED_NOT_FOUND = "REJECTED_NOT_FOUND"
    REJECTED_CONFLICTING_SPECIAL_TROOP = "REJECTED_CONFLICTING_SPECIAL_TROOP"
    REJECTED_PROVIDER_SLOT_CONFLICT = "REJECTED_PROVIDER_SLOT_CONFLICT"


class TroopAdmissionRejectedError(RuntimeError):
    """Raised when troop skill admission is rejected during PRE_BATTLE."""

    def __init__(self, status: TroopAdmissionStatus, skill_id: str, owner_id: str, reason: str | None = None) -> None:
        super().__init__(
            f"Troop skill admission rejected: status={status}, skill_id={skill_id}, owner_id={owner_id}, reason={reason}"
        )
        self.status = status
        self.skill_id = skill_id
        self.owner_id = owner_id
        self.reason = reason


@dataclass(frozen=True, slots=True)
class TroopAdmissionResult:
    status: TroopAdmissionStatus
    skill_id: str
    owner_id: str
    special_troop_id: str | None = None
    converted_unit_ids: tuple[str, ...] = ()
    reason: str | None = None


def process_pre_battle_troop_skills(context: BattleContext, systems: object) -> None:
    """Scan registered SkillRuntimes for TROOP skills and auto-admit them during PRE_BATTLE."""
    troop_runtimes = [
        rt for rt in context.skill_runtimes.values()
        if rt.definition.skill_type == SkillType.TROOP and rt.enabled
    ]
    for rt in troop_runtimes:
        result = admit_and_install_troop_skill(context, systems, rt)
        if result.status == TroopAdmissionStatus.REJECTED_ALREADY_INSTALLED:
            continue
        if result.status != TroopAdmissionStatus.SUCCESS:
            raise TroopAdmissionRejectedError(
                status=result.status,
                skill_id=result.skill_id,
                owner_id=result.owner_id,
                reason=result.reason,
            )


# Canonical registry: keyed strictly by skill_id. 当前不再注册任何内置兵种战法，
# 自定义 TROOP 战法在装配阶段动态注册。
TROOP_SKILL_REGISTRY: dict[str, TroopSkillConfig] = {}


def register_troop_skill_config(config: TroopSkillConfig) -> None:
    if not isinstance(config, TroopSkillConfig):
        raise TypeError("config must be a TroopSkillConfig")
    if not config.skill_id or not config.skill_id.strip():
        raise ValueError("skill_id cannot be empty")
    if not config.name or not config.name.strip():
        raise ValueError("name cannot be empty")
    if not config.target_special_troop_id or not config.target_special_troop_id.strip():
        raise ValueError("target_special_troop_id cannot be empty")
    TROOP_SKILL_REGISTRY[config.skill_id] = config


def unregister_troop_skill_config(skill_id: str) -> None:
    TROOP_SKILL_REGISTRY.pop(skill_id, None)


def admit_and_install_troop_skill(
    context: BattleContext,
    systems,
    runtime: SkillRuntime,
) -> TroopAdmissionResult:
    """通用兵种准入校验、特殊兵种身份转换、战法解析与规则依赖图注入原语。

    处理规范：
    1. Phase Guard: 仅允许在 PRE_BATTLE 阶段执行准入。Mid-battle 尝试一律拒绝。
    2. Canonical Registry Lookup: 仅按 canonical skill_id 查表，拒绝 Name Spoofing。
    3. Duplicate Guard: 若当前队伍已经确立该特殊兵种身份或已安装，防止重复安装累加。
    4. 基础兵种准入与队伍一致性校验 (Team Troop Invariant Preflight): 校验持有者及同队所有武将基础兵种必须一致且匹配。
    5. Dynamic Definition Resolution: 在 mutation 前解析依赖 PRE_BATTLE 当前属性的技能参数（如马腾速度缩放）。
    6. 原子准入 (Atomic Mutation): 所有预检与动态参数解析通过后，方可原子写入身份并执行 Effect。
    7. 规则依赖图注入 (Rule Dependency Edge): 绑定 StateNode -> ProviderNode 依赖，实现威慑抑制与 DEATH-E。
    """
    # 1. Phase Guard
    if context.current_phase != BattlePhase.PRE_BATTLE.value:
        return TroopAdmissionResult(
            status=TroopAdmissionStatus.REJECTED_PHASE_ILLEGAL,
            skill_id=runtime.definition.skill_id,
            owner_id=runtime.owner_id,
            reason=f"Troop skills can only be admitted during PRE_BATTLE phase, current phase is {context.current_phase}",
        )

    # Baseline-disabled runtimes never enter troop admission and must not mutate identity/effects.
    if not runtime.enabled:
        return TroopAdmissionResult(
            status=TroopAdmissionStatus.REJECTED_BASELINE_DISABLED,
            skill_id=runtime.definition.skill_id,
            owner_id=runtime.owner_id,
            reason="baseline-disabled troop runtime is not admitted",
        )

    owner = context.get_unit(runtime.owner_id)
    if owner is None:
        return TroopAdmissionResult(
            status=TroopAdmissionStatus.REJECTED_NOT_FOUND,
            skill_id=runtime.definition.skill_id,
            owner_id=runtime.owner_id,
            reason=f"owner unit '{runtime.owner_id}' not found in battle context",
        )

    # 2. Canonical Lookup by skill_id only (Reject Name Spoof)
    cfg = TROOP_SKILL_REGISTRY.get(runtime.definition.skill_id)
    if cfg is None:
        return TroopAdmissionResult(
            status=TroopAdmissionStatus.REJECTED_NOT_FOUND,
            skill_id=runtime.definition.skill_id,
            owner_id=runtime.owner_id,
            reason=f"unsupported troop skill id '{runtime.definition.skill_id}'",
        )

    # 3. Duplicate Installation Prevention
    team_units = [u for u in context.units.values() if u.team_id == owner.team_id]
    if any(u.special_troop_id not in (None, cfg.target_special_troop_id) for u in team_units):
        return TroopAdmissionResult(
            status=TroopAdmissionStatus.REJECTED_CONFLICTING_SPECIAL_TROOP,
            skill_id=runtime.definition.skill_id, owner_id=runtime.owner_id,
            reason="team already has a different special troop identity",
        )
    if owner.special_troop_id == cfg.target_special_troop_id:
        return TroopAdmissionResult(
            status=TroopAdmissionStatus.REJECTED_ALREADY_INSTALLED,
            skill_id=runtime.definition.skill_id,
            owner_id=runtime.owner_id,
            special_troop_id=owner.special_troop_id,
            reason=f"Troop skill '{cfg.name}' is already installed for team {owner.team_id}",
        )

    # 4. 基础兵种准入与队伍一致性预检 (Team Troop Invariant Preflight)
    if owner.troop_type != cfg.required_troop_type:
        return TroopAdmissionResult(
            status=TroopAdmissionStatus.REJECTED_INVALID_TROOP,
            skill_id=runtime.definition.skill_id,
            owner_id=runtime.owner_id,
            reason=(
                f"{cfg.name} requires base troop {cfg.required_troop_type.value}, "
                f"got {owner.troop_type.value if owner.troop_type else 'None'}"
            ),
        )

    # Team Invariant: All active members in the same team must have identical base troop type matching requirement
    for u in team_units:
        if u.troop_type != cfg.required_troop_type:
            return TroopAdmissionResult(
                status=TroopAdmissionStatus.REJECTED_TEAM_INVARIANT_VIOLATION,
                skill_id=runtime.definition.skill_id,
                owner_id=runtime.owner_id,
                reason=(
                    f"Team troop invariant violation: unit '{u.unit_id}' has troop type "
                    f"'{u.troop_type.value if u.troop_type else 'None'}', expected '{cfg.required_troop_type.value}'"
                ),
            )

    # A resident slot must identify this exact runtime, never an unrelated provider.
    if runtime.skill_slot is not None:
        resident = context.skill_runtimes.get(runtime.owner_id, runtime.skill_slot)
        if resident is not None and resident is not runtime:
            return TroopAdmissionResult(
                status=TroopAdmissionStatus.REJECTED_PROVIDER_SLOT_CONFLICT,
                skill_id=runtime.definition.skill_id, owner_id=runtime.owner_id,
                reason="provider slot already belongs to another runtime",
            )

    # 5. Skill-specific PRE_BATTLE definition resolution happens before mutation.
    if cfg.requires_provider_slot and runtime.skill_slot is None:
        return TroopAdmissionResult(
            status=TroopAdmissionStatus.REJECTED_PROVIDER_SLOT_CONFLICT,
            skill_id=runtime.definition.skill_id, owner_id=runtime.owner_id,
            reason="opening skill requires canonical provider slot",
        )
    # 西凉铁骑在马腾统领时通过 AttributeSystem 读取当前最终实战速度并套用冻结公式。
    effective_definition = (
        cfg.definition_resolver(context, systems, owner)
        if cfg.definition_resolver is not None
        else cfg.definition_factory()
    )
    effective_runtime = SkillRuntime(
        definition=effective_definition,
        owner_id=runtime.owner_id,
        skill_slot=runtime.skill_slot,
        enabled=runtime.enabled,
    )

    supplemental = (cfg.supplemental_definition_resolver(context, systems, owner)
                    if cfg.supplemental_definition_resolver is not None else None)
    # --- ATOMIC PREFLIGHT COMPLETE; PERFORM MUTATION ---

    register_modifier_state_definitions(context.states)
    register_application_reaction_definitions(context.states)
    register_followup_state_definition(context.states)
    register_pre_attack_reaction_definition(context.states)
    register_selective_immunity_definition(context.states)
    register_damage_received_reaction_definition(context.states)

    # 6. 特殊兵种身份绑定：全队同盟友军转换为特殊兵种
    converted_ids = []
    for u in team_units:
        u.special_troop_id = cfg.target_special_troop_id
        converted_ids.append(u.unit_id)

    # 7. 注册 runtime (若未注册)
    if runtime.skill_slot is not None:
        existing = context.skill_runtimes.get(runtime.owner_id, runtime.skill_slot)
        if existing is None:
            context.skill_runtimes.register(runtime)

    provider_ref = (
        SkillProviderRef(
            owner_id=runtime.owner_id,
            skill_slot=runtime.skill_slot,
            skill_id=runtime.definition.skill_id,
        )
        if runtime.skill_slot is not None
        else None
    )

    # 8. PRE_BATTLE 执行兵种效果。
    # 自定义兵种的 manifest 可能包含 actions/triggers/dispel 等完整效果，
    # 由框架安装器统一执行；原生补充定义仍走通用 resolver。
    if cfg.installer is not None:
        cfg.installer(context, systems, effective_runtime)
    else:
        res = systems.skill_resolver.resolve(context, effective_runtime)
        effects = list(res.effects)
        if supplemental is not None:
            extra_runtime = SkillRuntime(supplemental, runtime.owner_id, runtime.skill_slot, runtime.enabled)
            effects.extend(systems.skill_resolver.resolve(context, extra_runtime).effects)
        for effect in effects:
            exec_res = systems.effect_executor.execute(context, effect)
            # 9. 自动挂接 Provider 依赖边，以实现威慑抑制传播
            if (
                provider_ref is not None
                and getattr(exec_res, "state_instance", None) is not None
                and hasattr(systems, "dependency_evaluation_support")
            ):
                instance = exec_res.state_instance
                systems.dependency_evaluation_support.add_dependency(
                    StateNode(instance.instance_id),
                    ProviderNode(provider_ref),
                )

    return TroopAdmissionResult(
        status=TroopAdmissionStatus.SUCCESS,
        skill_id=runtime.definition.skill_id,
        owner_id=runtime.owner_id,
        special_troop_id=cfg.target_special_troop_id,
        converted_unit_ids=tuple(converted_ids),
    )


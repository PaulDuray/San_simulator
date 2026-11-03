# -*- coding:utf-8 -*-
"""builder - 把 BattleConfig 装配成一场可运行的战斗。"""

from __future__ import annotations

from dataclasses import dataclass

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core import (  # noqa: E402
    BattleContext,
    BattleEngine,
    BattleSystems,
    EventBus,
    EventType,
    LineupPosition,
    RandomSystem,
    TroopType,
    UnitRuntime,
    register_official_state_definitions,
)
from sgs_v2.battle_core.action_system import ActionSystem  # noqa: E402
from sgs_v2.battle_core.enums import BattlePhase  # noqa: E402
from sgs_v2.battle_core.normal_attack_followup import (  # noqa: E402
    ProbabilisticComboRuntime,
)
from sgs_v2.battle_core.pre_battle_scheduler import (  # noqa: E402
    register_pre_battle_command_processor,
    unregister_pre_battle_command_processor,
)
from sgs_v2.battle_core.skill_definition import (  # noqa: E402
    ApplyStateSkillEffectSpec,
    PreparationMode,
    SkillDefinition,
    SkillType,
)
from sgs_v2.battle_core.skill_runtime import SkillRuntime, SkillSlot  # noqa: E402
from sgs_v2.battle_core.state_modifiers import (  # noqa: E402
    register_modifier_state_definitions,
)

from .activation_rules import (  # noqa: E402
    register_activation_state_definitions,
)

from .active_skills import (  # noqa: E402
    EFFECT_PLANS_KEY,
    PREPARE_DEFINITIONS_KEY,
    PREPARE_KEY_SUFFIX,
    ActiveSkillScheduler,
    ArenaNormalAttackSystem,
    TriggerAwareTargetResolutionSystem,
)
from .action_executor import ActionExecutor  # noqa: E402
from .skill_trigger_system import SkillTriggerSystem  # noqa: E402
from .config import (  # noqa: E402
    BattleConfig,
    ConfigError,
    GeneralConfig,
    SkillSpec,
    coerce_config,
)
from .custom_skills import (  # noqa: E402
    build_apply_state_effect,
    build_prepare_plan,
    build_skill,
    build_skill_plan,
)
from .special_skills import (  # noqa: E402
    PREBATTLE_SCHEDULER_KEY,
    register_special_skill,
)
from .special_states import register_special_state_definitions  # noqa: E402
from .damage_rules import (  # noqa: E402
    ArenaDamageRuleProvider,
    register_arena_state_definitions,
)
from .state_chance import (  # noqa: E402
    install_state_chance_gate,
    register_configured_effect_chance,
    register_engine_state_chance,
)
from .state_effect_gate import (  # noqa: E402
    ARENA_EFFECT_GATE_ENABLED_KEY,
    install_state_effect_gate,
)
from .state_scaling import install_state_scaling_gate  # noqa: E402
from .targeting import UNIT_APTITUDES_KEY, UNIT_STATS_KEY  # noqa: E402

_SLOTS = (SkillSlot.INHERENT, SkillSlot.LEARNED_1, SkillSlot.LEARNED_2)
_STATE_CHANCE_KEY = "arena_state_chances"
_SKILL_FINAL_KEY = "arena_skill_final_rates"
_SKILL_PLAN_KEY = "arena_skill_plans"
_REMOVABLE_KEY = "arena_state_removable"
# “仙人”武将进入战斗时的全属性加成倍率（在兵种适性调整属性之后应用）。
IMMORTAL_ATTRIBUTE_MULTIPLIER = 1.3


def _chance_key(unit_id: str, slot: SkillSlot, skill_id: str) -> str:
    return f"{unit_id}:{int(slot)}:{skill_id}"


@dataclass(slots=True)
class ArenaBattle:
    """一场已装配完成的战斗。"""

    config: BattleConfig
    context: BattleContext
    systems: BattleSystems
    scheduler: ActiveSkillScheduler
    engine: BattleEngine
    seed: int | None = None

    def run(self):
        """执行战斗并返回引擎的 BattleResult。

        若配置了状态型缘分，会在引擎 PRE_BATTLE 的 COMMAND 阶段之后
        通过公开钩子施加（不注册 SkillRuntime，因此不受伪报影响）。
        """

        processor = None
        if any(bond.apply_states for bond in self.config.bonds):
            config = self.config

            def processor(ctx, systems):
                _apply_bond_states(ctx, systems, config)

            register_pre_battle_command_processor(processor)
        try:
            return self.engine.run()
        finally:
            if processor is not None:
                unregister_pre_battle_command_processor(processor)


def _build_unit(
    team_id: str,
    index: int,
    general: GeneralConfig,
    aptitude_rates: dict[str, float],
) -> UnitRuntime:
    # 兵种适性：以入战兵种对应的适性一次性缩放四项战斗属性（不含兵力/等级/士气）。
    entered_troop = general.troop_type
    aptitude = None
    if entered_troop is not None:
        aptitude = general.aptitudes.get(entered_troop) or general.troop_aptitude
    else:
        aptitude = general.troop_aptitude
    aptitude_multiplier = aptitude_rates.get(aptitude, 1.0) if aptitude else 1.0
    # “仙人”：在兵种适性调整属性之后，进入战斗时全属性 ×1.3。
    immortal_multiplier = IMMORTAL_ATTRIBUTE_MULTIPLIER if general.immortal else 1.0
    combat_multiplier = aptitude_multiplier * immortal_multiplier

    intelligence = (
        None
        if general.intelligence is None
        else general.intelligence * combat_multiplier
    )

    return UnitRuntime(
        unit_id=f"{team_id}{index + 1}",
        name=general.name,
        team_id=team_id,
        max_troops=general.troops,
        troops=general.troops,
        attack=general.attack * combat_multiplier,
        defense=general.defense * combat_multiplier,
        speed=general.speed * combat_multiplier,
        lineup_position=LineupPosition[general.position],
        level=general.level,
        morale=general.morale,
        troop_type=TroopType[general.troop_type] if general.troop_type else None,
        troop_aptitude=aptitude,
        intelligence=intelligence,
        faction=general.faction,
        advancement_stars=general.advancement,
    )


def _build_unit_metadata(
    config: BattleConfig, units: dict[str, UnitRuntime]
) -> tuple[dict[str, dict], dict[str, dict]]:
    """记录目标选择所需的最终属性与完整兵种适性表。

    引擎的 ``UnitRuntime`` 只保存四项战斗属性；魅力/政治以及"未入战兵种"
    的适性保存在 context.metadata 中，供框架目标选择读取。
    """

    stats: dict[str, dict] = {}
    aptitudes: dict[str, dict] = {}
    for team in config.teams:
        for index, general in enumerate(team.generals):
            unit = units[f"{team.team_id}{index + 1}"]
            intelligence = unit.intelligence or 0.0
            # “仙人”武将的全属性加成同样体现在魅力/政治快照上。
            immortal_multiplier = (
                IMMORTAL_ATTRIBUTE_MULTIPLIER if general.immortal else 1.0
            )
            stats[unit.unit_id] = {
                "attack": unit.attack,
                "defense": unit.defense,
                "speed": unit.speed,
                "intelligence": intelligence,
                "charisma": (general.charisma or 0.0) * immortal_multiplier,
                "politics": (general.politics or 0.0) * immortal_multiplier,
                "combat_total": (
                    unit.attack + unit.defense + unit.speed + intelligence
                ),
            }
            aptitudes[unit.unit_id] = {
                "troop_type": (
                    general.troop_type
                    if general.troop_type is not None
                    else None
                ),
                "grades": dict(general.aptitudes),
                "default": general.troop_aptitude,
            }
    return stats, aptitudes


def _validate_special_skills(
    config: BattleConfig, units: dict[str, UnitRuntime]
) -> None:
    """校验每队最多 1 个 TROOP、1 个 FORMATION，以及兵种适用性。"""

    for team in config.teams:
        team_units = [u for u in units.values() if u.team_id == team.team_id]
        troop_skills: list[tuple[GeneralConfig, SkillSpec]] = []
        formation_skills: list[tuple[GeneralConfig, SkillSpec]] = []
        for general in team.generals:
            for spec in general.skills:
                if spec.skill_type == "TROOP":
                    troop_skills.append((general, spec))
                elif spec.skill_type == "FORMATION":
                    formation_skills.append((general, spec))

        if len(troop_skills) > 1:
            ids = ", ".join(spec.skill_id for _, spec in troop_skills)
            raise ConfigError(f"队伍 {team.team_id} 最多只能携带一个兵种战法：{ids}")
        if len(formation_skills) > 1:
            ids = ", ".join(spec.skill_id for _, spec in formation_skills)
            raise ConfigError(f"队伍 {team.team_id} 最多只能携带一个阵法：{ids}")

        if troop_skills:
            carrier, spec = troop_skills[0]
            required = spec.required_troop_type
            if carrier.troop_type != required:
                raise ConfigError(
                    f"队伍 {team.team_id} 的武将 {carrier.name} 携带兵种战法 "
                    f"{spec.skill_id} {spec.display_name}，需要 troop_type="
                    f"{required}，当前为 {carrier.troop_type}"
                )
            for unit in team_units:
                troop_type = unit.troop_type.value if unit.troop_type else None
                if troop_type != required:
                    raise ConfigError(
                        f"兵种战法 {spec.skill_id} {spec.display_name} 要求队伍 "
                        f"{team.team_id} 的兵种一致：武将 {unit.name} 的兵种为 "
                        f"{troop_type}，期望 {required}"
                    )

        if formation_skills:
            _, spec = formation_skills[0]
            applicable = spec.applicable_troop_types
            for unit in team_units:
                troop_type = unit.troop_type.value if unit.troop_type else None
                if troop_type not in applicable:
                    raise ConfigError(
                        f"阵法 {spec.skill_id} {spec.display_name} 不适用于队伍 "
                        f"{team.team_id}：武将 {unit.name} 的兵种为 {troop_type}，"
                        f"适用兵种为 {applicable}"
                    )


def _validate_strategy_requirements(config: BattleConfig) -> None:
    """存在谋略伤害时，所有单位都必须提供 intelligence。"""

    has_strategy = any(
        damage.damage_type == "STRATEGY"
        for team in config.teams
        for general in team.generals
        for skill in general.skills
        for damage in skill.damages
    )
    if not has_strategy:
        return

    for team in config.teams:
        for general in team.generals:
            if general.intelligence is None:
                raise ConfigError(
                    f"队伍 {team.team_id} 的武将 {general.name} 缺少 intelligence："
                    "本场存在谋略伤害战法，所有参战武将都必须提供该属性"
                )


def _register_engine_chances(
    context: BattleContext,
    *,
    unit_id: str,
    slot: SkillSlot,
    definition: SkillDefinition,
    chances: tuple[float, ...],
) -> None:
    """登记由引擎直接结算的状态概率（PASSIVE / COMMAND 等）。"""

    if definition.skill_type in (SkillType.ACTIVE, SkillType.ASSAULT):
        return
    for effect_spec, chance in zip(definition.effect_specs, chances):
        if not isinstance(effect_spec, ApplyStateSkillEffectSpec):
            continue
        try:
            register_engine_state_chance(
                context,
                unit_id=unit_id,
                skill_slot=slot,
                skill_id=definition.skill_id,
                state_id=effect_spec.state_id,
                chance=chance,
            )
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc


def _register_effect_chances(
    context: BattleContext,
    *,
    unit_id: str,
    slot: SkillSlot,
    skill_id: str,
    spec: SkillSpec,
) -> None:
    """登记所有非原生概率状态的基准触发概率。

    状态触发概率的属性缩放在状态施加时由 ``state_scaling`` 门卫覆盖；
    主动/突击战法由调度器在每次施放时覆盖。
    """

    states = list(spec.states)
    if spec.prepare_effects is not None:
        states.extend(spec.prepare_effects.states)
    for state in states:
        if state.effect_chance is None:
            continue
        try:
            register_configured_effect_chance(
                context,
                unit_id=unit_id,
                skill_slot=slot,
                skill_id=skill_id,
                state_id=state.state_id,
                chance=state.effect_chance,
            )
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc


def _register_skills(
    context: BattleContext, config: BattleConfig, systems=None
) -> None:
    for team in config.teams:
        for index, general in enumerate(team.generals):
            unit_id = f"{team.team_id}{index + 1}"
            for slot_index, spec in general.slot_skills():
                slot = _SLOTS[slot_index]
                definition, chances, final_rates = build_skill(spec)
                plan = build_skill_plan(spec)
                if spec.skill_type in {"TROOP", "FORMATION"}:
                    register_special_skill(spec, definition)
                runtime = SkillRuntime(definition, unit_id, slot)
                _register_engine_chances(
                    context,
                    unit_id=unit_id,
                    slot=slot,
                    definition=definition,
                    chances=chances,
                )
                _register_effect_chances(
                    context,
                    unit_id=unit_id,
                    slot=slot,
                    skill_id=definition.skill_id,
                    spec=spec,
                )
                key = _chance_key(unit_id, slot, definition.skill_id)
                if spec.cooldown_rounds:
                    context.metadata.setdefault(
                        "arena_skill_cooldowns", {}
                    )[key] = spec.cooldown_rounds
                context.metadata.setdefault(EFFECT_PLANS_KEY, {})[key] = plan
                context.metadata.setdefault(_STATE_CHANCE_KEY, {})[key] = chances
                context.metadata.setdefault(_SKILL_FINAL_KEY, {})[key] = final_rates
                if spec.dispel is not None or spec.remove_states:
                    context.metadata.setdefault(_SKILL_PLAN_KEY, {})[key] = {
                        "dispel": spec.dispel,
                        "remove_states": spec.remove_states,
                    }
                for state in spec.states:
                    context.metadata.setdefault(_REMOVABLE_KEY, {})[
                        (unit_id, spec.skill_id, state.state_id)
                    ] = state.removable
                _register_prepare_phase(context, unit_id, spec, key)
                trigger_system = getattr(systems, "skill_trigger_system", None) if systems is not None else None
                if trigger_system is not None and spec.triggers:
                    trigger_system.register(
                        unit_id, spec.skill_id, slot, spec.triggers
                    )
                context.skill_runtimes.register(runtime)


def _register_prepare_phase(
    context: BattleContext, unit_id: str, spec: SkillSpec, key: str
) -> None:
    """登记准备战法第一段（prepare_effects）的计划与元数据。"""

    prepare_plan = build_prepare_plan(spec)
    if prepare_plan is None:
        return
    prepare_key = f"{key}{PREPARE_KEY_SUFFIX}"
    context.metadata.setdefault(EFFECT_PLANS_KEY, {})[prepare_key] = prepare_plan
    context.metadata.setdefault(_STATE_CHANCE_KEY, {})[prepare_key] = (
        prepare_plan.chances
    )
    context.metadata.setdefault(_SKILL_FINAL_KEY, {})[prepare_key] = (
        prepare_plan.final_rates
    )
    # 兼容早期读取 definition 的入口。
    context.metadata.setdefault(PREPARE_DEFINITIONS_KEY, {})[key] = SkillDefinition(
        skill_id=prepare_plan.skill_id,
        name=prepare_plan.name,
        activation_rate=1.0,
        target_mode=prepare_plan.groups[0].target_mode,
        effect_specs=prepare_plan.groups[0].effect_specs,
        skill_type=prepare_plan.skill_type,
        preparation_mode=PreparationMode.NONE,
        target_count=prepare_plan.groups[0].target_count,
    )

    block = spec.prepare_effects
    if block is None:
        return
    if block.dispel is not None or block.remove_states:
        context.metadata.setdefault(_SKILL_PLAN_KEY, {})[prepare_key] = {
            "dispel": block.dispel,
            "remove_states": block.remove_states,
        }
    for state in block.states:
        context.metadata.setdefault(_REMOVABLE_KEY, {})[
            (unit_id, spec.skill_id, state.state_id)
        ] = state.removable


def _install_active_skill_dispatch(
    systems: BattleSystems, scheduler: ActiveSkillScheduler
) -> None:
    """用代理替换 NormalAttackSystem，从而在行动内调度主动/突击战法。"""

    wrapper = ArenaNormalAttackSystem(systems.normal_attack_system, scheduler)
    systems.arena_normal_attack_system = wrapper
    systems.action_system = ActionSystem(
        normal_attack_system=wrapper,
        stage9_state_runtime=ProbabilisticComboRuntime(
            systems.state_lifecycle_system,
            state_effectiveness_policy=systems.state_effectiveness_policy,
        ),
        state_lifecycle_system=systems.state_lifecycle_system,
        stage11_state_runtime=getattr(systems, "stage11_state_runtime", None),
        current_actor_permission_policy=getattr(
            systems, "current_actor_permission_policy", None
        ),
    )


def _apply_bonds(
    config: BattleConfig, units: dict[str, UnitRuntime]
) -> list[dict[str, object]]:
    """把缘分加成落到单位基础属性上（同一队伍内满足成员条件时生效）。"""

    active: list[dict[str, object]] = []
    for bond in config.bonds:
        matched_team: str | None = None
        members_by_name: dict[str, UnitRuntime] = {}
        for team in config.teams:
            team_units = {
                general.name: units[f"{team.team_id}{index + 1}"]
                for index, general in enumerate(team.generals)
            }
            if set(bond.members) <= set(team_units):
                matched_team = team.team_id
                members_by_name = {
                    name: team_units[name] for name in bond.members
                }
                break
        if matched_team is None:
            continue

        for unit in members_by_name.values():
            unit.attack += bond.attack
            unit.defense += bond.defense
            unit.speed += bond.speed
            if bond.intelligence:
                unit.intelligence = (unit.intelligence or 0.0) + bond.intelligence

        active.append(
            {
                "bond_id": bond.bond_id,
                "team_id": matched_team,
                "members": tuple(unit.name for unit in members_by_name.values()),
                "attack": bond.attack,
                "defense": bond.defense,
                "speed": bond.speed,
                "intelligence": bond.intelligence,
            }
        )
    return active


def _build_counter_matrix(config: BattleConfig) -> dict[tuple[str, str], float]:
    matrix: dict[tuple[str, str], float] = {}
    for attacker, defender in config.troop_counters:
        matrix[(attacker, defender)] = 1.0 + config.counter_rate
        matrix[(defender, attacker)] = 1.0 - config.counter_rate
    return matrix


def _apply_bond_states(context: BattleContext, systems: BattleSystems, config: BattleConfig) -> None:
    """在战前准备阶段施加缘分状态（不注册 SkillRuntime，因此不受伪报影响）。"""

    stateful_bonds = [bond for bond in config.bonds if bond.apply_states]
    if not stateful_bonds:
        return

    context.current_phase = BattlePhase.PRE_BATTLE.value
    for bond in stateful_bonds:
        for team in config.teams:
            units_by_name = {
                general.name: context.units[f"{team.team_id}{index + 1}"]
                for index, general in enumerate(team.generals)
            }
            if not set(bond.members) <= set(units_by_name):
                continue
            for member_name in bond.members:
                unit = units_by_name[member_name]
                for state in bond.apply_states:
                    if state.chance <= 0.0:
                        continue
                    if state.chance < 1.0 and not context.random.chance(
                        state.chance
                    ):
                        continue
                    if state.effect_chance is not None:
                        try:
                            register_configured_effect_chance(
                                context,
                                unit_id=unit.unit_id,
                                skill_slot=None,
                                skill_id=f"bond:{bond.bond_id}",
                                state_id=state.state_id,
                                chance=state.effect_chance,
                            )
                        except ValueError as exc:
                            raise ConfigError(str(exc)) from exc
                    effect = build_apply_state_effect(
                        state,
                        owner_id=unit.unit_id,
                        source_id=unit.unit_id,
                        source_skill_id=f"bond:{bond.bond_id}",
                    )
                    try:
                        systems.effect_executor.execute(context, effect)
                    except ValueError as exc:
                        if "already exists on unit" not in str(exc):
                            raise
                        existing = context.states.find(
                            owner_id=unit.unit_id, state_id=state.state_id
                        )
                        if existing:
                            systems.state_lifecycle_system.refresh(
                                context,
                                instance_id=existing[-1].instance_id,
                                source_id=unit.unit_id,
                                source_skill_id=f"bond:{bond.bond_id}",
                                duration_rounds=state.expires_round,
                                runtime_params=effect.runtime_params,
                            )
            break


def build_battle(config: BattleConfig, *, seed: int | None = None) -> ArenaBattle:
    """根据配置装配一场战斗（不执行）。

    Args:
        config: BattleConfig、JSON 字典或 .json 配置文件路径。
        seed: 随机种子；相同配置与种子会得到完全一致的结果。
    """

    config = coerce_config(config)

    units: dict[str, UnitRuntime] = {}
    for team in config.teams:
        for index, general in enumerate(team.generals):
            unit = _build_unit(
                team.team_id, index, general, config.aptitude_rates
            )
            units[unit.unit_id] = unit

    active_bonds = _apply_bonds(config, units)
    unit_stats, unit_aptitudes = _build_unit_metadata(config, units)

    _validate_special_skills(config, units)
    _validate_strategy_requirements(config)

    context = BattleContext(
        battle_id=config.battle_id,
        units=units,
        event_bus=EventBus(),
        random=RandomSystem(seed=seed),
        max_rounds=config.max_rounds,
    )
    register_official_state_definitions(context.states)
    register_arena_state_definitions(context.states)
    register_activation_state_definitions(context.states)
    register_modifier_state_definitions(context.states)
    register_special_state_definitions(context.states)
    install_state_effect_gate()
    context.metadata[ARENA_EFFECT_GATE_ENABLED_KEY] = True
    context.metadata[UNIT_STATS_KEY] = unit_stats
    context.metadata[UNIT_APTITUDES_KEY] = unit_aptitudes
    context.metadata["arena_active_bonds"] = active_bonds
    context.metadata["arena_command_cost"] = {
        f"{team.team_id}{index + 1}": general.command_cost
        for team in config.teams
        for index, general in enumerate(team.generals)
        if general.command_cost is not None
    }

    rule_provider = ArenaDamageRuleProvider(
        counter_matrix=_build_counter_matrix(config)
    )
    systems = BattleSystems(damage_rule_provider=rule_provider)
    rule_provider.bind(systems)
    systems.action_executor = ActionExecutor(context, systems)
    systems.skill_trigger_system = SkillTriggerSystem(context, systems)
    original_reaction_port = getattr(
        systems.state_lifecycle_system, "reaction_port", None
    )
    trigger_system = systems.skill_trigger_system
    context.event_bus.subscribe(
        EventType.DAMAGE_DEALT, trigger_system.on_damage_dealt
    )
    incoming_target_resolution = TriggerAwareTargetResolutionSystem(
        systems.target_resolution_system, trigger_system
    )
    systems.target_resolution_system = incoming_target_resolution
    systems.normal_attack_system._target_resolution_system = (
        incoming_target_resolution
    )

    def _combined_reaction_port(ctx, instance):
        if original_reaction_port is not None:
            original_reaction_port(ctx, instance)
        trigger_system.on_state_applied(ctx, instance)

    systems.state_lifecycle_system.reaction_port = _combined_reaction_port
    scheduler = ActiveSkillScheduler(context, systems)
    context.metadata[PREBATTLE_SCHEDULER_KEY] = scheduler
    _register_skills(context, config, systems)
    install_state_chance_gate(systems, context)
    install_state_scaling_gate(systems, context)
    _install_active_skill_dispatch(systems, scheduler)

    engine = BattleEngine(context=context, systems=systems)

    return ArenaBattle(
        config=config,
        context=context,
        systems=systems,
        scheduler=scheduler,
        engine=engine,
        seed=seed,
    )

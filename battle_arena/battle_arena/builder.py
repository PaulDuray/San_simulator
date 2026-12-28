# -*- coding:utf-8 -*-
"""builder - 把 BattleConfig 装配成一场可运行的战斗。"""

from __future__ import annotations

from dataclasses import dataclass, replace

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
from sgs_v2.battle_core.enums import DamageType  # noqa: E402
from sgs_v2.battle_core.continuous_damage_basis_producer import (  # noqa: E402
    HIGHER_OF_ATTACK_AND_INTELLIGENCE as DOT_HIGHER_OF_DAMAGE_TYPE,
)
from sgs_v2.battle_core.state_definition import StateDefinition  # noqa: E402
from sgs_v2.battle_core.state_runtime_params import (  # noqa: E402
    EmptyStateRuntimeParams,
)
from .jin_nang import JinNangStateParams  # noqa: E402
from sgs_v2.battle_core.gang_yi_integration import (  # noqa: E402
    GangYiStateParams,
)
from sgs_v2.battle_core.action_system import ActionSystem  # noqa: E402
from sgs_v2.battle_core.enums import BattlePhase  # noqa: E402
from sgs_v2.battle_core.normal_attack_followup import (  # noqa: E402
    ProbabilisticComboRuntime,
)
from sgs_v2.battle_core.pre_battle_scheduler import (  # noqa: E402
    register_pre_battle_command_processor,
    register_pre_battle_passive_processor,
    unregister_pre_battle_command_processor,
    unregister_pre_battle_passive_processor,
)
from sgs_v2.battle_core.pre_battle_order import PreBattleOrderSystem  # noqa: E402
from sgs_v2.battle_core.skill_definition import (  # noqa: E402
    ApplyStateSkillEffectSpec,
    PreparationMode,
    SkillDefinition,
    SkillType,
)
from sgs_v2.battle_core.skill_runtime import (  # noqa: E402
    EQUIPMENT_SKILL_SLOTS,
    SkillRuntime,
    SkillSlot,
    is_equipment_slot,
)
from sgs_v2.battle_core.provider_identity import SkillProviderRef  # noqa: E402
from sgs_v2.battle_core.effects import (  # noqa: E402
    ApplyStateEffect,
    EffectSourceRef,
)
from sgs_v2.battle_core.operation_identity import SourceType  # noqa: E402
from sgs_v2.battle_core.state_modifiers import (  # noqa: E402
    ATTRIBUTE_BONUS_STATE_ID,
    AttributeBonusParams,
)
from sgs_v2.battle_core.state_modifiers import (  # noqa: E402
    register_modifier_state_definitions,
)

from .activation_rules import (  # noqa: E402
    register_activation_state_definitions,
)

from .active_skills import (  # noqa: E402
    EFFECT_PLANS_KEY,
    PREPARE_KEY_SUFFIX,
    ActiveSkillScheduler,
    ArenaNormalAttackSystem,
    TriggerAwareTargetResolutionSystem,
)
from .action_executor import ActionExecutor, FEMALE_GENERALS_KEY  # noqa: E402
from .recovery_observer import install_heal_tracking  # noqa: E402
from .skill_trigger_system import SkillTriggerSystem  # noqa: E402
from .config import (  # noqa: E402
    BattleConfig,
    ConfigError,
    GeneralConfig,
    SkillSpec,
    StateSpec,
    TriggerChanceOverrideSpec,
    _DOT_STATE_IDS,
    coerce_config,
)
from .custom_skills import (  # noqa: E402
    build_apply_state_effect,
    build_prepare_plan,
    build_skill_definition,
    build_skill_plan,
)
from .special_skills import (  # noqa: E402
    PREBATTLE_SCHEDULER_KEY,
    register_special_skill,
)
from .special_states import register_special_state_definitions  # noqa: E402
from .damage_rules import (  # noqa: E402
    ArenaDamageRuleProvider,
    make_damage_rate_bonus_resolver,
    make_escort_damage_redirector,
    register_arena_state_definitions,
    register_escort_state_definition,
)
from .state_chance import (  # noqa: E402
    install_state_chance_gate,
    register_configured_effect_chance,
)
from .state_effect_gate import (  # noqa: E402
    ARENA_EFFECT_GATE_ENABLED_KEY,
    install_state_effect_gate,
)
from .pre_battle_actions import install_pre_battle_action_gate  # noqa: E402
from .reapplication import (
    DECLARATIONS_KEY,
    install_reapplication_gate,
)  # noqa: E402
from .removability import state_side  # noqa: E402
from .removal_policy import arena_removal_adapter  # noqa: E402
from .targeting import UNIT_APTITUDES_KEY, UNIT_STATS_KEY  # noqa: E402
from .scaling import ATTRIBUTE_SYSTEM_KEY, ATTRIBUTE_CACHE_GEN_KEY  # noqa: E402
from . import attribute_store  # noqa: E402
from .chance import unit_chance  # noqa: E402
from . import meters  # noqa: E402
from .deferred_damage import BARBARIANS_KEY  # noqa: E402
from .unit_labels import (  # noqa: E402
    IMMORTALS_KEY,
    WEAPON_KINDS_KEY,
    YELLOW_TURBAN_KEY,
)

_SLOTS = (
    SkillSlot.INHERENT,
    SkillSlot.LEARNED_1,
    SkillSlot.LEARNED_2,
    # v5.33（装备特技）/ v5.34（扩到 8 槽）：槽位 3..10，
    # GeneralConfig.equipment_skills 依序注册为 EQUIPMENT_1..8 的
    # SkillRuntime（触发不受伪报压制，见
    # Guide/引擎说明/VENDORED_ENGINE_NOTICE.md v5.33 / v5.34 批次）。
    SkillSlot.EQUIPMENT_1,
    SkillSlot.EQUIPMENT_2,
    SkillSlot.EQUIPMENT_3,
    SkillSlot.EQUIPMENT_4,
    SkillSlot.EQUIPMENT_5,
    SkillSlot.EQUIPMENT_6,
    SkillSlot.EQUIPMENT_7,
    SkillSlot.EQUIPMENT_8,
)
# 典藏/动态皮肤标记（unit_id → (collection, dynamic)）与战法发动率加成数组
# （skill_id → tuple[BonusSpec, ...]）；由 activation_rules / scaling /
# action_executor / skill_trigger_system 读取。
SKIN_FLAGS_KEY = "arena_skin_flags"
ACTIVATION_CHANCE_BONUS_KEY = "arena_activation_chance_bonuses"
ACTIVATION_CHANCE_MODIFIERS_KEY = "arena_activation_chance_modifiers"

# 框架自定义层数计数状态（本地口径）：掠阵（刀出如霆/枪舞如风）、
# 枪舞标记（枪舞如风当回合普攻追击门控）、箭楼（高橹连营填装计数，
# v4.96：实例数 = 剩余发射次数，发射 remove 1 层、主将每回合填装 1）。
# 虎嗔 / 长焰 已迁移为通用特殊状态（special_states 内置定义 +
# 数据 special_states 段可覆盖）。
_FRAMEWORK_STACK_STATES = (
    ("lve_zhen", "掠阵", EmptyStateRuntimeParams),
    ("gang_yi", "刚毅", GangYiStateParams),
    ("jin_nang", "锦囊", JinNangStateParams),
    ("qiang_wu_mark", "枪舞标记", EmptyStateRuntimeParams),
    ("arrow_tower", "箭楼", EmptyStateRuntimeParams),
    # v4.96 潜龙阵标记：副将可触发战法的主将效果 / 主将效果被抑制。
    ("qian_long_deputy_commander", "潜龙·副将主将效果", EmptyStateRuntimeParams),
    ("qian_long_suppress_commander", "潜龙·主将效果抑制", EmptyStateRuntimeParams),
)


def _register_framework_states(states) -> None:
    for state_id, name, params_type in _FRAMEWORK_STACK_STATES:
        if state_id in states._definitions:
            continue
        states.register_definition(
            StateDefinition(
                state_id=state_id,
                name=name,
                runtime_params_type=params_type,
            )
        )
# “仙人”武将进入战斗时的全属性加成倍率（在兵种适性调整属性之后应用）。
IMMORTAL_ATTRIBUTE_MULTIPLIER = 1.3


def _chance_key(unit_id: str, slot: SkillSlot, skill_id: str) -> str:
    return f"{unit_id}:{int(slot)}:{skill_id}"


def _make_skill_target_lock_adapter(systems):
    """v5.08（天下无双）：``redirect_skill_targets`` 的目标策略适配器。

    施放者出现在 ``arena_skill_target_lock`` 时，敌方（ENEMY 位点）目标
    required 敌方主将且保持基数——敌单体改打主将、敌群体（含随机 N 人）
    必含主将；友方/自身位点不受影响。主将不在候选集（阵亡等）时 required
    被 SkillTargetPolicy 的候选过滤自然丢弃。

    v5.14（用户口径，``target_rules``）：战法目标选择 = 混乱 > 挑拨 > 锁定——
    施放者处于混乱时不生效；单体目标且施放者有生效挑拨（来源在候选内）时
    让位给挑拨（挑拨覆盖锁定；两者必填并存会触发引擎「required 超过基数」
    的崩溃）。群体目标两者必含，互不排斥。
    """

    from sgs_v2.battle_core.skill_target_policy import (
        TargetPolicyContribution,
    )
    from sgs_v2.battle_core.target_operation import (
        TargetCardinality,
        TargetRelation,
    )

    from . import target_rules

    def _adapter(context, operation, raw_candidates):
        lock = (getattr(context, "metadata", None) or {}).get(
            target_rules.SKILL_TARGET_LOCK_KEY
        )
        if not lock or operation.actor_id not in lock:
            return None
        if operation.relation is not TargetRelation.ENEMY:
            return None
        if target_rules.actor_has_confusion(
            systems, context, operation.actor_id
        ):
            return None
        if operation.cardinality is TargetCardinality.SINGLE:
            provoke = target_rules.provoke_source_id(
                systems, context, operation.actor_id
            )
            candidate_ids = {
                (
                    candidate
                    if isinstance(candidate, str)
                    else getattr(candidate, "unit_id", None)
                )
                for candidate in raw_candidates
            }
            if provoke is not None and provoke in candidate_ids:
                return None
        actor = context.units.get(operation.actor_id)
        if actor is None:
            return None
        commander = next(
            (
                unit
                for unit in context.units.values()
                if unit.team_id != actor.team_id
                and unit.is_alive
                and getattr(unit, "lineup_position", None) is not None
                and unit.lineup_position.name == "COMMANDER"
            ),
            None,
        )
        if commander is None:
            return None
        return TargetPolicyContribution(
            required_target_ids=(commander.unit_id,),
            preserve_cardinality=True,
        )

    return _adapter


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

        v5.35（装备阶段）战前顺序：被动 → 装备特技 → 缘分 → 阵法 →
        兵种 → 指挥。装备处理器与缘分状态处理器都挂在被动阶段的自定义
        处理器列表里（引擎每阶段末尾依次调用，注册顺序即执行顺序）；
        装备属性状态与缘分状态都不注册 SkillRuntime，因此不受伪报影响。
        """

        config = self.config
        # 注册顺序 = 被动阶段自定义处理器的执行顺序：被动触发器 → 装备
        # 特技 → 缘分（v5.35 排序裁决：被动 → 装备特技 → 缘分 → 阵法 →
        # 兵种 → 指挥；缘分此前注册在 COMMAND 列表、排在指挥之后）。
        passive_processor = _stage_processor("PASSIVE")
        register_pre_battle_passive_processor(passive_processor)
        equipment_processor = _equipment_phase_processor(config)
        register_pre_battle_passive_processor(equipment_processor)
        bond_processor = None
        if any(bond.apply_states for bond in config.bonds):

            def bond_processor(ctx, systems):
                _apply_bond_states(ctx, systems, config)

            register_pre_battle_passive_processor(bond_processor)
        command_processor = _stage_processor("COMMAND")
        register_pre_battle_command_processor(command_processor)
        try:
            return self.engine.run()
        finally:
            unregister_pre_battle_passive_processor(passive_processor)
            unregister_pre_battle_passive_processor(equipment_processor)
            if bond_processor is not None:
                unregister_pre_battle_passive_processor(bond_processor)
            unregister_pre_battle_command_processor(command_processor)


def _stage_processor(skill_type: str):
    """构造某战前阶段的处理器：派发该类型战法的 PRE_BATTLE_SKILL 触发器。

    顺序与引擎原生被动 / 指挥一致（ROUND_PHASES §1）：实时速度降序 →
    同速攻击方优先（``metadata.attacker_team_id``）→ 队内主将 / 副将1 /
    副将2；同一武将的多个战法按注册顺序。v4.78 之前按注册顺序派发
    （A 队永远先于 B 队），与文档和原生路径的顺序都不一致。

    v5.35（装备阶段）：装备槽（EQUIPMENT_1..8）的 PASSIVE 战法不再由
    本处理器派发——改由 ``_equipment_phase_processor`` 在被动触发器之后
    统一派发（战前顺序：被动 → 装备特技 → 缘分 → …）。
    """

    def processor(context, systems) -> None:
        trigger_system = getattr(systems, "skill_trigger_system", None)
        if trigger_system is None:
            return
        runtimes = [
            runtime
            for runtime in context.skill_runtimes.values()
            if runtime.definition.skill_type.name == skill_type
            and not is_equipment_slot(runtime.skill_slot)
        ]
        owner_ids = {runtime.owner_id for runtime in runtimes}
        ordered_units = PreBattleOrderSystem(
            systems.attribute_system
        ).determine_order(
            context,
            units=[
                unit
                for unit in context.units.values()
                if unit.unit_id in owner_ids
            ],
        )
        for unit in ordered_units:
            for runtime in runtimes:
                if runtime.owner_id == unit.unit_id:
                    trigger_system.on_pre_battle_skill(context, runtime)

    return processor


# v5.35（装备阶段）：装备来源状态的 source_skill_id 前缀（契约 C7 沿用
# 既有约定；resolve_source_skill_type 对该前缀返回 "EQUIPMENT"）。每件
# 装备用 ``equipment:<item_id>`` 作为独立来源，属性状态按件叠加
# （modifier_conflict_rule 按 (source_id, source_skill_id, slot, 属性) 判重）。
EQUIPMENT_SOURCE_PREFIX = "equipment:"
# 装备属性状态的持续回合（整场；战法回合上限最大 50，99 即「不到期」，
# 与活力 duration: 99 同口径）。
_EQUIPMENT_ATTRIBUTE_EXPIRES_ROUND = 99


def _equipment_slot_item_names(general) -> list[str | None]:
    """按装备槽顺序返回每格特技的装备名（无法对齐的槽位为 None）。

    ``equipment_loadout`` 每件装备的 ``skills`` 按件聚簇，与
    ``equipment_skills``（展平成 EQUIPMENT_1..8）同序；手写配置没有
    loadout 时返回空列表（获得行回退为不带装备名）。
    """

    names: list[str | None] = []
    for entry in getattr(general, "equipment_loadout", ()):
        for _skill_id in entry.skills:
            names.append(entry.item_name or entry.item_id or None)
    return names


def _apply_equipment_attribute_state(
    context, systems, unit, item_id: str, item_name: str,
    attribute: str, amount: float,
) -> None:
    """把一件装备的一维白值加成施加为属性修饰状态，并出战报属性行。

    文案（契约 C9）：``{武将} 因为 {装备名} 的作用，{属性变化文本}``；
    属性变化文本沿用 report 的 ``_attribute_change_text`` 写法（如
    ``武力 +10（240.0 → 250.0）``）。六个属性维度（含政治 / 魅力——
    v5.35 返工：一律照常创建状态实例，生命周期与四维完全一致，读取走
    panel_attributes 的拉取口径）来源标装备槽（不可驱散——
    ``state_mutation.intrinsic_removable`` 对装备来源增益强制不可移除），
    ``source_skill_id`` 用 ``equipment:<item_id>`` 以便多件叠加；破坏
    （equipment_disable）生效时随装备特技一起封印、解除后自动恢复
    （intimidation_seal_support.resolve_source_provider_keys 对该前缀直接
    合成 provider 键）。
    """

    from .report import _ATTRIBUTE_LABELS, _format_attribute_delta
    from .scaling import unit_attribute_value

    attribute_key = str(attribute).lower()
    label = _ATTRIBUTE_LABELS.get(attribute_key, attribute_key)
    source_skill_id = f"{EQUIPMENT_SOURCE_PREFIX}{item_id}"
    before = unit_attribute_value(context, unit, attribute_key.upper())
    effect = ApplyStateEffect(
        state_id=ATTRIBUTE_BONUS_STATE_ID,
        owner_id=unit.unit_id,
        source_id=unit.unit_id,
        source_skill_id=source_skill_id,
        expires_round=_EQUIPMENT_ATTRIBUTE_EXPIRES_ROUND,
        expires_phase=BattlePhase.ROUND_START.value,
        runtime_params=AttributeBonusParams(
            attribute_key, float(amount), mode="flat"
        ),
        source_ref=EffectSourceRef(
            stage9_source_type=SourceType.ACTIVE_SKILL,
            source_unit_id=unit.unit_id,
            source_skill_id=source_skill_id,
            source_skill_slot=SkillSlot.EQUIPMENT_1,
        ),
        removable=False,
    )
    try:
        systems.effect_executor.execute(context, effect)
    except ValueError as exc:
        # 与缘分状态同口径：同类已存在时不重复施加。
        if "already exists on unit" not in str(exc):
            raise
        return
    after = unit_attribute_value(context, unit, attribute_key.upper())
    delta = round(float(after or 0.0) - float(before or 0.0), 1)
    _publish_pre_battle_note(
        context,
        unit,
        f"{unit.name} 因为 {item_name or item_id} 的作用，"
        f"{label} {_format_attribute_delta(delta)}"
        f"（{round(float(before or 0.0), 1)} → {round(float(after or 0.0), 1)}）",
    )


def _publish_pre_battle_note(context, unit, message: str) -> None:
    """战前准备阶段的普通战报行（属性行 / 获得行；BATTLE_NOTE 原样成行）。"""

    context.event_bus.publish(
        event_type=EventType.BATTLE_NOTE,
        phase=context.current_phase,
        round_no=context.current_round,
        actor_id=unit.unit_id,
        target_id=unit.unit_id,
        payload={"message": message},
    )


def _equipment_phase_processor(config: BattleConfig):
    """v5.35 装备阶段处理器（被动触发器之后、缘分之前运行）。

    内部三步（用户裁决 2026-12-26）：
    ① 按战前顺序给全体武将施加装备属性状态，每件装备的每个属性变化出
       一行属性行（``X 因为 装备名 的作用，…``）；
    ② 按战前顺序给全体武将出「获得特技」行，每件装备的每个特技一行
       （``X 获得 装备名 的【特技名】``；含战斗中才触发的特技）；
    ③ 按战前顺序逐武将派发其装备槽 PASSIVE 战法的战前触发
       （PRE_BATTLE_SKILL 等）——`_stage_processor("PASSIVE")` 不再派发
       装备槽。
    """

    def processor(context, systems) -> None:
        context.current_phase = BattlePhase.PRE_BATTLE.value
        # 武将 uid → GeneralConfig（装备载荷按 f"{team_id}{序号}" 回查）。
        generals_by_unit: dict[str, GeneralConfig] = {}
        for team in config.teams:
            for index, general in enumerate(team.generals):
                if not general.equipment_loadout and not general.equipment_skills:
                    continue
                unit = context.units.get(f"{team.team_id}{index + 1}")
                if unit is not None:
                    generals_by_unit[unit.unit_id] = general
        ordered_units = PreBattleOrderSystem(
            systems.attribute_system
        ).determine_order(
            context,
            units=[
                unit
                for unit in context.units.values()
                if unit.unit_id in generals_by_unit
            ],
        )
        # ① 装备属性状态 + 属性行。
        for unit in ordered_units:
            general = generals_by_unit[unit.unit_id]
            for entry in general.equipment_loadout:
                for attribute, amount in entry.attributes:
                    _apply_equipment_attribute_state(
                        context,
                        systems,
                        unit,
                        entry.item_id,
                        entry.item_name,
                        attribute,
                        amount,
                    )
        # ② 获得特技行（每个特技一行；含无战前效果、战斗中才触发的）。
        for unit in ordered_units:
            general = generals_by_unit[unit.unit_id]
            slot_names = _equipment_slot_item_names(general)
            for offset, spec in enumerate(general.equipment_skills):
                runtime = context.skill_runtimes.get(
                    unit.unit_id, SkillSlot(3 + offset)
                )
                skill_name = (
                    runtime.definition.name
                    if runtime is not None
                    else (spec.name or spec.skill_id)
                )
                item_name = (
                    slot_names[offset]
                    if offset < len(slot_names)
                    else None
                )
                if item_name:
                    message = (
                        f"{unit.name} 获得 {item_name} 的【{skill_name}】"
                    )
                else:
                    message = f"{unit.name} 获得【{skill_name}】"
                _publish_pre_battle_note(context, unit, message)
        # ③ 装备槽战前触发派发（战前顺序 → 槽位顺序）。
        trigger_system = getattr(systems, "skill_trigger_system", None)
        if trigger_system is None:
            return
        for unit in ordered_units:
            for slot in sorted(EQUIPMENT_SKILL_SLOTS):
                runtime = context.skill_runtimes.get(unit.unit_id, slot)
                if (
                    runtime is not None
                    and runtime.definition.skill_type is SkillType.PASSIVE
                ):
                    trigger_system.on_pre_battle_skill(context, runtime)

    return processor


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
        # v5.38：典藏 / 动态进入运行态，供有效进阶数（进阶增减伤 / 治疗加成）
        # 读取；metadata[SKIN_FLAGS_KEY] 照旧供战法来源加成（R5 不纳入）使用。
        collection_skin=general.collection_skin,
        dynamic_skin=general.dynamic_skin,
    )


_TROOP_TYPE_LABELS = {
    "CAVALRY": "骑兵",
    "SHIELD": "盾兵",
    "BOW": "弓兵",
    "SPEAR": "枪兵",
    "SIEGE": "器械",
}


def _format_attribute_number(value: float) -> str:
    text = f"{float(value):.1f}"
    return text.rstrip("0").rstrip(".")


def _build_aptitude_notes(
    config: BattleConfig, units: dict[str, UnitRuntime]
) -> tuple[str, ...]:
    """战前准备阶段的兵种适性缩放明细（仙人倍率在适性之后生效）。"""

    notes: list[str] = []
    for team in config.teams:
        for index, general in enumerate(team.generals):
            unit = units[f"{team.team_id}{index + 1}"]
            if general.troop_type is None:
                continue
            aptitude = (
                general.aptitudes.get(general.troop_type)
                or general.troop_aptitude
            )
            multiplier = (
                config.aptitude_rates.get(aptitude, 1.0) if aptitude else 1.0
            )
            immortal_multiplier = (
                IMMORTAL_ATTRIBUTE_MULTIPLIER if general.immortal else 1.0
            )
            parts = []
            for key, label in (
                ("attack", "武力"),
                ("defense", "统率"),
                ("speed", "速度"),
                ("intelligence", "智力"),
            ):
                base = getattr(general, key, None)
                if base is None:
                    continue
                parts.append(
                    f"{label} {_format_attribute_number(base)}"
                    f"→{_format_attribute_number(getattr(unit, key))}"
                )
            aptitude_text = f"适性 {aptitude}" if aptitude else "无适性加成"
            line = (
                f"{unit.name} "
                f"以{_TROOP_TYPE_LABELS.get(general.troop_type, general.troop_type)}出战"
                f"（{aptitude_text}）：{'、'.join(parts)}"
            )
            if general.immortal:
                line += "；仙人全属性 ×1.3（在适性之后生效）"
            notes.append(line)
    return tuple(notes)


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
            # v5.35（装备阶段返工）：政治 / 魅力基值写入运行态字段，引擎
            # AttributeSystem / 状态生命周期快照据此计算实时值（基值 +
            # 生效中的属性状态合计）。与快照表同源、同乘仙人倍率。
            unit.charisma = stats[unit.unit_id]["charisma"]
            unit.politics = stats[unit.unit_id]["politics"]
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


def _build_pre_battle_bases(config: BattleConfig) -> dict[str, dict]:
    """战前基础值：武将面板白值（等级/进阶/加点），不含适性/仙人。

    百分比属性状态在战前准备阶段（PRE_BATTLE）施加时冻结该基数；
    战斗基础值（适性/仙人/战前战法改变后）由引擎在开战前快照。
    """

    bases: dict[str, dict] = {}
    for team in config.teams:
        for index, general in enumerate(team.generals):
            bases[f"{team.team_id}{index + 1}"] = {
                "attack": float(general.attack),
                "defense": float(general.defense),
                "speed": float(general.speed),
                "intelligence": float(general.intelligence or 0.0),
                "charisma": float(general.charisma or 0.0),
                "politics": float(general.politics or 0.0),
            }
    return bases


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


def _register_prepare_phase(
    context: BattleContext, unit_id: str, spec: SkillSpec, key: str
) -> None:
    """登记准备战法第一段（prepare_effects）的执行计划（v4.81）。"""

    prepare_plan = build_prepare_plan(spec)
    if prepare_plan is None:
        return
    prepare_key = f"{key}{PREPARE_KEY_SUFFIX}"
    context.metadata.setdefault(EFFECT_PLANS_KEY, {})[prepare_key] = prepare_plan


REMOVABLE_ROLL_RULES_KEY = "arena_removable_roll_rules"
PREPARE_HASTEN_RULES_KEY = "arena_prepare_hasten_rules"


def _install_removable_roll_gate(systems, context: BattleContext) -> None:
    """登记"施加状态时掷骰覆盖 removable"修饰器（功不唐捐口径）。

    规则来自 metadata（``_register_skills`` 按 spec 登记）：来源单位匹配、
    状态 side 匹配且 effect.removable 不为显式 False 时掷骰——成功返回
    False（不可清除），失败返回 None（不更改）。战法 provider 被压制
    （如伪报）时不生效。
    """

    rules = context.metadata.get(REMOVABLE_ROLL_RULES_KEY) or []
    if not rules:
        return
    provider_policy = getattr(systems, "provider_validity_policy", None)

    def modifier(ctx, effect):
        if getattr(effect, "removable", None) is False:
            return None
        for rule in rules:
            if rule["unit_id"] != effect.source_id:
                continue
            min_round = rule.get("min_round")
            if min_round is not None and ctx.current_round < min_round:
                continue
            if rule["side"] != state_side(
                effect.state_id, effect.runtime_params
            ):
                continue
            if provider_policy is not None:
                decision = provider_policy.evaluate_provider(
                    ctx,
                    SkillProviderRef(
                        rule["unit_id"], rule["slot"], rule["skill_id"]
                    ),
                )
                if not decision.valid:
                    continue
            # v4.61：抗清除概率支持 scaling / cap / floor（按规则持有者属性）。
            chance = unit_chance(
                ctx,
                ctx.get_unit(rule["unit_id"]),
                rule["chance"],
                rule.get("scaling"),
                floor=rule.get("floor"),
                cap=rule.get("cap"),
            )
            if ctx.random.chance(chance):
                return False
        return None

    systems.effect_executor.register_state_application_modifier(modifier)


def _apply_trigger_chance_overrides(
    spec: SkillSpec,
    overrides: tuple[TriggerChanceOverrideSpec, ...],
) -> SkillSpec:
    """v5.35（玉玺，望族）：把特技声明的触发器概率覆盖落到本战法上。

    只影响本武将本场注册的触发器绑定（replace 出新 spec，不改全局战法库
    的共享解析结果）；trigger_index 越界直接报中文错。
    """

    triggers = list(spec.triggers)
    for override in overrides:
        if override.trigger_index >= len(triggers):
            raise ConfigError(
                f"战法 {spec.skill_id} 的触发器概率覆盖越界："
                f"trigger_index={override.trigger_index}"
                f"（该战法共 {len(triggers)} 条触发器）"
            )
        triggers[override.trigger_index] = replace(
            triggers[override.trigger_index], chance=override.chance
        )
    return replace(spec, triggers=tuple(triggers))


def _register_skills(
    context: BattleContext, config: BattleConfig, systems=None
) -> None:
    for team in config.teams:
        for index, general in enumerate(team.generals):
            unit_id = f"{team.team_id}{index + 1}"
            slot_skill_pairs = list(general.slot_skills())
            # v5.35（玉玺，望族）：先收集全部槽位（装备特技）声明的触发器
            # 概率覆盖；自带槽先注册也不受顺序影响。
            chance_overrides: dict[str, list[TriggerChanceOverrideSpec]] = {}
            for _, slot_spec in slot_skill_pairs:
                for override in slot_spec.trigger_chance_overrides or ():
                    chance_overrides.setdefault(override.skill_id, []).append(
                        override
                    )
            for slot_index, spec in slot_skill_pairs:
                slot = _SLOTS[slot_index]
                declared = chance_overrides.get(spec.skill_id)
                if declared:
                    spec = _apply_trigger_chance_overrides(
                        spec, tuple(declared)
                    )
                definition = build_skill_definition(spec)
                plan = build_skill_plan(spec)
                if spec.skill_type in {"TROOP", "FORMATION"}:
                    register_special_skill(spec, definition)
                runtime = SkillRuntime(definition, unit_id, slot)
                key = _chance_key(unit_id, slot, definition.skill_id)
                if spec.cooldown_rounds:
                    context.metadata.setdefault(
                        "arena_skill_cooldowns", {}
                    )[key] = spec.cooldown_rounds
                if spec.activation_chance_bonus:
                    # 发动率来源加成数组按战法 ID 登记（引擎 SkillDefinition
                    # 不承载该字段，由框架 effective_activation_chance 读取）。
                    context.metadata.setdefault(
                        ACTIVATION_CHANCE_BONUS_KEY, {}
                    )[definition.skill_id] = spec.activation_chance_bonus
                if (
                    spec.activation_chance_scaling is not None
                    or spec.activation_chance_cap is not None
                    or spec.activation_chance_floor is not None
                ):
                    # 发动率的 scaling / cap / floor（v4.61）按战法 ID 登记，
                    # 每次发动判定按持有者实时属性求值。
                    context.metadata.setdefault(
                        ACTIVATION_CHANCE_MODIFIERS_KEY, {}
                    )[definition.skill_id] = {
                        "scaling": spec.activation_chance_scaling,
                        "cap": spec.activation_chance_cap,
                        "floor": spec.activation_chance_floor,
                    }
                if spec.prepare_hasten is not None:
                    # 奇兵间道口径：持有者发动准备战法时判定成功 → 跳过
                    # 等待（准备减 1 回合）。按持有者登记（active_skills
                    # 在准备开始那一刻读取并掷骰）。
                    context.metadata.setdefault(
                        PREPARE_HASTEN_RULES_KEY, {}
                    )[unit_id] = {
                        "chance": spec.prepare_hasten.chance,
                        "scaling": spec.prepare_hasten.scaling,
                        "cap": spec.prepare_hasten.cap,
                        "floor": spec.prepare_hasten.floor,
                    }
                if spec.removable_roll is not None:
                    # 抗清除掷骰规则（功不唐捐口径）：按来源单位登记，
                    # EffectExecutor 施加状态前统一查表。
                    context.metadata.setdefault(
                        REMOVABLE_ROLL_RULES_KEY, []
                    ).append(
                        {
                            "unit_id": unit_id,
                            "skill_id": definition.skill_id,
                            "slot": slot,
                            "side": spec.removable_roll.side,
                            "chance": spec.removable_roll.chance,
                            "scaling": spec.removable_roll.scaling,
                            "cap": spec.removable_roll.cap,
                            "floor": spec.removable_roll.floor,
                            "min_round": spec.removable_roll.min_round,
                        }
                    )
                context.metadata.setdefault(EFFECT_PLANS_KEY, {})[key] = plan
                _register_prepare_phase(context, unit_id, spec, key)
                trigger_system = getattr(systems, "skill_trigger_system", None) if systems is not None else None
                if trigger_system is not None and spec.triggers:
                    trigger_system.register(
                        unit_id, spec.skill_id, slot, spec.triggers
                    )
                _register_reapply_declarations(
                    context,
                    unit_id=unit_id,
                    skill_id=definition.skill_id,
                    spec=spec,
                )
                context.skill_runtimes.register(runtime)


def _iter_state_specs(obj):
    """递归收集一个战法声明里的全部 StateSpec（触发器动作 / 分支 / 候选）。"""

    from .config import StateSpec as _StateSpec

    if isinstance(obj, _StateSpec):
        yield obj
        for candidate in obj.state_candidates or ():
            yield from _iter_state_specs(candidate)
        return
    if isinstance(obj, (list, tuple)):
        for item in obj:
            yield from _iter_state_specs(item)
        return
    if isinstance(obj, _StateSpec):
        pass  # 已在上面返回
    for name in (
        "triggers", "states", "prepare_effects",
        "actions", "failure_actions", "on_max_fires_actions",
        "per_target_actions", "branches", "template_actions",
        "condition_filter", "fallback",
    ):
        value = getattr(obj, name, None)
        if value:
            yield from _iter_state_specs(value)


def _register_reapply_declarations(context, *, unit_id, skill_id, spec) -> None:
    """登记重施声明（v4.62）：声明了叠加方式 / 可刷新的状态。

    reapplication 闸门按（施加者, 战法, 状态）查表——战法描述特意声明
    可叠加 / 可刷新时覆盖该状态的默认重施规则。
    """

    table = None
    for state in _iter_state_specs(spec):
        declared = state.stack_mode in ("accumulate", "instance") or (
            state.refreshable
        )
        if not declared:
            continue
        if table is None:
            table = context.metadata.setdefault(DECLARATIONS_KEY, {})
        table[(unit_id, skill_id, state.state_id)] = {
            "stack_mode": state.stack_mode,
            "refreshable": state.refreshable,
        }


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
                    # 缘分状态的施加概率同样支持 scaling / cap / floor（v4.61）。
                    bond_chance = unit_chance(
                        context,
                        unit,
                        state.chance,
                        state.chance_scaling,
                        floor=state.chance_floor,
                        cap=state.chance_cap,
                    )
                    if bond_chance <= 0.0:
                        continue
                    if bond_chance < 1.0 and not context.random.chance(
                        bond_chance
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
    _register_framework_states(context.states)
    register_arena_state_definitions(context.states)
    register_escort_state_definition(context.states)
    register_activation_state_definitions(context.states)
    register_modifier_state_definitions(context.states)
    register_special_state_definitions(context.states)
    install_state_effect_gate()
    context.metadata[ARENA_EFFECT_GATE_ENABLED_KEY] = True
    context.metadata[UNIT_STATS_KEY] = unit_stats
    context.metadata[UNIT_APTITUDES_KEY] = unit_aptitudes
    # 同速决胜：攻击方优先（引擎 PreBattleOrderSystem / ActionOrderSystem
    # 读取）。第一支队伍是攻击方；不写时战前排序遇到跨队同速会直接抛错
    # （v4.78 起战前触发器也按速度排序，必须有这个元数据）。
    if config.teams:
        context.metadata["attacker_team_id"] = config.teams[0].team_id
    # 每队战法类型计数（v4.55 国之桢干 rate_count）：自带 + 携带按人次计。
    team_skill_type_counts: dict[str, dict[str, int]] = {}
    for team in config.teams:
        counter: dict[str, int] = {}
        for general in team.generals:
            for skill in general.skills:
                skill_type = (skill.skill_type or "").upper()
                if not skill_type:
                    continue
                counter[skill_type] = counter.get(skill_type, 0) + 1
        team_skill_type_counts[team.team_id] = counter
    context.metadata["arena_team_skill_type_counts"] = team_skill_type_counts
    context.metadata["pre_battle_base_attributes"] = _build_pre_battle_bases(
        config
    )
    context.metadata["pre_battle_attribute_notes"] = _build_aptitude_notes(
        config, units
    )
    context.metadata["arena_active_bonds"] = active_bonds
    context.metadata[SKIN_FLAGS_KEY] = {
        f"{team.team_id}{index + 1}": (
            general.collection_skin,
            general.dynamic_skin,
        )
        for team in config.teams
        for index, general in enumerate(team.generals)
    }
    context.metadata["arena_command_cost"] = {
        f"{team.team_id}{index + 1}": general.command_cost
        for team in config.teams
        for index, general in enumerate(team.generals)
        if general.command_cost is not None
    }
    # “蛮族”武将（unit_id 集合）：供兵种战法按阵容判定（象兵延后结算加成）。
    context.metadata[BARBARIANS_KEY] = frozenset(
        f"{team.team_id}{index + 1}"
        for team in config.teams
        for index, general in enumerate(team.generals)
        if general.barbarian
    )
    # “女性”武将（unit_id 集合，v4.96 魅惑）：general.gender 标签经
    # web_data / 命令行配置透传到这里，分支条件 owner_gender 按集合判定。
    context.metadata[FEMALE_GENERALS_KEY] = frozenset(
        f"{team.team_id}{index + 1}"
        for team in config.teams
        for index, general in enumerate(team.generals)
        if general.gender == "FEMALE"
    )
    # “黄巾军”武将（unit_id 集合，v5.35 契约 C3 道纲）：general.yellow_turban
    # 标签经配置透传到这里，unit_labels.unit_has_label 按集合判定。
    context.metadata[YELLOW_TURBAN_KEY] = frozenset(
        f"{team.team_id}{index + 1}"
        for team in config.teams
        for index, general in enumerate(team.generals)
        if general.yellow_turban
    )
    # “仙人”武将（unit_id 集合，v5.35 契约 C3 道纲 / 奇门）：
    # general.immortal 标签（仙人本身的 ×1.3 属性倍率照旧在属性构建处
    # 生效，与本集合无关）。
    context.metadata[IMMORTALS_KEY] = frozenset(
        f"{team.team_id}{index + 1}"
        for team in config.teams
        for index, general in enumerate(team.generals)
        if general.immortal
    )
    # 武器种类表（v5.39 P1「武器种类」）：unit_id → 武器种类 id，只登记
    # equipment_loadout 里带 weapon_kind 的武将（config 解析期已保证每
    # 人最多一件；一人多条时取第一件），分支条件 owner_weapon_kind 经
    # unit_labels.unit_weapon_kind 读取，未登记 = 未装备（"none"）。
    weapon_kinds: dict[str, str] = {}
    for team in config.teams:
        for index, general in enumerate(team.generals):
            unit_id = f"{team.team_id}{index + 1}"
            for entry in getattr(general, "equipment_loadout", ()) or ():
                kind = getattr(entry, "weapon_kind", None)
                if kind and unit_id not in weapon_kinds:
                    weapon_kinds[unit_id] = kind
    context.metadata[WEAPON_KINDS_KEY] = weapon_kinds

    rule_provider = ArenaDamageRuleProvider(
        counter_matrix=_build_counter_matrix(config)
    )
    systems = BattleSystems(damage_rule_provider=rule_provider)
    # 实时属性口径（2026-11-28）：把引擎 AttributeSystem 登记进 context，
    # scaling.unit_attribute_value 由此读含属性增减状态的实际值。
    context.metadata[ATTRIBUTE_SYSTEM_KEY] = systems.attribute_system
    # 实时属性/状态评估缓存失效钩子：包装状态注册表的物理变更（add /
    # replace / remove）——任何状态落地、刷新、到期、净化、转移都会经过
    # 注册表，比订阅事件更底层、无遗漏（states.remove 不发布事件）。
    def _invalidate_attribute_cache() -> None:
        context.metadata[ATTRIBUTE_CACHE_GEN_KEY] = (
            context.metadata.get(ATTRIBUTE_CACHE_GEN_KEY, 0) + 1
        )
        # 实时属性明文存储（v4.87）：状态物理变更（add / replace / remove
        # ——落地、刷新、到期、净化、转移、不发事件的物理删除）同时触发
        # 全场重算并写入 UnitRuntime.realtime_attributes。
        attribute_store.recompute_all(context, systems)

    for _method_name in ("add", "replace", "remove"):
        _original = getattr(context.states, _method_name)

        def _make_wrapped(original_method):
            def wrapped(*args, **kwargs):
                # 先落地再重算（v4.87 时序）：push 模型的重算必须读到
                # 刚刚落地/移除的状态——世代递增（评估缓存失效）先后
                # 无所谓，明文存储重算必须在物理变更之后。
                result = original_method(*args, **kwargs)
                _invalidate_attribute_cache()
                return result

            return wrapped

        setattr(context.states, _method_name, _make_wrapped(_original))
    # 明文存储：首算写入 + 阵亡钩子（施加者阵亡使其指挥类属性状态
    # 评估期失效——不物理移除，需事件触发重算）。
    attribute_store.install_attribute_store(context, systems)
    systems.state_removal_policy.register_rule_adapter(arena_removal_adapter)
    rule_provider.bind(systems)
    # 伤害率加成（v4.79 虎嗔 damage_rate_taken_up）：目标侧"受到伤害时伤害
    # 率提高"按实时层数与伤害率加减后统一缩放（引擎 hook，builder 注入）。
    systems.damage_system.set_damage_rate_bonus_resolver(
        make_damage_rate_bonus_resolver(systems)
    )
    # 护卫（v5.09 舍身卫主）：伤害目标重定向器——规避掷点之后、抵御之前
    # 咨询（引擎两段编排），护卫有效即把伤害目标转移为护卫来源。
    systems.damage_system.set_damage_target_redirector(
        make_escort_damage_redirector(systems)
    )
    systems.action_executor = ActionExecutor(context, systems)
    systems.skill_trigger_system = SkillTriggerSystem(context, systems)
    # v5.08（天下无双）：主动战法敌方目标锁定敌方主将——redirect_skill_targets
    # 动作把施放者写入 metadata 锁，这里注册的 SkillTargetPolicy 规则适配器
    # 在目标解析时读取：敌单体 required=主将（preserve_cardinality 保持基数）、
    # 敌群体必含主将、友方/自身位点不动（适配器返回 None）。主将不在候选
    # （阵亡/不可选）时 required 被候选集过滤，锁定自然无效。
    # v5.14：混乱 > 挑拨 > 锁定——施放者混乱时不生效，单体且有挑拨时让位。
    systems.skill_target_policy.register_rule_adapter(
        _make_skill_target_lock_adapter(systems)
    )
    # 治疗观察器：统计溢出治疗量 + 派发 UNIT_HEALED（离月等战法依赖）。
    install_heal_tracking(systems, context, systems.skill_trigger_system)
    # 铁索连环：注入伤害/治疗执行入口（反馈走完整伤害管线 + 尾部治疗）。
    systems.chain_system.attach_runtime(
        effect_executor=systems.effect_executor,
        damage_coordinator=systems.damage_instance_coordinator,
    )

    # 累计量记账（v4.59，meters.py）：伤害事件订阅在 install 内注册；
    # 状态施加/刷新与治疗记账分别由 meters.install 与治疗观察器完成。
    meters.install(context)

    # DOT 伤害类型覆盖（本地口径）：如水淹七军的水攻为兵刃伤害。
    # 引擎 continuous_damage_basis_producer 在冻结基座时读取本映射。
    # 覆盖来源包括 apply_states 与触发器动作内的状态施加（递归收集）。
    # 注意 conditional 的模板动作存放在 template_actions（分支只带 overrides
    # 的写法，如水淹七军主将 108%/副将 96%）——漏收会让覆盖静默失效，水攻
    # 曾因此长期按默认谋略路由结算（2026-11-26 修复）。
    # v5.16：再补 patched_actions（分支 overrides 合并后的动作）与 follow_up
    # （damage 的附加动作）——经这两条路施加的持续伤害状态此前漏收。
    def _collect_state_specs(container, collected):
        for entry in container:
            if isinstance(entry, StateSpec):
                collected.append(entry)
                continue
            attrs = (
                "actions",
                "branches",
                "failure_actions",
                "on_max_fires_actions",
                "per_target_actions",
                "template_actions",
                "patched_actions",
                "follow_up",
            )
            for attr in attrs:
                for nested in getattr(entry, attr, ()) or ():
                    _collect_state_specs([nested], collected)

    dot_overrides = {}
    for team in config.teams:
        for general in team.generals:
            for spec in general.skills:
                state_specs = list(spec.states)
                state_specs.extend(spec.prepare_effects.states if spec.prepare_effects else [])
                # v5.23：顶层施放动作也收集（十面埋伏：顶层 group →
                # rebellion 的 HIGHER_OF 哨兵此前漏收——其状态施加在
                # ACTIVE 施放动作里，不在 apply_states / 触发器容器）。
                _collect_state_specs(spec.actions, state_specs)
                for trigger in spec.triggers:
                    _collect_state_specs(trigger.actions, state_specs)
                    _collect_state_specs(trigger.failure_actions, state_specs)
                    _collect_state_specs(trigger.on_max_fires_actions, state_specs)
                    _collect_state_specs(trigger.per_target_actions, state_specs)
                for state in state_specs:
                    if state.damage_type and state.state_id in _DOT_STATE_IDS:
                        # v5.23（十面埋伏）：DOT 状态 damage_type 允许写
                        # HIGHER_OF_ATTACK_AND_INTELLIGENCE——枚举没有该成员，
                        # 原样存哨兵字符串，引擎 producer 在施加时按攻方
                        # 武力/智力较高者路由（同叛逃默认路由）。
                        if state.damage_type == DOT_HIGHER_OF_DAMAGE_TYPE:
                            dot_overrides[
                                f"{spec.skill_id}:{state.state_id}"
                            ] = DOT_HIGHER_OF_DAMAGE_TYPE
                        else:
                            dot_overrides[
                                f"{spec.skill_id}:{state.state_id}"
                            ] = DamageType[state.damage_type]
    if dot_overrides:
        context.metadata["arena_dot_damage_types"] = dot_overrides
    original_reaction_port = getattr(
        systems.state_lifecycle_system, "reaction_port", None
    )
    trigger_system = systems.skill_trigger_system
    context.event_bus.subscribe(
        EventType.DAMAGE_DEALT, trigger_system.on_damage_dealt
    )
    # v5.11（持节镇西）：伤害前双事件——引擎在算术公式读属性前发布
    # BEFORE_DAMAGE，这里拆派 BEFORE_DAMAGE_DEALT（subject=攻击者，
    # trigger_target=攻击者）/ BEFORE_DAMAGE_RECEIVED（subject=受击者，
    # trigger_target=受击者）——触发器施加的属性 buff 经 push 重算同步
    # 影响本次伤害。
    context.event_bus.subscribe(
        EventType.BEFORE_DAMAGE, trigger_system.on_damage_before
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
    # v4.73：挂到 systems 上供动作执行器使用（force_cast 动作需要调度器的
    # 强制发动入口；此前调度器只经 metadata 取）。
    systems.active_skill_scheduler = scheduler
    _register_skills(context, config, systems)
    install_state_chance_gate(systems, context)
    install_reapplication_gate(systems, context)
    install_pre_battle_action_gate(systems, context)
    _install_removable_roll_gate(systems, context)
    _install_active_skill_dispatch(systems, scheduler)
    # v4.82：通用 uses（生效次数）账本与消费（增减伤/会心族，每笔伤害后扣）
    # 与 track_damage_taken 累计账本（施加/刷新清零重记）。
    from .state_uses import (
        install_state_uses_gate,
        install_tracked_damage_gate,
    )

    install_state_uses_gate(systems, context)
    install_tracked_damage_gate(systems, context)

    engine = BattleEngine(context=context, systems=systems)

    return ArenaBattle(
        config=config,
        context=context,
        systems=systems,
        scheduler=scheduler,
        engine=engine,
        seed=seed,
    )

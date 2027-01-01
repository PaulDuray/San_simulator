# -*- coding:utf-8 -*-
"""action_executor - 执行 JSON 扩展动作与触发器效果。

支持旧模型 ``DamageSpec`` / ``StateSpec`` / ``RecoverySpec``，以及属性修改、
偷取、目标组、随机重复、条件分支、驱散与状态复制。所有写入都经过引擎的
``effect_executor``，不绕过伤害公式、伤兵池与状态生命周期。
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace

from sgs_v2.battle_core.effects import (
    ApplyStateEffect,
    DamageEffect,
    EffectSourceRef,
    RecoverEffect,
)
from sgs_v2.battle_core.gang_yi_integration import ADMISSION_VERDICTS_KEY

# 目标稳定编号表：{unit_id: 序号}（施加组批次号按目标编号配对，见
# ActionExecutor._admission_scope）。
ADMISSION_TARGET_NUMBERS_KEY = "arena_admission_target_numbers"

# “女性”武将（unit_id 集合，v4.96 魅惑）：builder 从 general.gender 标签
# 写入；分支条件 owner_gender 按集合判定。
FEMALE_GENERALS_KEY = "arena_general_females"

# 状态施加修饰器（v5.35，register_state_modifier 动作登记）：
# {unit_id: [modifier dict, ...]}。施加点（目标改写 / 持续回合增量 /
# 效果判定 / 施加概率 / 幅度乘子）按 unit_id 读取。
STATE_MODIFIERS_KEY = "arena_state_modifiers"
# 修饰器 skill_slot 过滤的槽位号映射（SkillSlot.INHERENT=0、LEARNED_1/2=1/2）。
_MODIFIER_SLOT_NUMBERS = {"INHERENT": 0, "LEARNED_1": 1, "LEARNED_2": 2}
from sgs_v2.battle_core.enums import (
    BattlePhase,
    DamageCalculationBasis,
    DamageSourceType,
    DamageType,
    LineupPosition,
)
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.operation_identity import SourceType
from sgs_v2.battle_core.recovery_system import RecoveryModifierPolicy
from sgs_v2.battle_core.skill_runtime import SkillSlot
from sgs_v2.battle_core.stage9_integerization import ExactRatio
from sgs_v2.battle_core.stage11_state_params import AlertStateParams, LifeStealStateParams
from sgs_v2.battle_core.state_modifiers import (
    ATTRIBUTE_BONUS_STATE_ID,
    AttributeBonusParams,
    BoundedAttributeBonusParams,
)
from sgs_v2.battle_core.treatment_formula import TreatmentModifierSnapshot
from sgs_v2.battle_core.unit import effective_advancement_stars

from .action_specs import (
    AdvantageStateActionSpec,
    AttributeActionSpec,
    CancelActiveSkillActionSpec,
    EchoSkillDamageActionSpec,
    EchoSkillActionActionSpec,
    HealByDamageActionSpec,
    RemoveStateActionSpec,
    SettleDotActionSpec,
    CleanseActionSpec,
    ConditionalActionSpec,
    CopyStateActionSpec,
    ForceCastActionSpec,
    DispelActionSpec,
    DistributeStateActionSpec,
    GroupActionSpec,
    NormalAttackActionSpec,
    DuelActionSpec,
    RedirectNormalAttackActionSpec,
    RedirectSkillTargetsActionSpec,
    RepeatActionSpec,
    RepeatPerDotTypeActionSpec,
    StackLayerDamageActionSpec,
    StealActionSpec,
    TransferActionSpec,
    sum_bonuses,
)
from .config import (
    ARENA_MODIFIER_STATE_IDS,
    HIGHEST_ATTRIBUTE_KEYWORD,
    NATIVE_CHANCE_FIELDS,
    CleanseSpec,
    DamageSpec,
    DispelSpec,
    LabelAttributeSpec,
    LoseTroopsActionSpec,
    RecoverySpec,
    RegisterStateModifierActionSpec,
    StateSpec,
)
from .deferred_damage import apply_non_damage_loss
from .removability import CONTROL_STATE_IDS, state_side
from .state_chance import ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY
from .state_effect_gate import register_instance_effect_chance
from .reapplication import declaration_for, immunity_blocked_by, reapply_blocked
from .custom_skills import effect_chance_in_params
from .special_states import (
    SpecialStateParams,
    build_special_state_params,
    get_special_state_def,
    resolve_transfer_target_ids,
    special_state_scaling_attributes,
)
from .state_mutation import (
    MutationKind,
    MutationRequest,
    permission_granted,
    remove_instance,
    state_unit_key,
)
from .scaling import (
    effective_unit_attribute_value,
    scaling_factor,
    scaling_group_value,
    unit_attribute_value,
    unit_base_attribute_value,
)
from .chance import chance_factor_sum, resolve_chance, unit_chance
from .unit_labels import unit_weapon_kind  # v5.39 P1：owner_weapon_kind 求值
from . import meters
from .targeting import parse_arena_target, select_targets

# 持续伤害状态类别（与引擎持续伤害结算通道的口径一致）。
_DOT_TYPE_STATE_IDS = frozenset(
    {"burn", "flood", "poison", "rout", "sandstorm", "rebellion"}
)


_ATTRIBUTE_ALIASES = {
    "attack": "ATTACK",
    "defense": "DEFENSE",
    "speed": "SPEED",
    "intelligence": "INTELLIGENCE",
    "charisma": "CHARISMA",
    "politics": "POLITICS",
}


def _alive(unit) -> bool:
    return bool(getattr(unit, "is_alive", False))


def _skill_type_by_name(name: str):
    """引擎 ``SkillType`` 枚举（延迟导入，避免模块顶层新增引擎依赖）。"""

    from sgs_v2.battle_core.skill_definition import SkillType

    return SkillType[str(name).upper()]


# 与 builder.py 中的 metadata 键保持一致。
SKIN_FLAGS_KEY = "arena_skin_flags"


def _bonus_total(bonuses, context, unit) -> float:
    """求一个来源加成数组的总贡献（进阶 + 典藏 + 动态）。"""

    if not bonuses:
        return 0.0
    flags = (getattr(context, "metadata", None) or {}).get(SKIN_FLAGS_KEY)
    collection_skin, dynamic_skin = (flags or {}).get(
        getattr(unit, "unit_id", None), (False, False)
    )
    return sum_bonuses(
        bonuses,
        advancement_stars=float(
            getattr(unit, "advancement_stars", 0) or 0
        ),
        collection_skin=collection_skin,
        dynamic_skin=dynamic_skin,
    )


def _arena_params_type():
    """延迟导入，避免 action_executor ↔ damage_rules 的循环依赖。"""

    from .damage_rules import ArenaModifierParams

    return ArenaModifierParams


def _side_units(context, actor, side: str) -> list:
    if side == "ENEMY":
        values = [u for u in context.units.values() if u.team_id != actor.team_id]
    elif side == "ALLY":
        values = [
            u
            for u in context.units.values()
            if u.team_id == actor.team_id and u.unit_id != actor.unit_id
        ]
    elif side == "TEAM":
        values = [u for u in context.units.values() if u.team_id == actor.team_id]
    elif side == "OTHER":
        values = [u for u in context.units.values() if u.unit_id != actor.unit_id]
    else:
        values = []
    return [u for u in values if _alive(u)]


# 突击战法（v4.67）动作段缺省目标为本次突击目标的动作类型：伤害 / 施加
# 状态。治疗（recovery / heal_by_damage）与属性增减 / 偷取仍缺省 SELF——
# 突击战法里给自身加增益须显式写 "target": "SELF"。
_ASSAULT_DEFAULT_TARGET_SPECS = (DamageSpec, StateSpec)


def _assault_default_targets(actions):
    """把未写 target 的伤害 / 施加状态动作的目标改写为 TRIGGER_TARGET。"""

    patched = []
    changed = False
    for action in actions:
        if (
            isinstance(action, _ASSAULT_DEFAULT_TARGET_SPECS)
            and not getattr(action, "target_mode", None)
        ):
            action = replace(action, target_mode="TRIGGER_TARGET")
            changed = True
        patched.append(action)
    return patched if changed else actions


# “提高目标的最高属性”（v4.70，attribute: "highest"）：四维战斗属性的判定
# 顺序，与 HIGHEST_ATTRIBUTE 缩放同口径（实时值；并列取本顺序第一项）。
_HIGHEST_ATTRIBUTE_ORDER = ("ATTACK", "DEFENSE", "SPEED", "INTELLIGENCE")


def _highest_combat_attribute(context, target, attribute_system) -> str:
    """目标四维战斗属性里当前实时值最高的一项（小写属性名，供属性状态用）。"""

    best_name = None
    best_value = None
    for name in _HIGHEST_ATTRIBUTE_ORDER:
        value = effective_unit_attribute_value(
            context, target, name, attribute_system
        )
        if best_value is None or value > best_value:
            best_name, best_value = name, value
    return best_name.lower()


def _select_action_targets(
    context,
    actor,
    target_mode: str | None,
    *,
    count_min: int = 1,
    count_max: int = 1,
    forced_targets=None,
    trigger_target=None,
    event_actor=None,
):
    targets = _select_action_targets_base(
        context, actor, target_mode,
        count_min=count_min, count_max=count_max,
        forced_targets=forced_targets, trigger_target=trigger_target,
        event_actor=event_actor,
    )
    # v5.14（天下无双）：redirect_skill_targets 的目标锁在动作层的落点——
    # 战法目标选择规则（混乱 > 挑拨 > 锁定 > 原模式，见 _apply_skill_target_rules）。
    # forced / TRIGGER_* 路径不套（分支语义与事件上下文优先）。
    if forced_targets is None and target_mode:
        targets = _apply_skill_target_rules(context, actor, target_mode, targets)
    # v5.14：「战法目标发布」——本次动作执行里首次选出非空目标时回调一次
    # （调度器在计划执行入口传入；继承载体目标的组同样经此，回调自身去重）。
    if targets:
        hook = _FIRST_TARGET_HOOK.get()
        if hook is not None:
            hook(targets)
    return targets


# v5.14：当前动作执行所属的 systems（``ActionExecutor.execute`` 入口置位）——
# 模块级目标选择包装层读取，用于战法目标选择规则的状态查询（混乱 / 挑拨）。
_CURRENT_SYSTEMS = ContextVar("arena_action_systems", default=None)
# v5.14：首次目标确定回调（``execute(on_targets_selected=...)``）。
_FIRST_TARGET_HOOK = ContextVar("arena_first_target_hook", default=None)


def _apply_skill_target_rules(context, actor, target_mode, targets):
    """战法目标选择规则（v5.14 用户口径，动作层——实际生效点）。

    混乱 > 挑拨 > 锁定 > 原目标模式，且只对**随机敌军单体 / 群体**生效
    （带过滤的随机目标算随机，但指定目标须在候选池内）；敌军全体、明确
    指向的目标不受影响。单体：挑拨来源优先，否则锁定敌方主将；群体：挑拨
    与锁定都必含。动作层目标选择才是实际生效的选择点（引擎
    SkillTargetPolicy 只约束顶层载体解析）；群体从末位替换保持随机流消费
    不变（parity 友好）。TRIGGER_TARGET / TRIGGER_COUNTERPART（继承载体 /
    事件上下文）与友方 / 自身位点不受影响。无锁定 / 挑拨 / 混乱时行为与
    随机数消耗零变化。
    """

    if not targets:
        return targets
    mode = (target_mode or "").upper()
    if mode in ("TRIGGER_TARGET", "TRIGGER_COUNTERPART"):
        return targets
    from . import target_rules

    kind = target_rules.classify_random_enemy_mode(mode)
    if kind is None:
        return targets
    systems = _CURRENT_SYSTEMS.get()
    if systems is None:
        return targets
    if target_rules.actor_has_confusion(systems, context, actor.unit_id):
        return targets
    provoke = target_rules.provoke_source_id(systems, context, actor.unit_id)
    lock = target_rules.locked_commander_id(context, actor.unit_id)
    if provoke is None and lock is None:
        return targets
    pool = {
        unit.unit_id for unit in _random_enemy_candidate_units(context, actor, mode)
    }
    if provoke is not None and provoke not in pool:
        provoke = None
    if lock is not None and lock not in pool:
        lock = None
    if kind == "single":
        if provoke is not None:
            return [context.units[provoke]]
        if lock is not None:
            return [context.units[lock]]
        return targets
    required = [unit_id for unit_id in (provoke, lock) if unit_id is not None]
    if not required:
        return targets
    chosen = [unit.unit_id for unit in targets]
    missing = [unit_id for unit_id in required if unit_id not in chosen]
    if not missing:
        return targets
    units = list(targets)
    keep = set(required)
    for unit_id in missing:
        for index in range(len(units) - 1, -1, -1):
            if units[index].unit_id not in keep:
                units[index] = context.units[unit_id]
                break
    return units


def _random_enemy_candidate_units(context, actor, mode: str):
    """随机敌军模式的候选池（v5.14）：挑拨 / 锁定指定的目标须在其中才生效。"""

    upper = (mode or "").upper()
    if upper == "SINGLE_ENEMY_SPEED_BELOW_SELF":
        return _speed_below_candidates(context, actor)
    return _side_units(context, actor, "ENEMY")


def _speed_below_candidates(context, actor):
    """速度低于行动者的存活敌军（实时属性口径，2026-11-28），按站位稳定排序。"""

    actor_speed = unit_attribute_value(context, actor, "SPEED")
    candidates = [
        unit
        for unit in _side_units(context, actor, "ENEMY")
        if unit_attribute_value(context, unit, "SPEED") < actor_speed
    ]
    candidates.sort(
        key=lambda unit: (
            int(unit.lineup_position) if unit.lineup_position is not None else 9,
            unit.unit_id,
        )
    )
    return candidates


def _select_action_targets_base(
    context,
    actor,
    target_mode: str | None,
    *,
    count_min: int = 1,
    count_max: int = 1,
    forced_targets=None,
    trigger_target=None,
    event_actor=None,
):
    if forced_targets is not None:
        return list(forced_targets)
    if trigger_target is not None and (target_mode or "").upper() == "TRIGGER_TARGET":
        return [trigger_target] if _alive(trigger_target) else []
    if event_actor is not None and (target_mode or "").upper() == "TRIGGER_COUNTERPART":
        # 触发事件对方单位（受击触发里的攻击者；先登死士偷统率）。
        return [event_actor] if _alive(event_actor) else []
    if not target_mode:
        return [actor]

    mode = target_mode.upper()
    if mode == "TRIGGER_TARGET":
        return []
    if mode == "TRIGGER_COUNTERPART":
        return []
    if mode == "SINGLE_ENEMY_COMMANDER":
        commander = next(
            (
                unit
                for unit in _side_units(context, actor, "ENEMY")
                if getattr(unit, "lineup_position", None) is not None
                and int(unit.lineup_position) == 0
            ),
            None,
        )
        return [commander] if commander else []
    if mode in (
        "SINGLE_ENEMY_SPEED_BELOW_SELF",
        "ALL_ENEMIES_SPEED_BELOW_SELF",
    ):
        candidates = _speed_below_candidates(context, actor)
        if mode == "SINGLE_ENEMY_SPEED_BELOW_SELF":
            return [context.random.choice(candidates)] if candidates else []
        return candidates
    if mode in ("SELF", "TEAM_SELF"):
        return [actor]
    if mode in ("ALL_OTHER_UNITS", "OTHER_UNITS", "ALL_OTHERS"):
        return [
            u
            for u in context.units.values()
            if u.unit_id != actor.unit_id and _alive(u)
        ]
    if mode in ("ALL_ENEMIES", "FIXED_ALL_ENEMIES"):
        return _side_units(context, actor, "ENEMY")
    if mode in ("ALL_ALLIES", "FIXED_ALL_ALLIES"):
        return _side_units(context, actor, "ALLY")
    if mode in ("ALL_TEAM", "FIXED_ALL_TEAM"):
        return _side_units(context, actor, "TEAM")
    if mode == "TEAM_COMMANDER":
        return [
            u
            for u in _side_units(context, actor, "TEAM")
            if getattr(u, "lineup_position", None) is not None
            and int(u.lineup_position) == 0
        ]
    if mode == "TEAM_NON_COMMANDERS":
        return [
            u
            for u in _side_units(context, actor, "TEAM")
            if getattr(u, "lineup_position", None) is not None
            and int(u.lineup_position) != 0
        ]
    if mode == "SINGLE_ALLY_PRIORITY_COMMANDER":
        allies = _side_units(context, actor, "ALLY")
        if not allies:
            return []
        commanders = [
            u
            for u in allies
            if getattr(u, "lineup_position", None) is not None
            and int(u.lineup_position) == 0
        ]
        return commanders[:1] or [context.random.choice(allies)]

    if mode == "SINGLE_ALLY_PRIORITY_NOT_COMMANDER":
        # 镇扼防拒口径：从我军（排除自身）中优先副将随机 1 人；
        # 无副将时回退随机我军单体（2026-11-22）。
        allies = _side_units(context, actor, "ALLY")
        if not allies:
            return []
        deputies = [
            u
            for u in allies
            if getattr(u, "lineup_position", None) is not None
            and int(u.lineup_position) != 0
        ]
        return [context.random.choice(deputies or allies)]

    if mode.startswith("CHOOSE_N_"):
        # 注意：ENEMIES（复数）不包含子串 ENEMY（单数），ALLY/ALLIES 同理；
        # 侧别判定必须把复数形式一并纳入（水淹七军目标反转事故根因）。
        if "ENEMY" in mode or "ENEMIES" in mode:
            side = "ENEMY"
        elif "ALLY" in mode or "ALLIES" in mode:
            side = "ALLY"
        else:
            side = "TEAM"
        candidates = _side_units(context, actor, side)
        count = (
            context.random.randint(count_min, count_max)
            if count_max > count_min
            else count_min
        )
        count = min(max(1, count), len(candidates))
        if not candidates:
            return []
        return context.random.sample(candidates, count)

    if mode.startswith("SINGLE_RANDOM_"):
        side = (
            "ENEMY"
            if "ENEMY" in mode or "ENEMIES" in mode
            else ("ALLY" if "ALLY" in mode or "ALLIES" in mode else "TEAM")
        )
        candidates = _side_units(context, actor, side)
        return [context.random.choice(candidates)] if candidates else []
    if mode.startswith("SINGLE_DETERMINISTIC_"):
        side = (
            "ENEMY"
            if "ENEMY" in mode or "ENEMIES" in mode
            else ("ALLY" if "ALLY" in mode or "ALLIES" in mode else "TEAM")
        )
        candidates = _side_units(context, actor, side)
        return candidates[:1]

    spec = parse_arena_target(mode)
    if spec is not None:
        return select_targets(context, actor, spec)
    return []


def dot_remaining_ticks(context, dot) -> int:
    """持续伤害状态的剩余可跳伤次数（v4.52 立即结算口径）。

    = duration − 已行动次数（引擎在持有者行动结束时 +1，跳伤发生在行动
    开始）。持有者正在行动且状态早于本回合施加时，本回合行动开始的那一跳
    已经过去，再减 1；状态施加于本回合（本次行动内刚施加、尚未跳过）不减。
    生命周期窗口已过期时返回 0。
    """

    duration = dot.duration_actions
    if duration is None:
        window = dot.lifecycle_window
        if window is not None:
            duration = window.last_eligible_round - window.first_eligible_round + 1
    if duration is None:
        return 0
    window = dot.lifecycle_window
    if window is not None and context.current_round > window.last_eligible_round:
        return 0
    remaining = duration - dot.elapsed_actions
    acting = getattr(context.action_progress, "current_acting_unit", None)
    if (
        acting == dot.owner_id
        and dot.applied_round is not None
        and dot.applied_round < context.current_round
    ):
        remaining -= 1
    return max(0, remaining)


def _state_display_name(context, state_id: str) -> str:
    """状态中文名：优先状态定义，缺省用战报的内置表。"""

    try:
        name = context.states.get_definition(state_id).name
        if name:
            return name
    except KeyError:
        pass
    from .report import _STATE_NAMES

    return _STATE_NAMES.get(state_id, state_id)


def _skill_display_name(context, skill_id: str | None) -> str:
    """战法中文名：扫描战法运行时，找不到时回退原 id。"""

    if not skill_id:
        return ""
    for runtime in context.skill_runtimes.values():
        if runtime.definition.skill_id == skill_id:
            return runtime.definition.name
    return skill_id


class ActionExecutor:
    """把扩展动作翻译成引擎 Effect 并执行。"""

    def __init__(self, context, systems) -> None:
        self._context = context
        self._systems = systems
        self._stack_serial = 0
        # 施加批次序号（2026-11-26）：每执行一个施加类动作 +1；同一次动作
        # 展开出的多个状态申请共享该批次号（见 _begin_admission_batch）。
        self._admission_serial = 0
        # 当前施加上下文 (标签, 批次号)：施加类动作对每个目标执行期间有效，
        # 期间构造的所有 ApplyStateEffect 自动带上（见 _admission_scope）。
        self._admission_current: tuple[str, int] | None = None
        # 兄弟动作游标：动作列表里"连续且同标签"的施加类动作视为同一次
        # 声明（解析期由 combat / 多属性声明展开），共享同一批次号。
        # (上一动作的标签, 该标签当前运行轮次)
        self._admission_run: tuple[str, int] | None = None

    @contextmanager
    def _admission_scope(self, group: str | None, *, continues_run: bool = False,
                         target=None):
        """施加组作用域：``with`` 块内施加的状态共享同一批次号。

        调用方对"同一次施加"的每个目标进入一次。``continues_run=True``
        表示本动作是上一动作的兄弟（同标签、相邻——解析期展开出的多属性
        声明），沿用上一轮兄弟运行（run）的序号。批次号 = 轮次 × 1e6 +
        目标编号：兄弟动作各自遍历目标时，"同一轮 × 同一目标"才是同一次
        施加（按目标编号而非遍历序号配对——兄弟动作对某个目标的跳过 /
        条件过滤互不影响）。不同时机（另一轮 / 另一回合 / 不同目标）批次
        号不同。
        """

        previous = self._admission_current
        if group is None:
            self._admission_current = None
        else:
            previous_run = self._admission_run
            if continues_run and previous_run is not None and previous_run[0] == group:
                run = previous_run[1]
            else:
                self._admission_serial += 1
                run = self._admission_serial
            target_no = self._admission_target_number(target)
            batch = run * 1_000_000 + target_no
            self._admission_current = (group, batch)
            # 游标保留到作用域之外：下一个兄弟动作（continues_run=True）
            # 据此沿用同一轮；非兄弟动作 / 新一次 execute 会覆盖或清空它。
            self._admission_run = (group, run)
        try:
            yield
        finally:
            self._admission_current = previous

    def _admission_target_number(self, target) -> int:
        """目标的稳定小编号（按单位 id 在战斗中的固定顺序，0 起）。"""

        if target is None:
            return 0
        table = self._context.metadata.get(ADMISSION_TARGET_NUMBERS_KEY)
        if table is None:
            table = {
                unit_id: index
                for index, unit_id in enumerate(sorted(self._context.units))
            }
            self._context.metadata[ADMISSION_TARGET_NUMBERS_KEY] = table
        return int(table.get(getattr(target, "unit_id", ""), 0))

    def _admission_fields(self) -> dict:
        """当前施加上下文对应的 ApplyStateEffect 关键字参数。"""

        current = self._admission_current
        if current is None:
            return {}
        return {"admission_group": current[0], "admission_batch": current[1]}

    def _next_stack_key(self) -> str:
        self._stack_serial += 1
        return f"arena_stack_{self._stack_serial}"

    def execute(
        self,
        actions,
        *,
        actor,
        source_skill_id: str,
        source_skill_slot: SkillSlot | None = None,
        source_skill_type: str | None = None,
        trigger_state=None,
        trigger_source_owner: str | None = None,
        trigger_source_slot: SkillSlot | None = None,
        trigger_target=None,
        forced_targets=None,
        event_actor=None,
        collect_targets=None,
        on_first_targets=None,
        on_targets_selected=None,
        carrier_targets=None,
    ) -> None:
        previous_type = getattr(self, "_source_skill_type", None)
        if source_skill_type is not None:
            self._source_skill_type = source_skill_type
        previous_event_actor = getattr(self, "_trigger_event_actor", None)
        if event_actor is not None:
            # 触发事件对方单位（受击触发的攻击者等）：TRIGGER_COUNTERPART
            # 目标模式与 subject_troops_ratio_below_actor 分支条件读取。
            self._trigger_event_actor = event_actor
        previous_carrier = getattr(self, "_carrier_targets", None)
        if carrier_targets is not None:
            # v5.41：本次战法（载体）选中的目标组——conditional 的
            # iterate SKILL_TARGETS 沿用它遍历（发布目标 = 实际遍历目标）。
            # 只由调度器在顶层传入；嵌套 execute 不带该参数、沿用外层
            # （与 _collect_targets / _on_first_targets 同款）。
            self._carrier_targets = carrier_targets
        previous_collect = getattr(self, "_collect_targets", None)
        previous_first = getattr(self, "_on_first_targets", None)
        if collect_targets is not None or on_first_targets is not None:
            # v4.81 目标收集：只由调度器 / 战前闸门在顶层传入；嵌套
            # execute 不带这两个参数、沿用外层注册（组的选中目标逐组
            # 追加，首个非空组触发 on_first_targets —— 施放计数递增点）。
            self._collect_targets = collect_targets
            self._on_first_targets = on_first_targets
        # v5.14：战法目标选择规则需要 systems 做状态查询（混乱 / 挑拨）；
        # 「战法目标发布」回调只在传入时置位（嵌套 execute 沿用外层）。
        systems_token = _CURRENT_SYSTEMS.set(self._systems)
        first_token = (
            _FIRST_TARGET_HOOK.set(on_targets_selected)
            if on_targets_selected is not None
            else None
        )
        # 目标改写的“每次施加”选择缓存（v5.35 机巧口径）：顶层 execute
        # 进入时清空——同一次施加（一次战法施放 / 一个触发动作批次）内，
        # “随机 N 名我军”改写对同一来源稳定选同一批目标（组按目标逐个
        # 派发时不重复掷）。
        previous_depth = getattr(self, "_execute_depth", 0)
        self._execute_depth = previous_depth + 1
        if previous_depth == 0:
            self._rewrite_choices = {}
        try:
            # 突击战法（v4.67，用户口径）：动作段里不写 target 的伤害 / 施加
            # 状态动作，目标缺省为本次突击目标（TRIGGER_TARGET——缺省即触发
            # 突击的普攻目标，已阵亡则跳过、不回落自身）。嵌套 group /
            # repeat / conditional 的子动作经递归 execute 同样覆盖。
            if getattr(self, "_source_skill_type", None) == "ASSAULT":
                actions = _assault_default_targets(actions)
            # 兄弟动作判定（2026-11-26 施加组）：动作列表里相邻且同标签的
            # 施加类动作是同一次声明（解析期由 combat / 多属性声明展开），
            # 共享批次号；标签变化或中间隔着别的动作则开新批次。
            previous_group = None
            for action_index, action in enumerate(actions):
                if not actor.is_alive or self._is_finalized():
                    return
                group = getattr(action, "admission_group", None)
                continues_run = group is not None and group == previous_group
                previous_group = group
                self._execute_one(
                    action,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    trigger_state=trigger_state,
                    trigger_source_owner=trigger_source_owner,
                    trigger_source_slot=trigger_source_slot,
                    trigger_target=trigger_target,
                    forced_targets=forced_targets,
                    continues_run=continues_run,
                    action_index=action_index,
                )
        finally:
            self._execute_depth = previous_depth
            _CURRENT_SYSTEMS.reset(systems_token)
            if first_token is not None:
                _FIRST_TARGET_HOOK.reset(first_token)
            self._source_skill_type = previous_type
            self._trigger_event_actor = previous_event_actor
            self._admission_run = None
            if carrier_targets is not None:
                self._carrier_targets = previous_carrier
            if collect_targets is not None or on_first_targets is not None:
                self._collect_targets = previous_collect
                self._on_first_targets = previous_first

    def _is_finalized(self) -> bool:
        coordinator = getattr(self._systems, "finalization_coordinator", None)
        return bool(
            coordinator is not None
            and coordinator.is_latched_or_finalized
        )

    def _fear_blocks_action(self, actor, source_skill_id) -> bool:
        """恐惧（v4.92）：动作级拦截（声明 chance<1 已由调用方判定）。"""

        from .fear import fear_block_note, fear_blocks

        if not fear_blocks(self._context, self._systems, actor.unit_id):
            return False
        runtime = None
        if source_skill_id:
            runtime = next(
                (
                    item
                    for item in self._context.skill_runtimes.values()
                    if item.definition.skill_id == source_skill_id
                ),
                None,
            )
        skill_name = (
            getattr(runtime.definition, "name", None)
            or str(source_skill_id or "效果")
        )
        fear_block_note(self._context, actor.unit_id, skill_name)
        return True

    def _execute_one(
        self, action, *, actor, source_skill_id, source_skill_slot,
        trigger_state, trigger_source_owner, trigger_source_slot,
        trigger_target, forced_targets, continues_run=False,
        action_index: int = 0,
    ) -> None:
        # 恐惧（v4.92）：声明 chance < 1.0 的动作在恐惧持有者（动作执行者）
        # 身上掷生效骰；阻止 = 该动作（含其成败分支组）不发生，自带骰不掷。
        declared_chance = getattr(action, "chance", None)
        if (
            declared_chance is not None
            and float(declared_chance) < 1.0
            and self._fear_blocks_action(actor, source_skill_id)
        ):
            return
        if isinstance(action, DamageSpec):
            self._execute_damage(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target,
                                 action_index=action_index)
        elif isinstance(action, StateSpec):
            self._execute_state(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target,
                                continues_run=continues_run)
        elif isinstance(action, RecoverySpec):
            self._execute_recovery(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target,
                                   action_index=action_index)
        elif isinstance(action, HealByDamageActionSpec):
            self._execute_heal_by_damage(action, actor, source_skill_id, forced_targets, trigger_target)
        elif isinstance(action, StackLayerDamageActionSpec):
            self._execute_stack_layer_damage(action, actor, source_skill_id, source_skill_slot, forced_targets)
        elif isinstance(action, RemoveStateActionSpec):
            self._execute_remove_state(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target)
        elif isinstance(action, DistributeStateActionSpec):
            self._execute_distribute_state(action, actor, source_skill_id, source_skill_slot, trigger_target)
        elif isinstance(action, RedirectNormalAttackActionSpec):
            self._execute_redirect_normal_attack(action, actor)
        elif isinstance(action, RedirectSkillTargetsActionSpec):
            self._execute_redirect_skill_targets(action, actor)
        elif isinstance(action, AttributeActionSpec):
            self._execute_attribute(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target,
                                    continues_run=continues_run)
        elif isinstance(action, LabelAttributeSpec):
            # v5.35（道纲）：对带指定武将标签的我方单位（含自身）施加属性
            # 增减；目标由标签集合内在决定，forced_targets 不参与。
            self._execute_labeled_attribute(action, actor, source_skill_id,
                                            source_skill_slot)
        elif isinstance(action, SettleDotActionSpec):
            self._execute_settle_dot(action, actor, source_skill_id, source_skill_slot, forced_targets)
        elif isinstance(action, StealActionSpec):
            self._execute_steal(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target,
                                continues_run=continues_run)
        elif isinstance(action, TransferActionSpec):
            self._execute_transfer(action, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target)
        elif isinstance(action, GroupActionSpec):
            self._execute_group(action, actor, source_skill_id, source_skill_slot,
                trigger_state, trigger_source_owner, trigger_source_slot,
                trigger_target, forced_targets)
        elif isinstance(action, RepeatActionSpec):
            self._execute_repeat(action, actor, source_skill_id, source_skill_slot,
                trigger_state, trigger_source_owner, trigger_source_slot,
                trigger_target)
        elif isinstance(action, RepeatPerDotTypeActionSpec):
            self._execute_repeat_per_dot_type(action, actor, source_skill_id,
                source_skill_slot, trigger_state, trigger_source_owner,
                trigger_source_slot, trigger_target)
        elif isinstance(action, ConditionalActionSpec):
            self._execute_conditional(action, actor, source_skill_id, source_skill_slot,
                trigger_state, trigger_source_owner, trigger_source_slot,
                trigger_target)
        elif isinstance(action, AdvantageStateActionSpec):
            self._execute_advantage_state(
                action, actor, source_skill_id, source_skill_slot
            )
        elif isinstance(action, DispelActionSpec):
            self._execute_dispel(action, actor, forced_targets, trigger_target)
        elif isinstance(action, CleanseActionSpec):
            self._execute_cleanse(action, actor, forced_targets, trigger_target)
        elif isinstance(action, CopyStateActionSpec):
            self._execute_copy_state(action, actor, source_skill_id, source_skill_slot,
                trigger_state, forced_targets)
        elif isinstance(action, NormalAttackActionSpec):
            self._execute_normal_attack(
                action, actor, trigger_target, forced_targets
            )
        elif isinstance(action, DuelActionSpec):
            self._execute_duel(
                action, actor, source_skill_id, source_skill_slot,
                trigger_target, forced_targets,
            )
        elif isinstance(action, CancelActiveSkillActionSpec):
            self._execute_cancel_active_skill(action, trigger_source_owner, actor)
        elif isinstance(action, ForceCastActionSpec):
            self._execute_force_cast(action, actor, forced_targets, trigger_target)
        elif isinstance(action, EchoSkillDamageActionSpec):
            self._execute_echo_skill_damage(
                action, actor, source_skill_id
            )
        elif isinstance(action, EchoSkillActionActionSpec):
            self._execute_echo_skill_action(
                action, actor, source_skill_id
            )
        elif isinstance(action, LoseTroopsActionSpec):
            self._execute_lose_troops(
                action, actor, source_skill_id, trigger_target
            )
        elif isinstance(action, RegisterStateModifierActionSpec):
            self._execute_register_state_modifier(action, actor, source_skill_id)

    @staticmethod
    def _echo_source_slot(context, actor, skill_id):
        """原战法在执行者（触发器拥有者）身上的运行时槽位（echo 归因用）；
        执行者不带该战法时返回 None。"""

        runtime = next(
            (
                item
                for item in context.skill_runtimes.values()
                if item.owner_id == actor.unit_id
                and item.definition.skill_id == skill_id
            ),
            None,
        )
        return runtime.skill_slot if runtime is not None else None

    def _execute_echo_skill_damage(
        self, spec: EchoSkillDamageActionSpec, actor, source_skill_id
    ) -> None:
        """v5.34（天公）：echo_skill_damage——引用原战法的 damage 段以
        **它当时的数值**再结算一次，目标按本动作声明的重新选取。

        归因优先按原战法（五雷轰顶：主动、自带槽）——改传原战法的
        id / 槽位执行伤害，「主动战法伤害提高」类增减伤同样生效；战报里
        先出一行【特技】触发的说明，读者能看出这是装备特技触发的额外一次。
        原战法不在本场战法库（resolved_damage 为 None）→ 静默空转。
        """

        resolved = spec.resolved_damage
        if resolved is None:
            return
        echo_slot = self._echo_source_slot(
            self._context, actor, spec.skill_id
        )
        self._publish_echo_note(
            actor, source_skill_id, spec.skill_id, suffix="伤害"
        )
        self._execute_damage(resolved, actor, spec.skill_id, echo_slot, None, None)

    def _execute_echo_skill_action(
        self, spec: EchoSkillActionActionSpec, actor, source_skill_id
    ) -> None:
        """v5.34（连营）：echo_skill_action——按路径引用原战法已解析的
        子动作，执行期以原战法 id / 槽位为来源、对触发器拥有者**原样**
        执行（子动作自带的目标 / 分支 / overrides 照常生效——连营引用
        火烧连营的灼烧段：随机敌军单体、主将 0.98 / 其余 0.82、可净化，
        全部随原定义）。原战法不在本场战法库（resolved_action 为 None）
        → 静默空转。"""

        resolved = spec.resolved_action
        if resolved is None:
            return
        echo_slot = self._echo_source_slot(
            self._context, actor, spec.skill_id
        )
        if spec.expect_state_id is not None:
            suffix = (
                _state_display_name(self._context, spec.expect_state_id)
                or "效果"
            )
        else:
            suffix = "效果"
        self._publish_echo_note(
            actor, source_skill_id, spec.skill_id, suffix=suffix
        )
        self._execute_one(
            resolved,
            actor=actor,
            source_skill_id=spec.skill_id,
            source_skill_slot=echo_slot,
            trigger_state=None,
            trigger_source_owner=None,
            trigger_source_slot=None,
            trigger_target=None,
            forced_targets=None,
        )

    def _publish_echo_note(
        self, actor, source_skill_id, echo_skill_id, *, suffix
    ) -> None:
        """echo 系动作的战报说明行：【特技】触发的额外一次（suffix 说明
        额外的是什么——「伤害」/ 状态名 /「效果」）。"""

        holder_name = str(getattr(actor, "name", "") or "")
        source_name = (
            _skill_display_name(self._context, source_skill_id)
            or source_skill_id
        )
        echo_name = (
            _skill_display_name(self._context, echo_skill_id)
            or echo_skill_id
        )
        self._context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=self._context.current_phase,
            round_no=self._context.current_round,
            actor_id=actor.unit_id,
            target_id=actor.unit_id,
            payload={
                "message": (
                    f"{holder_name}的【{source_name}】触发，"
                    f"额外施放一次【{echo_name}】的{suffix}"
                )
            },
        )

    def _execute_force_cast(
        self, spec, actor, forced_targets, trigger_target
    ) -> None:
        """立刻发动一个主动 / 突击战法（v4.73，胜勇逐寇口径）。

        在目标模式选出的单位所在队伍里抽一个可用战法立即完整结算（调度器
        ``pick_force_cast_candidate`` → ``force_cast_skill``）。目标模式只用来
        定"哪支队伍"——抽取在全队存活单位中进行，不限定于选中的单位。
        """

        scheduler = getattr(self._systems, "active_skill_scheduler", None)
        if scheduler is None:
            return
        anchors = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        if not anchors:
            return
        skill_types = tuple(
            _skill_type_by_name(name) for name in spec.skill_types
        )
        chosen = scheduler.pick_force_cast_candidate(
            anchors[0], skill_types=skill_types
        )
        if chosen is None:
            return
        scheduler.force_cast_skill(chosen)

    def _execute_cancel_active_skill(self, spec, trigger_source_owner, actor) -> None:
        chance = self._action_chance(spec, actor)
        if chance < 1.0 and not self._context.random.chance(chance):
            return
        cast = self._context.metadata.get("arena_active_cast")
        if not isinstance(cast, tuple) or len(cast) != 2:
            return
        if trigger_source_owner is not None and cast[0] != trigger_source_owner:
            return
        self._context.metadata["arena_cancel_active_cast"] = cast

    # ------------------------------------------------------------------
    # v5.35：非伤害直接扣兵（lose_troops）与状态施加修饰器
    # （register_state_modifier）。

    def _execute_lose_troops(self, spec, actor, source_skill_id, trigger_target=None) -> None:
        """非伤害直接扣兵（v5.35 冲阵 / 踩踏口径，2026-12-26 主会话返工）。

        目标直接损失 ``ceil(coefficient × attribute 实时值)`` 点兵力——属性
        读实时值（``unit_attribute_value``，含属性增减状态修正，与标准
        「受 X 影响」缩放同口径；装备阶段施加的坐骑属性状态因此吃到）：
        不走伤害公式、不触发受击类效果、不发布 DAMAGE_DEALT（走
        ``deferred_damage.apply_non_damage_loss`` 的"非伤害扣兵"通道，
        100% 进伤兵池、最低扣到 0，扣到 0 时走引擎阵亡清理）。实时值
        ≤ 0 时扣兵量钳到 0，静默不执行。生效概率经 ``unit_chance``
        统一入口求值（v4.61 概率键三兄弟键支持；不得对裸 chance 掷骰）。
        """

        chance = unit_chance(
            self._context,
            actor,
            spec.chance,
            spec.chance_scaling,
            floor=spec.chance_floor,
            cap=spec.chance_cap,
        )
        if chance < 1.0 and not self._context.random.chance(chance):
            return
        targets = _select_action_targets(
            self._context, actor, spec.target_mode, trigger_target=trigger_target,
        )
        if not targets:
            return
        basis = max(0.0, float(unit_attribute_value(self._context, actor, spec.attribute)))
        amount = int(math.ceil(float(spec.coefficient) * basis))
        if amount <= 0:
            return
        skill_name = _skill_display_name(self._context, source_skill_id)
        actor_name = str(getattr(actor, "name", "") or "")
        for target in targets:
            if not _alive(target):
                continue
            loss = apply_non_damage_loss(
                self._context,
                self._systems,
                target,
                amount,
                source_skill_id=source_skill_id,
                defeat_source=skill_name,
            )
            if loss <= 0:
                continue
            target_name = str(getattr(target, "name", "") or "")
            self._context.event_bus.publish(
                event_type=EventType.BATTLE_NOTE,
                phase=self._context.current_phase,
                round_no=self._context.current_round,
                actor_id=actor.unit_id,
                target_id=target.unit_id,
                payload={
                    # v5.35（主会话实测返工）：战报行不带公式标注（属性实时
                    # 值与系数是实现细节，不进战报）。
                    "message": (
                        f"{actor_name}的【{skill_name}】使 {target_name} "
                        f"损失 {loss} 点兵力"
                    )
                },
            )

    def _execute_register_state_modifier(
        self, spec, actor, source_skill_id
    ) -> None:
        """登记状态施加修饰器（整场有效，写执行者 metadata）。

        可选 ``note``（v5.35 主会话实测返工）：发布一条带 ``cast_note``
        的说明事件——装备槽战法的发动行合并逻辑（``report.py``）把它认作
        本次发动的效果子句（「X 发动特技【Y】，<note>」）；非装备槽战法
        按普通说明行输出。
        """

        if (
            spec.duration_min is not None and spec.duration_max is not None
        ):
            kind = "duration_add"
        elif spec.target_all_team:
            kind = "target_all_team"
        elif spec.target_random_team_count is not None:
            kind = "target_random_team"
        elif spec.effect_chance_add is not None:
            kind = "effect_chance_add"
        elif spec.apply_chance_add is not None:
            kind = "apply_chance_add"
        elif spec.rate_multiplier is not None:
            kind = "rate_multiply"
        else:
            # 只写 note（v5.35 望族口径）：登记一个不会被任何消费点读取的
            # 条目（kind 隔离），动作只为发动行效果子句存在。
            kind = "note_only"
        modifier = {
            "kind": kind,
            "state_ids": spec.state_ids,
            "source_skill_ids": spec.source_skill_ids,
            "skill_slot": spec.skill_slot,
            "target_label": spec.target_label,
            "duration_min": spec.duration_min,
            "duration_max": spec.duration_max,
            "target_random_team_count": spec.target_random_team_count,
            "effect_chance_add": spec.effect_chance_add,
            "apply_chance_add": spec.apply_chance_add,
            "rate_multiplier": spec.rate_multiplier,
        }
        table = self._context.metadata.setdefault(STATE_MODIFIERS_KEY, {})
        table.setdefault(actor.unit_id, []).append(modifier)
        if spec.note:
            # v5.35（主会话实测返工）：发动行效果子句。payload 带
            # source_skill_id / source_id，report.py 的装备发动行合并逻辑
            # 据此把 cast_note 挂到「X 发动特技【Y】」头下（作用于自己，
            # 省略名字）；非装备槽上下文里按普通说明行输出。
            self._context.event_bus.publish(
                event_type=EventType.BATTLE_NOTE,
                phase=self._context.current_phase,
                round_no=self._context.current_round,
                actor_id=actor.unit_id,
                target_id=actor.unit_id,
                payload={
                    "message": str(spec.note),
                    "cast_note": str(spec.note),
                    "source_skill_id": source_skill_id,
                    "source_id": actor.unit_id,
                },
            )

    def _state_modifiers_for(
        self, actor, *, kind, state_id=None, source_skill_id=None,
        source_skill_slot=None,
    ) -> list[dict]:
        """读取执行者登记的、匹配过滤条件的修饰器。"""

        table = self._context.metadata.get(STATE_MODIFIERS_KEY) or {}
        modifiers = table.get(getattr(actor, "unit_id", None)) or ()
        slot_value = None
        if source_skill_slot is not None:
            try:
                slot_value = int(source_skill_slot)
            except (TypeError, ValueError):
                slot_value = None
        matched: list[dict] = []
        for modifier in modifiers:
            if modifier.get("kind") != kind:
                continue
            ids = modifier.get("state_ids")
            if ids is not None and str(state_id or "").lower() not in ids:
                continue
            skill_ids = modifier.get("source_skill_ids")
            if skill_ids is not None and str(source_skill_id or "") not in skill_ids:
                continue
            mod_slot = modifier.get("skill_slot")
            if mod_slot is not None and slot_value != _MODIFIER_SLOT_NUMBERS.get(
                str(mod_slot)
            ):
                continue
            matched.append(modifier)
        return matched

    def _unit_has_label(self, unit, label: str) -> bool:
        """武将标签查询（契约 C3：P6 提供的 unit_labels.unit_has_label）。

        延迟导入：P6 落地前（或未打桩时）按“无该标签”处理，不影响其余效果。
        """

        try:
            from .unit_labels import unit_has_label
        except ImportError:
            return False
        try:
            return bool(unit_has_label(self._context, unit.unit_id, label))
        except Exception:
            return False

    def _modifier_effect_chance_add(
        self, actor, source_skill_id, source_skill_slot, state_id, target
    ) -> float:
        """效果判定成功概率增量（奇算 / 奇门口径，百分点加法）。"""

        total = 0.0
        for modifier in self._state_modifiers_for(
            actor, kind="effect_chance_add", state_id=state_id,
            source_skill_id=source_skill_id, source_skill_slot=source_skill_slot,
        ):
            label = modifier.get("target_label")
            if label is not None and not self._unit_has_label(target, str(label)):
                continue
            total += float(modifier.get("effect_chance_add") or 0.0)
        return total

    def _modifier_apply_chance_add(
        self, actor, source_skill_id, source_skill_slot, state_id
    ) -> float:
        """控制施加概率增量（乔装口径：仅控制状态，百分点加法）。"""

        if str(state_id or "").lower() not in CONTROL_STATE_IDS:
            return 0.0
        total = 0.0
        for modifier in self._state_modifiers_for(
            actor, kind="apply_chance_add", state_id=state_id,
            source_skill_id=source_skill_id, source_skill_slot=source_skill_slot,
        ):
            total += float(modifier.get("apply_chance_add") or 0.0)
        return total

    def _modifier_rate_multiplier(
        self, actor, source_skill_id, source_skill_slot, state_id
    ) -> float:
        """状态幅度相对乘子（长虑口径：攻心比例相对 ×1.30）。"""

        multiplier = 1.0
        for modifier in self._state_modifiers_for(
            actor, kind="rate_multiply", state_id=state_id,
            source_skill_id=source_skill_id, source_skill_slot=source_skill_slot,
        ):
            multiplier *= float(modifier.get("rate_multiplier") or 1.0)
        return multiplier

    def _modifier_duration_add(
        self, actor, source_skill_id, source_skill_slot, state_id
    ) -> int:
        """持续回合增量（行雨口径：每次施加独立均匀掷 [min, max]）。"""

        total = 0
        for modifier in self._state_modifiers_for(
            actor, kind="duration_add", state_id=state_id,
            source_skill_id=source_skill_id, source_skill_slot=source_skill_slot,
        ):
            low = int(modifier.get("duration_min") or 0)
            high = int(modifier.get("duration_max") or low)
            if high > low:
                total += self._context.random.randint(low, high)
            elif high > 0:
                total += high
        return total

    def _rewrite_targets_for_modifiers(
        self, actor, source_skill_id, source_skill_slot, targets,
        state_id=None,
    ):
        """目标改写（济世 / 机巧口径）：按修饰器重写本次施加的目标名单。

        - ``target_all_team``：改写为我军全体存活单位（含自己）；
        - ``target_random_team``：改写为随机 N 名我军——同一施加批次内
          （execute 顶层）同一来源稳定选同一批（`_rewrite_choices` 缓存），
          组按目标逐个派发时不会重复掷骰、也不会换人。
        """

        if not targets:
            return targets
        rewritten = list(targets)
        for modifier in self._state_modifiers_for(
            actor, kind="target_all_team", state_id=state_id,
            source_skill_id=source_skill_id, source_skill_slot=source_skill_slot,
        ):
            rewritten = [
                unit
                for unit in self._context.units.values()
                if unit.team_id == actor.team_id and unit.is_alive
            ]
        for modifier in self._state_modifiers_for(
            actor, kind="target_random_team", state_id=state_id,
            source_skill_id=source_skill_id, source_skill_slot=source_skill_slot,
        ):
            count = int(modifier.get("target_random_team_count") or 1)
            cache_key = (
                "random_team",
                getattr(actor, "unit_id", None),
                str(source_skill_id or ""),
                str(state_id or "").lower(),
            )
            chosen = (getattr(self, "_rewrite_choices", {}) or {}).get(cache_key)
            if not chosen:
                pool = [
                    unit
                    for unit in self._context.units.values()
                    if unit.team_id == actor.team_id and unit.is_alive
                ]
                if not pool:
                    return []
                chosen = tuple(
                    self._context.random.sample(pool, min(count, len(pool)))
                )
                if getattr(self, "_rewrite_choices", None) is None:
                    self._rewrite_choices = {}
                self._rewrite_choices[cache_key] = chosen
            rewritten = list(chosen)
        return rewritten

    def _action_chance(self, spec, actor, *, base=None) -> float:
        """动作 / 分支概率的统一求值（v4.61）。

        ``base`` 缺省取 ``spec.chance``（group / repeat 类传 ``chance_all``）；
        结果 = clamp(min(cap, max(floor, base × Σchance_scaling 倍率)), 0, 1)，
        缩放读执行者的实时属性。掷骰仍由调用点完成（概率 < 1 才掷）。
        """

        return unit_chance(
            self._context,
            actor,
            spec.chance if base is None else base,
            spec.chance_scaling,
            floor=spec.chance_floor,
            cap=spec.chance_cap,
        )

    def _effect_source(self, actor, source_skill_id, source_skill_slot):
        return EffectSourceRef(
            stage9_source_type=SourceType.ACTIVE_SKILL,
            source_unit_id=actor.unit_id,
            source_skill_id=source_skill_id,
            source_skill_slot=source_skill_slot,
        )

    def _scaled_amount(self, base, scaling, actor, cap=None, other=None):
        """属性增减/偷取状态的增减数值缩放。

        v4.87 用户口径：一律读**实时属性**（2026-11-28 的基础值例外
        取消）；差值类（SPEED_DIFFERENCE 等）同样读双方实时差——
        特判删除，统一走 `unit_attribute_value`。
        """

        value = float(base)
        if scaling is not None:
            def value_of(unit_, attribute_):
                key = str(attribute_).upper()
                difference_map = {
                    "SPEED_DIFFERENCE": "SPEED",
                    "INTELLIGENCE_DIFFERENCE": "INTELLIGENCE",
                    "DEFENSE_DIFFERENCE": "DEFENSE",
                }
                if key in difference_map and other is not None:
                    mine = unit_attribute_value(
                        self._context, actor, difference_map[key]
                    )
                    theirs = unit_attribute_value(
                        self._context, other, difference_map[key]
                    )
                    return max(0.0, mine - theirs)
                return unit_attribute_value(
                    self._context, actor, attribute_
                )
            value *= scaling_group_value(
                self._context, actor, scaling, value_of=value_of
            )
        if cap is not None:
            value = min(float(cap), value)
        return value

    def _resolve_damage_type(self, damage_type: str, actor=None):
        """把动作声明的伤害类型解析为引擎 DamageType。

        ``MATCH_INCOMING``：读取当前触发事件 payload 的受击伤害类型
        （溯江摇橹“对敌军单体造成对应类型的伤害”）；受击类型不是
        兵刃/谋略（或 payload 缺失）时返回 None，表示不反击。
        ``HIGHER_OF_ATTACK_AND_INTELLIGENCE``（2026-11-28 解烦卫口径）：
        类型跟随攻方实时武力/智力较高的一项，武力不低于智力为兵刃。
        """

        upper = damage_type.upper()
        if upper == "HIGHER_OF_ATTACK_AND_INTELLIGENCE":
            attribute_system = getattr(self._systems, "attribute_system", None)
            attack = effective_unit_attribute_value(
                self._context, actor, "ATTACK", attribute_system
            )
            intelligence = effective_unit_attribute_value(
                self._context, actor, "INTELLIGENCE", attribute_system
            )
            return (
                DamageType.WEAPON if attack >= intelligence else DamageType.STRATEGY
            )
        if upper != "MATCH_INCOMING":
            return DamageType[upper]
        payload = (self._context.metadata or {}).get("arena_trigger_payload")
        incoming = str((payload or {}).get("damage_type") or "").upper()
        if incoming in ("WEAPON", "STRATEGY"):
            return DamageType[incoming]
        return None

    def _execute_damage(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None,
                        action_index: int = 0):
        # target_count 透传给 CHOOSE_N_* 目标模式（否则只取 1 人再截断）；
        # target_count 写 [min, max] 范围时每次执行均匀随机取 N（鹰视狼顾 1-2 个口径）。
        count_min = spec.target_count or 1
        count_max = spec.target_count_max or count_min
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
            count_min=count_min, count_max=count_max,
            # v5.08（天下无双/舍身卫主反击）：damage 动作与 state 动作同口径
            # 支持 TRIGGER_COUNTERPART（受击触发里的攻击者）——此前只有
            # state 动作传 event_actor，伤害动作写该目标恒解析为空。
            event_actor=getattr(self, "_trigger_event_actor", None),
        )
        base_coefficient = float(spec.coefficient)
        # coefficient_bonus（v4.59）：伤害系数按「累计量 × 进度」加成。
        # 进度 = 当前读数 − 本动作账本读数（下限 0）；consume=true 时触发
        # 后把账本推进到触发前读数（本次用触发前进度，循环内多目标的记账
        # 不影响本次）。没有可选目标时不读也不消费。
        bonus_spec = spec.coefficient_bonus
        bonus_ledger_key = None
        bonus_progress = 0.0
        bonus_reading = 0.0
        if bonus_spec is not None and targets:
            bonus_ledger_key, bonus_reading = self._bonus_reading(
                bonus_spec, actor, source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot, action_index=action_index,
            )
            bonus_progress = meters.bonus_progress(
                self._context, bonus_spec.meter, bonus_ledger_key, bonus_reading
            )
            bonus = bonus_spec.per_unit * bonus_progress
            if bonus_spec.cap is not None:
                bonus = min(bonus, float(bonus_spec.cap))
            base_coefficient += bonus
        additive_damage = float(spec.additive_damage)
        if spec.additive_attribute is not None:
            # 实时属性口径（2026-11-28）：附加属性按含状态的实际值。
            additive_damage += float(spec.additive_ratio) * unit_attribute_value(
                self._context, actor, spec.additive_attribute
            )
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        damage_type = self._resolve_damage_type(spec.damage_type, actor)
        if damage_type is None:
            return
        # attacker_attribute（2026-11-28 本地口径）：攻方属性覆盖，读实时值；
        # 与 ATTRIBUTELESS 互斥（解析期校验）。防方属性仍按伤害类型取。
        source_offense_override = None
        if spec.attacker_attribute is not None:
            source_offense_override = effective_unit_attribute_value(
                self._context,
                actor,
                spec.attacker_attribute,
                getattr(self._systems, "attribute_system", None),
            )
        # v5.40 follow_up_chance（整批一次判定，大陨石术陨石段口径）：写了
        # 该键时在目标循环之前对本次伤害动作判定一次（概率 < 1 才掷，走
        # _action_chance 统一求值）；中了则每个实际受伤单位各执行一次
        # follow_up（同一单位承接多次伤害只执行第一次），未中全部不执行。
        # 未写该键保持 v5.14 行为：逐伤害执行、不去重。
        batch_follow_up = spec.follow_up_chance is not None
        follow_up_hit = True
        if batch_follow_up:
            batch_chance = self._action_chance(
                spec, actor, base=spec.follow_up_chance
            )
            follow_up_hit = (
                batch_chance >= 1.0
                or self._context.random.chance(batch_chance)
            )
        follow_up_settled: set[str] = set()
        for target in targets:
            # v5.38：执行者阵亡即停（与动作循环入口同一口径）——逐目标结算
            # 中途被反击打死时，剩余目标不再以阵亡者名义提交伤害（引擎会抛
            # InvalidDamageParticipantError 中断整场对战）。已结算目标保持。
            if not actor.is_alive or self._is_finalized():
                return
            coefficient = base_coefficient
            if spec.scaling is not None:
                attribute_system = getattr(self._systems, "attribute_system", None)

                def value_of(unit_, attribute_):
                    # 口径保持不变（v4.72 改走统一入口）：INTELLIGENCE /
                    # DEFENSE 差值按双方实时值取差（下限 0）；其余属性读
                    # 攻方实时值。SPEED_DIFFERENCE 写在伤害上没有特判，
                    # 退化为攻方自身速度（历史行为）。
                    attribute_upper = str(attribute_).upper()
                    if attribute_upper == "INTELLIGENCE_DIFFERENCE":
                        own, foe = "INTELLIGENCE", "INTELLIGENCE"
                    elif attribute_upper == "DEFENSE_DIFFERENCE":
                        # 受统率差影响（承天靖世口径）：攻方统率 − 防方统率（实时）。
                        own, foe = "DEFENSE", "DEFENSE"
                    else:
                        return unit_attribute_value(self._context, actor, attribute_)
                    return max(
                        0.0,
                        effective_unit_attribute_value(
                            self._context, actor, own, attribute_system,
                        )
                        - effective_unit_attribute_value(
                            self._context, target, foe, attribute_system,
                        ),
                    )

                coefficient *= scaling_group_value(
                    self._context, actor, spec.scaling, value_of=value_of
                )
            previous_final_rate = None
            tracks_final_rate = spec.final_rate is not None
            if tracks_final_rate:
                # v4.81：damage 动作支持 final_rate（逐效果最终增减伤）——
                # 写进 damage_rules 读取的同一元数据通道，每个目标结算完
                # 就还原（嵌套结算互不影响）。
                previous_final_rate = self._context.metadata.get(
                    "arena_active_final_rate"
                )
                self._context.metadata["arena_active_final_rate"] = float(
                    spec.final_rate
                )
            try:
                damage_result = self._systems.effect_executor.execute(
                    self._context,
                    DamageEffect(
                        source_id=actor.unit_id,
                        target_id=target.unit_id,
                        damage_type=damage_type,
                        source_type=DamageSourceType.SKILL,
                        coefficient=coefficient,
                        additive_damage=additive_damage,
                        source_skill_id=source_skill_id,
                        source_ref=source_ref,
                        ignore_defense=bool(spec.ignore_defense),
                        source_offense_override=source_offense_override,
                    ),
                )
            finally:
                if tracks_final_rate:
                    if previous_final_rate is None:
                        self._context.metadata.pop(
                            "arena_active_final_rate", None
                        )
                    else:
                        self._context.metadata["arena_active_final_rate"] = (
                            previous_final_rate
                        )
            self._record_last_action_damage(actor, target, damage_result)
            # v5.14：附加动作挂在「造成/受到伤害后」——伤害真实发生后执行，
            # 目标继承本次伤害的实际目标（护卫转移后为护卫来源）。
            if spec.follow_up and self._damage_follow_up_due(damage_result):
                damage = getattr(
                    getattr(damage_result, "resolution", None), "damage", None
                )
                if not batch_follow_up:
                    self._run_damage_follow_up(
                        spec, actor, damage, source_skill_id, source_skill_slot,
                    )
                elif follow_up_hit:
                    # 整批口径：按实际受伤者执行；同一次伤害动作里护卫
                    # 来源自身也是目标时（承接两次伤害）只执行第一次。
                    target_id = str(getattr(damage, "target_id", "") or "")
                    if target_id and target_id not in follow_up_settled:
                        follow_up_settled.add(target_id)
                        self._run_damage_follow_up(
                            spec, actor, damage,
                            source_skill_id, source_skill_slot,
                        )
            # consume（v4.59）：本次伤害提交后把账本推进到触发前读数——
            # 本次用触发前进度，多目标只消费一次（循环内记账不影响本次）。
            # v4.70 修正：此前误传本次进度（读数 − 账本），第二次消费起账本
            # 偏小、后续进度被多算；账本从 0 起步时两者恰好相等，所以首触不受影响。
            if bonus_ledger_key is not None and bonus_spec.consume:
                meters.consume(self._context, bonus_ledger_key, bonus_reading)
                bonus_ledger_key = None

    @staticmethod
    def _damage_follow_up_due(damage_result) -> bool:
        """附加动作的触发判定 = 「造成/受到伤害后」触发器口径
        （``skill_trigger_system.on_damage_dealt``，v5.25 用户裁决：伤害
        动作发生过即触发，0 损兵也算）；被规避 / 免伤 / 执行权被拒
        （俘虏）都不算；抵御（伤害降为 0）按伤害发生过算。"""

        resolution = getattr(damage_result, "resolution", None)
        damage = getattr(resolution, "damage", None)
        if damage is None:
            return False
        if getattr(damage, "prevented", False):
            return getattr(damage, "prevented_by_state_id", None) == "barrier"
        return True

    def _run_damage_follow_up(
        self, spec, actor, damage, source_skill_id, source_skill_slot,
    ) -> None:
        """执行附加动作（v5.14）：目标恒继承本次伤害的实际目标，目标已阵亡
        则跳过。顺序在伤害后观察者之后——与原生写法「伤害之后接施加状态」
        一致。强制目标传入，不再套战法目标选择规则（锁定 / 挑拨）。"""

        if damage is None or self._is_finalized():
            return
        unit = self._context.units.get(getattr(damage, "target_id", "") or "")
        if unit is None or not unit.is_alive:
            return
        self.execute(
            spec.follow_up,
            actor=actor,
            source_skill_id=source_skill_id,
            source_skill_slot=source_skill_slot,
            trigger_target=unit,
            forced_targets=[unit],
        )

    def _bonus_reading(
        self, bonus_spec, reading_unit, *, source_skill_id, source_skill_slot,
        action_index: int,
    ):
        """读 ``coefficient_bonus`` 的累计量：返回（账本键，当前读数）。

        读数单位由调用方给定——伤害动作传执行者；治疗动作的 ``TARGET``
        口径传被治疗者（v4.70，逐目标）。``state_applied`` 的来源判定：
        SELF = 只数本战法施加的（缺省）。账本锚点：UNIT / TARGET 锚读数
        单位本人；TEAM 锚其所在队伍（执行者是每回合动态判定的战法（如
        桃园结义的统率最高者）时，队伍口径的进度必须跨执行者连续，否则
        换人即清零、加成虚高）。
        """

        source_skill_filter = None
        if bonus_spec.meter == "state_applied":
            if bonus_spec.source_skill == "SELF":
                source_skill_filter = source_skill_id
            elif bonus_spec.source_skill != "ANY":
                source_skill_filter = bonus_spec.source_skill
        ledger_owner = (
            reading_unit.team_id
            if bonus_spec.scope == "TEAM"
            else reading_unit.unit_id
        )
        key = meters.ledger_key(
            ledger_owner,
            source_skill_slot,
            action_index,
            bonus_spec.meter,
            bonus_spec.scope,
            bonus_spec.state_id,
            bonus_spec.source_skill,
        )
        reading_value = meters.reading(
            self._context,
            bonus_spec.meter,
            "UNIT" if bonus_spec.scope == "TARGET" else bonus_spec.scope,
            reading_unit.unit_id,
            state_id=bonus_spec.state_id,
            source_skill_filter=source_skill_filter,
        )
        return key, reading_value

    def _select_state_candidates(self, spec, target):
        """多候选选取：sequential 取前 N 个；random 按 owned/lacked 权重
        不放回抽取 N 个（全 0 权重回退均匀随机）。"""

        candidates = list(spec.state_candidates)
        amounts = min(spec.apply_amounts or 1, len(candidates))
        if (spec.apply_type or "sequential") != "random":
            return candidates[:amounts]
        weights_cfg = spec.select_weights or {"owned": 1, "lacked": 1}
        selected = []
        while len(selected) < amounts and candidates:
            weights = []
            for candidate in candidates:
                owned = bool(
                    self._context.states.find(
                        owner_id=target.unit_id, state_id=candidate.state_id
                    )
                )
                weight = (
                    weights_cfg.get("owned", 1)
                    if owned
                    else weights_cfg.get("lacked", 1)
                )
                weights.append(max(0, int(weight)))
            total = sum(weights)
            if total <= 0:
                index = self._context.random.randint(0, len(candidates) - 1)
            else:
                roll = self._context.random.random() * total
                index = len(weights) - 1
                cumulative = 0.0
                for i, weight in enumerate(weights):
                    cumulative += weight
                    if roll < cumulative:
                        index = i
                        break
            selected.append(candidates.pop(index))
        return selected

    def _apply_first_layer_snapshot(
        self, effect, effective_spec, actor, source_skill_id, target,
    ):
        """龙胆首层快照（v4.87 口径 9，仅 ``first_layer_snapshot`` 定义用）。

        首层 = 目标真正获得首层时刻的实时属性 × 有效 rate 换算成固定增量，
        写入隐藏记录状态 ``<state_id>_first_mark`` 整场保存；后续层（含
        清空后再获得）一律复制记录值——不作为 attribute_up 通则。
        """

        special_def = get_special_state_def(effective_spec.state_id)
        if special_def is None or not special_def.first_layer_snapshot:
            return effect
        params = effect.runtime_params
        effects = getattr(params, "special_effects", None)
        if not effects:
            return effect
        rate = None
        for item in effects:
            if getattr(item, "kind", None) == "attribute_up":
                rate = float(getattr(item, "rate", 0.0) or 0.0)
                break
        if rate is None:
            return effect
        record_id = f"{effective_spec.state_id}_first_mark"
        record = None
        for instance in self._context.states.find(
            owner_id=target.unit_id, state_id=record_id
        ):
            record = instance
            break
        if record is not None:
            deltas = getattr(record.runtime_params, "snapshot_deltas", None)
        else:
            from .attribute_store import _STORED_ATTRIBUTES

            deltas = tuple(
                (
                    attr,
                    unit_attribute_value(
                        self._context, target, attr.upper()
                    ) * rate,
                )
                for attr in _STORED_ATTRIBUTES
            )
            # 隐藏记录状态：无效果原语、不驱散、整场有效（report 过滤不渲染）。
            self._systems.effect_executor.execute(
                self._context,
                ApplyStateEffect(
                    state_id=record_id,
                    owner_id=target.unit_id,
                    source_id=actor.unit_id,
                    source_skill_id=source_skill_id,
                    removable=False,
                    runtime_params=SpecialStateParams(
                        snapshot_deltas=deltas
                    ),
                ),
            )
        if not deltas:
            return effect
        fixed = tuple(deltas)
        new_effects = tuple(
            replace(item, fixed_deltas=fixed)
            if getattr(item, "kind", None) == "attribute_up"
            else item
            for item in effects
        )
        return replace(
            effect,
            runtime_params=replace(params, special_effects=new_effects),
        )

    def _execute_multi_state(
        self, spec, actor, source_skill_id, source_skill_slot, targets,
        trigger_target=None,
    ):
        """多候选状态动作：每个目标整体判定一次 chance，再按选取规则
        逐个候选施加（候选 chance 强制 1.0，经 _execute_state 单状态路径
        复用全部施加语义：叠层/刷新/特殊缩放等）。"""

        for target in targets:
            # 整体判定：顶层 chance 及其 scaling / cap / floor / bonus
            # （v4.61 补齐——此前顶层 chance 解析后被丢弃，恒为 1.0）。
            apply_chance = self._state_apply_chance(spec, actor, target)
            if apply_chance < 1.0 and not self._context.random.chance(apply_chance):
                continue
            for candidate in self._select_state_candidates(spec, target):
                self._execute_state(
                    candidate,
                    actor,
                    source_skill_id,
                    source_skill_slot,
                    forced_targets=[target],
                    trigger_target=trigger_target,
                )

    def _execute_state(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None,
                       continues_run=False):
        # v4.96（疾风骤雨）：repeat 循环内的轮序门槛——当前轮（1 起）未达
        # 下限则本动作跳过（第 3/4 击附带禁疗）。
        index_min = getattr(spec, "iteration_index_min", None)
        if index_min is not None:
            current = getattr(self, "_repeat_iteration_index", None)
            if current is None or current < index_min:
                return
        # target_count 透传给 CHOOSE_N_* 目标模式（否则只取 1 人再截断）；
        # v4.97：写 [min, max] 区间时每次执行均匀随机取 N（与 damage 动作同口径）。
        count = spec.target_count or 1
        count_max = spec.target_count_max or count
        if (
            forced_targets is None
            and (spec.target_mode or "").upper() == "CONTROLLED_ENEMIES"
        ):
            # v4.92：处于控制状态的敌军（梦·燕人咆哮偶数段）——需要状态
            # 有效性判定，在类内解析后以 forced_targets 下传。
            forced_targets = self._controlled_enemy_targets(actor)
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
            count_min=count, count_max=count_max,
            event_actor=getattr(self, "_trigger_event_actor", None),
        )
        if getattr(spec, "same_faction_as_owner", False) and targets:
            # v5.34（天命）：同阵营筛选——只对与施加者（触发器拥有者）
            # 阵容阵营相同的单位生效（含施加者自己）；阵营缺失按空串比较
            #（未标注阵营视为同成分，潜龙阵互异判定同口径）。
            owner_faction = str(getattr(actor, "faction", None) or "")
            targets = [
                unit
                for unit in targets
                if str(getattr(unit, "faction", None) or "") == owner_faction
            ]
        if targets and not getattr(self, "_suppress_target_rewrite", False):
            # v5.35（济世 / 机巧）：目标改写修饰器——按执行者登记的修饰
            # 条目重写本次施加的目标名单（我军全体 / 随机 N 名我军）。
            # （group 层已改写并抑制内层二次改写——济世返工，2026-12-26。）
            targets = self._rewrite_targets_for_modifiers(
                actor, source_skill_id, source_skill_slot, targets,
                state_id=spec.state_id,
            )
        if spec.state_candidates:
            self._execute_multi_state(
                spec, actor, source_skill_id, source_skill_slot, targets,
                trigger_target=trigger_target,
            )
            return
        if not targets:
            return
        effective_spec = spec
        rate_bonus = (
            _bonus_total(spec.rate_bonus, self._context, actor)
            if spec.state_id in ARENA_MODIFIER_STATE_IDS
            else 0.0
        )
        # v5.35（长虑）：状态幅度的修饰器相对乘子（如攻心比例相对 ×1.30）。
        rate_modifier_multiplier = self._modifier_rate_multiplier(
            actor, source_skill_id, source_skill_slot, spec.state_id
        )
        if (
            spec.rate is not None
            and spec.state_id != "chain_link"
            and (
                spec.rate_scaling is not None
                or rate_bonus != 0.0
                or spec.rate_floor is not None
                or spec.rate_cap is not None
                or spec.rate_per_stack is not None
                or rate_modifier_multiplier != 1.0
            )
        ):
            # v4.80 两处口径：
            # - rate_cap 单独出现（无缩放/加成/下限）也要执行上限——此前
            #   进入条件漏了 rate_cap，写了不生效；
            # - chain_link 跳过本段通用缩放：它的 rate_scaling 由下方
            #   ratio_factor 专用通道冻结，引擎按 ratio × ratio_factor 取值，
            #   在这里再缩放一次 rate 会双重放大（连环计原生路径无此问题）。
            scaled = float(spec.rate)
            if spec.rate_scaling is not None:
                # v4.55：读“当前有效属性”（经引擎 AttributeSystem，含已施加
                # 的属性状态修正；与并州突骑「行动者当前最高属性」同口径）。
                # 国之桢干②③按描述顺序执行，须读到①提升后的统率。
                # v4.72 改走统一入口（取值口径不变：施加者实时属性）。
                scaled *= scaling_group_value(
                    self._context, actor, spec.rate_scaling,
                    value_of=lambda unit_, attribute_: effective_unit_attribute_value(
                        self._context, unit_, attribute_,
                        getattr(self._systems, "attribute_system", None),
                    ),
                )
            if rate_modifier_multiplier != 1.0:
                scaled *= rate_modifier_multiplier
            scaled += rate_bonus
            if spec.rate_per_stack is not None:
                # v4.83（操权御衡口径）：幅度按自己身上标记状态的层数加成
                #（加法：rate + per_stack × 层数；施加时冻结——第 3 回合
                # 施加时读到含本轮偷取新层的层数）。层数 = 该状态实例数。
                stack_state_id, per_stack = spec.rate_per_stack
                stacks = len(
                    self._context.states.find(
                        owner_id=actor.unit_id, state_id=stack_state_id
                    )
                )
                scaled += float(per_stack) * stacks
            # v4.79：先夹下限、再夹上限（傲睨王侯"受伤增加"不低于 15%）。
            if spec.rate_floor is not None:
                scaled = max(float(spec.rate_floor), scaled)
            if spec.rate_cap is not None:
                scaled = min(float(spec.rate_cap), scaled)
            effective_spec = replace(spec, rate=max(0.0, min(1.0, scaled)))
        # v4.55（国之桢干）：状态数值 × 指定阵营的指定类型战法总数——
        # 乘在缩放与 cap/floor 截取之后（用户口径 2026-11-27）；总数为 0
        # 时不施加该状态。计数在战斗构建时写入 metadata（按携带人次计）。
        if spec.rate_count is not None and effective_spec.rate is not None:
            counts = (self._context.metadata or {}).get(
                "arena_team_skill_type_counts"
            ) or {}
            if spec.rate_count.side == "TEAM":
                side_id = actor.team_id
            else:
                side_id = "B" if actor.team_id == "A" else "A"
            side_counts = counts.get(side_id) or {}
            total = sum(
                int(side_counts.get(skill_type, 0))
                for skill_type in spec.rate_count.skill_types
            )
            if total <= 0:
                return
            effective_spec = replace(
                effective_spec,
                rate=max(0.0, min(0.999, float(effective_spec.rate) * total)),
            )

        # 治疗转移目标解析（heal_transfer / 特殊状态 healing_transfer 效果）：
        # 模式（SELF = 施加者）按施加者解析成具体 ID，冻结进参数。
        if getattr(spec, "transfer_target", None):
            resolved_targets = resolve_transfer_target_ids(
                spec.transfer_target,
                holder_id=None,
                actor_id=actor.unit_id,
            )
            effective_spec = replace(
                effective_spec,
                transfer_targets_resolved=resolved_targets,
            )

        # v5.35（闭月）：damage_share 分担者目标模式按施法者解析成具体
        # unit_id 冻结（「选择一名敌军为自身分担伤害」：持有者=自己、
        # 分担者=选中的敌军；缺省仍走 "__applier__"）。
        if (
            getattr(spec, "share_sharer_target", None)
            and spec.state_id == "damage_share"
        ):
            sharer_targets = _select_action_targets(
                self._context, actor, spec.share_sharer_target,
                trigger_target=trigger_target,
                event_actor=getattr(self, "_trigger_event_actor", None),
            )
            effective_spec = replace(
                effective_spec,
                share_sharer_id=(
                    sharer_targets[0].unit_id if sharer_targets else None
                ),
            )

        # 原生概率参数（v4.61）：trigger_chance_odd / trigger_chance_even /
        # skip_prepare_chance / commander_skip_prepare_chance / dispel_chance 的
        # _scaling / _cap / _floor 在施加时按施加者属性求值并冻结进参数。
        # jin_nang 的奇偶概率未配置自身缩放时沿用施加概率的 chance_scaling
        # （历史口径）。guard 的 dispel_chance 只读专用键 dispel_chance_scaling
        # （v4.71：output_scaling 借用通道已废弃，解析期直接报错）。
        native_updates: dict[str, float] = {}
        for field_name in NATIVE_CHANCE_FIELDS.get(spec.state_id, ()):
            base = getattr(spec, field_name, None)
            if base is None:
                continue
            scaling = getattr(spec, f"{field_name}_scaling", None)
            if (
                scaling is None
                and spec.state_id == "jin_nang"
                and field_name in ("trigger_chance_odd", "trigger_chance_even")
            ):
                scaling = spec.chance_scaling
            if scaling is None:
                if (
                    getattr(spec, f"{field_name}_cap", None) is None
                    and getattr(spec, f"{field_name}_floor", None) is None
                ):
                    continue
            native_updates[field_name] = resolve_chance(
                base,
                chance_factor_sum(self._context, actor, scaling),
                floor=getattr(spec, f"{field_name}_floor", None),
                cap=getattr(spec, f"{field_name}_cap", None),
            )
        if spec.state_id == "jin_nang" and spec.trigger_chance_odd is not None:
            # 来源智力快照一并冻结（施加时取施加者=SP诸葛亮的值）。
            source_intelligence = unit_attribute_value(
                self._context, actor, "INTELLIGENCE"
            )
            native_updates["source_intelligence"] = float(source_intelligence)
        if native_updates:
            effective_spec = replace(effective_spec, **native_updates)
        effect_chance_bonus = _bonus_total(
            spec.effect_chance_bonus, self._context, actor
        )
        if spec.effect_chance is not None and (
            spec.effect_chance_scaling is not None
            or effect_chance_bonus != 0.0
            or spec.effect_chance_cap is not None
            or spec.effect_chance_floor is not None
        ):
            effective_spec = replace(
                effective_spec,
                effect_chance=unit_chance(
                    self._context,
                    actor,
                    spec.effect_chance,
                    spec.effect_chance_scaling,
                    effect_chance_bonus,
                    floor=spec.effect_chance_floor,
                    cap=spec.effect_chance_cap,
                ),
            )
        if (
            spec.scaling is not None
            and spec.continuous_damage_coefficient is not None
        ):
            # v4.72 改走统一入口（取值口径不变：施加者实时属性，无差值特判）。
            factor = scaling_group_value(self._context, actor, spec.scaling)
            effective_spec = replace(
                effective_spec,
                continuous_damage_coefficient=(
                    spec.continuous_damage_coefficient * factor
                ),
            )
        if (
            spec.heal_coefficient is not None
            and getattr(spec, "heal_coefficient_scaling", None) is not None
        ):
            # v4.96：first_aid / recuperation 治疗系数施加时冻结倍率
            #（陷阵营高顺统领：治疗率额外受统率影响）。
            factor = scaling_group_value(
                self._context, actor, spec.heal_coefficient_scaling
            )
            effective_spec = replace(
                effective_spec,
                heal_coefficient=spec.heal_coefficient * factor,
            )
        if (
            getattr(spec, "share_weapon_reduction", None) is not None
            and getattr(spec, "share_weapon_reduction_scaling", None) is not None
        ):
            # v4.96（肉身铁壁）：damage_share 承担的兵刃伤害额外降低比例
            # 施加时冻结（周泰：基数 30% 受统率放大，满统率 63%）。
            factor = scaling_group_value(
                self._context, actor, spec.share_weapon_reduction_scaling
            )
            effective_spec = replace(
                effective_spec,
                share_weapon_reduction=min(
                    1.0, spec.share_weapon_reduction * factor
                ),
            )

        # 特殊状态效果内联缩放（rate_scaling_*）：按施加者当前属性冻结幅度。
        special_def_for_scale = get_special_state_def(effective_spec.state_id)
        attribute_values = None
        if special_def_for_scale is not None:
            scale_attrs = special_state_scaling_attributes(special_def_for_scale)
            if scale_attrs:
                attribute_values = {
                    attr: unit_attribute_value(self._context, actor, attr)
                    for attr in scale_attrs
                }
        # v5.35（行雨）：持续回合增量修饰器——每次施加时独立掷骰，加到
        # expires_round（= 持续回合）上。预备状态（如兴云布雨的水攻）的
        # expires_round 就是转换后的 payload 持续回合，同样生效。
        duration_add = self._modifier_duration_add(
            actor, source_skill_id, source_skill_slot, spec.state_id
        )
        if duration_add and effective_spec.expires_round is not None:
            effective_spec = replace(
                effective_spec,
                expires_round=effective_spec.expires_round + duration_add,
            )

        for target in targets:
            # 重施裁决（v4.62）：不可叠加、不可刷新的状态已持有（含失效中）
            # 时施加无效——在施加概率掷骰与同来源刷新之前判定，不消耗任何
            # 随机数（2026-11-29 用户口径）。免疫按"同一份名单"算同类。
            if reapply_blocked(
                self._context,
                state_id=spec.state_id,
                owner_id=target.unit_id,
                source_id=actor.unit_id,
                source_skill_id=source_skill_id,
            ):
                continue
            if (
                spec.state_id == "immunity"
                and spec.immune_state
                and immunity_blocked_by(
                    self._context,
                    target.unit_id,
                    spec.immune_state,
                )
            ):
                from .reapplication import REAPPLY_ALREADY_HELD_REASON

                self._context.event_bus.publish(
                    event_type=EventType.STATE_APPLICATION_REJECTED,
                    phase=self._context.current_phase,
                    round_no=self._context.current_round,
                    actor_id=actor.unit_id,
                    target_id=target.unit_id,
                    payload={
                        "state_id": spec.state_id,
                        "source_skill_id": source_skill_id,
                        "reason": REAPPLY_ALREADY_HELD_REASON,
                    },
                )
                continue
            # TARGET_STATE bonus 依赖每个目标当前持有的状态，必须在目标循环内
            # 单独计算施加概率，不能复用施放前算好的全局 chance。
            apply_chance = self._state_apply_chance(
                spec,
                actor,
                target,
                extra_bonus=self._modifier_apply_chance_add(
                    actor, source_skill_id, source_skill_slot, spec.state_id
                ),
            )
            if apply_chance < 1.0 and not self._context.random.chance(
                apply_chance
            ):
                continue
            if not self._state_condition_matches(spec, actor, target):
                continue
            with self._admission_scope(
                effective_spec.admission_group, continues_run=continues_run,
                target=target,
            ):
                self._execute_state_on_target(
                    effective_spec, spec, actor, source_skill_id,
                    source_skill_slot, target, attribute_values,
                )

    def _execute_state_on_target(
        self, effective_spec, spec, actor, source_skill_id,
        source_skill_slot, target, attribute_values,
    ) -> None:
        """把一个 state 动作施加给单个目标（在施加上下文内调用）。"""

        from .custom_skills import (
            CONTINUOUS_DAMAGE_STATES,
            build_apply_state_effect,
            effect_chance_in_params,
        )
        from .state_uses import USES_CONSUMED_STATE_IDS, register_state_uses

        # v5.35（奇算 / 奇门）：效果判定成功概率的修饰器增量——逐目标计算
        #（奇门带 target_label 过滤：只对带标签的目标加）。声明了
        # effect_chance 的状态才存在“效果判定”，未声明的维持原状。
        effect_chance_add = self._modifier_effect_chance_add(
            actor, source_skill_id, source_skill_slot, spec.state_id, target
        )
        if effect_chance_add and effective_spec.effect_chance is not None:
            effective_spec = replace(
                effective_spec,
                effect_chance=max(
                    0.0,
                    min(1.0, float(effective_spec.effect_chance) + effect_chance_add),
                ),
            )

        if (
            effective_spec.uses is not None
            and effective_spec.state_id in USES_CONSUMED_STATE_IDS
        ):
            # v4.82 通用 uses：施加点登记（覆盖式，重施=按最新值重置）。
            # 乐观登记——刚毅/免疫拒绝时残留孤儿 key 无害（消费按现存
            # 实例扫描）。抵御/警戒走引擎次数通道，不进账本。
            register_state_uses(
                self._context, target.unit_id, effective_spec.state_id,
                source_skill_id, effective_spec.uses,
            )

        effect = build_apply_state_effect(
            effective_spec,
            owner_id=target.unit_id,
            source_id=actor.unit_id,
            source_skill_id=source_skill_id,
            attribute_values=attribute_values,
        )
        effect = self._apply_first_layer_snapshot(
            effect, effective_spec, actor, source_skill_id, target
        )
        if (
            effective_spec.state_id == "chain_link"
            and (effective_spec.rate_scaling or effective_spec.heal_ratio_scaling)
            and effect.runtime_params is not None
        ):
            # 铁索连环（v4.71）：反馈/治疗比例的智力缩放因子施加时冻结——
            # 与 apply_states 原生路径（scaling.py）同口径（此前 JSON 动作
            # 路径的因子恒为 1.0，缩放键不生效）。
            effect = replace(
                effect,
                runtime_params=replace(
                    effect.runtime_params,
                    ratio_factor=(
                        scaling_factor(
                            self._context, actor, effective_spec.rate_scaling
                        )
                        if effective_spec.rate_scaling is not None
                        else getattr(effect.runtime_params, "ratio_factor", 1.0)
                    ),
                    heal_factor=(
                        scaling_factor(
                            self._context, actor,
                            effective_spec.heal_ratio_scaling,
                        )
                        if effective_spec.heal_ratio_scaling is not None
                        else getattr(effect.runtime_params, "heal_factor", 1.0)
                    ),
                ),
            )
        duration = effective_spec.expires_round
        effect = replace(
            effect,
            expires_round=(
                self._context.current_round + duration
                if duration is not None
                and self._context.current_round > 0
                and not effective_spec.prepared
                else duration
            ),
            source_ref=self._effect_source(
                actor, source_skill_id, source_skill_slot
            ),
            **self._admission_fields(),
        )
        if effective_spec.removable is not None:
            effect = replace(effect, removable=effective_spec.removable)
        if (
            effective_spec.state_id in CONTINUOUS_DAMAGE_STATES
            and getattr(effect.runtime_params, "lifecycle_window", None)
            is not None
        ):
            # 持续伤害跳伤窗口按施加时刻重算（2026-11-26 修复）：JSON 入口
            # 此前写死「战前第 0 回合施加、可结算 1..expires_round」——战斗
            # 中后期施加的 DOT（如水淹七军的水攻、锦帆军的溃逃）窗口全部
            # 过期，从不跳伤。改为引擎的动态窗口：目标本回合未行动 → 当回
            # 合起算（首次跳伤当回合），已行动 → 下回合起算；可结算次数
            # 保持原窗口长度（= expires_round / duration）。
            lifecycle_system = getattr(
                self._systems, "state_lifecycle_system", None
            )
            calc = getattr(
                lifecycle_system, "calculate_lifecycle_window", None
            )
            window = effect.runtime_params.lifecycle_window
            if calc is not None and window is not None:
                duration_rounds = (
                    window.last_eligible_round
                    - window.first_eligible_round
                    + 1
                )
                effect = replace(
                    effect,
                    runtime_params=replace(
                        effect.runtime_params,
                        lifecycle_window=calc(
                            self._context,
                            owner_id=target.unit_id,
                            duration_rounds=duration_rounds,
                        ),
                    ),
                )
        existing = self._context.states.find(
            owner_id=target.unit_id, state_id=effect.state_id
        )
        same_source = [
            item
            for item in existing
            if item.source_id == actor.unit_id
            and item.source_skill_id == source_skill_id
        ]

        # 警戒：单实例多层（remaining_uses 累加），每次触发只消耗一层。
        if effect.state_id == "vigilance":
            if (
                existing
                and isinstance(existing[-1].runtime_params, AlertStateParams)
                and isinstance(effect.runtime_params, AlertStateParams)
            ):
                current = existing[-1].runtime_params
                merged = replace(
                    effect.runtime_params,
                    remaining_uses=(
                        current.remaining_uses
                        + effect.runtime_params.remaining_uses
                    ),
                )
                self._refresh_state(
                    actor,
                    source_skill_id,
                    source_skill_slot,
                    existing[-1].instance_id,
                    effective_spec.expires_round,
                    merged,
                    spec=spec,
                    effective_spec=effective_spec,
                )
                return

        stack_mode = spec.stack_mode or "refresh"
        if effect.state_id == "intimidation":
            # 威慑重写（v4.57）：永远走引擎协调器完整施加（随机绑定一个
            # 非阵法战法 + 多实例共存），不参与同来源刷新/叠加逻辑；
            # 全部被绑定/刚毅拒绝时施加失败（引擎发布拒绝事件）。
            self._systems.effect_executor.execute(self._context, effect)
            return
        if stack_mode == "accumulate" and same_source:
            current_params = same_source[-1].runtime_params
            arena_params = _arena_params_type()
            if isinstance(current_params, arena_params) and isinstance(
                effect.runtime_params, arena_params
            ):
                stacks = int(getattr(current_params, "stacks", 1)) + 1
                if spec.max_stacks is not None and stacks > spec.max_stacks:
                    return
                merged = replace(
                    effect.runtime_params,
                    rate=current_params.rate + effect.runtime_params.rate,
                    stacks=stacks,
                )
                self._refresh_state(
                    actor,
                    source_skill_id,
                    source_skill_slot,
                    same_source[-1].instance_id,
                    effective_spec.expires_round,
                    merged,
                    spec=spec,
                    effective_spec=effective_spec,
                )
                return

        if effect.state_id == "provoke" and existing:
            # 挑拨重施（2027-01-01 用户裁决，v5.41）：一个目标不允许存在
            # 两个挑拨状态。已有他源实例（含被伪报 / 威慑压制中的）时：
            # 描述写明会刷新（refreshable）→ 新的挑拨覆盖旧的——移除他源
            # 实例后照常施加（施加者 = 新来源、时长按新施加计）；未声明
            # refreshable → 已被 reapply_blocked 按「已持有 / 再施加无效」
            # 拒绝（此处防御性兜底）。同来源实例仍走下方既有刷新路径
            # （虎踞零陵连续命中 STATE_REFRESHED 行为不变）。
            declaration = declaration_for(self._context, effect)
            foreign = [item for item in existing if item not in same_source]
            if foreign and not declaration.get("refreshable"):
                return
            if foreign:
                lifecycle = self._systems.state_lifecycle_system
                for item in foreign:
                    lifecycle.remove(self._context, item.instance_id)
        if stack_mode == "instance":
            # 本地口径：instance 叠层的层数按目标身上该状态的全部实例计
            # （跨来源统一计数，如掠阵由多个战法共同叠层）。v5.10（百战
            # 无怯）：声明了 stack_group 的 arena 增减伤层只按**同组**实例
            # 计数——本战法的层独立成组，不与其他来源的同状态层抢上限。
            if spec.max_stacks is not None:
                if spec.stack_group is not None:
                    counted = [
                        item
                        for item in existing
                        if getattr(
                            item.runtime_params, "stack_group", None
                        ) == spec.stack_group
                    ]
                else:
                    counted = existing
                if len(counted) >= spec.max_stacks:
                    return
        elif same_source:
            # refresh（默认）：同来源同战法 → 刷新，不叠加。
            self._refresh_state(
                actor,
                source_skill_id,
                source_skill_slot,
                same_source[-1].instance_id,
                effective_spec.expires_round,
                effect.runtime_params,
                spec=spec,
                effective_spec=effective_spec,
            )
            return
        if (
            spec.max_stacks is not None
            and spec.state_id in ("weapon_lifesteal", "strategy_lifesteal")
        ):
            existing_lifesteal = [
                item
                for item in self._context.states.find(
                    owner_id=target.unit_id, state_id=spec.state_id
                )
                if item.source_id == actor.unit_id
                and item.source_skill_id == source_skill_id
            ]
            if len(existing_lifesteal) >= spec.max_stacks:
                return
        # 生效概率（v4.61 补齐）：JSON 动作里给"无原生概率参数"的普通状态写
        # effect_chance 时，经一次性覆盖通道传给状态生效闸门——此前这类
        # 状态的 effect_chance 被静默忽略。生效概率已冻结进原生参数的状态
        # （缴械 / 规避 / 刚毅 / 明策 / 会心 / 承天守护等）由状态自身判定，
        # 不走这里（否则闸门会重复掷骰）。
        gate_chance = (
            effective_spec.effect_chance
            if effective_spec.effect_chance is not None
            and not effect_chance_in_params(effective_spec.state_id)
            else None
        )
        previous_override = None
        if gate_chance is not None:
            previous_override = self._context.metadata.get(
                ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY
            )
            self._context.metadata[ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY] = {
                "source_id": actor.unit_id,
                "owner_id": target.unit_id,
                "state_id": effective_spec.state_id,
                "chance": gate_chance,
            }
        try:
            self._systems.effect_executor.execute(self._context, effect)
        except ValueError as exc:
            if "GUARD_ALREADY_PRESENT" in str(exc):
                # 援护（本地口径）：目标已持有援护 → 施加失败，发布事件
                # 供战报提示；同组其余状态（如休整）照常施加。
                self._context.event_bus.publish(
                    event_type=EventType.STATE_APPLICATION_REJECTED,
                    phase=self._context.current_phase,
                    round_no=self._context.current_round,
                    actor_id=actor.unit_id,
                    target_id=target.unit_id,
                    payload={
                        "state_id": effect.state_id,
                        "source_skill_id": source_skill_id,
                        "reason": "GUARD_ALREADY_PRESENT",
                    },
                )
                return
            if "already exists on unit" not in str(exc):
                raise
            existing = self._context.states.find(
                owner_id=target.unit_id, state_id=effect.state_id
            )
            if existing:
                duration = None
                if effect.expires_round is not None:
                    duration = max(
                        1, effect.expires_round - self._context.current_round
                    )
                self._systems.state_lifecycle_system.refresh(
                    self._context,
                    instance_id=existing[-1].instance_id,
                    source_id=actor.unit_id,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    duration_rounds=duration,
                    runtime_params=effect.runtime_params,
                )
        finally:
            if gate_chance is not None:
                # 一次性覆盖用完即还原（只作用于上面这一次施加）。
                if previous_override is None:
                    self._context.metadata.pop(
                        ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY, None
                    )
                else:
                    self._context.metadata[
                        ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY
                    ] = previous_override
            # 层数计数状态（本地口径）：施加后若层数达到 max_stacks，
            # 派发 STATE_STACKS_REACHED（施加者的绑定先触发）。
            if (
                stack_mode == "instance"
                and spec.max_stacks is not None
                and self._systems.skill_trigger_system is not None
                and "already exists" not in str(locals().get("exc", ""))
            ):
                total = len(
                    self._context.states.find(
                        owner_id=target.unit_id, state_id=effect.state_id
                    )
                )
                if total >= spec.max_stacks:
                    self._systems.skill_trigger_system.on_stacks_reached(
                        self._context,
                        state_id=effect.state_id,
                        holder=target,
                        applier=actor,
                        stacks=total,
                        threshold=spec.max_stacks,
                    )

    def _refresh_state(
        self,
        actor,
        source_skill_id,
        source_skill_slot,
        instance_id: str,
        duration_rounds,
        runtime_params,
        *,
        spec=None,
        effective_spec=None,
        removable=None,
    ) -> None:
        """刷新既有实例（v4.62 补齐此前会丢的字段）。

        - 优先级 / 显性失去条件：引擎 refresh 缺省会把 priority 重置为
          NORMAL、清空 loss_conditions，这里按本次声明传回；
        - removable 按本次声明（缺省取 effective_spec.removable；
          ``_apply_attribute_state`` 的同种覆盖显式传入；None = 沿用旧值）；
        - 施加组与批次：引擎 refresh 不更新，刷新后回写为本次值；
        - 生效概率：缩放后的值可能与首施不同，重登记（仅无原生概率参数
          的状态走框架闸门）。
        """

        updated = self._systems.state_lifecycle_system.refresh(
            self._context,
            instance_id=instance_id,
            source_id=actor.unit_id,
            source_skill_id=source_skill_id,
            source_skill_slot=source_skill_slot,
            duration_rounds=duration_rounds,
            runtime_params=runtime_params,
            priority=getattr(spec, "priority", None) or "NORMAL",
            loss_conditions=tuple(
                getattr(spec, "loss_conditions", ()) or ()
            ),
            removable=(
                removable
                if removable is not None
                else getattr(effective_spec, "removable", None)
            ),
        )
        fields = self._admission_fields()
        group = fields.get("admission_group")
        batch = fields.get("admission_batch")
        if (getattr(updated, "admission_group", None), getattr(
            updated, "admission_batch", None
        )) != (group, batch):
            self._context.states.replace(
                replace(
                    updated,
                    admission_group=group,
                    admission_batch=batch,
                )
            )
        if effective_spec is not None and getattr(
            effective_spec, "effect_chance", None
        ) is not None and not effect_chance_in_params(effective_spec.state_id):
            register_instance_effect_chance(
                self._context,
                instance_id,
                float(effective_spec.effect_chance),
            )

    def _state_apply_chance(self, spec, actor, target, extra_bonus: float = 0.0) -> float:
        """计算单个目标的最终状态施加概率。

        公式（v4.61 统一写法）：``chance × Σchance_scaling 倍率
        + chance_bonus × 进阶数 + Σ bonus.amount``，再依次执行
        ``chance_floor``、``chance_cap``，最后 clamp 到 [0, 1]。

        ``extra_bonus``（v5.35 乔装）：修饰器的控制施加概率增量（百分点
        加法），在 scaling 之后、floor / cap 之前并入。
        """

        return unit_chance(
            self._context,
            actor,
            spec.chance,
            spec.chance_scaling,
            _bonus_total(spec.chance_bonus, self._context, actor),
            self._state_bonus_for_target(spec, actor, target),
            extra_bonus,
            floor=spec.chance_floor,
            cap=spec.chance_cap,
        )

    def _state_bonus_for_target(self, spec, actor, target) -> float:
        """按 ``bonus`` 数组累加当前目标的施加概率加成。"""

        flags = (getattr(self._context, "metadata", None) or {}).get(
            SKIN_FLAGS_KEY
        )
        collection_skin, dynamic_skin = (flags or {}).get(
            getattr(actor, "unit_id", None), (False, False)
        )
        total = 0.0
        for bonus in getattr(spec, "bonus", ()):
            if not self._bonus_position_matches(
                bonus.owner_position, actor
            ):
                continue
            if bonus.source == "ADVANCEMENT":
                total += float(bonus.amount) * float(
                    getattr(actor, "advancement_stars", 0) or 0
                )
            elif bonus.source == "COLLECTION":
                if collection_skin:
                    total += float(bonus.amount)
            elif bonus.source == "DYNAMIC":
                if dynamic_skin:
                    total += float(bonus.amount)
            elif bonus.source == "TARGET_STATE":
                instances = self._effective_state_instances(
                    target.unit_id, bonus.state_id, bonus.state_ids
                )
                if not instances:
                    continue
                layers = 1 if bonus.stack_mode == "ONCE" else len(instances)
                total += float(bonus.amount) * layers
        return total

    def _effective_state_instances(
        self, owner_id: str, state_id: str | None, state_ids: tuple[str, ...] = ()
    ):
        """读取目标当前生效的状态实例；忽略已压制/失效的状态。

        ``state_ids`` 为多状态"任一"口径：合并列表内全部状态的实例
        （ONCE 有任意一个即计 1 层；PER_STACK 按各状态层数合计）。
        """

        if state_ids:
            policy = getattr(self._systems, "state_effectiveness_policy", None)
            instances: list = []
            for listed_id in state_ids:
                if policy is not None:
                    instances.extend(
                        policy.effective_instances(
                            self._context, owner_id, listed_id
                        )
                    )
                else:
                    instances.extend(
                        self._context.states.find(
                            owner_id=owner_id, state_id=listed_id
                        )
                    )
            return tuple(instances)
        if state_id is None:
            return ()
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            return policy.effective_instances(
                self._context, owner_id, state_id
            )
        return tuple(
            self._context.states.find(
                owner_id=owner_id, state_id=state_id
            )
        )

    @staticmethod
    def _bonus_position_matches(required: str | None, actor) -> bool:
        if required is None:
            return True
        position = getattr(actor, "lineup_position", None)
        if position is None:
            return False
        position = int(position)
        if required == "COMMANDER":
            return position == 0
        if required == "NOT_COMMANDER":
            return position != 0
        if required == "DEPUTY_1":
            return position == 1
        if required == "DEPUTY_2":
            return position == 2
        return False

    def _state_condition_matches(self, spec, actor, target) -> bool:
        """``target_attribute_below_actor``：目标该属性严格低于施放者才生效。
        ``target_attributes_sum_below_actor``：目标多属性之和严格低于施放者
        同属性和才生效（v4.92 梦·威震华夏恐惧筛选）。
        ``target_position``（v5.35 将行其疾）：目标位置匹配才生效
        （COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2）。
        ``target_names``：仅对名单中的武将名生效（如黄巾副将名单）。"""

        names = tuple(getattr(spec, "target_names", ()) or ())
        if names and target.name not in names:
            return False
        position_required = getattr(spec, "target_position", None)
        if position_required is not None:
            position = getattr(target, "lineup_position", None)
            position_name = (
                getattr(position, "name", None) if position is not None else None
            )
            if (position_name or "").upper() != str(position_required).upper():
                return False
        attribute = getattr(spec, "target_attribute_below_actor", None)
        if attribute is None:
            sum_attrs = tuple(
                getattr(spec, "target_attributes_sum_below_actor", ()) or ()
            )
            if not sum_attrs:
                return True
            target_sum = sum(
                unit_attribute_value(self._context, target, name)
                for name in sum_attrs
            )
            actor_sum = sum(
                unit_attribute_value(self._context, actor, name)
                for name in sum_attrs
            )
            return target_sum < actor_sum
        name = _ATTRIBUTE_ALIASES.get(str(attribute).lower(), str(attribute).upper())
        return unit_attribute_value(
            self._context, target, name
        ) < unit_attribute_value(self._context, actor, name)

    def _controlled_enemy_targets(self, actor) -> list:
        """CONTROLLED_ENEMIES：处于有效控制状态的敌军（v4.92 燕人咆哮偶数段）。"""

        from sgs_v2.battle_core.state_classification import is_control_state

        policy = getattr(self._systems, "state_effectiveness_policy", None)
        result = []
        for unit in _side_units(self._context, actor, "ENEMY"):
            instances = self._context.states.find(owner_id=unit.unit_id)
            for item in instances:
                if not is_control_state(item.state_id):
                    continue
                if policy is not None:
                    decision = policy.evaluate_state(self._context, item)
                    if not decision.effective:
                        continue
                result.append(unit)
                break
        return result

    def _execute_recovery(self, spec, actor, source_skill_id, source_skill_slot, forced_targets,
                          trigger_target=None, action_index: int = 0):
        # target_count 透传给 CHOOSE_N_* 目标模式（否则只取 1 人再截断）；
        # v4.97：写 [min, max] 区间时每次执行均匀随机取 N（与 damage 动作同口径）。
        count = spec.target_count or 1
        count_max = spec.target_count_max or count
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
            count_min=count, count_max=count_max,
        )
        if not targets:
            return
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        # v5.41：split_among_targets——治疗量基值按本次实际目标数 N 平分
        # （N = 候选不足回落之后的实际人数，≥ 1）：heal_coefficient / amount
        # 先除以 N 再走既有治疗流程（治疗公式、进阶系数、受疗修正、伤兵池、
        # 事件派发不变；coefficient_bonus 的加成项不平分）。不写该键时
        # share_count 恒为 1，与旧版逐字节一致。
        share_count = len(targets) if spec.split_among_targets else 1
        for target in targets:
            rate = spec.heal_coefficient
            if rate is not None and share_count > 1:
                rate = rate / share_count
            bonus_spec = spec.coefficient_bonus
            bonus_ledger_key = None
            bonus_reading = 0.0
            if rate is not None and bonus_spec is not None:
                # coefficient_bonus（v4.70）：治疗率按「累计量 × 进度」加成，写法
                # 同伤害动作。scope TARGET 读被治疗者（逐目标各算各的，如
                # “治疗率受已损失兵力影响”），UNIT / TEAM 读施法者。
                reading_unit = target if bonus_spec.scope == "TARGET" else actor
                bonus_ledger_key, bonus_reading = self._bonus_reading(
                    bonus_spec, reading_unit, source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot, action_index=action_index,
                )
                progress = meters.bonus_progress(
                    self._context, bonus_spec.meter, bonus_ledger_key, bonus_reading
                )
                bonus = bonus_spec.per_unit * progress
                if bonus_spec.cap is not None:
                    bonus = min(bonus, float(bonus_spec.cap))
                rate = rate + bonus
            if spec.heal_coefficient is not None:
                troops_unit = actor if spec.source_troops == "CASTER" else target
                # v5.35（契约 C8）：attribute 可省略——省略 / null / "NONE"
                # 都表示不取属性（影响属性值 = 0），不再兜底 INTELLIGENCE。
                attribute_name = spec.attribute
                # v5.38：回复率公式带进阶乘区（有效进阶数读施法者 actor——
                # 发动该回复的武将；source_troops 读谁的口径不变）。
                amount = self._systems.treatment_formula_system.calculate(
                    rate=rate,
                    source_troops=troops_unit.troops,
                    source_attribute=(
                        unit_attribute_value(self._context, actor, attribute_name)
                        if attribute_name is not None
                        else 0
                    ),
                    modifiers=TreatmentModifierSnapshot(
                        red_pool_multiplier=ExactRatio(
                            100 + 2 * effective_advancement_stars(actor), 100
                        )
                    ),
                ).nominal_recovery
            else:
                amount = spec.amount
                if share_count > 1:
                    amount = amount / share_count
            if amount > 0:
                self._systems.effect_executor.execute(
                    self._context,
                    RecoverEffect(
                        source_id=actor.unit_id,
                        target_id=target.unit_id,
                        amount=int(amount),
                        source_skill_id=source_skill_id,
                        modifier_policy=RecoveryModifierPolicy.APPLY,
                    ),
                )
            # consume：本次治疗提交后把账本推进到触发前读数（即时量已在
            # 解析期禁止 consume）。
            if bonus_ledger_key is not None and bonus_spec.consume:
                meters.consume(self._context, bonus_ledger_key, bonus_reading)

    def _record_last_action_damage(self, actor, target, damage_result) -> None:
        """记录最近一次 ``damage`` 动作的实际伤害（heal_by_damage 来源量）。

        实际伤害取结算结果的 ``troop_change.actual_change``（防止/被完全
        抵抗时记 0）；多目标时依次覆盖（保留最后一击）。
        """

        actual = 0
        resolution = getattr(damage_result, "resolution", None)
        damage = getattr(resolution, "damage", None)
        troop_change = getattr(resolution, "troop_change", None)
        if troop_change is not None:
            actual = int(getattr(troop_change, "actual_change", 0) or 0)
        self._context.metadata["arena_last_action_damage"] = {
            "source_id": actor.unit_id,
            # v5.14：目标跟随实际伤害目标（护卫转移后为护卫者）。
            "target_id": getattr(damage, "target_id", None) or target.unit_id,
            "damage": max(0, actual),
        }

    def _execute_heal_by_damage(
        self, spec, actor, source_skill_id, forced_targets, trigger_target=None
    ):
        """按伤害量百分比治疗（非攻制胜/锦帆军口径）。

        伤害来源量：最近一次 ``damage`` 动作的实际伤害；无动作伤害时回退
        触发事件 payload 的 ``damage``（``DAMAGE_DEALT`` 联动）。
        """

        chance = self._action_chance(spec, actor)
        if chance < 1.0 and not self._context.random.chance(chance):
            return
        damage_source = self._context.metadata.get(
            "arena_last_action_damage"
        )
        if damage_source is None:
            payload = (self._context.metadata or {}).get(
                "arena_trigger_payload"
            )
            damage_source = (
                {"damage": payload.get("damage", 0)} if payload else None
            )
        if not damage_source:
            return
        base_damage = int(damage_source.get("damage", 0) or 0)
        if base_damage <= 0:
            return
        ratio = float(spec.ratio)
        if spec.ratio_scaling is not None:
            # v4.72 改走统一入口（取值口径不变：施加者实时属性，无差值特判）。
            ratio *= scaling_group_value(self._context, actor, spec.ratio_scaling)
        amount = int(base_damage * ratio)
        if amount <= 0:
            return
        # v4.97：target_count 支持整数或 [最小, 最大] 区间（随机取数）。
        # 显式写 target_count 时对 FIXED_ALL_* 等忽略 count 的模式也截取。
        count_low = spec.target_count or 1
        count_high = spec.target_count_max or count_low
        drawn = (
            self._context.random.randint(count_low, count_high)
            if count_high > count_low
            else count_low
        )
        targets = _select_action_targets(
            self._context, actor, spec.target_mode or "SELF",
            forced_targets=forced_targets, trigger_target=trigger_target,
            count_min=drawn, count_max=drawn,
        )
        if spec.target_count is not None:
            targets = targets[:drawn]
        if not targets:
            return
        for target in targets:
            self._systems.effect_executor.execute(
                self._context,
                RecoverEffect(
                    source_id=actor.unit_id,
                    target_id=target.unit_id,
                    amount=amount,
                    source_skill_id=source_skill_id,
                    modifier_policy=RecoveryModifierPolicy.APPLY,
                ),
            )

    def _execute_duel(
        self, spec, actor, source_skill_id, source_skill_slot,
        trigger_target=None, forced_targets=None,
    ):
        """决斗（v4.96 天下无双）：与单体目标轮流向对方普通攻击。

        - 目标 = spec.target_mode 解析出的单个敌军（或 forced/trigger 传入）；
        - 发起方先出手；双方各普攻 exchanges 次（交替）；
        - 每次交锋 = 强制互指的单发普攻（绕过震慑/缴械、不编排连击，
          保留规避/抵御/伤害管线/NORMAL_ATTACK 事件 → 群攻与突击照常）；
        - 任一方阵亡立即终止。
        """
        if self._fear_blocks_action(actor, source_skill_id):
            return
        if forced_targets is not None:
            opponents = list(forced_targets)
        else:
            opponents = _select_action_targets(
                self._context, actor, spec.target_mode,
                trigger_target=trigger_target,
                event_actor=getattr(self, "_trigger_event_actor", None),
            )
        if not opponents:
            return
        opponent = opponents[0]
        if not _alive(opponent) or opponent.unit_id == actor.unit_id:
            return
        attack_system = getattr(self._systems, "normal_attack_system", None)
        if attack_system is None:
            return
        for _ in range(spec.exchanges):
            for striker, defender in ((actor, opponent), (opponent, actor)):
                if self._is_finalized():
                    return
                if not striker.is_alive or not defender.is_alive:
                    return
                attack_system.execute_forced_single_attack(
                    self._context, striker, defender.unit_id
                )

    def _execute_normal_attack(
        self, spec, actor, trigger_target=None, forced_targets=None
    ):
        chance = self._action_chance(spec, actor)
        if chance < 1.0 and not self._context.random.chance(chance):
            return

        # 攻击者覆盖（垂心万物）：指定单位尝试普攻；解析失败或处于
        # 缴械/震慑等不能普攻的状态时视为尝试失败，不产生攻击。
        attacker = actor
        if spec.attacker:
            resolved = _select_action_targets(
                self._context, actor, spec.attacker,
                trigger_target=trigger_target,
            )
            if not resolved:
                return
            attacker = resolved[0]
            if not _alive(attacker):
                return
            admission = getattr(
                self._systems, "normal_attack_system", None
            )
            check = getattr(
                admission, "can_normal_attack", None
            ) if admission is not None else None
            if check is not None and not check(self._context, attacker):
                return

        # 无目标模式时保持原行为：交给普通攻击系统自行选目标。
        if forced_targets is not None:
            target_ids = [target.unit_id for target in forced_targets]
        elif spec.target_mode:
            targets = _select_action_targets(
                self._context,
                actor,
                spec.target_mode,
                trigger_target=trigger_target,
            )
            target_ids = [target.unit_id for target in targets]
        else:
            target_ids = [None]
        if not target_ids:
            return

        normal_system = getattr(
            self._systems, "arena_normal_attack_system", None
        ) or getattr(self._systems, "normal_attack_system", None)
        if normal_system is None:
            return
        extra = getattr(normal_system, "execute_extra", None)

        for target_id in target_ids:
            if not attacker.is_alive or self._is_finalized():
                return
            if target_id is not None:
                target = self._context.units.get(target_id)
                if target is None or not _alive(target):
                    continue
            if callable(extra):
                # 多目标模式（如速度低于自身的全体敌军）逐个执行完整额外普攻。
                extra(self._context, attacker, target_id=target_id)
            else:
                normal_system.execute(self._context, attacker)
                return

    def _target_actions_to_battle_end(self, target) -> int:
        """目标从当前时点到战斗结束还会行动的次数（v5.39 P2）。

        引擎不变量（ActionProgressTracker）：每单位每回合恰有一个
        行动开始机会窗，震慑等压制不退还窗口；行动顺序由速度决定，
        但「本回合是否已行动」只读窗口消耗标记，与先后次序无关。
        公式：
            pending = 本回合窗口未消耗 ? 1 : 0（战前 current_round=0
                      没有第 0 回合行动，按第 1 回合起算）
            actions = pending + max(0, max_rounds − max(current_round, 1))
        结算途中阵亡沿用「阵亡即停」：逐目标循环开头的存活 / 终局
        守卫与本公式无关，逐目标结算中不再重算。
        """

        context = self._context
        max_rounds = int(getattr(context, "max_rounds", 8) or 8)
        current = int(context.current_round)
        effective_round = max(current, 1)
        pending = 0
        if effective_round <= max_rounds and not (
            context.action_progress.has_consumed_action_start(
                target.unit_id, effective_round
            )
        ):
            pending = 1
        return pending + max(0, max_rounds - effective_round)

    def _execute_settle_dot(self, spec, actor, source_skill_id, source_skill_slot, forced_targets):
        """立即结算指定持续伤害状态的剩余跳数（v4.53 口径，2026-11-27）。

        对每个持有该状态的目标，把其每个状态实例按「冻结数值 × 剩余跳数」
        结算一笔伤害（v5.40 用户口径）：伤害计算 = 施加时冻结的单跳数值 ×
        剩余跳数（``cap_to_battle_end`` 封顶后的跳数），再对持有者的最终
        减伤**只算一次**（警戒等不反复触发）；不额外判定会心/奇谋（取施加
        时判定结果）、无随机浮动。护卫、规避、虚弱、抵御照常触发，只是
        伤害计算特殊。冻结数值缺失时回退 v5.13 的 fixed_base_damage 路径
        （记录基础值 + 全实时乘区、可会心）。**伤害身份**不变：存活施加者
        且有战法溯源 = 战法伤害（SKILL/ACTIVE_SKILL，施加者被俘虏时被引擎
        执行权拒绝）；阵亡或缺战法溯源 = 持续伤害身份（CONTINUOUS）。
        ``end_state``（缺省 False）：True 时结算提交后该实例按到期结束
        （被规避/抵御/执行权拒绝也照常结束）；False 保留状态、之后照常
        跳伤。战报：伤害行之后紧跟说明行「X 的【战法名】立即结算了
        Y 的<状态>（剩余 N 回合）」；执行权拒绝时伤害与说明行都不发生。
        v5.39（P2）：``cap_to_battle_end``（缺省 False）为 True 时结算
        跳数按「目标到战斗结束还会行动的次数」封顶（战报 N 用封顶后
        数值；封顶到 0 跳时与剩余 0 跳同口径，不出伤害与说明行）。
        """

        from sgs_v2.battle_core.effect_result import DamageDeniedEffectResult
        from sgs_v2.battle_core.effects import EffectSourceRef
        from sgs_v2.battle_core.operation_identity import SourceType

        # v4.97：target_count 支持整数或 [最小, 最大] 区间（随机取数）。
        # 显式写 target_count 时对 FIXED_ALL_ENEMIES 等忽略 count 的模式也截取。
        count_low = spec.target_count or 1
        count_high = spec.target_count_max or count_low
        drawn = (
            self._context.random.randint(count_low, count_high)
            if count_high > count_low
            else count_low
        )
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets,
            count_min=drawn, count_max=drawn,
        )
        if spec.target_count is not None:
            targets = targets[:drawn]
        settle_chance = self._action_chance(spec, actor)
        for target in targets:
            # 多目标循环逐个检查：前一个目标的伤害打死主将锁存胜负后
            # （终结协调器进入排水期），不再提交新的伤害实例（与
            # _execute_damage / 额外普攻的守卫同款，2026-11-26）。
            if not target.is_alive or self._is_finalized():
                break
            if settle_chance < 1.0 and not self._context.random.chance(settle_chance):
                continue
            dot_instances = self._context.states.find(
                owner_id=target.unit_id, state_id=spec.state_id
            )
            for dot in dot_instances:
                basis = getattr(dot.runtime_params, "frozen_damage_basis", None)
                if basis is None:
                    continue
                remaining = dot_remaining_ticks(self._context, dot)
                if remaining <= 0:
                    continue
                if getattr(spec, "cap_to_battle_end", False):
                    # v5.39（P2）：封顶跳数 = min(实例剩余跳数, 目标到
                    # 战斗结束还会行动的次数)；封顶后 0 跳与剩余 0 跳
                    # 同口径——不出伤害、不出说明行。状态保留语义
                    #（end_state）不受封顶影响。
                    remaining = min(
                        remaining,
                        self._target_actions_to_battle_end(target),
                    )
                    if remaining <= 0:
                        continue
                coefficient = float(basis.coefficient) * remaining
                # v5.40（用户口径）：冻结数值 × 剩余跳数（剩余为封顶后的
                # 跳数）；缺失时回退 fixed_base_damage 路径。
                frozen_tick = getattr(basis, "tick_damage_at_application", None)
                if frozen_tick is not None:
                    settle_frozen_tick = float(frozen_tick) * remaining
                    settle_fixed_base = None
                    settle_frozen_pierce = getattr(
                        basis, "pierce_rate_at_application", None
                    )
                    settle_frozen_crit = bool(
                        getattr(basis, "critical_at_application", False)
                    )
                    settle_frozen_crit_state = getattr(
                        basis, "critical_state_id_at_application", None
                    )
                else:
                    settle_frozen_tick = None
                    settle_fixed_base = basis.base_damage_at_application
                    settle_frozen_pierce = None
                    settle_frozen_crit = False
                    settle_frozen_crit_state = None
                source_id = basis.source_unit_id or dot.source_id or actor.unit_id
                source_unit = None
                if source_id in self._context.units:
                    unit = self._context.get_unit(source_id)
                    if unit.troops > 0:
                        source_unit = unit
                skill_id = dot.source_skill_id or source_skill_id
                skill_name = _skill_display_name(self._context, skill_id)
                source_name = str(
                    getattr(
                        source_unit if source_unit is not None
                        else self._context.units.get(source_id),
                        "name", "",
                    )
                    or source_id
                )
                state_name = _state_display_name(self._context, spec.state_id)
                if source_unit is not None:
                    # v5.13（用户裁决）：一次性结算与逐回合 tick 同口径。
                    # v5.40（用户口径）：冻结数值 × 剩余跳数——伤害计算特殊
                    # （最终减伤只算一次、不额外掷会心/奇谋），伤害身份与
                    # 流程照常（v4.53：存活施加者且有战法溯源 = 战法伤害，
                    # 会心/奇谋/倒戈/攻心等结算行为一致；施加者被俘虏时被
                    # 引擎执行权拒绝；缺战法溯源的实例退回持续伤害身份）。
                    if skill_id:
                        stage8_type = DamageSourceType.SKILL
                        stage9_type = SourceType.ACTIVE_SKILL
                    else:
                        stage8_type = DamageSourceType.CONTINUOUS
                        stage9_type = SourceType.PERIODIC_DAMAGE
                    effect = DamageEffect(
                        source_id=source_id,
                        target_id=target.unit_id,
                        damage_type=basis.damage_type,
                        source_type=stage8_type,
                        coefficient=coefficient,
                        source_skill_id=skill_id,
                        source_state_id=spec.state_id,
                        source_state_instance_id=dot.instance_id,
                        source_ref=EffectSourceRef(
                            stage9_source_type=stage9_type,
                            source_unit_id=source_id,
                            source_skill_id=skill_id,
                            source_skill_slot=dot.source_skill_slot,
                        ),
                        calculation_basis=DamageCalculationBasis.LIVE_RUNTIME,
                        fixed_base_damage=settle_fixed_base,
                        frozen_tick_damage=settle_frozen_tick,
                        frozen_pierce_rate=settle_frozen_pierce,
                        frozen_critical_triggered=settle_frozen_crit,
                        frozen_critical_state_id=settle_frozen_crit_state,
                    )
                else:
                    # v5.13：施加者已阵亡——与存活同口径（v5.40：冻结数值
                    # 通道同样跳过攻方存活校验，阵亡者照常结算，会心结果随
                    # 冻结数值走）。
                    effect = DamageEffect(
                        source_id=source_id,
                        target_id=target.unit_id,
                        damage_type=basis.damage_type,
                        source_type=DamageSourceType.CONTINUOUS,
                        coefficient=coefficient,
                        source_skill_id=skill_id,
                        source_state_id=spec.state_id,
                        source_state_instance_id=dot.instance_id,
                        source_ref=EffectSourceRef(
                            stage9_source_type=SourceType.PERIODIC_DAMAGE,
                            source_unit_id=source_id,
                            source_skill_id=skill_id,
                            source_skill_slot=dot.source_skill_slot,
                        ),
                        calculation_basis=DamageCalculationBasis.LIVE_RUNTIME,
                        fixed_base_damage=settle_fixed_base,
                        frozen_tick_damage=settle_frozen_tick,
                        frozen_pierce_rate=settle_frozen_pierce,
                        frozen_critical_triggered=settle_frozen_crit,
                        frozen_critical_state_id=settle_frozen_crit_state,
                    )
                result = self._systems.effect_executor.execute(self._context, effect)
                # 说明行放在伤害行之后（事件顺序即战报顺序）；执行权拒绝
                # （施加者被俘虏）时伤害没发生，说明行与伤害行都不出。
                if not isinstance(result, DamageDeniedEffectResult):
                    self._context.event_bus.publish(
                        event_type=EventType.BATTLE_NOTE,
                        phase=self._context.current_phase,
                        round_no=self._context.current_round,
                        actor_id=source_id,
                        target_id=target.unit_id,
                        payload={
                            "message": (
                                f"{source_name} 的【{skill_name}】立即结算了 "
                                f"{target.name} 的{state_name}（剩余 {remaining} 回合）"
                            )
                        },
                    )
                if spec.end_state:
                    self._systems.state_lifecycle_system.expire_state(
                        self._context,
                        dot.instance_id,
                        reason="DURATION_EXPIRED",
                    )
                if self._is_finalized():
                    break

    def _execute_stack_layer_damage(self, spec, actor, source_skill_id, source_skill_slot, forced_targets):
        """对持有指定状态且层数达标的每个目标结算一次伤害（江天长焰）。"""

        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets,
        )
        chance = self._action_chance(spec, actor)
        damage_type = DamageType[spec.damage_type.upper()]
        for target in targets:
            # v5.38：执行者阵亡即停（与动作循环入口 / damage 动作同口径）——
            # 本动作以执行者名义提交实时伤害，执行者在循环中途阵亡（前一个
            # 目标的结算触发反击等）时，剩余目标不再提交（引擎会抛
            # InvalidDamageParticipantError）。已结算目标保持。
            if not actor.is_alive or self._is_finalized():
                # v4.78：前一个目标的伤害已判负锁存（主将阵亡）时不再接纳
                # 新的伤害实例（与 damage 动作的多目标循环同口径）——此前
                # 江天长焰逐目标结算打死敌方主将后继续打下一个目标，引擎抛
                # "Cannot admit new DamageInstance while termination state is
                # FINALIZED"。
                return
            layers = len(
                self._context.states.find(
                    owner_id=target.unit_id, state_id=spec.state_id
                )
            )
            if layers < spec.layers_min:
                continue
            if chance < 1.0 and not self._context.random.chance(chance):
                continue
            self._systems.effect_executor.execute(
                self._context,
                DamageEffect(
                    source_id=actor.unit_id,
                    target_id=target.unit_id,
                    damage_type=damage_type,
                    source_type=DamageSourceType.SKILL,
                    coefficient=float(spec.coefficient),
                    source_skill_id=source_skill_id,
                    source_ref=self._effect_source(
                        actor, source_skill_id, source_skill_slot
                    ),
                ),
            )

    def _execute_remove_state(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None):
        """移除目标身上指定状态的实例。

        ``count=None`` 移除全部实例；``count=N`` 按施加顺序移除 N 个
        （七进七出“移除 1 层龙胆”）；``stack_group`` 过滤归属组。
        """

        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        lifecycle = self._systems.state_lifecycle_system
        for target in targets:
            instances = [
                item
                for item in self._context.states.find(
                    owner_id=target.unit_id, state_id=spec.state_id
                )
                if spec.stack_group is None
                or getattr(item.runtime_params, "stack_group", None)
                == spec.stack_group
            ]
            if spec.count is None:
                victims = instances
            else:
                victims = instances[: spec.count]
            for instance in victims:
                lifecycle.remove(self._context, instance.instance_id)

    def _execute_distribute_state(self, spec, actor, source_skill_id, source_skill_slot, trigger_target=None):
        """把 total 个状态实例按约束随机分配给目标队伍（傲睨王侯破绽）。

        cap = ⌈total / N⌉ + gap（N = 存活目标数，保证 total 恒放得下）；
        最大配额 M 在 [⌈total / N⌉, cap] 均匀随机并指派给随机一个目标，
        其余目标在可行组合（两两差 ≤ gap、各自 ≤ M）中均匀随机分配。
        实例不带持续时间，由 remove_state 逐层消耗。
        """

        targets = [
            unit for unit in _select_action_targets(
                self._context, actor, spec.target_mode,
                trigger_target=trigger_target,
            )
            if unit.is_alive
        ]
        if not targets:
            return
        total = spec.total
        gap = spec.gap
        count = len(targets)
        average = -(-total // count)
        # cap 钳制到 total：N=1 时 ⌈total/1⌉+gap 会超过总数。
        cap = min(total, average + gap)
        lower = max(average, total - (count - 1) * cap)
        max_count = self._context.random.randint(lower, cap)
        max_holder = targets[self._context.random.randint(0, count - 1)]
        assignments: dict[str, int] = {max_holder.unit_id: max_count}
        others = [unit for unit in targets if unit is not max_holder]
        remaining = total - max_count
        compositions = self._feasible_compositions(
            remaining, len(others), max_count, gap
        )
        if not compositions:
            # 无可行组合（约束过紧的极端配置）时按 base+extra 均摊兜底。
            base, extra = divmod(remaining, max(len(others), 1))
            for index, unit in enumerate(others):
                assignments[unit.unit_id] = base + (1 if index < extra else 0)
        else:
            chosen = self._context.random.choice(compositions)
            for unit, share in zip(others, chosen):
                assignments[unit.unit_id] = share
        special_def = get_special_state_def(spec.state_id)
        params = (
            build_special_state_params(special_def)
            if special_def is not None
            else None
        )
        for unit in targets:
            for _ in range(assignments.get(unit.unit_id, 0)):
                effect = ApplyStateEffect(
                    state_id=spec.state_id,
                    owner_id=unit.unit_id,
                    source_id=actor.unit_id,
                    source_skill_id=source_skill_id,
                    source_ref=self._effect_source(
                        actor, source_skill_id, source_skill_slot
                    ),
                    removable=spec.removable,
                    runtime_params=params,
                )
                self._systems.effect_executor.execute(self._context, effect)

    @staticmethod
    def _feasible_compositions(remaining, parts, upper, gap):
        """枚举把 remaining 分成 parts 份的可行组合（顺序敏感，供均匀抽样）。

        约束：每份 ∈ [0, upper]，任意两份差 ≤ gap；parts > 4 或组合数
        过多时返回空（调用方走均摊兜底）。
        """

        if parts <= 0 or parts > 4:
            return []
        if parts == 1:
            return [(remaining,)] if 0 <= remaining <= upper else []

        results: list[tuple[int, ...]] = []

        def walk(prefix, left):
            if len(results) > 20000:
                return
            slots = parts - len(prefix)
            if slots == 0:
                if left == 0:
                    results.append(tuple(prefix))
                return
            lo = max(0, max(prefix, default=0) - gap)
            hi = min(upper, min(prefix, default=upper) + gap, left)
            for value in range(lo, hi + 1):
                if left - value > slots * upper:
                    continue
                walk([*prefix, value], left - value)

        walk([], remaining, )
        return results

    def _execute_redirect_normal_attack(self, spec, actor, **kwargs):
        """锁定本次普通攻击的目标（仅 NORMAL_ATTACK_START「发动普攻」派发期间
        登记；由 ``apply_normal_attack_target_rules`` 在目标选择时消费）。

        v5.35（槊血纵横）：target_mode 除 ENEMY_COMMANDER 外也接受任意合法
        目标模式（解析期校验），按模式选人后登记首个目标。
        """

        if spec.target_mode != "ENEMY_COMMANDER":
            targets = _select_action_targets(
                self._context, actor, spec.target_mode,
                trigger_target=kwargs.get("trigger_target"),
                event_actor=getattr(self, "_trigger_event_actor", None),
            )
            if targets:
                self._context.metadata["arena_pending_attack_redirect"] = (
                    targets[0].unit_id
                )
            return
        enemies = [
            unit for unit in self._context.units.values()
            if unit.team_id != actor.team_id and unit.is_alive
        ]
        commander = next(
            (unit for unit in enemies
             if unit.lineup_position == LineupPosition.COMMANDER),
            None,
        )
        if commander is not None:
            self._context.metadata["arena_pending_attack_redirect"] = (
                commander.unit_id
            )

    def _execute_redirect_skill_targets(self, spec, actor, **kwargs):
        """锁定本次主动战法的敌方目标（ACTIVE_SKILL_BEFORE 派发期间置位）。

        v5.08 天下无双：施放者写入 ``arena_skill_target_lock``，由 builder
        注册的 SkillTargetPolicy 规则适配器在目标解析时读取——敌单体目标
        改写为敌方主将、敌群体必含主将、友方/自身位点不动。锁由
        ``_resolve_and_execute`` 收尾清除（准备第一段保留到第二段结算）。
        """

        if spec.target_mode != "ENEMY_COMMANDER" or not actor.is_alive:
            return
        lock = self._context.metadata.setdefault("arena_skill_target_lock", [])
        if actor.unit_id not in lock:
            lock.append(actor.unit_id)

    def _execute_dispel(self, spec, actor, forced_targets, trigger_target=None):
        targets = forced_targets
        if targets is None:
            # v4.80：按声明的 target 选人（此前不读 target，一律作用于
            # 执行者自己）；缺省 SELF 行为不变。
            targets = _select_action_targets(
                self._context, actor, spec.target_mode,
                trigger_target=trigger_target,
                event_actor=getattr(self, "_trigger_event_actor", None),
            )
        from .active_skills import apply_dispel_effects

        max_count = spec.max
        if spec.max_max is not None and spec.max_max > (spec.max_min or 1):
            # 区间写法（追亡夺气“移除 2-4 个增益状态”）：随机取数量。
            max_count = self._context.random.randint(
                spec.max_min or 1, spec.max_max
            )
        apply_dispel_effects(
            self._context,
            self._systems,
            [target.unit_id for target in targets],
            dispel=DispelSpec(max=max_count),
            dispeller_skill_type=getattr(self, "_source_skill_type", None),
        )

    def _execute_cleanse(self, spec, actor, forced_targets, trigger_target=None):
        targets = forced_targets
        if targets is None:
            targets = _select_action_targets(
                self._context, actor, spec.target_mode,
                trigger_target=trigger_target,
                event_actor=getattr(self, "_trigger_event_actor", None),
            )
        from .active_skills import apply_cleanse_effects

        # v4.97：max 支持区间 [最小, 最大]（随机取数量），与 dispel 同构。
        max_count = spec.max
        if spec.max_max is not None and spec.max_max > (spec.max_min or 1):
            max_count = self._context.random.randint(
                spec.max_min or 1, spec.max_max
            )
        apply_cleanse_effects(
            self._context,
            self._systems,
            [target.unit_id for target in targets],
            cleanse=CleanseSpec(max=max_count),
            dispeller_skill_type=getattr(self, "_source_skill_type", None),
        )

    def _mark_steal_gain_event(
        self, gainer, stolen_from, attribute, verb, *, since: int,
    ) -> None:
        """偷取获得侧战报（v4.87）：给获得方**刚落地**的属性修饰事件
        （history[since:] 新增段——同种覆盖刷新不发 STATE_APPLIED，自然
        不标记、走常规刷新行）payload 补 "stolen_from" / "steal_verb"，
        report 层渲染专行
        「{获得方} 获得状态【属性修饰】：{属性} +D（来源：{动词} {被偷方}）」。"""

        for event in reversed(self._context.event_bus.history[since:]):
            if (
                getattr(event, "event_type", None) is not None
                and event.event_type.name == "STATE_APPLIED"
                and event.target_id == gainer.unit_id
                and (event.payload or {}).get("state_id")
                == ATTRIBUTE_BONUS_STATE_ID
            ):
                event.payload["stolen_from"] = (
                    stolen_from.unit_id if stolen_from is not None else None
                )
                event.payload["steal_verb"] = verb or "偷取"
                return

    @staticmethod
    def _landed_delta(params) -> float | None:
        """落地实例的变化量：percent = amount × 冻结的施加时刻实时基数；
        flat = amount（v4.87 偷取守恒的获得侧结算依据）。"""

        amount = float(getattr(params, "amount", 0.0) or 0.0)
        mode = getattr(params, "mode", "flat")
        if mode == "percent":
            base = getattr(params, "base_value", None)
            if base is None:
                return amount
            return amount * float(base)
        return amount

    def _apply_attribute_state(
        self, *, target, actor, source_skill_id, source_skill_slot,
        attribute, amount, mode, duration, duration_phase,
        max_stacks, stack_group, source_ref, removable=None,
        declared_stack_group=None,
    ) -> float | None:
        """施加单个属性修饰；返回落地的**变化量**（未落地返回 None）。

        v4.87 偷取守恒（用户口径"a 夺 b 多少 b 就降多少 a 就得多少"）：
        调用方用返回值结算获得侧。percent 的变化量 = amount × 施加时刻
        实时基数；flat = amount。六个属性维度（含政治 / 魅力——v5.35
        返工：一律照常创建状态实例，读取走 panel_attributes 拉取口径）
        生命周期一致。
        """

        from sgs_v2.battle_core.gang_yi_integration import admission_verdict

        attribute_name = attribute.lower()
        # percent 冻结基数（v4.87 用户口径）：施加时刻按目标**当时实时值**
        # （面板 + 已生效修正，明文存储直读）换算固定变化量；落地后数值
        # 不再变。旧口径（2026-11-21）冻结战斗开始快照表——已退役。
        frozen_base = None
        if mode == "percent":
            live = unit_attribute_value(
                self._context, target, attribute_name.upper()
            )
            if live is not None:
                frozen_base = float(live)
        if max_stacks is not None:
            # 有界属性修饰上限（2026-11-26 起按**施加批次**计——一批含多个
            # 属性算 1 层，用户口径）：同来源 + 同 stack_group 的实例里，
            # 不同施加批次的个数达到上限则不再施加。未分组的实例各算一批
            # （与旧的按实例计数等价）。
            group = stack_group or source_skill_id
            current = self._admission_current
            batch = current[1] if current is not None else None
            existing = [
                item
                for item in self._context.states.find(
                    owner_id=target.unit_id, state_id=ATTRIBUTE_BONUS_STATE_ID
                )
                if (item.source_id, item.source_skill_id, item.source_skill_slot)
                == (actor.unit_id, source_skill_id, source_skill_slot)
                and getattr(item.runtime_params, "stack_group", None) == group
            ]
            # 层数口径（用户口径 2026-11-26）：一批含多个属性算 1 层。
            # - 带批次的实例：按施加批次计数（同批次的兄弟属性同属一层）；
            # - 未分组（无批次）的实例：沿用旧口径，按「属性维度」各自计数
            #   （单属性动作各自独立叠层，如手写的 4 个单属性龙胆动作）。
            same_attribute = [
                item for item in existing
                if item.runtime_params.attribute == attribute_name
            ]
            if batch is not None:
                layers = {
                    item.admission_batch
                    if item.admission_batch is not None
                    else ("__solo__", item.instance_id)
                    for item in existing
                }
                if batch in layers:
                    # 同一批次的兄弟属性：与已落地的成员同属一层，不占新层。
                    pass
                elif len(layers) >= int(max_stacks):
                    # 层数已满：未落地（旧布尔语义的 return False 已随
                    # v4.87 签名改为 float | None 统一——False 会被偷取
                    # 循环误当 delta=-0.0 结算出 +0 获得状态）。
                    return None
            elif len(same_attribute) >= int(max_stacks):
                return None
            params = AttributeBonusParams(attribute_name, float(amount), mode=mode)
            params = BoundedAttributeBonusParams(
                attribute_name,
                float(amount),
                self._next_stack_key(),
                group,
                int(max_stacks),
                mode=mode,
                base_value=frozen_base,
            )
        else:
            params = AttributeBonusParams(
                attribute_name, float(amount), mode=mode, base_value=frozen_base
            )
        # 同种覆盖（v4.62，2026-11-29 用户口径）：属性状态"不同来源叠加、
        # 同来源刷新"——同一施加者 + 同一战法对同种属性状态（属性 × 模式 ×
        # 方向）的重复施加覆盖旧实例；声明了 max_stacks（≥2，有界叠层）的
        # 视为"特殊说明可叠加"，沿用叠层。新的先过刚毅/洞察，被挡则旧状态
        # 保留；通过则时长按本次施加从当前回合重新计。
        if max_stacks is None or int(max_stacks) <= 1:
            sign = 1 if float(amount) >= 0 else -1
            # stack_group 参与同种判定：同一战法里显式分成不同组（如傲睨
            # 王侯的破绽四维 ao_ni 与群体 -20% ao_ni_all）视为不同种状态，
            # 互不覆盖；未分组（None）之间同种照常覆盖。
            same_kind = [
                item
                for item in self._context.states.find(
                    owner_id=target.unit_id, state_id=ATTRIBUTE_BONUS_STATE_ID
                )
                if (item.source_id, item.source_skill_id)
                == (actor.unit_id, source_skill_id)
                and getattr(item.runtime_params, "attribute", None)
                == attribute_name
                and getattr(item.runtime_params, "mode", None) == mode
                and (
                    1
                    if float(getattr(item.runtime_params, "amount", 0)) >= 0
                    else -1
                )
                == sign
                # 组身份按"声明组"比较（偷取的 ":target:steal" 合成组
                # 不参与）：无界实例不携带组（None），仅与声明组 None
                # 同种；显式声明组之间按组名区分（傲睨王侯 ao_ni /
                # ao_ni_all 互不覆盖）。
                and getattr(item.runtime_params, "stack_group", None)
                == declared_stack_group
            ]
            if same_kind:
                fields = self._admission_fields()
                policy = getattr(
                    self._systems, "state_effectiveness_policy", None
                )
                blocked, reason = admission_verdict(
                    self._context,
                    policy,
                    owner_id=target.unit_id,
                    state_id=ATTRIBUTE_BONUS_STATE_ID,
                    source_id=actor.unit_id,
                    runtime_params=params,
                    admission_group=fields.get("admission_group"),
                    admission_batch=fields.get("admission_batch"),
                )
                if blocked is not None:
                    self._context.event_bus.publish(
                        event_type=EventType.STATE_APPLICATION_REJECTED,
                        phase=self._context.current_phase,
                        round_no=self._context.current_round,
                        actor_id=actor.unit_id,
                        target_id=target.unit_id,
                        payload={
                            "state_id": ATTRIBUTE_BONUS_STATE_ID,
                            "source_skill_id": source_skill_id,
                            "reason": reason,
                            "admission_group": fields.get("admission_group"),
                            "admission_batch": fields.get("admission_batch"),
                        },
                    )
                    return None
                old = same_kind[-1]
                self._refresh_state(
                    actor,
                    source_skill_id,
                    source_skill_slot,
                    old.instance_id,
                    duration,
                    params,
                    removable=removable,
                )
                return self._landed_delta(params)
        effect = ApplyStateEffect(
            state_id=ATTRIBUTE_BONUS_STATE_ID,
            owner_id=target.unit_id,
            source_id=actor.unit_id,
            source_skill_id=source_skill_id,
            expires_round=(
                self._context.current_round + duration
                if self._context.current_round > 0
                else duration
            ),
            expires_phase=duration_phase or BattlePhase.ROUND_START.value,
            runtime_params=params,
            source_ref=source_ref,
            removable=removable,
            **self._admission_fields(),
        )
        try:
            result = self._systems.effect_executor.execute(self._context, effect)
        except ValueError as exc:
            if "already exists on unit" not in str(exc):
                raise
            existing = self._context.states.find(
                owner_id=target.unit_id, state_id=ATTRIBUTE_BONUS_STATE_ID
            )
            if existing:
                self._systems.state_lifecycle_system.refresh(
                    self._context,
                    instance_id=existing[-1].instance_id,
                    source_id=actor.unit_id,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    duration_rounds=duration,
                    runtime_params=params,
                    removable=removable,
                )
                return self._landed_delta(params)
            return None
        # 被刚毅/洞察/免疫拦截：未落地。
        if getattr(result, "state_instance", None) is None:
            return None
        return self._landed_delta(params)

    def _execute_attribute(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None,
                           continues_run=False):
        if (
            forced_targets is None
            and (spec.target_mode or "").upper() == "CONTROLLED_ENEMIES"
        ):
            # v4.92：处于控制状态的敌军（梦·燕人咆哮偶数段）——类内解析
            # （需状态有效性判定）后以 forced_targets 下传。
            forced_targets = self._controlled_enemy_targets(actor)
        targets = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        if targets and not getattr(self, "_suppress_target_rewrite", False):
            # v5.35（济世）：属性动作同样吃目标改写修饰器（青囊的统率段）。
            # （group 层已改写并抑制内层二次改写——济世返工。）
            targets = self._rewrite_targets_for_modifiers(
                actor, source_skill_id, source_skill_slot, targets,
                state_id=None,
            )
        # 口径与 rate_bonus 一致：bonus 贡献跟随 amount 符号按幅度叠加
        # （减益加深/增益加强），cap 在 bonus 之后统一钳制。
        amount = self._scaled_amount(
            spec.amount,
            spec.scaling,
            actor,
            other=trigger_target,
        )
        bonus_total = _bonus_total(spec.amount_bonus, self._context, actor)
        if amount and bonus_total:
            amount = (1.0 if amount > 0 else -1.0) * (abs(amount) + bonus_total)
        if spec.cap is not None:
            amount = min(float(spec.cap), amount)
        if spec.floor is not None:
            amount = max(float(spec.floor), amount)
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        for target in targets:
            chance = self._action_chance(spec, actor)
            if chance < 1.0 and not self._context.random.chance(chance):
                continue
            duration = spec.duration_rounds
            if (
                spec.duration_min is not None
                and spec.duration_max is not None
                and spec.duration_max > spec.duration_min
            ):
                duration = self._context.random.randint(
                    spec.duration_min, spec.duration_max
                )
            with self._admission_scope(
                spec.admission_group, continues_run=continues_run, target=target,
            ):
                attribute = spec.attribute
                if attribute == HIGHEST_ATTRIBUTE_KEYWORD:
                    # 逐目标解析：取该目标四维当前实时值最高的一项。
                    attribute = _highest_combat_attribute(
                        self._context,
                        target,
                        getattr(self._systems, "attribute_system", None),
                    )
                self._apply_attribute_state(
                    target=target,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    attribute=attribute,
                    amount=amount,
                    mode=spec.mode,
                    duration=duration,
                    duration_phase=spec.duration_phase,
                    max_stacks=spec.max_stacks,
                    stack_group=spec.stack_group,
                    source_ref=source_ref,
                    removable=spec.removable,
                    declared_stack_group=spec.stack_group,
                )

    def _execute_labeled_attribute(self, spec, actor, source_skill_id,
                                   source_skill_slot) -> None:
        """对带指定武将标签的我方单位（含施加者自己）施加属性增减。

        v5.35（道纲）：目标 = 施加者所在队伍中带 ``labels`` 任一标签的
        单位（builder 写入 metadata 的黄巾军 / 仙人集合，经
        ``unit_labels.unit_has_label`` 判定）；数值口径与 attribute 动作
        一致（``amount × scaling``，施加时冻结，缩放读施加者实时属性）。
        """

        from .unit_labels import unit_has_label

        targets = [
            unit
            for unit in _side_units(self._context, actor, "TEAM")
            if any(
                unit_has_label(self._context, unit.unit_id, label)
                for label in spec.labels
            )
        ]
        if not targets:
            return
        amount = self._scaled_amount(spec.amount, spec.scaling, actor)
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        for target in targets:
            self._apply_attribute_state(
                target=target,
                actor=actor,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
                attribute=spec.attribute,
                amount=amount,
                mode=spec.mode,
                duration=spec.duration_rounds,
                duration_phase=None,
                max_stacks=spec.max_stacks,
                stack_group=spec.stack_group,
                source_ref=source_ref,
                removable=spec.removable,
                declared_stack_group=spec.stack_group,
            )

    def _execute_steal(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None,
                       continues_run=False):
        event_actor = getattr(self, "_trigger_event_actor", None)
        if spec.target_entries:
            # 数组目标（v4.84）：条目各自选人后按声明顺序拼接（与 group 同模式）。
            targets = []
            for entry in spec.target_entries:
                targets.extend(
                    self._resolve_target_entry(
                        self._context, actor, entry, trigger_target
                    )
                )
        else:
            targets = _select_action_targets(
                self._context, actor, spec.target_mode,
                forced_targets=forced_targets, trigger_target=trigger_target,
                event_actor=event_actor,
            )
        amount = self._scaled_amount(spec.amount, spec.scaling, actor, spec.cap)
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        recipient = None
        if spec.recipient:
            recipients = _select_action_targets(
                self._context, actor, spec.recipient,
                forced_targets=forced_targets, trigger_target=trigger_target,
                event_actor=event_actor,
            )
            recipient = recipients[0] if recipients else None
            if recipient is None:
                return
        # 指定 recipient 时按“总量单实例”结算：各目标分别失去 amount，
        # 接收者获得所有成功目标的总量；缺省保持逐目标即时加给施法者。
        attributes = spec.attributes
        if spec.apply_type == "random" and targets:
            # 随机抽取：整次动作抽一次，各目标被偷同一种（组）属性。
            count = min(int(spec.apply_amounts), len(attributes))
            attributes = tuple(
                self._context.random.sample(list(attributes), count)
            )
        gains: dict[str, float] = {}
        for target in targets:
            chance = self._action_chance(spec, actor)
            if chance < 1.0 and not self._context.random.chance(chance):
                # v4.83 逐目标失败分支（操权御衡口径）：先掷 fail_chance，
                # 通过后以 trigger_target=该失败目标 执行接续动作
                #（嵌套 group(target_as_actor) 可换执行者打该目标）。
                if spec.on_target_fail_actions:
                    if spec.fail_chance >= 1.0 or self._context.random.chance(
                        spec.fail_chance
                    ):
                        self.execute(
                            spec.on_target_fail_actions,
                            actor=actor,
                            source_skill_id=source_skill_id,
                            source_skill_slot=source_skill_slot,
                            trigger_target=target,
                        )
                continue
            # 偷取守恒（用户口径 2026-11-26）：被偷方的属性降低是一个整体
            # （同一施加组，刚毅/洞察只判定一次）——整组被拦截则偷取方 /
            # 接收者也不获得对应属性，不会出现"属性凭空增加"。
            with self._admission_scope(
                spec.admission_group, continues_run=continues_run, target=target,
            ):
                # v4.87 守恒口径（用户确认方案甲）：被偷方降低量 D 按其
                # 施加时刻实时换算落地；偷取方获得 +D（固定值）——双方
                # 数值恒等（percent 的获得侧不再按偷取方自己的基数）。
                stolen: dict[str, float] = {}
                for attribute in attributes:
                    delta = self._apply_attribute_state(
                        target=target,
                        actor=actor,
                        source_skill_id=source_skill_id,
                        source_skill_slot=source_skill_slot,
                        attribute=attribute,
                        amount=-amount,
                        mode=spec.mode,
                        duration=spec.duration_rounds,
                        duration_phase=spec.duration_phase,
                        max_stacks=spec.max_stacks,
                        stack_group=f"{spec.stack_group or source_skill_id}:{target.unit_id}:steal",
                        source_ref=source_ref,
                        declared_stack_group=spec.stack_group,
                    )
                    if delta is not None:
                        stolen[attribute] = -float(delta)
            # 获得方不加施加上下文：增益不是负面，不参与刚毅判定，且与被偷
            # 方是不同持有者（天然不同批次）。
            for attribute, gained in stolen.items():
                if recipient is not None:
                    gains[attribute] = gains.get(attribute, 0.0) + gained
                    continue
                # 获得侧叠加语义（v4.87 用户口径修正：默认与被偷方侧对
                # 称——同来源覆盖刷新，"后偷覆盖先偷"，夺魂挟魄类语义；
                # 只有动作声明 max_stacks（描述写明"可叠加"，如操权御衡）
                # 时获得侧才逐次独立叠加，同值复用动作声明。两侧叠加模式
                # 一致才守恒：刷新模式每笔以最新量计、叠加模式逐笔累计。
                pre_len = len(self._context.event_bus.history)
                landed_gain = self._apply_attribute_state(
                    target=actor,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    attribute=attribute,
                    amount=gained,
                    mode="flat",
                    duration=spec.duration_rounds,
                    duration_phase=spec.duration_phase,
                    max_stacks=spec.max_stacks,
                    stack_group=f"{spec.stack_group or source_skill_id}:self",
                    source_ref=source_ref,
                    declared_stack_group=spec.stack_group,
                )
                if landed_gain is not None:
                    self._mark_steal_gain_event(
                        actor, target, attribute, spec.verb,
                        since=pre_len,
                    )
            # v4.83 逐目标成功分支：该目标偷取落地后执行（trigger_target=
            # 该目标——嵌套 recovery 写 target: TRIGGER_TARGET 即"治疗被偷
            # 的目标"；叠层数的 state 动作写 SELF）。
            if stolen and spec.on_target_success_actions:
                self.execute(
                    spec.on_target_success_actions,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    trigger_target=target,
                )
        if recipient is not None:
            for attribute, total in gains.items():
                pre_len = len(self._context.event_bus.history)
                if self._apply_attribute_state(
                    target=recipient,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    attribute=attribute,
                    amount=total,
                    mode="flat",
                    duration=spec.duration_rounds,
                    duration_phase=spec.duration_phase,
                    max_stacks=None,
                    stack_group=f"{spec.stack_group or source_skill_id}:recipient",
                    source_ref=source_ref,
                    declared_stack_group=spec.stack_group,
                ) is not None:
                    self._mark_steal_gain_event(
                        recipient, None, attribute, spec.verb,
                        since=pre_len,
                    )

    def _execute_transfer(self, spec, actor, source_skill_id, source_skill_slot, forced_targets, trigger_target=None):
        sources = _select_action_targets(
            self._context, actor, spec.source_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        recipients = _select_action_targets(
            self._context, actor, spec.target_mode,
            forced_targets=forced_targets, trigger_target=trigger_target,
        )
        if not sources or not recipients:
            return
        recipient = recipients[0]
        move_request = MutationRequest(
            MutationKind.MOVE,
            requester_unit_id=actor.unit_id,
            requester_skill_id=source_skill_id,
            requester_skill_type=getattr(self, "_source_skill_type", None),
        )
        candidates = []
        for source in sources:
            for instance in sorted(
                self._context.states.find(owner_id=source.unit_id),
                key=lambda item: item.instance_id,
            ):
                if spec.state_ids:
                    if instance.state_id not in spec.state_ids:
                        continue
                else:
                    if state_side(
                        instance.state_id, instance.runtime_params
                    ) != spec.side:
                        continue
                if not permission_granted(self._context, instance, move_request):
                    continue
                candidates.append(instance)
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            candidates = [
                item
                for item in candidates
                if policy.evaluate_state(self._context, item).effective
            ]
        # 优先状态判定链（v4.60，雁行阵伪报优先口径）：steps 顺序判定，
        # 某步判定成功且在 source 范围内找到 state_ids → 优先转移该状态
        # （占 1 种名额）；判定成功但没找到才进入下一步；任一步判定失败
        # → 回落普通抽取。
        priority_states = []
        if spec.priority is not None:
            for step in spec.priority.steps:
                # 步骤概率：chance × Σchance_scaling 倍率 → floor / cap
                # （v4.61 统一写法；缩放读执行者实时属性，支持复合属性）。
                chance = resolve_chance(
                    step.chance,
                    chance_factor_sum(
                        self._context,
                        actor,
                        step.chance_scaling,
                        value_of=lambda unit, attribute: effective_unit_attribute_value(
                            self._context,
                            unit,
                            attribute,
                            getattr(self._systems, "attribute_system", None),
                        ),
                    ),
                    floor=step.chance_floor,
                    cap=step.chance_cap,
                )
                if chance < 1.0 and not self._context.random.chance(chance):
                    break
                holder_ids = []
                if step.source == "TEAM_COMMANDER":
                    commander = next(
                        (u for u in self._context.units.values()
                         if u.team_id == actor.team_id
                         and u.is_alive
                         and getattr(u, "lineup_position", None) is not None
                         and int(u.lineup_position) == 0),
                        None,
                    )
                    if commander is not None:
                        holder_ids = [commander.unit_id]
                else:
                    holder_ids = [
                        u.unit_id
                        for u in _select_action_targets(
                            self._context, actor, step.source,
                            forced_targets=forced_targets,
                            trigger_target=trigger_target,
                        )
                    ]
                found = None
                for holder_id in holder_ids:
                    instances = [
                        item
                        for item in sorted(
                            self._context.states.find(owner_id=holder_id),
                            key=lambda item: item.instance_id,
                        )
                        if item.state_id in spec.priority.state_ids
                        and permission_granted(
                            self._context, item, move_request
                        )
                        and (
                            policy is None
                            or policy.evaluate_state(
                                self._context, item
                            ).effective
                        )
                    ]
                    if instances:
                        found = instances
                        break
                if found:
                    priority_states = found
                    break
        # 施加组（2026-11-26）：同标签 + 同批次的实例是"同一个状态"。
        # "随机 N 种"按「状态 ID × 单元」计种——第 1 回合与第 2 回合的破绽
        # 属性降低是两个状态；命中一种只转走该单元的成员，不会把不同批次
        # 的一起转走。
        # 优先命中的状态占 1 种名额并从抽取池剔除（v4.60）。
        units: dict[tuple, list] = {}
        occupied = 0
        for item in [*priority_states, *candidates]:
            key = (item.state_id, state_unit_key(item))
            if key in units:
                continue
            if any(
                item is priority_item for priority_item in priority_states
            ):
                occupied += 1
            units[key] = [
                other
                for other in candidates
                if (other.state_id, state_unit_key(other)) == key
            ]
        if spec.kinds_max > 0:
            # 优先命中的状态种类从抽取池剔除（v4.68 修复）：此前只扣减名额、
            # 没把它从抽取池拿掉，随机抽取可能再次抽中同一种——同一个实例被
            # 转移两次（第二份施加被“已持有”拦截，战报多出一行“已持有…施加
            # 无效”），并占掉本应转走的另一种减益。
            priority_keys = {
                (item.state_id, state_unit_key(item)) for item in priority_states
            }
            options = sorted(key for key in units if key not in priority_keys)
            if not options and not priority_states:
                return
            count = min(
                self._context.random.randint(spec.kinds_min, spec.kinds_max),
                len(options) + occupied,
            )
            count = max(0, count - occupied)
            chosen = frozenset(
                self._context.random.sample(options, count)
                if count < len(options)
                else options
            )
            # 按 options 的排序顺序展开（v4.61 修复）：此前迭代 set，转移
            # 先后取决于进程级字符串哈希种子，同种子两次运行结果不一致。
            candidates = [
                item for key in options if key in chosen for item in units[key]
            ]
        if not candidates and not priority_states:
            return
        chance = self._action_chance(spec, actor)
        if chance < 1.0 and not self._context.random.chance(chance):
            return
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        duration = spec.duration_rounds
        expires_round = (
            self._context.current_round + duration
            if self._context.current_round > 0
            else duration
        )
        # v4.60 新语义：转移只负责把状态转出——来源一律先失去状态，接收
        # 方能否获得是接收方自己的准入判定（刚毅/洞察拦截时来源也不保留）。
        # 顺序：先移除来源，再尝试施加到接收方。
        transfer_instances = [*priority_states, *candidates]
        for instance in transfer_instances:
            remove_instance(self._context, self._systems, instance, move_request)
            effect = ApplyStateEffect(
                state_id=instance.state_id,
                owner_id=recipient.unit_id,
                source_id=actor.unit_id,
                source_skill_id=source_skill_id,
                expires_round=expires_round,
                expires_phase=BattlePhase.ROUND_START.value,
                runtime_params=instance.runtime_params,
                source_ref=source_ref,
                removable=getattr(instance, "removable", None),
            )
            try:
                self._systems.effect_executor.execute(self._context, effect)
            except ValueError:
                # 接收方准入失败（免疫/同类并存等）：来源已失去、接收方
                # 不获得（v4.60 转移只负责转出）。
                continue

    def _resolve_target_entry(self, context, actor, entry, trigger_target=None):
        """解析数组目标条目：优先武将（同队存活）存在则必选，否则按模式随机。"""

        mode = entry.target_mode
        if entry.priority_names:
            if "ENEMY" in mode or "ENEMIES" in mode:
                side = "ENEMY"
            elif "ALLY" in mode or "ALLIES" in mode:
                side = "ALLY"
            else:
                side = "TEAM"
            for name in entry.priority_names:
                for unit in _side_units(context, actor, side):
                    if getattr(unit, "name", None) == name:
                        return [unit]
        return _select_action_targets(
            self._context,
            actor,
            mode,
            count_min=entry.count,
            count_max=entry.count,
            trigger_target=trigger_target,
        )

    def _execute_group(self, spec, actor, source_skill_id, source_skill_slot,
                       trigger_state, trigger_source_owner, trigger_source_slot,
                       trigger_target=None, forced_targets=None):
        # 整组判定：chance_all × Σchance_scaling → floor / cap（v4.61）。
        if (
            spec.chance_all < 1.0
            or spec.chance_scaling is not None
            or spec.chance_cap is not None
            or spec.chance_floor is not None
        ):
            chance = self._action_chance(spec, actor, base=spec.chance_all)
            if chance < 1.0 and not self._context.random.chance(chance):
                return
        if spec.inherit_target:
            # 继承外层动作传入的强制目标（嵌套 group 的“同一目标整组判定”）。
            targets = list(forced_targets) if forced_targets else []
        elif spec.target_entries:
            # 数组目标：条目各自选人后拼接（自身+随机友军优先张苞等）。
            targets = []
            for entry in spec.target_entries:
                targets.extend(
                    self._resolve_target_entry(
                        self._context, actor, entry, trigger_target
                    )
                )
        else:
            targets = _select_action_targets(
                self._context,
                actor,
                spec.target_mode,
                count_min=spec.target_count_min,
                count_max=spec.target_count_max,
                trigger_target=trigger_target,
            )
        collect = getattr(self, "_collect_targets", None)
        if collect is not None and targets:
            on_first = getattr(self, "_on_first_targets", None)
            if on_first is not None and not collect:
                on_first()
            collect.extend(unit.unit_id for unit in targets)
        # v5.35（济世返工）：目标改写在 group 展开之前完成——target_all_team
        # 修饰器在 group 层把名单扩成全体后，逐目标派发的内层动作不再二次
        # 改写（否则内层把继承的单目标再次扩成全体，每名我军被施加两次、
        # 出现「被刷新」行）。改写只影响本层；嵌套 group 栈式恢复。
        suppress_previous = None
        if targets and not getattr(self, "_suppress_target_rewrite", False):
            if self._state_modifiers_for(
                actor, kind="target_all_team", state_id=None,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
            ):
                targets = self._rewrite_targets_for_modifiers(
                    actor, source_skill_id, source_skill_slot, targets,
                    state_id=None,
                )
                suppress_previous = getattr(
                    self, "_suppress_target_rewrite", False
                )
                self._suppress_target_rewrite = True
        try:
            for target in targets:
                if getattr(spec, "target_as_actor", False):
                    # 组目标作为执行者（v4.56，桃园结义口径）：组内动作按各自
                    # 写的目标重新选人（不传强制目标），属性取执行者；战报
                    # 显示“执行者 的【战法】对 …”。组目标无目标可选的写法
                    # （如 target: SELF 的自身动作）不受影响。
                    self.execute(
                        spec.actions,
                        actor=target if target is not None and _alive(target) else actor,
                        source_skill_id=source_skill_id,
                        source_skill_slot=source_skill_slot,
                        trigger_state=trigger_state,
                        trigger_source_owner=trigger_source_owner,
                        trigger_source_slot=trigger_source_slot,
                        trigger_target=trigger_target,
                    )
                    continue
                self.execute(
                    spec.actions,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    trigger_state=trigger_state,
                    trigger_source_owner=trigger_source_owner,
                    trigger_source_slot=trigger_source_slot,
                    trigger_target=trigger_target,
                    forced_targets=[target],
                )
        finally:
            if suppress_previous is not None:
                self._suppress_target_rewrite = suppress_previous

    def _execute_repeat(self, spec, actor, source_skill_id, source_skill_slot,
                        trigger_state, trigger_source_owner, trigger_source_slot,
                        trigger_target=None):
        # 整段判定 chance_all 与每轮判定 iteration_chance 都支持
        # scaling / cap / floor（v4.61）；未声明衰减时每轮按实时属性现算。
        chance_all = self._action_chance(spec, actor, base=spec.chance_all)
        if chance_all < 1.0 and not self._context.random.chance(chance_all):
            return
        times = self._context.random.randint(spec.min_times, spec.max_times)
        # 衰减模式（v4.63，穷追猛打口径）：概率只在首次判定前求值一次
        # （含 scaling / cap / floor），每成功一轮后减 iteration_chance_decay，
        # 不再重算属性倍率；未声明衰减保持每轮现算（七进七出口径不变）。
        decaying = (
            spec.iteration_chance is not None
            and spec.iteration_chance_decay is not None
        )
        running = 0.0
        if decaying:
            running = unit_chance(
                self._context,
                actor,
                spec.iteration_chance,
                spec.iteration_chance_scaling,
                floor=spec.iteration_chance_floor,
                cap=spec.iteration_chance_cap,
            )
        # v4.96（疾风骤雨）：伤害率逐击增量（加法）——每轮执行时把直接子
        # DamageSpec 的 coefficient 替换为 声明值 + growth × (轮序-1)；
        # 轮序（1 起）同时供子动作的 iteration_index_min 门槛读取
        # （嵌套 repeat 栈式保存/恢复）。
        growth = getattr(spec, "iteration_rate_growth", None)
        previous_iteration = getattr(self, "_repeat_iteration_index", None)
        for index in range(1, times + 1):
            if not actor.is_alive:
                self._repeat_iteration_index = previous_iteration
                return
            self._repeat_iteration_index = index
            if spec.iteration_chance is not None:
                if decaying:
                    # 每轮独立判定（失败即终止后续重复）。
                    if running <= 0.0:
                        self._repeat_iteration_index = previous_iteration
                        return
                    if not self._context.random.chance(running):
                        self._repeat_iteration_index = previous_iteration
                        return
                elif not self._context.random.chance(
                    unit_chance(
                        self._context,
                        actor,
                        spec.iteration_chance,
                        spec.iteration_chance_scaling,
                        floor=spec.iteration_chance_floor,
                        cap=spec.iteration_chance_cap,
                    )
                ):
                    self._repeat_iteration_index = previous_iteration
                    return
            round_actions = spec.actions
            if growth:
                def _grown(action):
                    if isinstance(action, DamageSpec) and getattr(
                        action, "coefficient", None
                    ) is not None:
                        return replace(
                            action,
                            coefficient=float(action.coefficient)
                            + growth * (index - 1),
                        )
                    if isinstance(action, GroupActionSpec):
                        return replace(
                            action,
                            actions=tuple(_grown(sub) for sub in action.actions),
                        )
                    return action

                round_actions = tuple(_grown(a) for a in spec.actions)
            self.execute(
                round_actions,
                actor=actor,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
            )
            if decaying:
                running = max(
                    0.0, min(1.0, running - float(spec.iteration_chance_decay))
                )
        self._repeat_iteration_index = previous_iteration

    def _execute_repeat_per_dot_type(self, spec, actor, source_skill_id,
                                     source_skill_slot, trigger_state,
                                     trigger_source_owner, trigger_source_slot,
                                     trigger_target=None):
        """按目标方全体存活单位的持续伤害状态类别数重复执行内部动作。

        类别数按 DOT 状态的不同 state_id 去重统计（灼烧/水攻/中毒/溃逃/
        沙暴/叛逃），与引擎持续伤害结算通道的口径一致。
        """

        chance_all = self._action_chance(spec, actor, base=spec.chance_all)
        if chance_all < 1.0 and not self._context.random.chance(chance_all):
            return
        dot_types: set[str] = set()
        for unit in _side_units(self._context, actor, spec.side):
            for instance in self._context.states.find(owner_id=unit.unit_id):
                if instance.state_id in _DOT_TYPE_STATE_IDS:
                    dot_types.add(instance.state_id)
        for _ in range(len(dot_types)):
            if not actor.is_alive or self._is_finalized():
                return
            self.execute(
                spec.actions,
                actor=actor,
                source_skill_id=source_skill_id,
                source_skill_slot=source_skill_slot,
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
            )

    @staticmethod
    def _has_state(context, target, state_id: str) -> bool:
        return bool(context.states.find(owner_id=target.unit_id, state_id=state_id.lower()))

    @staticmethod
    def _actor_position(actor) -> str | None:
        position = getattr(actor, "lineup_position", None)
        return getattr(position, "name", None) if position is not None else None

    def _effective_position(self, context, actor) -> str | None:
        """带潜龙阵判定的位置语义（v4.96）。

        队伍有人携带潜龙阵且全员阵营互异时（即时计算——战前顺序上
        被动先于阵法执行，标记状态来不及落地）：
        - 副将 → 按主将判定（“可触发战法的主将效果”）；
        - 主将 → 若其任意战法拥有主将效果分支，按非主将判定
          （“使其失去该效果”），否则仍按主将。
        """
        name = self._actor_position(actor)
        if name is None or not self._team_has_active_qian_long(context, actor):
            return name
        if name == "COMMANDER":
            if self._owner_has_commander_effect(actor):
                return "DEPUTY_1"
            return "COMMANDER"
        return "COMMANDER"

    def _team_has_active_qian_long(self, context, actor) -> bool:
        """队伍是否有人携带潜龙阵且全员阵营互异（阵营互异是效果的
        前提条件；未标注阵营按各自唯一成分处理）。"""
        for runtime in tuple(context.skill_runtimes.values()):
            if getattr(runtime.definition, "skill_id", None) != (
                "qian_long_zhen"
            ):
                continue
            owner = context.units.get(runtime.owner_id)
            if owner is None or owner.team_id != actor.team_id:
                continue
            factions = [
                str(getattr(unit, "faction", None)
                    or f"unknown:{unit.unit_id}")
                for unit in context.units.values()
                if unit.team_id == actor.team_id
            ]
            return len(factions) == len(set(factions))
        return False

    def _owner_has_commander_effect(self, actor) -> bool:
        """施法者的任意战法声明含主将效果分支（owner_position COMMANDER）。

        触发器动作在 skill_trigger_system 的 bindings 上（引擎
        SkillDefinition 不保留 triggers）；主动战法的 actions 经
        skill_runtimes 的计划对象不可达，主动类主将效果以绑定为准
        （主动战法的主将分支同样注册为触发器内 conditional）。
        """
        trigger_system = getattr(self._systems, "skill_trigger_system", None)
        if trigger_system is not None:
            for binding in tuple(getattr(trigger_system, "_bindings", ())):
                if binding.owner_id != actor.unit_id:
                    continue
                if self._actions_have_commander_branch(
                    getattr(binding.trigger, "actions", ()) or ()
                ):
                    return True
        return False

    def _actions_have_commander_branch(self, actions) -> bool:
        for action in actions:
            branches = getattr(action, "branches", None)
            if branches:
                for branch in branches:
                    if str(
                        getattr(branch, "owner_position", "") or ""
                    ).upper() == "COMMANDER":
                        return True
                    if self._actions_have_commander_branch(
                        getattr(branch, "actions", ()) or ()
                    ) or self._actions_have_commander_branch(
                        getattr(branch, "patched_actions", None) or ()
                    ):
                        return True
            if self._actions_have_commander_branch(
                getattr(action, "actions", ()) or ()
            ):
                return True
        return False

    def _branch_matches(self, branch, context, actor, target,
                        source_skill_id=None) -> bool:
        if branch.all_conditions:
            for item in branch.all_conditions:
                if not self._branch_matches(
                    item, context, actor, target, source_skill_id
                ):
                    return False
        if branch.any_conditions:
            if not any(
                self._branch_matches(
                    item, context, actor, target, source_skill_id
                )
                for item in branch.any_conditions
            ):
                return False
        if branch.has_state is not None and not self._has_state(
            context, target, branch.has_state
        ):
            return False
        if branch.has_stack_state is not None:
            # 目标拥有指定状态的实例数达到下限（七进七出双计数状态判定）。
            instances = [
                item
                for item in context.states.find(
                    owner_id=target.unit_id,
                    state_id=branch.has_stack_state,
                )
                if branch.stack_group is None
                or getattr(item.runtime_params, "stack_group", None)
                == branch.stack_group
            ]
            if len(instances) < (branch.state_layers_min or 1):
                return False
        if branch.not_has_state is not None and self._has_state(
            context, target, branch.not_has_state
        ):
            return False
        if branch.side is not None:
            side = branch.side.upper()
            if side == "ALLY" and target.team_id != actor.team_id:
                return False
            if side == "ENEMY" and target.team_id == actor.team_id:
                return False
            if side == "SELF" and target.unit_id != actor.unit_id:
                return False
        if branch.owner_position is not None:
            position_name = (
                self._effective_position(context, actor) or ""
            ).upper()
            expected = branch.owner_position.upper()
            if expected == "NOT_COMMANDER":
                # 威震华夏类：位置双分支里的“非主将”一侧。
                if position_name == "COMMANDER":
                    return False
            elif position_name != expected:
                return False
        if branch.owner_names:
            # 施法者名字名单（飞熊军董卓统领特判等）。
            if str(getattr(actor, "name", "") or "") not in branch.owner_names:
                return False
        if branch.owner_gender is not None:
            # 施法者性别标签（v4.96 魅惑“自身为女性时”）：FEMALE 按集合
            # 判定；MALE = 不在女性集合（未标注同样算非女性）。
            females = context.metadata.get(FEMALE_GENERALS_KEY) or frozenset()
            is_female = actor.unit_id in females
            if branch.owner_gender == "FEMALE" and not is_female:
                return False
            if branch.owner_gender == "MALE" and is_female:
                return False
        if branch.owner_weapon_kind:
            # 施法者携带武器的种类（v5.39 P1「武器种类」，主体与
            # owner_gender 同为携带者本人）：声明为字符串 / 数组，实际
            # 种类（五类 id 之一或 "none" 未装备）命中任一即匹配。
            actual_kind = unit_weapon_kind(context, actor.unit_id)
            if actual_kind not in branch.owner_weapon_kind:
                return False
        if branch.target_position is not None:
            # 遍历目标的位置（v4.96 肉身铁壁：主将承担 60% / 其他 30%）。
            position_name = (getattr(target, "lineup_position", None))
            position_value = (
                int(position_name) if position_name is not None else None
            )
            expected = branch.target_position.upper()
            if expected == "NOT_COMMANDER":
                if position_value == 0:
                    return False
            elif position_value != 0:
                return False
        if branch.target_troops_ratio_above is not None:
            # 遍历目标当前兵力 / 最大兵力 严格高于阈值
            #（v4.96 肉身铁壁“兵力高于 70%”）。
            max_troops = max(1, int(getattr(target, "max_troops", 1) or 1))
            troops = int(getattr(target, "troops", 0) or 0)
            if troops / max_troops <= branch.target_troops_ratio_above:
                return False
        if branch.team_commander_names:
            # 队伍主将名字名单（v4.96 肉身铁壁“若主将为孙权”）。
            commander = next(
                (
                    unit
                    for unit in context.units.values()
                    if unit.team_id == actor.team_id
                    and getattr(unit, "lineup_position", None) is not None
                    and int(unit.lineup_position) == 0
                ),
                None,
            )
            if str(getattr(commander, "name", "") or "") not in (
                branch.team_commander_names
            ):
                return False
        if branch.enemy_state_holders_min_states:
            # 敌方持有任一列出状态的不同单位数下限（v4.96 围师必阙
            # “敌军群体（2人）处于溃逃或叛逃状态时”）。
            wanted = set(branch.enemy_state_holders_min_states)
            holders = {
                unit.unit_id
                for unit in _side_units(context, actor, "ENEMY")
                for state_id in wanted
                if context.states.find(owner_id=unit.unit_id,
                                        state_id=state_id)
            }
            if len(holders) < branch.enemy_state_holders_min_count:
                return False
        if branch.team_factions_all_distinct:
            # 我军全员阵营互异（v4.96 潜龙阵）。未标注阵营视为互异成分。
            team_units = _side_units(context, actor, "TEAM")
            factions = [
                str(getattr(unit, "faction", None) or f"unknown:{unit.unit_id}")
                for unit in team_units
            ]
            if len(factions) != len(set(factions)):
                return False
        if branch.owner_skills_have_commander_effect:
            # 施法者的任意战法声明含主将效果分支（v4.96 潜龙阵
            # “若我军主将的任意战法拥有主将效果”）。
            if not self._owner_has_commander_effect(actor):
                return False
        if branch.has_debuff:
            # 目标持有任意减益即匹配（十面埋伏“有负面状态的敌军”）。
            from .removability import state_side

            instances = context.states.find(owner_id=target.unit_id)
            if not any(
                state_side(item.state_id, item.runtime_params) == "debuff"
                for item in instances
            ):
                return False
        if branch.target_attribute_below_actor is not None:
            attribute = _ATTRIBUTE_ALIASES.get(
                branch.target_attribute_below_actor.lower(),
                branch.target_attribute_below_actor.upper(),
            )
            target_value = unit_attribute_value(context, target, attribute)
            actor_value = unit_attribute_value(context, actor, attribute)
            if target_value >= actor_value:
                return False
        if branch.target_is_highest_attribute is not None:
            # 遍历目标为（相对施法者的）敌军中该属性最高的存活单位
            # （v5.35 闭月「当目标为敌军武力最高/智力最高」；并列也算，
            # 实时属性口径与 source_is_highest_attribute 一致）。
            if not self._target_is_highest_attribute_enemy(
                context, actor, target, branch.target_is_highest_attribute
            ):
                return False
        if branch.min_round is not None and (
            context.current_round < branch.min_round
        ):
            # 回合范围（v4.84）：与触发器级同口径，min 含下界。
            return False
        if branch.max_round is not None and (
            context.current_round > branch.max_round
        ):
            return False
        if branch.actor_troops_ratio_below is not None:
            max_troops = getattr(actor, "max_troops", 0) or 0
            ratio = (float(actor.troops) / max_troops) if max_troops else 0.0
            if ratio >= float(branch.actor_troops_ratio_below):
                return False
        if branch.subject_troops_ratio_below_actor:
            # 受击者受击前兵力比例严格低于攻击者当前比例（先登死士）。
            # 受击前兵力 = 事件 payload 剩余兵力 + 本次伤害；攻击者取触发
            # 事件对方单位（event_actor）。
            payload = (self._context.metadata or {}).get(
                "arena_trigger_payload"
            )
            counterpart = getattr(self, "_trigger_event_actor", None)
            if payload is None or counterpart is None:
                return False
            try:
                damage = int(payload.get("damage", 0) or 0)
            except (TypeError, ValueError):
                return False
            remaining = payload.get("target_remaining_troops")
            if remaining is None:
                return False
            subject_max = getattr(target, "max_troops", 0) or 0
            counterpart_max = getattr(counterpart, "max_troops", 0) or 0
            if not subject_max or not counterpart_max:
                return False
            subject_pre = float(remaining) + float(damage)
            subject_ratio = subject_pre / subject_max
            counterpart_ratio = float(counterpart.troops) / counterpart_max
            if subject_ratio >= counterpart_ratio:
                return False
        if (
            branch.cast_count_min is not None
            or branch.cast_count_max is not None
        ):
            # 施放次数范围（v4.92）：读 arena_cast_counts 的
            # "{执行者}:{当前战法}"（与触发器级同口径；计数在首个效果组
            # 结算前递增——分支判定时含本次施放）。
            cast_counts = self._context.metadata.get("arena_cast_counts") or {}
            cast_key = f"{actor.unit_id}:{source_skill_id or ''}"
            cast_n = int(cast_counts.get(cast_key, 0))
            if branch.cast_count_min is not None and (
                cast_n < branch.cast_count_min
            ):
                return False
            if branch.cast_count_max is not None and (
                cast_n > branch.cast_count_max
            ):
                return False
        return True

    def _target_is_highest_attribute_enemy(
        self, context, actor, target, attribute: str
    ) -> bool:
        """遍历目标是否（相对施法者的）敌军中该属性最高的存活单位（v5.35 闭月）。

        并列也算最高；实时属性口径（含属性状态）与
        skill_trigger_system._is_highest_attribute_ally 一致。
        """

        name = _ATTRIBUTE_ALIASES.get(
            str(attribute).lower(), str(attribute).upper()
        )
        enemies = [
            unit
            for unit in context.units.values()
            if unit.team_id != actor.team_id and getattr(unit, "is_alive", False)
        ]
        if not enemies:
            return False
        attribute_system = getattr(self._systems, "attribute_system", None)
        values = [
            effective_unit_attribute_value(context, unit, name, attribute_system)
            for unit in enemies
        ]
        target_value = effective_unit_attribute_value(
            context, target, name, attribute_system
        )
        return target in enemies and target_value >= max(values)

    def _execute_conditional(self, spec, actor, source_skill_id, source_skill_slot,
                             trigger_state, trigger_source_owner, trigger_source_slot,
                             trigger_target=None):
        if spec.iterate == "SKILL_TARGETS":
            # v5.41：沿用本次战法（载体）选中的目标组遍历——「战法目标发布」
            # 的载体目标即实际遍历目标，不再二次随机选人（发布目标 = 实际
            # 施加目标）。载体目标组只由调度器在顶层 execute 传入（嵌套
            # execute 沿用外层注册）；触发器等无载体路径遍历空集 = 不执行、
            # 不报错。已阵亡的载体目标跳过。
            targets = [
                unit
                for unit in (getattr(self, "_carrier_targets", None) or ())
                if unit.is_alive
            ]
        else:
            # v5.41：target_count 透传给 CHOOSE_N_* 目标模式（不写时数量恒为
            # 1，与旧版逐字节一致）；区间随机取数与 damage / state 动作同一处
            # 实现（_select_action_targets_base 的 CHOOSE_N_ 分支掷骰）。
            count_min = spec.target_count_min or 1
            count_max = spec.target_count_max or count_min
            targets = _select_action_targets(
                self._context, actor, spec.iterate,
                count_min=count_min, count_max=count_max,
                trigger_target=trigger_target
            )
        if spec.condition_filter is not None and not spec.branches:
            # conditions 简单形式：遍历目标逐个判定，匹配即执行顶层 actions。
            for target in targets:
                if self._is_finalized():
                    return
                if not self._branch_matches(
                    spec.condition_filter, self._context, actor, target,
                    source_skill_id,
                ):
                    continue
                self.execute(
                    spec.template_actions,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    trigger_state=trigger_state,
                    trigger_source_owner=trigger_source_owner,
                    trigger_source_slot=trigger_source_slot,
                    trigger_target=trigger_target,
                    forced_targets=[target],
                )
            return
        for target in targets:
            if self._is_finalized():
                return
            for branch in spec.branches:
                if not self._branch_matches(
                    branch, self._context, actor, target, source_skill_id
                ):
                    continue
                branch_chance = self._action_chance(branch, actor)
                if branch_chance < 1.0 and not self._context.random.chance(branch_chance):
                    # v5.39（追加项）：continue_after_chance_fail = true 时
                    # 条件已匹配但概率未中 → 继续尝试后面的分支（五兵之烈
                    # “弓 60% 升级 + 无条件兜底”写法）；缺省 false 保持旧
                    # 行为：概率失败即终止本目标的分支尝试。
                    if branch.continue_after_chance_fail:
                        continue
                    break
                # retarget: true 时分支动作不受遍历目标限制，各动作自选目标。
                branch_forced = None if branch.retarget else [target]
                # overrides 分支：执行解析期合并模板后的动作；无自带动作
                # 也无覆盖的分支回退执行模板。
                if branch.patched_actions is not None:
                    branch_actions = branch.patched_actions
                elif branch.actions:
                    branch_actions = branch.actions
                else:
                    branch_actions = spec.template_actions
                self.execute(
                    branch_actions,
                    actor=actor,
                    source_skill_id=source_skill_id,
                    source_skill_slot=source_skill_slot,
                    trigger_state=trigger_state,
                    trigger_source_owner=trigger_source_owner,
                    trigger_source_slot=trigger_source_slot,
                    trigger_target=trigger_target,
                    forced_targets=branch_forced,
                )
                break

    def _execute_advantage_state(
        self, spec, actor, source_skill_id, source_skill_slot
    ) -> None:
        """按行动者相对敌军的属性优势层数施加状态。"""

        attribute_system = getattr(self._systems, "attribute_system", None)
        values: dict[str, float] = {}

        def value_of(unit, attribute: str) -> float:
            key = f"{unit.unit_id}:{attribute}"
            if key not in values:
                values[key] = effective_unit_attribute_value(
                    self._context, unit, attribute, attribute_system
                )
            return values[key]

        actor_highest = value_of(actor, "HIGHEST_ATTRIBUTE")
        factor = 1.0
        if spec.rate_scaling is not None:
            # 历史口径保持：advantage_state 忽略 rate_scaling 声明的属性，
            # 恒把行动者的 HIGHEST_ATTRIBUTE 实时值喂给每个 factor（v4.72
            # 改走统一入口后多属性组也沿用这一口径）。
            factor = scaling_group_value(
                self._context, actor, spec.rate_scaling,
                value_of=lambda unit_, attribute_: actor_highest,
            )
        layer_value = float(spec.layer_value) * factor
        if spec.layer_cap is not None:
            layer_value = min(float(spec.layer_cap), layer_value)
        layer_value = max(0.0, min(1.0, layer_value))
        if layer_value <= 0.0:
            return

        enemies = [
            unit
            for unit in self._context.units.values()
            if unit.team_id != actor.team_id
            and getattr(unit, "is_alive", False)
        ]
        selected_non_independent = False
        applied_layers = 0

        for branch in spec.branches:
            if not branch.independent:
                if selected_non_independent:
                    continue
                condition_attribute = branch.condition_attribute
                if condition_attribute is not None:
                    own_value = value_of(actor, branch.compare_attribute)
                    other_value = value_of(actor, condition_attribute)
                    matches = (
                        own_value >= other_value
                        if branch.condition_inclusive
                        else own_value > other_value
                    )
                    if not matches:
                        continue
                selected_non_independent = True

            actor_value = value_of(actor, branch.compare_attribute)
            count = sum(
                1
                for enemy in enemies
                if actor_value > value_of(enemy, branch.compare_attribute)
            )
            if count <= 0:
                continue
            targets = _select_action_targets(
                self._context, actor, branch.target_mode
            )
            if not targets:
                continue
            for _ in range(count):
                if not actor.is_alive:
                    return
                for target in targets:
                    if self._apply_advantage_state_layer(
                        spec,
                        layer_value,
                        target,
                        actor,
                        source_skill_id,
                        source_skill_slot,
                        state_id=branch.state_id,
                    ):
                        applied_layers += 1

        if applied_layers > 0 or spec.fallback_state_id is None:
            return
        targets = _select_action_targets(
            self._context, actor, spec.fallback_target_mode
        )
        for target in targets:
            if not actor.is_alive:
                return
            self._apply_advantage_state_layer(
                spec,
                layer_value,
                target,
                actor,
                source_skill_id,
                source_skill_slot,
                state_id=spec.fallback_state_id,
            )

    def _apply_advantage_state_layer(
        self,
        spec,
        layer_value: float,
        target,
        actor,
        source_skill_id,
        source_skill_slot,
        *,
        state_id: str | None = None,
    ) -> bool:
        """施加一层状态，并返回引擎是否真的创建了新的状态实例。"""

        state_id = state_id or spec.branches[0].state_id
        if state_id is None:
            return False
        if state_id == "evasion":
            state_spec = StateSpec(
                state_id,
                expires_round=spec.duration_rounds,
                effect_chance=layer_value,
                max_stacks=spec.max_stacks,
                stack_mode="instance",
                removable=spec.removable,
            )
        else:
            state_spec = StateSpec(
                state_id,
                expires_round=spec.duration_rounds,
                rate=layer_value,
                max_stacks=spec.max_stacks,
                stack_mode="instance",
                removable=spec.removable,
            )
        before = len(
            self._context.states.find(
                owner_id=target.unit_id, state_id=state_id
            )
        )
        self._execute_state(
            state_spec,
            actor,
            source_skill_id,
            source_skill_slot,
            forced_targets=[target],
        )
        after = len(
            self._context.states.find(
                owner_id=target.unit_id, state_id=state_id
            )
        )
        return after > before

    def _execute_copy_state(self, spec, actor, source_skill_id, source_skill_slot,
                            trigger_state, forced_targets):
        if trigger_state is None:
            return
        targets = _select_action_targets(
            self._context,
            actor,
            spec.target_mode,
            count_min=spec.target_count_min,
            count_max=spec.target_count_max,
            forced_targets=forced_targets,
        )
        duration = spec.duration_rounds or trigger_state.duration_actions
        source_ref = self._effect_source(actor, source_skill_id, source_skill_slot)
        for target in targets:
            chance = self._action_chance(spec, actor)
            if chance < 1.0 and not self._context.random.chance(chance):
                continue
            effect = ApplyStateEffect(
                state_id=trigger_state.state_id,
                owner_id=target.unit_id,
                source_id=actor.unit_id,
                source_skill_id=source_skill_id,
                expires_round=(
                    self._context.current_round + duration
                    if duration is not None and self._context.current_round > 0
                    else duration
                ),
                expires_phase=BattlePhase.ROUND_START.value,
                runtime_params=trigger_state.runtime_params,
                source_ref=source_ref,
                removable=getattr(trigger_state, "removable", None),
            )
            try:
                self._systems.effect_executor.execute(self._context, effect)
            except ValueError as exc:
                if "already exists on unit" not in str(exc):
                    raise


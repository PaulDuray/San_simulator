# -*- coding:utf-8 -*-
"""skill_trigger_system - JSON 触发器运行时。

触发器不依赖 EventBus 作为命令通道；框架在明确时点调用本系统：
- 战斗开始 / 每回合开始 / 每回合结束；
- 准备战法开始准备、主动战法即将发动、主动战法发动；
- 造成伤害 / 受到伤害；
- 普通攻击造成/受到，以及普攻即将命中；
- 友军被施加控制状态；
- 友军/任意单位行动开始、行动结束。

触发动作由 ``ActionExecutor`` 执行，仍走引擎 Effect 管线。
"""

from __future__ import annotations

import math

from dataclasses import dataclass

from .action_specs import (
    TriggerSpec,
    actor_troops_ratio_below,
    sum_bonuses,
)
from .removability import CONTROL_STATE_IDS
from .scaling import unit_attribute_value
from .scaling import effective_unit_attribute_value, scaling_group_value
from .special_states import (
    EFFECT_ACTION_START_DAMAGE_BRANCH,
    EFFECT_TRACK_DAMAGE_TAKEN,
    ACTION_START_PHASE_SPECIAL,
    ACTION_START_PHASE_STATES,
    EFFECT_ACTION_START_DAMAGE,
    EFFECT_DOT_PENALTY,
    EFFECT_STATES_WHILE_STATE,
    SpecialStateDef,
    SpecialStateEffect,
    build_special_state_params,
    get_special_state_def,
    register_special_state_def,
    resolve_action_start_phase,
    special_state_scaling_attributes,
)
from .deferred_damage import (
    flush_capture_notes,
    settle_deferred_damage,
)
from sgs_v2.battle_core.enums import (
    DamageSourceType,
    DamageType,
    LineupPosition,  # noqa: E402
)
from sgs_v2.battle_core.operation_identity import SourceType  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.effects import (
    DamageEffect,
    EffectSourceRef,
    RecoverEffect,
)  # noqa: E402
from sgs_v2.battle_core.recovery_system import RecoveryModifierPolicy  # noqa: E402
from sgs_v2.battle_core.stage9_integerization import ExactRatio  # noqa: E402
from sgs_v2.battle_core.treatment_formula import (  # noqa: E402
    TreatmentModifierSnapshot,
)
from sgs_v2.battle_core.unit import effective_advancement_stars  # noqa: E402
from sgs_v2.battle_core.intimidation_seal_support import (  # noqa: E402
    is_skill_sealed,
    state_source_seals,
)
from sgs_v2.battle_core.skill_runtime import (  # noqa: E402
    SkillSlot,
    is_equipment_slot,
)

    # 与 builder.py 中的 metadata 键保持一致。
SKIN_FLAGS_KEY = "arena_skin_flags"
# 状态施加修饰器表键（与 action_executor.STATE_MODIFIERS_KEY 同值；触发层
# 只读——register_state_modifier 动作写入，_control_trigger_bonus 消费）。
STATE_MODIFIERS_KEY = "arena_state_modifiers"
# 触发事件 payload 暂存键（动作执行期读取，见 _run_actions）。
TRIGGER_PAYLOAD_KEY = "arena_trigger_payload"
# 需要在战报显示“X 发动了【战法】”的时机（战前准备/大回合开始/行动开始）。
ACTIVATION_NOTE_EVENTS = frozenset(
    {
        "BATTLE_START",
        "PRE_BATTLE_SKILL",
        "ROUND_START",
        "ACTION_START_SKILLS",
        "UNIT_ACTION_START",
        "SELF_ACTION_START",
        "ALLY_ACTION_START",
        "ENEMY_COMMANDER_BEFORE_ACTION",
    }
)
ACTIVATION_NOTE_KEYS = "arena_activation_note_keys"
# 战法发动 / 普通攻击事件：事件只表达“动作 × 时机”，主体（施放者 / 攻击者）
# 缺省为触发器拥有者本人；观察他人时用 conditions.subject_side 放宽
# （SELF / ALLY / TEAM / ENEMY / ANY）。
DEFAULT_SELF_EVENTS = frozenset(
    {
        "ACTIVE_SKILL_BEFORE",
        "ACTIVE_SKILL_CAST",
        "ACTIVE_SKILL_AFTER",
        "ASSAULT_SKILL_BEFORE",
        "ASSAULT_SKILL_CAST",
        "ASSAULT_SKILL_AFTER",
        # v5.14：发动普攻（目标选择前）——锁定类效果的作用点，主体 = 攻击者。
        "NORMAL_ATTACK_START",
        "NORMAL_ATTACK_BEFORE",
        "NORMAL_ATTACK_AFTER",
    }
)
# 普通攻击事件：conditions.target_side 过滤被攻击者相对拥有者的阵营。
NORMAL_ATTACK_EVENTS = frozenset({"NORMAL_ATTACK_BEFORE", "NORMAL_ATTACK_AFTER"})

# ---------------------------------------------------------------------------
# v5.35 装备特技（P3 触发器层）专用状态与事件
# ---------------------------------------------------------------------------

# 规避成功事件（玄妙）：引擎 DAMAGE_PREVENTED 带 reason_state_id == "evasion"
# 时派发。subject = 规避者，event_actor / counterpart = 攻击者，
# trigger_target = 规避者。
EVADED_EVENT = "EVADED"

# 千钧 / 天机：自带槽战法触发几率提升状态（effect 原语 rate = 百分点加法）。
INHERENT_TRIGGER_UP_STATE_ID = "arena_inherent_trigger_up"
INHERENT_TRIGGER_CHANCE_UP_KIND = "eq_inherent_trigger_chance_up"

# 号令：SP袁绍装备思召刀时，高橹连营的箭楼发射时机由「自身行动时」改为
# 「回合开始时」。状态为纯标记（无效果原语）；改写目标战法 = SP袁绍自带
# 高橹连营（箭楼），见 _HAO_LING_ROUND_START_SKILL_IDS。
HAO_LING_STATE_ID = "arena_hao_ling"
_HAO_LING_ROUND_START_SKILL_IDS = frozenset({"gao_lu_lian_ying"})

# 龙骧：标记状态（打在首次伤害我军主将的敌军身上；BEFORE_DAMAGE_DEALT 时
# 以 conditions.counterpart_has_state 读取）。
LONG_XIANG_MARK_STATE_ID = "eq_long_xiang_mark"
LONG_XIANG_SKILL_ID = "eq_long_xiang"

# 回元：累计受到「最大可携带兵力 25%」伤害后治疗自身（治疗率 50%，受智力
# 影响）。track_damage_taken 原语复用既有累计账本（state_uses.
# TRACKED_DAMAGE_KEY），阈值治疗由本系统在受击派发处结算。
HUI_YUAN_STATE_ID = "eq_hui_yuan"
HUI_YUAN_HEAL_KIND = "eq_hui_yuan_heal"

# 荆棘：受到普通攻击后按「本次所受伤害 × rate」对攻击者结算一次反弹伤害
# （fixed_base_damage 通道，走完整伤害管线）。
JING_JI_STATE_ID = "arena_jing_ji"
REFLECT_DAMAGE_KIND = "eq_reflect_damage"

# 模块加载时注册（与 special_states._builtin_default_defs 同款机制；数据
# special_states 段可覆盖同名 ID——本组 id 为 v5.35 新增，不会冲突）。
register_special_state_def(
    SpecialStateDef(
        state_id=INHERENT_TRIGGER_UP_STATE_ID,
        name="自带战法触发几率提升",
        effects=(
            SpecialStateEffect(
                kind=INHERENT_TRIGGER_CHANCE_UP_KIND,
                rate=0.05,
            ),
        ),
        side="buff",
    )
)
register_special_state_def(
    SpecialStateDef(
        state_id=HAO_LING_STATE_ID,
        name="号令",
        effects=(),
        side="buff",
    )
)
register_special_state_def(
    SpecialStateDef(
        state_id=LONG_XIANG_MARK_STATE_ID,
        name="龙骧·标记",
        effects=(),
        side="debuff",
    )
)
register_special_state_def(
    SpecialStateDef(
        state_id=HUI_YUAN_STATE_ID,
        name="回元",
        effects=(
            SpecialStateEffect(kind=EFFECT_TRACK_DAMAGE_TAKEN),
            SpecialStateEffect(
                kind=HUI_YUAN_HEAL_KIND,
                rate=0.5,
                threshold_ratio=0.25,
                heal_attribute="INTELLIGENCE",
            ),
        ),
        side="buff",
    )
)
register_special_state_def(
    SpecialStateDef(
        state_id=JING_JI_STATE_ID,
        name="荆棘",
        effects=(
            SpecialStateEffect(
                kind=REFLECT_DAMAGE_KIND,
                rate=0.05,
                # NORMAL_ATTACK 按伤害来源过滤（与特殊状态伤害过滤值同口径，
                # 藏器待时"受到普通攻击伤害降低"先例）。
                damage_type="NORMAL_ATTACK",
            ),
        ),
        side="buff",
    )
)


def _mentions_party(conditions) -> bool:
    """条件树里是否出现过主体 / 对象阵营（subject_side / target_side /
    counterpart_side，含 all / any 条件组内）。"""

    return (
        conditions.subject_side is not None
        or conditions.target_side is not None
        or conditions.counterpart_side is not None
        or any(
            _mentions_party(group)
            for groups in (conditions.all_groups, conditions.any_groups)
            for group in groups
        )
    )


@dataclass(frozen=True, slots=True)
class TriggerBinding:
    owner_id: str
    skill_id: str
    skill_slot: object | None
    trigger: TriggerSpec
    index: int


class SkillTriggerSystem:
    # 防御触发器互相触发造成无限递归。超过该深度的事件直接忽略。
    MAX_TRIGGER_DEPTH = 8

    def __init__(self, context, systems) -> None:
        self._context = context
        self._systems = systems
        self._bindings: list[TriggerBinding] = []
        self._fires: dict[tuple[str, str, int], int] = {}
        # 判定次数（v5.34 max_judgements）：条件满足后、掷概率前计数，
        # 无论成败都占用一次；与 _fires（成功次数）簿记并列。
        self._judgements: dict[tuple[str, str, int], int] = {}
        self._event_counts: dict[tuple[str, str, int], int] = {}
        self._target_fires: dict[tuple[str, str, int, str], int] = {}
        self._once: set[tuple[str, str, int, int]] = set()
        # settle_mode="keep"（v4.79 虎嗔口径）的行动开始伤害已结算实例标记
        # （按 instance_id）：已结算层在持有者后续行动不再造成伤害，实例
        # 保留到自然到期 / 叠满移除。状态参数是冻结对象，标记记在本系统。
        self._settled_action_start_instances: set[str] = set()
        # 每回合成功触发计数：key + 回合号（max_fires_per_round 用）。
        self._round_fires: dict[tuple[str, str, int, int], int] = {}
        self._depth = 0
        self._dispatch_depth = 0
        # 正在执行动作的触发器（重入守卫，键见 _reentry_key：单事件 = 触发器，
        # event 数组 = 触发器 × 时机）。
        self._active_trigger_stack: list[tuple] = []
        # v5.35（玄妙/龙骧）：订阅引擎 DAMAGE_PREVENTED——规避成功
        # （reason_state_id == "evasion"）派发框架 EVADED 事件；被规避的
        # 攻击同时清掉本次施加的龙骧一次性增伤蓄力。builder 只把
        # DAMAGE_DEALT / BEFORE_DAMAGE 接进本系统，该订阅在本系统内自挂。
        if getattr(context, "event_bus", None) is not None:
            context.event_bus.subscribe(
                EventType.DAMAGE_PREVENTED, self.on_damage_prevented
            )

    def register(self, owner_id, skill_id, skill_slot, triggers) -> None:
        for index, trigger in enumerate(triggers or ()):
            self._bindings.append(
                TriggerBinding(owner_id, skill_id, skill_slot, trigger, index)
            )

    def _owner(self, binding: TriggerBinding):
        unit = self._context.units.get(binding.owner_id)
        if unit is None or not unit.is_alive:
            return None
        return unit

    @staticmethod
    def _watches(binding: TriggerBinding, *event_kinds: str) -> bool:
        """触发器是否观察这些时机之一。

        v4.76 起 event 数组可混装任意触发时机，不能再拿 ``trigger.event``
        （数组首项）做相等比较——那会漏掉排在后面的时机。
        """
        names = binding.trigger.event_names
        return any(kind in names for kind in event_kinds)

    @staticmethod
    def _relation_event(
        binding: TriggerBinding, owner, actor, unit_kind: str, self_kind: str,
        ally_kind: str,
    ) -> str | None:
        """行动开始 / 结束类事件：本次派发对应触发器观察的哪个时机。

        口径与拆成多条单事件触发器一致：UNIT 任意单位行动都触发；SELF 仅
        拥有者本人行动；ALLY 同队（含自己）行动。三者都没观察则返回 None。
        """
        names = binding.trigger.event_names
        if unit_kind in names:
            return unit_kind
        if self_kind in names and owner.unit_id == actor.unit_id:
            return self_kind
        if ally_kind in names and owner.team_id == actor.team_id:
            return ally_kind
        return None

    def _chance(self, binding: TriggerBinding, owner, event_actor=None) -> float:
        trigger = binding.trigger
        chance = float(trigger.chance)
        scaling_actor = (
            event_actor
            if trigger.use_source_as_actor and event_actor is not None
            else owner
        )

        def value_of(unit_, attribute_):
            # 多属性缩放的取值口径（v4.72 统一入口，行为与原手写循环一致）：
            # 差值类属性恒取「owner 实时值 − event_actor 实时值」（下限 0，
            # 与 scaling_actor 无关）；其余属性读 scaling_actor 的实时值。
            attribute_upper = str(attribute_).upper()
            if attribute_upper in (
                "SPEED_DIFFERENCE",
                "INTELLIGENCE_DIFFERENCE",
            ):
                attribute = (
                    "speed" if attribute_upper == "SPEED_DIFFERENCE"
                    else "intelligence"
                )
                own_value = effective_unit_attribute_value(
                    self._context, owner, attribute,
                    getattr(self._systems, "attribute_system", None),
                )
                other_value = (
                    effective_unit_attribute_value(
                        self._context, event_actor, attribute,
                        getattr(self._systems, "attribute_system", None),
                    )
                    if event_actor is not None
                    else 0.0
                )
                return max(0.0, own_value - other_value)
            return unit_attribute_value(
                self._context, unit_, attribute_,
            )

        # 多属性缩放（v4.72）：裸数组相加（缺省）；{combine, factors} 可声明
        # 相乘。只合成倍率；加成 / floor / cap 仍在下方按原顺序处理。
        chance *= scaling_group_value(
            self._context, scaling_actor, trigger.chance_scaling,
            value_of=value_of,
        )
        flags = (getattr(self._context, "metadata", None) or {}).get(
            SKIN_FLAGS_KEY
        )
        collection_skin, dynamic_skin = (flags or {}).get(
            getattr(owner, "unit_id", None), (False, False)
        )
        chance += sum_bonuses(
            trigger.trigger_chance_bonus,
            advancement_stars=float(
                getattr(owner, "advancement_stars", 0) or 0
            ),
            collection_skin=collection_skin,
            dynamic_skin=dynamic_skin,
        )
        # v5.35（千钧/天机）：持有者身上的「自带战法触发几率提升」状态——
        # 只作用于自带槽（INHERENT）战法的触发器，百分点加法（scaling 与
        # 来源加成之后、floor/cap 之前累加）。
        if getattr(binding.skill_slot, "name", None) == "INHERENT":
            chance += self._inherent_trigger_bonus(owner)
            # v5.35（乔装返工）：自带槽里「会造成控制类状态、且控制概率由
            # 触发器承载（控制动作满概率，动作层掷点无效果）」的触发器——
            # 触发概率吃登记的 apply_chance_add（百分点加法，floor/cap
            # 之前）；控制动作自带掷点（chance < 1）时由动作层加成，同一
            # 控制效果只加一次。与千钧 / 天机（全部自带触发器）叠加相加。
            chance += self._control_trigger_bonus(binding, owner)
        # 上下限（v4.61 统一写法）：先 floor 再 cap，最后截到 [0, 1]。
        if trigger.chance_floor is not None:
            chance = max(float(trigger.chance_floor), chance)
        if trigger.chance_cap is not None:
            chance = min(float(trigger.chance_cap), chance)
        return max(0.0, min(1.0, chance))

    def _inherent_trigger_bonus(self, owner) -> float:
        """自带槽触发几率提升（v5.35 千钧/天机）：持有者状态 rate 合计。"""

        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            instances = policy.effective_instances(
                self._context, owner.unit_id, INHERENT_TRIGGER_UP_STATE_ID
            )
        else:
            instances = self._context.states.find(
                owner_id=owner.unit_id, state_id=INHERENT_TRIGGER_UP_STATE_ID
            )
        total = 0.0
        for instance in instances:
            for effect in getattr(
                instance.runtime_params, "special_effects", ()
            ) or ():
                if getattr(effect, "kind", None) == INHERENT_TRIGGER_CHANCE_UP_KIND:
                    total += float(getattr(effect, "rate", 0.0) or 0.0)
        return total

    def _registered_modifiers(self, owner) -> list:
        """owner 登记的状态施加修饰器（register_state_modifier 写入）。

        表键与 action_executor.STATE_MODIFIERS_KEY 同值（登记动作写执行者
        名下；此处触发层只读）。
        """

        table = (getattr(self._context, "metadata", None) or {}).get(
            STATE_MODIFIERS_KEY
        ) or {}
        return list(table.get(getattr(owner, "unit_id", None)) or ())

    @staticmethod
    def _trigger_control_states(trigger) -> list:
        """触发器动作树里的控制类状态（(state_id, 动作 chance) 列表）。

        递归 group / repeat / conditional(branches) 容器；施加状态的动作以
        (state_id, chance) 识别（removability.CONTROL_STATE_IDS 判控制）。
        """

        found: list = []

        def walk(actions) -> None:
            for action in actions or ():
                state_id = getattr(action, "state_id", None)
                if (
                    state_id is not None
                    and hasattr(action, "chance")
                    and str(state_id).lower() in CONTROL_STATE_IDS
                ):
                    found.append(
                        (str(state_id), float(getattr(action, "chance", 1.0)))
                    )
                    continue
                nested = getattr(action, "actions", None)
                if nested:
                    walk(nested)
                    continue
                for branch in getattr(action, "branches", None) or ():
                    walk(getattr(branch, "actions", None))

        walk(getattr(trigger, "actions", ()))
        return found

    def _control_trigger_bonus(self, binding, owner) -> float:
        """乔装：自带槽控制触发器的触发概率增量（百分点加法）。

        登记的 ``apply_chance_add`` 修饰器与该触发器施加的控制状态集合
        有交集时生效（state_ids / source_skill_ids / skill_slot 过滤同
        动作层）。不双加：控制概率由「掷点 < 1 的那一层」承载——控制
        动作 chance ≥ 1（缺省满概率，动作层掷点无效果）时由触发器层
        加成；控制动作 chance < 1 时由动作层加成、触发器层跳过。
        ``target_label`` 修饰器需要目标上下文（触发层掷点发生在选目标
        之前），只在动作层消费，触发层跳过。
        """

        control_states = self._trigger_control_states(binding.trigger)
        if not control_states:
            return 0.0
        total = 0.0
        for modifier in self._registered_modifiers(owner):
            if modifier.get("kind") != "apply_chance_add":
                continue
            if modifier.get("target_label") is not None:
                continue
            mod_slot = modifier.get("skill_slot")
            if mod_slot is not None and str(mod_slot) != "INHERENT":
                continue
            skill_ids = modifier.get("source_skill_ids")
            if (
                skill_ids is not None
                and str(binding.skill_id) not in skill_ids
            ):
                continue
            ids = modifier.get("state_ids")
            matched = [
                (state_id, action_chance)
                for state_id, action_chance in control_states
                if ids is None or state_id.lower() in ids
            ]
            if not matched:
                continue
            if any(action_chance < 1.0 for _sid, action_chance in matched):
                continue  # 控制概率由动作层承载（动作层已加成）。
            total += float(modifier.get("apply_chance_add") or 0.0)
        return total

    def _has_effective_state(self, unit_id: str, state_id: str) -> bool:
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            return bool(
                policy.effective_instances(self._context, unit_id, state_id)
            )
        return bool(
            self._context.states.find(owner_id=unit_id, state_id=state_id)
        )

    def _has_any_control_state(self, unit_id: str) -> bool:
        return any(
            self._has_effective_state(unit_id, state_id)
            for state_id in CONTROL_STATE_IDS
        )

    @staticmethod
    def _position_name(unit) -> str | None:
        position = getattr(unit, "lineup_position", None)
        return getattr(position, "name", None) if position is not None else None

    @staticmethod
    def _slot_name(runtime) -> str | None:
        slot = getattr(runtime, "skill_slot", None)
        return getattr(slot, "name", None) if slot is not None else None

    @classmethod
    def _slot_kind(cls, runtime) -> str | None:
        name = cls._slot_name(runtime)
        if name is None:
            return None
        return "INHERENT" if name == "INHERENT" else "CARRIED"

    def _side_matches(self, owner, unit, side: str | None) -> bool:
        if side is None:
            return True
        if unit is None:
            return False
        expected = side.upper()
        expected = {
            "MY_TEAM": "TEAM",
            "OUR_TEAM": "TEAM",
            "FRIENDLY": "ALLY",
        }.get(expected, expected)
        if expected == "ANY":
            return True
        if expected == "SELF":
            return unit.unit_id == owner.unit_id
        if expected == "ALLY":
            return (
                unit.team_id == owner.team_id
                and unit.unit_id != owner.unit_id
            )
        if expected == "TEAM":
            return unit.team_id == owner.team_id
        if expected == "ENEMY":
            return unit.team_id != owner.team_id
        return False

    def _matches_subject(
        self,
        conditions,
        binding: TriggerBinding,
        owner,
        *,
        subject=None,
        counterpart=None,
        event_kind: str | None = None,
        top_level: bool = True,
    ) -> bool:
        subject_side = conditions.subject_side
        if (
            subject_side is None
            and event_kind in DEFAULT_SELF_EVENTS
            and top_level
            and not _mentions_party(conditions)
        ):
            # 战法发动 / 普通攻击事件：条件里完全没提主体 / 对象阵营时，主体
            # 缺省为拥有者本人。条件组内不套用缺省——“我军普攻或我军被普攻”
            # 这类组合由组内条件自行说明主体。
            subject_side = "SELF"
        if subject_side is not None:
            if not self._side_matches(owner, subject, subject_side):
                return False
        if conditions.subject_position is not None:
            if subject is None:
                return False
            expected = conditions.subject_position.upper()
            position = self._position_name(subject)
            if expected == "NOT_COMMANDER":
                if position == "COMMANDER":
                    return False
            elif (position or "").upper() != expected:
                return False
        if conditions.counterpart_side is not None:
            if not self._side_matches(
                owner, counterpart, conditions.counterpart_side
            ):
                return False
        # 事件另一方 = 伤害事件的对方 / 普攻事件的被攻击者：伤害与普攻事件
        # 没有显式 counterpart_side 时，target_side 兼作它的阵营过滤。
        if (
            conditions.target_side is not None
            and event_kind
            in (
                "DAMAGE_DEALT",
                "DAMAGE_RECEIVED",
                "BEFORE_DAMAGE_DEALT",
                "BEFORE_DAMAGE_RECEIVED",
                "NORMAL_ATTACK_BEFORE",
                "NORMAL_ATTACK_AFTER",
            )
            and (
                event_kind in NORMAL_ATTACK_EVENTS
                or conditions.counterpart_side is None
            )
        ):
            if not self._side_matches(owner, counterpart, conditions.target_side):
                return False
        return True

    def _matches_runtime_conditions(self, conditions, binding: TriggerBinding, runtime) -> bool:
        needs_runtime = bool(
            conditions.skill_types
            or conditions.source_slots
            or conditions.source_carried_only
            or conditions.skill_slot
            or conditions.source_skill_self
            or conditions.source_skill_ids
        )
        if not needs_runtime:
            return True
        if runtime is None:
            return False
        if conditions.source_skill_self:
            # 仅当被发动/开始准备的战法就是触发器所属战法本身
            # （水淹七军递进锚定“施放本战法”，发动携带战法不算）。
            if runtime.definition.skill_id != binding.skill_id:
                return False
        if conditions.source_skill_ids and (
            runtime.definition.skill_id not in conditions.source_skill_ids
        ):
            # v5.34（天公/连营）：事件主体本次「发动 / 开始准备」的战法 id
            # 须在列表内（与 source_skill_self 同一批事件、同一取值口径）。
            return False
        skill_type = runtime.definition.skill_type.value.upper()
        if conditions.skill_types and skill_type not in conditions.skill_types:
            return False
        slot_name = self._slot_name(runtime)
        if conditions.source_slots and slot_name not in conditions.source_slots:
            return False
        if conditions.source_carried_only and (
            slot_name is None or slot_name == "INHERENT"
        ):
            return False
        if conditions.skill_slot is not None:
            if self._slot_kind(runtime) != conditions.skill_slot.upper():
                return False
        return True

    def _matches_damage_conditions(self, conditions, payload, subject=None) -> bool:
        has_damage_filters = bool(
            conditions.damage_source_types or conditions.damage_types
        )
        if has_damage_filters and payload is None:
            return False
        if conditions.damage_threshold is not None:
            # 伤害阈值（本地口径）：单次伤害实际值 > 阈值才判定。
            damage = int(payload.get("damage") or 0) if payload else 0
            if damage <= conditions.damage_threshold:
                return False
        if conditions.damage_max_troops_ratio_above is not None:
            # 受击者实际损兵 ≥ max(100, 其最大兵力 × 比例) 才判定
            # （承天靖世威慑口径，阈值公式对齐警戒 690099，含等于）。
            damage = int(payload.get("damage") or 0) if payload else 0
            max_troops = int(getattr(subject, "max_troops", 0) or 0)
            if max_troops <= 0 or damage < max(
                100.0,
                max_troops * conditions.damage_max_troops_ratio_above,
            ):
                return False
        if not conditions.damage_source_types and not conditions.damage_types:
            return True
        if conditions.damage_source_types:
            source_type = str(payload.get("source_type") or "").upper()
            if source_type not in conditions.damage_source_types:
                return False
        if conditions.damage_types:
            damage_type = str(payload.get("damage_type") or "").upper()
            if damage_type not in conditions.damage_types:
                return False
        return True

    def _eligible(
        self,
        binding: TriggerBinding,
        owner,
        event_actor=None,
        *,
        subject=None,
        counterpart=None,
        runtime=None,
        payload=None,
        event_kind: str | None = None,
        trigger_target=None,
    ) -> bool:
        key = (binding.owner_id, binding.skill_id, binding.index)
        trigger = binding.trigger
        if trigger.max_fires is not None and self._fires.get(key, 0) >= trigger.max_fires:
            return False
        if (
            trigger.max_judgements is not None
            and self._judgements.get(key, 0) >= trigger.max_judgements
        ):
            # 判定次数已用满（v5.34 连营口径：首次施放判定一次，中或不中
            # 都不再判）。
            return False
        if (
            trigger.max_fires_per_round is not None
            and self._round_fires.get((*key, self._context.current_round), 0)
            >= trigger.max_fires_per_round
        ):
            return False
        if (
            trigger.cast_count_min is not None
            or trigger.cast_count_max is not None
        ):
            cast_counts = self._context.metadata.get("arena_cast_counts") or {}
            cast_key = f"{binding.owner_id}:{binding.skill_id}"
            cast_n = int(cast_counts.get(cast_key, 0))
            if (
                trigger.cast_count_min is not None
                and cast_n < trigger.cast_count_min
            ):
                return False
            if (
                trigger.cast_count_max is not None
                and cast_n > trigger.cast_count_max
            ):
                return False
        if trigger.once_per_round and (
            binding.owner_id,
            binding.skill_id,
            binding.index,
            self._context.current_round,
        ) in self._once:
            return False
        if trigger.trigger_round is not None and self._context.current_round != trigger.trigger_round:
            return False
        conditions = trigger.conditions
        source = event_actor if event_actor is not None else owner
        if not self._check_conditions(
            conditions,
            binding,
            owner,
            source,
            subject=subject,
            counterpart=counterpart,
            runtime=runtime,
            payload=payload,
            event_kind=event_kind,
            trigger_target=trigger_target,
        ):
            return False
        return True

    def _check_conditions(
        self,
        conditions,
        binding: TriggerBinding,
        owner,
        source,
        *,
        subject=None,
        counterpart=None,
        runtime=None,
        payload=None,
        event_kind: str | None = None,
        trigger_target=None,
        in_group: bool = False,
    ) -> bool:
        """递归求值条件树：扁平字段 AND，``all`` 组内 AND、``any`` 组内 OR。

        扁平 ``stack_state_id`` 已在 ``on_stacks_reached`` 派发时按事件
        快照过滤（掠阵同事件多绑定在动作中途会移除状态，火时复检会误杀）；
        组内 ``stack_state_id`` 按"持有者当前层数 ≥ 阈值"求值——事件只
        携带本次叠满的状态，``all`` 组里另一个状态要看实况。
        """

        if runtime is None and payload is not None and subject is not None:
            # 伤害 / 治疗类事件派发时不带战法运行时；按「事件主体 + payload
            # 来源战法 id」反查（v5.34 奇袭口径：自带战法的伤害事件也能用
            # skill_slot / source_skill_ids 条件——「被自带战法伤害命中」）。
            # 普攻等无来源战法的伤害反查不到，保持 None：需要 runtime 的
            # 条件照常不成立（与改前一致——既有数据没有该组合）。
            source_skill_id = payload.get("source_skill_id")
            if source_skill_id:
                runtime = next(
                    (
                        item
                        for item in self._context.skill_runtimes.values()
                        if item.owner_id == subject.unit_id
                        and item.definition.skill_id == source_skill_id
                    ),
                    None,
                )
        if in_group and conditions.stack_state_id is not None:
            holder = (
                trigger_target
                if conditions.stack_holder == "TRIGGER_TARGET"
                else subject
            )
            if holder is None:
                return False
            instances = self._context.states.find(
                owner_id=holder.unit_id,
                state_id=conditions.stack_state_id,
            )
            if conditions.stack_group is not None:
                # 只统计 runtime_params.stack_group 匹配的实例（文武双全
                # "武力叠满 5 层"口径：runtime_attribute_bonus 全部同 id）。
                instances = tuple(
                    item
                    for item in instances
                    if getattr(item.runtime_params, "stack_group", None)
                    == conditions.stack_group
                )
            if len(instances) < (conditions.stack_threshold or 1):
                return False
        if conditions.min_round is not None and self._context.current_round < conditions.min_round:
            return False
        if conditions.max_round is not None and self._context.current_round > conditions.max_round:
            return False
        if (
            conditions.round_step is not None
            and (self._context.current_round - conditions.min_round) % conditions.round_step != 0
        ):
            # 周期触发（以寡敌众：第 2/4/6 回合 = min_round 2 + round_step 2）。
            # min_round 由解析器强制搭配，此处必非 None。
            return False
        if conditions.source_has_state is not None and not self._has_effective_state(
            source.unit_id, conditions.source_has_state
        ):
            return False
        if conditions.source_not_has_state is not None and self._has_effective_state(
            source.unit_id, conditions.source_not_has_state
        ):
            return False
        if conditions.source_has_control_state and not self._has_any_control_state(
            source.unit_id
        ):
            return False
        if conditions.source_not_has_control_state and self._has_any_control_state(
            source.unit_id
        ):
            return False
        if conditions.actor_troops_ratio_below is not None:
            # v5.34（C3 周旋口径）：事件主体（受击 / 行动单位——subject_side
            # SELF 时即触发器拥有者本人）兵力比例低于阈值才成立；与
            # conditional 分支条件 actor_troops_ratio_below 同一实现（共享
            # 函数，严格小于、最大兵力缺失按 0）。无可判定主体单位的事件
            # → 不成立。
            if subject is None or not actor_troops_ratio_below(
                subject, conditions.actor_troops_ratio_below
            ):
                return False
        if conditions.owner_position is not None:
            position = getattr(owner, "lineup_position", None)
            name = getattr(position, "name", None) if position is not None else None
            expected = conditions.owner_position.upper()
            if expected == "NOT_COMMANDER":
                if name == "COMMANDER":
                    return False
            elif (name or "").upper() != expected:
                return False
        if conditions.actor_side is not None:
            # v4.74：事件"执行者"阵营过滤（event_actor）。治疗类事件
            # （UNIT_HEALED：event_actor=治疗者）用它表达"自身每次造成治疗
            # 时"；其余事件执行者即拥有者，SELF 恒真。
            if not self._side_matches(owner, source, conditions.actor_side):
                return False
        if conditions.counterpart_has_state is not None:
            # v5.35（龙骧）：事件另一方持有指定状态才判定。伤害类事件里
            # counterpart = 本次伤害的对方单位（BEFORE_DAMAGE_DEALT 的受击
            # 者 / DAMAGE_RECEIVED 的攻击者）；无 counterpart 的事件不成立。
            if counterpart is None or not self._has_effective_state(
                counterpart.unit_id, conditions.counterpart_has_state
            ):
                return False
        if conditions.active_casts_this_round_max is not None:
            # v5.35（修身）：事件主体本回合发动主动战法次数 ≤ 上限
            # （ROUND_START / ROUND_END 事件无独立主体 → 读拥有者）。
            ledger = (self._context.metadata or {}).get(
                "arena_round_active_casts"
            ) or {}
            round_counts = ledger.get(self._context.current_round) or {}
            cast_n = int(round_counts.get(source.unit_id, 0))
            if cast_n > int(conditions.active_casts_this_round_max):
                return False
        if conditions.source_is_highest_attribute is not None:
            # 事件主体是己方（含自己）指定属性最高的存活单位（非攻制胜）。
            if not self._is_highest_attribute_ally(
                owner.team_id,
                source,
                conditions.source_is_highest_attribute,
            ):
                return False
        if conditions.commander_aptitude is not None:
            # 我军主将当前兵种适性（虚实奇谋适性分支）。
            commander = next(
                (
                    u
                    for u in self._context.units.values()
                    if u.team_id == owner.team_id
                    and getattr(u, "lineup_position", None) is not None
                    and u.lineup_position.name == "COMMANDER"
                ),
                None,
            )
            aptitude = getattr(commander, "troop_aptitude", None)
            if commander is None or (
                str(aptitude or "").upper()
                != conditions.commander_aptitude.upper()
            ):
                return False
        if not self._matches_subject(
            conditions,
            binding,
            owner,
            subject=subject,
            counterpart=counterpart,
            event_kind=event_kind,
            top_level=not in_group,
        ):
            return False
        if not self._matches_runtime_conditions(conditions, binding, runtime):
            return False
        if not self._matches_damage_conditions(conditions, payload, subject):
            return False
        for group in conditions.all_groups:
            if not self._check_conditions(
                group,
                binding,
                owner,
                source,
                subject=subject,
                counterpart=counterpart,
                runtime=runtime,
                payload=payload,
                event_kind=event_kind,
                trigger_target=trigger_target,
                in_group=True,
            ):
                return False
        if conditions.any_groups and not any(
            self._check_conditions(
                group,
                binding,
                owner,
                source,
                subject=subject,
                counterpart=counterpart,
                runtime=runtime,
                payload=payload,
                event_kind=event_kind,
                trigger_target=trigger_target,
                in_group=True,
            )
            for group in conditions.any_groups
        ):
            return False
        return True

    def _suppressed_by_false_report(self, binding, owner) -> bool:
        """伪报（v4.56）：持有者的指挥/被动战法触发器不发动。

        仅拦截战斗中触发器（本函数只在 ``_fire`` 内调用）；伪报状态本身
        由引擎按来源压制（对指挥/被动来源状态生效，伪报自身豁免）。
        v5.33（装备特技）：装备槽战法的触发器豁免——特技不受伪报影响
        （v5.34 起统一走 is_equipment_slot 判定）。
        """

        if owner is None:
            return False
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is None:
            return False
        runtime = self._binding_runtime(binding)
        if runtime is None:
            return False
        if runtime.definition.skill_type.name not in ("COMMAND", "PASSIVE"):
            return False
        if is_equipment_slot(runtime.skill_slot):
            return False
        return bool(
            policy.effective_instances(
                self._context, owner.unit_id, "false_report"
            )
        )

    def _instance_suppressed_by_false_report(self, context, instance) -> bool:
        """伪报（v4.56）：被伪报的指挥/被动战法所施加的状态实例，其行动
        开始结算暂停（藏器待时转化 / 虎嗔 / dot_penalty / states_while_state /
        锦囊）。按状态来源判定；解除后自动恢复。
        v5.33（装备特技）：来源槽位为装备槽的实例豁免（v5.34 起统一走
        is_equipment_slot 判定）。"""

        if instance.source_skill_type not in ("COMMAND", "PASSIVE"):
            return False
        if is_equipment_slot(getattr(instance, "source_skill_slot", None)):
            return False
        if not instance.source_id:
            return False
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is None:
            return False
        return bool(
            policy.effective_instances(context, instance.source_id, "false_report")
        )

    def _suppressed_by_intimidation(self, binding, owner) -> bool:
        """威慑重写（v4.57）：持有者被威慑绑定的战法，触发器一律不发动。

        含全部战法类型（阵法不在可封池内，天然不受影响）；条件满足、
        概率判定前即拦截。引擎原生施放拒绝与状态暂停由引擎按绑定判定。
        """

        if owner is None:
            return False
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is None:
            return False
        runtime = self._binding_runtime(binding)
        if runtime is None:
            return False
        return is_skill_sealed(
            self._context,
            policy,
            binding.owner_id,
            binding.skill_id,
            binding.skill_slot,
        )

    def _instance_sealed_by_intimidation(self, context, instance) -> bool:
        """威慑重写（v4.57）：状态来源战法被封 → 其行动开始结算暂停
        （藏器待时转化 / 虎嗔 / dot_penalty / states_while_state / 锦囊）。
        解除后自动恢复。"""

        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is None:
            return False
        return bool(state_source_seals(context, policy, instance))

    def _publish_intimidation_note(self, binding, owner, event_kind) -> None:
        """出战报提示（逐字，2026-11-28 用户确认）：同一武将、同一战法、
        同一时机、同一回合只提示一次。"""

        skill_name = None
        runtime = self._binding_runtime(binding)
        if runtime is not None:
            skill_name = runtime.definition.name
        skill_name = skill_name or binding.skill_id
        owner_name = str(getattr(owner, "name", "") or owner.unit_id)
        timing = event_kind or binding.trigger.event
        seen = self._context.metadata.setdefault(
            "arena_intimidation_notes", set()
        )
        dedup_key = (
            binding.owner_id, binding.skill_id, timing,
            self._context.current_round,
        )
        if dedup_key in seen:
            return
        seen.add(dedup_key)
        self._context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=self._context.current_phase,
            round_no=self._context.current_round,
            actor_id=owner.unit_id,
            target_id=owner.unit_id,
            payload={
                "message": (
                    f"因为{owner_name}的威慑效果，{skill_name}无法发动"
                )
            },
        )

    def _suppressed_by_sabotage(self, binding, owner) -> bool:
        """破坏（v5.34）：持有者处于生效中的破坏（equipment_disable）状态
        时，其装备槽战法的触发器不发动（用户裁决：装备的加成不能被驱散，
        只能被破坏禁用）。复用威慑封印查询（``is_skill_sealed`` 对装备槽
        的破坏封印分支）；只对装备槽生效，武将战法不受影响；破坏解除后
        自动恢复。"""

        if owner is None:
            return False
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is None:
            return False
        runtime = self._binding_runtime(binding)
        if runtime is None:
            return False
        if not is_equipment_slot(runtime.skill_slot):
            return False
        return is_skill_sealed(
            self._context,
            policy,
            binding.owner_id,
            binding.skill_id,
            binding.skill_slot,
        )

    def _publish_sabotage_note(self, binding, owner, event_kind) -> None:
        """出战报提示（破坏禁用装备特技，v5.34；文案待用户确认）：同一
        武将、同一战法、同一时机、同一回合只提示一次。独立于威慑的去重
        集合（两套提示互不挤占）。"""

        skill_name = None
        runtime = self._binding_runtime(binding)
        if runtime is not None:
            skill_name = runtime.definition.name
        skill_name = skill_name or binding.skill_id
        owner_name = str(getattr(owner, "name", "") or owner.unit_id)
        timing = event_kind or binding.trigger.event
        seen = self._context.metadata.setdefault(
            "arena_sabotage_notes", set()
        )
        dedup_key = (
            binding.owner_id, binding.skill_id, timing,
            self._context.current_round,
        )
        if dedup_key in seen:
            return
        seen.add(dedup_key)
        self._context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=self._context.current_phase,
            round_no=self._context.current_round,
            actor_id=owner.unit_id,
            target_id=owner.unit_id,
            payload={
                "message": (
                    f"因为{owner_name}处于破坏状态，{skill_name}无法发动"
                )
            },
        )

    def _fear_blocks_trigger(self, owner, binding) -> bool:
        """恐惧（v4.92）：持有者尝试发动声明 chance<1 的触发器时掷生效骰。"""

        from .fear import fear_block_note, fear_blocks

        if owner is None:
            return False
        if not fear_blocks(self._context, self._systems, owner.unit_id):
            return False
        runtime = self._binding_runtime(binding)
        skill_name = (
            runtime.definition.name if runtime is not None else binding.skill_id
        )
        fear_block_note(self._context, owner.unit_id, skill_name)
        return True

    def _publish_false_report_note(self, binding, owner, event_kind) -> None:
        """出战报提示（逐字，2026-11-27 用户确认）：同一武将、同一战法、
        同一时机每回合只提示一次（一段战法的多个触发器合并为一行）。"""

        skill_name = None
        runtime = self._binding_runtime(binding)
        if runtime is not None:
            skill_name = runtime.definition.name
        skill_name = skill_name or binding.skill_id
        owner_name = str(getattr(owner, "name", "") or owner.unit_id)
        timing = event_kind or binding.trigger.event
        seen = self._context.metadata.setdefault(
            "arena_false_report_notes", set()
        )
        dedup_key = (
            binding.owner_id, binding.skill_id, timing,
            self._context.current_round,
        )
        if dedup_key in seen:
            return
        seen.add(dedup_key)
        self._context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=self._context.current_phase,
            round_no=self._context.current_round,
            actor_id=owner.unit_id,
            target_id=owner.unit_id,
            payload={
                "message": (
                    f"因为{owner_name}的伪报效果，{skill_name}无法发动"
                )
            },
        )

    def _run_actions(self, binding, owner, actions, *, trigger_state=None,
                     trigger_source_owner=None, trigger_source_slot=None,
                     trigger_target=None, event_actor=None,
                     payload=None, event_kind=None) -> None:
        if not actions:
            return
        action_executor = getattr(self._systems, "action_executor", None)
        if action_executor is None:
            return
        actor = (
            event_actor
            if binding.trigger.use_source_as_actor and event_actor is not None
            else owner
        )
        self._depth += 1
        self._active_trigger_stack.append(self._reentry_key(binding, event_kind))
        # 触发事件的 payload 暂存（save/restore）：动作执行期可读取事件
        # 原始字段（如 MATCH_INCOMING 反击需要受击伤害类型）。
        previous_payload = self._context.metadata.get(TRIGGER_PAYLOAD_KEY)
        try:
            runtime = None
            if binding.skill_slot is not None:
                runtime = self._context.skill_runtimes.get(
                    binding.owner_id, binding.skill_slot
                )
            if payload is not None:
                self._context.metadata[TRIGGER_PAYLOAD_KEY] = payload
            # 本批次动作的按伤害量治疗（heal_by_damage）只取本批次内
            # damage 动作的实际伤害；批次开始先清掉上一批次的残留。
            self._context.metadata.pop("arena_last_action_damage", None)
            action_executor.execute(
                actions,
                actor=actor,
                source_skill_id=binding.skill_id,
                source_skill_slot=binding.skill_slot,
                source_skill_type=(
                    runtime.definition.skill_type.value
                    if runtime is not None
                    else None
                ),
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
                event_actor=event_actor,
            )
        finally:
            if previous_payload is None:
                self._context.metadata.pop(TRIGGER_PAYLOAD_KEY, None)
            else:
                self._context.metadata[TRIGGER_PAYLOAD_KEY] = (
                    previous_payload
                )
            self._active_trigger_stack.pop()
            self._depth -= 1

    def _publish_skill_note(self, owner_id, skill_id, fallback_name) -> None:
        """按（战法, 回合）去重后打印“X 发动了【战法】”（状态驱动效果用）。

        v5.35（契约 C9）：装备槽来源的战法改出「X 发动特技【Y】」——渲染层
        （report）按该句头把本次发动的全部效果并入同一行。
        """

        if not owner_id:
            return
        skill_name = fallback_name
        skill_slot = None
        for runtime in getattr(self._context.skill_runtimes, "values", lambda: ())():
            if (
                runtime.owner_id == owner_id
                and runtime.definition.skill_id == skill_id
            ):
                skill_name = runtime.definition.name or fallback_name
                skill_slot = runtime.skill_slot
                break
        key = (owner_id, skill_id or fallback_name, self._context.current_round)
        seen = self._context.metadata.setdefault(ACTIVATION_NOTE_KEYS, set())
        if key in seen:
            return
        seen.add(key)
        owner = self._context.units.get(owner_id)
        unit_name = str(getattr(owner, "name", "") or "")
        self._context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=self._context.current_phase,
            round_no=self._context.current_round,
            actor_id=owner_id,
            target_id=owner_id,
            payload=self._activation_note_payload(
                unit_name, skill_name, skill_id, skill_slot
            ),
        )

    @staticmethod
    def _activation_note_payload(unit_name, skill_name, skill_id, skill_slot) -> dict:
        """发动提示的 BATTLE_NOTE payload（v5.35 装备槽改「发动特技」句头）。

        非装备槽维持「X 发动了【Y】」原句（非装备槽战法的战报句式一律
        不变）；装备槽出「X 发动特技【Y】」并附带 skill_id，供渲染层把
        本次发动的效果合并进同一行（契约 C9）。
        """

        if skill_slot is not None and is_equipment_slot(skill_slot):
            return {
                "message": f"{unit_name} 发动特技【{skill_name}】",
                "skill_id": skill_id,
            }
        return {"message": f"{unit_name} 发动了【{skill_name}】"}

    def _publish_activation_note(self, binding: TriggerBinding, owner, event_kind) -> None:
        """战报可读性：战前准备/大回合开始/行动开始时打印“X 发动了【战法】”。

        同一回合内同一战法只打印一次（多个触发器共用同一事件时去重）。
        v5.35（契约 C9）：装备槽战法改出「X 发动特技【Y】」句头，效果并入
        同一行（合并由 report 渲染层完成）。
        """

        if (event_kind or binding.trigger.event) not in ACTIVATION_NOTE_EVENTS:
            return
        runtime = self._binding_runtime(binding)
        skill_name = (
            runtime.definition.name if runtime is not None else None
        ) or binding.skill_id
        skill_slot = (
            runtime.skill_slot
            if runtime is not None
            else getattr(binding, "skill_slot", None)
        )
        key = (binding.owner_id, binding.skill_id, self._context.current_round)
        seen = self._context.metadata.setdefault(ACTIVATION_NOTE_KEYS, set())
        if key in seen:
            return
        seen.add(key)
        unit_name = str(getattr(owner, "name", "") or "")
        self._context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=self._context.current_phase,
            round_no=self._context.current_round,
            actor_id=binding.owner_id,
            target_id=binding.owner_id,
            payload=self._activation_note_payload(
                unit_name, skill_name, binding.skill_id, skill_slot
            ),
        )

    @staticmethod
    def _reentry_key(binding: TriggerBinding, event_kind: str | None):
        """重入守卫的键：单事件触发器 = 触发器本身；event 数组（v4.76）=
        触发器 × 时机。

        同一条触发器在自己的动作执行期间不会被**同一时机**再次触发（防无限
        递归）；数组里的其它时机仍可触发——与拆成多条单事件触发器时一致
        （胜勇逐寇"发动后"的攻击造成伤害 → 再判一次"造成伤害后"，用户
        v4.73 确认保留；若整条拦截，合并后该连锁会悄悄消失）。
        """

        key = (binding.owner_id, binding.skill_id, binding.index)
        if len(binding.trigger.event_names) <= 1:
            return key
        return (*key, event_kind or binding.trigger.event)

    def _fire(self, binding: TriggerBinding, owner, *, trigger_state=None,
              trigger_source_owner=None, trigger_source_slot=None,
              trigger_target=None, event_actor=None, subject=None,
              counterpart=None, runtime=None, payload=None,
              event_kind=None) -> None:
        if self._reentry_key(binding, event_kind) in self._active_trigger_stack:
            return
        key = (binding.owner_id, binding.skill_id, binding.index)
        if not self._eligible(
            binding,
            owner,
            event_actor=event_actor,
            subject=subject,
            counterpart=counterpart,
            runtime=runtime,
            payload=payload,
            event_kind=event_kind,
            trigger_target=trigger_target,
        ):
            return
        if binding.trigger.interval is not None:
            count = self._event_counts.get(key, 0) + 1
            self._event_counts[key] = count
            if count % binding.trigger.interval != 0:
                return
        # 伪报重做（v4.56，2026-11-27 用户口径）：持有者被伪报期间，其
        # 指挥/被动战法的触发器一律不发动（条件满足、概率判定前即拦截），
        # 并出战报提示；伪报到期自动恢复。状态层面的压制由引擎按来源判定。
        suppressed = False
        if self._suppressed_by_false_report(binding, owner):
            self._publish_false_report_note(binding, owner, event_kind)
            suppressed = True
        # 破坏（v5.34，用户裁决：装备的加成不能被驱散，只能被破坏禁用）：
        # 持有者处于生效中的破坏状态时，其装备槽战法的触发器不发动，并出
        # 战报提示；破坏解除后自动恢复。只对装备槽生效（装备槽不在威慑
        # 可封池，故下一条威慑判定用 elif 短路，避免装备槽触发器被误报为
        # 威慑）。
        if self._suppressed_by_sabotage(binding, owner):
            self._publish_sabotage_note(binding, owner, event_kind)
            suppressed = True
        # 威慑重写（v4.57，2026-11-28 用户口径）：被威慑绑定的战法（除阵法）
        # 触发器一律不发动，并出战报提示；到期/净化后自动恢复。
        elif self._suppressed_by_intimidation(binding, owner):
            self._publish_intimidation_note(binding, owner, event_kind)
            suppressed = True
        if suppressed:
            return
        # 恐惧（v4.92）：声明 chance < 1.0 的触发器在恐惧持有者身上掷
        # 生效骰（判初始声明值，chance_scaling 加成不改判定）；阻止 = 该次
        # 触发不发生（once_per_round 不消耗、效果骰不掷）。
        if (
            float(binding.trigger.chance) < 1.0
            and self._fear_blocks_trigger(owner, binding)
        ):
            return
        if binding.trigger.max_judgements is not None:
            # 判定次数（v5.34 连营口径）：条件满足（interval / 伪报 / 威慑 /
            # 恐惧都放行后）掷概率前计数——无论成败都占用一次（once_per_round
            # 同款位置：同样在掷骰前消耗）。
            self._judgements[key] = self._judgements.get(key, 0) + 1
        chance = self._chance(binding, owner, event_actor=event_actor)
        if chance <= 0.0:
            return
        if binding.trigger.once_per_round:
            self._once.add((*key, self._context.current_round))
        if chance < 1.0 and not self._context.random.chance(chance):
            self._run_actions(
                binding,
                owner,
                binding.trigger.failure_actions,
                trigger_state=trigger_state,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                trigger_target=trigger_target,
                event_actor=event_actor,
                payload=payload,
                event_kind=event_kind,
            )
            return
        self._fires[key] = self._fires.get(key, 0) + 1
        round_key = (*key, self._context.current_round)
        self._round_fires[round_key] = self._round_fires.get(round_key, 0) + 1
        self._publish_activation_note(binding, owner, event_kind)
        # 动作施法者覆盖（本地口径）：actor_override=COMMANDER → 主将执行。
        action_actor = owner
        if binding.trigger.actor_override == "COMMANDER":
            commander = next(
                (u for u in self._context.units.values()
                 if u.team_id == owner.team_id
                 and u.lineup_position == LineupPosition.COMMANDER),
                None,
            )
            if commander is not None and commander.is_alive:
                action_actor = commander
        self._run_actions(
            binding,
            action_actor,
            binding.trigger.actions,
            trigger_state=trigger_state,
            trigger_source_owner=trigger_source_owner,
            trigger_source_slot=trigger_source_slot,
            trigger_target=trigger_target,
            event_actor=event_actor,
            payload=payload,
            event_kind=event_kind,
        )
        max_fires = binding.trigger.max_fires
        if (
            max_fires is not None
            and self._fires[key] >= max_fires
            and binding.trigger.on_max_fires_actions
        ):
            self._run_actions(
                binding,
                owner,
                binding.trigger.on_max_fires_actions,
                trigger_source_owner=trigger_source_owner,
                trigger_source_slot=trigger_source_slot,
                event_actor=event_actor,
                payload=payload,
                event_kind=event_kind,
            )
        if (
            trigger_target is not None
            and binding.trigger.per_target_max_fires is not None
            and binding.trigger.per_target_actions
        ):
            target_key = (*key, trigger_target.unit_id)
            target_count = self._target_fires.get(target_key, 0) + 1
            self._target_fires[target_key] = target_count
            if target_count == binding.trigger.per_target_max_fires:
                self._run_actions(
                    binding,
                    owner,
                    binding.trigger.per_target_actions,
                    trigger_source_owner=trigger_source_owner,
                    trigger_source_slot=trigger_source_slot,
                    trigger_target=trigger_target,
                    event_actor=event_actor,
                    payload=payload,
                    event_kind=event_kind,
                )

    def _dispatch_event(
        self,
        event_kind: str,
        *,
        subject,
        event_actor=None,
        counterpart=None,
        trigger_target=None,
        runtime=None,
        payload=None,
        restrict_owner=False,
        inherit_subject_target: bool = True,
    ) -> None:
        if event_kind is None or subject is None or self._context.ended:
            return
        if self._dispatch_depth >= self.MAX_TRIGGER_DEPTH:
            return
        self._dispatch_depth += 1
        try:
            for binding in tuple(self._bindings):
                if event_kind not in binding.trigger.event_names:
                    continue
                owner = self._owner(binding)
                if owner is None:
                    continue
                if restrict_owner:
                    # 自身战法生命周期事件（发动/开始准备等）只对拥有者
                    # 本人成立；否则任何人发动战法都会触发别人的触发器
                    # （水淹七军目标反转事故根因之一）。
                    actor_id = (
                        event_actor.unit_id
                        if event_actor is not None
                        else subject.unit_id
                    )
                    if binding.owner_id != actor_id:
                        continue
                self._fire(
                    binding,
                    owner,
                    event_actor=event_actor,
                    subject=subject,
                    counterpart=counterpart,
                    runtime=runtime,
                    payload=payload,
                    event_kind=event_kind,
                    trigger_source_owner=(
                        event_actor.unit_id
                        if event_actor is not None
                        else subject.unit_id
                    ),
                    trigger_source_slot=(
                        getattr(runtime, "skill_slot", None)
                        if runtime is not None
                        else None
                    ),
                    # 未携带触发目标的事件沿用事件主体；inherit_subject_target=
                    # False 表示“允许没有目标”（如突击目标已阵亡），保持 None。
                    trigger_target=(
                        trigger_target
                        if trigger_target is not None
                        or not inherit_subject_target
                        else subject
                    ),
                )
        finally:
            self._dispatch_depth -= 1

    def on_pre_battle_skill(self, context, runtime) -> None:
        """阵法/兵种在其发动时机（PRE_BATTLE 的 FORMATION / TROOP 阶段）触发。

        只派发该战法自身的 ``PRE_BATTLE_SKILL`` 触发器，保证效果在指挥
        阶段之前落地。
        """

        if self._context.ended:
            return
        for binding in tuple(self._bindings):
            if not self._watches(binding, "PRE_BATTLE_SKILL"):
                continue
            if binding.owner_id != runtime.owner_id:
                continue
            if binding.skill_id != runtime.definition.skill_id:
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            self._fire(
                binding,
                owner,
                event_actor=owner,
                subject=owner,
                event_kind="PRE_BATTLE_SKILL",
                trigger_target=owner,
            )

    def on_battle_start(self) -> None:
        for binding in tuple(self._bindings):
            if not self._watches(binding, "BATTLE_START"):
                continue
            owner = self._owner(binding)
            if owner is not None:
                self._fire(binding, owner, event_kind="BATTLE_START")

    def on_round_start(self, round_no: int) -> None:
        for binding in tuple(self._bindings):
            if not self._watches(binding, "ROUND_START"):
                continue
            owner = self._owner(binding)
            if owner is not None:
                self._fire(binding, owner, event_kind="ROUND_START")
        # v5.35（号令）：触发器事件改写——持有者的指定自带槽战法
        # （高橹连营·箭楼）的 ACTION_START_SKILLS 触发改在回合开始派发；
        # 对应的行动开始派发在 on_action_start_skills 里跳过。
        for binding in tuple(self._bindings):
            if not self._watches(binding, "ACTION_START_SKILLS"):
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            if not self._hao_ling_rewrite_active(owner, binding):
                continue
            self._fire(binding, owner, event_kind="ROUND_START")

    def _hao_ling_rewrite_active(self, owner, binding: TriggerBinding) -> bool:
        """号令改写是否生效（v5.35）：持有号令状态 + 自带槽 + 目标战法。"""

        if not self._has_effective_state(owner.unit_id, HAO_LING_STATE_ID):
            return False
        if getattr(binding.skill_slot, "name", None) != "INHERENT":
            return False
        return binding.skill_id in _HAO_LING_ROUND_START_SKILL_IDS

    def on_round_end(self, round_no: int) -> None:
        if self._context.ended:
            return
        for binding in tuple(self._bindings):
            if not self._watches(binding, "ROUND_END"):
                continue
            owner = self._owner(binding)
            if owner is not None:
                self._fire(binding, owner, event_kind="ROUND_END")

    def _is_fastest_ally(self, team_id: str, actor) -> bool:
        teammates = [
            unit
            for unit in self._context.units.values()
            if unit.team_id == team_id and unit.is_alive
        ]
        if not teammates:
            return False
        # 实时属性口径（2026-11-28）：速度比较用含属性状态的实际值。
        attribute_system = getattr(self._systems, "attribute_system", None)
        actor_speed = effective_unit_attribute_value(
            self._context, actor, "SPEED", attribute_system
        )
        return actor_speed >= max(
            effective_unit_attribute_value(
                self._context, unit, "SPEED", attribute_system
            )
            for unit in teammates
        )

    def _is_highest_attribute_ally(
        self, team_id: str, actor, attribute: str
    ) -> bool:
        """主体是否己方（含自己）指定属性最高的存活单位（并列也算）。"""

        teammates = [
            unit
            for unit in self._context.units.values()
            if unit.team_id == team_id and unit.is_alive
        ]
        if not teammates:
            return False
        # 实时属性口径（2026-11-28）：按含属性状态的实际值比较。
        attribute_system = getattr(self._systems, "attribute_system", None)
        values = [
            effective_unit_attribute_value(
                self._context, unit, attribute, attribute_system
            )
            for unit in teammates
        ]
        actor_value = effective_unit_attribute_value(
            self._context, actor, attribute, attribute_system
        )
        return actor_value >= max(values)

    def on_normal_attack_after(self, context, actor, target_id: str) -> None:
        """“普通攻击命中后”：仅在普攻命中后由调度器调用（被规避 / 免伤不算命中）。

        主体 = 攻击者（缺省只对拥有者本人成立）；被攻击者是事件另一方，
        也是 ``TRIGGER_TARGET``；攻击者即 ``TRIGGER_COUNTERPART``。
        """

        target = context.units.get(target_id)
        if target is None:
            return
        self._dispatch_event(
            "NORMAL_ATTACK_AFTER",
            subject=actor,
            event_actor=actor,
            counterpart=target,
            trigger_target=target,
        )

    def on_normal_attack_start(self, context, actor) -> None:
        """「发动普攻」时机（v5.14）：普攻许可检查通过后、目标选择之前触发。

        主体 = 攻击者（缺省只对拥有者本人成立；观察他人写
        ``conditions.subject_side``）。此时还没有目标，不支持 ``target_side``。
        锁定类效果（``redirect_normal_attack``）只在这里生效：动作把替换目标
        写入 metadata，由 ``apply_normal_attack_target_rules`` 在目标选择时
        消费——普攻目标选择 = 锁定 → 嘲讽覆盖锁定 → 援护。
        """

        if actor is None or self._context.ended:
            return
        self._dispatch_event(
            "NORMAL_ATTACK_START",
            subject=actor,
            event_actor=actor,
            trigger_target=actor,
        )

    def apply_normal_attack_target_rules(self, context, actor, target_resolution):
        """普攻目标选择规则（v5.14 用户口径）：锁定 → 嘲讽覆盖锁定 → 援护。

        引擎解析已按「混乱 > 嘲讽 > 随机敌军」选出意图目标并做了一次援护，
        这里在其后应用锁定：攻击者处于混乱（已敌我不分随机选人）或有
        生效嘲讽（嘲讽覆盖锁定）时不改目标；否则 ``redirect_normal_attack``
        写入的目标生效，并对锁定后的目标重做援护。返回 ``None`` 表示不变。
        援护驱散统一在目标发布（``on_normal_attack_before``）处按最终结果
        判定，这里不掷。
        """

        if actor is None or self._context.ended:
            return None
        target_id = getattr(target_resolution, "post_redirect_actual_target", None)
        if target_id is None:
            return None
        locked_id = self._context.metadata.pop(
            "arena_pending_attack_redirect", None
        )
        if not locked_id or locked_id == target_id:
            return None
        systems = self._systems
        state_runtime = getattr(systems, "stage9_state_runtime", None)
        if state_runtime is not None:
            if state_runtime.get_operational_confusion(context, actor.unit_id) is not None:
                return None
            taunt = state_runtime.get_operational_taunt(context, actor.unit_id)
            if taunt is not None:
                taunt_target_id = state_runtime.get_taunt_target_unit_id(taunt)
                taunt_unit = (
                    context.get_unit(taunt_target_id) if taunt_target_id else None
                )
                if (
                    taunt_unit is not None
                    and taunt_unit.is_alive
                    and taunt_target_id != actor.unit_id
                ):
                    return None
        locked_unit = context.units.get(locked_id)
        if locked_unit is None or not locked_unit.is_alive:
            return None
        final_target = locked_id
        redirect_reason = "LOCK"
        # 意图目标：仅锁定时 = 锁定前的实际目标；锁定目标又被援护时 =
        # 锁定目标（援护驱散按「被援护的原目标」身上的 guard 状态掷骰，
        # 此处即锁定目标——旧实现误取锁定前目标，锁定+援护并存时驱散
        # 永不触发）。
        intended = target_id
        if state_runtime is not None:
            protector = state_runtime.get_guard_protector(
                context, locked_id, attacker_id=actor.unit_id
            )
            if protector and protector != locked_id:
                final_target = protector
                redirect_reason = "GUARD"
                intended = locked_id
        from dataclasses import replace as _dc_replace
        from sgs_v2.battle_core.target_resolution_system import (
            RedirectReason,
        )

        return _dc_replace(
            target_resolution,
            intended_attack_target=intended,
            post_redirect_actual_target=final_target,
            redirect_source=final_target,
            redirect_reason=RedirectReason(redirect_reason),
        )

    def on_normal_attack_before(
        self, context, actor, target_id: str, target_resolution=None
    ):
        """「普攻目标发布」（v5.14）：目标选择完成后（锁定 / 嘲讽 / 援护都已
        结算）派发 ``NORMAL_ATTACK_BEFORE``——此时目标即最终普攻目标，位于
        规避 / 护卫 / 抵御之前。

        主体 = 攻击者（缺省只对拥有者本人成立）；被攻击者是事件另一方，
        也是 ``TRIGGER_TARGET``，其阵营用 ``target_side`` 过滤。只观察、
        不改目标（锁定已前移到 ``NORMAL_ATTACK_START`` + 目标选择）。
        """

        target = context.units.get(target_id)
        if target is None or actor is None or self._context.ended:
            return
        payload = {}
        if target_resolution is not None:
            payload = {
                "normal_attack_id": str(
                    getattr(target_resolution, "normal_attack_id", "")
                ),
                "intended_attack_target": getattr(
                    target_resolution, "intended_attack_target", None
                ),
                "actual_target": getattr(
                    target_resolution, "post_redirect_actual_target", None
                ),
            }
        self._dispatch_event(
            "NORMAL_ATTACK_BEFORE",
            subject=actor,
            event_actor=actor,
            counterpart=target,
            trigger_target=target,
            payload=payload,
        )
        # 援护驱散：按最终目标决议判定（重定向原因为 GUARD 才掷）。
        self._guard_dispel_after_redirect(context, actor, target_id, target_resolution)

    def _settle_action_start_damage_group(self, context, actor, state_id) -> None:
        """通用特殊状态：``action_start_damage`` 效果的行动开始结算（按状态分组）。

        同一状态实例的冻结 coefficient 求和，结算一次伤害。结算模式
        （v4.79 ``SpecialStateParams.settle_mode``）：
        - ``remove``（缺省，历史行为）：全部实例求和结算并移除；
        - ``keep``（虎嗔口径）：只结算未结算过的实例，打标记、不移除——
          已结算层在持有者后续行动不再造成伤害，实例保留到自然到期 /
          叠满移除（叠满时被 remove_state 一并清掉）。
        组位置取参与结算的首个实例。
        """

        if self._context.ended or actor is None or not actor.is_alive:
            return
        from sgs_v2.battle_core.effects import DamageEffect, EffectSourceRef

        instances = [
            instance
            for instance in tuple(
                self._context.states.states_of(actor.unit_id)
            )
            if instance.state_id == state_id
            and any(
                getattr(effect, "kind", None) == EFFECT_ACTION_START_DAMAGE
                and float(getattr(effect, "coefficient", 0.0) or 0.0) > 0
                for effect in getattr(
                    instance.runtime_params, "special_effects", ()
                )
                or ()
            )
        ]
        if not instances:
            return
        settle_mode = str(
            getattr(instances[0].runtime_params, "settle_mode", "remove")
            or "remove"
        )
        if settle_mode == "keep":
            pending = [
                instance
                for instance in instances
                if instance.instance_id
                not in self._settled_action_start_instances
            ]
            if not pending:
                # 全部实例都已结算过：本行动不再造成伤害（虎嗔口径）。
                return
        else:
            pending = instances
        total = 0.0
        damage_type = None
        for instance in pending:
            for effect in instance.runtime_params.special_effects:
                if getattr(effect, "kind", None) != EFFECT_ACTION_START_DAMAGE:
                    continue
                total += float(getattr(effect, "coefficient", 0.0) or 0.0)
                if damage_type is None:
                    raw_type = getattr(effect, "damage_type", None)
                    if raw_type is not None:
                        damage_type = DamageType[
                            str(getattr(raw_type, "value", raw_type)).upper()
                        ]
        if total <= 0:
            return
        first = pending[0]
        applier_id = first.source_id
        # v4.78：施加者已阵亡 / 离场时数值管线没有实时属性可用（引擎对阵亡
        # 来源的伤害直接抛 InvalidDamageParticipantError），本次结算跳过
        # ——与锦囊判定 / dot_penalty 的既有口径一致。
        applier = self._context.units.get(applier_id or "")
        if applier is None or not applier.is_alive:
            return
        applier_skill = first.source_skill_id
        self._systems.effect_executor.execute(
            self._context,
            DamageEffect(
                source_id=applier_id,
                target_id=actor.unit_id,
                damage_type=damage_type or DamageType.WEAPON,
                source_type=DamageSourceType.SKILL,
                coefficient=total,
                source_skill_id=applier_skill,
                source_state_id=state_id,
                source_state_instance_id=first.instance_id,
                source_ref=EffectSourceRef(
                    stage9_source_type=SourceType.ACTIVE_SKILL,
                    source_unit_id=applier_id,
                    source_skill_id=applier_skill,
                ),
            ),
        )
        if settle_mode == "keep":
            # 虎嗔口径：只打"已结算"标记，不移除——保留到自然到期 /
            # 叠满移除；后续行动不再对这些层结算。
            for instance in pending:
                self._settled_action_start_instances.add(instance.instance_id)
            return
        lifecycle = self._systems.state_lifecycle_system
        for instance in instances:
            # v4.78：结算伤害可能直接击杀持有者（OWNER_DEFEATED 清空其全部
            # 状态）或触发战斗结束清场——实例已被移除的不能再移除一次
            # （此前抛 KeyError: unknown state instance，镜像关银屏的对局
            # 概率复现）。
            still_held = context.states.find(
                owner_id=actor.unit_id, state_id=state_id
            )
            if not any(
                item.instance_id == instance.instance_id for item in still_held
            ):
                continue
            lifecycle.remove(context, instance.instance_id)

    def _track_damage_taken(self, owner_id: str, damage: int) -> None:
        """track_damage_taken 原语的受击累计（v4.82 击其惰归）。"""

        from .state_uses import TRACKED_DAMAGE_KEY

        instances = [
            instance
            for instance in tuple(self._context.states.states_of(owner_id))
            if any(
                getattr(effect, "kind", None) == EFFECT_TRACK_DAMAGE_TAKEN
                for effect in getattr(
                    instance.runtime_params, "special_effects", ()
                )
                or ()
            )
        ]
        if not instances:
            return
        ledger = (self._context.metadata or {}).get(TRACKED_DAMAGE_KEY)
        if ledger is None:
            ledger = {}
            self._context.metadata[TRACKED_DAMAGE_KEY] = ledger
        for instance in instances:
            key = (
                instance.owner_id, instance.state_id,
                instance.source_skill_id,
            )
            ledger[key] = float(ledger.get(key, 0.0)) + float(damage)

    def _consume_hit_charged_states(self, actor, target, payload) -> None:
        """v5.08（奉令护蜀）consume_on_hit：命中即整状态消耗。

        出伤侧（owner=攻击者）：arena_outgoing_* / arena_final_* 在自己
        造成的伤害匹配状态过滤（requirement / damage_type）后消耗；受击侧
        （owner=受击者）：arena_incoming_* / arena_final_incoming_* 在受到
        匹配 damage_type 的伤害后消耗。整状态（含全部叠层）移除——
        "下次普攻增伤 / 下次受到伤害减免"型一次性蓄力（用户口径：
        一次性结算清零）。已全额抵御（damage=0）的伤害不消耗（调用点守卫）。
        """

        from .damage_rules import ArenaModifierParams

        source_type = str(payload.get("source_type") or "").upper()
        damage_type = str(payload.get("damage_type") or "").upper()
        outgoing_ids = {
            "arena_outgoing_up",
            "arena_outgoing_down",
            "arena_final_up",
            "arena_final_down",
        }
        incoming_ids = {
            "arena_incoming_up",
            "arena_incoming_down",
            "arena_final_incoming_up",
            "arena_final_incoming_down",
        }
        lifecycle = getattr(self._systems, "state_lifecycle_system", None)
        if lifecycle is None:
            return
        for owner, side_ids in (
            (actor, outgoing_ids),
            (target, incoming_ids),
        ):
            if owner is None:
                continue
            for instance in tuple(
                self._context.states.states_of(owner.unit_id)
            ):
                if instance.state_id not in side_ids:
                    continue
                params = instance.runtime_params
                if not isinstance(params, ArenaModifierParams):
                    continue
                if not params.consume_on_hit:
                    continue
                if (
                    params.requirement == "normal_attack"
                    and source_type != "NORMAL_ATTACK"
                ):
                    continue
                if params.damage_type is not None:
                    scoped = str(
                        getattr(
                            params.damage_type, "value", params.damage_type
                        )
                        or ""
                    ).upper()
                    if damage_type != scoped:
                        continue
                # v4.78 同款守卫：结算伤害可能已击杀持有者并清空其状态
                still_held = self._context.states.find(
                    owner_id=owner.unit_id, state_id=instance.state_id
                )
                if not any(
                    item.instance_id == instance.instance_id
                    for item in still_held
                ):
                    continue
                lifecycle.remove(self._context, instance.instance_id)

    def _settle_action_start_damage_branch(self, context, actor, instance) -> None:
        """击其惰归口径（v4.82）：行动开始按累计损兵分支结算后移除。

        真分支（累计 >= threshold_ratio × 持有者最大兵力）：治疗自身
        （治疗率 × 施加者 heal_attribute 实时属性）+ 施加 buff_state；
        假分支：对存活敌军全体造成 fallback_damage_type ×
        fallback_coefficient 伤害（逐目标查判负锁存）。结算后移除实例。
        """

        if self._context.ended or actor is None or not actor.is_alive:
            return
        from .state_uses import TRACKED_DAMAGE_KEY

        branch = next(
            effect
            for effect in getattr(
                instance.runtime_params, "special_effects", ()
            )
            or ()
            if getattr(effect, "kind", None) == EFFECT_ACTION_START_DAMAGE_BRANCH
        )
        ledger = (context.metadata or {}).get(TRACKED_DAMAGE_KEY) or {}
        key = (instance.owner_id, instance.state_id, instance.source_skill_id)
        tracked = float(ledger.get(key, 0.0) or 0.0)
        threshold = (
            float(getattr(actor, "max_troops", 0) or 0)
            * float(branch.threshold_ratio or 0.0)
        )
        applier = context.units.get(instance.source_id or "") or actor
        if tracked >= threshold and threshold > 0:
            from sgs_v2.battle_core.effects import RecoverEffect
            from sgs_v2.battle_core.recovery_system import (
                RecoveryModifierPolicy,
            )

            from .scaling import unit_attribute_value

            attribute_name = str(branch.heal_attribute or "DEFENSE")
            # v5.38：进阶乘区取施加该治疗效果的武将——状态来源 applier
            # （无来源时回退 actor）的有效进阶数。
            calculation = self._systems.treatment_formula_system.calculate(
                rate=float(branch.heal_coefficient or 0.0),
                source_troops=actor.troops,
                source_attribute=unit_attribute_value(
                    context, applier, attribute_name
                ),
                modifiers=TreatmentModifierSnapshot(
                    red_pool_multiplier=ExactRatio(
                        100 + 2 * effective_advancement_stars(applier), 100
                    )
                ),
            )
            amount = int(getattr(calculation, "nominal_recovery", 0) or 0)
            if amount > 0:
                self._systems.effect_executor.execute(
                    context,
                    RecoverEffect(
                        source_id=applier.unit_id,
                        target_id=actor.unit_id,
                        amount=amount,
                        source_skill_id=instance.source_skill_id,
                        modifier_policy=RecoveryModifierPolicy.APPLY,
                    ),
                )
            executor = getattr(self._systems, "action_executor", None)
            if executor is not None and branch.buff_state is not None:
                executor.execute(
                    [branch.buff_state],
                    actor=applier,
                    source_skill_id=instance.source_skill_id,
                    source_skill_slot=instance.source_skill_slot,
                    source_skill_type=(
                        instance.source_skill_type or "ACTIVE"
                    ),
                    forced_targets=[actor],
                )
        else:
            from sgs_v2.battle_core.effects import DamageEffect, EffectSourceRef

            damage_type = DamageType[str(branch.fallback_damage_type).upper()]
            enemies = [
                unit
                for unit in context.units.values()
                if unit.team_id != actor.team_id and unit.is_alive
            ]
            for enemy in enemies:
                if self._context.ended:
                    break
                self._systems.effect_executor.execute(
                    context,
                    DamageEffect(
                        source_id=applier.unit_id,
                        target_id=enemy.unit_id,
                        damage_type=damage_type,
                        source_type=DamageSourceType.SKILL,
                        coefficient=float(branch.fallback_coefficient or 0.0),
                        source_skill_id=instance.source_skill_id,
                        source_state_id=instance.state_id,
                        source_state_instance_id=instance.instance_id,
                        source_ref=EffectSourceRef(
                            stage9_source_type=SourceType.ACTIVE_SKILL,
                            source_unit_id=applier.unit_id,
                            source_skill_id=instance.source_skill_id,
                        ),
                    ),
                )
        # 结算后自移除（settle_mode: remove 口径）并清账本。
        lifecycle = self._systems.state_lifecycle_system
        if lifecycle is not None:
            lifecycle.remove(context, instance.instance_id)
        ledger.pop(key, None)

    def _settle_dot_penalty(self, context, actor, instance) -> None:
        """通用特殊状态：``dot_penalty`` 的结算（藤甲点燃的泛化）。

        on_action_start_special 阶段（DOT 结算之后、行动开始战法之前），
        持有者若仍带 effect.state_id 指定的持续伤害状态：每个该 DOT 实例
        各结算一次攻击——数值管线按 DOT 状态施加者 × DOT 状态持有者的
        实时属性计算（``stat_source_id`` = DOT 施加者），事件与善后归属为
        DOT 持有者自身（``source_id`` = 持有者）。倍率与伤害类型取
        dot_penalty 实例施加时冻结的 rate / damage_type。
        """

        if self._context.ended or actor is None or not actor.is_alive:
            return
        from sgs_v2.battle_core.effects import DamageEffect, EffectSourceRef

        for effect in getattr(
            instance.runtime_params, "special_effects", ()
        ) or ():
            if getattr(effect, "kind", None) != EFFECT_DOT_PENALTY:
                continue
            rate = float(getattr(effect, "coefficient", 0.0) or 0.0)
            if rate <= 0:
                continue
            dot_state_id = getattr(effect, "penalty_state_id", None)
            if not dot_state_id:
                continue
            dot_instances = self._context.states.find(
                owner_id=actor.unit_id, state_id=dot_state_id
            )
            if not dot_instances:
                continue
            damage_type = DamageType[
                getattr(effect, "damage_type", None) or "STRATEGY"
            ]
            for dot_instance in dot_instances:
                if self._context.ended or not actor.is_alive:
                    return
                applier_id = dot_instance.source_id
                applier = (
                    self._context.units.get(applier_id) if applier_id else None
                )
                # DOT 施加者已阵亡/离场：数值管线没有实时属性可用，跳过本次惩罚。
                if applier is None or not applier.is_alive:
                    continue
                self._systems.effect_executor.execute(
                    self._context,
                    DamageEffect(
                        source_id=actor.unit_id,
                        target_id=actor.unit_id,
                        stat_source_id=applier_id,
                        damage_type=damage_type,
                        source_type=DamageSourceType.SKILL,
                        coefficient=rate,
                        source_skill_id=instance.source_skill_id,
                        source_state_id=instance.state_id,
                        source_state_instance_id=instance.instance_id,
                        source_ref=EffectSourceRef(
                            stage9_source_type=SourceType.ACTIVE_SKILL,
                            source_unit_id=actor.unit_id,
                            source_skill_id=instance.source_skill_id,
                        ),
                    ),
                )

    def _guard_dispel_after_redirect(
        self, context, actor, intended_target_id: str, target_resolution=None
    ) -> None:
        """援护净化（本地口径，镇扼防拒）。

        普攻被援护重定向后：按原目标（转移前）身上 guard 状态的
        ``dispel_chance × dispel_factor``（施加时冻结）掷骰，移除攻击者的
        全部增益。施放者按指挥战法等级判定（镇扼防拒为指挥）。
        """

        if self._context.ended or actor is None:
            return
        if (
            target_resolution is None
            or getattr(target_resolution, "redirect_reason", None) is None
            or getattr(target_resolution, "redirect_reason", None).value
            != "GUARD"
        ):
            return
        from .active_skills import apply_dispel_effects
        from .config import DispelSpec

        intended = getattr(target_resolution, "intended_attack_target", None)
        if not intended:
            return
        chance = 0.0
        matched = False
        for inst in context.states.find(
            owner_id=intended, state_id="guard"
        ):
            params = inst.runtime_params
            dispel_chance = getattr(params, "dispel_chance", None)
            if dispel_chance is None:
                continue
            matched = True
            chance = max(
                chance,
                float(dispel_chance)
                * float(getattr(params, "dispel_factor", 1.0) or 1.0),
            )
        if not matched or chance <= 0.0:
            return
        if not self._context.random.chance(min(1.0, chance)):
            return
        # 净化施放者等级按指挥战法判定（镇扼防拒为指挥）。
        apply_dispel_effects(
            context,
            self._systems,
            [actor.unit_id],
            dispel=DispelSpec(max=None),
            dispeller_skill_type="COMMAND",
        )

    def _convert_special_states(self, context, actor) -> None:
        """通用特殊状态转化（藏器→择时口径）。

        持有者行动开始且回合达到定义的 ``convert_round`` 时：移除该状态
        全部实例，施加 ``convert_to`` 状态（效果按持有者**当前**属性重新
        冻结——转化的那一刻即新状态的施加时刻）。
        """

        if self._context.ended or actor is None or not actor.is_alive:
            return
        pending: dict[str, object] = {}
        for instance in tuple(
            self._context.states.states_of(actor.unit_id)
        ):
            defn = get_special_state_def(instance.state_id)
            if defn is None or not getattr(defn, "convert_to", None):
                continue
            # 威慑重写（v4.57）：来源战法被封的状态不转化（暂停口径）。
            if self._instance_sealed_by_intimidation(context, instance):
                continue
            convert_round = getattr(defn, "convert_round", None)
            if convert_round is None:
                continue
            if self._context.current_round < int(convert_round):
                continue
            pending.setdefault(instance.state_id, defn)
        if not pending:
            return
        from sgs_v2.battle_core.effects import ApplyStateEffect

        executor = self._systems.effect_executor
        lifecycle = self._systems.state_lifecycle_system
        for state_id, defn in pending.items():
            instances = self._context.states.find(
                owner_id=actor.unit_id, state_id=state_id
            )
            if not instances:
                continue
            first = instances[0]
            target_def = get_special_state_def(defn.convert_to)
            if target_def is None:
                continue
            scale_attrs = special_state_scaling_attributes(target_def)
            attribute_values = None
            if scale_attrs:
                attribute_values = {
                    attr: unit_attribute_value(self._context, actor, attr)
                    for attr in scale_attrs
                }
            params = build_special_state_params(
                target_def, attribute_values=attribute_values
            )
            duration = int(getattr(defn, "convert_duration", None) or 99)
            executor.execute(
                self._context,
                ApplyStateEffect(
                    state_id=defn.convert_to,
                    owner_id=actor.unit_id,
                    source_id=first.source_id,
                    source_skill_id=first.source_skill_id,
                    expires_round=self._context.current_round + duration,
                    expires_phase="ROUND_START",
                    runtime_params=params,
                    removable=first.removable,
                ),
            )
            for instance in instances:
                lifecycle.remove(context, instance.instance_id)

    def on_action_start_states(self, context, actor) -> None:
        """on_action_start_states 阶段：**状态类**效果结算。

        顺序：延后伤害结算（象兵）→ 藏器转化（前置）→ 本阶段特殊状态结算
        （锦囊判定、虎嗔伤害等，按 priority / 来源战法类型 / 施加顺序排序）
        → 触发类状态。
        """

        if actor is not None and not self._context.ended:
            # 延后结算伤害（象兵）：持有者行动开始时结算一期，走非伤害扣兵
            # 通道；结算导致行动者阵亡时，后续步骤不再执行。
            settle_deferred_damage(self._context, self._systems, actor)
        if self._context.ended or actor is None or not actor.is_alive:
            return
        # 通用特殊状态转化（藏器→择时等）：行动开始、状态结算前先转化。
        self._convert_special_states(context, actor)
        self._settle_phase_states(context, actor, ACTION_START_PHASE_STATES)
        for binding in tuple(self._bindings):
            # v4.66：ENEMY_COMMANDER_BEFORE_ACTION（敌军主将行动前）移到
            # on_before_action_start 阶段（行动开始战法之后、屏障之前）派发，
            # 追击施加的控制状态不再压制敌方主将本回合已结算的回合开始类
            # 战法（威武并昭 + 当锋摧决实测）。
            owner = self._owner(binding)
            if owner is None:
                continue
            event = self._relation_event(
                binding, owner, actor,
                "UNIT_ACTION_START", "SELF_ACTION_START", "ALLY_ACTION_START",
            )
            if event is None:
                continue
            self._fire(
                binding,
                owner,
                event_actor=actor,
                subject=actor,
                trigger_source_owner=actor.unit_id,
                trigger_target=actor,
                event_kind=event,
            )

    def on_action_start_special(self, context, actor) -> None:
        """on_action_start_special 阶段：依赖「是否持有某状态」才触发的特殊状态。

        引擎在 DOT 结算（on_action_start_dot）之后、行动开始战法
        （on_action_start_skills）之前调用；藤甲点燃等在此结算。
        """

        self._settle_phase_states(context, actor, ACTION_START_PHASE_SPECIAL)

    # 本阶段可结算的效果原语（其余原语是常驻修正，无行动开始结算行为）。
    _PHASE_SETTLE_KINDS = (
        EFFECT_ACTION_START_DAMAGE,
        EFFECT_DOT_PENALTY,
        EFFECT_STATES_WHILE_STATE,
        EFFECT_ACTION_START_DAMAGE_BRANCH,
    )

    def _settle_phase_states(self, context, actor, phase: str) -> None:
        """按阶段结算持有者身上的状态：三键排序后逐实例派发。

        排序键与引擎 DOT 收集一致（``state_order_key``）：priority
        （施加级，1/-1/0）→ 来源战法类型（被动→阵法→兵种→指挥→
        主动/突击；无来源战法与缘分同档排最前）→ 施加顺序。
        """

        if self._context.ended or actor is None or not actor.is_alive:
            return
        from sgs_v2.battle_core import state_order_key
        from .jin_nang import JIN_NANG_STATE_ID, JinNangStateParams

        candidates = []
        for instance in tuple(self._context.states.states_of(actor.unit_id)):
            if self._settle_phase(context, instance) != phase:
                continue
            # 伪报重做（v4.56，本地口径）：被伪报的指挥/被动战法所施加
            # 状态的行动开始结算（藏器待时转化 / 虎嗔 / dot_penalty /
            # states_while_state / 锦囊判定）暂停。
            if self._instance_suppressed_by_false_report(context, instance):
                continue
            # 威慑重写（v4.57）：来源战法被封的状态，行动开始结算同样暂停。
            if self._instance_sealed_by_intimidation(context, instance):
                continue
            if instance.state_id == JIN_NANG_STATE_ID or isinstance(
                instance.runtime_params, JinNangStateParams
            ):
                candidates.append(instance)
                continue
            effects = getattr(
                instance.runtime_params, "special_effects", ()
            ) or ()
            if any(
                getattr(effect, "kind", None) in self._PHASE_SETTLE_KINDS
                for effect in effects
            ):
                candidates.append(instance)
        if not candidates:
            return
        handled: set[str] = set()
        for instance in sorted(candidates, key=state_order_key):
            if self._context.ended or not actor.is_alive:
                return
            self._dispatch_phase_instance(
                context, actor, instance, handled
            )

    def _settle_phase(self, context, instance) -> str:
        """一条状态实例的持有者行动开始结算阶段。

        结算类效果只有 states_while_state 的状态在 on_action_start_special
        阶段判定：引擎的 DOT 结算（持续伤害跳伤、到期）在前，被监视的状态
        若在本次行动开始到期，先到期、再判定“是否仍持有”。
        """

        effects = getattr(instance.runtime_params, "special_effects", ()) or ()
        settling = {
            getattr(effect, "kind", None) for effect in effects
        } & set(self._PHASE_SETTLE_KINDS)
        if settling and settling <= {EFFECT_STATES_WHILE_STATE}:
            return ACTION_START_PHASE_SPECIAL
        return resolve_action_start_phase(context, instance)

    def _dispatch_phase_instance(self, context, actor, instance, handled) -> None:
        """把一条状态实例派发给对应的阶段结算处理器。"""

        from .jin_nang import JinNangStateParams

        if instance.state_id == "jin_nang" or isinstance(
            instance.runtime_params, JinNangStateParams
        ):
            self._settle_single_jin_nang(context, actor, instance)
            return
        effects = getattr(instance.runtime_params, "special_effects", ()) or ()
        kinds = {getattr(effect, "kind", None) for effect in effects}
        if EFFECT_ACTION_START_DAMAGE in kinds:
            # 同状态全部实例合并结算（冻结 rate 求和打一次伤害）：
            # 组位置取排序后首个实例的位置。
            if instance.state_id not in handled:
                handled.add(instance.state_id)
                self._settle_action_start_damage_group(
                    context, actor, instance.state_id
                )
            return
        if EFFECT_ACTION_START_DAMAGE_BRANCH in kinds:
            # v4.82 击其惰归：按状态独立结算（同 state_id 刷新覆盖，
            # 每次行动至多一次），结算后移除。
            if instance.state_id not in handled:
                handled.add(instance.state_id)
                self._settle_action_start_damage_branch(context, actor, instance)
            return
        if EFFECT_DOT_PENALTY in kinds:
            # dot_penalty：按状态实例独立结算（不同 state_id 共存，
            # 相同 state_id 刷新覆盖，因此每次行动每状态至多一次）。
            if instance.state_id not in handled:
                handled.add(instance.state_id)
                self._settle_dot_penalty(context, actor, instance)
            return
        if EFFECT_STATES_WHILE_STATE in kinds:
            # states_while_state：按状态实例独立结算，每次行动至多一次。
            if instance.state_id not in handled:
                handled.add(instance.state_id)
                self._settle_states_while_state(context, actor, instance)
            return

    def _settle_states_while_state(self, context, actor, instance) -> None:
        """持有某状态时获得状态（象兵“自身灼烧时，获得 50% 群攻及混乱”口径）。

        持有者行动开始时（DOT 结算之后）逐条效果判定：仍生效地持有
        ``while_state`` 指定的状态，才把 ``grant_states`` 施加给持有者本人
        （通常持续到本次行动结束）；不再持有时什么都不做，之前授予的状态按
        自身时长到期。
        """

        effects = getattr(instance.runtime_params, "special_effects", ()) or ()
        action_executor = getattr(self._systems, "action_executor", None)
        if action_executor is None:
            return
        for effect in effects:
            if getattr(effect, "kind", None) != EFFECT_STATES_WHILE_STATE:
                continue
            watch_state = getattr(effect, "while_state", None)
            if not watch_state or not self._has_effective_state(
                actor.unit_id, watch_state
            ):
                continue
            action_executor.execute(
                list(effect.grant_states),
                actor=actor,
                source_skill_id=instance.source_skill_id,
                source_skill_slot=instance.source_skill_slot,
                source_skill_type=instance.source_skill_type,
                trigger_state=instance,
            )

    def on_action_start_skills(self, context, actor) -> None:
        """单位行动开始：**每回合类战法**发动（状态类效果结算之后）。

        只派发行动者本人的 ``ACTION_START_SKILLS`` 触发器；多名战法同时
        满足时按 **被动 → 阵法 → 兵种 → 指挥**（同类按声明顺序）依次触发。
        """

        if context.ended or not actor.is_alive:
            return
        candidates: list[tuple[int, int, int, TriggerBinding, object]] = []
        for binding in tuple(self._bindings):
            if not self._watches(binding, "ACTION_START_SKILLS"):
                continue
            if binding.owner_id != actor.unit_id:
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            # v5.35（号令）：被改写为「回合开始时」发射的触发器不在行动开始
            # 派发（on_round_start 已按 ROUND_START 时机派发）。
            if self._hao_ling_rewrite_active(owner, binding):
                continue
            rank = self._skill_type_rank(binding)
            # 排序键必须全程可比较（2026-11-27 修复）：原元组第 2、3 位是
            # 绑定对象与拥有者，两个同类型战法的同名时机触发器在各自战法内
            # 序号相同时（如都是第 0 个）会退化成比较对象而抛 TypeError
            # （SP曹操 承天靖世 + 桃园结义 实测）。同类型内"按声明顺序"
            # = 战法槽位（自带 → 携带）→ 战法内触发器序号。
            slot = binding.skill_slot
            slot_order = int(slot) if isinstance(slot, int) else 9
            candidates.append(
                (rank, slot_order, binding.index, binding, owner)
            )
        for rank, _slot, _index, binding, owner in sorted(
            candidates, key=lambda item: item[:3]
        ):
            if not actor.is_alive or self._context.ended:
                return
            coordinator = getattr(self._systems, "finalization_coordinator", None)
            if coordinator is not None and coordinator.is_latched_or_finalized:
                return
            self._fire(
                binding,
                owner,
                event_actor=actor,
                subject=actor,
                event_kind="ACTION_START_SKILLS",
                trigger_source_owner=actor.unit_id,
                trigger_target=actor,
            )

    def on_before_action_start(self, context, actor) -> None:
        """on_before_action_start 阶段（v4.66，行动开始流程 7）。

        在行动开始战法（on_action_start_skills）之后、UNIT_ACTION_START_
        HOOKS_SETTLED 屏障之前派发 ``ENEMY_COMMANDER_BEFORE_ACTION``（敌军
        主将行动前）：此时行动者身上的到期移除与回合开始类战法均已结算完毕，
        追击（如威武并昭）施加的控制状态不再压制主将本回合已发动的回合开始
        类指挥/被动；伪报等控制仍压制本回合行动过程的主动战法/普攻。
        """

        if actor is None or self._context.ended:
            return
        for binding in tuple(self._bindings):
            if not self._watches(binding, "ENEMY_COMMANDER_BEFORE_ACTION"):
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            if owner.team_id == actor.team_id:
                continue
            position = getattr(actor, "lineup_position", None)
            if getattr(position, "name", None) != "COMMANDER":
                continue
            self._fire(
                binding,
                owner,
                event_actor=actor,
                subject=actor,
                trigger_source_owner=actor.unit_id,
                trigger_target=actor,
                event_kind="ENEMY_COMMANDER_BEFORE_ACTION",
            )

    def _skill_type_rank(self, binding: TriggerBinding) -> int:
        """行动开始类战法的发动顺序：被动 0 → 阵法 1 → 兵种 2 → 指挥 3。"""

        runtime = self._binding_runtime(binding)
        if runtime is None:
            return 9
        return {"PASSIVE": 0, "FORMATION": 1, "TROOP": 2, "COMMAND": 3}.get(
            runtime.definition.skill_type.name, 8
        )

    def _binding_runtime(self, binding: TriggerBinding):
        runtimes = self._context.skill_runtimes
        if binding.skill_slot is not None:
            try:
                runtime = runtimes.get(binding.owner_id, binding.skill_slot)
            except (KeyError, TypeError):
                runtime = None
            if (
                runtime is not None
                and runtime.definition.skill_id == binding.skill_id
            ):
                return runtime
        for runtime in getattr(runtimes, "values", lambda: ())():
            if (
                runtime.owner_id == binding.owner_id
                and runtime.definition.skill_id == binding.skill_id
            ):
                return runtime
        return None

    def _settle_single_jin_nang(self, context, actor, item) -> None:
        """锦囊结算（单实例）：持有者行动开始按奇偶回合判定；成功则加发动率（主将附治疗）。"""

        from .activation_rules import ArenaActivationRateParams
        from .jin_nang import JinNangStateParams
        from sgs_v2.battle_core.effects import ApplyStateEffect
        from sgs_v2.battle_core.skill_definition import SkillType
        from sgs_v2.battle_core.skill_runtime import SkillSlot

        effect_executor = getattr(self._systems, "effect_executor", None)
        if effect_executor is None:
            return
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            effective_ids = {
                effective.instance_id
                for effective in policy.effective_instances(
                    context, actor.unit_id, item.state_id
                )
            }
            if item.instance_id not in effective_ids:
                return
        params = item.runtime_params
        if not isinstance(params, JinNangStateParams):
            return
        source = context.units.get(item.source_id or "")
        if source is None or not source.is_alive:
            return
        chance = params.chance_for_round(context.current_round)
        if chance < 1.0 and not context.random.chance(chance):
            return
        self._publish_skill_note(
            item.source_id, item.source_skill_id, "锦囊妙计"
        )
        commander = (
            getattr(getattr(source, "lineup_position", None), "name", None)
            == "COMMANDER"
        )
        skip_chance = (
            params.commander_skip_prepare_chance
            if commander
            else params.skip_prepare_chance
        )
        effect_executor.execute(
            context,
            ApplyStateEffect(
                state_id="arena_activation_up",
                owner_id=actor.unit_id,
                source_id=item.source_id,
                source_skill_id=item.source_skill_id,
                runtime_params=ArenaActivationRateParams(
                    params.activation_chance_increasement,
                    skill_type=SkillType.ACTIVE,
                    skill_slot=SkillSlot.INHERENT,
                    skip_prepare_chance=skip_chance,
                ),
                expires_round=context.current_round,
                expires_phase="ROUND_END",
                removable=True,
            ),
        )
        if commander and params.heal_coefficient is not None:
            self._jin_nang_heal(context, actor, source, item, params)

    def _jin_nang_heal(self, context, actor, source, item, params) -> None:
        """主将分支：治疗我方兵力最低单体（治疗公式取状态来源智力）。"""

        from sgs_v2.battle_core.effects import RecoverEffect
        from sgs_v2.battle_core.recovery_system import RecoveryModifierPolicy

        candidates = [
            unit
            for unit in context.units.values()
            if unit.team_id == source.team_id and unit.is_alive
        ]
        if not candidates:
            return
        target = min(
            candidates,
            key=lambda unit: (int(unit.troops), unit.unit_id),
        )
        formula = getattr(self._systems, "treatment_formula_system", None)
        if formula is None:
            return
        # v5.38：进阶乘区取施加该治疗效果的武将——状态来源 source
        # （锦囊·存恤遗计的施加者）的有效进阶数。
        amount = int(
            formula.calculate(
                rate=float(params.heal_coefficient),
                source_troops=source.troops,
                source_attribute=float(params.source_intelligence),
                modifiers=TreatmentModifierSnapshot(
                    red_pool_multiplier=ExactRatio(
                        100 + 2 * effective_advancement_stars(source), 100
                    )
                ),
            ).nominal_recovery
        )
        if amount <= 0:
            return
        self._systems.effect_executor.execute(
            context,
            RecoverEffect(
                source_id=source.unit_id,
                target_id=target.unit_id,
                amount=amount,
                modifier_policy=RecoveryModifierPolicy.APPLY,
                source_skill_id=item.source_skill_id,
                source_state_id=item.state_id,
                source_state_instance_id=item.instance_id,
            ),
        )

    def on_unit_action_end(self, context, actor) -> None:
        """当前行动单位结束行动时触发其 ``UNIT_ACTION_END`` 触发器。"""

        if self._context.ended:
            return
        for binding in tuple(self._bindings):
            owner = self._owner(binding)
            if owner is None:
                continue
            event = self._relation_event(
                binding, owner, actor,
                "UNIT_ACTION_END", "SELF_ACTION_END", "ALLY_ACTION_END",
            )
            if event is None:
                continue
            self._fire(
                binding,
                owner,
                event_actor=actor,
                trigger_source_owner=actor.unit_id,
                trigger_target=actor,
                event_kind=event,
            )

    @staticmethod
    def _cast_event(runtime, timing: str) -> str | None:
        """战法发动类事件名：``<类型>_SKILL_<时机>``（BEFORE / CAST / AFTER）。

        主动与突击战法各有前 / 时 / 后三个时机；其余类型不派发。
        """

        skill_type = runtime.definition.skill_type.value.upper()
        if skill_type not in ("ACTIVE", "ASSAULT"):
            return None
        return f"{skill_type}_SKILL_{timing}"

    def on_skill_before_cast(self, context, actor, runtime) -> None:
        """“成功发动战法前”：发动判定成功、效果结算前（主动与突击共用）。

        主体 = 施放者，缺省只对拥有者本人成立；观察他人发动写 subject_side。
        这是唯一可取消发动的窗口（cancel_active_skill）。
        """

        self._dispatch_event(
            self._cast_event(runtime, "BEFORE"),
            subject=actor,
            event_actor=actor,
            trigger_target=actor,
            runtime=runtime,
        )

    def on_skill_cast(
        self, context, actor, runtime, *, target_ids=(), phase: str = ""
    ) -> None:
        """「战法目标发布」（v5.14）：战法目标选择完成后、效果结算前触发。

        主体 = 施放者（``TRIGGER_TARGET`` 仍为施放者），payload 带本次发布的
        目标（``target_ids``）与段标记（``phase``：准备前效果段为
        ``"prepare"``，正式段为空）。只观察、不可取消。需准备的战法在准备
        前效果段与正式段各发布一次。
        """

        self._dispatch_event(
            self._cast_event(runtime, "CAST"),
            subject=actor,
            event_actor=actor,
            trigger_target=actor,
            runtime=runtime,
            payload={
                "target_ids": [
                    getattr(target_id, "unit_id", target_id)
                    for target_id in target_ids
                ],
                "phase": phase,
            },
        )

    def on_skill_cast_finished(
        self, context, actor, runtime, *, target_id: str | None = None
    ) -> None:
        """“成功发动战法后”：效果全部结算完。

        突击战法的 ``TRIGGER_TARGET`` 是本次突击目标（``target_id``）；
        目标已阵亡则本次没有触发目标，取 ``TRIGGER_TARGET`` 的动作跳过。
        """

        event_kind = self._cast_event(runtime, "AFTER")
        if event_kind is None:
            return
        if event_kind == "ASSAULT_SKILL_AFTER":
            target = context.units.get(target_id) if target_id else None
            if target is not None and not target.is_alive:
                target = None
            self._dispatch_event(
                event_kind,
                subject=actor,
                event_actor=actor,
                runtime=runtime,
                trigger_target=target,
                inherit_subject_target=False,
            )
            return
        self._dispatch_event(
            event_kind,
            subject=actor,
            event_actor=actor,
            trigger_target=actor,
            runtime=runtime,
        )

    def on_prepare_started(self, context, actor, runtime) -> None:
        """「准备开始」（``PREPARE_SKILL_START``）：发动成功且未被取消后、准备
        前效果结算之前触发。v5.14 起位于神机妙算取消窗口之后——被取消的
        发动不再触发。"""

        self._dispatch_event(
            "PREPARE_SKILL_START",
            subject=actor,
            event_actor=actor,
            trigger_target=actor,
            runtime=runtime,
            restrict_owner=True,
        )

    def _dispatch_prepare_event(self, event_kind, context, actor, runtime) -> None:
        """准备流程事件（v5.14）：只对拥有者本人成立（``restrict_owner``）。"""

        self._dispatch_event(
            event_kind,
            subject=actor,
            event_actor=actor,
            trigger_target=actor,
            runtime=runtime,
            restrict_owner=True,
        )

    def on_prepare_effects_finished(self, context, actor, runtime) -> None:
        """「准备前效果完成」（``PREPARE_EFFECTS_FINISHED``，v5.14）：准备前
        效果全部结算完（含其伤害后时机）之后、「开始准备」之前触发。"""

        self._dispatch_prepare_event(
            "PREPARE_EFFECTS_FINISHED", context, actor, runtime
        )

    def on_prepare_wait_started(self, context, actor, runtime) -> None:
        """「开始准备」（``PREPARE_STARTED``，v5.14）：准备前效果完成（或没有
        准备前效果）之后触发；跳过准备时紧挨着「准备完成」连发。"""

        self._dispatch_prepare_event("PREPARE_STARTED", context, actor, runtime)

    def on_prepare_finished(self, context, actor, runtime) -> None:
        """「准备完成」（``PREPARE_FINISHED``，v5.14）：准备等待结束、正式
        效果的目标选择之前触发；跳过准备 / 明策强制发动时同回合连发。"""

        self._dispatch_prepare_event("PREPARE_FINISHED", context, actor, runtime)

    def on_state_applied(self, context, instance) -> None:
        if self._depth > 0:
            return
        for binding in tuple(self._bindings):
            if not self._watches(binding, "ALLY_CONTROL_APPLIED"):
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            target = context.units.get(instance.owner_id)
            if target is None or target.team_id != owner.team_id:
                continue
            conditions = binding.trigger.conditions
            if conditions.control_states and instance.state_id not in conditions.control_states:
                continue
            self._fire(
                binding,
                owner,
                trigger_state=instance,
                trigger_source_owner=instance.owner_id,
                event_kind="ALLY_CONTROL_APPLIED",
            )

    def on_damage_before(self, event) -> None:
        """``BEFORE_DAMAGE`` 事件适配器（v5.11 持节镇西）。

        引擎在伤害目标确定之后、一切防御判定（免伤 / 会心 / 规避 / 抵御）
        之前发布（v5.12 前移；v5.14 起护卫转移在它之前完成——只对最终伤害
        目标发布一次）；拆派两条触发器事件：
        ``BEFORE_DAMAGE_DEALT``（subject=攻击者，trigger_target=攻击者）与
        ``BEFORE_DAMAGE_RECEIVED``（subject=受击者，trigger_target=受击者）。
        payload 无 damage（尚未计算）。触发器在此施加的属性 buff 经
        push 重算同步进明文存储，本次伤害公式随即读到新值。
        """

        if self._context.ended:
            return
        actor = self._context.units.get(event.actor_id)
        target = self._context.units.get(event.target_id)
        if actor is None or target is None:
            return
        payload = dict(event.payload or {})
        self._dispatch_event(
            "BEFORE_DAMAGE_DEALT",
            subject=actor,
            event_actor=actor,
            counterpart=target,
            trigger_target=actor,
            payload=payload,
        )
        self._dispatch_event(
            "BEFORE_DAMAGE_RECEIVED",
            subject=target,
            event_actor=actor,
            counterpart=actor,
            trigger_target=target,
            payload=payload,
        )

    def on_damage_dealt(self, event) -> None:
        """``DAMAGE_DEALT`` 事件适配器：伤害结算后触发造成/受到伤害。"""

        if self._context.ended:
            return
        actor = self._context.units.get(event.actor_id)
        target = self._context.units.get(event.target_id)
        # 延后结算伤害（象兵）已在伤害计算时记账：这次伤害落地后打印战报行
        # （这次伤害直接打死持有者则延后部分作废，不打印）。提前到来源判空
        # 之前：无来源传递伤害（v4.79 铁索）事件 actor 为空，延后备注照常
        # 打印。
        flush_capture_notes(self._context, event.target_id)
        if actor is None or target is None:
            return
        payload = dict(event.payload or {})
        try:
            damage = int(payload.get("damage", 0) or 0)
        except (TypeError, ValueError):
            damage = 0
        # v5.25（用户裁决）：0 伤害也派发——「受到伤害」指发生过伤害这个
        # 动作，不要求损兵 >0（此前 0 伤抑制了舍身卫主反击/仁德载世受击
        # 治疗等受击类触发）。抵御（barrier_zero）语义不变（伤害发生过、
        # 降为 0，照常派发且不消耗一次性命中类状态——v5.08 全额抵御不消耗）。
        if damage < 0:
            return
        # v4.82 track_damage_taken：受击者的记录型特殊状态累计实际损兵
        #（击其惰归口径；账本按 owner+state+来源战法，施加/刷新清零重记）。
        if damage > 0:
            self._track_damage_taken(target.unit_id, damage)
            self._consume_hit_charged_states(actor, target, payload)
        self._dispatch_event(
            "DAMAGE_DEALT",
            subject=actor,
            event_actor=actor,
            counterpart=target,
            trigger_target=target,
            payload=payload,
        )
        self._dispatch_event(
            "DAMAGE_RECEIVED",
            subject=target,
            event_actor=actor,
            counterpart=actor,
            trigger_target=target,
            payload=payload,
        )
        # v5.35（装备特技，在受击派发之后结算——先让既有触发器看到本次
        # 原始伤害事件，反弹 / 阈值治疗随后落地）：
        self._settle_jing_ji_reflect(target, actor, payload)
        self._settle_hui_yuan_threshold(target, payload)

    def on_damage_prevented(self, event) -> None:
        """引擎 ``DAMAGE_PREVENTED`` 事件适配器（v5.35 玄妙/龙骧）。

        规避成功（``reason_state_id == "evasion"``）→ 派发框架 ``EVADED``
        触发器事件（subject = 规避者、event_actor / counterpart = 攻击者、
        trigger_target = 规避者）；其它免伤 / 抵御类阻止不派发。同时把本次
        被规避攻击在 BEFORE_DAMAGE 阶段施加的龙骧一次性增伤蓄力清掉（伤害
        未发生，uses 账本不会消费）。
        """

        if self._context.ended:
            return
        payload = dict(event.payload or {})
        reason = str(payload.get("reason_state_id") or "").lower()
        if reason != "evasion":
            return
        actor = self._context.units.get(event.actor_id)
        target = self._context.units.get(event.target_id)
        if actor is None or target is None:
            return
        self._cleanup_long_xiang_boost(actor)
        self._dispatch_event(
            EVADED_EVENT,
            subject=target,
            event_actor=actor,
            counterpart=actor,
            trigger_target=target,
            payload=payload,
        )

    def _cleanup_long_xiang_boost(self, attacker) -> None:
        """龙骧一次性增伤蓄力清理（v5.35）：攻击被规避时移除未消费的层。"""

        lifecycle = getattr(self._systems, "state_lifecycle_system", None)
        if lifecycle is None:
            return
        for instance in tuple(
            self._context.states.find(
                owner_id=attacker.unit_id, state_id="arena_outgoing_up"
            )
        ):
            if instance.source_skill_id != LONG_XIANG_SKILL_ID:
                continue
            lifecycle.remove(self._context, instance.instance_id)

    def _effective_special_instances(self, unit, state_id: str):
        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            return policy.effective_instances(
                self._context, unit.unit_id, state_id
            )
        return self._context.states.find(owner_id=unit.unit_id, state_id=state_id)

    def _settle_jing_ji_reflect(self, target, actor, payload) -> None:
        """荆棘（v5.35）：受到普通攻击后对攻击者反弹「所受伤害 × rate」。

        数值取自伤害事件 payload（不在定义里写死）；反弹伤害经
        ``fixed_base_damage`` 通道走完整伤害管线（可被规避 / 可会心、吃
        增减伤，铁索反馈同款通道），来源标持有者的荆棘特技。
        """

        if target is None or actor is None or not actor.is_alive:
            return
        try:
            damage = int(payload.get("damage", 0) or 0)
        except (TypeError, ValueError):
            damage = 0
        if damage <= 0:
            return
        source_type = str(payload.get("source_type") or "").upper()
        damage_type = str(payload.get("damage_type") or "").upper()
        effect_executor = getattr(self._systems, "effect_executor", None)
        if effect_executor is None:
            return
        for instance in self._effective_special_instances(
            target, JING_JI_STATE_ID
        ):
            for effect in getattr(
                instance.runtime_params, "special_effects", ()
            ) or ():
                if getattr(effect, "kind", None) != REFLECT_DAMAGE_KIND:
                    continue
                scoped = str(getattr(effect, "damage_type", None) or "").upper()
                if scoped and scoped != source_type:
                    continue
                rate = float(getattr(effect, "rate", 0.0) or 0.0)
                if rate <= 0.0:
                    continue
                reflect_amount = math.ceil(damage * rate)
                if reflect_amount <= 0:
                    continue
                effect_executor.execute(
                    self._context,
                    DamageEffect(
                        source_id=target.unit_id,
                        target_id=actor.unit_id,
                        damage_type=DamageType.WEAPON,
                        source_type=DamageSourceType.SKILL,
                        coefficient=1.0,
                        fixed_base_damage=float(reflect_amount),
                        source_skill_id=instance.source_skill_id,
                        source_ref=EffectSourceRef(
                            stage9_source_type=SourceType.ACTIVE_SKILL,
                            source_unit_id=target.unit_id,
                            source_skill_id=instance.source_skill_id,
                            source_skill_slot=instance.source_skill_slot,
                        ),
                    ),
                )

    def _settle_hui_yuan_threshold(self, target, payload) -> None:
        """回元（v5.35）：累计受击达到「最大可携带兵力 × 阈值比例」治疗自身。

        累计账本复用 track_damage_taken 原语（state_uses.TRACKED_DAMAGE_KEY，
        施加 / 刷新清零重记）；每满一个阈值治疗一次并扣除（单笔大伤害可
        跨多个阈值）。治疗率 / 阈值 / 影响属性读状态效果原语。
        """

        if target is None or not target.is_alive:
            return
        try:
            damage = int(payload.get("damage", 0) or 0)
        except (TypeError, ValueError):
            damage = 0
        if damage <= 0:
            return
        from .state_uses import TRACKED_DAMAGE_KEY

        ledger = (self._context.metadata or {}).get(TRACKED_DAMAGE_KEY)
        if not ledger:
            return
        effect_executor = getattr(self._systems, "effect_executor", None)
        if effect_executor is None:
            return
        treatment_system = getattr(
            self._systems, "treatment_formula_system", None
        )
        if treatment_system is None:
            return
        max_troops = float(getattr(target, "max_troops", 0) or 0)
        if max_troops <= 0:
            return
        for instance in self._effective_special_instances(
            target, HUI_YUAN_STATE_ID
        ):
            for effect in getattr(
                instance.runtime_params, "special_effects", ()
            ) or ():
                if getattr(effect, "kind", None) != HUI_YUAN_HEAL_KIND:
                    continue
                threshold = float(
                    getattr(effect, "threshold_ratio", 0.0) or 0.0
                ) * max_troops
                if threshold <= 0.0:
                    continue
                heal_rate = float(getattr(effect, "rate", 0.0) or 0.0)
                attribute = str(
                    getattr(effect, "heal_attribute", None) or "INTELLIGENCE"
                ).upper()
                key = (
                    instance.owner_id,
                    instance.state_id,
                    instance.source_skill_id,
                )
                accumulated = float(ledger.get(key, 0.0))
                healed = False
                safety = 0
                while accumulated >= threshold and safety < 16:
                    accumulated -= threshold
                    healed = True
                    safety += 1
                    # v5.38：回元为持有者自疗，施加该治疗效果的武将即
                    # target 自身——进阶乘区取 target 的有效进阶数。
                    amount = treatment_system.calculate(
                        rate=heal_rate,
                        source_troops=int(target.troops),
                        source_attribute=unit_attribute_value(
                            self._context, target, attribute
                        ),
                        modifiers=TreatmentModifierSnapshot(
                            red_pool_multiplier=ExactRatio(
                                100 + 2 * effective_advancement_stars(target), 100
                            )
                        ),
                    ).nominal_recovery
                    if amount > 0:
                        effect_executor.execute(
                            self._context,
                            RecoverEffect(
                                source_id=target.unit_id,
                                target_id=target.unit_id,
                                amount=int(amount),
                                source_skill_id=instance.source_skill_id,
                                modifier_policy=RecoveryModifierPolicy.APPLY,
                            ),
                        )
                if healed:
                    ledger[key] = accumulated

    def on_unit_healed(
        self,
        context,
        *,
        source,
        target,
        requested: int,
        actual: int,
        overflow: int,
    ) -> None:
        """治疗结算后派发 ``UNIT_HEALED``（subject=被治疗者）。

        由框架治疗观察器（``recovery_observer``）在引擎 ``RecoverySystem``
        结算后调用；实际回复为 0 的治疗（目标满血、全部溢出）也会派发。
        """

        if self._context.ended:
            return
        if target is None:
            return
        self._dispatch_event(
            "UNIT_HEALED",
            subject=target,
            event_actor=source,
            counterpart=source,
            trigger_target=target,
            payload={
                "source_id": source.unit_id if source is not None else None,
                "target_id": target.unit_id,
                "requested_recovery": requested,
                "actual_recovery": actual,
                "overflow": overflow,
            },
        )

    def on_stacks_reached(
        self,
        context,
        *,
        state_id: str,
        holder,
        applier,
        stacks: int,
        threshold: int,
    ) -> None:
        """层数计数状态叠满阈值后派发（subject=持有者、event_actor=施加者）。

        派发排序：施加者的绑定先触发，其它技能的绑定随后（用户口径：
        掠阵由施加第 2 层者的战法先移除并结算，另一战法的追加效果随后）。
        """

        if self._context.ended or holder is None:
            return
        matching = []
        for binding in tuple(self._bindings):
            if not self._watches(binding, "STATE_STACKS_REACHED"):
                continue
            conditions = binding.trigger.conditions
            if (
                conditions.stack_state_id is not None
                and conditions.stack_state_id != state_id
            ):
                continue
            if (
                conditions.stack_threshold is not None
                and conditions.stack_threshold != threshold
            ):
                continue
            owner = self._owner(binding)
            if owner is None:
                continue
            matching.append((binding, owner))
        applier_id = applier.unit_id if applier is not None else None
        matching.sort(
            key=lambda item: 0 if item[1].unit_id == applier_id else 1
        )
        for binding, owner in matching:
            self._fire(
                binding,
                owner,
                event_actor=applier,
                subject=holder,
                trigger_target=holder,
                event_kind="STATE_STACKS_REACHED",
            )


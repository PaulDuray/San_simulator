# -*- coding:utf-8 -*-
"""damage_rules - 伤害管线扩展。

在不修改 2026 引擎源码的前提下，通过公开的 ``damage_rule_provider`` 注入点
把三件事纳入引擎的伤害计算：

1. 兵种克制：攻击方兵种克制目标兵种时伤害 ×(1+rate)，被克方反击时 ×(1-rate)。
   注册到 ``COUNTER`` 阶段，由引擎在“算术伤害”中与内置枪↔骑克制合并。
   注意：枪↔骑的克制已由引擎内置实现，框架默认不重复登记。
2. 普通增减伤：输出侧 / 受到侧的“代数池”（同侧相加后统一乘）。
3. 最终增减伤：最终造成伤害增加/减少相减；最终受到伤害增加/减少相乘。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.damage_modifiers import (  # noqa: E402
    DamageModifierContribution,
    DamageModifierKind,
    DamageModifierOperation,
    DamageModifierPhase,
)
from sgs_v2.battle_core.damage_rule_models import RuleContributionSource  # noqa: E402
from sgs_v2.battle_core.damage_rule_provider import (  # noqa: E402
    DamageRuleCollection,
    StateDamageRuleProvider,
)
from sgs_v2.battle_core.enums import DamageSourceType, DamageType  # noqa: E402
from sgs_v2.battle_core.skill_definition import SkillType  # noqa: E402
from sgs_v2.battle_core.stage11_state_params import (  # noqa: E402
    ARENA_STRATEGEM_DAMAGE_UP_STATE_ID,
    ARENA_STRATEGY_IMMUNITY_STATE_ID,
)
from sgs_v2.battle_core.state_definition import StateDefinition  # noqa: E402
from sgs_v2.battle_core.state_runtime_params import StateRuntimeParams  # noqa: E402
from .deferred_damage import record_deferred_damage  # noqa: E402
from .special_states import (  # noqa: E402
    EFFECT_DAMAGE_DEFERRAL,
    EFFECT_DAMAGE_RATE_TAKEN_UP,
)

ARENA_OUTGOING_UP_STATE_ID = "arena_outgoing_up"
ARENA_OUTGOING_DOWN_STATE_ID = "arena_outgoing_down"
ARENA_INCOMING_UP_STATE_ID = "arena_incoming_up"
ARENA_INCOMING_DOWN_STATE_ID = "arena_incoming_down"
ARENA_FINAL_UP_STATE_ID = "arena_final_up"
ARENA_FINAL_DOWN_STATE_ID = "arena_final_down"
ARENA_FINAL_INCOMING_UP_STATE_ID = "arena_final_incoming_up"
ARENA_FINAL_INCOMING_DOWN_STATE_ID = "arena_final_incoming_down"

# 旧式有符号状态（向后兼容：解析时按 rate 正负自动映射到上面的方向状态）。
ARENA_OUTGOING_MOD_STATE_ID = "arena_outgoing_mod"
ARENA_INCOMING_MOD_STATE_ID = "arena_incoming_mod"
ARENA_FINAL_MOD_STATE_ID = "arena_final_mod"

ARENA_INCREASE_STATE_IDS = frozenset(
    {
        ARENA_OUTGOING_UP_STATE_ID,
        ARENA_INCOMING_UP_STATE_ID,
        ARENA_FINAL_UP_STATE_ID,
        ARENA_FINAL_INCOMING_UP_STATE_ID,
    }
)
ARENA_REDUCTION_STATE_IDS = frozenset(
    {
        ARENA_OUTGOING_DOWN_STATE_ID,
        ARENA_INCOMING_DOWN_STATE_ID,
        ARENA_FINAL_DOWN_STATE_ID,
        ARENA_FINAL_INCOMING_DOWN_STATE_ID,
    }
)

ARENA_FINAL_STATE_IDS = frozenset(
    {
        ARENA_FINAL_UP_STATE_ID,
        ARENA_FINAL_DOWN_STATE_ID,
        ARENA_FINAL_INCOMING_UP_STATE_ID,
        ARENA_FINAL_INCOMING_DOWN_STATE_ID,
    }
)

LEGACY_ARENA_MOD_SPLIT = {
    ARENA_OUTGOING_MOD_STATE_ID: (
        ARENA_OUTGOING_UP_STATE_ID,
        ARENA_OUTGOING_DOWN_STATE_ID,
    ),
    ARENA_INCOMING_MOD_STATE_ID: (
        ARENA_INCOMING_UP_STATE_ID,
        ARENA_INCOMING_DOWN_STATE_ID,
    ),
    ARENA_FINAL_MOD_STATE_ID: (
        ARENA_FINAL_UP_STATE_ID,
        ARENA_FINAL_DOWN_STATE_ID,
    ),
}

ARENA_MODIFIER_STATE_IDS = frozenset(
    set(ARENA_INCREASE_STATE_IDS)
    | set(ARENA_REDUCTION_STATE_IDS)
    | set(LEGACY_ARENA_MOD_SPLIT)
)

# v5.35（装备特技祝福）：受到普通攻击时减少固定点数伤害（来源过滤的
# FLAT_REDUCTION）。``amount`` 为点数（10 = 减 10 点）。
ARENA_FLAT_REDUCTION_STATE_ID = "arena_flat_reduction"

_STATE_NAMES = {
    ARENA_OUTGOING_UP_STATE_ID: "造成伤害增加",
    ARENA_OUTGOING_DOWN_STATE_ID: "造成伤害降低",
    ARENA_INCOMING_UP_STATE_ID: "受到伤害增加",
    ARENA_INCOMING_DOWN_STATE_ID: "受到伤害降低",
    ARENA_FINAL_UP_STATE_ID: "最终造成伤害增加",
    ARENA_FINAL_DOWN_STATE_ID: "最终造成伤害减少",
    ARENA_FINAL_INCOMING_UP_STATE_ID: "最终受到伤害增加",
    ARENA_FINAL_INCOMING_DOWN_STATE_ID: "最终受到伤害减少",
    ARENA_OUTGOING_MOD_STATE_ID: "一般造成增减伤（旧）",
    ARENA_INCOMING_MOD_STATE_ID: "一般受到增减伤（旧）",
    ARENA_FINAL_MOD_STATE_ID: "最终增减伤（旧）",
}

# SINGLE_HIT 阶段在 OUTGOING / INCOMING 两个代数池之后执行。
_COUNTER_ORDER = "0010_troop_counter"
_FINAL_STATE_ORDER = "9000_final_mod"
_SKILL_FINAL_ORDER = "9010_skill_final"


def _is_normal_attack_request(request) -> bool:
    """伤害来源是否普通攻击（含连击第二击与额外普攻）。"""

    source_type = getattr(request, "source_type", None)
    return (
        str(getattr(source_type, "value", source_type) or "").upper()
        == "NORMAL_ATTACK"
    )


@dataclass(frozen=True, slots=True)
class ArenaModifierParams(StateRuntimeParams):
    """增减伤状态参数：``rate`` 为幅度（0.2 = 20%）。

    方向由 state_id 决定：
    - ``*_up``：伤害 ×(1 + rate)
    - ``*_down``：伤害 ×(1 - rate)
    - 四个最终方向（final / final_incoming）统一按 ``abs(rate)`` 进入最终池。
    旧式 ``arena_*_mod`` 仍接受有符号 rate（正=增加、负=降低）。
    ``damage_type`` 为空表示全部伤害，否则只匹配 WEAPON / STRATEGY。
    ``skill_types``（2026-12-20，奇兵间道口径）为空表示全部伤害来源，
    否则只对指定战法类型（ACTIVE / ASSAULT / PASSIVE / COMMAND / TROOP /
    FORMATION）战法造成的伤害生效——按来源战法 runtime 的 skill_type 匹配；
    普攻 / 持续伤害等无来源战法的伤害不匹配任何非空集合（普攻限定请用
    ``requirement="normal_attack"``）。
    """

    rate: float
    # 叠加层数（1 = 未叠加）。单实例累加模式会累加 rate 并递增本字段，供战报显示"（N 层）"。
    stacks: int = 1
    # 可选：只对指定伤害类型生效；None 表示兵刃/谋略都生效。
    damage_type: DamageType | None = None
    # 可选生效条件（2026-11-21，功不唐捐口径）："inherit_skill" = 只对持有者
    # 自带槽（INHERENT）战法造成的伤害生效；仅 OUTGOING 侧状态支持。
    # "normal_attack"（2026-11-24，至柔动刚口径）= 只对普通攻击来源的伤害
    # 生效（含连击第二击与额外普攻；突击 / 反击 / 持续伤害不匹配）。
    # "continuous"（2026-12-26，锋啸口径）= 只对持续性状态伤害（DOT）生效；
    # 仅 INCOMING 侧状态支持。
    requirement: str | None = None
    # 可选：只对指定战法类型（SkillType 名）战法造成的伤害生效；空元组 =
    # 不限（2026-12-20，奇兵间道口径）。
    skill_types: tuple[str, ...] = ()
    # v4.96（围师必阙）：每回合线性衰减比例（0 = 不衰减）。生效幅度 =
    # rate × max(0, 1 − round_decay × 经过回合数)；经过回合数从施加回合
    # 起算（施加当回合 = 0）。围师必阙 39% 递减 1/3：39% → 26% → 13% → 0。
    round_decay: float = 0.0
    # v5.08（奉令护蜀）：命中即消耗——下一次匹配本状态过滤条件的伤害
    # 结算后，整个状态（含全部叠层）移除。"下次普攻增伤/下次受到伤害
    # 减免"型一次性蓄力；消费只认实际损兵 > 0 的伤害（全额抵御不消耗）。
    consume_on_hit: bool = False
    # v5.10（百战无怯）：叠层归属组——同 state_id 多来源叠层时，本战法的
    # 层独立成组：instance 计数只数同组、remove_state 掉层只掉本组
    # （避免误伤其他来源的 incoming_down 层）。None = 不分组（跨来源
    # 统一计数，既有行为）。
    stack_group: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.rate, bool) or not isinstance(self.rate, (int, float)):
            raise TypeError("rate must be an int or float")
        value = float(self.rate)
        if not math.isfinite(value):
            raise ValueError("rate must be finite")
        if value <= -1.0:
            raise ValueError("rate must be greater than -1.0")
        object.__setattr__(self, "rate", value)
        if isinstance(self.stacks, bool) or not isinstance(self.stacks, int):
            raise TypeError("stacks must be an int")
        if self.stacks < 1:
            raise ValueError("stacks must be >= 1")
        if self.damage_type is not None and not isinstance(
            self.damage_type, DamageType
        ):
            raise TypeError("damage_type must be DamageType or None")
        if self.requirement not in (None, "inherit_skill", "normal_attack", "continuous"):
            raise ValueError(
                "requirement must be 'inherit_skill', 'normal_attack',"
                " 'continuous' or None"
            )
        _skill_type_names = frozenset(t.value for t in SkillType)
        _normalized: list[str] = []
        for raw in self.skill_types:
            name = str(getattr(raw, "value", raw)).upper()
            if name not in _skill_type_names:
                raise ValueError(
                    "skill_types entries must be SkillType names"
                    f" ({sorted(_skill_type_names)}), got {name!r}"
                )
            if name not in _normalized:
                _normalized.append(name)
        object.__setattr__(self, "skill_types", tuple(_normalized))
        if not isinstance(self.consume_on_hit, bool):
            raise TypeError("consume_on_hit must be a bool")
        if self.stack_group is not None and (
            not isinstance(self.stack_group, str) or not self.stack_group.strip()
        ):
            raise ValueError("stack_group must be a non-blank str or None")


@dataclass(frozen=True, slots=True)
class FlatReductionParams(StateRuntimeParams):
    """固定减伤参数（v5.35，祝福）：``amount`` 为点数（10 = 减 10 点）。

    语义固定为「受到普通攻击时减少 amount 点伤害」：只在普通攻击来源的
    伤害结算时生效（见 ArenaDamageRuleProvider 的 FLAT_REDUCTION 条目）。
    """

    amount: float

    def __post_init__(self) -> None:
        if isinstance(self.amount, bool) or not isinstance(
            self.amount, (int, float)
        ):
            raise TypeError("amount must be an int or float")
        value = float(self.amount)
        if not math.isfinite(value) or value < 0:
            raise ValueError("amount must be a nonnegative finite number")
        object.__setattr__(self, "amount", value)


@dataclass(frozen=True, slots=True)
class StrategyImmunityParams(StateRuntimeParams):
    """谋略伤害免疫参数（v5.35，荣光）：``chance`` 为每次伤害的免疫几率。

    与规避同待遇：必中 / 无来源伤害不掷点（引擎 resolve_hit 内判定）。
    """

    chance: float

    def __post_init__(self) -> None:
        if isinstance(self.chance, bool) or not isinstance(
            self.chance, (int, float)
        ):
            raise TypeError("chance must be an int or float")
        value = float(self.chance)
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError("chance must be within [0, 1]")
        object.__setattr__(self, "chance", value)


@dataclass(frozen=True, slots=True)
class StrategemDamageUpParams(StateRuntimeParams):
    """奇谋伤害提高参数（v5.35 契约 C4，长虑）：``rate`` 为相对加成。

    乘在持有者造成的奇谋（谋略会心）伤害倍率上：0.10 = 奇谋会心伤害
    ×1.10（引擎 resolve_critical 在谋略会心分支求和后相乘）。
    """

    rate: float

    def __post_init__(self) -> None:
        if isinstance(self.rate, bool) or not isinstance(self.rate, (int, float)):
            raise TypeError("rate must be an int or float")
        value = float(self.rate)
        if not math.isfinite(value) or value < 0:
            raise ValueError("rate must be a nonnegative finite number")
        object.__setattr__(self, "rate", value)


def register_arena_state_definitions(registry) -> None:
    """把框架自有的增减伤状态注册进当前战斗的状态表。"""

    for state_id, name in _STATE_NAMES.items():
        registry.register_definition(
            StateDefinition(
                state_id=state_id,
                name=name,
                tags=frozenset({"ARENA_MODIFIER"}),
                runtime_params_type=ArenaModifierParams,
            )
        )
    # v5.35（装备特技）：祝福 / 荣光 / 奇谋伤害提高三个独立参数型状态。
    registry.register_definition(
        StateDefinition(
            state_id=ARENA_FLAT_REDUCTION_STATE_ID,
            name="受到普通攻击伤害减少",
            tags=frozenset({"ARENA_MODIFIER"}),
            runtime_params_type=FlatReductionParams,
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=ARENA_STRATEGY_IMMUNITY_STATE_ID,
            name="谋略伤害免疫",
            tags=frozenset({"ARENA_MODIFIER"}),
            runtime_params_type=StrategyImmunityParams,
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=ARENA_STRATEGEM_DAMAGE_UP_STATE_ID,
            name="奇谋伤害提高",
            tags=frozenset({"ARENA_MODIFIER"}),
            runtime_params_type=StrategemDamageUpParams,
        )
    )


# 护卫状态（v5.09 舍身卫主）：持有者即将受到伤害时，目标转移给护卫来源。
ESCORT_STATE_ID = "escort"


@dataclass(frozen=True, slots=True)
class EscortStateParams(StateRuntimeParams):
    """护卫状态参数（v5.09 舍身卫主，用户三轮裁决口径）。

    - 防御判定顺序（同一目标）＝规避 → 护卫 → 抵御：规避成功则无伤害
      事件（护卫不参与、不消耗）；规避失效后由引擎 damage_system 的两段
      编排咨询重定向器（make_escort_damage_redirector），护卫有效即把
      伤害目标转移为护卫来源；护卫无效才轮到原目标抵御。
    - 转移视作一次新的伤害事件：对护卫来源重新走完整防御判定（规避→
      抵御）与结算（增减伤/警戒/属性全按护卫来源）；必中只压制规避/
      抵御，对转移本身无效；一次伤害只转移一次（单跳）。
    - ``protector_id``：哨兵 ``"__applier__"`` → 状态实例的 source_id
      （镜像 guard 的施加者解析）。
    - ``redirect_damage_types``：转移的伤害类型范围（DamageType 元组）；
      None = 全部伤害类型都转移。
    """

    protector_id: str
    redirect_damage_types: tuple | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.protector_id, str) or not self.protector_id.strip():
            raise ValueError("protector_id must be a non-empty string")
        if self.redirect_damage_types is not None:
            if not isinstance(self.redirect_damage_types, tuple):
                raise TypeError(
                    "redirect_damage_types must be a tuple of DamageType or None"
                )
            for item in self.redirect_damage_types:
                if not isinstance(item, DamageType):
                    raise TypeError(
                        "redirect_damage_types items must be DamageType"
                    )


def register_escort_state_definition(registry) -> None:
    """把护卫状态注册进当前战斗的状态表（v5.09 舍身卫主）。"""

    registry.register_definition(
        StateDefinition(
            state_id=ESCORT_STATE_ID,
            name="护卫",
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=EscortStateParams,
        )
    )


def make_escort_damage_redirector(systems):
    """护卫伤害目标重定向器（v5.09 舍身卫主）。

    返回 ``(context, request) -> str | None``：目标身上生效中的护卫状态
    命中本伤害类型（``redirect_damage_types``，None = 全部）时返回护卫
    来源单位 id；护卫来源阵亡 / 即攻击者本人 / 即目标本人时不转移。
    builder 注入 damage_system（set_damage_target_redirector），引擎在
    规避掷点之后、抵御之前咨询（规避成功则不咨询，护卫不触发）。
    """

    policy = getattr(systems, "state_effectiveness_policy", None)

    def _redirect(context, request):
        if policy is None:
            return None
        target_id = getattr(request, "target_id", None)
        if not target_id:
            return None
        request_type = getattr(request, "damage_type", None)
        for instance in policy.effective_instances(
            context, target_id, ESCORT_STATE_ID
        ):
            params = instance.runtime_params
            if not isinstance(params, EscortStateParams):
                continue
            scoped = params.redirect_damage_types
            if scoped is not None and request_type not in scoped:
                continue
            protector_id = params.protector_id
            if protector_id == "__applier__":
                protector_id = instance.source_id or ""
            if (
                not protector_id
                or protector_id == target_id
                or protector_id == getattr(request, "source_id", None)
            ):
                continue
            protector = context.get_unit(protector_id)
            if protector is None or not protector.is_alive:
                continue
            return protector_id
        return None

    return _redirect


def _contribution(
    *,
    phase: DamageModifierPhase,
    kind: DamageModifierKind,
    operand: float,
    source: RuleContributionSource,
    order_key: str,
) -> DamageModifierContribution:
    return DamageModifierContribution(
        phase=phase,
        kind=kind,
        operation=DamageModifierOperation.MULTIPLY_FACTOR,
        operand=operand,
        source=source,
        order_key=order_key,
    )


def _application_sequence(instance) -> int | None:
    """状态施加顺序（与引擎 ``state_ordering`` 的回退口径一致）。"""
    if instance.application_sequence:
        return int(instance.application_sequence)
    value = instance.instance_id
    if value.startswith("state-"):
        value = value[6:]
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _effective_special_states(context, policy, owner_id):
    """遍历单位身上生效中的通用特殊状态（鸭子类型读 ``special_effects``）。

    返回 ``(instance, effects)`` 迭代；``policy`` 提供 ``evaluate_state``
    （StateEffectivenessPolicy）或 ``is_effective``（Stage11StateRuntime）。
    """

    if policy is None:
        return ()
    rows = []
    for instance in context.states.states_of(owner_id):
        effects = getattr(instance.runtime_params, "special_effects", None)
        if not effects:
            continue
        checker = getattr(policy, "is_effective", None)
        if checker is not None:
            if not checker(context, instance):
                continue
        elif not policy.evaluate_state(context, instance).effective:
            continue
        rows.append((instance, effects))
    return rows


def _rate_effect_damage_matches(effect, request) -> bool:
    """``damage_rate_taken_up`` 的伤害过滤（v4.79）：WEAPON / STRATEGY 按
    伤害性质匹配，NORMAL_ATTACK 按伤害来源（普攻）匹配，缺省不限类型
    （无属性伤害同样生效——它有伤害率）。"""

    effect_type = getattr(effect, "damage_type", None)
    if effect_type is None:
        return True
    normalized = str(getattr(effect_type, "value", effect_type)).upper()
    if normalized == "NORMAL_ATTACK":
        source_type = getattr(request, "source_type", None)
        source_value = str(
            getattr(source_type, "value", source_type) or ""
        ).upper()
        return source_value == "NORMAL_ATTACK"
    request_value = str(
        getattr(request.damage_type, "value", request.damage_type) or ""
    ).upper()
    return normalized == request_value


def make_damage_rate_bonus_resolver(systems):
    """伤害率加成解析器（v4.79 虎嗔 ``damage_rate_taken_up``）。

    返回 ``(context, request) -> float``：目标身上生效中的特殊状态里全部
    ``damage_rate_taken_up`` 效果的 rate 总和（instance 叠层每层一个实例，
    每层贡献一份 rate）。有效性策略与 ``damage_taken_up`` 同一套（伪报 /
    威慑 / 失效中不参与）。builder 注入 ``damage_system``，引擎把它与伤害
    率**加减**后统一缩放（再照常乘会心 / 增减伤，不进增减伤池）。
    """

    policy = getattr(systems, "state_effectiveness_policy", None)

    def _resolve(context, request) -> float:
        if policy is None:
            return 0.0
        total = 0.0
        for _instance, effects in _effective_special_states(
            context, policy, request.target_id
        ):
            for effect in effects:
                if getattr(effect, "kind", None) != EFFECT_DAMAGE_RATE_TAKEN_UP:
                    continue
                if not _rate_effect_damage_matches(effect, request):
                    continue
                total += float(getattr(effect, "rate", 0.0) or 0.0)
        return total

    return _resolve


def _resolve_damage_source_runtime(context, request):
    """按伤害请求解析来源战法运行时（skill_type / skill_slot 过滤用）。

    普攻等无 ``source_skill_id`` 的伤害返回 None；同一战法 ID 命中多个
    运行时时取第一个。
    """

    if context is None:
        return None
    skill_id = getattr(request, "source_skill_id", None)
    source_id = getattr(request, "source_id", None)
    if not skill_id or not source_id:
        return None
    for runtime in context.skill_runtimes.values():
        if runtime.owner_id != source_id:
            continue
        if runtime.definition.skill_id == skill_id:
            return runtime
    return None


class ArenaDamageRuleProvider:
    """组合在引擎状态规则提供器之前的框架伤害规则提供器。"""

    provider_key = "arena_damage_rules"

    def __init__(
        self,
        *,
        counter_matrix: dict[tuple[str, str], float] | None = None,
        base_provider=None,
    ) -> None:
        self._base = base_provider or StateDamageRuleProvider(())
        self._counter = dict(counter_matrix or {})
        self._systems = None

    def bind(self, systems) -> None:
        """绑定组合根（用于读取状态生效性策略）。"""

        self._systems = systems

    def collect(self, context, request) -> DamageRuleCollection:
        base = self._base.collect(context, request)
        extras = self._modifier_contributions(context, request)
        if not extras:
            return base
        return DamageRuleCollection(
            prevention_contributions=base.prevention_contributions,
            hit_contributions=base.hit_contributions,
            formula_policy_contributions=base.formula_policy_contributions,
            modifier_contributions=base.modifier_contributions + tuple(extras),
        )

    # ------------------------------------------------------------------ 内部
    def _source(self, owner_id, *, origin_key, skill_id=None, state=None):
        return RuleContributionSource(
            owner_id=owner_id,
            applied_by_unit_id=None if state is None else state.source_id,
            source_skill_id=skill_id if state is None else state.source_skill_id,
            source_state_id=None if state is None else state.state_id,
            source_state_instance_id=None if state is None else state.instance_id,
            origin_key=origin_key,
            # 最终减伤有序结算（2026-11-24）：条目按（来源战法类型档位，施加
            # 先后）逐条前进，状态来源的条目带上这两项排序信息。
            source_skill_type=(
                None if state is None else (state.source_skill_type or None)
            ),
            application_sequence=(
                None if state is None else _application_sequence(state)
            ),
        )

    def _special_state_contributions(self, context, request, policy):
        """通用特殊状态伤害贡献：``damage_dealt_up``（来源侧）/ ``damage_taken_up``
        / ``damage_received_down``（目标侧）→ OUTGOING / INCOMING 代数池，
        线性叠加。``damage_type`` 过滤：WEAPON / STRATEGY 按伤害性质匹配，
        NORMAL_ATTACK 按伤害来源（普攻）匹配。"""

        items: list[DamageModifierContribution] = []
        rows = (
            (
                (request.source_id, "damage_dealt_up", DamageModifierPhase.OUTGOING,
                 DamageModifierKind.OUTGOING_INCREASE, "up", "special_dealt"),
            )
            if not getattr(request, "sourceless", False)
            else ()
        ) + (
            (request.target_id, "damage_taken_up", DamageModifierPhase.INCOMING,
             DamageModifierKind.INCOMING_INCREASE, "up", "special_taken"),
            (request.target_id, "damage_received_down", DamageModifierPhase.INCOMING,
             DamageModifierKind.INCOMING_REDUCTION, "down", "special_taken_down"),
        )
        for owner_id, effect_kind, phase, kind, operand_of, order_prefix in rows:
            for instance, effects in _effective_special_states(
                context, policy, owner_id
            ):
                for effect in effects:
                    if getattr(effect, "kind", None) != effect_kind:
                        continue
                    if not self._effect_damage_filter_matches(
                        effect, request, context
                    ):
                        continue
                    rate = float(getattr(effect, "rate", 0.0) or 0.0)
                    if rate == 0:
                        continue
                    operand = (
                        1.0 + rate if operand_of == "up" else max(0.0, 1.0 - rate)
                    )
                    items.append(
                        _contribution(
                            phase=phase,
                            kind=kind,
                            operand=operand,
                            source=self._source(
                                instance.owner_id,
                                origin_key=(
                                    f"arena:{instance.instance_id}:{order_prefix}"
                                ),
                                state=instance,
                            ),
                            order_key=f"{order_prefix}:{instance.instance_id}",
                        )
                    )
        return items

    @staticmethod
    def _effect_damage_filter_matches(effect, request, context=None) -> bool:
        """效果伤害过滤：WEAPON / STRATEGY 匹配伤害性质，NORMAL_ATTACK
        匹配伤害来源（普攻）；可选 skill_type / skill_slot 过滤匹配伤害
        来源战法（按 ``request.source_skill_id`` 解析来源单位的战法运行时，
        普攻等无来源战法的伤害不匹配）。"""

        effect_type = getattr(effect, "damage_type", None)
        if effect_type is not None:
            normalized = str(getattr(effect_type, "value", effect_type)).upper()
            if normalized == "NORMAL_ATTACK":
                source_type = getattr(request, "source_type", None)
                source_value = str(
                    getattr(source_type, "value", source_type) or ""
                ).upper()
                if source_value != "NORMAL_ATTACK":
                    return False
            else:
                request_value = str(
                    getattr(request.damage_type, "value", request.damage_type)
                    or ""
                ).upper()
                if normalized != request_value:
                    return False

        skill_type = getattr(effect, "skill_type", None)
        skill_slot = getattr(effect, "skill_slot", None)
        if skill_type is None and skill_slot is None:
            return True
        runtime = _resolve_damage_source_runtime(context, request)
        if runtime is None:
            return False
        if skill_type is not None:
            runtime_type = str(
                getattr(
                    runtime.definition.skill_type,
                    "value",
                    runtime.definition.skill_type,
                )
            )
            if runtime_type != skill_type:
                return False
        if skill_slot is not None:
            slot_value = (
                int(runtime.skill_slot) if runtime.skill_slot is not None else None
            )
            slot_kind = (
                None
                if slot_value is None
                else ("INHERENT" if slot_value == 0 else "CARRIED")
            )
            if skill_slot != slot_kind:
                return False
        return True

    def _modifier_contributions(self, context, request) -> list[DamageModifierContribution]:
        items: list[DamageModifierContribution] = []
        sourceless = bool(getattr(request, "sourceless", False))

        # 1) 兵种克制（无来源伤害：施加者侧一律不参与）
        source = context.units.get(request.source_id)
        target = context.units.get(request.target_id)
        if (
            not sourceless
            and source is not None
            and target is not None
            and source.troop_type is not None
            and target.troop_type is not None
        ):
            multiplier = self._counter.get(
                (source.troop_type.value, target.troop_type.value), 1.0
            )
            if multiplier != 1.0:
                items.append(
                    _contribution(
                        phase=DamageModifierPhase.COUNTER,
                        kind=DamageModifierKind.COUNTER_ADJUSTMENT,
                        operand=multiplier,
                        source=self._source(
                            request.source_id, origin_key="arena:troop_counter"
                        ),
                        order_key=_COUNTER_ORDER,
                    )
                )

        # 2) 状态型一般/最终增减伤
        systems = self._systems
        if systems is None:
            return items
        policy = getattr(systems, "state_effectiveness_policy", None)
        if policy is None:
            return items

        def state_rates(owner_id: str, state_id: str) -> list[tuple[object, float]]:
            rows: list[tuple[object, float]] = []
            for instance in policy.effective_instances(context, owner_id, state_id):
                params = instance.runtime_params
                if isinstance(params, ArenaModifierParams):
                    if (
                        params.damage_type is not None
                        and params.damage_type != request.damage_type
                    ):
                        continue
                    if (
                        params.requirement == "normal_attack"
                        and not _is_normal_attack_request(request)
                    ):
                        # 只对普通攻击来源的伤害生效（至柔动刚口径）。
                        continue
                    if params.requirement == "continuous" and (
                        getattr(request, "source_type", None)
                        is not DamageSourceType.CONTINUOUS
                    ):
                        # 只对持续性状态伤害生效（锋啸口径）。
                        continue
                    if params.requirement == "inherit_skill":
                        # 只对持有者自带槽战法造成的伤害生效（功不唐捐口径）。
                        runtime = _resolve_damage_source_runtime(context, request)
                        if runtime is None or int(runtime.skill_slot) != 0:
                            continue
                    if params.skill_types:
                        # 只对指定战法类型战法造成的伤害生效（奇兵间道口径）。
                        # 普攻 / 持续伤害（DOT）等非战法伤害不匹配任何非空集合：
                        # 持续伤害 tick 虽可能带施加战法的 source_skill_id，
                        # 官方口径里它是持续伤害而非"战法造成的伤害"，显式排除。
                        _source_type = getattr(request, "source_type", None)
                        if str(
                            getattr(_source_type, "value", _source_type) or ""
                        ).upper() == "CONTINUOUS":
                            continue
                        runtime = _resolve_damage_source_runtime(context, request)
                        if runtime is None:
                            continue
                        source_type = getattr(
                            runtime.definition, "skill_type", None
                        )
                        type_name = str(
                            getattr(source_type, "value", source_type) or ""
                        ).upper()
                        if type_name not in params.skill_types:
                            continue
                    effective_rate = params.rate
                    if getattr(params, "round_decay", 0.0):
                        # v4.96（围师必阙）：触发后每回合线性递减。
                        elapsed = max(
                            0, context.current_round - instance.applied_round
                        )
                        effective_rate = params.rate * max(
                            0.0, 1.0 - params.round_decay * elapsed
                        )
                    rows.append((instance, effective_rate))
            return rows

        def add_pair(
            *,
            owner_id: str,
            up_id: str,
            down_id: str,
            phase: DamageModifierPhase,
            up_kind: DamageModifierKind,
            down_kind: DamageModifierKind,
            order_prefix: str,
            absolute: bool = False,
        ) -> None:
            for instance, rate in state_rates(owner_id, up_id):
                if rate == 0:
                    continue
                magnitude = abs(rate) if absolute else rate
                items.append(
                    _contribution(
                        phase=phase,
                        kind=up_kind,
                        operand=1.0 + magnitude,
                        source=self._source(
                            instance.owner_id,
                            origin_key=f"arena:{instance.instance_id}:{order_prefix}",
                            state=instance,
                        ),
                        order_key=f"{order_prefix}:{instance.instance_id}",
                    )
                )
            for instance, rate in state_rates(owner_id, down_id):
                if rate == 0:
                    continue
                magnitude = abs(rate) if absolute else rate
                items.append(
                    _contribution(
                        phase=phase,
                        kind=down_kind,
                        operand=max(0.0, 1.0 - magnitude),
                        source=self._source(
                            instance.owner_id,
                            origin_key=f"arena:{instance.instance_id}:{order_prefix}",
                            state=instance,
                        ),
                        order_key=f"{order_prefix}:{instance.instance_id}",
                    )
                )

        if not sourceless:
            add_pair(
                owner_id=request.source_id,
                up_id=ARENA_OUTGOING_UP_STATE_ID,
                down_id=ARENA_OUTGOING_DOWN_STATE_ID,
                phase=DamageModifierPhase.OUTGOING,
                up_kind=DamageModifierKind.OUTGOING_INCREASE,
                down_kind=DamageModifierKind.OUTGOING_REDUCTION,
                order_prefix="outgoing",
            )
        add_pair(
            owner_id=request.target_id,
            up_id=ARENA_INCOMING_UP_STATE_ID,
            down_id=ARENA_INCOMING_DOWN_STATE_ID,
            phase=DamageModifierPhase.INCOMING,
            up_kind=DamageModifierKind.INCOMING_INCREASE,
            down_kind=DamageModifierKind.INCOMING_REDUCTION,
            order_prefix="incoming",
        )
        if not sourceless:
            add_pair(
                owner_id=request.source_id,
                up_id=ARENA_FINAL_UP_STATE_ID,
                down_id=ARENA_FINAL_DOWN_STATE_ID,
                phase=DamageModifierPhase.SINGLE_HIT,
                up_kind=DamageModifierKind.FINAL_INCREASE,
                down_kind=DamageModifierKind.FINAL_REDUCTION,
                order_prefix="final",
                absolute=True,
            )

        # 2.4) 通用特殊状态效果：受到/造成伤害增加（damage_taken_up /
        # damage_dealt_up）。与 arena 增减伤状态同池线性叠加，按伤害类型匹配。
        items.extend(
            self._special_state_contributions(context, request, policy)
        )

        add_pair(
            owner_id=request.target_id,
            up_id=ARENA_FINAL_INCOMING_UP_STATE_ID,
            down_id=ARENA_FINAL_INCOMING_DOWN_STATE_ID,
            phase=DamageModifierPhase.SINGLE_HIT,
            up_kind=DamageModifierKind.FINAL_INCOMING_INCREASE,
            down_kind=DamageModifierKind.FINAL_INCOMING_REDUCTION,
            order_prefix="final_incoming",
            absolute=True,
        )

        # 2.45) 固定减伤（v5.35，祝福）：持有者受到普通攻击来源的伤害时
        # 减少 amount 点——引擎 FLAT_REDUCTION / SUBTRACT_FLAT 通道，在最终池
        # 之后按点数直减（最低 0）。source_types 过滤在引擎准入处再验一次。
        for instance in policy.effective_instances(
            context, request.target_id, ARENA_FLAT_REDUCTION_STATE_ID
        ):
            if not isinstance(instance.runtime_params, FlatReductionParams):
                continue
            items.append(
                DamageModifierContribution(
                    phase=DamageModifierPhase.SINGLE_HIT,
                    kind=DamageModifierKind.FLAT_REDUCTION,
                    operation=DamageModifierOperation.SUBTRACT_FLAT,
                    operand=float(instance.runtime_params.amount),
                    source=self._source(
                        instance.owner_id,
                        origin_key=f"arena:{instance.instance_id}:flat_reduction",
                        state=instance,
                    ),
                    order_key=f"flat_reduction:{instance.instance_id}",
                    source_types=frozenset({DamageSourceType.NORMAL_ATTACK}),
                )
            )

        # 2.5) 伤害延后结算拆分条目（通用特殊状态原语 damage_deferral，象兵
        # 口径，2026-11-24）：作为最终减伤序列里的一条，走到它时按当前伤害值
        # 拆出 rate 记入延后账本；排在它后面的条目只作用于即时结算的剩余
        # 部分，拆分本身不参与看破。
        for instance, effects in _effective_special_states(
            context, policy, request.target_id
        ):
            for effect in effects:
                if getattr(effect, "kind", None) != EFFECT_DAMAGE_DEFERRAL:
                    continue
                rate = float(effect.rate or 0.0)
                if rate <= 0.0:
                    continue

                def on_deferred(ctx, amount, _instance=instance, _effect=effect):
                    record_deferred_damage(ctx, _instance, _effect, amount)

                items.append(
                    DamageModifierContribution(
                        phase=DamageModifierPhase.SINGLE_HIT,
                        kind=DamageModifierKind.FINAL_INCOMING_DEFERRAL,
                        operation=DamageModifierOperation.MULTIPLY_FACTOR,
                        operand=max(0.0, 1.0 - rate),
                        source=self._source(
                            instance.owner_id,
                            origin_key=f"arena:{instance.instance_id}:deferral",
                            state=instance,
                        ),
                        order_key=f"deferral:{instance.instance_id}",
                        on_applied=on_deferred,
                    )
                )

        # 旧式有符号状态（程序化构造的运行时仍可能直接使用）。
        for instance, rate in (
            state_rates(request.source_id, ARENA_OUTGOING_MOD_STATE_ID)
            if not sourceless
            else []
        ):
            if rate == 0:
                continue
            items.append(
                _contribution(
                    phase=DamageModifierPhase.OUTGOING,
                    kind=(
                        DamageModifierKind.OUTGOING_INCREASE
                        if rate > 0
                        else DamageModifierKind.OUTGOING_REDUCTION
                    ),
                    operand=1.0 + rate,
                    source=self._source(
                        instance.owner_id,
                        origin_key=f"arena:{instance.instance_id}:outgoing",
                        state=instance,
                    ),
                    order_key=f"outgoing:{instance.instance_id}",
                )
            )

        for instance, rate in state_rates(
            request.target_id, ARENA_INCOMING_MOD_STATE_ID
        ):
            if rate == 0:
                continue
            items.append(
                _contribution(
                    phase=DamageModifierPhase.INCOMING,
                    kind=(
                        DamageModifierKind.INCOMING_INCREASE
                        if rate > 0
                        else DamageModifierKind.INCOMING_REDUCTION
                    ),
                    operand=1.0 + rate,
                    source=self._source(
                        instance.owner_id,
                        origin_key=f"arena:{instance.instance_id}:incoming",
                        state=instance,
                    ),
                    order_key=f"incoming:{instance.instance_id}",
                )
            )

        for instance, rate in (
            state_rates(request.source_id, ARENA_FINAL_MOD_STATE_ID)
            if not sourceless
            else []
        ):
            if rate == 0:
                continue
            magnitude = abs(rate)
            items.append(
                _contribution(
                    phase=DamageModifierPhase.SINGLE_HIT,
                    kind=(
                        DamageModifierKind.FINAL_INCREASE
                        if rate > 0
                        else DamageModifierKind.FINAL_REDUCTION
                    ),
                    operand=(
                        1.0 + magnitude
                        if rate > 0
                        else max(0.0, 1.0 - magnitude)
                    ),
                    source=self._source(
                        instance.owner_id,
                        origin_key=f"arena:{instance.instance_id}:final",
                        state=instance,
                    ),
                    order_key=f"{_FINAL_STATE_ORDER}:{instance.instance_id}",
                )
            )

        # 3) 技能伤害段自带的最终增减伤（调度器在施放该段期间设置标记；
        # 无来源伤害不读施加者的段级增减伤）
        active_rate = context.metadata.get("arena_active_final_rate")
        if (
            not sourceless
            and isinstance(active_rate, (int, float))
            and not isinstance(active_rate, bool)
            and float(active_rate) != 0.0
        ):
            magnitude = abs(float(active_rate))
            items.append(
                _contribution(
                    phase=DamageModifierPhase.SINGLE_HIT,
                    kind=(
                        DamageModifierKind.FINAL_INCREASE
                        if active_rate > 0
                        else DamageModifierKind.FINAL_REDUCTION
                    ),
                    operand=(
                        1.0 + magnitude
                        if active_rate > 0
                        else max(0.0, 1.0 - magnitude)
                    ),
                    source=self._source(
                        request.source_id,
                        origin_key="arena:skill_final",
                        skill_id=request.source_skill_id,
                    ),
                    order_key=_SKILL_FINAL_ORDER,
                )
            )

        return items

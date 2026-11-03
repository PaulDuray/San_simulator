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
from sgs_v2.battle_core.enums import DamageType  # noqa: E402
from sgs_v2.battle_core.state_definition import StateDefinition  # noqa: E402
from sgs_v2.battle_core.state_runtime_params import StateRuntimeParams  # noqa: E402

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


@dataclass(frozen=True, slots=True)
class ArenaModifierParams(StateRuntimeParams):
    """增减伤状态参数：``rate`` 为幅度（0.2 = 20%）。

    方向由 state_id 决定：
    - ``*_up``：伤害 ×(1 + rate)
    - ``*_down``：伤害 ×(1 - rate)
    - 四个最终方向（final / final_incoming）统一按 ``abs(rate)`` 进入最终池。
    旧式 ``arena_*_mod`` 仍接受有符号 rate（正=增加、负=降低）。
    ``damage_type`` 为空表示全部伤害，否则只匹配 WEAPON / STRATEGY。
    """

    rate: float
    # 叠加层数（1 = 未叠加）。单实例累加模式会累加 rate 并递增本字段，供战报显示"（N 层）"。
    stacks: int = 1
    # 可选：只对指定伤害类型生效；None 表示兵刃/谋略都生效。
    damage_type: DamageType | None = None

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
        )

    def _modifier_contributions(self, context, request) -> list[DamageModifierContribution]:
        items: list[DamageModifierContribution] = []

        # 1) 兵种克制
        source = context.units.get(request.source_id)
        target = context.units.get(request.target_id)
        if (
            source is not None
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
                    rows.append((instance, params.rate))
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

        # 旧式有符号状态（程序化构造的运行时仍可能直接使用）。
        for instance, rate in state_rates(
            request.source_id, ARENA_OUTGOING_MOD_STATE_ID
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

        for instance, rate in state_rates(
            request.source_id, ARENA_FINAL_MOD_STATE_ID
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

        # 3) 技能伤害段自带的最终增减伤（调度器在施放该段期间设置标记）
        active_rate = context.metadata.get("arena_active_final_rate")
        if (
            isinstance(active_rate, (int, float))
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

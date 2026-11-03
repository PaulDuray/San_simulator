# -*- coding:utf-8 -*-
"""activation_rules - 技能发动率增减状态。

引擎内部已有 ``runtime_activation_rate_bonus`` 状态，但其参数是有符号
``amount``，且只接受 ACTIVE / ASSAULT。框架对外提供两个方向明确的状态：

- ``arena_activation_up``  技能发动率增加
- ``arena_activation_down`` 技能发动率降低

JSON 中的 ``rate`` 始终是正数幅度，方向由 state_id 决定。发动率的最终计算
仍遵循引擎公式：``clamp(定义发动率 + 所有加成, 0, 1)``。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.skill_definition import SkillType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillRuntime, SkillSlot  # noqa: E402
from sgs_v2.battle_core.state_definition import StateDefinition  # noqa: E402
from sgs_v2.battle_core.state_modifiers import (  # noqa: E402
    ACTIVATION_RATE_BONUS_STATE_ID,
    ActivationRateBonusParams,
)
from sgs_v2.battle_core.state_runtime_params import StateRuntimeParams  # noqa: E402

ARENA_ACTIVATION_UP_STATE_ID = "arena_activation_up"
ARENA_ACTIVATION_DOWN_STATE_ID = "arena_activation_down"

ARENA_ACTIVATION_INCREASE_STATE_IDS = frozenset({ARENA_ACTIVATION_UP_STATE_ID})
ARENA_ACTIVATION_REDUCTION_STATE_IDS = frozenset({ARENA_ACTIVATION_DOWN_STATE_ID})
ARENA_ACTIVATION_STATE_IDS = frozenset(
    ARENA_ACTIVATION_INCREASE_STATE_IDS | ARENA_ACTIVATION_REDUCTION_STATE_IDS
)

_STATE_NAMES = {
    ARENA_ACTIVATION_UP_STATE_ID: "技能发动率增加",
    ARENA_ACTIVATION_DOWN_STATE_ID: "技能发动率降低",
}


@dataclass(frozen=True, slots=True)
class ArenaActivationRateParams(StateRuntimeParams):
    """技能发动率增减参数。

    ``rate`` 是正数幅度（0.1 = 10 个百分点）；``skill_type=None`` 表示
    ACTIVE 与 ASSAULT 都生效；``skill_slot=None`` 表示所有战法槽位都生效。
    """

    rate: float
    skill_type: SkillType | None = None
    skill_slot: SkillSlot | None = None

    def __post_init__(self) -> None:
        if isinstance(self.rate, bool) or not isinstance(self.rate, (int, float)):
            raise TypeError("rate must be an int or float")
        value = float(self.rate)
        if not math.isfinite(value):
            raise ValueError("rate must be finite")
        if value < 0.0:
            raise ValueError("rate must be >= 0.0")
        if value > 1.0:
            raise ValueError("rate must be <= 1.0")
        object.__setattr__(self, "rate", value)

        if self.skill_type is not None:
            if not isinstance(self.skill_type, SkillType):
                raise TypeError("skill_type must be SkillType or None")
            if self.skill_type not in (SkillType.ACTIVE, SkillType.ASSAULT):
                raise ValueError("activation rate only supports ACTIVE or ASSAULT")
        if self.skill_slot is not None and not isinstance(
            self.skill_slot, SkillSlot
        ):
            raise TypeError("skill_slot must be SkillSlot or None")

    def applies_to(self, runtime: SkillRuntime) -> bool:
        skill_type = runtime.definition.skill_type
        if skill_type not in (SkillType.ACTIVE, SkillType.ASSAULT):
            return False
        if self.skill_type is not None and self.skill_type != skill_type:
            return False
        if self.skill_slot is not None and self.skill_slot != runtime.skill_slot:
            return False
        return True


def register_activation_state_definitions(registry) -> None:
    """把技能发动率增减状态注册进当前战斗的状态表。"""

    for state_id, name in _STATE_NAMES.items():
        registry.register_definition(
            StateDefinition(
                state_id=state_id,
                name=name,
                tags=frozenset({"ARENA_ACTIVATION"}),
                runtime_params_type=ArenaActivationRateParams,
            )
        )


def effective_activation_rate(context, systems, runtime: SkillRuntime) -> float:
    """计算单次技能判定的有效发动率（包含引擎与框架的发动率状态）。

    注意：引擎的 ``SkillResolver`` 在解析效果时还会再检查一次发动率，
    框架调度器已经自行掷骰后会临时把该检查固定为 1.0，避免重复判定。
    """

    total = runtime.definition.activation_rate
    owner = context.units.get(runtime.owner_id)
    if owner is not None:
        total += (
            float(getattr(runtime.definition, "activation_bonus", 0.0) or 0.0)
            * float(getattr(owner, "advancement_stars", 0) or 0)
        )
    policy = systems.state_effectiveness_policy

    # 引擎内置的发动率状态（白马义从、虎豹骑、三势阵、受伤反击减发动率等）。
    for item in policy.effective_instances(
        context, runtime.owner_id, ACTIVATION_RATE_BONUS_STATE_ID
    ):
        params = item.runtime_params
        if not isinstance(params, ActivationRateBonusParams):
            continue
        if params.skill_type != runtime.definition.skill_type:
            continue
        if params.skill_slot is not None and params.skill_slot != runtime.skill_slot:
            continue
        total += params.amount

    # 框架的方向性状态。
    for state_id, sign in (
        (ARENA_ACTIVATION_UP_STATE_ID, 1.0),
        (ARENA_ACTIVATION_DOWN_STATE_ID, -1.0),
    ):
        for item in policy.effective_instances(
            context, runtime.owner_id, state_id
        ):
            params = item.runtime_params
            if isinstance(params, ArenaActivationRateParams) and params.applies_to(
                runtime
            ):
                total += sign * params.rate

    return min(1.0, max(0.0, total))

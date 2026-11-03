# -*- coding:utf-8 -*-
"""special_states - 框架自有特殊状态（明策 / 军令）。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.state_definition import StateDefinition  # noqa: E402
from sgs_v2.battle_core.state_runtime_params import StateRuntimeParams  # noqa: E402

MING_CE_STATE_ID = "ming_ce"
JUN_LING_STATE_ID = "jun_ling"
DEFENSE_PIERCE_RATE_STATE_ID = "defense_pierce_rate"

_STATE_NAMES = {
    MING_CE_STATE_ID: "明策",
    JUN_LING_STATE_ID: "军令",
    DEFENSE_PIERCE_RATE_STATE_ID: "破阵",
}


@dataclass(frozen=True, slots=True)
class DefensePierceRateParams(StateRuntimeParams):
    """【破阵】每层按比例无视目标对应防御属性。"""

    rate: float = 0.0

    def __post_init__(self) -> None:
        if isinstance(self.rate, bool) or not isinstance(
            self.rate, (int, float)
        ):
            raise TypeError("rate must be an int or float")
        value = float(self.rate)
        if not math.isfinite(value):
            raise ValueError("rate must be finite")
        if not 0.0 <= value <= 1.0:
            raise ValueError("rate must be between 0.0 and 1.0")
        object.__setattr__(self, "rate", value)


@dataclass(frozen=True, slots=True)
class MingCeStateParams(StateRuntimeParams):
    """【明策】触发准备战法时的概率（施加时按来源智力冻结）。"""

    probability: float

    def __post_init__(self) -> None:
        if isinstance(self.probability, bool) or not isinstance(
            self.probability, (int, float)
        ):
            raise TypeError("probability must be an int or float")
        value = float(self.probability)
        if not math.isfinite(value):
            raise ValueError("probability must be finite")
        if not 0.0 <= value <= 1.0:
            raise ValueError("probability must be between 0.0 and 1.0")
        object.__setattr__(self, "probability", value)


def register_special_state_definitions(registry) -> None:
    """把明策 / 军令注册进当前战斗的状态表。"""

    registry.register_definition(
        StateDefinition(
            state_id=MING_CE_STATE_ID,
            name=_STATE_NAMES[MING_CE_STATE_ID],
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=MingCeStateParams,
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=JUN_LING_STATE_ID,
            name=_STATE_NAMES[JUN_LING_STATE_ID],
            tags=frozenset({"ARENA_SPECIAL"}),
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=DEFENSE_PIERCE_RATE_STATE_ID,
            name=_STATE_NAMES[DEFENSE_PIERCE_RATE_STATE_ID],
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=DefensePierceRateParams,
        )
    )

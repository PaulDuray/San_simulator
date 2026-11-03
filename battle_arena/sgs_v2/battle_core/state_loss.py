from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .context import BattleContext
    from .state_instance import StateInstance


class StateLossKind(str, Enum):
    """Explicit state-loss conditions carried by one state instance."""

    HOLDER_TROOPS_BELOW = "HOLDER_TROOPS_BELOW"
    ROUND_START = "ROUND_START"


@dataclass(frozen=True, slots=True)
class StateLossCondition:
    kind: StateLossKind
    ratio: float | None = None
    round_no: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, StateLossKind):
            raise TypeError("kind must be a StateLossKind")
        if self.kind is StateLossKind.HOLDER_TROOPS_BELOW:
            if self.round_no is not None:
                raise ValueError("HOLDER_TROOPS_BELOW cannot carry round_no")
            if isinstance(self.ratio, bool) or not isinstance(
                self.ratio, (int, float)
            ):
                raise TypeError("HOLDER_TROOPS_BELOW requires a numeric ratio")
            value = float(self.ratio)
            if not math.isfinite(value):
                raise ValueError("loss-condition ratio must be finite")
            if not 0.0 <= value <= 1.0:
                raise ValueError("loss-condition ratio must be in [0, 1]")
            object.__setattr__(self, "ratio", value)
            return

        if self.kind is StateLossKind.ROUND_START:
            if self.ratio is not None:
                raise ValueError("ROUND_START cannot carry ratio")
            if isinstance(self.round_no, bool) or not isinstance(self.round_no, int):
                raise TypeError("ROUND_START requires an integer round_no")
            if self.round_no < 1:
                raise ValueError("ROUND_START round_no must be >= 1")
            return

        raise ValueError(f"unsupported loss-condition kind: {self.kind}")

    @classmethod
    def holder_troops_below(cls, ratio: float) -> "StateLossCondition":
        return cls(StateLossKind.HOLDER_TROOPS_BELOW, ratio=ratio)

    @classmethod
    def round_start(cls, round_no: int) -> "StateLossCondition":
        return cls(StateLossKind.ROUND_START, round_no=round_no)


def loss_condition_met(
    context: "BattleContext",
    instance: "StateInstance",
    condition: StateLossCondition,
) -> bool:
    """Pure condition check; physical removal remains a lifecycle concern."""

    if condition.kind is StateLossKind.HOLDER_TROOPS_BELOW:
        unit = context.units.get(instance.owner_id)
        if unit is None or not unit.is_alive:
            return False
        maximum = getattr(unit, "max_troops", None)
        if not isinstance(maximum, int) or isinstance(maximum, bool) or maximum <= 0:
            return False
        assert condition.ratio is not None
        return unit.troops < maximum * condition.ratio

    if condition.kind is StateLossKind.ROUND_START:
        assert condition.round_no is not None
        return context.current_round >= condition.round_no

    raise ValueError(f"unsupported loss-condition kind: {condition.kind}")


def state_loss_due(context: "BattleContext", instance: "StateInstance") -> bool:
    return any(
        loss_condition_met(context, instance, condition)
        for condition in instance.loss_conditions
    )

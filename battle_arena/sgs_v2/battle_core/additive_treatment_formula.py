"""Backward-compatible basis extension of the frozen ordinary treatment owner."""
from dataclasses import dataclass
from fractions import Fraction

from .stage9_integerization import ExactRatio
from .treatment_formula import (
    TreatmentFormulaSystem,
    TreatmentFormulaResult,
    TreatmentModifierSnapshot,
    _as_fraction,
    _ceil_fraction,
)


@dataclass(frozen=True, slots=True)
class AdditiveTreatmentFormulaResult(TreatmentFormulaResult):
    base_addition: ExactRatio = ExactRatio(0, 1)


class AdditiveTreatmentFormulaSystem(TreatmentFormulaSystem):
    """把“影响回复的额外变量”折算进回复系数。

    文档要求：回复受伤兵数/造成伤害等变量影响时，统一折算为回复系数。
    ``base_addition`` 是额外兵力值，等价的受影响回复系数为：

        effective_rate = rate × (1 + base_addition / (兵力回复 + 影响属性值))

    因此 ``(兵力回复 + 影响属性值 + base_addition) × rate`` 的数值结果保持不变，
    但语义上已经并入回复系数。
    """

    def calculate(
        self,
        *,
        rate: int | float | ExactRatio,
        source_troops: int,
        source_attribute: int | float = 0,
        modifiers: TreatmentModifierSnapshot | None = None,
        base_addition: int | float | ExactRatio = 0,
    ) -> AdditiveTreatmentFormulaResult:
        addition = _as_fraction(base_addition, "base_addition")
        if addition < 0:
            raise ValueError("base_addition must be >= 0")
        # Reuse all canonical validation and the complete default formula path.
        baseline = super().calculate(
            rate=rate,
            source_troops=source_troops,
            source_attribute=source_attribute,
            modifiers=modifiers,
        )
        if addition == 0:
            return AdditiveTreatmentFormulaResult(
                baseline.troop_recovery_value,
                baseline.source_attribute,
                baseline.nominal_recovery,
                baseline.advancement_multiplier,
            )

        snapshot = modifiers or TreatmentModifierSnapshot()
        rate_fraction = _as_fraction(rate, "rate")
        attribute_fraction = _as_fraction(source_attribute, "source_attribute")
        base = Fraction(baseline.troop_recovery_value, 1) + attribute_fraction
        raw = (base + addition) * rate_fraction * snapshot.advancement_multiplier
        return AdditiveTreatmentFormulaResult(
            baseline.troop_recovery_value,
            baseline.source_attribute,
            _ceil_fraction(raw),
            baseline.advancement_multiplier,
            ExactRatio(addition.numerator, addition.denominator),
        )


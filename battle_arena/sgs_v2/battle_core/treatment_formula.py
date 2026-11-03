from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from math import isfinite

from .stage9_integerization import ExactRatio
from .weapon_damage_formula import WeaponBaseDamageFormula


def _as_fraction(value: int | float | ExactRatio, field_name: str) -> Fraction:
    if isinstance(value, ExactRatio):
        return Fraction(value.numerator, value.denominator)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{field_name} must be an int, float, or ExactRatio")
    if not isfinite(float(value)):
        raise ValueError(f"{field_name} must be finite")
    return Fraction(Decimal(str(value)))


def _sum_pool(terms: tuple[ExactRatio, ...], field_name: str) -> Fraction:
    total = Fraction(1, 1)
    for term in terms:
        if not isinstance(term, ExactRatio):
            raise TypeError(f"{field_name} must contain ExactRatio values")
        total += Fraction(term.numerator, term.denominator)
    if total < 0:
        raise ValueError(f"{field_name} cannot produce a negative multiplier")
    return total


def _ceil_fraction(value: Fraction) -> int:
    if value <= 0:
        return 0
    return (value.numerator + value.denominator - 1) // value.denominator


@dataclass(frozen=True, slots=True)
class TreatmentModifierSnapshot:
    """治疗公式的进阶参数快照。

    文档口径：
        H = CEIL((兵力回复 + 影响属性值) × 回复系数 × (1 + 进阶数量 × 0.02))

    ``red_pool_multiplier`` 即 ``1 + 进阶数量 × 0.02``（无进阶数据时为 1）。
    ``source_side_deltas`` / ``target_side_deltas`` 仅为旧调用方兼容保留，
    新公式不再把它们作为独立乘区（文档要求统一折算进回复系数）。
    """

    source_side_deltas: tuple[ExactRatio, ...] = ()
    target_side_deltas: tuple[ExactRatio, ...] = ()
    red_pool_multiplier: ExactRatio = field(default_factory=lambda: ExactRatio(1, 1))

    def __post_init__(self) -> None:
        source = tuple(self.source_side_deltas)
        target = tuple(self.target_side_deltas)
        object.__setattr__(self, "source_side_deltas", source)
        object.__setattr__(self, "target_side_deltas", target)
        _sum_pool(source, "source_side_deltas")
        _sum_pool(target, "target_side_deltas")
        if not isinstance(self.red_pool_multiplier, ExactRatio):
            raise TypeError("red_pool_multiplier must be ExactRatio")
        if self.red_pool_multiplier.numerator < 0:
            raise ValueError("red_pool_multiplier must be >= 0")

    @property
    def source_pool(self) -> Fraction:
        """旧字段：公式已不使用。"""

        return _sum_pool(self.source_side_deltas, "source_side_deltas")

    @property
    def target_pool(self) -> Fraction:
        """旧字段：公式已不使用。"""

        return _sum_pool(self.target_side_deltas, "target_side_deltas")

    @property
    def red_pool(self) -> Fraction:
        return Fraction(
            self.red_pool_multiplier.numerator,
            self.red_pool_multiplier.denominator,
        )

    @property
    def advancement_multiplier(self) -> Fraction:
        return self.red_pool


@dataclass(frozen=True, slots=True)
class TreatmentFormulaResult:
    troop_recovery_value: int
    source_attribute: float
    nominal_recovery: int
    advancement_multiplier: float = 1.0

    @property
    def troop_function_value(self) -> int:
        """旧字段名兼容。"""

        return self.troop_recovery_value


class TreatmentFormulaSystem:
    """治疗率公式（2026-10 文档口径）。

        H = CEIL(
            (兵力回复 + 影响属性值)
            × 回复系数
            × (1 + 进阶数量 × 0.02)
        )

    兵力回复与伤害共用同一分段公式：
        兵力 ≤ 2000 → CEIL(兵力 / 10)
        兵力 > 2000 → CEIL((log2(兵力) − 9) × 100)
    """

    def __init__(
        self,
        *,
        troop_function_table: Mapping[int, int] | None = None,
    ) -> None:
        # 旧参数保留兼容；CSV 查表已不再参与治疗公式。
        self._legacy_troop_function_table = troop_function_table

    @staticmethod
    def troop_recovery(troops: int) -> int:
        return WeaponBaseDamageFormula.troop_damage(troops)

    def troop_function(self, troops: int) -> int:
        """旧接口兼容：返回文档分段兵力回复。"""

        return self.troop_recovery(troops)

    def calculate(
        self,
        *,
        rate: int | float | ExactRatio,
        source_troops: int,
        source_attribute: int | float = 0,
        modifiers: TreatmentModifierSnapshot | None = None,
    ) -> TreatmentFormulaResult:
        rate_fraction = _as_fraction(rate, "rate")
        if rate_fraction < 0:
            raise ValueError("rate must be >= 0")

        attribute_fraction = _as_fraction(source_attribute, "source_attribute")
        if attribute_fraction < 0:
            # 文档：影响属性值最小为 0，不能为负值。
            attribute_fraction = Fraction(0, 1)

        modifier_snapshot = modifiers or TreatmentModifierSnapshot()
        if not isinstance(modifier_snapshot, TreatmentModifierSnapshot):
            raise TypeError("modifiers must be a TreatmentModifierSnapshot or None")

        troop_term = self.troop_recovery(source_troops)
        raw = (
            (Fraction(troop_term, 1) + attribute_fraction)
            * rate_fraction
            * modifier_snapshot.advancement_multiplier
        )
        return TreatmentFormulaResult(
            troop_recovery_value=troop_term,
            source_attribute=float(attribute_fraction),
            nominal_recovery=_ceil_fraction(raw),
            advancement_multiplier=float(modifier_snapshot.advancement_multiplier),
        )


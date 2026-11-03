from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class DamageDefensePolicy(str, Enum):
    NORMAL = "NORMAL"
    IGNORE_RELEVANT_TARGET_DEFENSE = "IGNORE_RELEVANT_TARGET_DEFENSE"


@dataclass(frozen=True, slots=True)
class DamageFormulaContext:
    defense_policy: DamageDefensePolicy = DamageDefensePolicy.NORMAL
    # 部分无视防御：0.0 表示正常计算，1.0 等价于完全无视。
    defense_ignore_rate: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.defense_policy, DamageDefensePolicy):
            raise TypeError("defense_policy must be a DamageDefensePolicy")
        if isinstance(self.defense_ignore_rate, bool) or not isinstance(
            self.defense_ignore_rate, (int, float)
        ):
            raise TypeError("defense_ignore_rate must be numeric")
        value = float(self.defense_ignore_rate)
        if not 0.0 <= value <= 1.0:
            raise ValueError("defense_ignore_rate must be within [0, 1]")
        object.__setattr__(self, "defense_ignore_rate", value)

# -*- coding: utf-8 -*-
"""jin_nang - 「锦囊」状态参数（锦囊妙计，2026-11-16 用户口径）。

指挥战法在**战前准备**给全队施加「锦囊」：

- 状态持有者**行动开始时**按当前回合奇偶取触发概率判定（受智力影响，
  智力取**状态来源**（SP诸葛亮）的值，施加时冻结，1853 占位）；
- 判定成功 → 持有者获得自带主动战法发动率提高，并按 ``skip_prepare_chance``
  在**战法发动成功且进入准备后**再判定一次是否跳过准备；
- 状态来源为主将时：判定成功额外治疗我军兵力最低单体（治疗公式取来源
  智力），且跳过准备概率提升至 ``commander_skip_prepare_chance``（100%）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.state_runtime_params import StateRuntimeParams  # noqa: E402

JIN_NANG_STATE_ID = "jin_nang"


@dataclass(frozen=True, slots=True)
class JinNangStateParams(StateRuntimeParams):
    """锦囊参数（施加时全部冻结）。"""

    odd_chance: float
    even_chance: float
    activation_chance_increasement: float = 1.0
    skip_prepare_chance: float = 0.35
    commander_skip_prepare_chance: float = 1.0
    heal_coefficient: float | None = None
    heal_attribute: str = "INTELLIGENCE"
    # 状态来源（SP诸葛亮）施加时的智力快照（奇偶概率与治疗均取此值）。
    source_intelligence: float = 0.0

    def __post_init__(self) -> None:
        for name in (
            "odd_chance",
            "even_chance",
            "activation_chance_increasement",
            "skip_prepare_chance",
            "commander_skip_prepare_chance",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be numeric")
            if not math.isfinite(float(value)) or not 0.0 <= float(value) <= 1.0:
                raise ValueError(f"{name} must be in [0, 1]")
        if self.heal_coefficient is not None:
            if isinstance(self.heal_coefficient, bool) or not isinstance(
                self.heal_coefficient, (int, float)
            ):
                raise TypeError("heal_coefficient must be numeric or None")
            if float(self.heal_coefficient) < 0.0:
                raise ValueError("heal_coefficient must be >= 0")
        if not isinstance(self.heal_attribute, str):
            raise TypeError("heal_attribute must be a string")
        if isinstance(self.source_intelligence, bool) or not isinstance(
            self.source_intelligence, (int, float)
        ):
            raise TypeError("source_intelligence must be numeric")

    def chance_for_round(self, round_no: int) -> float:
        """奇偶回合对应的触发概率。"""

        return self.odd_chance if round_no % 2 == 1 else self.even_chance

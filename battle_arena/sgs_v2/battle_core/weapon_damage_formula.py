from __future__ import annotations

import csv
from collections.abc import Mapping
from functools import lru_cache
from math import ceil, log2
from pathlib import Path

from .attribute_system import AttributeSystem
from .context import BattleContext
from .damage_formula_context import DamageDefensePolicy, DamageFormulaContext
from .unit import UnitRuntime


_TROOP_FUNCTION_TABLE_PATH = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "normal_attack"
    / "troop_function_table_1_10000.csv"
)


@lru_cache(maxsize=1)
def _load_repository_troop_function_table() -> dict[int, int]:
    """读取仓库中的完整 F(N) 查表，覆盖 N=1..10000。

    该表现在只服务旧接口与独立运行契约；伤害与治疗公式均已改为
    ``Guide/伤害、伤兵和回复公式/`` 中的分段公式。
    """

    table: dict[int, int] = {}
    with _TROOP_FUNCTION_TABLE_PATH.open("r", encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        next(reader, None)
        for row in reader:
            if not row:
                continue
            table[int(row[0])] = int(row[1])
    return table


class WeaponBaseDamageFormula:
    """基础兵刃伤害（按 2026-10 伤害公式文档重写）。

    公式：
        属性伤害 = 攻方属性 × 等级系数 − 守方属性 × 等级系数
        兵力伤害 = 兵力 / 10（兵力 ≤ 2000）
                  = ceil((log2(兵力) − 9) × 100)（兵力 > 2000）
        基础伤害 = ceil(属性伤害 + 兵力伤害)，最低为 0

    士气、兵种克制、随机浮动、保底伤害与增减伤由 ``DamageSystem`` 按文档顺序结算。
    """

    _TROOP_MIN = 1
    _TROOP_MAX = 10000

    def __init__(
        self,
        attribute_system: AttributeSystem,
        *,
        troop_function_table: Mapping[int, int] | None = None,
        random_percent_range: tuple[int, int] = (86, 96),
        low_damage_floor_range: tuple[int, int] = (5, 15),
    ) -> None:
        self._validate_int_range("random_percent_range", random_percent_range)
        self._validate_int_range("low_damage_floor_range", low_damage_floor_range)
        self._attributes = attribute_system
        self.random_percent_range = random_percent_range
        # 兼容旧构造：文档公式不再使用“低伤害保底区间”，保留字段避免调用方震荡。
        self.low_damage_floor_range = low_damage_floor_range
        self._troop_function_table = self._validate_troop_function_table(
            _load_repository_troop_function_table()
            if troop_function_table is None
            else troop_function_table
        )

    def calculate(
        self,
        context: BattleContext,
        source: UnitRuntime,
        target: UnitRuntime,
        *,
        formula_context: DamageFormulaContext | None = None,
        target_defense_override: float | None = None,
        source_offense_override: float | None = None,
    ) -> int:
        """计算基础伤害（属性伤害 + 兵力伤害，最低 0），不执行扣兵封顶。

        ``source_offense_override``（2026-11-28 本地口径）：攻方属性覆盖，
        与 ``target_defense_override`` 对称；防方仍按伤害类型取值。
        """

        formula_context = formula_context or DamageFormulaContext()
        offense = (
            source_offense_override
            if source_offense_override is not None
            else self._source_combat_attribute(context, source)
        )
        if (
            formula_context.defense_policy
            is DamageDefensePolicy.IGNORE_RELEVANT_TARGET_DEFENSE
        ):
            defense = 0.0
        else:
            defense = (
                target_defense_override
                if target_defense_override is not None
                else self._target_combat_attribute(context, target)
            )
            defense *= 1.0 - formula_context.defense_ignore_rate

        attribute_damage = (
            offense * self.level_scale(source.level)
            - defense * self.level_scale(target.level)
        )
        return max(0, ceil(attribute_damage + self.troop_damage(source.troops)))

    @staticmethod
    def level_scale(level: int) -> float:
        """文档等级系数：``MAX(等级 − 20, 0) / 50 + 1``。"""

        return max(level - 20, 0) / 50 + 1.0

    @staticmethod
    def troop_damage(troops: int) -> int:
        """文档兵力伤害（向上取整）。"""

        if isinstance(troops, bool) or not isinstance(troops, int):
            raise TypeError("troops must be an integer")
        if troops <= 0:
            return 0
        if troops <= 2000:
            return ceil(troops / 10)
        return ceil((log2(troops) - 9) * 100)

    @staticmethod
    def guaranteed_damage(troops: int) -> int:
        """文档保底伤害：``MIN(兵力 / 50, 100)``（向上取整）。"""

        if isinstance(troops, bool) or not isinstance(troops, int):
            raise TypeError("troops must be an integer")
        if troops <= 0:
            return 0
        return min(100, ceil(troops / 50))

    def _source_combat_attribute(
        self,
        context: BattleContext,
        source: UnitRuntime,
    ) -> float:
        return self._attributes.get_attack(context, source)

    def _target_combat_attribute(
        self,
        context: BattleContext,
        target: UnitRuntime,
    ) -> float:
        return self._attributes.get_defense(context, target)

    def troop_function(self, troops: int) -> int:
        """旧接口：返回仓库 F(N) 查表值（仅独立运行契约/回归测试使用）。"""

        if not isinstance(troops, int):
            raise TypeError("troops must be an integer")
        if not self._TROOP_MIN <= troops <= self._TROOP_MAX:
            raise ValueError("troops must be within lookup-table range [1, 10000]")
        return self._troop_function_table[troops]

    @classmethod
    def _validate_troop_function_table(
        cls,
        table: Mapping[int, int],
    ) -> dict[int, int]:
        copied = dict(table)
        expected_keys = set(range(cls._TROOP_MIN, cls._TROOP_MAX + 1))
        if set(copied) != expected_keys:
            raise ValueError("troop_function_table must contain exactly keys 1..10000")
        if any(value < 0 for value in copied.values()):
            raise ValueError("troop_function_table values must be >= 0")
        return copied

    @staticmethod
    def _validate_int_range(name: str, values: tuple[int, int]) -> None:
        if len(values) != 2:
            raise ValueError(f"{name} must contain exactly two integers")
        low, high = values
        if not isinstance(low, int) or not isinstance(high, int):
            raise TypeError(f"{name} values must be integers")
        if low > high:
            raise ValueError(f"{name} lower bound cannot exceed upper bound")

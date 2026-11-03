# -*- coding:utf-8 -*-
"""独立运行所需的项目内置引擎与 F(N) 查表测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class StandaloneBundleTest(unittest.TestCase):
    def test_bootstrap_prefers_bundled_engine(self) -> None:
        from battle_arena.bootstrap import (
            BUNDLED_ENGINE_ROOT,
            ENGINE_ROOT,
            ensure_engine_on_path,
        )

        self.assertEqual(BUNDLED_ENGINE_ROOT, PROJECT_ROOT)
        self.assertEqual(ENGINE_ROOT, PROJECT_ROOT)
        self.assertEqual(ensure_engine_on_path(), PROJECT_ROOT)
        self.assertIn(str(PROJECT_ROOT), sys.path)

    def test_imported_sgs_v2_comes_from_battle_arena_tree(self) -> None:
        import sgs_v2

        module_file = Path(sgs_v2.__file__).resolve()
        self.assertTrue(
            module_file.is_relative_to(PROJECT_ROOT),
            f"sgs_v2 应来自内置目录，实际为 {module_file}",
        )

    def test_bundled_damage_table_is_present_and_readable(self) -> None:
        from sgs_v2.battle_core import BattleSystems

        table = (
            PROJECT_ROOT
            / "data"
            / "normal_attack"
            / "troop_function_table_1_10000.csv"
        )
        self.assertTrue(table.is_file())
        damage = BattleSystems().damage_system
        self.assertEqual(damage.weapon_troop_function(1), 2)
        self.assertEqual(damage.weapon_troop_function(10000), 529)


if __name__ == "__main__":
    unittest.main()

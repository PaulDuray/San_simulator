# -*- coding: utf-8 -*-
"""战法拓印（v5.18）：derive_tuo_entry 行为级验证。

母本 → 拓版：全部缩放系数 b +100（a、c 不变）、id 加 tuo_ 前缀、名字加
「拓·」；拓版条目（含引用特殊状态的母本，如梦·威震华夏 → fear）随
special_states 段进 skill_library 可正常 parse + build_battle，且既可作
自带也可作携带战法（携带校验只拦 inherent 集合内的 id，tuo_ 前缀天然
放行）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.tuo_data import derive_tuo_entry  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL_STATES = _LIB.get("special_states") or {}


def collect_abc(node):
    """按树遍历顺序收集全部缩放对象的 (a, b, c)。"""

    found = []
    if isinstance(node, dict):
        a, b, c = node.get("a"), node.get("b"), node.get("c")
        if (
            isinstance(node.get("attribute"), str)
            and isinstance(b, (int, float)) and not isinstance(b, bool)
            and isinstance(a, (int, float)) and not isinstance(a, bool)
            and isinstance(c, (int, float)) and not isinstance(c, bool)
        ):
            found.append((a, b, c))
        for value in node.values():
            found.extend(collect_abc(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(collect_abc(item))
    return found


def _g(name, position="COMMANDER", speed=100, **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 300, "defense": 300, "speed": speed, "intelligence": 100,
            "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"}}
    base.update(extra)
    return base


class DeriveTests(unittest.TestCase):

    def test_b_plus_100_full_tree_mother_untouched(self) -> None:
        for source_id, min_count in (
            ("qi_jin_qi_chu", 6),        # 七进七出：6 处缩放
            ("tian_xia_wu_shuang", 1),   # 天下无双：1 处
            ("meng_wei_zhen_hua_xia", 0),  # 梦·威震华夏：0 处（b 全无）
        ):
            with self.subTest(source_id=source_id):
                definition = _LIB["skill_library"][source_id]
                before = collect_abc(definition)
                self.assertGreaterEqual(len(before), min_count)
                new_id, entry = derive_tuo_entry(source_id, definition)
                self.assertEqual(new_id, f"tuo_{source_id}")
                self.assertEqual(entry["name"], f"拓·{definition['name']}")
                after = collect_abc(entry)
                self.assertEqual(len(after), len(before))
                for (a0, b0, c0), (a1, b1, c1) in zip(before, after):
                    self.assertEqual((a1, c1), (a0, c0))
                    self.assertEqual(b1, b0 + 100)
                # 母本对象不被原地修改（derive 内部深拷贝）。
                self.assertEqual(collect_abc(definition), before)
                self.assertNotIn("library_group", entry)
                self.assertTrue(any(
                    f"拓印自〈{definition['name']}〉" in note
                    for note in entry.get("notes") or []
                ))


class BehaviorTests(unittest.TestCase):

    def _run_battle(self, source_id: str, *, carried: bool) -> None:
        new_id, entry = derive_tuo_entry(
            source_id, _LIB["skill_library"][source_id]
        )
        holder = _g("持有者", speed=300, intelligence=400)
        if carried:
            holder["carried_skills"] = [new_id]
        else:
            holder["inherent_skill"] = new_id
        config = parse_config({
            "max_rounds": 3, "seed": 5,
            "skill_library": {new_id: entry},
            "special_states": _SPECIAL_STATES,
            "teams": [
                {"generals": [
                    holder,
                    _g("副将乙", position="DEPUTY_1", speed=200),
                ]},
                {"generals": [_g("敌", speed=100, attack=1)]},
            ],
        })
        battle = build_battle(config, seed=5)
        battle.run()

    def test_inscribed_entry_runs_as_inherent(self) -> None:
        # 多缩放母本（七进七出）作自带。
        self._run_battle("qi_jin_qi_chu", carried=False)

    def test_inscribed_entry_runs_as_carried(self) -> None:
        # 携带位（拓版的主要用途）。
        self._run_battle("qi_jin_qi_chu", carried=True)

    def test_special_state_reference_runs(self) -> None:
        # 梦·威震华夏引用恐惧（fear）等特殊状态：拓版随 special_states
        # 段（与母本同源）解析并跑完整场战斗。
        self._run_battle("meng_wei_zhen_hua_xia", carried=True)


if __name__ == "__main__":
    unittest.main()

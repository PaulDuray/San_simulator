# -*- coding:utf-8 -*-
"""ST典韦（ST_dian_wei，v5.08）+ 舍身卫主。

口径（用户 2026-12-17 确认）：受敌军伤害时 60% 概率反击（兵刃 120%，受武力
影响=只强调类型不配 scaling）；副将时前 3 回合敌军对友军全体造成的**兵刃**
伤害由自身承担（damage_share rate 1.0 + share_damage_types [WEAPON]——v5.08
新键，谋略伤害不承担）。政治/魅力取官方典韦值（slgsim：政治 29/0.1、
魅力 58/0.12）。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena import runner  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.web_data import build_battle_config, load_catalog  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

_STRATEGY_PROBE = {
    "name": "谋略探针", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "triggers": [],
    "actions": [{
        "type": "damage", "target": "SINGLE_RANDOM_ENEMY",
        "damage_type": "STRATEGY", "coefficient": 1.0,
    }],
}


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(teams, *, skill_lib=None, rounds=4, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skill_lib or {},
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _history(battle, *names):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name in names
    ]


class ShapeTests(unittest.TestCase):

    def test_skill_shape(self) -> None:
        she = _LIB["skill_library"]["ST_she_shen_wei_zhu"]
        self.assertEqual(she["type"], "PASSIVE")
        counter, share = she["triggers"]
        self.assertEqual(counter["event"], "DAMAGE_RECEIVED")
        self.assertEqual(counter["chance"], 0.6)
        self.assertEqual(
            counter["conditions"],
            {"subject_side": "SELF", "counterpart_side": "ENEMY"},
        )
        self.assertEqual(
            counter["actions"],
            [{"type": "damage", "damage_type": "WEAPON", "coefficient": 1.2,
              "target": "TRIGGER_COUNTERPART"}],
        )
        self.assertEqual(share["event"], "PRE_BATTLE_SKILL")
        self.assertEqual(
            share["conditions"], {"owner_position": "NOT_COMMANDER"}
        )
        cond = share["actions"][0]
        self.assertEqual(cond["type"], "conditional")
        self.assertEqual(cond["iterate"], "ALL_ALLIES")
        state = cond["actions"][0]
        self.assertEqual(state["state_id"], "damage_share")
        self.assertEqual(state["rate"], 1.0)
        self.assertEqual(state["share_damage_types"], ["WEAPON"])
        self.assertEqual(state["duration"], 3)

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["ST_dian_wei"]
        self.assertEqual(g["faction"], "魏")
        self.assertEqual(g["command_cost"], 6)
        self.assertEqual(g["star"], 5)
        self.assertEqual(
            g["aptitudes"],
            {"CAVALRY": "B", "SHIELD": "S", "BOW": "C", "SPEAR": "S",
             "SIEGE": "C"},
        )
        self.assertEqual(g["base_attributes"]["attack"], 102.0)
        self.assertEqual(g["growth"]["attack"], 2.5)
        # 政治/魅力取官方典韦值（slgsim data-initial/data-growth）
        self.assertEqual(g["base_attributes"]["politics"], 29.0)
        self.assertEqual(g["base_attributes"]["charisma"], 58.0)
        self.assertEqual(g["growth"]["politics"], 0.1)
        self.assertEqual(g["growth"]["charisma"], 0.12)
        self.assertEqual(g["inherent_skill"], "ST_she_shen_wei_zhu")


class ShareTests(unittest.TestCase):
    """副将时前 3 回合承担友军全体的兵刃伤害（仅兵刃）。"""

    def test_weapon_damage_shared_to_dian_wei(self) -> None:
        # 敌方普攻（兵刃）打主将：前 3 回合全部由副将典韦承担。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER"),
                    _g("ST典韦", speed=50, defense=500, position="DEPUTY_1",
                       inherent_skill="ST_she_shen_wei_zhu"),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib={"ST_she_shen_wei_zhu":
                       _LIB["skill_library"]["ST_she_shen_wei_zhu"]},
            rounds=3, seed=7,
        )
        battle.run()
        # 主将不受敌普攻伤害（承担率 100%）
        commander_hits = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.target_id == "A1"
            and (e.payload or {}).get("source_type") == "NORMAL_ATTACK"
            and int((e.payload or {}).get("damage", 0)) > 0
        ]
        self.assertFalse(
            commander_hits,
            f"前 3 回合敌普攻应由典韦全额承担：{commander_hits}",
        )
        # 典韦承受了转移伤害（兵力下降）
        dian_wei = battle.context.units.get("A2")
        self.assertIsNotNone(dian_wei)
        self.assertLess(dian_wei.troops, dian_wei.max_troops,
                        "典韦应承受转移的兵刃伤害")

    def test_strategy_damage_not_shared(self) -> None:
        # 敌方谋略伤害打主将：承担范围限兵刃，主将照常掉血。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, defense=10, intelligence=10,
                       position="COMMANDER"),
                    _g("ST典韦", speed=50, position="DEPUTY_1",
                       inherent_skill="ST_she_shen_wei_zhu"),
                ]},
                {"generals": [
                    _g("敌法师", speed=60, attack=1, intelligence=300,
                       position="COMMANDER",
                       carried_skills=["probe_strategy"]),
                ]},
            ],
            skill_lib={
                "ST_she_shen_wei_zhu":
                    _LIB["skill_library"]["ST_she_shen_wei_zhu"],
                "probe_strategy": _STRATEGY_PROBE,
            },
            rounds=3, seed=7,
        )
        battle.run()
        strategy_hits_on_commander = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.target_id == "A1"
            and (e.payload or {}).get("damage_type") == "STRATEGY"
            and int((e.payload or {}).get("damage", 0)) > 0
        ]
        self.assertTrue(
            strategy_hits_on_commander,
            "谋略伤害不在承担范围，主将应照常受伤",
        )

    def test_commander_dian_wei_does_not_share(self) -> None:
        # 典韦为主将时 owner_position NOT_COMMANDER 不成立，不施加承担。
        battle = _battle(
            [
                {"generals": [
                    _g("ST典韦", speed=50, position="COMMANDER",
                       inherent_skill="ST_she_shen_wei_zhu"),
                    _g("副将", speed=10, position="DEPUTY_1"),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib={"ST_she_shen_wei_zhu":
                       _LIB["skill_library"]["ST_she_shen_wei_zhu"]},
            rounds=3, seed=7,
        )
        battle.run()
        shared = [
            e for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "damage_share"
        ]
        self.assertFalse(shared, "主将典韦不应施加伤害承担")


class CounterTests(unittest.TestCase):

    def test_counter_sometimes_fires(self) -> None:
        # 60% 概率：多回合受击，至少一次反击（seed 固定确定性）。
        battle = _battle(
            [
                {"generals": [
                    _g("ST典韦", speed=50, attack=300, position="COMMANDER",
                       inherent_skill="ST_she_shen_wei_zhu"),
                ]},
                {"generals": [
                    _g("敌", speed=60, attack=150, defense=50,
                       position="COMMANDER"),
                ]},
            ],
            skill_lib={"ST_she_shen_wei_zhu":
                       _LIB["skill_library"]["ST_she_shen_wei_zhu"]},
            rounds=5, seed=7,
        )
        battle.run()
        counters = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.actor_id == "A1" and e.target_id == "B1"
            and (e.payload or {}).get("source_type") == "SKILL"
        ]
        self.assertTrue(counters, "60% 反击在多次受击下应至少发动一次")


class RealDataSmokeTests(unittest.TestCase):

    def test_real_data_smoke_runs(self) -> None:
        catalog = load_catalog()

        def gg(uid, carried=(), **extra):
            e = {"uid": uid, "troops": 10000}
            if carried:
                e["carried_skill_uids"] = list(carried)
            e.update(extra)
            return e

        lineup = {
            "teams": [
                {"generals": [gg("zhou_tai", troop_type="SHIELD"),
                              gg("ST_dian_wei", troop_type="SHIELD"),
                              gg("lv_bu", troop_type="SHIELD")]},
                {"generals": [gg("sp_ma_chao", troop_type="SPEAR"),
                              gg("sp_huangfu_song", troop_type="SPEAR"),
                              gg("xu_you", troop_type="SPEAR")]},
            ],
        }
        config, _ = build_battle_config(lineup, catalog=catalog)
        result = runner.simulate(config, seed=3)
        self.assertTrue(result.rounds_completed >= 1)
        self.assertIn("舍身卫主", result.report_text)


if __name__ == "__main__":
    unittest.main()

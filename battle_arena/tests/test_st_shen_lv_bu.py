# -*- coding:utf-8 -*-
"""ST神吕布（st_shen_lv_bu，v5.08）+ 天下无双。

口径（用户 2026-12-17 确认）：前 4 回合嘲讽敌军全体 + 武力+45；普攻与
主动战法各 30% 概率锁定敌方主将并进入洞察（主动战法**只有目标选择敌军时**
才锁定：敌单体→改打主将、敌群体→必含主将、友方/自身不动——v5.08 新动作
redirect_skill_targets）；受普通攻击后对伤害来源反击（兵刃 200%，受武力
影响=只强调类型不配 scaling）。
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


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(skill_lib, teams, *, rounds=4, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skill_lib,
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
        tian = _LIB["skill_library"]["st_tian_xia_wu_shuang"]
        self.assertEqual(tian["type"], "PASSIVE")
        pre = tian["triggers"][0]
        self.assertEqual(pre["event"], "PRE_BATTLE_SKILL")
        taunt, attr = pre["actions"]
        self.assertEqual(taunt["state_id"], "taunt")
        self.assertEqual(taunt["target"], "FIXED_ALL_ENEMIES")
        self.assertEqual(taunt["duration"], 4)
        self.assertTrue(taunt["removable"])
        self.assertEqual(attr["attribute"], "ATTACK")
        self.assertEqual(attr["mode"], "flat")
        self.assertEqual(attr["amount"], 45)
        self.assertEqual(attr["duration"], 4)
        normal_lock, active_lock, counter = tian["triggers"][1:]
        # v5.14：普攻锁定挂 NORMAL_ATTACK_START（发动普攻时、目标选择前）。
        self.assertEqual(normal_lock["event"], "NORMAL_ATTACK_START")
        self.assertEqual(normal_lock["chance"], 0.3)
        self.assertEqual(normal_lock["conditions"], {"max_round": 4})
        self.assertEqual(
            normal_lock["actions"][0],
            {"type": "redirect_normal_attack", "target": "ENEMY_COMMANDER"},
        )
        self.assertEqual(active_lock["event"], "ACTIVE_SKILL_BEFORE")
        self.assertEqual(active_lock["chance"], 0.3)
        self.assertEqual(
            active_lock["actions"][0],
            {"type": "redirect_skill_targets", "target": "ENEMY_COMMANDER"},
        )
        self.assertEqual(
            [a["state_id"] for a in (normal_lock["actions"]
                                     + active_lock["actions"]) if "state_id" in a],
            ["insight", "insight"],
        )
        self.assertEqual(counter["event"], "DAMAGE_RECEIVED")
        self.assertEqual(counter["chance"], 1.0)
        self.assertEqual(
            counter["conditions"],
            {"subject_side": "SELF",
             "damage_source_types": ["NORMAL_ATTACK"], "max_round": 4},
        )
        self.assertEqual(
            counter["actions"],
            [{"type": "damage", "damage_type": "WEAPON", "coefficient": 2.0,
              "target": "TRIGGER_COUNTERPART"}],
        )

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["st_shen_lv_bu"]
        self.assertEqual(g["faction"], "群")
        self.assertEqual(g["command_cost"], 8)
        self.assertEqual(g["star"], 5)
        self.assertEqual(
            g["aptitudes"],
            {"CAVALRY": "S", "SHIELD": "A", "BOW": "S", "SPEAR": "S",
             "SIEGE": "C"},
        )
        self.assertEqual(g["base_attributes"]["attack"], 108.0)
        self.assertEqual(g["base_attributes"]["speed"], 100.0)
        self.assertEqual(g["growth"]["attack"], 3.95)
        # 政治魅力与三战吕布一致（含成长）
        self.assertEqual(g["base_attributes"]["politics"], 13.0)
        self.assertEqual(g["base_attributes"]["charisma"], 40.0)
        self.assertEqual(g["growth"]["politics"], 0.08)
        self.assertEqual(g["growth"]["charisma"], 0.58)
        self.assertEqual(g["inherent_skill"], "st_tian_xia_wu_shuang")


class TianXiaTests(unittest.TestCase):
    """天下无双：嘲讽 / 武力+45 / 反击。"""

    def test_taunt_forces_enemies_to_attack_self(self) -> None:
        # 吕布 + 友军 vs 敌方主将+副将：前 4 回合敌军普攻必须打吕布。
        lib = {"st_tian_xia_wu_shuang":
               _LIB["skill_library"]["st_tian_xia_wu_shuang"]}
        battle = _battle(
            lib,
            [
                {"generals": [
                    _g("ST神吕布", speed=120, attack=90, position="COMMANDER",
                       inherent_skill="st_tian_xia_wu_shuang"),
                    _g("友", speed=10, attack=1, defense=1,
                       position="DEPUTY_1"),
                ]},
                {"generals": [
                    _g("敌主", speed=60, attack=1, position="COMMANDER"),
                    _g("敌副", speed=50, attack=1, position="DEPUTY_1"),
                ]},
            ],
            rounds=4, seed=7,
        )
        battle.run()
        enemy_normal_hits = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.actor_id.startswith("B")
            and (e.payload or {}).get("source_type") == "NORMAL_ATTACK"
        ]
        self.assertTrue(enemy_normal_hits, "敌军应有普攻")
        targets = {e.target_id for e in enemy_normal_hits}
        self.assertEqual(targets, {"A1"}, f"嘲讽期间敌军普攻只应打吕布：{targets}")
        taunted = {
            e.payload.get("state_id")
            for e in _history(battle, "STATE_APPLIED")
            if e.actor_id.startswith("B") or True
        }
        self.assertIn("taunt", taunted)

    def test_attack_bonus_45(self) -> None:
        lib = {"st_tian_xia_wu_shuang":
               _LIB["skill_library"]["st_tian_xia_wu_shuang"]}
        battle = _battle(
            lib,
            [
                {"generals": [_g("ST神吕布", speed=50,
                                 position="COMMANDER",
                                 inherent_skill="st_tian_xia_wu_shuang")]},
                {"generals": [_g("敌", speed=60, position="COMMANDER")]},
            ],
            rounds=1, seed=7,
        )
        battle.run()
        attr = [
            e for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(attr, "战前施加武力+45")
        rp = attr[0].payload.get("runtime_params")
        amount = rp.get("amount") if isinstance(rp, dict) else getattr(rp, "amount")
        self.assertAlmostEqual(float(amount), 45.0)

    def test_counter_on_normal_attack_received(self) -> None:
        # 敌方只有普攻：打吕布（嘲讽保证）→ 吕布反击 200% 兵刃打伤害来源。
        lib = {"st_tian_xia_wu_shuang":
               _LIB["skill_library"]["st_tian_xia_wu_shuang"]}
        battle = _battle(
            lib,
            [
                {"generals": [_g("ST神吕布", speed=50, attack=2000,
                                 position="COMMANDER",
                                 inherent_skill="st_tian_xia_wu_shuang")]},
                {"generals": [_g("敌", speed=60, attack=1, defense=50,
                                 position="COMMANDER")]},
            ],
            rounds=2, seed=7,
        )
        battle.run()
        counters = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.actor_id == "A1" and e.target_id == "B1"
            and (e.payload or {}).get("damage_type") == "WEAPON"
            and (e.payload or {}).get("source_type") == "SKILL"
        ]
        self.assertTrue(counters, "受普攻后应发动反击")


class RedirectSkillTargetsTests(unittest.TestCase):
    """redirect_skill_targets（v5.08 新动作）：敌单体→主将 / 群体→必含
    主将 / 友方位点不动。用 chance 1.0 的探针被动确定性验证。"""

    LOCK_PASSIVE = {
        "name": "探针锁定", "type": "PASSIVE", "target": "SELF",
        "triggers": [{
            "event": "ACTIVE_SKILL_BEFORE", "chance": 1.0,
            "actions": [{"type": "redirect_skill_targets",
                         "target": "ENEMY_COMMANDER"}],
        }],
    }
    STAB = {
        "name": "探针单体", "type": "ACTIVE", "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "triggers": [],
        "actions": [{"type": "damage", "target": "SINGLE_RANDOM_ENEMY",
                     "damage_type": "WEAPON", "coefficient": 0.1}],
    }
    STAB_GROUP = {
        "name": "探针群体", "type": "ACTIVE", "activation_chance": 1.0,
        "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": 2,
        "triggers": [],
        "actions": [{"type": "damage",
                     "target": "CHOOSE_N_RANDOM_ENEMIES",
                     "target_count": 2,
                     "damage_type": "WEAPON", "coefficient": 0.1}],
    }
    STAB_ALLY = {
        "name": "探针友军", "type": "ACTIVE", "activation_chance": 1.0,
        "target": "CHOOSE_N_RANDOM_TEAM", "target_count": 1,
        "triggers": [],
        "actions": [{"type": "state", "state_id": "first_strike",
                     "target": "CHOOSE_N_RANDOM_TEAM",
                     "target_count": 1,
                     "duration": 1, "removable": True}],
    }

    def _run(self, probe, seed=7):
        lib = {
            "probe_lock": self.LOCK_PASSIVE,
            "probe": probe,
        }
        battle = _battle(
            lib,
            [
                {"generals": [
                    _g("施法者", speed=100, attack=1,
                       position="COMMANDER",
                       inherent_skill="probe_lock",
                       carried_skills=["probe"]),
                    _g("队友", speed=10, position="DEPUTY_1"),
                ]},
                {"generals": [
                    _g("敌主", speed=60, position="COMMANDER"),
                    _g("敌副1", speed=50, position="DEPUTY_1"),
                    _g("敌副2", speed=40, position="DEPUTY_2"),
                ]},
            ],
            rounds=1, seed=seed,
        )
        battle.run()
        return battle

    def test_single_enemy_forced_to_commander(self) -> None:
        battle = self._run(self.STAB)
        casts = _history(battle, "DAMAGE_DEALT")
        probe_hits = [
            e for e in casts
            if e.actor_id == "A1"
            and (e.payload or {}).get("source_type") == "SKILL"
        ]
        self.assertTrue(probe_hits, "探针主动应结算")
        self.assertEqual(
            {e.target_id for e in probe_hits}, {"B1"},
            "敌单体目标必须改写为敌方主将",
        )

    def test_group_must_include_commander(self) -> None:
        battle = self._run(self.STAB_GROUP)
        probe_hits = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.actor_id == "A1"
            and (e.payload or {}).get("source_type") == "SKILL"
        ]
        self.assertTrue(probe_hits, "探针群体应结算")
        targets = {e.target_id for e in probe_hits}
        self.assertIn("B1", targets, f"敌群体必含主将：{targets}")
        self.assertLessEqual(len(targets), 2)

    def test_ally_side_untouched(self) -> None:
        battle = self._run(self.STAB_ALLY)
        applied = [
            e for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "first_strike"
            and e.target_id in ("A1", "A2")
        ]
        self.assertTrue(applied, "探针友军位状态应施加")
        # 友方位点不因锁定改向（目标仍在本队内，且不受敌主将影响）
        self.assertTrue(
            all(e.target_id in ("A1", "A2") for e in applied),
            "友方/自身位点不受 redirect_skill_targets 影响",
        )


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
                # 注意：普通吕布（自带同名「天下无双」）与 ST神吕布同队会被
                # 「同队同名战法唯一」拒绝——组队时避开（与吕蒙/刘宏兵种
                # 战法互斥同类的组队约束）。
                {"generals": [gg("st_shen_lv_bu", troop_type="SHIELD"),
                              gg("zhou_tai", troop_type="SHIELD"),
                              gg("ma_dai", troop_type="SHIELD")]},
                {"generals": [gg("sp_ma_chao", troop_type="SPEAR"),
                              gg("sp_huangfu_song", troop_type="SPEAR"),
                              gg("xu_you", troop_type="SPEAR")]},
            ],
        }
        config, _ = build_battle_config(lineup, catalog=catalog)
        result = runner.simulate(config, seed=3)
        self.assertTrue(result.rounds_completed >= 1)
        self.assertIn("天下无双", result.report_text)


if __name__ == "__main__":
    unittest.main()

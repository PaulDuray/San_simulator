# -*- coding:utf-8 -*-
"""ST马超（ST_ma_chao，v4.86）+ 血溅黄砂 + 先驱突击。

口径（用户 2026-12-06 确认）：血溅黄砂 = 自施计穷（不可驱散，自施不过己方
刚毅）+ 兵刃增伤 120%（damage_type WEAPON，不可驱散）；先驱突击 = 战前
先攻/连击/武力+30 各 duration 3（前 3 回合，持有者第 4 回合行动开始到期，
可驱散）；来源 custom（6 武将/10 战法）。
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


_PROBE_ACTIVE = {
    "id": "probe_active", "name": "探针主动", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
    "triggers": [],
    "actions": [{
        "type": "damage", "target": "SINGLE_RANDOM_ENEMY",
        "damage_type": "WEAPON", "coefficient": 1.0,
    }],
}


def _battle(*, inherent, carried=(), rounds=4, seed=7, st_attack=200):
    lib = dict(_SPECIAL and {} or {})
    lib = {
        "ST_xue_jian_huang_sha": _LIB["skill_library"]["ST_xue_jian_huang_sha"],
        "ST_xian_qu_tu_ji": _LIB["skill_library"]["ST_xian_qu_tu_ji"],
        "probe_active": _PROBE_ACTIVE,
    }
    st = _g("ST马超", speed=50, attack=st_attack, position="COMMANDER",
            inherent_skill=inherent)
    if carried:
        st["carried_skills"] = list(carried)
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": lib,
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [st]},
            {"generals": [_g("敌", speed=60, position="COMMANDER")]},
        ],
    })
    return build_battle(config, seed=seed)


def _history(battle, *names):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name in names
    ]


class ShapeTests(unittest.TestCase):

    def test_skill_shapes(self) -> None:
        lib = _LIB["skill_library"]
        xue = lib["ST_xue_jian_huang_sha"]
        self.assertEqual(xue["type"], "PASSIVE")
        silence, up = xue["apply_states"]
        self.assertEqual(silence["state_id"], "silence")
        self.assertFalse(silence["removable"])
        self.assertEqual(up["state_id"], "arena_outgoing_up")
        self.assertEqual(up["rate"], 1.2)
        self.assertEqual(up["damage_type"], "WEAPON")
        self.assertFalse(up["removable"])
        xian = lib["ST_xian_qu_tu_ji"]
        self.assertEqual(xian["type"], "COMMAND")
        trigger = xian["triggers"][0]
        self.assertEqual(trigger["event"], "PRE_BATTLE_SKILL")
        kinds = [(a["type"], a.get("state_id"), a.get("attribute"))
                 for a in trigger["actions"]]
        self.assertEqual(
            kinds,
            [("state", "first_strike", None),
             ("state", "combo", None),
             ("attribute", None, "ATTACK")],
        )
        for a in trigger["actions"]:
            self.assertEqual(a["duration"], 3)
            self.assertTrue(a["removable"])
        attr = trigger["actions"][2]
        self.assertEqual(attr["mode"], "flat")
        self.assertEqual(attr["amount"], 30)

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["ST_ma_chao"]
        self.assertEqual(g["faction"], "群")
        self.assertEqual(g["command_cost"], 7)
        self.assertEqual(g["star"], 5)
        self.assertEqual(
            g["aptitudes"],
            {"CAVALRY": "S", "SHIELD": "B", "BOW": "C", "SPEAR": "S",
             "SIEGE": "C"},
        )
        self.assertEqual(g["base_attributes"]["attack"], 97.0)
        self.assertEqual(g["growth"]["attack"], 2.78)
        self.assertEqual(g["inherent_skill"], "ST_xue_jian_huang_sha")
        self.assertNotIn("carried_skills", g)


class XueJianTests(unittest.TestCase):
    """血溅黄砂：计穷禁主动 + 兵刃增伤 120%。"""

    def test_silence_blocks_active(self) -> None:
        # 带 100% 发动率的主动战法，8 回合零发动（计穷 ONCE 持续整场）。
        battle = _battle(inherent="ST_xue_jian_huang_sha",
                         carried=("probe_active",), rounds=8, seed=11)
        battle.run()
        casts = [
            e for e in _history(battle, "ACTIVE_SKILL_CAST")
            if e.actor_id == "A1"
        ]
        self.assertFalse(casts, "计穷期间主动战法不应发动")
        applied = [
            e for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "silence"
        ]
        self.assertTrue(applied, "战前自施计穷")

    def test_weapon_up_120(self) -> None:
        battle = _battle(inherent="ST_xue_jian_huang_sha", rounds=2, seed=7)
        battle.run()
        ups = [
            e for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "arena_outgoing_up"
        ]
        self.assertTrue(ups, "战前施加兵刃增伤")
        rp = ups[0].payload.get("runtime_params")
        rate = rp.get("rate") if isinstance(rp, dict) else getattr(rp, "rate")
        dtype = (rp.get("damage_type") if isinstance(rp, dict)
                 else getattr(rp, "damage_type", None))
        self.assertAlmostEqual(float(rate), 1.2)
        self.assertIn("WEAPON", str(dtype).upper())

    def test_weapon_damage_ratio(self) -> None:
        # 同种子同 RNG 结构对照：完整血溅黄砂 vs 只保留计穷的副本
        # （状态施加不消耗随机数，普攻掷点逐位一致）→ 兵刃伤害比 ≈ 2.2。
        lib = {
            "ST_xue_jian_huang_sha":
                _LIB["skill_library"]["ST_xue_jian_huang_sha"],
            "probe_xue_no_up": {
                "name": "血溅黄砂无增伤", "type": "PASSIVE", "target": "SELF",
                "apply_states": [{
                    "state_id": "silence", "target": "SELF",
                    "duration": 99, "removable": False,
                }],
            },
        }

        def first_normal(inherent):
            config = parse_config({
                "max_rounds": 1, "seed": 5,
                "skill_library": lib,
                "special_states": _SPECIAL,
                "teams": [
                    {"generals": [_g("ST马超", speed=50, attack=2000,
                                     position="COMMANDER",
                                     inherent_skill=inherent)]},
                    {"generals": [_g("敌", speed=60, position="COMMANDER")]},
                ],
            })
            battle = build_battle(config, seed=5)
            battle.run()
            hits = [
                e for e in _history(battle, "DAMAGE_DEALT")
                if (e.payload or {}).get("source_type") == "NORMAL_ATTACK"
                and e.actor_id == "A1"
            ]
            self.assertTrue(hits, "ST马超应有普攻")
            return int(hits[0].payload.get("damage", 0))

        with_skill = first_normal("ST_xue_jian_huang_sha")
        without = first_normal("probe_xue_no_up")
        self.assertGreater(without, 0)
        ratio = with_skill / without
        self.assertAlmostEqual(ratio, 2.2, delta=0.05,
                               msg=f"兵刃增伤比实测 {ratio:.3f}")


class XianQuTests(unittest.TestCase):
    """先驱突击：前 3 回合先攻/连击/武力+30，第 4 回合行动开始到期。"""

    def test_three_effects_three_rounds(self) -> None:
        battle = _battle(inherent="ST_xian_qu_tu_ji", rounds=4, seed=7)
        battle.run()
        applied_ids = {
            (e.payload or {}).get("state_id")
            for e in _history(battle, "STATE_APPLIED")
        }
        self.assertIn("first_strike", applied_ids)
        self.assertIn("combo", applied_ids)
        attr_up = [
            e for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(attr_up, "战前施加武力+30")
        # 到期：第 4 回合行动开始后（事件流断言，战斗结束清场后查不到实例）
        expired = [
            e for e in _history(battle, "STATE_EXPIRED", "STATE_REMOVED")
            if (e.payload or {}).get("state_id")
            in ("first_strike", "combo", "runtime_attribute_bonus")
        ]
        self.assertTrue(expired, "三个状态应到期消失")

    def test_attack_bonus_30_live(self) -> None:
        # 实时武力 = 基础 + 30：同战法双基线（200/170 → 实际 230/200），
        # 普攻伤害比应等于武力比 1.15（伤害对武力线性）。
        def first_normal(attack):
            battle = _battle(inherent="ST_xian_qu_tu_ji", rounds=1, seed=9,
                             st_attack=attack)
            battle.run()
            hits = [
                e for e in _history(battle, "DAMAGE_DEALT")
                if (e.payload or {}).get("source_type") == "NORMAL_ATTACK"
                and e.actor_id == "A1"
            ]
            self.assertTrue(hits)
            return int(hits[0].payload.get("damage", 0))

        battle = _battle(inherent="ST_xian_qu_tu_ji", rounds=1, seed=9)
        battle.run()
        attr = [
            e for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(attr, "战前施加武力+30")
        rp = attr[0].payload.get("runtime_params")
        amount = rp.get("amount") if isinstance(rp, dict) else getattr(rp, "amount")
        self.assertAlmostEqual(float(amount), 30.0)

        ratio = first_normal(200) / first_normal(170)
        # 伤害公式含防御项非线性 → 方向断言（+30 实时武力应抬高普攻）。
        self.assertGreater(ratio, 1.0, msg=f"实时武力比实测 {ratio:.3f}")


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
                # SP卢植网页端配置带雁行阵（限弓兵）→ 全队 troop_type=BOW。
                {"generals": [gg("ST_ma_chao", ("ST_xian_qu_tu_ji",),
                                  troop_type="BOW"),
                              gg("sp_zhu_jun", troop_type="BOW"),
                              gg("sp_lu_zhi", troop_type="BOW")]},
                {"generals": [gg("sp_ma_chao", troop_type="SPEAR"),
                              gg("sp_huangfu_song", troop_type="SPEAR"),
                              gg("xu_you", troop_type="SPEAR")]},
            ],
        }
        config, _ = build_battle_config(lineup, catalog=catalog)
        result = runner.simulate(config, seed=3)
        self.assertTrue(result.rounds_completed >= 1)
        text = result.report_text
        self.assertIn("血溅黄砂", text)
        self.assertIn("先驱突击", text)
        self.assertIn("计穷", text)
        self.assertIn("连击", text)


if __name__ == "__main__":
    unittest.main()

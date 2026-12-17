# -*- coding:utf-8 -*-
"""ST马岱（st_ma_dai，v5.08）+ 奉令护蜀。

口径（用户 2026-12-17 确认）：友军（**不含自己**）发动普攻/主动/突击后叠层；
增伤 = 下次普攻 +35%/层受武力（a95 b175 c1，单层封顶 80%），减伤 = 下次
受伤 -20%/层受统率（a80 b160 c1，单层封顶 90%），各叠 5 层，**一次性结算
清零**（consume_on_hit——v5.08 新键：下一次匹配伤害全层数生效后整个状态
移除）。政治/魅力与三战马岱一致（54+0.5 / 74+0.8）。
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

_ACTIVE_PROBE = {
    "name": "探针主动", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "triggers": [],
    "actions": [{
        "type": "damage", "target": "SINGLE_RANDOM_ENEMY",
        "damage_type": "WEAPON", "coefficient": 0.1,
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


def _state_events(battle, state_id, owner_id="A2"):
    return [
        e for e in _history(battle, "STATE_APPLIED", "STATE_REMOVED",
                            "STATE_EXPIRED")
        if (e.payload or {}).get("state_id") == state_id
        and e.target_id == owner_id
    ]


class ShapeTests(unittest.TestCase):

    def test_skill_shape(self) -> None:
        feng = _LIB["skill_library"]["st_feng_ling_hu_shu"]
        self.assertEqual(feng["type"], "PASSIVE")
        trigger = feng["triggers"][0]
        self.assertEqual(
            trigger["event"],
            ["NORMAL_ATTACK_AFTER", "ACTIVE_SKILL_AFTER",
             "ASSAULT_SKILL_AFTER"],
        )
        self.assertEqual(trigger["chance"], 1.0)
        self.assertEqual(trigger["conditions"], {"subject_side": "ALLY"})
        up, down = trigger["actions"]
        self.assertEqual(up["state_id"], "arena_outgoing_up")
        self.assertEqual(up["rate"], 0.35)
        self.assertEqual(
            up["rate_scaling"],
            {"attribute": "ATTACK", "a": 95, "b": 175, "c": 1},
        )
        self.assertEqual(up["rate_cap"], 0.8)
        self.assertEqual(up["requirement"], "normal_attack")
        self.assertTrue(up["consume_on_hit"])
        self.assertEqual(up["stack_mode"], "accumulate")
        self.assertEqual(up["max_stacks"], 5)
        self.assertEqual(down["state_id"], "arena_incoming_down")
        self.assertEqual(down["rate"], 0.2)
        self.assertEqual(
            down["rate_scaling"],
            {"attribute": "DEFENSE", "a": 80, "b": 160, "c": 1},
        )
        self.assertEqual(down["rate_cap"], 0.9)
        self.assertTrue(down["consume_on_hit"])
        self.assertEqual(down["stack_mode"], "accumulate")
        self.assertEqual(down["max_stacks"], 5)

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["st_ma_dai"]
        self.assertEqual(g["faction"], "蜀")
        self.assertEqual(g["command_cost"], 6)
        self.assertEqual(g["star"], 5)
        self.assertEqual(
            g["aptitudes"],
            {"CAVALRY": "S", "SHIELD": "B", "BOW": "C", "SPEAR": "A",
             "SIEGE": "C"},
        )
        self.assertEqual(g["base_attributes"]["attack"], 92.0)
        self.assertEqual(g["growth"]["attack"], 2.03)
        # 政治/魅力与三战马岱一致（含成长）
        self.assertEqual(g["base_attributes"]["politics"], 54.0)
        self.assertEqual(g["base_attributes"]["charisma"], 74.0)
        self.assertEqual(g["growth"]["politics"], 0.5)
        self.assertEqual(g["growth"]["charisma"], 0.8)
        self.assertEqual(g["inherent_skill"], "st_feng_ling_hu_shu")


class ChargeTests(unittest.TestCase):

    def test_no_stacks_without_allies(self) -> None:
        # 友军不含自己：马岱独队，自己的普攻不触发叠层。
        battle = _battle(
            [
                {"generals": [
                    _g("ST马岱", speed=100, position="COMMANDER",
                       inherent_skill="st_feng_ling_hu_shu"),
                ]},
                {"generals": [_g("敌", speed=50, position="COMMANDER")]},
            ],
            skill_lib={"st_feng_ling_hu_shu":
                       _LIB["skill_library"]["st_feng_ling_hu_shu"]},
            rounds=3, seed=7,
        )
        battle.run()
        self.assertFalse(_state_events(battle, "arena_outgoing_up"))
        self.assertFalse(_state_events(battle, "arena_incoming_down"))

    def test_ally_actions_stack_and_consume(self) -> None:
        # 友军普攻叠层；马岱普攻一次性结算清零 outgoing；受击清零 incoming。
        battle = _battle(
            [
                {"generals": [
                    _g("友", speed=100, attack=1, position="COMMANDER"),
                    _g("ST马岱", speed=50, position="DEPUTY_1",
                       inherent_skill="st_feng_ling_hu_shu"),
                ]},
                {"generals": [
                    _g("敌", speed=60, attack=150, position="COMMANDER"),
                ]},
            ],
            skill_lib={"st_feng_ling_hu_shu":
                       _LIB["skill_library"]["st_feng_ling_hu_shu"]},
            rounds=4, seed=7,
        )
        battle.run()
        applied_up = [
            e for e in _state_events(battle, "arena_outgoing_up")
            if e.event_type.name == "STATE_APPLIED"
        ]
        applied_down = [
            e for e in _state_events(battle, "arena_incoming_down")
            if e.event_type.name == "STATE_APPLIED"
        ]
        self.assertTrue(applied_up, "友军普攻应触发增伤叠层")
        self.assertTrue(applied_down, "友军普攻应触发减伤叠层")
        # 一次性结算清零：普攻后 outgoing 移除
        removed_up = [
            e for e in _state_events(battle, "arena_outgoing_up")
            if e.event_type.name in ("STATE_REMOVED", "STATE_EXPIRED")
        ]
        self.assertTrue(removed_up, "下次普攻后增伤层应一次性清零")
        # 敌方打人（普攻打主将或马岱）：若马岱受击则 incoming 清零——
        # 无论哪种，主将受击不消耗马岱的层。
        madai_normal = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.actor_id == "A2"
            and (e.payload or {}).get("source_type") == "NORMAL_ATTACK"
        ]
        self.assertTrue(madai_normal, "马岱应有普攻")

    def test_incoming_consumed_on_damage_taken(self) -> None:
        # 敌方专打马岱（速度差 + 单挑位）：受击后 incoming 一次性清零。
        battle = _battle(
            [
                {"generals": [
                    _g("ST马岱", speed=100, position="COMMANDER",
                       inherent_skill="st_feng_ling_hu_shu"),
                    _g("友", speed=90, attack=1, position="DEPUTY_1"),
                ]},
                {"generals": [
                    _g("敌", speed=60, attack=150, position="COMMANDER"),
                ]},
            ],
            skill_lib={"st_feng_ling_hu_shu":
                       _LIB["skill_library"]["st_feng_ling_hu_shu"]},
            rounds=2, seed=7,
        )
        battle.run()
        hits_on_madai = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.target_id == "A1"
            and int((e.payload or {}).get("damage", 0)) > 0
        ]
        self.assertTrue(hits_on_madai, "敌方普攻应打到主将马岱")
        removed_down = [
            e for e in _state_events(battle, "arena_incoming_down", "A1")
            if e.event_type.name in ("STATE_REMOVED", "STATE_EXPIRED")
        ]
        self.assertTrue(removed_down, "下次受到伤害后减伤层应一次性清零")

    def test_skill_damage_does_not_consume_outgoing(self) -> None:
        # requirement normal_attack：只有普攻消耗增伤层。马岱带主动探针
        # 探针（100% 发动、无普攻），增伤层应始终在场（无移除事件）。
        battle = _battle(
            [
                {"generals": [
                    _g("友", speed=100, attack=1, position="COMMANDER"),
                    _g("ST马岱", speed=50, position="DEPUTY_1",
                       inherent_skill="st_feng_ling_hu_shu",
                       carried_skills=["probe_active"]),
                ]},
                {"generals": [
                    _g("敌", speed=60, attack=1, defense=500,
                       position="COMMANDER"),
                ]},
            ],
            skill_lib={
                "st_feng_ling_hu_shu":
                    _LIB["skill_library"]["st_feng_ling_hu_shu"],
                "probe_active": _ACTIVE_PROBE,
            },
            rounds=3, seed=7,
        )
        battle.run()
        madai_skill_damage = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.actor_id == "A2"
            and (e.payload or {}).get("source_type") == "SKILL"
        ]
        self.assertTrue(madai_skill_damage, "马岱应释放主动探针")
        removed_up = [
            e for e in _state_events(battle, "arena_outgoing_up")
            if e.event_type.name == "STATE_REMOVED"
        ]
        self.assertTrue(removed_up, "普攻应消耗增伤层（主动与普攻同轮发生）")
        all_events = battle.context.event_bus.history
        for removal in removed_up:
            preceding = [
                e for e in all_events
                if e.sequence < removal.sequence
                and e.event_type.name == "DAMAGE_DEALT" and e.actor_id == "A2"
            ]
            self.assertTrue(
                preceding,
                "移除事件前应有马岱的伤害事件",
            )
            self.assertEqual(
                (preceding[-1].payload or {}).get("source_type"),
                "NORMAL_ATTACK",
                "增伤层只应被普攻消耗（战法伤害不匹配 requirement）",
            )

    def test_rate_value_and_cap(self) -> None:
        # 单层幅度：0.35×(武力+95)/175，单层封顶 0.8。
        def first_rate(attack):
            battle = _battle(
                [
                    {"generals": [
                        _g("友", speed=100, attack=1, position="COMMANDER"),
                        _g("ST马岱", speed=50, attack=attack,
                           position="DEPUTY_1",
                           inherent_skill="st_feng_ling_hu_shu"),
                    ]},
                    {"generals": [
                        _g("敌", speed=60, attack=150,
                           position="COMMANDER"),
                    ]},
                ],
                skill_lib={"st_feng_ling_hu_shu":
                           _LIB["skill_library"]["st_feng_ling_hu_shu"]},
                rounds=1, seed=7,
            )
            battle.run()
            events = [
                e for e in _state_events(battle, "arena_outgoing_up")
                if e.event_type.name == "STATE_APPLIED"
            ]
            self.assertTrue(events)
            rp = events[0].payload.get("runtime_params")
            return float(rp.get("rate") if isinstance(rp, dict)
                         else getattr(rp, "rate"))

        self.assertAlmostEqual(first_rate(200), 0.35 * (200 + 95) / 175,
                               delta=0.01)
        # 武力 500：0.35×595/175 ≈ 1.19 → 封顶 0.8
        self.assertAlmostEqual(first_rate(500), 0.8, delta=0.001)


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
                # 藤甲兵（马岱自带携带）要求全队盾兵。
                {"generals": [gg("guan_yu", troop_type="SHIELD"),
                              gg("st_ma_dai", troop_type="SHIELD"),
                              gg("st_dian_wei", troop_type="SHIELD")]},
                {"generals": [gg("sp_ma_chao", troop_type="SPEAR"),
                              gg("sp_huangfu_song", troop_type="SPEAR"),
                              gg("xu_you", troop_type="SPEAR")]},
            ],
        }
        config, _ = build_battle_config(lineup, catalog=catalog)
        result = runner.simulate(config, seed=3)
        self.assertTrue(result.rounds_completed >= 1)
        self.assertIn("奉令护蜀", result.report_text)


if __name__ == "__main__":
    unittest.main()

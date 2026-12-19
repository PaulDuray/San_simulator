# -*- coding:utf-8 -*-
"""ST典韦（st_dian_wei，v5.08）+ 舍身卫主（v5.09 护卫改版）。

口径（用户 2026-12-17 三轮裁决）：受敌军伤害时 60% 概率反击（兵刃 120%，
受武力影响=只强调类型不配 scaling）；副将时前 3 回合为友军全体施加「护卫」
状态——敌军对友军造成的**兵刃**伤害目标转移为典韦（escort +
redirect_damage_types [WEAPON]，含兵刃型持续伤害；谋略照常打被护卫者）。

防御判定顺序（同一目标）＝规避 → 护卫 → 抵御：规避成功则无伤害事件
（护卫不参与不消耗）；规避失效才咨询护卫——护卫有效即转移（视作一次新的
伤害事件：对典韦重新掷规避→抵御并按典韦属性状态结算）；护卫无效才轮到
被护卫者抵御。转移不是规避：必中只压制规避/抵御，对转移本身无效；
嘲讽/锁定只决定原定目标，不影响随后的转移。政治/魅力取官方典韦值
（slgsim：政治 29/0.1、魅力 58/0.12）。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena import runner  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.web_data import build_battle_config, load_catalog  # noqa: E402
from battle_arena.damage_rules import (  # noqa: E402
    EscortStateParams,
    make_escort_damage_redirector,
)

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

# AOE 谋略探针：目标确定覆盖主将（单体随机在护卫转移改变 RNG 流后
# 可能连续选中典韦，不适合做「谋略照常打主将」断言）。
_AOE_STRATEGY_PROBE = {
    "name": "AOE谋略探针", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "SELF",
    "triggers": [],
    "actions": [{
        "type": "damage", "target": "FIXED_ALL_ENEMIES",
        "damage_type": "STRATEGY", "coefficient": 1.0,
    }],
}
_WEAPON_SKILL_PROBE = {
    "name": "兵刃战法探针", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "triggers": [],
    "actions": [{
        "type": "damage", "target": "SINGLE_RANDOM_ENEMY",
        "damage_type": "WEAPON", "coefficient": 1.0,
    }],
}
# 锁定探针（chance 1.0 版天下无双 ACTIVE_SKILL_BEFORE 段）：主动战法敌方
# 目标必选敌方主将——验证「锁定只决定原定目标，不影响随后的护卫转移」。
_LOCK_PROBE = {
    "name": "锁定探针", "type": "PASSIVE", "target": "SELF",
    "triggers": [{
        "event": "ACTIVE_SKILL_BEFORE", "chance": 1.0,
        "actions": [{"type": "redirect_skill_targets",
                     "target": "ENEMY_COMMANDER"}],
    }],
}
# 溃逃探针（rout = 兵刃型持续伤害）：验证兵刃 dot 同样被护卫转移。
_ROUT_PROBE = {
    "name": "溃逃探针", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "rout",
         "continuous_damage_coefficient": 0.5,
         "target": "FIXED_ALL_ENEMIES", "duration": 3, "removable": True},
    ]}],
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


def _dian_wei_team(*, third=None, dian_wei_defense=200):
    generals = [
        _g("主将", speed=90, attack=1, position="COMMANDER"),
        _g("ST典韦", speed=50, defense=dian_wei_defense, position="DEPUTY_1",
           inherent_skill="st_she_shen_wei_zhu"),
    ]
    if third is not None:
        generals.append(third)
    return generals


_SHE_LIB = {"st_she_shen_wei_zhu":
            _LIB["skill_library"]["st_she_shen_wei_zhu"]}


class ShapeTests(unittest.TestCase):

    def test_skill_shape(self) -> None:
        she = _LIB["skill_library"]["st_she_shen_wei_zhu"]
        self.assertEqual(she["type"], "PASSIVE")
        counter, escort = she["triggers"]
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
        self.assertEqual(escort["event"], "PRE_BATTLE_SKILL")
        self.assertEqual(
            escort["conditions"], {"owner_position": "NOT_COMMANDER"}
        )
        cond = escort["actions"][0]
        self.assertEqual(cond["type"], "conditional")
        self.assertEqual(cond["iterate"], "ALL_ALLIES")
        state = cond["actions"][0]
        self.assertEqual(state["state_id"], "escort")
        self.assertEqual(state["redirect_damage_types"], ["WEAPON"])
        self.assertEqual(state["duration"], 3)
        self.assertTrue(state["removable"])

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["st_dian_wei"]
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
        self.assertEqual(g["inherent_skill"], "st_she_shen_wei_zhu")


class EscortTests(unittest.TestCase):
    """副将时前 3 回合护卫友军全体（兵刃伤害目标转移给典韦）。"""

    def test_escort_applied_to_allies_except_self(self) -> None:
        # iterate ALL_ALLIES 排除施加者：主将与第三人有护卫，典韦自己没有。
        battle = _battle(
            [
                {"generals": _dian_wei_team(
                    third=_g("第三人", speed=80, position="DEPUTY_2"))},
                {"generals": [_g("敌", speed=60, attack=1,
                                 position="COMMANDER")]},
            ],
            skill_lib=_SHE_LIB, rounds=1, seed=7,
        )
        battle.run()
        owners = {
            e.target_id for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "escort"
        }
        self.assertEqual(owners, {"A1", "A3"}, f"应护卫 A1/A3：{owners}")

    def test_weapon_damage_redirected_to_dian_wei(self) -> None:
        # 敌方普攻（兵刃）打主将：前 3 回合全部转移——主将零伤害事件。
        battle = _battle(
            [
                {"generals": _dian_wei_team()},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib=_SHE_LIB, rounds=3, seed=7,
        )
        battle.run()
        commander_hits = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.target_id == "A1"
            and int((e.payload or {}).get("damage", 0)) > 0
        ]
        self.assertFalse(
            commander_hits,
            f"前 3 回合敌兵刃伤害应由护卫转移：{commander_hits}",
        )
        dian_wei = battle.context.units.get("A2")
        self.assertLess(dian_wei.troops, dian_wei.max_troops,
                        "典韦应承受转移的兵刃伤害")

    def test_weapon_skill_damage_redirected(self) -> None:
        # 兵刃战法动作同样转移（全部伤害源口径）。
        battle = _battle(
            [
                {"generals": _dian_wei_team()},
                {"generals": [
                    _g("敌将", speed=60, attack=150, position="COMMANDER",
                       carried_skills=["probe_weapon"]),
                ]},
            ],
            skill_lib={**_SHE_LIB, "probe_weapon": _WEAPON_SKILL_PROBE},
            rounds=3, seed=7,
        )
        battle.run()
        skill_hits_on_commander = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.target_id == "A1"
            and int((e.payload or {}).get("damage", 0)) > 0
        ]
        self.assertFalse(
            skill_hits_on_commander,
            f"兵刃战法伤害也应被护卫转移：{skill_hits_on_commander}",
        )
        dian_wei = battle.context.units.get("A2")
        self.assertLess(dian_wei.troops, dian_wei.max_troops,
                        "典韦应承受转移的兵刃战法伤害")

    def test_strategy_damage_not_redirected(self) -> None:
        # 敌方 AOE 谋略伤害：转移范围限兵刃，主将照常掉血。
        battle = _battle(
            [
                {"generals": _dian_wei_team(dian_wei_defense=10)},
                {"generals": [
                    _g("敌法师", speed=60, attack=1, intelligence=300,
                       position="COMMANDER",
                       carried_skills=["probe_aoe_strategy"]),
                ]},
            ],
            skill_lib={**_SHE_LIB, "probe_aoe_strategy": _AOE_STRATEGY_PROBE},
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
            "谋略伤害不在转移范围，主将应照常受伤",
        )

    def test_weapon_dot_redirected(self) -> None:
        # 兵刃型持续伤害（溃逃 rout）同样转移给典韦。
        battle = _battle(
            [
                {"generals": _dian_wei_team()},
                {"generals": [
                    _g("敌_dot", speed=60, attack=1, intelligence=300,
                       position="COMMANDER", carried_skills=["probe_rout"]),
                ]},
            ],
            skill_lib={**_SHE_LIB, "probe_rout": _ROUT_PROBE},
            rounds=3, seed=7,
        )
        battle.run()
        dot_hits_on_commander = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.target_id == "A1"
            and str((e.payload or {}).get("source_type", "")).upper()
            == "PERIODIC_DAMAGE"
            and int((e.payload or {}).get("damage", 0)) > 0
        ]
        self.assertFalse(
            dot_hits_on_commander,
            f"兵刃型持续伤害（溃逃）应由护卫转移：{dot_hits_on_commander}",
        )
        dian_wei = battle.context.units.get("A2")
        self.assertLess(
            dian_wei.troops, dian_wei.max_troops,
            "典韦应承受转移的兵刃持续伤害（溃逃 tick 或其自身溃逃）",
        )

    def test_settlement_uses_dian_wei(self) -> None:
        # 转移后按典韦属性结算：同样的攻击，典韦防御高时掉血明显更少。
        def _run(defense: int) -> int:
            battle = _battle(
                [
                    {"generals": _dian_wei_team(dian_wei_defense=defense)},
                    {"generals": [_g("敌", speed=60, attack=150,
                                     position="COMMANDER")]},
                ],
                skill_lib=_SHE_LIB, rounds=3, seed=7,
            )
            battle.run()
            return 10000 - battle.context.units["A2"].troops

        low = _run(50)
        high = _run(500)
        self.assertGreater(low, 0, "低防参照局典韦应掉血")
        self.assertLess(
            high * 2, low,
            f"转移后结算应按典韦防御（高防 500 掉血 {high} 应远小于"
            f"低防 50 掉血 {low}）",
        )

    def test_commander_dian_wei_does_not_apply(self) -> None:
        # 典韦为主将时 owner_position NOT_COMMANDER 不成立，不施加护卫。
        battle = _battle(
            [
                {"generals": [
                    _g("ST典韦", speed=50, position="COMMANDER",
                       inherent_skill="st_she_shen_wei_zhu"),
                    _g("副将", speed=10, position="DEPUTY_1"),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib=_SHE_LIB, rounds=3, seed=7,
        )
        battle.run()
        applied = [
            e for e in _history(battle, "STATE_APPLIED")
            if (e.payload or {}).get("state_id") == "escort"
        ]
        self.assertFalse(applied, "主将典韦不应施加护卫")

    def test_escort_expires_after_round_3(self) -> None:
        # duration 3：第 4 回合起护卫到期，敌兵刃伤害照常打主将。
        battle = _battle(
            [
                {"generals": _dian_wei_team()},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib=_SHE_LIB, rounds=5, seed=7,
        )
        battle.run()
        commander = battle.context.units["A1"]
        self.assertLess(
            commander.troops, commander.max_troops,
            "第 4 回合起护卫到期，主将应开始承受兵刃伤害",
        )


class DefenseOrderTests(unittest.TestCase):
    """防御判定顺序（v5.14）：护卫在「被选择为伤害目标」即转移，早于伤害前
    事件与一切防御判定；原目标不掷规避。转移后对护卫者：规避 → 抵御。"""

    _EVASION_SELF = {
        "name": "规避探针", "type": "PASSIVE", "target": "SELF",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                      "actions": [{"type": "state", "state_id": "evasion",
                                   "effect_chance": 1.0, "target": "SELF",
                                   "duration": 5, "removable": True}]},
                     ],
    }

    def test_target_evasion_does_not_block_escort(self) -> None:
        # v5.14：主将规避 100% 也不例外——护卫转移早于规避判定，原目标
        # 根本不掷规避，伤害照样转给典韦（主将无伤、典韦掉血）。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER",
                       carried_skills=["probe_evade"]),
                    _g("ST典韦", speed=50, position="DEPUTY_1",
                       inherent_skill="st_she_shen_wei_zhu"),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib={**_SHE_LIB, "probe_evade": self._EVASION_SELF},
            rounds=3, seed=7,
        )
        battle.run()
        commander = battle.context.units["A1"]
        dian_wei = battle.context.units["A2"]
        self.assertEqual(commander.troops, commander.max_troops,
                         "被护卫的主将不应受伤")
        self.assertLess(dian_wei.troops, dian_wei.max_troops,
                        "v5.14 护卫转移早于规避——原目标的规避不参与判定，典韦掉血")

    def test_dian_wei_evasion_rolls_after_redirect(self) -> None:
        # 转移视作新的伤害事件：典韦规避 100% → 转移后再掷规避成功，
        # 主将与典韦都无伤。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER"),
                    _g("ST典韦", speed=50, position="DEPUTY_1",
                       inherent_skill="st_she_shen_wei_zhu",
                       carried_skills=["probe_evade"]),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib={**_SHE_LIB, "probe_evade": self._EVASION_SELF},
            rounds=3, seed=7,
        )
        battle.run()
        commander = battle.context.units["A1"]
        dian_wei = battle.context.units["A2"]
        self.assertEqual(commander.troops, commander.max_troops,
                         "被护卫的主将不应受伤")
        self.assertEqual(dian_wei.troops, dian_wei.max_troops,
                         "转移后应对典韦重新掷规避——规避成功典韦亦无伤")

    def test_barrier_still_works_when_escort_invalid(self) -> None:
        # 护卫无效路径（谋略伤害不在范围）→ 原目标抵御照常。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, defense=10, intelligence=10,
                       position="COMMANDER", carried_skills=["probe_barrier"]),
                    _g("ST典韦", speed=50, position="DEPUTY_1",
                       inherent_skill="st_she_shen_wei_zhu"),
                ]},
                {"generals": [
                    _g("敌法师", speed=60, attack=1, intelligence=300,
                       position="COMMANDER",
                       carried_skills=["probe_aoe_strategy"]),
                ]},
            ],
            skill_lib={
                **_SHE_LIB,
                "probe_aoe_strategy": _AOE_STRATEGY_PROBE,
                "probe_barrier": {
                    "name": "抵御探针", "type": "PASSIVE", "target": "SELF",
                    "triggers": [{
                        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                        "actions": [{"type": "state", "state_id": "barrier",
                                     "uses": 2, "target": "SELF",
                                     "duration": 5, "removable": True}],
                    }],
                },
            },
            rounds=3, seed=7,
        )
        battle.run()
        barrier_removed = [
            e for e in _history(battle, "STATE_REMOVED", "STATE_EXPIRED")
            if (e.payload or {}).get("state_id") == "barrier"
            and e.target_id == "A1"
        ]
        self.assertTrue(
            barrier_removed,
            "护卫无效（谋略）路径下主将抵御应照常消耗",
        )

    def test_sure_hit_does_not_block_redirect(self) -> None:
        # 必中只压制规避/抵御，对护卫转移本身无效：转移照常、伤害落典韦。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER",
                       carried_skills=["probe_evade"]),
                    _g("ST典韦", speed=50, position="DEPUTY_1",
                       inherent_skill="st_she_shen_wei_zhu",
                       carried_skills=["probe_evade"]),
                ]},
                {"generals": [
                    _g("敌必中", speed=60, attack=150, position="COMMANDER",
                       carried_skills=["probe_sure_hit"]),
                ]},
            ],
            skill_lib={
                **_SHE_LIB,
                "probe_evade": self._EVASION_SELF,
                "probe_sure_hit": {
                    "name": "必中探针", "type": "PASSIVE", "target": "SELF",
                    "triggers": [{
                        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                        "actions": [{"type": "state", "state_id": "sure_hit",
                                     "target": "SELF", "duration": 5,
                                     "removable": True}],
                    }],
                },
            },
            rounds=3, seed=7,
        )
        battle.run()
        commander = battle.context.units["A1"]
        dian_wei = battle.context.units["A2"]
        self.assertEqual(commander.troops, commander.max_troops,
                         "被护卫的主将不应受伤（必中对转移无效）")
        self.assertLess(dian_wei.troops, dian_wei.max_troops,
                        "必中压不住护卫转移，且典韦的规避也被压制——"
                        "伤害应落典韦")


class TargetSelectionTests(unittest.TestCase):
    """嘲讽/锁定只决定原定目标，不影响随后的护卫转移。"""

    def test_locked_commander_still_redirected(self) -> None:
        # 锁定探针（chance 1.0 redirect_skill_targets）：敌主动战法必选
        # 我方主将——伤害依然被护卫转移给典韦。
        battle = _battle(
            [
                {"generals": _dian_wei_team(
                    third=_g("第三人", speed=80, position="DEPUTY_2"))},
                {"generals": [
                    _g("敌锁定", speed=60, attack=150, position="COMMANDER",
                       carried_skills=["probe_lock", "probe_weapon"]),
                ]},
            ],
            skill_lib={
                **_SHE_LIB,
                "probe_lock": _LOCK_PROBE,
                "probe_weapon": _WEAPON_SKILL_PROBE,
            },
            rounds=3, seed=7,
        )
        battle.run()
        # 战法伤害目标应为典韦 A2（原定主将被锁定、随后被转移）。
        skill_hits = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if str((e.payload or {}).get("source_type", "")).upper() == "SKILL"
            and int((e.payload or {}).get("damage", 0)) > 0
        ]
        self.assertTrue(skill_hits, "锁定探针 + 兵刃战法应造成伤害")
        targets = {e.target_id for e in skill_hits}
        self.assertNotIn("A1", targets,
                         f"锁定主将的战法伤害应被护卫转移：{targets}")
        self.assertIn("A2", targets, f"伤害应落典韦：{targets}")

    def test_taunted_normal_attack_still_redirected(self) -> None:
        # 主将嘲讽敌军：敌普攻被迫打主将——依然被护卫转移给典韦。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER",
                       carried_skills=["probe_taunt"]),
                    _g("ST典韦", speed=50, position="DEPUTY_1",
                       inherent_skill="st_she_shen_wei_zhu"),
                    _g("第三人", speed=80, position="DEPUTY_2"),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib={
                **_SHE_LIB,
                "probe_taunt": {
                    "name": "嘲讽探针", "type": "PASSIVE", "target": "SELF",
                    "triggers": [{
                        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                        "actions": [{"type": "state", "state_id": "taunt",
                                     "target": "SELF", "duration": 3,
                                     "removable": True}],
                    }],
                },
            },
            rounds=3, seed=7,
        )
        battle.run()
        normal_hits = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if str((e.payload or {}).get("source_type", "")).upper()
            == "NORMAL_ATTACK"
            and int((e.payload or {}).get("damage", 0)) > 0
        ]
        self.assertTrue(normal_hits, "敌普攻应造成伤害")
        targets = {e.target_id for e in normal_hits}
        self.assertNotIn("A1", targets,
                         f"嘲讽迫使的普攻目标（主将）应被护卫转移：{targets}")
        self.assertIn("A2", targets, f"伤害应落典韦：{targets}")


class RedirectorUnitTests(unittest.TestCase):
    """make_escort_damage_redirector 边界（类型范围/来源阵亡/来源=攻击者）。"""

    def _context(self):
        battle = _battle(
            [
                {"generals": _dian_wei_team()},
                {"generals": [_g("敌", speed=60, position="COMMANDER")]},
            ],
            skill_lib=_SHE_LIB, rounds=1, seed=7,
        )
        return battle, battle.context

    @staticmethod
    def _request(target="A1", source="B1", damage_type=None):
        from sgs_v2.battle_core.enums import DamageType
        return SimpleNamespace(
            target_id=target, source_id=source,
            damage_type=damage_type or DamageType.WEAPON,
        )

    def _add_escort(self, context, *, types):
        from sgs_v2.battle_core.state_instance import StateInstance
        context.states.add(StateInstance(
            instance_id="escort-test-1", state_id="escort", owner_id="A1",
            source_id="A2", source_skill_id=None, applied_round=1,
            applied_phase="PRE_BATTLE",
            runtime_params=EscortStateParams(
                protector_id="__applier__", redirect_damage_types=types
            ),
        ))

    def test_type_scope_filters_requests(self) -> None:
        from sgs_v2.battle_core.enums import DamageType
        battle, context = self._context()
        self._add_escort(context, types=(DamageType.WEAPON,))
        redirector = make_escort_damage_redirector(battle.systems)
        self.assertEqual(
            redirector(context, self._request()), "A2",
            "兵刃伤害在 WEAPON 范围内应转移",
        )
        self.assertIsNone(
            redirector(context, self._request(damage_type=DamageType.STRATEGY)),
            "谋略伤害不在 WEAPON 范围内不应转移",
        )

    def test_none_scope_covers_all_types(self) -> None:
        from sgs_v2.battle_core.enums import DamageType
        battle, context = self._context()
        self._add_escort(context, types=None)
        redirector = make_escort_damage_redirector(battle.systems)
        self.assertEqual(
            redirector(context, self._request(damage_type=DamageType.STRATEGY)),
            "A2",
            "None 范围 = 全部类型都转移",
        )

    def test_dead_protector_disables_redirect(self) -> None:
        battle, context = self._context()
        self._add_escort(context, types=None)
        context.units["A2"].troops = 0
        redirector = make_escort_damage_redirector(battle.systems)
        self.assertIsNone(
            redirector(context, self._request()),
            "护卫来源阵亡后不应转移",
        )

    def test_protector_as_attacker_skips_redirect(self) -> None:
        battle, context = self._context()
        self._add_escort(context, types=None)
        redirector = make_escort_damage_redirector(battle.systems)
        self.assertIsNone(
            redirector(context, self._request(source="A2")),
            "护卫来源即攻击者（混乱等友军来源自身）时不应自转",
        )


class CounterTests(unittest.TestCase):

    def test_counter_sometimes_fires(self) -> None:
        # 60% 概率：多回合受击，至少一次反击（seed 固定确定性）。
        battle = _battle(
            [
                {"generals": [
                    _g("ST典韦", speed=50, attack=300, position="COMMANDER",
                       inherent_skill="st_she_shen_wei_zhu"),
                ]},
                {"generals": [
                    _g("敌", speed=60, attack=150, defense=50,
                       position="COMMANDER"),
                ]},
            ],
            skill_lib=_SHE_LIB, rounds=5, seed=7,
        )
        battle.run()
        counters = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.actor_id == "A1" and e.target_id == "B1"
            and (e.payload or {}).get("source_type") == "SKILL"
        ]
        self.assertTrue(counters, "60% 反击在多次受击下应至少发动一次")

    def test_redirected_damage_counts_as_received(self) -> None:
        # 转移到典韦的伤害计入典韦『受到敌军伤害』→ 可触发 60% 反击。
        battle = _battle(
            [
                {"generals": _dian_wei_team(dian_wei_defense=300)},
                {"generals": [
                    _g("敌", speed=60, attack=150, defense=50,
                       position="COMMANDER"),
                ]},
            ],
            skill_lib=_SHE_LIB, rounds=4, seed=7,
        )
        battle.run()
        counters = [
            e for e in _history(battle, "DAMAGE_DEALT")
            if e.actor_id == "A2" and e.target_id == "B1"
            and (e.payload or {}).get("source_type") == "SKILL"
        ]
        self.assertTrue(
            counters,
            "典韦承受转移伤害应能触发 60% 反击（合理联动）",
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
                {"generals": [gg("zhou_tai", troop_type="SHIELD"),
                              gg("st_dian_wei", troop_type="SHIELD"),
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

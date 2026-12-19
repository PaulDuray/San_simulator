# -*- coding:utf-8 -*-
"""v5.14 护卫转移时机前移——「被选择为伤害目标」即转移，早于伤害前事件与
一切防御判定（用户 2026-12-19 口径）。

- 每段伤害流程只对最终伤害目标（护卫者）派发一次 BEFORE_DAMAGE，原目标
  不派发、不掷规避（100% 规避照样转移）；
- 护卫者自身的规避 / 攻击者的必中照常；范围外类型（谋略）不转移；
- 持续伤害跳伤、群攻派生同样跟随；群攻锚点 = 实际承受伤害的单位，
  群攻事件目标跟随护卫者（v5.14 跟随点补齐）。

（``redirected_to`` 压制突击 / 命中后、连击照常、护卫来源不可被施加护卫
见 ``test_damage_pipeline_v512`` 与 ``test_st_dian_wei``。）
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config


def _g(name, position="COMMANDER", *, speed=100, attack=200, defense=200,
       intelligence=200, troops=10000, **extra):
    base = {
        "name": name, "position": position, "attack": attack,
        "defense": defense, "speed": speed, "intelligence": intelligence,
        "troops": troops,
    }
    base.update(extra)
    return base


def _battle(teams, skills, *, rounds=2, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed, "skill_library": skills,
        "teams": [{"generals": team} for team in teams],
    })
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _events(battle, name):
    return [
        event for event in battle.context.event_bus.history
        if event.event_type.name == name
    ]


def _pre_battle(state_id, skill_id, *, target="SELF", duration=5, **params):
    return {
        "id": skill_id, "name": skill_id, "type": "COMMAND", "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [dict(
                {"type": "state", "state_id": state_id, "target": target,
                 "duration": duration, "removable": True}, **params
            )],
        }],
    }


# 携带者战前给除自己外全体施加护卫（自己成为护卫来源）——兵刃范围。
ESCORT_WEAPON = {
    "id": "escort_weapon", "name": "护卫施加", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "escort", "target": "FIXED_ALL_ALLIES",
         "duration": 5, "removable": True,
         "redirect_damage_types": ["WEAPON"]},
    ]}],
}
EVASION_SELF = _pre_battle("evasion", "evasion_self", effect_chance=1.0)
SURE_HIT_SELF = _pre_battle("sure_hit", "sure_hit_self")
TAUNT_SELF = _pre_battle("taunt", "taunt_self", target="FIXED_ALL_ENEMIES", duration=4)
CLEAVE_SELF = _pre_battle("cleave", "cleave_self", rate=0.5, duration=9)
ROUT_PROBE = _pre_battle(
    "rout", "rout_probe", target="FIXED_ALL_ENEMIES", duration=3,
    continuous_damage_coefficient=0.5,
)
STRATEGY_PROBE = {
    "id": "strategy_probe", "name": "谋略探针", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "SINGLE_ENEMY_COMMANDER",
    "damage": {"type": "STRATEGY", "coefficient": 1.0},
}


def _escort_team(*, commander_skills, escort_skills=("escort_weapon",)):
    """A 队：主将（受护）+ 副将（护卫来源）。"""

    return [
        _g("受护", speed=80, attack=1, carried_skills=list(commander_skills)),
        _g("护卫者", "DEPUTY_1", speed=70, attack=1,
           carried_skills=list(escort_skills)),
    ]


def _skill_damage(battle):
    return [
        (event.actor_id, event.target_id, int((event.payload or {}).get("damage") or 0),
         (event.payload or {}).get("source_type"), (event.payload or {}).get("source_state_id"))
        for event in _events(battle, "DAMAGE_DEALT")
    ]


class EscortTimingTests(unittest.TestCase):
    """护卫在伤害流程入口转移：早于伤害前事件与一切防御判定。"""

    def test_before_damage_dispatched_only_for_escort_source(self) -> None:
        battle = _battle(
            [_escort_team(commander_skills=["taunt_self"]),
             [_g("敌", speed=90, attack=300)]],
            {"escort_weapon": ESCORT_WEAPON, "taunt_self": TAUNT_SELF},
            rounds=1,
        )
        pairs = [
            (event.actor_id, event.target_id)
            for event in _events(battle, "BEFORE_DAMAGE")
            if event.actor_id == "B1"
        ]
        self.assertTrue(pairs, "攻击者的伤害流程应派发伤害前")
        self.assertEqual(
            {target for _, target in pairs}, {"A2"},
            "伤害前只对护卫者派发——转移早于伤害前，原目标不派发",
        )
        self.assertEqual(
            len(pairs), 1, "每段伤害流程只派发一次（不再对护卫者重入）"
        )

    def test_original_target_evasion_is_not_rolled(self) -> None:
        # 受护主将 100% 规避：原目标根本不掷规避，伤害照样转给护卫者。
        battle = _battle(
            [_escort_team(commander_skills=["taunt_self", "evasion_self"]),
             [_g("敌", speed=90, attack=300)]],
            {"escort_weapon": ESCORT_WEAPON, "taunt_self": TAUNT_SELF,
             "evasion_self": EVASION_SELF},
            rounds=1,
        )
        commander, escort = battle.context.units["A1"], battle.context.units["A2"]
        self.assertEqual(commander.troops, commander.max_troops, "受护主将无伤")
        self.assertLess(escort.troops, escort.max_troops,
                        "原目标的规避不参与判定——护卫者承受伤害")

    def test_escort_source_evasion_still_works(self) -> None:
        # 护卫者自己 100% 规避：转移后对护卫者掷规避成功，双方无伤。
        battle = _battle(
            [_escort_team(commander_skills=["taunt_self"],
                          escort_skills=("escort_weapon", "evasion_self")),
             [_g("敌", speed=90, attack=300)]],
            {"escort_weapon": ESCORT_WEAPON, "taunt_self": TAUNT_SELF,
             "evasion_self": EVASION_SELF},
            rounds=1,
        )
        for unit_id in ("A1", "A2"):
            unit = battle.context.units[unit_id]
            self.assertEqual(unit.troops, unit.max_troops,
                             f"{unit_id} 不应受伤——护卫者规避成功")

    def test_attacker_sure_hit_beats_escort_evasion(self) -> None:
        battle = _battle(
            [_escort_team(commander_skills=["taunt_self"],
                          escort_skills=("escort_weapon", "evasion_self")),
             [_g("敌", speed=90, attack=300, carried_skills=["sure_hit_self"])]],
            {"escort_weapon": ESCORT_WEAPON, "taunt_self": TAUNT_SELF,
             "evasion_self": EVASION_SELF, "sure_hit_self": SURE_HIT_SELF},
            rounds=1,
        )
        escort = battle.context.units["A2"]
        self.assertLess(escort.troops, escort.max_troops,
                        "必中压制护卫者的规避——护卫者掉血")

    def test_weapon_scope_leaves_strategy_damage_on_holder(self) -> None:
        # 谋略伤害不在护卫范围：落在受护主将；随后的普攻转给护卫者。
        battle = _battle(
            [_escort_team(commander_skills=["taunt_self"]),
             [_g("敌", speed=90, attack=300, inherent_skill=STRATEGY_PROBE)]],
            {"escort_weapon": ESCORT_WEAPON, "taunt_self": TAUNT_SELF,
             "strategy_probe": STRATEGY_PROBE},
            rounds=1,
        )
        rows = _skill_damage(battle)
        strategy = [row for row in rows if row[3] == "SKILL"]
        normal = [row for row in rows if row[3] == "NORMAL_ATTACK" and row[0] == "B1"]
        self.assertTrue(strategy and normal)
        self.assertEqual({row[1] for row in strategy}, {"A1"},
                         "谋略伤害不转移，落在受护主将")
        self.assertEqual({row[1] for row in normal}, {"A2"},
                         "兵刃普攻转移给护卫者")


class EscortFollowThroughTests(unittest.TestCase):
    """持续伤害跳伤与群攻派生跟随实际伤害目标。"""

    def test_weapon_dot_tick_redirected(self) -> None:
        # 溃逃（兵刃持续伤害）跳伤同样走伤害流程入口——受护主将的跳伤转给护卫者。
        battle = _battle(
            [_escort_team(commander_skills=[]),
             [_g("敌", speed=90, attack=1, carried_skills=["rout_probe"])]],
            {"escort_weapon": ESCORT_WEAPON, "rout_probe": ROUT_PROBE},
            rounds=2,
        )
        ticks = [row for row in _skill_damage(battle) if row[4] == "rout"]
        self.assertTrue(ticks, "应有溃逃跳伤")
        # 溃逃施加给敌方全体（受护主将与护卫者各有一个实例）：受护主将
        # 身上的实例跳伤时走伤害流程入口 → 转移给护卫者。
        a1_rout = [
            event for event in _events(battle, "STATE_APPLIED")
            if (event.payload or {}).get("state_id") == "rout"
            and event.target_id == "A1"
        ]
        self.assertTrue(a1_rout, "受护主将应有溃逃实例")
        self.assertNotIn(
            "A1", {row[1] for row in ticks},
            "受护主将不吃任何溃逃跳伤（自己身上的跳伤转给护卫者）",
        )

    def test_cleave_events_and_troops_follow_escort_source(self) -> None:
        # 全队受同一护卫者保护：主伤害与每段群攻派生都转移到护卫者，
        # 群攻事件的 target 同样是护卫者（v5.14 跟随点补齐）。
        battle = _battle(
            [
                [
                    _g("甲", speed=80, attack=1),
                    _g("乙", "DEPUTY_1", speed=79, attack=1),
                    _g("护卫者", "DEPUTY_2", speed=78, attack=1,
                       carried_skills=["escort_weapon"]),
                ],
                [_g("敌", speed=90, attack=300, carried_skills=["cleave_self"])],
            ],
            {"escort_weapon": ESCORT_WEAPON, "cleave_self": CLEAVE_SELF},
            rounds=1,
        )
        dealt = [row for row in _skill_damage(battle) if row[0] == "B1"]
        cleave_rows = [row for row in dealt if row[3] == "CLEAVE"]
        self.assertTrue(cleave_rows, "应产生群攻派生伤害")
        self.assertEqual(
            {row[1] for row in dealt}, {"A3"},
            "主伤害与群攻派生全部落在护卫者身上（事件目标跟随）",
        )
        for unit_id in ("A1", "A2"):
            unit = battle.context.units[unit_id]
            self.assertEqual(unit.troops, unit.max_troops,
                             f"{unit_id} 不应掉血")
        self.assertLess(
            battle.context.units["A3"].troops,
            battle.context.units["A3"].max_troops,
        )

    def test_cleave_anchor_is_the_unit_that_took_damage(self) -> None:
        # 只有主将受护（护卫者只把护卫给主将）：主伤害落在护卫者 → 群攻
        # 锚点 = 护卫者（实际承伤者），溅射对象是「其余敌军」= 原目标与
        # 第三人。让护卫者被主伤害打死：原目标身上的护卫随之失效，溅射
        # 落在原目标与第三人身上（旧实现锚在原目标：溅射对象是已阵亡的
        # 护卫者与第三人，原目标毫发无伤）。
        escort_commander = _pre_battle(
            "escort", "escort_commander",
            target="SINGLE_ALLY_PRIORITY_COMMANDER", duration=5,
            redirect_damage_types=["WEAPON"],
        )
        battle = _battle(
            [
                [
                    _g("受护", speed=80, attack=1, carried_skills=["taunt_self"]),
                    _g("护卫者", "DEPUTY_1", speed=70, attack=1, troops=100,
                       carried_skills=["escort_commander"]),
                    _g("第三人", "DEPUTY_2", speed=60, attack=1),
                ],
                [_g("敌", speed=90, attack=300, carried_skills=["cleave_self"])],
            ],
            {"escort_commander": escort_commander, "taunt_self": TAUNT_SELF,
             "cleave_self": CLEAVE_SELF},
            rounds=1,
        )
        dealt = [row for row in _skill_damage(battle) if row[0] == "B1"]
        main = [row for row in dealt if row[3] == "NORMAL_ATTACK"]
        self.assertEqual({row[1] for row in main}, {"A2"}, "主伤害转给护卫者")
        escort = battle.context.units["A2"]
        self.assertFalse(escort.is_alive, "护卫者被主伤害打死")
        cleave_targets = {row[1] for row in dealt if row[3] == "CLEAVE"}
        self.assertEqual(cleave_targets, {"A1", "A3"},
                         "溅射落在其余敌军：原目标与第三人")


if __name__ == "__main__":
    unittest.main()

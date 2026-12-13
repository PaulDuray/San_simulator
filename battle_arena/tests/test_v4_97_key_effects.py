# -*- coding: utf-8 -*-
"""v4.97 四个「写了不生效」键修正为生效的回归测试。

1. 特殊状态效果级 ``rate_floor``（藏器/择时口径）：施加冻结时
   ``rate × 缩放`` 之后夹下限。
2. ``heal_by_damage`` / ``settle_dot`` 动作的 ``target_count``：整数或
   ``[min, max]`` 区间（此前带该键解析期 NameError）。
3. ``cleanse`` 的 ``max`` 区间（动作 + 顶层简写）：随机取数量（此前动作
   写区间静默变成不限数量、顶层写区间报错）。
4. ``state`` / ``recovery`` 动作的 ``target_count`` 区间（此前静默按缺省
   1 人）。
"""
import copy
import json
import unittest

from battle_arena.builder import build_battle
from battle_arena.config import _parse_special_states, parse_config
from battle_arena import special_states as ss


def _general(name, pos, atk=10, dfn=100, spd=90):
    return {"name": name, "position": pos, "troops": 8000, "attack": atk,
            "defense": dfn, "speed": spd, "intelligence": 120}


_A3 = [_general("甲", "COMMANDER", 10, 100, 90),
       _general("甲二", "DEPUTY_1", 10, 100, 85),
       _general("甲三", "DEPUTY_2", 10, 100, 80)]
_B3 = [_general("乙", "COMMANDER", 400, 10, 300),
       _general("乙二", "DEPUTY_1", 400, 10, 295),
       _general("乙三", "DEPUTY_2", 400, 10, 290)]


def _battle_two_teams(skill_a_id, skill_a, *, seed=7, extra_skills=None,
                      extra_b=None):
    b_skills = dict(extra_skills or {})
    b_leaders = [dict(_B3[0],
                      **({"inherent_skill": b_skills.pop("_b_leader")} if "_b_leader" in b_skills else {}))]
    skill_library = {skill_a_id: skill_a}
    skill_library.update(b_skills)
    config = {
        "skill_library": skill_library,
        "teams": [
            {"generals": [dict(_A3[0], inherent_skill=skill_a_id)]
             + _A3[1:]},
            {"generals": b_leaders + _B3[1:] + (extra_b or [])},
        ],
    }
    battle = build_battle(parse_config(config), seed=seed)
    battle.run()
    return battle


# 给乙队主将配的全体伤害源：保证甲队 3 人在第 1 回合都掉血（recovery /
# heal_by_damage 的受治疗人数不受"没掉血"限制）。
_B_AOE_SKILL = {"id": "_b_leader", "name": "全体伤害", "type": "PASSIVE",
                "target": "SELF",
                "triggers": [{"event": "ROUND_START",
                              "conditions": {"all": [{"max_round": 2}]},
                              "actions": [{"type": "damage",
                                           "damage_type": "WEAPON",
                                           "coefficient": 0.05,
                                           "target": "FIXED_ALL_ENEMIES"}]}]}


def _removed_reason(battle, reason):
    return [
        (e.target_id, (e.payload or {}).get("instance_id"))
        for e in battle.context.event_bus.history
        if e.event_type.name == "STATE_REMOVED"
        and (e.payload or {}).get("reason") == reason
    ]


class EffectRateFloorTests(unittest.TestCase):
    """特殊状态效果级 rate_floor：冻结时夹下限（藏器/择时口径）。"""

    def _freeze(self, defn, attribute_values):
        params = ss.build_special_state_params(
            defn, rate=None, attribute_values=attribute_values
        )
        return params.special_effects

    def test_floor_lifts_rate_when_scaling_below(self):
        _parse_special_states({
            "x": {"name": "x", "side": "buff",
                  "effects": [{"kind": "damage_received_down", "rate": 0.2,
                               "rate_scaling_attribute": "DEFENSE",
                               "rate_scaling_a": 293, "rate_scaling_b": 293,
                               "rate_scaling_c": 1, "rate_floor": 0.3}]},
        }, "$.t")
        effects = self._freeze(ss.get_special_state_def("x"), {"DEFENSE": 0.0})
        self.assertAlmostEqual(effects[0].rate, 0.3)

    def test_rate_above_floor_unchanged(self):
        _parse_special_states({
            "x": {"name": "x", "side": "buff",
                  "effects": [{"kind": "damage_received_down", "rate": 0.2,
                               "rate_scaling_attribute": "DEFENSE",
                               "rate_scaling_a": 293, "rate_scaling_b": 293,
                               "rate_scaling_c": 1, "rate_floor": 0.3}]},
        }, "$.t")
        effects = self._freeze(ss.get_special_state_def("x"), {"DEFENSE": 293.0})
        self.assertAlmostEqual(effects[0].rate, 0.4)

    def test_real_cang_qi_ze_shi_floors(self):
        data = json.load(open("data/skills.json", encoding="utf-8"))
        _parse_special_states(data.get("special_states"), "$.special_states")
        cang = self._freeze(ss.get_special_state_def("cang_qi"), {"DEFENSE": 0.0})
        self.assertAlmostEqual(cang[0].rate, 0.3)
        ze = self._freeze(ss.get_special_state_def("ze_shi"), {"ATTACK": 0.0})
        self.assertAlmostEqual(ze[0].rate, 0.18)

    def test_floor_requires_rate(self):
        with self.assertRaises(Exception):
            _parse_special_states({
                "x": {"name": "x", "side": "buff",
                      "effects": [{"kind": "damage_received_down",
                                   "rate_floor": 0.3}]},
            }, "$.t")


class HealByDamageTargetCountTests(unittest.TestCase):
    """heal_by_damage 动作 target_count：整数与区间；解析不再 NameError。"""

    def _skill(self, target_count):
        action = {"type": "damage", "damage_type": "WEAPON",
                  "coefficient": 0.2, "target": "FIXED_ALL_ENEMIES"}
        heal = {"type": "heal_by_damage", "ratio": 0.3,
                "target": "CHOOSE_N_RANDOM_TEAM"}
        if target_count is not None:
            heal["target_count"] = target_count
        return {"id": "s", "name": "s", "type": "PASSIVE", "target": "SELF",
                "triggers": [{"event": "ROUND_START",
                              "conditions": {"all": [{"min_round": 2,
                                                      "max_round": 2}]},
                              "actions": [action, heal]}]}

    def _healed_counts(self, target_count, seeds=range(1, 9)):
        skill = self._skill(target_count)
        out = []
        for seed in seeds:
            battle = _battle_two_teams("s", skill, seed=seed,
                                       extra_skills={"_b_leader": _B_AOE_SKILL})
            out.append(len({
                e.target_id for e in battle.context.event_bus.history
                if e.event_type.name == "TROOPS_RECOVERED"
            }))
        return out

    def test_parse_no_name_error(self):
        # 此前带 target_count 解析期抛 NameError（_parse_target_count_fields
        # 不存在）。
        parse_config({
            "skill_library": {"s": self._skill([1, 2])},
            "teams": [{"generals": [_A3[0]]}, {"generals": [_B3[0]]}],
        })

    def test_fixed_count_two(self):
        counts = self._healed_counts(2)
        self.assertTrue(all(c == 2 for c in counts), counts)

    def test_range_one_two(self):
        counts = self._healed_counts([1, 2])
        self.assertTrue(all(c in (1, 2) for c in counts), counts)
        self.assertIn(1, counts)
        self.assertIn(2, counts)

    def test_settle_dot_range_parses(self):
        parse_config({
            "skill_library": {"s": {"id": "s", "name": "s", "type": "PASSIVE",
                                    "target": "SELF",
                                    "triggers": [{"event": "ROUND_START",
                                                  "actions": [{"type": "settle_dot",
                                                               "state_id": "burn",
                                                               "target": "CHOOSE_N_RANDOM_ENEMIES",
                                                               "target_count": [1, 2]}]}]}},
            "teams": [{"generals": [_A3[0]]}, {"generals": [_B3[0]]}],
        })


class CleanseMaxRangeTests(unittest.TestCase):
    """cleanse 的 max 区间：动作与顶层简写都随机取数量。"""

    def _debuff_holder_battle(self, cleanse_skill_id, cleanse_skill):
        debuffs = {"id": "debuffs", "name": "挂减益", "type": "COMMAND",
                   "target": "SELF",
                   "apply_states": [
                       {"state_id": "weakness", "expires_round": 5, "target": "SELF"},
                       {"state_id": "healing_ban", "expires_round": 5, "target": "SELF"},
                       {"state_id": "ambush", "expires_round": 5, "target": "SELF"}]}
        config = {
            "skill_library": {"debuffs": debuffs,
                              cleanse_skill_id: cleanse_skill},
            "teams": [
                {"generals": [dict(_A3[0], inherent_skill="debuffs"),
                              dict(_A3[1], inherent_skill=cleanse_skill_id),
                              _A3[2]]},
                {"generals": list(_B3)},
            ],
        }
        battle = build_battle(parse_config(config), seed=7)
        battle.run()
        return battle

    def _action_skill(self, max_value):
        action = {"type": "cleanse", "target": "SELF"}
        if max_value is not None:
            action["max"] = max_value
        return {"id": "cleanse", "name": "净化", "type": "PASSIVE",
                "target": "SELF",
                "triggers": [{"event": "ROUND_START",
                              "conditions": {"all": [{"min_round": 2,
                                                      "max_round": 2}]},
                              "actions": [action]}]}

    def _action_counts(self, max_value, seeds=range(1, 9)):
        out = []
        for seed in seeds:
            debuffs = {"id": "debuffs", "name": "挂减益", "type": "COMMAND",
                       "target": "SELF",
                       "apply_states": [
                           {"state_id": "weakness", "expires_round": 5,
                            "target": "SELF"},
                           {"state_id": "healing_ban", "expires_round": 5,
                            "target": "SELF"},
                           {"state_id": "ambush", "expires_round": 5,
                            "target": "SELF"}]}
            config = {
                "skill_library": {"debuffs": debuffs,
                                  "cleanse": self._action_skill(max_value)},
                "teams": [
                    # 减益与净化同体（甲）：SELF 净化作用于甲自己身上的减益。
                    {"generals": [dict(_A3[0], inherent_skill="debuffs",
                                       carried_skills=["cleanse"]),
                                  _A3[1], _A3[2]]},
                    {"generals": list(_B3)},
                ],
            }
            battle = build_battle(parse_config(config), seed=seed)
            battle.run()
            out.append(len(set(_removed_reason(battle, "CLEANSE"))))
        return out

    def test_action_range_random(self):
        counts = self._action_counts([1, 2])
        self.assertTrue(all(c in (1, 2) for c in counts), counts)
        self.assertIn(1, counts)
        self.assertIn(2, counts)

    def test_action_fixed_two(self):
        counts = self._action_counts(2)
        self.assertTrue(all(c == 2 for c in counts), counts)

    def test_action_without_max_cleans_all(self):
        counts = self._action_counts(None)
        self.assertTrue(all(c == 3 for c in counts), counts)

    def _plan_counts(self, max_value, seeds=range(1, 9)):
        out = []
        for seed in seeds:
            cleanse = {"id": "cleanse", "name": "净化", "type": "COMMAND",
                       "target": "FIXED_ALL_TEAM",
                       "apply_states": [{"state_id": "sure_hit",
                                         "expires_round": 3, "target": "SELF"}],
                       "cleanse": ({} if max_value is None
                                   else {"max": max_value})}
            debuffs = {"id": "debuffs", "name": "挂减益", "type": "COMMAND",
                       "target": "SELF",
                       "apply_states": [
                           {"state_id": "weakness", "expires_round": 5,
                            "target": "SELF"},
                           {"state_id": "healing_ban", "expires_round": 5,
                            "target": "SELF"},
                           {"state_id": "ambush", "expires_round": 5,
                            "target": "SELF"}]}
            config = {
                "skill_library": {"debuffs": debuffs, "cleanse": cleanse},
                "teams": [
                    {"generals": [dict(_A3[0], inherent_skill="debuffs"),
                                  dict(_A3[1], inherent_skill="cleanse"),
                                  _A3[2]]},
                    {"generals": list(_B3)},
                ],
            }
            battle = build_battle(parse_config(copy.deepcopy(config)), seed=seed)
            battle.run()
            out.append(len(set(_removed_reason(battle, "CLEANSE"))))
        return out

    def test_plan_range_random(self):
        counts = self._plan_counts([1, 2])
        self.assertTrue(all(c in (1, 2) for c in counts), counts)
        self.assertIn(1, counts)
        self.assertIn(2, counts)

    def test_plan_fixed_two(self):
        counts = self._plan_counts(2)
        self.assertTrue(all(c == 2 for c in counts), counts)


class StateRecoveryTargetCountRangeTests(unittest.TestCase):
    """state / recovery 动作 target_count 区间：随机取人数。"""

    def _skill(self, kind, target_count):
        action = {k: v for k, v in {
            "type": kind,
            "state_id": "weakness" if kind == "state" else None,
            "expires_round": 3 if kind == "state" else None,
            "amount": 100 if kind == "recovery" else None,
            "target": ("CHOOSE_N_RANDOM_ENEMIES" if kind == "state"
                       else "CHOOSE_N_RANDOM_TEAM"),
            "target_count": target_count,
        }.items() if v is not None}
        return {"id": "s", "name": "s", "type": "PASSIVE", "target": "SELF",
                "triggers": [{"event": "ROUND_START",
                              "conditions": {"all": [{"min_round": 2,
                                                      "max_round": 2}]},
                              "actions": [action]}]}

    def _state_counts(self, target_count, seeds=range(1, 9)):
        skill = self._skill("state", target_count)
        out = []
        for seed in seeds:
            battle = _battle_two_teams("s", skill, seed=seed)
            out.append(len({
                e.target_id for e in battle.context.event_bus.history
                if e.event_type.name == "STATE_APPLIED"
                and (e.payload or {}).get("state_id") == "weakness"
                and e.target_id.startswith("B")
            }))
        return out

    def test_state_range_two_three(self):
        counts = self._state_counts([2, 3])
        self.assertTrue(all(c in (2, 3) for c in counts), counts)
        self.assertIn(2, counts)
        self.assertIn(3, counts)

    def test_state_fixed_two(self):
        counts = self._state_counts(2)
        self.assertTrue(all(c == 2 for c in counts), counts)

    def test_state_without_count_defaults_one(self):
        counts = self._state_counts(None)
        self.assertTrue(all(c == 1 for c in counts), counts)

    def _recovery_counts(self, target_count, seeds=range(1, 9)):
        skill = self._skill("recovery", target_count)
        out = []
        for seed in seeds:
            battle = _battle_two_teams("s", skill, seed=seed,
                                       extra_skills={"_b_leader": _B_AOE_SKILL})
            out.append(len({
                e.target_id for e in battle.context.event_bus.history
                if e.event_type.name == "TROOPS_RECOVERED"
            }))
        return out

    def test_recovery_range_two_three(self):
        counts = self._recovery_counts([2, 3])
        self.assertTrue(all(c in (2, 3) for c in counts), counts)
        self.assertIn(2, counts)
        self.assertIn(3, counts)

    def test_recovery_fixed_two(self):
        counts = self._recovery_counts(2)
        self.assertTrue(all(c == 2 for c in counts), counts)


if __name__ == "__main__":
    unittest.main()

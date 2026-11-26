# -*- coding:utf-8 -*-
"""attribute / attributes 多属性写法：数组、combat / all 保留字（2026-11-20）。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from sgs_v2.battle_core.events import EventType

COMBAT = ("attack", "defense", "intelligence", "speed")
# all 展开序与 _ACTION_ATTRIBUTE_NAMES（引擎属性序）一致。
ALL = ("attack", "defense", "speed", "intelligence", "charisma", "politics")


def _general(name, *, position="COMMANDER", speed=100, troops=100000,
             skills=()):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 50,
        "star": 3,
        "advancement": 0,
    }
    if skills:
        general["skills"] = list(skills)
    return general


def _attr_skill(*, attribute, skill_id="t", max_stacks=7,
                stack_group="grp", amount=0.07, mode="percent"):
    return {
        "id": skill_id, "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "ROUND_START", "chance": 1.0, "actions": [
                {"type": "attribute", "attribute": attribute,
                 "mode": mode, "amount": amount, "duration": 99,
                 "max_stacks": max_stacks, "stack_group": stack_group,
                 "removable": False},
            ]},
        ],
    }


class ExpansionParseTests(unittest.TestCase):
    def _parse(self, attribute):
        raw = _attr_skill(attribute=attribute)
        raw["id"] = "t"
        return parse_skill_spec(raw, "t").triggers[0].actions

    def test_combat_keyword_expands_to_four_combat_attributes(self) -> None:
        self.assertEqual([a.attribute for a in self._parse("combat")],
                         list(COMBAT))

    def test_all_keyword_expands_to_six_attributes(self) -> None:
        self.assertEqual([a.attribute for a in self._parse("all")], list(ALL))

    def test_keywords_are_case_insensitive(self) -> None:
        self.assertEqual(len(self._parse("COMBAT")), 4)
        self.assertEqual(len(self._parse("All")), 6)

    def test_attribute_list_expands_in_written_order(self) -> None:
        self.assertEqual(
            [a.attribute for a in
             self._parse(["intelligence", "defense", "charisma"])],
            ["intelligence", "defense", "charisma"],
        )

    def test_keyword_inside_list_expands(self) -> None:
        self.assertEqual(
            [a.attribute for a in self._parse(["combat", "charisma"])],
            [*COMBAT, "charisma"],
        )

    def test_expanded_specs_share_parameters(self) -> None:
        actions = self._parse("combat")
        self.assertTrue(
            all(a.amount == 0.07 and a.max_stacks == 7
                and a.stack_group == "grp" and a.mode == "percent"
                for a in actions)
        )

    def test_invalid_values_fail(self) -> None:
        for bad in ([], ["attack", "bogus"], 42, ["attack", "attack"],
                    {"combat": 1}):
            with self.subTest(bad=bad):
                with self.assertRaises(ConfigError):
                    self._parse(bad)

    def test_steal_attributes_accept_keywords(self) -> None:
        raw = {
            "id": "s", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "chance": 1.0, "actions": [
                    {"type": "steal", "attributes": "all",
                     "amount": 21, "duration": 99},
                ]},
            ],
        }
        spec = parse_skill_spec(raw, "s")
        self.assertEqual(spec.triggers[0].actions[0].attributes, ALL)


class ExpansionBattleTests(unittest.TestCase):
    def _battle(self, *, max_stacks, stack_group):
        skill = _attr_skill(
            attribute="combat", skill_id="combat_probe",
            max_stacks=max_stacks, stack_group=stack_group,
        )
        config = {
            "max_rounds": 4,
            "skill_library": {"combat_probe": skill},
            "teams": [
                {"generals": [_general("甲", speed=101,
                                       skills=["combat_probe"])]},
                {"generals": [_general("乙", speed=90)]},
            ],
        }
        return build_battle(parse_config(config), seed=5)

    def _applied(self, battle):
        applied = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append(e.payload),
        )
        battle.run()
        return [
            p for p in applied
            if p.get("state_id") == "runtime_attribute_bonus"
        ]

    def test_combat_applies_four_instances_per_trigger(self) -> None:
        battle = self._battle(max_stacks=7, stack_group="grp")
        applied = self._applied(battle)
        first_trigger = [p for p in applied if p["applied_round"] == 1]
        self.assertEqual(len(first_trigger), 4)
        self.assertEqual(
            sorted(p["runtime_params"]["attribute"] for p in first_trigger),
            sorted(COMBAT),
        )

    def test_shared_group_caps_per_attribute_not_per_group(self) -> None:
        # 共享 stack_group + max_stacks 2 → 每属性各 2 层，共 8 实例。
        battle = self._battle(max_stacks=2, stack_group="grp")
        applied = self._applied(battle)
        per_attr = {}
        for p in applied:
            attr = p["runtime_params"]["attribute"]
            per_attr[attr] = per_attr.get(attr, 0) + 1
        self.assertEqual(per_attr, {attr: 2 for attr in COMBAT})

    def test_group_layer_count_sums_across_attributes(self) -> None:
        """龙胆式计数：共享组内实例总数按 state_layers_min 判分支。"""

        grant = _attr_skill(
            attribute="combat", skill_id="combat_probe",
            max_stacks=7, stack_group="long_dan_like",
        )
        probe = {
            "id": "layer_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "chance": 1.0, "actions": [
                    {"type": "conditional", "iterate": "SELF", "branches": [
                        {"conditions": {"has_stack_state": "runtime_attribute_bonus",
                         "state_layers_min": 4,
                         "stack_group": "long_dan_like"},
                         "actions": [{"type": "state",
                                      "state_id": "arena_outgoing_up",
                                      "rate": 0.1, "target": "SELF",
                                      "duration": 1, "removable": True}]},
                    ]},
                ]},
            ],
        }
        config = {
            "max_rounds": 2,
            "skill_library": {"combat_probe": grant, "layer_probe": probe},
            "teams": [
                {"generals": [_general("甲", speed=101,
                                       skills=["combat_probe",
                                               "layer_probe"])]},
                {"generals": [_general("乙", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append(e.payload),
        )
        battle.run()
        # 第 1 轮 4 实例（=1 层不足）；第 2 轮累计 8 实例 → 分支命中。
        marks = [p for p in applied
                 if p.get("state_id") == "arena_outgoing_up"]
        self.assertEqual(len(marks), 1, "共享组 4 实例应记作 1 层")


class OverrideWithExpansionTests(unittest.TestCase):
    def test_override_targets_pre_expansion_index(self) -> None:
        """overrides 序号按书写位置：模板动作合并覆盖后再展开。"""

        skill = {
            "id": "ov_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "chance": 1.0, "actions": [
                    {"type": "conditional", "iterate": "SELF", "actions": [
                        {"type": "attribute", "attribute": "combat",
                         "mode": "percent", "amount": 0.01,
                         "duration": 99},
                    ], "branches": [
                        {"conditions": {"owner_names": ["甲"]}, "overrides":
                            {"1": {"amount": 0.5}}},
                    ]},
                ]},
            ],
        }
        config = {
            "max_rounds": 1,
            "skill_library": {"ov_probe": skill},
            "teams": [
                {"generals": [_general("甲", speed=101,
                                       skills=["ov_probe"])]},
                {"generals": [_general("乙", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append(e.payload),
        )
        battle.run()
        grants = [p for p in applied
                  if p.get("state_id") == "runtime_attribute_bonus"]
        self.assertEqual(len(grants), 4)
        self.assertTrue(
            all(p["runtime_params"]["amount"] == 0.5 for p in grants)
        )


if __name__ == "__main__":
    unittest.main()

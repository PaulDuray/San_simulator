# -*- coding:utf-8 -*-
"""于吉与兴云布雨：仙人全属性加成、“预备”状态转换、DOT 类别触发治疗。

覆盖：
- generals.json / skills.json / skill_config.json 中的于吉与兴云布雨数据；
- “仙人”参数解析（缺省否、是/true 均可）与战前全属性 ×1.3（适性之后）；
- “水攻（预备）”战前施加、第 2 回合行动开始转换为水攻（继承冻结参数）、
  持续 5 回合、被显式移除后不转换；
- repeat_per_dot_type：敌军每有一类持续伤害状态，对我军单体执行一组效果。

驱散说明：状态能否被净化/驱散取决于“状态来源战法类型”与“施放者战法类型”的等级
关系（见 battle_arena/removability.py）。被动战法来源的状态默认不可移除，因此
“预备被其他战法移除后不转换”改为验证“其他战法无法移除被动来源的预备状态”。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.state_modifiers import ATTRIBUTE_BONUS_STATE_ID

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "xing_yun_bu_yu"
GENERAL_ID = "yu_ji"


def _real_skill():
    raw = json.loads(
        (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
    )["skill_library"][SKILL_ID]
    return {**raw, "id": SKILL_ID}


def _general(name, position, *, attack=100, defense=100, speed=100,
             intelligence=100, charisma=100, politics=100, troops=10000,
             troop_type="BOW", immortal=False, skill=None):
    data = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "charisma": charisma,
        "politics": politics,
        "troop_type": troop_type,
    }
    if immortal:
        data["immortal"] = True
    if skill is not None:
        data["inherent_skill"] = skill
    return data


def _battle(*, a_skills, b_skills, a_immortal=False, max_rounds=2, seed=1,
            a_troops=10000):
    generals_a = [
        _general(
            "甲", "COMMANDER",
            skill=a_skills[0], immortal=a_immortal, troops=a_troops,
        ),
    ]
    generals_b = [
        _general("丙", "COMMANDER", troop_type="SHIELD", skill=b_skills[0]),
    ]
    for index, skill in enumerate(b_skills[1:]):
        generals_b.append(
            _general(
                f"丁{index}",
                "DEPUTY_1" if index == 0 else "DEPUTY_2",
                troop_type="SHIELD",
                skill=skill,
            )
        )
    return build_battle(
        {
            "max_rounds": max_rounds,
            "teams": [
                {"team_id": "A", "generals": generals_a},
                {"team_id": "B", "generals": generals_b},
            ],
        },
        seed=seed,
    )


def _state_events(battle, event_name, state_id, owner_id):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == event_name
        and event.payload.get("state_id") == state_id
        and event.payload.get("owner_id") == owner_id
    ]


def _dot_passive():
    """敌方自带战法：战前获得灼烧 + 水攻两类持续伤害状态。"""

    return {
        "id": "test_double_dot",
        "name": "测试·双重持续",
        "type": "PASSIVE",
        "target": "SELF",
        "apply_states": [
            {
                "state_id": "burn",
                "continuous_damage_coefficient": 0.2,
                "duration": 6,
            },
            {
                "state_id": "flood",
                "continuous_damage_coefficient": 0.2,
                "duration": 6,
            },
        ],
    }


def _strip_active():
    """敌方主动战法：第 1 回合发动，尝试净化自身的水攻（预备）。"""

    return {
        "id": "test_strip",
        "name": "测试·净化",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SELF",
        "cleanse": {},
    }


def _repeat_variant():
    """兴云布雨测试变体：判定概率固定 100%，持续伤害类别按实例叠加。"""

    return {
        "id": "test_xing_yun",
        "name": "测试·兴云布雨",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "SELF_ACTION_START",
                "actions": [
                    {
                        "type": "repeat_per_dot_type",
                        "side": "ENEMY",
                        "actions": [
                            {
                                "type": "group",
                                "target": "SINGLE_RANDOM_TEAM",
                                "actions": [
                                    {
                                        "type": "state",
                                        "state_id": "evasion",
                                        "effect_chance": 0.5,
                                        "duration": 1,
                                        "stack_mode": "instance",
                                        "max_stacks": 8,
                                    },
                                    {
                                        "type": "state",
                                        "state_id": "barrier",
                                        "duration": 1,
                                        "stack_mode": "instance",
                                        "max_stacks": 8,
                                    },
                                    {
                                        "type": "group",
                                        "inherit_target": True,
                                        "actions": [
                                            {
                                                "type": "attribute",
                                                "attribute": "attack",
                                                "mode": "percent",
                                                "amount": 0.1,
                                                "duration": 1,
                                            },
                                            {
                                                "type": "attribute",
                                                "attribute": "defense",
                                                "mode": "percent",
                                                "amount": 0.1,
                                                "duration": 1,
                                            },
                                            {
                                                "type": "attribute",
                                                "attribute": "speed",
                                                "mode": "percent",
                                                "amount": 0.1,
                                                "duration": 1,
                                            },
                                            {
                                                "type": "attribute",
                                                "attribute": "intelligence",
                                                "mode": "percent",
                                                "amount": 0.1,
                                                "duration": 1,
                                            },
                                        ],
                                    },
                                ],
                            }
                        ],
                    }
                ],
            }
        ],
    }


class YuJiDataTests(unittest.TestCase):
    def test_data_files_declare_yu_ji(self) -> None:
        doc = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )
        general = doc["general_library"][GENERAL_ID]
        self.assertEqual(general["name"], "于吉")
        self.assertEqual(general["faction"], "群")
        self.assertEqual(general["command_cost"], 7)
        self.assertTrue(general["immortal"])
        self.assertEqual(general["inherent_skill"], SKILL_ID)
        self.assertEqual(
            general["aptitudes"],
            {
                "CAVALRY": "C",
                "SHIELD": "B",
                "BOW": "C",
                "SPEAR": "C",
                "SIEGE": "C",
            },
        )
        self.assertEqual(general["base_attributes"]["intelligence"], 66.0)
        self.assertEqual(general["growth"]["intelligence"], 2.61)

    def test_xing_yun_bu_yu_definition(self) -> None:
        skill = _real_skill()
        self.assertEqual(skill["type"], "COMMAND")
        self.assertEqual(skill["target"], "FIXED_ALL_ENEMIES")
        (state,) = skill["apply_states"]
        self.assertEqual(state["state_id"], "flood")
        self.assertTrue(state["prepared"])
        self.assertEqual(state["convert_round"], 2)
        self.assertEqual(state["duration"], 5)
        self.assertEqual(state["continuous_damage_coefficient"], 0.72)
        (trigger,) = skill["triggers"]
        self.assertEqual(trigger["event"], "SELF_ACTION_START")
        (repeat,) = trigger["actions"]
        self.assertEqual(repeat["type"], "repeat_per_dot_type")
        self.assertEqual(repeat["side"], "ENEMY")
        (group,) = repeat["actions"]
        self.assertEqual(group["target"], "SINGLE_RANDOM_TEAM")

    def test_skill_config_description(self) -> None:
        config = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"][SKILL_ID]
        self.assertIn("50%", config["description"])
        self.assertIn("72%", config["description"])
        self.assertIn("水攻", config["description"])
        self.assertIn("10%规避", config["description"])


class ImmortalBonusTests(unittest.TestCase):
    def _unit(self, immortal):
        battle = _battle(
            a_skills=[None],
            b_skills=[None],
            a_immortal=immortal,
            max_rounds=1,
        )
        battle.run()
        return battle.context.units["A1"], battle.context.metadata[
            "arena_unit_stats"
        ]["A1"]

    def test_immortal_multiplies_combat_attributes_after_aptitude(self) -> None:
        # 适性 BOW=A（默认 1.0 倍）：仙人 → 全战斗属性 ×1.3。
        unit, stats = self._unit(immortal=True)
        self.assertAlmostEqual(unit.attack, 130.0, places=6)
        self.assertAlmostEqual(unit.defense, 130.0, places=6)
        self.assertAlmostEqual(unit.speed, 130.0, places=6)
        self.assertAlmostEqual(unit.intelligence, 130.0, places=6)
        # 魅力/政治快照同样 ×1.3。
        self.assertAlmostEqual(stats["charisma"], 130.0, places=6)
        self.assertAlmostEqual(stats["politics"], 130.0, places=6)

    def test_non_immortal_general_is_unaffected(self) -> None:
        unit, stats = self._unit(immortal=False)
        self.assertAlmostEqual(unit.attack, 100.0, places=6)
        self.assertAlmostEqual(stats["charisma"], 100.0, places=6)

    def test_immortal_flag_defaults_to_false(self) -> None:
        config = parse_config(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 10,
                                "defense": 10,
                                "speed": 10,
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 10,
                                "defense": 10,
                                "speed": 10,
                            }
                        ]
                    },
                ],
            }
        )
        self.assertFalse(config.teams[0].generals[0].immortal)

    def test_immortal_flag_accepts_chinese_yes(self) -> None:
        config = parse_config(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 10,
                                "defense": 10,
                                "speed": 10,
                                "immortal": "是",
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 1000,
                                "attack": 10,
                                "defense": 10,
                                "speed": 10,
                            }
                        ]
                    },
                ],
            }
        )
        self.assertTrue(config.teams[0].generals[0].immortal)


class PreparedFloodTests(unittest.TestCase):
    def test_pre_battle_applies_prepared_to_all_enemies(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None, None],
            max_rounds=1,
        )
        battle.run()
        prepared = _state_events(battle, "STATE_APPLIED", "flood_prepared", "B1")
        prepared2 = _state_events(
            battle, "STATE_APPLIED", "flood_prepared", "B2"
        )
        self.assertTrue(prepared, "战前应给敌军 B1 施加水攻（预备）")
        self.assertTrue(prepared2, "战前应给敌军 B2 施加水攻（预备）")
        # 施加发生在战前准备阶段（round 0）。
        self.assertEqual(prepared[0].round_no, 0)

    def test_converts_on_owner_action_start_in_round_2(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None],
            max_rounds=2,
        )
        battle.run()
        history = battle.context.event_bus.history

        # 第 1 回合不转换。
        flood_round1 = [
            event
            for event in _state_events(battle, "STATE_APPLIED", "flood", "B1")
            if event.round_no == 1
        ]
        self.assertFalse(flood_round1, "第 1 回合不应转换为水攻")

        # 第 2 回合：B1 开始行动结算前先转换——获得水攻、随即移除预备；
        # 两者都发生在 UNIT_ACTION_STARTED 事件（行动开始标记）之前。
        applied = _state_events(battle, "STATE_APPLIED", "flood", "B1")
        self.assertTrue(applied, "第 2 回合行动开始应转换为水攻")
        self.assertEqual(applied[0].round_no, 2)
        action_started_index = next(
            index
            for index, event in enumerate(history)
            if event.event_type.name == "UNIT_ACTION_STARTED"
            and event.round_no == 2
            and event.actor_id == "B1"
        )
        removed = _state_events(battle, "STATE_REMOVED", "flood_prepared", "B1")
        self.assertTrue(removed, "转换后应移除水攻（预备）")
        applied_index = history.index(applied[0])
        self.assertLess(
            applied_index,
            action_started_index,
            "水攻应在 B1 开始行动结算之前施加",
        )
        self.assertEqual(history.index(removed[0]), applied_index + 1)

        # 冻结参数继承：转换出的水攻带施加时冻结的正伤害，系数 0.72。
        params = applied[0].payload["runtime_params"]
        basis = params.get("frozen_damage_basis")
        self.assertIsNotNone(basis, "水攻应继承施加时冻结的伤害基数")
        self.assertGreater(basis["fixed_final_damage"], 0)
        self.assertAlmostEqual(basis["coefficient"], 0.72)
        # 持续窗口按“持有者本回合尚未行动”重算：第 2-6 回合各结算一次。
        window = params["lifecycle_window"]
        self.assertEqual(window["first_eligible_round"], 2)
        self.assertEqual(window["last_eligible_round"], 6)

    def test_flood_expires_after_five_rounds(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None],
            max_rounds=7,
        )
        battle.run()
        # 持续窗口到期走自然过期事件（STATE_EXPIRED）。
        expired = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_EXPIRED"
            and event.payload.get("state_id") == "flood"
            and event.payload.get("owner_id") == "B1"
        ]
        self.assertTrue(expired, "持续结束后水攻应自然过期")
        # 第 2 回合转换、持续 5 回合（2-6），第 7 回合行动开始时过期。
        self.assertEqual(expired[0].round_no, 7)

    def test_other_skill_cannot_remove_passive_prepared_state(self) -> None:
        """新规则：被动战法施加的“预备”状态，其他战法无法移除，仍会正常转换。"""

        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[_strip_active()],
            max_rounds=2,
        )
        battle.run()
        removals = _state_events(battle, "STATE_REMOVED", "flood_prepared", "B1")
        self.assertTrue(removals, "预备应在转换时由施加它的战法自身移除")
        self.assertTrue(
            all(event.round_no >= 2 for event in removals),
            "第 1 回合其他战法的点名移除不应生效",
        )
        self.assertTrue(
            _state_events(battle, "STATE_APPLIED", "flood", "B1"),
            "预备未被提前移除时，应在对应回合转换为水攻",
        )


class OwnStateRemovalTests(unittest.TestCase):
    """战法内部转换：只结束“同一战法 + 同一施法者”施加的状态。"""

    def test_skill_transition_ends_its_own_state_during_activation(self) -> None:
        skill = {
            "id": "own_probe",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SELF",
            "apply_states": [
                {"state_id": "arena_outgoing_up", "rate": 0.1, "duration": 3}
            ],
            "transition_states": ["arena_outgoing_up"],
        }
        battle = _battle(a_skills=[skill], b_skills=[None], max_rounds=1)
        battle.run()
        removed = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_TRANSITIONED"
            and event.payload.get("state_id") == "arena_outgoing_up"
            and event.payload.get("source_skill_id") == "own_probe"
        ]
        self.assertTrue(removed, "同一战法的 transition_states 应结束自己施加的状态")
        self.assertEqual(removed[0].payload.get("removal_reason"), "TRANSITION")

    def test_only_same_skill_and_caster_are_transitioned(self) -> None:
        from battle_arena.active_skills import apply_state_transitions
        from battle_arena.config import StateSpec
        from battle_arena.custom_skills import build_apply_state_effect

        battle = _battle(a_skills=[_real_skill()], b_skills=[None], max_rounds=1)
        context = battle.context
        context.current_phase = "PRE_BATTLE"
        for skill_id in ("skill_a", "skill_b"):
            battle.systems.effect_executor.execute(
                context,
                build_apply_state_effect(
                    StateSpec("arena_outgoing_up", rate=0.1, expires_round=3),
                    owner_id="B1",
                    source_id="A1",
                    source_skill_id=skill_id,
                ),
            )
        removed = apply_state_transitions(
            context,
            battle.systems,
            ["B1"],
            state_ids=("arena_outgoing_up",),
            source_skill_id="skill_a",
            source_unit_id="A1",
        )
        self.assertEqual(len(removed), 1)
        remaining = [
            item.source_skill_id
            for item in context.states.find(owner_id="B1", state_id="arena_outgoing_up")
        ]
        self.assertEqual(remaining, ["skill_b"])


class RepeatPerDotTypeTests(unittest.TestCase):
    def test_two_dot_types_trigger_effects_twice(self) -> None:
        battle = _battle(
            a_skills=[_repeat_variant()],
            b_skills=[_dot_passive()],
            max_rounds=1,
        )
        battle.run()
        # 敌军有灼烧 + 水攻两类持续伤害 → 我军单体（1v1 下即甲）每类各
        # 判定一次：规避按独立实例叠加 2 次；抵御不可叠加不可刷新（v4.62）
        # = 1 次；四维属性增益同战法同种属性 → 第二次覆盖（刷新）而非叠加
        # （v4.62 重施规则）= 4 条施加 + 4 条刷新。
        self.assertEqual(
            len(_state_events(battle, "STATE_APPLIED", "evasion", "A1")), 2
        )
        self.assertEqual(
            len(_state_events(battle, "STATE_APPLIED", "barrier", "A1")), 1
        )
        attribute_events = _state_events(
            battle, "STATE_APPLIED", ATTRIBUTE_BONUS_STATE_ID, "A1"
        )
        self.assertEqual(len(attribute_events), 4)
        self.assertEqual(
            len(_state_events(battle, "STATE_REFRESHED",
                              ATTRIBUTE_BONUS_STATE_ID, "A1")), 4
        )
        for event in attribute_events:
            params = event.payload["runtime_params"]
            self.assertEqual(params["mode"], "percent")
            self.assertAlmostEqual(params["amount"], 0.1)

    def test_no_dot_types_means_no_effects(self) -> None:
        battle = _battle(
            a_skills=[_repeat_variant()],
            b_skills=[None],
            max_rounds=1,
        )
        battle.run()
        self.assertEqual(
            len(_state_events(battle, "STATE_APPLIED", "evasion", "A1")), 0
        )
        self.assertEqual(
            len(_state_events(battle, "STATE_APPLIED", "barrier", "A1")), 0
        )

    def test_one_dot_type_triggers_effects_once(self) -> None:
        single_dot = _dot_passive()
        single_dot["apply_states"] = [single_dot["apply_states"][0]]
        single_dot["id"] = "test_single_dot"
        battle = _battle(
            a_skills=[_repeat_variant()],
            b_skills=[single_dot],
            max_rounds=1,
        )
        battle.run()
        self.assertEqual(
            len(_state_events(battle, "STATE_APPLIED", "evasion", "A1")), 1
        )
        self.assertEqual(
            len(_state_events(battle, "STATE_APPLIED", "barrier", "A1")), 1
        )

    def test_real_skill_battle_completes(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[_dot_passive()],
            a_immortal=True,
            max_rounds=7,
        )
        battle.run()


if __name__ == "__main__":
    unittest.main()

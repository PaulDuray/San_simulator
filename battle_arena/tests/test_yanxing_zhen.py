# -*- coding:utf-8 -*-
"""雁行阵：受到减伤转移、负面状态转移与统率偷取（transfer / steal recipient）。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from sgs_v2.battle_core.state_modifiers import ATTRIBUTE_BONUS_STATE_ID

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "yan_xing_zhen"


def _general(
    name,
    position,
    *,
    attack=100,
    defense=100,
    speed=100,
    intelligence=100,
    troops=10000,
    troop_type="BOW",
    skill=None,
):
    data = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "troop_type": troop_type,
    }
    if skill is not None:
        data["inherent_skill"] = skill
    return data


def _real_skill():
    raw = json.loads(
        (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
    )["skill_library"][SKILL_ID]
    return {**raw, "id": SKILL_ID}


def _formation_variant(actions):
    """测试用雁行阵变体：效果概率固定为 100%，便于确定性断言。"""

    return {
        "id": "test_yan_xing",
        "name": "测试·雁行阵",
        "type": "FORMATION",
        "applicable_troop_types": ["BOW"],
        "target": "SELF",
        "triggers": [
            {
                "event": "ROUND_START",
                "chance": 1.0,
                "actions": actions,
            }
        ],
    }


def _enemy_passive(state_spec):
    return {
        "id": "test_enemy_mark",
        "name": "测试·敌方印记",
        "type": "PASSIVE",
        "target": "SELF",
        "apply_states": [state_spec],
    }


def _battle(*, a_skills, b_skills, b_defense=100, a2_defense=50, seed=1):
    generals_a = [
        _general("甲", "COMMANDER", skill=a_skills[0]),
    ]
    if len(a_skills) > 1:
        generals_a.append(
            _general("乙", "DEPUTY_1", defense=a2_defense, skill=a_skills[1])
        )
    generals_b = [
        _general(
            "丙",
            "COMMANDER",
            defense=b_defense,
            troop_type="SHIELD",
            skill=b_skills[0],
        )
    ]
    for index, skill in enumerate(b_skills[1:]):
        generals_b.append(
            _general(
                f"丁{index}",
                "DEPUTY_1" if index == 0 else "DEPUTY_2",
                defense=b_defense,
                troop_type="SHIELD",
                skill=skill,
            )
        )
    return build_battle(
        {
            "max_rounds": 1,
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


class YanXingZhenDataTests(unittest.TestCase):
    def test_data_file_declares_three_action_start_triggers(self) -> None:
        skill = _real_skill()
        self.assertEqual(skill["type"], "FORMATION")
        self.assertEqual(skill["applicable_troop_types"], ["BOW"])
        triggers = skill["triggers"]
        self.assertEqual(len(triggers), 3)
        for trigger in triggers:
            self.assertEqual(trigger["event"], "ACTION_START_SKILLS")
            self.assertEqual(trigger["chance"], 0.35)
            self.assertEqual(
                trigger["chance_scaling"],
                {"attribute": "DEFENSE", "a": 570, "b": 570, "c": 1},
            )
        # 效果一：受到伤害降低转移。
        self.assertEqual(
            triggers[0]["actions"][0]["state_ids"],
            ["arena_incoming_down", "arena_final_incoming_down"],
        )
        self.assertEqual(triggers[0]["actions"][0]["target"], "SINGLE_RANDOM_ALLY")
        # 效果二：1-2 种负面状态转移。
        self.assertEqual(triggers[1]["actions"][0]["side"], "debuff")
        self.assertEqual(triggers[1]["actions"][0]["kinds"], [1, 2])
        # 效果三：统率最低友军偷取敌军全体统率。
        steal = triggers[2]["actions"][0]
        self.assertEqual(steal["type"], "steal")
        self.assertEqual(steal["recipient"], "SINGLE_LOWEST_DEFENSE_TEAM")
        self.assertEqual(steal["amount"], 10)

    def test_skill_config_has_description(self) -> None:
        config = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"][SKILL_ID]
        self.assertIn("35%", config["description"])
        self.assertIn("统率", config["description"])

    def test_real_skill_battle_completes(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None],
        )
        battle.run()


class TransferIncomingReductionTests(unittest.TestCase):
    def test_enemy_incoming_reduction_moves_to_random_ally(self) -> None:
        actions = [
            {
                "type": "transfer",
                "source": "SINGLE_RANDOM_ENEMY",
                "target": "SINGLE_RANDOM_ALLY",
                "state_ids": ["arena_incoming_down"],
                "duration": 1,
            }
        ]
        battle = _battle(
            a_skills=[_formation_variant(actions), None],
            b_skills=[
                _enemy_passive(
                    {
                        "state_id": "arena_incoming_down",
                        "rate": 0.2,
                        "expires_round": 8,
                    }
                )
            ],
        )
        battle.run()

        removed = _state_events(
            battle, "STATE_TRANSFERRED", "arena_incoming_down", "B1"
        )
        self.assertTrue(removed, "敌方身上的受到伤害降低应被移除")
        applied = _state_events(
            battle, "STATE_APPLIED", "arena_incoming_down", "A2"
        )
        self.assertTrue(applied, "我军随机友军应获得转移后的受到伤害降低")
        params = applied[0].payload["runtime_params"]
        self.assertEqual(params["rate"], 0.2)


class TransferNegativeStateTests(unittest.TestCase):
    def test_debuff_moves_to_random_enemy(self) -> None:
        actions = [
            {
                "type": "transfer",
                "source": "FIXED_ALL_TEAM",
                "target": "SINGLE_RANDOM_ENEMY",
                "side": "debuff",
                "duration": 1,
            }
        ]
        battle = _battle(
            a_skills=[
                _formation_variant(actions),
                _enemy_passive(
                    {"state_id": "disarm", "expires_round": 8}
                ),
            ],
            b_skills=[None],
        )
        battle.run()

        removed = _state_events(battle, "STATE_TRANSFERRED", "disarm", "A2")
        self.assertTrue(removed, "我军缴械负面应被移除")
        applied = _state_events(battle, "STATE_APPLIED", "disarm", "B1")
        self.assertTrue(applied, "随机敌军应获得转移后的缴械")


class StealRecipientTests(unittest.TestCase):
    def test_lowest_defense_ally_gains_total_steal_amount(self) -> None:
        actions = [
            {
                "type": "steal",
                "target": "FIXED_ALL_ENEMIES",
                "recipient": "SINGLE_LOWEST_DEFENSE_TEAM",
                "attributes": ["defense"],
                "amount": 10,
                "duration": 1,
            }
        ]
        battle = _battle(
            a_skills=[_formation_variant(actions), None],
            b_skills=[None, None],
            b_defense=100,
            a2_defense=50,
        )
        battle.run()

        for unit_id in ("B1", "B2"):
            applied = _state_events(
                battle, "STATE_APPLIED", ATTRIBUTE_BONUS_STATE_ID, unit_id
            )
            self.assertTrue(applied, f"{unit_id} 应失去 10 统率")
            params = applied[0].payload["runtime_params"]
            self.assertEqual(params["amount"], -10)
        applied = _state_events(
            battle, "STATE_APPLIED", ATTRIBUTE_BONUS_STATE_ID, "A2"
        )
        self.assertTrue(applied, "统率最低的我军应获得偷取总量")
        params = applied[0].payload["runtime_params"]
        self.assertEqual(params["amount"], 20)


if __name__ == "__main__":
    unittest.main()

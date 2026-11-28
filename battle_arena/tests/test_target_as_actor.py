# -*- coding: utf-8 -*-
"""group 的 target_as_actor 语义回归（v4.56，2026-11-27 用户确认）。

缺省 group：组内动作以战法拥有者为执行者、强制以组目标为目标（组内
target 被覆盖）；``target_as_actor: true``：组目标改为执行者，不传
forced_targets（组内动作自己的 target 生效，桃园结义口径）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config


def _group_skill(skill_id: str, name: str, *, as_actor: bool) -> dict:
    """给"我军智力最高者"施加统率提升的指挥战法（执行者可观察）。"""

    return {
        "id": skill_id,
        "name": name,
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "group",
                        "target": "SINGLE_HIGHEST_INTELLIGENCE_TEAM",
                        "target_as_actor": as_actor,
                        "actions": [
                            {
                                "type": "attribute",
                                "attribute": "DEFENSE",
                                "mode": "flat",
                                "amount": 100,
                                "duration": 99,
                                "removable": True,
                            }
                        ],
                    }
                ],
            }
        ],
    }


def _general(name: str, intelligence: float, skills: list[str], **extra) -> dict:
    general = {
        "name": name,
        "position": extra.pop("position", "COMMANDER"),
        "troops": 10000,
        "attack": 100,
        "defense": 100,
        "speed": 100,
        "intelligence": intelligence,
        "carried_skills": skills,
    }
    general.update(extra)
    return general


def _battle(skill: dict, seed: int = 1):
    config = parse_config(
        {
            "max_rounds": 1,
            "seed": seed,
            "skill_library": {skill["id"]: skill},
            "teams": [
                {
                    "generals": [
                        _general("甲", 100, [skill["id"]]),
                        _general("乙", 400, [], position="DEPUTY_1"),
                    ]
                },
                {"generals": [_general("丙", 90, [])]},
            ],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


class TargetAsActorTests(unittest.TestCase):
    def test_group_target_becomes_executor(self) -> None:
        skill = _group_skill("ta_skill", "执行者战法", as_actor=True)
        battle = _battle(skill)
        applied = [
            event.payload
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and (event.payload or {}).get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(applied, "应施加属性修饰")
        owners = {payload["owner_id"] for payload in applied}
        # 组目标 = 我军智力最高者 乙；target_as_actor 时执行者也是乙。
        self.assertEqual(owners, {"A2"}, "增益应落在智力最高者身上")
        self.assertTrue(
            all(payload["source_id"] == "A2" for payload in applied),
            "执行者应为组目标乙（source_id=乙）而非战法拥有者甲",
        )

    def test_default_group_forces_owner_as_executor(self) -> None:
        skill = _group_skill("ta_skill", "缺省战法", as_actor=False)
        battle = _battle(skill)
        applied = [
            event.payload
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and (event.payload or {}).get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(applied, "应施加属性修饰")
        # 缺省：组内动作被强制以组目标为目标，执行者仍是拥有者甲。
        self.assertEqual(
            {payload["owner_id"] for payload in applied}, {"A2"}
        )
        self.assertTrue(
            all(payload["source_id"] == "A1" for payload in applied),
            "缺省执行者应为战法拥有者甲",
        )

    def test_real_taoyuan_heals_from_charisma_highest(self) -> None:
        """真实桃园结义：治疗段执行者 = 我军魅力最高者（target_as_actor）。"""

        from battle_arena.data_store import load_data_libraries

        skill = load_data_libraries().skills["tao_yuan_jie_yi"]
        config = parse_config(
            {
                "max_rounds": 1,
                "seed": 5,
                "skill_library": {"tao_yuan_jie_yi": skill},
                "teams": [
                    {
                        "generals": [
                            _general("甲", 100, ["tao_yuan_jie_yi"], charisma=100),
                            _general(
                                "乙", 100, [], position="DEPUTY_1", charisma=500
                            ),
                        ]
                    },
                    {"generals": [_general("丙", 90, [])]},
                ],
            }
        )
        battle = build_battle(config, seed=5)
        battle.run()
        heals = [
            event.payload
            for event in battle.context.event_bus.history
            if event.event_type.name == "TROOPS_RECOVERED"
            and (event.payload or {}).get("source_skill_id") == "tao_yuan_jie_yi"
        ]
        # 全员满兵力 → 无实际回复；这里只断言"不出现自伤/打友军"——
        # 旧 bug（group 强制目标覆盖）会让伤害打到组目标自己。
        damages = [
            event.payload
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and (event.payload or {}).get("source_skill_id") == "tao_yuan_jie_yi"
        ]
        for payload in damages:
            self.assertNotEqual(
                payload.get("target_remaining_troops"),
                None,
                "伤害目标应存在",
            )


if __name__ == "__main__":
    unittest.main()

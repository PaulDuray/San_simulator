# -*- coding:utf-8 -*-
"""战报细节（属性变化 / 层数消耗 / 伪报按持有者压制）的回归测试。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.data_store import load_data_libraries
from battle_arena.runner import simulate
from sgs_v2.battle_core.state_instance import StateInstance
from sgs_v2.battle_core.state_modifiers import AttributeBonusParams

ROOT = Path(__file__).resolve().parents[1]


def _battle():
    config = parse_config(
        {
            "max_rounds": 1,
            "teams": [
                {
                    "generals": [
                        {
                            "name": "甲",
                            "position": "COMMANDER",
                            "troops": 5000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 100,
                            "intelligence": 100,
                        }
                    ]
                },
                {
                    "generals": [
                        {
                            "name": "乙",
                            "position": "COMMANDER",
                            "troops": 5000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 100,
                            "intelligence": 100,
                        }
                    ]
                },
            ],
        }
    )
    return build_battle(config, seed=1)


class FalseReportScopeTests(unittest.TestCase):
    """伪报只压制"持有者身上"来自指挥/被动的状态。"""

    @staticmethod
    def _attribute_state(instance_id: str, owner_id: str) -> StateInstance:
        return StateInstance(
            instance_id=instance_id,
            state_id="runtime_attribute_bonus",
            owner_id=owner_id,
            source_id=owner_id,
            source_skill_id="probe_command",
            applied_round=1,
            applied_phase="ROUND_START",
            source_skill_type="COMMAND",
            runtime_params=AttributeBonusParams("speed", 10),
        )

    @staticmethod
    def _false_report(instance_id: str, owner_id: str) -> StateInstance:
        return StateInstance(
            instance_id=instance_id,
            state_id="false_report",
            owner_id=owner_id,
            source_id=None,
            source_skill_id=None,
            applied_round=1,
            applied_phase="ROUND_START",
            source_skill_type="ACTIVE",
        )

    def test_only_states_on_the_false_report_holder_are_suppressed(self) -> None:
        battle = _battle()
        context = battle.context
        policy = battle.systems.state_effectiveness_policy

        context.states.add(self._attribute_state("probe_a1", "A1"))
        context.states.add(self._attribute_state("probe_b1", "B1"))

        self.assertEqual(
            len(policy.effective_instances(context, "A1", "runtime_attribute_bonus")),
            1,
        )

        context.states.add(self._false_report("probe_fr", "A1"))

        self.assertEqual(
            policy.effective_instances(context, "A1", "runtime_attribute_bonus"),
            (),
        )
        self.assertEqual(
            len(policy.effective_instances(context, "B1", "runtime_attribute_bonus")),
            1,
        )

    def test_active_states_are_not_suppressed(self) -> None:
        battle = _battle()
        context = battle.context
        policy = battle.systems.state_effectiveness_policy
        active_state = StateInstance(
            instance_id="probe_active",
            state_id="runtime_attribute_bonus",
            owner_id="A1",
            source_id="A1",
            source_skill_id="probe_active_skill",
            applied_round=1,
            applied_phase="ROUND_START",
            source_skill_type="ACTIVE",
            runtime_params=AttributeBonusParams("speed", 10),
        )
        context.states.add(active_state)
        context.states.add(self._false_report("probe_fr2", "A1"))

        self.assertEqual(
            len(policy.effective_instances(context, "A1", "runtime_attribute_bonus")),
            1,
        )


class AttributeFloorTests(unittest.TestCase):
    def test_stolen_attribute_is_floored_at_zero_but_thief_keeps_full(self) -> None:
        battle = _battle()
        context = battle.context
        attributes = battle.systems.attribute_system
        attacker = context.units["A1"]
        victim = context.units["B1"]
        base_attacker = attributes.get_intelligence(context, attacker)
        base_victim = attributes.get_intelligence(context, victim)

        def bonus(instance_id: str, owner_id: str, amount: float) -> StateInstance:
            return StateInstance(
                instance_id=instance_id,
                state_id="runtime_attribute_bonus",
                owner_id=owner_id,
                source_id=owner_id,
                source_skill_id="probe_steal",
                applied_round=1,
                applied_phase="ROUND_START",
                source_skill_type="ACTIVE",
                runtime_params=AttributeBonusParams("intelligence", amount),
            )

        context.states.add(bonus("probe_thief", "A1", 30))
        context.states.add(bonus("probe_victim", "B1", -(base_victim + 30)))

        self.assertEqual(
            attributes.get_intelligence(context, attacker), base_attacker + 30
        )
        self.assertEqual(attributes.get_intelligence(context, victim), 0)


class CuiFengDuanRenTests(unittest.TestCase):
    """摧锋断刃：内联条件（目标武力<自身）+ 单实例累加。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.skill = json.loads(
            json.dumps(load_data_libraries().skills["cui_feng_duan_ren"])
        )
        # 测试固定触发，避免 45% 发动率导致偶发未发动。
        cls.skill["activation_rate"] = 1.0

    def _run(self, enemies: list[dict], *, rounds: int = 3, seed: int = 1):
        config = parse_config(
            {
                "max_rounds": rounds,
                "skill_library": {"cui_feng_duan_ren": self.skill},
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 10000,
                                "attack": 200,
                                "defense": 150,
                                "speed": 200,
                                "intelligence": 100,
                                "skills": ["cui_feng_duan_ren"],
                            }
                        ]
                    },
                    {"generals": enemies},
                ],
            }
        )
        battle = build_battle(config, seed=seed)
        battle.run()
        return battle

    @staticmethod
    def _debuff_events(battle):
        result = []
        for event in battle.context.event_bus.history:
            payload = event.payload
            if payload.get("state_id") != "arena_outgoing_down":
                continue
            if event.event_type.name not in {"STATE_APPLIED", "STATE_REFRESHED"}:
                continue
            params = payload.get("runtime_params") or {}
            if "rate" not in params:
                continue
            result.append((event.target_id, params))
        return result

    def test_condition_skips_targets_with_higher_attack(self) -> None:
        battle = self._run(
            [
                {
                    "name": "高武",
                    "position": "COMMANDER",
                    "troops": 10000,
                    "attack": 300,
                    "defense": 100,
                    "speed": 50,
                    "intelligence": 100,
                },
                {
                    "name": "低武",
                    "position": "DEPUTY_1",
                    "troops": 10000,
                    "attack": 50,
                    "defense": 100,
                    "speed": 50,
                    "intelligence": 100,
                },
            ]
        )
        events = self._debuff_events(battle)
        self.assertTrue(events)
        self.assertNotIn("B1", {target for target, _ in events})
        self.assertIn("B2", {target for target, _ in events})

    def test_accumulate_stacks_single_instance(self) -> None:
        battle = self._run(
            [
                {
                    "name": "低武",
                    "position": "COMMANDER",
                    "troops": 10000,
                    "attack": 50,
                    "defense": 100,
                    "speed": 50,
                    "intelligence": 100,
                }
            ],
            rounds=1,
        )
        events = self._debuff_events(battle)
        stacks = [params.get("stacks") for _, params in events]
        self.assertEqual(stacks, [1, 2, 3])
        self.assertAlmostEqual(events[-1][1]["rate"], 0.325 * 3, places=6)
        refreshed = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_REFRESHED"
            and (event.payload.get("state_id") == "arena_outgoing_down")
        ]
        self.assertEqual(len(refreshed), 2)


class ReportDetailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.outcome = simulate(
            ROOT / "samples" / "huangma_vs_fugui.json", seed=7
        )
        cls.report = cls.outcome.report_text
        cls.summary = cls.outcome.summary_text

    def test_attribute_state_shows_values(self) -> None:
        self.assertRegex(
            self.report,
            r"获得状态【属性修饰】：(武力|统率|速度|智力) [+-]\d+(\.\d+)?（[\d.-]+ → [\d.-]+）",
        )

    def test_attribute_state_shows_source_skill(self) -> None:
        self.assertRegex(
            self.report,
            r"获得状态【属性修饰】：.*（来源 [^，]+，[^）]+）",
        )

    def test_percent_attribute_state_uses_percentage(self) -> None:
        self.assertRegex(self.report, r"获得状态【属性修饰】：武力 [+-]\d+\.\d%")

    def test_recovery_shows_source_skill(self) -> None:
        self.assertRegex(
            self.report,
            r"恢复 \d+ 兵力（来源 [^，]+，[^）]+）",
        )

    def test_unit_summary_groups_skills_and_normal_attacks(self) -> None:
        self.assertIn("【武将统计】", self.summary)
        self.assertIn("战法：", self.summary)
        self.assertIn("普通攻击：", self.summary)
        self.assertIn("剩余兵力：", self.summary)
        self.assertNotIn("【战法统计】", self.summary)

        command_damage = sum(
            skill["damage"]
            for unit in self.outcome.stats["units"].values()
            for skill in unit["skills"].values()
            if skill["type"] == "COMMAND"
        )
        self.assertGreater(command_damage, 0)
        self.assertTrue(
            any(
                unit["normal_attacks"] > 0
                for unit in self.outcome.stats["units"].values()
            )
        )

    def test_layer_states_show_layers_and_consumption(self) -> None:
        self.assertIn("获得状态【警戒】（2 层）", self.report)
        self.assertRegex(self.report, r"的【警戒】消耗 1 层（剩余 \d+ 层）")
        self.assertRegex(self.report, r"的状态【警戒】被刷新（\d+ 层）")

    def test_false_report_shows_attribute_effect(self) -> None:
        self.assertIn("获得状态【伪报】", self.report)
        self.assertRegex(self.report, r"因【伪报】效果失效：(武力|统率|速度|智力)")


if __name__ == "__main__":
    unittest.main()

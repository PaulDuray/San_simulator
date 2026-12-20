# -*- coding:utf-8 -*-
"""战报细节（属性变化 / 层数消耗 / 伪报按持有者压制）的回归测试。"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import load_config, parse_config
from battle_arena.data_store import load_data_libraries
from battle_arena.report import render_report
from battle_arena.runner import simulate
from sgs_v2.battle_core.false_report_integration import (
    FALSE_REPORT_PROVIDER_SUPPRESSION_RULE_ID,
)
from sgs_v2.battle_core.provider_identity import SkillProviderRef
from sgs_v2.battle_core.provider_validity import ProviderValidityStatus
from sgs_v2.battle_core.skill_runtime import SkillSlot
from sgs_v2.battle_core.state_instance import StateInstance
from sgs_v2.battle_core.state_modifiers import AttributeBonusParams

ROOT = Path(__file__).resolve().parents[1]


def _pinned_data_dir() -> tempfile.TemporaryDirectory:
    """复制 data/ 并固定 sp_ma_chao 的养成数值。

    皇马枪战报断言依赖 50 级满进阶的数值口径；正式数据里的等级、
    进阶与典藏/动态标记会随网页端操作变化，这里覆写为确定值。
    """

    temp = tempfile.TemporaryDirectory()
    data_dir = Path(temp.name) / "data"
    shutil.copytree(ROOT / "data", data_dir)
    config_path = data_dir / "general_config.json"
    document = json.loads(config_path.read_text(encoding="utf-8"))
    document["general_configs"]["sp_ma_chao"] = {
        "level": 50,
        "advancement": 5,
        "allocated_attributes": {
            "attack": 73,
            "defense": 0,
            "speed": 27,
            "intelligence": 0,
            "charisma": 0,
            "politics": 0,
        },
        "troop_type": "SPEAR",
        "troop_aptitude": None,
        "position": "COMMANDER",
        "troops": 10000,
        "morale": 100,
    }
    config_path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return temp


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


def _battle_with_command_skill():
    """A1 装备一个指挥战法（自带槽），用于 provider 压制断言。"""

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
                            "inherent_skill": {
                                "id": "probe_command_skill",
                                "name": "指挥探针",
                                "type": "COMMAND",
                                "target": "SELF",
                                "apply_states": [
                                    {
                                        "state_id": "arena_attack_up",
                                        "rate": 0.1,
                                        "duration": 1,
                                        "removable": True,
                                    }
                                ],
                            },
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
    """伪报按"来源施加者"压制指挥/被动状态，并压制持有者的指挥/被动战法。"""

    @staticmethod
    def _attribute_state(
        instance_id: str,
        owner_id: str,
        *,
        source_id: str | None = None,
        skill_type: str = "COMMAND",
    ) -> StateInstance:
        return StateInstance(
            instance_id=instance_id,
            state_id="runtime_attribute_bonus",
            owner_id=owner_id,
            source_id=source_id if source_id is not None else owner_id,
            source_skill_id="probe_command",
            applied_round=1,
            applied_phase="ROUND_START",
            source_skill_type=skill_type,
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

    def test_states_sourced_by_the_false_report_holder_are_suppressed(self) -> None:
        battle = _battle()
        context = battle.context
        policy = battle.systems.state_effectiveness_policy

        context.states.add(self._attribute_state("probe_a1", "A1"))
        context.states.add(
            self._attribute_state("probe_a1_on_b", "B1", source_id="A1")
        )
        context.states.add(self._attribute_state("probe_b1", "B1"))

        self.assertEqual(
            len(policy.effective_instances(context, "A1", "runtime_attribute_bonus")),
            1,
        )

        context.states.add(self._false_report("probe_fr", "A1"))

        # A1 被伪报：A1 来源的指挥状态失效——无论状态落在谁身上。
        self.assertEqual(
            policy.effective_instances(context, "A1", "runtime_attribute_bonus"),
            (),
        )
        # B1 身上只剩 B1 自己来源的状态生效；A1 来源的那条被压制。
        self.assertEqual(
            len(policy.effective_instances(context, "B1", "runtime_attribute_bonus")),
            1,
        )

    def test_states_on_the_holder_from_others_are_not_suppressed(self) -> None:
        battle = _battle()
        context = battle.context
        policy = battle.systems.state_effectiveness_policy

        context.states.add(
            self._attribute_state("probe_b1_on_a", "A1", source_id="B1")
        )
        context.states.add(self._false_report("probe_fr", "A1"))

        # A1 被伪报不影响 B1 施加给 A1 的指挥状态（与旧"按持有者"口径相反）。
        self.assertEqual(
            len(policy.effective_instances(context, "A1", "runtime_attribute_bonus")),
            1,
        )

    def test_active_states_are_not_suppressed(self) -> None:
        battle = _battle()
        context = battle.context
        policy = battle.systems.state_effectiveness_policy
        active_state = self._attribute_state(
            "probe_active", "A1", skill_type="ACTIVE"
        )
        context.states.add(active_state)
        context.states.add(self._false_report("probe_fr2", "A1"))

        self.assertEqual(
            len(policy.effective_instances(context, "A1", "runtime_attribute_bonus")),
            1,
        )

    def test_false_report_suppresses_holder_command_provider(self) -> None:
        battle = _battle_with_command_skill()
        context = battle.context
        policy = battle.systems.provider_validity_policy
        provider = SkillProviderRef("A1", SkillSlot.INHERENT, "probe_command_skill")

        self.assertIs(
            policy.evaluate_provider(context, provider).status,
            ProviderValidityStatus.VALID,
        )

        context.states.add(self._false_report("probe_fr", "A1"))

        decision = policy.evaluate_provider(context, provider)
        self.assertIs(decision.status, ProviderValidityStatus.SUPPRESSED)
        self.assertIn(
            FALSE_REPORT_PROVIDER_SUPPRESSION_RULE_ID,
            [cause.rule_id for cause in decision.suppression_causes],
        )

    def test_provider_suppression_does_not_hit_other_skill_types(self) -> None:
        battle = _battle_with_command_skill()
        context = battle.context
        policy = battle.systems.provider_validity_policy
        # A1 没有装备该槽位战法时，无关 provider 不受伪报牵连。
        provider = SkillProviderRef("A1", SkillSlot.LEARNED_1, "probe_command_skill")
        context.states.add(self._false_report("probe_fr", "A1"))

        self.assertIs(
            policy.evaluate_provider(context, provider).status,
            ProviderValidityStatus.MISSING,
        )


    def test_false_report_apply_and_expiry_render_effect_lines(self) -> None:
        """伪报落地渲染"效果失效"行，到期渲染"解除，效果恢复"行。"""

        battle = _battle()
        context = battle.context
        # 甲的自带指挥状态（来源 A1）：伪报落地前生效。
        context.states.add(self._attribute_state("probe_aura", "A1"))
        lifecycle = battle.systems.state_lifecycle_system

        applied = lifecycle.apply(
            context,
            state_id="false_report",
            owner_id="A1",
            source_id="B1",
            removable=True,
        )
        self.assertIsNotNone(applied)
        expired = lifecycle.expire_state(
            context, applied.instance_id, reason="DURATION_EXPIRED"
        )
        self.assertIsNotNone(expired)

        report = render_report(context, [])
        self.assertIn("甲 因【伪报】效果失效：速度", report)
        self.assertIn("甲 因【伪报】解除，效果恢复：速度", report)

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
        cls.skill["activation_chance"] = 1.0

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


class NormalAttackRecoveryAttributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        library = {
            "report_lifesteal": {
                "id": "report_lifesteal",
                "name": "倒戈探针",
                "type": "PASSIVE",
                "target": "SELF",
                "triggers": [
                    {
                        "event": "PRE_BATTLE_SKILL",
                        "chance": 1.0,
                        "actions": [
                            {
                                "type": "state",
                                "state_id": "weapon_lifesteal",
                                "rate": 1.0,
                                "duration": 99,
                                "target": "SELF",
                                "removable": False,
                            }
                        ],
                    }
                ],
            },
            "report_heal": {
                "id": "report_heal",
                "name": "治疗探针",
                "type": "ACTIVE",
                "activation_chance": 1.0,
                "cooldown_rounds": 0,
                "target": "SELF",
                "actions": [
                    {"type": "recovery", "target": "SELF", "amount": 1000}
                ],
            },
        }
        config = parse_config(
            {
                "max_rounds": 1,
                "skill_library": library,
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 10000,
                                "attack": 100,
                                "defense": 1,
                                "speed": 50,
                                "intelligence": 100,
                                "inherent_skill": "report_lifesteal",
                                "carried_skills": ["report_heal"],
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 10000,
                                "attack": 1000,
                                "defense": 100,
                                "speed": 300,
                                "intelligence": 100,
                            }
                        ]
                    },
                ],
            }
        )
        cls.outcome = simulate(config, seed=1)

    def test_units_expose_zero_normal_attack_recovery(self) -> None:
        units = self.outcome.stats["units"]
        self.assertTrue(all("normal_attack_recovery" in unit for unit in units.values()))
        self.assertTrue(all(unit["normal_attack_recovery"] == 0 for unit in units.values()))
        attacker = units["A1"]
        self.assertGreater(attacker["normal_attacks"], 0)
        self.assertGreater(attacker["normal_attack_damage"], 0)

    def test_lifesteal_and_direct_heal_stay_with_source_skills(self) -> None:
        attacker = self.outcome.stats["units"]["A1"]
        self.assertGreater(attacker["skills"]["report_lifesteal"]["recovery"], 0)
        self.assertGreater(attacker["skills"]["report_heal"]["recovery"], 0)
        self.assertEqual(attacker["normal_attack_recovery"], 0)

    def test_text_summary_shows_normal_attack_recovery(self) -> None:
        normal_lines = [
            line for line in self.outcome.summary_text.splitlines()
            if "普通攻击：" in line
        ]
        self.assertTrue(normal_lines)
        self.assertTrue(all("救援 0" in line for line in normal_lines))


class ReportDetailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        temp = _pinned_data_dir()
        cls.addClassCleanup(temp.cleanup)
        cls.outcome = simulate(
            load_config(
                ROOT / "samples" / "huangma_vs_fugui.json",
                data_dir=Path(temp.name) / "data",
            ),
            seed=7,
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
        # v4.87 口径：percent 行按"当前值"（施加时刻实时快照）展示。
        self.assertRegex(
            self.report,
            r"获得状态【属性修饰】：武力 (提高|降低)当前值（[\d.]+）的\d+\.\d%",
        )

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
        # v5.24：警戒消耗行改由伤害行后缀派生（紧跟伤害行），句式改为
        # 「a的【警戒】消耗1层（剩余y层）」。
        self.assertRegex(self.report, r"的【警戒】消耗1层（剩余\d+层）")

    def test_accumulate_refresh_wording(self) -> None:
        # “被刷新（N 层）”措辞用确定性场景覆盖（样例战报的刷新出现与否
        # 依赖随机轨迹——实时属性口径（v4.58）下施加概率随状态变化，
        # 机鉴先识的二次施加不再保证发生）。
        stacker = {
            "id": "stack_probe",
            "name": "叠层探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "cooldown_rounds": 0,
            "target": "SELF",
            "actions": [
                {
                    "type": "state",
                    "state_id": "arena_incoming_down",
                    "rate": 0.1,
                    "duration": 3,
                    "stack_mode": "accumulate",
                    "max_stacks": 99,
                    "removable": True,
                }
            ],
        }
        config = parse_config(
            {
                "max_rounds": 2,
                "seed": 1,
                "skill_library": {"stack_probe": stacker},
                "teams": [
                    {
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 10000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 300,
                                "intelligence": 100,
                                "carried_skills": ["stack_probe"],
                            }
                        ]
                    },
                    {
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 10000,
                                "attack": 10,
                                "defense": 100,
                                "speed": 10,
                                "intelligence": 10,
                            }
                        ]
                    },
                ],
            }
        )
        report = simulate(config, seed=1).report_text
        self.assertIn("获得状态【受到伤害降低】", report)
        self.assertRegex(report, r"的状态【受到伤害降低】被刷新（2 层）")

if __name__ == "__main__":
    unittest.main()

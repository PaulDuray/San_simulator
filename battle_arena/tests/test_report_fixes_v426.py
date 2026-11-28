# -*- coding:utf-8 -*-
"""三项战报修复的回归测试（v4.26）。

1. 被压制（伪报等）的属性修饰施加在战报中标注"暂未生效"且不展示数值；
2. 突击类多次命中的目标按每次命中逐个展示（不去重，可重复）；
3. 战前准备阶段展示逐武将的兵种适性缩放明细（仙人倍率最后生效）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.runner import simulate
from battle_arena.report import render_report


def _base_config(team_a_generals, team_b_generals, *, seed: int = 1):
    config = parse_config(
        {
            "max_rounds": 1,
            "seed": seed,
            "teams": [
                {"generals": team_a_generals},
                {"generals": team_b_generals},
            ],
        }
    )
    return build_battle(config, seed=seed)


def _plain_general(name: str, **extra):
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 5000,
        "attack": 100,
        "defense": 100,
        "speed": 100,
        "intelligence": 100,
    }
    general.update(extra)
    return general


# COMMAND 来源的属性修饰：持续到战斗结束，保证在突击阶段之前已生效。
_DEBUFF_COMMAND_SKILL = {
    "id": "probe_debuff",
    "name": "压制探针",
    "type": "COMMAND",
    "target": "SELF",
    "triggers": [
        {
            "event": "NORMAL_ATTACK_AFTER",
            "conditions": {"subject_side": "TEAM"},
            "actions": [
                {
                    "type": "attribute",
                    "target": "FIXED_ALL_ENEMIES",
                    "attribute": "combat",
                    "mode": "percent",
                    "amount": -0.1,
                    "duration": 99,
                    "removable": True,
                }
            ],
        }
    ],
}

# ACTIVE 来源的属性修饰：伪报不压制，战报应正常展示数值。
_BUFF_ACTIVE_SKILL = {
    "id": "probe_buff",
    "name": "生效探针",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "actions": [
        {
            "type": "attribute",
            "target": "ALL_TEAM",
            "attribute": "attack",
            "mode": "percent",
            "amount": 0.2,
            "duration": 2,
            "removable": True,
        }
    ],
}

_FALSE_REPORT_COMMAND_SKILL = {
    "id": "probe_false_report",
    "name": "伪报探针",
    "type": "COMMAND",
    "target": "SELF",
    "triggers": [
        {
            "event": "PRE_BATTLE_SKILL",
            "actions": [
                {
                    "type": "state",
                    "state_id": "false_report",
                    "target": "FIXED_ALL_ENEMIES",
                    "expires_round": 2,
                    "removable": True,
                }
            ],
        }
    ],
}

_REPEAT_ASSAULT_SKILL = {
    "id": "probe_repeat",
    "name": "连击探针",
    "type": "ASSAULT",
    "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "actions": [
        {
            "type": "repeat",
            "min": 3,
            "max": 3,
            "actions": [
                {
                    "type": "group",
                    "target": "SINGLE_RANDOM_ENEMY",
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "WEAPON",
                            "coefficient": 0.66,
                        }
                    ],
                }
            ],
        }
    ],
}


class SuppressedAttributeNoteTests(unittest.TestCase):
    """被伪报压制的属性修饰施加：标注"暂未生效"且无数值。"""

    def test_suppressed_line_is_annotated_and_unsuppressed_has_numbers(self) -> None:
        # v4.56 伪报重做：伪报压制持有者的指挥/被动战法触发器——COMMAND
        # 探针在触发前即被拦截，战报改为「因为甲的伪报效果，压制探针无法发动」；
        # 旧的「（因【伪报】压制，暂未生效）」状态级标注不再出现（状态未施加）。
        # ACTIVE 探针不受伪报影响，数值正常展示。
        config = parse_config(
            {
                "max_rounds": 2,
                "teams": [
                    {
                        "generals": [
                            _plain_general(
                                "甲",
                                carried_skills=[
                                    _DEBUFF_COMMAND_SKILL,
                                    _BUFF_ACTIVE_SKILL,
                                ],
                            )
                        ]
                    },
                    {
                        "generals": [
                            _plain_general(
                                "乙",
                                carried_skills=[_FALSE_REPORT_COMMAND_SKILL],
                                speed=90,
                            )
                        ]
                    },
                ],
            }
        )
        report = simulate(config, seed=1).report_text

        # COMMAND 触发器被伪报压制：出战报提示，不施加状态。
        self.assertIn("因为甲的伪报效果，压制探针无法发动", report)
        self.assertNotIn("因【伪报】压制，暂未生效", report)
        # ACTIVE 来源不受伪报压制，数值正常展示。
        self.assertIn("获得状态【属性修饰】", report)
        self.assertIn("→", report)
        self.assertIn("%", report)

    def test_suppressed_note_deduped_per_round_then_reappears(self) -> None:
        """伪报重做（v4.56）：停发提示同一武将/战法/时机/回合只出一次，
        下一回合再触发再提示。"""

        multi = {
            "id": "probe_multi",
            "name": "多次探针",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "UNIT_ACTION_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "WEAPON",
                            "coefficient": 0.1,
                            "target": "SINGLE_RANDOM_ENEMY",
                        }
                    ],
                }
            ],
        }
        config = parse_config(
            {
                "max_rounds": 2,
                "teams": [
                    {
                        "generals": [
                            _plain_general("甲", carried_skills=[multi]),
                            _plain_general(
                                "乙", speed=90, position="DEPUTY_1"
                            ),
                            _plain_general(
                                "丙", speed=80, position="DEPUTY_2"
                            ),
                        ]
                    },
                    {
                        "generals": [
                            _plain_general(
                                "丁",
                                carried_skills=[_FALSE_REPORT_COMMAND_SKILL],
                                speed=70,
                            )
                        ]
                    },
                ],
            }
        )
        report = simulate(config, seed=1).report_text
        note = "因为甲的伪报效果，多次探针无法发动"
        self.assertGreaterEqual(report.count(note), 1, "应出现停发提示")
        self.assertLessEqual(
            report.count(note), 2,
            "提示按（武将, 战法, 时机, 回合）去重，两回合至多两次",
        )

    def test_unsuppressed_attribute_lines_keep_numbers(self) -> None:
        config = parse_config(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            _plain_general("甲", carried_skills=[_BUFF_ACTIVE_SKILL])
                        ]
                    },
                    {"generals": [_plain_general("乙")]},
                ],
            }
        )
        report = simulate(config, seed=1).report_text

        self.assertNotIn("暂未生效", report)
        self.assertIn("获得状态【属性修饰】", report)
        self.assertIn("→", report)
        self.assertIn("%", report)


class RepeatHitTargetTests(unittest.TestCase):
    """多次命中按每次展示目标，可重复不去重。"""

    def test_repeat_targets_are_shown_per_hit(self) -> None:
        # 敌军只有一人，3 次命中目标必然重复且相同。
        config = parse_config(
            {
                "max_rounds": 2,
                "teams": [
                    {
                        "generals": [
                            _plain_general(
                                "甲", carried_skills=[_REPEAT_ASSAULT_SKILL]
                            )
                        ]
                    },
                    {"generals": [_plain_general("乙")]},
                ],
            }
        )
        report = simulate(config, seed=1).report_text

        self.assertIn("发动【连击探针】，目标：乙、乙、乙", report)


class AptitudeNoteTests(unittest.TestCase):
    """战前准备阶段展示兵种适性缩放明细。"""

    def test_aptitude_note_lists_scaled_attributes(self) -> None:
        config = parse_config(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            _plain_general(
                                "甲",
                                troop_type="SPEAR",
                                aptitudes={"SPEAR": "S"},
                            )
                        ]
                    },
                    {"generals": [_plain_general("乙")]},
                ],
            }
        )
        report = simulate(config, seed=1).report_text

        lines = report.splitlines()
        stage_index = next(
            i for i, line in enumerate(lines) if line.startswith("[阶段] 战前准备")
        )
        note_lines = [
            line
            for line in lines[stage_index + 1 :]
            if "以枪兵出战（适性 S）" in line
        ]
        self.assertTrue(note_lines)
        self.assertIn("甲 以枪兵出战（适性 S）：武力 100→120", note_lines[0])
        self.assertIn("统率 100→120", note_lines[0])
        self.assertIn("速度 100→120", note_lines[0])
        self.assertIn("智力 100→120", note_lines[0])

    def test_immortal_multiplier_applied_after_aptitude(self) -> None:
        config = parse_config(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "generals": [
                            _plain_general(
                                "甲",
                                troop_type="CAVALRY",
                                aptitudes={"CAVALRY": "A"},
                                immortal=True,
                            )
                        ]
                    },
                    {"generals": [_plain_general("乙")]},
                ],
            }
        )
        report = simulate(config, seed=1).report_text

        self.assertIn("甲 以骑兵出战（适性 A）：武力 100→130", report)
        self.assertIn("；仙人全属性 ×1.3（在适性之后生效）", report)


if __name__ == "__main__":
    unittest.main()

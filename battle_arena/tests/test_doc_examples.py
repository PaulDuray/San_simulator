# -*- coding:utf-8 -*-
"""文档示例固化测试（v5.39 P5 返工）：CUSTOM_SKILLS.md 6.3.1「按武器种类分支」。

示例必须与《自定义武将和战法教程》6.3.1 末的完整示例保持同构（被动战法 +
group 包住的目标组模板 + owner_weapon_kind 四分支）。这里除了 parse_config
可解析，还实跑验证行为（固定种子统计「受伤害目标数 / 获得虚弱目标数」）：
- 长兵（pole）：每个种子 2 人受伤害、2 人获得虚弱；
- 剑 / 刀 / 其余 / 未装备：2 人受伤害、无人获得虚弱（虚弱步骤被
  ``"1.actions[2]": null`` 删除）；
- 弓（bow）：60% 升级分支（目标数 +1，continue_after_chance_fail 续行）+
  弓兜底分支——每个种子恰好 3 人或 2 人受伤害且同数获得虚弱，200 种子里
  3 人约占六成（2026-12-29 实测 134 / 66）。

教训背景：初版示例用裸 damage/state 模板 + 分支 retarget: true，只过了
parse_config，运行时四个分支全部空转——文档示例必须实跑看行为（维护注意
事项固定原则第 17 条）。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.config import parse_config  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402

# 与 CUSTOM_SKILLS.md 6.3.1「按武器种类分支与概率兜底」的完整示例同构。
WEAPON_BRANCH_DEMO = {
    "id": "weapon_branch_demo",
    "name": "武器分支示例",
    "type": "PASSIVE",
    "triggers": [
        {
            "event": "ACTION_START_SKILLS",
            "conditions": {"min_round": 1, "max_round": 1},
            "actions": [
                {
                    "type": "conditional",
                    "iterate": "SELF",
                    "actions": [
                        {
                            "type": "group",
                            "target": "CHOOSE_N_RANDOM_ENEMIES",
                            "target_count": 2,
                            "actions": [
                                {
                                    "type": "damage",
                                    "damage_type": "WEAPON",
                                    "coefficient": 3.0,
                                },
                                {
                                    "type": "state",
                                    "state_id": "weakness",
                                    "duration": 2,
                                    "block_probability": 0.3,
                                },
                            ],
                        }
                    ],
                    "branches": [
                        {"conditions": {"owner_weapon_kind": "pole"}},
                        {
                            "conditions": {"owner_weapon_kind": "bow"},
                            "chance": 0.6,
                            "continue_after_chance_fail": True,
                            "overrides": {"1": {"target_count": 3}},
                        },
                        {"conditions": {"owner_weapon_kind": "bow"}},
                        {
                            "conditions": {
                                "owner_weapon_kind": [
                                    "sword",
                                    "blade",
                                    "other",
                                    "none",
                                ]
                            },
                            "overrides": {"1.actions[2]": None},
                        },
                    ],
                }
            ],
        }
    ],
}

ENEMIES = ("乙", "丙", "丁")
ENEMY_POSITIONS = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")


def _weapon(name: str, kind: str) -> list[dict]:
    return [
        {
            "item_id": "w1",
            "item_name": name,
            "attributes": {},
            "skills": [],
            "weapon_kind": kind,
        }
    ]


def _config(loadout) -> dict:
    return {
        "battle_id": "doc-weapon-branch-demo",
        "max_rounds": 1,
        "skill_library": {"weapon_branch_demo": WEAPON_BRANCH_DEMO},
        "teams": [
            {
                "team_id": "A",
                "generals": [
                    {
                        "name": "甲",
                        "position": "COMMANDER",
                        "troops": 10000,
                        "attack": 100,
                        "defense": 100,
                        "speed": 130,
                        "intelligence": 50,
                        "level": 50,
                        "troop_type": "CAVALRY",
                        "inherent_skill": "weapon_branch_demo",
                        "equipment_loadout": loadout,
                    }
                ],
            },
            {
                "team_id": "B",
                "generals": [
                    {
                        "name": name,
                        "position": position,
                        "troops": 10000,
                        "attack": 10,
                        "defense": 200,
                        "speed": 60,
                        "intelligence": 50,
                        "level": 50,
                        "troop_type": "SHIELD",
                    }
                    for name, position in zip(ENEMIES, ENEMY_POSITIONS)
                ],
            },
        ],
    }


def _target_counts(loadout, seed) -> tuple[int, int]:
    """返回（示例名下受伤害目标数，获得虚弱目标数）。"""
    report = simulate(_config(loadout), seed=seed).report_text
    damaged = {
        name
        for name in ENEMIES
        if f"的【武器分支示例】对 {name} 造成" in report
    }
    weakened = {
        name
        for name in ENEMIES
        if f"，{name} 获得状态【虚弱】" in report
    }
    return len(damaged), len(weakened)


class WeaponBranchDemoDocExampleTests(unittest.TestCase):
    SEED_SPAN = 12
    BOW_SPAN = 200

    def test_example_parses(self) -> None:
        parse_config(_config(_weapon("铁枪", "pole")))

    def test_pole_keeps_weakness_step(self) -> None:
        for seed in range(1, self.SEED_SPAN + 1):
            self.assertEqual(
                _target_counts(_weapon("铁枪", "pole"), seed), (2, 2), seed
            )

    def test_other_kinds_and_unequipped_drop_weakness_step(self) -> None:
        for loadout in (
            _weapon("倚天剑", "sword"),
            _weapon("青龙偃月刀", "blade"),
            _weapon("白羽扇", "other"),
            None,  # 未装备：weapon_kind 视同 "none"
        ):
            for seed in range(1, self.SEED_SPAN + 1):
                self.assertEqual(
                    _target_counts(loadout, seed), (2, 0), (loadout, seed)
                )

    def test_bow_upgrade_or_fallback_never_whiffs(self) -> None:
        # 60% 升级（3 人）+ 兜底（2 人）：每个种子恰好其一，无人空转。
        three = 0
        for seed in range(1, self.BOW_SPAN + 1):
            counts = _target_counts(_weapon("养由基弓", "bow"), seed)
            self.assertIn(counts, ((3, 3), (2, 2)), seed)
            if counts == (3, 3):
                three += 1
        # 期望 60%（2026-12-29 实测 134 / 200）；界宽 ±30 个种子，稳定不脆。
        self.assertGreaterEqual(three, 90, three)
        self.assertLessEqual(three, 160, three)


if __name__ == "__main__":
    unittest.main()

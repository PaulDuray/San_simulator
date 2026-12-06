# -*- coding:utf-8 -*-
"""percent 冻结基数口径（v4.87 起一律实时，2026-12-06）。

- 战前基础值：武将面板白值（等级/进阶/加点），builder 存 metadata；
- 战斗基础值：适性/仙人/战前阶段战法改变后的最终属性，引擎在开战前快照；
- percent 属性状态施加时（含 PRE_BATTLE 阶段）一律按**目标施加时刻的
  实时属性**换算固定变化量落地（v4.87 用户口径：战前阶段实时值即含适性
  与此前战前修改）；战报按"提高/降低当前值（xxx）的yyy%"展示。
"""

from __future__ import annotations

import unittest

from battle_arena.config import parse_config
from battle_arena.runner import simulate


def _command_skill(skill_id: str, name: str, *, mode: str, amount: float) -> dict:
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
                        "type": "attribute",
                        "target": "SELF",
                        "attribute": "attack",
                        "mode": mode,
                        "amount": amount,
                        "duration": 99,
                        "removable": True,
                    }
                ],
            }
        ],
    }


_WENWU_STYLE_PERCENT_COMMAND = _command_skill(
    "probe_pre_percent", "战前百分比探针", mode="percent", amount=0.1
)
_FLAT_COMMAND = _command_skill(
    "probe_pre_flat", "战前固定探针", mode="flat", amount=20
)

# 战斗中触发：友军普攻后对全体敌人攻击 -10%（percent）。
_BATTLE_PERCENT_DEBUFF_SKILL = {
    "id": "probe_battle_percent",
    "name": "战斗百分比探针",
    "type": "COMMAND",
    "target": "SELF",
    "triggers": [
        {
            "event": "NORMAL_ATTACK_AFTER",
            "chance": 1.0,
            "conditions": {"subject_side": "TEAM"},
            "actions": [
                {
                    "type": "attribute",
                    "target": "FIXED_ALL_ENEMIES",
                    "attribute": "attack",
                    "mode": "percent",
                    "amount": -0.1,
                    "duration": 99,
                    "removable": True,
                }
            ],
        }
    ],
}


def _general(name: str, *, aptitude: str | None = "S", **extra) -> dict:
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 5000,
        "attack": 100,
        "defense": 100,
        "speed": 100,
        "intelligence": 100,
        "troop_type": "SPEAR",
        "troop_aptitude": aptitude,
    }
    general.update(extra)
    return general


def _config(*, max_rounds: int, team_a: list[dict], team_b: list[dict]):
    return parse_config(
        {
            "max_rounds": max_rounds,
            "aptitude_rates": {"S": 1.2},
            "skill_library": {
                "probe_pre_percent": _WENWU_STYLE_PERCENT_COMMAND,
                "probe_pre_flat": _FLAT_COMMAND,
                "probe_battle_percent": _BATTLE_PERCENT_DEBUFF_SKILL,
            },
            "teams": [
                {"generals": team_a},
                {"generals": team_b},
            ],
        }
    )


class PreBattleBaseTests(unittest.TestCase):
    """战前施加的 percent 按施加时刻实时值（含适性，v4.87 口径）。

    断言走开战快照与 STATE_APPLIED payload：run() 结束后状态会在
    BATTLE_END 被清场，事后读属性拿不到状态贡献。
    """

    def test_pre_battle_percent_uses_live_base(self) -> None:
        config = _config(
            max_rounds=1,
            team_a=[_general("甲", skills=["probe_pre_percent"], speed=200)],
            team_b=[_general("乙", speed=50)],
        )
        battle = __import__("battle_arena").build_battle(config, seed=1)
        battle.run()
        snapshot = battle.context.metadata["battle_base_attributes"]["A1"]
        # 适性 S ×1.2 → 施加时刻实时 120；percent 按实时换算 → 贡献 12，
        # 快照 132（v4.87 前旧口径冻结白值 100，快照 130）。
        self.assertAlmostEqual(snapshot["attack"], 132.0, places=6)
        self.assertEqual(self._applied_base_values(battle, "probe_pre_percent"), [120.0])

    def test_pre_battle_percent_report_shows_live_base(self) -> None:
        config = _config(
            max_rounds=1,
            team_a=[_general("甲", skills=["probe_pre_percent"], speed=200)],
            team_b=[_general("乙", speed=50)],
        )
        report = simulate(config, seed=1).report_text
        self.assertIn("提高当前值（120）的10.0%", report)

    def test_flat_mode_is_unaffected(self) -> None:
        config = _config(
            max_rounds=1,
            team_a=[_general("甲", skills=["probe_pre_flat"], speed=200)],
            team_b=[_general("乙", speed=50)],
        )
        battle = __import__("battle_arena").build_battle(config, seed=1)
        battle.run()
        snapshot = battle.context.metadata["battle_base_attributes"]["A1"]
        self.assertAlmostEqual(snapshot["attack"], 140.0, places=6)

    @staticmethod
    def _applied_base_values(battle, skill_id: str) -> list[float]:
        values = []
        for event in battle.context.event_bus.history:
            payload = event.payload
            if (
                event.event_type.name == "STATE_APPLIED"
                and payload.get("source_skill_id") == skill_id
                and payload.get("state_id") == "runtime_attribute_bonus"
            ):
                params = payload.get("runtime_params") or {}
                values.append(params.get("base_value"))
        return values


class BattleBaseTests(unittest.TestCase):
    """开战后施加的 percent 按施加时刻实时值（含战前战法改变）。"""

    def test_battle_percent_uses_live_including_pre_battle_changes(
        self,
    ) -> None:
        config = _config(
            max_rounds=1,
            team_a=[_general("甲", skills=["probe_battle_percent"], speed=200)],
            # 乙战前给自己固定 +20 → 施加时刻实时 = 120（适性）+ 20 = 140。
            team_b=[_general("乙", skills=["probe_pre_flat"], speed=50)],
        )
        battle = __import__("battle_arena").build_battle(config, seed=1)
        battle.run()
        snapshot = battle.context.metadata["battle_base_attributes"]["B1"]
        self.assertAlmostEqual(snapshot["attack"], 140.0, places=6)
        self.assertEqual(
            PreBattleBaseTests._applied_base_values(battle, "probe_battle_percent"),
            [140.0],
        )

    def test_battle_percent_report_shows_live_base(self) -> None:
        config = _config(
            max_rounds=1,
            team_a=[_general("甲", skills=["probe_battle_percent"], speed=200)],
            team_b=[_general("乙", skills=["probe_pre_flat"], speed=50)],
        )
        report = simulate(config, seed=1).report_text
        self.assertIn("降低当前值（140）的10.0%", report)


if __name__ == "__main__":
    unittest.main()

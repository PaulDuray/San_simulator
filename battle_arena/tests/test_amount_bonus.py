# -*- coding:utf-8 -*-
"""attribute 动作 amount_bonus（2026-11-21）：来源加成按幅度叠加。

口径：最终 amount = sign(amount) × (|amount| × scaling + Σ 贡献)，cap 在
bonus 之后统一钳制；bonus 贡献跟随 amount 符号——减益加深、增益加强，
与 rate_bonus 的"加幅度"口径一致。只允许 ADVANCEMENT / COLLECTION /
DYNAMIC 来源。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from sgs_v2.battle_core.events import EventType


def _general(name, *, position="COMMANDER", speed=100, troops=100000,
             advancement=0, skills=()):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 50,
        "star": 3,
        "advancement": advancement,
    }
    if skills:
        general["skills"] = list(skills)
    return general


def _bonus_skill(*, amount, bonus=None, cap=None):
    action = {
        "type": "attribute", "attribute": "attack",
        "mode": "percent", "amount": amount, "duration": 99,
    }
    if bonus is not None:
        action["amount_bonus"] = bonus
    if cap is not None:
        action["cap"] = cap
    return {
        "id": "bonus_probe", "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "ROUND_START", "chance": 1.0, "actions": [action]},
        ],
    }


def _battle(skill, *, advancement):
    config = {
        "max_rounds": 1,
        "skill_library": {"bonus_probe": skill},
        "teams": [
            {"generals": [_general("甲", speed=101, advancement=advancement,
                                   skills=["bonus_probe"])]},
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
    return [p["runtime_params"]["amount"] for p in grants
            if p["runtime_params"]["attribute"] == "attack"]


class AmountBonusParseTests(unittest.TestCase):
    def _parse(self, skill):
        return parse_skill_spec(skill, "bonus_probe").triggers[0].actions[0]

    def test_amount_bonus_parsed(self) -> None:
        spec = self._parse(_bonus_skill(
            amount=-0.03,
            bonus=[{"source": "ADVANCEMENT", "amount": 0.005}],
        ))
        self.assertEqual(len(spec.amount_bonus), 1)
        self.assertEqual(spec.amount_bonus[0].source, "ADVANCEMENT")

    def test_multiple_entries_accumulate(self) -> None:
        spec = self._parse(_bonus_skill(
            amount=0.1,
            bonus=[
                {"source": "ADVANCEMENT", "amount": 0.005},
                {"source": "COLLECTION", "amount": 0.01},
                {"source": "DYNAMIC", "amount": 0.01},
            ],
        ))
        self.assertEqual(len(spec.amount_bonus), 3)

    def test_target_state_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            self._parse(_bonus_skill(
                amount=0.1,
                bonus=[{"source": "TARGET_STATE", "amount": 0.02,
                        "state_id": "burn"}],
            ))


class AmountBonusBattleTests(unittest.TestCase):
    def test_negative_percent_deepens_with_advancement(self) -> None:
        amounts = _battle(
            _bonus_skill(
                amount=-0.03,
                bonus=[{"source": "ADVANCEMENT", "amount": 0.005}],
            ),
            advancement=3,
        )
        self.assertEqual(len(amounts), 1)
        self.assertAlmostEqual(amounts[0], -0.045, places=6)

    def test_positive_flat_strengthens_with_advancement(self) -> None:
        skill = _bonus_skill(
            amount=10,
            bonus=[{"source": "ADVANCEMENT", "amount": 5}],
        )
        skill["triggers"][0]["actions"][0]["mode"] = "flat"
        amounts = _battle(skill, advancement=2)
        self.assertEqual(len(amounts), 1)
        self.assertAlmostEqual(amounts[0], 20.0, places=6)

    def test_zero_advancement_leaves_amount(self) -> None:
        amounts = _battle(
            _bonus_skill(
                amount=-0.03,
                bonus=[{"source": "ADVANCEMENT", "amount": 0.005}],
            ),
            advancement=0,
        )
        self.assertEqual(len(amounts), 1)
        self.assertAlmostEqual(amounts[0], -0.03, places=6)

    def test_cap_clamps_after_bonus(self) -> None:
        amounts = _battle(
            _bonus_skill(
                amount=10,
                bonus=[{"source": "ADVANCEMENT", "amount": 5}],
                cap=20,
            ),
            advancement=3,
        )
        self.assertEqual(len(amounts), 1)
        self.assertAlmostEqual(amounts[0], 20.0, places=6)


class FloorTests(unittest.TestCase):
    def test_floor_clamps_negative_amount(self) -> None:
        skill = _bonus_skill(
            amount=-0.03,
            bonus=[{"source": "ADVANCEMENT", "amount": 0.005}],
        )
        skill["triggers"][0]["actions"][0]["floor"] = -0.04
        amounts = _battle(skill, advancement=3)
        self.assertEqual(len(amounts), 1)
        self.assertAlmostEqual(amounts[0], -0.04, places=6)

    def test_floor_below_amount_passes_through(self) -> None:
        skill = _bonus_skill(amount=-0.03)
        skill["triggers"][0]["actions"][0]["floor"] = -0.15
        amounts = _battle(skill, advancement=0)
        self.assertEqual(len(amounts), 1)
        self.assertAlmostEqual(amounts[0], -0.03, places=6)

    def test_negative_floor_does_not_touch_positive_amount(self) -> None:
        skill = _bonus_skill(amount=0.07)
        skill["triggers"][0]["actions"][0]["floor"] = -0.15
        amounts = _battle(skill, advancement=0)
        self.assertEqual(len(amounts), 1)
        self.assertAlmostEqual(amounts[0], 0.07, places=6)


if __name__ == "__main__":
    unittest.main()

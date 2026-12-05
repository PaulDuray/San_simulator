# -*- coding:utf-8 -*-
"""状态幅度下限 rate_floor（v4.79，2026-12-04 用户确认）。

v4.78 状态条目未知键报错后清理了傲睨王侯的死键 `floor: 0.15`（想给幅度设
下限、从未生效）；v4.79 新增与 `rate_cap` 对称的 `rate_floor`：

    最终幅度 = clamp(min(rate_cap, max(rate_floor, rate × 缩放因子 + 来源加成)), 0, 1)

- 先夹下限、再夹上限（用户口径"下限先夹、上限后夹"）；
- `rate_floor > rate_cap` 解析报错；
- JSON 动作路径（`state` 动作）与引擎原生路径（`apply_states` / `effects`）
  行为一致；
- 旧键 `floor` 仍然报错（不是别名）。

幅度一律读 STATE_APPLIED 的 `runtime_params.rate`（施加时冻结）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "rate_floor_probe"


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 10000, "attack": 100,
        "defense": 100, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


def _rates(skill, caster, *, carried=False) -> list[float | None]:
    """施法者带被测战法跑一场，返回每次施加/刷新 arena_incoming_up 时冻结的 rate。"""
    general = dict(caster)
    if carried:
        general["carried_skills"] = [skill]
        library = {skill["id"]: skill}
    else:
        general["inherent_skill"] = SKILL_ID
        library = {SKILL_ID: skill}
    config = parse_config({
        "max_rounds": 2, "seed": 5, "skill_library": library,
        "teams": [
            {"generals": [general]},
            {"generals": [_general("敌", attack=1, speed=10)]},
        ],
    })
    battle = build_battle(config, seed=5)
    rates: list[float | None] = []

    def on(event) -> None:
        payload = event.payload or {}
        if payload.get("state_id") != "arena_incoming_up":
            return
        params = payload.get("runtime_params") or {}
        value = params.get("rate") if isinstance(params, dict) else getattr(params, "rate", None)
        rates.append(value)

    # 同来源重复施加走刷新（STATE_REFRESHED），冻结 rate 一样随刷新更新。
    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on)
    battle.context.event_bus.subscribe(EventType.STATE_REFRESHED, on)
    battle.run()
    return rates


def _active(state):
    """ACTIVE 探针：每回合对确定性单体施加该状态（JSON 动作路径）。"""
    return {
        "id": SKILL_ID, "name": "幅度下限探针", "type": "ACTIVE",
        "activation_chance": 1.0, "target": "SINGLE_DETERMINISTIC_ENEMY",
        "actions": [
            {"type": "state", **state, "target": "SINGLE_DETERMINISTIC_ENEMY"},
            {"type": "damage", "damage_type": "STRATEGY", "coefficient": 0.05},
        ],
    }


def _passive(state):
    """PASSIVE 探针：战前给自己施加该状态（引擎原生路径）。"""
    return {"id": SKILL_ID, "name": "幅度下限探针", "type": "PASSIVE",
            "target": "SELF", "apply_states": [state]}


def _state():
    return {
        "state_id": "arena_incoming_up", "rate": 0.1,
        "rate_scaling": {"attribute": "INTELLIGENCE", "a": 0, "b": 300, "c": 1},
        "rate_floor": 0.15, "rate_cap": 0.5,
        "damage_type": "WEAPON", "duration": 4, "removable": True,
    }


class RateFloorJsonPathTests(unittest.TestCase):
    """JSON 动作路径（state 动作）。"""

    def test_floor_lifts_low_attribute_and_cap_still_wins(self) -> None:
        # 因子 = 智力/300：智力 100 → 0.0333 抬到下限 0.15；1000 → 1/3 不动；
        # 2000 → 2/3 被上限压回 0.5（先夹下限、后夹上限）。
        skill = _active(_state())
        for intelligence, expected in ((100, 0.15), (1000, 0.1 * 1000 / 300), (2000, 0.5)):
            with self.subTest(intelligence=intelligence):
                rates = _rates(
                    skill, _general("甲", intelligence=intelligence, speed=300),
                    carried=True,
                )
                self.assertEqual(len(rates), 2, "两回合各施加一次")
                for value in rates:
                    self.assertAlmostEqual(value, expected, places=9)

    def test_floor_applies_without_scaling(self) -> None:
        # 没写缩放：下限照样生效（此前这类条目完全不进缩放分支）。
        state = {"state_id": "arena_incoming_up", "rate": 0.1, "rate_floor": 0.15,
                 "damage_type": "WEAPON", "duration": 4, "removable": True}
        rates = _rates(_active(state), _general("甲", speed=300), carried=True)
        self.assertEqual(rates, [0.15, 0.15])


class RateFloorNativePathTests(unittest.TestCase):
    """引擎原生路径（apply_states），与 JSON 路径同口径。"""

    def test_native_apply_states_floor_and_cap(self) -> None:
        skill = _passive({**_state(), "removable": False})
        for intelligence, expected in ((100, 0.15), (1000, 0.1 * 1000 / 300), (2000, 0.5)):
            with self.subTest(intelligence=intelligence):
                rates = _rates(skill, _general("甲", intelligence=intelligence))
                self.assertEqual(len(rates), 1)
                self.assertAlmostEqual(rates[0], expected, places=9)


class RateFloorValidationTests(unittest.TestCase):
    def test_floor_above_cap_rejected(self) -> None:
        skill = _active({**_state(), "rate_floor": 0.6, "rate_cap": 0.5})
        with self.assertRaises(ConfigError):
            parse_config({
                "max_rounds": 1, "seed": 5,
                "skill_library": {SKILL_ID: skill},
                "teams": [
                    {"generals": [_general("甲", inherent_skill=SKILL_ID)]},
                    {"generals": [_general("敌", attack=1, speed=10)]},
                ],
            })

    def test_legacy_floor_key_still_rejected(self) -> None:
        # 旧键 floor 不是别名：状态条目写了仍然报错（v4.78 守卫保持）。
        state = dict(_state())
        state.pop("rate_floor")
        state["floor"] = 0.15
        skill = _active(state)
        with self.assertRaises(ConfigError):
            parse_config({
                "max_rounds": 1, "seed": 5,
                "skill_library": {SKILL_ID: skill},
                "teams": [
                    {"generals": [_general("甲", inherent_skill=SKILL_ID)]},
                    {"generals": [_general("敌", attack=1, speed=10)]},
                ],
            })


class AoNiWangHouEntryTests(unittest.TestCase):
    """真实条目：傲睨王侯破绽叠满后的受伤增加带 rate_floor 0.15。"""

    def test_real_entry_has_rate_floor(self) -> None:
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
        entry = raw["skill_library"]["ao_ni_wang_hou"]
        found: list[dict] = []

        def walk(node) -> None:
            if isinstance(node, dict):
                if node.get("state_id") == "arena_incoming_up":
                    found.append(node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(entry)
        self.assertEqual(len(found), 1, "受伤增加只写一处")
        self.assertEqual(found[0]["rate_floor"], 0.15)
        self.assertEqual(found[0]["rate_cap"], 0.33)


if __name__ == "__main__":
    unittest.main()

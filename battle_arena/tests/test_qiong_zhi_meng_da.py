# -*- coding:utf-8 -*-
"""穷追猛打（v4.63，2026-11-29 用户口径）与 repeat 概率衰减机制。

- 主动 50%：对随机敌军单体 100% 兵刃攻击（必发）；
- 80% 概率（受速度影响 a1300/b1300/c1）额外发动一次，每额外发动一次后
  额外发动概率**减 25 个百分点**（减法：80→55→30→5）；
- 速度倍率**只在首次额外判定时计算一次**（用户确认），后续判定用该值
  衰减，不重算属性倍率；
- 每次攻击独立随机选目标；数据 `min=max=4`（次数由衰减自然截断）。

断言全部基于事件历史与"记录掷骰概率"探针（不依赖随机结果）。
"""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "qiong_zhi_meng_da"
DESCRIPTION = (
    "对随机敌军单体发动100%兵刃攻击。有80%概率（受速度影响）额外发动一次，"
    "每额外发动一次后额外发动概率降低25%。"
)


def _general(name, skills=(), pos="COMMANDER", speed=300):
    return {
        "name": name, "position": pos, "troops": 100000, "attack": 100,
        "defense": 100, "speed": speed, "intelligence": 100,
        "carried_skills": list(skills), "troop_type": "SPEAR",
        "aptitudes": {"SPEAR": "S"},
    }


def _variant(*, activation=1.0, speed=300, iteration=0.8, decay=0.25,
             scaling=None, inner=None, min_times=4, max_times=4):
    """穷追猛打的确定性内联变体。"""
    actions = inner or [
        {"type": "damage", "damage_type": "WEAPON", "coefficient": 1.0,
         "target": "SINGLE_RANDOM_ENEMY"}
    ]
    repeat = {"type": "repeat", "min": min_times, "max": max_times,
              "iteration_chance": iteration, "actions": actions}
    if decay is not None:
        repeat["iteration_chance_decay"] = decay
    if scaling is not None:
        repeat["iteration_chance_scaling"] = scaling
    return {
        "id": "qzmd", "name": "穷追猛打", "type": "ACTIVE",
        "activation_chance": activation, "target": "SINGLE_RANDOM_ENEMY",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
        "actions": [repeat],
    }


def _run(library, *, seed=1, speed=300):
    config = parse_config({
        "max_rounds": 1, "seed": seed, "skill_library": library,
        "teams": [
            {"generals": [
                _general("甲", [sid for sid in library if sid != "dummy"]
                         or ["dummy"], speed=speed),
                _general("乙", [], pos="DEPUTY_1", speed=200),
            ]},
            {"generals": [_general("丙", speed=10)]},
        ],
    })
    return build_battle(config, seed=seed)


def _first_chance(battle, *, iteration=0.8):
    """首判概率（构建流程会调整面板属性，期望值必须按战斗内实测速度）。"""
    from battle_arena.chance import unit_chance
    from battle_arena.config import AttributeScaling

    return unit_chance(
        battle.context,
        battle.context.units["A1"],
        iteration,
        AttributeScaling(attribute="SPEED", a=1300, b=1300, c=1),
    )


def _record_chances(battle, *, force=None):
    """包装随机源：记录每次 chance() 的概率；force(call_count)->bool 可强制结果。"""
    values = []
    random = battle.context.random
    original = random.chance
    state = {"count": 0}

    def chance(probability):
        values.append(float(probability))
        if force is None:
            return original(probability)
        state["count"] += 1
        return force(state["count"])

    random.chance = chance
    return values


def _damage_events(battle, skill_id="qzmd"):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name == "DAMAGE_DEALT"
        and (e.payload or {}).get("source_skill_id") == skill_id
    ]


SPEED_SCALING = {"attribute": "SPEED", "a": 1300, "b": 1300, "c": 1}


class DecaySequenceTests(unittest.TestCase):
    def test_sequence_and_compute_once(self) -> None:
        # 内部动作带"提升自身速度"：若实现错误地每轮重算倍率，第 2 轮起
        # 概率会跳变——断言整条序列只由首判的 p1 递减得出。
        inner = [
            {"type": "damage", "damage_type": "WEAPON", "coefficient": 1.0,
             "target": "SINGLE_RANDOM_ENEMY"},
            {"type": "attribute", "target": "SELF", "attribute": "speed",
             "amount": 500, "duration": 1},
        ]
        battle = _run({"qzmd": _variant(scaling=SPEED_SCALING, inner=inner)},
                      speed=100)
        values = _record_chances(battle, force=lambda count: True)
        p1 = _first_chance(battle)
        battle.run()
        expected = [p1, p1 - 0.25, p1 - 0.50, p1 - 0.75]
        self.assertLess(p1, 1.0, "选低速武将保证 p1 < 1（否则序列无区分度）")
        self.assertEqual(len(values), 4, values)
        for got, want in zip(values, expected):
            self.assertAlmostEqual(got, want, places=9, msg=values)
        self.assertEqual(len(_damage_events(battle)), 5, "首击 + 4 次额外")

    def test_full_chance_lands_all_four(self) -> None:
        battle = _run({"qzmd": _variant(iteration=1.0, decay=0.25)})
        _record_chances(battle, force=lambda count: True)
        battle.run()
        self.assertEqual(len(_damage_events(battle)), 5)

    def test_fail_stops_chain(self) -> None:
        # 第一次额外判定成功、第二次失败 → 共 2 次伤害、2 次判定。
        battle = _run({"qzmd": _variant(iteration=0.8, decay=0.25)})
        values = _record_chances(battle, force=lambda count: count <= 1)
        battle.run()
        self.assertEqual(len(values), 2, values)
        self.assertEqual(len(_damage_events(battle)), 2)

    def test_zero_chance_stops_without_roll(self) -> None:
        # 衰减到 0 后不再掷骰：iteration 0.2 成功一次后 running=0（截断），
        # 第二轮直接终止（只记录 1 次判定）。
        battle = _run({"qzmd": _variant(iteration=0.2, decay=0.25)})
        values = _record_chances(battle, force=lambda count: True)
        battle.run()
        self.assertEqual(values, [0.2])
        self.assertEqual(len(_damage_events(battle)), 2)

    def test_no_decay_keeps_per_round_semantics(self) -> None:
        # 未声明 decay：保持每轮按实时属性现算（七进七出零回归）。
        inner = [
            {"type": "damage", "damage_type": "WEAPON", "coefficient": 1.0,
             "target": "SINGLE_RANDOM_ENEMY"},
            {"type": "attribute", "target": "SELF", "attribute": "speed",
             "amount": 500, "duration": 1},
        ]
        battle = _run({"qzmd": _variant(decay=None, scaling=SPEED_SCALING,
                                        inner=inner, min_times=3, max_times=3)},
                      speed=100)
        values = _record_chances(battle, force=lambda count: True)
        battle.run()
        from battle_arena.scaling import unit_attribute_value

        live_first = unit_attribute_value(battle.context,
                                          battle.context.units["A1"], "SPEED")
        self.assertEqual(len(values), 3, values)
        # 每轮现算：第 1 轮用初始速度；内部动作 +500 速度后，第 2/3 轮倍率
        # 变大（0.8 × (live+500+1300)/1300 > 1 → 封顶 1.0）。
        first = min(1.0, 0.8 * (live_first + 1300) / 1300)
        self.assertAlmostEqual(values[0], first, places=9)
        self.assertAlmostEqual(values[1], 1.0, places=9)
        self.assertAlmostEqual(values[2], 1.0, places=9)


class RealDataTests(unittest.TestCase):
    def _real_skill(self) -> dict:
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )
        skill = raw["skill_library"][SKILL_ID]
        skill["id"] = SKILL_ID
        return skill

    def test_data_entry_shape(self) -> None:
        skill = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"][SKILL_ID]
        self.assertEqual(skill["type"], "ACTIVE")
        self.assertEqual(skill["activation_chance"], 0.5)
        self.assertEqual(skill["target"], "SINGLE_RANDOM_ENEMY")
        self.assertEqual(skill["damage"], {"type": "WEAPON", "coefficient": 1.0})
        (repeat,) = skill["actions"]
        self.assertEqual(repeat["type"], "repeat")
        self.assertEqual((repeat["min"], repeat["max"]), (4, 4))
        self.assertEqual(repeat["iteration_chance"], 0.8)
        self.assertEqual(repeat["iteration_chance_scaling"],
                         {"attribute": "SPEED", "a": 1300, "b": 1300, "c": 1})
        self.assertEqual(repeat["iteration_chance_decay"], 0.25)
        # v5.26 notes 清理：写法说明类 influence_notes 删除（规范=只留
        # 未实现/待确认记录；本条目无未实现部分）。
        self.assertNotIn("influence_notes", skill)

    def test_skill_config_description_matches_user_text(self) -> None:
        config = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"][SKILL_ID]
        self.assertEqual(config["description"], DESCRIPTION)
        self.assertEqual(config["tags"]["effect"], ["伤害"])
        self.assertEqual(config["tags"]["damage_type"], ["兵刃"])

    def test_real_entry_parses(self) -> None:
        library = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]
        parse_config({
            "max_rounds": 1,
            "skill_library": library,
            "teams": [
                {"generals": [_general("甲", [SKILL_ID])]},
                {"generals": [_general("乙", speed=10)]},
            ],
        })

    def test_real_battle_smoke(self) -> None:
        # 发动率 50%：10 个种子中至少一半场次打出该战法伤害；伤害均落在敌军。
        library = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]
        fired = 0
        for seed in range(1, 11):
            config = parse_config({
                "max_rounds": 3, "seed": seed,
                "skill_library": library,
                "teams": [
                    {"generals": [_general("甲", [SKILL_ID], speed=300)]},
                    {"generals": [_general("丙", speed=10)]},
                ],
            })
            battle = build_battle(config, seed=seed)
            battle.run()
            events = _damage_events(battle, SKILL_ID)
            if events:
                fired += 1
                for e in events:
                    self.assertEqual(e.actor_id, "A1")
                    self.assertEqual(e.target_id, "B1")
        self.assertGreaterEqual(fired, 3)


class ParseValidationTests(unittest.TestCase):
    def test_decay_requires_iteration_chance(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            parse_config({
                "max_rounds": 1,
                "skill_library": {"bad": {
                    "id": "bad", "name": "bad", "type": "PASSIVE",
                    "target": "SELF",
                    "triggers": [{"event": "ROUND_START", "chance": 1.0,
                                  "actions": [{"type": "repeat", "min": 1,
                                               "max": 1,
                                               "iteration_chance_decay": 0.25,
                                               "actions": []}]}],
                }},
                "teams": [
                    {"generals": [_general("甲", skills=["bad"])]},
                    {"generals": [_general("乙", speed=10)]},
                ],
            })
        self.assertIn("iteration_chance", str(ctx.exception))

    def test_decay_without_scaling_ok(self) -> None:
        battle = _run({"qzmd": _variant(iteration=1.0, decay=0.25)})
        values = _record_chances(battle, force=lambda count: True)
        battle.run()
        self.assertEqual(values, [1.0, 0.75, 0.5, 0.25])


if __name__ == "__main__":
    unittest.main()

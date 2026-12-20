# -*- coding:utf-8 -*-
"""增减伤按伤害来源（战法类型）过滤（2026-12-20，奇兵间道口径）。

- ``ArenaModifierParams`` 新增 ``skill_types``：非空时只对指定战法类型
  （ACTIVE / ASSAULT / PASSIVE / COMMAND / TROOP / FORMATION）战法造成的
  伤害生效——按来源战法 runtime 的 ``skill_type`` 匹配；普攻 / 持续伤害
  （DOT）等非战法伤害不匹配任何非空集合（普攻限定仍走
  ``requirement: "normal_attack"``，回归守护）；
- 数据（用户裁决）：奇兵间道 ``arena_outgoing_up`` 由 ``damage_type:
  "STRATEGY"`` 改为 ``skill_types: ["ACTIVE"]``（真实口径：主动战法伤害
  提高 30%）；功不唐捐在 ``requirement: inherit_skill`` 基础上补
  ``skill_types: ["ACTIVE"]``（自带槽非主动战法不加成）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config, parse_state_spec
from battle_arena.data_store import load_data_libraries
from battle_arena.damage_rules import ArenaModifierParams
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]

BOOST_SKILL = {
    "id": "type_boost_probe", "name": "类型增伤探针", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{
        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
        "actions": [{"type": "state", "state_id": "arena_outgoing_up",
                     "rate": 0.5, "skill_types": ["ACTIVE"], "target": "SELF",
                     "duration": 99, "removable": False}],
    }],
}
NORMAL_ATTACK_BOOST_SKILL = {
    "id": "normal_boost_probe", "name": "普攻增伤探针", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{
        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
        "actions": [{"type": "state", "state_id": "arena_outgoing_up",
                     "rate": 0.5, "requirement": "normal_attack",
                     "target": "SELF", "duration": 99, "removable": False}],
    }],
}
ACTIVE_PROBE = {
    "id": "type_active_probe", "name": "主动探针", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
    "damage": {"type": "WEAPON", "coefficient": 1.0},
}
ASSAULT_PROBE = {
    "id": "type_assault_probe", "name": "突击探针", "type": "ASSAULT",
    "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
    "damage": {"type": "STRATEGY", "coefficient": 1.0},
}
PASSIVE_PROBE = {
    "id": "type_passive_probe", "name": "被动探针", "type": "PASSIVE",
    "target": "SELF",
    "triggers": [{
        "event": "ACTION_START_SKILLS", "chance": 1.0,
        "actions": [{"type": "damage", "damage_type": "STRATEGY",
                     "coefficient": 0.5}],
    }],
}


def _general(name, *, speed=100, **extra):
    general = {
        "name": name, "position": "COMMANDER", "troops": 50000,
        "attack": 100, "defense": 100, "speed": speed, "intelligence": 100,
    }
    general.update(extra)
    return general


def _run(*, boost_skill=None, carried=(), inherent=None, enemy=None,
         max_rounds=2, seed=5):
    """甲（先手，可带增伤状态与探针战法） vs 乙。返回 DAMAGE_DEALT 序列。"""
    holder = _general(
        "甲", speed=300, inherent_skill=boost_skill if boost_skill else inherent,
        carried_skills=list(carried),
    )
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": {
            BOOST_SKILL["id"]: BOOST_SKILL,
            NORMAL_ATTACK_BOOST_SKILL["id"]: NORMAL_ATTACK_BOOST_SKILL,
            ACTIVE_PROBE["id"]: ACTIVE_PROBE,
            ASSAULT_PROBE["id"]: ASSAULT_PROBE,
            PASSIVE_PROBE["id"]: PASSIVE_PROBE,
        },
        "teams": [{"generals": [holder]},
                  {"generals": [enemy or _general("乙", speed=50)]}],
    })
    battle = build_battle(config, seed=seed)
    damages = []
    battle.context.event_bus.subscribe(
        EventType.DAMAGE_DEALT,
        lambda event: damages.append((
            event.actor_id,
            (event.payload or {}).get("source_type"),
            (event.payload or {}).get("source_skill_id"),
            int(event.payload.get("damage") or 0),
        )),
    )
    battle.run()
    return damages


def _rows(damages, actor_id, source_type, skill_id=None):
    return [row[3] for row in damages
            if row[0] == actor_id and row[1] == source_type
            and (skill_id is None or row[2] == skill_id)]


class SkillTypesFilterTests(unittest.TestCase):
    """skill_types 非空 → 只放大对应类型战法的伤害（主动），其余一律不动。"""

    def test_active_skill_damage_is_boosted(self) -> None:
        base = _run(carried=[ACTIVE_PROBE["id"]])
        boosted = _run(boost_skill=BOOST_SKILL["id"],
                       carried=[ACTIVE_PROBE["id"]])
        base_rows = _rows(base, "A1", "SKILL", ACTIVE_PROBE["id"])
        boosted_rows = _rows(boosted, "A1", "SKILL", ACTIVE_PROBE["id"])
        self.assertTrue(base_rows)
        self.assertEqual(len(boosted_rows), len(base_rows))
        # 兵刃型主动战法也吃到增伤（过滤按战法类型，与 damage_type 无关）。
        # 浮动抖动按伤害量比例抽取，放大后抖动不同 → 用比例邻域断言。
        for before, after in zip(base_rows, boosted_rows):
            self.assertAlmostEqual(after, before * 1.5, delta=before * 0.11 + 1,
                                   msg=f"{before} → {after} 应 ≈ ×1.5")

    def test_assault_passive_and_normal_attack_are_not_boosted(self) -> None:
        # 突击（谋略伤害）不吃：过滤按战法类型而不是伤害性质。
        base = _run(carried=[ASSAULT_PROBE["id"]])
        boosted = _run(boost_skill=BOOST_SKILL["id"],
                       carried=[ASSAULT_PROBE["id"]])
        self.assertTrue(_rows(base, "A1", "SKILL", ASSAULT_PROBE["id"]))
        self.assertEqual(boosted, base, "突击战法伤害不应被放大")
        # 被动战法伤害不吃。
        base = _run(carried=[PASSIVE_PROBE["id"]])
        boosted = _run(boost_skill=BOOST_SKILL["id"],
                       carried=[PASSIVE_PROBE["id"]])
        self.assertTrue(_rows(base, "A1", "SKILL", PASSIVE_PROBE["id"]))
        self.assertEqual(boosted, base, "被动战法伤害不应被放大")
        # 普攻不吃（DOT 同理：无来源战法 / 非战法伤害不匹配任何集合）。
        base = _run()
        boosted = _run(boost_skill=BOOST_SKILL["id"])
        self.assertTrue(_rows(base, "A1", "NORMAL_ATTACK"))
        self.assertEqual(boosted, base, "普攻伤害不应被放大")


class NormalAttackRequirementRegressionTests(unittest.TestCase):
    """普攻限定仍走 requirement=normal_attack（既有行为回归）。"""

    def test_normal_attack_requirement_still_targets_normal_attacks(self) -> None:
        base = _run(carried=[ACTIVE_PROBE["id"]])
        boosted = _run(boost_skill=NORMAL_ATTACK_BOOST_SKILL["id"],
                       carried=[ACTIVE_PROBE["id"]])
        base_normal = _rows(base, "A1", "NORMAL_ATTACK")
        boosted_normal = _rows(boosted, "A1", "NORMAL_ATTACK")
        self.assertTrue(base_normal)
        for before, after in zip(base_normal, boosted_normal):
            # 浮动抖动按伤害量比例抽取 → 比例邻域断言。
            self.assertAlmostEqual(after, before * 1.5,
                                   delta=before * 0.11 + 1)
        # 主动战法伤害不受普攻限定状态影响。
        self.assertEqual(
            _rows(boosted, "A1", "SKILL", ACTIVE_PROBE["id"]),
            _rows(base, "A1", "SKILL", ACTIVE_PROBE["id"]),
            "主动战法伤害不属于普攻，不应被放大",
        )


class ArenaModifierParamsUnitTests(unittest.TestCase):
    """参数对象：取值合法性与归一化。"""

    def test_skill_types_normalized_to_upper_names(self) -> None:
        params = ArenaModifierParams(0.3, skill_types=("active", "ACTIVE"))
        self.assertEqual(params.skill_types, ("ACTIVE",))

    def test_unknown_skill_type_rejected(self) -> None:
        with self.assertRaises(ValueError):
            ArenaModifierParams(0.3, skill_types=("STRATEGY",))
        with self.assertRaises(ValueError):
            ArenaModifierParams(0.3, skill_types=("COMMANDER",))


class ConfigParseTests(unittest.TestCase):
    """state 动作 skill_types（复数）解析与守卫。"""

    @staticmethod
    def _spec(**extra):
        action = {"type": "state", "state_id": "arena_outgoing_up",
                  "rate": 0.3, "target": "SELF"}
        action.update(extra)
        return parse_state_spec(action, "$.probe")

    def test_parse_and_normalize(self) -> None:
        spec = self._spec(skill_types=["active"])
        self.assertEqual(spec.skill_types, ("ACTIVE",))
        spec = self._spec(skill_types=["ACTIVE", "ASSAULT"])
        self.assertEqual(spec.skill_types, ("ACTIVE", "ASSAULT"))
        self.assertEqual(self._spec().skill_types, (), "缺省 = 不限")

    def test_errors(self) -> None:
        def message(**extra):
            with self.assertRaises(ConfigError) as caught:
                self._spec(**extra)
            return str(caught.exception)

        self.assertIn("必须是战法类型数组", message(skill_types="ACTIVE"))
        self.assertIn("不能为空列表", message(skill_types=[]))
        self.assertIn(
            "ACTIVE / ASSAULT / PASSIVE / COMMAND / TROOP / FORMATION",
            message(skill_types=["COMMANDER"]),
        )
        self.assertIn(
            "只有 arena_* 增减伤状态支持 skill_types",
            message(skill_types=["ACTIVE"], state_id="rout"),
        )

    def test_singular_skill_type_key_unaffected(self) -> None:
        # 单数 skill_type 仍是 arena_activation_* 专用（发动率过滤），两者不冲突。
        spec = parse_state_spec(
            {"type": "state", "state_id": "arena_activation_up", "rate": 0.06,
             "skill_type": "ACTIVE", "target": "SELF"}, "$.probe")
        self.assertEqual(spec.skill_type, "ACTIVE")
        self.assertEqual(spec.skill_types, ())
        with self.assertRaisesRegex(ConfigError, "arena_activation"):
            self._spec(skill_type="ACTIVE")


class QiBingJianDaoTests(unittest.TestCase):
    """奇兵间道：skill_types: ["ACTIVE"] + 真实库战斗冒烟。"""

    def test_data_shape(self) -> None:
        entry = load_data_libraries().skills["qi_bing_jian_dao"]
        state = entry["apply_states"][0]
        # 2026-12-20 用户裁决：damage_type=STRATEGY 近似改为真实口径。
        self.assertEqual(state["skill_types"], ["ACTIVE"])
        self.assertNotIn("damage_type", state)
        self.assertEqual(state["rate"], 0.3)
        self.assertEqual(
            state["rate_scaling"],
            {"attribute": "ATTACK", "a": 1800, "b": 1800, "c": 1},
        )
        self.assertEqual(state["duration"], 4)
        self.assertFalse(state["removable"])
        config = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            config["skills"]["qi_bing_jian_dao"]["tags"]["damage_type"], [],
        )

    def test_real_battle_active_boosted_normal_not(self) -> None:
        skill = json.loads(json.dumps(
            load_data_libraries().skills["qi_bing_jian_dao"]))
        skill["id"] = "qi_bing_jian_dao"
        holder = _general("姜维探针", speed=300, attack=100,
                          inherent_skill=skill,
                          carried_skills=[ACTIVE_PROBE["id"]])
        config = parse_config({
            "max_rounds": 1, "seed": 5,
            "skill_library": {
                "qi_bing_jian_dao": skill,
                ACTIVE_PROBE["id"]: ACTIVE_PROBE,
            },
            "teams": [{"generals": [holder]},
                      {"generals": [_general("乙", speed=50)]}],
        })
        battle = build_battle(config, seed=5)
        rows = []
        applied = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: rows.append((
                event.actor_id,
                (event.payload or {}).get("source_type"),
                (event.payload or {}).get("source_skill_id"),
                int(event.payload.get("damage") or 0),
            )),
        )
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda event: applied.append(event.payload)
            if (event.payload or {}).get("state_id") == "arena_outgoing_up"
            else None,
        )
        battle.run()
        # 战前施加：冻结参数带 skill_types，幅度受武力影响。
        self.assertEqual(len(applied), 1)
        self.assertEqual((applied[0].get("runtime_params") or {}).get("skill_types"),
                         ("ACTIVE",))
        expected_rate = 0.3 * (100 + 1800) / 1800
        self.assertAlmostEqual(
            float((applied[0].get("runtime_params") or {}).get("rate")),
            expected_rate, places=9,
        )
        base = _run(carried=[ACTIVE_PROBE["id"]], max_rounds=1)
        boosted = [row for row in rows
                   if row[0] == "A1" and row[2] == ACTIVE_PROBE["id"]]
        base_rows = _rows(base, "A1", "SKILL", ACTIVE_PROBE["id"])
        self.assertTrue(boosted and base_rows)
        # 主动战法伤害 ≈ ×(1 + 31.67%)；浮动抖动按伤害量比例抽取 → 邻域断言。
        for before, after in zip(base_rows, [row[3] for row in boosted]):
            self.assertAlmostEqual(
                after, before * (1 + expected_rate),
                delta=before * (1 + expected_rate) * 0.1 + 1,
                msg=f"{before} → {after} 应 ≈ ×{1 + expected_rate:.4f}",
            )
        # 普攻不吃（对照伤害完全一致）。
        self.assertEqual(
            _rows(rows, "A1", "NORMAL_ATTACK"),
            _rows(base, "A1", "NORMAL_ATTACK"),
        )


class GongBuTangJuanTests(unittest.TestCase):
    """功不唐捐：inherit_skill + skill_types=["ACTIVE"]（形状断言）。"""

    def test_data_shape(self) -> None:
        skill = load_data_libraries().skills["gong_bu_tang_juan"]
        boost, lifesteal = skill["triggers"][0]["actions"]
        self.assertEqual(boost["state_id"], "arena_outgoing_up")
        self.assertEqual(boost["rate"], 0.2)
        self.assertEqual(boost["requirement"], "inherit_skill")
        # 2026-12-20 用户裁决：自带槽非主动战法不加成。
        self.assertEqual(boost["skill_types"], ["ACTIVE"])
        self.assertEqual(boost["duration"], 99)
        self.assertFalse(boost["removable"])
        self.assertEqual(lifesteal["state_id"], "strategy_lifesteal")

    def test_parses_with_both_filters_frozen(self) -> None:
        skill = load_data_libraries().skills["gong_bu_tang_juan"]
        spec = parse_state_spec(skill["triggers"][0]["actions"][0], "$.gongbu")
        self.assertEqual(spec.requirement, "inherit_skill")
        self.assertEqual(spec.skill_types, ("ACTIVE",))

    def test_applied_state_carries_frozen_params(self) -> None:
        skill = json.loads(json.dumps(
            load_data_libraries().skills["gong_bu_tang_juan"]))
        skill["id"] = "gong_bu_tang_juan"
        config = parse_config({
            "max_rounds": 1, "seed": 5,
            "skill_library": {"gong_bu_tang_juan": skill},
            "special_states": load_data_libraries().special_states,
            "teams": [{"generals": [_general("甲", speed=300,
                                             carried_skills=["gong_bu_tang_juan"])]},
                      {"generals": [_general("乙", speed=50)]}],
        })
        battle = build_battle(config, seed=5)
        payloads = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda event: payloads.append(event.payload)
            if (event.payload or {}).get("state_id") == "arena_outgoing_up"
            else None,
        )
        battle.run()
        self.assertEqual(len(payloads), 1)
        params = payloads[0].get("runtime_params") or {}
        self.assertEqual(params.get("requirement"), "inherit_skill")
        self.assertEqual(params.get("skill_types"), ("ACTIVE",))


if __name__ == "__main__":
    unittest.main()

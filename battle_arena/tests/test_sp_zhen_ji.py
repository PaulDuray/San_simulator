# -*- coding:utf-8 -*-
"""SP甄姬 / 文昭济民（v4.70，2026-11-30 用户口径）。

战法描述：“战斗中，自身全属性和友军最高属性提升（提升值相当于自身魅力的
16%），且每回合结束有50%概率（受魅力影响）治疗我军群体（2-3人）（治疗率
60%，受魅力和已损失兵力影响）。”

- 战前：自身四维各 +魅力×16%；每名友军（不含自己）只提升其当时四维里最高的
  一项（`attribute: "highest"`，并列取武力→统率→速度→智力顺序第一项）；
- 回合结束：概率 = 50% × (魅力 + 300) / 400；随机 2-3 名我军；
- 治疗率加成（60% + 0.0002 × 被治疗者已损失兵力，封顶 +120%）的精确断言在
  `test_coefficient_bonus_meters.py`；这里用内联武将固定魅力与友军属性，
  战法定义读真实库条目。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.web_data import load_catalog
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "wen_zhao_ji_min"
CHARISMA = 224.3                      # SP甄姬 50 级面板魅力（94.0 + 2.66 × 49）
EXPECTED_DELTA = CHARISMA * 0.16     # 35.888
EXPECTED_CHANCE = 0.5 * (CHARISMA + 300) / 400   # 0.655375
COMBAT_ORDER = ("attack", "defense", "speed", "intelligence")


def _library():
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    return raw["skill_library"], raw.get("special_states")


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


def _build(team_a, team_b, *, max_rounds=2, seed=5):
    library, special_states = _library()
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": library, "special_states": special_states,
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _force_skill_chance(battle):
    """只接管文昭济民的回合结束判定（强制成功）并记录全部概率值。"""

    chances = []
    random = battle.context.random
    original = random.chance

    def forced(probability):
        value = float(probability)
        chances.append(value)
        if abs(value - EXPECTED_CHANCE) < 1e-9:
            return True
        return original(probability)

    random.chance = forced
    return chances


class SpZhenJiDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_catalog(force=True)
        cls.entry = _library()[0][SKILL_ID]

    def test_general_owns_skill_in_catalog(self) -> None:
        general = self.catalog.generals_by_uid["sp_zhen_ji"]
        self.assertEqual(general["inherent_skill_id"], SKILL_ID)
        self.assertEqual(general["inherent_skill_name"], "文昭济民")
        configs = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"]
        self.assertEqual(
            configs[SKILL_ID]["description"],
            "战斗中，自身全属性和友军最高属性提升（提升值相当于自身魅力的16%），"
            "且每回合结束有50%概率（受魅力影响）治疗我军群体（2-3人）"
            "（治疗率60%，受魅力和已损失兵力影响）。",
        )

    def test_real_entry_shape(self) -> None:
        entry = self.entry
        self.assertEqual(entry["name"], "文昭济民")
        self.assertEqual(entry["type"], "COMMAND")
        pre_battle, round_end = entry["triggers"]
        self.assertEqual(pre_battle["event"], "PRE_BATTLE_SKILL")
        self.assertEqual(pre_battle["chance"], 1.0)
        charisma_16 = {"attribute": "CHARISMA", "a": 0, "b": 6.25, "c": 1}
        self.assertEqual(pre_battle["actions"], [
            {"type": "attribute", "target": "SELF", "attribute": "combat",
             "mode": "flat", "amount": 1, "scaling": charisma_16,
             "duration": 99, "removable": True},
            {"type": "attribute", "target": "FIXED_ALL_ALLIES", "attribute": "highest",
             "mode": "flat", "amount": 1, "scaling": charisma_16,
             "duration": 99, "removable": True},
        ])
        self.assertEqual(round_end["event"], "ROUND_END")
        self.assertEqual(round_end["chance"], 0.5)
        self.assertEqual(round_end["chance_scaling"],
                         {"attribute": "CHARISMA", "a": 300, "b": 400, "c": 1})
        self.assertEqual(round_end["actions"], [{
            "type": "group", "target": "CHOOSE_N_RANDOM_TEAM", "target_count": [2, 3],
            "actions": [{
                "type": "recovery", "attribute": "CHARISMA", "source_troops": "CASTER",
                "heal_coefficient": 0.6,
                # 损兵加成数值以数据为准（用户会在网页端调参）：
                # 2026-11-30 给定 0.0002/1.2，后调整为 0.00013/1.0。
                "coefficient_bonus": {"meter": "troops_lost", "scope": "TARGET",
                                      "per_unit": 0.00013, "cap": 1.0},
            }],
        }])


class WenZhaoJiMinBattleTests(unittest.TestCase):
    def _build_with_probes(self, allies, *, max_rounds=2):
        zhen_ji = _general("甄姬", attack=7.9, intelligence=156.3, defense=106.0,
                           speed=61.1, charisma=CHARISMA, inherent_skill=SKILL_ID)
        battle = _build([zhen_ji, *allies],
                        [_general("敌", attack=400, speed=300)], max_rounds=max_rounds)
        names = {u.unit_id: u.name for u in battle.context.units.values()}
        changes = []      # (目标名, 属性, 增量)
        heals = []        # (回合, 目标名)

        def on_applied(event) -> None:
            payload = event.payload or {}
            if (payload.get("source_skill_id") != SKILL_ID
                    or payload.get("state_id") != "runtime_attribute_bonus"):
                return
            for change in (payload.get("attribute_changes") or {}).get("changes") or []:
                changes.append((names[event.target_id], change.get("attribute"),
                                float(change.get("delta") or 0)))

        def on_healed(event) -> None:
            if (event.payload or {}).get("source_skill_id") == SKILL_ID:
                heals.append((event.round_no, names[event.target_id]))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_healed)
        return battle, changes, heals

    def _attribute_changes_by_target(self, changes):
        by_target = {}
        for target, attribute, delta in changes:
            by_target.setdefault(target, {})[attribute] = delta
        return by_target

    def test_pre_battle_self_four_attributes_and_allies_highest(self) -> None:
        allies = [
            _general("乙", "DEPUTY_1", attack=150, intelligence=120),   # 武力最高
            _general("丙", "DEPUTY_2", attack=100, intelligence=210),   # 智力最高
        ]
        battle, changes, _heals = self._build_with_probes(allies, max_rounds=1)
        battle.run()      # 战前阶段（指挥战法）在 run() 内执行
        by_target = self._attribute_changes_by_target(changes)
        self.assertEqual(set(by_target), {"甄姬", "乙", "丙"}, "自身与友军，不含敌方")
        self.assertEqual(set(by_target["甄姬"]), set(COMBAT_ORDER), "自身四维")
        for delta in by_target["甄姬"].values():
            self.assertAlmostEqual(delta, EXPECTED_DELTA, delta=0.05)   # 属性状态增量保留一位小数
        self.assertEqual(list(by_target["乙"]), ["attack"], "友军只提升其最高的一项（武力）")
        self.assertEqual(list(by_target["丙"]), ["intelligence"], "友军只提升其最高的一项（智力）")
        self.assertAlmostEqual(by_target["乙"]["attack"], EXPECTED_DELTA, delta=0.05)
        self.assertAlmostEqual(by_target["丙"]["intelligence"], EXPECTED_DELTA, delta=0.05)

    def test_pre_battle_tie_takes_combat_order_first(self) -> None:
        battle, changes, _heals = self._build_with_probes([
            _general("乙", "DEPUTY_1", attack=180, intelligence=180),   # 并列 → 武力
            _general("丙", "DEPUTY_2", defense=190),
        ], max_rounds=1)
        battle.run()
        by_target = self._attribute_changes_by_target(changes)
        self.assertEqual(list(by_target["乙"]), ["attack"])
        self.assertEqual(list(by_target["丙"]), ["defense"])

    def test_round_end_chance_and_team_targets(self) -> None:
        battle, _changes, heals = self._build_with_probes([
            _general("乙", "DEPUTY_1", attack=150),
            _general("丙", "DEPUTY_2", intelligence=210),
        ])
        chances = _force_skill_chance(battle)
        battle.run()
        self.assertEqual(chances.count(EXPECTED_CHANCE), 2,
                         "两个回合各判定一次，概率 = 50% × (魅力+300)/400")
        self.assertTrue(heals, "判定成功后应有治疗落地（敌方先手制造伤兵）")
        team = {"甄姬", "乙", "丙"}
        self.assertTrue({target for _r, target in heals} <= team, "只治疗我军")
        per_round = {}
        for round_no, target in heals:
            per_round.setdefault(round_no, set()).add(target)
        for targets in per_round.values():
            # 没有伤兵的我军不产生治疗事件，实际落地人数可能少于抽取人数。
            self.assertLessEqual(len(targets), 3, "群体 2-3 人")


class HighestKeywordValidationTests(unittest.TestCase):
    def test_highest_only_allowed_as_whole_value_of_attribute_action(self) -> None:
        for skill in (
            {"id": "bad_steal", "name": "坏例", "type": "PASSIVE", "target": "SELF",
             "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                 {"type": "steal", "target": "SINGLE_RANDOM_ENEMY",
                  "attributes": ["highest"], "amount": 1, "duration": 1}]}]},
            {"id": "bad_array", "name": "坏例", "type": "PASSIVE", "target": "SELF",
             "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                 {"type": "attribute", "target": "SELF",
                  "attribute": ["attack", "highest"],
                  "mode": "flat", "amount": 1, "duration": 1}]}]},
        ):
            with self.subTest(skill=skill["id"]):
                with self.assertRaises(ConfigError):
                    _build([_general("甲", carried_skills=[skill])], [_general("乙")])


if __name__ == "__main__":
    unittest.main()

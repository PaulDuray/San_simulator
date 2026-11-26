# -*- coding:utf-8 -*-
"""四战法缺口补齐回归（v4.34）。

- 燕人咆哮：缴械**或**计穷 → 统率只降 50（conditions+any 简单形式）；
- 镇扼防拒：休整/援护目标优先除自己之外的副将（无副将回退随机我军单体）；
- 十面埋伏：后续谋略伤害改打"有负面状态的敌军"（has_debuff 条件）；
- 奇兵间道：发动准备战法时 prepare_hasten 判定成功 → 准备减 1 回合
  （立即结算，非状态、战法级字段）。
"""

from __future__ import annotations

import copy
import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.data_store import load_data_libraries


def _general(name: str, **extra) -> dict:
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 100000,
        "attack": 100,
        "defense": 100,
        "speed": 200,
        "intelligence": 100,
    }
    general.update(extra)
    return general


def _run_battle(*, max_rounds: int, team_a: list[dict], team_b: list[dict],
                skill_library: dict, seed: int = 1):
    config = parse_config(
        {
            "max_rounds": max_rounds,
            "skill_library": skill_library,
            "teams": [{"generals": team_a}, {"generals": team_b}],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _unit_id(battle, name: str) -> str:
    for unit_id, unit in battle.context.units.items():
        if getattr(unit, "name", None) == name:
            return unit_id
    raise AssertionError(f"unit not found: {name}")


def _state_events(battle, state_id: str, round_no: int | None = None):
    events = []
    for event in battle.context.event_bus.history:
        if event.event_type.name != "STATE_APPLIED":
            continue
        if event.payload.get("state_id") != state_id:
            continue
        if round_no is not None and event.round_no != round_no:
            continue
        events.append(event)
    return events


def _real_skill(skill_id: str) -> dict:
    return copy.deepcopy(load_data_libraries().skills[skill_id])


class YanRenPaoXiaoTests(unittest.TestCase):
    """缴械或计穷 → 统率只降 50 一次。"""

    YAN_REN = "yan_ren_pao_xiao"
    ATTR_STATE = "runtime_attribute_bonus"

    def _defense_down_events(self, battle, target_id: str, round_no: int):
        events = []
        for event in _state_events(battle, self.ATTR_STATE, round_no):
            params = event.payload.get("runtime_params") or {}
            if (
                event.payload.get("owner_id") == target_id
                and params.get("attribute") == "defense"
                and params.get("amount") == -50
            ):
                events.append(event)
        return events

    def _enemy_with_states(self, states: list[dict]) -> dict:
        return {
            "id": "enemy_debuff_holder",
            "name": "敌军探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": item["state_id"],
                            "target": "SELF",
                            "duration": item["duration"],
                            "removable": False,
                        }
                        for item in states
                    ],
                }
            ],
        }

    def test_both_states_lower_defense_once(self) -> None:
        skill = _real_skill(self.YAN_REN)
        enemy_skill = self._enemy_with_states(
            [
                {"state_id": "disarm", "duration": 3, "removable": False},
                {"state_id": "silence", "duration": 3, "removable": False},
            ]
        )
        battle = _run_battle(
            max_rounds=2,
            team_a=[_general("甲", carried_skills=[self.YAN_REN])],
            team_b=[_general("乙", speed=50,
                            carried_skills=["enemy_debuff_holder"])],
            skill_library={self.YAN_REN: skill, "enemy_debuff_holder": enemy_skill},
        )
        target = _unit_id(battle, "乙")
        events = self._defense_down_events(battle, target, 2)
        self.assertEqual(
            len(events), 1,
            "目标同时处于缴械与计穷时统率只降低 50（一次）",
        )

    def test_silence_only_lower_defense_once(self) -> None:
        skill = _real_skill(self.YAN_REN)
        enemy_skill = self._enemy_with_states(
            [{"state_id": "silence", "duration": 3, "removable": False}]
        )
        battle = _run_battle(
            max_rounds=2,
            team_a=[_general("甲", carried_skills=[self.YAN_REN])],
            team_b=[_general("乙", speed=50,
                            carried_skills=["enemy_debuff_holder"])],
            skill_library={self.YAN_REN: skill, "enemy_debuff_holder": enemy_skill},
        )
        target = _unit_id(battle, "乙")
        events = self._defense_down_events(battle, target, 2)
        self.assertEqual(len(events), 1, "只有计穷时统率降低 50")

    def test_no_states_no_lowering(self) -> None:
        skill = _real_skill(self.YAN_REN)
        battle = _run_battle(
            max_rounds=2,
            team_a=[_general("甲", carried_skills=[self.YAN_REN])],
            team_b=[_general("乙", speed=50)],
            skill_library={self.YAN_REN: skill},
        )
        target = _unit_id(battle, "乙")
        events = self._defense_down_events(battle, target, 2)
        self.assertEqual(events, [], "无缴械/计穷时不降统率")


class ZhenEFangJuTests(unittest.TestCase):
    """休整/援护目标优先除自己之外的副将。"""

    SKILL_ID = "zhen_e_fang_ju"

    def _skill(self) -> dict:
        skill = _real_skill(self.SKILL_ID)
        trigger = skill["triggers"][0]
        trigger["chance"] = 1.0
        # 去掉占位智力缩放，保证概率确定生效。
        trigger.pop("chance_scaling", None)
        return skill

    def _guard_targets(self, battle) -> set[str]:
        return {
            e.payload["owner_id"]
            for e in _state_events(battle, "guard")
        }

    def test_prefers_deputies(self) -> None:
        # 满宠主将 + 两名副将：目标必须是副将。
        battle = _run_battle(
            max_rounds=1,
            team_a=[
                _general("满宠", carried_skills=[self.SKILL_ID]),
                _general("丙", position="DEPUTY_1", speed=150),
                _general("丁", position="DEPUTY_2", speed=100),
            ],
            team_b=[_general("乙", speed=50)],
            skill_library={self.SKILL_ID: self._skill()},
        )
        targets = self._guard_targets(battle)
        self.assertEqual(len(targets), 1)
        target = next(iter(targets))
        self.assertIn(
            target,
            {_unit_id(battle, "丙"), _unit_id(battle, "丁")},
            "目标应为副将",
        )
        self.assertNotEqual(target, _unit_id(battle, "满宠"))

    def test_falls_back_when_no_other_deputy(self) -> None:
        # 满宠副将 + 主将乙：除自己之外没有副将 → 回退随机我军单体（主将）。
        battle = _run_battle(
            max_rounds=1,
            team_a=[
                _general("乙", speed=300),
                _general("满宠", position="DEPUTY_1",
                         carried_skills=[self.SKILL_ID]),
            ],
            team_b=[_general("丙", speed=50)],
            skill_library={self.SKILL_ID: self._skill()},
        )
        targets = self._guard_targets(battle)
        self.assertEqual(
            targets, {_unit_id(battle, "乙")}, "无其他副将时回退随机我军单体"
        )


class ShiMianMaiFuTests(unittest.TestCase):
    """后续谋略伤害改打"有负面状态的敌军"。"""

    SKILL_ID = "shi_mian_mai_fu"

    def _skill(self) -> dict:
        skill = _real_skill(self.SKILL_ID)
        skill["activation_chance"] = 1.0
        return skill

    def test_follow_up_hits_only_debuffed_enemies(self) -> None:
        # 乙自带灼烧（战斗开始即有减益）；禁疗/叛逃施加给随机 2 人。
        # 后续谋略伤害目标应 = 全体有负面状态的敌军（乙 + 被施加的 2 人），
        # 未被施加且无既有减益的敌军不受击。
        burn_holder = {
            "id": "burn_self",
            "name": "自燃探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "burn",
                            "target": "SELF",
                            "duration": 3,
                            "continuous_damage_coefficient": 0.1,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        battle = _run_battle(
            max_rounds=1,
            team_a=[_general("甲", carried_skills=[self.SKILL_ID])],
            team_b=[
                _general("乙", speed=50, carried_skills=["burn_self"]),
                _general("丙", position="DEPUTY_1", speed=40),
                _general("丁", position="DEPUTY_2", speed=30),
            ],
            skill_library={
                self.SKILL_ID: self._skill(),
                "burn_self": burn_holder,
            },
            seed=3,
        )
        banned = {
            e.payload["owner_id"]
            for e in _state_events(battle, "healing_ban")
        }
        self.assertEqual(len(banned), 2, "禁疗应施加给同批 2 名目标")
        rebelled = {
            e.payload["owner_id"]
            for e in _state_events(battle, "rebellion")
        }
        self.assertEqual(banned, rebelled, "禁疗与叛逃应为同批目标")

        debuffed = banned | {_unit_id(battle, "乙")}
        damaged = {
            e.target_id
            for e in battle.context.event_bus.history
            if (e.event_type.name == "DAMAGE_DEALT"
                and e.payload.get("source_skill_id") == self.SKILL_ID
                and e.payload.get("damage_type") == "STRATEGY")
        }
        self.assertEqual(
            damaged, debuffed,
            "后续谋略伤害应恰好命中全体有负面状态的敌军",
        )

    def test_clean_enemy_not_damaged(self) -> None:
        # 无既有减益、未被施加的敌军（3 敌军时必有一个在批外）不受后续伤害。
        battle = _run_battle(
            max_rounds=1,
            team_a=[_general("甲", carried_skills=[self.SKILL_ID])],
            team_b=[
                _general("乙", speed=50),
                _general("丙", position="DEPUTY_1", speed=40),
                _general("丁", position="DEPUTY_2", speed=30),
            ],
            skill_library={self.SKILL_ID: self._skill()},
            seed=3,
        )
        banned = {
            e.payload["owner_id"]
            for e in _state_events(battle, "healing_ban")
        }
        damaged = {
            e.target_id
            for e in battle.context.event_bus.history
            if (e.event_type.name == "DAMAGE_DEALT"
                and e.payload.get("source_skill_id") == self.SKILL_ID
                and e.payload.get("damage_type") == "STRATEGY")
        }
        self.assertEqual(damaged, banned, "无减益的批外敌军不应受谋略伤害")


class QiBingJianDaoTests(unittest.TestCase):
    """prepare_hasten：发动准备战法判定成功 → 立即结算（准备减 1 回合）。"""

    PASSIVE_ID = "qi_bing_jian_dao"

    PREP_NUKE = {
        "id": "prep_nuke",
        "name": "预备炮",
        "type": "ACTIVE",
        "target": "FIXED_ALL_ENEMIES",
        "activation_chance": 1.0,
        "preparation": "REQUIRED",
        "cooldown_rounds": 99,
        "damages": [{"damage_type": "WEAPON", "coefficient": 1.0}],
    }

    def _passive(self, chance: float) -> dict:
        skill = _real_skill(self.PASSIVE_ID)
        skill["prepare_hasten"] = {"chance": chance}
        return skill

    def _nuke_rounds(self, chance: float) -> set[int]:
        battle = _run_battle(
            max_rounds=2,
            team_a=[_general(
                "甲", speed=300,
                carried_skills=[self.PASSIVE_ID, "prep_nuke"],
            )],
            team_b=[_general("乙", speed=50)],
            skill_library={
                self.PASSIVE_ID: self._passive(chance),
                "prep_nuke": self.PREP_NUKE,
            },
            seed=5,
        )
        return {
            e.round_no
            for e in battle.context.event_bus.history
            if (e.event_type.name == "DAMAGE_DEALT"
                and e.payload.get("source_skill_id") == "prep_nuke")
        }

    def test_hasten_success_settles_immediately(self) -> None:
        rounds = self._nuke_rounds(chance=1.0)
        self.assertEqual(rounds, {1}, "判定成功应跳过等待，第 1 回合即结算")

    def test_hasten_failure_waits_one_round(self) -> None:
        rounds = self._nuke_rounds(chance=0.0)
        self.assertNotIn(1, rounds, "判定失败应正常等待一回合")
        self.assertIn(2, rounds, "第 2 回合准备完成结算")


if __name__ == "__main__":
    unittest.main()

# -*- coding:utf-8 -*-
"""甘宁自带战法「锦帆百翎」（v4.48）。

用户口径（2026-11-25）：
- 战斗中，提高自身 50% 会心及 30% 会心伤害；
- 自身为主将时，提高友军群体（2 人）10% 会心、15% 会心伤害及 15% 倒戈；
- 会心对持有者的一切兵刃伤害生效（含兵刃战法，引擎既有口径，用户确认保持）；
- 会心伤害口径（用户确认）：基础 +100% 只计一次，各状态的会心伤害为叠加
  增量——修正旧引擎口径下多个会心并存时 +100% 被重复相加的问题；
- 数值均不配属性缩放（原文无"受属性影响"）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.data_store import load_data_libraries
from sgs_v2.battle_core.damage_system import DamageRequest  # noqa: F401  (类型参考)
from sgs_v2.battle_core.enums import DamageType
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.stage11_state_params import CriticalStateParams
from sgs_v2.battle_core.state_instance import StateInstance


def _general(name, *, position="COMMANDER", speed=100, troops=10000,
             attack=100, defense=100, intelligence=100, troop_type=None,
             skills=None):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
    }
    if troop_type is not None:
        general["troop_type"] = troop_type
    if skills:
        general["skills"] = skills
    return general


def _config(libraries, generals_a, generals_b, *, max_rounds=1):
    return {
        "max_rounds": max_rounds,
        "skill_library": dict(libraries.skills),
        "general_library": libraries.generals,
        "special_states": dict(libraries.special_states),
        "teams": [
            {"team_id": "A", "generals": generals_a},
            {"team_id": "B", "generals": generals_b},
        ],
    }


def _events(battle, name):
    return [e for e in battle.context.event_bus.history
            if e.event_type.name == name]


def _applied(battle, state_id):
    return [e for e in _events(battle, "STATE_APPLIED")
            if e.payload.get("state_id") == state_id]


class JinFanBaiLingTests(unittest.TestCase):
    """锦帆百翎：自身会心 / 主将时友军会心与倒戈 / 引擎聚合口径。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self, *, deputies=2, gan_position="COMMANDER", max_rounds=1):
        gan = {"base": "gan_ning", "position": gan_position}
        deputy_rows = []
        for index in range(deputies):
            position = f"DEPUTY_{index + 1}"
            if gan_position != "COMMANDER" and index == 0:
                # 甘宁做副将时，队友里要有一名主将。
                position = "COMMANDER"
            deputy_rows.append({"base": "gan_ning", "name": f"副将{index + 1}",
                                "position": position, "speed": 50,
                                # base 克隆会连自带战法一起复制，显式清掉。
                                "inherent_skill": None})
        config = _config(
            self.libraries,
            [gan] + deputy_rows,
            [_general("乙", troops=100000, speed=200)],
            max_rounds=max_rounds,
        )
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_self_critical_chance_and_damage_bonus(self) -> None:
        battle = self._battle()
        applied = _applied(battle, "critical")
        self.assertTrue(applied, "甘宁未获得会心状态")
        params = applied[0].payload["runtime_params"]
        self.assertEqual(params["chance"], 0.5, "自身会心 50%")
        self.assertEqual(params["bonus"], 0.3, "自身会心伤害 +30%（基础 +100% 之上）")
        self.assertEqual(applied[0].target_id, "A1")

    def test_non_commander_grants_no_ally_buffs(self) -> None:
        battle = self._battle(deputies=2, gan_position="DEPUTY_1")
        self.assertFalse(
            _applied(battle, "weapon_lifesteal"),
            "非主将不应给友军倒戈",
        )
        # 只有甘宁自己的会心（A2 不会获得）。
        targets = {e.target_id for e in _applied(battle, "critical")}
        self.assertEqual(targets, {"A1"})

    def test_commander_grants_both_allies_critical_and_lifesteal(self) -> None:
        battle = self._battle(deputies=2)
        critical = {e.target_id: e.payload["runtime_params"]
                    for e in _applied(battle, "critical")}
        self.assertEqual(set(critical), {"A1", "A2", "A3"})
        for unit_id in ("A2", "A3"):
            self.assertEqual(critical[unit_id]["chance"], 0.10, "友军会心 10%")
            self.assertEqual(critical[unit_id]["bonus"], 0.15, "友军会心伤害 +15%")
        lifesteal = {e.target_id: e.payload["runtime_params"]
                     for e in _applied(battle, "weapon_lifesteal")}
        self.assertEqual(set(lifesteal), {"A2", "A3"},
                         "倒戈只给友军（不含甘宁自己）")
        for unit_id in ("A2", "A3"):
            ratio = lifesteal[unit_id]["ratio"]
            self.assertEqual(float(ratio["numerator"]) / ratio["denominator"], 0.15)

    def test_duo_team_single_ally(self) -> None:
        battle = self._battle(deputies=1)
        # critical：A1 是触发器 1 的自身会心，A2 才是友军群体；倒戈只有友军。
        critical = {e.target_id for e in _applied(battle, "critical")
                    if e.payload.get("source_skill_id") == "jin_fan_bai_ling"}
        self.assertEqual(critical, {"A1", "A2"})
        lifesteal = {e.target_id for e in _applied(battle, "weapon_lifesteal")
                     if e.payload.get("source_skill_id") == "jin_fan_bai_ling"}
        self.assertEqual(lifesteal, {"A2"})

    def test_ally_lifesteal_recovers_on_weapon_damage(self) -> None:
        battle = self._battle(deputies=1, max_rounds=2)
        recoveries = [
            e for e in _events(battle, "TROOPS_RECOVERED")
            if e.payload.get("source_state_id") == "weapon_lifesteal"
        ]
        self.assertTrue(recoveries, "友军造成兵刃伤害后未触发倒戈回复")
        for event in recoveries:
            self.assertIn(event.target_id, {"A2", "A3"},
                          "倒戈回复对象应是获得倒戈的友军")


class CriticalAggregationTests(unittest.TestCase):
    """引擎聚合口径：基础 +100% 只计一次，bonus 为增量（多会心并存回归）。"""

    def _aggregate(self, params_list):
        from battle_arena import build_battle  # 局部导入避免循环依赖
        from battle_arena.config import parse_config

        battle = build_battle(parse_config({
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", speed=300)]},
                {"generals": [_general("乙", speed=50)]},
            ],
        }), seed=0)
        registry = battle.context.states
        for index, params in enumerate(params_list):
            instance = StateInstance(
                instance_id=registry.next_instance_id(),
                state_id="critical",
                owner_id="A1",
                source_id="A1",
                source_skill_id="probe",
                applied_round=1,
                applied_phase="ROUND_START",
                runtime_params=params,
            )
            registry.add(instance)
        return battle.systems.stage11_state_runtime.resolve_critical(
            battle.context, source_id="A1", damage_type=DamageType.WEAPON
        )

    def test_single_default_critical_is_plus_100_percent(self) -> None:
        outcome = self._aggregate([CriticalStateParams(chance=1.0)])
        self.assertEqual(outcome.chance, 1.0)
        self.assertEqual(outcome.bonus, 1.0, "单个缺省会心 = 基础 +100%")

    def test_two_default_criticals_do_not_double_the_base(self) -> None:
        outcome = self._aggregate([
            CriticalStateParams(chance=1.0),
            CriticalStateParams(chance=1.0),
        ])
        self.assertEqual(outcome.chance, 1.0)
        self.assertEqual(outcome.bonus, 1.0,
                         "基础 +100% 只计一次（旧口径会相加成 +200%）")

    def test_gan_ning_self_plus_jin_fan_jun_ally_combo(self) -> None:
        outcome = self._aggregate([
            CriticalStateParams(chance=0.5, bonus=0.3),    # 锦帆百翎自身
            CriticalStateParams(chance=0.06),              # 锦帆军友军（无加成）
        ])
        self.assertAlmostEqual(outcome.chance, 0.56)
        self.assertAlmostEqual(outcome.bonus, 1.3, "基础 100% + 自身增量 30%")

    def test_ally_increment_stacks(self) -> None:
        outcome = self._aggregate([
            CriticalStateParams(chance=0.10, bonus=0.15),  # 锦帆百翎友军
            CriticalStateParams(chance=0.06),              # 锦帆军友军
        ])
        self.assertAlmostEqual(outcome.chance, 0.16)
        self.assertAlmostEqual(outcome.bonus, 1.15)


if __name__ == "__main__":
    unittest.main()

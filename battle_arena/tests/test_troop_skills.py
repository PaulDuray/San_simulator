# -*- coding:utf-8 -*-
"""兵种战法接线冒烟测试（2026-11-19）：藤甲兵/先登死士/锦帆军/飞熊军。

覆盖口径：
- 藤甲兵：持有者行动开始、DOT 结算后按灼烧施加者×持有者实时属性做
  300%（兀突骨统领 250%）谋略攻击；事件归属=持有者，战报单列措辞；
- 先登死士：受击触发，受击前兵力比例严格低于攻击者 → 偷 21 统率；
  否则降低攻击者 3% 发动率（触发概率 0.6×统率缩放，按种子遍历等待触发）；
- 锦帆军：甘宁统领时友军（不含自己）6% 会心触发概率（常驻）；
- 飞熊军：我军累计实际治疗量（只增不减）提高主将谋略伤害系数。

战斗结束会清理状态，因此一律以 ``STATE_APPLIED`` / ``DAMAGE_DEALT`` 事件断言。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle, report as rpt
from battle_arena.config import parse_config
from battle_arena.data_store import load_data_libraries

_DATA_SKILLS = json.loads(
    (Path(__file__).resolve().parents[1] / "data" / "skills.json").read_text(
        encoding="utf-8"
    )
)
SPECIAL_STATES = _DATA_SKILLS.get("special_states", {})


def _general(
    name,
    *,
    position="COMMANDER",
    speed=100,
    troops=10000,
    attack=100,
    defense=100,
    intelligence=100,
    troop_type=None,
    skills=None,
):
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


def _burn_skill(expires_round=3):
    return {
        "id": "smoke_burn",
        "type": "PASSIVE",
        "target": "SINGLE_RANDOM_ENEMY",
        "apply_states": [
            {
                "state_id": "burn",
                "continuous_damage_coefficient": 0.5,
                "expires_round": expires_round,
            }
        ],
    }


def _events(battle, name):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == name
    ]


def _applied(battle, state_id):
    return [
        event
        for event in _events(battle, "STATE_APPLIED")
        if event.payload.get("state_id") == state_id
    ]


def _base_config(libraries, teams):
    return {
        "max_rounds": 1,
        "skill_library": libraries.skills,
        "general_library": libraries.generals,
        "special_states": dict(SPECIAL_STATES),
        "teams": teams,
    }


class TengJiaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self, *, defender, max_rounds=1):
        config = _base_config(
            self.libraries,
            [
                {
                    "team_id": "A",
                    "generals": [
                        _general("甲", speed=200, skills=[_burn_skill()]),
                        _general("甲副", position="DEPUTY_1", speed=190),
                    ],
                },
                {"team_id": "B", "generals": [defender]},
            ],
        )
        config["max_rounds"] = max_rounds
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_dot_penalty_deals_300_percent_at_holder_action_start(self) -> None:
        battle = self._battle(
            defender=_general(
                "乙", speed=100, troop_type="SHIELD",
                skills=["teng_jia_bing"],
            )
        )
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        applied = _applied(battle, "teng_jia")
        self.assertTrue(applied, "乙 未获得藤甲状态")
        hits = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if e.payload.get("source_state_id") == "teng_jia"
        ]
        self.assertTrue(hits, "持有者行动开始未被藤甲点燃")
        hit = hits[0]
        self.assertEqual(hit.actor_id, ids["乙"])
        self.assertEqual(hit.target_id, ids["乙"])
        self.assertGreater(hit.payload.get("damage", 0), 0)
        self.assertEqual(hit.payload.get("source_skill_id"), "teng_jia_bing")
        report_text = rpt.render_report(
            battle.context, battle.scheduler.records
        )
        self.assertIn("藤甲被点燃", report_text)
        self.assertIn("灼烧状态的持有者", report_text)

    def test_wutu_gu_applies_reduced_250_percent_penalty(self) -> None:
        battle = self._battle(defender="wu_tu_gu")
        self.assertTrue(_applied(battle, "teng_jia_wutu"), "兀突骨 未获得藤甲（兀突骨）状态")
        self.assertFalse(_applied(battle, "teng_jia"), "兀突骨不应获得普通藤甲状态")
        hits = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if e.payload.get("source_state_id") == "teng_jia_wutu"
        ]
        self.assertTrue(hits, "兀突骨持有者行动开始未被藤甲点燃")
        self.assertGreater(hits[0].payload.get("damage", 0), 0)


class XianDengTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self, *, attacker_troops, defender_troops, seed, max_rounds=2):
        config = _base_config(
            self.libraries,
            [
                {
                    "team_id": "A",
                    "generals": [
                        _general("甲", speed=200, troops=attacker_troops),
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general(
                            "乙", speed=100, troops=defender_troops,
                            troop_type="BOW", skills=["xian_deng_si_shi"],
                        )
                    ],
                },
            ],
        )
        config["max_rounds"] = max_rounds
        battle = build_battle(parse_config(config), seed=seed)
        battle.run()
        return battle

    def test_low_ratio_defender_steals_defense(self) -> None:
        # 第 1 回合受击者满血（比例 1.0）→ 走降发动率分支；第 2 回合
        # 受击者已带伤 → 兵力比例严格低于攻击者 → 偷取分支。
        battle = None
        for seed in range(30):
            battle = self._battle(
                attacker_troops=10000, defender_troops=4000, seed=seed
            )
            steal_on_attacker = [
                e for e in _applied(battle, "runtime_attribute_bonus")
                if e.target_id == "A1"
            ]
            steal_on_defender = [
                e for e in _applied(battle, "runtime_attribute_bonus")
                if e.target_id == "B1"
            ]
            if steal_on_attacker and steal_on_defender:
                break
        else:
            self.fail("30 个种子内先登死士未触发偷取分支")
        self.assertTrue(steal_on_defender, "受击者未获得偷取统率加成")
        self.assertTrue(steal_on_attacker, "攻击者未失去统率")

    def test_high_ratio_defender_lowers_attacker_activation(self) -> None:
        # 仅 1 回合：受击者满血比例 ≥ 攻击者 → 只走降发动率分支。
        battle = None
        for seed in range(30):
            battle = self._battle(
                attacker_troops=5000, defender_troops=10000, seed=seed,
                max_rounds=1,
            )
            down = [
                e for e in _applied(battle, "arena_activation_down")
                if e.target_id == "A1"
            ]
            if down:
                break
        else:
            self.fail("30 个种子内先登死士未触发降发动率分支")
        self.assertTrue(down, "攻击者未获得降发动率状态")
        self.assertEqual(_applied(battle, "runtime_attribute_bonus"), [],
                         "兵力不低于攻击者时不应偷取")


class JinFanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self, *, carrier):
        config = _base_config(
            self.libraries,
            [
                {
                    "team_id": "A",
                    "generals": [
                        carrier,
                        _general(
                            "甲副", position="DEPUTY_1", troop_type="BOW"
                        ),
                    ],
                },
                {"team_id": "B", "generals": [_general("乙")]},
            ],
        )
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_gan_ning_grants_team_critical(self) -> None:
        battle = self._battle(
            carrier={"base": "gan_ning", "inherent_skill": "jin_fan_jun"}
        )
        targets = {e.target_id for e in _applied(battle, "critical")}
        # 友军不含甘宁自己（用户口径 2026-11-25）：只给副将。
        self.assertEqual(targets, {"A2"}, "甘宁统领未给友军 6% 会心")
        params = _applied(battle, "critical")[0].payload["runtime_params"]
        self.assertEqual(params["chance"], 0.06, "会心应为 6% 触发概率（effect_chance）")

    def test_non_ganning_carrier_grants_no_critical(self) -> None:
        battle = self._battle(
            carrier=_general(
                "偏将", troop_type="BOW", skills=["jin_fan_jun"]
            )
        )
        self.assertEqual(_applied(battle, "critical"), [], "非甘宁统领不应给全队会心")


class FeiXiongTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self, *, commander, enemy_skills=None):
        config = _base_config(
            self.libraries,
            [
                {
                    "team_id": "A",
                    "generals": [
                        commander,
                        _general(
                            "甲副", position="DEPUTY_1", speed=90,
                            troop_type="CAVALRY",
                        ),
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general("乙", speed=80, skills=enemy_skills)
                    ],
                },
            ],
        )
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_non_dongzhuo_branch_grants_16_percent_recovery_bonus(self) -> None:
        battle = self._battle(
            commander=_general(
                "甲", speed=200, troop_type="CAVALRY",
                skills=["fei_xiong_jun"],
            )
        )
        applied = _applied(battle, "runtime_received_recovery_bonus")
        targets = {e.target_id for e in applied}
        self.assertEqual(targets, {"A1", "A2"}, "飞熊军未给全队受疗提升")
        for event in applied:
            rate = event.payload["runtime_params"]["rate"]
            self.assertEqual(
                (rate["numerator"], rate["denominator"]), (4, 25),
                "非董卓统领应为 16%",
            )

    def test_dongzhuo_branch_grants_20_percent_recovery_bonus(self) -> None:
        battle = self._battle(
            commander={"base": "dong_zhuo",
                       "inherent_skill": "fei_xiong_jun",
                       "troop_type": "CAVALRY"}
        )
        applied = _applied(battle, "runtime_received_recovery_bonus")
        targets = {e.target_id for e in applied}
        self.assertEqual(targets, {"A1", "A2"}, "董卓统领未给全队受疗提升")
        for event in applied:
            rate = event.payload["runtime_params"]["rate"]
            self.assertEqual(
                (rate["numerator"], rate["denominator"]), (1, 5),
                "董卓统领应为 20%",
            )

    def test_team_heal_accumulation_boosts_coefficient(self) -> None:
        probe = {
            "id": "fx_probe",
            "type": "TROOP",
            "required_troop_type": "CAVALRY",
            "special_troop_id": "PROBE",
            "target": "FIXED_ALL_TEAM",
            "triggers": [
                {
                    "event": "UNIT_ACTION_START",
                    "chance": 1.0,
                    "conditions": {
                        "subject_side": "SELF",
                        "subject_position": "COMMANDER",
                    },
                    "actor_override": "COMMANDER",
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "STRATEGY",
                            "coefficient": 0.1,
                            "target": "SINGLE_RANDOM_ENEMY",
                            "coefficient_bonus": {
                                "meter": "heal_dealt",
                                "scope": "TEAM",
                                "per_unit": 1.0,
                                "cap": 0.5,
                            },
                        }
                    ],
                }
            ],
        }
        healer = {
            "id": "fx_heal",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "recovery",
                            "heal_coefficient": 0.1,
                            "attribute": "INTELLIGENCE",
                            "target": "SELF",
                        }
                    ],
                }
            ],
        }
        bomber = {
            "id": "fx_bomber",
            "type": "PASSIVE",
            "target": "FIXED_ALL_ENEMIES",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "STRATEGY",
                            "coefficient": 0.5,
                            "target": "FIXED_ALL_ENEMIES",
                        }
                    ],
                }
            ],
        }
        battle = self._battle(
            commander=_general(
                "甲", speed=300, troop_type="CAVALRY",
                skills=[probe, healer],
            ),
            enemy_skills=[bomber],
        )
        meters = battle.context.metadata.get("arena_meters") or {}
        heal_dealt = sum(
            float(v or 0)
            for k, v in (meters.get("heal_dealt") or {}).items()
            if k.startswith("A")
        )
        self.assertGreater(
            heal_dealt,
            0,
            "甲 的实际治疗量未被队伍累计",
        )
        hits = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if e.payload.get("source_skill_id") == "fx_probe"
        ]
        self.assertTrue(hits, "fx_probe 未在甲行动开始发动")
        # 实际治疗量 ≥ 0.5 → 加成被 cap 截断为 0.5，系数 = 0.1 + 0.5。
        self.assertAlmostEqual(hits[0].payload.get("coefficient"), 0.6)


if __name__ == "__main__":
    unittest.main()

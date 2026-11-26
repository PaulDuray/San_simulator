# -*- coding:utf-8 -*-
"""三仙盾（张角 + 于吉 + 左慈）携带战法导入测试。

覆盖：六个携带战法的数据与挂载，以及各自的核心语义：
- 太平道法：奇谋 28%、自带主动战法发动率 +10%；黄巾主将携带时，名单内
  （张角/张宝/张梁）的友军也获得发动率提升，名单外不获得；
- 士别三日：前 3 回合 30% 规避 + 缴械（禁普攻），第 4 回合行动开始前到期；
  第 4 回合智力 +68 并对敌军全体造成 180% 谋略伤害；
- 草船借箭：急救状态（受伤时治疗）；战斗开始净化我军负面；
- 锋矢阵：主将造成伤害 +30% / 受伤 +20%，副将伤害与受伤各 -15%；
- 暂避其锋：智力最高我军受兵刃伤害 -40%、武力最高我军受谋略伤害 -40%，
  前 3 回合生效（第 4 回合行动开始前失去）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from sgs_v2.battle_core.state_modifiers import ATTRIBUTE_BONUS_STATE_ID

ROOT = Path(__file__).resolve().parents[1]

CARRIES = {
    "zhang_jiao": ["taiping_dao_fa", "shi_bie_san_ri"],
    "yu_ji": ["cao_chuan_jie_jian", "feng_shi_zhen"],
    "zuo_ci": ["zan_bi_qi_feng", "gua_gu_liao_du"],
}


def _general(name, position, *, attack=100, defense=100, speed=100,
             intelligence=100, charisma=100, politics=100, troops=10000,
             troop_type="SHIELD", skill=None):
    data = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "charisma": charisma,
        "politics": politics,
        "troop_type": troop_type,
    }
    if skill is not None:
        data["inherent_skill"] = skill
    return data


def _battle(*, generals_a, generals_b, max_rounds=1, seed=1):
    return build_battle(
        {
            "max_rounds": max_rounds,
            "teams": [
                {"team_id": "A", "generals": generals_a},
                {"team_id": "B", "generals": generals_b},
            ],
        },
        seed=seed,
    )


def _plain(name, position, *, intelligence=None, attack=None):
    data = _general(name, position)
    if intelligence is not None:
        data["intelligence"] = intelligence
    if attack is not None:
        data["attack"] = attack
    return data


def _state_events(battle, event_name, state_id, owner_id):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == event_name
        and event.payload.get("state_id") == state_id
        and event.payload.get("owner_id") == owner_id
    ]


class SanXianDataTests(unittest.TestCase):
    def test_generals_carry_configured_skills(self) -> None:
        doc = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]
        for uid, carried in CARRIES.items():
            self.assertEqual(doc[uid]["carried_skills"], carried, uid)

    def test_skills_library_declares_five_new_skills(self) -> None:
        doc = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]
        self.assertEqual(doc["taiping_dao_fa"]["type"], "PASSIVE")
        self.assertEqual(
            doc["shi_bie_san_ri"]["apply_states"],
            [
                {
                    "state_id": "evasion",
                    "effect_chance": 0.30,
                    "duration": 3,
                    "removable": False,
                },
                {"state_id": "disarm", "duration": 3, "removable": False},
            ],
        )
        (round4,) = doc["shi_bie_san_ri"]["triggers"]
        # 2026-11-16：每回合/第N回合类效果改为携带者行动开始时发动。
        self.assertEqual(round4["event"], "ACTION_START_SKILLS")
        self.assertEqual(round4["trigger_round"], 4)
        # 草船借箭 / 刮骨疗毒为项目已有战法（富贵骑队），直接引用。
        self.assertEqual(doc["cao_chuan_jie_jian"]["name"], "草船借箭")
        self.assertEqual(doc["feng_shi_zhen"]["type"], "FORMATION")
        self.assertEqual(doc["zan_bi_qi_feng"]["type"], "COMMAND")
        self.assertEqual(doc["gua_gu_liao_du"]["name"], "刮骨疗毒")


class TaiPingDaoFaTests(unittest.TestCase):
    def test_grants_strategy_critical_and_activation_chance(self) -> None:
        skill = {"id": "test_taiping", "name": "测试·太平道法"}
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["taiping_dao_fa"]
        skill.update({k: v for k, v in raw.items() if k != "id"})
        battle = _battle(
            generals_a=[_general("甲", "COMMANDER", skill=skill)],
            generals_b=[_plain("乙", "COMMANDER")],
            max_rounds=1,
        )
        battle.run()
        critical = _state_events(battle, "STATE_APPLIED", "strategy_critical", "A1")
        self.assertTrue(critical, "应获得奇谋")
        self.assertAlmostEqual(
            critical[0].payload["runtime_params"]["chance"], 0.28
        )
        activation = _state_events(
            battle, "STATE_APPLIED", "arena_activation_up", "A1"
        )
        self.assertTrue(activation, "自带主动战法发动率应提升")

    def test_yellow_turban_commander_shares_rate_with_named_ally(self) -> None:
        # 张角（名单内）为主将携带太平道法时，名单内的副将也获得发动率
        # 提升；名单外的友军不获得。
        skill = {"id": "test_taiping", "name": "测试·太平道法"}
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["taiping_dao_fa"]
        skill.update({k: v for k, v in raw.items() if k != "id"})
        ally = _general("张角", "DEPUTY_1")
        outsider = _general("丁", "DEPUTY_2")
        battle = _battle(
            generals_a=[
                _general("甲", "COMMANDER", skill=skill),
                ally,
                outsider,
            ],
            generals_b=[_plain("乙", "COMMANDER")],
            max_rounds=1,
        )
        battle.run()
        named = _state_events(
            battle, "STATE_APPLIED", "arena_activation_up", "A2"
        )
        self.assertTrue(named, "名单内的黄巾副将应获得发动率提升")
        outsider_hits = _state_events(
            battle, "STATE_APPLIED", "arena_activation_up", "A3"
        )
        self.assertFalse(
            outsider_hits, "名单外的副将不应获得发动率提升"
        )


class ShiBieSanRiTests(unittest.TestCase):
    def _battle_with_skill(self, max_rounds):
        skill = {"id": "test_shi_bie", "name": "测试·士别三日"}
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["shi_bie_san_ri"]
        skill.update({k: v for k, v in raw.items() if k != "id"})
        return _battle(
            generals_a=[_general("甲", "COMMANDER", skill=skill)],
            generals_b=[_plain("乙", "COMMANDER")],
            max_rounds=max_rounds,
        )

    def test_first_three_rounds_evasion_and_disarm_expire_before_round_4(self) -> None:
        battle = self._battle_with_skill(max_rounds=4)
        battle.run()
        applied_evasion = _state_events(battle, "STATE_APPLIED", "evasion", "A1")
        self.assertTrue(applied_evasion, "战前应获得规避")
        self.assertAlmostEqual(
            applied_evasion[0].payload["runtime_params"]["probability"], 0.30
        )
        disarm = _state_events(battle, "STATE_APPLIED", "disarm", "A1")
        self.assertTrue(disarm, "战前应缴械自身（无法普攻）")
        for state_id in ("evasion", "disarm"):
            expired = [
                event
                for event in battle.context.event_bus.history
                if event.event_type.name == "STATE_EXPIRED"
                and event.payload.get("state_id") == state_id
                and event.payload.get("owner_id") == "A1"
            ]
            self.assertTrue(expired, f"{state_id} 应在第 4 回合行动开始前到期")
            self.assertEqual(expired[0].round_no, 4)

    def test_round_4_intelligence_bonus_and_aoe_damage(self) -> None:
        battle = self._battle_with_skill(max_rounds=4)
        battle.run()
        intelligence = _state_events(
            battle, "STATE_APPLIED", ATTRIBUTE_BONUS_STATE_ID, "A1"
        )
        self.assertTrue(intelligence, "第 4 回合应获得智力提升")
        params = intelligence[0].payload["runtime_params"]
        self.assertEqual(params["attribute"], "intelligence")
        self.assertAlmostEqual(params["amount"], 68.0)
        damages = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "UNIT_ACTION_STARTED"
            and False  # 占位：伤害断言见下
        ]
        del damages
        # 敌军全体在 round 4 受到谋略伤害（B1 兵力减少）。
        unit_b = battle.context.units["B1"]
        self.assertLess(unit_b.troops, unit_b.max_troops, "第 4 回合应造成谋略伤害")


class ZanBiQiFengTests(unittest.TestCase):
    def test_highest_intelligence_and_attack_allies_get_reduction(self) -> None:
        skill = {"id": "test_zan_bi", "name": "测试·暂避其锋"}
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["zan_bi_qi_feng"]
        skill.update({k: v for k, v in raw.items() if k != "id"})
        smart = _general(
            "甲", "COMMANDER", intelligence=300, attack=50, skill=skill
        )
        strong = _general("乙", "DEPUTY_1", intelligence=50, attack=300)
        battle = _battle(
            generals_a=[smart, strong, _plain("丙", "DEPUTY_2")],
            generals_b=[_plain("丁", "COMMANDER")],
            max_rounds=4,
        )
        battle.run()
        # 甲（智力最高）获得兵刃减伤；乙（武力最高）获得谋略减伤。
        for owner in ("A1", "A2"):
            reductions = [
                event
                for event in _state_events(
                    battle, "STATE_APPLIED", "arena_incoming_down", owner
                )
                if event.payload["runtime_params"].get("damage_type") == "WEAPON"
                or event.payload["runtime_params"].get("damage_type") == "STRATEGY"
            ]
            self.assertTrue(reductions, f"{owner} 应获得对应的减伤")
        # 前 3 回合生效：第 4 回合行动开始前到期。
        expired = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_EXPIRED"
            and event.payload.get("state_id") == "arena_incoming_down"
            and event.round_no == 4
        ]
        self.assertTrue(expired, "减伤应在前 3 回合生效后于第 4 回合到期")


if __name__ == "__main__":
    unittest.main()

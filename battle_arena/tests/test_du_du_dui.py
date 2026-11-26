# -*- coding:utf-8 -*-
"""都督队（周瑜 + 陆逊 + 吕蒙）导入测试。

覆盖：周瑜/陆逊/吕蒙的挂载与三个新战法的结构；火烧连营灼烧与焚营、
白衣渡江首回合抵御与缴械/计穷、无当飞军统率速度加成与中毒；兴云布雨
水攻按规范不再配置 scaling（"受智力影响"即谋略伤害公式，非倍率缩放）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle

ROOT = Path(__file__).resolve().parents[1]

CARRIES = {
    "zhou_yu": ["duo_hun_xie_po", "feng_zhu_huo_shi"],
    "lu_xun": ["shi_bie_san_ri", "gua_gu_liao_du"],
    "lv_meng": ["wu_dang_fei_jun", "cao_chuan_jie_jian"],
}


def _general(name, position, *, attack=100, defense=100, speed=100,
             intelligence=100, charisma=100, politics=100, troops=10000,
             troop_type="BOW", skill=None):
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


def _battle(*, generals_a, generals_b, max_rounds=4, seed=1):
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


def _plain(name, position):
    return _general(name, position)


def _state_events(battle, event_name, state_id, owner_id):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == event_name
        and event.payload.get("state_id") == state_id
        and event.payload.get("owner_id") == owner_id
    ]


class DuDuDataTests(unittest.TestCase):
    def test_generals_carry_configured_skills(self) -> None:
        doc = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]
        for uid, carried in CARRIES.items():
            self.assertEqual(doc[uid]["carried_skills"], carried, uid)
        lu_xun = doc["lu_xun"]
        self.assertEqual(lu_xun["faction"], "吴")
        self.assertEqual(lu_xun["command_cost"], 7)
        self.assertEqual(lu_xun["aptitudes"]["BOW"], "S")
        self.assertEqual(lu_xun["aptitudes"]["SHIELD"], "B")
        self.assertEqual(lu_xun["aptitudes"]["CAVALRY"], "C")
        self.assertEqual(lu_xun["growth"]["defense"], 1.88)
        lv_meng = doc["lv_meng"]
        self.assertEqual(lv_meng["command_cost"], 6)
        self.assertEqual(lv_meng["aptitudes"]["BOW"], "S")
        self.assertEqual(lv_meng["aptitudes"]["SIEGE"], "S")
        self.assertEqual(lv_meng["growth"]["attack"], 1.68)

    def test_three_new_skills_declared(self) -> None:
        doc = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]
        lian_ying = doc["huo_shao_lian_ying"]
        self.assertEqual(lian_ying["type"], "ACTIVE")
        self.assertEqual(lian_ying["activation_chance"], 0.5)
        repeat = lian_ying["actions"][0]
        self.assertEqual(repeat["min"], 2)
        self.assertEqual(repeat["max"], 3)
        # 灼烧“受智力影响”是 DOT 公式语义，不配置 scaling。
        conditional = repeat["actions"][0]
        (burn,) = conditional["actions"]
        self.assertNotIn("scaling", burn)
        self.assertEqual(burn["state_id"], "burn")
        self.assertEqual(burn["continuous_damage_coefficient"], 0.82)
        # 主将分支覆盖为 0.98，兜底分支原样执行模板。
        commander_branch, fallback = conditional["branches"]
        self.assertEqual(
            commander_branch["overrides"]["1"]["continuous_damage_coefficient"],
            0.98,
        )
        self.assertEqual(fallback, {"retarget": True})

        du_jiang = doc["bai_yi_du_jiang"]
        self.assertEqual(du_jiang["type"], "COMMAND")
        (barrier,) = du_jiang["apply_states"]
        self.assertEqual(barrier["state_id"], "barrier")
        self.assertEqual(barrier["duration"], 1)
        self.assertEqual(
            [t["event"] for t in du_jiang["triggers"]],
            ["DAMAGE_DEALT", "DAMAGE_DEALT"],
        )

        fei_jun = doc["wu_dang_fei_jun"]
        self.assertEqual(fei_jun["type"], "TROOP")
        self.assertEqual(fei_jun["required_troop_type"], "BOW")
        self.assertEqual(fei_jun["special_troop_id"], "WUDANG_FEIJUN")
        (attr_action,) = [
            a for a in fei_jun["actions"] if a["type"] == "attribute"
        ]
        # 除属性外参数一致 → 合并为数组写法
        self.assertEqual(attr_action["attribute"], ["defense", "speed"])
        self.assertEqual(attr_action["amount"], 22)

    def test_xing_yun_bu_yu_has_no_scaling_on_flood(self) -> None:
        doc = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["xing_yun_bu_yu"]
        (flood,) = doc["apply_states"]
        # 水攻 72% “受智力影响”是谋略伤害公式语义，不配置 scaling。
        self.assertNotIn("scaling", flood)
        self.assertEqual(flood["continuous_damage_coefficient"], 0.72)


class HuoShaoLianYingTests(unittest.TestCase):
    def test_burn_dot_and_fen_ying_damage(self) -> None:
        skill = {"id": "test_lian_ying", "name": "测试·火烧连营"}
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["huo_shao_lian_ying"]
        skill.update({k: v for k, v in raw.items() if k != "id"})
        skill["activation_chance"] = 1.0  # 强制发动，聚焦灼烧/焚营语义
        attacker = _general(
            "陆逊", "DEPUTY_1", intelligence=300, skill=skill
        )
        battle = _battle(
            generals_a=[_plain("甲", "COMMANDER"), attacker],
            generals_b=[_plain("乙", "COMMANDER")],
            max_rounds=2,
        )
        battle.run()
        burns = _state_events(battle, "STATE_APPLIED", "burn", "B1")
        self.assertTrue(burns, "火烧连营应对敌军单体施加灼烧")
        # 副将版本灼烧系数 0.82。
        self.assertAlmostEqual(
            burns[0].payload["runtime_params"]["frozen_damage_basis"]
            ["coefficient"],
            0.82,
        )
        # 焚营：已有灼烧的目标受到 62% 谋略伤害。
        def _type_name(value):
            return getattr(value, "name", value)

        fen_ying = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and _type_name(event.payload.get("damage_type")) == "STRATEGY"
            and event.payload.get("source_skill_id") == "test_lian_ying"
        ]
        self.assertTrue(fen_ying, "对已有灼烧的目标应触发焚营谋略伤害")


class BaiYiDuJiangTests(unittest.TestCase):
    def test_team_barrier_expires_before_round_2_action(self) -> None:
        skill = {"id": "test_bai_yi", "name": "测试·白衣渡江"}
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["bai_yi_du_jiang"]
        skill.update({k: v for k, v in raw.items() if k != "id"})
        battle = _battle(
            generals_a=[
                _general("甲", "COMMANDER", skill=skill),
                _plain("乙", "DEPUTY_1"),
            ],
            generals_b=[_plain("丙", "COMMANDER")],
            max_rounds=2,
        )
        battle.run()
        for owner in ("A1", "A2"):
            barriers = _state_events(battle, "STATE_APPLIED", "barrier", owner)
            self.assertTrue(barriers, f"{owner} 首回合应获得 1 次抵御")
        expired = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_EXPIRED"
            and event.payload.get("state_id") == "barrier"
            and event.round_no == 2
        ]
        self.assertTrue(expired, "抵御应在第 2 回合行动开始前失去")


class WuDangFeiJunTests(unittest.TestCase):
    def test_team_buff_and_poison_on_enemies(self) -> None:
        skill = {"id": "test_wu_dang", "name": "测试·无当飞军"}
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["wu_dang_fei_jun"]
        skill.update({k: v for k, v in raw.items() if k != "id"})
        from sgs_v2.battle_core.state_modifiers import (
            ATTRIBUTE_BONUS_STATE_ID,
        )

        battle = _battle(
            generals_a=[
                _general("甲", "COMMANDER", skill=skill),
                _plain("乙", "DEPUTY_1"),
            ],
            generals_b=[
                _plain("丙", "COMMANDER"),
                _plain("丁", "DEPUTY_1"),
            ],
            max_rounds=1,
        )
        battle.run()
        # 全队统率/速度 +22。
        for owner in ("A1", "A2"):
            buffs = _state_events(
                battle, "STATE_APPLIED", ATTRIBUTE_BONUS_STATE_ID, owner
            )
            amounts = {
                (e.payload["runtime_params"]["attribute"],
                 e.payload["runtime_params"]["amount"])
                for e in buffs
            }
            self.assertIn(("defense", 22.0), amounts, f"{owner} 应获得统率+22")
            self.assertIn(("speed", 22.0), amounts, f"{owner} 应获得速度+22")
        # 敌军 2 人中毒。
        for owner in ("B1", "B2"):
            poisons = _state_events(battle, "STATE_APPLIED", "poison", owner)
            self.assertTrue(poisons, f"{owner} 应获得中毒")


class ZhouYuCarryTests(unittest.TestCase):
    def test_duo_hun_xie_po_steals_attributes(self) -> None:
        carries = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["zhou_yu"]["carried_skills"]
        self.assertEqual(carries, CARRIES["zhou_yu"])
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["duo_hun_xie_po"]
        skill = {"id": "test_duo_hun", "name": "测试·夺魂挟魄"}
        skill.update({k: v for k, v in raw.items() if k != "id"})
        skill["activation_chance"] = 1.0  # 强制发动，聚焦偷取语义
        battle = _battle(
            generals_a=[
                _general("甲", "COMMANDER", skill=skill),
                _plain("乙", "DEPUTY_1"),
            ],
            generals_b=[
                _general("丙", "COMMANDER", attack=200, defense=200,
                         speed=200, intelligence=200),
            ],
            max_rounds=1,
        )
        battle.run()
        from sgs_v2.battle_core.state_modifiers import (
            ATTRIBUTE_BONUS_STATE_ID,
        )
        debuffs = _state_events(
            battle, "STATE_APPLIED", ATTRIBUTE_BONUS_STATE_ID, "B1"
        )
        self.assertTrue(debuffs, "夺魂挟魄应偷取敌军属性（目标获得负修饰）")


if __name__ == "__main__":
    unittest.main()

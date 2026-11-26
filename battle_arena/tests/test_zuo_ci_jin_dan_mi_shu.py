# -*- coding:utf-8 -*-
"""左慈与金丹秘术：前 2 回合规避的统一写法、第 3 回合起休整（预备→转换）。

覆盖：
- generals.json / skills.json / skill_config.json 中的左慈与金丹秘术数据；
- “战斗前 x 回合获得状态”的统一写法：战前施加 duration:x（规避 35%），
  第 x+1 回合自身行动开始前自动失去；
- “第 N 回合起获得休整”的预备写法：战前施加“休整（预备）”（治疗参数
  战前按智力冻结），第 3 回合行动开始转换为休整并失去预备，持续到战斗
  结束；
- 左慈为仙人（immortal）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "jin_dan_mi_shu"
GENERAL_ID = "zuo_ci"


def _real_skill():
    raw = json.loads(
        (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
    )["skill_library"][SKILL_ID]
    return {**raw, "id": SKILL_ID}


def _general(name, position, *, attack=100, defense=100, speed=100,
             intelligence=100, charisma=100, politics=100, troops=10000,
             troop_type="BOW", immortal=False, skill=None):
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
    if immortal:
        data["immortal"] = True
    if skill is not None:
        data["inherent_skill"] = skill
    return data


def _battle(*, a_skills, b_skills, a_immortal=False, max_rounds=4, seed=1,
            a_troops=5000):
    generals_a = [
        _general(
            "甲", "COMMANDER",
            skill=a_skills[0], immortal=a_immortal, troops=a_troops,
        ),
    ]
    generals_b = [
        _general("丙", "COMMANDER", troop_type="SHIELD", skill=b_skills[0]),
    ]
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


def _state_events(battle, event_name, state_id, owner_id):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == event_name
        and event.payload.get("state_id") == state_id
        and event.payload.get("owner_id") == owner_id
    ]


class ZuoCiDataTests(unittest.TestCase):
    def test_data_files_declare_zuo_ci(self) -> None:
        doc = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )
        general = doc["general_library"][GENERAL_ID]
        self.assertEqual(general["name"], "左慈")
        self.assertEqual(general["faction"], "群")
        self.assertEqual(general["command_cost"], 6)
        self.assertTrue(general["immortal"])
        self.assertEqual(general["inherent_skill"], SKILL_ID)
        self.assertEqual(
            general["aptitudes"],
            {
                "CAVALRY": "C",
                "SHIELD": "C",
                "BOW": "C",
                "SPEAR": "C",
                "SIEGE": "C",
            },
        )
        self.assertEqual(general["base_attributes"]["intelligence"], 94.0)
        self.assertEqual(general["base_attributes"]["charisma"], 1.0)
        self.assertEqual(general["growth"]["intelligence"], 2.35)

    def test_jin_dan_mi_shu_definition(self) -> None:
        skill = _real_skill()
        self.assertEqual(skill["type"], "COMMAND")
        self.assertEqual(skill["target"], "FIXED_ALL_TEAM")
        evasion, recuperation = skill["apply_states"]
        # 第一段：战斗前 2 回合 35% 规避（战前施加持续 2 回合）。
        self.assertEqual(evasion["state_id"], "evasion")
        self.assertEqual(evasion["effect_chance"], 0.35)
        self.assertEqual(evasion["duration"], 2)
        # 第二段：第 3 回合起休整（预备写法，治疗率 58% 受智力影响）。
        self.assertEqual(recuperation["state_id"], "recuperation")
        self.assertTrue(recuperation["prepared"])
        self.assertEqual(recuperation["convert_round"], 3)
        self.assertEqual(recuperation["duration"], 99)
        self.assertEqual(recuperation["heal_coefficient"], 0.58)
        self.assertEqual(recuperation["attribute"], "INTELLIGENCE")

    def test_skill_config_description(self) -> None:
        config = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"][SKILL_ID]
        self.assertIn("35%规避", config["description"])
        self.assertIn("第3回合起", config["description"])
        self.assertIn("58%", config["description"])
        self.assertIn("休整", config["description"])


class EvasionFirstTwoRoundsTests(unittest.TestCase):
    def test_evasion_applied_pre_battle_expires_before_round_3_action(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None],
            max_rounds=4,
        )
        battle.run()
        applied = _state_events(battle, "STATE_APPLIED", "evasion", "A1")
        self.assertTrue(applied, "战前应给我军（甲）施加规避")
        self.assertEqual(applied[0].round_no, 0)
        params = applied[0].payload["runtime_params"]
        self.assertAlmostEqual(params["probability"], 0.35)

        # 第 3 回合自身行动开始前失去（自然过期事件）。
        expired = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_EXPIRED"
            and event.payload.get("state_id") == "evasion"
            and event.payload.get("owner_id") == "A1"
        ]
        self.assertTrue(expired, "第 3 回合行动开始前规避应到期")
        self.assertEqual(expired[0].round_no, 3)

    def test_immortal_flag_declared_on_zuo_ci(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None],
            a_immortal=True,
            max_rounds=1,
        )
        battle.run()
        # 仙人 ×1.3：装配后智力 = 100 × 1.3（BOW A 适性 1.0）。
        unit = battle.context.units["A1"]
        self.assertAlmostEqual(unit.intelligence, 130.0, places=6)


class RecuperationFromRoundThreeTests(unittest.TestCase):
    def test_prepared_applied_pre_battle_converts_on_round_3(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None],
            max_rounds=4,
        )
        battle.run()

        # 战前给全体施加“休整（预备）”。
        prepared = _state_events(
            battle, "STATE_APPLIED", "recuperation_prepared", "A1"
        )
        self.assertTrue(prepared, "战前应施加休整（预备）")
        self.assertEqual(prepared[0].round_no, 0)

        # 第 1/2 回合没有休整。
        early = [
            event
            for event in _state_events(battle, "STATE_APPLIED", "recuperation", "A1")
            if event.round_no in (1, 2)
        ]
        self.assertFalse(early, "第 3 回合之前不应获得休整")

        # 第 3 回合行动开始：转换为休整并移除预备。
        applied = _state_events(battle, "STATE_APPLIED", "recuperation", "A1")
        self.assertTrue(applied, "第 3 回合行动开始应转换为休整")
        self.assertEqual(applied[0].round_no, 3)
        removed = _state_events(
            battle, "STATE_REMOVED", "recuperation_prepared", "A1"
        )
        self.assertTrue(removed, "转换后应移除休整（预备）")
        history = battle.context.event_bus.history
        self.assertEqual(history.index(removed[0]), history.index(applied[0]) + 1)

        # 冻结继承：治疗参数为战前冻结值（施放者智力 100）。
        params = applied[0].payload["runtime_params"]
        potency = params["recovery_potency_context"]
        self.assertAlmostEqual(
            float(potency["source_attribute_at_application"]), 100.0, places=6
        )

    def test_recuperation_heals_from_round_3(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None],
            max_rounds=4,
        )
        battle.run()
        healed = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "TROOPS_RECOVERED"
            and event.payload.get("target_id") == "A1"
        ]
        self.assertTrue(healed, "第 3 回合起休整应恢复兵力")
        rounds = sorted({event.round_no for event in healed})
        self.assertGreaterEqual(rounds[0], 3, "休整应从第 3 回合开始治疗")

    def test_recuperation_lasts_until_battle_end(self) -> None:
        battle = _battle(
            a_skills=[_real_skill()],
            b_skills=[None],
            max_rounds=8,
        )
        battle.run()
        expired = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_EXPIRED"
            and event.payload.get("state_id") == "recuperation"
            and event.payload.get("owner_id") == "A1"
        ]
        self.assertFalse(expired, "休整持续到战斗结束，不应提前过期")


if __name__ == "__main__":
    unittest.main()

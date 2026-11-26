# -*- coding:utf-8 -*-
"""乱世奸雄与奸雄状态：主将限定施加、副将伤害治疗主将（ceil 口径）。

覆盖：
- skills.json / generals.json 中曹操与乱世奸雄的数据声明；
- 曹操为主将时，战斗开始给两名副将施加【奸雄】（整场、不可驱散）；
- 曹操非主将时不施加；
- 副将造成伤害（普攻/战法/持续伤害）后，主将恢复 ceil(实际扣兵 × 10%)；
- 引擎吸血通道的 ceil 取整语义（5 × 10% → 1）。
"""

from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

from battle_arena import build_battle

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "luan_shi_jian_xiong"
GENERAL_ID = "cao_cao"


def _real_skill():
    raw = json.loads(
        (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
    )["skill_library"][SKILL_ID]
    return {**raw, "id": SKILL_ID}


def _jian_xiong_trigger_skill():
    return {
        "id": "test_jian_xiong",
        "name": "测试·乱世奸雄",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "BATTLE_START",
                "chance": 1.0,
                "conditions": {"owner_position": "COMMANDER"},
                "actions": [
                    {
                        "type": "state",
                        "state_id": "jian_xiong",
                        "rate": 0.1,
                        "target": "ALL_SINGLE_ALLY",
                        "duration": 99,
                        "removable": False,
                    }
                ],
            }
        ],
    }


def _strike_skill(*, with_burn: bool = False):
    skill = {
        "id": "test_strike",
        "name": "测试·打击",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
    }
    if with_burn:
        skill["apply_states"] = [
            {
                "state_id": "burn",
                "duration": 3,
                "continuous_damage_coefficient": 0.5,
            }
        ]
    return skill


def _general(name, position, *, attack=300, defense=100, speed=100,
             intelligence=100, troops=10000, skill=None, troop_type="BOW"):
    data = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "troop_type": troop_type,
    }
    if skill is not None:
        data["inherent_skill"] = skill
    return data


def _battle(*, commander_skill=None, deputy1_skill=None, deputy2_skill=None,
            skill_owner_position="COMMANDER", max_rounds=3, seed=1,
            commander_preset_loss=6000):
    """skill_owner_position 决定持有乱世奸雄的武将站位（其余位置补普通武将）。

    commander_preset_loss：战前给曹操制造伤兵池，保证治疗有可回复空间；
    只在曹操位于主将位（单位 A1）时生效。
    """

    cao = _general("曹操", skill_owner_position, skill=commander_skill)
    generals_a = []
    for position, deputy_skill in (
        ("COMMANDER", None),
        ("DEPUTY_1", deputy1_skill),
        ("DEPUTY_2", deputy2_skill),
    ):
        if position == skill_owner_position:
            generals_a.append(cao)
        else:
            generals_a.append(_general(f"副{position[-1]}", position, skill=deputy_skill))
    generals_b = [
        _general("敌1", "COMMANDER", troop_type="SHIELD", speed=50),
    ]
    battle = build_battle(
        {
            "max_rounds": max_rounds,
            "teams": [
                {"team_id": "A", "generals": generals_a},
                {"team_id": "B", "generals": generals_b},
            ],
        },
        seed=seed,
    )
    if skill_owner_position == "COMMANDER" and commander_preset_loss:
        cao_unit = battle.context.get_unit("A1")
        battle.systems.troop_system.apply_damage(cao_unit, commander_preset_loss)
    return battle


def _state_events(battle, event_name, state_id, owner_id):
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == event_name
        and event.payload.get("state_id") == state_id
        and event.payload.get("owner_id") == owner_id
    ]


def _pair_jian_xiong_heals(battle, deputy_ids):
    """按事件顺序把【奸雄】治疗与最近一次副将伤害配对。

    伤害实例结算后立刻走吸血通道，因此每个 TROOPS_RECOVERED（来源
    jian_xiong）都应紧跟在其攻击者的一次 DAMAGE_DEALT 之后。
    """

    pairs = []
    pending = None
    for event in battle.context.event_bus.history:
        if event.event_type.name == "DAMAGE_DEALT":
            damage = int(event.payload.get("damage") or 0)
            if event.actor_id in deputy_ids and damage > 0:
                pending = (
                    damage,
                    event.payload.get("source_type"),
                )
        elif event.event_type.name == "TROOPS_RECOVERED":
            if event.payload.get("source_state_id") == "jian_xiong":
                assert pending is not None, "奸雄治疗缺少前置伤害事件"
                pairs.append((pending, int(event.payload.get("actual_recovery") or 0)))
                pending = None
    return pairs


class JianXiongDataTests(unittest.TestCase):
    def test_data_files_declare_cao_cao(self) -> None:
        doc = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )
        general = doc["general_library"][GENERAL_ID]
        self.assertEqual(general["name"], "曹操")
        self.assertEqual(general["faction"], "魏")
        self.assertEqual(general["inherent_skill"], SKILL_ID)

    def test_luan_shi_jian_xiong_definition(self) -> None:
        skill = _real_skill()
        self.assertEqual(skill["type"], "COMMAND")
        battle_start = [
            trigger
            for trigger in skill["triggers"]
            if trigger["event"] == "BATTLE_START"
        ]
        (trigger,) = battle_start
        self.assertEqual(trigger["conditions"], {"owner_position": "COMMANDER"})
        (action,) = trigger["actions"]
        self.assertEqual(action["state_id"], "jian_xiong")
        self.assertEqual(action["rate"], 0.1)
        self.assertEqual(action["target"], "ALL_SINGLE_ALLY")
        self.assertEqual(action["duration"], 99)
        self.assertIs(action["removable"], False)


class JianXiongApplyTests(unittest.TestCase):
    def test_commander_applies_to_deputies_only(self) -> None:
        battle = _battle(
            commander_skill=_jian_xiong_trigger_skill(),
            deputy1_skill=_strike_skill(),
            deputy2_skill=_strike_skill(),
            max_rounds=1,
        )
        battle.run()

        self.assertTrue(_state_events(battle, "STATE_APPLIED", "jian_xiong", "A2"))
        self.assertTrue(_state_events(battle, "STATE_APPLIED", "jian_xiong", "A3"))
        self.assertFalse(_state_events(battle, "STATE_APPLIED", "jian_xiong", "A1"))

    def test_non_commander_does_not_apply(self) -> None:
        battle = _battle(
            commander_skill=_jian_xiong_trigger_skill(),
            deputy1_skill=_strike_skill(),
            deputy2_skill=_strike_skill(),
            skill_owner_position="DEPUTY_1",
            max_rounds=1,
        )
        battle.run()

        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "jian_xiong"
        ]
        self.assertEqual(applied, [])


class JianXiongHealTests(unittest.TestCase):
    def test_deputy_damage_heals_commander_with_ceil(self) -> None:
        battle = _battle(
            commander_skill=_jian_xiong_trigger_skill(),
            deputy1_skill=_strike_skill(),
            deputy2_skill=_strike_skill(),
            max_rounds=3,
        )
        battle.run()

        pairs = _pair_jian_xiong_heals(battle, {"A2", "A3"})
        self.assertTrue(pairs, "副将造成伤害后应为主将恢复兵力")
        for (damage, _source_type), healed in pairs:
            self.assertEqual(healed, math.ceil(damage * 0.1))
            self.assertGreater(healed, 0)

    def test_continuous_damage_also_triggers_heal(self) -> None:
        battle = _battle(
            commander_skill=_jian_xiong_trigger_skill(),
            deputy1_skill=_strike_skill(with_burn=True),
            deputy2_skill=_strike_skill(),
            max_rounds=3,
        )
        battle.run()

        pairs = _pair_jian_xiong_heals(battle, {"A2", "A3"})
        source_types = {source_type for (_, source_type), _ in pairs}
        self.assertIn("CONTINUOUS", source_types, "持续伤害跳伤也应触发奸雄治疗")

    def test_commander_own_damage_does_not_heal(self) -> None:
        battle = _battle(
            commander_skill=_jian_xiong_trigger_skill(),
            deputy1_skill=_strike_skill(),
            deputy2_skill=_strike_skill(),
            max_rounds=2,
        )
        battle.run()

        heals = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "TROOPS_RECOVERED"
            and event.payload.get("source_state_id") == "jian_xiong"
            and event.payload.get("source_id") == "A1"
        ]
        self.assertEqual(heals, [], "曹操自己的伤害不应触发奸雄治疗")


class CeilRatioTests(unittest.TestCase):
    def test_attacker_recovery_ceil_semantics(self) -> None:
        from sgs_v2.battle_core.stage11_attacker_recovery import (
            Stage11AttackerRecoverySystem,
        )
        from sgs_v2.battle_core.stage9_integerization import ExactRatio

        ceil_ratio = Stage11AttackerRecoverySystem._ceil_ratio
        self.assertEqual(ceil_ratio(0, ExactRatio(1, 10)), 0)
        self.assertEqual(ceil_ratio(5, ExactRatio(1, 10)), 1)
        self.assertEqual(ceil_ratio(10, ExactRatio(1, 10)), 1)
        self.assertEqual(ceil_ratio(11, ExactRatio(1, 10)), 2)
        self.assertEqual(ceil_ratio(1000, ExactRatio(28, 100)), 280)


if __name__ == "__main__":
    unittest.main()

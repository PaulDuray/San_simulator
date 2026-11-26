# -*- coding: utf-8 -*-
"""阵法/兵种发动时机（2026-11-16）。

- 阵法效果在引擎 PRE_BATTLE 的 FORMATION 阶段（`PRE_BATTLE_SKILL`）生效，
  早于 COMMAND 阶段，而不是所有战前阶段结束后的 BATTLE_START；
- 纯触发器型阵法不产生空战法记录（战报不出现“目标只有自己、无效果”的行）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena import report as rpt
from sgs_v2.battle_core.events import EventType


def _general(name, *, position="COMMANDER", speed=100, inherent=None,
             skills=None, troop_type=None):
    general = {
        "name": name,
        "position": position,
        "troops": 200000,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 50,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["carried_skills"] = skills
    if troop_type:
        general["troop_type"] = troop_type
    return general


FORMATION = {
    "id": "formation_probe", "type": "FORMATION",
    "applicable_troop_types": ["SPEAR"],
    "target": "SELF",
    "triggers": [
        {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
         "actions": [{"type": "state", "state_id": "insight",
                      "target": "FIXED_ALL_TEAM", "duration": 99,
                      "removable": True}]},
    ],
}

COMMAND = {
    "id": "command_probe", "type": "COMMAND", "target": "SELF",
    "apply_states": [{"state_id": "barrier", "duration": 99,
                      "removable": True}],
}


class FormationTimingTests(unittest.TestCase):
    def _battle(self):
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("阵法携带者", speed=110, troop_type="SPEAR",
                             inherent=FORMATION),
                    _general("指挥携带者", position="DEPUTY_1", speed=105,
                             inherent=COMMAND, troop_type="SPEAR"),
                ]},
                {"generals": [_general("敌人", speed=90)]},
            ],
        }
        return build_battle(parse_config(config), seed=1)

    def test_formation_effect_precedes_command_stage(self) -> None:
        battle = self._build_and_run()
        timeline: list[str] = battle.context.metadata["timeline"]
        self.assertLess(
            timeline.index("insight"), timeline.index("barrier"),
            "阵法效果应在指挥战法之前生效",
        )

    def test_formation_prints_single_activation_note(self) -> None:
        battle = self._build_and_run()
        notes = battle.context.metadata["notes"]
        hits = [n for n in notes if "formation_probe" in n]
        self.assertEqual(len(hits), 1, "阵法只应出现一次发动提示")

    def test_formation_has_no_empty_cast_record(self) -> None:
        battle = self._build_and_run()
        records = [
            r for r in battle.scheduler.records
            if r.skill_id == "formation_probe"
        ]
        self.assertFalse(
            records, "纯触发器型阵法不应产生空战法记录",
        )

    def test_report_has_no_target_self_line(self) -> None:
        battle = self._build_and_run()
        text = rpt.render_report(battle.context, battle.scheduler.records)
        self.assertNotIn("发动【formation_probe】", text)

    def _build_and_run(self):
        battle = self._battle()
        timeline: list[str] = []
        notes: list[str] = []

        def on_applied(event):
            state_id = event.payload.get("state_id")
            if state_id in ("insight", "barrier"):
                timeline.append(state_id)

        def on_note(event):
            notes.append(str(event.payload.get("message")))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.context.event_bus.subscribe(EventType.BATTLE_NOTE, on_note)
        battle.context.metadata["timeline"] = timeline
        battle.context.metadata["notes"] = notes
        battle.run()
        return battle


class TroopSkillStillRunsTests(unittest.TestCase):
    """actions 型兵种（并州突骑）仍按 TROOP 阶段执行静态效果。"""

    def test_troop_actions_apply(self) -> None:
        troop = {
            "id": "troop_probe", "type": "TROOP",
            "required_troop_type": "CAVALRY",
            "special_troop_id": "PROBE_TROOP",
            "target": "FIXED_ALL_TEAM",
            "actions": [
                {"type": "attribute", "target": "FIXED_ALL_TEAM",
                 "attribute": "attack", "mode": "flat", "amount": 25,
                 "duration": 99, "removable": False},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("骑兵", speed=110, troop_type="CAVALRY",
                             inherent=troop),
                ]},
                {"generals": [_general("敌人", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        applied: list = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED, applied.append
        )
        battle.run()
        buffs = [
            e for e in applied
            if e.payload.get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(buffs, "兵种静态 actions 应正常执行")


if __name__ == "__main__":
    unittest.main()


class PreBattleTypeStageTests(unittest.TestCase):
    """战前准备发动阶段由**战法类型**决定：被动 → 阵法 → 兵种 → 指挥。

    不再允许“类型与阶段不一致”的覆盖写法：什么类型就在什么阶段发动。
    """

    @staticmethod
    def _marker(skill_id: str, skill_type: str, state_id: str) -> dict:
        entry = {
            "id": skill_id,
            "type": skill_type,
            "target": "SELF",
            "triggers": [
                {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": state_id,
                              "target": "SELF", "duration": 99,
                              "removable": True}]},
            ],
        }
        if skill_type == "TROOP":
            entry["required_troop_type"] = "SPEAR"
            entry["special_troop_id"] = "PROBE_TROOP"
        if skill_type == "FORMATION":
            entry["applicable_troop_types"] = ["SPEAR"]
        return entry

    def test_passive_and_command_fire_in_type_order(self) -> None:
        passive = self._marker("p_probe", "PASSIVE", "evasion")
        command = self._marker("c_probe", "COMMAND", "barrier")
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", speed=110, troop_type="SPEAR",
                             inherent=command, skills=[passive]),
                ]},
                {"generals": [_general("敌人", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        order: list[str] = []

        def on_applied(event):
            state_id = event.payload.get("state_id")
            if state_id in ("evasion", "barrier"):
                order.append(state_id)

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        self.assertEqual(
            order[:2], ["evasion", "barrier"],
            f"被动应先于指挥，实际 {order[:2]}",
        )

    def test_troop_skill_fires_at_troop_stage_once(self) -> None:
        troop = self._marker("t_probe", "TROOP", "sure_hit")
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", speed=110, troop_type="SPEAR",
                             inherent=troop),
                ]},
                {"generals": [_general("敌人", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        notes: list[str] = []
        battle.context.event_bus.subscribe(
            EventType.BATTLE_NOTE,
            lambda e: notes.append(str(e.payload.get("message"))),
        )
        battle.run()
        hits = [n for n in notes if "t_probe" in n]
        self.assertEqual(len(hits), 1, "兵种战法只应发动一次")

    def test_pre_battle_stage_field_rejected(self) -> None:
        """不允许用 pre_battle_stage 覆盖发动阶段。"""

        from battle_arena.config import ConfigError, parse_skill_spec

        with self.assertRaises(ConfigError):
            parse_skill_spec(
                {
                    "id": "bad_probe", "type": "COMMAND", "target": "SELF",
                    "pre_battle_stage": "TROOP",
                    "apply_states": [
                        {"state_id": "insight", "duration": 1}
                    ],
                },
                "probe",
            )

if __name__ == "__main__":
    unittest.main()

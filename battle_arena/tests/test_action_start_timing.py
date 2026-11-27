# -*- coding: utf-8 -*-
"""行动开始时机（2026-11-16 用户口径）。

- 每回合类战法在**携带者行动开始时**（状态类效果结算之后）发动，不是大回合
  开始时；同时有多个时按 **被动 → 阵法 → 兵种 → 指挥** 排序；
- 锦囊（jin_nang）：战前准备施加全队，持有者行动开始按奇偶回合判定，
  触发后加发动率；来源为主将时额外治疗兵力最低单体。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType


def _general(name, *, position="COMMANDER", speed=100, intelligence=50,
             inherent=None, skills=None, troop_type=None):
    general = {
        "name": name,
        "position": position,
        "troops": 200000,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": intelligence,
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


def _marker(skill_id: str, skill_type: str, state_id: str) -> dict:
    entry = {
        "id": skill_id,
        "type": skill_type,
        "target": "SELF",
        "triggers": [
            {"event": "ACTION_START_SKILLS", "chance": 1.0,
             "actions": [{"type": "state", "state_id": state_id,
                          "target": "SELF", "duration": 5,
                          "removable": True}]},
        ],
    }
    if skill_type == "FORMATION":
        entry["applicable_troop_types"] = ["SPEAR"]
    return entry


class ActionStartTimingTests(unittest.TestCase):
    def test_fires_at_carrier_action_start_not_round_start(self) -> None:
        """触发时点=携带者行动开始（在 UNIT_ACTION_STARTED 之后）。"""

        probe = _marker("marker_probe", "COMMAND", "insight")
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("慢速携带者", speed=50, inherent=probe),
                ]},
                {"generals": [_general("敌人", speed=200)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        timeline: list[tuple[str, str]] = []
        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_STARTED,
            lambda e: timeline.append(("action_start", e.actor_id)),
        )
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: timeline.append(
                ("insight", e.payload.get("owner_id"))
            ) if e.payload.get("state_id") == "insight" else None,
        )
        battle.run()
        first_action = next(
            index for index, item in enumerate(timeline)
            if item[0] == "action_start" and item[1] == "A1"
        )
        insight_index = next(
            index for index, item in enumerate(timeline)
            if item[0] == "insight" and item[1] == "A1"
        )
        self.assertGreater(
            insight_index, first_action,
            "每回合类战法应在携带者行动开始时发动",
        )

    def test_order_is_passive_formation_troop_command(self) -> None:
        """同时满足时按 被动→阵法→兵种→指挥 排序。"""

        # 声明顺序故意打乱：指挥 → 兵种；被动放自带槽。
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general(
                        "携带者",
                        troop_type="SPEAR",
                        inherent=_marker("m_passive", "PASSIVE", "evasion"),
                        skills=[
                            _marker("m_cmd", "COMMAND", "insight"),
                            _marker("m_formation", "FORMATION", "sure_hit"),
                        ],
                    ),
                ]},
                {"generals": [_general("敌人")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        order: list[str] = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: order.append(e.payload.get("state_id"))
            if e.payload.get("state_id")
            in {"insight", "barrier", "sure_hit", "evasion"} else None,
        )
        battle.run()
        expected = ["evasion", "sure_hit", "insight"]
        self.assertEqual(
            order[:3], expected,
            f"应为 被动→阵法→指挥，实际 {order[:3]}",
        )

    def test_same_type_same_trigger_index_does_not_crash(self) -> None:
        """同类型、同触发器序号的两个战法同时满足时不崩溃（2026-11-27 修复）。

        用户给 SP曹操【承天靖世】补了第 0 个触发器（ACTION_START_SKILLS，
        指挥），与默认携带的【桃园结义】（指挥，第 0 个触发器同为该时机）
        在行动开始派发时排序键打平——旧实现的元组末尾是触发器对象，
        退化成比较对象直接抛 TypeError，网页端表现为 500。
        同类型内按声明顺序：战法槽位（自带 → 携带）→ 战法内触发器序号。
        """

        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general(
                        "携带者",
                        inherent=_marker("m_cmd_inherent", "COMMAND", "insight"),
                        skills=[
                            _marker("m_cmd_carried", "COMMAND", "first_strike"),
                        ],
                    ),
                ]},
                {"generals": [_general("敌人")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=1)
        order: list[str] = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: order.append(e.payload.get("state_id"))
            if e.payload.get("state_id") in {"insight", "first_strike"} else None,
        )
        battle.run()
        self.assertEqual(
            order, ["insight", "first_strike"],
            f"同类型应按槽位顺序（自带 → 携带）发动，实际 {order}",
        )

    def test_state_settlement_precedes_skill_trigger(self) -> None:
        """状态类效果（持续伤害结算）先于每回合类战法发动。"""

        marker = _marker("marker_probe", "COMMAND", "insight")
        burn_giver = {
            "id": "burn_giver", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "burn",
                              "continuous_damage_coefficient": 0.1,
                              "target": "FIXED_ALL_ENEMIES",
                              "duration": 3, "removable": True}]},
            ],
        }
        config = {
            "max_rounds": 3,
            "teams": [
                {"generals": [
                    _general("携带者", speed=90, inherent=marker),
                ]},
                {"generals": [_general("纵火者", speed=200, inherent=burn_giver)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        timeline: list[str] = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda e: timeline.append("dot")
            if e.payload.get("source_type") == "CONTINUOUS" else None,
        )
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: timeline.append("skill")
            if e.payload.get("state_id") == "insight" else None,
        )
        battle.run()
        self.assertIn("dot", timeline, "应出现持续伤害结算")
        first_dot = timeline.index("dot")
        first_skill = timeline.index("skill")
        self.assertLess(first_dot, first_skill,
                        "状态类效果应先于每回合类战法发动")


class JinNangTests(unittest.TestCase):
    """锦囊：战前全队施加 + 行动开始奇偶判定 + 主将治疗。"""

    @staticmethod
    def _jin_nang(odd: float, even: float, *, heal: float = 1.0) -> dict:
        return {
            "id": "jinnang_probe", "type": "COMMAND",
            "target": "FIXED_ALL_TEAM",
            "apply_states": [
                {"state_id": "jin_nang",
                 "trigger_chance_odd": odd, "trigger_chance_even": even,
                 "activation_chance_increasement": 1.0,
                 "skip_prepare_chance": 0.35,
                 "commander_skip_prepare_chance": 1.0,
                 "heal_coefficient": heal,
                 "heal_attribute": "INTELLIGENCE",
                 "duration": 99, "removable": True},
            ],
        }

    SELF_DAMAGE = {
        "id": "self_damage_probe", "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "BATTLE_START", "chance": 1.0,
             "actions": [{"type": "damage", "damage_type": "STRATEGY",
                          "coefficient": 1.0, "target": "SELF"}]},
        ],
    }

    def _run(self, skill: dict, *, position="COMMANDER", rounds=1):
        config = {
            "max_rounds": rounds,
            "teams": [
                {"generals": [
                    _general("军师", position=position, speed=110,
                             inherent=skill,
                             skills=[self.SELF_DAMAGE]),
                    _general(
                        "副将",
                        position=(
                            "DEPUTY_1" if position == "COMMANDER"
                            else "DEPUTY_2"
                        ),
                        speed=105,
                        intelligence=100,
                        skills=[self.SELF_DAMAGE],
                    ),
                    _general(
                        "副将二",
                        position=(
                            "DEPUTY_2" if position == "COMMANDER"
                            else "COMMANDER"
                        ),
                        speed=95,
                    ),
                ]},
                {"generals": [_general("敌人", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied: list = []
        healed: list = []
        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, applied.append)
        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, healed.append)
        battle.run()
        return battle, applied, healed

    def test_applied_to_all_team_members_pre_battle(self) -> None:
        _, applied, _ = self._run(self._jin_nang(1.0, 1.0))
        holders = {
            e.payload.get("owner_id")
            for e in applied
            if e.payload.get("state_id") == "jin_nang"
        }
        self.assertEqual(holders, {"A1", "A2", "A3"},
                         "锦囊应在战前施加给全队")

    def test_action_start_grants_activation_up(self) -> None:
        _, applied, _ = self._run(self._jin_nang(1.0, 1.0))
        grants = [
            e for e in applied
            if e.payload.get("state_id") == "arena_activation_up"
            and e.payload.get("source_skill_id") == "jinnang_probe"
        ]
        self.assertTrue(grants, "判定成功后应获得发动率提高")
        self.assertEqual(
            {e.payload.get("owner_id") for e in grants}, {"A1", "A2", "A3"},
            "触发判定按持有者各自进行",
        )

    def test_odd_round_chance_zero_blocks_odd_rounds(self) -> None:
        """奇数回合 0%、偶数回合 100%：奇数回合不应触发。"""

        _, applied, _ = self._run(
            self._jin_nang(0.0, 1.0), rounds=2,
        )
        grants = [
            e for e in applied
            if e.payload.get("state_id") == "arena_activation_up"
            and e.payload.get("source_skill_id") == "jinnang_probe"
        ]
        self.assertTrue(grants, "偶数回合应触发")
        self.assertTrue(
            all(e.round_no % 2 == 0 for e in grants),
            "奇数回合概率 0 时不应触发",
        )

    def test_commander_heals_lowest_troops_ally(self) -> None:
        _, _, healed = self._run(self._jin_nang(1.0, 1.0))
        self.assertTrue(healed, "主将分支应治疗我军兵力最低单体")

    def test_non_commander_does_not_heal(self) -> None:
        _, _, healed = self._run(
            self._jin_nang(1.0, 1.0), position="DEPUTY_1",
        )
        # 非主将来源：锦囊路径不产生治疗（敌方/其它来源的治疗不计）。
        self.assertFalse(
            [e for e in healed if e.payload.get("source_state_id") == "jin_nang"],
            "非主将来源的锦囊不应触发治疗",
        )


if __name__ == "__main__":
    unittest.main()

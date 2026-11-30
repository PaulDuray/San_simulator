# -*- coding:utf-8 -*-
"""承天靖世完整实现回归（v4.33）。

- 受击威慑：实际损兵 ≥ max(100, 6%×最大兵力) 时概率威慑随机敌军（绑定其
  一个非阵法战法并使其失效）；
- 回合末谋略伤害：2-3 人、伤害率 10%+10%×威慑次数、受统率差影响、无视防御；
- 统率守护：自身为主将时前 3 回合我军受到谋略伤害 35% 概率以统率参与
  属性对抗（引擎 ``damage_system`` 补丁，概率常量占位）。
"""

from __future__ import annotations

import copy
import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.data_store import load_data_libraries
from battle_arena.report import render_report
from sgs_v2.battle_core import damage_system as damage_system_module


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


GUARD_STATE_ID = "cheng_tian_guard"
INTIMIDATION_STATE_ID = "intimidation"
CHENG_TIAN_ID = "cheng_tian_jing_shi"


def _real_cheng_tian(
    damage_received_chance: float | None = None,
    intimidation_duration: int | None = None,
    guard_effect_chance: float | None = None,
) -> dict:
    """真实承天靖世数据；可选覆盖受击威慑概率/时长/守护概率（确定性测试用）。"""

    skill = copy.deepcopy(load_data_libraries().skills[CHENG_TIAN_ID])
    if guard_effect_chance is not None:
        for trigger in skill["triggers"]:
            for action in trigger.get("actions", []):
                if action.get("state_id") == GUARD_STATE_ID:
                    action["effect_chance"] = guard_effect_chance
    for trigger in skill["triggers"]:
        if trigger["event"] == "DAMAGE_RECEIVED":
            if damage_received_chance is not None:
                trigger["chance"] = damage_received_chance
                # 同步去掉占位 chance_scaling，保证覆盖后的概率确定生效。
                trigger.pop("chance_scaling", None)
            if intimidation_duration is not None:
                for action in trigger.get("actions", []):
                    if action.get("state_id") == INTIMIDATION_STATE_ID:
                        action["duration"] = intimidation_duration
    return skill


ENEMY_PROBE = {
    "id": "enemy_probe",
    "name": "敌军探针",
    "type": "PASSIVE",
    "target": "SELF",
    "actions": [{"type": "cleanse"}],
}

ENEMY_NUKE = {
    "id": "enemy_nuke",
    "name": "敌军谋略轰炸",
    "type": "ACTIVE",
    "target": "FIXED_ALL_ENEMIES",
    "triggers": [
        {
            "event": "ROUND_END",
            "chance": 1.0,
            "actions": [
                {
                    "type": "damage",
                    "damage_type": "STRATEGY",
                    "coefficient": 1.0,
                    "target": "FIXED_ALL_ENEMIES",
                }
            ],
        }
    ],
}


def _run_battle(*, max_rounds: int, team_a: list[dict], team_b: list[dict],
                skill_library: dict, seed: int = 1,
                guard_chance: float = 0.35):
    # v4.60：守护概率改为数据驱动（守护状态动作的 effect_chance），
    # 不再 monkeypatch 引擎常量。
    for skill in (skill_library or {}).values():
        for trigger in skill.get("triggers", []):
            for action in trigger.get("actions", []):
                if action.get("state_id") == GUARD_STATE_ID:
                    action["effect_chance"] = guard_chance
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


def _applied_state_events(battle, state_id: str):
    """战斗终局会 clear_all_on_battle_end，状态断言走事件历史。"""

    events = []
    for event in battle.context.event_bus.history:
        if (event.event_type.name == "STATE_APPLIED"
                and event.payload.get("state_id") == state_id):
            events.append(event)
    return events


def _damage_events(battle, *, target_id: str | None = None,
                   source_skill_id: str | None = None):
    events = []
    for event in battle.context.event_bus.history:
        if event.event_type.name != "DAMAGE_DEALT":
            continue
        payload = event.payload
        if target_id is not None and event.target_id != target_id:
            continue
        if (source_skill_id is not None
                and payload.get("source_skill_id") != source_skill_id):
            continue
        events.append((event.round_no, float(payload.get("damage") or 0)))
    return events


class ChengTianGuardTests(unittest.TestCase):
    """统率守护：主将时前 3 回合我军全体获得 cheng_tian_guard。

    守护数值类测试使用**只带守护触发器**的承天靖世（v4.57 起威慑会停发
    敌方触发器型战法，会把受击威慑的随机性混进伤害断言）。
    """

    @staticmethod
    def _guard_only_cheng_tian() -> dict:
        skill = copy.deepcopy(_real_cheng_tian())
        skill["triggers"] = [
            trigger
            for trigger in skill["triggers"]
            if trigger["event"] == "PRE_BATTLE_SKILL"
        ]
        return skill

    def test_commander_applies_guard_to_whole_team(self) -> None:
        battle = _run_battle(
            max_rounds=1,
            team_a=[_general("甲", carried_skills=[CHENG_TIAN_ID])],
            team_b=[_general("乙", speed=50)],
            skill_library={CHENG_TIAN_ID: _real_cheng_tian()},
        )
        commander_id = _unit_id(battle, "甲")
        events = _applied_state_events(battle, GUARD_STATE_ID)
        self.assertEqual([e.payload["owner_id"] for e in events], [commander_id])
        self.assertEqual(events[0].payload["duration_actions"], 3)

    def test_deputy_does_not_apply_guard(self) -> None:
        battle = _run_battle(
            max_rounds=1,
            team_a=[
                _general("乙", position="COMMANDER", speed=300),
                _general("甲", position="DEPUTY_1",
                         carried_skills=[CHENG_TIAN_ID]),
            ],
            team_b=[_general("丙", speed=50)],
            skill_library={CHENG_TIAN_ID: _real_cheng_tian()},
        )
        self.assertEqual(_applied_state_events(battle, GUARD_STATE_ID), [])

    def test_guard_reduces_strategy_damage_rounds_1_to_3(self) -> None:
        # 甲智力 300 / 统率 80：守护判定成功时改用统率 80 参与对抗，
        # 防守属性变低 → 受到伤害升高。前 3 回合有守护、第 4 回合起失效。
        team_a = [_general(
            "甲",
            troops=100000,
            defense=80,
            intelligence=300,
            carried_skills=[CHENG_TIAN_ID],
        )]
        team_b = [_general("乙", speed=50, intelligence=500,
                           carried_skills=["enemy_nuke"])]
        library = {
            CHENG_TIAN_ID: self._guard_only_cheng_tian(),
            "enemy_nuke": ENEMY_NUKE,
        }

        def per_round_damage(guard_chance: float) -> dict[int, float]:
            battle = _run_battle(
                max_rounds=5,
                team_a=team_a,
                team_b=team_b,
                skill_library=library,
                seed=7,
                guard_chance=guard_chance,
            )
            rounds: dict[int, float] = {}
            target = _unit_id(battle, "甲")
            for round_no, damage in _damage_events(
                battle, target_id=target, source_skill_id="enemy_nuke"
            ):
                rounds[round_no] = rounds.get(round_no, 0.0) + damage
            return rounds

        guarded = per_round_damage(1.0)
        baseline = per_round_damage(0.0)
        self.assertEqual(len(guarded), 5, "敌方每回合都应造成谋略伤害")
        for round_no in (1, 2, 3):
            self.assertGreater(
                guarded[round_no], baseline[round_no],
                f"第 {round_no} 回合守护判定成功时应改用统率（防守属性更低）",
            )
        for round_no in (4, 5):
            self.assertEqual(
                guarded[round_no], baseline[round_no],
                f"第 {round_no} 回合守护已过期，伤害应与基线一致",
            )

    def test_guard_ignored_when_damage_ignores_defense(self) -> None:
        # 无视防御的谋略伤害不走守护改属性路径（策略 IGNORE_RELEVANT）。
        pierce_nuke = copy.deepcopy(ENEMY_NUKE)
        pierce_nuke["id"] = "pierce_nuke"
        pierce_nuke["triggers"][0]["actions"][0]["ignore_defense"] = True
        team_a = [_general(
            "甲", defense=80, intelligence=300,
            carried_skills=[CHENG_TIAN_ID],
        )]
        team_b = [_general("乙", speed=50, intelligence=500,
                           carried_skills=["pierce_nuke"])]
        library = {
            CHENG_TIAN_ID: self._guard_only_cheng_tian(),
            "pierce_nuke": pierce_nuke,
        }

        def per_round_damage(guard_chance: float) -> dict[int, float]:
            battle = _run_battle(
                max_rounds=2,
                team_a=team_a,
                team_b=team_b,
                skill_library=library,
                seed=11,
                guard_chance=guard_chance,
            )
            rounds: dict[int, float] = {}
            target = _unit_id(battle, "甲")
            for round_no, damage in _damage_events(
                battle, target_id=target, source_skill_id="pierce_nuke"
            ):
                rounds[round_no] = rounds.get(round_no, 0.0) + damage
            return rounds

        self.assertEqual(
            per_round_damage(1.0), per_round_damage(0.0),
            "无视防御时守护改属性不应影响伤害",
        )


class ChengTianIntimidationTests(unittest.TestCase):
    """受击威慑：实际损兵阈值 + 绑定敌军战法。"""

    def test_threshold_met_applies_intimidation_with_binding(self) -> None:
        # 甲兵力 10000 → 阈值 max(100, 600) = 600；乙武力 3000 一击远超。
        battle = _run_battle(
            max_rounds=1,
            team_a=[_general(
                "甲", troops=10000, defense=10,
                carried_skills=[CHENG_TIAN_ID],
            )],
            team_b=[_general("乙", speed=300, attack=3000,
                             carried_skills=["enemy_probe"])],
            skill_library={
                CHENG_TIAN_ID: _real_cheng_tian(damage_received_chance=1.0),
                "enemy_probe": ENEMY_PROBE,
            },
        )
        enemy_id = _unit_id(battle, "乙")
        events = _applied_state_events(battle, INTIMIDATION_STATE_ID)
        self.assertEqual(
            [e.payload["owner_id"] for e in events], [enemy_id],
            "阈值满足 + 概率 1.0 应威慑乙",
        )

    def test_threshold_not_met_no_intimidation(self) -> None:
        # 甲兵力 100000 → 阈值 6000；乙武力 3000 一击不足。
        battle = _run_battle(
            max_rounds=1,
            team_a=[_general(
                "甲", troops=100000, defense=10,
                carried_skills=[CHENG_TIAN_ID],
            )],
            team_b=[_general("乙", speed=300, attack=3000,
                             carried_skills=["enemy_probe"])],
            skill_library={
                CHENG_TIAN_ID: _real_cheng_tian(damage_received_chance=1.0),
                "enemy_probe": ENEMY_PROBE,
            },
        )
        received = [
            damage for _, damage in _damage_events(
                battle, target_id=_unit_id(battle, "甲")
            )
        ]
        self.assertTrue(received, "乙应普攻甲")
        self.assertLess(max(received), 6000, "单次损兵应低于阈值 6000")
        self.assertEqual(
            _applied_state_events(battle, INTIMIDATION_STATE_ID), []
        )

    def test_intimidation_seals_bound_skill_trigger(self) -> None:
        """威慑重写（v4.57）：被绑定战法的触发器不再发动，并出战报提示。"""

        enemy_trigger = {
            "id": "enemy_trig",
            "name": "敌军触发探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "WEAPON",
                            "coefficient": 0.5,
                            "target": "SINGLE_RANDOM_ENEMY",
                        }
                    ],
                }
            ],
        }
        # 威慑时长覆盖为 2：乙第 1 回合普攻甲触发受击威慑后，第 2 回合
        # 乙的行动开始触发器应被停发（时长 1 会在行动开始先到期）。
        battle = _run_battle(
            max_rounds=3,
            team_a=[_general(
                "甲", troops=10000, defense=10, speed=300,
                carried_skills=[CHENG_TIAN_ID],
            )],
            team_b=[_general(
                "乙", troops=100000, speed=100, attack=3000,
                carried_skills=["enemy_trig"],
            )],
            skill_library={
                CHENG_TIAN_ID: _real_cheng_tian(
                    damage_received_chance=1.0, intimidation_duration=2
                ),
                "enemy_trig": enemy_trigger,
            },
            seed=7,
        )
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == INTIMIDATION_STATE_ID
        ]
        self.assertTrue(applied, "受击威慑应施加")
        self.assertEqual(applied[0].payload["bound_skill_id"], "enemy_trig")
        # 第 1 回合的触发发生在普攻（施加威慑）之前，不算违规；封禁期间
        # （第 2 回合，时长 2 到第 3 回合行动开始才到期）触发必须停发。
        fired_rounds = [
            event.round_no
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and event.payload.get("source_skill_id") == "enemy_trig"
        ]
        self.assertEqual(
            [round_no for round_no in fired_rounds if round_no == 2],
            [],
            "威慑存续期间（第 2 回合）被绑定战法的触发器不应发动",
        )
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("因为乙的威慑效果，敌军触发探针无法发动", report)

    def test_enemy_taking_damage_does_not_trigger(self) -> None:
        """受击主体 = 我军全体：敌军受到高伤不触发受击威慑。"""

        ally_nuke = {
            "id": "ally_nuke", "name": "我军轰炸", "type": "ACTIVE",
            "target": "FIXED_ALL_ENEMIES",
            "damage": {"type": "STRATEGY", "coefficient": 20.0},
        }
        battle = _run_battle(
            max_rounds=1,
            team_a=[_general(
                "甲", troops=100000, intelligence=500, speed=300,
                carried_skills=[CHENG_TIAN_ID, "ally_nuke"],
            )],
            team_b=[_general("乙", troops=10000, speed=50)],
            skill_library={
                CHENG_TIAN_ID: _real_cheng_tian(damage_received_chance=1.0),
                "ally_nuke": ally_nuke,
            },
            seed=5,
        )
        # 乙兵力 10000 → 阈值 max(100, 600) = 600
        dealt = _damage_events(
            battle, target_id=_unit_id(battle, "乙"), source_skill_id="ally_nuke"
        )
        self.assertTrue(
            dealt and max(damage for _, damage in dealt) >= 600,
            "敌军应受到高于阈值的伤害",
        )
        self.assertEqual(
            _applied_state_events(battle, INTIMIDATION_STATE_ID), [],
            "敌军受到高伤不应触发我军受击威慑",
        )

    def test_intimidation_count_boosts_round_end_rate(self) -> None:
        # 威慑 1 次 → 伤害率 0.1×(1+1) = 0.2；无威慑 → 0.1。
        base_team_a = [_general(
            "甲", troops=10000, defense=10, speed=150,
            carried_skills=[CHENG_TIAN_ID],
        )]
        base_team_b = [_general(
            "乙", speed=300, attack=3000, intelligence=400,
            carried_skills=["enemy_probe"],
        )]

        def round_end_damage(threshold_met: bool) -> float:
            troops = 10000 if threshold_met else 100000
            team_a = [_general(
                "甲", troops=troops, defense=10, speed=150,
                carried_skills=[CHENG_TIAN_ID],
            )]
            battle = _run_battle(
                max_rounds=1,
                team_a=team_a,
                team_b=base_team_b,
                skill_library={
                    CHENG_TIAN_ID: _real_cheng_tian(
                        damage_received_chance=1.0
                    ),
                    "enemy_probe": ENEMY_PROBE,
                },
                seed=23,
            )
            coefficients = [
                event.payload["coefficient"]
                for event in battle.context.event_bus.history
                if (event.event_type.name == "DAMAGE_DEALT"
                    and event.payload.get("source_skill_id") == CHENG_TIAN_ID)
            ]
            self.assertTrue(coefficients, "回合末谋略伤害应命中乙")
            return coefficients[0]

        boosted = round_end_damage(threshold_met=True)
        baseline = round_end_damage(threshold_met=False)
        self.assertEqual(
            (boosted, baseline), (0.2, 0.1),
            "威慑 1 次后回合末伤害率应从 0.1 提升至 0.2",
        )


if __name__ == "__main__":
    unittest.main()

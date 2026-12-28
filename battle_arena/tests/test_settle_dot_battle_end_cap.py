# -*- coding:utf-8 -*-
"""settle_dot 立即结算按战斗剩余回合封顶（v5.39 P2 口径）。

- ``settle_dot`` 动作新增可选键 ``cap_to_battle_end``（布尔，缺省 false）：
  True 时结算跳数 = min(实例剩余跳数, 目标从当前时点到战斗结束还会
  行动的次数)；战报「剩余 N 回合」用封顶后的数值；缺省 false 与旧口径
  逐字节一致（不写键 = 按实例剩余跳数全额结算）。
- 封顶公式（ActionProgressTracker 引擎不变量：每单位每回合恰有一个
  行动开始机会窗，压制不退还窗口）：
      pending = 本回合行动开始窗口未消耗 ? 1 : 0
      cap = pending + max(0, max_rounds − max(current_round, 1))
  战前（current_round = 0）没有第 0 回合行动，按第 1 回合起算 →
  cap = max_rounds。行动顺序由速度决定，但公式只读「本回合窗口是否已
  消耗」，与先后次序无关。
- 封顶到 0 跳：与剩余 0 跳同口径——不出伤害、不出说明行。
- 状态保留（end_state 语义）不受封顶影响：缺省 False 结算后照常跳伤。
- 结算途中阵亡沿用「阵亡即停」：逐目标循环开头的存活 / 终局守卫
  （v5.38）不变。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.report import render_report
from sgs_v2.battle_core.events import EventType


def _general(name, *, troops=10000, attack=100, defense=100,
             position="COMMANDER", speed=100, inherent=None):
    unit = {
        "name": name, "position": position, "troops": troops,
        "attack": attack, "defense": defense, "speed": speed,
        "intelligence": 100, "star": 3, "advancement": 0,
    }
    if inherent:
        unit["inherent_skill"] = inherent
    return unit


def _flood_skill(duration=8):
    return {
        "id": "flood_cmd", "name": "水淹测试", "type": "COMMAND",
        "target": "FIXED_ALL_ENEMIES",
        "apply_states": [{
            "state_id": "flood", "duration": duration, "removable": True,
            "continuous_damage_coefficient": 1.08,
            "damage_type": "WEAPON",
        }],
    }


def _settle_skill(*, round_no: int, cap=None, end_state=None,
                  event="ROUND_START"):
    action = {
        "type": "settle_dot", "state_id": "flood",
        "target": "FIXED_ALL_ENEMIES",
    }
    if cap is not None:
        action["cap_to_battle_end"] = cap
    if end_state is not None:
        action["end_state"] = end_state
    trigger = {
        "event": event, "chance": 1.0,
        "conditions": {"min_round": round_no, "max_round": round_no},
        "actions": [action],
    }
    if event == "PRE_BATTLE_SKILL":
        trigger.pop("conditions")
    return {
        "id": "settle_cmd", "type": "COMMAND", "target": "SELF",
        "triggers": [trigger],
    }


def _battle(*, carrier_speed=200, target_speed=100, settle_round=3,
            max_rounds=4, duration=8, cap=None, end_state=None,
            event="ROUND_START", target_troops=30000, seed=5):
    config = {
        "max_rounds": max_rounds,
        "teams": [
            {"generals": [
                _general("甲", attack=300, speed=300,
                         inherent=_flood_skill(duration)),
                _general("甲副", position="DEPUTY_1", speed=carrier_speed,
                         inherent=_settle_skill(round_no=settle_round,
                                                cap=cap,
                                                end_state=end_state,
                                                event=event)),
            ]},
            {"generals": [
                _general("丙", troops=target_troops, speed=target_speed),
            ]},
        ],
    }
    return build_battle(parse_config(config), seed=seed)


class _Recorder:
    """收集水攻的结算 / 跳伤伤害、说明行与到期事件。

    分类按伤害身份（v4.53 口径）：立即结算 = 战法伤害（source_type
    SKILL，施加者存活且有战法溯源），正常跳伤 = 持续伤害（CONTINUOUS）。
    """

    def __init__(self, battle) -> None:
        self.battle = battle
        self.settles: list[dict] = []
        self.ticks: list[dict] = []
        self.notes: list[str] = []
        self.expired: list[dict] = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT, self._on_dealt)
        battle.context.event_bus.subscribe(
            EventType.BATTLE_NOTE, self._on_note)
        battle.context.event_bus.subscribe(
            EventType.STATE_EXPIRED, self._on_expired)

    def _on_dealt(self, event) -> None:
        payload = dict(event.payload or {})
        if payload.get("source_state_id") != "flood":
            return
        if str(payload.get("source_type")) == "SKILL":
            self.settles.append(payload)
        else:
            self.ticks.append(payload)

    def _on_note(self, event) -> None:
        message = str((event.payload or {}).get("message", ""))
        if "立即结算" in message:
            self.notes.append(message)

    def _on_expired(self, event) -> None:
        payload = dict(event.payload or {})
        if payload.get("state_id") == "flood":
            self.expired.append(payload)


class CapFormulaUnitTests(unittest.TestCase):
    """封顶公式纯逻辑：直接调执行器助手构造各时点。"""

    def _battle(self, max_rounds=8):
        config = {
            "max_rounds": max_rounds,
            "teams": [
                {"generals": [_general("甲", speed=100)]},
                {"generals": [_general("丙", speed=100)]},
            ],
        }
        return build_battle(parse_config(config), seed=5)

    def _cap(self, battle, *, round_no, acted, max_rounds=8):
        context = battle.context
        context.current_round = round_no
        if acted:
            context.action_progress.mark_action_start("B1", round_no)
        target = context.units["B1"]
        return battle.systems.action_executor \
            ._target_actions_to_battle_end(target)

    def test_formula_matrix(self) -> None:
        battle = self._battle(max_rounds=8)
        cases = [
            # (回合, 目标已行动) -> 期望封顶值
            (0, False, 8),   # 战前：第 1..8 回合各一次
            (3, False, 6),   # 本回合未行动 + 第 4..8 回合
            (3, True, 5),    # 第 4..8 回合
            (8, False, 1),
            (8, True, 0),
        ]
        for round_no, acted, expected in cases:
            with self.subTest(round_no=round_no, acted=acted):
                battle = self._battle(max_rounds=8)
                self.assertEqual(
                    self._cap(battle, round_no=round_no, acted=acted),
                    expected,
                )

    def test_custom_max_rounds(self) -> None:
        battle = self._battle(max_rounds=4)
        self.assertEqual(
            self._cap(battle, round_no=3, acted=False), 2)
        battle = self._battle(max_rounds=4)
        self.assertEqual(
            self._cap(battle, round_no=3, acted=True), 1)


class SettleDotCapConfigTests(unittest.TestCase):
    @staticmethod
    def _config(cap):
        action = {
            "type": "settle_dot", "state_id": "flood",
            "target": "FIXED_ALL_ENEMIES",
        }
        if cap is not None:
            action["cap_to_battle_end"] = cap
        skill = {
            "id": "s1", "type": "COMMAND", "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "actions": [action],
            }],
        }
        return {
            "max_rounds": 2,
            "teams": [
                {"generals": [{
                    "name": "甲", "position": "COMMANDER", "troops": 100,
                    "attack": 100, "defense": 100, "speed": 100,
                    "intelligence": 100, "star": 3, "advancement": 0,
                    "inherent_skill": skill,
                }]},
                {"generals": [{
                    "name": "乙", "position": "COMMANDER", "troops": 100,
                    "attack": 100, "defense": 100, "speed": 90,
                    "intelligence": 100, "star": 3, "advancement": 0,
                }]},
            ],
        }

    def test_cap_parses_into_spec(self) -> None:
        from battle_arena.action_specs import SettleDotActionSpec

        parsed = parse_config(self._config(True))
        spec = parsed.teams[0].generals[0].skills[0].triggers[0].actions[0]
        self.assertIsInstance(spec, SettleDotActionSpec)
        self.assertIs(spec.cap_to_battle_end, True)

    def test_cap_defaults_to_false(self) -> None:
        for cap in (None, False):
            with self.subTest(cap=cap):
                parsed = parse_config(self._config(cap))
                spec = (
                    parsed.teams[0].generals[0]
                    .skills[0].triggers[0].actions[0]
                )
                self.assertIs(spec.cap_to_battle_end, False)

    def test_cap_must_be_bool(self) -> None:
        for raw in (1, "yes", 0):
            with self.subTest(raw=raw):
                with self.assertRaises(ConfigError) as ctx:
                    parse_config(self._config(raw))
                self.assertIn(
                    "cap_to_battle_end 必须为布尔值", str(ctx.exception))


class SettleDotCapBehaviorTests(unittest.TestCase):
    def test_round_start_settle_caps_to_remaining_actions(self) -> None:
        # ROUND_START 阶段结算：本回合所有单位都未行动 →
        # cap = 1 + (4 − 3) = 2；对照缺省局剩余 6 跳。
        battle = _battle(cap=True, settle_round=3, max_rounds=4)
        recorder = _Recorder(battle)
        battle.run()
        self.assertEqual(recorder.notes, [
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 2 回合）"])
        self.assertEqual(len(recorder.settles), 1)
        self.assertAlmostEqual(
            recorder.settles[0]["coefficient"], 1.08 * 2)

        battle_plain = _battle(cap=None, settle_round=3, max_rounds=4)
        recorder_plain = _Recorder(battle_plain)
        battle_plain.run()
        self.assertEqual(recorder_plain.notes, [
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 6 回合）"])
        self.assertAlmostEqual(
            recorder_plain.settles[0]["coefficient"], 1.08 * 6)

    def test_target_already_acted_caps_lower(self) -> None:
        # 携带者慢（50 < 目标 300）：ACTION_START_SKILLS 结算时目标本回合
        # 已行动 → cap = 0 + (4 − 3) = 1。
        battle = _battle(cap=True, carrier_speed=50, target_speed=300,
                         settle_round=3, max_rounds=4,
                         event="ACTION_START_SKILLS")
        recorder = _Recorder(battle)
        battle.run()
        self.assertEqual(recorder.notes, [
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 1 回合）"])
        self.assertAlmostEqual(
            recorder.settles[0]["coefficient"], 1.08 * 1)

    def test_target_not_acted_yet_caps_higher(self) -> None:
        # 携带者快（400 > 目标 60）：结算时目标本回合未行动 →
        # cap = 1 + (4 − 3) = 2。
        battle = _battle(cap=True, carrier_speed=400, target_speed=60,
                         settle_round=3, max_rounds=4,
                         event="ACTION_START_SKILLS")
        recorder = _Recorder(battle)
        battle.run()
        self.assertEqual(recorder.notes, [
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 2 回合）"])
        self.assertAlmostEqual(
            recorder.settles[0]["coefficient"], 1.08 * 2)

    def test_final_round_target_acted_caps_to_zero_skips(self) -> None:
        # 终局回合（4/4）且目标已行动：cap = 0 → 与剩余 0 跳同口径，
        # 不出伤害、不出说明行。
        battle = _battle(cap=True, carrier_speed=50, target_speed=300,
                         settle_round=4, max_rounds=4,
                         event="ACTION_START_SKILLS", duration=8)
        recorder = _Recorder(battle)
        battle.run()
        self.assertEqual(recorder.settles, [])
        self.assertEqual(recorder.notes, [])

    def test_final_round_target_not_acted_settles_one(self) -> None:
        battle = _battle(cap=True, carrier_speed=400, target_speed=60,
                         settle_round=4, max_rounds=4,
                         event="ACTION_START_SKILLS")
        recorder = _Recorder(battle)
        battle.run()
        self.assertEqual(recorder.notes, [
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 1 回合）"])
        self.assertAlmostEqual(
            recorder.settles[0]["coefficient"], 1.08 * 1)

    def test_pre_battle_settle_caps_to_max_rounds(self) -> None:
        # 战前（current_round = 0）结算：目标第 1..8 回合各一次 → cap = 8。
        flood = _flood_skill(duration=99)
        settle = {
            "id": "settle_cmd", "type": "COMMAND", "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [
                    {"type": "settle_dot", "state_id": "flood",
                     "target": "FIXED_ALL_ENEMIES",
                     "cap_to_battle_end": True},
                ],
            }],
        }
        config = {
            "max_rounds": 8,
            "teams": [
                {"generals": [
                    _general("甲", attack=300, speed=300, inherent=flood),
                    _general("甲副", position="DEPUTY_1", speed=200,
                             inherent=settle),
                ]},
                {"generals": [_general("丙", troops=60000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        recorder = _Recorder(battle)
        battle.run()
        self.assertEqual(recorder.notes, [
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 8 回合）"])
        self.assertAlmostEqual(
            recorder.settles[0]["coefficient"], 1.08 * 8)

    def test_capped_damage_lower_than_full_settle(self) -> None:
        battle_capped = _battle(cap=True, settle_round=3, max_rounds=4)
        recorder_capped = _Recorder(battle_capped)
        battle_capped.run()
        battle_full = _battle(cap=None, settle_round=3, max_rounds=4)
        recorder_full = _Recorder(battle_full)
        battle_full.run()
        self.assertGreater(recorder_capped.settles[0]["damage"], 0)
        self.assertGreater(recorder_full.settles[0]["damage"], 0)
        self.assertLess(
            recorder_capped.settles[0]["damage"],
            recorder_full.settles[0]["damage"],
            "封顶 2 跳的伤害应低于全额 6 跳",
        )

    def test_state_kept_and_ticks_continue_after_cap(self) -> None:
        # 缺省 end_state=False：封顶结算后状态保留，之后照常跳伤。
        battle = _battle(cap=True, settle_round=3, max_rounds=4,
                         event="ACTION_START_SKILLS", carrier_speed=400,
                         target_speed=60, target_troops=60000)
        recorder = _Recorder(battle)
        battle.run()
        self.assertEqual(len(recorder.settles), 1)
        self.assertEqual(recorder.expired, [])
        # duration 8 覆盖全场：第 1..4 回合目标行动开始各一跳（含结算
        # 回合本身——封顶只影响结算一笔，不影响之后的正常跳伤）。
        self.assertEqual(len(recorder.ticks), 4, recorder.ticks)
        self.assertTrue(
            all(item["damage"] > 0 for item in recorder.ticks))

    def test_end_state_still_expires_with_cap(self) -> None:
        battle = _battle(cap=True, end_state=True, settle_round=3,
                         max_rounds=4, target_troops=60000)
        recorder = _Recorder(battle)
        battle.run()
        self.assertEqual(len(recorder.settles), 1)
        self.assertEqual(
            [item.get("reason") for item in recorder.expired],
            ["DURATION_EXPIRED"],
        )

    def test_cap_false_report_identical_to_key_absent(self) -> None:
        # 显式 false 与不写键的战报逐字节一致。
        battle_false = _battle(cap=False, settle_round=3, max_rounds=4)
        battle_false.run()
        battle_absent = _battle(cap=None, settle_round=3, max_rounds=4)
        battle_absent.run()
        self.assertEqual(
            render_report(battle_false.context, battle_false.scheduler.records),
            render_report(battle_absent.context,
                          battle_absent.scheduler.records),
        )


if __name__ == "__main__":
    unittest.main()

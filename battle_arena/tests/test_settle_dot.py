# -*- coding:utf-8 -*-
"""settle_dot 立即结算 v4.52/v4.53/v5.40 口径（2026-11-26/27、2026-12-29 用户确认）。

- 剩余跳数 = duration − 已行动次数；持有者本次行动内且状态早于本回合
  施加时再减 1（本回合行动开始那一跳已过去）。
- v5.40：一笔伤害 = 施加时冻结的单跳数值 × 剩余跳数，再对持有者的最终
  减伤只算一次（警戒等不反复触发）；不额外判定会心/奇谋（取施加时判定
  结果）、无随机浮动。冻结数值缺失时回退记录基础值的 fixed_base_damage
  通道（乘区实时、可会心）。
- v4.53（2026-11-27）：伤害身份 = 战法伤害，与正常造成伤害行为一致——
  会心/奇谋/倒戈/攻心等结算行为一致；施加者被俘虏时执行权拒绝（与正常
  战法伤害同口径）。
- ``end_state``（缺省 False）：True 时结算后状态按到期结束（被规避/
  抵御/执行权拒绝也结束）；False 保留状态、照常跳伤。
- 附带锁定引擎修复：刷新持续伤害状态不再丢失冻结数字。
"""

from __future__ import annotations

import json
import math
import unittest
from types import SimpleNamespace

from battle_arena import build_battle
from battle_arena.action_executor import dot_remaining_ticks
from battle_arena.config import ConfigError, parse_config
from battle_arena.report import render_report
from battle_arena.web_data import run_web_battle
from sgs_v2.battle_core.action_progress_tracker import ActionProgressTracker
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.state_instance import StateInstance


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


FLOOD_STATE = {
    "state_id": "flood", "duration": 3, "removable": True,
    "continuous_damage_coefficient": 1.08, "damage_type": "WEAPON",
}


def _flood_skill(**extra):
    skill = {
        "id": "flood_cmd", "name": "水淹测试", "type": "COMMAND",
        "target": "FIXED_ALL_ENEMIES",
        "apply_states": [dict(FLOOD_STATE)],
    }
    skill.update(extra)
    return skill


def _settle_skill(*, round_no: int, end_state: bool | None = None,
                   extra_actions: list | None = None, event: str = "ROUND_START"):
    action = {"type": "settle_dot", "state_id": "flood",
              "target": "FIXED_ALL_ENEMIES"}
    if end_state is not None:
        action["end_state"] = end_state
    actions = list(extra_actions or []) + [action]
    trigger = {
        "event": event, "chance": 1.0,
        "conditions": {"min_round": round_no, "max_round": round_no},
        "actions": actions,
    }
    if event != "ROUND_START":
        trigger.pop("conditions")
    return {
        "id": "settle_cmd", "type": "COMMAND", "target": "SELF",
        "triggers": [trigger],
    }


class _Recorder:
    """收集水攻伤害事件与立即结算战报行的轻量探针。"""

    def __init__(self, battle) -> None:
        self.battle = battle
        self.damages: list[dict] = []
        self.notes: list[str] = []
        self.expired: list[dict] = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT, self._on_dealt)
        battle.context.event_bus.subscribe(EventType.BATTLE_NOTE, self._on_note)
        battle.context.event_bus.subscribe(
            EventType.STATE_EXPIRED, self._on_expired)

    def _on_dealt(self, event) -> None:
        payload = dict(event.payload or {})
        if payload.get("source_state_id") != "flood":
            return
        payload["_round"] = self.battle.context.current_round
        payload["_phase"] = self.battle.context.current_phase
        self.damages.append(payload)

    def _on_note(self, event) -> None:
        message = str((event.payload or {}).get("message", ""))
        if "立即结算" in message:
            self.notes.append(message)

    def _on_expired(self, event) -> None:
        payload = dict(event.payload or {})
        if payload.get("state_id") == "flood":
            self.expired.append(payload)

    @property
    def settle_damages(self) -> list[dict]:
        return [item for item in self.damages if item["_phase"] == "ROUND_START"]

    @property
    def tick_damages(self) -> list[dict]:
        return [item for item in self.damages if item["_phase"] != "ROUND_START"]


def _battle(*, settle_on_deputy: bool = True, settle_round: int = 1,
            end_state: bool | None = None, max_rounds: int = 5,
            weaken_source: bool = False, seed: int = 5,
            extra_source_trigger: dict | None = None,
            holder_inherent: dict | None = None):
    flood_skill = _flood_skill()
    if weaken_source:
        # 削弱打在施加者甲身上；甲速度 300 先于甲副（200）执行触发器。
        flood_skill["triggers"] = [{
            "event": "ROUND_START", "chance": 1.0,
            "conditions": {"min_round": 1, "max_round": 1},
            "actions": [{
                "type": "attribute", "target": "SELF", "attribute": "ATTACK",
                "mode": "percent", "amount": -0.5, "duration": 3,
            }],
        }]
    if extra_source_trigger is not None:
        flood_skill.setdefault("triggers", []).append(extra_source_trigger)
    generals = [_general("甲", attack=300, speed=300, inherent=flood_skill)]
    if settle_on_deputy:
        generals.append(_general(
            "甲副", position="DEPUTY_1", speed=200,
            inherent=_settle_skill(round_no=settle_round, end_state=end_state),
        ))
    config = {
        "max_rounds": max_rounds,
        "teams": [
            {"generals": generals},
            {"generals": [_general("丙", troops=10000)]},
        ],
    }
    if holder_inherent is not None:
        # 由持有者（丙）自己结算：立即结算挂在对手武将身上。
        config["teams"][1]["generals"][0]["inherent_skill"] = holder_inherent
    battle = build_battle(parse_config(config), seed=seed)
    return battle, _Recorder(battle)


class DotRemainingTicksTests(unittest.TestCase):
    """剩余跳数纯函数：duration − 已行动次数，含持有者行动中 −1 与窗口过期。"""

    @staticmethod
    def _instance(*, duration=3, elapsed=0, applied_round=0,
                  first=1, last=3, owner="B1"):
        window = None
        if first is not None:
            from sgs_v2.battle_core.stage10_state_params import (
                PersistentLifecycleWindow,
            )
            window = PersistentLifecycleWindow(
                application_phase="UNIT_ACTION_START",
                application_round=applied_round,
                first_eligible_round=first,
                last_eligible_round=last,
                max_opportunities_per_owner_round=1,
            )
        return StateInstance(
            instance_id="i1", state_id="flood", owner_id=owner,
            source_id="A1", source_skill_id="flood_cmd",
            applied_round=applied_round,
            applied_phase="PRE_BATTLE",
            duration_actions=duration, elapsed_actions=elapsed,
            lifecycle_window=window,
        )

    @staticmethod
    def _context(*, round_no=1, acting=None):
        tracker = ActionProgressTracker()
        if acting is not None:
            tracker.set_current_acting_unit(acting)
        return SimpleNamespace(
            current_round=round_no, action_progress=tracker)

    def test_full_remaining(self) -> None:
        self.assertEqual(
            dot_remaining_ticks(self._context(), self._instance()), 3)

    def test_after_one_tick(self) -> None:
        self.assertEqual(
            dot_remaining_ticks(self._context(), self._instance(elapsed=1)), 2)

    def test_exhausted(self) -> None:
        self.assertEqual(
            dot_remaining_ticks(self._context(), self._instance(elapsed=3)), 0)

    def test_holder_acting_subtracts_current_round_tick(self) -> None:
        context = self._context(round_no=1, acting="B1")
        self.assertEqual(
            dot_remaining_ticks(context, self._instance(duration=1, elapsed=0)),
            0,
            "持有者行动中且状态早于本回合：本回合那一跳已过去，再减 1")

    def test_holder_acting_state_applied_this_round_not_subtracted(self) -> None:
        context = self._context(round_no=1, acting="B1")
        self.assertEqual(
            dot_remaining_ticks(
                context, self._instance(duration=1, elapsed=0, applied_round=1)),
            1,
            "本次行动内刚施加的状态尚未跳过，不减")

    def test_window_expired_is_zero(self) -> None:
        self.assertEqual(
            dot_remaining_ticks(
                self._context(round_no=4), self._instance(first=1, last=3)),
            0)


class SettleDotIntegrationTests(unittest.TestCase):
    def test_full_remaining_settle_and_state_kept(self) -> None:
        battle, rec = _battle(settle_round=1)
        battle.run()
        self.assertEqual(len(rec.settle_damages), 1)
        self.assertEqual(rec.notes, [
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 3 回合）"])
        # end_state 缺省 False：状态保留，3 个回合的跳伤照常。
        self.assertEqual(len(rec.tick_damages), 3)
        self.assertEqual(rec.expired, [])

    def test_settle_after_one_tick_remaining_two(self) -> None:
        battle, rec = _battle(settle_round=2)
        battle.run()
        self.assertEqual(rec.notes, [
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 2 回合）"])
        self.assertEqual(len(rec.settle_damages), 1)
        self.assertEqual(len(rec.tick_damages), 3)

    def test_zero_remaining_during_holder_action_skips(self) -> None:
        # 持有者自己身上的持续 1 回合水攻：自己的行动开始先跳伤（dot 阶段），
        # 随后 skills 阶段的立即结算剩余为 0：不造成伤害、不出战报。
        holder_skill = {
            "id": "self_flood", "type": "COMMAND", "target": "SELF",
            "apply_states": [{
                "state_id": "flood", "duration": 1, "removable": True,
                "continuous_damage_coefficient": 1.08,
                "damage_type": "WEAPON",
            }],
            "triggers": [{
                "event": "ACTION_START_SKILLS", "chance": 1.0,
                "actions": [{"type": "settle_dot", "state_id": "flood",
                             "target": "SELF"}],
            }],
        }
        battle = build_battle(parse_config({
            "max_rounds": 3,
            "teams": [
                {"generals": [_general("甲", speed=300)]},
                {"generals": [_general("丙", troops=10000,
                                       inherent=holder_skill)]},
            ],
        }), seed=5)
        rec = _Recorder(battle)
        battle.run()
        self.assertEqual(rec.notes, [], "剩余 0 跳不应出战报")
        self.assertEqual(
            len(rec.tick_damages),
            1,
            "只有行动开始那一跳；立即结算剩余 0 不造成伤害",
        )

    def test_live_formula_uses_current_source_stats(self) -> None:
        # v5.13 口径反转：一次性结算与逐回合 tick 同源——施加时记录基础
        # 伤害数值，结算不受施加者当前属性变化影响（旧口径「施加者存活
        # 时实时公式」退役）。weaken_source 削弱施加者武力，两局伤害应一致。
        battle_a, rec_a = _battle(settle_round=1)
        battle_a.run()
        battle_b, rec_b = _battle(settle_round=1, weaken_source=True)
        battle_b.run()
        damage_a = rec_a.settle_damages[0]["damage"]
        damage_b = rec_b.settle_damages[0]["damage"]
        self.assertGreater(damage_a, 0)
        self.assertGreater(damage_b, 0)
        self.assertEqual(
            damage_b, damage_a,
            "结算前削弱施加者武力：记录值口径下结算伤害应不变")

    def test_end_state_true_expires_instance(self) -> None:
        battle, rec = _battle(settle_round=1, end_state=True, max_rounds=5)
        battle.run()
        self.assertEqual(len(rec.settle_damages), 1)
        self.assertEqual(len(rec.tick_damages), 0, "状态已结束，不再跳伤")
        self.assertEqual(len(rec.expired), 1)
        self.assertEqual(rec.expired[0].get("reason"), "DURATION_EXPIRED")

    def test_end_state_false_keeps_ticking(self) -> None:
        battle, rec = _battle(settle_round=1, end_state=False, max_rounds=5)
        battle.run()
        self.assertEqual(len(rec.settle_damages), 1)
        self.assertEqual(len(rec.tick_damages), 3)
        self.assertEqual(rec.expired, [])

    def test_damage_type_follows_state_record(self) -> None:
        battle, rec = _battle(settle_round=1)
        battle.run()
        self.assertEqual(rec.settle_damages[0].get("damage_type"), "WEAPON")
        self.assertEqual(rec.tick_damages[0].get("damage_type"), "WEAPON")

    def test_report_text_contains_exact_line(self) -> None:
        battle, rec = _battle(settle_round=1)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertIn(
            "甲 的【水淹测试】立即结算了 丙 的水攻（剩余 3 回合）", text)
        self.assertIn("的【水淹测试】对 丙 造成", text)

    def test_dead_source_falls_back_to_frozen_number(self) -> None:
        # 甲副（副将）第 1 回合自尽；主将甲第 2 回合立即结算退回
        # 「状态记录数字 × 剩余跳数」。注意：①阵亡者必须是副将（主将阵亡
        # 直接判负锁存，后续动作全部跳过）；②结算放在第 2 回合——
        # ROUND_START 触发器按技能注册顺序派发，同回合里先注册的甲会先于
        # 甲副的自尽执行，测不到阵亡退路。
        flood = _flood_skill(triggers=[{
            "event": "ROUND_START", "chance": 1.0,
            "conditions": {"min_round": 1, "max_round": 1},
            "actions": [{
                "type": "damage", "target": "SELF",
                "damage_type": "WEAPON", "coefficient": 99,
            }],
        }])
        settle = _settle_skill(round_no=2)
        captured: dict = {}
        battle = build_battle(parse_config({
            "max_rounds": 4,
            "teams": [
                {"generals": [
                    _general("甲", speed=100, inherent=settle),
                    _general("甲副", position="DEPUTY_1", speed=200,
                             inherent=flood),
                ]},
                {"generals": [_general("丙", troops=10000)]},
            ],
        }), seed=5)

        def on_round(event) -> None:
            # 第 1 回合开始时状态已施加（战前）、甲副尚未自尽（触发器随后）。
            if battle.context.current_round != 1:
                return
            for inst in battle.context.states.find(
                    owner_id="B1", state_id="flood"):
                basis = inst.runtime_params.frozen_damage_basis
                captured["frozen"] = getattr(basis, "base_damage_at_application", None)
                captured["tick"] = getattr(basis, "tick_damage_at_application", None)

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED, on_round)
        rec = _Recorder(battle)
        battle.run()
        frozen = captured.get("frozen")
        tick = captured.get("tick")
        self.assertIsNotNone(frozen, "施加时应已记录基础伤害数值")
        self.assertIsNotNone(tick, "v5.40：施加时应已冻结完整单跳数值")
        self.assertEqual(
            battle.context.get_unit("A2").troops, 0, "甲副应已自尽")
        self.assertEqual(
            len(rec.settle_damages), 1,
            "施加者已阵亡：冻结数值通道（validate 放宽），仍应结算一笔")
        # v5.40：原锚定「记录基础值 × 剩余跳数系数 × 实时乘区（浮动区间
        # 内）」，改为「冻结数值 × 剩余跳数，再过一次持有者最终减伤」
        #（用户口径）——持有者无最终减伤状态时与 ceil(冻结单跳 × 剩余 2)
        # 精确相等，无随机浮动、不额外掷会心/奇谋。
        damage = rec.settle_damages[0]["damage"]
        self.assertGreater(damage, 0)
        self.assertEqual(
            damage, math.ceil(tick * 2),
            f"立即结算 = 冻结单跳数值 × 剩余 2 跳：damage={damage} tick={tick}")
        self.assertTrue(
            any("剩余 2 回合" in note for note in rec.notes),
            f"退回口径也应出战报行：{rec.notes}")


class SettleIdentityTests(unittest.TestCase):
    """v4.53：立即结算 = 战法伤害身份，与正常造成伤害行为一致（用户口径）。"""

    @staticmethod
    def _identity_battle(*, damage_type="WEAPON", source_states=(),
                         enemy_skill=None, end_state=None, settle_round=2,
                         seed=5):
        flood = {
            "id": "flood_cmd", "name": "水淹测试", "type": "COMMAND",
            "target": "FIXED_ALL_ENEMIES",
            "apply_states": [{
                "state_id": "flood", "duration": 3, "removable": True,
                "continuous_damage_coefficient": 1.08,
                **({"damage_type": damage_type} if damage_type else {}),
            }],
        }
        if source_states:
            flood["triggers"] = [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "target": "SELF", **s}
                            for s in source_states],
            }]
        settle = {
            "id": "settle_cmd", "type": "COMMAND", "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "conditions": {"min_round": settle_round,
                               "max_round": settle_round},
                "actions": [{"type": "settle_dot", "state_id": "flood",
                             "target": "SINGLE_DETERMINISTIC_ENEMY",
                             **({"end_state": end_state}
                                if end_state is not None else {})}],
            }],
        }
        config = {"max_rounds": 3, "teams": [
            {"generals": [
                _general("甲", attack=300, speed=300, inherent=flood),
                _general("甲副", position="DEPUTY_1", speed=200,
                         inherent=settle),
            ]},
            {"generals": [
                _general("丙", troops=20000, inherent=enemy_skill),
            ]},
        ]}
        return build_battle(parse_config(config), seed=seed)

    @staticmethod
    def _enemy_wound_skill(*, capture=False):
        """敌方主将第 1 回合开始打甲一拳（让施加者带伤）；可选同时俘虏甲。"""
        actions = [{"type": "group",
                    "target": [{"target": "SINGLE_RANDOM_ENEMY", "count": 1,
                                "priority_names": ["甲"]}],
                    "actions": [{"type": "damage", "damage_type": "WEAPON",
                                 "coefficient": 1.0}]}]
        if capture:
            actions.append({"type": "group",
                            "target": [{"target": "SINGLE_RANDOM_ENEMY",
                                        "count": 1,
                                        "priority_names": ["甲"]}],
                            "actions": [{"type": "state",
                                         "state_id": "capture",
                                         "duration": 99}]})
        return {"id": "enemy_cmd", "type": "COMMAND", "target": "SELF",
                "triggers": [{"event": "ROUND_START", "chance": 1.0,
                              "conditions": {"min_round": 1, "max_round": 1},
                              "actions": actions}]}

    @staticmethod
    def _collect_settle_damage(battle):
        """返回 {目标: 伤害}（仅结算时机 = ROUND_START 阶段的水攻伤害）。"""

        found: dict[str, int] = {}

        def on_dealt(event) -> None:
            payload = dict(event.payload or {})
            if (payload.get("source_state_id") == "flood"
                    and battle.context.current_phase == "ROUND_START"):
                found[event.target_id] = int(payload.get("damage") or 0)

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
        return found

    def test_settle_triggers_crit(self) -> None:
        # v5.40：原锚定「立即结算实时掷会心、结算伤害显著提高」，改为
        # 「立即结算不额外判定会心/奇谋——取施加时判定结果」（用户口径）。
        # 本用例会心状态在 apply_states（灼烧施加）之后的触发器里施加，
        # 冻结数值不含会心 → 结算伤害与无会心对照完全一致。施加时已带
        # 会心的放大由 tests/test_dot_freeze_v540.py 锁定。
        damage: dict = {}

        def run(*, with_crit: bool):
            states = ([{"state_id": "critical", "effect_chance": 1.0,
                        "duration": 99}] if with_crit else [])
            battle = self._identity_battle(source_states=states)
            found = self._collect_settle_damage(battle)
            battle.run()
            damage[with_crit] = found.get("B1")

        run(with_crit=False)
        run(with_crit=True)
        self.assertGreater(damage[False], 0)
        self.assertEqual(
            damage[True], damage[False],
            f"立即结算不应额外掷会心：{damage}")

    def test_settle_triggers_strategy_crit(self) -> None:
        # v5.40：原锚定「立即结算实时掷奇谋、结算伤害显著提高」，改为
        # 「立即结算不额外判定会心/奇谋——取施加时判定结果」（用户口径）。
        damage: dict = {}

        def run(*, with_crit: bool):
            states = ([{"state_id": "strategy_critical", "effect_chance": 1.0,
                        "duration": 99}] if with_crit else [])
            battle = self._identity_battle(damage_type=None,
                                           source_states=states)
            found = self._collect_settle_damage(battle)
            battle.run()
            damage[with_crit] = found.get("B1")

        run(with_crit=False)
        run(with_crit=True)
        self.assertGreater(damage[False], 0)
        self.assertEqual(
            damage[True], damage[False],
            f"立即结算不应额外掷奇谋：{damage}")

    def test_settle_triggers_weapon_lifesteal(self) -> None:
        # 施加者先带伤（第 1 回合被敌人打），第 2 回合结算时倒戈按比例回复。
        battle = self._identity_battle(
            source_states=[{"state_id": "weapon_lifesteal", "rate": 0.5,
                            "duration": 99}],
            enemy_skill=self._enemy_wound_skill(),
        )
        recovered: dict = {}

        def on_healed(event) -> None:
            payload = dict(event.payload or {})
            if (event.target_id == "A1"
                    and battle.context.current_phase == "ROUND_START"
                    and payload.get("source_state_id") == "weapon_lifesteal"):
                recovered.setdefault(battle.context.current_round, 0)
                recovered[battle.context.current_round] += int(
                    payload.get("actual_recovery") or 0)

        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_healed)
        battle.run()
        self.assertGreater(
            recovered.get(2, 0), 0,
            f"结算伤害应触发倒戈回复（施加者已带伤）：{recovered}")

    def test_settle_triggers_strategy_lifesteal(self) -> None:
        battle = self._identity_battle(
            damage_type=None,
            source_states=[{"state_id": "strategy_lifesteal", "rate": 0.5,
                            "duration": 99}],
            enemy_skill=self._enemy_wound_skill(),
        )
        recovered: dict = {}

        def on_healed(event) -> None:
            payload = dict(event.payload or {})
            if (event.target_id == "A1"
                    and battle.context.current_phase == "ROUND_START"
                    and payload.get("source_state_id") == "strategy_lifesteal"):
                recovered.setdefault(battle.context.current_round, 0)
                recovered[battle.context.current_round] += int(
                    payload.get("actual_recovery") or 0)

        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_healed)
        battle.run()
        self.assertGreater(
            recovered.get(2, 0), 0,
            f"结算伤害应触发攻心回复（施加者已带伤）：{recovered}")

    def test_capture_denies_settlement(self) -> None:
        # 施加者第 1 回合被俘虏：第 2 回合结算被执行权拒绝——无伤害、无
        # 说明行（与正常战法伤害同口径）；end_state=true 时状态照样结束。
        for end_state in (None, True):
            with self.subTest(end_state=end_state):
                battle = self._identity_battle(
                    enemy_skill=self._enemy_wound_skill(capture=True),
                    end_state=end_state,
                )
                recorder = _Recorder(battle)
                battle.run()
                self.assertEqual(recorder.settle_damages, [],
                                 "施加者被俘虏：结算伤害应被拒绝")
                self.assertEqual(
                    [note for note in recorder.notes if "立即结算" in note],
                    [], "拒绝时不出说明行")
                expired = [
                    item for item in recorder.expired
                    if item.get("reason") == "DURATION_EXPIRED"
                ]
                if end_state:
                    self.assertEqual(
                        len(expired), 1,
                        "end_state=true：被拒绝也照常结束状态")
                else:
                    self.assertEqual(
                        expired, [], "end_state=false：状态保留")

    def test_settle_damage_source_type_is_skill(self) -> None:
        battle = self._identity_battle()
        source_types: list[str] = []

        def on_dealt(event) -> None:
            payload = dict(event.payload or {})
            if (payload.get("source_state_id") == "flood"
                    and battle.context.current_phase == "ROUND_START"):
                source_types.append(str(payload.get("source_type")))

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
        battle.run()
        self.assertEqual(source_types, ["SKILL"])

    def test_damage_received_source_type_filter_matches_skill(self) -> None:
        def run(source_types):
            trigger = {"event": "DAMAGE_RECEIVED", "chance": 1.0,
                       "actions": [{"type": "state", "target": "SELF",
                                    "state_id": "first_strike",
                                    "duration": 1}]}
            if source_types is not None:
                trigger["conditions"] = {"damage_source_types": source_types}
            enemy = {"id": "recv_cmd", "type": "PASSIVE",
                     "triggers": [trigger]}
            battle = self._identity_battle(enemy_skill=enemy)
            marks: list[tuple[int, str]] = []

            def on_applied(event) -> None:
                payload = dict(event.payload or {})
                if (payload.get("state_id") == "first_strike"
                        and event.target_id == "B1"):
                    marks.append((battle.context.current_round,
                                  str(battle.context.current_phase)))

            battle.context.event_bus.subscribe(
                EventType.STATE_APPLIED, on_applied)
            battle.run()
            # 结算发生在 ROUND_START 阶段；正常跳伤在 UNIT_ACTION_START
            # （跳伤仍是持续伤害身份，会命中 CONTINUOUS 过滤）。
            return [item for item in marks if item[1] == "ROUND_START"]

        self.assertEqual(
            run(["SKILL"]), [(2, "ROUND_START")],
            "结算伤害身份为战法：SKILL 过滤在结算时命中")
        self.assertEqual(
            run(["CONTINUOUS"]), [],
            "结算伤害身份不再是持续伤害：CONTINUOUS 过滤在结算时不命中"
            "（正常跳伤命中不计入）")


class RefreshKeepsFrozenNumberTests(unittest.TestCase):
    def test_refresh_preserves_fixed_final_damage(self) -> None:
        # 第 2 回合对已持有水攻的目标再次施加水攻（刷新路径）：修复前
        # fixed_final_damage 被未冻结基座覆盖成 None。
        reapply_skill = _flood_skill(triggers=[{
            "event": "ROUND_START", "chance": 1.0,
            "conditions": {"min_round": 2, "max_round": 2},
            "actions": [{
                "type": "state", "state_id": "flood", "duration": 3,
                "removable": True, "continuous_damage_coefficient": 1.08,
                "damage_type": "WEAPON", "target": "FIXED_ALL_ENEMIES",
            }],
        }])
        battle = build_battle(parse_config({
            "max_rounds": 4,
            "teams": [
                {"generals": [_general("甲", attack=300, speed=300,
                                       inherent=reapply_skill)]},
                {"generals": [_general("丙", troops=10000)]},
            ],
        }), seed=5)
        seen: dict[int, object] = {}

        def on_round(event) -> None:
            current = battle.context.current_round
            if current in seen:
                return
            for inst in battle.context.states.find(
                    owner_id="B1", state_id="flood"):
                basis = inst.runtime_params.frozen_damage_basis
                seen[current] = getattr(basis, "base_damage_at_application", "missing")

        battle.context.event_bus.subscribe(
            EventType.ROUND_STARTED, on_round)
        battle.run()
        self.assertIsNotNone(
            seen.get(1), "初次施加（战前）应有冻结数字")
        self.assertIsNotNone(
            seen.get(3),
            f"刷新后（第 2 回合再施加）冻结数字不应丢失，实际：{seen}")


class SettleDotConfigTests(unittest.TestCase):
    def test_rejects_non_dot_state(self) -> None:
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [{
                    "name": "甲", "position": "COMMANDER", "troops": 100,
                    "attack": 100, "defense": 100, "speed": 100,
                    "intelligence": 100, "star": 3, "advancement": 0,
                    "inherent_skill": {
                        "id": "bad_settle", "type": "COMMAND",
                        "target": "SELF",
                        "triggers": [{
                            "event": "ROUND_START", "chance": 1.0,
                            "actions": [{
                                "type": "settle_dot", "state_id": "weakness",
                            }],
                        }],
                    },
                }]},
                {"generals": [{
                    "name": "乙", "position": "COMMANDER", "troops": 100,
                    "attack": 100, "defense": 100, "speed": 90,
                    "intelligence": 100, "star": 3, "advancement": 0,
                }]},
            ],
        }
        with self.assertRaises(ConfigError) as ctx:
            parse_config(config)
        self.assertIn("持续伤害状态", str(ctx.exception))

    def test_end_state_must_be_bool(self) -> None:
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [{
                    "name": "甲", "position": "COMMANDER", "troops": 100,
                    "attack": 100, "defense": 100, "speed": 100,
                    "intelligence": 100, "star": 3, "advancement": 0,
                    "inherent_skill": {
                        "id": "bad_settle", "type": "COMMAND",
                        "target": "SELF",
                        "triggers": [{
                            "event": "ROUND_START", "chance": 1.0,
                            "actions": [{
                                "type": "settle_dot", "state_id": "flood",
                                "end_state": "yes",
                            }],
                        }],
                    },
                }]},
                {"generals": [{
                    "name": "乙", "position": "COMMANDER", "troops": 100,
                    "attack": 100, "defense": 100, "speed": 90,
                    "intelligence": 100, "star": 3, "advancement": 0,
                }]},
            ],
        }
        with self.assertRaises(ConfigError) as ctx:
            parse_config(config)
        self.assertIn("end_state", str(ctx.exception))


class RealShuiYanQiJunTests(unittest.TestCase):
    def test_real_data_reports_settlement(self) -> None:
        # 用剥掉宝物等用户动态配置的临时数据副本：真实 general_config 的
        # 兵种宝物会改变 SP关羽的适性与走向，避免测试依赖用户数据状态。
        import shutil
        import tempfile
        from pathlib import Path

        from battle_arena.web_data import DATA_DIR, build_catalog

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        data_dir = Path(temp_dir.name) / "data"
        shutil.copytree(DATA_DIR, data_dir)
        config_path = data_dir / "general_config.json"
        document = json.loads(config_path.read_text(encoding="utf-8"))
        for entry in (document.get("general_configs") or {}).values():
            if isinstance(entry, dict):
                entry["troop_treasure"] = None
                entry["troop_treasure_slot"] = None
        config_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        catalog = build_catalog(data_dir)
        result = run_web_battle({
            "seed": 7, "max_rounds": 15, "max_command_cost": 99,
            "teams": [
                {"generals": [
                    {"uid": "sp_guan_yu", "troops": 8000},
                    {"uid": "sp_ma_chao", "troops": 8000},
                    {"uid": "sp_huangfu_song", "troops": 8000},
                ]},
                {"generals": [
                    {"uid": "jia_xu", "troops": 8000},
                    {"uid": "sp_guo_jia", "troops": 8000},
                    {"uid": "sp_xun_yu", "troops": 8000},
                ]},
            ],
        }, catalog=catalog)
        self.assertTrue(result["ok"], result.get("error"))
        report = result["result"]["report_text"]
        # 只验证真实数据链路能跑通（水淹七军 出现在战报中）；
        # 立即结算的 cast 3+ 门槛依赖战斗走向与用户养成数据，详细行为由内联用例覆盖。
        self.assertIn("水淹七军", report)


if __name__ == "__main__":
    unittest.main()

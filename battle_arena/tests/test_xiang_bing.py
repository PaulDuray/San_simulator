# -*- coding:utf-8 -*-
"""象兵（兵种战法）、伤害延后结算与蛮族标签（v4.45）。

用户口径（2026-11-24）：
- 将受到伤害的 50% 延后于 3 回合内逐步结算：延后条目是最终减伤序列里的一条
  （兵种档），走到它时按**当时的伤害值**拆出 50%；排在它后面的最终减伤只
  作用于即时结算的剩余部分，不再削减延后部分。
- 拆出量在拆分时定格（向上取整）；持有者随后 3 次行动开始时各结算一期，
  每期 = ceil(记账额 × 结算系数 ÷ 3)，结算系数 = 1 − 20% − 蛮族加成。
- 蛮族统领（携带者本人为蛮族）时，部队每多 1 名蛮族武将再降 10%
  （按阵容计，阵亡仍算）。
- 延后结算走“非伤害扣兵”通道：不经伤害管线、不吃任何增减伤、不发布
  DAMAGE_DEALT，100% 进伤兵池；持有者阵亡 / 战斗结束时未结算部分作废。
- 自身灼烧时，行动开始获得 50% 群攻及混乱（灼烧在本次行动开始到期则不算）。
- 攻城值 / 行军速度属战略层属性，不建模。
"""

from __future__ import annotations

import json
import re
import unittest
from fractions import Fraction
from math import ceil
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.deferred_damage import BARBARIANS_KEY, LEDGER_KEY, pending_total
from battle_arena.runner import simulate
from battle_arena.web_data import build_battle_config, load_catalog, run_web_battle
from sgs_v2.battle_core.events import EventType

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
OFFICIAL_TEXT = (
    "将骑兵进阶为横行无忌的象兵：部队基础攻城值提高25%但行军速度降低50%，"
    "将受到伤害的50%延后于3回合内逐步结算，且结算伤害降低20%，"
    "自身灼烧时，获得50%群攻及混乱；若蛮族统领，部队每多1名蛮族武将结算的伤害额外降低10%"
)


def _library():
    root = json.loads((DATA_DIR / "skills.json").read_text(encoding="utf-8"))
    return root["skill_library"]["xiang_bing"], root["special_states"]["xiang_bing"]


XIANG_SKILL, XIANG_STATE = _library()
INSTALLMENTS = 3
COEFFICIENT = Fraction(4, 5)  # 1 − 结算伤害降低 20%
BONUS = Fraction(1, 10)       # 蛮族统领：每多 1 名蛮族武将

CAPTURE_PATTERN = re.compile(
    r"^(?P<name>.+?) 的象兵将 (?P<amount>\d+) 点伤害延后结算"
    r"（分 (?P<installments>\d+) 期，每期 (?P<per>\d+) 点，待结算 (?P<pending>\d+) 点）$"
)
SETTLE_PATTERN = re.compile(
    r"^(?P<name>.+?) 的象兵延后伤害结算，损失 (?P<loss>\d+) 点兵力（(?P<tail>.+)）$"
)


def _per_installment(amount: int, coefficient: Fraction = COEFFICIENT) -> int:
    return ceil(Fraction(amount) * coefficient / INSTALLMENTS)


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
        "troop_type": "CAVALRY", "carried_skills": [],
    }
    general.update(extra)
    return general


def _striker(**extra):
    """甲：先手的普攻手（武力 1000）。"""
    return _general("甲", speed=300, attack=1000, **extra)


BURN = {
    "id": "freeze_burn", "type": "PASSIVE", "target": "FIXED_ALL_ENEMIES",
    "apply_states": [{
        "state_id": "burn", "continuous_damage_coefficient": 5.0,
        "expires_round": 2,
    }],
}

CLEAVE_ONLY_STATE = {
    "name": "象兵", "side": "buff",
    "effects": [
        XIANG_STATE["effects"][0],
        {"kind": "states_while_state", "while_state": "burn",
         "states": [{"state_id": "cleave", "rate": 0.5, "target": "SELF",
                     "duration": 1, "removable": False}]},
    ],
}


class _Log:
    """订阅先于 battle.run：收集伤害、状态、战报备注与伤兵池快照。"""

    def __init__(self, battle):
        self.context = battle.context
        self.damage = []      # (回合, 来源, 目标, 伤害, source_type, source_skill_id)
        self.states = []      # (回合, 持有者, state_id, source_skill_id)
        self.notes = []       # (回合, actor_id, 文本)
        self.wounded_deltas = []  # 每次延后结算扣兵对应的伤兵池增量
        self._wounded = {}
        bus = battle.context.event_bus
        bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda e: self._on_damage(e),
        )
        bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: self.states.append((
                e.round_no, e.payload.get("owner_id"), e.payload.get("state_id"),
                e.payload.get("source_skill_id"),
            )),
        )
        bus.subscribe(
            EventType.BATTLE_NOTE,
            lambda e: self._on_note(e),
        )

    def _snapshot(self, unit_id):
        unit = self.context.units.get(unit_id)
        if unit is not None:
            self._wounded[unit_id] = unit.wounded_troops

    def _on_damage(self, event) -> None:
        self.damage.append((
            event.round_no, event.actor_id, event.target_id,
            int(event.payload.get("damage") or 0),
            event.payload.get("source_type"), event.payload.get("source_skill_id"),
        ))
        self._snapshot(event.target_id)

    def _on_note(self, event) -> None:
        message = str(event.payload.get("message") or "")
        self.notes.append((event.round_no, event.actor_id, message))
        if SETTLE_PATTERN.match(message):
            unit = self.context.units.get(event.target_id)
            before = self._wounded.get(event.target_id)
            if unit is not None and before is not None:
                self.wounded_deltas.append(unit.wounded_troops - before)
            self._snapshot(event.target_id)

    def captures(self, name):
        """「X 的象兵将 N 点伤害延后结算」行 → [(记账额, 期数, 每期, 待结算)]。"""
        rows = []
        for _round, _actor, message in self.notes:
            match = CAPTURE_PATTERN.match(message)
            if match and match.group("name") == name:
                rows.append(tuple(int(match.group(key)) for key in
                                  ("amount", "installments", "per", "pending")))
        return rows

    def settlements(self, name):
        """「X 的象兵延后伤害结算」行 → [(回合, 损失, 备注)]。"""
        rows = []
        for round_no, _actor, message in self.notes:
            match = SETTLE_PATTERN.match(message)
            if match and match.group("name") == name:
                rows.append((round_no, int(match.group("loss")), match.group("tail")))
        return rows

    def hits(self, attacker_id, target_id, source_type="NORMAL_ATTACK"):
        return [row[3] for row in self.damage
                if row[1] == attacker_id and row[2] == target_id
                and row[4] == source_type]


def _config(teams, *, max_rounds=3, state=XIANG_STATE, library=None):
    return {
        "max_rounds": max_rounds,
        "teams": [{"generals": team} for team in teams],
        "skill_library": library if library is not None else {"xiang_bing": XIANG_SKILL},
        "special_states": {} if state is None else {"xiang_bing": state},
    }


def _run(teams, *, seed=5, **kwargs):
    battle = build_battle(parse_config(_config(teams, **kwargs)), seed=seed)
    log = _Log(battle)
    battle.run()
    return battle, log


def _duel(holder, striker=None, *, seed=5, max_rounds=3, **kwargs):
    """1v1：甲（A1，先手普攻）打乙（B1，携带象兵）。"""
    return _run([[striker if striker is not None else _striker()], [holder]],
                seed=seed, max_rounds=max_rounds, **kwargs)


class XiangBingDataTests(unittest.TestCase):
    """真实数据：skills.json / skill_config.json / generals.json 的象兵与蛮族条目。"""

    def test_skill_is_a_cavalry_troop_skill_applied_before_battle(self) -> None:
        skill = XIANG_SKILL
        self.assertEqual((skill["name"], skill["type"]), ("象兵", "TROOP"))
        self.assertEqual(skill["required_troop_type"], "CAVALRY")
        self.assertEqual(skill["target"], "FIXED_ALL_TEAM")
        self.assertEqual(skill["triggers"], [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [{"type": "state", "state_id": "xiang_bing",
                         "target": "FIXED_ALL_TEAM", "duration": 99, "removable": False}],
        }])
        # v4.65：source 已迁入 skill_config.json
        self.assertEqual(
            json.loads(
                (DATA_DIR / "skill_config.json").read_text(encoding="utf-8")
            )["skills"]["xiang_bing"]["source"],
            "sanzhan_official",
        )
        # 2026-12-20 用户手改数据，期望跟随：notes 已由用户删除，不重建——
        # 「攻城值 / 行军速度不建模」的事实镜像在
        # Guide/暂未实现部分/三战官方战法暂未实现机制.md 近似表（🟡 象兵行），
        # 这里只断言 notes 不再包含该说明（无该键或不含该文本均可）。
        notes = skill.get("notes") or []
        self.assertFalse(
            any("攻城" in note and "行军" in note and "不建模" in note
                for note in notes),
            "notes 已删除，不应再包含攻城 / 行军不建模说明",
        )

    def test_special_state_definition(self) -> None:
        self.assertEqual(XIANG_STATE["name"], "象兵")
        self.assertEqual(XIANG_STATE["side"], "buff")
        deferral, linkage = XIANG_STATE["effects"]
        self.assertEqual(
            deferral,
            {"kind": "damage_deferral", "rate": 0.5, "installments": 3,
             "reduction": 0.2, "barbarian_bonus": 0.1},
        )
        self.assertEqual(linkage["kind"], "states_while_state")
        self.assertEqual(linkage["while_state"], "burn")
        self.assertEqual(linkage["states"], [
            {"state_id": "cleave", "rate": 0.5, "target": "SELF",
             "duration": 1, "removable": False},
            {"state_id": "confusion", "target": "SELF",
             "duration": 1, "removable": False},
        ])

    def test_skill_config_description_is_the_official_text(self) -> None:
        config = json.loads((DATA_DIR / "skill_config.json").read_text(encoding="utf-8"))
        self.assertEqual(config["skills"]["xiang_bing"]["description"], OFFICIAL_TEXT)
        self.assertIn("伤害延后结算", config["skills"]["xiang_bing"]["tags"]["buff"])
        self.assertIn("混乱", config["skills"]["xiang_bing"]["tags"]["control"])

    def test_wu_tu_gu_is_the_only_barbarian_in_library(self) -> None:
        root = json.loads((DATA_DIR / "generals.json").read_text(encoding="utf-8"))
        library = root["general_library"]
        barbarians = sorted(gid for gid, general in library.items()
                            if general.get("barbarian"))
        self.assertEqual(barbarians, ["wu_tu_gu"])
        self.assertEqual(library["wu_tu_gu"]["name"], "兀突骨")

    def test_requires_cavalry(self) -> None:
        spear = _general("乙", troop_type="SPEAR", carried_skills=["xiang_bing"])
        with self.assertRaisesRegex(ConfigError, "需要 troop_type=CAVALRY"):
            build_battle(parse_config(_config([[_striker()], [spear]], max_rounds=1)), seed=5)


class XiangBingDeferralTests(unittest.TestCase):
    """延后拆分、分期结算与非伤害扣兵通道。"""

    def test_half_of_each_hit_is_deferred(self) -> None:
        _control, control = _duel(_general("乙", speed=50), max_rounds=1)
        base = control.hits("A1", "B1")
        self.assertEqual(base, [1871])
        _battle, log = _duel(_general("乙", speed=50, carried_skills=["xiang_bing"]), max_rounds=1)
        immediate = log.hits("A1", "B1")
        self.assertEqual(immediate, [ceil(Fraction(x) / 2) for x in base],
                         "即时扣兵 = ceil(对照伤害 × 50%)")
        # 延后部分 = 即时部分；每期 = ceil(记账额 × 80% ÷ 3)。
        self.assertEqual(log.captures("乙"), [(936, INSTALLMENTS, 250, 750)])

    def test_settles_at_the_next_three_action_starts(self) -> None:
        _battle, log = _duel(_general("乙", speed=50, carried_skills=["xiang_bing"]))
        captures = log.captures("乙")
        self.assertEqual([row[:3] for row in captures],
                         [(row[0], INSTALLMENTS, _per_installment(row[0])) for row in captures])
        per = [row[2] for row in captures]
        self.assertEqual(per, [250, 239, 246])
        # 每回合：先手打一下（记一笔账），持有者行动开始时把每笔账各结算一期。
        # 记账行的“待结算”= 此刻所有账的 剩余期数 × 每期 之和。
        ledger: list[list[int]] = []  # [每期, 剩余期数]，按记账先后
        expected_capture: list[int] = []
        expected_settle: list[tuple[int, int, str]] = []
        for round_no in (1, 2, 3):
            ledger.append([per[round_no - 1], INSTALLMENTS])
            remaining = sum(amount * left for amount, left in ledger)
            expected_capture.append(remaining)
            for entry in ledger:
                if entry[1] == 0:
                    continue
                entry[1] -= 1
                remaining -= entry[0]
                expected_settle.append(
                    (round_no, entry[0], f"剩余 {remaining} 点待结算" if remaining else "已全部结算")
                )
        self.assertEqual([row[3] for row in captures], expected_capture)
        self.assertEqual(log.settlements("乙"), expected_settle)
        # 战斗结束：第 1 笔已结清，第 2 笔剩 1 期、第 3 笔剩 2 期，作废。
        self.assertEqual(pending_total(log.context, "B1"), per[1] + per[2] * 2)

    def test_capture_note_follows_the_damage_line_in_report(self) -> None:
        outcome = simulate(_config(
            [[_striker()], [_general("乙", speed=50, carried_skills=["xiang_bing"])]],
            max_rounds=1,
        ), seed=5)
        damage_line = "甲 的普通攻击对 乙 造成 936 点兵力伤害（剩余 9064）"
        capture_line = "乙 的象兵将 936 点伤害延后结算（分 3 期，每期 250 点，待结算 750 点）"
        self.assertIn(damage_line, outcome.report_text)
        self.assertIn(capture_line, outcome.report_text)
        self.assertLess(outcome.report_text.index(damage_line), outcome.report_text.index(capture_line))
        self.assertIn("乙 的象兵延后伤害结算，损失 250 点兵力（剩余 500 点待结算）",
                      outcome.report_text)

    def test_settlement_bypasses_the_damage_pipeline(self) -> None:
        battle, log = _duel(_general("乙", speed=50, carried_skills=["xiang_bing"]))
        immediate = log.hits("A1", "B1")
        losses = [loss for _round, loss, _tail in log.settlements("乙")]
        # 只有 3 次普攻发布过伤害事件；分期扣兵一条 DAMAGE_DEALT 都没有。
        self.assertEqual([row for row in log.damage if row[2] == "B1" and row[4] != "NORMAL_ATTACK"], [])
        self.assertEqual(battle.context.units["B1"].troops, 10000 - sum(immediate) - sum(losses))
        self.assertEqual(log.wounded_deltas, losses, "每期扣兵 100% 进入伤兵池")

    def test_lower_priority_reduction_only_cuts_the_immediate_half(self) -> None:
        # 指挥来源的 30% 最终减伤排在象兵（兵种档）之后：只削即时部分。
        command = {
            "id": "down30", "name": "down30", "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "arena_final_incoming_down",
                 "rate": 0.3, "target": "SELF", "duration": 99},
            ]}],
        }
        _battle, log = _duel(
            _general("乙", speed=50, carried_skills=["xiang_bing"], inherent_skill=command),
            max_rounds=1,
        )
        self.assertEqual(log.hits("A1", "B1"), [ceil(Fraction(1871) / 2 * Fraction(7, 10))])
        self.assertEqual([row[:2] for row in log.captures("乙")], [(936, INSTALLMENTS)],
                         "延后部分在象兵处定格，不受之后减伤影响")

    def test_higher_priority_reduction_cuts_both_halves(self) -> None:
        # 被动来源的 30% 最终减伤排在象兵之前：即时、延后两部分一起变小。
        passive = {
            "id": "down30", "name": "down30", "type": "PASSIVE", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "arena_final_incoming_down",
                 "rate": 0.3, "target": "SELF", "duration": 99},
            ]}],
        }
        _battle, log = _duel(
            _general("乙", speed=50, carried_skills=["xiang_bing"], inherent_skill=passive),
            max_rounds=1,
        )
        self.assertEqual(log.hits("A1", "B1"), [ceil(Fraction(1871) * Fraction(7, 10) / 2)])
        self.assertEqual([row[:2] for row in log.captures("乙")], [(655, INSTALLMENTS)])

    def test_continuous_damage_tick_is_deferred_too(self) -> None:
        battle, log = _duel(_general("乙", speed=50, carried_skills=["xiang_bing"]),
                            _striker(inherent_skill=BURN), max_rounds=1)
        base = next(
            event.payload["runtime_params"]["frozen_damage_basis"]["base_damage_at_application"]
            for event in battle.context.event_bus.history
            if event.event_type is EventType.STATE_APPLIED
            and event.payload.get("state_id") == "burn"
        )
        # v5.13：base = 施加时记录的基础伤害；tick 走完整乘区（浮动随机
        # 化）→ 延后记账额动态断言（= tick 即时值的一半）。
        self.assertGreater(base, 0)
        cont_hits = log.hits("A1", "B1", "CONTINUOUS")
        self.assertEqual(len(cont_hits), 1)
        amount, installments, per, _pending = log.captures("乙")[-1][:4]
        # hits 记即时部分（全额的一半），延后记账额 ≈ 即时部分（差 ≤1 取整）。
        self.assertEqual(installments, INSTALLMENTS)
        self.assertAlmostEqual(amount, cont_hits[0], delta=1)
        self.assertEqual(per, _per_installment(amount))

    def test_lethal_hit_records_nothing(self) -> None:
        # 这次伤害直接打死持有者：延后部分无从结算，不记账、不打印记账行。
        battle, log = _duel(_general("乙", speed=50, troops=500, carried_skills=["xiang_bing"]),
                            max_rounds=1)
        self.assertEqual(log.captures("乙"), [])
        self.assertEqual(log.settlements("乙"), [])
        self.assertNotIn("B1", (battle.context.metadata.get(LEDGER_KEY) or {}))
        outcome = simulate(_config(
            [[_striker()], [_general("乙", speed=50, troops=500, carried_skills=["xiang_bing"])]],
            max_rounds=1,
        ), seed=5)
        self.assertEqual((outcome.winner_team_id, outcome.reason), ("A", "COMMANDER_DEFEATED"))

    def test_installment_can_defeat_the_holder(self) -> None:
        # 1000 兵：吃 936 即时后剩 64，第一期 250 点扣兵致死 → 走阵亡清理并判负。
        outcome = simulate(_config(
            [[_striker()], [_general("乙", speed=50, troops=1000, carried_skills=["xiang_bing"])]],
            max_rounds=3,
        ), seed=5)
        self.assertEqual((outcome.winner_team_id, outcome.reason, outcome.rounds_completed),
                         ("A", "COMMANDER_DEFEATED", 1))
        self.assertIn("乙 的象兵延后伤害结算，损失 64 点兵力（持有者阵亡，未结算部分作废）",
                      outcome.report_text)
        self.assertNotIn("（已全部结算）", outcome.report_text)
        _battle, log = _duel(_general("乙", speed=50, troops=1000, carried_skills=["xiang_bing"]))
        self.assertNotIn("B1", (log.context.metadata.get(LEDGER_KEY) or {}))


class XiangBingBarbarianTests(unittest.TestCase):
    """蛮族统领：部队每多 1 名蛮族武将，结算伤害额外降低 10%。"""

    @staticmethod
    def _team(carrier_barbarian, mate_barbarians):
        carrier = _general("乙", speed=50, carried_skills=["xiang_bing"],
                           barbarian=carrier_barbarian)
        positions = ("DEPUTY_1", "DEPUTY_2")
        mates = [_general(f"副将{index + 1}", position, speed=40, barbarian=flag)
                 for index, (position, flag) in enumerate(zip(positions, mate_barbarians))]
        return [carrier] + mates

    def _first_capture(self, carrier_barbarian, mate_barbarians):
        _battle, log = _run([[_striker()], self._team(carrier_barbarian, mate_barbarians)],
                            max_rounds=1)
        captures = [row for name in ("乙", "副将1", "副将2") for row in log.captures(name)]
        self.assertEqual(len(captures), 1, "只看第一击")
        return captures[0]

    def test_bonus_scales_with_extra_barbarians_under_a_barbarian_leader(self) -> None:
        # (统领是否蛮族, [副将是否蛮族]) → 结算系数
        cases = (
            (False, (False, False), COEFFICIENT),
            (True, (False, False), COEFFICIENT),                    # 没有多出的蛮族武将
            (True, (True, False), COEFFICIENT - BONUS),
            (True, (True, True), COEFFICIENT - BONUS * 2),
            (False, (True, True), COEFFICIENT),                     # 统领不是蛮族 → 无加成
        )
        for carrier_barbarian, mate_barbarians, coefficient in cases:
            with self.subTest(carrier=carrier_barbarian, mates=mate_barbarians):
                amount, installments, per, pending = self._first_capture(
                    carrier_barbarian, mate_barbarians)
                self.assertEqual(installments, INSTALLMENTS)
                self.assertEqual(amount, 887)
                self.assertEqual(per, _per_installment(amount, coefficient))
                self.assertEqual(pending, INSTALLMENTS * per)
        self.assertEqual(
            [_per_installment(887, coefficient) for coefficient in
             (COEFFICIENT, COEFFICIENT - BONUS, COEFFICIENT - BONUS * 2)],
            [237, 207, 178],
        )

    def test_barbarian_flags_are_written_to_battle_metadata(self) -> None:
        _battle, log = _run([[_striker()], self._team(True, (True, False))], max_rounds=1)
        self.assertEqual(log.context.metadata[BARBARIANS_KEY], frozenset({"B1", "B2"}))

    def test_dead_barbarian_still_counts(self) -> None:
        # 副将只有 1 兵且先行动：被灼烧跳伤打死；之后打到统领的那一下仍按 2 名蛮族算。
        carrier = _general("乙", speed=50, carried_skills=["xiang_bing"], barbarian=True)
        mate = _general("副将1", "DEPUTY_1", speed=400, troops=1, barbarian=True)
        battle, log = _run([[_striker(inherent_skill=BURN)], [carrier, mate]], max_rounds=1)
        self.assertFalse(battle.context.units["B2"].is_alive)
        self.assertEqual(log.captures("副将1"), [], "被跳伤打死的单位不记账")
        (amount, _installments, per, _pending), = log.captures("乙")[:1]
        # v5.13：dot 改记录基础伤害 + tick 全乘区 → RNG 流平移使延后记账额
        # 的绝对值不再稳定；记账额 > 0 + 分期按蛮族减免（per ≠ 无蛮族口径）
        # 承载本用例意图（阵亡蛮族仍计入）。
        self.assertGreater(amount, 0)
        self.assertEqual(per, _per_installment(amount, COEFFICIENT - BONUS))
        self.assertNotEqual(per, _per_installment(amount), "阵亡的蛮族武将仍计入")

    def test_barbarian_tag_parsing(self) -> None:
        def parse(**extra):
            general = _general("乙", **extra)
            return parse_config({
                "max_rounds": 1,
                "teams": [{"generals": [general]}, {"generals": [_striker()]}],
            }).teams[0].generals[0].barbarian

        self.assertFalse(parse())
        self.assertTrue(parse(barbarian=True))
        self.assertTrue(parse(barbarian="是"))
        self.assertFalse(parse(barbarian="否"))
        self.assertFalse(parse(barbarian=False))
        with self.assertRaisesRegex(ConfigError, "barbarian"):
            parse(barbarian="maybe")

    def test_web_battle_passes_barbarian_and_immortal_flags(self) -> None:
        catalog = load_catalog(force=True)
        self.assertIs(catalog.generals_by_uid["wu_tu_gu"]["barbarian"], True)
        request = {
            "seed": 3, "max_rounds": 3,
            # 兀突骨的自带战法藤甲兵要求全队同兵种（盾兵）。
            "teams": [
                {"generals": [
                    {"uid": "wu_tu_gu", "troops": 8000, "troop_type": "SHIELD"},
                    {"uid": "yu_ji", "troops": 8000, "troop_type": "SHIELD"},
                ]},
                {"generals": [{"uid": "cao_cao", "troops": 8000}]},
            ],
        }
        config, _seed = build_battle_config(request, catalog=catalog)
        parsed = parse_config(config)
        flags = [(general.name, general.barbarian, general.immortal)
                 for general in parsed.teams[0].generals]
        self.assertEqual(flags, [("兀突骨", True, False), ("于吉", False, True)])
        result = run_web_battle(request, catalog=catalog)
        self.assertTrue(result["ok"])
        self.assertEqual(result["result"]["rounds_completed"], 3)


class XiangBingBurnLinkageTests(unittest.TestCase):
    """自身灼烧时，行动开始获得 50% 群攻及混乱。"""

    def test_grants_cleave_and_confusion_while_burning(self) -> None:
        _battle, log = _duel(_general("乙", speed=50, carried_skills=["xiang_bing"]),
                             _striker(inherent_skill=BURN))
        granted = [(round_no, state_id, source) for round_no, owner, state_id, source in log.states
                   if owner == "B1" and state_id in ("cleave", "confusion")]
        # 灼烧持续 2 回合：第 1、2 回合行动开始各授予一次（来源 = 象兵）；
        # 第 3 回合灼烧到期，不再授予。
        self.assertEqual(granted, [
            (1, "cleave", "xiang_bing"), (1, "confusion", "xiang_bing"),
            (2, "cleave", "xiang_bing"), (2, "confusion", "xiang_bing"),
        ])

    def test_cleave_splashes_half_damage_to_the_other_enemy(self) -> None:
        # 只带群攻联动的定义（去掉混乱，行动目标才是确定的）。
        enemies = [_striker(inherent_skill=BURN), _general("丁", "DEPUTY_1", speed=290)]
        _battle, log = _run([enemies, [_general("乙", speed=50, carried_skills=["xiang_bing"])]],
                            state=CLEAVE_ONLY_STATE)
        for round_no in (1, 2):
            primary, = [row for row in log.damage
                        if row[0] == round_no and row[1] == "B1" and row[4] == "NORMAL_ATTACK"]
            splash, = [row for row in log.damage
                       if row[0] == round_no and row[1] == "B1" and row[4] == "CLEAVE"]
            other = "A2" if primary[2] == "A1" else "A1"
            # v5.13：溅射改走完整伤害流程（基础值 = 主目标实际损兵 × 50%
            # 进乘区）——溅射目标自己的防御/增减伤与独立浮动参与，比例
            # 在 50% 的宽松邻域（溅射目标防御可低于主目标 → 比例可偏高）。
            self.assertEqual((splash[2], splash[5]), (other, "xiang_bing"))
            self.assertGreater(splash[3], 0)
            self.assertAlmostEqual(
                splash[3] / primary[3], 0.5, delta=0.25,
                msg=f"溅射应约为主目标伤害一半：{splash[3]} vs {primary[3]}",
            )
        self.assertEqual([row for row in log.damage if row[0] == 3 and row[4] == "CLEAVE"], [],
                         "第 3 回合灼烧已到期：没有群攻")

    def test_nothing_granted_without_burn(self) -> None:
        _battle, log = _duel(_general("乙", speed=50, carried_skills=["xiang_bing"]))
        self.assertEqual([row for row in log.states if row[2] in ("cleave", "confusion")], [])


class XiangBingConfigValidationTests(unittest.TestCase):
    """damage_deferral / states_while_state 原语的配置校验。"""

    @staticmethod
    def _parse(effect):
        state = {"name": "探针", "side": "buff", "effects": [effect]}
        parse_config(_config([[_striker()], [_general("乙", speed=50)]], max_rounds=1, state=state))

    def test_deferral_rate_must_be_an_open_interval(self) -> None:
        for rate in (0.0, 1.0, 1.5):
            with self.subTest(rate=rate), self.assertRaises(ConfigError):
                self._parse({"kind": "damage_deferral", "rate": rate})
        self._parse({"kind": "damage_deferral", "rate": 0.5})

    def test_deferral_installments_must_be_positive(self) -> None:
        with self.assertRaises(ConfigError):
            self._parse({"kind": "damage_deferral", "rate": 0.5, "installments": 0})

    def test_states_while_state_requires_watched_state_and_state_actions(self) -> None:
        grant = {"state_id": "cleave", "rate": 0.5, "target": "SELF", "duration": 1}
        with self.assertRaises(ConfigError):
            self._parse({"kind": "states_while_state", "states": [grant]})
        with self.assertRaises(ConfigError):
            self._parse({"kind": "states_while_state", "while_state": "burn", "states": []})
        with self.assertRaises(ConfigError):
            self._parse({"kind": "states_while_state", "while_state": "burn",
                         "states": [{"type": "damage", "rate": 1.0}]})


if __name__ == "__main__":
    unittest.main()

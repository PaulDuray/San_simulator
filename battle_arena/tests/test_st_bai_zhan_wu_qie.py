# -*- coding: utf-8 -*-
"""百战无怯（st_bai_zhan_wu_qie，v5.10 率土批次；v5.28 适配用户手改触发器；
v5.32 适配用户 cd79204 补写的 subject_side——落在开局铺层触发器上）。

口径（v5.28 手改数据，v5.27 触发条件块规范）：整段限副将。开局 3 层封顶
（每层受到伤害降低 20%，instance 层代数池相加 = 最多 60%）。消费触发器由
旧「ROUND_START 掉层」+「DAMAGE_RECEIVED(subject SELF, damage_types
[WEAPON, STRATEGY]) 掉层」合并为一条 v4.76 event 数组触发器
``["ACTION_START_SKILLS", "DAMAGE_RECEIVED"]``（conditions 仅
``owner_position: NOT_COMMANDER``）：典韦行动开始、受到伤害后各掉 1 层并
回血（v5.35 起 recovery 不写 attribute——描述只写回复率 200% 未写
「受 X 影响」，回复量 = CEIL(兵力回复 × 2.0)、与施法者智力无关；
受伤兵池上限约束——池空时掉层照常、回血
为 0 不出事件；无层不消费）；造成伤害后（subject SELF）+1 层不超 3。

边界实测（v5.28 适配期提出，**待用户裁决、测试不断言**；v5.32 复验）：
- 用户在 cd79204 给**开局铺层触发器（PRE_BATTLE_SKILL）**补了
  ``subject_side: "SELF"``——实测该事件派发时主体即拥有者本人，条件恒真、
  无行为影响（开局仍铺满 3 层）；**合并消费触发器（event 数组那条）的
  conditions 仍只写 ``owner_position: NOT_COMMANDER``**，且 DAMAGE_RECEIVED
  不在引擎 DEFAULT_SELF_EVENTS 缺省集（skill_trigger_system.DEFAULT_SELF_
  EVENTS）——v5.32 复验实测：**任何单位**（敌/友，含典韦自己打出的对敌
  伤害）受伤仍都会消费典韦的层并尝试回血（other-receipt 归因掉层存在），
  与旧「自己受到伤害才掉层」口径不同，边界维持 v5.28 现状、仍待裁决；
- 消费触发器未写 damage_types 过滤——DOT 跳伤（灼烧等 CONTINUOUS）同样
  消费（cd79204 未一并补 damage_types，现状未变）。

测试只断言确定语义：(a) 行动开始掉层、(b) 自己受击掉层+回血、造伤回层、
封顶 3、无层不消费不回血、组隔离。「其他单位受伤不消耗层」因现状相反
（实测仍消费），不加断言、不替用户下结论。

注：战斗结束会清场（STATE_CLEARED_ON_BATTLE_END），终态层数断言一律用
订阅式快照（每次状态事件后数同组实例数）。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

_BAI_ZHAN_LIB = {
    "st_bai_zhan_wu_qie": _LIB["skill_library"]["st_bai_zhan_wu_qie"],
}

# 无组对照探针：另一来源的 incoming_down 层（验证 stack_group 隔离）。
_OTHER_REDUCTION = {
    "name": "他源减伤", "type": "PASSIVE", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "arena_incoming_down",
         "target": "SELF", "rate": 0.1, "duration": 99},
    ]}],
}
# 嘲讽探针：给敌方施加嘲讽（持有者被迫普攻施加者=副将）——受击类
# 断言摆脱目标随机掷点。注意 taunt 语义：施加给被打的人，不是自己。
_TAUNT_PROBE = {
    "name": "嘲讽探针", "type": "PASSIVE", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "taunt", "target": "FIXED_ALL_ENEMIES",
         "duration": 99, "removable": True},
    ]}],
}


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(teams, *, skill_lib=None, rounds=4, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skill_lib or {},
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _history(battle, *names):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name in names
    ]


def _group_layers(battle, unit_id="A2") -> int:
    """本战法 stack_group 的实时减伤层数。"""
    return sum(
        1
        for inst in battle.context.states.find(
            owner_id=unit_id, state_id="arena_incoming_down"
        )
        if getattr(inst.runtime_params, "stack_group", None)
        == "st_bai_zhan_wu_qie"
    )


def _track_group_layers(battle, unit_id="A2") -> list[int]:
    """每次状态事件后快照同组层数（避开战斗结束清场）。"""
    seq: list[int] = []

    def snap(_event) -> None:
        seq.append(_group_layers(battle, unit_id))

    for event_type in (
        EventType.STATE_APPLIED, EventType.STATE_REMOVED,
        EventType.STATE_EXPIRED,
    ):
        battle.context.event_bus.subscribe(event_type, snap)
    return seq


def _track_heals(battle, unit_id="A2") -> list[int]:
    """unit_id 的每次实际回血量（>0 才出事件；只记本战法来源）。"""
    amounts: list[int] = []

    def snap(event) -> None:
        if getattr(event, "target_id", None) != unit_id:
            return
        payload = event.payload or {}
        if payload.get("source_skill_id") != "st_bai_zhan_wu_qie":
            return
        amount = int(payload.get("actual_recovery", 0) or 0)
        if amount > 0:
            amounts.append(amount)

    battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, snap)
    return amounts


def _track_timeline(battle, unit_id="A2") -> list[tuple]:
    """交织时间线（按事件发布序）：行动开始 / 伤害 / 组层变化 / 回血。

    伤害标记挂 BEFORE_DAMAGE（伤害管线入口、先于一切受击类触发派发，
    目标已含护卫转移后的最终受击者）——若挂 DAMAGE_DEALT，其标记会在
    触发器派发的掉层/回血事件之后才被本观察器记到，归因会错位。
    层变化的归因靠「最近一条前置标记」：受击消费紧随其 BEFORE_DAMAGE，
    行动开始消费则紧随 UNIT_ACTION_STARTED（无伤害间隔）。
    """
    rows: list[tuple] = []

    def on_action(event) -> None:
        rows.append(("action_start", event.actor_id))

    def on_damage(event) -> None:
        rows.append(("damage", event.actor_id, event.target_id))

    def on_state(event) -> None:
        payload = event.payload or {}
        if payload.get("state_id") != "arena_incoming_down":
            return
        kind = (
            "gain" if event.event_type is EventType.STATE_APPLIED else "drop"
        )
        rows.append((kind, _group_layers(battle, unit_id)))

    def on_heal(event) -> None:
        payload = event.payload or {}
        rows.append((
            "heal", event.target_id,
            str(payload.get("source_skill_id") or ""),
            int(payload.get("actual_recovery", 0) or 0),
        ))

    battle.context.event_bus.subscribe(
        EventType.UNIT_ACTION_STARTED, on_action
    )
    battle.context.event_bus.subscribe(EventType.BEFORE_DAMAGE, on_damage)
    for event_type in (
        EventType.STATE_APPLIED, EventType.STATE_REMOVED,
        EventType.STATE_EXPIRED,
    ):
        battle.context.event_bus.subscribe(event_type, on_state)
    battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_heal)
    return rows


def _drop_causes(rows, unit_id="A2") -> list[str]:
    """每个 drop 的归因：self-action / self-receipt / other-receipt / none。

    self-action = 行动开始消费（a）；self-receipt = 自己受到伤害消费
    （b，DOT 同形）；other-receipt = 其他单位受伤触发消费（c/d 边界——
    实测存在、待用户裁决，测试只识别不断言其正确性）。
    """
    causes: list[str] = []
    for index, row in enumerate(rows):
        if row[0] != "drop":
            continue
        cause = "none"
        for back in range(index - 1, -1, -1):
            prev = rows[back]
            if prev[0] == "action_start":
                cause = (
                    "self-action" if prev[1] == unit_id else "other-action"
                )
                break
            if prev[0] == "damage":
                cause = (
                    "self-receipt" if prev[2] == unit_id else "other-receipt"
                )
                break
        causes.append(cause)
    return causes


def _heal_after_drop(rows) -> list[bool]:
    """每个 heal 是否紧跟组层 drop（同一消费触发的掉层+回血成对）。"""
    paired: list[bool] = []
    for index, row in enumerate(rows):
        if row[0] != "heal":
            continue
        paired.append(
            any(prev[0] == "drop" for prev in rows[max(0, index - 2):index])
        )
    return paired


def _deputy_team(*, attack=200, with_skill=True, deputy_speed=50):
    # 主将弱攻（造伤最小化）、副将承载本战法。deputy_speed 控制行动序：
    # 先手（> 敌速）用于断言行动开始消费，后手用于让敌先打副将攒兵源池。
    return [
        _g("主将", speed=90, attack=1, position="COMMANDER"),
        _g("副将", speed=deputy_speed, attack=attack, position="DEPUTY_1",
           inherent_skill="st_bai_zhan_wu_qie" if with_skill else None),
    ]


class ShapeTests(unittest.TestCase):

    def test_skill_shape(self) -> None:
        skill = _LIB["skill_library"]["st_bai_zhan_wu_qie"]
        self.assertEqual(skill["name"], "百战无怯")
        self.assertEqual(skill["type"], "PASSIVE")
        # v5.28 手改：消费触发器合并，4 → 3 条。
        t1, t2, t3 = skill["triggers"]
        self.assertEqual(t1["event"], "PRE_BATTLE_SKILL")
        # 用户手调（cd79204，v5.32 适配）：开局铺层触发器补 subject_side
        # ——该事件主体即拥有者，条件恒真（行为无影响，见文件头说明）。
        self.assertEqual(
            t1["conditions"],
            {"owner_position": "NOT_COMMANDER", "subject_side": "SELF"},
        )
        rep = t1["actions"][0]
        self.assertEqual((rep["type"], rep["min"], rep["max"]),
                         ("repeat", 3, 3))
        self.assertEqual(t2["event"], "DAMAGE_DEALT")
        self.assertEqual(
            t2["conditions"],
            {"subject_side": "SELF", "owner_position": "NOT_COMMANDER"},
        )
        # v4.76 event 数组：行动开始 + 受到伤害共用同一组条件与动作。
        self.assertEqual(
            t3["event"], ["ACTION_START_SKILLS", "DAMAGE_RECEIVED"]
        )
        self.assertEqual(
            t3["conditions"], {"owner_position": "NOT_COMMANDER"}
        )
        state = t2["actions"][0]
        self.assertEqual(state["state_id"], "arena_incoming_down")
        self.assertEqual(state["rate"], 0.2)
        self.assertEqual(state["stack_mode"], "instance")
        self.assertEqual(state["max_stacks"], 3)
        self.assertEqual(state["stack_group"], "st_bai_zhan_wu_qie")
        cond = t3["actions"][0]
        self.assertEqual(cond["type"], "conditional")
        self.assertEqual(cond["iterate"], "SELF")
        branch = cond["branches"][0]
        self.assertEqual(
            branch["conditions"],
            {
                "has_stack_state": "arena_incoming_down",
                "stack_group": "st_bai_zhan_wu_qie",
                "state_layers_min": 1,
            },
        )
        remove, recovery = branch["actions"]
        self.assertEqual(remove["type"], "remove_state")
        self.assertEqual(remove["count"], 1)
        self.assertEqual(remove["stack_group"], "st_bai_zhan_wu_qie")
        self.assertEqual(recovery["type"], "recovery")
        self.assertEqual(recovery["heal_coefficient"], 2.0)
        # v5.35 回复规则：描述未写「受 X 影响」→ 不取属性（键应省略）。
        self.assertNotIn("attribute", recovery)


class RecoveryAmountTests(unittest.TestCase):
    """v5.35 回复规则：回复量 = CEIL(兵力回复 × 回复系数)，与施法者智力无关。

    兵力回复按施法者治疗时的实时兵力分段取值（治疗已落到自身，事件时点
    读到的是治疗后兵力——回推「治疗后兵力 − 本次回复量」即治疗时兵力）。
    引擎口径「最终回复不能大于目标的伤兵数」：期望值取
    min(CEIL(兵力回复 × 2.0), 治疗时伤兵池)——伤兵池同样与智力无关。
    敌高攻（2500）保证伤兵池基本不成为约束。
    """

    def _heals(self, *, intelligence: int) -> list[int]:
        import math

        from sgs_v2.battle_core.treatment_formula import (
            TreatmentFormulaSystem,
        )

        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER"),
                    _g("副将", speed=50, intelligence=intelligence,
                       position="DEPUTY_1",
                       inherent_skill="st_bai_zhan_wu_qie",
                       carried_skills=["probe_taunt"]),
                ]},
                {"generals": [_g("敌", speed=60, attack=2500,
                                 position="COMMANDER")]},
            ],
            skill_lib={**_BAI_ZHAN_LIB, "probe_taunt": _TAUNT_PROBE},
            rounds=2, seed=7,
        )
        holder = battle.context.units["A2"]
        formula = TreatmentFormulaSystem()
        rows: list[tuple[int, int]] = []

        def snap(event) -> None:
            payload = event.payload or {}
            if payload.get("source_skill_id") != "st_bai_zhan_wu_qie":
                return
            amount = int(payload.get("actual_recovery", 0) or 0)
            requested = int(payload.get("requested_recovery", 0) or 0)
            if amount > 0:
                troops_at_heal = holder.troops - amount
                wounded_at_heal = holder.wounded_troops + amount
                nominal = math.ceil(
                    formula.troop_recovery(troops_at_heal) * 2.0
                )
                rows.append((amount, requested, min(nominal, wounded_at_heal)))

        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, snap)
        battle.run()
        return rows

    def test_heal_amount_ignores_intelligence(self) -> None:
        low = self._heals(intelligence=100)
        high = self._heals(intelligence=800)
        self.assertTrue(low, "高攻敌下应有多次回血事件")
        for amount, requested, expected in low:
            self.assertEqual(
                amount, requested, "回复结算量应与请求量一致"
            )
            self.assertEqual(
                amount, expected,
                f"回复量应为 min(CEIL(兵力回复 × 2.0), 伤兵池) = {expected}：{low}",
            )
        self.assertEqual(
            [row[0] for row in low], [row[0] for row in high],
            "回复量不应随施法者智力变化（智力 100 vs 800 两局相同）",
        )


class LayerCycleTests(unittest.TestCase):
    """层数循环（v5.28 消费时点）：开局 3 层、行动开始/受击掉层回血、造伤回层。"""

    def test_initial_three_layers(self) -> None:
        battle = _battle(
            [
                {"generals": _deputy_team(deputy_speed=200)},
                {"generals": [_g("敌", speed=60, attack=1,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=1, seed=7,
        )
        seq = _track_group_layers(battle)
        battle.run()
        self.assertEqual(max(seq, default=0), 3, "开局应直接 3 层")

    def test_action_start_consumes_exactly_one_layer(self) -> None:
        # (a) 行动开始消费：副将先手（speed 200 > 敌 60），首个掉层发生
        # 在其行动开始、先于任何伤害事件，且恰好掉 1 层——event 数组
        # （ACTION_START_SKILLS + DAMAGE_RECEIVED）不重复派发同一时机。
        battle = _battle(
            [
                {"generals": _deputy_team(deputy_speed=200)},
                {"generals": [_g("敌", speed=60, attack=1,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=1, seed=7,
        )
        seq = _track_group_layers(battle)
        rows = _track_timeline(battle, "A2")
        battle.run()
        self.assertEqual(
            seq[3], 2, f"行动开始应恰好掉 1 层（3 → 2）：{seq}"
        )
        causes = _drop_causes(rows, "A2")
        self.assertEqual(
            causes[0], "self-action",
            f"首个掉层应是行动开始消费（a）：{causes} {rows}",
        )

    def test_layers_reduce_damage(self) -> None:
        # 同 seed 对照：带百战无怯的副将受敌普攻伤害明显更低（有减伤层）。
        # 嘲讽探针锁定敌普攻打副将（摆脱目标随机掷点）；敌先手（速度 60
        # > 副将 50），首击时副将仍持满 3 层。
        def _run(with_skill: bool) -> int:
            battle = _battle(
                [
                    {"generals": [
                        _g("主将", speed=90, attack=1, position="COMMANDER"),
                        _g("副将", speed=50, position="DEPUTY_1",
                           inherent_skill=(
                               "st_bai_zhan_wu_qie" if with_skill else None),
                           carried_skills=["probe_taunt"]),
                    ]},
                    {"generals": [_g("敌", speed=60, attack=150,
                                     position="COMMANDER")]},
                ],
                skill_lib={**_BAI_ZHAN_LIB, "probe_taunt": _TAUNT_PROBE},
                rounds=1, seed=7,
            )
            battle.run()
            hits = [
                int((e.payload or {}).get("damage", 0))
                for e in _history(battle, "DAMAGE_DEALT")
                if e.target_id == "A2"
                and str((e.payload or {}).get("source_type", "")).upper()
                == "NORMAL_ATTACK"
                and int((e.payload or {}).get("damage", 0)) > 0
            ]
            return sum(hits)

        with_damage = _run(True)
        without_damage = _run(False)
        self.assertGreater(without_damage, 0, "对照局副将应受伤")
        self.assertLess(
            with_damage, without_damage * 0.8,
            f"带百战无怯受伤应明显更低：{with_damage} vs {without_damage}",
        )

    def test_damage_taken_drops_and_heals(self) -> None:
        # (b) 自己受击掉层+回血：嘲讽探针锁定敌普攻打副将；副将后手
        # （speed 50 < 敌 60）→ 第 1 回合敌先打副将攒下受伤兵池，其后的
        # 掉层伴随 TROOPS_RECOVERED > 0（满血/池空时回 0 不出事件）。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER"),
                    _g("副将", speed=50, position="DEPUTY_1",
                       carried_skills=["probe_taunt"],
                       inherent_skill="st_bai_zhan_wu_qie"),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib={**_BAI_ZHAN_LIB, "probe_taunt": _TAUNT_PROBE},
            rounds=2, seed=7,
        )
        rows = _track_timeline(battle, "A2")
        heals = _track_heals(battle, "A2")
        battle.run()
        causes = _drop_causes(rows, "A2")
        self.assertIn(
            "self-receipt", causes,
            f"应存在自己受击掉层（b）：{causes} {rows}",
        )
        self.assertTrue(heals, "掉层应伴随回血（TROOPS_RECOVERED > 0）")
        self.assertTrue(
            all(_heal_after_drop(rows)),
            f"每笔回血都应紧跟同一次消费的掉层：{rows}",
        )

    def test_no_layer_no_heal(self) -> None:
        # 层尽不回血：副将攻 1 打不动高防敌（无造伤回补——造伤回层与
        # 掉层交替但净趋零），层数应触底 0；每笔回血都必须紧跟一次真实
        # 掉层（有层才消费、无层不回血）——若消费触发在无层时仍回血，
        # 回血数会超过掉层数。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER"),
                    _g("副将", speed=50, attack=1, position="DEPUTY_1",
                       inherent_skill="st_bai_zhan_wu_qie",
                       carried_skills=["probe_taunt"]),
                ]},
                {"generals": [_g("敌", speed=60, attack=150, defense=500,
                                 position="COMMANDER")]},
            ],
            skill_lib={**_BAI_ZHAN_LIB, "probe_taunt": _TAUNT_PROBE},
            rounds=3, seed=7,
        )
        rows = _track_timeline(battle, "A2")
        heals = _track_heals(battle, "A2")
        battle.run()
        drops = [row for row in rows if row[0] == "drop"]
        self.assertTrue(
            any(row[1] == 0 for row in drops),
            f"层数应触底 0（无造伤净回补）：{rows}",
        )
        self.assertLessEqual(
            len(heals), len(drops),
            f"回血数不得超过真实掉层数（无层不回血）："
            f"{len(heals)} 次 vs {len(drops)} 次掉层 {rows}",
        )
        self.assertTrue(
            all(_heal_after_drop(rows)),
            f"每笔回血都应紧跟同一次消费的掉层：{rows}",
        )

    def test_damage_dealt_gains_layer(self) -> None:
        # 副将普攻敌方（造成伤害）后回层：层数轨迹中出现过 +1 回升。
        battle = _battle(
            [
                {"generals": _deputy_team(attack=300, deputy_speed=200)},
                {"generals": [_g("敌", speed=60, attack=1, defense=10,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=1, seed=7,
        )
        seq = _track_group_layers(battle)
        battle.run()
        self.assertEqual(max(seq, default=0), 3, "开局 3 层")
        self.assertTrue(
            any(after == before + 1 for before, after in zip(seq, seq[1:])),
            f"造成伤害后应回层（轨迹中出现 +1）：{seq}",
        )

    def test_cap_three(self) -> None:
        battle = _battle(
            [
                {"generals": _deputy_team(attack=300, deputy_speed=200)},
                {"generals": [_g("敌", speed=60, attack=1, defense=10,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=2, seed=7,
        )
        seq = _track_group_layers(battle)
        battle.run()
        self.assertLessEqual(max(seq, default=0), 3, "层数封顶 3")

    def test_commander_inactive(self) -> None:
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=50, position="COMMANDER",
                       inherent_skill="st_bai_zhan_wu_qie"),
                    _g("副将", speed=90, attack=1, position="DEPUTY_1"),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=2, seed=7,
        )
        seq = _track_group_layers(battle, "A1")
        heals = _track_heals(battle, "A1")
        battle.run()
        self.assertEqual(max(seq, default=0), 0, "主将不应有层")
        self.assertEqual(heals, [], "主将不应回血")


class StackGroupIsolationTests(unittest.TestCase):

    def _isolation_battle(self, *, rounds):
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER"),
                    _g("副将", speed=50, position="DEPUTY_1",
                       inherent_skill="st_bai_zhan_wu_qie",
                       carried_skills=["other_reduction"]),
                ]},
                {"generals": [_g("敌", speed=60, attack=1,
                                 position="COMMANDER")]},
            ],
            skill_lib={**_BAI_ZHAN_LIB,
                       "other_reduction": _OTHER_REDUCTION},
            rounds=rounds, seed=7,
        )
        return battle

    @staticmethod
    def _other_layers(battle, unit_id="A2") -> int:
        return sum(
            1
            for inst in battle.context.states.find(
                owner_id=unit_id, state_id="arena_incoming_down"
            )
            if getattr(inst.runtime_params, "stack_group", None) is None
        )

    def test_other_source_layer_not_removed(self) -> None:
        # 他源（无组）incoming_down 实例不被百战无怯的 remove_state 误删。
        battle = self._isolation_battle(rounds=4)
        other_seq: list[int] = []
        seq = _track_group_layers(battle)

        def snap_other(_event) -> None:
            other_seq.append(self._other_layers(battle))

        for event_type in (
            EventType.STATE_APPLIED, EventType.STATE_REMOVED,
            EventType.STATE_EXPIRED,
        ):
            battle.context.event_bus.subscribe(event_type, snap_other)
        battle.run()
        self.assertEqual(max(other_seq, default=0), 1,
                         "他源层应存在（开局施加 1 个）")
        self.assertEqual(other_seq[-1], 1,
                         "他源减伤层（无组）不应被百战无怯的 remove_state 误删")
        self.assertIn(
            0, seq[3:],
            f"本战法的层按组计数独立耗尽（开局 3 层后掉到过 0）：{seq}",
        )

    def test_grouped_counting_ignores_other_source(self) -> None:
        # 他源层不占本战法的 max_stacks 名额：开局仍能拿满 3 层。
        battle = self._isolation_battle(rounds=1)
        seq = _track_group_layers(battle)
        battle.run()
        self.assertEqual(
            max(seq, default=0), 3,
            "他源层不占名额：开局仍应拿满 3 层",
        )


if __name__ == "__main__":
    unittest.main()

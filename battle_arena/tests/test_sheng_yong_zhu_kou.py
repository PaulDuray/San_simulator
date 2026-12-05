# -*- coding:utf-8 -*-
"""胜勇逐寇（v4.73，2026-12-01 用户口径）。

描述："自身成功发动主动/突击战法或造成伤害后，有概率触发以下效果，每个效果
独立判定且每回合最多触发四次：40%概率使我军随机单体对敌军随机单体发动一次
攻击（伤害率120%，受我军单体武力或智力最高一项影响）；40%概率使我军随机单体
获得连击状态或4%主动/突击战法发动率提升；4%概率使我军随机单体立刻发动一个
不需要准备和冷却的主动或突击战法。"

口径（用户逐条确认）：第三段概率就是 4%；"成功发动"与"造成伤害"各自独立触发
（战法打出伤害 → 判两轮）；每段各自最多 4 次——v4.76 起每段**一条**触发器、event
数组混装"发动主动 / 突击后"与"造成伤害后"，上限跨三个时机合计（用户 2026-12-02
口径；此前拆成两条各 4 次，计数不正确且不优雅）；突击脱离普攻直接发动，缺省目标
的突击打随机敌军；
**第①段攻击自己造成的伤害也会触发"造成伤害后"（自我连锁到上限，按现状；v4.76
合并后仍成立——重入守卫按"触发器 × 时机"，其它时机照常触发）**。

断言全部基于事件历史 / 调度器记录；需要在战斗进行中读取的数值在事件回调里取
（战斗结束清场后读不到）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "sheng_yong_zhu_kou"
CAST_EVENTS = ["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER"]
DAMAGE_COND = {"conditions": {"subject_side": "SELF"}}

SEG1 = [{
    "type": "group", "target": "SINGLE_RANDOM_TEAM", "target_as_actor": True,
    "actions": [{"type": "damage", "damage_type": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
                 "coefficient": 1.2, "target": "SINGLE_RANDOM_ENEMY"}],
}]
SEG2 = [{
    "type": "state", "target": "CHOOSE_N_RANDOM_TEAM", "target_count": 1,
    "apply_type": "random",
    "state_ids": [
        {"state_id": "combo", "duration": 1, "removable": True},
        {"state_id": "arena_activation_up", "rate": 0.04, "duration": 1, "removable": True},
    ],
}]
SEG3 = [{"type": "force_cast", "target": "CHOOSE_N_RANDOM_TEAM", "target_count": 1}]


def _skill(*, chance1=1.0, chance2=1.0, chance3=1.0, cap=None, segments=(1, 2, 3)):
    """测试用战法：三段概率可分别控制；``segments`` 选择启用哪几段。

    v4.76 起每段一条触发器：event 数组混装"发动主动 / 突击后"与"造成伤害后"，
    三个时机共用上限（用户 2026-12-02 口径）。"""
    triggers = []
    for segment, chance, actions in (
        (1, chance1, SEG1), (2, chance2, SEG2), (3, chance3, SEG3),
    ):
        if segment not in segments:
            continue
        trigger = {
            "event": [*CAST_EVENTS, "DAMAGE_DEALT"], "chance": chance,
            "actions": actions, **DAMAGE_COND,
        }
        if cap is not None:
            trigger["max_fires_per_round"] = cap
        triggers.append(trigger)
    return {"id": SKILL_ID, "name": "胜勇逐寇", "type": "COMMAND", "target": "SELF",
            "triggers": triggers}


ACTIVE = {"id": "a_hit", "type": "ACTIVE", "activation_chance": 1.0,
          "target": "SINGLE_DETERMINISTIC_ENEMY",
          "damage": {"type": "WEAPON", "coefficient": 0.3}}
# 纯增益主动：不造成伤害 → 只触发"发动后"、不触发"造成伤害后"
BUFF = {"id": "a_buff", "type": "ACTIVE", "activation_chance": 1.0, "target": "SELF",
        "apply_states": [{"state_id": "barrier", "expires_round": 1, "removable": True}]}
ASSAULT = {"id": "a_assault", "type": "ASSAULT", "activation_chance": 1.0,
           "damage": {"type": "WEAPON", "coefficient": 0.3}}        # 缺省目标（继承普攻）
PREPARED = {"id": "a_prep", "type": "ACTIVE", "activation_chance": 1.0,
            "preparation": "REQUIRED", "target": "SINGLE_DETERMINISTIC_ENEMY",
            "damage": {"type": "STRATEGY", "coefficient": 0.8}}
# 自体震慑：让持有者无法普攻（不能反击、突击没有正常触发途径）
STUN_SELF = {"id": "stun_src", "type": "COMMAND", "target": "SELF",
             "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                 {"type": "state", "state_id": "stun", "target": "SELF",
                  "expires_round": 9, "removable": False}]}]}


def _general(name, position="COMMANDER", *, carried=None, inherent=None, **fields):
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
    }
    if carried:
        general["carried_skills"] = list(carried)
    if inherent is not None:
        general["inherent_skill"] = inherent
    general.update(fields)
    return general


def _build(team_a, team_b, library, *, max_rounds=2, seed=3):
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": {s["id"]: s for s in library},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _team_ids(battle, *names):
    return {_unit(battle, name).unit_id for name in names}


class _Log:
    def __init__(self, battle):
        self.hits = []      # DAMAGE_DEALT
        self.states = []    # STATE_APPLIED
        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, self.hits.append)
        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, self.states.append)

    def seg_hits(self):
        return [e for e in self.hits
                if (e.payload or {}).get("source_skill_id") == SKILL_ID]

    def seg_states(self):
        return [e for e in self.states
                if (e.payload or {}).get("source_skill_id") == SKILL_ID]


def _per_round(events):
    counts = {}
    for event in events:
        counts[event.round_no] = counts.get(event.round_no, 0) + 1
    return counts


class TriggerTests(unittest.TestCase):
    def test_cast_after_triggers_and_self_damage_chains(self) -> None:
        # 甲只带纯增益主动：每回合 发动后触发第①段 → 攻击造成伤害 → "伤害后"
        # 再触发（自我连锁，用户确认按现状）。
        battle = _build(
            [_general("甲", carried=[BUFF], inherent=_skill(segments=(1,)), speed=300)],
            [_general("敌")],
            [_skill(segments=(1,)), BUFF],
        )
        log = _Log(battle)
        battle.run()
        per_round = _per_round(log.seg_hits())
        self.assertEqual(sorted(per_round), [1, 2], "两个回合都有触发")
        for round_no, count in per_round.items():
            self.assertGreaterEqual(count, 2, f"第 {round_no} 回合：发动后触发 + 伤害后连锁")

    def test_skill_cast_and_skill_damage_both_trigger(self) -> None:
        # 带伤害的主动战法：发动后 1 + 战法伤害后 1，再加第①段自身伤害的连锁。
        battle = _build(
            [_general("甲", carried=[ACTIVE], inherent=_skill(segments=(1,)), speed=300)],
            [_general("敌")],
            [_skill(segments=(1,)), ACTIVE],
        )
        log = _Log(battle)
        battle.run()
        for round_no, count in _per_round(log.seg_hits()).items():
            self.assertGreaterEqual(count, 3, f"第 {round_no} 回合：发动后 + 战法伤害后 + 连锁")

    def test_assault_cast_also_triggers(self) -> None:
        # 只有突击战法发动时（乙被震慑不会自己普攻；由 force_cast 之外的方式很难
        # 单独构造）——改为直接验证 ASSAULT_SKILL_AFTER 事件能驱动触发器：
        # 用甲自己的行动：甲普攻 → 突击发动后 → 触发第①段。
        battle = _build(
            [_general("甲", carried=[ASSAULT], inherent=_skill(segments=(1,)), speed=300)],
            [_general("敌", attack=1)],
            [_skill(segments=(1,)), ASSAULT],
            max_rounds=1,
        )
        log = _Log(battle)
        battle.run()
        self.assertTrue(log.seg_hits(), "突击发动后触发第①段")

    def test_enemy_damage_alone_does_not_trigger(self) -> None:
        # 给甲施加震慑（无法普攻 → 不会反击），我方没有任何伤害来源；
        # 此时只有敌方造成伤害，胜勇逐寇不应触发。
        # 震慑只阻挡一次行动：只跑 1 回合，保证这一回合我方没有任何伤害来源。
        battle = _build(
            [_general("甲", inherent=_skill(segments=(1,)), carried=[STUN_SELF], speed=10)],
            [_general("敌", speed=300, attack=500)],
            [_skill(segments=(1,)), STUN_SELF],
            max_rounds=1,
        )
        log = _Log(battle)
        battle.run()
        self.assertTrue([e for e in log.hits if e.actor_id == "B1"], "前置：敌方确实造成了伤害")
        self.assertFalse([e for e in log.hits if e.actor_id == "A1"],
                         "前置：我方这一回合没有造成伤害（被震慑）")
        self.assertEqual(log.seg_hits(), [], "只有敌方造成伤害时胜勇逐寇不触发")

    def test_own_counterattack_damage_triggers(self) -> None:
        # 我方反击造成的伤害算"自身造成伤害" → 触发（合法行为）
        battle = _build(
            [_general("甲", inherent=_skill(segments=(1,)), speed=10)],
            [_general("敌", speed=300, attack=500)],
            [_skill(segments=(1,))],
        )
        log = _Log(battle)
        battle.run()
        self.assertTrue([e for e in log.hits if e.actor_id == "A1"], "前置：我方（反击）造成了伤害")
        self.assertTrue(log.seg_hits(), "我方反击造成伤害后触发")

    def test_shared_cap_four_per_round(self) -> None:
        # 持有者带主动 + 突击：每回合 5 个外部时机（主动伤害、主动发动后、普攻
        # 伤害、突击伤害、突击发动后）+ 第①段攻击自己造成的伤害再判"造成伤害后"
        # （自我连锁）。不设上限每回合 7 次；一条触发器上限 4 → 跨三个时机合计
        # 4 次（此前拆成两条各 4 次时是 6 次——效果计数不正确的根源）。
        carried = [ACTIVE, ASSAULT]

        def per_round(skill):
            battle = _build(
                [_general("甲", carried=carried, inherent=skill, speed=300)],
                [_general("敌"), _general("敌2", "DEPUTY_1"), _general("敌3", "DEPUTY_2")],
                [skill, *carried],
                max_rounds=3,
            )
            log = _Log(battle)
            battle.run()
            self.assertTrue(log.seg_hits())
            return _per_round(log.seg_hits())

        self.assertEqual(set(per_round(_skill(segments=(1,))).values()), {7},
                         "不设上限：自我连锁保留，每回合 7 次")
        capped = per_round(_skill(segments=(1,), cap=4))
        self.assertEqual(sorted(capped), [1, 2, 3], "三个回合都有触发")
        for round_no, count in capped.items():
            self.assertEqual(count, 4, f"第 {round_no} 回合应为共享上限 4 次")

    def test_holder_under_false_report_does_not_trigger(self) -> None:
        # 指挥战法的触发器在持有者被伪报期间停发（v4.56）
        fr = {"id": "fr_src", "type": "COMMAND", "target": "SELF",
              "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                  {"type": "state", "state_id": "false_report", "target": "SINGLE_DETERMINISTIC_ENEMY",
                   "expires_round": 9, "removable": True}]}]}
        battle = _build(
            [_general("甲", carried=[BUFF], inherent=_skill(segments=(1,)), speed=300)],
            [_general("敌", inherent=fr, speed=10)],
            [_skill(segments=(1,)), BUFF, fr],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.seg_hits(), [])


class Segment1Tests(unittest.TestCase):
    def test_random_ally_attacks_random_enemy_with_higher_attribute(self) -> None:
        # 我军三人：甲武力高、乙智力高、丙武力高 → 伤害类型跟随执行者
        battle = _build(
            [_general("甲", attack=300, intelligence=50, carried=[BUFF],
                    inherent=_skill(segments=(1,)), speed=300),
             _general("乙", "DEPUTY_1", attack=50, intelligence=300),
             _general("丙", "DEPUTY_2", attack=300, intelligence=50)],
            [_general("敌"), _general("敌2", "DEPUTY_1")],
            [_skill(segments=(1,)), BUFF],
            max_rounds=6,
        )
        log = _Log(battle)
        battle.run()
        hits = log.seg_hits()
        self.assertTrue(hits)
        team_a = _team_ids(battle, "甲", "乙", "丙")
        team_b = _team_ids(battle, "敌", "敌2")
        by_actor = {u.unit_id: u for u in battle.context.units.values()}
        for event in hits:
            self.assertIn(event.actor_id, team_a, "执行者是我军")
            self.assertIn(event.target_id, team_b, "目标是敌军")
            self.assertAlmostEqual((event.payload or {}).get("coefficient"), 1.2)
            unit = by_actor[event.actor_id]
            expected = "WEAPON" if unit.attack >= unit.intelligence else "STRATEGY"
            self.assertEqual((event.payload or {}).get("damage_type"), expected,
                             "伤害类型跟随执行者武力/智力较高者")
        self.assertGreater(len({e.actor_id for e in hits}), 1, "执行者在我军中随机")


class Segment2Tests(unittest.TestCase):
    def test_combo_or_activation_up_on_random_ally(self) -> None:
        battle = _build(
            [_general("甲", carried=[BUFF], inherent=_skill(segments=(2,)), speed=300),
             _general("乙", "DEPUTY_1"), _general("丙", "DEPUTY_2")],
            [_general("敌")],
            [_skill(segments=(2,)), BUFF],
            max_rounds=8,
        )
        log = _Log(battle)
        battle.run()
        applied = [(e.payload or {}).get("state_id") for e in log.seg_states()]
        self.assertTrue(applied)
        self.assertEqual(set(applied), {"combo", "arena_activation_up"}, "两种结果都出现")
        self.assertTrue({e.target_id for e in log.seg_states()} <= _team_ids(battle, "甲", "乙", "丙"))

    def test_activation_up_applies_to_both_active_and_assault(self) -> None:
        # 用真实条目的第②段（只留发动率提升候选）在战前施加给甲，在回合开始
        # （战斗尚未结束清场）时读两种战法的发动率。
        from battle_arena.activation_rules import effective_activation_chance
        real = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
        entry = real["skill_library"][SKILL_ID]
        seg2 = next(t for t in entry["triggers"]
                    if t["actions"] and t["actions"][0]["type"] == "state")
        state_action = json.loads(json.dumps(seg2["actions"][0]))
        self.assertEqual(state_action["state_ids"][1]["state_id"], "arena_activation_up")
        self.assertEqual(state_action["state_ids"][1]["rate"], 0.04)
        self.assertNotIn("skill_type", state_action["state_ids"][1], "不限定类型 = 主动与突击都生效")
        state_action["state_ids"] = [state_action["state_ids"][1]]
        state_action["target"] = "SELF"
        skill = {"id": "a_half", "type": "ACTIVE", "activation_chance": 0.5,
                 "target": "SINGLE_DETERMINISTIC_ENEMY",
                 "damage": {"type": "WEAPON", "coefficient": 0.3}}
        assault = {"id": "as_half", "type": "ASSAULT", "activation_chance": 0.5,
                   "damage": {"type": "WEAPON", "coefficient": 0.3}}
        applier = {"id": "applier", "type": "COMMAND", "target": "SELF",
                   "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                                 "actions": [state_action]}]}
        battle = _build(
            [_general("甲", carried=[skill, assault], inherent=applier, speed=300)],
            [_general("敌")], [skill, assault, applier],
        )
        seen = {}

        def snapshot(_event) -> None:
            jia = _unit(battle, "甲")
            for runtime in battle.scheduler._runtimes_of(jia.unit_id):
                seen[runtime.definition.skill_id] = effective_activation_chance(
                    battle.context, battle.systems, runtime
                )

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED, snapshot)
        battle.run()
        self.assertAlmostEqual(seen["a_half"], 0.54, places=9, msg="主动 +4%")
        self.assertAlmostEqual(seen["as_half"], 0.54, places=9, msg="突击也 +4%")


class Segment3Tests(unittest.TestCase):
    """第③段用例一律让持有者只带指挥战法（无主动 / 突击）：持有者普攻造成伤害
    触发后，可被强制发动的候选只有队友的那个战法，不依赖随机抽取结果。"""

    def _records(self, battle, skill_id):
        return [(r.round_no, r.actor_id, r.status)
                for r in battle.scheduler.records if r.skill_id == skill_id]

    def test_forced_cast_activates_without_cooldown(self) -> None:
        # 乙带一个有冷却的主动战法：先被强制发动，同回合轮到乙行动时仍能正常
        # 发动（强制发动不进入冷却）；第 2 回合正常发动的冷却生效、无候选可强制。
        cooled = {"id": "a_cooled", "type": "ACTIVE", "activation_chance": 1.0,
                  "cooldown_rounds": 2, "target": "SINGLE_DETERMINISTIC_ENEMY",
                  "damage": {"type": "WEAPON", "coefficient": 0.3}}
        battle = _build(
            [_general("甲", inherent=_skill(segments=(3,), chance3=1.0), speed=300),
             _general("乙", "DEPUTY_1", carried=[cooled], speed=200)],
            [_general("敌")],
            [_skill(segments=(3,)), cooled],
        )
        battle.run()
        round1 = [status for round_no, _actor, status in self._records(battle, "a_cooled")
                  if round_no == 1]
        self.assertEqual(round1.count("ACTIVATED"), 2, "强制发动 + 正常发动各一次")
        round2 = [status for round_no, _actor, status in self._records(battle, "a_cooled")
                  if round_no == 2]
        self.assertNotIn("ACTIVATED", round2, "正常发动进入冷却；冷却中不可被强制发动")

    def test_forced_cast_skips_preparation(self) -> None:
        battle = _build(
            [_general("甲", inherent=_skill(segments=(3,), chance3=1.0), speed=300),
             _general("乙", "DEPUTY_1", carried=[PREPARED], speed=10)],
            [_general("敌")],
            [_skill(segments=(3,)), PREPARED],
            max_rounds=1,
        )
        battle.run()
        self.assertIn((1, _unit(battle, "乙").unit_id, "ACTIVATED"), self._records(battle, "a_prep"),
                      "准备战法在第 1 回合被直接完整结算（正常流程第 1 回合只会 PREPARING）")

    def test_forced_assault_without_bound_target_hits_random_enemy(self) -> None:
        # 乙只带突击且被震慑（无正常触发途径）→ 突击只能被 force_cast 发动，
        # 脱离普攻 → 打随机敌军。
        battle = _build(
            [_general("甲", inherent=_skill(segments=(3,), chance3=1.0), speed=300),
             _general("乙", "DEPUTY_1", carried=[ASSAULT], inherent=STUN_SELF, speed=10)],
            [_general("敌"), _general("敌2", "DEPUTY_1"), _general("敌3", "DEPUTY_2")],
            [_skill(segments=(3,)), ASSAULT, STUN_SELF],
        )
        log = _Log(battle)
        battle.run()
        self.assertTrue([r for r in battle.scheduler.records
                         if r.skill_id == "a_assault" and r.status == "ACTIVATED"], "突击被强制发动")
        enemies = _team_ids(battle, "敌", "敌2", "敌3")
        assault_hits = [e for e in log.hits
                        if (e.payload or {}).get("source_skill_id") == "a_assault"]
        self.assertTrue(assault_hits)
        self.assertTrue({e.target_id for e in assault_hits} <= enemies, "打的是敌军")

    def test_no_candidate_is_silent(self) -> None:
        # 全队只有触发源一个战法：force_cast 没有其它候选时不报错。
        battle = _build(
            [_general("甲", carried=[BUFF], inherent=_skill(segments=(3,), chance3=1.0), speed=300)],
            [_general("敌")],
            [_skill(segments=(3,)), BUFF],
        )
        battle.run()   # 不抛异常即可

    def test_real_entry_shape(self) -> None:
        raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
        entry = raw["skill_library"][SKILL_ID]
        self.assertEqual(entry["name"], "胜勇逐寇")
        self.assertEqual(entry["type"], "COMMAND")
        # v4.76：每段一条触发器（三个时机共用上限），不再拆成"发动后 / 伤害后"两条
        self.assertEqual([t["chance"] for t in entry["triggers"]], [0.4, 0.4, 0.04])
        for trigger in entry["triggers"]:
            self.assertEqual(trigger["max_fires_per_round"], 4)
            self.assertEqual(trigger["event"], [*CAST_EVENTS, "DAMAGE_DEALT"])
            self.assertEqual(trigger["conditions"], {"subject_side": "SELF"})
        configs = json.loads((ROOT / "data" / "skill_config.json").read_text(encoding="utf-8"))["skills"]
        self.assertIn("每回合最多触发四次", configs[SKILL_ID]["description"])


class ForceCastConfigTests(unittest.TestCase):
    def test_validation(self) -> None:
        for bad, message in (
            ({"type": "force_cast", "skill_types": ["COMMAND"]}, "只能是 ACTIVE 或 ASSAULT"),
            ({"type": "force_cast", "skill_types": []}, "必须是非空"),
            ({"type": "force_cast", "foo": 1}, "未知键"),
        ):
            with self.subTest(bad=bad):
                skill = {"id": "bad", "type": "COMMAND", "target": "SELF",
                         "triggers": [{"event": "ROUND_START", "chance": 1.0, "actions": [bad]}]}
                with self.assertRaisesRegex(ConfigError, message):
                    _build([_general("甲", inherent=skill)], [_general("乙")], [skill])

    def test_skill_types_active_only_excludes_assault(self) -> None:
        # 乙只带突击且被震慑（突击无正常触发途径）：skill_types 限定主动时，
        # 突击记录应为空。
        skill = _skill(segments=(3,), chance3=1.0)
        for trigger in skill["triggers"]:
            trigger["actions"][0]["skill_types"] = ["ACTIVE"]
        battle = _build(
            [_general("甲", carried=[BUFF], inherent=skill, speed=300),
             _general("乙", "DEPUTY_1", carried=[ASSAULT], inherent=STUN_SELF, speed=10)],
            [_general("敌")],
            [skill, BUFF, ASSAULT, STUN_SELF],
        )
        battle.run()
        self.assertTrue([r for r in battle.scheduler.records if r.skill_id == "a_buff"],
                        "前置：第③段确实在发动战法（主动候选）")
        # 震慑只阻挡一次行动：第 1 回合乙无法普攻（突击没有正常触发途径），
        # 这一回合若出现突击记录只可能来自 force_cast。第 2 回合起乙恢复正常，
        # 普攻命中后突击会正常触发，不在断言范围内。
        self.assertEqual(
            [r for r in battle.scheduler.records
             if r.skill_id == "a_assault" and r.round_no == 1],
            [], "skill_types 限定主动时第 1 回合不会强制发动突击",
        )


if __name__ == "__main__":
    unittest.main()

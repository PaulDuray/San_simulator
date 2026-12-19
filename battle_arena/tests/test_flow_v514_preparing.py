# -*- coding:utf-8 -*-
"""v5.14 需准备战法的事件流程（用户 2026-12-19 口径）。

准备回合：恐惧 → 发动率 → 发动战法（``ACTIVE_SKILL_BEFORE``，神机妙算取消
窗口）→ 准备开始（``PREPARE_SKILL_START``）→ 跳过 / 减回合判定 → 准备前
效果（目标选择后发布一次 ``ACTIVE_SKILL_CAST``）→ 准备前效果完成
（``PREPARE_EFFECTS_FINISHED``）→ 开始准备（``PREPARE_STARTED``）。
下次行动：准备完成（``PREPARE_FINISHED``）→ 正式效果（目标选择后再发布
一次 CAST）→ 战法发动后（``ACTIVE_SKILL_AFTER``，只在这里发一次）。
跳过准备 / 明策强制发动：开始准备、准备完成紧挨着发，同回合走完。

观察手法：每个时机挂一个「对敌军主将打 0.01 谋略伤害」的探针，用
DAMAGE_DEALT 的 source_skill_id / 回合 / 序号还原事件序。准备类事件只对
拥有者本人成立，探针挂在施放者自己的战法上；发动前 / 目标发布 / 发动后
由队友以 subject_side ANY 观察。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.report import render_report

SPY_DAMAGE = {
    "type": "damage", "damage_type": "STRATEGY", "coefficient": 0.01,
    "target": "SINGLE_ENEMY_COMMANDER",
}


def _g(name, position="COMMANDER", *, speed=100, troops=100000, **extra):
    base = {
        "name": name, "position": position, "attack": 100, "defense": 100,
        "speed": speed, "intelligence": 100, "troops": troops,
    }
    base.update(extra)
    return base


def _spy(skill_id, events, *, conditions=None):
    """探针战法：在给定时机对敌军主将打 0.01 谋略伤害。"""

    return {
        "id": skill_id, "name": skill_id, "type": "COMMAND", "target": "SELF",
        "triggers": [{
            "event": event,
            "conditions": dict(conditions or {}),
            "chance": 1.0,
            "actions": [dict(SPY_DAMAGE)],
        } for event in events],
    }


# 准备前效果完成 + 开始准备（同一回合先后连发）。
EFFECTS_DONE_SPY = _spy(
    "prep_effects_done", ["PREPARE_EFFECTS_FINISHED", "PREPARE_STARTED"],
)
# 准备完成。
WAIT_SPY = _spy("prep_wait", ["PREPARE_FINISHED"])
# 发动战法 / 目标发布 / 发动后。
CAST_SPY = _spy(
    "cast_spy",
    ["ACTIVE_SKILL_BEFORE", "ACTIVE_SKILL_CAST", "ACTIVE_SKILL_AFTER"],
    conditions={"subject_side": "ANY"},
)


def _prep_skill(skill_id, *, with_prepare_effects, prepare_events=()):
    """需准备的战法本体，可自带准备类时机的探针。"""

    skill = {
        "id": skill_id, "name": skill_id, "type": "ACTIVE",
        "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
        "preparation": "REQUIRED",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
        "triggers": [{
            "event": event, "chance": 1.0, "actions": [dict(SPY_DAMAGE)],
        } for event in prepare_events],
    }
    if with_prepare_effects:
        skill["prepare_effects"] = [
            {"type": "state", "state_id": "barrier", "target": "SELF",
             "duration": 2},
        ]
    return skill


CANCEL_ENEMY_CAST = {
    "id": "cancel_enemy_cast", "name": "取消敌方发动", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{
        "event": "ACTIVE_SKILL_BEFORE", "conditions": {"subject_side": "ENEMY"},
        "chance": 1.0, "actions": [{"type": "cancel_active_skill"}],
    }],
}
SKIP_PREP = {
    "id": "skip_prep", "name": "锦囊妙计探针", "type": "COMMAND", "target": "SELF",
    "triggers": [{
        "event": "ROUND_START", "chance": 1.0, "trigger_round": 1,
        "actions": [{"type": "state", "state_id": "arena_activation_up",
                     "rate": 1.0, "skill_type": "ACTIVE",
                     "skill_slot": "INHERENT", "skip_prepare_chance": 1.0,
                     "target": "SINGLE_ALLY_PRIORITY_COMMANDER", "duration": 1,
                     "removable": True}],
    }],
}
MING_CE_SELF = {
    "id": "ming_ce_self", "name": "明策施加", "type": "COMMAND", "target": "SELF",
    "triggers": [{
        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
        "actions": [{"type": "state", "state_id": "ming_ce", "effect_chance": 1.0,
                     "target": "SELF", "duration": 9, "removable": True}],
    }],
}


def _run(caster, ally, enemy, library, *, rounds=2, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed, "skill_library": library,
        "teams": [{"generals": [caster, ally]}, {"generals": [enemy]}],
    })
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _hits(battle, skill_id, *, damage_type="STRATEGY"):
    """某战法造成的伤害事件：[(回合, 序号)]。"""

    return [
        (event.round_no, event.sequence)
        for event in battle.context.event_bus.history
        if event.event_type.name == "DAMAGE_DEALT"
        and (event.payload or {}).get("source_skill_id") == skill_id
        and (event.payload or {}).get("damage_type") == damage_type
    ]


def _barrier_applied(battle, owner_id):
    return [
        (event.round_no, event.sequence)
        for event in battle.context.event_bus.history
        if event.event_type.name == "STATE_APPLIED"
        and (event.payload or {}).get("state_id") == "barrier"
        and event.target_id == owner_id
    ]


def _round(rows, round_no):
    return [sequence for r, sequence in rows if r == round_no]


class PreparingEventFlowTests(unittest.TestCase):
    def test_without_prepare_effects(self) -> None:
        battle = _run(
            _g("甲", speed=300, inherent_skill="prep_probe",
               carried_skills=["prep_effects_done", "prep_wait"]),
            _g("乙", "DEPUTY_1", speed=5, carried_skills=["cast_spy"]),
            _g("敌", speed=10),
            {"prep_probe": _prep_skill(
                "prep_probe", with_prepare_effects=False,
                prepare_events=("PREPARE_SKILL_START",)),
             "prep_effects_done": EFFECTS_DONE_SPY, "prep_wait": WAIT_SPY,
             "cast_spy": CAST_SPY},
        )
        start = _hits(battle, "prep_probe")        # 准备开始
        started = _hits(battle, "prep_effects_done")  # 只会命中「开始准备」
        cast = _hits(battle, "cast_spy")           # 发动战法 / 目标发布 / 发动后
        main = _hits(battle, "prep_probe", damage_type="WEAPON")

        # 准备回合：发动战法 → 准备开始 → 开始准备（没有准备前效果，
        # 不发准备前效果完成，也没有准备前效果段的目标发布）。
        self.assertEqual(len(_round(cast, 1)), 1, "准备回合只发发动战法")
        self.assertEqual(len(_round(start, 1)), 1)
        self.assertEqual(len(_round(started, 1)), 1)
        self.assertLess(_round(cast, 1)[0], _round(start, 1)[0],
                        "发动战法（取消窗口）在准备开始之前")
        self.assertLess(_round(start, 1)[0], _round(started, 1)[0])
        self.assertEqual(_round(main, 1), [], "准备回合不结算正式效果")

        # 第二回合：准备完成 → 目标发布 → 正式伤害 → 发动后（只发一次）。
        finished = _round(_hits(battle, "prep_wait"), 2)
        self.assertEqual(len(finished), 1)
        r2_cast = _round(cast, 2)
        self.assertEqual(len(r2_cast), 2, "第二回合：目标发布 + 发动后")
        self.assertLess(finished[0], r2_cast[0], "准备完成在目标发布之前")
        self.assertLess(r2_cast[0], _round(main, 2)[0], "目标发布在效果之前")
        self.assertLess(_round(main, 2)[0], r2_cast[1], "发动后在效果之后")

    def test_with_prepare_effects(self) -> None:
        battle = _run(
            _g("甲", speed=300, inherent_skill="prep_probe",
               carried_skills=["prep_effects_done", "prep_wait"]),
            _g("乙", "DEPUTY_1", speed=5, carried_skills=["cast_spy"]),
            _g("敌", speed=10),
            {"prep_probe": _prep_skill(
                "prep_probe", with_prepare_effects=True,
                prepare_events=("PREPARE_SKILL_START",)),
             "prep_effects_done": EFFECTS_DONE_SPY, "prep_wait": WAIT_SPY,
             "cast_spy": CAST_SPY},
        )
        start = _round(_hits(battle, "prep_probe"), 1)
        after_effects = _round(_hits(battle, "prep_effects_done"), 1)
        barrier = _round(_barrier_applied(battle, "A1"), 1)
        r1_cast = _round(_hits(battle, "cast_spy"), 1)

        # 准备回合：发动战法 → 准备开始 → 准备前效果的目标发布 → 准备前效果
        # → 准备前效果完成 → 开始准备。
        self.assertEqual(len(r1_cast), 2, "发动战法 + 准备前效果段的目标发布")
        self.assertEqual(len(barrier), 1)
        self.assertEqual(len(after_effects), 2, "准备前效果完成 + 开始准备")
        order = [r1_cast[0], start[0], r1_cast[1], barrier[0],
                 after_effects[0], after_effects[1]]
        self.assertEqual(order, sorted(order))

        # 第二回合：准备完成 → 目标发布 → 正式伤害 → 发动后。
        finished = _round(_hits(battle, "prep_wait"), 2)
        r2_cast = _round(_hits(battle, "cast_spy"), 2)
        main = _round(_hits(battle, "prep_probe", damage_type="WEAPON"), 2)
        self.assertEqual(len(finished), 1)
        self.assertEqual(len(r2_cast), 2)
        order = [finished[0], r2_cast[0], main[0], r2_cast[1]]
        self.assertEqual(order, sorted(order))
        self.assertEqual(
            len(_hits(battle, "cast_spy")), 4,
            "目标发布两次（准备前效果段 + 正式段），发动后一次，发动前一次",
        )

    def test_cancelled_cast_has_no_further_events(self) -> None:
        # 敌方神机妙算式取消：发动战法之后不再有任何时机。
        battle = _run(
            _g("甲", speed=300, inherent_skill="prep_probe",
               carried_skills=["prep_effects_done", "prep_wait"]),
            _g("乙", "DEPUTY_1", speed=5),
            _g("敌", speed=10, carried_skills=["cancel_enemy_cast"]),
            {"prep_probe": _prep_skill(
                "prep_probe", with_prepare_effects=True,
                prepare_events=("PREPARE_SKILL_START",)),
             "prep_effects_done": EFFECTS_DONE_SPY, "prep_wait": WAIT_SPY,
             "cancel_enemy_cast": CANCEL_ENEMY_CAST},
        )
        # 取消探针自身不打伤害（只挂 cancel_active_skill），因此这里用
        # 施放者侧的探针断言：准备开始 / 准备前效果完成 / 开始准备 / 准备完成
        # 全都没有触发，正式伤害也没有发生。
        self.assertEqual(_hits(battle, "prep_probe"), [])
        self.assertEqual(_hits(battle, "prep_effects_done"), [])
        self.assertEqual(_hits(battle, "prep_wait"), [])
        self.assertEqual(_barrier_applied(battle, "A1"), [])

    def test_skip_preparation_resolves_same_round(self) -> None:
        # 锦囊妙计式 100% 跳过准备：准备前效果 → 准备前效果完成 → 开始准备
        # → 准备完成（紧挨）→ 目标发布 → 正式伤害 → 发动后，同回合走完。
        battle = _run(
            _g("甲", speed=300, inherent_skill="prep_probe",
               carried_skills=["prep_effects_done", "prep_wait"]),
            _g("乙", "DEPUTY_1", speed=5, carried_skills=["skip_prep",
                                                          "cast_spy"]),
            _g("敌", speed=10),
            {"prep_probe": _prep_skill(
                "prep_probe", with_prepare_effects=True,
                prepare_events=("PREPARE_SKILL_START",)),
             "skip_prep": SKIP_PREP, "cast_spy": CAST_SPY,
             "prep_effects_done": EFFECTS_DONE_SPY, "prep_wait": WAIT_SPY},
        )
        start = _round(_hits(battle, "prep_probe"), 1)
        barrier = _round(_barrier_applied(battle, "A1"), 1)
        after_effects = _round(_hits(battle, "prep_effects_done"), 1)
        finished = _round(_hits(battle, "prep_wait"), 1)
        r1_cast = _round(_hits(battle, "cast_spy"), 1)
        main = _round(_hits(battle, "prep_probe", damage_type="WEAPON"), 1)
        self.assertEqual(len(r1_cast), 4,
                         "发动战法 + 目标发布 ×2（准备前效果段 / 正式段）+ 发动后")
        self.assertEqual(len(after_effects), 2, "准备前效果完成 + 开始准备")
        self.assertEqual(len(finished), 1, "准备完成紧跟着开始准备")
        self.assertEqual(len(main), 1, "正式效果同回合结算")
        order = [
            r1_cast[0], start[0], r1_cast[1], barrier[0],
            after_effects[0], after_effects[1], finished[0],
            r1_cast[2], main[0], r1_cast[3],
        ]
        self.assertEqual(order, sorted(order))

    def test_ming_ce_forced_preparing_skill(self) -> None:
        # 队友乙的准备战法开始准备 → 明策强制发动甲的准备类战法（有准备前
        # 效果）：不发发动战法（没有取消窗口）；目标发布照发（准备前效果段
        # 与正式段各一次）；准备前效果 → 准备前效果完成 → 开始准备 →
        # 准备完成（紧挨）→ 正式效果 → 发动后，同回合走完。
        # 明策只在该战法「开始准备」时触发，所以必须另有一个准备战法来
        # 触发它；准备类探针又只能挂在施放者身上、且对施放者的每个准备类
        # 时机都触发，因此三个时机各用一个探针战法区分。
        battle = _run(
            _g("甲", speed=5, inherent_skill="prep_forced",
               carried_skills=["started_probe", "finished_probe"]),
            _g("乙", "DEPUTY_1", speed=300, inherent_skill="ming_trigger",
               carried_skills=["ming_ce_self", "cast_spy"]),
            _g("敌", speed=10),
            {"prep_forced": _prep_skill(
                "prep_forced", with_prepare_effects=True,
                prepare_events=("PREPARE_EFFECTS_FINISHED",)),
             "started_probe": _spy("started_probe", ["PREPARE_STARTED"]),
             "finished_probe": _spy("finished_probe", ["PREPARE_FINISHED"]),
             "ming_trigger": _prep_skill(
                 "ming_trigger", with_prepare_effects=False),
             "ming_ce_self": MING_CE_SELF, "cast_spy": CAST_SPY},
            rounds=1,
        )
        effects = _round(_hits(battle, "prep_forced"), 1)
        started = _round(_hits(battle, "started_probe"), 1)
        finished = _round(_hits(battle, "finished_probe"), 1)
        main = _round(_hits(battle, "prep_forced", damage_type="WEAPON"), 1)
        cast = _round(_hits(battle, "cast_spy"), 1)
        barrier = _round(_barrier_applied(battle, "A1"), 1)

        # 乙先行动：发动战法（ming_trigger）→ 明策强制发动；随后轮到甲，
        # 本体照常再发动一次（目标发布、准备前效果完成、开始准备各多一次）。
        self.assertEqual(len(cast), 6)
        order = [
            cast[0],        # 乙 发动战法
            cast[1],        # 强制发动：准备前效果段的目标发布
            barrier[0],     # 强制发动的准备前效果
            effects[0],     # 准备前效果完成
            started[0],     # 开始准备
            finished[0],    # 准备完成（紧挨着开始准备）
            cast[2],        # 强制发动：正式段的目标发布
            main[0],        # 正式效果
            cast[3],        # 强制发动的「战法发动后」
            cast[4],        # 甲 发动战法
            cast[5],        # 甲 准备前效果段的目标发布
            effects[1], started[1],
        ]
        self.assertEqual(order, sorted(order))
        self.assertEqual(len(finished), 1, "强制发动的准备完成只发一次")
        self.assertEqual(
            len(effects), 2, "强制发动一次 + 本体一次 = 准备前效果完成 ×2")
        self.assertEqual(len(main), 1, "同回合结算正式效果")

    def test_report_lines_unchanged(self) -> None:
        battle = _run(
            _g("甲", speed=300, inherent_skill="prep_probe"),
            _g("乙", "DEPUTY_1", speed=5, carried_skills=[]),
            _g("敌", speed=10),
            {"prep_probe": _prep_skill("prep_probe", with_prepare_effects=False)},
        )
        text = render_report(
            battle.context, battle.scheduler.records)
        self.assertIn("准备发动", text)
        self.assertIn("准备完成，发动", text)


if __name__ == "__main__":
    unittest.main()

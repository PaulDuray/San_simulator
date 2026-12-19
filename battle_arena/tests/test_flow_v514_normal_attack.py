# -*- coding:utf-8 -*-
"""v5.14 普攻目标选择——锁定 → 嘲讽覆盖锁定 → 援护；混乱压过三者
（用户 2026-12-19 口径）。

- 发动普攻（``NORMAL_ATTACK_START``）在目标选择之前，是锁定类效果
  （``redirect_normal_attack``）的作用点；
- 普攻目标发布（``NORMAL_ATTACK_BEFORE``）在锁定 / 嘲讽 / 援护之后，
  ``TRIGGER_TARGET`` 即最终普攻目标；
- 目标固定的额外普攻（写了目标的 ``normal_attack`` 动作）不受锁定 / 嘲讽
  影响；决斗与反击本来就不经过这条链。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config


def _g(name, position="COMMANDER", *, speed=100, attack=200, defense=200,
       intelligence=200, troops=100000, **extra):
    base = {
        "name": name, "position": position, "attack": attack,
        "defense": defense, "speed": speed, "intelligence": intelligence,
        "troops": troops,
    }
    base.update(extra)
    return base


def _battle(teams, skills, *, rounds=2, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed, "skill_library": skills,
        "teams": [{"generals": team} for team in teams],
    })
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _events(battle, name):
    return [
        event for event in battle.context.event_bus.history
        if event.event_type.name == name
    ]


def _pre_battle(state_id, skill_id, *, target="SELF", duration=5, **params):
    return {
        "id": skill_id, "name": skill_id, "type": "COMMAND", "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [dict(
                {"type": "state", "state_id": state_id, "target": target,
                 "duration": duration, "removable": True}, **params
            )],
        }],
    }


# 普攻目标锁定敌方主将（v5.14：挂 NORMAL_ATTACK_START）。
LOCK_SELF = {
    "id": "lock_self", "name": "普攻锁定", "type": "COMMAND", "target": "SELF",
    "triggers": [{
        "event": "NORMAL_ATTACK_START", "chance": 1.0,
        "actions": [{"type": "redirect_normal_attack", "target": "ENEMY_COMMANDER"}],
    }],
}
TAUNT_CASTER = _pre_battle(
    "taunt", "taunt_caster", target="FIXED_ALL_ENEMIES", duration=9,
)
CONFUSION_CASTER = _pre_battle(
    "confusion", "confusion_caster", target="FIXED_ALL_ENEMIES", duration=9,
)
GUARD_FOR_COMMANDER = _pre_battle(
    "guard", "guard_for_commander",
    target="SINGLE_ALLY_PRIORITY_COMMANDER", duration=9,
)
# 发动普攻观察者：给自己施加洞察（标记「已在目标选择之前触发」）。
START_SPY = {
    "id": "start_spy", "name": "发动普攻观察", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{
        "event": "NORMAL_ATTACK_START", "chance": 1.0,
        "actions": [{"type": "state", "state_id": "insight", "target": "SELF",
                     "duration": 1, "removable": True}],
    }],
}
# 普攻目标发布观察者：对 TRIGGER_TARGET 打 0.01（记录发布的目标）。
BEFORE_SPY = {
    "id": "before_spy", "name": "目标发布观察", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{
        "event": "NORMAL_ATTACK_BEFORE", "chance": 1.0,
        "actions": [{"type": "damage", "damage_type": "STRATEGY",
                     "coefficient": 0.01, "target": "TRIGGER_TARGET"}],
    }],
}
EXTRA_ATTACK_HIGHEST_ATTACK = {
    "id": "extra_attack", "name": "定点额外普攻", "type": "ACTIVE",
    "activation_chance": 1.0,
    "actions": [{"type": "normal_attack", "target": "SINGLE_HIGHEST_ATTACK_ENEMY"}],
}


def _normal_hit_targets(battle, actor_id):
    return [
        event.target_id for event in _events(battle, "DAMAGE_DEALT")
        if event.actor_id == actor_id
        and (event.payload or {}).get("source_type") == "NORMAL_ATTACK"
    ]


class NormalAttackTargetRuleTests(unittest.TestCase):
    def test_taunt_overrides_lock(self) -> None:
        # 敌主将普攻锁定 100%；我军副将嘲讽全体敌人。嘲讽覆盖锁定：
        # 敌主将的普攻全部打嘲讽来源（副将），而不是锁定的我军主将。
        battle = _battle(
            [
                [_g("主将", speed=50, attack=1),
                 _g("嘲讽副将", "DEPUTY_1", speed=60, attack=1,
                    carried_skills=["taunt_caster"])],
                [_g("敌主将", speed=90, attack=300, carried_skills=["lock_self"])],
            ],
            {"lock_self": LOCK_SELF, "taunt_caster": TAUNT_CASTER},
            rounds=3,
        )
        targets = _normal_hit_targets(battle, "B1")
        self.assertTrue(targets)
        self.assertEqual(set(targets), {"A2"}, "嘲讽覆盖锁定")

    def test_lock_without_taunt_hits_enemy_commander(self) -> None:
        battle = _battle(
            [
                [_g("主将", speed=50, attack=1),
                 _g("副将", "DEPUTY_1", speed=60, attack=1)],
                [_g("敌主将", speed=90, attack=300, carried_skills=["lock_self"])],
            ],
            {"lock_self": LOCK_SELF},
            rounds=3,
        )
        targets = _normal_hit_targets(battle, "B1")
        self.assertTrue(targets)
        self.assertEqual(set(targets), {"A1"}, "锁定生效：普攻全部打我军主将")

    def test_confusion_beats_lock_and_taunt(self) -> None:
        # 敌主将锁定 100% 且被嘲讽，同时处于混乱：目标在敌军中随机，
        # 锁定与嘲讽都不生效。
        seen = set()
        for seed in range(1, 13):
            battle = _battle(
                [
                    [_g("主将", speed=50, attack=1),
                     _g("嘲讽副将", "DEPUTY_1", speed=60, attack=1,
                        carried_skills=["taunt_caster", "confusion_caster"])],
                    [_g("敌主将", speed=90, attack=300,
                        carried_skills=["lock_self"])],
                ],
                {"lock_self": LOCK_SELF, "taunt_caster": TAUNT_CASTER,
                 "confusion_caster": CONFUSION_CASTER},
                rounds=2, seed=seed,
            )
            seen.update(_normal_hit_targets(battle, "B1"))
        self.assertEqual(seen, {"A1", "A2"},
                         "混乱下敌我不分随机选人——既不锁定主将也不打嘲讽来源")

    def test_guard_applies_after_lock(self) -> None:
        # 敌主将锁定我军主将；我军主将被第三人援护：锁定 → 援护，
        # 敌主将的普攻全部落到援护者身上（无锁定时约一半会直接打到副将）。
        battle = _battle(
            [
                [_g("主将", speed=50, attack=1),
                 _g("副将", "DEPUTY_1", speed=60, attack=1),
                 _g("援护者", "DEPUTY_2", speed=61, attack=1,
                    carried_skills=["guard_for_commander"])],
                [_g("敌主将", speed=90, attack=300, carried_skills=["lock_self"])],
            ],
            {"lock_self": LOCK_SELF, "guard_for_commander": GUARD_FOR_COMMANDER},
            rounds=3,
        )
        targets = _normal_hit_targets(battle, "B1")
        self.assertTrue(targets)
        self.assertEqual(set(targets), {"A3"}, "锁定后的目标再被援护转移")


class NormalAttackEventTests(unittest.TestCase):
    def test_start_fires_before_selection_and_publish_carries_final_target(self):
        # 发动普攻（洞察标记）先于目标发布；目标发布时 TRIGGER_TARGET
        # 已是锁定后的最终目标。
        battle = _battle(
            [
                [_g("主将", speed=50, attack=1),
                 _g("副将", "DEPUTY_1", speed=60, attack=1)],
                [_g("敌主将", speed=90, attack=300, inherent_skill="lock_self",
                    carried_skills=["start_spy", "before_spy"])],
            ],
            {"lock_self": LOCK_SELF, "start_spy": START_SPY,
             "before_spy": BEFORE_SPY},
            rounds=1,
        )
        insight = [
            event for event in _events(battle, "STATE_APPLIED")
            if (event.payload or {}).get("state_id") == "insight"
        ]
        published = [
            event for event in _events(battle, "DAMAGE_DEALT")
            if (event.payload or {}).get("source_skill_id") == "before_spy"
        ]
        self.assertTrue(insight, "发动普攻时机应触发")
        self.assertTrue(published, "普攻目标发布时机应触发")
        self.assertLess(
            min(event.sequence for event in insight),
            min(event.sequence for event in published),
            "发动普攻在目标发布之前",
        )
        self.assertEqual(
            {event.target_id for event in published}, {"A1"},
            "目标发布的 TRIGGER_TARGET 是锁定后的最终目标（我军主将）",
        )

    def test_fixed_target_extra_attack_ignores_lock_and_taunt(self) -> None:
        # 敌主将锁定 100% 且被嘲讽；其战法发起一次目标固定的额外普攻
        # （打武力最高的敌军 = 我军副将2）：额外普攻不受锁定 / 嘲讽影响；
        # 随后的常规普攻按嘲讽打嘲讽来源。
        battle = _battle(
            [
                [_g("主将", speed=50, attack=1),
                 _g("嘲讽副将", "DEPUTY_1", speed=60, attack=1,
                    carried_skills=["taunt_caster"]),
                 _g("武夫", "DEPUTY_2", speed=61, attack=900)],
                [_g("敌主将", speed=90, attack=300,
                    inherent_skill="extra_attack", carried_skills=["lock_self"])],
            ],
            {"extra_attack": EXTRA_ATTACK_HIGHEST_ATTACK,
             "lock_self": LOCK_SELF, "taunt_caster": TAUNT_CASTER},
            rounds=1,
        )
        targets = _normal_hit_targets(battle, "B1")
        self.assertEqual(set(targets), {"A2", "A3"},
                         "定点额外普攻打武力最高者，常规普攻被嘲讽钉在嘲讽来源")

    def test_lock_action_rejected_outside_start_event(self) -> None:
        bad = {
            "id": "bad_lock", "name": "旧写法锁定", "type": "COMMAND",
            "target": "SELF",
            "triggers": [{
                "event": "NORMAL_ATTACK_BEFORE", "chance": 1.0,
                "actions": [{"type": "redirect_normal_attack"}],
            }],
        }
        with self.assertRaises(ConfigError) as caught:
            parse_config({
                "max_rounds": 1,
                "teams": [
                    {"generals": [_g("甲", inherent_skill="bad_lock")]},
                    {"generals": [_g("乙")]},
                ],
                "skill_library": {"bad_lock": bad},
            })
        self.assertIn("NORMAL_ATTACK_START", str(caught.exception))


if __name__ == "__main__":
    unittest.main()

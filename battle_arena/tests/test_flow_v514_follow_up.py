# -*- coding:utf-8 -*-
"""v5.14 附加动作——伤害动作的 ``follow_up``，挂在「造成/受到伤害后」
（用户 2026-12-19 口径：不设「伤害完成」时机）。

- 伤害真实发生后执行，目标恒继承本次伤害的实际目标（护卫转移后为护卫
  来源）；原生写法（``damage`` 条目）与动作写法（``damage`` 动作）都支持；
- 触发判定与「伤害后」触发器同口径：实际损兵 > 0，或抵御把伤害降为 0。
  被规避、伤害减到 0 都不执行——例：a 对 b 发动当锋摧决，b 规避了伤害，
  伪报就无法施加；
- 目标被这段伤害打死则跳过（不跳过时状态会真的落到尸体上）；只做一层；
- 顺序在「伤害后」观察者之后，与原生写法「伤害之后接施加状态」一致；
- 多目标逐个、多段逐段各判一次。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config


def _g(name, position="COMMANDER", *, speed=100, troops=10000, **extra):
    base = {
        "name": name, "position": position, "attack": 100, "defense": 100,
        "speed": speed, "intelligence": 100, "troops": troops,
    }
    base.update(extra)
    return base


def _pre_battle(skill_id, state_id, **params):
    """指挥探针：战前给自己施加某状态。"""

    return {
        "id": skill_id, "name": skill_id, "type": "COMMAND", "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [dict(
                {"type": "state", "state_id": state_id, "target": "SELF",
                 "duration": 5, "removable": True}, **params
            )],
        }],
    }


# 附加动作标记：给伤害目标施加洞察（看落在谁身上）。
FU_INSIGHT = {"type": "state", "state_id": "insight", "duration": 2}
# 附加动作标记：再打一段 0.01 谋略伤害（看次数与先后）。
FU_JAB = {"type": "damage", "damage_type": "STRATEGY", "coefficient": 0.01}

# 副将战前给除自己外全体施加护卫（自己成为护卫来源）——谋略范围。
ESCORT_STRATEGY = {
    "id": "escort_strategy", "name": "护卫施加", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "escort", "target": "FIXED_ALL_ALLIES",
         "duration": 9, "removable": True,
         "redirect_damage_types": ["STRATEGY"]},
    ]}],
}
# 「受到伤害后」观察者：对自己打 0.02 谋略伤害（记录伤害后时机的位置）。
OBSERVER = {
    "id": "observer", "name": "受到伤害后观察", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{
        "event": "DAMAGE_RECEIVED", "chance": 1.0,
        "actions": [{"type": "damage", "damage_type": "STRATEGY",
                     "coefficient": 0.02, "target": "SELF"}],
    }],
}


def _follow_ups(follow_up):
    """附加动作列表：单个动作或列表都可以。"""

    if isinstance(follow_up, list):
        return [dict(entry) for entry in follow_up]
    return [dict(follow_up)]


def _native(follow_up, *, coefficient=0.5, target="SINGLE_ENEMY_COMMANDER"):
    """原生写法：damage 条目里写 follow_up。"""

    return {
        "id": "p", "name": "p", "type": "ACTIVE", "activation_chance": 1.0,
        "target": target,
        "damage": {
            "type": "STRATEGY", "coefficient": coefficient,
            "follow_up": _follow_ups(follow_up),
        },
    }


def _damage_action(follow_up, *, coefficient=0.5,
                   target="SINGLE_ENEMY_COMMANDER"):
    """动作写法的单段伤害：damage 动作里写 follow_up。"""

    return {
        "type": "damage", "damage_type": "STRATEGY",
        "coefficient": coefficient, "target": target,
        "follow_up": _follow_ups(follow_up),
    }


def _actions(*actions):
    return {
        "id": "p", "name": "p", "type": "ACTIVE", "activation_chance": 1.0,
        "actions": list(actions),
    }


def _battle(skill, b_team, library=None, *, rounds=1, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {"p": skill, **(library or {})},
        "teams": [
            {"generals": [_g("甲", speed=300, inherent_skill="p")]},
            {"generals": b_team},
        ],
    })
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _events(battle, name):
    return [
        event for event in battle.context.event_bus.history
        if event.event_type.name == name
    ]


def _hits(battle, skill_id):
    """某战法造成的伤害：[(序号, 目标, 伤害)]。"""

    return [
        (event.sequence, event.target_id,
         int((event.payload or {}).get("damage") or 0))
        for event in _events(battle, "DAMAGE_DEALT")
        if (event.payload or {}).get("source_skill_id") == skill_id
    ]


def _applied(battle, state_id):
    """某状态的施加事件：[(序号, 目标, 来源战法)]。"""

    return [
        (event.sequence, event.target_id,
         (event.payload or {}).get("source_skill_id"))
        for event in _events(battle, "STATE_APPLIED")
        if (event.payload or {}).get("state_id") == state_id
    ]


def _pattern(battle):
    """战法 p 的伤害序列：[(目标, 主伤害 / 附加的小伤害)]。"""

    return [
        (target, "main" if damage > 100 else "jab")
        for _, target, damage in _hits(battle, "p")
    ]


class FollowUpExecutionTests(unittest.TestCase):
    def test_native_and_action_forms_hit_damage_target(self) -> None:
        for label, skill in (
            ("原生写法", _native(FU_INSIGHT)),
            ("动作写法", _actions(_damage_action(FU_INSIGHT))),
        ):
            with self.subTest(label):
                battle = _battle(skill, [_g("乙")])
                hits = _hits(battle, "p")
                applied = _applied(battle, "insight")
                self.assertEqual(len(hits), 1)
                self.assertEqual(
                    applied, [(applied[0][0], "B1", "p")],
                    "附加动作落在伤害目标身上，归因到伤害来源战法",
                )
                self.assertLess(
                    hits[0][0], applied[0][0], "附加动作在伤害之后执行"
                )

    def test_follow_up_follows_escort_redirect(self) -> None:
        battle = _battle(
            _native(FU_INSIGHT),
            [_g("乙"), _g("丙", "DEPUTY_1", carried_skills=["escort_strategy"])],
            {"escort_strategy": ESCORT_STRATEGY},
        )
        self.assertEqual(
            [target for _, target, _ in _hits(battle, "p")], ["B2"],
            "谋略伤害转给护卫来源",
        )
        self.assertEqual(
            [(target, source) for _, target, source in _applied(battle, "insight")],
            [("B2", "p")],
            "附加动作跟随护卫来源，不落在原目标身上",
        )

    def test_evaded_damage_runs_no_follow_up(self) -> None:
        # 用户例：a 对 b 发动当锋摧决，b 规避了当锋摧决的伤害，那么伪报就
        # 无法施加。
        false_report = {
            "type": "state", "state_id": "false_report", "duration": 2,
        }
        battle = _battle(
            _native(false_report),
            [_g("乙", carried_skills=["evasion_self"])],
            {"evasion_self": _pre_battle(
                "evasion_self", "evasion", effect_chance=1.0)},
        )
        prevented = [
            event for event in _events(battle, "DAMAGE_PREVENTED")
            if (event.payload or {}).get("source_skill_id") == "p"
        ]
        self.assertEqual(len(prevented), 1, "战法伤害被规避")
        self.assertEqual(_applied(battle, "false_report"), [])
        self.assertEqual(
            battle.context.states.find(owner_id="B1", state_id="false_report"),
            [],
        )

    def test_barrier_zero_damage_still_runs_follow_up(self) -> None:
        battle = _battle(
            _native(FU_INSIGHT),
            [_g("乙", carried_skills=["barrier_self"])],
            {"barrier_self": _pre_battle("barrier_self", "barrier")},
        )
        self.assertEqual(
            [(target, damage) for _, target, damage in _hits(battle, "p")],
            [("B1", 0)],
            "抵御把伤害降为 0",
        )
        self.assertEqual(
            [target for _, target, _ in _applied(battle, "insight")],
            ["B1"],
            "抵御算发生过伤害——附加动作照常执行",
        )

    def test_zero_damage_still_runs_follow_up(self) -> None:
        # v5.25（用户裁决）：「造成伤害并使其 XX」按伤害动作发生过算——
        # 0 损兵也执行附加动作（与受击触发 ≥0 口径一致）。
        battle = _battle(_native(FU_INSIGHT, coefficient=0.0), [_g("乙")])
        self.assertEqual(
            [damage for _, _, damage in _hits(battle, "p")], [0],
        )
        self.assertEqual(
            [target for _, target, _ in _applied(battle, "insight")],
            ["B1"],
        )

    def test_dead_target_skips_follow_up(self) -> None:
        battle = _battle(_native(FU_INSIGHT), [_g("乙", troops=100)])
        self.assertFalse(battle.context.units["B1"].is_alive)
        self.assertEqual(_applied(battle, "insight"), [],
                         "目标被这段伤害打死，不再对其施加")
        self.assertEqual(
            battle.context.states.find(owner_id="B1", state_id="insight"), [],
        )

    def test_multi_target_and_multi_segment_each_run_once(self) -> None:
        everyone = _battle(
            _native(FU_JAB, target="FIXED_ALL_ENEMIES"),
            [_g("乙"), _g("丙", "DEPUTY_1")],
        )
        self.assertEqual(
            _pattern(everyone),
            [("B1", "main"), ("B1", "jab"), ("B2", "main"), ("B2", "jab")],
            "多目标：每个目标结算完主伤害后各跟一次附加动作",
        )
        two_segments = _battle(
            _actions(
                _damage_action(FU_JAB, coefficient=0.5),
                _damage_action(FU_JAB, coefficient=0.3),
            ),
            [_g("乙")],
        )
        self.assertEqual(
            _pattern(two_segments),
            [("B1", "main"), ("B1", "jab")] * 2,
            "多段：每段伤害后各判一次",
        )

    def test_follow_up_runs_after_damage_dealt_observers(self) -> None:
        battle = _battle(
            _native(FU_JAB),
            [_g("乙", carried_skills=["observer"])],
            {"observer": OBSERVER},
        )
        timeline = sorted(
            (sequence, skill, damage > 100)
            for skill in ("p", "observer")
            for sequence, _, damage in _hits(battle, skill)
        )
        self.assertEqual(
            [(skill, is_main) for _, skill, is_main in timeline[:4]],
            [("p", True), ("observer", False), ("p", False),
             ("observer", False)],
            "主伤害 → 受到伤害后观察者 → 附加动作 →（附加动作自己的伤害后）",
        )


class FollowUpParseTests(unittest.TestCase):
    """解析期拒绝：目标恒继承伤害目标，只做一层，只接受简单效果动作。"""

    def _parse(self, follow_up, *, native):
        if native:
            skill = _native(follow_up)
        else:
            skill = _actions(_damage_action(follow_up))
        parse_config({
            "max_rounds": 1, "skill_library": {"p": skill},
            "teams": [
                {"generals": [_g("甲", inherent_skill="p")]},
                {"generals": [_g("乙")]},
            ],
        })

    def test_rejections(self) -> None:
        cases = {
            "写了 target": (
                [{"type": "state", "state_id": "insight", "target": "SELF"}],
                "不能再写 target",
            ),
            "写了 target_count": (
                [{"type": "state", "state_id": "insight",
                  "target_count": 1}],
                "不能写 target_count",
            ),
            "嵌套 follow_up": (
                [{"type": "damage", "damage_type": "STRATEGY",
                  "coefficient": 0.1, "follow_up": [dict(FU_INSIGHT)]}],
                "不能再嵌套 follow_up",
            ),
            "容器动作": (
                [{"type": "group", "actions": [dict(FU_INSIGHT)]}],
                "附加动作不支持 group",
            ),
            "流程动作": (
                [{"type": "normal_attack"}],
                "附加动作不支持 normal_attack",
            ),
            "空列表": ([], "follow_up 不能为空列表"),
        }
        for label, (follow_up, fragment) in cases.items():
            for native in (True, False):
                with self.subTest(label, native=native):
                    with self.assertRaises(ConfigError) as caught:
                        self._parse(follow_up, native=native)
                    self.assertIn(fragment, str(caught.exception))


if __name__ == "__main__":
    unittest.main()

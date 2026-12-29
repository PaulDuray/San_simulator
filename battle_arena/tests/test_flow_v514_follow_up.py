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

v5.40 追加：白名单加入 ``settle_dot``（立即结算实际受伤者身上的持续
伤害）；新增 ``follow_up_chance`` 整批一次判定——写了该键的伤害动作在
目标循环前判定一次，中了则每个实际受伤单位各执行一次 follow_up
（同一单位承接多次伤害只执行一次），未写该键保持逐伤害执行、不去重。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import (
    ConfigError,
    _parse_action,
    _parse_damage_follow_up,
    parse_config,
)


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
# 附加动作标记：施加伪报（与洞察区分，验证「同一单位执行两次」）。
FU_FALSE_REPORT = {"type": "state", "state_id": "false_report", "duration": 2}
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
            "settle_dot 写 target": (
                [{"type": "settle_dot", "state_id": "flood",
                  "target": "SELF"}],
                "不能再写 target",
            ),
            "空列表": ([], "follow_up 不能为空列表"),
        }
        for label, (follow_up, fragment) in cases.items():
            for native in (True, False):
                with self.subTest(label, native=native):
                    with self.assertRaises(ConfigError) as caught:
                        self._parse(follow_up, native=native)
                    self.assertIn(fragment, str(caught.exception))


# ---------------------------------------------------------------------------
# v5.40：follow_up_chance 整批一次判定 + settle_dot 进入附加动作白名单
# ---------------------------------------------------------------------------

# 持续伤害源：战前给自己挂水攻（后续用它验证 settle_dot 进附加动作）。
_FLOOD_SOURCE = {
    "id": "flood_source", "name": "水攻源", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "flood", "duration": 3,
         "removable": True, "continuous_damage_coefficient": 1.08,
         "damage_type": "WEAPON"},
    ]}],
}

FU_SETTLE_FLOOD = {"type": "settle_dot", "state_id": "flood"}

# 统率缩放：倍率 = 统率 / 200（与 tests.test_chance_modifiers 同款写法）。
HALF = {"attribute": "DEFENSE", "a": 0, "b": 200, "c": 1}


def _damage_action_with_chance(extra, *, coefficient=0.5,
                               target="SINGLE_ENEMY_COMMANDER"):
    action = dict(_damage_action(FU_INSIGHT), coefficient=coefficient,
                  target=target)
    action.update(extra)
    return action


class FollowUpChanceTests(unittest.TestCase):
    """``follow_up_chance``（v5.40，大陨石术陨石段口径）：本次伤害动作
    整批判定一次；中了则每个实际受伤单位各执行一次附加动作，同一单位
    承接多次伤害只执行一次；未写该键行为完全不变。"""

    def _battle_unrun(self, skill, b_team, library=None, *, seed=7):
        config = parse_config({
            "max_rounds": 1, "seed": seed,
            "skill_library": {"p": skill, **(library or {})},
            "teams": [
                {"generals": [_g("甲", speed=300, inherent_skill="p")]},
                {"generals": b_team},
            ],
        })
        return build_battle(config, seed=seed)

    def test_without_chance_same_unit_runs_twice(self) -> None:
        # 未写 follow_up_chance：同一单位承接两次伤害（两段伤害打同一
        # 目标）附加动作执行两次（v5.14 行为不变）。两段各挂一种标记
        # 状态（同一状态二次施加是刷新，不再派发 STATE_APPLIED）。
        battle = _battle(
            _actions(
                _damage_action(FU_INSIGHT, coefficient=0.5),
                _damage_action(FU_FALSE_REPORT, coefficient=0.3),
            ),
            [_g("乙")],
        )
        self.assertEqual(
            [(target, source) for _, target, source in _applied(battle, "insight")],
            [("B1", "p")],
        )
        self.assertEqual(
            [(target, source) for _, target, source
             in _applied(battle, "false_report")],
            [("B1", "p")],
            "第二段伤害的附加动作也执行（同一单位承接两次、不去重）",
        )

    def test_chance_one_runs_once_for_every_actual_target(self) -> None:
        # follow_up_chance: 1.0：整批判定恒中，每个实际受伤者各一次。
        battle = _battle(
            _actions(_damage_action_with_chance({"follow_up_chance": 1.0},
                                                target="FIXED_ALL_ENEMIES")),
            [_g("乙"), _g("丙", "DEPUTY_1")],
        )
        self.assertEqual(
            sorted(target for _, target, _ in _applied(battle, "insight")),
            ["B1", "B2"],
        )
        self.assertEqual(
            len(_applied(battle, "insight")), 2, "每个目标恰一次")

    def test_chance_zero_runs_nowhere(self) -> None:
        battle = _battle(
            _actions(_damage_action_with_chance({"follow_up_chance": 0.0},
                                                target="FIXED_ALL_ENEMIES")),
            [_g("乙"), _g("丙", "DEPUTY_1")],
        )
        self.assertEqual(_applied(battle, "insight"), [])

    def test_chance_dedupes_escort_double_hit(self) -> None:
        # 护卫转移：甲的伤害转移到护卫来源乙（乙自己也直接被打）——实际
        # 受伤的只有乙，承接两次伤害只执行一次；原目标甲不执行。
        battle = _battle(
            _actions(_damage_action_with_chance(
                {"follow_up_chance": 1.0}, target="FIXED_ALL_ENEMIES")),
            [_g("乙"), _g("丙", "DEPUTY_1", carried_skills=["escort_strategy"])],
            {"escort_strategy": ESCORT_STRATEGY},
        )
        self.assertEqual(
            [target for _, target, _ in _applied(battle, "insight")],
            ["B2"],
            "护卫来源只执行一次，原目标不执行",
        )

    def test_chance_scaling_cap_floor(self) -> None:
        # v4.61 概率类统一写法：follow_up_chance_scaling / _cap / _floor。
        for extra, expected in (
            ({"follow_up_chance": 0.5, "follow_up_chance_scaling": HALF}, 0.25),
            ({"follow_up_chance": 0.5, "follow_up_chance_scaling": HALF,
              "follow_up_chance_cap": 0.2}, 0.2),
            ({"follow_up_chance": 0.5, "follow_up_chance_scaling": HALF,
              "follow_up_chance_floor": 0.3}, 0.3),
        ):
            battle = self._battle_unrun(
                _actions(_damage_action_with_chance(extra)),
                [_g("乙", defense=100)],
            )
            seen = []
            random = battle.context.random
            original = random.chance

            def recording(probability, seen=seen, original=original):
                seen.append(float(probability))
                return original(probability)

            random.chance = recording
            battle.run()
            self.assertTrue(
                any(abs(v - expected) < 1e-9 for v in seen),
                (extra, expected, seen),
            )

    def test_settle_dot_follow_up_settles_actual_target(self) -> None:
        # settle_dot 写进附加动作：结算实际受伤者身上的持续伤害。
        battle = _battle(
            _actions(dict(_damage_action_with_chance({"follow_up_chance": 1.0}),
                          follow_up=[dict(FU_SETTLE_FLOOD)])),
            [_g("乙", carried_skills=["flood_source"])],
            {"flood_source": _FLOOD_SOURCE},
        )
        notes = [
            (event.payload or {}).get("message", "")
            for event in _events(battle, "BATTLE_NOTE")
            if "立即结算了" in ((event.payload or {}).get("message") or "")
        ]
        self.assertEqual(len(notes), 1, "水攻被立即结算一次")
        self.assertIn("立即结算了 乙", notes[0])

    def test_settle_dot_follow_up_follows_escort_redirect(self) -> None:
        # 伤害被护卫转移：结算发生在护卫来源（实际受伤者）身上，原目标
        # 不结算——双方都持有水攻，只有护卫来源出说明行。
        battle = _battle(
            _actions(dict(_damage_action_with_chance(
                {"follow_up_chance": 1.0}, target="FIXED_ALL_ENEMIES"),
                follow_up=[dict(FU_SETTLE_FLOOD)])),
            [_g("乙", carried_skills=["flood_source"]),
             _g("丙", "DEPUTY_1", carried_skills=["escort_strategy",
                                                  "flood_source"])],
            {"escort_strategy": ESCORT_STRATEGY, "flood_source": _FLOOD_SOURCE},
        )
        notes = [
            (event.payload or {}).get("message", "")
            for event in _events(battle, "BATTLE_NOTE")
            if "立即结算了" in ((event.payload or {}).get("message") or "")
        ]
        self.assertEqual(len(notes), 1, "只有实际受伤的护卫来源被结算")
        self.assertIn("立即结算了 丙", notes[0])
        self.assertNotIn("立即结算了 乙", notes[0])


class FollowUpChanceParseTests(unittest.TestCase):
    """解析期：follow_up_chance 键族守卫。"""

    def _parse_skill(self, damage_extra):
        action = {"type": "damage", "damage_type": "STRATEGY",
                  "coefficient": 0.5, "target": "SINGLE_ENEMY_COMMANDER"}
        action.update(damage_extra)
        skill = _actions(action)
        parse_config({
            "max_rounds": 1, "skill_library": {"p": skill},
            "teams": [
                {"generals": [_g("甲", inherent_skill="p")]},
                {"generals": [_g("乙")]},
            ],
        })

    def test_chance_without_follow_up_rejected(self) -> None:
        # 口径（v5.40 最小改动）：写了 follow_up_chance（含兄弟键）但没有
        # follow_up → 配置报错（没有作用对象，防静默死键）。
        for extra, fragment in (
            ({"follow_up_chance": 0.333}, "需要与 follow_up 同用"),
            ({"follow_up_chance_scaling": HALF}, "需要与 follow_up 同用"),
            ({"follow_up_chance_cap": 0.5}, "需要与 follow_up 同用"),
            ({"follow_up_chance_floor": 0.1}, "需要与 follow_up 同用"),
        ):
            with self.subTest(extra=extra):
                with self.assertRaises(ConfigError) as caught:
                    self._parse_skill(extra)
                self.assertIn(fragment, str(caught.exception))

    def test_unknown_sibling_rejected(self) -> None:
        # 手误兄弟键（ceil）被伤害动作未知键守卫拦下（follow_up_chance_*
        # 三个合法兄弟键由 _parse_chance_modifiers 校验，其余同前缀键在
        # 未知伤害键守卫处报错）。
        with self.assertRaises(ConfigError) as caught:
            self._parse_skill({"follow_up_chance": 0.5,
                               "follow_up_chance_ceil": 0.8})
        self.assertIn("未知伤害键", str(caught.exception))
        self.assertIn("follow_up_chance_ceil", str(caught.exception))

    def test_chance_with_modifiers_accepted(self) -> None:
        spec = _parse_action({
            "type": "damage", "damage_type": "STRATEGY", "coefficient": 1.0,
            "follow_up_chance": 0.5, "follow_up_chance_scaling": HALF,
            "follow_up_chance_cap": 0.8, "follow_up_chance_floor": 0.2,
            "follow_up": [dict(FU_INSIGHT)],
        }, "$.damage")
        self.assertEqual(spec.follow_up_chance, 0.5)
        self.assertIsNotNone(spec.chance_scaling)
        self.assertEqual((spec.chance_cap, spec.chance_floor), (0.8, 0.2))

    def test_settle_dot_in_follow_up_normalized_to_trigger_target(self) -> None:
        specs = _parse_damage_follow_up(
            [{"type": "settle_dot", "state_id": "flood"}], "$.fu"
        )
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0].state_id, "flood")
        self.assertEqual(specs[0].target_mode, "TRIGGER_TARGET")


if __name__ == "__main__":
    unittest.main()

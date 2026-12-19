# -*- coding:utf-8 -*-
"""战法发动 / 普通攻击“动作 × 时机”触发事件回归。

- 事件只表达时机：``ACTIVE_SKILL_`` / ``ASSAULT_SKILL_`` 的 BEFORE / CAST /
  AFTER 与 ``NORMAL_ATTACK_BEFORE`` / ``NORMAL_ATTACK_AFTER``；
- 主体缺省为自己，``subject_side`` 放宽（ALLY / TEAM / ENEMY / ANY），
  ``subject_position`` 限定主将 / 副将（不再需要 subject_scope）；
- ``event`` 可写数组（同一组动作同时观察主动与突击）；
- 突击“发动后”的 TRIGGER_TARGET 是本次突击目标，目标已阵亡则动作跳过；
- 普攻事件：TRIGGER_TARGET = 被攻击者、TRIGGER_COUNTERPART = 攻击者，
  ``target_side`` 过滤被攻击者阵营；
- 陷阵突袭（真实数据）：15% 仅副将生效（受武力影响、封顶 25%）、
  突击后打突击目标、主将普攻锁定敌军主将；
- 旧事件名 / 旧主体字段已退役，配置报错并提示新写法。
"""

from __future__ import annotations

import copy
import unittest

from battle_arena import build_battle
from battle_arena.activation_rules import effective_activation_chance
from battle_arena.config import ConfigError, parse_config
from battle_arena.data_store import load_data_libraries
from sgs_v2.battle_core.events import EventType

XI_ZHEN = "xian_zhen_tu_xi"


def _general(name, position="COMMANDER", *, inherent=None, carried=None,
             attack=100, speed=100, troops=5000):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": 100,
        "speed": speed,
        "intelligence": 100,
    }
    if inherent is not None:
        general["inherent_skill"] = inherent
    if carried:
        general["carried_skills"] = carried
    return general


def _mark(state_id="insight"):
    """留在拥有者身上的标记状态；instance 叠层保证重复触发逐次留痕。"""

    return {
        "type": "state",
        "state_id": state_id,
        "target": "SELF",
        "duration": 99,
        "stack_mode": "instance",
        "removable": False,
    }


def _probe(event, state_id="insight", *, conditions=None, actions=None,
           skill_id=None):
    return {
        "id": skill_id or f"probe_{state_id}",
        "name": "触发探针",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": event,
                "conditions": conditions or {},
                "chance": 1.0,
                "actions": actions or [_mark(state_id)],
            }
        ],
    }


ACTIVE = {
    "id": "active_probe", "name": "主动探针", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
    "damage": {"type": "WEAPON", "coefficient": 0.1},
}


def _assault(coefficient=0.1):
    # v4.67：突击战法不写 target = 缺省继承普攻目标（写 SINGLE_RANDOM_ENEMY
    # 才是显式随机）；本文件的用例都依赖"打传入的普攻目标"。
    return {
        "id": "assault_probe", "name": "突击探针", "type": "ASSAULT",
        "activation_chance": 1.0,
        "damage": {"type": "WEAPON", "coefficient": coefficient},
    }


def _battle(team_a, team_b, *, rounds=1, seed=5, **extra):
    config = parse_config({
        "max_rounds": rounds,
        "teams": [{"generals": team_a}, {"generals": team_b}],
        **extra,
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


class _Log:
    """订阅先于 battle.run：收集状态施加与伤害事件。"""

    def __init__(self, battle):
        self.states = []
        self.damage = []
        bus = battle.context.event_bus
        bus.subscribe(EventType.STATE_APPLIED, self.states.append)
        bus.subscribe(EventType.DAMAGE_DEALT, self.damage.append)

    def marks(self, state_id):
        """某状态每次施加的持有者 unit_id（按时间顺序）。"""

        return [
            event.payload.get("owner_id")
            for event in self.states
            if event.payload.get("state_id") == state_id
        ]

    def first_sequence(self, state_id):
        return min(
            event.sequence
            for event in self.states
            if event.payload.get("state_id") == state_id
        )

    def hits(self, *, actor_id=None, source_skill_id=None):
        return [
            event for event in self.damage
            if (actor_id is None or event.actor_id == actor_id)
            and (source_skill_id is None
                 or event.payload.get("source_skill_id") == source_skill_id)
        ]


class DefaultSubjectTests(unittest.TestCase):
    """战法发动 / 普通攻击事件：不写条件时主体缺省为自己。"""

    def test_active_after_ignores_others_casts(self) -> None:
        battle = _battle(
            [
                _general("甲", inherent=_probe("ACTIVE_SKILL_AFTER")),
                _general("乙", "DEPUTY_1", carried=[ACTIVE]),
            ],
            [_general("丙", inherent=ACTIVE)],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(
            log.marks("insight"), [], "友军 / 敌军发动不应触发（主体缺省自己）"
        )

    def test_active_after_fires_for_own_cast(self) -> None:
        battle = _battle(
            [_general("甲", inherent=_probe("ACTIVE_SKILL_AFTER"), carried=[ACTIVE])],
            [_general("丙")],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("insight"), ["A1"])

    def test_assault_after_ignores_others_casts(self) -> None:
        battle = _battle(
            [
                _general("甲", inherent=_probe("ASSAULT_SKILL_AFTER")),
                _general("乙", "DEPUTY_1", carried=[_assault()]),
            ],
            [_general("丙", carried=[_assault()])],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(
            log.marks("insight"), [], "友军 / 敌军发动突击不应触发"
        )

    def test_assault_after_fires_for_own_cast(self) -> None:
        battle = _battle(
            [_general("甲", inherent=_probe("ASSAULT_SKILL_AFTER"), carried=[_assault()])],
            [_general("丙")],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("insight"), ["A1"])

    def test_normal_attack_events_only_for_own_attack(self) -> None:
        battle = _battle(
            [
                _general("甲", inherent=_probe("NORMAL_ATTACK_BEFORE")),
                _general("乙", "DEPUTY_1",
                         inherent=_probe("NORMAL_ATTACK_AFTER", "barrier")),
            ],
            [_general("丙", speed=300)],
        )
        log = _Log(battle)
        battle.run()
        # 丙先手普攻不触发；随后甲、乙各自普攻各触发一次。
        self.assertEqual(log.marks("insight"), ["A1"])
        self.assertEqual(log.marks("barrier"), ["A2"])


class SubjectConditionTests(unittest.TestCase):
    """subject_side / subject_position：观察他人发动。"""

    def test_ally_excludes_self_and_team_includes_self(self) -> None:
        probes = {
            "id": "dual_probe", "name": "双探针", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                 "conditions": {"subject_side": "ALLY"},
                 "actions": [_mark("first_strike")]},
                {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                 "conditions": {"subject_side": "TEAM"},
                 "actions": [_mark("insight")]},
            ],
        }
        battle = _battle(
            [
                _general("甲", carried=[ACTIVE]),
                _general("乙", "DEPUTY_1", carried=[ACTIVE], inherent=probes),
            ],
            [_general("丙")],
        )
        log = _Log(battle)
        battle.run()
        # ALLY 不含自己：只在甲发动时触发一次；TEAM 含自己：甲、乙各一次。
        self.assertEqual(log.marks("first_strike"), ["A2"])
        self.assertEqual(log.marks("insight"), ["A2", "A2"])

    def test_enemy_side_observes_enemy_cast(self) -> None:
        battle = _battle(
            [_general("甲", inherent=_probe(
                "ACTIVE_SKILL_AFTER", conditions={"subject_side": "ENEMY"}))],
            [_general("丙", inherent=ACTIVE)],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("insight"), ["A1"])

    def test_any_side_observes_every_cast(self) -> None:
        battle = _battle(
            [
                _general("甲", carried=[ACTIVE], inherent=_probe(
                    "ACTIVE_SKILL_AFTER", conditions={"subject_side": "ANY"})),
            ],
            [_general("丙", inherent=ACTIVE)],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("insight"), ["A1", "A1"])

    def test_subject_position_picks_commander_or_deputy(self) -> None:
        probes = {
            "id": "position_probe", "name": "位置探针", "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                 "conditions": {"subject_side": "TEAM",
                                "subject_position": "COMMANDER"},
                 "actions": [_mark("first_strike")]},
                {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                 "conditions": {"subject_side": "TEAM",
                                "subject_position": "DEPUTY_1"},
                 "actions": [_mark("insight")]},
            ],
        }
        battle = _battle(
            [
                _general("甲", carried=[ACTIVE]),
                _general("乙", "DEPUTY_1", carried=[ACTIVE], inherent=probes),
            ],
            [_general("丙")],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("first_strike"), ["A2"])
        self.assertEqual(log.marks("insight"), ["A2"])


class CastLifecycleTests(unittest.TestCase):
    """前（可取消）→ 时（只观察）→ 效果 → 后。"""

    @staticmethod
    def _probes() -> dict:
        return {
            "id": "lifecycle_probe", "name": "时机探针", "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {"event": "ACTIVE_SKILL_BEFORE", "chance": 1.0,
                 "actions": [_mark("insight")]},
                {"event": "ACTIVE_SKILL_CAST", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "barrier",
                              "target": "SELF", "duration": 99}]},
                {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "first_strike",
                              "target": "SELF", "duration": 99}]},
            ],
        }

    def test_before_cast_effect_after_order(self) -> None:
        battle = _battle(
            [_general("甲", speed=300, carried=[ACTIVE], inherent=self._probes())],
            [_general("丙", speed=50)],
        )
        log = _Log(battle)
        battle.run()
        # 主动战法先于普攻结算：甲的第一笔伤害即战法效果。
        effect = min(event.sequence for event in log.hits(actor_id="A1"))
        self.assertLess(log.first_sequence("insight"), log.first_sequence("barrier"))
        self.assertLess(log.first_sequence("barrier"), effect)
        self.assertLess(effect, log.first_sequence("first_strike"))

    def test_cancel_skips_cast_and_after(self) -> None:
        canceler = _probe(
            "ACTIVE_SKILL_BEFORE", conditions={"subject_side": "ENEMY"},
            actions=[{"type": "cancel_active_skill"}],
        )
        battle = _battle(
            [_general("甲", speed=300, carried=[ACTIVE], inherent=self._probes())],
            [_general("丙", inherent=canceler)],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("insight"), ["A1"], "“发动前”照常触发")
        self.assertEqual(log.marks("barrier"), [], "被取消后不再进入“发动时”")
        self.assertEqual(log.marks("first_strike"), [], "被取消后没有“发动后”")
        records = [
            record for record in battle.scheduler.records
            if record.actor_id == "A1" and record.skill_id == "active_probe"
        ]
        self.assertTrue(records)
        self.assertEqual(records[0].status, "ACTIVATION_FAILED")

    def test_assault_before_can_cancel_assault(self) -> None:
        canceler = _probe(
            "ASSAULT_SKILL_BEFORE", conditions={"subject_side": "ENEMY"},
            actions=[{"type": "cancel_active_skill"}],
        )
        battle = _battle(
            [_general("甲", speed=300, carried=[_assault()])],
            [_general("丙", inherent=canceler)],
        )
        log = _Log(battle)
        battle.run()
        records = [
            record for record in battle.scheduler.records
            if record.actor_id == "A1" and record.skill_id == "assault_probe"
        ]
        self.assertTrue(records)
        self.assertEqual(records[0].status, "ACTIVATION_FAILED")
        self.assertEqual(log.hits(source_skill_id="assault_probe"), [])

    def test_event_array_observes_active_and_assault(self) -> None:
        battle = _battle(
            [
                _general(
                    "甲", speed=300, carried=[ACTIVE, _assault()],
                    inherent=_probe(["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER"]),
                )
            ],
            [_general("丙", speed=50)],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("insight"), ["A1", "A1"])


class AssaultTargetTests(unittest.TestCase):
    """突击“发动后”：TRIGGER_TARGET = 本次突击目标。"""

    def test_followup_hits_the_assault_target(self) -> None:
        probe = _probe(
            "ASSAULT_SKILL_AFTER",
            actions=[{"type": "state", "state_id": "insight",
                      "target": "TRIGGER_TARGET", "duration": 2}],
        )
        battle = _battle(
            [_general("甲", speed=300, carried=[_assault()], inherent=probe)],
            [_general("丙", speed=50), _general("丁", "DEPUTY_1", speed=50)],
        )
        log = _Log(battle)
        battle.run()
        assault_hits = log.hits(source_skill_id="assault_probe")
        self.assertTrue(assault_hits)
        marked = [
            event.payload.get("owner_id") for event in log.states
            if event.payload.get("state_id") == "insight"
        ]
        self.assertEqual(marked, [assault_hits[0].target_id])

    def test_followup_skips_when_target_is_dead(self) -> None:
        probe = _probe(
            "ASSAULT_SKILL_AFTER",
            actions=[{"type": "damage", "damage_type": "WEAPON",
                      "coefficient": 50.0, "target": "TRIGGER_TARGET"}],
        )
        battle = _battle(
            [_general("甲", carried=[_assault(50.0)], inherent=probe)],
            [_general("丙"), _general("丁", "DEPUTY_1", troops=200)],
        )
        context = battle.context
        zhang = _unit(battle, "甲")
        ding = _unit(battle, "丁")
        # 突击打死丁 → “发动后”触发器照常发动，但没有触发目标，动作跳过。
        battle.scheduler.run_assault_skills(zhang, ding.unit_id)
        self.assertFalse(ding.is_alive)
        self.assertEqual(zhang.troops, 5000, "目标已阵亡时追击不得回落到自己身上")


class NormalAttackTargetTests(unittest.TestCase):
    """普攻事件：TRIGGER_TARGET = 被攻击者、TRIGGER_COUNTERPART = 攻击者。"""

    def test_receiver_can_strike_the_attacker(self) -> None:
        counter = _probe(
            "NORMAL_ATTACK_AFTER",
            conditions={"subject_side": "ENEMY", "target_side": "SELF"},
            actions=[{"type": "state", "state_id": "weakness",
                      "target": "TRIGGER_COUNTERPART", "duration": 1}],
        )
        battle = _battle(
            [_general("甲", speed=50, inherent=counter)],
            [_general("丙", speed=300)],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("weakness"), ["B1"])

    def test_target_side_filters_the_one_hit(self) -> None:
        # 我军普攻且被打的是敌军才触发：标记落在触发器拥有者甲身上。
        probe = _probe(
            "NORMAL_ATTACK_AFTER",
            conditions={"subject_side": "TEAM", "target_side": "ENEMY"},
        )
        battle = _battle(
            [
                _general("甲", inherent=probe),
                _general("乙", "DEPUTY_1"),
            ],
            [_general("丙")],
        )
        log = _Log(battle)
        battle.run()
        self.assertEqual(log.marks("insight"), ["A1", "A1"])

    def test_any_group_may_describe_the_subject_itself(self) -> None:
        """“我军普攻或我军被普攻”：主体由 any 组内条件说明，不套用缺省自己。"""

        probe = _probe(
            "NORMAL_ATTACK_AFTER",
            conditions={
                "any": [{"subject_side": "TEAM"}, {"target_side": "TEAM"}]
            },
        )
        battle = _battle(
            [_general("甲", inherent=probe), _general("乙", "DEPUTY_1")],
            [_general("丙")],
        )
        log = _Log(battle)
        battle.run()
        # 甲、乙各普攻一次，敌军普攻我军一次 → 三次都触发。
        self.assertEqual(len(log.marks("insight")), 3)


class RetiredNamesTests(unittest.TestCase):
    """旧事件名 / 旧主体字段：配置报错并提示新写法。"""

    def _parse(self, trigger) -> str:
        probe = {
            "id": "retired_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [trigger],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", inherent=probe)]},
                {"generals": [_general("丙")]},
            ],
        }
        with self.assertRaises(ConfigError) as caught:
            parse_config(config)
        return str(caught.exception)

    def test_old_event_names_are_rejected_with_hint(self) -> None:
        for old, new in (
            ("ALLY_SKILL_ACTIVATED", "ACTIVE_SKILL_AFTER"),
            ("ACTIVE_SKILL_READY", "ACTIVE_SKILL_BEFORE"),
            ("ACTIVE_SKILL_ACTIVATED", "ACTIVE_SKILL_AFTER"),
            ("ALLY_NORMAL_ATTACK", "NORMAL_ATTACK_AFTER"),
            ("NORMAL_ATTACK_DEALT", "NORMAL_ATTACK_AFTER"),
            ("NORMAL_ATTACK_RECEIVED", "NORMAL_ATTACK_AFTER"),
            ("NORMAL_ATTACK_INCOMING", "NORMAL_ATTACK_BEFORE"),
        ):
            with self.subTest(event=old):
                message = self._parse({"event": old, "actions": [_mark()]})
                self.assertIn("已改名", message)
                self.assertIn(new, message)

    def test_retired_condition_keys_are_rejected(self) -> None:
        for key, value, hint in (
            ("subject_scope", "SINGLE", "已退役"),
            ("source_owner", "SELF", "subject_side"),
            ("normal_attack_roles", ["DEALT"], "target_side"),
        ):
            with self.subTest(key=key):
                message = self._parse({
                    "event": "DAMAGE_DEALT",
                    "conditions": {key: value},
                    "actions": [_mark()],
                })
                self.assertIn("已退役", message)
                self.assertIn(hint, message)

    def test_skill_types_rejected_on_cast_events(self) -> None:
        message = self._parse({
            "event": "ACTIVE_SKILL_AFTER",
            "conditions": {"skill_types": ["ACTIVE"]},
            "actions": [_mark()],
        })
        self.assertIn("skill_types", message)

    def test_event_array_accepts_any_timing(self) -> None:
        # v4.76：事件数组可混装任意触发时机（此前仅限战法发动类 6 个事件）；
        # 数组里出现未知事件名仍然报错。语义用例见 test_trigger_event_array.py。
        message = self._parse({
            "event": ["ROUND_START", "NOT_AN_EVENT"], "actions": [_mark()],
        })
        self.assertIn("必须是", message)

        probe = {
            "id": "retired_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [{
                "event": ["ROUND_START", "ROUND_END", "DAMAGE_DEALT"],
                "chance": 1.0, "actions": [_mark()],
                "conditions": {"subject_side": "SELF"},   # 伤害类事件不套用"主体缺省自己"
            }],
        }
        parse_config({
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", inherent=probe)]},
                {"generals": [_general("丙")]},
            ],
        })

    def test_normal_attack_hit_is_not_registered(self) -> None:
        """普攻“命中时”需要在引擎普攻流程插桩，暂不开放。"""

        message = self._parse({"event": "NORMAL_ATTACK_HIT", "actions": [_mark()]})
        self.assertIn("必须是", message)


def _real_xian_zhen(*, lock_chance=0.0, extra_chance=0.0) -> dict:
    """真实陷阵突袭数据；锁定与第 2 回合起追加段的概率可覆盖为确定值。"""

    skill = copy.deepcopy(load_data_libraries().skills[XI_ZHEN])
    # v5.14：锁定触发器挂 NORMAL_ATTACK_START（发动普攻时、目标选择前）。
    for trigger in skill["triggers"]:
        if trigger["event"] == "NORMAL_ATTACK_START":
            trigger["chance"] = lock_chance
        elif trigger["event"] == "ASSAULT_SKILL_AFTER" and trigger["chance"] == 0.68:
            trigger["chance"] = extra_chance
    return skill


class XianZhenTuXiTests(unittest.TestCase):
    """陷阵突袭（真实数据）。"""

    def _assault_rate(self, position: str, attack: float, skill_id: str) -> float:
        assault = _assault()
        assault["activation_chance"] = 0.0
        active = copy.deepcopy(ACTIVE)
        active["activation_chance"] = 0.0
        zhang_liao = _general(
            "张辽", position, attack=attack,
            inherent=XI_ZHEN, carried=[assault, active],
        )
        if position == "COMMANDER":
            team_a = [zhang_liao]
        else:
            # 队伍位置必须连续：副将二前面补一名副将一。
            team_a = [_general("主帅", "COMMANDER", speed=300)]
            if position == "DEPUTY_2":
                team_a.append(_general("副将一", "DEPUTY_1", speed=250))
            team_a.append(zhang_liao)
        battle = _battle(
            team_a, [_general("丙")],
            skill_library={XI_ZHEN: _real_xian_zhen()},
        )
        context = battle.context
        zhang_id = _unit(battle, "张辽").unit_id
        runtimes = list(context.skill_runtimes.values())
        passive = next(
            item for item in runtimes
            if item.owner_id == zhang_id and item.definition.skill_id == XI_ZHEN
        )
        # 手调派发战前触发器（test_special_generals 先例）。
        battle.systems.skill_trigger_system.on_pre_battle_skill(context, passive)
        runtime = next(
            item for item in runtimes
            if item.owner_id == zhang_id and item.definition.skill_id == skill_id
        )
        return effective_activation_chance(context, battle.systems, runtime)

    def test_deputy_gets_assault_rate_scaled_by_attack(self) -> None:
        # 15% × (武力 + 550) / 650，封顶 25%。
        self.assertAlmostEqual(self._assault_rate("DEPUTY_1", 100, "assault_probe"), 0.15)
        self.assertAlmostEqual(
            self._assault_rate("DEPUTY_1", 500, "assault_probe"), 0.15 * 1050 / 650
        )
        self.assertAlmostEqual(self._assault_rate("DEPUTY_2", 900, "assault_probe"), 0.25)

    def test_commander_gets_no_assault_rate(self) -> None:
        self.assertEqual(self._assault_rate("COMMANDER", 900, "assault_probe"), 0.0)

    def test_rate_only_applies_to_assault_skills(self) -> None:
        self.assertEqual(self._assault_rate("DEPUTY_1", 900, "active_probe"), 0.0)

    def test_followup_hits_assault_target_and_extra_from_round_two(self) -> None:
        battle = _battle(
            [_general("张辽", speed=300, inherent=XI_ZHEN, carried=[_assault()])],
            [_general("丙", speed=50), _general("丁", "DEPUTY_1", speed=50)],
            rounds=2,
            skill_library={XI_ZHEN: _real_xian_zhen(extra_chance=1.0)},
        )
        log = _Log(battle)
        battle.run()
        followups = log.hits(source_skill_id=XI_ZHEN)
        per_round = {}
        for event in followups:
            per_round.setdefault(event.round_no, []).append(event)
        # 第 1 回合：只对突击目标追加 95%；第 2 回合起追加段必触发 → 2 次。
        self.assertEqual([len(per_round[r]) for r in sorted(per_round)], [1, 2])
        for round_no in sorted(per_round):
            assault_hits = [
                event for event in log.hits(source_skill_id="assault_probe")
                if event.round_no == round_no
            ]
            self.assertTrue(assault_hits)
            self.assertEqual(
                per_round[round_no][0].target_id, assault_hits[0].target_id
            )

    def test_commander_normal_attacks_lock_enemy_commander(self) -> None:
        # 先用一个副将携带的对照局挑种子：不锁定时普攻会落到副将丁身上。
        def normal_hit_targets(*, commander: bool, seed: int) -> set:
            if commander:
                team_a = [_general("张辽", speed=300, inherent=XI_ZHEN)]
            else:
                team_a = [
                    _general("主帅", "COMMANDER", speed=400),
                    _general("张辽", "DEPUTY_1", speed=300, inherent=XI_ZHEN),
                ]
            battle = _battle(
                team_a,
                [_general("丙", speed=50), _general("丁", "DEPUTY_1", speed=50)],
                rounds=3, seed=seed,
                skill_library={XI_ZHEN: _real_xian_zhen(lock_chance=1.0)},
            )
            log = _Log(battle)
            battle.run()
            hits = [
                event for event in log.hits(actor_id=_unit(battle, "张辽").unit_id)
                if event.payload.get("source_type") == "NORMAL_ATTACK"
            ]
            return {event.target_id for event in hits}

        seed = next(
            seed for seed in range(1, 40)
            if "B2" in normal_hit_targets(commander=False, seed=seed)
        )
        locked = normal_hit_targets(commander=True, seed=seed)
        self.assertEqual(locked, {"B1"}, "主将普攻应全部锁定敌方主将")


if __name__ == "__main__":
    unittest.main()

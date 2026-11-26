# -*- coding:utf-8 -*-
"""至柔动刚完整实现回归（v4.44）。

- ``requirement: "normal_attack"``：``arena_*`` 增减伤状态只对普通攻击来源的
  伤害生效（主动 / 突击战法伤害不受影响）；
- ``steal`` 的 ``apply_type: "random"`` + ``apply_amounts``：每次执行从属性列表
  随机抽取 N 种，其余字段（缩放、持续、叠层）照常生效；
- 真实数据：敌我全体普攻伤害降低 35%、自身受到伤害时偷取伤害来源（智 / 统 / 速
  随机一种，受智力影响、可叠加、持续 5 回合）、我军普攻后谋略伤害。
"""

from __future__ import annotations

import copy
import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.data_store import load_data_libraries
from sgs_v2.battle_core.events import EventType

ZHI_ROU = "zhi_rou_dong_gang"
STEAL_SKILL = "steal_probe"


def _general(name, position="COMMANDER", *, inherent_skill=None, carried=None,
             attack=100, defense=100, speed=100, intelligence=100,
             troops=20000):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
    }
    if inherent_skill is not None:
        general["inherent_skill"] = inherent_skill
    if carried:
        general["carried_skills"] = carried
    return general


def _battle(team_a, team_b, *, rounds=1, seed=5, **extra):
    config = parse_config({
        "max_rounds": rounds,
        "teams": [{"generals": team_a}, {"generals": team_b}],
        **extra,
    })
    return build_battle(config, seed=seed)


ACTIVE_PROBE = {
    "id": "active_probe", "name": "主动探针", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
    "damage": {"type": "WEAPON", "coefficient": 1.0},
}
ASSAULT_PROBE = {
    "id": "assault_probe", "name": "突击探针", "type": "ASSAULT",
    "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
    "damage": {"type": "WEAPON", "coefficient": 1.0},
}


def _normal_down_skill(state_id, target):
    """战前给自己挂“只对普通攻击生效”的增减伤状态（幅度 50%）。"""

    return {
        "id": "normal_down_probe", "name": "普攻增减伤探针", "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
             "actions": [{"type": "state", "state_id": state_id, "rate": 0.5,
                          "requirement": "normal_attack", "target": target,
                          "removable": False}]},
        ],
    }


def _steal_skill(**overrides):
    """受到伤害时从伤害来源随机偷 1 种属性（智 / 统 / 速）。"""

    action = {
        "type": "steal",
        "target": "TRIGGER_COUNTERPART",
        "attributes": ["intelligence", "defense", "speed"],
        "apply_type": "random",
        "apply_amounts": 1,
        "amount": 10,
        "duration": 5,
        "max_stacks": 99,
        "stack_group": "rg",
    }
    for key, value in overrides.items():
        if value is None:
            action.pop(key, None)
        else:
            action[key] = value
    return {
        "id": STEAL_SKILL, "name": "偷取探针", "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "DAMAGE_RECEIVED", "chance": 1.0,
             "conditions": {"subject_side": "SELF"},
             "actions": [action]},
        ],
    }


class _Log:
    """订阅先于 battle.run：收集伤害、属性修饰施加与到期事件。"""

    def __init__(self, battle):
        self.damage = []
        self.attribute_applied = []
        self.attribute_expired = []
        self.states = []
        bus = battle.context.event_bus
        bus.subscribe(EventType.DAMAGE_DEALT, self.damage.append)
        bus.subscribe(EventType.STATE_APPLIED, self._on_applied)
        bus.subscribe(EventType.STATE_EXPIRED, self._on_expired)

    def _on_applied(self, event):
        self.states.append(event)
        self._attribute(event, self.attribute_applied)

    def _on_expired(self, event):
        self._attribute(event, self.attribute_expired)

    @staticmethod
    def _attribute(event, sink):
        payload = event.payload or {}
        if payload.get("state_id") != "runtime_attribute_bonus":
            return
        for change in (payload.get("attribute_changes") or {}).get("changes") or []:
            sink.append((
                event.round_no,
                payload.get("owner_id"),
                payload.get("source_skill_id"),
                change["attribute"],
                float(change["delta"]),
            ))

    def steals(self, owner_id, skill_id=STEAL_SKILL):
        return [row for row in self.attribute_applied
                if row[1] == owner_id and row[2] == skill_id]

    def first_damage(self, actor_id, source_type, source_skill_id=None):
        for event in self.damage:
            payload = event.payload or {}
            if (event.actor_id == actor_id
                    and payload.get("source_type") == source_type
                    and (source_skill_id is None
                         or payload.get("source_skill_id") == source_skill_id)):
                return float(payload.get("damage") or 0)
        raise AssertionError(
            f"no damage by {actor_id}: {source_type} / {source_skill_id}"
        )


class NormalAttackRequirementTests(unittest.TestCase):
    """requirement: normal_attack —— 只降低普通攻击伤害。"""

    @staticmethod
    def _run(probe, *, state_id="arena_outgoing_down", target="SELF",
             team_a=None, team_b=None):
        if team_a is None:
            team_a = [_general(
                "甲", speed=300, carried=[ACTIVE_PROBE, ASSAULT_PROBE],
                inherent_skill=(
                    _normal_down_skill(state_id, target) if probe else None
                ),
            )]
        battle = _battle(team_a, team_b or [_general("丙", speed=50)])
        log = _Log(battle)
        battle.run()
        return log

    def test_outgoing_down_only_reduces_normal_attack(self) -> None:
        base = self._run(probe=False)
        down = self._run(probe=True)
        normal_base = base.first_damage("A1", "NORMAL_ATTACK")
        normal_down = down.first_damage("A1", "NORMAL_ATTACK")
        self.assertLess(normal_down, normal_base)
        self.assertGreater(normal_down, normal_base * 0.4)
        self.assertLess(normal_down, normal_base * 0.8)
        for skill_id in ("active_probe", "assault_probe"):
            self.assertEqual(
                down.first_damage("A1", "SKILL", skill_id),
                base.first_damage("A1", "SKILL", skill_id),
                f"{skill_id} 不是普通攻击，不应被降低",
            )

    def test_incoming_down_only_reduces_normal_attack(self) -> None:
        attacker = [_general(
            "甲", speed=300, carried=[ACTIVE_PROBE, ASSAULT_PROBE])]
        defender = [_general(
            "丙", speed=50,
            inherent_skill=_normal_down_skill("arena_incoming_down", "SELF"))]
        base = self._run(probe=False, team_a=attacker)
        down = self._run(probe=False, team_a=attacker, team_b=defender)
        normal_base = base.first_damage("A1", "NORMAL_ATTACK")
        normal_down = down.first_damage("A1", "NORMAL_ATTACK")
        self.assertLess(normal_down, normal_base * 0.8)
        self.assertGreater(normal_down, normal_base * 0.4)
        self.assertEqual(
            down.first_damage("A1", "SKILL", "active_probe"),
            base.first_damage("A1", "SKILL", "active_probe"),
        )

    def test_requirement_parse_rules(self) -> None:
        def error(action, state_id):
            probe = {
                "id": "bad_probe", "type": "COMMAND", "target": "SELF",
                "triggers": [{"event": "PRE_BATTLE_SKILL",
                              "actions": [dict(action, state_id=state_id)]}],
            }
            with self.assertRaises(ConfigError) as caught:
                _battle([_general("甲", inherent_skill=probe)], [_general("丙")])
            return str(caught.exception)

        action = {"type": "state", "rate": 0.5, "requirement": "normal_attack",
                  "target": "SELF"}
        # arena_activation_up 带 rate 但不属于增减伤状态。
        message = error(action, "arena_activation_up")
        self.assertIn("仅支持 arena_* 增减伤状态", message)
        message = error(dict(action, requirement="unknown"), "arena_outgoing_down")
        self.assertIn("inherit_skill", message)
        self.assertIn("normal_attack", message)
        message = error(dict(action, requirement="inherit_skill"),
                        "arena_incoming_down")
        self.assertIn("inherit_skill 仅支持", message)


class StealRandomPickTests(unittest.TestCase):
    """steal：apply_type / apply_amounts 随机抽取属性。"""

    def _battle(self, holder, enemies, *, rounds=1, seed=5):
        battle = _battle([holder], enemies, rounds=rounds, seed=seed)
        log = _Log(battle)
        battle.run()
        return log

    def test_random_pick_steals_exactly_one_listed_attribute(self) -> None:
        picked = set()
        for seed in range(1, 21):
            log = self._battle(
                _general("乙", speed=50, inherent_skill=_steal_skill()),
                [_general("甲", speed=300)], seed=seed,
            )
            gained = log.steals("A1")
            lost = log.steals("B1")
            self.assertEqual(len(gained), 1, "每次受伤只偷 1 种")
            self.assertEqual(len(lost), 1)
            self.assertIn(gained[0][3], ("intelligence", "defense", "speed"))
            self.assertEqual(gained[0][3], lost[0][3], "偷走与得到的是同一种属性")
            self.assertEqual(gained[0][4], 10.0)
            self.assertEqual(lost[0][4], -10.0)
            picked.add(gained[0][3])
        self.assertGreaterEqual(len(picked), 2, "不同种子应抽到不同属性")

    def test_random_pick_two_attributes(self) -> None:
        log = self._battle(
            _general("乙", speed=50, inherent_skill=_steal_skill(apply_amounts=2)),
            [_general("甲", speed=300)],
        )
        gained = sorted(row[3] for row in log.steals("A1"))
        lost = sorted(row[3] for row in log.steals("B1"))
        self.assertEqual(len(gained), 2)
        self.assertEqual(len(set(gained)), 2, "抽 2 种应为不同属性")
        self.assertEqual(gained, lost)

    def test_default_steals_every_listed_attribute(self) -> None:
        log = self._battle(
            _general("乙", speed=50,
                     inherent_skill=_steal_skill(apply_type=None, apply_amounts=None)),
            [_general("甲", speed=300)],
        )
        self.assertEqual(sorted(row[3] for row in log.steals("A1")),
                         ["defense", "intelligence", "speed"])
        self.assertEqual(len(log.steals("B1")), 3)

    def test_amount_scaled_by_holder_intelligence(self) -> None:
        for intelligence, expected in ((100, 10.0), (480, 20.0)):
            with self.subTest(intelligence=intelligence):
                log = self._battle(
                    _general("乙", speed=50, intelligence=intelligence,
                             inherent_skill=_steal_skill(
                                 scaling={"attribute": "INTELLIGENCE",
                                          "a": 280, "b": 380, "c": 1})),
                    [_general("甲", speed=300)],
                )
                self.assertEqual(log.steals("A1")[0][4], expected)
                self.assertEqual(log.steals("B1")[0][4], -expected)

    def test_each_stack_lasts_five_rounds(self) -> None:
        log = self._battle(
            _general("乙", speed=50, inherent_skill=_steal_skill(
                attributes=["defense"])),
            [_general("甲", speed=300)], rounds=7,
        )
        gained_rounds = [row[0] for row in log.steals("A1")]
        self.assertEqual(gained_rounds, [1, 2, 3, 4, 5, 6, 7], "每回合受伤各叠一层")
        for owner_id in ("A1", "B1"):
            expired_rounds = [
                row[0] for row in log.attribute_expired
                if row[1] == owner_id and row[2] == STEAL_SKILL
            ]
            self.assertEqual(expired_rounds, [6, 7],
                             f"{owner_id} 第 1、2 回合偷到的层应分别在第 6、7 回合到期")

    def test_max_stacks_limits_instances(self) -> None:
        log = self._battle(
            _general("乙", speed=50,
                     inherent_skill=_steal_skill(max_stacks=2, attributes=["defense"])),
            [_general("甲", speed=300)], rounds=3,
        )
        self.assertEqual(len(log.steals("A1")), 2)
        self.assertEqual(len(log.steals("B1")), 2)

    def test_source_is_each_damage_source(self) -> None:
        log = self._battle(
            _general("乙", speed=50, inherent_skill=_steal_skill()),
            [_general("丙", speed=100),
             _general("丁", "DEPUTY_1", speed=300, carried=[ACTIVE_PROBE])],
        )
        lost_from = sorted(row[1] for row in log.attribute_applied
                           if row[4] < 0 and row[2] == STEAL_SKILL)
        gained_by = sorted(row[1] for row in log.attribute_applied
                           if row[4] > 0 and row[2] == STEAL_SKILL)
        # 丁的普攻、丁的战法、丙的普攻各触发一次：来源是各自造成伤害的人。
        self.assertEqual(lost_from, ["B1", "B2", "B2"])
        self.assertEqual(gained_by, ["A1", "A1", "A1"])

    def test_steal_parse_rules(self) -> None:
        def error(**overrides):
            with self.assertRaises(ConfigError) as caught:
                _battle(
                    [_general("乙", inherent_skill=_steal_skill(**overrides))],
                    [_general("甲")],
                )
            return str(caught.exception)

        self.assertIn("不能超过属性数量", error(apply_amounts=4))
        self.assertIn("apply_type", error(apply_type="pick"))
        self.assertIn("需要搭配 apply_type: random",
                      error(apply_type=None, apply_amounts=1))
        self.assertIn("不需要 apply_amounts",
                      error(apply_type="all", apply_amounts=1))


def _real_skill(*, steal_chance=None, strategy_chance=None) -> dict:
    """真实至柔动刚数据；两段概率可覆盖为确定值（同时去掉概率缩放）。"""

    skill = copy.deepcopy(load_data_libraries().skills[ZHI_ROU])
    for trigger in skill["triggers"]:
        chance = None
        if trigger["event"] == "DAMAGE_RECEIVED":
            chance = steal_chance
        elif trigger["event"] == "NORMAL_ATTACK_AFTER":
            chance = strategy_chance
        if chance is not None:
            trigger["chance"] = chance
            trigger.pop("chance_scaling", None)
    return skill


class ZhiRouDongGangDataTests(unittest.TestCase):
    """真实数据：结构 + 端到端。"""

    def test_data_shape(self) -> None:
        skill = _real_skill()
        pre_battle, steal, strategy = skill["triggers"]
        self.assertEqual(pre_battle["event"], "PRE_BATTLE_SKILL")
        for action, target in zip(pre_battle["actions"],
                                  ("FIXED_ALL_ENEMIES", "FIXED_ALL_TEAM")):
            self.assertEqual(action["state_id"], "arena_outgoing_down")
            self.assertEqual(action["rate"], 0.35)
            self.assertEqual(action["requirement"], "normal_attack")
            self.assertEqual(action["target"], target)
        self.assertEqual(steal["event"], "DAMAGE_RECEIVED")
        self.assertEqual(steal["conditions"], {"subject_side": "SELF"})
        self.assertEqual(steal["chance"], 0.5)
        action = steal["actions"][0]
        self.assertEqual(action["type"], "steal")
        self.assertEqual(action["target"], "TRIGGER_COUNTERPART")
        self.assertEqual(action["attributes"], ["intelligence", "defense", "speed"])
        self.assertEqual(action["apply_type"], "random")
        self.assertEqual(action["apply_amounts"], 1)
        self.assertEqual(action["amount"], 10)
        self.assertEqual(action["duration"], 5)
        self.assertEqual(action["max_stacks"], 99)
        self.assertEqual(strategy["event"], "NORMAL_ATTACK_AFTER")
        self.assertEqual(strategy["conditions"], {"subject_side": "TEAM"})
        self.assertEqual(strategy["actions"][0]["damage_type"], "STRATEGY")
        self.assertEqual(strategy["actions"][0]["coefficient"], 1.06)
        for trigger in (steal, strategy):
            self.assertEqual(
                trigger["chance_scaling"],
                {"attribute": "INTELLIGENCE", "a": 280, "b": 380, "c": 1},
            )
        self.assertEqual(
            action["scaling"],
            {"attribute": "INTELLIGENCE", "a": 280, "b": 380, "c": 1},
        )

    def test_end_to_end(self) -> None:
        holder = _general("王异探针", speed=50, inherent_skill=ZHI_ROU)
        mate = _general("戊", "DEPUTY_1", speed=200)
        enemy = _general("甲", speed=300, intelligence=400)
        battle = _battle(
            [holder, mate], [enemy], rounds=2,
            skill_library={ZHI_ROU: _real_skill(steal_chance=1.0,
                                                 strategy_chance=1.0)},
        )
        log = _Log(battle)
        battle.run()

        # ① 战前敌我全体获得“只对普通攻击生效”的造成伤害降低。
        down_owners = sorted(
            event.payload.get("owner_id") for event in log.states
            if event.payload.get("state_id") == "arena_outgoing_down"
        )
        self.assertEqual(down_owners, ["A1", "A2", "B1"])

        # ② 自身每次受到伤害都从伤害来源随机偷一种属性（普攻目标随机，按实际受击次数核对）。
        received = [event for event in log.damage if event.target_id == "A1"]
        gained = log.steals("A1", ZHI_ROU)
        lost = log.steals("B1", ZHI_ROU)
        self.assertTrue(received)
        self.assertEqual(len(gained), len(received))
        self.assertEqual(len(lost), len(received))
        for gain_row, loss_row in zip(gained, lost):
            self.assertIn(gain_row[3], ("intelligence", "defense", "speed"))
            self.assertEqual(gain_row[3], loss_row[3])
            # 持有者智力 100：10 × (100 + 280) / 380 = 10。
            self.assertEqual(gain_row[4], 10.0)
            self.assertEqual(loss_row[4], -10.0)

        # ③ 我军（含自己）普攻后，自身对敌军单体造成谋略伤害。
        strategy_hits = [
            event for event in log.damage
            if (event.payload or {}).get("source_skill_id") == ZHI_ROU
        ]
        self.assertTrue(strategy_hits)
        for event in strategy_hits:
            self.assertEqual(event.actor_id, "A1")
            self.assertEqual(event.target_id, "B1")
            self.assertEqual(event.payload.get("damage_type"), "STRATEGY")

    def test_normal_attack_down_leaves_skill_damage_alone(self) -> None:
        attacker = [_general("甲", speed=300, carried=[ACTIVE_PROBE])]
        base_log = _Log(battle := _battle([_general("乙", speed=50)], attacker))
        battle.run()
        down_log = _Log(battle := _battle(
            [_general("乙", speed=50, inherent_skill=ZHI_ROU)], attacker,
            skill_library={ZHI_ROU: _real_skill(steal_chance=0.0,
                                                 strategy_chance=0.0)},
        ))
        battle.run()

        normal_base = base_log.first_damage("B1", "NORMAL_ATTACK")
        normal_down = down_log.first_damage("B1", "NORMAL_ATTACK")
        self.assertLess(normal_down, normal_base * 0.75)
        self.assertGreater(normal_down, normal_base * 0.55)
        self.assertEqual(
            down_log.first_damage("B1", "SKILL", "active_probe"),
            base_log.first_damage("B1", "SKILL", "active_probe"),
            "敌军的兵刃战法伤害不属于普通攻击，不应被降低",
        )


if __name__ == "__main__":
    unittest.main()

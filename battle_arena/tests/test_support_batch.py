# -*- coding:utf-8 -*-
"""支撑能力批次：免疫 / 遇袭行动滞后 / 受到治疗提升 / 治疗转移 / 按伤害量治疗。

- ``immunity`` 通用状态（immune_state 多值）拦截目标状态新施加；
- 遇袭（行动滞后最后行动）/先攻（率先行动）/双持按正常速度判定；
- ``runtime_received_recovery_bonus`` JSON 入口（受疗提升）；
- ``heal_transfer`` 治疗转移状态（转移部分走完整治疗管线、防递归）；
- ``heal_by_damage`` 按伤害量百分比治疗（动作伤害 + DAMAGE_DEALT 联动）；
- 触发条件 ``source_is_highest_attribute`` 与分支 ``owner_names``。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import StateSpec, parse_config
from battle_arena.custom_skills import build_apply_state_effect
from sgs_v2.battle_core.events import EventType


def _general(name, *, troops=100000, position="COMMANDER",
             speed=100, inherent=None, skills=None, attack=300,
             intelligence=200, defense=200):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["carried_skills"] = skills
    return general


def _collect(battle, event_type):
    events: list = []
    battle.context.event_bus.subscribe(event_type, events.append)
    return events


def _unit_id(battle, name):
    return next(
        u.unit_id for u in battle.context.units.values() if u.name == name
    )


def _apply_state_trigger(state_id, *, extra=None):
    action = {"type": "state", "state_id": state_id,
              "target": "SELF", "duration": 99, "removable": False}
    if extra:
        action.update(extra)
    return {
        "id": f"apply_{state_id}", "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "BATTLE_START", "chance": 1.0, "actions": [action]}
        ],
    }


def _apply_directly(battle, state_id, owner_id, source_id, extra=None):
    """绕过触发器直接施加状态（行动序测试用：BATTLE_START 尚未执行）。"""

    action = {"state_id": state_id, "expires_round": 99,
              "stack_mode": "refresh", "removable": False}
    if extra:
        action.update(extra)
    spec = StateSpec(**action)
    effect = build_apply_state_effect(
        spec, owner_id=owner_id, source_id=source_id, source_skill_id="probe"
    )
    battle.systems.effect_executor.execute(battle.context, effect)


class ImmunityStateTests(unittest.TestCase):
    """immunity：immune_state 列表内的状态新施加被拦截，其余照常。"""

    def _run(self, immune_state):
        probed = {
            "id": "apply_weak_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "apply_states": [
                {"state_id": "weakness", "duration": 2, "removable": True},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, inherent=probed),
                ]},
                {"generals": [
                    _general("敌1", speed=90,
                             inherent=_apply_state_trigger(
                                 "immunity",
                                 extra={"immune_state": immune_state},
                             )),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        rejected = _collect(battle, EventType.STATE_APPLICATION_REJECTED)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        return rejected, applied

    def test_blocks_listed_states(self) -> None:
        rejected, applied = self._run(
            immune_state="silence,disarm,weakness"
        )
        blocked = [
            e for e in rejected
            if e.payload.get("state_id") == "weakness"
            and e.payload.get("reason") == "IMMUNITY_PROTECTION"
        ]
        landed = [
            e for e in applied if e.payload.get("state_id") == "weakness"
        ]
        self.assertTrue(blocked, "免疫列表内的虚弱应被拦截")
        self.assertFalse(landed, "被免疫的状态不应落地")

    def test_allows_unlisted_states(self) -> None:
        rejected, applied = self._run(immune_state="silence,disarm")
        blocked = [
            e for e in rejected
            if e.payload.get("state_id") == "weakness"
        ]
        landed = [
            e for e in applied if e.payload.get("state_id") == "weakness"
        ]
        self.assertFalse(blocked, "免疫列表外的状态不应拦截")
        self.assertTrue(landed, "免疫列表外的状态应照常落地")


class ActionOrderTiersTests(unittest.TestCase):
    """遇袭行动滞后 / 先攻率先行动 / 双持按正常速度判定。"""

    def _order_names(self, ambush_on=None, first_on=None):
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("甲", speed=100)]},
                {"generals": [
                    _general("快敌", speed=400),
                    _general("中敌", position="DEPUTY_1", speed=200),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        apply_to = {
            "ambush": ambush_on,
            "first_strike": first_on,
        }
        for state_id, name in apply_to.items():
            if name:
                _apply_directly(
                    battle, state_id, _unit_id(battle, name),
                    _unit_id(battle, "甲"),
                )
        order = battle.systems.action_order_system.determine_order(
            battle.context
        )
        return [u.name for u in order]

    def test_ambush_acts_last(self) -> None:
        names = self._order_names(ambush_on="快敌")
        self.assertEqual(names[-1], "快敌", "遇袭持有者最后行动")

    def test_first_strike_acts_first(self) -> None:
        names = self._order_names(first_on="中敌")
        self.assertEqual(names[0], "中敌", "先攻持有者率先行动")

    def test_both_states_cancel_out(self) -> None:
        names = self._order_names(ambush_on="快敌", first_on="快敌")
        self.assertEqual(names[0], "快敌", "双持先攻+遇袭按正常速度判定")


class ReceivedRecoveryBonusTests(unittest.TestCase):
    """受到治疗提升 JSON 入口：同一结算相对无提升时 ×(1+rate)。"""

    def _run(self, *, boost):
        # 甲带一个大伤害主动（提供足量伤兵池，避免容量截断吃掉提升量）。
        striker = {
            "id": "wound_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.5}],
        }
        healer = {
            "id": "heal_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0, "actions": [
                    {"type": "recovery", "amount": 1000, "target": "SELF"},
                ]},
            ],
        }
        inherent = (
            _apply_state_trigger(
                "runtime_received_recovery_bonus", extra={"rate": 0.16}
            )
            if boost
            else {
                "id": "noop", "type": "COMMAND", "target": "SELF",
                "triggers": [
                    {"event": "BATTLE_START", "chance": 0.0, "actions": [
                        {"type": "damage", "damage_type": "WEAPON",
                         "coefficient": 0.01, "target": "SELF"},
                    ]},
                ],
            }
        )
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, inherent=striker),
                ]},
                {"generals": [
                    _general("敌1", speed=90, inherent=inherent,
                             skills=[healer]),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=7)
        recovered = _collect(battle, EventType.TROOPS_RECOVERED)
        battle.run()
        holder = _unit_id(battle, "敌1")
        return [
            e.payload.get("modified_recovery")
            for e in recovered
            if e.target_id == holder
            and e.payload.get("base_recovery") == 1000
        ]

    def test_boosts_recovery_relative(self) -> None:
        boosted = self._run(boost=True)
        baseline = self._run(boost=False)
        self.assertTrue(boosted and baseline, "两种配置都应有治疗结算")
        # 首次治疗结算前的历史两配置一致（士气等基础修正相同），提升应
        # 恰好 ×1.16（CEIL 容差 2）；后续结算因士气轨迹分叉不逐条比较。
        self.assertAlmostEqual(
            boosted[0], baseline[0] * 1.16, delta=2,
            msg="受疗提升应使治疗量 ×1.16",
        )


class HealTransferTests(unittest.TestCase):
    """治疗转移：受疗者保留 (1-rate) 部分，转移部分给目标（走完整管线）。"""

    def test_transfer_moves_ratio_to_target(self) -> None:
        striker = {
            "id": "wound_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.5}],
        }
        healer = {
            "id": "heal_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0, "actions": [
                    {"type": "recovery", "amount": 1000, "target": "SELF"},
                ]},
            ],
        }
        transfer = {
            "id": "give_transfer", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": "heal_transfer",
                     "rate": 0.5, "transfer_target": "SELF",
                     "target": "FIXED_ALL_ENEMIES", "duration": 99,
                     "removable": True},
                ]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, troops=200000,
                             inherent=transfer, skills=[striker]),
                ]},
                {"generals": [
                    _general("敌1", speed=90, troops=1000000,
                             inherent=healer),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        recovered = _collect(battle, EventType.TROOPS_RECOVERED)
        battle.run()
        holder = _unit_id(battle, "敌1")
        caster = _unit_id(battle, "甲")
        holder_heals = [
            e for e in recovered
            if e.target_id == holder and e.payload.get("base_recovery") == 1000
        ]
        caster_heals = [e for e in recovered if e.target_id == caster]
        self.assertTrue(holder_heals, "受疗者应获得保留部分的治疗")
        self.assertTrue(caster_heals, "施加者应获得转移部分的治疗")
        self.assertEqual(
            holder_heals[0].payload.get("modified_recovery"), 500,
            "受疗者保留 50%",
        )
        self.assertEqual(
            caster_heals[0].payload.get("base_recovery"), 500,
            "转移 50% 给施加者（按原治疗量路由）",
        )


class HealByDamageTests(unittest.TestCase):
    """按伤害量百分比治疗：动作伤害后治疗 = 实际伤害 × ratio。"""

    def test_heals_ratio_of_action_damage(self) -> None:
        skill = {
            "id": "hb_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "actions": [
                {"type": "damage", "damage_type": "WEAPON",
                 "coefficient": 0.05, "target": "SINGLE_RANDOM_ENEMY"},
                {"type": "heal_by_damage", "ratio": 0.3, "target": "SELF"},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, inherent=skill),
                ]},
                {"generals": [
                    _general("敌1", speed=90, troops=1000000),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        dealt = _collect(battle, EventType.DAMAGE_DEALT)
        recovered = _collect(battle, EventType.TROOPS_RECOVERED)
        battle.run()
        attacker = _unit_id(battle, "甲")
        probe_damage = [
            e for e in dealt
            if e.actor_id == attacker
            and e.payload.get("source_skill_id") == "hb_probe"
        ]
        heals = [
            e for e in recovered
            if e.target_id == attacker
            and e.payload.get("source_skill_id") == "hb_probe"
        ]
        self.assertTrue(probe_damage and heals)
        expected = int(
            float(probe_damage[0].payload.get("damage")) * 0.3
        )
        self.assertEqual(
            heals[0].payload.get("modified_recovery"), expected,
            "治疗量 = 实际伤害 × 30%",
        )

    def test_damage_dealt_trigger_linkage(self) -> None:
        """DAMAGE_DEALT 联动：payload 回退取伤害（非攻制胜口径）。"""

        healer = {
            "id": "hb_link", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "DAMAGE_DEALT", "chance": 1.0,
                 "conditions": {"subject_side": "SELF"},
                 "actions": [
                     {"type": "heal_by_damage", "ratio": 0.2,
                      "target": "SELF"},
                 ]},
            ],
        }
        attacker = {
            "id": "attacker_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, inherent=healer,
                             skills=[attacker]),
                ]},
                {"generals": [_general("敌1", speed=90, troops=1000000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        dealt = _collect(battle, EventType.DAMAGE_DEALT)
        recovered = _collect(battle, EventType.TROOPS_RECOVERED)
        battle.run()
        attacker_id = _unit_id(battle, "甲")
        # 触发对甲的每次伤害都成立（含普攻），期望值 = 各次伤害 × 20%。
        all_damage = [
            float(e.payload.get("damage"))
            for e in dealt if e.actor_id == attacker_id
        ]
        heals = [
            e for e in recovered
            if e.target_id == attacker_id
            and e.payload.get("source_skill_id") == "hb_link"
        ]
        self.assertTrue(all_damage and heals)
        expected_values = {int(value * 0.2) for value in all_damage}
        for heal in heals:
            self.assertIn(
                heal.payload.get("modified_recovery"), expected_values,
                "联动治疗量 = 事件伤害 × 20%",
            )


class HighestAttributeConditionTests(unittest.TestCase):
    """source_is_highest_attribute：只有属性最高的我方单位伤害触发联动。"""

    def _battle(self):
        healer = {
            "id": "ha_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "DAMAGE_DEALT", "chance": 1.0,
                 "conditions": {
                     "subject_side": "TEAM",
                     "source_is_highest_attribute": "ATTACK",
                 },
                 "use_source_as_actor": True,
                 "actions": [
                     {"type": "heal_by_damage", "ratio": 1.0,
                      "target": "SELF"},
                 ]},
            ],
        }
        attacker = {
            "id": "atk", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        # 战前自伤（提供伤兵池，保证治疗产生 TROOPS_RECOVERED）。
        primer = {
            "id": "primer", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0, "actions": [
                    {"type": "damage", "damage_type": "WEAPON",
                     "coefficient": 0.05, "target": "SELF"},
                ]},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("高武", speed=300, attack=900,
                             inherent=healer, skills=[attacker, primer]),
                    _general("低武", position="DEPUTY_1", speed=200,
                             attack=300, skills=[attacker, primer]),
                ]},
                {"generals": [_general("敌1", speed=90, troops=1000000)]},
            ],
        }
        return build_battle(parse_config(config), seed=5)

    def test_only_highest_attack_triggers(self) -> None:
        battle = self._battle()
        recovered = _collect(battle, EventType.TROOPS_RECOVERED)
        battle.run()
        high = _unit_id(battle, "高武")
        low = _unit_id(battle, "低武")
        high_heals = [e for e in recovered if e.target_id == high
                      and e.payload.get("source_skill_id") == "ha_probe"]
        low_heals = [e for e in recovered if e.target_id == low
                     and e.payload.get("source_skill_id") == "ha_probe"]
        self.assertTrue(high_heals, "武力最高者的伤害应触发联动治疗")
        self.assertFalse(low_heals, "非最高者的伤害不应触发")


class SpecialStatePrimitiveTests(unittest.TestCase):
    """新原语的特殊状态版本：immunity / received_recovery_up / healing_transfer。"""

    def test_special_state_primitives_end_to_end(self) -> None:
        from battle_arena.special_states import (
            SpecialStateDef,
            SpecialStateEffect,
            register_special_state_def,
        )

        register_special_state_def(
            SpecialStateDef(
                state_id="test_aura_st",
                name="测试光环",
                effects=(
                    SpecialStateEffect(
                        kind="immunity",
                        immune_states=("silence", "healing_ban"),
                    ),
                    SpecialStateEffect(
                        kind="received_recovery_up", rate=0.10
                    ),
                ),
                side="buff",
            )
        )
        register_special_state_def(
            SpecialStateDef(
                state_id="test_leech_st",
                name="测试汲灵",
                effects=(
                    SpecialStateEffect(
                        kind="healing_transfer",
                        transfer_rate=0.3,
                        transfer_target="SELF",
                    ),
                ),
                side="debuff",
            )
        )
        # 受疗提升光环挂在受疗者身上；汲灵由施加者对敌军施加（转移给自己）。
        striker = {
            "id": "wound_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.5}],
        }
        aura_giver = {
            "id": "aura_give", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": "test_aura_st",
                     "target": "SELF", "duration": 99, "removable": False},
                ]},
            ],
        }
        leech_giver = {
            "id": "leech_give", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": "test_leech_st",
                     "rate": 0.3, "transfer_target": "SELF",
                     "target": "FIXED_ALL_ENEMIES", "duration": 99,
                     "removable": False},
                ]},
            ],
        }
        healer = {
            "id": "heal_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0, "actions": [
                    {"type": "recovery", "amount": 1000, "target": "SELF"},
                ]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("甲", speed=300, troops=200000,
                             inherent=leech_giver, skills=[striker]),
                ]},
                {"generals": [
                    _general("敌1", speed=90, inherent=aura_giver,
                             skills=[healer]),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        recovered = _collect(battle, EventType.TROOPS_RECOVERED)
        battle.run()
        holder = _unit_id(battle, "敌1")
        caster = _unit_id(battle, "甲")
        holder_heals = [
            e for e in recovered
            if e.target_id == holder and e.payload.get("base_recovery") == 1000
        ]
        caster_heals = [e for e in recovered if e.target_id == caster]
        # 敌1：受疗提升 10% → 1100，转移 30% → 保留 770。
        self.assertEqual(
            holder_heals[0].payload.get("modified_recovery"), 770,
            "受疗提升 10% 后转移 30%（1100 × 0.7）",
        )
        # 甲获得转移的 330。
        self.assertTrue(
            any(e.payload.get("base_recovery") == 330
                for e in caster_heals),
            "转移 330 给施加者",
        )


class OwnerNamesBranchTests(unittest.TestCase):
    """owner_names 分支：按施法者名字匹配（董卓统领特判口径）。"""

    def _run(self, owner_name):
        probe = {
            "id": "ob_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0, "actions": [
                    {"type": "conditional", "iterate": "SELF",
                     "branches": [
                         {"conditions": {"owner_names": ["董卓"]},
                          "actions": [{"type": "state",
                                       "state_id": "runtime_received_recovery_bonus",
                                       "rate": 0.20, "target": "SELF",
                                       "duration": 99,
                                       "removable": False}]},
                         {"actions": [{"type": "state",
                                       "state_id": "runtime_received_recovery_bonus",
                                       "rate": 0.16, "target": "SELF",
                                       "duration": 99,
                                       "removable": False}]},
                     ]},
                ]},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general(owner_name, speed=300, inherent=probe),
                ]},
                {"generals": [_general("敌1", speed=90)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        holder = _unit_id(battle, owner_name)
        rates = []
        for e in applied:
            if e.target_id != holder:
                continue
            if e.payload.get("state_id") != "runtime_received_recovery_bonus":
                continue
            params = e.payload.get("runtime_params") or {}
            rate = params.get("rate") or {}
            rates.append((rate.get("numerator"), rate.get("denominator")))
        return rates

    def test_owner_name_branch(self) -> None:
        # 董卓（名字匹配）→ 0.20 = 1/5；其他名字 → 0.16 = 4/25。
        self.assertEqual(self._run("董卓"), [(1, 5)])
        self.assertEqual(self._run("孙权"), [(4, 25)])


if __name__ == "__main__":
    unittest.main()

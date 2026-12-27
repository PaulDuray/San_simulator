# -*- coding:utf-8 -*-
"""v5.38：执行者在单个动作内部阵亡（逐目标结算中途）的回归。

真实崩溃（用户队伍 梦桃园 vs 飞天赵云，种子 2，进阶 0 / 典藏动态关闭）：
关羽发动【梦·威震华夏】（FIXED_ALL_ENEMIES 逐目标结算）时，EX赵云的
【拓·舍身卫主】反击把他打死在半途；``_execute_damage`` 的
``for target in targets`` 循环只查终局锁存、没查执行者存活，继续以阵亡
的关羽为来源提交伤害 → 引擎抛
``InvalidDamageParticipantError: damage source is dead: A2``，整场中断。

口径（与动作循环入口 ~711 行 ``if not actor.is_alive or self._is_finalized()``
一致）：执行者在某个动作内部阵亡后，这个动作剩余的目标不再结算；
已结算的部分保持不变；不抛异常，对战正常继续。

本文件用内联配置复现同类场景（不依赖用户本地数据）：
- 施法者带对 FIXED_ALL_ENEMIES 的伤害动作，敌方首个目标带「受到伤害后
  反击」被动（DAMAGE_RECEIVED 触发 + damage 动作 target: TRIGGER_COUNTERPART，
  参考 st_she_shen_wei_zhu 写法），反击伤害足以秒杀低兵力施法者；
- 施法者不是主将（主将是高防肉盾），其阵亡不触发判负锁存——保证测到
  的是「执行者存活」守卫本身，而不是 _is_finalized 终局锁存。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType


def _general(name: str, position: str = "COMMANDER", **extra) -> dict:
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


AOE_CAST = {
    "id": "aoe_cast", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "FIXED_ALL_ENEMIES",
    "actions": [{
        "type": "damage", "damage_type": "WEAPON",
        "coefficient": 1.0, "target": "FIXED_ALL_ENEMIES",
    }],
}

# 反击被动：受到伤害后对伤害来源反击一次（足以秒杀兵力 100 的施法者）。
COUNTER_KILL = {
    "id": "counter_kill", "type": "PASSIVE", "target": "SELF",
    "triggers": [{
        "event": "DAMAGE_RECEIVED", "chance": 1.0,
        "conditions": {"subject_side": "SELF", "counterpart_side": "ENEMY"},
        "actions": [{
            "type": "damage", "damage_type": "WEAPON",
            "coefficient": 3.0, "target": "TRIGGER_COUNTERPART",
        }],
    }],
}

# 江天长焰类：先给全体敌军上标记，再逐目标按层数结算伤害（同一次施放
# 内对多个目标提交实时伤害）。
FLAME_CAST = {
    "id": "flame_cast", "type": "ACTIVE", "activation_chance": 1.0,
    "target": "SELF",
    "actions": [
        {"type": "state", "state_id": "st_test_mark",
         "target": "FIXED_ALL_ENEMIES", "duration": 9,
         "stack_mode": "instance", "max_stacks": 9, "removable": True},
        {"type": "stack_layer_damage", "state_id": "st_test_mark",
         "layers_min": 1, "damage": {"type": "WEAPON", "coefficient": 1.0},
         "target": "FIXED_ALL_ENEMIES"},
    ],
}

SKILLS = {
    "aoe_cast": AOE_CAST,
    "counter_kill": COUNTER_KILL,
    "flame_cast": FLAME_CAST,
}

# 纯计数标记状态（零效果原语）：stack_layer_damage 的层数探针。
SPECIAL_STATES = {
    "st_test_mark": {"name": "测试标记", "side": "debuff", "effects": []},
}


def _counter_battle_config(*, counter: bool, caster_troops: int) -> dict:
    """施法者 + 肉盾主将 vs 反击坦克 + 两名皮糙敌军（固定阵容骨架）。

    - A1 肉盾主将：高防高兵力，永不被打死 → 施法者阵亡不触发判负锁存；
    - A2 施法者：速度全场最高（先手发动战法）、兵力极低 → 被反击秒杀；
    - B1 首个目标：受击反击（attack 3000 × 3.0 → 秒杀施法者），自身高兵力
      不被战法打死；B2/B3 皮糙（defense 5000）+ 低攻，正常打不死任何人。
    """

    b1_extra = (
        {"inherent_skill": "counter_kill", "attack": 3000, "defense": 1000}
        if counter
        else {"attack": 3000, "defense": 1000}
    )
    return parse_config({
        "max_rounds": 2, "seed": 5, "skill_library": SKILLS,
        "special_states": SPECIAL_STATES,
        "teams": [
            {"generals": [
                _general("肉盾主将", speed=10, defense=5000),
                _general("施法者", "DEPUTY_1", speed=300,
                         troops=caster_troops, attack=1000,
                         inherent_skill="aoe_cast"),
            ]},
            {"generals": [
                _general("反击坦克", speed=100, **b1_extra),
                _general("皮糙甲", "DEPUTY_1", speed=100,
                         defense=5000, attack=10),
                _general("皮糙乙", "DEPUTY_2", speed=100,
                         defense=5000, attack=10),
            ]},
        ],
    })


def _collect_damage_dealt(battle) -> list:
    events: list = []
    battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, events.append)
    return events


class DeadActorMidActionTests(unittest.TestCase):
    """damage 动作逐目标结算中途执行者阵亡：剩余目标不再结算。"""

    def test_counter_killing_caster_mid_action_skips_remaining_targets(self) -> None:
        battle = build_battle(
            _counter_battle_config(counter=True, caster_troops=100), seed=5
        )
        events = _collect_damage_dealt(battle)
        result = battle.run()   # 修复前：InvalidDamageParticipantError: damage source is dead: A2

        # 对战正常结束（施法者非主将，判负不锁存，跑满回合数）。
        self.assertEqual(result.rounds_completed, 2)
        # 反击把施法者打死在动作中途；两名皮糙敌军健在。
        self.assertFalse(battle.context.get_unit("A2").is_alive,
                         "施法者应被反击打死在动作中途")
        self.assertTrue(battle.context.get_unit("B1").is_alive)
        self.assertTrue(battle.context.get_unit("B2").is_alive)
        self.assertTrue(battle.context.get_unit("B3").is_alive)
        # 机制自证：反击（counter_kill）确实打中了施法者（首次受击的反击；
        # 之后 B1 被普攻命中时照常反击肉盾主将，属预期）。
        counters = [e for e in events
                    if e.payload.get("source_skill_id") == "counter_kill"]
        self.assertTrue(counters, "反击应至少触发一次")
        self.assertEqual(counters[0].target_id, "A2",
                         "第一发反击应打向施法者（伤害来源）")
        # 该动作只结算了首个目标；施法者阵亡后剩余目标不再被提交伤害。
        hits = [e for e in events
                if e.payload.get("source_skill_id") == "aoe_cast"]
        self.assertEqual([e.target_id for e in hits], ["B1"],
                         "已结算目标保持，后续目标不再被阵亡施法者打中")

    def test_alive_caster_hits_all_targets(self) -> None:
        # 回归保护：执行者未被反击打死时，全体伤害照常命中所有目标。
        battle = build_battle(
            _counter_battle_config(counter=False, caster_troops=10000), seed=5
        )
        events = _collect_damage_dealt(battle)
        result = battle.run()

        self.assertTrue(battle.context.get_unit("A2").is_alive,
                        "无反击时施法者应存活")
        hits = [e for e in events
                if e.payload.get("source_skill_id") == "aoe_cast"]
        self.assertEqual(
            {e.target_id for e in hits}, {"B1", "B2", "B3"},
            "执行者存活时全体伤害照常命中所有目标",
        )
        self.assertTrue(all(
            battle.context.get_unit(unit_id).is_alive
            for unit_id in ("B1", "B2", "B3")
        ))


class DeadActorMidStackLayerDamageTests(unittest.TestCase):
    """stack_layer_damage 同口径：执行者循环中途阵亡即停（同类审计修复）。"""

    def test_stack_layer_damage_stops_when_actor_dies_mid_loop(self) -> None:
        config = parse_config({
            "max_rounds": 2, "seed": 5, "skill_library": SKILLS,
            "teams": [
                {"generals": [
                    _general("肉盾主将", speed=10, defense=5000),
                    _general("纵火者", "DEPUTY_1", speed=300, troops=100,
                             attack=1000, inherent_skill="flame_cast"),
                ]},
                {"generals": [
                    _general("反击坦克", speed=100, defense=1000,
                             attack=3000, inherent_skill="counter_kill"),
                    _general("皮糙甲", "DEPUTY_1", speed=100,
                             defense=5000, attack=10),
                    _general("皮糙乙", "DEPUTY_2", speed=100,
                             defense=5000, attack=10),
                ]},
            ],
        })
        battle = build_battle(config, seed=5)
        events = _collect_damage_dealt(battle)
        result = battle.run()   # 修复前：InvalidDamageParticipantError: damage source is dead: A2

        self.assertEqual(result.rounds_completed, 2)
        self.assertFalse(battle.context.get_unit("A2").is_alive,
                         "纵火者应被反击打死在逐目标结算中途")
        hits = [e for e in events
                if e.payload.get("source_skill_id") == "flame_cast"]
        self.assertEqual([e.target_id for e in hits], ["B1"],
                         "已结算目标保持，后续目标不再被阵亡执行者打中")
        self.assertTrue(battle.context.get_unit("B2").is_alive)
        self.assertTrue(battle.context.get_unit("B3").is_alive)


if __name__ == "__main__":
    unittest.main()

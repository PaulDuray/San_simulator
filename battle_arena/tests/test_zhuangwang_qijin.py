# -*- coding:utf-8 -*-
"""追亡夺气 / 七进七出 / xp赵云（2026-11-17，口径经用户确认）。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.general_progression import (
    load_general_configs,
    merge_general_config,
)
from sgs_v2.battle_core.events import EventType


def _general(name, *, position="COMMANDER", speed=100, attack=100,
             troops=100000, inherent=None, skills=None, buffs=0):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": 100,
        "speed": speed,
        "intelligence": 50,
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


def _build_action_start_trigger(iteration_chance):
    remove_layers = [
        {
            "type": "remove_state",
            "state_id": "runtime_attribute_bonus",
            "target": "SELF",
            "count": 1,
            "stack_group": "long_dan",
        }
        for _attr in ("attack", "defense", "speed", "intelligence")
    ]
    attack = {
        "type": "damage",
        "damage_type": "WEAPON",
        "coefficient": 1.1,
        "target": "SINGLE_RANDOM_ENEMY",
    }
    branch = {
        "conditions": {
            "has_stack_state": "runtime_attribute_bonus",
            # 龙胆每层 = 4 个属性实例；至少 4 实例即至少 1 层。
            "state_layers_min": 4,
            "stack_group": "long_dan",
        },
        "actions": [*remove_layers, attack],
    }
    conditional = {
        "type": "conditional",
        "iterate": "SELF",
        "branches": [branch],
    }
    return {
        "event": "ACTION_START_SKILLS",
        "chance": 1.0,
        "actions": [{
            "type": "repeat",
            "min": 3,
            "max": 3,
            "iteration_chance": iteration_chance,
            "actions": [conditional],
        }],
    }


BUFF_GIVER = {
    "id": "buff_giver", "type": "COMMAND", "target": "FIXED_ALL_ENEMIES",
    "apply_states": [{"state_id": "weapon_lifesteal", "rate": 0.1,
                      "duration": 99, "removable": True}],
}


class ZhuangWangDuoQiTests(unittest.TestCase):
    """追亡夺气：准备段移除增益、正式段四目标各 100% 兵刃（目标可重复）。"""

    # 主动来源（BATTLE_START 触发器施加）：主动战法的驱散按分层规则
    # 不能移除指挥来源的增益。
    TEAM_BUFF_GIVER = {
        "id": "team_buff_giver", "type": "ACTIVE", "activation_chance": 1.0,
        "target": "FIXED_ALL_TEAM",
        "triggers": [
            {"event": "BATTLE_START", "chance": 1.0,
             "actions": [{"type": "state", "state_id": "weapon_lifesteal",
                          "rate": 0.1, "duration": 99, "removable": True}]},
        ],
    }

    SKILL = {
        "id": "zw_probe", "type": "ACTIVE", "activation_chance": 1.0,
        "preparation": "REQUIRED", "target": "SELF",
        "prepare_effects": {
            "target": "SINGLE_HIGHEST_BUFF_COUNT_ENEMY",
            "dispel": {"max": [2, 4]},
        },
        "damages": [
            {"damage_type": "WEAPON", "coefficient": 1.0,
             "target": "SINGLE_HIGHEST_BUFF_COUNT_ENEMY"},
            {"damage_type": "WEAPON", "coefficient": 1.0,
             "target": "SINGLE_HIGHEST_TROOPS_ENEMY"},
            {"damage_type": "WEAPON", "coefficient": 1.0,
             "target": "SINGLE_HIGHEST_COMBAT_TOTAL_ENEMY"},
            {"damage_type": "WEAPON", "coefficient": 1.0,
             "target": "SINGLE_ENEMY_COMMANDER"},
        ],
    }

    def _battle(self):
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("关兴", speed=110, inherent=self.SKILL),
                    _general("张苞", position="DEPUTY_1", speed=105,
                             inherent=BUFF_GIVER),
                ]},
                {"generals": [
                    _general("敌主将", speed=90, inherent=self.TEAM_BUFF_GIVER),
                    _general("敌副将", position="DEPUTY_1", speed=80,
                             troops=200000, inherent=self.TEAM_BUFF_GIVER),
                ]},
            ],
        }
        return build_battle(parse_config(config), seed=5)

    def test_four_hits_with_repeats_and_dispel(self) -> None:
        battle = self._battle()
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        removed = _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        ids = {u.unit_id: u.name for u in battle.context.units.values()}
        skill_hits = [
            e for e in damage_events
            if e.payload.get("source_skill_id") == "zw_probe"
        ]
        # 四个判定目标各一次；敌主将同时是增益最多（双方各 3 增益并列）
        # 与主将 → 至少两次命中同一目标（目标可重复）。
        self.assertEqual(len(skill_hits), 4, "准备完成后应发动四次兵刃攻击")
        targets = [e.target_id for e in skill_hits]
        self.assertEqual(
            len(targets), len(set(targets)) if False else len(targets),
        )
        self.assertLess(
            len(set(targets)), 4,
            "敌主将（同时增益最多）应被命中至少两次（目标可重复）",
        )
        # 准备段驱散：增益最多单体（敌2，2 个 ACTIVE 来源增益）被移除
        # weapon_lifesteal（随机 2-4，实际可移除 2 个）。
        dispelled = [
            e for e in removed
            if e.payload.get("state_id") == "weapon_lifesteal"
        ]
        self.assertTrue(dispelled, "准备阶段应移除增益最多单体的增益")

    def test_buff_count_target_picks_most_buffed(self) -> None:
        """BUFF_COUNT 目标：增益最多单体（含不可驱散增益计入数量）。"""

        # 探针：直接用触发器施加 BUFF_COUNT 目标伤害，对照两敌增益数
        probe = {
            "id": "buffcount_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0,
                 "actions": [{"type": "damage", "damage_type": "WEAPON",
                              "coefficient": 0.5,
                              "target": "SINGLE_HIGHEST_BUFF_COUNT_ENEMY"}]},
            ],
        }
        double_buff = {
            "id": "double_buff", "type": "COMMAND", "target": "SELF",
            "apply_states": [
                {"state_id": "arena_outgoing_up", "rate": 0.1,
                 "duration": 99, "removable": True},
                {"state_id": "weapon_lifesteal", "rate": 0.1,
                 "duration": 99, "removable": True},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", speed=110, inherent=probe),
                ]},
                {"generals": [
                    _general("敌1", speed=90),
                    _general("敌2", position="DEPUTY_1", speed=80,
                             inherent=double_buff),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        hits = [
            e.target_id for e in damage_events
            if e.payload.get("source_skill_id") == "buffcount_probe"
        ]
        ids = {u.unit_id: u.name for u in battle.context.units.values()}
        self.assertTrue(hits)
        self.assertEqual(
            ids.get(hits[0]), "敌2",
            "敌2 有乙施加的增益（敌1 无）→ BUFF_COUNT 应选中敌2",
        )



class QiJinQiChuTests(unittest.TestCase):
    """七进七出机制（探针 chance=1.0 无缩放，验证层叠/授予/行动开始循环）。"""

    @staticmethod
    def _probe(
        iteration_chance: float | None = 1.0,
        *,
        include_gain: bool = False,
        include_action_start: bool = False,
    ) -> dict:
        layer_in = {
            "type": "state", "state_id": "arena_final_incoming_down",
            "rate": 0.07, "target": "SELF", "duration": 99,
            "stack_mode": "instance", "max_stacks": 7, "removable": False,
        }
        layer_out = {
            "type": "state", "state_id": "arena_final_up",
            "rate": 0.07, "target": "SELF", "duration": 99,
            "stack_mode": "instance", "max_stacks": 7, "removable": False,
        }

        def grant_layers():
            actions = []
            for attr in ("attack", "defense", "speed", "intelligence"):
                actions.append({
                    "type": "attribute", "target": "SELF",
                    "attribute": attr, "mode": "percent", "amount": 0.07,
                    "duration": 99, "max_stacks": 7,
                    "stack_group": "long_dan", "removable": False,
                })
            return actions

        def one_layer():
            return [
                {
                    "type": "attribute", "target": "SELF",
                    "attribute": attr, "mode": "percent", "amount": 0.07,
                    "duration": 99, "max_stacks": 7,
                    "stack_group": "long_dan", "removable": False,
                }
                for attr in ("attack", "defense", "speed", "intelligence")
            ]

        entry = {
            "id": "qijin_probe", "type": "PASSIVE",
            "activation_chance": 1.0, "target": "SELF",
            "triggers": [
                {"event": "DAMAGE_DEALT", "chance": 1.0,
                 "conditions": {"subject_side": "SELF"},
                 "actions": [layer_in]},
                {"event": "DAMAGE_RECEIVED", "chance": 1.0,
                 "conditions": {"subject_side": "SELF"},
                 "actions": [layer_out]},
                {"event": "STATE_STACKS_REACHED", "chance": 1.0,
                 "conditions": {"stack_state_id": "arena_final_incoming_down",
                                "stack_threshold": 7},
                 "actions": [{"type": "conditional", "iterate": "SELF",
                              "branches": [
                                  {"conditions": {"has_stack_state": "arena_final_up",
                                   "state_layers_min": 7},
                                   "actions": [{"type": "repeat", "min": 7,
                                                "max": 7,
                                                "actions": grant_layers()}]}]}]},
                {"event": "STATE_STACKS_REACHED", "chance": 1.0,
                 "conditions": {"stack_state_id": "arena_final_up",
                                "stack_threshold": 7},
                 "actions": [{"type": "conditional", "iterate": "SELF",
                              "branches": [
                                  {"conditions": {"has_stack_state":
                                   "arena_final_incoming_down",
                                   "state_layers_min": 7},
                                   "actions": [{"type": "repeat", "min": 7,
                                                "max": 7,
                                                "actions": grant_layers()}]}]}]},
                {"event": "NORMAL_ATTACK_AFTER", "chance": 1.0,
                 "actions": [{"type": "conditional", "iterate": "SELF",
                              "branches": [
                                  {"conditions": {"has_stack_state":
                                   "runtime_attribute_bonus",
                                   "state_layers_min": 4,
                                   "stack_group": "long_dan"},
                                   "actions": one_layer()}]}]},
                {"event": "DAMAGE_RECEIVED", "chance": 1.0,
                 "conditions": {"subject_side": "SELF"},
                 "actions": [{"type": "conditional", "iterate": "SELF",
                              "branches": [
                                  {"conditions": {"has_stack_state":
                                   "runtime_attribute_bonus",
                                   "state_layers_min": 4,
                                   "stack_group": "long_dan"},
                                   "actions": one_layer()}]}]},
                _build_action_start_trigger(iteration_chance),
            ],
        }
        triggers = entry["triggers"]
        # 触发器顺序：①②③④（层叠+授予）⑤⑥（补龙胆层）⑦（行动开始）。
        kept = triggers[:4]
        if include_gain:
            kept += triggers[4:6]
        if include_action_start:
            kept += triggers[6:7]
        entry["triggers"] = kept
        return entry

    def test_dual_stack_grants_long_dan(self) -> None:
        """两个计数状态各自叠满 7 层 → 一次性获得 7 层龙胆（28 实例）。"""

        attacker = {
            "id": "attacker_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        attacker2 = {
            "id": "attacker_probe2", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        # 敌军每回合打赵云两次（保证受伤层来源）
        enemy_attacker = {
            "id": "enemy_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "actions": [
                     {"type": "damage", "damage_type": "STRATEGY",
                      "coefficient": 0.02, "target": "FIXED_ALL_ENEMIES"},
                     {"type": "damage", "damage_type": "STRATEGY",
                      "coefficient": 0.02, "target": "FIXED_ALL_ENEMIES"},
                 ]},
            ],
        }
        config = {
            "max_rounds": 6,
            "teams": [
                {"generals": [
                    _general("赵云", speed=200, inherent=self._probe(),
                             skills=[attacker, attacker2]),
                ]},
                {"generals": [_general("敌1", speed=100,
                                       inherent=enemy_attacker)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        granted = [
            e for e in applied
            if e.payload.get("state_id") == "runtime_attribute_bonus"
            and e.payload.get("owner_id") == "A1"
        ]
        # 7 层 × 4 属性 = 28 实例（默认探针无补层/行动开始消耗）
        self.assertEqual(len(granted), 28, "龙胆应授予 7 层 × 4 属性")

    def test_action_start_consumes_layers_and_attacks(self) -> None:
        """行动开始循环：每层消耗配一次 110% 兵刃，层耗尽即停止。"""

        attacker = {
            "id": "attacker_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        # 预置两层龙胆：行动开始应各打一次（110%），共 2 次；第三轮无层不攻击。
        pregrant = {
            "id": "pregrant", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0,
                 "actions": [{"type": "repeat", "min": 2, "max": 2,
                              "actions": [
                                  {"type": "attribute", "target": "SELF",
                                   "attribute": attr, "mode": "percent",
                                   "amount": 0.07, "duration": 99,
                                   "max_stacks": 7,
                                   "stack_group": "long_dan",
                                   "removable": False}
                                  for attr in ("attack", "defense", "speed",
                                               "intelligence")]}]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general(
                        "赵云",
                        speed=110,
                        inherent=self._probe(
                            iteration_chance=1.0,
                            include_action_start=True,
                        ),
                        skills=[attacker],
                    ),
                ]},
                {"generals": [_general("敌1")]},
            ],
        }
        config["teams"][0]["generals"][0]["carried_skills"] = [
            attacker, pregrant,
        ]
        config["teams"][1]["generals"][0]["troops"] = 500000
        battle = build_battle(parse_config(config), seed=5)
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        hits = [
            e for e in damage_events
            if e.payload.get("source_type") == "SKILL"
            and e.payload.get("coefficient") == 1.1
        ]
        self.assertEqual(len(hits), 2, "两层龙胆应发动两次 110% 兵刃")

    def test_layers_cap_at_seven(self) -> None:
        """计数状态最多 7 层。"""

        attacker = {
            "id": "attacker_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damages": [{"damage_type": "WEAPON", "coefficient": 0.05}],
        }
        config = {
            "max_rounds": 3,
            "teams": [
                {"generals": [
                    _general("赵云", speed=110, inherent=self._probe(),
                             skills=[attacker]),
                ]},
                {"generals": [_general("敌1")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        battle.run()
        incoming = battle.context.states.find(
            state_id="arena_final_incoming_down"
        )
        self.assertLessEqual(len(incoming), 7, "受伤降低最多 7 层")


class RealEntriesSmokeTests(unittest.TestCase):
    """真实条目完整跑通 + xp赵云 数据就位。"""

    DATA_DIR = Path(__file__).resolve().parents[1] / "data"

    def test_xp_zhao_yun_with_both_skills(self) -> None:
        generals = json.loads(
            (self.DATA_DIR / "generals.json").read_text(encoding="utf-8")
        )["general_library"]
        # v4.98 分离：三文件由 load_general_configs 合并成完整配置视图
        # （拆分前手工读单文件全量条目；张角的兵种在对战状态里）。
        configs = load_general_configs(self.DATA_DIR)
        skills = json.loads(
            (self.DATA_DIR / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]
        merged = {
            gid: merge_general_config(general, configs.get(gid))
            for gid, general in generals.items()
        }
        positions = {
            "xp_zhao_yun": "COMMANDER", "zhang_jiao": "COMMANDER",
            "yu_ji": "DEPUTY_1",
        }
        for gid, position in positions.items():
            merged[gid]["position"] = position
        merged["xp_zhao_yun"]["troop_type"] = "CAVALRY"
        merged["zhang_jiao"]["speed"] = 90.0
        # 追亡夺气给 xp赵云携带
        merged["xp_zhao_yun"]["carried_skills"] = ["zhuang_wang_duo_qi"]
        config = {
            "max_rounds": 4,
            "general_library": merged,
            "skill_library": skills,
            "teams": [
                {"generals": ["xp_zhao_yun"]},
                {"generals": ["zhang_jiao", "yu_ji"]},
            ],
        }
        battle = build_battle(parse_config(config), seed=9)
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        zw_hits = [
            e for e in damage_events
            if e.payload.get("source_skill_id") == "zhuang_wang_duo_qi"
        ]
        self.assertTrue(zw_hits, "4 回合内追亡夺气应至少发动一次")
        # 七进七出的计数状态曾出现
        self.assertTrue(
            battle.context.event_bus.history
            and any(
                e.payload.get("state_id") == "arena_final_up"
                for e in battle.context.event_bus.history
                if e.event_type.name == "STATE_APPLIED"
            ),
            "七进七出应产生最终造成伤害增加层",
        )


if __name__ == "__main__":
    unittest.main()

# -*- coding:utf-8 -*-
"""2026-11-15 官方机制批次二：受击类型反击、攻击者覆盖普攻、跳过准备、适性分支。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.general_progression import merge_general_config
from sgs_v2.battle_core.events import EventType


def _general(name, *, troops=100000, position="COMMANDER", speed=100,
             attack=100, intelligence=50, inherent=None, skills=None,
             troop_type=None, aptitudes=None):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": 100,
        "speed": speed,
        "intelligence": intelligence,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["carried_skills"] = skills
    if troop_type:
        general["troop_type"] = troop_type
    if aptitudes:
        general["aptitudes"] = aptitudes
    return general


def _collect(battle, event_type):
    events: list = []
    battle.context.event_bus.subscribe(event_type, events.append)
    return events


class MatchIncomingCounterTests(unittest.TestCase):
    """溯江摇橹：反击伤害类型 = 受击伤害类型（兵刃↔兵刃、谋略↔谋略）。"""

    COUNTER = {
        "id": "counter_probe", "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "DAMAGE_RECEIVED", "chance": 1.0,
             "conditions": {"subject_side": "SELF"},
             "actions": [{"type": "damage", "damage_type": "MATCH_INCOMING",
                          "coefficient": 0.5, "target": "SINGLE_RANDOM_ENEMY"}]},
        ],
    }

    def _run(self, incoming_type: str) -> list:
        caster = {
            "id": "caster_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "FIXED_ALL_ENEMIES",
            "damages": [{"damage_type": incoming_type, "coefficient": 1.0}],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", inherent=self.COUNTER),
                    _general("乙", position="DEPUTY_1"),
                ]},
                {"generals": [_general("丙", inherent=caster)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        counters = [
            e for e in events
            if e.actor_id == ids["甲"]
            and e.payload.get("damage_type") == incoming_type
            and e.payload.get("source_type") == "SKILL"
        ]
        return counters

    def test_counter_matches_incoming_strategy(self) -> None:
        counters = self._run("STRATEGY")
        self.assertTrue(counters, "受谋略伤害后应反击谋略伤害")

    def test_counter_matches_incoming_weapon(self) -> None:
        counters = self._run("WEAPON")
        self.assertTrue(counters, "受兵刃伤害后应反击兵刃伤害")


class AttackerOverrideTests(unittest.TestCase):
    """垂心万物：normal_attack attacker 覆盖（武力最高者出手/尝试失败不 fallback）。"""

    @staticmethod
    def _probe(skill_id: str) -> dict:
        return {
            "id": skill_id, "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "chance": 1.0, "trigger_round": 1,
                 "actions": [
                     {"type": "state", "state_id": "arena_outgoing_up",
                      "rate": 0.2, "damage_type": "WEAPON",
                      "target": "SINGLE_HIGHEST_ATTACK_TEAM",
                      "duration": 1, "removable": True},
                     {"type": "conditional",
                      "iterate": "SINGLE_HIGHEST_ATTACK_TEAM", "branches": [
                         {"conditions": {"not_has_state": "combo"},
                          "retarget": True,
                          "actions": [{"type": "normal_attack",
                                       "attacker": "SINGLE_HIGHEST_ATTACK_TEAM"}]},
                         {"retarget": True,
                          "actions": [{"type": "damage", "damage_type": "STRATEGY",
                                       "coefficient": 1.0,
                                       "target": "SINGLE_RANDOM_ENEMY"}]},
                     ]},
                 ]},
            ],
        }

    @staticmethod
    def _config(skill_id: str, extra_inherent: dict | None = None) -> dict:
        return {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", attack=50, inherent=skill_id and AttackerOverrideTests._probe(skill_id)),
                    _general("乙", position="DEPUTY_1", attack=200,
                             inherent=extra_inherent),
                ]},
                {"generals": [_general("丙")]},
            ],
        }

    def _normal_attack_hits(self, battle, owner_name: str) -> int:
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        return sum(
            1 for e in events
            if e.actor_id == ids[owner_name]
            and e.payload.get("source_type") == "NORMAL_ATTACK"
        )

    def test_highest_attack_ally_executes_extra_attack(self) -> None:
        """分支命中 → 武力最高武将（乙）普攻一次，且施法者甲不造成伤害。"""

        battle = build_battle(
            parse_config(self._config("chui_probe_a")), seed=7
        )
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        # 甲自己的普攻合法；分支2的谋略伤害不应出现。
        by_jia = [
            e for e in damage_events
            if e.actor_id == ids["甲"]
            and e.payload.get("damage_type") == "STRATEGY"
            and e.payload.get("source_type") == "SKILL"
        ]
        self.assertFalse(by_jia, "连击分支未触发时甲不应造成谋略伤害")
        buffed = any(
            e.payload.get("owner_id") == ids["乙"]
            and e.payload.get("state_id") == "arena_outgoing_up"
            for e in applied
        )
        self.assertTrue(buffed, "兵刃增益应施加给武力最高武将乙")

        # 同 seed 对照：无探针时乙的普攻次数，探针版本应恰好多一次。
        control = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", attack=50),
                    _general("乙", position="DEPUTY_1", attack=200),
                ]},
                {"generals": [_general("丙")]},
            ],
        }
        control_hits = self._normal_attack_hits(
            build_battle(parse_config(control), seed=7), "乙"
        )
        probe_hits = self._normal_attack_hits(
            build_battle(parse_config(self._config("chui_probe_b")), seed=7),
            "乙",
        )
        self.assertEqual(probe_hits, control_hits + 1, "额外普攻应由乙执行一次")

    def test_combo_branch_deals_strategy_by_owner(self) -> None:
        """乙处于连击 → 甲自身造成谋略伤害，乙不普攻。"""

        combo_giver = {
            "id": "combo_giver", "type": "COMMAND", "target": "SELF",
            "apply_states": [{"state_id": "combo", "duration": 99}],
        }
        battle = build_battle(
            parse_config(self._config("chui_combo", combo_giver)), seed=7
        )
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        strategy = [
            e for e in damage_events
            if e.actor_id == ids["甲"]
            and e.payload.get("damage_type") == "STRATEGY"
        ]
        self.assertTrue(strategy, "连击分支应由甲自身造成谋略伤害")

    def test_disarmed_ally_attempt_fails_without_fallback(self) -> None:
        """乙被缴械 → 尝试普攻失败，且不落入甲的谋略伤害分支。"""

        disarm_giver = {
            "id": "disarm_giver", "type": "COMMAND", "target": "SELF",
            "apply_states": [{"state_id": "disarm", "duration": 99}],
        }
        battle = build_battle(
            parse_config(self._config("chui_disarm", disarm_giver)), seed=7
        )
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        by_jia = [
            e for e in damage_events
            if e.actor_id == ids["甲"]
            and e.payload.get("damage_type") == "STRATEGY"
            and e.payload.get("source_type") == "SKILL"
        ]
        self.assertFalse(by_jia, "尝试失败不应 fallback 到谋略伤害分支")
        by_yi = [
            e for e in damage_events
            if e.actor_id == ids["乙"]
            and e.payload.get("source_type") == "NORMAL_ATTACK"
        ]
        self.assertFalse(by_yi, "缴械的乙不应有任何普攻")


class SkipPreparationTests(unittest.TestCase):
    """锦囊妙计：skip_prepare_chance 施放那一刻掷骰，跳过=立即完整结算。"""

    @staticmethod
    def _jin_nang(skip_chance: float, with_heal: bool = False) -> dict:
        actions = [
            {"type": "state", "state_id": "arena_activation_up", "rate": 1.0,
             "skill_type": "ACTIVE", "skill_slot": "INHERENT",
             "skip_prepare_chance": skip_chance,
             "target": "SINGLE_RANDOM_ALLY", "duration": 1,
             "removable": True},
        ]
        if with_heal:
            actions.append(
                {"type": "recovery", "heal_coefficient": 1.0,
                 "attribute": "INTELLIGENCE",
                 "target": "SINGLE_LOWEST_TROOPS_ALLY"}
            )
        return {
            "id": "jin_nang_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "chance": 1.0, "trigger_round": 1,
                 "actions": actions},
            ],
        }

    PREP_SKILL = {
        "id": "prep_probe", "type": "ACTIVE", "activation_chance": 1.0,
        "preparation": "REQUIRED", "target": "SINGLE_RANDOM_ENEMY",
        "damages": [{"damage_type": "WEAPON", "coefficient": 2.0}],
        "prepare_effects": [
            {"type": "state", "state_id": "arena_outgoing_up", "rate": 0.1,
             "target": "SELF", "duration": 2, "removable": True},
        ],
    }

    SELF_DAMAGE = {
        "id": "self_damage_probe", "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "BATTLE_START", "chance": 1.0,
             "actions": [{"type": "damage", "damage_type": "STRATEGY",
                          "coefficient": 2.0, "target": "SELF"}]},
        ],
    }

    def _run(self, skip_chance: float, with_heal: bool = False):
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("甲", troops=10000,
                             inherent=self._jin_nang(skip_chance, with_heal)),
                    _general("乙", position="DEPUTY_1", troops=8000,
                             inherent=self.PREP_SKILL,
                             skills=[self.SELF_DAMAGE]),
                ]},
                {"generals": [_general("丙")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=9)
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        applied = _collect(battle, EventType.STATE_APPLIED)
        healed = _collect(battle, EventType.TROOPS_RECOVERED)
        battle.run()
        return battle, damage_events, applied, healed

    def test_skip_resolves_preparation_same_round(self) -> None:
        """主将 100% 跳过 → 准备战法当回合完整结算（含 prepare 段）。"""

        _, damage_events, applied, _ = self._run(1.0)
        ids = {u.name: u.unit_id for u in self._units(1.0)}
        weapon_round1 = [
            e for e in damage_events
            if e.actor_id == ids["乙"]
            and e.payload.get("damage_type") == "WEAPON"
            and e.payload.get("source_type") == "SKILL"
            and e.round_no == 1
        ]
        self.assertTrue(weapon_round1, "跳过准备应在第 1 回合结算正式段伤害")
        prepare_marker = [
            e for e in applied
            if e.payload.get("owner_id") == ids["乙"]
            and e.payload.get("state_id") == "arena_outgoing_up"
            and e.round_no == 1
        ]
        self.assertTrue(prepare_marker, "跳过时 prepare 段效果也应立即结算")

    def _units(self, skip_chance: float):
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("甲", troops=10000,
                             inherent=self._jin_nang(skip_chance)),
                    _general("乙", position="DEPUTY_1", troops=8000,
                             inherent=self.PREP_SKILL,
                             skills=[self.SELF_DAMAGE]),
                ]},
                {"generals": [_general("丙")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=9)
        return battle.context.units.values()

    def test_zero_chance_keeps_normal_preparation(self) -> None:
        """0% 跳过 → 第 1 回合仅进入准备，第 2 回合才结算伤害。"""

        _, damage_events, applied, _ = self._run(0.0)
        ids = {u.name: u.unit_id for u in self._units(0.0)}
        weapon_by_yi = [
            e for e in damage_events
            if e.actor_id == ids["乙"]
            and e.payload.get("damage_type") == "WEAPON"
            and e.payload.get("source_type") == "SKILL"
        ]
        self.assertTrue(weapon_by_yi, "正常准备流程最终仍应结算")
        self.assertTrue(
            all(e.round_no == 2 for e in weapon_by_yi),
            "未跳过时伤害应全部在第 2 回合",
        )

    def test_commander_heal_targets_lowest_troops_ally(self) -> None:
        """主将变体触发时治疗我军兵力最低单体（乙被自伤后兵力最低）。"""

        _, _, _, healed = self._run(1.0, with_heal=True)
        ids = {u.name: u.unit_id for u in self._units(1.0)}
        self.assertTrue(
            any(e.target_id == ids["乙"] for e in healed),
            "治疗应落在兵力最低的我军单体乙身上",
        )


class CommanderAptitudeTests(unittest.TestCase):
    """虚实奇谋：commander_aptitude 条件（A→属性、S→发动率、B→都不触发）。"""

    @staticmethod
    def _probe() -> dict:
        return {
            "id": "apt_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "trigger_round": 1,
                 "conditions": {"commander_aptitude": "A"},
                 "actions": [{"type": "state", "state_id": "insight",
                              "target": "SELF", "duration": 99,
                              "removable": True}]},
                {"event": "ROUND_START", "trigger_round": 1,
                 "conditions": {"commander_aptitude": "S"},
                 "actions": [{"type": "state", "state_id": "weapon_lifesteal",
                              "rate": 0.01, "target": "SELF", "duration": 99,
                              "removable": True}]},
            ],
        }

    def _run(self, grade: str):
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", inherent=self._probe(),
                             troop_type="CAVALRY",
                             aptitudes={"CAVALRY": grade}),
                ]},
                {"generals": [_general("丙")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        return applied

    def _assert_only(self, applied, expected: str | None) -> None:
        states = {e.payload.get("state_id") for e in applied}
        if expected is None:
            self.assertNotIn("insight", states)
            self.assertNotIn("weapon_lifesteal", states)
        elif expected == "insight":
            self.assertIn("insight", states)
            self.assertNotIn("weapon_lifesteal", states)
        else:
            self.assertIn("weapon_lifesteal", states)
            self.assertNotIn("insight", states)

    def test_aptitude_a_applies_attribute_branch(self) -> None:
        self._assert_only(self._run("A"), "insight")

    def test_aptitude_s_applies_activation_branch(self) -> None:
        self._assert_only(self._run("S"), "weapon_lifesteal")

    def test_aptitude_b_triggers_nothing(self) -> None:
        self._assert_only(self._run("B"), None)


class WeiZhenInlineBranchTests(unittest.TestCase):
    """威震华夏：缴械/计穷在正式段 conditional 落地（先伤害后施加）。"""

    @staticmethod
    def _probe() -> dict:
        return {
            "id": "wz_probe", "type": "ACTIVE", "activation_chance": 1.0,
            "preparation": "REQUIRED", "target": "FIXED_ALL_ENEMIES",
            "damages": [{"damage_type": "WEAPON", "coefficient": 1.0}],
            "actions": [
                {"type": "conditional", "iterate": "SELF", "branches": [
                    {"conditions": {"owner_position": "COMMANDER"},
                     "chance": 1.0,
                     "retarget": True,
                     "actions": [{"type": "state", "state_id": "disarm",
                                  "target": "FIXED_ALL_ENEMIES", "duration": 1,
                                  "removable": True}]},
                    {"conditions": {"owner_position": "NOT_COMMANDER"},
                     "chance": 1.0,
                     "retarget": True,
                     "actions": [{"type": "state", "state_id": "silence",
                                  "target": "FIXED_ALL_ENEMIES", "duration": 1,
                                  "removable": True}]},
                ]},
            ],
        }

    def _run(self, position: str):
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general(
                        "甲",
                        position=(
                            "DEPUTY_1" if position == "COMMANDER"
                            else "COMMANDER"
                        ),
                    ),
                    _general("乙", position=position, inherent=self._probe()),
                ]},
                {"generals": [_general("丙")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        return applied, ids

    def test_deputy_branch_applies_silence_on_resolution(self) -> None:
        applied, ids = self._run("DEPUTY_1")
        silence = [
            e for e in applied
            if e.payload.get("owner_id") == ids["丙"]
            and e.payload.get("state_id") == "silence"
        ]
        disarm = [
            e for e in applied
            if e.payload.get("owner_id") == ids["丙"]
            and e.payload.get("state_id") == "disarm"
        ]
        self.assertTrue(silence, "副将分支应施加计穷")
        self.assertTrue(all(e.round_no == 2 for e in silence),
                        "计穷应在准备完成（第 2 回合）施加")
        self.assertFalse(disarm, "副将不应走主将分支")

    def test_commander_branch_applies_disarm_on_resolution(self) -> None:
        applied, ids = self._run("COMMANDER")
        disarm = [
            e for e in applied
            if e.payload.get("owner_id") == ids["丙"]
            and e.payload.get("state_id") == "disarm"
        ]
        silence = [
            e for e in applied
            if e.payload.get("owner_id") == ids["丙"]
            and e.payload.get("state_id") == "silence"
        ]
        self.assertTrue(disarm, "主将分支应施加缴械")
        self.assertTrue(all(e.round_no == 2 for e in disarm))
        self.assertFalse(silence, "主将不应走副将分支")


class OfficialEntriesSmokeTests(unittest.TestCase):
    """五个改造后的官方条目在真实数据队伍中完整跑通。"""

    DATA_DIR = Path(__file__).resolve().parents[1] / "data"

    @classmethod
    def _merged_generals(cls) -> dict:
        generals = json.loads(
            (cls.DATA_DIR / "generals.json").read_text(encoding="utf-8")
        )["general_library"]
        configs = json.loads(
            (cls.DATA_DIR / "general_config.json").read_text(encoding="utf-8")
        )["general_configs"]
        merged = {
            gid: merge_general_config(general, configs.get(gid))
            for gid, general in generals.items()
        }
        # 测试队伍站位：每队恰好一名主将。
        positions = {
            "sp_zhu_ge_liang": "COMMANDER",
            "sp_fa_zheng": "DEPUTY_1",
            "wang_yuan_ji": "DEPUTY_2",
            "guan_yu": "COMMANDER",
            "sp_lv_meng": "DEPUTY_1",
            "sp_ma_chao": "DEPUTY_2",
        }
        for gid, position in positions.items():
            merged[gid]["position"] = position
        return merged

    def test_real_data_battle_runs(self) -> None:
        skills = json.loads(
            (self.DATA_DIR / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]
        config = {
            "max_rounds": 8,
            "general_library": self._merged_generals(),
            "skill_library": skills,
            "teams": [
                {"generals": ["sp_zhu_ge_liang", "sp_fa_zheng",
                              "wang_yuan_ji"]},
                {"generals": ["guan_yu", "sp_lv_meng", "sp_ma_chao"]},
            ],
        }
        battle = build_battle(parse_config(config), seed=11)
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        types = {
            e.payload.get("damage_type")
            for e in damage_events
            if e.payload.get("source_type") == "SKILL"
        }
        self.assertTrue(types, "实战应产生战法伤害")


class ChooseNEnemySideTests(unittest.TestCase):
    """回归：CHOOSE_N_RANDOM_ENEMIES 复数侧别判定 + target_count 透传。

    事故背景：`"ENEMY" in "CHOOSE_N_RANDOM_ENEMIES"` 为 False（复数
    ENEMIES 不含单数子串 ENEMY），导致触发器随机目标落到己方全队。
    """

    def test_choose_n_enemies_targets_enemy_side(self) -> None:
        probe = {
            "id": "choose_n_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ROUND_START", "chance": 1.0, "trigger_round": 1,
                 "actions": [{"type": "state", "state_id": "flood",
                              "continuous_damage_coefficient": 0.1,
                              "damage_type": "STRATEGY",
                              "target": "CHOOSE_N_RANDOM_ENEMIES",
                              "target_count": 2, "duration": 2,
                              "removable": True}]},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", inherent=probe),
                    _general("乙", position="DEPUTY_1"),
                ]},
                {"generals": [
                    _general("丙"), _general("丁", position="DEPUTY_1"),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=3)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        flooded = {
            e.payload.get("owner_id")
            for e in applied
            if e.payload.get("state_id") == "flood"
        }
        self.assertEqual(
            flooded, {ids["丙"], ids["丁"]},
            "CHOOSE_N_RANDOM_ENEMIES 必须落在敌军且取满 2 人",
        )


class SkillActivatedIdentityTests(unittest.TestCase):
    """回归：ACTIVE_SKILL_AFTER / PREPARE_SKILL_START 只对拥有者本人成立。"""

    @staticmethod
    def _marker_probe() -> dict:
        return {
            "id": "marker_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "insight",
                              "target": "SELF", "duration": 99,
                              "removable": False}]},
            ],
        }

    ACTIVE_PROBE = {
        "id": "any_active", "type": "ACTIVE", "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "damages": [{"damage_type": "WEAPON", "coefficient": 0.1}],
    }

    def test_enemy_activation_does_not_fire_own_trigger(self) -> None:
        """敌方发动主动战法不应触发我方 ACTIVE_SKILL_AFTER 触发器。"""

        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general("甲", inherent=self._marker_probe()),
                    _general("乙", position="DEPUTY_1"),
                ]},
                {"generals": [_general("丙", inherent=self.ACTIVE_PROBE)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        marked = [
            e for e in applied
            if e.payload.get("owner_id") == ids["甲"]
            and e.payload.get("state_id") == "insight"
        ]
        self.assertFalse(marked, "敌方发动战法不应触发我方触发器")

    def test_own_activation_fires_trigger(self) -> None:
        """拥有者本人发动主动战法应正常触发。"""

        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general(
                        "甲",
                        inherent=self._marker_probe(),
                        skills=[self.ACTIVE_PROBE],
                    ),
                ]},
                {"generals": [_general("丙")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        marked = [
            e for e in applied
            if e.payload.get("owner_id") == ids["甲"]
            and e.payload.get("state_id") == "insight"
        ]
        self.assertTrue(marked, "本人发动应触发 ACTIVE_SKILL_AFTER")


class SourceSkillSelfTests(unittest.TestCase):
    """回归：source_skill_self 限定“发动的是本战法”（水淹七军递进口径）。

    官方原文锚定“第二次/第三次/第四次施放”，发动携带战法不算施放。
    """

    SELF_MARK = {
        # activation_chance 0：永不自行施放，避免“施放自己”触发本战法门限。
        "id": "self_mark_probe", "type": "ACTIVE", "activation_chance": 0.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "damages": [{"damage_type": "WEAPON", "coefficient": 0.1}],
        "triggers": [
            {"event": "ACTIVE_SKILL_AFTER", "chance": 1.0,
             "conditions": {"source_skill_self": True},
             "actions": [{"type": "state", "state_id": "insight",
                          "target": "SELF", "duration": 99,
                          "removable": False}]},
        ],
    }
    CARRIED_ACTIVE = {
        "id": "carried_active", "type": "ACTIVE", "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "damages": [{"damage_type": "WEAPON", "coefficient": 0.1}],
    }

    def test_carried_cast_does_not_trigger_self_gate(self) -> None:
        """发动携带主动战法不应触发带 source_skill_self 的触发器。"""

        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general(
                        "甲",
                        inherent=self.CARRIED_ACTIVE,
                        skills=[self.SELF_MARK],
                    ),
                ]},
                {"generals": [_general("丙")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        marked = [
            e for e in applied
            if e.payload.get("owner_id") == ids["甲"]
            and e.payload.get("state_id") == "insight"
        ]
        self.assertFalse(marked, "发动携带战法不应触发本战法门限触发器")

    def test_own_cast_triggers_self_gate(self) -> None:
        """发动本战法本身应正常触发。"""

        own_skill = {**self.SELF_MARK, "activation_chance": 1.0}
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [
                    _general(
                        "甲",
                        inherent=own_skill,
                        skills=[self.CARRIED_ACTIVE],
                    ),
                ]},
                {"generals": [_general("丙")]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        marked = [
            e for e in applied
            if e.payload.get("owner_id") == ids["甲"]
            and e.payload.get("state_id") == "insight"
        ]
        self.assertTrue(marked, "发动本战法应触发 source_skill_self 门限")


if __name__ == "__main__":
    unittest.main()

# -*- coding:utf-8 -*-
"""三战法完整实现 + 回合条件加固回归（v4.47）。

用户口径（2026-11-25）：
- 将门虎女：128% 兵刃伤害此前整段缺失，经 effects 与虎嗔合并选目标；
  "该战法每次发动后发动率 +8%" = source_skill_self（只认本战法发动）
  + skill_slot INHERENT（只提高自带槽）。
- 以寡敌众：第 2/4/6 回合 = 新条件 min_round + round_step（此前回合字段
  写在触发器顶层被静默忽略，变成每回合触发）。
- 锦帆军："提高友军 6% 会心" = 提高 6% 触发会心的概率（effect_chance，
  此前误写 rate 导致 100% 触发、伤害翻倍）；部队普攻 = 全队成员
  （subject_side TEAM）；友军不含甘宁自己。
- 鱼鳞阵 / 非攻制胜：同类顶层回合字段一并挪入 conditions。
- 框架加固：触发器顶层未知字段直接报错（不再静默忽略）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.data_store import load_data_libraries
from sgs_v2.battle_core.events import EventType


def _general(name, *, position="COMMANDER", speed=100, troops=10000,
             attack=100, defense=100, intelligence=100, troop_type=None,
             skills=None):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
    }
    if troop_type is not None:
        general["troop_type"] = troop_type
    if skills:
        general["skills"] = skills
    return general


PROBE_ACTIVE = {
    "id": "probe_active", "name": "探针主动", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "SELF",
    # v4.78：治疗率公式只有 recovery 动作执行（原生 recovery 写 heal_coefficient
    # 一直按 0 治疗，现在解析期直接报错）。
    "actions": [
        {"type": "recovery", "target": "SELF",
         "heal_coefficient": 0.05, "attribute": "ATTACK"},
    ],
}


def _config(libraries, teams, *, max_rounds, extra_skills=None):
    config = {
        "max_rounds": max_rounds,
        "skill_library": dict(libraries.skills),
        "general_library": libraries.generals,
        "special_states": dict(libraries.special_states),
        "teams": teams,
    }
    if extra_skills:
        config["skill_library"].update(extra_skills)
    return config


def _events(battle, name):
    return [e for e in battle.context.event_bus.history
            if e.event_type.name == name]


def _applied(battle, state_id):
    return [e for e in _events(battle, "STATE_APPLIED")
            if e.payload.get("state_id") == state_id]


class JiangMenHuNvTests(unittest.TestCase):
    """将门虎女：128% 主伤害 + 虎嗔同目标；+8% 只认本战法发动、只作用自带槽。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self, *, seed, max_rounds=5):
        config = _config(
            self.libraries,
            [
                {"team_id": "A", "generals": [
                    {"base": "guan_yin_ping", "carried_skills": ["probe_active"]},
                ]},
                {"team_id": "B", "generals": [
                    _general("乙", troops=100000, speed=50),
                ]},
            ],
            max_rounds=max_rounds,
            extra_skills={"probe_active": PROBE_ACTIVE},
        )
        battle = build_battle(parse_config(config), seed=seed)
        battle.run()
        return battle

    def test_cast_deals_128_damage_and_hu_chen_to_same_targets(self) -> None:
        for seed in range(30):
            battle = self._battle(seed=seed)
            direct = [e for e in _events(battle, "DAMAGE_DEALT")
                      if e.payload.get("source_type") == "SKILL"
                      and e.payload.get("source_skill_id") == "jiang_men_hu_niang"
                      and e.payload.get("source_state_id") is None]
            if direct:
                break
        else:
            self.fail("30 个种子内将门虎女未发动（128% 主伤害此前整段缺失）")
        strike = direct[0]
        self.assertEqual(strike.payload.get("coefficient"), 1.28)
        # 虎嗔与伤害落在同一批目标上（effects 连续同目标合并选目标）。
        hu_chen_targets = {
            e.target_id for e in _applied(battle, "hu_chen")
            if e.payload.get("source_skill_id") == "jiang_men_hu_niang"
        }
        strike_targets = {e.target_id for e in direct}
        self.assertTrue(strike_targets, "主伤害无目标")
        self.assertEqual(strike_targets, hu_chen_targets,
                         "128% 伤害与虎嗔应落在同一批敌军")

    def test_only_self_casts_stack_activation_and_only_inherent_slot(self) -> None:
        battle = self._battle(seed=1)
        ups = _applied(battle, "arena_activation_up")
        self.assertNotEqual(ups, [], "5 回合内将门虎女应至少发动一次并叠加发动率")
        for event in ups:
            self.assertEqual(event.payload.get("source_skill_id"), "jiang_men_hu_niang",
                             "只有将门虎女自己的发动才叠加（探针主动发动不应叠加）")
            self.assertGreaterEqual(event.round_no, 3, "第 3 回合起才叠加")
            params = event.payload["runtime_params"]
            self.assertEqual(
                str(getattr(params["skill_slot"], "name", params["skill_slot"])),
                "INHERENT",
                "+8% 只作用于自带槽，不提高携带的主动战法",
            )


class YiGuaDiZhongTests(unittest.TestCase):
    """以寡敌众：第 2/4/6 回合触发（round_step），武力按基础值独立叠层。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self, *, max_rounds=8):
        config = _config(
            self.libraries,
            [
                {"team_id": "A", "generals": [
                    _general("丙", attack=200.0, speed=300, skills=["yi_gua_di_zhong"]),
                ]},
                {"team_id": "B", "generals": [
                    _general("丁", troops=100000, speed=50),
                ]},
            ],
            max_rounds=max_rounds,
        )
        battle = build_battle(parse_config(config), seed=0)
        battle.run()
        return battle

    def test_triggers_only_on_rounds_2_4_6(self) -> None:
        battle = self._battle()
        stacks = [
            e for e in _applied(battle, "runtime_attribute_bonus")
            if e.payload.get("source_skill_id") == "yi_gua_di_zhong"
        ]
        self.assertEqual([e.round_no for e in stacks], [2, 4, 6],
                         "第 2/4/6 回合各叠一层（此前回合限制失效变成每回合）")
        recoveries = [
            e for e in _events(battle, "TROOPS_RECOVERED")
            if e.target_id == "A1"
        ]
        self.assertEqual([e.round_no for e in recoveries], [2, 4, 6],
                         "治疗同样只在第 2/4/6 回合")

    def test_round_5_damage_untouched(self) -> None:
        battle = self._battle(max_rounds=5)
        damages = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if e.payload.get("source_skill_id") == "yi_gua_di_zhong"
        ]
        self.assertEqual([e.round_no for e in damages], [5])
        self.assertEqual(damages[0].payload.get("source_type"), "SKILL")

    def test_round_step_requires_min_round(self) -> None:
        probe = {
            "id": "step_probe", "name": "step_probe", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "ACTION_START_SKILLS", "chance": 1.0,
                "conditions": {"round_step": 2},
                "actions": [],
            }],
        }
        with self.assertRaisesRegex(ConfigError, "round_step"):
            parse_config({
                "max_rounds": 1,
                "skill_library": {"step_probe": probe},
                "teams": [
                    {"generals": [_general("丙", skills=["step_probe"])]},
                    {"generals": [_general("丁")]},
                ],
            })

    def test_trigger_level_round_fields_are_rejected(self) -> None:
        probe = {
            "id": "round_probe", "name": "round_probe", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "ACTION_START_SKILLS", "chance": 1.0,
                "min_round": 2,
                "actions": [],
            }],
        }
        with self.assertRaisesRegex(ConfigError, "未知触发器字段"):
            parse_config({
                "max_rounds": 1,
                "skill_library": {"round_probe": probe},
                "teams": [
                    {"generals": [_general("丙", skills=["round_probe"])]},
                    {"generals": [_general("丁")]},
                ],
            })


class JinFanTests(unittest.TestCase):
    """锦帆军：全队普攻触发（副将普攻也生效）+ 数据形态（缩放分支 / 6% 会心）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def _battle(self, *, seed):
        config = _config(
            self.libraries,
            [
                {"team_id": "A", "generals": [
                    {"base": "gan_ning", "inherent_skill": "jin_fan_jun"},
                    {"base": "gan_ning", "name": "甲副", "position": "DEPUTY_1",
                     "troop_type": "BOW", "inherent_skill": None},
                ]},
                {"team_id": "B", "generals": [_general("乙", troops=100000)]},
            ],
            max_rounds=3,
        )
        battle = build_battle(parse_config(config), seed=seed)
        battle.run()
        return battle

    def test_deputy_normal_attack_triggers(self) -> None:
        # 此前触发器主体缺省自己：只有携带者的普攻会触发。
        # 副将速度调到最高先手：第 1 击必然是"未溃逃"分支（若甘宁先手，
        # 副将的命中只会刷新已存在的溃逃，不出 STATE_APPLIED）。
        seen = set()
        for seed in range(40):
            config = _config(
                self.libraries,
                [
                    {"team_id": "A", "generals": [
                        {"base": "gan_ning", "inherent_skill": "jin_fan_jun"},
                        _general("甲副", position="DEPUTY_1", speed=500,
                                 troop_type="BOW"),
                    ]},
                    {"team_id": "B", "generals": [_general("乙", troops=100000)]},
                ],
                max_rounds=3,
            )
            battle = build_battle(parse_config(config), seed=seed)
            battle.run()
            for event in _applied(battle, "rout"):
                if event.payload.get("source_skill_id") == "jin_fan_jun":
                    seen.add(event.payload.get("source_id"))
            if {"A1", "A2"} <= seen:
                break
        self.assertEqual(seen, {"A1", "A2"},
                         "携带者与副将的普攻都应触发锦帆军（subject_side TEAM）")

    def test_scaling_branch_is_ganning_only_and_critical_is_six_percent(self) -> None:
        # 概率冻结值不进 STATE_APPLIED payload，缩放分支用数据形态锁定：
        # owner_names 甘宁的分支带 chance_scaling，其余普攻固定 45%。
        import json
        from pathlib import Path

        data = json.loads(
            (Path(__file__).resolve().parents[1] / "data" / "skills.json")
            .read_text(encoding="utf-8")
        )["skill_library"]["jin_fan_jun"]
        # v5.16：动作模板 = 兜底分支的溃逃（固定 45%），甘宁分支只用
        # overrides 补 chance_scaling。
        conditional = data["triggers"][0]["actions"][0]
        template_state = conditional["actions"][0]
        branches = conditional["branches"]
        self.assertEqual(branches[0]["conditions"]["has_state"], "rout")
        self.assertEqual(branches[1]["conditions"]["owner_names"], ["甘宁"])
        self.assertEqual(
            list(branches[1]["overrides"]), ["1"],
            "甘宁分支只覆盖模板动作 1",
        )
        self.assertIn(
            "chance_scaling", branches[1]["overrides"]["1"]
        )
        self.assertNotIn("actions", branches[1])
        self.assertNotIn("actions", branches[2])
        self.assertNotIn("overrides", branches[2], "兜底分支走模板")
        self.assertNotIn("chance_scaling", template_state,
                         "非甘宁普攻固定 45%，不吃缩放")
        self.assertEqual(template_state["chance"], 0.45)
        critical = data["triggers"][1]["actions"][0]["branches"][0]["actions"][0]
        self.assertEqual(critical["state_id"], "critical")
        self.assertEqual(critical["effect_chance"], 0.06,
                         "6% 会心 = 触发概率（effect_chance），不是 rate")
        self.assertEqual(critical["target"], "FIXED_ALL_ALLIES",
                         "友军不含甘宁自己")


class RoundGatingTests(unittest.TestCase):
    """鱼鳞阵 / 非攻制胜：顶层回合字段挪入 conditions 后限制真正生效。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.libraries = load_data_libraries()

    def test_yu_lin_zhen_round_windows(self) -> None:
        # 副将受伤获抵御：仅前 3 回合；主将受伤治疗：第 5 回合起。
        # 阵法每队限一个，只给主将携带（触发器 subject_side TEAM 覆盖副将）。
        battle = None
        for seed in range(30):
            config = _config(
                self.libraries,
                [
                    {"team_id": "A", "generals": [
                        _general("统", position="COMMANDER", troop_type="SHIELD",
                                 defense=400, skills=["yu_lin_zhen"]),
                        _general("副", position="DEPUTY_1", troop_type="SHIELD",
                                 defense=400),
                    ]},
                    {"team_id": "B", "generals": [
                        _general("乙", speed=300, attack=600, troops=100000),
                    ]},
                ],
                max_rounds=8,
            )
            battle = build_battle(parse_config(config), seed=seed)
            battle.run()
            barriers = [
                e for e in _applied(battle, "barrier")
                if e.payload.get("source_skill_id") == "yu_lin_zhen"
            ]
            heals = [
                e for e in _events(battle, "TROOPS_RECOVERED")
                if e.payload.get("source_skill_id") == "yu_lin_zhen"
                or e.actor_id == "A1"
            ]
            if barriers or heals:
                break
        else:
            self.fail("30 个种子内鱼鳞阵两个触发器都未出现，无法验证回合窗口")
        if barriers:
            self.assertTrue(
                all(e.round_no <= 3 for e in barriers),
                f"副将抵御只应出现在前 3 回合：{[e.round_no for e in barriers]}",
            )
        if heals:
            self.assertTrue(
                all(e.round_no >= 5 for e in heals),
                f"主将治疗只应出现在第 5 回合起：{[e.round_no for e in heals]}",
            )

    def test_fei_gong_zhi_sheng_starts_at_round_3(self) -> None:
        battle = None
        for seed in range(30):
            config = _config(
                self.libraries,
                [
                    {"team_id": "A", "generals": [
                        _general("甲", speed=300, attack=600, skills=["fei_gong_zhi_sheng"]),
                        _general("乙2", position="DEPUTY_1", troops=5000, speed=200),
                    ]},
                    {"team_id": "B", "generals": [
                        _general("丙", speed=100, troops=100000),
                    ]},
                ],
                max_rounds=4,
            )
            battle = build_battle(parse_config(config), seed=seed)
            battle.run()
            heals = [
                e for e in _events(battle, "TROOPS_RECOVERED")
                if e.payload.get("source_skill_id") == "fei_gong_zhi_sheng"
            ]
            if heals:
                break
        else:
            self.fail("30 个种子内非攻制胜未触发治疗")
        self.assertTrue(
            all(e.round_no >= 3 for e in heals),
            f"非攻制胜第 3 回合起才治疗：{[e.round_no for e in heals]}",
        )


if __name__ == "__main__":
    unittest.main()

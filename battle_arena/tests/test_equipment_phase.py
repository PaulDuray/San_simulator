# -*- coding:utf-8 -*-
"""装备阶段测试（v5.35 任务包 P1）。

用户裁决（2026-12-26）：
- 装备的六维白值加成（非装备特技）在战前准备阶段作为状态施加给持有
  武将：属性行 ``X 因为 装备名 的作用，武力 +10（240.0 → 250.0）``；
- 随后出获得行 ``X 获得 装备名 的【特技名】``（每个特技一行，含战斗中
  才触发的特技）；
- 装备特技再发动：发动行 ``X 发动特技【特技名】，效果1；效果2``——同一
  次发动的全部效果并入同一行，用「；」连接，作用于自己的省略名字；
- 战前顺序：被动 → 装备特技 → 缘分 → 阵法 → 兵种 → 指挥；
- 装备属性状态不可驱散、破坏生效时与装备特技一起封印、解除后恢复；
- 16 条静态属性特技（equipment_skills.json 里 effect.kind == "attribute"
  的全部）补引擎定义（data/equipment_skill_defs_batch6.json），不再折进
  面板属性。

无装备对战输出逐字节不变由主会话基线核对（另见 NoEquipmentParityTests）。
"""

from __future__ import annotations

import copy
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import scaling  # noqa: E402
from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from battle_arena.equipment import load_skill_defs, load_skills  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.report_simple import render_report_simple  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402

DEFS = load_skill_defs()
META = load_skills()

# 16 条静态属性特技（以 grep effect.kind == "attribute" 为准）：
# id → (名, 属性键 → 数值)
STATIC_ATTRIBUTE_SKILLS = {
    "eq_man_li": ("蛮力", {"attack": 8}),
    "eq_shi_fu": ("石肤", {"defense": 8}),
    "eq_you_ying": ("幽影", {"speed": 8}),
    "eq_fu_zhou": ("符咒", {"intelligence": 8}),
    "eq_ping_heng": ("平衡", {"attack": 3, "intelligence": 3, "defense": 3, "speed": 3}),
    "eq_chen_zhong": ("沉重", {"defense": 15, "speed": -5}),
    "eq_xun_ji": ("迅疾", {"speed": 8}),
    "eq_xue_shi": ("学识", {"politics": 8}),
    "eq_xing_yun": ("幸运", {"charisma": 8}),
    "eq_li_zhua": ("利爪", {"attack": 5}),
    "eq_wu_wei": ("无畏", {"defense": 5}),
    "eq_qing_ying": ("轻盈", {"speed": 5}),
    "eq_ming_lang": ("明朗", {"intelligence": 5}),
    "eq_xiong_zi": ("雄姿", {"intelligence": 8}),
    "eq_jue_jiang": ("倔强", {"defense": 8}),
    "eq_si_feng": ("嘶风", {"attack": 8}),
}

_ATTRIBUTE_LABELS = {
    "attack": "武力",
    "defense": "统率",
    "speed": "速度",
    "intelligence": "智力",
    "charisma": "魅力",
    "politics": "政治",
}


def _fmt(value: float) -> str:
    """战报属性变化文本里的数值写法（两位以内，如 240.0 / 137.5）。"""

    text = f"{float(value):.1f}"
    return text


def _attribute_action(attribute: str, amount: float) -> dict:
    return {
        "type": "attribute",
        "target": "SELF",
        "attribute": attribute,
        "mode": "flat",
        "amount": amount,
        "duration": 99,
        "removable": False,
    }


def _assault_def(name: str = "普通突击") -> dict:
    return {
        "name": name,
        "type": "ASSAULT",
        "activation_chance": 0.5,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": "WEAPON", "coefficient": 1.2},
    }


def _battle_time_def(name: str, attribute: str = "attack", amount: int = 25) -> dict:
    """战斗中触发的装备特技：第 2 回合起每次行动给自己 +amount 属性。"""

    return {
        "name": name,
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "conditions": {"min_round": 2},
                "actions": [_attribute_action(attribute, amount)],
            }
        ],
    }


def _pre_battle_def(name: str, attribute: str, amount: float) -> dict:
    """战前发动的装备特技（PRE_BATTLE_SKILL 触发 + attribute 动作）。"""

    return {
        "name": name,
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [_attribute_action(attribute, amount)],
            }
        ],
    }


def _general(
    name,
    *,
    speed=130,
    position="COMMANDER",
    troop_type="CAVALRY",
    equipment_skills=None,
    equipment_loadout=None,
    inherent_skill="bl_active",
    carried_skills=None,
):
    general = {
        "name": name,
        "position": position,
        "troops": 4000,
        "attack": 240,
        "defense": 160,
        "speed": speed,
        "intelligence": 100,
        "level": 50,
        "troop_type": troop_type,
        "inherent_skill": inherent_skill,
        "carried_skills": list(carried_skills or []),
    }
    if equipment_skills is not None:
        general["equipment_skills"] = list(equipment_skills)
    if equipment_loadout is not None:
        general["equipment_loadout"] = copy.deepcopy(equipment_loadout)
    return general


_STANDARD_LOADOUT = [
    {
        "item_id": "e000001",
        "item_name": "雕金剑",
        "attributes": {"attack": 10.0},
        "skills": ["eq_man_li"],
    },
    {
        "item_id": "e000002",
        "item_name": "赤兔",
        "attributes": {"speed": 7.5},
        "skills": ["eq_ji_chi"],
    },
]


def _skill_library(extra=None):
    library = {"bl_active": _assault_def()}
    library["eq_man_li"] = _pre_battle_def("蛮力", "attack", 8)
    library["eq_ji_chi"] = _pre_battle_def("疾驰", "speed", 25)
    if extra:
        library.update(extra)
    return library


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _snapshot_per_round(battle, unit, engine_attribute):
    """订阅 UNIT_ACTION_ENDED，按行动结束顺序快照单位实时属性。"""

    values: list[float] = []

    def on_action_ended(event):
        if event.actor_id == unit.unit_id:
            values.append(
                scaling.unit_attribute_value(battle.context, unit, engine_attribute)
            )

    battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, on_action_ended)
    battle.run()
    return values


class ThreeSentenceWordingTests(unittest.TestCase):
    """契约 C9 三句文案逐字断言（属性行 / 获得行 / 发动行）。"""

    def _battle(self):
        config = {
            "battle_id": "equipment-phase-wording",
            "max_rounds": 2,
            "skill_library": _skill_library(),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=["eq_man_li", "eq_ji_chi"],
                            equipment_loadout=_STANDARD_LOADOUT,
                        )
                    ],
                },
                {"team_id": "B", "generals": [_general("乙", speed=120)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        battle.run()
        return battle

    def test_attribute_line_verbatim(self) -> None:
        battle = self._battle()
        report = render_report(battle.context, battle.scheduler.records)
        # 属性行：{武将} 因为 {装备名} 的作用，{属性变化文本}（面板白值起算）。
        self.assertIn("甲 因为 雕金剑 的作用，武力 +10（240.0 → 250.0）", report)
        self.assertIn("甲 因为 赤兔 的作用，速度 +7.5（130.0 → 137.5）", report)
        # 装备属性状态不再出标准「获得状态【属性修饰】」行。
        self.assertNotIn("获得状态【属性修饰】", report)

    def test_gain_line_verbatim(self) -> None:
        battle = self._battle()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("甲 获得 雕金剑 的【蛮力】", report)
        self.assertIn("甲 获得 赤兔 的【疾驰】", report)

    def test_cast_line_merged_with_attribute_clause(self) -> None:
        battle = self._battle()
        report = render_report(battle.context, battle.scheduler.records)
        # 发动行：效果并入同一行（作用于自己省略名字）。
        self.assertIn("甲 发动特技【蛮力】，武力 +8（250.0 → 258.0）", report)
        self.assertIn("甲 发动特技【疾驰】，速度 +25（137.5 → 162.5）", report)
        # 旧句式不再出现（装备槽）。
        self.assertNotIn("发动了【蛮力】", report)
        self.assertNotIn("发动了【疾驰】", report)

    def test_simple_report_recognizes_new_head(self) -> None:
        battle = self._battle()
        simple = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("甲 因为 雕金剑 的作用，武力 +10（240.0 → 250.0）", simple)
        self.assertIn("甲 获得 雕金剑 的【蛮力】", simple)
        self.assertIn("甲 发动特技【蛮力】", simple)
        self.assertIn("甲 的武力提升8点", simple)

    def test_politics_charisma_item_state_lifecycle(self) -> None:
        # v5.35 返工：装备政治 / 魅力白值照常创建属性状态实例（与四维一致，
        # 读取走 panel_attributes 拉取口径）——快照表基值不被改写。
        loadout = [
            {
                "item_id": "e000007",
                "item_name": "传国玉玺",
                "attributes": {"politics": 8.0, "charisma": 6.0},
                "skills": [],
            }
        ]
        config = {
            "battle_id": "equipment-phase-politics",
            "max_rounds": 2,
            "skill_library": _skill_library(),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=[],
                            equipment_loadout=loadout,
                        )
                    ],
                },
                {"team_id": "B", "generals": [_general("乙", speed=120)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        first_values: dict[str, float] = {}

        def on_action_ended(event):
            if first_values or event.actor_id != holder.unit_id:
                return
            first_values["politics"] = scaling.unit_attribute_value(
                battle.context, holder, "POLITICS"
            )
            first_values["charisma"] = scaling.unit_attribute_value(
                battle.context, holder, "CHARISMA"
            )

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, on_action_ended
        )
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("甲 因为 传国玉玺 的作用，政治 +8（0.0 → 8.0）", report)
        self.assertIn("甲 因为 传国玉玺 的作用，魅力 +6（0.0 → 6.0）", report)
        self.assertEqual(first_values.get("politics"), 8.0)
        self.assertEqual(first_values.get("charisma"), 6.0)
        # 快照表基值不被改写（拉取口径：基值 + 生效中的状态合计）。
        stats = (battle.context.metadata or {}).get("arena_unit_stats") or {}
        entry = stats.get(holder.unit_id) or {}
        self.assertEqual(entry.get("politics"), 0.0)
        self.assertEqual(entry.get("charisma"), 0.0)

    def test_item_without_attributes_has_no_attribute_line(self) -> None:
        loadout = [
            {
                "item_id": "e000003",
                "item_name": "无属性玉佩",
                "attributes": {},
                "skills": ["eq_man_li"],
            }
        ]
        config = {
            "battle_id": "equipment-phase-no-attrs",
            "max_rounds": 2,
            "skill_library": _skill_library(),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=["eq_man_li"],
                            equipment_loadout=loadout,
                        )
                    ],
                },
                {"team_id": "B", "generals": [_general("乙", speed=120)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertNotIn("因为", report)
        self.assertIn("甲 获得 无属性玉佩 的【蛮力】", report)


class PhaseOrderTests(unittest.TestCase):
    """战前顺序：被动 → 装备特技（属性行 → 获得行 → 发动行）→ 缘分 →
    阵法 → 兵种 → 指挥。"""

    def test_pre_battle_line_order(self) -> None:
        passive_skill = {
            "id": "bl_xian_ji",
            "name": "先机",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [_attribute_action("defense", 1)],
                }
            ],
        }
        formation_skill = {
            "id": "bl_zhen_fa",
            "name": "测试阵法",
            "type": "FORMATION",
            "applicable_troop_types": ["CAVALRY"],
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "barrier",
                            "target": "FIXED_ALL_TEAM",
                            "duration": 99,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        troop_skill = {
            "id": "bl_bing_zhong",
            "name": "测试兵种",
            "type": "TROOP",
            "required_troop_type": "CAVALRY",
            "special_troop_id": "TEST_CAVALRY_PHASE",
            "apply_states": [
                {"state_id": "arena_incoming_down", "rate": 0.2, "damage_type": "WEAPON"}
            ],
        }
        command_skill = {
            "id": "bl_zhi_hui",
            "name": "决战指挥",
            "type": "COMMAND",
            "target": "SELF",
            "apply_states": [
                {"state_id": "insight", "duration": 99, "removable": False}
            ],
        }
        config = {
            "battle_id": "equipment-phase-order",
            "max_rounds": 2,
            "skill_library": _skill_library(
                {
                    "bl_xian_ji": passive_skill,
                    "bl_zhen_fa": formation_skill,
                    "bl_bing_zhong": troop_skill,
                    "bl_zhi_hui": command_skill,
                }
            ),
            "bonds": [
                {
                    "id": "order_bond",
                    "members": ["甲"],
                    "attack": 0.0,
                    "apply_states": [
                        {
                            "state_id": "first_strike",
                            "target": "SELF",
                            "expires_round": 3,
                            "removable": False,
                        }
                    ],
                }
            ],
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            inherent_skill="bl_xian_ji",
                            equipment_skills=["eq_man_li"],
                            equipment_loadout=[_STANDARD_LOADOUT[0]],
                            carried_skills=["bl_bing_zhong"],
                        ),
                        _general(
                            "丙",
                            speed=110,
                            position="DEPUTY_1",
                            inherent_skill="bl_zhen_fa",
                        ),
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general(
                            "乙",
                            speed=120,
                            troop_type="SHIELD",
                            inherent_skill="bl_zhi_hui",
                        )
                    ],
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        markers = [
            "甲 发动了【先机】",  # 被动
            "甲 因为 雕金剑 的作用",  # 装备属性
            "甲 获得 雕金剑 的【蛮力】",  # 获得特技
            "甲 发动特技【蛮力】",  # 装备特技战前发动
            "获得状态【先攻】",  # 缘分状态（此前排在指挥之后）
            "发动了【测试阵法】",  # 阵法
            "【测试兵种】的作用",  # 兵种
            "发动了【决战指挥】",  # 指挥
        ]
        positions = []
        for marker in markers:
            self.assertIn(marker, report, f"战报缺少标记行：{marker}")
            positions.append(report.index(marker))
        self.assertEqual(
            positions,
            sorted(positions),
            f"战前阶段顺序错误：\n{report.splitlines()[0:40]}",
        )
        # 装备属性行与装备特技发动行都在所有被动行之后。
        self.assertGreater(
            report.index("甲 因为 雕金剑 的作用"),
            report.index("甲 发动了【先机】"),
        )


class LoadoutStackingTests(unittest.TestCase):
    """一件装备两个特技 / 两件装备叠加。"""

    def test_one_item_two_skills_gain_lines(self) -> None:
        loadout = [
            {
                "item_id": "e000004",
                "item_name": "双特技宝剑",
                "attributes": {"attack": 10.0, "speed": 5.0},
                "skills": ["eq_man_li", "eq_ji_chi"],
            }
        ]
        config = {
            "battle_id": "equipment-phase-two-skills",
            "max_rounds": 2,
            "skill_library": _skill_library(),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=["eq_man_li", "eq_ji_chi"],
                            equipment_loadout=loadout,
                        )
                    ],
                },
                {"team_id": "B", "generals": [_general("乙", speed=120)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("甲 因为 双特技宝剑 的作用，武力 +10（240.0 → 250.0）", report)
        self.assertIn("甲 因为 双特技宝剑 的作用，速度 +5（130.0 → 135.0）", report)
        self.assertIn("甲 获得 双特技宝剑 的【蛮力】", report)
        self.assertIn("甲 获得 双特技宝剑 的【疾驰】", report)

    def test_two_items_attack_bonuses_stack(self) -> None:
        loadout = [
            {
                "item_id": "e000001",
                "item_name": "雕金剑",
                "attributes": {"attack": 10.0},
                "skills": ["eq_man_li"],
            },
            {
                "item_id": "e000005",
                "item_name": "青釭剑",
                "attributes": {"attack": 5.0},
                "skills": ["eq_man_li"],
            },
        ]
        config = {
            "battle_id": "equipment-phase-stack",
            "max_rounds": 2,
            "skill_library": _skill_library(),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=["eq_man_li", "eq_man_li"],
                            equipment_loadout=loadout,
                        )
                    ],
                },
                {"team_id": "B", "generals": [_general("乙", speed=120)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder, "ATTACK")
        # 白值 240 + 雕金剑 10 + 青釭剑 5 + 蛮力 8：两件装备的属性状态叠加；
        # 同名特技的属性状态按「同种覆盖刷新」（v4.62 口径，与 v5.34 一致）
        # 不二次叠加，故总值 263。
        self.assertEqual(len(values), 2)
        for value in values:
            self.assertAlmostEqual(value, 263.0, delta=1e-6)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("甲 因为 雕金剑 的作用，武力 +10（240.0 → 250.0）", report)
        self.assertIn("甲 因为 青釭剑 的作用，武力 +5（250.0 → 255.0）", report)
        self.assertIn("甲 获得 雕金剑 的【蛮力】", report)
        self.assertIn("甲 获得 青釭剑 的【蛮力】", report)
        # 同名特技两件各派发一次：发动头按（武将, 战法, 回合）去重只出一行；
        # 第二次是同种覆盖刷新（无净变化），不出子句。
        self.assertIn("甲 发动特技【蛮力】，武力 +8（255.0 → 263.0）", report)


class SabotageAndDispelTests(unittest.TestCase):
    """破坏封印装备属性状态 / 解除恢复；驱散无效。"""

    @staticmethod
    def _sabotage_config():
        sabotage_skill = {
            "id": "bl_sabotage",
            "name": "破坏打击",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "conditions": {"min_round": 1, "max_round": 1},
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "equipment_disable",
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 1,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        return {
            "battle_id": "equipment-phase-sabotage",
            "max_rounds": 3,
            "skill_library": _skill_library({"bl_sabotage": sabotage_skill}),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=["eq_man_li"],
                            equipment_loadout=[_STANDARD_LOADOUT[0]],
                        )
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general("乙", speed=200, troop_type="SHIELD", inherent_skill="bl_sabotage")
                    ],
                },
            ],
        }

    def test_sabotage_pauses_item_attribute_state_then_restores(self) -> None:
        battle = build_battle(parse_config(self._sabotage_config()), seed=4242)
        holder = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder, "ATTACK")
        # 第 1 回合被破坏：装备属性状态与蛮力一起暂停（240 + 0）；
        # 第 2 回合起破坏到期恢复（240 + 10 + 8）。
        self.assertEqual(len(values), 3)
        self.assertAlmostEqual(values[0], 240.0, delta=1e-6)
        self.assertAlmostEqual(values[1], 258.0, delta=1e-6)
        self.assertAlmostEqual(values[2], 258.0, delta=1e-6)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("甲 因【破坏】效果失效：武力 -18（258.0 → 240.0）", report)
        self.assertIn("甲 因【破坏】解除，效果恢复：武力 +18（240.0 → 258.0）", report)

    def test_cleanse_cannot_remove_item_attribute_state(self) -> None:
        cleanse_skill = {
            "id": "bl_cleanse",
            "name": "净化打击",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SELF",
            "actions": [
                {"type": "cleanse", "target": "FIXED_ALL_ENEMIES", "count": 2}
            ],
        }
        config = {
            "battle_id": "equipment-phase-dispel",
            "max_rounds": 2,
            "skill_library": _skill_library({"bl_cleanse": cleanse_skill}),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=["eq_man_li"],
                            equipment_loadout=[_STANDARD_LOADOUT[0]],
                        )
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general(
                            "乙",
                            speed=200,
                            troop_type="SHIELD",
                            inherent_skill="bl_cleanse",
                        )
                    ],
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder, "ATTACK")
        # 两回合都保持 240 + 10（装备）+ 8（蛮力）：装备属性状态不可驱散。
        self.assertEqual(len(values), 2)
        for value in values:
            self.assertAlmostEqual(value, 258.0, delta=1e-6)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertNotIn("【属性修饰】被净化", report)
        self.assertNotIn("【属性修饰】被驱散", report)


class BattleTimeCastTests(unittest.TestCase):
    """战斗中才触发的装备特技：发动行改「发动特技」并合并效果。"""

    def test_battle_time_trigger_merged_line(self) -> None:
        config = {
            "battle_id": "equipment-phase-battle-time",
            "max_rounds": 2,
            "skill_library": _skill_library(
                {"eq_zhan_hou": _battle_time_def("战吼", "attack", 25)}
            ),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=["eq_zhan_hou"],
                            equipment_loadout=[
                                {
                                    "item_id": "e000006",
                                    "item_name": "咆哮战盔",
                                    "attributes": {},
                                    "skills": ["eq_zhan_hou"],
                                }
                            ],
                        )
                    ],
                },
                {"team_id": "B", "generals": [_general("乙", speed=120)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("甲 获得 咆哮战盔 的【战吼】", report)
        self.assertNotIn("发动了【战吼】", report)
        self.assertIn("甲 发动特技【战吼】，武力 +25（240.0 → 265.0）", report)
        # 简版战报认识新句头（块聚合照常）。
        simple = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("甲 发动特技【战吼】", simple)
        self.assertIn("甲 的武力提升25点", simple)


class NoEquipmentParityTests(unittest.TestCase):
    """无装备（空 loadout）与去掉装备字段的配置输出逐字节一致。"""

    def test_empty_loadout_output_identical(self) -> None:
        base = {
            "battle_id": "equipment-phase-parity",
            "max_rounds": 2,
            "skill_library": _skill_library(),
            "teams": [
                {"team_id": "A", "generals": [_general("甲", equipment_skills=[])]},
                {"team_id": "B", "generals": [_general("乙", speed=120)]},
            ],
        }
        without_fields = copy.deepcopy(base)
        for team in without_fields["teams"]:
            for general in team["generals"]:
                general.pop("equipment_skills", None)
                general.pop("equipment_loadout", None)
        first = simulate(base, seed=4242)
        second = simulate(without_fields, seed=4242)
        self.assertEqual(first.report_text, second.report_text)
        self.assertEqual(first.report_text_simple, second.report_text_simple)
        self.assertEqual(first.winner_team_id, second.winner_team_id)
        self.assertEqual(first.final_troops, second.final_troops)
        self.assertEqual(first.stats, second.stats)


class StaticAttributeSkillTests(unittest.TestCase):
    """16 条静态属性特技：引擎定义（batch6）战前生效，数值逐字取元数据。"""

    def test_batch6_defs_match_metadata_verbatim(self) -> None:
        for skill_id, (name, _bonus) in STATIC_ATTRIBUTE_SKILLS.items():
            definition = DEFS.get(skill_id)
            self.assertIsNotNone(definition, f"batch6 缺少定义：{skill_id}")
            self.assertEqual(definition["name"], name, skill_id)
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            self.assertEqual(definition["description"], entry["description"], skill_id)
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            trigger = definition["triggers"][0]
            self.assertEqual(trigger["event"], "PRE_BATTLE_SKILL", skill_id)
            self.assertEqual(trigger["chance"], 1.0, skill_id)
            for action in trigger["actions"]:
                self.assertEqual(action["type"], "attribute", skill_id)
                self.assertEqual(action["target"], "SELF", skill_id)
                self.assertEqual(action["mode"], "flat", skill_id)
                self.assertFalse(action["removable"], skill_id)

    def test_batch6_action_amounts_match_metadata_bonus(self) -> None:
        for skill_id, (_name, bonus) in STATIC_ATTRIBUTE_SKILLS.items():
            actions = DEFS[skill_id]["triggers"][0]["actions"]
            got = {action["attribute"]: action["amount"] for action in actions}
            self.assertEqual(got, bonus, skill_id)

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in STATIC_ATTRIBUTE_SKILLS:
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_static_skill_mounts_and_takes_effect(self) -> None:
        # 元数据翻转（第二波）前 item_skill_ids 收集不到这批 id；测试按
        # batch1–5 的做法内联注入 kind=skill 元数据。
        skills_meta = {
            skill_id: {
                **META[skill_id],
                "effect": {"kind": "skill"},
                "implemented": True,
            }
            for skill_id in STATIC_ATTRIBUTE_SKILLS
        }
        from battle_arena.equipment import item_skill_ids

        base = {
            "attack": 240.0,
            "defense": 160.0,
            "speed": 130.0,
            "intelligence": 100.0,
            "charisma": 0.0,
            "politics": 0.0,
        }
        engine_attribute = {
            "attack": "ATTACK",
            "defense": "DEFENSE",
            "speed": "SPEED",
            "intelligence": "INTELLIGENCE",
            "charisma": "CHARISMA",
            "politics": "POLITICS",
        }
        for skill_id, (name, bonus) in STATIC_ATTRIBUTE_SKILLS.items():
            with self.subTest(skill=skill_id):
                item = {"id": "e000100", "name": "试炼装备", "skills": [skill_id]}
                collected = item_skill_ids(item, holder_name="甲", skills=skills_meta)
                self.assertEqual(collected, [skill_id])
                config = {
                    "battle_id": f"equipment-phase-static-{skill_id}",
                    "max_rounds": 2,
                    "skill_library": {
                        "bl_active": _assault_def(),
                        skill_id: DEFS[skill_id],
                    },
                    "teams": [
                        {
                            "team_id": "A",
                            "generals": [
                                _general("甲", equipment_skills=[skill_id])
                            ],
                        },
                        {"team_id": "B", "generals": [_general("乙", speed=120)]},
                    ],
                }
                battle = build_battle(parse_config(config), seed=4242)
                holder = _unit(battle, "甲")
                # 战斗内快照（战斗结束后属性状态随引擎收尾清理，不可读）。
                first_values: dict[str, float] = {}

                def on_action_ended(event):
                    if first_values or event.actor_id != holder.unit_id:
                        return
                    for attribute in bonus:
                        first_values[attribute] = scaling.unit_attribute_value(
                            battle.context, holder, engine_attribute[attribute]
                        )

                battle.context.event_bus.subscribe(
                    EventType.UNIT_ACTION_ENDED, on_action_ended
                )
                battle.run()
                self.assertTrue(first_values, "持有者应有行动")
                for attribute, amount in bonus.items():
                    self.assertAlmostEqual(
                        first_values[attribute],
                        base[attribute] + amount,
                        delta=1e-6,
                        msg=f"{skill_id} {attribute} 应为 {base[attribute] + amount}",
                    )
                report = render_report(battle.context, battle.scheduler.records)
                self.assertIn(f"发动特技【{name}】", report)
                for attribute, amount in bonus.items():
                    label = _ATTRIBUTE_LABELS[attribute]
                    # 发动行数值子句（政治 / 魅力走快照表通道，同样有数值）。
                    self.assertIn(
                        f"{label} {amount:+g}（{_fmt(base[attribute])} → {_fmt(base[attribute] + amount)}）",
                        report,
                        msg=f"{skill_id} 发动行缺少 {label} 数值子句",
                    )

    def test_static_politics_scales_real_consumer(self) -> None:
        # 真实消费方：属性动作按 POLITICS 缩放（_scaled_amount 读实时政治，
        # 即快照表）。带学识（政治 +8）后效果值变大，不带则为 0。
        scaled_skill = {
            "id": "eq_zheng_zhi_shi",
            "name": "政治士",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "conditions": {"min_round": 1},
                    "actions": [
                        {
                            "type": "attribute",
                            "target": "SELF",
                            "attribute": "intelligence",
                            "mode": "flat",
                            "amount": 1,
                            "scaling": {"attribute": "POLITICS", "a": 0, "b": 1, "c": 1},
                            "duration": 1,
                            "removable": False,
                        }
                    ],
                }
            ],
        }

        def _config(with_xue_shi: bool) -> dict:
            equipment_skills = ["eq_zheng_zhi_shi"]
            if with_xue_shi:
                equipment_skills.insert(0, "eq_xue_shi")
            return {
                "battle_id": "equipment-phase-politics-consumer",
                "max_rounds": 1,
                "skill_library": {
                    "bl_active": _assault_def(),
                    "eq_xue_shi": DEFS["eq_xue_shi"],
                    "eq_zheng_zhi_shi": scaled_skill,
                },
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            _general(
                                "甲",
                                equipment_skills=equipment_skills,
                            )
                        ],
                    },
                    {"team_id": "B", "generals": [_general("乙", speed=120)]},
                ],
            }

        values = {}
        for with_xue_shi in (False, True):
            battle = build_battle(parse_config(_config(with_xue_shi)), seed=4242)
            holder = _unit(battle, "甲")
            seen: list[float] = []

            def on_action_ended(event):
                if seen or event.actor_id != holder.unit_id:
                    return
                seen.append(
                    scaling.unit_attribute_value(battle.context, holder, "POLITICS")
                )

            battle.context.event_bus.subscribe(
                EventType.UNIT_ACTION_ENDED, on_action_ended
            )
            battle.run()
            values[with_xue_shi] = seen[0]
        self.assertAlmostEqual(values[False], 0.0, delta=1e-6)
        # 学识 +8 政治 → 1 × 政治 8 = 智力 +8（受政治影响的动作真的吃到）。
        self.assertAlmostEqual(values[True], 8.0, delta=1e-6)


class DisplayContractTests(unittest.TestCase):
    """v5.35 显示契约：`implemented` 且 `effect.bonus` 存在即计入合计，
    不看 `effect.kind`——第二波元数据翻转（kind 改 "skill"、bonus 保留）
    前后 `items_attribute_bonuses` 输出一致，详情页金色加成不变。"""

    def test_kind_flip_keeps_bonus_summed(self) -> None:
        from battle_arena.equipment import items_attribute_bonuses

        meta = {
            "eq_man_li": {
                "id": "eq_man_li",
                "name": "蛮力",
                "implemented": True,
                # 翻转前（现状）
                "effect": {"kind": "attribute", "bonus": {"attack": 8}},
            }
        }
        item = {"id": "e000001", "name": "雕金剑", "attributes": {}, "skills": ["eq_man_li"]}
        before = items_attribute_bonuses([item], skills=meta)
        self.assertEqual(before["attack"], 8.0)
        # 翻转后（wave-2 只改 kind、保留 bonus）→ 合计不变。
        meta["eq_man_li"]["effect"] = {"kind": "skill", "bonus": {"attack": 8}}
        after = items_attribute_bonuses([item], skills=meta)
        self.assertEqual(after, before)
        # 纯引擎特技（无 bonus，如疾驰）不计入合计。
        meta["eq_man_li"]["effect"] = {"kind": "skill"}
        self.assertEqual(items_attribute_bonuses([item], skills=meta)["attack"], 0.0)
        # 未实装不计入。
        meta["eq_man_li"]["effect"] = {"kind": "skill", "bonus": {"attack": 8}}
        meta["eq_man_li"]["implemented"] = False
        self.assertEqual(items_attribute_bonuses([item], skills=meta)["attack"], 0.0)


class PostEquipmentOrderTests(unittest.TestCase):
    """返工 4 证据：装备阶段之后各阶段的排序读**实时速度**（含装备阶段
    刚施加的速度状态）。装备阶段自身仍按白值排序（装备属性尚未施加，
    用户定的顺序的必然结果）。"""

    @staticmethod
    def _config(with_speed_equip: bool) -> dict:
        formation_a = {
            "id": "bl_jia_zhen",
            "name": "甲阵",
            "type": "FORMATION",
            "applicable_troop_types": ["CAVALRY"],
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "barrier",
                            "target": "SELF",
                            "duration": 99,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        formation_b = dict(formation_a)
        formation_b = {
            "id": "bl_yi_zhen",
            "name": "乙阵",
            "type": "FORMATION",
            "applicable_troop_types": ["CAVALRY"],
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "insight",
                            "target": "SELF",
                            "duration": 99,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        command_a = {
            "id": "bl_jia_hui",
            "name": "甲指挥",
            "type": "COMMAND",
            "target": "SELF",
            "apply_states": [{"state_id": "first_strike", "duration": 2, "removable": False}],
        }
        command_b = {
            "id": "bl_yi_hui",
            "name": "乙指挥",
            "type": "COMMAND",
            "target": "SELF",
            "apply_states": [{"state_id": "insight", "duration": 2, "removable": False}],
        }
        loadout = (
            [
                {
                    "item_id": "e000002",
                    "item_name": "赤兔",
                    "attributes": {"speed": 50.0},
                    "skills": [],
                }
            ]
            if with_speed_equip
            else []
        )
        return {
            "battle_id": f"equipment-phase-post-order-{with_speed_equip}",
            "max_rounds": 1,
            "skill_library": {
                "bl_active": _assault_def(),
                "bl_jia_zhen": formation_a,
                "bl_yi_zhen": formation_b,
                "bl_jia_hui": command_a,
                "bl_yi_hui": command_b,
            },
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general("丁", speed=90, position="COMMANDER"),
                        # 甲：副将 1，白值速度 100；带赤兔 +50 → 150，
                        # 阵法 / 指挥阶段应反超到全队最前。
                        _general(
                            "甲",
                            speed=100,
                            position="DEPUTY_1",
                            inherent_skill="bl_jia_zhen",
                            carried_skills=["bl_jia_hui"],
                            equipment_skills=[],
                            equipment_loadout=loadout,
                        ),
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general(
                            "乙",
                            speed=120,
                            troop_type="CAVALRY",
                            inherent_skill="bl_yi_zhen",
                            carried_skills=["bl_yi_hui"],
                        )
                    ],
                },
            ],
        }

    def _render(self, with_speed_equip: bool) -> str:
        battle = build_battle(parse_config(self._config(with_speed_equip)), seed=4242)
        battle.run()
        return render_report(battle.context, battle.scheduler.records)

    def test_formation_and_command_order_follow_equipped_speed(self) -> None:
        # 阵法阶段（装备阶段之后）：带赤兔的甲（白值 100 + 50 = 150）反超
        # 乙（120）先发动——排序读到的是实时速度。
        report = self._render(with_speed_equip=True)
        self.assertIn("甲 因为 赤兔 的作用，速度 +50（100.0 → 150.0）", report)
        self.assertLess(
            report.index("发动了【甲阵】"),
            report.index("发动了【乙阵】"),
            "阵法阶段排序应读到装备阶段施加的速度（甲 150 > 乙 120）",
        )
        self.assertLess(
            report.index("发动了【甲指挥】"),
            report.index("发动了【乙指挥】"),
            "指挥阶段排序同样应读到装备速度",
        )
        # 对照：不带装备时甲 100 < 乙 120，乙先发动（证明顺序变化确实
        # 来自装备阶段的速度状态，而不是别的排序规则）。
        report_plain = self._render(with_speed_equip=False)
        self.assertNotIn("因为 赤兔 的作用", report_plain)
        self.assertLess(
            report_plain.index("发动了【乙阵】"),
            report_plain.index("发动了【甲阵】"),
            "无装备对照：乙（120）应先于甲（白值 100）发动",
        )
        self.assertLess(
            report_plain.index("发动了【乙指挥】"),
            report_plain.index("发动了【甲指挥】"),
            "无装备对照：指挥阶段乙先发动",
        )

class PoliticsCharismaLifecycleTests(unittest.TestCase):
    """v5.35 第二次返工核心回归：政治 / 魅力属性效果照常走状态实例
    （到期 / 叠加 / 可驱散 / 破坏封印），读取走「基值 + 生效中的状态
    合计」拉取口径（panel_attributes）。"""

    @staticmethod
    def _ling_ji_def() -> dict:
        import json

        data = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )
        definition = data["skill_library"]["ling_ji_yi_dong"]
        definition["id"] = "ling_ji_yi_dong"
        return definition

    @staticmethod
    def _ling_ji_config(*, max_rounds=6, extra_library=None, enemy_inherent=None):
        library = {
            "bl_active": _assault_def(),
            "ling_ji_yi_dong": PoliticsCharismaLifecycleTests._ling_ji_def(),
        }
        if extra_library:
            library.update(extra_library)

        def tank(name, speed, position="COMMANDER", inherent=None, troop_type="CAVALRY"):
            # 高兵力 / 低攻击：保证跑满回合数，让 duration [2, 3] 的到期
            # 在战斗内发生。
            general = _general(
                name,
                speed=speed,
                position=position,
                inherent_skill=inherent,
                troop_type=troop_type,
            )
            general["attack"] = 10
            general["defense"] = 200
            general["troops"] = 400000
            return general

        return {
            "battle_id": "equipment-phase-ling-ji",
            "max_rounds": max_rounds,
            "skill_library": library,
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        tank("甲", 130, inherent="ling_ji_yi_dong"),
                        tank("丙", 110, position="DEPUTY_1"),
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        tank(
                            "乙",
                            120,
                            troop_type="SHIELD",
                            inherent=enemy_inherent,
                        )
                    ],
                },
            ],
        }

    @staticmethod
    def _sample_charisma(battle, holder):
        """按甲的行动结束采样魅力实时值；并收集 charisma 的属性变化事件。"""
        samples: list[float] = []
        deltas: list[float] = []
        base = scaling.unit_attribute_value(battle.context, holder, "CHARISMA")

        def on_action_ended(event):
            if event.actor_id == holder.unit_id:
                samples.append(
                    scaling.unit_attribute_value(
                        battle.context, holder, "CHARISMA"
                    )
                )

        def on_applied(event):
            payload = event.payload or {}
            changes = (payload.get("attribute_changes") or {}).get("changes") or []
            for item in changes:
                if item.get("attribute") == "charisma":
                    deltas.append(float(item.get("delta") or 0.0))

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, on_action_ended
        )
        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        return base, samples, deltas

    def test_ling_ji_yi_dong_charisma_applies_expires_and_stacks(self) -> None:
        config = self._ling_ji_config()
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        base, samples, deltas = self._sample_charisma(battle, holder)
        self.assertEqual(base, 0.0)
        # 至少发动过一次（seed 4242 下 55% 发动率跑 6 回合）。
        self.assertGreaterEqual(len(deltas), 1, f" charisma deltas={deltas}")
        # 有发动过的回合：魅力确实被抬升（数值真的生效）。
        self.assertGreater(max(samples), base)
        # 施加行带数值（标准属性行）。
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("获得状态【属性修饰】：魅力 +", report)
        # 到期回退：到期行带数值，且「变化后值 = 变化前值 − 变化量」
        # （状态实例走完整生命周期；该 seed 下持续再发动，末次采样仍在
        # 后续实例的 buff 里，回退用到期行的差分证明）。
        self.assertIn("到期：魅力 -", report)
        expiry = re.search(
            r"到期：魅力 -(\d+(?:\.\d+)?)（(\d+(?:\.\d+)?) → (\d+(?:\.\d+)?)）",
            report,
        )
        self.assertIsNotNone(expiry, "到期行应带「魅力 -X（before → after）」数值")
        amount, before, after = (float(g) for g in expiry.groups())
        self.assertAlmostEqual(before - after, amount, places=1)

    def test_ling_ji_yi_dong_charisma_dispellable(self) -> None:
        dispel_skill = {
            "id": "bl_dispel_enemies",
            "name": "驱散敌军",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "conditions": {"min_round": 3, "max_round": 3},
                    "actions": [
                        {
                            "type": "group",
                            "target": "FIXED_ALL_ENEMIES",
                            "actions": [{"type": "dispel"}],
                        }
                    ],
                }
            ],
        }
        config = self._ling_ji_config(
            max_rounds=4,
            extra_library={"bl_dispel_enemies": dispel_skill},
            enemy_inherent="bl_dispel_enemies",
        )
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        base, samples, deltas = self._sample_charisma(battle, holder)
        self.assertGreater(max(samples), base, "驱散前应有魅力加成")
        # 驱散（removable: true 生效）：STATE_REMOVED 的属性差分里魅力
        # 回退到 0（移除实例 → 该部分修饰同步消失）。
        dispelled = None
        for event in battle.context.event_bus.history:
            payload = event.payload or {}
            if (
                event.event_type is EventType.STATE_REMOVED
                and payload.get("removal_reason") == "DISPEL"
                and payload.get("owner_id") == holder.unit_id
            ):
                changes = (payload.get("attribute_changes") or {}).get("changes") or []
                for item in changes:
                    if item.get("attribute") == "charisma":
                        dispelled = item
        self.assertIsNotNone(dispelled, "驱散应产生魅力的属性差分")
        self.assertLess(float(dispelled["delta"]), 0.0)
        self.assertAlmostEqual(float(dispelled["after"]), 0.0, places=1)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("被驱散", report)
        # 驱散解除带数值回退。
        self.assertRegex(report, r"魅力 -\d+(?:\.\d+)?（\d+(?:\.\d+)? → 0\.0）")

    def test_charisma_scaled_consumer_reads_live_value(self) -> None:
        # 魅力消费方：按 CHARISMA 缩放的属性动作，带幸运（魅力 +8）时
        # 效果 = 1 × 魅力 8；不带为 0——证明读取方读到的是实时值。
        scaled_skill = {
            "id": "eq_mei_li_shi",
            "name": "魅力士",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "conditions": {"min_round": 1},
                    "actions": [
                        {
                            "type": "attribute",
                            "target": "SELF",
                            "attribute": "intelligence",
                            "mode": "flat",
                            "amount": 1,
                            "scaling": {
                                "attribute": "CHARISMA",
                                "a": 0,
                                "b": 1,
                                "c": 1,
                            },
                            "duration": 1,
                            "removable": False,
                        }
                    ],
                }
            ],
        }

        def _config(with_xing_yun: bool) -> dict:
            equipment_skills = ["eq_mei_li_shi"]
            if with_xing_yun:
                equipment_skills.insert(0, "eq_xing_yun")
            return {
                "battle_id": f"equipment-phase-charisma-consumer-{with_xing_yun}",
                "max_rounds": 1,
                "skill_library": {
                    "bl_active": _assault_def(),
                    "eq_xing_yun": DEFS["eq_xing_yun"],
                    "eq_mei_li_shi": scaled_skill,
                },
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            _general("甲", equipment_skills=equipment_skills)
                        ],
                    },
                    {"team_id": "B", "generals": [_general("乙", speed=120)]},
                ],
            }

        values = {}
        for with_xing_yun in (False, True):
            battle = build_battle(
                parse_config(_config(with_xing_yun)), seed=4242
            )
            holder = _unit(battle, "甲")
            seen: list[float] = []

            def on_action_ended(event):
                if seen or event.actor_id != holder.unit_id:
                    return
                seen.append(
                    scaling.unit_attribute_value(
                        battle.context, holder, "CHARISMA"
                    )
                )

            battle.context.event_bus.subscribe(
                EventType.UNIT_ACTION_ENDED, on_action_ended
            )
            battle.run()
            values[with_xing_yun] = seen[0]
        self.assertAlmostEqual(values[False], 0.0, delta=1e-6)
        self.assertAlmostEqual(values[True], 8.0, delta=1e-6)

    def test_equipment_charisma_sabotage_pauses_and_restores(self) -> None:
        sabotage_skill = {
            "id": "bl_sabotage_mei",
            "name": "破坏打击",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "conditions": {"min_round": 1, "max_round": 1},
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "equipment_disable",
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 1,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        loadout = [
            {
                "item_id": "e000008",
                "item_name": "凤翅金钗",
                "attributes": {"charisma": 8.0},
                "skills": [],
            }
        ]
        config = {
            "battle_id": "equipment-phase-charisma-sabotage",
            "max_rounds": 3,
            "skill_library": _skill_library(
                {"bl_sabotage_mei": sabotage_skill}
            ),
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        _general(
                            "甲",
                            equipment_skills=[],
                            equipment_loadout=loadout,
                        )
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        _general(
                            "乙",
                            speed=200,
                            troop_type="SHIELD",
                            inherent_skill="bl_sabotage_mei",
                        )
                    ],
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        samples: list[float] = []

        def on_action_ended(event):
            if event.actor_id == holder.unit_id:
                samples.append(
                    scaling.unit_attribute_value(
                        battle.context, holder, "CHARISMA"
                    )
                )

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, on_action_ended
        )
        battle.run()
        self.assertEqual(len(samples), 3)
        # 第 1 回合破坏封印：装备魅力状态暂停 → 回到基值 0；
        # 第 2 回合起破坏到期 → 恢复 +8（与四维一致）。
        self.assertAlmostEqual(samples[0], 0.0, delta=1e-6)
        self.assertAlmostEqual(samples[1], 8.0, delta=1e-6)
        self.assertAlmostEqual(samples[2], 8.0, delta=1e-6)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("甲 因为 凤翅金钗 的作用，魅力 +8（0.0 → 8.0）", report)
        self.assertIn("因【破坏】效果失效：魅力 -8（8.0 → 0.0）", report)
        self.assertIn("因【破坏】解除，效果恢复：魅力 +8（0.0 → 8.0）", report)


if __name__ == "__main__":
    unittest.main()

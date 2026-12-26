# -*- coding:utf-8 -*-
"""装备槽扩容与威慑 / 破坏 / 不可驱散口径测试（v5.34 任务包 B1）。

覆盖（计划契约 3.1–3.6）：
- 槽位 2 → 8：8 个装备特技全部注册到 EQUIPMENT_1..8 并生效（第 8 槽
  的特技触发且出现在战报）；
- 第 9 个装备特技 → 中文报错（``config.parse_general`` 与 ``web_data``
  两条路径）；
- 伪报在场时 EQUIPMENT_8 的特技照常触发（豁免泛化到全部装备槽）；
- 威慑只封武将战法：``intimidation_eligible_provider_pool`` 直接断言
  可封池不含装备槽；实战中被威慑后装备特技照常触发；
- 破坏（equipment_disable）：装备特技触发器不发动、已施加的状态暂停、
  战报提示同回合只一次、破坏到期后自动恢复；
- 装备给的增益不可驱散：装备特技施加的 combo / insight / 属性 +25 即使
  定义写 ``removable: true`` 也驱散不掉；施加到敌军、显式 ``removable:
  true`` 的负面状态（计穷）可以被净化；
- ``load_skill_defs`` 分批加载：合并 / 重复 id 报错 / 全缺 ``{}`` /
  batch 文件非 dict 报错；
- 无装备时战斗输出与「去掉 equipment_skills 字段」逐字节一致。

测试数据全部内联或写入临时目录，不读写真实 data/。
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import scaling  # noqa: E402
from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import ConfigError, parse_config, parse_general  # noqa: E402
from battle_arena.equipment import EquipmentError, load_skill_defs  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402
from battle_arena.web_data import build_battle_config, build_catalog  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.intimidation_integration import (  # noqa: E402
    intimidation_eligible_provider_pool,
)
from sgs_v2.battle_core.skill_runtime import (  # noqa: E402
    EQUIPMENT_SKILL_SLOTS,
    SkillSlot,
    is_equipment_slot,
)

# test_equipment_battle 的最小目录夹具（bonds / meta / generals / skills）。
from tests.test_equipment_battle import _write_min_catalog  # noqa: E402

_EQUIPMENT_SKILL_ID = "eq_ce_shi_te_ji"
_EIGHTH_SKILL_ID = "eq_di_ba_te_ji"
_EIGHTH_SKILL_NAME = "第八特技"


def _assault_def(name: str = "普通突击") -> dict:
    return {
        "name": name,
        "type": "ASSAULT",
        "activation_chance": 0.5,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": "WEAPON", "coefficient": 1.2},
    }


def _attribute_action(attribute: str, amount: int = 25, duration: int = 99) -> dict:
    """疾驰同款：flat 属性加成（装备来源默认不可驱散，照首批写 false）。"""

    return {
        "type": "attribute",
        "target": "SELF",
        "attribute": attribute,
        "mode": "flat",
        "amount": amount,
        "duration": duration,
        "removable": False,
    }


def _passive_def(name: str, actions: list[dict], *, event: str = "ACTION_START_SKILLS",
                 conditions: dict | None = None) -> dict:
    trigger: dict = {"event": event, "chance": 1.0, "actions": actions}
    if conditions is not None:
        trigger["conditions"] = conditions
    return {
        "name": name,
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [trigger],
    }


def _general(
    name,
    *,
    speed,
    equipment_skills=None,
    inherent_skill="bl_active",
    carried_skills=None,
):
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 4000,
        "attack": 240,
        "defense": 200,
        "speed": speed,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": inherent_skill,
        "carried_skills": list(carried_skills or []),
    }
    if equipment_skills is not None:
        general["equipment_skills"] = list(equipment_skills)
    return general


def _battle_config(*, holder_equipment=None, holder_extra=None, enemy=None,
                   max_rounds=4) -> dict:
    """甲（装备特技持有者，速度 130）对 乙（速度 200，可挂敌方战法）。"""

    skill_library = {"bl_active": _assault_def()}
    holder = _general("甲", speed=130, equipment_skills=holder_equipment)
    if holder_extra:
        holder.update(holder_extra)
    if holder_equipment:
        for skill_id in holder_equipment:
            if skill_id not in skill_library:
                skill_library[skill_id] = _passive_def(
                    "装备特技", [_attribute_action("attack")]
                )
    enemy_general = _general("乙", speed=200, inherent_skill=None)
    if enemy:
        enemy_general.update(enemy)
        inherent_id = enemy_general.get("inherent_skill")
        if isinstance(inherent_id, str) and inherent_id not in skill_library:
            skill_library[inherent_id] = enemy["inherent_skill"]
    return {
        "battle_id": "equipment-slots-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": [holder]},
            {"team_id": "B", "generals": [enemy_general]},
        ],
    }


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _snapshot_per_action(battle, unit, engine_attribute):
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


class IsEquipmentSlotTests(unittest.TestCase):
    """is_equipment_slot / EQUIPMENT_SKILL_SLOTS：唯一事实源自检。"""

    def test_slot_values_unchanged_and_extended(self) -> None:
        # 既有成员取值不变（0–4），只追加 5–10。
        self.assertEqual(SkillSlot.INHERENT, 0)
        self.assertEqual(SkillSlot.LEARNED_1, 1)
        self.assertEqual(SkillSlot.LEARNED_2, 2)
        self.assertEqual(SkillSlot.EQUIPMENT_1, 3)
        self.assertEqual(SkillSlot.EQUIPMENT_2, 4)
        self.assertEqual(SkillSlot.EQUIPMENT_8, 10)
        self.assertEqual(len(EQUIPMENT_SKILL_SLOTS), 8)

    def test_is_equipment_slot_accepts_slots_and_ints(self) -> None:
        for slot in SkillSlot:
            expected = slot.name.startswith("EQUIPMENT_")
            self.assertEqual(is_equipment_slot(slot), expected, slot.name)
            self.assertEqual(is_equipment_slot(int(slot)), expected, slot.name)
        self.assertFalse(is_equipment_slot("3"))
        self.assertFalse(is_equipment_slot(None))
        self.assertFalse(is_equipment_slot(True))
        self.assertFalse(is_equipment_slot(99))
        self.assertFalse(is_equipment_slot(2))


class EightSlotsTests(unittest.TestCase):
    """8 个装备特技正常构建并生效；第 9 个中文报错。"""

    def test_eight_equipment_skills_build_and_take_effect(self) -> None:
        ids = [f"eq_cao_te_ji_{index}" for index in range(1, 9)]
        names = [f"第{number}特技" for number in "一二三四五六七八"]
        config = _battle_config(holder_equipment=ids)
        library = config["skill_library"]
        for skill_id, name in zip(ids, names):
            library[skill_id] = _passive_def(
                name, [_attribute_action("attack" if skill_id == _EIGHTH_SKILL_ID else "defense")]
            )
        # 第 8 条用可辨识的 id（末位 = EQUIPMENT_8）。
        ids[-1] = _EIGHTH_SKILL_ID
        config["teams"][0]["generals"][0]["equipment_skills"] = ids
        library[_EIGHTH_SKILL_ID] = _passive_def(
            _EIGHTH_SKILL_NAME, [_attribute_action("attack")]
        )
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        # 全部 8 个装备槽注册；自带槽 = bl_active；携带槽留空。
        self.assertIsNotNone(
            battle.context.skill_runtimes.get("A1", SkillSlot.INHERENT)
        )
        for slot in (SkillSlot.LEARNED_1, SkillSlot.LEARNED_2):
            self.assertIsNone(
                battle.context.skill_runtimes.get("A1", slot), slot.name
            )
        for slot in sorted(EQUIPMENT_SKILL_SLOTS):
            runtime = battle.context.skill_runtimes.get("A1", slot)
            self.assertIsNotNone(runtime, slot.name)
            self.assertEqual(runtime.skill_slot, slot)
        self.assertEqual(
            battle.context.skill_runtimes.get("A1", SkillSlot.EQUIPMENT_8)
            .definition.skill_id,
            _EIGHTH_SKILL_ID,
        )
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        # 第 8 槽特技触发且出现在战报。
        self.assertIn(f"发动特技【{_EIGHTH_SKILL_NAME}】", report)  # v5.35 装备特技句式
        self.assertIn("武力 +25", report)

    def test_ninth_equipment_skill_fails_in_parse_general(self) -> None:
        ids = [f"eq_chao_xian_{index}" for index in range(1, 10)]
        library = {"bl_active": _assault_def()}
        for skill_id in ids:
            library[skill_id] = _passive_def("超限特技", [])
        general = _general("甲", speed=130, equipment_skills=ids)
        with self.assertRaises(ConfigError) as ctx:
            parse_general(general, "$.teams[0].generals[0]", skill_library=library)
        message = str(ctx.exception)
        self.assertIn("装备特技最多生效 8 个", message)
        self.assertIn("（当前 9 个）", message)
        self.assertIn("、".join(ids), message)

    def test_ninth_equipment_skill_fails_in_web_data(self) -> None:
        # web_data 路径：穿戴装备收集到 9 个可挂载 id → 中文 ConfigError。
        ids = [f"eq_wu_shu_{index}" for index in range(1, 10)]
        defs = {
            skill_id: {
                "id": skill_id,
                "name": "超限特技",
                "description": "测试用",
                "type": "PASSIVE",
                "target": "SELF",
                "triggers": [],
            }
            for skill_id in ids
        }
        meta = {
            skill_id: {"id": skill_id, "effect": {"kind": "skill"}, "implemented": True}
            for skill_id in ids
        }
        state = {
            "schema_version": 1,
            "seq": 1,
            "items": {
                "e000001": {
                    "id": "e000001",
                    "name": "超限武器",
                    "type": "weapon",
                    "quality": "legendary",
                    "attributes": {},
                    "skills": list(ids),
                    "forge_count": 1,
                    "holder": "eq_gen",
                }
            },
            "forge_slots": {"weapon": "e000001", "armor": None, "mount": None,
                            "treasure": None},
            "last_forge": None,
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            _write_min_catalog(data_dir)
            catalog = build_catalog(data_dir=data_dir)
            patchers = [
                mock.patch("battle_arena.web_data.load_state", return_value=state),
                mock.patch(
                    "battle_arena.web_data.load_skill_defs", return_value=defs
                ),
                mock.patch("battle_arena.web_data.load_skills", return_value=meta),
            ]
            for patcher in patchers:
                patcher.start()
                self.addCleanup(patcher.stop)
            request = {
                "teams": [
                    {"generals": [{"uid": "eq_gen", "troops": 5000, "level": 50}]},
                    {"generals": [{"uid": "plain_gen", "troops": 5000, "level": 50}]},
                ]
            }
            with self.assertRaises(ConfigError) as ctx:
                build_battle_config(request, catalog=catalog)
            message = str(ctx.exception)
            self.assertIn("装备特技最多生效 8 个", message)
            self.assertIn("（当前 9 个）", message)


class FalseReportExemptionTests(unittest.TestCase):
    """伪报在场时 EQUIPMENT_8 的特技照常触发（豁免泛化到全部装备槽）。"""

    def test_eighth_slot_fires_under_false_report(self) -> None:
        false_report_skill = {
            "id": "bl_false_report_pre",
            "name": "战前伪报",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "false_report",
                            "target": "FIXED_ALL_ENEMIES",
                            "expires_round": 9,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        ids = [f"eq_jia_te_ji_{index}" for index in range(1, 8)] + [_EIGHTH_SKILL_ID]
        config = _battle_config(
            holder_equipment=ids,
            enemy={"inherent_skill": false_report_skill},
            max_rounds=4,
        )
        library = config["skill_library"]
        for skill_id in ids:
            # 只有第 8 条给武力 +25（其余给统率，快照口径不被干扰）。
            attribute = "attack" if skill_id == _EIGHTH_SKILL_ID else "defense"
            library[skill_id] = _passive_def(
                _EIGHTH_SKILL_NAME if skill_id == _EIGHTH_SKILL_ID else "装备特技",
                [_attribute_action(attribute)],
            )
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        values = _snapshot_per_action(battle, holder, "ATTACK")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("伪报", report)
        # 第 8 槽特技在伪报期间照常触发（4 回合都有行动）。
        self.assertGreaterEqual(report.count(f"发动特技【{_EIGHTH_SKILL_NAME}】"), 3)  # v5.35
        self.assertNotIn(f"{_EIGHTH_SKILL_NAME}无法发动", report)
        for value in values:
            self.assertAlmostEqual(value, 240 + 25, delta=1e-6)


class IntimidationScopeTests(unittest.TestCase):
    """威慑只封武将战法：可封池排除装备槽；实战中装备特技照常触发。"""

    def test_eligible_pool_excludes_equipment_slots(self) -> None:
        ids = [f"eq_wei_she_{index}" for index in range(1, 9)]
        config = _battle_config(holder_equipment=ids)
        for skill_id in ids:
            config["skill_library"][skill_id] = _passive_def(
                "装备特技", [_attribute_action("attack")]
            )
        battle = build_battle(parse_config(config), seed=4242)
        pool = intimidation_eligible_provider_pool(battle.context, "A1")
        # 可封池只剩自带槽的突击战法；8 个装备槽全部被排除。
        self.assertEqual(
            [(ref.skill_slot, ref.skill_id) for ref in pool],
            [(SkillSlot.INHERENT, "bl_active")],
        )

    def test_equipment_skill_fires_while_holder_intimidated(self) -> None:
        intimidation_skill = {
            "id": "bl_intimidation",
            "name": "施加威慑",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "intimidation",
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 9,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        config = _battle_config(
            holder_equipment=[_EQUIPMENT_SKILL_ID],
            enemy={"inherent_skill": intimidation_skill},
            max_rounds=4,
        )
        config["skill_library"][_EQUIPMENT_SKILL_ID] = _passive_def(
            "装备特技", [_attribute_action("attack")]
        )
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        values = _snapshot_per_action(battle, holder, "ATTACK")
        report = render_report(battle.context, battle.scheduler.records)
        # 威慑命中甲（战斗结束清场，从事件流断言），且只能绑定武将战法
        # （自带槽；装备槽不在可封池）。
        applied = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and (event.payload or {}).get("state_id") == "intimidation"
        ]
        self.assertGreaterEqual(len(applied), 1)
        for event in applied:
            self.assertEqual(event.payload["bound_slot"], int(SkillSlot.INHERENT))
            self.assertEqual(event.payload["bound_skill_id"], "bl_active")
        # 装备特技不受威慑影响：每回合照常触发、加成照常生效。
        self.assertGreaterEqual(report.count("发动特技【装备特技】"), 3)  # v5.35
        self.assertNotIn("装备特技无法发动", report)
        for value in values:
            self.assertAlmostEqual(value, 240 + 25, delta=1e-6)


class SabotageSealTests(unittest.TestCase):
    """破坏禁用装备特技：触发器停发 + 状态暂停 + 提示同回合一次 + 到期恢复。"""

    def _sabotage_config(self) -> dict:
        # 装备特技两条触发器：战前施加（+25，先于破坏存在 → 被暂停）与
        # 每回合行动开始再施加（破坏期间停发）。两条同时机触发器也让
        # 「同回合只提示一次」的去重有区分度（无去重时每回合出两条提示）。
        eq_def = {
            "name": "装备特技",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [_attribute_action("attack", duration=99)],
                },
                {
                    "event": "ACTION_START_SKILLS",
                    "chance": 1.0,
                    "actions": [_attribute_action("attack", duration=99)],
                },
            ],
        }
        sabotage_skill = {
            "id": "bl_sabotage_once",
            "name": "施加破坏",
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
                            "duration": 2,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        config = _battle_config(
            holder_equipment=[_EQUIPMENT_SKILL_ID],
            enemy={"inherent_skill": sabotage_skill},
            max_rounds=5,
        )
        config["skill_library"][_EQUIPMENT_SKILL_ID] = eq_def
        return config

    def test_sabotage_blocks_pauses_then_restores(self) -> None:
        battle = build_battle(parse_config(self._sabotage_config()), seed=4242)
        holder = _unit(battle, "甲")
        values = _snapshot_per_action(battle, holder, "ATTACK")
        report = render_report(battle.context, battle.scheduler.records)

        note = "因为甲处于破坏状态，装备特技无法发动"
        # 第 1、2 回合被破坏：每回合恰好一条提示（两条触发器只出一条）。
        self.assertEqual(report.count(note), 2)
        # 破坏期间触发器不发动（发动行 0），且战前已施加的 +25 暂停
        # （施加破坏时出「效果失效」行）。
        self.assertEqual(values[0], 240.0)
        self.assertEqual(values[1], 240.0)
        self.assertIn("效果失效", report)
        # 第 3 回合起破坏到期：恢复触发与加成，之后不再出提示。
        self.assertEqual(values[2], 265.0)
        self.assertEqual(values[3], 265.0)
        self.assertEqual(values[4], 265.0)
        # 发动行 4 = 战前施加 1 + 破坏到期后恢复的 3 回合。
        self.assertEqual(report.count("发动特技【装备特技】"), 4)  # v5.35
        # 破坏实例按期到期移除（STATE_EXPIRED 事件在流），而非残留到终局。
        self.assertTrue(
            any(
                event.event_type.name == "STATE_EXPIRED"
                and (event.payload or {}).get("state_id") == "equipment_disable"
                for event in battle.context.event_bus.history
            )
        )


class EquipmentBuffUndispellableTests(unittest.TestCase):
    """装备给的增益不可驱散（与定义里的 removable 无关）；敌军负面可净化。"""

    def _config(self) -> dict:
        buff_def = {
            "name": "装备特技",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        # 显式 removable: true 也必须被强制成不可移除。
                        # （combo 连击 / insight 洞察：自身行动类增益，
                        # 不像抵御会被普攻消耗，快照稳定。）
                        {
                            "type": "state",
                            "state_id": "combo",
                            "target": "SELF",
                            "duration": 99,
                            "removable": True,
                        },
                        {
                            "type": "state",
                            "state_id": "insight",
                            "target": "SELF",
                            "duration": 99,
                            "removable": True,
                        },
                        # 疾驰同款属性加成（照首批写 removable: false）。
                        _attribute_action("speed", amount=25, duration=99),
                        # 施加到敌军的负面状态：显式 removable: true → 可净化。
                        {
                            "type": "state",
                            "state_id": "silence",
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 99,
                            "removable": True,
                        },
                    ],
                }
            ],
        }
        dispel_skill = {
            "id": "bl_dispel_enemies",
            "name": "驱散敌军",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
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
        cleanse_skill = {
            "id": "bl_cleanse_team",
            "name": "净化我军",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "group",
                            "target": "FIXED_ALL_TEAM",
                            "actions": [{"type": "cleanse"}],
                        }
                    ],
                }
            ],
        }
        config = _battle_config(
            holder_equipment=[_EQUIPMENT_SKILL_ID],
            enemy={
                "inherent_skill": None,
                "carried_skills": ["bl_dispel_enemies", "bl_cleanse_team"],
            },
            max_rounds=3,
        )
        config["skill_library"][_EQUIPMENT_SKILL_ID] = buff_def
        config["skill_library"]["bl_dispel_enemies"] = dispel_skill
        config["skill_library"]["bl_cleanse_team"] = cleanse_skill
        return config

    def test_equipment_buffs_survive_dispels_and_enemy_debuff_cleansed(self) -> None:
        battle = build_battle(parse_config(self._config()), seed=4242)
        holder = _unit(battle, "甲")
        enemy = _unit(battle, "乙")
        # 战斗结束会清场，改为在双方每次行动结束时拍活体快照：甲的增益
        # 是否还在（combo / insight）、速度是否仍是 +25、乙的计穷是否被
        # 净化。
        holder_snapshots: list[tuple[int, int, float]] = []
        enemy_silence_counts: list[int] = []

        def on_holder_action_ended(event):
            if event.actor_id != holder.unit_id:
                return
            holder_snapshots.append(
                (
                    len(battle.context.states.find(
                        owner_id=holder.unit_id, state_id="combo"
                    )),
                    len(battle.context.states.find(
                        owner_id=holder.unit_id, state_id="insight"
                    )),
                    scaling.unit_attribute_value(battle.context, holder, "SPEED"),
                )
            )

        def on_enemy_action_ended(event):
            if event.actor_id != enemy.unit_id:
                return
            enemy_silence_counts.append(
                len(battle.context.states.find(
                    owner_id=enemy.unit_id, state_id="silence"
                ))
            )

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, on_holder_action_ended
        )
        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, on_enemy_action_ended
        )
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)

        # 负面状态确实施加到了敌军（计穷行在战报）。
        self.assertIn("计穷", report)
        # 装备施加的增益（combo / insight / 速度 +25）在敌方每回合驱散后
        # 依然在（驱动散者与来源同为被动档位，只剩固有不可移除在拦截）。
        self.assertEqual(len(holder_snapshots), 3)
        for combo_count, insight_count, speed in holder_snapshots:
            self.assertEqual(combo_count, 1)
            self.assertEqual(insight_count, 1)
            self.assertAlmostEqual(speed, 130 + 25, delta=1e-6)
        # 对照：装备特技施加到敌军、显式 removable: true 的负面状态被净化
        # （乙第 1 回合行动结束时计穷已被净化，之后保持 0）。
        self.assertEqual(len(enemy_silence_counts), 3)
        for count in enemy_silence_counts:
            self.assertEqual(count, 0)


class BatchLoadingTests(unittest.TestCase):
    """load_skill_defs 分批加载：合并 / 重复 id / 全缺 / 非 dict。"""

    def _def(self, skill_id: str) -> dict:
        return {
            "id": skill_id,
            "name": f"特技{skill_id}",
            "description": "测试用",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [],
        }

    def _write(self, root: Path, filename: str, payload) -> None:
        root.mkdir(parents=True, exist_ok=True)
        (root / filename).write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    def test_merges_main_and_batches_in_name_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self._write(root, "equipment_skill_defs.json",
                        {"eq_a": self._def("eq_a")})
            self._write(root, "equipment_skill_defs_batch3.json",
                        {"eq_c": self._def("eq_c")})
            self._write(root, "equipment_skill_defs_batch2.json",
                        {"eq_b": self._def("eq_b")})
            merged = load_skill_defs(data_dir=root)
            self.assertEqual(set(merged), {"eq_a", "eq_b", "eq_c"})

    def test_missing_files_return_empty_dict(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(load_skill_defs(data_dir=Path(temp_dir)), {})

    def test_duplicate_id_across_files_fails_with_filenames(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self._write(root, "equipment_skill_defs.json",
                        {"eq_a": self._def("eq_a")})
            self._write(root, "equipment_skill_defs_batch2.json",
                        {"eq_dup": self._def("eq_dup")})
            self._write(root, "equipment_skill_defs_batch3.json",
                        {"eq_dup": self._def("eq_dup")})
            with self.assertRaises(EquipmentError) as ctx:
                load_skill_defs(data_dir=root)
            self.assertIn("装备特技定义重复：eq_dup", str(ctx.exception))
            self.assertIn(
                "equipment_skill_defs_batch2.json 与 "
                "equipment_skill_defs_batch3.json",
                str(ctx.exception),
            )

    def test_non_dict_batch_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self._write(root, "equipment_skill_defs.json",
                        {"eq_a": self._def("eq_a")})
            self._write(root, "equipment_skill_defs_batch2.json", ["bad"])
            with self.assertRaises(EquipmentError) as ctx:
                load_skill_defs(data_dir=root)
            self.assertIn("装备特技定义文件格式不正确", str(ctx.exception))
            self.assertIn("equipment_skill_defs_batch2.json", str(ctx.exception))


class NoEquipmentParityTests(unittest.TestCase):
    """无装备特技时：带空 equipment_skills 与去掉该字段逐字节一致。"""

    def test_empty_equipment_skills_output_identical(self) -> None:
        with_field = _battle_config(holder_equipment=[], max_rounds=3)
        without_field = copy.deepcopy(with_field)
        for team in without_field["teams"]:
            for general in team["generals"]:
                general.pop("equipment_skills", None)
        first = simulate(with_field, seed=4242)
        second = simulate(without_field, seed=4242)
        self.assertEqual(first.report_text, second.report_text)
        self.assertEqual(first.report_text_simple, second.report_text_simple)
        self.assertEqual(first.winner_team_id, second.winner_team_id)
        self.assertEqual(first.final_troops, second.final_troops)
        self.assertEqual(first.stats, second.stats)


if __name__ == "__main__":
    unittest.main()

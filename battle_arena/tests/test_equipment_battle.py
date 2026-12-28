# -*- coding:utf-8 -*-
"""装备特技战斗接入测试（v5.33 任务包 C）。

覆盖：
- ``GeneralConfig.equipment_skills`` 解析与校验（定义缺失报错、不计携带
  上限、不参与同名 / 拓印查重；v5.34 起上限 = 8 个引擎装备槽）；
- 引擎装备槽（EQUIPMENT_1..8）注册与 PASSIVE 特技触发生效；
- 伪报对装备槽触发豁免（对照：携带槽同型被动被压制）；
- ``web_data.build_battle_config`` 的装备载荷清单 / 特技注入与
  ``build_catalog`` 的 ``equipment_bonuses``（v5.35 起面板保持白值，
  装备加成改传逐件清单）；
- 无装备时战斗输出与「去掉 equipment_skills 字段」的配置逐字节一致。

A（battle_arena.equipment）/ B（battle_arena.equipment_data）模块尚未落盘
时，本测试在导入 web_data 之前注入内存桩（仅测试会话）；真实模块落盘后
自动使用真实模块。测试数据全部内联或写入临时目录，不读写真实 data/。
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_SIX_KEYS = ("attack", "defense", "speed", "intelligence", "charisma", "politics")


def _install_equipment_stubs_if_missing() -> None:
    """A / B 模块缺失时注入内存桩（行为 = 空装备库）。"""

    import types

    try:
        import battle_arena.equipment  # noqa: F401
    except ImportError:
        equipment = types.ModuleType("battle_arena.equipment")

        def _items_attribute_bonuses(items, skills=None):
            totals = {key: 0.0 for key in _SIX_KEYS}
            for item in items or []:
                for key, value in (item.get("attributes") or {}).items():
                    if key in totals:
                        totals[key] += float(value)
            return totals

        def _item_skill_ids(item, holder_name=None, skills=None):
            return [str(skill) for skill in (item.get("skills") or [])]

        equipment.load_catalog = lambda data_dir=None: {}
        equipment.load_skills = lambda data_dir=None: {}
        equipment.load_skill_defs = lambda data_dir=None: {}
        equipment.items_attribute_bonuses = _items_attribute_bonuses
        equipment.item_skill_ids = _item_skill_ids
        sys.modules["battle_arena.equipment"] = equipment

    try:
        import battle_arena.equipment_data  # noqa: F401
    except ImportError:
        equipment_data = types.ModuleType("battle_arena.equipment_data")
        equipment_data.load_state = lambda data_dir=None: {
            "schema_version": 1,
            "seq": 0,
            "items": {},
            "forge_slots": {
                "weapon": None,
                "armor": None,
                "mount": None,
                "treasure": None,
            },
            "last_forge": None,
        }
        sys.modules["battle_arena.equipment_data"] = equipment_data


_install_equipment_stubs_if_missing()

from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import ConfigError, parse_config  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402
from battle_arena.web_data import (  # noqa: E402
    build_battle_config,
    build_catalog,
)
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402

_EQUIPMENT_SKILL_ID = "eq_ce_shi_te_ji"
_CONTROL_SKILL_ID = "kong_zhi_bei_dong"
_THIRD_EQUIPMENT_SKILL_ID = "di_san_te_ji"
_DUMMY_EQUIPMENT_SKILL_ID = "eq_dummy_skill"
# v5.34：装备槽扩为 8 个 → 第 9 个特技才超限（解析期中文报错）。
_EQUIPMENT_SKILL_POOL = [
    _EQUIPMENT_SKILL_ID,
    _CONTROL_SKILL_ID,
    _THIRD_EQUIPMENT_SKILL_ID,
    "eq_di_si_te_ji",
    "eq_di_wu_te_ji",
    "eq_di_liu_te_ji",
    "eq_di_qi_te_ji",
    "eq_di_ba_te_ji",
    "eq_di_jiu_te_ji",
]


def _passive_def(name: str, *, attribute: str = "attack", amount: int = 25) -> dict:
    """最简 PASSIVE 触发型特技：第 2 回合起每次行动给自己 +amount 属性。"""

    return {
        "name": name,
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "conditions": {"min_round": 2},
                "actions": [
                    {
                        "type": "attribute",
                        "target": "SELF",
                        "attribute": attribute,
                        "amount": amount,
                        "duration": 1,
                        "removable": False,
                    }
                ],
            }
        ],
    }


def _assault_def(name: str = "普通突击") -> dict:
    return {
        "name": name,
        "type": "ASSAULT",
        "activation_chance": 0.5,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": "WEAPON", "coefficient": 1.2},
    }


def _battle_config(*, equipment_slots: int = 0, carried_control: bool = False) -> dict:
    """甲（装备特技持有者）对 乙（高速施加伪报）。

    - equipment_slots：挂在甲 ``equipment_skills`` 上的特技个数（0-9，
      >8 用于超限报错用例）；
    - carried_control：True 时甲额外把对照被动挂在携带槽（伪报应压制它）。
    """

    skill_library = {
        "bl_active": _assault_def(),
        # 装备特技池：前两条供普通用例挂载，其余仅超限用例引用。
        _EQUIPMENT_SKILL_ID: _passive_def("装备特技"),
        _CONTROL_SKILL_ID: _passive_def("携带被动", attribute="defense"),
        _THIRD_EQUIPMENT_SKILL_ID: _passive_def("第三特技", attribute="speed"),
        "eq_di_si_te_ji": _passive_def("第四特技", attribute="charisma"),
        "eq_di_wu_te_ji": _passive_def("第五特技", attribute="politics"),
        "eq_di_liu_te_ji": _passive_def("第六特技", attribute="attack"),
        "eq_di_qi_te_ji": _passive_def("第七特技", attribute="defense"),
        "eq_di_ba_te_ji": _passive_def("第八特技", attribute="speed"),
        "eq_di_jiu_te_ji": _passive_def("第九特技", attribute="intelligence"),
    }
    holder: dict = {
        "name": "甲",
        "position": "COMMANDER",
        "troops": 4000,
        "attack": 240,
        "defense": 160,
        "speed": 130,
        "intelligence": 95,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": "bl_active",
        "carried_skills": [],
    }
    if equipment_slots >= 1:
        holder["equipment_skills"] = list(
            _EQUIPMENT_SKILL_POOL[:equipment_slots]
        )
    if carried_control:
        holder["carried_skills"] = [_CONTROL_SKILL_ID]
    enemy = {
        "name": "乙",
        "position": "COMMANDER",
        "troops": 4000,
        "attack": 230,
        "defense": 150,
        "speed": 200,
        "intelligence": 90,
        "level": 50,
        "troop_type": "SHIELD",
        "inherent_skill": {
            "id": "bl_false_report",
            "name": "施加伪报",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SELF",
            "actions": [
                {
                    "type": "state",
                    "state_id": "false_report",
                    "target": "FIXED_ALL_ENEMIES",
                    "expires_round": 9,
                    "removable": False,
                }
            ],
        },
    }
    return {
        "battle_id": "equipment-battle-test",
        "max_rounds": 6,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": [holder]},
            {"team_id": "B", "generals": [enemy]},
        ],
    }


class EquipmentSkillParsingTests(unittest.TestCase):
    """equipment_skills 解析与校验。"""

    def test_equipment_skills_map_to_slots_3_and_4(self) -> None:
        config = _battle_config(equipment_slots=2)
        parsed = parse_config(config)
        holder = parsed.teams[0].generals[0]
        self.assertEqual(
            [(slot, spec.skill_id) for slot, spec in holder.slot_skills()],
            [(0, "bl_active"), (3, _EQUIPMENT_SKILL_ID), (4, _CONTROL_SKILL_ID)],
        )
        # skills 属性（自带 + 携带）不包含装备特技。
        self.assertEqual(
            [spec.skill_id for spec in holder.skills], ["bl_active"]
        )

    def test_equipment_skills_missing_definition_fails(self) -> None:
        config = _battle_config(equipment_slots=1)
        config["skill_library"].pop(_EQUIPMENT_SKILL_ID)
        with self.assertRaises(ConfigError) as ctx:
            parse_config(config)
        self.assertIn("未知战法", str(ctx.exception))

    def test_equipment_skills_not_counted_toward_carried_limit(self) -> None:
        # 携带槽满（2 个）+ 2 个装备特技：合法（装备特技不计上限）。
        config = _battle_config(equipment_slots=2)
        holder = config["teams"][0]["generals"][0]
        holder["carried_skills"] = [
            {
                "id": "carried_one",
                "name": "携带一",
                "type": "ACTIVE",
                "activation_chance": 0.5,
                "target": "FIXED_ALL_ENEMIES",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            },
            {
                "id": "carried_two",
                "name": "携带二",
                "type": "ACTIVE",
                "activation_chance": 0.5,
                "target": "FIXED_ALL_ENEMIES",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            },
        ]
        parsed = parse_config(config)
        self.assertEqual(len(parsed.teams[0].generals[0].carried_skills), 2)
        self.assertEqual(len(parsed.teams[0].generals[0].equipment_skills), 2)

    def test_equipment_skills_skip_duplicate_checks(self) -> None:
        # 与自带战法同 ID、两条装备特技同 ID、同队两名武将同装备特技：全部放行。
        config = _battle_config(equipment_slots=1)
        holder = config["teams"][0]["generals"][0]
        holder["inherent_skill"] = "bl_active"
        holder["equipment_skills"] = ["bl_active", "bl_active"]
        enemy = config["teams"][1]["generals"][0]
        enemy["equipment_skills"] = ["bl_active"]
        parsed = parse_config(config)
        self.assertEqual(len(parsed.teams[0].generals[0].equipment_skills), 2)
        self.assertEqual(len(parsed.teams[1].generals[0].equipment_skills), 1)

    def test_equipment_skills_default_empty(self) -> None:
        config = _battle_config()
        parsed = parse_config(config)
        self.assertEqual(parsed.teams[0].generals[0].equipment_skills, ())
        self.assertEqual(
            [slot for slot, _ in parsed.teams[0].generals[0].slot_skills()],
            [0],
        )

    def test_equipment_skills_over_eight_fails(self) -> None:
        # v5.34：引擎装备槽扩为 EQUIPMENT_1..8；第 9 个特技解析期显式拒绝
        # （中文文案，不 IndexError）。
        config = _battle_config(equipment_slots=9)
        with self.assertRaises(ConfigError) as ctx:
            parse_config(config)
        message = str(ctx.exception)
        self.assertIn("装备特技最多生效 8 个", message)
        self.assertIn("（当前 9 个）", message)
        self.assertIn("、".join(_EQUIPMENT_SKILL_POOL), message)

    def test_equipment_skills_eight_ok(self) -> None:
        # 8 个装备特技 = 上限内：合法，映射到 EQUIPMENT_1..8。
        config = _battle_config(equipment_slots=8)
        parsed = parse_config(config)
        self.assertEqual(
            [slot for slot, _ in parsed.teams[0].generals[0].slot_skills()],
            [0, 3, 4, 5, 6, 7, 8, 9, 10],
        )


class EquipmentSkillBattleTests(unittest.TestCase):
    """装备槽注册、触发生效与伪报豁免。"""

    def test_equipment_skill_registered_at_equipment_slot(self) -> None:
        battle = build_battle(
            parse_config(_battle_config(equipment_slots=2)), seed=4242
        )
        first = battle.context.skill_runtimes.get("A1", SkillSlot.EQUIPMENT_1)
        second = battle.context.skill_runtimes.get("A1", SkillSlot.EQUIPMENT_2)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertEqual(first.definition.skill_id, _EQUIPMENT_SKILL_ID)
        self.assertEqual(second.definition.skill_id, _CONTROL_SKILL_ID)
        self.assertEqual(first.skill_slot, SkillSlot.EQUIPMENT_1)
        self.assertEqual(second.skill_slot, SkillSlot.EQUIPMENT_2)

    def test_no_equipment_leaves_equipment_slots_empty(self) -> None:
        battle = build_battle(parse_config(_battle_config()), seed=4242)
        for slot in SkillSlot:
            if slot.name.startswith("EQUIPMENT_"):
                self.assertIsNone(battle.context.skill_runtimes.get("A1", slot))

    def test_equipment_skill_effective(self) -> None:
        battle = build_battle(
            parse_config(_battle_config(equipment_slots=1)), seed=4242
        )
        result = battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        # 第 2 回合起行动开始触发：发动行 + 属性修饰行。
        self.assertIn("发动特技【装备特技】", report)
        self.assertIn("武力 +25", report)
        self.assertGreaterEqual(result.rounds_completed, 2)

    def test_equipment_skill_exempt_from_false_report(self) -> None:
        # 乙（速度更高）第 1 回合即对甲施加伪报；装备特技第 2 回合起仍触发。
        battle = build_battle(
            parse_config(_battle_config(equipment_slots=1)), seed=4242
        )
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("伪报", report)
        self.assertGreaterEqual(report.count("发动特技【装备特技】"), 2)
        self.assertIn("武力 +25", report)

    def test_carried_counterpart_suppressed_by_false_report(self) -> None:
        # 对照组：同一被动挂在携带槽 → 伪报期间触发器停发（含战报提示）。
        battle = build_battle(
            parse_config(_battle_config(carried_control=True)), seed=4242
        )
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("因为甲的伪报效果，携带被动无法发动", report)
        self.assertNotIn("发动了【携带被动】", report)


def _write_min_catalog(root: Path) -> None:
    """内联最小目录（bonds / meta 必需，generals / skills 单条）。"""

    root.mkdir(parents=True, exist_ok=True)
    (root / "bonds.json").write_text('{"bonds": {}}', encoding="utf-8")
    (root / "meta.json").write_text("{}", encoding="utf-8")
    (root / "generals.json").write_text(
        json.dumps(
            {
                "general_library": {
                    "eq_gen": {
                        "name": "装备武将",
                        "troops": 5000,
                        "level": 50,
                        "base_attributes": {
                            "attack": 240.0,
                            "defense": 160.0,
                            "speed": 130.0,
                            "intelligence": 95.0,
                            "charisma": 80.0,
                            "politics": 70.0,
                        },
                        "growth": {
                            "attack": 2.0,
                            "defense": 1.5,
                            "speed": 1.2,
                            "intelligence": 0.8,
                            "charisma": 0.5,
                            "politics": 0.5,
                        },
                        "inherent_skill": "bl_active",
                    },
                    "plain_gen": {
                        "name": "普通武将",
                        "troops": 5000,
                        "level": 50,
                        "base_attributes": {
                            "attack": 200.0,
                            "defense": 150.0,
                            "speed": 120.0,
                            "intelligence": 90.0,
                            "charisma": 75.0,
                            "politics": 65.0,
                        },
                        "growth": {
                            "attack": 1.8,
                            "defense": 1.2,
                            "speed": 1.0,
                            "intelligence": 0.7,
                            "charisma": 0.4,
                            "politics": 0.4,
                        },
                    },
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (root / "skills.json").write_text(
        json.dumps(
            {
                "skill_library": {
                    "bl_active": _assault_def("目录突击"),
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _fake_state() -> dict:
    """两件装备都穿在 eq_gen 身上（武器 + 坐骑）。"""

    return {
        "schema_version": 1,
        "seq": 2,
        "items": {
            "e000001": {
                "id": "e000001",
                "name": "测试武器",
                "type": "weapon",
                "quality": "legendary",
                "attributes": {"attack": 11.27},
                "skills": [_DUMMY_EQUIPMENT_SKILL_ID, "eq_not_implemented"],
                "forge_count": 1,
                "holder": "eq_gen",
            },
            "e000002": {
                "id": "e000002",
                "name": "测试坐骑",
                "type": "mount",
                "quality": "refined",
                "attributes": {"speed": 7.5},
                "skills": [],
                "forge_count": 1,
                "holder": "eq_gen",
            },
        },
        "forge_slots": {"weapon": "e000001", "mount": "e000002"},
        "last_forge": None,
    }


def _dummy_def(skill_id: str = _DUMMY_EQUIPMENT_SKILL_ID) -> dict:
    definition = _passive_def("Dummy 特技")
    definition.update(
        {
            "id": skill_id,
            "name": "Dummy 特技",
            "description": "测试用装备特技定义",
        }
    )
    return definition


class EquipmentWebDataTests(unittest.TestCase):
    """build_battle_config 装备载荷 / 特技注入与 build_catalog 属性加成。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.data_dir = Path(self._tmp.name) / "data"
        _write_min_catalog(self.data_dir)
        self.catalog = build_catalog(data_dir=self.data_dir)

    def _patched_loaders(self, *, state, defs, skills_meta):
        skill_ids_mock = mock.patch(
            "battle_arena.web_data.item_skill_ids",
            side_effect=lambda item, holder_name=None, skills=None: [
                str(skill)
                for skill in (item.get("skills") or [])
                if skill in (defs or {})
            ],
        ).start()
        state_patcher = mock.patch(
            "battle_arena.web_data.load_state", return_value=state
        )
        defs_patcher = mock.patch(
            "battle_arena.web_data.load_skill_defs", return_value=defs or {}
        )
        skills_patcher = mock.patch(
            "battle_arena.web_data.load_skills", return_value=skills_meta or {}
        )
        for patcher in (state_patcher, defs_patcher, skills_patcher):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(mock.patch.stopall)
        return skill_ids_mock

    def test_build_battle_config_loadout_and_injects_skill(self) -> None:
        skill_ids_mock = self._patched_loaders(
            state=_fake_state(),
            defs={_DUMMY_EQUIPMENT_SKILL_ID: _dummy_def()},
            skills_meta={},
        )
        request = {
            "teams": [
                {"generals": [{"uid": "eq_gen", "troops": 5000, "level": 50}]},
                {"generals": [{"uid": "plain_gen", "troops": 5000, "level": 50}]},
            ]
        }
        built, _seed = build_battle_config(request, catalog=self.catalog)
        holder = built["teams"][0]["generals"][0]
        plain = built["teams"][1]["generals"][0]

        # v5.35（装备阶段）：面板保持白值（装备加成改为逐件清单传给
        # builder）。50 级面板：武力 240 + 2.0×49 = 338；速度 130 + 1.2×49
        # = 188.8。
        self.assertAlmostEqual(holder["attack"], 338.0, places=2)
        self.assertAlmostEqual(holder["speed"], 188.8, places=2)
        # 未穿戴者无任何装备键。
        self.assertNotIn("equipment_skills", plain)
        self.assertNotIn("equipment_loadout", plain)
        self.assertAlmostEqual(plain["attack"], 288.2, places=2)

        # 特技注入：只写定义文件里存在的 id，定义原样进 skill_library。
        self.assertEqual(holder["equipment_skills"], [_DUMMY_EQUIPMENT_SKILL_ID])
        self.assertIn(_DUMMY_EQUIPMENT_SKILL_ID, built["skill_library"])
        self.assertEqual(
            built["skill_library"][_DUMMY_EQUIPMENT_SKILL_ID], _dummy_def()
        )

        # 装备载荷清单：逐件（uid、装备名、非零白值属性、挂载特技）。
        self.assertEqual(
            holder["equipment_loadout"],
            [
                {
                    "item_id": "e000001",
                    "item_name": "测试武器",
                    "attributes": {"attack": 11.27},
                    "skills": [_DUMMY_EQUIPMENT_SKILL_ID],
                },
                {
                    "item_id": "e000002",
                    "item_name": "测试坐骑",
                    "attributes": {"speed": 7.5},
                    "skills": [],
                },
            ],
        )

        # 契约调用：特技收集带 holder_name（武将名）。
        self.assertEqual(
            skill_ids_mock.call_args.kwargs.get("holder_name"), "装备武将"
        )

    def test_build_battle_config_without_defs_writes_no_equipment_skills(self) -> None:
        # 特技未实装（defs 不含该 id）→ 属性清单照常输出，但不写
        # equipment_skills。
        self._patched_loaders(state=_fake_state(), defs={}, skills_meta={})
        request = {
            "teams": [
                {"generals": [{"uid": "eq_gen", "troops": 5000, "level": 50}]},
                {"generals": [{"uid": "plain_gen", "troops": 5000, "level": 50}]},
            ]
        }
        built, _seed = build_battle_config(request, catalog=self.catalog)
        holder = built["teams"][0]["generals"][0]
        self.assertNotIn("equipment_skills", holder)
        self.assertNotIn(_DUMMY_EQUIPMENT_SKILL_ID, built["skill_library"])
        self.assertAlmostEqual(holder["attack"], 338.0, places=2)
        self.assertEqual(
            holder["equipment_loadout"],
            [
                {
                    "item_id": "e000001",
                    "item_name": "测试武器",
                    "attributes": {"attack": 11.27},
                    "skills": [],
                },
                {
                    "item_id": "e000002",
                    "item_name": "测试坐骑",
                    "attributes": {"speed": 7.5},
                    "skills": [],
                },
            ],
        )

    def test_empty_state_builds_config_without_equipment_keys(self) -> None:
        self._patched_loaders(
            state={
                "schema_version": 1,
                "seq": 0,
                "items": {},
                "forge_slots": {
                    "weapon": None,
                    "armor": None,
                    "mount": None,
                    "treasure": None,
                },
                "last_forge": None,
            },
            defs={},
            skills_meta={},
        )
        request = {
            "teams": [
                {"generals": [{"uid": "eq_gen", "troops": 5000, "level": 50}]},
                {"generals": [{"uid": "plain_gen", "troops": 5000, "level": 50}]},
            ]
        }
        built, _seed = build_battle_config(request, catalog=self.catalog)
        for team in built["teams"]:
            for general in team["generals"]:
                self.assertNotIn("equipment_skills", general)
        self.assertAlmostEqual(
            built["teams"][0]["generals"][0]["attack"], 338.0, places=2
        )

    def test_build_catalog_adds_equipment_bonuses(self) -> None:
        self._patched_loaders(
            state=_fake_state(), defs={}, skills_meta={}
        )
        catalog = build_catalog(data_dir=self.data_dir)
        holder = catalog.generals_by_uid["eq_gen"]
        plain = catalog.generals_by_uid["plain_gen"]
        self.assertAlmostEqual(holder["equipment_bonuses"]["attack"], 11.27, places=2)
        self.assertAlmostEqual(holder["equipment_bonuses"]["speed"], 7.5, places=2)
        for key in ("defense", "intelligence", "charisma", "politics"):
            self.assertEqual(holder["equipment_bonuses"][key], 0.0)
        self.assertEqual(
            set(holder["equipment_bonuses"]), set(_SIX_KEYS)
        )
        self.assertEqual(
            plain["equipment_bonuses"], {key: 0.0 for key in _SIX_KEYS}
        )

    def test_build_catalog_without_state_writes_zero_bonuses(self) -> None:
        # 不打桩（真实模块 / 内存桩读临时目录都不存在装备文件）→ 全 0。
        catalog = build_catalog(data_dir=self.data_dir)
        for general in catalog.generals:
            self.assertEqual(
                general["equipment_bonuses"], {key: 0.0 for key in _SIX_KEYS}
            )

    def test_attribute_sum_rounds_to_two_decimals(self) -> None:
        # v5.35（装备阶段）：面板保持白值（310.7）；装备加成 26.4 改传逐件
        # 清单（两位小数，不是 26.399999…）。
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            _write_min_catalog(data_dir)
            # eq_gen 50 级基础武力 = 212.7 + 2.0 × 49 = 310.7。
            generals_doc = json.loads(
                (data_dir / "generals.json").read_text(encoding="utf-8")
            )
            generals_doc["general_library"]["eq_gen"]["base_attributes"][
                "attack"
            ] = 212.7
            (data_dir / "generals.json").write_text(
                json.dumps(generals_doc, ensure_ascii=False),
                encoding="utf-8",
            )
            catalog = build_catalog(data_dir=data_dir)
            state = {
                "schema_version": 1,
                "seq": 1,
                "items": {
                    "e000009": {
                        "id": "e000009",
                        "name": "方天画戟",
                        "type": "weapon",
                        "quality": "legendary",
                        "attributes": {"attack": 26.4},
                        "skills": [],
                        "forge_count": 1,
                        "holder": "eq_gen",
                    }
                },
                "forge_slots": {
                    "weapon": "e000009",
                    "armor": None,
                    "mount": None,
                    "treasure": None,
                },
                "last_forge": None,
            }
            self._patched_loaders(state=state, defs={}, skills_meta={})
            request = {
                "teams": [
                    {
                        "generals": [
                            {"uid": "eq_gen", "troops": 5000, "level": 50}
                        ]
                    },
                    {
                        "generals": [
                            {"uid": "plain_gen", "troops": 5000, "level": 50}
                        ]
                    },
                ]
            }
            built, _seed = build_battle_config(request, catalog=catalog)
            holder = built["teams"][0]["generals"][0]
            self.assertEqual(holder["attack"], 310.7)
            # v5.39（P1 武器种类·返工）：归类目录按 catalog.data_dir 读取，
            # 本夹具的临时目录没有 equipment_catalog.json → 降级空表，
            # 条目不带 weapon_kind 键（与特技定义同源的一致语义）。
            self.assertEqual(
                holder["equipment_loadout"],
                [
                    {
                        "item_id": "e000009",
                        "item_name": "方天画戟",
                        "attributes": {"attack": 26.4},
                        "skills": [],
                    }
                ],
            )

    def test_build_battle_config_over_eight_ids_fails(self) -> None:
        # web_data 路径：可挂载特技 id 收集到 9 个 → 中文 ConfigError
        # （v5.34 装备槽扩为 8 个，保护 builder 的槽位表，避免深层
        # IndexError；正常数据到不了）。
        ids = [f"eq_jia_{number}" for number in range(1, 10)]
        defs = {skill_id: _dummy_def(skill_id) for skill_id in ids}
        state = {
            "schema_version": 1,
            "seq": 1,
            "items": {
                "e000001": {
                    "id": "e000001",
                    "name": "超限武器",
                    "type": "weapon",
                    "quality": "legendary",
                    "attributes": {"attack": 5.0},
                    "skills": list(ids),
                    "forge_count": 1,
                    "holder": "eq_gen",
                }
            },
            "forge_slots": {"weapon": "e000001", "armor": None, "mount": None, "treasure": None},
            "last_forge": None,
        }
        self._patched_loaders(state=state, defs=defs, skills_meta={})
        request = {
            "teams": [
                {"generals": [{"uid": "eq_gen", "troops": 5000, "level": 50}]},
                {"generals": [{"uid": "plain_gen", "troops": 5000, "level": 50}]},
            ]
        }
        with self.assertRaises(ConfigError) as ctx:
            build_battle_config(request, catalog=self.catalog)
        message = str(ctx.exception)
        self.assertIn("装备特技最多生效 8 个", message)
        self.assertIn("（当前 9 个）", message)
        self.assertIn("、".join(ids), message)


class NoEquipmentParityTests(unittest.TestCase):
    """无装备时战斗输出与「去掉 equipment_skills 字段」逐字节一致。"""

    def test_battle_output_identical_without_equipment_field(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            _write_min_catalog(data_dir)
            catalog = build_catalog(data_dir=data_dir)
            request = {
                "teams": [
                    {
                        "generals": [
                            {"uid": "eq_gen", "troops": 4000, "level": 50}
                        ]
                    },
                    {
                        "generals": [
                            {"uid": "plain_gen", "troops": 4000, "level": 50}
                        ]
                    },
                ]
            }
            built, _seed = build_battle_config(request, catalog=catalog)
            stripped = copy.deepcopy(built)
            for team in stripped["teams"]:
                for general in team["generals"]:
                    general.pop("equipment_skills", None)
            self.assertEqual(built, stripped)

            first = simulate(built, seed=4242)
            second = simulate(stripped, seed=4242)
            self.assertEqual(
                first.report_text, second.report_text
            )
            self.assertEqual(
                first.report_text_simple, second.report_text_simple
            )
            self.assertEqual(first.winner_team_id, second.winner_team_id)
            self.assertEqual(first.final_troops, second.final_troops)
            self.assertEqual(first.stats, second.stats)
            # 双跑自洽（固定种子同配置结果完全一致）。
            third = simulate(built, seed=4242)
            self.assertEqual(first.report_text, third.report_text)


if __name__ == "__main__":
    unittest.main()

# -*- coding:utf-8 -*-
"""装备特技第一批引擎定义测试（v5.33 任务包 F）。

被测数据：``data/equipment_skill_defs.json``（疾驰 / 突进 / 护主 / 出奇 /
活力五条 PASSIVE 定义，id / name / description 逐字取自
``data/equipment_skills.json``）。v5.34 起 ``load_skill_defs()`` 会把同目录
``equipment_skill_defs_batch*.json``（其他批次）一并合并进来，本测试对
合并结果的断言只针对首批五条。

覆盖：
- 定义文件自检：首批五条都在合并结果里（主文件本身仍恰好五个 id）、
  元数据逐字一致、全部 PASSIVE、动作 ``removable: false``、
  ``parse_skill_spec`` 逐条可解析；
- 疾驰 / 突进 / 护主 / 出奇：战前施加 ``attribute``（flat +25，
  ``duration: 2``）——第 1、2 回合属性 +25、第 3 回合（持有者行动开始
  到期，先驱突击 / 守望相助同口径）回落到基础值；
- 活力：战前施加 ``attribute``（``mode: percent`` 0.05，``duration: 99``）
  ——v4.87 口径施加时刻按实时属性换算，整场统率 +5%（基础 200 → 210）；
- 伪报在场时装备特技加成照常生效（装备槽豁免，对照见
  ``tests.test_equipment_battle``）；
- 不带 ``equipment_skills`` 与去掉该字段的配置输出逐字节一致；
- 端到端：``equipment.item_skill_ids`` 收集 id → 挂载生效；武将专属
  过滤反例（内存构造元数据，不改真实文件）。

测试只读随库数据文件作为参照，战斗配置全部内联，不读写用户数据。
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import scaling  # noqa: E402
from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from battle_arena.equipment import item_skill_ids, load_skills, load_skill_defs  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_definition import SkillType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402

DEFS = load_skill_defs()
META = load_skills()

# (特技 id, 属性键， 引擎属性名， 战报加成文案)
FLAT_SKILLS = [
    ("eq_chi_ji", "speed", "SPEED", "速度 +25"),
    ("eq_tu_jin", "attack", "ATTACK", "武力 +25"),
    ("eq_hu_zhu", "defense", "DEFENSE", "统率 +25"),
    ("eq_chu_qi", "intelligence", "INTELLIGENCE", "智力 +25"),
]
EXPECTED_IDS = {skill_id for skill_id, *_ in FLAT_SKILLS} | {"eq_huo_li"}

_ATTRIBUTE_KEYS = {
    "speed": "SPEED",
    "attack": "ATTACK",
    "defense": "DEFENSE",
    "intelligence": "INTELLIGENCE",
}


def _assault_def(name: str = "普通突击") -> dict:
    return {
        "name": name,
        "type": "ASSAULT",
        "activation_chance": 0.5,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": "WEAPON", "coefficient": 1.2},
    }


def _general(
    name,
    *,
    speed,
    defense=200,
    equipment_skills=None,
    inherent_skill="bl_active",
):
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": 4000,
        "attack": 240,
        "defense": defense,
        "speed": speed,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": inherent_skill,
        "carried_skills": [],
    }
    if equipment_skills is not None:
        general["equipment_skills"] = list(equipment_skills)
    return general


def _battle_config(*, skill_ids, enemy_speed=120, max_rounds=3, enemy_inherent=None):
    """甲（装备特技持有者，速度 130）对 乙（默认无战法、速度 120）。"""

    skill_library = {"bl_active": _assault_def()}
    skill_library.update(DEFS)
    enemy_inherent_id = None
    if enemy_inherent is not None:
        enemy_inherent_id = enemy_inherent["id"]
        skill_library[enemy_inherent_id] = enemy_inherent
    return {
        "battle_id": "equipment-skills-batch1-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {
                "team_id": "A",
                "generals": [_general("甲", speed=130, equipment_skills=skill_ids)],
            },
            {
                "team_id": "B",
                "generals": [
                    _general("乙", speed=enemy_speed, inherent_skill=enemy_inherent_id)
                ],
            },
        ],
    }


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


def _run_with_and_without(skill_id, engine_attribute):
    def run(config):
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        return battle, _snapshot_per_round(battle, holder, engine_attribute)

    with_config = _battle_config(skill_ids=[skill_id])
    without_config = _battle_config(skill_ids=[])
    without_config["skill_library"] = {
        key: value
        for key, value in without_config["skill_library"].items()
        if key != skill_id
    }
    with_battle, with_values = run(with_config)
    without_battle, without_values = run(without_config)
    return with_battle, without_values, with_values


class DefsFileTests(unittest.TestCase):
    """定义文件自检：形状、元数据逐字一致、可解析。"""

    def test_batch1_ids_in_merged_defs(self) -> None:
        # v5.34 分批加载：``load_skill_defs()`` 会合并真实目录里其他子代理
        # 的 batch 文件，不再恰好五个 id——本批只断言「首批五条都在合并
        # 结果里，且主文件本身仍恰好是这五个 id、逐字一致」。
        self.assertTrue(
            EXPECTED_IDS <= set(DEFS),
            f"合并定义缺少首批 id：{sorted(EXPECTED_IDS - set(DEFS))}",
        )
        main_defs = json.loads(
            (ROOT / "data" / "equipment_skill_defs.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(set(main_defs), EXPECTED_IDS)

    def test_name_and_description_match_metadata_verbatim(self) -> None:
        for skill_id in EXPECTED_IDS:
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            self.assertEqual(DEFS[skill_id]["id"], skill_id)
            self.assertEqual(DEFS[skill_id]["name"], entry["name"])
            self.assertEqual(DEFS[skill_id]["description"], entry["description"])
            # 元数据口径：kind=skill 且已实装（定义文件存在即链路可通）。
            self.assertEqual(entry["effect"], {"kind": "skill"})
            self.assertTrue(entry["implemented"])

    def test_all_passive_with_single_pre_battle_trigger(self) -> None:
        # v5.34：只校验首批五条（合并结果里还有其他批次的定义）。
        for skill_id in sorted(EXPECTED_IDS):
            definition = DEFS[skill_id]
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            self.assertEqual(definition["activation_chance"], 1.0, skill_id)
            triggers = definition["triggers"]
            self.assertEqual(len(triggers), 1, skill_id)
            self.assertEqual(triggers[0]["event"], "PRE_BATTLE_SKILL", skill_id)
            self.assertEqual(triggers[0]["chance"], 1.0, skill_id)

    def test_flat_buffs_shape(self) -> None:
        for skill_id, attribute, _, _ in FLAT_SKILLS:
            action = DEFS[skill_id]["triggers"][0]["actions"][0]
            self.assertEqual(
                action,
                {
                    "type": "attribute",
                    "target": "SELF",
                    "attribute": attribute,
                    "mode": "flat",
                    "amount": 25,
                    "duration": 2,
                    "removable": False,
                },
                skill_id,
            )

    def test_huo_li_percent_shape(self) -> None:
        action = DEFS["eq_huo_li"]["triggers"][0]["actions"][0]
        self.assertEqual(
            action,
            {
                "type": "attribute",
                "target": "SELF",
                "attribute": "defense",
                "mode": "percent",
                "amount": 0.05,
                "duration": 99,
                "removable": False,
            },
        )

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in EXPECTED_IDS:
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_definitions_register_at_equipment_slot_as_passive(self) -> None:
        battle = build_battle(
            parse_config(_battle_config(skill_ids=["eq_chi_ji"])), seed=4242
        )
        runtime = battle.context.skill_runtimes.get("A1", SkillSlot.EQUIPMENT_1)
        self.assertIsNotNone(runtime)
        self.assertEqual(runtime.definition.skill_id, "eq_chi_ji")
        self.assertEqual(runtime.definition.skill_type, SkillType.PASSIVE)
        self.assertEqual(runtime.skill_slot, SkillSlot.EQUIPMENT_1)


class FlatBuffBattleTests(unittest.TestCase):
    """疾驰 / 突进 / 护主 / 出奇：第 1、2 回合 +25，第 3 回合回落。"""

    def test_buff_first_two_rounds_then_falls_back(self) -> None:
        for skill_id, attribute, engine_attribute, report_line in FLAT_SKILLS:
            with self.subTest(skill=skill_id):
                battle, base_values, buffed_values = _run_with_and_without(
                    skill_id, engine_attribute
                )
                self.assertEqual(len(base_values), 3, "持有者三回合都有行动")
                self.assertEqual(len(buffed_values), 3)
                for round_index in (0, 1):
                    self.assertAlmostEqual(
                        buffed_values[round_index],
                        base_values[round_index] + 25,
                        delta=1e-6,
                        msg=f"{skill_id} 第 {round_index + 1} 回合 {attribute} +25",
                    )
                self.assertAlmostEqual(
                    buffed_values[2],
                    base_values[2],
                    delta=1e-6,
                    msg=f"{skill_id} 第 3 回合回落到基础值",
                )
                # 战报：战前发动行（v5.35 装备特技句式「发动特技」，效果
                # 并入同一行）。
                report = render_report(
                    battle.context, battle.scheduler.records
                )
                name = DEFS[skill_id]["name"]
                self.assertIn(f"发动特技【{name}】", report)
                self.assertIn(report_line, report)

    def test_false_report_does_not_strip_equipment_buff(self) -> None:
        # 乙（速度 200）战前被动先给甲挂伪报（expires_round 9），
        # 装备特技加成照常生效（装备槽豁免；对照：携带槽同型被动被压制，
        # 见 tests/test_equipment_battle.py）。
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
        config = _battle_config(
            skill_ids=["eq_chi_ji"],
            enemy_speed=200,
            enemy_inherent=false_report_skill,
        )
        battle = build_battle(parse_config(config), seed=4242)
        holder = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder, "SPEED")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("伪报", report)
        self.assertIn("发动特技【疾驰】", report)
        self.assertIn("速度 +25", report)
        self.assertAlmostEqual(values[0], 130 + 25, delta=1e-6)
        self.assertAlmostEqual(values[1], 130 + 25, delta=1e-6)
        self.assertAlmostEqual(values[2], 130, delta=1e-6)


class HuoLiBattleTests(unittest.TestCase):
    """活力：整场战斗统率提高 5%（施加时刻实时属性换算，200 → 210）。"""

    def test_whole_battle_five_percent_defense(self) -> None:
        battle = build_battle(
            parse_config(_battle_config(skill_ids=["eq_huo_li"])), seed=4242
        )
        holder = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder, "DEFENSE")
        self.assertEqual(len(values), 3)
        for round_index, value in enumerate(values):
            self.assertAlmostEqual(
                value,
                210.0,
                delta=1e-6,
                msg=f"活力第 {round_index + 1} 回合统率应为 210",
            )
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【活力】", report)
        # percent 施加按 v4.87 在施加时刻换算：战报记录换算结果 200 → 210。
        self.assertIn("统率 提高当前值（200）的5.0%（200.0 → 210.0）", report)


class NoEquipmentParityTests(unittest.TestCase):
    """无装备特技时：带空 equipment_skills 与去掉该字段逐字节一致。"""

    def test_empty_equipment_skills_output_identical(self) -> None:
        with_field = _battle_config(skill_ids=[])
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


class EndToEndCollectionTests(unittest.TestCase):
    """equipment.item_skill_ids 收集 → 挂载生效；武将专属过滤反例。"""

    def test_item_skill_ids_collects_and_mount_takes_effect(self) -> None:
        item = {
            "id": "e000001",
            "name": "赤兔",
            "type": "mount",
            "quality": "legendary",
            "attributes": {},
            "skills": ["eq_chi_ji"],
        }
        collected = item_skill_ids(item, holder_name="甲", skills=META)
        self.assertEqual(collected, ["eq_chi_ji"])
        battle = build_battle(
            parse_config(_battle_config(skill_ids=collected)), seed=4242
        )
        holder = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder, "SPEED")
        self.assertAlmostEqual(values[0], 130 + 25, delta=1e-6)
        self.assertAlmostEqual(values[1], 130 + 25, delta=1e-6)
        self.assertAlmostEqual(values[2], 130, delta=1e-6)

    def test_general_exclusive_meta_filtered_by_holder_name(self) -> None:
        # 内存里把武将专属元数据临时构造成 kind=skill（不改真实文件）：
        # 穿戴者名字不在 generals 里 → 不收集、不生效。
        entry = copy.deepcopy(META["eq_wu_sheng"])  # 武圣：武将专属（关羽）
        self.assertEqual(entry["generals"], ["关羽"])
        entry["effect"] = {"kind": "skill"}
        entry["implemented"] = True
        skills = {"eq_wu_sheng": entry}
        item = {"id": "e000002", "skills": ["eq_wu_sheng"]}
        self.assertEqual(item_skill_ids(item, holder_name="张辽", skills=skills), [])
        self.assertEqual(item_skill_ids(item, holder_name=None, skills=skills), [])
        self.assertEqual(
            item_skill_ids(item, holder_name="关羽", skills=skills),
            ["eq_wu_sheng"],
        )
        # 真实元数据（kind=none、未实装）即使名字匹配也不收集。
        # （武圣自 v5.34 起已实装；奸雄自 v5.35 翻转起也已实装——
        # 改用全库唯一仍未实装的「好学」验证未实装不收集。）
        self.assertEqual(META["eq_hao_xue"]["implemented"], False)
        self.assertEqual(
            item_skill_ids({"id": "e000003", "skills": ["eq_hao_xue"]}, holder_name="曹操", skills=META),
            [],
        )


if __name__ == "__main__":
    unittest.main()

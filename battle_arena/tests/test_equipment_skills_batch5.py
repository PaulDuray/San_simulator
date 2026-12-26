# -*- coding:utf-8 -*-
"""装备特技 C3 包（受击与回合触发，14 条）引擎定义测试（v5.34）。

被测数据：``data/equipment_skill_defs_batch5.json``——逆鳞 / 妖气 / 刚毅 /
躲闪 / 忍让 / 忠诚 / 佳人 / 周旋 / 机谋 / 治军 / 踔厉 / 酣战 / 御策 / 鏖兵
十四条 PASSIVE，id / name / description 逐字取自
``data/equipment_skills.json``。

计划内两条本版不实装（定义文件刻意不含，详见包报告）：
- ``eq_chong_zhen`` 冲阵、``eq_cai_ta`` 踩踏——「使目标损失兵力（损失量为
  速度的 N%）」是固定兵力损失而非伤害，引擎没有可从 JSON 表达的直接扣兵
  动作（``DIRECT_TROOP_LOSS`` 仅由伤害分担内部发布），本版去掉。

覆盖：
- 定义文件自检：键 = id、14 条、元数据逐字一致、全部 PASSIVE、
  ``parse_skill_spec`` 逐条可解析、attribute 动作一律 ``removable: false``、
  无施加到敌军的负面状态；
- ``web_data.load_skill_defs`` 打桩点可注入 batch5 定义（真实战斗装配不
  依赖分批加载器：战斗配置把定义直接并进 ``skill_library``，每名武将最多
  挂 2 个装备特技，兼容 2/8 两种槽位上限）；
- 每条特技的生效数值 / 不触发面 / 叠层与回合边界 / 战报行文案。

概率未中面用固定种子断言（种子固定即确定性）：逆鳞 3%（触发 seed=4 /
未触发 seed=7）、躲闪 6%（触发 seed=4 / 未触发 seed=1）、佳人 25%
（触发 seed=3 / 未触发 seed=1）、机谋 6% 掷骰（掷中 seed=31 / 未中
seed=1）。

测试只读随库数据文件作为参照，战斗配置全部内联，不读写用户数据。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import scaling  # noqa: E402
from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from battle_arena.equipment import load_skills  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402
from sgs_v2.battle_core.treatment_formula import TreatmentFormulaSystem  # noqa: E402

BATCH5_PATH = ROOT / "data" / "equipment_skill_defs_batch5.json"
DEFS = json.loads(BATCH5_PATH.read_text(encoding="utf-8"))
META = load_skills()

EXPECTED_IDS = frozenset(
    {
        "eq_ni_lin",
        "eq_yao_qi",
        "eq_gang_yi",
        "eq_duo_shan",
        "eq_ren_rang",
        "eq_zhong_cheng",
        "eq_jia_ren",
        "eq_zhou_xuan",
        "eq_ji_mou",
        "eq_zhi_jun",
        "eq_chuo_li",
        "eq_han_zhan",
        "eq_yu_ce",
        "eq_ao_bing",
    }
)
# 计划内有、本版未实装（缺「直接损失兵力」动作），见模块 docstring 与包报告。
DROPPED_IDS = ("eq_chong_zhen", "eq_cai_ta")

COMBAT_ATTRIBUTES = ("ATTACK", "DEFENSE", "INTELLIGENCE", "SPEED")


def _assault_def(name: str = "普通突击") -> dict:
    return {
        "id": "bl_active",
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
    troops=500000,
    attack=240,
    defense=200,
    intelligence=100,
    inherent_skill="bl_active",
    carried_skills=None,
    equipment_skills=None,
):
    general = {
        "name": name,
        "position": "COMMANDER",
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": inherent_skill,
        "carried_skills": list(carried_skills or []),
    }
    if equipment_skills is not None:
        general["equipment_skills"] = list(equipment_skills)
    return general


def _battle_config(
    *,
    holder_equipment=(),
    holder=None,
    enemy=None,
    max_rounds=3,
    extra_library=None,
    holder_inherent="bl_active",
    enemy_inherent="bl_active",
):
    """甲（装备特技持有者）对 乙，双方各一名，配置全部内联。"""

    skill_library = {"bl_active": _assault_def()}
    skill_library.update(DEFS)
    if extra_library:
        skill_library.update(extra_library)
    holder = holder or _general(
        "甲", speed=130, inherent_skill=holder_inherent,
        equipment_skills=list(holder_equipment),
    )
    enemy = enemy or _general("乙", speed=120, inherent_skill=enemy_inherent)
    return {
        "battle_id": "equipment-skills-batch5-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": [holder]},
            {"team_id": "B", "generals": [enemy]},
        ],
    }


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _snapshot_per_round(battle, unit, engine_attribute):
    """订阅 UNIT_ACTION_ENDED，按该单位行动结束快照一项实时属性。"""

    values = []

    def on_action_ended(event):
        if event.actor_id == unit.unit_id:
            values.append(
                (
                    event.round_no,
                    scaling.unit_attribute_value(battle.context, unit, engine_attribute),
                )
            )

    battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, on_action_ended)
    battle.run()
    return values


def _snapshot_combat_per_round(battle, unit):
    """同上，但一次快照四项战斗属性（踔厉用）。"""

    values = []

    def on_action_ended(event):
        if event.actor_id == unit.unit_id:
            values.append(
                (
                    event.round_no,
                    tuple(
                        scaling.unit_attribute_value(battle.context, unit, attribute)
                        for attribute in COMBAT_ATTRIBUTES
                    ),
                )
            )

    battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, on_action_ended)
    battle.run()
    return values


def _collect_state_events(battle, state_id):
    """收集指定状态的 STATE_APPLIED / STATE_EXPIRED 回合号。"""

    applied, expired, extra = [], [], []

    def on_applied(event):
        if (event.payload or {}).get("state_id") == state_id:
            applied.append(event.round_no)
            extra.append(event.payload or {})

    def on_expired(event):
        if (event.payload or {}).get("state_id") == state_id:
            expired.append(event.round_no)

    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
    battle.context.event_bus.subscribe(EventType.STATE_EXPIRED, on_expired)
    return applied, expired, extra


def _multi_attack_passive(n_hits):
    """乙方行动开始额外普攻 n 次的探针被动（制造多次受击 / 甲多次普攻）。"""

    return {
        "id": "probe_multi_attack",
        "name": "连击探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [{"type": "normal_attack"} for _ in range(n_hits)],
            }
        ],
    }


def _big_hit_passive(coefficient, *, max_fires=1):
    """乙方行动开始一次无视防御大击的探针被动（把甲打到目标兵力比）。"""

    return {
        "id": "probe_big_hit",
        "name": "重击探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "max_fires": max_fires,
                "actions": [
                    {
                        "type": "damage",
                        "damage_type": "WEAPON",
                        "coefficient": coefficient,
                        "ignore_defense": True,
                        "target": "FIXED_ALL_ENEMIES",
                    }
                ],
            }
        ],
    }


def _report_of(battle):
    return render_report(battle.context, battle.scheduler.records)


class DefsFileTests(unittest.TestCase):
    """定义文件自检：键 = id、元数据逐字一致、全部 PASSIVE、可解析。"""

    def test_exactly_expected_ids_without_dropped(self) -> None:
        self.assertEqual(set(DEFS), set(EXPECTED_IDS))
        for skill_id in DROPPED_IDS:
            # 冲阵 / 踩踏：缺「直接损失兵力」动作，本版不实装。
            self.assertNotIn(skill_id, DEFS, skill_id)

    def test_key_equals_id_and_metadata_verbatim(self) -> None:
        for skill_id, definition in DEFS.items():
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            self.assertEqual(definition["id"], skill_id, skill_id)
            self.assertEqual(definition["name"], entry["name"], skill_id)
            self.assertEqual(definition["description"], entry["description"], skill_id)

    def test_all_passive_self_with_full_activation(self) -> None:
        for skill_id, definition in DEFS.items():
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            self.assertEqual(definition["activation_chance"], 1.0, skill_id)
            self.assertIsInstance(definition["triggers"], list, skill_id)

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in EXPECTED_IDS:
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_attribute_actions_declare_removable_false(self) -> None:
        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "attribute":
                    self.assertIs(node.get("removable"), False, node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(DEFS)

    def test_no_state_action_targets_enemies(self) -> None:
        # 本包 14 条全部是自身增益 / 自身机制，没有施加到敌军的负面状态。
        def walk(node):
            if isinstance(node, dict):
                if node.get("type") == "state":
                    self.assertEqual(node.get("target", "SELF"), "SELF", node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(DEFS)

    def test_jimou_removable_roll_matches_description(self) -> None:
        # 机谋：自身施加的负面状态 6% 变为不可清除（功不唐捐同款战法级键）。
        self.assertEqual(
            DEFS["eq_ji_mou"]["removable_roll"],
            {"side": "debuff", "chance": 0.06},
        )

    def test_web_data_load_skill_defs_patch_point_accepts_batch_defs(self) -> None:
        # 注入点契约（契约 3.2）：web_data 按 load_skill_defs 取定义；
        # 本包测试与装配不依赖合并加载器，打桩即可替换。
        from battle_arena import web_data

        with mock.patch(
            "battle_arena.web_data.load_skill_defs", return_value=DEFS
        ) as patched:
            self.assertIs(web_data.load_skill_defs(data_dir=None), DEFS)
        self.assertEqual(patched.call_count, 1)

    def test_definitions_register_at_equipment_slot(self) -> None:
        battle = build_battle(
            parse_config(_battle_config(holder_equipment=["eq_yu_ce"])), seed=1
        )
        runtime = battle.context.skill_runtimes.get("A1", SkillSlot.EQUIPMENT_1)
        self.assertIsNotNone(runtime)
        self.assertEqual(runtime.definition.skill_id, "eq_yu_ce")


class NiLinTests(unittest.TestCase):
    """逆鳞：受到伤害 3% → 10% 会心 2 回合，可叠加 2 次（instance 叠层）。"""

    def test_proc_gain_critical_chance_stacks_capped(self) -> None:
        extra = {"probe_multi_attack": _multi_attack_passive(5)}
        holder = _general(
            "甲", speed=200, defense=900, equipment_skills=["eq_ni_lin"]
        )
        enemy = _general(
            "乙", speed=120, troops=500000, attack=10, defense=100,
            inherent_skill="probe_multi_attack",
        )
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=8, extra_library=extra,
            )),
            seed=4,
        )
        holder_unit = _unit(battle, "甲")
        applied, expired, _ = _collect_state_events(battle, "critical")
        concurrent = []

        def on_applied(event):
            instances = battle.context.states.find(
                owner_id=holder_unit.unit_id, state_id="critical"
            )
            concurrent.append(len(instances))
            for instance in instances:
                chance = getattr(instance.runtime_params, "chance", None)
                self.assertAlmostEqual(chance, 0.1, places=9)

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()

        self.assertEqual(applied, [1, 3], "seed=4：第 1、3 回合各中一次 3%")
        for count in concurrent:
            self.assertLessEqual(count, 2, "会心同时最多 2 层")
        self.assertGreaterEqual(len(expired), 1, "第 1 次会心 2 回合后到期")
        report = _report_of(battle)
        self.assertIn("由于甲的【逆鳞】的作用，甲 获得状态【会心】", report)

    def test_no_proc_keeps_no_critical(self) -> None:
        extra = {"probe_multi_attack": _multi_attack_passive(5)}
        holder = _general(
            "甲", speed=200, defense=900, equipment_skills=["eq_ni_lin"]
        )
        enemy = _general(
            "乙", speed=120, troops=500000, attack=10, defense=100,
            inherent_skill="probe_multi_attack",
        )
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=8, extra_library=extra,
            )),
            seed=7,
        )
        applied, _, _ = _collect_state_events(battle, "critical")
        battle.run()
        self.assertEqual(applied, [], "seed=7：3% 全部未中")
        self.assertNotIn("获得状态【会心】", _report_of(battle))


class YaoQiTests(unittest.TestCase):
    """妖气：普通攻击后恢复（回复率 10%，治疗公式内置读智力）。"""

    def test_heal_after_own_normal_attack(self) -> None:
        holder = _general(
            "甲", speed=120, troops=100000, defense=300,
            equipment_skills=["eq_yao_qi"],
        )
        enemy = _general("乙", speed=200, attack=3000, defense=100)
        battle = build_battle(
            parse_config(_battle_config(holder=holder, enemy=enemy, max_rounds=2)),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        recoveries = []
        pre_action_troops = {}

        def on_action_started(event):
            if event.actor_id == holder_unit.unit_id:
                pre_action_troops[event.round_no] = int(holder_unit.troops)

        def on_recovered(event):
            payload = event.payload or {}
            if payload.get("target_id") == holder_unit.unit_id:
                recoveries.append((event.round_no, int(payload.get("actual_recovery", 0))))

        battle.context.event_bus.subscribe(EventType.UNIT_ACTION_STARTED, on_action_started)
        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_recovered)
        battle.run()

        self.assertTrue(recoveries, "妖气应在自己普攻后治疗")
        formula = TreatmentFormulaSystem()
        for round_no, actual in recoveries:
            troops_before = pre_action_troops[round_no]
            expected = formula.calculate(
                rate=0.1,
                source_troops=troops_before,
                source_attribute=scaling.unit_attribute_value(
                    battle.context, holder_unit, "INTELLIGENCE"
                ),
            ).nominal_recovery
            self.assertGreater(
                int(holder_unit.max_troops) - troops_before, expected,
                "缺口远大于回复量，不应被缺兵截断",
            )
            self.assertEqual(actual, expected, f"第 {round_no} 回合回复 10% 治疗率公式值")
        report = _report_of(battle)
        first_round, first_amount = recoveries[0]
        self.assertIn(f"恢复 {first_amount} 兵力（来源 甲，妖气）", report)

    def test_evaded_normal_attack_triggers_no_heal(self) -> None:
        evasion_passive = {
            "id": "probe_evasion",
            "name": "规避探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "evasion",
                            "target": "SELF",
                            "effect_chance": 1.0,
                            "duration": 99,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        holder = _general(
            "甲", speed=120, troops=100000, defense=300,
            equipment_skills=["eq_yao_qi"],
        )
        enemy = _general(
            "乙", speed=200, attack=3000, defense=100, inherent_skill="probe_evasion"
        )
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=2,
                extra_library={"probe_evasion": evasion_passive},
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        recoveries = []

        def on_recovered(event):
            payload = event.payload or {}
            if payload.get("target_id") == holder_unit.unit_id:
                recoveries.append(event.round_no)

        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_recovered)
        battle.run()
        self.assertEqual(recoveries, [], "普攻被规避后不触发妖气治疗")


class GangYiTests(unittest.TestCase):
    """刚毅：战前获得 1% 概率刚毅状态（不受敌军负面状态影响的概率）。"""

    def _holder_battle(self, *, with_skill):
        equipment = ["eq_gang_yi"] if with_skill else None
        holder = _general(
            "甲", speed=130, inherent_skill="bl_active", equipment_skills=equipment
        )
        enemy = _general("乙", speed=120, attack=10)
        return build_battle(
            parse_config(_battle_config(holder=holder, enemy=enemy, max_rounds=1)),
            seed=1,
        )

    def test_gang_yi_state_with_one_percent_block_chance(self) -> None:
        battle = self._holder_battle(with_skill=True)
        observed = []

        def on_applied(event):
            if (event.payload or {}).get("state_id") != "gang_yi":
                return
            for instance in battle.context.states.find(
                owner_id="A1", state_id="gang_yi"
            ):
                observed.append(getattr(instance.runtime_params, "block_chance", None))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        self.assertEqual(len(observed), 1)
        self.assertAlmostEqual(observed[0], 0.01, places=9)
        report = _report_of(battle)
        self.assertIn("发动特技【刚毅】", report)  # v5.35 装备特技句式
        self.assertIn("甲 发动特技【刚毅】，获得状态【刚毅】", report)  # v5.35 并入发动行

    def test_no_gang_yi_without_skill(self) -> None:
        battle = self._holder_battle(with_skill=False)
        applied, _, _ = _collect_state_events(battle, "gang_yi")
        battle.run()
        self.assertEqual(applied, [])


class DuoShanTests(unittest.TestCase):
    """躲闪：每回合 6% 获得 1 次抵御（抵御不补次数，命中即消耗）。"""

    def _battle(self, seed):
        holder = _general(
            "甲", speed=200, defense=900, equipment_skills=["eq_duo_shan"]
        )
        enemy = _general("乙", speed=120, attack=10, defense=100)
        return build_battle(
            parse_config(_battle_config(holder=holder, enemy=enemy, max_rounds=8)),
            seed=seed,
        )

    def test_proc_grants_single_use_barrier_then_consumed(self) -> None:
        battle = self._battle(seed=4)
        applied, _, _ = _collect_state_events(battle, "barrier")
        uses, consumed = [], []

        def on_applied(event):
            if (event.payload or {}).get("state_id") != "barrier":
                return
            for instance in battle.context.states.find(owner_id="A1", state_id="barrier"):
                uses.append(getattr(instance.runtime_params, "remaining_uses", None))

        def on_use_consumed(event):
            if (event.payload or {}).get("state_id") == "barrier":
                consumed.append(event.round_no)

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.context.event_bus.subscribe(EventType.STATE_USE_CONSUMED, on_use_consumed)
        battle.run()

        self.assertEqual(applied, [2], "seed=4：仅第 2 回合中 6%")
        self.assertEqual(uses, [1], "抵御 1 次")
        self.assertEqual(len(consumed), 1, "抵御被下一次普攻消耗")
        report = _report_of(battle)
        self.assertIn("甲 发动特技【躲闪】，获得状态【抵御】（1 层）", report)  # v5.35 并入发动行
        self.assertIn("伤害被抵御", report)

    def test_no_proc_no_barrier(self) -> None:
        battle = self._battle(seed=1)
        applied, _, _ = _collect_state_events(battle, "barrier")
        battle.run()
        self.assertEqual(applied, [], "seed=1：6% 全部未中")
        self.assertNotIn("获得状态【抵御】", _report_of(battle))


class RenRangTests(unittest.TestCase):
    """忍让：受普攻统率 +3 持续 1 回合，最多叠 3 次（有界叠层，超出拦截）。"""

    def test_stacks_to_three_layers_per_round(self) -> None:
        extra = {"probe_multi_attack": _multi_attack_passive(5)}
        holder = _general("甲", speed=130, equipment_skills=["eq_ren_rang"])
        enemy = _general(
            "乙", speed=200, attack=10, defense=100,
            inherent_skill="probe_multi_attack",
        )
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=3, extra_library=extra,
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder_unit, "DEFENSE")
        rounds = [value for _, value in values]
        # 第 1 回合乙 6 次普攻只叠 3 层（+9，上限拦截）；第 2 回合行动开始
        # 旧层到期回落基础值，第 3 回合再叠 3 层。
        self.assertEqual(rounds, [209.0, 200.0, 209.0])
        report = _report_of(battle)
        self.assertEqual(report.count("统率 +3（"), 6)  # v5.35 数值并入发动行
        # 第 1 回合的 3 层在第 2 回合行动开始到期；第 3 回合新叠的 3 层
        # 要到第 4 回合行动开始才到期（战斗只跑 3 回合，看不到）。
        self.assertEqual(report.count("到期：统率 -3"), 3)
        self.assertNotIn("统率 +12", report)


class ZhongChengTests(unittest.TestCase):
    """忠诚：兵力低于 30% 时统率、速度 +10（低于期间刷新，不叠加）。"""

    def test_flat_buff_when_below_threshold(self) -> None:
        extra = {"probe_big_hit": _big_hit_passive(10.0)}
        holder = _general(
            "甲", speed=130, troops=12000, defense=500,
            equipment_skills=["eq_zhong_cheng"],
        )
        enemy = _general(
            "乙", speed=120, attack=10, defense=100, inherent_skill="probe_big_hit"
        )
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=2, extra_library=extra,
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        defense_values = _snapshot_per_round(battle, holder_unit, "DEFENSE")
        self.assertEqual(
            [value for _, value in defense_values], [500.0, 510.0],
            "第 1 回合行动时仍在 30% 以上（无加成）；大击后低于 30% → +10",
        )
        report = _report_of(battle)
        self.assertIn("获得状态【属性修饰】：统率 +10（500.0 → 510.0）（来源 甲，忠诚）", report)
        self.assertIn("被刷新", report)

    def test_speed_buff_when_below_threshold(self) -> None:
        extra = {"probe_big_hit": _big_hit_passive(10.0)}
        holder = _general(
            "甲", speed=130, troops=12000, defense=500,
            equipment_skills=["eq_zhong_cheng"],
        )
        enemy = _general(
            "乙", speed=120, attack=10, defense=100, inherent_skill="probe_big_hit"
        )
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=2, extra_library=extra,
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        speed_values = _snapshot_per_round(battle, holder_unit, "SPEED")
        self.assertEqual([value for _, value in speed_values], [130.0, 140.0])
        report = _report_of(battle)
        self.assertIn("获得状态【属性修饰】：速度 +10（130.0 → 140.0）（来源 甲，忠诚）", report)


class JiaRenTests(unittest.TestCase):
    """佳人：每回合 25% 恢复（回复率 100%，治疗公式内置读智力）。"""

    def _battle(self, seed):
        holder = _general(
            "甲", speed=120, troops=100000, defense=300,
            equipment_skills=["eq_jia_ren"],
        )
        enemy = _general("乙", speed=200, attack=3000, defense=100)
        return build_battle(
            parse_config(_battle_config(holder=holder, enemy=enemy, max_rounds=2)),
            seed=seed,
        )

    def test_proc_heals_treatment_formula_value(self) -> None:
        battle = self._battle(seed=3)
        holder_unit = _unit(battle, "甲")
        recoveries = []
        pre_action_troops = {}

        def on_action_started(event):
            if event.actor_id == holder_unit.unit_id:
                pre_action_troops[event.round_no] = int(holder_unit.troops)

        def on_recovered(event):
            payload = event.payload or {}
            if payload.get("target_id") == holder_unit.unit_id:
                recoveries.append((event.round_no, int(payload.get("actual_recovery", 0))))

        battle.context.event_bus.subscribe(EventType.UNIT_ACTION_STARTED, on_action_started)
        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_recovered)
        battle.run()

        self.assertEqual(len(recoveries), 1, "seed=3：第 1 回合中 25%，第 2 回合未中")
        round_no, actual = recoveries[0]
        formula = TreatmentFormulaSystem()
        expected = formula.calculate(
            rate=1.0,
            source_troops=pre_action_troops[round_no],
            source_attribute=scaling.unit_attribute_value(
                battle.context, holder_unit, "INTELLIGENCE"
            ),
        ).nominal_recovery
        self.assertEqual(actual, expected)
        report = _report_of(battle)
        self.assertIn("发动特技【佳人】", report)  # v5.35 装备特技句式
        self.assertIn(f"发动特技【佳人】，恢复 {expected} 兵力", report)  # v5.35 并入发动行

    def test_no_proc_no_recovery(self) -> None:
        battle = self._battle(seed=1)
        holder_unit = _unit(battle, "甲")
        recoveries = []

        def on_recovered(event):
            payload = event.payload or {}
            if payload.get("target_id") == holder_unit.unit_id:
                recoveries.append(event.round_no)

        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_recovered)
        battle.run()
        self.assertEqual(recoveries, [], "seed=1：25% 全部未中")
        report = _report_of(battle)
        self.assertNotIn("发动特技【佳人】", report)  # v5.35 装备特技句式


class ZhouXuanTests(unittest.TestCase):
    """周旋：兵力首次低于 70% 获得 9% 倒戈，持续 2 回合。

    严格口径：触发层 `actor_troops_ratio_below: 0.7` + `max_fires: 1`
    ——整场只施加一次（之后再次跌破也不重得）；未跌破 70% 不触发。
    """

    def _battle(self, *, coefficient=40.0, max_fires=2, with_heal=True,
                max_rounds=4, seed=1):
        extra = {"probe_big_hit": _big_hit_passive(coefficient, max_fires=max_fires)}
        if with_heal:
            extra["probe_round_heal"] = {
                "id": "probe_round_heal",
                "name": "回合治疗探针",
                "type": "PASSIVE",
                "target": "SELF",
                "triggers": [
                    {
                        "event": "ROUND_END",
                        "chance": 1.0,
                        "actions": [
                            {"type": "recovery", "target": "SELF", "amount": 15000}
                        ],
                    }
                ],
            }
        holder = _general(
            "甲", speed=130, troops=100000, defense=500,
            carried_skills=["probe_round_heal"] if with_heal else [],
            equipment_skills=["eq_zhou_xuan"],
        )
        enemy = _general(
            "乙", speed=200, attack=10, defense=100, inherent_skill="probe_big_hit"
        )
        return build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=max_rounds,
                extra_library=extra,
            )),
            seed=seed,
        )

    def test_first_dip_grants_once_for_two_rounds(self) -> None:
        battle = self._battle()
        holder_unit = _unit(battle, "甲")
        applied, expired, _ = _collect_state_events(battle, "weapon_lifesteal")
        ratios = []
        presence = {}

        def on_applied(event):
            if (event.payload or {}).get("state_id") != "weapon_lifesteal":
                return
            for instance in battle.context.states.find(
                owner_id="A1", state_id="weapon_lifesteal"
            ):
                ratios.append(getattr(instance.runtime_params, "ratio", None))

        def on_action_ended(event):
            if event.actor_id == holder_unit.unit_id:
                presence[event.round_no] = len(
                    battle.context.states.find(
                        owner_id=holder_unit.unit_id, state_id="weapon_lifesteal"
                    )
                )

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, on_action_ended)
        battle.run()

        self.assertEqual(applied, [1], "仅第 1 回合兵力首次跌破 70% 时施加一次")
        self.assertEqual(len(ratios), 1)
        ratio = ratios[0]
        self.assertAlmostEqual(
            float(ratio.numerator) / float(ratio.denominator), 0.09, places=9
        )
        self.assertGreaterEqual(len(expired), 1, "持续 2 回合后到期")
        # 第 1、2 回合持有（2 个持有者行动）；第 3 回合大击再次跌破 70%，
        # max_fires 已耗尽 → 到期后不再获得；第 4 回合依旧没有。
        self.assertEqual(presence.get(1), 1)
        self.assertEqual(presence.get(2), 1)
        self.assertEqual(presence.get(3), 0)
        self.assertEqual(presence.get(4), 0)
        report = _report_of(battle)
        self.assertEqual(report.count("获得状态【倒戈】"), 1)
        self.assertNotIn("被刷新", report, "整场一次，不再刷新")
        self.assertNotIn(
            "发动特技【周旋】", report,  # v5.35 装备特技句式
            "触发耗在第 1 回合受击上；后续行动开始检查被 max_fires 挡下，不复发动行",
        )

    def test_no_trigger_above_threshold(self) -> None:
        # 大击只打掉约 10% 兵力，全程高于 70% → 不触发。
        battle = self._battle(coefficient=10.0, max_fires=1, with_heal=False,
                              max_rounds=2)
        applied, _, _ = _collect_state_events(battle, "weapon_lifesteal")
        battle.run()
        self.assertEqual(applied, [], "兵力未跌破 70% 不触发")
        report = _report_of(battle)
        self.assertNotIn("倒戈", report)
        self.assertNotIn("发动特技【周旋】", report)  # v5.35


class JiMouTests(unittest.TestCase):
    """机谋：自身施加的负面状态 6% 变为不可被清除（removable_roll 掷骰）。"""

    def _battle(self, seed, *, with_skill):
        debuffer = {
            "id": "probe_debuff",
            "name": "减益探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "FIXED_ALL_ENEMIES",
            "apply_states": [
                {"state_id": "weakness", "duration": 99, "removable": True}
            ],
        }
        equipment = ["eq_ji_mou"] if with_skill else None
        holder = _general(
            "甲", speed=130, inherent_skill="probe_debuff", equipment_skills=equipment
        )
        enemy = _general("乙", speed=120, attack=10, defense=100)
        return build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=1,
                extra_library={"probe_debuff": debuffer},
            )),
            seed=seed,
        )

    def _observed_removables(self, battle):
        observed = []

        def on_applied(event):
            if (event.payload or {}).get("state_id") != "weakness":
                return
            for instance in battle.context.states.find(owner_id="B1", state_id="weakness"):
                observed.append(getattr(instance, "removable", None))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        return observed

    def test_roll_success_makes_debuff_not_removable(self) -> None:
        battle = self._battle(seed=31, with_skill=True)
        observed = self._observed_removables(battle)
        self.assertEqual(observed, [False], "seed=31：6% 掷中 → 虚弱不可被清除")

    def test_roll_failure_keeps_debuff_removable(self) -> None:
        battle = self._battle(seed=1, with_skill=True)
        observed = self._observed_removables(battle)
        self.assertEqual(observed, [True], "seed=1：6% 未掷中 → 虚弱仍可清除")

    def test_without_skill_debuff_stays_removable(self) -> None:
        battle = self._battle(seed=31, with_skill=False)
        observed = self._observed_removables(battle)
        self.assertEqual(observed, [True], "无机谋时同种子不掷骰")


class ZhiJunTests(unittest.TestCase):
    """治军：受伤害后统率 +2% 可叠加 5 次（逐层按施加时刻实时值冻结）。"""

    def test_percent_layers_frozen_and_capped_at_five(self) -> None:
        extra = {"probe_multi_attack": _multi_attack_passive(6)}
        holder = _general("甲", speed=130, equipment_skills=["eq_zhi_jun"])
        enemy = _general(
            "乙", speed=200, attack=10, defense=100,
            inherent_skill="probe_multi_attack",
        )
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=2, extra_library=extra,
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder_unit, "DEFENSE")
        expected = 200.0 * (1.02 ** 5)
        self.assertAlmostEqual(values[0][1], expected, places=4, msg="7 次受击只叠 5 层")
        self.assertAlmostEqual(values[1][1], expected, places=4, msg="持续整场、已达上限不再增长")
        report = _report_of(battle)
        self.assertEqual(report.count("的2.0%"), 5, "7 次受击只落地 5 层（上限拦截其余）")
        self.assertIn("统率 提高当前值（200）的2.0%（200.0 → 204.0）（来源 甲，治军）", report)


class ChuoLiTests(unittest.TestCase):
    """踔厉：兵力首次低于 85% → 战斗属性 +3%（整场一次，持续到战斗结束）。"""

    def test_combat_attributes_boost_once(self) -> None:
        extra = {"probe_big_hit": _big_hit_passive(40.0)}
        holder = _general(
            "甲", speed=130, troops=100000, defense=500,
            equipment_skills=["eq_chuo_li"],
        )
        enemy = _general(
            "乙", speed=120, attack=10, defense=100, inherent_skill="probe_big_hit"
        )
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=3, extra_library=extra,
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        rows = _snapshot_combat_per_round(battle, holder_unit)
        self.assertEqual([round_no for round_no, _ in rows], [1, 2, 3])
        base = (240.0, 500.0, 100.0, 130.0)
        boosted = tuple(value * 1.03 for value in base)
        self.assertEqual(rows[0][1], base, "第 1 回合行动时尚未跌破 85%，无加成")
        for round_no, value in rows[1:]:
            self.assertAlmostEqual(
                value[0], boosted[0], places=6, msg=f"第 {round_no} 回合武力 +3%"
            )
            self.assertAlmostEqual(
                value[1], boosted[1], places=6, msg=f"第 {round_no} 回合统率 +3%"
            )
            self.assertAlmostEqual(
                value[2], boosted[2], places=6, msg=f"第 {round_no} 回合智力 +3%"
            )
            self.assertAlmostEqual(
                value[3], boosted[3], places=6, msg=f"第 {round_no} 回合速度 +3%"
            )
        report = _report_of(battle)
        self.assertEqual(report.count("的3.0%（240.0 → 247.2）"), 1, "整场只施加一次")
        self.assertEqual(report.count("的3.0%（500.0 → 515.0）"), 1)
        self.assertNotIn("被刷新", report, "「首次」闸门：不重复施加")


class HanZhanTests(unittest.TestCase):
    """酣战：发动突击战法后统率 +5，可叠加 8 次。"""

    def test_flat_layers_cap_at_eight(self) -> None:
        assault = {
            "id": "probe_assault",
            "name": "探针突击",
            "type": "ASSAULT",
            "activation_chance": 1.0,
            "damage": {"type": "WEAPON", "coefficient": 0.2},
        }
        holder = _general(
            "甲", speed=130, inherent_skill="probe_assault",
            equipment_skills=["eq_han_zhan"],
        )
        enemy = _general("乙", speed=120, attack=10, defense=100)
        battle = build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=10,
                extra_library={"probe_assault": assault},
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder_unit, "DEFENSE")
        self.assertEqual(
            [value for _, value in values],
            [200.0 + 5.0 * min(index, 8) for index in range(1, 11)],
            "每次突击 +5，第 9、10 次起达到 8 层上限",
        )
        report = _report_of(battle)
        self.assertEqual(report.count("统率 +5（"), 8)  # v5.35 数值并入发动行


class YuCeTests(unittest.TestCase):
    """御策：每回合智力提升，提升值为统率属性的 2%（逐层累积）。"""

    def test_intelligence_grows_two_percent_of_defense_per_round(self) -> None:
        holder = _general(
            "甲", speed=130, defense=200, equipment_skills=["eq_yu_ce"]
        )
        enemy = _general("乙", speed=120, attack=10, defense=100)
        battle = build_battle(
            parse_config(_battle_config(holder=holder, enemy=enemy, max_rounds=3)),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder_unit, "INTELLIGENCE")
        self.assertEqual(
            [value for _, value in values], [104.0, 108.0, 112.0],
            "每回合 +2%×统率(200)=4，三层累积",
        )
        report = _report_of(battle)
        self.assertEqual(report.count("智力 +4（"), 3)  # v5.35 数值并入发动行
        self.assertEqual(report.count("发动特技【御策】"), 3)  # v5.35


class AoBingTests(unittest.TestCase):
    """鏖兵：第 4 回合起每回合 +2% 会心（instance 叠层累积）。"""

    def _battle(self, *, max_rounds, seed=1):
        holder = _general("甲", speed=130, equipment_skills=["eq_ao_bing"])
        enemy = _general("乙", speed=120, attack=10, defense=100)
        return build_battle(
            parse_config(_battle_config(
                holder=holder, enemy=enemy, max_rounds=max_rounds
            )),
            seed=seed,
        )

    def test_critical_chance_accumulates_from_round_four(self) -> None:
        battle = self._battle(max_rounds=6)
        applied, _, _ = _collect_state_events(battle, "critical")
        chances = []

        def on_applied(event):
            if (event.payload or {}).get("state_id") != "critical":
                return
            for instance in battle.context.states.find(owner_id="A1", state_id="critical"):
                chances.append(getattr(instance.runtime_params, "chance", None))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()

        self.assertEqual(applied, [4, 5, 6], "第 4 回合起每回合一次")
        self.assertGreaterEqual(len(chances), 3)
        for chance in chances:
            self.assertAlmostEqual(chance, 0.02, places=9)
        report = _report_of(battle)
        self.assertEqual(report.count("发动特技【鏖兵】"), 3)  # v5.35
        self.assertEqual(report.count("获得状态【会心】"), 3)

    def test_no_critical_before_round_four(self) -> None:
        battle = self._battle(max_rounds=3)
        applied, _, _ = _collect_state_events(battle, "critical")
        battle.run()
        self.assertEqual(applied, [], "第 1-3 回合不触发")
        self.assertNotIn("发动特技【鏖兵】", _report_of(battle))  # v5.35


class TwoSlotMountTests(unittest.TestCase):
    """每名武将最多挂 2 个装备特技：两条并存各自生效（兼容 2/8 槽上限）。"""

    def test_two_equipment_skills_mount_and_both_fire(self) -> None:
        holder = _general(
            "甲", speed=130, defense=200,
            equipment_skills=["eq_yu_ce", "eq_gang_yi"],
        )
        enemy = _general("乙", speed=120, attack=10, defense=100)
        battle = build_battle(
            parse_config(_battle_config(holder=holder, enemy=enemy, max_rounds=2)),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        values = _snapshot_per_round(battle, holder_unit, "INTELLIGENCE")
        self.assertEqual(
            [value for _, value in values], [104.0, 108.0],
            "御策每回合 +4；刚毅战前获得不冲突",
        )
        report = _report_of(battle)
        self.assertIn("发动特技【御策】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【刚毅】", report)


if __name__ == "__main__":
    unittest.main()

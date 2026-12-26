# -*- coding:utf-8 -*-
"""装备特技 C2 数值包（21 条）引擎定义测试（v5.34 任务包 C2）。

被测数据：``data/equipment_skill_defs_batch4.json``（武圣 / 虎峙 / 回响 /
乐奏 / 胆略 / 王道 / 凝神 / 精神 / 刚体 / 暴躁 / 祈祷 / 神算 / 华服 / 擐甲 /
精锐 / 雍雅 / 神医 / 神威 / 破势 / 兴师 / 沉势，id / name / description
逐字取自 ``data/equipment_skills.json``）。

覆盖：
- 定义文件自检：恰好 21 个 id、元数据逐字一致、全部 PASSIVE / SELF /
  activation_chance 1.0、``parse_skill_spec`` 逐条可解析、attribute 动作
  ``removable: false``、state 动作不写 ``removable``；
- ``battle_arena.web_data.load_skill_defs`` 注入缝（按任务书要求用
  ``unittest.mock.patch`` 注入本包 DEFS，不依赖分批加载器）；
- 发动率四条（武圣 / 虎峙 / 回响 / 乐奏）：``arena_activation_up`` 先例，
  「自带」限 ``skill_slot: INHERENT``、「主动」限 ``skill_type: ACTIVE``，
  以 ``effective_activation_chance`` 断言发动率数值确实变化；虎峙另验
  首回合有效、第 2 回合回落；
- 会心 / 奇谋 / 倒戈 / 受疗（胆略 / 王道 / 凝神 / 华服 / 沉势 / 祈祷）：
  状态参数断言到具体数字 + 华服 / 祈祷伤害 / 治疗量差值功能断言；
- 类型化增减伤（精神 / 精锐）：``damage_type`` 过滤的参数断言 + 兵刃 /
  谋略伤害差值功能断言；刚体 / 暴躁 / 擐甲同族参数与回合边界；
- 神算：我军群体（含本人）目标、按智力缩放的校准锚点（智力 348.04 翻倍
  → 14%、440.44 三倍 → 21%、智力 100 / 247 走 floor 保底 7%）、首回合
  边界；
- 雍雅 / 神威 / 破势 / 兴师 / 沉势：属性快照逐回合断言（百分比按施加时刻
  换算、神威校准锚点与 floor 保底、兴师按智力 10% 换算）；
- 神医：第 5 回合一次性施加、第 5-8 回合有效（duration 99 到战斗结束）、
  治疗率 30% 受智力影响（智力差 100 → 每次治疗差 30）。

武将专属（关羽 / 张苞 / 周瑜 / 赵云 / 诸葛亮 / 甘宁 / 司马懿 / 华佗 /
马超 / 吕布 / 姜维）由元数据在穿戴时过滤，定义与测试均用内联替身武将
（甲 / 乙 / 丙），不写武将条件。

测试只读随库数据文件作为参照，战斗配置全部内联，不读写用户数据。
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import scaling  # noqa: E402
from battle_arena.activation_rules import effective_activation_chance  # noqa: E402
from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from battle_arena.equipment import load_skills  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_definition import SkillType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402

DEFS_PATH = ROOT / "data" / "equipment_skill_defs_batch4.json"
DEFS = json.loads(DEFS_PATH.read_text(encoding="utf-8"))
META = load_skills()

EXPECTED_IDS = {
    "eq_wu_sheng",
    "eq_hu_zhi",
    "eq_hui_xiang",
    "eq_le_zou",
    "eq_dan_lue",
    "eq_wang_dao",
    "eq_ning_shen",
    "eq_jing_shen",
    "eq_gang_ti",
    "eq_bao_zao",
    "eq_qi_dao",
    "eq_shen_suan",
    "eq_hua_fu",
    "eq_huan_jia",
    "eq_jing_rui",
    "eq_yong_ya",
    "eq_shen_yi",
    "eq_shen_wei",
    "eq_po_shi",
    "eq_xing_shi",
    "eq_chen_shi",
}

# 各特技效果的持续回合（duration）。
EXPECTED_DURATIONS = {
    "eq_wu_sheng": 99,
    "eq_hu_zhi": 1,
    "eq_hui_xiang": 99,
    "eq_le_zou": 99,
    "eq_dan_lue": 99,
    "eq_wang_dao": 2,
    "eq_ning_shen": 99,
    "eq_jing_shen": 99,
    "eq_gang_ti": 99,
    "eq_bao_zao": 99,
    "eq_qi_dao": 99,
    "eq_shen_suan": 1,
    "eq_hua_fu": 99,
    "eq_huan_jia": 4,
    "eq_jing_rui": 99,
    "eq_yong_ya": 99,
    "eq_shen_yi": 99,
    "eq_shen_wei": 99,
    "eq_po_shi": 2,
    "eq_xing_shi": 99,
    "eq_chen_shi": 99,
}

SEED = 4242

# 神算校准锚点（v5.11 基准，诸葛亮 50 级智力面板 247：cal=(247×1.2+20)×1.1
# =348.04，a=184.8−348.04=−163.24，b=92.4 恒定）。
SHEN_SUAN_A = -163.24
SHEN_SUAN_B = 92.4
SHEN_SUAN_CAL1 = 348.04
SHEN_SUAN_CAL2 = 440.44

# 神威校准锚点（马超不在 generals.json，速度面板取权威库 50 级值 135.33：
# cal=(135.33×1.2+20)×1.1=200.6356，a=184.8−200.6356=−15.8356→−15.836）。
SHEN_WEI_A = -15.836
SHEN_WEI_B = 92.4
SHEN_WEI_CAL1 = 200.6356
SHEN_WEI_PANEL = 135.33


# ---------------------------------------------------------------------------
# 探针战法与内联战斗配置
# ---------------------------------------------------------------------------

def _damage_probe(skill_id: str, name: str, skill_type: str, activation: float,
                  damage_type: str, coefficient: float) -> dict:
    return {
        "id": skill_id,
        "name": name,
        "type": skill_type,
        "activation_chance": activation,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": damage_type, "coefficient": coefficient},
    }


PROBE_SKILLS = {
    # 发动率探针：自带主动 50%、携带主动 40%、携带突击 60%。
    "probe_active": _damage_probe(
        "probe_active", "探针主动", "ACTIVE", 0.5, "WEAPON", 1.0
    ),
    "probe_active_low": _damage_probe(
        "probe_active_low", "探针主动二", "ACTIVE", 0.4, "WEAPON", 1.0
    ),
    "probe_assault": _damage_probe(
        "probe_assault", "探针突击", "ASSAULT", 0.6, "WEAPON", 1.0
    ),
    # 必发伤害探针（类型化增减伤 / 会心伤害的功能断言用）。
    "probe_weapon": _damage_probe(
        "probe_weapon", "探针兵刃", "ACTIVE", 1.0, "WEAPON", 1.0
    ),
    "probe_strategy": _damage_probe(
        "probe_strategy", "探针谋略", "ACTIVE", 1.0, "STRATEGY", 1.0
    ),
    "probe_big_hit": _damage_probe(
        "probe_big_hit", "探针重击", "ACTIVE", 1.0, "WEAPON", 3.0
    ),
    # 必发自疗探针（祈祷受疗提高的功能断言用）。
    "probe_heal": {
        "id": "probe_heal",
        "name": "探针自疗",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SELF",
        "recovery": {"amount": 1000},
    },
    # 华服功能断言的会心几率辅助特技（非本包 21 条，只作测试垫片）。
    "eq_test_crit_chance": {
        "id": "eq_test_crit_chance",
        "name": "测试会心几率",
        "description": "测试垫片：会心几率 100%",
        "type": "PASSIVE",
        "activation_chance": 1.0,
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "critical",
                        "target": "SELF",
                        "effect_chance": 1.0,
                        "duration": 99,
                    }
                ],
            }
        ],
    },
}


def _general(
    name,
    *,
    position="COMMANDER",
    troops=9999,
    attack=120,
    defense=250,
    speed=130,
    intelligence=100,
    equipment_skills=None,
    inherent_skill=None,
    carried_skills=None,
):
    general = {
        "name": name,
        "position": position,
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
    generals_a,
    generals_b=None,
    max_rounds=3,
    extra_skills=None,
    omit_probe_skills=False,
):
    skill_library = dict(DEFS)
    if not omit_probe_skills:
        skill_library.update(PROBE_SKILLS)
    if extra_skills:
        skill_library.update(extra_skills)
    return {
        "battle_id": "equipment-skills-batch4-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": generals_a},
            {
                "team_id": "B",
                "generals": generals_b
                or [_general("丙", speed=120)],
            },
        ],
    }


def _mounted_config(skill_ids, **kwargs):
    """甲（速度 130）单独 mounting 给定装备特技，对丙（速度 120）。"""
    generals_a = [_general("甲", equipment_skills=list(skill_ids), **kwargs.pop(
        "general_kwargs", {}))]
    return _battle_config(generals_a=generals_a, **kwargs)


def _build(config):
    return build_battle(parse_config(config), seed=SEED)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _runtime_for(battle, unit, skill_id):
    for runtime in battle.context.skill_runtimes.values():
        if (
            runtime.owner_id == unit.unit_id
            and runtime.definition.skill_id == skill_id
        ):
            return runtime
    raise AssertionError(f"runtime not found: {skill_id} on {unit.name}")


def _dispatch_equipment_pre_battle(battle, skill_ids):
    """手调派发装备特技的战前触发器（test_action_timing_events 先例）。"""
    context = battle.context
    system = battle.systems.skill_trigger_system
    wanted = set(skill_ids)
    for runtime in list(context.skill_runtimes.values()):
        if runtime.definition.skill_id in wanted:
            system.on_pre_battle_skill(context, runtime)


def _effective_params(battle, unit, state_id):
    policy = battle.systems.state_effectiveness_policy
    return [
        instance.runtime_params
        for instance in policy.effective_instances(
            battle.context, unit.unit_id, state_id
        )
    ]


def _presence_marks(battle, unit, state_ids):
    """订阅 UNIT_ACTION_ENDED，按持有者行动结束记录（回合, 各状态实例数）。"""
    policy = battle.systems.state_effectiveness_policy
    state_ids = list(state_ids)
    marks: list[tuple[int, tuple[int, ...]]] = []

    def on_action_ended(event):
        if event.actor_id != unit.unit_id:
            return
        counts = tuple(
            len(
                policy.effective_instances(
                    battle.context, unit.unit_id, state_id
                )
            )
            for state_id in state_ids
        )
        marks.append((event.round_no, counts))

    battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, on_action_ended)
    battle.run()
    return marks


def _attribute_marks(battle, unit, engine_attribute):
    """订阅 UNIT_ACTION_ENDED，按持有者行动结束快照实时属性。"""
    values: list[tuple[int, float]] = []

    def on_action_ended(event):
        if event.actor_id != unit.unit_id:
            return
        values.append(
            (
                event.round_no,
                scaling.unit_attribute_value(
                    battle.context, unit, engine_attribute
                ),
            )
        )

    battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, on_action_ended)
    battle.run()
    return values


def _ratio_value(value):
    if isinstance(value, float):
        return value
    return value.numerator / value.denominator


_HIT_RE = re.compile(r"造成 (\d+) 点兵力伤害")


def _hit_values(report, marker):
    """从战报摘取含 marker 行的伤害数值（如「的【探针谋略】对 甲」）。"""
    values = []
    for line in report.splitlines():
        if marker in line:
            match = _HIT_RE.search(line)
            if match:
                values.append(int(match.group(1)))
    return values


def _heal_records(battle, unit):
    """治疗结算事件（framework 包装）：payload 带 modified/actual_recovery。"""
    return [
        event
        for event in battle.context.event_bus.history
        if event.event_type.name == "TROOPS_RECOVERED"
        and event.target_id == unit.unit_id
    ]


def _damage_type_name(value):
    if value is None:
        return None
    return getattr(value, "value", value)




# ---------------------------------------------------------------------------
# 定义文件自检
# ---------------------------------------------------------------------------

class DefsFileTests(unittest.TestCase):
    """定义文件自检：形状、元数据逐字一致、可解析、注入缝。"""

    def test_exactly_expected_ids(self) -> None:
        self.assertEqual(set(DEFS), EXPECTED_IDS)

    def test_name_description_id_match_metadata_verbatim(self) -> None:
        for skill_id in sorted(EXPECTED_IDS):
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            definition = DEFS[skill_id]
            self.assertEqual(definition["id"], skill_id)
            self.assertEqual(definition["name"], entry["name"], skill_id)
            self.assertEqual(
                definition["description"], entry["description"], skill_id
            )
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            self.assertEqual(definition["activation_chance"], 1.0, skill_id)

    def test_trigger_shapes(self) -> None:
        for skill_id, definition in DEFS.items():
            triggers = definition["triggers"]
            self.assertEqual(len(triggers), 1, skill_id)
            trigger = triggers[0]
            self.assertEqual(trigger["chance"], 1.0, skill_id)
            if skill_id == "eq_shen_yi":
                # 神医：第 5 回合行动开始一次性施加（之后 duration 99 到战斗结束）。
                self.assertEqual(trigger["event"], "ACTION_START_SKILLS", skill_id)
                self.assertEqual(
                    trigger["conditions"], {"min_round": 5, "max_round": 5}, skill_id
                )
                self.assertEqual(trigger["max_fires"], 1, skill_id)
            else:
                self.assertEqual(trigger["event"], "PRE_BATTLE_SKILL", skill_id)
                self.assertNotIn("conditions", trigger, skill_id)
            actions = trigger["actions"]
            self.assertTrue(actions, skill_id)
            for action in actions:
                if action["type"] == "attribute":
                    # 契约 3.3：attribute 动作写 removable: false。
                    self.assertIs(action["removable"], False, skill_id)
                else:
                    self.assertEqual(action["type"], "state", skill_id)
                    # 自身 / 友军增益不必写 removable。
                    self.assertNotIn("removable", action, skill_id)
                # 神算的「我军群体」按项目惯例含本人 → FIXED_ALL_TEAM，
                # 其余一律 SELF。
                want_target = (
                    "FIXED_ALL_TEAM" if skill_id == "eq_shen_suan" else "SELF"
                )
                self.assertEqual(action.get("target"), want_target, skill_id)
                self.assertEqual(
                    action.get("duration"), EXPECTED_DURATIONS[skill_id], skill_id
                )

    def test_activation_scope_keys(self) -> None:
        # 武圣 / 虎峙：自带战法 → skill_slot INHERENT、不限类型。
        for skill_id in ("eq_wu_sheng", "eq_hu_zhi"):
            action = DEFS[skill_id]["triggers"][0]["actions"][0]
            self.assertEqual(action["state_id"], "arena_activation_up", skill_id)
            self.assertEqual(action["skill_slot"], "INHERENT", skill_id)
            self.assertNotIn("skill_type", action, skill_id)
        # 回响 / 乐奏：主动战法 → skill_type ACTIVE、不限槽。
        for skill_id in ("eq_hui_xiang", "eq_le_zou"):
            action = DEFS[skill_id]["triggers"][0]["actions"][0]
            self.assertEqual(action["state_id"], "arena_activation_up", skill_id)
            self.assertEqual(action["skill_type"], "ACTIVE", skill_id)
            self.assertNotIn("skill_slot", action, skill_id)

    def test_state_shape_values(self) -> None:
        expected = {
            "eq_dan_lue": [
                {"state_id": "critical", "effect_chance": 0.05},
                {"state_id": "weapon_lifesteal", "rate": 0.05},
            ],
            "eq_wang_dao": [
                {"state_id": "critical", "effect_chance": 0.2},
                {"state_id": "strategy_critical", "effect_chance": 0.2},
            ],
            "eq_ning_shen": [{"state_id": "critical", "effect_chance": 0.02}],
            "eq_jing_shen": [
                {
                    "state_id": "arena_incoming_down",
                    "rate": 0.05,
                    "damage_type": "STRATEGY",
                }
            ],
            "eq_gang_ti": [{"state_id": "arena_incoming_down", "rate": 0.03}],
            "eq_bao_zao": [{"state_id": "arena_outgoing_up", "rate": 0.03}],
            "eq_qi_dao": [
                {"state_id": "runtime_received_recovery_bonus", "rate": 0.08}
            ],
            "eq_shen_suan": [
                {
                    "state_id": "arena_incoming_down",
                    "rate": 0.07,
                    "damage_type": "STRATEGY",
                    "rate_scaling": {
                        "attribute": "INTELLIGENCE",
                        "a": SHEN_SUAN_A,
                        "b": SHEN_SUAN_B,
                        "c": 1,
                    },
                    "rate_floor": 0.07,
                    "target": "FIXED_ALL_TEAM",
                }
            ],
            "eq_hua_fu": [
                {"state_id": "critical", "effect_chance": 0.0, "rate": 0.12}
            ],
            "eq_huan_jia": [{"state_id": "arena_incoming_down", "rate": 0.04}],
            "eq_jing_rui": [
                {
                    "state_id": "arena_incoming_down",
                    "rate": 0.05,
                    "damage_type": "WEAPON",
                }
            ],
            "eq_shen_yi": [
                {
                    "state_id": "first_aid",
                    "heal_coefficient": 0.3,
                    "attribute": "INTELLIGENCE",
                }
            ],
            "eq_chen_shi": [
                {
                    "type": "attribute",
                    "attribute": "speed",
                    "mode": "flat",
                    "amount": -15,
                },
                {"state_id": "critical", "effect_chance": 0.03},
            ],
        }
        for skill_id, expectations in expected.items():
            actions = DEFS[skill_id]["triggers"][0]["actions"]
            self.assertEqual(len(actions), len(expectations), skill_id)
            for action, want in zip(actions, expectations):
                for key, value in want.items():
                    self.assertEqual(action.get(key), value, f"{skill_id}.{key}")

    def test_yong_ya_double_attribute_shape(self) -> None:
        actions = DEFS["eq_yong_ya"]["triggers"][0]["actions"]
        self.assertEqual(
            actions,
            [
                {
                    "type": "attribute",
                    "target": "SELF",
                    "attribute": "speed",
                    "mode": "percent",
                    "amount": -0.2,
                    "duration": 99,
                    "removable": False,
                },
                {
                    "type": "attribute",
                    "target": "SELF",
                    "attribute": "intelligence",
                    "mode": "percent",
                    "amount": 0.03,
                    "duration": 99,
                    "removable": False,
                },
            ],
        )

    def test_shen_wei_po_shi_xing_shi_attribute_shape(self) -> None:
        shen_wei = DEFS["eq_shen_wei"]["triggers"][0]["actions"][0]
        self.assertEqual(
            shen_wei,
            {
                "type": "attribute",
                "target": "SELF",
                "attribute": "attack",
                "mode": "flat",
                "amount": 18,
                "scaling": {
                    "attribute": "SPEED",
                    "a": SHEN_WEI_A,
                    "b": SHEN_WEI_B,
                    "c": 1,
                },
                "floor": 18,
                "duration": 99,
                "removable": False,
            },
        )
        po_shi = DEFS["eq_po_shi"]["triggers"][0]["actions"][0]
        self.assertEqual(po_shi["attribute"], "defense")
        self.assertEqual(po_shi["mode"], "percent")
        self.assertEqual(po_shi["amount"], 0.15)
        self.assertEqual(po_shi["duration"], 2)
        xing_shi = DEFS["eq_xing_shi"]["triggers"][0]["actions"][0]
        self.assertEqual(xing_shi["attribute"], "attack")
        self.assertEqual(xing_shi["mode"], "flat")
        self.assertEqual(xing_shi["amount"], 0.1)
        self.assertEqual(
            xing_shi["scaling"],
            {"attribute": "INTELLIGENCE", "a": 0, "b": 1, "c": 1},
        )

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in sorted(EXPECTED_IDS):
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_web_data_defs_injection_seam(self) -> None:
        # 任务书口径：不依赖分批加载器，用 mock 注入 DEFS（web_data 消费缝）。
        from battle_arena import web_data

        with mock.patch(
            "battle_arena.web_data.load_skill_defs", return_value=DEFS
        ):
            injected = web_data.load_skill_defs()
        self.assertIs(injected, DEFS)
        self.assertEqual(set(injected), EXPECTED_IDS)


# ---------------------------------------------------------------------------
# 发动率四条
# ---------------------------------------------------------------------------

class ActivationRateTests(unittest.TestCase):
    """武圣 / 虎峙 / 回响 / 乐奏：effective_activation_chance 数值断言。"""

    def _chances(self, skill_ids):
        config = _mounted_config(
            skill_ids,
            general_kwargs={
                "inherent_skill": "probe_active",
                "carried_skills": ["probe_active_low", "probe_assault"],
            },
            max_rounds=2,
        )
        battle = _build(config)
        holder = _unit(battle, "甲")
        if skill_ids:
            _dispatch_equipment_pre_battle(battle, skill_ids)
        readings = {}
        for skill_id in ("probe_active", "probe_active_low", "probe_assault"):
            runtime = _runtime_for(battle, holder, skill_id)
            readings[skill_id] = effective_activation_chance(
                battle.context, battle.systems, runtime
            )
        return battle, holder, readings

    def test_baseline_without_equipment(self) -> None:
        _, _, readings = self._chances([])
        self.assertAlmostEqual(readings["probe_active"], 0.5, places=9)
        self.assertAlmostEqual(readings["probe_active_low"], 0.4, places=9)
        self.assertAlmostEqual(readings["probe_assault"], 0.6, places=9)

    def test_wu_sheng_inherent_slot_only(self) -> None:
        battle, holder, readings = self._chances(["eq_wu_sheng"])
        # 自带 +5%：0.5 → 0.55；携带主动 / 突击不受影响。
        self.assertAlmostEqual(readings["probe_active"], 0.55, places=9)
        self.assertAlmostEqual(readings["probe_active_low"], 0.4, places=9)
        self.assertAlmostEqual(readings["probe_assault"], 0.6, places=9)
        params_list = _effective_params(battle, holder, "arena_activation_up")
        self.assertEqual(len(params_list), 1)
        params = params_list[0]
        self.assertAlmostEqual(params.rate, 0.05, places=9)
        self.assertEqual(params.skill_slot, SkillSlot.INHERENT)
        self.assertIsNone(params.skill_type)

    def test_hui_xiang_active_type_all_slots(self) -> None:
        battle, holder, readings = self._chances(["eq_hui_xiang"])
        # 主动战法 +1.5%：自带与携带主动都生效，突击不受影响。
        self.assertAlmostEqual(readings["probe_active"], 0.515, places=9)
        self.assertAlmostEqual(readings["probe_active_low"], 0.415, places=9)
        self.assertAlmostEqual(readings["probe_assault"], 0.6, places=9)
        params = _effective_params(battle, holder, "arena_activation_up")[0]
        self.assertAlmostEqual(params.rate, 0.015, places=9)
        self.assertEqual(params.skill_type, SkillType.ACTIVE)
        self.assertIsNone(params.skill_slot)

    def test_le_zou_active_type_three_percent(self) -> None:
        battle, holder, readings = self._chances(["eq_le_zou"])
        self.assertAlmostEqual(readings["probe_active"], 0.53, places=9)
        self.assertAlmostEqual(readings["probe_active_low"], 0.43, places=9)
        self.assertAlmostEqual(readings["probe_assault"], 0.6, places=9)
        params = _effective_params(battle, holder, "arena_activation_up")[0]
        self.assertAlmostEqual(params.rate, 0.03, places=9)
        self.assertEqual(params.skill_type, SkillType.ACTIVE)

    def test_hu_zhi_first_round_only(self) -> None:
        config = _mounted_config(
            ["eq_hu_zhi"],
            general_kwargs={"inherent_skill": "probe_active"},
            max_rounds=2,
        )
        battle = _build(config)
        holder = _unit(battle, "甲")
        inherent = _runtime_for(battle, holder, "probe_active")
        policy = battle.systems.state_effectiveness_policy
        marks: list[tuple[int, int, float]] = []

        def on_action_ended(event):
            if event.actor_id != holder.unit_id:
                return
            instances = policy.effective_instances(
                battle.context, holder.unit_id, "arena_activation_up"
            )
            chance = effective_activation_chance(
                battle.context, battle.systems, inherent
            )
            marks.append((event.round_no, len(instances), chance))

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, on_action_ended
        )
        battle.run()
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2])
        # 首回合：状态在场、发动率 0.5 + 15% = 0.65。
        self.assertEqual(marks[0][1], 1)
        self.assertAlmostEqual(marks[0][2], 0.65, places=9)
        # 第 2 回合：状态到期回落，发动率回 0.5。
        self.assertEqual(marks[1][1], 0)
        self.assertAlmostEqual(marks[1][2], 0.5, places=9)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【虎峙】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【技能发动率增加】", report)


# ---------------------------------------------------------------------------
# 会心 / 奇谋 / 倒戈 / 受疗
# ---------------------------------------------------------------------------

class DanLueTests(unittest.TestCase):
    """胆略：会心几率 +5% 与倒戈（兵刃吸血）5%。"""

    def test_state_params(self) -> None:
        battle = _build(_mounted_config(["eq_dan_lue"]))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_dan_lue"])
        critical = _effective_params(battle, holder, "critical")
        self.assertEqual(len(critical), 1)
        self.assertAlmostEqual(critical[0].chance, 0.05, places=9)
        self.assertAlmostEqual(critical[0].bonus, 0.0, places=9)
        lifesteal = _effective_params(battle, holder, "weapon_lifesteal")
        self.assertEqual(len(lifesteal), 1)
        self.assertAlmostEqual(_ratio_value(lifesteal[0].ratio), 0.05, places=9)

    def test_report_lines(self) -> None:
        result = simulate(
            _mounted_config(["eq_dan_lue"], max_rounds=2), seed=SEED
        )
        self.assertIn("发动特技【胆略】", result.report_text)  # v5.35 装备特技句式
        self.assertIn("获得状态【会心】", result.report_text)
        # 倒戈（weapon_lifesteal）注册名：获得状态【倒戈】；
        # 普攻命中后按 5% 吸血回恢复行。
        self.assertIn("获得状态【倒戈】", result.report_text)
        self.assertIn("恢复 ", result.report_text)


class WangDaoTests(unittest.TestCase):
    """王道：前 2 回合会心 20% 与奇谋 20%，第 3 回合回落。"""

    def test_params_and_round_boundary(self) -> None:
        battle = _build(_mounted_config(["eq_wang_dao"], max_rounds=3))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_wang_dao"])
        for state_id in ("critical", "strategy_critical"):
            params_list = _effective_params(battle, holder, state_id)
            self.assertEqual(len(params_list), 1, state_id)
            self.assertAlmostEqual(params_list[0].chance, 0.2, places=9, msg=state_id)
        marks = _presence_marks(
            battle, holder, ["critical", "strategy_critical"]
        )
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2, 3])
        for round_no, counts in marks:
            want = 1 if round_no <= 2 else 0
            for count in counts:
                self.assertEqual(count, want, f"第 {round_no} 回合")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【王道】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【会心】", report)
        self.assertIn("获得状态【奇谋】", report)


class NingShenTests(unittest.TestCase):
    """凝神：会心几率 +2%，整场。"""

    def test_params_and_whole_battle_presence(self) -> None:
        battle = _build(_mounted_config(["eq_ning_shen"], max_rounds=3))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_ning_shen"])
        params_list = _effective_params(battle, holder, "critical")
        self.assertEqual(len(params_list), 1)
        self.assertAlmostEqual(params_list[0].chance, 0.02, places=9)
        self.assertAlmostEqual(params_list[0].bonus, 0.0, places=9)
        marks = _presence_marks(battle, holder, ["critical"])
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2, 3])
        for round_no, counts in marks:
            self.assertEqual(counts[0], 1, f"第 {round_no} 回合仍应生效")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【凝神】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【会心】", report)


class HuaFuTests(unittest.TestCase):
    """华服：会心伤害 +12%（不加会心几率）。"""

    def test_state_params(self) -> None:
        battle = _build(_mounted_config(["eq_hua_fu"]))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_hua_fu"])
        params_list = _effective_params(battle, holder, "critical")
        self.assertEqual(len(params_list), 1)
        # effect_chance 0：不贡献会心几率；rate 0.12：会心触发时伤害 +12%。
        self.assertAlmostEqual(params_list[0].chance, 0.0, places=9)
        self.assertAlmostEqual(params_list[0].bonus, 0.12, places=9)

    def _holder_weapon_hits(self, skill_ids):
        config = _mounted_config(
            skill_ids,
            general_kwargs={"inherent_skill": "probe_weapon"},
            max_rounds=2,
        )
        report = simulate(config, seed=SEED).report_text
        return _hit_values(report, "的【探针兵刃】对 丙")

    def test_crit_damage_bonus_when_crit_triggers(self) -> None:
        # 垫片给 100% 会心几率：华服使每次会心伤害提高（+12% 加到会心加成池）。
        without = self._holder_weapon_hits(["eq_test_crit_chance"])
        with_eq = self._holder_weapon_hits(["eq_hua_fu", "eq_test_crit_chance"])
        self.assertEqual(len(without), 2)
        self.assertEqual(len(with_eq), 2)
        for base, boosted in zip(without, with_eq):
            self.assertGreater(
                boosted, base, f"会心伤害应提高：{base} -> {boosted}"
            )

    def test_no_crit_chance_added(self) -> None:
        # 只有华服：会心几率为 0，不产生任何伤害变化（同种子结果一致）。
        without = simulate(_mounted_config([], general_kwargs={
            "inherent_skill": "probe_weapon"}), seed=SEED)
        with_eq = simulate(_mounted_config(["eq_hua_fu"], general_kwargs={
            "inherent_skill": "probe_weapon"}), seed=SEED)
        self.assertEqual(without.final_troops, with_eq.final_troops)
        self.assertEqual(without.winner_team_id, with_eq.winner_team_id)

    def test_report_lines(self) -> None:
        result = simulate(_mounted_config(["eq_hua_fu"], max_rounds=2), seed=SEED)
        self.assertIn("发动特技【华服】", result.report_text)  # v5.35 装备特技句式
        self.assertIn("获得状态【会心】", result.report_text)


class QiDaoTests(unittest.TestCase):
    """祈祷：受到治疗时治疗效果提高 8%。"""

    def test_state_params(self) -> None:
        battle = _build(_mounted_config(["eq_qi_dao"]))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_qi_dao"])
        params_list = _effective_params(
            battle, holder, "runtime_received_recovery_bonus"
        )
        self.assertEqual(len(params_list), 1)
        self.assertAlmostEqual(_ratio_value(params_list[0].rate), 0.08, places=9)

    def test_heal_amount_increased_by_8_percent(self) -> None:
        # 自疗 1000：受疗提高后实际回复 1080（敌方重击保证不溢出）。
        def healed_amounts(skill_ids):
            config = _mounted_config(
                skill_ids,
                general_kwargs={"inherent_skill": "probe_heal"},
                generals_b=[_general("丙", speed=200, attack=500,
                                     inherent_skill="probe_big_hit")],
                max_rounds=2,
            )
            battle = _build(config)
            holder = _unit(battle, "甲")
            battle.run()
            return [
                (event.payload or {}).get("actual_recovery")
                for event in _heal_records(battle, holder)
            ]

        baseline = healed_amounts([])
        boosted = healed_amounts(["eq_qi_dao"])
        self.assertEqual(len(baseline), 2, "两回合各一次自疗")
        self.assertEqual(len(boosted), 2)
        for without, with_eq in zip(baseline, boosted):
            self.assertAlmostEqual(without, 1000.0, delta=1.0)
            self.assertAlmostEqual(with_eq, 1080.0, delta=1.0)

    def test_report_lines(self) -> None:
        result = simulate(_mounted_config(["eq_qi_dao"], max_rounds=2), seed=SEED)
        self.assertIn("发动特技【祈祷】", result.report_text)  # v5.35 装备特技句式
        self.assertIn("获得状态【受到治疗提升】", result.report_text)


# ---------------------------------------------------------------------------
# 类型化与通用增减伤
# ---------------------------------------------------------------------------

class TypedDamageReductionTests(unittest.TestCase):
    """精神（谋略 −5%）与精锐（兵刃 −5%）：参数 + 类型过滤功能断言。"""

    def _hits(self, skill_ids, enemy_skill, marker):
        config = _mounted_config(
            skill_ids,
            generals_b=[_general("丙", speed=200, attack=400,
                                 inherent_skill=enemy_skill)],
            max_rounds=2,
        )
        report = simulate(config, seed=SEED).report_text
        return _hit_values(report, marker)

    def test_jing_shen_params(self) -> None:
        battle = _build(_mounted_config(["eq_jing_shen"]))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_jing_shen"])
        params_list = _effective_params(battle, holder, "arena_incoming_down")
        self.assertEqual(len(params_list), 1)
        self.assertAlmostEqual(params_list[0].rate, 0.05, places=9)
        self.assertEqual(_damage_type_name(params_list[0].damage_type), "STRATEGY")

    def test_jing_shen_reduces_strategy_only(self) -> None:
        # 谋略战法命中逐次降低；普通攻击（兵刃）逐次不变。
        base_skill = self._hits([], "probe_strategy", "的【探针谋略】对 甲")
        reduced_skill = self._hits(
            ["eq_jing_shen"], "probe_strategy", "的【探针谋略】对 甲"
        )
        self.assertEqual(len(base_skill), 2)
        self.assertEqual(len(reduced_skill), 2)
        for base, reduced in zip(base_skill, reduced_skill):
            self.assertLess(reduced, base, f"谋略伤害应降低：{base} -> {reduced}")
        base_normal = self._hits([], "probe_strategy", "的普通攻击对 甲")
        with_eq_normal = self._hits(
            ["eq_jing_shen"], "probe_strategy", "的普通攻击对 甲"
        )
        self.assertEqual(base_normal, with_eq_normal, "兵刃普攻不应受影响")

    def test_jing_rui_params(self) -> None:
        battle = _build(_mounted_config(["eq_jing_rui"]))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_jing_rui"])
        params_list = _effective_params(battle, holder, "arena_incoming_down")
        self.assertEqual(len(params_list), 1)
        self.assertAlmostEqual(params_list[0].rate, 0.05, places=9)
        self.assertEqual(_damage_type_name(params_list[0].damage_type), "WEAPON")

    def test_jing_rui_reduces_weapon_only(self) -> None:
        # 兵刃战法命中逐次降低；谋略战法命中逐次不变。
        base_skill = self._hits([], "probe_weapon", "的【探针兵刃】对 甲")
        reduced_skill = self._hits(
            ["eq_jing_rui"], "probe_weapon", "的【探针兵刃】对 甲"
        )
        self.assertEqual(len(base_skill), 2)
        self.assertEqual(len(reduced_skill), 2)
        for base, reduced in zip(base_skill, reduced_skill):
            self.assertLess(reduced, base, f"兵刃伤害应降低：{base} -> {reduced}")
        base_strategy = self._hits([], "probe_strategy", "的【探针谋略】对 甲")
        with_eq_strategy = self._hits(
            ["eq_jing_rui"], "probe_strategy", "的【探针谋略】对 甲"
        )
        self.assertEqual(base_strategy, with_eq_strategy, "谋略伤害不应受影响")

    def test_typed_report_lines(self) -> None:
        result = simulate(_mounted_config(["eq_jing_shen"], max_rounds=2), seed=SEED)
        self.assertIn("发动特技【精神】", result.report_text)  # v5.35 装备特技句式
        self.assertIn("获得状态【受到伤害降低】", result.report_text)
        result = simulate(_mounted_config(["eq_jing_rui"], max_rounds=2), seed=SEED)
        self.assertIn("发动特技【精锐】", result.report_text)  # v5.35 装备特技句式
        self.assertIn("获得状态【受到伤害降低】", result.report_text)


class GangTiBaoZaoTests(unittest.TestCase):
    """刚体（受到伤害 −3%）与暴躁（造成伤害 +3%）：整场通用增减伤。"""

    def test_gang_ti_params_and_presence(self) -> None:
        battle = _build(_mounted_config(["eq_gang_ti"], max_rounds=3))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_gang_ti"])
        params_list = _effective_params(battle, holder, "arena_incoming_down")
        self.assertEqual(len(params_list), 1)
        self.assertAlmostEqual(params_list[0].rate, 0.03, places=9)
        self.assertIsNone(_damage_type_name(params_list[0].damage_type))
        marks = _presence_marks(battle, holder, ["arena_incoming_down"])
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2, 3])
        for round_no, counts in marks:
            self.assertEqual(counts[0], 1, f"第 {round_no} 回合仍应生效")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【刚体】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【受到伤害降低】", report)

    def test_bao_zao_params_and_presence(self) -> None:
        battle = _build(_mounted_config(["eq_bao_zao"], max_rounds=3))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_bao_zao"])
        params_list = _effective_params(battle, holder, "arena_outgoing_up")
        self.assertEqual(len(params_list), 1)
        self.assertAlmostEqual(params_list[0].rate, 0.03, places=9)
        marks = _presence_marks(battle, holder, ["arena_outgoing_up"])
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2, 3])
        for round_no, counts in marks:
            self.assertEqual(counts[0], 1, f"第 {round_no} 回合仍应生效")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【暴躁】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【造成伤害增加】", report)


class HuanJiaTests(unittest.TestCase):
    """擐甲：前 4 回合受到伤害降低 4%，第 5 回合回落。"""

    def test_params_and_round_boundary(self) -> None:
        battle = _build(_mounted_config(["eq_huan_jia"], max_rounds=5))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_huan_jia"])
        params_list = _effective_params(battle, holder, "arena_incoming_down")
        self.assertEqual(len(params_list), 1)
        self.assertAlmostEqual(params_list[0].rate, 0.04, places=9)
        marks = _presence_marks(battle, holder, ["arena_incoming_down"])
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2, 3, 4, 5])
        for round_no, counts in marks:
            self.assertEqual(counts[0], 1 if round_no <= 4 else 0, f"第 {round_no} 回合")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【擐甲】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【受到伤害降低】", report)


# ---------------------------------------------------------------------------
# 神算：首回合我军群体受到谋略伤害 −7%（受智力影响）
# ---------------------------------------------------------------------------

class ShenSuanTests(unittest.TestCase):
    """神算：目标我军群体（含本人）、按智力校准缩放、首回合边界。"""

    def _team_config(self, intelligence):
        return _battle_config(
            generals_a=[
                _general("甲", intelligence=intelligence,
                         equipment_skills=["eq_shen_suan"]),
                _general("乙", position="DEPUTY_1", intelligence=100),
            ],
            max_rounds=2,
        )

    def test_team_wide_targets_and_floor(self) -> None:
        battle = _build(self._team_config(100))
        jia = _unit(battle, "甲")
        yi = _unit(battle, "乙")
        bing = _unit(battle, "丙")
        _dispatch_equipment_pre_battle(battle, ["eq_shen_suan"])
        for unit in (jia, yi):
            params_list = _effective_params(battle, unit, "arena_incoming_down")
            self.assertEqual(len(params_list), 1, unit.name)
            # 智力 100 低于校准区间下限 → floor 保底 7%。
            self.assertAlmostEqual(params_list[0].rate, 0.07, places=9, msg=unit.name)
            self.assertEqual(
                _damage_type_name(params_list[0].damage_type), "STRATEGY", unit.name
            )
        # 敌军没有该状态。
        self.assertEqual(
            _effective_params(battle, bing, "arena_incoming_down"), []
        )

    def test_rate_scaling_calibration_anchors(self) -> None:
        # 校准锚点：智力 348.04 → 倍率 2（14%）；智力 440.44 → 倍率 3（21%）。
        for intelligence, want in ((SHEN_SUAN_CAL1, 0.14), (SHEN_SUAN_CAL2, 0.21)):
            with self.subTest(intelligence=intelligence):
                battle = _build(self._team_config(intelligence))
                jia = _unit(battle, "甲")
                _dispatch_equipment_pre_battle(battle, ["eq_shen_suan"])
                params = _effective_params(battle, jia, "arena_incoming_down")[0]
                self.assertAlmostEqual(params.rate, want, places=6)

    def test_rate_floor_at_zhuge_liang_panel(self) -> None:
        # 诸葛亮 50 级智力面板 247：倍率 0.9065 → floor 保底 7%。
        battle = _build(self._team_config(247))
        jia = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_shen_suan"])
        params = _effective_params(battle, jia, "arena_incoming_down")[0]
        self.assertAlmostEqual(params.rate, 0.07, places=9)

    def test_first_round_boundary(self) -> None:
        battle = _build(self._team_config(100))
        jia = _unit(battle, "甲")
        marks = _presence_marks(battle, jia, ["arena_incoming_down"])
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2])
        self.assertEqual(marks[0][1], (1,), "首回合应生效")
        self.assertEqual(marks[1][1], (0,), "第 2 回合应回落")

    def test_report_lines(self) -> None:
        result = simulate(self._team_config(100), seed=SEED)
        self.assertIn("发动特技【神算】", result.report_text)  # v5.35 装备特技句式
        # 我军群体：甲、乙各一行「获得状态【受到伤害降低】」。
        self.assertGreaterEqual(
            result.report_text.count("获得状态【受到伤害降低】"), 2
        )


# ---------------------------------------------------------------------------
# 属性类：雍雅 / 神威 / 破势 / 兴师 / 沉势
# ---------------------------------------------------------------------------

class YongYaTests(unittest.TestCase):
    """雍雅：速度 −20%、智力 +3%（施加时刻实时换算，整场）。"""

    def test_attribute_values_and_report(self) -> None:
        battle = _build(_mounted_config(["eq_yong_ya"], max_rounds=3))
        holder = _unit(battle, "甲")
        speed_marks = _attribute_marks(battle, holder, "SPEED")
        self.assertEqual([round_no for round_no, *_ in speed_marks], [1, 2, 3])
        for round_no, value in speed_marks:
            self.assertAlmostEqual(value, 104.0, delta=1e-6,
                                   msg=f"第 {round_no} 回合速度应为 104")
        battle = _build(_mounted_config(["eq_yong_ya"], max_rounds=3))
        holder = _unit(battle, "甲")
        intelligence_marks = _attribute_marks(battle, holder, "INTELLIGENCE")
        for round_no, value in intelligence_marks:
            self.assertAlmostEqual(value, 103.0, delta=1e-6,
                                   msg=f"第 {round_no} 回合智力应为 103")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【雍雅】", report)  # v5.35 装备特技句式
        self.assertIn(
            "速度 降低当前值（130）的20.0%（130.0 → 104.0）", report
        )
        self.assertIn(
            "智力 提高当前值（100）的3.0%（100.0 → 103.0）", report
        )


class ShenWeiTests(unittest.TestCase):
    """神威：武力 +18（受速度影响，校准 a=−15.836 / b=92.4，floor 18）。"""

    def _attack_marks(self, speed):
        battle = _build(
            _mounted_config(["eq_shen_wei"], max_rounds=2,
                            general_kwargs={"speed": speed, "attack": 240})
        )
        holder = _unit(battle, "甲")
        return _attribute_marks(battle, holder, "ATTACK")

    def test_scaling_anchor_doubles_at_cal(self) -> None:
        # 速度 = 校准锚点 200.6356 → 倍率 2 → +36（理论值 35.99992，a 保留 3 位）。
        marks = self._attack_marks(SHEN_WEI_CAL1)
        expected = 18 * (SHEN_WEI_CAL1 + SHEN_WEI_A) / SHEN_WEI_B
        for round_no, value in marks:
            self.assertAlmostEqual(
                value, 240 + expected, delta=1e-3,
                msg=f"第 {round_no} 回合武力应为 {240 + expected:.3f}",
            )

    def test_floor_keeps_base_value(self) -> None:
        # 速度 60：倍率 0.478 → 8.6 点 → floor 保底 +18。
        marks = self._attack_marks(60)
        for round_no, value in marks:
            self.assertAlmostEqual(value, 258.0, delta=1e-6,
                                   msg=f"第 {round_no} 回合武力应为 258")
        result = simulate(
            _mounted_config(["eq_shen_wei"], max_rounds=2,
                            general_kwargs={"speed": 60, "attack": 240}),
            seed=SEED,
        )
        self.assertIn("发动特技【神威】", result.report_text)  # v5.35 装备特技句式
        self.assertIn("武力 +18（240.0 → 258.0）", result.report_text)

    def test_ma_chao_panel_speed(self) -> None:
        # 马超（权威库 50 级速度 135.33）面板：+23.277 点（≈1.293 倍）。
        marks = self._attack_marks(SHEN_WEI_PANEL)
        expected = 18 * (SHEN_WEI_PANEL + SHEN_WEI_A) / SHEN_WEI_B
        self.assertAlmostEqual(expected, 23.2774, delta=1e-3)
        for _, value in marks:
            self.assertAlmostEqual(value, 240 + expected, delta=1e-3)


class PoShiTests(unittest.TestCase):
    """破势：前 2 回合统率 +15%，第 3 回合回落。"""

    def test_round_boundary_values_and_report(self) -> None:
        battle = _build(
            _mounted_config(["eq_po_shi"], max_rounds=3,
                            general_kwargs={"defense": 200})
        )
        holder = _unit(battle, "甲")
        marks = _attribute_marks(battle, holder, "DEFENSE")
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2, 3])
        for round_no, value in marks:
            want = 230.0 if round_no <= 2 else 200.0
            self.assertAlmostEqual(value, want, delta=1e-6,
                                   msg=f"第 {round_no} 回合统率应为 {want}")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【破势】", report)  # v5.35 装备特技句式
        self.assertIn(
            "统率 提高当前值（200）的15.0%（200.0 → 230.0）", report
        )


class XingShiTests(unittest.TestCase):
    """兴师：武力提升值为智力属性的 10%（施加时刻实时换算）。"""

    def test_attribute_value_and_report(self) -> None:
        battle = _build(
            _mounted_config(["eq_xing_shi"], max_rounds=2,
                            general_kwargs={"intelligence": 150, "attack": 240})
        )
        holder = _unit(battle, "甲")
        marks = _attribute_marks(battle, holder, "ATTACK")
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2])
        for round_no, value in marks:
            self.assertAlmostEqual(value, 255.0, delta=1e-6,
                                   msg=f"第 {round_no} 回合武力应为 255")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【兴师】", report)  # v5.35 装备特技句式
        self.assertIn("武力 +15（240.0 → 255.0）", report)


class ChenShiTests(unittest.TestCase):
    """沉势：速度 −15、会心率 +3%（整场）。"""

    def test_speed_value(self) -> None:
        battle = _build(_mounted_config(["eq_chen_shi"], max_rounds=3))
        holder = _unit(battle, "甲")
        marks = _attribute_marks(battle, holder, "SPEED")
        self.assertEqual([round_no for round_no, *_ in marks], [1, 2, 3])
        for round_no, value in marks:
            self.assertAlmostEqual(value, 115.0, delta=1e-6,
                                   msg=f"第 {round_no} 回合速度应为 115")

    def test_crit_param_and_report(self) -> None:
        battle = _build(_mounted_config(["eq_chen_shi"], max_rounds=3))
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_chen_shi"])
        params_list = _effective_params(battle, holder, "critical")
        self.assertEqual(len(params_list), 1)
        self.assertAlmostEqual(params_list[0].chance, 0.03, places=9)
        self.assertAlmostEqual(params_list[0].bonus, 0.0, places=9)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【沉势】", report)  # v5.35 装备特技句式
        self.assertIn("速度 -15（130.0 → 115.0）", report)
        self.assertIn("获得状态【会心】", report)


# ---------------------------------------------------------------------------
# 神医：第 5-8 回合自身急救（治疗率 30%，受智力影响）
# ---------------------------------------------------------------------------

class ShenYiTests(unittest.TestCase):
    """神医：第 5 回合一次性施加、持续到战斗结束（第 5-8 回合窗口）。"""

    def _config(self, intelligence):
        return _mounted_config(
            ["eq_shen_yi"],
            general_kwargs={"intelligence": intelligence},
            max_rounds=9,
        )

    def test_first_aid_window_and_params(self) -> None:
        battle = _build(self._config(200))
        holder = _unit(battle, "甲")
        marks = _presence_marks(battle, holder, ["first_aid"])
        rounds = [round_no for round_no, *_ in marks]
        self.assertEqual(rounds, list(range(1, 10)), "持有者 9 回合都有行动")
        # 第 5 回合一次性施加、duration 99 持续到战斗结束（原文窗口第 5-8
        # 回合 = 三战 8 回合制的战斗尾声；9 回合配置下第 9 回合仍在场，
        # 且全程单实例不随回合叠加）。
        for round_no, counts in marks:
            want = 0 if round_no <= 4 else 1
            self.assertEqual(
                counts[0], want, f"第 {round_no} 回合急救实例数应为 {want}"
            )

    def test_heal_coefficient_params(self) -> None:
        # 急救在第 5 回合行动开始施加（手调战前派发不满足回合条件，故走完整战斗）。
        battle = _build(self._config(200))
        holder = _unit(battle, "甲")
        policy = battle.systems.state_effectiveness_policy
        seen: list = []

        def on_action_ended(event):
            if event.actor_id != holder.unit_id:
                return
            for instance in policy.effective_instances(
                battle.context, holder.unit_id, "first_aid"
            ):
                seen.append(instance.runtime_params)

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, on_action_ended
        )
        battle.run()
        self.assertTrue(seen, "第 5-8 回合应能观察到急救状态")
        params = seen[0]
        self.assertAlmostEqual(params.probability, 1.0, places=9)
        self.assertEqual(params.treatment_attribute, "INTELLIGENCE")
        self.assertAlmostEqual(
            float(params.recovery_potency_context.heal_coefficient), 0.3, places=9
        )
        # 只施加一次（第 5-9 回合观察到的都是同一实例参数，不随回合叠加）。
        self.assertEqual(len(seen), 5, "第 5 回合后每回合都是同一实例")

    def test_heal_scales_with_intelligence(self) -> None:
        # 治疗率 30% 受智力影响（加法口径）：智力差 100 → 每次治疗差 30。
        def heals(intelligence):
            battle = _build(self._config(intelligence))
            holder = _unit(battle, "甲")
            battle.run()
            return [
                (event.payload or {}).get("actual_recovery") or 0.0
                for event in _heal_records(battle, holder)
            ]

        low = heals(200)
        high = heals(300)
        self.assertTrue(low, "智力 200 也应有急救治疗")
        self.assertEqual(len(low), len(high), "两次运行治疗次数一致")
        for without, with_int in zip(low, high):
            self.assertAlmostEqual(with_int - without, 30.0, delta=1.01)

    def test_report_lines(self) -> None:
        result = simulate(self._config(200), seed=SEED)
        self.assertIn("发动特技【神医】", result.report_text)  # v5.35 装备特技句式
        self.assertIn("获得状态【急救】", result.report_text)


# ---------------------------------------------------------------------------
# 多特技同挂
# ---------------------------------------------------------------------------

class TwoEquipmentSlotsTests(unittest.TestCase):
    """每将最多 2 个装备特技：凝神 + 刚体同挂各自生效。"""

    def test_two_skills_both_apply(self) -> None:
        result = simulate(
            _mounted_config(["eq_ning_shen", "eq_gang_ti"], max_rounds=2),
            seed=SEED,
        )
        self.assertIn("发动特技【凝神】", result.report_text)  # v5.35 装备特技句式
        self.assertIn("发动特技【刚体】", result.report_text)  # v5.35 装备特技句式
        battle = _build(
            _mounted_config(["eq_ning_shen", "eq_gang_ti"], max_rounds=2)
        )
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(
            battle, ["eq_ning_shen", "eq_gang_ti"]
        )
        critical = _effective_params(battle, holder, "critical")
        self.assertEqual(len(critical), 1)
        self.assertAlmostEqual(critical[0].chance, 0.02, places=9)
        incoming = _effective_params(battle, holder, "arena_incoming_down")
        self.assertEqual(len(incoming), 1)
        self.assertAlmostEqual(incoming[0].rate, 0.03, places=9)


if __name__ == "__main__":
    unittest.main()

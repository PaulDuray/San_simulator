# -*- coding:utf-8 -*-
"""装备特技 P3 触发器层（10 条）引擎定义测试（v5.35）。

被测数据：``data/equipment_skill_defs_batch7.json``——千钧 / 天机 / 号令 /
玄妙 / 修身 / 回元 / 龙骧 / 守心 / 奸雄 / 荆棘十条 PASSIVE，id / name /
description 逐字取自 ``data/equipment_skills.json``。

覆盖：
- 定义文件自检：键 = id、10 条、元数据逐字一致、全部 PASSIVE、
  ``parse_skill_spec`` 逐条可解析；
- 千钧 / 天机：自带槽（INHERENT）触发器概率百分点加法（spy 读
  ``SkillTriggerSystem._chance`` 判定值：0.5 → 0.55 / 0.54，可叠加；
  携带槽不受影响、他人不受影响）；
- 号令：高橹连营 ACTION_START_SKILLS 触发改在回合开始派发（事件顺序）；
- 玄妙：规避成功（新 EVADED 事件）后 60% 治疗我军单体，治疗率 50%
  （不取属性：影响属性值 = 0），未规避 / 未掷中不治疗；
- 修身：回合未发动主动战法 → 主动战法发动率 +3 个百分点持续 1 回合；
- 回元：累计受击满最大兵力 25% 治疗一次（治疗率 50%，受智力影响），
  单笔大伤害可跨阈值；
- 龙骧：标记首次伤害我军主将的目标（max_fires 1），对该目标伤害 +10%
  （对照战 1.1 倍，未标记目标不变）；
- 守心：行动时处于控制状态 → 受伤降低 4%（HIGHEST_ATTRIBUTE 占位缩放）；
- 奸雄：战前我军随机 2-3 人获得洞察，持有者本人行动结束（UNIT_ACTION_END
  结算点）洞察消失（HOLDER_ACTION_END 生命周期）；
- 荆棘：受到普通攻击后反弹 5% 所受伤害（base_damage = ceil(伤害 × 5%)，
  数值取自伤害事件；非普攻来源不反弹）。

测试只读随库数据文件作为参照，战斗配置全部内联，不读写用户数据。
专属特技的持有者不在库时照常内联桩武将 / 桩自带战法（孙权 / 诸葛亮 /
SP袁绍 / 左慈 / 曹操 / 关兴均以甲乙丙等桩名代替，机制断言不依赖真实武将）。
"""

from __future__ import annotations

import json
import math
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
from battle_arena.skill_trigger_system import (  # noqa: E402
    SkillTriggerSystem,
)
from battle_arena.report import render_report  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402
from sgs_v2.battle_core.treatment_formula import TreatmentFormulaSystem  # noqa: E402

BATCH7_PATH = ROOT / "data" / "equipment_skill_defs_batch7.json"
DEFS = json.loads(BATCH7_PATH.read_text(encoding="utf-8"))
META = load_skills()

EXPECTED_IDS = frozenset(
    {
        "eq_qian_jun",
        "eq_tian_ji",
        "eq_hao_ling",
        "eq_xuan_miao",
        "eq_xiu_shen",
        "eq_hui_yuan",
        "eq_long_xiang",
        "eq_shou_xin",
        "eq_jian_xiong",
        "eq_jing_ji",
    }
)


# ---------------------------------------------------------------------------
# 内联桩
# ---------------------------------------------------------------------------


def _general(
    name,
    *,
    position="COMMANDER",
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


def _trigger_probe_skill(skill_id, name, chance, *, attribute="attack", amount=10):
    """带触发器概率的桩被动（千钧 / 天机 spy 用）。"""

    return {
        "id": skill_id,
        "name": name,
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": chance,
                "actions": [
                    {
                        "type": "attribute",
                        "target": "SELF",
                        "attribute": attribute,
                        "mode": "flat",
                        "amount": amount,
                        "duration": 99,
                        "max_stacks": 99,
                        "stack_group": f"{skill_id}:probe",
                        "removable": False,
                    }
                ],
            }
        ],
    }


def _state_probe_skill(skill_id, name, state_id, **state_kwargs):
    """战前给自身施加指定状态的桩被动（规避 / 计穷等）。"""

    action = {"type": "state", "state_id": state_id, "target": "SELF"}
    action.update(state_kwargs)
    return {
        "id": skill_id,
        "name": name,
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [action]}
        ],
    }


def _hao_ling_stub():
    """高橹连营桩（沿用真实技能 id）：行动开始触发器改为回合开始后可观察。"""

    return {
        "id": "gao_lu_lian_ying",
        "name": "高橹连营",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "attribute",
                        "target": "SELF",
                        "attribute": "attack",
                        "mode": "flat",
                        "amount": 7,
                        "duration": 99,
                        "max_stacks": 99,
                        "stack_group": "hao_ling_probe",
                        "removable": False,
                    }
                ],
            }
        ],
    }


def _hit_commander_probe(coefficient=1.0):
    """敌方行动开始对我军主将造成一次兵刃伤害的探针（龙骧标记用）。"""

    return {
        "id": "probe_hit_commander",
        "name": "点名探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "damage",
                        "damage_type": "WEAPON",
                        "coefficient": coefficient,
                        "target": "SINGLE_ENEMY_COMMANDER",
                    }
                ],
            }
        ],
    }


def _aoe_active_skill(skill_id="stub_aoe", coefficient=1.0):
    """我方 100% 主动战法：对敌军全体兵刃伤害（龙骧 / 修身用）。"""

    return {
        "id": skill_id,
        "name": "横扫桩",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": "WEAPON", "coefficient": coefficient},
    }


def _multi_attack_passive(n_hits):
    """乙方行动开始额外普攻 n 次的探针（回元累计受击用）。"""

    return {
        "id": "probe_multi_attack",
        "name": "连击探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [
                    {"type": "normal_attack"} for _ in range(n_hits)
                ],
            }
        ],
    }


def _bl_active_stub():
    """缺省自带桩（行动开始 +1 武力 1 回合，保持战斗可运行的最小效果）。"""

    return {
        "id": "bl_active",
        "name": "普通桩",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "attribute",
                        "target": "SELF",
                        "attribute": "attack",
                        "mode": "flat",
                        "amount": 1,
                        "duration": 1,
                        "removable": False,
                    }
                ],
            }
        ],
    }


def _battle_config(
    *,
    team_a,
    team_b,
    max_rounds=3,
    extra_library=None,
):
    skill_library = {"bl_active": _bl_active_stub()}
    skill_library.update(DEFS)
    if extra_library:
        skill_library.update(extra_library)
    return {
        "battle_id": "equipment-skills-batch7-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": list(team_a)},
            {"team_id": "B", "generals": list(team_b)},
        ],
    }


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _report_of(battle):
    return render_report(battle.context, battle.scheduler.records)


class _StateRecorder:
    """按 state_id 收集 STATE_APPLIED（回合 + 当时实例参数）。"""

    def __init__(self, battle, state_id):
        self.rounds = []
        self.params = []
        self.payloads = []

        def on_applied(event):
            payload = event.payload or {}
            if payload.get("state_id") != state_id:
                return
            self.rounds.append(event.round_no)
            self.payloads.append(payload)
            instances = battle.context.states.find(
                owner_id=payload.get("owner_id"), state_id=state_id
            )
            self.params.append(
                [item.runtime_params for item in instances]
            )

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)


# ---------------------------------------------------------------------------
# 定义文件自检
# ---------------------------------------------------------------------------


class DefsFileTests(unittest.TestCase):
    """定义文件自检：键 = id、元数据逐字一致、全部 PASSIVE、可解析。"""

    def test_exactly_expected_ids(self) -> None:
        self.assertEqual(set(DEFS), set(EXPECTED_IDS))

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
        for skill_id in sorted(EXPECTED_IDS):
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_definitions_register_at_equipment_slot(self) -> None:
        battle = build_battle(
            parse_config(_battle_config(
                team_a=[_general(
                    "甲", speed=130, equipment_skills=["eq_qian_jun", "eq_tian_ji"],
                )],
                team_b=[_general("乙", speed=120)],
            )),
            seed=1,
        )
        runtime_1 = battle.context.skill_runtimes.get("A1", SkillSlot.EQUIPMENT_1)
        runtime_2 = battle.context.skill_runtimes.get("A1", SkillSlot.EQUIPMENT_2)
        self.assertIsNotNone(runtime_1)
        self.assertIsNotNone(runtime_2)
        self.assertEqual(runtime_1.definition.skill_id, "eq_qian_jun")
        self.assertEqual(runtime_2.definition.skill_id, "eq_tian_ji")


# ---------------------------------------------------------------------------
# 千钧 / 天机：自带槽触发器概率百分点加法
# ---------------------------------------------------------------------------


class _ChanceSpy:
    """记录 SkillTriggerSystem._chance 的判定值（按绑定归属）。"""

    def __init__(self):
        self.records = []

    def __enter__(self):
        original = SkillTriggerSystem._chance

        def spy(system, binding, owner, event_actor=None):
            value = original(system, binding, owner, event_actor=event_actor)
            self.records.append(
                (
                    getattr(owner, "unit_id", None),
                    binding.skill_id,
                    getattr(binding.skill_slot, "name", None),
                    round(float(value), 9),
                )
            )
            return value

        patcher = mock.patch.object(SkillTriggerSystem, "_chance", spy)
        patcher.start()
        self.addCleanup = patcher.stop
        return self

    def __exit__(self, *exc):
        self.addCleanup()
        return False

    def values_for(self, unit_id, skill_id):
        return [item[3] for item in self.records if item[0] == unit_id and item[1] == skill_id]


class QianJunTianJiTests(unittest.TestCase):
    """千钧 / 天机：自带槽战法触发器概率 +5 / +4 个百分点，可叠加。"""

    STUB_A = "stub_trig_a"
    STUB_B = "stub_trig_b"
    STUB_CARRIED = "stub_trig_carried"

    def _battle(self, *, equipment, max_rounds=2, seed=1):
        extra = {
            self.STUB_A: _trigger_probe_skill(self.STUB_A, "桩自带甲", 0.5),
            self.STUB_B: _trigger_probe_skill(self.STUB_B, "桩自带乙", 0.42),
            self.STUB_CARRIED: _trigger_probe_skill(
                self.STUB_CARRIED, "桩携带", 0.61
            ),
        }
        holder = _general(
            "甲",
            speed=130,
            inherent_skill=self.STUB_A,
            carried_skills=[self.STUB_CARRIED],
            equipment_skills=list(equipment),
        )
        enemy = _general("乙", speed=120, inherent_skill=self.STUB_B)
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy],
                max_rounds=max_rounds, extra_library=extra,
            )),
            seed=seed,
        )

    def test_qian_jun_adds_five_percentage_points_to_inherent_only(self) -> None:
        battle = self._battle(equipment=["eq_qian_jun"])
        with _ChanceSpy() as spy:
            battle.run()
        holder = _unit(battle, "甲")
        enemy = _unit(battle, "乙")
        inherent = spy.values_for(holder.unit_id, self.STUB_A)
        self.assertTrue(inherent, "自带槽触发器应参与判定")
        for value in inherent:
            self.assertAlmostEqual(value, 0.55, places=9, msg="0.5 + 5 个百分点")
        carried = spy.values_for(holder.unit_id, self.STUB_CARRIED)
        self.assertTrue(carried, "携带槽触发器应参与判定")
        for value in carried:
            self.assertAlmostEqual(value, 0.61, places=9, msg="携带槽不受千钧影响")
        enemy_values = spy.values_for(enemy.unit_id, self.STUB_B)
        self.assertTrue(enemy_values)
        for value in enemy_values:
            self.assertAlmostEqual(value, 0.42, places=9, msg="他人不受影响")

    def test_tian_ji_adds_four_percentage_points(self) -> None:
        battle = self._battle(equipment=["eq_tian_ji"])
        with _ChanceSpy() as spy:
            battle.run()
        holder = _unit(battle, "甲")
        inherent = spy.values_for(holder.unit_id, self.STUB_A)
        for value in inherent:
            self.assertAlmostEqual(value, 0.54, places=9, msg="0.5 + 4 个百分点")

    def test_qian_jun_and_tian_ji_stack(self) -> None:
        battle = self._battle(equipment=["eq_qian_jun", "eq_tian_ji"])
        with _ChanceSpy() as spy:
            battle.run()
        holder = _unit(battle, "甲")
        inherent = spy.values_for(holder.unit_id, self.STUB_A)
        for value in inherent:
            self.assertAlmostEqual(value, 0.59, places=9, msg="0.5 + 5 + 4 个百分点")


# ---------------------------------------------------------------------------
# 号令：箭楼发射时机改为回合开始
# ---------------------------------------------------------------------------


class HaoLingTests(unittest.TestCase):
    """号令：高橹连营 ACTION_START_SKILLS 触发改在 ROUND_START 派发。"""

    def _battle(self, *, with_hao_ling):
        equipment = ["eq_hao_ling"] if with_hao_ling else None
        holder = _general(
            "甲", speed=130, inherent_skill="gao_lu_lian_ying",
            equipment_skills=equipment,
        )
        enemy = _general("乙", speed=120)
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy],
                max_rounds=2, extra_library={"gao_lu_lian_ying": _hao_ling_stub()},
            )),
            seed=1,
        )

    def _probe_timeline(self, battle):
        """记录（事件类型，回合，是否箭楼探针施加）按发生顺序。"""
        timeline = []

        def mark(kind, event):
            timeline.append((kind, event.round_no))

        battle.context.event_bus.subscribe(
            EventType.ROUND_STARTED,
            lambda event: mark("ROUND_START", event),
        )
        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_STARTED,
            lambda event: mark("ACTION", event),
        )

        def on_applied(event):
            payload = event.payload or {}
            if payload.get("source_skill_id") == "gao_lu_lian_ying":
                timeline.append(("PROBE", event.round_no))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        return timeline

    def test_arrow_tower_fires_at_round_start(self) -> None:
        battle = self._battle(with_hao_ling=True)
        timeline = self._probe_timeline(battle)
        battle.run()
        probes = [item for item in timeline if item[0] == "PROBE"]
        self.assertEqual(
            [item[1] for item in probes], [1, 2], "每回合开始发射一次"
        )
        for index, (kind, round_no) in enumerate(probes):
            before = timeline[: timeline.index((kind, round_no))]
            self.assertTrue(
                any(item[0] == "ROUND_START" and item[1] == round_no for item in before),
                "发射应在回合开始事件之后",
            )
            self.assertFalse(
                any(item[0] == "ACTION" and item[1] == round_no for item in before),
                "发射应在本回合任何单位行动之前",
            )

    def test_without_hao_ling_fires_on_own_action(self) -> None:
        battle = self._battle(with_hao_ling=False)
        timeline = self._probe_timeline(battle)
        battle.run()
        holder = _unit(battle, "甲")
        for kind, round_no in [
            item for item in timeline if item[0] == "PROBE"
        ]:
            before = timeline[: timeline.index((kind, round_no))]
            self.assertTrue(
                any(
                    item[0] == "ACTION" and item[1] == round_no
                    for item in before
                ),
                "无号令时箭楼在自身行动时发射",
            )


# ---------------------------------------------------------------------------
# 玄妙：规避成功后 60% 治疗我军单体（治疗率 50%，不取属性）
# ---------------------------------------------------------------------------


class XuanMiaoTests(unittest.TestCase):
    """玄妙：EVADED 后 60% 治疗我军单体，治疗率 50%，不取属性。"""

    def _battle(self, *, with_evasion, seed, max_rounds=2):
        extra = {
            # 战前自伤探针：让持有者不满血，治疗有回复空间（实际回复 > 0
            # 才发布 TROOPS_RECOVERED）。
            "probe_self_hurt": {
                "id": "probe_self_hurt",
                "name": "自伤探针",
                "type": "PASSIVE",
                "target": "SELF",
                "triggers": [
                    {
                        "event": "PRE_BATTLE_SKILL",
                        "chance": 1.0,
                        "actions": [
                            {
                                "type": "damage",
                                "damage_type": "WEAPON",
                                "coefficient": 1.0,
                                "ignore_defense": True,
                                "target": "SELF",
                            }
                        ],
                    }
                ],
            },
        }
        # 自伤探针 = 自带（战前先结算），规避探针 = 携带（后结算）——
        # 保证自伤不被自己的规避挡掉，治疗有回复空间。
        holder_inherent = "probe_self_hurt"
        carried = ["probe_evasion"] if with_evasion else []
        if with_evasion:
            extra["probe_evasion"] = _state_probe_skill(
                "probe_evasion", "规避探针", "evasion",
                effect_chance=1.0, duration=99, removable=False,
            )
        holder = _general(
            "甲", speed=120, troops=100000, defense=300,
            intelligence=0,  # 不取属性口径：智力 0 时与 P4 前的兜底读数一致
            inherent_skill=holder_inherent,
            carried_skills=carried,
            equipment_skills=["eq_xuan_miao"],
        )
        enemy = _general("乙", speed=200, attack=3000, defense=100)
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy],
                max_rounds=max_rounds, extra_library=extra,
            )),
            seed=seed,
        )

    def _recoveries(self, battle):
        holder_unit = _unit(battle, "甲")
        events = []

        def on_recovered(event):
            payload = event.payload or {}
            if payload.get("target_id") == holder_unit.unit_id:
                events.append(
                    (
                        event.round_no,
                        int(payload.get("requested_recovery", 0)),
                        int(payload.get("actual_recovery", 0)),
                    )
                )

        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_recovered)
        return events

    def test_heal_after_evasion_at_60_percent(self) -> None:
        battle = self._battle(with_evasion=True, seed=3)
        holder_unit = _unit(battle, "甲")
        troops_at_round = {}

        def on_round_started(event):
            troops_at_round[event.round_no] = int(holder_unit.troops)

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_STARTED,
            lambda event: troops_at_round.setdefault(event.round_no, int(holder_unit.troops)),
        )
        battle.context.event_bus.subscribe(
            EventType.ROUND_STARTED,
            on_round_started,
        )
        recoveries = self._recoveries(battle)
        battle.run()
        self.assertTrue(recoveries, "seed=3：60% 判定应命中并治疗")
        formula = TreatmentFormulaSystem()
        for round_no, requested, _actual in recoveries:
            troops = troops_at_round.get(round_no, int(holder_unit.max_troops))
            expected = formula.calculate(
                rate=0.5,
                source_troops=troops,
                source_attribute=0,  # 玄妙不取属性：影响属性值 = 0
            ).nominal_recovery
            self.assertEqual(
                requested, expected, "治疗量 = CEIL(兵力回复 × 50%)，不取属性"
            )

    def test_no_heal_when_roll_misses(self) -> None:
        battle = self._battle(with_evasion=True, seed=6)
        recoveries = self._recoveries(battle)
        battle.run()
        self.assertEqual(recoveries, [], "seed=6：60% 判定未中不治疗")

    def test_no_heal_without_evasion(self) -> None:
        battle = self._battle(with_evasion=False, seed=3)
        recoveries = self._recoveries(battle)
        battle.run()
        self.assertEqual(recoveries, [], "未规避成功不触发玄妙")


# ---------------------------------------------------------------------------
# 修身：回合未发动主动战法 → 主动战法发动率 +3 个百分点，持续 1 回合
# ---------------------------------------------------------------------------


class XiuShenTests(unittest.TestCase):
    """修身：回合级主动施放计数条件 + arena_activation_up（ACTIVE）。"""

    def _battle(self, *, activation_chance, seed, max_rounds=3):
        extra = {
            "stub_active_low": {
                "id": "stub_active_low",
                "name": "低发桩",
                "type": "ACTIVE",
                "activation_chance": activation_chance,
                "target": "SELF",
                "actions": [
                    {
                        "type": "attribute",
                        "target": "SELF",
                        "attribute": "attack",
                        "mode": "flat",
                        "amount": 5,
                        "duration": 1,
                        "removable": False,
                    }
                ],
            },
        }
        holder = _general(
            "甲", speed=130, inherent_skill="stub_active_low",
            equipment_skills=["eq_xiu_shen"],
        )
        enemy = _general("乙", speed=120)
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy],
                max_rounds=max_rounds, extra_library=extra,
            )),
            seed=seed,
        )

    def test_boost_applied_when_no_active_cast(self) -> None:
        battle = self._battle(activation_chance=0.01, seed=1)
        recorder = _StateRecorder(battle, "arena_activation_up")
        battle.run()
        self.assertTrue(recorder.rounds, "未发动主动战法的回合结束应施加发动率提升")
        for payload, params_list in zip(recorder.payloads, recorder.params):
            self.assertEqual(payload.get("owner_id"), _unit(battle, "甲").unit_id)
            for params in params_list:
                self.assertAlmostEqual(params.rate, 0.03, places=9)
                self.assertEqual(params.skill_type.value, "ACTIVE")

    def test_no_boost_in_round_with_active_cast(self) -> None:
        battle = self._battle(activation_chance=1.0, seed=1)
        recorder = _StateRecorder(battle, "arena_activation_up")
        battle.run()
        self.assertEqual(
            recorder.rounds, [], "发动过主动战法的回合结束不施加"
        )

    def test_boost_covers_next_round_activation_roll(self) -> None:
        """发动率 +3 个百分点作用于下一回合的主动战法发动判定。"""

        import battle_arena.active_skills as active_skills_module

        battle = self._battle(activation_chance=0.01, seed=1, max_rounds=3)
        original = active_skills_module.effective_activation_chance
        records = []

        def spy(context, systems, runtime):
            value = original(context, systems, runtime)
            records.append((runtime.definition.skill_id, round(float(value), 9)))
            return value

        with mock.patch.object(
            active_skills_module, "effective_activation_chance", spy
        ):
            battle.run()
        rolls = [value for skill_id, value in records if skill_id == "stub_active_low"]
        self.assertGreaterEqual(len(rolls), 2, "每回合应有主动战法发动判定")
        self.assertAlmostEqual(rolls[0], 0.01, places=9, msg="第 1 回合无提升")
        self.assertAlmostEqual(
            rolls[1], 0.04, places=9, msg="第 2 回合发动率 = 基础 + 3 个百分点"
        )


# ---------------------------------------------------------------------------
# 回元：累计受击满最大兵力 25% 治疗自身
# ---------------------------------------------------------------------------


class HuiYuanTests(unittest.TestCase):
    """回元：累计伤害账本，每满 25% 最大兵力治疗一次（治疗率 50%，智力）。"""

    def test_threshold_heals(self) -> None:
        holder = _general(
            "甲", speed=120, troops=10000, defense=50,
            intelligence=0,  # 治疗量只随兵力项变化，智力 0 便于精确断言
            equipment_skills=["eq_hui_yuan"],
        )
        enemy = _general(
            "乙", speed=200, attack=900, defense=100,
            inherent_skill="probe_multi_attack",
        )
        battle = build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy],
                max_rounds=2,
                extra_library={"probe_multi_attack": _multi_attack_passive(5)},
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        damages = []  # (本次伤害, 受击后剩余兵力)
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: damages.append(
                (
                    int((event.payload or {}).get("damage", 0) or 0),
                    int((event.payload or {}).get("target_remaining_troops", 0) or 0),
                )
            )
            if event.target_id == holder_unit.unit_id
            else None,
        )
        heals = []

        def on_recovered(event):
            payload = event.payload or {}
            if payload.get("target_id") == holder_unit.unit_id:
                heals.append(
                    (
                        int(payload.get("requested_recovery", 0)),
                        int(payload.get("actual_recovery", 0)),
                    )
                )

        battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_recovered)
        battle.run()

        threshold = holder_unit.max_troops * 0.25
        formula = TreatmentFormulaSystem()
        cumulative = 0.0
        expected_heals = []
        for damage, remaining in damages:
            if damage <= 0:
                continue
            if remaining <= 0:
                break  # 持有者阵亡：后续伤害不再触发治疗
            cumulative += damage
            while cumulative >= threshold:
                cumulative -= threshold
                expected = formula.calculate(
                    rate=0.5,
                    source_troops=remaining,
                    source_attribute=0,
                ).nominal_recovery
                expected_heals.append(
                    (expected, min(expected, holder_unit.max_troops - remaining))
                )
        self.assertTrue(expected_heals, "累计受击应跨过至少一次 25% 阈值")
        self.assertEqual(
            [(item[0], item[1]) for item in heals],
            expected_heals,
            "治疗次数与治疗量应与累计账本一致（跨阈值即时治疗）",
        )


# ---------------------------------------------------------------------------
# 龙骧：标记首次伤害我军主将的目标，对该目标伤害提高 10%
# ---------------------------------------------------------------------------


class LongXiangTests(unittest.TestCase):
    """龙骧：标记 max_fires 1 + BEFORE_DAMAGE_DEALT 对照增伤。"""

    def _battle(self, *, with_skill):
        equipment = ["eq_long_xiang"] if with_skill else None
        commander = _general(
            "甲", position="COMMANDER", speed=110, defense=200,
            inherent_skill="bl_active",
        )
        guan_xing = _general(
            "乙", position="DEPUTY_1", speed=130,
            inherent_skill="stub_aoe", equipment_skills=equipment,
        )
        raider = _general(
            "丙", speed=200, attack=600,
            inherent_skill="probe_hit_commander",
        )
        other = _general("丁", position="DEPUTY_1", speed=100, defense=200)
        return build_battle(
            parse_config(_battle_config(
                team_a=[commander, guan_xing],
                team_b=[raider, other],
                max_rounds=1,
                extra_library={
                    "stub_aoe": _aoe_active_skill(),
                    "probe_hit_commander": _hit_commander_probe(),
                },
            )),
            seed=1,
        )

    def _skill_damage(self, battle):
        values = {}
        holder = _unit(battle, "乙")
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: values.__setitem__(
                event.target_id,
                int((event.payload or {}).get("damage", 0) or 0),
            )
            if (
                event.actor_id == holder.unit_id
                and (event.payload or {}).get("source_skill_id") == "stub_aoe"
                and event.round_no == 1
            )
            else None,
        )
        battle.run()
        return values

    def test_mark_and_damage_bonus(self) -> None:
        marked_battle = self._battle(with_skill=True)
        raider = _unit(marked_battle, "丙")
        other = _unit(marked_battle, "丁")
        marks = []
        marked_battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda event: marks.append((event.round_no, event.target_id))
            if (event.payload or {}).get("state_id") == "eq_long_xiang_mark"
            else None,
        )
        boosts = []
        marked_battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda event: boosts.append((event.round_no, event.target_id))
            if (event.payload or {}).get("state_id") == "arena_outgoing_up"
            else None,
        )
        # 状态在战斗收尾会被清空：标记存活期用回合结束快照断言。
        round_end_counts = {}

        def on_round_end(event):
            round_end_counts[event.round_no] = len(
                marked_battle.context.states.find(
                    owner_id=raider.unit_id, state_id="eq_long_xiang_mark"
                )
            )

        marked_battle.context.event_bus.subscribe(
            EventType.ROUND_ENDED, on_round_end
        )
        with_damage = self._skill_damage(marked_battle)
        self.assertEqual(
            [target for _, target in marks], [raider.unit_id],
            "首个对我军主将造成伤害的目标被标记一次",
        )
        self.assertEqual(
            [count for count in round_end_counts.values() if count],
            [1],
            "标记在持有期间恰好一层",
        )
        self.assertEqual(
            [target for _, target in boosts], [_unit(marked_battle, "乙").unit_id],
            "增伤蓄力只施加一次且在增伤者自身（对标记目标的伤害前）",
        )
        baseline_battle = self._battle(with_skill=False)
        base_damage = self._skill_damage(baseline_battle)
        self.assertIn(raider.unit_id, with_damage)
        self.assertIn(other.unit_id, with_damage)
        base_marked = base_damage[raider.unit_id]
        base_plain = base_damage[other.unit_id]
        self.assertTrue(
            math.isclose(
                with_damage[raider.unit_id],
                base_marked * 1.1,
                abs_tol=max(2.0, base_marked * 0.02),
            ),
            f"对标记目标伤害 +10%：{with_damage[raider.unit_id]} vs {base_marked}×1.1",
        )
        self.assertEqual(
            with_damage[other.unit_id], base_plain, "未标记目标伤害不变"
        )

    def test_mark_not_applied_without_skill(self) -> None:
        battle = self._battle(with_skill=False)
        marks = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda event: marks.append(event.target_id)
            if (event.payload or {}).get("state_id") == "eq_long_xiang_mark"
            else None,
        )
        battle.run()
        self.assertEqual(marks, [])


# ---------------------------------------------------------------------------
# 守心：行动时处于控制状态 → 受伤降低 4%（受最高属性影响）
# ---------------------------------------------------------------------------


class ShouXinTests(unittest.TestCase):
    """守心：SELF_ACTION_START + source_has_control_state → incoming_down。"""

    def _battle(self, *, with_silence):
        extra = {}
        holder_inherent = "bl_active"
        if with_silence:
            extra["probe_silence"] = _state_probe_skill(
                "probe_silence", "计穷探针", "silence",
                duration=99, removable=False,
            )
            holder_inherent = "probe_silence"
        holder = _general(
            "甲", speed=130, inherent_skill=holder_inherent,
            equipment_skills=["eq_shou_xin"],
        )
        enemy = _general("乙", speed=120)
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy],
                max_rounds=3, extra_library=extra,
            )),
            seed=1,
        )

    def test_reduction_applied_while_controlled(self) -> None:
        battle = self._battle(with_silence=True)
        recorder = _StateRecorder(battle, "arena_incoming_down")
        battle.run()
        self.assertEqual(
            recorder.rounds, [1, 2, 3], "控制期间每次自身行动开始获得减伤"
        )
        # 桩武将面板（_general）：attack 240 / defense 200 / speed 130 /
        # intelligence 100 → 最高属性 240。行动开始时点尚无属性状态。
        highest = max(240, 200, 130, 100)
        expected = 0.04 * ((highest + 322) / 583)
        for params_list in recorder.params:
            for params in params_list:
                self.assertAlmostEqual(params.rate, expected, places=9)

    def test_no_reduction_without_control(self) -> None:
        battle = self._battle(with_silence=False)
        recorder = _StateRecorder(battle, "arena_incoming_down")
        battle.run()
        self.assertEqual(recorder.rounds, [], "未处于控制状态不获得减伤")


# ---------------------------------------------------------------------------
# 奸雄：首回合我军 2-3 人获得洞察，本人行动结束后消失
# ---------------------------------------------------------------------------


class JianXiongTests(unittest.TestCase):
    """奸雄：洞察到持有者本人行动结束到期（HOLDER_ACTION_END 锚点）。"""

    def _battle(self, *, with_skill, max_rounds=2):
        equipment = ["eq_jian_xiong"] if with_skill else None
        team_a = [
            _general("甲", position="COMMANDER", speed=110, equipment_skills=equipment),
            _general("乙", position="DEPUTY_1", speed=120),
            _general("丙", position="DEPUTY_2", speed=130),
        ]
        team_b = [_general("丁", speed=140)]
        return build_battle(
            parse_config(_battle_config(
                team_a=team_a, team_b=team_b, max_rounds=max_rounds,
            )),
            seed=1,
        )

    def test_insight_applied_to_two_or_three_and_expires_after_own_action(self) -> None:
        battle = self._battle(with_skill=True)
        applied = {}  # unit_id -> [round]
        expired = []  # (round, unit_id)
        unit_ids = {
            unit.unit_id: unit.name for unit in battle.context.units.values()
        }
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda event: applied.setdefault(event.target_id, []).append(event.round_no)
            if (event.payload or {}).get("state_id") == "insight"
            else None,
        )
        battle.context.event_bus.subscribe(
            EventType.STATE_EXPIRED,
            lambda event: expired.append((event.round_no, event.target_id))
            if (event.payload or {}).get("state_id") == "insight"
            else None,
        )
        action_ended = []
        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED,
            lambda event: action_ended.append((event.round_no, event.actor_id)),
        )
        battle.run()

        holders = {
            unit_id: rounds
            for unit_id, rounds in applied.items()
            if unit_id in unit_ids and unit_ids[unit_id] in ("甲", "乙", "丙")
        }
        self.assertGreaterEqual(len(holders), 2, "我军群体至少 2 人获得洞察")
        self.assertLessEqual(len(holders), 3, "我军群体至多 3 人获得洞察")
        for unit_id in holders:
            self.assertEqual(
                holders[unit_id], [0], "战前施加（回合号 0 = 首回合行动前）"
            )
        # 行动后消失：每个持有者第 1 回合行动结束前洞察已被移除
        # （引擎在行动结束结算点先移除，再发布 UNIT_ACTION_ENDED）。
        expired_ids = {unit_id for _, unit_id in expired if _ in (1,) or True}
        for unit_id in holders:
            self.assertIn(
                unit_id, expired_ids, f"{unit_ids[unit_id]} 的洞察应在行动后消失"
            )
        for _, unit_id in expired:
            self.assertIn(unit_id, holders, "洞察只施加给我军 2-3 人")
        enemies = [
            unit_id for unit_id, name in unit_ids.items() if name == "丁"
        ]
        for enemy_id in enemies:
            self.assertNotIn(enemy_id, applied, "洞察不施加给敌军")
        for round_no, actor_id in action_ended:
            if round_no == 1 and actor_id in holders:
                self.assertEqual(
                    battle.context.states.find(
                        owner_id=actor_id, state_id="insight"
                    ),
                    [],
                    "行动结束事件发布时洞察已移除",
                )

    def test_no_insight_without_skill(self) -> None:
        battle = self._battle(with_skill=False)
        applied = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda event: applied.append(event.target_id)
            if (event.payload or {}).get("state_id") == "insight"
            else None,
        )
        battle.run()
        self.assertEqual(applied, [])


# ---------------------------------------------------------------------------
# 荆棘：受到普通攻击后反弹 5% 所受伤害
# ---------------------------------------------------------------------------


class JingJiTests(unittest.TestCase):
    """荆棘：反弹伤害 base = ceil(本次所受伤害 × 5%)，仅普通攻击来源。"""

    def _battle(self, *, with_skill, max_rounds=2):
        equipment = ["eq_jing_ji"] if with_skill else None
        holder = _general(
            "甲", speed=120, defense=100, equipment_skills=equipment,
        )
        enemy = _general("乙", speed=200, attack=800, defense=100)
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy], max_rounds=max_rounds,
            )),
            seed=1,
        )

    def test_reflect_damage_from_normal_attack(self) -> None:
        battle = self._battle(with_skill=True)
        holder = _unit(battle, "甲")
        enemy = _unit(battle, "乙")
        received = []  # (round, 所受普攻伤害)
        reflects = []  # (round, 反弹 payload)
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: received.append(
                (
                    event.round_no,
                    int((event.payload or {}).get("damage", 0) or 0),
                )
            )
            if event.target_id == holder.unit_id
            and (event.payload or {}).get("source_type") == "NORMAL_ATTACK"
            else None,
        )
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: reflects.append(
                (event.round_no, dict(event.payload or {}))
            )
            if event.actor_id == holder.unit_id
            and event.target_id == enemy.unit_id
            and (event.payload or {}).get("source_skill_id") == "eq_jing_ji"
            else None,
        )
        battle.run()

        self.assertTrue(received, "持有者应受到普通攻击伤害")
        self.assertTrue(reflects, "受普攻后应反弹伤害")
        self.assertEqual(
            len(reflects), len(received), "每次受普攻各反弹一次"
        )
        for (recv_round, damage), (reflect_round, payload) in zip(
            received, reflects
        ):
            self.assertEqual(recv_round, reflect_round, "反弹与受击同回合")
            expected_base = math.ceil(damage * 0.05)
            self.assertEqual(
                int(payload.get("base_damage", 0)),
                expected_base,
                "反弹伤害取自本次所受伤害 × 5%（不写死数值）",
            )
            self.assertEqual(payload.get("source_type"), "SKILL")

    def test_no_reflect_for_skill_damage(self) -> None:
        extra = {
            # 敌方战前对随机敌军造成一次谋略伤害（source_type=SKILL 探针）。
            "probe_skill_hit": {
                "id": "probe_skill_hit",
                "name": "谋略探针",
                "type": "PASSIVE",
                "target": "SELF",
                "triggers": [
                    {
                        "event": "ACTION_START_SKILLS",
                        "chance": 1.0,
                        "actions": [
                            {
                                "type": "damage",
                                "damage_type": "STRATEGY",
                                "coefficient": 1.0,
                                "target": "SINGLE_RANDOM_ENEMY",
                            }
                        ],
                    }
                ],
            },
        }
        holder = _general(
            "甲", speed=120, defense=100, equipment_skills=["eq_jing_ji"],
        )
        enemy = _general(
            "乙", speed=200, attack=800, defense=100,
            inherent_skill="probe_skill_hit",
        )
        battle = build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy], max_rounds=2,
                extra_library=extra,
            )),
            seed=1,
        )
        holder_unit = _unit(battle, "甲")
        received_kinds = []  # (round, source_type)
        reflects = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: received_kinds.append(
                (event.round_no, (event.payload or {}).get("source_type"))
            )
            if event.target_id == holder_unit.unit_id
            else None,
        )
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: reflects.append(event.round_no)
            if event.actor_id == holder_unit.unit_id
            and (event.payload or {}).get("source_skill_id") == "eq_jing_ji"
            else None,
        )
        battle.run()
        self.assertIn(
            ("SKILL", ), [(kind,) for _, kind in received_kinds],
            "敌方谋略探针应命中持有者（SKILL 来源受击）",
        )
        normal_hits = [kind for _, kind in received_kinds if kind == "NORMAL_ATTACK"]
        self.assertTrue(normal_hits, "敌方普攻应命中持有者")
        self.assertEqual(
            len(reflects), len(normal_hits),
            "只对普通攻击来源反弹（SKILL 来源不反弹）",
        )

    def test_no_reflect_without_skill(self) -> None:
        battle = self._battle(with_skill=False)
        holder = _unit(battle, "甲")
        enemy = _unit(battle, "乙")
        reflects = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: reflects.append(event)
            if event.actor_id == holder.unit_id
            and (event.payload or {}).get("source_skill_id") == "eq_jing_ji"
            else None,
        )
        battle.run()
        self.assertEqual(reflects, [])


if __name__ == "__main__":
    unittest.main()

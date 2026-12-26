# -*- coding:utf-8 -*-
"""P6 反击与属性包（灼裂 / 道纲 / 枭姬 / 集智 + 标签查询）引擎定义测试（v5.35）。

被测数据：``data/equipment_skill_defs_batch10.json``——灼裂 / 道纲 / 枭姬 /
集智四条 PASSIVE，id / name / description 逐字取自
``data/equipment_skills.json``。

覆盖：
- 定义文件自检：键 = id、4 条、元数据逐字一致、全部 PASSIVE、
  ``parse_skill_spec`` 逐条可解析、属性类动作一律 ``removable: false``、
  state 动作只施加自身、``load_skill_defs`` 合并加载含 batch10；
- 反击通道单元面：``parse_state_spec`` + ``_state_params`` 把 counterattack
  的 ``rate`` 冻结成 ``CounterStateParams.damage_rate``（1.25 = 5/4）、
  ``max_triggers`` 冻结成次数；非反击状态写 ``max_triggers`` 报错；
- 契约 C3 标签查询：builder 写入黄巾军 / 仙人集合，
  ``unit_labels.unit_has_label`` 命中 / 未命中 / 未知标签 / 缺失集合均为
  False 且不抛异常；
- 每条特技的生效数值 / 次数消耗 / 目标选择 / 随机比例边界。

测量口径：战斗结束（``battle.run()`` 返回）后引擎收尾会清空状态实例，
属性类断言一律在战斗中经事件回调采样（STATE_APPLIED / UNIT_ACTION_*），
不读战后快照。

测试只读随库数据文件作为参照，战斗配置全部内联（张角的 ``yellow_turban``
标签等标签数据在本工作树尚未入库，由测试配置直接内联，不读写用户数据）。
"""

from __future__ import annotations

import json
import random as _random_mod
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import scaling  # noqa: E402
from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import (  # noqa: E402
    ConfigError,
    parse_config,
    parse_skill_spec,
    parse_state_spec,
)
from battle_arena.custom_skills import _state_params  # noqa: E402
from battle_arena.equipment import load_skill_defs, load_skills  # noqa: E402
from battle_arena.unit_labels import unit_has_label  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402
from sgs_v2.battle_core.stage9_integerization import ExactRatio  # noqa: E402
from sgs_v2.battle_core.stage9_state_params import (  # noqa: E402
    CounterStateParams,
)

BATCH10_PATH = ROOT / "data" / "equipment_skill_defs_batch10.json"
DEFS = json.loads(BATCH10_PATH.read_text(encoding="utf-8"))
META = load_skills()

EXPECTED_IDS = frozenset(
    {"eq_zhuo_lie", "eq_dao_gang", "eq_xiao_ji", "eq_ji_zhi"}
)


def _idle_passive(name: str = "普通被动") -> dict:
    """无效果探针被动：让携带者的行动保持普通攻击。"""

    return {
        "id": "probe_idle",
        "name": name,
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": []}
        ],
    }


def _big_hit_passive(coefficient: float, *, max_fires: int | None = None) -> dict:
    """乙方行动开始对敌方全体打一次无视防御大击的探针被动。"""

    trigger = {
        "event": "ACTION_START_SKILLS",
        "chance": 1.0,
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
    if max_fires is not None:
        trigger["max_fires"] = max_fires
    return {
        "id": "probe_big_hit",
        "name": "重击探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [trigger],
    }


def _general(
    name,
    *,
    position="COMMANDER",
    speed=120,
    troops=1000000,
    attack=240,
    defense=200,
    intelligence=100,
    charisma=None,
    inherent_skill="probe_idle",
    equipment_skills=None,
    yellow_turban=False,
    immortal=False,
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
        "carried_skills": [],
        "yellow_turban": bool(yellow_turban),
        "immortal": bool(immortal),
    }
    if charisma is not None:
        general["charisma"] = charisma
    if equipment_skills is not None:
        general["equipment_skills"] = list(equipment_skills)
    return general


def _battle_config(
    *,
    team_a,
    team_b,
    max_rounds=3,
    extra_library=None,
):
    skill_library = {"probe_idle": _idle_passive()}
    skill_library.update(DEFS)
    if extra_library:
        skill_library.update(extra_library)
    return {
        "battle_id": "equipment-skills-batch10-test",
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
    from battle_arena.report import render_report

    return render_report(battle.context, battle.scheduler.records)


def _live(battle, unit, attribute):
    return scaling.unit_attribute_value(battle.context, unit, attribute)


def _capture_on_first_action(battle):
    """在首个 UNIT_ACTION_STARTED 时采样一场战斗内各单位的快照。"""

    captured = {}

    def on_started(event):
        if captured:
            return
        captured.update(
            {
                unit.unit_id: {
                    attribute: scaling.unit_attribute_value(
                        battle.context, unit, attribute
                    )
                    for attribute in ("DEFENSE", "SPEED", "INTELLIGENCE")
                }
                for unit in battle.context.units.values()
            }
        )

    battle.context.event_bus.subscribe(EventType.UNIT_ACTION_STARTED, on_started)
    return captured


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
            self.assertEqual(
                definition["description"], entry["description"], skill_id
            )

    def test_all_passive_self_with_full_activation(self) -> None:
        for skill_id, definition in DEFS.items():
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            self.assertEqual(definition["activation_chance"], 1.0, skill_id)

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in EXPECTED_IDS:
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_attribute_family_actions_declare_removable_false(self) -> None:
        def walk(node):
            if isinstance(node, dict):
                if node.get("type") in ("attribute", "labeled_attribute"):
                    self.assertIs(node.get("removable"), False, node)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(DEFS)

    def test_state_actions_only_target_self(self) -> None:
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

    def test_load_skill_defs_merges_batch10(self) -> None:
        # 契约 C5：加载器自动合并 batch*.json，batch10 的 4 条必须可取到。
        merged = load_skill_defs()
        for skill_id in EXPECTED_IDS:
            self.assertIn(skill_id, merged, skill_id)


class CounterChannelUnitTests(unittest.TestCase):
    """反击 JSON 写法壳：rate → damage_rate、max_triggers → 生效次数。"""

    def test_counterattack_rate_and_max_triggers_freeze_into_params(self) -> None:
        spec = parse_state_spec(
            {
                "state_id": "counterattack",
                "rate": 1.25,
                "max_triggers": 2,
                "duration": 99,
            },
            "$.scan",
        )
        params = _state_params(spec, "eq_zhuo_lie")
        self.assertIsInstance(params, CounterStateParams)
        self.assertEqual(params.damage_rate, ExactRatio(5, 4))
        self.assertEqual(params.max_triggers, 2)

    def test_counterattack_defaults_keep_legacy_behavior(self) -> None:
        spec = parse_state_spec({"state_id": "counterattack"}, "$.scan")
        params = _state_params(spec, "probe")
        self.assertEqual(params.damage_rate, ExactRatio(1, 1))
        self.assertIsNone(params.max_triggers)

    def test_rate_above_one_allowed_for_counterattack(self) -> None:
        # 伤害率 125% 这类 > 1 的取值不受概率 [0, 1] 钳制。
        spec = parse_state_spec({"state_id": "counterattack", "rate": 1.25}, "$.s")
        params = _state_params(spec, "probe")
        self.assertEqual(params.damage_rate, ExactRatio(5, 4))

    def test_max_triggers_rejected_on_other_states(self) -> None:
        with self.assertRaises(ConfigError):
            parse_state_spec(
                {
                    "state_id": "barrier",
                    "uses": 1,
                    "max_triggers": 2,
                    "duration": 1,
                },
                "$.scan",
            )

    def test_counter_state_params_validation(self) -> None:
        CounterStateParams(max_triggers=1)
        with self.assertRaises(ValueError):
            CounterStateParams(max_triggers=0)
        with self.assertRaises(TypeError):
            CounterStateParams(max_triggers=1.5)


class LabelTests(unittest.TestCase):
    """契约 C3：builder 标签集合 + unit_labels.unit_has_label。"""

    def _battle(self):
        team_a = [
            _general("张角", yellow_turban=True),
            _general("于吉", position="DEPUTY_1", immortal=True),
            _general("周仓", position="DEPUTY_2"),
        ]
        team_b = [_general("张宝", yellow_turban=True)]
        return build_battle(
            parse_config(_battle_config(
                team_a=team_a, team_b=team_b, max_rounds=1,
            )),
            seed=1,
        )

    def test_builder_writes_label_sets(self) -> None:
        from battle_arena.unit_labels import IMMORTALS_KEY, YELLOW_TURBAN_KEY

        battle = self._battle()
        self.assertEqual(
            battle.context.metadata[YELLOW_TURBAN_KEY], frozenset({"A1", "B1"})
        )
        self.assertEqual(
            battle.context.metadata[IMMORTALS_KEY], frozenset({"A2"})
        )

    def test_unit_has_label_positive_and_negative(self) -> None:
        battle = self._battle()
        context = battle.context
        self.assertTrue(unit_has_label(context, "A1", "yellow_turban"))
        self.assertTrue(unit_has_label(context, "A2", "immortal"))
        self.assertTrue(unit_has_label(context, "B1", "yellow_turban"))
        self.assertFalse(unit_has_label(context, "A3", "yellow_turban"))
        self.assertFalse(unit_has_label(context, "A3", "immortal"))
        self.assertFalse(unit_has_label(context, "A1", "immortal"))
        self.assertFalse(unit_has_label(context, "B1", "immortal"))

    def test_unit_has_label_safe_on_unknown_inputs(self) -> None:
        battle = self._battle()
        context = battle.context
        self.assertFalse(unit_has_label(context, "A1", "unknown_label"))
        self.assertFalse(unit_has_label(context, "A1", ""))
        self.assertFalse(unit_has_label(context, "NO_SUCH_UNIT", "immortal"))
        self.assertFalse(unit_has_label(None, "A1", "immortal"))
        self.assertFalse(unit_has_label(context, None, "immortal"))

    def test_missing_metadata_returns_false(self) -> None:
        class _BareContext:
            metadata = {}

        self.assertFalse(unit_has_label(_BareContext(), "A1", "immortal"))


class ZhuoLieTests(unittest.TestCase):
    """灼裂：战斗首回合获得反击（伤害率 125%），最多生效 2 次。"""

    def _battle(self, *, with_skill: bool, max_rounds=3):
        holder = _general(
            "甲", speed=130, defense=900,
            equipment_skills=["eq_zhuo_lie"] if with_skill else None,
        )
        enemy = _general("乙", speed=120, troops=1000000, attack=300)
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy], max_rounds=max_rounds,
            )),
            seed=5,
        )

    def test_registers_at_equipment_slot(self) -> None:
        battle = self._battle(with_skill=True)
        runtime = battle.context.skill_runtimes.get("A1", SkillSlot.EQUIPMENT_1)
        self.assertIsNotNone(runtime)
        self.assertEqual(runtime.definition.skill_id, "eq_zhuo_lie")

    def test_counter_applied_pre_battle_with_rate_125(self) -> None:
        battle = self._battle(with_skill=True)
        observed = []

        def on_applied(event):
            if (event.payload or {}).get("state_id") != "counterattack":
                return
            for instance in battle.context.states.find(
                owner_id="A1", state_id="counterattack"
            ):
                params = instance.runtime_params
                observed.append(
                    (params.damage_rate, getattr(params, "max_triggers", None))
                )

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        self.assertEqual(len(observed), 1, "战斗中只施加一次反击状态")
        rate, max_triggers = observed[0]
        self.assertEqual(rate, ExactRatio(5, 4), "伤害率 125%")
        self.assertEqual(max_triggers, 2, "最多生效 2 次")

    def test_counter_fires_exactly_twice_then_exhausted(self) -> None:
        battle = self._battle(with_skill=True, max_rounds=3)
        counter_rounds = []
        removed_rounds = []
        battle.context.event_bus.subscribe(
            EventType.COUNTER_EXECUTE,
            lambda event: counter_rounds.append(event.round_no),
        )

        def on_removed(event):
            if (event.payload or {}).get("state_id") == "counterattack":
                removed_rounds.append(event.round_no)

        battle.context.event_bus.subscribe(EventType.STATE_REMOVED, on_removed)
        battle.run()
        self.assertEqual(
            counter_rounds, [1, 2],
            "乙第 1、2 回合各普攻甲一次：反击恰好生效 2 次，第 3 回合不再反击",
        )
        self.assertEqual(len(removed_rounds), 1, "扣尽后反击状态被物理移除一次")
        self.assertGreaterEqual(removed_rounds[0], 2, "移除发生在第二次反击时")

    def test_counter_damage_rate_is_125_percent_of_normal(self) -> None:
        # 同种子对照：乙的损兵差 = 两次反击伤害；反击伤害 / 普攻伤害 ≈ 1.25。
        # （普攻系数 1.0 / 反击系数 1.25，同一套兵刃公式；逐次向上取整带来
        # 小偏差，故用区间断言。）
        with_battle = self._battle(with_skill=True, max_rounds=2)
        without_battle = self._battle(with_skill=False, max_rounds=2)
        with_battle.run()
        without_battle.run()
        enemy_with = _unit(with_battle, "乙")
        enemy_without = _unit(without_battle, "乙")
        loss_with = enemy_with.max_troops - enemy_with.troops
        loss_without = enemy_without.max_troops - enemy_without.troops
        normal_total = float(loss_without)
        self.assertGreater(normal_total, 0.0, "对照战斗乙应受普攻伤害")
        counter_total = float(loss_with - loss_without)
        self.assertGreater(counter_total, 0.0, "灼裂战斗乙额外承受反击伤害")
        ratio = counter_total / normal_total
        self.assertGreaterEqual(ratio, 1.15, f"反击/普攻伤害比偏低：{ratio}")
        self.assertLessEqual(ratio, 1.35, f"反击/普攻伤害比偏高：{ratio}")

    def test_report_mentions_counter_state(self) -> None:
        battle = self._battle(with_skill=True, max_rounds=1)
        battle.run()
        self.assertIn("获得状态【反击】", _report_of(battle))


class DaoGangTests(unittest.TestCase):
    """道纲：我方黄巾军和仙人（含张角自己）统率 + 张角智力 × 6%。"""

    def _battle(self):
        zhang_jiao = _general(
            "张角", intelligence=100, defense=200,
            yellow_turban=True, equipment_skills=["eq_dao_gang"],
        )
        yu_ji = _general(
            "于吉", position="DEPUTY_1", defense=150, immortal=True
        )
        zhou_cang = _general("周仓", position="DEPUTY_2", defense=120)
        zhang_bao = _general("张宝", yellow_turban=True, defense=300)
        return build_battle(
            parse_config(_battle_config(
                team_a=[zhang_jiao, yu_ji, zhou_cang],
                team_b=[zhang_bao],
                max_rounds=1,
            )),
            seed=1,
        )

    def test_labeled_teammates_gain_defense_from_intelligence(self) -> None:
        battle = self._battle()
        zj = _unit(battle, "张角")
        yj = _unit(battle, "于吉")
        zc = _unit(battle, "周仓")
        zb = _unit(battle, "张宝")
        # 战前施加发生在 run() 的战前阶段；战斗收尾会清状态，因此以
        # 「战前面板」与「首个行动开始时的战内面板」之差来度量加成。
        int_panel = _live(battle, zj, "INTELLIGENCE")
        before = {
            unit.unit_id: _live(battle, unit, "DEFENSE")
            for unit in (zj, yj, zc, zb)
        }
        captured = _capture_on_first_action(battle)
        battle.run()
        self.assertTrue(captured, "战斗中应至少采样一次")
        expected = int_panel * 0.06
        self.assertAlmostEqual(
            captured[zj.unit_id]["DEFENSE"] - before[zj.unit_id],
            expected, places=6,
            msg="张角（黄巾军）统率应 + 自身智力 × 6%",
        )
        self.assertAlmostEqual(
            captured[yj.unit_id]["DEFENSE"] - before[yj.unit_id],
            expected, places=6,
            msg="于吉（仙人）统率应 + 张角智力 × 6%（与张角同额）",
        )
        self.assertAlmostEqual(
            captured[zc.unit_id]["DEFENSE"] - before[zc.unit_id],
            0.0, places=9, msg="无标签的周仓不获得加成",
        )
        self.assertAlmostEqual(
            captured[zb.unit_id]["DEFENSE"] - before[zb.unit_id],
            0.0, places=9, msg="敌军黄巾军不获得我方道纲加成",
        )

    def test_report_names_the_skill(self) -> None:
        battle = self._battle()
        battle.run()
        self.assertIn("【道纲】", _report_of(battle))


class XiaoJiTests(unittest.TestCase):
    """枭姬：战前随机 10%-50% 魅力转为统率与速度（魅力不扣）。"""

    def _battle(self):
        holder = _general(
            "孙尚香", speed=120, defense=300, charisma=200,
            equipment_skills=["eq_xiao_ji"],
        )
        enemy = _general("乙", attack=10, defense=100)
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy], max_rounds=1,
            )),
            seed=11,
        )

    def test_defense_and_speed_gain_same_charisma_ratio(self) -> None:
        battle = self._battle()
        holder = _unit(battle, "孙尚香")
        charisma = scaling.unit_base_attribute_value(
            battle.context, holder, "CHARISMA"
        )
        self.assertAlmostEqual(charisma, 200.0, places=9)
        before_def = _live(battle, holder, "DEFENSE")
        before_speed = _live(battle, holder, "SPEED")
        captured = _capture_on_first_action(battle)
        battle.run()
        self.assertTrue(captured)
        delta_def = captured[holder.unit_id]["DEFENSE"] - before_def
        delta_speed = captured[holder.unit_id]["SPEED"] - before_speed
        ratio = delta_def / charisma
        self.assertGreaterEqual(ratio, 0.10, "转出比例不得低于 10%")
        self.assertLessEqual(ratio, 0.50, "转出比例不得高于 50%")
        self.assertAlmostEqual(
            delta_def, delta_speed, places=6,
            msg="统率与速度应按同一比例获得魅力加成",
        )
        # 魅力本身不扣。
        self.assertAlmostEqual(
            scaling.unit_base_attribute_value(
                battle.context, holder, "CHARISMA"
            ),
            200.0, places=9,
        )
        # 同场共用一次掷点：缓存值与实际加成一致。
        cached = battle.context.metadata["arena_random_ratio_roll_10_50"]
        self.assertGreaterEqual(cached, 0.10)
        self.assertLessEqual(cached, 0.50)
        self.assertAlmostEqual(delta_def, charisma * cached, places=6)

    def test_without_skill_attributes_unchanged(self) -> None:
        holder = _general(
            "孙尚香", speed=120, defense=300, charisma=200
        )
        enemy = _general("乙", attack=10, defense=100)
        battle = build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy], max_rounds=1,
            )),
            seed=11,
        )
        unit = _unit(battle, "孙尚香")
        before_def = _live(battle, unit, "DEFENSE")
        before_speed = _live(battle, unit, "SPEED")
        captured = _capture_on_first_action(battle)
        battle.run()
        self.assertTrue(captured)
        self.assertAlmostEqual(
            captured[unit.unit_id]["DEFENSE"] - before_def, 0.0, places=9
        )
        self.assertAlmostEqual(
            captured[unit.unit_id]["SPEED"] - before_speed, 0.0, places=9
        )


class JiZhiTests(unittest.TestCase):
    """集智：第 5 回合智力 +10（受已损失兵力影响，满损翻倍）。"""

    def _battle(self, *, holder_troops=1000000, max_rounds=6):
        holder = _general(
            "甲", speed=130, troops=holder_troops, defense=500,
            equipment_skills=["eq_ji_zhi"],
        )
        enemy = _general("乙", speed=120, attack=10, defense=100)
        extra = {"probe_big_hit": _big_hit_passive(3.0, max_fires=1)}
        return build_battle(
            parse_config(_battle_config(
                team_a=[holder], team_b=[enemy],
                max_rounds=max_rounds, extra_library=extra,
            )),
            seed=3,
        )

    def _run_with_capture(self, battle, holder):
        """跑完整场战斗；采集施加事件与第 5 回合开始时的兵力。"""

        applied = []
        captured = {}

        def on_applied(event):
            if (event.payload or {}).get("state_id") != "runtime_attribute_bonus":
                return
            instances = battle.context.states.find(
                owner_id=holder.unit_id, state_id="runtime_attribute_bonus"
            )
            intelligence_layers = [
                item
                for item in instances
                if getattr(item.runtime_params, "attribute", "")
                == "intelligence"
            ]
            if intelligence_layers:
                applied.append(
                    (event.round_no,
                     float(intelligence_layers[-1].runtime_params.amount))
                )

        def on_round_started(event):
            if event.round_no == 5:
                captured["troops"] = float(holder.troops)

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.context.event_bus.subscribe(
            EventType.ROUND_STARTED, on_round_started
        )
        battle.run()
        return applied, captured

    def test_round5_full_troops_gain_ten_intelligence(self) -> None:
        battle = self._battle()
        holder = _unit(battle, "甲")
        applied, captured = self._run_with_capture(battle, holder)
        self.assertEqual(
            [round_no for round_no, _ in applied], [5],
            "智力加成只应在第 5 回合施加一次",
        )
        amount = applied[0][1]
        lost_ratio = (float(holder.max_troops) - captured["troops"]) / float(
            holder.max_troops
        )
        self.assertAlmostEqual(
            amount, 10.0 * (1.0 + lost_ratio), places=9,
            msg="加成 = 10 × (1 + 已损失比例)（施加时冻结）",
        )
        self.assertGreater(amount, 0.0)
        self.assertLess(lost_ratio, 0.01, "甲基本满兵（探针伤害很小）")
        self.assertLess(amount, 10.1, "满兵附近 ≈ +10")

    def test_heavy_troop_loss_scales_intelligence_bonus_up(self) -> None:
        battle = self._battle(holder_troops=1000000)
        holder = _unit(battle, "甲")
        applied, captured = self._run_with_capture(battle, holder)
        self.assertEqual([round_no for round_no, _ in applied], [5])
        amount = applied[0][1]
        lost_ratio = (float(holder.max_troops) - captured["troops"]) / float(
            holder.max_troops
        )
        self.assertGreater(
            lost_ratio, 0.0, "重击探针应已造成兵力损失"
        )
        self.assertLessEqual(lost_ratio, 1.0)
        self.assertAlmostEqual(
            amount, 10.0 * (1.0 + lost_ratio), places=6,
            msg="加成 = 10 × (1 + 已损失比例)",
        )
        self.assertGreater(amount, 10.0, "已损兵力应放大加成")
        self.assertLessEqual(amount, 20.0, "上限为满损翻倍 +20")

    def test_no_bonus_before_round_five(self) -> None:
        battle = self._battle(max_rounds=4)
        holder = _unit(battle, "甲")
        applied, _ = self._run_with_capture(battle, holder)
        self.assertEqual(applied, [], "前 4 回合不应施加智力加成")


class ScalingFactorUnitTests(unittest.TestCase):
    """TROOPS_LOST / RANDOM_RATIO 取值口径的纯单元断言。"""

    class _Unit:
        def __init__(self, troops, max_troops):
            self.troops = troops
            self.max_troops = max_troops

    class _Context:
        def __init__(self, with_random=True):
            self.metadata = {}
            self.random = (
                _random_mod.Random(7) if with_random else None
            )

    def test_troops_lost_ratio(self) -> None:
        context = self._Context()
        value = scaling.unit_base_attribute_value
        self.assertAlmostEqual(
            value(context, self._Unit(1000, 1000), "TROOPS_LOST"), 0.0, places=9
        )
        self.assertAlmostEqual(
            value(context, self._Unit(500, 1000), "TROOPS_LOST"), 0.5, places=9
        )
        self.assertAlmostEqual(
            value(context, self._Unit(0, 1000), "TROOPS_LOST"), 1.0, places=9
        )
        self.assertAlmostEqual(
            value(context, self._Unit(1200, 1000), "TROOPS_LOST"), 0.0, places=9,
            msg="兵力高于上限视为无损失（比例下限 0）",
        )
        self.assertAlmostEqual(
            value(context, self._Unit(100, 0), "TROOPS_LOST"), 0.0, places=9,
            msg="无最大兵力按 0 处理",
        )

    def test_troops_lost_factor_doubles_at_full_loss(self) -> None:
        # 集智因子 a=1/b=1：倍率 = 1 + 已损失比例；满损翻倍、满员不放大。
        from battle_arena.config import AttributeScaling

        scaling_spec = AttributeScaling(
            attribute="TROOPS_LOST", a=1, b=1, c=1
        )
        context = self._Context()
        full = scaling.unit_base_attribute_value(
            context, self._Unit(1000, 1000), "TROOPS_LOST"
        )
        empty = scaling.unit_base_attribute_value(
            context, self._Unit(0, 1000), "TROOPS_LOST"
        )
        self.assertAlmostEqual(scaling_spec.factor(full), 1.0, places=9)
        self.assertAlmostEqual(scaling_spec.factor(empty), 2.0, places=9)

    def test_random_ratio_within_bounds_and_cached(self) -> None:
        context = self._Context()
        first = scaling.unit_base_attribute_value(
            context, self._Unit(1, 1), "RANDOM_RATIO"
        )
        second = scaling.unit_base_attribute_value(
            context, self._Unit(1, 1), "RANDOM_RATIO"
        )
        self.assertGreaterEqual(first, 0.10)
        self.assertLessEqual(first, 0.50)
        self.assertEqual(first, second, "同一场战斗应共用一次掷点")
        self.assertEqual(
            context.metadata["arena_random_ratio_roll_10_50"], first
        )

    def test_random_ratio_without_cache_still_in_bounds(self) -> None:
        context = self._Context(with_random=False)
        value = scaling.unit_base_attribute_value(
            context, self._Unit(1, 1), "RANDOM_RATIO"
        )
        self.assertGreaterEqual(value, 0.10)
        self.assertLessEqual(value, 0.50)


if __name__ == "__main__":
    unittest.main()

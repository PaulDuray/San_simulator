# -*- coding:utf-8 -*-
"""符命自立（fu_ming_zi_li，袁术自带被动）引擎测试（v5.35）。

被测数据：``data/skills.json`` 的 ``fu_ming_zi_li`` 条目 + ``yu_xi``
（玉玺）特殊状态 + ``data/skill_config.json`` 同 ID 元数据。

原文（slgsim）：「战斗前2回合中任一回合，自身获得玉玺，提高100%会心几率
及奇谋几率，每回合逐渐降低，直至战斗第8回合降至0」「自身为主将时，提高
主动战法发动几率（25%，准备战法为35%），同样会逐渐降低」。

覆盖：
- 入库形状：条目可解析、两回合获取写法（第 1 回合 50% / 第 2 回合未持有
  玉玺必得）、衰减常量（第 1 回合获得 −100/7、第 2 回合 −100/6）、
  skill_config 元数据与标签白名单；
- 获取：任意种子两回合内必得玉玺（会心 / 奇谋 / 玉玺同回合成套施加），
  第 1 回合未中第 2 回合必得；状态到第 9 回合开始时过期（第 8 回合归 0）；
- 数值曲线：会心 / 奇谋几率逐回合等差衰减到第 8 回合恰为 0（第 1 回合
  获得与第 2 回合获得两条曲线）；主将发动率 +25（准备战法 +35）同法衰减；
  副将不吃发动率加成。

战斗测试全部内联配置，不读写用户数据。概率面用固定种子断言（种子固定即
确定性）：第 1 回合获得 seed=1、第 2 回合获得 seed=2。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.activation_rules import (  # noqa: E402
    ArenaActivationRateParams,
    effective_activation_chance,
)
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from sgs_v2.battle_core.enums import DamageType  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_definition import PreparationMode, SkillType  # noqa: E402
from sgs_v2.battle_core.stage11_state_params import CriticalStateParams  # noqa: E402
from sgs_v2.battle_core.state_instance import StateInstance  # noqa: E402

SKILLS_PATH = ROOT / "data" / "skills.json"
DOC = json.loads(SKILLS_PATH.read_text(encoding="utf-8"))
LIBRARY = DOC["skill_library"]
SPECIAL_STATES = DOC["special_states"]
CONFIG_DOC = json.loads(
    (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
)
ENTRY = LIBRARY["fu_ming_zi_li"]

# 衰减常量：第 1 回合获得每回合 −100/7、第 2 回合获得每回合 −100/6
# （到第 8 回合恰为 0）。
DECAY_R1 = 0.14285714285714285  # 1/7
DECAY_R2 = 0.16666666666666666  # 1/6
EXPECTED_DESCRIPTION = (
    "战斗前2回合中任一回合，自身获得玉玺，提高100%会心几率及奇谋几率，"
    "每回合逐渐降低，直至战斗第8回合降至0。自身为主将时，提高主动战法"
    "发动几率（25%，准备战法为35%），同样会逐渐降低。"
)


def _active_def(skill_id="bl_active", name="普攻探针", *, chance=0.3, prepared=False):
    definition = {
        "id": skill_id,
        "name": name,
        "type": "ACTIVE",
        "activation_chance": chance,
        "target": "SINGLE_RANDOM_ENEMY",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
    }
    if prepared:
        definition["preparation"] = "REQUIRED"
    return definition


def _general(name, position="COMMANDER", speed=300, inherent="bl_active"):
    return {
        "name": name,
        "position": position,
        "troops": 100000,
        "attack": 240,
        "defense": 200,
        "speed": speed,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": inherent,
        "carried_skills": [],
    }


def _battle_config(*, holder=None, enemy=None, max_rounds=2, extra_library=None):
    """袁术（自带符命自立）对 乙，配置全部内联。"""

    library = dict(LIBRARY)
    library["bl_active"] = _active_def()
    if extra_library:
        library.update(extra_library)
    holder = holder or _general("袁术", inherent="fu_ming_zi_li")
    enemy = enemy or _general("乙", speed=10)
    return {
        "battle_id": "fu-ming-zi-li-test",
        "max_rounds": max_rounds,
        "skill_library": library,
        "special_states": SPECIAL_STATES,
        "teams": [
            {"team_id": "A", "generals": [holder]},
            {"team_id": "B", "generals": [enemy]},
        ],
    }


def _run_battle(config, *, seed):
    battle = build_battle(parse_config(config), seed=seed)
    applied, expired = [], []

    def on_applied(event):
        payload = event.payload or {}
        applied.append(
            (event.round_no, payload.get("state_id"), event.target_id,
             payload.get("source_skill_id"), payload.get("runtime_params"))
        )

    def on_expired(event):
        payload = event.payload or {}
        expired.append((event.round_no, payload.get("state_id"), event.target_id))

    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
    battle.context.event_bus.subscribe(EventType.STATE_EXPIRED, on_expired)
    battle.run()
    return battle, applied, expired


def _applied_rows(applied, state_id, target_id="A1"):
    return [
        row for row in applied
        if row[1] == state_id and row[2] == target_id
        and row[3] == "fu_ming_zi_li"
    ]


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


class EntryShapeTests(unittest.TestCase):
    """入库形状：条目可解析、两回合获取写法、衰减常量、特殊状态。"""

    def test_entry_parses_as_passive_with_two_triggers(self) -> None:
        spec = parse_skill_spec(
            "fu_ming_zi_li", "$.skill_library.fu_ming_zi_li", LIBRARY
        )
        self.assertEqual(spec.skill_id, "fu_ming_zi_li")
        self.assertEqual(spec.skill_type, "PASSIVE")
        self.assertEqual(spec.activation_chance, 1.0)
        self.assertEqual(len(spec.triggers), 2)

    def test_round1_trigger_is_the_override_entry_point(self) -> None:
        spec = parse_skill_spec(
            "fu_ming_zi_li", "$.skill_library.fu_ming_zi_li", LIBRARY
        )
        first = spec.triggers[0]
        self.assertEqual(first.event, "ROUND_START")
        self.assertEqual(first.trigger_round, 1)
        # 望族（eq_wang_zu）覆盖入口：首回合概率 50% 写在触发器上。
        self.assertEqual(first.chance, 0.5)

    def test_round2_trigger_guaranteed_when_not_holding_yu_xi(self) -> None:
        spec = parse_skill_spec(
            "fu_ming_zi_li", "$.skill_library.fu_ming_zi_li", LIBRARY
        )
        second = spec.triggers[1]
        self.assertEqual(second.event, "ROUND_START")
        self.assertEqual(second.trigger_round, 2)
        self.assertEqual(second.chance, 1.0)
        self.assertEqual(second.conditions.source_not_has_state, "yu_xi")

    def test_decay_constants_and_durations(self) -> None:
        actions_first = ENTRY["triggers"][0]["actions"]
        states_first = [
            action for action in actions_first[0]["actions"]
            if action.get("type") == "state"
        ]
        self.assertEqual(
            [action["state_id"] for action in states_first],
            ["yu_xi", "critical", "strategy_critical"],
        )
        for action in states_first:
            self.assertEqual(action["duration"], 8, action["state_id"])
        for action in states_first[1:]:
            self.assertAlmostEqual(action["round_decay"], DECAY_R1, places=18)
        activation_first = actions_first[1]["branches"][0]["actions"][0]
        self.assertEqual(activation_first["state_id"], "arena_activation_up")
        self.assertEqual(activation_first["rate"], 0.25)
        self.assertEqual(activation_first["prepared_rate"], 0.35)
        self.assertEqual(activation_first["skill_type"], "ACTIVE")
        self.assertAlmostEqual(activation_first["round_decay"], DECAY_R1, places=18)
        self.assertEqual(activation_first["duration"], 8)

        actions_second = ENTRY["triggers"][1]["actions"]
        states_second = [
            action for action in actions_second[0]["actions"]
            if action.get("type") == "state"
        ]
        for action in states_second:
            self.assertEqual(action["duration"], 7, action["state_id"])
        for action in states_second[1:]:
            self.assertAlmostEqual(action["round_decay"], DECAY_R2, places=18)
        activation_second = actions_second[1]["branches"][0]["actions"][0]
        self.assertEqual(activation_second["rate"], 0.25)
        self.assertEqual(activation_second["prepared_rate"], 0.35)
        self.assertAlmostEqual(activation_second["round_decay"], DECAY_R2, places=18)
        self.assertEqual(activation_second["duration"], 7)

    def test_yu_xi_special_state_defined(self) -> None:
        definition = SPECIAL_STATES["yu_xi"]
        self.assertEqual(definition["name"], "玉玺")
        self.assertEqual(definition["side"], "buff")
        self.assertEqual(definition["effects"], [])

    def test_commander_branch_only_adds_activation_state(self) -> None:
        # 主将分支只加发动率状态；玉玺三件套由回退分支（retarget）施加，
        # 非主将不会多出任何状态。
        branches = ENTRY["triggers"][0]["actions"][0]["branches"]
        self.assertEqual(len(branches), 1)
        self.assertTrue(branches[0].get("retarget"), "回退分支必须显式写")
        commander_branch = ENTRY["triggers"][0]["actions"][1]["branches"][0]
        self.assertEqual(
            commander_branch["conditions"], {"owner_position": "COMMANDER"}
        )


class MetadataTests(unittest.TestCase):
    """skill_config 元数据：描述逐字、标签 8 键与白名单。"""

    def test_description_verbatim(self) -> None:
        entry = CONFIG_DOC["skills"]["fu_ming_zi_li"]
        self.assertEqual(entry["description"], EXPECTED_DESCRIPTION)

    def test_tags_shape_and_whitelist(self) -> None:
        tags = CONFIG_DOC["skills"]["fu_ming_zi_li"]["tags"]
        self.assertEqual(
            set(tags),
            {"effect", "damage_type", "damage_state", "target", "scope",
             "control", "buff", "debuff"},
        )
        for values in tags.values():
            self.assertEqual(len(values), len(set(values)), tags)
        for value in tags["effect"]:
            self.assertIn(value, {"伤害", "控制", "增益", "减益"})
        for value in tags["target"]:
            self.assertIn(value, {"自身", "友军", "敌军"})
        for value in tags["scope"]:
            self.assertIn(value, {"单体", "群体", "全体"})

    def test_source_is_sanzhan_official(self) -> None:
        entry = CONFIG_DOC["skills"]["fu_ming_zi_li"]
        self.assertEqual(entry["source"], "sanzhan_official")
        self.assertEqual(entry["sources"], ["sanzhan_official"])


class LibraryWiringTests(unittest.TestCase):
    """袁术条目挂自带（v5.35 第二波收口）：真实武将库出战两回合内必得玉玺。

    generals.json 的 ``yuan_shu.inherent_skill`` 已指到 ``fu_ming_zi_li``；
    本类用 ``web_data.build_battle_config``（真实武将目录 + 真实战法定义）
    出战验证自带战法真的跟着武将进场，数据文件复制到临时目录、不写用户数据。
    """

    def test_yuan_shu_inherent_skill_wired(self) -> None:
        generals = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]
        self.assertEqual(
            generals["yuan_shu"]["inherent_skill"], "fu_ming_zi_li"
        )

    def test_yuan_shu_battle_gains_yu_xi_within_two_rounds(self) -> None:
        import shutil
        import tempfile

        from battle_arena.web_data import (
            DATA_DIR,
            build_battle_config,
            build_catalog,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            catalog = build_catalog(data_dir)
            self.assertEqual(
                catalog.generals_by_uid["yuan_shu"]["inherent_skill_id"],
                "fu_ming_zi_li",
                "目录里袁术的自带应为符命自立",
            )
            first_round_gains = 0
            for seed in range(1, 9):
                request = {
                    "max_rounds": 3,
                    "seed": seed,
                    "teams": [
                        {
                            "generals": [
                                {"uid": "yuan_shu", "troops": 10000,
                                 "level": 50},
                            ]
                        },
                        {
                            "generals": [
                                {"uid": "guan_yu", "troops": 10000,
                                 "level": 50},
                            ]
                        },
                    ],
                }
                config, _ = build_battle_config(request, catalog=catalog)
                battle = build_battle(parse_config(config), seed=seed)
                applied: list[tuple[int, str, str]] = []

                def on_applied(event) -> None:
                    payload = event.payload or {}
                    applied.append(
                        (event.round_no, payload.get("state_id"),
                         event.target_id)
                    )

                battle.context.event_bus.subscribe(
                    EventType.STATE_APPLIED, on_applied
                )
                battle.run()
                yu_xi = [
                    row for row in applied
                    if row[1] == "yu_xi" and row[2] == "A1"
                ]
                self.assertEqual(
                    len(yu_xi), 1,
                    f"seed={seed}：袁术出战玉玺应恰好施加一次",
                )
                self.assertIn(
                    yu_xi[0][0], (1, 2),
                    f"seed={seed}：应在第 1 或第 2 回合获得玉玺",
                )
                first_round_gains += yu_xi[0][0] == 1
            self.assertGreater(
                first_round_gains, 0,
                "8 种子内应出现第 1 回合 50% 直接获得玉玺的局",
            )


class AcquisitionTests(unittest.TestCase):
    """两回合内必得玉玺；会心 / 奇谋 / 玉玺同回合成套；过期回合。"""

    def test_gain_within_two_rounds_across_seeds(self) -> None:
        for seed in range(1, 13):
            _, applied, _ = _run_battle(_battle_config(), seed=seed)
            yu_xi = _applied_rows(applied, "yu_xi")
            self.assertEqual(
                len(yu_xi), 1, f"seed={seed}：玉玺应恰好施加一次"
            )
            gain_round = yu_xi[0][0]
            self.assertIn(
                gain_round, (1, 2), f"seed={seed}：应在第 1 或第 2 回合获得"
            )
            for state_id in ("critical", "strategy_critical"):
                rows = _applied_rows(applied, state_id)
                self.assertEqual(
                    [row[0] for row in rows], [gain_round],
                    f"seed={seed}：{state_id} 应与玉玺同回合成套施加",
                )

    def test_round1_hit_applies_full_stack_once(self) -> None:
        # seed=1：第 1 回合 50% 掷中；第 2 回合因已持有玉玺不再施加。
        _, applied, _ = _run_battle(_battle_config(), seed=1)
        for state_id in ("yu_xi", "critical", "strategy_critical"):
            self.assertEqual(
                [row[0] for row in _applied_rows(applied, state_id)], [1],
                state_id,
            )

    def test_round1_miss_guaranteed_round2(self) -> None:
        # seed=2：第 1 回合 50% 未中，第 2 回合必得。
        _, applied, _ = _run_battle(_battle_config(), seed=2)
        for state_id in ("yu_xi", "critical", "strategy_critical"):
            self.assertEqual(
                [row[0] for row in _applied_rows(applied, state_id)], [2],
                state_id,
            )

    def test_states_expire_at_round9_start_both_curves(self) -> None:
        # 第 1 回合获得 duration=8、第 2 回合获得 duration=7：都到
        # 第 9 回合开始时过期（第 8 回合数值已归 0）。
        for seed in (1, 2):
            _, _, expired = _run_battle(
                _battle_config(max_rounds=9), seed=seed
            )
            expired_rounds = [
                round_no for round_no, state_id, target_id in expired
                if state_id == "yu_xi" and target_id == "A1"
            ]
            self.assertEqual(expired_rounds, [9], f"seed={seed}")

    def test_frozen_params_carry_declared_decay(self) -> None:
        for seed, expected_decay in ((1, DECAY_R1), (2, DECAY_R2)):
            _, applied, _ = _run_battle(_battle_config(), seed=seed)
            row = _applied_rows(applied, "critical")[0]
            params = row[4]
            self.assertEqual(params["chance"], 1.0)
            self.assertAlmostEqual(params["round_decay"], expected_decay)


class CriticalCurveTests(unittest.TestCase):
    """引擎聚合口径：会心 / 奇谋几率逐回合等差衰减到第 8 回合恰为 0。"""

    def _resolve_curve(self, *, damage_type, decay, applied_round,
                       current_round):
        battle = build_battle(parse_config({
            "max_rounds": 1,
            "skill_library": {"bl_active": _active_def()},
            "teams": [
                {"generals": [_general("袁术", speed=300)]},
                {"generals": [_general("乙", speed=10)]},
            ],
        }), seed=0)
        state_id = (
            "critical"
            if damage_type is DamageType.WEAPON
            else "strategy_critical"
        )
        registry = battle.context.states
        registry.add(StateInstance(
            instance_id=registry.next_instance_id(),
            state_id=state_id,
            owner_id="A1",
            source_id="A1",
            source_skill_id="fu_ming_zi_li",
            applied_round=applied_round,
            applied_phase="ROUND_START",
            runtime_params=CriticalStateParams(
                chance=1.0, round_decay=decay,
            ),
        ))
        battle.context.current_round = current_round
        return battle.systems.stage11_state_runtime.resolve_critical(
            battle.context, source_id="A1", damage_type=damage_type
        )

    def test_round1_gain_curve_decays_to_zero_at_round8(self) -> None:
        for index in range(8):
            round_no = index + 1
            outcome = self._resolve_curve(
                damage_type=DamageType.WEAPON,
                decay=DECAY_R1,
                applied_round=1,
                current_round=round_no,
            )
            expected = (8 - round_no) / 7
            self.assertAlmostEqual(
                outcome.chance, expected, places=12,
                msg=f"第 {round_no} 回合会心几率",
            )
        outcome = self._resolve_curve(
            damage_type=DamageType.WEAPON,
            decay=DECAY_R1, applied_round=1, current_round=8,
        )
        self.assertEqual(outcome.chance, 0.0, "第 8 回合恰为 0")
        self.assertFalse(outcome.triggered)

    def test_round2_gain_curve_decays_to_zero_at_round8(self) -> None:
        for index in range(2, 9):
            outcome = self._resolve_curve(
                damage_type=DamageType.WEAPON,
                decay=DECAY_R2,
                applied_round=2,
                current_round=index,
            )
            expected = (8 - index) / 6
            self.assertAlmostEqual(
                outcome.chance, expected, places=12,
                msg=f"第 {index} 回合会心几率（第 2 回合获得）",
            )
        outcome = self._resolve_curve(
            damage_type=DamageType.WEAPON,
            decay=DECAY_R2, applied_round=2, current_round=8,
        )
        self.assertEqual(outcome.chance, 0.0, "第 8 回合恰为 0")

    def test_strategy_damage_uses_strategy_critical_curve(self) -> None:
        outcome = self._resolve_curve(
            damage_type=DamageType.STRATEGY,
            decay=DECAY_R1, applied_round=1, current_round=3,
        )
        self.assertAlmostEqual(outcome.chance, 5 / 7, places=12)

    def test_full_chance_triggers_without_roll(self) -> None:
        outcome = self._resolve_curve(
            damage_type=DamageType.WEAPON,
            decay=DECAY_R1, applied_round=1, current_round=1,
        )
        self.assertEqual(outcome.chance, 1.0)
        self.assertTrue(outcome.triggered)


class ActivationCurveTests(unittest.TestCase):
    """主将发动率 +25（准备战法 +35），同法衰减；突击不受影响。"""

    def _chance(self, *, prepared=False, assault=False, rate=0.25,
                prepared_rate=0.35, decay=DECAY_R1, applied_round=1,
                current_round=1):
        skill_id = "bl_prepared" if prepared else "bl_active"
        library = {"bl_active": _active_def(chance=0.3)}
        if prepared:
            library["bl_prepared"] = _active_def(
                skill_id="bl_prepared", name="准备探针",
                chance=0.3, prepared=True,
            )
        if assault:
            library["bl_assault"] = {
                "id": "bl_assault",
                "name": "突击探针",
                "type": "ASSAULT",
                "activation_chance": 0.3,
                "target": "SINGLE_RANDOM_ENEMY",
                "damage": {"type": "WEAPON", "coefficient": 1.0},
            }
        skill_id = (
            "bl_assault" if assault else ("bl_prepared" if prepared else "bl_active")
        )
        battle = build_battle(parse_config({
            "max_rounds": 1,
            "skill_library": library,
            "teams": [
                {"generals": [_general("袁术", speed=300,
                                       inherent=skill_id)]},
                {"generals": [_general("乙", speed=10)]},
            ],
        }), seed=0)
        runtime = next(
            item for item in battle.context.skill_runtimes.values()
            if item.owner_id == "A1"
        )
        registry = battle.context.states
        registry.add(StateInstance(
            instance_id=registry.next_instance_id(),
            state_id="arena_activation_up",
            owner_id="A1",
            source_id="A1",
            source_skill_id="fu_ming_zi_li",
            applied_round=applied_round,
            applied_phase="ROUND_START",
            runtime_params=ArenaActivationRateParams(
                rate, skill_type=SkillType.ACTIVE,
                prepared_rate=prepared_rate, round_decay=decay,
            ),
        ))
        battle.context.current_round = current_round
        return effective_activation_chance(battle.context, battle.systems, runtime)

    def test_non_prepared_active_curve(self) -> None:
        for index in range(8):
            round_no = index + 1
            chance = self._chance(current_round=round_no)
            expected = 0.3 + 0.25 * (8 - round_no) / 7
            self.assertAlmostEqual(
                chance, min(1.0, expected), places=12,
                msg=f"第 {round_no} 回合主动战法发动率",
            )
        self.assertEqual(self._chance(current_round=8), 0.3, "第 8 回合归 0")

    def test_prepared_active_gets_35_percent(self) -> None:
        self.assertAlmostEqual(
            self._chance(prepared=True, current_round=1), 0.3 + 0.35, places=12
        )
        self.assertAlmostEqual(
            self._chance(prepared=True, current_round=2),
            0.3 + 0.35 * 6 / 7, places=12,
        )
        self.assertEqual(
            self._chance(prepared=True, current_round=8), 0.3, "第 8 回合归 0"
        )

    def test_assault_is_not_boosted(self) -> None:
        self.assertAlmostEqual(
            self._chance(assault=True, current_round=1), 0.3, places=12,
            msg="主动战法发动几率只作用于 ACTIVE，突击不吃加成",
        )

    def test_prepared_mode_detection(self) -> None:
        # 准备战法判据：PreparationMode.REQUIRED（engine 定义层）。
        battle = build_battle(parse_config({
            "max_rounds": 1,
            "skill_library": {
                "bl_active": _active_def(chance=0.3),
                "bl_prepared": _active_def(
                    skill_id="bl_prepared", name="准备探针",
                    chance=0.3, prepared=True,
                ),
            },
            "teams": [
                {"generals": [_general("袁术", speed=300,
                                       inherent="bl_prepared")]},
                {"generals": [_general("乙", speed=10)]},
            ],
        }), seed=0)
        runtime = next(
            item for item in battle.context.skill_runtimes.values()
            if item.owner_id == "A1"
        )
        self.assertIs(
            runtime.definition.preparation_mode, PreparationMode.REQUIRED
        )


class CommanderGatingTests(unittest.TestCase):
    """副将不吃发动率加成；玉玺与会心 / 奇谋照常。"""

    def test_deputy_gets_no_activation_state(self) -> None:
        holder = _general(
            "袁术", position="DEPUTY_1", speed=200, inherent="fu_ming_zi_li"
        )
        commander = _general("甲", speed=300, inherent="bl_active")
        config = _battle_config(holder=holder)
        config["teams"][0]["generals"] = [commander, holder]
        _, applied, _ = _run_battle(config, seed=1)
        deputy_id = _unit_id(config, "袁术")
        rows = [
            row for row in applied
            if row[2] == deputy_id and row[3] == "fu_ming_zi_li"
        ]
        state_ids = {row[1] for row in rows}
        self.assertEqual(
            state_ids, {"yu_xi", "critical", "strategy_critical"},
            "副将获得玉玺与会心 / 奇谋，但不获得发动率状态",
        )
        for state_id in ("yu_xi", "critical", "strategy_critical"):
            self.assertEqual(
                [row[0] for row in rows if row[1] == state_id], [1],
                state_id,
            )

    def test_commander_gets_activation_state(self) -> None:
        _, applied, _ = _run_battle(_battle_config(), seed=1)
        rows = _applied_rows(applied, "arena_activation_up")
        self.assertEqual([row[0] for row in rows], [1])
        params = rows[0][4]
        self.assertEqual(params["rate"], 0.25)
        self.assertEqual(params["prepared_rate"], 0.35)


def _unit_id(config, name):
    """按内联配置推断单位 id（team_id + 序号）。"""

    for team in config["teams"]:
        for index, general in enumerate(team["generals"]):
            if general["name"] == name:
                return f"{team['team_id']}{index + 1}"
    raise AssertionError(f"general not found: {name}")


if __name__ == "__main__":
    unittest.main()

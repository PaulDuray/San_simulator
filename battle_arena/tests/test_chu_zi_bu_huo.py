# -*- coding: utf-8 -*-
"""徐庶（xu_shu，v5.23，2026-12-20）+ 处兹不惑。

描述（用户原文逐字）："处兹不惑（主动，发动率50%）：使敌军群体（2-3人）
有50%概率（受智力影响）陷入灼烧（伤害率50%，受智力影响）、虚弱状态；
使我军群体（2-3人）有50%概率（受智力影响）进入休整（治疗率50%，受智力影响）、
急救（治疗率50%，受智力影响）状态。每种状态独立判定，均持续一回合。"

口径（用户 2026-12-20 三项裁决）：
- 四个施加概率共用智力因子 a=b=810.543、c=1；灼烧伤害率与治疗率的
  「受智力」走框架内置公式（DOT 基础公式 / attribute+heal_coefficient）；
- 急救不写 effect_chance = 每次受伤必触发（御林阵同款键形）；
- 我军群体（2-3人）含徐庶本人（CHOOSE_N_RANDOM_TEAM）。

校准锚点：满红典藏动态 50 级全智力加点徐庶
面板 = 93 + 2.33×49 + 120 = 327.17 → round1 = 327.2，
cal = (327.2×1.2 + 20)×1.1 = 453.904 → 0.5×((453.904+810.543)/810.543) = 78%。
"""

from __future__ import annotations

import json
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle, runner, scaling  # noqa: E402
from battle_arena.config import AttributeScaling, parse_config  # noqa: E402
from battle_arena.web_data import build_battle_config, load_catalog  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "chu_zi_bu_huo"
_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]
_SKILL = _LIB["skill_library"][SKILL_ID]
_LIB_MAP = {SKILL_ID: _SKILL}

_STATE_IDS = ("burn", "weakness", "recuperation", "first_aid")
_A = 810.543  # 四概率共用 a=b（c=1）


def _g(name, position="COMMANDER", speed=100, **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 150, "defense": 200, "speed": speed,
            "intelligence": 100, "troop_type": "SPEAR"}
    base.update(extra)
    return base


def _battle(*, seed=5, rounds=1, xu_intel=453.904):
    teams = [
        {"generals": [
            _g("徐庶", speed=300, intelligence=xu_intel,
               inherent_skill=SKILL_ID),
            _g("蜀友甲", position="DEPUTY_1", speed=80, attack=1),
            _g("蜀友乙", position="DEPUTY_2", speed=70, attack=1),
        ]},
        {"generals": [
            _g("敌甲", speed=60, attack=1),
            _g("敌乙", position="DEPUTY_1", speed=55, attack=1),
            _g("敌丙", position="DEPUTY_2", speed=50, attack=1),
        ]},
    ]
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": _LIB_MAP,
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _events(battle, *names, **filters):
    out = []
    for e in battle.context.event_bus.history:
        if e.event_type.name not in names:
            continue
        p = e.payload or {}
        if all(p.get(k) == v for k, v in filters.items()):
            out.append(e)
    return out


def _state_targets(battle, state_id):
    return {
        e.target_id for e in _events(battle, "STATE_APPLIED",
                                     state_id=state_id,
                                     source_skill_id=SKILL_ID)
    }


class ShapeTests(unittest.TestCase):

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["xu_shu"]
        self.assertEqual(g["name"], "徐庶")
        self.assertEqual(g["faction"], "蜀")
        self.assertEqual(g["command_cost"], 6)
        self.assertEqual(g["star"], 5)
        self.assertEqual(
            g["aptitudes"],
            {"CAVALRY": "S", "SHIELD": "B", "BOW": "A",
             "SPEAR": "B", "SIEGE": "B"},
        )
        expected = {"attack": (64.0, 0.3), "intelligence": (93.0, 2.33),
                    "defense": (87.0, 1.70), "speed": (48.0, 0.51),
                    "politics": (80.0, 0.79), "charisma": (81.0, 1.05)}
        for key, (base, growth) in expected.items():
            self.assertEqual(g["base_attributes"][key], base)
            self.assertEqual(g["growth"][key], growth)
        self.assertEqual(g["inherent_skill"], SKILL_ID)

    def test_skill_shape(self) -> None:
        self.assertEqual(_SKILL["type"], "ACTIVE")
        self.assertEqual(_SKILL["activation_chance"], 0.5)
        enemy_group, team_group = _SKILL["actions"]
        # 敌军群体（2-3 人）：灼烧 + 虚弱同组目标
        self.assertEqual(enemy_group["target"], "CHOOSE_N_RANDOM_ENEMY")
        self.assertEqual(enemy_group["target_count"], [2, 3])
        burn, weakness = enemy_group["actions"]
        self.assertEqual(burn["state_id"], "burn")
        self.assertEqual(burn["continuous_damage_coefficient"], 0.5)
        self.assertEqual(weakness["state_id"], "weakness")
        # 我军群体（2-3 人，含徐庶）：休整 + 急救同组目标
        self.assertEqual(team_group["target"], "CHOOSE_N_RANDOM_TEAM")
        self.assertEqual(team_group["target_count"], [2, 3])
        recu, first_aid = team_group["actions"]
        self.assertEqual(recu["state_id"], "recuperation")
        self.assertEqual(recu["attribute"], "INTELLIGENCE")
        self.assertEqual(recu["heal_coefficient"], 0.5)
        self.assertEqual(first_aid["state_id"], "first_aid")
        self.assertEqual(first_aid["attribute"], "INTELLIGENCE")
        self.assertEqual(first_aid["heal_coefficient"], 0.5)
        self.assertNotIn("effect_chance", first_aid,
                         "急救不写内部概率 = 每次受伤必触发")
        self.assertNotIn("recovery_model", first_aid, "治疗率型急救键形")
        # 四状态共用法：chance 0.5 + 同一 chance_scaling + duration 1
        shared = {"attribute": "INTELLIGENCE", "a": _A, "b": _A, "c": 1}
        for action in (burn, weakness, recu, first_aid):
            self.assertEqual(action["chance"], 0.5)
            self.assertEqual(action["chance_scaling"], shared)
            self.assertEqual(action["duration"], 1)
            self.assertEqual(action["removable"], True)

    def test_config_shape(self) -> None:
        cfg = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"][SKILL_ID]
        self.assertEqual(
            cfg["description"],
            "使敌军群体（2-3人）有50%概率（受智力影响）陷入灼烧（伤害率50%，"
            "受智力影响）、虚弱状态；使我军群体（2-3人）有50%概率（受智力影响）"
            "进入休整（治疗率50%，受智力影响）、急救（治疗率50%，受智力影响）"
            "状态。每种状态独立判定，均持续一回合。",
        )
        self.assertEqual(cfg["source"], "sanzhan_official")
        tags = cfg["tags"]
        self.assertEqual(tags["damage_state"], ["灼烧"])
        self.assertEqual(tags["effect"], ["伤害", "减益", "增益"])
        self.assertEqual(tags["buff"], ["治疗", "休整", "急救"])
        self.assertEqual(tags["debuff"], ["灼烧", "虚弱"])


class CalibrationTests(unittest.TestCase):
    """满红典藏动态 50 级全智力徐庶 → 概率放大到 78%。"""

    def test_anchor_78pct(self) -> None:
        panel = round(93 + 2.33 * 49 + 120, 1)
        self.assertEqual(panel, 327.2)
        cal = (panel * 1.2 + 20) * 1.1
        self.assertAlmostEqual(cal, 453.904, places=3)
        raw = _SKILL["actions"][0]["actions"][0]["chance_scaling"]
        s = AttributeScaling(attribute=raw["attribute"], a=raw["a"],
                             b=raw["b"], c=raw["c"])
        self.assertEqual(raw["attribute"], "INTELLIGENCE")
        self.assertAlmostEqual(raw["a"], _A, places=3)
        self.assertAlmostEqual(raw["b"], _A, places=3)
        self.assertAlmostEqual(0.5 * s.factor(cal), 0.78, places=3)
        # a=b>0：0 智力时倍率 1 → 概率仍是基准 50%（本校准形态如此）。
        self.assertAlmostEqual(s.factor(0.0), 1.0, places=6)

    def test_runtime_chance_value(self) -> None:
        # 智力 = 校准值 453.904 时，每个状态掷骰值 = 0.78。
        battle = _battle(rounds=1, seed=5)
        holder = _unit(battle, "徐庶")
        intel_at_cast: list[float] = []

        def on_round_started(event) -> None:
            intel_at_cast.append(scaling.unit_attribute_value(
                battle.context, holder, "INTELLIGENCE"))

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                           on_round_started)
        original = battle.context.random.chance
        rolls: list[float] = []

        def forced(probability) -> bool:
            value = float(probability)
            if abs(value - 0.5) < 1e-9:      # 发动判定必成
                return True
            expected = 0.5 * (intel_at_cast[0] + _A) / _A
            if abs(value - expected) < 1e-6:
                rolls.append(value)
                return True
            return original(probability)

        battle.context.random.chance = forced
        battle.run()
        self.assertTrue(rolls, "四状态应各掷骰")
        for value in rolls:
            self.assertAlmostEqual(value, 0.78, places=3,
                                   msg=f"校准点掷骰值应 0.78：{value}")


class BehaviorTests(unittest.TestCase):

    @staticmethod
    def _forced_battle(**kw):
        battle = _battle(**kw)
        original = battle.context.random.chance

        def forced(probability) -> bool:
            value = float(probability)
            if abs(value - 0.5) < 1e-9:      # 发动判定必成
                return True
            if 0.4 < value < 0.9:            # 四状态掷骰（0.5×倍率）必成
                return True
            return original(probability)

        battle.context.random.chance = forced
        return battle

    def test_groups_sides_and_range(self) -> None:
        # 全部强制成功：灼烧/虚弱只落敌军，休整/急救只落我军，各 2-3 人。
        battle = self._forced_battle(rounds=1, seed=5)
        battle.run()
        holder = _unit(battle, "徐庶")
        enemies = {u.unit_id for u in battle.context.units.values()
                   if u.team_id != holder.team_id}
        allies = {u.unit_id for u in battle.context.units.values()
                  if u.team_id == holder.team_id}
        for state_id, side, label in (
            ("burn", enemies, "敌军"), ("weakness", enemies, "敌军"),
            ("recuperation", allies, "我军"), ("first_aid", allies, "我军"),
        ):
            targets = _state_targets(battle, state_id)
            self.assertTrue(targets, f"{state_id} 应有目标")
            self.assertTrue(targets <= side,
                            f"{state_id} 只能落在{label}：{targets}")
            self.assertIn(len(targets), {2, 3}, f"{state_id} 群体 2-3 人")

    def test_states_roll_independently(self) -> None:
        # 自然掷骰 30 种子：同目标应出现只中灼烧不中虚弱（或反之）等组合。
        xor_seen = False
        for seed in range(1, 31):
            battle = _battle(rounds=2, seed=seed)
            battle.run()
            per_target = defaultdict(set)
            for state_id in _STATE_IDS:
                for target in _state_targets(battle, state_id):
                    per_target[target].add(state_id)
            for states in per_target.values():
                if ("burn" in states) != ("weakness" in states):
                    xor_seen = True
                if ("recuperation" in states) != ("first_aid" in states):
                    xor_seen = True
        self.assertTrue(xor_seen, "30 种子内应出现同目标只中其一（独立判定）")

    def test_team_group_includes_xu_shu(self) -> None:
        # 我军群体含徐庶本人：多种子下徐庶应被选入过。
        included = False
        for seed in range(1, 31):
            battle = _battle(rounds=2, seed=seed)
            battle.run()
            holder = _unit(battle, "徐庶")
            if holder.unit_id in (_state_targets(battle, "recuperation")
                                  | _state_targets(battle, "first_aid")):
                included = True
                break
        self.assertTrue(included, "30 种子内徐庶本人应被选入我军群体")

    def test_duration_one_round_expiry(self) -> None:
        # 只第 1 回合发动（避免刷新）：普通状态下一回合到期；burn 为 DOT，
        # 施加后跳一跳、于再下一回合发出 STATE_EXPIRED（既有语义）。
        battle = _battle(rounds=3, seed=5)
        current_round = [0]

        def on_round_started(event) -> None:
            current_round[0] = getattr(event, "round_no", current_round[0]) or (
                current_round[0] + 1)

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                           on_round_started)
        original = battle.context.random.chance

        def forced(probability) -> bool:
            value = float(probability)
            if abs(value - 0.5) < 1e-9:      # 发动判定仅第 1 回合必成
                return current_round[0] <= 1
            if 0.4 < value < 0.9:            # 四状态掷骰必成
                return True
            return original(probability)

        battle.context.random.chance = forced
        battle.run()
        applied = {sid for sid in _STATE_IDS if _state_targets(battle, sid)}
        self.assertEqual(applied, set(_STATE_IDS), "四状态均应施加")
        expired = {(e.payload or {}).get("state_id")
                   for e in _events(battle, "STATE_EXPIRED")}
        self.assertTrue(applied <= expired,
                        f"持续 1 回合的状态应到期：缺失 {applied - expired}")


class RealDataTests(unittest.TestCase):

    def test_real_data_smoke_runs(self) -> None:
        # 真实库加载：徐庶（蜀）带队 vs 三人队跑通，且战报出现处兹不惑。
        catalog = load_catalog()
        lineup = {
            "teams": [
                {"generals": [
                    {"uid": "xu_shu", "troops": 10000},
                    {"uid": "guan_yu", "troops": 10000},
                    {"uid": "zhang_fei", "troops": 10000},
                ]},
                {"generals": [
                    {"uid": "ex_lv_bu", "troops": 10000},
                    {"uid": "zhao_yun", "troops": 10000},
                    {"uid": "guan_yin_ping", "troops": 10000},
                ]},
            ],
        }
        config, _ = build_battle_config(lineup, catalog=catalog)
        cast_seen = False
        for seed in range(1, 21):
            result = runner.simulate(config, seed=seed)
            self.assertGreaterEqual(result.rounds_completed, 1)
            if "处兹不惑" in result.report_text:
                cast_seen = True
                break
        self.assertTrue(cast_seen, "20 种子内应出现处兹不惑发动")


if __name__ == "__main__":
    unittest.main()

# -*- coding:utf-8 -*-
"""v5.41 P1 框架：recovery 动作支持治疗平分 split_among_targets。

口径（每条对应一个 test，改口径时两处一起改）：
- ① 不写键 → 逐目标各发全额（对照场景，行为与改前一致；逐字节不变
  由 test_unified_parity 金样零变化背书）
  → test_no_key_each_target_gets_full_amount
- ② split_among_targets: true + 3 目标 → 每人 1/3（平分作用在治疗量
  基值上：heal_coefficient 先除以 N 再走治疗公式）
  → test_split_three_targets_get_one_third
- ③ 候选不足：CHOOSE_N_RANDOM_TEAM 声明 3 人、我军只剩 2 人（TEAM 候选
  含自身共 2 人）→ 按实际人数重新平分，每人 1/2
  → test_candidates_fewer_than_declared_redivide
- ④ 固定量 amount 形态平分：amount 901 / 3 目标 → 每人 int(901/3)=300
  → test_fixed_amount_is_split
- ⑤ 只写 split_among_targets 不写治疗量 → 解析期中文报错
  → test_split_without_heal_amount_rejected / test_split_non_bool_rejected
- ⑥ 平分后进阶系数照常生效：rate 平分后仍乘 (1 + n×0.02)
  （v5.38 R3 口径，n = 施法者有效进阶数）
  → test_advancement_multiplier_still_applies

夹具风格复制 .agents/skills/sanzhan-skill-maker/assets/test_template.py；
战法库全部内联，不读写 data/ 用户真实数据。战斗前先用 damage 动作制造
伤兵（治疗量只有落在伤兵池内才实际生效），持有者自身不受击（CASTER
兵力口径恒定）。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import (  # noqa: E402
    ConfigError,
    parse_config,
    parse_skill_spec,
)
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.stage9_integerization import ExactRatio  # noqa: E402
from sgs_v2.battle_core.treatment_formula import (  # noqa: E402
    TreatmentFormulaSystem,
    TreatmentModifierSnapshot,
)

SKILL_ID = "recovery_split_probe"
MAX_ROUNDS = 1
CASTER_TROOPS = 10000
HEAL_COEFFICIENT = 1.2

_FORMULA = TreatmentFormulaSystem()


def _expected_base(rate: float, *, stars: int = 0) -> int:
    """与 _execute_recovery 同一实现的公式期望（attribute 省略 = 0；
    进阶乘区 = (100 + 2n) / 100，n = 施法者有效进阶数）。"""
    return _FORMULA.calculate(
        rate=rate,
        source_troops=CASTER_TROOPS,
        source_attribute=0,
        modifiers=TreatmentModifierSnapshot(
            red_pool_multiplier=ExactRatio(100 + 2 * stars, 100)
        ),
    ).nominal_recovery


# ---------- 内联战法库 ----------


def _split_skill(*, recovery_target: str, target_count=None,
                 split: bool | None = None, amount: int | None = None,
                 coefficient: float | None = HEAL_COEFFICIENT) -> dict:
    action: dict = {
        "type": "recovery",
        "target": recovery_target,
    }
    if target_count is not None:
        action["target_count"] = target_count
    if split is not None:
        action["split_among_targets"] = split
    if amount is not None:
        action["amount"] = amount
    if coefficient is not None:
        action["heal_coefficient"] = coefficient
    return {
        "id": SKILL_ID,
        "name": "治疗平分探针",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [
                    # 先制造伤兵：治疗量只有落在伤兵池内才实际生效。
                    {"type": "damage", "target": _hurt_target(recovery_target),
                     "coefficient": 8.0},
                    action,
                ],
            }
        ],
    }


def _hurt_target(recovery_target: str) -> str:
    """damage 前置的目标：与恢复目标同侧即可（持有者自身除外）。
    TEAM / CHOOSE_N_RANDOM_TEAM 场景打队友（FIXED_ALL_ALLIES 不含自身，
    CASTER 兵力口径不被扰动）；敌军场景打敌军全体。
    注意侧别判定要用 ENEM / TEAM：复数 ENEMIES 不含单数子串 ENEMY。"""
    return "FIXED_ALL_ALLIES" if "TEAM" in recovery_target else "FIXED_ALL_ENEMIES"


# ---------- 组阵容 ----------


def _general(name: str, position: str = "COMMANDER", **extra) -> dict:
    general = {
        "name": name, "position": position, "troops": 50000,
        "attack": 1, "defense": 200, "speed": 10, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _holder(**extra) -> dict:
    # 速度 300 先手；attack 2000 让 damage 前置必出足量伤兵。
    return _general(
        "持有者", inherent_skill=SKILL_ID, speed=300, attack=2000,
        troops=CASTER_TROOPS, **extra,
    )


def _enemies(count: int = 3) -> list[dict]:
    return [
        _general(f"敌{index}", position="COMMANDER" if index == 1 else f"DEPUTY_{index - 1}")
        for index in range(1, count + 1)
    ]


def _battle(skill: dict, *, allies: list[dict] | None = None,
            enemies: list[dict] | None = None, seed: int = 5) -> object:
    config = parse_config({
        "max_rounds": MAX_ROUNDS,
        "seed": seed,
        "skill_library": {SKILL_ID: skill},
        "teams": [
            {"generals": allies if allies is not None else [_holder()]},
            {"generals": enemies if enemies is not None else _enemies()},
        ],
    })
    return build_battle(config, seed=seed)


# ---------- 观察 ----------


def _unit(battle, name: str):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _collect_heals(battle):
    """订阅 TROOPS_RECOVERED，返回读取函数（run() 之后调用）：
    行列表 {target_id, base_recovery, actual_recovery}（>0 才有事件）。"""
    rows: list[dict] = []
    battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, rows.append)

    def read() -> list[dict]:
        out = []
        for event in rows:
            payload = event.payload or {}
            if payload.get("source_skill_id") != SKILL_ID:
                continue
            out.append({
                "target_id": payload.get("target_id") or event.target_id,
                "base_recovery": int(payload.get("base_recovery", 0) or 0),
                "actual_recovery": int(payload.get("actual_recovery", 0) or 0),
            })
        return out

    return read


def _actual_by_target(rows: list[dict]) -> dict[str, int]:
    return {row["target_id"]: row["actual_recovery"] for row in rows}


def _base_by_target(rows: list[dict]) -> dict[str, int]:
    return {row["target_id"]: row["base_recovery"] for row in rows}


# ---------- 用例 ----------


class RecoverySplitTests(unittest.TestCase):
    """执行层：逐目标全额 / 平分 / 候选不足重平分 / 固定量 / 进阶。"""

    def test_no_key_each_target_gets_full_amount(self) -> None:
        # ① 不写键：3 个受伤敌军各回全额（逐目标各发全额）。
        battle = _battle(_split_skill(recovery_target="FIXED_ALL_ENEMIES"))
        read = _collect_heals(battle)
        battle.run()
        rows = read()
        expected = _expected_base(HEAL_COEFFICIENT)
        by_target = _actual_by_target(rows)
        self.assertEqual(len(rows), 3, "3 个敌军各一条恢复行")
        for unit_id, actual in by_target.items():
            self.assertEqual(actual, expected, f"{unit_id} 应回全额 {expected}")

    def test_split_three_targets_get_one_third(self) -> None:
        # ② 平分：3 目标各得 1/3（heal_coefficient 先 ÷3 再走公式；
        # 1.2/3 = 0.4 精确）。
        battle = _battle(_split_skill(
            recovery_target="FIXED_ALL_ENEMIES", split=True))
        read = _collect_heals(battle)
        battle.run()
        rows = read()
        expected = _expected_base(HEAL_COEFFICIENT / 3)
        full = _expected_base(HEAL_COEFFICIENT)
        self.assertEqual(len(rows), 3)
        self.assertNotEqual(expected, full, "1/3 与全额应不同（防恒等假过）")
        for unit_id, actual in _actual_by_target(rows).items():
            self.assertEqual(actual, expected, f"{unit_id} 应回 1/3 = {expected}")

    def test_candidates_fewer_than_declared_redivide(self) -> None:
        # ③ 候选不足：声明 CHOOSE_N_RANDOM_TEAM 取 3 人，我军只有 2 人
        # （持有者 + 1 队友，TEAM 候选含自身）→ 按实际 2 人重新平分。
        # 持有者满血（damage 只打队友）无恢复行；队友应得 1/2 全额。
        battle = _battle(
            _split_skill(recovery_target="CHOOSE_N_RANDOM_TEAM",
                         target_count=3, split=True),
            allies=[_holder(), _general("队友", position="DEPUTY_1")],
            enemies=_enemies(1),
        )
        read = _collect_heals(battle)
        battle.run()
        rows = read()
        expected_half = _expected_base(HEAL_COEFFICIENT / 2)
        expected_third = _expected_base(HEAL_COEFFICIENT / 3)
        full = _expected_base(HEAL_COEFFICIENT)
        self.assertNotEqual(expected_half, expected_third, "1/2 与 1/3 应不同")
        self.assertNotEqual(expected_half, full)
        self.assertEqual(len(rows), 1, "持有者满血无恢复行，只有队友一条")
        self.assertEqual(rows[0]["target_id"], _unit(battle, "队友").unit_id)
        self.assertEqual(
            rows[0]["actual_recovery"], expected_half,
            "候选 3 实际 2：按实际人数重平分 → 队友得 1/2",
        )

    def test_fixed_amount_is_split(self) -> None:
        # ④ 固定量形态：amount 901 / 3 目标 → 每人 int(901/3) = 300。
        battle = _battle(_split_skill(
            recovery_target="FIXED_ALL_ENEMIES", split=True, amount=901,
            coefficient=None))
        read = _collect_heals(battle)
        battle.run()
        rows = read()
        by_target = _actual_by_target(rows)
        self.assertEqual(len(rows), 3)
        for unit_id, actual in by_target.items():
            self.assertEqual(actual, 300, f"{unit_id} 应得 int(901/3)=300")

    def test_advancement_multiplier_still_applies(self) -> None:
        # ⑥ 平分后进阶系数照常生效：rate=1.2/2=0.6，乘区 (1 + n×0.02)。
        # n = 施法者有效进阶数（advancement 2、无皮肤 → 1.04）。
        advanced = _battle(_split_skill(
            recovery_target="FIXED_ALL_ENEMIES", split=True),
            allies=[_holder(advancement=2)],
            enemies=_enemies(2),
        )
        read = _collect_heals(advanced)
        advanced.run()
        expected_advanced = _expected_base(HEAL_COEFFICIENT / 2, stars=2)
        expected_plain = _expected_base(HEAL_COEFFICIENT / 2)
        self.assertNotEqual(expected_advanced, expected_plain, "进阶乘区应改变结果")
        for row in read():
            self.assertEqual(
                row["base_recovery"], expected_advanced,
                "平分后的 base_recovery = CEIL(兵力回复 × 0.6 × 1.04)",
            )


def _plain_entry(action: dict) -> dict:
    return {
        "id": SKILL_ID, "name": "平分探针", "type": "COMMAND",
        "target": "SELF",
        "triggers": [{"event": "ACTION_START_SKILLS",
                      "chance": 1.0, "actions": [action]}],
    }


class RecoverySplitValidationTests(unittest.TestCase):
    """⑤ 负向：解析期中文报错。"""

    def test_split_without_heal_amount_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "至少一个同写"):
            parse_skill_spec(
                SKILL_ID, "$.probe",
                {SKILL_ID: _split_skill(
                    recovery_target="FIXED_ALL_ENEMIES", split=True,
                    coefficient=None)},
            )

    def test_split_with_amount_or_coefficient_passes(self) -> None:
        for payload in (
            {"heal_coefficient": 1.0},
            {"amount": 100},
            {"value": 100},
        ):
            with self.subTest(payload=payload):
                action = {"type": "recovery", "target": "FIXED_ALL_ENEMIES",
                          "split_among_targets": True, **payload}
                spec = parse_skill_spec(
                    SKILL_ID, "$.probe", {SKILL_ID: _plain_entry(action)}
                )
                recovery = spec.triggers[0].actions[0]
                self.assertTrue(recovery.split_among_targets)

    def test_split_non_bool_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigError, "true/false"):
            parse_skill_spec(
                SKILL_ID, "$.probe",
                {SKILL_ID: _split_skill(
                    recovery_target="FIXED_ALL_ENEMIES", split="yes")},
            )


if __name__ == "__main__":
    unittest.main()

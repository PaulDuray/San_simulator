# -*- coding:utf-8 -*-
"""v5.41 P1 框架：conditional 动作支持目标数 target_count。

口径（每条对应一个 test，改口径时两处一起改）：
- ① 不写 target_count → 行为与改前一致：CHOOSE_N_RANDOM_ENEMIES 只遍历
  1 个随机敌军；解析出的 ConditionalActionSpec.target_count_min /
  target_count_max 均为 None → test_no_key_iterates_one
- ② iterate CHOOSE_N_RANDOM_ENEMIES + target_count 2 → 恰好遍历 2 个
  不同敌军，分支逐目标判断（has_state 读遍历目标），分支动作落在各自
  遍历目标上 → test_count_two_iterates_two_distinct_enemies
- ③ target_count 写 [1, 2] 区间 → 每次执行随机取数（消费方式与
  damage / state 动作同处实现：_select_action_targets_base 的 CHOOSE_N_
  分支掷骰），遍历数 ∈ {1, 2} → test_range_draws_one_or_two
- ④ target_count 写在不需要数量的目标上（SELF）→ 与 damage / state 动作
  层既有行为一致：解析期只做「不小于 1 的整数」校验、不报错，执行期
  SELF 忽略数量（只遍历自己 1 人）→ test_count_on_self_is_ignored_like_damage_state
- ⑤ 非法值（0 / 负数 / 非整数 / min > max）解析期中文报错
  （与 damage / state 同一套 _parse_count_range / _require_int 文案）
  → test_invalid_values_fail_with_chinese_message

夹具风格复制 .agents/skills/sanzhan-skill-maker/assets/test_template.py；
战法库全部内联，不读写 data/ 用户真实数据。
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

SKILL_ID = "conditional_count_probe"
MAX_ROUNDS = 1


# ---------- 内联战法库 ----------

# 预挂探针状态：挂在敌甲身上，供分支 has_state 条件做逐目标差异判断。
PREM_STATE = "prem_count_state"
MARKER_HIT = "marker_hit_state"      # has_state 命中分支挂的标记
MARKER_OTHER = "marker_other_state"  # 兜底分支挂的标记

_SPECIAL_STATES = {
    PREM_STATE: {
        "name": "预挂探针（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
    MARKER_HIT: {
        "name": "命中标记（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
    MARKER_OTHER: {
        "name": "兜底标记（测试）",
        "side": "buff",
        "effects": [{"kind": "damage_taken_up", "rate": 0.0}],
    },
}


def _pre_marker_skill() -> dict:
    """敌甲的战前探针：给自己挂 PREM_STATE（COMMAND 战前触发器派发）。"""
    return {
        "id": "enemy_pre_marker",
        "name": "预挂探针",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": PREM_STATE,
                        "target": "SELF",
                        "duration": 99,
                        "removable": False,
                    }
                ],
            }
        ],
    }


def _conditional_skill(*, iterate: str = "CHOOSE_N_RANDOM_ENEMIES",
                       target_count=None, branches=None) -> dict:
    """被测 conditional 动作：遍历目标逐个判断，命中分支挂 MARKER_HIT，
    兜底分支挂 MARKER_OTHER。分支动作不写 target → 落在遍历目标上
    （forced_targets 压过动作缺省 SELF）。"""
    if branches is None:
        branches = [
            {
                "conditions": {"has_state": PREM_STATE},
                "actions": [
                    {
                        "type": "state", "state_id": MARKER_HIT,
                        "duration": 99, "removable": False,
                    }
                ],
            },
            {
                "actions": [
                    {
                        "type": "state", "state_id": MARKER_OTHER,
                        "duration": 99, "removable": False,
                    }
                ],
            },
        ]
    action: dict = {"type": "conditional", "iterate": iterate}
    if target_count is not None:
        action["target_count"] = target_count
    action["branches"] = branches
    return {
        "id": SKILL_ID,
        "name": "条件分支数量探针",
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [action],
            }
        ],
    }


# ---------- 组阵容 ----------


def _general(name: str, position: str = "COMMANDER", **extra) -> dict:
    general = {
        "name": name, "position": position, "troops": 50000,
        "attack": 1, "defense": 200, "speed": 10, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _holder() -> dict:
    # 速度 300：永远先手，第 1 回合行动开始即触发。
    return _general("持有者", inherent_skill=SKILL_ID, speed=300)


def _enemies() -> list[dict]:
    # 敌甲带战前预挂探针；双方攻击都是 1，战斗无伤亡、无干扰。
    return [
        _general("敌甲", inherent_skill="enemy_pre_marker"),
        _general("敌乙", position="DEPUTY_1"),
    ]


def _battle(skill: dict, *, seed: int = 5) -> object:
    config = parse_config({
        "max_rounds": MAX_ROUNDS,
        "seed": seed,
        "skill_library": {SKILL_ID: skill, "enemy_pre_marker": _pre_marker_skill()},
        "special_states": _SPECIAL_STATES,
        "teams": [
            {"generals": [_holder()]},
            {"generals": _enemies()},
        ],
    })
    return build_battle(config, seed=seed)


# ---------- 观察 ----------


def _unit(battle, name: str):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _collect_markers(battle):
    """订阅 STATE_APPLIED，返回读取函数（run() 之后调用）：
    单位 → 挂到的 marker 列表（只看两个 marker 状态）。必须在 run() 之前订阅。"""
    events: list = []
    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, events.append)

    def read() -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for event in events:
            state_id = (event.payload or {}).get("state_id")
            if state_id in (MARKER_HIT, MARKER_OTHER):
                out.setdefault(event.target_id, []).append(state_id)
        return out

    return read


# ---------- 用例 ----------


class ParseShapeTests(unittest.TestCase):
    """解析形状：不写键字段为 None；写键字段同步。"""

    def test_no_key_fields_are_none(self) -> None:
        spec = parse_skill_spec(
            SKILL_ID, "$.probe", {SKILL_ID: _conditional_skill()}
        )
        action = spec.triggers[0].actions[0]
        self.assertIsNone(action.target_count_min)
        self.assertIsNone(action.target_count_max)

    def test_int_key_fills_both_bounds(self) -> None:
        spec = parse_skill_spec(
            SKILL_ID, "$.probe",
            {SKILL_ID: _conditional_skill(target_count=2)},
        )
        action = spec.triggers[0].actions[0]
        self.assertEqual(action.target_count_min, 2)
        self.assertEqual(action.target_count_max, 2)

    def test_range_key_fills_bounds(self) -> None:
        spec = parse_skill_spec(
            SKILL_ID, "$.probe",
            {SKILL_ID: _conditional_skill(target_count=[1, 2])},
        )
        action = spec.triggers[0].actions[0]
        self.assertEqual(action.target_count_min, 1)
        self.assertEqual(action.target_count_max, 2)


class ConditionalTargetCountTests(unittest.TestCase):
    """执行层：遍历数量与逐目标分支落点。"""

    def test_no_key_iterates_one(self) -> None:
        # ① 不写键 → 数量恒 1（与改前逐字节一致的行为证据在此 +
        # test_unified_parity 金样零变化）。
        battle = _battle(_conditional_skill())
        read = _collect_markers(battle)
        battle.run()
        markers = read()
        enemy_ids = {_unit(battle, "敌甲").unit_id, _unit(battle, "敌乙").unit_id}
        per_unit = {uid: states for uid, states in markers.items() if states}
        self.assertEqual(
            set(per_unit), set(enemy_ids) & set(per_unit),
            "marker 只应落在敌军遍历目标上",
        )
        self.assertEqual(len(per_unit), 1, "不写 target_count：只遍历 1 个敌军")
        total_markers = sum(len(s) for s in per_unit.values())
        self.assertEqual(total_markers, 1, "该敌军只挂 1 个 marker")

    def test_count_two_iterates_two_distinct_enemies(self) -> None:
        # ② target_count 2 → 恰好遍历 2 个不同敌军；分支逐目标判断：
        # 敌甲（有预挂状态）走命中分支、敌乙走兜底分支；分支动作各自
        # 落在遍历目标上。
        battle = _battle(_conditional_skill(target_count=2))
        read = _collect_markers(battle)
        battle.run()
        markers = read()
        jia, yi = _unit(battle, "敌甲"), _unit(battle, "敌乙")
        self.assertEqual(
            markers.get(jia.unit_id), [MARKER_HIT],
            "敌甲有预挂状态 → 命中分支挂 marker_hit",
        )
        self.assertEqual(
            markers.get(yi.unit_id), [MARKER_OTHER],
            "敌乙无预挂状态 → 兜底分支挂 marker_other",
        )

    def test_range_draws_one_or_two(self) -> None:
        # ③ [1, 2] 区间：每次执行随机取数（同一处 CHOOSE_N_ 掷骰实现）。
        # 多 seed 采样：每次遍历数 ∈ {1, 2}，且两种取值都实际出现过。
        seen: set[int] = set()
        for seed in range(1, 25):
            battle = _battle(_conditional_skill(target_count=[1, 2]), seed=seed)
            read = _collect_markers(battle)
            battle.run()
            markers = read()
            per_unit = {uid: states for uid, states in markers.items() if states}
            self.assertLessEqual(len(per_unit), 2, f"seed={seed} 最多遍历 2 人")
            self.assertGreaterEqual(len(per_unit), 1, f"seed={seed} 至少遍历 1 人")
            seen.add(len(per_unit))
        self.assertEqual(seen, {1, 2}, f"区间随机应两种取值都出现，实际 {seen}")

    def test_count_on_self_is_ignored_like_damage_state(self) -> None:
        # ④ SELF 不消费数量：与 damage / state 动作层既有行为一致——
        # 解析期通过（只校验 ≥1 整数），执行期忽略数量、只遍历自己。
        battle = _battle(
            _conditional_skill(iterate="SELF", target_count=2)
        )
        read = _collect_markers(battle)
        battle.run()
        markers = read()
        holder, jia, yi = (
            _unit(battle, "持有者"), _unit(battle, "敌甲"), _unit(battle, "敌乙"),
        )
        self.assertEqual(
            markers.get(holder.unit_id), [MARKER_OTHER],
            "持有者无预挂状态 → 兜底分支；SELF 恒 1 人，数量被忽略",
        )
        self.assertNotIn(jia.unit_id, markers)
        self.assertNotIn(yi.unit_id, markers)


class ConditionalTargetCountValidationTests(unittest.TestCase):
    """⑤ 负向：非法值解析期中文报错（与 damage / state 同一套文案）。"""

    def _assert_config_error(self, target_count, *, message: str) -> None:
        with self.assertRaisesRegex(ConfigError, message):
            parse_skill_spec(
                SKILL_ID, "$.probe",
                {SKILL_ID: _conditional_skill(target_count=target_count)},
            )

    def test_zero_rejected(self) -> None:
        self._assert_config_error(0, message="不能小于 1")

    def test_negative_rejected(self) -> None:
        self._assert_config_error(-3, message="不能小于 1")

    def test_non_int_rejected(self) -> None:
        self._assert_config_error("two", message="应为整数")

    def test_reversed_range_rejected(self) -> None:
        self._assert_config_error([2, 1], message="最小值不能大于最大值")

    def test_range_member_non_int_rejected(self) -> None:
        self._assert_config_error([1, "x"], message="应为整数")

    def test_range_wrong_length_rejected(self) -> None:
        self._assert_config_error([1, 2, 3], message="范围必须是")


if __name__ == "__main__":
    unittest.main()

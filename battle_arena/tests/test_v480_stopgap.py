# -*- coding:utf-8 -*-
"""v4.80 止血：两条执行路径（原生写法 / JSON 动作）在 v4.78 守卫之外的静默差异。

背景（2026-12-04 只读审计 + 用户逐条确认的三个口径）：
1. 原生守卫补 4 条（写了不生效或与动作路径结果不同 → 解析期报错）：
   - G1 原生施加刚毅 / 明策（闸门 + 状态自身双重掷骰，缩放不进自身判定）；
   - G2 原生对"运行参数不带 rate"的状态写 rate_scaling / rate_cap / rate_floor
     （chain_link 的 rate_scaling 走反馈因子通道，放行）；
   - G3 原生持续伤害条目写旧通道 scaling / output_scaling（两条路径结果
     不一致；持续伤害系数不再支持属性缩放——用户口径 2026-12-04）；
   - G4 uses（次数）只有 抵御 / 警戒 读取，其它状态写了报错（此前静默忽略，
     枪舞如风"2 次抵御"一直按 1 次结算）。
2. 动作侧修复 4 处：
   - F1 state 动作只写 rate_cap 时上限不执行（进入条件漏了 rate_cap）；
   - F2 state 动作施加 chain_link 时 rate_scaling 被缩放两次（通用缩放 +
     ratio_factor 专用通道；连环计走的原生路径无此问题）；
   - F3 state 动作写旧通道 scaling / output_scaling 报错（此前静默忽略）；
   - F4 dispel / cleanese 支持 target（此前写了被丢弃、作用对象退化为
     执行者自己）——用户口径：直接支持 target。
3. 抵御读取 uses（F5）+ 枪舞如风改 group（2-3 人 + 抵御 2 次，D1）。

运行：.venv\\Scripts\\python.exe -X utf8 -m unittest tests.test_v480_stopgap
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena import config as arena_config
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from battle_arena.custom_skills import (
    CONTINUOUS_DAMAGE_STATES,
    _state_params,
)
from battle_arena.config import parse_state_spec
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]


# ---------- 取条目 / 组阵容 ----------


def _entry(skill_id: str) -> dict:
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    skill = json.loads(json.dumps(raw["skill_library"][skill_id]))
    skill["id"] = skill_id
    return skill


def _special_states() -> dict:
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    return raw.get("special_states") or {}


def _general(name: str, position: str = "COMMANDER", **extra) -> dict:
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 1000, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


def _collect(battle, event_type) -> list:
    events: list = []
    battle.context.event_bus.subscribe(event_type, lambda e: events.append(e))
    return events


def _pair(entry: dict, skill_type: str = "PASSIVE", target: str = "SELF") -> tuple[dict, dict]:
    """同一个状态条目的原生 / 动作两种写法。"""

    native = {"id": "probe", "type": skill_type, "target": target,
              "apply_states": [dict(entry)]}
    action = {"type": "state", "target": target, **entry}
    act = {"id": "probe", "type": skill_type, "target": target}
    if skill_type == "ACTIVE":
        native["activation_chance"] = 1.0
        act["activation_chance"] = 1.0
        act["actions"] = [action]
    else:
        act["triggers"] = [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                            "actions": [action]}]
    return native, act


def _probe_battle(skill: dict, *, team_a=None, team_b=None, max_rounds=1,
                  seed=5, extra_skills=None, inherent="probe"):
    """构建战斗并预订阅 STATE_APPLIED / DAMAGE_DEALT，返回 (battle, collected)。"""

    library = {skill["id"]: skill}
    library.update(extra_skills or {})
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed, "skill_library": library,
        "special_states": _special_states(),
        "teams": [{"generals": team_a or [_general("甲", speed=300,
                                                  inherent_skill=inherent)]},
                  {"generals": team_b or [_general("敌", speed=30, attack=1)]}],
    })
    battle = build_battle(config, seed=seed)
    collected = {
        "applied": _collect(battle, EventType.STATE_APPLIED),
        "dealt": _collect(battle, EventType.DAMAGE_DEALT),
        "removed": _collect(battle, EventType.STATE_REMOVED),
    }
    return battle, collected


def _first_applied_params(applied: list, state_id: str,
                          unit_id: str | None = None) -> dict:
    for event in applied:
        if (event.payload.get("state_id") == state_id
                and (unit_id is None or event.target_id == unit_id)):
            return event.payload.get("runtime_params") or {}
    raise AssertionError(f"未施加状态 {state_id}")


# ---------- G1/G2/G3：原生守卫 ----------


class NativeGuardV480Tests(unittest.TestCase):
    """原生写法遇到（审计确认的）静默差异写法时解析期报错；动作写法通过。"""

    @staticmethod
    def _skill(skill_type: str, **fields) -> dict:
        return {"id": "probe", "type": skill_type, "target": "SELF", **fields}

    def _assert_native_rejected_action_ok(self, entry: dict, *fragments: str,
                                          skill_type: str = "PASSIVE") -> None:
        with self.assertRaises(ConfigError) as caught:
            parse_skill_spec(self._skill(skill_type, apply_states=[entry]), "$.skill")
        for fragment in fragments:
            self.assertIn(fragment, str(caught.exception))
        # 同一个条目放进 actions 的 state 动作：通过
        _, act = _pair(entry, skill_type)
        parse_skill_spec(act, "$.skill")

    def test_g1_gang_yi_ming_ce_work_natively(self) -> None:
        # v4.81：刚毅 / 明策在简写里与 state 动作同一段代码——单次掷骰，
        # effect_chance 缩放族施加时冻结进参数，不再双重掷骰。
        for state_id in ("gang_yi", "ming_ce"):
            with self.subTest(state_id=state_id):
                parse_skill_spec(
                    self._skill("PASSIVE", apply_states=[
                        {"state_id": state_id, "effect_chance": 0.3, "duration": 4}
                    ]),
                    "$.skill",
                )

    def test_g2_rate_scaling_on_rateless_states_native_rejected(self) -> None:
        # spec.rate 不进运行参数的状态（刚毅/明策走 effect_chance、急救走
        # heal_coefficient、普通无幅度状态）——rate 族键两条路径都不生效。
        cases = [
            {"state_id": "first_aid", "heal_coefficient": 0.28,
             "recovery_model": "DAMAGE_RATIO", "effect_chance": 0.7,
             "rate_scaling": {"attribute": "DEFENSE", "a": 400, "b": 400, "c": 1},
             "duration": 2, "removable": True},
            {"state_id": "stun", "rate": 0.3,
             "rate_scaling": {"attribute": "INTELLIGENCE", "a": 0, "b": 150, "c": 1},
             "duration": 4},
            {"state_id": "gang_yi", "effect_chance": 0.3,
             "rate_cap": 0.5, "duration": 4},
        ]
        for entry in cases:
            with self.subTest(state_id=entry["state_id"]):
                # v4.81：共用解析层——原生写法与 state 动作一起报错
                with self.assertRaises(ConfigError) as native_caught:
                    parse_skill_spec(
                        self._skill("PASSIVE", apply_states=[entry]), "$.skill"
                    )
                self.assertIn("不生效", str(native_caught.exception))
                _, act = _pair(entry, "PASSIVE")
                with self.assertRaises(ConfigError):
                    parse_skill_spec(act, "$.skill")

    def test_g2_ratio_states_now_scale_natively(self) -> None:
        # v4.81 统一执行路径：spec.rate 缩放后映射进运行参数（警戒→
        # reduction_rate、倒戈/群攻→ratio、会心→bonus、奸雄→治疗比例），
        # 原生与动作两条写法都生效（v4.80 只有动作路径生效、原生报错）。
        scaling = {"attribute": "INTELLIGENCE", "a": 0, "b": 150, "c": 1}
        cases = [
            {"state_id": "weapon_lifesteal", "rate": 0.3,
             "rate_scaling": scaling, "duration": 4},
            {"state_id": "jian_xiong", "rate": 0.3,
             "rate_scaling": scaling, "duration": 4},
            {"state_id": "cleave", "rate": 0.3, "rate_cap": 0.25, "duration": 4},
            {"state_id": "critical", "rate": 0.1,
             "rate_scaling": scaling, "effect_chance": 0.3, "duration": 4},
        ]
        for entry in cases:
            with self.subTest(state_id=entry["state_id"]):
                parse_skill_spec(
                    self._skill("PASSIVE", apply_states=[entry]), "$.skill"
                )
                _, act = _pair(entry, "PASSIVE")
                parse_skill_spec(act, "$.skill")

    def test_g2_chain_link_rate_scaling_allowed_cap_floor_rejected(self) -> None:
        # chain_link 的 rate_scaling 走 ratio_factor 专用通道：原生放行；
        # rate_cap / rate_floor 两条路径都不读取 → 共用解析报错
        parse_skill_spec(
            self._skill("ACTIVE", apply_states=[{
                "state_id": "chain_link", "rate": 0.15,
                "rate_scaling": {"attribute": "INTELLIGENCE", "a": 176, "b": 276, "c": 1},
                "duration": 2,
            }]),
            "$.skill",
        )
        for key in ("rate_cap", "rate_floor"):
            entry = {"state_id": "chain_link", "rate": 0.15, "duration": 2, key: 0.3}
            with self.subTest(key=key):
                with self.assertRaises(ConfigError) as native_caught:
                    parse_skill_spec(self._skill("ACTIVE", apply_states=[entry]), "$.skill")
                self.assertIn("chain_link", str(native_caught.exception))
                _, act = _pair(entry, "ACTIVE")
                with self.assertRaises(ConfigError):
                    parse_skill_spec(act, "$.skill")

    def test_g2_arena_states_keep_native_rate_scaling(self) -> None:
        # 增减伤 / 发动率 / 破阵类仍走原生缩放（v4.77 行为不变）
        entries = [
            {"state_id": "arena_outgoing_up", "rate": 0.4,
             "rate_scaling": {"attribute": "ATTACK", "a": -246.5, "b": 70, "c": 1},
             "rate_cap": 0.9, "duration": 2},
            {"state_id": "arena_activation_up", "rate": 0.1,
             "rate_scaling": {"attribute": "INTELLIGENCE", "a": 156, "b": 350, "c": 1},
             "rate_cap": 0.15, "duration": 2},
            {"state_id": "damage_reduction_pierce", "rate": 0.2,
             "rate_scaling": {"attribute": "DEFENSE", "a": 0, "b": 300, "c": 1},
             "rate_cap": 0.5, "duration": 2},
            {"state_id": "defense_pierce_rate", "rate": 0.2,
             "rate_floor": 0.1, "duration": 2},
        ]
        for entry in entries:
            with self.subTest(state_id=entry["state_id"]):
                parse_skill_spec(
                    self._skill("COMMAND", apply_states=[entry]), "$.skill"
                )

    def test_g3_dot_legacy_scaling_native_rejected(self) -> None:
        # 持续伤害系数不再按属性缩放（2026-12-04 用户确认）：原生写法与
        # state 动作都报错（动作侧是 F3 的旧通道拒绝）
        scaling = {"attribute": "INTELLIGENCE", "a": 0, "b": 150, "c": 1}
        for key in ("scaling", "output_scaling"):
            entry = {"state_id": "burn", "continuous_damage_coefficient": 0.5,
                     "duration": 3, key: scaling}
            with self.subTest(key=key):
                with self.assertRaises(ConfigError) as native_caught:
                    parse_skill_spec(
                        self._skill("COMMAND", apply_states=[entry]), "$.skill"
                    )
                # v4.81：持续伤害条目写旧通道 → 共用解析层的退役报错
                self.assertIn("旧通道 scaling / output_scaling", str(native_caught.exception))
                _, act = _pair(entry, "COMMAND")
                with self.assertRaises(ConfigError) as action_caught:
                    parse_skill_spec(act, "$.skill")
                self.assertIn("旧通道 scaling / output_scaling", str(action_caught.exception))
        # 不带旧通道的持续伤害照常
        parse_skill_spec(
            self._skill("COMMAND", apply_states=[
                {"state_id": "flood", "continuous_damage_coefficient": 1.08,
                 "damage_type": "WEAPON", "duration": 2},
            ]),
            "$.skill",
        )

    def test_g4_uses_only_barrier_and_vigilance(self) -> None:
        # uses（次数）只有 抵御 / 警戒 读取（两条路径共用解析，都报错）
        for state_id in ("cleave", "stun", "first_strike"):
            entry = {"state_id": state_id, "uses": 2, "duration": 4}
            with self.subTest(state_id=state_id):
                with self.assertRaises(ConfigError) as native_caught:
                    parse_skill_spec(self._skill("PASSIVE", apply_states=[entry]), "$.skill")
                self.assertIn("uses", str(native_caught.exception))
                _, act = _pair(entry)
                with self.assertRaises(ConfigError):
                    parse_skill_spec(act, "$.skill")
        for state_id in ("barrier", "vigilance"):
            with self.subTest(state_id=state_id):
                entry = {"state_id": state_id, "uses": 2, "duration": 4}
                if state_id == "vigilance":
                    entry["rate"] = 0.2
                parse_skill_spec(self._skill("PASSIVE", apply_states=[entry]), "$.skill")
                _, act = _pair(entry)
                parse_skill_spec(act, "$.skill")
        # 次数必须是 ≥1 的整数
        with self.assertRaises(ConfigError):
            parse_skill_spec(
                self._skill("PASSIVE", apply_states=[
                    {"state_id": "barrier", "uses": 0, "duration": 4},
                ]),
                "$.skill",
            )

    def test_f3_state_action_rejects_legacy_scaling(self) -> None:
        # state 动作从不读取 scaling / output_scaling（v4.80 起报错）
        scaling = {"attribute": "INTELLIGENCE", "a": 0, "b": 150, "c": 1}
        for key in ("scaling", "output_scaling"):
            with self.subTest(key=key):
                action_skill = {
                    "id": "probe", "type": "PASSIVE", "target": "SELF",
                    "triggers": [{
                        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                        "actions": [{
                            "type": "state", "state_id": "arena_outgoing_up",
                            "rate": 0.3, "duration": 4, key: scaling,
                        }],
                    }],
                }
                with self.assertRaises(ConfigError) as caught:
                    parse_skill_spec(action_skill, "$.skill")
                self.assertIn(key, str(caught.exception))
                self.assertIn("rate_scaling", str(caught.exception))

    def test_real_native_entries_still_parse(self) -> None:
        # 连环计 / 辕门射戟 / 奇兵间道 / 枪舞如风：既有原生写法不受新守卫影响
        for skill_id in ("lian_huan_ji", "yuan_men_she_ji", "qi_bing_jian_dao",
                         "qiang_wu_ru_feng", "jin_nang_miao_ji", "xing_yun_bu_yu"):
            with self.subTest(skill_id=skill_id):
                parse_skill_spec(_entry(skill_id), f"$.{skill_id}")


# ---------- G2 表与参数类的一致性（防漂移） ----------


class RateParamTableTests(unittest.TestCase):
    """_RATE_PARAM_STATE_IDS 与“spec.rate 能否映射进运行参数”必须一致。"""

    # spec.rate 在各参数类上的落点（执行器缩放 spec.rate 后由 _state_params
    # 映射）：任一字段存在即视为可承载 rate_scaling / rate_cap / rate_floor。
    _CARRIER_FIELDS = (
        "rate", "reduction_rate", "ratio", "transfer_rate", "bonus",
    )
    # 构建参数时必需的伴随键（heal_transfer 需要转移目标）。
    _EXTRA_KEYS = {"heal_transfer": {"transfer_target": "SELF"}}

    def test_table_states_carry_scaled_rate(self) -> None:
        parse_config({
            "max_rounds": 1, "skill_library": {}, "special_states": _special_states(),
            "teams": [{"generals": [_general("甲")]}, {"generals": [_general("敌")]}],
        })  # 注册特殊状态定义
        for state_id in sorted(arena_config._RATE_PARAM_STATE_IDS):
            with self.subTest(state_id=state_id):
                entry = {
                    "state_id": state_id, "rate": 0.1,
                    **self._EXTRA_KEYS.get(state_id, {}),
                }
                params = _state_params(parse_state_spec(entry, "$.scan"), "scan")
                self.assertTrue(
                    any(hasattr(params, f) for f in self._CARRIER_FIELDS),
                    f"{state_id} 在 _RATE_PARAM_STATE_IDS 里但参数不承载 "
                    "spec.rate（rate / reduction_rate / ratio / transfer_rate "
                    "/ bonus 均缺失）",
                )

    def test_special_states_exempt_from_table(self) -> None:
        # 特殊状态由定义接收 rate（build_special_state_params），
        # 不进表也不受检查拦——定义自带 rate_scaling 合并键可用。
        parse_config({
            "max_rounds": 1, "skill_library": {}, "special_states": _special_states(),
            "teams": [{"generals": [_general("甲")]}, {"generals": [_general("敌")]}],
        })
        special_ids = set(_special_states())
        self.assertFalse(special_ids & set(arena_config._RATE_PARAM_STATE_IDS))
        # long_dan 定义自带 rate/rate_scaling/rate_cap——条目不写也放行。
        parse_state_spec({"state_id": "long_dan", "duration": 4}, "$.scan")


# ---------- F1/F2：动作侧缩放修复 ----------


class ActionRateCapTests(unittest.TestCase):
    """F1：state 动作只写 rate_cap（无缩放 / 加成 / 下限）也执行上限。"""

    def test_rate_cap_without_scaling_applies(self) -> None:
        skill = {
            "id": "probe", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{
                    "type": "state", "state_id": "arena_outgoing_up",
                    "rate": 0.5, "rate_cap": 0.3, "duration": 4,
                }],
            }],
        }
        battle, collected = _probe_battle(skill)
        battle.run()
        params = _first_applied_params(collected["applied"], "arena_outgoing_up")
        self.assertAlmostEqual(float(params["rate"]), 0.3, places=9,
                               msg="只写 rate_cap 时上限也应生效（修复前 0.5）")


class ChainLinkScalingTests(unittest.TestCase):
    """F2：动作路径施加 chain_link 时 rate_scaling 只进 ratio_factor（缩放一次）。

    引擎公式：反馈量 = 最终伤害 × ratio × ratio_factor。修复前动作路径把
    倍率同时乘进 ratio（通用缩放）和 ratio_factor → 双重放大。
    """

    ENTRY = {
        "state_id": "chain_link", "rate": 0.15, "duration": 2, "removable": True,
        "rate_scaling": {"attribute": "INTELLIGENCE", "a": 176, "b": 276, "c": 1},
        "heal_ratio": 0.05,
        "heal_ratio_scaling": {"attribute": "INTELLIGENCE", "a": 500, "b": 500, "c": 1},
    }
    INTELLIGENCE = 300
    FACTOR = (300 + 176) / 276   # ≈ 1.7246

    def _wounder(self) -> dict:
        return {
            "id": "wounder", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "actions": [{"type": "damage", "damage_type": "WEAPON",
                             "coefficient": 4.0,
                             "target": "SINGLE_DETERMINISTIC_ENEMY"}],
            }],
        }

    SELF_DISARM = {
        "id": "self_disarm", "type": "PASSIVE", "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [{"type": "state", "state_id": "disarm",
                         "target": "SELF", "duration": 99}],
        }],
    }

    def _linked_battle(self, skill: dict):
        # 甲 / 乙自缴械：场上对链上单位的伤害只剩 wounder 的 ROUND_START 一段，
        # 反馈基数唯一（普攻也会触发反馈，会污染比值断言）
        team_a = [
            _general("甲", speed=300, intelligence=self.INTELLIGENCE,
                     inherent_skill="probe", carried_skills=["self_disarm"]),
            _general("乙", "DEPUTY_1", speed=200, inherent_skill="wounder",
                     carried_skills=["self_disarm"]),
        ]
        team_b = [_general(f"敌{i}", position=pos, speed=30 - i, attack=1,
                           defense=150)
                  for i, pos in ((1, "COMMANDER"), (2, "DEPUTY_1"), (3, "DEPUTY_2"))]
        battle, collected = _probe_battle(
            skill, team_a=team_a, team_b=team_b, max_rounds=1,
            extra_skills={"wounder": self._wounder(),
                          "self_disarm": self.SELF_DISARM},
        )
        battle.run()
        return collected["dealt"]

    def test_action_path_scales_once(self) -> None:
        _, act = _pair(self.ENTRY, "PASSIVE", target="FIXED_ALL_ENEMIES")
        act["triggers"][0]["actions"][0]["target"] = "FIXED_ALL_ENEMIES"
        battle, collected = _probe_battle(
            act,
            team_a=[_general("甲", speed=300, intelligence=self.INTELLIGENCE,
                             inherent_skill="probe")],
        )
        battle.run()
        params = _first_applied_params(collected["applied"], "chain_link", "B1")
        ratio = params["ratio"]
        ratio_value = (ratio["numerator"] / ratio["denominator"]
                       if isinstance(ratio, dict) else float(ratio))
        self.assertAlmostEqual(ratio_value, 0.15, places=9,
                               msg="动作路径不得把倍率乘进 ratio（修复前 0.2587）")
        self.assertAlmostEqual(float(params["ratio_factor"]), self.FACTOR, places=9)

    def test_action_path_feedback_matches_native(self) -> None:
        # 反馈 / 触发 ≈ 0.15 × 1.7246 = 0.2587（修复前动作路径 ≈ 0.446）
        _, act = _pair(self.ENTRY, "PASSIVE", target="FIXED_ALL_ENEMIES")
        act["triggers"][0]["actions"][0]["target"] = "FIXED_ALL_ENEMIES"
        dealt = self._linked_battle(act)
        trigger = [e for e in dealt
                   if e.payload.get("source_skill_id") == "wounder"]
        feedback = [e for e in dealt if e.payload.get("sourceless")]
        self.assertTrue(trigger and feedback, "应有一次触发伤害与链反馈")
        base = trigger[0].payload.get("requested_damage")
        for event in feedback:
            ratio = event.payload.get("requested_damage") / base
            # 反馈事件自身的 requested_damage 已含 86%~96% 浮动
            # （0.2587 × [0.86, 1.0] ≈ [0.22, 0.26]）；双重缩放 bug ≈ 0.39~0.45
            self.assertGreater(
                ratio, 0.20,
                msg=f"反馈比例应为一个倍率（目标 {event.target_id}）",
            )
            self.assertLess(
                ratio, 0.30,
                msg=f"反馈比例不得是双重缩放（修复前 ≈0.39~0.45；目标 "
                f"{event.target_id}）",
            )

    def test_native_real_entry_unchanged(self) -> None:
        # 连环计（原生写法）：ratio 保持 0.15、rate_scaling 冻结进 ratio_factor
        skill = _entry("lian_huan_ji")
        skill["activation_chance"] = 1.0
        battle, collected = _probe_battle(
            skill, max_rounds=2, inherent="lian_huan_ji",
            team_a=[_general("甲", speed=300, intelligence=self.INTELLIGENCE,
                             inherent_skill="lian_huan_ji")],
        )
        battle.run()
        params = _first_applied_params(collected["applied"], "chain_link", "B1")
        ratio = params["ratio"]
        ratio_value = (ratio["numerator"] / ratio["denominator"]
                       if isinstance(ratio, dict) else float(ratio))
        self.assertAlmostEqual(ratio_value, 0.15, places=9)
        self.assertAlmostEqual(float(params["ratio_factor"]), self.FACTOR, places=9)


# ---------- F4：dispel / cleanse 的 target ----------


def _buff_giver() -> dict:
    """敌方每人自挂一个可驱散增益（主动来源，满足驱散的等级规则）。"""
    return {
        "id": "giver", "type": "ACTIVE", "activation_chance": 0.0,
        "target": "SELF",
        "triggers": [{
            "event": "BATTLE_START", "chance": 1.0,
            "actions": [{"type": "state", "state_id": "weapon_lifesteal",
                         "rate": 0.1, "duration": 99, "removable": True}],
        }],
    }


class DispelCleanseTargetTests(unittest.TestCase):
    """F4：dispel / cleanse 支持 target；缺省 SELF 行为不变。"""

    def _battle(self, probe_action: dict, *, extra_probe_trigger=None):
        probe = {
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SELF", "actions": [probe_action],
        }
        if extra_probe_trigger:
            probe["triggers"] = [extra_probe_trigger]
        team_a = [_general("甲", speed=300, inherent_skill="probe")]
        team_b = [
            _general("敌一", speed=30, attack=1, inherent_skill="giver"),
            _general("敌二", "DEPUTY_1", speed=20, attack=1, inherent_skill="giver"),
        ]
        battle, collected = _probe_battle(probe, team_a=team_a, team_b=team_b,
                                          extra_skills={"giver": _buff_giver()})
        battle.run()
        return collected["removed"]

    def test_dispel_with_target_hits_enemies(self) -> None:
        removed = self._battle({"type": "dispel", "target": "FIXED_ALL_ENEMIES",
                                "max": 2})
        cleared = [e.target_id for e in removed
                   if e.payload.get("state_id") == "weapon_lifesteal"]
        self.assertEqual(sorted(cleared), ["B1", "B2"],
                         "带 target 的 dispel 应作用于目标（修复前作用于自己）")

    def test_dispel_without_target_defaults_self(self) -> None:
        # 队友用 inherent 主动战法在战前给我军全体挂可驱散增益（ACTIVE 来源，
        # 满足驱散等级规则）；不写 target 的 dispel 只作用于自己
        team_giver = {
            "id": "team_giver", "type": "ACTIVE", "activation_chance": 0.0,
            "target": "FIXED_ALL_TEAM",
            "triggers": [{
                "event": "BATTLE_START", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "weapon_lifesteal",
                             "target": "FIXED_ALL_TEAM",
                             "rate": 0.1, "duration": 99, "removable": True}],
            }],
        }
        probe = {
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SELF", "actions": [{"type": "dispel", "max": 2}],
        }
        team_a = [
            _general("甲", speed=300, inherent_skill="probe"),
            _general("乙", "DEPUTY_1", speed=200, inherent_skill="team_giver"),
        ]
        team_b = [
            _general("敌一", speed=30, attack=1, inherent_skill="giver"),
            _general("敌二", "DEPUTY_1", speed=20, attack=1, inherent_skill="giver"),
        ]
        battle, collected = _probe_battle(
            probe, team_a=team_a, team_b=team_b,
            extra_skills={"giver": _buff_giver(), "team_giver": team_giver},
        )
        battle.run()
        cleared = sorted(
            e.target_id for e in collected["removed"]
            if e.payload.get("state_id") == "weapon_lifesteal"
        )
        self.assertEqual(cleared, ["A1"], "不写 target 的 dispel 仍作用于自己")

    def test_cleanse_with_target_hits_enemies(self) -> None:
        # 敌方每人自挂一个减益（受到伤害增加），带 target 的净化应移除
        debuff_giver = {
            "id": "debuff_giver", "type": "ACTIVE", "activation_chance": 0.0,
            "target": "SELF",
            "triggers": [{
                "event": "BATTLE_START", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "arena_incoming_up",
                             "rate": 0.05, "duration": 99, "removable": True}],
            }],
        }
        probe = {
            "id": "probe", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SELF",
            "actions": [{"type": "cleanse", "target": "FIXED_ALL_ENEMIES",
                         "max": 2}],
        }
        team_b = [
            _general("敌一", speed=30, attack=1, inherent_skill="debuff_giver"),
            _general("敌二", "DEPUTY_1", speed=20, attack=1, inherent_skill="debuff_giver"),
        ]
        battle, collected = _probe_battle(probe, team_b=team_b,
                                          extra_skills={"debuff_giver": debuff_giver})
        battle.run()
        removed = collected["removed"]
        cleared = sorted(
            e.target_id for e in removed
            if e.payload.get("state_id") == "arena_incoming_up"
        )
        self.assertEqual(cleared, ["B1", "B2"], "带 target 的 cleanse 应作用于目标")


# ---------- F5/D1：抵御次数与枪舞如风 ----------


class BarrierUsesTests(unittest.TestCase):
    """抵御读取 uses（此前只有警戒读取）；枪舞如风改 group 后 2-3 人各 2 次。"""

    def _twin_hit(self) -> dict:
        """敌方一回合连打三段小伤害（检验抵御次数：2 次抵御挡 2 段）。"""
        return {
            "id": "twin_hit", "type": "ACTIVE", "activation_chance": 1.0,
            "actions": [
                {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.3,
                 "target": "SINGLE_DETERMINISTIC_ENEMY"},
                {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.3,
                 "target": "SINGLE_DETERMINISTIC_ENEMY"},
                {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.3,
                 "target": "SINGLE_DETERMINISTIC_ENEMY"},
            ],
        }

    def test_barrier_params_carry_uses(self) -> None:
        skill = {
            "id": "probe", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "barrier",
                             "uses": 2, "duration": 4, "removable": True}],
            }],
        }
        battle, collected = _probe_battle(skill)
        battle.run()
        params = _first_applied_params(collected["applied"], "barrier")
        self.assertEqual(int(params.get("remaining_uses", 1)), 2,
                         "抵御的 uses 应写进运行参数（修复前恒 1）")

    def test_barrier_blocks_exactly_two_hits(self) -> None:
        skill = {
            "id": "probe", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "barrier",
                             "uses": 2, "duration": 99, "removable": True}],
            }],
        }
        team_a = [_general("甲", speed=300, inherent_skill="probe")]
        team_b = [_general("敌", speed=30, attack=300, inherent_skill="twin_hit")]
        battle, collected = _probe_battle(skill, team_a=team_a, team_b=team_b,
                                          extra_skills={"twin_hit": self._twin_hit()})
        battle.run()
        hits = [e for e in collected["dealt"]
                if e.actor_id == "B1"
                and e.payload.get("source_skill_id") == "twin_hit"]
        blocked = [e for e in hits if e.payload.get("barrier_zero")]
        real = [e for e in hits if not e.payload.get("barrier_zero")]
        self.assertEqual(len(blocked), 2, "2 次抵御应挡下前两段（修复前只挡 1 段）")
        self.assertEqual(len(real), 1, "第三段应命中")
        self.assertGreater(real[0].payload.get("damage", 0), 0)

    def test_qiang_wu_ru_feng_entry_shape(self) -> None:
        entry = _entry("qiang_wu_ru_feng")
        self.assertEqual(entry["type"], "ACTIVE")
        self.assertEqual(entry["target"], "SELF")
        self.assertEqual(len(entry.get("actions", [])), 1)
        group = entry["actions"][0]
        self.assertEqual(group["type"], "group")
        self.assertEqual(group["target"], "CHOOSE_N_RANDOM_TEAM")
        self.assertEqual(group["target_count"], [2, 3])
        state = group["actions"][0]
        self.assertEqual(state["state_id"], "barrier")
        self.assertEqual(state["uses"], 2)
        self.assertEqual(state["duration"], 2)
        self.assertNotIn("apply_states", entry,
                         "不应再走原生 apply_states（不执行 uses 与人数区间）")

    def test_qiang_wu_ru_feng_applies_two_uses_to_2_or_3_allies(self) -> None:
        skill = _entry("qiang_wu_ru_feng")
        skill["activation_chance"] = 1.0
        team_a = [
            _general("甲", speed=300, inherent_skill="qiang_wu_ru_feng"),
            _general("乙", "DEPUTY_1", speed=200),
            _general("丙", "DEPUTY_2", speed=150),
        ]
        team_b = [_general("敌", speed=30, attack=1)]
        battle, collected = _probe_battle(skill, team_a=team_a, team_b=team_b,
                                          inherent="qiang_wu_ru_feng")
        battle.run()
        holders = {}
        for event in collected["applied"]:
            if event.payload.get("state_id") == "barrier":
                uses = int(event.payload["runtime_params"].get("remaining_uses", 1))
                holders[event.target_id] = uses
        self.assertIn(len(holders), (2, 3), "应使 2-3 名我军获得抵御")
        self.assertTrue(
            all(uses == 2 for uses in holders.values()),
            f"每名持有者应获得 2 次抵御：{holders}",
        )


if __name__ == "__main__":
    unittest.main()

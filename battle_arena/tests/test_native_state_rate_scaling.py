# -*- coding:utf-8 -*-
"""状态幅度缩放（v4.77 引入；v4.81 起统一执行路径）。

v4.81 起简写条目（apply_states / effects / prepare_effects）在构建期翻译成
动作、由动作执行器结算，幅度缩放与 JSON 动作路径完全同一段代码：
`rate` × `rate_scaling` 因子（+ 来源加成）→ `rate_floor` / `rate_cap` →
夹 [0, 1]，施加时冻结；`chain_link` 的 `rate_scaling` 冻结为 `ratio_factor`。

v4.81 退役：状态条目的旧通道 `scaling` / `output_scaling`（解析期报错）。
幅度一律读 STATE_APPLIED / STATE_REFRESHED 的 `runtime_params.rate`
（同来源重复施加按 v4.62 规则刷新，发 STATE_REFRESHED）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType

SKILL_ID = "native_rate_probe"
STATE_IDS = ("arena_outgoing_up", "arena_incoming_down", "chain_link")


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 10000, "attack": 100,
        "defense": 100, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


def _run(skill, holder, *, max_rounds=2, carried=None, state_events=None):
    """持有者带被测战法跑一场，返回 ({state_id: [施加时冻结的 rate…]}, [ratio_factor…])。

    ``state_events``：额外按 STATE_APPLIED / STATE_REFRESHED 一起记录的状态
    dict（v4.81：同来源重复施加发刷新事件）。
    """
    general = dict(holder)
    if carried:
        general["carried_skills"] = list(carried)
    library = {SKILL_ID: skill} if skill is not None else {}
    if carried:
        library.update({item["id"]: item for item in carried})
    config = parse_config({
        "max_rounds": max_rounds, "seed": 5, "skill_library": library,
        "teams": [
            {"generals": [general]},
            {"generals": [_general("敌", attack=1, speed=10)]},
        ],
    })
    battle = build_battle(config, seed=5)
    rates: dict[str, list[float | None]] = {}
    factors: list[float] = []
    battle.context.event_bus.subscribe(
        EventType.STATE_APPLIED,
        lambda e: _record(e, rates, factors)
        if (e.payload or {}).get("state_id") in STATE_IDS else None,
    )
    collected: dict[str, list[float | None]] | None = None
    if state_events is not None:
        collected = {}
        for kind in (EventType.STATE_APPLIED, EventType.STATE_REFRESHED):

            def handler(event):
                payload = event.payload or {}
                if payload.get("state_id") in state_events:
                    params = payload.get("runtime_params") or {}
                    value = (params.get("rate") if isinstance(params, dict)
                             else getattr(params, "rate", None))
                    collected.setdefault(payload.get("state_id"), []).append(value)

            battle.context.event_bus.subscribe(kind, handler)
    battle.run()
    if collected is not None:
        state_events.update(collected)
    return rates, factors


def _record(event, rates, factors):
    payload = event.payload or {}
    params = payload.get("runtime_params") or {}
    rate = params.get("rate") if isinstance(params, dict) else getattr(params, "rate", None)
    rates.setdefault(payload.get("state_id"), []).append(rate)
    factor = params.get("ratio_factor") if isinstance(params, dict) else getattr(params, "ratio_factor", None)
    if factor is not None:
        factors.append(float(factor))


def _passive(state):
    return {"id": SKILL_ID, "name": "原生幅度探针", "type": "PASSIVE",
            "target": "SELF", "apply_states": [state]}


class NativeRateScalingTests(unittest.TestCase):
    def test_passive_apply_states_scales_rate_with_cap(self) -> None:
        # 因子 = 武力 / 300：武力 150 → 0.15；600 → 0.6 被封顶 0.45；1500 仍 0.45
        state = {
            "state_id": "arena_outgoing_up", "rate": 0.3,
            "rate_scaling": {"attribute": "ATTACK", "a": 0, "b": 300, "c": 1},
            "rate_cap": 0.45, "damage_type": "STRATEGY", "duration": 4,
            "removable": False,
        }
        for attack, expected in ((150, 0.15), (600, 0.45), (1500, 0.45)):
            with self.subTest(attack=attack):
                rates, _factors = _run(_passive(state), _general("甲", attack=attack, inherent_skill=SKILL_ID))
                self.assertEqual(len(rates["arena_outgoing_up"]), 1)
                self.assertAlmostEqual(rates["arena_outgoing_up"][0], expected, places=9)

    def test_active_effects_state_scales_per_cast(self) -> None:
        # effects 里的状态条目每次施放时按施法者当时的属性冻结：
        # 因子 = 智力 / 300 → 200 → 0.2 × 2/3、500 → 0.2 × 5/3、2000 → 封顶 0.5
        #（v4.81：第二回合的同来源重复施加按 v4.62 规则刷新——STATE_REFRESHED，
        #  幅度重新冻结，值相同；从事件历史里数施加 + 刷新。）
        active = {
            "id": "a_debuff", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "effects": [
                {"type": "state", "state_id": "arena_incoming_down", "rate": 0.2,
                 "rate_scaling": {"attribute": "INTELLIGENCE", "a": 0, "b": 300, "c": 1},
                 "rate_cap": 0.5, "expires_round": 2, "removable": True},
                {"type": "damage", "damage_type": "STRATEGY", "coefficient": 0.05},
            ],
        }
        for intelligence, expected in ((200, 0.2 * 200 / 300), (500, 0.2 * 500 / 300), (2000, 0.5)):
            with self.subTest(intelligence=intelligence):
                holder = _general("甲", intelligence=intelligence, speed=300)
                holder["carried_skills"] = [active]
                config = parse_config({
                    "max_rounds": 2, "seed": 5,
                    "skill_library": {active["id"]: active},
                    "teams": [
                        {"generals": [holder]},
                        {"generals": [_general("敌", attack=1, speed=10)]},
                    ],
                })
                battle = build_battle(config, seed=5)
                battle.run()
                applied = []
                for event in battle.context.event_bus.history:
                    if event.event_type.name not in ("STATE_APPLIED", "STATE_REFRESHED"):
                        continue
                    payload = event.payload or {}
                    if payload.get("state_id") != "arena_incoming_down":
                        continue
                    params = payload.get("runtime_params") or {}
                    applied.append(
                        params.get("rate") if isinstance(params, dict)
                        else getattr(params, "rate", None)
                    )
                self.assertGreaterEqual(
                    len(applied), 2, "两回合各结算一次（施加 / 同来源刷新）"
                )
                for value in applied:
                    self.assertAlmostEqual(value, expected, places=9)

    def test_legacy_scaling_channel_is_retired(self) -> None:
        # v4.81：状态条目的旧通道 scaling 退役——解析期报错并提示专用键
        from battle_arena.config import ConfigError

        legacy = {
            "state_id": "arena_outgoing_up", "rate": 0.3,
            "scaling": {"attribute": "INTELLIGENCE", "a": 1000, "b": 1000, "c": 1},
            "damage_type": "WEAPON", "duration": 99, "removable": False,
        }
        with self.assertRaisesRegex(ConfigError, "旧通道 scaling / output_scaling"):
            parse_config({
                "max_rounds": 2, "seed": 5,
                "skill_library": {SKILL_ID: _passive(legacy)},
                "teams": [
                    {"generals": [_general("甲", inherent_skill=SKILL_ID)]},
                    {"generals": [_general("敌", attack=1, speed=10)]},
                ],
            })

    def test_dedicated_key_wins_over_legacy(self) -> None:
        # v4.81：旧通道退役后不存在“两者都写”——scaling 出现即报错
        from battle_arena.config import ConfigError

        both = {
            "state_id": "arena_outgoing_up", "rate": 0.3,
            "rate_scaling": {"attribute": "ATTACK", "a": 0, "b": 100, "c": 1},
            "scaling": {"attribute": "INTELLIGENCE", "a": 1000, "b": 1000, "c": 1},
            "damage_type": "WEAPON", "duration": 99, "removable": False,
        }
        with self.assertRaisesRegex(ConfigError, "旧通道 scaling / output_scaling"):
            parse_config({
                "max_rounds": 2, "seed": 5,
                "skill_library": {SKILL_ID: _passive(both)},
                "teams": [
                    {"generals": [_general("甲", inherent_skill=SKILL_ID)]},
                    {"generals": [_general("敌", attack=1, speed=10)]},
                ],
            })

    def test_negative_factor_clamps_to_zero(self) -> None:
        # 倍率为负（武力低于阈值）→ 幅度夹到 0，状态照常施加、不崩溃
        # （removable 声明值 v4.81 起直接生效）
        state = {
            "state_id": "arena_outgoing_up", "rate": 0.4,
            "rate_scaling": {"attribute": "ATTACK", "a": -246.5, "b": 70, "c": 1},
            "rate_cap": 0.9, "damage_type": "WEAPON", "duration": 99,
        }
        rates, _factors = _run(_passive(state), _general("甲", attack=100, inherent_skill=SKILL_ID))
        self.assertEqual(rates["arena_outgoing_up"], [0.0])

    def test_chain_link_ratio_factor_unchanged(self) -> None:
        # chain_link 走专用分支：rate_scaling 冻结为 ratio_factor，参数里没有 rate 可缩放
        state = {
            "state_id": "chain_link", "rate": 0.15,
            "rate_scaling": {"attribute": "INTELLIGENCE", "a": 176, "b": 276, "c": 1},
        }
        rates, factors = _run(_passive(state), _general("甲", intelligence=276, inherent_skill=SKILL_ID))
        self.assertEqual(rates["chain_link"], [None])
        self.assertAlmostEqual(factors[0], 452 / 276, places=9)


if __name__ == "__main__":
    unittest.main()

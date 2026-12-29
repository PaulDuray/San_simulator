# -*- coding:utf-8 -*-
"""虚弱失手概率 block_probability（v5.39 P2 口径）。

- ``weakness`` 状态动作新增可选键 ``block_probability``（0-1，缺省 1.0）：
  持有者造成伤害时按该概率归零；掷骰在伤害管线虚弱分支
  （damage_system），逐次伤害独立掷。
- 未写该键：虚弱实例仍是 Stage11TimedFlagParams，恒归零、零随机消耗，
  行为与旧版完全一致（事件载荷类名 / asdict 也不变）。
- 概率 >= 1.0 恒归零（零随机消耗）、<= 0 恒不归零（零随机消耗），
  其余用 context.random.chance（战斗唯一随机源）。
- 多实例取第一个有效实例的概率（与恐惧 / 缴械口径一致，不叠乘）。
- 归零判定的伤害范围与旧版完全一致：普攻 / 战法伤害 / 持续伤害跳伤 /
  立即结算（有存活来源时）都经过该分支；无来源伤害（sourceless）不经过
  （沿用旧版 weakness_active 的判定范围，本次改动未扩大也未缩小）。
- 重施规则不变：控制类虚弱照旧刷新 / 合并，概率随最新一次施加刷新。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.report import render_report
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.stage11_state_params import (
    Stage11TimedFlagParams,
    WeaknessStateParams,
)
from sgs_v2.battle_core.state_instance import StateInstance


def _general(name, *, troops=10000, attack=100, defense=100,
             position="COMMANDER", speed=100, inherent=None):
    unit = {
        "name": name, "position": position, "troops": troops,
        "attack": attack, "defense": defense, "speed": speed,
        "intelligence": 100, "star": 3, "advancement": 0,
    }
    if inherent:
        unit["inherent_skill"] = inherent
    return unit


def _striker_skill(block_probability=None, *, skill_id="weak_cmd"):
    """持有者自带虚弱（可选概率）+ 每回合开始一段确定性战法伤害。"""

    state = {"state_id": "weakness", "duration": 99}
    if block_probability is not None:
        state["block_probability"] = block_probability
    return {
        "id": skill_id, "type": "COMMAND", "target": "SELF",
        "apply_states": [state],
        "triggers": [{
            "event": "ROUND_START", "chance": 1.0,
            "actions": [{
                "type": "damage", "target": "SINGLE_DETERMINISTIC_ENEMY",
                "damage_type": "WEAPON", "coefficient": 1.2,
            }],
        }],
    }


def _battle(block_probability=None, *, seed=5, max_rounds=4,
            troops=50000):
    config = {
        "max_rounds": max_rounds,
        "teams": [
            {"generals": [
                _general("甲", attack=300, speed=200,
                         inherent=_striker_skill(block_probability)),
            ]},
            {"generals": [_general("丙", troops=troops)]},
        ],
    }
    return build_battle(parse_config(config), seed=seed)


class _DamageRecorder:
    """按结算顺序记录甲（A1）对丙造成的每笔伤害是否被归零。"""

    def __init__(self, battle) -> None:
        self.zeroed: list[bool] = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT, self._on_dealt)
        self._battle = battle

    def _on_dealt(self, event) -> None:
        if event.actor_id != "A1" or event.target_id != "B1":
            return
        payload = dict(event.payload or {})
        self.zeroed.append(int(payload.get("damage") or 0) == 0)


def _weakness_instances(battle):
    return [
        inst for inst in battle.context.states.find()
        if inst.state_id == "weakness"
    ]


class WeaknessProbabilityConfigTests(unittest.TestCase):
    """解析与校验：只对 weakness 放行 block_probability，非法值报中文错误。"""

    @staticmethod
    def _config(state_extra, state_id="weakness"):
        action = {
            "type": "state", "state_id": state_id,
            "duration": 2, "target": "SELF",
        }
        action.update(state_extra)
        skill = {
            "id": "s1", "type": "COMMAND", "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "actions": [action],
            }],
        }
        return {
            "max_rounds": 2,
            "teams": [
                {"generals": [{
                    "name": "甲", "position": "COMMANDER", "troops": 100,
                    "attack": 100, "defense": 100, "speed": 100,
                    "intelligence": 100, "star": 3, "advancement": 0,
                    "inherent_skill": skill,
                }]},
                {"generals": [{
                    "name": "乙", "position": "COMMANDER", "troops": 100,
                    "attack": 100, "defense": 100, "speed": 90,
                    "intelligence": 100, "star": 3, "advancement": 0,
                }]},
            ],
        }

    def test_parses_probability_into_state_spec(self) -> None:
        parsed = parse_config(
            self._config({"block_probability": 0.3}))
        spec = parsed.teams[0].generals[0].skills[0].triggers[0].actions[0]
        self.assertEqual(spec.state_id, "weakness")
        self.assertEqual(spec.block_probability, 0.3)

    def test_key_absent_keeps_none(self) -> None:
        parsed = parse_config(self._config({}))
        spec = parsed.teams[0].generals[0].skills[0].triggers[0].actions[0]
        self.assertIsNone(spec.block_probability)

    def test_bounds_rejected_with_chinese_errors(self) -> None:
        for raw, fragment in (
            (-0.1, "不能小于"),
            (1.5, "不能大于"),
            ("0.3", "应为数值"),
            (True, "应为数值"),
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(ConfigError) as ctx:
                    parse_config(self._config({"block_probability": raw}))
                self.assertIn(fragment, str(ctx.exception))

    def test_other_states_still_rejected(self) -> None:
        for state_id in ("stun", "healing_ban", "first_strike"):
            with self.subTest(state_id=state_id):
                with self.assertRaises(ConfigError) as ctx:
                    parse_config(
                        self._config({"block_probability": 0.5},
                                     state_id=state_id))
                self.assertIn(
                    "只有 disarm / weakness 支持 block_probability",
                    str(ctx.exception),
                )


class WeaknessProbabilityBehaviorTests(unittest.TestCase):
    def test_default_zeroes_everything_and_keeps_legacy_params(self) -> None:
        battle = _battle(None, seed=5)
        recorder = _DamageRecorder(battle)
        battle.run()
        self.assertTrue(recorder.zeroed)
        self.assertTrue(all(recorder.zeroed), f"应全部归零：{recorder.zeroed}")
        # 未写键：参数类仍是旧版 Stage11TimedFlagParams（事件载荷 /
        # 序列化与改前逐字节一致的构造性证据）。
        for inst in _weakness_instances(battle):
            self.assertIs(type(inst.runtime_params), Stage11TimedFlagParams)

    def test_probability_one_zeroes_without_random_consumption(self) -> None:
        battle = _battle(1.0, seed=5)
        recorder = _DamageRecorder(battle)
        battle.run()
        self.assertTrue(all(recorder.zeroed), f"p=1 应全部归零：{recorder.zeroed}")
        for inst in _weakness_instances(battle):
            self.assertIs(type(inst.runtime_params), WeaknessStateParams)
            self.assertEqual(inst.runtime_params.block_probability, 1.0)
        # 与未写键同种子对比战报逐字节一致：p=1.0 不掷骰、不消耗随机流。
        battle_default = _battle(None, seed=5)
        battle_default.run()
        self.assertEqual(
            render_report(battle.context, battle.scheduler.records),
            render_report(battle_default.context,
                          battle_default.scheduler.records),
        )

    def test_probability_zero_never_zeroes(self) -> None:
        battle = _battle(0.0, seed=5)
        recorder = _DamageRecorder(battle)
        battle.run()
        self.assertTrue(recorder.zeroed)
        self.assertFalse(any(recorder.zeroed), f"p=0 应无归零：{recorder.zeroed}")

    def test_probability_030_fixed_seed_sequences(self) -> None:
        # 固定种子下列出逐笔命中 / 未命中序列（确定性断言，不做统计涨落）。
        # v5.40：原锚定 v5.39 序列（虚弱掷点在伤害计算末段、随机浮动之后），
        # 改为「虚弱判定时机 = 规避之后、抵御之前」（用户口径）——掷点位置
        # 前移到伤害计算之前，归零时不再消耗随机浮动掷点，固定种子下的
        # 命中/未命中序列随之变化（随机流位移为口径的直接结果）。
        expectations = {
            3: [True, False, False, True, False, True, True, False],
            5: [False, False, True, False, True, True, False, False],
            11: [False, False, False, True, False, False, False, False],
        }
        for seed, expected in expectations.items():
            with self.subTest(seed=seed):
                battle = _battle(0.3, seed=seed)
                recorder = _DamageRecorder(battle)
                battle.run()
                self.assertEqual(recorder.zeroed, expected)

    def test_probability_030_multi_seed_ratio(self) -> None:
        total = hits = 0
        for seed in range(1, 25):
            battle = _battle(0.3, seed=seed, max_rounds=3)
            recorder = _DamageRecorder(battle)
            battle.run()
            total += len(recorder.zeroed)
            hits += sum(1 for item in recorder.zeroed if item)
        self.assertGreater(total, 40)
        ratio = hits / total
        # 多种子聚合：0.3 的命中率应明显偏离 0 / 1 且落在合理区间。
        self.assertGreater(ratio, 0.1, f"命中率过低：{ratio}")
        self.assertLess(ratio, 0.6, f"命中率过高：{ratio}")

    @staticmethod
    def _reapply_config(first_extra, second_extra):
        first = {
            "id": "weak_a", "type": "COMMAND", "target": "SELF",
            "apply_states": [{
                "state_id": "weakness", "duration": 99, **first_extra,
            }],
        }
        second = {
            "id": "weak_b", "type": "COMMAND", "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "conditions": {"min_round": 2, "max_round": 2},
                "actions": [{
                    "type": "state", "state_id": "weakness",
                    "duration": 99, "target": "SELF", **second_extra,
                }],
            }],
        }
        return {
            "max_rounds": 3,
            "teams": [
                {"generals": [
                    _general("甲", attack=300, speed=200, inherent=first),
                    _general("甲副", position="DEPUTY_1", speed=300,
                             inherent=second),
                ]},
                {"generals": [_general("丙", troops=50000)]},
            ],
        }

    def test_reapplication_rules_unchanged(self) -> None:
        # 重施规则不变：两次施加（第一次带 p=0、第二次无键）与全无键的
        # 对照局相比，虚弱施加 / 刷新事件次数一致、终局单实例；带键局
        # 的实例参数随最新一次施加刷新回旧版类（第二次未写键）。
        def run(first_extra, second_extra, seed=5):
            battle = build_battle(parse_config(
                self._reapply_config(first_extra, second_extra)), seed=seed)
            applied_rounds: list[int] = []

            def on_applied(event) -> None:
                payload = dict(event.payload or {})
                if payload.get("state_id") == "weakness":
                    applied_rounds.append(battle.context.current_round)

            battle.context.event_bus.subscribe(
                EventType.STATE_APPLIED, on_applied)
            battle.run()
            final = _weakness_instances(battle)
            return battle, applied_rounds, final

        battle_keyed, rounds_keyed, final_keyed = run(
            {"block_probability": 0.0}, {})
        battle_plain, rounds_plain, final_plain = run({}, {})

        self.assertEqual(rounds_keyed, rounds_plain)
        self.assertEqual(len(final_keyed), len(final_plain))
        if final_keyed:
            # 第二次施加（无键）刷新后：参数回到旧版类；对照局同样是
            # 旧版类。
            self.assertIs(
                type(final_keyed[0].runtime_params),
                Stage11TimedFlagParams,
            )
            self.assertIs(
                type(final_plain[0].runtime_params),
                Stage11TimedFlagParams,
            )

    def test_dot_and_settle_damage_stay_in_zero_scope(self) -> None:
        # 归零范围与旧版一致的经验证据：虚弱在 DOT 来源身上时，跳伤与
        # 立即结算（有存活来源）都归零（与改前 w2 对照场景同构）。
        flood_and_weak = {
            "id": "flood_cmd", "name": "水淹测试", "type": "COMMAND",
            "target": "FIXED_ALL_ENEMIES",
            "apply_states": [{
                "state_id": "flood", "duration": 3, "removable": True,
                "continuous_damage_coefficient": 1.08,
                "damage_type": "WEAPON",
            }],
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{
                    "type": "state", "state_id": "weakness",
                    "duration": 99, "target": "SELF",
                }],
            }],
        }
        settle = {
            "id": "settle_cmd", "type": "COMMAND", "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "conditions": {"min_round": 1, "max_round": 1},
                "actions": [{
                    "type": "settle_dot", "state_id": "flood",
                    "target": "FIXED_ALL_ENEMIES",
                }],
            }],
        }
        config = {
            "max_rounds": 3,
            "teams": [
                {"generals": [
                    _general("甲", attack=300, speed=300,
                             inherent=flood_and_weak),
                    _general("甲副", position="DEPUTY_1", speed=200,
                             inherent=settle),
                ]},
                {"generals": [_general("丙", troops=30000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        flood_damages: list[int] = []

        def on_dealt(event) -> None:
            payload = dict(event.payload or {})
            if payload.get("source_state_id") == "flood":
                flood_damages.append(int(payload.get("damage") or 0))

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
        battle.run()
        self.assertTrue(flood_damages)
        self.assertEqual(
            flood_damages, [0] * len(flood_damages),
            f"虚弱来源的水攻跳伤与立即结算都应归零：{flood_damages}",
        )


class WeaknessMultiInstanceTests(unittest.TestCase):
    """多实例取第一个有效实例（与恐惧 / 缴械一致），不叠乘。"""

    @staticmethod
    def _weakness_instance(instance_id, applied_round, params, owner="A1"):
        return StateInstance(
            instance_id=instance_id,
            state_id="weakness",
            owner_id=owner,
            source_id="B1",
            source_skill_id=None,
            applied_round=applied_round,
            applied_phase="UNIT_ACTION_START",
            runtime_params=params,
        )

    def _battle_with_instances(self, *instances):
        battle = _battle(None, seed=5, max_rounds=1)
        for inst in instances:
            battle.context.states.add(inst)
        return battle

    def test_first_effective_instance_wins(self) -> None:
        battle = self._battle_with_instances(
            self._weakness_instance(
                "w-early", 1, WeaknessStateParams(block_probability=0.0)),
            self._weakness_instance(
                "w-late", 2, WeaknessStateParams(block_probability=1.0)),
        )
        runtime = battle.systems.stage11_state_runtime
        self.assertFalse(
            runtime.weakness_blocks(battle.context, "A1"),
            "首实例（早施加，p=0）生效：不归零",
        )

    def test_legacy_params_instance_always_blocks(self) -> None:
        battle = self._battle_with_instances(
            self._weakness_instance("w-a", 1, Stage11TimedFlagParams()),
            self._weakness_instance(
                "w-b", 2, WeaknessStateParams(block_probability=0.0)),
        )
        runtime = battle.systems.stage11_state_runtime
        self.assertTrue(
            runtime.weakness_blocks(battle.context, "A1"),
            "首实例是旧版参数（无概率字段）：恒归零（逐字节兼容）",
        )

    def test_suppressed_instance_skipped(self) -> None:
        from dataclasses import replace as _replace

        battle = self._battle_with_instances(
            self._weakness_instance(
                "w-sup", 1,
                _replace(WeaknessStateParams(block_probability=1.0),
                         is_suppressed=True),
            ),
            self._weakness_instance(
                "w-act", 2, WeaknessStateParams(block_probability=0.0)),
        )
        runtime = battle.systems.stage11_state_runtime
        self.assertFalse(
            runtime.weakness_blocks(battle.context, "A1"),
            "跳过被压制的 p=1 实例，取首个有效实例 p=0：不归零",
        )

    def test_rolling_consumes_exactly_one_random_draw(self) -> None:
        battle = self._battle_with_instances(
            self._weakness_instance(
                "w-p", 1, WeaknessStateParams(block_probability=0.5)),
        )
        context = battle.context
        runtime = battle.systems.stage11_state_runtime
        draws: list[float] = []
        original = context.random.random

        def counting_random() -> float:
            value = original()
            draws.append(value)
            return value

        context.random.random = counting_random
        self.assertIn(runtime.weakness_blocks(context, "A1"), (True, False))
        self.assertEqual(len(draws), 1, "0 < p < 1 时恰好掷一次")

    def test_no_instances_zero_random_consumption(self) -> None:
        battle = self._battle_with_instances()
        context = battle.context
        runtime = battle.systems.stage11_state_runtime
        draws: list[float] = []
        original = context.random.random

        def counting_random() -> float:
            value = original()
            draws.append(value)
            return value

        context.random.random = counting_random
        self.assertFalse(runtime.weakness_blocks(context, "A1"))
        self.assertFalse(runtime.weakness_blocks(context, "B1"))
        self.assertEqual(draws, [], "无虚弱实例时不掷任何骰")


if __name__ == "__main__":
    unittest.main()

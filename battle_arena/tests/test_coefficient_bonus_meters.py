# -*- coding:utf-8 -*-
"""coefficient_bonus 扩展（v4.70，2026-11-30 用户口径）。

- 即时量 ``troops_lost``：当前已损失兵力（兵力上限 − 当前兵力），不记账、
  不走进度账本、不能 consume；UNIT = 该单位、TEAM = 队伍之和（含已阵亡）；
- 口径 ``scope: "TARGET"``：仅治疗动作可用，读**被治疗者**的量、逐目标计算
  （文昭济民“治疗率受已损失兵力影响”）；
- 治疗动作支持 ``coefficient_bonus``：治疗率 = heal_coefficient + min(cap,
  per_unit × 进度)，治疗公式本身不变；
- consume 修正：账本推进到**触发前读数**（此前误传本次进度，第二次消费起
  进度被多算）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import (
    CoefficientBonusSpec,
    ConfigError,
    DamageSpec,
    RecoverySpec,
    parse_config,
)
from battle_arena import meters
from battle_arena.scaling import unit_attribute_value
from sgs_v2.battle_core.events import EventType

TROOPS = 10000


def _general(name, position="COMMANDER", *, skills=(), speed=100, attack=100):
    return {
        "name": name, "position": position, "troops": TROOPS, "attack": attack,
        "defense": 100, "speed": speed, "intelligence": 100,
        "carried_skills": list(skills),
    }


def _battle(team_a, team_b, library=None, *, max_rounds=1, seed=1):
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed, "skill_library": library or {},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _unit(battle, unit_id):
    return battle.context.get_unit(unit_id)


def _nominal(battle, actor, rate):
    return battle.systems.treatment_formula_system.calculate(
        rate=rate,
        source_troops=actor.troops,
        source_attribute=unit_attribute_value(battle.context, actor, "INTELLIGENCE"),
    ).nominal_recovery


def _hurt(battle, attacker, coefficient, target=None, target_mode="SINGLE_DETERMINISTIC_ENEMY"):
    battle.systems.action_executor.execute(
        [DamageSpec(damage_type="ATTRIBUTELESS", coefficient=coefficient,
                    target_mode=target_mode)],
        actor=attacker, source_skill_id="hurter",
        forced_targets=[target] if target is not None else None,
    )


def _heal(battle, actor, targets, spec):
    events = []
    battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, events.append)
    battle.systems.action_executor.execute(
        [spec], actor=actor, source_skill_id="healer", forced_targets=list(targets)
    )
    return [(e.target_id, (e.payload or {}).get("requested_recovery")) for e in events]


class TroopsLostMeterTests(unittest.TestCase):
    def test_unit_team_and_dead_readings(self) -> None:
        battle = _battle(
            [_general("甲", speed=300)],
            [_general("乙"), _general("丙", "DEPUTY_1"), _general("丁", "DEPUTY_2")],
        )
        jia = _unit(battle, "A1")
        yi, bing, ding = (_unit(battle, uid) for uid in ("B1", "B2", "B3"))
        read = lambda scope, unit: meters.reading(  # noqa: E731
            battle.context, "troops_lost", scope, unit.unit_id
        )
        self.assertEqual(read("UNIT", yi), 0.0, "满编时已损失为 0")
        _hurt(battle, jia, 0.6, target=yi)
        lost_yi = yi.max_troops - yi.troops
        self.assertGreater(lost_yi, 0)
        self.assertEqual(read("UNIT", yi), lost_yi)
        self.assertEqual(read("UNIT", bing), 0.0)
        self.assertEqual(read("TEAM", yi), lost_yi, "队伍合计")
        _hurt(battle, jia, 500.0, target=bing)    # 打死丙
        self.assertFalse(bing.is_alive)
        self.assertEqual(read("UNIT", bing), bing.max_troops, "阵亡按全额计")
        self.assertEqual(read("TEAM", ding), lost_yi + bing.max_troops)
        self.assertEqual(read("TEAM", jia), 0.0, "对方队伍互不影响")

    def test_live_meter_cannot_be_recorded_or_consumed(self) -> None:
        battle = _battle([_general("甲")], [_general("乙")])
        with self.assertRaises(ValueError):
            meters.record(battle.context, "troops_lost", "A1", 10.0)
        with self.assertRaises(ConfigError):
            parse_config({
                "max_rounds": 1,
                "teams": [{"generals": [_general("甲", skills=[{
                    "id": "bad", "name": "坏例", "type": "PASSIVE", "target": "SELF",
                    "triggers": [{"event": "ROUND_START", "chance": 1.0, "actions": [
                        {"type": "damage", "damage_type": "ATTRIBUTELESS", "coefficient": 0.1,
                         "coefficient_bonus": {"meter": "troops_lost", "per_unit": 0.001,
                                               "consume": True}}]}]}])]},
                 {"generals": [_general("乙")]}],
            })


class RecoveryCoefficientBonusTests(unittest.TestCase):
    def _spec(self, **bonus):
        return RecoverySpec(
            heal_coefficient=0.6, attribute="INTELLIGENCE", source_troops="CASTER",
            coefficient_bonus=CoefficientBonusSpec(**bonus),
        )

    def test_target_scope_reads_each_healed_unit(self) -> None:
        battle = _battle(
            [_general("甲", speed=300)],
            [_general("乙"), _general("丙", "DEPUTY_1")],
        )
        jia, yi, bing = (_unit(battle, uid) for uid in ("A1", "B1", "B2"))
        _hurt(battle, jia, 0.6, target=yi)                            # 乙掉兵
        spec = self._spec(meter="troops_lost", scope="TARGET", per_unit=0.0002)
        lost_yi = yi.max_troops - yi.troops
        # 期望值在治疗前计算（施法者甲的兵力回复项不随治疗目标变化）。
        expected_full = _nominal(battle, jia, 0.6)
        expected_hurt = _nominal(battle, jia, 0.6 + 0.0002 * lost_yi)
        results = dict(_heal(battle, jia, [yi, bing], spec))
        self.assertNotIn(bing.unit_id, results, "满编目标没有伤兵可回：无治疗事件")
        self.assertEqual(results[yi.unit_id], expected_hurt, "掉兵目标按其已损失兵力加成")
        self.assertGreater(expected_hurt, expected_full, "加成确实提高了治疗率")

    def test_cap_limits_bonus(self) -> None:
        battle = _battle([_general("甲", speed=300)], [_general("乙")])
        jia, yi = _unit(battle, "A1"), _unit(battle, "B1")
        _hurt(battle, jia, 2.0, target=yi)                            # 乙掉大量兵
        lost = yi.max_troops - yi.troops
        self.assertGreater(0.01 * lost, 1.2, "前置：未封顶时会超过 cap")
        spec = self._spec(meter="troops_lost", scope="TARGET", per_unit=0.01, cap=1.2)
        expected = _nominal(battle, jia, 0.6 + 1.2)
        self.assertLessEqual(expected, yi.wounded_troops, "前置：不超过伤兵池，不会被截断")
        (results,) = _heal(battle, jia, [yi], spec)
        self.assertEqual(results[1], expected, "加成封顶 +120%")

    def test_unit_scope_reads_caster(self) -> None:
        # UNIT 口径读施法者：施法者自己掉兵后自疗，治疗率按其已损失兵力加成。
        battle = _battle([_general("甲", speed=300)], [_general("乙", speed=300)])
        jia, yi = _unit(battle, "A1"), _unit(battle, "B1")
        _hurt(battle, yi, 0.6, target=jia)
        lost_jia = jia.max_troops - jia.troops
        self.assertGreater(lost_jia, 0)
        spec = self._spec(meter="troops_lost", scope="UNIT", per_unit=0.0002)
        # 自疗会改变自己的兵力回复项：期望值在治疗前计算。
        expected = _nominal(battle, jia, 0.6 + 0.0002 * lost_jia)
        (results,) = _heal(battle, jia, [jia], spec)
        self.assertEqual(results[1], expected)

    def test_ledger_meter_on_recovery_uses_progress_and_consume(self) -> None:
        # 账本量（heal_dealt，施法者口径）+ consume：第 1 次无进度；之后每次
        # 的进度 = 上一次实际治疗量（消费后账本推进到触发前读数）。
        battle = _battle([_general("甲", speed=300)], [_general("乙")])
        jia, yi = _unit(battle, "A1"), _unit(battle, "B1")
        _hurt(battle, jia, 3.0, target=yi)                            # 乙掉大量兵
        spec = self._spec(meter="heal_dealt", scope="UNIT", per_unit=0.001, consume=True)
        events = []
        battle.context.event_bus.subscribe(
            EventType.TROOPS_RECOVERED,
            lambda e: events.append(((e.payload or {}).get("requested_recovery"),
                                     (e.payload or {}).get("actual_recovery"))),
        )
        expected = []
        previous_actual = 0.0
        for _ in range(3):
            expected.append(_nominal(battle, jia, 0.6 + 0.001 * previous_actual))
            battle.systems.action_executor.execute(
                [spec], actor=jia, source_skill_id="healer", forced_targets=[yi]
            )
            previous_actual = events[-1][1]
        self.assertEqual(len(events), 3, "三次治疗都应落地")
        self.assertEqual([e[0] for e in events], expected,
                         "每次进度恰为上一次实际治疗量（第二次消费后账本不虚高）")

    def test_config_validation(self) -> None:
        def library(bonus, *, action="recovery", with_rate=True):
            heal = {"type": "recovery", "attribute": "INTELLIGENCE",
                    "heal_coefficient": 0.6, "coefficient_bonus": bonus}
            if not with_rate:
                heal = {"type": "recovery", "amount": 100, "coefficient_bonus": bonus}
            damage = {"type": "damage", "damage_type": "ATTRIBUTELESS",
                      "coefficient": 0.1, "coefficient_bonus": bonus}
            return {"probe": {
                "id": "probe", "name": "探针", "type": "PASSIVE", "target": "SELF",
                "triggers": [{"event": "ROUND_START", "chance": 1.0,
                              "actions": [heal if action == "recovery" else damage]}],
            }}

        def parse(lib):
            return parse_config({
                "max_rounds": 1, "skill_library": lib,
                "teams": [{"generals": [_general("甲", skills=["probe"])]},
                          {"generals": [_general("乙")]}],
            })

        target = {"meter": "troops_lost", "scope": "TARGET", "per_unit": 0.0002}
        parse(library(target))                                   # 治疗可用 TARGET
        with self.assertRaisesRegex(ConfigError, "TARGET 仅治疗动作可用"):
            parse(library(target, action="damage"))              # 伤害不可用
        with self.assertRaisesRegex(ConfigError, "heal_coefficient"):
            parse(library(target, with_rate=False))              # 固定量治疗无系数可加
        with self.assertRaisesRegex(ConfigError, "不能 consume"):
            parse(library({"meter": "troops_lost", "per_unit": 0.0002, "consume": True}))
        with self.assertRaisesRegex(ConfigError, "METER_NAMES|必须是"):
            parse(library({"meter": "not_a_meter", "per_unit": 0.0002}))


class ConsumeLedgerRegressionTests(unittest.TestCase):
    def test_damage_consume_advances_ledger_to_pre_trigger_reading(self) -> None:
        # v4.70 修正：consume 后账本 = 触发前读数。直接驱动执行器，三次触发
        # 完全可控：每次先给满血的甲一笔名义治疗（全部溢出，overflow += X），
        # 再发动带 consume 的伤害——每次进度都应恰为 X。旧实现把本次进度存进
        # 账本，第三次起进度虚高（X、X、2X）。
        battle = _battle([_general("甲", speed=300)], [_general("乙")])
        jia = _unit(battle, "A1")
        heal = RecoverySpec(heal_coefficient=5.0, attribute="INTELLIGENCE",
                            target_mode="SELF")
        damage = DamageSpec(
            damage_type="ATTRIBUTELESS", coefficient=0.01,
            target_mode="SINGLE_DETERMINISTIC_ENEMY",
            coefficient_bonus=CoefficientBonusSpec(
                meter="heal_overflow", per_unit=0.001, consume=True
            ),
        )
        coefficients = []
        readings = []      # 每次伤害触发前 heal_overflow 的累计读数（只增不减）
        bus = battle.context.event_bus
        bus.subscribe(EventType.DAMAGE_DEALT, lambda e: coefficients.append(
            float((e.payload or {}).get("coefficient", 0))
            if (e.payload or {}).get("source_skill_id") == "cb_probe" else None))
        executor = battle.systems.action_executor
        for _ in range(3):
            # 甲始终满编：名义治疗全部溢出，heal_overflow 每次增加同一个量。
            executor.execute([heal], actor=jia, source_skill_id="heal_probe")
            readings.append(meters.reading(
                battle.context, "heal_overflow", "UNIT", jia.unit_id
            ))
            executor.execute([damage], actor=jia, source_skill_id="cb_probe")
        per_trigger_coeff = [c for c in coefficients if c is not None]
        self.assertEqual(len(per_trigger_coeff), 3)
        step = readings[0]
        self.assertGreater(step, 0)
        self.assertEqual(readings, [step, 2 * step, 3 * step], "累计量每次增加同一量")
        for index, coefficient in enumerate(per_trigger_coeff, 1):
            self.assertAlmostEqual(
                coefficient - 0.01, 0.001 * step, places=6,
                msg=f"第 {index} 次触发的进度应恰为本轮新增溢出（旧实现第 3 次为 2 倍）",
            )

# -*- coding:utf-8 -*-
"""虎嗔重做（v4.79，2026-12-03/04 用户逐条口径）。

口径（每条原文片段对应至少一个 test）：
- "受到伤害时伤害率提高30%（可叠加）" = 新原语 damage_rate_taken_up：
  **与伤害率加减**（100% 兵刃两层变 160%，不是 100% × 1.6），再照常乘
  会心 / 增减伤，不进增减伤池            → test_ratio_* / test_multiplies_after_modifiers
- 不限伤害类型（描述原文"受到伤害时"；无属性伤害有伤害率，同样生效）
                                        → test_scales_all_damage_types
- "下一个行动开始时受到20%兵刃伤害（可叠加）…已经结算过伤害的虎嗔在后续
  行动不会再造成伤害" = 行动开始只结算未结算层（求和打一次）、打标记、
  不移除                                → test_settle_* / test_settled_layer_not_resettled
- 层数实时读（普通伤害）：已挂的层持续放大后续普通伤害、被移除 / 到期后
  不再放大（持续伤害自 v5.40 起只认施加时的层数，见
  test_dot_tick_scales_with_current_layers）
                                        → test_layers_read_live
- 持续到战斗结束（duration 99）         → test_layers_read_live（跨回合仍放大）
- 叠满三层全算（已结算的也计入）：60% + 90% = 150% 一次
                                        → test_full_stacks_settle_at_150
- 虎嗔自身的行动开始结算也被放大        → 所有 ratio 用例隐含（结算伤害按
  当时层数加成）
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType

HU_CHEN_STATES = {
    # 库内 special_states 段（含重做后的 hu_chen：settle_mode keep +
    # damage_rate_taken_up）——测特殊状态必须传库内定义。
    "hu_chen": {
        "name": "虎嗔", "side": "debuff",
        "trigger_phase": "on_action_start_states",
        "settle_mode": "keep",
        "effects": [
            {"kind": "action_start_damage", "damage_type": "WEAPON",
             "coefficient": 0.2},
            {"kind": "damage_rate_taken_up", "rate": 0.3},
        ],
    },
    # 对照组：只有行动开始结算、没有伤害率加成的同系数状态。
    "plain20": {
        "name": "纯结算20", "side": "debuff",
        "trigger_phase": "on_action_start_states",
        "effects": [
            {"kind": "action_start_damage", "damage_type": "WEAPON",
             "coefficient": 0.2},
        ],
    },
    "plain40": {
        "name": "纯结算40", "side": "debuff",
        "trigger_phase": "on_action_start_states",
        "effects": [
            {"kind": "action_start_damage", "damage_type": "WEAPON",
             "coefficient": 0.4},
        ],
    },
    "plain60": {
        "name": "纯结算60", "side": "debuff",
        "trigger_phase": "on_action_start_states",
        "effects": [
            {"kind": "action_start_damage", "damage_type": "WEAPON",
             "coefficient": 0.6},
        ],
    },
}


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 1000000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


def _applier_probe(state_id: str, layers: int) -> dict:
    """战前给随机敌人叠 layers 层指定状态的指挥探针（layers >= 1）。"""
    assert layers >= 1
    apply_state = {
        "type": "state", "state_id": state_id, "duration": 99,
        "stack_mode": "instance", "max_stacks": 3,
        "removable": True, "target": "SINGLE_RANDOM_ENEMY",
    }
    actions = (
        [{"type": "repeat", "min": layers, "max": layers,
          "actions": [apply_state]}]
        if layers > 1 else [dict(apply_state)]
    )
    return {
        "id": "applier_probe", "type": "COMMAND",
        "target": "SINGLE_RANDOM_ENEMY",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                      "actions": actions}],
    }


def _settle_battle(state_id: str, layers: int, *, max_rounds: int = 1,
                   seed: int = 5):
    """甲（速度 300）战前给敌1（速度 10）叠层 → 敌1 行动开始结算。

    返回 (settle 伤害列表, battle)。敌1 兵力极高不会被打死。
    """

    skills = {"applier_probe": _applier_probe(state_id, layers)}
    general = _general("甲", speed=300, inherent_skill="applier_probe")
    if layers == 0:
        skills, general = {}, _general("甲", speed=300)
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": skills,
        "special_states": dict(HU_CHEN_STATES),
        "teams": [
            {"generals": [general]},
            {"generals": [_general("敌1", speed=10)]},
        ],
    })
    battle = build_battle(config, seed=seed)
    settles: list = []
    battle.context.event_bus.subscribe(
        EventType.DAMAGE_DEALT,
        lambda e: settles.append(e)
        if e.payload.get("source_state_id") == state_id else None,
    )
    battle.run()
    return settles, battle


def _assert_ratio(testcase, numerator, denominator, expected, msg,
                  delta=0.02):
    """伤害比 ≈ 有效伤害率比。

    优先传 ``scaled_damage``（乘在普通增减伤之前的原始值，无随机浮动，
    比值精确）；传最终 ``damage`` 时（如跳伤）浮动 86%~96% 需放大容差。
    """

    ratio = numerator / denominator
    testcase.assertAlmostEqual(
        ratio, expected, delta=delta, msg=f"{msg}（实测比 {ratio:.3f}）")


class SettleKeepModeTests(unittest.TestCase):
    """行动开始结算：只结算未结算层、打标记、不移除；结算也被层数放大。"""

    def test_one_layer_settle_adds_own_rate(self) -> None:
        # 1 层：结算 20%，持有者同时有 1 层 → 有效 0.2 + 0.3 = 0.5，
        # 对照（无加成的 plain20，20%）比值 = 2.5。
        settles, _ = _settle_battle("hu_chen", 1)
        baseline, _ = _settle_battle("plain20", 1)
        self.assertEqual(len(settles), 1)
        self.assertEqual(len(baseline), 1)
        _assert_ratio(self, float(settles[0].payload["scaled_damage"]),
                      float(baseline[0].payload["scaled_damage"]), 2.5,
                      "1 层结算有效伤害率 (0.2+0.3)/0.2")

    def test_two_unsettled_layers_merge(self) -> None:
        # 两层都没结算过：求和打一次（payload 系数 0.4），有效 0.4 + 0.6 = 1.0，
        # 对照 plain20 × 2 层（请求同为 0.4、无加成）比值 = 2.5。
        settles, _ = _settle_battle("hu_chen", 2)
        baseline, _ = _settle_battle("plain20", 2)
        self.assertEqual(len(settles), 1, "两层未结算应合并打一次")
        self.assertAlmostEqual(
            float(settles[0].payload["coefficient"]), 0.4, delta=0.001)
        self.assertAlmostEqual(
            float(baseline[0].payload["coefficient"]), 0.4, delta=0.001,
            msg="对照组请求伤害率同为 0.4")
        _assert_ratio(self, float(settles[0].payload["scaled_damage"]),
                      float(baseline[0].payload["scaled_damage"]), 2.5,
                      "2 层合并结算有效伤害率 (0.4+0.6)/0.4")

    def test_settled_layer_not_resettled(self) -> None:
        # 探针只在自身行动开始（甲速度 300 先手）叠 1 层：每回合持有者行动
        # 开始只结算当回合新层（请求 0.2），keep 模式已结算层不重复结算。
        probe = dict(_applier_probe("hu_chen", 1))
        probe["triggers"] = [{
            "event": "ACTION_START_SKILLS", "chance": 1.0,
            "actions": [{
                "type": "state", "state_id": "hu_chen", "duration": 99,
                "stack_mode": "instance", "max_stacks": 3,
                "removable": True, "target": "SINGLE_RANDOM_ENEMY",
            }],
        }]
        config = parse_config({
            "max_rounds": 3, "seed": 5,
            "skill_library": {"applier_probe": probe},
            "special_states": dict(HU_CHEN_STATES),
            "teams": [
                {"generals": [_general("甲", speed=300, inherent_skill="applier_probe")]},
                {"generals": [_general("敌1", speed=10)]},
            ],
        })
        battle = build_battle(config, seed=5)
        settles: list = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda e: settles.append(e)
            if e.payload.get("source_state_id") == "hu_chen" else None,
        )
        battle.run()
        self.assertEqual(
            len(settles), 3,
            "每回合行动开始各结算一次（当回合新层），已结算层不重复")
        for settle in settles:
            self.assertAlmostEqual(
                float(settle.payload["coefficient"]), 0.2, delta=0.001,
                msg="每次只结算当回合新叠的 1 层（请求 0.2）")


class FullStackTests(unittest.TestCase):
    """叠满三层全算（已结算的也计入）：0.6 + 0.9 = 1.5 一次。"""

    def test_full_stacks_settle_at_150(self) -> None:
        # 同一回合内 3 次施加（无叠满触发器的持有者）：行动开始把 3 层全部
        # 求和（请求 0.6），持有者 3 层加成再 +0.9 → 有效 1.5；
        # 对照 plain20 × 3 层（请求同为 0.6、无加成）比值 = 1.5。
        settles, _ = _settle_battle("hu_chen", 3)
        baseline, _ = _settle_battle("plain20", 3)
        self.assertEqual(len(settles), 1, "三层全算合并打一次")
        self.assertAlmostEqual(
            float(settles[0].payload["coefficient"]), 0.6, delta=0.001)
        self.assertAlmostEqual(
            float(baseline[0].payload["coefficient"]), 0.6, delta=0.001,
            msg="对照组请求伤害率同为 0.6")
        _assert_ratio(self, float(settles[0].payload["scaled_damage"]),
                      float(baseline[0].payload["scaled_damage"]), 2.5,
                      "叠满有效伤害率 1.5 / 对照 0.6")


class RateUpScopeTests(unittest.TestCase):
    """伤害率加成的适用范围：类型、实时读层、乘区位置。"""

    @staticmethod
    def _hit_battle(state_id: str, layers: int, damage_spec: dict,
                    *, max_rounds: int = 1, seed: int = 5):
        """甲（速度 300）战前叠层，随后用 damage_spec 打敌1（速度 10）。

        返回 (命中伤害, battle)。敌1 兵力极高。
        """

        attacker = {
            "id": "hit_skill", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "actions": [dict(damage_spec,
                             target="SINGLE_DETERMINISTIC_ENEMY")],
        }
        skills = {"hit_skill": attacker}
        general = _general("甲", speed=300, carried_skills=["hit_skill"])
        if layers:
            skills["applier_probe"] = _applier_probe(state_id, layers)
            general["inherent_skill"] = "applier_probe"
        config = parse_config({
            "max_rounds": max_rounds, "seed": seed,
            "skill_library": skills,
            "special_states": dict(HU_CHEN_STATES),
            "teams": [
                {"generals": [general]},
                {"generals": [_general("敌1", speed=10)]},
            ],
        })
        battle = build_battle(config, seed=seed)
        hits: list = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda e: hits.append(e)
            if e.payload.get("source_skill_id") == "hit_skill" else None,
        )
        battle.run()
        return hits, battle

    def test_scales_all_damage_types(self) -> None:
        # 不限类型（用户口径：按描述原文"受到伤害时"；无属性伤害有伤害率）：
        # 2 层 → 兵刃 / 谋略 / 无属性命中伤害都 ×1.6。
        for label, spec in (
            ("兵刃", {"type": "damage", "damage_type": "WEAPON",
                      "coefficient": 1.0}),
            ("谋略", {"type": "damage", "damage_type": "STRATEGY",
                      "coefficient": 1.0}),
            ("无属性", {"type": "damage", "damage_type": "ATTRIBUTELESS",
                        "coefficient": 1.0}),
        ):
            with self.subTest(kind=label):
                hits, _ = self._hit_battle("hu_chen", 2, spec)
                baseline, _ = self._hit_battle("hu_chen", 0, spec)
                self.assertEqual(len(hits), 1)
                _assert_ratio(self, float(hits[0].payload["scaled_damage"]),
                              float(baseline[0].payload["scaled_damage"]),
                              1.6, f"{label}伤害 2 层加成")

    def test_layers_read_live(self) -> None:
        # 层数实时读（不烤入快照）：duration 99 的 1 层每回合都放大；
        # duration 1 的层在持有者第 2 次行动开始到期（实测：施加时持有者
        # 未行动 → 跨持有者 2 次行动）——第 3 回合甲的命中不再放大。
        spec = {"type": "damage", "damage_type": "STRATEGY",
                "coefficient": 1.0}
        long_hits, _ = self._hit_battle("hu_chen", 1, spec, max_rounds=3)
        self.assertEqual(len(long_hits), 3)
        for index in range(3):
            _assert_ratio(
                self, float(long_hits[index].payload["scaled_damage"]),
                float(long_hits[0].payload["scaled_damage"]), 1.0,
                f"duration 99 的层第 {index + 1} 回合仍在")
        # 到期对局：探针写 duration 1。
        attacker = {
            "id": "hit_skill", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "actions": [{"type": "damage", "damage_type": "STRATEGY",
                         "coefficient": 1.0,
                         "target": "SINGLE_DETERMINISTIC_ENEMY"}],
        }
        probe = {
            "id": "applier_probe", "type": "COMMAND",
            "target": "SINGLE_RANDOM_ENEMY",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                          "actions": [{
                              "type": "state", "state_id": "hu_chen",
                              "duration": 1, "stack_mode": "instance",
                              "max_stacks": 3, "removable": True,
                              "target": "SINGLE_RANDOM_ENEMY"}]}],
        }
        config = parse_config({
            "max_rounds": 3, "seed": 5,
            "skill_library": {"applier_probe": probe, "hit_skill": attacker},
            "special_states": dict(HU_CHEN_STATES),
            "teams": [
                {"generals": [
                    _general("甲", speed=300, inherent_skill="applier_probe",
                             carried_skills=["hit_skill"]),
                ]},
                {"generals": [_general("敌1", speed=10)]},
            ],
        })
        battle = build_battle(config, seed=5)
        hits: list = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda e: hits.append(e)
            if e.payload.get("source_skill_id") == "hit_skill" else None,
        )
        battle.run()
        self.assertEqual(len(hits), 3)
        # 第 1、2 回合仍在放大（×1.3，对照长持续对局同回合）；第 3 回合回落。
        _assert_ratio(self, float(hits[0].payload["scaled_damage"]),
                      float(long_hits[0].payload["scaled_damage"]), 1.0,
                      "两对局第 1 回合同为 1 层")
        _assert_ratio(self, float(hits[1].payload["scaled_damage"]),
                      float(long_hits[1].payload["scaled_damage"]), 1.0,
                      "第 2 回合到期层仍在（持有者第 2 次行动开始才到期）")
        _assert_ratio(self, float(hits[2].payload["scaled_damage"]),
                      float(hits[1].payload["scaled_damage"]), 1 / 1.3,
                      "层到期后第 3 回合不再放大")

    def test_dot_tick_scales_with_current_layers(self) -> None:
        # 持续伤害跳伤只受施加时层数影响（v5.40 冻结口径）：两层虎嗔由
        # PRE_BATTLE 探针在灼烧施加之前就挂在目标身上，冻结数值里已含
        # 虎嗔加成——本用例新旧口径结果相同。
        burn = {"state_id": "burn", "duration": 2, "removable": True,
                "continuous_damage_coefficient": 0.5}
        attacker = {
            "id": "hit_skill", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "actions": [
                {"type": "state", "state_id": "burn", "duration": 2,
                 "removable": True, "continuous_damage_coefficient": 0.5,
                 "target": "SINGLE_DETERMINISTIC_ENEMY"},
            ],
        }
        battles = {}
        for layers in (0, 2):
            skills = {"hit_skill": attacker}
            general = _general("甲", speed=300, carried_skills=["hit_skill"])
            if layers:
                skills["applier_probe"] = _applier_probe("hu_chen", layers)
                general["inherent_skill"] = "applier_probe"
            config = parse_config({
                "max_rounds": 2, "seed": 5,
                "skill_library": skills,
                "special_states": dict(HU_CHEN_STATES),
                "teams": [
                    {"generals": [general]},
                    {"generals": [_general("敌1", speed=10)]},
                ],
            })
            battle = build_battle(config, seed=5)
            ticks: list = []
            battle.context.event_bus.subscribe(
                EventType.DAMAGE_DEALT,
                lambda e: ticks.append(e)
                if e.payload.get("source_state_id") == "burn" else None,
            )
            battle.run()
            battles[layers] = ticks
        self.assertTrue(battles[0] and battles[2])
        # 跳伤伤害率 0.5 + 两层 0.6 = 1.1 → 比值 2.2（伤害率加法的直接
        # 体现；v5.40 冻结口径在灼烧施加时就把已挂的两层虎嗔算进冻结数值，
        # 两层早于施加、不涉及「施加后再叠层」场景，新旧口径一致）。
        # 浮动 86%~96% 容差 0.15。
        _assert_ratio(self, int(battles[2][0].payload["damage"]),
                      int(battles[0][0].payload["damage"]), 2.2,
                      "灼烧跳伤按当前 2 层放大（0.5+0.6）/0.5", delta=0.15)

    def test_multiplies_after_modifiers(self) -> None:
        # 加成在增减伤**之后**与伤害率相乘（不进增减伤池）：
        # 目标带"受到伤害增加 50%" + 2 层虎嗔 → 相对只带增伤 50% 的比值
        # = 1.6（若进了增减伤池会线性相加，比值只有 1.4）。
        # arena_incoming_up 用框架自带定义，不写进 special_states 段。
        attacker = {
            "id": "hit_skill", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "SINGLE_DETERMINISTIC_ENEMY",
            "actions": [{"type": "damage", "damage_type": "WEAPON",
                         "coefficient": 1.0,
                         "target": "SINGLE_DETERMINISTIC_ENEMY"}],
        }
        incoming_probe = {
            "id": "up_probe", "type": "COMMAND",
            "target": "SINGLE_RANDOM_ENEMY",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                          "actions": [{
                              "type": "state", "state_id": "arena_incoming_up",
                              "rate": 0.5, "duration": 99,
                              "target": "SINGLE_RANDOM_ENEMY"}]}],
        }

        def run(layers: int, with_up: bool):
            probes = {"hit_skill": attacker}
            general = _general("甲", speed=300, carried_skills=["hit_skill"])
            if with_up:
                probes["up_probe"] = incoming_probe
                general["inherent_skill"] = "up_probe"
            if layers:
                probes["applier_probe"] = _applier_probe("hu_chen", layers)
                general["carried_skills"] = ["hit_skill", "applier_probe"]
            config = parse_config({
                "max_rounds": 1, "seed": 5, "skill_library": probes,
                "special_states": dict(HU_CHEN_STATES),
                "teams": [{"generals": [general]},
                          {"generals": [_general("敌1", speed=10)]}],
            })
            battle = build_battle(config, seed=5)
            hits: list = []
            battle.context.event_bus.subscribe(
                EventType.DAMAGE_DEALT,
                lambda e: hits.append(e)
                if e.payload.get("source_skill_id") == "hit_skill" else None,
            )
            battle.run()
            # 用 scaled（乘在普通增减伤之前的原始值）：受伤增加 50% 在这一段
            # 体现，比值精确无浮动。
            return float(hits[0].payload["scaled_damage"])

        base = run(0, False)
        with_up = run(0, True)
        both = run(2, True)
        # 第一条被保底伤害（original 里的固定项）轻微稀释，放宽容差；
        # 第二条同一 original 内对比，精确。
        _assert_ratio(self, with_up, base, 1.5, "受伤增加 50% 照常",
                      delta=0.08)
        _assert_ratio(self, both, with_up, 1.6,
                      "虎嗔加成乘在增减伤之后（伤害率加法）")


class RealEntrySmokeTests(unittest.TestCase):
    """真实条目冒烟：将门虎女叠满一击的 payload 伤害率为 0.6（+90% 由管线加）。"""

    def test_full_stack_hit_requests_06(self) -> None:
        from tests.test_v478_native_guards import (
            JiangMenHuNiangTests,
        )

        case = JiangMenHuNiangTests("test_three_stacks_settle_stun_buff_and_clear")
        _battle, events = case._battle(_general("敌", speed=10, defense=300))
        settles = JiangMenHuNiangTests._settle_hits(events)
        self.assertEqual(len(settles), 1)
        self.assertAlmostEqual(
            float(settles[0].payload["coefficient"]), 0.6, delta=0.001,
            msg="叠满一击请求伤害率 0.6（持有者 3 层再加 90% → 实际 1.5）")


if __name__ == "__main__":
    unittest.main()

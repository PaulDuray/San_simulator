# -*- coding:utf-8 -*-
"""铁索连环反馈（本地口径）：固定基础伤害走完整管线 + 治疗施加者。

断言策略：战斗结束时状态会被清理，因此全部以事件流为准
（CHAIN_FEEDBACK / DAMAGE_DEALT / DAMAGE_RECEIVED / TROOPS_RECOVERED）。
浮动系数 86%~96% 随机，反馈最终伤害用区间断言；治疗比例智力因子
在庞统智力为 0 时恒为 1.0，治疗量用精确断言。
"""

from __future__ import annotations

import math
import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.web_data import run_web_battle
from sgs_v2.battle_core.events import EventType


def _chain_state_entry() -> dict:
    return {
        "state_id": "chain_link",
        "duration": 2,
        "removable": True,
        "rate": 0.15,
        "rate_scaling": {
            "attribute": "INTELLIGENCE", "a": 1853, "b": 1853, "c": 1,
        },
        "heal_ratio": 0.05,
        "heal_ratio_scaling": {
            "attribute": "INTELLIGENCE", "a": 1853, "b": 1853, "c": 1,
        },
    }


def _general(name, *, troops=10000, intelligence=0, position="COMMANDER",
             speed=100, skills=None, inherent=None):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": intelligence,
        "star": 3,
        "advancement": 0,
    }
    if skills:
        general["carried_skills"] = skills
    if inherent:
        general["inherent_skill"] = inherent
    return general


def _strike_skill(skill_id: str, *, coefficient: float) -> dict:
    return {
        "id": skill_id,
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SINGLE_LOWEST_TROOPS_ENEMY",
        "damages": [{"damage_type": "STRATEGY", "coefficient": coefficient}],
    }


def _battle(
    *,
    pang_troops=8000,
    pang_intelligence=0,
    pang_skills=None,
    max_rounds=1,
):
    config = {
        "max_rounds": max_rounds,
        "teams": [
            {
                "generals": [
                    _general(
                        "庞统",
                        troops=pang_troops,
                        intelligence=pang_intelligence,
                        skills=pang_skills,
                        inherent={
                            "id": "chain_command",
                            "type": "COMMAND",
                            "target": "FIXED_ALL_ENEMIES",
                            "apply_states": [_chain_state_entry()],
                        },
                    ),
                    _general(
                        "甲",
                        position="DEPUTY_1",
                        skills=[
                            _strike_skill("strike_a", coefficient=2.0)
                        ],
                    ),
                ]
            },
            {
                "generals": [
                    # 速度 300 先手：先把庞统血线压低，保证后续治疗不封顶。
                    _general(
                        "乙3",
                        speed=300,
                        skills=[
                            _strike_skill("strike_b", coefficient=3.0)
                        ],
                    ),
                    _general("乙1", position="DEPUTY_1", troops=5000),
                    _general("乙2", position="DEPUTY_2", troops=10000),
                ]
            },
        ],
    }
    return build_battle(parse_config(config), seed=11)


class _EventCollector:
    def __init__(self, battle) -> None:
        self.records: list[tuple[str, dict]] = []
        for event_type in (
            EventType.CHAIN_FEEDBACK,
            EventType.DAMAGE_DEALT,
            EventType.TROOPS_RECOVERED,
        ):
            battle.context.event_bus.subscribe(
                event_type,
                self._make_handler(event_type.value),
            )

    def _make_handler(self, name):
        def _handler(event) -> None:
            payload = dict(event.payload or {})
            # 事件的 target/actor 在事件顶层而非 payload，合并进来便于过滤。
            payload["event_target_id"] = event.target_id
            payload["event_actor_id"] = event.actor_id
            self.records.append((name, payload))

        return _handler

    def of(self, name: str) -> list[dict]:
        return [payload for event_name, payload in self.records if event_name == name]


def _holder_ids(battle) -> set[str]:
    """铁索持有者 = 链状态施加方的敌方全体（本测试中为乙队三人）。"""

    return {
        unit.unit_id
        for unit in battle.context.units.values()
        if unit.name in ("乙1", "乙2", "乙3")
    }


def _split_into_traversals(collector, holder_ids):
    """把事件流按"持有者受伤 → 其后紧跟的 2 条反馈"分段。

    反馈遍历在持有者伤害落地后同步执行（INLINE），事件顺序可靠；
    反馈伤害自身不再递归，因此不会出现在分段中间。
    """

    segments = []
    current = None
    for name, payload in collector.records:
        is_holder_hit = (
            name == "DAMAGE_DEALT"
            and payload.get("event_target_id") in holder_ids
            and payload.get("source_type") != "CHAIN_TRUE_FEEDBACK"
            and int(payload.get("requested_damage") or 0) > 0
        )
        if is_holder_hit:
            if current is not None:
                segments.append(current)
            current = {"trigger": payload, "feedbacks": []}
            continue
        if name == "CHAIN_FEEDBACK" and current is not None:
            current["feedbacks"].append(payload)
    if current is not None:
        segments.append(current)
    return segments


class ChainFeedbackTests(unittest.TestCase):
    def test_feedback_runs_full_pipeline_and_heals(self) -> None:
        # 庞统智力 0 → 比例智力因子恒 1.0；兵力 10000 → 保底 100。
        # 乙1 兵力 5000（最低）→ 甲的技能必中乙1。
        battle = _battle()
        collector = _EventCollector(battle)
        battle.run()

        holder_ids = _holder_ids(battle)
        segments = _split_into_traversals(collector, holder_ids)
        self.assertGreaterEqual(len(segments), 1)
        # 每个持有者受伤事件反馈给其余两名持有者；反馈不递归。
        # v4.79 无来源伤害：不再有保底伤害（施加者侧全部跳过），
        # 反馈区间 = ceil(base × 0.86) ~ ceil(base × 0.96)。
        for segment in segments:
            self.assertEqual(len(segment["feedbacks"]), 2)
            base = math.floor(float(segment["trigger"]["requested_damage"]) * 0.15)
            low = math.ceil(base * 0.86)
            high = math.ceil(base * 0.96)
            for feedback in segment["feedbacks"]:
                calculated = int(feedback["calculated_damage"])
                self.assertGreaterEqual(calculated, low)
                self.assertLessEqual(calculated, high)
            # 两名被反馈者 = 其余两名持有者（不含触发者）。
            targets = {p["event_target_id"] for p in segment["feedbacks"]}
            self.assertEqual(len(targets), 2)
            self.assertNotIn(segment["trigger"]["event_target_id"], targets)

        # 治疗 = ceil(Σ 该遍历反馈最终伤害 × 5%)（智力因子 1.0），每次遍历一次。
        heals = [
            int(payload["base_recovery"])
            for payload in collector.of("TROOPS_RECOVERED")
            if payload.get("source_skill_id") == "chain_command"
        ]
        expected_heals = [
            math.ceil(
                sum(int(p["calculated_damage"]) for p in segment["feedbacks"])
                * 0.05
            )
            for segment in segments
        ]
        self.assertEqual(len(heals), len(segments))
        self.assertEqual(sorted(heals), sorted(expected_heals))

    def test_dot_tick_triggers_feedback(self) -> None:
        burn_skill = {
            "id": "burn_command",
            "type": "COMMAND",
            "target": "FIXED_ALL_ENEMIES",
            "apply_states": [
                {
                    "state_id": "burn",
                    "duration": 2,
                    "removable": True,
                    "continuous_damage_coefficient": 0.8,
                }
            ],
        }
        battle = _battle(
            pang_intelligence=200,
            pang_skills=[burn_skill],
            max_rounds=2,
        )
        collector = _EventCollector(battle)
        holder_ids = _holder_ids(battle)
        battle.run()
        # DOT（灼烧）结算也是持有者受伤 → 反馈其余两名持有者（不递归）。
        segments = _split_into_traversals(collector, holder_ids)
        dot_segments = [
            segment
            for segment in segments
            if segment["trigger"].get("source_type") == "CONTINUOUS"
        ]
        self.assertGreater(len(dot_segments), 0)
        for segment in segments:
            self.assertEqual(len(segment["feedbacks"]), 2)


class ChainProviderTests(unittest.TestCase):
    def test_pang_tong_death_stops_feedback(self) -> None:
        # 庞统兵力 500（最低）→ 第 1 回合被乙0的技能击杀；
        # 之后攻击持有者不再反馈（provider 失效）。
        battle = _battle(pang_troops=500, max_rounds=3)
        collector = _EventCollector(battle)
        battle.run()
        self.assertEqual(len(collector.of("CHAIN_FEEDBACK")), 0)


class ChainSourcelessTests(unittest.TestCase):
    """v4.79：传递伤害改为无来源（2026-12-03/04 用户逐条口径）。

    - 反馈不可规避；抵御、目标侧增减伤照常；
    - 「造成伤害时」与「受到伤害时」触发器都不派发；
    - 累计量账本双方都不记；
    - 战报总结仍计入施加者的造成伤害与来源战法伤害；
    - 战报行文案逐字。
    """

    def _battle(self):
        """主动战法施加铁索（施加者死后状态仍在——soak 崩溃场景）。

        甲是主将（庞统阵亡不结束战斗）。回合顺序（速度）：
        庞统 400 施放铁索并普攻 → 乙3 300 一击打死庞统 → 甲 100 的
        技能打乙1 → 反馈给乙2/乙3（施加者已阵亡）。
        乙1 / 乙2 各带一个「受到伤害时给自己上标记状态」的被动探针。
        """

        chain_active = {
            "id": "chain_active", "name": "铁索主动", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "FIXED_ALL_ENEMIES",
            "apply_states": [{**_chain_state_entry(), "duration": 3}],
        }
        strike_low = {
            "id": "strike_low", "name": "低打", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "SINGLE_LOWEST_TROOPS_ENEMY",
            "damages": [{"damage_type": "STRATEGY", "coefficient": 20.0}],
        }
        strike_holder = {
            "id": "strike_holder", "name": "打持有者", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "SINGLE_LOWEST_TROOPS_ENEMY",
            "damages": [{"damage_type": "STRATEGY", "coefficient": 2.0}],
        }
        probe = {
            "id": "probe_on_received", "name": "受伤探针", "type": "PASSIVE",
            "triggers": [{
                "event": "DAMAGE_RECEIVED", "chance": 1.0,
                "conditions": {"subject_side": "SELF"},
                "actions": [{
                    "type": "state", "state_id": "weakness",
                    "duration": 2, "target": "SELF", "removable": True,
                }],
            }],
        }
        config = {
            "max_rounds": 1, "seed": 11,
            "teams": [
                {"generals": [
                    _general("甲", skills=[strike_holder]),
                    _general("庞统", position="DEPUTY_1", troops=3000,
                             speed=400, intelligence=0,
                             skills=[chain_active]),
                ]},
                {"generals": [
                    _general("乙3", speed=300, skills=[strike_low]),
                    _general("乙1", position="DEPUTY_1", troops=5000,
                             inherent=probe),
                    _general("乙2", position="DEPUTY_2", troops=6000,
                             inherent=probe),
                ]},
            ],
        }
        return build_battle(parse_config(config), seed=11)

    def test_feedback_continues_after_applier_death(self) -> None:
        battle = self._battle()
        collector = _EventCollector(battle)
        battle.run()
        pang = next(u for u in battle.context.units.values()
                    if u.name == "庞统")
        self.assertFalse(pang.is_alive, "乙3 一击应打死庞统（前置）")

        holder_ids = _holder_ids(battle)
        segments = _split_into_traversals(collector, holder_ids)
        # 庞统的普攻也会触发一段反馈（他阵亡前）；关键段 = 甲的技能打中
        # 乙1 之后的那段——施加者已阵亡仍照常反馈（此前在此崩溃）。
        post_death = [
            segment for segment in segments
            if segment["trigger"].get("source_skill_id") == "strike_holder"
        ]
        self.assertEqual(len(post_death), 1, "甲的技能应打中持有者一次")
        for segment in post_death:
            self.assertEqual(len(segment["feedbacks"]), 2,
                             "施加者阵亡后反馈照常")
            # 无保底、无施加者侧数值：区间 = ceil(base×0.86) ~ ceil(base×0.96)。
            base = math.floor(float(segment["trigger"]["requested_damage"]) * 0.15)
            low = math.ceil(base * 0.86)
            high = math.ceil(base * 0.96)
            for feedback in segment["feedbacks"]:
                calculated = int(feedback["calculated_damage"])
                self.assertGreaterEqual(calculated, low)
                self.assertLessEqual(calculated, high)

        # 无来源口径：反馈的 DAMAGE_DEALT 事件 actor 为空、payload 带标记。
        feedback_hits = [p for p in collector.of("DAMAGE_DEALT")
                         if p.get("source_type") == "CHAIN_TRUE_FEEDBACK"]
        self.assertTrue(feedback_hits)
        for hit in feedback_hits:
            self.assertIsNone(hit.get("event_actor_id"))
            self.assertTrue(hit.get("sourceless"))
            self.assertEqual(hit.get("credit_owner"), pang.unit_id)

        # 反馈治疗：施加者已阵亡 → 不治疗。
        self.assertEqual(
            [p for p in collector.of("TROOPS_RECOVERED")
             if p.get("source_skill_id") == "chain_active"],
            [],
        )

    def test_triggers_not_dispatched_and_report_line(self) -> None:
        battle = self._battle()
        collector = _EventCollector(battle)
        weakness_targets: list[str] = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: weakness_targets.append(e.target_id)
            if (e.payload or {}).get("state_id") == "weakness" else None,
        )
        battle.run()
        units = {u.name: u for u in battle.context.units.values()}
        yi1, yi2 = units["乙1"].unit_id, units["乙2"].unit_id

        # 「受到伤害时」触发器：乙1 被庞统普攻直接打中 → 探针生效（对照，
        # 证明触发器机制可用）；乙2 只收到传递伤害 → 探针不生效。
        self.assertIn(yi1, weakness_targets, "直接伤害照常派发受伤触发器（对照）")
        self.assertNotIn(yi2, weakness_targets,
                         "传递伤害不派发「受到伤害时」触发器")

        # 战报行（逐字文案，2026-12-04 用户给定）。
        from battle_arena.report import format_event
        texts = [
            format_event(event, battle.context)
            for event in battle.context.event_bus.history
            if event.event_type is EventType.DAMAGE_DEALT
            and (event.payload or {}).get("sourceless")
            and int((event.payload or {}).get("damage") or 0) > 0
        ]
        texts = [line for line in texts if line]
        self.assertTrue(texts, "传递伤害应有战报行")
        for text in texts:
            self.assertRegex(
                text,
                r"^由于【铁索连环】的效果， .+ 损失了\d+兵力$",
            )

    def test_stats_credit_and_meters_skip(self) -> None:
        battle = self._battle()
        collector = _EventCollector(battle)
        battle.run()
        from battle_arena.report import summarize

        stats = summarize(battle.context, [])
        pang = next(u for u in stats["units"].values()
                    if u["name"] == "庞统")
        feedback_damage = sum(
            int(p["damage"]) for p in collector.of("DAMAGE_DEALT")
            if p.get("source_type") == "CHAIN_TRUE_FEEDBACK"
        )
        # 战报总结：传递伤害计入来源战法（【铁索主动】挂在庞统名下）。
        self.assertGreater(feedback_damage, 0)
        entry = pang["skills"].get("chain_active")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["damage"], feedback_damage)

        # 累计量账本：传递伤害双方都不记。乙2 只收到传递伤害 → 无记账；
        # 乙1 被直接打中 → 有记账（证明账本机制可用）。
        meters = battle.context.metadata.get("arena_meters") or {}
        yi2 = next(u for u in stats["units"].values() if u["name"] == "乙2")
        yi1 = next(u for u in stats["units"].values() if u["name"] == "乙1")
        self.assertFalse((meters.get("damage_taken") or {}).get(yi2["unit_id"]))
        self.assertTrue((meters.get("damage_taken") or {}).get(yi1["unit_id"]))


class ChainSourcelessDefenseTests(unittest.TestCase):
    """目标侧照常：抵御挡下传递伤害。"""

    def test_barrier_blocks_sourceless_feedback(self) -> None:
        chain_active = {
            "id": "chain_active", "name": "铁索主动", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "FIXED_ALL_ENEMIES",
            "apply_states": [{**_chain_state_entry(), "duration": 3}],
        }
        strike_holder = {
            "id": "strike_holder", "name": "打持有者", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "SINGLE_LOWEST_TROOPS_ENEMY",
            "damages": [{"damage_type": "STRATEGY", "coefficient": 2.0}],
        }
        barrier_passive = {
            "id": "barrier_passive", "name": "抵御探针", "type": "PASSIVE",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{
                    "type": "state", "state_id": "barrier",
                    "duration": 3, "target": "SELF",
                }],
            }],
        }
        config = {
            "max_rounds": 1, "seed": 11,
            "teams": [
                {"generals": [
                    _general("庞统", troops=8000, speed=400,
                             skills=[chain_active]),
                    _general("甲", position="DEPUTY_1",
                             skills=[strike_holder]),
                ]},
                {"generals": [
                    _general("乙3", speed=300),
                    _general("乙1", position="DEPUTY_1", troops=5000),
                    _general("乙2", position="DEPUTY_2", troops=6000,
                             inherent=barrier_passive),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=11)
        collector = _EventCollector(battle)
        battle.run()
        yi2 = next(u.unit_id for u in battle.context.units.values()
                   if u.name == "乙2")
        # 乙2 带抵御：第一段反馈到乙2 的传递伤害被挡下（damage 0 +
        # barrier_zero），反馈事件本身照常产生；抵御是单次抵挡（消耗制），
        # 消耗后的后续反馈照常受伤。
        hits = [p for p in collector.of("DAMAGE_DEALT")
                if p.get("source_type") == "CHAIN_TRUE_FEEDBACK"
                and p.get("event_target_id") == yi2]
        self.assertTrue(hits, "乙2 应收到传递伤害")
        first = hits[0]
        self.assertEqual(int(first["damage"]), 0, "抵御应挡下第一段传递伤害")
        self.assertTrue(first.get("barrier_zero"))


class LianHuanJiIntegrationTests(unittest.TestCase):
    def test_lian_huan_ji_runs_with_chain_state(self) -> None:
        result = run_web_battle(
            {
                "seed": 7,
                "max_rounds": 8,
                "max_command_cost": 30,
                "teams": [
                    {
                        "generals": [
                            {"uid": "pang_tong", "troops": 8000},
                            {"uid": "liu_bei", "troops": 8000},
                            {"uid": "guan_yu", "troops": 8000},
                        ]
                    },
                    {
                        "generals": [
                            {"uid": "cao_cao", "troops": 8000},
                            {"uid": "si_ma_yi", "troops": 8000},
                            {"uid": "sp_zhou_yu", "troops": 8000},
                        ]
                    },
                ],
            }
        )
        self.assertTrue(result["ok"])


class ChainScalingKeyTests(unittest.TestCase):
    """v4.71：反馈/治疗比例各自用专用缩放键 rate_scaling / heal_ratio_scaling。"""

    def test_intelligence_factor_doubles_feedback_and_heal(self) -> None:
        # 智力 1853 → 因子 (1853+1853)/1853 = 2.0：反馈与治疗约翻倍。
        # 不逐事件对比（因子会改变最低兵力选人），比总量与逐条下限。
        battle_base = _battle(pang_intelligence=0)
        collector_base = _EventCollector(battle_base)
        battle_base.run()

        battle_double = _battle(pang_intelligence=1853)
        collector_double = _EventCollector(battle_double)
        battle_double.run()

        holders_double = _holder_ids(battle_double)
        segments_double = _split_into_traversals(collector_double, holders_double)
        self.assertGreaterEqual(len(segments_double), 1)

        fb_base = sorted(
            int(p["calculated_damage"]) for p in collector_base.of("CHAIN_FEEDBACK")
        )
        fb_double = sorted(
            int(p["calculated_damage"]) for p in collector_double.of("CHAIN_FEEDBACK")
        )
        self.assertTrue(fb_base)
        self.assertEqual(len(fb_base), len(fb_double), "遍历结构一致（同队伍与种子）")
        for low, high in zip(fb_base, fb_double):
            self.assertGreaterEqual(high, low, "逐条反馈不低于基准")
        self.assertGreater(sum(fb_double), sum(fb_base), "因子 2.0：反馈总量显著增大")

        base_heals = [
            int(p["base_recovery"]) for p in collector_base.of("TROOPS_RECOVERED")
            if p.get("source_skill_id") == "chain_command"
        ]
        double_heals = [
            int(p["base_recovery"]) for p in collector_double.of("TROOPS_RECOVERED")
            if p.get("source_skill_id") == "chain_command"
        ]
        self.assertTrue(base_heals)
        self.assertEqual(len(base_heals), len(double_heals))
        self.assertGreaterEqual(
            sum(double_heals), 2 * sum(base_heals) - len(base_heals),
            "ceil 舍入容差内治疗约翻倍",
        )

    def _config(self, entry):
        return {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general(
                    "庞统",
                    inherent={
                        "id": "chain_command", "type": "COMMAND",
                        "target": "FIXED_ALL_ENEMIES",
                        "apply_states": [entry],
                    },
                )]},
                {"generals": [_general("乙")]},
            ],
        }

    def test_legacy_keys_are_rejected_with_rename_hint(self) -> None:
        # v4.71：借用通道废弃——output_scaling / effect_chance_scaling 解析报错。
        for key in ("output_scaling", "effect_chance_scaling"):
            with self.subTest(key=key):
                entry = {
                    "state_id": "chain_link", "duration": 2, "removable": True,
                    "rate": 0.15, "heal_ratio": 0.05,
                    key: {"attribute": "INTELLIGENCE",
                          "a": 1853, "b": 1853, "c": 1},
                }
                with self.assertRaisesRegex(ConfigError, key):
                    build_battle(parse_config(self._config(entry)), seed=1)

    def test_heal_ratio_scaling_rejected_outside_chain_link(self) -> None:
        entry = {
            "state_id": "silence", "duration": 1, "removable": True,
            "heal_ratio_scaling": {"attribute": "INTELLIGENCE",
                                   "a": 1853, "b": 1853, "c": 1},
        }
        with self.assertRaisesRegex(ConfigError, "只有 chain_link"):
            build_battle(parse_config(self._config(entry)), seed=1)


if __name__ == "__main__":
    unittest.main()

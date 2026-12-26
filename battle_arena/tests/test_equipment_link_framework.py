# -*- coding:utf-8 -*-
"""v5.34 联动框架测试：source_skill_ids / echo_skill_damage / 同阵营筛选。

三个新机制（装备特技「天公 / 连营 / 天命」需要的框架件）：
- 触发条件 ``source_skill_ids``：事件主体本次发动 / 开始准备的战法 id
  在列表内才判定（与 ``source_skill_self`` 同一批事件、同一取值口径，
  两者可并存且按 AND 求值）；
- 动作 ``echo_skill_damage``：引用另一条战法 actions 树里第 damage_index
  个 damage 动作（深度优先、0 起），以它当时的数值再结算一次、目标按
  本动作的 target 重新选取；数值解析期从本场战法库取——原战法系数改了
  额外一击跟着变；原战法不在库 → 静默空转；在库但越界 → 中文报错；
- state 动作目标筛选 ``same_faction_as_owner``：只对与施加者同阵营的
  单位生效（含施加者自己）。

测试全部用内联战斗配置（替身战法），不依赖真实 data/skills.json 的
战法条目，也不依赖分批加载器；不读写用户数据。
"""

from __future__ import annotations

import re

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_RE_GAIN_LINE = re.compile(r"甲 获得【[^】]*】\n")

from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import ConfigError, parse_config, parse_skill_spec  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

# 替身「五雷轰顶」：主动、每次行动必发，repeat×2 组内 [谋略 1.36 伤害, 30% 震慑]。
SRC_SKILL_ID = "bl_wu_lei"
SRC_DEF = {
    "id": SRC_SKILL_ID,
    "name": "五雷替身",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "actions": [
        {
            "type": "repeat",
            "min": 2,
            "max": 2,
            "actions": [
                {
                    "type": "group",
                    "target": "SINGLE_RANDOM_ENEMY",
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "STRATEGY",
                            "coefficient": 1.36,
                            "target": "TRIGGER_TARGET",
                        },
                        {
                            "type": "state",
                            "state_id": "stun",
                            "duration": 1,
                            "chance": 0.3,
                            "target": "TRIGGER_TARGET",
                            "removable": True,
                        },
                    ],
                },
            ],
        },
    ],
}

# 双伤害段替身：第 0 段 = 兵刃 0.3（较小）、第 1 段 = 谋略 3.0（很大）。
TWO_SEGMENTS_DEF = {
    "id": "bl_two_segments",
    "name": "双段替身",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "actions": [
        {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.3},
        {"type": "damage", "damage_type": "STRATEGY", "coefficient": 3.0},
    ],
}

OBSERVER_DEF_TEMPLATE = {
    "id": "t_observe",
    "name": "观察特技",
    "type": "PASSIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "triggers": [
        {
            "event": "ACTIVE_SKILL_AFTER",
            "chance": 1.0,
            "conditions": {"source_skill_ids": [SRC_SKILL_ID]},
            "actions": [
                {
                    "type": "attribute",
                    "target": "SELF",
                    "attribute": "attack",
                    "mode": "flat",
                    "amount": 10,
                    "duration": 99,
                    "removable": False,
                }
            ],
        },
    ],
}


def _echo_def(*, skill_id, damage_index=0, chance=1.0, target="SINGLE_RANDOM_ENEMY"):
    return {
        "id": "t_echo",
        "name": "回声特技",
        "type": "PASSIVE",
        "activation_chance": 1.0,
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTIVE_SKILL_AFTER",
                "chance": chance,
                "conditions": {"source_skill_ids": [skill_id]},
                "actions": [
                    {
                        "type": "echo_skill_damage",
                        "skill_id": skill_id,
                        "damage_index": damage_index,
                        "target": target,
                    }
                ],
            },
        ],
    }


def _general(name, *, speed, skills=None, inherent=SRC_SKILL_ID, faction=None,
             position="COMMANDER", carried=None, troops=4000):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": 240,
        "defense": 200,
        "speed": speed,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "carried_skills": list(carried or []),
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["equipment_skills"] = list(skills)
    if faction is not None:
        general["faction"] = faction
    return general


def _config(*, skill_library, generals_a, generals_b=None, max_rounds=3):
    return {
        "battle_id": "echo-framework-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": generals_a},
            {
                "team_id": "B",
                "generals": generals_b or [_general("丁", speed=120)],
            },
        ],
    }


def _run(config, seed=4242):
    battle = build_battle(parse_config(config), seed=seed)
    battle.run()
    report = render_report(battle.context, battle.scheduler.records)
    return battle, report


def _unit(battle, unit_id):
    return battle.context.units[unit_id]


class SourceSkillIdsTests(unittest.TestCase):
    """source_skill_ids：命中 / 不命中 / 与 source_skill_self 并存（AND）。"""

    def _observer_config(self, conditions):
        definition = copy.deepcopy(OBSERVER_DEF_TEMPLATE)
        definition["triggers"][0]["conditions"] = conditions
        library = {
            SRC_SKILL_ID: copy.deepcopy(SRC_DEF),
            "t_observe": definition,
        }
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["t_observe"])],
            max_rounds=2,
        )

    def test_matching_skill_id_triggers(self) -> None:
        battle, report = _run(self._observer_config(
            {"source_skill_ids": [SRC_SKILL_ID]}
        ))
        self.assertIn("武力 +10", report)

    def test_non_matching_skill_id_does_not_trigger(self) -> None:
        battle, report = _run(self._observer_config(
            {"source_skill_ids": ["bl_other_skill"]}
        ))
        self.assertNotIn("武力 +10", report)

    def test_other_side_cast_visible_via_subject_side(self) -> None:
        # 对照：id 命中 + 显式放宽主体（subject_side ENEMY）时，别人发动
        # 同 id 战法也会触发——证明 id 过滤读的是「本次发动的战法」，
        # 缺省不触发只是因为主体缺省 SELF。
        _, report = _run(self._observer_config(
            {"subject_side": "ENEMY", "source_skill_ids": [SRC_SKILL_ID]}
        ))
        self.assertIn("武力 +10", report)

    def test_coexists_with_source_skill_self_as_and(self) -> None:
        # source_skill_self 要求「发动的是触发器所属战法本身」——装备特技
        # 自己永远不会被发动，所以两项并存时必然整体不成立（证明两个字段
        # 同时求值、按 AND 组合）。
        _, report = _run(self._observer_config(
            {
                "source_skill_self": True,
                "source_skill_ids": [SRC_SKILL_ID],
            }
        ))
        self.assertNotIn("武力 +10", report)

    def test_empty_list_means_no_judgment(self) -> None:
        # 列表为空 → 不判定（等价于没写该字段），发动即触发。
        _, report = _run(self._observer_config({"source_skill_ids": []}))
        self.assertIn("武力 +10", report)

    def test_parse_requires_string_array(self) -> None:
        spec = parse_skill_spec(
            "t_observe",
            "$.skill_library.t_observe",
            {"t_observe": OBSERVER_DEF_TEMPLATE},
        )
        self.assertEqual(
            spec.triggers[0].conditions.source_skill_ids, (SRC_SKILL_ID,)
        )
        for bad in (
            {"source_skill_ids": "bl_wu_lei"},
            {"source_skill_ids": [""], "skill_types": []},
            {"source_skill_ids": [1]},
        ):
            mapping = copy.deepcopy(OBSERVER_DEF_TEMPLATE)
            mapping["triggers"][0]["conditions"] = bad
            with self.assertRaises(ConfigError, msg=bad):
                parse_skill_spec(
                    "t_observe", "$.skill_library.t_observe", {"t_observe": mapping}
                )


class EchoSkillDamageTests(unittest.TestCase):
    """echo_skill_damage：取段、跟随原系数、缺库空转、越界中文报错。"""

    def _echo_config(self, *, src_def, echo_def, enemy_speed=120, max_rounds=2,
                     inherent=SRC_SKILL_ID):
        library = {
            SRC_SKILL_ID: src_def,
            "bl_two_segments": copy.deepcopy(TWO_SEGMENTS_DEF),
            "t_echo": echo_def,
        }
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["t_echo"], inherent=inherent)],
            generals_b=[_general("丁", speed=enemy_speed, inherent=None)],
            max_rounds=max_rounds,
        )

    def test_picks_requested_damage_segment(self) -> None:
        # 双段替身：index 0 = 兵刃 0.3（较小）、index 1 = 谋略 3.0（很大）。
        # 无回声 < 回声第 0 段 < 回声第 1 段造成的总损兵（兵力反向）。
        def enemy_troops(echo_def, *, with_echo=True):
            config = self._echo_config(
                src_def=copy.deepcopy(TWO_SEGMENTS_DEF),
                echo_def=echo_def,
                inherent="bl_two_segments",
            )
            if not with_echo:
                config["teams"][0]["generals"][0].pop("equipment_skills")
                config["skill_library"].pop("t_echo")
            battle, report = _run(config)
            return _unit(battle, "B1").troops, report

        baseline_troops, _ = enemy_troops(None, with_echo=False)
        index0_troops, _ = enemy_troops(_echo_def(
            skill_id="bl_two_segments", damage_index=0
        ))
        index1_troops, _ = enemy_troops(_echo_def(
            skill_id="bl_two_segments", damage_index=1
        ))
        self.assertGreater(baseline_troops, index0_troops)
        self.assertGreater(index0_troops, index1_troops)

    def test_follows_original_coefficient_change(self) -> None:
        # 原战法系数 1.36 → 2.0：额外一击的数值跟着变（敌方损兵变多），
        # 证明数值来自本场战法库的原定义，不是特技里抄的一份。
        def enemy_troops(coefficient):
            src_def = copy.deepcopy(SRC_DEF)
            group = src_def["actions"][0]["actions"][0]["actions"]
            group[0]["coefficient"] = coefficient
            config = self._echo_config(
                src_def=src_def,
                echo_def=_echo_def(skill_id=SRC_SKILL_ID),
            )
            battle, _ = _run(config)
            return _unit(battle, "B1").troops

        self.assertGreater(enemy_troops(1.36), enemy_troops(2.0))

    def test_report_shows_holder_trigger_and_original_attribution(self) -> None:
        config = self._echo_config(
            src_def=copy.deepcopy(SRC_DEF),
            echo_def=_echo_def(skill_id=SRC_SKILL_ID),
        )
        battle, report = _run(config)
        # 读者视角：一行说明是【回声特技】触发的额外一次；随后伤害行归因
        # 到原战法【五雷替身】。
        self.assertIn("甲的【回声特技】触发，额外施放一次【五雷替身】的伤害", report)
        self.assertIn("甲 的【五雷替身】对 丁 造成", report)

    def test_missing_source_skill_is_silent_noop(self) -> None:
        # 原战法不在本场战法库：动作静默空转——不报错、无说明行；
        # chance=1.0 不掷骰，输出与不挂特技的配置逐字节一致。
        echo_def = _echo_def(skill_id="bl_absent_skill")
        with_echo = self._echo_config(
            src_def=copy.deepcopy(SRC_DEF), echo_def=echo_def
        )
        without = self._echo_config(
            src_def=copy.deepcopy(SRC_DEF),
            echo_def=copy.deepcopy(echo_def),
        )
        without["teams"][0]["generals"][0].pop("equipment_skills")
        without["skill_library"].pop("t_echo")
        first = simulate(with_echo, seed=4242)
        second = simulate(without, seed=4242)
        # v5.35：挂载侧多一行「获得行」，echo 效果本身静默空转——剔除
        # 获得行后逐字节一致。
        first_text = _RE_GAIN_LINE.sub("", first.report_text)
        self.assertEqual(first_text, second.report_text)
        self.assertNotIn("触发，额外施放一次", first.report_text)

    def test_out_of_range_damage_index_fails_with_chinese_error(self) -> None:
        config = self._echo_config(
            src_def=copy.deepcopy(SRC_DEF),
            echo_def=_echo_def(skill_id=SRC_SKILL_ID, damage_index=5),
        )
        with self.assertRaises(ConfigError) as ctx:
            parse_config(config)
        message = str(ctx.exception)
        self.assertIn("damage_index", message)
        self.assertIn("damage 动作", message)

    def test_echo_requires_target(self) -> None:
        echo_def = _echo_def(skill_id=SRC_SKILL_ID)
        del echo_def["triggers"][0]["actions"][0]["target"]
        config = self._echo_config(
            src_def=copy.deepcopy(SRC_DEF), echo_def=echo_def
        )
        with self.assertRaises(ConfigError) as ctx:
            parse_config(config)
        self.assertIn("target", str(ctx.exception))

    def test_parse_resolves_from_library_once(self) -> None:
        spec = parse_skill_spec(
            "t_echo",
            "$.skill_library.t_echo",
            {
                SRC_SKILL_ID: copy.deepcopy(SRC_DEF),
                "t_echo": _echo_def(skill_id=SRC_SKILL_ID),
            },
        )
        action = spec.triggers[0].actions[0]
        self.assertEqual(action.skill_id, SRC_SKILL_ID)
        self.assertEqual(action.damage_index, 0)
        self.assertEqual(action.target_mode, "SINGLE_RANDOM_ENEMY")
        self.assertEqual(action.resolved_damage.damage_type, "STRATEGY")
        self.assertAlmostEqual(action.resolved_damage.coefficient, 1.36)
        # 引用段的目标被 echo 动作的声明替换。
        self.assertEqual(action.resolved_damage.target_mode, action.target_mode)


JUDGE_DEF_TEMPLATE = {
    "id": "t_judge",
    "name": "判定特技",
    "type": "PASSIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "triggers": [
        {
            "event": "ACTIVE_SKILL_AFTER",
            "chance": 1.0,
            "max_judgements": 1,
            "conditions": {"source_skill_ids": [SRC_SKILL_ID]},
            "actions": [
                {
                    "type": "attribute",
                    "target": "SELF",
                    "attribute": "attack",
                    "mode": "flat",
                    "amount": 10,
                    "duration": 99,
                    "removable": False,
                }
            ],
        },
    ],
}


class MaxJudgementsTests(unittest.TestCase):
    """max_judgements：条件满足后、掷概率前计数，无论成败都占用一次；
    用满后不再判定（与 max_fires 簿记并列，缺省不限）。

    观测走触发系统簿记（``_judgements`` / ``_fires``，与既有成功计数
    ``_fires`` 同构），不受属性状态刷新去重的影响。
    """

    def _run_counting(self, trigger_patches):
        definition = copy.deepcopy(JUDGE_DEF_TEMPLATE)
        trigger = definition["triggers"][0]
        trigger.update(trigger_patches)
        library = {SRC_SKILL_ID: copy.deepcopy(SRC_DEF), "t_judge": definition}
        battle, report = _run(_config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["t_judge"])],
            generals_b=[_general("丁", speed=120, inherent=None)],
            max_rounds=3,
        ))
        key = ("A1", "t_judge", 0)
        system = battle.systems.skill_trigger_system
        return report, system._judgements.get(key, 0), system._fires.get(key, 0)

    def test_one_judgement_locks_trigger(self) -> None:
        # 3 次发动都满足条件，但 max_judgements=1 → 只判第一次（成功 1 次，
        # 判定数 1）。战报可见属性只施加一次。
        report, judgements, fires = self._run_counting({})
        self.assertEqual(report.count("发动【五雷替身】"), 3)
        self.assertEqual(judgements, 1)
        self.assertEqual(fires, 1)
        self.assertEqual(report.count("武力 +10"), 1)

    def test_without_limit_every_cast_judges(self) -> None:
        report, judgements, fires = self._run_counting(
            {"max_judgements": None}
        )
        self.assertEqual(report.count("发动【五雷替身】"), 3)
        self.assertEqual(judgements, 0, "缺省不限 → 不记判定")
        self.assertEqual(fires, 3, "每次发动都触发")

    def test_failed_chance_still_consumes_judgement(self) -> None:
        # chance=0：0/1 不掷骰、必不走成功分支，但「判定」仍逐次占用——
        # 3 次发动、上限 2 → 第 3 次发动不再判定。
        report, judgements, fires = self._run_counting(
            {"chance": 0.0, "max_judgements": 2}
        )
        self.assertEqual(report.count("发动【五雷替身】"), 3)
        self.assertEqual(judgements, 2, "失败同样占用判定次数")
        self.assertEqual(fires, 0)

    def test_parse_requires_positive_int(self) -> None:
        mapping = copy.deepcopy(JUDGE_DEF_TEMPLATE)
        mapping["triggers"][0]["max_judgements"] = 0
        with self.assertRaises(ConfigError):
            parse_skill_spec(
                "t_judge", "$.skill_library.t_judge", {"t_judge": mapping}
            )
        spec = parse_skill_spec(
            "t_judge",
            "$.skill_library.t_judge",
            {"t_judge": JUDGE_DEF_TEMPLATE},
        )
        self.assertEqual(spec.triggers[0].max_judgements, 1)


# echo_skill_action 引用的替身原战法：repeat×2 下 conditional（灼烧段，
# 主将分支 override 系数 0.98）——与真实火烧连营同构。
LIAN_YING_SOURCE_DEF = {
    "id": "bl_huo_shao",
    "name": "火烧替身",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "actions": [
        {
            "type": "repeat",
            "min": 2,
            "max": 2,
            "actions": [
                {
                    "type": "conditional",
                    "iterate": "SELF",
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "burn",
                            "chance": 1,
                            "duration": 3,
                            "continuous_damage_coefficient": 0.82,
                            "target": "SINGLE_RANDOM_ENEMY",
                            "removable": True,
                        }
                    ],
                    "branches": [
                        {
                            "conditions": {"owner_position": "COMMANDER"},
                            "retarget": True,
                            "overrides": {
                                "1": {"continuous_damage_coefficient": 0.98}
                            },
                        },
                        {"retarget": True},
                    ],
                }
            ],
        }
    ],
}

ECHO_ACTION_DEF_TEMPLATE = {
    "id": "t_echo_action",
    "name": "回声段特技",
    "type": "PASSIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "triggers": [
        {
            "event": "ACTIVE_SKILL_AFTER",
            "chance": 1.0,
            "max_judgements": 1,
            "conditions": {"source_skill_ids": ["bl_huo_shao"]},
            "actions": [
                {
                    "type": "echo_skill_action",
                    "skill_id": "bl_huo_shao",
                    "path": [0, 0],
                    "expect_state_id": "burn",
                }
            ],
        },
    ],
}


class EchoSkillActionTests(unittest.TestCase):
    """echo_skill_action：按路径引用已解析子动作、原样重放、归因原战法；
    路径越界 / 穿过非容器 / expect 对不上 → 中文报错；缺库静默空转。"""

    def _config(self, echo_def=None, *, skill_id="bl_huo_shao"):
        definition = copy.deepcopy(ECHO_ACTION_DEF_TEMPLATE)
        if echo_def is not None:
            definition = echo_def
        definition["triggers"][0]["conditions"] = {
            "source_skill_ids": [skill_id]
        }
        definition["triggers"][0]["actions"][0]["skill_id"] = skill_id
        library = {
            "bl_huo_shao": copy.deepcopy(LIAN_YING_SOURCE_DEF),
            "t_echo_action": definition,
        }
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["t_echo_action"],
                                 inherent="bl_huo_shao")],
            generals_b=[_general("丁", speed=120, inherent=None)],
            max_rounds=3,
        )

    def _burn_events(self, battle):
        rows = []

        def on_state(event):
            if event.event_type.name in (
                "STATE_APPLIED", "STATE_REFRESHED"
            ) and event.payload.get("state_id") == "burn":
                rows.append(
                    (event.payload.get("owner_id"),
                     event.payload.get("source_skill_id"))
                )

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_state)
        battle.context.event_bus.subscribe(
            EventType.STATE_REFRESHED, on_state
        )
        return rows

    def test_replays_referenced_action_verbatim(self) -> None:
        battle = build_battle(parse_config(self._config()), seed=4242)
        rows = self._burn_events(battle)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        casts = report.count("发动【火烧替身】")
        echoes = report.count("甲的【回声段特技】触发，额外施放一次【火烧替身】的灼烧")
        self.assertEqual(casts, 3)
        self.assertEqual(echoes, 1, "max_judgements=1 → 整场只判一次")
        # 每次施放自身 2 段灼烧 + echo 1 段；echo 段归因原战法（来源 =
        # 火烧替身，而不是装备特技），目标 / 可净化随原定义。
        self.assertEqual(len(rows), casts * 2 + echoes)
        for owner_id, source_skill_id in rows:
            self.assertEqual(owner_id, "B1")
            self.assertEqual(source_skill_id, "bl_huo_shao")

    def test_missing_source_skill_is_silent_noop(self) -> None:
        # 引用的原战法不在本场库：echo 静默空转——无说明行；chance=1 不掷骰
        # → 输出与不挂特技的配置逐字节一致。
        with_echo = self._config(skill_id="bl_absent_skill")
        without = self._config(skill_id="bl_absent_skill")
        without["teams"][0]["generals"][0].pop("equipment_skills")
        without["skill_library"].pop("t_echo_action")
        first = simulate(with_echo, seed=4242)
        second = simulate(without, seed=4242)
        self.assertNotIn("触发，额外施放一次", first.report_text)
        # v5.35：挂载侧多一行「获得行」，echo 效果本身静默空转——剔除
        # 获得行后逐字节一致。
        first_text = _RE_GAIN_LINE.sub("", first.report_text)
        self.assertEqual(first_text, second.report_text)

    def test_out_of_range_path_fails_with_chinese_error(self) -> None:
        definition = copy.deepcopy(ECHO_ACTION_DEF_TEMPLATE)
        definition["triggers"][0]["actions"][0]["path"] = [0, 5]
        with self.assertRaises(ConfigError) as ctx:
            parse_config(self._config(echo_def=definition))
        self.assertIn("越界", str(ctx.exception))

    def test_path_into_non_container_fails_with_chinese_error(self) -> None:
        # [0, 0] 是 conditional（无 actions 元组），再往下寻址即报错。
        definition = copy.deepcopy(ECHO_ACTION_DEF_TEMPLATE)
        definition["triggers"][0]["actions"][0]["path"] = [0, 0, 0]
        with self.assertRaises(ConfigError) as ctx:
            parse_config(self._config(echo_def=definition))
        self.assertIn("越界", str(ctx.exception))

    def test_expect_state_id_mismatch_fails_with_chinese_error(self) -> None:
        definition = copy.deepcopy(ECHO_ACTION_DEF_TEMPLATE)
        definition["triggers"][0]["actions"][0]["expect_state_id"] = "poison"
        with self.assertRaises(ConfigError) as ctx:
            parse_config(self._config(echo_def=definition))
        self.assertIn("找不到预期的状态段 poison", str(ctx.exception))

    def test_parse_resolves_referenced_action(self) -> None:
        spec = parse_skill_spec(
            "t_echo_action",
            "$.skill_library.t_echo_action",
            {
                "bl_huo_shao": copy.deepcopy(LIAN_YING_SOURCE_DEF),
                "t_echo_action": copy.deepcopy(ECHO_ACTION_DEF_TEMPLATE),
            },
        )
        action = spec.triggers[0].actions[0]
        self.assertEqual(action.path, (0, 0))
        self.assertEqual(action.expect_state_id, "burn")
        # 解析到 repeat 下的 conditional（分支与目标逻辑随执行原样生效）。
        self.assertEqual(type(action.resolved_action).__name__,
                          "ConditionalActionSpec")


DAMAGE_OBSERVER_TEMPLATE = {
    "id": "t_damage_observe",
    "name": "伤害观察特技",
    "type": "PASSIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "triggers": [
        {
            "event": "DAMAGE_DEALT",
            "chance": 1.0,
            "conditions": {
                "subject_side": "SELF",
                "source_skill_ids": [SRC_SKILL_ID],
            },
            "actions": [
                {
                    "type": "attribute",
                    "target": "SELF",
                    "attribute": "attack",
                    "mode": "flat",
                    "amount": 10,
                    "duration": 99,
                    "removable": False,
                }
            ],
        },
    ],
}


class DamageEventRuntimeConditionsTests(unittest.TestCase):
    """伤害事件上的 runtime 条件：payload 来源战法 id + 事件主体反查
    runtime——skill_slot / source_skill_ids 在 DAMAGE_DEALT 上可判定。"""

    def _config(self, conditions, *, inherent=SRC_SKILL_ID, carried=None):
        definition = copy.deepcopy(DAMAGE_OBSERVER_TEMPLATE)
        definition["triggers"][0]["conditions"] = conditions
        library = {SRC_SKILL_ID: copy.deepcopy(SRC_DEF), "t_damage_observe": definition}
        general = _general("甲", speed=130, skills=["t_damage_observe"],
                           inherent=inherent, carried=carried)
        return _config(
            skill_library=library,
            generals_a=[general],
            generals_b=[_general("丁", speed=120, inherent=None)],
            max_rounds=2,
        )

    def test_source_skill_ids_match_damage_payload(self) -> None:
        _, report = _run(self._config(
            {"subject_side": "SELF", "source_skill_ids": [SRC_SKILL_ID]}
        ))
        self.assertIn("武力 +10", report)

    def test_source_skill_ids_miss_other_skill(self) -> None:
        _, report = _run(self._config(
            {"subject_side": "SELF", "source_skill_ids": ["bl_other_skill"]}
        ))
        self.assertNotIn("武力 +10", report)

    def test_skill_slot_matches_on_damage_events(self) -> None:
        _, report = _run(self._config(
            {"subject_side": "SELF", "skill_slot": "INHERENT"}
        ))
        self.assertIn("武力 +10", report)
        # 同一伤害战法挂在携带槽 → runtime 槽位 CARRIED → 不成立。
        _, report = _run(self._config(
            {"subject_side": "SELF", "skill_slot": "INHERENT"},
            inherent=None, carried=[SRC_SKILL_ID],
        ))
        self.assertNotIn("武力 +10", report)


RATIO_OBSERVER_TEMPLATE = {
    "id": "t_ratio",
    "name": "兵力观察特技",
    "type": "PASSIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "triggers": [
        {
            "event": "DAMAGE_RECEIVED",
            "chance": 1.0,
            "conditions": {
                "subject_side": "SELF",
                "actor_troops_ratio_below": 0.7,
            },
            "actions": [
                {
                    "type": "attribute",
                    "target": "SELF",
                    "attribute": "attack",
                    "mode": "flat",
                    "amount": 10,
                    "duration": 99,
                    "removable": False,
                }
            ],
        },
    ],
}


class ActorTroopsRatioBelowTests(unittest.TestCase):
    """触发器条件 ``actor_troops_ratio_below``：事件主体（受击 / 行动
    单位）兵力比例严格低于阈值才成立；无可判定主体的事件不成立；解析
    0 < x ≤ 1，越界 / 非法类型中文报错。与 conditional 分支条件同名
    同口径（共享实现 ``action_specs.actor_troops_ratio_below``）。
    本战斗（甲 2000 兵、双方只普攻，seed 4242 实测）：甲行动开始比例
    ≈ 1.0 / 0.812 / 0.617 / 0.433，受击后比例 ≈ 0.812 / 0.617 / 0.433 /
    0.259——阈值都取在实测值的宽裕一侧。"""

    def _config(self, *, event="DAMAGE_RECEIVED", threshold=0.7,
                trigger_extra=None):
        definition = copy.deepcopy(RATIO_OBSERVER_TEMPLATE)
        trigger = definition["triggers"][0]
        trigger["event"] = event
        trigger["conditions"] = {
            "subject_side": "SELF",
            "actor_troops_ratio_below": threshold,
        }
        if trigger_extra:
            trigger.update(trigger_extra)
        library = {SRC_SKILL_ID: copy.deepcopy(SRC_DEF), "t_ratio": definition}
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["t_ratio"],
                                 troops=2000, inherent=None)],
            generals_b=[_general("丁", speed=120, inherent=None)],
            max_rounds=4,
        )

    def _run_and_count(self, config):
        battle, report = _run(config)
        system = battle.systems.skill_trigger_system
        fires = system._fires.get(("A1", "t_ratio", 0), 0)
        return battle, report, fires

    # ---- 解析 ----

    def test_parse_accepts_valid_range(self) -> None:
        for value in (0.5, 0.0001, 1.0):
            definition = copy.deepcopy(RATIO_OBSERVER_TEMPLATE)
            definition["triggers"][0]["conditions"][
                "actor_troops_ratio_below"
            ] = value
            spec = parse_skill_spec(
                "t_ratio", "$.skill_library.t_ratio", {"t_ratio": definition}
            )
            self.assertEqual(
                spec.triggers[0].conditions.actor_troops_ratio_below, value
            )

    def test_parse_rejects_out_of_range_and_bad_types(self) -> None:
        for bad in (0, -0.5, 1.2, 1.0000001, "0.7", True):
            definition = copy.deepcopy(RATIO_OBSERVER_TEMPLATE)
            definition["triggers"][0]["conditions"][
                "actor_troops_ratio_below"
            ] = bad
            with self.assertRaises(ConfigError, msg=bad):
                parse_skill_spec(
                    "t_ratio", "$.skill_library.t_ratio",
                    {"t_ratio": definition},
                )

    def test_absent_means_no_judgment(self) -> None:
        definition = copy.deepcopy(RATIO_OBSERVER_TEMPLATE)
        del definition["triggers"][0]["conditions"][
            "actor_troops_ratio_below"
        ]
        spec = parse_skill_spec(
            "t_ratio", "$.skill_library.t_ratio", {"t_ratio": definition}
        )
        self.assertIsNone(
            spec.triggers[0].conditions.actor_troops_ratio_below
        )

    # ---- 受击后兵力跌破阈值 ----

    def test_damage_received_fires_once_below_threshold(self) -> None:
        # 受击后比例序列 ≈ 0.812 / 0.617 / 0.433 / 0.259：阈值 0.7 → 第
        # 2-4 次受击成立（3 次）；阈值 0.3 → 后两次成立（2 次）。
        _, report, fires = self._run_and_count(
            self._config(threshold=0.7)
        )
        self.assertEqual(fires, 3)
        self.assertIn("武力 +10", report)
        # 阈值 0.3 → 只有最后一次受击（0.259 < 0.3）成立。
        _, _report, fires = self._run_and_count(
            self._config(threshold=0.3)
        )
        self.assertEqual(fires, 1)

    # ---- 行动开始时成立 ----

    def test_action_start_fires_when_below_threshold(self) -> None:
        # 行动开始比例 ≈ 1.0 / 0.812 / 0.617 / 0.433：阈值 0.9 → 第 2-4
        # 回合行动开始各成立一次（3 次）；阈值 0.4 → 从不成立。
        _, report, fires = self._run_and_count(
            self._config(event="ACTION_START_SKILLS", threshold=0.9)
        )
        self.assertEqual(fires, 3)
        _, _report, fires = self._run_and_count(
            self._config(event="ACTION_START_SKILLS", threshold=0.4)
        )
        self.assertEqual(fires, 0)

    def test_combined_with_max_fires_one(self) -> None:
        # 与 max_fires: 1 搭配：条件成立 3 次，但整场只触发一次（周旋口径
        # 「兵力首次低于 70% 时……」的整场一次收紧）。
        _, report, fires = self._run_and_count(self._config(
            event="ACTION_START_SKILLS",
            threshold=0.9,
            trigger_extra={"max_fires": 1},
        ))
        self.assertEqual(fires, 1)
        self.assertEqual(report.count("武力 +10"), 1)

    # ---- 无可判定主体的事件 ----

    def test_round_start_without_subject_never_fires(self) -> None:
        # ROUND_START 派发没有主体单位：即使拥有者自己兵力比例已低于阈值
        # （第 2 回合起 0.88 < 0.9），条件也不成立——证明判定读的是事件
        # 主体而不是拥有者。
        _, _report, fires = self._run_and_count(
            self._config(event="ROUND_START", threshold=0.9)
        )
        self.assertEqual(fires, 0)

    # ---- 共享实现函数的边界 ----

    def test_shared_helper_boundary(self) -> None:
        from battle_arena.action_specs import actor_troops_ratio_below

        class _Unit:
            def __init__(self, troops, max_troops):
                self.troops = troops
                self.max_troops = max_troops

        # 严格小于（< 而非 ≤）：恰在阈值上不成立。
        self.assertFalse(actor_troops_ratio_below(_Unit(500, 1000), 0.5))
        self.assertTrue(actor_troops_ratio_below(_Unit(499, 1000), 0.5))
        self.assertTrue(
            actor_troops_ratio_below(_Unit(500, 1000), 0.5000001)
        )
        # 最大兵力缺失 / ≤0 → 比例按 0 → 阈值 >0 时成立。
        self.assertTrue(actor_troops_ratio_below(_Unit(500, 0), 0.5))
        self.assertTrue(actor_troops_ratio_below(_Unit(500, None), 0.5))
        self.assertFalse(actor_troops_ratio_below(_Unit(500, 0), 0.0))


FACTION_BUFF_DEF = {
    "id": "t_faction_buff",
    "name": "同阵营增益",
    "type": "PASSIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "triggers": [
        {
            "event": "PRE_BATTLE_SKILL",
            "chance": 1.0,
            "actions": [
                {
                    "type": "state",
                    "state_id": "arena_outgoing_up",
                    "rate": 0.025,
                    "duration": 99,
                    "target": "FIXED_ALL_TEAM",
                    "same_faction_as_owner": True,
                }
            ],
        },
    ],
}


class SameFactionTargetFilterTests(unittest.TestCase):
    """same_faction_as_owner：同阵营友军与自己获得，异阵营友军不获得。

    观察通道与既有测试一致：订阅 ``STATE_APPLIED``（arena 增减伤状态的
    生效由伤害规则按实例实时读，落库位置不在 ``context.states.find`` 的
    直查路径上）。
    """

    def _run_collecting_applies(self, config):
        battle = build_battle(parse_config(config), seed=4242)
        applied: list[tuple[str, str]] = []

        def on_state_applied(event):
            if event.event_type.name == "STATE_APPLIED":
                payload = event.payload or {}
                applied.append(
                    (str(payload.get("state_id")), str(payload.get("owner_id")))
                )

        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED, on_state_applied
        )
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        return battle, report, applied

    def _faction_config(self, *, same_faction=True):
        definition = copy.deepcopy(FACTION_BUFF_DEF)
        if not same_faction:
            definition["triggers"][0]["actions"][0].pop("same_faction_as_owner")
        library = {"t_faction_buff": definition}
        # 甲（汉，持有者）、乙（汉，同阵营友军）、丙（吴，异阵营友军）；
        # 敌军丁（魏）。速度错开让行动顺序稳定。
        return _config(
            skill_library=library,
            generals_a=[
                _general("甲", speed=130, skills=["t_faction_buff"],
                         inherent=None, faction="汉"),
                _general("乙", speed=110, inherent=None, faction="汉",
                         position="DEPUTY_1"),
                _general("丙", speed=90, inherent=None, faction="吴",
                         position="DEPUTY_2"),
            ],
            generals_b=[_general("丁", speed=120, inherent=None, faction="魏")],
            max_rounds=1,
        )

    def _holders(self, applied):
        counts = {unit_id: 0 for unit_id in ("A1", "A2", "A3", "B1")}
        for state_id, owner_id in applied:
            if state_id == "arena_outgoing_up" and owner_id in counts:
                counts[owner_id] += 1
        return counts

    def test_same_faction_allies_and_self_get_buff(self) -> None:
        battle, report, applied = self._run_collecting_applies(
            self._faction_config(same_faction=True)
        )
        holders = self._holders(applied)
        self.assertEqual(holders["A1"], 1, "持有者自己（汉）应获得")
        self.assertEqual(holders["A2"], 1, "同阵营友军（汉）应获得")
        self.assertEqual(holders["A3"], 0, "异阵营友军（吴）不应获得")
        self.assertEqual(holders["B1"], 0, "敌军不应获得")
        # v5.35 第三轮实测返工：混合行（自己 + 同阵营队友）里作用于自己的
        # 子句也带名字；异阵营的丙不在名单里。
        self.assertIn(
            "甲 发动特技【同阵营增益】，甲 获得状态【造成伤害增加】；"
            "乙 获得状态【造成伤害增加】",
            report,
        )
        self.assertIn("乙 获得状态【造成伤害增加】", report)
        self.assertNotIn("丙 获得状态【造成伤害增加】", report)

    def test_without_filter_every_teammate_gets_buff(self) -> None:
        # 对照：不写筛选字段时保持既有行为——全队（含异阵营丙）都获得。
        _, _, applied = self._run_collecting_applies(
            self._faction_config(same_faction=False)
        )
        holders = self._holders(applied)
        self.assertEqual(holders["A1"], 1)
        self.assertEqual(holders["A2"], 1)
        self.assertEqual(holders["A3"], 1)
        self.assertEqual(holders["B1"], 0)


if __name__ == "__main__":
    unittest.main()

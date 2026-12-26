# -*- coding:utf-8 -*-
"""装备特技第九批（P5 动作执行层）定义与行为测试。

被测数据：``data/equipment_skill_defs_batch9.json``（冲阵 / 踩踏 / 奇算 /
乔装 / 行雨 / 济世 / 机巧 / 奇门 / 长虑九条 PASSIVE，id / name /
description 逐字取自 ``data/equipment_skills.json``）。

覆盖：
- 定义文件自检：恰好九个 id、元数据逐字一致、全部 PASSIVE、
  ``parse_skill_spec`` 逐条可解析、定义里不写武将条件（专属过滤由元数据
  在穿戴时做）；
- 冲阵：首次造成伤害后目标直接损失「速度实时值 × 280%」兵力（lose_troops
  新动作：不走伤害公式、不算伤害事件、最低扣到 0、整场只发一次；速度读
  实时值——含属性增减状态修正，与「受 X 影响」缩放同口径，2026-12-26
  主会话返工）；
- 踩踏：每次普通攻击之后目标（继承普攻目标）损失「速度实时值 × 35%」；
- 奇算：自带槽（INHERENT）战法发动率 +3 个百分点（arena_activation_up 的
  skill_slot 过滤）、自带槽状态效果判定成功概率 +3 个百分点（携带槽不受
  影响）；
- 乔装：自带槽战法控制施加概率 +6 个百分点（仅控制状态；增益不受影响），
  战斗第 2 回合使敌军群体（1-2 人）处于遇袭状态；
- 行雨：兴云布雨施加的水攻（flood，预备形态）持续回合 +1 / +2（各 50%，
  均匀掷）；
- 济世：战前判一次 20%，青囊（qing_nang，契约 id，用内联桩验证修饰逻辑）
  的「我军群体（2 人）」改为我军全体（状态与属性动作两处改写都覆盖）；
- 机巧：工神（gong_shen，契约 id，内联桩）第 4 回合的降伤
  （arena_outgoing_down）改为随机 1 名我军，其余状态（先攻）不受影响；
- 奇门：金丹秘术（jin_dan_mi_shu，内联真定义）给带 immortal 标签的我军
  规避时，规避率 +10 个百分点（unit_labels 延迟导入，测试打桩）；
- 长虑：奇谋伤害提高通道（arena_strategem_damage_up，P4 提供）在合并前
  用 skipUnless 守卫（本树没有该状态定义，整场含长虑的对局会因未注册
  状态报错——攻心比例断言用裁剪掉该段的等价定义验证）；攻心
  （strategy_lifesteal）比例相对 ×1.30 直接验证；
- 无装备特技时战斗输出与「去掉 equipment_skills 字段」逐字节一致。

状态断言一律走 ``STATE_APPLIED`` 事件 payload（含 ``runtime_params`` 快
照）——战斗结束后引擎清空状态表，不能用 ``states.find`` 事后断言。战斗
配置全部内联（替身武将 / 替身战法；青囊 / 工神 / 金丹秘术 / 兴云布雨按
契约 id 内联，其中金丹秘术与兴云布雨的施加段逐字取自真实数据，规避 /
水攻时长为了可观测写 99 回合），不读写用户数据。
"""

from __future__ import annotations

import copy
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import StateSpec, parse_config, parse_skill_spec  # noqa: E402
from battle_arena.equipment import load_skills  # noqa: E402
from battle_arena.activation_rules import effective_activation_chance  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402

BATCH9_PATH = ROOT / "data" / "equipment_skill_defs_batch9.json"
DEFS = json.loads(BATCH9_PATH.read_text(encoding="utf-8"))
META = load_skills()
EXPECTED_IDS = {
    "eq_chong_zhen",
    "eq_cai_ta",
    "eq_qi_suan",
    "eq_qiao_zhuang",
    "eq_xing_yu",
    "eq_ji_shi",
    "eq_ji_qiao",
    "eq_qi_men",
    "eq_chang_lu",
}


def _general(name, *, speed, skills=None, inherent=None, position="COMMANDER",
             troops=8000):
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
        "carried_skills": [],
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["equipment_skills"] = list(skills)
    return general


def _config(*, skill_library, generals_a, generals_b, max_rounds=3):
    return {
        "battle_id": "equipment-skills-batch9-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": generals_a},
            {"team_id": "B", "generals": generals_b},
        ],
    }


def _def_with(skill_id, **patches):
    """拷贝一条 batch9 定义并改写首个触发器字段（负向用例用，不动数据文件）。"""

    definition = copy.deepcopy(DEFS[skill_id])
    for key, value in patches.items():
        definition["triggers"][0][key] = value
    return definition


def _run(config, seed=4242, capture_states=True):
    battle = build_battle(parse_config(config), seed=seed)
    state_events: list[tuple[str, dict]] = []

    def on_state_event(event):
        name = event.event_type.name
        if name == "STATE_APPLIED":
            state_events.append((name, dict(event.payload or {})))

    if capture_states:
        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_state_event)
    battle.run()
    report = render_report(battle.context, battle.scheduler.records)
    return battle, report, state_events


def _applied(events, state_id):
    """全部 STATE_APPLIED 事件 payload（state_id 过滤，按施加顺序）。"""

    return [
        payload
        for _kind, payload in events
        if payload.get("state_id") == state_id
    ]


def _slot_of(payload):
    """事件 payload 的来源战法槽位号（SkillSlot.INHERENT=0 是 falsy，
    不能写 ``or -1``）。"""

    slot = payload.get("source_skill_slot")
    return -1 if slot is None else int(slot)


def _applied_owners(events, state_id, *, team_prefix="A"):
    """施加过 state_id 的、team_prefix 队的武将 id 集合。"""

    return {
        payload.get("owner_id")
        for payload in _applied(events, state_id)
        if str(payload.get("owner_id") or "").startswith(team_prefix)
    }


def _runtime_of(battle, owner_id, skill_id):
    for runtime in battle.context.skill_runtimes.values():
        if (
            runtime.owner_id == owner_id
            and runtime.definition.skill_id == skill_id
        ):
            return runtime
    return None


def _run_with_activation_probe(config, seed=4242):
    """跑一场战斗，在每个回合开始时对 A1 的自带 / 携带战法采样发动率。

    战斗结束后引擎清空状态表，发动率状态（arena_activation_up）必须在
    战斗进行中读取。
    """

    battle = build_battle(parse_config(config), seed=seed)
    probes: dict[str, list[float]] = {}

    def on_round(_event):
        for skill_id in ("bl_fazheng_ji",):
            runtime = _runtime_of(battle, "A1", skill_id)
            if runtime is None:
                continue
            probes.setdefault(f"A1:{skill_id}", []).append(
                effective_activation_chance(battle.context, battle.systems, runtime)
            )

    battle.context.event_bus.subscribe(EventType.ROUND_STARTED, on_round)
    battle.run()
    return battle, probes


def _state_chance_with_modifiers(battle, state_id, *, slot=0, chance=0.5):
    """按乔装动作的同一调用路径求施加概率（修饰器增量走同一入口）。"""

    executor = battle.systems.action_executor
    actor = battle.context.units["A1"]
    target = battle.context.units["B1"]
    extra = executor._modifier_apply_chance_add(
        actor, "bl_stub_skill", slot, state_id
    )
    chance_value = executor._state_apply_chance(
        StateSpec(state_id=state_id, chance=chance), actor, target,
        extra_bonus=extra,
    )
    return extra, chance_value


# ---------------------------------------------------------------- 内联桩


XING_YUN_BU_YU_DEF = {
    "id": "xing_yun_bu_yu",
    "name": "兴云布雨",
    "type": "COMMAND",
    "target": "FIXED_ALL_ENEMIES",
    "apply_states": [
        {
            "state_id": "flood",
            "prepared": True,
            "convert_round": 2,
            # 真实数据 duration 为 5；这里保留 5（行雨加成在它之上掷
            # +1/+2，payload_duration_rounds 直接可断言）。
            "duration": 5,
            "continuous_damage_coefficient": 0.72,
            "removable": True,
        }
    ],
}


JIN_DAN_MI_SHU_DEF = {
    "id": "jin_dan_mi_shu",
    "name": "金丹秘术",
    "type": "COMMAND",
    "target": "FIXED_ALL_TEAM",
    "apply_states": [
        {
            "state_id": "evasion",
            "effect_chance": 0.35,
            # 真实数据 duration 为 2；为了可观测（战前施加的实例要活到
            # 事件断言）写 99，规避概率语义不变。
            "duration": 99,
            "removable": True,
        },
        {
            "state_id": "recuperation",
            "prepared": True,
            "convert_round": 3,
            "duration": 99,
            "attribute": "INTELLIGENCE",
            "removable": True,
            "heal_coefficient": 0.58,
        },
    ],
}


QING_NANG_COMMAND_DEF = {
    "id": "qing_nang",
    "name": "青囊",
    "type": "COMMAND",
    "target": "CHOOSE_N_RANDOM_TEAM",
    "target_count": 2,
    "apply_states": [
        {
            "state_id": "first_aid",
            "effect_chance": 0.5,
            "duration": 99,
            "attribute": "INTELLIGENCE",
            "heal_coefficient": 0.96,
            "removable": True,
        }
    ],
}


QING_NANG_ATTR_ACTIVE_DEF = {
    "id": "qing_nang",
    "name": "青囊",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SINGLE_RANDOM_ENEMY",
    "actions": [
        {
            "type": "attribute",
            "attribute": "DEFENSE",
            "mode": "flat",
            "amount": 40,
            "duration": 99,
            "removable": True,
            "target": "CHOOSE_N_RANDOM_TEAM",
            "target_count": 2,
        }
    ],
}


GONG_SHEN_DEF = {
    "id": "gong_shen",
    "name": "工神",
    "type": "COMMAND",
    "target": "FIXED_ALL_TEAM",
    "apply_states": [
        {"state_id": "first_strike", "duration": 99, "removable": True}
    ],
    "triggers": [
        {
            "event": "ROUND_START",
            "chance": 1.0,
            "conditions": {"min_round": 4},
            "actions": [
                {
                    "type": "state",
                    "state_id": "arena_outgoing_down",
                    "rate": 0.15,
                    "duration": 99,
                    "target": "FIXED_ALL_TEAM",
                    "removable": True,
                }
            ],
        }
    ],
}


def _fazheng_active_def(*, activation_chance, skill_id="bl_fazheng_ji"):
    return {
        "id": skill_id,
        "name": "法正计",
        "type": "ACTIVE",
        "activation_chance": activation_chance,
        "target": "SINGLE_RANDOM_ENEMY",
        "actions": [
            {"type": "damage", "damage_type": "STRATEGY", "coefficient": 1.0},
            {
                "type": "state",
                "state_id": "evasion",
                "effect_chance": 0.4,
                "duration": 99,
                "target": "SELF",
                "removable": True,
            },
        ],
    }


FA_ZHENG_HALF_DEF = _fazheng_active_def(activation_chance=0.5)
FA_ZHENG_ALWAYS_DEF = _fazheng_active_def(activation_chance=1.0)
# 携带槽桩：规避改施敌军单体（测试专用），避免与自带槽对自身的同一
# 状态重施拦截（已持有 → 不再落地 → 无 STATE_APPLIED 可断言）。
FA_ZHENG_CARRIED_DEF = _fazheng_active_def(
    activation_chance=1.0, skill_id="bl_fazheng_ji_carried"
)
FA_ZHENG_CARRIED_DEF["actions"][1]["target"] = "SINGLE_RANDOM_ENEMY"


def _stun_active_def():
    return {
        "id": "bl_stun_cast",
        "name": "震慑计",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "actions": [
            {"type": "damage", "damage_type": "WEAPON", "coefficient": 1.0},
            {
                "type": "state",
                "state_id": "stun",
                "chance": 0.5,
                "duration": 99,
                "target": "TRIGGER_TARGET",
                "removable": True,
            },
        ],
    }


def _gong_xin_passive_def():
    # 攻心在第 1 回合开始时施加（战中施加）——本工作树的战前阶段里，
    # 自带槽被动先于装备特技触发（v5.35 合并 P1 后顺序才颠倒），战前
    # 自施攻心会赶在长虑登记修饰器之前。长虑对「战中获得的攻心」生效
    # 是主口径，这里按战中施加验证。
    return {
        "id": "bl_gong_xin",
        "name": "攻心计",
        "type": "PASSIVE",
        "activation_chance": 1.0,
        "target": "SELF",
        "triggers": [
            {
                "event": "ROUND_START",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "strategy_lifesteal",
                        "rate": 0.3,
                        "duration": 99,
                        "target": "SELF",
                        "removable": False,
                    }
                ],
            }
        ],
    }


def _chang_lu_def_without_strategem():
    """长虑的等价裁剪版：去掉 P4 才有的奇谋伤害状态段，保留攻心乘子。

    本树没有 ``arena_strategem_damage_up`` 的状态定义（P4 / 契约 C4 提供），
    含完整定义的对局会在施加时 KeyError。攻心乘子与该段互不影响，裁剪版
    在合并前后语义一致。
    """

    definition = copy.deepcopy(DEFS["eq_chang_lu"])
    definition["triggers"][0]["actions"] = [
        action
        for action in definition["triggers"][0]["actions"]
        if action.get("type") == "register_state_modifier"
    ]
    return definition


# ---------------------------------------------------------------- 自检


class DefsFileTests(unittest.TestCase):
    """定义文件自检：形状、元数据逐字一致、可解析。"""

    def test_exactly_nine_ids(self) -> None:
        self.assertEqual(set(DEFS), EXPECTED_IDS)

    def test_name_and_description_match_metadata_verbatim(self) -> None:
        for skill_id in EXPECTED_IDS:
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            self.assertEqual(DEFS[skill_id]["id"], skill_id)
            self.assertEqual(DEFS[skill_id]["name"], entry["name"])
            self.assertEqual(DEFS[skill_id]["description"], entry["description"])

    def test_all_passive_self_targeted(self) -> None:
        for skill_id, definition in DEFS.items():
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            self.assertEqual(definition["activation_chance"], 1.0, skill_id)
            self.assertTrue(definition["triggers"], skill_id)

    def test_no_general_condition_in_definitions(self) -> None:
        # 武将专属由元数据 generals 在穿戴时过滤；定义里不写武将条件
        #（description 里的武将名是元数据逐字文案，不算条件）。
        raw = BATCH9_PATH.read_text(encoding="utf-8")
        self.assertNotIn("owner_names", raw)
        self.assertNotIn("target_names", raw)

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in EXPECTED_IDS:
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_chong_zhen_shape(self) -> None:
        trigger = DEFS["eq_chong_zhen"]["triggers"][0]
        self.assertEqual(trigger["event"], "DAMAGE_DEALT")
        self.assertEqual(trigger["max_fires"], 1)
        self.assertEqual(
            trigger["conditions"],
            {"subject_side": "SELF", "target_side": "ENEMY"},
        )
        self.assertEqual(
            trigger["actions"],
            [{
                "type": "lose_troops",
                "coefficient": 2.8,
                "attribute": "SPEED",
                "target": "TRIGGER_TARGET",
            }],
        )

    def test_cai_ta_shape(self) -> None:
        trigger = DEFS["eq_cai_ta"]["triggers"][0]
        self.assertEqual(trigger["event"], "NORMAL_ATTACK_AFTER")
        self.assertEqual(
            trigger["conditions"],
            {"subject_side": "SELF", "target_side": "ENEMY"},
        )
        self.assertEqual(
            trigger["actions"],
            [{
                "type": "lose_troops",
                "coefficient": 0.35,
                "attribute": "SPEED",
                "target": "TRIGGER_TARGET",
            }],
        )

    def test_ji_shi_judged_once_pre_battle(self) -> None:
        trigger = DEFS["eq_ji_shi"]["triggers"][0]
        self.assertEqual(trigger["event"], "PRE_BATTLE_SKILL")
        self.assertEqual(trigger["chance"], 0.2)
        self.assertEqual(trigger["max_judgements"], 1)
        self.assertEqual(
            trigger["actions"],
            [{
                "type": "register_state_modifier",
                "source_skill_ids": ["qing_nang"],
                "target_all_team": True,
                "note": "本场【青囊】改为以我军全体为目标",
            }],
        )

    def test_qiao_zhuang_ambush_round_2_shape(self) -> None:
        triggers = DEFS["eq_qiao_zhuang"]["triggers"]
        self.assertEqual(triggers[0]["event"], "PRE_BATTLE_SKILL")
        self.assertEqual(
            triggers[0]["actions"],
            [{
                "type": "register_state_modifier",
                "skill_slot": "INHERENT",
                "apply_chance_add": 0.06,
                "note": "自带战法造成控制的概率提高 6 个百分点",
            }],
        )
        self.assertEqual(triggers[1]["event"], "ROUND_START")
        self.assertEqual(
            triggers[1]["conditions"], {"min_round": 2, "max_round": 2}
        )
        ambush = triggers[1]["actions"][0]
        self.assertEqual(ambush["state_id"], "ambush")
        self.assertEqual(ambush["target"], "CHOOSE_N_RANDOM_ENEMIES")
        self.assertEqual(ambush["target_count"], [1, 2])
        self.assertTrue(ambush["removable"])

    def test_chang_lu_strategem_rate_is_point_one(self) -> None:
        actions = DEFS["eq_chang_lu"]["triggers"][0]["actions"]
        strategem = next(
            action for action in actions
            if action.get("state_id") == "arena_strategem_damage_up"
        )
        self.assertEqual(strategem["rate"], 0.1)
        self.assertEqual(strategem["duration"], 99)
        multiplier = next(
            action for action in actions
            if action.get("type") == "register_state_modifier"
        )
        self.assertEqual(multiplier["rate_multiply"], 1.3)
        self.assertEqual(multiplier["state_ids"], ["strategy_lifesteal"])


# ---------------------------------------------------------------- 冲阵


def _speed_up_passive_def(*, amount):
    """替身被动：战前给自己施加速度属性状态（属性增减状态，
    ``unit_attribute_value`` 的实时口径会读到它）。"""

    return {
        "id": "bl_speed_up",
        "name": "疾风阵",
        "type": "PASSIVE",
        "activation_chance": 1.0,
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "attribute",
                        "attribute": "SPEED",
                        "mode": "flat",
                        "amount": amount,
                        "duration": 99,
                        "removable": False,
                    }
                ],
            }
        ],
    }


class ChongZhenTests(unittest.TestCase):
    """冲阵：首次造成伤害后目标直接损失「速度实时值 × 280%」兵力。"""

    SPEED = 130
    LOSS = 364  # ceil(130 × 2.8)

    def _config(self, *, with_skill=True, enemy_troops=8000, max_rounds=2,
                speed_passive=None):
        library = {}
        if with_skill:
            library["eq_chong_zhen"] = DEFS["eq_chong_zhen"]
        if speed_passive is not None:
            library["bl_speed_up"] = speed_passive
        skills = ["eq_chong_zhen"] if with_skill else None
        if speed_passive is not None:
            skills = [*(skills or []), "bl_speed_up"]
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=self.SPEED, skills=skills)],
            generals_b=[
                _general("乙", speed=120, troops=enemy_troops),
                _general("丙", speed=110, position="DEPUTY_1",
                         troops=enemy_troops),
            ],
            max_rounds=max_rounds,
        )

    def test_first_damage_drops_exact_troops_on_the_hit_target(self) -> None:
        _battle, report, _events = _run(self._config(), seed=4242)
        victim = "乙" if "甲 的普通攻击对 乙" in report else "丙"
        self.assertIn(
            f"甲的【冲阵】使 {victim} 损失 {self.LOSS} 点兵力",
            report,
        )
        # v5.35 实测返工：战报行不带公式标注（属性实时值与系数不进战报）。
        self.assertNotIn("实时值", report)

    def test_loss_targets_exactly_the_damaged_unit(self) -> None:
        _battle, report, _events = _run(self._config(), seed=4242)
        hit_names = [
            name
            for name in ("乙", "丙")
            if f"甲 的普通攻击对 {name}" in report
        ]
        self.assertTrue(hit_names, "seed 4242 下至少有一次普攻命中")
        loss_names = [
            name
            for name in ("乙", "丙")
            if f"【冲阵】使 {name} 损失" in report
        ]
        self.assertEqual(len(loss_names), 1, "只对首次受伤的那名敌军扣兵")
        self.assertEqual(loss_names[0], hit_names[0], "扣兵目标 = 受伤者本人")

    def test_fires_only_once_per_battle(self) -> None:
        _battle, report, _events = _run(self._config(max_rounds=2), seed=4242)
        self.assertEqual(report.count("【冲阵】使"), 1, "max_fires=1：整场只扣一次")

    def test_loss_is_not_damage_and_floors_at_zero(self) -> None:
        # 敌军兵力 < 损失量：直接扣兵按剩余兵力落盘（最低扣到 0），
        # 扣兵致死走阵亡清理；且该扣兵不产生第二段伤害行。
        battle, report, _events = _run(
            self._config(enemy_troops=550, max_rounds=1), seed=4242
        )
        victim = "乙" if "甲 的普通攻击对 乙" in report else "丙"
        import re

        damage_match = re.search(
            rf"甲 的普通攻击对 {victim} 造成 \d+ 点兵力伤害（剩余 (\d+)）",
            report,
        )
        self.assertIsNotNone(damage_match, "普攻伤害行应存在")
        remaining = int(damage_match.group(1))
        self.assertLess(remaining, self.LOSS, "目标兵力应低于损失量（地板场景）")
        self.assertIn(
            f"甲的【冲阵】使 {victim} 损失 {remaining} 点兵力",
            report,
            msg="直接扣兵按剩余兵力结算（最低扣到 0）",
        )
        unit = next(
            u for u in battle.context.units.values() if u.name == victim
        )
        self.assertFalse(unit.is_alive, "扣兵到 0 触发阵亡")

    def test_no_loss_without_equipment(self) -> None:
        _battle, report, _events = _run(self._config(with_skill=False), seed=4242)
        self.assertNotIn("【冲阵】", report)

    def test_speed_attribute_state_increases_the_loss(self) -> None:
        # 2026-12-26 返工口径：速度读实时值（含属性增减状态修正）——
        # 装备阶段先施加坐骑等属性状态，冲阵在其后生效理应吃到。
        # 战前 +50 速度 → 实时 180 → ceil(180 × 2.8) = 504。
        import math

        expected = int(math.ceil(180 * 2.8))
        self.assertEqual(expected, 504)
        _battle, report, _events = _run(
            self._config(speed_passive=_speed_up_passive_def(amount=50)),
            seed=4242,
        )
        victim = "乙" if "甲 的普通攻击对 乙" in report else "丙"
        self.assertIn(
            f"甲的【冲阵】使 {victim} 损失 {expected} 点兵力",
            report,
        )
        self.assertNotIn("实时值", report)

    def test_zero_or_negative_speed_drops_nothing(self) -> None:
        # 实时速度被属性状态打到 ≤ 0：扣兵量钳到 0，静默不执行、不报错。
        battle, report, _events = _run(
            self._config(
                speed_passive=_speed_up_passive_def(amount=-999),
                max_rounds=1,
            ),
            seed=4242,
        )
        # 装备阶段照常出「甲 获得 … 的【冲阵】」获得行（v5.35 契约 C9），那不是发动；
        # 这里断言的是没有发动行、没有扣兵行。
        self.assertNotIn("发动特技【冲阵】", report)
        self.assertNotIn("使 乙 损失", report)
        self.assertNotIn("使 丙 损失", report)
        self.assertIn("甲 的普通攻击对", report, "本体普攻照常发生")
        self.assertTrue(battle.context.units, "战斗正常完成")


# ---------------------------------------------------------------- 踩踏


class CaiTaTests(unittest.TestCase):
    """踩踏：每次普通攻击之后目标（继承普攻目标）损失速度实时值 × 35%。"""

    SPEED = 130
    LOSS = 46  # ceil(130 × 0.35)

    def _config(self, *, with_skill=True, max_rounds=2, speed_passive=None):
        library = {}
        if with_skill:
            library["eq_cai_ta"] = DEFS["eq_cai_ta"]
        if speed_passive is not None:
            library["bl_speed_up"] = speed_passive
        skills = ["eq_cai_ta"] if with_skill else None
        if speed_passive is not None:
            skills = [*(skills or []), "bl_speed_up"]
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=self.SPEED, skills=skills)],
            generals_b=[_general("乙", speed=120)],
            max_rounds=max_rounds,
        )

    def test_each_normal_attack_drops_exact_troops(self) -> None:
        _battle, report, _events = _run(self._config(max_rounds=2), seed=4242)
        attacks = report.count("甲 的普通攻击对 乙")
        self.assertGreaterEqual(attacks, 1)
        self.assertEqual(
            report.count(
                f"甲的【踩踏】使 乙 损失 {self.LOSS} 点兵力"
            ),
            attacks,
            "每次普攻命中后各扣一次",
        )

    def test_speed_attribute_state_increases_the_loss(self) -> None:
        # 战前 +50 速度 → 实时 180 → ceil(180 × 0.35)（浮点噪声落在
        # ceil 一侧，测试用同一表达式求期望）。
        import math

        expected = int(math.ceil(180 * 0.35))
        _battle, report, _events = _run(
            self._config(
                speed_passive=_speed_up_passive_def(amount=50),
                max_rounds=1,
            ),
            seed=4242,
        )
        self.assertEqual(
            report.count(
                f"甲的【踩踏】使 乙 损失 {expected} 点兵力"
            ),
            1,
            "踩踏按实时速度（含属性状态加成）结算",
        )

    def test_no_loss_without_equipment(self) -> None:
        _battle, report, _events = _run(self._config(with_skill=False), seed=4242)
        self.assertNotIn("【踩踏】", report)
        self.assertIn("甲 的普通攻击对 乙", report)


# ---------------------------------------------------------------- 奇算


class LoseTroopsChanceEntryTests(unittest.TestCase):
    """lose_troops 的生效概率经 ``unit_chance`` 统一入口求值（2026-12-26
    主会话二次返工：判定点不得对裸 chance 掷骰）。

    探针写法与 ``test_chance_modifiers`` 同款：包装 ``context.random.chance``
    记录每次掷骰收到的概率值。探针 lose_troops 声明 ``chance: 0.5`` +
    ``chance_scaling``（速度 /260）——倍率按执行者实时速度求值，战前的
    速度属性状态会改变掷骰值（裸 ``random.chance(0.5)`` 则恒记录 0.5）。
    """

    @staticmethod
    def _probe_def(*, extra=None):
        action = {
            "type": "lose_troops",
            "coefficient": 0.1,
            "attribute": "SPEED",
            "target": "TRIGGER_TARGET",
            "chance": 0.5,
            "chance_scaling": {"attribute": "SPEED", "a": 0, "b": 260, "c": 1},
        }
        action.update(extra or {})
        return {
            "id": "bl_lose_probe",
            "name": "扣兵探针",
            "type": "PASSIVE",
            "activation_chance": 1.0,
            "target": "SELF",
            "triggers": [
                {
                    "event": "DAMAGE_DEALT",
                    "chance": 1.0,
                    "max_fires": 1,
                    "conditions": {
                        "subject_side": "SELF",
                        "target_side": "ENEMY",
                    },
                    "actions": [action],
                }
            ],
        }

    @staticmethod
    def _run_with_recorder(*, probe_extra=None, speed_passive=None):
        library = {
            "bl_lose_probe": LoseTroopsChanceEntryTests._probe_def(
                extra=probe_extra
            )
        }
        skills = ["bl_lose_probe"]
        if speed_passive is not None:
            library["bl_speed_up"] = speed_passive
            skills.append("bl_speed_up")
        config = _config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=skills)],
            generals_b=[_general("乙", speed=120)],
            max_rounds=1,
        )
        battle = build_battle(parse_config(config), seed=4242)
        seen: list[float] = []
        random = battle.context.random
        original = random.chance

        def chance(probability):
            seen.append(float(probability))
            return original(probability)

        random.chance = chance
        battle.run()
        return seen

    def test_scaling_reads_live_attribute_including_states(self) -> None:
        # 基速 130 → 倍率 130/260 → 掷 0.5 × 0.5 = 0.25；战前 +50 速度
        #（属性增减状态）→ 实时 180 → 掷 0.5 × 180/260 ≈ 0.3462。
        # 两值都来自 unit_chance（live scaling），且随属性状态变化。
        seen_plain = self._run_with_recorder()
        self.assertTrue(
            any(abs(value - 0.25) < 1e-9 for value in seen_plain),
            msg=f"裸 chance 不会被掷（应掷缩放后 0.25）：{seen_plain}",
        )
        seen_boosted = self._run_with_recorder(
            speed_passive=_speed_up_passive_def(amount=50)
        )
        expected = 0.5 * (180 / 260)
        self.assertTrue(
            any(abs(value - expected) < 1e-9 for value in seen_boosted),
            msg=f"速度属性状态应经统一入口改变生效概率（掷 {expected}）:"
                f"{seen_boosted}",
        )
        self.assertNotEqual(0.25, expected)

    def test_cap_clamps_scaled_chance(self) -> None:
        # 缩放后 0.346… 被 chance_cap 0.3 钳住：掷骰收到 0.3。
        seen = self._run_with_recorder(
            probe_extra={"chance_cap": 0.3},
            speed_passive=_speed_up_passive_def(amount=50),
        )
        self.assertTrue(
            any(abs(value - 0.3) < 1e-9 for value in seen),
            msg=f"cap 应钳到 0.3：{seen}",
        )

    def test_full_chance_does_not_roll(self) -> None:
        # chance 1.0（默认）不掷骰——batch9 正式定义（冲阵/踩踏）的随机数
        # 序列与未支持兄弟键之前完全一致。
        seen = self._run_with_recorder(
            probe_extra={"chance": 1.0},
        )
        self.assertTrue(
            all(abs(value - 1.0) > 1e-9 for value in seen),
            msg=f"概率 1.0 不应掷骰：{seen}",
        )


# ---------------------------------------------------------------- 奇算


class QiSuanTests(unittest.TestCase):
    """奇算：自带槽战法发动率 +3 个百分点、效果判定成功概率 +3 个百分点。"""

    def _config(self, *, inherent="bl_fazheng_ji", inherent_def=None,
                carried=None, carried_def=None, with_skill=True,
                max_rounds=2):
        library = {
            "bl_fazheng_ji": copy.deepcopy(inherent_def or FA_ZHENG_HALF_DEF)
        }
        if carried:
            library["bl_fazheng_ji_carried"] = copy.deepcopy(
                carried_def or FA_ZHENG_CARRIED_DEF
            )
        if with_skill:
            library["eq_qi_suan"] = DEFS["eq_qi_suan"]
        general = _general(
            "甲", speed=140, inherent=inherent,
            skills=["eq_qi_suan"] if with_skill else None,
        )
        if carried:
            general["carried_skills"] = list(carried)
        return _config(
            skill_library=library,
            generals_a=[general],
            generals_b=[_general("乙", speed=120)],
            max_rounds=max_rounds,
        )

    def test_activation_chance_up_inherent_slot_only(self) -> None:
        _battle, probes = _run_with_activation_probe(self._config(), seed=4242)
        values = probes.get("A1:bl_fazheng_ji") or []
        self.assertTrue(values, "回合开始时应能采样到自带战法发动率")
        for value in values:
            self.assertAlmostEqual(
                value, 0.53, places=9,
                msg="自带槽发动率 = 0.5 + 3 个百分点",
            )

    def test_carried_slot_activation_chance_unchanged(self) -> None:
        _battle, probes = _run_with_activation_probe(
            self._config(inherent=None, carried=["bl_fazheng_ji"]), seed=4242
        )
        values = probes.get("A1:bl_fazheng_ji") or []
        self.assertTrue(values)
        for value in values:
            self.assertAlmostEqual(
                value, 0.5, places=9,
                msg="携带槽发动率不受影响",
            )

    def test_without_skill_activation_chance_unchanged(self) -> None:
        _battle, probes = _run_with_activation_probe(
            self._config(with_skill=False), seed=4242
        )
        values = probes.get("A1:bl_fazheng_ji") or []
        self.assertTrue(values)
        for value in values:
            self.assertAlmostEqual(value, 0.5, places=9)

    def test_effect_chance_up_inherent_slot_only(self) -> None:
        # 自带战法施加的规避（effect_chance 0.4）→ 0.43；携带槽施放的
        # 同一状态保持 0.4（必发版本保证两个槽位都施放一次）。
        battle, _report, _events = _run(
            self._config(inherent_def=FA_ZHENG_ALWAYS_DEF,
                         carried=["bl_fazheng_ji_carried"]),
            seed=4242,
            capture_states=True,
        )
        payloads = _applied(_events, "evasion")
        self.assertTrue(payloads, "必发自带战法至少施加一次规避")
        inherent_payloads = [
            payload for payload in payloads
            if _slot_of(payload) == int(SkillSlot.INHERENT)
        ]
        carried_payloads = [
            payload for payload in payloads
            if _slot_of(payload) == int(SkillSlot.LEARNED_1)
        ]
        self.assertTrue(inherent_payloads, "自带槽施放至少一次")
        self.assertTrue(carried_payloads, "携带槽施放至少一次")
        for payload in inherent_payloads:
            self.assertAlmostEqual(
                float(payload["runtime_params"]["probability"]), 0.43, places=9,
                msg="自带槽效果判定 = 0.4 + 3 个百分点",
            )
        for payload in carried_payloads:
            self.assertAlmostEqual(
                float(payload["runtime_params"]["probability"]), 0.4, places=9,
                msg="携带槽效果判定不加成",
            )

    def test_without_skill_effect_chance_unchanged(self) -> None:
        battle, _report, _events = _run(
            self._config(inherent_def=FA_ZHENG_ALWAYS_DEF,
                         carried=["bl_fazheng_ji_carried"],
                         with_skill=False),
            seed=4242,
            capture_states=True,
        )
        for payload in _applied(_events, "evasion"):
            self.assertAlmostEqual(
                float(payload["runtime_params"]["probability"]), 0.4, places=9
            )


# ---------------------------------------------------------------- 乔装


class QiaoZhuangTests(unittest.TestCase):
    """乔装：自带槽控制施加概率 +6 个百分点；第 2 回合敌军群体（1-2 人）遇袭。"""

    def _config(self, *, with_skill=True, max_rounds=3, inherent=None):
        library = {}
        if inherent:
            library["bl_stun_cast"] = _stun_active_def()
        if with_skill:
            library["eq_qiao_zhuang"] = DEFS["eq_qiao_zhuang"]
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=140, inherent=inherent,
                                 skills=["eq_qiao_zhuang"] if with_skill else None)],
            generals_b=[
                _general("乙", speed=120),
                _general("丙", speed=110, position="DEPUTY_1"),
            ],
            max_rounds=max_rounds,
        )

    def test_control_apply_chance_up_six_points_inherent_slot(self) -> None:
        # 与动作层同一调用路径：_modifier_apply_chance_add（自带槽 + 控制
        # 状态）→ _state_apply_chance(extra_bonus=...)。
        battle, _report, _events = _run(
            self._config(max_rounds=1, inherent="bl_stun_cast"), seed=4242
        )
        extra, chance = _state_chance_with_modifiers(battle, "stun")
        self.assertAlmostEqual(extra, 0.06, places=9)
        self.assertAlmostEqual(chance, 0.56, places=9,
                               msg="震慑施加概率 = 0.5 + 6 个百分点")

    def test_non_control_state_not_boosted(self) -> None:
        battle, _report, _events = _run(
            self._config(max_rounds=1, inherent="bl_stun_cast"), seed=4242
        )
        extra, chance = _state_chance_with_modifiers(
            battle, "arena_outgoing_up"
        )
        self.assertAlmostEqual(extra, 0.0, places=9,
                               msg="增益状态不属于「控制」")
        self.assertAlmostEqual(chance, 0.5, places=9)

    def test_carried_slot_control_not_boosted(self) -> None:
        battle, _report, _events = _run(
            self._config(max_rounds=1, inherent="bl_stun_cast"), seed=4242
        )
        extra, chance = _state_chance_with_modifiers(
            battle, "stun", slot=int(SkillSlot.LEARNED_1)
        )
        self.assertAlmostEqual(extra, 0.0, places=9,
                               msg="携带槽战法的控制判定不加成")
        self.assertAlmostEqual(chance, 0.5, places=9)

    def test_without_skill_apply_chance_unchanged(self) -> None:
        battle, _report, _events = _run(
            self._config(with_skill=False, max_rounds=1,
                         inherent="bl_stun_cast"),
            seed=4242,
        )
        extra, chance = _state_chance_with_modifiers(battle, "stun")
        self.assertAlmostEqual(extra, 0.0, places=9)
        self.assertAlmostEqual(chance, 0.5, places=9)

    def test_real_stun_cast_never_fewer_with_skill(self) -> None:
        # 端到端：同一批种子下，带乔装的震慑施加次数只多不少（+6 个
        # 百分点的单调性），且合计严格更多。
        totals = {"with": 0, "without": 0}
        for seed in range(1, 13):
            with_battle, _report, with_events = _run(
                self._config(max_rounds=3, inherent="bl_stun_cast"),
                seed=seed, capture_states=True,
            )
            _b2, _r2, without_events = _run(
                self._config(with_skill=False, max_rounds=3,
                             inherent="bl_stun_cast"),
                seed=seed, capture_states=True,
            )
            stun_with = len(_applied(with_events, "stun"))
            stun_without = len(_applied(without_events, "stun"))
            self.assertGreaterEqual(stun_with, stun_without,
                                    msg=f"seed {seed} 不应出现负向波动")
            totals["with"] += stun_with
            totals["without"] += stun_without
        self.assertGreater(
            totals["with"], totals["without"],
            f"+6 个百分点应提高合计施加次数：{totals}",
        )

    def test_round_2_ambush_on_one_or_two_enemies(self) -> None:
        _battle, _report, events = _run(
            self._config(max_rounds=3), seed=4242, capture_states=True
        )
        ambush_events = _applied(events, "ambush")
        self.assertTrue(ambush_events, "第 2 回合至少 1 名敌军遇袭")
        owners = {payload.get("owner_id") for payload in ambush_events}
        self.assertTrue(owners <= {"B1", "B2"}, "只对敌军施加")
        self.assertLessEqual(len(owners), 2, "敌军群体（1-2 人）")
        self.assertGreaterEqual(len(owners), 1)
        for payload in ambush_events:
            self.assertTrue(payload.get("removable"), "遇袭是负面状态，可净化")

    def test_no_ambush_without_equipment(self) -> None:
        _battle, _report, events = _run(
            self._config(with_skill=False, max_rounds=3), seed=4242,
            capture_states=True,
        )
        self.assertFalse(_applied(events, "ambush"))


# ---------------------------------------------------------------- 行雨


class XingYuTests(unittest.TestCase):
    """行雨：兴云布雨的水攻持续回合 +1 / +2（各 50%，均匀掷）。"""

    def _config(self, *, with_skill=True, max_rounds=3):
        library = {"xing_yun_bu_yu": copy.deepcopy(XING_YUN_BU_YU_DEF)}
        if with_skill:
            library["eq_xing_yu"] = DEFS["eq_xing_yu"]
        return _config(
            skill_library=library,
            generals_a=[_general("于甲", speed=140,
                                 skills=["eq_xing_yu"] if with_skill else None,
                                 inherent="xing_yun_bu_yu")],
            generals_b=[_general("乙", speed=120)],
            max_rounds=max_rounds,
        )

    def _prepared_flood_payloads(self, events):
        return [
            payload for payload in _applied(events, "flood_prepared")
            if payload.get("owner_id") == "B1"
        ]

    def test_flood_duration_extended_by_one_or_two(self) -> None:
        _battle, _report, events = _run(self._config(), seed=4242,
                                        capture_states=True)
        payloads = self._prepared_flood_payloads(events)
        self.assertTrue(payloads, "水攻（预备）应已在战前施加")
        for payload in payloads:
            duration = payload["runtime_params"]["payload_duration_rounds"]
            self.assertIn(
                duration, (6, 7),
                f"水攻持续回合 = 基础 5 + 均匀掷 1 或 2，实际 {duration}",
            )

    def test_flood_duration_unchanged_without_equipment(self) -> None:
        _battle, _report, events = _run(
            self._config(with_skill=False), seed=4242, capture_states=True
        )
        for payload in self._prepared_flood_payloads(events):
            self.assertEqual(
                payload["runtime_params"]["payload_duration_rounds"], 5
            )


# ---------------------------------------------------------------- 济世


def _find_ji_shi_seed(*, want_owners: int, limit: int = 60) -> int | None:
    """扫描种子：青囊桩 + 济世下 first_aid 覆盖 want_owners 名我军的种子。"""

    for seed in range(1, limit + 1):
        _battle, _report, events = _run(
            JiShiTests._config(), seed=seed, capture_states=True
        )
        if len(_applied_owners(events, "first_aid")) == want_owners:
            return seed
    return None


class JiShiTests(unittest.TestCase):
    """济世：战前判一次 20%，青囊的「我军群体（2 人）」变为我军全体。"""

    @staticmethod
    def _config(*, with_skill=True, command_def=None, max_rounds=1):
        library = {
            "qing_nang": copy.deepcopy(command_def or QING_NANG_COMMAND_DEF)
        }
        if with_skill:
            library["eq_ji_shi"] = DEFS["eq_ji_shi"]
        return _config(
            skill_library=library,
            generals_a=[
                _general("华甲", speed=140,
                         skills=["eq_ji_shi"] if with_skill else None,
                         inherent="qing_nang"),
                _general("友乙", speed=120, position="DEPUTY_1"),
                _general("友丙", speed=110, position="DEPUTY_2"),
            ],
            generals_b=[_general("乙", speed=100)],
            max_rounds=max_rounds,
        )

    def test_all_team_coverage_when_judgement_succeeds(self) -> None:
        seed = _find_ji_shi_seed(want_owners=3)
        self.assertIsNotNone(seed, "60 个种子内应存在 20% 判定成功的种子")
        _battle, _report, events = _run(self._config(), seed=seed,
                                        capture_states=True)
        self.assertEqual(
            _applied_owners(events, "first_aid"), {"A1", "A2", "A3"},
            "判定成功：我军全体（含自己）获得急救",
        )

    def test_only_two_targets_when_judgement_fails(self) -> None:
        seed = _find_ji_shi_seed(want_owners=2)
        self.assertIsNotNone(seed, "60 个种子内应存在 20% 判定失败的种子")
        _battle, _report, events = _run(self._config(), seed=seed,
                                        capture_states=True)
        owners = _applied_owners(events, "first_aid")
        self.assertEqual(len(owners), 2, "判定失败：维持我军群体（2 人）")

    def test_two_targets_without_equipment(self) -> None:
        _battle, _report, events = _run(
            self._config(with_skill=False), seed=4242, capture_states=True
        )
        self.assertEqual(len(_applied_owners(events, "first_aid")), 2)

    def test_attribute_action_targets_all_team_when_judged(self) -> None:
        # 青囊的统率段（属性动作）同样吃目标改写：内联 ACTIVE 版青囊
        #（动作层选目标）+ chance 强制 1.0 的济世定义。
        definition = _def_with("eq_ji_shi", chance=1.0)
        library = {
            "qing_nang": copy.deepcopy(QING_NANG_ATTR_ACTIVE_DEF),
            "eq_ji_shi": definition,
        }
        config = _config(
            skill_library=library,
            generals_a=[
                _general("华甲", speed=140, skills=["eq_ji_shi"],
                         inherent="qing_nang"),
                _general("友乙", speed=120, position="DEPUTY_1"),
                _general("友丙", speed=110, position="DEPUTY_2"),
            ],
            generals_b=[_general("乙", speed=100)],
            max_rounds=1,
        )
        _battle, _report, events = _run(config, seed=4242, capture_states=True)
        # 属性动作落地的状态 id 是 runtime_attribute_bonus（属性增减状态）。
        owners = _applied_owners(events, "runtime_attribute_bonus")
        self.assertEqual(
            owners, {"A1", "A2", "A3"},
            "统率段（属性动作）改写为我军全体",
        )
        for payload in _applied(events, "runtime_attribute_bonus"):
            self.assertEqual(
                float(payload["runtime_params"]["amount"]), 40.0,
                msg="统率 +40 数值不变（只改目标数量）",
            )


# ---------------------------------------------------------------- 机巧


class JiQiaoTests(unittest.TestCase):
    """机巧：工神第 4 回合的降伤改为随机 1 名我军（其余状态不受影响）。"""

    def _config(self, *, with_skill=True, max_rounds=4):
        library = {"gong_shen": copy.deepcopy(GONG_SHEN_DEF)}
        if with_skill:
            library["eq_ji_qiao"] = DEFS["eq_ji_qiao"]
        return _config(
            skill_library=library,
            generals_a=[
                _general("黄甲", speed=140,
                         skills=["eq_ji_qiao"] if with_skill else None,
                         inherent="gong_shen"),
                _general("友乙", speed=120, position="DEPUTY_1"),
                _general("友丙", speed=110, position="DEPUTY_2"),
            ],
            generals_b=[_general("乙", speed=100)],
            max_rounds=max_rounds,
        )

    def test_damage_down_applies_to_exactly_one_ally(self) -> None:
        _battle, _report, events = _run(self._config(), seed=4242,
                                        capture_states=True)
        owners = _applied_owners(events, "arena_outgoing_down")
        self.assertEqual(
            len(owners), 1,
            f"降伤只落在随机 1 名我军身上，实际 {owners}",
        )
        # 其余状态（先攻）不受影响：我军全体都获得。
        self.assertEqual(
            _applied_owners(events, "first_strike"), {"A1", "A2", "A3"},
        )

    def test_all_allies_without_equipment(self) -> None:
        _battle, _report, events = _run(
            self._config(with_skill=False), seed=4242, capture_states=True
        )
        self.assertEqual(
            _applied_owners(events, "arena_outgoing_down"),
            {"A1", "A2", "A3"},
        )


# ---------------------------------------------------------------- 奇门


class QiMenTests(unittest.TestCase):
    """奇门：金丹秘术给带 immortal 标签的我军规避时，规避率 +10 个百分点。

    ``unit_has_label``（契约 C3）由 P6 提供：测试往 ``sys.modules`` 塞桩
    模块（A2 = immortal）；生产代码延迟导入，不打桩时按无标签处理。
    """

    def _config(self, *, with_skill=True, max_rounds=1):
        library = {"jin_dan_mi_shu": copy.deepcopy(JIN_DAN_MI_SHU_DEF)}
        if with_skill:
            library["eq_qi_men"] = DEFS["eq_qi_men"]
        return _config(
            skill_library=library,
            generals_a=[
                _general("左甲", speed=140,
                         skills=["eq_qi_men"] if with_skill else None,
                         inherent="jin_dan_mi_shu"),
                _general("仙乙", speed=120, position="DEPUTY_1"),
                _general("凡丙", speed=110, position="DEPUTY_2"),
            ],
            generals_b=[_general("乙", speed=100)],
            max_rounds=max_rounds,
        )

    def _install_label_stub(self, immortal_ids=("A2",)):
        stub = types.ModuleType("battle_arena.unit_labels")

        def unit_has_label(context, unit_id, label):
            return label == "immortal" and unit_id in set(immortal_ids)

        stub.unit_has_label = unit_has_label
        previous = sys.modules.get("battle_arena.unit_labels")
        sys.modules["battle_arena.unit_labels"] = stub
        self.addCleanup(_restore_unit_labels_stub, previous)

    def _evasion_chances(self, events):
        """owner_id → 规避概率（最后一次施加）。"""

        chances: dict[str, float] = {}
        for payload in _applied(events, "evasion"):
            chances[payload.get("owner_id")] = float(
                payload["runtime_params"]["probability"]
            )
        return chances

    def test_immortal_ally_gets_extra_ten_points(self) -> None:
        self._install_label_stub()
        _battle, _report, events = _run(self._config(), seed=4242,
                                        capture_states=True)
        chances = self._evasion_chances(events)
        self.assertEqual(set(chances), {"A1", "A2", "A3"})
        self.assertAlmostEqual(chances["A2"], 0.45, places=9,
                               msg="仙人（标签 immortal）规避 = 0.35 + 10 个百分点")
        self.assertAlmostEqual(chances["A1"], 0.35, places=9,
                               msg="持有者自己不带标签不加成")
        self.assertAlmostEqual(chances["A3"], 0.35, places=9,
                               msg="无标签友军不加成")

    def test_without_skill_all_thirty_five(self) -> None:
        self._install_label_stub()
        _battle, _report, events = _run(
            self._config(with_skill=False), seed=4242, capture_states=True
        )
        chances = self._evasion_chances(events)
        self.assertEqual(set(chances), {"A1", "A2", "A3"})
        for unit_id, chance in chances.items():
            self.assertAlmostEqual(chance, 0.35, places=9)

    def test_label_query_unavailable_treated_as_unlabeled(self) -> None:
        # 标签查询不可用时（模块缺失 / 查询抛错 / 返回 False），奇门一律按
        # 无标签处理、不加分（v5.35 收口改造：P6 合入后模块恒存在，「模块
        # 缺失」场景改由 monkeypatch 等价断言，全量不再恒跳过）。
        from unittest import mock

        scenarios = (
            ("query_raises", mock.patch(
                "battle_arena.unit_labels.unit_has_label",
                side_effect=RuntimeError("标签查询不可用"),
            )),
            ("query_returns_false", mock.patch(
                "battle_arena.unit_labels.unit_has_label",
                return_value=False,
            )),
        )
        for name, patcher in scenarios:
            with self.subTest(scenario=name):
                with patcher:
                    _battle, _report, events = _run(self._config(), seed=4242,
                                                    capture_states=True)
                chances = self._evasion_chances(events)
                self.assertEqual(set(chances), {"A1", "A2", "A3"})
                for unit_id, chance in chances.items():
                    self.assertAlmostEqual(
                        chance, 0.35, places=9,
                        msg=f"{name}：{unit_id} 应按无标签处理（0.35）",
                    )


def _restore_unit_labels_stub(previous):
    sys.modules.pop("battle_arena.unit_labels", None)
    if previous is not None:
        sys.modules["battle_arena.unit_labels"] = previous


# ---------------------------------------------------------------- 长虑


def _strategem_damage_channel_available() -> bool:
    """契约 C4（P4 提供）的奇谋伤害提高通道是否已存在。"""

    try:
        from battle_arena import damage_rules
    except ImportError:
        return False
    namespace = vars(damage_rules)
    if "ARENA_STRATEGEM_DAMAGE_UP_STATE_ID" in namespace:
        return True
    for value in namespace.values():
        if isinstance(value, str) and value == "arena_strategem_damage_up":
            return True
        if isinstance(value, (frozenset, set, tuple, list)):
            if "arena_strategem_damage_up" in value:
                return True
        if isinstance(value, dict):
            if "arena_strategem_damage_up" in value:
                return True
    return False


class ChangLuTests(unittest.TestCase):
    """长虑：奇谋伤害 ×1.10（P4 通道）+ 攻心比例相对 ×1.30。"""

    def _config(self, *, chang_lu_def=None, with_skill=True, max_rounds=1):
        library = {"bl_gong_xin": _gong_xin_passive_def()}
        if with_skill:
            library["eq_chang_lu"] = (
                chang_lu_def or _chang_lu_def_without_strategem()
            )
        return _config(
            skill_library=library,
            generals_a=[_general("司甲", speed=140,
                                 skills=["eq_chang_lu"] if with_skill else None,
                                 inherent="bl_gong_xin")],
            generals_b=[_general("乙", speed=100)],
            max_rounds=max_rounds,
        )

    def test_lifesteal_ratio_multiplied_relatively(self) -> None:
        _battle, _report, events = _run(self._config(), seed=4242,
                                        capture_states=True)
        payloads = [
            payload for payload in _applied(events, "strategy_lifesteal")
            if payload.get("owner_id") == "A1"
        ]
        self.assertTrue(payloads, "战前应已施加攻心")
        ratio = payloads[-1]["runtime_params"]["ratio"]
        value = float(ratio["numerator"]) / float(ratio["denominator"])
        self.assertAlmostEqual(
            value, 0.39, places=9,
            msg="攻心比例 = 0.3 × 1.30（相对乘子）",
        )

    def test_lifesteal_ratio_unchanged_without_equipment(self) -> None:
        _battle, _report, events = _run(
            self._config(with_skill=False), seed=4242, capture_states=True
        )
        payloads = [
            payload for payload in _applied(events, "strategy_lifesteal")
            if payload.get("owner_id") == "A1"
        ]
        self.assertTrue(payloads)
        ratio = payloads[-1]["runtime_params"]["ratio"]
        value = float(ratio["numerator"]) / float(ratio["denominator"])
        self.assertAlmostEqual(value, 0.3, places=9)

    @unittest.skipUnless(
        _strategem_damage_channel_available(),
        "arena_strategem_damage_up 通道（P4 / 契约 C4）合并前不可验证",
    )
    def test_strategem_damage_up_state_applied(self) -> None:
        _battle, _report, events = _run(
            self._config(chang_lu_def=copy.deepcopy(DEFS["eq_chang_lu"])),
            seed=4242,
            capture_states=True,
        )
        payloads = [
            payload for payload in _applied(events, "arena_strategem_damage_up")
            if payload.get("owner_id") == "A1"
        ]
        self.assertTrue(payloads, "长虑应施加奇谋伤害提高状态（rate 0.10）")
        self.assertAlmostEqual(
            float(payloads[-1]["runtime_params"]["rate"]), 0.1, places=9
        )


# ---------------------------------------------------------------- 无装备等价


class NoEquipmentParityTests(unittest.TestCase):
    """无装备特技时：带空 equipment_skills 与去掉该字段逐字节一致。"""

    def test_empty_equipment_skills_output_identical(self) -> None:
        config = _config(
            skill_library={
                "xing_yun_bu_yu": copy.deepcopy(XING_YUN_BU_YU_DEF),
            },
            generals_a=[_general("甲", speed=130, skills=[],
                                 inherent="xing_yun_bu_yu")],
            generals_b=[_general("乙", speed=120)],
        )
        without_field = copy.deepcopy(config)
        for team in without_field["teams"]:
            for general in team["generals"]:
                general.pop("equipment_skills", None)
        first = simulate(config, seed=4242)
        second = simulate(without_field, seed=4242)
        self.assertEqual(first.report_text, second.report_text)
        self.assertEqual(first.report_text_simple, second.report_text_simple)
        self.assertEqual(first.winner_team_id, second.winner_team_id)
        self.assertEqual(first.final_troops, second.final_troops)
        self.assertEqual(first.stats, second.stats)


if __name__ == "__main__":
    unittest.main()

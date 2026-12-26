# -*- coding:utf-8 -*-
"""装备特技 P4 批次（5 条）引擎定义测试（v5.35 任务包 P4）。

被测数据：``data/equipment_skill_defs_batch8.json``（祝福 / 锋啸 / 荣光 /
扶危 / 劈风，id / name / description 逐字取自
``data/equipment_skills.json``）。

覆盖：
- 定义文件自检：恰好 5 个 id、元数据逐字一致（``effect.kind`` /
  ``implemented`` 的元数据翻转由第二波统一做，本测试不断言）、全部
  PASSIVE / SELF / activation_chance 1.0 / 单条 PRE_BATTLE_SKILL 触发、
  ``parse_skill_spec`` 逐条可解析、五个 state 动作逐键形状；
- 祝福：受到普通攻击伤害恰好 −10 点（整数直减）；谋略伤害不受影响
  （来源过滤 FLAT_REDUCTION + source_types=NORMAL_ATTACK）；
- 锋啸：我军全体持续伤害 ×0.97（管道取整，断言 <原伤害 且
  |差 − 3%| ≤ 1）；普通攻击伤害逐字节不变（requirement=continuous 过滤）；
- 荣光：``arena_strategy_immunity`` 通道——几率 1.0 探针下谋略伤害免疫
  （损失 0）、兵刃伤害照常（类型过滤）、必中压制免疫（与规避同待遇）、
  本特技定义的几率参数 = 0.04，另以限定种子扫描验证 4% 几率确实会触发；
- 扶危：施疗侧 ``runtime_source_recovery_bonus``——治疗者全部治疗量
  CEIL(量 × 1.06)（429 → 455）；受疗者不加成（方向过滤）；
- 劈风：``arena_activation_up`` + ``prepared_only``——准备战法发动率
  0.5 → 0.53，普通主动战法不受影响；
- 奇谋伤害提高通道（契约 C4）：``arena_strategem_damage_up`` rate 0.10
  时 ``Stage11StateRuntime.resolve_critical`` 的奇谋会心伤害倍率恰好
  ×1.10（2.0 → 2.2），端到端伤害相应提高。

武将专属（马岱）由元数据在穿戴时过滤，定义与测试均用内联替身武将
（甲 / 乙 / 丙），不写武将条件。

测试只读随库数据文件作为参照，战斗配置全部内联，不读写用户数据。
"""

from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.activation_rules import effective_activation_chance  # noqa: E402
from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from battle_arena.damage_rules import (  # noqa: E402
    ARENA_STRATEGEM_DAMAGE_UP_STATE_ID,
    ARENA_STRATEGY_IMMUNITY_STATE_ID,
    StrategemDamageUpParams,
    StrategyImmunityParams,
)
from battle_arena.equipment import load_skills  # noqa: E402
from sgs_v2.battle_core.enums import DamageType  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.stage9_integerization import ExactRatio  # noqa: E402
from sgs_v2.battle_core.stage11_state_runtime import (  # noqa: E402
    Stage11StateRuntime,
)
from sgs_v2.battle_core.skill_definition import SkillType  # noqa: E402
from sgs_v2.battle_core.state_transfer_policy import (  # noqa: E402
    TransferStateLifecycle,
)

DEFS_PATH = ROOT / "data" / "equipment_skill_defs_batch8.json"
DEFS = json.loads(DEFS_PATH.read_text(encoding="utf-8"))
META = load_skills()

EXPECTED_IDS = {
    "eq_zhu_fu",
    "eq_feng_xiao",
    "eq_rong_guang",
    "eq_fu_wei",
    "eq_pi_feng",
}

SEED = 4242


# ---------------------------------------------------------------------------
# 探针战法与内联战斗配置
# ---------------------------------------------------------------------------

def _damage_probe(skill_id, name, skill_type, activation, damage_type,
                  coefficient):
    return {
        "id": skill_id,
        "name": name,
        "type": skill_type,
        "activation_chance": activation,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": damage_type, "coefficient": coefficient},
    }


PROBE_SKILLS = {
    "probe_strategy": _damage_probe(
        "probe_strategy", "探针谋略", "ACTIVE", 1.0, "STRATEGY", 1.0
    ),
    "probe_weapon": _damage_probe(
        "probe_weapon", "探针兵刃", "ACTIVE", 1.0, "WEAPON", 1.0
    ),
    # 锋啸 / 荣光测试垫片：持续伤害（DOT）施加探针。
    "probe_burn": {
        "id": "probe_burn",
        "name": "探针点燃",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "FIXED_ALL_ENEMIES",
        "apply_states": [
            {
                "state_id": "burn",
                "continuous_damage_coefficient": 1.0,
                "duration": 2,
            }
        ],
    },
    # 荣光通道探针：免疫几率 100%（功能断言摆脱概率掷点）。
    "probe_immunity": {
        "id": "probe_immunity",
        "name": "探针谋略免疫",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "arena_strategy_immunity",
                        "target": "SELF",
                        "effect_chance": 1.0,
                        "duration": 99,
                    }
                ],
            }
        ],
    },
    # 荣光「必中压制」探针：攻击方获得必中。
    "probe_sure_hit": {
        "id": "probe_sure_hit",
        "name": "探针必中",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "sure_hit",
                        "target": "SELF",
                        "duration": 99,
                    }
                ],
            }
        ],
    },
    # 奇谋通道垫片：奇谋几率 100% / 奇谋伤害提高 10%。
    "probe_strategy_critical": {
        "id": "probe_strategy_critical",
        "name": "探针奇谋",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "strategy_critical",
                        "target": "SELF",
                        "effect_chance": 1.0,
                        "duration": 99,
                    }
                ],
            }
        ],
    },
    # 兵刃会心垫片（兵刃分支对照用）。
    "probe_critical": {
        "id": "probe_critical",
        "name": "探针会心",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "critical",
                        "target": "SELF",
                        "effect_chance": 1.0,
                        "duration": 99,
                    }
                ],
            }
        ],
    },
    "probe_strategem_up": {
        "id": "probe_strategem_up",
        "name": "探针奇谋伤害提高",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "arena_strategem_damage_up",
                        "target": "SELF",
                        "rate": 0.10,
                        "duration": 99,
                    }
                ],
            }
        ],
    },
    # 扶危功能断言的治疗探针（与 tests/test_recovery_no_attribute.py 同构：
    # 治疗者不受击，治疗量只取决于治疗者固定兵力 10000）。
    "probe_heal_ally": {
        "id": "probe_heal_ally",
        "name": "受击治疗友军",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "DAMAGE_RECEIVED",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "recovery",
                        "target": "SINGLE_RANDOM_ALLY",
                        "source_troops": "CASTER",
                        "heal_coefficient": 1.0,
                    }
                ],
            }
        ],
    },
    "probe_taunt": {
        "id": "probe_taunt",
        "name": "嘲讽探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "taunt",
                        "target": "FIXED_ALL_ENEMIES",
                        "duration": 99,
                        "removable": True,
                    }
                ],
            }
        ],
    },
}

# 劈风发动率探针：准备战法 50% / 普通主动 50%。
PREPARED_PROBES = {
    "probe_prepared": {
        "id": "probe_prepared",
        "name": "探针准备战法",
        "type": "ACTIVE",
        "activation_chance": 0.5,
        "target": "FIXED_ALL_ENEMIES",
        "preparation": "REQUIRED",
        "damage": {"type": "STRATEGY", "coefficient": 1.0},
    },
    "probe_plain": {
        "id": "probe_plain",
        "name": "探针普通主动",
        "type": "ACTIVE",
        "activation_chance": 0.5,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
    },
}


def _general(
    name,
    *,
    position="COMMANDER",
    troops=10000,
    attack=120,
    defense=200,
    speed=130,
    intelligence=100,
    equipment_skills=None,
    inherent_skill=None,
    carried_skills=None,
):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": inherent_skill,
        "carried_skills": list(carried_skills or []),
    }
    if equipment_skills is not None:
        general["equipment_skills"] = list(equipment_skills)
    return general


def _battle_config(*, generals_a, generals_b=None, max_rounds=2,
                   extra_skills=None):
    skill_library = dict(DEFS)
    skill_library.update(PROBE_SKILLS)
    skill_library.update(PREPARED_PROBES)
    if extra_skills:
        skill_library.update(extra_skills)
    return {
        "battle_id": "equipment-skills-batch8-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": generals_a},
            {
                "team_id": "B",
                "generals": generals_b
                or [_general("丙", speed=120)],
            },
        ],
    }


def _build(config, seed=SEED):
    return build_battle(parse_config(config), seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _runtime_for(battle, unit, skill_id):
    for runtime in battle.context.skill_runtimes.values():
        if (
            runtime.owner_id == unit.unit_id
            and runtime.definition.skill_id == skill_id
        ):
            return runtime
    raise AssertionError(f"runtime not found: {skill_id} on {unit.name}")


def _dispatch_equipment_pre_battle(battle, skill_ids):
    """手调派发装备特技的战前触发器（batch4 先例；不 run，供参数断言）。"""
    context = battle.context
    system = battle.systems.skill_trigger_system
    wanted = set(skill_ids)
    for runtime in list(context.skill_runtimes.values()):
        if runtime.definition.skill_id in wanted:
            system.on_pre_battle_skill(context, runtime)


def _effective_params(battle, unit, state_id):
    policy = battle.systems.state_effectiveness_policy
    return [
        instance.runtime_params
        for instance in policy.effective_instances(
            battle.context, unit.unit_id, state_id
        )
    ]


def _troop_loss_of(battle, unit_name):
    """该单位全程实际损兵（初始兵力 − 结束兵力，负值按 0 截断）。"""

    unit = _unit(battle, unit_name)
    return max(0, unit.max_troops - unit.troops)


# ---------------------------------------------------------------------------
# 定义文件自检
# ---------------------------------------------------------------------------

class DefsFileTests(unittest.TestCase):
    """恰好 5 个 id、元数据逐字一致、PASSIVE 形状、逐条可解析。"""

    def test_exactly_expected_ids(self) -> None:
        self.assertEqual(set(DEFS), EXPECTED_IDS)

    def test_name_description_id_match_metadata_verbatim(self) -> None:
        for skill_id in sorted(EXPECTED_IDS):
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            self.assertEqual(DEFS[skill_id]["id"], skill_id)
            self.assertEqual(DEFS[skill_id]["name"], entry["name"])
            self.assertEqual(DEFS[skill_id]["description"], entry["description"])

    def test_trigger_shapes(self) -> None:
        for skill_id in sorted(EXPECTED_IDS):
            definition = DEFS[skill_id]
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            self.assertEqual(definition["activation_chance"], 1.0, skill_id)
            triggers = definition["triggers"]
            self.assertEqual(len(triggers), 1, skill_id)
            self.assertEqual(triggers[0]["event"], "PRE_BATTLE_SKILL", skill_id)
            self.assertEqual(triggers[0]["chance"], 1.0, skill_id)
            self.assertEqual(len(triggers[0]["actions"]), 1, skill_id)
            self.assertEqual(triggers[0]["actions"][0]["type"], "state", skill_id)

    def test_state_action_shapes(self) -> None:
        self.assertEqual(
            DEFS["eq_zhu_fu"]["triggers"][0]["actions"][0],
            {
                "type": "state",
                "state_id": "arena_flat_reduction",
                "target": "SELF",
                "amount": 10,
                "duration": 99,
            },
        )
        self.assertEqual(
            DEFS["eq_feng_xiao"]["triggers"][0]["actions"][0],
            {
                "type": "state",
                "state_id": "arena_incoming_down",
                "target": "FIXED_ALL_TEAM",
                "rate": 0.03,
                "requirement": "continuous",
                "duration": 99,
            },
        )
        self.assertEqual(
            DEFS["eq_rong_guang"]["triggers"][0]["actions"][0],
            {
                "type": "state",
                "state_id": "arena_strategy_immunity",
                "target": "SELF",
                "effect_chance": 0.04,
                "duration": 99,
            },
        )
        self.assertEqual(
            DEFS["eq_fu_wei"]["triggers"][0]["actions"][0],
            {
                "type": "state",
                "state_id": "runtime_source_recovery_bonus",
                "target": "SELF",
                "rate": 0.06,
                "duration": 99,
            },
        )
        self.assertEqual(
            DEFS["eq_pi_feng"]["triggers"][0]["actions"][0],
            {
                "type": "state",
                "state_id": "arena_activation_up",
                "target": "SELF",
                "rate": 0.03,
                "skill_type": "ACTIVE",
                "prepared_only": True,
                "duration": 99,
            },
        )

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in sorted(EXPECTED_IDS):
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")


# ---------------------------------------------------------------------------
# 祝福：普通攻击来源固定减 10 点
# ---------------------------------------------------------------------------

class ZhuFuTests(unittest.TestCase):
    """受到普通攻击伤害 −10；谋略伤害不受影响。"""

    def _loss(self, skill_ids, *, inherent_skill=None, carried=None,
              rounds=1):
        config = _battle_config(
            generals_a=[_general("甲", equipment_skills=skill_ids)],
            generals_b=[_general("丙", speed=120, attack=400,
                                 inherent_skill=inherent_skill,
                                 carried_skills=carried)],
            max_rounds=rounds,
        )
        battle = _build(config)
        battle.run()
        return _troop_loss_of(battle, "甲")

    def test_normal_attack_loss_reduced_by_exactly_ten(self) -> None:
        # 单回合单次普攻：整数直减恰好 10 点。
        without = self._loss([])
        with_skill = self._loss(["eq_zhu_fu"])
        self.assertGreater(without, 10, "基线伤害应大于 10 点")
        self.assertEqual(without - with_skill, 10)

    def test_strategy_damage_unaffected(self) -> None:
        # 丙普攻 + 谋略探针：祝福只减普攻份额（仍恰好 10 点），
        # 谋略份额原样结算（对照无祝福时损兵更大）。
        normal_only = self._loss(["eq_zhu_fu"])
        without = self._loss([], inherent_skill="probe_strategy")
        with_skill = self._loss(["eq_zhu_fu"], inherent_skill="probe_strategy")
        self.assertGreater(without, normal_only + 10, "谋略份额应存在")
        self.assertEqual(without - with_skill, 10)

    def test_state_params(self) -> None:
        from battle_arena.damage_rules import (
            ARENA_FLAT_REDUCTION_STATE_ID,
            FlatReductionParams,
        )

        battle = _build(
            _battle_config(
                generals_a=[_general("甲", equipment_skills=["eq_zhu_fu"])]
            )
        )
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_zhu_fu"])
        params_list = _effective_params(battle, holder, ARENA_FLAT_REDUCTION_STATE_ID)
        self.assertEqual(len(params_list), 1)
        self.assertIsInstance(params_list[0], FlatReductionParams)
        self.assertEqual(params_list[0].amount, 10)


class FengXiaoTests(unittest.TestCase):
    """DOT 伤害 ×0.97；普通攻击伤害不变。"""

    def _loss(self, skill_ids, *, attacker_inherent="probe_burn", rounds=3):
        config = _battle_config(
            generals_a=[_general("甲", equipment_skills=skill_ids)],
            generals_b=[_general("丙", speed=120,
                                 inherent_skill=attacker_inherent)],
            max_rounds=rounds,
        )
        battle = _build(config)
        battle.run()
        return _troop_loss_of(battle, "甲")

    def test_dot_damage_reduced_by_three_percent(self) -> None:
        # 三局分解：普攻份额 N（无 burn 探针；施加探针不掷骰，三局普攻
        # 逐字节一致）→ DOT 份额 D = without − N、D' = with − N。
        normal_only = self._loss([], attacker_inherent=None)
        without = self._loss([])
        with_skill = self._loss(["eq_feng_xiao"])
        dot_share = without - normal_only
        dot_share_reduced = with_skill - normal_only
        self.assertGreater(dot_share, 0)
        self.assertLess(dot_share_reduced, dot_share)
        # 0.97 进普通减伤池（保底伤不减、逐跳取整）：降幅落在
        # [3% − 1% − 2 点, 3% + 1% + 2 点] 区间内。
        tolerance = dot_share * 0.01 + 2.0
        self.assertLessEqual(
            abs(dot_share_reduced - dot_share * 0.97), tolerance
        )

    def test_normal_attack_damage_exactly_unchanged(self) -> None:
        # requirement=continuous：普攻（NORMAL_ATTACK 来源）不匹配。
        without = self._loss_normal()
        with_skill = self._loss_normal(["eq_feng_xiao"])
        self.assertGreater(without, 0)
        self.assertEqual(without, with_skill)

    def _loss_normal(self, skill_ids=()):
        config = _battle_config(
            generals_a=[_general("甲", equipment_skills=list(skill_ids))],
            generals_b=[_general("丙", speed=120, attack=400)],
            max_rounds=2,
        )
        battle = _build(config)
        battle.run()
        return _troop_loss_of(battle, "甲")

    def test_state_params_team_scope(self) -> None:
        battle = _build(
            _battle_config(
                generals_a=[
                    _general("甲", equipment_skills=["eq_feng_xiao"]),
                    _general("乙", position="DEPUTY_1", speed=100),
                ],
                max_rounds=1,
            )
        )
        _dispatch_equipment_pre_battle(battle, ["eq_feng_xiao"])
        holder = _unit(battle, "甲")
        mate = _unit(battle, "乙")
        for unit in (holder, mate):
            params_list = _effective_params(
                battle, unit, "arena_incoming_down"
            )
            self.assertEqual(len(params_list), 1, unit.name)
            self.assertAlmostEqual(params_list[0].rate, 0.03, places=9)
            self.assertEqual(params_list[0].requirement, "continuous")


class RongGuangTests(unittest.TestCase):
    """arena_strategy_immunity 通道 + 定义几率 0.04。"""

    def _loss(self, *, holder_skills, attacker_inherent=None,
              carried=None, seed=SEED):
        config = _battle_config(
            generals_a=[_general(
                "甲",
                equipment_skills=holder_skills,
            )],
            generals_b=[_general(
                "丙", speed=120, attack=400, inherent_skill=attacker_inherent,
                carried_skills=carried,
            )],
            max_rounds=2,
        )
        battle = _build(config, seed=seed)
        battle.run()
        return _troop_loss_of(battle, "甲")

    # 探针垫片挂在装备槽（equipment_skills 也走 skill_library 解析）。
    def test_full_immunity_blocks_strategy_damage(self) -> None:
        # 几率 1.0 探针：谋略份额被免疫——损兵回落到普攻份额附近
        # （免疫跳过伤害掷点，普攻份额允许 ±5% 随机浮动）。
        normal_only = self._loss(holder_skills=[])
        baseline = self._loss(holder_skills=[], carried=["probe_strategy"])
        immune = self._loss(
            holder_skills=["probe_immunity"], carried=["probe_strategy"],
        )
        strategy_share = baseline - normal_only
        self.assertGreater(strategy_share, 100)
        self.assertLess(immune, baseline - strategy_share * 0.9)

    def test_sure_hit_suppresses_immunity(self) -> None:
        # 与规避同待遇：攻击方必中时免疫不掷点——与无免疫基线逐字节一致。
        baseline = self._loss(
            holder_skills=[], attacker_inherent="probe_sure_hit",
            carried=["probe_strategy"],
        )
        suppressed = self._loss(
            holder_skills=["probe_immunity"],
            attacker_inherent="probe_sure_hit",
            carried=["probe_strategy"],
        )
        self.assertGreater(baseline, 0)
        self.assertEqual(suppressed, baseline)

    def test_weapon_damage_not_immune(self) -> None:
        # 类型过滤：免疫几率 1.0 时兵刃伤害照常结算。
        loss = self._loss(
            holder_skills=["probe_immunity"], carried=["probe_weapon"],
        )
        self.assertGreater(loss, 0)

    def test_definition_chance_param_is_four_percent(self) -> None:
        battle = _build(
            _battle_config(
                generals_a=[_general("甲", equipment_skills=["eq_rong_guang"])],
                max_rounds=1,
            )
        )
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_rong_guang"])
        params_list = _effective_params(
            battle, holder, ARENA_STRATEGY_IMMUNITY_STATE_ID
        )
        self.assertEqual(len(params_list), 1)
        self.assertIsInstance(params_list[0], StrategyImmunityParams)
        self.assertAlmostEqual(params_list[0].chance, 0.04, places=9)

    def test_four_percent_chance_actually_fires(self) -> None:
        # 真实定义（4%）：扫描种子，找「免疫使谋略份额消失」的种子。
        # 每种子两局（带免疫 / 基线），3% 余量判据；300 个种子至少
        # 命中一次（4%/2次谋略判定，P(全不中) ≈ 4e-6）。
        firing = []
        for seed in range(300):
            baseline = self._loss(
                holder_skills=[], carried=["probe_strategy"], seed=seed,
            )
            immune = self._loss(
                holder_skills=["eq_rong_guang"], carried=["probe_strategy"],
                seed=seed,
            )
            if immune < baseline - max(3, baseline * 0.03):
                firing.append(seed)
                break
        self.assertTrue(firing, "4% 几率在 300 个种子内应至少触发一次")


class FuWeiTests(unittest.TestCase):
    """施疗侧 runtime_source_recovery_bonus：治疗量 CEIL(量 × 1.06)。"""

    def _heals(self, skill_ids):
        config = _battle_config(
            generals_a=[
                _general(
                    "甲",
                    equipment_skills=skill_ids,
                    inherent_skill="probe_heal_ally",
                ),
                _general("乙", position="DEPUTY_1", speed=90,
                         inherent_skill="probe_taunt"),
            ],
            generals_b=[_general("丙", speed=120, attack=2500, troops=30000)],
            max_rounds=2,
        )
        battle = _build(config)
        heals: list[int] = []

        def on_recovered(event) -> None:
            payload = event.payload or {}
            if payload.get("source_skill_id") != "probe_heal_ally":
                return
            amount = int(payload.get("actual_recovery", 0) or 0)
            if amount > 0:
                heals.append(amount)

        battle.context.event_bus.subscribe(
            EventType.TROOPS_RECOVERED, on_recovered
        )
        battle.run()
        return heals

    def test_heal_amounts_multiplied_by_1_06(self) -> None:
        base = math.ceil(math.ceil(429 * 1.0) * 1.0)  # 429 = 兵力回复(10000)
        expected_without = [base] * 5
        expected_with = [math.ceil(base * 1.06)] * 5
        without = self._heals([])
        with_skill = self._heals(["eq_fu_wei"])
        self.assertEqual(without, expected_without)
        self.assertEqual(with_skill, expected_with)
        self.assertNotEqual(without, with_skill)

    def test_state_params_exact_ratio(self) -> None:
        battle = _build(
            _battle_config(
                generals_a=[_general("甲", equipment_skills=["eq_fu_wei"])],
                max_rounds=1,
            )
        )
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["eq_fu_wei"])
        params_list = _effective_params(
            battle, holder, "runtime_source_recovery_bonus"
        )
        self.assertEqual(len(params_list), 1)
        self.assertEqual(params_list[0].rate, ExactRatio(3, 50))


# ---------------------------------------------------------------------------
# 劈风：准备战法发动率 +3 个百分点
# ---------------------------------------------------------------------------

class PiFengTests(unittest.TestCase):
    """prepared_only 过滤：准备战法 0.5 → 0.53，普通主动不变。"""

    def _chances(self, skill_ids):
        config = _battle_config(
            generals_a=[_general(
                "甲",
                equipment_skills=skill_ids,
                inherent_skill="probe_prepared",
                carried_skills=["probe_plain"],
            )],
            max_rounds=1,
        )
        battle = _build(config)
        holder = _unit(battle, "甲")
        if skill_ids:
            _dispatch_equipment_pre_battle(battle, skill_ids)
        readings = {}
        for skill_id in ("probe_prepared", "probe_plain"):
            runtime = _runtime_for(battle, holder, skill_id)
            readings[skill_id] = effective_activation_chance(
                battle.context, battle.systems, runtime
            )
        return battle, holder, readings

    def test_prepared_skill_activation_up_three_points(self) -> None:
        _, _, base = self._chances([])
        self.assertAlmostEqual(base["probe_prepared"], 0.5, places=9)
        self.assertAlmostEqual(base["probe_plain"], 0.5, places=9)
        _, _, with_skill = self._chances(["eq_pi_feng"])
        self.assertAlmostEqual(with_skill["probe_prepared"], 0.53, places=9)
        self.assertAlmostEqual(with_skill["probe_plain"], 0.5, places=9)

    def test_state_params_prepared_only(self) -> None:
        battle, holder, _ = self._chances(["eq_pi_feng"])
        params_list = _effective_params(
            battle, holder, "arena_activation_up"
        )
        self.assertEqual(len(params_list), 1)
        params = params_list[0]
        self.assertAlmostEqual(params.rate, 0.03, places=9)
        self.assertEqual(params.skill_type, SkillType.ACTIVE)
        self.assertTrue(params.prepared_only)


# ---------------------------------------------------------------------------
# 奇谋伤害提高通道（契约 C4）
# ---------------------------------------------------------------------------

class StrategemDamageUpTests(unittest.TestCase):
    """arena_strategem_damage_up：奇谋会心伤害倍率恰好 ×(1 + rate)。"""

    def _crit_bonus(self, *, with_up: bool) -> float:
        config = _battle_config(
            generals_a=[_general(
                "甲",
                inherent_skill="probe_strategy_critical",
                carried_skills=(["probe_strategem_up"] if with_up else []),
            )],
            max_rounds=1,
        )
        battle = _build(config)
        caster = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(
            battle, ["probe_strategy_critical", "probe_strategem_up"]
        )
        runtime = Stage11StateRuntime(
            TransferStateLifecycle(),
            battle.systems.state_effectiveness_policy,
        )
        outcome = runtime.resolve_critical(
            battle.context,
            source_id=caster.unit_id,
            damage_type=DamageType.STRATEGY,
        )
        self.assertTrue(outcome.triggered)
        return outcome.bonus

    def test_strategem_critical_bonus_times_1_10(self) -> None:
        bonus_without = self._crit_bonus(with_up=False)
        bonus_with = self._crit_bonus(with_up=True)
        # 引擎口径：resolve_critical 返回的 bonus 是「额外乘数」，
        # 1.0 = 基础 +100%（伤害 ×2）； bonus 1.1 ⟺ 伤害 ×2.2。
        self.assertAlmostEqual(bonus_without, 1.0, places=9)
        # 契约 C4：rate 0.10 → 奇谋会心伤害恰好 ×1.10。
        self.assertAlmostEqual(bonus_with, 1.1, places=9)
        self.assertAlmostEqual(bonus_with / bonus_without, 1.10, places=9)

    def test_weapon_critical_not_affected(self) -> None:
        # 兵刃会心分支不读该状态：WEAPON 会心 bonus 维持 1.0（伤害 ×2）。
        config = _battle_config(
            generals_a=[_general(
                "甲",
                inherent_skill="probe_critical",
                carried_skills=["probe_strategem_up"],
            )],
            max_rounds=1,
        )
        battle = _build(config)
        caster = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(
            battle, ["probe_critical", "probe_strategem_up"]
        )
        runtime = Stage11StateRuntime(
            TransferStateLifecycle(),
            battle.systems.state_effectiveness_policy,
        )
        outcome = runtime.resolve_critical(
            battle.context,
            source_id=caster.unit_id,
            damage_type=DamageType.WEAPON,
        )
        self.assertTrue(outcome.triggered)
        self.assertAlmostEqual(outcome.bonus, 1.0, places=9)

    def test_end_to_end_damage_increases(self) -> None:
        def run(*, with_up: bool) -> int:
            carried = ["probe_strategy_critical"]
            if with_up:
                carried.append("probe_strategem_up")
            config = _battle_config(
                generals_a=[_general(
                    "乙",
                    speed=100,
                    inherent_skill="probe_strategy",
                    carried_skills=carried,
                )],
                generals_b=[_general("丙", speed=120, attack=400)],
                max_rounds=2,
            )
            battle = _build(config)
            battle.run()
            return _troop_loss_of(battle, "丙")

        without = run(with_up=False)
        with_up = run(with_up=True)
        self.assertGreater(without, 0)
        # 总损兵 = 普攻份额 N + 谋略会心份额 2.0S → 2.2S：
        # N 不放大 ⟹ with_up 严格落在 (without, without × 1.1] 内。
        self.assertGreater(with_up, without)
        self.assertLess(with_up, without * 1.1 + 1.0)

    def test_state_params(self) -> None:
        battle = _build(
            _battle_config(
                generals_a=[_general(
                    "甲", inherent_skill="probe_strategem_up"
                )],
                max_rounds=1,
            )
        )
        holder = _unit(battle, "甲")
        _dispatch_equipment_pre_battle(battle, ["probe_strategem_up"])
        params_list = _effective_params(
            battle, holder, ARENA_STRATEGEM_DAMAGE_UP_STATE_ID
        )
        self.assertEqual(len(params_list), 1)
        self.assertIsInstance(params_list[0], StrategemDamageUpParams)
        self.assertAlmostEqual(params_list[0].rate, 0.10, places=9)


if __name__ == "__main__":
    unittest.main()

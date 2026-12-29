# -*- coding:utf-8 -*-
"""v5.38 进阶加成补全（P2 任务包）：有效进阶数 × 进阶增减伤 / 治疗加成。

口径（v5.38 计划 R3–R6，用户原话见计划 §1）：
- **R3** 所有按回复率计算的回复都乘进阶系数：
  H = CEIL((兵力回复 + 影响属性值) × 回复系数 × (1 + n × 0.02))，
  n = 治疗来源武将（施加该治疗效果的武将）的有效进阶数。
  本包补齐框架四处缺口：``action_executor._execute_recovery``（recovery
  动作）、``skill_trigger_system`` 行动开始伤害分支回血 / 锦囊主将治疗 /
  回元累计受击回血；固定数值回复（``amount``）与按伤害比例回复不走回复
  率公式，回归锁定不变。
- **R4** 有效进阶数 n = 进阶数 + 典藏 +1 + 动态 +1（上限 7），用于且仅用于
  进阶增伤、进阶减伤、治疗加成；持续伤害施加时冻结的进阶同样取有效进阶数。
- **R5** 战法里声明的 ``ADVANCEMENT`` 来源加成仍只读进阶数本身，典藏 /
  动态不计入（回归锁定）。
- **R6** ``advancement_stars`` 本身仍限定 0–5。

数值断言全部为实跑提取：治疗类断言用事件流（DAMAGE_DEALT 的
``target_remaining_troops`` + TROOPS_RECOVERED 的 ``base_recovery`` /
``actual_recovery``）重建治疗触发时刻的兵力，再按文档公式算期望；伤害类
断言用 ``scaled_damage``（乘区落在其上、浮动之前）跨同种子对局精确比较。
测试只读随库数据文件（``data/skills.json`` 的真实战法百战无怯 / 垒实迎击 /
击其惰归与 ``data/equipment_skill_defs_batch7.json`` 的回元），进阶 / 典藏 /
动态全部内联固定，不依赖用户本地 ``general_data.json`` 的易变字段。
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

from battle_arena import build_battle  # noqa: E402
from battle_arena.activation_rules import (  # noqa: E402
    ACTIVATION_CHANCE_BONUS_KEY,
    SKIN_FLAGS_KEY,
    effective_activation_chance,
)
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from sgs_v2.battle_core.damage_system import DamageSystem  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402
from sgs_v2.battle_core.stage10_state_params import (  # noqa: E402
    FrozenSourceFormulaFacts,
)
from sgs_v2.battle_core.stage9_integerization import ExactRatio  # noqa: E402
from sgs_v2.battle_core.treatment_formula import (  # noqa: E402
    TreatmentFormulaSystem,
)
from sgs_v2.battle_core.unit import (  # noqa: E402
    UnitRuntime,
    effective_advancement_stars,
)

SEED = 20261227
_FORMULA = TreatmentFormulaSystem()


def _troop_recovery(troops: int) -> int:
    return _FORMULA.troop_recovery(troops)


def _expected_heal(
    *,
    troops: int,
    coefficient: float,
    mult: float,
    attribute: float = 0.0,
) -> int:
    """文档公式：CEIL((兵力回复 + 影响属性值) × 回复系数 × (1 + n×0.02))。"""

    raw = (_troop_recovery(troops) + attribute) * coefficient * mult
    return math.ceil(raw)


def _mult(*, advancement: int = 0, collection: bool = False, dynamic: bool = False) -> float:
    return 1.0 + 0.02 * (
        advancement + int(collection) + int(dynamic)
    )


class _HealRecorder:
    """收集 TROOPS_RECOVERED 行（>0 才有事件）并精确还原「治疗触发时刻兵力」。

    事件发布时机：伤害先落地（``apply_damage``）→ 受击类触发器派发（治疗
    公式在此读目标当前兵力）→ 引擎结算后发布 TROOPS_RECOVERED。因此事件
    处理当下 ``unit.troops − actual_recovery`` 恰为该次治疗公式读到的兵力
    （本次回复之前、触发伤害之后）。``source_troops: CASTER`` 且施法者
    不受击时施法者兵力恒为初始值，由断言方直接给定。
    """

    def __init__(self, battle, *, skill_id: str | None = None) -> None:
        self.rows: list[dict] = []
        self._skill_id = skill_id
        self._battle = battle
        battle.context.event_bus.subscribe(
            EventType.TROOPS_RECOVERED, self._on_heal
        )

    def _on_heal(self, event) -> None:
        payload = event.payload or {}
        if self._skill_id is not None and payload.get("source_skill_id") != self._skill_id:
            return
        target_id = payload.get("target_id") or event.target_id
        actual = int(payload.get("actual_recovery", 0) or 0)
        troops_at_trigger = None
        unit = self._battle.context.units.get(target_id) if target_id else None
        if unit is not None:
            troops_at_trigger = int(unit.troops) - actual
        self.rows.append(
            {
                "skill_id": payload.get("source_skill_id"),
                "source_id": payload.get("source_id"),
                "target_id": target_id,
                "base_recovery": int(payload.get("base_recovery", 0) or 0),
                "actual_recovery": actual,
                "troops_at_trigger": troops_at_trigger,
            }
        )


class _DamageRecorder:
    """收集 DAMAGE_DEALT 行（按来源战法 / 状态过滤）。"""

    def __init__(self, battle, *, skill_id: str | None = None) -> None:
        self.rows: list[dict] = []
        self._skill_id = skill_id
        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, self._on_damage)

    def _on_damage(self, event) -> None:
        payload = dict(event.payload or {})
        if self._skill_id is not None and payload.get("source_skill_id") != self._skill_id:
            return
        payload["_target_id"] = event.target_id
        self.rows.append(payload)


# ---------------------------------------------------------------------------
# 1. UnitRuntime.effective_advancement_stars 与鸭子兼容函数
# ---------------------------------------------------------------------------


class EffectiveAdvancementTests(unittest.TestCase):
    """有效进阶数：进阶数 + 典藏 +1 + 动态 +1，上限 7；进阶数本身 0–5 不变。"""

    @staticmethod
    def _unit(**kwargs) -> UnitRuntime:
        return UnitRuntime(
            "u", "甲", "t0", 1000, 1000, 100, 100, 100, **kwargs
        )

    def test_stars_plus_skins_capped_at_seven(self) -> None:
        self.assertEqual(self._unit(advancement_stars=5, collection_skin=True,
                                    dynamic_skin=True).effective_advancement_stars, 7)
        self.assertEqual(self._unit(advancement_stars=3,
                                    collection_skin=True).effective_advancement_stars, 4)
        self.assertEqual(self._unit(advancement_stars=5).effective_advancement_stars, 5)
        self.assertEqual(self._unit().effective_advancement_stars, 0)

    def test_stars_validation_unchanged(self) -> None:
        with self.assertRaises(ValueError):
            self._unit(advancement_stars=6)
        with self.assertRaises(TypeError):
            self._unit(advancement_stars=True)
        with self.assertRaises(TypeError):
            self._unit(collection_skin="yes")
        with self.assertRaises(TypeError):
            self._unit(dynamic_skin=1)

    def test_duck_objects_fall_back_to_stars(self) -> None:
        class Duck:
            advancement_stars = 3

        self.assertEqual(effective_advancement_stars(Duck()), 3)
        self.assertEqual(effective_advancement_stars(None), 0)
        unit = self._unit(advancement_stars=2, dynamic_skin=True)
        self.assertEqual(effective_advancement_stars(unit), 3)

    def test_builder_passes_skin_flags(self) -> None:
        config = parse_config(
            {
                "max_rounds": 1,
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                                "intelligence": 100,
                                "advancement": 3,
                                "collection_skin": True,
                                "dynamic_skin": True,
                            }
                        ],
                    },
                    {
                        "team_id": "B",
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 5000,
                                "attack": 100,
                                "defense": 100,
                                "speed": 100,
                                "intelligence": 100,
                            }
                        ],
                    },
                ],
            }
        )
        battle = build_battle(config, seed=1)
        unit = battle.context.get_unit("A1")
        self.assertEqual(unit.advancement_stars, 3)
        self.assertTrue(unit.collection_skin)
        self.assertTrue(unit.dynamic_skin)
        self.assertEqual(unit.effective_advancement_stars, 5)
        # metadata 键照旧（战法来源加成 R5 继续走它）。
        self.assertEqual(battle.context.metadata[SKIN_FLAGS_KEY]["A1"], (True, True))
        plain = battle.context.get_unit("B1")
        self.assertFalse(plain.collection_skin)
        self.assertFalse(plain.dynamic_skin)
        self.assertEqual(plain.effective_advancement_stars, 0)


# ---------------------------------------------------------------------------
# 2. 框架 recovery 动作 × 有效进阶数（action_executor._execute_recovery）
# ---------------------------------------------------------------------------


class RecoveryActionAdvancementTests(unittest.TestCase):
    """直接回复动作：回复率公式带 (1 + n×0.02)，n = 施法者有效进阶数。"""

    COEFFICIENT = 2.0
    TROOPS = 10000

    @staticmethod
    def _taunt_probe() -> dict:
        return {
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
        }

    @classmethod
    def _heal_probe(cls, *, attribute=None, bonus=None, source_troops=None,
                    target="SINGLE_RANDOM_ALLY") -> dict:
        action = {
            "type": "recovery",
            "target": target,
            "heal_coefficient": cls.COEFFICIENT,
        }
        if attribute is not None:
            action["attribute"] = attribute
        if bonus is not None:
            action["coefficient_bonus"] = bonus
        if source_troops is not None:
            action["source_troops"] = source_troops
        return {
            "id": "probe_heal",
            "name": "受击治疗探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {"event": "DAMAGE_RECEIVED", "chance": 1.0, "actions": [action]}
            ],
        }

    @classmethod
    def _battle(
        cls,
        *,
        advancement=0,
        collection=False,
        dynamic=False,
        attribute=None,
        bonus=None,
        source_troops=None,
        caster_skins_on_target=None,
        rounds=2,
    ):
        """甲（施法者，永不受击）+ 丙（被嘲讽承伤的队友）对乙（高攻）。

        - 默认：丙带嘲讽探针引火，回复量只随施法者进阶 / 典藏 / 动态变化；
        - ``caster_skins_on_target``：给丙（回复目标 / source_troops 读取方）
          单独设置进阶与皮肤，锁定「进阶读施法者、兵力读谁照旧」的拆分。
        """

        caster = {
            "name": "甲",
            "position": "COMMANDER",
            "troops": cls.TROOPS,
            "attack": 120,
            "defense": 200,
            "speed": 130,
            "intelligence": 100,
            "level": 50,
            "troop_type": "CAVALRY",
            "advancement": advancement,
            "collection_skin": collection,
            "dynamic_skin": dynamic,
            "inherent_skill": "probe_heal",
            "carried_skills": [],
        }
        tank_extra = {"inherent_skill": "probe_taunt", "carried_skills": []}
        if caster_skins_on_target is not None:
            tank_extra["advancement"] = caster_skins_on_target["advancement"]
            tank_extra["collection_skin"] = caster_skins_on_target.get(
                "collection", False
            )
            tank_extra["dynamic_skin"] = caster_skins_on_target.get(
                "dynamic", False
            )
        tank = {
            "name": "丙",
            "position": "DEPUTY_1",
            "troops": 30000,
            "attack": 120,
            "defense": 200,
            "speed": 90,
            "intelligence": 100,
            "level": 50,
            "troop_type": "CAVALRY",
            **tank_extra,
        }
        attacker = {
            "name": "乙",
            "position": "COMMANDER",
            "troops": 10000,
            "attack": 2500,
            "defense": 200,
            "speed": 120,
            "intelligence": 100,
            "level": 50,
            "troop_type": "CAVALRY",
            "carried_skills": [],
        }
        library = {
            "probe_heal": cls._heal_probe(
                attribute=attribute, bonus=bonus, source_troops=source_troops
            ),
            "probe_taunt": cls._taunt_probe(),
        }
        config = parse_config(
            {
                "battle_id": "v538-recovery-advancement-test",
                "max_rounds": rounds,
                "skill_library": library,
                "teams": [
                    {"team_id": "A", "generals": [caster, tank]},
                    {"team_id": "B", "generals": [attacker]},
                ],
            }
        )
        battle = build_battle(config, seed=SEED)
        recorder = _HealRecorder(battle, skill_id="probe_heal")
        return battle, recorder

    def _assert_heals_match(
        self,
        rows,
        *,
        mult,
        attribute=0.0,
        extra_rate=None,
        troops_source="CASTER",
        caster_troops=None,
    ):
        self.assertTrue(rows, "应至少出现一次回复行")
        for row in rows:
            if troops_source == "CASTER":
                troops = caster_troops
            else:
                troops = row["troops_at_trigger"]
                self.assertIsNotNone(troops)
            rate = self.COEFFICIENT if extra_rate is None else extra_rate(row)
            expected = _expected_heal(
                troops=troops, coefficient=rate, mult=mult, attribute=attribute
            )
            self.assertEqual(
                row["base_recovery"],
                expected,
                f"回复行 {row} 应 = CEIL(兵力回复({troops}) × {rate} × {mult})",
            )
            # 名义回复是公式输出（乘区证据）；实际回复按伤兵池截断。
            self.assertGreater(row["actual_recovery"], 0)
            self.assertLessEqual(row["actual_recovery"], row["base_recovery"])

    def test_direct_recovery_scales_with_advancement(self) -> None:
        battle0, rows0 = self._battle(advancement=0)
        battle0.run()
        self._assert_heals_match(
            rows0.rows,
            mult=_mult(advancement=0),
            caster_troops=self.TROOPS,
        )
        battle3, rows3 = self._battle(advancement=3)
        battle3.run()
        self._assert_heals_match(
            rows3.rows,
            mult=_mult(advancement=3),
            caster_troops=self.TROOPS,
        )
        # 两局的首行回复量应严格不同（×1.00 vs ×1.06）。
        self.assertNotEqual(
            rows0.rows[0]["base_recovery"],
            rows3.rows[0]["base_recovery"],
        )

    def test_direct_recovery_scales_with_skins(self) -> None:
        battle, rows = self._battle(
            advancement=5, collection=True, dynamic=True
        )
        battle.run()
        # 有效进阶数封顶 7（进阶 5 + 典藏 + 动态）。
        self._assert_heals_match(
            rows.rows,
            mult=_mult(advancement=5, collection=True, dynamic=True),
            caster_troops=self.TROOPS,
        )
        self.assertEqual(rows.rows[0]["base_recovery"], _expected_heal(
            troops=self.TROOPS,
            coefficient=self.COEFFICIENT,
            mult=1.14,
        ))

    def test_direct_recovery_with_attribute(self) -> None:
        # 影响属性项与进阶系数是两个独立因子：智力项 100 不被乘区吞掉。
        for advancement in (0, 3):
            battle, rows = self._battle(
                advancement=advancement, attribute="INTELLIGENCE"
            )
            battle.run()
            self._assert_heals_match(
                rows.rows,
                mult=_mult(advancement=advancement),
                attribute=100.0,
                caster_troops=self.TROOPS,
            )

    def test_direct_recovery_with_coefficient_bonus(self) -> None:
        # coefficient_bonus（ troops_lost 即时量，读被治疗者）叠加后仍乘进阶。
        bonus = {
            "meter": "troops_lost",
            "scope": "TARGET",
            "per_unit": 0.0002,
        }
        max_troops = 30000
        for advancement in (0, 3):
            battle, rows = self._battle(
                advancement=advancement, bonus=bonus
            )
            battle.run()

            def extra_rate(row, _max=max_troops):
                lost = _max - row["troops_at_trigger"]
                return self.COEFFICIENT + 0.0002 * lost

            self._assert_heals_match(
                rows.rows,
                mult=_mult(advancement=advancement),
                extra_rate=extra_rate,
                caster_troops=self.TROOPS,
            )

    def test_source_troops_target_reads_target_advancement_reads_caster(self) -> None:
        # source_troops=TARGET：兵力读被治疗者（丙）；进阶仍读施法者（甲）——
        # 丙另开进阶 5 + 典藏 + 动态（有效 7）也不影响乘区。
        battle, rows = self._battle(
            advancement=3,
            source_troops="TARGET",
            caster_skins_on_target={
                "advancement": 5,
                "collection": True,
                "dynamic": True,
            },
        )
        battle.run()
        self._assert_heals_match(
            rows.rows,
            mult=_mult(advancement=3),
            troops_source="TARGET",
        )

    def test_fixed_amount_recovery_ignores_advancement(self) -> None:
        # 固定数值回复（amount）不走回复率公式：进阶 0 / 3 回复量一致。
        amounts = []
        for advancement in (0, 3):
            action = {"type": "recovery", "target": "SINGLE_RANDOM_ALLY",
                      "amount": 500}
            library = {
                "probe_heal": {
                    "id": "probe_heal",
                    "name": "固定回复探针",
                    "type": "PASSIVE",
                    "target": "SELF",
                    "triggers": [
                        {"event": "DAMAGE_RECEIVED", "chance": 1.0,
                         "actions": [action]}
                    ],
                },
                "probe_taunt": self._taunt_probe(),
            }
            caster = {
                "name": "甲", "position": "COMMANDER", "troops": self.TROOPS,
                "attack": 120, "defense": 200, "speed": 130, "intelligence": 100,
                "level": 50, "advancement": advancement,
                "inherent_skill": "probe_heal", "carried_skills": [],
            }
            tank = {
                "name": "丙", "position": "DEPUTY_1", "troops": 30000,
                "attack": 120, "defense": 200, "speed": 90, "intelligence": 100,
                "level": 50, "inherent_skill": "probe_taunt",
                "carried_skills": [],
            }
            attacker = {
                "name": "乙", "position": "COMMANDER", "troops": 10000,
                "attack": 2500, "defense": 200, "speed": 120,
                "intelligence": 100, "level": 50, "carried_skills": [],
            }
            battle = build_battle(
                parse_config(
                    {
                        "max_rounds": 2,
                        "skill_library": library,
                        "teams": [
                            {"team_id": "A", "generals": [caster, tank]},
                            {"team_id": "B", "generals": [attacker]},
                        ],
                    }
                ),
                seed=SEED,
            )
            recorder = _HealRecorder(battle, skill_id="probe_heal")
            battle.run()
            self.assertTrue(recorder.rows)
            for row in recorder.rows:
                self.assertEqual(row["base_recovery"], 500)
            amounts.append(recorder.rows[0]["base_recovery"])
        self.assertEqual(amounts[0], amounts[1])


# ---------------------------------------------------------------------------
# 3. 急救（引擎冻结快照）× 典藏 / 动态
# ---------------------------------------------------------------------------


class FirstAidSkinTests(unittest.TestCase):
    """急救施加时冻结的治疗乘区取施加者的有效进阶数（典藏 / 动态各 +1）。"""

    @staticmethod
    def _config() -> dict:
        state = {
            "state_id": "first_aid",
            "heal_coefficient": 0.5,
            "attribute": "DEFENSE",
            "expires_round": 2,
        }
        return {
            "max_rounds": 1,
            "teams": [
                {
                    "generals": [
                        {
                            "name": "来源",
                            "position": "COMMANDER",
                            "troops": 10000,
                            "attack": 100,
                            "defense": 300,
                            "speed": 100,
                            "intelligence": 100,
                            "inherent_skill": {
                                "id": "test_first_aid_skill",
                                "name": "急救测试",
                                "type": "PASSIVE",
                                "target": "SELF",
                                "apply_states": [state],
                            },
                        }
                    ]
                },
                {
                    "generals": [
                        {
                            "name": "目标",
                            "position": "COMMANDER",
                            "troops": 5000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 100,
                            "intelligence": 100,
                        }
                    ]
                },
            ],
        }

    @staticmethod
    def _battle(*, advancement=0, collection=False, dynamic=False):
        battle = build_battle(parse_config(FirstAidSkinTests._config()), seed=1)
        source = battle.context.get_unit("A1")
        source.advancement_stars = advancement
        source.collection_skin = collection
        source.dynamic_skin = dynamic
        target = battle.context.get_unit("B1")
        target.max_troops = 10000
        target.troops = 9000
        target.wounded_troops = 1000
        target._wounded_pool_authoritative = True
        return battle

    def _expected(self, *, n) -> int:
        mult = 1.0 + 0.02 * n
        return _expected_heal(
            troops=10000, coefficient=0.5, mult=mult, attribute=300.0
        )

    def _apply_and_resolve(self, battle):
        from battle_arena.config import StateSpec
        from battle_arena.custom_skills import build_apply_state_effect
        from sgs_v2.battle_core.damage_aftermath_port import (
            DamageAftermathFact,
            DamageHitTopology,
        )
        from sgs_v2.battle_core.enums import DamageType
        from sgs_v2.battle_core.operation_identity import SourceType
        from sgs_v2.battle_core.recovery_opportunity_system import (
            RecoveryOpportunitySystem,
        )

        battle.systems.effect_executor.execute(
            battle.context,
            build_apply_state_effect(
                StateSpec(
                    "first_aid",
                    expires_round=2,
                    heal_coefficient=0.5,
                    attribute="DEFENSE",
                ),
                owner_id="B1",
                source_id="A1",
                source_skill_id="test_first_aid",
            ),
        )
        instance = battle.context.states.find(owner_id="B1", state_id="first_aid")[0]
        aftermath = DamageAftermathFact(
            damage_instance_id="first-aid-damage",
            target_id="B1",
            source_type=SourceType.NORMAL_ATTACK,
            damage_type=DamageType.WEAPON,
            assigned_target_damage=1000,
            actual_target_troop_loss=1000,
            target_troops_after=9000,
            target_defeated=False,
            hit_topology=DamageHitTopology.RESOLVED_HIT,
        )
        opportunity = RecoveryOpportunitySystem.make_first_aid_opportunity(
            instance, aftermath
        )
        result = battle.systems.recovery_opportunity_system.evaluate_and_resolve(
            battle.context, opportunity, aftermath_fact=aftermath
        )
        self.assertTrue(result.executed)
        return result.resolution.request.amount

    def test_first_aid_frozen_multiplier_counts_skins(self) -> None:
        # 进阶 0 + 典藏 + 动态 → 有效 2 → ×1.04。
        battle = self._battle(advancement=0, collection=True, dynamic=True)
        amount = self._apply_and_resolve(battle)
        self.assertEqual(amount, self._expected(n=2))

    def test_first_aid_frozen_multiplier_capped(self) -> None:
        # 进阶 5 + 典藏 + 动态 → 有效 7 → ×1.14。
        battle = self._battle(advancement=5, collection=True, dynamic=True)
        amount = self._apply_and_resolve(battle)
        self.assertEqual(amount, self._expected(n=7))

    def test_first_aid_plain_stars_unchanged(self) -> None:
        # 进阶 3、无皮肤 → ×1.06（与 v5.37 口径一致）。
        battle = self._battle(advancement=3)
        amount = self._apply_and_resolve(battle)
        self.assertEqual(amount, self._expected(n=3))


# ---------------------------------------------------------------------------
# 4. 引擎支援通道 × 有效进阶数（after_damage_support / periodic_team_support）
# ---------------------------------------------------------------------------


class EngineSupportLaneTests(unittest.TestCase):
    """引擎受击后支援 / 奇偶回合团队支援：治疗乘区取有效进阶数（引擎直装）。"""

    @staticmethod
    def _dummy_skill(skill_id="probe_sup") -> dict:
        return {
            "id": skill_id,
            "name": "支援载体桩",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "attribute",
                            "target": "SELF",
                            "attribute": "attack",
                            "mode": "flat",
                            "amount": 1,
                            "duration": 1,
                            "removable": False,
                        }
                    ],
                }
            ],
        }

    @classmethod
    def _battle(cls):
        config = parse_config(
            {
                "max_rounds": 2,
                "skill_library": {
                    "probe_sup": cls._dummy_skill(),
                    "probe_taunt": RecoveryActionAdvancementTests._taunt_probe(),
                },
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            {
                                "name": "甲",
                                "position": "COMMANDER",
                                "troops": 10000,
                                "attack": 120,
                                "defense": 200,
                                "speed": 100,
                                "intelligence": 100,
                                "level": 50,
                                "inherent_skill": "probe_sup",
                                "carried_skills": [],
                            },
                            {
                                "name": "丙",
                                "position": "DEPUTY_1",
                                "troops": 30000,
                                "attack": 120,
                                "defense": 200,
                                "speed": 90,
                                "intelligence": 100,
                                "level": 50,
                                "inherent_skill": "probe_taunt",
                                "carried_skills": [],
                            },
                        ],
                    },
                    {
                        "team_id": "B",
                        "generals": [
                            {
                                "name": "乙",
                                "position": "COMMANDER",
                                "troops": 10000,
                                "attack": 2500,
                                "defense": 200,
                                "speed": 120,
                                "intelligence": 100,
                                "level": 50,
                                "carried_skills": [],
                            }
                        ],
                    },
                ],
            }
        )
        return build_battle(config, seed=SEED)

    @staticmethod
    def _caster(battle):
        return battle.context.get_unit("A1")

    def test_after_damage_support_counts_skins(self) -> None:
        from sgs_v2.battle_core.after_damage_support import (
            AfterDamageSupportParams,
            register_after_damage_support_state,
        )
        from sgs_v2.battle_core.state_instance import StateInstance

        for advancement, collection, dynamic in (
            (0, False, False),
            (3, True, False),
            (5, True, True),
        ):
            with self.subTest(advancement=advancement, collection=collection,
                              dynamic=dynamic):
                battle = self._battle()
                caster = self._caster(battle)
                caster.advancement_stars = advancement
                caster.collection_skin = collection
                caster.dynamic_skin = dynamic
                register_after_damage_support_state(battle.context.states)
                battle.context.states.add(
                    StateInstance(
                        instance_id="sup1",
                        state_id="runtime_after_damage_support",
                        owner_id="A2",
                        source_id="A1",
                        source_skill_id="probe_sup",
                        applied_round=0,
                        applied_phase="PRE_BATTLE",
                        source_skill_slot=SkillSlot.INHERENT,
                        runtime_params=AfterDamageSupportParams(
                            probability=1.0,
                            first_round=1,
                            heal_coefficient=2.0,
                        ),
                    )
                )
                recorder = _HealRecorder(battle, skill_id="probe_sup")
                battle.run()
                mult = _mult(advancement=advancement, collection=collection,
                             dynamic=dynamic)
                expected = _expected_heal(
                    troops=10000, coefficient=2.0, mult=mult
                )
                self.assertTrue(recorder.rows, "受击后支援应产生回复行")
                for row in recorder.rows:
                    self.assertEqual(row["source_id"], "A1")
                    self.assertEqual(row["target_id"], "A2")
                    self.assertEqual(row["base_recovery"], expected)

    def test_periodic_team_support_counts_skins(self) -> None:
        from sgs_v2.battle_core.damage_rate_modifier import (
            register_damage_rate_state,
        )
        from sgs_v2.battle_core.periodic_team_support import (
            PeriodicTeamSupportParams,
            RecoveryTargetMode,
            register_periodic_team_support_state,
        )
        from sgs_v2.battle_core.state_instance import StateInstance

        for advancement, collection, dynamic in (
            (0, False, False),
            (3, True, True),
        ):
            with self.subTest(advancement=advancement, collection=collection,
                              dynamic=dynamic):
                battle = self._battle()
                caster = self._caster(battle)
                caster.advancement_stars = advancement
                caster.collection_skin = collection
                caster.dynamic_skin = dynamic
                register_periodic_team_support_state(battle.context.states)
                # 偶数回合分支会施加伤害率状态（increase_rate=0 的桩），注册之。
                register_damage_rate_state(battle.context.states)
                battle.context.states.add(
                    StateInstance(
                        instance_id="per1",
                        state_id="runtime_periodic_team_support",
                        owner_id="A1",
                        source_id="A1",
                        source_skill_id="probe_sup",
                        applied_round=0,
                        applied_phase="PRE_BATTLE",
                        source_skill_slot=SkillSlot.INHERENT,
                        runtime_params=PeriodicTeamSupportParams(
                            recovery_actor_id="A1",
                            increase_target_id="B1",
                            heal_coefficient=1.0,
                            increase_rate=0.0,
                            recovery_target_mode=RecoveryTargetMode.LOWEST_TROOPS,
                        ),
                    )
                )
                recorder = _HealRecorder(battle, skill_id="probe_sup")
                battle.run()
                mult = _mult(advancement=advancement, collection=collection,
                             dynamic=dynamic)
                expected = _expected_heal(
                    troops=10000, coefficient=1.0, mult=mult
                )
                self.assertTrue(recorder.rows, "奇偶回合支援应产生回复行")
                for row in recorder.rows:
                    self.assertEqual(row["source_id"], "A1")
                    self.assertEqual(row["target_id"], "A2")
                    self.assertEqual(row["base_recovery"], expected)
                    self.assertEqual(row["actual_recovery"], expected)


# ---------------------------------------------------------------------------
# 5. 框架触发器治疗三处 × 有效进阶数
# ---------------------------------------------------------------------------


_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]
_EQ7 = json.loads(
    (ROOT / "data" / "equipment_skill_defs_batch7.json").read_text(encoding="utf-8")
)


class ActionStartBranchHealTests(unittest.TestCase):
    """击其惰归（真分支行动开始回血）：进阶取施加该治疗效果的武将（状态来源）。"""

    @staticmethod
    def _battle(*, advancement=0, collection=False, dynamic=False):
        special = json.loads(json.dumps(_SPECIAL))
        special["ji_qi_tuo_gui"]["effects"][1]["threshold_ratio"] = 0.1
        library = {
            "jiqi_active": {
                "id": "jiqi_active", "type": "ACTIVE",
                "activation_chance": 1.0, "target": "SELF",
                "apply_states": [{"state_id": "ji_qi_tuo_gui", "duration": 99}],
            },
            "striker": {
                "id": "striker", "type": "ACTIVE", "activation_chance": 1.0,
                "damage": [{"type": "STRATEGY", "coefficient": 2.5}],
            },
        }
        jia = {
            "name": "甲", "position": "COMMANDER", "troops": 20000,
            "attack": 300, "defense": 350, "speed": 300, "intelligence": 100,
            "level": 50, "advancement": advancement,
            "collection_skin": collection, "dynamic_skin": dynamic,
            "inherent_skill": "jiqi_active", "carried_skills": [],
        }
        yi = {
            "name": "乙", "position": "COMMANDER", "troops": 20000,
            "attack": 300, "defense": 300, "speed": 50, "intelligence": 200,
            "level": 50, "inherent_skill": "striker", "carried_skills": [],
        }
        battle = build_battle(
            parse_config(
                {
                    "max_rounds": 2, "seed": 3,
                    "skill_library": library,
                    "special_states": special,
                    "teams": [
                        {"team_id": "A", "generals": [jia]},
                        {"team_id": "B", "generals": [yi]},
                    ],
                }
            ),
            seed=3,
        )
        recorder = _HealRecorder(battle, skill_id="jiqi_active")
        damages = _DamageRecorder(battle)
        return battle, recorder, damages

    def test_branch_heal_counts_skins(self) -> None:
        for advancement, collection, dynamic in (
            (0, False, False),
            (3, True, True),
        ):
            with self.subTest(advancement=advancement, collection=collection,
                              dynamic=dynamic):
                battle, recorder, damages = self._battle(
                    advancement=advancement, collection=collection,
                    dynamic=dynamic,
                )
                battle.run()
                self.assertTrue(recorder.rows, "真分支应回血")
                mult = _mult(advancement=advancement, collection=collection,
                             dynamic=dynamic)
                # 施加者（甲）的统率 350；兵力读持有者（甲）在治疗触发时刻
                # 的兵力（事件还原 = 回复落地前兵力，含普攻 + 战法两段损兵）。
                row = recorder.rows[0]
                troops = row["troops_at_trigger"]
                self.assertIsNotNone(troops)
                expected = _expected_heal(
                    troops=troops, coefficient=2.96, mult=mult, attribute=350.0
                )
                self.assertEqual(row["base_recovery"], expected)
                self.assertGreater(row["actual_recovery"], 0)


class JinNangHealTests(unittest.TestCase):
    """锦囊（主将分支治疗）：进阶取状态来源（施加者）的有效进阶数。"""

    @staticmethod
    def _battle(*, advancement=0, collection=False, dynamic=False):
        library = {
            "probe_jin_nang": {
                "id": "probe_jin_nang", "name": "锦囊桩", "type": "COMMAND",
                "target": "FIXED_ALL_TEAM",
                "apply_states": [
                    {
                        "state_id": "jin_nang",
                        "trigger_chance_odd": 1.0,
                        "trigger_chance_even": 1.0,
                        "activation_chance_increasement": 1.0,
                        "skip_prepare_chance": 0.0,
                        "commander_skip_prepare_chance": 0.0,
                        "heal_attribute": "INTELLIGENCE",
                        "duration": 99,
                        "removable": True,
                        "heal_coefficient": 1.0,
                    }
                ],
            },
            "probe_taunt": RecoveryActionAdvancementTests._taunt_probe(),
        }
        jia = {
            "name": "甲", "position": "COMMANDER", "troops": 10000,
            "attack": 120, "defense": 200, "speed": 300, "intelligence": 100,
            "level": 50, "advancement": advancement,
            "collection_skin": collection, "dynamic_skin": dynamic,
            "inherent_skill": "probe_jin_nang", "carried_skills": [],
        }
        yi = {
            "name": "乙", "position": "DEPUTY_1", "troops": 8000,
            "attack": 120, "defense": 200, "speed": 90, "intelligence": 100,
            "level": 50, "inherent_skill": "probe_taunt", "carried_skills": [],
        }
        bing = {
            "name": "丙", "position": "COMMANDER", "troops": 10000,
            "attack": 120, "defense": 200, "speed": 50, "intelligence": 100,
            "level": 50, "carried_skills": [],
        }
        battle = build_battle(
            parse_config(
                {
                    "max_rounds": 2, "seed": 5,
                    "skill_library": library,
                    "teams": [
                        {"team_id": "A", "generals": [jia, yi]},
                        {"team_id": "B", "generals": [bing]},
                    ],
                }
            ),
            seed=5,
        )
        recorder = _HealRecorder(battle, skill_id="probe_jin_nang")
        return battle, recorder

    def test_jin_nang_heal_counts_skins(self) -> None:
        for advancement, collection, dynamic in (
            (0, False, False),
            (3, True, True),
        ):
            with self.subTest(advancement=advancement, collection=collection,
                              dynamic=dynamic):
                battle, recorder = self._battle(
                    advancement=advancement, collection=collection,
                    dynamic=dynamic,
                )
                battle.run()
                mult = _mult(advancement=advancement, collection=collection,
                             dynamic=dynamic)
                # 影响属性 = 施加时冻结的来源智力（框架冻结为甲的智力 100）。
                expected = _expected_heal(
                    troops=10000, coefficient=1.0, mult=mult, attribute=100.0
                )
                # 第 1 回合乙尚无伤兵池（实际回复 0 不出事件）；第 2 回合起
                # 乙被敌嘲讽承伤后治疗；实际回复按伤兵池截断（≤ 名义）。
                self.assertTrue(recorder.rows, "锦囊主将分支应治疗兵力最低队友")
                for row in recorder.rows:
                    self.assertEqual(row["source_id"], "A1")
                    self.assertEqual(row["target_id"], "A2")
                    self.assertEqual(row["base_recovery"], expected)
                    self.assertGreater(row["actual_recovery"], 0)
                    self.assertLessEqual(
                        row["actual_recovery"], row["base_recovery"]
                    )


class HuiYuanHealTests(unittest.TestCase):
    """回元（累计受击自疗）：进阶取持有者自身（施加者 = 自疗者）。"""

    @staticmethod
    def _multi_attack_passive(n_hits):
        return {
            "id": "probe_multi_attack",
            "name": "连击探针",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "chance": 1.0,
                    "actions": [
                        {"type": "normal_attack"} for _ in range(n_hits)
                    ],
                }
            ],
        }

    @staticmethod
    def _battle(*, advancement=0, collection=False, dynamic=False):
        library = dict(_EQ7)
        library["probe_multi_attack"] = HuiYuanHealTests._multi_attack_passive(5)
        holder = {
            "name": "甲", "position": "COMMANDER", "troops": 10000,
            "attack": 120, "defense": 50, "speed": 120, "intelligence": 0,
            "level": 50, "advancement": advancement,
            "collection_skin": collection, "dynamic_skin": dynamic,
            "equipment_skills": ["eq_hui_yuan"],
        }
        enemy = {
            "name": "乙", "position": "COMMANDER", "troops": 10000,
            "attack": 900, "defense": 100, "speed": 200, "intelligence": 100,
            "level": 50, "carried_skills": [],
        }
        battle = build_battle(
            parse_config(
                {
                    "max_rounds": 2, "seed": 1,
                    "skill_library": library,
                    "teams": [
                        {"team_id": "A", "generals": [holder]},
                        {"team_id": "B", "generals": [enemy]},
                    ],
                }
            ),
            seed=1,
        )
        damages = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda event: damages.append(
                (
                    int((event.payload or {}).get("damage", 0) or 0),
                    int((event.payload or {}).get(
                        "target_remaining_troops", 0) or 0),
                )
            )
            if event.target_id == "A1"
            else None,
        )
        recorder = _HealRecorder(battle)
        return battle, damages, recorder

    def test_hui_yuan_heals_use_effective_stars(self) -> None:
        for advancement, collection, dynamic in (
            (0, False, False),
            (3, True, True),
        ):
            with self.subTest(advancement=advancement, collection=collection,
                              dynamic=dynamic):
                battle, damages, recorder = self._battle(
                    advancement=advancement, collection=collection,
                    dynamic=dynamic,
                )
                battle.run()
                mult = _mult(advancement=advancement, collection=collection,
                             dynamic=dynamic)
                threshold = 10000 * 0.25
                cumulative = 0.0
                expected = []
                for damage, remaining in damages:
                    if damage <= 0:
                        continue
                    if remaining <= 0:
                        break
                    cumulative += damage
                    while cumulative >= threshold:
                        cumulative -= threshold
                        expected.append(
                            _expected_heal(
                                troops=remaining,
                                coefficient=0.5,
                                mult=mult,
                            )
                        )
                self.assertTrue(expected, "累计受击应跨过至少一次阈值")
                self.assertEqual(
                    [row["base_recovery"] for row in recorder.rows],
                    expected,
                    "回元治疗量 = CEIL(兵力回复(受击后兵力) × 0.5 × (1+n×0.02))",
                )


# ---------------------------------------------------------------------------
# 6. 进阶增减伤 × 典藏 / 动态（静态乘区 + 实跑落伤）
# ---------------------------------------------------------------------------


def _advancement_rate(level: int, stars: int) -> float:
    return DamageSystem._advancement_rate(level, stars)


class AdvancementMultiplierTests(unittest.TestCase):
    """静态乘区：n = 进阶 + 典藏 + 动态（上限 7），30 级及以下不生效。"""

    @staticmethod
    def _unit(*, level=50, stars=0, collection=False, dynamic=False):
        return UnitRuntime(
            "u", "甲", "t0", 10000, 10000, 100, 100, 100,
            level=level,
            advancement_stars=stars,
            collection_skin=collection,
            dynamic_skin=dynamic,
        )

    def test_rate_unchanged_for_plain_stars(self) -> None:
        self.assertEqual(_advancement_rate(30, 5), 0.0)
        self.assertEqual(_advancement_rate(50, 0), 0.0)
        self.assertAlmostEqual(_advancement_rate(50, 5), 0.15)
        self.assertAlmostEqual(_advancement_rate(50, 7), 0.21)

    def test_out_multiplier_uses_effective_stars(self) -> None:
        unit = self._unit(stars=5, collection=True, dynamic=True)
        self.assertAlmostEqual(
            DamageSystem._advancement_out_multiplier(unit), 1.21
        )
        collection_only = self._unit(stars=5, collection=True)
        self.assertAlmostEqual(
            DamageSystem._advancement_out_multiplier(collection_only), 1.18
        )
        dynamic_only = self._unit(stars=5, dynamic=True)
        self.assertAlmostEqual(
            DamageSystem._advancement_out_multiplier(dynamic_only), 1.18
        )

    def test_in_multiplier_uses_effective_stars(self) -> None:
        unit = self._unit(stars=5, collection=True, dynamic=True)
        self.assertAlmostEqual(
            DamageSystem._advancement_in_multiplier(unit), 0.79
        )
        collection_only = self._unit(stars=5, collection=True)
        self.assertAlmostEqual(
            DamageSystem._advancement_in_multiplier(collection_only), 0.82
        )
        dynamic_only = self._unit(stars=5, dynamic=True)
        self.assertAlmostEqual(
            DamageSystem._advancement_in_multiplier(dynamic_only), 0.82
        )

    def test_level_30_and_below_stay_zero(self) -> None:
        unit = self._unit(level=30, stars=5, collection=True, dynamic=True)
        self.assertAlmostEqual(
            DamageSystem._advancement_out_multiplier(unit), 1.0
        )
        self.assertAlmostEqual(
            DamageSystem._advancement_in_multiplier(unit), 1.0
        )
        low = self._unit(level=20, stars=5, collection=True, dynamic=True)
        self.assertAlmostEqual(
            DamageSystem._advancement_out_multiplier(low), 1.0
        )

    def test_frozen_advancement_multiplier_merges_skin_delta(self) -> None:
        facts = FrozenSourceFormulaFacts(
            source_troops_at_application=10000,
            source_combat_attribute_at_application=100.0,
            source_level_at_application=50,
            source_morale_at_application=100,
            source_advancement_stars_at_application=5,
            source_skin_advancement_stars_at_application=2,
        )
        self.assertAlmostEqual(
            DamageSystem._frozen_advancement_out_multiplier(facts), 1.21
        )
        legacy = FrozenSourceFormulaFacts(
            source_troops_at_application=10000,
            source_combat_attribute_at_application=100.0,
            source_level_at_application=50,
            source_morale_at_application=100,
            source_advancement_stars_at_application=5,
        )
        self.assertAlmostEqual(
            DamageSystem._frozen_advancement_out_multiplier(legacy), 1.15
        )
        with self.assertRaises(ValueError):
            FrozenSourceFormulaFacts(
                source_troops_at_application=10000,
                source_combat_attribute_at_application=100.0,
                source_level_at_application=50,
                source_morale_at_application=100,
                source_advancement_stars_at_application=5,
                source_skin_advancement_stars_at_application=3,
            )

    def test_frozen_producer_freezes_skin_delta(self) -> None:
        # 持续伤害施加时冻结：首跳（状态仍存活）读取状态运行参数上的冻结
        # 基数——纯进阶数（0–5）与皮肤增量（0–2）分开记录，合并即施加
        # 时刻的有效进阶数（7）。
        battle, damages = DotFrozenAdvancementTests._battle(
            a_adv=5, a_coll=True, a_dyn=True
        )
        captured: list[FrozenSourceFormulaFacts] = []

        def on_tick(event) -> None:
            if captured:
                return
            payload = event.payload or {}
            if payload.get("source_state_id") != "flood":
                return
            for instance in battle.context.states.find(
                owner_id="B1", state_id="flood"
            ):
                basis = getattr(
                    instance.runtime_params, "frozen_damage_basis", None
                )
                if basis is not None and basis.source_formula_facts is not None:
                    captured.append(basis.source_formula_facts)

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, on_tick)
        battle.run()
        self.assertTrue(captured, "跳伤时冻结基数应可读取")
        for facts in captured:
            self.assertEqual(
                facts.source_advancement_stars_at_application, 5
            )
            self.assertEqual(
                facts.source_skin_advancement_stars_at_application, 2
            )
            self.assertAlmostEqual(
                DamageSystem._frozen_advancement_out_multiplier(facts), 1.21
            )


class DamageLandsOnBattleTests(unittest.TestCase):
    """实跑验证乘区落在伤害上：同种子对局 scaled_damage 精确比较。

    ``scaled_damage`` 是进阶乘区之后、士气 / 克制 / 浮动之前的量：
        original = CEIL(ordinary × (1+增) × (1−减) + 保底)
        scaled   = original × 系数 + 追加
    基线局（无进阶无皮肤）反解 ordinary 后按新系数精确预测皮肤局的
    ``scaled_damage``。仅有「同一伤害事件两侧兵力」在对局间一致的首段
    伤害可跨局比较（技能伤害 + 受击方向各取首段）。
    """

    @classmethod
    def _battle(
        cls,
        *,
        a_adv=0, a_coll=False, a_dyn=False,
        b_adv=0, b_coll=False, b_dyn=False,
        level=50,
        attacker_first=True,
    ):
        probe_hit = {
            "id": "probe_hit", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "FIXED_ALL_ENEMIES",
            "damage": {"type": "STRATEGY", "coefficient": 2.0},
        }
        probe_hit2 = {
            "id": "probe_hit2", "type": "ACTIVE", "activation_chance": 1.0,
            "target": "FIXED_ALL_ENEMIES",
            "damage": {"type": "WEAPON", "coefficient": 1.0},
        }
        jia = {
            "name": "甲", "position": "COMMANDER", "troops": 10000,
            "attack": 100, "defense": 200, "speed": 300 if attacker_first else 50,
            "intelligence": 500, "level": level,
            "advancement": a_adv, "collection_skin": a_coll,
            "dynamic_skin": a_dyn,
            "inherent_skill": "probe_hit", "carried_skills": [],
        }
        yi = {
            "name": "乙", "position": "COMMANDER", "troops": 50000,
            "attack": 100, "defense": 100,
            "speed": 50 if attacker_first else 300,
            "intelligence": 100, "level": level,
            "advancement": b_adv, "collection_skin": b_coll,
            "dynamic_skin": b_dyn,
            "inherent_skill": "probe_hit2", "carried_skills": [],
        }
        battle = build_battle(
            parse_config(
                {
                    "max_rounds": 1,
                    "skill_library": {"probe_hit": probe_hit,
                                      "probe_hit2": probe_hit2},
                    "teams": [
                        {"team_id": "A", "generals": [jia]},
                        {"team_id": "B", "generals": [yi]},
                    ],
                }
            ),
            seed=11,
        )
        damages = _DamageRecorder(battle)
        return battle, damages

    @staticmethod
    def _first(rows, skill_id, target_id):
        for row in rows.rows:
            if row.get("source_skill_id") == skill_id and row["_target_id"] == target_id:
                return row
        raise AssertionError(f"未找到 {skill_id} 对 {target_id} 的伤害行")

    def _predict(self, baseline_scaled, *, coef, guaranteed, factor):
        ordinary = baseline_scaled / coef - guaranteed
        return math.ceil(ordinary * factor + guaranteed) * coef

    def test_out_and_in_multipliers_land_on_damage(self) -> None:
        # 只给甲开进阶 5 + 典藏 + 动态（有效 7）：甲 → 乙 ×1.21，乙 → 甲 ×0.79。
        # 两个方向各用一组对局（受击方兵力在对局间必须一致才能精确比较）：
        # 甲先手局比较甲的技能伤害；乙先手局比较乙打甲的技能伤害。
        base_battle, base_rows = self._battle(attacker_first=True)
        base_battle.run()
        skin_battle, skin_rows = self._battle(
            a_adv=5, a_coll=True, a_dyn=True, attacker_first=True,
        )
        skin_battle.run()
        factor_out = 1.0 + _advancement_rate(50, 7)      # 甲 → 乙：×1.21
        hit = self._first(base_rows, "probe_hit", "B1")
        hit_skin = self._first(skin_rows, "probe_hit", "B1")
        self.assertAlmostEqual(
            hit_skin["scaled_damage"],
            self._predict(
                hit["scaled_damage"], coef=2.0, guaranteed=100,
                factor=factor_out,
            ),
            msg="造成伤害 × (1 + 幅度×7)",
        )

        base_b2, base_rows2 = self._battle(attacker_first=False)
        base_b2.run()
        skin_b2, skin_rows2 = self._battle(
            a_adv=5, a_coll=True, a_dyn=True, attacker_first=False,
        )
        skin_b2.run()
        factor_in = 1.0 - _advancement_rate(50, 7)       # 乙 → 甲：×0.79
        counter = self._first(base_rows2, "probe_hit2", "A1")
        counter_skin = self._first(skin_rows2, "probe_hit2", "A1")
        self.assertAlmostEqual(
            counter_skin["scaled_damage"],
            self._predict(
                counter["scaled_damage"], coef=1.0, guaranteed=100,
                factor=factor_in,
            ),
            msg="受到伤害 × (1 − 幅度×7)",
        )

    def test_both_skins_combine_out_and_in_factors(self) -> None:
        # 双方都开满（有效 7）：同一段伤害同时吃攻方 ×1.21 与防方 ×0.79。
        base_battle, base_rows = self._battle()
        base_battle.run()
        skin_battle, skin_rows = self._battle(
            a_adv=5, a_coll=True, a_dyn=True,
            b_adv=5, b_coll=True, b_dyn=True,
        )
        skin_battle.run()
        rate = _advancement_rate(50, 7)
        factor = (1.0 + rate) * (1.0 - rate)
        hit = self._first(base_rows, "probe_hit", "B1")
        hit_skin = self._first(skin_rows, "probe_hit", "B1")
        self.assertAlmostEqual(
            hit_skin["scaled_damage"],
            self._predict(
                hit["scaled_damage"], coef=2.0, guaranteed=100, factor=factor,
            ),
        )

    def test_level_30_skins_do_not_change_damage(self) -> None:
        # 30 级及以下不生效：双方都 30 级，甲带进阶 5 + 典藏 + 动态，
        # 乙无任何加成——两局每段伤害完全一致。
        plain_battle, plain_rows = self._battle(level=30, attacker_first=True)
        plain_battle.run()
        skin_battle, skin_rows = self._battle(
            level=30, a_adv=5, a_coll=True, a_dyn=True, attacker_first=True,
        )
        skin_battle.run()
        self.assertEqual(
            [row["scaled_damage"] for row in plain_rows.rows],
            [row["scaled_damage"] for row in skin_rows.rows],
            "30 级及以下：典藏 / 动态 / 进阶都不产生进阶增减伤",
        )

    def test_two_stars_only_cases_match_eighteen_percent(self) -> None:
        base_battle, base_rows = self._battle()
        base_battle.run()
        for collection, dynamic in ((True, False), (False, True)):
            with self.subTest(collection=collection, dynamic=dynamic):
                skin_battle, skin_rows = self._battle(
                    a_adv=5, a_coll=collection, a_dyn=dynamic,
                )
                skin_battle.run()
                factor = 1.0 + _advancement_rate(50, 6)  # 只开一项 → ×1.18
                hit = self._first(base_rows, "probe_hit", "B1")
                hit_skin = self._first(skin_rows, "probe_hit", "B1")
                self.assertAlmostEqual(
                    hit_skin["scaled_damage"],
                    self._predict(
                        hit["scaled_damage"], coef=2.0, guaranteed=100,
                        factor=factor,
                    ),
                )


# ---------------------------------------------------------------------------
# 7. 持续伤害：跳伤进阶增伤按施加时的有效进阶数
# ---------------------------------------------------------------------------


class DotFrozenAdvancementTests(unittest.TestCase):
    """水攻跳伤：来源带典藏 / 动态时按施加时有效进阶数放大（frozen base）。"""

    @staticmethod
    def _battle(*, a_adv=0, a_coll=False, a_dyn=False):
        apply_skill = {
            "id": "flood_cmd", "name": "水攻桩", "type": "COMMAND",
            "target": "FIXED_ALL_ENEMIES",
            "apply_states": [
                {
                    "state_id": "flood",
                    "duration": 2,
                    "removable": True,
                    "continuous_damage_coefficient": 1.08,
                    "damage_type": "WEAPON",
                }
            ],
        }
        jia = {
            "name": "甲", "position": "COMMANDER", "troops": 10000,
            "attack": 100, "defense": 200, "speed": 300, "intelligence": 100,
            "level": 50, "advancement": a_adv, "collection_skin": a_coll,
            "dynamic_skin": a_dyn,
            "inherent_skill": "flood_cmd", "carried_skills": [],
        }
        yi = {
            "name": "乙", "position": "COMMANDER", "troops": 50000,
            "attack": 10, "defense": 200, "speed": 50, "intelligence": 100,
            "level": 50, "carried_skills": [],
        }
        battle = build_battle(
            parse_config(
                {
                    "max_rounds": 3, "seed": 11,
                    "skill_library": {"flood_cmd": apply_skill},
                    "teams": [
                        {"team_id": "A", "generals": [jia]},
                        {"team_id": "B", "generals": [yi]},
                    ],
                }
            ),
            seed=11,
        )
        damages = _DamageRecorder(battle, skill_id=None)
        return battle, damages

    @staticmethod
    def _ticks(rows):
        return [
            row for row in rows.rows if row.get("source_state_id") == "flood"
        ]

    def test_ticks_use_effective_advancement_of_source(self) -> None:
        # v5.40：原锚定 v5.38 实时管线（每跳实时乘进阶），改为「有效进阶数
        # 在施加时并入冻结单跳数值」（冻结口径；scaled_damage 即冻结数值）。
        # 预测公式沿用（进阶只放大普通池部分、保底在其后加入）：
        # ceil(ordinary×factor+guaranteed)×coef；冻结管线在乘区后再过一次
        # ceil(×士气×克制)，允许 ≤2.5 的取整噪声。
        base_battle, base_rows = self._battle()
        base_battle.run()
        skin_battle, skin_rows = self._battle(
            a_adv=5, a_coll=True, a_dyn=True
        )
        skin_battle.run()
        base_ticks = self._ticks(base_rows)
        skin_ticks = self._ticks(skin_rows)
        self.assertTrue(base_ticks)
        self.assertEqual(len(base_ticks), len(skin_ticks))
        factor = 1.0 + _advancement_rate(50, 7)
        coef = 1.08
        guaranteed = min(100, math.ceil(10000 / 50))
        for index, tick in enumerate(base_ticks):
            expected = self.__class__._predict(
                tick["scaled_damage"],
                coef=coef,
                guaranteed=guaranteed,
                factor=factor,
            )
            self.assertAlmostEqual(
                skin_ticks[index]["scaled_damage"],
                expected,
                delta=2.5,
                msg=f"第 {index + 1} 跳应按施加时有效进阶数（7）放大",
            )

    @staticmethod
    def _predict(baseline_scaled, *, coef, guaranteed, factor):
        ordinary = baseline_scaled / coef - guaranteed
        return math.ceil(ordinary * factor + guaranteed) * coef


# ---------------------------------------------------------------------------
# 8. 真实库：百战无怯 / 垒实迎击（data/skills.json 已提交版本）
# ---------------------------------------------------------------------------


class RealLibraryHealTests(unittest.TestCase):
    """率土真实战法回复行 × 有效进阶数（内联武将固定进阶，不依赖本地数据）。

    - 百战无怯（st_bai_zhan_wu_qie）：副将携带；受击消费 1 层并回复
      200% 施法者兵力 → 回复量乘 (1 + n×0.02)；
    - 垒实迎击（st_lei_shi_ying_ji）：受普攻 50% 概率回复 200% 施法者兵力
      → 同一乘区。两技能回复行均按事件流重建的触发时刻兵力精确断言。
    """

    @staticmethod
    def _battle(*, advancement=0, collection=False, dynamic=False, seed=7):
        library = {
            "st_bai_zhan_wu_qie": _LIB["skill_library"]["st_bai_zhan_wu_qie"],
            "st_lei_shi_ying_ji": _LIB["skill_library"]["st_lei_shi_ying_ji"],
            "probe_taunt": RecoveryActionAdvancementTests._taunt_probe(),
        }
        commander = {
            "name": "主将", "position": "COMMANDER", "troops": 10000,
            "attack": 1, "defense": 200, "speed": 60, "intelligence": 100,
            "level": 50, "carried_skills": [],
        }
        deputy = {
            "name": "副将", "position": "DEPUTY_1", "troops": 10000,
            "attack": 1, "defense": 200, "speed": 200, "intelligence": 100,
            "level": 50, "advancement": advancement,
            "collection_skin": collection, "dynamic_skin": dynamic,
            "inherent_skill": "st_bai_zhan_wu_qie",
            "carried_skills": ["st_lei_shi_ying_ji", "probe_taunt"],
        }
        enemy = {
            "name": "敌将", "position": "COMMANDER", "troops": 10000,
            "attack": 1200, "defense": 200, "speed": 90, "intelligence": 100,
            "level": 50, "carried_skills": [],
        }
        battle = build_battle(
            parse_config(
                {
                    "max_rounds": 2, "seed": seed,
                    "skill_library": library,
                    "special_states": _SPECIAL,
                    "teams": [
                        {"team_id": "A", "generals": [commander, deputy]},
                        {"team_id": "B", "generals": [enemy]},
                    ],
                }
            ),
            seed=seed,
        )
        recorder = _HealRecorder(battle)
        return battle, recorder

    def _assert_rows(self, rows, *, mult):
        self.assertTrue(rows, "真实战法应产生回复行")
        seen = set()
        for row in rows:
            self.assertIn(row["skill_id"],
                          ("st_bai_zhan_wu_qie", "st_lei_shi_ying_ji"))
            self.assertEqual(row["source_id"], row["target_id"], "两技能均为自疗")
            troops = row["troops_at_trigger"]
            self.assertIsNotNone(troops, "回复触发时刻兵力应可由事件流还原")
            expected = _expected_heal(
                troops=troops, coefficient=2.0, mult=mult
            )
            self.assertEqual(
                row["base_recovery"],
                expected,
                f"{row['skill_id']} 回复行应 = CEIL(兵力回复({troops}) × 2.0 × {mult})",
            )
            seen.add(row["skill_id"])
        self.assertIn("st_bai_zhan_wu_qie", seen)

    def test_real_library_heals_scale_with_advancement(self) -> None:
        for advancement in (0, 3):
            with self.subTest(advancement=advancement):
                battle, recorder = self._battle(advancement=advancement)
                battle.run()
                self._assert_rows(
                    recorder.rows,
                    mult=_mult(advancement=advancement),
                )

    def test_real_library_heals_scale_with_skins(self) -> None:
        battle, recorder = self._battle(
            advancement=3, collection=True, dynamic=True
        )
        battle.run()
        self._assert_rows(
            recorder.rows,
            mult=_mult(advancement=3, collection=True, dynamic=True),
        )
        # ×1.12 与 ×1.06 必须不同（乘区真实生效）。
        plain_battle, plain_recorder = self._battle(advancement=3)
        plain_battle.run()
        first_skin = plain_first = None
        for row in recorder.rows:
            if row["skill_id"] == "st_bai_zhan_wu_qie":
                first_skin = row["base_recovery"]
                break
        for row in plain_recorder.rows:
            if row["skill_id"] == "st_bai_zhan_wu_qie":
                plain_first = row["base_recovery"]
                break
        self.assertIsNotNone(first_skin)
        self.assertIsNotNone(plain_first)
        self.assertNotEqual(first_skin, plain_first)


# ---------------------------------------------------------------------------
# 9. R5 回归：ADVANCEMENT 来源加成不随典藏 / 动态变化
# ---------------------------------------------------------------------------


class AdvancementSourceBonusRegressionTests(unittest.TestCase):
    """战法声明的 ADVANCEMENT 来源加成仍只读进阶数本身（R5）。"""

    @staticmethod
    def _config(*, advancement=0, collection=False, dynamic=False) -> dict:
        return {
            "max_rounds": 1,
            "teams": [
                {
                    "generals": [
                        {
                            "name": "甲",
                            "position": "COMMANDER",
                            "troops": 5000,
                            "attack": 100,
                            "defense": 250,
                            "speed": 100,
                            "intelligence": 100,
                            "advancement": advancement,
                            "collection_skin": collection,
                            "dynamic_skin": dynamic,
                            "inherent_skill": {
                                "id": "bonus_probe",
                                "type": "ACTIVE",
                                "activation_chance": 0.5,
                                "activation_chance_bonus": [
                                    {"source": "ADVANCEMENT", "amount": 0.02},
                                    {"source": "COLLECTION", "amount": 0.05},
                                    {"source": "DYNAMIC", "amount": 0.03},
                                ],
                                "damage": {"type": "WEAPON", "coefficient": 1.0},
                            },
                        }
                    ]
                },
                {
                    "generals": [
                        {
                            "name": "乙",
                            "position": "COMMANDER",
                            "troops": 5000,
                            "attack": 100,
                            "defense": 100,
                            "speed": 100,
                            "intelligence": 100,
                        }
                    ]
                },
            ],
        }

    def _activation(self, **kwargs) -> float:
        battle = build_battle(
            parse_config(self._config(**kwargs)), seed=1
        )
        runtime = next(
            item
            for item in battle.context.skill_runtimes.values()
            if item.owner_id == "A1"
        )
        return effective_activation_chance(battle.context, battle.systems, runtime)

    def test_advancement_source_ignores_skins(self) -> None:
        # 0.5 + 0.02×3 + 0.05 + 0.03 = 0.64；若典藏 / 动态被错误计入
        # 有效进阶数（0.02×5）会得到 0.68。
        self.assertAlmostEqual(
            self._activation(advancement=3, collection=True, dynamic=True),
            0.64,
        )
        self.assertAlmostEqual(self._activation(advancement=0), 0.5)
        self.assertAlmostEqual(self._activation(advancement=3), 0.56)


if __name__ == "__main__":
    unittest.main()

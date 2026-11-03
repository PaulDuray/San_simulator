# -*- coding:utf-8 -*-
"""进阶 bonus：发动率、状态施加/触发、事件触发与增减伤幅度。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.action_specs import TriggerSpec
from battle_arena.activation_rules import effective_activation_rate
from battle_arena.config import AttributeScaling, parse_config
from battle_arena.custom_skills import EffectGroup
from battle_arena.damage_rules import ArenaModifierParams
from battle_arena.scaling import (
    scale_effect_chances,
    scale_effect_specs,
    scale_state_chances,
)
from battle_arena.skill_trigger_system import SkillTriggerSystem, TriggerBinding

from sgs_v2.battle_core.skill_definition import (
    ApplyStateSkillEffectSpec,
    SkillTargetMode,
)


def _config(*, advancement: int = 3) -> dict:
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
                        "inherent_skill": {
                            "id": "bonus_probe",
                            "type": "ACTIVE",
                            "activation_rate": 0.5,
                            "activation_bonus": 0.02,
                            "damage": {
                                "type": "WEAPON",
                                "coefficient": 1.0,
                            },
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


class AdvancementBonusTests(unittest.TestCase):
    def _battle(self, *, advancement: int = 3):
        return build_battle(parse_config(_config(advancement=advancement)), seed=1)

    def test_activation_bonus_is_added_after_base_rate(self) -> None:
        battle = self._battle()
        runtime = next(
            item
            for item in battle.context.skill_runtimes.values()
            if item.owner_id == "A1"
        )
        self.assertAlmostEqual(
            effective_activation_rate(
                battle.context, battle.systems, runtime
            ),
            0.56,
        )

    def test_state_apply_and_effect_bonuses_are_added_after_scaling(self) -> None:
        battle = self._battle()
        unit = battle.context.get_unit("A1")
        group = EffectGroup(
            target_mode=SkillTargetMode.SELF,
            target_count=None,
            effect_specs=(),
            chances=(0.4,),
            final_rates=(None,),
            effect_chances=(0.6,),
            chance_bonuses=(0.02,),
            effect_chance_bonuses=(0.02,),
            chance_scalings=(None,),
            effect_chance_scalings=(
                AttributeScaling(attribute="DEFENSE", a=500, b=500),
            ),
        )
        self.assertAlmostEqual(
            scale_state_chances(
                group, context=battle.context, unit=unit
            )[0],
            0.46,
        )
        self.assertAlmostEqual(
            scale_effect_chances(
                group, context=battle.context, unit=unit
            )[0],
            0.96,
        )

    def test_trigger_chance_bonus_is_added_after_scaling(self) -> None:
        battle = self._battle()
        trigger = TriggerSpec(
            event="ALLY_NORMAL_ATTACK",
            chance=0.6,
            trigger_chance_bonus=0.02,
            chance_scaling=AttributeScaling(
                attribute="DEFENSE", a=500, b=500
            ),
        )
        binding = TriggerBinding("A1", "bonus_probe", None, trigger, 0)
        system = SkillTriggerSystem(battle.context, battle.systems)
        self.assertAlmostEqual(
            system._chance(binding, battle.context.get_unit("A1")),
            0.96,
        )

    def test_rate_bonus_only_applies_to_real_damage_modifier_states(self) -> None:
        battle = self._battle()
        unit = battle.context.get_unit("A1")
        modifier_group = EffectGroup(
            target_mode=SkillTargetMode.SELF,
            target_count=None,
            effect_specs=(
                ApplyStateSkillEffectSpec(
                    "arena_incoming_down",
                    runtime_params=ArenaModifierParams(0.3),
                ),
            ),
            chances=(1.0,),
            final_rates=(None,),
            rate_bonuses=(0.02,),
        )
        scaled = scale_effect_specs(
            modifier_group.effect_specs,
            modifier_group,
            context=battle.context,
            unit=unit,
        )
        self.assertAlmostEqual(scaled[0].runtime_params.rate, 0.36)

        non_modifier_group = EffectGroup(
            target_mode=SkillTargetMode.SELF,
            target_count=None,
            effect_specs=(
                ApplyStateSkillEffectSpec(
                    "arena_activation_up",
                    runtime_params=ArenaModifierParams(0.3),
                ),
            ),
            chances=(1.0,),
            final_rates=(None,),
            rate_bonuses=(0.02,),
        )
        scaled_non_modifier = scale_effect_specs(
            non_modifier_group.effect_specs,
            non_modifier_group,
            context=battle.context,
            unit=unit,
        )
        self.assertAlmostEqual(
            scaled_non_modifier[0].runtime_params.rate, 0.3
        )


if __name__ == "__main__":
    unittest.main()

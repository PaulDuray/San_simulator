# -*- coding:utf-8 -*-
"""叛逃「无视防御」修复 + HIGHER_OF DOT 伤害类型（任务包 2，2026-12）。

- 官方口径：叛逃（rebellion）「每回合造成伤害，无视防御」。v5.13 迁移后
  ``freeze_base_damage`` 用裸 DamageRequest 重算基数（公式策略恒 NORMAL），
  叛逃的无视防御在施加时被静默丢弃——修复后冻结基数消费 capture 锁进
  ``basis.formula_policy_result`` 的 IGNORE_RELEVANT_TARGET_DEFENSE，
  防方属性不进记录值（灼烧对照仍含防方智力：防方智力高时叛逃基数 > 灼烧）；
- 十面埋伏的用户写法 ``damage_type: "HIGHER_OF_ATTACK_AND_INTELLIGENCE"``
  合法（仅持续伤害状态，config 放行 + builder 哨兵 + producer 路由）：
  施加时按攻方武力/智力较高者选通道——攻武≥攻智走兵刃（防统率对抗），
  反之走谋略（防智力对抗），与叛逃默认路由同语义；
- ignore_defense 只影响施加时记录的基础伤害：tick 走 ``fixed_base_damage``
  通道不重算（v5.13 既有口径）——防方属性中途 buff 不改变后续跳。
"""

from __future__ import annotations

import copy
import unittest

from battle_arena import build_battle
from battle_arena.builder import _iter_state_specs
from battle_arena.config import parse_config, parse_skill_spec
from battle_arena.data_store import load_data_libraries


def _dot_probe(probe_id: str, state_id: str, **state_fields) -> dict:
    """战前给全体敌军施加一个持续伤害状态（系数 1.0，便于读冻结基数）。"""

    return {
        "id": probe_id,
        "name": probe_id,
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": state_id,
                        "continuous_damage_coefficient": 1.0,
                        "target": "FIXED_ALL_ENEMIES",
                        "duration": 3,
                        "removable": True,
                        **state_fields,
                    }
                ],
            }
        ],
    }


def _g(name: str, *, speed=100, attack=100, defense=100, intelligence=100,
       position="COMMANDER", troops=100000, **extra) -> dict:
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
    }
    general.update(extra)
    return general


def _battle(team_a, team_b, skills, *, rounds=1, seed=11):
    config = parse_config(
        {
            "max_rounds": rounds,
            "skill_library": skills,
            "teams": [{"generals": team_a}, {"generals": team_b}],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _frozen_bases(battle, state_id: str) -> list[dict]:
    """施加时记录的冻结基座（STATE_APPLIED payload 快照，战斗终局会清场）。"""

    bases = []
    for event in battle.context.event_bus.history:
        if event.event_type.name != "STATE_APPLIED":
            continue
        if (event.payload or {}).get("state_id") != state_id:
            continue
        basis = (event.payload.get("runtime_params") or {}).get(
            "frozen_damage_basis"
        )
        if basis is not None:
            bases.append(basis)
    return bases


def _rebellion_ticks(battle) -> list[float]:
    return [
        float((e.payload or {}).get("damage") or 0)
        for e in battle.context.event_bus.history
        if e.event_type.name == "DAMAGE_DEALT"
        and (e.payload or {}).get("source_state_id") == "rebellion"
    ]


class RebellionFrozenBaseTests(unittest.TestCase):
    """①叛逃冻结基数不含防方属性（对照：灼烧基数含防方智力）。"""

    def test_rebellion_base_excludes_defender_intelligence(self) -> None:
        # 攻方智 500 > 武 100：叛逃默认路由与灼烧同为谋略通道，唯一差异
        # 是叛逃无视防御——防方智力不进叛逃冻结基数，防方智力变化只影响
        # 灼烧。防方智力高（800）时叛逃基数应显著高于灼烧。
        skills = {"rebellion_probe": _dot_probe("rebellion_probe", "rebellion")}
        burn_skills = {"burn_probe": _dot_probe("burn_probe", "burn")}

        def rebellion_base(defender_int: int) -> float:
            attacker = [_g("甲", attack=100, intelligence=500, speed=200,
                           carried_skills=["rebellion_probe"])]
            defender = [_g("乙", intelligence=defender_int, speed=50)]
            battle = _battle(attacker, defender, skills, rounds=1, seed=11)
            bases = _frozen_bases(battle, "rebellion")
            self.assertTrue(bases, "叛逃应施加并记录冻结基数")
            self.assertEqual(
                bases[0]["formula_policy_result"]["formula_context"][
                    "defense_policy"
                ],
                "IGNORE_RELEVANT_TARGET_DEFENSE",
                "capture 应把无视防御锁进 formula_policy_result",
            )
            return bases[0]["base_damage_at_application"]

        base_high_int = rebellion_base(800)
        base_low_int = rebellion_base(100)
        self.assertIsNotNone(base_high_int)
        self.assertGreater(base_high_int, 0)
        self.assertEqual(
            base_high_int,
            base_low_int,
            "叛逃无视防御：防方智力不进冻结基数（记录值应与防方智力无关）",
        )

        burn_skills = {"burn_probe": _dot_probe("burn_probe", "burn")}

        def burn_base(defender_int: int) -> float:
            attacker = [_g("甲", attack=100, intelligence=500, speed=200,
                           carried_skills=["burn_probe"])]
            defender = [_g("乙", intelligence=defender_int, speed=50)]
            battle = _battle(attacker, defender, burn_skills, rounds=1, seed=11)
            bases = _frozen_bases(battle, "burn")
            self.assertTrue(bases, "灼烧应施加并记录冻结基数")
            self.assertEqual(
                bases[0]["formula_policy_result"]["formula_context"][
                    "defense_policy"
                ],
                "NORMAL",
                "灼烧不无视防御",
            )
            return bases[0]["base_damage_at_application"]

        burn_high_int = burn_base(800)
        burn_low_int = burn_base(100)
        self.assertLess(
            burn_high_int,
            burn_low_int,
            "灼烧基数含防方智力：防方智力越高基数越低",
        )
        self.assertGreater(
            base_high_int,
            burn_high_int,
            "防方智力高时叛逃基数应高于灼烧（无视防御，灼烧被防方智力压低）",
        )


class ShiMianMaiFuHigherOfTests(unittest.TestCase):
    """②十面埋伏条目能 parse（用户手写 damage_type 不再报错）。"""

    def test_real_entry_state_action_parses_higher_of(self) -> None:
        entry = copy.deepcopy(load_data_libraries().skills["shi_mian_mai_fu"])
        spec = parse_skill_spec(
            {"id": "shi_mian_mai_fu", **entry},
            "$.skill_library.shi_mian_mai_fu",
        )
        rebellion_states = [
            state
            for state in _iter_state_specs(spec)
            if state.state_id == "rebellion"
        ]
        self.assertTrue(rebellion_states, "十面埋伏应含 rebellion 状态动作")
        self.assertEqual(
            {state.damage_type for state in rebellion_states},
            {"HIGHER_OF_ATTACK_AND_INTELLIGENCE"},
            "用户手写的 damage_type 应原样解析进 StateSpec",
        )

    def test_builder_registers_higher_of_sentinel(self) -> None:
        # builder 不再把该值喂给 DamageType[...]（KeyError/UnboundLocal），
        # 而是存哨兵字符串供引擎 producer 在施加时动态路由。
        entry = copy.deepcopy(load_data_libraries().skills["shi_mian_mai_fu"])
        entry["activation_chance"] = 1.0
        skills = {"shi_mian_mai_fu": entry}
        config = parse_config(
            {
                "max_rounds": 1,
                "skill_library": skills,
                "teams": [
                    {"generals": [_g("甲", carried_skills=["shi_mian_mai_fu"])]},
                    {"generals": [_g("乙", speed=50)]},
                ],
            }
        )
        battle = build_battle(config, seed=3)
        overrides = battle.context.metadata.get("arena_dot_damage_types") or {}
        self.assertEqual(
            overrides.get("shi_mian_mai_fu:rebellion"),
            "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
        )


class HigherOfRoutingTests(unittest.TestCase):
    """③HIGHER_OF 路由：攻武≥攻智走兵刃通道（防统率），反之走谋略（防智）。"""

    HIGHER_OF = {"damage_type": "HIGHER_OF_ATTACK_AND_INTELLIGENCE"}

    def _base(self, *, attacker_atk, attacker_int,
              defender_def=100, defender_int=100):
        skills = {
            "higher_of_probe": _dot_probe(
                "higher_of_probe", "burn", **self.HIGHER_OF
            )
        }
        team_a = [_g("甲", attack=attacker_atk, intelligence=attacker_int,
                     speed=200, carried_skills=["higher_of_probe"])]
        team_b = [_g("乙", defense=defender_def, intelligence=defender_int,
                     speed=50)]
        battle = _battle(team_a, team_b, skills, rounds=1, seed=11)
        bases = _frozen_bases(battle, "burn")
        self.assertTrue(bases, "HIGHER_OF 灼烧应施加并记录冻结基数")
        return bases[0]["damage_type"], bases[0]["base_damage_at_application"]

    def test_attack_higher_routes_weapon_defense_channel(self) -> None:
        # 攻武 600 > 攻智 100：兵刃通道——基数随防方统率变化、与防方智力无关。
        damage_type, ref = self._base(
            attacker_atk=600, attacker_int=100,
            defender_def=100, defender_int=100,
        )
        self.assertEqual(damage_type, "WEAPON")
        self.assertGreater(ref, 0)
        _, with_high_def = self._base(
            attacker_atk=600, attacker_int=100,
            defender_def=1000, defender_int=100,
        )
        _, with_high_int = self._base(
            attacker_atk=600, attacker_int=100,
            defender_def=100, defender_int=1000,
        )
        self.assertLess(
            with_high_def, ref, "兵刃通道基数应随防方统率变化"
        )
        self.assertEqual(
            with_high_int, ref, "兵刃通道基数不应随防方智力变化"
        )

    def test_intelligence_higher_routes_strategy_defense_channel(self) -> None:
        # 攻智 600 > 攻武 100：谋略通道——基数随防方智力变化、与防方统率无关。
        damage_type, ref = self._base(
            attacker_atk=100, attacker_int=600,
            defender_def=100, defender_int=100,
        )
        self.assertEqual(damage_type, "STRATEGY")
        _, with_high_int = self._base(
            attacker_atk=100, attacker_int=600,
            defender_def=100, defender_int=1000,
        )
        _, with_high_def = self._base(
            attacker_atk=100, attacker_int=600,
            defender_def=1000, defender_int=100,
        )
        self.assertLess(
            with_high_int, ref, "谋略通道基数应随防方智力变化"
        )
        self.assertEqual(
            with_high_def, ref, "谋略通道基数不应随防方统率变化"
        )

    def test_tie_goes_to_weapon(self) -> None:
        # 武力不低于智力为兵刃（与解烦卫 / 叛逃默认路由同一 >= 口径）。
        damage_type, _base = self._base(
            attacker_atk=300, attacker_int=300,
        )
        self.assertEqual(damage_type, "WEAPON")


class TickNoRecomputeTests(unittest.TestCase):
    """④ignore_defense 只影响施加时基数：tick 走记录值，防方属性 buff 不改后续跳。"""

    def test_defender_attribute_buff_does_not_change_rebellion_ticks(self) -> None:
        # R2 给防方智力 +500、统率 +500：叛逃 tick 基础值来自施加时记录值
        # （且记录值本就不含防方属性），后续跳不应被属性 buff 重算抬高/压低
        # （浮动 ±10% 邻域内视为一致，对照 v513 既有口径）。
        def run(with_buff: bool) -> list[float]:
            skills = {"rebellion_probe": _dot_probe("rebellion_probe", "rebellion")}
            if with_buff:
                skills["def_buff_r2"] = {
                    "name": "回合二属性",
                    "type": "COMMAND",
                    "target": "SELF",
                    "triggers": [
                        {
                            "event": "ROUND_START",
                            "chance": 1.0,
                            "conditions": {"min_round": 2, "max_round": 2},
                            "actions": [
                                {
                                    "type": "attribute",
                                    "target": "FIXED_ALL_ENEMIES",
                                    "attribute": "intelligence",
                                    "amount": 500,
                                    "duration": 9,
                                },
                                {
                                    "type": "attribute",
                                    "target": "FIXED_ALL_ENEMIES",
                                    "attribute": "defense",
                                    "amount": 500,
                                    "duration": 9,
                                },
                            ],
                        }
                    ],
                }
            team_a = [
                _g("甲", attack=100, intelligence=500, speed=200,
                   carried_skills=(
                       ["rebellion_probe", "def_buff_r2"]
                       if with_buff
                       else ["rebellion_probe"]
                   ))
            ]
            team_b = [_g("乙", intelligence=300, speed=50,
                         carried_skills=(["def_buff_r2"] if with_buff else []))]
            battle = _battle(team_a, team_b, skills, rounds=3, seed=11)
            return _rebellion_ticks(battle)

        plain = run(False)
        buffed = run(True)
        self.assertGreaterEqual(len(plain), 2, "叛逃应至少结算两跳")
        self.assertEqual(len(plain), len(buffed))
        for tick_plain, tick_buffed in zip(plain, buffed):
            self.assertAlmostEqual(
                tick_plain,
                tick_buffed,
                delta=max(tick_plain, tick_buffed) * 0.12,
                msg=(
                    "防方属性 buff 不应改变叛逃跳伤（tick 不重算基数）："
                    f"{plain} vs {buffed}"
                ),
            )


if __name__ == "__main__":
    unittest.main()

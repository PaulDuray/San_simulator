# -*- coding: utf-8 -*-
"""v5.13 特殊基础伤害统一口径。

用户 2026-12-19 四项裁决：①持续伤害施加时按双方属性/兵力算出基础伤害
**数值记录到状态**，tick 代替基础伤害走正常流程——不吃实时属性和兵力、
**吃攻守两侧增减伤**（全实时）、可会心/奇谋；②被护卫转移时基础伤害仍由
已记录数值代替（不按防方重算）；③cleave 群攻派生走完整伤害流程；④
settle_dot 施加者存活/阵亡统一按记录值；无属性伤害 = 正常兵力伤害项 ×2。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.weapon_damage_formula import (  # noqa: E402
    WeaponBaseDamageFormula,
)
from sgs_v2.battle_core.damage_system import DamageSystem  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

# ---- 探针战法 ----

BURN_PROBE = {
    "name": "灼烧探针", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "burn",
         "continuous_damage_coefficient": 1.0,
         "target": "FIXED_ALL_ENEMIES", "duration": 3, "removable": True},
    ]}],
}

# R2 给自己施加造成伤害提升 50%（检验攻方增减伤实时作用于后续跳）。
OUTGOING_AT_R2 = {
    "name": "回合二增伤", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "ROUND_START", "chance": 1.0,
                  "conditions": {"min_round": 2, "max_round": 2},
                  "actions": [
                      {"type": "state", "state_id": "arena_outgoing_up",
                       "rate": 0.5, "target": "SELF", "duration": 9,
                       "removable": False},
                  ]}],
}

# R2 给自己武力 +200（检验攻方属性不实时——跳的基础值不变）。
ATTACK_BUFF_AT_R2 = {
    "name": "回合二武力", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "ROUND_START", "chance": 1.0,
                  "conditions": {"min_round": 2, "max_round": 2},
                  "actions": [
                      {"type": "attribute", "target": "SELF",
                       "attribute": "attack", "amount": 200, "duration": 9},
                  ]}],
}

# R2 给目标（受灼烧方）统率 +200（检验防方属性不实时）。
DEFENSE_BUFF_AT_R2 = {
    "name": "回合二统率", "type": "COMMAND", "target": "FIXED_ALL_ALLIES",
    "triggers": [{"event": "ROUND_START", "chance": 1.0,
                  "conditions": {"min_round": 2, "max_round": 2},
                  "actions": [
                      {"type": "attribute", "target": "TRIGGER_TARGET",
                       "attribute": "defense", "amount": 200, "duration": 9},
                  ]}],
}

ESCORT_CASTER = {
    "name": "护卫施加", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "escort", "target": "FIXED_ALL_ALLIES",
         "duration": 5, "removable": True,
         "redirect_damage_types": None},
    ]}],
}

# 会心探针（100% 奇谋——谋略灼烧的会心形态）。
CRIT_SELF = {
    "name": "必奇谋", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "strategy_critical", "target": "SELF",
         "effect_chance": 1.0, "duration": 9, "removable": False},
    ]}],
}

# cleave 探针：战前自施群攻状态（普攻溅射 50%，引擎原生状态）。
CLEAVE_SELF = {
    "name": "群攻自施", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "cleave", "rate": 0.5,
         "target": "SELF", "duration": 9, "removable": False},
    ]}],
}


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(teams, *, skills=None, rounds=3, seed=7, special=None):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skills or {},
        "special_states": special if special is not None else _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _events(battle, name):
    return [e for e in battle.context.event_bus.history
            if e.event_type.name == name]


def _burn_ticks(battle):
    return [int((e.payload or {}).get("damage", 0))
            for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_state_id") == "burn"]


def _burn_base(battle, owner_id):
    # 战斗结束会清场（STATE_CLEARED_ON_BATTLE_END），从 STATE_APPLIED 事件
    # 的 payload 读施加时记录的基座（订阅式快照口径）。
    for event in _events(battle, "STATE_APPLIED"):
        payload = event.payload or {}
        if payload.get("state_id") != "burn" or event.target_id != owner_id:
            continue
        basis = (payload.get("runtime_params") or {}).get("frozen_damage_basis")
        if basis is not None:
            return basis.get("base_damage_at_application")
    return None


class DotRecordedBaseTests(unittest.TestCase):
    """施加时记录基础伤害数值（v5.40：冻结完整单跳数值——施加时双方
    属性/兵力、一般增减伤、施加方最终增伤、虎嗔层数、会心判定一次；
    触发时只乘持有者最终减伤）。"""

    def test_recorded_base_exists(self) -> None:
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["probe_burn"])]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills={"probe_burn": BURN_PROBE}, rounds=1,
        )
        battle.run()
        base = _burn_base(battle, "B1")
        self.assertIsNotNone(base, "施加时应记录基础伤害数值")
        self.assertGreater(base, 0)
        self.assertTrue(_burn_ticks(battle), "灼烧应结算跳伤")

    def test_attacker_outgoing_modifier_is_live(self) -> None:
        # v5.40：原锚定「攻方增减伤实时放缩后续跳」，改为「施加方一般增减伤
        # 在施加时烤进冻结数值，之后获得/失去均不影响已施加状态」
        #（用户口径：灼烧、水攻等状态伤害按施加时双方属性/兵力/一般增减伤/
        # 攻方最终增伤先算出冻结数值，触发时只结合持有者最终减伤）。
        # R2 施加者获得 +50% 造成伤害 → 跳伤逐跳完全不变。
        def run(with_buff: bool):
            skills = {"probe_burn": BURN_PROBE}
            if with_buff:
                skills["outgoing_r2"] = OUTGOING_AT_R2
            battle = _battle(
                [
                    {"generals": [_g("A1", speed=90, intelligence=300,
                                     position="COMMANDER", troop_type="SPEAR",
                                     carried_skills=list(skills))]},
                    {"generals": [_g("B1", speed=60, position="COMMANDER",
                                     troop_type="SPEAR")]},
                ],
                skills=skills, rounds=3,
            )
            battle.run()
            return _burn_ticks(battle)

        plain = run(False)
        buffed = run(True)
        self.assertGreaterEqual(len(plain), 2)
        self.assertGreaterEqual(len(buffed), 2)
        # v5.40：施加后的攻方增伤不影响后续任何一跳（数值与跳数全同）。
        self.assertEqual(buffed, plain,
                         f"施加后获得的攻方增伤不应影响跳伤：{buffed} vs {plain}")

    def test_attributes_and_troops_are_frozen(self) -> None:
        # 不吃实时属性/兵力：R2 攻方武力 +200、防方统率 +200 → 跳的基础
        # 值不变（浮动在 ±10% 邻域内）。
        def run(with_buffs: bool):
            skills = {"probe_burn": BURN_PROBE}
            teams = [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=(["probe_burn", "atk_r2"]
                                                 if with_buffs else ["probe_burn"]))]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR",
                                 carried_skills=(["def_r2"] if with_buffs else []))]},
            ]
            if with_buffs:
                skills["atk_r2"] = ATTACK_BUFF_AT_R2
                skills["def_r2"] = DEFENSE_BUFF_AT_R2
            battle = _battle(teams, skills=skills, rounds=3)
            battle.run()
            return _burn_ticks(battle)

        plain = run(False)
        buffed = run(True)
        self.assertEqual(len(plain), len(buffed))
        for a, b in zip(plain, buffed):
            self.assertAlmostEqual(
                a, b, delta=max(a, b) * 0.12,
                msg=f"属性 buff 不应改变跳的基础值：{plain} vs {buffed}",
            )

    def test_escort_transfer_keeps_recorded_base(self) -> None:
        # 转移不重算：灼烧 tick 打 B1 时被 B2（护卫者）转移 → 基础伤害仍
        # 为记录值（不按 B2 属性重算），B2 只接实时乘区与防御判定。
        skills = {"probe_burn": BURN_PROBE, "escort_caster": ESCORT_CASTER}
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["probe_burn"])]},
                {"generals": [
                    _g("B1", speed=60, position="COMMANDER",
                       troop_type="SPEAR"),
                    _g("B2", speed=50, defense=1000,
                       position="DEPUTY_1", troop_type="SPEAR",
                       carried_skills=["escort_caster"]),
                ]},
            ],
            skills=skills, rounds=2,
        )
        battle.run()
        base = _burn_base(battle, "B1")
        self.assertIsNotNone(base)
        transferred = [
            int((e.payload or {}).get("damage", 0))
            for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_state_id") == "burn"
            and e.target_id == "B2"
        ]
        # 转移不重算的证据：B2 防御拉满（重算基础将趋近于 0），转移伤害
        # 仍由记录基础主导（乘区含施加者进阶等，取宽松下界 base×0.5）。
        self.assertTrue(transferred, "灼烧 tick 应被护卫转移给 B2")
        for damage in transferred:
            self.assertGreaterEqual(
                damage, base * 0.5,
                f"转移伤害应基于记录基础值（不按 B2 防御重算）：{damage} vs base={base}",
            )

    def test_dot_can_critical(self) -> None:
        # v5.40：原锚定「tick 实时掷会心、跳显著放大」，改为「会心/奇谋在
        # 施加时判定一次；施加后才获得的会心状态不影响已施加状态」
        #（用户口径）。本用例中 crit_self 在 probe_burn 之后施加
        #（carried_skills 顺序），灼烧冻结数值不含会心 → 跳伤与无会心
        # 对照逐跳完全一致。施加时已带会心状态的放大由
        # tests/test_dot_freeze_v540.py 锁定。
        def run(with_crit: bool):
            skills = {"probe_burn": BURN_PROBE}
            if with_crit:
                skills["crit_self"] = CRIT_SELF
            battle = _battle(
                [
                    {"generals": [_g("A1", speed=90, intelligence=300,
                                     position="COMMANDER", troop_type="SPEAR",
                                     carried_skills=list(skills))]},
                    {"generals": [_g("B1", speed=60, defense=10,
                                     position="COMMANDER",
                                     troop_type="SPEAR")]},
                ],
                skills=skills, rounds=3, seed=7,
            )
            battle.run()
            return _burn_ticks(battle)

        plain = run(False)
        crit = run(True)
        self.assertGreaterEqual(len(plain), 2)
        self.assertGreaterEqual(len(crit), 2)
        self.assertEqual(
            crit, plain,
            f"施加后才获得的会心状态不应影响跳伤：{crit} vs {plain}",
        )

    def test_dead_source_dot_still_settles(self) -> None:
        # 阵亡施加者的 dot 照常结算（validate 对 fixed_base_damage 放宽）。
        # 施加者必须是副将（主将阵亡直接判负终结战斗）——A2 R1 自尽，
        # A1 存活，灼烧（施加者 A2 已阵亡）在 B1 身上继续跳。
        suicide_burn = {
            "name": "自尽灼烧", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": "burn",
                     "continuous_damage_coefficient": 1.0,
                     "target": "FIXED_ALL_ENEMIES", "duration": 3,
                     "removable": True},
                ]},
                {"event": "ROUND_START", "chance": 1.0,
                 "conditions": {"min_round": 1, "max_round": 1},
                 "actions": [{"type": "damage", "target": "SELF",
                              "damage_type": "WEAPON",
                              "coefficient": 99}]},
            ],
        }
        battle = _battle(
            [
                {"generals": [
                    _g("A1", speed=90, position="COMMANDER",
                       troop_type="SPEAR"),
                    _g("A2", speed=80, intelligence=300,
                       position="DEPUTY_1", troop_type="SPEAR",
                       carried_skills=["suicide_burn"]),
                ]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills={"suicide_burn": suicide_burn}, rounds=3,
        )
        battle.run()
        self.assertEqual(battle.context.units["A2"].troops, 0, "A2 应已自尽")
        ticks = _burn_ticks(battle)
        self.assertGreaterEqual(
            len(ticks), 1, "施加者阵亡后灼烧仍应继续结算")


class CleaveFullPipelineTests(unittest.TestCase):

    def test_cleave_before_damage_dispatched(self) -> None:
        # cleave 派生伤害现在派发 BEFORE_DAMAGE（走完整伤害流程的证据）。
        battle = _battle(
            [
                {"generals": [
                    _g("A1", speed=90, attack=300, position="COMMANDER",
                       troop_type="SPEAR",
                       carried_skills=["probe_burn"]),
                    _g("A2", speed=80, position="DEPUTY_1",
                       troop_type="SPEAR"),
                ]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR",
                                 carried_skills=["cleave_self"])]},
            ],
            skills={"probe_burn": BURN_PROBE, "cleave_self": CLEAVE_SELF},
            rounds=2,
        )
        battle.run()
        cleave_hits = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_type") == "CLEAVE"
        ]
        self.assertTrue(cleave_hits, "群攻派生伤害应发生")
        before_targets = {
            (e.actor_id, e.target_id) for e in _events(battle, "BEFORE_DAMAGE")
        }
        for hit in cleave_hits:
            self.assertIn(
                (hit.actor_id, hit.target_id), before_targets,
                "群攻派生伤害应派发伤害前事件",
            )


class AttributelessFormulaTests(unittest.TestCase):

    def test_new_formula_values(self) -> None:
        # 正常兵力伤害项 ×2：2000 兵 = ceil(2000/10)×2 = 400；
        # 10000 兵 = ceil((log₂10000−9)×100)×2 = 858。
        from types import SimpleNamespace

        self.assertEqual(
            DamageSystem._calculate_attributeless_base_damage(
                SimpleNamespace(troops=2000)), 400)
        self.assertEqual(
            DamageSystem._calculate_attributeless_base_damage(
                SimpleNamespace(troops=10000)), 858)
        self.assertEqual(
            WeaponBaseDamageFormula.troop_damage(2000), 200)
        self.assertEqual(
            WeaponBaseDamageFormula.troop_damage(10000), 429)


if __name__ == "__main__":
    unittest.main()

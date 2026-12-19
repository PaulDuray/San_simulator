# -*- coding: utf-8 -*-
"""v5.12 伤害流程改造：BEFORE_DAMAGE 前移 + 护卫转移终结普攻事件。

口径（用户 2026-12-18 裁决）：「受到伤害前」在目标选取后、防御判定前
（规避是规避伤害，得先有受到伤害前——剑捅过来时躲）；造成伤害前 ≡
受到伤害前（同一次引擎派发拆双视角）；护卫转移后对护卫者从头走伤害
流程（原目标与护卫者各一次）；护卫转移 = 普攻事件结束（突击与普攻命中
后不触发，伤害层事件照发）；连击照常（行动开始时获得的第二次普攻机会）；
护卫来源不可被施加护卫。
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

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

_ESCORT = 'state_id": "escort"'  # noqa: F841（文档性标记）

# ---- 探针战法 ----

# A2（携带者）战前给除自己外全体施加护卫（自己成为护卫来源）。
ESCORT_CASTER = {
    "name": "护卫施加", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "escort", "target": "FIXED_ALL_ALLIES",
         "duration": 5, "removable": True,
         "redirect_damage_types": ["WEAPON"]},
    ]}],
}

# 自施嘲讽（敌普攻锁定自己）——把普攻目标钉在受护者身上。
TAUNT_SELF = {
    "name": "嘲讽自施", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "taunt", "target": "FIXED_ALL_ENEMIES",
         "duration": 4, "removable": True},
    ]}],
}

# 突击探针（目标缺省=继承普攻目标）。
ASSAULT_PROBE = {
    "name": "突击探针", "type": "ASSAULT", "activation_chance": 1.0,
    "triggers": [], "actions": [
        {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.5},
    ],
}

# 普攻命中后标记：命中后给自己施加 burn(0 系数)——计数器。
MARK_AFTER = {
    "name": "命中后标记", "type": "PASSIVE", "target": "SELF",
    "triggers": [{"event": "NORMAL_ATTACK_AFTER", "chance": 1.0,
                  "conditions": {"subject_side": "SELF"},
                  "actions": [
                      {"type": "state", "state_id": "burn", "target": "SELF",
                       "duration": 1, "removable": False,
                       "continuous_damage_coefficient": 0.0},
                  ]}],
}

# 自施 100% 规避。
EVASION_SELF = {
    "name": "规避自施", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "evasion", "target": "SELF",
         "effect_chance": 1.0, "duration": 3, "removable": False},
    ]}],
}

# 自施连击（必发第二段普攻）。
COMBO_SELF = {
    "name": "连击自施", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "combo", "target": "SELF",
         "duration": 3, "removable": False},
    ]}],
}

# 灼烧探针（dot：受击前统率类效果的数据源）。
BURN_PROBE = {
    "name": "灼烧探针", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "burn",
         "continuous_damage_coefficient": 0.5,
         "target": "FIXED_ALL_ENEMIES", "duration": 3, "removable": True},
    ]}],
}


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(teams, *, skills=None, rounds=2, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skills or {},
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _events(battle, name):
    return [e for e in battle.context.event_bus.history
            if e.event_type.name == name]


class BeforeDamageTimingTests(unittest.TestCase):
    """「受到伤害前」在目标选取后、防御判定前派发。"""

    def test_same_timing_dual_perspective(self) -> None:
        # 造成伤害前 ≡ 受到伤害前：不被规避时，引擎 BEFORE_DAMAGE 与
        # 伤害进入次数 1:1（每段伤害流程只派发一次，框架拆双视角）。
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, position="COMMANDER",
                                 troop_type="SPEAR")]},
                {"generals": [_g("B1", speed=60, attack=150,
                                 position="COMMANDER", troop_type="SPEAR")]},
            ],
            rounds=1, seed=7,
        )
        battle.run()
        before = [e for e in _events(battle, "BEFORE_DAMAGE")
                  if not (e.payload or {}).get("is_periodic")]
        dealt = [e for e in _events(battle, "DAMAGE_DEALT")
                 if int((e.payload or {}).get("damage", 0)) > 0]
        self.assertEqual(len(before), len(dealt),
                         "每段伤害流程恰好一次引擎派发（拆双视角同源）")

    def test_evaded_attack_still_dispatches(self) -> None:
        # 规避是规避伤害——先有「受到伤害前」才谈规避：被规避的攻击
        # 照样派发 BEFORE_DAMAGE（伤害 0 笔）。
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, position="COMMANDER",
                                 troop_type="SPEAR",
                                 carried_skills=["evasion_self"])]},
                {"generals": [_g("B1", speed=60, attack=250,
                                 position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills={"evasion_self": EVASION_SELF},
            rounds=1, seed=7,
        )
        battle.run()
        before = [e for e in _events(battle, "BEFORE_DAMAGE")
                  if not (e.payload or {}).get("is_periodic")
                  and e.target_id == "A1"]
        damage_on_a1 = [
            e for e in _events(battle, "DAMAGE_DEALT") if e.target_id == "A1"]
        self.assertGreaterEqual(len(before), 1, "被规避的攻击也应派发")
        self.assertEqual(damage_on_a1, [], "100% 规避下 A1 不应受伤")

    def test_dot_dispatch_unified(self) -> None:
        # dot 挪位后照常派发（is_periodic=True）——统一在防御判定前。
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, attack=1, defense=10,
                                 position="COMMANDER", troop_type="SPEAR")]},
                {"generals": [_g("B1", speed=60, attack=1, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["probe_burn"])]},
            ],
            skills={"probe_burn": BURN_PROBE},
            rounds=2, seed=7,
        )
        battle.run()
        periodic = [e for e in _events(battle, "BEFORE_DAMAGE")
                    if (e.payload or {}).get("is_periodic")]
        self.assertGreater(len(periodic), 0, "dot tick 应派发伤害前事件")


class EscortTransferTests(unittest.TestCase):

    @staticmethod
    def _transfer_battle(*, with_escort=True, b1_skills=(), rounds=1, seed=7):
        return _battle(
            [
                {"generals": [
                    _g("A1受护", speed=80, attack=150, position="COMMANDER",
                       troop_type="SPEAR",
                       carried_skills=["taunt_self"] if with_escort else []),
                    _g("A2护卫者", speed=70, attack=150, position="DEPUTY_1",
                       troop_type="SPEAR",
                       carried_skills=["escort_caster"] if with_escort else []),
                ]},
                {"generals": [
                    _g("B1", speed=90, attack=250, position="COMMANDER",
                       troop_type="SPEAR",
                       carried_skills=list(b1_skills)),
                ]},
            ],
            skills={"escort_caster": ESCORT_CASTER, "taunt_self": TAUNT_SELF,
                    "assault_p": ASSAULT_PROBE, "mark_after": MARK_AFTER,
                    "combo_self": COMBO_SELF},
            rounds=rounds, seed=seed,
        )

    def test_escort_single_dispatch(self) -> None:
        # v5.14：护卫转移前移到伤害流程入口（早于伤害前事件）——每段伤害
        # 流程只对最终伤害目标（护卫者 A2）派发一次，原目标 A1 不派发。
        battle = self._transfer_battle()
        battle.run()
        seq = [(e.actor_id, e.target_id)
               for e in _events(battle, "BEFORE_DAMAGE") if e.actor_id == "B1"]
        self.assertNotIn(("B1", "A1"), seq, "转移早于伤害前——原目标不派发")
        self.assertIn(("B1", "A2"), seq, "伤害前对护卫者派发")
        self.assertEqual({target for _, target in seq}, {"A2"},
                         "攻击者的伤害前只对护卫者派发")

    def test_escort_ends_normal_attack_event(self) -> None:
        # 对照局（无护卫）：突击与普攻命中后照常触发。
        control = self._transfer_battle(
            with_escort=False, b1_skills=["assault_p", "mark_after"])
        control.run()
        control_assault = [
            e for e in _events(control, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_skill_id") == "assault_p"]
        control_marks = [
            e for e in _events(control, "STATE_APPLIED")
            if (e.payload or {}).get("source_skill_id") == "mark_after"]
        self.assertGreater(len(control_assault), 0, "对照局突击应触发")
        self.assertGreater(len(control_marks), 0, "对照局命中后应触发")

        # 转移局：突击 0 次、命中后 0 次；伤害层事件照落护卫者。
        battle = self._transfer_battle(b1_skills=["assault_p", "mark_after"])
        battle.run()
        assault = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_skill_id") == "assault_p"]
        marks = [
            e for e in _events(battle, "STATE_APPLIED")
            if (e.payload or {}).get("source_skill_id") == "mark_after"]
        self.assertEqual(assault, [], "护卫转移后突击不应触发")
        self.assertEqual(marks, [], "护卫转移后普攻命中后不应触发")
        b1_to_a2 = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if e.actor_id == "B1" and e.target_id == "A2"
            and (e.payload or {}).get("source_skill_id") is None]
        self.assertGreater(len(b1_to_a2), 0, "普攻伤害应照落护卫者")
        # 注：DAMAGE_RECEIVED 是框架内部拆派事件（不上引擎总线），其行为
        # 由伤害层事件照常派发（DAMAGE_DEALT 落护卫者）+ 受击反击类战法
        # 挂 DAMAGE_RECEIVED 照常触发共同保证（见 test_st_dian_wei 回归）。

    def test_combo_still_triggers_after_redirect(self) -> None:
        # 连击是行动开始时获得的第二次普攻机会，与第一次命中无关
        #（用户确认）——护卫转移后连击照常。
        battle = self._transfer_battle(
            b1_skills=["combo_self"], rounds=1, seed=7)
        battle.run()
        b1_attacks = [e for e in _events(battle, "NORMAL_ATTACK")
                      if e.actor_id == "B1"]
        self.assertGreaterEqual(
            len(b1_attacks), 2, f"转移后连击应照常触发：{len(b1_attacks)} 次普攻")


class EscortApplicationRuleTests(unittest.TestCase):

    def test_escort_source_rejected(self) -> None:
        # 护卫来源不可被施加护卫：A2 给 A1 施加护卫后（成为来源），
        # 再给自己施加 → STATE_APPLICATION_REJECTED(ESCORT_SOURCE_PRESENT)。
        give_self = {
            "name": "给自己护卫", "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                          "actions": [
                              {"type": "state", "state_id": "escort",
                               "target": "SELF", "duration": 5,
                               "removable": True}]}],
        }
        battle = _battle(
            [
                {"generals": [
                    _g("A1", speed=80, position="COMMANDER",
                       troop_type="SPEAR"),
                    _g("A2", speed=70, position="DEPUTY_1",
                       troop_type="SPEAR",
                       carried_skills=["escort_caster", "give_self"]),
                ]},
                {"generals": [_g("B1", speed=50, attack=1,
                                 position="COMMANDER", troop_type="SPEAR")]},
            ],
            skills={"escort_caster": ESCORT_CASTER, "give_self": give_self},
            rounds=1, seed=7,
        )
        battle.run()
        rejected = [
            e for e in _events(battle, "STATE_APPLICATION_REJECTED")
            if (e.payload or {}).get("reason") == "ESCORT_SOURCE_PRESENT"]
        self.assertEqual(len(rejected), 1, "护卫来源施加护卫应恰好被拒一次")
        self.assertEqual(rejected[0].target_id, "A2")
        held_by_a2 = [
            e for e in _events(battle, "STATE_APPLIED")
            if e.target_id == "A2"
            and (e.payload or {}).get("state_id") == "escort"]
        self.assertEqual(held_by_a2, [], "A2 不应实际持有护卫")


if __name__ == "__main__":
    unittest.main()

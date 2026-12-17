# -*- coding: utf-8 -*-
"""百战无怯（st_bai_zhan_wu_qie，v5.10 率土批次）。

口径（用户 2026-12-17 确认）：整段限副将。开局 3 层封顶（每层受到攻击
与策略伤害降低 20%，instance 层代数池相加 = 最多 60%）；每回合开始时、
每次受到兵刃/谋略伤害后各掉 1 层并回血（恢复率 200% 受智力影响，
无层不回血）；造成伤害后（任意来源）+1 层不超 3；受击掉层发生在本次
伤害结算之后（本次伤害仍按掉层前减伤结算）。

注：战斗结束会清场（STATE_CLEARED_ON_BATTLE_END），终态层数断言一律用
订阅式快照（每次状态事件后数同组实例数）。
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

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

_BAI_ZHAN_LIB = {
    "st_bai_zhan_wu_qie": _LIB["skill_library"]["st_bai_zhan_wu_qie"],
}

# 无组对照探针：另一来源的 incoming_down 层（验证 stack_group 隔离）。
_OTHER_REDUCTION = {
    "name": "他源减伤", "type": "PASSIVE", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "arena_incoming_down",
         "target": "SELF", "rate": 0.1, "duration": 99},
    ]}],
}
# 嘲讽探针：给敌方施加嘲讽（持有者被迫普攻施加者=副将）——受击类
# 断言摆脱目标随机掷点。注意 taunt 语义：施加给被打的人，不是自己。
_TAUNT_PROBE = {
    "name": "嘲讽探针", "type": "PASSIVE", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "taunt", "target": "FIXED_ALL_ENEMIES",
         "duration": 99, "removable": True},
    ]}],
}


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(teams, *, skill_lib=None, rounds=4, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skill_lib or {},
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _history(battle, *names):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name in names
    ]


def _group_layers(battle, unit_id="A2") -> int:
    """本战法 stack_group 的实时减伤层数。"""
    return sum(
        1
        for inst in battle.context.states.find(
            owner_id=unit_id, state_id="arena_incoming_down"
        )
        if getattr(inst.runtime_params, "stack_group", None)
        == "st_bai_zhan_wu_qie"
    )


def _track_group_layers(battle, unit_id="A2") -> list[int]:
    """每次状态事件后快照同组层数（避开战斗结束清场）。"""
    seq: list[int] = []

    def snap(_event) -> None:
        seq.append(_group_layers(battle, unit_id))

    for event_type in (
        EventType.STATE_APPLIED, EventType.STATE_REMOVED,
        EventType.STATE_EXPIRED,
    ):
        battle.context.event_bus.subscribe(event_type, snap)
    return seq


def _track_heals(battle, unit_id="A2") -> list[int]:
    """unit_id 的每次实际回血量。"""
    amounts: list[int] = []

    def snap(event) -> None:
        if getattr(event, "target_id", None) == unit_id:
            payload = event.payload or {}
            amount = int(payload.get("actual_recovery", 0) or 0)
            if amount > 0:
                amounts.append(amount)

    battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, snap)
    return amounts


def _deputy_team(*, attack=200, with_skill=True, solo=False):
    # solo = 单副将队（唯一目标，敌普攻必打 A2——避免随机目标选择
    # 让受击类断言依赖 seed 的目标掷点）。
    if solo:
        return [
            _g("副将", speed=50, attack=attack, position="DEPUTY_1",
               inherent_skill="st_bai_zhan_wu_qie" if with_skill else None),
        ]
    return [
        _g("主将", speed=90, attack=1, position="COMMANDER"),
        _g("副将", speed=50, attack=attack, position="DEPUTY_1",
           inherent_skill="st_bai_zhan_wu_qie" if with_skill else None),
    ]


class ShapeTests(unittest.TestCase):

    def test_skill_shape(self) -> None:
        skill = _LIB["skill_library"]["st_bai_zhan_wu_qie"]
        self.assertEqual(skill["name"], "百战无怯")
        self.assertEqual(skill["type"], "PASSIVE")
        t1, t2, t3, t4 = skill["triggers"]
        self.assertEqual(t1["event"], "PRE_BATTLE_SKILL")
        self.assertEqual(
            t1["conditions"], {"owner_position": "NOT_COMMANDER"}
        )
        rep = t1["actions"][0]
        self.assertEqual((rep["type"], rep["min"], rep["max"]),
                         ("repeat", 3, 3))
        self.assertEqual(t2["event"], "DAMAGE_DEALT")
        self.assertEqual(
            t2["conditions"],
            {"subject_side": "SELF", "owner_position": "NOT_COMMANDER"},
        )
        self.assertEqual(t3["event"], "ROUND_START")
        self.assertEqual(t4["event"], "DAMAGE_RECEIVED")
        self.assertEqual(
            t4["conditions"],
            {"subject_side": "SELF", "damage_types": ["WEAPON", "STRATEGY"],
             "owner_position": "NOT_COMMANDER"},
        )
        state = t2["actions"][0]
        self.assertEqual(state["state_id"], "arena_incoming_down")
        self.assertEqual(state["rate"], 0.2)
        self.assertEqual(state["stack_mode"], "instance")
        self.assertEqual(state["max_stacks"], 3)
        self.assertEqual(state["stack_group"], "st_bai_zhan_wu_qie")
        for trigger in (t3, t4):
            cond = trigger["actions"][0]
            self.assertEqual(cond["type"], "conditional")
            branch = cond["branches"][0]
            remove, recovery = branch["actions"]
            self.assertEqual(remove["type"], "remove_state")
            self.assertEqual(remove["count"], 1)
            self.assertEqual(remove["stack_group"], "st_bai_zhan_wu_qie")
            self.assertEqual(recovery["heal_coefficient"], 2.0)


class LayerCycleTests(unittest.TestCase):
    """层数循环：开局 3 层、掉层回血、造伤回层。"""

    def test_initial_three_layers(self) -> None:
        battle = _battle(
            [
                {"generals": _deputy_team()},
                {"generals": [_g("敌", speed=60, attack=1,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=1, seed=7,
        )
        seq = _track_group_layers(battle)
        battle.run()
        self.assertEqual(max(seq, default=0), 3, "开局应直接 3 层")
        self.assertEqual(seq[-1], 2, "第 1 回合开始掉 1 层（3 → 2）")

    def test_layers_reduce_damage(self) -> None:
        # 同 seed 对照：带百战无怯的副将受敌普攻伤害明显更低（有减伤层）。
        # 嘲讽探针锁定敌普攻打副将（摆脱目标随机掷点）。
        def _run(with_skill: bool) -> int:
            battle = _battle(
                [
                    {"generals": [
                        _g("主将", speed=90, attack=1, position="COMMANDER"),
                        _g("副将", speed=50, position="DEPUTY_1",
                           inherent_skill=(
                               "st_bai_zhan_wu_qie" if with_skill else None),
                           carried_skills=["probe_taunt"]),
                    ]},
                    {"generals": [_g("敌", speed=60, attack=150,
                                     position="COMMANDER")]},
                ],
                skill_lib={**_BAI_ZHAN_LIB, "probe_taunt": _TAUNT_PROBE},
                rounds=1, seed=7,
            )
            battle.run()
            hits = [
                int((e.payload or {}).get("damage", 0))
                for e in _history(battle, "DAMAGE_DEALT")
                if e.target_id == "A2"
                and str((e.payload or {}).get("source_type", "")).upper()
                == "NORMAL_ATTACK"
                and int((e.payload or {}).get("damage", 0)) > 0
            ]
            return sum(hits)

        with_damage = _run(True)
        without_damage = _run(False)
        self.assertGreater(without_damage, 0, "对照局副将应受伤")
        self.assertLess(
            with_damage, without_damage * 0.8,
            f"带百战无怯受伤应明显更低：{with_damage} vs {without_damage}",
        )

    def test_round_start_drops_and_heals(self) -> None:
        # 敌有破防攻击力：回合开始掉层（满血回 0 不出事件）、
        # 受击掉层时已受伤 → 回血量 > 0。
        battle = _battle(
            [
                {"generals": _deputy_team()},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=1, seed=7,
        )
        seq = _track_group_layers(battle)
        heals = _track_heals(battle)
        battle.run()
        self.assertEqual(max(seq, default=0), 3, "开局 3 层")
        self.assertTrue(
            any(after == before - 1 for before, after in zip(seq, seq[1:])),
            "第 1 回合开始应掉 1 层（3 → 2）",
        )
        self.assertTrue(heals, "掉层时应回血（TROOPS_RECOVERED > 0）")

    def test_damage_taken_drops_and_heals(self) -> None:
        # 第 1 回合轨迹（固定 seed）：开局 3 层 → 回合开始掉 1（2）→
        # 受敌普攻掉 1（1）→ 副将普攻造伤回 1（2）。
        battle = _battle(
            [
                {"generals": _deputy_team()},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=1, seed=7,
        )
        seq = _track_group_layers(battle)
        heals = _track_heals(battle)
        battle.run()
        self.assertEqual(max(seq, default=0), 3)
        drops = sum(
            1 for before, after in zip(seq, seq[1:]) if after == before - 1
        )
        self.assertGreaterEqual(
            drops, 2, f"回合开始 + 受击各掉 1 层：{seq}"
        )
        self.assertGreaterEqual(len(heals), 1, "掉层时应回血")

    def test_no_layer_no_heal(self) -> None:
        # 副将不造伤（attack 1 打不动高防敌）→ 层不回补；嘲讽探针锁定
        # 敌普攻全打副将。层数：R1 开始掉 1 + R1 受击掉 1 + R2 开始掉 1
        # （耗尽）→ R2 受击起无层 → 不再回血。回血 > 0 恰好 2 次
        # （R1 受击 + R2 开始，R1 开始时满血回 0 不出事件）。
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER"),
                    _g("副将", speed=50, attack=1, position="DEPUTY_1",
                       inherent_skill="st_bai_zhan_wu_qie",
                       carried_skills=["probe_taunt"]),
                ]},
                {"generals": [_g("敌", speed=60, attack=150, defense=500,
                                 position="COMMANDER")]},
            ],
            skill_lib={**_BAI_ZHAN_LIB, "probe_taunt": _TAUNT_PROBE},
            rounds=3, seed=7,
        )
        seq = _track_group_layers(battle)
        heals = _track_heals(battle)
        battle.run()
        self.assertEqual(
            min(seq[len([1 for _ in seq[:3]]):], default=0), 0,
            "层应耗尽（无造伤回补）",
        )
        self.assertLessEqual(
            len(heals), 2,
            f"3 层各绑定一次回血、层尽后不再回血：{len(heals)} 次 {seq}",
        )

    def test_damage_dealt_gains_layer(self) -> None:
        # 副将普攻敌方（造成伤害）后回层：层数轨迹中出现过 +1 回升。
        battle = _battle(
            [
                {"generals": _deputy_team(attack=300)},
                {"generals": [_g("敌", speed=60, attack=1, defense=10,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=1, seed=7,
        )
        seq = _track_group_layers(battle)
        battle.run()
        self.assertEqual(max(seq, default=0), 3, "开局 3 层")
        self.assertTrue(
            any(after == before + 1 for before, after in zip(seq, seq[1:])),
            f"造成伤害后应回层（轨迹中出现 +1）：{seq}",
        )

    def test_cap_three(self) -> None:
        battle = _battle(
            [
                {"generals": _deputy_team(attack=300)},
                {"generals": [_g("敌", speed=60, attack=1, defense=10,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=2, seed=7,
        )
        seq = _track_group_layers(battle)
        battle.run()
        self.assertLessEqual(max(seq, default=0), 3, "层数封顶 3")

    def test_commander_inactive(self) -> None:
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=50, position="COMMANDER",
                       inherent_skill="st_bai_zhan_wu_qie"),
                    _g("副将", speed=90, attack=1, position="DEPUTY_1"),
                ]},
                {"generals": [_g("敌", speed=60, attack=150,
                                 position="COMMANDER")]},
            ],
            skill_lib=_BAI_ZHAN_LIB, rounds=2, seed=7,
        )
        seq = _track_group_layers(battle, "A1")
        heals = _track_heals(battle, "A1")
        battle.run()
        self.assertEqual(max(seq, default=0), 0, "主将不应有层")
        self.assertEqual(heals, [], "主将不应回血")


class StackGroupIsolationTests(unittest.TestCase):

    def _isolation_battle(self, *, rounds):
        battle = _battle(
            [
                {"generals": [
                    _g("主将", speed=90, attack=1, position="COMMANDER"),
                    _g("副将", speed=50, position="DEPUTY_1",
                       inherent_skill="st_bai_zhan_wu_qie",
                       carried_skills=["other_reduction"]),
                ]},
                {"generals": [_g("敌", speed=60, attack=1,
                                 position="COMMANDER")]},
            ],
            skill_lib={**_BAI_ZHAN_LIB,
                       "other_reduction": _OTHER_REDUCTION},
            rounds=rounds, seed=7,
        )
        return battle

    @staticmethod
    def _other_layers(battle, unit_id="A2") -> int:
        return sum(
            1
            for inst in battle.context.states.find(
                owner_id=unit_id, state_id="arena_incoming_down"
            )
            if getattr(inst.runtime_params, "stack_group", None) is None
        )

    def test_other_source_layer_not_removed(self) -> None:
        # 他源（无组）incoming_down 实例不被百战无怯的 remove_state 误删。
        battle = self._isolation_battle(rounds=4)
        other_seq: list[int] = []
        seq = _track_group_layers(battle)

        def snap_other(_event) -> None:
            other_seq.append(self._other_layers(battle))

        for event_type in (
            EventType.STATE_APPLIED, EventType.STATE_REMOVED,
            EventType.STATE_EXPIRED,
        ):
            battle.context.event_bus.subscribe(event_type, snap_other)
        battle.run()
        self.assertEqual(max(other_seq, default=0), 1,
                         "他源层应存在（开局施加 1 个）")
        self.assertEqual(other_seq[-1], 1,
                         "他源减伤层（无组）不应被百战无怯的 remove_state 误删")
        self.assertIn(
            0, seq[3:],
            f"本战法的层按组计数独立耗尽（开局 3 层后掉到过 0）：{seq}",
        )

    def test_grouped_counting_ignores_other_source(self) -> None:
        # 他源层不占本战法的 max_stacks 名额：开局仍能拿满 3 层。
        battle = self._isolation_battle(rounds=1)
        seq = _track_group_layers(battle)
        battle.run()
        self.assertEqual(
            max(seq, default=0), 3,
            "他源层不占名额：开局仍应拿满 3 层",
        )


if __name__ == "__main__":
    unittest.main()

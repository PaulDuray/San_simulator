# -*- coding:utf-8 -*-
"""击其惰归（ji_qi_tuo_gui，v4.82）：记录状态 + 行动开始分支结算。

口径（用户 2026-12-05 指定架构）：不做准备战法——施加特殊状态记录受伤数值，
下次行动前在 on_action_start_states 阶段按累计值分支：≥ 20% 最大兵力 →
治疗 296%×统率 + 谋略减伤 25%（统率缩放 250/350/1 封顶 50%）持续 1 回合；
否则对敌军全体兵刃 154%；结算后移除、再发动刷新重记。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]


def _g(name, speed=100, **extra):
    base = {"name": name, "attack": 300, "defense": 300, "speed": speed,
            "intelligence": 100, "troops": 20000}
    base.update(extra)
    return base


def _battle(*, threshold, striker_coeff=2.5, striker_type="STRATEGY",
            activation=1.0, rounds=3, seed=3):
    special = json.loads(json.dumps(_SPECIAL))
    special["ji_qi_tuo_gui"]["effects"][1]["threshold_ratio"] = threshold
    lib = {
        "ji_qi_tuo_gui": {
            "id": "ji_qi_tuo_gui", "type": "ACTIVE",
            "activation_chance": activation, "target": "SELF",
            "apply_states": [{"state_id": "ji_qi_tuo_gui", "duration": 99}],
        },
        "striker": {
            "id": "striker", "type": "ACTIVE", "activation_chance": 1.0,
            "damage": [{"type": striker_type, "coefficient": striker_coeff}],
        },
    }
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": lib,
        "special_states": special,
        "teams": [
            {"generals": [_g("甲", speed=300, defense=350,
                              inherent_skill="ji_qi_tuo_gui")]},
            {"generals": [_g("乙", speed=50, intelligence=200,
                              inherent_skill="striker")]},
        ],
    })
    return build_battle(config, seed=seed)


def _events(battle, event_type, **filters):
    out = []
    for e in battle.context.event_bus.history:
        if e.event_type.name != event_type:
            continue
        p = e.payload or {}
        if all(p.get(k) == v for k, v in filters.items()):
            out.append(e)
    return out


class ShapeTests(unittest.TestCase):

    def test_definition_shape(self) -> None:
        effects = _SPECIAL["ji_qi_tuo_gui"]["effects"]
        self.assertEqual(effects[0]["kind"], "track_damage_taken")
        branch = effects[1]
        self.assertEqual(branch["kind"], "action_start_damage_branch")
        self.assertEqual(branch["threshold_ratio"], 0.2)
        self.assertEqual(branch["heal_coefficient"], 2.96)
        self.assertEqual(branch["heal_attribute"], "DEFENSE")
        buff = branch["buff_state"]
        self.assertEqual(buff["state_id"], "arena_incoming_down")
        self.assertEqual(buff["rate"], 0.25)
        self.assertEqual(buff["rate_scaling"],
                         {"attribute": "DEFENSE", "a": 250, "b": 350, "c": 1})
        self.assertEqual(buff["rate_cap"], 0.5)
        self.assertEqual(branch["fallback_damage_type"], "WEAPON")
        self.assertEqual(branch["fallback_coefficient"], 1.54)

    def test_entry_shape(self) -> None:
        entry = _LIB["skill_library"]["ji_qi_tuo_gui"]
        self.assertEqual(entry["type"], "ACTIVE")
        self.assertEqual(entry["activation_chance"], 0.4)
        self.assertEqual(entry["apply_states"],
                         [{"state_id": "ji_qi_tuo_gui", "duration": 99}])


class BehaviorTests(unittest.TestCase):

    def test_true_branch_heals_and_reduces_strategy(self) -> None:
        # 阈值 0.1：乙一回合谋略伤害即超（20000×0.1=2000）。
        battle = _battle(threshold=0.1)
        battle.run()
        heals = _events(battle, "TROOPS_RECOVERED")
        self.assertTrue(heals, "真分支恢复兵力")
        buffs = [
            e for e in _events(battle, "STATE_APPLIED",
                               state_id="arena_incoming_down")
            if e.target_id == "A1"
        ]
        self.assertTrue(buffs, "真分支施加谋略减伤")
        params = buffs[0].payload.get("runtime_params")
        rate = getattr(params, "rate", None)
        if rate is None and isinstance(params, dict):
            rate = params.get("rate")
        # 统率 350 → 0.25 × (350+250)/350 ≈ 0.4286（< 0.5 封顶）
        self.assertAlmostEqual(float(rate), 0.4286, places=3)
        # 谋略减伤生效：乙第二回合对甲的谋略伤害显著低于第一回合（减伤后）
        taken = [
            e.payload.get("damage")
            for e in _events(battle, "DAMAGE_DEALT",
                             source_skill_id="striker")
            if e.target_id == "A1"
        ]
        self.assertGreaterEqual(len(taken), 2)
        self.assertLess(taken[1], taken[0] * 0.75,
                        "减伤施加后受到的谋略伤害显著降低")

    def test_false_branch_aoe_weapon(self) -> None:
        # 阈值 0.9：受伤达不到 → 假分支对敌军全体兵刃 154%。
        battle = _battle(threshold=0.9, rounds=2)
        battle.run()
        aoe = [
            e for e in _events(battle, "DAMAGE_DEALT")
            if e.payload.get("source_skill_id") == "ji_qi_tuo_gui"
        ]
        self.assertTrue(aoe, "假分支由战法身份造成伤害")
        self.assertEqual(
            {e.payload.get("damage_type") for e in aoe}, {"WEAPON"}
        )

    def test_settled_state_removed_and_reapplied(self) -> None:
        # 结算后移除；甲每次行动再发动（activation 1.0）重新施加。
        battle = _battle(threshold=0.9, rounds=2)
        battle.run()
        removed = _events(battle, "STATE_REMOVED", state_id="ji_qi_tuo_gui")
        applied = _events(battle, "STATE_APPLIED", state_id="ji_qi_tuo_gui")
        self.assertTrue(removed, "结算后移除记录状态")
        self.assertGreaterEqual(len(applied), 2, "再发动重新施加")

    def test_tracking_accumulates_any_damage_type(self) -> None:
        # 记录不分类型：兵刃 + 谋略都累计（用账本终值验证量级）。
        special = json.loads(json.dumps(_SPECIAL))
        special["ji_qi_tuo_gui"]["effects"][1]["threshold_ratio"] = 0.9
        lib = {
            "ji_qi_tuo_gui": {
                "id": "ji_qi_tuo_gui", "type": "ACTIVE",
                "activation_chance": 1.0, "target": "SELF",
                "apply_states": [{"state_id": "ji_qi_tuo_gui", "duration": 99}],
            },
            "striker": {
                "id": "striker", "type": "ACTIVE", "activation_chance": 1.0,
                "damage": [
                    {"type": "WEAPON", "coefficient": 1.0},
                    {"type": "STRATEGY", "coefficient": 1.0},
                ],
            },
        }
        config = parse_config({
            "max_rounds": 2, "seed": 3,
            "skill_library": lib,
            "special_states": special,
            "teams": [
                {"generals": [_g("甲", speed=300, defense=350,
                                  inherent_skill="ji_qi_tuo_gui")]},
                {"generals": [_g("乙", speed=50, intelligence=200,
                                  inherent_skill="striker")]},
            ],
        })
        battle = build_battle(config, seed=3)
        battle.run()
        ledger = battle.context.metadata.get("arena_tracked_damage") or {}
        values = [v for v in ledger.values()]
        self.assertTrue(values, "账本有累计")
        # 乙两回合每回合一组（兵刃+谋略），累计应为正数且跨类型
        self.assertGreater(values[0], 0)


if __name__ == "__main__":
    unittest.main()

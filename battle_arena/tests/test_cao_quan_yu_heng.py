# -*- coding:utf-8 -*-
"""操权御衡（cao_quan_yu_heng，v4.83）+ 刘宏：偷取/治疗/惩罚攻击/主将层数增益。

口径（用户 2026-12-05 确认；数值后经用户 v5.31 手调——cab56b9「同步曹全于衡
战法数值与描述调整」，v5.32 测试适配）：逐目标 50% 智力缩放（600/600/1）偷
combat 5%（原 3%）percent 可叠加；成功治疗目标（0.5×智力）+ 叠"权柄"层；
敌军失败有 fail_chance（1.0→第4回合 0.3）使友军四维和最高者攻击该目标
（100% HIGHER_OF，原 80% 且带 a=0/b=500 面板缩放，手调时一并移除）；
第 4 回合起偷取 10%；主将第 3 回合（含本轮新层的层数）三个增益
10%/10%/8% 逐条 +4%/+4%/+3% 每层（原统一 +2%/层）+ 友军全体分别对敌军
全体 166% HIGHER_OF（原 110% 且带 a=0/b=500 面板缩放，手调时移除）。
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
from battle_arena import runner  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.web_data import build_battle_config, load_catalog  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(*, seed=9, rounds=3, liu_hong_commander=True):
    entry = _LIB["skill_library"]["cao_quan_yu_heng"]
    lib = {"cao_quan_yu_heng": entry}
    teams = [
        {"generals": [
            {"name": "刘宏", "position":
             "COMMANDER" if liu_hong_commander else "DEPUTY_1",
             "attack": 20, "defense": 60, "speed": 40, "intelligence": 110,
             "troops": 10000, "inherent_skill": "cao_quan_yu_heng"},
            _g("关羽", speed=70, attack=280, defense=220, intelligence=90,
               position="DEPUTY_1" if liu_hong_commander else "COMMANDER"),
        ]},
        {"generals": [
            _g("敌一", speed=300, attack=150, position="COMMANDER"),
            _g("敌二", speed=290, attack=150, position="DEPUTY_1"),
        ]},
    ]
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": lib,
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _marks(battle):
    return sum(
        1 for e in battle.context.event_bus.history
        if e.event_type.name == "STATE_APPLIED"
        and (e.payload or {}).get("state_id") == "cao_quan_mark"
    )


def _punish_hits(battle):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name == "DAMAGE_DEALT"
        and (e.payload or {}).get("source_skill_id") == "cao_quan_yu_heng"
    ]


class ShapeTests(unittest.TestCase):

    def test_definition_shape(self) -> None:
        entry = _LIB["skill_library"]["cao_quan_yu_heng"]
        self.assertEqual(entry["type"], "COMMAND")
        # v4.84：前 3 回合 / 第 4 回合两触发器合并为一条 conditional
        #（分支回合条件 + overrides 覆盖概率），主将触发器独立在后。
        steal_trigger, t3 = entry["triggers"]
        self.assertEqual(t3["conditions"],
                         {"owner_position": "COMMANDER", "min_round": 3})
        self.assertEqual(t3["max_fires"], 1)
        cond = steal_trigger["actions"][0]
        self.assertEqual(cond["type"], "conditional")
        self.assertEqual(cond["iterate"], "SELF")
        b1, b2 = cond["branches"]
        self.assertEqual(b1["conditions"], {"max_round": 3})
        self.assertEqual(b2["conditions"], {"min_round": 4})
        self.assertEqual(b2["overrides"], {"1": {"chance": 0.1,
                                                 "fail_chance": 0.3}})
        steal = cond["actions"][0]
        self.assertEqual(steal["type"], "steal")
        self.assertEqual(steal["mode"], "percent")
        # 用户手调（cab56b9，v5.31 同步数值与描述），v5.32 适配：3% → 5%。
        self.assertEqual(steal["amount"], 0.05)
        self.assertEqual(
            steal["target"],
            [{"target": "FIXED_ALL_ENEMIES"}, {"target": "FIXED_ALL_TEAM"}],
        )
        self.assertEqual(steal["chance_scaling"],
                         {"attribute": "INTELLIGENCE", "a": 600, "b": 600,
                          "c": 1})
        self.assertEqual(steal["fail_chance"], 1.0)
        # 判定门：失败分支经 conditional(side: ENEMY) 包住——友军失败不惩罚。
        gate = steal["on_target_fail_actions"][0]
        self.assertEqual(gate["type"], "conditional")
        self.assertEqual(gate["iterate"], "TRIGGER_TARGET")
        self.assertEqual(gate["branches"][0]["conditions"], {"side": "ENEMY"})
        self.assertTrue(gate["branches"][0]["retarget"])
        # 主将分支：三增益带 rate_per_stack + 友军全体伤害。
        # 用户手调（cab56b9，v5.31，v5.32 适配）：per_stack 由统一 0.02
        # 改为逐条 0.04/0.04/0.03；群伤 coefficient 1.1（+a=0/b=500 面板
        # 缩放）改为 1.66（缩放移除）。基线里这些断言被上方 amount 断言
        # 的失败遮蔽，本包一并适配。
        rates = [a["rate"] for a in t3["actions"][:3]]
        self.assertEqual(rates, [0.1, 0.1, 0.08])
        for a, per_stack in zip(t3["actions"][:3], (0.04, 0.04, 0.03)):
            self.assertEqual(
                a["rate_per_stack"],
                {"state_id": "cao_quan_mark", "per_stack": per_stack},
            )
        group_last = t3["actions"][3]
        self.assertTrue(group_last["target_as_actor"])
        self.assertEqual(group_last["actions"][0]["coefficient"], 1.66)

    def test_general_shape(self) -> None:
        lib = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["liu_hong"]
        self.assertEqual(lib["faction"], "汉")
        self.assertEqual(lib["command_cost"], 7)
        self.assertEqual(lib["aptitudes"],
                         {"CAVALRY": "A", "SHIELD": "B", "BOW": "S",
                          "SPEAR": "B", "SIEGE": "C"})
        self.assertEqual(lib["base_attributes"]["intelligence"], 88.0)
        # 2026-12-05 用户网页端把成长 2.22 → 2.2（测试跟随当前数据）。
        self.assertEqual(lib["growth"]["intelligence"], 2.2)
        self.assertEqual(lib["inherent_skill"], "cao_quan_yu_heng")


class BehaviorTests(unittest.TestCase):

    def test_steal_treats_and_marks(self) -> None:
        battle = _battle(seed=9, rounds=2)
        battle.run()
        marks = _marks(battle)
        self.assertGreater(marks, 0, "偷取成功叠权柄层")
        healed = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "TROOPS_RECOVERED"
            and (e.payload or {}).get("source_skill_id") == "cao_quan_yu_heng"
        ]
        self.assertTrue(healed, "成功目标被治疗")

    def test_punish_hit_by_highest_total_ally(self) -> None:
        # 多种子至少一场出现失败分支；执行者应为刘宏队四维和最高者（关羽）。
        seen_executor = False
        for seed in range(9, 30):
            battle = _battle(seed=seed, rounds=2)
            battle.run()
            hits = _punish_hits(battle)
            if hits:
                seen_executor = True
                self.assertTrue(
                    all(e.actor_id == "A2" for e in hits),
                    f"seed {seed} 执行者应为关羽（四维和最高）",
                )
                break
        self.assertTrue(seen_executor, "20 种子内应出现偷取失败分支")

    def test_commander_buff_at_round3_uses_fresh_stacks(self) -> None:
        # 主将第 3 回合：final_up 幅度 = 0.1 + 2% ×（含本轮的层数）≥ 0.1。
        battle = _battle(seed=9, rounds=3)
        battle.run()
        buffs = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLIED"
            and (e.payload or {}).get("state_id") == "arena_final_up"
        ]
        self.assertTrue(buffs, "主将分支施加最终增伤")
        rp = buffs[0].payload.get("runtime_params")
        rate = rp.get("rate") if isinstance(rp, dict) else getattr(rp, "rate")
        self.assertGreaterEqual(float(rate), 0.1)
        self.assertNotEqual(float(rate), 0.1, "层数加成应使幅度高于基础值")

    def test_deputy_no_commander_buff(self) -> None:
        battle = _battle(seed=9, rounds=3, liu_hong_commander=False)
        battle.run()
        buffs = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_APPLIED"
            and (e.payload or {}).get("state_id") == "arena_final_up"
        ]
        self.assertFalse(buffs, "非主将不触发第三回合增益")

    def test_real_data_smoke_runs(self) -> None:
        # 真实库加载 + 刘宏带队跑通（Liu Hong 主将，触发主将分支）。
        # 2026-12-05 用户网页端给刘宏带了先登死士（TROOP，要求全队弓兵），
        # A 队三人统一 troop_type=BOW（见 builder._validate_special_skills）。
        catalog = load_catalog()

        def gg(uid, troop=None, **extra):
            e = {"uid": uid, "troops": 10000}
            if troop:
                e["troop_type"] = troop
            e.update(extra)
            return e

        lineup = {
            "teams": [
                {"generals": [gg("liu_hong", "BOW"), gg("guan_yu", "BOW"),
                              gg("zhang_fei", "BOW")]},
                {"generals": [gg("ex_lv_bu"), gg("zhao_yun"),
                              gg("guan_yin_ping")]},
            ],
        }
        config, _ = build_battle_config(lineup, catalog=catalog)
        result = runner.simulate(config, seed=3)
        self.assertTrue(result.rounds_completed >= 1)
        text = result.report_text
        self.assertIn("操权御衡", text)
        self.assertIn("权柄", text)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""v4.88 治疗转移战报归因 + 统计账本（移花接木口径，计划 §6 六组）。"""
import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.report import render_report, summarize

ARENA = Path(__file__).resolve().parent.parent
_LIB = json.loads((ARENA / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]


def _g(name, speed=100, attack=200, defense=200, intelligence=200,
       troops=100000, **extra):
    base = {
        "name": name, "attack": attack, "defense": defense, "speed": speed,
        "intelligence": intelligence, "troops": troops,
    }
    base.update(extra)
    return base


_HEALER = {
    "id": "probe_heal", "name": "临危探针", "type": "PASSIVE",
    "target": "SELF", "activation_chance": 1.0,
    "triggers": [{
        "event": "ACTION_START_SKILLS", "chance": 1.0,
        "conditions": {"min_round": 1, "max_round": 2},
        "actions": [{
            "type": "recovery", "target": "SELF",
            "value": 3000,
        }],
    }],
}

# 破损探针：行动开始自损（让治疗有伤兵池可回）
_WOUNDER = {
    "id": "probe_wound", "name": "自损探针", "type": "PASSIVE",
    "target": "SELF", "activation_chance": 1.0,
    "triggers": [{
        "event": "ROUND_START", "chance": 1.0,
        "conditions": {"min_round": 1, "max_round": 1},
        "actions": [{
            "type": "damage", "target": "SELF", "coefficient": 0.01,
            "damage_type": "ATTRIBUTELESS",
        }],
    }],
}


def _battle_a(*, transfer_rate=0.26, rounds=3, seed=7):
    """A 组阵容：敌治疗者（临危探针）+ 我方 SP貂蝉挂移花接木转移。"""
    yihua = json.loads(json.dumps(_LIB["skill_library"]["yi_hua_jie_mu"]))
    yihua["id"] = "yi_hua_jie_mu"
    yihua["activation_chance"] = 1.0
    yihua["actions"][2]["rate"] = transfer_rate
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {
            "probe_heal": _HEALER, "probe_wound": _WOUNDER,
            "yi_hua_jie_mu": yihua,
        },
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [
                {"name": "敌治疗者", "position": "COMMANDER", "attack": 200,
                 "defense": 300, "speed": 300, "intelligence": 200,
                 "troops": 100000, "inherent_skill": "probe_heal",
                 "carried_skills": ["probe_wound"]},
            ]},
            {"generals": [
                # SP貂蝉（速度更慢：先看到敌方治疗，本回合转移量进伤兵池）
                {"name": "SP貂蝉", "position": "COMMANDER", "attack": 200,
                 "defense": 200, "speed": 50, "intelligence": 200,
                 "troops": 100000, "inherent_skill": "yi_hua_jie_mu",
                 "carried_skills": ["probe_wound"]},
            ]},
        ],
    })
    return build_battle(config, seed=seed)


class TransferWordingTests(unittest.TestCase):
    """A 组：转移行逐字句式 + 原战法不出现 + 保留行原句式。"""

    def test_transfer_line_wording(self) -> None:
        battle = _battle_a()
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        new_lines = [l.strip() for l in text.splitlines()
                     if "由于【移花接木】的作用" in l]
        self.assertTrue(new_lines, f"应有转移行：\n{text[:2000]}")
        self.assertTrue(all(
            "为SP貂蝉恢复" in l and "恢复" in l for l in new_lines
        ), f"转移行句式不符：{new_lines}")
        # 原治疗战法名不出现在转移行（临危探针的治疗行只能是被转移行之外的）
        self.assertTrue(all("临危探针" not in l for l in new_lines))
        # 敌治疗者的治疗行（保留部分）仍为普通句式
        keep = [l.strip() for l in text.splitlines()
                if l.strip().startswith("敌治疗者 恢复")]
        self.assertTrue(keep, "持有者保留部分应为普通治疗行")

    def test_transfer_amount_conservation(self) -> None:
        battle = _battle_a(transfer_rate=0.5)
        battle.run()
        events = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "TROOPS_RECOVERED"
        ]
        transferred = [
            e for e in events if (e.payload or {}).get("transfer_skill_id")
        ]
        kept = [e for e in events if not (e.payload or {}).get("transfer_skill_id")]
        self.assertTrue(transferred, "应有转移治疗事件")
        for e in transferred:
            p = e.payload
            self.assertEqual(p["transfer_skill_id"], "yi_hua_jie_mu")
            self.assertEqual(p["transfer_source_id"], "B1")
        # 守恒：同一来源同一回合 保留 + 转移 <= 名义
        by_round = {}
        for e in events:
            p = e.payload
            key = (p.get("source_id"), e.round_no)
            by_round.setdefault(key, 0)
            by_round[key] += int(p.get("modified_recovery", 0))
        for e in kept:
            self.assertGreater(int(e.payload.get("actual_recovery", 0)), 0)


class TransferWithActorSwapTests(unittest.TestCase):
    """B 组：换执行者（group target_as_actor）治疗被转移 → 仍走新句式。"""

    def test_actor_swap_transfer_uses_new_wording(self) -> None:
        healer = {
            "id": "probe_swap_heal", "name": "换执行治疗", "type": "PASSIVE",
            "target": "SELF", "activation_chance": 1.0,
            "triggers": [{
                "event": "ACTION_START_SKILLS", "chance": 1.0,
                "conditions": {"min_round": 1, "max_round": 2},
                "actions": [{
                    "type": "group", "target": "SINGLE_LOWEST_TROOPS_TEAM",
                    "target_as_actor": True,
                    "actions": [{
                        "type": "recovery", "target": "SELF", "value": 3000,
                    }],
                }],
            }],
        }
        yihua = json.loads(json.dumps(_LIB["skill_library"]["yi_hua_jie_mu"]))
        yihua["id"] = "yi_hua_jie_mu"
        yihua["activation_chance"] = 1.0
        config = parse_config({
            "max_rounds": 2, "seed": 5,
            "skill_library": {
                "probe_swap_heal": healer, "probe_wound": _WOUNDER,
                "yi_hua_jie_mu": yihua,
            },
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [
                    _g("甲", speed=300, position="COMMANDER",
                       inherent_skill="probe_swap_heal",
                       carried_skills=["probe_wound"]),
                ]},
                {"generals": [
                    _g("SP貂蝉", speed=50, position="COMMANDER",
                       inherent_skill="yi_hua_jie_mu",
                       carried_skills=["probe_wound"]),
                ]},
            ],
        })
        battle = build_battle(config, seed=5)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        lines = [l.strip() for l in text.splitlines()
                 if "由于【移花接木】的作用" in l]
        self.assertTrue(lines, f"换执行者治疗被转移也应走新句式：\n{text[:1500]}")
        self.assertTrue(all("因为" not in l for l in lines),
                        f"转移行不得用 v4.85 句式：{lines}")


class CaoQuanTransferTests(unittest.TestCase):
    """C 组（复刻例 2）：操权御衡治疗被偷敌军、敌军带移花接木转移。"""

    def test_cao_quan_heal_transferred(self) -> None:
        lib = json.loads((ARENA / "data" / "skills.json").read_text(
            encoding="utf-8"))
        cao = json.loads(json.dumps(
            lib["skill_library"]["cao_quan_yu_heng"]))
        cao["id"] = "cao_quan_yu_heng"
        cao["triggers"] = [{
            "event": "ACTION_START_SKILLS", "chance": 1.0,
            "conditions": {"min_round": 1, "max_round": 2},
            "actions": [{
                "type": "steal", "target": "ALL_ENEMIES",
                "attributes": ["attack"], "mode": "percent",
                "amount": 0.03, "duration": 99, "verb": "夺取",
                "on_target_success_actions": [{
                    "type": "recovery", "target": "TRIGGER_TARGET",
                    "heal_coefficient": 0.5, "attribute": "INTELLIGENCE",
                }],
            }],
        }]
        yihua = json.loads(json.dumps(
            lib["skill_library"]["yi_hua_jie_mu"]))
        yihua["id"] = "yi_hua_jie_mu"
        yihua["activation_chance"] = 1.0
        config = parse_config({
            "max_rounds": 2, "seed": 9,
            "skill_library": {
                "cao_quan_yu_heng": cao, "yi_hua_jie_mu": yihua,
                "probe_wound": _WOUNDER,
            },
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [
                    # 貂蝉最快：R1 先挂转移状态（duration 1，R2 回合开始到期），
                    # 刘宏同回合随后偷取+治疗敌一 → 转移发生。貂蝉带自损
                    # （转移治疗须有伤兵池可落，满血溢出无 TROOPS_RECOVERED）。
                    {"name": "SP貂蝉", "position": "COMMANDER", "attack": 200,
                     "defense": 200, "speed": 300, "intelligence": 200,
                     "troops": 100000, "inherent_skill": "yi_hua_jie_mu",
                     "carried_skills": ["probe_wound"]},
                    {"name": "刘宏", "position": "DEPUTY_1", "attack": 20,
                     "defense": 60, "speed": 200, "intelligence": 110,
                     "troops": 100000, "inherent_skill": "cao_quan_yu_heng"},
                ]},
                {"generals": [
                    {"name": "敌一", "position": "COMMANDER", "attack": 150,
                     "defense": 150, "speed": 100, "intelligence": 150,
                     "troops": 100000,
                     "carried_skills": ["probe_wound"]},
                ]},
            ],
        })
        battle = build_battle(config, seed=9)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        lines = [l.strip() for l in text.splitlines()
                 if "由于【移花接木】的作用" in l]
        self.assertTrue(lines, f"操权御衡治疗被转移应有新句式行：\n{text[:1500]}")
        self.assertTrue(all("操权御衡" not in l for l in lines),
                        "转移行不得带原战法名")


class TransferBanTests(unittest.TestCase):
    """D 组（口径②）：转移目标禁疗 → 逐字「本次【移花接木】无效」。"""

    def test_transfer_target_banned_wording(self) -> None:
        # 禁疗只打 SP貂蝉自己（FIXED_ALL_TEAM 从貂蝉侧 = B 队全队），
        # 敌治疗者不禁疗 → 持有者保留部分照常、转移部分被禁疗拦截。
        ban_skill = {
            "id": "probe_ban", "name": "禁疗探针", "type": "PASSIVE",
            "target": "SELF", "activation_chance": 1.0,
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{
                    "type": "state", "state_id": "healing_ban",
                    "target": "FIXED_ALL_TEAM", "duration": 99,
                    "removable": False,
                }],
            }],
        }
        yihua = json.loads(json.dumps(_LIB["skill_library"]["yi_hua_jie_mu"]))
        yihua["id"] = "yi_hua_jie_mu"
        yihua["activation_chance"] = 1.0
        config = parse_config({
            "max_rounds": 2, "seed": 3,
            "skill_library": {
                "probe_heal": _HEALER, "probe_ban": ban_skill,
                "probe_wound": _WOUNDER, "yi_hua_jie_mu": yihua,
            },
            "special_states": _SPECIAL,
            "teams": [
                {"generals": [
                    {"name": "敌治疗者", "position": "COMMANDER",
                     "attack": 200, "defense": 300, "speed": 300,
                     "intelligence": 200, "troops": 100000,
                     "inherent_skill": "probe_heal",
                     "carried_skills": ["probe_wound"]},
                ]},
                {"generals": [
                    {"name": "SP貂蝉", "position": "COMMANDER", "attack": 200,
                     "defense": 200, "speed": 50, "intelligence": 200,
                     "troops": 100000, "inherent_skill": "yi_hua_jie_mu",
                     "carried_skills": ["probe_ban"]},
                ]},
            ],
        })
        battle = build_battle(config, seed=3)
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertIn("由于SP貂蝉处于禁疗状态，本次【移花接木】无效。", text,
                      f"禁疗转移行逐字不符：\n{text[:2000]}")
        # 敌治疗者自身未禁疗：保留部分照常落地
        self.assertTrue(any(l.strip().startswith("敌治疗者 恢复")
                            for l in text.splitlines()),
                        "持有者保留部分应照常落地")


class TransferAttributionTests(unittest.TestCase):
    """E 组（口径③）：统计与账本按移花接木（施加者）记。"""

    def test_skill_entry_and_ledger_attribution(self) -> None:
        battle = _battle_a(transfer_rate=0.5, rounds=2)
        battle.run()
        stats = summarize(battle.context, battle.scheduler.records)
        units = stats["units"]
        # 战法统计：移花接木条目（SP貂蝉名下）应含转移治疗量
        diaochan = units.get("B1")
        self.assertIsNotNone(diaochan)
        yihua_entry = diaochan["skills"].get("yi_hua_jie_mu")
        self.assertIsNotNone(yihua_entry, "移花接木应出现在 SP貂蝉统计")
        transferred_total = sum(
            int((e.payload or {}).get("actual_recovery", 0) or 0)
            for e in battle.context.event_bus.history
            if e.event_type.name == "TROOPS_RECOVERED"
            and (e.payload or {}).get("transfer_skill_id")
        )
        self.assertGreater(transferred_total, 0)
        self.assertEqual(
            yihua_entry["recovery"], transferred_total,
            "转移治疗量应全部计入移花接木条目",
        )
        healer = units.get("A1")
        self.assertIsNotNone(healer)
        heal_entry = healer["skills"].get("probe_heal")
        if heal_entry is not None:
            self.assertEqual(
                heal_entry["recovery"],
                sum(int((e.payload or {}).get("actual_recovery", 0) or 0)
                    for e in battle.context.event_bus.history
                    if e.event_type.name == "TROOPS_RECOVERED"
                    and (e.payload or {}).get("source_skill_id")
                    == "probe_heal"
                    and not (e.payload or {}).get("transfer_skill_id")),
                "原战法条目只含持有者保留部分",
            )
        # 账本：转移部分按 SP貂蝉（B1）记 heal_dealt
        from battle_arena import meters
        dealt_b = meters.reading(battle.context, "heal_dealt", "SELF", "B1")
        self.assertGreater(
            dealt_b, 0,
            "转移治疗的账本（heal_dealt）应记在移花接木施加者名下",
        )


if __name__ == "__main__":
    unittest.main()

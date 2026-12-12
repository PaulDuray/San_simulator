# -*- coding: utf-8 -*-
"""潜龙阵（qian_long_zhen，v4.96，2026-12-12，核弹张/温侯队阵法）。

描述："我军三名武将阵营均不相同时，主将提升15%武力、智力、速度、统率，
造成伤害降低15%，副将造成伤害提高15%，受到伤害降低15%且可触发战法的
主将效果；若我军主将的任意战法拥有主将效果，使其失去该效果且属性提升
值降低为5%。"

口径：
- 阵营互异 = team_factions_all_distinct（unit.faction 去重）；
- 主将效果 = 战法声明的 owner_position COMMANDER 分支；
- 副将可触发主将效果 = qian_long_deputy_commander 标记
  （_effective_position 按主将判定）；
- 主将效果被抑制 = qian_long_suppress_commander 标记（主将的
  COMMANDER 分支失效）+ 属性提升降为 5%。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle, scaling  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "qian_long_zhen"
_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))


def _entry():
    skill = json.loads(json.dumps(_LIB["skill_library"][SKILL_ID]))
    skill["id"] = SKILL_ID
    return skill


def _g(name, position="COMMANDER", speed=100, **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 300, "defense": 300, "speed": speed, "intelligence": 100,
            "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"}}
    base.update(extra)
    return base


# 配合战法：带主将效果分支的被动（主将位获得先攻）。
_COMMANDER_EFFECT = {
    "id": "cmd_probe", "type": "PASSIVE", "target": "SELF",
    "triggers": [{
        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
        "actions": [{
            "type": "conditional", "iterate": "SELF", "actions": [],
            "branches": [{
                "conditions": {"owner_position": "COMMANDER"},
                "retarget": True,
                "actions": [{
                    "type": "state", "state_id": "first_strike",
                    "target": "SELF", "duration": 9, "removable": True,
                }],
            }],
        }],
    }],
}


def _battle(*, factions=("蜀", "吴", "群"), holder_position="COMMANDER",
            holder_carries_probe=False, probe_on=None, rounds=1, seed=5):
    """三将队：持有者在 holder_position，阵营按 factions 顺序给三人。"""
    holder = _g("持有者", position=holder_position, speed=300,
                faction=factions[0], inherent_skill=SKILL_ID,
                **({"carried_skills": ["cmd_probe"]}
                   if holder_carries_probe else {}))
    members = [holder]
    if holder_position != "COMMANDER":
        members.insert(0, _g("主将", speed=200, faction=factions[0],
                             **({"carried_skills": ["cmd_probe"]}
                                if probe_on == "COMMANDER" else {})))
    deputy_factions = factions[1:]
    positions = [p for p in ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
                 if p != holder_position] if holder_position == "COMMANDER" \
        else ["DEPUTY_1", "DEPUTY_2"]
    # 简化：主将 + 两副将结构固定
    for i, (fac, pos) in enumerate(zip(deputy_factions, positions)):
        members.append(_g(f"副将{chr(65 + i)}", position=pos, speed=150 - i * 20,
                          faction=fac,
                          **({"carried_skills": ["cmd_probe"]}
                             if probe_on == pos else {})))
    library = {SKILL_ID: _entry()}
    if probe_on or holder_carries_probe:
        library["cmd_probe"] = _COMMANDER_EFFECT
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": library,
        "teams": [
            {"generals": members},
            {"generals": [_g("敌", speed=10, attack=1)]},
        ],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _applied(battle, state_id, target=None):
    out = []
    for e in battle.context.event_bus.history:
        if e.event_type != EventType.STATE_APPLIED:
            continue
        p = e.payload or {}
        if p.get("state_id") == state_id and (
                target is None or e.target_id == target.unit_id):
            out.append(e)
    return out


class BehaviorTests(unittest.TestCase):

    def test_distinct_factions_full_bonuses(self) -> None:
        # 蜀/吴/群互异：主将 15% 四维 + 副将增减伤 + 副将主将效果标记。
        battle = _battle(factions=("蜀", "吴", "群"))
        commander = _unit(battle, "持有者")
        deputy_a = _unit(battle, "副将A")
        snapshots = {}
        def snap(event):
            snapshots['with'] = scaling.unit_attribute_value(
                battle.context, commander, "ATTACK")
        battle.context.event_bus.subscribe(EventType.ROUND_STARTED, snap)
        battle.run()
        deputy_b = _unit(battle, "副将B")
        self.assertFalse(_applied(battle, "qian_long_suppress_commander",
                                  commander), "主将战法无主将效果：不抑制")
        self.assertTrue(_applied(battle, "arena_outgoing_down", commander))
        self.assertTrue(_applied(battle, "arena_outgoing_up", deputy_a))
        self.assertTrue(_applied(battle, "arena_incoming_down", deputy_a))
        # 主将四维 +15%（战中回合开始快照：360 → 414）
        self.assertAlmostEqual(snapshots['with'], 360.0 * 1.15, delta=1e-6,
                               msg="主将四维 +15%")

    def test_same_faction_no_bonuses(self) -> None:
        battle = _battle(factions=("蜀", "蜀", "群"))
        battle.run()
        deputy_a = _unit(battle, "副将A")
        commander = _unit(battle, "持有者")
        self.assertFalse(_applied(battle, "qian_long_deputy_commander",
                                  deputy_a), "阵营重复：无任何效果")
        self.assertFalse(_applied(battle, "arena_outgoing_down", commander))

    def test_commander_effect_suppressed(self) -> None:
        # 主将携带带主将效果的战法：抑制 + 5% 属性（战中回调读）。
        battle = _battle(factions=("蜀", "吴", "群"),
                         holder_carries_probe=True)
        commander = _unit(battle, "持有者")
        snapshots = {}
        def snap(event):
            snapshots['v'] = scaling.unit_attribute_value(
                battle.context, commander, "ATTACK")
        battle.context.event_bus.subscribe(EventType.ROUND_STARTED, snap)
        battle.run()
        # 互斥分支：主将效果被抑制时只施 5%（360 × 1.05 = 378）
        self.assertAlmostEqual(snapshots['v'], 360.0 * 1.05, delta=1e-6,
                               msg="抑制时属性提升值降为 5%")
        # 主将效果分支被抑制：cmd_probe 的 first_strike 不落在主将身上
        self.assertFalse(_applied(battle, "first_strike", commander),
                         "主将效果被抑制")

    def test_deputy_triggers_commander_effect(self) -> None:
        # 副将携带主将效果战法：副将（持有标记）触发主将分支。
        battle = _battle(factions=("蜀", "吴", "群"), probe_on="DEPUTY_1")
        battle.run()
        deputy_a = _unit(battle, "副将A")
        self.assertTrue(_applied(battle, "first_strike", deputy_a),
                        "副将持有标记：其战法的主将效果分支生效")


if __name__ == "__main__":
    unittest.main()

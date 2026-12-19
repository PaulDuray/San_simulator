# -*- coding:utf-8 -*-
"""v5.14 战法目标选择——混乱 > 挑拨 > 锁定 > 原目标模式，且只对随机敌军
单体 / 群体生效（用户 2026-12-19 口径）。

- 挑拨覆盖锁定：单体并存时打挑拨来源（此前引擎抛「required targets exceed
  target cardinality」崩溃）；群体两者必含；
- 敌军主将、属性最低等明确指向的目标与敌军全体不受影响；
- 带过滤的随机目标算随机，但挑拨 / 锁定指定的目标必须在候选池内；
- 施放者处于混乱时挑拨与锁定都不生效；
- 载体路径（引擎 ``SkillTargetPolicy`` 适配器）与动作层（实际生效点）同口径。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config


def _g(name, position="COMMANDER", *, speed=100, attack=100, defense=100,
       intelligence=300, troops=100000, **extra):
    base = {
        "name": name, "position": position, "attack": attack,
        "defense": defense, "speed": speed, "intelligence": intelligence,
        "troops": troops,
    }
    base.update(extra)
    return base


def _pre_battle(state_id, skill_id, *, target="FIXED_ALL_ENEMIES", **params):
    return {
        "id": skill_id, "name": skill_id, "type": "COMMAND", "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [dict(
                {"type": "state", "state_id": state_id, "target": target,
                 "duration": 9, "removable": False}, **params
            )],
        }],
    }


PROVOKE_CASTER = _pre_battle("provoke", "provoke_caster")
CONFUSION_CASTER = _pre_battle("confusion", "confusion_caster")
LOCK_SELF = {
    "id": "lock_self", "name": "战法锁定", "type": "COMMAND", "target": "SELF",
    "triggers": [{
        "event": "ACTIVE_SKILL_BEFORE", "chance": 1.0,
        "actions": [{"type": "redirect_skill_targets", "target": "ENEMY_COMMANDER"}],
    }],
}


def _probe(target, *, native=False, count=None):
    damage = {"damage_type": "STRATEGY", "coefficient": 0.1}
    if native:
        skill = {"id": "p", "name": "p", "type": "ACTIVE",
                 "activation_chance": 1.0, "target": target, "damage": damage}
        if count:
            skill["target_count"] = count
        return skill
    action = dict(damage, type="damage", target=target)
    if count:
        action["target_count"] = count
    return {"id": "p", "name": "p", "type": "ACTIVE",
            "activation_chance": 1.0, "actions": [action]}


def _hit_sets(probe, *, lock, provoke, confuse=False, b_speeds=(10, 20, 30),
              b_defenses=(500, 100, 100), seeds=range(1, 21)):
    """逐种子跑一局，返回 (每局命中集合的列表)。丙=B2、丁=B3（挑拨来源）。"""

    results = []
    for seed in seeds:
        library = {"p": probe, "lock_self": LOCK_SELF}
        if provoke:
            library["provoke_caster"] = PROVOKE_CASTER
        if confuse:
            library["confusion_caster"] = CONFUSION_CASTER
        b_team = [
            _g("乙", speed=b_speeds[0], defense=b_defenses[0],
               carried_skills=["confusion_caster"] if confuse else []),
            _g("丙", "DEPUTY_1", speed=b_speeds[1], defense=b_defenses[1]),
            _g("丁", "DEPUTY_2", speed=b_speeds[2], defense=b_defenses[2],
               carried_skills=["provoke_caster"] if provoke else []),
        ]
        config = parse_config({
            "max_rounds": 1, "seed": seed, "skill_library": library,
            "teams": [
                {"generals": [_g("甲", speed=300,
                                 inherent_skill="p",
                                 carried_skills=["lock_self"] if lock else [])]},
                {"generals": b_team},
            ],
        })
        battle = build_battle(config, seed=seed)
        battle.run()
        results.append({
            event.target_id for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and (event.payload or {}).get("source_skill_id") == "p"
        })
    return results


class SkillTargetRuleTests(unittest.TestCase):
    def test_provoke_overrides_lock_single(self) -> None:
        # 锁定与挑拨并存：单体打挑拨来源，不再崩溃（载体路径 + 动作层）。
        for native in (True, False):
            results = _hit_sets(
                _probe("SINGLE_RANDOM_ENEMY", native=native),
                lock=True, provoke=True,
            )
            self.assertTrue(all(row == {"B3"} for row in results),
                            f"native={native}：挑拨覆盖锁定")

    def test_lock_only_hits_commander(self) -> None:
        results = _hit_sets(_probe("SINGLE_RANDOM_ENEMY"), lock=True, provoke=False)
        self.assertTrue(all(row == {"B1"} for row in results))

    def test_provoke_only_hits_source(self) -> None:
        results = _hit_sets(_probe("SINGLE_RANDOM_ENEMY"), lock=False, provoke=True)
        self.assertTrue(all(row == {"B3"} for row in results))

    def test_directed_and_all_targets_unaffected(self) -> None:
        commander = _hit_sets(_probe("SINGLE_ENEMY_COMMANDER"), lock=True, provoke=True)
        self.assertTrue(all(row == {"B1"} for row in commander),
                        "敌军主将：明确指向，不受挑拨 / 锁定影响")
        lowest = _hit_sets(_probe("SINGLE_LOWEST_DEFENSE_ENEMY"), lock=True, provoke=True)
        self.assertTrue(all(row <= {"B2", "B3"} for row in lowest),
                        "统率最低：明确指向（主将统率最高），不被锁定改写")
        everyone = _hit_sets(_probe("FIXED_ALL_ENEMIES"), lock=True, provoke=True)
        self.assertTrue(all(row == {"B1", "B2", "B3"} for row in everyone),
                        "敌军全体：不受影响")

    def test_group_includes_provoke_and_lock(self) -> None:
        results = _hit_sets(
            _probe("CHOOSE_N_RANDOM_ENEMIES", count=2), lock=True, provoke=True,
        )
        self.assertTrue(all(row == {"B1", "B3"} for row in results),
                        "随机敌军群体 2 人：挑拨来源与锁定主将都必含")
        lock_only = _hit_sets(
            _probe("CHOOSE_N_RANDOM_ENEMIES", count=2), lock=True, provoke=False,
        )
        self.assertTrue(all("B1" in row for row in lock_only), "锁定：群体必含主将")

    def test_filtered_random_requires_target_in_pool(self) -> None:
        # 「速度低于自己的敌军中随机 1 人」算随机目标。
        in_pool = _hit_sets(
            _probe("SINGLE_ENEMY_SPEED_BELOW_SELF"), lock=True, provoke=False,
            b_speeds=(10, 20, 30),
        )
        self.assertTrue(all(row == {"B1"} for row in in_pool),
                        "主将（速度 10）在候选池内 → 锁定生效")
        out_of_pool = _hit_sets(
            _probe("SINGLE_ENEMY_SPEED_BELOW_SELF"), lock=True, provoke=False,
            b_speeds=(500, 20, 30),
        )
        self.assertTrue(all(row <= {"B2", "B3"} for row in out_of_pool),
                        "主将（速度 500）不在候选池内 → 锁定不生效")
        source_out_of_pool = _hit_sets(
            _probe("SINGLE_ENEMY_SPEED_BELOW_SELF"), lock=False, provoke=True,
            b_speeds=(10, 20, 500),
        )
        self.assertTrue(all(row <= {"B1", "B2"} for row in source_out_of_pool),
                        "挑拨来源（速度 500）不在候选池内 → 挑拨不生效")

    def test_confusion_disables_lock_and_provoke(self) -> None:
        # 施放者处于混乱：挑拨与锁定都不生效，目标维持原模式随机。
        for native in (True, False):
            results = _hit_sets(
                _probe("SINGLE_RANDOM_ENEMY", native=native),
                lock=True, provoke=True, confuse=True, seeds=range(1, 31),
            )
            seen = set().union(*results)
            self.assertIn("B2", seen, f"native={native}：混乱下随机到第三人")
            self.assertEqual(seen, {"B1", "B2", "B3"},
                             f"native={native}：没有任何强制目标")


if __name__ == "__main__":
    unittest.main()

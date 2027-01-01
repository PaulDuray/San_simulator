# -*- coding:utf-8 -*-
"""conditional 的 iterate SKILL_TARGETS（v5.41 复核新增取值）。

语义：沿用本次战法（载体）选中的目标组遍历——「战法目标发布」（顶层
target 解析出的载体目标）即实际遍历 / 施加目标，不再二次随机选人。

- 只对主动 / 突击战法的用户 actions 有意义（调度器在顶层 execute 传入
  载体目标组；嵌套 execute 沿用外层注册）；触发器等无载体路径遍历空集
  = 不执行、不报错。
- 已阵亡的载体目标跳过。
- `iterate: SKILL_TARGETS` 与 `target_count` 同写 → 解析期中文报错
  （数量由载体决定）。

口径 ↔ 测试：
- 主动战法里遍历载体目标（敌 3 人、载体 2 人 → 施加 = 发布的 2 人）
                                    → test_iterates_carrier_targets
- 载体目标已阵亡时跳过              → test_dead_carrier_targets_skipped
- 与 target_count 同写解析报错      → test_target_count_conflict_rejected
- 触发器里无载体目标组：空集不执行  → test_no_carrier_in_trigger_is_noop
- 嵌套 conditional 沿用外层载体组   → test_nested_conditional_reuses_carrier

运行：.venv\\Scripts\\python.exe -X utf8 -m unittest tests.test_conditional_skill_targets
"""

from __future__ import annotations

import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config

ROOT = Path(__file__).resolve().parents[1]


def _gen(name: str, position: str = "COMMANDER", **extra) -> dict:
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _enemies(n: int = 3, **extra) -> list[dict]:
    positions = ("COMMANDER", "DEPUTY_1", "DEPUTY_2", "DEPUTY_1", "DEPUTY_2")
    return [_gen(f"敌{i}", position=positions[(i - 1) % 5], attack=1, speed=10,
                 **extra)
            for i in range(1, n + 1)]


def _battle(skills: dict, team_a: list[dict], team_b: list[dict], *,
            seed: int = 7, max_rounds: int = 2):
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": skills, "special_states": {},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name: str):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _history(battle, *names) -> list:
    return [e for e in battle.context.event_bus.history
            if e.event_type.name in names]


def _spy_cast(battle) -> list[tuple[int, tuple]]:
    """战法目标发布不走事件总线（只进触发器绑定）——hook 观察回调。
    必须在 run() 之前调用；返回 [(round, target_ids)]（保序——载体目标
    顺序 = 引擎发布顺序，集合化会随 PYTHONHASHSEED 变）。"""
    publications: list[tuple[int, tuple]] = []
    trigger_system = battle.systems.skill_trigger_system
    original = trigger_system.on_skill_cast

    def spy(context, actor, runtime, **kwargs):
        publications.append(
            (context.current_round, tuple(kwargs.get("target_ids", ()))))
        return original(context, actor, runtime, **kwargs)

    trigger_system.on_skill_cast = spy
    return publications


class SkillTargetsIterateTests(unittest.TestCase):
    """主动战法里 SKILL_TARGETS 遍历载体（发布）目标组。"""

    def test_iterates_carrier_targets(self) -> None:
        # 敌 3 人、载体随机 2 人：conditional 沿用载体目标 → 施加集合 =
        # ACTIVE_SKILL_CAST 发布集合（100% 一致，不再二次随机）
        skill = {
            "id": "probe_skill_targets", "name": "探针", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "CHOOSE_N_RANDOM_ENEMIES",
            "target_count": 2,
            "actions": [{
                "type": "conditional",
                "conditions": {"iterate": "SKILL_TARGETS"},
                "actions": [{"type": "state", "state_id": "taunt",
                             "duration": 9}],
            }],
        }
        holder = _gen("携带者", speed=300, inherent_skill="probe_skill_targets")
        battle = _battle({"probe_skill_targets": skill},
                         [holder], _enemies(3), max_rounds=1)
        casts = _spy_cast(battle)
        battle.run()
        self.assertTrue(casts, "战法应发动并发布目标")
        published = set(casts[0][1])
        self.assertEqual(len(published), 2, "载体发布 2 名敌军")
        applied = {e.target_id for e in _history(battle, "STATE_APPLIED")
                   if (e.payload or {}).get("state_id") == "taunt"}
        self.assertEqual(applied, published,
                         "SKILL_TARGETS 遍历载体目标：实际施加 = 发布目标")

    def test_dead_carrier_targets_skipped(self) -> None:
        # 载体目标之一在 conditional 之前被同一战法的伤害打死 → 遍历跳过它
        skill = {
            "id": "probe_skill_targets", "name": "探针", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "CHOOSE_N_RANDOM_ENEMIES",
            "target_count": 2,
            "actions": [
                {"type": "damage", "damage_type": "WEAPON", "coefficient": 5.0,
                 "target": "TRIGGER_TARGET"},
                {
                    "type": "conditional",
                    "conditions": {"iterate": "SKILL_TARGETS"},
                    "actions": [{"type": "state", "state_id": "taunt",
                                 "duration": 9}],
                },
            ],
        }
        holder = _gen("携带者", speed=300, attack=9000,
                      inherent_skill="probe_skill_targets")
        enemies = _enemies(3)
        enemies[0]["troops"] = 10          # 低兵力：被第一段伤害必杀
        battle = _battle({"probe_skill_targets": skill},
                         [holder], enemies, max_rounds=1)
        casts = _spy_cast(battle)
        battle.run()
        self.assertTrue(casts, "战法应发动并发布目标")
        published = list(casts[0][1])
        first_carrier = battle.context.units[published[0]]
        self.assertFalse(first_carrier.is_alive,
                         "前置：载体第一个目标已被伤害段打死")
        applied = {e.target_id for e in _history(battle, "STATE_APPLIED")
                   if (e.payload or {}).get("state_id") == "taunt"}
        self.assertEqual(applied, set(published[1:]),
                         "已阵亡的载体目标被跳过，只施加存活的载体目标")

    def test_target_count_conflict_rejected(self) -> None:
        # iterate SKILL_TARGETS 与 target_count 同写 → 解析期中文报错
        skill = {
            "id": "probe_conflict", "name": "探针", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "CHOOSE_N_RANDOM_ENEMIES",
            "target_count": 2,
            "actions": [{
                "type": "conditional", "iterate": "SKILL_TARGETS",
                "target_count": 2,
                "actions": [{"type": "state", "state_id": "taunt",
                             "duration": 9}],
                "branches": [{}],
            }],
        }
        holder = _gen("携带者", speed=300, inherent_skill="probe_conflict")
        with self.assertRaises(ConfigError) as ctx:
            _battle({"probe_conflict": skill}, [holder], _enemies(3))
        self.assertIn("target_count", str(ctx.exception))

    def test_no_carrier_in_trigger_is_noop(self) -> None:
        # 触发器里没有载体目标组：SKILL_TARGETS 遍历空集 = 不执行、不报错
        skill = {
            "id": "probe_trigger_noop", "name": "探针", "type": "COMMAND",
            "target": "SELF",
            "triggers": [{
                "event": "ACTION_START_SKILLS", "chance": 1.0,
                "actions": [{
                    "type": "conditional",
                    "conditions": {"iterate": "SKILL_TARGETS"},
                    "actions": [{"type": "state", "state_id": "taunt",
                                 "duration": 9}],
                }],
            }],
        }
        holder = _gen("携带者", speed=300, inherent_skill="probe_trigger_noop")
        battle = _battle({"probe_trigger_noop": skill},
                         [holder], _enemies(3), max_rounds=1)
        battle.run()
        applied = [e for e in _history(battle, "STATE_APPLIED")
                   if (e.payload or {}).get("state_id") == "taunt"]
        self.assertEqual(applied, [], "触发器里无载体目标组：不执行任何施加")

    def test_nested_conditional_reuses_carrier(self) -> None:
        # 嵌套 conditional（分支动作经递归 execute、不带 carrier_targets）
        # 沿用外层载体目标组：两层各遍历同一批载体目标
        inner = {
            "type": "conditional",
            "conditions": {"iterate": "SKILL_TARGETS"},
            "actions": [{"type": "state", "state_id": "provoke",
                         "duration": 9}],
        }
        skill = {
            "id": "probe_nested", "name": "探针", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "CHOOSE_N_RANDOM_ENEMIES",
            "target_count": 2,
            "actions": [{
                "type": "conditional",
                "conditions": {"iterate": "SKILL_TARGETS"},
                "actions": [
                    {"type": "state", "state_id": "taunt", "duration": 9},
                    inner,
                ],
            }],
        }
        holder = _gen("携带者", speed=300, inherent_skill="probe_nested")
        battle = _battle({"probe_nested": skill},
                         [holder], _enemies(3), max_rounds=1)
        casts = _spy_cast(battle)
        battle.run()
        self.assertTrue(casts, "战法应发动并发布目标")
        published = set(casts[0][1])
        for state_id in ("taunt", "provoke")[:1]:
            applied = {e.target_id for e in _history(battle, "STATE_APPLIED")
                       if (e.payload or {}).get("state_id") == state_id}
            self.assertEqual(applied, published,
                             "外层 SKILL_TARGETS 沿用载体目标")
        provoked = {e.target_id for e in _history(battle, "STATE_APPLIED")
                    if (e.payload or {}).get("state_id") == "provoke"}
        self.assertEqual(provoked, published,
                         "嵌套 conditional 沿用外层载体目标组（不随机）")


if __name__ == "__main__":
    unittest.main()

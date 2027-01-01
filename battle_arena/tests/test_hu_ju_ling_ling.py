# -*- coding:utf-8 -*-
"""虎踞零陵（主动，v5.41，2027-01-01 用户口径，自定义组——不挂任何武将自带）。

描述："嘲讽、挑拨敌军群体，持续两回合。若目标已处于嘲讽或挑拨状态，则刷新
对应状态，然后使自身及目标受到的伤害提升16%，不可叠加。"

口径（每条原文片段对应一个 test，改口径时两处一起改）：
- ① 入库形状：类型 / 发动率 0.55 / 随机 2 敌 / conditional 模板+分支结构
                                                    → test_entry_shape
- ② config 形状：description 逐字 / tags 8 键 / 自定义归属
                                                    → test_config_shape
- ③ "嘲讽、挑拨敌军群体" = 恰好 2 名不同敌军各获得 taunt+provoke（时长 2、
   来源 = 携带者）                                  → test_cast_hits_exactly_two_enemies
- ④ "若目标已处于嘲讽或挑拨状态，则刷新对应状态" = 已持有目标再命中发
   STATE_REFRESHED、实例仍各 1 个，且目标与携带者各获得 arena_incoming_up
   （0.16、2 回合、可移除）                          → test_refresh_and_damage_up_on_reapply
- ⑤ 未处于的目标：只有两个控制状态，目标与携带者都没有受伤提升
                                                    → test_fresh_target_no_damage_up
- ⑥ "不可叠加" = 两个目标都已处于时，携带者的受伤提升只有 1 个实例
   （逐目标执行嵌套 SELF 分支，第二遍同来源刷新）    → test_holder_damage_up_single_instance
- ⑦ "嘲讽" 行为：被嘲讽敌军的普攻目标 = 携带者      → test_taunt_redirects_normal_attack
- ⑧ "挑拨" 行为：被挑拨敌军的随机单体敌军战法目标 = 携带者
                                                    → test_provoke_redirects_enemy_random_skill
- ⑨ 主动战法默认可被驱散（removable 推导）：控制状态可被净化
                                                    → test_control_states_can_be_cleansed
- ⑩ 战法目标发布 = 实际施加目标（敌军 ≤ target_count 时两次随机必然同批；
   敌军多于 2 人时顶层载体与 conditional 遍历是两次独立随机，发布行可能与
   实际不同批——引擎现状边界，见汇报）              → test_cast_publication_matches_application
- 负向：分支条件写错键解析报错；条目顶层写错键静默忽略（靠 validate_skills.py）
                                                    → SkillValidationTests

运行：.venv\\Scripts\\python.exe -X utf8 -m unittest tests.test_hu_ju_ling_ling
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "hu_ju_ling_ling"
MAX_ROUNDS = 3


# ---------- 取条目 ----------


def _entry(skill_id: str = SKILL_ID) -> dict:
    """读真实库里的条目（深拷贝）并补 id——测的就是入库后的数据。"""
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    skill = json.loads(json.dumps(raw["skill_library"][skill_id]))
    skill["id"] = skill_id
    return skill


def _config_entry(skill_id: str = SKILL_ID) -> dict:
    raw = json.loads((ROOT / "data" / "skill_config.json").read_text(encoding="utf-8"))
    return raw["skills"][skill_id]


# ---------- 组阵容 ----------


def _general(name: str, position: str = "COMMANDER", **extra) -> dict:
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _battle(team_a: list[dict], team_b: list[dict], *, skills: dict | None = None,
            max_rounds: int = MAX_ROUNDS, seed: int = 7):
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": skills if skills is not None else {SKILL_ID: _entry()},
        "special_states": {},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _holder(**extra) -> dict:
    return _general("携带者", inherent_skill=SKILL_ID, speed=300, **extra)


def _enemies(n: int = 2) -> list[dict]:
    # 武力 1：普攻几乎无伤；速度 10：永远后手（第 1 回合我方先施加、敌方后被嘲讽）。
    positions = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
    return [_general(f"敌{i}", position=positions[(i - 1) % 3], attack=1, speed=10)
            for i in range(1, n + 1)]


# ---------- 观察 ----------


def _unit(battle, name: str):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _history(battle, *names) -> list:
    return [e for e in battle.context.event_bus.history
            if e.event_type.name in names]


def _by_skill(events: list, skill_id: str = SKILL_ID) -> list:
    return [e for e in events if (e.payload or {}).get("source_skill_id") == skill_id]


def _forced_chance(battle, *, always: bool = False, expected: float | None = None) -> list:
    """接管 random.chance：发动率 0.55 的判定强制成功（阵容纯净，无同值竞争）。"""
    chances: list[float] = []
    random = battle.context.random
    original = random.chance

    def forced(probability) -> bool:
        value = float(probability)
        chances.append(value)
        if always or (expected is not None and abs(value - expected) < 1e-9):
            return True
        return original(probability)

    random.chance = forced
    return chances


def _instance_count(battle, unit, state_id: str, source_skill_id: str | None = None) -> int:
    found = battle.context.states.find(owner_id=unit.unit_id, state_id=state_id)
    if source_skill_id is not None:
        found = [i for i in found if i.source_skill_id == source_skill_id]
    return len(found)


def _state_counts(battle) -> dict[str, dict[str, int]]:
    """战中快照：每名存活单位身上的关键状态实例数（战后清场读不到）。"""
    counts: dict[str, dict[str, int]] = {}
    for unit in battle.context.units.values():
        if not getattr(unit, "is_alive", True):
            continue
        counts[unit.unit_id] = {
            state_id: _instance_count(battle, unit, state_id)
            for state_id in ("taunt", "provoke", "arena_incoming_up")
        }
    return counts


# ---------- 用例 ----------


class SkillEntryTests(unittest.TestCase):
    """入库数据的形状（防止日后被误改）。"""

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "ACTIVE")
        self.assertEqual(entry["activation_chance"], 0.55)
        self.assertEqual(entry["target"], "CHOOSE_N_RANDOM_ENEMIES")
        self.assertEqual(entry["target_count"], 2)
        action = entry["actions"][0]
        self.assertEqual(action["type"], "conditional")
        # v5.41 复核：iterate SKILL_TARGETS 沿用顶层载体（发布）目标遍历，
        # 「战法目标发布」= 实际施加目标（不与 target_count 同写）。
        self.assertEqual(action["iterate"], "SKILL_TARGETS")
        self.assertNotIn("target_count", action)
        # 模板 = 已处于分支的全部效果：嘲讽、挑拨、目标受伤提升、自身受伤提升
        kinds = [(a["type"], a.get("state_id")) for a in action["actions"]]
        self.assertEqual(kinds, [
            ("state", "taunt"),
            ("state", "provoke"),
            ("state", "arena_incoming_up"),
            ("conditional", None),
        ])
        # 控制状态可刷新（描述特意声明）；受伤提升可移除
        self.assertTrue(action["actions"][0].get("refreshable"))
        self.assertTrue(action["actions"][1].get("refreshable"))
        self.assertEqual(action["actions"][2]["rate"], 0.16)
        self.assertTrue(action["actions"][2].get("removable"))
        # 未处于分支：删除受伤提升两个动作，只施加控制状态
        fallback = action["branches"][1]
        self.assertEqual(fallback["overrides"], {"3": None, "4": None})
        held = action["branches"][0]
        self.assertEqual(held["conditions"],
                         {"any": [{"has_state": "taunt"}, {"has_state": "provoke"}]})

    def test_config_shape(self) -> None:
        config = _config_entry()
        self.assertEqual(
            config["description"],
            "嘲讽、挑拨敌军群体，持续两回合。若目标已处于嘲讽或挑拨状态，"
            "则刷新对应状态，然后使自身及目标受到的伤害提升16%，不可叠加。")
        tags = config["tags"]
        self.assertEqual(set(tags), {"effect", "damage_type", "damage_state",
                                     "target", "scope", "control", "buff", "debuff"})
        for key, values in tags.items():
            self.assertEqual(len(values), len(set(values)), f"tags.{key} 不应重复")
        self.assertEqual(tags["control"], ["嘲讽", "挑拨"])
        self.assertEqual(tags["debuff"], ["受到伤害增加"])
        self.assertEqual(config["source"], "custom")
        self.assertEqual(config["sources"], ["custom"])
        self.assertEqual(config["source_title"], "自定义")
        self.assertEqual(config["library_group"], "custom")
        entry = _entry()
        self.assertNotIn("notes", entry)
        self.assertNotIn("influence_notes", entry)


class SkillEffectTests(unittest.TestCase):
    """逐条口径的效果：每条原文片段至少一个断言。"""

    def test_cast_hits_exactly_two_enemies(self) -> None:
        # ③ 恰好 2 名不同敌军各获得 taunt+provoke（时长 2、来源 = 携带者）
        battle = _battle([_holder()], _enemies(3), max_rounds=2)
        _forced_chance(battle, always=True)
        battle.run()
        applied = [e for e in _by_skill(_history(battle, "STATE_APPLIED"))
                   if e.round_no == 1
                   and (e.payload or {}).get("state_id") in ("taunt", "provoke")]
        by_target: dict[str, set[str]] = {}
        for e in applied:
            by_target.setdefault(e.target_id, set()).add((e.payload or {}).get("state_id"))
        enemies = {u.unit_id for u in battle.context.units.values()
                   if u.team_id != _unit(battle, "携带者").team_id}
        self.assertEqual(len(by_target), 2, "敌军群体 = 随机 2 人")
        self.assertTrue(set(by_target) <= enemies)
        holder_id = _unit(battle, "携带者").unit_id
        for target_id, states in by_target.items():
            self.assertEqual(states, {"taunt", "provoke"})
            for state_id in ("taunt", "provoke"):
                events = [e for e in applied
                          if e.target_id == target_id
                          and (e.payload or {}).get("state_id") == state_id]
                payload = events[0].payload or {}
                self.assertEqual(payload.get("duration_actions"), 2, "持续两回合")
                self.assertEqual(payload.get("source_id"), holder_id, "来源 = 携带者")

    def test_refresh_and_damage_up_on_reapply(self) -> None:
        # ④ 已处于的目标再次被命中：STATE_REFRESHED、仍各 1 个实例、
        #    目标与携带者各获得 arena_incoming_up（0.16、2 回合）
        battle = _battle([_holder()], _enemies(2))
        _forced_chance(battle, always=True)
        snapshot: dict[int, dict[str, dict[str, int]]] = {}
        battle.context.event_bus.subscribe(
            EventType.ROUND_ENDED,
            lambda e: snapshot.setdefault(e.round_no, _state_counts(battle)))
        battle.run()
        refreshed = [e for e in _by_skill(_history(battle, "STATE_REFRESHED"))
                     if (e.payload or {}).get("state_id") in ("taunt", "provoke")]
        refreshed_round2 = [e for e in refreshed if e.round_no == 2]
        targets = {e.target_id for e in refreshed_round2}
        enemies = {u.unit_id for u in battle.context.units.values()
                   if u.team_id != _unit(battle, "携带者").team_id}
        self.assertEqual(targets, enemies, "两个目标都已处于：全部刷新")
        states = [(e.payload or {}).get("state_id") for e in refreshed_round2]
        self.assertEqual(states.count("taunt"), len(enemies))
        self.assertEqual(states.count("provoke"), len(enemies))
        up_events = [e for e in _by_skill(_history(battle, "STATE_APPLIED"))
                     if e.round_no == 2
                     and (e.payload or {}).get("state_id") == "arena_incoming_up"]
        up_targets = {e.target_id for e in up_events} | {
            e.target_id for e in _by_skill(_history(battle, "STATE_REFRESHED"))
            if e.round_no == 2
            and (e.payload or {}).get("state_id") == "arena_incoming_up"}
        self.assertEqual(up_targets, enemies | {_unit(battle, "携带者").unit_id},
                         "目标与携带者各获得受伤提升")
        for e in _by_skill(_history(battle, "STATE_APPLIED", "STATE_REFRESHED")):
            if (e.payload or {}).get("state_id") == "arena_incoming_up":
                rate = (e.payload or {}).get("runtime_params", {}).get("rate")
                self.assertEqual(rate, 0.16, "受到的伤害提升 16%")
                break
        for target_id in up_targets:
            self.assertEqual(
                snapshot[2][target_id]["arena_incoming_up"], 1,
                f"{target_id} 的受伤提升只有 1 个实例（不可叠加）")
            events = [e for e in _by_skill(_history(battle, "STATE_APPLIED",
                                                       "STATE_REFRESHED"))
                      if (e.payload or {}).get("state_id") == "arena_incoming_up"
                      and e.target_id == target_id]
            self.assertEqual(events[0].payload.get("duration_actions"), 2, "持续 2 回合")
        # 控制状态实例仍各 1 个（刷新不叠加）
        for target_id in enemies:
            counts = snapshot[2][target_id]
            self.assertEqual(counts["taunt"], 1, "嘲讽仍只 1 个实例")
            self.assertEqual(counts["provoke"], 1, "挑拨仍只 1 个实例")

    def test_fresh_target_no_damage_up(self) -> None:
        # ⑤ 未处于的目标：只有两个控制状态，目标与携带者都没有受伤提升
        battle = _battle([_holder()], _enemies(3), max_rounds=2)
        _forced_chance(battle, always=True)
        battle.run()
        round1 = [e for e in _by_skill(_history(battle, "STATE_APPLIED",
                                                  "STATE_REFRESHED"))
                  if e.round_no == 1]
        self.assertTrue(round1)
        for e in round1:
            self.assertIn((e.payload or {}).get("state_id"), ("taunt", "provoke"),
                          "未处于：不施加受伤提升")
        up_snapshots: list[int] = []
        battle2 = _battle([_holder()], _enemies(3), max_rounds=1)
        _forced_chance(battle2, always=True)
        battle2.context.event_bus.subscribe(
            EventType.ROUND_ENDED,
            lambda e: up_snapshots.append(sum(
                _instance_count(battle2, u, "arena_incoming_up")
                for u in battle2.context.units.values())))
        battle2.run()
        self.assertEqual(up_snapshots, [0], "第 1 回合全场没有受伤提升实例")

    def test_holder_damage_up_single_instance(self) -> None:
        # ⑥ 两个目标都已处于：携带者的受伤提升只有 1 个实例
        #    （嵌套 SELF 分支逐目标执行两次：第二遍同来源刷新，不叠加）
        battle = _battle([_holder()], _enemies(2))
        _forced_chance(battle, always=True)
        holder_up: dict[int, int] = {}
        battle.context.event_bus.subscribe(
            EventType.ROUND_ENDED,
            lambda e: holder_up.setdefault(
                e.round_no,
                _instance_count(battle, _unit(battle, "携带者"), "arena_incoming_up")))
        battle.run()
        self.assertEqual(holder_up[2], 1, "第 2 回合（已处于再命中）携带者仍只 1 个实例")
        self.assertEqual(holder_up[3], 1, "第 3 回合（再次刷新）仍只 1 个实例")

    def test_taunt_redirects_normal_attack(self) -> None:
        # ⑦ 被嘲讽敌军的普攻目标 = 携带者
        battle = _battle([_holder()], _enemies(2), max_rounds=2)
        _forced_chance(battle, always=True)
        battle.run()
        normal_attacks = [e for e in _history(battle, "NORMAL_ATTACK")
                          if e.round_no == 2 and e.actor_id == _unit(battle, "敌1").unit_id]
        self.assertTrue(normal_attacks, "敌1 第 2 回合应发动普攻")
        self.assertEqual(normal_attacks[0].target_id, _unit(battle, "携带者").unit_id,
                         "被嘲讽：普攻目标 = 施加嘲讽的携带者")

    def test_provoke_redirects_enemy_random_skill(self) -> None:
        # ⑧ 被挑拨敌军的随机单体敌军战法目标 = 携带者
        enemy_active = {
            "id": "probe_enemy_single", "name": "敌方随机单体", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
            "actions": [{"type": "damage", "damage_type": "WEAPON",
                         "target": "SINGLE_RANDOM_ENEMY", "coefficient": 0.01}],
        }
        skills = {SKILL_ID: _entry(), "probe_enemy_single": enemy_active}
        enemy_a = _general("敌A", attack=1, speed=10,
                           inherent_skill="probe_enemy_single")
        enemy_b = _general("敌B", position="DEPUTY_1", attack=1, speed=9)
        battle = _battle([_holder()], [enemy_a, enemy_b], skills=skills, max_rounds=2)
        _forced_chance(battle, always=True)
        battle.run()
        casts = [e for e in _history(battle, "DAMAGE_DEALT")
                 if (e.payload or {}).get("source_skill_id") == "probe_enemy_single"
                 and e.round_no == 2 and e.actor_id == _unit(battle, "敌A").unit_id]
        self.assertTrue(casts, "敌A 第 2 回合应发动随机单体战法")
        self.assertEqual(casts[0].target_id, _unit(battle, "携带者").unit_id,
                         "被挑拨：随机单体敌军战法目标 = 携带者")

    def test_control_states_can_be_cleansed(self) -> None:
        # ⑨ 主动战法默认可被驱散（removable 按来源推导为 true）：
        #    敌方净化自己的减益时嘲讽、挑拨都被移除
        cleanser = {
            "id": "probe_cleanser", "name": "净化器", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "actions": [{"type": "cleanse", "max": 10, "target": "SELF"}],
            }],
        }
        skills = {SKILL_ID: _entry(), "probe_cleanser": cleanser}
        enemy_a = _general("敌A", attack=1, speed=10, inherent_skill="probe_cleanser")
        enemy_b = _general("敌B", position="DEPUTY_1", attack=1, speed=9)
        battle = _battle([_holder()], [enemy_a, enemy_b], skills=skills, max_rounds=2)
        _forced_chance(battle, always=True)
        battle.run()
        removed = [e for e in _history(battle, "STATE_REMOVED")
                   if e.round_no == 2
                   and (e.payload or {}).get("state_id") in ("taunt", "provoke")]
        removed_states = {(e.payload or {}).get("state_id") for e in removed
                          if e.target_id == _unit(battle, "敌A").unit_id}
        self.assertEqual(removed_states, {"taunt", "provoke"}, "两个控制状态都可被净化移除")

    def test_cast_publication_matches_application(self) -> None:
        # ⑩ 战法目标发布 = 实际施加目标（iterate SKILL_TARGETS：conditional
        #    沿用顶层载体目标遍历，不再二次随机——敌军 3 人 40 种子 × 全回合
        #    逐回合比对，锁 100% 一致）
        mismatches: list[str] = []
        total_rounds = 0
        for seed in range(1, 41):
            battle = _battle([_holder()], _enemies(3), max_rounds=3, seed=seed)
            _forced_chance(battle, always=True)
            publications: list[tuple[int, frozenset]] = []
            trigger_system = battle.systems.skill_trigger_system
            original = trigger_system.on_skill_cast

            def spy(context, actor, runtime, **kwargs):
                publications.append(
                    (context.current_round,
                     frozenset(kwargs.get("target_ids", ()))))
                return original(context, actor, runtime, **kwargs)

            trigger_system.on_skill_cast = spy
            battle.run()
            real_by_round: dict[int, set] = {}
            for e in _by_skill(_history(battle, "STATE_APPLIED",
                                          "STATE_REFRESHED")):
                if (e.payload or {}).get("state_id") in ("taunt", "provoke"):
                    real_by_round.setdefault(e.round_no, set()).add(e.target_id)
            for round_no, target_ids in publications:
                total_rounds += 1
                real = real_by_round.get(round_no, set())
                if set(target_ids) != real:
                    mismatches.append(
                        f"seed={seed} r{round_no} "
                        f"发布={sorted(set(target_ids))} 实际={sorted(real)}")
        self.assertEqual(mismatches, [],
                         f"发布目标必须与实际施加目标 100% 一致，"
                         f"{total_rounds} 个发布回合中出现 {len(mismatches)} 个不一致")
        self.assertGreater(total_rounds, 60, "样本应足够（40 种子 × 3 回合）")


def _unit_by_id(battle, unit_id: str):
    return battle.context.units[unit_id]


class SkillValidationTests(unittest.TestCase):
    """负向：哪些错误会在解析阶段报错、哪些不会。"""

    def test_unknown_branch_condition_key_is_rejected(self) -> None:
        entry = _entry()
        entry["actions"][0]["branches"][0]["conditions"]["has_stat"] = "taunt"
        with self.assertRaises(ConfigError):
            _battle([_holder()], _enemies(2),
                    skills={SKILL_ID: entry})

    def test_top_level_unknown_key_is_silently_ignored(self) -> None:
        # 条目顶层写错键不会有任何报错：多写一个 heal（本战法应有的键是
        # actions），解析照常通过、actions 原样保留——这就是
        # scripts/validate_skills.py 要兜底的漏洞。若框架日后开始对顶层
        # 未知键报错，把这里改成 assertRaises。
        entry = _entry()
        entry["heal"] = {"amount": 500}
        spec = parse_skill_spec(
            SKILL_ID, f"$.skill_library.{SKILL_ID}", {SKILL_ID: entry})
        self.assertEqual(len(spec.actions), 1,
                         "写错的顶层键被静默忽略：效果不受影响")


if __name__ == "__main__":
    unittest.main()

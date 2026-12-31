# -*- coding:utf-8 -*-
"""因粮于敌（指挥，v5.41，2027-01-01 用户口径，自定义组——不挂任何武将自带）。

描述："我军全体造成伤害时，治疗我军群体（1-3人）（治疗率66%，受智力影响，
平分给所有目标）。"

口径（每条原文片段对应一个 test，改口径时两处一起改）：
- ① 入库形状：指挥 / 发动率 1.0 / DAMAGE_DEALT + subject_side TEAM（我军全体
   含携带者，rules R5）/ recovery 治疗率公式 + split_among_targets
                                                    → test_entry_shape
- ② config 形状：description 逐字 / tags 8 键 / 自定义归属
                                                    → test_config_shape
- ③ "我军全体造成伤害时" = 我军任意成员（含携带者）每次造成伤害触发一次治疗；
   敌军造成伤害不触发                               → test_triggers_on_team_damage_only
- ④ "治疗我军群体（1-3人）" = 每次随机 1/2/3 人大致各 1/3；单人治疗率
   66% / 33% / 22%（平分后再走公式）                 → test_heal_count_distribution_and_rate
- ⑤ 候选不足：我军只剩 2 人时，抽到 2 人档和 3 人档都各 33%（抽 3 回落 2 人）
                                                    → test_candidate_shortfall_fallback
- ⑥ "每次伤害都触发——含持续伤害跳伤、群体 / 多段伤害的每一段，没有次数上限"
                                                    → test_dot_and_multihit_no_cap
- ⑦ 执行者 = 携带者（治疗量按携带者智力，而非被治疗者智力）
                                                    → test_actor_is_holder_intelligence
- ⑧ 指挥受伪报压制：携带者被伪报期间不触发          → test_suppressed_by_false_report
- 负向：触发器写错键解析报错；条目顶层写错键静默忽略（靠 validate_skills.py）
                                                    → SkillValidationTests

运行：.venv\\Scripts\\python.exe -X utf8 -m unittest tests.test_yin_liang_yu_di
"""

from __future__ import annotations

import json
import unittest
from collections import Counter
from pathlib import Path

from battle_arena import build_battle, scaling
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "yin_liang_yu_di"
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


SELF_LOSS = {
    # 战前自损：给我军每人造一个稳定的兵力缺口，让之后的每次治疗都真实落地
    # （开局满兵时治疗全部溢出，不产生可观察事件；缺口要大过全场治疗总量，
    # 「每段伤害触发一批」的批次数断言才不会被溢出截断）。
    "id": "probe_self_loss", "name": "自损", "type": "PASSIVE",
    "target": "SELF",
    "triggers": [{
        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
        "actions": [{"type": "damage", "damage_type": "WEAPON",
                     "target": "SELF", "coefficient": 12.0}],
    }],
}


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
    merged = {SKILL_ID: _entry(), "probe_self_loss": SELF_LOSS}
    if skills:
        merged.update(skills)
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": merged, "special_states": {},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _holders(skills_of_holder: str = SKILL_ID, **holder_extra) -> list[dict]:
    return [
        _general("携带者", speed=300, inherent_skill=skills_of_holder,
                 carried_skills=["probe_self_loss"], **holder_extra),
        _general("友甲", position="DEPUTY_1", speed=200, inherent_skill="probe_self_loss"),
        _general("友乙", position="DEPUTY_2", speed=150, inherent_skill="probe_self_loss"),
    ]


def _enemies(attack: int = 100, n: int = 2) -> list[dict]:
    positions = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
    return [_general(f"敌{i}", position=positions[(i - 1) % 3], attack=attack, speed=10)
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


def _team_ids(battle) -> set[str]:
    holder = _unit(battle, "携带者")
    return {u.unit_id for u in battle.context.units.values()
            if u.team_id == holder.team_id}


def _enemy_ids(battle) -> set[str]:
    holder = _unit(battle, "携带者")
    return {u.unit_id for u in battle.context.units.values()
            if u.team_id != holder.team_id}


def _heal_batches(battle, *, actor_id: str | None = None) -> list[list]:
    """把 TROOPS_RECOVERED（按序）按批次分组：与上一批之间没有其他事件视同同批。"""
    batches: list[list] = []
    current: list = []
    for e in battle.context.event_bus.history:
        if e.event_type.name != "TROOPS_RECOVERED":
            if current:
                batches.append(current)
                current = []
            continue
        payload = e.payload or {}
        if actor_id is not None and payload.get("source_id") != actor_id:
            if current:
                batches.append(current)
                current = []
            continue
        if payload.get("source_skill_id") != SKILL_ID:
            if current:
                batches.append(current)
                current = []
            continue
        current.append(e)
    if current:
        batches.append(current)
    return batches


def _hook_randint(battle) -> list[tuple[int, int, int]]:
    """接管 random.randint：记录 (a, b, 实际值)。"""
    calls: list[tuple[int, int, int]] = []
    random = battle.context.random
    original = random.randint

    def hooked(a, b):
        value = original(a, b)
        calls.append((a, b, value))
        return value

    random.randint = hooked
    return calls


def _force_team_choice(battle, forced: int) -> None:
    """(1,3) 治疗人数抽样恒返回 forced（本阵容只有被测战法用这个区间），
    用于把每次治疗钉成单人 / 双人 / 三人批，逐条复算治疗量。"""
    random = battle.context.random
    original = random.randint

    def hooked(a, b):
        if (a, b) == (1, 3):
            return forced
        return original(a, b)

    random.randint = hooked


def _healed_chain(battle, holder) -> list[dict]:
    """按序记录每条被测战法的治疗事件：治疗前的携带者兵力（回调时兵力已含
    本条对携带者的回复，直接扣回）、携带者实时智力、payload。
    必须在 run() 之前调用。"""
    holder_id = holder.unit_id
    records: list[dict] = []

    def on_healed(event) -> None:
        payload = dict(event.payload or {})
        if payload.get("source_skill_id") != SKILL_ID:
            return
        before = holder.troops - (payload.get("actual_recovery", 0)
                                  if event.target_id == holder_id else 0)
        records.append({
            "seq": event.sequence,
            "round": event.round_no,
            "target_id": event.target_id,
            "holder_troops_before": before,
            "intel": scaling.unit_attribute_value(
                battle.context, holder, "INTELLIGENCE"),
            "payload": payload,
        })

    battle.context.event_bus.subscribe(EventType.TROOPS_RECOVERED, on_healed)
    return records


# ---------- 用例 ----------


class SkillEntryTests(unittest.TestCase):
    """入库数据的形状（防止日后被误改）。"""

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "COMMAND")
        self.assertEqual(entry["activation_chance"], 1.0)
        self.assertEqual(entry["target"], "SELF")
        trigger = entry["triggers"][0]
        self.assertEqual(trigger["event"], "DAMAGE_DEALT")
        self.assertEqual(trigger["chance"], 1.0)
        self.assertEqual(trigger["conditions"], {"subject_side": "TEAM"})
        recovery = trigger["actions"][0]
        self.assertEqual(recovery["type"], "recovery")
        self.assertEqual(recovery["attribute"], "INTELLIGENCE")
        self.assertEqual(recovery["heal_coefficient"], 0.66)
        self.assertTrue(recovery["split_among_targets"])
        self.assertEqual(recovery["target"], "CHOOSE_N_RANDOM_TEAM")
        self.assertEqual(recovery["target_count"], [1, 3])

    def test_config_shape(self) -> None:
        config = _config_entry()
        self.assertEqual(
            config["description"],
            "我军全体造成伤害时，治疗我军群体（1-3人）"
            "（治疗率66%，受智力影响，平分给所有目标）。")
        tags = config["tags"]
        self.assertEqual(set(tags), {"effect", "damage_type", "damage_state",
                                     "target", "scope", "control", "buff", "debuff"})
        for key, values in tags.items():
            self.assertEqual(len(values), len(set(values)), f"tags.{key} 不应重复")
        self.assertEqual(tags["effect"], ["增益"])
        self.assertEqual(tags["buff"], ["兵力恢复"])
        self.assertEqual(tags["scope"], ["群体"])
        self.assertEqual(config["source"], "custom")
        self.assertEqual(config["sources"], ["custom"])
        self.assertEqual(config["source_title"], "自定义")
        self.assertEqual(config["library_group"], "custom")
        entry = _entry()
        self.assertNotIn("notes", entry)
        self.assertNotIn("influence_notes", entry)


class SkillEffectTests(unittest.TestCase):
    """逐条口径的效果：每条原文片段至少一个断言。"""

    def test_triggers_on_team_damage_only(self) -> None:
        # ③ 我军任意成员（含携带者）造成伤害后触发治疗；敌军造成伤害不触发
        battle = _battle(_holders(), _enemies(), max_rounds=2)
        battle.run()
        holder_id = _unit(battle, "携带者").unit_id
        batches = _heal_batches(battle, actor_id=holder_id)
        self.assertTrue(batches, "我军造成伤害应触发治疗")
        for batch in batches:
            for e in batch:
                self.assertEqual((e.payload or {}).get("source_id"), holder_id,
                                 "执行者 = 携带者")
                self.assertEqual(e.target_id in _team_ids(battle), True,
                                 "治疗目标在我军（含携带者本人）")
        # 敌军行动（第 1 回合末）之后到下一批我军伤害前，不应有治疗批次
        events = battle.context.event_bus.history
        enemy_attacked = False
        for e in events:
            if (e.event_type.name == "DAMAGE_DEALT"
                    and e.round_no == 1 and e.actor_id in _enemy_ids(battle)):
                enemy_attacked = True
                continue
            if (enemy_attacked and e.event_type.name == "DAMAGE_DEALT"
                    and e.actor_id in _team_ids(battle)):
                break  # 下一批我军伤害开始，窗口结束
            if enemy_attacked and e.event_type.name == "TROOPS_RECOVERED":
                self.fail("敌军造成伤害不应触发治疗")

    def test_heal_count_distribution_and_rate(self) -> None:
        # ④ 多种子下治疗人数 1/2/3 大致各 1/3；单人治疗率 66%/33%/22%
        # 治疗量 = (兵力回复(携带者兵力) + 携带者智力) × (66%/N)，source_troops
        # 缺省 CASTER 读携带者兵力；平分的是率（先平分再走公式）。
        draws: Counter[int] = Counter()
        for seed in range(1, 25):
            battle = _battle(_holders(), _enemies(), max_rounds=2, seed=seed)
            calls = _hook_randint(battle)
            battle.run()
            draws.update(value for a, b, value in calls if (a, b) == (1, 3))
        total = sum(draws.values())
        self.assertGreater(total, 100, f"随机抽样样本不足：{total}")
        for value in (1, 2, 3):
            share = draws[value] / total
            self.assertGreater(share, 0.25, f"抽 {value} 人档占比 {share:.2f} 过低")
            self.assertLess(share, 0.42, f"抽 {value} 人档占比 {share:.2f} 过高")
        # 三种人档的治疗率分别逐条复算：66% / 33% / 22%（平分后再走公式）
        checked: Counter[int] = Counter()
        for forced in (1, 2, 3):
            for seed in range(1, 9):
                battle = _battle(_holders(), _enemies(), max_rounds=2, seed=seed)
                _force_team_choice(battle, forced)
                holder = battle.context.units[_unit(battle, "携带者").unit_id]
                records = _healed_chain(battle, holder)
                battle.run()
                formula = battle.systems.treatment_formula_system
                for record in records[:3]:
                    expected = formula.calculate(
                        rate=0.66 / forced,
                        source_troops=record["holder_troops_before"],
                        source_attribute=record["intel"],
                    ).nominal_recovery
                    self.assertEqual(
                        record["payload"].get("base_recovery"), expected,
                        f"N={forced}：治疗量 = 公式(率 66%/{forced} = "
                        f"{0.66 / forced:.2f}，基数 = 携带者兵力回复 + 携带者智力)")
                    checked[forced] += 1
        for forced in (1, 2, 3):
            self.assertGreater(checked[forced], 0,
                               f"N={forced} 档未观察到可复算的治疗事件")

    def test_candidate_shortfall_fallback(self) -> None:
        # ⑤ 我军只剩 2 人时，抽到 2 人档和 3 人档都各 33%（抽 3 回落 2 人）：
        #    randint 仍均匀抽 1/2/3；友乙 troops=1 在战前自损阶段即阵亡，
        #    之后整场我军只有 2 个候选
        defender = _general("友乙", position="DEPUTY_2", speed=5, troops=1,
                            inherent_skill="probe_self_loss", defense=1)
        holders = _holders()
        holders = [holders[0], holders[1], defender]
        draws: Counter[int] = Counter()
        two_target_batches = 0
        used_seeds = 0
        for seed in range(1, 25):
            battle = _battle(holders, _enemies(), max_rounds=3, seed=seed)
            calls = _hook_randint(battle)
            battle.run()
            if _unit(battle, "友乙").is_alive:
                continue  # 只统计减员后的对局
            used_seeds += 1
            holder_id = _unit(battle, "携带者").unit_id
            draws.update(value for a, b, value in calls if (a, b) == (1, 3))
            batches = _heal_batches(battle, actor_id=holder_id)
            for batch in batches:
                self.assertLessEqual(len(batch), 2, "候选只有 2 人时批次不得超出")
                if len(batch) == 2:
                    two_target_batches += 1
        self.assertGreater(used_seeds, 0, "应存在我军只剩 2 人的对局")
        self.assertGreater(draws[3], 0, "应观察到抽 3 人档的抽样")
        self.assertGreater(two_target_batches, 0, "抽 2/3 人档时应出现 2 人批次（回落）")
        total = sum(draws.values())
        self.assertGreater(total, 0, "减员后应仍有 (1,3) 抽样")
        for value in (1, 2, 3):
            share = draws[value] / total
            self.assertGreater(share, 0.20, f"候选不足时抽 {value} 占比 {share:.2f} 异常")
            self.assertLess(share, 0.47, f"候选不足时抽 {value} 占比 {share:.2f} 异常")

    def test_dot_and_multihit_no_cap(self) -> None:
        # ⑥ 持续伤害跳伤也触发、多段伤害逐段触发、无次数上限
        # 友甲带灼烧（跳伤 actor = 施加者友甲）、友乙带多段被动（每回合开始
        # 对敌军单体连打 2 段 + 对敌军全体各 1 段，actor = 友乙）——
        # 全部是我军造成的伤害，每段各触发一次治疗，批次数 == 伤害段数。
        burn_skill = {
            "id": "probe_burn", "name": "灼烧器", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "SINGLE_RANDOM_ENEMY",
            "actions": [{"type": "state", "state_id": "burn",
                         "target": "SINGLE_RANDOM_ENEMY", "duration": 2,
                         "continuous_damage_coefficient": 0.5, "removable": True}],
        }
        multi_hit = {
            "id": "probe_multi", "name": "多段器", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "ROUND_START", "chance": 1.0,
                "actions": [
                    {"type": "repeat", "min": 2, "max": 2,
                     "actions": [{"type": "damage", "damage_type": "WEAPON",
                                  "target": "FIXED_ALL_ENEMIES", "coefficient": 0.01}]},
                ],
            }],
        }
        skills = {"probe_burn": burn_skill, "probe_multi": multi_hit}
        enemy = _general("敌主", attack=1, speed=10)
        enemy2 = _general("敌副", position="DEPUTY_1", attack=1, speed=9)
        holders = [
            _general("携带者", speed=300, inherent_skill=SKILL_ID,
                     carried_skills=["probe_self_loss"]),
            _general("友甲", position="DEPUTY_1", speed=200,
                     inherent_skill="probe_burn",
                     carried_skills=["probe_self_loss"]),
            _general("友乙", position="DEPUTY_2", speed=150,
                     inherent_skill="probe_multi",
                     carried_skills=["probe_self_loss"]),
        ]
        battle = _battle(holders, [enemy, enemy2], skills=skills, max_rounds=2)
        battle.run()
        holder_id = _unit(battle, "携带者").unit_id
        batches = _heal_batches(battle, actor_id=holder_id)
        damage_events = [e for e in _history(battle, "DAMAGE_DEALT")
                         if e.actor_id in _team_ids(battle)]
        multi_hits = [e for e in damage_events
                      if (e.payload or {}).get("source_skill_id") == "probe_multi"]
        # 多段伤害逐段触发：8 段（每回合 repeat 2 轮 × 敌军 2 人），每段之后
        # 到下一段之前都有治疗批次
        self.assertEqual(len(multi_hits), 8, "多段器应造成 8 段伤害")
        all_events = battle.context.event_bus.history
        for hit in multi_hits:
            between = [e for e in all_events
                       if e.sequence > hit.sequence
                       and e.event_type.name != "TROOPS_RECOVERED"]
            next_non_heal = min((e.sequence for e in between), default=10 ** 9)
            healed_between = [e for e in all_events
                              if e.sequence > hit.sequence
                              and e.sequence < next_non_heal
                              and e.event_type.name == "TROOPS_RECOVERED"
                              and (e.payload or {}).get("source_skill_id") == SKILL_ID]
            self.assertTrue(healed_between,
                            f"seq={hit.sequence} 的多段伤害之后应立即触发治疗")
        # 无次数上限：两回合 12+ 段我军伤害全部各自触发（没有 max_fires 拦截），
        # 治疗批次数随伤害段数线性增长
        self.assertGreaterEqual(len(batches), 10,
                                f"应触发 {len(batches)} 批（伤害 {len(damage_events)} 段）")
        dot_ticks = [e for e in damage_events
                     if (e.payload or {}).get("source_state_id") == "burn"]
        self.assertTrue(dot_ticks, "灼烧应至少跳伤一次")
        # 跳伤之后紧跟一次治疗批次
        seq_after_dot = dot_ticks[0].sequence
        follow = [e for e in _history(battle, "TROOPS_RECOVERED")
                  if e.sequence > seq_after_dot
                  and (e.payload or {}).get("source_skill_id") == SKILL_ID]
        self.assertTrue(follow, "持续伤害跳伤应触发治疗")

    def test_actor_is_holder_intelligence(self) -> None:
        # ⑦ 执行者 = 携带者：治疗量按携带者智力（友甲 / 友乙智力 800 也不按
        # 它们算），兵力基数也是携带者的（source_troops 缺省 CASTER）。
        # 强制单人批（N=1，率 66%）让复算不依赖批次分组。
        holders = [
            _general("携带者", speed=300, intelligence=100, inherent_skill=SKILL_ID,
                     carried_skills=["probe_self_loss"]),
            _general("友甲", position="DEPUTY_1", speed=200, intelligence=800,
                     inherent_skill="probe_self_loss"),
            _general("友乙", position="DEPUTY_2", speed=150, intelligence=800,
                     inherent_skill="probe_self_loss"),
        ]
        observed = 0
        for seed in range(1, 13):
            battle = _battle(holders, _enemies(), max_rounds=2, seed=seed)
            _force_team_choice(battle, 1)
            holder = battle.context.units[_unit(battle, "携带者").unit_id]
            records = _healed_chain(battle, holder)
            battle.run()
            formula = battle.systems.treatment_formula_system
            for record in records:
                if record["target_id"] == holder.unit_id:
                    continue
                expected = formula.calculate(
                    rate=0.66, source_troops=record["holder_troops_before"],
                    source_attribute=record["intel"]).nominal_recovery
                self.assertEqual(record["payload"].get("base_recovery"), expected,
                                 "治疗量 = 公式(携带者兵力 + 携带者智力)——执行者与"
                                 "兵力 / 智力基数都是携带者")
                other = formula.calculate(
                    rate=0.66, source_troops=record["holder_troops_before"],
                    source_attribute=record["intel"] * 6).nominal_recovery
                self.assertNotEqual(record["payload"].get("base_recovery"), other,
                                    "不应按目标（高智力）复算")
                observed += 1
                break
            if observed:
                break
        self.assertGreater(observed, 0, "应观察到治疗友军的单人批次")

    def test_suppressed_by_false_report(self) -> None:
        # ⑧ 指挥受伪报压制：携带者被伪报期间不触发
        reporter = {
            "id": "probe_reporter", "name": "伪报器", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "false_report",
                             "target": "SINGLE_ENEMY_COMMANDER", "duration": 99,
                             "removable": True}],
            }],
        }
        skills = {"probe_reporter": reporter}
        enemy = _general("敌主", attack=1, speed=10, inherent_skill="probe_reporter")
        enemy2 = _general("敌副", position="DEPUTY_1", attack=1, speed=9)
        battle = _battle(_holders(), [enemy, enemy2], skills=skills, max_rounds=2)
        battle.run()
        holder_id = _unit(battle, "携带者").unit_id
        applied = [e for e in _history(battle, "STATE_APPLIED")
                   if (e.payload or {}).get("state_id") == "false_report"
                   and e.target_id == holder_id]
        self.assertTrue(applied, "前置：携带者确实被施加伪报")
        healed = [e for e in _by_skill(_history(battle, "TROOPS_RECOVERED"))
                  if e.sequence > applied[0].sequence]
        self.assertFalse(healed, "携带者被伪报压制期间指挥触发器应停发")
        damaged = [e for e in _history(battle, "DAMAGE_DEALT")
                   if e.actor_id in _team_ids(battle)
                   and e.sequence > applied[0].sequence]
        self.assertTrue(damaged, "前置：伪报之后我军确实造成过伤害")


class SkillValidationTests(unittest.TestCase):
    """负向：哪些错误会在解析阶段报错、哪些不会。"""

    def test_unknown_trigger_key_is_rejected(self) -> None:
        entry = _entry()
        entry["triggers"][0]["chance_scalng"] = {"attribute": "INTELLIGENCE",
                                                 "a": 1, "b": 1, "c": 1}
        with self.assertRaises(ConfigError):
            _battle(_holders(), _enemies(), skills={SKILL_ID: entry})

    def test_top_level_unknown_key_is_silently_ignored(self) -> None:
        # 条目顶层写错键不会有任何报错：多写一个 heal（本战法应有的键是
        # triggers），解析照常通过、triggers 原样保留——这就是
        # scripts/validate_skills.py 要兜底的漏洞。若框架日后开始对顶层
        # 未知键报错，把这里改成 assertRaises。
        entry = _entry()
        entry["heal"] = {"amount": 500}
        spec = parse_skill_spec(
            SKILL_ID, f"$.skill_library.{SKILL_ID}", {SKILL_ID: entry})
        self.assertEqual(len(spec.triggers), 1,
                         "写错的顶层键被静默忽略：触发器不受影响")


if __name__ == "__main__":
    unittest.main()

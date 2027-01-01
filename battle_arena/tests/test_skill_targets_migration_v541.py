# -*- coding:utf-8 -*-
"""v5.41 目标发布迁移（2027-01-01 用户裁决）：5 条「顶层选目标 + 内部动作
重复随机」战法迁到 conditional iterate SKILL_TARGETS。

迁移条目（battle_arena/data/skills.json）：
- 十面埋伏   shi_mian_mai_fu：group(自带随机 2 敌) → conditional SKILL_TARGETS；
- 将门虎女   jiang_men_hu_niang：group(自带随机 2 敌) → conditional SKILL_TARGETS
  （两条 triggers 不动）；
- 夺魂挟魄   duo_hun_xie_po：steal 自带 SINGLE_RANDOM_ENEMY → conditional
  SKILL_TARGETS；
- 神机莫测   shen_ji_mo_ce：state confusion 自带 SINGLE_RANDOM_ENEMY →
  conditional SKILL_TARGETS（后半段 ALL_OTHER_UNITS conditional 不动）；
- 五兵之烈   st_wu_bing_zhi_lie：攻击段 group(自带随机 2 敌) → conditional
  SKILL_TARGETS（+无条件兜底分支）；弓 60% 分支覆盖 iterate 为
  FIXED_ALL_ENEMIES（60% 只判一次、全体效果只结算一次），其余武器分支沿用
  发布 2 人。

口径（每条对应一个 test，改口径时两处一起改）：
- ① 五条各自的「发布 = 实际」：scheduler.records 里 ACTIVATED 记录的
   target_ids == 事件流回放的迁移段实际作用目标（敌 3 人 > 目标数，改前
   两次独立抽样会同批失败）          → test_<skill>_published_equals_actual ×5
- ② 五兵之烈弓分支三档：命中 → 实际 = 存活敌军全体且逐目标恰好一次；
   未命中 → 实际 = 发布 2 人；非弓 → 实际 = 发布 2 人
                                    → test_wu_bing_bow_branch_three_tiers
- ③ 负向：iterate SKILL_TARGETS 与 target_count 同写解析报错；
   老写法（group 自带随机目标）敌 3 人时确会出现「发布 ≠ 实际」
   （证明迁移修的正是这个）          → NegativeTests

运行：.venv\\Scripts\\python.exe -X utf8 -m unittest tests.test_skill_targets_migration_v541
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
RAW = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
SPECIAL = RAW.get("special_states") or {}
LIB = RAW["skill_library"]

SEEDS = 12
ROUNDS = 3


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 60000,
        "attack": 100, "defense": 200, "speed": 100, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _enemies(n=3):
    positions = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
    return [_general(f"敌{i}", position=positions[(i - 1) % 3], attack=1,
                     speed=10 - i)
            for i in range(1, n + 1)]


def _battle(sid, seed, *, rounds=ROUNDS, weapon=None, library=None):
    entry = json.loads(json.dumps((library or LIB)[sid]))
    entry["activation_chance"] = 1.0          # 强制发动，聚焦目标发布
    holder = _general("甲", speed=300, inherent_skill=sid)
    if weapon:
        holder["equipment_loadout"] = [{
            "item_id": "e1", "item_name": "测试武器",
            "attributes": {}, "skills": [], "weapon_kind": weapon}]
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {sid: entry},
        "special_states": SPECIAL,
        "teams": [{"generals": [holder]}, {"generals": _enemies(3)}],
    })
    return build_battle(config, seed=seed)


def _casts(battle, sid):
    """[(record, window_events)]——record.target_ids 为发布目标。"""
    records = [r for r in battle.scheduler.records if r.skill_id == sid]
    history = battle.context.event_bus.history
    out = []
    for index, record in enumerate(records):
        lo = record.sequence
        hi = (records[index + 1].sequence
              if index + 1 < len(records) else 10 ** 18)
        window = [e for e in history if lo <= e.sequence < hi]
        out.append((record, window))
    return out


def _state_targets(window, sid, state_ids):
    return {e.target_id for e in window
            if e.event_type.name in ("STATE_APPLIED", "STATE_REFRESHED",
                                     "STATE_APPLICATION_REJECTED")
            and (e.payload or {}).get("source_skill_id") == sid
            and (e.payload or {}).get("state_id") in state_ids}


def _damage_counts(window, sid, coefficient):
    counts = {}
    for e in window:
        payload = e.payload or {}
        if (e.event_type.name == "DAMAGE_DEALT"
                and payload.get("source_skill_id") == sid
                and payload.get("source_state_id") is None
                and payload.get("coefficient") == coefficient):
            counts[e.target_id] = counts.get(e.target_id, 0) + 1
    return counts


def _actual(sid, window, actor_id):
    """迁移段实际作用目标集合（事件流回放）。"""
    if sid == "shi_mian_mai_fu":
        return _state_targets(window, sid, {"healing_ban", "rebellion"})
    if sid == "jiang_men_hu_niang":
        return (set(_damage_counts(window, sid, 1.28))
                | _state_targets(window, sid, {"hu_chen"}))
    if sid == "duo_hun_xie_po":
        return {e.target_id for e in window
                if e.event_type.name in ("STATE_APPLIED", "STATE_REFRESHED",
                                         "STATE_APPLICATION_REJECTED")
                and (e.payload or {}).get("source_skill_id") == sid
                and e.target_id != actor_id}
    if sid == "shen_ji_mo_ce":
        for e in window:
            payload = e.payload or {}
            if (e.event_type.name in ("STATE_APPLIED", "STATE_REFRESHED",
                                      "STATE_APPLICATION_REJECTED")
                    and payload.get("source_skill_id") == sid
                    and payload.get("state_id") == "confusion"):
                return {e.target_id}
        return set()
    if sid == "st_wu_bing_zhi_lie":
        return set(_damage_counts(window, sid, 3.0))
    raise AssertionError(sid)


class PublishedEqualsActualTests(unittest.TestCase):
    """① 五条战法：发布（ACTIVATED target_ids）= 实际（事件流回放）。"""

    def _check(self, sid, *, rounds=ROUNDS, weapon=None):
        mismatches = []
        casts = 0
        for seed in range(1, SEEDS + 1):
            battle = _battle(sid, seed, rounds=rounds, weapon=weapon)
            battle.run()
            for record, window in _casts(battle, sid):
                if record.status != "ACTIVATED":
                    continue
                casts += 1
                actual = _actual(sid, window, record.actor_id)
                if actual != set(record.target_ids):
                    mismatches.append(
                        f"seed={seed} r{record.round_no} "
                        f"发布={sorted(record.target_ids)} "
                        f"实际={sorted(actual)}")
        self.assertGreater(casts, 10, f"{sid} 应有足量发动样本")
        self.assertEqual(mismatches, [],
                         f"{sid} 发布目标必须与实际作用目标 100% 一致："
                         + "；".join(mismatches))

    def test_shi_mian_mai_fu_published_equals_actual(self):
        self._check("shi_mian_mai_fu")

    def test_jiang_men_hu_niang_published_equals_actual(self):
        self._check("jiang_men_hu_niang")

    def test_duo_hun_xie_po_published_equals_actual(self):
        # 偷取 2 回合持续：跑 2 回合避免第 3 次偷同目标的「刷新不发出
        # STATE_APPLIED」观察盲区（属性状态刷新只发首次的口径）
        self._check("duo_hun_xie_po", rounds=2)

    def test_shen_ji_mo_ce_published_equals_actual(self):
        self._check("shen_ji_mo_ce")

    def test_st_wu_bing_zhi_lie_published_equals_actual(self):
        self._check("st_wu_bing_zhi_lie", weapon="sword")


class WuBingBowBranchTests(unittest.TestCase):
    """② 五兵之烈弓分支三档（命中全体一次 / 未命中 2 人 / 非弓 2 人）。"""

    def test_wu_bing_bow_branch_three_tiers(self):
        sid = "st_wu_bing_zhi_lie"
        hit = miss = 0
        for seed in range(1, SEEDS * 2 + 1):
            battle = _battle(sid, seed, weapon="bow")
            battle.run()
            enemy_ids = {u.unit_id for u in battle.context.units.values()
                         if u.name.startswith("敌")}
            for record, window in _casts(battle, sid):
                if record.status != "ACTIVATED":
                    continue
                counts = _damage_counts(window, sid, 3.0)
                published = set(record.target_ids)
                self.assertTrue(
                    all(n == 1 for n in counts.values()),
                    f"seed={seed} r{record.round_no} 每个目标恰好一次：{counts}")
                if len(counts) == 3:
                    hit += 1
                    self.assertEqual(set(counts), enemy_ids,
                                     "弓命中：实际作用目标 = 存活敌军全体")
                    self.assertTrue(
                        published <= set(counts),
                        f"弓命中：发布 {sorted(published)} ⊆ 全体")
                elif len(counts) == 2:
                    miss += 1
                    self.assertEqual(
                        set(counts), published,
                        f"弓未命中：实际 = 发布 2 人（seed={seed} "
                        f"r{record.round_no}）")
                else:
                    self.fail(f"seed={seed} 目标数异常：{counts}")
        self.assertGreater(hit, 3, "应出现弓命中档（60%）")
        self.assertGreater(miss, 3, "应出现弓未命中档（40% 兜底）")

    def test_non_bow_weapon_hits_published_two(self):
        sid = "st_wu_bing_zhi_lie"
        for weapon in ("sword", "blade", "pole", "other", None):
            checked = 0
            for seed in range(1, 6):
                battle = _battle(sid, seed, weapon=weapon)
                battle.run()
                for record, window in _casts(battle, sid):
                    if record.status != "ACTIVATED":
                        continue
                    counts = _damage_counts(window, sid, 3.0)
                    self.assertEqual(
                        set(counts), set(record.target_ids),
                        f"weapon={weapon} seed={seed}: 实际 = 发布 2 人")
                    checked += 1
            self.assertGreater(checked, 0, f"weapon={weapon} 应有发动")


class NegativeTests(unittest.TestCase):
    """③ 负向：解析守门 + 老写法确有「发布 ≠ 实际」（迁移的动机）。"""

    def test_skill_targets_with_target_count_rejected(self):
        # iterate SKILL_TARGETS 与 target_count 同写 → 解析期中文报错
        entry = json.loads(json.dumps(LIB["duo_hun_xie_po"]))
        entry["activation_chance"] = 1.0
        entry["actions"][0]["target_count"] = 2
        holder = _general("甲", speed=300, inherent_skill="duo_hun_xie_po")
        with self.assertRaises(ConfigError) as ctx:
            config = parse_config({
                "max_rounds": 1, "seed": 1,
                "skill_library": {"duo_hun_xie_po": entry},
                "special_states": SPECIAL,
                "teams": [{"generals": [holder]}, {"generals": _enemies(3)}],
            })
            build_battle(config, seed=1)
        self.assertIn("target_count", str(ctx.exception))

    def test_old_group_style_really_mismatches(self):
        # 老写法（group 自带随机目标）敌 3 人时两次独立抽样会同批失败：
        # 24 次施放里至少一次「发布 ≠ 实际」——证明迁移修的正是这个
        old_style = {
            "id": "probe_old_group_style", "name": "旧写法探针",
            "type": "ACTIVE", "activation_chance": 1.0,
            "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": 2,
            "actions": [{
                "type": "group", "target": "CHOOSE_N_RANDOM_ENEMIES",
                "target_count": 2,
                "actions": [{"type": "state", "state_id": "healing_ban",
                             "duration": 2, "removable": True}],
            }],
        }
        mismatches = 0
        casts = 0
        for seed in range(1, SEEDS * 2 + 1):
            config = parse_config({
                "max_rounds": 2, "seed": seed,
                "skill_library": {"probe_old_group_style": old_style},
                "special_states": SPECIAL,
                "teams": [{"generals": [_general(
                    "甲", speed=300, inherent_skill="probe_old_group_style")]},
                    {"generals": _enemies(3)}],
            })
            battle = build_battle(config, seed=seed)
            battle.run()
            for record, window in _casts(battle, "probe_old_group_style"):
                if record.status != "ACTIVATED":
                    continue
                casts += 1
                actual = _state_targets(window, "probe_old_group_style",
                                        {"healing_ban"})
                if actual != set(record.target_ids):
                    mismatches += 1
        self.assertEqual(casts, SEEDS * 4, "每次施放都应被检查")
        self.assertGreater(
            mismatches, 0,
            "老写法敌 3 人应出现发布 ≠ 实际（迁移动机；全同批概率约 (1/3)^24）")


if __name__ == "__main__":
    unittest.main()

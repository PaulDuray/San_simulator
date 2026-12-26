# -*- coding:utf-8 -*-
"""装备锻造、目录与特技数据的单元测试（v5.33 任务包 A）。

覆盖计划 §5 A 第 3 条要点：固定随机源逐分支断言、数据文件自检
（113 件具名装备 / 附录 2 的 81 条评级 / 无兵种适性 / id 唯一 / 107 条 /
实装 21 条）、大样本品质分布校验。随机源用 ScriptedRng（脚本回放）或
固定种子的 random.Random；数据一律来自随库 JSON 与内存构造，不碰用户本地数据。
"""

from __future__ import annotations

import json
import random
import re
import tempfile
import unittest
from pathlib import Path

from battle_arena import equipment as eq


class ScriptedRng:
    """按脚本依次回放 [0,1) 随机数的伪随机源（只实现 equipment 用到的方法）。"""

    def __init__(self, values):
        self.values = list(values)

    def random(self):
        if not self.values:
            raise AssertionError("脚本化随机源已耗尽")
        return self.values.pop(0)

    def uniform(self, low, high):
        return low + (high - low) * self.random()

    def choice(self, seq):
        seq = list(seq)
        index = min(int(self.random() * len(seq)), len(seq) - 1)
        return seq[index]

    def sample(self, seq, count):
        seq = list(seq)
        picked = []
        for _ in range(count):
            index = min(int(self.random() * len(seq)), len(seq) - 1)
            picked.append(seq.pop(index))
        return picked


# ---------------------------------------------------------------------------
# 内存夹具：可控目录与特技池（脚本化测试用；真实数据自检另起一类）
# ---------------------------------------------------------------------------


def fixture_catalog() -> dict:
    """武器只有 attack/defense 两维的极简目录，数值照契约 4.2。"""
    return {
        "schema_version": 1,
        "types": [
            {"id": "weapon", "label": "武器", "glyph": "武", "attribute_pool": ["attack", "defense"]},
        ],
        "attributes": [
            {"key": "attack", "label": "武力"},
            {"key": "defense", "label": "统率"},
            {"key": "intelligence", "label": "智力"},
            {"key": "speed", "label": "速度"},
            {"key": "politics", "label": "政治"},
            {"key": "charisma", "label": "魅力"},
        ],
        "qualities": [
            {"id": "common", "label": "凡品", "rank": 0, "min_total": 2.5, "max_total": 5, "color": "#b9c0c8", "base_prob": 0.64},
            {"id": "refined", "label": "精品", "rank": 1, "min_total": 4, "max_total": 8, "color": "#5aa7e6", "base_prob": 0.25},
            {"id": "superior", "label": "上品", "rank": 2, "min_total": 7, "max_total": 14, "color": "#b07cf0", "base_prob": 0.1},
            {"id": "legendary", "label": "珍品", "rank": 3, "min_total": 10, "max_total": 20, "color": "#e8a13a", "base_prob": 0.01},
        ],
        "forge": {
            "fail_base": 0.01,
            "fail_cap": 0.5,
            "kind_weights": {"weapon": [55, 30, 12, 3]},
            "min_share": 0.1,
            "decimals": 2,
            "skill_count_weights": {"superior": [70, 25, 5], "legendary": [40, 45, 15]},
            "exclusive_weight": 0.25,
            "legendary_change": {"up": [0.1, 0.3], "flat": [-0.1, 0.1], "down": [-0.3, -0.1], "weights": [20, 30, 50]},
            "legendary_skill_change": {"lose": 10, "keep": 70, "same_tier": 15, "upgrade_or_gain": 5},
        },
        "names": {
            "weapon": {
                "common": [],
                "refined": ["精铁剑"],
                "superior": ["双铁戟"],
                "legendary": ["丈八蛇矛"],
            }
        },
        "draft_note": "凡品 / 精品通用装备名为草稿，待用户修订",
    }


def fixture_skill(
    skill_id,
    name,
    slot="weapon",
    tier="T2",
    category="generic",
    equipment="",
    generals=None,
    effect=None,
    implemented=False,
) -> dict:
    if effect is None:
        effect = {"kind": "none"}
    return {
        "id": skill_id,
        "name": name,
        "slot": slot,
        "tier": tier,
        "category": category,
        "equipment": equipment,
        "generals": list(generals or []),
        "sources": [],
        "provisional_tier": False,
        "description": f"{name}效果原文",
        "effect": effect,
        "implemented": implemented,
    }


def fixture_skills() -> dict:
    return {
        "eq_hu_zhi": fixture_skill(
            "eq_hu_zhi", "虎峙", category="general_exclusive", equipment="丈八蛇矛", generals=["张苞"]
        ),
        "eq_jian_xiong": fixture_skill(
            "eq_jian_xiong", "奸雄", category="general_exclusive", equipment="倚天剑", generals=["曹操"], tier="T0"
        ),
        "eq_man_li": fixture_skill(
            "eq_man_li", "蛮力", effect={"kind": "attribute", "bonus": {"attack": 8}}, implemented=True
        ),
        "eq_ning_shen": fixture_skill("eq_ning_shen", "凝神"),
        "eq_yao_qi": fixture_skill("eq_yao_qi", "妖气", tier="T1"),
    }


def legendary_weapon(skills=("eq_hu_zhi",), attack=12.0, defense=3.0, forge_count=1) -> dict:
    return {
        "id": "e000001",
        "name": "丈八蛇矛",
        "type": "weapon",
        "quality": "legendary",
        "attributes": {"attack": attack, "defense": defense},
        "skills": list(skills),
        "forge_count": forge_count,
        "holder": "zhang_bao",
        "created_at": "2026-12-26T08:00:00",
    }


def refined_weapon(forge_count=1) -> dict:
    return {
        "id": "e000001",
        "name": "精铁剑",
        "type": "weapon",
        "quality": "refined",
        "attributes": {"attack": 5.0},
        "skills": [],
        "forge_count": forge_count,
        "holder": "liu_bei",
        "created_at": "2026-12-26T08:00:00",
    }


def state_with(item: dict) -> dict:
    state = eq.empty_state()
    state["seq"] = 1
    state["items"][item["id"]] = item
    state["forge_slots"][item["type"]] = item["id"]
    return state


# ---------------------------------------------------------------------------
# 基础概率
# ---------------------------------------------------------------------------


class FailureChanceTests(unittest.TestCase):
    def test_zero_forge_count_is_free(self):
        self.assertEqual(eq.failure_chance(0), 0.0)

    def test_doubling_progression(self):
        self.assertEqual(eq.failure_chance(1), 0.01)
        self.assertEqual(eq.failure_chance(2), 0.02)
        self.assertEqual(eq.failure_chance(3), 0.04)
        self.assertEqual(eq.failure_chance(6), 0.32)

    def test_cap_at_half(self):
        self.assertEqual(eq.failure_chance(7), 0.5)
        self.assertEqual(eq.failure_chance(12), 0.5)


class QualityDistributionTests(unittest.TestCase):
    def test_common_is_base_distribution(self):
        self.assertEqual(
            eq.quality_distribution("common"),
            {"common": 0.64, "refined": 0.25, "superior": 0.1, "legendary": 0.01},
        )

    def test_refined_equal_ratio(self):
        dist = eq.quality_distribution("refined")
        self.assertAlmostEqual(dist["refined"], 0.25 / 0.36, places=9)
        self.assertAlmostEqual(dist["superior"], 0.1 / 0.36, places=9)
        self.assertAlmostEqual(dist["legendary"], 0.01 / 0.36, places=9)
        self.assertEqual(dist["common"], 0.0)

    def test_superior_equal_ratio(self):
        dist = eq.quality_distribution("superior")
        self.assertAlmostEqual(dist["superior"], 0.1 / 0.11, places=9)
        self.assertAlmostEqual(dist["legendary"], 0.01 / 0.11, places=9)
        self.assertEqual([dist["common"], dist["refined"]], [0.0, 0.0])

    def test_legendary_is_stable(self):
        self.assertEqual(eq.quality_distribution("legendary"), {"common": 0.0, "refined": 0.0, "superior": 0.0, "legendary": 1.0})

    def test_all_sum_to_one(self):
        for quality in eq.QUALITY_IDS:
            self.assertAlmostEqual(sum(eq.quality_distribution(quality).values()), 1.0, places=9)

    def test_invalid_quality_raises(self):
        with self.assertRaises(eq.EquipmentError):
            eq.quality_distribution("epic")


# ---------------------------------------------------------------------------
# generate_item
# ---------------------------------------------------------------------------


class GenerateItemScriptedTests(unittest.TestCase):
    def test_scripted_superior_weapon(self):
        catalog = fixture_catalog()
        # 名字 0.0 → 双铁戟；总和 0.5 → 10.5；1 种属性；抽中 attack；不出特技
        rng = ScriptedRng([0.0, 0.5, 0.0, 0.0, 0.5])
        item = eq.generate_item(
            "weapon", "superior", 1, rng, catalog=catalog, skills=fixture_skills(),
            now="2026-12-26T12:00:00",
        )
        self.assertEqual(item["id"], "e000001")
        self.assertEqual(item["name"], "双铁戟")
        self.assertEqual(item["quality"], "superior")
        self.assertEqual(item["attributes"], {"attack": 10.5})
        self.assertEqual(item["skills"], [])
        self.assertEqual(item["forge_count"], 0)
        self.assertIsNone(item["holder"])
        self.assertEqual(item["created_at"], "2026-12-26T12:00:00")

    def test_draft_fallback_name_when_list_empty(self):
        catalog = fixture_catalog()
        rng = ScriptedRng([0.0, 0.5, 0.0, 0.0])
        item = eq.generate_item(
            "weapon", "common", 2, rng, catalog=catalog, skills=fixture_skills()
        )
        self.assertEqual(item["name"], "凡品武器")
        self.assertEqual(item["id"], "e000002")

    def test_invalid_type_or_quality_raises(self):
        catalog = fixture_catalog()
        with self.assertRaises(eq.EquipmentError):
            eq.generate_item("tank", "common", 1, ScriptedRng([0.0]), catalog=catalog, skills={})
        with self.assertRaises(eq.EquipmentError):
            eq.generate_item("weapon", "epic", 1, ScriptedRng([0.0]), catalog=catalog, skills={})


class GenerateItemPropertyTests(unittest.TestCase):
    """真实目录上的统计性质：总和、上下限、两位小数、保底占比、种类数权重。"""

    def setUp(self):
        self.catalog = eq.load_catalog()
        self.skills = eq.load_skills()

    def test_attribute_bounds_and_conservation(self):
        rng = random.Random(3301)
        for quality in ("common", "refined", "superior", "legendary"):
            info = next(q for q in self.catalog["qualities"] if q["id"] == quality)
            for _ in range(400):
                item = eq.generate_item("treasure", quality, 1, rng, catalog=self.catalog, skills=self.skills)
                values = item["attributes"]
                total = round(sum(values.values()), 2)
                self.assertGreaterEqual(total, info["min_total"] - 1e-9, (quality, values))
                self.assertLessEqual(total, info["max_total"] + 1e-9, (quality, values))
                for value in values.values():
                    self.assertEqual(round(value, 2), value)
                self.assertEqual(len(values), len(set(values)))
                # 六维固定顺序输出
                keys = list(values)
                self.assertEqual(keys, sorted(keys, key=eq.ATTRIBUTE_ORDER.index))
                pool = set(next(t for t in self.catalog["types"] if t["id"] == "treasure")["attribute_pool"])
                self.assertTrue(set(keys) <= pool)

    def test_min_share_floor(self):
        rng = random.Random(3302)
        for _ in range(500):
            item = eq.generate_item("treasure", "legendary", 1, rng, catalog=self.catalog, skills=self.skills)
            total = sum(item["attributes"].values())
            for value in item["attributes"].values():
                self.assertGreaterEqual(value, total * 0.1 - 0.011, (item["attributes"],))

    def test_weapon_kind_count_weights(self):
        rng = random.Random(3303)
        rounds = 5000
        counts = {k: 0 for k in range(1, 5)}
        for _ in range(rounds):
            item = eq.generate_item("weapon", "superior", 1, rng, catalog=self.catalog, skills=self.skills)
            counts[len(item["attributes"])] += 1
        for index, expected in enumerate([0.55, 0.30, 0.12, 0.03]):
            freq = counts[index + 1] / rounds
            self.assertAlmostEqual(freq, expected, delta=0.02, msg=f"{index + 1}种属性：{freq} vs {expected}")

    def test_treasure_kind_count_never_exceeds_pool(self):
        rng = random.Random(3304)
        pool_size = 6
        seen = set()
        for _ in range(3000):
            item = eq.generate_item("treasure", "superior", 1, rng, catalog=self.catalog, skills=self.skills)
            seen.add(len(item["attributes"]))
        self.assertTrue(seen <= set(range(1, pool_size + 1)), seen)
        self.assertIn(5, seen)  # 权重 0.6/0.4 的稀有 5/6 种在 3000 次里应出现
        self.assertIn(6, seen)

    def test_named_and_draft_names(self):
        rng = random.Random(3305)
        for _ in range(200):
            item = eq.generate_item("mount", "legendary", 1, rng, catalog=self.catalog, skills=self.skills)
            self.assertIn(item["name"], self.catalog["names"]["mount"]["legendary"])
            item = eq.generate_item("mount", "common", 1, rng, catalog=self.catalog, skills=self.skills)
            self.assertIn(item["name"], self.catalog["names"]["mount"]["common"])

    def test_skill_count_weights(self):
        rng = random.Random(3306)
        rounds = 4000
        for quality, expected in (
            ("superior", [0.70, 0.25, 0.05]),
            ("legendary", [0.40, 0.45, 0.15]),
        ):
            counts = {k: 0 for k in range(3)}
            for _ in range(rounds):
                item = eq.generate_item("treasure", quality, 1, rng, catalog=self.catalog, skills=self.skills)
                counts[len(item["skills"])] += 1
            for k, p in enumerate(expected):
                self.assertAlmostEqual(counts[k] / rounds, p, delta=0.03, msg=f"{quality} {k}个特技")
        # 凡品 / 精品不出特技
        for _ in range(50):
            for quality in ("common", "refined"):
                item = eq.generate_item("weapon", quality, 1, rng, catalog=self.catalog, skills=self.skills)
                self.assertEqual(item["skills"], [])

    def test_skill_pool_composition_and_uniqueness(self):
        rng = random.Random(3307)
        saw_generic = saw_exclusive = False
        for _ in range(1500):
            item = eq.generate_item("weapon", "legendary", 1, rng, catalog=self.catalog, skills=self.skills)
            self.assertEqual(len(item["skills"]), len(set(item["skills"])))
            for skill_id in item["skills"]:
                entry = self.skills[skill_id]
                self.assertEqual(entry["slot"], "weapon")
                if entry["category"] == "generic":
                    saw_generic = True
                else:
                    # 专属（含武将专属）只允许绑定本装备
                    self.assertEqual(entry["equipment"], item["name"], (skill_id, item["name"]))
                    saw_exclusive = True
        self.assertTrue(saw_generic)
        self.assertTrue(saw_exclusive)  # 丈八蛇矛等具名武器一定会抽到绑定特技

    def test_mount_items_only_draw_mount_skills(self):
        rng = random.Random(3308)
        for _ in range(800):
            item = eq.generate_item("mount", "superior", 1, rng, catalog=self.catalog, skills=self.skills)
            for skill_id in item["skills"]:
                self.assertEqual(self.skills[skill_id]["slot"], "mount")
                self.assertIn(skill_id, eq.load_skills())


# ---------------------------------------------------------------------------
# forge：首次 / 失败 / 重铸 / 珍品重锻
# ---------------------------------------------------------------------------


class ForgeFirstTests(unittest.TestCase):
    def test_scripted_first_forge(self):
        catalog = fixture_catalog()
        state = eq.empty_state()
        rng = ScriptedRng([0.90, 0.0, 0.5, 0.0, 0.0, 0.5])
        outcome = eq.forge(
            state, "weapon", rng, catalog=catalog, skills=fixture_skills(),
            now="2026-12-26T12:00:00",
        )
        self.assertEqual(outcome["kind"], "first")
        self.assertEqual(outcome["type"], "weapon")
        self.assertEqual(outcome["forge_count_before"], 0)
        self.assertEqual(outcome["forge_count_after"], 1)
        self.assertEqual(outcome["fail_chance"], 0.0)
        self.assertEqual(
            outcome["quality_probs"], {"common": 0.64, "refined": 0.25, "superior": 0.1, "legendary": 0.01}
        )
        self.assertIsNone(outcome["quality_before"])
        self.assertEqual(outcome["quality_after"], "superior")
        self.assertEqual(outcome["item_id"], "e000001")
        self.assertIsNone(outcome["removed_item_id"])
        self.assertEqual(outcome["summary"], "锻造成功：获得上品「双铁戟」")
        self.assertEqual(outcome["changes"], [])
        item = state["items"]["e000001"]
        self.assertEqual(item["attributes"], {"attack": 10.5})
        self.assertEqual(item["forge_count"], 1)
        self.assertEqual(state["seq"], 1)
        self.assertEqual(state["forge_slots"]["weapon"], "e000001")
        self.assertEqual(
            state["last_forge"],
            {"type": "weapon", "kind": "first", "summary": "锻造成功：获得上品「双铁戟」", "at": "2026-12-26T12:00:00"},
        )

    def test_seq_increments_across_slots(self):
        catalog = eq.load_catalog()
        skills = eq.load_skills()
        rng = random.Random(3401)
        state = eq.empty_state()
        first = eq.forge(state, "weapon", rng, catalog=catalog, skills=skills)
        second = eq.forge(state, "armor", rng, catalog=catalog, skills=skills)
        self.assertEqual(first["item_id"], "e000001")
        self.assertEqual(second["item_id"], "e000002")
        self.assertEqual(state["seq"], 2)

    def test_invalid_type_raises(self):
        with self.assertRaises(eq.EquipmentError):
            eq.forge(eq.empty_state(), "tank", ScriptedRng([0.0]), catalog=fixture_catalog(), skills={})


class ForgeFailTests(unittest.TestCase):
    def test_fail_chance_escalation_and_removal(self):
        catalog = eq.load_catalog()
        skills = eq.load_skills()
        # forge_count=1 → 失败率 0.01：脚本 0.005 命中失败
        item = refined_weapon(forge_count=1)
        state = state_with(item)
        outcome = eq.forge(state, "weapon", ScriptedRng([0.005]), catalog=catalog, skills=skills, now="t1")
        self.assertEqual(outcome["kind"], "fail")
        self.assertEqual(outcome["fail_chance"], 0.01)
        self.assertEqual(outcome["removed_item_id"], "e000001")
        self.assertIsNone(outcome["item_id"])
        self.assertIsNone(outcome["quality_after"])
        self.assertEqual(outcome["summary"], "锻造失败，「精铁剑」已损毁")
        self.assertNotIn("e000001", state["items"])
        self.assertIsNone(state["forge_slots"]["weapon"])
        self.assertEqual(state["last_forge"]["kind"], "fail")
        # forge_count=7 → 封顶 0.5：脚本 0.4 依旧失败
        item = refined_weapon(forge_count=7)
        state = state_with(item)
        outcome = eq.forge(state, "weapon", ScriptedRng([0.4]), catalog=catalog, skills=skills, now="t2")
        self.assertEqual(outcome["kind"], "fail")
        self.assertEqual(outcome["fail_chance"], 0.5)

    def test_success_when_roll_above_chance(self):
        catalog = eq.load_catalog()
        skills = eq.load_skills()
        # forge_count=1 → 0.01：0.6 判成功，随后按精品分布 0.5 抽回精品，重建装备
        item = refined_weapon(forge_count=1)
        state = state_with(item)
        rng = ScriptedRng([0.6, 0.5, 0.0, 0.2, 0.0, 0.0])
        outcome = eq.forge(state, "weapon", rng, catalog=catalog, skills=skills, now="t3")
        self.assertEqual(outcome["kind"], "regen")
        self.assertEqual(outcome["fail_chance"], 0.01)
        self.assertEqual(outcome["quality_before"], "refined")
        self.assertEqual(outcome["quality_after"], "refined")
        self.assertEqual(outcome["item_id"], "e000001")
        self.assertIsNone(outcome["removed_item_id"])
        replaced = state["items"]["e000001"]
        self.assertEqual(replaced["forge_count"], 2)
        self.assertEqual(replaced["holder"], "liu_bei")
        self.assertEqual(replaced["quality"], "refined")


class ForgeRegenTests(unittest.TestCase):
    def test_regen_keeps_id_and_holder(self):
        catalog = eq.load_catalog()
        skills = eq.load_skills()
        item = refined_weapon(forge_count=3)
        state = state_with(item)
        # 失败判定 0.5 → 成功；品质 0.99 → 珍品；名字 0.0；总和 0.5；1 种属性；无特技
        rng = ScriptedRng([0.5, 0.99, 0.0, 0.5, 0.0, 0.0, 0.0])
        outcome = eq.forge(state, "weapon", rng, catalog=catalog, skills=skills, now="t4")
        self.assertEqual(outcome["kind"], "regen")
        self.assertEqual(outcome["quality_after"], "legendary")
        replaced = state["items"]["e000001"]
        self.assertEqual(replaced["quality"], "legendary")
        self.assertEqual(replaced["holder"], "liu_bei")
        self.assertEqual(replaced["forge_count"], 4)
        # 珍品属性总和回到 10–20
        total = round(sum(replaced["attributes"].values()), 2)
        self.assertGreaterEqual(total, 10.0)
        self.assertLessEqual(total, 20.0)

    def test_quality_probs_match_current_quality(self):
        catalog = eq.load_catalog()
        skills = eq.load_skills()
        item = refined_weapon(forge_count=1)
        state = state_with(item)
        rng = ScriptedRng([0.6, 0.5, 0.0, 0.2, 0.0, 0.0])
        outcome = eq.forge(state, "weapon", rng, catalog=catalog, skills=skills, now="t5")
        dist = eq.quality_distribution("refined")
        for quality, prob in outcome["quality_probs"].items():
            self.assertAlmostEqual(prob, dist[quality], places=9)


class LegendaryRerollTests(unittest.TestCase):
    def setUp(self):
        self.catalog = fixture_catalog()
        self.skills = fixture_skills()

    def reroll(self, item, values):
        state = state_with(item)
        outcome = eq.forge(
            state, "weapon", ScriptedRng(values), catalog=self.catalog, skills=self.skills, now="tr"
        )
        return state, outcome, state["items"][item["id"]]

    def test_up_eighteen_percent(self):
        # 0.5 → 成功判定；0.05 → 提升档（20/30/50），0.4 → 幅度 0.18；0.5 → 特技不变
        state, outcome, item = self.reroll(legendary_weapon(), [0.5, 0.05, 0.4, 0.5])
        self.assertEqual(outcome["kind"], "legendary_reroll")
        self.assertEqual(outcome["forge_count_before"], 1)
        self.assertEqual(outcome["forge_count_after"], 2)
        self.assertEqual(outcome["changes"], ["属性总和提升 18%"])
        self.assertEqual(outcome["summary"], "珍品重锻：属性总和提升 18%")
        self.assertEqual(item["attributes"], {"attack": 14.16, "defense": 3.54})
        self.assertAlmostEqual(round(sum(item["attributes"].values()), 2), 17.7, places=9)
        self.assertEqual(item["name"], "丈八蛇矛")
        self.assertEqual(item["quality"], "legendary")
        self.assertEqual(item["holder"], "zhang_bao")
        self.assertEqual(item["skills"], ["eq_hu_zhi"])

    def test_flat_then_lose_skill(self):
        # 0.25 → 持平档，0.5 → 幅度 0；0.05 → 特技失去（10%）
        state, outcome, item = self.reroll(legendary_weapon(), [0.5, 0.25, 0.5, 0.05])
        self.assertEqual(outcome["changes"], ["特技「虎峙」失去"])
        self.assertEqual(outcome["summary"], "珍品重锻：特技「虎峙」失去")
        self.assertEqual(item["skills"], [])

    def test_down_clamped_to_lower_bound(self):
        # 总和 12，下降 25% → 9 → 钳到 10，实际下降 16.7%；0.5 → 特技不变
        state, outcome, item = self.reroll(
            legendary_weapon(attack=9.0, defense=3.0), [0.5, 0.9, 0.25, 0.5]
        )
        total = round(sum(item["attributes"].values()), 2)
        self.assertEqual(total, 10.0)
        self.assertEqual(outcome["changes"], ["属性总和下降 16.7%"])
        self.assertEqual(outcome["summary"], "珍品重锻：属性总和下降 16.7%")

    def test_down_at_bound_is_flat(self):
        # 总和已在下限 10：下降 25% → 7.5 → 钳回 10，实际持平；0.5 → 特技不变
        state, outcome, item = self.reroll(
            legendary_weapon(attack=7.5, defense=2.5), [0.5, 0.9, 0.25, 0.5]
        )
        total = round(sum(item["attributes"].values()), 2)
        self.assertEqual(total, 10.0)
        self.assertEqual(outcome["changes"], [])
        self.assertEqual(outcome["summary"], "珍品重锻：属性与特技无变化")

    def test_up_clamped_to_upper_bound(self):
        # 总和 19，提升 20% → 22.8 → 钳到 20，实际提升 5.26%
        state, outcome, item = self.reroll(
            legendary_weapon(attack=12.35, defense=6.65), [0.5, 0.05, 0.5, 0.5]
        )
        total = round(sum(item["attributes"].values()), 2)
        self.assertEqual(total, 20.0)
        self.assertEqual(outcome["changes"], ["属性总和提升 5.3%"])
        # 同比例缩放：12.35 * 20 / 19 = 13.0（误差记最大项后仍守恒）
        self.assertAlmostEqual(item["attributes"]["attack"], 13.0, places=9)
        self.assertAlmostEqual(item["attributes"]["defense"], 7.0, places=9)

    def test_same_tier_replacement_excludes_existing(self):
        # 0.9 → 换同评级；候选 = 同部位 T2 且不在现有特技里 → [蛮力, 凝神]，0.75 选中凝神
        state, outcome, item = self.reroll(legendary_weapon(), [0.5, 0.25, 0.5, 0.9, 0.75])
        self.assertEqual(outcome["changes"], ["特技「虎峙」换为「凝神」"])
        self.assertEqual(item["skills"], ["eq_ning_shen"])

    def test_upgrade_to_higher_tier(self):
        # 蛮力 T2 → 高一级 T1 只有妖气；0.97 → 升档分支
        state, outcome, item = self.reroll(
            legendary_weapon(skills=("eq_man_li",)), [0.5, 0.25, 0.5, 0.97, 0.0]
        )
        self.assertEqual(outcome["changes"], ["特技「蛮力」换为「妖气」"])
        self.assertEqual(item["skills"], ["eq_yao_qi"])

    def test_t0_falls_back_to_gain_when_below_two(self):
        # 奸雄 T0（倚天剑绑定，不在丈八蛇矛池）→ 无法升档 → 保留并新增
        state, outcome, item = self.reroll(
            legendary_weapon(skills=("eq_jian_xiong",)), [0.5, 0.25, 0.5, 0.97, 0.0, 0.0]
        )
        self.assertEqual(outcome["changes"], ["特技「虎峙」新增"])
        self.assertEqual(item["skills"], ["eq_jian_xiong", "eq_hu_zhi"])

    def test_no_gain_when_two_skills_already(self):
        # 两件特技都走升档分支但没有可取的 → 保持不变，不新增
        state, outcome, item = self.reroll(
            legendary_weapon(skills=("eq_yao_qi", "eq_man_li")), [0.5, 0.25, 0.5, 0.97, 0.97]
        )
        self.assertEqual(outcome["changes"], [])
        self.assertEqual(outcome["summary"], "珍品重锻：属性与特技无变化")
        self.assertEqual(item["skills"], ["eq_yao_qi", "eq_man_li"])

    def test_loss_then_gain_keeps_total_under_two(self):
        # 妖气失去后，蛮力走升档无可取 → 保留蛮力并新增一条（合计 2）
        state, outcome, item = self.reroll(
            legendary_weapon(skills=("eq_yao_qi", "eq_man_li")),
            [0.5, 0.25, 0.5, 0.05, 0.97, 0.0, 0.0],
        )
        self.assertEqual(item["skills"], ["eq_man_li", "eq_hu_zhi"])
        self.assertEqual(outcome["changes"], ["特技「妖气」失去", "特技「虎峙」新增"])
        self.assertEqual(outcome["summary"], "珍品重锻：特技「妖气」失去；特技「虎峙」新增")

    def test_attribute_and_skill_changes_join_with_semicolon(self):
        state, outcome, item = self.reroll(legendary_weapon(), [0.5, 0.05, 0.4, 0.9, 0.75])
        self.assertEqual(
            outcome["changes"], ["属性总和提升 18%", "特技「虎峙」换为「凝神」"]
        )
        self.assertEqual(
            outcome["summary"], "珍品重锻：属性总和提升 18%；特技「虎峙」换为「凝神」"
        )


# ---------------------------------------------------------------------------
# 属性 / 特技汇总
# ---------------------------------------------------------------------------


class AttributeBonusTests(unittest.TestCase):
    def setUp(self):
        self.skills = eq.load_skills()

    def test_static_attribute_skills_are_summed(self):
        items = [
            {"attributes": {"attack": 2.5, "speed": 1.25}, "skills": ["eq_man_li", "eq_chi_ji"]},
            {"attributes": {"attack": 0.75}, "skills": []},
        ]
        bonuses = eq.items_attribute_bonuses(items, skills=self.skills)
        self.assertEqual(bonuses["attack"], 11.25)  # 2.5 + 0.75 + 蛮力 8
        self.assertEqual(bonuses["speed"], 1.25)  # 疾驰是引擎特技，不计入属性
        self.assertEqual(
            [bonuses[key] for key in ("defense", "intelligence", "politics", "charisma")],
            [0.0, 0.0, 0.0, 0.0],
        )

    def test_unimplemented_attribute_bonus_ignored(self):
        skills = {
            "eq_fake": fixture_skill(
                "eq_fake", "假技", effect={"kind": "attribute", "bonus": {"attack": 99}}, implemented=False
            )
        }
        bonuses = eq.items_attribute_bonuses(
            [{"attributes": {}, "skills": ["eq_fake"]}], skills=skills
        )
        self.assertEqual(bonuses["attack"], 0.0)

    def test_empty_items_give_six_zeros(self):
        bonuses = eq.items_attribute_bonuses([])
        self.assertEqual(bonuses, {key: 0.0 for key in eq.ATTRIBUTE_ORDER})

    def test_default_skills_loaded_from_data(self):
        bonuses = eq.items_attribute_bonuses(
            [{"attributes": {}, "skills": ["eq_xue_shi", "eq_xing_yun"]}]
        )
        self.assertEqual(bonuses["politics"], 8.0)
        self.assertEqual(bonuses["charisma"], 8.0)

    def test_item_skill_ids_engine_only(self):
        # v5.34 起雄烈（张飞武将专属）已实装进引擎：引擎定义的疾驰与雄烈
        # （持有者匹配）都收集。v5.35 第二波翻转后蛮力 kind 也变 "skill"
        # （batch6 有引擎定义，装备阶段走状态施加），因此同样收集。
        item = {"attributes": {}, "skills": ["eq_man_li", "eq_chi_ji", "eq_xiong_lie"]}
        self.assertEqual(
            eq.item_skill_ids(item, holder_name="张飞", skills=self.skills),
            ["eq_man_li", "eq_chi_ji", "eq_xiong_lie"],
        )

    def test_general_exclusive_filter(self):
        # 真实数据里没有已实装的武将专属特技，用内存夹具验证过滤规则
        skills = {
            "eq_hu_zhi": fixture_skill(
                "eq_hu_zhi", "虎峙", category="general_exclusive", equipment="丈八蛇矛",
                generals=["张苞"], effect={"kind": "skill"}, implemented=True,
            ),
            "eq_chi_ji": fixture_skill(
                "eq_chi_ji", "疾驰", slot="mount", category="equipment_exclusive",
                equipment="赤兔", effect={"kind": "skill"}, implemented=True,
            ),
        }
        item = {"attributes": {}, "skills": ["eq_hu_zhi", "eq_chi_ji"]}
        self.assertEqual(eq.item_skill_ids(item, holder_name="张苞", skills=skills), ["eq_hu_zhi", "eq_chi_ji"])
        self.assertEqual(eq.item_skill_ids(item, holder_name="关羽", skills=skills), ["eq_chi_ji"])
        self.assertEqual(eq.item_skill_ids(item, holder_name=None, skills=skills), ["eq_chi_ji"])
        # 真实数据：疾驰无专属武将限制，任何持有者都可生效
        real = eq.load_skills()
        self.assertEqual(
            eq.item_skill_ids({"skills": ["eq_chi_ji"]}, holder_name="吕布", skills=real),
            ["eq_chi_ji"],
        )


# ---------------------------------------------------------------------------
# normalize_state / empty_state
# ---------------------------------------------------------------------------


class NormalizeStateTests(unittest.TestCase):
    def test_garbage_becomes_empty(self):
        empty = eq.empty_state()
        self.assertEqual(empty["seq"], 0)
        self.assertEqual(empty["items"], {})
        self.assertEqual(empty["forge_slots"], {"weapon": None, "armor": None, "mount": None, "treasure": None})
        self.assertIsNone(empty["last_forge"])
        for raw in (None, [], "x", 42, {}):
            self.assertEqual(eq.normalize_state(raw), empty)

    def test_dirty_entries_dropped_and_unknown_fields_removed(self):
        raw = {
            "schema_version": 99,
            "unknown_top": True,
            "seq": -3,
            "items": {
                "e000001": {
                    "id": "e000001",
                    "name": "丈八蛇矛",
                    "type": "weapon",
                    "quality": "legendary",
                    "attributes": {"attack": 11.27, "luck": 5, "speed": "x"},
                    "skills": ["eq_xiong_lie", 3, None],
                    "forge_count": 2,
                    "holder": 123,
                    "created_at": "2026-12-26T12:00:00",
                    "junk": True,
                },
                "e000002": {"type": "tank", "quality": "refined"},
                "e000003": {"type": "armor", "quality": "epic"},
                "e000004": "junk",
            },
            "forge_slots": {"weapon": "e000001", "armor": "missing", "mount": 7, "extra": "e000001"},
            "last_forge": {"type": "weapon", "kind": "warp", "summary": "s", "at": "t"},
        }
        state = eq.normalize_state(raw)
        self.assertEqual(set(state["items"]), {"e000001"})
        item = state["items"]["e000001"]
        self.assertEqual(item["attributes"], {"attack": 11.27})
        self.assertEqual(item["skills"], ["eq_xiong_lie"])
        self.assertIsNone(item["holder"])
        self.assertEqual(item["forge_count"], 2)
        self.assertEqual(state["seq"], 1)  # 非法 seq 丢弃，再被 e000001 抬到 1
        self.assertEqual(
            state["forge_slots"], {"weapon": "e000001", "armor": None, "mount": None, "treasure": None}
        )
        self.assertIsNone(state["last_forge"])  # kind 非法 → 置空

    def test_valid_roundtrip(self):
        state = eq.empty_state()
        catalog = eq.load_catalog()
        skills = eq.load_skills()
        eq.forge(state, "mount", random.Random(99), catalog=catalog, skills=skills, now="2026-12-26T09:00:00")
        rebuilt = eq.normalize_state(json.loads(json.dumps(state)))
        self.assertEqual(rebuilt, state)


# ---------------------------------------------------------------------------
# 数据文件自检
# ---------------------------------------------------------------------------

SOURCE_MAP = {"锻": "锻造", "驯": "驯马", "寻": "寻访", "货": "货布商店", "限": "限定封赏", "霸": "霸业限定封赏"}

# 附录 2（飞书评级表）81 条：名称、专属装备原文、评级、来源缩写。
APPENDIX2_ROWS = [
    ("无双", "月牙戟", "T0", "锻"),
    ("无双", "方天画戟", "T1", "锻+限"),
    ("弓神", "养由基弓", "T2", "锻+限"),
    ("神算", "白羽扇", "T2", "锻+货"),
    ("虎峙", "丈八蛇矛", "T2", "锻+限"),
    ("龙骧", "青龙偃月刀", "T3", "锻+限"),
    ("雄烈", "丈八蛇矛", "T1", "锻+货"),
    ("武圣", "青龙偃月刀", "T1", "锻+限"),
    ("天公", "九节杖", "T1", "锻+限"),
    ("连营", "雕金剑", "T3", "锻"),
    ("神医", "银尖刀", "T3", "锻"),
    ("乐奏", "颂瑟", "T2", "锻+货"),
    ("神威", "湛金枪", "T3", "锻+货+霸"),
    ("天命", "思召刀", "T2", "锻+霸"),
    ("号令", "思召刀", "T1", "锻+霸"),
    ("奇袭", "雕弓长箭", "T3", "锻+霸"),
    ("雄才", "古锭刀", "T2", "锻+限"),
    ("胆略", "青釭剑", "T2", "锻+货"),
    ("奸雄", "倚天剑", "T0", "锻"),
    ("昭烈", "雌雄双股剑", "T2", "锻+限"),
    ("凝神", "通用", "T2", "锻+限"),
    ("妖气", "通用", "T1", "锻"),
    ("回响", "七星宝刀", "T2", "锻+货"),
    ("蛮力", "通用", "T2", "锻"),
    ("石肤", "通用", "T2", "锻"),
    ("幽影", "通用", "T2", "锻"),
    ("平衡", "通用", "T3", "锻+限"),
    ("符咒", "通用", "T1", "锻"),
    ("贤明", "斩蛇剑", "T2", "寻"),
    ("擐甲", "鎏金盔", "T1", "锻+货"),
    ("活力", "吞天麒麟甲", "T1", "锻+货"),
    ("逆鳞", "亮金龙鳞甲", "T2", "锻+限"),
    ("荣光", "凤翅黄金甲", "T3", "锻+货"),
    ("周旋", "紫金狻猊甲", "T2", "锻+霸"),
    ("援助", "八宝夜明铠", "T0", "锻+霸"),
    ("佳人", "锦貂裘", "T2", "锻+限"),
    ("奇算", "蚕丛锦衣", "T2", "锻+霸"),
    ("华服", "文绣披", "T1", "锻+货"),
    ("雍雅", "深衣", "T1", "货"),
    ("精锐", "玄甲", "T1", "锻+货"),
    ("乔装", "行商白衣", "T1", "锻+货"),
    ("灼裂", "玄铁连环甲", "T1", "锻+货"),
    ("灵动", "金丝软甲", "T0", "锻+限"),
    ("沉重", "通用", "T1", "锻"),
    ("刚毅", "通用", "T3", "锻"),
    ("祝福", "通用", "T3", "锻"),
    ("荆棘", "通用", "T2", "锻+货+限"),
    ("精神", "通用", "T2", "锻+霸"),
    ("忍让", "通用", "T3", "锻"),
    ("躲闪", "通用", "T3", "锻+限"),
    ("长虑", "巾帼女衣", "T1", "货"),
    ("赳螑", "乌云踏雪", "T1", "驯+霸"),
    ("雄姿", "通用", "T2", "驯+货"),
    ("倔强", "通用", "T2", "驯+货"),
    ("护主", "的卢", "T1", "驯+限"),
    ("扶危", "白鹄", "T1", "驯+霸"),
    ("嘶风", "通用", "T2", "驯+货"),
    ("突进", "绝影", "T1", "驯"),
    ("出奇", "爪黄飞电", "T0", "驯+霸"),
    ("疾驰", "赤兔", "T1", "驯+限"),
    ("踩踏", "通用", "T1", "驯+霸"),
    ("忠诚", "通用", "T3", "驯"),
    ("迅疾", "通用", "T2", "驯+货"),
    ("冲阵", "通用", "T2", "驯"),
    ("天机", "四轮车", "T0", "货"),
    ("谋攻", "孙子兵法", "T1", "寻+货"),
    ("反间", "孟德新书", "T1", "寻+货"),
    ("长健", "青囊书", "T0", "寻+货"),
    ("行雨", "太平清领道", "T2", "霸"),
    ("济世", "青囊书", "T2", "霸"),
    ("奇门", "遁甲天书", "T1", "霸"),
    ("道纲", "太平要术", "T2", "霸"),
    ("王道", "和氏璧", "T0", "寻"),
    ("望族", "袁氏家谱", "T3", "寻+霸"),
    ("风声", "铃毦", "T1", "寻"),
    ("机巧", "机关兽", "T3", "寻+霸"),
    ("枭姬", "无", "T2", "寻+霸"),
    ("刚体", "通用", "T2", "寻+霸"),
    ("好学", "通用", "T2", "寻+限"),
    ("机谋", "通用", "T2", "霸"),
    ("祈祷", "通用", "T3", "寻+货"),
]

EXPECTED_ATTRIBUTE_SKILLS = {
    "eq_man_li": {"attack": 8},
    "eq_shi_fu": {"defense": 8},
    "eq_you_ying": {"speed": 8},
    "eq_fu_zhou": {"intelligence": 8},
    "eq_ping_heng": {"attack": 3, "defense": 3, "intelligence": 3, "speed": 3},
    "eq_chen_zhong": {"defense": 15, "speed": -5},
    "eq_xun_ji": {"speed": 8},
    "eq_xiong_zi": {"intelligence": 8},
    "eq_jue_jiang": {"defense": 8},
    "eq_si_feng": {"attack": 8},
    "eq_li_zhua": {"attack": 5},
    "eq_wu_wei": {"defense": 5},
    "eq_qing_ying": {"speed": 5},
    "eq_ming_lang": {"intelligence": 5},
    "eq_xue_shi": {"politics": 8},
    "eq_xing_yun": {"charisma": 8},
}

# v5.34 起引擎定义分五个文件（equipment_skill_defs.json + batch2..5），直接从数据
# 目录取并集，后续批次追加定义文件时本集合自动跟随（当前 61 个 id）。
EXPECTED_ENGINE_SKILLS = {
    skill_id
    for path in sorted(eq.DATA_DIR.glob("equipment_skill_defs*.json"))
    for skill_id in json.loads(path.read_text(encoding="utf-8"))
}

EXPECTED_PROVISIONAL_IDS = {
    # 飞书未收录的 15 个专属（含计划漏列、附录 2 也没有的千钧）
    "eq_wu_ju", "eq_jing_hong", "eq_pi_feng", "eq_qian_jun", "eq_ying_bian",
    "eq_po_shi", "eq_xuan_miao", "eq_xing_shi", "eq_ming_lue", "eq_feng_xiao",
    "eq_zhi_jun", "eq_chen_shi", "eq_chuo_li", "eq_han_zhan", "eq_yu_ce",
    "eq_ao_bing",
    # 飞书未收录的 11 个通用
    "eq_li_zhua", "eq_wu_wei", "eq_qing_ying", "eq_ming_lang", "eq_xue_shi",
    "eq_xing_yun", "eq_bao_zao", "eq_xiu_shen", "eq_hui_yuan", "eq_shou_xin",
    "eq_ji_zhi",
    # 标「未评估」的贤明
    "eq_xian_ming",
}

# v5.34 补全进目录的 30 件具名装备：名字 →（类型，品质，绑定的专属特技 id）。
NEW_NAMED_PIECES = {
    "白羽扇": ("weapon", "legendary", ("eq_shen_suan",)),
    "九节杖": ("weapon", "legendary", ("eq_tian_gong",)),
    "颂瑟": ("weapon", "legendary", ("eq_le_zou",)),
    "月牙戟": ("weapon", "legendary", ("eq_wu_ju",)),
    "湛金枪": ("weapon", "legendary", ("eq_shen_wei",)),
    "绿沉枪": ("weapon", "legendary", ("eq_xing_shi",)),
    "黑羽扇": ("weapon", "legendary", ("eq_ming_lue",)),
    "射日弓": ("weapon", "legendary", ("eq_jing_hong",)),
    "思召刀": ("weapon", "legendary", ("eq_tian_ming", "eq_hao_ling")),
    "斩蛇剑": ("weapon", "legendary", ("eq_xian_ming",)),
    "雕金剑": ("weapon", "superior", ("eq_lian_ying",)),
    "雕弓长箭": ("weapon", "superior", ("eq_qi_xi",)),
    "银尖刀": ("weapon", "superior", ("eq_shen_yi",)),
    "斩马刀": ("weapon", "superior", ("eq_pi_feng", "eq_feng_xiao")),
    "角端弓": ("weapon", "superior", ("eq_han_zhan",)),
    "鎏金盔": ("armor", "legendary", ("eq_huan_jia",)),
    "玄甲": ("armor", "legendary", ("eq_jing_rui",)),
    "深衣": ("armor", "legendary", ("eq_yong_ya",)),
    "蚕丛锦衣": ("armor", "legendary", ("eq_qi_suan",)),
    "织锦战袍": ("armor", "legendary", ("eq_ao_bing",)),
    "锦貂裘": ("armor", "superior", ("eq_jia_ren",)),
    "文绣披": ("armor", "superior", ("eq_hua_fu",)),
    "行商白衣": ("armor", "superior", ("eq_qiao_zhuang",)),
    "巾帼女衣": ("armor", "superior", ("eq_chang_lu",)),
    "青懒衣": ("armor", "superior", ("eq_xuan_miao",)),
    "香雪簪": ("treasure", "legendary", ("eq_xiao_ji",)),
    "袁氏家谱": ("treasure", "superior", ("eq_wang_zu",)),
    "机关兽": ("treasure", "superior", ("eq_ji_qiao",)),
    "铃毦": ("treasure", "superior", ("eq_feng_sheng",)),
    "吴起兵法": ("treasure", "superior", ("eq_ying_bian",)),
}


class CatalogDataTests(unittest.TestCase):
    def setUp(self):
        self.catalog = eq.load_catalog()

    def test_json_loadable(self):
        path = eq.DATA_DIR / "equipment_catalog.json"
        with path.open(encoding="utf-8") as fh:
            self.assertIsInstance(json.load(fh), dict)

    def test_types_and_attribute_pools(self):
        expected = {
            "weapon": (["attack", "defense", "intelligence", "politics"], "武器", "武"),
            "armor": (["defense", "intelligence", "speed", "politics", "charisma"], "防具", "防"),
            "mount": (["attack", "defense", "speed", "charisma"], "坐骑", "骑"),
            "treasure": (
                ["attack", "defense", "intelligence", "speed", "politics", "charisma"],
                "宝物",
                "宝",
            ),
        }
        self.assertEqual([t["id"] for t in self.catalog["types"]], list(expected))
        for type_info in self.catalog["types"]:
            pool, label, glyph = expected[type_info["id"]]
            self.assertEqual(type_info["attribute_pool"], pool)
            self.assertEqual(type_info["label"], label)
            self.assertEqual(type_info["glyph"], glyph)

    def test_qualities_match_contract(self):
        expected = [
            ("common", "凡品", 0, 2.5, 5, "#b9c0c8", 0.64),
            ("refined", "精品", 1, 4, 8, "#5aa7e6", 0.25),
            ("superior", "上品", 2, 7, 14, "#b07cf0", 0.1),
            ("legendary", "珍品", 3, 10, 20, "#e8a13a", 0.01),
        ]
        self.assertEqual([q["id"] for q in self.catalog["qualities"]], [row[0] for row in expected])
        for quality, row in zip(self.catalog["qualities"], expected):
            self.assertEqual(
                [quality["label"], quality["rank"], quality["min_total"], quality["max_total"], quality["color"], quality["base_prob"]],
                list(row[1:]),
            )

    def test_forge_params_match_contract(self):
        self.assertEqual(
            self.catalog["forge"],
            {
                "fail_base": 0.01,
                "fail_cap": 0.5,
                "kind_weights": {
                    "weapon": [55, 30, 12, 3],
                    "armor": [55, 30, 12, 3],
                    "mount": [55, 30, 12, 3],
                    "treasure": [55, 30, 12, 2, 0.6, 0.4],
                },
                "min_share": 0.1,
                "decimals": 2,
                "skill_count_weights": {"superior": [70, 25, 5], "legendary": [40, 45, 15]},
                "exclusive_weight": 0.25,
                "legendary_change": {"up": [0.1, 0.3], "flat": [-0.1, 0.1], "down": [-0.3, -0.1], "weights": [20, 30, 50]},
                "legendary_skill_change": {"lose": 10, "keep": 70, "same_tier": 15, "upgrade_or_gain": 5},
            },
        )

    def test_named_equipment_113_pieces(self):
        # v5.34 补全 30 件（武器 15 / 防具 10 / 宝物 5，坐骑不变）
        expected_superior = {"weapon": 13, "armor": 11, "mount": 5, "treasure": 21}
        expected_legendary = {"weapon": 19, "armor": 13, "mount": 13, "treasure": 18}
        named = []
        for type_id, names in self.catalog["names"].items():
            self.assertEqual(len(names["superior"]), expected_superior[type_id], type_id)
            self.assertEqual(len(names["legendary"]), expected_legendary[type_id], type_id)
            named.extend(names["superior"])
            named.extend(names["legendary"])
        self.assertEqual(len(named), 113)
        self.assertEqual(len(set(named)), 113)
        counts = {
            "weapon": expected_superior["weapon"] + expected_legendary["weapon"],
            "armor": expected_superior["armor"] + expected_legendary["armor"],
            "mount": expected_superior["mount"] + expected_legendary["mount"],
            "treasure": expected_superior["treasure"] + expected_legendary["treasure"],
        }
        self.assertEqual(counts, {"weapon": 32, "armor": 24, "mount": 18, "treasure": 39})

    def test_draft_names_four_each(self):
        for type_id, names in self.catalog["names"].items():
            self.assertEqual(len(names["common"]), 4, type_id)
            self.assertEqual(len(names["refined"]), 4, type_id)
            self.assertTrue(all(isinstance(n, str) and n for group in names.values() for n in group))
        self.assertEqual(self.catalog["draft_note"], "凡品 / 精品通用装备名为草稿，待用户修订")

    def test_new_piece_names_appear_exactly_once(self):
        # v5.34 的 30 件新装备名在上品 / 珍品名单里各恰好出现一次，不与既有名重复
        all_named = [
            name
            for names in self.catalog["names"].values()
            for quality in ("superior", "legendary")
            for name in names[quality]
        ]
        self.assertEqual(len(NEW_NAMED_PIECES), 30)
        for name in NEW_NAMED_PIECES:
            self.assertEqual(all_named.count(name), 1, name)


class SkillDataTests(unittest.TestCase):
    def setUp(self):
        self.catalog = eq.load_catalog()
        self.skills = eq.load_skills()
        self.entries = list(self.skills.values())

    def test_json_loadable_and_107_entries(self):
        path = eq.DATA_DIR / "equipment_skills.json"
        with path.open(encoding="utf-8") as fh:
            raw = json.load(fh)
        self.assertIsInstance(raw, list)
        self.assertEqual(len(raw), 107)
        self.assertEqual(len(self.entries), 107)

    def test_ids_unique_and_pinyin_style(self):
        ids = [entry["id"] for entry in self.entries]
        self.assertEqual(len(set(ids)), 107)
        for skill_id in ids:
            self.assertRegex(skill_id, r"^eq_[a-z0-9_]+$")

    def test_no_troop_affinity_entries(self):
        names = {entry["name"] for entry in self.entries}
        self.assertFalse(names & {"骑兵", "弓兵", "枪兵", "盾兵"})

    def test_field_domains(self):
        for entry in self.entries:
            self.assertIn(entry["slot"], eq.TYPE_IDS, entry["id"])
            self.assertIn(entry["tier"], eq.TIER_ORDER, entry["id"])
            self.assertIn(entry["category"], eq.CATEGORY_IDS, entry["id"])
            self.assertIn(entry["effect"]["kind"], ("attribute", "skill", "none"), entry["id"])
            self.assertIsInstance(entry["provisional_tier"], bool)
            self.assertIsInstance(entry["implemented"], bool)
            self.assertEqual(entry["implemented"], entry["effect"]["kind"] != "none", entry["id"])
            self.assertTrue(entry["description"].strip(), entry["id"])

    def test_category_shapes(self):
        for entry in self.entries:
            if entry["category"] == "generic":
                self.assertEqual(entry["equipment"], "", entry["id"])
                self.assertEqual(entry["generals"], [], entry["id"])
            else:
                self.assertTrue(entry["equipment"], entry["id"])
                if entry["category"] == "equipment_exclusive":
                    self.assertEqual(entry["generals"], [], entry["id"])
                else:
                    self.assertTrue(entry["generals"], entry["id"])

    def test_generals_split_by_pause(self):
        self.assertEqual(self.skills["eq_xiong_cai"]["generals"], ["孙坚", "孙策", "孙权"])
        self.assertEqual(self.skills["eq_po_shi"]["generals"], ["关羽", "吕布"])
        self.assertEqual(self.skills["eq_hao_ling"]["generals"], ["SP袁绍"])
        self.assertEqual(self.skills["eq_wu_sheng"]["generals"], ["关羽"])

    def test_implemented_106(self):
        # v5.35 第二波：45 条翻转（29 条引擎特技 + 16 条静态属性特技），
        # 已实装 77 → 106/107，只剩「好学」（战斗外机制）。
        implemented = {entry["id"] for entry in self.entries if entry["implemented"]}
        self.assertEqual(implemented, set(EXPECTED_ATTRIBUTE_SKILLS) | EXPECTED_ENGINE_SKILLS)
        self.assertEqual(len(implemented), 106)
        unimplemented = [
            entry["name"] for entry in self.entries if not entry["implemented"]
        ]
        self.assertEqual(unimplemented, ["好学"])

    def test_attribute_bonuses_match_research(self):
        # v5.35 翻转后静态 16 条 kind 也是 "skill"，bonus 原样保留
        # （详情页加成显示靠 bonus，items_attribute_bonuses 不再看 kind）。
        for skill_id, bonus in EXPECTED_ATTRIBUTE_SKILLS.items():
            effect = self.skills[skill_id]["effect"]
            self.assertEqual(effect, {"kind": "skill", "bonus": bonus}, skill_id)

    def test_engine_skills(self):
        for skill_id in EXPECTED_ENGINE_SKILLS:
            effect = self.skills[skill_id]["effect"]
            self.assertEqual(effect.get("kind"), "skill", skill_id)
            self.assertTrue(self.skills[skill_id]["implemented"], skill_id)

    def test_provisional_tiers(self):
        provisional = {entry["id"] for entry in self.entries if entry["provisional_tier"]}
        self.assertEqual(provisional, EXPECTED_PROVISIONAL_IDS)
        for skill_id in provisional:
            self.assertEqual(self.skills[skill_id]["tier"], "T2", skill_id)

    def test_appendix2_81_rows(self):
        self.assertEqual(len(APPENDIX2_ROWS), 81)
        matched = 0
        for name, equip, tier, source_abbr in APPENDIX2_ROWS:
            candidates = [entry for entry in self.entries if entry["name"] == name]
            if equip == "通用":
                candidates = [entry for entry in candidates if entry["category"] == "generic"]
            elif equip != "无":
                candidates = [entry for entry in candidates if entry["equipment"] == equip]
            if not candidates:
                # slgsim 中月牙戟的特技是「无惧」，附录 2 的 T0「无双(月牙戟)」无对应条目；
                # 入库的唯一「无双」必须是方天画戟 T1，防止误并。
                self.assertEqual((name, equip), ("无双", "月牙戟"))
                wushuang = self.skills["eq_wu_shuang"]
                self.assertEqual((wushuang["equipment"], wushuang["tier"]), ("方天画戟", "T1"))
                continue
            self.assertEqual(len(candidates), 1, name)
            entry = candidates[0]
            self.assertEqual(entry["tier"], tier, name)
            self.assertEqual(entry["sources"], [SOURCE_MAP[ch] for ch in source_abbr.split("+")], name)
            if name != "贤明":
                self.assertFalse(entry["provisional_tier"], name)
            matched += 1
        self.assertEqual(matched, 80)

    def test_uncollected_sources_empty(self):
        for skill_id in EXPECTED_PROVISIONAL_IDS:
            if skill_id == "eq_xian_ming":
                continue  # 贤明在附录 2 有来源「寻访」
            self.assertEqual(self.skills[skill_id]["sources"], [], skill_id)

    def test_unslotted_generics_follow_adjudication(self):
        # 附录 2 未收录的通用特技按裁决定部位
        expected_slot = {
            "eq_li_zhua": "weapon",
            "eq_wu_wei": "weapon",
            "eq_ming_lang": "weapon",
            "eq_qing_ying": "mount",
            "eq_bao_zao": "treasure",
            "eq_xiu_shen": "treasure",
            "eq_hui_yuan": "treasure",
            "eq_shou_xin": "treasure",
            "eq_ji_zhi": "treasure",
            "eq_xue_shi": "treasure",
            "eq_xing_yun": "treasure",
        }
        for skill_id, slot in expected_slot.items():
            self.assertEqual(self.skills[skill_id]["slot"], slot, skill_id)

    def test_exclusive_bindings_match_catalog_types(self):
        named_types = {}
        for type_id, names in self.catalog["names"].items():
            for quality in ("superior", "legendary"):
                for name in names[quality]:
                    named_types[name] = type_id
        # v5.34 补全 30 件目录装备后，原被跳过的绑定（斩蛇剑 / 香雪簪等 32 条）
        # 也已可锻造：全部专属 / 武将专属条目都必须落在 113 件目录里且部位一致。
        bound = [entry for entry in self.entries if entry["category"] != "generic" and entry["equipment"]]
        missing = sorted({entry["equipment"] for entry in bound if entry["equipment"] not in named_types})
        self.assertEqual(missing, [])
        for entry in bound:
            self.assertEqual(entry["slot"], named_types[entry["equipment"]], entry["id"])

    def test_new_pieces_exclusive_skills_in_pool(self):
        # v5.34 的 30 件新装备：专属特技必须进各自特技池（_skill_pool 确定性组装，
        # 无随机源；思召刀 / 斩马刀各绑 2 条，合计 32 条绑定）。
        self.assertEqual(len(NEW_NAMED_PIECES), 30)
        checked = set()
        for name, (type_id, quality, expected_ids) in NEW_NAMED_PIECES.items():
            self.assertIn(name, self.catalog["names"][type_id][quality], name)
            exclusive, _generic = eq._skill_pool(self.skills, type_id, name)
            self.assertEqual({entry["id"] for entry in exclusive}, set(expected_ids), name)
            checked.update(expected_ids)
        self.assertEqual(len(checked), 32)

    def test_descriptions_verbatim_samples(self):
        self.assertEqual(
            self.skills["eq_wu_sheng"]["description"],
            "青龙偃月刀专属，关羽装备时，自带战法发动率增加5%",
        )
        self.assertEqual(
            self.skills["eq_yao_qi"]["description"],
            "普通攻击后，使自身恢复一定兵力（回复率10%)",
        )
        self.assertEqual(
            self.skills["eq_chen_shi"]["description"],
            "铁脊蛇矛专属，自身速度降低15，会心率提升3%",
        )
        self.assertTrue(self.skills["eq_zhou_xuan"]["description"].endswith("持续2回合。"))


class SkillDefsLoaderTests(unittest.TestCase):
    def test_missing_file_returns_empty_dict(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(eq.load_skill_defs(data_dir=tmp), {})

    def test_loaders_accept_data_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 目录 / 特技是随库文件，缺失视为安装损坏直接抛错（skill_defs 才允许缺失）
            with self.assertRaises(FileNotFoundError):
                eq.load_catalog(data_dir=tmp)
            with self.assertRaises(FileNotFoundError):
                eq.load_skills(data_dir=tmp)
            self.assertEqual(eq.load_skill_defs(data_dir=tmp), {})


# ---------------------------------------------------------------------------
# 大样本分布校验（固定种子，确定性）
# ---------------------------------------------------------------------------


class ForgeDistributionTests(unittest.TestCase):
    def setUp(self):
        self.catalog = eq.load_catalog()
        self.skills = eq.load_skills()

    def test_first_forge_quality_frequencies(self):
        rng = random.Random(20261226)
        rounds = 30000
        counts = dict.fromkeys(eq.QUALITY_IDS, 0)
        for _ in range(rounds):
            state = eq.empty_state()
            outcome = eq.forge(state, "weapon", rng, catalog=self.catalog, skills=self.skills)
            counts[outcome["quality_after"]] += 1
        for quality, expected in eq.QUALITY_BASE_PROBS.items():
            freq = counts[quality] / rounds
            self.assertLess(
                abs(freq - expected) / expected, 0.10, f"{quality}: {freq} vs {expected}"
            )

    def test_regen_from_refined_frequencies(self):
        rng = random.Random(311208)
        rounds = 20000
        template = refined_weapon(forge_count=0)  # 已锻 0 次 → 本次失败率 0，必走重铸分支
        counts = dict.fromkeys(eq.QUALITY_IDS, 0)
        for _ in range(rounds):
            state = eq.empty_state()
            state["seq"] = 1
            state["items"]["e000001"] = dict(template)
            state["forge_slots"]["weapon"] = "e000001"
            outcome = eq.forge(state, "weapon", rng, catalog=self.catalog, skills=self.skills)
            counts[outcome["quality_after"]] += 1
        for quality, expected in eq.quality_distribution("refined").items():
            if expected <= 0:
                self.assertEqual(counts[quality], 0, quality)
                continue
            freq = counts[quality] / rounds
            self.assertLess(
                abs(freq - expected) / expected, 0.10, f"{quality}: {freq} vs {expected}"
            )


if __name__ == "__main__":
    unittest.main()

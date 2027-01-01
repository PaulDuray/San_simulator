# -*- coding:utf-8 -*-
"""v5.16「分支只差参数一律模板 + overrides」改写后的真实库条目。

用户规定（2026-12-19）：分支只是触发条件和部分参数不同，一律写「顶层 actions
模板 + branches + overrides」；只有动作整体不同才各带 actions。

两类用例（全部读真实 ``data/skills.json``）：
- 形态：9 条改写条目的数据形状——模板一份，分支只带 overrides（含 null 删除）；
- 行为锁定：与改写前（v5.15，commit 0946d9e）逐种子一致——固定阵容 × 固定种子
  的事件流摘要（复用 ``test_unified_parity.run_signature``）。摘要变了就是行为
  变了：先归因，确认是有意的改动再重算期望值：

      python tests/test_branch_overrides_rewrite_v516.py --print

阵容里的辅助战法（缴械 / 混乱 / 主将效果）是测试内联的探针，不依赖库内其它条目。
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (str(ROOT), str(ROOT / "tests")):
    if extra not in sys.path:
        sys.path.insert(0, extra)

from battle_arena.config import parse_skill_spec  # noqa: E402
import test_unified_parity as P  # noqa: E402

DOC = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
LIB = DOC["skill_library"]

MENG = "meng_wei_zhen_hua_xia"
QIAN = "qian_long_zhen"
JINFAN = "jin_fan_jun"
TIAN = "tian_xia_wu_shuang"
SHEN = "shen_ji_mo_ce"
QIBING = "qi_bing_jian_dao"
CHUI = "chui_xin_wan_wu"
YAN = "yan_ren_pao_xiao"
GAO = "gao_lu_lian_ying"

ROUNDS = 8
SEEDS = (1, 50, 100, 150, 200)


def _parsed(skill_id):
    return parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", LIB)


def _conditional(skill_id, match):
    """条目顶层 actions 与各触发器 actions 里唯一满足 match 的 conditional。"""
    entry = LIB[skill_id]
    holders = [entry.get("actions")]
    holders.extend(t.get("actions") for t in entry.get("triggers", []))
    found = [
        action
        for holder in holders if holder
        for action in holder
        if isinstance(action, dict) and action.get("type") == "conditional"
        and match(action)
    ]
    assert len(found) == 1, f"{skill_id}: 预期恰好 1 个目标 conditional，实际 {len(found)}"
    return found[0]


# ------------------------------------------------------------------ 形态
class ShapeTests(unittest.TestCase):
    """9 条改写条目的数据形状。"""

    def test_meng_wei_zhen_template_with_nested_overrides(self) -> None:
        cond = LIB[MENG]["actions"][0]
        self.assertEqual(len(cond["actions"]), 1, "伤害与恐惧只写一遍")
        template = cond["actions"][0]
        self.assertEqual(template["follow_up"][0]["effect_chance"], 1.0, "模板 = 第 1 次施放")
        branches = cond["branches"]
        self.assertEqual(len(branches), 5)
        self.assertNotIn("overrides", branches[0], "第 1 次施放直接走模板")
        self.assertEqual(
            [b["overrides"] for b in branches[1:4]],
            [{"1.follow_up[1]": {"effect_chance": 0.75}},
             {"1.follow_up[1]": {"effect_chance": 0.5}},
             {"1.follow_up[1]": {"effect_chance": 0.25}}],
        )
        self.assertEqual(branches[4], {"retarget": True, "overrides": {"1": {"follow_up": None}}})
        for branch in branches:
            self.assertNotIn("actions", branch, "分支不再各带完整动作")

    def test_qian_long_zhen_only_amount_differs(self) -> None:
        cond = _conditional(QIAN, lambda c: any("overrides" in b for b in c["branches"]))
        self.assertEqual([a["amount"] for a in cond["actions"] if a["type"] == "attribute"],
                         [0.15], "模板 = 15%")
        self.assertEqual([b.get("overrides") for b in cond["branches"]],
                         [{"4": {"amount": 0.05}}, None])
        for branch in cond["branches"]:
            self.assertNotIn("actions", branch)
            self.assertTrue(branch["retarget"])

    def test_jin_fan_ganning_branch_only_adds_scaling(self) -> None:
        cond = _conditional(
            JINFAN, lambda c: any(b.get("conditions", {}).get("has_state") == "rout"
                                  for b in c["branches"]))
        template = cond["actions"][0]
        self.assertEqual((template["state_id"], template["chance"]), ("rout", 0.45))
        self.assertNotIn("chance_scaling", template, "模板 = 固定 45%")
        ganning, fallback = cond["branches"][1], cond["branches"][2]
        self.assertEqual(list(ganning["overrides"]), ["1"])
        self.assertIn("chance_scaling", ganning["overrides"]["1"])
        self.assertNotIn("actions", ganning)
        self.assertEqual(fallback, {"retarget": True})
        self.assertIn("actions", cond["branches"][0], "已溃逃分支动作整体不同，保留 actions")

    def test_tian_xia_non_commander_deletes_the_buff(self) -> None:
        cond = LIB[TIAN]["actions"][0]
        self.assertEqual([a["type"] for a in cond["actions"]], ["state", "duel"])
        self.assertNotIn("overrides", cond["branches"][0], "主将走模板")
        self.assertEqual(cond["branches"][1], {"retarget": True, "overrides": {"1": None}})

    def test_shen_ji_ally_branches_share_template(self) -> None:
        cond = LIB[SHEN]["actions"][1]
        self.assertEqual([a["type"] for a in cond["actions"]], ["cleanse", "state"])
        commander, deputy, enemy, plain = cond["branches"]
        self.assertNotIn("overrides", commander)
        self.assertEqual(deputy["overrides"], {"2": None})
        self.assertNotIn("actions", commander)
        self.assertNotIn("actions", deputy)
        self.assertIn("actions", enemy, "谋略伤害动作整体不同，保留 actions")
        self.assertIn("actions", plain, "补混乱动作整体不同，保留 actions")

    def test_qi_bing_low_troops_swaps_the_state(self) -> None:
        cond = _conditional(QIBING, lambda c: any("overrides" in b for b in c["branches"]))
        template = cond["actions"][0]
        self.assertEqual((template["state_id"], template["rate"], template["skill_type"]),
                         ("arena_activation_up", 0.06, "ACTIVE"))
        self.assertEqual(
            cond["branches"][0]["overrides"],
            {"1": {"state_id": "weapon_lifesteal", "rate": 0.45, "skill_type": None}},
        )
        self.assertEqual(cond["branches"][1], {}, "兜底分支走模板")

    def test_chui_xin_eight_triggers_merged_into_two(self) -> None:
        triggers = LIB[CHUI]["triggers"]
        self.assertEqual(len(triggers), 2)
        self.assertEqual(triggers[0]["conditions"], {"min_round": 1, "round_step": 2, "max_round": 8})
        self.assertEqual(triggers[1]["conditions"], {"min_round": 2, "round_step": 2, "max_round": 8})
        self.assertEqual([t["trigger_round"] for t in triggers if "trigger_round" in t], [])
        self.assertEqual([t["chance"] for t in triggers], [0.7, 0.7])
        self.assertEqual(triggers[0]["actions"][0]["type"], "state", "奇数回合：兵刃增益 + combo")
        self.assertEqual(triggers[1]["actions"][0]["type"], "group", "偶数回合：群体治疗")
        self.assertEqual(len(triggers[0]["actions"]), 2)
        self.assertEqual(len(triggers[1]["actions"]), 1)

    def test_yan_ren_three_triggers_merged_into_one(self) -> None:
        triggers = LIB[YAN]["triggers"]
        self.assertEqual(len(triggers), 1)
        trigger = triggers[0]
        # 第 2/4/6 回合；第 6 回合要求主将——主将要求留在触发器条件里，
        # 副将第 6 回合不发动（下放到分支会多出一条「发动了」的空战报）。
        self.assertEqual(
            trigger["conditions"],
            {"min_round": 2, "round_step": 2, "max_round": 6,
             "any": [{"max_round": 4},
                     {"min_round": 6, "owner_position": "COMMANDER"}]},
        )
        cond = trigger["actions"][0]
        self.assertEqual([a["type"] for a in cond["actions"]], ["damage", "conditional"])
        self.assertEqual(cond["actions"][0]["coefficient"], 1.04)
        sixth, early = cond["branches"]
        # retarget 必须带：不带的话分支动作被强制指向遍历目标（自己），
        # 全体伤害会打到自己身上（v5.16 逐种子对照发现）。
        self.assertEqual(
            sixth,
            {"conditions": {"min_round": 6}, "retarget": True,
             "overrides": {"1": {"coefficient": 0.88}, "2": None}},
        )
        self.assertEqual(early, {"conditions": {"max_round": 4}, "retarget": True})

    def test_gao_lu_two_triggers_merged_into_one(self) -> None:
        triggers = LIB[GAO]["triggers"]
        self.assertEqual([t["event"] for t in triggers],
                         ["PRE_BATTLE_SKILL", "ACTION_START_SKILLS"])
        trigger = triggers[1]
        self.assertNotIn("conditions", trigger, "回合分支下放到发射块里")
        load, launch, launch_again, extra = trigger["actions"]
        self.assertEqual(load["conditions"], {"owner_position": "COMMANDER"})
        self.assertEqual(load["actions"][0]["state_id"], "arrow_tower")
        for block in (launch, launch_again, extra):
            group, remove = block["actions"]
            self.assertEqual(
                [a["type"] for a in group["actions"]], ["damage", "state", "state"])
            self.assertEqual(group["actions"][2]["state_id"], "disarm", "模板含首回合缴械")
            self.assertEqual(remove["state_id"], "arrow_tower")
            first, later = block["branches"]
            self.assertNotIn("overrides", first, "首回合走模板")
            self.assertEqual(first["conditions"]["max_round"], 1)
            self.assertEqual(later["overrides"], {"1.actions[3]": None})
            self.assertEqual(later["conditions"]["min_round"], 2)
        for block in (launch, launch_again):
            self.assertNotIn("chance", block["branches"][0])
            self.assertNotIn("chance", block["branches"][1])
        for branch in extra["branches"]:
            self.assertEqual(branch["chance"], 0.5)
            self.assertIn("chance_scaling", branch)
        self.assertEqual(launch, launch_again, "两个常规发射块逐字节相同")


class ParsedShapeTests(unittest.TestCase):
    """解析后的动作对象：overrides 合并结果与删除结果。"""

    def test_gao_lu_later_round_launch_has_no_disarm(self) -> None:
        launch = _parsed(GAO).triggers[1].actions[1]
        first, later = launch.branches
        self.assertIsNone(first.patched_actions, "首回合走模板")
        self.assertEqual(len(launch.template_actions[0].actions), 3)
        patched_group = later.patched_actions[0]
        self.assertEqual([type(a).__name__ for a in patched_group.actions],
                         ["DamageSpec", "StateSpec"], "第 2 回合起删掉缴械")
        self.assertEqual(len(later.patched_actions), 2, "remove_state 保留")

    def test_yan_ren_sixth_round_commander_patch(self) -> None:
        cond = _parsed(YAN).triggers[0].actions[0]
        sixth, early = cond.branches
        self.assertEqual(len(sixth.patched_actions), 1, "第 6 回合只有伤害")
        self.assertEqual(sixth.patched_actions[0].coefficient, 0.88)
        self.assertIsNone(early.patched_actions, "第 2 / 4 回合走模板")
        self.assertEqual(len(cond.template_actions), 2)

    def test_qi_bing_low_troops_state(self) -> None:
        cond = _parsed(QIBING).triggers[0].actions[0]
        patched = cond.branches[0].patched_actions[0]
        self.assertEqual((patched.state_id, patched.rate), ("weapon_lifesteal", 0.45))
        self.assertIsNone(getattr(patched, "skill_type", None))

    def test_tian_xia_non_commander_only_duels(self) -> None:
        cond = _parsed(TIAN).actions[0]
        self.assertEqual([type(a).__name__ for a in cond.branches[1].patched_actions],
                         ["DuelActionSpec"])

    def test_meng_wei_zhen_fear_chances(self) -> None:
        cond = _parsed(MENG).actions[0]
        chances = []
        for index, branch in enumerate(cond.branches):
            actions = branch.patched_actions if branch.patched_actions is not None else None
            if index == 0:
                self.assertIsNone(actions, "第 1 次施放走模板")
                actions = cond.template_actions
            follow_up = actions[0].follow_up
            if index < 4:
                self.assertEqual(len(follow_up), 1)
                chances.append(follow_up[0].effect_chance)
            else:
                self.assertEqual(follow_up, (), "兜底分支没有恐惧")
        self.assertEqual(chances, [1.0, 0.75, 0.5, 0.25])


# ------------------------------------------------------------------ 行为锁定
def _probe(skill_id, state_id, target, duration=99):
    return {
        "id": skill_id,
        "name": f"探针（测试）{skill_id}",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL",
            "chance": 1.0,
            "actions": [{"type": "state", "state_id": state_id, "target": target,
                         "duration": duration, "removable": False}],
        }],
    }


PROBES = {
    "probe_disarm": _probe("probe_disarm", "disarm", "FIXED_ALL_ENEMIES"),
    "probe_confusion": _probe("probe_confusion", "confusion", "FIXED_ALL_ENEMIES"),
    "probe_commander_effect": {
        "id": "probe_commander_effect",
        "name": "探针（测试）主将效果",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL",
            "chance": 1.0,
            "actions": [{
                "type": "conditional",
                "iterate": "SELF",
                "actions": [{"type": "state", "state_id": "arena_outgoing_up", "target": "SELF",
                             "rate": 0.01, "duration": 99, "removable": False}],
                "branches": [{"conditions": {"owner_position": "COMMANDER"}, "retarget": True}],
            }],
        }],
    },
}


def _holder_team(sid, holder_position="COMMANDER", *, holder_name=None, faction=None,
                 carried=None, attack=150, intelligence=250, troop="SPEAR"):
    rows = [("甲", "COMMANDER", 300), ("乙", "DEPUTY_1", 200), ("丙", "DEPUTY_2", 150)]
    team = []
    for index, (name, position, speed) in enumerate(rows):
        kwargs = {"attack": attack, "intelligence": intelligence, "troop_type": troop}
        if position == holder_position:
            kwargs["inherent_skill"] = sid
            if holder_name:
                name = holder_name
            if carried:
                kwargs["carried_skills"] = list(carried)
        else:
            kwargs["attack"] = 60
        if faction:
            kwargs["faction"] = faction
        team.append(P.general(name, position, speed=speed, **kwargs))
    return team


def _enemies(*, attack=200, intelligence=300, troops=9000, skill=None):
    """attack 取缺省值 200 时用各行自己的武力，否则全队统一。"""
    rows = [("敌一", "COMMANDER", 60, 200), ("敌二", "DEPUTY_1", 50, 100),
            ("敌三", "DEPUTY_2", 40, 150)]
    team = []
    for name, position, speed, atk in rows:
        kwargs = {"attack": atk if attack == 200 else attack,
                  "intelligence": intelligence, "troops": troops, "troop_type": "SPEAR"}
        if skill and position == "COMMANDER":
            kwargs["inherent_skill"] = skill
        team.append(P.general(name, position, speed=speed, **kwargs))
    return team


def lineups() -> dict:
    """条目:阵容名 → {library, teams, enemies}。"""
    out = {}

    def add(sid, label, team, foe, extra=()):
        ids = [sid, *extra]
        out[f"{sid}:{label}"] = {
            "library": {i: LIB[i] if i in LIB else PROBES[i] for i in ids},
            "teams": team,
            "enemies": foe,
        }

    # 梦·威震华夏：恐惧按「武力 + 智力低于自身」筛选——弱敌必中、强敌不中。
    add(MENG, "cmd_weak", _holder_team(MENG), _enemies(attack=50, intelligence=60))
    add(MENG, "dep_strong", _holder_team(MENG, "DEPUTY_1"),
        _enemies(attack=400, intelligence=500))

    # 潜龙阵：持有者另带一个有主将效果分支的战法；同阵营条件不中。
    add(QIAN, "cmd_effect", _holder_team(QIAN, carried=["probe_commander_effect"]),
        _enemies(), ["probe_commander_effect"])
    add(QIAN, "dep", _holder_team(QIAN, "DEPUTY_1"), _enemies())
    add(QIAN, "same_faction", _holder_team(QIAN, faction="蜀"),
        [dict(unit, faction="蜀") for unit in _enemies()])

    # 锦帆军（兵种战法，全队弓兵）：持有者叫甘宁 → 缩放分支；副将 → 兜底分支。
    add(JINFAN, "ganning", _holder_team(JINFAN, holder_name="甘宁", troop="BOW"), _enemies())
    add(JINFAN, "dep", _holder_team(JINFAN, "DEPUTY_1", troop="BOW"), _enemies())

    add(TIAN, "cmd", _holder_team(TIAN), _enemies())
    add(TIAN, "dep", _holder_team(TIAN, "DEPUTY_1"), _enemies())

    # 神机莫测：我方带混乱探针打敌军（ENEMY 分支），敌军也带（ALLY 分支）。
    add(SHEN, "cmd", _holder_team(SHEN), _enemies(), ["probe_confusion"])
    add(SHEN, "cmd_confusion", _holder_team(SHEN, carried=["probe_confusion"]),
        _enemies(skill="probe_confusion"), ["probe_confusion"])
    add(SHEN, "dep_confusion", _holder_team(SHEN, "DEPUTY_1", carried=["probe_confusion"]),
        _enemies(skill="probe_confusion"), ["probe_confusion"])

    # 奇兵间道：第 5 回合兵力低于一半 → 吸血分支；正常 → 发动率分支。
    add(QIBING, "cmd", _holder_team(QIBING), _enemies())
    add(QIBING, "cmd_low", _holder_team(QIBING, attack=10, intelligence=10),
        _enemies(attack=900, intelligence=900, troops=30000))

    add(CHUI, "cmd", _holder_team(CHUI), _enemies())
    add(CHUI, "dep", _holder_team(CHUI, "DEPUTY_1"), _enemies())

    # 燕人咆哮：主将 → 第 6 回合分支；副将 → 第 6 回合无分支；敌军被缴械 → 降统率。
    add(YAN, "cmd", _holder_team(YAN), _enemies(), ["probe_disarm"])
    add(YAN, "cmd_disarm", _holder_team(YAN, carried=["probe_disarm"]), _enemies(),
        ["probe_disarm"])
    add(YAN, "dep_disarm", _holder_team(YAN, "DEPUTY_1", carried=["probe_disarm"]),
        _enemies(), ["probe_disarm"])

    # 高橹连营：主将每回合填装；副将不填装（箭楼耗尽后条件不中）。
    add(GAO, "cmd", _holder_team(GAO), _enemies())
    add(GAO, "dep", _holder_team(GAO, "DEPUTY_1"), _enemies())

    return out


def signature(key: str, seed: int) -> str:
    spec = lineups()[key]
    return P.run_signature(spec["library"], "", spec["teams"], spec["enemies"], seed, ROUNDS)


# 改写前（v5.15）的行为：键是「条目:阵容:种子」。
EXPECTED: dict[str, str] = {
    "meng_wei_zhen_hua_xia:cmd_weak:1": "55ca1ec333e0b6035f7da0fb37b2ef349f064808",
    "meng_wei_zhen_hua_xia:cmd_weak:50": "e3be090d5a06e6ccac7f53169d43ca7cfddaa7d8",
    "meng_wei_zhen_hua_xia:cmd_weak:100": "4265683166b660d020f62c79eb64cf556c9cfe04",
    "meng_wei_zhen_hua_xia:cmd_weak:150": "9b53d7cde3746718fba3b0795410442ee3b95b9f",
    "meng_wei_zhen_hua_xia:cmd_weak:200": "88a361b307706605fd94ab5a712cae8825757813",
    "meng_wei_zhen_hua_xia:dep_strong:1": "a756c048bfac0ddfc814d14147beb6f7155971c0",
    "meng_wei_zhen_hua_xia:dep_strong:50": "a4227b76d8326210e262b2d449a799080c0f8ae0",
    "meng_wei_zhen_hua_xia:dep_strong:100": "2e7fe5967af963f631b76f49f7dbdad6a0d09c31",
    "meng_wei_zhen_hua_xia:dep_strong:150": "2d02ba4518f22b9be9126604fcb33c38a036d1c4",
    "meng_wei_zhen_hua_xia:dep_strong:200": "213094e46e04dd03a270efa2c6830fab5bcff92d",
    "qian_long_zhen:cmd_effect:1": "51879fa055b8ac376f07608181b5485a91585245",
    "qian_long_zhen:cmd_effect:50": "5cbc9822c71048f8c22fe5555362317f2f0db213",
    "qian_long_zhen:cmd_effect:100": "3e5561e3775c8681946fd3a1c38bc8c0621c8cd9",
    "qian_long_zhen:cmd_effect:150": "5c6e086333857f90c9b60e0ef7198976726bf6c6",
    "qian_long_zhen:cmd_effect:200": "ce304eecef6a21a6d7099d97d90c67d86a75a534",
    "qian_long_zhen:dep:1": "1e3a1f9d0e8a012071947f0074a6da626c148b18",
    "qian_long_zhen:dep:50": "eb252c4ef3ac3535a6fdd7af357596b9075cfdbc",
    "qian_long_zhen:dep:100": "8298761ffc7ac0e6d37575cd3e47e1e80f760b59",
    "qian_long_zhen:dep:150": "d0dc3cceb098d4258cbfbbafd855233e1dfe561c",
    "qian_long_zhen:dep:200": "e06285747f96ad65c4cff0ba3cdf4972583eb1b2",
    "qian_long_zhen:same_faction:1": "575875a163c456ee202c7fc6f3b6a115a74078f5",
    "qian_long_zhen:same_faction:50": "c52e4cac06c9febea3e331c29feaceaa6fdc4f7b",
    "qian_long_zhen:same_faction:100": "66c404383f0e177f5fd3648094afcddc8290970b",
    "qian_long_zhen:same_faction:150": "027bbccaad0d1be4ca5d74f4e475714730815c0a",
    "qian_long_zhen:same_faction:200": "5b97723f4588158dc81af252e1e439c4346e6874",
    # v5.40：锦帆军条目签名更新——对局里 A3 普攻给敌军施加叛逃（rout，
    # 持续伤害），v5.40 冻结口径下跳伤数值变化并连锁影响后续目标选择
    # （用户口径：持续伤害施加时冻结数值、触发时只乘持有者最终减伤）。
    # 其余条目不含持续伤害、不出现虚弱归零，签名不变。
    "jin_fan_jun:ganning:1": "252c5196413628036741733aff4f665b62810c61",
    "jin_fan_jun:ganning:50": "49b9b085912bcd3074b44193fb1b49f84c7a401c",
    "jin_fan_jun:ganning:100": "7af5b65f6eae5d12f4334d937095db2a367f9264",
    "jin_fan_jun:ganning:150": "3a944a529a100bad81ac98c465f3ccb8620acae4",
    "jin_fan_jun:ganning:200": "43b76678f8eb4a738a2dbfb6d937cd07781f7621",
    "jin_fan_jun:dep:1": "cf42211a0e853fb10c61ebc0d18134c09168e2e0",
    "jin_fan_jun:dep:50": "2f22e6f054346682c2349e98ccfe8d46679a8a4f",
    "jin_fan_jun:dep:100": "d4acd89546c1200fb42093c358249106bb78efd3",
    "jin_fan_jun:dep:150": "91f01cae2f52d8e7e4d549066d705b54eeee6689",
    "jin_fan_jun:dep:200": "c2d6693faff7878c216f7c253d849601de0ca4c2",
    "tian_xia_wu_shuang:cmd:1": "933805a66ae052307d2d6ec73adfb888025c3aed",
    "tian_xia_wu_shuang:cmd:50": "e79ed11aeb59b942ee5c01b27581c02ebafb9e83",
    "tian_xia_wu_shuang:cmd:100": "34343e7bc46cb60314d40f35296008f4dafdf088",
    "tian_xia_wu_shuang:cmd:150": "cc5436b3fb38186c8abc0e7ff660628c344c35f2",
    "tian_xia_wu_shuang:cmd:200": "b89a38516d4f1a2e1c9d82a1dcc7cafe2ba5604d",
    "tian_xia_wu_shuang:dep:1": "c31fbc394f23a5b6d32fb2cc3df82cbd01b039dc",
    "tian_xia_wu_shuang:dep:50": "c1cfc4c038c4f238bd7a0d84ba1a6fe2bd816fb5",
    "tian_xia_wu_shuang:dep:100": "d19a3cb155949d1706d9a6211ceebb43a1594dc8",
    "tian_xia_wu_shuang:dep:150": "38e91ff566b48d0a7143f5d467b1112bb01ad15d",
    "tian_xia_wu_shuang:dep:200": "4343d22e8324a10149657291d1edcb0669ff05ef",
    # v5.41（2027-01-01 用户裁决迁移）：神机莫测第一段混乱改 conditional
    # iterate SKILL_TARGETS（沿用顶层载体目标）——每次发动少一次「随机敌军
    # 单体」抽样，混乱落点 = 发布目标（改前 cmd:1 发布 B1、实际混乱 B2），
    # 其后随机流整体错位，数值随抽中的浮动/分支而变；效果本身（混乱 2 回
    # 合、友军净化/主将增伤、敌军 175% 谋略、35% 补混乱）逐种子口径不变。
    # 15 条里 dep_confusion:100 恰好未错位（签名不变）。
    "shen_ji_mo_ce:cmd:1": "df896393670bcc024d9aef1899664ec1200d26f7",
    "shen_ji_mo_ce:cmd:50": "24e8be0abfad57782b116ea2ac6f95e706d9c76c",
    "shen_ji_mo_ce:cmd:100": "e8e176eaba15c8da71c925493556b57838b33b8e",
    "shen_ji_mo_ce:cmd:150": "87713b3a02b7cf287b70fde08290fdfa6d7fe9dc",
    "shen_ji_mo_ce:cmd:200": "c52098a0677cd885af454e4e750a6d1c38fd63b3",
    "shen_ji_mo_ce:cmd_confusion:1": "9f8d0b7233bc9ae70867eb6b0993b3d7d7c3e0e7",
    "shen_ji_mo_ce:cmd_confusion:50": "5ae4b714a366ddd68291d9117d405e95d8117563",
    "shen_ji_mo_ce:cmd_confusion:100": "abddc2ebd1dae70beb994583a4dd3d89af4e6efc",
    "shen_ji_mo_ce:cmd_confusion:150": "963d63b17b5a58c5c2e87e8a48281d2ba325887d",
    "shen_ji_mo_ce:cmd_confusion:200": "0a5de29ad3f221faa8382c2dfe6e8fbcf6a602d0",
    "shen_ji_mo_ce:dep_confusion:1": "0024a3fead6a2d2775321b5152318dcc17ea1291",
    "shen_ji_mo_ce:dep_confusion:50": "8ee5c04ce7c46d7816aa7fc5f00b9ecdceeb5678",
    "shen_ji_mo_ce:dep_confusion:100": "feeaad76dd34240a7ecf0b6522ea9bf1f8101988",
    "shen_ji_mo_ce:dep_confusion:150": "8fc8d8968734d6f76ae3c56caace894725694796",
    "shen_ji_mo_ce:dep_confusion:200": "5015e4b547108b052737208d05e14a185eaf55da",
    "qi_bing_jian_dao:cmd:1": "98cbb141b9d876105c1c1798e3dbac91b3207b54",
    "qi_bing_jian_dao:cmd:50": "a67d103e3a0786bf2a55198fc8880dd82988e94f",
    "qi_bing_jian_dao:cmd:100": "574a96acdcc93f06649f5b76b809489ebd8910eb",
    "qi_bing_jian_dao:cmd:150": "d4e8bce2078b3dc4b16964715c8f07a5a08caa82",
    "qi_bing_jian_dao:cmd:200": "6564eda70b21403bd3aeafbd21210e3e7a5338c0",
    "qi_bing_jian_dao:cmd_low:1": "3bdd3ee954a0386998e582feb429c21349cad34c",
    "qi_bing_jian_dao:cmd_low:50": "8c03a468afe41d66cda0942b75b4b6035ec57586",
    "qi_bing_jian_dao:cmd_low:100": "b4dbf2ff7d32a0244e0d05deff45774b2a101915",
    "qi_bing_jian_dao:cmd_low:150": "553b9760ac03664e887f30dd195d546fe0704430",
    "qi_bing_jian_dao:cmd_low:200": "7788cf7a4b9626ee1f8ed83ff4d3efed6841471a",
    # 2026-12-20 用户手改数据，期望跟随：垂心万物补 chance_scaling（智力
    # 4000/4000）与 rate_scaling（智力 235/335），行为签名按新数据重算。
    "chui_xin_wan_wu:cmd:1": "f7fda61bc44e9d5f7e6480629be27c95b4009eff",
    "chui_xin_wan_wu:cmd:50": "150b1cc3d0cc172eea309b886b0d13b3d4adb3dc",
    "chui_xin_wan_wu:cmd:100": "fd3311279f9021f5e1dcb68e19a2b19b8dba391f",
    "chui_xin_wan_wu:cmd:150": "f1719e8bc2bf1172b440b0f65871d49eaaded089",
    "chui_xin_wan_wu:cmd:200": "22e3282573d766aa8fc34d088c8d822852c99c37",
    "chui_xin_wan_wu:dep:1": "07b6da91f7e6137bb61830ce5414b370531055a1",
    "chui_xin_wan_wu:dep:50": "dcf53632d67d5ed0da5782e026e80d73f51e981f",
    "chui_xin_wan_wu:dep:100": "785ea6fd11c6ea0e2a7dad81136f6bfb87ed9894",
    "chui_xin_wan_wu:dep:150": "33fcc517266529fe8c4005d4dfa8a63cca9db250",
    "chui_xin_wan_wu:dep:200": "6d98221afd6382b9bfc8fe1ab20b78a6947a1cc2",
    "yan_ren_pao_xiao:cmd:1": "c140120645e36c7e0a8ae23116020a57f3c03a40",
    "yan_ren_pao_xiao:cmd:50": "8174a560127771328a1a40aa1014f7e435e6c896",
    "yan_ren_pao_xiao:cmd:100": "2d23c32129f83005face9dee62d738fe243c5353",
    "yan_ren_pao_xiao:cmd:150": "92138a4b38925f964024fa8dfb2c9c9b1ce2bb3c",
    "yan_ren_pao_xiao:cmd:200": "76d0671e8c447c950ac0c43b4f6db1f343b2e414",
    "yan_ren_pao_xiao:cmd_disarm:1": "0c8cda7170116448ceb4fdf0d8a1edc9d33fbce4",
    "yan_ren_pao_xiao:cmd_disarm:50": "ea4291d156a3d7fa728ea8d1b009d2ef26087780",
    "yan_ren_pao_xiao:cmd_disarm:100": "bf22ea60fc56107bd74ca06b78ac6e7f9709d71f",
    "yan_ren_pao_xiao:cmd_disarm:150": "cfdbc368621900cbd0f8b3259e91146bb61ca670",
    "yan_ren_pao_xiao:cmd_disarm:200": "7a2b1a7736d5db7c9a977e1f710b9c0aa04b6da6",
    "yan_ren_pao_xiao:dep_disarm:1": "77a12c5dc2ac6386ce5bd8f26bfc65d733873fcc",
    "yan_ren_pao_xiao:dep_disarm:50": "a05ee78eb9b07cdb2f7c797e695f992e20118beb",
    "yan_ren_pao_xiao:dep_disarm:100": "93dd8abc713077d8197e10526b01d29aef615107",
    "yan_ren_pao_xiao:dep_disarm:150": "89c690cf96a6c50d8df3b4923736f5e0c9721c31",
    "yan_ren_pao_xiao:dep_disarm:200": "901dd20944bce3a81371a2c8a3036ae588828025",
    "gao_lu_lian_ying:cmd:1": "aec19665add25cce8c4a0306f19e0561d86be3f4",
    "gao_lu_lian_ying:cmd:50": "b87933911b17ed65bc5b5e0188008c8e407e1d68",
    "gao_lu_lian_ying:cmd:100": "26cf0345fd5b05d000c140d96fad15a06b32ffdf",
    "gao_lu_lian_ying:cmd:150": "cf90a358e934c3f62adbb44ba54c10f6f9106ec4",
    "gao_lu_lian_ying:cmd:200": "43f938a1cb37009ebbe87f6512ad03ab6fa3223d",
    "gao_lu_lian_ying:dep:1": "53b7f54cd980efc4b77b7a651e2d7bf13c131ad4",
    "gao_lu_lian_ying:dep:50": "6e7818f55af0e2d3e7896beba7678fe74a15c084",
    "gao_lu_lian_ying:dep:100": "f8d119ab081b50a1ba75bd4b1c80e33a72620279",
    "gao_lu_lian_ying:dep:150": "20091bf6c08b88e85cac93e839ac249e7045545e",
    "gao_lu_lian_ying:dep:200": "4375f1f158995c1120a76b8f20ccd1490aaf3533",
}


class BehaviorLockTests(unittest.TestCase):
    """改写前后行为逐字节一致（与 v5.15 数据在同样阵容 / 种子下的事件流摘要）。"""

    def test_signatures_match_pre_rewrite(self) -> None:
        for key in lineups():
            for seed in SEEDS:
                with self.subTest(key=key, seed=seed):
                    self.assertEqual(signature(key, seed), EXPECTED[f"{key}:{seed}"])


def _print_expected() -> int:
    rows = {f"{key}:{seed}": signature(key, seed)
            for key in lineups() for seed in SEEDS}
    body = "".join(
        f'    "{name}": "{value}",\n' for name, value in rows.items()
    )
    print("EXPECTED: dict[str, str] = {\n" + body + "}")
    return 0


def main() -> int:
    if "--print" in sys.argv:
        return _print_expected()
    result = unittest.main(exit=False).result
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())

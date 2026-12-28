# -*- coding:utf-8 -*-
"""武器种类（v5.39 P1）测试 + 分支概率失败续行（追加项）测试。

覆盖：
- catalog：``names.weapon`` 四档 40 件名字与 ``weapon_kinds`` 五类归类表
  不重不漏、id 合法且顺序固定；
- equipment.weapon_kind_of：按名归类 + 名字不在表时 None；
- web_data._apply_equipment_loadout：武器条目自动带 weapon_kind、
  非武器条目与归类表外名字不带；归类目录由调用方按 data_dir 读一次
  传入（weapon_catalog 参数，build_battle_config 用 catalog.data_dir）；
- config：equipment_loadout 条目键 weapon_kind 的合法 / 非法 / 缺省 /
  双武器报错；分支条件键 owner_weapon_kind 的解析与报错；
- builder 登记 context.metadata["arena_general_weapon_kinds"] 与
  unit_labels.unit_weapon_kind 查询（五类 + 无武器 "none"）；
- 分支条件求值：字符串 / 数组任一 / "none" / 未装备（固定种子，战报
  标记断言）；
- 零影响：loadout 条目多出 weapon_kind 键不改变战报；
- 追加项 continue_after_chance_fail：60% 升级分支 + 兜底分支的多种子
  统计、缺省 break 行为锁定、缺 chance / 非布尔报错；
- 文档示例 JSON 实际跑通 parse_config。
"""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import ConfigError, parse_config  # noqa: E402
from battle_arena.equipment import (  # noqa: E402
    WEAPON_KIND_IDS,
    load_catalog,
    weapon_kind_of,
)
from battle_arena.runner import simulate  # noqa: E402
from battle_arena.unit_labels import (  # noqa: E402
    WEAPON_KINDS_KEY,
    unit_weapon_kind,
)
from battle_arena.web_data import (  # noqa: E402
    _apply_equipment_loadout,
    build_battle_config,
    load_catalog as load_web_catalog,
)

CATALOG = load_catalog()
QUALITY_TIERS = ("common", "refined", "superior", "legendary")


# ---------------------------------------------------------------------------
# catalog 守门
# ---------------------------------------------------------------------------


class CatalogWeaponKindsTests(unittest.TestCase):
    def test_names_weapon_partitioned_exactly_once(self) -> None:
        # 四档的每个名字恰好出现在某一类里（不重不漏），归类表也不含
        # 四档以外的名字。
        tier_names = [
            name
            for tier in QUALITY_TIERS
            for name in CATALOG["names"]["weapon"][tier]
        ]
        classified: list[str] = []
        for entry in CATALOG["weapon_kinds"]:
            names = entry["names"]
            self.assertIsInstance(names, list)
            self.assertTrue(names, f"{entry['id']} 的名字表不能为空")
            classified.extend(names)
        self.assertEqual(
            sorted(classified), sorted(tier_names), "归类表与四档名字不重不漏"
        )
        self.assertEqual(len(classified), len(set(classified)), "名字不得跨类重复")
        self.assertEqual(len(tier_names), 40)

    def test_kind_ids_match_constant(self) -> None:
        self.assertEqual(
            tuple(entry["id"] for entry in CATALOG["weapon_kinds"]),
            WEAPON_KIND_IDS,
        )
        for entry in CATALOG["weapon_kinds"]:
            self.assertTrue(entry.get("label"), "每个种类要有非空 label")


# ---------------------------------------------------------------------------
# weapon_kind_of
# ---------------------------------------------------------------------------


class WeaponKindOfTests(unittest.TestCase):
    def test_representative_names(self) -> None:
        for name, expected in (
            ("倚天剑", "sword"),
            ("青龙偃月刀", "blade"),
            ("方天画戟", "pole"),
            ("养由基弓", "bow"),
            ("白羽扇", "other"),
            ("雌雄双股剑", "sword"),
            ("思召刀", "blade"),
            ("绿沉枪", "pole"),
            ("射日弓", "bow"),
            ("九节杖", "other"),
        ):
            self.assertEqual(weapon_kind_of(CATALOG, name), expected, name)

    def test_unknown_and_non_weapon_names(self) -> None:
        self.assertIsNone(weapon_kind_of(CATALOG, "不存在的名字"))
        self.assertIsNone(weapon_kind_of(CATALOG, "赤兔"))  # 坐骑名
        self.assertIsNone(weapon_kind_of(CATALOG, ""))
        self.assertIsNone(weapon_kind_of(CATALOG, None))
        self.assertIsNone(weapon_kind_of({}, "倚天剑"))  # 表缺失

    def test_all_catalog_weapon_names_classified(self) -> None:
        for tier in QUALITY_TIERS:
            for name in CATALOG["names"]["weapon"][tier]:
                self.assertIsNotNone(weapon_kind_of(CATALOG, name), name)

    def test_custom_catalog(self) -> None:
        catalog = {
            "weapon_kinds": [
                {"id": "sword", "label": "剑", "names": ["测试剑"]},
                {"id": "blade", "label": "刀", "names": []},
                {"id": "pole", "label": "长兵", "names": []},
                {"id": "bow", "label": "弓", "names": []},
                {"id": "other", "label": "其余", "names": []},
            ]
        }
        self.assertEqual(weapon_kind_of(catalog, "测试剑"), "sword")
        self.assertIsNone(weapon_kind_of(catalog, "倚天剑"))


# ---------------------------------------------------------------------------
# web_data._apply_equipment_loadout
# ---------------------------------------------------------------------------


def _item(item_id, name, item_type, holder, attributes=None):
    return {
        "id": item_id,
        "name": name,
        "type": item_type,
        "quality": "legendary",
        "attributes": dict(attributes or {}),
        "skills": [],
        "forge_count": 1,
        "holder": holder,
        "created_at": "2026-12-28T00:00:00",
    }


class WebDataWeaponKindTests(unittest.TestCase):
    def _apply(self, state, uid, holder_name="甲", weapon_catalog=None):
        return _apply_equipment_loadout(
            state,
            uid=uid,
            holder_name=holder_name,
            skill_defs={},
            skills_meta={},
            skill_library={},
            weapon_catalog=(
                CATALOG if weapon_catalog is None else weapon_catalog
            ),
        )

    def test_weapon_entry_gets_kind_non_weapon_does_not(self) -> None:
        state = {
            "items": {
                "e000001": _item(
                    "e000001", "青龙偃月刀", "weapon", "u1", {"attack": 10.0}
                ),
                "e000002": _item(
                    "e000002", "赤兔", "mount", "u1", {"speed": 7.5}
                ),
            }
        }
        _, loadout = self._apply(state, "u1")
        self.assertEqual(len(loadout), 2)
        by_name = {entry["item_name"]: entry for entry in loadout}
        self.assertEqual(by_name["青龙偃月刀"].get("weapon_kind"), "blade")
        self.assertNotIn("weapon_kind", by_name["赤兔"])

    def test_passed_catalog_is_used(self) -> None:
        # 归类表来自传入的 weapon_catalog（调用方按 data_dir 读好的那份），
        # 故意把青龙偃月刀归到 sword 以证明用的不是默认目录。
        custom = {
            "weapon_kinds": [
                {"id": "sword", "label": "剑", "names": ["青龙偃月刀"]},
                {"id": "blade", "label": "刀", "names": []},
                {"id": "pole", "label": "长兵", "names": []},
                {"id": "bow", "label": "弓", "names": []},
                {"id": "other", "label": "其余", "names": []},
            ]
        }
        state = {
            "items": {
                "e000001": _item("e000001", "青龙偃月刀", "weapon", "u1"),
            }
        }
        _, loadout = self._apply(state, "u1", weapon_catalog=custom)
        self.assertEqual(loadout[0].get("weapon_kind"), "sword")

    def test_unknown_weapon_name_gets_no_key(self) -> None:
        state = {
            "items": {
                "e000003": _item("e000003", "用户自命名武器", "weapon", "u2"),
            }
        }
        _, loadout = self._apply(state, "u2")
        self.assertEqual(len(loadout), 1)
        self.assertNotIn("weapon_kind", loadout[0])

    def test_empty_state_returns_empty(self) -> None:
        self.assertEqual(self._apply({"items": {}}, "u1"), ([], []))


class BuildBattleConfigWeaponCatalogTests(unittest.TestCase):
    def test_weapon_catalog_loaded_once_from_data_dir(self) -> None:
        # 调用方（build_battle_config）按 catalog.data_dir 读一次装备目录
        # 传给 _apply_equipment_loadout；非默认数据目录下与特技定义同源。
        web_catalog = load_web_catalog()
        state = {
            "schema_version": 1,
            "seq": 1,
            "items": {
                "e000001": _item(
                    "e000001", "青龙偃月刀", "weapon", "guan_yu", {"attack": 5.0}
                )
            },
            "forge_slots": {
                "weapon": "e000001",
                "armor": None,
                "mount": None,
                "treasure": None,
            },
            "last_forge": None,
        }
        calls: list = []

        def fake_weapon_catalog(data_dir=None):
            calls.append(data_dir)
            # 故意把青龙偃月刀归到 sword：条目若为 sword 则证明用的正是
            # 这份按 data_dir 读的目录（默认随库目录里它是 blade）。
            return {
                "weapon_kinds": [
                    {"id": "sword", "label": "剑", "names": ["青龙偃月刀"]},
                    {"id": "blade", "label": "刀", "names": []},
                    {"id": "pole", "label": "长兵", "names": []},
                    {"id": "bow", "label": "弓", "names": []},
                    {"id": "other", "label": "其余", "names": []},
                ]
            }

        with mock.patch(
            "battle_arena.web_data.load_state", return_value=state
        ), mock.patch(
            "battle_arena.web_data.load_skill_defs", return_value={}
        ), mock.patch(
            "battle_arena.web_data.load_skills", return_value={}
        ), mock.patch(
            "battle_arena.web_data.load_equipment_catalog",
            side_effect=fake_weapon_catalog,
        ):
            built, _seed = build_battle_config(
                {
                    "teams": [
                        {"generals": [{"uid": "guan_yu", "troops": 5000}]},
                        {"generals": [{"uid": "ex_lv_bu", "troops": 5000}]},
                    ]
                },
                catalog=web_catalog,
            )
        self.assertEqual(calls, [web_catalog.data_dir], "只读一次、用调用方目录")
        holder = built["teams"][0]["generals"][0]
        self.assertEqual(len(holder["equipment_loadout"]), 1)
        entry = holder["equipment_loadout"][0]
        self.assertEqual(entry["item_name"], "青龙偃月刀")
        self.assertEqual(entry.get("weapon_kind"), "sword")


# ---------------------------------------------------------------------------
# config 解析
# ---------------------------------------------------------------------------


def _general(name, *, speed=130, position="COMMANDER", loadout=None, carried=None):
    general = {
        "name": name,
        "position": position,
        "troops": 4000,
        "attack": 240,
        "defense": 160,
        "speed": speed,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": None,
        "carried_skills": list(carried or []),
    }
    if loadout is not None:
        general["equipment_loadout"] = copy.deepcopy(loadout)
    return general


def _weapon_entry(name, kind=None, item_id="e000001"):
    entry = {
        "item_id": item_id,
        "item_name": name,
        "attributes": {},
        "skills": [],
    }
    if kind is not None:
        entry["weapon_kind"] = kind
    return entry


def _two_team_config(loadout_a=None, loadout_b=None, skill_library=None):
    library = skill_library or {}
    return {
        "battle_id": "weapon-kind-config-test",
        "max_rounds": 1,
        "skill_library": library,
        "teams": [
            {
                "team_id": "A",
                "generals": [
                    _general(
                        "甲",
                        loadout=loadout_a,
                        carried=["probe"] if "probe" in library else None,
                    )
                ],
            },
            {
                "team_id": "B",
                "generals": [_general("乙", speed=120, loadout=loadout_b)],
            },
        ],
    }


class ConfigLoadoutWeaponKindTests(unittest.TestCase):
    def test_legal_value_case_insensitive(self) -> None:
        parsed = parse_config(
            _two_team_config(loadout_a=[_weapon_entry("方天画戟", "PoLe")])
        )
        entry = parsed.teams[0].generals[0].equipment_loadout[0]
        self.assertEqual(entry.weapon_kind, "pole")

    def test_illegal_value_reports_legal_options(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            parse_config(_two_team_config(loadout_a=[_weapon_entry("倚天剑", "zap")]))
        message = str(ctx.exception)
        self.assertIn("weapon_kind", message)
        self.assertIn("未知的武器种类", message)
        for kind in WEAPON_KIND_IDS:
            self.assertIn(kind, message)

    def test_default_none(self) -> None:
        parsed = parse_config(
            _two_team_config(
                loadout_a=[_weapon_entry("青龙偃月刀")],
                loadout_b=[_weapon_entry("赤兔", item_id="e000002")],
            )
        )
        self.assertIsNone(
            parsed.teams[0].generals[0].equipment_loadout[0].weapon_kind
        )
        self.assertIsNone(
            parsed.teams[1].generals[0].equipment_loadout[0].weapon_kind
        )

    def test_two_kind_entries_error(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            parse_config(
                _two_team_config(
                    loadout_a=[
                        _weapon_entry("倚天剑", "sword"),
                        _weapon_entry("斩蛇剑", "sword", item_id="e000002"),
                    ]
                )
            )
        self.assertIn("最多一件", str(ctx.exception))

    def test_handwritten_config_weapon_kind_usable(self) -> None:
        parsed = parse_config(
            _two_team_config(loadout_a=[_weapon_entry("养由基弓", "bow")])
        )
        self.assertEqual(
            parsed.teams[0].generals[0].equipment_loadout[0].weapon_kind, "bow"
        )


class ConfigOwnerWeaponKindConditionTests(unittest.TestCase):
    def _probe(self, conditions):
        return {
            "name": "探针",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SELF",
            "actions": [
                {
                    "type": "conditional",
                    "iterate": "SELF",
                    "branches": [
                        {
                            "conditions": conditions,
                            "actions": [_int_action(11)],
                        }
                    ],
                }
            ],
        }

    def _parse_branch(self, conditions):
        parsed = parse_config(
            _two_team_config(skill_library={"probe": self._probe(conditions)})
        )
        skill = parsed.teams[0].generals[0].carried_skills[0]
        conditional = skill.actions[0]
        return conditional.branches[0]

    def test_string_array_none_and_case(self) -> None:
        self.assertEqual(
            self._parse_branch({"owner_weapon_kind": "sword"}).owner_weapon_kind,
            ("sword",),
        )
        self.assertEqual(
            self._parse_branch({"owner_weapon_kind": ["pole", "bow"]}).owner_weapon_kind,
            ("pole", "bow"),
        )
        self.assertEqual(
            self._parse_branch({"owner_weapon_kind": "NONE"}).owner_weapon_kind,
            ("none",),
        )
        self.assertEqual(
            self._parse_branch({"owner_weapon_kind": ["Sword", "none"]}).owner_weapon_kind,
            ("sword", "none"),
        )

    def test_absent_condition_is_empty_tuple(self) -> None:
        self.assertEqual(self._parse_branch({"min_round": 1}).owner_weapon_kind, ())

    def test_invalid_values_report_errors(self) -> None:
        # 非法取值：报中文错误并列出合法取值。
        for bad in ("zap", ["sword", "zap"]):
            with self.assertRaises(ConfigError) as ctx:
                self._parse_branch({"owner_weapon_kind": bad})
            self.assertIn("武器种类", str(ctx.exception))
        # 形状错误：空数组 / 数组内非字符串 / 非字符串非数组。
        for bad in ([], ["sword", 3], 5):
            with self.assertRaises(ConfigError) as ctx:
                self._parse_branch({"owner_weapon_kind": bad})
            self.assertIn("owner_weapon_kind", str(ctx.exception))


# ---------------------------------------------------------------------------
# builder 登记 + unit_weapon_kind 查询
# ---------------------------------------------------------------------------


class BuilderWeaponKindRegistrationTests(unittest.TestCase):
    def test_all_five_kinds_and_none(self) -> None:
        config = parse_config(
            {
                "battle_id": "weapon-kind-registration",
                "max_rounds": 1,
                "skill_library": {},
                "teams": [
                    {
                        "team_id": "A",
                        "generals": [
                            _general("甲", loadout=[_weapon_entry("倚天剑", "sword")]),
                            _general(
                                "乙",
                                position="DEPUTY_1",
                                loadout=[_weapon_entry("青龙偃月刀", "blade")],
                            ),
                            _general(
                                "丙",
                                position="DEPUTY_2",
                                loadout=[_weapon_entry("方天画戟", "pole")],
                            ),
                        ],
                    },
                    {
                        "team_id": "B",
                        "generals": [
                            _general("丁", loadout=[_weapon_entry("养由基弓", "bow")]),
                            _general(
                                "戊",
                                position="DEPUTY_1",
                                loadout=[_weapon_entry("白羽扇", "other")],
                            ),
                            _general("己", position="DEPUTY_2"),
                        ],
                    },
                ],
            }
        )
        battle = build_battle(config, seed=1)
        metadata = battle.context.metadata
        self.assertEqual(
            metadata[WEAPON_KINDS_KEY],
            {
                "A1": "sword",
                "A2": "blade",
                "A3": "pole",
                "B1": "bow",
                "B2": "other",
            },
        )
        expected = {
            "甲": "sword",
            "乙": "blade",
            "丙": "pole",
            "丁": "bow",
            "戊": "other",
            "己": "none",
        }
        for unit in battle.context.units.values():
            self.assertEqual(
                unit_weapon_kind(battle.context, unit.unit_id),
                expected[unit.name],
                unit.name,
            )

    def test_loadout_without_kind_not_registered(self) -> None:
        # 手写 loadout 不带 weapon_kind（如只写了坐骑 / 忘写键）→ 不登记，
        # 查询返回 none。
        config = parse_config(
            _two_team_config(
                loadout_a=[_weapon_entry("赤兔", item_id="e000002")],
                loadout_b=[_weapon_entry("青龙偃月刀")],
            )
        )
        battle = build_battle(config, seed=1)
        self.assertEqual(battle.context.metadata[WEAPON_KINDS_KEY], {})
        for unit in battle.context.units.values():
            self.assertEqual(unit_weapon_kind(battle.context, unit.unit_id), "none")

    def test_unit_weapon_kind_safe_without_registration(self) -> None:
        self.assertEqual(unit_weapon_kind(None, "A1"), "none")

        class _Ctx:
            metadata = {}

        self.assertEqual(unit_weapon_kind(_Ctx(), "A1"), "none")
        self.assertEqual(unit_weapon_kind(_Ctx(), ""), "none")


# ---------------------------------------------------------------------------
# 分支条件求值（固定种子，战报标记断言）
# ---------------------------------------------------------------------------


def _int_action(amount: int) -> dict:
    return {
        "type": "attribute",
        "target": "SELF",
        "attribute": "intelligence",
        "mode": "flat",
        "amount": amount,
        "duration": 99,
        "removable": False,
    }


def _branch_probe(first_conditions, *, first_chance=None, continue_key=False,
                  fallback=True, second_conditions=None):
    """一发探针：分支1（条件 + 可选概率）→ 可选兜底分支（+23）。"""

    branch1 = {"conditions": first_conditions, "actions": [_int_action(11)]}
    if first_chance is not None:
        branch1["chance"] = first_chance
    if continue_key:
        branch1["continue_after_chance_fail"] = True
    branches = [branch1]
    if fallback:
        branches.append(
            {
                "conditions": (
                    second_conditions if second_conditions is not None else {}
                ),
                "actions": [_int_action(23)],
            }
        )
    return {
        "name": "探针",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SELF",
        "actions": [
            {"type": "conditional", "iterate": "SELF", "branches": branches}
        ],
    }


class BranchOwnerWeaponKindEvalTests(unittest.TestCase):
    def _report(self, library, loadout_a, seed=20251228):
        result = simulate(
            _two_team_config(
                loadout_a=loadout_a, skill_library=library
            ),
            seed=seed,
        )
        return result.report_text

    def test_string_match_and_mismatch(self) -> None:
        library = {"probe": _branch_probe({"owner_weapon_kind": "blade"}, fallback=False)}
        report = self._report(library, [_weapon_entry("青龙偃月刀", "blade")])
        self.assertIn("发动【探针】", report)
        self.assertIn("智力 +11（100.0 → 111.0）", report)

        report = self._report(library, [_weapon_entry("倚天剑", "sword")])
        self.assertIn("发动【探针】", report)
        self.assertNotIn("智力 +11", report)

    def test_array_any_match(self) -> None:
        library = {"probe": _branch_probe({"owner_weapon_kind": ["sword", "pole"]}, fallback=False)}
        report = self._report(library, [_weapon_entry("方天画戟", "pole")])
        self.assertIn("智力 +11（100.0 → 111.0）", report)
        report = self._report(library, [_weapon_entry("养由基弓", "bow")])
        self.assertNotIn("智力 +11", report)

    def test_none_matches_unequipped(self) -> None:
        library = {"probe": _branch_probe({"owner_weapon_kind": "none"}, fallback=False)}
        report = self._report(library, None)  # 不带任何装备
        self.assertIn("智力 +11（100.0 → 111.0）", report)
        # 带武器（blade）则不匹配 none。
        report = self._report(library, [_weapon_entry("青龙偃月刀", "blade")])
        self.assertNotIn("智力 +11", report)

    def test_sword_condition_skips_unequipped_general(self) -> None:
        library = {"probe": _branch_probe({"owner_weapon_kind": "sword"}, fallback=False)}
        report = self._report(library, None)
        self.assertIn("发动【探针】", report)
        self.assertNotIn("智力 +11", report)

    def test_branch_order_weapon_first_then_none_fallback(self) -> None:
        # 五兵之烈式写法：武器分支在前、未装备兜底在后。
        library = {
            "probe": _branch_probe(
                {"owner_weapon_kind": ["sword", "blade", "pole", "bow", "other"]},
                second_conditions={"owner_weapon_kind": "none"},
            )
        }
        report = self._report(library, [_weapon_entry("雌雄双股剑", "sword")])
        self.assertIn("智力 +11（100.0 → 111.0）", report)
        self.assertNotIn("智力 +23", report)
        report = self._report(library, None)
        self.assertIn("智力 +23（100.0 → 123.0）", report)
        self.assertNotIn("智力 +11", report)


class WeaponKindZeroBattleImpactTests(unittest.TestCase):
    def test_weapon_kind_key_does_not_change_battle(self) -> None:
        # 同一配置仅条目多出 weapon_kind 键：战报逐字节一致（键不参与
        # 战斗计算与随机流）。
        with_kind = _two_team_config(
            loadout_a=[_weapon_entry("青龙偃月刀", "blade")],
            skill_library={
                "probe": _branch_probe({"min_round": 1}, fallback=True)
            },
        )
        without_kind = copy.deepcopy(with_kind)
        del without_kind["teams"][0]["generals"][0]["equipment_loadout"][0]["weapon_kind"]
        self.assertEqual(
            simulate(with_kind, seed=99).report_text,
            simulate(without_kind, seed=99).report_text,
        )


# ---------------------------------------------------------------------------
# 追加项：continue_after_chance_fail
# ---------------------------------------------------------------------------


SEED_SPAN = 200


class ContinueAfterChanceFailTests(unittest.TestCase):
    @staticmethod
    def _probe_outcome(library, loadout_a, seed):
        report = simulate(
            _two_team_config(loadout_a=loadout_a, skill_library=library),
            seed=seed,
        ).report_text
        if "智力 +11" in report:
            return "up"
        if "智力 +23" in report:
            return "fallback"
        return "none"

    def test_continue_after_chance_fail_statistics(self) -> None:
        # 60% 升级分支（continue_after_chance_fail: true）+ 无条件兜底：
        # 每次恰好执行其一，升级占比约 60%。
        library = {"probe": _branch_probe({}, first_chance=0.6, continue_key=True)}
        counts = {"up": 0, "fallback": 0, "none": 0}
        for seed in range(1, SEED_SPAN + 1):
            counts[self._probe_outcome(library, None, seed)] += 1
        self.assertEqual(counts["none"], 0, "必须恰好执行其中一个分支")
        ratio = counts["up"] / SEED_SPAN
        self.assertGreaterEqual(ratio, 0.45, counts)
        self.assertLessEqual(ratio, 0.75, counts)

    def test_default_behavior_breaks_after_chance_fail(self) -> None:
        # 缺省（不写新键）：概率失败后兜底分支不执行——既有行为锁定。
        library = {"probe": _branch_probe({}, first_chance=0.6)}
        counts = {"up": 0, "fallback": 0, "none": 0}
        for seed in range(1, SEED_SPAN + 1):
            counts[self._probe_outcome(library, None, seed)] += 1
        self.assertEqual(counts["fallback"], 0, "缺省时兜底分支不得执行")
        self.assertGreater(counts["up"], 0)
        self.assertGreater(counts["none"], 0)

    def test_missing_chance_reports_error(self) -> None:
        probe = _branch_probe({}, continue_key=True)
        with self.assertRaises(ConfigError) as ctx:
            parse_config(_two_team_config(skill_library={"probe": probe}))
        self.assertIn(
            "写了 continue_after_chance_fail 的分支必须带 chance",
            str(ctx.exception),
        )

    def test_non_bool_value_reports_error(self) -> None:
        probe = _branch_probe({}, first_chance=0.6, continue_key=True)
        probe["actions"][0]["branches"][0]["continue_after_chance_fail"] = "yes"
        with self.assertRaises(ConfigError) as ctx:
            parse_config(_two_team_config(skill_library={"probe": probe}))
        self.assertIn("应为 true/false", str(ctx.exception))


# ---------------------------------------------------------------------------
# 文档示例（报告第 11 条同款 JSON，必须实际跑通 parse_config）
# ---------------------------------------------------------------------------


WEAPON_KIND_DOC_EXAMPLE = """
{
  "name": "示例·按武器种类分支",
  "type": "PASSIVE",
  "target": "SELF",
  "triggers": [
    {
      "event": "PRE_BATTLE_SKILL",
      "chance": 1.0,
      "actions": [
        {
          "type": "conditional",
          "iterate": "SELF",
          "branches": [
            {
              "conditions": {"owner_weapon_kind": ["sword", "blade"]},
              "actions": [
                {
                  "type": "attribute", "target": "SELF", "attribute": "attack",
                  "mode": "flat", "amount": 10, "duration": 99, "removable": false
                }
              ]
            },
            {
              "conditions": {"owner_weapon_kind": ["pole", "bow", "other", "none"]},
              "actions": [
                {
                  "type": "attribute", "target": "SELF", "attribute": "defense",
                  "mode": "flat", "amount": 10, "duration": 99, "removable": false
                }
              ]
            }
          ]
        }
      ]
    }
  ]
}
"""

CONTINUE_AFTER_CHANCE_FAIL_DOC_EXAMPLE = """
{
  "name": "示例·概率升级分支加兜底",
  "type": "ACTIVE",
  "activation_chance": 0.5,
  "target": "SINGLE_RANDOM_ENEMY",
  "actions": [
    {
      "type": "conditional",
      "iterate": "SELF",
      "actions": [
        {
          "type": "damage",
          "target": "SINGLE_RANDOM_ENEMY",
          "damage_type": "WEAPON",
          "coefficient": 1.2,
          "target_count": 2
        }
      ],
      "branches": [
        {
          "conditions": {"owner_weapon_kind": "bow"},
          "chance": 0.6,
          "continue_after_chance_fail": true,
          "overrides": {"1": {"target_count": 3}}
        },
        {
          "conditions": {"owner_weapon_kind": "bow"},
          "overrides": {"1": {"target_count": 2}}
        }
      ]
    }
  ]
}
"""


class DocExampleTests(unittest.TestCase):
    def test_weapon_kind_doc_example_parses(self) -> None:
        library = {"probe": json.loads(WEAPON_KIND_DOC_EXAMPLE)}
        parsed = parse_config(
            _two_team_config(
                loadout_a=[_weapon_entry("青龙偃月刀", "blade")],
                skill_library=library,
            )
        )
        trigger = parsed.teams[0].generals[0].carried_skills[0].triggers[0]
        branches = trigger.actions[0].branches
        self.assertEqual(
            branches[0].owner_weapon_kind, ("sword", "blade")
        )
        self.assertEqual(
            branches[1].owner_weapon_kind, ("pole", "bow", "other", "none")
        )

    def test_continue_after_chance_fail_doc_example_parses(self) -> None:
        library = {"probe": json.loads(CONTINUE_AFTER_CHANCE_FAIL_DOC_EXAMPLE)}
        parsed = parse_config(_two_team_config(skill_library=library))
        conditional = parsed.teams[0].generals[0].carried_skills[0].actions[0]
        self.assertTrue(conditional.branches[0].continue_after_chance_fail)
        self.assertFalse(conditional.branches[1].continue_after_chance_fail)
        self.assertEqual(conditional.branches[0].patched_actions[0].target_count, 3)
        self.assertEqual(conditional.branches[1].patched_actions[0].target_count, 2)

    def test_doc_example_battle_runs(self) -> None:
        library = {"probe": json.loads(WEAPON_KIND_DOC_EXAMPLE)}
        result = simulate(
            _two_team_config(
                loadout_a=[_weapon_entry("青龙偃月刀", "blade")],
                skill_library=library,
            ),
            seed=7,
        )
        # 剑 / 刀分支：武力 +10（240.0 → 250.0）。
        self.assertIn("武力 +10（240.0 → 250.0）", result.report_text)


if __name__ == "__main__":
    unittest.main()

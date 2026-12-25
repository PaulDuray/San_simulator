# -*- coding:utf-8 -*-
"""equipment_data（装备库本地数据，v5.33）单元测试。"""

from __future__ import annotations

import json
import random
import sys
import tempfile
import unittest
from pathlib import Path


def _install_equipment_stub() -> None:
    """battle_arena/equipment.py（任务包 A）尚未落地时在测试里打桩。

    桩只覆盖 equipment_data 依赖的契约面（empty_state / normalize_state /
    forge / load_catalog / load_skills / load_skill_defs）；A 的模块可用时
    直接使用真实模块，产品代码不含任何「A 未就绪」分支。
    """

    try:
        import battle_arena.equipment  # noqa: F401

        return
    except ImportError:
        pass
    import types

    equip_types = ("weapon", "armor", "mount", "treasure")

    def empty_state() -> dict:
        return {
            "schema_version": 1,
            "seq": 0,
            "items": {},
            "forge_slots": {kind: None for kind in equip_types},
            "last_forge": None,
        }

    def normalize_state(raw) -> dict:
        state = empty_state()
        if not isinstance(raw, dict):
            return state
        seq = raw.get("seq")
        if isinstance(seq, int) and not isinstance(seq, bool):
            state["seq"] = seq
        items_raw = raw.get("items")
        if isinstance(items_raw, dict):
            for item_id, item in items_raw.items():
                if not isinstance(item, dict):
                    continue
                if item.get("type") not in equip_types:
                    continue
                if item.get("quality") not in (
                    "common",
                    "refined",
                    "superior",
                    "legendary",
                ):
                    continue
                attributes = item.get("attributes")
                skills = item.get("skills")
                forge_count = item.get("forge_count")
                holder = item.get("holder")
                state["items"][str(item_id)] = {
                    "id": str(item.get("id") or item_id),
                    "name": str(item.get("name") or ""),
                    "type": item["type"],
                    "quality": item["quality"],
                    "attributes": dict(attributes) if isinstance(attributes, dict) else {},
                    "skills": list(skills) if isinstance(skills, list) else [],
                    "forge_count": forge_count if isinstance(forge_count, int) and not isinstance(forge_count, bool) else 0,
                    "holder": holder if isinstance(holder, str) and holder else None,
                    "created_at": item.get("created_at"),
                }
        slots_raw = raw.get("forge_slots")
        if isinstance(slots_raw, dict):
            for kind in equip_types:
                value = slots_raw.get(kind)
                state["forge_slots"][kind] = value if value in state["items"] else None
        if isinstance(raw.get("last_forge"), dict):
            state["last_forge"] = raw["last_forge"]
        return state

    def forge(state, type, rng=None, *, catalog=None, skills=None, now=None):
        # 桩语义与契约一致：空位首锻必成功入库占位；已有装备重锻保留 id。
        items = state["items"]
        slot_value = state["forge_slots"].get(type)
        stamp = str(now or "2026-12-26T00:00:00")
        if not slot_value or slot_value not in items:
            state["seq"] += 1
            item_id = f"e{state['seq']:06d}"
            items[item_id] = {
                "id": item_id,
                "name": "长刀",
                "type": type,
                "quality": "common",
                "attributes": {"attack": 2.5},
                "skills": [],
                "forge_count": 1,
                "holder": None,
                "created_at": stamp,
            }
            state["forge_slots"][type] = item_id
            state["last_forge"] = {
                "type": type,
                "kind": "first",
                "summary": "锻造成功：获得凡品「长刀」",
                "at": stamp,
            }
            return {
                "kind": "first",
                "type": type,
                "forge_count_before": 0,
                "forge_count_after": 1,
                "fail_chance": 0.0,
                "quality_probs": {},
                "quality_before": None,
                "quality_after": "common",
                "item_id": item_id,
                "removed_item_id": None,
                "summary": state["last_forge"]["summary"],
                "changes": [],
            }
        item = items[slot_value]
        before = item["forge_count"]
        item["forge_count"] = before + 1
        state["last_forge"] = {"type": type, "kind": "regen", "summary": "锻造成功", "at": stamp}
        return {
            "kind": "regen",
            "type": type,
            "forge_count_before": before,
            "forge_count_after": before + 1,
            "fail_chance": 0.0,
            "quality_probs": {},
            "quality_before": item["quality"],
            "quality_after": item["quality"],
            "item_id": item["id"],
            "removed_item_id": None,
            "summary": "锻造成功",
            "changes": [],
        }

    def _read_json(data_dir, filename):
        base = (
            Path(data_dir)
            if data_dir is not None
            else Path(__file__).resolve().parents[1] / "data"
        )
        try:
            return json.loads((base / filename).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def load_catalog(data_dir=None):
        return _read_json(data_dir, "equipment_catalog.json") or {}

    def load_skills(data_dir=None):
        raw = _read_json(data_dir, "equipment_skills.json")
        if isinstance(raw, list):
            return {
                entry.get("id"): entry
                for entry in raw
                if isinstance(entry, dict)
            }
        return {}

    def load_skill_defs(data_dir=None):
        raw = _read_json(data_dir, "equipment_skill_defs.json")
        return raw if isinstance(raw, dict) else {}

    stub = types.ModuleType("battle_arena.equipment")
    stub.empty_state = empty_state
    stub.normalize_state = normalize_state
    stub.forge = forge
    stub.load_catalog = load_catalog
    stub.load_skills = load_skills
    stub.load_skill_defs = load_skill_defs
    sys.modules["battle_arena.equipment"] = stub
    import battle_arena as _package

    _package.equipment = stub


_install_equipment_stub()

from battle_arena import equipment, equipment_data  # noqa: E402
from battle_arena.config import ConfigError  # noqa: E402

EQUIP_TYPES = ("weapon", "armor", "mount", "treasure")


def weapon_item(item_id: str, *, holder: str | None = None, kind: str = "weapon") -> dict:
    return {
        "id": item_id,
        "name": "长刀",
        "type": kind,
        "quality": "common",
        "attributes": {"attack": 2.5},
        "skills": [],
        "forge_count": 1,
        "holder": holder,
        "created_at": "2026-12-26T00:00:00",
    }


def make_state(items: dict | None = None, **overrides) -> dict:
    state = {
        "schema_version": 1,
        "seq": len(items or {}),
        "items": items or {},
        "forge_slots": {kind: None for kind in EQUIP_TYPES},
        "last_forge": None,
    }
    state.update(overrides)
    return state


def stuffed_state(*, slot_value: str | None = None) -> dict:
    """300 件武器塞满库；可选地让 weapon 锻造位指向其中一件。"""

    items = {
        f"e{i:06d}": weapon_item(f"e{i:06d}") for i in range(1, 301)
    }
    return make_state(items, seq=300, forge_slots={"weapon": slot_value, "armor": None, "mount": None, "treasure": None})


def forge_catalog() -> dict:
    """§4.2 的 weapon 子集（forge 段完整），供 equipment.forge 使用。"""

    return {
        "schema_version": 1,
        "types": [
            {
                "id": "weapon",
                "label": "武器",
                "glyph": "武",
                "attribute_pool": ["attack", "defense", "intelligence", "politics"],
            }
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
            "legendary_change": {
                "up": [0.1, 0.3],
                "flat": [-0.1, 0.1],
                "down": [-0.3, -0.1],
                "weights": [20, 30, 50],
            },
            "legendary_skill_change": {"lose": 10, "keep": 70, "same_tier": 15, "upgrade_or_gain": 5},
        },
        "names": {
            "weapon": {
                "common": ["长刀", "铁枪"],
                "refined": ["精铁剑"],
                "superior": ["双铁戟"],
                "legendary": ["丈八蛇矛"],
            }
        },
    }


def forge_skills() -> dict:
    return {
        "eq_man_li": {
            "id": "eq_man_li",
            "name": "蛮力",
            "slot": "weapon",
            "tier": "T2",
            "category": "generic",
            "equipment": None,
            "generals": [],
            "sources": ["锻造"],
            "provisional_tier": False,
            "description": "提高8点武力",
            "effect": {"kind": "attribute", "bonus": {"attack": 8}},
            "implemented": True,
        },
        "eq_xiong_lie": {
            "id": "eq_xiong_lie",
            "name": "雄烈",
            "slot": "weapon",
            "tier": "T1",
            "category": "equipment_exclusive",
            "equipment": "丈八蛇矛",
            "generals": [],
            "sources": ["锻造", "货布商店"],
            "provisional_tier": False,
            "description": "丈八蛇矛专属，张飞装备时，战斗前2回合自身获得破阵状态",
            "effect": {"kind": "skill"},
            "implemented": False,
        },
    }


class TempDirTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.data_dir = Path(self._temp.name)


class LoadSaveTests(TempDirTests):
    def test_missing_file_loads_empty_state(self) -> None:
        state = equipment_data.load_state(data_dir=self.data_dir)
        self.assertEqual(state["seq"], 0)
        self.assertEqual(state["items"], {})
        self.assertEqual(
            state["forge_slots"], {kind: None for kind in EQUIP_TYPES}
        )
        self.assertIsNone(state["last_forge"])

    def test_save_and_load_roundtrip(self) -> None:
        items = {"e000001": weapon_item("e000001", holder="zhang_fei")}
        state = make_state(items, seq=1, forge_slots={"weapon": "e000001", "armor": None, "mount": None, "treasure": None})
        equipment_data.save_state(state, data_dir=self.data_dir)
        path = self.data_dir / "equipment_data.json"
        self.assertTrue(path.is_file())
        loaded = equipment_data.load_state(data_dir=self.data_dir)
        self.assertEqual(loaded["items"], state["items"])
        self.assertEqual(loaded["seq"], 1)
        self.assertEqual(loaded["forge_slots"]["weapon"], "e000001")
        holder = loaded["items"]["e000001"]["holder"]
        self.assertEqual(holder, "zhang_fei")

    def test_empty_state_roundtrip(self) -> None:
        equipment_data.save_state(
            equipment_data.load_state(data_dir=self.data_dir),
            data_dir=self.data_dir,
        )
        loaded = equipment_data.load_state(data_dir=self.data_dir)
        self.assertEqual(loaded["items"], {})
        self.assertEqual(loaded["seq"], 0)

    def test_corrupt_file_loads_empty_state(self) -> None:
        path = self.data_dir / "equipment_data.json"
        path.write_text("{not valid json", encoding="utf-8")
        state = equipment_data.load_state(data_dir=self.data_dir)
        self.assertEqual(state["items"], {})
        self.assertEqual(state["seq"], 0)
        # 合法 JSON 但不是对象，同样按空库处理。
        path.write_text("[]", encoding="utf-8")
        state = equipment_data.load_state(data_dir=self.data_dir)
        self.assertEqual(state["items"], {})

    def test_atomic_write_keeps_file_valid(self) -> None:
        first = make_state({"e000001": weapon_item("e000001")}, seq=1)
        equipment_data.save_state(first, data_dir=self.data_dir)
        second = make_state(
            {
                "e000001": weapon_item("e000001"),
                "e000002": weapon_item("e000002"),
            },
            seq=2,
        )
        equipment_data.save_state(second, data_dir=self.data_dir)
        path = self.data_dir / "equipment_data.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(sorted(document["items"]), ["e000001", "e000002"])
        # 原子替换完成后不留临时文件，只留进程间写锁文件。
        self.assertEqual(list(self.data_dir.glob("*.tmp")), [])
        self.assertEqual(
            list(self.data_dir.glob(".*.tmp")),
            [],
        )
        self.assertTrue((self.data_dir / "equipment_data.json.lock").is_file())


class NormalizeTests(TempDirTests):
    def test_normalize_drops_dirty_data(self) -> None:
        raw = {
            "schema_version": 1,
            "seq": 3,
            "junk_top": True,
            "items": {
                "e000001": {
                    **weapon_item("e000001"),
                    "junk_field": 1,
                },
                "e000002": {**weapon_item("e000002"), "type": "potion"},
                "e000003": {**weapon_item("e000003"), "quality": "epic"},
                "broken": "not-a-dict",
            },
            "forge_slots": {"weapon": "e999999"},
            "last_forge": {
                "type": "weapon",
                "kind": "first",
                "summary": "锻造成功：获得凡品「长刀」",
                "at": "2026-12-26T00:00:00",
            },
            "junk_slots": {"weapon": "e000001"},
        }
        normalized = equipment.normalize_state(raw)
        self.assertNotIn("junk_top", normalized)
        self.assertNotIn("junk_slots", normalized)
        self.assertEqual(sorted(normalized["items"]), ["e000001"])
        self.assertNotIn("junk_field", normalized["items"]["e000001"])
        self.assertIsNone(normalized["forge_slots"]["weapon"])
        self.assertEqual(normalized["seq"], 3)
        self.assertEqual(normalized["last_forge"]["kind"], "first")

    def test_normalize_empty_object_is_empty_state(self) -> None:
        normalized = equipment.normalize_state({})
        self.assertEqual(normalized["seq"], 0)
        self.assertEqual(normalized["items"], {})
        self.assertEqual(
            normalized["forge_slots"], {kind: None for kind in EQUIP_TYPES}
        )
        self.assertIsNone(normalized["last_forge"])

    def test_normalize_nulls_invalid_holder(self) -> None:
        raw = {
            "schema_version": 1,
            "seq": 1,
            "items": {**{"e000001": {**weapon_item("e000001"), "holder": 123}}},
        }
        normalized = equipment.normalize_state(raw)
        self.assertIsNone(normalized["items"]["e000001"]["holder"])


class HoldersPayloadTests(unittest.TestCase):
    def test_holders_map_groups_by_general(self) -> None:
        items = {
            "e000001": weapon_item("e000001", holder="zhang_fei"),
            "e000002": weapon_item("e000002", holder="zhang_fei", kind="armor"),
            "e000003": weapon_item("e000003", holder="guan_yu", kind="mount"),
            "e000004": weapon_item("e000004"),
        }
        holders = equipment_data.holders_map(make_state(items))
        self.assertEqual(
            holders,
            {
                "guan_yu": {"weapon": None, "armor": None, "mount": "e000003", "treasure": None},
                "zhang_fei": {"weapon": "e000001", "armor": "e000002", "mount": None, "treasure": None},
            },
        )

    def test_holders_map_filters_by_public_generals(self) -> None:
        items = {
            "e000001": weapon_item("e000001", holder="zhang_fei"),
            "e000002": weapon_item("e000002", holder="ghost_uid", kind="armor"),
        }
        holders = equipment_data.holders_map(
            make_state(items), public_generals={"zhang_fei"}
        )
        self.assertEqual(
            holders,
            {"zhang_fei": {"weapon": "e000001", "armor": None, "mount": None, "treasure": None}},
        )

    def test_public_payload_contract(self) -> None:
        items = {
            "e000002": weapon_item("e000002", holder="guan_yu", kind="armor"),
            "e000001": weapon_item("e000001"),
        }
        state = make_state(
            items,
            seq=2,
            forge_slots={"weapon": "e000001", "armor": None, "mount": None, "treasure": None},
            last_forge={"type": "weapon", "kind": "first", "summary": "s", "at": "t"},
        )
        catalog = {"types": [{"id": "weapon"}], "attributes": [], "qualities": [], "names": {"weapon": {}}}
        payload = equipment_data.public_payload(
            state, catalog=catalog, skills=forge_skills()
        )
        # items 按 seq 升序（无 seq 字段时按 id 序号）。
        self.assertEqual(
            [item["id"] for item in payload["items"]], ["e000001", "e000002"]
        )
        self.assertEqual(
            payload["holders"],
            {"guan_yu": {"weapon": None, "armor": "e000002", "mount": None, "treasure": None}},
        )
        self.assertEqual(payload["forge_slots"]["weapon"], "e000001")
        self.assertEqual(payload["last_forge"]["kind"], "first")
        self.assertEqual(payload["capacity"], 300)
        self.assertEqual(payload["catalog"]["types"], [{"id": "weapon"}])
        self.assertEqual(
            sorted(payload["catalog"]["skills"]),
            ["eq_man_li", "eq_xiong_lie"],
        )
        self.assertEqual(
            set(payload["catalog"]["skills"]["eq_man_li"]),
            {"name", "slot", "tier", "category", "description", "implemented", "effect"},
        )
        self.assertTrue(payload["catalog"]["skills"]["eq_man_li"]["implemented"])

    def test_public_payload_without_catalog_still_complete(self) -> None:
        payload = equipment_data.public_payload(make_state())
        self.assertEqual(payload["items"], [])
        self.assertEqual(payload["holders"], {})
        self.assertEqual(payload["capacity"], 300)
        self.assertEqual(
            set(payload["catalog"]),
            {"types", "attributes", "qualities", "names", "skills"},
        )


class OperationTests(TempDirTests):
    def test_forge_first_success(self) -> None:
        state = make_state()
        outcome, uids = equipment_data.forge(
            state,
            "weapon",
            rng=random.Random(1),
            catalog=forge_catalog(),
            skills=forge_skills(),
        )
        self.assertEqual(outcome["kind"], "first")
        self.assertEqual(uids, [])
        self.assertEqual(len(state["items"]), 1)
        item_id = state["forge_slots"]["weapon"]
        self.assertIn(item_id, state["items"])
        self.assertEqual(state["items"][item_id]["forge_count"], 1)
        self.assertIsNone(state["items"][item_id]["holder"])

    def test_forge_rejects_unknown_type(self) -> None:
        with self.assertRaises(ConfigError) as caught:
            equipment_data.forge(
                make_state(), "potion", catalog=forge_catalog(), skills=forge_skills()
            )
        self.assertEqual(str(caught.exception.args[0]), "锻造位类型无效")

    def test_forge_full_capacity_blocks_first_but_allows_reforge(self) -> None:
        state = stuffed_state()
        with self.assertRaises(ConfigError) as caught:
            equipment_data.forge(
                state,
                "weapon",
                rng=random.Random(1),
                catalog=forge_catalog(),
                skills=forge_skills(),
            )
        self.assertEqual(
            str(caught.exception.args[0]),
            "库藏已满（300/300），请先丢弃装备",
        )
        # 重锻已有装备不新增件数，不受容量限制。
        state = stuffed_state(slot_value="e000001")
        outcome, uids = equipment_data.forge(
            state,
            "weapon",
            rng=random.Random(1),
            catalog=forge_catalog(),
            skills=forge_skills(),
        )
        self.assertIn(outcome["kind"], ("fail", "regen", "legendary_reroll"))
        self.assertEqual(uids, [])
        self.assertLessEqual(len(state["items"]), 300)
        if outcome["kind"] == "fail":
            self.assertEqual(len(state["items"]), 299)
            self.assertIsNone(state["forge_slots"]["weapon"])
        else:
            self.assertEqual(len(state["items"]), 300)
            self.assertEqual(state["forge_slots"]["weapon"], outcome["item_id"])

    def test_set_forge_slot_place_and_release(self) -> None:
        items = {"e000001": weapon_item("e000001")}
        state = make_state(items)
        self.assertEqual(equipment_data.set_forge_slot(state, "weapon", "e000001"), [])
        self.assertEqual(state["forge_slots"]["weapon"], "e000001")
        self.assertEqual(equipment_data.set_forge_slot(state, "weapon", None), [])
        self.assertIsNone(state["forge_slots"]["weapon"])

    def test_set_forge_slot_moves_item_between_slots(self) -> None:
        items = {"e000001": weapon_item("e000001", kind="weapon")}
        state = make_state(items)
        equipment_data.set_forge_slot(state, "weapon", "e000001")
        equipment_data.set_forge_slot(state, "armor", "e000001")
        self.assertIsNone(state["forge_slots"]["weapon"])
        self.assertEqual(state["forge_slots"]["armor"], "e000001")

    def test_set_forge_slot_errors(self) -> None:
        state = make_state({"e000001": weapon_item("e000001")})
        with self.assertRaises(ConfigError) as caught:
            equipment_data.set_forge_slot(state, "potion", "e000001")
        self.assertEqual(str(caught.exception.args[0]), "锻造位类型无效")
        with self.assertRaises(ConfigError) as caught:
            equipment_data.set_forge_slot(state, "weapon", "e999999")
        self.assertEqual(str(caught.exception.args[0]), "装备不存在")

    def test_equip_wears_and_reports_uid(self) -> None:
        items = {"e000001": weapon_item("e000001")}
        state = make_state(items)
        uids = equipment_data.equip(state, "e000001", "zhang_fei")
        self.assertEqual(uids, ["zhang_fei"])
        self.assertEqual(state["items"]["e000001"]["holder"], "zhang_fei")

    def test_equip_auto_unequips_same_type_and_previous_holder(self) -> None:
        items = {
            "e000001": weapon_item("e000001", holder="zhang_fei"),
            "e000002": weapon_item("e000002", holder="guan_yu"),
        }
        state = make_state(items, seq=2)
        uids = equipment_data.equip(state, "e000002", "zhang_fei")
        # 张飞换下旧武器、关羽被顶替：两人都受影响。
        self.assertEqual(uids, ["guan_yu", "zhang_fei"])
        self.assertIsNone(state["items"]["e000001"]["holder"])
        self.assertEqual(state["items"]["e000002"]["holder"], "zhang_fei")
        # 不同类型的旧装备不受影响。
        items = {
            "e000001": weapon_item("e000001", holder="zhang_fei"),
            "e000002": weapon_item("e000002", kind="armor"),
        }
        state = make_state(items, seq=2)
        uids = equipment_data.equip(state, "e000002", "zhang_fei")
        self.assertEqual(uids, ["zhang_fei"])
        self.assertEqual(state["items"]["e000001"]["holder"], "zhang_fei")
        self.assertEqual(state["items"]["e000002"]["holder"], "zhang_fei")

    def test_equip_errors(self) -> None:
        state = make_state({"e000001": weapon_item("e000001")})
        with self.assertRaises(ConfigError) as caught:
            equipment_data.equip(state, "e999999", "zhang_fei")
        self.assertEqual(str(caught.exception.args[0]), "装备不存在")
        with self.assertRaises(ConfigError) as caught:
            equipment_data.equip(state, "e000001", "ghost_uid", generals={"zhang_fei"})
        self.assertEqual(str(caught.exception.args[0]), "武将不存在")

    def test_unequip(self) -> None:
        items = {"e000001": weapon_item("e000001", holder="zhang_fei")}
        state = make_state(items)
        self.assertEqual(equipment_data.unequip(state, "e000001"), ["zhang_fei"])
        self.assertIsNone(state["items"]["e000001"]["holder"])
        self.assertEqual(equipment_data.unequip(state, "e000001"), [])
        with self.assertRaises(ConfigError) as caught:
            equipment_data.unequip(state, "e999999")
        self.assertEqual(str(caught.exception.args[0]), "装备不存在")

    def test_discard_clears_holder_and_forge_slot(self) -> None:
        items = {"e000001": weapon_item("e000001", holder="zhang_fei")}
        state = make_state(
            items,
            seq=1,
            forge_slots={"weapon": "e000001", "armor": None, "mount": None, "treasure": None},
        )
        uids = equipment_data.discard(state, "e000001")
        self.assertEqual(uids, ["zhang_fei"])
        self.assertNotIn("e000001", state["items"])
        self.assertIsNone(state["forge_slots"]["weapon"])

    def test_discard_errors(self) -> None:
        state = make_state({"e000001": weapon_item("e000001")})
        with self.assertRaises(ConfigError) as caught:
            equipment_data.discard(state, "e999999")
        self.assertEqual(str(caught.exception.args[0]), "装备不存在")


if __name__ == "__main__":
    unittest.main()

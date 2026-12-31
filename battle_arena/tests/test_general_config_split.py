# -*- coding:utf-8 -*-
"""通用武将配置二次分离（v4.98，2026-12-13 用户裁决）。

- ``general_config.json``（随库/更新包）：仅元数据（GENERAL_META_KEYS）；
- ``general_data.json``（纯本地，.gitignore）：对战状态（等级/进阶/加点/
  典藏/动态/兵种/宝物/自带选择）+ 展示立绘地址 image（v5.41 迁入本地，
  在线更新覆盖 config 不再影响立绘展示）；
- ``test_team_config.json``（随库）：测试阵容条目（``__team`` uid 整条）；
- 新武将（config 有、data 无）：1 级裸将兜底（裁决 3）；六维不落盘、
  merge 时按 base+growth×(级−1)+加点 现算（裁决 4）。

数据：全部走 data/ 的临时副本（copytree），不读写真实配置。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from battle_arena.config import ConfigError
from battle_arena.general_progression import (
    GENERAL_CONFIG_FILE,
    GENERAL_DATA_FILE,
    TEST_TEAM_CONFIG_FILE,
    load_general_configs,
)
from battle_arena.web_data import (
    DATA_DIR,
    _set_general_image,
    build_catalog,
    create_general,
    set_skin_flag,
    set_troop_treasure,
    update_general_config,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SPLIT_TOOL = PROJECT_ROOT / "tools" / "split_general_config.py"

# 1x1 白色 PNG（最小合法图片，立绘用例用）。
_PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNg"
    "YGBgAAAABQABh6FO1AAAAABJRU5ErkJggg=="
)


def _read(path: Path, key: str) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    return document.get(key) or {}


class _SplitTestBase(unittest.TestCase):
    """共用：data/ 临时副本（temp 挂 addCleanup，绝不依赖真实配置）。"""

    def _copy_data(self) -> Path:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        data_dir = Path(temp.name) / "data"
        shutil.copytree(DATA_DIR, data_dir)
        return data_dir


class LoadMergeTests(_SplitTestBase):
    """读取合并：config 元数据 + data 对战状态 + team 整条。"""

    def test_load_merges_meta_and_data(self) -> None:
        data_dir = self._copy_data()
        merged = load_general_configs(data_dir)
        entry = merged["sp_ma_chao"]
        # 对战状态来自 data 文件
        self.assertEqual(entry["level"], 50)
        self.assertEqual(entry["troop_type"], "SPEAR")
        # v5.41：image 归本地 data 文件（随库 config 不再携带）
        self.assertEqual(entry["image"], "/api/portrait?file=SP马超-典藏.png")
        # 元数据来自 config 文件
        self.assertEqual(entry["source_title"], "皇马枪对富贵骑")

    def test_load_includes_team_entries_whole(self) -> None:
        data_dir = self._copy_data()
        merged = load_general_configs(data_dir)
        entry = merged["xiliang_vs_baima__team1_2"]
        self.assertEqual(entry["level"], 50)
        self.assertEqual(entry["troops"], 800)
        self.assertEqual(entry["position"], "DEPUTY_2")

    def test_meta_only_general_falls_back_to_level_one(self) -> None:
        """config 有、data 无（更新包带来的新武将）→ 1 级裸将兜底（裁决 3）。"""
        data_dir = self._copy_data()
        (data_dir / GENERAL_DATA_FILE).unlink()
        # v5.41：image 归本地 data——data 缺失时读侧给兜底值 None（config
        # 不再有 image，读侧对随库残留键也忽略），展示层按本机状态推导。
        raw = load_general_configs(data_dir)["sp_ma_chao"]
        self.assertIsNone(raw["image"])
        catalog = build_catalog(data_dir)
        entry = catalog.generals_by_uid["sp_ma_chao"]
        self.assertEqual(entry["level"], 1)
        self.assertEqual(entry["advancement"], 0)
        self.assertEqual(entry["allocated_attributes"]["attack"], 0)
        self.assertFalse(entry["collection_skin"])
        self.assertFalse(entry["dynamic_skin"])
        self.assertIsNone(entry["troop_type"])
        self.assertIsNone(entry["troop_treasure"])
        # 典藏未点亮 → 推导默认展示 = 原皮立绘（data/立绘/SP马超.png 存在）
        self.assertEqual(entry["image"], "/api/portrait?file=SP马超.png")
        # 六维 = 1 级裸将 = 基础属性（裁决 4：读取时现算）
        self.assertEqual(entry["total_attributes"]["attack"], 120.0)

    def test_total_attributes_recomputed_from_library(self) -> None:
        """改库 base_attributes 后六维立即变化（不依赖再动加点刷新）。"""
        data_dir = self._copy_data()
        generals_path = data_dir / "generals.json"
        document = json.loads(generals_path.read_text(encoding="utf-8"))
        document["general_library"]["sp_ma_chao"]["base_attributes"]["attack"] = 200.0
        generals_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        catalog = build_catalog(data_dir)
        entry = catalog.generals_by_uid["sp_ma_chao"]
        # 50 级：200 + 2.3×49 + 加点 93 = 405.7（加点来自 data，不受库改动影响）
        self.assertEqual(entry["total_attributes"]["attack"], 405.7)


class WriteSplitTests(_SplitTestBase):
    """写入分流：对战字段只落 data，元数据只落 config。"""

    def test_update_general_config_writes_data_only(self) -> None:
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        # 等级只增：先重置到 1 级确定起点，再升到 30。
        catalog, _ = update_general_config(
            {"uid": "sp_ma_chao", "reset": True}, catalog=catalog
        )
        catalog, updated = update_general_config(
            {"uid": "sp_ma_chao", "level": 30, "allocated_attributes": {"attack": 10}},
            catalog=catalog,
        )
        self.assertEqual(updated["level"], 30)
        data_entry = _read(data_dir / GENERAL_DATA_FILE, "general_data")["sp_ma_chao"]
        self.assertEqual(data_entry["level"], 30)
        self.assertEqual(data_entry["allocated_attributes"]["attack"], 10)
        meta_entry = _read(data_dir / GENERAL_CONFIG_FILE, "general_configs")["sp_ma_chao"]
        self.assertNotIn("level", meta_entry)
        self.assertNotIn("allocated_attributes", meta_entry)
        # v5.41：image 归本地 data 半边（随库 config 条目不再携带）
        self.assertIn("image", data_entry)
        self.assertNotIn("image", meta_entry)

    def test_update_general_config_skips_unchanged_team_file(self) -> None:
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        team_path = data_dir / TEST_TEAM_CONFIG_FILE
        before_bytes = team_path.read_bytes()
        before_mtime = team_path.stat().st_mtime_ns
        # Windows 下目标被读取句柄占用时 replace 会 WinError 5；未变化文件必须跳过重写。
        with team_path.open("rb"):
            catalog, updated = update_general_config(
                {"uid": "sp_ma_chao", "troops": 6543}, catalog=catalog
            )
            set_skin_flag(
                {"uid": "sp_ma_chao", "flag": "dynamic"}, catalog=catalog
            )
        self.assertEqual(updated["troops"], 6543)
        self.assertTrue(
            _read(data_dir / GENERAL_DATA_FILE, "general_data")[
                "sp_ma_chao"
            ]["dynamic_skin"]
        )
        self.assertEqual(team_path.read_bytes(), before_bytes)
        self.assertEqual(team_path.stat().st_mtime_ns, before_mtime)

    def test_set_skin_flag_writes_data_only(self) -> None:
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        set_skin_flag({"uid": "sp_ma_chao", "flag": "dynamic"}, catalog=catalog)
        data_entry = _read(data_dir / GENERAL_DATA_FILE, "general_data")["sp_ma_chao"]
        self.assertTrue(data_entry["dynamic_skin"])
        meta_entry = _read(data_dir / GENERAL_CONFIG_FILE, "general_configs")["sp_ma_chao"]
        self.assertNotIn("dynamic_skin", meta_entry)

    def test_troop_treasure_writes_data_only(self) -> None:
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        # 甘宁骑 A → S（真实数据起点无宝物；副本起点由调用保证）
        set_troop_treasure(
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 0},
            catalog=catalog,
        )
        data_entry = _read(data_dir / GENERAL_DATA_FILE, "general_data")["gan_ning"]
        self.assertEqual(data_entry["troop_treasure"], "CAVALRY")
        meta_entry = _read(data_dir / GENERAL_CONFIG_FILE, "general_configs")["gan_ning"]
        self.assertNotIn("troop_treasure", meta_entry)

    def test_set_general_image_writes_data_only(self) -> None:
        """v5.41：切立绘只写本地 data；随库 config 条目字节不变。"""
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        before_meta = (data_dir / GENERAL_CONFIG_FILE).read_bytes()
        updated = _set_general_image(catalog, "sp_ma_chao", "/api/portrait?file=新.png")
        self.assertEqual(updated["image"], "/api/portrait?file=新.png")
        data_entry = _read(data_dir / GENERAL_DATA_FILE, "general_data")["sp_ma_chao"]
        self.assertEqual(data_entry["image"], "/api/portrait?file=新.png")
        meta_entry = _read(data_dir / GENERAL_CONFIG_FILE, "general_configs")["sp_ma_chao"]
        self.assertNotIn("image", meta_entry)
        # config 文件未被本次写入改动（字节不变）
        self.assertEqual(before_meta, (data_dir / GENERAL_CONFIG_FILE).read_bytes())

    def test_create_general_splits_meta_and_battle(self) -> None:
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        general = {
            "id": "split_demo_general",
            "name": "拆分演示",
            "position": "COMMANDER",
            "base_attributes": {"attack": 100, "defense": 100, "speed": 100,
                                "intelligence": 100, "charisma": 100, "politics": 100},
            "growth": {"attack": 1, "defense": 1, "speed": 1,
                       "intelligence": 1, "charisma": 1, "politics": 1},
            "aptitudes": {"CAVALRY": "A"},
            "command_cost": 5,
            "faction": "群",
            "star": 5,
        }
        config = {"level": 50, "troops": 8000}
        new_catalog, created = create_general(
            {
                "destination": "test",
                "general": general,
                "skill": {"id": "split_demo_skill", "name": "演示",
                          "type": "PASSIVE", "target": "SELF",
                          "actions": [{"type": "recovery", "amount": 1}]},
                "skill_config": {"description": "演示", "tags": {
                    "effect": ["恢复"], "damage_type": [], "target": ["友军"],
                    "scope": ["单体"]}},
                "general_config": config,
            },
            catalog=catalog,
        )
        self.assertEqual(created["uid"], "split_demo_general")
        data_entry = _read(data_dir / GENERAL_DATA_FILE, "general_data")["split_demo_general"]
        self.assertEqual(data_entry["level"], 50)
        self.assertEqual(data_entry["troops"], 8000)
        meta_entry = _read(data_dir / GENERAL_CONFIG_FILE, "general_configs")["split_demo_general"]
        # config 半边没有任何对战字段（普通创建未携带元数据键时为空条目）
        self.assertNotIn("level", meta_entry)
        self.assertNotIn("troops", meta_entry)
        self.assertNotIn("total_attributes", meta_entry)

    def test_team_entries_stay_whole_after_write(self) -> None:
        """写分流后 team 条目整体留在 team 文件（不进 config/data）。"""
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        update_general_config(
            {"uid": "sp_ma_chao", "reset": True}, catalog=catalog
        )
        update_general_config(
            {"uid": "sp_ma_chao", "level": 20}, catalog=catalog
        )
        teams = _read(data_dir / TEST_TEAM_CONFIG_FILE, "team_configs")
        self.assertIn("xiliang_vs_baima__team1_2", teams)
        self.assertNotIn(
            "xiliang_vs_baima__team1_2",
            _read(data_dir / GENERAL_CONFIG_FILE, "general_configs"),
        )
        self.assertNotIn(
            "xiliang_vs_baima__team1_2",
            _read(data_dir / GENERAL_DATA_FILE, "general_data"),
        )

    def test_update_general_config_adjusts_troops_and_persists(self) -> None:
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        catalog, updated = update_general_config(
            {"uid": "sp_ma_chao", "troops": 6400}, catalog=catalog
        )
        self.assertEqual(updated["troops"], 6400)
        catalog, updated = update_general_config(
            {"uid": "sp_ma_chao", "troops": 3200}, catalog=catalog
        )
        self.assertEqual(updated["troops"], 3200)
        data_entry = _read(data_dir / GENERAL_DATA_FILE, "general_data")["sp_ma_chao"]
        self.assertEqual(data_entry["troops"], 3200)
        meta_entry = _read(data_dir / GENERAL_CONFIG_FILE, "general_configs")["sp_ma_chao"]
        self.assertNotIn("troops", meta_entry)

    def test_update_general_config_troops_default_and_reset(self) -> None:
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        catalog, _ = update_general_config(
            {"uid": "sp_ma_chao", "troops": 4321}, catalog=catalog
        )
        catalog, updated = update_general_config(
            {"uid": "sp_ma_chao"}, catalog=catalog
        )
        self.assertEqual(updated["troops"], 4321)
        # reset 的既有口径不变：即使请求夹带 troops，也继续保留原兵力。
        _, reset = update_general_config(
            {"uid": "sp_ma_chao", "reset": True, "troops": 9999}, catalog=catalog
        )
        self.assertEqual(reset["troops"], 4321)

    def test_update_general_config_troops_bounds_and_validation(self) -> None:
        data_dir = self._copy_data()
        catalog = build_catalog(data_dir)
        catalog, updated = update_general_config(
            {"uid": "sp_ma_chao", "troops": 1}, catalog=catalog
        )
        self.assertEqual(updated["troops"], 1)
        catalog, updated = update_general_config(
            {"uid": "sp_ma_chao", "troops": 10000}, catalog=catalog
        )
        self.assertEqual(updated["troops"], 10000)
        for invalid in (0, 10001, 1.5, "bad"):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ConfigError, "troops"):
                    update_general_config(
                        {"uid": "sp_ma_chao", "troops": invalid}, catalog=catalog
                    )


class SplitToolTests(_SplitTestBase):
    """迁移工具幂等：对旧格式副本连跑两次，结果逐字节一致。"""

    def _md5(self, path: Path) -> str:
        return hashlib.md5(path.read_bytes()).hexdigest()

    def test_split_tool_idempotent(self) -> None:
        data_dir = self._copy_data()
        # 副本当前已是拆分后格式；先还原成旧单文件格式（把 data 并回
        # config，删两文件），模拟迁移前的现场。
        meta_doc = json.loads(
            (data_dir / GENERAL_CONFIG_FILE).read_text(encoding="utf-8")
        )
        data_doc = json.loads(
            (data_dir / GENERAL_DATA_FILE).read_text(encoding="utf-8")
        )
        team_doc = json.loads(
            (data_dir / TEST_TEAM_CONFIG_FILE).read_text(encoding="utf-8")
        )
        legacy: dict[str, dict] = {}
        for uid, entry in meta_doc["general_configs"].items():
            legacy[uid] = {
                **entry,
                **data_doc["general_data"].get(uid, {}),
            }
        legacy.update(team_doc["team_configs"])
        # 回填旧快照列（迁移丢弃正式武将快照、team 条目原样保留——
        # team 的 total_attributes 本来就有真实值，不覆盖）。
        for uid, entry in legacy.items():
            if "level" in entry and uid not in team_doc["team_configs"]:
                entry["total_attributes"] = {"attack": 0.0}
        (data_dir / GENERAL_CONFIG_FILE).write_text(
            json.dumps(
                {"schema_version": 1, "general_configs": legacy},
                ensure_ascii=False, indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        (data_dir / GENERAL_DATA_FILE).unlink()
        (data_dir / TEST_TEAM_CONFIG_FILE).unlink()

        env = dict(os.environ)
        for _ in range(2):
            result = subprocess.run(
                [sys.executable, "-X", "utf8", str(SPLIT_TOOL),
                 "--data-dir", str(data_dir)],
                capture_output=True, text=True, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

        self.assertEqual(
            self._md5(data_dir / GENERAL_CONFIG_FILE),
            self._md5(PROJECT_ROOT / "data" / GENERAL_CONFIG_FILE),
        )
        self.assertEqual(
            self._md5(data_dir / GENERAL_DATA_FILE),
            self._md5(PROJECT_ROOT / "data" / GENERAL_DATA_FILE),
        )
        self.assertEqual(
            self._md5(data_dir / TEST_TEAM_CONFIG_FILE),
            self._md5(PROJECT_ROOT / "data" / TEST_TEAM_CONFIG_FILE),
        )


if __name__ == "__main__":
    unittest.main()

# -*- coding:utf-8 -*-
"""APK 壳热更新管线（battle_arena/app_update.py，v4.99 计划 §2.3）。

纯本地测试（不碰网络）：造假 code root 与两种结构的更新包，断言——
- apply_from_zip：平面包（make_zip.py 产物）与 codeload 层级包（GitHub 下载）都成功；
- 保护清单：general_data.json / .ai_settings.json 整文件保留本地版；
  data/立绘/ 合并不删除（本地独有的保留、zip 新增的进入、zip 同名的以 zip 为准）；
- 坏包：静态校验失败 → UpdateError 且原 code 原封不动；
- rollback_if_broken：code 损坏时从 backup 恢复；
- zip 中文文件名无 UTF-8 标志时的 cp437→utf-8 修复。
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path

from battle_arena import app_update


def _make_code_root(base: Path, *, with_local: bool = True) -> Path:
    code = base / "code"
    pkg = code / "battle_arena"
    pkg.mkdir(parents=True)
    (code / "sgs_v2").mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (code / "sgs_v2" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "web_server.py").write_text("# 旧版", encoding="utf-8")
    # data/ 与 .ai_settings.json 挂在项目根（code/ 下），与包目录 battle_arena/ 同级
    (code / "data").mkdir(exist_ok=True)
    (code / "data" / "skills.json").write_text('{"skill_library": {}}', encoding="utf-8")
    (code / "data" / "generals.json").write_text('{"general_library": {}}', encoding="utf-8")
    (code / "data" / "general_config.json").write_text(
        '{"general_configs": {}}', encoding="utf-8"
    )
    if with_local:
        (code / "data" / "general_data.json").write_text(
            '{"general_data": {"sp_ma_chao": {"level": 30}}}', encoding="utf-8"
        )
        (code / ".ai_settings.json").write_text('{"key": "local"}', encoding="utf-8")
        (code / "data" / "立绘").mkdir()
        (code / "data" / "立绘" / "手机导入.png").write_bytes(b"local-png")
    return code


def _make_zip(
    path: Path, *, codeload_layout: bool = False, team_data: str | None = None
) -> None:
    """造更新包：新 web_server、新 tracked 立绘、新战法数。"""

    # zip 根 = 项目目录内容（包 battle_arena/ 与 data/ 同级——与 make_zip.py 产物同构）
    entries = {
        "battle_arena/__init__.py": "",
        "sgs_v2/__init__.py": "",
        "battle_arena/web_server.py": "# 新版",
        "data/skills.json": '{"skill_library": {"s1": {}}}',
        "data/generals.json": '{"general_library": {}}',
        "data/general_config.json": '{"general_configs": {}}',
        "data/立绘/新武将.png": b"new-png",
        "data/立绘/手机导入.png": b"zip-version-png",
    }
    if team_data is not None:
        entries["data/team_data.json"] = team_data
    prefix = "San_simulator-main" if codeload_layout else ""
    with zipfile.ZipFile(path, "w") as zf:
        for name, content in entries.items():
            arc = f"{prefix}/{name}" if prefix else name
            if isinstance(content, str):
                zf.writestr(arc, content)
            else:
                zf.writestr(arc, content)


def _team(name: str, general_uid: str, *, team_id: str | None = None) -> dict:
    return {
        "team_id": team_id or str(uuid.uuid4()),
        "name": name,
        "team_troop_type": "SHIELD",
        "slots": [
            {
                "general_uid": general_uid,
                "troops": 3000,
                "troop_type": "SHIELD",
                "inherent_skill_uid": "missing_inherent_skill",
                "carried_skill_uids": ["missing_carried_skill", None],
            },
            None,
            None,
        ],
    }


def _teams_json(*entries: dict) -> str:
    return json.dumps(
        {
            "schema_version": 1,
            "teams": {entry["team_id"]: entry for entry in entries},
        },
        ensure_ascii=False,
    )


def _read_teams(code: Path) -> list[dict]:
    document = json.loads(
        (code / "data" / "team_data.json").read_text(encoding="utf-8")
    )
    return list(document["teams"].values())


class ApplyFromZipTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)
        self.zip_path = self.base / "update.zip"
        _make_zip(self.zip_path)

    def tearDown(self) -> None:
        self._temp.cleanup()

    def _pkg(self) -> Path:
        return self.code

    def test_flat_zip_applies_and_protects_local_state(self) -> None:
        result = app_update.apply_from_zip(self.zip_path, self.code)
        self.assertTrue(result["ok"])
        self.assertTrue(result["restart_required"])
        # 新代码上位
        self.assertEqual(
            (self._pkg() / "battle_arena" / "web_server.py").read_text(encoding="utf-8"),
            "# 新版",
        )
        self.assertEqual(
            json.loads((self._pkg() / "data" / "skills.json").read_text(encoding="utf-8"))
            ["skill_library"],
            {"s1": {}},
        )
        # 保护清单：本地对战状态与 AI 设置原样保留（zip 里没有也不被清）
        self.assertEqual(
            json.loads(
                (self._pkg() / "data" / "general_data.json").read_text(encoding="utf-8")
            )["general_data"]["sp_ma_chao"]["level"],
            30,
        )
        self.assertEqual(
            (self._pkg() / ".ai_settings.json").read_text(encoding="utf-8"),
            '{"key": "local"}',
        )
        # 立绘合并：zip 新增的进入；zip 与本地同名的以 zip 为准
        portrait = self._pkg() / "data" / "立绘"
        self.assertEqual((portrait / "新武将.png").read_bytes(), b"new-png")
        self.assertEqual(
            (portrait / "手机导入.png").read_bytes(), b"zip-version-png"
        )
        # 版本信息落盘；backup 保留一份旧版（启动失败回滚用）
        version = app_update.read_version(self.code)
        self.assertEqual(version["source"], "zip")
        self.assertIn("applied_at", version)
        self.assertTrue((self.base / "code_backup" / "battle_arena").is_dir())
        self.assertFalse((self.base / "code_staging").exists())

    def test_codeload_layout_zip(self) -> None:
        codeload_zip = self.base / "codeload.zip"
        _make_zip(codeload_zip, codeload_layout=True)
        result = app_update.apply_from_zip(codeload_zip, self.code)
        self.assertTrue(result["ok"])
        self.assertEqual(
            (self._pkg() / "battle_arena" / "web_server.py").read_text(encoding="utf-8"),
            "# 新版",
        )

    def test_bad_zip_keeps_current_code(self) -> None:
        bad = self.base / "bad.zip"
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("battle_arena/__init__.py", "")
            zf.writestr("battle_arena/web_server.py", "# x")
            zf.writestr("sgs_v2/__init__.py", "")
            zf.writestr("data/generals.json", "{}")
            zf.writestr("data/general_config.json", "{}")
            zf.writestr("data/skills.json", "{ 不是 json")
        with self.assertRaisesRegex(app_update.UpdateError, "skills.json"):
            app_update.apply_from_zip(bad, self.code)
        # 原 code 原封不动（旧代码 + 本地状态都在）
        self.assertEqual(
            (self._pkg() / "battle_arena" / "web_server.py").read_text(encoding="utf-8"),
            "# 旧版",
        )
        self.assertEqual(
            json.loads(
                (self._pkg() / "data" / "general_data.json").read_text(encoding="utf-8")
            )["general_data"]["sp_ma_chao"]["level"],
            30,
        )
        self.assertFalse((self.base / "code_backup").exists())

    def test_missing_web_server_rejected(self) -> None:
        empty = self.base / "empty.zip"
        with zipfile.ZipFile(empty, "w") as zf:
            zf.writestr("data/skills.json", "{}")
        with self.assertRaisesRegex(app_update.UpdateError, "web_server.py"):
            app_update.apply_from_zip(empty, self.code)

    def test_team_data_merges_same_names_and_both_sides_unique_entries(self) -> None:
        local_same = _team("Ｆｏｏ", "local_missing_general")
        remote_same = _team("foo", "remote_missing_general")
        local_only = _team("本机独有", "local_only_general")
        remote_only = _team("远端独有", "remote_only_general")
        (self.code / "data" / "team_data.json").write_text(
            _teams_json(local_same, local_only), encoding="utf-8"
        )
        _make_zip(
            self.zip_path, team_data=_teams_json(remote_same, remote_only)
        )

        app_update.apply_from_zip(self.zip_path, self.code)
        teams = _read_teams(self.code)
        self.assertEqual(
            [team["name"] for team in teams], ["Foo", "本机独有", "远端独有"]
        )
        self.assertEqual(teams[0]["team_id"], local_same["team_id"])
        self.assertEqual(
            teams[0]["slots"][0]["general_uid"], "local_missing_general"
        )
        self.assertEqual(
            teams[2]["slots"][0]["general_uid"], "remote_only_general"
        )
        # 合并在旧目录改名前写入 staging；backup 仍是未合并的本机原文件。
        backup_names = {
            team["name"] for team in _read_teams(self.base / "code_backup")
        }
        self.assertEqual(backup_names, {"Ｆｏｏ", "本机独有"})

    def test_team_data_missing_in_zip_preserves_local(self) -> None:
        local = _team("本机独有", "missing_general")
        (self.code / "data" / "team_data.json").write_text(
            _teams_json(local), encoding="utf-8"
        )
        app_update.apply_from_zip(self.zip_path, self.code)
        self.assertEqual([team["team_id"] for team in _read_teams(self.code)], [local["team_id"]])

    def test_team_data_missing_locally_uses_remote(self) -> None:
        remote = _team("远端独有", "missing_general")
        _make_zip(self.zip_path, team_data=_teams_json(remote))
        app_update.apply_from_zip(self.zip_path, self.code)
        self.assertEqual([team["team_id"] for team in _read_teams(self.code)], [remote["team_id"]])

    def test_broken_local_team_data_fails_before_code_rename(self) -> None:
        path = self.code / "data" / "team_data.json"
        path.write_text("{ 本机坏 JSON", encoding="utf-8")
        before = path.read_bytes()
        with self.assertRaisesRegex(app_update.UpdateError, "team_data.json"):
            app_update.apply_from_zip(self.zip_path, self.code)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(
                encoding="utf-8"
            ),
            "# 旧版",
        )
        self.assertFalse((self.base / "code_backup").exists())
        self.assertFalse((self.base / "code_staging").exists())

    def test_broken_remote_team_data_fails_before_code_rename(self) -> None:
        _make_zip(self.zip_path, team_data="{ 远端坏 JSON")
        with self.assertRaisesRegex(app_update.UpdateError, "team_data.json"):
            app_update.apply_from_zip(self.zip_path, self.code)
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(
                encoding="utf-8"
            ),
            "# 旧版",
        )
        self.assertFalse((self.base / "code_backup").exists())


class RollbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)
        self.zip_path = self.base / "update.zip"
        _make_zip(self.zip_path)

    def tearDown(self) -> None:
        self._temp.cleanup()

    def test_rollback_restores_previous_version(self) -> None:
        app_update.apply_from_zip(self.zip_path, self.code)
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(encoding="utf-8"),
            "# 新版",
        )
        # 模拟新版启动即崩：code/ 损坏（关键包文件缺失）
        shutil.rmtree(self.code / "battle_arena")
        self.assertTrue(app_update.rollback_if_broken(self.code))
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(encoding="utf-8"),
            "# 旧版",
        )
        # 本地状态随 backup 一起回来
        self.assertEqual(
            json.loads(
                (self.code / "data" / "general_data.json").read_text(encoding="utf-8")
            )["general_data"]["sp_ma_chao"]["level"],
            30,
        )

    def test_rollback_noop_without_backup(self) -> None:
        self.assertFalse(app_update.rollback_if_broken(self.code))

    def test_read_version_empty_when_fresh(self) -> None:
        self.assertEqual(app_update.read_version(self.code), {})


class MakeZipVersionTests(unittest.TestCase):
    """v5.00：make_zip.py 打包时写入 version.json（首发快照也有版本可显示）。"""

    def test_make_zip_writes_version_json(self) -> None:
        import subprocess
        import sys as _sys

        tool = (
            Path(__file__).resolve().parents[2]
            / "android" / "tools" / "make_zip.py"
        )
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "update.zip"
            result = subprocess.run(
                [_sys.executable, "-X", "utf8", str(tool), str(out)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            with zipfile.ZipFile(out) as zf:
                version = json.loads(zf.read("version.json").decode("utf-8"))
                initial_teams = json.loads(
                    zf.read("data/team_data.json").decode("utf-8")
                )
            self.assertEqual(version["source"], "initial")
            self.assertEqual(initial_teams, {"schema_version": 1, "teams": {}})
            self.assertIn("applied_at", version)
            # 当前仓库有提交历史时带短 hash
            self.assertTrue(
                version.get("commit") == "" or len(version["commit"]) >= 7
            )


class ZipNameCodecTests(unittest.TestCase):
    def test_cp437_name_repaired_to_utf8(self) -> None:
        original = "battle_arena/data/立绘/手机导入.png"
        mojibake = original.encode("utf-8").decode("cp437")
        info = zipfile.ZipInfo("placeholder")
        info.flag_bits = 0  # 无 EFS 标志
        self.assertEqual(app_update._fix_zip_name(mojibake, info), original)

    def test_flagged_name_untouched(self) -> None:
        original = "battle_arena/data/立绘/手机导入.png"
        info = zipfile.ZipInfo("placeholder")
        info.flag_bits = 0x800
        self.assertEqual(app_update._fix_zip_name(original, info), original)


if __name__ == "__main__":
    unittest.main()

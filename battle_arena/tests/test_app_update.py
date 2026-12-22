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

import hashlib
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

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

    def test_tuo_library_local_only_zip_cannot_overwrite(self) -> None:
        # v5.22：拓印库纯本地数据——zip 里带旧空库也不得覆盖本地拓印。
        (self.code / "data" / "tuo_skills.json").write_text(
            '{"skill_library": {"tuo_x": {"name": "本地拓印"}}}',
            encoding="utf-8",
        )
        (self.code / "data" / "tuo_skill_config.json").write_text(
            '{"skills": {"tuo_x": {"description": "本地"}}}',
            encoding="utf-8",
        )
        with zipfile.ZipFile(self.zip_path, "a") as zf:
            zf.writestr("data/tuo_skills.json", '{"skill_library": {}}')
            zf.writestr("data/tuo_skill_config.json", '{"skills": {}}')
        result = app_update.apply_from_zip(self.zip_path, self.code)
        self.assertTrue(result["ok"])
        self.assertIn(
            "tuo_x",
            json.loads(
                (self._pkg() / "data" / "tuo_skills.json").read_text(
                    encoding="utf-8"
                )
            )["skill_library"],
        )
        self.assertIn(
            "tuo_x",
            json.loads(
                (self._pkg() / "data" / "tuo_skill_config.json").read_text(
                    encoding="utf-8"
                )
            )["skills"],
        )

    def test_playlists_local_only_zip_cannot_overwrite(self) -> None:
        """播放列表是纯本机配置，旧 zip 中的同名文件也不得覆盖。"""
        local = (
            '{"schema_version": 1, "playlists": '
            '[{"id": "local", "title": "本机列表"}]}'
        )
        (self.code / "data" / "playlists.json").write_text(
            local, encoding="utf-8"
        )
        with zipfile.ZipFile(self.zip_path, "a") as zf:
            zf.writestr(
                "data/playlists.json",
                '{"schema_version": 1, "playlists": []}',
            )
        result = app_update.apply_from_zip(self.zip_path, self.code)
        self.assertTrue(result["ok"])
        self.assertEqual(
            (self.code / "data" / "playlists.json").read_text(encoding="utf-8"),
            local,
        )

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

    def test_music_merge_remote_priority_and_local_only_preserved(self) -> None:
        """v5.08：音乐与立绘统一共享语义——同名仓库/zip 优先，本地独有保留。"""
        music = self.code / "data" / "music"
        music.mkdir()
        (music / "本地独有.mp3").write_bytes(b"local-only")
        (music / "同名.ogg").write_bytes(b"local-same-name")
        with zipfile.ZipFile(self.zip_path, "a") as zf:
            zf.writestr("data/music/远端新增.wav", b"remote-only")
            zf.writestr("data/music/同名.ogg", b"remote-same-name")

        app_update.apply_from_zip(self.zip_path, self.code)

        music = self.code / "data" / "music"
        self.assertEqual((music / "本地独有.mp3").read_bytes(), b"local-only")
        # 同名文件不再本地优先：zip（仓库）版覆盖
        self.assertEqual((music / "同名.ogg").read_bytes(), b"remote-same-name")
        self.assertEqual((music / "远端新增.wav").read_bytes(), b"remote-only")

    def test_portrait_merge_preserves_local_only_files(self) -> None:
        """立绘共享语义：本地独有的保留，同名的 zip 版优先（与音乐一致）。"""
        (self.code / "data" / "立绘" / "仅本地.png").write_bytes(b"local-only-png")

        app_update.apply_from_zip(self.zip_path, self.code)

        portrait = self.code / "data" / "立绘"
        self.assertEqual((portrait / "仅本地.png").read_bytes(), b"local-only-png")
        self.assertEqual((portrait / "手机导入.png").read_bytes(), b"zip-version-png")
        self.assertEqual((portrait / "新武将.png").read_bytes(), b"new-png")

    def test_codeload_layout_zip(self) -> None:
        """真实 GitHub codeload 层级：仓库根 → 项目目录 battle_arena/ → 包。

        v5.06b 前的假夹具少了一层（把仓库根当项目目录），真机/克隆实测暴露。
        """
        codeload_zip = self.base / "codeload.zip"
        with zipfile.ZipFile(codeload_zip, "w") as zf:
            entries = {
                "San_simulator-main/battle_arena/battle_arena/__init__.py": "",
                "San_simulator-main/battle_arena/battle_arena/web_server.py": "# 新版",
                "San_simulator-main/battle_arena/sgs_v2/__init__.py": "",
                "San_simulator-main/battle_arena/data/skills.json": '{"skill_library": {"s1": {}}}',
                "San_simulator-main/battle_arena/data/generals.json": '{"general_library": {}}',
                "San_simulator-main/battle_arena/data/general_config.json": '{"general_configs": {}}',
                # 仓库层的无关内容：解压时应被前缀过滤跳过
                "San_simulator-main/Guide/某指南.md": "docs",
                "San_simulator-main/README.md": "readme",
            }
            for name, content in entries.items():
                zf.writestr(name, content)
        result = app_update.apply_from_zip(codeload_zip, self.code)
        self.assertTrue(result["ok"])
        self.assertEqual(
            (self._pkg() / "battle_arena" / "web_server.py").read_text(encoding="utf-8"),
            "# 新版",
        )
        # 仓库层内容不得混进项目目录
        self.assertFalse((self._pkg() / "Guide").exists())
        self.assertFalse((self._pkg() / "README.md").exists())

    def test_dir_rename_locked_falls_back_to_children_swap(self) -> None:
        """v5.06b：目录整体改名被占（WinError 32）→ 子项搬运兜底仍换码成功。

        模拟：项目目录被启动器控制台当 CWD 时 Windows 拒绝整体改名。
        """
        from unittest import mock

        real_rename = Path.rename
        calls = {"n": 0}

        def locked_dir_rename(self, target, **kwargs):
            # 只锁两次「目录整体改名」；子项搬运用 os.rename 不受影响
            calls["n"] += 1
            if calls["n"] <= 2:
                raise PermissionError(32, "另一个程序正在使用此文件")
            return real_rename(self, target, **kwargs)

        with mock.patch.object(Path, "rename", locked_dir_rename):
            result = app_update.apply_from_zip(self.zip_path, self.code)
        self.assertTrue(result["ok"])
        self.assertEqual(
            (self._pkg() / "battle_arena" / "web_server.py").read_text(encoding="utf-8"),
            "# 新版",
        )
        # 保护清单与版本照常
        self.assertEqual(
            json.loads(
                (self._pkg() / "data" / "general_data.json").read_text(encoding="utf-8")
            )["general_data"]["sp_ma_chao"]["level"],
            30,
        )
        self.assertEqual(app_update.read_version(self.code)["source"], "zip")
        # 旧目录已清空（子项全部搬走）
        leftovers = [p.name for p in self.code.rglob("*") if p.is_file() and "旧版" in p.read_text(encoding="utf-8")]
        self.assertEqual(leftovers, [])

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


class VersionCheckTests(unittest.TestCase):
    """v5.07：apply_from_github 先比版本再下载——commit 前缀匹配（7/12/40 位）
    + 开发树 git HEAD 回退与「本地领先远端」判定。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)
        self.remote = "a" * 40

    def _write_version(self, commit: str) -> None:
        (self.code / "version.json").write_text(
            json.dumps({"source": "github:x", "commit": commit}), encoding="utf-8"
        )

    def test_skip_when_version_json_commit_matches_remote(self) -> None:
        from unittest import mock

        self._write_version(self.remote[:12])
        with mock.patch.object(
            app_update, "check_github", return_value={"sha": self.remote}
        ), mock.patch.object(
            app_update,
            "_release_manifest",
            side_effect=AssertionError("already_latest 时连 manifest 也不应请求"),
        ), mock.patch.object(
            app_update,
            "download_github_zip",
            side_effect=AssertionError("版本一致时不应下载"),
        ):
            result = app_update.apply_from_github(self.code)
        self.assertTrue(result["ok"])
        self.assertTrue(result["already_latest"])
        self.assertFalse(result["restart_required"])
        # 本地 version.json 原样保留（不重写）
        self.assertEqual(app_update.read_version(self.code)["commit"], self.remote[:12])

    def test_force_bypasses_skip(self) -> None:
        from unittest import mock

        self._write_version(self.remote[:12])
        zip_path = self.base / "update.zip"
        _make_zip(zip_path)

        def fake_download(dest, repo, branch, *, progress=None, ref="", urls=None):
            shutil.copyfile(zip_path, dest)
            return Path(dest)

        with mock.patch.object(
            app_update, "check_github", return_value={"sha": self.remote}
        ), mock.patch.object(
            app_update, "_release_manifest", return_value=None
        ), mock.patch.object(
            app_update, "download_github_zip", side_effect=fake_download
        ) as mocked:
            result = app_update.apply_from_github(self.code, force=True)
        self.assertTrue(result["ok"])
        self.assertFalse(result.get("already_latest"))
        self.assertTrue(result["restart_required"])
        self.assertTrue(mocked.called)
        self.assertEqual(
            app_update.read_version(self.code)["commit"], self.remote[:12]
        )

    def test_downloads_when_commit_differs(self) -> None:
        from unittest import mock

        self._write_version("f" * 12)
        zip_path = self.base / "update.zip"
        _make_zip(zip_path)
        seen: dict[str, str] = {}

        def fake_download(dest, repo, branch, *, progress=None, ref="", urls=None):
            seen["ref"] = ref
            shutil.copyfile(zip_path, dest)
            return Path(dest)

        with mock.patch.object(
            app_update, "check_github", return_value={"sha": self.remote}
        ), mock.patch.object(
            app_update, "_release_manifest", return_value=None
        ), mock.patch.object(
            app_update, "download_github_zip", side_effect=fake_download
        ):
            result = app_update.apply_from_github(self.code)
        # manifest 未就绪时按查询时的远端 SHA 固定 codeload 包（防 main 前进混装）
        self.assertEqual(seen["ref"], self.remote)
        self.assertTrue(result["ok"])
        self.assertFalse(result.get("already_latest"))
        self.assertTrue(result["restart_required"])

    def test_up_to_date_prefix_lengths_and_case(self) -> None:
        full = "0123456789abcdef" * 2 + "01234567"  # 40 位
        # GitHub 更新后 12 位 / APK 首发快照 7 位，都按前缀匹配；大小写不敏感
        for local in (full, full[:12], full[:7], full.upper()[:7]):
            self._write_version(local)
            self.assertTrue(app_update._up_to_date(self.code, full))
        self._write_version("b" * 12)
        self.assertFalse(app_update._up_to_date(self.code, full))
        # 无 version.json 且无 .git（手机/克隆的全新安装）→ 不跳过
        (self.code / "version.json").unlink()
        self.assertFalse(app_update._up_to_date(self.code, full))

    def test_git_head_fallback_and_ahead_of_remote(self) -> None:
        from unittest import mock

        # 假 .git（文件即可——只判存在性）；手机/克隆没有 .git 走不到这里
        (self.base / ".git").write_text("", encoding="utf-8")
        local_head = "b" * 40
        remote = "a" * 40
        state = {"ancestor": True}

        def fake_run(args, **kwargs):
            self.assertEqual(args[0], "git")
            result = mock.Mock(stdout="")
            if "rev-parse" in args:
                result.returncode = 0
                result.stdout = local_head + "\n"
            elif "merge-base" in args:
                result.returncode = 0 if state["ancestor"] else 1
            return result

        with mock.patch.object(app_update.subprocess, "run", side_effect=fake_run):
            # 无 version.json → git HEAD 回退：HEAD 与远端相同 → 无需更新
            self.assertTrue(app_update._up_to_date(self.code, local_head))
            # 本地领先远端（远端是本地祖先）→ 无需更新（防旧码倒灌）
            self.assertTrue(app_update._up_to_date(self.code, remote))
            # 本地落后/分叉（远端不是祖先）→ 需要更新
            state["ancestor"] = False
            self.assertFalse(app_update._up_to_date(self.code, remote))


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
                archive_names = zf.namelist()
                version = json.loads(zf.read("version.json").decode("utf-8"))
                initial_teams = json.loads(
                    zf.read("data/team_data.json").decode("utf-8")
                )
            self.assertNotIn("data/playlists.json", archive_names)
            self.assertEqual(version["source"], "initial")
            self.assertEqual(initial_teams["schema_version"], 1)
            self.assertIsInstance(initial_teams["teams"], dict)
            self.assertIn("applied_at", version)
            # 当前仓库有提交历史时带短 hash
            self.assertTrue(
                version.get("commit") == "" or len(version["commit"]) >= 7
            )
            # v5.19：版本号与更新说明随首发包携带（git 推导；无历史时为空）
            self.assertIn("version", version)
            self.assertIn("notes", version)
            if version.get("version"):
                self.assertRegex(version["version"], r"^V\d+\.\d+$")
                self.assertTrue(version.get("notes"))


class MakeUpdateManifestTests(unittest.TestCase):
    """v5.08：make_update_manifest.py 记录真实 zip 大小/SHA-256/文件数/commit，
    且不写回 zip（全部本地临时目录，无网络）。"""

    tool = (
        Path(__file__).resolve().parents[2]
        / "android" / "tools" / "make_update_manifest.py"
    )
    commit = "0123456789abcdef0123456789abcdef01234567"

    def _make_zip(self, base: Path) -> Path:
        zip_path = base / "update.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("battle_arena/web_server.py", "# 新版")
            zf.writestr("data/立绘/武将.png", b"png-bytes")
            zf.writestr("data/music/曲目.mp3", b"mp3-bytes")
            zf.writestr("data/", "")  # 目录条目不计入 file_count
        return zip_path

    def _run(self, *args: str) -> "subprocess.CompletedProcess[str]":
        import subprocess
        import sys as _sys

        return subprocess.run(
            [_sys.executable, "-X", "utf8", str(self.tool), *args],
            capture_output=True,
            encoding="utf-8",  # 子进程 -X utf8 输出；默认 GBK 会解码失败丢 stderr
            errors="replace",
        )

    def test_manifest_records_actual_size_sha_file_count_and_commit(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            zip_path = self._make_zip(base)
            zip_bytes = zip_path.read_bytes()
            result = self._run(str(zip_path), "--commit", self.commit)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = json.loads(
                (base / "update_manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["zip_size_bytes"], len(zip_bytes))
            self.assertEqual(
                manifest["zip_size_bytes"], zip_path.stat().st_size
            )
            self.assertEqual(
                manifest["sha256"], hashlib.sha256(zip_bytes).hexdigest()
            )
            self.assertEqual(manifest["file_count"], 3)  # 目录条目不计数
            self.assertEqual(manifest["commit"], self.commit)
            self.assertTrue(manifest["generated_at"].endswith("Z"))
            # 不写回 zip：清单生成后包字节与哈希保持不变
            self.assertEqual(zip_path.read_bytes(), zip_bytes)

    def test_commit_falls_back_to_full_git_head(self) -> None:
        import subprocess

        repo = Path(__file__).resolve().parents[2]
        head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
        )
        if head.returncode != 0:
            self.skipTest("当前仓库无 git HEAD")
        with tempfile.TemporaryDirectory() as temp:
            zip_path = self._make_zip(Path(temp))
            result = self._run(str(zip_path), "--repo", str(repo))
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = json.loads(
                (zip_path.parent / "update_manifest.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(manifest["commit"], head.stdout.strip().lower())
            self.assertEqual(len(manifest["commit"]), 40)

    def test_missing_commit_fails_instead_of_publishing_empty(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            zip_path = self._make_zip(base)
            result = self._run(str(zip_path), "--repo", str(base))  # 非 git 目录
            self.assertEqual(result.returncode, 1)
            self.assertIn("commit", result.stderr)
            self.assertFalse((base / "update_manifest.json").exists())


class _FakeResponse:
    """假 HTTP 响应：BytesIO 读流 + Content-Length 头，支持 with。
    v5.20：带 status（Range 截取时 206）。"""

    def __init__(
        self, payload: bytes, *, content_length: bool = True, status: int = 200
    ) -> None:
        self._stream = io.BytesIO(payload)
        self.status = status
        self.headers = (
            {
                "Content-Length": str(len(payload)),
                **({"Content-Range": f"bytes 0-{len(payload)-1}"} if status == 206 else {}),
            }
            if content_length
            else {}
        )

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


class _FakeOpener:
    """按 URL 子串路由的假 opener：记录全部请求，未命中路由返回 404。
    v5.20：支持 Range 请求头（截取对应字节段、返回 206）。

    用于 manifest/release zip/codeload 三分发，所有"网络"均为内存字节。
    """

    def __init__(self, routes: dict[str, bytes]) -> None:
        self.routes = routes
        self.requests: list[str] = []

    def open(self, request: urllib.request.Request, timeout: float = 0):
        url = request.full_url
        self.requests.append(url)
        for fragment, payload in self.routes.items():
            if fragment in url:
                start = 0
                range_header = request.get_header("Range")
                if range_header:
                    start = int(str(range_header).split("=", 1)[1].split("-", 1)[0])
                if start:
                    return _FakeResponse(payload[start:], status=206)
                return _FakeResponse(payload)
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)


class ReleaseAssetDownloadTests(unittest.TestCase):
    """v5.08：latest Release 资产下载（真实 total + 长度/SHA 校验）与
    当前远端 SHA 的 codeload 回退。全部 mock opener，不访问真实 GitHub。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)
        self.zip_path = self.base / "pkg.zip"
        _make_zip(self.zip_path)
        self.zip_bytes = self.zip_path.read_bytes()
        self.remote = "a" * 40
        self.sha256 = hashlib.sha256(self.zip_bytes).hexdigest()
        self.manifest_url = app_update._release_asset_url(
            app_update.DEFAULT_REPO, "update_manifest.json"
        )
        self.release_zip_url = app_update._release_asset_url(
            app_update.DEFAULT_REPO, "update.zip"
        )
        self.codeload_url = (
            f"https://codeload.github.com/{app_update.DEFAULT_REPO}/zip/{self.remote}"
        )

    def _manifest_bytes(self, **overrides: object) -> bytes:
        manifest: dict[str, object] = {
            "commit": self.remote,
            "zip_size_bytes": len(self.zip_bytes),
            "sha256": self.sha256,
            "file_count": 9,
            "generated_at": "2026-12-15T00:00:00Z",
        }
        manifest.update(overrides)
        return json.dumps(manifest).encode("utf-8")

    def _apply(self, routes: dict[str, bytes], recorder: _ProgressRecorder):
        from unittest import mock

        opener = _FakeOpener(routes)
        # 本类测 manifest→zip/codeload 路由语义：固定直连 + 禁用 Gitee 探测
        # （镜像前缀 / 探测请求会改变请求序列；镜像与测速行为由
        # ParallelDownloadTests / GiteeSpeedSelectionTests 专测）
        with mock.patch.object(
            app_update, "check_github", return_value={"sha": self.remote}
        ), mock.patch.object(
            app_update, "DOWNLOAD_MIRRORS", ()
        ), mock.patch.object(
            app_update, "GITEE_REPO", ""
        ), mock.patch.object(app_update, "_direct_opener", return_value=opener):
            result = app_update.apply_from_github(self.code, progress=recorder)
        return result, opener

    def test_manifest_match_uses_release_zip_with_real_total(self) -> None:
        recorder = _ProgressRecorder()
        result, opener = self._apply(
            {
                "/releases/download/latest/update_manifest.json": self._manifest_bytes(),
                "/releases/download/latest/update.zip": self.zip_bytes,
                "codeload.github.com/": self.zip_bytes,  # 不应被用到
            },
            recorder,
        )
        self.assertTrue(result["ok"])
        self.assertEqual(
            app_update.read_version(self.code)["commit"], self.remote[:12]
        )
        # 请求序列：manifest → release zip（v5.20 并行分块，每块一个连接）；
        # codeload 全程未触碰
        self.assertEqual(opener.requests[0], self.manifest_url)
        self.assertTrue(opener.requests[1:])
        self.assertTrue(
            all(r == self.release_zip_url for r in opener.requests[1:])
        )
        self.assertFalse(
            any("codeload" in r for r in opener.requests)
        )
        downloads = [c for c in recorder.calls if c[0] == "download"]
        self.assertTrue(downloads)
        # total 来自 manifest 的真实 zip_size_bytes，而非 Content-Length 猜测
        self.assertTrue(all(c[2] == len(self.zip_bytes) for c in downloads))
        self.assertEqual(downloads[-1][1], len(self.zip_bytes))

    def test_size_mismatch_fails_clearly_without_applying(self) -> None:
        from unittest import mock

        recorder = _ProgressRecorder()
        # v5.20：清单尺寸大于真实资产 → 尾块读不满 → 判为连接中断进入重试，
        # 耗尽后明确报错。压掉 backoff 加速；核心断言是"不进入换码"。
        with mock.patch.object(app_update, "_DOWNLOAD_RETRIES", 1), \
                mock.patch.object(
                    app_update, "_DOWNLOAD_RETRY_BACKOFF", (0.0,)
                ):
            with self.assertRaisesRegex(
                app_update.UpdateError,
                "下载更新包失败（重试 1 次后仍中断，最后错误："
                "connection closed",
            ):
                self._apply(
                    {
                        "/releases/download/latest/update_manifest.json":
                            self._manifest_bytes(
                                zip_size_bytes=len(self.zip_bytes) + 5
                            ),
                        "/releases/download/latest/update.zip": self.zip_bytes,
                    },
                    recorder,
                )
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(
                encoding="utf-8"
            ),
            "# 旧版",
        )
        self.assertFalse((self.code / "version.json").exists())

    def test_sha_mismatch_fails_clearly_without_applying(self) -> None:
        recorder = _ProgressRecorder()
        with self.assertRaisesRegex(app_update.UpdateError, "SHA-256"):
            self._apply(
                {
                    "/releases/download/latest/update_manifest.json":
                        self._manifest_bytes(sha256="0" * 64),
                    "/releases/download/latest/update.zip": self.zip_bytes,
                },
                recorder,
            )
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(
                encoding="utf-8"
            ),
            "# 旧版",
        )
        self.assertFalse((self.code / "version.json").exists())

    def test_manifest_404_falls_back_to_current_sha_codeload(self) -> None:
        recorder = _ProgressRecorder()
        # 无 manifest 路由 → 假 opener 对其 404
        result, opener = self._apply(
            {"codeload.github.com/": self.zip_bytes}, recorder
        )
        self.assertTrue(result["ok"])
        self.assertEqual(
            app_update.read_version(self.code)["commit"], self.remote[:12]
        )
        self.assertEqual(
            opener.requests, [self.manifest_url, self.codeload_url]
        )
        downloads = [c for c in recorder.calls if c[0] == "download"]
        # codeload 回退仍按 Content-Length 作为 total
        self.assertTrue(all(c[2] == len(self.zip_bytes) for c in downloads))
        self.assertEqual(downloads[-1][1], len(self.zip_bytes))

    def test_manifest_stale_commit_falls_back_to_codeload(self) -> None:
        recorder = _ProgressRecorder()
        result, opener = self._apply(
            {
                "/releases/download/latest/update_manifest.json":
                    self._manifest_bytes(commit="b" * 40),
                "/releases/download/latest/update.zip": self.zip_bytes,
                "codeload.github.com/": self.zip_bytes,
            },
            recorder,
        )
        self.assertTrue(result["ok"])
        # 旧 commit 的 manifest 不得用于新 main：release zip 未请求
        self.assertEqual(
            opener.requests, [self.manifest_url, self.codeload_url]
        )

    def test_manifest_not_ready_or_broken_fields_return_none(self) -> None:
        from unittest import mock

        cases = {
            "缺 zip_size_bytes": {"commit": self.remote, "sha256": self.sha256},
            "大小为 0": {
                "commit": self.remote,
                "zip_size_bytes": 0,
                "sha256": self.sha256,
            },
            "sha256 长度不足": {
                "commit": self.remote,
                "zip_size_bytes": 10,
                "sha256": "abc",
            },
            "缺 commit": {
                "zip_size_bytes": 10,
                "sha256": self.sha256,
            },
        }
        for label, manifest in cases.items():
            with self.subTest(label=label):
                opener = _FakeOpener(
                    {"update_manifest.json": json.dumps(manifest).encode("utf-8")}
                )
                with mock.patch.object(
                    app_update, "_direct_opener", return_value=opener
                ):
                    self.assertIsNone(app_update._release_manifest("o/r"))
        # 坏 JSON / 非 dict 同样按未就绪处理
        for payload in (b"{ not json", b"[1, 2]", b"null"):
            with self.subTest(payload=payload):
                opener = _FakeOpener({"update_manifest.json": payload})
                with mock.patch.object(
                    app_update, "_direct_opener", return_value=opener
                ):
                    self.assertIsNone(app_update._release_manifest("o/r"))

    def test_already_latest_never_requests_manifest_or_zip(self) -> None:
        from unittest import mock

        (self.code / "version.json").write_text(
            json.dumps({"source": "github:x", "commit": self.remote[:12]}),
            encoding="utf-8",
        )
        opener = _FakeOpener({})  # 任何 URL 都会 404 并被记录
        with mock.patch.object(
            app_update, "check_github", return_value={"sha": self.remote}
        ), mock.patch.object(app_update, "_direct_opener", return_value=opener):
            result = app_update.apply_from_github(self.code)
        self.assertTrue(result["already_latest"])
        self.assertEqual(opener.requests, [])


class _FlakyOpener(_FakeOpener):
    """前 N 次 open 命中路由的响应半途断流（只剩前半），之后恢复。"""

    def __init__(self, routes: dict[str, bytes], drops_left: int) -> None:
        super().__init__(routes)
        self.drops_left = drops_left

    def open(self, request, timeout: float = 0):
        resp = super().open(request, timeout)
        if self.drops_left > 0:
            self.drops_left -= 1
            data = resp.read()
            resp = _FakeResponse(data[: len(data) // 2])
        return resp


class ParallelDownloadTests(unittest.TestCase):
    """v5.20：并行分块拼装、块内断点续传、镜像→直连轮换、重试耗尽。
    直连 _download_zip / _download_range，不经过 apply 流程。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        # 2 MiB（单块 > _DOWNLOAD_BLOCK，验证多轮 read 的块边界截断）
        self.payload = bytes(range(256)) * 8192
        self.url = "https://github.com/o/r/releases/download/latest/update.zip"

    def _patched(self, **kwargs):
        from unittest import mock

        defaults = {
            "_DOWNLOAD_RETRIES": 1,
            "_DOWNLOAD_RETRY_BACKOFF": (0.0,),
        }
        defaults.update(kwargs)
        enter = [
            mock.patch.object(app_update, key, value)
            for key, value in defaults.items()
        ]
        for cm in enter:
            cm.start()
            self.addCleanup(cm.stop)

    def test_parallel_blocks_assemble_exact_bytes(self) -> None:
        recorder = _ProgressRecorder()
        opener = _FakeOpener({"://github.com/": self.payload})
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            dest = app_update._download_zip(
                self.base / "pkg.zip",
                self.url,
                progress=recorder,
                expected_size=len(self.payload),
                expected_sha256=hashlib.sha256(self.payload).hexdigest(),
            )
        self.assertEqual(dest.read_bytes(), self.payload)
        self.assertGreaterEqual(len(opener.requests), 2)  # 多块并行
        downloads = [c for c in recorder.calls if c[0] == "download"]
        self.assertTrue(all(c[2] == len(self.payload) for c in downloads))
        self.assertEqual(downloads[-1][1], len(self.payload))

    def test_block_resume_after_midstream_drop(self) -> None:
        self._patched()
        opener = _FlakyOpener({"://github.com/": self.payload}, drops_left=1)
        payload = self.payload[:102400]
        opener.routes["://github.com/"] = payload
        dest = self.base / "part.zip"
        with open(dest, "wb") as fh:  # 预分配（并行路径的等价占位）
            fh.write(b"\x00" * len(payload))
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            app_update._download_range(
                dest, [self.url], 0, len(payload),
                on_progress=lambda _n: None,
                connect_timeout=1.0, read_timeout=1.0,
            )
        self.assertEqual(dest.read_bytes(), payload)
        self.assertEqual(len(opener.requests), 2)  # 断一次、续传一次

    def test_mirror_failure_falls_back_to_direct(self) -> None:
        from unittest import mock

        self._patched()
        # 镜像路由放在前：镜像 URL 同时含两个片段，先命中即空响应（断流）
        opener = _FakeOpener(
            {"mirror.example/": b"", "://github.com/": self.payload}
        )
        with mock.patch.object(
            app_update, "DOWNLOAD_MIRRORS", ("https://mirror.example/gh",)
        ), mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            dest = app_update._download_zip(
                self.base / "pkg.zip",
                self.url,
                expected_size=len(self.payload),
                expected_sha256=hashlib.sha256(self.payload).hexdigest(),
            )
        self.assertEqual(dest.read_bytes(), self.payload)
        mirror_url = f"https://mirror.example/gh/{self.url}"
        # 每块先试镜像（空响应判中断）再落直连
        self.assertEqual(opener.requests.count(mirror_url), 6)
        self.assertEqual(opener.requests.count(self.url), 6)

    def test_two_mirrors_share_workers_direct_untouched(self) -> None:
        from unittest import mock

        self._patched()
        m0 = "https://m0.example/gh"
        m1 = "https://m1.example/gh"
        # 路由顺序：镜像片段在前（镜像 URL 内嵌直连 URL，先命中）
        opener = _FakeOpener(
            {
                "://m0.example/": self.payload,
                "://m1.example/": self.payload,
                "://github.com/": self.payload,
            }
        )
        with mock.patch.object(
            app_update, "DOWNLOAD_MIRRORS", (m0, m1)
        ), mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            dest = app_update._download_zip(
                self.base / "pkg.zip",
                self.url,
                expected_size=len(self.payload),
                expected_sha256=hashlib.sha256(self.payload).hexdigest(),
            )
        self.assertEqual(dest.read_bytes(), self.payload)
        # 6 块按 url_offset 错开：3 块从镜像 0 起步、3 块从镜像 1 起步，
        # 全部成功则直连一次都不碰
        self.assertEqual(opener.requests.count(f"{m0}/{self.url}"), 3)
        self.assertEqual(opener.requests.count(f"{m1}/{self.url}"), 3)
        self.assertNotIn(self.url, opener.requests)

    def test_single_stream_mirror_404_still_falls_back_to_direct(self) -> None:
        class _Mirror404Opener(_FakeOpener):
            def open(self, request, timeout: float = 0):
                if "mirror.example" in request.full_url:
                    self.requests.append(request.full_url)
                    raise urllib.error.HTTPError(
                        request.full_url, 404, "Not Found", {}, None
                    )
                return super().open(request, timeout)

        mirror = f"https://mirror.example/gh/{self.url}"
        payload = b"PK" + self.payload[2:]
        opener = _Mirror404Opener({self.url: payload})
        with mock.patch.object(app_update, "_direct_opener", return_value=opener):
            dest = app_update._download_zip(
                self.base / "single.zip", self.url, urls=[mirror, self.url]
            )
        self.assertEqual(dest.read_bytes(), payload)
        self.assertEqual(opener.requests, [mirror, self.url])

    def test_retry_exhausted_raises_update_error(self) -> None:
        self._patched(_DOWNLOAD_RETRIES=2)
        truncated = self.payload[:100]
        opener = _FakeOpener({"://github.com/": truncated})
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            with self.assertRaisesRegex(
                app_update.UpdateError, "下载更新包失败（重试 2 次后仍中断"
            ):
                app_update._download_zip(
                    self.base / "pkg.zip",
                    self.url,
                    expected_size=len(self.payload),
                )


class _SlowFakeOpener(_FakeOpener):
    """按路由片段注入延迟的假 opener（_probe_rank 排序用）。"""

    def __init__(
        self,
        routes: dict[str, bytes],
        delays: dict[str, float] | None = None,
        fail_after: dict[str, int] | None = None,
    ) -> None:
        super().__init__(routes)
        self.delays = delays or {}
        self.fail_after = fail_after or {}
        self._hits: dict[str, int] = {}

    def open(self, request, timeout: float = 0):
        url = request.full_url
        for fragment, delay in self.delays.items():
            if fragment in url:
                time.sleep(delay)
                break
        for fragment, limit in self.fail_after.items():
            if fragment in url:
                hits = self._hits[fragment] = self._hits.get(fragment, 0) + 1
                if hits > limit:
                    raise OSError(f"connection reset ({fragment})")
        return super().open(request, timeout)


class GiteeSpeedSelectionTests(unittest.TestCase):
    """v5.21：Gitee 标签归档测速择优——快者优先、未同步（404）自动剔除、
    Gitee 下载失败落到 GitHub 通道。版本检查与 manifest 恒走 GitHub。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)
        self.remote = "a" * 40
        flat_zip = self.base / "flat.zip"
        _make_zip(flat_zip)
        self.flat_bytes = flat_zip.read_bytes()
        self.nested_bytes = self._repo_root_zip_bytes(
            f"San_simulator-u-{self.remote[:12]}"
        )
        self.manifest_url = app_update._release_asset_url(
            app_update.DEFAULT_REPO, "update_manifest.json"
        )
        self.release_zip_url = app_update._release_asset_url(
            app_update.DEFAULT_REPO, "update.zip"
        )
        self.gitee_url = app_update._gitee_tag_url("o/r", self.remote)

    def _manifest_bytes(self) -> bytes:
        return json.dumps(
            {
                "commit": self.remote,
                "zip_size_bytes": len(self.flat_bytes),
                "sha256": hashlib.sha256(self.flat_bytes).hexdigest(),
                "file_count": 9,
                "generated_at": "2026-12-20T00:00:00Z",
            }
        ).encode("utf-8")

    @staticmethod
    def _repo_root_zip_bytes(prefix: str) -> bytes:
        """真实 Gitee 标签归档 / codeload 同构：仓库根 zip（仓库层 →
        项目 battle_arena/ → 包 battle_arena/）。"""

        entries = {
            "battle_arena/battle_arena/__init__.py": "",
            "battle_arena/sgs_v2/__init__.py": "",
            "battle_arena/battle_arena/web_server.py": "# 新版",
            "battle_arena/data/skills.json": '{"skill_library": {"s1": {}}}',
            "battle_arena/data/generals.json": '{"general_library": {}}',
            "battle_arena/data/general_config.json": '{"general_configs": {}}',
            "README.md": "repo-level file",
        }
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            for name, content in entries.items():
                zf.writestr(f"{prefix}/{name}", content)
        return buffer.getvalue()

    def _apply(self, opener, progress=None, **gitee_repo):
        from unittest import mock

        with mock.patch.object(
            app_update, "check_github", return_value={"sha": self.remote}
        ), mock.patch.object(
            app_update, "DOWNLOAD_MIRRORS", ()
        ), mock.patch.object(
            app_update, "GITEE_REPO", gitee_repo.get("gitee_repo", "o/r")
        ), mock.patch.object(
            app_update, "_DOWNLOAD_RETRY_BACKOFF", (0.0,)
        ), mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            return app_update.apply_from_github(self.code, progress=progress)

    @staticmethod
    def _source_recording_progress():
        class _Progress:
            def __init__(self) -> None:
                self.sources: list[str] = []

            def report(self, stage: str, done: int, total: int) -> None:
                pass

            def set_download_source(self, label: str) -> None:
                self.sources.append(label)

        return _Progress()

    def test_gitee_tag_url_format(self) -> None:
        self.assertEqual(
            app_update._gitee_tag_url("o/r", "AbCdEf123456" + "9" * 28),
            "https://gitee.com/o/r/archive/refs/tags/u-abcdef123456.zip",
        )

    def test_probe_rank_rejects_non_zip_payload(self) -> None:
        # Gitee 实测事故：拦截页 HTML 响应极快，不剔除会被当成「最快源」
        from unittest import mock

        opener = _SlowFakeOpener(
            {
                "blocked.example/": b"<!DOCTYPE html><html>error page</html>",
                "real.example/": self.flat_bytes,
            },
            delays={"real.example/": 0.1},
        )
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            ranked = app_update._probe_rank(
                [
                    ("blocked", "https://blocked.example/pkg.zip"),
                    ("real", "https://real.example/pkg.zip"),
                ]
            )
        self.assertEqual([label for label, _ in ranked], ["real"])

    def test_single_stream_non_zip_fails_fast_without_retry(self) -> None:
        # 首块非 zip 魔数：内容错误不是瞬态故障——立即失败、不烧重试与退避
        from unittest import mock

        opener = _FakeOpener({"blocked.example/": b"<html>denied</html>"})
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            with self.assertRaisesRegex(
                app_update.UpdateError, "不是 zip 内容"
            ):
                app_update._download_zip(
                    self.base / "pkg.zip",
                    "https://blocked.example/pkg.zip",
                )
        # 只请求一次（UpdateError 直抛，不进重试循环）
        self.assertEqual(len(opener.requests), 1)

    def test_probe_rank_orders_by_speed_and_drops_failures(self) -> None:
        from unittest import mock

        opener = _SlowFakeOpener(
            {
                "fast.example/": self.flat_bytes,
                "slow.example/": self.flat_bytes,
                # dead.example 无路由 → 404
            },
            delays={"slow.example/": 0.25},
        )
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            ranked = app_update._probe_rank(
                [
                    ("slow", "https://slow.example/pkg.zip"),
                    ("fast", "https://fast.example/pkg.zip"),
                    ("dead", "https://dead.example/pkg.zip"),
                ]
            )
        self.assertEqual([label for label, _ in ranked], ["fast", "slow"])

    def test_gitee_fastest_uses_tag_archive(self) -> None:
        # Gitee 探测快于 GitHub 直连 → 单流下载 Gitee 归档（嵌套布局可应用），
        # release zip 只被探测、不进入下载
        opener = _SlowFakeOpener(
            {
                "update_manifest.json": self._manifest_bytes(),
                self.release_zip_url: self.flat_bytes,
                self.gitee_url: self.nested_bytes,
            },
            delays={"github.com": 0.2},
        )
        result = self._apply(opener)
        self.assertTrue(result["ok"])
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(
                encoding="utf-8"
            ),
            "# 新版",
        )
        self.assertEqual(
            app_update.read_version(self.code)["commit"], self.remote[:12]
        )
        self.assertEqual(opener.requests.count(self.gitee_url), 2)  # 探测 + 下载
        self.assertEqual(
            opener.requests.count(self.release_zip_url), 1
        )  # 仅探测

    def test_gitee_not_synced_falls_back_to_release(self) -> None:
        # Gitee 未同步该标签 → 探测 404 剔除 → 走 release 并行路径
        opener = _SlowFakeOpener(
            {
                "update_manifest.json": self._manifest_bytes(),
                self.release_zip_url: self.flat_bytes,
                # gitee 无路由 → 404
            }
        )
        result = self._apply(opener)
        self.assertTrue(result["ok"])
        self.assertEqual(opener.requests.count(self.gitee_url), 1)  # 仅探测
        # 探测 1 次 + 并行 6 块各一连接
        self.assertEqual(opener.requests.count(self.release_zip_url), 7)

    def test_gitee_download_failure_falls_back_to_release(self) -> None:
        # 探测成功但正式下载连接被重置：重试耗尽后落到 GitHub 通道
        opener = _SlowFakeOpener(
            {
                "update_manifest.json": self._manifest_bytes(),
                self.release_zip_url: self.flat_bytes,
                self.gitee_url: self.nested_bytes,
            },
            delays={"github.com": 0.2},  # 保证 Gitee 赢得探测
            fail_after={"gitee.com": 1},  # 第 1 次（探测）成功，之后全断
        )
        result = self._apply(opener)
        self.assertTrue(result["ok"])
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(
                encoding="utf-8"
            ),
            "# 新版",
        )
        # gitee：探测成功 1 次（进 requests）；下载尝试多次全被重置（只进
        # _hits 不进 requests），随后 release 并行 6
        self.assertEqual(opener.requests.count(self.gitee_url), 1)
        self.assertGreaterEqual(opener._hits.get("gitee.com", 0), 3)
        self.assertEqual(opener.requests.count(self.release_zip_url), 7)

    def test_source_labels_gitee_then_github_fallback(self) -> None:
        # v5.22：下载源标注——Gitee 选中标 Gitee，失败落 GitHub 通道再标 GitHub
        opener = _SlowFakeOpener(
            {
                "update_manifest.json": self._manifest_bytes(),
                self.release_zip_url: self.flat_bytes,
                self.gitee_url: self.nested_bytes,
            },
            delays={"github.com": 0.2},
            fail_after={"gitee.com": 1},
        )
        progress = self._source_recording_progress()
        result = self._apply(opener, progress=progress)
        self.assertTrue(result["ok"])
        self.assertEqual(progress.sources, ["Gitee", "GitHub"])

    def test_source_labels_github_when_gitee_absent(self) -> None:
        opener = _SlowFakeOpener(
            {
                "update_manifest.json": self._manifest_bytes(),
                self.release_zip_url: self.flat_bytes,
                # gitee 无路由 → 探测 404 剔除
            }
        )
        progress = self._source_recording_progress()
        result = self._apply(opener, progress=progress)
        self.assertTrue(result["ok"])
        self.assertEqual(progress.sources, ["GitHub"])


class PingGiteeTests(unittest.TestCase):
    """v5.22：Gitee 连通性测试——GET 优先（API 对 HEAD 一律 401）+ curl 类 UA
    （归档入口按 UA 白名单放行签名 CDN）。"""

    def test_get_first_and_curl_ua(self) -> None:
        seen: list[tuple[str, str, str]] = []
        opener = _FakeOpener({"gitee.com/": b"{}"})
        original_open = opener.open

        def recording_open(request, timeout: float = 0):
            seen.append(
                (
                    request.full_url,
                    request.get_method(),
                    str(request.get_header("User-agent") or ""),
                )
            )
            return original_open(request, timeout)

        opener.open = recording_open
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            result = app_update.ping_gitee()
        self.assertIn("api", result)
        self.assertIn("archive", result)
        self.assertEqual(len(seen), 2)
        for url, method, ua in seen:
            self.assertEqual(method, "GET")
            self.assertEqual(ua, "curl/8.9.1")
        self.assertTrue(
            any("/api/v5/repos/" in url for url, _, _ in seen)
        )
        self.assertTrue(any(url.endswith("/tags") for url, _, _ in seen))

    def test_method_405_falls_through_to_next_method(self) -> None:
        # Gitee tags 页对 GET 返回 405、HEAD 200——405 须换下一方法而非失败
        class _Get405Opener(_FakeOpener):
            def open(self, request, timeout: float = 0):
                if request.get_method() == "GET":
                    raise urllib.error.HTTPError(
                        request.full_url, 405, "Method Not Allowed", {}, None
                    )
                return super().open(request, timeout)

        opener = _Get405Opener({"gitee.com/": b"{}"})
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ):
            result = app_update.ping_gitee()
        self.assertTrue(result["archive"]["ok"])


class ReleaseWorkflowTests(unittest.TestCase):
    """Release 标题/说明与纯素材提交规则的静态防漂移。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.workflow = (
            Path(__file__).resolve().parents[2]
            / ".github" / "workflows" / "update-package.yml"
        ).read_text(encoding="utf-8")

    def test_title_and_notes_come_from_versioned_push(self) -> None:
        self.assertIn('git log -1 --format=%B', self.workflow)
        self.assertIn("git log --format=%H", self.workflow)
        self.assertIn('--title "$RELEASE_VERSION"', self.workflow)
        self.assertIn('--notes-file release_notes.txt', self.workflow)
        self.assertNotIn("Latest update package", self.workflow)
        self.assertNotIn("每次 push main 自动重建的在线更新包", self.workflow)

    def test_latest_tag_and_asset_names_remain_compatible(self) -> None:
        self.assertIn("gh release edit latest", self.workflow)
        self.assertIn("gh release create latest", self.workflow)
        self.assertIn(
            "gh release upload latest update.zip update_manifest.json --clobber",
            self.workflow,
        )
        self.assertIn("纯立绘/音乐/图片提交不制造新版本号或新说明", self.workflow)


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


class _ProgressRecorder:
    """鸭子 progress：记录全部 report 调用（v5.05）。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int, int]] = []

    def report(self, stage: str, done: int, total: int) -> None:
        self.calls.append((stage, done, total))


class _FakeHandler(BaseHTTPRequestHandler):
    """本地假端点：/zip 回固定字节；其余 404。不打印访问日志。"""

    payload: bytes = b"fake-payload"

    def do_HEAD(self) -> None:  # noqa: N802
        self._respond(include_body=False)

    def do_GET(self) -> None:  # noqa: N802
        self._respond(include_body=True)

    def _respond(self, *, include_body: bool) -> None:
        if self.path == "/missing":
            self.send_error(404, "Not Found")
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(self.payload)))
        self.end_headers()
        if include_body:
            self.wfile.write(self.payload)

    def log_message(self, *args: object) -> None:
        pass


class ProbeAndProgressTests(unittest.TestCase):
    """v5.05：连通性探测 / 下载进度语义 / 解压进度 / 友好错误（全本地）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._server = HTTPServer(("127.0.0.1", 0), _FakeHandler)
        cls.port = cls._server.server_address[1]
        cls._thread = threading.Thread(target=cls._server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._server.shutdown()
        cls._thread.join(timeout=5)

    # ---- probe ----

    def test_probe_ok_reports_latency(self) -> None:
        result = app_update.probe(f"http://127.0.0.1:{self.port}/zip")
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["latency_ms"], 0)
        self.assertEqual(result["error"], "")

    def test_probe_unreachable_port_fails_with_error_text(self) -> None:
        result = app_update.probe(f"http://127.0.0.1:{self.port + 1}/zip", timeout=1.0)
        self.assertFalse(result["ok"])
        self.assertTrue(result["error"])  # 有可读错误文案

    def test_probe_http_404_counts_as_unreachable(self) -> None:
        # v5.05b：404 = 资源不存在，与断网同样算不可达并带状态码
        result = app_update.probe(f"http://127.0.0.1:{self.port}/missing")
        self.assertFalse(result["ok"])
        self.assertIn("404", result["error"])
        self.assertIn("资源不存在", result["error"])

    def test_check_github_404_raises_friendly_error_with_url(self) -> None:
        # 不存在的仓库 → GitHub 匿名返回 404 → UpdateError 含 URL 与指引
        with self.assertRaises(app_update.UpdateError) as ctx:
            app_update.check_github(repo="PaulDuray/__no_such_repo_9x__", branch="main")
        message = str(ctx.exception)
        self.assertIn("404", message)
        self.assertIn("Public", message)
        self.assertIn("https://api.github.com/", message)

    # ---- 下载进度语义（与 download_github_zip 相同的循环）----

    def test_download_loop_reports_monotonic_progress_to_total(self) -> None:
        _FakeHandler.payload = b"x" * (64 * 1024 + 123)  # 跨两个 64KB 块
        recorder = _ProgressRecorder()
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}/zip")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=5) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                block = resp.read(65536)
                if not block:
                    break
                done += len(block)
                recorder.report("download", done, total)
        self.assertGreaterEqual(len(recorder.calls), 2)
        dones = [c[1] for c in recorder.calls]
        totals = [c[2] for c in recorder.calls]
        self.assertEqual(dones, sorted(dones))  # 单调递增
        self.assertEqual(dones[-1], totals[-1])  # 终值 = Content-Length
        self.assertEqual(totals[-1], len(_FakeHandler.payload))

    # ---- 解压/应用进度（走真实 apply_from_zip）----

    def test_apply_from_zip_reports_extract_and_apply(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            zip_path = base / "u.zip"
            entries = {
                "battle_arena/__init__.py": "",
                "sgs_v2/__init__.py": "",
                "battle_arena/web_server.py": "# 新版",
                "data/skills.json": '{"skill_library": {}}',
                "data/generals.json": '{"general_library": {}}',
                "data/general_config.json": '{"general_configs": {}}',
            }
            with zipfile.ZipFile(zip_path, "w") as zf:
                for name, content in entries.items():
                    zf.writestr(name, content)
            recorder = _ProgressRecorder()
            app_update.apply_from_zip(zip_path, base / "code", progress=recorder)
            stages = [stage for stage, _d, _t in recorder.calls]
            self.assertIn("extract", stages)
            self.assertIn("apply", stages)
            extract_calls = [c for c in recorder.calls if c[0] == "extract"]
            self.assertEqual(extract_calls[-1][2], len(entries))
            self.assertEqual(extract_calls[-1][1], len(entries))

    # ---- 友好错误 ----

    def test_friendly_error_errno_semantics(self) -> None:
        e103 = OSError(103, "Software caused connection abort")
        e111 = OSError(111, "Connection refused")
        text103 = app_update._friendly_error(e103)
        text111 = app_update._friendly_error(e111)
        self.assertIn("errno 103", text103)
        # v5.19：装新 APK 后切后台不再必然失败，文案改为后台权限指引
        self.assertIn("后台运行", text103)
        self.assertIn("errno 111", text111)
        self.assertIn("直连", text111)
        wrapped = urllib.error.URLError(OSError(111, "Connection refused"))
        self.assertIn("errno 111", app_update._friendly_error(wrapped))
        self.assertIn("某个普通错误", app_update._friendly_error(ValueError("某个普通错误")))

    def test_direct_opener_bypasses_proxy_env(self) -> None:
        # 环境代理指向死端口时，直连 opener 仍应正常访问本地端点
        import os
        import urllib.request as _ur

        saved = {k: os.environ.get(k) for k in ("http_proxy", "HTTP_PROXY")}
        try:
            os.environ["http_proxy"] = "http://127.0.0.1:9"
            request = urllib.request.Request(f"http://127.0.0.1:{self.port}/zip")
            with app_update._direct_opener().open(request, timeout=5) as resp:
                self.assertEqual(resp.read(), _FakeHandler.payload)
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        _ = _ur  # 保留导入引用


if __name__ == "__main__":
    unittest.main()


class VersionLabelTests(unittest.TestCase):
    """v5.19：提交说明 → 版本号 / 单行更新说明（与 Actions 规则一致）。"""

    def test_release_from_message(self) -> None:
        release = app_update.release_from_message(
            "feat: v5.18 战法拓印——自带战法拓成可携带版本（b+100）"
        )
        self.assertEqual(release["version"], "V5.18")
        self.assertEqual(
            release["notes"], "战法拓印——自带战法拓成可携带版本（b+100）"
        )
        # 大小写不敏感；前导零保留原文
        self.assertEqual(
            app_update.release_from_message("fix: V5.07 在线更新")["version"],
            "V5.07",
        )
        # 正文中间出现的不算（必须是首个匹配即整体语义）——这里取的
        # 恰是首个匹配，行为锁定
        self.assertEqual(
            app_update.release_from_message("修了些东西，见 v4.2 说明")["version"],
            "V4.2",
        )
        self.assertIsNone(app_update.release_from_message("fix: 修复队伍滚动"))
        self.assertIsNone(app_update.release_from_message(""))

    def test_clean_release_notes(self) -> None:
        cases = [
            ("feat: v5.18 战法拓印——可携带版本", "战法拓印——可携带版本"),
            ("feat(scope)!: V5.07 在线更新\n\n先比版本再下载", "在线更新 先比版本再下载"),
            ("chore: 更新音乐文件", "更新音乐文件"),
            ("纯文本 v1.2 不在开头不剥离", "纯文本 v1.2 不在开头不剥离"),
            ("feat: v5.20", "v5.20"),  # 去版本号后没剩内容 → 保留原文
            ("无版本号的普通提交", "无版本号的普通提交"),
        ]
        for message, expected in cases:
            self.assertEqual(app_update.clean_release_notes(message), expected)

    def test_notes_keep_version_in_middle(self) -> None:
        # 正文中间的版本号不动，只去开头的
        self.assertEqual(
            app_update.clean_release_notes("feat: 调整 v3.2 的参数表"),
            "调整 v3.2 的参数表",
        )


class ResolveRemoteReleaseTests(unittest.TestCase):
    """v5.19：远端版本解析三分发（head 版本化 / 祖先 / Release 兜底）。"""

    @staticmethod
    def _commit(sha: str, message: str) -> bytes:
        return json.dumps(
            {
                "sha": sha,
                "commit": {
                    "message": message,
                    "committer": {"date": "2026-12-19T12:00:00Z"},
                },
            }
        ).encode("utf-8")

    def _patch_opener(self, routes: dict[str, bytes]):
        from unittest import mock

        opener = _FakeOpener(routes)
        return mock.patch.object(app_update, "_direct_opener", return_value=opener), opener

    def test_head_versioned_uses_head(self) -> None:
        patch, opener = self._patch_opener({
            "/commits/main": self._commit("a" * 40, "feat: v5.19 自动更新"),
        })
        with patch:
            result = app_update.resolve_remote_release()
        self.assertEqual(result["version"], "V5.19")
        self.assertEqual(result["notes"], "自动更新")
        self.assertEqual(result["sha"], "a" * 40)
        self.assertEqual(len(opener.requests), 1)  # 不再发额外请求

    def test_head_plain_falls_back_to_versioned_ancestor(self) -> None:
        listing = json.dumps(
            [
                json.loads(self._commit("b" * 40, "chore: 更新音乐")),
                json.loads(self._commit("c" * 40, "feat: v5.19 自动更新")),
            ]
        ).encode("utf-8")
        patch, opener = self._patch_opener({
            "/commits/main": self._commit("b" * 40, "chore: 更新音乐"),
            "per_page=30": listing,
        })
        with patch:
            result = app_update.resolve_remote_release()
        self.assertEqual(result["version"], "V5.19")
        self.assertEqual(result["sha"], "b" * 40)  # head 不变（更新货币）
        self.assertEqual(len(opener.requests), 2)

    def test_release_fallback(self) -> None:
        patch, opener = self._patch_opener({
            "/commits/main": self._commit("d" * 40, "chore: 某提交"),
            "per_page=30": b"[]",
            "/releases/tags/latest": json.dumps(
                {"name": "V5.18", "body": "feat: v5.18 战法拓印"}
            ).encode("utf-8"),
        })
        with patch:
            result = app_update.resolve_remote_release()
        self.assertEqual(result["version"], "V5.18")
        self.assertEqual(result["sha"], "d" * 40)

    def test_nothing_found_leaves_version_empty(self) -> None:
        patch, _ = self._patch_opener({
            "/commits/main": self._commit("e" * 40, "杂项"),
            "per_page=30": b"[]",
        })
        with patch:
            result = app_update.resolve_remote_release()
        self.assertEqual(result["version"], "")
        self.assertEqual(result["notes"], "")


class LocalVersionInfoTests(unittest.TestCase):
    """v5.19：本地版本信息（version.json 优先 / git 推导 / 旧数据回退）。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)

    def test_version_json_with_version_wins(self) -> None:
        (self.code / "version.json").write_text(
            json.dumps(
                {
                    "source": "github:abc",
                    "applied_at": "2026-12-19 10:00:00",
                    "commit": "abc123",
                    "version": "V5.19",
                    "notes": "自动更新",
                }
            ),
            encoding="utf-8",
        )
        info = app_update.local_version_info(self.code)
        self.assertEqual(info["version"], "V5.19")
        self.assertEqual(info["applied_at"], "2026-12-19 10:00:00")

    def test_plain_version_json_falls_back_to_git(self) -> None:
        # 无 .git、无版本号 → 保持为空（手机端等待 backfill）
        (self.code / "version.json").write_text(
            json.dumps({"source": "github:abc", "commit": "abc123"}),
            encoding="utf-8",
        )
        info = app_update.local_version_info(self.code)
        self.assertNotIn("version", info)

    def test_install_with_git_dir_skips_git_fallback(self) -> None:
        # 克隆实例：.git 残留 + version.json 有 source → 不做 git 兜底
        #（工作区 git 可能停在任意旧提交，版本号等 backfill 补）
        (self.code.parent / ".git").mkdir(exist_ok=True)
        (self.code / "version.json").write_text(
            json.dumps({"source": "github:abc", "commit": "abc123"}),
            encoding="utf-8",
        )
        info = app_update.local_version_info(self.code)
        self.assertNotIn("version", info)
        self.assertNotIn("version_time", info)

    def test_git_tree_derives_version(self) -> None:
        import subprocess

        repo = self.base / "repo"
        (repo / "battle_arena").mkdir(parents=True)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}

        def git(*args: str) -> None:
            subprocess.run(
                ["git", "-C", str(repo), *args], check=True, capture_output=True,
                env=env,
            )

        git("init", "-q")
        git("checkout", "-q", "-b", "main")
        (repo / "a.txt").write_text("1", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "chore: 初始")
        (repo / "a.txt").write_text("2", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "feat: v5.19 自动更新与后台更新")
        info = app_update.local_version_info(repo / "battle_arena")
        self.assertEqual(info["version"], "V5.19")
        self.assertIn("自动更新", info["notes"])
        self.assertTrue(info.get("version_time"))
        self.assertTrue(info.get("commit"))


class BackfillTests(unittest.TestCase):
    """v5.19：旧 version.json 的版本号回填（短 SHA 查询 / 祖先 / 失败静默）。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)

    def _write_old_version(self) -> None:
        (self.code / "version.json").write_text(
            json.dumps({"source": "github:abc", "commit": "abc123"}),
            encoding="utf-8",
        )

    @staticmethod
    def _commit(message: str) -> bytes:
        return json.dumps(
            {"sha": "x" * 40, "commit": {"message": message}}
        ).encode("utf-8")

    def test_backfill_writes_version(self) -> None:
        from unittest import mock

        self._write_old_version()
        with mock.patch.object(
            app_update,
            "_http_any",
            return_value=json.loads(self._commit("feat: v5.18 战法拓印")),
        ):
            self.assertTrue(app_update.backfill_local_release(self.code))
        stored = app_update.read_version(self.code)
        self.assertEqual(stored["version"], "V5.18")
        self.assertIn("战法拓印", stored["notes"])
        self.assertEqual(stored["commit"], "abc123")  # 原 commit 保留

    def test_backfill_via_ancestor(self) -> None:
        from unittest import mock

        self._write_old_version()
        listing = [
            json.loads(self._commit("chore: 音乐")),
            json.loads(self._commit("fix: V5.17 守护刷新")),
        ]

        def fake_http(url: str, timeout: float = 8.0):
            if "per_page" in url:
                return listing
            return json.loads(self._commit("chore: 音乐"))

        with mock.patch.object(app_update, "_http_any", side_effect=fake_http):
            self.assertTrue(app_update.backfill_local_release(self.code))
        self.assertEqual(app_update.read_version(self.code)["version"], "V5.17")

    def test_backfill_failure_keeps_file(self) -> None:
        from unittest import mock

        self._write_old_version()
        before = (self.code / "version.json").read_bytes()
        with mock.patch.object(
            app_update, "_http_any", side_effect=OSError("boom")
        ):
            self.assertFalse(app_update.backfill_local_release(self.code))
        self.assertEqual(
            (self.code / "version.json").read_bytes(), before
        )

    def test_backfill_noop_when_versioned_or_missing_commit(self) -> None:
        (self.code / "version.json").write_text(
            json.dumps({"source": "github:abc", "commit": "abc", "version": "V5.1"}),
            encoding="utf-8",
        )
        self.assertFalse(app_update.backfill_local_release(self.code))
        (self.code / "version.json").unlink()
        self.assertFalse(app_update.backfill_local_release(self.code))


class CheckForUpdateTests(unittest.TestCase):
    """v5.19：统一检查——开发树不发请求 / 落后与一致 / 网络错误 ok=False。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)

    def test_dev_tree_never_calls_network(self) -> None:
        from unittest import mock

        # 开发树标记：仓库根有 .git 且无 version.json（纯 git 工作区）
        (self.code.parent / ".git").mkdir(exist_ok=True)
        with mock.patch.object(
            app_update,
            "resolve_remote_release",
            side_effect=AssertionError("开发树不应发网络请求"),
        ):
            result = app_update.check_for_update(self.code)
        self.assertTrue(result["ok"])
        self.assertTrue(result["dev_tree"])
        self.assertFalse(result["update_available"])

    def test_git_dir_with_version_json_is_install_not_dev_tree(self) -> None:
        """克隆实例场景：.git 残留 + version.json（source=github）→ 安装副本
        ——按 SHA 比对，不做开发树短路与 git 版本号兜底。"""
        from unittest import mock

        (self.code.parent / ".git").mkdir(exist_ok=True)
        (self.code / "version.json").write_text(
            json.dumps({"source": "github:15f8d89", "commit": "old"}),
            encoding="utf-8",
        )
        remote = {"sha": "f" * 40, "date": "", "version": "V5.19", "notes": "n"}
        with mock.patch.object(
            app_update, "resolve_remote_release", return_value=remote
        ), mock.patch.object(
            app_update, "backfill_local_release", return_value=False
        ):
            result = app_update.check_for_update(self.code)
        self.assertNotIn("dev_tree", result)
        self.assertTrue(result["update_available"])
        # local 不做 git 兜底（等待 backfill）
        self.assertNotIn("version", result["local"])

    def test_behind_and_up_to_date(self) -> None:
        from unittest import mock

        (self.code / "version.json").write_text(
            json.dumps({"source": "github:x", "commit": "old"}),
            encoding="utf-8",
        )
        remote = {"sha": "f" * 40, "date": "", "version": "V5.19", "notes": "n"}
        with mock.patch.object(
            app_update, "resolve_remote_release", return_value=remote
        ), mock.patch.object(
            app_update, "backfill_local_release", return_value=False
        ) as backfill:
            behind = app_update.check_for_update(self.code)
            self.assertTrue(behind["update_available"])
            backfill.assert_called()  # 落后时回填本地（旧版本号）
        same = dict(remote, sha="old1234")
        (self.code / "version.json").write_text(
            json.dumps({"source": "github:x", "commit": "old", "version": "V5.18"}),
            encoding="utf-8",
        )
        with mock.patch.object(
            app_update, "resolve_remote_release", return_value=same
        ), mock.patch.object(
            app_update, "backfill_local_release", return_value=False
        ) as backfill:
            current = app_update.check_for_update(self.code)
            self.assertFalse(current["update_available"])
            backfill.assert_not_called()  # 版本号在且不落后时不回填

    def test_network_error_returns_ok_false(self) -> None:
        from unittest import mock

        with mock.patch.object(
            app_update,
            "resolve_remote_release",
            side_effect=OSError(111, "Connection refused"),
        ):
            result = app_update.check_for_update(self.code)
        self.assertFalse(result["ok"])
        self.assertIn("errno 111", result["error"])


class ApplyReleaseAndVenvTests(unittest.TestCase):
    """v5.19：apply 落盘版本号 + .venv 随换码回到项目目录（两条换码路径）。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)
        self.zip_path = self.base / "update.zip"
        _make_zip(self.zip_path)

    def _plant_venv(self) -> None:
        venv = self.code / ".venv" / "Scripts"
        venv.mkdir(parents=True)
        (venv / "python.exe").write_bytes(b"fake-python")

    def test_release_written_to_version_json(self) -> None:
        result = app_update.apply_from_zip(
            self.zip_path,
            self.code,
            source="github:abc",
            release={"version": "V5.19", "notes": "自动更新"},
        )
        self.assertTrue(result["ok"])
        stored = app_update.read_version(self.code)
        self.assertEqual(stored["version"], "V5.19")
        self.assertEqual(stored["notes"], "自动更新")

    def test_release_none_keeps_plain_version_json(self) -> None:
        app_update.apply_from_zip(
            self.zip_path, self.code, source="github:abc", release=None
        )
        self.assertNotIn("version", app_update.read_version(self.code))

    def test_venv_restored_after_dir_rename_swap(self) -> None:
        self._plant_venv()
        app_update.apply_from_zip(self.zip_path, self.code, source="github:abc")
        self.assertTrue((self.code / ".venv" / "Scripts" / "python.exe").is_file())
        self.assertFalse((self.base / "code_backup" / ".venv").exists())

    def test_venv_restored_after_children_swap(self) -> None:
        from unittest import mock

        self._plant_venv()
        with mock.patch.object(
            app_update.Path, "rename", side_effect=OSError(32, "locked")
        ):
            app_update.apply_from_zip(
                self.zip_path, self.code, source="github:abc"
            )
        self.assertTrue((self.code / ".venv" / "Scripts" / "python.exe").is_file())

    def test_venv_absent_is_noop(self) -> None:
        result = app_update.apply_from_zip(
            self.zip_path, self.code, source="github:abc"
        )
        self.assertTrue(result["ok"])
        self.assertFalse((self.code / ".venv").exists())


class ApplyFromGithubReleaseTests(unittest.TestCase):
    """v5.19：apply_from_github 用刚查询的 head 说明带出版本号（零额外请求）。"""

    def test_release_derived_from_head_message(self) -> None:
        from unittest import mock

        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        base = Path(self._temp.name)
        code = _make_code_root(base)
        zip_path = base / "update.zip"
        _make_zip(zip_path)
        head = {
            "sha": "a" * 40,
            "date": "",
            "message": "feat: v5.19 x",
            "message_full": "feat: v5.19 自动更新与后台更新",
        }
        with mock.patch.object(
            app_update, "check_github", return_value=head
        ), mock.patch.object(
            app_update, "_release_manifest", return_value=None
        ), mock.patch.object(
            app_update,
            "download_github_zip",
            side_effect=lambda dest, *a, **k: shutil.copyfile(zip_path, dest),
        ):
            result = app_update.apply_from_github(code)
        self.assertTrue(result["ok"])
        stored = app_update.read_version(code)
        self.assertEqual(stored["version"], "V5.19")
        self.assertIn("自动更新", stored["notes"])


class UpdateChannelTests(unittest.TestCase):
    """本机渠道文件：校验、原子写、更新保护与 Gitee commit 落盘。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)

    def test_write_validates_and_reads_back(self) -> None:
        self.assertEqual(app_update.read_update_channel(self.code), "auto")
        self.assertEqual(
            app_update.write_update_channel(self.code, " Gitee "), "gitee"
        )
        path = self.code / app_update.UPDATE_CHANNEL_FILE
        self.assertEqual(
            json.loads(path.read_text(encoding="utf-8")), {"channel": "gitee"}
        )
        self.assertEqual(app_update.read_update_channel(self.code), "gitee")
        self.assertEqual(app_update.write_update_channel(self.code, "github"), "github")
        before = path.read_bytes()
        for invalid in ("auto", "gitlab", "", None, 1, {"channel": "gitee"}):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "仅支持 github 或 gitee"):
                    app_update.write_update_channel(self.code, invalid)
                self.assertEqual(path.read_bytes(), before)

    def test_invalid_saved_record_falls_back_to_auto(self) -> None:
        path = self.code / app_update.UPDATE_CHANNEL_FILE
        path.write_text('{"channel": "auto"}', encoding="utf-8")
        self.assertEqual(app_update.read_update_channel(self.code), "auto")
        path.write_text("不是 JSON", encoding="utf-8")
        self.assertEqual(app_update.read_update_channel(self.code), "auto")

    def test_write_uses_same_directory_atomic_replace(self) -> None:
        replacements: list[tuple[Path, Path]] = []
        real_replace = os.replace

        def recording_replace(src, dst):
            replacements.append((Path(src), Path(dst)))
            return real_replace(src, dst)

        with mock.patch.object(
            app_update.os, "replace", side_effect=recording_replace
        ):
            app_update.write_update_channel(self.code, "gitee")
        self.assertEqual(len(replacements), 1)
        temporary, target = replacements[0]
        self.assertNotEqual(temporary, target)
        self.assertEqual(temporary.parent, target.parent)
        self.assertEqual(target, self.code / app_update.UPDATE_CHANNEL_FILE)
        self.assertFalse(temporary.exists())
        self.assertEqual(
            list(target.parent.glob(f".{target.name}.*.tmp")), []
        )

    def test_atomic_replace_failure_keeps_old_channel(self) -> None:
        app_update.write_update_channel(self.code, "github")
        path = self.code / app_update.UPDATE_CHANNEL_FILE
        before = path.read_bytes()
        with mock.patch.object(
            app_update.os, "replace", side_effect=OSError("模拟替换失败")
        ):
            with self.assertRaisesRegex(OSError, "模拟替换失败"):
                app_update.write_update_channel(self.code, "gitee")
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(app_update.read_update_channel(self.code), "github")
        self.assertEqual(list(path.parent.glob(f".{path.name}.*.tmp")), [])

    def test_channel_protection_and_gitee_commit_survive_apply(self) -> None:
        remote = "a" * 40
        app_update.write_update_channel(self.code, "gitee")
        zip_path = self.base / "update.zip"
        _make_zip(zip_path)
        with zipfile.ZipFile(zip_path, "a") as zf:
            zf.writestr(
                app_update.UPDATE_CHANNEL_FILE, '{"channel": "github"}'
            )
        result = app_update.apply_from_zip(
            zip_path, self.code, source=f"gitee:{remote}"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(app_update.read_update_channel(self.code), "gitee")
        stored = app_update.read_version(self.code)
        self.assertEqual(stored["source"], f"gitee:{remote}")
        self.assertEqual(stored["commit"], remote[:12])


class IndependentGiteeVersionTests(unittest.TestCase):
    """Gitee 的 head、祖先、检查与回填均不触碰 GitHub。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)
        self.remote = "b" * 40

    @staticmethod
    def _commit(sha: str, message: str) -> dict:
        return {
            "sha": sha,
            "commit": {
                "message": message,
                "committer": {"date": "2026-12-22T12:00:00Z"},
            },
        }

    @classmethod
    def _listing(cls, *entries: dict) -> bytes:
        return json.dumps(list(entries)).encode("utf-8")

    def test_check_for_update_gitee_head_ancestor_and_backfill(self) -> None:
        app_update.write_update_channel(self.code, "gitee")
        (self.code / "version.json").write_text(
            json.dumps({"source": "gitee:abc123", "commit": "abc123"}),
            encoding="utf-8",
        )
        head_url = app_update._gitee_commits_url(
            app_update.GITEE_REPO, app_update.DEFAULT_BRANCH, 1
        )
        ancestor_url = app_update._gitee_commits_url(
            app_update.GITEE_REPO, app_update.DEFAULT_BRANCH, 30
        )
        backfill_url = app_update._gitee_commits_url(
            app_update.GITEE_REPO, "abc123", 1
        )
        opener = _FakeOpener(
            {
                head_url: self._listing(
                    self._commit(self.remote, "chore: 同步镜像")
                ),
                ancestor_url: self._listing(
                    self._commit(self.remote, "chore: 同步镜像"),
                    self._commit("c" * 40, "fix: v5.23 双渠道更新"),
                ),
                backfill_url: self._listing(
                    self._commit("abc123", "feat: v5.22 本地版本回填")
                ),
            }
        )
        with mock.patch.object(app_update, "_direct_opener", return_value=opener):
            result = app_update.check_for_update(self.code)
        self.assertTrue(result["ok"])
        self.assertTrue(result["update_available"])
        self.assertEqual(result["channel"], "gitee")
        self.assertEqual(result["remote"]["version"], "V5.23")
        self.assertEqual(result["local"]["version"], "V5.22")
        self.assertEqual(app_update.read_version(self.code)["commit"], "abc123")
        self.assertEqual(
            opener.requests, [head_url, ancestor_url, backfill_url]
        )
        self.assertFalse(
            any("github" in url.lower() for url in opener.requests)
        )

    def test_gitee_backfill_uses_versioned_ancestor_only(self) -> None:
        (self.code / "version.json").write_text(
            json.dumps({"source": "gitee:def456", "commit": "def456"}),
            encoding="utf-8",
        )
        head_url = app_update._gitee_commits_url(
            app_update.GITEE_REPO, "def456", 1
        )
        ancestor_url = app_update._gitee_commits_url(
            app_update.GITEE_REPO, "def456", 30
        )
        opener = _FakeOpener(
            {
                head_url: self._listing(
                    self._commit("def456", "chore: 更新素材")
                ),
                ancestor_url: self._listing(
                    self._commit("def456", "chore: 更新素材"),
                    self._commit("e" * 40, "feat: v5.21 镜像归档"),
                ),
            }
        )
        with mock.patch.object(app_update, "_direct_opener", return_value=opener):
            self.assertTrue(
                app_update.backfill_local_release(self.code, channel="gitee")
            )
        self.assertEqual(app_update.read_version(self.code)["version"], "V5.21")
        self.assertEqual(opener.requests, [head_url, ancestor_url])
        self.assertFalse(
            any("github" in url.lower() for url in opener.requests)
        )


class IndependentChannelApplyTests(unittest.TestCase):
    """手动渠道严格隔离；无 Content-Length 的 Gitee 归档仍可更新。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = _make_code_root(self.base)
        self.remote = "a" * 40
        flat_zip = self.base / "flat.zip"
        _make_zip(flat_zip)
        self.flat_bytes = flat_zip.read_bytes()
        self.nested_bytes = GiteeSpeedSelectionTests._repo_root_zip_bytes(
            f"San_simulator-u-{self.remote[:12]}"
        )
        self.gitee_url = app_update._gitee_tag_url(
            app_update.GITEE_REPO, self.remote
        )

    @staticmethod
    def _commit(sha: str, message: str) -> dict:
        return {
            "sha": sha,
            "commit": {
                "message": message,
                "committer": {"date": "2026-12-22T12:00:00Z"},
            },
        }

    def _gitee_head(self) -> bytes:
        return json.dumps(
            [self._commit(self.remote, "feat: v5.23 独立双渠道")]
        ).encode("utf-8")

    def test_saved_gitee_unknown_size_zero_github_and_commit(self) -> None:
        app_update.write_update_channel(self.code, "gitee")

        class _UnknownLengthOpener(_FakeOpener):
            def open(self, request, timeout: float = 0):
                response = super().open(request, timeout)
                if request.full_url.endswith(".zip"):
                    return _FakeResponse(
                        response.read(), content_length=False, status=response.status
                    )
                return response

        opener = _UnknownLengthOpener(
            {
                "per_page=1": self._gitee_head(),
                self.gitee_url: self.nested_bytes,
            }
        )
        recorder = _ProgressRecorder()
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ), mock.patch.object(
            app_update,
            "_release_manifest",
            side_effect=AssertionError("Gitee 不得读取 GitHub manifest"),
        ), mock.patch.object(
            app_update,
            "_probe_rank",
            side_effect=AssertionError("手动 Gitee 不得做跨渠道测速"),
        ):
            result = app_update.apply_from_github(self.code, progress=recorder)
        self.assertTrue(result["ok"])
        stored = app_update.read_version(self.code)
        self.assertEqual(stored["source"], f"gitee:{self.remote}")
        self.assertEqual(stored["commit"], self.remote[:12])
        self.assertEqual(stored["version"], "V5.23")
        self.assertEqual(app_update.read_update_channel(self.code), "gitee")
        self.assertTrue(opener.requests)
        self.assertFalse(
            any("github" in url.lower() for url in opener.requests)
        )
        downloads = [call for call in recorder.calls if call[0] == "download"]
        self.assertTrue(downloads)
        self.assertTrue(all(call[2] == 0 for call in downloads))
        self.assertEqual(downloads[-1][1], len(self.nested_bytes))

    def test_manual_gitee_missing_tag_is_clear_without_fallback(self) -> None:
        opener = _FakeOpener({"per_page=1": self._gitee_head()})
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ), mock.patch.object(
            app_update, "_DOWNLOAD_RETRY_BACKOFF", (0.0,)
        ):
            with self.assertRaisesRegex(
                app_update.UpdateError,
                "Gitee 镜像尚未同步标签.*不会回退 GitHub",
            ):
                app_update.apply_from_github(self.code, channel="gitee")
        self.assertIn(self.gitee_url, opener.requests)
        self.assertFalse(
            any("github" in url.lower() for url in opener.requests)
        )
        self.assertFalse((self.code / "version.json").exists())
        self.assertEqual(
            (self.code / "battle_arena" / "web_server.py").read_text(
                encoding="utf-8"
            ),
            "# 旧版",
        )

    def test_explicit_github_overrides_saved_gitee_and_skips_gitee(self) -> None:
        app_update.write_update_channel(self.code, "gitee")
        opener = _FakeOpener(
            {
                "/commits/main": json.dumps(
                    self._commit(self.remote, "feat: v5.23 GitHub 渠道")
                ).encode("utf-8"),
                "codeload.github.com/": self.flat_bytes,
            }
        )
        with mock.patch.object(
            app_update, "_direct_opener", return_value=opener
        ), mock.patch.object(
            app_update, "DOWNLOAD_MIRRORS", ()
        ), mock.patch.object(
            app_update,
            "_probe_rank",
            side_effect=AssertionError("手动 GitHub 不得探测 Gitee"),
        ):
            result = app_update.apply_from_github(self.code, channel="github")
        self.assertTrue(result["ok"])
        self.assertEqual(app_update.read_version(self.code)["source"], f"github:{self.remote}")
        self.assertTrue(opener.requests)
        self.assertFalse(
            any("gitee" in url.lower() for url in opener.requests)
        )
        self.assertFalse(
            any("/archive/refs/tags/" in url for url in opener.requests)
        )

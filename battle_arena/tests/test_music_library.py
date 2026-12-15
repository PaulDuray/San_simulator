# -*- coding:utf-8 -*-
"""本地音乐库测试；全部使用临时目录与合成字节，不读取真实音频。

v5.08 追加：音乐随 Git/更新包共享后的语义——同名文件仓库/zip 优先、
本地独有保留、general_data 不受影响，以及 .gitignore 不再排除音频。
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from battle_arena import app_update
from battle_arena.music_library import (
    MusicLibraryError,
    import_music_file,
    list_music_files,
    load_music_file,
    music_directory,
)


class MusicLibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.root = self.base / "music"

    def test_first_list_creates_directory(self) -> None:
        self.assertFalse(self.root.exists())
        self.assertEqual(list_music_files(self.root), [])
        self.assertTrue(self.root.is_dir())
        self.assertEqual(music_directory(self.root), self.root.resolve())

    def test_supported_extensions_filtering_and_casefold_sorting(self) -> None:
        self.root.mkdir()
        payloads = {
            "z-last.mp3": b"mp3",
            "Alpha.OGG": b"ogg-data",
            "beta.wav": b"wav",
            "middle.M4A": b"m4a-data",
        }
        for name, payload in payloads.items():
            (self.root / name).write_bytes(payload)
        (self.root / "notes.txt").write_text("ignored", encoding="utf-8")
        (self.root / "README.md").write_text("ignored", encoding="utf-8")
        (self.root / "directory.mp3").mkdir()

        self.assertEqual(
            list_music_files(self.root),
            [
                {"name": "Alpha.OGG", "size": 8},
                {"name": "beta.wav", "size": 3},
                {"name": "middle.M4A", "size": 8},
                {"name": "z-last.mp3", "size": 3},
            ],
        )

    def test_read_returns_identical_bytes_and_fixed_mime(self) -> None:
        expected = {
            "track.mp3": (b"\x00mp3 synthetic\xff", "audio/mpeg"),
            "track.ogg": (b"\x00ogg synthetic\xff", "audio/ogg"),
            "track.wav": (b"\x00wav synthetic\xff", "audio/wav"),
            "track.m4a": (b"\x00m4a synthetic\xff", "audio/mp4"),
        }
        for name, (payload, mime) in expected.items():
            with self.subTest(name=name):
                imported = import_music_file(name, payload, music_dir=self.root)
                self.assertEqual(imported, {"name": name, "size": len(payload)})
                self.assertEqual(
                    load_music_file(name, music_dir=self.root), (payload, mime)
                )
                self.assertEqual((self.root / name).read_bytes(), payload)

    def test_duplicate_import_gets_unique_name_without_overwrite(self) -> None:
        first = import_music_file("song.mp3", b"first", music_dir=self.root)
        second = import_music_file("song.mp3", b"second", music_dir=self.root)
        third = import_music_file("song.mp3", b"third", music_dir=self.root)

        self.assertEqual(first["name"], "song.mp3")
        self.assertEqual(second["name"], "song (1).mp3")
        self.assertEqual(third["name"], "song (2).mp3")
        self.assertEqual(load_music_file("song.mp3", music_dir=self.root)[0], b"first")
        self.assertEqual(
            load_music_file("song (1).mp3", music_dir=self.root)[0], b"second"
        )
        self.assertEqual(
            load_music_file("song (2).mp3", music_dir=self.root)[0], b"third"
        )
        self.assertEqual(
            [entry["name"] for entry in list_music_files(self.root)],
            ["song (1).mp3", "song (2).mp3", "song.mp3"],
        )

    def test_rejects_absolute_traversal_unsupported_and_directory_paths(self) -> None:
        music_directory(self.root)
        (self.root / "directory.mp3").mkdir()
        invalid_names = [
            "",
            "..",
            "../outside.mp3",
            r"..\outside.mp3",
            "sub/outside.mp3",
            r"sub\outside.mp3",
            str(self.base / "absolute.mp3"),
            "notes.txt",
            "directory.mp3",
        ]
        for name in invalid_names:
            with self.subTest(name=name):
                with self.assertRaises(MusicLibraryError):
                    load_music_file(name, music_dir=self.root)
                with self.assertRaises(MusicLibraryError):
                    import_music_file(name, b"synthetic", music_dir=self.root)
        self.assertFalse((self.base / "outside.mp3").exists())

    def test_symlink_escape_is_not_listed_read_or_overwritten(self) -> None:
        music_directory(self.root)
        outside = self.base / "outside.mp3"
        outside.write_bytes(b"outside-original")
        link = self.root / "escape.mp3"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"当前环境不允许创建符号链接：{exc}")

        self.assertEqual(list_music_files(self.root), [])
        with self.assertRaises(MusicLibraryError):
            load_music_file(link.name, music_dir=self.root)
        with self.assertRaises(MusicLibraryError):
            import_music_file(link.name, b"replacement", music_dir=self.root)
        self.assertEqual(outside.read_bytes(), b"outside-original")


class MusicSharedUpdateTests(unittest.TestCase):
    """v5.08：音乐与立绘同为共享素材——在线更新时同名仓库/zip 优先，
    本地独有文件保留；本地武将养成数据仍整文件保护。"""

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.code = self.base / "code"
        pkg = self.code / "battle_arena"
        pkg.mkdir(parents=True)
        (self.code / "sgs_v2").mkdir()
        (pkg / "__init__.py").write_text("", encoding="utf-8")
        (self.code / "sgs_v2" / "__init__.py").write_text("", encoding="utf-8")
        (pkg / "web_server.py").write_text("# 旧版", encoding="utf-8")
        data = self.code / "data"
        data.mkdir()
        (data / "skills.json").write_text("{}", encoding="utf-8")
        (data / "generals.json").write_text("{}", encoding="utf-8")
        (data / "general_config.json").write_text("{}", encoding="utf-8")
        (data / "general_data.json").write_text(
            '{"general_data": {"g1": {"level": 7}}}', encoding="utf-8"
        )
        music = data / "music"
        music.mkdir()
        (music / "同名.mp3").write_bytes(b"local-same-name")
        (music / "本地独有.ogg").write_bytes(b"local-only")
        self.zip_path = self.base / "update.zip"
        with zipfile.ZipFile(self.zip_path, "w") as zf:
            zf.writestr("battle_arena/__init__.py", "")
            zf.writestr("battle_arena/web_server.py", "# 新版")
            zf.writestr("sgs_v2/__init__.py", "")
            zf.writestr("data/skills.json", "{}")
            zf.writestr("data/generals.json", "{}")
            zf.writestr("data/general_config.json", "{}")
            zf.writestr("data/music/同名.mp3", b"remote-same-name")
            zf.writestr("data/music/仓库新增.wav", b"remote-new")

    def test_update_music_remote_priority_and_local_only_preserved(self) -> None:
        result = app_update.apply_from_zip(self.zip_path, self.code)
        self.assertTrue(result["ok"])
        music = self.code / "data" / "music"
        # 同名文件仓库/zip 优先（旧规则本地优先已移除）
        self.assertEqual((music / "同名.mp3").read_bytes(), b"remote-same-name")
        # 本地独有音频保留，仓库新增进入
        self.assertEqual((music / "本地独有.ogg").read_bytes(), b"local-only")
        self.assertEqual((music / "仓库新增.wav").read_bytes(), b"remote-new")
        # 本地武将养成数据不受共享素材规则影响
        self.assertEqual(
            json.loads(
                (self.code / "data" / "general_data.json").read_text(
                    encoding="utf-8"
                )
            )["general_data"]["g1"]["level"],
            7,
        )
        # 更新后的目录仍可被音乐库正常列出（共享文件即库文件）
        self.assertEqual(
            [entry["name"] for entry in list_music_files(music)],
            ["仓库新增.wav", "同名.mp3", "本地独有.ogg"],
        )

    def test_music_files_are_not_git_ignored(self) -> None:
        """battle_arena/.gitignore 已删除 data/music/* 及例外：音频可入 Git。"""
        repo = Path(__file__).resolve().parents[2]
        probe = subprocess.run(
            [
                "git", "-C", str(repo), "check-ignore", "-q",
                "battle_arena/data/music/共享曲目.mp3",
            ],
            capture_output=True,
        )
        if probe.returncode not in (0, 1):
            self.skipTest(f"git check-ignore 不可用：{probe.stderr!r}")
        # check-ignore：0 = 被忽略（共享后不允许），1 = 未忽略（期望）
        self.assertEqual(probe.returncode, 1, "音乐文件仍被 .gitignore 排除")


if __name__ == "__main__":
    unittest.main()

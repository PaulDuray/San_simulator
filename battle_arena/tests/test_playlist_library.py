# -*- coding:utf-8 -*-
"""本机播放列表数据层测试；全部文件均位于临时目录。"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from battle_arena import app_update, playlist_library
from battle_arena.playlist_library import (
    MAX_TITLE_LENGTH,
    PLAYLIST_KEYS,
    PlaylistLibraryError,
    add_songs,
    create_playlist,
    delete_playlist,
    list_playlists,
    pin_playlist,
    playlists_path,
    remove_songs,
    update_playlist,
)


class PlaylistLibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.base = Path(self._temp.name)
        self.data_dir = self.base / "data"
        self.music_dir = self.data_dir / "music"
        self.music_dir.mkdir(parents=True)
        self.payloads = {
            "a.mp3": b"audio-a",
            "b.ogg": b"audio-b",
            "c.wav": b"audio-c",
        }
        for name, payload in self.payloads.items():
            (self.music_dir / name).write_bytes(payload)

    def create(self, title: str = "列表", **kwargs):
        return create_playlist(
            title,
            data_dir=self.data_dir,
            music_dir=self.music_dir,
            **kwargs,
        )

    def test_crud_schema_order_and_complete_latest_lists(self) -> None:
        path = playlists_path(self.data_dir)
        self.assertEqual(list_playlists(self.data_dir), [])
        self.assertFalse(path.exists())

        created = self.create(
            "  夜间战斗  ",
            description="  固定顺序  ",
            mode="shuffle",
            songs=["a.mp3"],
        )
        entry = created["playlist"]
        self.assertEqual(set(entry), PLAYLIST_KEYS)
        self.assertEqual(entry["title"], "夜间战斗")
        self.assertEqual(entry["description"], "固定顺序")
        self.assertEqual(entry["mode"], "shuffle")
        self.assertEqual(entry["songs"], ["a.mp3"])
        self.assertFalse(entry["pinned"])
        self.assertEqual(created["playlists"], [entry])
        document = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(document["schema_version"], 1)
        self.assertEqual(document["playlists"], [entry])

        updated = update_playlist(
            entry["id"],
            title="改名",
            description="新简介",
            mode="single",
            data_dir=self.data_dir,
            music_dir=self.music_dir,
        )
        self.assertEqual(updated["playlist"]["title"], "改名")
        self.assertEqual(updated["playlist"]["description"], "新简介")
        self.assertEqual(updated["playlist"]["mode"], "single")
        self.assertEqual(updated["playlist"]["songs"], ["a.mp3"])
        self.assertEqual(updated["playlist"]["created_at"], entry["created_at"])
        self.assertEqual(updated["playlists"], [updated["playlist"]])

        deleted = delete_playlist(entry["id"], data_dir=self.data_dir)
        self.assertEqual(deleted["deleted_id"], entry["id"])
        self.assertEqual(deleted["playlists"], [])
        self.assertEqual(list_playlists(self.data_dir), [])

    def test_title_description_mode_validation_leaves_file_unchanged(self) -> None:
        path = playlists_path(self.data_dir)
        for title in ("", "   ", None, 7, "x" * (MAX_TITLE_LENGTH + 1)):
            with self.subTest(title=title):
                with self.assertRaises(PlaylistLibraryError):
                    self.create(title)
                self.assertFalse(path.exists())

        entry = self.create("合法标题")["playlist"]
        before = path.read_bytes()
        invalid_updates = (
            {"title": " "},
            {"description": "x" * 501},
            {"mode": "random"},
            {"pinned": "yes"},
        )
        for changes in invalid_updates:
            with self.subTest(changes=changes):
                with self.assertRaises(PlaylistLibraryError):
                    update_playlist(
                        entry["id"],
                        **changes,
                        data_dir=self.data_dir,
                        music_dir=self.music_dir,
                    )
                self.assertEqual(path.read_bytes(), before)

    def test_only_one_pinned_and_previous_pinned_becomes_second(self) -> None:
        first = self.create("甲")["playlist"]
        second = self.create("乙")["playlist"]
        third = self.create("丙")["playlist"]

        pinned = pin_playlist(first["id"], data_dir=self.data_dir)
        self.assertEqual(
            [item["id"] for item in pinned["playlists"]],
            [first["id"], second["id"], third["id"]],
        )
        self.assertEqual(
            [item["pinned"] for item in pinned["playlists"]],
            [True, False, False],
        )

        pinned = pin_playlist(third["id"], data_dir=self.data_dir)
        self.assertEqual(
            [item["id"] for item in pinned["playlists"]],
            [third["id"], first["id"], second["id"]],
        )
        self.assertEqual(
            [item["pinned"] for item in pinned["playlists"]],
            [True, False, False],
        )
        self.assertEqual(pinned["playlists"][1]["title"], "甲")

        pinned = pin_playlist(second["id"], data_dir=self.data_dir)
        self.assertEqual(
            [item["id"] for item in pinned["playlists"]],
            [second["id"], third["id"], first["id"]],
        )
        self.assertEqual(sum(item["pinned"] for item in pinned["playlists"]), 1)

    def test_add_single_multiple_and_duplicates_preserve_input_order(self) -> None:
        entry = self.create("歌曲", songs=["a.mp3"])["playlist"]
        single = add_songs(
            entry["id"],
            ["b.ogg"],
            data_dir=self.data_dir,
            music_dir=self.music_dir,
        )
        self.assertEqual(single["playlist"]["songs"], ["a.mp3", "b.ogg"])
        self.assertEqual(single["duplicates"], [])

        multiple = add_songs(
            entry["id"],
            ["a.mp3", "c.wav", "b.ogg", "c.wav"],
            data_dir=self.data_dir,
            music_dir=self.music_dir,
        )
        self.assertEqual(
            multiple["playlist"]["songs"], ["a.mp3", "b.ogg", "c.wav"]
        )
        self.assertEqual(multiple["duplicates"], ["a.mp3", "b.ogg", "c.wav"])
        self.assertEqual(multiple["playlists"], [multiple["playlist"]])

        path = playlists_path(self.data_dir)
        before = path.read_bytes()
        with mock.patch.object(playlist_library.os, "replace") as replace:
            duplicates_only = add_songs(
                entry["id"],
                ["a.mp3", "b.ogg"],
                data_dir=self.data_dir,
                music_dir=self.music_dir,
            )
        replace.assert_not_called()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(duplicates_only["duplicates"], ["a.mp3", "b.ogg"])

    def test_remove_songs_and_delete_never_touch_music_files(self) -> None:
        entry = self.create(
            "删引用", songs=["a.mp3", "b.ogg", "c.wav"]
        )["playlist"]
        removed = remove_songs(
            entry["id"],
            ["a.mp3", "c.wav"],
            data_dir=self.data_dir,
            music_dir=self.music_dir,
        )
        self.assertEqual(removed["playlist"]["songs"], ["b.ogg"])
        for name, payload in self.payloads.items():
            self.assertEqual((self.music_dir / name).read_bytes(), payload)

        delete_playlist(entry["id"], data_dir=self.data_dir)
        for name, payload in self.payloads.items():
            self.assertEqual((self.music_dir / name).read_bytes(), payload)

    def test_invalid_song_paths_reject_whole_request_without_partial_write(self) -> None:
        entry = self.create("路径校验", songs=["a.mp3"])["playlist"]
        path = playlists_path(self.data_dir)
        before = path.read_bytes()
        invalid_names = (
            "../outside.mp3",
            r"..\outside.mp3",
            str(self.base / "absolute.mp3"),
            "sub/outside.mp3",
            r"sub\outside.mp3",
            "notes.txt",
        )
        for invalid in invalid_names:
            with self.subTest(invalid=invalid):
                with self.assertRaises(PlaylistLibraryError) as caught:
                    add_songs(
                        entry["id"],
                        ["b.ogg", invalid],
                        data_dir=self.data_dir,
                        music_dir=self.music_dir,
                    )
                self.assertIn("songs[1]", str(caught.exception))
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(
                    list_playlists(self.data_dir)[0]["songs"], ["a.mp3"]
                )
        self.assertFalse((self.data_dir.parent / "outside.mp3").exists())

    def test_missing_file_references_are_retained(self) -> None:
        entry = self.create(
            "缺失也可保存", songs=["missing.mp3", "a.mp3"]
        )["playlist"]
        self.assertEqual(entry["songs"], ["missing.mp3", "a.mp3"])
        self.assertEqual(
            list_playlists(self.data_dir)[0]["songs"],
            ["missing.mp3", "a.mp3"],
        )
        updated = update_playlist(
            entry["id"],
            title="只改标题",
            data_dir=self.data_dir,
            music_dir=self.music_dir,
        )
        self.assertEqual(
            updated["playlist"]["songs"], ["missing.mp3", "a.mp3"]
        )
        added = add_songs(
            entry["id"],
            ["later.ogg"],
            data_dir=self.data_dir,
            music_dir=self.music_dir,
        )
        self.assertEqual(
            added["playlist"]["songs"],
            ["missing.mp3", "a.mp3", "later.ogg"],
        )

    def test_atomic_write_uses_same_directory_replace(self) -> None:
        replacements: list[tuple[Path, Path]] = []
        real_replace = os.replace

        def recording_replace(src, dst):
            replacements.append((Path(src), Path(dst)))
            return real_replace(src, dst)

        with mock.patch.object(
            playlist_library.os, "replace", side_effect=recording_replace
        ):
            created = self.create("原子写")
        self.assertEqual(len(replacements), 1)
        temporary, target = replacements[0]
        self.assertNotEqual(temporary, target)
        self.assertEqual(temporary.parent, target.parent)
        self.assertEqual(target, playlists_path(self.data_dir))
        self.assertFalse(temporary.exists())
        self.assertEqual(created["playlists"], list_playlists(self.data_dir))

    def test_replace_failure_preserves_old_bytes_and_cleans_temp(self) -> None:
        entry = self.create("旧标题")["playlist"]
        path = playlists_path(self.data_dir)
        before = path.read_bytes()
        with mock.patch.object(
            playlist_library.os, "replace", side_effect=OSError("模拟替换失败")
        ):
            with self.assertRaisesRegex(PlaylistLibraryError, "无法保存播放列表"):
                update_playlist(
                    entry["id"],
                    title="不应落盘",
                    data_dir=self.data_dir,
                    music_dir=self.music_dir,
                )
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list_playlists(self.data_dir)[0]["title"], "旧标题")
        self.assertEqual(list(path.parent.glob(f".{path.name}.*.tmp")), [])

    def test_playlists_file_is_git_ignored_and_update_protected(self) -> None:
        repo = Path(__file__).resolve().parents[2]
        probe = subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "check-ignore",
                "-q",
                "--",
                "battle_arena/data/playlists.json",
            ],
            capture_output=True,
        )
        if probe.returncode not in (0, 1):
            self.skipTest(f"git check-ignore 不可用：{probe.stderr!r}")
        self.assertEqual(probe.returncode, 0, "播放列表本机文件必须被 Git 忽略")
        self.assertIn("data/playlists.json", app_update.PROTECTED_FILES)


if __name__ == "__main__":
    unittest.main()

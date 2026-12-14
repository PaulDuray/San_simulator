# -*- coding:utf-8 -*-
"""队伍配置持久化、合并与 PC 发布前同步测试。"""

from __future__ import annotations

import io
import json
import tempfile
import unittest
import urllib.error
import uuid
from pathlib import Path
from unittest.mock import patch

from battle_arena import team_data
from tools import sync_team_data as sync_tool


def make_slot(
    general_uid: str,
    *,
    troops: int = 3000,
    inherent_skill_uid: str | None = None,
) -> dict:
    return {
        "general_uid": general_uid,
        "troops": troops,
        "troop_type": "SHIELD",
        "inherent_skill_uid": inherent_skill_uid,
        "carried_skill_uids": [None, None],
    }


def make_entry(
    name: str,
    *,
    team_id: str | None = None,
    general_uids: tuple[str, ...] = (),
) -> dict:
    slots = [make_slot(uid) for uid in general_uids]
    slots.extend([None] * (3 - len(slots)))
    return {
        "team_id": team_id or str(uuid.uuid4()),
        "name": name,
        "team_troop_type": None,
        "slots": slots,
    }


def make_document(*entries: dict) -> dict:
    return {
        "schema_version": 1,
        "teams": {entry["team_id"]: entry for entry in entries},
    }


class TeamDataTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self._temp.name) / "data"
        self.data_dir.mkdir()
        self.path = team_data.team_data_path(self.data_dir)

    def tearDown(self) -> None:
        self._temp.cleanup()

    def test_schema_crud_and_ready_threshold(self) -> None:
        entry = team_data.create_team("草稿", data_dir=self.data_dir)
        self.assertEqual(
            set(entry), {"team_id", "name", "team_troop_type", "slots"}
        )
        self.assertEqual(str(uuid.UUID(entry["team_id"])), entry["team_id"])
        self.assertEqual(entry["slots"], [None, None, None])
        self.assertFalse(team_data.public_team(entry)["ready"])

        for count in range(4):
            with self.subTest(count=count):
                updated = team_data.update_team(
                    {
                        **entry,
                        "slots": [
                            make_slot(f"general_{index}") if index < count else None
                            for index in range(3)
                        ],
                    },
                    data_dir=self.data_dir,
                )
                self.assertEqual(team_data.is_ready(updated), count == 3)
                self.assertEqual(team_data.public_team(updated)["ready"], count == 3)
                stored = team_data.load_document(self.path)["teams"][entry["team_id"]]
                self.assertNotIn("ready", stored)
                self.assertNotIn("status", stored)

        self.assertEqual(
            team_data.delete_team(entry["team_id"], data_dir=self.data_dir),
            entry["team_id"],
        )
        self.assertEqual(team_data.list_teams(self.data_dir), [])

    def test_schema_rejects_extra_snapshots_and_malformed_slots(self) -> None:
        entry = make_entry("schema", general_uids=("g1",))
        with self.assertRaisesRegex(team_data.TeamDataError, "只能包含"):
            team_data.validate_team_entry({**entry, "level": 50})
        with self.assertRaisesRegex(team_data.TeamDataError, "3 个槽位"):
            team_data.validate_team_entry({**entry, "slots": [None]})
        malformed = dict(entry)
        malformed["slots"] = [{**make_slot("g1"), "level": 50}, None, None]
        with self.assertRaisesRegex(team_data.TeamDataError, "只能包含"):
            team_data.validate_team_entry(malformed)
        with self.assertRaisesRegex(team_data.TeamDataError, "不能小于 1"):
            team_data.validate_team_entry(
                {**entry, "slots": [make_slot("g1", troops=0), None, None]}
            )
        with self.assertRaisesRegex(team_data.TeamDataError, "schema_version"):
            team_data.validate_document({"schema_version": 2, "teams": {}})

    def test_name_nfkc_strip_casefold_uniqueness(self) -> None:
        first = team_data.create_team("  Ｆｏｏ  ", data_dir=self.data_dir)
        self.assertEqual(first["name"], "Foo")
        with self.assertRaisesRegex(team_data.TeamDataError, "已存在"):
            team_data.create_team("foo", data_dir=self.data_dir)
        second = team_data.create_team("BAR", data_dir=self.data_dir)
        before = self.path.read_bytes()
        with self.assertRaisesRegex(team_data.TeamDataError, "已存在"):
            team_data.update_team(
                {**first, "name": "  ｂａｒ  "}, data_dir=self.data_dir
            )
        self.assertEqual(self.path.read_bytes(), before)
        renamed = team_data.update_team(
            {**second, "name": "  新名称  "}, data_dir=self.data_dir
        )
        self.assertEqual(renamed["name"], "新名称")

    def test_atomic_write_failure_preserves_original(self) -> None:
        original = make_entry("原数据")
        team_data.write_document(self.path, make_document(original))
        before = self.path.read_bytes()
        with patch("battle_arena.team_data.os.replace", side_effect=OSError("模拟失败")):
            with self.assertRaisesRegex(OSError, "模拟失败"):
                team_data.write_document(
                    self.path, make_document(original, make_entry("新数据"))
                )
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.data_dir.glob(".team_data.json.*.tmp")), [])

    def test_merge_local_name_priority_union_and_missing_reference_tolerance(self) -> None:
        local_same = make_entry(
            "Ｆｏｏ", general_uids=("local_missing_general",)
        )
        remote_same = make_entry(
            "foo", general_uids=("remote_missing_general",)
        )
        local_only = make_entry("本机独有")
        remote_only = make_entry(
            "远端独有",
            general_uids=("another_missing_general",),
        )
        remote_only["slots"][0]["inherent_skill_uid"] = "missing_skill"
        remote_only["slots"][0]["carried_skill_uids"] = ["missing_carried", None]

        merged = team_data.merge_team_documents(
            make_document(local_same, local_only),
            make_document(remote_same, remote_only),
        )
        teams = list(merged["teams"].values())
        self.assertEqual(
            [team["name"] for team in teams], ["Foo", "本机独有", "远端独有"]
        )
        self.assertEqual(teams[0]["team_id"], local_same["team_id"])
        self.assertEqual(
            teams[0]["slots"][0]["general_uid"], "local_missing_general"
        )
        self.assertEqual(teams[2]["slots"][0]["general_uid"], "another_missing_general")
        self.assertEqual(teams[2]["slots"][0]["inherent_skill_uid"], "missing_skill")
        self.assertEqual(
            teams[2]["slots"][0]["carried_skill_uids"], ["missing_carried", None]
        )

    def test_delete_and_rename_do_not_create_remote_tombstones(self) -> None:
        original = make_entry("原名称")
        remote_path = self.data_dir.parent / "remote.json"
        team_data.write_document(remote_path, make_document(original))
        team_data.write_document(self.path, make_document(original))
        remote_before = remote_path.read_bytes()

        team_data.delete_team(original["team_id"], data_dir=self.data_dir)
        self.assertEqual(team_data.list_teams(self.data_dir), [])
        self.assertEqual(remote_path.read_bytes(), remote_before)

        # 无墓碑：之后再次合并时，远端仍存在的名称会作为远端独有项补回。
        restored = team_data.merge_remote_into_file(
            self.path, team_data.load_document(remote_path)
        )
        self.assertEqual([team["name"] for team in restored["teams"].values()], ["原名称"])
        renamed = team_data.update_team(
            {**original, "name": "本机新名称"}, data_dir=self.data_dir
        )
        merged = team_data.merge_remote_into_file(
            self.path, team_data.load_document(remote_path)
        )
        self.assertEqual(
            {team["name"] for team in merged["teams"].values()},
            {"本机新名称", "原名称"},
        )
        self.assertEqual(renamed["team_id"], original["team_id"])

    @patch("tools.sync_team_data.urllib.request.urlopen")
    def test_sync_remote_mock_merges_local_priority(self, urlopen) -> None:
        local_same = make_entry("同名", general_uids=("local_general",))
        local_only = make_entry("本机独有")
        remote_same = make_entry("同名", general_uids=("remote_general",))
        remote_only = make_entry("远端独有")
        team_data.write_document(
            self.path, make_document(local_same, local_only)
        )
        response = io.BytesIO(
            json.dumps(
                make_document(remote_same, remote_only), ensure_ascii=False
            ).encode("utf-8")
        )
        urlopen.return_value = response

        merged = sync_tool.sync_team_data(self.data_dir)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, sync_tool.REMOTE_TEAM_DATA_URL)
        teams = list(merged["teams"].values())
        self.assertEqual(len(teams), 3)
        self.assertEqual(teams[0]["team_id"], local_same["team_id"])
        self.assertEqual(teams[0]["slots"][0]["general_uid"], "local_general")
        self.assertIn("远端独有", {team["name"] for team in teams})

    @patch("tools.sync_team_data.urllib.request.urlopen")
    def test_sync_remote_404_is_empty(self, urlopen) -> None:
        local = make_entry("保留本机")
        team_data.write_document(self.path, make_document(local))
        urlopen.side_effect = urllib.error.HTTPError(
            sync_tool.REMOTE_TEAM_DATA_URL, 404, "Not Found", None, None
        )
        merged = sync_tool.sync_team_data(self.data_dir)
        self.assertEqual(list(merged["teams"]), [local["team_id"]])


if __name__ == "__main__":
    unittest.main()

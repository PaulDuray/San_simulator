# -*- coding:utf-8 -*-
"""本机播放列表持久化：数组保序、文件名引用与原子写（仅标准库）。"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .music_library import (
    MusicLibraryError,
    _validated_name,
    list_music_files,
)
from .team_data import _locked

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
PLAYLISTS_FILENAME = "playlists.json"
SCHEMA_VERSION = 1
PLAYLIST_MODES = frozenset({"loop", "shuffle", "single"})
MAX_TITLE_LENGTH = 80
MAX_DESCRIPTION_LENGTH = 500
PLAYLIST_KEYS = frozenset(
    {
        "id",
        "title",
        "description",
        "mode",
        "songs",
        "pinned",
        "created_at",
        "updated_at",
    }
)
_UNSET = object()


class PlaylistLibraryError(ValueError):
    """播放列表文件、字段或读写操作不合法。"""


def playlists_path(data_dir: str | Path = DATA_DIR) -> Path:
    return Path(data_dir) / PLAYLISTS_FILENAME


def empty_document() -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "playlists": []}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def _playlist_id(raw: Any) -> str:
    if not isinstance(raw, str):
        raise PlaylistLibraryError("播放列表 id 必须是 UUID 字符串")
    try:
        value = uuid.UUID(raw)
    except (ValueError, AttributeError) as exc:
        raise PlaylistLibraryError("播放列表 id 必须是 UUID 字符串") from exc
    if str(value) != raw:
        raise PlaylistLibraryError("播放列表 id 必须是规范的 UUID 字符串")
    return raw


def _title(raw: Any) -> str:
    if not isinstance(raw, str):
        raise PlaylistLibraryError("播放列表标题必须是非空字符串")
    title = raw.strip()
    if not title:
        raise PlaylistLibraryError("播放列表标题不能为空")
    if len(title) > MAX_TITLE_LENGTH:
        raise PlaylistLibraryError(
            f"播放列表标题不能超过 {MAX_TITLE_LENGTH} 个字符"
        )
    return title


def _description(raw: Any) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise PlaylistLibraryError("播放列表简介必须是字符串")
    description = raw.strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        raise PlaylistLibraryError(
            f"播放列表简介不能超过 {MAX_DESCRIPTION_LENGTH} 个字符"
        )
    return description


def _mode(raw: Any) -> str:
    if not isinstance(raw, str) or raw not in PLAYLIST_MODES:
        raise PlaylistLibraryError("播放模式仅支持 loop、shuffle 或 single")
    return raw


def _pinned(raw: Any) -> bool:
    if not isinstance(raw, bool):
        raise PlaylistLibraryError("pinned 必须是布尔值")
    return raw


def _song_names(raw: Any) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise PlaylistLibraryError("songs 必须是歌曲文件名数组")
    names: list[str] = []
    for index, item in enumerate(raw):
        try:
            name = _validated_name(item)
        except MusicLibraryError as exc:
            raise PlaylistLibraryError(f"songs[{index}]：{exc}") from exc
        names.append(name)
    return names


def _request_song_names(raw: Any, music_dir: str | Path) -> list[str]:
    """校验请求文件名并复用音乐目录清单；缺失引用不从数组中剔除。"""

    names = _song_names(raw)
    try:
        # 目录清单与 /api/music 使用同一套普通文件/链接过滤规则。文件当前
        # 是否存在只供前端展示判断，这里有意保留缺失文件的有效文件名引用。
        list_music_files(music_dir)
    except MusicLibraryError as exc:
        raise PlaylistLibraryError(str(exc)) from exc
    return names


def _timestamp(raw: Any, field: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise PlaylistLibraryError(f"{field} 必须是非空字符串")
    return raw


def _validate_entry(raw: Any, *, path: str = "playlist") -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise PlaylistLibraryError(f"{path} 必须是对象")
    if set(raw) != PLAYLIST_KEYS:
        raise PlaylistLibraryError(
            f"{path} 只能包含 {sorted(PLAYLIST_KEYS)}"
        )
    return {
        "id": _playlist_id(raw.get("id")),
        "title": _title(raw.get("title")),
        "description": _description(raw.get("description")),
        "mode": _mode(raw.get("mode")),
        "songs": _song_names(raw.get("songs")),
        "pinned": _pinned(raw.get("pinned")),
        "created_at": _timestamp(raw.get("created_at"), "created_at"),
        "updated_at": _timestamp(raw.get("updated_at"), "updated_at"),
    }


def validate_document(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise PlaylistLibraryError("playlists 必须是 JSON 对象")
    if set(raw) != {"schema_version", "playlists"}:
        raise PlaylistLibraryError(
            "playlists 只能包含 schema_version 和 playlists"
        )
    version = raw.get("schema_version")
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or version != SCHEMA_VERSION
    ):
        raise PlaylistLibraryError(
            f"playlists.schema_version 必须是 {SCHEMA_VERSION}"
        )
    entries_raw = raw.get("playlists")
    if not isinstance(entries_raw, list):
        raise PlaylistLibraryError("playlists.playlists 必须是数组")

    entries: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    pinned_count = 0
    for index, entry_raw in enumerate(entries_raw):
        entry = _validate_entry(entry_raw, path=f"playlists[{index}]")
        if entry["id"] in used_ids:
            raise PlaylistLibraryError(f"播放列表 id 重复：{entry['id']}")
        used_ids.add(entry["id"])
        pinned_count += int(entry["pinned"])
        entries.append(entry)
    if pinned_count > 1:
        raise PlaylistLibraryError("最多只能置顶一个播放列表")
    return {"schema_version": SCHEMA_VERSION, "playlists": entries}


def load_document(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty_document()
    except json.JSONDecodeError as exc:
        raise PlaylistLibraryError(f"{path} JSON 解析失败：{exc}") from exc
    except (OSError, UnicodeError) as exc:
        raise PlaylistLibraryError(f"无法读取 {path}：{exc}") from exc
    try:
        return validate_document(raw)
    except PlaylistLibraryError as exc:
        raise PlaylistLibraryError(f"{path}：{exc}") from exc


def _atomic_write(path: Path, document: dict[str, Any]) -> None:
    """同目录临时文件 + fsync + os.replace；失败保留旧文件并清理临时文件。"""

    descriptor = -1
    temporary: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temp_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
        )
        temporary = Path(temp_name)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            descriptor = -1
            json.dump(document, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        temporary = None
    except OSError as exc:
        raise PlaylistLibraryError(f"无法保存播放列表：{exc}") from exc
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass


@contextmanager
def _storage_lock(path: Path) -> Iterator[None]:
    try:
        with _locked(path):
            yield
    except PlaylistLibraryError:
        raise
    except OSError as exc:
        raise PlaylistLibraryError(f"无法访问播放列表文件：{exc}") from exc


def _music_dir(data_dir: str | Path, music_dir: str | Path | None) -> Path:
    return Path(data_dir) / "music" if music_dir is None else Path(music_dir)


def _find_entry(document: dict[str, Any], playlist_id: str) -> dict[str, Any]:
    for entry in document["playlists"]:
        if entry["id"] == playlist_id:
            return entry
    raise PlaylistLibraryError(f"未知播放列表：{playlist_id}")


def _result(
    document: dict[str, Any], entry: dict[str, Any] | None = None
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "playlists": copy.deepcopy(document["playlists"])
    }
    if entry is not None:
        result["playlist"] = copy.deepcopy(entry)
    return result


def _pin_entry(document: dict[str, Any], entry: dict[str, Any]) -> None:
    entries = document["playlists"]
    entries.remove(entry)
    entries.insert(0, entry)
    timestamp = _now()
    for item in entries:
        pinned = item is entry
        if item["pinned"] != pinned:
            item["pinned"] = pinned
            item["updated_at"] = timestamp


def list_playlists(data_dir: str | Path = DATA_DIR) -> list[dict[str, Any]]:
    path = playlists_path(data_dir)
    with _storage_lock(path):
        document = load_document(path)
    return copy.deepcopy(document["playlists"])


def create_playlist(
    title: Any,
    *,
    description: Any = "",
    mode: Any = "loop",
    songs: Any = None,
    pinned: Any = False,
    data_dir: str | Path = DATA_DIR,
    music_dir: str | Path | None = None,
) -> dict[str, Any]:
    title = _title(title)
    description = _description(description)
    mode = _mode(mode)
    pinned = _pinned(pinned)
    songs = _request_song_names(
        songs, _music_dir(data_dir, music_dir)
    )
    path = playlists_path(data_dir)
    with _storage_lock(path):
        document = load_document(path)
        used_ids = {entry["id"] for entry in document["playlists"]}
        playlist_id = str(uuid.uuid4())
        while playlist_id in used_ids:
            playlist_id = str(uuid.uuid4())
        timestamp = _now()
        entry = {
            "id": playlist_id,
            "title": title,
            "description": description,
            "mode": mode,
            "songs": songs,
            "pinned": False,
            "created_at": timestamp,
            "updated_at": timestamp,
        }
        document["playlists"].append(entry)
        if pinned:
            _pin_entry(document, entry)
        _atomic_write(path, document)
        return _result(document, entry)


def update_playlist(
    playlist_id: Any,
    *,
    title: Any = _UNSET,
    description: Any = _UNSET,
    mode: Any = _UNSET,
    songs: Any = _UNSET,
    pinned: Any = _UNSET,
    data_dir: str | Path = DATA_DIR,
    music_dir: str | Path | None = None,
) -> dict[str, Any]:
    playlist_id = _playlist_id(playlist_id)
    values: dict[str, Any] = {}
    if title is not _UNSET:
        values["title"] = _title(title)
    if description is not _UNSET:
        values["description"] = _description(description)
    if mode is not _UNSET:
        values["mode"] = _mode(mode)
    if songs is not _UNSET:
        values["songs"] = _request_song_names(
            songs, _music_dir(data_dir, music_dir)
        )
    if pinned is not _UNSET:
        values["pinned"] = _pinned(pinned)

    path = playlists_path(data_dir)
    with _storage_lock(path):
        document = load_document(path)
        entry = _find_entry(document, playlist_id)
        entry.update(values)
        entry["updated_at"] = _now()
        if values.get("pinned") is True:
            _pin_entry(document, entry)
        _atomic_write(path, document)
        return _result(document, entry)


def pin_playlist(
    playlist_id: Any, *, data_dir: str | Path = DATA_DIR
) -> dict[str, Any]:
    playlist_id = _playlist_id(playlist_id)
    path = playlists_path(data_dir)
    with _storage_lock(path):
        document = load_document(path)
        entry = _find_entry(document, playlist_id)
        _pin_entry(document, entry)
        _atomic_write(path, document)
        return _result(document, entry)


def delete_playlist(
    playlist_id: Any, *, data_dir: str | Path = DATA_DIR
) -> dict[str, Any]:
    playlist_id = _playlist_id(playlist_id)
    path = playlists_path(data_dir)
    with _storage_lock(path):
        document = load_document(path)
        entry = _find_entry(document, playlist_id)
        document["playlists"].remove(entry)
        _atomic_write(path, document)
        result = _result(document)
        result["deleted_id"] = playlist_id
        return result


def add_songs(
    playlist_id: Any,
    songs: Any,
    *,
    data_dir: str | Path = DATA_DIR,
    music_dir: str | Path | None = None,
) -> dict[str, Any]:
    playlist_id = _playlist_id(playlist_id)
    names = _request_song_names(songs, _music_dir(data_dir, music_dir))
    path = playlists_path(data_dir)
    with _storage_lock(path):
        document = load_document(path)
        entry = _find_entry(document, playlist_id)
        existing = set(entry["songs"])
        duplicates: list[str] = []
        added = False
        for name in names:
            if name in existing:
                duplicates.append(name)
                continue
            entry["songs"].append(name)
            existing.add(name)
            added = True
        if added:
            entry["updated_at"] = _now()
            _atomic_write(path, document)
        result = _result(document, entry)
        result["duplicates"] = duplicates
        return result


def remove_songs(
    playlist_id: Any,
    songs: Any,
    *,
    data_dir: str | Path = DATA_DIR,
    music_dir: str | Path | None = None,
) -> dict[str, Any]:
    playlist_id = _playlist_id(playlist_id)
    names = _request_song_names(songs, _music_dir(data_dir, music_dir))
    path = playlists_path(data_dir)
    with _storage_lock(path):
        document = load_document(path)
        entry = _find_entry(document, playlist_id)
        removed = set(names)
        retained = [name for name in entry["songs"] if name not in removed]
        if retained != entry["songs"]:
            entry["songs"] = retained
            entry["updated_at"] = _now()
            _atomic_write(path, document)
        return _result(document, entry)

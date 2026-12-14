# -*- coding:utf-8 -*-
"""队伍配置的持久化、校验与按规范化名称合并（仅标准库）。"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unicodedata
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
TEAM_DATA_FILENAME = "team_data.json"
SCHEMA_VERSION = 1
TROOP_TYPES = frozenset({"CAVALRY", "SHIELD", "BOW", "SPEAR", "SIEGE"})
TEAM_KEYS = frozenset({"team_id", "name", "team_troop_type", "slots"})
SLOT_KEYS = frozenset(
    {
        "general_uid",
        "troops",
        "troop_type",
        "inherent_skill_uid",
        "carried_skill_uids",
    }
)


class TeamDataError(ValueError):
    """队伍文件或请求不合法。"""


def empty_document() -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "teams": {}}


def normalize_team_name(raw: Any) -> str:
    if not isinstance(raw, str):
        raise TeamDataError("队伍名称必须是非空字符串")
    name = unicodedata.normalize("NFKC", raw).strip()
    if not name:
        raise TeamDataError("队伍名称必须是非空字符串")
    return name


def team_name_key(raw: Any) -> str:
    return normalize_team_name(raw).casefold()


def _team_id(raw: Any, path: str = "team_id") -> str:
    if not isinstance(raw, str):
        raise TeamDataError(f"{path} 必须是 UUID 字符串")
    try:
        value = uuid.UUID(raw)
    except (ValueError, AttributeError) as exc:
        raise TeamDataError(f"{path} 必须是 UUID 字符串") from exc
    if str(value) != raw:
        raise TeamDataError(f"{path} 必须是规范的 UUID 字符串")
    return raw


def _optional_uid(raw: Any, path: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip():
        raise TeamDataError(f"{path} 必须是非空字符串或 null")
    return raw.strip()


def _troop_type(raw: Any, path: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or raw.upper() not in TROOP_TYPES:
        raise TeamDataError(f"{path} 必须是合法兵种或 null")
    return raw.upper()


def _validate_slot(
    raw: Any,
    path: str,
    *,
    catalog: Any | None = None,
    max_troops: int | None = None,
) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise TeamDataError(f"{path} 必须是对象或 null")
    if set(raw) != SLOT_KEYS:
        raise TeamDataError(f"{path} 只能包含 {sorted(SLOT_KEYS)}")

    general_uid = _optional_uid(raw.get("general_uid"), f"{path}.general_uid")
    if general_uid is None:
        raise TeamDataError(f"{path}.general_uid 必须是非空字符串")
    troops = raw.get("troops")
    if isinstance(troops, bool) or not isinstance(troops, int):
        raise TeamDataError(f"{path}.troops 必须是整数")
    if troops < 1:
        raise TeamDataError(f"{path}.troops 不能小于 1")
    if max_troops is not None and troops > max_troops:
        raise TeamDataError(f"{path}.troops 不能大于 {max_troops}")

    carried_raw = raw.get("carried_skill_uids")
    if not isinstance(carried_raw, list) or len(carried_raw) != 2:
        raise TeamDataError(f"{path}.carried_skill_uids 必须恰好包含 2 个槽位")
    carried = [
        _optional_uid(value, f"{path}.carried_skill_uids[{index}]")
        for index, value in enumerate(carried_raw)
    ]
    slot = {
        "general_uid": general_uid,
        "troops": troops,
        "troop_type": _troop_type(raw.get("troop_type"), f"{path}.troop_type"),
        "inherent_skill_uid": _optional_uid(
            raw.get("inherent_skill_uid"), f"{path}.inherent_skill_uid"
        ),
        "carried_skill_uids": carried,
    }

    # 文件加载与跨端合并不做引用校验：另一端独有的武将/战法仍须保留。
    if catalog is not None:
        if general_uid not in catalog.generals_by_uid:
            raise TeamDataError(f"未知武将：{general_uid}")
        skill_uids = [slot["inherent_skill_uid"], *carried]
        for skill_uid in skill_uids:
            if skill_uid is not None and skill_uid not in catalog.skills_by_uid:
                raise TeamDataError(f"未知战法：{skill_uid}")
    return slot


def validate_team_entry(
    raw: Any,
    *,
    path: str = "team",
    catalog: Any | None = None,
    max_troops: int | None = None,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise TeamDataError(f"{path} 必须是对象")
    if set(raw) != TEAM_KEYS:
        raise TeamDataError(f"{path} 只能包含 {sorted(TEAM_KEYS)}")
    if catalog is not None and max_troops is None:
        max_troops = int(catalog.meta.get("max_troops") or 10000)
    slots_raw = raw.get("slots")
    if not isinstance(slots_raw, list) or len(slots_raw) != 3:
        raise TeamDataError(f"{path}.slots 必须恰好包含 3 个槽位")
    return {
        "team_id": _team_id(raw.get("team_id"), f"{path}.team_id"),
        "name": normalize_team_name(raw.get("name")),
        "team_troop_type": _troop_type(
            raw.get("team_troop_type"), f"{path}.team_troop_type"
        ),
        "slots": [
            _validate_slot(
                slot,
                f"{path}.slots[{index}]",
                catalog=catalog,
                max_troops=max_troops,
            )
            for index, slot in enumerate(slots_raw)
        ],
    }


def validate_document(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise TeamDataError("team_data 必须是 JSON 对象")
    if set(raw) != {"schema_version", "teams"}:
        raise TeamDataError("team_data 只能包含 schema_version 和 teams")
    version = raw.get("schema_version")
    if (
        isinstance(version, bool)
        or not isinstance(version, int)
        or version != SCHEMA_VERSION
    ):
        raise TeamDataError(f"team_data.schema_version 必须是 {SCHEMA_VERSION}")
    teams_raw = raw.get("teams")
    if not isinstance(teams_raw, dict):
        raise TeamDataError("team_data.teams 必须是对象")

    teams: dict[str, dict[str, Any]] = {}
    names: set[str] = set()
    for key, entry_raw in teams_raw.items():
        if not isinstance(key, str):
            raise TeamDataError("team_data.teams 的键必须是 team_id 字符串")
        entry = validate_team_entry(entry_raw, path=f"team_data.teams[{key!r}]")
        if key != entry["team_id"]:
            raise TeamDataError(f"team_data.teams[{key!r}] 的键必须等于 team_id")
        name_key = team_name_key(entry["name"])
        if name_key in names:
            raise TeamDataError(f"队伍名称重复：{entry['name']}")
        names.add(name_key)
        teams[key] = entry
    return {"schema_version": SCHEMA_VERSION, "teams": teams}


def load_document(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty_document()
    except json.JSONDecodeError as exc:
        raise TeamDataError(f"{path} JSON 解析失败：{exc}") from exc
    except (OSError, UnicodeError) as exc:
        raise TeamDataError(f"无法读取 {path}：{exc}") from exc
    try:
        return validate_document(raw)
    except TeamDataError as exc:
        raise TeamDataError(f"{path}：{exc}") from exc


def _atomic_write(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temp = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(document, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(3):
            try:
                os.replace(temp, path)
                break
            except PermissionError:
                if os.name != "nt":
                    raise
                if attempt < 2:
                    time.sleep(0.05)
                    continue
                # 部分 Windows 目录允许写入但不允许替换目录项。此时已在
                # 跨进程锁内，退化为完整写入 + fsync，避免功能永久不可用。
                payload = temp.read_bytes()
                with open(path, "wb") as target:
                    target.write(payload)
                    target.flush()
                    os.fsync(target.fileno())
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass


_THREAD_LOCKS: dict[str, threading.Lock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def _thread_lock(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _THREAD_LOCKS_GUARD:
        return _THREAD_LOCKS.setdefault(key, threading.Lock())


def _lock_file(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        while True:
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                return
            except OSError:
                time.sleep(0.05)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)


def _unlock_file(handle: Any) -> None:
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _thread_lock(path):
        lock_path = path.with_name(path.name + ".lock")
        with open(lock_path, "a+b") as handle:
            _lock_file(handle)
            try:
                yield
            finally:
                _unlock_file(handle)


def write_document(path: str | Path, document: dict[str, Any]) -> None:
    path = Path(path)
    validated = validate_document(document)
    with _locked(path):
        _atomic_write(path, validated)


def team_data_path(data_dir: str | Path = DATA_DIR) -> Path:
    return Path(data_dir) / TEAM_DATA_FILENAME


def list_teams(data_dir: str | Path = DATA_DIR) -> list[dict[str, Any]]:
    return list(load_document(team_data_path(data_dir))["teams"].values())


def _new_team_id(used: set[str]) -> str:
    while True:
        team_id = str(uuid.uuid4())
        if team_id not in used:
            return team_id


def create_team(name: Any, *, data_dir: str | Path = DATA_DIR) -> dict[str, Any]:
    display_name = normalize_team_name(name)
    path = team_data_path(data_dir)
    with _locked(path):
        document = load_document(path)
        names = {team_name_key(team["name"]) for team in document["teams"].values()}
        if team_name_key(display_name) in names:
            raise TeamDataError(f"队伍名称已存在：{display_name}")
        team_id = _new_team_id(set(document["teams"]))
        entry = {
            "team_id": team_id,
            "name": display_name,
            "team_troop_type": None,
            "slots": [None, None, None],
        }
        document["teams"][team_id] = entry
        _atomic_write(path, document)
        return entry


def update_team(
    raw: Any,
    *,
    data_dir: str | Path = DATA_DIR,
    catalog: Any | None = None,
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise TeamDataError("team 必须是对象")
    # ready 是响应中的只读派生字段，允许原样回传但绝不落盘。
    team_raw = dict(raw)
    team_raw.pop("ready", None)
    entry = validate_team_entry(team_raw, catalog=catalog)
    path = team_data_path(data_dir)
    with _locked(path):
        document = load_document(path)
        team_id = entry["team_id"]
        if team_id not in document["teams"]:
            raise TeamDataError(f"未知队伍：{team_id}")
        name_key = team_name_key(entry["name"])
        for other_id, other in document["teams"].items():
            if other_id != team_id and team_name_key(other["name"]) == name_key:
                raise TeamDataError(f"队伍名称已存在：{entry['name']}")
        document["teams"][team_id] = entry
        _atomic_write(path, document)
        return entry


def delete_team(team_id: Any, *, data_dir: str | Path = DATA_DIR) -> str:
    team_id = _team_id(team_id)
    path = team_data_path(data_dir)
    with _locked(path):
        document = load_document(path)
        if team_id not in document["teams"]:
            raise TeamDataError(f"未知队伍：{team_id}")
        del document["teams"][team_id]
        _atomic_write(path, document)
        return team_id


def is_ready(team: dict[str, Any]) -> bool:
    return all(slot is not None for slot in team["slots"])


def public_team(team: dict[str, Any]) -> dict[str, Any]:
    result = {
        **team,
        "slots": [
            None
            if slot is None
            else {**slot, "carried_skill_uids": list(slot["carried_skill_uids"])}
            for slot in team["slots"]
        ],
        "ready": is_ready(team),
    }
    return result


def public_team_list(document: dict[str, Any]) -> list[dict[str, Any]]:
    return [public_team(team) for team in document["teams"].values()]


def merge_team_documents(
    local: dict[str, Any], remote: dict[str, Any]
) -> dict[str, Any]:
    """本机同名优先；远端非同名追加。只校验结构，不丢弃缺失引用。"""

    local = validate_document(local)
    remote = validate_document(remote)
    merged = local
    names = {team_name_key(team["name"]) for team in merged["teams"].values()}
    used_ids = set(merged["teams"])
    for entry in remote["teams"].values():
        if team_name_key(entry["name"]) in names:
            continue
        if entry["team_id"] in used_ids:
            entry = {**entry, "team_id": _new_team_id(used_ids)}
        merged["teams"][entry["team_id"]] = entry
        used_ids.add(entry["team_id"])
        names.add(team_name_key(entry["name"]))
    return merged


def merge_remote_into_file(
    path: str | Path, remote_document: dict[str, Any]
) -> dict[str, Any]:
    """锁内重读本机文件，再以本机同名优先合并远端并原子写回。"""

    path = Path(path)
    remote = validate_document(remote_document)
    with _locked(path):
        local = load_document(path)
        merged = merge_team_documents(local, remote)
        _atomic_write(path, merged)
        return merged

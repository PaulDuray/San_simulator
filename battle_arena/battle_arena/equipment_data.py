# -*- coding:utf-8 -*-
"""equipment_data - 装备库本地数据的读写与库内操作（v5.33，仅标准库）。

``data/equipment_data.json`` 是纯本地数据（不提交、更新保留）：装备实例、
四个锻造位与最近一次锻造结果。文件读写复用 team_data 的进程间文件锁与
临时文件原子替换；forge / equip 等操作原地修改 state 并返回受影响武将
uid 列表，校验失败抛 ConfigError（中文提示）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import equipment
from .config import ConfigError
from .team_data import _atomic_write, _locked

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATA_FILENAME = "equipment_data.json"
# 装备库容量：首次锻造（新增装备）受它限制，重锻已有装备不受限。
CAPACITY = 300
EQUIP_TYPES = ("weapon", "armor", "mount", "treasure")


def data_path(data_dir: str | Path | None = None) -> Path:
    directory = Path(data_dir) if data_dir is not None else DATA_DIR
    return directory / DATA_FILENAME


def load_state(data_dir: str | Path | None = None) -> dict[str, Any]:
    """读取装备库并归一化；文件缺失 / 损坏一律按空库处理（损坏记日志）。"""

    path = data_path(data_dir)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return equipment.empty_state()
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"[equipment_data] 装备库文件损坏，已按空库处理：{path}（{exc}）")
        return equipment.empty_state()
    try:
        return equipment.normalize_state(raw)
    except Exception as exc:  # noqa: BLE001 - 装备库损坏不能阻断网页端启动
        print(f"[equipment_data] 装备库数据异常，已按空库处理：{path}（{exc}）")
        return equipment.empty_state()


def save_state(state: dict[str, Any], data_dir: str | Path | None = None) -> None:
    """进程间文件锁 + 临时文件原子替换（复用 team_data 的做法）。"""

    path = data_path(data_dir)
    with _locked(path):
        _atomic_write(path, state)


def _items_of(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    items = state.get("items")
    return items if isinstance(items, dict) else {}


def _find_item(state: dict[str, Any], item_id: Any) -> dict[str, Any] | None:
    if not isinstance(item_id, str):
        return None
    return _items_of(state).get(item_id)


def _item_seq(item: dict[str, Any]) -> int:
    seq = item.get("seq")
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    item_id = str(item.get("id") or "")
    if item_id.startswith("e") and item_id[1:].isdigit():
        return int(item_id[1:])
    return 0


def holders_map(
    state: dict[str, Any], public_generals: Any = None
) -> dict[str, dict[str, str | None]]:
    """按武归并穿戴关系：``{uid: {weapon: item_id|null, armor, mount, treasure}}``。

    public_generals 传入武将目录（支持 in 判断的 dict / set 等）时只保留
    目录内武将；None 表示不过滤。
    """

    result: dict[str, dict[str, str | None]] = {}
    items = sorted(_items_of(state).values(), key=_item_seq)
    for item in items:
        holder = item.get("holder")
        if not isinstance(holder, str) or not holder:
            continue
        if public_generals is not None and holder not in public_generals:
            continue
        slots = result.setdefault(holder, {kind: None for kind in EQUIP_TYPES})
        kind = item.get("type")
        if kind in slots and slots[kind] is None:
            slots[kind] = item.get("id")
    return dict(sorted(result.items()))


def public_payload(
    state: dict[str, Any],
    *,
    catalog: dict[str, Any] | None = None,
    skills: dict[str, dict[str, Any]] | None = None,
    capacity: int = CAPACITY,
) -> dict[str, Any]:
    """组装 GET /api/equipment 的响应体（不含外层 ok）。"""

    catalog = catalog or {}
    skills = skills or {}
    skill_entries: dict[str, dict[str, Any]] = {}
    for skill_id, skill in skills.items():
        if not isinstance(skill, dict):
            continue
        skill_entries[skill_id] = {
            "name": skill.get("name"),
            "slot": skill.get("slot"),
            "tier": skill.get("tier"),
            "category": skill.get("category"),
            "description": skill.get("description"),
            "implemented": bool(skill.get("implemented")),
            "effect": skill.get("effect") or {"kind": "none"},
        }
    items = sorted(_items_of(state).values(), key=_item_seq)
    return {
        "items": items,
        "holders": holders_map(state),
        "forge_slots": {
            kind: (state.get("forge_slots") or {}).get(kind) for kind in EQUIP_TYPES
        },
        "last_forge": state.get("last_forge"),
        "capacity": capacity,
        "catalog": {
            "types": catalog.get("types") or [],
            "attributes": catalog.get("attributes") or [],
            "qualities": catalog.get("qualities") or [],
            "names": catalog.get("names") or {},
            "skills": skill_entries,
        },
    }


def _changed_uids(
    before: dict[str, dict[str, str | None]],
    after: dict[str, dict[str, str | None]],
) -> list[str]:
    uids = {
        uid
        for uid in set(before) | set(after)
        if before.get(uid) != after.get(uid)
    }
    return sorted(uids)


def forge(
    state: dict[str, Any],
    type: str,
    rng: Any = None,
    *,
    catalog: dict[str, Any],
    skills: dict[str, dict[str, Any]],
    now: Any = None,
) -> tuple[dict[str, Any], list[str]]:
    """锻造一次；返回 (outcome, 受影响武将 uid)。首次锻造受容量限制。"""

    if type not in EQUIP_TYPES:
        raise ConfigError("锻造位类型无效")
    items = _items_of(state)
    slot_value = (state.get("forge_slots") or {}).get(type)
    if (not slot_value or slot_value not in items) and len(items) >= CAPACITY:
        raise ConfigError(f"库藏已满（{CAPACITY}/{CAPACITY}），请先丢弃装备")
    holders_before = {
        item_id: item.get("holder") for item_id, item in items.items()
    }
    outcome = equipment.forge(
        state, type, rng=rng, catalog=catalog, skills=skills, now=now
    )
    uids: set[str] = set()
    # 失败损毁的装备：其原持有者受影响（装备消失）。
    removed = outcome.get("removed_item_id")
    if isinstance(removed, str):
        holder = holders_before.get(removed)
        if isinstance(holder, str) and holder:
            uids.add(holder)
    # 新生成 / 重锻的装备：当前持有者受影响（属性或特技可能变化）。
    item = _find_item(state, outcome.get("item_id"))
    if item is not None:
        holder = item.get("holder")
        if isinstance(holder, str) and holder:
            uids.add(holder)
    return outcome, sorted(uids)


def set_forge_slot(
    state: dict[str, Any], type: str, item_id: str | None = None
) -> list[str]:
    """放置 / 放下锻造位（item_id 为空表示放下）。不改穿戴关系。"""

    if type not in EQUIP_TYPES:
        raise ConfigError("锻造位类型无效")
    slots = state.setdefault("forge_slots", {kind: None for kind in EQUIP_TYPES})
    if not item_id:
        slots[type] = None
        return []
    item = _find_item(state, item_id)
    if item is None:
        raise ConfigError("装备不存在")
    # 一件装备只占一个锻造位：清掉其它类型锻造位里对它的引用。
    for kind, occupied in slots.items():
        if kind != type and occupied == item_id:
            slots[kind] = None
    slots[type] = item_id
    return []


def equip(
    state: dict[str, Any],
    item_id: str,
    uid: Any,
    *,
    generals: Any = None,
) -> list[str]:
    """穿戴装备；返回前后 holder 有变化的武将 uid（去重）。

    该武将同类型的旧装备自动卸下，装备原持有者自动卸下（一件装备一人、
    一将每类一件）。generals 传入武将目录（generals_by_uid 等）时校验
    武将存在，None 表示跳过校验。
    """

    item = _find_item(state, item_id)
    if item is None:
        raise ConfigError("装备不存在")
    if generals is not None and (not isinstance(uid, str) or uid not in generals):
        raise ConfigError("武将不存在")
    before = holders_map(state)
    kind = item.get("type")
    for other in _items_of(state).values():
        if other.get("id") == item_id:
            continue
        if other.get("holder") == uid and other.get("type") == kind:
            other["holder"] = None  # 同类型旧装备自动卸下
    item["holder"] = uid  # 覆盖即顶替原持有者
    return _changed_uids(before, holders_map(state))


def unequip(state: dict[str, Any], item_id: str) -> list[str]:
    """卸下装备；返回被卸下的武将 uid（无人穿戴时为空）。"""

    item = _find_item(state, item_id)
    if item is None:
        raise ConfigError("装备不存在")
    holder = item.get("holder")
    if isinstance(holder, str) and holder:
        item["holder"] = None
        return [holder]
    return []


def discard(state: dict[str, Any], item_id: str) -> list[str]:
    """丢弃装备；穿戴中 / 在锻造位则一并清掉。返回被卸下的武将 uid。"""

    items = _items_of(state)
    item = _find_item(state, item_id)
    if item is None:
        raise ConfigError("装备不存在")
    holder = item.get("holder")
    if isinstance(holder, str) and holder:
        item["holder"] = None
    slots = state.get("forge_slots")
    if isinstance(slots, dict):
        for kind, occupied in slots.items():
            if occupied == item_id:
                slots[kind] = None
    items.pop(item_id, None)
    return [holder] if isinstance(holder, str) and holder else []

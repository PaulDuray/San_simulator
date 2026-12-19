# -*- coding:utf-8 -*-
"""战法拓印数据层（v5.18）。

武将自带战法 → 可携带「拓版」的派生与文件读写。拓版口径与既有手工先例
「拓·镇扼防拒」（skills.json）一致——其条目 notes 明确「拓版系数
b = 母本 b + 100，a、c 不变」；本模块把这件事产品化：

- id 加 ``tuo_`` 前缀（命名规范：拓 = tuo_），名字加「拓·」；
- 全部缩放系数 b + 100（a、c 不变）——缩放对象形如
  ``{"attribute": ..., "a": ..., "b": ..., "c": ...}``，散布在伤害
  scaling / 概率 chance_scaling / 幅度 rate_scaling / 生效概率
  effect_chance_scaling 等处，递归整棵条目树统一处理；
- 存储独立于主库：``data/tuo_skills.json``（``skill_library``）与
  ``data/tuo_skill_config.json``（``skills`` 元数据），最多 8 个槽位。

写盘 / 重建目录的编排（含槽位语义与 catalog 刷新）在 ``web_data.py`` 的
``create_tuo_skill``（照 ``create_skill`` 范式）；本模块只做纯数据操作，
不 import web_data，避免循环依赖。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .config import ConfigError

TUO_LIBRARY_FILENAME = "tuo_skills.json"
TUO_CONFIG_FILENAME = "tuo_skill_config.json"
# 拓印上限（用户口径 v5.18）：最多 8 个，更换可覆盖槽位，不提供删除。
MAX_TUO_SLOTS = 8


class TuoDataError(ValueError):
    """拓印数据文件或请求不合法（ValueError 子类，接口层统一 400）。"""


def tuo_skills_path(data_dir: str | Path) -> Path:
    return Path(data_dir) / TUO_LIBRARY_FILENAME


def tuo_config_path(data_dir: str | Path) -> Path:
    return Path(data_dir) / TUO_CONFIG_FILENAME


def _load_json_object(path: Path, top_key: str) -> dict[str, Any]:
    """读取拓印文件；缺失按空库，损坏 / 形状不合法报中文错误。"""

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {top_key: {}}
    except json.JSONDecodeError as exc:
        raise TuoDataError(f"{path} JSON 解析失败：{exc}") from exc
    except (OSError, UnicodeError) as exc:
        raise TuoDataError(f"无法读取 {path}：{exc}") from exc
    if not isinstance(raw, dict):
        raise TuoDataError(f"{path} 必须是 JSON 对象")
    section = raw.get(top_key) or {}
    if not isinstance(section, dict):
        raise TuoDataError(f"{path} 的 {top_key} 必须是对象")
    return {top_key: section}


def load_tuo_library(path: str | Path) -> dict[str, dict]:
    """读取拓印库：``{"skill_library": {id: 条目}}``。"""

    return _load_json_object(Path(path), "skill_library")


def load_tuo_configs(path: str | Path) -> dict[str, dict]:
    """读取拓印元数据：``{"skills": {id: config 条目}}``。"""

    return _load_json_object(Path(path), "skills")


def bump_scaling_b(node: Any) -> int:
    """递归给所有缩放对象的 b +100，返回修改处数。

    缩放对象 = 同时含字符串 ``attribute`` 与数值 ``b`` 的字典（形如
    ``{"attribute": "INTELLIGENCE", "a": 495, "b": 495, "c": 1}``）——
    覆盖单对象、裸数组（相加）与 ``combine``/``factors`` 嵌套，以及
    actions / triggers / apply_states / damages / effects 任意层级。
    """

    touched = 0
    if isinstance(node, dict):
        attribute = node.get("attribute")
        b = node.get("b")
        if (
            isinstance(attribute, str)
            and isinstance(b, (int, float))
            and not isinstance(b, bool)
        ):
            node["b"] = b + 100
            touched += 1
        for value in node.values():
            touched += bump_scaling_b(value)
    elif isinstance(node, list):
        for item in node:
            touched += bump_scaling_b(item)
    return touched


def derive_tuo_entry(source_id: str, definition: dict) -> tuple[str, dict]:
    """从母本战法定义派生拓版条目（深拷贝快照，b +100、改名）。

    返回 ``(new_id, entry)``；entry 不含 id 键（与库文件格式一致，
    id 是 skill_library 的外层键）。母本后续更新不自动同步——快照语义
    写进 notes 留档。
    """

    if not isinstance(definition, dict):
        raise ConfigError(f"母本战法定义必须是对象：{source_id}")
    entry = copy.deepcopy(definition)
    source_name = str(entry.get("name") or source_id)
    new_id = f"tuo_{source_id}"
    entry["name"] = f"拓·{source_name}"
    # 分组由拓印库统一决定（tuo），条目级的旧分组标记不带入。
    entry.pop("library_group", None)
    bump_scaling_b(entry)
    notes = entry.get("notes")
    if not isinstance(notes, list):
        notes = []
    notes.append(
        f"拓印自〈{source_name}〉（v5.18）：全部缩放系数 b +100，a、c 不变；"
        "母本后续更新不自动同步（拓印为快照）。"
    )
    entry["notes"] = notes
    return new_id, entry

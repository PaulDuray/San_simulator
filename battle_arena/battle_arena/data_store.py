# -*- coding:utf-8 -*-
"""data_store - 读取 data/ 下的武将、战法与分组数据。

data/ 是正式数据的唯一来源；samples/ 只负责描述队伍和引用 ID。
本模块不依赖 BattleConfig，避免 config / web_data 之间形成循环导入。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

from .general_progression import (
    load_general_configs,
    merge_general_config,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
GENERAL_FILES = ("test_generals.json", "generals.json")
SKILL_FILES = ("test_skills.json", "skills.json")


def _read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} JSON 解析失败：{exc}") from exc
    return raw if isinstance(raw, dict) else {}


@dataclass(slots=True)
class DataLibraries:
    """data/ 下所有分组的合并视图；主库覆盖测试库同名 ID。"""

    generals: dict[str, dict] = field(default_factory=dict)
    skills: dict[str, dict] = field(default_factory=dict)
    bonds: dict[str, dict] = field(default_factory=dict)
    meta: dict = field(default_factory=dict)
    general_configs: dict[str, dict] = field(default_factory=dict)
    # 技能库文件顶层的 special_states 段（后文件覆盖同名 ID）。
    special_states: dict[str, dict] = field(default_factory=dict)
    data_dir: Path = DATA_DIR


def load_data_libraries(data_dir: str | Path | None = None) -> DataLibraries:
    """读取 data/ 主库与测试库。

    主库后加载，因此同名 ID 以 ``generals.json`` / ``skills.json`` 为准。
    """

    root = Path(data_dir or DATA_DIR)
    generals: dict[str, dict] = {}
    skills: dict[str, dict] = {}
    special_states: dict[str, dict] = {}
    for filename in GENERAL_FILES:
        document = _read_json(root / filename)
        library = document.get("general_library") or {}
        if isinstance(library, dict):
            generals.update(
                {
                    str(key): value
                    for key, value in library.items()
                    if isinstance(key, str) and isinstance(value, dict)
                }
            )
    for filename in SKILL_FILES:
        document = _read_json(root / filename)
        library = document.get("skill_library") or {}
        if isinstance(library, dict):
            skills.update(
                {
                    str(key): value
                    for key, value in library.items()
                    if isinstance(key, str) and isinstance(value, dict)
                }
            )
        states_section = document.get("special_states") or {}
        if isinstance(states_section, dict):
            special_states.update(
                {
                    str(key): value
                    for key, value in states_section.items()
                    if isinstance(key, str) and isinstance(value, dict)
                }
            )
    bonds_doc = _read_json(root / "bonds.json")
    bonds_raw = bonds_doc.get("bonds") or {}
    bonds = (
        {
            str(key): value
            for key, value in bonds_raw.items()
            if isinstance(key, str) and isinstance(value, dict)
        }
        if isinstance(bonds_raw, dict)
        else {}
    )
    general_configs = load_general_configs(root)
    for key, general in list(generals.items()):
        generals[key] = merge_general_config(
            general, general_configs.get(key)
        )
    meta = _read_json(root / "meta.json")
    return DataLibraries(
        generals=generals,
        skills=skills,
        bonds=bonds,
        meta=meta,
        general_configs=general_configs,
        special_states=special_states,
        data_dir=root,
    )


def merge_config_with_data(
    raw: dict[str, Any],
    *,
    data_dir: str | Path | None = None,
) -> dict[str, Any]:
    """把 data/ 库合并进一份样例/战斗配置。

    - 样例自带的库先放入，data/ 后放入，因此 data/ 同名 ID 优先；
    - data/ 只补充样例缺失的默认战斗参数，不覆盖样例显式参数；
    - bonds 仍由样例显式声明，避免把不属于本场队伍的缘分注入配置。
    """

    libraries = load_data_libraries(data_dir)
    merged = dict(raw)

    embedded_generals = merged.get("general_library") or {}
    embedded_skills = merged.get("skill_library") or {}
    if not isinstance(embedded_generals, dict):
        embedded_generals = {}
    if not isinstance(embedded_skills, dict):
        embedded_skills = {}

    generals = dict(embedded_generals)
    generals.update(libraries.generals)
    skills = dict(embedded_skills)
    skills.update(libraries.skills)

    if generals:
        merged["general_library"] = generals
    if skills:
        merged["skill_library"] = skills
    # 通用特殊状态定义随库合并（样例自带优先、data/ 覆盖同名 ID），
    # 由 parse_config 统一注册——此前 CLI 路径从不加载数据段定义。
    embedded_states = merged.get("special_states") or {}
    if not isinstance(embedded_states, dict):
        embedded_states = {}
    states = dict(embedded_states)
    states.update(libraries.special_states or {})
    if states:
        merged["special_states"] = states

    defaults = {
        "max_rounds": libraries.meta.get("max_rounds"),
        "max_command_cost": libraries.meta.get("max_command_cost"),
        "aptitude_rates": libraries.meta.get("aptitude_rates"),
        "counter_rate": libraries.meta.get("counter_rate"),
        "troop_counters": libraries.meta.get("troop_counters"),
    }
    for key, value in defaults.items():
        if value is not None and key not in merged:
            merged[key] = value
    return merged

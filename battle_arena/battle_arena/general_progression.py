# -*- coding:utf-8 -*-
"""general_progression - 武将等级/进阶/自由属性与配置文件的共享规则。

v4.98 起武将配置拆成三个文件（读取合并 / 写入分流都在本模块）：

- ``general_config.json``（随库/更新包分发）：仅元数据（GENERAL_META_KEYS，
  描述、来源等），不含任何对战字段；
- ``general_data.json``（纯本地，更新永不触碰）：对战状态（等级、进阶、
  加点、典藏/动态、兵种、兵种宝物、自带选择等）+ 展示立绘地址
  ``image``（v5.41 起归本地，随库 config 残留的旧 image 键读侧忽略）；
- ``test_team_config.json``（随库同步）：测试阵容条目（``__team`` uid 整条）。

``generals.json`` / ``test_generals.json`` 只保存基础资料。本模块只依赖
标准库，供 data_store、web_data 与测试共用。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


GENERAL_CONFIG_FILE = "general_config.json"
# v4.98（2026-12-13 用户裁决）：config / data 二次分离——config 随库走、
# data 只在本地（手机端更新包覆盖 data/ 时跳过该文件，见计划
# general-config-data-split-v4.98.md）。
GENERAL_DATA_FILE = "general_data.json"
# 测试阵容条目（samples 内联武将，``__team`` uid）：网页端用不到，整条
# 随库同步（裁决 1），不进本地 data。
TEST_TEAM_CONFIG_FILE = "test_team_config.json"
MAX_LEVEL = 50
DEFAULT_STAR = 5
STAR_MIN = 3
STAR_MAX = 5
# 元数据键（v4.65，2026-11-29 迁移）：仅描述武将信息、不影响对战，从
# generals.json 迁入 general_config.json；normalize_config 写入时透传。
# v5.41（2027-01-01）："image" 移出本清单、归本地 general_data.json——
# 典藏/动态激活标记本就在本地，立绘地址随库会导致「本机点亮典藏后在线
# 更新把立绘打回普通皮」（更新覆盖 config、保留 data）。展示立绘地址
# 只由 data 的 image（为空时按本机典藏标记与立绘文件推导）决定。
GENERAL_META_KEYS = (
    "description",
    "source",
    "sources",
    "source_title",
    "library_group",
    "origin",
    "library_key",
    "inherent_skill_name",
)
# v5.41：展示立绘地址（本地字段）。不再是随库元数据键，但写入点都是
# normalize_config 整体替换，须显式保留（IMAGE_CONFIG_KEY 见下）。
GENERAL_IMAGE_KEY = "image"
# v4.74（自带战法多选一）：当前选中的自带战法 ID（影响对战数值，故不在
# GENERAL_META_KEYS）。合法值 = general["inherent_skill_options"] 之一
# （含缺省自带）；normalize_config 校验非法值并回落缺省。
INHERENT_SKILL_CHOICE_KEY = "inherent_skill_choice"
STAT_KEYS = (
    "attack",
    "defense",
    "speed",
    "intelligence",
    "charisma",
    "politics",
)
STAT_LABELS = {
    "attack": "武力",
    "defense": "统率",
    "speed": "速度",
    "intelligence": "智力",
    "charisma": "魅力",
    "politics": "政治",
}

# 兵种宝物（v4.54，2026-11-27 用户口径）：每名武将至多持有一个，使对应
# 兵种适性提升一级（C→B→A→S），最高 S；存 general_config（动态进度），
# 生效适性在 merge_general_config 统一计算——网页/CLI/队伍配置共用。
TREASURE_TROOP_TYPES = ("CAVALRY", "SHIELD", "BOW", "SPEAR")
APTITUDE_GRADES = ("S", "A", "B", "C")
# 提升一级映射；S 已到顶（装备时直接拒绝）。
APTITUDE_PROMOTION = {"C": "B", "B": "A", "A": "S"}


def _number(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


def _int(value: Any, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def empty_allocations() -> dict[str, int]:
    return {key: 0 for key in STAT_KEYS}


def normalize_allocations(raw: Any) -> dict[str, int]:
    values = raw if isinstance(raw, dict) else {}
    result: dict[str, int] = {}
    for key in STAT_KEYS:
        value = values.get(key, 0)
        try:
            number = int(value)
        except (TypeError, ValueError):
            number = 0
        result[key] = max(0, number)
    return result


def coerce_bool(value: Any, default: bool = False) -> bool:
    """只接受布尔与 "true"/"false" 字符串，其余按默认值。"""

    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    return default


def level_free_points(level: int) -> int:
    """10/20/30/40/50 级各 10 点；1 级不发放。"""

    level = max(1, min(MAX_LEVEL, _int(level, 1)))
    return (level // 10) * 10


def advancement_free_points(advancement: int) -> int:
    return max(0, _int(advancement, 0)) * 10


def skin_free_points(*, collection_skin: bool, dynamic_skin: bool) -> int:
    """典藏/动态皮肤各 +10 点，与一次进阶相同。"""

    return (10 if collection_skin else 0) + (10 if dynamic_skin else 0)


def total_free_points(
    level: int,
    advancement: int,
    *,
    collection_skin: bool = False,
    dynamic_skin: bool = False,
) -> int:
    return (
        level_free_points(level)
        + advancement_free_points(advancement)
        + skin_free_points(
            collection_skin=collection_skin,
            dynamic_skin=dynamic_skin,
        )
    )


def allocated_free_points(allocated: Any) -> int:
    return sum(normalize_allocations(allocated).values())


def available_free_points(
    level: int,
    advancement: int,
    allocated: Any,
    *,
    collection_skin: bool = False,
    dynamic_skin: bool = False,
) -> int:
    return max(
        0,
        total_free_points(
            level,
            advancement,
            collection_skin=collection_skin,
            dynamic_skin=dynamic_skin,
        )
        - allocated_free_points(allocated),
    )


def compute_total_attributes(
    general: dict,
    *,
    level: int,
    allocated_attributes: Any,
) -> dict[str, float]:
    """按 base + growth × (等级-1) + 自由点计算总属性（未乘兵种适性）。"""

    level = max(1, min(MAX_LEVEL, _int(level, 1)))
    base = general.get("base_attributes") or {}
    growth = general.get("growth") or {}
    allocated = normalize_allocations(allocated_attributes)
    result: dict[str, float] = {}
    for key in STAT_KEYS:
        base_value = base.get(key)
        growth_value = growth.get(key)
        if base_value is None or growth_value is None:
            result[key] = 0.0
            continue
        value = (
            _number(base_value)
            + _number(growth_value) * (level - 1)
            + allocated[key]
        )
        result[key] = round(value, 1)
    return result


def default_battle_state() -> dict:
    """新武将（config 有元数据、data 无条目）的对战状态兜底。

    v4.98 口径（2026-12-13 用户裁决 3）：更新包带来的新武将从 1 级裸将
    开始——无进阶、无典藏/动态、无加点、无兵种、无宝物；兵种适性缺省、
    位置主将、兵力 1000、士气 100。六维不进文件，merge 时按
    compute_total_attributes 现算（裁决 4）。

    v5.41：``image``（展示立绘地址）归本地 data——新武将缺省 None，
    展示层（web_data.build_catalog）按本机典藏标记与立绘文件推导默认。
    """

    return {
        "image": None,
        "level": 1,
        "advancement": 0,
        "allocated_attributes": empty_allocations(),
        "collection_skin": False,
        "dynamic_skin": False,
        "troop_type": None,
        "troop_aptitude": None,
        "position": "COMMANDER",
        "troops": 1000,
        "morale": 100,
        "troop_treasure": None,
        "troop_treasure_slot": None,
    }


def normalize_config(general: dict, raw: Any) -> dict:
    """把单个武将的配置补全为 general_config 的稳定结构。"""

    mapping = raw if isinstance(raw, dict) else {}
    level = max(1, min(MAX_LEVEL, _int(mapping.get("level"), 50)))
    star = max(
        STAR_MIN,
        min(STAR_MAX, _int(general.get("star"), DEFAULT_STAR)),
    )
    advancement = max(
        0,
        min(star, _int(mapping.get("advancement"), 0)),
    )
    allocated = normalize_allocations(mapping.get("allocated_attributes"))
    collection_skin = coerce_bool(mapping.get("collection_skin"), False)
    dynamic_skin = coerce_bool(mapping.get("dynamic_skin"), False)
    troop_type = mapping.get("troop_type", general.get("troop_type"))
    if troop_type is not None:
        troop_type = str(troop_type).upper() or None
    troop_aptitude = mapping.get(
        "troop_aptitude", general.get("troop_aptitude")
    )
    position = str(
        mapping.get("position", general.get("position", "COMMANDER"))
    ).upper()
    troops = max(
        1,
        min(
            int(general.get("max_troops") or 10000),
            _int(mapping.get("troops", general.get("troops")), 1000),
        ),
    )
    morale = max(
        0,
        min(100, _int(mapping.get("morale"), _int(general.get("morale"), 100))),
    )
    # 兵种宝物：兵种限定骑/盾/弓/枪（器械不允许），槽位 0/1；字段非法时
    # 按未装备处理（缺省即无宝物）。
    troop_treasure = mapping.get("troop_treasure")
    if troop_treasure is not None:
        troop_treasure = str(troop_treasure).strip().upper() or None
        if troop_treasure not in TREASURE_TROOP_TYPES:
            troop_treasure = None
    troop_treasure_slot = mapping.get("troop_treasure_slot")
    if isinstance(troop_treasure_slot, bool) or troop_treasure_slot is None:
        troop_treasure_slot = None
    else:
        try:
            troop_treasure_slot = int(troop_treasure_slot)
        except (TypeError, ValueError):
            troop_treasure_slot = None
        if troop_treasure_slot not in (0, 1):
            troop_treasure_slot = None
    if troop_treasure is None:
        troop_treasure_slot = None
    total = compute_total_attributes(
        general,
        level=level,
        allocated_attributes=allocated,
    )
    normalized = {
        "level": level,
        "advancement": advancement,
        "allocated_attributes": allocated,
        "collection_skin": collection_skin,
        "dynamic_skin": dynamic_skin,
        "troop_type": troop_type,
        "troop_aptitude": troop_aptitude,
        "position": position,
        "troops": troops,
        "morale": morale,
        "troop_treasure": troop_treasure,
        "troop_treasure_slot": troop_treasure_slot,
        "total_attributes": total,
    }
    # 元数据键（v4.65，仅描述武将信息，不影响对战）：general_config 条目
    # 里携带时随每次写入保留——写入点都是 normalize_config 整体替换，
    # 不透传会被网页端编辑抹掉。
    for key in GENERAL_META_KEYS:
        if key in mapping:
            normalized[key] = mapping[key]
    # v5.41：image 已移出 GENERAL_META_KEYS（归本地 data），但写入点仍是
    # normalize_config 整体替换，不显式保留会把既有立绘地址抹掉；保留后
    # write_general_configs 自动把它分进 data 半边（不再是随库键）。
    if GENERAL_IMAGE_KEY in mapping:
        normalized[GENERAL_IMAGE_KEY] = mapping[GENERAL_IMAGE_KEY]
    # v4.74：当前选中的自带战法（自带战法多选一）。非法值回落缺省自带
    # （generals.json 的 inherent_skill）；无候选键的武将不产生该字段。
    options = [
        str(item)
        for item in (general.get("inherent_skill_options") or [])
    ]
    if options:
        default_inherent = general.get("inherent_skill")
        choice = mapping.get(INHERENT_SKILL_CHOICE_KEY)
        choice = str(choice).strip() if choice is not None else None
        if choice not in options:
            choice = default_inherent if default_inherent in options else options[0]
        normalized[INHERENT_SKILL_CHOICE_KEY] = choice
    return normalized


def effective_aptitudes(general: dict, config: dict) -> tuple[dict, dict]:
    """返回（基础适性, 生效适性），字母统一大写。

    生效值 = 基础值按兵种宝物提升一级（C→B→A→S，上限 S）。宝物提升只看
    基础值：已提升到 S 的适性不会再次提升（装备入口另行拒绝 S）。
    """

    raw = general.get("aptitudes") or {}
    base: dict[str, str] = {}
    for troop_type, grade in raw.items():
        if not isinstance(troop_type, str) or grade is None:
            continue
        key = troop_type.strip().upper()
        if not key:
            continue
        base[key] = str(grade).strip().upper()
    effective = dict(base)
    treasure = config.get("troop_treasure")
    if treasure:
        current = base.get(treasure)
        promoted = APTITUDE_PROMOTION.get(current)
        if promoted:
            effective[treasure] = promoted
    return base, effective


def merge_general_config(
    general: dict,
    raw_config: Any,
) -> dict:
    """把基础武将资料与 general_config 合并成战斗/网页使用的视图。"""

    config = normalize_config(general, raw_config)
    merged = dict(general)
    merged["star"] = max(
        STAR_MIN,
        min(STAR_MAX, _int(general.get("star"), DEFAULT_STAR)),
    )
    merged.update(config)
    total = config["total_attributes"]
    for key in STAT_KEYS:
        merged[key] = total[key]
    # 兵种适性：`aptitudes` 输出生效值（含宝物提升、统一大写），战斗与
    # 详情页直接使用；基础值另存 `base_aptitudes`（编辑表单读写用）。
    base_aptitudes, effective = effective_aptitudes(general, config)
    merged["aptitudes"] = effective
    merged["base_aptitudes"] = base_aptitudes
    total_points = total_free_points(
        config["level"],
        config["advancement"],
        collection_skin=config["collection_skin"],
        dynamic_skin=config["dynamic_skin"],
    )
    spent = allocated_free_points(config["allocated_attributes"])
    merged["collection_skin"] = config["collection_skin"]
    merged["dynamic_skin"] = config["dynamic_skin"]
    merged["free_points_total"] = total_points
    merged["free_points_spent"] = spent
    merged["available_free_points"] = max(0, total_points - spent)
    return merged


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} JSON 解析失败：{exc}") from exc
    return value if isinstance(value, dict) else {}


def _read_config_map(path: Path, key: str) -> dict[str, dict]:
    """读一个配置文件里 ``{key: {uid: 条目}}`` 段；缺失/损坏时返回空映射。"""

    document = _read_json(path)
    section = document.get(key) or {}
    if not isinstance(section, dict):
        return {}
    return {
        str(uid): dict(entry)
        for uid, entry in section.items()
        if isinstance(uid, str) and isinstance(entry, dict)
    }


def load_general_configs(
    data_dir: str | Path | None = None,
    *,
    root: Path | None = None,
) -> dict[str, dict]:
    """读取三文件并按 uid 合并成完整的武将配置视图。

    - ``test_team_config.json``（随库）：测试阵容条目整条；
    - ``general_config.json``（随库）：元数据 + ``general_data.json``
      （本地）的对战状态按 uid 合并；
    - config 有、data 无的 uid（更新包带来的新武将）以
      ``default_battle_state()`` 兜底（1 级裸将，裁决 3）；旧单文件格式
      （对战字段仍在 config 条目里）兼容——条目自身字段覆盖兜底值。
    """

    base = Path(root or data_dir or Path(__file__).resolve().parents[1] / "data")
    merged: dict[str, dict] = {}
    for uid, entry in _read_config_map(base / TEST_TEAM_CONFIG_FILE, "team_configs").items():
        merged[uid] = entry
    meta_map = _read_config_map(base / GENERAL_CONFIG_FILE, "general_configs")
    data_map = _read_config_map(base / GENERAL_DATA_FILE, "general_data")
    for entry in meta_map.values():
        # v5.41：image 归本地 data；随库 config 残留的旧 image 键（未迁移
        # 文件）读侧忽略、不回落——展示立绘只由 data 的 image 与推导决定。
        entry.pop(GENERAL_IMAGE_KEY, None)
    for uid, entry in meta_map.items():
        data_entry = data_map.get(uid)
        if data_entry is None:
            # 兜底值在前：条目自带的对战字段（旧格式）优先于默认值。
            merged[uid] = {**default_battle_state(), **entry}
        else:
            merged[uid] = {**entry, **data_entry}
    for uid, entry in data_map.items():
        if uid not in merged:
            merged[uid] = entry
    return merged


def write_general_configs(
    configs: dict[str, dict],
    data_dir: str | Path | None = None,
    *,
    root: Path | None = None,
) -> Path:
    """把合并视图按 uid / 字段拆写回三个文件（v4.98）。

    - uid 含 ``__team`` → 整条进 ``test_team_config.json``（随库同步）；
    - 其余按字段分流：GENERAL_META_KEYS 进 ``general_config.json``
      （随库），其余对战字段进 ``general_data.json``（本地）；v5.41 起
      ``image``（展示立绘地址）不在 META 键内，自动落 data 半边；
    - ``total_attributes`` 是读取时现算的派生值（裁决 4），不落盘。

    三个文件都原子写；返回 config 文件路径（向后兼容）。
    """

    base = Path(root or data_dir or Path(__file__).resolve().parents[1] / "data")
    teams: dict[str, dict] = {}
    meta_out: dict[str, dict] = {}
    data_out: dict[str, dict] = {}
    for uid, raw in configs.items():
        entry = raw if isinstance(raw, dict) else {}
        if "__team" in uid:
            teams[uid] = entry
            continue
        meta_out[uid] = {key: entry[key] for key in GENERAL_META_KEYS if key in entry}
        data_out[uid] = {
            key: value
            for key, value in entry.items()
            if key not in GENERAL_META_KEYS and key != "total_attributes"
        }
    _write_config_document(
        base / TEST_TEAM_CONFIG_FILE,
        {"schema_version": 1, "team_configs": teams},
    )
    _write_config_document(
        base / GENERAL_CONFIG_FILE,
        {"schema_version": 2, "general_configs": meta_out},
    )
    _write_config_document(
        base / GENERAL_DATA_FILE,
        {"schema_version": 1, "general_data": data_out},
    )
    return base / GENERAL_CONFIG_FILE


def _write_config_document(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if json.loads(path.read_text(encoding="utf-8")) == document:
            # Windows 下 replace 会因目标文件被其他句柄占用而 WinError 5。
            # 配置内容未变化时完全跳过写入，避免无关文件被无谓替换。
            return
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    temp_path = path.with_name(f"{path.name}.tmp")
    try:
        temp_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp_path.replace(path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


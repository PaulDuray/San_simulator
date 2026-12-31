# -*- coding:utf-8 -*-
"""web_data - 网页端数据目录与战斗请求转换。

读取 ``data/`` 下已经规范化的 generals / skills / bonds / meta，
把网页端的武将、兵种、兵力与战法选择转换成现有
``BattleConfig`` JSON，并复用 ``simulate``。
"""

from __future__ import annotations

import json
import math
import mimetypes
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import (
    ConfigError,
    MAX_EQUIPMENT_SKILLS,
    SKILL_TYPE_NAMES,
    TROOP_APTITUDE_NAMES,
    TROOP_TYPE_NAMES,
    _parse_special_states,
    parse_config,
    parse_skill_spec,
)
from .general_progression import (
    APTITUDE_PROMOTION,
    GENERAL_IMAGE_KEY,
    GENERAL_META_KEYS,
    MAX_LEVEL,
    STAT_KEYS,
    TREASURE_TROOP_TYPES,
    allocated_free_points,
    coerce_bool,
    load_general_configs,
    merge_general_config,
    normalize_allocations,
    normalize_config,
    total_free_points,
    write_general_configs,
)
from .equipment import (
    ATTRIBUTE_ORDER,
    EquipmentError,
    item_skill_ids,
    items_attribute_bonuses,
    load_catalog as load_equipment_catalog,
    load_skill_defs,
    load_skills,
    weapon_kind_of,
)
from .equipment_data import load_state
from .runner import simulate
from .team_data import _locked
from .tuo_data import (
    MAX_TUO_SLOTS,
    TUO_CONFIG_FILENAME,
    TUO_LIBRARY_FILENAME,
    TuoDataError,
    derive_tuo_entry,
    load_tuo_configs,
    load_tuo_library,
    tuo_config_path,
    tuo_skills_path,
)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

TROOP_LABELS = {
    "CAVALRY": "骑兵",
    "SHIELD": "盾兵",
    "SPEAR": "枪兵",
    "BOW": "弓兵",
    "SIEGE": "器械",
}

SKILL_TYPE_LABELS = {
    "ACTIVE": "主动",
    "ASSAULT": "突击",
    "PASSIVE": "被动",
    "COMMAND": "指挥",
    "TROOP": "兵种",
    "FORMATION": "阵法",
}

# 可被任意武将携带的战法类型（不因是其他武将的自带战法而禁用；
# 队伍内兵种/阵法唯一性由 TROOP/FORMATION 准入与前端 teamTypeConflict 把关）。
SHARED_SKILL_TYPES = ("TROOP", "FORMATION")

SKILL_CONFIG_FILENAME = "skill_config.json"
# v4.65：从 skills.json 条目迁入 skill_config 的元数据键（仅描述战法信息；
# notes / influence_notes 留在战法条目，不在此列）。
SKILL_CONFIG_META_KEYS = (
    "source",
    "sources",
    "source_title",
    "library_group",
)

SKILL_TAG_KEYS = (
    "effect",
    "damage_type",
    "damage_state",
    "target",
    "scope",
    "control",
    "buff",
    "debuff",
)

SOURCE_LABELS = {
    "ai_import": "AI导入",
    "my_first_team": "起步模板",
    "wushuang_qi": "无双骑",
    "wushuangqi": "辕门射戟",
    "custom_team_library": "自建战法库",
    "custom_generals": "经典武将",
    "xiliang_vs_baima": "西凉对白马",
    "sanzhan_table": "三战武将表",
    "sanzhan_official": "三战官方",
    "minimal_custom": "最小示例",
    "mixed_targets": "混合目标",
    "two_phase_skill": "两段准备",
    "activation_states": "发动率状态",
    "nested_probability": "概率示例",
    "huangma_vs_fugui": "皇马枪对富贵骑",
    "fugui_qi": "富贵骑",
    "engine": "引擎预设",
}

# 库分组：main = 三战（皇马枪 / 富贵骑 / 无双骑），test = 测试武将 / 测试战法。
# 顺序即网页端展示顺序；缺失的测试库文件按空库处理，兼容旧数据目录。
# v4.64：main 文件内的条目可写条目级 "library_group": "custom" 拆分到
# 「自定义」分类（自创武将/战法），分组归属不再完全由文件决定。
LIBRARY_GROUPS = (
    {
        "id": "main",
        "label": "三战",
        "generals": "generals.json",
        "skills": "skills.json",
    },
    {
        "id": "test",
        "label": "测试",
        "generals": "test_generals.json",
        "skills": "test_skills.json",
    },
)

# 全部分组的显示名与展示顺序（meta.groups 按此顺序输出；自定义夹在
# 三战与测试之间）。文件顶层 library_group.label 仍可覆盖 main/test 的
# 显示名（历史约定）。
GROUP_LABELS = {
    "main": "三战",
    "custom": "自定义",
    "tuo": "拓印",
    "test": "测试",
}
GROUP_ORDER = ("main", "custom", "tuo", "test")


def _entry_group(entry: dict, file_group: str) -> str:
    """条目分组：条目级 ``library_group`` 优先（仅认 GROUP_LABELS 内的 id），
    非法/缺失回退文件所属组。"""

    group = entry.get("library_group")
    if isinstance(group, str) and group in GROUP_LABELS:
        return group
    return file_group

POSITIONS = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")


@dataclass(slots=True)
class WebCatalog:
    generals: list[dict]
    skills: list[dict]
    bonds: list[dict]
    meta: dict
    data_dir: Path = field(default=DATA_DIR)
    generals_by_uid: dict[str, dict] = field(init=False)
    skills_by_uid: dict[str, dict] = field(init=False)
    skills_by_id: dict[str, dict] = field(init=False)
    bonds_by_id: dict[str, dict] = field(init=False)

    def __post_init__(self) -> None:
        self.generals_by_uid = {item["uid"]: item for item in self.generals}
        self.skills_by_uid = {item["uid"]: item for item in self.skills}
        self.skills_by_id = {item["id"]: item for item in self.skills}
        self.bonds_by_id = {item["id"]: item for item in self.bonds}

    def to_api(self) -> dict:
        return {
            "generals": self.generals,
            "skills": [
                {key: value for key, value in item.items() if key != "definition"}
                for item in self.skills
            ],
            "bonds": self.bonds,
            "meta": self.meta,
        }


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"缺少数据文件：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} JSON 解析失败：{exc}") from exc


def _source_title(source: str | None) -> str:
    if not source:
        return "未知来源"
    return SOURCE_LABELS.get(source, source)


def _safe_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    number = float(value)
    return number if math.isfinite(number) else default


def _normalize_skill_type(value: Any) -> str:
    skill_type = str(value or "ACTIVE").upper()
    return skill_type if skill_type in SKILL_TYPE_NAMES else "ACTIVE"


def _normalize_skill_tags(raw: Any, *, path: str = "skill_config") -> dict[str, list[str]]:
    """把 skill_config 中的标签归一化为固定的八个分类。"""

    if raw is not None and not isinstance(raw, dict):
        raise ConfigError(f"{path}.tags 必须是对象")
    source = raw or {}
    result: dict[str, list[str]] = {}
    for key in SKILL_TAG_KEYS:
        values = source.get(key)
        if values is None:
            result[key] = []
            continue
        if not isinstance(values, list):
            raise ConfigError(f"{path}.tags.{key} 必须是字符串数组")
        cleaned: list[str] = []
        for value in values:
            if not isinstance(value, str):
                raise ConfigError(f"{path}.tags.{key} 必须是字符串数组")
            label = value.strip()
            if label and label not in cleaned:
                cleaned.append(label)
        result[key] = cleaned
    return result


def _flatten_skill_tags(tags: dict[str, list[str]]) -> list[str]:
    result: list[str] = []
    for key in SKILL_TAG_KEYS:
        for value in tags.get(key, []):
            if value not in result:
                result.append(value)
    return result


def _load_skill_config(
    root: Path, *, filename: str = SKILL_CONFIG_FILENAME
) -> dict[str, dict]:
    """读取 data/skill_config.json；文件缺失时保持旧数据兼容。

    filename 可换（v5.18：拓印元数据读 tuo_skill_config.json，同格式）。
    """

    document = _load_json_optional(
        root / filename, {"skills": {}}
    )
    raw_skills = document.get("skills") or {}
    if not isinstance(raw_skills, dict):
        raise ConfigError(f"data/{filename} 的 skills 必须是对象")

    result: dict[str, dict] = {}
    for skill_id, raw in raw_skills.items():
        if not isinstance(skill_id, str) or not skill_id.strip():
            raise ConfigError(f"data/{filename} 存在非法战法 ID")
        if not isinstance(raw, dict):
            raise ConfigError(
                f"data/{filename} 的 {skill_id} 必须是对象"
            )
        description = raw.get("description")
        if description is not None:
            description = str(description).strip() or None
        tags = _normalize_skill_tags(
            raw.get("tags"), path=f"data/{filename}.{skill_id}"
        )
        entry = {
            "description": description,
            "tags": tags,
            "tag_list": _flatten_skill_tags(tags),
        }
        # v4.65：库文件元数据迁入 config 的字段（source/sources/
        # source_title/library_group），读取时随 metadata 带出。
        for key in SKILL_CONFIG_META_KEYS:
            if key in raw:
                entry[key] = raw[key]
        result[skill_id] = entry
    return result


def _public_custom_skill(
    skill_id: str,
    definition: dict,
    *,
    group: str = "main",
    group_label: str = "三战",
    metadata: dict | None = None,
) -> dict:
    # 元数据（v4.65）：库条目迁入 config 的 source/sources/source_title 优先，
    # 未迁移条目（测试库）回落 definition 原值。
    metadata = metadata or {}
    sources = [
        str(item)
        for item in (
            metadata.get("sources")
            or definition.get("sources")
            or [metadata.get("source") or definition.get("source")]
        )
        if item
    ]
    source = sources[0] if sources else "unknown"
    # 条目/config 显式 source_title 优先（v4.64：自定义条目写「自定义」），
    # 缺失时按 source 值映射（SOURCE_LABELS / 原文兜底）。
    source_title = (
        metadata.get("source_title")
        or definition.get("source_title")
        or _source_title(source)
    )
    description = metadata.get("description")
    if description is None:
        description = definition.get("description")
    if description is not None:
        description = str(description).strip() or None
    tags = metadata.get("tags") or _normalize_skill_tags(None)
    tag_list = metadata.get("tag_list") or _flatten_skill_tags(tags)
    skill_type = _normalize_skill_type(definition.get("type"))
    requires = (
        definition.get("required_troop_type")
        if skill_type == "TROOP"
        else None
    )
    applicable = (
        [str(item) for item in (definition.get("applicable_troop_types") or [])]
        if skill_type == "FORMATION"
        else []
    )
    if requires:
        restriction = f"需要{TROOP_LABELS.get(requires, requires)}"
    elif applicable:
        restriction = "适用" + "、".join(
            TROOP_LABELS.get(item, item) for item in applicable
        )
    else:
        restriction = None
    return {
        "uid": f"custom:{skill_id}",
        "id": skill_id,
        "name": str(definition.get("name") or skill_id),
        "type": skill_type,
        "type_label": SKILL_TYPE_LABELS.get(skill_type, skill_type),
        "activation_chance": max(
            0.0, min(1.0, _safe_float(definition.get("activation_chance"), 1.0))
        ),
        "description": description,
        "tags": tags,
        "tag_list": tag_list,
        "source": source,
        "source_title": str(source_title),
        "sources": sources,
        "group": group,
        "group_label": group_label,
        "requires_troop_type": requires,
        "applicable_troop_types": applicable,
        "special_troop_id": definition.get("special_troop_id"),
        "restriction_text": restriction,
        "definition": {
            key: value
            for key, value in definition.items()
            if key not in {"source", "sources", "source_title", "description"}
        },
    }


def _skill_uid_for_id(
    skill_id: str | None,
    custom_by_id: dict[str, dict],
) -> str | None:
    if not skill_id:
        return None
    if skill_id in custom_by_id:
        return custom_by_id[skill_id]["uid"]
    return None


def _skill_id_for_uid(
    skill_uid: str | None,
    custom_by_id: dict[str, dict],
) -> str | None:
    """目录战法 uid（`custom:<id>`）反查战法 id；未知返回 None。"""

    if not skill_uid:
        return None
    skill = custom_by_id.get(str(skill_uid))
    return str(skill["id"]) if skill else None


def _public_general(
    general_id: str,
    general: dict,
    *,
    custom_by_id: dict[str, dict],
    group: str = "main",
    group_label: str = "三战",
) -> dict:
    inherent_id = general.get("inherent_skill")
    carried_ids = [str(item) for item in (general.get("carried_skills") or [])]
    # v4.74（自带战法多选一）：当前选中 = config inherent_skill_choice（详情页
    # 持久切换）> generals.json inherent_skill（缺省）。候选清单原样输出供前端。
    options = [str(item) for item in (general.get("inherent_skill_options") or [])]
    choice = str(general.get("inherent_skill_choice") or "").strip() or None
    if options and choice in options:
        inherent_id = choice
    item = {
        "uid": general_id,
        **general,
        "inherent_skill_id": inherent_id,
        "inherent_skill_options": options,
        "carried_skill_ids": carried_ids,
        "inherent_skill_uid": _skill_uid_for_id(
            inherent_id, custom_by_id
        ),
        "inherent_skill_option_uids": [
            uid for option in options
            if (uid := _skill_uid_for_id(option, custom_by_id))
        ],
        "carried_skill_uids": [
            uid
            for skill_id in carried_ids
            if (uid := _skill_uid_for_id(skill_id, custom_by_id))
        ],
    }
    item["name_duplicate_count"] = int(
        general.get("name_duplicate_count") or 1
    )
    item["source_title"] = str(
        general.get("source_title") or _source_title(general.get("source"))
    )
    item["group"] = group
    item["group_label"] = group_label
    item["image"] = general.get("image")
    item["description"] = general.get("description")
    item.setdefault("base_attributes", {})
    item.setdefault("growth", {})
    item.setdefault("level", 50)
    item.setdefault("star", 5)
    item.setdefault("advancement", 0)
    item.setdefault("allocated_attributes", {})
    return item


def attributes_at_level(general: dict, level: int) -> dict:
    """按“基础 + 成长 × (等级-1)”计算战斗属性与内政属性。"""

    level = max(1, min(MAX_LEVEL, int(level)))
    base = general.get("base_attributes") or {}
    growth = general.get("growth") or {}
    allocated = general.get("allocated_attributes") or {}
    result: dict = {}
    for key in STAT_KEYS:
        current = general.get(key)
        base_value = base.get(key)
        growth_value = growth.get(key)
        if base_value is None or growth_value is None:
            result[key] = current
            continue
        if current is None and base_value is None:
            result[key] = None
            continue
        value = (
            float(base_value)
            + float(growth_value) * (level - 1)
            + float(allocated.get(key, 0) or 0)
        )
        result[key] = round(value, 1)
    return result


def _bond_public(bond_id: str, bond: dict) -> dict:
    labels = (
        ("attack", "武力"),
        ("defense", "统率"),
        ("speed", "速度"),
        ("intelligence", "智力"),
    )
    parts = []
    for key, label in labels:
        value = _safe_float(bond.get(key), 0.0)
        if value:
            number = int(value) if value.is_integer() else value
            parts.append(f"{label}+{number}")
    states = list(bond.get("apply_states") or [])
    if states:
        parts.append(f"状态×{len(states)}")
    sources = [str(item) for item in (bond.get("sources") or []) if item]
    return {
        "id": bond_id,
        "members": list(bond.get("members") or []),
        "attack": _safe_float(bond.get("attack"), 0.0),
        "defense": _safe_float(bond.get("defense"), 0.0),
        "speed": _safe_float(bond.get("speed"), 0.0),
        "intelligence": _safe_float(bond.get("intelligence"), 0.0),
        "apply_states": states,
        "state_count": len(states),
        "bonus_text": " · ".join(parts) if parts else "缘分",
        "source": bond.get("source"),
        "source_title": _source_title(bond.get("source")),
        "sources": sources,
    }


def _load_json_optional(path: Path, default: dict) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return dict(default)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} JSON 解析失败：{exc}") from exc


def build_catalog(data_dir: str | Path | None = None) -> WebCatalog:
    """读取 data/ 并构建网页端目录（三战 / 自定义 主库 + 测试库）。"""

    root = Path(data_dir or DATA_DIR)
    bonds_doc = _load_json(root / "bonds.json")
    meta = _load_json(root / "meta.json")
    general_configs = load_general_configs(root)
    skill_configs = _load_skill_config(root)

    bond_library = bonds_doc.get("bonds") or {}
    if not isinstance(bond_library, dict):
        raise ConfigError("data/bonds.json 的 bonds 必须是对象")

    loaded: list[tuple[dict, dict, dict, str]] = []
    for group in LIBRARY_GROUPS:
        generals_doc = _load_json_optional(root / str(group["generals"]), {})
        skills_doc = _load_json_optional(
            root / str(group["skills"]), {"skill_library": {}}
        )
        general_library = generals_doc.get("general_library") or {}
        skill_library = skills_doc.get("skill_library") or {}
        if not isinstance(general_library, dict):
            raise ConfigError(
                f"data/{group['generals']} 的 general_library 必须是对象"
            )
        if not isinstance(skill_library, dict):
            raise ConfigError(f"data/{group['skills']} 的 skill_library 必须是对象")
        label = str(
            (generals_doc.get("library_group") or {}).get("label")
            or (skills_doc.get("library_group") or {}).get("label")
            or group["label"]
        )
        loaded.append((group, general_library, skill_library, label))
        # 通用特殊状态定义：随库加载注册（后加载的组覆盖同名 ID）。
        special_states_raw = skills_doc.get("special_states")
        if special_states_raw:
            _parse_special_states(
                special_states_raw,
                f"data/{group['skills']}.special_states",
            )

    skills: list[dict] = []
    for group, _generals, skill_library, label in loaded:
        file_group = str(group["id"])
        for skill_id, definition in skill_library.items():
            if not (isinstance(skill_id, str) and isinstance(definition, dict)):
                continue
            metadata = skill_configs.get(skill_id)
            # v4.65：分组标记已迁入 skill_config（条目级回退未迁移条目）。
            entry_group = _entry_group(
                metadata if isinstance(metadata, dict)
                and metadata.get("library_group") is not None
                else definition,
                file_group,
            )
            skills.append(
                _public_custom_skill(
                    skill_id,
                    definition,
                    group=entry_group,
                    group_label=(
                        label if entry_group == file_group
                        else GROUP_LABELS[entry_group]
                    ),
                    metadata=metadata,
                )
            )

    # 拓印库（v5.18）：独立文件、固定 tuo 分组；元数据来自
    # tuo_skill_config.json。拓印条目引用的特殊状态由主库在上方加载时
    # 已注册（防御性兼容拓印文件自带 special_states 段）。
    tuo_doc = _load_json_optional(
        root / TUO_LIBRARY_FILENAME, {"skill_library": {}}
    )
    tuo_library = tuo_doc.get("skill_library") or {}
    if not isinstance(tuo_library, dict):
        raise ConfigError(
            f"data/{TUO_LIBRARY_FILENAME} 的 skill_library 必须是对象"
        )
    tuo_special = tuo_doc.get("special_states")
    if tuo_special:
        _parse_special_states(
            tuo_special, f"data/{TUO_LIBRARY_FILENAME}.special_states"
        )
    tuo_configs = _load_skill_config(root, filename=TUO_CONFIG_FILENAME)
    for skill_id, definition in tuo_library.items():
        if not (isinstance(skill_id, str) and isinstance(definition, dict)):
            continue
        skills.append(
            _public_custom_skill(
                skill_id,
                definition,
                group="tuo",
                group_label=GROUP_LABELS["tuo"],
                metadata=tuo_configs.get(skill_id),
            )
        )

    custom_by_id = {item["id"]: item for item in skills}

    # v5.41：立绘目录索引取一次（build_catalog 每次数据变更后重建），
    # 供合并视图 image 为空时按本机状态推导默认展示立绘。
    portrait_index = _portrait_file_index(root)
    generals: list[dict] = []
    for group, general_library, _skills, label in loaded:
        file_group = str(group["id"])
        for general_id, general in general_library.items():
            if not (isinstance(general_id, str) and isinstance(general, dict)):
                continue
            # v4.65：先合并 config（含迁入的元数据键），分组与展示都从
            # 合并结果读（未迁移条目经 normalize_config 透传/原字段回退）。
            merged = merge_general_config(
                general, general_configs.get(general_id)
            )
            # v5.41：image 为空（None/缺省）时推导默认展示（只读不落盘）。
            _derive_default_image(merged, portrait_index)
            entry_group = _entry_group(merged, file_group)
            generals.append(
                _public_general(
                    general_id,
                    merged,
                    custom_by_id=custom_by_id,
                    group=entry_group,
                    group_label=(
                        label if entry_group == file_group
                        else GROUP_LABELS[entry_group]
                    ),
                )
            )

    label_by_id = {str(group["id"]): label for group, _, _, label in loaded}
    groups = [
        {
            "id": group_id,
            "label": label_by_id.get(group_id) or GROUP_LABELS[group_id],
            "generals": len(
                [item for item in generals if item.get("group") == group_id]
            ),
            "skills": len(
                [item for item in skills if item.get("group") == group_id]
            ),
        }
        for group_id in GROUP_ORDER
        # 拓印组只在有拓印战法时出现（战法库 / 选技弹窗保持干净）。
        if group_id != "tuo"
        or any(item.get("group") == "tuo" for item in skills)
    ]

    # v5.33（装备系统）：每个公开武将附带穿戴装备的六维属性加成（供前端
    # 详情面板 / 布阵卡金色标注）；无装备 / 数据文件缺失为六个 0.0。
    equipment_bonuses_by_uid = _equipment_bonuses_by_uid(root)
    for item in generals:
        item["equipment_bonuses"] = dict(
            equipment_bonuses_by_uid.get(
                str(item["uid"]), ZERO_EQUIPMENT_BONUSES
            )
        )

    bonds = [
        _bond_public(bond_id, bond)
        for bond_id, bond in bond_library.items()
        if isinstance(bond_id, str) and isinstance(bond, dict)
    ]

    meta = dict(meta)
    meta.setdefault("max_rounds", 8)
    meta.setdefault("max_command_cost", 20)
    meta.setdefault("max_troops", 10000)
    meta.setdefault("max_level", MAX_LEVEL)
    meta["generals_count"] = len(generals)
    meta["skills_count"] = len(skills)
    meta["bonds_count"] = len(bonds)
    meta["groups"] = groups

    return WebCatalog(
        generals=generals,
        skills=skills,
        bonds=bonds,
        meta=meta,
        data_dir=root,
    )


_CATALOG: WebCatalog | None = None


def load_catalog(force: bool = False) -> WebCatalog:
    global _CATALOG
    if force or _CATALOG is None:
        _CATALOG = build_catalog()
    return _CATALOG


def library_payload(catalog: WebCatalog | None = None) -> dict:
    return (catalog or load_catalog()).to_api()

def _require_int(
    value: Any,
    label: str,
    *,
    minimum: int = 1,
    maximum: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{label} 必须是整数")
    if value < minimum:
        raise ConfigError(f"{label} 不能小于 {minimum}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{label} 不能大于 {maximum}")
    return value


def _require_number(
    value: Any,
    label: str,
    *,
    minimum: float = 0.0,
    maximum: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{label} 必须是数字")
    number = float(value)
    if not math.isfinite(number):
        raise ConfigError(f"{label} 必须是有限数字")
    if number < minimum:
        raise ConfigError(f"{label} 不能小于 {minimum}")
    if maximum is not None and number > maximum:
        raise ConfigError(f"{label} 不能大于 {maximum}")
    return number


def _resolve_skill(catalog: WebCatalog, value: Any) -> dict:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError("战法标识必须是非空字符串")
    key = value.strip()
    skill = catalog.skills_by_uid.get(key)
    if skill is None:
        skill = catalog.skills_by_id.get(key)
    if skill is None:
        raise ConfigError(f"未知战法：{key}")
    return skill


def _inherent_skill_ids(catalog: WebCatalog) -> set[str]:
    """全部武将的自带战法 ID（v4.74：含多选一候选里未选中的）；自带战法
    不允许装配到携带槽位（兵种/阵法战法除外，见 SHARED_SKILL_TYPES）。"""

    ids: set[str] = set()
    for general in catalog.generals:
        if general.get("inherent_skill_id"):
            ids.add(str(general["inherent_skill_id"]))
        for option in general.get("inherent_skill_options") or []:
            ids.add(str(option))
    return ids


def _config_skill_definition(skill: dict) -> dict:
    definition = skill.get("definition") or {}
    return {
        key: value
        for key, value in definition.items()
        if key not in {"source", "sources", "source_title", "description"}
    }


# v5.33（装备系统）：装备属性加成的六维零值——无装备 / 数据文件缺失时
# 公开武将条目与战斗配置的缺省输出。
ZERO_EQUIPMENT_BONUSES = {
    "attack": 0.0,
    "defense": 0.0,
    "speed": 0.0,
    "intelligence": 0.0,
    "charisma": 0.0,
    "politics": 0.0,
}


def _held_equipment_items(state: dict, uid: str) -> list[dict]:
    """某武将（uid）当前穿戴的装备条目列表（v5.33 装备系统）。"""

    return [
        item
        for item in (state.get("items") or {}).values()
        if isinstance(item, dict) and item.get("holder") == uid
    ]


def _load_equipment_skills_meta(data_dir) -> dict[str, dict]:
    """装备特技元数据（v5.33 装备系统）。

    equipment_skills.json 缺失（旧数据目录 / 临时目录）时干净降级为空：
    静态属性特技不参与合计、引擎特技不收集，其余照常。
    """

    try:
        return load_skills(data_dir=data_dir)
    except FileNotFoundError:
        return {}


def _equipment_bonuses_by_uid(data_dir) -> dict[str, dict[str, float]]:
    """按武将 uid 汇总穿戴装备的六维属性加成（v5.33 装备系统）。

    装备本地数据文件缺失 / 损坏 / 无人穿戴时返回空 dict，消费方按全 0
    处理（战斗输出与无装备时逐字节一致）。
    """

    state = load_state(data_dir=data_dir)
    grouped: dict[str, list[dict]] = {}
    for item in (state.get("items") or {}).values():
        holder = item.get("holder") if isinstance(item, dict) else None
        if holder:
            grouped.setdefault(str(holder), []).append(item)
    if not grouped:
        return {}
    skills_meta = _load_equipment_skills_meta(data_dir)
    return {
        uid: items_attribute_bonuses(items, skills=skills_meta)
        for uid, items in grouped.items()
    }


def _load_weapon_kind_catalog(data_dir) -> dict:
    """按调用方数据目录读一次装备目录（v5.39 P1「武器种类」）。

    与 ``load_state`` / ``load_skill_defs`` 同一 ``data_dir`` 来源（临时
    目录 / 其它数据根下与特技定义保持一致）；目录文件缺失 / 损坏时降级
    为空 dict（``weapon_kind_of`` 对空表一律 None，条目不带 weapon_kind
    键、不报错，战斗输出与旧版一致）。``build_battle_config`` 每次构建
    只调用一次，武器条目归类复用同一份。
    """

    try:
        return load_equipment_catalog(data_dir=data_dir)
    except (FileNotFoundError, EquipmentError):
        return {}


def _apply_equipment_loadout(
    state: dict,
    *,
    uid: str,
    holder_name: str,
    skill_defs: dict[str, dict],
    skills_meta: dict[str, dict],
    skill_library: dict[str, dict],
    weapon_catalog: dict,
) -> tuple[list[str], list[dict]]:
    """汇总一名武将穿戴装备带来的属性加成清单与特技（v5.33 / v5.35）。

    v5.35（装备阶段）起：
    - 不再把六维加成累加进 ``attributes``（面板保持白值）——改为返回
      每件装备的载荷清单 ``[{item_id, item_name, attributes, skills}]``，
      其中 ``attributes`` 是该件装备自身的非零六维加成（不含特技
      bonus）；builder 在战前装备阶段把清单逐件逐属性施加为状态并出
      属性行；
    - 仍然收集 ``item_skill_ids`` 中**定义文件里实际存在**（skill_defs
      含该 id）的特技 id，并把对应定义写入 ``skill_library``；清单里每
      件装备的 ``skills`` 与总 ``skill_ids`` 顺序对齐（同件装备的特技
      在 ``equipment_skills`` 与 ``equipment_loadout`` 中按件聚簇）。

    v5.39（P1 武器种类）起：武器条目（装备库条目的 ``type`` 为
    ``"weapon"``，即装备目录 ``types[0]`` 的武器槽）按 ``weapon_catalog``
    （调用方按其数据目录读好的装备目录，含 ``weapon_kinds`` 归类表）
    自动带上 ``weapon_kind``（五类 id 之一）；非武器条目不带该键；
    名字不在归类表的武器也不带（按未装备处理）。本函数不读磁盘。

    未穿戴任何装备时不注入 skill_library，返回 ``([], [])``（战斗配置
    与无装备时逐字节一致）。
    """

    holder_items = _held_equipment_items(state, uid)
    if not holder_items:
        return [], []
    loadout: list[dict] = []
    skill_ids: list[str] = []
    for item in holder_items:
        attributes_raw = item.get("attributes")
        attributes: dict[str, float] = {}
        if isinstance(attributes_raw, dict):
            for key in ATTRIBUTE_ORDER:
                value = attributes_raw.get(key)
                if (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and float(value) != 0.0
                ):
                    # 相加前四舍五入到两位小数（装备属性两位、面板至多
                    # 一位，不会丢精度），避免浮点尾差进战报。
                    attributes[key] = round(float(value), 2)
        entry_skills: list[str] = []
        for skill_id in item_skill_ids(
            item, holder_name=holder_name, skills=skills_meta
        ):
            if skill_id in skill_defs and skill_id not in skill_ids:
                skill_ids.append(skill_id)
                skill_library[skill_id] = dict(skill_defs[skill_id])
                entry_skills.append(skill_id)
        # v5.39（P1 武器种类）：武器条目按目录归类表带 weapon_kind；
        # 非武器条目与归类表外的名字不带该键（config 层视同未装备）。
        entry: dict = {
            "item_id": str(item.get("id") or ""),
            "item_name": str(item.get("name") or ""),
            "attributes": attributes,
            "skills": entry_skills,
        }
        if item.get("type") == "weapon":
            kind = weapon_kind_of(weapon_catalog, entry["item_name"])
            if kind is not None:
                entry["weapon_kind"] = kind
        loadout.append(entry)
    # 引擎装备槽 v5.34 起扩为 EQUIPMENT_1..8 共 8 个；正常数据到不了
    # 9 个，超限时给中文报错而不是深层 IndexError（与 config.parse_general
    # 同口径）。
    if len(skill_ids) > MAX_EQUIPMENT_SKILLS:
        raise ConfigError(
            f"装备特技最多生效 {MAX_EQUIPMENT_SKILLS} 个"
            f"（当前 {len(skill_ids)} 个）："
            + "、".join(skill_ids)
        )
    return skill_ids, loadout


def _check_skill_admission(
    skill: dict,
    troop_type: str | None,
    general_name: str,
    label: str,
) -> None:
    required = skill.get("requires_troop_type")
    if skill["type"] == "TROOP" and required and troop_type != required:
        raise ConfigError(
            f"{general_name} 的{label}【{skill['name']}】需要"
            f"{TROOP_LABELS.get(required, required)}，当前兵种为"
            f"{TROOP_LABELS.get(troop_type, troop_type or '未选择')}"
        )
    applicable = skill.get("applicable_troop_types") or []
    if skill["type"] == "FORMATION" and applicable:
        if troop_type is None or troop_type not in applicable:
            allowed = "、".join(
                TROOP_LABELS.get(item, item) for item in applicable
            )
            raise ConfigError(
                f"{general_name} 的{label}【{skill['name']}】适用兵种为 "
                f"{allowed}，当前兵种为"
                f"{TROOP_LABELS.get(troop_type, troop_type or '未选择')}"
            )


def _active_bonds(catalog: WebCatalog, team_names: list[set[str]]) -> list[dict]:
    active: list[dict] = []
    for bond in catalog.bonds:
        members = set(bond.get("members") or [])
        if members and any(members <= names for names in team_names):
            active.append(
                {
                    "id": bond["id"],
                    "members": list(bond.get("members") or []),
                    "attack": bond.get("attack", 0.0),
                    "defense": bond.get("defense", 0.0),
                    "speed": bond.get("speed", 0.0),
                    "intelligence": bond.get("intelligence", 0.0),
                    "apply_states": list(bond.get("apply_states") or []),
                }
            )
    return active


def build_battle_config(
    request: dict, *, catalog: WebCatalog | None = None
) -> tuple[dict, int | None]:
    """把网页选择转换成可交给 ``simulate`` 的 JSON 配置。"""

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")

    teams_raw = request.get("teams")
    if not isinstance(teams_raw, list) or len(teams_raw) != 2:
        raise ConfigError("teams 必须恰好包含 2 支队伍")

    max_rounds = _require_int(
        request.get("max_rounds", catalog.meta.get("max_rounds", 8)),
        "max_rounds",
        maximum=50,
    )
    max_command_cost = _require_int(
        request.get(
            "max_command_cost", catalog.meta.get("max_command_cost", 20)
        ),
        "max_command_cost",
        maximum=99,
    )
    seed = request.get("seed")
    if seed is not None:
        seed = _require_int(seed, "seed", minimum=0)

    max_troops = int(catalog.meta.get("max_troops") or 10000)
    max_level = int(catalog.meta.get("max_level") or MAX_LEVEL)
    inherent_skill_ids = _inherent_skill_ids(catalog)
    skill_library: dict[str, dict] = {}
    team_names: list[set[str]] = []
    teams_config: list[dict] = []
    # v5.33（装备系统）：穿戴状态与特技定义。equipment_data.json 等本地
    # 文件缺失 / 损坏 / 无人穿戴时均为空，配置与战斗输出和改前逐字节一致。
    equipment_state = load_state(data_dir=catalog.data_dir)
    equipment_defs = load_skill_defs(data_dir=catalog.data_dir)
    equipment_skills_meta = _load_equipment_skills_meta(catalog.data_dir)
    # v5.39（P1 武器种类）：武器归类用同一数据目录的装备目录，整次构建
    # 只读一次（缺失 / 损坏降级空表 → 条目不带 weapon_kind）。
    weapon_kind_catalog = _load_weapon_kind_catalog(catalog.data_dir)

    for team_index, team_raw in enumerate(teams_raw):
        team_id = ("A", "B")[team_index]
        if not isinstance(team_raw, dict):
            raise ConfigError(f"{team_id} 队必须是对象")
        selections = team_raw.get("generals")
        if not isinstance(selections, list) or not 1 <= len(selections) <= 3:
            raise ConfigError(f"{team_id} 队必须选择 1-3 名武将")

        generals_config: list[dict] = []
        names: set[str] = set()
        # 同队同名战法检查（v4.55）：自带 + 携带按战法名比对（同名变体也算）。
        team_skill_names: list[str] = []
        for slot_index, selection in enumerate(selections):
            if not isinstance(selection, dict):
                raise ConfigError(
                    f"{team_id} 队第 {slot_index + 1} 名武将格式错误"
                )
            general_uid = selection.get("uid")
            general = catalog.generals_by_uid.get(general_uid)
            if general is None:
                raise ConfigError(f"未知武将：{general_uid}")
            general_name = str(general["name"])
            if general_name in names:
                raise ConfigError(
                    f"{team_id} 队存在同名武将：{general_name}，请更换其中一个"
                )
            names.add(general_name)

            troops = _require_int(
                selection.get("troops", general.get("troops", 1000)),
                f"{team_id} 队 {general_name} 的兵力",
                maximum=max_troops,
            )
            level = _require_int(
                selection.get("level", general.get("level", 50)),
                f"{team_id} 队 {general_name} 的等级",
                minimum=1,
                maximum=max_level,
            )
            attributes = attributes_at_level(general, level)
            # v5.33（装备系统）/ v5.35（装备阶段）：面板保持白值；穿戴装备
            # 的六维加成以逐件清单形式传给 builder（战前装备阶段施加状态
            # 并出属性行），特技照旧注入 skill_library。未穿戴时不产生任何
            # 键变化。
            equipment_skill_ids, equipment_loadout = _apply_equipment_loadout(
                equipment_state,
                uid=str(general_uid),
                holder_name=general_name,
                skill_defs=equipment_defs,
                skills_meta=equipment_skills_meta,
                skill_library=skill_library,
                weapon_catalog=weapon_kind_catalog,
            )
            troop_raw = selection.get(
                "troop_type", general.get("troop_type")
            )
            if troop_raw is None:
                troop_type = None
            else:
                troop_type = str(troop_raw).upper()
                if troop_type not in TROOP_TYPE_NAMES:
                    raise ConfigError(
                        f"{general_name} 的兵种非法：{troop_raw}"
                    )

            # v4.74（自带战法多选一）：当前选中的自带 = 请求 inherent_skill_uid
            # （布阵页本局切换）> config inherent_skill_choice（详情页持久切换）
            # > generals.json inherent_skill（缺省）。非候选一律 ConfigError。
            options = [
                str(item) for item in (general.get("inherent_skill_options") or [])
            ]
            choice = str(general.get("inherent_skill_choice") or "").strip() or None
            request_uid = selection.get("inherent_skill_uid")
            if request_uid is not None and not isinstance(request_uid, str):
                raise ConfigError(f"{general_name} 的 inherent_skill_uid 必须是字符串")
            request_id = None
            if request_uid:
                request_skill = catalog.skills_by_uid.get(request_uid.strip())
                request_id = (
                    str(request_skill["id"]) if request_skill else None
                )
                if request_id is None:
                    raise ConfigError(
                        f"{general_name} 的自带战法不在战法库：{request_uid}"
                    )
            if options:
                chosen_id = request_id or choice or general.get("inherent_skill_id")
                if chosen_id not in options:
                    raise ConfigError(
                        f"{general_name} 的自带战法不在候选列表：{chosen_id}"
                        f"（候选：{'、'.join(options)}）"
                    )
                inherent_id = chosen_id
            else:
                default_id = general.get("inherent_skill_id")
                if request_id is not None and request_id != default_id:
                    raise ConfigError(
                        f"{general_name} 没有可选自带战法：{request_uid}"
                    )
                inherent_id = default_id
            inherent_skill = (
                catalog.skills_by_id.get(inherent_id)
                if inherent_id
                else None
            )
            if inherent_id and inherent_skill is None:
                raise ConfigError(
                    f"{general_name} 的自带战法不在战法库：{inherent_id}"
                )
            if inherent_skill is not None:
                _check_skill_admission(
                    inherent_skill, troop_type, general_name, "自带战法"
                )
                team_skill_names.append(str(inherent_skill["name"]))
                skill_library[inherent_skill["id"]] = (
                    _config_skill_definition(inherent_skill)
                )

            # v5.22：该武将「自己的」自带战法集合（当前选择 + 全部多选一候选），
            # 用于拓印携带限制。
            own_inherent_ids = {
                str(general.get("inherent_skill_id") or ""), *options,
            }
            own_inherent_ids.discard("")

            if "carried_skill_uids" in selection:
                carried_raw = selection.get("carried_skill_uids") or []
            else:
                carried_raw = general.get("carried_skill_uids") or []
            if not isinstance(carried_raw, list) or len(carried_raw) > 2:
                raise ConfigError(f"{general_name} 最多选择 2 个携带战法")

            carried_ids: list[str] = []
            seen_skill_ids = {inherent_id} if inherent_id else set()
            for skill_value in carried_raw:
                if skill_value is None:
                    continue
                skill = _resolve_skill(catalog, skill_value)
                if skill["id"] in seen_skill_ids:
                    raise ConfigError(
                        f"{general_name} 重复装备战法：{skill['name']}"
                    )
                # 兵种/阵法战法可被任意武将携带（如兀突骨自带的藤甲兵）；
                # 队伍内兵种/阵法唯一性由 _check_skill_admission 之外的
                # 兵种战法唯一校验（config TROOP/FORMATION 准入）把关。
                if (
                    skill["id"] in inherent_skill_ids
                    and skill["type"] not in SHARED_SKILL_TYPES
                ):
                    raise ConfigError(
                        f"{general_name} 不能携带武将的自带战法：{skill['name']}"
                    )
                # v5.22：拓印限制——不能携带自己自带战法的拓版
                # （拓·威武并昭 对 sp马超 不可携带；其他武将照常）。
                # 兵种/阵法类与自带规则一致豁免（SHARED 类型可共享）。
                if (
                    skill["id"].startswith("tuo_")
                    and skill["id"][4:] in own_inherent_ids
                    and skill["type"] not in SHARED_SKILL_TYPES
                ):
                    raise ConfigError(
                        f"{general_name} 不能携带自己的拓印战法：{skill['name']}"
                    )
                _check_skill_admission(
                    skill, troop_type, general_name, "携带战法"
                )
                team_skill_names.append(str(skill["name"]))
                seen_skill_ids.add(skill["id"])
                carried_ids.append(skill["id"])
                skill_library[skill["id"]] = (
                    _config_skill_definition(skill)
                )

            general_config: dict = {
                "name": general_name,
                "position": POSITIONS[slot_index],
                "troops": troops,
                "attack": attributes.get("attack", 0.0),
                "defense": attributes.get("defense", 0.0),
                "speed": attributes.get("speed", 0.0),
                "level": level,
                "morale": general.get("morale", 100),
                "carried_skills": carried_ids,
                "star": int(general.get("star") or 5),
                "advancement": int(general.get("advancement") or 0),
                "collection_skin": coerce_bool(
                    general.get("collection_skin"), False
                ),
                "dynamic_skin": coerce_bool(
                    general.get("dynamic_skin"), False
                ),
                # 武将标签：“仙人”（全属性 ×1.3）与“蛮族”（兵种战法按阵容
                # 判定，如象兵）。此前网页对战没有透传 immortal，仙人加成
                # 只在命令行样例里生效（2026-11-24 补上）。
                "immortal": coerce_bool(general.get("immortal"), False),
                "barbarian": coerce_bool(general.get("barbarian"), False),
                # 黄巾军标签（v5.35）：道纲等按标签判定的战法在网页对战同样生效。
                "yellow_turban": coerce_bool(
                    general.get("yellow_turban"), False
                ),
                # 性别标签（v4.96 魅惑）：FEMALE / MALE，未标注不透传。
                **(
                    {"gender": general["gender"].upper()}
                    if isinstance(general.get("gender"), str)
                    and general["gender"].strip()
                    else {}
                ),
                "allocated_attributes": dict(
                    general.get("allocated_attributes") or {}
                ),
            }
            if attributes.get("intelligence") is not None:
                general_config["intelligence"] = attributes["intelligence"]
            if attributes.get("charisma") is not None:
                general_config["charisma"] = attributes["charisma"]
            if attributes.get("politics") is not None:
                general_config["politics"] = attributes["politics"]
            if troop_type is not None:
                general_config["troop_type"] = troop_type
            if general.get("troop_aptitude"):
                general_config["troop_aptitude"] = general["troop_aptitude"]
            if general.get("aptitudes"):
                general_config["aptitudes"] = dict(general["aptitudes"])
            if general.get("command_cost") is not None:
                general_config["command_cost"] = general["command_cost"]
            if general.get("faction"):
                general_config["faction"] = general["faction"]
            if inherent_id:
                general_config["inherent_skill"] = inherent_id
            if equipment_skill_ids:
                general_config["equipment_skills"] = equipment_skill_ids
            if equipment_loadout:
                general_config["equipment_loadout"] = equipment_loadout
            generals_config.append(general_config)

        team_names.append(names)
        # 同队同名战法（v4.55，用户口径 2026-11-27）：按名比对，重复即拒绝。
        duplicates = sorted(
            {
                name
                for name in team_skill_names
                if team_skill_names.count(name) > 1
            }
        )
        if duplicates:
            raise ConfigError(f"同队不能携带同名战法：【{duplicates[0]}】")
        teams_config.append(
            {"team_id": team_id, "generals": generals_config}
        )

    config = {
        "battle_id": "web-battle",
        "max_rounds": max_rounds,
        "max_command_cost": max_command_cost,
        "skill_library": skill_library,
        "bonds": _active_bonds(catalog, team_names),
        "teams": teams_config,
    }
    parse_config(config)
    return config, seed


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def run_web_battle(
    request: dict, *, catalog: WebCatalog | None = None
) -> dict:
    # 未显式传入目录时重新读取 data/，保证手工修改立即生效。
    catalog = catalog or load_catalog(force=True)
    config, seed = build_battle_config(request, catalog=catalog)
    outcome = simulate(config, seed=seed)
    return {
        "ok": True,
        "seed": seed,
        "result": {
            "winner_team_id": outcome.winner_team_id,
            "is_draw": outcome.is_draw,
            "reason": outcome.reason,
            "rounds_completed": outcome.rounds_completed,
            "final_troops": outcome.final_troops,
            "report_text": outcome.report_text,
            "report_text_simple": outcome.report_text_simple,
            "summary_text": outcome.summary_text,
            "stats": _json_safe(outcome.stats),
        },
    }


_DATA_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,63}$")


def _write_json_atomic(path: Path, document: dict) -> None:
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp.replace(path)
    finally:
        if temp.exists():
            temp.unlink()


def _destination_group(catalog: WebCatalog, destination: Any) -> dict:
    key = str(destination or "").strip().lower()
    for group in LIBRARY_GROUPS:
        if str(group["id"]) == key:
            return group
    raise ConfigError("写入分类必须是 main（三战）或 test（测试）")


def _data_id(raw: Any, label: str) -> str:
    value = str(raw or "").strip()
    if not _DATA_ID_PATTERN.fullmatch(value):
        raise ConfigError(
            f"{label} 必须是小写字母开头的 3-64 位 snake_case ID"
        )
    return value


def _skill_id_set(catalog: WebCatalog) -> set[str]:
    return set(catalog.skills_by_id)


def create_general(
    request: dict, *, catalog: WebCatalog | None = None
) -> tuple[WebCatalog, dict]:
    """Create a general in generals.json and general_config.json."""

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    group = _destination_group(catalog, request.get("destination"))
    general_raw = request.get("general")
    config_raw = request.get("general_config")
    if not isinstance(general_raw, dict):
        raise ConfigError("general 必须是对象")
    if config_raw is not None and not isinstance(config_raw, dict):
        raise ConfigError("general_config 必须是对象")

    uid = _data_id(general_raw.get("id") or general_raw.get("uid"), "武将 ID")
    if uid in catalog.generals_by_uid:
        raise ConfigError(f"武将 ID 已存在：{uid}")
    name = str(general_raw.get("name") or "").strip()
    if not name:
        raise ConfigError("武将 name 不能为空")

    base_raw = general_raw.get("base_attributes")
    growth_raw = general_raw.get("growth")
    if not isinstance(base_raw, dict) or not isinstance(growth_raw, dict):
        raise ConfigError("general.base_attributes / growth 必须是对象")
    base_attributes: dict[str, float] = {}
    growth: dict[str, float] = {}
    for key in STAT_KEYS:
        base_attributes[key] = round(
            _require_number(
                base_raw.get(key), f"general.base_attributes.{key}", maximum=9999
            ),
            1,
        )
        growth[key] = round(
            _require_number(
                growth_raw.get(key), f"general.growth.{key}", maximum=10
            ),
            1,
        )

    aptitudes: dict[str, str] = {}
    aptitudes_raw = general_raw.get("aptitudes")
    if aptitudes_raw is not None:
        if not isinstance(aptitudes_raw, dict):
            raise ConfigError("general.aptitudes 必须是对象")
        for troop_type, grade in aptitudes_raw.items():
            troop_key = str(troop_type).upper()
            if troop_key not in TROOP_TYPE_NAMES:
                raise ConfigError(f"未知兵种适性：{troop_type}")
            grade_value = str(grade).upper()
            if grade_value not in TROOP_APTITUDE_NAMES:
                raise ConfigError(f"兵种适性必须是 S/A/B/C：{troop_type}")
            aptitudes[troop_key] = grade_value

    star = _require_int(
        general_raw.get("star", 5), "general.star", minimum=3, maximum=5
    )
    inherent = general_raw.get("inherent_skill")
    if inherent is not None:
        inherent = str(inherent).strip()
        if inherent not in _skill_id_set(catalog):
            raise ConfigError(f"未知自带战法：{inherent}")
    carried_raw = general_raw.get("carried_skills") or []
    if not isinstance(carried_raw, list):
        raise ConfigError("general.carried_skills 必须是数组")
    if len(carried_raw) > 2:
        raise ConfigError("每名武将最多 2 个携带战法")
    carried = []
    for item in carried_raw:
        skill_id = str(item).strip()
        if skill_id not in _skill_id_set(catalog):
            raise ConfigError(f"未知携带战法：{skill_id}")
        if skill_id in carried:
            raise ConfigError(f"携带战法重复：{skill_id}")
        carried.append(skill_id)
    if inherent and inherent in carried:
        raise ConfigError("自带战法和携带战法不能重复")

    entry = {
        key: value
        for key, value in general_raw.items()
        if key not in {"id", "uid", GENERAL_IMAGE_KEY} | set(GENERAL_META_KEYS)
    }
    entry.update(
        {
            "name": name,
            "base_attributes": base_attributes,
            "growth": growth,
            "aptitudes": aptitudes,
            "star": star,
            "inherent_skill": inherent,
            "carried_skills": carried,
        }
    )
    # 元数据（v4.65 迁移）：写 general_config.json 条目，不进 generals.json。
    # v5.41：image 移出随库元数据键、归本地 general_data.json——提案里的
    # image 单独收出，经 normalize_config 显式保留后随写入分流到 data。
    general_meta = {
        key: general_raw[key]
        for key in GENERAL_META_KEYS
        if general_raw.get(key) is not None
    }
    general_meta.setdefault("source", "ai_import")
    general_meta.setdefault("source_title", "AI导入")
    general_meta.setdefault("origin", "library")
    general_meta.setdefault("library_key", uid)
    general_image = general_raw.get(GENERAL_IMAGE_KEY)
    return _create_general_config_and_write(
        catalog,
        group,
        uid,
        entry,
        config_raw,
        general_meta=general_meta,
        general_image=general_image,
    )


def _create_general_config_and_write(
    catalog: WebCatalog,
    group: dict,
    uid: str,
    entry: dict,
    config_raw: dict | None,
    *,
    general_meta: dict | None = None,
    general_image: Any = None,
) -> tuple[WebCatalog, dict]:
    config_input = dict(config_raw or {})
    config_input.pop("total_attributes", None)
    level = _require_int(
        config_input.get("level", 50),
        "general_config.level",
        minimum=1,
        maximum=MAX_LEVEL,
    )
    advancement = _require_int(
        config_input.get("advancement", 0),
        "general_config.advancement",
        minimum=0,
        maximum=int(entry["star"]),
    )
    allocations = normalize_allocations(config_input.get("allocated_attributes"))
    if allocated_free_points(allocations) > total_free_points(
        level,
        advancement,
        collection_skin=coerce_bool(
            config_input.get("collection_skin"), False
        ),
        dynamic_skin=coerce_bool(
            config_input.get("dynamic_skin"), False
        ),
    ):
        raise ConfigError("general_config 已分配自由点超过可用上限")
    troop_type = config_input.get("troop_type")
    if troop_type is not None:
        troop_type = str(troop_type).upper()
        if troop_type not in TROOP_TYPE_NAMES:
            raise ConfigError(f"兵种非法：{troop_type}")
    position = str(config_input.get("position", "COMMANDER")).upper()
    if position not in ("COMMANDER", "DEPUTY_1", "DEPUTY_2"):
        raise ConfigError(f"位置非法：{position}")
    config_input["level"] = level
    config_input["advancement"] = advancement
    config_input["allocated_attributes"] = allocations
    config_input["position"] = position
    if troop_type is not None:
        config_input["troop_type"] = troop_type
    normalized_config = normalize_config(entry, config_input)
    # 元数据（v4.65）：并入 config 条目（normalize_config 透传元数据键，
    # 这里显式补充以兼容提案携带的字段）。
    for key, value in (general_meta or {}).items():
        normalized_config[key] = value
    # v5.41：提案携带的展示立绘地址写进本地 data 半边（image 不再是随库
    # 元数据键）；空值不写字段，展示由推导默认兜底。
    if general_image:
        normalized_config[GENERAL_IMAGE_KEY] = general_image

    path = Path(catalog.data_dir) / str(group["generals"])
    document = _load_json(path)
    library = document.get("general_library")
    if not isinstance(library, dict):
        raise ConfigError(f"{path.name} 的 general_library 必须是对象")
    if uid in library:
        raise ConfigError(f"武将 ID 已存在：{uid}")
    configs = load_general_configs(catalog.data_dir)
    if uid in configs:
        raise ConfigError(f"general_config 中已存在武将：{uid}")
    library[uid] = entry
    configs[uid] = normalized_config
    old_document = path.read_text(encoding="utf-8")
    # v4.98：config/data/team 三文件由 write_general_configs 分流写入，
    # 回滚也走同一入口做语义恢复（写回快照视图）。
    old_configs = {key: dict(value) for key, value in configs.items()}
    try:
        _write_json_atomic(path, document)
        write_general_configs(configs, catalog.data_dir)
        new_catalog = build_catalog(catalog.data_dir)
        updated = new_catalog.generals_by_uid.get(uid)
        if updated is None:
            raise ConfigError("写入后无法读取新武将")
    except Exception:
        path.write_text(old_document, encoding="utf-8")
        write_general_configs(old_configs, catalog.data_dir)
        raise
    if Path(catalog.data_dir).resolve() == DATA_DIR.resolve():
        global _CATALOG
        _CATALOG = new_catalog
    return new_catalog, updated


def create_skill(
    request: dict, *, catalog: WebCatalog | None = None
) -> tuple[WebCatalog, dict]:
    """Create a skill in skills.json and skill_config.json."""

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    group = _destination_group(catalog, request.get("destination"))
    skill_raw = request.get("skill")
    config_raw = request.get("skill_config") or {}
    if not isinstance(skill_raw, dict):
        raise ConfigError("skill 必须是对象")
    if not isinstance(config_raw, dict):
        raise ConfigError("skill_config 必须是对象")

    uid = _data_id(skill_raw.get("id") or skill_raw.get("uid"), "战法 ID")
    if uid in catalog.skills_by_id:
        raise ConfigError(f"战法 ID 已存在：{uid}")
    entry = {
        key: value
        for key, value in skill_raw.items()
        if key not in {"id", "uid"} | set(SKILL_CONFIG_META_KEYS)
        and key != "description"
    }
    if not str(entry.get("name") or "").strip():
        raise ConfigError("战法 name 不能为空")
    # 元数据（v4.65 迁移）：写 skill_config.json，不进战法条目。
    skill_meta = {
        key: skill_raw[key]
        for key in SKILL_CONFIG_META_KEYS
        if skill_raw.get(key) is not None
    }
    skill_meta.setdefault("source", "ai_import")
    skill_meta.setdefault("source_title", "AI导入")
    try:
        parse_skill_spec({"id": uid, **entry}, f"$.skill.{uid}")
    except ConfigError:
        raise
    except Exception as exc:
        raise ConfigError(f"战法定义校验失败：{exc}") from exc

    description = config_raw.get("description")
    if description is None:
        description = skill_raw.get("description")
    description = str(description or "").strip() or None
    tags = _normalize_skill_tags(
        config_raw.get("tags"), path=f"skill_config.{uid}"
    )
    metadata = {"description": description, "tags": tags}
    for key in SKILL_CONFIG_META_KEYS:
        # v5.39：AI 导入把 library_group 等元数据放进 skill_config
        # （写入前校验会自动补 custom 分组），config 侧的值优先落库。
        value = config_raw.get(key)
        if value is None:
            value = skill_meta.get(key)
        if value is not None:
            metadata[key] = value

    path = Path(catalog.data_dir) / str(group["skills"])
    config_path = Path(catalog.data_dir) / "skill_config.json"
    document = _load_json(path)
    library = document.get("skill_library")
    if not isinstance(library, dict):
        raise ConfigError(f"{path.name} 的 skill_library 必须是对象")
    if uid in library:
        raise ConfigError(f"战法 ID 已存在：{uid}")
    configs_doc = _load_json_optional(
        config_path, {"schema_version": 1, "skills": {}}
    )
    configs = configs_doc.get("skills") or {}
    if not isinstance(configs, dict):
        raise ConfigError("skill_config.json 的 skills 必须是对象")
    if uid in configs:
        raise ConfigError(f"skill_config 中已存在战法：{uid}")
    library[uid] = entry
    configs[uid] = metadata
    old_document = path.read_text(encoding="utf-8")
    old_configs = (
        config_path.read_text(encoding="utf-8") if config_path.exists() else None
    )
    try:
        _write_json_atomic(path, document)
        _write_json_atomic(
            config_path,
            {"schema_version": 1, "skills": configs},
        )
        new_catalog = build_catalog(catalog.data_dir)
        updated = new_catalog.skills_by_id.get(uid)
        if updated is None:
            raise ConfigError("写入后无法读取新战法")
    except Exception:
        path.write_text(old_document, encoding="utf-8")
        if old_configs is None:
            if config_path.exists():
                config_path.unlink()
        else:
            config_path.write_text(old_configs, encoding="utf-8")
        raise
    if Path(catalog.data_dir).resolve() == DATA_DIR.resolve():
        global _CATALOG
        _CATALOG = new_catalog
    return new_catalog, updated


def create_tuo_skill(
    request: dict, *, catalog: WebCatalog | None = None
) -> tuple[WebCatalog, dict]:
    """拓印一个武将自带战法（v5.18）。

    深拷贝母本定义 → 全部缩放 b +100、id 加 tuo_ 前缀、名字加「拓·」
    （``tuo_data.derive_tuo_entry``）→ ``parse_skill_spec`` 完整校验 →
    写入独立的 ``tuo_skills.json`` / ``tuo_skill_config.json``（两笔原子写
    带快照还原）。槽位语义：``slot`` 缺省追加第一个空位（满 8 拒绝）；
    给定槽位 = 更换（覆盖该槽，旧条目连同元数据一并移除）。不提供删除。
    重复拓印返回 400；「库有条目但 config 缺 metadata」的残缺在锁内补写
    元数据后按正常拓印返回（自愈，2026-12）。
    """

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    source_id = _data_id(request.get("source_skill_id"), "母本战法 ID")
    slot_raw = request.get("slot")
    if slot_raw is None:
        slot: int | None = None
    elif isinstance(slot_raw, bool) or not isinstance(slot_raw, int):
        raise ConfigError("slot 必须是整数（0-7）")
    else:
        slot = slot_raw

    source = catalog.skills_by_id.get(source_id)
    if source is None:
        raise ConfigError(f"母本战法不存在：{source_id}")
    inherent_ids: set[str] = set()
    for general in catalog.generals:
        if general.get("inherent_skill_id"):
            inherent_ids.add(str(general["inherent_skill_id"]))
        for option in general.get("inherent_skill_options") or []:
            if option:
                inherent_ids.add(str(option))
    if source_id not in inherent_ids:
        raise ConfigError("只能拓印武将自带战法")
    definition = source.get("definition")
    if not isinstance(definition, dict):
        raise ConfigError(f"母本战法缺少定义：{source_id}")

    new_id, entry = derive_tuo_entry(source_id, definition)
    metadata = {
        "description": str(source.get("description") or "").strip() or None,
        "tags": _normalize_skill_tags(
            source.get("tags"), path=f"tuo.{new_id}"
        ),
        "source": "tuo",
        "source_title": "拓印",
    }

    path = tuo_skills_path(catalog.data_dir)
    config_path = tuo_config_path(catalog.data_dir)
    with _locked(path):
        document = load_tuo_library(path)
        library = document["skill_library"]
        configs_doc = load_tuo_configs(config_path)
        configs = configs_doc["skills"]
        if new_id in library:
            # 拓印自愈（本地口径）：库已有同母本条目但 config 缺该 id 条目
            # （旧版本两笔原子写中途失败可能留下这种残缺）——锁内按四键
            # 口径补写 metadata 后按正常拓印返回；库与 config 都齐才算
            # 重复拓印（400）。
            if new_id in configs:
                raise ConfigError(
                    f"该战法已拓印：{source.get('name') or source_id}"
                )
            configs[new_id] = metadata
            old_configs = (
                config_path.read_text(encoding="utf-8")
                if config_path.exists()
                else None
            )
            try:
                _write_json_atomic(config_path, {"skills": configs})
            except Exception:
                if old_configs is None:
                    if config_path.exists():
                        config_path.unlink()
                else:
                    config_path.write_text(old_configs, encoding="utf-8")
                raise
        else:
            items = list(library.items())
            if slot is None:
                if len(items) >= MAX_TUO_SLOTS:
                    raise ConfigError(
                        f"拓印已满 {MAX_TUO_SLOTS} 个，请更换已有拓印"
                    )
                items.append((new_id, entry))
            else:
                if not 0 <= slot < min(MAX_TUO_SLOTS, len(items)):
                    raise ConfigError(f"槽位越界：{slot}")
                items[slot] = (new_id, entry)
            new_library = dict(items)
            parse_skill_spec(
                {"id": new_id, **entry}, f"$.tuo_skill_library.{new_id}"
            )
            for old_id in set(library) - set(new_library):
                configs.pop(old_id, None)
            configs[new_id] = metadata
            # 两笔原子写（v5.23 补回滚）：第二笔失败会留下「库有条目、
            # config 缺 metadata」的残缺——照 create_skill 范式快照还原，
            # 让失败不留半成品（残缺出现时下一次拓印走上方自愈分支）。
            old_document = (
                path.read_text(encoding="utf-8") if path.exists() else None
            )
            old_configs = (
                config_path.read_text(encoding="utf-8")
                if config_path.exists()
                else None
            )
            try:
                _write_json_atomic(path, {"skill_library": new_library})
                _write_json_atomic(config_path, {"skills": configs})
            except Exception:
                if old_document is None:
                    if path.exists():
                        path.unlink()
                else:
                    path.write_text(old_document, encoding="utf-8")
                if old_configs is None:
                    if config_path.exists():
                        config_path.unlink()
                else:
                    config_path.write_text(old_configs, encoding="utf-8")
                raise

    new_catalog = build_catalog(catalog.data_dir)
    updated = new_catalog.skills_by_id.get(new_id)
    if updated is None:
        raise ConfigError("写入后无法读取拓印战法")
    if Path(catalog.data_dir).resolve() == DATA_DIR.resolve():
        global _CATALOG
        _CATALOG = new_catalog
    return new_catalog, updated


def update_general(
    request: dict, *, catalog: WebCatalog | None = None
) -> tuple[WebCatalog, dict]:
    """保存武将的基础属性、成长、适性和阵营到基础 generals 文件。"""

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    uid = request.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    if uid not in catalog.generals_by_uid:
        raise ConfigError(f"未知武将：{uid}")

    # 部分更新友好：未携带 base_attributes / growth 时沿用现值
    #（如仅修改携带战法的请求）。
    base_raw = request.get("base_attributes")
    growth_raw = request.get("growth")
    if base_raw is None:
        base_raw = dict(catalog.generals_by_uid[uid].get("base_attributes") or {})
    if growth_raw is None:
        growth_raw = dict(catalog.generals_by_uid[uid].get("growth") or {})
    if not isinstance(base_raw, dict) or not isinstance(growth_raw, dict):
        raise ConfigError("base_attributes / growth 必须是对象")

    existing = catalog.generals_by_uid[uid]
    existing_base = existing.get("base_attributes") or {}
    existing_growth = existing.get("growth") or {}
    base_attributes: dict[str, float] = {}
    growth: dict[str, float] = {}
    for key in STAT_KEYS:
        # 旧版前端只提交四项战斗属性；缺失的魅力/政治沿用当前值。
        base_value = base_raw.get(key)
        if base_value is None:
            base_value = existing_base.get(key)
        if base_value is None:
            base_value = existing.get(key)
        if base_value is None:
            base_value = 0.0
        growth_value = growth_raw.get(key)
        if growth_value is None:
            growth_value = existing_growth.get(key)
        if growth_value is None:
            growth_value = 0.0
        base_attributes[key] = round(
            _require_number(
                base_value,
                f"base_attributes.{key}",
                maximum=9999,
            ),
            1,
        )
        growth[key] = round(
            _require_number(
                growth_value,
                f"growth.{key}",
                maximum=10,
            ),
            1,
        )

    aptitudes: dict[str, str] | None = None
    if "aptitudes" in request:
        raw_aptitudes = request.get("aptitudes")
        if not isinstance(raw_aptitudes, dict):
            raise ConfigError("aptitudes 必须是对象")
        aptitudes = {}
        for troop_type, grade in raw_aptitudes.items():
            troop_key = str(troop_type).upper()
            if troop_key not in TROOP_TYPE_NAMES:
                raise ConfigError(f"未知兵种适性：{troop_type}")
            grade_value = str(grade).upper()
            if grade_value not in TROOP_APTITUDE_NAMES:
                raise ConfigError(f"兵种适性必须是 S/A/B/C：{troop_type}")
            aptitudes[troop_key] = grade_value

    faction = request.get("faction", ...)
    if faction is not ...:
        if faction is not None and not isinstance(faction, str):
            raise ConfigError("faction 必须是字符串或 null")
        faction = (faction or "").strip() or None

    carried_skills: list[str] | None = None
    if "carried_skills" in request:
        raw_carried = request.get("carried_skills")
        if not isinstance(raw_carried, list) or len(raw_carried) > 2:
            raise ConfigError("carried_skills 必须是不超过 2 个战法 id 的数组")
        known_ids = set(catalog.skills_by_id.keys())
        carried_skills = []
        for value in raw_carried:
            if value in (None, ""):
                continue
            skill_id = str(value).strip()
            if skill_id not in known_ids:
                raise ConfigError(f"未知战法：{skill_id}")
            if skill_id in carried_skills:
                raise ConfigError(f"重复携带同一战法：{skill_id}")
            carried_skills.append(skill_id)

    group_id = str(existing.get("group") or "main")
    filename = next(
        (
            str(group["generals"])
            for group in LIBRARY_GROUPS
            if str(group["id"]) == group_id
        ),
        "generals.json",
    )
    path = Path(catalog.data_dir) / filename
    document = _load_json(path)
    library = document.get("general_library")
    if not isinstance(library, dict) or uid not in library:
        raise ConfigError(f"数据文件中不存在武将：{uid}")
    entry = library[uid]
    if not isinstance(entry, dict):
        raise ConfigError(f"武将数据格式错误：{uid}")

    entry["base_attributes"] = base_attributes
    entry["growth"] = growth
    if aptitudes is not None:
        entry["aptitudes"] = aptitudes
    if faction is not ...:
        entry["faction"] = faction
    if carried_skills is not None:
        entry["carried_skills"] = carried_skills
    star_value = request.get("star", ...)
    if star_value is not ...:
        entry["star"] = _require_int(
            star_value, "star", minimum=3, maximum=5
        )
    # 动态字段只存配置分离后的本地 data（general_data.json，v4.98），
    # 避免基础库再次混入派生数据。
    for dynamic_key in (
        "attack",
        "defense",
        "speed",
        "intelligence",
        "charisma",
        "politics",
        "level",
        "morale",
        "troop_type",
        "troop_aptitude",
        "position",
        "troops",
        "advancement",
        "advancement_stars",
    ):
        entry.pop(dynamic_key, None)

    configs = load_general_configs(catalog.data_dir)
    configs[uid] = normalize_config(entry, configs.get(uid))
    write_general_configs(configs, catalog.data_dir)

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

    new_catalog = build_catalog(catalog.data_dir)
    updated = new_catalog.generals_by_uid.get(uid)
    if updated is None:
        raise ConfigError("保存后无法重新读取武将数据")
    if Path(catalog.data_dir).resolve() == DATA_DIR.resolve():
        global _CATALOG
        _CATALOG = new_catalog
    return new_catalog, updated


def update_general_config(
    request: dict, *, catalog: WebCatalog | None = None
) -> tuple[WebCatalog, dict]:
    """保存等级、进阶、兵种和自由属性分配到本地 data/general_data.json
    （v4.98 分离：对战状态只在本地，不随库分发）。

    等级与进阶只允许增加；``reset=True`` 时强制恢复为 1 级、零进阶、清空
    已分配自由点并熄灭典藏/动态皮肤参数（皮肤切回原皮），是该规则唯一的
    降级入口。
    """

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    uid = request.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    general = catalog.generals_by_uid.get(uid)
    if general is None:
        raise ConfigError(f"未知武将：{uid}")

    configs = load_general_configs(catalog.data_dir)
    existing = configs.get(uid) or {}
    reset = bool(request.get("reset"))
    star = max(3, min(5, int(general.get("star") or 5)))
    existing_level = max(
        1,
        min(
            MAX_LEVEL,
            int(existing.get("level", general.get("level", 50)) or 50),
        ),
    )
    existing_advancement = max(
        0,
        min(
            star,
            int(
                existing.get(
                    "advancement", general.get("advancement", 0)
                )
                or 0
            ),
        ),
    )

    if reset:
        level = 1
        advancement = 0
        allocations = normalize_allocations({})
        collection_skin = False
        dynamic_skin = False
    else:
        level = _require_int(
            request.get("level", existing_level),
            "level",
            minimum=1,
            maximum=MAX_LEVEL,
        )
        if level < existing_level:
            raise ConfigError(
                f"等级只能增加，不能从 {existing_level} 降低到 {level}"
            )
        advancement = _require_int(
            request.get("advancement", existing_advancement),
            "advancement",
            minimum=0,
            maximum=star,
        )
        if advancement < existing_advancement:
            raise ConfigError(
                f"进阶数只能增加，不能从 {existing_advancement} 降低到 {advancement}"
            )
        allocations = normalize_allocations(
            request.get(
                "allocated_attributes",
                existing.get("allocated_attributes", {}),
            )
        )
        collection_skin = coerce_bool(
            request.get(
                "collection_skin", existing.get("collection_skin", False)
            ),
            False,
        )
        dynamic_skin = coerce_bool(
            request.get(
                "dynamic_skin", existing.get("dynamic_skin", False)
            ),
            False,
        )
    spent = allocated_free_points(allocations)
    available_total = total_free_points(
        level,
        advancement,
        collection_skin=collection_skin,
        dynamic_skin=dynamic_skin,
    )
    if spent > available_total:
        raise ConfigError(
            f"已分配自由点 {spent} 超过当前可用上限 {available_total}"
        )

    troop_type = request.get(
        "troop_type",
        existing.get("troop_type", general.get("troop_type")),
    )
    if troop_type is not None:
        troop_type = str(troop_type).upper()
        if troop_type not in TROOP_TYPE_NAMES:
            raise ConfigError(f"兵种非法：{troop_type}")

    max_troops = max(1, int(general.get("max_troops") or 10000))
    troops = _require_int(
        existing.get("troops", general.get("troops", 1000))
        if reset
        else request.get("troops", existing.get("troops", general.get("troops", 1000))),
        "troops",
        minimum=1,
        maximum=max_troops,
    )

    # 兵种宝物（v4.54）：重置是唯一熄灭入口——清等级/进阶/自由点/皮肤的
    # 同时卸下宝物；非 reset 从现有配置继承（升级、加点不丢宝物）。
    if reset:
        troop_treasure = None
        troop_treasure_slot = None
    else:
        troop_treasure = existing.get("troop_treasure")
        troop_treasure_slot = existing.get("troop_treasure_slot")

    normalized = normalize_config(
        general,
        {
            **existing,
            "level": level,
            "advancement": advancement,
            "allocated_attributes": allocations,
            "collection_skin": collection_skin,
            "dynamic_skin": dynamic_skin,
            "troop_type": troop_type,
            "troops": troops,
            "troop_treasure": troop_treasure,
            "troop_treasure_slot": troop_treasure_slot,
        },
    )
    configs[uid] = normalized
    write_general_configs(configs, catalog.data_dir)

    # 重置时把皮肤切回原皮（没有原皮立绘文件则保持当前立绘不变）。
    if reset:
        new_catalog = _reset_portrait_to_original(catalog, uid)
    else:
        new_catalog = build_catalog(catalog.data_dir)
    updated = new_catalog.generals_by_uid.get(uid)
    if updated is None:
        raise ConfigError("保存后无法重新读取武将配置")
    if Path(catalog.data_dir).resolve() == DATA_DIR.resolve():
        global _CATALOG
        _CATALOG = new_catalog
    return new_catalog, updated


# ---------------------------------------------------------------------------
# 武将立绘（保存在 data/立绘/，文件名约定见 list_portraits）
# ---------------------------------------------------------------------------

PORTRAIT_DIRNAME = "立绘"
PORTRAIT_KIND_NAMES = ("原皮", "典藏", "皮肤")
PORTRAIT_MAX_BYTES = 6 * 1024 * 1024
PORTRAIT_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_PORTRAIT_MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}
_PORTRAIT_FILE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
)
# WebP 没有稳定的短前缀（RIFF....WEBP），单独判断。
_WEBP_SIGNATURE = (b"RIFF", b"WEBP")


def _portrait_dir(data_dir: str | Path | None = None) -> Path:
    folder = Path(data_dir or DATA_DIR) / PORTRAIT_DIRNAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _safe_filename_part(value: Any, label: str) -> str:
    text = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(value or "")).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        raise ConfigError(f"{label}不能为空")
    return text[:60]


def _general_portrait_stem(general_name: str, kind: str, skin_name: str) -> str:
    if kind == "原皮":
        return general_name
    if kind == "典藏":
        return f"{general_name}-典藏"
    return f"{general_name}-{skin_name}"


def _portrait_file_index(data_dir: str | Path | None = None) -> dict[str, str]:
    """扫描立绘目录一次：stem → 文件名排序后首个合法文件（v5.41）。

    供 build_catalog 推导默认展示立绘用——build_catalog 每次数据变更后
    都会重建，目录列表只取一次建集合，避免每名武将各 listdir 一遍。
    目录缺失 / 不可读时返回空映射（推导降级 None），不 mkdir、不抛异常；
    同 stem 多扩展名时取排序后首个，与 list_portraits 口径一致。
    """

    folder = Path(data_dir or DATA_DIR) / PORTRAIT_DIRNAME
    try:
        files = sorted(
            path
            for path in folder.iterdir()
            if path.is_file() and path.suffix.lower() in PORTRAIT_EXTS
        )
    except OSError:
        return {}
    index: dict[str, str] = {}
    for path in files:
        index.setdefault(path.stem, path.name)
    return index


def _preferred_portrait_item(
    portraits: list[dict],
    *,
    collection_on: bool = True,
    allow_original: bool = True,
) -> dict | None:
    """立绘清单里「典藏优先、否则原皮」的选择（v5.41 抽出两处共用）。

    - ``collection_on``：典藏是否参与选择（点亮典藏切立绘 / 推导默认展示
      时为本机 collection_skin）；
    - ``allow_original``：原皮是否兜底（set_skin_flag 里动态已点亮时为
      False——「典」不把立绘切回原皮）。

    set_skin_flag（点亮典藏联动切立绘）与 build_catalog（image 为空时推导
    默认展示）共用同一份规则，避免复制第二份查找逻辑。
    """

    collection_item = (
        next((item for item in portraits if item["kind"] == "典藏"), None)
        if collection_on
        else None
    )
    original_item = next(
        (item for item in portraits if item["kind"] == "原皮"), None
    )
    return collection_item or (original_item if allow_original else None)


def _derive_default_image(merged: dict, portrait_index: dict[str, str]) -> None:
    """合并视图 image 为空时按本机状态推导默认展示立绘（只读不落盘）。

    v5.41：image 归本地 general_data.json，更新包覆盖 config 不再影响
    展示；data 无值时按本机典藏标记（collection_skin）与立绘文件推导——
    典藏点亮且有典藏立绘 → 典藏 URL，否则有原皮立绘 → 原皮 URL，否则
    None（立绘目录缺失 / 不可读时同样降级，不抛异常）。直接改写传入的
    合并视图 dict，不产生任何文件写入。
    """

    if merged.get("image"):
        return
    name = str(merged.get("name") or "").strip()
    if not name:
        return
    portraits: list[dict] = []
    original = portrait_index.get(name)
    if original:
        portraits.append(
            {"kind": "原皮", "url": f"/api/portrait?file={original}"}
        )
    collection = portrait_index.get(f"{name}-典藏")
    if collection:
        portraits.append(
            {"kind": "典藏", "url": f"/api/portrait?file={collection}"}
        )
    target = _preferred_portrait_item(
        portraits,
        collection_on=coerce_bool(merged.get("collection_skin"), False),
        allow_original=True,
    )
    if target is not None:
        merged["image"] = target["url"]


def _detect_image_ext(data: bytes) -> str:
    for signature, ext in _PORTRAIT_FILE_SIGNATURES:
        if data.startswith(signature):
            return ext
    if len(data) >= 12 and data[:4] == _WEBP_SIGNATURE[0] and data[8:12] == _WEBP_SIGNATURE[1]:
        return ".webp"
    raise ConfigError("只支持 PNG / JPEG / WebP 图片")


def _set_general_image(
    catalog: WebCatalog, uid: str, image_url: str | None
) -> dict:
    """把立绘 URL 写入本地 general_data.json 的 image 字段并落盘。

    v4.65 迁移时原写 generals/test_generals 条目、后随 config/data 二次
    分离写 general_config.json；v5.41 起 image 归本地 data（随库 config
    的旧 image 键读侧忽略），写入走 normalize_config 显式保留 +
    write_general_configs 分流。传 None 时清空（展示退回推导默认）。"""

    if uid not in catalog.generals_by_uid:
        raise ConfigError(f"数据文件中不存在武将：{uid}")
    configs = load_general_configs(catalog.data_dir)
    entry = configs.get(uid)
    if not isinstance(entry, dict):
        raise ConfigError(f"武将配置中不存在：{uid}")
    entry["image"] = image_url
    write_general_configs(configs, catalog.data_dir)

    new_catalog = build_catalog(catalog.data_dir)
    updated = new_catalog.generals_by_uid.get(uid)
    if updated is None:
        raise ConfigError("保存后无法重新读取武将数据")
    if Path(catalog.data_dir).resolve() == DATA_DIR.resolve():
        global _CATALOG
        _CATALOG = new_catalog
    return updated


def list_portraits(
    uid: Any, *, catalog: WebCatalog | None = None
) -> dict:
    """列出武将在 data/立绘/ 下的立绘。

    文件名约定：``{武将名}.扩展名`` 为原皮，``{武将名}-典藏.扩展名`` 为典藏，
    其余 ``{武将名}-{皮肤名}.扩展名`` 为皮肤。
    """

    catalog = catalog or load_catalog()
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    general = catalog.generals_by_uid.get(uid)
    if general is None:
        raise ConfigError(f"未知武将：{uid}")
    general_name = str(general["name"])
    folder = _portrait_dir(catalog.data_dir)
    portraits = []
    kind_order = {"原皮": 0, "典藏": 1, "皮肤": 2}
    for path in sorted(folder.iterdir(), key=lambda item: item.name):
        if not path.is_file() or path.suffix.lower() not in PORTRAIT_EXTS:
            continue
        stem = path.stem
        if stem == general_name:
            kind, label = "原皮", general_name
        elif stem == f"{general_name}-典藏":
            kind, label = "典藏", "典藏"
        elif stem.startswith(f"{general_name}-"):
            kind = "皮肤"
            label = stem[len(general_name) + 1:] or "皮肤"
        else:
            continue
        portraits.append(
            {
                "file": path.name,
                "kind": kind,
                "label": label,
                "url": f"/api/portrait?file={path.name}",
            }
        )
    portraits.sort(key=lambda item: kind_order.get(item["kind"], 9))
    return {"ok": True, "general": general_name, "portraits": portraits}


def save_portrait(
    request: dict, *, catalog: WebCatalog | None = None
) -> dict:
    """导入一张武将立绘并按规则命名保存到 data/立绘/。"""

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    uid = request.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    general = catalog.generals_by_uid.get(uid)
    if general is None:
        raise ConfigError(f"未知武将：{uid}")
    general_name = str(general["name"])

    kind = str(request.get("kind") or "").strip()
    if kind not in PORTRAIT_KIND_NAMES:
        raise ConfigError("立绘类型必须是 原皮 / 典藏 / 皮肤")

    skin_name = ""
    if kind == "皮肤":
        skin_name = _safe_filename_part(
            request.get("skin_name"), "皮肤名称"
        )
        if skin_name == general_name or skin_name == "典藏":
            raise ConfigError("皮肤名称与保留名称冲突")

    data_base64 = request.get("data_base64")
    if not isinstance(data_base64, str) or not data_base64.strip():
        raise ConfigError("缺少图片数据")
    import base64

    try:
        data = base64.b64decode(data_base64, validate=True)
    except Exception as exc:  # noqa: BLE001 - 统一转成中文配置错误
        raise ConfigError("图片数据不是有效的 base64") from exc
    if not data:
        raise ConfigError("图片数据为空")
    if len(data) > PORTRAIT_MAX_BYTES:
        raise ConfigError("图片不能超过 6MB")
    ext = _detect_image_ext(data)

    stem = _general_portrait_stem(
        _safe_filename_part(general_name, "武将名"), kind, skin_name
    )
    folder = _portrait_dir(catalog.data_dir)
    target = folder / f"{stem}{ext}"
    target.write_bytes(data)

    updated_general = None
    if kind == "原皮":
        image_url = f"/api/portrait?file={target.name}"
        updated_general = _set_general_image(catalog, uid, image_url)

    listing = list_portraits(uid, catalog=catalog)
    listing["saved"] = target.name
    if updated_general is not None:
        listing["general"] = updated_general
    return listing


def delete_portrait(
    request: dict, *, catalog: WebCatalog | None = None
) -> dict:
    """移除武将在 data/立绘/ 下的一张立绘。

    删除原皮时若还有其它扩展名的原皮文件则改指过去，否则清空本地
    general_data.json 的 image 字段（v5.41 起归本地；清空后展示退回
    推导默认），避免页面引用失效图片。
    """

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    uid = request.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    general = catalog.generals_by_uid.get(uid)
    if general is None:
        raise ConfigError(f"未知武将：{uid}")
    general_name = str(general["name"])

    file_name = str(request.get("file") or "").strip()
    if not file_name or file_name != Path(file_name).name:
        raise ConfigError("非法的立绘文件名")
    if Path(file_name).suffix.lower() not in PORTRAIT_EXTS:
        raise ConfigError("只支持移除 PNG / JPEG / WebP 立绘")
    folder = _portrait_dir(catalog.data_dir)
    target = folder / file_name
    if not target.is_file():
        raise ConfigError("立绘不存在")

    stem = target.stem
    if stem != general_name and not stem.startswith(f"{general_name}-"):
        raise ConfigError("立绘不属于该武将，不能移除")

    target.unlink()

    updated_general = None
    if stem == general_name:
        replacement = next(
            (
                path
                for path in sorted(folder.iterdir(), key=lambda item: item.name)
                if path.is_file()
                and path.suffix.lower() in PORTRAIT_EXTS
                and path.stem == general_name
            ),
            None,
        )
        image_url = (
            f"/api/portrait?file={replacement.name}" if replacement else None
        )
        updated_general = _set_general_image(catalog, uid, image_url)

    listing = list_portraits(uid, catalog=catalog)
    listing["deleted"] = file_name
    if updated_general is not None:
        listing["general"] = updated_general
    return listing


def _reset_portrait_to_original(catalog: WebCatalog, uid: str) -> WebCatalog:
    """把武将立绘切回原皮；没有原皮文件时保持不变。返回重建后的目录。"""

    original = next(
        (
            item
            for item in list_portraits(uid, catalog=catalog)["portraits"]
            if item["kind"] == "原皮"
        ),
        None,
    )
    if original is None:
        return build_catalog(catalog.data_dir)
    current = catalog.generals_by_uid.get(uid) or {}
    if current.get("image") == original["url"]:
        return build_catalog(catalog.data_dir)
    _set_general_image(catalog, uid, original["url"])
    return build_catalog(catalog.data_dir)


def select_portrait(
    request: dict, *, catalog: WebCatalog | None = None
) -> dict:
    """切换武将当前展示立绘（立绘管理页「切换」按钮）。

    - 切换为典藏：自动点亮典藏参数（collection_skin=true）；
    - 切换为原皮：典藏/动态任一已点亮时拒绝（回原皮唯一入口是详情页
      「重置」）；两者都未点亮时仅切换立绘，参数保持 false；
    - 切换为其他皮肤：不改变典藏/动态参数。
    """

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    uid = request.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    general = catalog.generals_by_uid.get(uid)
    if general is None:
        raise ConfigError(f"未知武将：{uid}")
    general_name = str(general["name"])

    file_name = str(request.get("file") or "").strip()
    if not file_name or file_name != Path(file_name).name:
        raise ConfigError("非法的立绘文件名")
    if Path(file_name).suffix.lower() not in PORTRAIT_EXTS:
        raise ConfigError("只支持切换 PNG / JPEG / WebP 立绘")
    folder = _portrait_dir(catalog.data_dir)
    target = folder / file_name
    if not target.is_file():
        raise ConfigError("立绘不存在")

    stem = target.stem
    if stem != general_name and not stem.startswith(f"{general_name}-"):
        raise ConfigError("立绘不属于该武将，不能切换")
    if stem == general_name:
        kind = "原皮"
    elif stem == f"{general_name}-典藏":
        kind = "典藏"
    else:
        kind = "皮肤"

    configs = load_general_configs(catalog.data_dir)
    existing = configs.get(uid) or {}
    collection = coerce_bool(existing.get("collection_skin"), False)
    dynamic = coerce_bool(existing.get("dynamic_skin"), False)
    if kind == "原皮" and (collection or dynamic):
        raise ConfigError(
            "典藏/动态皮肤已激活，不能切换回原皮；请先在武将详情页重置"
        )

    if kind == "典藏" and not collection:
        normalized = normalize_config(
            general, {**existing, "collection_skin": True}
        )
        configs[uid] = normalized
        write_general_configs(configs, catalog.data_dir)

    updated = _set_general_image(
        catalog, uid, f"/api/portrait?file={target.name}"
    )
    new_catalog = build_catalog(catalog.data_dir)
    if new_catalog.generals_by_uid.get(uid) is not None:
        updated = new_catalog.generals_by_uid.get(uid)
    listing = list_portraits(uid, catalog=new_catalog)
    listing["general"] = updated
    listing["selected"] = target.name
    listing["kind"] = kind
    return listing


def set_skin_flag(
    request: dict, *, catalog: WebCatalog | None = None
) -> dict:
    """激活典藏/动态皮肤参数（详情页「典」/「动」按钮，单向不可取消）。

    - collection：置 collection_skin=true，并优先把立绘切为典藏；
      没有典藏立绘且动态未点亮时切为原皮；否则保持当前立绘。
    - dynamic：置 dynamic_skin=true，不改变立绘。
    """

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    uid = request.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    general = catalog.generals_by_uid.get(uid)
    if general is None:
        raise ConfigError(f"未知武将：{uid}")

    flag = str(request.get("flag") or "").strip().lower()
    if flag not in ("collection", "dynamic"):
        raise ConfigError("flag 必须是 collection（典藏）或 dynamic（动态）")

    configs = load_general_configs(catalog.data_dir)
    existing = configs.get(uid) or {}
    collection = coerce_bool(existing.get("collection_skin"), False)
    dynamic = coerce_bool(existing.get("dynamic_skin"), False)
    if (flag == "collection" and collection) or (
        flag == "dynamic" and dynamic
    ):
        # 单向开关：已点亮时保持原状（按钮置灰后正常不会走到这里）。
        listing = list_portraits(uid, catalog=catalog)
        listing["general"] = general
        listing["changed"] = False
        return listing

    if flag == "collection":
        collection = True
    else:
        dynamic = True
    normalized = normalize_config(
        general,
        {
            **existing,
            "collection_skin": collection,
            "dynamic_skin": dynamic,
        },
    )
    configs[uid] = normalized
    write_general_configs(configs, catalog.data_dir)

    updated = None
    if flag == "collection":
        portraits = list_portraits(uid, catalog=catalog)["portraits"]
        # v5.41：「典藏优先、否则原皮」选择抽到 _preferred_portrait_item，
        # 与 build_catalog 的默认展示推导共用同一份规则。
        target = _preferred_portrait_item(
            portraits, collection_on=True, allow_original=not dynamic
        )
        if target is not None:
            updated = _set_general_image(catalog, uid, target["url"])
    if updated is None:
        new_catalog = build_catalog(catalog.data_dir)
        updated = new_catalog.generals_by_uid.get(uid)
    if updated is None:
        raise ConfigError("保存后无法重新读取武将数据")
    listing = list_portraits(uid, catalog=build_catalog(catalog.data_dir))
    listing["general"] = updated
    listing["changed"] = True
    return listing


def set_inherent_skill_choice(
    request: dict, *, catalog: WebCatalog | None = None
) -> dict:
    """切换武将的自带战法（v4.74，自带战法多选一；详情页「换」按钮）。

    ``{uid, inherent_skill_uid}``——必须是该武将 inherent_skill_options 里的
    候选；写入本地 general_data.json 的 inherent_skill_choice（v4.98 分离，
    对战状态只在本地；持久化，之后所有对局都用新的自带战法）。
    """

    from .general_progression import INHERENT_SKILL_CHOICE_KEY

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    uid = request.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    general = catalog.generals_by_uid.get(uid)
    if general is None:
        raise ConfigError(f"未知武将：{uid}")

    options = [
        str(item) for item in (general.get("inherent_skill_options") or [])
    ]
    if not options:
        raise ConfigError(f"{general.get('name')} 没有可选的自带战法")
    choice_uid = request.get("inherent_skill_uid")
    if not isinstance(choice_uid, str) or not choice_uid.strip():
        raise ConfigError("缺少 inherent_skill_uid")
    skill = catalog.skills_by_uid.get(choice_uid.strip())
    if skill is None:
        raise ConfigError(f"未知战法：{choice_uid}")
    choice_id = str(skill["id"])
    if choice_id not in options:
        raise ConfigError(
            f"{general.get('name')} 不能自带【{skill.get('name')}】"
            f"（候选：{'、'.join(options)}）"
        )

    configs = load_general_configs(catalog.data_dir)
    existing = configs.get(uid) or {}
    normalized = normalize_config(
        general,
        {**existing, INHERENT_SKILL_CHOICE_KEY: choice_id},
    )
    configs[uid] = normalized
    write_general_configs(configs, catalog.data_dir)

    new_catalog = build_catalog(catalog.data_dir)
    updated = new_catalog.generals_by_uid.get(uid)
    if updated is None:
        raise ConfigError("保存后无法重新读取武将数据")
    return {
        "ok": True,
        "changed": True,
        "general": updated,
        "inherent_skill_id": updated.get("inherent_skill_id"),
        "inherent_skill_name": updated.get("inherent_skill_name"),
    }


def set_troop_treasure(
    request: dict, *, catalog: WebCatalog | None = None
) -> tuple[WebCatalog, dict]:
    """装备 / 替换 / 卸下兵种宝物（武将库「兵种宝物」弹窗，v4.54）。

    - 装备：``{uid, troop_type, slot}``——对应兵种适性提升一级
      （C→B→A→S，上限 S）。校验：兵种限骑/盾/弓/枪、该兵种适性存在且
      非 S、未持有其它宝物；槽位被占时原持有者自动卸下。
    - 卸下：``{uid}``（不带 troop_type）。

    返回 ``(new_catalog, payload)``；payload 带 ``generals``（全部受影响
    武将：新持有者 + 被替换者，供前端就地刷新）。
    """

    catalog = catalog or load_catalog()
    if not isinstance(request, dict):
        raise ConfigError("请求体必须是 JSON 对象")
    uid = request.get("uid")
    if not isinstance(uid, str) or not uid.strip():
        raise ConfigError("缺少武将 uid")
    uid = uid.strip()
    general = catalog.generals_by_uid.get(uid)
    if general is None:
        raise ConfigError(f"未知武将：{uid}")

    configs = load_general_configs(catalog.data_dir)
    existing = configs.get(uid) or {}

    troop_raw = request.get("troop_type")
    if troop_raw is None or (
        isinstance(troop_raw, str) and not troop_raw.strip()
    ):
        # 卸下：清该武将的宝物字段（本来就没有则原样返回）。
        if not existing.get("troop_treasure"):
            return catalog, {
                "ok": True,
                "changed": False,
                "troop": None,
                "slot": None,
                "generals": [general],
            }
        configs[uid] = normalize_config(
            general,
            {
                **existing,
                "troop_treasure": None,
                "troop_treasure_slot": None,
            },
        )
        write_general_configs(configs, catalog.data_dir)
        new_catalog = build_catalog(catalog.data_dir)
        updated = new_catalog.generals_by_uid.get(uid)
        if updated is None:
            raise ConfigError("保存后无法重新读取武将数据")
        return new_catalog, {
            "ok": True,
            "changed": True,
            "troop": None,
            "slot": None,
            "generals": [updated],
        }

    troop = str(troop_raw).strip().upper()
    if troop not in TREASURE_TROOP_TYPES:
        raise ConfigError("兵种宝物仅支持骑、盾、弓、枪")
    slot_raw = request.get("slot")
    if isinstance(slot_raw, bool) or not isinstance(slot_raw, (int, str)):
        raise ConfigError("slot 必须是 0 或 1")
    try:
        slot = int(slot_raw)
    except (TypeError, ValueError) as exc:
        raise ConfigError("slot 必须是 0 或 1") from exc
    if slot not in (0, 1):
        raise ConfigError("slot 必须是 0 或 1")

    if existing.get("troop_treasure"):
        raise ConfigError("该武将已装备兵种宝物")
    # 判断与提升都以基础适性为准（装备入口已保证未持有宝物，二者相等）。
    base_aptitudes = general.get("base_aptitudes") or {}
    grade = base_aptitudes.get(troop)
    label = TROOP_LABELS.get(troop, troop)
    if not grade:
        raise ConfigError(f"该武将没有{label}适性，无法提升")
    if grade == "S":
        raise ConfigError(f"该武将{label}适性为S，无法提升")

    # 槽位被占：原持有者自动卸下（只认在库武将的条目）。
    victim_uid = next(
        (
            key
            for key, entry in configs.items()
            if isinstance(entry, dict)
            and entry.get("troop_treasure") == troop
            and entry.get("troop_treasure_slot") == slot
            and key != uid
            and key in catalog.generals_by_uid
        ),
        None,
    )
    if victim_uid is not None:
        victim = catalog.generals_by_uid[victim_uid]
        configs[victim_uid] = normalize_config(
            victim,
            {
                **(configs.get(victim_uid) or {}),
                "troop_treasure": None,
                "troop_treasure_slot": None,
            },
        )

    promoted = APTITUDE_PROMOTION[grade]
    configs[uid] = normalize_config(
        general,
        {
            **existing,
            "troop_treasure": troop,
            "troop_treasure_slot": slot,
        },
    )
    write_general_configs(configs, catalog.data_dir)

    new_catalog = build_catalog(catalog.data_dir)
    affected = [new_catalog.generals_by_uid.get(uid)]
    if victim_uid is not None:
        affected.append(new_catalog.generals_by_uid.get(victim_uid))
    affected = [item for item in affected if item is not None]
    if not affected:
        raise ConfigError("保存后无法重新读取武将数据")
    if Path(catalog.data_dir).resolve() == DATA_DIR.resolve():
        global _CATALOG
        _CATALOG = new_catalog
    return new_catalog, {
        "ok": True,
        "changed": True,
        "troop": troop,
        "slot": slot,
        "from": grade,
        "to": promoted,
        "generals": affected,
    }


def load_portrait_file(
    file_name: Any, *, data_dir: str | Path | None = None
) -> tuple[bytes, str]:
    """读取 data/立绘/ 下的单个立绘文件，返回 (字节, Content-Type)。"""

    name = str(file_name or "").strip()
    if not name or name != Path(name).name:
        raise ConfigError("非法的立绘文件名")
    path = _portrait_dir(data_dir) / name
    if not path.is_file():
        raise ConfigError("立绘不存在")
    content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    return path.read_bytes(), content_type

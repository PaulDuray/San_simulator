# -*- coding:utf-8 -*-
"""装备系统纯函数：目录 / 特技加载、锻造、属性与特技汇总（仅标准库）。

v5.33 顶栏「库藏」（装备库 / 装备铸造）的数据源头。本模块只读随库数据
equipment_catalog.json / equipment_skills.json / equipment_skill_defs.json，
不读写用户本地装备库 equipment_data.json（那是 equipment_data 的职责）；
除 load_* 之外全部为纯函数，随机源通过 rng 注入（None 时用 random.Random()）。

generate_item / forge 内部随机调用顺序（便于测试用脚本化随机源复现）：
1. 名字：rng.choice(名字池)；
2. 属性：总和 rng.uniform(min_total, max_total) → 种类数（rng.random() 按权重）
   → rng.sample(属性池, k) → k-1 个断棒切点 rng.uniform(0, 1 - k*min_share)；
3. 特技个数（仅上品 / 珍品，rng.random() 按权重）→ 逐条：
   专属 / 通用分支 rng.random() < exclusive_weight，分支内 rng.choice(未抽中的)；
4. 珍品重锻：属性档位 rng.random() 按权重 → 幅度 rng.uniform(lo, hi)，
   随后每个现有特技独立 rng.random() 判定去留 / 换同评级 / 换更高评级。
"""

from __future__ import annotations

import json
import random
from datetime import datetime
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CATALOG_FILENAME = "equipment_catalog.json"
SKILLS_FILENAME = "equipment_skills.json"
SKILL_DEFS_FILENAME = "equipment_skill_defs.json"

SCHEMA_VERSION = 1
TYPE_IDS = ("weapon", "armor", "mount", "treasure")
# v5.39（P1 武器种类）：武器名归类表的固定五类 id 与顺序（与
# equipment_catalog.json 顶层 weapon_kinds 的 id 集合一致）。
WEAPON_KIND_IDS = ("sword", "blade", "pole", "bow", "other")
QUALITY_IDS = ("common", "refined", "superior", "legendary")
QUALITY_RANK = {"common": 0, "refined": 1, "superior": 2, "legendary": 3}
ATTRIBUTE_ORDER = ("attack", "defense", "intelligence", "speed", "politics", "charisma")
TIER_ORDER = ("T0", "T1", "T2", "T3")  # 高 → 低
CATEGORY_IDS = frozenset({"equipment_exclusive", "general_exclusive", "generic"})
EXCLUSIVE_CATEGORIES = frozenset({"equipment_exclusive", "general_exclusive"})
FORGE_KINDS = frozenset({"first", "fail", "regen", "legendary_reroll"})

# 与 equipment_catalog.json 的 forge.fail_base / fail_cap、qualities[].base_prob 保持一致；
# quality_distribution / failure_chance 签名不带 catalog，故以模块常量为准。
FORGE_FAIL_BASE = 0.01
FORGE_FAIL_CAP = 0.5
QUALITY_BASE_PROBS = {"common": 0.64, "refined": 0.25, "superior": 0.1, "legendary": 0.01}
MIN_SHARE = 0.1
DECIMALS = 2


class EquipmentError(ValueError):
    """装备目录、请求参数或库状态不合法。"""


# ---------------------------------------------------------------------------
# 随库数据加载
# ---------------------------------------------------------------------------


def _data_path(filename: str, data_dir: Any = None) -> Path:
    base = Path(data_dir) if data_dir is not None else DATA_DIR
    return base / filename


def _read_json(filename: str, data_dir: Any = None) -> Any:
    with _data_path(filename, data_dir).open(encoding="utf-8") as fh:
        return json.load(fh)


def load_catalog(data_dir: Any = None) -> dict[str, Any]:
    """读取装备目录（4.2）。"""
    catalog = _read_json(CATALOG_FILENAME, data_dir)
    if not isinstance(catalog, dict):
        raise EquipmentError("装备目录格式不正确")
    return catalog


def weapon_kind_of(catalog: dict[str, Any], item_name: Any) -> str | None:
    """武器名字 → 武器种类 id（v5.39 P1「武器种类」）。

    装备没有固定条目表（武器由铸造生成、条目只带名字），种类只能按
    catalog 顶层 ``weapon_kinds``（``{id, label, names}`` 数组）的名字
    归类表查；名字不在归类表（含非字符串 / 空名 / 表缺失 / 条目非法）
    时返回 ``None``，由调用方决定降级方式（web_data 不写 weapon_kind
    键、分支条件按未装备处理）。
    """

    if not isinstance(item_name, str) or not item_name:
        return None
    for entry in catalog.get("weapon_kinds") or []:
        if not isinstance(entry, dict) or entry.get("id") not in WEAPON_KIND_IDS:
            continue
        names = entry.get("names")
        if isinstance(names, list) and item_name in [
            name for name in names if isinstance(name, str)
        ]:
            return str(entry["id"])
    return None


def load_skills(data_dir: Any = None) -> dict[str, dict[str, Any]]:
    """读取装备特技元数据，返回 id → 条目（4.3）。"""
    entries = _read_json(SKILLS_FILENAME, data_dir)
    if not isinstance(entries, list):
        return {}
    return {
        entry["id"]: entry
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }


def _skill_def_filenames(data_dir: Any = None) -> list[str]:
    """特技定义文件清单：主文件 + 同目录 batch 文件（按文件名排序）。

    v5.34 分批加载（60 条特技分 batch2–batch5 由各包并行落盘）；目录
    不存在 / 无 batch 文件时只返回主文件。
    """

    base = Path(data_dir) if data_dir is not None else DATA_DIR
    filenames = [SKILL_DEFS_FILENAME]
    batch_paths = sorted(base.glob("equipment_skill_defs_batch*.json"))
    filenames.extend(path.name for path in batch_paths)
    return filenames


def load_skill_defs(data_dir: Any = None) -> dict[str, dict[str, Any]]:
    """读取特技引擎定义（4.4）；文件全缺返回 {}，不报错。

    v5.34 分批加载：``equipment_skill_defs.json``（首批）+ 同目录所有
    ``equipment_skill_defs_batch*.json``（按文件名排序）合并为 id → 定义；
    同一 id 出现在两个文件 → EquipmentError（报出两个文件名）；单个
    batch 文件不是 dict → EquipmentError（主文件不是 dict 沿用旧口径
    静默返回 {}）。
    """

    merged: dict[str, dict[str, Any]] = {}
    sources: dict[str, str] = {}
    for filename in _skill_def_filenames(data_dir):
        try:
            raw = _read_json(filename, data_dir)
        except FileNotFoundError:
            continue
        if not isinstance(raw, dict):
            if filename == SKILL_DEFS_FILENAME:
                return {}
            raise EquipmentError(f"装备特技定义文件格式不正确：{filename}")
        for skill_id, definition in raw.items():
            previous = sources.get(skill_id)
            if previous is not None:
                raise EquipmentError(
                    f"装备特技定义重复：{skill_id}（{previous} 与 {filename}）"
                )
            sources[skill_id] = filename
            merged[skill_id] = definition
    return merged


# ---------------------------------------------------------------------------
# 库状态（4.5 的形状；读写归 B 的 equipment_data）
# ---------------------------------------------------------------------------


def empty_state() -> dict[str, Any]:
    """空装备库：seq 0、无装备、四个锻造位为空。"""
    return {
        "schema_version": SCHEMA_VERSION,
        "seq": 0,
        "items": {},
        "forge_slots": {type_id: None for type_id in TYPE_IDS},
        "last_forge": None,
    }


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _normalize_item(key: Any, raw: Any, decimals: int = DECIMALS) -> dict[str, Any] | None:
    """单件装备归一化：丢弃未知字段；类型 / 品质非法的条目整条丢弃。"""
    if not isinstance(raw, dict):
        return None
    type_id = raw.get("type")
    quality = raw.get("quality")
    if type_id not in TYPE_IDS or quality not in QUALITY_RANK:
        return None
    item_id = raw.get("id")
    if not isinstance(item_id, str) or not item_id:
        item_id = key if isinstance(key, str) else ""
    if not item_id:
        return None
    name = raw.get("name")
    attributes_raw = raw.get("attributes")
    attributes: dict[str, float] = {}
    if isinstance(attributes_raw, dict):
        for attr_key in ATTRIBUTE_ORDER:
            value = attributes_raw.get(attr_key)
            if _is_number(value):
                attributes[attr_key] = round(float(value), decimals)
    skills_raw = raw.get("skills")
    skills = [s for s in skills_raw if isinstance(s, str)] if isinstance(skills_raw, list) else []
    forge_count = raw.get("forge_count")
    if not isinstance(forge_count, int) or isinstance(forge_count, bool) or forge_count < 0:
        forge_count = 0
    holder = raw.get("holder")
    if not isinstance(holder, str) or not holder:
        holder = None
    created_at = raw.get("created_at")
    if not isinstance(created_at, str):
        created_at = None
    return {
        "id": item_id,
        "name": name if isinstance(name, str) else "",
        "type": type_id,
        "quality": quality,
        "attributes": attributes,
        "skills": skills,
        "forge_count": forge_count,
        "holder": holder,
        "created_at": created_at,
    }


def _normalize_last_forge(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, dict):
        return None
    type_id = raw.get("type")
    kind = raw.get("kind")
    summary = raw.get("summary")
    at = raw.get("at")
    if type_id not in TYPE_IDS or kind not in FORGE_KINDS:
        return None
    if not isinstance(summary, str) or not isinstance(at, str):
        return None
    return {"type": type_id, "kind": kind, "summary": summary, "at": at}


def normalize_state(raw: Any) -> dict[str, Any]:
    """装备库归一化：丢弃脏条目，悬空的 forge_slots / holder 引用置空。"""
    state = empty_state()
    if not isinstance(raw, dict):
        return state
    seq = raw.get("seq")
    if isinstance(seq, int) and not isinstance(seq, bool) and seq >= 0:
        state["seq"] = seq
    items_raw = raw.get("items")
    if isinstance(items_raw, dict):
        for key, value in items_raw.items():
            item = _normalize_item(key, value)
            if item is not None:
                state["items"][item["id"]] = item
    # 防止 seq 落后于已有装备序号导致首次锻造时 id 冲突。
    for item_id in state["items"]:
        if item_id.startswith("e") and item_id[1:].isdigit():
            state["seq"] = max(state["seq"], int(item_id[1:]))
    # holder 是武将 uid，normalize_state 拿不到武将名册，只把非字符串置空（上方已做）；
    # 悬空的 holder（武将已被删除）由 equipment_data.holders_map 展示层兜底。
    slots_raw = raw.get("forge_slots")
    if isinstance(slots_raw, dict):
        for type_id in TYPE_IDS:
            ref = slots_raw.get(type_id)
            if isinstance(ref, str) and ref in state["items"]:
                state["forge_slots"][type_id] = ref
    state["last_forge"] = _normalize_last_forge(raw.get("last_forge"))
    return state


# ---------------------------------------------------------------------------
# 概率与生成
# ---------------------------------------------------------------------------


def failure_chance(forge_count: int) -> float:
    """本次锻造失败概率：0 次必成；此后 base × 2^(n-1)，封顶 cap。"""
    if forge_count <= 0:
        return 0.0
    return min(FORGE_FAIL_CAP, FORGE_FAIL_BASE * (2 ** (forge_count - 1)))


def quality_distribution(quality: str) -> dict[str, float]:
    """品质出货分布：基础概率在 rank ≥ 当前品质内等比放大，归一化到 1。"""
    if quality not in QUALITY_RANK:
        raise EquipmentError("装备品质无效")
    rank = QUALITY_RANK[quality]
    kept = {q: p for q, p in QUALITY_BASE_PROBS.items() if QUALITY_RANK[q] >= rank}
    total = sum(kept.values())
    return {q: (kept[q] / total if q in kept else 0.0) for q in QUALITY_IDS}


def _weighted_index(weights: list[float], rng: random.Random) -> int:
    """按相对权重抽下标；权重全为 0 时返回 0。"""
    total = sum(weights)
    if total <= 0:
        return 0
    x = rng.random() * total
    acc = 0.0
    for index, weight in enumerate(weights):
        acc += weight
        if x < acc:
            return index
    return len(weights) - 1


def _type_info(catalog: dict[str, Any], type_id: str) -> dict[str, Any]:
    for info in catalog.get("types") or []:
        if isinstance(info, dict) and info.get("id") == type_id:
            return info
    raise EquipmentError("装备类型无效")


def _quality_info(catalog: dict[str, Any], quality: str) -> dict[str, Any]:
    for info in catalog.get("qualities") or []:
        if isinstance(info, dict) and info.get("id") == quality:
            return info
    raise EquipmentError("装备品质无效")


def _quality_label(catalog: dict[str, Any], quality: str) -> str:
    return str(_quality_info(catalog, quality).get("label") or quality)


def _type_label(catalog: dict[str, Any], type_id: str) -> str:
    return str(_type_info(catalog, type_id).get("label") or type_id)


def _pick_name(catalog: dict[str, Any], type_id: str, quality: str, rng: random.Random) -> str:
    """具名装备等概率抽；名单为空时用「<品质><类型>」兜底。"""
    names = catalog.get("names") or {}
    pool = names.get(type_id) or {}
    candidates = pool.get(quality) or []
    if candidates:
        return str(rng.choice(list(candidates)))
    return f"{_quality_label(catalog, quality)}{_type_label(catalog, type_id)}"


def _roll_attributes(
    type_info: dict[str, Any],
    quality_info: dict[str, Any],
    rng: random.Random,
    *,
    kind_weights: list[float],
    min_share: float,
    decimals: int,
) -> dict[str, float]:
    """属性生成：总和均匀 → 种类数按权重 → 池内无放回抽 → 保底 + 断棒法分配。"""
    pool = [key for key in type_info.get("attribute_pool") or [] if key in ATTRIBUTE_ORDER]
    if not pool:
        return {}
    total = round(
        rng.uniform(float(quality_info["min_total"]), float(quality_info["max_total"])), decimals
    )
    weights = [float(w) for w in (kind_weights or [])[: len(pool)]]
    count = _weighted_index(weights, rng) + 1  # 下标 i 对应 i+1 种属性
    keys = sorted(rng.sample(pool, count), key=ATTRIBUTE_ORDER.index)
    # 断棒法：每项保底 min_share，剩余 1 - k*min_share 用 k-1 个均匀切点分段
    # （契约的「剩余 90%」是 k=1 时的特例；k 项都保底后剩余应随 k 收缩，总和才守恒）。
    rest = 1.0 - min_share * count
    if count == 1:
        fracs = [rest]
    else:
        cuts = sorted(rng.uniform(0.0, rest) for _ in range(count - 1))
        edges = [0.0, *cuts, rest]
        fracs = [edges[i + 1] - edges[i] for i in range(count)]
    values = {key: round(total * (min_share + fracs[i]), decimals) for i, key in enumerate(keys)}
    # 四舍五入误差记在最大项，保证总和守恒。
    diff = round(total - sum(values.values()), decimals)
    max_key = max(keys, key=lambda key: values[key])
    values[max_key] = round(values[max_key] + diff, decimals)
    return {key: values[key] for key in keys}


def _skill_pool(
    skills: dict[str, dict[str, Any]], type_id: str, item_name: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """特技池（4.7）：该装备绑定的专属（含武将专属）∪ 同部位通用。"""
    exclusive: list[dict[str, Any]] = []
    generic: list[dict[str, Any]] = []
    for entry in skills.values():
        if not isinstance(entry, dict) or entry.get("slot") != type_id:
            continue
        if entry.get("category") == "generic":
            generic.append(entry)
        elif entry.get("category") in EXCLUSIVE_CATEGORIES and entry.get("equipment") == item_name:
            exclusive.append(entry)
    return exclusive, generic


def _draw_skill_id(
    exclusive_pool: list[dict[str, Any]],
    generic_pool: list[dict[str, Any]],
    taken: set[str],
    rng: random.Random,
    exclusive_weight: float,
) -> str | None:
    """按 exclusive_weight 决定走专属还是通用（该分支为空则走另一支），等概率抽未重复的。"""
    exclusive_free = [entry for entry in exclusive_pool if entry["id"] not in taken]
    generic_free = [entry for entry in generic_pool if entry["id"] not in taken]
    if not exclusive_free and not generic_free:
        return None
    if rng.random() < exclusive_weight and exclusive_free:
        return str(rng.choice(exclusive_free)["id"])
    if generic_free:
        return str(rng.choice(generic_free)["id"])
    return str(rng.choice(exclusive_free)["id"])


def _roll_skills(
    item_name: str,
    type_id: str,
    quality: str,
    rng: random.Random,
    *,
    catalog: dict[str, Any],
    skills: dict[str, dict[str, Any]],
) -> list[str]:
    """特技生成（仅上品 / 珍品）：个数按 skill_count_weights，逐条从池里抽（不重复）。"""
    if quality not in ("superior", "legendary"):
        return []
    forge_cfg = catalog.get("forge") or {}
    weights_map = forge_cfg.get("skill_count_weights") or {}
    weights = [float(w) for w in weights_map.get(quality) or []]
    count = _weighted_index(weights, rng)
    exclusive_pool, generic_pool = _skill_pool(skills, type_id, item_name)
    exclusive_weight = float(forge_cfg.get("exclusive_weight", 0.25))
    chosen: list[str] = []
    for _ in range(count):
        skill_id = _draw_skill_id(
            exclusive_pool, generic_pool, set(chosen), rng, exclusive_weight
        )
        if skill_id is not None:
            chosen.append(skill_id)
    return chosen


def _now_text(now: Any) -> str:
    if isinstance(now, str) and now:
        return now
    return datetime.now().isoformat(timespec="seconds")


def _build_item(
    type_id: str,
    quality: str,
    item_id: str,
    rng: random.Random,
    *,
    catalog: dict[str, Any],
    skills: dict[str, dict[str, Any]],
    now: Any = None,
) -> dict[str, Any]:
    type_info = _type_info(catalog, type_id)
    quality_info = _quality_info(catalog, quality)
    forge_cfg = catalog.get("forge") or {}
    kind_weights = (forge_cfg.get("kind_weights") or {}).get(type_id) or []
    name = _pick_name(catalog, type_id, quality, rng)
    attributes = _roll_attributes(
        type_info,
        quality_info,
        rng,
        kind_weights=kind_weights,
        min_share=float(forge_cfg.get("min_share", MIN_SHARE)),
        decimals=int(forge_cfg.get("decimals", DECIMALS)),
    )
    skill_ids = _roll_skills(name, type_id, quality, rng, catalog=catalog, skills=skills)
    return {
        "id": item_id,
        "name": name,
        "type": type_id,
        "quality": quality,
        "attributes": attributes,
        "skills": skill_ids,
        "forge_count": 0,
        "holder": None,
        "created_at": _now_text(now),
    }


def generate_item(
    type: str,
    quality: str,
    seq: int,
    rng: Any = None,
    *,
    catalog: dict[str, Any],
    skills: dict[str, dict[str, Any]],
    now: Any = None,
) -> dict[str, Any]:
    """生成一件新装备（4.5 的 item 形状），id = "e" + 6 位序号。"""
    if rng is None:
        rng = random.Random()
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise EquipmentError("装备序号必须是负数以外的整数")
    return _build_item(
        type, quality, f"e{seq:06d}", rng, catalog=catalog, skills=skills, now=now
    )


# ---------------------------------------------------------------------------
# 属性 / 特技汇总
# ---------------------------------------------------------------------------


def items_attribute_bonuses(
    items: Any, skills: dict[str, dict[str, Any]] | None = None
) -> dict[str, float]:
    """六维合计：各件装备 attributes + 已实装静态属性特技的 bonus（无 → 六个 0.0）。

    v5.35（显示契约）：静态属性特技的加成按「``implemented`` 且 ``effect``
    带 ``bonus`` 就计入」判定，不再看 ``effect.kind``——第二波元数据翻转
    只把这批特技的 ``kind`` 改成 ``"skill"``、``bonus`` 原样保留，本函数
    输出在翻转前后保持一致（详情页金色加成不变）。
    """
    if skills is None:
        skills = load_skills()
    bonuses = {key: 0.0 for key in ATTRIBUTE_ORDER}
    for item in items:
        if not isinstance(item, dict):
            continue
        attributes = item.get("attributes")
        if isinstance(attributes, dict):
            for key, value in attributes.items():
                if key in bonuses and _is_number(value):
                    bonuses[key] += float(value)
        for skill_id in item.get("skills") or []:
            entry = skills.get(skill_id) if isinstance(skills, dict) else None
            if not isinstance(entry, dict) or not entry.get("implemented"):
                continue
            effect = entry.get("effect")
            if not isinstance(effect, dict):
                continue
            bonus = effect.get("bonus")
            if isinstance(bonus, dict):
                for key, value in bonus.items():
                    if key in bonuses and _is_number(value):
                        bonuses[key] += float(value)
    return {key: round(value, DECIMALS) for key, value in bonuses.items()}


def item_skill_ids(
    item: dict[str, Any],
    holder_name: str | None = None,
    skills: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """可进引擎的特技 id：kind=skill 且已实装；武将专属需 holder_name ∈ generals。"""
    if skills is None:
        skills = load_skills()
    result: list[str] = []
    for skill_id in item.get("skills") or []:
        entry = skills.get(skill_id) if isinstance(skills, dict) else None
        if not isinstance(entry, dict) or not entry.get("implemented"):
            continue
        effect = entry.get("effect")
        if not isinstance(effect, dict) or effect.get("kind") != "skill":
            continue
        generals = entry.get("generals") or []
        if generals and (holder_name is None or holder_name not in generals):
            continue
        result.append(skill_id)
    return result


# ---------------------------------------------------------------------------
# 锻造
# ---------------------------------------------------------------------------


def _draw_quality(probs: dict[str, float], rng: random.Random) -> str:
    x = rng.random()
    acc = 0.0
    for quality in QUALITY_IDS:
        acc += float(probs.get(quality, 0.0))
        if x < acc:
            return quality
    return max(QUALITY_IDS, key=lambda q: float(probs.get(q, 0.0)))


def _percent_text(value: float) -> str:
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return text if text else "0"


def _legendary_attributes(
    catalog: dict[str, Any],
    item: dict[str, Any],
    rng: random.Random,
    *,
    forge_cfg: dict[str, Any],
    decimals: int,
) -> str:
    """珍品重锻属性：按 20/30/50 抽提升 / 持平 / 下降，同比例缩放并钳到 [10, 20]。"""
    change_cfg = forge_cfg.get("legendary_change") or {}
    branch = ("up", "flat", "down")[
        _weighted_index([float(w) for w in change_cfg.get("weights") or [20, 30, 50]], rng)
    ]
    bounds = change_cfg.get(branch) or [0.0, 0.0]
    pct = rng.uniform(float(bounds[0]), float(bounds[1]))
    old_attributes = {
        key: float(value)
        for key, value in (item.get("attributes") or {}).items()
        if key in ATTRIBUTE_ORDER and _is_number(value)
    }
    old_total = round(sum(old_attributes.values()), decimals)
    quality_info = _quality_info(catalog, "legendary")
    new_total = float(quality_info["min_total"])
    if old_total > 0:
        new_total = old_total * (1.0 + pct)
        new_total = min(max(new_total, float(quality_info["min_total"])), float(quality_info["max_total"]))
    new_total = round(new_total, decimals)
    if old_attributes:
        ratio = new_total / old_total
        scaled = {key: round(value * ratio, decimals) for key, value in old_attributes.items()}
        diff = round(new_total - sum(scaled.values()), decimals)
        max_key = max(old_attributes, key=lambda key: old_attributes[key])
        scaled[max_key] = round(scaled[max_key] + diff, decimals)
        item["attributes"] = {key: scaled[key] for key in ATTRIBUTE_ORDER if key in scaled}
    else:
        item["attributes"] = {}
    applied = new_total / old_total - 1.0 if old_total > 0 else 0.0
    if applied > 1e-9:
        return f"属性总和提升 {_percent_text(applied * 100)}%"
    if applied < -1e-9:
        return f"属性总和下降 {_percent_text(-applied * 100)}%"
    return "属性总和持平"


def _higher_tier(tier: str) -> str | None:
    if tier not in TIER_ORDER:
        return None
    index = TIER_ORDER.index(tier)
    return TIER_ORDER[index - 1] if index > 0 else None


def _reroll_skills(
    item: dict[str, Any],
    rng: random.Random,
    *,
    forge_cfg: dict[str, Any],
    skills: dict[str, dict[str, Any]],
) -> tuple[list[str], list[str]]:
    """珍品重锻特技：逐条独立判定 失去 10% / 不变 70% / 换同评级 15% / 换高一级 5%。

    返回 (保留的特技 id 列表, 变化说明列表)。
    """
    change_cfg = forge_cfg.get("legendary_skill_change") or {}
    weights = [
        float(change_cfg.get("lose", 10)),
        float(change_cfg.get("keep", 70)),
        float(change_cfg.get("same_tier", 15)),
        float(change_cfg.get("upgrade_or_gain", 5)),
    ]
    exclusive_pool, generic_pool = _skill_pool(skills, item["type"], item["name"])
    exclusive_weight = float(forge_cfg.get("exclusive_weight", 0.25))
    original = [sid for sid in item.get("skills") or [] if isinstance(sid, str)]
    taken: set[str] = set(original)
    kept: list[str] = []
    notes: list[str] = []
    for index, skill_id in enumerate(original):
        entry = skills.get(skill_id) if isinstance(skills, dict) else None
        tier = entry.get("tier") if isinstance(entry, dict) else None
        name = entry.get("name") if isinstance(entry, dict) else skill_id
        branch = _weighted_index(weights, rng)
        if branch == 0:  # 失去
            notes.append(f"特技「{name}」失去")
            continue
        if branch == 1 or tier is None:  # 不变（未知评级也没法换，按不变处理）
            kept.append(skill_id)
            continue
        if branch == 2:  # 换成同部位、同评级、不在现有特技里的另一条
            candidates = [
                pool_entry
                for pool_entry in exclusive_pool + generic_pool
                if pool_entry.get("tier") == tier and pool_entry["id"] not in taken
            ]
            if not candidates:
                kept.append(skill_id)
                continue
            replacement = rng.choice(candidates)
            taken.add(replacement["id"])
            kept.append(replacement["id"])
            notes.append(f"特技「{name}」换为「{replacement['name']}」")
            continue
        # branch == 3：换成更高一级评级；已是 T0 或没有可取的 →
        # 保留原特技，不足两个时按 4.7 从池里新增一条不重复的。
        higher = _higher_tier(tier)
        candidates = [
            pool_entry
            for pool_entry in exclusive_pool + generic_pool
            if higher is not None
            and pool_entry.get("tier") == higher
            and pool_entry["id"] not in taken
        ]
        if candidates:
            replacement = rng.choice(candidates)
            taken.add(replacement["id"])
            kept.append(replacement["id"])
            notes.append(f"特技「{name}」换为「{replacement['name']}」")
            continue
        kept.append(skill_id)
        remaining = len(original) - index - 1
        if len(kept) + remaining < 2:
            gained = _draw_skill_id(
                exclusive_pool, generic_pool, taken, rng, exclusive_weight
            )
            if gained is not None:
                gained_entry = skills.get(gained) or {}
                taken.add(gained)
                kept.append(gained)
                notes.append(f"特技「{gained_entry.get('name', gained)}」新增")
    return kept, notes


def forge(
    state: dict[str, Any],
    type: str,
    rng: Any = None,
    *,
    catalog: dict[str, Any],
    skills: dict[str, dict[str, Any]],
    now: Any = None,
) -> dict[str, Any]:
    """对指定类型的锻造位锻造一次：原地改 state，返回 outcome（4.6）。"""
    if rng is None:
        rng = random.Random()
    if type not in TYPE_IDS:
        raise EquipmentError("锻造位类型无效")
    state.setdefault("items", {})
    state.setdefault("seq", 0)
    state.setdefault("forge_slots", {type_id: None for type_id in TYPE_IDS})
    timestamp = _now_text(now)
    forge_cfg = catalog.get("forge") or {}
    slot_id = state["forge_slots"].get(type)
    current = state["items"].get(slot_id) if isinstance(slot_id, str) else None
    if current is None:
        quality_probs = dict(QUALITY_BASE_PROBS)
    else:
        quality_probs = quality_distribution(current["quality"])

    outcome: dict[str, Any] = {
        "kind": "",
        "type": type,
        "forge_count_before": 0,
        "forge_count_after": 0,
        "fail_chance": 0.0,
        "quality_probs": quality_probs,
        "quality_before": None,
        "quality_after": None,
        "item_id": None,
        "removed_item_id": None,
        "summary": "",
        "changes": [],
    }

    if current is None:
        # 1. 首次：按基础概率抽品质，生成新装备入库并占位。
        state["seq"] = int(state["seq"]) + 1
        quality = _draw_quality(quality_probs, rng)
        item = _build_item(
            type, quality, f"e{int(state['seq']):06d}", rng,
            catalog=catalog, skills=skills, now=timestamp,
        )
        item["forge_count"] = 1
        state["items"][item["id"]] = item
        state["forge_slots"][type] = item["id"]
        outcome.update(
            kind="first",
            forge_count_before=0,
            forge_count_after=1,
            fail_chance=0.0,
            quality_after=quality,
            item_id=item["id"],
            summary=f"锻造成功：获得{_quality_label(catalog, quality)}「{item['name']}」",
            changes=[],
        )
    else:
        forge_count_before = int(current.get("forge_count") or 0)
        forge_count_after = forge_count_before + 1
        chance = failure_chance(forge_count_before)
        outcome.update(
            forge_count_before=forge_count_before,
            forge_count_after=forge_count_after,
            fail_chance=chance,
            quality_before=current["quality"],
        )
        if rng.random() < chance:
            # 2. 失败：删除装备，清锻造位（holder 随之消失）。
            del state["items"][current["id"]]
            state["forge_slots"][type] = None
            outcome.update(
                kind="fail",
                quality_after=None,
                item_id=None,
                removed_item_id=current["id"],
                summary=f"锻造失败，「{current['name']}」已损毁",
                changes=[],
            )
        elif current["quality"] == "legendary":
            # 3. 珍品重锻：名字、品质、holder 不变；属性与特技按规则变化。
            item = current
            attribute_note = _legendary_attributes(
                catalog, item, rng, forge_cfg=forge_cfg,
                decimals=int(forge_cfg.get("decimals", DECIMALS)),
            )
            kept_skills, skill_notes = _reroll_skills(
                item, rng, forge_cfg=forge_cfg, skills=skills
            )
            item["skills"] = kept_skills
            changes = []
            if attribute_note != "属性总和持平":
                changes.append(attribute_note)
            changes.extend(skill_notes)
            if changes:
                summary = "珍品重锻：" + "；".join(changes)
            else:
                summary = "珍品重锻：属性与特技无变化"
            item["forge_count"] = forge_count_after
            outcome.update(
                kind="legendary_reroll",
                quality_after=current["quality"],
                item_id=current["id"],
                summary=summary,
                changes=changes,
            )
        else:
            # 4. 非珍品：按等比放大分布抽新品质，生成新装备，保留同一 id 与 holder。
            new_quality = _draw_quality(quality_probs, rng)
            item = _build_item(
                type, new_quality, current["id"], rng,
                catalog=catalog, skills=skills, now=timestamp,
            )
            item["holder"] = current.get("holder")
            item["forge_count"] = forge_count_after
            state["items"][current["id"]] = item
            outcome.update(
                kind="regen",
                quality_after=new_quality,
                item_id=current["id"],
                summary=f"锻造成功：获得{_quality_label(catalog, new_quality)}「{item['name']}」",
                changes=[],
            )

    # 5. 成功后 forge_count = n（首次 / 珍品重锻也已各自设置）。
    state["last_forge"] = {
        "type": type,
        "kind": outcome["kind"],
        "summary": outcome["summary"],
        "at": timestamp,
    }
    return outcome

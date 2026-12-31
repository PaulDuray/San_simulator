# -*- coding:utf-8 -*-
"""把旧版 samples/ 中内嵌的武将、战法、缘分迁移到 data/ 下的独立文件。

data/ 现在是正式数据源；本脚本默认检测到 data/ 已存在时跳过，不会覆盖
网页端或手工编辑。仅在迁移旧样例时使用 ``--force``。

运行（在 battle_arena 仓库根目录）:
    python tools/normalize_data.py
    python tools/normalize_data.py --force

输出:
    data/generals.json        # general_library：三战武将基础资料（含 star）
    data/general_config.json  # 武将元数据（v4.98 分离：描述/来源；v5.41 起立绘 image 归本地 general_data.json；本脚本不生成）
    data/general_data.json    # 武将对战状态（本地：等级/进阶/加点；v5.41 起含立绘 image；本脚本不生成）
    data/test_team_config.json  # 测试阵容条目（随库同步；本脚本不生成）
    data/skills.json          # skill_library：三战战法
    data/test_generals.json   # general_library：测试武将（其余示例的武将与变体）
    data/test_skills.json     # skill_library：测试战法（其余示例的自定义战法）
    data/bonds.json           # bonds：缘分
    data/meta.json            # 网页端默认战斗参数 + 分组统计

原则：
- 战法与武将分开存放；
- 自定义战法按原 ID 去重；同 ID 不同定义时用 ``source__id`` 变体；
- 武将库模板 ID 全局唯一时保持原样，重名模板用 ``source__key``；
- 示例队伍里的内联武将使用 ``source__team{队}_{人}``；
- 引擎兵种/阵法战法只保留引用元数据，不复制引擎定义。
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from skill_descriptions import CUSTOM_SKILL_DESCRIPTIONS  # noqa: E402

SAMPLES_DIR = ROOT / "samples"
DATA_DIR = ROOT / "data"
MAX_TROOPS = 10000
STAT_KEYS = (
    "attack",
    "defense",
    "speed",
    "intelligence",
    "charisma",
    "politics",
)

SOURCE_LABELS = {
    "my_first_team": "起步模板",
    "wushuang_qi": "无双骑",
    "wushuangqi": "辕门射戟",
    "custom_team_library": "自建战法库",
    "custom_generals": "经典武将",
    "xiliang_vs_baima": "西凉对白马",
    "minimal_custom": "最小示例",
    "mixed_targets": "混合目标",
    "two_phase_skill": "两段准备",
    "activation_states": "发动率状态",
    "nested_probability": "概率示例",
    "huangma_vs_fugui": "皇马枪对富贵骑",
    "fugui_qi": "富贵骑",
}

TROOP_LABELS = {
    "CAVALRY": "骑兵",
    "SHIELD": "盾兵",
    "SPEAR": "枪兵",
    "BOW": "弓兵",
    "SIEGE": "器械",
}

# 「三战」主库名单：皇马枪 / 富贵骑 / 无双骑，其余进入测试库。
MAIN_GROUP_LABEL = "三战"
TEST_GROUP_LABEL = "测试"
MAIN_GENERALS: tuple[tuple[str, str], ...] = (
    ("sp_ma_chao", "SP马超"),
    ("sp_huangfu_song", "SP皇甫嵩"),
    ("xu_you", "许攸"),
    ("sp_xun_yu", "SP荀彧"),
    ("sp_guo_jia", "SP郭嘉"),
    ("jia_xu", "贾诩"),
    ("ex_lv_bu", "EX吕布"),
    ("ex_chen_gong", "EX陈宫"),
    ("ex_gao_shun", "EX高顺"),
)
MAIN_SKILLS: tuple[str, ...] = (
    "ao_ni_wang_hou",
    "bu_zhan_shi_mou",
    "cao_chuan_jie_jian",
    "cui_feng_duan_ren",
    "dang_feng_cui_jue",
    "duo_hun_xie_po",
    "fu_wei_ding_qing",
    "gua_gu_liao_du",
    "ji_jian_xian_shi",
    "jie_fan_wei",
    "jie_li_zuo_mou",
    "jing_tian_wei_di",
    "ling_ji_yi_dong",
    "lin_wei_jiu_zhu",
    "lu_li_tong_xin",
    "shang_bing_fa_mou",
    "shen_ji_mo_ce",
    "wei_wu_bing_zhao",
    "yuan_men_she_ji",
    "ming_ce_lian_huan",
    "zhi_jun_yan_ming",
)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _fingerprint(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _source_title(source: str, raw: dict) -> str:
    return SOURCE_LABELS.get(source) or str(raw.get("battle_id") or source)


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
class SkillRegistry:
    """自定义战法规范化与来源别名。"""

    def __init__(self) -> None:
        self.definitions: dict[str, dict] = {}
        self.sources: dict[str, list[str]] = defaultdict(list)
        self.source_alias: dict[tuple[str, str], str] = {}

    def register(
        self,
        preferred_id: str,
        definition: dict,
        *,
        source: str,
    ) -> str:
        preferred_id = preferred_id.strip()
        payload = {
            key: value
            for key, value in definition.items()
            if key not in {"id", "source", "sources", "source_title"}
        }
        payload["description"] = _optional_text(
            definition.get("description")
            or definition.get("desc")
            or CUSTOM_SKILL_DESCRIPTIONS.get(preferred_id)
        )
        fingerprint = _fingerprint(payload)

        if preferred_id not in self.definitions:
            canonical = preferred_id
        else:
            existing = _fingerprint(self.definitions[preferred_id])
            if existing == fingerprint:
                if source not in self.sources[preferred_id]:
                    self.sources[preferred_id].append(source)
                self.source_alias[(source, preferred_id)] = preferred_id
                return preferred_id
            canonical = f"{source}__{preferred_id}"

        if canonical in self.definitions:
            if _fingerprint(self.definitions[canonical]) == fingerprint:
                if source not in self.sources[canonical]:
                    self.sources[canonical].append(source)
                self.source_alias[(source, preferred_id)] = canonical
                return canonical
            index = 2
            while f"{canonical}_{index}" in self.definitions:
                index += 1
            canonical = f"{canonical}_{index}"

        self.definitions[canonical] = payload
        self.sources[canonical].append(source)
        self.source_alias[(source, preferred_id)] = canonical
        return canonical

    def resolve(self, source: str, skill_id: str) -> str:
        return self.source_alias.get((source, skill_id), skill_id)

    def public(self) -> dict[str, dict]:
        output: dict[str, dict] = {}
        for skill_id, definition in self.definitions.items():
            item = dict(definition)
            sources = list(self.sources[skill_id])
            item["source"] = sources[0] if sources else None
            item["sources"] = sources
            output[skill_id] = item
        return output


class BondRegistry:
    def __init__(self) -> None:
        self.definitions: dict[str, dict] = {}
        self.sources: dict[str, list[str]] = defaultdict(list)
        self.source_alias: dict[tuple[str, str], str] = {}

    def register(self, bond_id: str, definition: dict, *, source: str) -> str:
        payload = {
            key: value
            for key, value in definition.items()
            if key not in {"source", "sources"}
        }
        fingerprint = _fingerprint(payload)
        if bond_id not in self.definitions:
            canonical = bond_id
        else:
            existing = _fingerprint(self.definitions[bond_id])
            if existing == fingerprint:
                if source not in self.sources[bond_id]:
                    self.sources[bond_id].append(source)
                self.source_alias[(source, bond_id)] = bond_id
                return bond_id
            canonical = f"{source}__{bond_id}"
            index = 2
            while canonical in self.definitions:
                if _fingerprint(self.definitions[canonical]) == fingerprint:
                    break
                canonical = f"{source}__{bond_id}_{index}"
                index += 1

        self.definitions[canonical] = payload
        self.sources[canonical].append(source)
        self.source_alias[(source, bond_id)] = canonical
        return canonical

    def public(self) -> dict[str, dict]:
        output: dict[str, dict] = {}
        for bond_id, definition in self.definitions.items():
            item = dict(definition)
            sources = list(self.sources[bond_id])
            item["source"] = sources[0] if sources else None
            item["sources"] = sources
            output[bond_id] = item
        return output

def _split_skill_shorthand(mapping: dict) -> dict:
    """把旧式 ``skills`` 数组拆成 inherent + carried。"""

    result = dict(mapping)
    if (
        "skills" in result
        and "inherent_skill" not in result
        and "carried_skills" not in result
    ):
        skills = result.pop("skills") or []
        result["inherent_skill"] = skills[0] if skills else None
        result["carried_skills"] = list(skills[1:])
    return result


def _inline_skill_id(
    definition: dict,
    *,
    registry: SkillRegistry,
    source: str,
) -> str:
    skill_id = definition.get("id")
    if isinstance(skill_id, str) and skill_id.strip():
        return skill_id.strip()
    index = len(registry.definitions) + 1
    while f"{source}__inline_{index}" in registry.definitions:
        index += 1
    return f"{source}__inline_{index}"


def _resolve_skill_ref(
    ref: Any,
    *,
    registry: SkillRegistry,
    source: str,
) -> str | None:
    if ref is None:
        return None
    if isinstance(ref, str):
        return registry.resolve(source, ref.strip())
    if isinstance(ref, dict):
        skill_id = _inline_skill_id(ref, registry=registry, source=source)
        canonical = registry.register(skill_id, ref, source=source)
        return registry.resolve(source, skill_id) if canonical else None
    return None


_GROWTH_RATIOS = {
    "attack": 1.0,
    "defense": 1.0,
    "speed": 0.8,
    "intelligence": 1.1,
    "charisma": 0.9,
    "politics": 0.9,
}
_GROWTH_FLOORS = {
    "attack": 0.8,
    "defense": 0.8,
    "speed": 0.5,
    "intelligence": 0.5,
    "charisma": 0.3,
    "politics": 0.3,
}


def _attribute_model(
    key: str, current: float | None, level: int
) -> tuple[float | None, float]:
    """由当前值反推一级基础值与每级成长值。"""

    if current is None:
        return None, 0.0
    current = max(0.0, float(current))
    level = max(1, int(level))
    growth = round(
        current / 100.0 * _GROWTH_RATIOS[key],
        1,
    )
    growth = max(_GROWTH_FLOORS[key], min(2.8, growth))
    if level > 1:
        base = round(current - growth * (level - 1), 1)
        if base < 0:
            growth = round(max(0.0, (current - 1.0) / (level - 1)), 1)
            base = round(current - growth * (level - 1), 1)
    else:
        base = round(current, 1)
    return max(0.0, base), max(0.0, growth)


def _normalize_general(
    raw: dict,
    *,
    registry: SkillRegistry,
    source: str,
    source_title: str,
    uid: str,
    library_key: str | None,
    origin: str,
    base: str | None = None,
    team_index: int | None = None,
    general_index: int | None = None,
) -> dict:
    mapping = _split_skill_shorthand(raw)

    inherent = _resolve_skill_ref(
        mapping.get("inherent_skill"), registry=registry, source=source
    )
    carried: list[str] = []
    carried_raw = mapping.get("carried_skills") or []
    if not isinstance(carried_raw, list):
        carried_raw = []
    for ref in carried_raw:
        skill_id = _resolve_skill_ref(
            ref, registry=registry, source=source
        )
        if skill_id:
            carried.append(skill_id)

    aptitudes = {
        str(key).upper(): str(value).upper()
        for key, value in (mapping.get("aptitudes") or {}).items()
    }
    level = int(mapping.get("level") or 50)
    attack_value = float(mapping.get("attack") or 0)
    intelligence_value = (
        None
        if mapping.get("intelligence") is None
        else float(mapping.get("intelligence") or 0)
    )
    # 旧样本只有四项战斗属性；魅力/政治缺省时按智力与武力给出可编辑的估计值。
    intel_basis = (
        float(intelligence_value)
        if intelligence_value is not None
        else attack_value
    )
    current_attributes = {
        "attack": attack_value,
        "defense": float(mapping.get("defense") or 0),
        "speed": float(mapping.get("speed") or 0),
        "intelligence": intelligence_value,
        "charisma": (
            float(mapping.get("charisma") or 0)
            if mapping.get("charisma") is not None
            else round(intel_basis * 0.8 + attack_value * 0.2, 1)
        ),
        "politics": (
            float(mapping.get("politics") or 0)
            if mapping.get("politics") is not None
            else round(intel_basis * 0.9, 1)
        ),
    }
    base_attributes: dict[str, float | None] = {}
    growth: dict[str, float] = {}
    for stat_key in STAT_KEYS:
        base_value, growth_value = _attribute_model(
            stat_key, current_attributes[stat_key], level
        )
        base_attributes[stat_key] = base_value
        growth[stat_key] = growth_value

    item = {
        "name": str(mapping.get("name") or "未命名武将"),
        "source": source,
        "source_title": source_title,
        "origin": origin,
        "library_key": library_key,
        "position": str(mapping.get("position") or "COMMANDER"),
        "troops": min(int(mapping.get("troops") or 1000), MAX_TROOPS),
        "star": max(3, min(5, int(mapping.get("star") or 5))),
        "attack": current_attributes["attack"],
        "defense": current_attributes["defense"],
        "speed": current_attributes["speed"],
        "intelligence": current_attributes["intelligence"],
        "charisma": current_attributes["charisma"],
        "politics": current_attributes["politics"],
        "base_attributes": base_attributes,
        "growth": growth,
        "level": level,
        "morale": int(mapping.get("morale") or 100),
        "troop_type": (
            str(mapping["troop_type"]).upper()
            if mapping.get("troop_type")
            else None
        ),
        "troop_aptitude": (
            str(mapping["troop_aptitude"]).upper()
            if mapping.get("troop_aptitude")
            else None
        ),
        "aptitudes": aptitudes,
        "command_cost": (
            None
            if mapping.get("command_cost") is None
            else int(mapping.get("command_cost") or 0)
        ),
        "faction": _optional_text(mapping.get("faction")),
        "inherent_skill": inherent,
        "carried_skills": carried,
        "image": _optional_text(
            mapping.get("image") or mapping.get("portrait")
        ),
        "description": _optional_text(
            mapping.get("description") or mapping.get("desc")
        ),
        "derived_from": base,
        "team_index": team_index,
        "general_index": general_index,
    }
    return uid, item

def _split_library(
    generals: dict[str, dict], skills: dict[str, dict]
) -> tuple[dict[str, dict], dict[str, dict], dict[str, dict], dict[str, dict]]:
    """按「三战」名单拆分主库与测试库。

    - 主库武将使用显式键（``sp_ma_chao`` 等），同名副本（示例队伍内联/派生）全部去重；
    - 主库战法按显式 ID 保留；其余进入测试库（同名但定义不同仍保留在测试库）。
    """

    main_generals: dict[str, dict] = {}
    claimed: set[str] = set()
    for key, name in MAIN_GENERALS:
        candidates = [uid for uid, item in generals.items() if item["name"] == name]
        if not candidates:
            raise SystemExit(f"三战武将缺失：{name}（{key}）")
        preferred = (
            key
            if key in candidates
            else sorted(
                candidates,
                key=lambda uid: (generals[uid].get("origin") != "library", uid),
            )[0]
        )
        item = dict(generals[preferred])
        for field in ("derived_from", "team_index", "general_index"):
            item.pop(field, None)
        item["origin"] = "library"
        item["library_key"] = key
        item["name_duplicate_count"] = 1
        main_generals[key] = item
        claimed.update(candidates)

    missing_skills = [key for key in MAIN_SKILLS if key not in skills]
    if missing_skills:
        raise SystemExit(f"三战战法缺失：{missing_skills}")
    main_skills = {key: skills[key] for key in MAIN_SKILLS}

    test_generals = {
        uid: item for uid, item in generals.items() if uid not in claimed
    }
    test_skills = {
        uid: item for uid, item in skills.items() if uid not in main_skills
    }
    return main_generals, test_generals, main_skills, test_skills


def build_normalized_data() -> dict[str, dict]:
    skill_registry = SkillRegistry()
    bond_registry = BondRegistry()
    generals: dict[str, dict] = {}
    library_key_counts: Counter[str] = Counter()
    sample_files = sorted(SAMPLES_DIR.glob("*.json"))
    source_files: list[str] = []

    raw_samples: list[tuple[Path, dict]] = []
    for path in sample_files:
        raw = _read(path)
        raw_samples.append((path, raw))
        source_files.append(path.stem)
        library = raw.get("general_library") or {}
        if isinstance(library, dict):
            for key in library:
                if isinstance(key, str):
                    library_key_counts[key] += 1

    for path, raw in raw_samples:
        source = path.stem
        source_title = _source_title(source, raw)
        library = raw.get("general_library") or {}
        if not isinstance(library, dict):
            library = {}

        # 先登记技能库，确保武将引用能解析到规范化 ID。
        skill_library = raw.get("skill_library") or {}
        if isinstance(skill_library, dict):
            for skill_id, definition in skill_library.items():
                if isinstance(skill_id, str) and isinstance(definition, dict):
                    skill_registry.register(
                        skill_id, definition, source=source
                    )

        # 武将库模板
        for key, general_raw in library.items():
            if not isinstance(key, str) or not isinstance(general_raw, dict):
                continue
            canonical_key = (
                key
                if library_key_counts[key] == 1
                else f"{source}__{key}"
            )
            uid, item = _normalize_general(
                general_raw,
                registry=skill_registry,
                source=source,
                source_title=source_title,
                uid=canonical_key,
                library_key=key,
                origin="library",
            )
            if uid in generals:
                uid = f"{uid}__2"
            generals[uid] = item

        # 示例队伍中的内联武将 / base 变体
        teams = raw.get("teams") or []
        if not isinstance(teams, list):
            continue
        for team_index, team in enumerate(teams):
            if not isinstance(team, dict):
                continue
            team_generals = team.get("generals") or []
            if not isinstance(team_generals, list):
                continue
            for general_index, general_raw in enumerate(team_generals):
                if isinstance(general_raw, str) or not isinstance(
                    general_raw, dict
                ):
                    continue
                base = general_raw.get("base")
                merged = _split_skill_shorthand(general_raw)
                if base is not None:
                    template = library.get(base)
                    if isinstance(template, dict):
                        merged = _split_skill_shorthand(template)
                        override = {
                            key: value
                            for key, value in _split_skill_shorthand(
                                general_raw
                            ).items()
                            if key != "base"
                        }
                        if "skills" in general_raw:
                            merged.pop("inherent_skill", None)
                            merged.pop("carried_skills", None)
                        merged.update(override)
                uid = f"{source}__team{team_index}_{general_index}"
                uid, item = _normalize_general(
                    merged,
                    registry=skill_registry,
                    source=source,
                    source_title=source_title,
                    uid=uid,
                    library_key=None,
                    origin="sample_team",
                    base=base if isinstance(base, str) else None,
                    team_index=team_index,
                    general_index=general_index,
                )
                if uid in generals:
                    uid = f"{uid}__2"
                generals[uid] = item

        bonds = raw.get("bonds") or []
        if isinstance(bonds, list):
            for bond_raw in bonds:
                if not isinstance(bond_raw, dict):
                    continue
                bond_id = bond_raw.get("id")
                if not isinstance(bond_id, str) or not bond_id.strip():
                    continue
                bond_registry.register(
                    bond_id.strip(), bond_raw, source=source
                )

    # 名称重复计数，方便网页端显示来源标签。
    name_counts = Counter(item["name"] for item in generals.values())
    for item in generals.values():
        item["name_duplicate_count"] = name_counts[item["name"]]

    skills = skill_registry.public()

    type_order = {
        "ACTIVE": 0,
        "ASSAULT": 1,
        "PASSIVE": 2,
        "COMMAND": 3,
        "TROOP": 4,
        "FORMATION": 5,
    }
    ordered_skills = dict(
        sorted(
            skills.items(),
            key=lambda pair: (
                type_order.get(str(pair[1].get("type", "")).upper(), 99),
                str(pair[1].get("name") or pair[0]),
                pair[0],
            ),
        )
    )
    ordered_generals = dict(
        sorted(
            generals.items(),
            key=lambda pair: (
                str(pair[1].get("name")),
                str(pair[1].get("source")),
                pair[0],
            ),
        )
    )
    bonds = bond_registry.public()

    main_generals, test_generals, main_skills, test_skills = _split_library(
        ordered_generals, ordered_skills
    )

    max_troops = MAX_TROOPS
    meta = {
        "schema_version": 1,
        "generated_from": "samples/*.json",
        "source_files": source_files,
        "library_groups": {
            "main": {
                "label": MAIN_GROUP_LABEL,
                "generals": len(main_generals),
                "skills": len(main_skills),
            },
            "test": {
                "label": TEST_GROUP_LABEL,
                "generals": len(test_generals),
                "skills": len(test_skills),
            },
        },
        "max_rounds": 8,
        "max_command_cost": 20,
        "max_troops": max_troops,
        "max_level": 50,
        "aptitude_rates": {"S": 1.2, "A": 1.0, "B": 0.85, "C": 0.7},
        "counter_rate": 0.12,
        "troop_counters": [
            ["CAVALRY", "SHIELD"],
            ["SHIELD", "BOW"],
            ["BOW", "SPEAR"],
            ["CAVALRY", "SIEGE"],
            ["SHIELD", "SIEGE"],
            ["BOW", "SIEGE"],
            ["SPEAR", "SIEGE"],
        ],
        "troop_types": [
            {"value": value, "label": TROOP_LABELS.get(value, value)}
            for value in ("CAVALRY", "SHIELD", "BOW", "SPEAR", "SIEGE")
        ],
    }

    generals_payload = {
        "schema_version": 1,
        "generated_from": "samples/*.json",
        "library_group": {"id": "main", "label": MAIN_GROUP_LABEL},
        "general_library": main_generals,
    }
    test_generals_payload = {
        "schema_version": 1,
        "generated_from": "samples/*.json",
        "library_group": {"id": "test", "label": TEST_GROUP_LABEL},
        "general_library": test_generals,
    }
    skills_payload = {
        "schema_version": 1,
        "library_group": {"id": "main", "label": MAIN_GROUP_LABEL},
        "skill_library": main_skills,
    }
    test_skills_payload = {
        "schema_version": 1,
        "library_group": {"id": "test", "label": TEST_GROUP_LABEL},
        "skill_library": test_skills,
    }
    bonds_payload = {
        "schema_version": 1,
        "bonds": dict(sorted(bonds.items())),
    }
    return {
        "generals": generals_payload,
        "test_generals": test_generals_payload,
        "skills": skills_payload,
        "test_skills": test_skills_payload,
        "bonds": bonds_payload,
        "meta": meta,
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="从 samples/ 一次性生成 data/（默认检测到 data/ 已存在时跳过）"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制从 samples/ 重建 data/；会覆盖 data/ 中的手工修改",
    )
    args = parser.parse_args(argv)

    output_files = (
        DATA_DIR / "generals.json",
        DATA_DIR / "test_generals.json",
        DATA_DIR / "skills.json",
        DATA_DIR / "test_skills.json",
        DATA_DIR / "bonds.json",
        DATA_DIR / "meta.json",
    )
    if not args.force and all(path.is_file() for path in output_files):
        print(
            "data/ 已存在，跳过生成。data/ 是正式数据源；"
            "如确需从 samples/ 重建，请使用 --force。"
        )
        return 0

    if args.force:
        # 迁移后的正式样例只引用 data/，不能再从 samples 重建主库；
        # 避免 --force 误清空 data/generals.json。
        sample_general_names: set[str] = set()
        for path in SAMPLES_DIR.glob("*.json"):
            raw = _read(path)
            library = raw.get("general_library") or {}
            if isinstance(library, dict):
                sample_general_names.update(
                    str(item.get("name"))
                    for item in library.values()
                    if isinstance(item, dict) and item.get("name")
                )
        missing_main = [
            name for _, name in MAIN_GENERALS if name not in sample_general_names
        ]
        if missing_main:
            print(
                "拒绝 --force：当前 samples/ 已改为 data/ 引用模式，"
                f"缺少主库武将定义 {missing_main}；请直接维护 data/。",
                file=sys.stderr,
            )
            return 1

    data = build_normalized_data()
    _dump(DATA_DIR / "generals.json", data["generals"])
    _dump(DATA_DIR / "test_generals.json", data["test_generals"])
    _dump(DATA_DIR / "skills.json", data["skills"])
    _dump(DATA_DIR / "test_skills.json", data["test_skills"])
    _dump(DATA_DIR / "bonds.json", data["bonds"])
    _dump(DATA_DIR / "meta.json", data["meta"])
    print(
        "已生成 data/："
        f"{MAIN_GROUP_LABEL} {len(data['generals']['general_library'])} 名武将 / "
        f"{len(data['skills']['skill_library'])} 个战法；"
        f"{TEST_GROUP_LABEL} {len(data['test_generals']['general_library'])} 名武将 / "
        f"{len(data['test_skills']['skill_library'])} 个战法；"
        f"{len(data['bonds']['bonds'])} 个缘分。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


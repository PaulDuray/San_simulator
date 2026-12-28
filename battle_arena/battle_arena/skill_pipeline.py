# -*- coding:utf-8 -*-
"""skill_pipeline - 战法制作 skill 的服务端管线（AI 导入专用，v5.39）。

AI 导入不再各自拼接教程全文，而是强制走项目级战法制作 skill
（``.agents/skills/sanzhan-skill-maker``，提示词的单一事实源）：

1. ``build_system_prompt``：rules.md + cheatsheet.md 全文 + 路由命中的指南
   章节 + 运行时清单（事件 / 动作 / 目标 / 状态名，全部取自框架源码，
   不写死）+ 库摘要；skill 目录缺失时降级为内置最小规则摘要；
2. ``validate_skill_proposal``：写入前的强制校验（顶层未知键 / parse /
   skill_config 条目 / 主库自创分组），复用 validate_skills.py 的纯函数；
3. ``smoke_proposal``：全部内联武将的自动冒烟，不读写任何数据文件；
4. ``run_ai_test_file``：把 AI 生成的测试文件放进系统临时目录的数据副本，
   子进程 unittest 实跑（主进程绝不 import AI 生成的代码）。

本模块只依赖标准库 + battle_arena 自身；skill 脚本（validate_skills /
guide_section / smoke_skill）按需用 importlib 从 skill 目录加载，缺失时
逐项降级，不抛错。
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

# 仓库根：battle_arena/battle_arena/skill_pipeline.py → parents[2]。
REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_MAKER_DIR = REPO_ROOT / ".agents" / "skills" / "sanzhan-skill-maker"

# 指南章节预算与提示词总长度硬上限。
# 固定部分（任务说明 + rules + cheatsheet + 模板 + 清单 + 库摘要）实测约
# 57k 字符，章节预算 15k 后典型提示词 ≤ 72k，比基线（103,132 字符的整篇
# 教程拼接）小约 30%；超预算按命中优先级（先命中的先保留）截断并标注。
GUIDE_SECTION_BUDGET = 15_000
MAX_PROMPT_CHARS = 72_000

# routing.json 的 doc 字段 → 相对仓库根的指南路径。
DOC_PATHS = {
    "CUSTOM_SKILLS": Path("Guide/自定义武将和战法教程/CUSTOM_SKILLS.md"),
    "CUSTOM_GENERALS": Path("Guide/自定义武将和战法教程/CUSTOM_GENERALS.md"),
    "ROUND_PHASES": Path("Guide/对战回合与阶段说明/ROUND_PHASES.md"),
}

# 测试实跑的临时副本根目录（系统临时目录下，绝不指向真实 data/）。
TEST_RUN_ROOT = Path(tempfile.gettempdir()) / "zcode-ai-test"
# 真实 data/ 里纯本地的文件（app_update.PROTECTED_FILES 同口径）：
# 随库复制时跳过，副本里不存在就不补。
LOCAL_ONLY_DATA_FILES = {
    "general_data.json",
    "tuo_skills.json",
    "tuo_skill_config.json",
    "playlists.json",
    "equipment_data.json",
    "update_channel.json",
}
TEST_FILE_NAME_PATTERN = re.compile(r"^test_[a-z0-9_]{1,60}\.py$")

# skill 目录缺失时的降级摘要（保持极短；正常路径绝不使用）。
_DEGRADED_RULES = """【降级模式：未找到战法制作 skill 文件】
以下是内置的最小规则摘要（完整规则、速查表与指南章节不可用）：
- 兵刃 / 谋略伤害的"受武力 / 智力影响"只强调类型，不配 scaling；受其他
  属性、属性差影响才配 scaling，且 a/b/c 没有默认值，缺失时 action=clarify。
- "每回合"用 ACTION_START_SKILLS；只有描述写"战斗回合"才用 ROUND_START。
- DAMAGE_* / UNIT_HEALED / 行动类事件不套用"主体缺省自己"，必须显式写
  subject_side / actor_side。
- 条目顶层未知键会被解析器静默忽略；只输出运行时清单里列出的名字。
"""

_SCRIPT_CACHE: dict[str, Any] = {}


# ---------------------------------------------------------------------------
# skill 目录与脚本加载
# ---------------------------------------------------------------------------


def skill_maker_dir() -> Path | None:
    """定位战法制作 skill 目录；必需文件缺失时返回 None（降级，不抛错）。"""

    if not SKILL_MAKER_DIR.is_dir():
        return None
    required = (
        SKILL_MAKER_DIR / "SKILL.md",
        SKILL_MAKER_DIR / "references" / "rules.md",
        SKILL_MAKER_DIR / "references" / "cheatsheet.md",
    )
    if not all(path.is_file() for path in required):
        return None
    return SKILL_MAKER_DIR


def _load_skill_script(name: str):
    """从 skill 的 scripts/ 目录按文件名加载模块（带缓存；缺失返回 None）。"""

    if name in _SCRIPT_CACHE:
        return _SCRIPT_CACHE[name]
    module = None
    directory = skill_maker_dir()
    if directory is not None:
        path = directory / "scripts" / name
        if path.is_file():
            try:
                spec = importlib.util.spec_from_file_location(
                    f"sanzhan_skill_maker_{Path(name).stem}", path
                )
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001 - 降级而不是拖垮 AI 导入
                module = None
    _SCRIPT_CACHE[name] = module
    return module


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


# ---------------------------------------------------------------------------
# 提示词
# ---------------------------------------------------------------------------


def load_routing() -> list[dict]:
    """读取 references/routing.json；缺失 / 格式错误时返回空列表。"""

    directory = skill_maker_dir()
    if directory is None:
        return []
    try:
        raw = json.loads(
            (directory / "references" / "routing.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    routing: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        anchor = str(item.get("anchor") or "").strip()
        keywords = [
            str(keyword).strip()
            for keyword in item.get("keywords") or []
            if str(keyword).strip()
        ]
        doc = str(item.get("doc") or "").strip()
        if not anchor or not keywords or doc not in DOC_PATHS:
            continue
        routing.append(
            {
                "anchor": anchor,
                "label": str(item.get("label") or anchor),
                "keywords": keywords,
                "doc": doc,
            }
        )
    return routing


def route_guide_sections(user_text: str) -> list[dict]:
    """按关键词路由命中的指南章节（原文），保持 routing.json 的优先顺序。

    命中 ≥ 1 个关键词即取该章节；同一 (doc, anchor) 去重；读不到的章节
    （文档改动 / 锚点失效）静默跳过。
    """

    guide = _load_skill_script("guide_section.py")
    if guide is None:
        return []
    text = str(user_text or "")
    hits: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for rule in load_routing():
        key = (rule["doc"], rule["anchor"])
        if key in seen:
            continue
        if not any(keyword in text for keyword in rule["keywords"]):
            continue
        section_text = guide.read_section(
            REPO_ROOT / DOC_PATHS[rule["doc"]], rule["anchor"]
        )
        if not section_text:
            continue
        seen.add(key)
        hits.append(
            {
                "anchor": rule["anchor"],
                "label": rule["label"],
                "doc": rule["doc"],
                "text": section_text,
            }
        )
    return hits


TAG_KEYS_ORDER = (
    "effect", "damage_type", "damage_state", "target", "scope",
    "control", "buff", "debuff",
)


def tag_vocabulary(catalog) -> dict[str, list[str]]:
    """从库内目录（skill_config.json 的既有标签）汇总每个键的取值词表。

    按出现次数降序（同数按词序）保留中文原词——提示词用它约束 AI 的
    tags 取值，保证与库内风格一致、按标签筛选的页面不出现孤立英文标签。
    """

    from collections import Counter

    counters: dict[str, Counter] = {key: Counter() for key in TAG_KEYS_ORDER}
    for item in getattr(catalog, "skills", ()) or ():
        tags = item.get("tags") if isinstance(item, dict) else None
        if not isinstance(tags, dict):
            continue
        for key in TAG_KEYS_ORDER:
            values = tags.get(key)
            if not isinstance(values, list):
                continue
            for value in values:
                if isinstance(value, str) and value.strip():
                    counters[key][value.strip()] += 1
    return {
        key: [
            value
            for value, _count in sorted(
                counters[key].items(), key=lambda item: (-item[1], item[0])
            )
        ]
        for key in TAG_KEYS_ORDER
    }


def _tag_vocabulary_text(vocabulary: dict[str, list[str]] | None) -> str:
    if not vocabulary:
        return ""
    lines = []
    for key in TAG_KEYS_ORDER:
        values = vocabulary.get(key) or []
        if values:
            lines.append(f"{key}：{'、'.join(values)}")
    if not lines:
        return ""
    return (
        "===== 标签取值词表（运行时从库内汇总，按出现次数排序）=====\n"
        "tags 的值只能用词表里的词；确需新词也必须是中文词，与既有风格一致"
        "（库内标签全部是中文词，英文枚举值会变成筛选页里的孤立标签）。\n"
        + "\n".join(lines)
    )


def branch_condition_keys() -> list[str]:
    """分支条件键清单（config.py 的 _BRANCH_CONDITION_KEYS，运行时取）。

    该 frozenset 定义在 config._parse_actions 函数体内、不可 import，
    这里从源码文本里提取字面量——改了 config.py 的键集合，清单跟着变，
    不在本文件写死。提取失败返回空列表（提示词里注明拿不准就 clarify）。
    """

    try:
        source = (
            Path(__file__).resolve().parent / "config.py"
        ).read_text(encoding="utf-8")
    except OSError:
        return []
    matched = re.search(
        r"_BRANCH_CONDITION_KEYS\s*=\s*frozenset\(\{(.*?)\}\)",
        source,
        re.DOTALL,
    )
    if matched is None:
        return []
    return sorted(set(re.findall(r'"([A-Za-z_][A-Za-z0-9_]*)"', matched.group(1))))


def runtime_inventory() -> dict[str, list[str]]:
    """运行时清单：事件 / 动作 / 目标 / 状态名 / 顶层键（取自框架源码）。

    任何一项取不到就返回空列表（提示词里仍会注明），不抛错。
    """

    inventory: dict[str, list[str]] = {
        "events": [],
        "actions": [],
        "targets": [],
        "state_names": [],
        "top_keys": [],
        "branch_condition_keys": [],
    }
    try:
        from . import config as _config

        inventory["events"] = [
            str(event) for event in _config._TRIGGER_EVENTS
        ]
        inventory["targets"] = [
            str(name) for name in _config.LEGACY_TARGET_MODE_NAMES
        ]
        try:
            from . import targeting as _targeting

            extra = sorted(
                set(_targeting.ARENA_TARGET_MODE_NAMES)
                - set(_config.LEGACY_TARGET_MODE_NAMES)
            )
            inventory["targets"] += [str(name) for name in extra]
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass
    validate = _load_skill_script("validate_skills.py")
    if validate is not None:
        inventory["actions"] = [str(name) for name in validate.ACTION_TYPES]
        inventory["top_keys"] = sorted(validate.KNOWN_TOP_KEYS)
    try:
        from .report import _STATE_NAMES

        inventory["state_names"] = [str(name) for name in _STATE_NAMES]
    except Exception:  # noqa: BLE001
        pass
    inventory["branch_condition_keys"] = branch_condition_keys()
    return inventory


# 最小完整示例（v5.39d：三段都实际过 parse_skill_spec，tests 固化）。
# 写法以速查表与库内既有战法为准；改这里必须同步改
# tests/test_ai_pipeline.py::MinimalExampleTests。
MINIMAL_EXAMPLES: list[tuple[str, str, dict]] = [
    (
        "主动单体兵刃伤害（顶层简写伤害 + 简写状态）",
        "activation_chance 只写主动；受武力影响只强调 WEAPON 类型、不配 scaling；"
        "apply_states 跟随战法目标。",
        {
            "id": "li_zhan_po_jun",
            "name": "示例·力战破军",
            "type": "ACTIVE",
            "activation_chance": 0.4,
            "target": "SINGLE_RANDOM_ENEMY",
            "damage": {"type": "WEAPON", "coefficient": 1.8},
            "apply_states": [
                {"state_id": "disarm", "duration": 1, "chance": 0.5}
            ],
        },
    ),
    (
        "被动战法（触发器 + 概率 + 伤害与状态）",
        "\"每回合\"用 ACTION_START_SKILLS；需要\"受属性影响\"时，缩放的 "
        "a/b/c 必须由用户给出基准（缺基准就 clarify），不要照搬任何"
        "示例里的数值。",
        {
            "id": "li_zhan_li_bing",
            "name": "示例·力战励兵",
            "type": "PASSIVE",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "chance": 0.35,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "STRATEGY",
                            "coefficient": 1.2,
                            "target": "FIXED_ALL_ENEMIES",
                        },
                        {
                            "type": "state",
                            "state_id": "disarm",
                            "duration": 1,
                            "chance": 0.3,
                            "target": "FIXED_ALL_ENEMIES",
                        },
                    ],
                }
            ],
        },
    ),
    (
        "条件分支（conditional + has_state + overrides）",
        "分支条件判定的是遍历目标；分支只差参数用 overrides 寻址模板动作，"
        "回退分支显式写 retarget。",
        {
            "id": "li_zhan_cha_di",
            "name": "示例·力战察敌",
            "type": "PASSIVE",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "actions": [
                        {
                            "type": "conditional",
                            "iterate": "FIXED_ALL_ENEMIES",
                            "actions": [
                                {
                                    "type": "damage",
                                    "damage_type": "WEAPON",
                                    "coefficient": 0.9,
                                }
                            ],
                            "branches": [
                                {
                                    "conditions": {"has_state": "disarm"},
                                    "overrides": {
                                        "1": {"coefficient": 1.4}
                                    },
                                },
                                # 回退分支写 {}：无条件命中、沿用遍历目标。
                                # 不要写 retarget——模板动作没写 target，
                                # retarget 会让缺省目标落到携带者自己身上。
                                {},
                            ],
                        }
                    ],
                }
            ],
        },
    ),
]


def _minimal_examples_text() -> str:
    parts = []
    for title, note, example in MINIMAL_EXAMPLES:
        parts.append(
            f"### {title}\n{note}\n"
            + json.dumps(example, ensure_ascii=False, indent=2)
        )
    return (
        "===== 最小完整示例（照此结构写；键名以速查表与运行时清单为准，"
        "示例均已通过解析校验）=====\n\n" + "\n\n".join(parts)
    )


_TASK_HEADER = """你是一个严格受约束的中文游戏数据生成器。

你的唯一任务：把用户对「一个武将」或「一个战法」的自然语言设计稿，转换成
《自定义武将教程》和《自定义战法教程》允许的 JSON 定义。你会得到战法制作
skill 的规则文件（易漏规则详解 + 速查表）与按描述命中的指南章节——它们是
字段名与写法的唯一事实源，与其冲突时以它们为准。你不执行代码，不修改文件，
不回答问题，不提供其他功能。

必须遵守：
1. 一次只能生成一个对象，kind 只能是 general 或 skill。
2. 不能更新、删除或覆盖现有武将/战法；只能 propose create。
3. 如果用户没有明确说写入“三战”还是“测试”，必须返回 action=clarify 询问。
4. 如果用户要求写代码、删除数据、修改现有数据、闲聊或做其他事情，必须
   action=refuse。
5. 伤害描述里的“受属性影响”按规则文件 R1 判定：谋略伤害（伤害率X%，
   受智力影响）只强调谋略类型，写 damage_type=STRATEGY 且不配 scaling；
   兵刃伤害（伤害率X%，受武力影响）同理写 WEAPON 不配 scaling；
   谋略/兵刃伤害（伤害率X%，受其它属性a影响）= 伤害率按属性a缩放
   （需 scaling 与基准，缺失时 action=clarify）；（受双方xx差影响）=
   伤害率按属性差缩放（scaling attribute 用 INTELLIGENCE_DIFFERENCE /
   DEFENSE_DIFFERENCE）；“额外受X影响”= 再按X缩放。禁止编造 a/b/c。
   描述未声明兵刃/谋略且“受a影响”的a不是武力/智力时，必须 action=clarify。
6. 武将引用的战法必须是已有战法；若需要新战法，要求用户先单独导入战法。
7. 只输出 JSON 对象，不要 Markdown 代码围栏，不要额外解释。
8. 生成内容必须符合教程 schema；没有把握就 clarify。
9. 状态施加概率的条件加成使用 actions.state.bonus 对象数组，禁止字符串简写：
   - source=ADVANCEMENT 表示按武将“进阶数”加成，禁止写成 STAR、star 或星级；
   - source=TARGET_STATE 表示检查“被施加状态的目标”当前持有的状态，必须提供
     state_id；可用 owner_position（如 COMMANDER）限定施法者位置；
   - 同一种目标状态的多层默认 stack_mode=ONCE（只加一次），需要每层都加时写
     PER_STACK；
   - bonus 只增加状态施加概率，不是伤害缩放，必须使用 amount 数值。
10. 概率、增减伤倍率、状态幅度与伤害率不同：它们默认不计算，描述中出现
   “受属性影响”就必须配对应的缩放键（chance_scaling / rate_scaling /
   effect_chance_scaling，见速查表 §6）。
11. 缩放 a/b/c 没有默认值——缺基准时 action=clarify 向用户问清，严禁编造。

输出格式（create 时）：
{
  "action": "create",
  "message": "给用户看的简短说明",
  "destination": "main 或 test",
  "kind": "general 或 skill",
  "breakdown": [
    {"text": "描述原文的一句", "timing": "触发时机/事件", "target": "主体 → 目标",
      "formula": "数值与缩放依据", "doubt": "存疑点，没有则留空"}
  ],
  "general": {"id": "小写字母开头的 snake_case 英文 id", ...},
  "general_config": {...},
  "skill": {"id": "小写字母开头的 snake_case 英文 id", "name": "战法名", ...},
  "skill_config": {...},
  "test_file": {"filename": "test_<skill_id>.py", "content": "完整测试文件内容"}
}
或 {"action": "clarify", "message": "需要用户补充的问题"}
或 {"action": "refuse", "message": "固定拒绝文案"}

先给 breakdown 拆解表（逐句：原文 / 时机 / 目标 / 数值依据 / 存疑点），
再给战法（或武将）数据，最后给 test_file。

general 对象建议包含（id 同样必须写在 general 对象里）：
id, name, base_attributes, growth, aptitudes, inherent_skill,
carried_skills, command_cost, faction, star, image, description。
可选 immortal（仙人）：是 → 写 true（进入战斗后全属性 +30%）；
不写或写 false 均视为否，兼容旧武将。
可选 barbarian（蛮族）：是 → 写 true（仅作“蛮族统领”类战法的判定标签，不做属性加成）；
不写或写 false 均视为否。
general_config 包含：
level, advancement, allocated_attributes, troop_type, troops, morale。

skill 对象只使用速查表 §1 列出的顶层字段与运行时清单里的事件 / 动作 /
目标 / 状态名。**id 必须写在 skill 对象里**（小写字母开头的 snake_case
英文 id——只写在 message 或 test_file 里不算），test_file 里的
SKILL_ID 要与它一致。skill_config 包含 description（逐字照抄描述）和 tags；
tags 只使用：effect, damage_type, damage_state, target, scope, control,
buff, debuff 八个键，每个是不重复的字符串数组。写入主库（main）时
skill_config 必须带 "library_group": "custom"。

test_file 按「战法制作 skill 的测试模板」结构写（下方提供模板全文）：
内联武将组阵容、逐条口径至少一个断言、入库形状断言、负向用例；
文件名 test_<skill_id>.py。战法提案必须带 test_file。
test_file 的实跑环境（服务端会先实跑，全部用例通过才允许写入）：测试文件
会在一个临时数据副本里以子进程 unittest 运行——副本的 data/skills.json
（destination=test 时是 data/test_skills.json）的 skill_library 下已经有
本提案的战法条目（以 id 为键），data/skill_config.json 也有它的 config；
副本里没有 general_data.json、equipment_data.json、tuo_*.json 等本机文件，
测试不要依赖它们；用 Path(__file__).resolve().parents[1] 定位副本的
battle_arena 目录。

分支 / 条件最常用的键（完整清单见下方「运行时清单」的分支条件键；
以下键的判定对象都是**遍历目标**，不是分支主体 / 携带者）：
- has_state / not_has_state：遍历目标当前持有 / 未持有某状态（state_id）；
- has_stack_state：遍历目标持有的某叠层状态实例数达到 state_layers_min
  （缺省 1），可配合 stack_group 限定叠层归属组；
- min_round / max_round：回合范围（含边界；写进 conditions，不写触发器顶层）；
- side：遍历目标相对携带者的阵营，只认 ALLY（与携带者同队）/ ENEMY（异队）/
  SELF（遍历目标就是携带者本人）——没有其它取值，写别的值会在解析期报错；
- owner_position：携带者位置（COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2）。
描述里出现「若目标处于某状态则……」这类分支，先查清单里的键名，不要编造，
也尽量不要因此反问——速查表里 conditional / conditions 的相关说明与分支条件键清单覆盖了绝大多数写法。

权威数据源（查询武将属性/适性/御值与战法类型/发动率/效果原文时使用）：
- 武将库：https://sanzhan.slgsim.com/zh-hans/generals/ 下的“武将中文名”路径
- 战法库：https://sanzhan.slgsim.com/zh-hans/tactics/ 下的“战法名-数字ID”路径

destination 含义：
- main：三战，写入 data/generals.json 或 data/skills.json
- test：测试，写入 data/test_generals.json 或 data/test_skills.json
"""


def _inventory_text(inventory: dict[str, list[str]]) -> str:
    def line(name: str, label: str) -> str:
        values = inventory.get(name) or []
        joined = "、".join(values) if values else "（取不到，宁缺毋滥，拿不准就 clarify）"
        return f"{label}（{len(values)}）：{joined}"

    return "\n".join(
        [
            line("events", "事件名"),
            line("actions", "动作类型"),
            line("targets", "目标名"),
            line("state_names", "状态 state_id"),
            line("top_keys", "战法条目顶层键"),
            line("branch_condition_keys", "分支条件键（conditional 分支与"
            "条件组里可用的键）"),
        ]
    )


def _test_template_text() -> str:
    directory = skill_maker_dir()
    if directory is None:
        return "（测试模板不可用：按 unittest + 内联武将 + 逐条断言的最小结构写）"
    content = _read_text(directory / "assets" / "test_template.py")
    return content or "（测试模板不可用：按 unittest + 内联武将 + 逐条断言的最小结构写）"


def build_system_prompt(
    catalog_summary: str,
    user_text: str,
    *,
    tag_vocabulary: dict[str, list[str]] | None = None,
) -> str:
    """组装系统提示词（单一事实源 = 战法制作 skill 的文件）。

    顺序（任务包 ①）：a 任务说明与输出协议 → b rules / cheatsheet 全文 →
    c 路由命中的指南章节（超预算按命中优先级截断并标注「已截断」）→
    d 运行时清单 → 测试模板 → e 库摘要 + 标签取值词表。章节预算在总上限
    内动态收缩，保证后置的库摘要（ID 查重依赖）不被硬截断。
    """

    directory = skill_maker_dir()
    head: list[str] = []
    head.append(_TASK_HEADER)
    head.append(_minimal_examples_text())
    if directory is None:
        head.append(_DEGRADED_RULES)
    else:
        head.append(
            "===== 易漏规则详解（references/rules.md 全文）=====\n"
            + _read_text(directory / "references" / "rules.md")
        )
        head.append(
            "===== 字段速查表（references/cheatsheet.md 全文）=====\n"
            + _read_text(directory / "references" / "cheatsheet.md")
        )
    tail: list[str] = [
        "===== 运行时清单（框架实际支持的名字，以此为准）=====\n"
        + _inventory_text(runtime_inventory()),
        "===== 测试文件模板（assets/test_template.py 全文，照此结构写 test_file）=====\n"
        + _test_template_text(),
        "当前库摘要（用于避免 ID 重复，不代表可以修改这些对象）：\n"
        + str(catalog_summary or ""),
    ]
    vocabulary_block = _tag_vocabulary_text(tag_vocabulary)
    if vocabulary_block:
        tail.append(vocabulary_block)
    fixed_size = (
        sum(len(part) + 2 for part in head)
        + sum(len(part) + 2 for part in tail)
        + 2
    )

    guide_blocks: list[str] = []
    for hit in route_guide_sections(user_text):
        header = (
            f"===== 指南章节 {hit['doc']} {hit['anchor']} {hit['label']}"
            "（按描述命中）====="
        )
        guide_blocks.append(header + "\n" + hit["text"])
    guide_budget = min(
        GUIDE_SECTION_BUDGET, MAX_PROMPT_CHARS - fixed_size - 600
    )
    used = sum(len(block) + 2 for block in guide_blocks)
    dropped: list[str] = []
    while guide_blocks and used > guide_budget:
        dropped.insert(0, guide_blocks.pop())
        used = sum(len(block) + 2 for block in guide_blocks)
    guide: list[str] = list(guide_blocks)
    if directory is not None and dropped:
        guide.append(
            "（已截断：以下命中的章节因超出提示词预算被省略——"
            + "；".join(block.splitlines()[0] for block in dropped)
            + "）"
        )

    prompt = "\n\n".join(part for part in [*head, *guide, *tail] if part)
    if len(prompt) > MAX_PROMPT_CHARS:
        marker = "\n（已截断：提示词超出长度上限）"
        prompt = prompt[: MAX_PROMPT_CHARS - len(marker)] + marker
    return prompt


# ---------------------------------------------------------------------------
# 写入前强制校验
# ---------------------------------------------------------------------------

# 降级时兜底的顶层键快照（正常路径用 validate_skills.KNOWN_TOP_KEYS；
# 此快照 2026-12-28 取自该脚本，仅用于 skill 文件缺失的安装）。
_FALLBACK_TOP_KEYS = frozenset(
    {
        "id", "name", "type", "level",
        "target", "target_count",
        "damage", "damages", "apply_states", "recovery", "effects",
        "dispel", "cleanse",
        "scaling",
        "activation_chance", "activation_chance_bonus",
        "preparation", "prepare_effects", "prepare_hasten", "cooldown_rounds",
        "removable_roll",
        "required_troop_type", "special_troop_id", "applicable_troop_types",
        "triggers", "actions",
        "notes", "influence_notes",
    }
)


_CJK_PATTERN = __import__("re").compile(r"[\u4e00-\u9fff]")


def _combat_entry_view(entry: dict) -> dict:
    """提案 skill 对象 → 战斗字段视图（id / 元数据 / description 剥离）。"""

    stripped = {"id", "uid", "description"} | {
        "source", "sources", "source_title", "library_group",
    }
    return {key: value for key, value in entry.items() if key not in stripped}


def validate_skill_proposal(
    entry: Any, config_entry: Any, destination: Any
) -> list[str]:
    """写入前强制校验（返回中文问题列表；空列表 = 通过）。

    - 顶层未知键（对解析器静默忽略的键名兜底）；
    - 对单条战法条目跑 parse_skill_spec；
    - skill_config 条目校验（description 非空 / tags 八键）；
    - 写入主库（main）的自创战法 library_group 必须归 custom，
      缺省时自动补在 config_entry 上（不记问题）。
    """

    problems: list[str] = []
    if not isinstance(entry, dict):
        return ["skill 必须是对象"]
    if not isinstance(config_entry, dict):
        return ["skill_config 必须是对象"]
    destination_key = str(destination or "").strip().lower()
    if destination_key not in ("main", "test"):
        return ["写入分类必须是 main（三战）或 test（测试）"]

    uid = str(entry.get("id") or entry.get("uid") or "").strip()
    if not uid:
        problems.append(
            "skill 对象缺少 id：把 id（小写字母开头的 snake_case）写进 "
            "skill 对象，测试文件里的 SKILL_ID 要与它一致"
        )

    combat_view = _combat_entry_view(entry)

    validate = _load_skill_script("validate_skills.py")
    if validate is not None:
        allowed = set(validate.KNOWN_TOP_KEYS)
        unknown = sorted(set(combat_view) - allowed)
        if unknown:
            problems.append(
                f"顶层未知键 {unknown}：解析器不会读取（写错键名不会有任何报错）"
            )
        if uid:
            problems.extend(
                validate.parse_entry_problems(uid, combat_view)
            )
    else:
        unknown = sorted(set(combat_view) - _FALLBACK_TOP_KEYS)
        if unknown:
            problems.append(
                f"顶层未知键 {unknown}：解析器不会读取（未找到战法制作 skill，"
                "按内置快照核对）"
            )

    # 元数据视图：description / tags / 分组（config 优先，条目回退）。
    metadata = dict(config_entry)
    if metadata.get("description") is None:
        metadata["description"] = entry.get("description")
    library_group = metadata.get("library_group")
    if library_group is None:
        library_group = entry.get("library_group")

    if validate is not None and uid:
        problems.extend(
            validate.config_entry_problems(
                {"description": metadata.get("description"),
                 "tags": metadata.get("tags")},
                uid,
                label=f"skill_config.{uid}",
            )
        )
    elif not str(metadata.get("description") or "").strip():
        problems.append(f"skill_config.{uid} 缺少 description（战法介绍为空）")

    tags = metadata.get("tags")
    if isinstance(tags, dict):
        for key in sorted(set(tags) & set(TAG_KEYS_ORDER)):
            values = tags[key]
            if not isinstance(values, list):
                continue
            for value in values:
                if not isinstance(value, str) or not value.strip():
                    continue
                if not _CJK_PATTERN.search(value):
                    problems.append(
                        f"skill_config.{uid}.tags.{key} 的值应为库内通用的"
                        "中文词（effect：增益 / 伤害 / 减益 / 控制；"
                        "damage_type：兵刃 / 谋略；target：敌军 / 友军 / 自身；"
                        f"scope：单体 / 群体 / 全体 …），实际：{value!r}"
                    )

    if destination_key == "main":
        if library_group is None:
            # 自创战法写入主库：缺省自动归 custom 组。
            config_entry["library_group"] = "custom"
        elif str(library_group).strip() != "custom":
            problems.append(
                "写入主库的自创战法 library_group 必须是 custom，"
                f"实际是 {library_group!r}"
            )
    return problems


def skill_proposal_problems(proposal: Any) -> list[str]:
    """战法提案的完整问题清单（结构校验 + 必须带 test_file）。"""

    if not isinstance(proposal, dict):
        return ["导入提案格式错误"]
    problems = validate_skill_proposal(
        proposal.get("skill") or {},
        proposal.get("skill_config") or {},
        proposal.get("destination"),
    )
    if not proposal.get("test_file"):
        problems.append(
            "提案缺少 test_file（AI 生成的测试文件）：让 AI 按测试模板补上后再导入"
        )
    return problems


# ---------------------------------------------------------------------------
# 自动冒烟（全内联，不读写任何数据文件）
# ---------------------------------------------------------------------------


def _inline_general(
    name: str, position: str, troop_type: str, *, attack: int, speed: int,
    skill_id: str | None = None, skill_slot: str = "inherent_skill",
) -> dict:
    general: dict[str, Any] = {
        "name": name,
        "position": position,
        "troops": 10000,
        "attack": attack,
        "defense": 150,
        "speed": speed,
        "intelligence": 150,
        "troop_type": troop_type,
        "aptitudes": {troop_type: "S"},
    }
    if skill_id:
        general[skill_slot] = skill_id
    return general


def smoke_lineup_config(skill_entry: dict, *, max_rounds: int = 8) -> dict:
    """用提案战法自动构造全内联阵容（携带者 + 两名队友 vs 三名木桩）。

    兵种默认骑兵；战法声明 required_troop_type 时整队改用该兵种。
    阵容与战法定义全部内联，不读写任何数据文件。
    """

    combat_view = _combat_entry_view(dict(skill_entry))
    skill_id = str(skill_entry.get("id") or skill_entry.get("uid") or "")
    if not skill_id:
        raise ValueError(
            "提案战法缺少 id（见上方「写入前校验」的问题说明），"
            "无法构造冒烟阵容"
        )
    troop_type = str(combat_view.get("required_troop_type") or "CAVALRY")
    allies = [
        _inline_general(
            "携带者", "COMMANDER", troop_type, attack=200, speed=300,
            skill_id=skill_id,
        ),
        _inline_general(
            "队友一", "DEPUTY_1", troop_type, attack=150, speed=150
        ),
        _inline_general(
            "队友二", "DEPUTY_2", troop_type, attack=150, speed=150
        ),
    ]
    dummies = [
        _inline_general(
            f"木桩{label}", position, troop_type, attack=1, speed=10
        )
        for label, position in (
            ("一", "COMMANDER"), ("二", "DEPUTY_1"), ("三", "DEPUTY_2"),
        )
    ]
    return {
        "max_rounds": max_rounds,
        "skill_library": {skill_id: {"id": skill_id, **combat_view}},
        "special_states": {},
        "teams": [{"generals": allies}, {"generals": dummies}],
    }


def smoke_proposal(
    skill_entry: dict, *, seeds: int = 20, start: int = 1, max_rounds: int = 8
) -> dict:
    """对提案战法跑自动冒烟；返回统计，绝不写任何数据文件。"""

    skill_id = str(skill_entry.get("id") or skill_entry.get("uid") or "")
    errors: list[str] = []
    result: dict[str, Any] = {}
    try:
        config = smoke_lineup_config(skill_entry, max_rounds=max_rounds)
    except ValueError as exc:
        return {
            "ok": False, "seeds": 0, "casts": 0, "triggers": 0,
            "damage_total": 0, "healing_total": 0, "state_applied": 0,
            "rounds_avg": 0.0, "errors": [str(exc)],
        }
    smoke = _load_skill_script("smoke_skill.py")
    if smoke is None:
        return {
            "ok": False, "seeds": 0, "casts": 0, "triggers": 0,
            "damage_total": 0, "healing_total": 0, "state_applied": 0,
            "rounds_avg": 0.0,
            "errors": ["未找到战法制作 skill 文件（smoke_skill.py），无法冒烟"],
        }
    try:
        result = smoke.run_smoke(
            config, seeds=seeds, start=start, filter=skill_id
        )
    except Exception as exc:  # noqa: BLE001 - 阵容构建 / 解析错误原样呈现
        errors.append(f"{type(exc).__name__}：{exc}")
    if errors:
        return {
            "ok": False, "seeds": 0, "casts": 0, "triggers": 0,
            "damage_total": 0, "healing_total": 0, "state_applied": 0,
            "rounds_avg": 0.0, "errors": errors,
        }
    casts = triggers = damage = healing = 0
    for bucket in result["totals"].values():
        casts += int(bucket.get("casts") or 0)
        triggers += int(bucket.get("trigger_count") or 0)
        damage += int(bucket.get("damage") or 0)
        healing += int(bucket.get("recovery") or 0)
    games = max(int(seeds), 1)
    return {
        "ok": True,
        "seeds": int(seeds),
        "casts": casts,
        "triggers": triggers,
        "damage_total": damage,
        "healing_total": healing,
        "state_applied": int(result["states_by_skill"].get(skill_id, 0)),
        "rounds_avg": round(result["rounds_total"] / games, 2),
        "errors": [],
    }


# ---------------------------------------------------------------------------
# 测试文件实跑（临时数据副本 + 子进程）
# ---------------------------------------------------------------------------


def _sanitize_token(value: str) -> str:
    return re.sub(r"[^0-9A-Za-z_-]", "", str(value or ""))[:40]


def _test_module_for(proposal: dict) -> tuple[str, str]:
    """返回 (文件名, 模块名)。AI 给的文件名非法时回退 test_ai_<id>.py。"""

    test_file = proposal.get("test_file") or {}
    filename = str(test_file.get("filename") or "").strip()
    if not TEST_FILE_NAME_PATTERN.fullmatch(filename):
        skill_id = _sanitize_token(
            str((proposal.get("skill") or {}).get("id") or "skill")
        ).lower() or "skill"
        filename = f"test_ai_{skill_id}.py"
    return filename, Path(filename).stem


def run_ai_test_file(
    proposal: dict, proposal_id: str, *, timeout: float = 60.0
) -> dict:
    """把 test_file.content 写进系统临时目录的数据副本并子进程实跑。

    - 副本：``%TEMP%/zcode-ai-test/<proposal_id>/battle_arena/``，
      data/ 只复制真实 data/ 的随库 JSON（本地养成数据不复制），
      提案的战法与 config 条目写进副本的库文件；
    - 子进程：``sys.executable -X utf8 -m unittest tests.<module>``，
      cwd = 副本的 battle_arena，PYTHONPATH 前置真实代码包的父目录；
    - AI 生成的测试代码只在子进程里执行，主进程绝不 import；
      运行完清理整个副本。
    """

    test_file = proposal.get("test_file") or {}
    content = str(test_file.get("content") or "")
    filename, module = _test_module_for(proposal)
    if not content.strip():
        return {
            "ok": False, "ran": 0, "failed": 0,
            "errors": ["提案缺少 test_file.content（测试文件内容为空）"],
            "output_tail": "",
        }

    token = _sanitize_token(proposal_id) or uuid.uuid4().hex[:12]
    base = TEST_RUN_ROOT / token
    copy_arena = base / "battle_arena"
    copy_data = copy_arena / "data"
    copy_tests = copy_arena / "tests"
    real_data = Path(__file__).resolve().parents[1] / "data"
    real_code_parent = Path(__file__).resolve().parents[1]
    errors: list[str] = []
    try:
        copy_data.mkdir(parents=True)
        copy_tests.mkdir(parents=True)
        for item in real_data.glob("*.json"):
            if item.name in LOCAL_ONLY_DATA_FILES:
                continue
            shutil.copy2(item, copy_data / item.name)

        # 提案战法写进副本库（destination 决定主库 / 测试库）。
        destination = str(proposal.get("destination") or "").strip().lower()
        library_name = (
            "test_skills.json" if destination == "test" else "skills.json"
        )
        skill_entry = dict(proposal.get("skill") or {})
        skill_id = str(skill_entry.get("id") or skill_entry.get("uid") or "")
        if skill_id:
            library_path = copy_data / library_name
            document: dict = {}
            if library_path.is_file():
                document = json.loads(
                    library_path.read_text(encoding="utf-8")
                )
            library = document.setdefault("skill_library", {})
            library[skill_id] = _combat_entry_view(skill_entry)
            library_path.write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            config_entry = dict(proposal.get("skill_config") or {})
            config_path = copy_data / "skill_config.json"
            configs_doc: dict = {}
            if config_path.is_file():
                configs_doc = json.loads(
                    config_path.read_text(encoding="utf-8")
                )
            configs = configs_doc.setdefault("skills", {})
            merged_config = {
                "description": config_entry.get("description")
                or skill_entry.get("description"),
                "tags": config_entry.get("tags"),
            }
            for key in ("source", "sources", "source_title", "library_group"):
                value = config_entry.get(key)
                if value is None:
                    value = skill_entry.get(key)
                if value is not None:
                    merged_config[key] = value
            merged_config.setdefault("source", "ai_import")
            configs[skill_id] = merged_config
            config_path.write_text(
                json.dumps(
                    {"schema_version": 1, "skills": configs},
                    ensure_ascii=False, indent=2,
                ) + "\n",
                encoding="utf-8",
            )

        (copy_tests / filename).write_text(content, encoding="utf-8")

        environment = dict(os.environ)
        existing = environment.get("PYTHONPATH", "")
        parts = [str(real_code_parent)] if real_code_parent else []
        if existing:
            parts.append(existing)
        environment["PYTHONPATH"] = os.pathsep.join(parts)
        try:
            completed = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "unittest", f"tests.{module}"],
                cwd=str(copy_arena),
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            output = (completed.stdout or "") + "\n" + (completed.stderr or "")
            returncode = completed.returncode
        except subprocess.TimeoutExpired as exc:
            output = (
                ((exc.stdout or b"").decode("utf-8", errors="replace")
                 if isinstance(exc.stdout, bytes) else str(exc.stdout or ""))
                + "\n"
                + ((exc.stderr or b"").decode("utf-8", errors="replace")
                   if isinstance(exc.stderr, bytes) else str(exc.stderr or ""))
            )
            errors.append(f"测试超时（>{timeout:g} 秒）被终止")
            returncode = -1

        ran_match = re.search(r"Ran (\d+) tests?", output)
        ran = int(ran_match.group(1)) if ran_match else 0
        failed = 0
        failed_match = re.search(r"FAILED \(([^)]*)\)", output)
        if failed_match:
            failed = sum(
                int(value)
                for value in re.findall(
                    r"(?:failures|errors)=(\d+)", failed_match.group(1)
                )
            )
        ok = returncode == 0 and ran > 0 and not failed
        if ran == 0 and not errors:
            errors.append("子进程没有运行任何测试（unittest 未收集到用例）")
        if failed and not errors:
            errors.append(f"有 {failed} 个失败 / 错误的用例")
        tail = "\n".join(output.strip().splitlines()[-40:])[-4000:]
        return {
            "ok": ok,
            "ran": ran,
            "failed": failed,
            "errors": errors,
            "output_tail": tail,
        }
    except Exception as exc:  # noqa: BLE001 - 副本 / 子进程异常原样呈现
        return {
            "ok": False, "ran": 0, "failed": 0,
            "errors": [f"{type(exc).__name__}：{exc}"],
            "output_tail": "",
        }
    finally:
        shutil.rmtree(base, ignore_errors=True)


def repo_tests_dir() -> Path:
    """真实 battle_arena/tests/ 目录（导入成功后测试文件落盘点）。"""

    return Path(__file__).resolve().parents[1] / "tests"


def write_test_file_to_repo(filename: str, content: str) -> Path:
    """导入成功后把测试文件写进真实 battle_arena/tests/。"""

    if not TEST_FILE_NAME_PATTERN.fullmatch(str(filename or "").strip()):
        raise ValueError(f"测试文件名不合法：{filename!r}")
    target = repo_tests_dir() / str(filename).strip()
    if target.exists():
        raise ValueError(f"tests/{filename} 已存在，未覆盖；请先处理同名文件")
    target.write_text(str(content), encoding="utf-8")
    return target

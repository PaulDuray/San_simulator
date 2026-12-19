# -*- coding:utf-8 -*-
"""ai_import - OpenAI-compatible AI/OCR import helpers.

The assistant only turns natural-language general/skill descriptions into
validated data proposals. It never executes generated code and the web layer
only writes proposals after an explicit user confirmation.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

AI_SETTINGS_FILE = ".ai_settings.json"
PROPOSAL_TTL_SECONDS = 15 * 60
MAX_TUTORIAL_CHARS = 90_000

_TINY_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
    "/x8AAusB9Wl2n0sAAAAASUVORK5CYII="
)

_PROPOSALS: dict[str, tuple[float, dict]] = {}
_PROPOSAL_LOCK = threading.Lock()


class AIError(Exception):
    """Base class for user-facing AI import errors."""


class AISettingsError(AIError):
    """Invalid or missing AI settings."""


class AIRequestError(AIError):
    """The external AI/OCR provider failed."""


class AIImportError(AIError):
    """The AI response cannot be turned into a valid import."""


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _empty_model_settings() -> dict:
    return {
        "source": "openai-compatible",
        "base_url": "",
        "model": "",
        "api_key": "",
        "enabled": False,
    }


def _default_settings() -> dict:
    return {
        "chat": _empty_model_settings(),
        "ocr": {**_empty_model_settings(), "enabled": False},
    }


def _normalize_model_settings(
    raw: Any, *, path: str, require_enabled: bool = False
) -> dict:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise AISettingsError(f"{path} 必须是对象")
    base_url = str(raw.get("base_url") or "").strip()
    model = str(raw.get("model") or "").strip()
    api_key = str(raw.get("api_key") or "").strip()
    source = str(raw.get("source") or "openai-compatible").strip()
    enabled = bool(raw.get("enabled", bool(base_url or model or api_key)))
    if require_enabled and not (base_url and model and api_key):
        raise AISettingsError(f"{path} 配置不完整，需要 base_url、model 和 api_key")
    return {
        "source": source or "openai-compatible",
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "enabled": enabled,
    }


def load_ai_settings(root: str | Path | None = None) -> dict:
    base = Path(root or _project_root())
    path = base / AI_SETTINGS_FILE
    if not path.is_file():
        return _default_settings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AISettingsError(f"AI 设置文件读取失败：{exc}") from exc
    if not isinstance(raw, dict):
        raise AISettingsError("AI 设置文件格式错误")
    return {
        "chat": _normalize_model_settings(raw.get("chat"), path="chat"),
        "ocr": _normalize_model_settings(raw.get("ocr"), path="ocr"),
    }


def _write_ai_settings(settings: dict, root: str | Path | None = None) -> None:
    base = Path(root or _project_root())
    path = base / AI_SETTINGS_FILE
    temp = path.with_name(path.name + ".tmp")
    payload = json.dumps(settings, ensure_ascii=False, indent=2) + "\n"
    try:
        temp.write_text(payload, encoding="utf-8")
        temp.replace(path)
    finally:
        if temp.exists():
            temp.unlink()


def save_ai_settings(request: Any, root: str | Path | None = None) -> dict:
    """Merge settings with the saved key and persist them.

    An empty ``api_key`` means "keep the previously saved key". This lets the
    settings modal be reopened without sending the key back to the browser.
    """

    if not isinstance(request, dict):
        raise AISettingsError("设置请求必须是对象")
    current = load_ai_settings(root)
    merged: dict[str, dict] = {}
    for section in ("chat", "ocr"):
        incoming = request.get(section)
        if incoming is not None and not isinstance(incoming, dict):
            raise AISettingsError(f"{section} 必须是对象")
        incoming = incoming or {}
        old = current[section]
        api_key = str(incoming.get("api_key") or "").strip() or old["api_key"]
        merged[section] = _normalize_model_settings(
            {
                "source": incoming.get("source", old["source"]),
                "base_url": incoming.get("base_url", old["base_url"]),
                "model": incoming.get("model", old["model"]),
                "api_key": api_key,
                "enabled": incoming.get("enabled", old["enabled"]),
            },
            path=section,
        )
    _write_ai_settings(merged, root)
    return public_ai_settings(merged)


def public_ai_settings(settings: dict) -> dict:
    def one(value: dict) -> dict:
        return {
            "source": value["source"],
            "base_url": value["base_url"],
            "model": value["model"],
            "enabled": bool(value["enabled"]),
            "api_key_set": bool(value["api_key"]),
        }

    return {"chat": one(settings["chat"]), "ocr": one(settings["ocr"])}


def clear_ai_api_keys(root: str | Path | None = None) -> dict:
    """清空已保存的 API Key；来源、模型名称与 API 地址保持不变。"""

    settings = load_ai_settings(root)
    for section in ("chat", "ocr"):
        settings[section]["api_key"] = ""
    _write_ai_settings(settings, root)
    return public_ai_settings(settings)


def _chat_url(base_url: str) -> str:
    base = str(base_url or "").strip().rstrip("/")
    if not base:
        raise AISettingsError("未配置 API 地址")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _post_json(url: str, api_key: str, payload: dict, timeout: float = 90.0) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        raise AIRequestError(
            f"AI 服务返回 HTTP {exc.code}：{detail or exc.reason}"
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AIRequestError(f"无法连接 AI 服务：{exc}") from exc
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AIRequestError("AI 服务返回的不是 JSON") from exc
    if not isinstance(parsed, dict):
        raise AIRequestError("AI 服务返回格式错误")
    return parsed


def _message_content(response: dict) -> str:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        raise AIRequestError("AI 服务没有返回 choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise AIRequestError("AI 服务没有返回 message")
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            str(item.get("text") or "")
            for item in content
            if isinstance(item, dict)
        )
    return ""


def _usage_count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(0, int(value))


def _response_usage(response: dict) -> dict | None:
    """提取 OpenAI 兼容响应中的 token 用量；缺失时返回 None。"""

    usage = response.get("usage")
    if not isinstance(usage, dict):
        return None
    return {
        "input": _usage_count(usage.get("prompt_tokens")),
        "output": _usage_count(usage.get("completion_tokens")),
        "total": _usage_count(usage.get("total_tokens")),
    }


def _require_model(settings: dict, section: str) -> dict:
    value = settings.get(section)
    if not isinstance(value, dict):
        raise AISettingsError(f"未配置 {section}")
    if not value.get("base_url") or not value.get("model") or not value.get("api_key"):
        raise AISettingsError(
            f"请先在设置中配置 {section} 的来源、模型名称和 API Key"
        )
    return value


def test_connection(
    target: str, settings: Any = None, root: str | Path | None = None
) -> dict:
    if target not in ("chat", "ocr"):
        raise AISettingsError("检查目标必须是 chat 或 ocr")
    saved = load_ai_settings(root)
    if settings:
        if not isinstance(settings, dict):
            raise AISettingsError("settings 必须是对象")
        incoming = settings.get(target) if isinstance(settings, dict) else None
        if isinstance(incoming, dict):
            old = saved[target]
            merged = {
                **old,
                **incoming,
                "api_key": str(incoming.get("api_key") or "").strip()
                or old["api_key"],
            }
            saved[target] = _normalize_model_settings(merged, path=target)
    model = _require_model(saved, target)
    if target == "chat":
        messages = [
            {"role": "system", "content": "只回复 OK。"},
            {"role": "user", "content": "连接测试"},
        ]
    else:
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "只回复 OK。"},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{_TINY_PNG}"
                        },
                    },
                ],
            }
        ]
    response = _post_json(
        _chat_url(model["base_url"]),
        model["api_key"],
        {"model": model["model"], "messages": messages, "max_tokens": 8},
    )
    text = _message_content(response).strip()
    return {
        "ok": True,
        "target": target,
        "model": model["model"],
        "message": text or "连接成功",
    }


def ocr_image(
    filename: str,
    mime_type: str,
    data_base64: str,
    root: str | Path | None = None,
) -> str:
    if not data_base64:
        raise AISettingsError("上传文件为空")
    if mime_type not in {"image/png", "image/jpeg", "image/webp"}:
        raise AISettingsError("OCR 仅支持 PNG / JPEG / WebP 图片")
    settings = load_ai_settings(root)
    if not settings["ocr"].get("enabled"):
        raise AISettingsError("OCR 模型尚未启用，请先在 AI 设置中勾选")
    model = _require_model(settings, "ocr")
    response = _post_json(
        _chat_url(model["base_url"]),
        model["api_key"],
        {
            "model": model["model"],
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "请完整提取图片中的文字，只返回提取到的文字，"
                                "不要解释、不要加 Markdown。"
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime_type};base64,{data_base64}"
                            },
                        },
                    ],
                }
            ],
            "temperature": 0,
        },
    )
    text = _message_content(response).strip()
    if not text:
        raise AIRequestError("OCR 模型没有返回文字")
    return text


def _read_tutorials() -> str:
    docs = _project_root() / "docs"
    parts = []
    for name in ("CUSTOM_GENERALS.md", "CUSTOM_SKILLS.md"):
        path = docs / name
        try:
            parts.append(f"\n\n===== {name} =====\n" + path.read_text(encoding="utf-8"))
        except OSError:
            continue
    return "".join(parts)[:MAX_TUTORIAL_CHARS]


def _catalog_summary(catalog) -> str:
    general_lines = [
        f"- {item['uid']}: {item['name']}" for item in catalog.generals[:120]
    ]
    skill_lines = [
        f"- {item['id']}: {item['name']} ({item['type']})"
        for item in catalog.skills[:160]
    ]
    return (
        "已有武将：\n"
        + "\n".join(general_lines)
        + "\n\n已有战法：\n"
        + "\n".join(skill_lines)
    )


def _system_prompt(catalog) -> str:
    return f"""你是一个严格受约束的中文游戏数据生成器。

你的唯一任务：把用户对「一个武将」或「一个战法」的自然语言设计稿，转换成
《自定义武将教程》和《自定义战法教程》允许的 JSON 定义。
你不执行代码，不修改文件，不回答问题，不提供其他功能。

必须遵守：
1. 一次只能生成一个对象，kind 只能是 general 或 skill。
2. 不能更新、删除或覆盖现有武将/战法；只能 propose create。
3. 如果用户没有明确说写入“三战”还是“测试”，必须返回 action=clarify 询问。
4. 如果用户要求写代码、删除数据、修改现有数据、闲聊或做其他事情，必须
   action=refuse。
5. 伤害描述里的“受属性影响”按项目系数语义规范判定：谋略伤害（伤害率X%，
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

输出格式（只使用其中一种）：
{{
  "action": "create",
  "message": "给用户看的简短说明",
  "destination": "main 或 test",
  "kind": "general 或 skill",
  "general": {{ ... }},
  "general_config": {{ ... }},
  "skill": {{ ... }},
  "skill_config": {{ ... }}
}}
或
{{"action": "clarify", "message": "需要用户补充的问题"}}
或
{{"action": "refuse", "message": "固定拒绝文案"}}

general 对象建议包含：
id, name, base_attributes, growth, aptitudes, inherent_skill,
carried_skills, command_cost, faction, star, image, description。
可选 immortal（仙人）：是 → 写 true（进入战斗后全属性 +30%）；
不写或写 false 均视为否，兼容旧武将。
可选 barbarian（蛮族）：是 → 写 true（仅作“蛮族统领”类战法的判定标签，不做属性加成）；
不写或写 false 均视为否。
general_config 包含：
level, advancement, allocated_attributes, troop_type, troops, morale。

skill 对象使用教程中的字段：id, name, type, activation_chance, target,
damage/apply_states/recovery/effects/prepare_effects/actions/triggers 等。
触发器可使用事件：PREPARE_SKILL_START / PREPARE_EFFECTS_FINISHED /
PREPARE_STARTED / PREPARE_FINISHED（准备战法的准备开始 / 准备前效果完成 /
开始准备 / 准备完成，仅拥有者本人）, ACTIVE_SKILL_BEFORE / ACTIVE_SKILL_CAST /
ACTIVE_SKILL_AFTER（成功发动主动战法前 / 战法目标发布 / 效果结算完）,
ASSAULT_SKILL_BEFORE / ASSAULT_SKILL_CAST / ASSAULT_SKILL_AFTER（突击战法同上）,
NORMAL_ATTACK_START / NORMAL_ATTACK_BEFORE / NORMAL_ATTACK_AFTER（发动普攻 /
普攻目标发布 / 普攻命中后）,
DAMAGE_DEALT, DAMAGE_RECEIVED, SELF_ACTION_START（仅拥有者行动开始时）,
ROUND_START, BATTLE_START, ALLY_CONTROL_APPLIED。
战法发动与普通攻击事件的主体缺省是自己；观察他人写 subject_side，
事件名里不带 ALLY_/SELF_ 前缀；主动与突击都要观察时把 event 写成数组。
“第几回合获得什么状态”的统一写法（不要用 ROUND_START 触发器逐回合模拟）：
“战斗前 x 回合获得 X” → apply_states 战前施加 X 且 "duration": x
（第 x+1 回合持有者行动开始前自动失去）；“第 N 回合（起）获得持续伤害/
休整 X” → apply_states 写 state_id 为 burn/flood/poison/rout/sandstorm/
rebellion/recuperation 加 "prepared": true 与 "convert_round": N，
即战前施加“X（预备）”，第 N 回合持有者行动开始时转换为 X 并继承施加时
冻结的伤害/治疗参数；若该时刻预备状态已被移除则不转换。官方示例：
兴云布雨（第 2 回合敌军全体水攻）、金丹秘术（前 2 回合规避 + 第 3 回合起
休整）。
原生写法（damage/apply_states/recovery/effects/prepare_effects）只支持简单
效果；以下能力必须写在 actions/triggers 的 state/damage/recovery 动作里，
写进原生字段会直接报错：状态叠加层数（stack_mode/max_stacks）、多候选状态
（state_ids）、逐目标施加条件（target_names/target_attribute_below_actor/
admission_group/bonus）、治疗转移（transfer_target）、按战法类型计数
（rate_count）、治疗率公式（heal_coefficient）、伤害的 coefficient_bonus/
attacker_attribute/additive_*/ignore_defense、无属性与攻守属性较高伤害类型、
属性差缩放、带内联属性缩放的特殊状态。
主体条件使用 subject_side（SELF/ALLY/TEAM/ENEMY/ANY）、
subject_position（COMMANDER/NOT_COMMANDER/DEPUTY_1/DEPUTY_2）、
target_side（普攻事件：被攻击者相对自己的阵营）、
skill_slot（INHERENT/CARRIED）和 damage_source_types。动作可使用
cancel_active_skill 取消当前正在发动的战法（仅 *_SKILL_BEFORE 事件内有效）；“若目标处于某状态则追加伤害/
状态”使用 conditional + has_state，多个状态用多个分支；分支只是条件与部分参数
不同时，一律把公共动作写在 conditional 顶层 actions、分支只用 overrides（键可带
路径如 "1.follow_up[1]"，值 null 表示删除该动作 / 键），只有动作整体不同才各写
actions。若只是提高状态施加
概率，使用 actions.state.bonus 的 TARGET_STATE，不要写成 damage scaling 或
多个 conditional 分支。若效果是“自身某属性每高于一名敌军就叠一层状态”，
使用 actions.advantage_state，而不是把每名敌人写成多个固定层数动作。
“敌军每有一类持续性伤害状态就……”使用 actions.repeat_per_dot_type
（side: ENEMY，actions 内用 group 选我军单体并执行治疗/增益）。
skill_config 包含 description 和 tags；tags 只使用：
effect, damage_type, damage_state, target, scope, control, buff, debuff。

【格外重要】“受属性影响”的语义判定（2026-11-28 用户口径，历次实装的高频错误点）：
- 兵刃伤害（伤害率x%，受武力影响）/ 谋略伤害（伤害率x%，受智力影响）：
  只强调伤害类型，**不要配 scaling**——属性伤害永远按类型取属性
  （兵刃攻方武力/防方统率，谋略攻防智力），写 damage_type 即可；
- 谋略/兵刃伤害（伤害率x%，受**其它属性a**影响）：伤害率按属性a缩放，
  需要配 scaling；没有基准时必须 action=clarify（严禁编造 a/b/c）；
- （伤害率x%，受双方xx差影响）：伤害率按属性差缩放，scaling attribute
  用 INTELLIGENCE_DIFFERENCE / DEFENSE_DIFFERENCE；
- “额外受 X 影响”：在类型之外再按 X 缩放（多一段 scaling 语义）；
- 无属性伤害（如“斩杀伤害”）：基础伤害只有兵力伤害，damage_type 写
  "ATTRIBUTELESS"（仅当描述明确出现“斩杀伤害/无属性伤害”字样）；
- 增减伤倍率、状态施加概率、状态触发概率与伤害不同：它们默认不计算，
  描述中出现“受属性影响”即需要配 scaling；
- 确认需要缩放后，scaling 的 a/b/c 参数没有默认值，**必须在提案的
  clarify 中向用户问清，严禁编造数值**——历史上多次因不问缩放参数出错。
治疗率“受智力影响”指治疗公式取施放者智力（写 attribute 字段），不是 scaling。

权威数据源（查询武将属性/适性/御值与战法类型/发动率/效果原文时使用）：
- 武将库：https://sanzhan.slgsim.com/zh-hans/generals/ 下的“武将中文名”路径
- 战法库：https://sanzhan.slgsim.com/zh-hans/tactics/ 下的“战法名-数字ID”路径

destination 含义：
- main：三战，写入 data/generals.json 或 data/skills.json
- test：测试，写入 data/test_generals.json 或 data/test_skills.json

当前库摘要（用于避免 ID 重复，不代表可以修改这些对象）：
{_catalog_summary(catalog)}

教程全文：
{_read_tutorials()}
"""


def _extract_json(text: str) -> dict | None:
    value = (text or "").strip()
    if value.startswith("```"):
        lines = value.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        value = "\n".join(lines)
    start = value.find("{")
    end = value.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(value[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _normalize_destination(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in ("main", "三战", "主库", "正式"):
        return "main"
    if text in ("test", "测试", "测试库"):
        return "test"
    raise AIImportError("请先选择写入分类：三战（main）或测试（test）")


def _missing_scaling_basis(text: str) -> bool:
    """Detect scaling-by-attribute wording without an explicit curve.

    口径（2026-11-28 用户规则）：兵刃伤害（受武力影响）/谋略伤害（受智力
    影响）只强调类型，不触发追问；谋略/兵刃伤害（受**其它属性**影响）、
    “额外受X影响”、“受双方xx差影响（无 A/B 基准）”都意味着伤害率需要
    按属性缩放——缺基准时必须追问，避免模型编造 a/b/c。
    """

    # 非默认属性（a ≠ 该伤害类型的默认属性）即需要缩放基准。
    non_default = re.search(
        r"(?:谋略|兵刃)?伤害[^。；;\n]{0,40}?"
        r"受(?:统率|速度|魅力|政治|最高属性|武力和智力|智力或武力)[^。；;\n]{0,24}?影响",
        text,
    )
    extra_influence = re.search(
        r"额外受[^。；;\n]{0,24}?"
        r"(?:武力|智力|统率|速度|魅力|政治)[^。；;\n]{0,24}?影响",
        text,
    )
    difference = re.search(
        r"受(?:双方)?(?:武力|智力|统率|速度)差影响",
        text,
    ) and not re.search(r"A\s*\d|B\s*\d|[Aa]\s*[/=]|每增加|每提升|基准", text)
    if non_default is None and extra_influence is None and not difference:
        return False
    markers = (
        "基准",
        "公式",
        "系数",
        "每增加",
        "每提升",
        "属性值",
        "a=",
        "b=",
        "c=",
    )
    if any(marker in text.lower() for marker in markers):
        return False
    if re.search(r"[AaBbCc]\s*(?:=|为|:|：)\s*[-+]?[0-9]", text):
        return False
    if re.search(r"(?:武力|智力|统率|速度|魅力|政治)\s*[0-9]", text):
        return False
    return True


def parse_ai_response(text: str) -> dict:
    parsed = _extract_json(text)
    if parsed is None:
        raise AIImportError("AI 没有返回可解析的 JSON 提案，未写入任何数据")
    action = str(parsed.get("action") or "").strip().lower()
    message = str(parsed.get("message") or "").strip()
    if action in ("clarify", "refuse"):
        return {"action": action, "message": message or "无法处理该请求。"}
    if action != "create":
        raise AIImportError("AI 返回了不支持的 action，未写入任何数据")
    kind = str(parsed.get("kind") or "").strip().lower()
    if kind not in ("general", "skill"):
        raise AIImportError("AI 没有明确要生成 general 还是 skill")
    if not message:
        message = "解析完成，请确认导入。"
    try:
        destination = _normalize_destination(parsed.get("destination"))
    except AIImportError as exc:
        return {"action": "clarify", "message": str(exc)}
    proposal = {
        "action": "create",
        "message": message,
        "destination": destination,
        "kind": kind,
    }
    if kind == "general":
        general = parsed.get("general")
        config = parsed.get("general_config")
        if not isinstance(general, dict) or not isinstance(config, dict):
            raise AIImportError("AI 返回的武将或 general_config 不是对象")
        proposal["general"] = general
        proposal["general_config"] = config
    else:
        skill = parsed.get("skill")
        config = parsed.get("skill_config")
        if not isinstance(skill, dict):
            raise AIImportError("AI 返回的 skill 不是对象")
        if config is not None and not isinstance(config, dict):
            raise AIImportError("AI 返回的 skill_config 不是对象")
        proposal["skill"] = skill
        proposal["skill_config"] = config or {}
    return proposal


def chat_with_ai(
    settings: dict,
    messages: list[dict],
    catalog,
    root: str | Path | None = None,
) -> dict:
    model = _require_model(settings, "chat")
    if not isinstance(messages, list) or not messages:
        raise AIImportError("聊天消息不能为空")
    cleaned = []
    for item in messages[-30:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "")
        content = item.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            continue
        cleaned.append({"role": role, "content": content[:20_000]})
    if not cleaned:
        raise AIImportError("没有可发送的聊天消息")
    last_user = next(
        (item["content"] for item in reversed(cleaned) if item["role"] == "user"),
        "",
    )
    if _missing_scaling_basis(last_user):
        return {
            "raw": "",
            "result": {
                "action": "clarify",
                "message": (
                    "请补充“额外受属性影响”的倍率缩放基准，例如："
                    "武力 200 时提升 50%，武力每增加 100 再提升 10%，最高 80%。"
                ),
            },
        }
    response = _post_json(
        _chat_url(model["base_url"]),
        model["api_key"],
        {
            "model": model["model"],
            "messages": [{"role": "system", "content": _system_prompt(catalog)}]
            + cleaned,
            "temperature": 0,
        },
    )
    text = _message_content(response)
    return {
        "raw": text,
        "result": parse_ai_response(text),
        "usage": _response_usage(response),
    }


def store_proposal(proposal: dict) -> str:
    token = uuid.uuid4().hex
    now = time.time()
    with _PROPOSAL_LOCK:
        expired = [
            key for key, (created, _) in _PROPOSALS.items()
            if now - created > PROPOSAL_TTL_SECONDS
        ]
        for key in expired:
            _PROPOSALS.pop(key, None)
        _PROPOSALS[token] = (now, proposal)
    return token


def pop_proposal(token: str) -> dict:
    if not isinstance(token, str) or not token.strip():
        raise AIImportError("缺少导入提案编号")
    with _PROPOSAL_LOCK:
        item = _PROPOSALS.pop(token.strip(), None)
    if item is None:
        raise AIImportError("导入提案不存在或已过期，请重新生成")
    created, proposal = item
    if time.time() - created > PROPOSAL_TTL_SECONDS:
        raise AIImportError("导入提案已过期，请重新生成")
    return proposal


def apply_proposal(proposal: dict, catalog):
    from .web_data import create_general, create_skill

    if not isinstance(proposal, dict):
        raise AIImportError("导入提案格式错误")
    if proposal.get("kind") == "general":
        return create_general(
            {
                "destination": proposal["destination"],
                "general": proposal.get("general"),
                "general_config": proposal.get("general_config"),
            },
            catalog=catalog,
        )
    if proposal.get("kind") == "skill":
        return create_skill(
            {
                "destination": proposal["destination"],
                "skill": proposal.get("skill"),
                "skill_config": proposal.get("skill_config"),
            },
            catalog=catalog,
        )
    raise AIImportError("导入提案类型错误")




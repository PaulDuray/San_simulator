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
# v5.39：解析失败自动重试的次数与重试提示（网络错误不重试）。
PARSE_RETRY_LIMIT = 2
# v5.39a：/api/ai/chat 的单次请求超时。实测复杂提案一次输出近 2 万 token、
# 单请求约 66 秒（clarify 也要 50 秒），90 秒缺省偏紧——聊天放宽到 240 秒；
# test_connection / OCR 等其它调用维持 _post_json 的 90 秒缺省不变。
CHAT_TIMEOUT_SECONDS = 240.0
PARSE_RETRY_MESSAGE = (
    "你上一次的回复不是合法的 JSON 提案，请只输出一个 JSON 对象，"
    "不要任何其它文字"
)
# v5.39d：战法提案写入前校验不通过时，自动把问题列表发回让 AI 修正一次
#（只做一次；只管数据校验问题，不管冒烟 / 测试实跑）。
AUTO_FIX_MESSAGE = (
    "你上一次的提案未通过写入前校验，问题如下：{problems}。"
    "请修正后重新输出完整 JSON 提案（只输出一个 JSON 对象，"
    "保留 breakdown 与 test_file，test_file 里的 SKILL_ID 与 skill.id 一致）。"
)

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


def _system_prompt(catalog, user_text: str = "") -> str:
    """系统提示词（v5.39 起由战法制作 skill 的文件组装，单一事实源）。

    组装逻辑见 :mod:`battle_arena.skill_pipeline`；``user_text`` 用于
    按关键词路由命中的指南章节（用户最后一条消息）。
    """

    from . import skill_pipeline

    return skill_pipeline.build_system_prompt(
        _catalog_summary(catalog),
        user_text,
        tag_vocabulary=skill_pipeline.tag_vocabulary(catalog),
    )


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


_BREAKDOWN_FIELDS = ("text", "timing", "target", "formula", "doubt")


def _normalize_breakdown(raw: Any) -> list[dict] | None:
    """把 AI 输出的 breakdown 数组规范成五个字符串字段；非法时返回 None。"""

    if not isinstance(raw, list):
        return None
    rows: list[dict] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        row = {
            field: str(item.get(field) or "").strip()
            for field in _BREAKDOWN_FIELDS
        }
        if any(row.values()):
            rows.append(row)
    return rows or None


def _normalize_test_file(raw: Any) -> dict | None:
    """把 AI 输出的 test_file 规范成 {filename, content}；非法时返回 None。"""

    if not isinstance(raw, dict):
        return None
    filename = str(raw.get("filename") or "").strip()
    content = str(raw.get("content") or "")
    if not filename or not content.strip():
        return None
    return {"filename": filename, "content": content}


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
    breakdown = _normalize_breakdown(parsed.get("breakdown"))
    if breakdown is not None:
        proposal["breakdown"] = breakdown
    test_file = _normalize_test_file(parsed.get("test_file"))
    if test_file is not None:
        proposal["test_file"] = test_file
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
    from . import skill_pipeline

    conversation = [
        {"role": "system", "content": _system_prompt(catalog, user_text=last_user)}
    ] + cleaned
    usage_total = {"input": 0, "output": 0, "total": 0}
    retries = 0
    auto_fix: dict | None = None
    while True:
        response = _post_json(
            _chat_url(model["base_url"]),
            model["api_key"],
            {
                "model": model["model"],
                "messages": conversation,
                "temperature": 0,
            },
            timeout=CHAT_TIMEOUT_SECONDS,
        )
        text = _message_content(response)
        usage = _response_usage(response)
        if usage:
            usage_total = {
                key: usage_total[key] + usage[key] for key in usage_total
            }
        try:
            result = parse_ai_response(text)
        except AIImportError:
            # 网络错误在 _post_json 已经抛出，不会走到这里；这里只重试
            # 「模型回了但回得不可解析 / 缺必要对象」的情况。
            retries += 1
            if retries > PARSE_RETRY_LIMIT:
                raise AIImportError(
                    f"AI 没有返回可解析的 JSON 提案（已自动重试 "
                    f"{PARSE_RETRY_LIMIT} 次），未写入任何数据。"
                    f"AI 原文开头：{text[:500]}"
                ) from None
            conversation = conversation + [
                {"role": "assistant", "content": text[:4000]},
                {"role": "user", "content": PARSE_RETRY_MESSAGE},
            ]
            continue
        if (
            result.get("action") == "create"
            and result.get("kind") == "skill"
            and auto_fix is None
        ):
            problems = skill_pipeline.skill_proposal_problems(result)
            if problems:
                # 数据校验不通过：自动把问题发回让 AI 修正一次（仅一次）。
                auto_fix = {"attempted": True, "before": problems}
                conversation = conversation + [
                    {"role": "assistant", "content": text[:4000]},
                    {
                        "role": "user",
                        "content": AUTO_FIX_MESSAGE.format(
                            problems="；".join(problems)
                        ),
                    },
                ]
                continue
        if auto_fix is not None and "after" not in auto_fix:
            # 修正轮的结果无论是否通过都返回（只做一次）。
            auto_fix["after"] = (
                skill_pipeline.skill_proposal_problems(result)
                if result.get("action") == "create"
                and result.get("kind") == "skill"
                else []
            )
            if isinstance(result, dict):
                result["auto_fix"] = dict(auto_fix)
        return {
            "raw": text,
            "result": result,
            "usage": usage_total if usage else None,
            "retries": retries,
            "prompt_degraded": skill_pipeline.skill_maker_dir() is None,
            "auto_fix": (result or {}).get("auto_fix")
            if isinstance(result, dict) else None,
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


def _load_proposal(token: str) -> tuple[str, dict]:
    if not isinstance(token, str) or not token.strip():
        raise AIImportError("缺少导入提案编号")
    key = token.strip()
    with _PROPOSAL_LOCK:
        item = _PROPOSALS.get(key)
    if item is None:
        raise AIImportError("导入提案不存在或已过期，请重新生成")
    created, proposal = item
    if time.time() - created > PROPOSAL_TTL_SECONDS:
        with _PROPOSAL_LOCK:
            _PROPOSALS.pop(key, None)
        raise AIImportError("导入提案已过期，请重新生成")
    return key, proposal


def peek_proposal(token: str) -> dict:
    """读取提案但不移除（冒烟 / 测试实跑要反复使用同一提案）。"""

    _, proposal = _load_proposal(token)
    return proposal


def update_proposal(token: str, proposal: dict) -> None:
    """原位更新已存储的提案（记录冒烟 / 测试实跑结果）；TTL 不变。"""

    key, _ = _load_proposal(token)
    with _PROPOSAL_LOCK:
        created, _current = _PROPOSALS[key]
        _PROPOSALS[key] = (created, proposal)


def reinsert_proposal(token: str, proposal: dict) -> None:
    """把已 pop 的提案按原编号放回（导入被校验 / 门禁拒绝时保住提案）。"""

    if not isinstance(token, str) or not token.strip():
        return
    now = time.time()
    with _PROPOSAL_LOCK:
        _PROPOSALS[token.strip()] = (now, proposal)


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




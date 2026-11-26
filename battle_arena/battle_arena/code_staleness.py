# -*- coding:utf-8 -*-
"""后端代码过期检测（2026-11-26）。

网页服务为让手改数据即时生效，每次请求都重读 ``data/``，但 **Python 代码
只在进程启动时加载一次**——后端代码更新后旧进程仍在运行，遇到新代码写入
数据里的新键会报出看似配置错误的"未知字段"类错误（2026-11-25 用户实测：
服务 21:25 启动，23:07 新增条件 ``round_step``，网页端报"未知条件字段"）。

本模块在进程导入时记录加载时间，扫描框架层与引擎层的 ``.py`` 文件修改
时间，供接口把"代码过期"并入错误提示、 health 接口暴露 ``code_stale``。
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

# 进程加载本模块的时间（≈服务启动时间；任何 .py 的修改晚于它即视为过期）。
LOADED_AT: float = time.time()
LOADED_AT_TEXT: str = datetime.fromtimestamp(LOADED_AT).strftime("%H:%M")

# 扫描根目录：框架层 + 引擎层（相对项目根 battle_arena/）。
_SCAN_ROOTS = ("battle_arena", "sgs_v2")
# 展示时最多列出的文件名数。
MAX_LISTED = 4


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def code_roots() -> tuple[Path, ...]:
    """参与过期扫描的代码目录。"""

    root = _project_root()
    return tuple(root / name for name in _SCAN_ROOTS)


def stale_code_files(*, loaded_at: float | None = None) -> list[Path]:
    """返回加载之后被修改的后端代码文件（修改时间晚于 loaded_at）。"""

    threshold = LOADED_AT if loaded_at is None else loaded_at
    stale: list[Path] = []
    for root in code_roots():
        if not root.is_dir():
            continue
        for path in root.rglob("*.py"):
            parts = path.parts
            if "__pycache__" in parts:
                continue
            try:
                if path.stat().st_mtime > threshold:
                    stale.append(path)
            except OSError:
                continue
    return stale


def staleness_payload() -> dict | None:
    """代码过期时返回并入错误响应的提示字段；未过期返回 None。"""

    stale = stale_code_files()
    if not stale:
        return None
    names = [path.name for path in stale]
    listed = "、".join(sorted(set(names))[:MAX_LISTED])
    extra = "" if len(names) <= MAX_LISTED else f" 等 {len(names)} 个文件"
    return {
        "stale": True,
        "stale_files": sorted(set(names)),
        "server_started_at": LOADED_AT_TEXT,
        "hint": (
            f"⚠ 网页服务于 {LOADED_AT_TEXT} 启动，之后后端代码有更新"
            f"（{listed}{extra}），当前进程仍运行旧代码；"
            "请重启网页服务（start.bat）后重试。"
        ),
    }


def append_staleness(message: str) -> str:
    """把过期提示追加到错误文本后面（未过期时原样返回）。"""

    payload = staleness_payload()
    if payload is None:
        return message
    return f"{message}\n{payload['hint']}"

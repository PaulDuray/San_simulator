# -*- coding:utf-8 -*-
"""APK 壳 loader（v4.99 计划 §2.2）：挂载 filesDir/code 并启动网页服务。

由 MainActivity 在专用 HandlerThread 里调用 ``start(code_path, port)``；
``serve_forever`` 阻塞该线程即专职服务。返回值：0 正常退出，非 0 启动失败
（Kotlin 侧据此走 rollback_if_broken + 重试）。
"""

from __future__ import annotations

import os
import sys
import types


def start(code_path: str, port: int = 8000) -> int:
    code_path = os.path.abspath(code_path)
    sys.path.insert(0, code_path)
    os.chdir(code_path)
    # Android 上没有注册浏览器，webbrowser.open 会抛 webbrowser.Error——
    # 预置哑实现兜底，任何代码路径触发 open_browser=True 也不崩。
    sys.modules.setdefault(
        "webbrowser", types.SimpleNamespace(open=lambda *a, **k: False)
    )
    from battle_arena.web_server import serve

    return int(serve("127.0.0.1", port, open_browser=False))

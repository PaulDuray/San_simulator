# -*- coding:utf-8 -*-
"""网页服务守护模式（``python -m battle_arena web --reload``，2026-11-26）。

后端 Python 代码只在进程启动时加载一次（数据文件本就每次请求重读），改完
代码必须手动重启——用户实测曾因此网页端报出"未知条件字段"类伪配置错误。
守护模式由本模块作为**父进程**启动服务子进程，每秒扫描框架层与引擎层的
``.py`` 修改时间，发现更新就重启子进程（重启瞬间进行中的请求会失败一次，
页面重试即可）。

- 子进程退出（端口占用等启动失败）时父进程按原退出码退出，不循环重启；
- Ctrl+C 时先停子进程再退出。
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

# 扫描根目录（相对项目根 battle_arena/）：与 code_staleness 保持一致。
_SCAN_ROOTS = ("battle_arena", "sgs_v2")
# 轮询间隔（秒）。
_POLL_SECONDS = 1.0
# 子进程停止后的端口释放宽限（秒）。
_RESTART_GRACE_SECONDS = 0.6


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def scan_snapshots(roots: tuple[Path, ...] | None = None) -> dict[str, float]:
    """收集代码文件的修改时间快照：``{路径: mtime}``。"""

    root = _project_root()
    roots = roots if roots is not None else tuple(root / name for name in _SCAN_ROOTS)
    snapshots: dict[str, float] = {}
    for directory in roots:
        if not directory.is_dir():
            continue
        for path in directory.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            try:
                snapshots[str(path)] = path.stat().st_mtime
            except OSError:
                continue
    return snapshots


def changed_files(before: dict[str, float], after: dict[str, float]) -> list[str]:
    """对比两个快照，返回新增 / 修改 / 删除的文件路径列表。"""

    changed = [
        path
        for path, mtime in after.items()
        if before.get(path) != mtime
    ]
    changed.extend(path for path in before if path not in after)
    return sorted(changed)


def run_with_reload(*, host: str, port: int, open_browser: bool = False) -> int:
    python = sys.executable
    child_args = [
        python, "-m", "battle_arena", "web",
        "--host", host, "--port", str(port),
    ]
    if open_browser:
        # 只在第一次启动时打开浏览器，重启不再弹页。
        child_args.append("--open")

    snapshots = scan_snapshots()
    print(
        f"守护模式：扫描 {len(snapshots)} 个后端代码文件，"
        f"每 {_POLL_SECONDS:g} 秒检查一次更新；Ctrl+C 停止。"
    )

    def spawn() -> subprocess.Popen:
        return subprocess.Popen(child_args, cwd=str(_project_root()))

    process = spawn()
    try:
        while True:
            time.sleep(_POLL_SECONDS)
            current = scan_snapshots()
            changed = changed_files(snapshots, current)
            if not changed:
                if process.poll() is not None:
                    # 子进程自行退出（启动失败 / Ctrl+C 传到子进程等）。
                    return process.returncode
                continue
            names = "、".join(Path(path).name for path in changed[:4])
            extra = "" if len(changed) <= 4 else f" 等 {len(changed)} 个文件"
            print(f"检测到后端代码更新（{names}{extra}），正在重启网页服务……")
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            time.sleep(_RESTART_GRACE_SECONDS)
            snapshots = current
            process = spawn()
            print("网页服务已重启。")
    except KeyboardInterrupt:
        print("\n正在停止网页端……")
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        return 0

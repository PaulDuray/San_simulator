# -*- coding:utf-8 -*-
"""网页服务守护模式（``python -m battle_arena web --reload``，2026-11-26）。

后端 Python 代码只在进程启动时加载一次（数据文件本就每次请求重读），改完
代码必须手动重启——用户实测曾因此网页端报出"未知条件字段"类伪配置错误。
守护模式由本模块作为**父进程**启动服务子进程，每秒扫描框架层与引擎层的
``.py`` 修改时间，发现更新就重启子进程（重启瞬间进行中的请求会失败一次，
页面重试即可）。

- 子进程**启动失败**（多半是刚保存的代码有语法错误 / 导入失败）时父进程
  保持守护，打印提示，等下一次代码更新后自动重启（2026-11-26）；
- 子进程正常运行后退出时，父进程按原退出码返回（与无守护时一致）；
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
# 子进程启动观察期（秒）：观察期内非零退出视为"启动失败"，父进程保持守护；
# 观察期之后退出（含被外部结束）则按原退出码返回，与无守护时一致。
_STARTUP_WINDOW_SECONDS = 8.0
# "子进程启动失败、等待下一次代码更新"的占位（不是 Popen 对象）。
_FAILED = object()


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


def run_with_reload(
    *, host: str, port: int | None = None, open_browser: bool = False
) -> int:
    python = sys.executable
    child_args = [
        python, "-m", "battle_arena", "web",
        "--host", host,
    ]
    if port is not None:
        # None（缺省）不传 --port：子进程内按项目实例端口段自动选择；
        # 守护重启沿用同一进程树逻辑，段内逐端口重试（子进程自行 resolve）。
        child_args += ["--port", str(port)]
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
    spawned_at = time.monotonic()
    try:
        while True:
            time.sleep(_POLL_SECONDS)
            current = scan_snapshots()
            changed = changed_files(snapshots, current)
            if not changed:
                if process is not _FAILED and process.poll() is not None:
                    if (
                        process.returncode != 0
                        and time.monotonic() - spawned_at < _STARTUP_WINDOW_SECONDS
                    ):
                        # 启动失败（多半是刚保存的代码有语法错误 / 导入失败）：
                        # 保持守护，等下一次代码更新后自动重试，而不是整个退出。
                        print(
                            "网页服务启动失败（退出码 "
                            f"{process.returncode}）——修复代码后将自动重启。"
                        )
                        process = _FAILED
                    else:
                        # 正常运行后自行退出：按原退出码返回。
                        return process.returncode
                continue
            names = "、".join(Path(path).name for path in changed[:4])
            extra = "" if len(changed) <= 4 else f" 等 {len(changed)} 个文件"
            print(f"检测到后端代码更新（{names}{extra}），正在重启网页服务……")
            if process is not _FAILED:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                time.sleep(_RESTART_GRACE_SECONDS)
            snapshots = current
            process = spawn()
            spawned_at = time.monotonic()
            print("网页服务已重启。")
    except KeyboardInterrupt:
        print("\n正在停止网页端……")
        if process is not _FAILED:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        return 0

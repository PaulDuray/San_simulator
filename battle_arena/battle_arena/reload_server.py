# -*- coding:utf-8 -*-
"""网页服务守护模式（``python -m battle_arena web --reload``，2026-11-26）。

后端 Python 代码只在进程启动时加载一次（数据文件本就每次请求重读），改完
代码必须手动重启——用户实测曾因此网页端报出"未知条件字段"类伪配置错误。
守护模式由本模块作为**父进程**启动服务子进程，每秒扫描框架层与引擎层的
``.py`` 与前端 ``web/`` 的 js/css/html 修改时间，发现更新就重启子进程
（重启瞬间进行中的请求会失败一次，页面重试即可）。

- 子进程**启动失败**（多半是刚保存的代码有语法错误 / 导入失败）时父进程
  保持守护，打印提示，等下一次代码更新后自动重启（2026-11-26）；
- 子进程正常运行后退出时，父进程按原退出码返回（与无守护时一致）；
- Ctrl+C 时先停子进程再退出。
- v5.17：``--open`` 只在第一次启动时打开浏览器，重启不再弹新页面；子进程
  带环境标记 ``BATTLE_ARENA_WEB_DAEMON=1``，health 接口据此暴露守护模式，
  已打开的页面轮询检测到进程重启后**原地静默刷新**（布阵快照保留，
  见 ``web/app.js`` 的守护刷新监听）。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

# 扫描根目录（相对项目根 battle_arena/）：与 code_staleness 保持一致。
_SCAN_ROOTS = ("battle_arena", "sgs_v2")
# 前端文件（v5.17）：守护同样监控 web/ 的 js/css/html——前端更新也触发
# 重启，已打开的页面随后原地刷新拿到新代码（code_staleness 的过期扫描
# 仍只看 .py：前端文件本就每次请求重读，不存在进程内过期）。
_FRONTEND_ROOT = ("battle_arena", "web")
_FRONTEND_PATTERNS = ("*.js", "*.css", "*.html")
# 轮询间隔（秒）。
_POLL_SECONDS = 1.0
# 子进程停止后的端口释放宽限（秒）。
_RESTART_GRACE_SECONDS = 0.6
# 子进程启动观察期（秒）：观察期内非零退出视为"启动失败"，父进程保持守护；
# 观察期之后退出（含被外部结束）则按原退出码返回，与无守护时一致。
_STARTUP_WINDOW_SECONDS = 8.0
# "子进程启动失败、等待下一次代码更新"的占位（不是 Popen 对象）。
_FAILED = object()
# v5.19 更新握手 flag（放仓库根，.gitignore 已忽略）：
# - update_hold.flag：在线更新进行中——本轮跳过变更比对、不刷新基线快照
#   （换码一落地 watched 文件 mtime 即变，立刻 terminate 会打断本地数据回填）；
# - update_restart.flag：更新成功——删除并强制重启一次（即使 watched 文件
#   没变，数据/配置类更新也生效）。
_HOLD_FLAG = "update_hold.flag"
_RESTART_FLAG = "update_restart.flag"


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _flag_path(name: str) -> Path:
    return _project_root().parent / name


def _scan_directory(
    directory: Path, patterns: tuple[str, ...]
) -> dict[str, float]:
    """按扩展名模式收集一个目录的 ``{路径: mtime}``（跳过 __pycache__）。"""

    snapshots: dict[str, float] = {}
    if not directory.is_dir():
        return snapshots
    for pattern in patterns:
        for path in directory.rglob(pattern):
            if "__pycache__" in path.parts:
                continue
            try:
                snapshots[str(path)] = path.stat().st_mtime
            except OSError:
                continue
    return snapshots


def scan_snapshots(roots: tuple[Path, ...] | None = None) -> dict[str, float]:
    """收集代码文件的修改时间快照：``{路径: mtime}``。

    缺省（roots 为 None）扫描后端 ``.py`` 与前端 ``web/`` 文件；显式传
    roots 的调用方（测试）只扫给定目录的 ``.py``。
    """

    root = _project_root()
    if roots is not None:
        snapshots: dict[str, float] = {}
        for directory in roots:
            snapshots.update(_scan_directory(directory, ("*.py",)))
        return snapshots
    snapshots = {}
    for name in _SCAN_ROOTS:
        snapshots.update(_scan_directory(root / name, ("*.py",)))
    snapshots.update(
        _scan_directory(root.joinpath(*_FRONTEND_ROOT), _FRONTEND_PATTERNS)
    )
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
    # 子进程带守护标记（v5.17）：health 接口暴露 daemon，前端据此轮询，
    # 进程重启后已打开的页面原地静默刷新——不再新开页面。
    child_env = {**os.environ, "BATTLE_ARENA_WEB_DAEMON": "1"}

    snapshots = scan_snapshots()
    # v5.19：清掉上次异常退出可能残留的握手 flag。
    for name in (_HOLD_FLAG, _RESTART_FLAG):
        _flag_path(name).unlink(missing_ok=True)
    hold_notice_shown = False
    print(
        f"守护模式：扫描 {len(snapshots)} 个后端 / 前端代码文件，"
        f"每 {_POLL_SECONDS:g} 秒检查一次更新；Ctrl+C 停止。"
    )

    def spawn(*, open_browser_once: bool = False) -> subprocess.Popen:
        # --open 只在第一次启动时打开浏览器；重启不弹新页面，由已打开的
        # 页面检测到进程重启后原地刷新（v5.17 修复：此前 --open 固定拼在
        # child_args 里，每次重启都会再开一个页面并抢前台）。
        args = child_args + (["--open"] if open_browser_once else [])
        return subprocess.Popen(args, cwd=str(_project_root()), env=child_env)

    process = spawn(open_browser_once=open_browser)
    spawned_at = time.monotonic()
    try:
        while True:
            time.sleep(_POLL_SECONDS)
            # v5.19 更新握手：hold 期间不打断（换码 + 本地数据回填进行中）；
            # restart flag 请求强制重启。hold 存在但子进程已死视为残留，
            # 清掉走正常逻辑。
            holding = _flag_path(_HOLD_FLAG).exists()
            if holding and process is not _FAILED and process.poll() is None:
                if not hold_notice_shown:
                    print("在线更新进行中，暂缓重启……")
                    hold_notice_shown = True
                continue
            hold_notice_shown = False
            if holding:
                _flag_path(_HOLD_FLAG).unlink(missing_ok=True)
            if _flag_path(_RESTART_FLAG).exists():
                _flag_path(_RESTART_FLAG).unlink(missing_ok=True)
                if process is not _FAILED:
                    print("在线更新完成，正在重启网页服务……")
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                    time.sleep(_RESTART_GRACE_SECONDS)
                snapshots = scan_snapshots()
                process = spawn()
                spawned_at = time.monotonic()
                print("网页服务已重启（在线更新完成），已打开的页面将自动刷新。")
                continue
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
            print(f"检测到代码更新（{names}{extra}），正在重启网页服务……")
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
            print("网页服务已重启，已打开的页面将自动刷新。")
    except KeyboardInterrupt:
        print("\n正在停止网页端……")
        if process is not _FAILED:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        return 0

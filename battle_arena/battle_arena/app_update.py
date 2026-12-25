# -*- coding:utf-8 -*-
"""APK 壳的代码热更新（v4.99 计划 §2.3；PC 与手机共用，纯标准库）。

管线：下载/接收 zip → 解压到 staging → 静态校验 → 现 ``code/`` 改名
``code_backup/`` → staging 上位 → 回填保护清单 → 写 ``version.json``。

保护清单（v4.98 分离的直接收益）：
- ``data/general_data.json`` / ``.ai_settings.json``：整文件保留本地版；
- ``data/立绘/`` 与 ``data/music/``（v5.08 统一共享语义）：合并不删除——
  backup 里有而新树没有的文件拷回（本地独有的立绘/音频不丢），新树同名
  文件一律 zip 版优先（PC 更新的 tracked 素材能同步到各端）。

启动失败的兜底是 :func:`rollback_if_broken`（Kotlin 侧 serve 异常时调用后重试）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from .team_data import (
    TeamDataError,
    load_document,
    merge_team_documents,
    write_document,
)

PROTECTED_FILES = (
    "data/general_data.json",
    ".ai_settings.json",
    # v5.22：拓印库纯本地数据（git 不再跟踪、更新包不再携带）——整文件保留
    # 本地版，防止过渡期旧 zip 里的空库覆盖本地拓印。
    "data/tuo_skills.json",
    "data/tuo_skill_config.json",
    # 播放列表是本机配置：音乐文件仍共享，列表引用整文件保留。
    "data/playlists.json",
    # v5.33：装备库纯本地数据（git 不跟踪、更新保留）——装备实例 / 锻造位
    # 只存本机，防止更新包里的空库覆盖本地装备。
    "data/equipment_data.json",
    # 双渠道更新的本机选择：不进 Git，也不能被更新包覆盖。
    "data/update_channel.json",
)
MERGE_DIRS = ("data/立绘", "data/music")
VERSION_FILE = "version.json"
UPDATE_CHANNEL_FILE = "data/update_channel.json"
STAGING_NAME = "code_staging"
BACKUP_NAME = "code_backup"
DEFAULT_REPO = "PaulDuray/San_simulator"
DEFAULT_BRANCH = "main"
GITEE_REPO = "paul-duray/San_simulator"
UPDATE_CHANNELS = ("github", "gitee")
_UPDATE_CHANNEL_LOCK = threading.Lock()


class UpdateError(Exception):
    """更新失败（message 面向用户展示）。"""


def read_update_channel(code_root: str | Path) -> str:
    """读取本机更新渠道；无记录或记录损坏时保持旧 ``auto`` 行为。"""

    path = Path(code_root) / UPDATE_CHANNEL_FILE
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "auto"
    if not isinstance(value, dict):
        return "auto"
    channel = value.get("channel")
    if not isinstance(channel, str):
        return "auto"
    channel = channel.strip().lower()
    return channel if channel in UPDATE_CHANNELS else "auto"


def write_update_channel(code_root: str | Path, channel: Any) -> str:
    """校验并原子写入本机更新渠道，只允许 ``github`` / ``gitee``。"""

    if not isinstance(channel, str):
        raise ValueError("更新渠道仅支持 github 或 gitee")
    channel = channel.strip().lower()
    if channel not in UPDATE_CHANNELS:
        raise ValueError("更新渠道仅支持 github 或 gitee")
    path = Path(code_root) / UPDATE_CHANNEL_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with _UPDATE_CHANNEL_LOCK:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as fh:
                temporary = Path(fh.name)
                json.dump({"channel": channel}, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(temporary, path)
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
    return channel


def _validate_update_channel(channel: Any) -> str:
    if channel is None:
        return "auto"
    if not isinstance(channel, str):
        raise UpdateError("更新渠道仅支持 auto、github 或 gitee")
    channel = channel.strip().lower()
    if channel not in ("auto", *UPDATE_CHANNELS):
        raise UpdateError("更新渠道仅支持 auto、github 或 gitee")
    return channel


def resolve_update_channel(
    code_root: str | Path, channel: str | None = None
) -> str:
    """显式参数优先；缺省读本机记录，无记录返回 ``auto``。"""

    if channel is None:
        return read_update_channel(code_root)
    return _validate_update_channel(channel)


def read_version(code_root: str | Path) -> dict[str, Any]:
    """读当前版本信息；无 version.json（首发快照）返回空映射。"""

    path = Path(code_root) / VERSION_FILE
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _direct_opener() -> urllib.request.OpenerDirector:
    """v5.05：禁 HTTP 层代理的 opener（errno 111「立刻 refused」多因读到
    失效代理端口；VPN 全局/TUN 模式在网络层不受此影响）。"""

    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _http_any(url: str, timeout: float = 8.0) -> Any:
    request = urllib.request.Request(
        url, headers={"User-Agent": "sanarena-updater"}
    )
    with _direct_opener().open(request, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_json(url: str, timeout: float = 8.0) -> dict:
    value = _http_any(url, timeout)
    return value if isinstance(value, dict) else {}


def probe(
    url: str,
    timeout: float = 4.0,
    *,
    user_agent: str = "sanarena-updater",
    get_first: bool = False,
) -> dict[str, Any]:
    """轻量连通性探测：HEAD 优先、405 时退 GET。返回 ok/latency_ms/error。

    v5.05b：HTTP 404 也算**不可达**（更新语境里 404 = 仓库/分支/包不存在，
    与断网同样阻断更新）；4xx/5xx 一律失败并带状态码。
    v5.22：``user_agent`` / ``get_first``——Gitee 归档入口按 UA 白名单放行
    签名 CDN（须 curl 类 UA），且其 API 对 HEAD 返回 401（须 GET 优先）。
    """

    started = time.monotonic()
    methods = ("GET", "HEAD") if get_first else ("HEAD", "GET")
    for method in methods:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": user_agent},
            method=method,
        )
        try:
            with _direct_opener().open(request, timeout=timeout) as resp:
                resp.read(1)
            return {
                "ok": True,
                "latency_ms": int((time.monotonic() - started) * 1000),
                "error": "",
            }
        except urllib.error.HTTPError as exc:
            if exc.code == 405:
                # 端点不吃当前方法（Gitee API 对 HEAD 401、tags 页对 GET 405），
                # 换下一个方法重试。
                continue
            hint = "（资源不存在：仓库/分支名不对、仓库为私有或为空）" if exc.code == 404 else ""
            return {
                "ok": False,
                "latency_ms": int((time.monotonic() - started) * 1000),
                "error": f"HTTP {exc.code}{hint}",
            }
        except Exception as exc:  # noqa: BLE001 - 探测的任何失败都算结果
            return {"ok": False, "latency_ms": -1, "error": _friendly_error(exc)}
    return {"ok": False, "latency_ms": -1, "error": "探测失败"}


def ping_github(timeout: float = 4.0) -> dict[str, Any]:
    """探测在线更新实际依赖的两个 URL（与更新请求同构，404 即暴露）。"""

    return {
        "api": probe(
            f"https://api.github.com/repos/{DEFAULT_REPO}/commits/"
            f"{DEFAULT_BRANCH}",
            timeout,
        ),
        "codeload": probe(
            f"https://codeload.github.com/{DEFAULT_REPO}/zip/refs/heads/"
            f"{DEFAULT_BRANCH}",
            timeout,
        ),
    }


def ping_gitee(timeout: float = 4.0) -> dict[str, Any]:
    """Gitee 仓库 API 与标签归档通道的独立连通性测试。

    - api：仓库元数据（Gitee API 对 HEAD 一律 401，须 GET 优先）；
    - archive：标签列表页——与标签归档入口同主机同 CDN 前置，可达即代表
      归档通道可用（归档入口按 UA 白名单放行，故统一 curl 类 UA）。
    """

    if not GITEE_REPO:
        return {}
    return {
        "api": probe(
            f"https://gitee.com/api/v5/repos/{GITEE_REPO}",
            timeout,
            user_agent=_DOWNLOAD_UA,
            get_first=True,
        ),
        "archive": probe(
            f"https://gitee.com/{GITEE_REPO}/tags",
            timeout,
            user_agent=_DOWNLOAD_UA,
            get_first=True,
        ),
    }


def _friendly_error(exc: Exception) -> str:
    """网络错误转用户可读文案（保留原始信息一起返回）。"""

    text = str(exc) or exc.__class__.__name__
    errno = getattr(exc, "errno", None) or (
        exc.args[0] if exc.args and isinstance(exc.args[0], int) else None
    )
    if errno == 103:
        return (
            f"连接被中断（errno 103）：网络不稳定或系统限制了本应用的后台联网"
            f"——请确认系统已允许本应用后台运行（手机管家 → 应用启动管理 / "
            f"后台活动），或回到前台重试。[{text}]"
        )
    if errno == 111:
        return (
            f"连接被拒绝（errno 111）：已强制直连仍被拒，疑似代理/VPN 拦截，"
            f"请检查网络工具配置。[{text}]"
        )
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if getattr(reason, "errno", None) in (103, 111):
            return _friendly_error(reason)
    return text


def check_github(
    repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH
) -> dict[str, str]:
    """查询远端最新 commit（公开仓库，无需 token）。"""

    url = f"https://api.github.com/repos/{repo}/commits/{branch}"
    try:
        data = _http_json(url)
    except urllib.error.HTTPError as exc:
        hint = (
            "（仓库不存在、为私有或还没有该分支——请确认仓库 Public 且已 push）"
            if exc.code == 404
            else ""
        )
        raise UpdateError(f"查询远端版本失败：HTTP {exc.code}{hint}\n[{url}]") from exc
    commit = data.get("commit") or {}
    message_full = str(commit.get("message") or "")
    return {
        "sha": str(data.get("sha") or ""),
        "date": str((commit.get("committer") or {}).get("date") or ""),
        "message": message_full.splitlines()[0][:120] if message_full else "",
        "message_full": message_full,
    }


def _gitee_commits_url(repo: str, ref: str, per_page: int) -> str:
    return (
        f"https://gitee.com/api/v5/repos/{repo}/commits"
        f"?sha={ref}&per_page={per_page}"
    )


def check_gitee(
    repo: str = GITEE_REPO, branch: str = DEFAULT_BRANCH
) -> dict[str, str]:
    """用 Gitee commits API 查询镜像分支头，不接触 GitHub。"""

    url = _gitee_commits_url(repo, branch, 1)
    try:
        data = _http_any(url)
    except urllib.error.HTTPError as exc:
        raise UpdateError(
            f"查询 Gitee 远端版本失败：HTTP {exc.code}\n[{url}]"
        ) from exc
    entry = _commit_entry(data[0]) if isinstance(data, list) and data else None
    if not entry or not entry["sha"]:
        raise UpdateError(
            "查询 Gitee 远端版本失败：镜像仓库没有该分支提交，可能尚未同步"
        )
    message_full = entry["message"]
    return {
        "sha": entry["sha"],
        "date": entry["date"],
        "message": message_full.splitlines()[0][:120] if message_full else "",
        "message_full": message_full,
    }


def _local_commit(code_root: Path) -> str:
    """本地已装版本的 commit（小写十六进制，可能为 7/12/40 位）。

    version.json 优先（GitHub 更新后记 12 位、APK 首发快照记 7 位）；开发树
    没有 version.json 时回退读仓库 git HEAD（40 位）——手机/克隆没有 .git，
    回退自然为空。
    """

    commit = str(read_version(code_root).get("commit") or "").strip().lower()
    if commit:
        return commit
    if not (code_root.parent / ".git").exists():
        return ""
    try:
        out = subprocess.run(
            ["git", "-C", str(code_root.parent), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip().lower() if out.returncode == 0 else ""


def _up_to_date(code_root: Path, remote_sha: str) -> bool:
    """v5.07：本地是否已是远端版本（commit 前缀匹配，兼容 7/12/40 位长度）。

    开发树（git HEAD 回退）额外认「本地领先远端」——远端是本地祖先时更新
    只会把工作区倒灌回旧码，同样视为无需更新。
    """

    remote = (remote_sha or "").strip().lower()
    if not remote:
        return False
    local = _local_commit(code_root)
    if not local:
        return False
    if remote.startswith(local):
        return True
    if (code_root.parent / ".git").exists():
        try:
            out = subprocess.run(
                [
                    "git",
                    "-C",
                    str(code_root.parent),
                    "merge-base",
                    "--is-ancestor",
                    remote,
                    "HEAD",
                ],
                capture_output=True,
                timeout=5,
            )
            return out.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
    return False


# ----------------------------------------------------- v5.19：版本号与更新说明
# 版本号来源与 Actions（update-package.yml）一致：提交说明里第一个
# ``v数字.数字``（忽略大小写）；纯素材 / 文档提交沿用最近版本化祖先。
# 更新货币仍是 commit SHA（v5.07），版本号只做展示。

_VERSION_RE = re.compile(r"v(\d+)\.(\d+)", re.IGNORECASE)
_COMMIT_TYPE_RE = re.compile(
    r"^(?:feat|fix|chore|docs|refactor|test|perf|build|ci|style|revert)"
    r"(?:\([^)]*\))?!?:\s*",
    re.IGNORECASE,
)


def release_from_message(message: str) -> dict[str, str] | None:
    """从提交说明提取版本号与单行更新说明；无 ``v数字.数字`` 返回 None。"""

    match = _VERSION_RE.search(message or "")
    if not match:
        return None
    return {
        "version": f"V{match.group(1)}.{match.group(2)}",
        "notes": clean_release_notes(message),
    }


def clean_release_notes(message: str) -> str:
    """提交说明 → 单行展示说明：折叠空白、去提交类型前缀与开头版本号。"""

    text = " ".join(str(message or "").split()).strip()
    text = _COMMIT_TYPE_RE.sub("", text, count=1)
    match = _VERSION_RE.match(text)
    if match:
        stripped = text[match.end():].lstrip(" ：:，,、—–-·")
        if stripped:
            text = stripped
    return text


def _commit_entry(item: Any) -> dict[str, str] | None:
    """commits 列表项 → {sha/date/message}；形状不对返回 None。"""

    if not isinstance(item, dict):
        return None
    commit = item.get("commit") or {}
    message = str(commit.get("message") or "")
    return {
        "sha": str(item.get("sha") or ""),
        "date": str((commit.get("committer") or {}).get("date") or ""),
        "message": message,
    }


def _versioned_from_listing(data: Any) -> dict[str, str] | None:
    """提交列表（新→旧）里最近的版本化提交 → release 字典。"""

    if not isinstance(data, list):
        return None
    for item in data:
        entry = _commit_entry(item)
        if not entry:
            continue
        release = release_from_message(entry["message"])
        if release:
            return {"sha": entry["sha"], "date": entry["date"], **release}
    return None


def resolve_remote_release(
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    *,
    channel: str | None = None,
) -> dict[str, str]:
    """按渠道解析远端 head 与最近 30 条内的版本化祖先。

    GitHub 保留 latest Release 兜底；Gitee 失败只留空版本号，绝不调用
    GitHub Release 或其他 GitHub URL。``auto`` 的版本检查沿用旧 GitHub 行为。
    """

    channel = _validate_update_channel(channel)
    use_gitee = channel == "gitee"
    head = (
        check_gitee(GITEE_REPO, branch)
        if use_gitee
        else check_github(repo, branch)
    )
    result: dict[str, str] = {
        "sha": head["sha"],
        "date": head["date"],
        "version": "",
        "notes": "",
    }
    release = release_from_message(head.get("message_full") or "")
    if release:
        result.update(version=release["version"], notes=release["notes"])
        return result
    try:
        listing_url = (
            _gitee_commits_url(GITEE_REPO, branch, 30)
            if use_gitee
            else (
                f"https://api.github.com/repos/{repo}/commits"
                f"?sha={branch}&per_page=30"
            )
        )
        ancestor = _versioned_from_listing(_http_any(listing_url))
        if ancestor:
            result.update(version=ancestor["version"], notes=ancestor["notes"])
            return result
    except Exception:  # noqa: BLE001 - 祖先查询失败仅影响展示版本号
        pass
    if use_gitee:
        return result
    try:
        rel = _http_json(f"https://api.github.com/repos/{repo}/releases/tags/latest")
        release = (
            release_from_message(str(rel.get("name") or ""))
            or release_from_message(str(rel.get("body") or ""))
        )
        if release:
            result.update(version=release["version"], notes=release["notes"])
    except Exception:  # noqa: BLE001 - Release 也不可达 → 版本号留空
        pass
    return result


def _git_version_info(code_root: Path) -> dict[str, str]:
    """开发树（有 .git）的版本号推导：最近的版本化提交。"""

    empty = {"version": "", "notes": "", "version_time": ""}
    if not (code_root.parent / ".git").exists():
        return empty
    try:
        out = subprocess.run(
            [
                "git", "-C", str(code_root.parent),
                "log", "-1", "--format=%H%x1f%cI%x1f%B",
                "-E", "-i", "--grep=v[0-9]+\\.[0-9]+",
            ],
            capture_output=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return empty
    if out.returncode != 0 or not out.stdout.strip():
        return empty
    sha, date, message = out.stdout.decode("utf-8", "replace").split("\x1f", 2)
    release = release_from_message(message)
    if not release:
        return empty
    return {
        **release,
        "version_time": date.strip(),
        "commit": sha.strip().lower(),
    }


def local_version_info(code_root: str | Path) -> dict[str, Any]:
    """本地版本信息（展示用）：version.json 优先，纯 git 工作区才做 git 兜底。

    键按存在与否：source / applied_at / commit / version / notes /
    version_time。安装副本（version.json 有 source——含带 .git 残留的
    克隆实例）缺版本号时**不做 git 兜底**（工作区 git 可能停在任意旧
    提交），等 backfill_local_release 在检查时补。
    """

    code_root = Path(code_root)
    info: dict[str, Any] = dict(read_version(code_root))
    if not info.get("version") and not info.get("source"):
        for key, value in _git_version_info(code_root).items():
            if value and not info.get(key):
                info[key] = value
    return info


def backfill_local_release(
    code_root: str | Path, *, channel: str | None = None
) -> bool:
    """按所选渠道回填旧 version.json 的版本号与更新说明。

    无记录的 ``auto`` 保持旧 GitHub 查询；手动 Gitee 的 head、最近 30 条
    版本化祖先均只使用 Gitee commits API。任何失败都不动本地文件。
    """

    code_root = Path(code_root)
    channel = resolve_update_channel(code_root, channel)
    info = read_version(code_root)
    if info.get("version") or not info.get("commit"):
        return False
    commit = str(info["commit"]).strip()
    release: dict[str, str] | None = None
    try:
        if channel == "gitee":
            data = _http_any(_gitee_commits_url(GITEE_REPO, commit, 1))
            head = _commit_entry(data[0]) if isinstance(data, list) and data else None
            if head:
                release = release_from_message(head["message"])
                if not release:
                    release = _versioned_from_listing(_http_any(
                        _gitee_commits_url(GITEE_REPO, commit, 30)
                    ))
        else:
            head = _commit_entry(_http_any(
                f"https://api.github.com/repos/{DEFAULT_REPO}/commits/{commit}"
            ))
            if head:
                release = release_from_message(head["message"])
                if not release:
                    release = _versioned_from_listing(_http_any(
                        f"https://api.github.com/repos/{DEFAULT_REPO}/commits"
                        f"?sha={commit}&per_page=30"
                    ))
    except Exception:  # noqa: BLE001 - 网络失败静默返回
        return False
    if not release:
        return False
    info["version"] = release["version"]
    info["notes"] = release["notes"]
    try:
        (code_root / VERSION_FILE).write_text(
            json.dumps(info, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError:
        return False
    return True


def check_for_update(
    code_root: str | Path,
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    *,
    channel: str | None = None,
) -> dict[str, Any]:
    """统一更新检查；缺省读取本机渠道，显式渠道优先。

    开发树仍不发网络请求；安装副本的 head、祖先与本地版本回填始终使用
    同一渠道。无记录的 ``auto`` 保留旧 GitHub 主导检查行为。
    """

    code_root = Path(code_root).resolve()
    local = local_version_info(code_root)
    installed = bool(read_version(code_root).get("source"))
    dev_tree = (code_root.parent / ".git").exists() and not installed
    if dev_tree:
        return {"ok": True, "update_available": False, "dev_tree": True, "local": local}
    try:
        channel = resolve_update_channel(code_root, channel)
        remote = resolve_remote_release(repo, branch, channel=channel)
    except Exception as exc:  # noqa: BLE001 - 检查失败不打扰用户
        return {"ok": False, "error": _friendly_error(exc), "local": local}
    update_available = not _up_to_date(code_root, remote["sha"])
    if update_available or not local.get("version"):
        try:
            if backfill_local_release(code_root, channel=channel):
                local = local_version_info(code_root)
        except Exception:  # noqa: BLE001 - 回填失败不影响主流程
            pass
    return {
        "ok": True,
        "update_available": update_available,
        "channel": channel,
        "remote": remote,
        "local": local,
    }


# ----------------------------------------------------- v5.20：下载加速与断点续传
# Release 资产 CDN（objects.githubusercontent.com）单连接实测仅 ~33KB/s 且会
# 中途断连；codeload 更慢。策略：总大小已知（manifest）时按 6 块并行、块内
# 断点续传重试；总大小未知（codeload 回退）单流 + 重试。公共加速镜像
#（gh-proxy.com / ghfast.top / ghproxy.cn / gh.ddlc.top / gh.moeyy.xyz）
# 2026-12-19 实测对本仓库全部不可用或慢于直连，默认空 = 直连；将来哪个
# 可用填进 DOWNLOAD_MIRRORS 即自动先试镜像、直连兜底。
# GitHub 加速镜像（前缀拼接原始 URL，重试时轮换、直连永远兜底在最后）。
# 2026-12-20 实测：xsadwsd.kdns.fr / github.ednovas.xyz 对 82MB Release 资产
# 单流 220-290KB/s（直连 ~33KB/s），支持 Range/206，manifest 与直连逐字节一致
# （候选清单来自 zachthinking.github.io 2026-12-12 实测页 + 本机复测；fastgit.cc
# 1MB 后停滞不采用）。镜像只用于 zip 下载：manifest 始终直连（防镜像配假清单），
# zip 下载后仍过 manifest 的大小 + SHA-256 双校验，镜像损坏/篡改不会进换码。
# 个人域名寿命有限，全部失效时重试自动落到直连（等同 v5.19 行为）。
DOWNLOAD_MIRRORS: tuple[str, ...] = (
    "https://xsadwsd.kdns.fr",
    "https://github.ednovas.xyz",
)
# v5.21：Gitee 镜像仓库（发布时打 u-<短SHA> 不可变标签，git 双推同步）。
# 标签归档 https://gitee.com/<repo>/archive/refs/tags/<tag>.zip 匿名可下
# （2026-12-20 实测 >2MB/s ≈ 镜像聚合 4 倍；302→签名 CDN，忽略 Range 只能单流）。
# 无记录的 auto 保留旧测速择优；显式 Gitee 则版本检查与下载全部独立走 Gitee。
# 标签不可变 → 归档内容即版本判定验证过的那个提交（zip 布局同 codeload：
# {repo}-u-{sha}/ 前缀），静态校验 + 启动失败回滚兜底。置空禁用（探测也不做）。
_PROBE_SAMPLE = 131072  # 测速样本 128KB
_PROBE_BUDGET = 4.0     # 单源探测总时限（秒）
# 下载/探测统一 UA。Gitee 归档入口按 UA 白名单放行签名 CDN：curl/* 通过、
# Python-urllib / 自定义 UA / 裸 Mozilla 伪装都被重定向到未签名的登录墙
# HTML（2026-12-20 实测）；GitHub 与镜像站对 UA 不敏感。
_DOWNLOAD_UA = "curl/8.9.1"
_DOWNLOAD_WORKERS = 6
_DOWNLOAD_RETRIES = 6
_DOWNLOAD_RETRY_BACKOFF = (1.0, 2.0, 4.0, 8.0, 16.0, 30.0)
_DOWNLOAD_BLOCK = 262144


def _download_urls(url: str) -> list[str]:
    return [f"{mirror.rstrip('/')}/{url}" for mirror in DOWNLOAD_MIRRORS] + [url]


def _gitee_tag_url(repo: str, sha: str) -> str:
    """Gitee 不可变标签归档：标签随 git 数据同步（发布时打 u-<短SHA>），
    未同步/未打标签时 404（探测自动跳过）。"""

    return f"https://gitee.com/{repo}/archive/refs/tags/u-{str(sha)[:12].lower()}.zip"


def _codeload_url(repo: str, branch: str, ref: str = "") -> str:
    if ref:
        return f"https://codeload.github.com/{repo}/zip/{ref}"
    return f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}"


def _probe_rank(
    targets: list[tuple[str, str]],
    *,
    sample: int = _PROBE_SAMPLE,
    budget: float = _PROBE_BUDGET,
) -> list[tuple[str, str]]:
    """v5.21 测速择优：对每个 (label, url) 并行拉前 ``sample`` 字节计时，
    返回按「秒/字节」升序（快者在前）且探测成功的子集。404/超时/异常的源
    被剔除。URL 重复时只探测一次（同源多镜像前缀不同仍各探各的）。"""

    if not targets:
        return []
    timed: list[tuple[float, str, str]] = []
    lock = threading.Lock()

    def one(label: str, url: str) -> None:
        try:
            t0 = time.monotonic()
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": _DOWNLOAD_UA,
                    "Range": f"bytes=0-{sample - 1}",
                },
            )
            with _direct_opener().open(request, timeout=budget) as resp:
                got = 0
                magic = b""
                while got < sample:
                    block = resp.read(min(65536, sample - got))
                    if not block:
                        break
                    if not magic:
                        magic = block[:2]
                    got += len(block)
            # zip 魔数校验：拦截页/错误页响应极快但不是包内容——不剔除会把
            # 「秒回的 HTML」当成最快源，随后的正式下载必然失败。
            if got <= 0 or magic != b"PK":
                return
            with lock:
                timed.append(((time.monotonic() - t0) / got, label, url))
        except Exception:  # noqa: BLE001 - 探测失败 = 该源本次不可用
            pass

    threads = [
        threading.Thread(target=one, args=target, daemon=True)
        for target in targets
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(budget + 2.0)
    timed.sort(key=lambda item: item[0])
    return [(label, url) for _, label, url in timed]


def _open_range(url: str, offset: int, timeout: float) -> Any:
    headers = {"User-Agent": _DOWNLOAD_UA}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    request = urllib.request.Request(url, headers=headers)
    return _direct_opener().open(request, timeout=timeout)


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            hasher.update(block)
    return hasher.hexdigest()


def _download_range(
    dest: Path,
    urls: list[str],
    start: int,
    end: int,
    *,
    on_progress,
    connect_timeout: float,
    read_timeout: float,
    url_offset: int = 0,
) -> None:
    """把 [start, end) 字节块下到 dest 对应偏移：断点续传 + 重试（镜像轮换、
    直连兜底），耗尽抛 UpdateError。``url_offset`` 让不同块从不同源起步，
    避免全部连接压在第一个镜像上。"""

    offset = start
    last_error: Exception | None = None
    for attempt in range(_DOWNLOAD_RETRIES + 1):
        url = urls[min(url_offset + attempt, len(urls) - 1)]
        try:
            with _open_range(url, offset, connect_timeout) as resp:
                status = getattr(resp, "status", 200) or 200
                if offset > start and status == 200:
                    # 服务器忽略 Range：这一连接作废，重置到块首重试。
                    offset = start
                    raise OSError("range ignored")
                with open(dest, "r+b") as fh:
                    fh.seek(offset)
                    while offset < end:
                        # 只读本块份额：响应可能延伸到块尾之后（Range 无上界），
                        # 越界部分属于邻块，读多了会互相覆盖。
                        block = resp.read(min(_DOWNLOAD_BLOCK, end - offset))
                        if not block:
                            break
                        fh.write(block)
                        offset += len(block)
                        on_progress(len(block))
            if offset >= end:
                return
            last_error = OSError(f"connection closed at {offset} < {end}")
        except UpdateError:
            raise
        except Exception as exc:  # noqa: BLE001 - 任何失败进入重试
            last_error = exc
        if attempt < _DOWNLOAD_RETRIES:
            time.sleep(_DOWNLOAD_RETRY_BACKOFF[min(attempt, len(_DOWNLOAD_RETRY_BACKOFF) - 1)])
    raise UpdateError(
        f"下载更新包失败（重试 {_DOWNLOAD_RETRIES} 次后仍中断，最后错误："
        f"{_friendly_error(last_error) if last_error else '未知'}）：{urls[-1]}"
    )


def _download_parallel(
    dest: Path,
    urls: list[str],
    total: int,
    *,
    progress: Any = None,
    connect_timeout: float,
    read_timeout: float,
) -> None:
    """总大小已知：分块并行下载（每块独立连接 + 续传重试），进度聚合上报。"""

    workers = max(1, min(_DOWNLOAD_WORKERS, total))
    chunk = -(-total // workers)  # ceil
    with open(dest, "wb") as fh:
        fh.truncate(total)  # 预分配占位，各块按偏移写入
    lock = threading.Lock()
    state = {"done": 0}

    def make_on_progress():
        def on_progress(count: int) -> None:
            if progress is None:
                return
            with lock:
                state["done"] += count
                done = state["done"]
            progress.report("download", min(done, total), total)

        return on_progress

    errors: list[str] = []

    def worker(index: int) -> None:
        start = index * chunk
        end = min(total, start + chunk)
        if start >= end:
            return
        try:
            _download_range(
                dest, urls, start, end,
                on_progress=make_on_progress(),
                connect_timeout=connect_timeout,
                read_timeout=read_timeout,
                url_offset=index % max(1, len(urls) - 1),
            )
        except UpdateError as exc:
            with lock:
                errors.append(str(exc))

    threads = [
        threading.Thread(target=worker, args=(i,), daemon=True)
        for i in range(workers)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        # 至少一块失败：整体作废（调用侧校验兜底），报第一个错误。
        raise UpdateError(errors[0])


def _download_single_stream(
    dest: Path,
    urls: list[str],
    *,
    progress: Any = None,
    connect_timeout: float,
    read_timeout: float,
) -> None:
    """总大小未知（codeload 回退）：单流下载 + 中断重试（服务器支持 Range
    时续传；不支持则下一轮从头）。"""

    done = 0
    total = 0
    last_error: Exception | None = None
    for attempt in range(_DOWNLOAD_RETRIES + 1):
        url = urls[min(attempt, len(urls) - 1)]
        try:
            with _open_range(url, done, connect_timeout) as resp:
                status = getattr(resp, "status", 200) or 200
                if done and status == 200:
                    # 服务器忽略 Range：这一连接作废，重置从头重试。
                    done = 0
                    raise OSError("range ignored")
                if not total:
                    total = int(resp.headers.get("Content-Length") or 0)
                with open(dest, "ab" if done else "wb") as fh:
                    checked = False
                    while True:
                        block = resp.read(65536)
                        if not block:
                            break
                        if not checked and not done:
                            # 文件起点首块必须是 zip 魔数：拦截页/错误页内容
                            # 错误不属瞬态故障，不重试本源（轮换/回落由调用侧
                            # 编排），避免白耗重试与退避时间。
                            if not block.startswith(b"PK"):
                                raise UpdateError(
                                    "下载源返回的不是 zip 内容"
                                    "（可能被站点拦截或限流）"
                                )
                            checked = True
                        fh.write(block)
                        done += len(block)
                        if progress is not None:
                            progress.report("download", done, total)
            return
        except UpdateError:
            raise
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code == 404:
                # 单源 Gitee 或最后一直连源的 404 是永久失败；镜像列表中
                # 靠前源的 404 仍继续轮换，不能阻断后续镜像与直连。
                if len(urls) == 1 or attempt >= len(urls) - 1:
                    raise UpdateError(f"更新包不存在（HTTP 404）：{url}") from exc
                continue
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        if attempt < _DOWNLOAD_RETRIES:
            time.sleep(_DOWNLOAD_RETRY_BACKOFF[min(attempt, len(_DOWNLOAD_RETRY_BACKOFF) - 1)])
    raise UpdateError(
        f"下载更新包失败（重试 {_DOWNLOAD_RETRIES} 次后仍中断，最后错误："
        f"{_friendly_error(last_error) if last_error else '未知'}）：{urls[-1]}"
    )


def _download_zip(
    dest: str | Path,
    url: str,
    *,
    progress: Any = None,
    expected_size: int | None = None,
    expected_sha256: str = "",
    connect_timeout: float = 20.0,
    read_timeout: float = 20.0,
    urls: list[str] | None = None,
) -> Path:
    """通用 zip 下载（v5.20 加速版 + v5.21 显式源列表）。

    - 总大小已知（Release manifest 的 ``expected_size``）：6 块并行 + 块内
      断点续传重试，进度聚合上报（done 单调、total 真实）；
    - 总大小未知（codeload / Gitee 归档）：单流 + 重试（Gitee CDN 忽略
      Range，续传退化为重头，轮换下一源）。
    - ``urls`` 显式给定（测速择优的排序结果 / Gitee 单源）时原样使用、
      不做镜像前缀展开；缺省按 DOWNLOAD_MIRRORS 展开。任何源的内容都过
      完成后的大小与 SHA-256 校验，损坏包明确失败、不进入换码。
    """

    dest = Path(dest)
    urls = urls if urls is not None else _download_urls(url)
    try:
        if expected_size:
            _download_parallel(
                dest, urls, expected_size,
                progress=progress,
                connect_timeout=connect_timeout,
                read_timeout=read_timeout,
            )
        else:
            _download_single_stream(
                dest, urls,
                progress=progress,
                connect_timeout=connect_timeout,
                read_timeout=read_timeout,
            )
    except UpdateError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(
            f"下载更新包失败（{url}）：{_friendly_error(exc)}"
        ) from exc
    if expected_size is not None and dest.stat().st_size != expected_size:
        raise UpdateError(
            f"更新包大小校验失败：清单记录 {expected_size} 字节，实际下载 "
            f"{dest.stat().st_size} 字节——包不完整，未应用更新，请重试"
        )
    if expected_sha256 and _sha256_file(dest) != expected_sha256.strip().lower():
        raise UpdateError(
            "更新包 SHA-256 校验失败：文件损坏或与清单不一致，未应用更新，请重试"
        )
    return dest


def download_github_zip(
    dest: str | Path,
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    *,
    progress: Any = None,
    connect_timeout: float = 20.0,
    read_timeout: float = 20.0,
    ref: str = "",
    urls: list[str] | None = None,
) -> Path:
    """下载 codeload zip；``ref`` 为完整 commit SHA 时按 SHA 固定包内容
    （v5.08：避免 main 在下载期间前进导致与版本判定混装），否则按分支头。
    ``urls`` 给定时为「Gitee 归档 + codeload」等测速排序后的源列表。"""

    url = _codeload_url(repo, branch, ref)
    return _download_zip(
        dest,
        url,
        progress=progress,
        connect_timeout=connect_timeout,
        read_timeout=read_timeout,
        urls=urls,
    )


def _release_asset_url(repo: str, name: str) -> str:
    return f"https://github.com/{repo}/releases/download/latest/{name}"


def _release_manifest(repo: str, timeout: float = 8.0) -> dict[str, Any] | None:
    """读取 latest Release 的 update_manifest.json。

    manifest 缺失/404/网络错误/JSON 损坏/必需字段未就绪（commit、正整数
    zip_size_bytes、64 位 sha256 缺一）一律返回 None——调用侧回退 codeload。
    """

    try:
        data = _http_json(_release_asset_url(repo, "update_manifest.json"), timeout)
    except Exception:  # noqa: BLE001 - 资产未发布/未就绪都按无 manifest 处理
        return None
    commit = str(data.get("commit") or "").strip().lower()
    size = data.get("zip_size_bytes")
    sha256 = str(data.get("sha256") or "").strip().lower()
    if (
        not commit
        or not isinstance(size, int)
        or isinstance(size, bool)
        or size <= 0
        or len(sha256) != 64
        or any(c not in "0123456789abcdef" for c in sha256)
    ):
        return None
    return {"commit": commit, "zip_size_bytes": size, "sha256": sha256}


def download_release_zip(
    dest: str | Path,
    repo: str,
    manifest: dict[str, Any],
    *,
    progress: Any = None,
    connect_timeout: float = 20.0,
    read_timeout: float = 20.0,
    urls: list[str] | None = None,
) -> Path:
    """下载 latest Release 的 update.zip：total 用 manifest 真实字节数，
    完成后校验实际长度与 SHA-256，损坏包明确失败、不进入换码。
    ``urls`` 给定时为测速排序后的「镜像 + 直连」列表。"""

    return _download_zip(
        dest,
        _release_asset_url(repo, "update.zip"),
        progress=progress,
        expected_size=manifest["zip_size_bytes"],
        expected_sha256=manifest["sha256"],
        connect_timeout=connect_timeout,
        read_timeout=read_timeout,
        urls=urls,
    )


def _locate_project_prefix(names: list[str]) -> str:
    """定位 zip 内项目目录的前缀（strip 量），以 battle_arena/web_server.py
    的实际位置为准。

    兼容两种打包：
    - make_zip 产物（扁平）：``battle_arena/web_server.py`` 在一级 → 返回 ""
      （zip 根即项目目录内容）；
    - GitHub codeload（仓库根 zip）：``{repo}-{branch}/battle_arena/battle_arena/
      web_server.py``（仓库根 → 项目目录 battle_arena/ → 包 battle_arena/）
      → 返回 ``{repo}-{branch}/battle_arena``（v5.06b：旧逻辑只剥仓库根一段，
      把 Guide/android 等仓库层内容当成了项目目录——真机/克隆 404 后缺
      web_server.py 的根因）。
    """

    suffix = "battle_arena/web_server.py"
    matches = [name for name in names if name.endswith(suffix)]
    if not matches:
        raise UpdateError("更新包结构无法识别：找不到 battle_arena/web_server.py")
    probe = sorted(matches)[0]
    prefix = probe[: -len(suffix)]  # 含尾斜杠；"" 表示扁平包
    if prefix.count("/") >= 2:
        return prefix.rstrip("/")
    return ""


def _fix_zip_name(name: str, info: zipfile.ZipInfo) -> str:
    """zip 文件名编码修正：无 UTF-8 标志（bit 11）时按 cp437→utf-8 还原中文。"""

    if info.flag_bits & 0x800:
        return name
    try:
        return name.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


def _extract_project(
    zf: zipfile.ZipFile, staging: Path, progress: Any = None
) -> None:
    infos = zf.infolist()
    prefix = _locate_project_prefix([info.filename for info in infos])
    seen = 0
    for info in infos:
        name = _fix_zip_name(info.filename, info)
        if prefix:
            if not name.startswith(prefix + "/"):
                continue
            name = name[len(prefix) + 1:]
        if not name or name.endswith("/"):
            continue
        target = staging / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
        seen += 1
        if progress is not None:
            progress.report("extract", seen, max(len(infos), 1))
    if not (staging / "battle_arena" / "web_server.py").is_file():
        raise UpdateError("更新包缺少 battle_arena/web_server.py")


def _static_validate(code_root: Path) -> None:
    """静态校验：核心代码与数据齐备、skills.json 可解析。"""

    # code_root = 项目目录（包 battle_arena/ 与 data/ 同级）
    for rel in (
        "battle_arena/__init__.py",
        "sgs_v2/__init__.py",
        "data/generals.json",
        "data/general_config.json",
    ):
        if not (code_root / rel).is_file():
            raise UpdateError(f"更新包缺少 {rel}")
    try:
        json.loads((code_root / "data" / "skills.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UpdateError(f"更新包数据校验失败（data/skills.json）：{exc}") from exc


def _merge_team_data(code_root: Path, staging: Path) -> None:
    """静态校验后、换码前合并；本地坏 JSON 直接中止，原目录尚未改名。"""

    local_path = code_root / "data" / "team_data.json"
    remote_path = staging / "data" / "team_data.json"
    try:
        local = load_document(local_path)
        remote = load_document(remote_path)
        merged = merge_team_documents(local, remote)
        write_document(remote_path, merged)
    except TeamDataError as exc:
        raise UpdateError(f"队伍数据合并失败：{exc}") from exc


def _apply_protected(backup: Path, code_root: Path) -> None:
    for rel in PROTECTED_FILES:
        src = backup / rel
        if src.is_file():
            dst = code_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    for rel in MERGE_DIRS:
        src_dir = backup / rel
        if not src_dir.is_dir():
            continue
        for src in src_dir.rglob("*"):
            if not src.is_file():
                continue
            dst = code_root / rel / src.relative_to(src_dir)
            if dst.exists():
                continue  # 同名文件 zip 版优先（v5.08 立绘/音乐统一共享语义）
            dst.parent.mkdir(parents=True, exist_ok=True)
            # 本地独有文件拷回新树，更新不删除任何一端素材。
            shutil.copy2(src, dst)


def _move_children(src_dir: Path, dst_dir: Path) -> None:
    """把 src 的全部子项搬进 dst（rename 优先、失败降级 copy+删）。

    v5.06b：Windows 下项目目录本身可能被父进程（启动器控制台）当 CWD 锁住
    无法改名，但其**子项**不受影响——换码降级路径靠它完成。
    """

    dst_dir.mkdir(parents=True, exist_ok=True)
    for child in list(src_dir.iterdir()):
        target = dst_dir / child.name
        try:
            os.rename(child, target)
        except OSError:
            if child.is_dir():
                shutil.copytree(child, target, dirs_exist_ok=True)
                shutil.rmtree(child, ignore_errors=True)
            else:
                shutil.copy2(child, target)
                child.unlink()


def _swap_by_children(code_root: Path, backup: Path, staging: Path) -> None:
    """整体改名不可用时：旧码子项→backup、新码子项→code_root、清空 staging。"""

    backup.mkdir(parents=True, exist_ok=True)
    _move_children(code_root, backup)
    _move_children(staging, code_root)
    shutil.rmtree(staging, ignore_errors=True)


def _restore(code_root: Path, staging: Path, backup: Path) -> None:
    shutil.rmtree(staging, ignore_errors=True)
    if not code_root.exists() and backup.exists():
        backup.rename(code_root)


def _restore_venv(backup: Path, code_root: Path) -> None:
    """v5.19：启动器的 ``.venv`` 在项目目录内——整目录改名换码会把它一起
    搬进 backup，守护按旧 ``sys.executable`` 重启即失败。换码后把
    ``backup/.venv`` 搬回新树（rename 优先、被占用时复制降级）；失败只
    告警不中断更新（启动器另有自愈兜底）。"""

    src = backup / ".venv"
    dst = code_root / ".venv"
    if not src.is_dir() or dst.exists():
        return
    try:
        src.rename(dst)
    except OSError:
        shutil.copytree(src, dst, dirs_exist_ok=True)
        shutil.rmtree(src, ignore_errors=True)
        print("提示：.venv 以复制方式恢复到项目目录（rename 被占用）")


def apply_from_zip(
    zip_path: str | Path,
    code_root: str | Path,
    *,
    source: str = "zip",
    progress: Any = None,
    release: dict[str, str] | None = None,
) -> dict[str, Any]:
    """主流程：原子换码 + 保护回填；任何失败保持原状。

    成功后 ``code_backup/`` 保留一份旧版（启动失败回滚用），下次更新时轮换。
    v5.19：``release``（版本号 + 更新说明）随 version.json 落盘；
    ``backup/.venv`` 在换码后搬回项目目录。
    返回 ``{"ok": True, "version": …, "restart_required": True}``。
    """

    code_root = Path(code_root).resolve()
    staging = code_root.parent / STAGING_NAME
    backup = code_root.parent / BACKUP_NAME
    shutil.rmtree(staging, ignore_errors=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            _extract_project(zf, staging, progress)
        if progress is not None:
            progress.report("apply", 1, 1)
        _static_validate(staging)
        _merge_team_data(code_root, staging)
        if backup.exists():
            shutil.rmtree(backup)
        # v5.06b：目录整体改名在 Windows 上会被「任何以该目录（或其下）为 CWD
        # 的进程」阻断——启动器控制台/守护脚本常停在项目目录。子项都可改名
        # （实测），整体改名失败时降级为逐子项搬运（等价换码）。
        try:
            if code_root.exists():
                code_root.rename(backup)
            staging.rename(code_root)
        except OSError:
            _swap_by_children(code_root, backup, staging)
        if backup.exists():
            _apply_protected(backup, code_root)
            _restore_venv(backup, code_root)
        info: dict[str, Any] = {
            "source": source,
            "applied_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if source.startswith(("github:", "gitee:")):
            info["commit"] = source.split(":", 1)[1][:12]
        if release and release.get("version"):
            info["version"] = release["version"]
            info["notes"] = release.get("notes") or ""
        (code_root / VERSION_FILE).write_text(
            json.dumps(info, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return {"ok": True, "version": info, "restart_required": True}
    except UpdateError:
        _restore(code_root, staging, backup)
        raise
    except Exception as exc:  # noqa: BLE001 - 统一转成用户可读信息
        _restore(code_root, staging, backup)
        raise UpdateError(f"更新失败：{exc}") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def apply_from_github(
    code_root: str | Path,
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
    *,
    progress: Any = None,
    force: bool = False,
    channel: str | None = None,
) -> dict[str, Any]:
    """按显式渠道或本机记录更新；函数名保留以兼容 Android UpdateService。

    ``github`` 只用 Release/codeload 与 GitHub 镜像；``gitee`` 只用 Gitee
    commits API 和 ``u-<短SHA>`` 标签归档，失败不回退；``auto`` 完整保留旧
    GitHub 主导、Gitee 参与测速且可回退的行为。
    """

    code_root = Path(code_root).resolve()
    channel = resolve_update_channel(code_root, channel)
    info = (
        check_gitee(GITEE_REPO, branch)
        if channel == "gitee"
        else check_github(repo, branch)
    )
    if progress is not None:
        progress.report("check", 1, 1)
    if not force and _up_to_date(code_root, info["sha"]):
        return {
            "ok": True,
            "already_latest": True,
            "restart_required": False,
            "version": read_version(code_root) or {"source": "local"},
            "message": "本地已是最新版本，无需更新",
        }
    dest = code_root.parent / "update_download.zip"

    # 把选中的下载源标注给 UI；旧 progress 实现没有此方法时自动跳过。
    source_sink = getattr(progress, "set_download_source", None)

    def _report_source(label: str) -> None:
        if source_sink is None:
            return
        try:
            source_sink(label)
        except Exception:  # noqa: BLE001 - 标注失败不影响更新
            pass

    def _github_channel(
        manifest: dict[str, Any] | None,
        manifest_ok: bool,
        ordered: list[str],
    ) -> None:
        _report_source("GitHub")
        if manifest_ok:
            assert manifest is not None
            download_release_zip(
                dest, repo, manifest, progress=progress, urls=ordered or None
            )
        else:
            download_github_zip(
                dest,
                repo,
                branch,
                progress=progress,
                ref=info["sha"],
                urls=ordered or None,
            )

    try:
        if channel == "gitee":
            if not GITEE_REPO:
                raise UpdateError("Gitee 镜像仓库未配置，无法执行 Gitee 更新")
            gitee_url = _gitee_tag_url(GITEE_REPO, info["sha"])
            _report_source("Gitee")
            try:
                _download_zip(
                    dest, gitee_url, progress=progress, urls=[gitee_url]
                )
            except UpdateError as exc:
                tag = f"u-{info['sha'][:12].lower()}"
                raise UpdateError(
                    f"Gitee 镜像尚未同步标签 {tag}，或标签归档下载失败；"
                    f"本次不会回退 GitHub：{exc}"
                ) from exc
        else:
            # Release 仅在 commit 与远端 head 完整一致时可用，否则固定到该
            # SHA 的 codeload 包，避免 main 前进造成版本与包内容混装。
            manifest = _release_manifest(repo)
            manifest_ok = (
                manifest is not None
                and manifest["commit"] == info["sha"].strip().lower()
            )
            if channel == "github":
                # 手动 GitHub：不做任何 Gitee 探测，镜像展开由原下载器负责。
                _github_channel(manifest, manifest_ok, [])
            else:
                # 无记录的 auto：完整保留旧 Gitee/GitHub 并行测速与回退。
                gitee_url = (
                    _gitee_tag_url(GITEE_REPO, info["sha"]) if GITEE_REPO else ""
                )
                if gitee_url:
                    probes: list[tuple[str, str]] = [("gitee", gitee_url)]
                    if manifest_ok:
                        for probe_url in _download_urls(
                            _release_asset_url(repo, "update.zip")
                        ):
                            probes.append(("release", probe_url))
                    else:
                        probes.append(
                            ("codeload", _codeload_url(repo, branch, info["sha"]))
                        )
                    ranked = _probe_rank(probes)
                else:
                    ranked = []
                gitee_first = bool(ranked) and ranked[0][0] == "gitee"
                ordered = [url for label, url in ranked if label != "gitee"]
                if gitee_first:
                    try:
                        _report_source("Gitee")
                        _download_zip(
                            dest, gitee_url, progress=progress, urls=[gitee_url]
                        )
                    except UpdateError:
                        _github_channel(manifest, manifest_ok, ordered)
                else:
                    _github_channel(manifest, manifest_ok, ordered)
    except UpdateError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(f"下载更新包失败：{_friendly_error(exc)}") from exc
    release = release_from_message(info.get("message_full") or "")
    source_channel = "gitee" if channel == "gitee" else "github"
    return apply_from_zip(
        dest,
        code_root,
        source=f"{source_channel}:{info['sha']}",
        progress=progress,
        release=release,
    )


def rollback_if_broken(code_root: str | Path) -> bool:
    """启动失败兜底：从 backup 恢复上一版（Kotlin 侧调用后重试启动）。"""

    code_root = Path(code_root).resolve()
    backup = code_root.parent / BACKUP_NAME
    broken = not (code_root / "battle_arena" / "web_server.py").is_file()
    if backup.is_dir() and broken:
        shutil.rmtree(code_root, ignore_errors=True)
        backup.rename(code_root)
        return True
    return False

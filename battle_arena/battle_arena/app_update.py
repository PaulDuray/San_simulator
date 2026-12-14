# -*- coding:utf-8 -*-
"""APK 壳的代码热更新（v4.99 计划 §2.3；PC 与手机共用，纯标准库）。

管线：下载/接收 zip → 解压到 staging → 静态校验 → 现 ``code/`` 改名
``code_backup/`` → staging 上位 → 回填保护清单 → 写 ``version.json``。

保护清单（v4.98 分离的直接收益）：
- ``data/general_data.json`` / ``.ai_settings.json``：整文件保留本地版；
- ``data/立绘/``：合并不删除——backup 里有而新树没有的文件拷回（手机导入的
  立绘不丢），新树同名文件 zip 版优先（PC 更新的 tracked 立统能同步）。

启动失败的兜底是 :func:`rollback_if_broken`（Kotlin 侧 serve 异常时调用后重试）。
"""

from __future__ import annotations

import json
import shutil
import time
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

PROTECTED_FILES = ("data/general_data.json", ".ai_settings.json")
MERGE_DIRS = ("data/立绘",)
VERSION_FILE = "version.json"
STAGING_NAME = "code_staging"
BACKUP_NAME = "code_backup"
DEFAULT_REPO = "PaulDuray/San_simulator"
DEFAULT_BRANCH = "main"


class UpdateError(Exception):
    """更新失败（message 面向用户展示）。"""


def read_version(code_root: str | Path) -> dict[str, Any]:
    """读当前版本信息；无 version.json（首发快照）返回空映射。"""

    path = Path(code_root) / VERSION_FILE
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _http_json(url: str, timeout: float = 15.0) -> dict:
    request = urllib.request.Request(
        url, headers={"User-Agent": "sanarena-updater"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        value = json.loads(resp.read().decode("utf-8"))
    return value if isinstance(value, dict) else {}


def check_github(
    repo: str = DEFAULT_REPO, branch: str = DEFAULT_BRANCH
) -> dict[str, str]:
    """查询远端最新 commit（公开仓库，无需 token）。"""

    data = _http_json(f"https://api.github.com/repos/{repo}/commits/{branch}")
    commit = data.get("commit") or {}
    return {
        "sha": str(data.get("sha") or ""),
        "date": str((commit.get("committer") or {}).get("date") or ""),
        "message": str(commit.get("message") or "").splitlines()[0][:120],
    }


def download_github_zip(
    dest: str | Path,
    repo: str = DEFAULT_REPO,
    branch: str = DEFAULT_BRANCH,
) -> Path:
    """下载远端分支 zip（codeload）。"""

    url = f"https://codeload.github.com/{repo}/zip/refs/heads/{branch}"
    request = urllib.request.Request(
        url, headers={"User-Agent": "sanarena-updater"}
    )
    dest = Path(dest)
    with urllib.request.urlopen(request, timeout=60) as resp, open(dest, "wb") as fh:
        shutil.copyfileobj(resp, fh)
    return dest


def _locate_project_prefix(names: list[str]) -> str:
    """定位 zip 内仓库根的前缀（strip 量）。

    兼容两种打包：codeload（根 ``{repo}-{branch}/battle_arena/…``，返回该根名）
    与 make_update_zip（根即 ``battle_arena/…``，返回空串）。
    """

    prefixes = {name.split("/", 1)[0] for name in names if "/" in name}
    if not prefixes:
        raise UpdateError("更新包是空的")
    if "battle_arena" in prefixes:
        # 平面包（make_zip.py 产物）：zip 根即项目目录（包 battle_arena/ 在顶层）
        return ""
    if len(prefixes) == 1:
        # codeload 包（GitHub 下载）：根为 {repo}-{branch}/，项目目录在其下
        return next(iter(prefixes))
    raise UpdateError("更新包结构无法识别：找不到 battle_arena/ 顶层目录")


def _fix_zip_name(name: str, info: zipfile.ZipInfo) -> str:
    """zip 文件名编码修正：无 UTF-8 标志（bit 11）时按 cp437→utf-8 还原中文。"""

    if info.flag_bits & 0x800:
        return name
    try:
        return name.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


def _extract_project(zf: zipfile.ZipFile, staging: Path) -> None:
    prefix = _locate_project_prefix(zf.namelist())
    for info in zf.infolist():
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
                continue  # zip 版优先（PC 更新的 tracked 立绘）
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


def _restore(code_root: Path, staging: Path, backup: Path) -> None:
    shutil.rmtree(staging, ignore_errors=True)
    if not code_root.exists() and backup.exists():
        backup.rename(code_root)


def apply_from_zip(
    zip_path: str | Path,
    code_root: str | Path,
    *,
    source: str = "zip",
) -> dict[str, Any]:
    """主流程：原子换码 + 保护回填；任何失败保持原状。

    成功后 ``code_backup/`` 保留一份旧版（启动失败回滚用），下次更新时轮换。
    返回 ``{"ok": True, "version": …, "restart_required": True}``。
    """

    code_root = Path(code_root).resolve()
    staging = code_root.parent / STAGING_NAME
    backup = code_root.parent / BACKUP_NAME
    shutil.rmtree(staging, ignore_errors=True)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            _extract_project(zf, staging)
        _static_validate(staging)
        _merge_team_data(code_root, staging)
        if backup.exists():
            shutil.rmtree(backup)
        if code_root.exists():
            code_root.rename(backup)
        staging.rename(code_root)
        if backup.exists():
            _apply_protected(backup, code_root)
        info: dict[str, Any] = {
            "source": source,
            "applied_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if source.startswith("github:"):
            info["commit"] = source.split(":", 1)[1][:12]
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
) -> dict[str, Any]:
    info = check_github(repo, branch)
    dest = Path(code_root).resolve().parent / "update_download.zip"
    try:
        download_github_zip(dest, repo, branch)
    except UpdateError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(f"下载更新包失败：{exc}") from exc
    return apply_from_zip(dest, code_root, source=f"github:{info['sha']}")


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

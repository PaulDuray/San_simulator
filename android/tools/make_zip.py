# -*- coding:utf-8 -*-
"""打更新包 / 首发快照（同一产物）：工作区 battle_arena/ → zip（根含 battle_arena/）。

用法（在任意目录）::

    python make_zip.py <输出.zip> [--repo <仓库根>]

- 文件清单 = tracked + 未忽略的 untracked（v5.03 教训：app_update.py 一直没
  commit，旧版只收 tracked 时它不进首发 zip，手机端更新模块整体缺失）；
  **内容一律取工作区**；
- 排除：tests/、.venv/、__pycache__/、Windows 误生成的 nul 文件；
- 中文文件名（data/立绘 等）由 zipfile 写入时自动带 UTF-8 标志（EFS bit），
  解压侧 app_update._fix_zip_name 对无标志的历史 zip 兼容。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ANDROID_TOOLS = Path(__file__).resolve().parent
DEFAULT_REPO = ANDROID_TOOLS.parents[1]  # android/tools/make_zip.py → 仓库根
EXCLUDE_TOP = {"tests", ".venv", "__pycache__"}
# v5.22：拓印库纯本地数据，绝不打进更新包（git 已不跟踪；此处兜底，
# 防止本地构建时把未跟踪的本地拓印数据带上）。
EXCLUDE_FILES = {
    "battle_arena/data/tuo_skills.json",
    "battle_arena/data/tuo_skill_config.json",
}

# v5.19：版本号规则与 app_update.release_from_message / Actions 工作流一致
# （最近版本化提交的首个 v数字.数字）。本脚本在 Actions / 裸环境运行，
# 不 import battle_arena，规则在此内联。
_VERSION_RE = re.compile(r"v(\d+)\.(\d+)", re.IGNORECASE)
_COMMIT_TYPE_RE = re.compile(
    r"^(?:feat|fix|chore|docs|refactor|test|perf|build|ci|style|revert)"
    r"(?:\([^)]*\))?!?:\s*",
    re.IGNORECASE,
)


def _git_release(repo: Path) -> dict[str, str]:
    """最近的版本化提交 → {version, notes}；无则空值。"""

    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "log", "-1", "--format=%B",
             "-E", "-i", "--grep=v[0-9]+\\.[0-9]+"],
            capture_output=True,
            timeout=5,
        )
    except Exception:  # noqa: BLE001 - 无 git 时留空
        return {"version": "", "notes": ""}
    if out.returncode != 0:
        return {"version": "", "notes": ""}
    message = out.stdout.decode("utf-8", "replace")
    match = _VERSION_RE.search(message)
    if not match:
        return {"version": "", "notes": ""}
    notes = " ".join(message.split())
    notes = _COMMIT_TYPE_RE.sub("", notes, count=1)
    head = _VERSION_RE.match(notes)
    if head:
        stripped = notes[head.end():].lstrip(" ：:，,、—–-·")
        if stripped:
            notes = stripped
    return {"version": f"V{match.group(1)}.{match.group(2)}", "notes": notes}


def _excluded(repo_rel: str) -> bool:
    parts = repo_rel.split("/")
    if len(parts) < 2 or parts[0] != "battle_arena":
        return True
    if repo_rel.replace("\\", "/") in EXCLUDE_FILES:
        return True
    if parts[1] in EXCLUDE_TOP:
        return True
    if "__pycache__" in parts:
        return True
    # $null / nul：Windows shell 重定向误生成
    if repo_rel.rsplit("/", 1)[-1].lower() in {"$null", "nul"}:
        return True
    return False


def _list_files(repo: Path) -> list[str]:
    """tracked + 未忽略的 untracked（--others --exclude-standard 尊重 .gitignore）。"""
    names: list[str] = []
    for args in (
        ["git", "-C", str(repo), "ls-files", "-z", "--", "battle_arena"],
        ["git", "-C", str(repo), "ls-files", "-z", "--others",
         "--exclude-standard", "--", "battle_arena"],
    ):
        listing = subprocess.run(args, capture_output=True, check=True).stdout
        names.extend(listing.decode("utf-8").split("\0"))
    return sorted({name for name in names if name})


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    out = Path(argv[1])
    repo = Path(argv[argv.index("--repo") + 1]) if "--repo" in argv else DEFAULT_REPO
    files = [name for name in _list_files(repo) if not _excluded(name)]
    if not files:
        print("没有可打包的文件（git ls-files 为空）", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in files:
            src = repo / name
            if not src.is_file():
                continue  # 工作区已删但未 stage 的条目
            # git 路径首段 battle_arena/ 即项目目录本身——zip 根 = 项目目录内容
            # （包 battle_arena/ 与 data/、sgs_v2/ 同级），手机端 filesDir/code 同构。
            zf.write(src, arcname=name.split("/", 1)[1])
        # v5.00：打包即自带版本信息（首发快照也有版本可显示；apply 时被远端
        # version.json 覆盖）。v5.19：附带版本号与更新说明（git 推导）。
        release = _git_release(repo)
        zf.writestr(
            "version.json",
            json.dumps(
                {
                    "source": "initial",
                    "applied_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "commit": _git_short_commit(repo),
                    "version": release["version"],
                    "notes": release["notes"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
    size_mb = out.stat().st_size / 1024 / 1024
    print(f"打包完成：{out}（{len(files)} 个文件，{size_mb:.1f} MB）")
    return 0


def _git_short_commit(repo: Path) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8").strip()
    except Exception:  # noqa: BLE001 - 无 git 或空仓时留空
        return ""


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

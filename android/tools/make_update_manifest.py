# -*- coding:utf-8 -*-
"""生成更新包清单 update_manifest.json（v5.08，配合 make_zip.py 与 Actions）。

用法（在任意目录）::

    python make_update_manifest.py <update.zip> [-o <输出.json>]
        [--repo <仓库根>] [--commit <完整commitSHA>]

- 输入为 make_zip.py 已生成的 update.zip，记录**实际** ``zip_size_bytes``、
  ``sha256``、``file_count``（zip 内非目录条目数）、完整 ``commit``
  （--commit 优先，否则 ``git -C <repo> rev-parse HEAD``）与 UTC
  ``generated_at``；
- 默认输出到 zip 同目录的 update_manifest.json；**不写回 zip**——清单在包
  外，避免递归改变大小/哈希；
- 拿不到完整 commit 时报错退出，绝不发布空 commit 清单（空 commit 会让
  更新端永远回退 codeload，失去真实大小/校验收益）。
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

ANDROID_TOOLS = Path(__file__).resolve().parent
DEFAULT_REPO = ANDROID_TOOLS.parents[1]  # android/tools/make_update_manifest.py → 仓库根


def _git_full_commit(repo: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8").strip().lower()
    except Exception:  # noqa: BLE001 - 无 git/空仓时由调用侧报错
        return ""
    return out if len(out) == 40 else ""


def build_manifest(
    zip_path: str | Path, *, commit: str = "", repo: str | Path | None = None
) -> dict[str, Any]:
    """读取实际 zip 生成清单字典；commit 为空时回退 git HEAD（完整 40 位）。"""

    zip_path = Path(zip_path)
    commit = commit.strip().lower() or _git_full_commit(
        Path(repo) if repo is not None else DEFAULT_REPO
    )
    if len(commit) != 40:
        raise ValueError(
            "无法确定完整 commit：请用 --commit 传入 40 位 SHA，"
            "或确保 --repo 指向有提交的 git 仓库"
        )
    hasher = hashlib.sha256()
    with open(zip_path, "rb") as fh:
        while True:
            block = fh.read(1024 * 1024)
            if not block:
                break
            hasher.update(block)
    with zipfile.ZipFile(zip_path) as zf:
        file_count = sum(1 for info in zf.infolist() if not info.is_dir())
    return {
        "commit": commit,
        "zip_size_bytes": zip_path.stat().st_size,
        "sha256": hasher.hexdigest(),
        "file_count": file_count,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    zip_path = Path(argv[1])
    out = (
        Path(argv[argv.index("-o") + 1])
        if "-o" in argv
        else zip_path.parent / "update_manifest.json"
    )
    repo = Path(argv[argv.index("--repo") + 1]) if "--repo" in argv else DEFAULT_REPO
    commit = argv[argv.index("--commit") + 1] if "--commit" in argv else ""
    try:
        manifest = build_manifest(zip_path, commit=commit, repo=repo)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print(f"生成更新清单失败：{exc}", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"清单完成：{out}（commit {manifest['commit'][:12]}，"
        f"{manifest['file_count']} 个文件，{manifest['zip_size_bytes']} 字节）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

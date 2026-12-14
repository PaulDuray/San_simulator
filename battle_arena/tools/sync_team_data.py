# -*- coding:utf-8 -*-
"""PC 发布前同步远端队伍：本机同名优先，远端非同名补入本地。

运行（在 battle_arena/ 下）::

    .venv/Scripts/python.exe -X utf8 tools/sync_team_data.py

只读写 team_data.json，不执行 commit、pull 或 push。
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.team_data import (  # noqa: E402
    DATA_DIR,
    TeamDataError,
    empty_document,
    merge_remote_into_file,
    team_data_path,
    validate_document,
)

REMOTE_TEAM_DATA_URL = (
    "https://raw.githubusercontent.com/PaulDuray/San_simulator/main/"
    "battle_arena/data/team_data.json"
)


def fetch_remote_document(url: str = REMOTE_TEAM_DATA_URL) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": "sanarena-team-sync"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 404:
            return empty_document()
        raise TeamDataError(f"远端队伍数据下载失败：HTTP {code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise TeamDataError(f"远端队伍数据下载失败：{exc}") from exc
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise TeamDataError(f"远端 team_data.json JSON 解析失败：{exc}") from exc
    return validate_document(raw)


def sync_team_data(
    data_dir: str | Path = DATA_DIR,
    *,
    url: str = REMOTE_TEAM_DATA_URL,
) -> dict[str, Any]:
    remote = fetch_remote_document(url)
    return merge_remote_into_file(team_data_path(data_dir), remote)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按名称合并 GitHub 远端队伍数据")
    parser.add_argument("--data-dir", type=Path, default=DATA_DIR)
    parser.add_argument("--url", default=REMOTE_TEAM_DATA_URL)
    args = parser.parse_args(argv)
    try:
        merged = sync_team_data(args.data_dir, url=args.url)
    except TeamDataError as exc:
        print(f"队伍数据同步失败：{exc}", file=sys.stderr)
        return 1
    print(f"队伍数据同步完成：{len(merged['teams'])} 支队伍（本机同名优先）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

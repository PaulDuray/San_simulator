# -*- coding:utf-8 -*-
"""一次性迁移（v4.98）：把单文件 data/general_config.json 拆成三个文件。

拆分规则（计划 .zcode/plans/general-config-data-split-v4.98.md）：
- uid 含 ``__team``（含 ``__2`` 重名后缀）→ 整条进 ``test_team_config.json``
  （随库同步，网页端用不到）；
- 其余按字段分流：GENERAL_META_KEYS 留 ``general_config.json``（随库，
  升 schema_version 2），其余对战字段进 ``general_data.json``（本地）；
- ``total_attributes`` 是读取时现算的派生值（裁决 4），直接丢弃不迁移。

v5.41（2027-01-01）：``image`` 移出 GENERAL_META_KEYS（归本地 data），
本工具随之把 config 条目里的 ``image`` 搬进 ``general_data.json`` 并从
config 删键（仍幂等：重跑时 config 已无该键，data 原值保留）。

幂等：``test_team_config.json`` / ``general_data.json`` 已存在时读入并保留
（新拆出的同名条目覆盖旧值），重跑结果不变。

运行（在 battle_arena/ 下）::

    .venv/Scripts/python.exe -X utf8 tools/split_general_config.py
    .venv/Scripts/python.exe -X utf8 tools/split_general_config.py --data-dir <目录>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.general_progression import (  # noqa: E402
    GENERAL_CONFIG_FILE,
    GENERAL_DATA_FILE,
    GENERAL_META_KEYS,
    TEST_TEAM_CONFIG_FILE,
)

DATA_DIR = ROOT / "data"


def _read(path: Path, key: str) -> dict[str, dict]:
    if not path.is_file():
        return {}
    document = json.loads(path.read_text(encoding="utf-8"))
    section = document.get(key) or {}
    return section if isinstance(section, dict) else {}


def _write(path: Path, document: dict) -> None:
    temp_path = path.with_name(f"{path.name}.tmp")
    try:
        temp_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp_path.replace(path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="拆分 general_config.json（v4.98）")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DATA_DIR,
        help="数据目录（缺省为仓库 data/；测试传副本目录）",
    )
    args = parser.parse_args(argv)
    data_dir = Path(args.data_dir)
    config_path = data_dir / GENERAL_CONFIG_FILE
    if not config_path.is_file():
        print(f"未找到 {config_path}，无事可做。")
        return 1
    source = _read(config_path, "general_configs")
    if not source:
        print(f"{config_path} 没有 general_configs 段，无事可做。")
        return 1

    # 幂等：已拆出的两文件先读入，本轮拆出的条目覆盖旧值。
    teams = _read(data_dir / TEST_TEAM_CONFIG_FILE, "team_configs")
    data_out = _read(data_dir / GENERAL_DATA_FILE, "general_data")
    meta_out: dict[str, dict] = {}

    dropped_totals = 0
    for uid, entry in source.items():
        if not isinstance(entry, dict):
            continue
        if "__team" in uid:
            teams[uid] = entry
            continue
        meta_out[uid] = {k: entry[k] for k in GENERAL_META_KEYS if k in entry}
        battle = {
            k: v
            for k, v in entry.items()
            if k not in GENERAL_META_KEYS and k != "total_attributes"
        }
        if "total_attributes" in entry:
            dropped_totals += 1
        # 合并而非覆盖：重跑时 source（已拆分的 config）不再携带对战
        # 字段、battle 为空，直接赋值会把首轮拆出的状态清掉。
        data_out[uid] = {**data_out.get(uid, {}), **battle}

    _write(data_dir / TEST_TEAM_CONFIG_FILE, {"schema_version": 1, "team_configs": teams})
    _write(config_path, {"schema_version": 2, "general_configs": meta_out})
    _write(data_dir / GENERAL_DATA_FILE, {"schema_version": 1, "general_data": data_out})

    print(
        f"迁移完成：test_team_config {len(teams)} 条 / "
        f"general_config {len(meta_out)} 条（schema 2）/ "
        f"general_data {len(data_out)} 条；"
        f"丢弃 total_attributes 快照 {dropped_totals} 条。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

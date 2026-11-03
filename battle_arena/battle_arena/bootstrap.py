# -*- coding:utf-8 -*-
"""bootstrap - 定位并加载项目内置的 sgs_v2 战斗引擎。

项目根目录内已经随仓库附带 ``sgs_v2/`` 与 ``data/normal_attack/``，
因此 ``battle_arena`` 目录可以单独复制、单独运行，不再依赖外部的
``sgs-v2-battle-system-main(2026)``。

兼容旧开发工作区：如果项目内缺少内置引擎，仍会回退到父目录中的
2026 引擎仓库，方便在原始工作区内继续开发。

本模块被包内其他模块最先导入，保证引擎路径在任何 sgs_v2 导入之前就绪。
"""

from __future__ import annotations

import sys
from pathlib import Path

ENGINE_REPO_DIRNAME = "sgs-v2-battle-system-main(2026)"

# 项目根目录：battle_arena/battle_arena/bootstrap.py -> battle_arena/
PROJECT_ROOT = Path(__file__).resolve().parents[1]
# 内置引擎与 data/normal_attack 都放在项目根目录下。
BUNDLED_ENGINE_ROOT = PROJECT_ROOT

# 旧工作区回退路径：d:\san simulator\sgs-v2-battle-system-main(2026)
WORKSPACE_ROOT = PROJECT_ROOT.parent
LEGACY_ENGINE_ROOT = WORKSPACE_ROOT / ENGINE_REPO_DIRNAME


class EngineNotFoundError(RuntimeError):
    """无法定位 sgs_v2 战斗引擎时抛出。"""


def _has_engine(root: Path) -> bool:
    return (
        (root / "sgs_v2" / "battle_core" / "__init__.py").is_file()
        and (
            root
            / "data"
            / "normal_attack"
            / "troop_function_table_1_10000.csv"
        ).is_file()
    )


def _resolve_engine_root() -> Path:
    """优先返回项目内置引擎根目录，其次回退到旧工作区引擎。"""

    if _has_engine(BUNDLED_ENGINE_ROOT):
        return BUNDLED_ENGINE_ROOT
    if _has_engine(LEGACY_ENGINE_ROOT):
        return LEGACY_ENGINE_ROOT
    raise EngineNotFoundError(
        "未找到 sgs_v2 战斗引擎。"
        f"请确认项目内存在 '{PROJECT_ROOT / 'sgs_v2'}' 与 "
        f"'{PROJECT_ROOT / 'data' / 'normal_attack'}'；"
        f"旧工作区回退路径为 '{LEGACY_ENGINE_ROOT}'。"
    )


def ensure_engine_on_path() -> Path:
    """把内置引擎根目录加入 sys.path（幂等，且优先使用内置副本）。"""

    engine_root = _resolve_engine_root()
    entry = str(engine_root)
    if entry in sys.path:
        # 内置引擎必须在最前面，避免旧工作区路径抢先解析 sgs_v2。
        if sys.path[0] != entry:
            sys.path.remove(entry)
            sys.path.insert(0, entry)
    else:
        sys.path.insert(0, entry)
    return engine_root


ENGINE_ROOT = ensure_engine_on_path()

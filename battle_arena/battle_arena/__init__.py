# -*- coding:utf-8 -*-
"""battle_arena - 三国志战略版通用对战框架。

用法::

    from battle_arena import simulate, simulate_batch

    result = simulate("samples/xiliang_vs_baima.json", seed=42)
    print(result.report_text)
    print(result.summary_text)

    batch = simulate_batch("samples/xiliang_vs_baima.json", repeat=1000, seed=1)
    print(batch.to_text())
"""

from . import bootstrap  # noqa: F401  （确保引擎路径最先就绪）

from .active_skills import SkillCastRecord
from .builder import ArenaBattle, build_battle
from .config import (
    BattleConfig,
    BondConfig,
    ConfigError,
    DamageSpec,
    DispelSpec,
    GeneralConfig,
    SkillSpec,
    StateSpec,
    TeamConfig,
    coerce_config,
    load_config,
    parse_config,
)
from .custom_skills import CustomSkillError
from .data_store import DataLibraries, load_data_libraries
from .report import render_report, render_summary, summarize
from .runner import BatchResult, SimulationResult, simulate, simulate_batch

__all__ = [
    "ArenaBattle",
    "BatchResult",
    "BattleConfig",
    "BondConfig",
    "ConfigError",
    "CustomSkillError",
    "DataLibraries",
    "DamageSpec",
    "DispelSpec",
    "GeneralConfig",
    "SimulationResult",
    "SkillCastRecord",
    "SkillSpec",
    "StateSpec",
    "TeamConfig",
    "build_battle",
    "coerce_config",
    "load_config",
    "load_data_libraries",
    "parse_config",
    "render_report",
    "render_summary",
    "simulate",
    "simulate_batch",
    "summarize",
]

# -*- coding:utf-8 -*-
"""runner - 单场模拟与蒙特卡洛批量模拟。"""

from __future__ import annotations

from dataclasses import dataclass

from .active_skills import SkillCastRecord
from .builder import build_battle
from .config import BattleConfig, coerce_config
from .report import render_report, render_summary, summarize
from .report_simple import render_report_simple


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """一场模拟的完整结果。"""

    config: BattleConfig
    seed: int | None
    winner_team_id: str | None
    reason: str | None
    rounds_completed: int
    final_troops: dict[str, int]
    report_text: str
    report_text_simple: str
    summary_text: str
    stats: dict
    records: tuple[SkillCastRecord, ...]

    @property
    def is_draw(self) -> bool:
        return self.winner_team_id is None


@dataclass(frozen=True, slots=True)
class BatchResult:
    """多场模拟的汇总结果。"""

    repeat: int
    wins: dict[str, int]
    draws: int
    average_rounds: float
    seeds: tuple[int | None, ...]
    sample: SimulationResult

    def to_text(self) -> str:
        lines = [f"【蒙特卡洛模拟】共 {self.repeat} 场"]
        for team_id, count in self.wins.items():
            rate = count / self.repeat * 100 if self.repeat else 0.0
            lines.append(f"  {team_id} 队胜：{count} 场（{rate:.2f}%）")
        draw_rate = self.draws / self.repeat * 100 if self.repeat else 0.0
        lines.append(f"  平局：{self.draws} 场（{draw_rate:.2f}%）")
        lines.append(f"  平均完成回合：{self.average_rounds:.2f}")
        lines.append("")
        lines.append("（以下为第一场对战的统计摘要）")
        lines.append(self.sample.summary_text)
        return "\n".join(lines)


def _coerce_config(source) -> BattleConfig:
    return coerce_config(source)


def simulate(source, *, seed: int | None = None) -> SimulationResult:
    """运行一场对战。

    Args:
        source: BattleConfig、JSON 字典或 .json 配置文件路径。
        seed: 随机种子；相同配置与种子结果完全一致。
    """

    config = _coerce_config(source)
    battle = build_battle(config, seed=seed)
    result = battle.run()

    records = tuple(battle.scheduler.records)
    stats = summarize(battle.context, battle.scheduler.records, result)
    report_text = render_report(battle.context, battle.scheduler.records)
    report_text_simple = render_report_simple(
        battle.context, battle.scheduler.records
    )
    summary_text = render_summary(result, stats)

    reason = getattr(getattr(result, "reason", None), "value", None)
    return SimulationResult(
        config=config,
        seed=seed,
        winner_team_id=result.winner_team_id,
        reason=reason,
        rounds_completed=result.rounds_completed,
        final_troops=dict(result.final_troops),
        report_text=report_text,
        report_text_simple=report_text_simple,
        summary_text=summary_text,
        stats=stats,
        records=records,
    )


def simulate_batch(
    source, *, repeat: int = 1000, seed: int | None = None
) -> BatchResult:
    """连续运行多场对战并统计胜率。

    当 seed 不为 None 时，第 i 场使用 ``seed + i``，保证整批结果可复现。
    """

    if repeat <= 0:
        raise ValueError("repeat 必须大于 0")
    if seed is not None and not isinstance(seed, int):
        raise TypeError("seed 必须是整数或 None")

    config = _coerce_config(source)
    wins = {team.team_id: 0 for team in config.teams}
    draws = 0
    total_rounds = 0
    seeds: list[int | None] = []
    sample: SimulationResult | None = None

    for index in range(repeat):
        run_seed = None if seed is None else seed + index
        outcome = simulate(config, seed=run_seed)
        seeds.append(run_seed)
        total_rounds += outcome.rounds_completed
        if outcome.winner_team_id is None:
            draws += 1
        else:
            wins[outcome.winner_team_id] = wins.get(outcome.winner_team_id, 0) + 1
        if sample is None:
            sample = outcome

    assert sample is not None
    return BatchResult(
        repeat=repeat,
        wins=wins,
        draws=draws,
        average_rounds=total_rounds / repeat,
        seeds=tuple(seeds),
        sample=sample,
    )

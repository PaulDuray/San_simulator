# -*- coding: utf-8 -*-
"""战法冒烟统计：给定阵容，多种子对战并打印每个战法的发动 / 触发 / 伤害 / 治疗。

用法（在项目任意目录下执行；脚本会自动改用 battle_arena/.venv 的解释器）：

    python smoke_skill.py --lineup <lineup.json> [--seeds 40] [--start 1]
                          [--filter <skill_id>] [--grep <关键词>] [--max-lines 40]

lineup.json 与网页端「对战」按钮发出的请求同格式（/api/battle）：

    {
      "max_rounds": 8,
      "teams": [
        {"generals": [{"uid": "zhang_fei", "troops": 10000, "troop_type": "SPEAR",
                       "inherent_skill_uid": "custom:wan_jun_qu_jiang"}]},
        {"generals": [{"uid": "dong_zhuo", "troops": 10000, "troop_type": "SPEAR"}]}
      ]
    }

每个武将条目：uid（必填）、troops、level、troop_type、position、carried_skill_uids、
inherent_skill_uid（战法 uid 带 `custom:` 前缀，见网页请求）。只读数据、不写盘。

输出：
  - 胜负 / 平局 / 平均回合；
  - 每个武将身上每个战法的合计：发动（主动/突击尝试次数）、生效、触发（指挥/被动/
    兵种/阵法的事件次数）、伤害、治疗、有活动的场次数——与网页结果面板的统计同源
    （report.summarize）；
  - --grep：从战报里摘出含关键词的行（带种子号），用来追踪某个战法的实际结算过程。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ARENA = ROOT / "battle_arena"
FIELDS = ("casts", "activations", "trigger_count", "damage", "recovery")


def use_venv() -> None:
    candidates = [
        ARENA / ".venv" / "Scripts" / "python.exe",
        ARENA / ".venv" / "bin" / "python",
    ]
    venv_python = next((item for item in candidates if item.exists()), None)
    if venv_python is None:
        return
    try:
        same = Path(sys.executable).resolve() == venv_python.resolve()
    except OSError:
        same = False
    if not same:
        sys.exit(
            subprocess.call([str(venv_python), "-X", "utf8", __file__, *sys.argv[1:]])
        )


def describe_teams(request: dict) -> list[str]:
    lines = []
    for label, team in zip(("A", "B"), request.get("teams", [])):
        names = []
        for general in team.get("generals", []):
            extra = []
            if general.get("inherent_skill_uid"):
                extra.append(f"自带 {general['inherent_skill_uid'].split(':')[-1]}")
            if general.get("carried_skill_uids"):
                extra.append("携带 " + "/".join(
                    item.split(":")[-1] for item in general["carried_skill_uids"]))
            names.append(general.get("uid", "?") + (f"（{'，'.join(extra)}）" if extra else ""))
        lines.append(f"{label} 队：" + "、".join(names))
    return lines


def run_smoke(
    config, *, seeds: int = 40, start: int = 1, filter: str | None = None,
    grep: str | None = None, max_lines: int = 40,
) -> dict:
    """多种子冒烟核心（可 import；服务端 AI 冒烟与 CLI 共用，不写盘）。

    config 是可直接交给 runner.simulate 的对战配置（dict 或 BattleConfig）。
    返回：seeds / start / max_rounds / wins / draws / rounds_total /
    totals（(队伍, 武将, 战法ID) → 合计桶）/ grep_hits / states_by_skill
    （每个战法经 SkillCastRecord.applied_states 施加的状态总次数，CLI 不打印）。
    """

    from battle_arena.runner import simulate

    totals: dict[tuple[str, str, str], dict] = {}
    states_by_skill: dict[str, int] = {}
    wins = {"A": 0, "B": 0}
    draws = 0
    rounds = 0
    grep_hits: list[tuple[int, str]] = []
    for seed in range(start, start + seeds):
        outcome = simulate(config, seed=seed)
        rounds += outcome.rounds_completed
        if outcome.is_draw:
            draws += 1
        elif outcome.winner_team_id in wins:
            wins[outcome.winner_team_id] += 1
        for unit in outcome.stats.get("units", {}).values():
            for entry in (unit.get("skills") or {}).values():
                skill_id = entry.get("skill_id") or ""
                if filter and skill_id != filter:
                    continue
                key = (unit.get("team_id", "?"), unit.get("name", "?"), skill_id)
                bucket = totals.setdefault(key, {
                    "name": entry.get("name") or skill_id,
                    "type": entry.get("type") or "",
                    **{field: 0 for field in FIELDS},
                    "active_battles": 0,
                })
                for field in FIELDS:
                    bucket[field] += int(entry.get(field) or 0)
                if any(int(entry.get(field) or 0) for field in FIELDS):
                    bucket["active_battles"] += 1
        for record in getattr(outcome, "records", ()) or ():
            applied = getattr(record, "applied_states", ()) or ()
            if applied:
                states_by_skill[record.skill_id] = (
                    states_by_skill.get(record.skill_id, 0) + len(applied)
                )
        if grep:
            for line in outcome.report_text.splitlines():
                if grep in line:
                    grep_hits.append((seed, line))
    return {
        "seeds": seeds,
        "start": start,
        "max_rounds": config.get("max_rounds") if isinstance(config, dict) else None,
        "wins": wins,
        "draws": draws,
        "rounds_total": rounds,
        "totals": totals,
        "states_by_skill": states_by_skill,
        "grep_hits": grep_hits,
        "max_lines": max_lines,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="战法冒烟统计（多种子）")
    parser.add_argument("--lineup", required=True, help="阵容 JSON（网页 /api/battle 请求格式）")
    parser.add_argument("--seeds", type=int, default=40, help="模拟场数（种子数）")
    parser.add_argument("--start", type=int, default=1, help="起始种子")
    parser.add_argument("--filter", help="只显示这个战法（skill_id，不带 custom: 前缀）")
    parser.add_argument("--grep", help="从战报里摘出含该关键词的行")
    parser.add_argument("--max-lines", type=int, default=40, help="--grep 最多显示行数")
    args = parser.parse_args(argv)
    use_venv()
    os.chdir(ARENA)
    sys.path.insert(0, str(ARENA))

    from battle_arena.config import ConfigError
    from battle_arena.web_data import build_battle_config, load_catalog

    try:
        request = json.loads(Path(args.lineup).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"读不到阵容文件：{error}")
        return 2
    try:
        config, _ = build_battle_config(request, catalog=load_catalog())
    except ConfigError as error:
        print(f"阵容无法构建：{error}")
        return 2

    result = run_smoke(
        config, seeds=args.seeds, start=args.start, filter=args.filter,
        grep=args.grep, max_lines=args.max_lines,
    )

    for line in describe_teams(request):
        print(line)
    seeds = range(args.start, args.start + args.seeds)
    print(f"种子 {seeds.start}-{seeds[-1]}（共 {args.seeds} 场），最多 {result['max_rounds']} 回合\n")

    games = max(args.seeds, 1)
    wins, draws, rounds = result["wins"], result["draws"], result["rounds_total"]
    print(f"胜负：A 胜 {wins['A']} / 平 {draws} / B 胜 {wins['B']}；平均 {rounds / games:.2f} 回合\n")

    totals = result["totals"]
    rows = sorted(
        totals.items(),
        key=lambda item: (-item[1]["damage"] - item[1]["recovery"], item[0]),
    )
    if not rows:
        print("（没有任何战法统计）")
    print(f"{'队伍':<4}{'武将':<8}{'战法':<14}{'类型':<10}{'发动':>6}{'生效':>6}{'触发':>6}"
          f"{'伤害':>10}{'治疗':>9}{'场均伤害':>10}{'有活动场次':>10}")
    for (team_id, unit_name, skill_id), bucket in rows:
        per_game = bucket["damage"] / games
        print(f"{team_id:<4}{unit_name:<8}{bucket['name']:<14}{bucket['type']:<10}"
              f"{bucket['casts']:>6}{bucket['activations']:>6}{bucket['trigger_count']:>6}"
              f"{bucket['damage']:>10}{bucket['recovery']:>9}{per_game:>10.0f}"
              f"{bucket['active_battles']:>7}/{games}")
    if rows:
        print("\n（发动 = 主动/突击尝试次数；触发 = 指挥/被动/兵种/阵法的事件次数；"
          "伤害/治疗为全部场次合计）")

    if args.grep:
        grep_hits = result["grep_hits"]
        print(f"\n战报摘录（含 {args.grep!r}，最多 {args.max_lines} 行）：")
        if not grep_hits:
            print("（无）")
        for seed, line in grep_hits[: args.max_lines]:
            print(f"  seed {seed} | {line}")
        if len(grep_hits) > args.max_lines:
            print(f"  …另有 {len(grep_hits) - args.max_lines} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

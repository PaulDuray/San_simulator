# -*- coding:utf-8 -*-
"""运行器与 CLI 的端到端测试。"""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from battle_arena import simulate, simulate_batch
from battle_arena.__main__ import main as cli_main
from battle_arena.config import load_config

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


class SimulationTests(unittest.TestCase):
    def test_single_simulation_returns_complete_result(self) -> None:
        outcome = simulate(SAMPLES / "xiliang_vs_baima.json", seed=42)

        self.assertIn(outcome.winner_team_id, {"A", "B", None})
        self.assertGreaterEqual(outcome.rounds_completed, 1)
        self.assertEqual(set(outcome.final_troops), {"A1", "A2", "A3", "B1", "B2", "B3"})
        self.assertIn("【战斗结果】", outcome.summary_text)
        self.assertIn("回合", outcome.report_text)

    def test_report_contains_skill_and_normal_attack_lines(self) -> None:
        outcome = simulate(SAMPLES / "xiliang_vs_baima.json", seed=42)

        self.assertIn("发动普通攻击", outcome.report_text)
        self.assertTrue(
            any(record.skill_type in {"ACTIVE", "ASSAULT"} for record in outcome.records)
        )

    def test_damage_statistics_are_balanced(self) -> None:
        outcome = simulate(SAMPLES / "xiliang_vs_baima.json", seed=42)
        dealt = sum(unit["damage_dealt"] for unit in outcome.stats["units"].values())
        taken = sum(unit["damage_taken"] for unit in outcome.stats["units"].values())
        self.assertEqual(dealt, taken)
        self.assertGreater(dealt, 0)

    def test_simulate_accepts_dict_and_battle_config(self) -> None:
        config = load_config(SAMPLES / "xiliang_vs_baima.json")
        raw = json.loads((SAMPLES / "xiliang_vs_baima.json").read_text(encoding="utf-8"))

        from_config = simulate(config, seed=9)
        from_dict = simulate(raw, seed=9)

        self.assertEqual(from_config.final_troops, from_dict.final_troops)
        self.assertEqual(from_config.report_text, from_dict.report_text)

    def test_different_seeds_can_change_outcome(self) -> None:
        reports = {
            simulate(SAMPLES / "xiliang_vs_baima.json", seed=seed).report_text
            for seed in (1, 2, 3)
        }
        self.assertGreater(len(reports), 1)

    def test_prepared_skill_reaches_prepared_state(self) -> None:
        # 伤害公式改写后随机流变化，选一个仍能进入准备阶段的固定 seed。
        # arena_prepared_strike 已随同名测试武将从测试库删除（样例文件内
        # 联的同名战法定义不受影响），此处改为断言样例的准备战法进入
        # PREPARING 状态，不再按已删战法 id 过滤。
        outcome = simulate(SAMPLES / "xiliang_vs_baima.json", seed=1)
        statuses = {record.status for record in outcome.records}
        self.assertIn("PREPARING", statuses)


class BatchTests(unittest.TestCase):
    def test_batch_counts_add_up(self) -> None:
        batch = simulate_batch(
            SAMPLES / "xiliang_vs_baima.json", repeat=30, seed=100
        )

        self.assertEqual(sum(batch.wins.values()) + batch.draws, 30)
        self.assertTrue(1 <= batch.average_rounds <= 8)
        self.assertEqual(len(batch.seeds), 30)

    def test_batch_is_reproducible_with_seed(self) -> None:
        first = simulate_batch(SAMPLES / "custom_generals.json", repeat=8, seed=5)
        second = simulate_batch(SAMPLES / "custom_generals.json", repeat=8, seed=5)

        self.assertEqual(first.wins, second.wins)
        self.assertEqual(first.draws, second.draws)
        self.assertEqual(first.average_rounds, second.average_rounds)

    def test_batch_text_contains_win_rates(self) -> None:
        batch = simulate_batch(
            SAMPLES / "custom_generals.json", repeat=5, seed=1
        )
        text = batch.to_text()
        self.assertIn("蒙特卡洛", text)
        self.assertIn("%", text)


class CliTests(unittest.TestCase):
    def test_cli_run_no_report(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(buffer):
            code = cli_main(
                [
                    "run",
                    str(SAMPLES / "xiliang_vs_baima.json"),
                    "--seed",
                    "42",
                    "--no-report",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIn("【战斗结果】", buffer.getvalue())

    def test_cli_batch(self) -> None:
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(buffer):
            code = cli_main(
                [
                    "run",
                    str(SAMPLES / "custom_generals.json"),
                    "--seed",
                    "3",
                    "--repeat",
                    "6",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIn("蒙特卡洛", buffer.getvalue())

    def test_cli_reports_config_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text('{"teams": []}', encoding="utf-8")
            buffer = io.StringIO()
            with redirect_stdout(buffer), redirect_stderr(buffer):
                code = cli_main(["run", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("错误", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()

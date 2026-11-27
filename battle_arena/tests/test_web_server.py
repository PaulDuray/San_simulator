# -*- coding:utf-8 -*-
"""网页 HTTP API 测试。"""

from __future__ import annotations

import json
import os
import threading
import time
import unittest
import urllib.error
import urllib.request

from battle_arena.web_server import create_server


def battle_request() -> dict:
    return {
        "seed": 7,
        "max_rounds": 2,
        "teams": [
            {
                "generals": [
                    {"uid": "my_shield_commander", "troops": 3000},
                    {"uid": "my_shield_deputy", "troops": 2700},
                ]
            },
            {
                "generals": [
                    {"uid": "trial_cavalry_commander", "troops": 3000},
                    {"uid": "trial_bow_deputy", "troops": 2700},
                ]
            },
        ],
    }


class WebServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = create_server("127.0.0.1", 0)
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True
        )
        cls.thread.start()
        _, port = cls.server.server_address[:2]
        cls.base_url = f"http://127.0.0.1:{port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def get_json(self, path: str) -> dict:
        with urllib.request.urlopen(
            self.base_url + path, timeout=5
        ) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)

    def post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.load(exc)
            finally:
                exc.close()

    def test_health_and_library(self) -> None:
        health = self.get_json("/api/health")
        self.assertTrue(health["ok"])
        self.assertGreaterEqual(health["generals"], 55)
        library = self.get_json("/api/library")
        self.assertTrue(library["ok"])
        self.assertEqual(len(library["generals"]), health["generals"])
        groups = {group["id"]: group for group in library["meta"]["groups"]}
        self.assertEqual(groups["main"]["label"], "三战")
        self.assertGreaterEqual(groups["main"]["generals"], 11)
        self.assertEqual(groups["test"]["label"], "测试")
        self.assertEqual(groups["test"]["generals"], 44)

    def test_battle_endpoint(self) -> None:
        status, payload = self.post_json("/api/battle", battle_request())
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["result"]["rounds_completed"], 2)
        self.assertTrue(payload["result"]["summary_text"])

    def test_bad_battle_request_returns_400(self) -> None:
        status, payload = self.post_json("/api/battle", {"teams": []})
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("2 支队伍", payload["error"])

    def test_health_reports_code_staleness_fields(self) -> None:
        health = self.get_json("/api/health")
        self.assertIn("code_stale", health)
        self.assertFalse(health["code_stale"], "刚启动的进程不应报代码过期")
        self.assertIsNone(health["server_started_at"])
        self.assertEqual(health["stale_files"], [])

    def test_stale_backend_code_is_flagged_on_errors(self) -> None:
        # 后端代码更新后旧进程仍在运行时（mtime 晚于加载时间），错误响应
        # 并入重启提示——2026-11-25 用户实测：round_step 上线后旧服务报
        # "未知条件字段"，看似配置错误实为进程过期。
        from battle_arena import code_staleness, web_server
        from battle_arena.config import ConfigError

        original = code_staleness.LOADED_AT
        try:
            code_staleness.LOADED_AT = 0.0  # 远古加载 → 一切 .py 都算过期
            stale = code_staleness.stale_code_files()
            self.assertTrue(stale, "加载时间早于一切文件时应检测到过期")
            self.assertTrue(any(p.name == "config.py" for p in stale))

            payload = web_server._error_response(
                ConfigError("未知条件字段 ['round_step']")
            )
            self.assertTrue(payload["stale"])
            self.assertIn("config.py", payload["stale_files"])
            self.assertIn("重启网页服务", payload["error"])
            self.assertIn("未知条件字段", payload["error"], "原始报错保留在前面")

            code_staleness.LOADED_AT = __import__("time").time() + 3600
            fresh = code_staleness.stale_code_files()
            self.assertEqual(fresh, [], "加载时间晚于一切文件时不应报过期")
            payload = web_server._error_response(
                ConfigError("未知条件字段 ['round_step']")
            )
            self.assertNotIn("stale", payload)
            self.assertNotIn("重启", payload["error"])
        finally:
            code_staleness.LOADED_AT = original

    def test_reload_snapshot_detects_changes(self) -> None:
        # 守护模式的文件变更检测：新增 / 修改 / 删除都能发现。
        import tempfile
        from pathlib import Path

        from battle_arena.reload_server import changed_files, scan_snapshots

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            probe = root / "probe.py"
            probe.write_text("x = 1\n", encoding="utf-8")
            # NTFS 时间戳精度可能导致两次快速写入 mtime 相同，用显式 utime 拉开。
            os.utime(probe, (time.time() - 1000, time.time() - 1000))
            before = scan_snapshots((root,))
            self.assertIn(str(probe), before)

            # 修改既有文件 + 新增文件。
            probe.write_text("x = 2\n", encoding="utf-8")
            os.utime(probe, (time.time() + 10, time.time() + 10))
            removed = root / "gone.py"
            removed.write_text("pass\n", encoding="utf-8")
            mid = scan_snapshots((root,))
            added_or_changed = changed_files(before, mid)
            self.assertTrue(
                any(p.endswith("probe.py") for p in added_or_changed),
                "修改应被检测为变更",
            )
            self.assertTrue(
                any(p.endswith("gone.py") for p in added_or_changed),
                "新增应被检测为变更",
            )

            # 删除文件。
            removed.unlink()
            after = scan_snapshots((root,))
            changed = changed_files(mid, after)
            self.assertTrue(any(p.endswith("gone.py") for p in changed),
                            "删除也应被检测为变更")

    def test_index_is_served(self) -> None:
        with urllib.request.urlopen(
            self.base_url + "/", timeout=5
        ) as response:
            self.assertEqual(response.status, 200)
            body = response.read().decode("utf-8")
        self.assertIn("三国演武场", body)

    def test_skin_flag_and_portrait_select_reject_unknown_general(
        self,
    ) -> None:
        status, payload = self.post_json(
            "/api/general/skin-flag",
            {"uid": "no_such_general", "flag": "collection"},
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        status, payload = self.post_json(
            "/api/general/portrait/select",
            {"uid": "no_such_general", "file": "x.png"},
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

    def test_troop_treasure_route_and_validation_errors(self) -> None:
        # 路由与校验（拒绝路径不写盘，可用真实目录跑；装备成功路径在
        # test_web_data.TroopTreasureTests 用临时目录覆盖）。
        status, payload = self.post_json(
            "/api/general/troop-treasure",
            {"uid": "no_such_general", "troop_type": "CAVALRY", "slot": 0},
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("未知武将", payload["error"])
        # 器械不在骑/盾/弓/枪内（甘宁真实存在但请求在任何写盘前被拒）。
        status, payload = self.post_json(
            "/api/general/troop-treasure",
            {"uid": "gan_ning", "troop_type": "SIEGE", "slot": 0},
        )
        self.assertEqual(status, 400)
        self.assertIn("骑、盾、弓、枪", payload["error"])
        status, payload = self.post_json(
            "/api/general/troop-treasure",
            {"uid": "gan_ning", "troop_type": "CAVALRY", "slot": 5},
        )
        self.assertEqual(status, 400)
        self.assertIn("slot", payload["error"])

    def test_guardian_survives_broken_code_and_recovers(self) -> None:
        """守护进程：子进程启动失败时不退出，代码修复后自动重启。

        2026-11-26 实测：保存了一个有语法错误的文件，守护进程重启子进程失败后
        整个退出，网页服务随之消失。在独立的临时项目里运行真实的
        ``reload_server``（只把轮询间隔与启动观察期调短），不触碰真实项目文件。
        """

        import shutil
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        from battle_arena import reload_server

        poll_seconds = 0.05
        startup_window = 1.5
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            # 守护进程只扫描 battle_arena/ 与 sgs_v2/ 下的 .py，项目根目录由
            # reload_server.__file__ 推导：把真实的 reload_server.py 复制进临时项目。
            pkg = root / "battle_arena"
            pkg.mkdir()
            shutil.copy(reload_server.__file__, pkg / "reload_server.py")
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (root / "sgs_v2").mkdir()
            entry = pkg / "__main__.py"
            (root / "run_guardian.py").write_text(
                "from pathlib import Path\n"
                "import sys\n"
                "from battle_arena import reload_server\n"
                "root = Path(__file__).resolve().parent\n"
                "assert Path(reload_server.__file__).resolve() == "
                "root / 'battle_arena' / 'reload_server.py'\n"
                f"reload_server._POLL_SECONDS = {poll_seconds}\n"
                f"reload_server._STARTUP_WINDOW_SECONDS = {startup_window}\n"
                "sys.exit(reload_server.run_with_reload(host='127.0.0.1', port=0))\n",
                encoding="utf-8",
            )

            def child_script(marker: str, lifetime: float | None) -> str:
                # 假的"网页服务"入口（守护进程以 `python -m battle_arena web` 启动）：
                # 写标记后常驻（等到 stop 文件出现，60 秒兜底）或到点以退出码 3 退出。
                script = [
                    "import os, pathlib, sys, time",
                    f"root = pathlib.Path({str(root)!r})",
                    "(root / 'child.pid').write_text(str(os.getpid()))",
                    f"(root / {marker!r}).write_text('ran')",
                ]
                if lifetime is None:
                    script += [
                        "deadline = time.monotonic() + 60",
                        "while not (root / 'stop').exists() "
                        "and time.monotonic() < deadline:",
                        "    time.sleep(0.05)",
                        "(root / 'child_done').write_text('done')",
                    ]
                else:
                    script += [f"time.sleep({lifetime})", "sys.exit(3)"]
                return "\n".join(script) + "\n"

            entry.write_text("this is a syntax error\n", encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            env.pop("PYTHONPATH", None)
            guardian = subprocess.Popen(
                [sys.executable, "-u", str(root / "run_guardian.py")],
                cwd=str(root),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            lines: list[str] = []

            def pump() -> None:
                for raw in guardian.stdout:
                    lines.append(raw.decode("utf-8", "replace").rstrip())

            reader = threading.Thread(target=pump, daemon=True)
            reader.start()

            def wait_until(condition, timeout: float) -> bool:
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if condition():
                        return True
                    time.sleep(0.05)
                return condition()

            try:
                # ① 坏代码：子进程启动即失败，守护进程应报告并保持存活。
                self.assertTrue(
                    wait_until(lambda: any("启动失败" in line for line in lines), 15),
                    f"守护进程应报告子进程启动失败：\n{lines}",
                )
                time.sleep(poll_seconds * 10)  # 再空转若干轮询，确认不会随后退出。
                self.assertIsNone(
                    guardian.poll(),
                    f"守护进程不应因子进程启动失败而退出：\n{lines}",
                )

                # ② 修复代码：守护进程自动重启，子进程跑起来。
                entry.write_text(child_script("child_ran", None), encoding="utf-8")
                self.assertTrue(
                    wait_until((root / "child_ran").exists, 15),
                    f"修复代码后应自动重启子进程：\n{lines}",
                )
                self.assertIsNone(
                    guardian.poll(), f"自动重启后守护进程应继续运行：\n{lines}"
                )

                # ③ 运行期间代码更新：重启子进程；新子进程过了启动观察期后以
                #    退出码 3 自行退出，守护进程应按原退出码返回（不是启动失败）。
                entry.write_text(
                    child_script("child_ran_again", 2.5), encoding="utf-8"
                )
                self.assertEqual(guardian.wait(timeout=20), 3, f"\n{lines}")
                self.assertTrue(
                    (root / "child_ran_again").exists(),
                    f"运行期间代码更新应重启子进程：\n{lines}",
                )
                self.assertEqual(
                    sum("启动失败" in line for line in lines), 1, f"\n{lines}"
                )
                self.assertEqual(
                    sum("网页服务已重启" in line for line in lines), 2, f"\n{lines}"
                )
            finally:
                (root / "stop").write_text("", encoding="utf-8")
                if guardian.poll() is None:
                    guardian.terminate()
                    try:
                        guardian.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        guardian.kill()
                        guardian.wait()
                    if (root / "child.pid").exists():
                        # 常驻的子进程不会被守护进程连带结束，等它看到 stop 自行退出。
                        wait_until((root / "child_done").exists, 5)
                reader.join(timeout=5)
                if not reader.is_alive():
                    guardian.stdout.close()


if __name__ == "__main__":
    unittest.main()

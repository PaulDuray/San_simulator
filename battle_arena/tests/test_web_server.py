# -*- coding:utf-8 -*-
"""网页 HTTP API 测试。"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tests.test_equipment_data import (
    _install_equipment_stub,
    forge_catalog,
    forge_skills,
)

# battle_arena/equipment.py（任务包 A）缺失时先打桩，保证本文件可独立运行；
# 产品代码不含任何「A 未就绪」分支。
_install_equipment_stub()

from battle_arena.web_data import DATA_DIR, build_catalog, run_web_battle  # noqa: E402
from battle_arena.web_server import create_server  # noqa: E402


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
        # 本轮删除与主库重名的 4 名示例队伍武将：43 → 39。
        self.assertEqual(groups["test"]["generals"], 39)

    def test_battle_endpoint(self) -> None:
        status, payload = self.post_json("/api/battle", battle_request())
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["result"]["rounds_completed"], 2)
        self.assertTrue(payload["result"]["summary_text"])

    def test_battle_stats_fields(self) -> None:
        # v5.32 统计表：/api/battle 响应的 result.stats.units 每个单位
        # 带 skill_damage / recovery_dealt / wounded_troops 三键（非负
        # 整数），且 skill_damage == damage_dealt - normal_attack_damage。
        status, payload = self.post_json("/api/battle", battle_request())
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        units = payload["result"]["stats"]["units"]
        self.assertTrue(units)
        for unit_id, unit in units.items():
            for key in ("skill_damage", "recovery_dealt", "wounded_troops"):
                self.assertIn(key, unit, f"{unit_id} 缺少 {key}")
                value = unit[key]
                self.assertIsInstance(
                    value, int, f"{unit_id}.{key} 应是 int，实际 {type(value)}"
                )
                self.assertFalse(
                    isinstance(value, bool), f"{unit_id}.{key} 不应是 bool"
                )
                self.assertGreaterEqual(value, 0, f"{unit_id}.{key} 应非负")
            self.assertEqual(
                unit["skill_damage"],
                unit["damage_dealt"] - unit["normal_attack_damage"],
                f"{unit_id} 的 skill_damage 恒等式应成立",
            )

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

    def test_health_reports_daemon_reload_fields(self) -> None:
        # v5.17 守护刷新：daemon 标记 + 秒级启动时间（页面对比它检测重启，
        # 普通启动与手机端本地服务 daemon 为 false、不轮询）。
        health = self.get_json("/api/health")
        self.assertIn("daemon", health)
        self.assertFalse(health["daemon"], "测试服务不由守护进程拉起")
        self.assertIsInstance(health["server_started_epoch"], float)
        self.assertGreater(health["server_started_epoch"], 0.0)

    def test_health_daemon_flag_follows_env(self) -> None:
        # daemon 读请求时的环境变量：守护子进程带 BATTLE_ARENA_WEB_DAEMON=1。
        key = "BATTLE_ARENA_WEB_DAEMON"
        original = os.environ.get(key)
        try:
            os.environ[key] = "1"
            health = self.get_json("/api/health")
        finally:
            if original is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = original
        self.assertTrue(health["daemon"])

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

    def test_reload_snapshot_includes_frontend_files(self) -> None:
        # v5.17：守护缺省扫描并入前端 web/ 的 js/css/html（前端更新也触发
        # 重启与页面刷新）；显式传 roots 的调用方只扫给定目录的 .py。
        from battle_arena import reload_server

        default = reload_server.scan_snapshots()
        self.assertTrue(
            any(path.replace("\\", "/").endswith("web/app.js") for path in default),
            "缺省扫描应包含前端 app.js",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "app.js").write_text("// x\n", encoding="utf-8")
            (root / "styles.css").write_text("a{}\n", encoding="utf-8")
            (root / "index.html").write_text("<p></p>\n", encoding="utf-8")
            (root / "ignored.py").write_text("x = 1\n", encoding="utf-8")
            (root / "logo.png").write_bytes(b"png")
            frontend = reload_server._scan_directory(
                root, reload_server._FRONTEND_PATTERNS)
            self.assertEqual(
                {Path(path).name for path in frontend},
                {"app.js", "styles.css", "index.html"},
                "前端扫描只收 js/css/html",
            )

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

    def test_guardian_opens_browser_only_on_first_spawn(self) -> None:
        """守护进程（v5.17）：``--open`` 只随第一次子进程，重启不再弹新页面；
        子进程带守护环境标记 ``BATTLE_ARENA_WEB_DAEMON=1``（health 暴露 daemon，
        已打开的页面据此轮询并原地刷新）。在临时项目里跑真实守护进程验证。"""

        import shutil
        import subprocess
        import sys
        from pathlib import Path

        from battle_arena import reload_server

        poll_seconds = 0.05
        startup_window = 1.5
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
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
                "sys.exit(reload_server.run_with_reload("
                "host='127.0.0.1', port=0, open_browser=True))\n",
                encoding="utf-8",
            )

            def child_script(marker: str) -> str:
                # 假"网页服务"：记录自己是否带 --open、是否收到守护环境
                # 标记，然后常驻（等到 stop 文件出现，60 秒兜底）。
                return "\n".join([
                    "import json, os, pathlib, sys, time",
                    f"root = pathlib.Path({str(root)!r})",
                    "record = {",
                    f"    'marker': {marker!r},",
                    "    'open': '--open' in sys.argv,",
                    "    'daemon': os.environ.get('BATTLE_ARENA_WEB_DAEMON'),",
                    "}",
                    "with open(root / 'spawns.jsonl', 'a', encoding='utf-8') as fh:",
                    "    fh.write(json.dumps(record) + '\\n')",
                    "deadline = time.monotonic() + 60",
                    "while not (root / 'stop').exists() "
                    "and time.monotonic() < deadline:",
                    "    time.sleep(0.05)",
                    f"(root / f'done_{marker}').write_text('done')",
                ]) + "\n"

            def read_spawns() -> list[dict]:
                if not (root / "spawns.jsonl").exists():
                    return []
                return [
                    json.loads(line)
                    for line in (root / "spawns.jsonl")
                    .read_text(encoding="utf-8")
                    .splitlines()
                    if line.strip()
                ]

            def wait_until(condition, timeout: float) -> bool:
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if condition():
                        return True
                    time.sleep(0.05)
                return condition()

            entry.write_text(child_script("first"), encoding="utf-8")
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
            try:
                self.assertTrue(
                    wait_until(lambda: len(read_spawns()) >= 1, 15),
                    "第一次子进程应启动",
                )
                # 触发重启：重写入口（新的 marker）并拉开 mtime。
                entry.write_text(child_script("second"), encoding="utf-8")
                future = time.time() + 10
                os.utime(entry, (future, future))
                self.assertTrue(
                    wait_until(lambda: len(read_spawns()) >= 2, 20),
                    "代码更新后应重启子进程",
                )
                spawns = read_spawns()
                self.assertEqual(
                    [row["marker"] for row in spawns], ["first", "second"]
                )
                self.assertTrue(
                    spawns[0]["open"],
                    "第一次子进程应带 --open（start.bat 启动时打开一次浏览器）",
                )
                self.assertFalse(
                    spawns[1]["open"], "重启后的子进程不应再带 --open（不再弹页）"
                )
                self.assertEqual(
                    [row["daemon"] for row in spawns], ["1", "1"],
                    "子进程应收到守护环境标记",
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
                # 常驻的子进程不会被守护进程连带结束：等它们看到 stop 自行退出，
                # 否则它们占着临时目录当 CWD，Windows 下清理会 PermissionError。
                wait_until(
                    lambda: (root / "done_first").exists()
                    and (root / "done_second").exists(),
                    10,
                )
                guardian.stdout.close()


def team_slot(
    general_uid: str = "my_shield_commander",
    *,
    troops: int = 3000,
    inherent_skill_uid: str | None = None,
) -> dict:
    return {
        "general_uid": general_uid,
        "troops": troops,
        "troop_type": "SHIELD",
        "inherent_skill_uid": inherent_skill_uid,
        "carried_skill_uids": [None, None],
    }


class TeamApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory()
        cls.data_dir = Path(cls._temp.name) / "data"
        cls.data_dir.mkdir()
        # 目录引用来自真实只读库，但所有队伍写入都重定向到临时 data/。
        catalog = build_catalog()
        catalog.data_dir = cls.data_dir
        cls.server = create_server("127.0.0.1", 0, catalog=catalog)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        _, port = cls.server.server_address[:2]
        cls.base_url = f"http://127.0.0.1:{port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        cls._temp.cleanup()

    def setUp(self) -> None:
        path = self.data_dir / "team_data.json"
        if path.exists():
            path.unlink()

    def get_json(self, path: str) -> dict:
        with urllib.request.urlopen(self.base_url + path, timeout=5) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)

    def post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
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

    def test_team_crud_contract_and_ready(self) -> None:
        self.assertEqual(self.get_json("/api/teams"), {"ok": True, "teams": []})
        status, payload = self.post_json(
            "/api/teams", {"action": "create", "name": "  Ｆｏｏ  "}
        )
        self.assertEqual(status, 200)
        self.assertEqual(set(payload), {"ok", "team", "teams"})
        created = payload["team"]
        self.assertEqual(created["name"], "Foo")
        self.assertFalse(created["ready"])
        self.assertEqual(created["slots"], [None, None, None])
        self.assertEqual(payload["teams"], [created])

        updated_request = {
            **created,
            "name": "正式队伍",
            "team_troop_type": "SHIELD",
            "slots": [
                team_slot("my_shield_commander"),
                team_slot("my_shield_deputy"),
                team_slot("trial_cavalry_commander"),
            ],
            # 只读 ready 原样回传不会覆盖派生结果，也不会落盘。
            "ready": False,
        }
        status, payload = self.post_json(
            "/api/teams", {"action": "update", "team": updated_request}
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["team"]["ready"])
        self.assertEqual(payload["teams"], [payload["team"]])
        self.assertEqual(self.get_json("/api/teams")["teams"], payload["teams"])

        stored_document = json.loads(
            (self.data_dir / "team_data.json").read_text(encoding="utf-8")
        )
        stored = stored_document["teams"][created["team_id"]]
        self.assertEqual(
            set(stored), {"team_id", "name", "team_troop_type", "slots"}
        )
        self.assertNotIn("ready", stored)

        status, payload = self.post_json(
            "/api/teams/delete", {"team_id": created["team_id"]}
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            payload, {"ok": True, "team_id": created["team_id"], "teams": []}
        )
        self.assertEqual(self.get_json("/api/teams")["teams"], [])

    def test_team_duplicate_normalized_name_returns_400(self) -> None:
        status, _ = self.post_json(
            "/api/teams", {"action": "create", "name": "Foo"}
        )
        self.assertEqual(status, 200)
        status, payload = self.post_json(
            "/api/teams", {"action": "create", "name": "  ｆｏｏ  "}
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("已存在", payload["error"])
        self.assertEqual(len(self.get_json("/api/teams")["teams"]), 1)

    def test_team_update_rejects_missing_references_and_bad_troops(self) -> None:
        _, created_payload = self.post_json(
            "/api/teams", {"action": "create", "name": "校验"}
        )
        created = created_payload["team"]
        invalid_slots = (
            [team_slot("missing_general"), None, None],
            [team_slot(troops=10001), None, None],
            [
                team_slot(inherent_skill_uid="custom:missing_skill"),
                None,
                None,
            ],
        )
        for slots in invalid_slots:
            with self.subTest(slot=slots[0]):
                before = (self.data_dir / "team_data.json").read_bytes()
                status, payload = self.post_json(
                    "/api/teams",
                    {
                        "action": "update",
                        "team": {**created, "slots": slots},
                    },
                )
                self.assertEqual(status, 400)
                self.assertFalse(payload["ok"])
                self.assertEqual(
                    (self.data_dir / "team_data.json").read_bytes(), before
                )

    def test_team_unknown_action_and_delete_return_400(self) -> None:
        status, payload = self.post_json("/api/teams", {"action": "rename"})
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        status, payload = self.post_json("/api/teams/delete", {"team_id": "bad"})
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])


def collect_scaling_abc(node) -> list[tuple]:
    """按树遍历顺序收集全部缩放对象的 (a, b, c)，比对拓印前后用。"""

    found: list[tuple] = []
    if isinstance(node, dict):
        a, b, c = node.get("a"), node.get("b"), node.get("c")
        if (
            isinstance(node.get("attribute"), str)
            and isinstance(b, (int, float))
            and not isinstance(b, bool)
            and isinstance(a, (int, float))
            and not isinstance(a, bool)
            and isinstance(c, (int, float))
            and not isinstance(c, bool)
        ):
            found.append((a, b, c))
        for value in node.values():
            found.extend(collect_scaling_abc(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(collect_scaling_abc(item))
    return found


class TuoApiTests(unittest.TestCase):
    """战法拓印（v5.18）：只读主库文件拷进临时 data/，写入只落临时目录。"""

    # build_catalog 会读到的随库文件（不含本地用户数据 general_data /
    # team_data），拷贝后临时目录就是一份完整 data/。
    READONLY_DATA_FILES = (
        "bonds.json",
        "meta.json",
        "generals.json",
        "skills.json",
        "test_generals.json",
        "test_skills.json",
        "skill_config.json",
        "general_config.json",
        "test_team_config.json",
        # v5.33：战斗接入会读装备目录与特技元数据（随库只读文件）。
        "equipment_catalog.json",
        "equipment_skills.json",
    )

    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory()
        cls.data_dir = Path(cls._temp.name) / "data"
        cls.data_dir.mkdir()
        for name in cls.READONLY_DATA_FILES:
            shutil.copy2(DATA_DIR / name, cls.data_dir / name)
        catalog = build_catalog(cls.data_dir)
        cls.server = create_server("127.0.0.1", 0, catalog=catalog)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        _, port = cls.server.server_address[:2]
        cls.base_url = f"http://127.0.0.1:{port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        cls._temp.cleanup()

    def setUp(self) -> None:
        # 每个用例从空拓印库开始；目录从临时 data/ 重建（主库完整）。
        for name in ("tuo_skills.json", "tuo_skill_config.json"):
            path = self.data_dir / name
            if path.exists():
                path.unlink()
        self.server.catalog = build_catalog(self.data_dir)

    def get_json(self, path: str) -> dict:
        with urllib.request.urlopen(self.base_url + path, timeout=5) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)

    def post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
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

    def inscribe(self, source_id: str, slot: int | None = None):
        payload = {"action": "create", "source_skill_id": source_id}
        if slot is not None:
            payload["slot"] = slot
        return self.post_json("/api/tuo", payload)

    def read_library(self) -> dict:
        return json.loads(
            (self.data_dir / "tuo_skills.json").read_text(encoding="utf-8")
        )["skill_library"]

    def read_configs(self) -> dict:
        return json.loads(
            (self.data_dir / "tuo_skill_config.json").read_text(encoding="utf-8")
        )["skills"]

    def test_inscribe_derives_b_plus_100_and_metadata(self) -> None:
        # 七进七出（EX赵云自带）：6 处缩放，覆盖多动作多乘区。
        status, payload = self.inscribe("qi_jin_qi_chu")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["count"], 1)
        skill = payload["skill"]
        self.assertEqual(skill["id"], "tuo_qi_jin_qi_chu")
        self.assertEqual(skill["name"], "拓·七进七出")
        self.assertEqual(skill["group"], "tuo")

        library = self.read_library()
        self.assertIn("tuo_qi_jin_qi_chu", library)
        entry = library["tuo_qi_jin_qi_chu"]
        self.assertEqual(entry["name"], "拓·七进七出")
        self.assertNotIn("library_group", entry)
        self.assertTrue(
            any("拓印自〈七进七出〉" in note for note in entry.get("notes") or [])
        )
        source_entry = json.loads(
            (DATA_DIR / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]["qi_jin_qi_chu"]
        before = collect_scaling_abc(source_entry)
        after = collect_scaling_abc(entry)
        self.assertEqual(len(before), len(after))
        self.assertGreaterEqual(len(after), 6)
        for (a0, b0, c0), (a1, b1, c1) in zip(before, after):
            self.assertEqual(a1, a0)
            self.assertEqual(b1, b0 + 100)
            self.assertEqual(c1, c0)

        config = self.read_configs()["tuo_qi_jin_qi_chu"]
        self.assertEqual(config["source"], "tuo")
        self.assertEqual(config["source_title"], "拓印")
        self.assertEqual(config["description"], skill["description"])
        self.assertEqual(len(config["tags"]), 8)

        # 拓印后的目录出现拓印分组，且战斗可携带（不在自带集合内）。
        # GET /api/library 会从真实 DATA_DIR 强制重载（_reload_catalog），
        # 临时目录测试改直调 build_catalog 验证同一数据面。
        fresh = build_catalog(self.data_dir)
        tuo_skills = [
            item for item in fresh.skills if item.get("group") == "tuo"
        ]
        self.assertEqual(len(tuo_skills), 1)
        self.assertEqual(tuo_skills[0]["uid"], "custom:tuo_qi_jin_qi_chu")
        group_labels = [g["label"] for g in fresh.meta["groups"]]
        self.assertIn("拓印", group_labels)
        # 空库目录不显示拓印组（setUp 之前的状态已由后续用例覆盖）。
        inherent_ids = {
            sid
            for general in fresh.generals
            for sid in (
                [general.get("inherent_skill_id")]
                + list(general.get("inherent_skill_options") or [])
            )
            if sid
        }
        self.assertNotIn("tuo_qi_jin_qi_chu", inherent_ids)

    def test_replace_slot_overwrites_and_cleans_old_entry(self) -> None:
        status, _ = self.inscribe("meng_wei_zhen_hua_xia")
        self.assertEqual(status, 200)
        status, _ = self.inscribe("tian_xia_wu_shuang")
        self.assertEqual(status, 200)
        library = self.read_library()
        self.assertEqual(
            list(library),
            ["tuo_meng_wei_zhen_hua_xia", "tuo_tian_xia_wu_shuang"],
        )

        # 更换槽 0：旧拓印（连同元数据）被移除，新条目就位。
        status, payload = self.inscribe("yan_ren_pao_xiao", slot=0)
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 2)
        library = self.read_library()
        self.assertEqual(
            list(library),
            ["tuo_yan_ren_pao_xiao", "tuo_tian_xia_wu_shuang"],
        )
        configs = self.read_configs()
        self.assertNotIn("tuo_meng_wei_zhen_hua_xia", configs)
        self.assertIn("tuo_yan_ren_pao_xiao", configs)
        # 梦·威震华夏引用恐惧特殊状态：替换前 parse/战斗链路都已通过。

    def test_rejections_return_400_and_keep_files_untouched(self) -> None:
        status, payload = self.inscribe("yi_qi_dang_qian")
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("自带", payload["error"])

        status, payload = self.inscribe("missing_skill_id")
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])

        status, payload = self.post_json(
            "/api/tuo", {"action": "delete", "source_skill_id": "yi_qi_dang_qian"}
        )
        self.assertEqual(status, 400)

        status, payload = self.inscribe("yan_ren_pao_xiao", slot=9)
        self.assertEqual(status, 400)
        status, payload = self.post_json(
            "/api/tuo",
            {"action": "create", "source_skill_id": "yan_ren_pao_xiao", "slot": True},
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertFalse((self.data_dir / "tuo_skills.json").exists())

        # 同母本重复拒绝；满 8 拒绝第 9 个（追加语义）。
        status, _ = self.inscribe("yan_ren_pao_xiao")
        self.assertEqual(status, 200)
        before = (self.data_dir / "tuo_skills.json").read_bytes()
        status, payload = self.inscribe("yan_ren_pao_xiao")
        self.assertEqual(status, 400)
        self.assertIn("已拓印", payload["error"])
        self.assertEqual(
            (self.data_dir / "tuo_skills.json").read_bytes(), before
        )

        for source_id in (
            "meng_wei_zhen_hua_xia", "tian_xia_wu_shuang", "qi_jin_qi_chu",
            "xu_shi_qi_mou", "ming_ce_lian_huan", "mi_ji_zhu_ni", "li_yue",
        ):
            status, _ = self.inscribe(source_id)
            self.assertEqual(status, 200, source_id)
        self.assertEqual(len(self.read_library()), 8)
        status, payload = self.inscribe("guo_zhi_zhen_gan")
        self.assertEqual(status, 400)
        self.assertIn("已满", payload["error"])
        self.assertEqual(len(self.read_library()), 8)

    def test_reinscribe_heals_missing_config_entry(self) -> None:
        # 残缺自愈（2026-12）：旧版本两笔原子写中途失败可能留下「拓印库有
        # 条目、tuo_skill_config.json 缺该 id 条目」——再拓同母本不再 400，
        # 锁内按母本补写 metadata（description/tags 抄母本、source="tuo"）
        # 后按正常拓印返回；库与 config 都齐的完全重复仍拒绝。
        status, _ = self.inscribe("yan_ren_pao_xiao")
        self.assertEqual(status, 200)
        # 手工构造残缺：config 文件整个缺失（该条目自然缺失）。
        (self.data_dir / "tuo_skill_config.json").unlink()
        self.server.catalog = build_catalog(self.data_dir)

        status, payload = self.inscribe("yan_ren_pao_xiao")
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["skill"]["id"], "tuo_yan_ren_pao_xiao")

        library = self.read_library()
        self.assertIn("tuo_yan_ren_pao_xiao", library)
        configs = self.read_configs()
        self.assertIn("tuo_yan_ren_pao_xiao", configs)
        config = configs["tuo_yan_ren_pao_xiao"]
        self.assertEqual(config["source"], "tuo")
        self.assertEqual(config["source_title"], "拓印")
        source_config = json.loads(
            (self.data_dir / "skill_config.json").read_text(encoding="utf-8")
        )["skills"]["yan_ren_pao_xiao"]
        self.assertEqual(config["description"], source_config.get("description"))
        self.assertEqual(config["tags"], source_config.get("tags"))

        # 自愈不改变重复语义：库与 config 都齐时再拓仍 400。
        status, payload = self.inscribe("yan_ren_pao_xiao")
        self.assertEqual(status, 400)
        self.assertIn("已拓印", payload["error"])

    def test_battle_accepts_tuo_skill_as_carried(self) -> None:
        status, payload = self.inscribe("qi_jin_qi_chu")
        self.assertEqual(status, 200)
        request = battle_request()
        request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "custom:tuo_qi_jin_qi_chu"
        ]
        # POST /api/battle 走 _reload_catalog（真实 DATA_DIR），临时目录
        # 测试改直调 run_web_battle + 当前目录，验证同一构建链路。
        result = run_web_battle(request, catalog=self.server.catalog)
        self.assertTrue(result["ok"])

    def test_own_tuo_skill_rejected_for_owner_only(self) -> None:
        # v5.22：武将不能携带自己自带战法的拓版——qi_jin_qi_chu 归属
        # ex_zhao_yun（其携带拒绝）；其他武将照常可携带。
        from battle_arena.config import ConfigError

        status, _payload = self.inscribe("qi_jin_qi_chu")
        self.assertEqual(status, 200)
        owner_request = battle_request()
        owner_request["teams"][0]["generals"][0] = {
            "uid": "ex_zhao_yun",
            "troops": 3000,
            "carried_skill_uids": ["custom:tuo_qi_jin_qi_chu"],
        }
        with self.assertRaisesRegex(ConfigError, "不能携带自己的拓印战法"):
            run_web_battle(owner_request, catalog=self.server.catalog)
        other_request = battle_request()
        other_request["teams"][0]["generals"][0]["carried_skill_uids"] = [
            "custom:tuo_qi_jin_qi_chu"
        ]
        result = run_web_battle(other_request, catalog=self.server.catalog)
        self.assertTrue(result["ok"])



class MusicApiTests(unittest.TestCase):
    """音乐 API 使用独立临时目录，不接触开发机的真实音频。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls._temp.name)
        cls.music_dir = cls.base / "music"
        cls.server = create_server(
            "127.0.0.1", 0, music_dir=cls.music_dir
        )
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
        cls._temp.cleanup()

    def setUp(self) -> None:
        import shutil

        if self.music_dir.exists():
            shutil.rmtree(self.music_dir)

    def request_json(
        self,
        path: str,
        *,
        method: str = "GET",
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict]:
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers=headers or {},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.load(exc)
            finally:
                exc.close()

    def test_music_list_contract_order_and_autocreate(self) -> None:
        status, payload = self.request_json("/api/music")
        self.assertEqual(status, 200)
        self.assertEqual(
            payload,
            {
                "ok": True,
                "directory": str(self.music_dir.resolve()),
                "files": [],
            },
        )
        self.assertTrue(self.music_dir.is_dir())

        (self.music_dir / "z.mp3").write_bytes(b"zzz")
        (self.music_dir / "Alpha.ogg").write_bytes(b"a")
        (self.music_dir / "ignored.txt").write_bytes(b"ignored")
        status, payload = self.request_json("/api/music")
        self.assertEqual(status, 200)
        self.assertEqual(
            payload["files"],
            [
                {"name": "Alpha.ogg", "size": 1},
                {"name": "z.mp3", "size": 3},
            ],
        )

    def test_music_file_bytes_mime_length_and_nosniff(self) -> None:
        from urllib.parse import quote

        self.music_dir.mkdir()
        expected = {
            "track.mp3": (b"synthetic-mp3", "audio/mpeg"),
            "track.ogg": (b"synthetic-ogg", "audio/ogg"),
            "track.wav": (b"synthetic-wav", "audio/wav"),
            "track.m4a": (b"synthetic-m4a", "audio/mp4"),
        }
        for name, (content, mime) in expected.items():
            (self.music_dir / name).write_bytes(content)
            with self.subTest(name=name):
                with urllib.request.urlopen(
                    self.base_url + "/api/music/file?name=" + quote(name),
                    timeout=5,
                ) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.headers.get("Content-Type"), mime)
                    self.assertEqual(
                        response.headers.get("Content-Length"), str(len(content))
                    )
                    self.assertEqual(
                        response.headers.get("X-Content-Type-Options"), "nosniff"
                    )
                    self.assertEqual(response.read(), content)

    def test_raw_import_returns_file_listing_and_preserves_bytes(self) -> None:
        from urllib.parse import quote

        content = b"\x00synthetic audio, not JSON\xff"
        filename = "主题 曲.MP3"
        status, payload = self.request_json(
            "/api/music/import?filename=" + quote(filename),
            method="POST",
            data=content,
            headers={"Content-Type": "application/octet-stream"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            set(payload), {"ok", "file", "files", "directory"}
        )
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["file"], filename)
        self.assertEqual(
            payload["files"], [{"name": filename, "size": len(content)}]
        )
        self.assertEqual(payload["directory"], str(self.music_dir.resolve()))
        self.assertEqual((self.music_dir / filename).read_bytes(), content)

        with urllib.request.urlopen(
            self.base_url + "/api/music/file?name=" + quote(filename), timeout=5
        ) as response:
            self.assertEqual(response.read(), content)

        status, duplicate = self.request_json(
            "/api/music/import?filename=" + quote(filename),
            method="POST",
            data=b"second",
        )
        self.assertEqual(status, 200)
        self.assertEqual(duplicate["file"], "主题 曲 (1).MP3")
        self.assertEqual((self.music_dir / filename).read_bytes(), content)

    def test_open_folder_uses_only_fixed_directory_and_is_mockable(self) -> None:
        from unittest import mock
        from urllib.parse import quote

        user_path = self.base / "must-not-open"
        with mock.patch(
            "battle_arena.web_server.os.startfile", create=True
        ) as startfile:
            status, payload = self.request_json(
                "/api/music/open-folder?path=" + quote(str(user_path)),
                method="POST",
            )
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["directory"], str(self.music_dir.resolve()))
        startfile.assert_called_once_with(str(self.music_dir.resolve()))

        with mock.patch(
            "battle_arena.web_server.os.startfile",
            create=True,
            side_effect=OSError("模拟打开失败"),
        ):
            status, payload = self.request_json(
                "/api/music/open-folder", method="POST"
            )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("模拟打开失败", payload["error"])

    def test_invalid_music_names_return_400_without_writing_outside(self) -> None:
        invalid_paths = [
            "/api/music/file?name=..%2Foutside.mp3",
            "/api/music/file?name=C%3A%5Coutside.mp3",
            "/api/music/file?name=notes.txt",
        ]
        for path in invalid_paths:
            with self.subTest(path=path):
                status, payload = self.request_json(path)
                self.assertEqual(status, 400)
                self.assertFalse(payload["ok"])
                self.assertTrue(payload["error"])

        for path in (
            "/api/music/import?filename=..%2Foutside.mp3",
            "/api/music/import?filename=notes.txt",
            "/api/music/import",
        ):
            with self.subTest(path=path):
                status, payload = self.request_json(
                    path, method="POST", data=b"synthetic"
                )
                self.assertEqual(status, 400)
                self.assertFalse(payload["ok"])
        self.assertFalse((self.music_dir.parent / "outside.mp3").exists())

    def test_oversized_raw_import_rejected_before_reading_body(self) -> None:
        import http.client

        from battle_arena.web_server import MAX_MUSIC_BODY_BYTES

        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_address[1], timeout=5
        )
        try:
            connection.putrequest("POST", "/api/music/import?filename=big.mp3")
            connection.putheader("Content-Length", str(MAX_MUSIC_BODY_BYTES + 1))
            connection.putheader("Content-Type", "application/octet-stream")
            connection.endheaders()
            response = connection.getresponse()
            payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(response.status, 400)
            self.assertFalse(payload["ok"])
            self.assertIn("过大", payload["error"])
        finally:
            connection.close()
        self.assertFalse((self.music_dir / "big.mp3").exists())


class PlaylistApiTests(unittest.TestCase):
    """播放列表 API：独立临时 data/music，不触碰真实用户文件。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls._temp.name)
        cls.data_dir = cls.base / "data"
        cls.music_dir = cls.data_dir / "music"
        cls.music_dir.mkdir(parents=True)
        cls.catalog = build_catalog()
        cls.catalog.data_dir = cls.data_dir
        cls.server = create_server(
            "127.0.0.1",
            0,
            catalog=cls.catalog,
            music_dir=cls.music_dir,
        )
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
        cls._temp.cleanup()

    def setUp(self) -> None:
        self.catalog.data_dir = self.data_dir
        self.server.catalog = self.catalog
        self.data_dir.mkdir(exist_ok=True)
        for pattern in (
            "playlists.json",
            "playlists.json.lock",
            ".playlists.json.*.tmp",
        ):
            for path in self.data_dir.glob(pattern):
                path.unlink()
        if self.music_dir.exists():
            shutil.rmtree(self.music_dir)
        self.music_dir.mkdir()
        (self.music_dir / "a.mp3").write_bytes(b"audio-a")
        (self.music_dir / "b.ogg").write_bytes(b"audio-b")
        (self.music_dir / "c.wav").write_bytes(b"audio-c")

    def request_json(
        self, path: str, payload: dict | None = None
    ) -> tuple[int, dict]:
        data = (
            None
            if payload is None
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers={"Content-Type": "application/json"} if data else {},
            method="POST" if data is not None else "GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.load(exc)
            finally:
                exc.close()

    def create(self, title: str, **kwargs) -> dict:
        status, payload = self.request_json(
            "/api/playlists", {"action": "create", "title": title, **kwargs}
        )
        self.assertEqual(status, 200, payload)
        self.assertTrue(payload["ok"])
        return payload

    def test_crud_add_remove_and_complete_latest_list_contract(self) -> None:
        status, payload = self.request_json("/api/playlists")
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True, "playlists": []})

        created = self.create("  战斗列表  ", songs=["a.mp3"], mode="loop")
        entry = created["playlist"]
        self.assertEqual(entry["title"], "战斗列表")
        self.assertEqual(created["playlists"], [entry])

        status, updated = self.request_json(
            "/api/playlists",
            {
                "action": "update",
                "playlist": {
                    **entry,
                    "title": "改后标题",
                    "description": "简介",
                    "mode": "single",
                },
            },
        )
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["playlist"]["title"], "改后标题")
        self.assertEqual(updated["playlist"]["mode"], "single")
        self.assertEqual(updated["playlists"], [updated["playlist"]])

        status, single = self.request_json(
            "/api/playlists",
            {"action": "add-songs", "id": entry["id"], "songs": ["b.ogg"]},
        )
        self.assertEqual(status, 200, single)
        self.assertEqual(single["playlist"]["songs"], ["a.mp3", "b.ogg"])
        self.assertEqual(single["duplicates"], [])

        status, multiple = self.request_json(
            "/api/playlists",
            {
                "action": "add-songs",
                "id": entry["id"],
                "songs": ["a.mp3", "c.wav", "b.ogg"],
            },
        )
        self.assertEqual(status, 200, multiple)
        self.assertEqual(
            multiple["playlist"]["songs"], ["a.mp3", "b.ogg", "c.wav"]
        )
        self.assertEqual(multiple["duplicates"], ["a.mp3", "b.ogg"])

        status, removed = self.request_json(
            "/api/playlists",
            {
                "action": "remove-songs",
                "id": entry["id"],
                "songs": ["a.mp3", "c.wav"],
            },
        )
        self.assertEqual(status, 200, removed)
        self.assertEqual(removed["playlist"]["songs"], ["b.ogg"])
        self.assertTrue((self.music_dir / "a.mp3").is_file())
        self.assertTrue((self.music_dir / "c.wav").is_file())

        status, deleted = self.request_json(
            "/api/playlists", {"action": "delete", "id": entry["id"]}
        )
        self.assertEqual(status, 200, deleted)
        self.assertEqual(deleted["deleted_id"], entry["id"])
        self.assertEqual(deleted["playlists"], [])
        self.assertTrue((self.music_dir / "b.ogg").is_file())

    def test_pin_unique_previous_second_and_missing_file_contract(self) -> None:
        first = self.create("甲", songs=["missing.mp3"])["playlist"]
        second = self.create("乙")["playlist"]
        status, pinned = self.request_json(
            "/api/playlists", {"action": "pin", "id": first["id"]}
        )
        self.assertEqual(status, 200, pinned)
        self.assertEqual(
            [item["id"] for item in pinned["playlists"]],
            [first["id"], second["id"]],
        )
        status, pinned = self.request_json(
            "/api/playlists", {"action": "pin", "id": second["id"]}
        )
        self.assertEqual(status, 200, pinned)
        self.assertEqual(
            [item["id"] for item in pinned["playlists"]],
            [second["id"], first["id"]],
        )
        self.assertEqual(
            [item["pinned"] for item in pinned["playlists"]], [True, False]
        )
        self.assertEqual(pinned["playlists"][1]["songs"], ["missing.mp3"])

        status, fetched = self.request_json("/api/playlists")
        self.assertEqual(status, 200)
        self.assertEqual(fetched["playlists"], pinned["playlists"])

    def test_chinese_validation_errors_leave_no_partial_write(self) -> None:
        status, payload = self.request_json(
            "/api/playlists", {"action": "create", "title": "   "}
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("标题", payload["error"])

        entry = self.create("原样保留", songs=["a.mp3"])["playlist"]
        path = self.data_dir / "playlists.json"
        before = path.read_bytes()
        status, payload = self.request_json(
            "/api/playlists",
            {
                "action": "add-songs",
                "id": entry["id"],
                "songs": ["b.ogg", "../outside.mp3"],
            },
        )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("非法的音乐文件名", payload["error"])
        self.assertEqual(path.read_bytes(), before)

        status, payload = self.request_json(
            "/api/playlists", {"action": "unknown", "id": entry["id"]}
        )
        self.assertEqual(status, 400)
        self.assertIn("action", payload["error"])
        self.assertEqual(path.read_bytes(), before)

    def test_playlists_use_current_catalog_data_dir(self) -> None:
        original = self.create("原目录")["playlist"]
        other_data_dir = self.base / "other-data"
        try:
            self.catalog.data_dir = other_data_dir
            status, empty = self.request_json("/api/playlists")
            self.assertEqual(status, 200)
            self.assertEqual(empty["playlists"], [])
            moved = self.create("新目录")
            self.assertNotEqual(moved["playlist"]["id"], original["id"])
            self.assertFalse(
                any(
                    item["title"] == "新目录"
                    for item in json.loads(
                        (self.data_dir / "playlists.json").read_text(
                            encoding="utf-8"
                        )
                    )["playlists"]
                )
            )
            self.assertEqual(
                json.loads(
                    (other_data_dir / "playlists.json").read_text(
                        encoding="utf-8"
                    )
                )["playlists"],
                moved["playlists"],
            )
        finally:
            self.catalog.data_dir = self.data_dir


class UpdateApiTests(unittest.TestCase):
    """v5.06：网页端在线更新端点（不碰外网——ping/apply 全 mock）。"""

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

    def setUp(self) -> None:
        # 清空模块级更新状态，用例间隔离
        import battle_arena.web_server as ws

        with ws._UPDATE_LOCK:
            ws._UPDATE_STATE.update(
                running=False, stage="", done=0, total=0,
                ok=None, message="", restart_required=False,
                already_latest=False,
            )
        self._ws = ws

    def get_json(self, path: str) -> dict:
        with urllib.request.urlopen(
            self.base_url + path, timeout=5
        ) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def post_json(self, path: str) -> dict:
        request = urllib.request.Request(
            self.base_url + path,
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def post_json_status(self, path: str, payload: dict) -> tuple[int, dict]:
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            finally:
                exc.close()

    def test_version_endpoint_returns_dict(self) -> None:
        payload = self.get_json("/api/version")
        self.assertTrue(payload["ok"])
        self.assertIn("version", payload)
        self.assertTrue(payload["web_mode"])
        self.assertIsInstance(payload["version"], dict)

    def test_update_status_initial(self) -> None:
        payload = self.get_json("/api/update/status")
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["running"])
        self.assertIsNone(payload["result"])

    def test_update_channel_endpoint_writes_validated_local_choice(self) -> None:
        from unittest import mock

        from battle_arena import app_update

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "code"
            with mock.patch.object(self._ws, "PROJECT_ROOT", root):
                with self._ws._UPDATE_CHECK_LOCK:
                    self._ws._UPDATE_CHECK_CACHED = {"ok": True, "channel": "github"}
                status, payload = self.post_json_status(
                    "/api/update/channel", {"channel": "gitee"}
                )
                self.assertEqual(status, 200)
                self.assertEqual(payload, {"ok": True, "channel": "gitee"})
                self.assertEqual(app_update.read_update_channel(root), "gitee")
                self.assertIsNone(self._ws._UPDATE_CHECK_CACHED)

                path = root / app_update.UPDATE_CHANNEL_FILE
                before = path.read_bytes()
                for body in ({"channel": "auto"}, {"channel": "gitlab"}, {}):
                    with self.subTest(body=body):
                        status, payload = self.post_json_status(
                            "/api/update/channel", body
                        )
                        self.assertEqual(status, 400)
                        self.assertFalse(payload["ok"])
                        self.assertIn("仅支持 github 或 gitee", payload["error"])
                        self.assertEqual(path.read_bytes(), before)

    def test_update_channel_write_failure_returns_chinese_error(self) -> None:
        from unittest import mock

        from battle_arena import app_update

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "code"
            with mock.patch.object(self._ws, "PROJECT_ROOT", root), mock.patch.object(
                app_update,
                "write_update_channel",
                side_effect=OSError("模拟磁盘写入失败"),
            ):
                status, payload = self.post_json_status(
                    "/api/update/channel", {"channel": "gitee"}
                )
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("保存更新渠道失败", payload["error"])
        self.assertIn("模拟磁盘写入失败", payload["error"])

    def test_update_github_full_flow_with_mocked_apply(self) -> None:
        from unittest import mock

        from battle_arena import app_update

        def fake_apply(code_root, repo=None, branch=None, *, progress=None):
            progress.report("download", 50, 100)
            progress.report("extract", 1, 1)
            progress.report("apply", 1, 1)
            return {"ok": True, "version": {"source": "github:abc"},
                    "restart_required": True}

        with mock.patch.object(
            app_update, "apply_from_github",
            side_effect=fake_apply,
        ) as mocked:
            start = self.post_json("/api/update/github")
            self.assertTrue(start["ok"])  # mock 极快时线程可能已跑完，不断言 running
            # 等后台线程跑完
            deadline = time.time() + 5
            while time.time() < deadline:
                status = self.get_json("/api/update/status")
                if not status["running"]:
                    break
                time.sleep(0.02)
            self.assertTrue(mocked.called)
            # 第一个位置实参 = 项目根（progress 必须经 keyword 传入——v5.05b 教训）
            self.assertEqual(
                Path(mocked.call_args.args[0]).resolve(),
                self._ws.PROJECT_ROOT.resolve(),
            )
            self.assertIn("progress", mocked.call_args.kwargs)
        self.assertFalse(status["running"])
        self.assertTrue(status["ok"])
        self.assertTrue(status["restart_required"])
        # 进度写入了最后一段
        self.assertEqual(status["stage"], "apply")

    def test_update_github_already_latest_flow(self) -> None:
        """v5.07：版本一致时 apply 直接返回 already_latest，不进入下载。"""
        from unittest import mock

        from battle_arena import app_update

        def fake_apply(code_root, repo=None, branch=None, *, progress=None):
            progress.report("check", 1, 1)
            return {
                "ok": True,
                "already_latest": True,
                "restart_required": False,
                "version": {"source": "github:abc"},
                "message": "本地已是最新版本，无需更新",
            }

        with mock.patch.object(
            app_update, "apply_from_github", side_effect=fake_apply
        ):
            self.post_json("/api/update/github")
            deadline = time.time() + 5
            while time.time() < deadline:
                status = self.get_json("/api/update/status")
                if not status["running"]:
                    break
                time.sleep(0.02)
        self.assertFalse(status["running"])
        self.assertTrue(status["ok"])
        self.assertTrue(status["already_latest"])
        self.assertFalse(status["restart_required"])
        self.assertIn("已是最新", status["message"])
        # 只到 check 段，没有 download
        self.assertEqual(status["stage"], "check")

    def test_update_github_idempotent_while_running(self) -> None:
        from unittest import mock

        from battle_arena import app_update

        release = threading.Event()

        def fake_apply(code_root, **kwargs):
            progress = kwargs["progress"]
            progress.report("download", 1, 10)
            release.wait(timeout=5)
            return {"ok": True, "version": {}, "restart_required": True}

        with mock.patch.object(
            app_update, "apply_from_github", side_effect=fake_apply
        ):
            start = self.post_json("/api/update/github")
            self.assertTrue(start["running"])
            second = self.post_json("/api/update/github")
            self.assertTrue(second["running"])  # 幂等：返回当前状态而非二次启动
            release.set()
            deadline = time.time() + 5
            while time.time() < deadline:
                status = self.get_json("/api/update/status")
                if not status["running"]:
                    break
                time.sleep(0.02)
            self.assertTrue(status["ok"])

    def test_resolve_port_explicit_passthrough(self) -> None:
        from battle_arena.web_server import resolve_port

        self.assertEqual(resolve_port(9123), 9123)
        self.assertEqual(resolve_port(0), 0)

    # ------------------------------------------------- v5.19：版本信息与检查端点

    def test_version_endpoint_has_release_fields(self) -> None:
        payload = self.get_json("/api/version")
        version = payload["version"]
        # 开发树（本仓库有 git 历史）应推导出版本号与说明
        self.assertRegex(str(version.get("version") or ""), r"^V\d+\.\d+$")
        self.assertTrue(str(version.get("notes") or ""))
        self.assertTrue(version.get("version_time") or version.get("applied_at"))

    def test_update_check_endpoint_and_cache(self) -> None:
        from unittest import mock

        from battle_arena import app_update

        result = {
            "ok": True,
            "update_available": True,
            "remote": {"sha": "f" * 40, "version": "V5.19", "notes": "n"},
            "local": {"version": "V5.18"},
        }
        # 重置模块级缓存
        with self._ws._UPDATE_CHECK_LOCK:
            self._ws._UPDATE_CHECK_CACHED = None
        with mock.patch.object(
            app_update, "check_for_update", return_value=result
        ) as mocked:
            first = self.get_json("/api/update/check")
            second = self.get_json("/api/update/check")
        self.assertTrue(first["ok"])
        self.assertTrue(first["update_available"])
        self.assertEqual(first["remote"]["version"], "V5.19")
        self.assertEqual(second, first)
        self.assertEqual(mocked.call_count, 1)  # 5 分钟内命中缓存

    def test_update_check_dev_tree_and_error_not_cached(self) -> None:
        from unittest import mock

        from battle_arena import app_update

        with self._ws._UPDATE_CHECK_LOCK:
            self._ws._UPDATE_CHECK_CACHED = None
        dev = {"ok": True, "update_available": False, "dev_tree": True, "local": {}}
        with mock.patch.object(
            app_update, "check_for_update", return_value=dev
        ) as mocked:
            self.get_json("/api/update/check")
            self.get_json("/api/update/check")
        self.assertEqual(mocked.call_count, 2)  # dev_tree 不缓存
        failed = {"ok": False, "error": "网络错误"}
        with mock.patch.object(
            app_update, "check_for_update", return_value=failed
        ) as mocked_fail:
            self.get_json("/api/update/check")
            self.get_json("/api/update/check")
        self.assertEqual(mocked_fail.call_count, 2)  # 失败不缓存
        with self._ws._UPDATE_CHECK_LOCK:
            self.assertIsNone(self._ws._UPDATE_CHECK_CACHED)

    # ------------------------------------------------- v5.19：守护/自重启握手

    _FLAGS = ("update_hold.flag", "update_restart.flag")

    def _cleanup_flags(self) -> None:
        for name in self._FLAGS:
            (self._ws.PROJECT_ROOT.parent / name).unlink(missing_ok=True)

    def _wait_update_idle(self) -> dict:
        deadline = time.time() + 5
        status = None
        while time.time() < deadline:
            status = self.get_json("/api/update/status")
            if not status["running"]:
                return status
            time.sleep(0.02)
        return status

    def test_handshake_flags_daemon_success(self) -> None:
        """守护模式成功：apply 期间 hold 存在；结束 hold 删除、restart 置位。"""
        from unittest import mock

        from battle_arena import app_update

        self._cleanup_flags()
        try:
            observed = {}

            def fake_apply(code_root, repo=None, branch=None, *, progress=None):
                observed["hold_during"] = self._ws._HOLD_FLAG.exists()
                observed["restart_during"] = self._ws._RESTART_FLAG.exists()
                return {
                    "ok": True, "already_latest": False,
                    "restart_required": True, "version": {},
                }

            with mock.patch.object(
                app_update, "apply_from_github", side_effect=fake_apply
            ), mock.patch.dict(
                os.environ, {"BATTLE_ARENA_WEB_DAEMON": "1"}
            ):
                self.post_json("/api/update/github")
                status = self._wait_update_idle()
            self.assertTrue(status["ok"])
            self.assertTrue(observed["hold_during"])
            self.assertFalse(observed["restart_during"])
            self.assertFalse(self._ws._HOLD_FLAG.exists())
            self.assertTrue(self._ws._RESTART_FLAG.exists())
        finally:
            self._cleanup_flags()

    def test_handshake_flags_failure_and_latest_write_nothing(self) -> None:
        from unittest import mock

        from battle_arena import app_update

        self._cleanup_flags()
        try:
            def boom(code_root, repo=None, branch=None, *, progress=None):
                raise app_update.UpdateError("boom")

            with mock.patch.object(
                app_update, "apply_from_github", side_effect=boom
            ), mock.patch.dict(
                os.environ, {"BATTLE_ARENA_WEB_DAEMON": "1"}
            ):
                self.post_json("/api/update/github")
                status = self._wait_update_idle()
            self.assertFalse(status["result"])
            self.assertFalse(self._ws._HOLD_FLAG.exists())
            self.assertFalse(self._ws._RESTART_FLAG.exists())

            def latest(code_root, repo=None, branch=None, *, progress=None):
                return {
                    "ok": True, "already_latest": True,
                    "restart_required": False, "version": {},
                }

            with mock.patch.object(
                app_update, "apply_from_github", side_effect=latest
            ), mock.patch.dict(
                os.environ, {"BATTLE_ARENA_WEB_DAEMON": "1"}
            ):
                self.post_json("/api/update/github")
                self._wait_update_idle()
            self.assertFalse(self._ws._RESTART_FLAG.exists())
        finally:
            self._cleanup_flags()

    def test_respawn_args_and_wait_port_free(self) -> None:
        import socket as _socket

        args = self._ws._respawn_args("127.0.0.1", 8321)
        self.assertIn("-m", args)
        self.assertEqual(args[args.index("--port") + 1], "8321")
        self.assertNotIn("--open", args)

        # 端口被占时 _wait_port_free 超时返回 False（timeout 极短）
        server = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
        try:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            port = server.getsockname()[1]
            self.assertFalse(self._ws._wait_port_free(port, timeout=0.3))
        finally:
            server.close()

    def test_guardian_respects_update_handshake(self) -> None:
        """守护（v5.19）：hold 期间改代码不重启；restart flag 强制重启一次。

        在临时项目里跑真实 reload_server（缩轮询间隔），不触碰真实项目。
        """
        import shutil
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        from battle_arena import reload_server

        poll_seconds = 0.05
        startup_window = 1.0
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pkg = root / "battle_arena"
            pkg.mkdir()
            shutil.copy(reload_server.__file__, pkg / "reload_server.py")
            (pkg / "__init__.py").write_text("", encoding="utf-8")
            (root / "sgs_v2").mkdir()
            entry = pkg / "__main__.py"

            def child_script(marker: str) -> str:
                return (
                    "import os, pathlib, time\n"
                    f"root = pathlib.Path({str(root)!r})\n"
                    "(root / 'child.pid').write_text(str(os.getpid()))\n"
                    f"(root / {marker!r}).write_text('ran')\n"
                    "deadline = time.monotonic() + 60\n"
                    "while not (root / 'stop').exists() "
                    "and time.monotonic() < deadline:\n"
                    "    time.sleep(0.05)\n"
                    "(root / 'child_done').write_text('done')\n"
                )

            # reload_server._flag_path = 项目根（root）的 parent——临时项目
            # 结构 root/battle_arena 两级，与真实仓库一致。
            hold = root.parent / "update_hold.flag"
            restart = root.parent / "update_restart.flag"
            # 子进程入口必须在守护启动前就位（`python -m battle_arena web`
            # 会执行它；缺失会让首个子进程启动失败走 _FAILED 分支）。
            entry.write_text(child_script("child_ran"), encoding="utf-8")
            (root / "run_guardian.py").write_text(
                "import sys\n"
                "from battle_arena import reload_server\n"
                f"reload_server._POLL_SECONDS = {poll_seconds}\n"
                f"reload_server._STARTUP_WINDOW_SECONDS = {startup_window}\n"
                "sys.exit(reload_server.run_with_reload(host='127.0.0.1', port=0))\n",
                encoding="utf-8",
            )
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            env.pop("PYTHONPATH", None)
            guardian = subprocess.Popen(
                [sys.executable, "-u", str(root / "run_guardian.py")],
                cwd=str(root), env=env,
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
                # ① 正常启动
                self.assertTrue(
                    wait_until((root / "child_ran").exists, 15),
                    f"守护进程应正常启动子进程：\n{lines}",
                )

                # ② hold 期间改 watched 文件：不重启（暂缓）
                hold.write_text("", encoding="utf-8")
                entry.write_text(child_script("child_ran_hold"), encoding="utf-8")
                time.sleep(poll_seconds * 25)
                self.assertFalse(
                    (root / "child_ran_hold").exists(),
                    f"hold 期间不应重启子进程：\n{lines}",
                )
                self.assertTrue(
                    wait_until(
                        lambda: any("暂缓重启" in line for line in lines), 5
                    ),
                    f"守护进程应报告暂缓：\n{lines}",
                )

                # ③ 撤 hold + restart flag：强制重启一次
                hold.unlink()
                restart.write_text("", encoding="utf-8")
                self.assertTrue(
                    wait_until((root / "child_ran_hold").exists, 15),
                    f"restart flag 应触发重启：\n{lines}",
                )
                self.assertTrue(
                    wait_until(
                        lambda: any("在线更新完成" in line for line in lines), 5
                    ),
                    f"守护进程应报告在线更新完成：\n{lines}",
                )
                self.assertFalse(restart.exists(), "restart flag 应被消费")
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
                        wait_until((root / "child_done").exists, 5)
                reader.join(timeout=5)
                if not reader.is_alive():
                    guardian.stdout.close()


    def test_resolve_port_band_by_repo_name(self) -> None:
        from unittest import mock
        from battle_arena.web_server import resolve_port

        with mock.patch.object(
            self._ws, "PROJECT_ROOT", Path("F:/game/san simulator/battle_arena")
        ):
            port = resolve_port()
            self.assertTrue(8300 <= port <= 8500)
        with mock.patch.object(
            self._ws, "PROJECT_ROOT", Path("D:/'san simulator'-clone/battle_arena")
        ):
            port = resolve_port()
            self.assertTrue(8700 <= port <= 9000)

    def test_resolve_port_exhausted_prints_and_exits(self) -> None:
        import contextlib
        import io
        from unittest import mock

        from battle_arena import web_server as ws

        class _DeadSocket:
            def __init__(self, *args, **kwargs) -> None:
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args) -> None:
                pass

            def bind(self, address) -> None:
                raise OSError("occupied")

        with mock.patch.object(
            ws, "PROJECT_ROOT", Path("D:/'san simulator'-clone/battle_arena")
        ), mock.patch.object(ws.socket, "socket", _DeadSocket), contextlib.redirect_stdout(
            io.StringIO()
        ) as out:
            with self.assertRaises(SystemExit) as ctx:
                ws.resolve_port()
        self.assertEqual(ctx.exception.code, 1)
        self.assertIn(
            "计划的端口段（8700~9000）无可用端口，请清理后台进程再尝试运行程序",
            out.getvalue(),
        )


class EquipmentApiTests(unittest.TestCase):
    """装备库路由（v5.33）：data 目录指向临时目录，绝不写真实 data/。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._temp = tempfile.TemporaryDirectory()
        cls.data_dir = Path(cls._temp.name) / "data"
        cls.data_dir.mkdir()
        # 装备目录 / 特技元数据是随库只读文件，写入临时 data/ 供加载。
        (cls.data_dir / "equipment_catalog.json").write_text(
            json.dumps(forge_catalog(), ensure_ascii=False), encoding="utf-8"
        )
        (cls.data_dir / "equipment_skills.json").write_text(
            json.dumps(list(forge_skills().values()), ensure_ascii=False),
            encoding="utf-8",
        )
        # 目录引用来自真实只读库，所有装备写入都重定向到临时 data/。
        catalog = build_catalog()
        catalog.data_dir = cls.data_dir
        cls.server = create_server("127.0.0.1", 0, catalog=catalog)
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
        cls._temp.cleanup()

    def setUp(self) -> None:
        path = self.data_dir / "equipment_data.json"
        if path.exists():
            path.unlink()

    def get_json(self, path: str) -> dict:
        with urllib.request.urlopen(
            self.base_url + path, timeout=5
        ) as response:
            self.assertEqual(response.status, 200)
            return json.load(response)

    def post_json(self, path: str, payload: dict) -> tuple[int, dict]:
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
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

    def test_get_equipment_contract(self) -> None:
        payload = self.get_json("/api/equipment")
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["items"], [])
        self.assertEqual(payload["holders"], {})
        self.assertEqual(
            sorted(payload["forge_slots"]),
            ["armor", "mount", "treasure", "weapon"],
        )
        for value in payload["forge_slots"].values():
            self.assertIsNone(value)
        self.assertIsNone(payload["last_forge"])
        self.assertEqual(payload["capacity"], 300)
        self.assertEqual(
            set(payload["catalog"]),
            {"types", "attributes", "qualities", "names", "skills"},
        )
        self.assertEqual(
            [item["id"] for item in payload["catalog"]["types"]], ["weapon"]
        )
        self.assertIn("eq_man_li", payload["catalog"]["skills"])
        self.assertEqual(
            set(payload["catalog"]["skills"]["eq_man_li"]),
            {
                "name",
                "slot",
                "tier",
                "category",
                "description",
                "implemented",
                "effect",
            },
        )

    def test_forge_then_equip_unequip_discard(self) -> None:
        status, payload = self.post_json(
            "/api/equipment", {"action": "forge", "type": "weapon"}
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        outcome = payload["outcome"]
        self.assertEqual(outcome["kind"], "first")
        item_id = outcome["item_id"]
        self.assertEqual(payload["forge_slots"]["weapon"], item_id)
        self.assertEqual(len(payload["items"]), 1)
        self.assertEqual(payload["generals"], [])
        self.assertEqual(payload["capacity"], 300)
        # 已落盘到临时 data/，GET 与 POST 状态一致。
        stored = json.loads(
            (self.data_dir / "equipment_data.json").read_text(encoding="utf-8")
        )
        self.assertIn(item_id, stored["items"])
        fetched = self.get_json("/api/equipment")
        self.assertEqual([item["id"] for item in fetched["items"]], [item_id])

        # 穿戴：响应带受影响武将的公开条目（按 uid 取自重载后的目录）。
        uid = "my_shield_commander"
        status, payload = self.post_json(
            "/api/equipment",
            {"action": "equip", "item_id": item_id, "uid": uid},
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            payload["holders"],
            {uid: {"weapon": item_id, "armor": None, "mount": None, "treasure": None}},
        )
        self.assertEqual(
            [entry["uid"] for entry in payload["generals"]], [uid]
        )

        status, payload = self.post_json(
            "/api/equipment", {"action": "unequip", "item_id": item_id}
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["holders"], {})
        self.assertEqual(
            [entry["uid"] for entry in payload["generals"]], [uid]
        )

        status, payload = self.post_json(
            "/api/equipment", {"action": "discard", "item_id": item_id}
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["items"], [])
        self.assertIsNone(payload["forge_slots"]["weapon"])
        self.assertEqual(payload["generals"], [])

    def test_equip_conflicts_and_forge_slot_route(self) -> None:
        _, first = self.post_json(
            "/api/equipment", {"action": "forge", "type": "weapon"}
        )
        first_id = first["outcome"]["item_id"]
        # 放下锻造位（item_id 可空）后再锻第二件：空位首锻必成功。
        status, payload = self.post_json(
            "/api/equipment",
            {"action": "set-forge-slot", "type": "weapon", "item_id": None},
        )
        self.assertEqual(status, 200)
        self.assertIsNone(payload["forge_slots"]["weapon"])
        _, second = self.post_json(
            "/api/equipment", {"action": "forge", "type": "weapon"}
        )
        second_id = second["outcome"]["item_id"]
        self.assertNotEqual(first_id, second_id)

        uid_a = "my_shield_commander"
        uid_b = "my_shield_deputy"
        _, payload = self.post_json(
            "/api/equipment",
            {"action": "equip", "item_id": first_id, "uid": uid_a},
        )
        self.assertEqual(payload["holders"][uid_a]["weapon"], first_id)
        # 一将每类一件、一件一人：给 uid_b 穿第二件武器互不影响。
        _, payload = self.post_json(
            "/api/equipment",
            {"action": "equip", "item_id": second_id, "uid": uid_b},
        )
        self.assertEqual(
            [entry["uid"] for entry in payload["generals"]], [uid_b]
        )
        self.assertEqual(
            payload["holders"],
            {
                uid_a: {"weapon": first_id, "armor": None, "mount": None, "treasure": None},
                uid_b: {"weapon": second_id, "armor": None, "mount": None, "treasure": None},
            },
        )
        # 顶替：把 uid_a 手里的 first_id 穿给已持有 second_id 的 uid_b——
        # 原持有者 uid_a 被卸下，uid_b 的旧同类型装备也被卸下。
        _, payload = self.post_json(
            "/api/equipment",
            {"action": "equip", "item_id": first_id, "uid": uid_b},
        )
        self.assertEqual(
            sorted(entry["uid"] for entry in payload["generals"]),
            sorted([uid_a, uid_b]),
        )
        self.assertEqual(
            payload["holders"],
            {uid_b: {"weapon": first_id, "armor": None, "mount": None, "treasure": None}},
        )
        # 放入锻造位不改穿戴关系。
        _, payload = self.post_json(
            "/api/equipment",
            {"action": "set-forge-slot", "type": "weapon", "item_id": first_id},
        )
        self.assertEqual(payload["forge_slots"]["weapon"], first_id)
        self.assertEqual(payload["holders"][uid_b]["weapon"], first_id)

    def test_equipment_validation_errors(self) -> None:
        status, payload = self.post_json("/api/equipment", {"action": "rename"})
        self.assertEqual(status, 400)
        self.assertFalse(payload["ok"])
        self.assertIn("action", payload["error"])
        for action in ("forge", "set-forge-slot"):
            status, payload = self.post_json(
                "/api/equipment", {"action": action, "type": "potion"}
            )
            self.assertEqual(status, 400)
            self.assertEqual(payload["error"], "锻造位类型无效")
        for action in ("equip", "unequip", "discard"):
            status, payload = self.post_json(
                "/api/equipment", {"action": action, "item_id": "e999999"}
            )
            self.assertEqual(status, 400)
            self.assertEqual(payload["error"], "装备不存在")
        status, payload = self.post_json(
            "/api/equipment",
            {"action": "set-forge-slot", "type": "weapon", "item_id": "e999999"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"], "装备不存在")
        _, payload = self.post_json(
            "/api/equipment", {"action": "forge", "type": "weapon"}
        )
        item_id = payload["outcome"]["item_id"]
        status, payload = self.post_json(
            "/api/equipment",
            {"action": "equip", "item_id": item_id, "uid": "ghost_uid"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(payload["error"], "武将不存在")


if __name__ == "__main__":
    unittest.main()

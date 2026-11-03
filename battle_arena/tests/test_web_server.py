# -*- coding:utf-8 -*-
"""网页 HTTP API 测试。"""

from __future__ import annotations

import json
import threading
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

    def test_index_is_served(self) -> None:
        with urllib.request.urlopen(
            self.base_url + "/", timeout=5
        ) as response:
            self.assertEqual(response.status, 200)
            body = response.read().decode("utf-8")
        self.assertIn("三国演武场", body)


if __name__ == "__main__":
    unittest.main()

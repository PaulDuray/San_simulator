# -*- coding:utf-8 -*-
"""AI 导入管线测试（v5.39 P3）：提示词路由 / 校验 / 冒烟 / 测试实跑 / 端点链路。

提示词的单一事实源是 ``.agents/skills/sanzhan-skill-maker``；本文件同时
守门 routing.json 的锚点与「冒烟、测试实跑不写真实数据」的隔离约定。
"""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from battle_arena import skill_pipeline
from battle_arena.ai_import import _catalog_summary, parse_ai_response
from battle_arena.web_data import DATA_DIR, build_catalog
from battle_arena.web_server import create_server

# 主会话 2026-12-28 对基线代码做真实 AI 实测得到的第二轮返回样例
# （C:\Users\...\Temp\zcode-v539\baseline_raw_round2.json 第 2 条，原文拷贝）。
BASELINE_RAW_CREATE = (
    '{"action":"create","message":"已生成三战库战法【测试·破军斩】：主动战法，'
    '发动率 40%，对随机敌军单体造成一次兵刃伤害（伤害率 180%）。",'
    '"destination":"main","kind":"skill","skill":{"id":"po_jun_zhan",'
    '"name":"测试·破军斩","type":"ACTIVE","activation_chance":0.4,'
    '"target":"SINGLE_RANDOM_ENEMY","damage":{"type":"WEAPON","coefficient":1.8}},'
    '"skill_config":{"description":"对敌军单体发动一次猛烈的攻击（伤害率180%，'
    '受武力影响）。","tags":{"effect":["伤害"],"damage_type":["兵刃"],'
    '"damage_state":[],"target":["敌军"],"scope":["单体"],"control":[],'
    '"buff":[],"debuff":[]}}}'
)

# 基线系统提示词长度（主会话实测：整篇教程拼接 + 90k 截断）。
BASELINE_PROMPT_CHARS = 103_132

QUERY_DAMAGE = (
    "战法名：破军斩（战法类型：主动，发动率：40%）："
    "对敌军单体造成兵刃伤害（伤害率180%，受武力影响）。"
)
QUERY_KEYWORD_HEAVY = (
    "指挥，被动，兵种，阵法，突击，准备，一回合准备，两段，转移，偷取，"
    "驱散，净化，免疫，移除，立即发动，倒戈，攻心，会心，奇谋，连击，"
    "规避，抵御，先攻，反击，灼烧，水攻，中毒，沙暴，溃逃，叛逃，伪报，"
    "计穷，缴械，震慑，威慑，混乱，挑拨，破绽，军令"
)


def skill_entry(**overrides) -> dict:
    payload = {
        "id": "pipeline_demo_skill",
        "name": "管线测试战法",
        "type": "ACTIVE",
        "activation_chance": 0.4,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
    }
    payload.update(overrides)
    return payload


def full_tags() -> dict:
    return {
        "effect": ["伤害"],
        "damage_type": ["兵刃"],
        "damage_state": [],
        "target": ["敌军"],
        "scope": ["全体"],
        "control": [],
        "buff": [],
        "debuff": [],
    }


def _data_snapshot() -> dict[str, tuple[int, float]]:
    return {
        path.name: (path.stat().st_size, path.stat().st_mtime)
        for path in DATA_DIR.glob("*.json")
    }


class PromptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.summary = _catalog_summary(build_catalog())

    def build(self, user_text: str) -> str:
        return skill_pipeline.build_system_prompt(self.summary, user_text)

    def test_prompt_contains_rules_r6_sentence(self) -> None:
        prompt = self.build(QUERY_DAMAGE)
        self.assertIn("references/rules.md 全文", prompt)
        self.assertIn("一律用 `ACTION_START_SKILLS`", prompt)

    def test_prompt_contains_routed_section_heading(self) -> None:
        prompt = self.build(QUERY_DAMAGE)
        self.assertIn("指南章节 CUSTOM_SKILLS 4.4.1", prompt)
        self.assertIn("受属性影响”的语义判定", prompt)

    def test_prompt_respects_length_cap(self) -> None:
        for query in (QUERY_DAMAGE, QUERY_KEYWORD_HEAVY, "你好"):
            prompt = self.build(query)
            self.assertLess(
                len(prompt),
                skill_pipeline.MAX_PROMPT_CHARS,
                f"提示词超上限：{len(prompt)}",
            )
            self.assertLess(len(prompt), BASELINE_PROMPT_CHARS)

    def test_prompt_has_no_full_tutorial(self) -> None:
        prompt = self.build(QUERY_KEYWORD_HEAVY)
        # 整篇教程拼接的标记性内容不应出现：generals 教程正文
        # （其标题会出现在任务说明里，用正文标记）、skills 教程未被
        # 路由的章节（§9 自检）、旧提示词的拼接标题。
        self.assertNotIn("本文只讲**武将**", prompt)
        self.assertNotIn("9. 添加、运行与自检", prompt)
        self.assertNotIn("教程全文", prompt)
        self.assertNotIn("===== CUSTOM_GENERALS.md =====", prompt)

    def test_prompt_inventory_lists_event_names(self) -> None:
        prompt = self.build(QUERY_DAMAGE)
        self.assertIn("ACTION_START_SKILLS", prompt)
        self.assertIn("BEFORE_DAMAGE_DEALT", prompt)

    def test_prompt_degrades_without_skill_dir(self) -> None:
        saved_cache = dict(skill_pipeline._SCRIPT_CACHE)
        skill_pipeline._SCRIPT_CACHE.clear()
        try:
            with tempfile.TemporaryDirectory() as temp:
                with patch.object(
                    skill_pipeline,
                    "SKILL_MAKER_DIR",
                    Path(temp) / "missing",
                ):
                    self.assertIsNone(skill_pipeline.skill_maker_dir())
                    prompt = self.build(QUERY_DAMAGE)
            self.assertIn("降级模式：未找到战法制作 skill 文件", prompt)
            self.assertNotIn("references/rules.md 全文", prompt)
            self.assertIn("ACTION_START_SKILLS", prompt)  # 运行时清单仍可用
        finally:
            skill_pipeline._SCRIPT_CACHE.clear()
            skill_pipeline._SCRIPT_CACHE.update(saved_cache)


class RoutingGuardTests(unittest.TestCase):
    def test_routing_entries_resolve_to_sections(self) -> None:
        routing = skill_pipeline.load_routing()
        self.assertGreaterEqual(len(routing), 20)
        guide = skill_pipeline._load_skill_script("guide_section.py")
        self.assertIsNotNone(guide)
        for rule in routing:
            with self.subTest(doc=rule["doc"], anchor=rule["anchor"]):
                self.assertIn(rule["doc"], skill_pipeline.DOC_PATHS)
                self.assertTrue(rule["keywords"])
                text = guide.read_section(
                    skill_pipeline.REPO_ROOT / skill_pipeline.DOC_PATHS[rule["doc"]],
                    rule["anchor"],
                )
                self.assertTrue(text, "锚点在指南大纲里定位不到章节")
                heading = text.splitlines()[0]
                self.assertTrue(
                    rule["anchor"].split(".")[0] in heading
                    or rule["anchor"] in heading,
                    f"章节标题对不上锚点：{heading!r}",
                )

    def test_routing_invalid_entries_are_dropped(self) -> None:
        saved_cache = dict(skill_pipeline._SCRIPT_CACHE)
        skill_pipeline._SCRIPT_CACHE.clear()
        try:
            with tempfile.TemporaryDirectory() as temp:
                fake = Path(temp)
                (fake / "references").mkdir()
                # 补齐 skill 目录的必需文件，让 load_routing 走解析路径。
                (fake / "SKILL.md").write_text("x", encoding="utf-8")
                (fake / "references" / "rules.md").write_text("x", encoding="utf-8")
                (fake / "references" / "cheatsheet.md").write_text(
                    "x", encoding="utf-8"
                )
                (fake / "references" / "routing.json").write_text(
                    json.dumps(
                        [
                            {"anchor": "4.4.1", "keywords": ["伤害"],
                             "doc": "CUSTOM_SKILLS"},
                            {"anchor": "", "keywords": ["x"], "doc": "CUSTOM_SKILLS"},
                            {"anchor": "1.1", "keywords": [], "doc": "CUSTOM_SKILLS"},
                            {"anchor": "1.1", "keywords": ["x"], "doc": "NOWHERE"},
                            {"anchor": "4.4.1", "keywords": ["伤害"],
                             "doc": "CUSTOM_SKILLS", "label": "重复锚点"},
                        ]
                    ),
                    encoding="utf-8",
                )
                with patch.object(
                    skill_pipeline, "SKILL_MAKER_DIR", fake
                ), patch.object(
                    skill_pipeline,
                    "DOC_PATHS",
                    {
                        "CUSTOM_SKILLS": Path(
                            "Guide/自定义武将和战法教程/CUSTOM_SKILLS.md"
                        )
                    },
                ):
                    routing = skill_pipeline.load_routing()
                    # 无锚点 / 无关键词 / 未知文档被丢弃；同锚点重复条目
                    # 在路由取章节时按 (doc, anchor) 去重，这里保留两条。
                    self.assertEqual(len(routing), 2)
                    self.assertEqual({item["anchor"] for item in routing},
                                     {"4.4.1"})
        finally:
            skill_pipeline._SCRIPT_CACHE.clear()
            skill_pipeline._SCRIPT_CACHE.update(saved_cache)


class ValidationTests(unittest.TestCase):
    def test_unknown_top_key_is_reported(self) -> None:
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(heal={"amount": 500}),
            {"description": "介绍", "tags": full_tags()},
            "test",
        )
        self.assertTrue(
            any("顶层未知键" in problem and "heal" in problem for problem in problems),
            problems,
        )

    def test_empty_description_is_reported(self) -> None:
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(),
            {"description": "  ", "tags": full_tags()},
            "test",
        )
        self.assertTrue(
            any("description" in problem for problem in problems), problems
        )

    def test_main_destination_autofills_custom_group(self) -> None:
        config = {"description": "介绍", "tags": full_tags()}
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(), config, "main"
        )
        self.assertEqual(problems, [])
        self.assertEqual(config["library_group"], "custom")

    def test_main_destination_rejects_wrong_group(self) -> None:
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(),
            {"description": "介绍", "tags": full_tags(), "library_group": "main"},
            "main",
        )
        self.assertTrue(
            any("library_group" in problem for problem in problems), problems
        )

    def test_parse_error_is_reported(self) -> None:
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(type="WHAT"),
            {"description": "介绍", "tags": full_tags()},
            "test",
        )
        self.assertTrue(
            any("解析失败" in problem for problem in problems), problems
        )

    def test_valid_proposal_passes(self) -> None:
        config = {"description": "介绍", "tags": full_tags()}
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(), config, "test"
        )
        self.assertEqual(problems, [])

    def test_baseline_sample_passes_validation(self) -> None:
        # 主会话实测的真实返回样例：第二轮（用户已回答写主库）不被
        # 强制校验误拦；library_group 缺省自动补 custom。
        proposal = parse_ai_response(BASELINE_RAW_CREATE)
        self.assertEqual(proposal["destination"], "main")
        problems = skill_pipeline.validate_skill_proposal(
            proposal["skill"], proposal["skill_config"], proposal["destination"]
        )
        self.assertEqual(problems, [])
        self.assertEqual(proposal["skill_config"]["library_group"], "custom")

    def test_missing_test_file_is_a_proposal_problem(self) -> None:
        proposal = parse_ai_response(BASELINE_RAW_CREATE)
        problems = skill_pipeline.skill_proposal_problems(proposal)
        self.assertEqual(len(problems), 1)
        self.assertIn("test_file", problems[0])

    def test_bad_destination_is_reported(self) -> None:
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(), {"description": "介绍", "tags": full_tags()}, "main?"
        )
        self.assertEqual(
            problems, ["写入分类必须是 main（三战）或 test（测试）"]
        )


class SmokeTests(unittest.TestCase):
    def test_smoke_returns_stats_without_writing_data(self) -> None:
        before = _data_snapshot()
        result = skill_pipeline.smoke_proposal(skill_entry(), seeds=3)
        after = _data_snapshot()
        self.assertEqual(before, after, "冒烟不得读写真实 data/ 文件")
        self.assertTrue(result["ok"], result["errors"])
        self.assertEqual(result["seeds"], 3)
        for key in (
            "casts", "triggers", "damage_total", "healing_total",
            "state_applied", "rounds_avg", "errors",
        ):
            self.assertIn(key, result)
        self.assertGreater(result["damage_total"], 0, "伤害统计应非零")

    def test_smoke_without_id_reports_error(self) -> None:
        result = skill_pipeline.smoke_proposal({"name": "无 ID"}, seeds=1)
        self.assertFalse(result["ok"])
        self.assertTrue(result["errors"])


class TestRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temp.cleanup()

    def proposal_with_test(self, content: str) -> dict:
        return {
            "action": "create",
            "kind": "skill",
            "destination": "test",
            "skill": skill_entry(id="tr_demo_skill"),
            "skill_config": {"description": "介绍", "tags": full_tags()},
            "test_file": {
                "filename": "test_tr_demo_skill.py",
                "content": content,
            },
        }

    def run_file(self, proposal: dict, **kwargs) -> dict:
        with patch.object(
            skill_pipeline, "TEST_RUN_ROOT", self.root / "zcode-ai-test"
        ):
            return skill_pipeline.run_ai_test_file(proposal, "unittest-token", **kwargs)

    def test_passing_file(self) -> None:
        before = _data_snapshot()
        result = self.run_file(self.proposal_with_test(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        import json\n"
            "        from pathlib import Path\n"
            "        raw = json.loads((Path(__file__).resolve().parents[1]\n"
            "                         / 'data' / 'skills.json')\n"
            "                        .read_text(encoding='utf-8'))\n"
            "        self.assertIn('wan_jun_qu_jiang', raw['skill_library'])\n"
            "\n\nif __name__ == '__main__':\n    unittest.main()\n"
        ))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["ran"], 1)
        self.assertEqual(result["failed"], 0)
        self.assertFalse(list((self.root / "zcode-ai-test").rglob("*")))
        self.assertEqual(_data_snapshot(), before, "测试实跑不得写真实 data/")

    def test_failing_file(self) -> None:
        result = self.run_file(self.proposal_with_test(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_fail(self):\n"
            "        self.fail('故意失败')\n"
            "\n\nif __name__ == '__main__':\n    unittest.main()\n"
        ))
        self.assertFalse(result["ok"])
        self.assertEqual(result["ran"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertTrue(result["errors"])
        self.assertIn("故意失败", result["output_tail"])

    def test_timeout_is_killed(self) -> None:
        result = self.run_file(self.proposal_with_test(
            "import time, unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_sleep(self):\n"
            "        time.sleep(30)\n"
            "\n\nif __name__ == '__main__':\n    unittest.main()\n"
        ), timeout=4)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("超时" in error for error in result["errors"]), result["errors"]
        )

    def test_empty_content_reports_error(self) -> None:
        proposal = self.proposal_with_test("   ")
        result = self.run_file(proposal)
        self.assertFalse(result["ok"])
        self.assertTrue(result["errors"])

    def test_skill_is_written_into_copy_not_real_data(self) -> None:
        # 副本里的测试能读到提案战法（写进副本的 test_skills.json），
        # 而真实 data/test_skills.json 不出现该 ID。
        proposal = self.proposal_with_test(
            "import json, unittest\n"
            "from pathlib import Path\n\n\nclass T(unittest.TestCase):\n"
            "    def test_copy_has_skill(self):\n"
            "        raw = json.loads((Path(__file__).resolve().parents[1]\n"
            "                         / 'data' / 'test_skills.json')\n"
            "                        .read_text(encoding='utf-8'))\n"
            "        self.assertIn('tr_demo_skill', raw['skill_library'])\n"
            "\n\nif __name__ == '__main__':\n    unittest.main()\n"
        )
        result = self.run_file(proposal)
        self.assertTrue(result["ok"], result["output_tail"])
        saved = json.loads(
            (DATA_DIR / "test_skills.json").read_text(encoding="utf-8")
        )
        self.assertNotIn("tr_demo_skill", saved["skill_library"])


class EndpointChainTests(unittest.TestCase):
    """chat → smoke → test-run → import 全链路（网络 mock，服务指向临时数据副本）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        cls.data_dir = Path(cls.temp.name) / "data"
        cls.tests_dir = Path(cls.temp.name) / "tests-dump"
        shutil.copytree(DATA_DIR, cls.data_dir)
        cls.tests_dir.mkdir()
        cls.settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        cls.raw_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "action": "create",
                                "message": "已生成战法提案。",
                                "destination": "main",
                                "kind": "skill",
                                "breakdown": [
                                    {
                                        "text": "对敌军单体造成兵刃伤害（伤害率180%）",
                                        "timing": "主动发动",
                                        "target": "自身 → 随机敌军单体",
                                        "formula": "WEAPON 1.8",
                                        "doubt": "",
                                    }
                                ],
                                "skill": {
                                    "id": "chain_demo_skill",
                                    "name": "链路测试战法",
                                    "type": "ACTIVE",
                                    "activation_chance": 0.4,
                                    "target": "SINGLE_RANDOM_ENEMY",
                                    "damage": {
                                        "type": "WEAPON",
                                        "coefficient": 1.8,
                                    },
                                },
                                "skill_config": {
                                    "description": "对敌军单体兵刃伤害。",
                                    "tags": full_tags(),
                                },
                                "test_file": {
                                    "filename": "test_chain_demo_skill.py",
                                    "content": (
                                        "import json, unittest\n"
                                        "from pathlib import Path\n\n\n"
                                        "class T(unittest.TestCase):\n"
                                        "    def test_copy(self):\n"
                                        "        raw = json.loads(\n"
                                        "            (Path(__file__).resolve().parents[1]\n"
                                        "             / 'data' / 'skills.json')\n"
                                        "            .read_text(encoding='utf-8'))\n"
                                        "        self.assertIn('chain_demo_skill',\n"
                                        "                      raw['skill_library'])\n"
                                        "\n\nif __name__ == '__main__':\n"
                                        "    unittest.main()\n"
                                    ),
                                },
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        patches = [
            patch(
                "battle_arena.web_server.load_ai_settings",
                lambda root=None: cls.settings,
            ),
            patch(
                "battle_arena.ai_import._post_json",
                return_value=cls.raw_response,
            ),
            patch(
                "battle_arena.web_server.load_catalog",
                lambda force=False: build_catalog(cls.data_dir),
            ),
            patch.object(
                skill_pipeline, "repo_tests_dir", lambda: cls.tests_dir
            ),
            patch.object(
                skill_pipeline,
                "TEST_RUN_ROOT",
                Path(cls.temp.name) / "zcode-ai-test",
            ),
        ]
        for item in patches:
            item.start()
            cls.addClassCleanup(item.stop)
        cls.server = create_server(
            "127.0.0.1", 0, catalog=build_catalog(cls.data_dir)
        )
        cls.addClassCleanup(cls.server.shutdown)
        cls.addClassCleanup(cls.server.server_close)
        thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 3)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def post_json(cls, path: str, payload: dict) -> tuple[int, dict]:
        request = urllib.request.Request(
            cls.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.load(exc)
            finally:
                exc.close()

    def test_full_chain(self) -> None:
        real_data_before = _data_snapshot()

        status, chat = self.post_json(
            "/api/ai/chat",
            {
                "messages": [
                    {
                        "role": "user",
                        "content": (
                            "写入三战：破军斩，主动 40%，"
                            "对敌军单体兵刃伤害 180% 受武力影响"
                        ),
                    }
                ]
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(chat["action"], "create")
        proposal = chat["proposal"]
        self.assertEqual(proposal["validation"], {"ok": True, "problems": []})
        self.assertEqual(len(proposal["breakdown"]), 1)
        self.assertEqual(
            proposal["test_file"]["filename"], "test_chain_demo_skill.py"
        )
        token = chat["proposal_id"]

        # 门禁：未冒烟 / 未测试时导入被拒，且提案仍在（可继续补跑）。
        status, rejected = self.post_json("/api/ai/import", {"proposal_id": token})
        self.assertEqual(status, 400)
        self.assertIn("冒烟", rejected["error"])

        status, smoke = self.post_json(
            "/api/ai/smoke", {"proposal_id": token, "seeds": 3}
        )
        self.assertEqual(status, 200)
        self.assertTrue(smoke["smoke"]["ok"], smoke["smoke"])
        self.assertEqual(smoke["smoke"]["seeds"], 3)
        self.assertGreater(smoke["smoke"]["casts"], 0)

        status, rejected = self.post_json("/api/ai/import", {"proposal_id": token})
        self.assertEqual(status, 400)
        self.assertIn("测试", rejected["error"])

        status, test_run = self.post_json(
            "/api/ai/test-run", {"proposal_id": token}
        )
        self.assertEqual(status, 200)
        self.assertTrue(test_run["test_run"]["ok"], test_run["test_run"])
        self.assertEqual(test_run["test_run"]["ran"], 1)

        status, imported = self.post_json("/api/ai/import", {"proposal_id": token})
        self.assertEqual(status, 200, imported)
        self.assertTrue(imported["ok"])
        self.assertEqual(imported["destination"], "main")

        saved = json.loads(
            (self.data_dir / "skills.json").read_text(encoding="utf-8")
        )
        self.assertIn("chain_demo_skill", saved["skill_library"])
        configs = json.loads(
            (self.data_dir / "skill_config.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            configs["skills"]["chain_demo_skill"]["library_group"], "custom"
        )
        written = [path.name for path in self.tests_dir.iterdir()]
        self.assertEqual(written, ["test_chain_demo_skill.py"])
        self.assertEqual(_data_snapshot(), real_data_before, "真实 data/ 不可被写")

    def test_smoke_rejects_general_proposal(self) -> None:
        raw_general = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "action": "create",
                                "message": "武将提案。",
                                "destination": "test",
                                "kind": "general",
                                "general": {
                                    "id": "chain_demo_general",
                                    "name": "链路测试武将",
                                    "base_attributes": {
                                        key: 100
                                        for key in (
                                            "attack", "defense", "speed",
                                            "intelligence", "charisma",
                                            "politics",
                                        )
                                    },
                                    "growth": {
                                        key: 1
                                        for key in (
                                            "attack", "defense", "speed",
                                            "intelligence", "charisma",
                                            "politics",
                                        )
                                    },
                                    "aptitudes": {
                                        "CAVALRY": "A", "SHIELD": "A",
                                        "SPEAR": "A", "BOW": "A", "SIEGE": "C",
                                    },
                                    "inherent_skill": "my_command_guard",
                                    "star": 5,
                                },
                                "general_config": {
                                    "level": 50,
                                    "advancement": 0,
                                    "allocated_attributes": {},
                                    "troop_type": "SHIELD",
                                    "troops": 3000,
                                    "morale": 100,
                                },
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        real_data_before = _data_snapshot()
        with patch(
            "battle_arena.ai_import._post_json", return_value=raw_general
        ):
            status, chat = self.post_json(
                "/api/ai/chat",
                {"messages": [{"role": "user", "content": "写入测试：一个测试武将"}]},
            )
        self.assertEqual(status, 200)
        token = chat["proposal_id"]
        self.assertEqual(
            chat["proposal"]["validation"], {"ok": True, "problems": []}
        )

        status, smoke = self.post_json("/api/ai/smoke", {"proposal_id": token})
        self.assertEqual(status, 400)
        self.assertIn("战法", smoke["error"])

        status, imported = self.post_json("/api/ai/import", {"proposal_id": token})
        self.assertEqual(status, 200, imported)
        self.assertEqual(imported["kind"], "general")
        self.assertEqual(_data_snapshot(), real_data_before)


class TagVocabularyTests(unittest.TestCase):
    """v5.39a 返工 1：标签取值词表 + 标签值必须含中文。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = build_catalog()

    def test_vocabulary_comes_from_library_data(self) -> None:
        vocabulary = skill_pipeline.tag_vocabulary(self.catalog)
        self.assertTrue(vocabulary["effect"])
        self.assertIn("伤害", vocabulary["effect"])
        for values in vocabulary.values():
            for value in values:
                self.assertTrue(
                    skill_pipeline._CJK_PATTERN.search(value),
                    f"词表里出现非中文值：{value!r}",
                )

    def test_vocabulary_follows_modified_library(self) -> None:
        # 词表随库内数据变（不写死）：改一份临时库的标签，词表跟着变。
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp) / "data"
            shutil.copytree(DATA_DIR, data_dir)
            config_path = data_dir / "skill_config.json"
            document = json.loads(config_path.read_text(encoding="utf-8"))
            first_id = next(iter(document["skills"]))
            document["skills"][first_id]["tags"]["effect"] = ["独有标记词"]
            config_path.write_text(
                json.dumps(document, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            vocabulary = skill_pipeline.tag_vocabulary(
                build_catalog(data_dir)
            )
            self.assertIn("独有标记词", vocabulary["effect"])
            self.assertNotIn("不存在词", vocabulary["effect"])

    def test_prompt_contains_vocabulary_block(self) -> None:
        prompt = skill_pipeline.build_system_prompt(
            _catalog_summary(self.catalog),
            QUERY_DAMAGE,
            tag_vocabulary=skill_pipeline.tag_vocabulary(self.catalog),
        )
        self.assertIn("标签取值词表", prompt)
        self.assertIn("只能用词表里的词", prompt)
        self.assertIn("增益", prompt)

    def test_prompt_stays_under_cap_with_vocabulary(self) -> None:
        for query in (QUERY_DAMAGE, QUERY_KEYWORD_HEAVY):
            prompt = skill_pipeline.build_system_prompt(
                _catalog_summary(self.catalog),
                query,
                tag_vocabulary=skill_pipeline.tag_vocabulary(self.catalog),
            )
            self.assertLess(len(prompt), skill_pipeline.MAX_PROMPT_CHARS)
            self.assertLess(len(prompt), BASELINE_PROMPT_CHARS)

    def test_english_enum_tag_is_rejected(self) -> None:
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(),
            {
                "description": "介绍",
                "tags": {
                    "effect": ["damage"],
                    "damage_type": ["WEAPON"],
                    "damage_state": [],
                    "target": ["SINGLE_RANDOM_ENEMY"],
                    "scope": ["单体"],
                    "control": [],
                    "buff": [],
                    "debuff": [],
                },
            },
            "test",
        )
        flagged = [problem for problem in problems if "中文词" in problem]
        self.assertEqual(len(flagged), 3, problems)
        for value in ("damage", "WEAPON", "SINGLE_RANDOM_ENEMY"):
            self.assertTrue(
                any(value in problem for problem in flagged),
                f"{value} 未被点名：{flagged}",
            )

    def test_chinese_tag_values_pass(self) -> None:
        config = {
            "description": "介绍",
            "tags": {
                "effect": ["伤害"],
                "damage_type": ["兵刃"],
                "damage_state": [],
                "target": ["敌军"],
                "scope": ["单体"],
                "control": [],
                "buff": [],
                "debuff": [],
            },
        }
        problems = skill_pipeline.validate_skill_proposal(
            skill_entry(), config, "test"
        )
        self.assertEqual(problems, [])


class BranchConditionKeyTests(unittest.TestCase):
    """v5.39a 返工 2：分支条件键进运行时清单（取自 config.py 源码）。"""

    def test_branch_keys_include_common_ones(self) -> None:
        keys = skill_pipeline.branch_condition_keys()
        self.assertGreaterEqual(len(keys), 20)
        for key in (
            "has_state", "not_has_state", "has_stack_state",
            "min_round", "max_round", "side", "owner_position",
        ):
            self.assertIn(key, keys)
        inventory = skill_pipeline.runtime_inventory()
        self.assertIn("has_state", inventory["branch_condition_keys"])

    def test_prompt_lists_branch_condition_keys(self) -> None:
        prompt = skill_pipeline.build_system_prompt(
            _catalog_summary(build_catalog()), QUERY_DAMAGE
        )
        self.assertIn("分支条件键", prompt)
        self.assertIn("has_state", prompt)
        self.assertIn("has_state / not_has_state", prompt)  # 任务说明里的含义


class BranchSideFactsTests(unittest.TestCase):
    """v5.39b 返工：side 取值只有 ALLY / ENEMY / SELF（以执行器为准）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.prompt = skill_pipeline.build_system_prompt(
            _catalog_summary(build_catalog()), QUERY_DAMAGE
        )

    def test_side_line_lists_exactly_three_values(self) -> None:
        lines = self.prompt.splitlines()
        starts = [
            index
            for index, line in enumerate(lines)
            if line.strip().startswith("- side：")
        ]
        self.assertEqual(len(starts), 1, "任务说明里应只有一条 side 说明")
        # 折行的续行（缩进且不是新条目）并入同一条说明再断言。
        gathered = [lines[starts[0]]]
        for line in lines[starts[0] + 1:]:
            if line.startswith("  ") and not line.strip().startswith("- "):
                gathered.append(line)
            else:
                break
        side_text = "".join(gathered)
        for value in ("ALLY", "ENEMY", "SELF"):
            self.assertIn(value, side_text)
        self.assertNotIn("TEAM", side_text, "side 不认 TEAM（写了条件恒真）")
        self.assertNotIn("ANY", side_text, "side 不认 ANY（写了条件恒真）")

    def test_state_keys_describe_iteration_target(self) -> None:
        # has_state 系列的判定对象是遍历目标，不是分支主体 / 携带者。
        state_lines = [
            line for line in self.prompt.splitlines()
            if "has_state / not_has_state" in line
        ]
        self.assertEqual(len(state_lines), 1)
        self.assertIn("遍历目标", state_lines[0])
        stack_lines = [
            line for line in self.prompt.splitlines()
            if "has_stack_state" in line and line.strip().startswith("- ")
        ]
        self.assertTrue(stack_lines)
        self.assertIn("遍历目标", "".join(stack_lines))


class BranchConditionValidationTests(unittest.TestCase):
    """v5.39b 返工：分支条件 side / owner_position 补取值校验（P3 特批）。"""

    @staticmethod
    def _skill(conditions: dict) -> dict:
        return {
            "id": "cond_validate_demo",
            "name": "条件校验演示",
            "type": "PASSIVE",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "actions": [
                        {
                            "type": "conditional",
                            "iterate": "FIXED_ALL_ENEMIES",
                            "actions": [
                                {
                                    "type": "damage",
                                    "damage_type": "WEAPON",
                                    "coefficient": 0.1,
                                }
                            ],
                            "branches": [
                                {
                                    "conditions": conditions,
                                    "actions": [
                                        {
                                            "type": "damage",
                                            "damage_type": "STRATEGY",
                                            "coefficient": 0.1,
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ],
        }

    def _parse(self, conditions: dict):
        from battle_arena.config import parse_skill_spec

        return parse_skill_spec(
            self._skill(conditions), "$.cond_validate_demo"
        )

    def test_invalid_side_is_rejected(self) -> None:
        from battle_arena.config import ConfigError

        for value in ("TEAM", "ANY"):
            with self.subTest(side=value):
                with self.assertRaises(ConfigError) as caught:
                    self._parse({"side": value})
                message = str(caught.exception)
                self.assertIn("ALLY / ENEMY / SELF", message)
                self.assertIn("side", message)

    def test_invalid_owner_position_is_rejected(self) -> None:
        from battle_arena.config import ConfigError

        with self.assertRaises(ConfigError) as caught:
            self._parse({"owner_position": "CAPTAIN"})
        message = str(caught.exception)
        self.assertIn("COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2", message)
        self.assertIn("owner_position", message)

    def test_lowercase_values_are_normalized(self) -> None:
        self._parse({"side": "enemy", "owner_position": "deputy_1"})

    def test_omitted_keys_still_parse(self) -> None:
        # 不写时行为不变：空条件分支照常解析。
        self._parse({})


class DeputyPositionRuntimeTests(unittest.TestCase):
    """owner_position: DEPUTY_1 的运行时路径（库内无用例，v5.39b 补）。"""

    def test_deputy_one_branch_fires_only_for_deputy(self) -> None:
        from battle_arena import build_battle
        from battle_arena.config import parse_config
        from sgs_v2.battle_core.events import EventType

        skill = {
            "id": "deputy_position_demo",
            "name": "副将位演示",
            "type": "PASSIVE",
            "triggers": [
                {
                    "event": "BATTLE_START",
                    "actions": [
                        {
                            "type": "conditional",
                            "iterate": "FIXED_ALL_ENEMIES",
                            "actions": [
                                {
                                    "type": "damage",
                                    "damage_type": "WEAPON",
                                    "coefficient": 0.5,
                                }
                            ],
                            # 只有携带者是 DEPUTY_1 时分支命中 → 执行模板伤害；
                            # 主将携带时全不匹配 → 什么都不执行。
                            "branches": [
                                {
                                    "conditions": {
                                        "owner_position": "DEPUTY_1"
                                    },
                                    "retarget": True,
                                }
                            ],
                        }
                    ],
                }
            ],
        }
        holder = {
            "name": "主将甲",
            "position": "COMMANDER",
            "troops": 10000,
            "attack": 100,
            "defense": 100,
            "speed": 100,
            "intelligence": 100,
            "troop_type": "CAVALRY",
            "aptitudes": {"CAVALRY": "S"},
            "inherent_skill": "deputy_position_demo",
        }
        deputy = {**holder, "name": "副将一乙", "position": "DEPUTY_1"}
        dummy = {
            "name": "木桩",
            "position": "COMMANDER",
            "troops": 10000,
            "attack": 1,
            "defense": 100,
            "speed": 10,
            "intelligence": 100,
            "troop_type": "CAVALRY",
            "aptitudes": {"CAVALRY": "A"},
        }
        config = parse_config(
            {
                "max_rounds": 2,
                "seed": 5,
                "skill_library": {"deputy_position_demo": skill},
                "special_states": {},
                "teams": [{"generals": [holder, deputy]}, {"generals": [dummy]}],
            }
        )
        battle = build_battle(config, seed=5)
        damage_events: list = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT, damage_events.append
        )
        battle.run()
        by_skill = [
            event
            for event in damage_events
            if (event.payload or {}).get("source_skill_id")
            == "deputy_position_demo"
        ]
        self.assertTrue(by_skill, "副将一的 DEPUTY_1 分支应造成伤害")
        units = {unit.unit_id: unit for unit in battle.context.units.values()}
        deputy_id = next(
            uid for uid, unit in units.items() if unit.name == "副将一乙"
        )
        commander_id = next(
            uid for uid, unit in units.items() if unit.name == "主将甲"
        )
        actors = {event.actor_id for event in by_skill}
        self.assertEqual(actors, {deputy_id}, "只有副将一（DEPUTY_1）触发")
        self.assertNotIn(commander_id, actors, "主将（COMMANDER）不得触发")


class MissingIdGuidanceTests(unittest.TestCase):
    """v5.39d 返工：skill.id 漏写时的可操作指引（实测概率性遗漏）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.prompt = skill_pipeline.build_system_prompt(
            _catalog_summary(build_catalog()), QUERY_DAMAGE
        )

    def test_prompt_skill_example_contains_id(self) -> None:
        self.assertIn('"skill": {"id":', self.prompt)
        self.assertIn('"general": {"id":', self.prompt)
        self.assertIn("id 必须写在 skill 对象里", self.prompt)
        self.assertIn("SKILL_ID 要与它一致", self.prompt)

    def test_missing_id_message_is_actionable(self) -> None:
        problems = skill_pipeline.validate_skill_proposal(
            {"name": "无 ID 战法", "type": "ACTIVE",
             "damage": {"type": "WEAPON", "coefficient": 1.0}},
            {"description": "介绍", "tags": full_tags()},
            "test",
        )
        matched = [p for p in problems if "缺少 id" in p]
        self.assertEqual(len(matched), 1, problems)
        self.assertIn("写进 skill 对象", matched[0])
        self.assertIn("SKILL_ID", matched[0])

    def test_smoke_without_id_points_to_validation(self) -> None:
        result = skill_pipeline.smoke_proposal({"name": "无 ID"}, seeds=1)
        self.assertFalse(result["ok"])
        self.assertTrue(
            any("写入前校验" in error for error in result["errors"]),
            result["errors"],
        )


class MinimalExampleTests(unittest.TestCase):
    """v5.39d：提示词里的三段最小完整示例真实可解析、原样进提示词。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.prompt = skill_pipeline.build_system_prompt(
            _catalog_summary(build_catalog()), QUERY_DAMAGE
        )

    def test_examples_parse(self) -> None:
        from battle_arena.config import parse_skill_spec

        for _title, _note, example in skill_pipeline.MINIMAL_EXAMPLES:
            with self.subTest(skill_id=example["id"]):
                parse_skill_spec(
                    dict(example), f"$.example.{example['id']}"
                )

    def test_examples_appear_in_prompt(self) -> None:
        self.assertIn("最小完整示例", self.prompt)
        for title, _note, example in skill_pipeline.MINIMAL_EXAMPLES:
            with self.subTest(title=title):
                self.assertIn(title, self.prompt)
                self.assertIn(
                    json.dumps(example, ensure_ascii=False, indent=2),
                    self.prompt,
                )

    @staticmethod
    def _run_battle(skills: dict, team_a: list, team_b: list, *, seed: int = 5,
                    force_chances: bool = False):
        from battle_arena import build_battle
        from battle_arena.config import parse_config
        from sgs_v2.battle_core.events import EventType

        config = parse_config(
            {
                "max_rounds": 2,
                "seed": seed,
                "skill_library": skills,
                "special_states": {},
                "teams": [{"generals": team_a}, {"generals": team_b}],
            }
        )
        battle = build_battle(config, seed=seed)
        damage: list = []
        states: list = []
        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, damage.append)
        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, states.append)
        if force_chances:
            random = battle.context.random
            original = random.chance
            random.chance = lambda probability: (
                chances.append(float(probability)) or True
            )
            chances = []
        battle.run()
        names = {unit.unit_id: unit.name for unit in battle.context.units.values()}
        return battle, damage, states, names

    @staticmethod
    def _general(name, position, troops=10000, *, skill=None, speed=100,
                 attack=120):
        general = {
            "name": name, "position": position, "troops": troops,
            "attack": attack, "defense": 100, "speed": speed,
            "intelligence": 100, "troop_type": "CAVALRY",
            "aptitudes": {"CAVALRY": "S"},
        }
        if skill:
            general["inherent_skill"] = skill
        return general

    def test_example1_active_damage_and_disarm(self) -> None:
        example = dict(skill_pipeline.MINIMAL_EXAMPLES[0][2])
        skill_id = example["id"]
        enemies = [
            self._general("敌甲", "COMMANDER"),
            self._general("敌乙", "DEPUTY_1"),
            self._general("敌丙", "DEPUTY_2"),
        ]
        _battle, damage, states, names = self._run_battle(
            {skill_id: example},
            [self._general("持有者", "COMMANDER", skill=skill_id, speed=300)],
            enemies,
            force_chances=True,  # 钉死发动率 0.4 与缴械 0.5
        )
        by_skill = [
            event for event in damage
            if (event.payload or {}).get("source_skill_id") == skill_id
        ]
        self.assertTrue(by_skill, "发动后应有兵刃伤害")
        for event in by_skill:
            payload = event.payload or {}
            self.assertEqual(payload.get("damage_type"), "WEAPON")
            self.assertAlmostEqual(payload.get("coefficient"), 1.8)
        disarmed = {
            names.get(event.target_id)
            for event in states
            if (event.payload or {}).get("state_id") == "disarm"
        }
        hit = {names.get(event.target_id) for event in by_skill}
        self.assertTrue(hit & disarmed, "受击目标应有 50% 缴械判定落地")

    def test_example2_passive_aoe_and_disarm(self) -> None:
        example = dict(skill_pipeline.MINIMAL_EXAMPLES[1][2])
        skill_id = example["id"]
        enemies = [
            self._general("敌甲", "COMMANDER"),
            self._general("敌乙", "DEPUTY_1"),
            self._general("敌丙", "DEPUTY_2"),
        ]
        _battle, damage, states, names = self._run_battle(
            {skill_id: example},
            [self._general("持有者", "COMMANDER", skill=skill_id, speed=300)],
            enemies,
            force_chances=True,  # 钉死触发概率 0.35 与缴械 0.3
        )
        by_skill = [
            event for event in damage
            if (event.payload or {}).get("source_skill_id") == skill_id
        ]
        hit = {names.get(event.target_id) for event in by_skill}
        self.assertEqual(hit, {"敌甲", "敌乙", "敌丙"}, "对全体敌军谋略伤害")
        for event in by_skill:
            payload = event.payload or {}
            self.assertEqual(payload.get("damage_type"), "STRATEGY")
            self.assertAlmostEqual(payload.get("coefficient"), 1.2)
        disarmed = {
            names.get(event.target_id)
            for event in states
            if (event.payload or {}).get("state_id") == "disarm"
        }
        self.assertEqual(disarmed, {"敌甲", "敌乙", "敌丙"}, "缴械判定覆盖全体")

    def test_example3_conditional_hits_iteration_targets_only(self) -> None:
        example = dict(skill_pipeline.MINIMAL_EXAMPLES[2][2])
        skill_id = example["id"]
        self_disarm = {
            "id": "zi_jiao_xie", "name": "自缴械", "type": "PASSIVE",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "actions": [
                        {"type": "state", "state_id": "disarm", "duration": 3}
                    ],
                }
            ],
        }
        enemies = [
            self._general("敌甲", "COMMANDER", skill="zi_jiao_xie", speed=90),
            self._general("敌乙", "DEPUTY_1", speed=90),
            self._general("敌丙", "DEPUTY_2", speed=90),
        ]
        _battle, damage, states, names = self._run_battle(
            {skill_id: example, "zi_jiao_xie": self_disarm},
            [self._general("察敌", "COMMANDER", skill=skill_id, speed=300)],
            enemies,
        )
        by_skill = [
            event for event in damage
            if (event.payload or {}).get("source_skill_id") == skill_id
        ]
        self.assertTrue(by_skill)
        coefficients: dict[str, set] = {}
        for event in by_skill:
            payload = event.payload or {}
            coefficients.setdefault(names[event.target_id], set()).add(
                payload.get("coefficient")
            )
            # 回退分支 {} 沿用遍历目标：任何伤害都不得执行者 == 目标。
            self.assertNotEqual(
                event.actor_id, event.target_id, "示例 3 不得打自己"
            )
        self.assertEqual(coefficients["敌甲"], {1.4}, "被缴械者系数 1.4")
        self.assertEqual(coefficients["敌乙"], {0.9}, "未缴械者系数 0.9")
        self.assertEqual(coefficients["敌丙"], {0.9}, "未缴械者系数 0.9")


if __name__ == "__main__":
    unittest.main()

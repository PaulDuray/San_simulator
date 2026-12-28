# -*- coding:utf-8 -*-
"""AI import parsing, settings and data-write tests."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

from battle_arena.ai_import import (
    AIImportError,
    _system_prompt,
    chat_with_ai,
    clear_ai_api_keys,
    load_ai_settings,
    parse_ai_response,
    public_ai_settings,
    save_ai_settings,
    test_connection,
)
from battle_arena.web_data import DATA_DIR, build_catalog, create_general, create_skill


def general_payload(**overrides) -> dict:
    payload = {
        "id": "ai_demo_general",
        "name": "AI测试武将",
        "base_attributes": {
            "attack": 100,
            "defense": 100,
            "speed": 100,
            "intelligence": 100,
            "charisma": 100,
            "politics": 100,
        },
        "growth": {
            "attack": 1,
            "defense": 1,
            "speed": 1,
            "intelligence": 1,
            "charisma": 1,
            "politics": 1,
        },
        "aptitudes": {
            "CAVALRY": "A",
            "SHIELD": "A",
            "SPEAR": "A",
            "BOW": "A",
            "SIEGE": "C",
        },
        "inherent_skill": "my_command_guard",
        "carried_skills": [],
        "star": 5,
    }
    payload.update(overrides)
    return payload


def general_config(**overrides) -> dict:
    payload = {
        "level": 50,
        "advancement": 0,
        "allocated_attributes": {},
        "troop_type": "SHIELD",
        "troops": 3000,
        "morale": 100,
    }
    payload.update(overrides)
    return payload


def skill_payload(**overrides) -> dict:
    payload = {
        "id": "ai_demo_skill",
        "name": "AI测试战法",
        "type": "ACTIVE",
        "activation_chance": 0.4,
        "target": "FIXED_ALL_ENEMIES",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
    }
    payload.update(overrides)
    return payload


class AISettingsTests(unittest.TestCase):
    def test_settings_keep_existing_key_and_mask_it(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            saved = save_ai_settings(
                {
                    "chat": {
                        "base_url": "https://example.test/v1",
                        "model": "chat-model",
                        "api_key": "secret-chat",
                    }
                },
                root=root,
            )
            self.assertTrue(saved["chat"]["api_key_set"])
            self.assertNotIn("api_key", saved["chat"])

            saved = save_ai_settings(
                {"chat": {"model": "chat-model-2", "api_key": ""}},
                root=root,
            )
            self.assertEqual(saved["chat"]["model"], "chat-model-2")
            self.assertTrue(saved["chat"]["api_key_set"])
            internal = load_ai_settings(root)
            self.assertEqual(internal["chat"]["api_key"], "secret-chat")
            self.assertEqual(public_ai_settings(internal)["chat"]["api_key_set"], True)

    def test_clear_ai_api_keys_keeps_provider_info(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            save_ai_settings(
                {
                    "chat": {
                        "source": "openai-compatible",
                        "base_url": "https://chat.example/v1",
                        "model": "chat-model",
                        "api_key": "secret-chat",
                    },
                    "ocr": {
                        "base_url": "https://ocr.example/v1",
                        "model": "ocr-model",
                        "api_key": "secret-ocr",
                        "enabled": True,
                    },
                },
                root=root,
            )

            cleared = clear_ai_api_keys(root=root)

            self.assertFalse(cleared["chat"]["api_key_set"])
            self.assertFalse(cleared["ocr"]["api_key_set"])
            self.assertEqual(cleared["chat"]["base_url"], "https://chat.example/v1")
            self.assertEqual(cleared["chat"]["model"], "chat-model")
            self.assertEqual(cleared["chat"]["source"], "openai-compatible")
            self.assertEqual(cleared["ocr"]["base_url"], "https://ocr.example/v1")
            self.assertEqual(cleared["ocr"]["model"], "ocr-model")
            self.assertTrue(cleared["ocr"]["enabled"])
            internal = load_ai_settings(root)
            self.assertEqual(internal["chat"]["api_key"], "")
            self.assertEqual(internal["ocr"]["api_key"], "")


class AIResponseTests(unittest.TestCase):
    def test_create_skill_response_is_parsed(self) -> None:
        result = parse_ai_response(
            json.dumps(
                {
                    "action": "create",
                    "destination": "测试",
                    "kind": "skill",
                    "message": "生成成功",
                    "skill": skill_payload(),
                    "skill_config": {"description": "测试", "tags": {}},
                },
                ensure_ascii=False,
            )
        )
        self.assertEqual(result["destination"], "test")
        self.assertEqual(result["kind"], "skill")
        self.assertEqual(result["skill"]["id"], "ai_demo_skill")

    def test_missing_destination_requires_clarification(self) -> None:
        result = parse_ai_response(
            json.dumps(
                {
                    "action": "create",
                    "kind": "skill",
                    "skill": skill_payload(),
                },
                ensure_ascii=False,
            )
        )
        self.assertEqual(result["action"], "clarify")
        self.assertIn("三战", result["message"])

    def test_refuse_is_passed_through(self) -> None:
        result = parse_ai_response(
            '{"action":"refuse","message":"只支持导入"}'
        )
        self.assertEqual(result["action"], "refuse")
        self.assertEqual(result["message"], "只支持导入")


class AIRequestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = build_catalog()

    def test_test_connection_uses_openai_compatible_endpoint(self) -> None:
        settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        with patch(
            "battle_arena.ai_import._post_json",
            return_value={"choices": [{"message": {"content": "OK"}}]},
        ) as mocked:
            result = test_connection("chat", settings)
        self.assertTrue(result["ok"])
        self.assertEqual(result["message"], "OK")
        url = mocked.call_args.args[0]
        self.assertEqual(url, "https://example.test/v1/chat/completions")

    def test_prompt_documents_bonus_and_rejects_star_alias(self) -> None:
        prompt = _system_prompt(self.catalog)
        self.assertIn("actions.state.bonus", prompt)
        self.assertIn("禁止写成 STAR", prompt)
        self.assertIn("TARGET_STATE", prompt)

    def test_missing_scaling_basis_stops_before_provider_call(self) -> None:
        settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        with patch("battle_arena.ai_import._post_json") as mocked:
            result = chat_with_ai(
                settings,
                [{"role": "user", "content": "受到伤害提升 50%（额外受武力影响）"}],
                self.catalog,
            )
        self.assertEqual(result["result"]["action"], "clarify")
        self.assertIn("缩放基准", result["result"]["message"])
        mocked.assert_not_called()

    def test_plain_attribute_influence_does_not_require_scaling(self) -> None:
        settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "action": "refuse",
                                "message": "只支持导入。",
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        with patch(
            "battle_arena.ai_import._post_json", return_value=response
        ) as mocked:
            result = chat_with_ai(
                settings,
                [
                    {
                        "role": "user",
                        "content": (
                            "对敌军单体造成谋略伤害"
                            "（伤害率154%，受智力影响）"
                        ),
                    }
                ],
                self.catalog,
            )
        self.assertEqual(result["result"]["action"], "refuse")
        mocked.assert_called_once()

    def test_chat_with_ai_parses_structured_response(self) -> None:
        settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "action": "refuse",
                                "message": "只支持导入。",
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        with patch(
            "battle_arena.ai_import._post_json", return_value=response
        ):
            result = chat_with_ai(
                settings,
                [{"role": "user", "content": "你好"}],
                self.catalog,
            )
        self.assertEqual(result["result"]["action"], "refuse")
        self.assertEqual(result["result"]["message"], "只支持导入。")

    def test_chat_with_ai_reports_token_usage(self) -> None:
        settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action": "refuse", "message": "只支持导入。"},
                            ensure_ascii=False,
                        )
                    }
                }
            ],
            "usage": {
                "prompt_tokens": 120,
                "completion_tokens": 45,
                "total_tokens": 165,
            },
        }
        with patch(
            "battle_arena.ai_import._post_json", return_value=response
        ):
            result = chat_with_ai(
                settings,
                [{"role": "user", "content": "你好"}],
                self.catalog,
            )
        self.assertEqual(
            result["usage"], {"input": 120, "output": 45, "total": 165}
        )

    def test_chat_with_ai_without_usage_reports_none(self) -> None:
        settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action": "refuse", "message": "只支持导入。"},
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        with patch(
            "battle_arena.ai_import._post_json", return_value=response
        ):
            result = chat_with_ai(
                settings,
                [{"role": "user", "content": "你好"}],
                self.catalog,
            )
        self.assertIsNone(result["usage"])


class AIImportWriteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name) / "data"
        shutil.copytree(DATA_DIR, self.data_dir)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_create_general_writes_base_and_config(self) -> None:
        catalog = build_catalog(self.data_dir)
        new_catalog, created = create_general(
            {
                "destination": "test",
                "general": general_payload(),
                "general_config": general_config(),
            },
            catalog=catalog,
        )
        self.assertEqual(created["uid"], "ai_demo_general")
        self.assertIn("ai_demo_general", new_catalog.generals_by_uid)
        saved = json.loads(
            (self.data_dir / "test_generals.json").read_text(encoding="utf-8")
        )
        self.assertIn("ai_demo_general", saved["general_library"])
        # v4.98 分离：对战状态（level 等）落本地 general_data.json，
        # general_config.json 只存元数据。
        configs = json.loads(
            (self.data_dir / "general_data.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            configs["general_data"]["ai_demo_general"]["level"], 50
        )
        meta = json.loads(
            (self.data_dir / "general_config.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            meta["general_configs"]["ai_demo_general"]["source"], "ai_import"
        )

    def test_create_skill_writes_skill_and_config(self) -> None:
        catalog = build_catalog(self.data_dir)
        new_catalog, created = create_skill(
            {
                "destination": "test",
                "skill": skill_payload(),
                "skill_config": {
                    "description": "AI 测试战法介绍",
                    "tags": {
                        "effect": ["伤害"],
                        "damage_type": ["兵刃"],
                        "target": ["敌军"],
                        "scope": ["全体"],
                    },
                },
            },
            catalog=catalog,
        )
        self.assertEqual(created["id"], "ai_demo_skill")
        self.assertIn("ai_demo_skill", new_catalog.skills_by_id)
        configs = json.loads(
            (self.data_dir / "skill_config.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            configs["skills"]["ai_demo_skill"]["description"],
            "AI 测试战法介绍",
        )

    def test_duplicate_id_is_rejected_without_writing(self) -> None:
        catalog = build_catalog(self.data_dir)
        create_skill(
            {
                "destination": "test",
                "skill": skill_payload(),
                "skill_config": {"description": "第一次"},
            },
            catalog=catalog,
        )
        catalog = build_catalog(self.data_dir)
        with self.assertRaises(Exception):
            create_skill(
                {
                    "destination": "test",
                    "skill": skill_payload(),
                    "skill_config": {"description": "第二次"},
                },
                catalog=catalog,
            )


class AIRetryTests(unittest.TestCase):
    """v5.39：不可解析回复自动重试（网络错误不重试；耗尽后报错带原文）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = build_catalog()
        cls.settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }

    def test_unparseable_reply_is_retried_then_accepted(self) -> None:
        good = json.dumps(
            {"action": "refuse", "message": "只支持导入。"}, ensure_ascii=False
        )
        calls: list[dict] = []

        def fake_post(url, api_key, payload, timeout=90.0):
            calls.append(payload)
            if len(calls) == 1:
                return {
                    "choices": [
                        {"message": {"content": "抱歉，这件事我帮不了你。"}}
                    ]
                }
            return {"choices": [{"message": {"content": good}}]}

        with patch("battle_arena.ai_import._post_json", side_effect=fake_post):
            result = chat_with_ai(
                self.settings,
                [{"role": "user", "content": "帮我写个脚本"}],
                self.catalog,
            )
        self.assertEqual(result["result"]["action"], "refuse")
        self.assertEqual(result["retries"], 1)
        self.assertEqual(len(calls), 2)
        retry_messages = [
            message
            for message in calls[1]["messages"]
            if message["role"] == "user" and "不是合法的 JSON 提案" in message["content"]
        ]
        self.assertEqual(len(retry_messages), 1)

    def test_retries_are_exhausted_and_error_quotes_raw(self) -> None:
        garbage = "这不是 JSON" * 100
        calls: list[int] = []

        def always_bad(url, api_key, payload, timeout=90.0):
            calls.append(1)
            return {"choices": [{"message": {"content": garbage}}]}

        with patch("battle_arena.ai_import._post_json", side_effect=always_bad):
            with self.assertRaises(AIImportError) as caught:
                chat_with_ai(
                    self.settings,
                    [{"role": "user", "content": "你好"}],
                    self.catalog,
                )
        self.assertEqual(len(calls), 1 + 2)  # 首发 + 最多重试 2 次
        message = str(caught.exception)
        self.assertIn("已自动重试 2 次", message)
        self.assertIn(garbage[:500], message)
        self.assertNotIn(garbage[:501].rstrip(), message[: len(garbage[:500]) + 60])

    def test_network_error_is_not_retried(self) -> None:
        from battle_arena.ai_import import AIRequestError

        calls: list[int] = []

        def network_error(url, api_key, payload, timeout=90.0):
            calls.append(1)
            raise AIRequestError("无法连接 AI 服务：boom")

        with patch("battle_arena.ai_import._post_json", side_effect=network_error):
            with self.assertRaises(AIRequestError):
                chat_with_ai(
                    self.settings,
                    [{"role": "user", "content": "你好"}],
                    self.catalog,
                )
        self.assertEqual(len(calls), 1)

    def test_usage_accumulates_over_retries(self) -> None:
        good = json.dumps(
            {"action": "refuse", "message": "只支持导入。"}, ensure_ascii=False
        )
        state = {"count": 0}

        def fake_post(url, api_key, payload, timeout=90.0):
            state["count"] += 1
            content = "嗯……让我想想。" if state["count"] == 1 else good
            return {
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 5,
                          "total_tokens": 105},
            }

        with patch("battle_arena.ai_import._post_json", side_effect=fake_post):
            result = chat_with_ai(
                self.settings,
                [{"role": "user", "content": "你好"}],
                self.catalog,
            )
        self.assertEqual(
            result["usage"], {"input": 200, "output": 10, "total": 210}
        )

    def test_prompt_degraded_flag_reflects_skill_dir(self) -> None:
        from battle_arena import skill_pipeline

        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action": "refuse", "message": "只支持导入。"},
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        with patch("battle_arena.ai_import._post_json", return_value=response):
            result = chat_with_ai(
                self.settings,
                [{"role": "user", "content": "你好"}],
                self.catalog,
            )
        self.assertIs(result["prompt_degraded"], False)
        saved = dict(skill_pipeline._SCRIPT_CACHE)
        skill_pipeline._SCRIPT_CACHE.clear()
        try:
            with tempfile.TemporaryDirectory() as temp:
                with patch.object(
                    skill_pipeline, "SKILL_MAKER_DIR", Path(temp) / "missing"
                ):
                    with patch(
                        "battle_arena.ai_import._post_json",
                        return_value=response,
                    ):
                        degraded = chat_with_ai(
                            self.settings,
                            [{"role": "user", "content": "你好"}],
                            self.catalog,
                        )
        finally:
            skill_pipeline._SCRIPT_CACHE.clear()
            skill_pipeline._SCRIPT_CACHE.update(saved)
        self.assertIs(degraded["prompt_degraded"], True)


class AIProposalProtocolTests(unittest.TestCase):
    """v5.39：breakdown / test_file 字段（旧格式不受影响）。"""

    def test_breakdown_and_test_file_are_kept(self) -> None:
        raw = json.dumps(
            {
                "action": "create",
                "destination": "test",
                "kind": "skill",
                "message": "生成成功",
                "breakdown": [
                    {
                        "text": "对敌军全体造成兵刃伤害",
                        "timing": "主动发动",
                        "target": "自身 → 敌军全体",
                        "formula": "WEAPON 1.16",
                        "doubt": "无",
                    },
                    "not-a-dict",
                    {"text": ""},
                ],
                "skill": skill_payload(),
                "skill_config": {"description": "测试", "tags": {}},
                "test_file": {
                    "filename": "test_ai_demo_skill.py",
                    "content": "import unittest\n",
                },
            },
            ensure_ascii=False,
        )
        result = parse_ai_response(raw)
        self.assertEqual(len(result["breakdown"]), 1)
        self.assertEqual(result["breakdown"][0]["timing"], "主动发动")
        self.assertEqual(
            result["test_file"],
            {"filename": "test_ai_demo_skill.py",
             "content": "import unittest\n"},
        )

    def test_invalid_breakdown_and_test_file_are_dropped(self) -> None:
        raw = json.dumps(
            {
                "action": "create",
                "destination": "test",
                "kind": "skill",
                "message": "生成成功",
                "breakdown": "不是数组",
                "skill": skill_payload(),
                "skill_config": {"description": "测试", "tags": {}},
                "test_file": {"filename": "", "content": "   "},
            },
            ensure_ascii=False,
        )
        result = parse_ai_response(raw)
        self.assertNotIn("breakdown", result)
        self.assertNotIn("test_file", result)

    def test_legacy_response_has_no_new_fields(self) -> None:
        raw = json.dumps(
            {
                "action": "create",
                "destination": "test",
                "kind": "skill",
                "message": "生成成功",
                "skill": skill_payload(),
                "skill_config": {"description": "测试", "tags": {}},
            },
            ensure_ascii=False,
        )
        result = parse_ai_response(raw)
        self.assertEqual(
            sorted(result),
            ["action", "destination", "kind", "message", "skill",
             "skill_config"],
        )


class AIProposalStoreTests(unittest.TestCase):
    """peek / update / reinsert（存储仍是服务端内存 + TTL）。"""

    def test_peek_update_and_reinsert(self) -> None:
        from battle_arena.ai_import import (
            peek_proposal,
            reinsert_proposal,
            store_proposal,
            update_proposal,
        )

        proposal = {"action": "create", "kind": "skill", "destination": "test"}
        token = store_proposal(proposal)
        self.assertEqual(peek_proposal(token), proposal)
        proposal["smoke"] = {"ok": True, "seeds": 3}
        update_proposal(token, proposal)
        self.assertEqual(peek_proposal(token)["smoke"], {"ok": True, "seeds": 3})
        from battle_arena.ai_import import pop_proposal

        popped = pop_proposal(token)
        self.assertEqual(popped["smoke"], {"ok": True, "seeds": 3})
        reinsert_proposal(token, popped)
        self.assertEqual(peek_proposal(token), popped)
        # 放回后可以再次 pop（导入重试语义）。
        self.assertEqual(pop_proposal(token), popped)

    def test_peek_missing_token_raises(self) -> None:
        from battle_arena.ai_import import peek_proposal

        with self.assertRaises(AIImportError):
            peek_proposal("no-such-token")


class AIChatTimeoutTests(unittest.TestCase):
    """v5.39a 返工 3：/api/ai/chat 的单次请求超时放宽到 240 秒。"""

    def test_chat_uses_240s_timeout(self) -> None:
        import battle_arena.ai_import as ai_import

        settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"action": "refuse", "message": "只支持导入。"},
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        with patch(
            "battle_arena.ai_import._post_json", return_value=response
        ) as mocked:
            chat_with_ai(
                settings,
                [{"role": "user", "content": "你好"}],
                build_catalog(),
            )
        self.assertEqual(
            mocked.call_args.kwargs.get("timeout"),
            ai_import.CHAT_TIMEOUT_SECONDS,
        )
        self.assertEqual(ai_import.CHAT_TIMEOUT_SECONDS, 240.0)


class AIAutoFixTests(unittest.TestCase):
    """v5.39d：写入前校验不通过时自动修正一次（只一次、只管数据问题）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = build_catalog()
        cls.settings = {
            "chat": {
                "base_url": "https://example.test/v1",
                "model": "test-model",
                "api_key": "test-key",
            }
        }
        cls.tags = {
            "effect": ["伤害"], "damage_type": ["兵刃"], "damage_state": [],
            "target": ["敌军"], "scope": ["单体"], "control": [],
            "buff": [], "debuff": [],
        }

    def proposal_raw(self, *, with_id: bool, wrong_damage: bool = False) -> str:
        skill = {
            "name": "自动修正演示",
            "type": "ACTIVE",
            "activation_chance": 0.4,
            "target": "SINGLE_RANDOM_ENEMY",
        }
        if with_id:
            skill["id"] = "auto_fix_demo"
        if wrong_damage:
            skill["damage"] = [{"type": "WEAPON", "rate": 2.1}]
        else:
            skill["damage"] = {"type": "WEAPON", "coefficient": 1.8}
        return json.dumps(
            {
                "action": "create",
                "message": "生成。",
                "destination": "main",
                "kind": "skill",
                "skill": skill,
                "skill_config": {
                    "description": "对敌军单体兵刃伤害。",
                    "tags": self.tags,
                },
                "test_file": {
                    "filename": "test_auto_fix_demo.py",
                    "content": "import unittest\n",
                },
            },
            ensure_ascii=False,
        )

    def respond(self, contents):
        calls: list[dict] = []

        def fake_post(url, api_key, payload, timeout=90.0):
            calls.append(payload)
            index = min(len(calls) - 1, len(contents) - 1)
            return {
                "choices": [{"message": {"content": contents[index]}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                },
            }

        return calls, fake_post

    def test_auto_fix_repairs_missing_id(self) -> None:
        contents = [self.proposal_raw(with_id=False),
                    self.proposal_raw(with_id=True)]
        calls, fake_post = self.respond(contents)
        with patch(
            "battle_arena.ai_import._post_json", side_effect=fake_post
        ):
            outcome = chat_with_ai(
                self.settings,
                [{"role": "user", "content": "写入三战：一个战法"}],
                self.catalog,
            )
        self.assertEqual(len(calls), 2)
        self.assertEqual(outcome["retries"], 0)  # 与解析重试分开计
        self.assertEqual(outcome["result"]["skill"].get("id"), "auto_fix_demo")
        auto_fix = outcome["auto_fix"]
        self.assertTrue(auto_fix["attempted"])
        self.assertEqual(len(auto_fix["before"]), 1)
        self.assertIn("写进 skill 对象", auto_fix["before"][0])
        self.assertEqual(auto_fix["after"], [])
        self.assertEqual(outcome["result"]["auto_fix"], auto_fix)
        self.assertEqual(
            outcome["usage"], {"input": 20, "output": 10, "total": 30}
        )
        fix_messages = [
            message
            for message in calls[1]["messages"]
            if message["role"] == "user"
            and "未通过写入前校验" in message["content"]
        ]
        self.assertEqual(len(fix_messages), 1)
        self.assertIn("写进 skill 对象", fix_messages[0]["content"])

    def test_auto_fix_skipped_when_first_passes(self) -> None:
        calls, fake_post = self.respond([self.proposal_raw(with_id=True)])
        with patch(
            "battle_arena.ai_import._post_json", side_effect=fake_post
        ):
            outcome = chat_with_ai(
                self.settings,
                [{"role": "user", "content": "写入三战：一个战法"}],
                self.catalog,
            )
        self.assertEqual(len(calls), 1)
        self.assertIsNone(outcome["auto_fix"])
        self.assertNotIn("auto_fix", outcome["result"])

    def test_auto_fix_returns_still_failing_result(self) -> None:
        contents = [self.proposal_raw(with_id=False),
                    self.proposal_raw(with_id=True, wrong_damage=True)]
        calls, fake_post = self.respond(contents)
        with patch(
            "battle_arena.ai_import._post_json", side_effect=fake_post
        ):
            outcome = chat_with_ai(
                self.settings,
                [{"role": "user", "content": "写入三战：一个战法"}],
                self.catalog,
            )
        self.assertEqual(len(calls), 2)  # 只修正一次，不再发第三次
        auto_fix = outcome["auto_fix"]
        self.assertTrue(auto_fix["attempted"])
        self.assertTrue(auto_fix["before"])
        self.assertTrue(auto_fix["after"])
        self.assertTrue(
            any("解析失败" in problem for problem in auto_fix["after"]),
            auto_fix["after"],
        )


if __name__ == "__main__":
    unittest.main()

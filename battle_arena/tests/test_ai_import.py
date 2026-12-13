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


if __name__ == "__main__":
    unittest.main()

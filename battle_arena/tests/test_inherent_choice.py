# -*- coding:utf-8 -*-
"""自带战法多选一（v4.74，2026-12-02 用户口径）。

- generals.json `inherent_skill_options`：候选自带战法（含缺省自带）；战斗
  配置仍由 `inherent_skill`（或 general_config `inherent_skill_choice`）决定；
- 当前选中存 `general_data.json`（v4.98 分离：对战状态只在本地；详情页
  切换持久化）；布阵页请求可带 `inherent_skill_uid`（仅本局）；
- 候选自带战法（无论是否选中）都不可被其他武将装进携带槽（用户口径）。

数据：全部走 data/ 下 JSON 的**固定起点副本**（进程内复用），不读写真实配置——
用户会随时在网页端切换自带，测试既不能依赖其现场，更不能改写它。
"""

from __future__ import annotations

import atexit
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.web_data import (
    build_battle_config,
    build_catalog,
    set_inherent_skill_choice,
)

ROOT = Path(__file__).resolve().parents[1]
_FIXED_DIR: Path | None = None


def _fixed_dir() -> Path:
    """data/*.json 的临时副本，并去掉 inherent_skill_choice（回到各武将缺省自带）。

    v4.98 分离后 choice 存本地 general_data.json（config 只剩元数据），
    两处都要清——真实 data 里张飞/刘备/关羽存有网页端切换的选择。
    """
    global _FIXED_DIR
    if _FIXED_DIR is None:
        target = Path(tempfile.mkdtemp(prefix="inherent_choice_"))
        atexit.register(shutil.rmtree, target, ignore_errors=True)
        for path in (ROOT / "data").glob("*.json"):
            shutil.copy(path, target / path.name)
        for filename, key in (
            ("general_config.json", "general_configs"),
            ("general_data.json", "general_data"),
        ):
            path = target / filename
            doc = json.loads(path.read_text(encoding="utf-8"))
            for entry in (doc.get(key) or {}).values():
                entry.pop("inherent_skill_choice", None)
            path.write_text(
                json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        _FIXED_DIR = target
    return _FIXED_DIR


def _catalog():
    return build_catalog(_fixed_dir())


def _request(zhang_skills=None, liu_skills=None, *, seed=1):
    def zhang_entry():
        entry = {"uid": "zhang_fei", "troops": 10000, "troop_type": "SPEAR"}
        if isinstance(zhang_skills, str):
            entry["inherent_skill_uid"] = zhang_skills
        elif isinstance(zhang_skills, list):
            entry["carried_skill_uids"] = zhang_skills
        return entry

    def liu_entry():
        entry = {"uid": "liu_bei", "troops": 10000, "troop_type": "SHIELD"}
        if isinstance(liu_skills, str):
            entry["inherent_skill_uid"] = liu_skills
        elif isinstance(liu_skills, list):
            entry["carried_skill_uids"] = liu_skills
        return entry

    return {"seed": seed, "max_rounds": 1, "max_command_cost": 99, "teams": [
        {"generals": [zhang_entry()]},
        {"generals": [liu_entry()]},
    ]}


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = _catalog()
        raw = json.loads((ROOT / "data" / "generals.json").read_text(encoding="utf-8"))
        cls.raw_generals = raw["general_library"]

    def test_candidates_in_data(self) -> None:
        # v4.92：张飞新增候选梦·燕人咆哮、关羽新增多选一（原自带+梦·威震华夏）
        self.assertEqual(
            self.raw_generals["zhang_fei"]["inherent_skill_options"],
            ["yan_ren_pao_xiao", "wan_jun_qu_jiang", "meng_yan_ren_pao_xiao"],
        )
        self.assertEqual(
            self.raw_generals["liu_bei"]["inherent_skill_options"],
            ["ren_de_zai_shi", "meng_ren_de_zai_shi"],
        )
        self.assertEqual(
            self.raw_generals["guan_yu"]["inherent_skill_options"],
            ["wei_zhen_hua_xia", "meng_wei_zhen_hua_xia"],
        )
        # 其余武将不受影响
        self.assertNotIn("inherent_skill_options", self.raw_generals["gan_ning"])

    def test_catalog_exposes_options_and_current_choice(self) -> None:
        zhang = self.catalog.generals_by_uid["zhang_fei"]
        self.assertEqual(zhang["inherent_skill_id"], "yan_ren_pao_xiao",
                         "未切换时用缺省自带")
        self.assertEqual(len(zhang["inherent_skill_options"]), 3)
        self.assertEqual(len(zhang["inherent_skill_option_uids"]), 3)


class ChoicePersistenceTests(unittest.TestCase):
    """详情页切换：set_inherent_skill_choice 写 general_config 并持久化。"""

    def test_switch_and_persist(self) -> None:
        catalog = _catalog()
        result = set_inherent_skill_choice(
            {"uid": "zhang_fei", "inherent_skill_uid": "custom:wan_jun_qu_jiang"},
            catalog=catalog,
        )
        self.assertTrue(result["ok"])
        updated = result["general"]
        self.assertEqual(updated["inherent_skill_id"], "wan_jun_qu_jiang")

        # 持久化：重读目录仍是万军取将
        fresh = build_catalog(_fixed_dir())
        self.assertEqual(
            fresh.generals_by_uid["zhang_fei"]["inherent_skill_id"],
            "wan_jun_qu_jiang",
        )
        # v4.98 分离：持久化的 choice 落本地 general_data.json
        config = json.loads(
            (_fixed_dir() / "general_data.json").read_text(encoding="utf-8")
        )["general_data"]["zhang_fei"]
        self.assertEqual(config.get("inherent_skill_choice"), "wan_jun_qu_jiang")

        # 再切回缺省
        set_inherent_skill_choice(
            {"uid": "zhang_fei", "inherent_skill_uid": "custom:yan_ren_pao_xiao"},
            catalog=fresh,
        )
        final = build_catalog(_fixed_dir())
        self.assertEqual(
            final.generals_by_uid["zhang_fei"]["inherent_skill_id"],
            "yan_ren_pao_xiao",
        )

    def test_rejects_non_candidate(self) -> None:
        with self.assertRaisesRegex(ConfigError, "不能自带"):
            set_inherent_skill_choice(
                {"uid": "zhang_fei", "inherent_skill_uid": "custom:ren_de_zai_shi"},
                catalog=_catalog(),
            )
        with self.assertRaisesRegex(ConfigError, "没有可选"):
            set_inherent_skill_choice(
                {"uid": "gan_ning", "inherent_skill_uid": "custom:wan_jun_qu_jiang"},
                catalog=_catalog(),
            )


class BattleConfigTests(unittest.TestCase):
    def test_request_uid_overrides_for_battle_only(self) -> None:
        catalog = _catalog()
        config, _ = build_battle_config(_request("custom:wan_jun_qu_jiang"), catalog=catalog)
        zhang = config["teams"][0]["generals"][0]
        self.assertEqual(zhang["inherent_skill"], "wan_jun_qu_jiang")

    def test_without_request_uses_persisted_or_default(self) -> None:
        catalog = _catalog()
        config, _ = build_battle_config(_request(), catalog=catalog)
        zhang = config["teams"][0]["generals"][0]
        self.assertEqual(zhang["inherent_skill"], "yan_ren_pao_xiao")

    def test_rejects_non_candidate_request(self) -> None:
        with self.assertRaisesRegex(ConfigError, "不在候选列表"):
            build_battle_config(
                _request("custom:ren_de_zai_shi"), catalog=_catalog()
            )
        # 甘宁无候选 → 任何 inherent_skill_uid 都拒绝
        request = {"seed": 1, "max_rounds": 1, "max_command_cost": 99, "teams": [
            {"generals": [{"uid": "gan_ning", "troops": 10000,
                           "inherent_skill_uid": "custom:wan_jun_qu_jiang"}]},
            {"generals": [{"uid": "zhang_fei", "troops": 10000}]},
        ]}
        with self.assertRaisesRegex(ConfigError, "没有可选自带战法"):
            build_battle_config(request, catalog=_catalog())

    def test_candidates_cannot_be_carried_by_others(self) -> None:
        # 未选中的候选（万军取将）也不能被其他武将携带
        catalog = _catalog()
        request = {"seed": 1, "max_rounds": 1, "max_command_cost": 99, "teams": [
            {"generals": [{"uid": "liu_bei", "troops": 10000,
                           "carried_skill_uids": ["custom:wan_jun_qu_jiang"]}]},
            {"generals": [{"uid": "zhang_fei", "troops": 10000}]},
        ]}
        with self.assertRaisesRegex(ConfigError, "自带战法"):
            build_battle_config(request, catalog=catalog)

    def test_team_same_name_check_uses_chosen_inherent(self) -> None:
        # 切换后张飞的自带 = 万军取将，与刘备的仁德载世并存无冲突
        catalog = _catalog()
        config, _ = build_battle_config(
            _request("custom:wan_jun_qu_jiang"), catalog=catalog
        )
        zhang_in_config = config["teams"][0]["generals"][0]
        self.assertEqual(zhang_in_config["inherent_skill"], "wan_jun_qu_jiang")
        liu_in_config = config["teams"][1]["generals"][0]
        self.assertEqual(liu_in_config["inherent_skill"], "ren_de_zai_shi")


class ParseTests(unittest.TestCase):
    def test_options_must_include_default(self) -> None:
        skill = {"id": "s1", "name": "s1", "type": "PASSIVE", "target": "SELF",
                 "actions": [{"type": "recovery", "amount": 1}]}
        skill2 = {"id": "s2", "name": "s2", "type": "PASSIVE", "target": "SELF",
                  "actions": [{"type": "recovery", "amount": 1}]}
        general = {"name": "甲", "position": "COMMANDER", "troops": 1000,
                   "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
                   "inherent_skill": "s1", "inherent_skill_options": ["s2"]}
        with self.assertRaisesRegex(ConfigError, "必须包含缺省自带战法"):
            parse_config({
                "max_rounds": 1, "skill_library": {"s1": skill, "s2": skill2},
                "teams": [{"generals": [general]}, {"generals": [
                    {"name": "乙", "position": "COMMANDER", "troops": 1000}]}],
            })

    def test_options_duplicate_rejected(self) -> None:
        skill = {"id": "s1", "name": "s1", "type": "PASSIVE", "target": "SELF",
                 "actions": [{"type": "recovery", "amount": 1}]}
        general = {"name": "甲", "position": "COMMANDER", "troops": 1000,
                   "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
                   "inherent_skill": "s1",
                   "inherent_skill_options": ["s1", "s1"]}
        with self.assertRaisesRegex(ConfigError, "重复的战法 ID"):
            parse_config({
                "max_rounds": 1, "skill_library": {"s1": skill},
                "teams": [{"generals": [general]}, {"generals": [
                    {"name": "乙", "position": "COMMANDER", "troops": 1000}]}],
            })


class BattleEffectTests(unittest.TestCase):
    """切换后战斗里只有选中的自带生效。"""

    def _battle(self, inherent_uid):
        catalog = _catalog()
        config, _ = build_battle_config(
            {"seed": 5, "max_rounds": 1, "max_command_cost": 99, "teams": [
                {"generals": [
                    {"uid": "zhang_fei", "troops": 10000, "troop_type": "SPEAR",
                     "inherent_skill_uid": inherent_uid},
                    {"uid": "liu_bei", "troops": 10000, "troop_type": "SHIELD"},
                ]},
                {"generals": [{"uid": "dong_zhuo", "troops": 10000, "troop_type": "SPEAR"},
                              {"uid": "xu_you", "troops": 10000, "troop_type": "SPEAR", "position": "DEPUTY_1"},
                              {"uid": "yu_ji", "troops": 10000, "troop_type": "SPEAR", "position": "DEPUTY_2"}]},
            ]},
            catalog=catalog,
        )
        return build_battle(parse_config(config), seed=5)

    def test_default_skill_active_when_not_switched(self) -> None:
        battle = self._battle("custom:yan_ren_pao_xiao")
        battle.run()
        zhang = next(u for u in battle.context.units.values()
                     if getattr(u, "name", "") == "张飞")
        ids = {r.definition.skill_id for r in battle.scheduler._runtimes_of(zhang.unit_id)}
        self.assertIn("yan_ren_pao_xiao", ids)
        self.assertNotIn("wan_jun_qu_jiang", ids)

    def test_switched_skill_active_after_switch(self) -> None:
        battle = self._battle("custom:wan_jun_qu_jiang")
        battle.run()
        zhang = next(u for u in battle.context.units.values()
                     if getattr(u, "name", "") == "张飞")
        ids = {r.definition.skill_id for r in battle.scheduler._runtimes_of(zhang.unit_id)}
        self.assertIn("wan_jun_qu_jiang", ids)
        self.assertNotIn("yan_ren_pao_xiao", ids)
        # 万军取将：自身无法普通攻击（第 1 回合张飞没有普攻事件）
        normal_attacks = [e for e in battle.context.event_bus.history
                          if e.event_type.name == "NORMAL_ATTACK" and e.actor_id == zhang.unit_id]
        self.assertEqual(normal_attacks, [], "万军取将：自身无法普通攻击")


if __name__ == "__main__":
    unittest.main()

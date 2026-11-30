# -*- coding:utf-8 -*-
"""SP卢植 / 国之桢干（v4.55，2026-11-27 用户口径）。

- 武将数据：汉 / 5星 / 御6 / 适性 骑B 盾C 弓S 枪B 器械S / 六维 50 级值。
- 国之桢干（指挥 100%，战前 PRE_BATTLE_SKILL）：
  ① 我军全体统率 +施加者当时统率的 20%（flat 1 × scaling((统率+0)/5)）；
  ② 全队 10% 倒戈 / 攻心（缩放 A400/B500，读①之后的统率——用户确认按描述顺序）；
  ③ 随机 2-3 名我军受到兵刃伤害降低 3%（同缩放）× 敌方全体指挥/被动战法总数
    （`rate_count`，按携带人次计；总数 0 → 不施加；无 cap/floor）。v4.70 更正：
    此前 target_conut 拼写错误被静默忽略，实际只落 1 人。
- 同队同名战法规则：按名比对，网页端组队拒绝；跨队允许。
"""

from __future__ import annotations

import json
import unittest

from battle_arena import build_battle
from battle_arena.config import ConfigError, parse_config
from battle_arena.web_data import build_battle_config, load_catalog
from sgs_v2.battle_core.events import EventType

EXPECTED_LIFESTEAL_RATE = 0.124736  # 0.1 × (223.74+400)/500（①后统率）
EXPECTED_INCOMING_RATE_4 = 0.149683  # 0.03 × 4 个敌方指挥/被动 × 同因子
EXPECTED_DEFENSE_DELTA = 37.29  # 186.45 × 20%


def _battle_request(enemy_generals: list[dict], allies=()) -> dict:
    return {
        "seed": 11,
        "max_rounds": 2,
        "max_command_cost": 99,
        "teams": [
            # 显式清空携带：仅测自带战法，与用户的默认携带配置无关。
            {"generals": [
                {"uid": "sp_lu_zhi", "troops": 10000, "carried_skill_uids": []},
                *({"uid": uid, "troops": 10000, "carried_skill_uids": []}
                  for uid in allies),
            ]},
            {"generals": enemy_generals},
        ],
    }


class SpLuZhiDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_catalog(force=True)

    def test_general_entry(self) -> None:
        # 只校验基础资料：等级/进阶/加点/兵种是用户会在网页端调整的动态
        # 配置，测试不依赖其当前状态。
        general = self.catalog.generals_by_uid["sp_lu_zhi"]
        self.assertEqual(general["name"], "SP卢植")
        self.assertEqual(general["faction"], "汉")
        self.assertEqual(general["command_cost"], 6)
        self.assertEqual(general["star"], 5)
        self.assertEqual(general["source"], "slgsim_wiki")
        self.assertEqual(general["inherent_skill_id"], "guo_zhi_zhen_gan")
        self.assertEqual(general["base_attributes"], {
            "attack": 63.0, "defense": 86.0, "speed": 64.0,
            "intelligence": 82.0, "charisma": 81.0, "politics": 85.0,
        })
        # 适性用 base_aptitudes（生效值会随兵种宝物变化）。
        self.assertEqual(general["base_aptitudes"], {
            "CAVALRY": "B", "SHIELD": "C", "BOW": "S",
            "SPEAR": "B", "SIEGE": "S",
        })

    def test_skill_entry_parses(self) -> None:
        skill = self.catalog.skills_by_id["guo_zhi_zhen_gan"]
        self.assertEqual(skill["name"], "国之桢干")
        self.assertEqual(skill["type"], "COMMAND")
        parsed = parse_config({
            "max_rounds": 1,
            "skill_library": {"guo_zhi_zhen_gan": {
                "name": "国之桢干", "type": "COMMAND", "target": "SELF",
                "triggers": [{"event": "PRE_BATTLE_SKILL", "actions": [
                    {"type": "state", "state_id": "arena_incoming_down",
                     "damage_type": "WEAPON", "rate": 0.03,
                     "rate_count": {"side": "ENEMY",
                                    "skill_types": ["COMMAND", "PASSIVE"]},
                     "target": "FIXED_ALL_TEAM", "duration": 99},
                ]}],
            }},
            "teams": [
                {"generals": [{"name": "甲", "position": "COMMANDER",
                               "troops": 1000, "attack": 100, "defense": 100,
                               "speed": 100}]},
                {"generals": [{"name": "乙", "position": "COMMANDER",
                               "troops": 1000, "attack": 100, "defense": 100,
                               "speed": 90}]},
            ],
        })
        self.assertEqual(len(parsed.teams), 2)

    def test_rate_count_config_validation(self) -> None:
        # 内联 skill_library 里的战法只有被武将引用才会解析：
        # 用 inherent_skill 挂上坏战法，让解析链真正走到 rate_count 校验。
        base = {"teams": [
            {"generals": [{"name": "甲", "position": "COMMANDER",
                           "troops": 1000, "attack": 100, "defense": 100,
                           "speed": 100, "inherent_skill": "bad"}]},
            {"generals": [{"name": "乙", "position": "COMMANDER",
                           "troops": 1000, "attack": 100, "defense": 100,
                           "speed": 90}]},
        ]}
        for bad in (
            {"state_id": "flood", "rate": 0.1, "rate_count": {"side": "WRONG"}},
            {"state_id": "flood", "rate": 0.1,
             "rate_count": {"skill_types": ["NOPE"]}},
            {"state_id": "flood", "rate": 0.1, "rate_count": {"side": "ENEMY"}},
        ):
            config = {
                "max_rounds": 1,
                "skill_library": {"bad": {"name": "坏", "type": "COMMAND",
                                          "target": "SELF",
                                          "triggers": [{"event": "PRE_BATTLE_SKILL",
                                                        "actions": [bad]}]}},
                **base,
            }
            with self.assertRaises(ConfigError):
                parse_config(config)


class GuoZhiZhenGanBattleTests(unittest.TestCase):
    """三段效果端到端：①统率提升 ②倒戈/攻心 ③兵刃减伤×敌方计数。"""

    def _run(self, enemy_generals: list[dict], allies=()):
        # 用临时数据副本并把 SP卢植 的动态配置固定为确定起点（50 级、0 进阶、
        # 0 加点、无宝物）：这些是用户会在网页端调整的状态（2026-11-27 用户
        # 已进阶 5 次并把统率加点 100），期望值不能依赖真实数据的当前状态。
        import shutil
        import tempfile
        from pathlib import Path

        from battle_arena.general_progression import merge_general_config
        from battle_arena.web_data import DATA_DIR, build_catalog

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        data_dir = Path(temp_dir.name) / "data"
        shutil.copytree(DATA_DIR, data_dir)
        # 副本里清空 SP卢植 的默认携带与成长取整（用户会在网页端调整）：
        # 成长恢复 slgsim 查证值，保证 50 级统率 = 186.45 的确定起点。
        generals_path = data_dir / "generals.json"
        document = json.loads(generals_path.read_text(encoding="utf-8"))
        entry = document["general_library"]["sp_lu_zhi"]
        entry["carried_skills"] = []
        entry["growth"] = {
            "attack": 1.04, "defense": 2.05, "speed": 0.55,
            "intelligence": 2.07, "charisma": 1.65, "politics": 1.76,
        }
        generals_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        catalog = build_catalog(data_dir)
        fixed = merge_general_config(
            catalog.generals_by_uid["sp_lu_zhi"],
            {
                "level": 50,
                "advancement": 0,
                "allocated_attributes": {},
                "troop_type": None,
                "troop_treasure": None,
                "troop_treasure_slot": None,
            },
        )
        catalog.generals_by_uid["sp_lu_zhi"] = fixed
        catalog.generals[
            [g["uid"] for g in catalog.generals].index("sp_lu_zhi")
        ] = fixed
        config, _ = build_battle_config(
            _battle_request(enemy_generals, allies), catalog=catalog
        )
        battle = build_battle(parse_config(config), seed=11)
        applied: dict[tuple[str, str], float] = {}
        defense_deltas: list[float] = []

        def on_applied(event) -> None:
            payload = dict(event.payload or {})
            state_id = payload.get("state_id")
            if payload.get("source_skill_id") != "guo_zhi_zhen_gan":
                return
            if state_id == "runtime_attribute_bonus":
                changes = (payload.get("attribute_changes") or {}).get(
                    "changes"
                ) or []
                for change in changes:
                    if change.get("attribute") == "defense":
                        defense_deltas.append(float(change.get("delta") or 0))
                return
            if state_id not in ("weapon_lifesteal", "strategy_lifesteal",
                                "arena_incoming_down"):
                return
            instances = battle.context.states.find(
                owner_id=event.target_id, state_id=state_id
            )
            for instance in instances:
                params = instance.runtime_params
                ratio = getattr(params, "ratio", None)
                rate = getattr(params, "rate", None)
                if ratio is not None:
                    applied[(state_id, event.target_id)] = round(
                        ratio.numerator / ratio.denominator, 6
                    )
                elif rate is not None:
                    applied[(state_id, event.target_id)] = round(
                        float(rate), 6
                    )
                break

        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED, on_applied
        )
        battle.run()
        return applied, defense_deltas, battle

    def test_three_segments_with_four_enemy_skills(self) -> None:
        # 敌方（SP法正 + 甘宁）：指挥 3 + 被动 1 = 4 个。
        applied, defense_deltas, battle = self._run([
            {"uid": "sp_fa_zheng", "troops": 10000},
            {"uid": "gan_ning", "troops": 10000},
        ])
        counts = battle.context.metadata["arena_team_skill_type_counts"]
        self.assertEqual(
            counts["B"]["COMMAND"] + counts["B"]["PASSIVE"], 4
        )
        # ① 统率提升 = 自身统率 × 20%。
        self.assertTrue(defense_deltas)
        for delta in defense_deltas:
            self.assertAlmostEqual(delta, EXPECTED_DEFENSE_DELTA, places=1)
        # ②③ 读①之后的统率（用户确认按描述顺序）。
        lifesteal = {
            rate
            for (state_id, _), rate in applied.items()
            if state_id in ("weapon_lifesteal", "strategy_lifesteal")
        }
        self.assertEqual(len(lifesteal), 1)
        rate = lifesteal.pop()
        self.assertAlmostEqual(rate, EXPECTED_LIFESTEAL_RATE, delta=0.001)
        incoming = [
            r for (state_id, _), r in applied.items()
            if state_id == "arena_incoming_down"
        ]
        self.assertTrue(incoming)
        for rate in incoming:
            self.assertAlmostEqual(rate, EXPECTED_INCOMING_RATE_4, delta=0.001)

    def test_zero_enemy_count_skips_state(self) -> None:
        # 敌方全 ACTIVE/突击（自带水淹七军 + 携带当锋摧决/刮骨疗毒）→
        # 指挥/被动计数 0，③ 不施加（用户确认），①② 照常。
        applied, _deltas, battle = self._run([
            {"uid": "sp_guan_yu", "troops": 10000,
             "carried_skill_uids": [
                 "custom:dang_feng_cui_jue", "custom:gua_gu_liao_du",
             ]},
        ])
        counts = battle.context.metadata["arena_team_skill_type_counts"]
        zero_side = counts.get("B") or {}
        self.assertEqual(
            zero_side.get("COMMAND", 0) + zero_side.get("PASSIVE", 0), 0
        )
        self.assertFalse(
            [key for key in applied if key[0] == "arena_incoming_down"],
            "敌方计数为 0 时不应施加兵刃减伤",
        )
        self.assertTrue(
            [key for key in applied if key[0] == "weapon_lifesteal"],
            "①② 不受敌方计数影响",
        )

    def test_segment_three_lands_on_two_to_three_allies(self) -> None:
        # v4.70 更正：③“我军群体（2-3人）”= 随机 2-3 名我军（我军 3 人时）。
        applied, _deltas, _battle = self._run(
            [{"uid": "sp_fa_zheng", "troops": 10000},
             {"uid": "gan_ning", "troops": 10000}],
            allies=("sp_guan_yu", "sp_cao_cao"),
        )
        owners = {owner for (state_id, owner) in applied
                  if state_id == "arena_incoming_down"}
        self.assertIn(len(owners), (2, 3), "③应落在随机 2-3 名我军身上")
        self.assertTrue(
            [key for key in applied if key[0] == "weapon_lifesteal"],
            "①② 照常",
        )


class SameNameSkillRuleTests(unittest.TestCase):
    """同队同名战法唯一（v4.55，用户口径 2026-11-27）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_catalog(force=True)

    def test_same_team_same_name_rejected(self) -> None:
        request = {
            "seed": 1, "max_rounds": 1, "max_command_cost": 99,
            "teams": [
                {"generals": [
                    {"uid": "sp_fa_zheng", "troops": 1000,
                     "carried_skill_uids": ["custom:xu_shi_dai_fa"]},
                    {"uid": "cao_cao", "troops": 1000,
                     "carried_skill_uids": ["custom:xu_shi_dai_fa"]},
                ]},
                {"generals": [{"uid": "sp_lu_zhi", "troops": 1000}]},
            ],
        }
        with self.assertRaisesRegex(
            ConfigError, "同队不能携带同名战法：【蓄势待发】"
        ):
            build_battle_config(request, catalog=self.catalog)

    def test_cross_team_same_name_allowed(self) -> None:
        request = {
            "seed": 1, "max_rounds": 1, "max_command_cost": 99,
            "teams": [
                {"generals": [
                    {"uid": "sp_fa_zheng", "troops": 1000,
                     "carried_skill_uids": ["custom:xu_shi_dai_fa"]},
                    {"uid": "cao_cao", "troops": 1000,
                     "carried_skill_uids": ["custom:fei_gong_zhi_sheng"]},
                ]},
                {"generals": [
                    {"uid": "sp_lu_zhi", "troops": 1000},
                    {"uid": "sp_guan_yu", "troops": 1000,
                     "carried_skill_uids": ["custom:xu_shi_dai_fa"]},
                ]},
            ],
        }
        config, _ = build_battle_config(request, catalog=self.catalog)
        parse_config(config)


if __name__ == "__main__":
    unittest.main()

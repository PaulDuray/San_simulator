# -*- coding:utf-8 -*-
"""刚毅/洞察语义（2026-11-15）：拦截、净化、刷新重判、敌军限定、捕获豁免。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.general_progression import merge_general_config
from sgs_v2.battle_core.events import EventType


def _general(name, *, position="COMMANDER", troops=100000, speed=100,
             inherent=None, skills=None):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 50,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["carried_skills"] = skills
    return general


def _gang_yi_trigger(rate: float) -> dict:
    """BATTLE_START 触发施加刚毅（在战前施加的已有负面之后落地）。"""

    return {
        "id": "gangyi_probe", "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "BATTLE_START", "chance": 1.0,
             "actions": [{"type": "state", "state_id": "gang_yi",
                          "effect_chance": rate, "duration": 5, "removable": True,
                          "target": "SELF"}]},
        ],
    }


def _gang_yi_static(rate: float) -> dict:
    # v4.80：原生 apply_states 施加刚毅会双重掷骰（守卫禁止），改经
    # PRE_BATTLE_SKILL 触发器的 state 动作施加——同为战前、早于敌方负面。
    return {
        "id": "gangyi_probe", "type": "COMMAND", "target": "SELF",
        "triggers": [
            {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
             "actions": [{"type": "state", "state_id": "gang_yi",
                          "effect_chance": rate, "duration": 5,
                          "removable": True, "target": "SELF"}]},
        ],
    }


def _state_extra(state_id: str) -> dict:
    """构造各状态的合法 state 动作参数。"""

    extra = {"state_id": state_id, "duration": 3, "removable": True}
    if state_id in ("burn", "flood", "poison", "rout", "sandstorm",
                    "rebellion"):
        extra["continuous_damage_coefficient"] = 0.5
    if state_id == "arena_incoming_up":
        extra["rate"] = 0.2
        extra["damage_type"] = "WEAPON"
    return extra


def _applier(skill_id: str, state_id: str, *, target="FIXED_ALL_ENEMIES",
             static=False) -> dict:
    state_entry = _state_extra(state_id)
    if static:
        # 战前 COMMAND 施加：静态目标按施放者视角解析（敌方施给我方）。
        return {
            "id": skill_id, "type": "COMMAND", "target": target,
            "apply_states": [state_entry],
        }
    return {
        "id": skill_id, "type": "ACTIVE", "activation_chance": 1.0,
        "target": target, "apply_states": [state_entry],
    }


def _collect(battle, event_type):
    events: list = []
    battle.context.event_bus.subscribe(event_type, events.append)
    return events


class GangYiBlockTests(unittest.TestCase):
    """拦截：rate 1.0 全拦、rate 0.0 全不拦、友军来源不拦、负属性拦。"""

    def test_rate_one_blocks_all_negatives(self) -> None:
        for state_id in ("silence", "disarm", "stun", "burn", "ambush",
                         "false_report", "capture", "arena_incoming_up"):
            with self.subTest(state_id=state_id):
                battle = build_battle(parse_config({
                    "max_rounds": 2,
                    "teams": [
                        {"generals": [
                            _general("敌方甲",
                                     inherent=_applier("applier_probe",
                                                       state_id)),
                        ]},
                        {"generals": [
                            _general("刚毅方",
                                     inherent=_gang_yi_static(1.0)),
                        ]},
                    ],
                }), seed=5)
                applied = _collect(battle, EventType.STATE_APPLIED)
                battle.run()
                landed = [
                    e for e in applied
                    if e.payload.get("state_id") == state_id
                    and e.payload.get("owner_id") == "B1"
                ]
                self.assertFalse(landed, f"{state_id} 应被刚毅拦截")

    def test_rate_zero_blocks_nothing(self) -> None:
        battle = build_battle(parse_config({
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("敌方甲",
                             inherent=_applier("applier_probe", "silence")),
                ]},
                {"generals": [
                    _general("刚毅方", inherent=_gang_yi_static(0.0)),
                ]},
            ],
        }), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        landed = [
            e for e in applied
            if e.payload.get("state_id") == "silence"
            and e.payload.get("owner_id") == "B1"
        ]
        self.assertTrue(landed, "rate 0 刚毅不应拦截任何施加")

    def test_ally_source_negative_not_blocked(self) -> None:
        """友军来源的负面不受刚毅影响（敌军限定口径）。"""

        battle = build_battle(parse_config({
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("敌方甲", speed=90,
                             inherent=_applier("applier_probe", "silence")),
                ]},
                {"generals": [
                    _general("刚毅方", speed=110,
                             inherent=_gang_yi_static(1.0)),
                    _general("刚毅队友", position="DEPUTY_1", inherent={
                        "id": "ally_applier", "type": "COMMAND",
                        "target": "FIXED_ALL_TEAM",
                        "apply_states": [{"state_id": "silence",
                                          "duration": 3, "removable": True}],
                    }),
                ]},
            ],
        }), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        by_ally = [
            e for e in applied
            if e.payload.get("state_id") == "silence"
            and e.payload.get("owner_id") == "B1"
            and e.payload.get("source_skill_id") == "ally_applier"
        ]
        self.assertTrue(by_ally, "友军来源的负面状态不应被拦截")

    def test_negative_attribute_bonus_blocked(self) -> None:
        """负值属性修饰属负面被拦截；正值属性增益不被拦。"""

        for amount, should_block in ((-64, True), (64, False)):
            with self.subTest(amount=amount):
                enemy = {
                    "id": "attr_probe", "type": "ACTIVE",
                    "activation_chance": 1.0, "target": "FIXED_ALL_ENEMIES",
                    "actions": [
                        {"type": "attribute", "target": "FIXED_ALL_ENEMIES",
                         "attribute": "attack", "mode": "flat",
                         "amount": amount, "duration": 2,
                         "removable": False},
                    ],
                }
                battle = build_battle(parse_config({
                    "max_rounds": 2,
                    "teams": [
                        {"generals": [_general("敌方甲", inherent=enemy)]},
                        {"generals": [
                            _general("刚毅方",
                                     inherent=_gang_yi_static(1.0)),
                        ]},
                    ],
                }), seed=5)
                applied = _collect(battle, EventType.STATE_APPLIED)
                battle.run()
                landed = [
                    e for e in applied
                    if e.payload.get("state_id") == "runtime_attribute_bonus"
                    and e.payload.get("owner_id") == "B1"
                ]
                self.assertEqual(bool(landed), not should_block)


class GangYiPurgeTests(unittest.TestCase):
    """净化：施加刚毅时对已有敌军负面逐个判定；捕获豁免。

    顺序约定：敌方 COMMAND 战前施加负面（战前准备阶段）→ 持有者
    BATTLE_START 触发施加刚毅（战前准备结束后）→ 净化判定。
    """

    def _battle_with_preexisting(self, *, pre_state, holder_rate):
        enemy = _applier("pre_applier", pre_state, static=True)
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("敌方甲", speed=90, inherent=enemy),
                ]},
                {"generals": [
                    _general("刚毅方", speed=110,
                             inherent=_gang_yi_trigger(holder_rate)),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        removed = _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        return removed

    def test_rate_one_purges_existing_silence(self) -> None:
        removed = self._battle_with_preexisting(
            pre_state="silence", holder_rate=1.0
        )
        purged = [
            e for e in removed
            if e.payload.get("state_id") == "silence"
            and e.payload.get("owner_id") == "B1"
        ]
        self.assertTrue(purged, "施加刚毅（100%）应净化已有沉默")

    def test_rate_zero_keeps_existing_silence(self) -> None:
        removed = self._battle_with_preexisting(
            pre_state="silence", holder_rate=0.0
        )
        purged = [
            e for e in removed
            if e.payload.get("state_id") == "silence"
        ]
        self.assertFalse(purged, "判定失败（rate 0）的负面应保留")

    def test_capture_not_purged(self) -> None:
        removed = self._battle_with_preexisting(
            pre_state="capture", holder_rate=1.0
        )
        purged = [
            e for e in removed
            if e.payload.get("state_id") == "capture"
        ]
        self.assertFalse(purged, "捕获不可被刚毅净化")

    def test_positive_attribute_bonus_not_purged(self) -> None:
        enemy = {
            "id": "attr_probe", "type": "COMMAND", "target": "SELF",
            "actions": [
                {"type": "attribute", "target": "SELF", "attribute": "attack",
                 "mode": "flat", "amount": 64, "duration": 5,
                 "removable": False},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("敌方甲", speed=90, inherent=enemy)]},
                {"generals": [
                    _general("刚毅方", speed=110,
                             inherent=_gang_yi_trigger(1.0)),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        removed = _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        purged = [
            e for e in removed
            if e.payload.get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertFalse(purged, "正值属性增益不是负面，不应被净化")

    def test_reapply_gang_yi_rejudges_existing(self) -> None:
        """再次施加刚毅时对已有负面重新判定（0 判定失败 → 1 净化）。"""

        # 刷新者用 ROUND_START 触发器施加（触发器不受计穷限制）。
        enemy = _applier("pre_applier", "silence", static=True)
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("敌方甲", speed=90, inherent=enemy),
                ]},
                {"generals": [
                    _general("刚毅方", speed=110,
                             inherent=_gang_yi_static(0.0)),
                    _general("刷新者", position="DEPUTY_1", inherent={
                        "id": "refresh_probe", "type": "COMMAND",
                        "target": "SELF",
                        "triggers": [
                            {"event": "ROUND_START", "chance": 1.0,
                             "trigger_round": 1,
                             "actions": [{"type": "state",
                                          "state_id": "gang_yi",
                                          "effect_chance": 1.0, "duration": 5,
                                          "removable": True,
                                          "target": "FIXED_ALL_TEAM"}]},
                        ],
                    }),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        removed = _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        purged = [
            e for e in removed
            if e.payload.get("state_id") == "silence"
        ]
        self.assertTrue(purged, "再次施加刚毅应对已有负面重新判定并净化")


class PreparedConversionTests(unittest.TestCase):
    """预备→正式转换是已接受状态的衍生落地，不重新判定拦截。"""

    def test_prepared_flood_converts_under_gang_yi(self) -> None:
        enemy = {
            "id": "prepared_applier", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "flood",
                              "prepared": True, "convert_round": 1,
                              "continuous_damage_coefficient": 0.5,
                              "target": "FIXED_ALL_ENEMIES",
                              "duration": 2, "removable": True}]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("敌方甲", speed=90, inherent=enemy),
                ]},
                {"generals": [
                    _general("刚毅方", speed=110,
                             inherent=_gang_yi_static(0.0)),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        converted = [
            e for e in applied
            if e.payload.get("state_id") == "flood"
            and e.payload.get("owner_id") == "B1"
        ]
        self.assertTrue(converted, "已接受的水攻预备应正常转换，不再拦截")


class InsightReworkTests(unittest.TestCase):
    """洞察改造：施加时净化已有控制、新控制拦截、捕获不拦。"""

    def test_insight_purges_existing_silence(self) -> None:
        enemy = _applier("pre_applier", "silence", static=True)
        holder = {
            "id": "insight_probe", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "BATTLE_START", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "insight",
                              "duration": 5, "removable": True,
                              "target": "SELF"}]},
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [_general("敌方甲", speed=90, inherent=enemy)]},
                {"generals": [
                    _general("洞察方", speed=110, inherent=holder),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        removed = _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        purged = [
            e for e in removed
            if e.payload.get("state_id") == "silence"
        ]
        self.assertTrue(purged, "施加洞察应净化已有控制状态")

    def test_insight_blocks_new_control_not_capture(self) -> None:
        holder = {
            "id": "insight_probe", "type": "COMMAND", "target": "SELF",
            "apply_states": [{"state_id": "insight", "duration": 5,
                              "removable": True}],
        }
        for state_id, should_land in (("silence", False), ("capture", True)):
            with self.subTest(state_id=state_id):
                enemy = _applier("applier_probe", state_id)
                config = {
                    "max_rounds": 1,
                    "teams": [
                        {"generals": [_general("敌方甲", inherent=enemy)]},
                        {"generals": [_general("洞察方", inherent=holder)]},
                    ],
                }
                battle = build_battle(parse_config(config), seed=5)
                applied = _collect(battle, EventType.STATE_APPLIED)
                battle.run()
                landed = [
                    e for e in applied
                    if e.payload.get("state_id") == state_id
                    and e.payload.get("owner_id") == "B1"
                ]
                self.assertEqual(
                    bool(landed), should_land,
                    f"洞察对 {state_id} 的拦截判定不符",
                )


class FalseReportSuppressGangYiTests(unittest.TestCase):
    """伪报压制：指挥来源的刚毅被压制后不再拦截。"""

    def test_suppressed_gang_yi_does_not_block(self) -> None:
        # rate 0 刚毅让伪报先落地 → 伪报压制指挥来源的刚毅 → silence 落地。
        enemy = {
            "id": "false_report_applier", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "FIXED_ALL_ENEMIES",
            "apply_states": [
                {"state_id": "false_report", "duration": 3,
                 "removable": True},
                {"state_id": "silence", "duration": 3, "removable": True},
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {"generals": [_general("敌方甲", inherent=enemy)]},
                {"generals": [
                    _general("刚毅方", inherent=_gang_yi_static(0.0)),
                ]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        landed = [
            e for e in applied
            if e.payload.get("state_id") == "silence"
            and e.payload.get("owner_id") == "B1"
        ]
        self.assertTrue(
            landed, "被伪报压制的刚毅不应再拦截后续负面状态"
        )


class XuShiQiMouEndToEndTests(unittest.TestCase):
    """虚实奇谋端到端：施加刚毅（2-3 人）而非洞察。"""

    def test_real_entry_applies_gang_yi(self) -> None:
        data_dir = Path(__file__).resolve().parents[1] / "data"
        generals = json.loads(
            (data_dir / "generals.json").read_text(encoding="utf-8")
        )["general_library"]
        configs = json.loads(
            (data_dir / "general_config.json").read_text(encoding="utf-8")
        )["general_configs"]
        skills_doc = json.loads(
            (data_dir / "skills.json").read_text(encoding="utf-8")
        )
        skills = skills_doc["skill_library"]
        merged = {
            gid: merge_general_config(general, configs.get(gid))
            for gid, general in generals.items()
        }
        positions = {
            "sp_fa_zheng": "COMMANDER", "sp_guan_yu": "DEPUTY_1",
            "ma_dai": "DEPUTY_2", "zhang_jiao": "COMMANDER",
            "yu_ji": "DEPUTY_1", "zuo_ci": "DEPUTY_2",
        }
        for gid, position in positions.items():
            merged[gid]["position"] = position
        # 马岱基础条目自带藤甲兵（兵种战法要求全队盾兵）、张角自带
        # 锋矢阵（阵法要求全队有兵种）——显式指定兵种，摆脱对本地
        # general_data.json 活数据的依赖（v5.09）。
        for gid in ("sp_fa_zheng", "sp_guan_yu", "ma_dai"):
            merged[gid]["troop_type"] = "SHIELD"
        for gid in ("zhang_jiao", "yu_ji", "zuo_ci"):
            merged[gid]["troop_type"] = "SPEAR"
        # 打破战前跨队同速排序依赖
        merged["zhang_jiao"]["speed"] = (
            float(merged["sp_fa_zheng"]["speed"]) + 5.0
        )
        config = {
            "max_rounds": 8,
            "general_library": merged,
            "skill_library": skills,
            # sp_guan_yu 自带藏器待时（cang_qi 特殊状态定义在数据
            # special_states 段）——必须一并传入，否则状态表缺定义。
            "special_states": skills_doc.get("special_states") or {},
            "teams": [
                {"generals": ["sp_fa_zheng", "sp_guan_yu", "ma_dai"]},
                {"generals": ["zhang_jiao", "yu_ji", "zuo_ci"]},
            ],
        }
        battle = build_battle(parse_config(config), seed=7)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        gang_yi_targets = {
            e.payload.get("owner_id")
            for e in applied
            if e.payload.get("state_id") == "gang_yi"
        }
        self.assertTrue(gang_yi_targets, "8 回合内应至少施加一次刚毅")
        self.assertLessEqual(len(gang_yi_targets), 3, "每次至多 3 人")


if __name__ == "__main__":
    unittest.main()

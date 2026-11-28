# -*- coding: utf-8 -*-
"""威慑重写回归（v4.57，2026-11-28 用户口径）。

威慑 = 使持有者一个非阵法战法失效：
- 五类战法（主动/突击/被动/指挥/兵种）的触发器/施放全部停发；
- 被封战法已施加给任何人（含队友）的状态暂停，到期/净化后恢复并出战报行；
- 同来源连施产生新实例（各自绑定不同战法），全部被绑定则施加失败；
- 战报文案逐字（用户确认）：获得/无法发动/施加失败/到期/净化；
- 镜像互封不递归。

另含不战蚀谋规避新口径（按实例叠加 + 获得者=造成或受到该次普攻的武将）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.report import render_report

INTIMIDATION_STATE_ID = "intimidation"

WEISHE = {
    "id": "ws_src",
    "name": "威慑源",
    "type": "COMMAND",
    "target": "SELF",
    "triggers": [
        {
            "event": "ROUND_START",
            "chance": 1.0,
            "actions": [
                {
                    "type": "state",
                    "state_id": INTIMIDATION_STATE_ID,
                    "target": "FIXED_ALL_ENEMIES",
                    "duration": 1,
                    "removable": True,
                }
            ],
        }
    ],
}

# 净化探针用被动来源（施放者等级 被动 ≥ 指挥 > 主动/突击），才能按
# 通用可移除性规则净化指挥来源的威慑；净化默认作用于目标选中单位，
# 需用 group 强制选择敌方（同草船借箭写法）。
CLEANSE_WEISHE = {
    "id": "ws_cleanse",
    "name": "净化威慑",
    "type": "PASSIVE",
    "target": "SELF",
    "triggers": [
        {
            "event": "ROUND_START",
            "chance": 1.0,
            "actions": [
                {
                    "type": "group",
                    "target": "FIXED_ALL_ENEMIES",
                    "actions": [{"type": "cleanse"}],
                }
            ],
        }
    ],
}


def _damage_probe(skill_id: str, name: str, skill_type: str) -> dict:
    """行动开始造成一次伤害的探针（被动/指挥/兵种走触发器；主动/突击走施放）。"""

    probe = {"id": skill_id, "name": name, "type": skill_type}
    if skill_type in ("ACTIVE", "ASSAULT"):
        probe["activation_chance"] = 1.0
        probe["target"] = "SINGLE_RANDOM_ENEMY"
        probe["actions"] = [
            {"type": "damage", "damage_type": "WEAPON", "coefficient": 0.5}
        ]
    else:
        if skill_type == "TROOP":
            probe["required_troop_type"] = "SPEAR"
            probe["special_troop_id"] = "TEST_TROOP"
        probe["target"] = "SELF"
        probe["triggers"] = [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "damage",
                        "damage_type": "WEAPON",
                        "coefficient": 0.5,
                        "target": "SINGLE_RANDOM_ENEMY",
                    }
                ],
            }
        ]
    return probe


def _buff_command(skill_id: str, name: str, amount: int = 200) -> dict:
    """战前给我军全体挂统率提升的指挥战法（验证来源暂停/恢复）。"""

    return {
        "id": skill_id,
        "name": name,
        "type": "COMMAND",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL",
                "chance": 1.0,
                "actions": [
                    {
                        "type": "attribute",
                        "target": "FIXED_ALL_TEAM",
                        "attribute": "DEFENSE",
                        "mode": "flat",
                        "amount": amount,
                        "duration": 99,
                        "removable": True,
                    }
                ],
            }
        ],
    }


def _general(name: str, speed: float, skills: list[str], **extra) -> dict:
    general = {
        "name": name,
        "position": extra.pop("position", "COMMANDER"),
        "troops": 10000,
        "attack": 100,
        "defense": 100,
        "speed": speed,
        "intelligence": 100,
        "carried_skills": skills,
        "troop_type": "SPEAR",
        "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _config(team_a: list[dict], team_b: list[dict], *, max_rounds=1, seed=1,
            library_extra: dict | None = None) -> dict:
    library = {"ws_src": WEISHE, "ws_cleanse": CLEANSE_WEISHE}
    if library_extra:
        library.update(library_extra)
    return parse_config(
        {
            "max_rounds": max_rounds,
            "seed": seed,
            "skill_library": library,
            "teams": [{"generals": team_a}, {"generals": team_b}],
        }
    )


def _run(config, seed: int = 1):
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


def _history(battle):
    return battle.context.event_bus.history


def _skill_fires(battle, skill_id: str) -> int:
    return sum(
        1
        for event in _history(battle)
        if event.event_type.name == "DAMAGE_DEALT"
        and (event.payload or {}).get("source_skill_id") == skill_id
    )


def _applied_intimidations(battle):
    return [
        event
        for event in _history(battle)
        if event.event_type.name == "STATE_APPLIED"
        and (event.payload or {}).get("state_id") == INTIMIDATION_STATE_ID
    ]


class SealBlocksAllSkillTypesTests(unittest.TestCase):
    """五类战法在威慑下全部停发（v4.57 之前只有主动/突击被封）。"""

    def test_each_skill_type_sealed(self) -> None:
        cases = [
            ("ac_probe", "主动探针", "ACTIVE"),
            ("as_probe", "突击探针", "ASSAULT"),
            ("ps_probe", "被动探针", "PASSIVE"),
            ("cm_probe", "指挥探针", "COMMAND"),
            ("tr_probe", "兵种探针", "TROOP"),
        ]
        library = {"ws_src": WEISHE}
        for skill_id, name, skill_type in cases:
            library[skill_id] = _damage_probe(skill_id, name, skill_type)
            baseline = _run(
                _config(
                    [_general("甲", 300, [])],
                    [_general("乙", 100, [skill_id])],
                    library_extra=library,
                ),
                seed=1,
            )
            sealed = _run(
                _config(
                    [_general("甲", 300, ["ws_src"])],
                    [_general("乙", 100, [skill_id])],
                    library_extra=library,
                ),
                seed=1,
            )
            self.assertGreater(
                _skill_fires(baseline, skill_id),
                0,
                f"{name} 基线应发动（无威慑对照）",
            )
            self.assertEqual(
                _skill_fires(sealed, skill_id),
                0,
                f"{name} 被威慑后仍发动",
            )
            self.assertEqual(len(_applied_intimidations(sealed)), 1)

    def test_formation_not_in_pool_and_still_fires(self) -> None:
        # 持有者同时有阵法与被动：威慑绑定被动，阵法不受影响。
        formation = {
            "id": "fmt_probe",
            "name": "阵法探针",
            "type": "FORMATION",
            "applicable_troop_types": ["SPEAR"],
            "target": "SELF",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "damage",
                            "damage_type": "WEAPON",
                            "coefficient": 0.5,
                            "target": "SINGLE_RANDOM_ENEMY",
                        }
                    ],
                }
            ],
        }
        library = {
            "ws_src": WEISHE,
            "fmt_probe": formation,
            "ps_probe": _damage_probe("ps_probe", "被动探针", "PASSIVE"),
        }
        sealed = _run(
            _config(
                [_general("甲", 300, ["ws_src"])],
                [_general("乙", 100, ["fmt_probe", "ps_probe"])],
                library_extra=library,
            ),
            seed=1,
        )
        self.assertEqual(_skill_fires(sealed, "ps_probe"), 0, "被动应被封")
        self.assertGreater(_skill_fires(sealed, "fmt_probe"), 0, "阵法不进可封池")
        bound = _applied_intimidations(sealed)[0].payload["bound_skill_id"]
        self.assertEqual(bound, "ps_probe")


class SealSemanticsTests(unittest.TestCase):
    def test_reapply_creates_new_instance_with_other_binding(self) -> None:
        ps = _damage_probe("ps_probe", "被动探针", "PASSIVE")
        cm = _damage_probe("cm_probe", "指挥探针", "COMMAND")
        second = {
            "id": "ws_two",
            "name": "威慑源二",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": INTIMIDATION_STATE_ID,
                            "target": "SINGLE_RANDOM_ENEMY",
                            "duration": 1,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        library = {"ws_src": WEISHE, "ws_two": second, "ps_probe": ps, "cm_probe": cm}
        battle = _run(
            _config(
                [_general("甲", 300, ["ws_src", "ws_two"])],
                [_general("乙", 100, ["ps_probe", "cm_probe"])],
                library_extra=library,
            ),
            seed=1,
        )
        applied = _applied_intimidations(battle)
        self.assertEqual(len(applied), 2, "连施两次应产生两个实例")
        bindings = {event.payload["bound_skill_id"] for event in applied}
        self.assertEqual(bindings, {"ps_probe", "cm_probe"}, "应绑定不同战法")

    def test_all_sealed_rejects_and_keeps_existing(self) -> None:
        cm = _damage_probe("cm_probe", "指挥探针", "COMMAND")
        second = {
            "id": "ws_two",
            "name": "威慑源二",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": INTIMIDATION_STATE_ID,
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 1,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        library = {"ws_src": WEISHE, "ws_two": second, "cm_probe": cm}
        battle = _run(
            _config(
                [_general("甲", 300, ["ws_src", "ws_two"])],
                [_general("乙", 100, ["cm_probe"])],
                library_extra=library,
            ),
            seed=1,
        )
        applied = _applied_intimidations(battle)
        self.assertEqual(len(applied), 1, "唯一战法全部被绑定后不再产生新实例")
        rejections = [
            event
            for event in _history(battle)
            if event.event_type.name == "STATE_APPLICATION_REJECTED"
            and (event.payload or {}).get("state_id") == INTIMIDATION_STATE_ID
        ]
        self.assertTrue(rejections, "空池应发布施加拒绝事件")
        self.assertEqual(applied[0].payload["bound_skill_id"], "cm_probe")

    def test_mirror_mutual_seal_does_not_recurse(self) -> None:
        buff = _buff_command("cm_buff", "指挥增益")
        library = {"ws_src": WEISHE, "cm_buff": buff}
        battle = _run(
            _config(
                [_general("甲", 300, ["ws_src", "cm_buff"])],
                [_general("乙", 250, ["ws_src", "cm_buff"])],
                max_rounds=2,
                library_extra=library,
            ),
            seed=1,
        )
        self.assertTrue(_history(battle), "镜像互封战斗应完整结束")


class PauseResumeTests(unittest.TestCase):
    def _buffed_battle(self, seed: int = 1, max_rounds: int = 1):
        buff = _buff_command("cm_buff", "指挥增益", amount=200)
        library = {"ws_src": WEISHE, "ws_cleanse": CLEANSE_WEISHE, "cm_buff": buff}
        config = _config(
            [_general("甲", 300, ["ws_src"])],
            [
                _general("乙", 100, ["cm_buff"]),
                _general("丙", 90, [], position="DEPUTY_1"),
            ],
            max_rounds=max_rounds,
            library_extra=library,
        )
        return _run(config, seed=seed)

    def test_seal_pauses_states_on_holder_and_ally(self) -> None:
        battle = self._buffed_battle()
        report = render_report(battle.context, battle.scheduler.records)
        # 指挥增益给我军全体挂 +200 统率；威慑封禁该战法后全员暂停。
        self.assertIn("乙 获得状态【威慑】：【指挥增益】失效", report)
        self.assertIn(
            "乙 因【威慑】效果失效：统率 -200（320.0 → 120.0）（来源 乙，指挥增益）",
            report,
        )
        self.assertIn(
            "丙 因【威慑】效果失效：统率 -200（320.0 → 120.0）（来源 乙，指挥增益）",
            report,
        )

    def test_resume_lines_on_expiry(self) -> None:
        battle = self._buffed_battle(max_rounds=3)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn(
            "乙 的状态【威慑】到期：【指挥增益】恢复生效", report
        )
        self.assertIn(
            "乙 因【威慑】解除，效果恢复：统率 +200（120.0 → 320.0）（来源 乙，指挥增益）",
            report,
        )
        self.assertIn(
            "丙 因【威慑】解除，效果恢复：统率 +200（120.0 → 320.0）（来源 乙，指挥增益）",
            report,
        )
        # 恢复后属性回到含增益值。
        final_defense = [
            event.payload
            for event in _history(battle)
            if event.event_type.name == "STATE_APPLIED"
            and (event.payload or {}).get("state_id") == "runtime_attribute_bonus"
        ]
        self.assertTrue(final_defense)

    def test_resume_line_on_cleanse(self) -> None:
        library = {
            "ws_src": WEISHE,
            "ws_cleanse": CLEANSE_WEISHE,
            "cm_buff": _buff_command("cm_buff", "指挥增益", amount=200),
        }
        battle = _run(
            _config(
                # 乙速度快于甲：先被封（第 1 回合），随后净化威慑。
                [_general("甲", 300, ["ws_src", "ws_cleanse"])],
                [_general("乙", 400, ["cm_buff"])],
                max_rounds=2,
                library_extra=library,
            ),
            seed=1,
        )
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("乙 获得状态【威慑】：【指挥增益】失效", report)
        self.assertIn("乙 的状态【威慑】被净化：【指挥增益】恢复生效", report)
        self.assertIn(
            "乙 因【威慑】解除，效果恢复：统率 +200（120.0 → 320.0）（来源 乙，指挥增益）",
            report,
        )


class ReportCopyTests(unittest.TestCase):
    def test_trigger_blocked_note_is_verbatim_and_deduped_per_round(self) -> None:
        cm = _damage_probe("cm_probe", "指挥探针", "COMMAND")
        library = {"ws_src": WEISHE, "cm_probe": cm}
        battle = _run(
            _config(
                [_general("甲", 300, ["ws_src"])],
                [_general("乙", 100, ["cm_probe"])],
                library_extra=library,
            ),
            seed=1,
        )
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("因为乙的威慑效果，指挥探针无法发动", report)
        self.assertEqual(
            report.count("因为乙的威慑效果，指挥探针无法发动"), 1
        )

    def test_failed_application_note_is_verbatim(self) -> None:
        cm = _damage_probe("cm_probe", "指挥探针", "COMMAND")
        second = {
            "id": "ws_two",
            "name": "威慑源二",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": INTIMIDATION_STATE_ID,
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 1,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        library = {"ws_src": WEISHE, "ws_two": second, "cm_probe": cm}
        battle = _run(
            _config(
                [_general("甲", 300, ["ws_src", "ws_two"])],
                [_general("乙", 100, ["cm_probe"])],
                library_extra=library,
            ),
            seed=1,
        )
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("乙 的战法均已失效，【威慑】施加失败", report)


class EvasionStackTests(unittest.TestCase):
    """不战蚀谋规避新口径：按实例叠加，获得者=造成或受到该次普攻的武将。"""

    EVADE_A = {
        "id": "ev_a",
        "name": "规避甲",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "NORMAL_ATTACK_AFTER",
                "conditions": {"subject_side": "TEAM"},
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "evasion",
                        "effect_chance": 0.05,
                        "target": "TRIGGER_COUNTERPART",
                        "duration": 2,
                        "max_stacks": 8,
                        "stack_mode": "instance",
                        "removable": True,
                    }
                ],
            }
        ],
    }
    EVADE_B = {
        "id": "ev_b",
        "name": "规避乙",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "NORMAL_ATTACK_AFTER",
                "conditions": {"target_side": "TEAM"},
                "chance": 1.0,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "evasion",
                        "effect_chance": 0.05,
                        "target": "TRIGGER_TARGET",
                        "duration": 2,
                        "max_stacks": 8,
                        "stack_mode": "instance",
                        "removable": True,
                    }
                ],
            }
        ],
    }

    def _evaded_battle(self):
        library = {"ev_a": self.EVADE_A, "ev_b": self.EVADE_B}
        return _run(
            _config(
                [_general("甲", 300, ["ev_a"])],
                [_general("乙", 200, ["ev_b"])],
                max_rounds=1,
                library_extra=library,
            ),
            seed=1,
        )

    def test_attacker_and_defender_each_gain_evasion(self) -> None:
        battle = self._evaded_battle()
        applied = [
            event
            for event in _history(battle)
            if event.event_type.name == "STATE_APPLIED"
            and (event.payload or {}).get("state_id") == "evasion"
        ]
        holders = {event.payload["owner_id"] for event in applied}
        self.assertEqual(len(holders), 2, "攻守双方应各获得规避")
        self.assertEqual(len(applied), 2, "每次普攻各产生一层")

    def test_real_buzhan_definitions_match_confirmed_semantics(self) -> None:
        from battle_arena.data_store import load_data_libraries

        skill = load_data_libraries().skills["bu_zhan_shi_mou"]
        triggers = [
            trigger
            for trigger in skill["triggers"]
            if trigger["event"] == "NORMAL_ATTACK_AFTER"
        ]
        self.assertEqual(len(triggers), 2, "应拆成造成/受到两条触发器")
        for trigger in triggers:
            action = trigger["actions"][0]
            self.assertEqual(action["stack_mode"], "instance")
            self.assertEqual(action["max_stacks"], 8)
        targets = {
            trigger["conditions"]["subject_side"]: trigger["actions"][0]["target"]
            for trigger in triggers
            if "subject_side" in trigger["conditions"]
        }
        self.assertEqual(targets.get("TEAM"), "TRIGGER_COUNTERPART")


if __name__ == "__main__":
    unittest.main()

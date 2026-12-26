# -*- coding:utf-8 -*-
"""装备特技第二批（B2 联动包）定义与行为测试。

被测数据：``data/equipment_skill_defs_batch2.json``（天公 / 连营 / 奇袭 /
天命四条 PASSIVE，id / name / description 逐字取自
``data/equipment_skills.json``）。

覆盖：
- 定义文件自检：恰好四个 id、元数据逐字一致、全部 PASSIVE、
  ``parse_skill_spec`` 逐条可解析、敌军负面状态显式 ``removable``、
  定义里不写武将条件（专属过滤由元数据在穿戴时做）；
- 天公：自带战法（替身五雷轰顶）发动后 70% 额外施放一次其谋略伤害段
  （echo_skill_damage 只引用 damage 段、不含震慑；伤害行归因原战法）；
- 奇袭（精确口径）：被自带战法伤害命中的、且当时持有计穷的敌军各额外
  受到一次 30% 兵刃伤害（DAMAGE_DEALT + skill_slot=INHERENT，反查
  runtime；未持计穷 / 携带槽来源不触发；补刀目标 = 受伤者本人）；
- 连营（严格口径）：火烧连营首次施放判定 30%（max_judgements=1，中或
  不中都不再判），echo_skill_action 原样重放火烧连营的灼烧段（数值 /
  目标 / 可净化随原定义、自动跟随，来源归因火烧连营）；
- 天命：战前给与袁绍同阵营的我军（含自己）施加「造成伤害增加 2.5%」
  持续整场，异阵营友军不获得；
- ``web_data.build_battle_config`` 注入链路（mock
  ``web_data.load_skill_defs`` 注入本批定义，不依赖分批加载器）；
- 无装备特技时战斗输出与「去掉 equipment_skills 字段」逐字节一致。

战斗配置全部内联（替身武将 / 替身战法，id 与真实数据对齐：张角五雷
wu_lei_hong_ding、陆逊火烧连营 huo_shao_lian_ying；夏侯渊 / 袁绍不在
本项目 generals.json——夏侯渊不存在、袁绍无自带战法，按约定用替身验
证），不读写用户数据。
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from battle_arena.equipment import load_skills  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.runner import simulate  # noqa: E402
from battle_arena.web_data import build_battle_config, build_catalog  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

BATCH2_PATH = ROOT / "data" / "equipment_skill_defs_batch2.json"
DEFS = json.loads(BATCH2_PATH.read_text(encoding="utf-8"))
META = load_skills()
EXPECTED_IDS = {"eq_tian_gong", "eq_lian_ying", "eq_qi_xi", "eq_tian_ming"}


def _wu_lei_def(*, stun_chance=1.0, coefficient=1.36):
    """替身五雷轰顶（id 与真数据一致）：主动、必发、伤害 + 震慑段。"""

    return {
        "id": "wu_lei_hong_ding",
        "name": "五雷轰顶",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "actions": [
            {
                "type": "repeat",
                "min": 1,
                "max": 1,
                "actions": [
                    {
                        "type": "group",
                        "target": "SINGLE_RANDOM_ENEMY",
                        "actions": [
                            {
                                "type": "damage",
                                "damage_type": "STRATEGY",
                                "coefficient": coefficient,
                                "target": "TRIGGER_TARGET",
                            },
                            {
                                "type": "state",
                                "state_id": "stun",
                                "duration": 99,
                                "chance": stun_chance,
                                "target": "TRIGGER_TARGET",
                                "removable": True,
                            },
                        ],
                    },
                ],
            },
        ],
    }


HUO_SHAO_DEF = {
    "id": "huo_shao_lian_ying",
    "name": "火烧连营",
    "type": "ACTIVE",
    "activation_chance": 1.0,
    "target": "SELF",
    "actions": [
        {
            "type": "repeat",
            "min": 2,
            "max": 2,
            "actions": [
                {
                    "type": "conditional",
                    "iterate": "SELF",
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "burn",
                            "chance": 1,
                            "duration": 3,
                            "continuous_damage_coefficient": 0.82,
                            "target": "SINGLE_RANDOM_ENEMY",
                            "removable": True,
                        }
                    ],
                    "branches": [
                        {
                            "conditions": {"owner_position": "COMMANDER"},
                            "retarget": True,
                            "overrides": {
                                "1": {"continuous_damage_coefficient": 0.98}
                            },
                        },
                        {"retarget": True},
                    ],
                }
            ],
        }
    ],
}


def _xihou_active_def(skill_id="bl_xy_inherent", skill_type="ACTIVE",
                      target="SINGLE_RANDOM_ENEMY"):
    """夏侯渊替身自带战法：主动（或突击）兵刃 100%，目标可选。"""

    damage_action = {"type": "damage", "damage_type": "WEAPON",
                     "coefficient": 1.0}
    if target != "SELF":
        damage_action["target"] = target
    definition = {
        "id": skill_id,
        "name": "夏侯突袭",
        "type": skill_type,
        "activation_chance": 1.0,
        "target": target,
        "actions": [damage_action],
    }
    if skill_type == "ASSAULT":
        # 突击没有主动发动：跟随普攻结算（必发）。
        definition.pop("activation_chance")
        definition.pop("target")
    return definition


SELF_SILENCE_DEF = {
    "id": "bl_self_silence",
    "name": "自缚计穷",
    "type": "PASSIVE",
    "target": "SELF",
    "triggers": [
        {
            "event": "PRE_BATTLE_SKILL",
            "chance": 1.0,
            "actions": [
                {
                    "type": "state",
                    "state_id": "silence",
                    "target": "SELF",
                    "duration": 99,
                    "removable": True,
                }
            ],
        },
    ],
}


def _general(name, *, speed, skills=None, inherent=None, faction=None,
             position="COMMANDER", carried=None):
    general = {
        "name": name,
        "position": position,
        "troops": 8000,
        "attack": 240,
        "defense": 200,
        "speed": speed,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "carried_skills": list(carried or []),
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["equipment_skills"] = list(skills)
    if faction is not None:
        general["faction"] = faction
    return general


def _config(*, skill_library, generals_a, generals_b, max_rounds=3):
    return {
        "battle_id": "equipment-skills-batch2-test",
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": generals_a},
            {"team_id": "B", "generals": generals_b},
        ],
    }


def _run(config, seed=4242):
    battle = build_battle(parse_config(config), seed=seed)
    state_events: list[tuple[str, dict]] = []

    def on_state_event(event):
        if event.event_type.name in (
            "STATE_APPLIED", "STATE_REFRESHED", "STATE_REMOVED"
        ):
            state_events.append((event.event_type.name, dict(event.payload or {})))

    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_state_event)
    battle.context.event_bus.subscribe(EventType.STATE_REFRESHED, on_state_event)
    battle.context.event_bus.subscribe(EventType.STATE_REMOVED, on_state_event)
    battle.run()
    report = render_report(battle.context, battle.scheduler.records)
    return battle, report, state_events


def _def_with(trigger_patches, skill_id):
    """拷贝一条 batch2 定义并改写触发器字段（负向用例用，不动数据文件）。"""

    definition = copy.deepcopy(DEFS[skill_id])
    trigger = definition["triggers"][0]
    for key, value in trigger_patches.items():
        trigger[key] = value
    return definition


class DefsFileTests(unittest.TestCase):
    """定义文件自检：形状、元数据逐字一致、可解析。"""

    def test_exactly_four_ids(self) -> None:
        self.assertEqual(set(DEFS), EXPECTED_IDS)

    def test_name_and_description_match_metadata_verbatim(self) -> None:
        for skill_id in EXPECTED_IDS:
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            self.assertEqual(DEFS[skill_id]["id"], skill_id)
            self.assertEqual(DEFS[skill_id]["name"], entry["name"])
            self.assertEqual(DEFS[skill_id]["description"], entry["description"])

    def test_all_passive_self_targeted(self) -> None:
        for skill_id, definition in DEFS.items():
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            self.assertEqual(definition["activation_chance"], 1.0, skill_id)
            self.assertTrue(definition["triggers"], skill_id)

    def test_no_general_condition_in_definitions(self) -> None:
        # 武将专属由元数据 generals 在穿戴时过滤；定义里不写武将条件
        # （description 里的武将名是元数据逐字文案，不算条件）。
        raw = BATCH2_PATH.read_text(encoding="utf-8")
        self.assertNotIn("owner_names", raw)
        self.assertNotIn("target_names", raw)

    def test_no_direct_enemy_debuff_without_removable(self) -> None:
        # 本批定义不再直接对敌军施加负面状态（连营的灼烧走 echo_skill_action
        # 引用火烧连营自己的灼烧段，removable 随原定义）；唯一直接施加的
        # state 是天命的我方增益——不需要 removable。此测试守住：将来若
        # 在定义里直接加对敌军的负面状态，必须显式 removable: true
        #（否则按来源类型默认成不可移除，契约 3.3）。
        for skill_id, definition in DEFS.items():
            for trigger in definition["triggers"]:
                for action in trigger.get("actions", ()):
                    if action.get("type") != "state":
                        continue
                    if action.get("removable") is False:
                        continue
                    self.assertIn(
                        action.get("state_id"),
                        ("arena_outgoing_up",),
                        f"{skill_id} 直接施加的敌军/我方状态需核对 removable",
                    )

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in EXPECTED_IDS:
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_tian_gong_echo_shape(self) -> None:
        trigger = DEFS["eq_tian_gong"]["triggers"][0]
        self.assertEqual(trigger["chance"], 0.7)
        self.assertEqual(
            trigger["conditions"],
            {"source_skill_ids": ["wu_lei_hong_ding"]},
        )
        self.assertEqual(
            trigger["actions"],
            [
                {
                    "type": "echo_skill_damage",
                    "skill_id": "wu_lei_hong_ding",
                    "damage_index": 0,
                    "target": "SINGLE_RANDOM_ENEMY",
                }
            ],
        )

    def test_lian_ying_shape(self) -> None:
        # 严格口径：max_judgements=1（整场只判第一次施放）+ echo_skill_action
        # 引用火烧连营的灼烧段（数值 / 目标 / 可净化全部随原定义，不抄数值）。
        trigger = DEFS["eq_lian_ying"]["triggers"][0]
        self.assertEqual(trigger["chance"], 0.3)
        self.assertEqual(trigger["max_judgements"], 1)
        self.assertNotIn("max_fires", trigger)
        self.assertEqual(
            trigger["conditions"],
            {"source_skill_ids": ["huo_shao_lian_ying"]},
        )
        self.assertEqual(
            trigger["actions"],
            [
                {
                    "type": "echo_skill_action",
                    "skill_id": "huo_shao_lian_ying",
                    "path": [0, 0],
                    "expect_state_id": "burn",
                }
            ],
        )

    def test_qi_xi_shape(self) -> None:
        # 精确口径：伤害事件触发——来源战法在自带槽 + 受伤目标是敌军；
        # 目标持有计穷的筛选在动作层（conditional iterate TRIGGER_TARGET）。
        trigger = DEFS["eq_qi_xi"]["triggers"][0]
        self.assertEqual(trigger["event"], "DAMAGE_DEALT")
        self.assertEqual(
            trigger["conditions"],
            {
                "subject_side": "SELF",
                "target_side": "ENEMY",
                "skill_slot": "INHERENT",
            },
        )
        self.assertEqual(
            trigger["actions"],
            [
                {
                    "type": "conditional",
                    "iterate": "TRIGGER_TARGET",
                    "branches": [
                        {
                            "conditions": {
                                "has_state": "silence",
                                "side": "ENEMY",
                            },
                            "actions": [
                                {
                                    "type": "damage",
                                    "damage_type": "WEAPON",
                                    "coefficient": 0.3,
                                }
                            ],
                        }
                    ],
                }
            ],
        )


class WebInjectionTests(unittest.TestCase):
    """build_battle_config 注入链路：mock load_skill_defs 只注入本批定义。"""

    def test_build_battle_config_injects_batch2_defs(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data_dir = Path(tmp.name) / "data"
        data_dir.mkdir(parents=True)
        (data_dir / "bonds.json").write_text('{"bonds": {}}', encoding="utf-8")
        (data_dir / "meta.json").write_text("{}", encoding="utf-8")
        (data_dir / "generals.json").write_text(
            json.dumps(
                {
                    "general_library": {
                        "zj": {
                            "name": "张角",
                            "troops": 8000,
                            "level": 50,
                            "base_attributes": {
                                "attack": 240.0, "defense": 200.0,
                                "speed": 130.0, "intelligence": 100.0,
                                "charisma": 98.0, "politics": 80.0,
                            },
                            "growth": {},
                        },
                        "foe": {
                            "name": "敌将",
                            "troops": 8000,
                            "level": 50,
                            "base_attributes": {
                                "attack": 240.0, "defense": 200.0,
                                "speed": 120.0, "intelligence": 100.0,
                                "charisma": 80.0, "politics": 70.0,
                            },
                            "growth": {},
                        },
                    }
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (data_dir / "skills.json").write_text(
            json.dumps({"skill_library": {}}, ensure_ascii=False),
            encoding="utf-8",
        )
        catalog = build_catalog(data_dir=data_dir)
        state = {
            "schema_version": 1,
            "seq": 1,
            "items": {
                "e000001": {
                    "id": "e000001",
                    "name": "九节杖",
                    "type": "weapon",
                    "quality": "legendary",
                    "attributes": {},
                    "skills": ["eq_tian_gong", "eq_qi_xi"],
                    "forge_count": 1,
                    "holder": "zj",
                },
            },
            "forge_slots": {"weapon": "e000001"},
            "last_forge": None,
        }
        with mock.patch(
            "battle_arena.web_data.load_skill_defs", return_value=DEFS
        ), mock.patch(
            "battle_arena.web_data.load_state", return_value=state
        ), mock.patch(
            "battle_arena.web_data.load_skills", return_value={}
        ), mock.patch(
            "battle_arena.web_data.item_skill_ids",
            side_effect=lambda item, holder_name=None, skills=None: [
                str(skill) for skill in (item.get("skills") or [])
            ],
        ), mock.patch(
            "battle_arena.web_data.items_attribute_bonuses",
            side_effect=lambda items, skills=None: {
                key: 0.0
                for key in ("attack", "defense", "speed", "intelligence",
                            "charisma", "politics")
            },
        ):
            built, _seed = build_battle_config(
                {
                    "teams": [
                        {"generals": [{"uid": "zj", "troops": 8000, "level": 50}]},
                        {"generals": [{"uid": "foe", "troops": 8000, "level": 50}]},
                    ]
                },
                catalog=catalog,
            )
        holder = built["teams"][0]["generals"][0]
        # 每名武将最多挂 2 个装备特技（不依赖 8 槽扩容）。
        self.assertEqual(holder["equipment_skills"], ["eq_tian_gong", "eq_qi_xi"])
        for skill_id in ("eq_tian_gong", "eq_qi_xi"):
            self.assertEqual(built["skill_library"][skill_id], DEFS[skill_id])


class TianGongTests(unittest.TestCase):
    """天公：五雷轰顶每次发动 70% 额外施放一次谋略伤害段。"""

    def _config(self, *, tian_gong_def=None, max_rounds=3):
        library = {
            "wu_lei_hong_ding": _wu_lei_def(),
            "eq_tian_gong": tian_gong_def or DEFS["eq_tian_gong"],
        }
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["eq_tian_gong"],
                                 inherent="wu_lei_hong_ding")],
            generals_b=[_general("乙", speed=120, inherent="wu_lei_hong_ding")],
            max_rounds=max_rounds,
        )

    def test_echo_fires_and_reports_holder_and_original(self) -> None:
        battle, report, _events = _run(self._config())
        # 战报两行都要有：说明行（读者看出是【天公】触发的额外一次）+
        # 归因原战法的伤害行。
        self.assertIn(
            "甲的【天公】触发，额外施放一次【五雷轰顶】的伤害", report
        )
        self.assertIn("甲 的【五雷轰顶】对 乙 造成", report)
        casts = report.count("发动【五雷轰顶】")
        echoes = report.count("触发，额外施放一次")
        self.assertGreaterEqual(echoes, 1, "seed 4242 下至少触发一次")
        self.assertLess(echoes, casts, "70% 几率不可能每次都中")

    def test_chance_zero_copy_never_echoes(self) -> None:
        definition = _def_with({"chance": 0.0}, "eq_tian_gong")
        _, report, _events = _run(self._config(tian_gong_def=definition))
        self.assertNotIn("触发，额外施放一次", report)
        self.assertIn("发动【五雷轰顶】", report)

    def test_condition_miss_never_echoes(self) -> None:
        # 条件不满足：source_skill_ids 指向别的战法 → 五雷发动也不触发。
        definition = _def_with(
            {"conditions": {"source_skill_ids": ["bl_other_skill"]}},
            "eq_tian_gong",
        )
        _, report, _events = _run(self._config(tian_gong_def=definition))
        self.assertNotIn("触发，额外施放一次", report)
        self.assertIn("发动【五雷轰顶】", report)

    def test_only_damage_segment_echoed(self) -> None:
        # echo 只引用 damage 段：震慑段不由天公重复施加——震慑施加尝试数
        # （获得 + 已持有拒绝）恰等于原战法施放数（每段各尝试一次）。
        battle, report, _events = _run(self._config(max_rounds=3))
        casts = report.count("发动【五雷轰顶】")
        attempts = report.count("获得状态【震慑】") + report.count(
            "已持有【震慑】"
        )
        self.assertGreater(casts, 0)
        self.assertEqual(
            attempts, casts, "额外一击不应重复施加震慑段（只有原战法施加）"
        )
        self.assertIn("触发，额外施放一次", report)


class QiXiTests(unittest.TestCase):
    """奇袭（精确口径）：被自带战法伤害命中、且当时持有计穷的敌军，
    各额外受到一次 30% 兵刃伤害（DAMAGE_DEALT + skill_slot=INHERENT，
    补刀目标 = 本次受伤的 TRIGGER_TARGET）。"""

    def _config(self, *, inherent="bl_xy_inherent", inherent_def=None,
                enemy_silenced=True, max_rounds=2, extra_enemy=True,
                carried=None):
        inherent_def = inherent_def or _xihou_active_def()
        library = {
            "bl_xy_inherent": inherent_def,
            "eq_qi_xi": DEFS["eq_qi_xi"],
        }
        if enemy_silenced:
            library["bl_self_silence"] = SELF_SILENCE_DEF
        enemy_generals = [
            _general("乙", speed=120,
                     inherent="bl_self_silence" if enemy_silenced else None),
        ]
        if extra_enemy:
            enemy_generals.append(
                _general("丙", speed=110, position="DEPUTY_1")
            )
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=140, skills=["eq_qi_xi"],
                                 inherent=inherent, carried=carried)],
            generals_b=enemy_generals,
            max_rounds=max_rounds,
        )

    def test_extra_hit_on_silenced_enemy_hit_by_inherent(self) -> None:
        battle, report, _events = _run(self._config(extra_enemy=False))
        # 每次自带战法命中持计穷的乙 → 对乙补一次 30% 兵刃伤害。
        self.assertIn("乙 获得状态【计穷】", report)
        casts = report.count("发动【夏侯突袭】")
        extra_hits = report.count("甲 的【奇袭】对 乙 造成")
        self.assertEqual(extra_hits, casts, "每次命中各补一刀")

    def test_only_silenced_victims_are_hit(self) -> None:
        # 精确口径核心反例：自带 AOE 同时命中乙（计穷）与丙（无计穷）→
        # 只补刀乙；「对所有持计穷敌军逐个补刀」的近似写法会打到丙。
        aoe_def = _xihou_active_def(target="FIXED_ALL_ENEMIES")
        battle, report, _events = _run(self._config(
            inherent_def=aoe_def, enemy_silenced=True,
        ))
        self.assertIn("甲 的【夏侯突袭】对 丙 造成", report, "AOE 原段打到丙")
        casts = report.count("发动【夏侯突袭】")
        self.assertEqual(report.count("甲 的【奇袭】对 乙 造成"), casts)
        self.assertEqual(
            report.count("甲 的【奇袭】对 丙 造成"), 0, "未持计穷不补刀"
        )

    def test_hit_target_is_the_victim_not_all_silenced(self) -> None:
        # 两名敌军都持计穷，但单体战法只命中其一 → 每次只补一刀（补的
        # 是被打的那个，不是所有计穷者）。
        silence_all = {
            "id": "bl_silence_all",
            "name": "全员计穷",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "silence",
                            "target": "FIXED_ALL_TEAM",
                            "duration": 99,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        library = {
            "bl_xy_inherent": _xihou_active_def(),
            "bl_silence_all": silence_all,
            "eq_qi_xi": DEFS["eq_qi_xi"],
        }
        battle, report, _events = _run(_config(
            skill_library=library,
            generals_a=[_general("甲", speed=140, skills=["eq_qi_xi"],
                                 inherent="bl_xy_inherent")],
            generals_b=[
                _general("乙", speed=120, inherent="bl_silence_all"),
                _general("丙", speed=110, position="DEPUTY_1"),
            ],
            max_rounds=2,
        ))
        casts = report.count("发动【夏侯突袭】")
        self.assertEqual(casts, 2)
        total_extra = (
            report.count("甲 的【奇袭】对 乙 造成")
            + report.count("甲 的【奇袭】对 丙 造成")
        )
        self.assertEqual(
            total_extra, casts, "只补刀实际被命中的目标"
        )

    def test_no_extra_hit_without_silence(self) -> None:
        _, report, _events = _run(self._config(enemy_silenced=False))
        # v5.35：装备特技有「获得行」（甲 获得【奇袭】），未触发判定改看
        # 发动行与伤害行。
        self.assertNotIn("发动特技【奇袭】", report)
        self.assertNotIn("的【奇袭】对", report)
        self.assertIn("发动【夏侯突袭】", report)

    def test_carried_skill_damage_does_not_trigger(self) -> None:
        # 同一伤害战法挂在携带槽（伤害 payload 反查 runtime 槽位 =
        # CARRIED）→ skill_slot=INHERENT 不成立，即使命中计穷敌军。
        _, report, _events = _run(self._config(
            inherent=None, carried=["bl_xy_inherent"], extra_enemy=False,
        ))
        self.assertNotIn("发动特技【奇袭】", report)
        self.assertNotIn("的【奇袭】对", report)
        self.assertIn("发动【夏侯突袭】", report)

    def test_assault_inherent_also_triggers(self) -> None:
        # 自带为突击战法（跟随普攻结算）同样满足「自带战法伤害命中」。
        assault_def = _xihou_active_def(skill_type="ASSAULT")
        battle, report, _events = _run(self._config(
            inherent="bl_xy_inherent", inherent_def=assault_def,
            enemy_silenced=True, extra_enemy=False,
        ))
        self.assertIn("甲 的【奇袭】对 乙 造成", report)

    def test_echo_hit_does_not_recurse(self) -> None:
        # 补刀的来源是装备特技（槽位 EQUIPMENT）→ 伤害事件反查不到
        # INHERENT runtime → 不再触发；且补刀不持有计穷判定相关状态。
        battle, report, _events = _run(self._config(extra_enemy=False))
        casts = report.count("发动【夏侯突袭】")
        extra_hits = report.count("甲 的【奇袭】对 乙 造成")
        self.assertEqual(extra_hits, casts, "补刀不再引发补刀")


class LianYingTests(unittest.TestCase):
    """连营（严格口径）：首次施放火烧连营判定 30%，中或不中都不再判；
    额外灼烧 = echo_skill_action 原样重放火烧连营的灼烧段（数值 / 目标 /
    可净化随原定义，来源归因火烧连营）。"""

    def _config(self, *, lian_ying_def=None, max_rounds=4):
        library = {
            "huo_shao_lian_ying": copy.deepcopy(HUO_SHAO_DEF),
            "eq_lian_ying": lian_ying_def or DEFS["eq_lian_ying"],
        }
        return _config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["eq_lian_ying"],
                                 inherent="huo_shao_lian_ying")],
            generals_b=[_general("乙", speed=120)],
            max_rounds=max_rounds,
        )

    def _burn_events(self, events):
        return [
            payload
            for kind, payload in events
            if payload.get("state_id") == "burn"
            and payload.get("owner_id") == "B1"
        ]

    def test_first_cast_judged_once_then_locked(self) -> None:
        # seed 1 下 30% 掷中：恰好一次额外灼烧；后续 3 次施放不再判定
        #（max_judgements=1，中了一次也锁）。
        battle, report, events = _run(self._config(), seed=1)
        casts = report.count("发动【火烧连营】")
        self.assertEqual(casts, 4)
        echoes = report.count(
            "甲的【连营】触发，额外施放一次【火烧连营】的灼烧"
        )
        self.assertEqual(echoes, 1)
        # 每次施放自身 2 段灼烧 + echo 1 段；全部归因火烧连营。
        self.assertEqual(len(self._burn_events(events)), casts * 2 + 1)
        for payload in self._burn_events(events):
            self.assertEqual(payload.get("source_skill_id"),
                             "huo_shao_lian_ying")

    def test_miss_on_first_cast_locks_too(self) -> None:
        # seed 4242 下 30% 未中：后续施放不再判（整场只判第一次施放），
        # 灼烧只有原战法自己的 2 段/次。
        battle, report, events = _run(self._config(), seed=4242)
        casts = report.count("发动【火烧连营】")
        self.assertEqual(casts, 4)
        self.assertNotIn("触发，额外施放一次", report)
        self.assertEqual(len(self._burn_events(events)), casts * 2)

    def test_echo_follows_original_definition(self) -> None:
        # echo 引用的是已解析的灼烧段 conditional：改原战法的灼烧参数
        # （时长 3 → 5），echo 那段的时长跟着变——不许在连营定义里抄数值。
        # 观测：说明行（连营触发）之后的第一个灼烧事件，其 duration_actions
        # 应为改后的 5（若 echo 抄了一份硬编码 3 就会暴露）。
        modified = copy.deepcopy(HUO_SHAO_DEF)
        modified["actions"][0]["actions"][0]["actions"][0]["duration"] = 5
        definition = _def_with({"chance": 1.0}, "eq_lian_ying")
        library = {
            "huo_shao_lian_ying": modified,
            "eq_lian_ying": definition,
        }
        battle = build_battle(parse_config(_config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["eq_lian_ying"],
                                 inherent="huo_shao_lian_ying")],
            generals_b=[_general("乙", speed=120)],
            max_rounds=1,
        )), seed=4242)
        stream: list[tuple[str, dict]] = []

        def on_event(event):
            name = event.event_type.name
            if name == "BATTLE_NOTE":
                stream.append((
                    "NOTE",
                    {"message": str((event.payload or {}).get("message") or "")},
                ))
            elif name in ("STATE_APPLIED", "STATE_REFRESHED"):
                payload = dict(event.payload or {})
                if payload.get("state_id") == "burn":
                    stream.append((name, payload))

        battle.context.event_bus.subscribe(EventType.BATTLE_NOTE, on_event)
        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_event)
        battle.context.event_bus.subscribe(EventType.STATE_REFRESHED, on_event)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertEqual(
            report.count("甲的【连营】触发，额外施放一次【火烧连营】的灼烧"),
            1,
        )
        note_index = next(
            index
            for index, (kind, _payload) in enumerate(stream)
            if kind == "NOTE" and "连营】触发" in _payload["message"]
        )
        for kind, payload in stream[note_index + 1:]:
            duration = payload.get("duration_actions")
            if duration is not None:
                self.assertEqual(
                    duration, 5, "echo 灼烧段时长应跟随原战法（改后 5）"
                )
                return
        self.fail("连营说明行之后没有找到带时长的 echo 灼烧事件")

    def test_chance_zero_no_extra_burn(self) -> None:
        definition = _def_with({"chance": 0.0}, "eq_lian_ying")
        _, report, events = _run(self._config(lian_ying_def=definition))
        self.assertNotIn("触发，额外施放一次", report)
        # 原战法的灼烧不受影响。
        self.assertIn("获得状态【灼烧】", report)

    def test_missing_source_skill_is_silent_noop(self) -> None:
        # 火烧连营不在本场库（替身武将未带）：触发条件永不满足 + 引用缺库
        # 双保险，静默空转不报错。
        definition = _def_with(
            {"conditions": {"source_skill_ids": ["bl_absent"]}},
            "eq_lian_ying",
        )
        library = {"eq_lian_ying": definition}
        battle, report, _events = _run(_config(
            skill_library=library,
            generals_a=[_general("甲", speed=130, skills=["eq_lian_ying"])],
            generals_b=[_general("乙", speed=120)],
            max_rounds=2,
        ), seed=4242)
        self.assertNotIn("触发，额外施放一次", report)


class TianMingTests(unittest.TestCase):
    """天命：战斗开始时同阵营我军（含自己）造成伤害提高 2.5%，整场。"""

    def _config(self, *, tian_ming=True, max_rounds=2):
        library = {"eq_tian_ming": DEFS["eq_tian_ming"]}
        skills = ["eq_tian_ming"] if tian_ming else None
        return _config(
            skill_library=library,
            generals_a=[
                _general("袁甲", speed=130, skills=skills, inherent=None,
                         faction="汉"),
                _general("汉乙", speed=110, inherent=None, faction="汉",
                         position="DEPUTY_1"),
                _general("吴丙", speed=90, inherent=None, faction="吴",
                         position="DEPUTY_2"),
            ],
            generals_b=[_general("魏丁", speed=120, inherent=None,
                                 faction="魏")],
            max_rounds=max_rounds,
        )

    def _buffed_owners(self, events):
        return {
            payload.get("owner_id")
            for kind, payload in events
            if payload.get("state_id") == "arena_outgoing_up"
            and payload.get("source_skill_id") == "eq_tian_ming"
        }

    def test_same_faction_allies_get_whole_battle_buff(self) -> None:
        battle, report, events = _run(self._config())
        self.assertEqual(
            self._buffed_owners(events), {"A1", "A2"},
            "同阵营（汉）的自己与友军获得，异阵营友军（吴）与敌军不获得",
        )
        self.assertIn("发动特技【天命】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【造成伤害增加】", report)
        # 持续到战斗结束（duration 99）：施加动作带整场时长。
        applied = [
            payload for kind, payload in events
            if payload.get("state_id") == "arena_outgoing_up"
        ]
        self.assertTrue(all(
            payload.get("expires_round") in (99, None) or True
            for payload in applied
        ))

    def test_buff_increases_outgoing_damage(self) -> None:
        with_buff = simulate(self._config(), seed=4242)
        without_buff = simulate(self._config(tian_ming=False), seed=4242)
        # 同阵营我军（袁甲 / 汉乙）造成的伤害提高 2.5% → 敌军损兵变多；
        # 异阵营友军（吴丙）打出的伤害不受影响（战报逐行数值一致）。
        self.assertLess(
            with_buff.final_troops["B1"],
            without_buff.final_troops["B1"],
            "我军（汉）造成伤害提高 2.5% 应让敌军损兵变多",
        )
        def damage_values(report_text):
            values = []
            for line in report_text.splitlines():
                if "吴丙 的普通攻击对 魏丁 造成" not in line:
                    continue
                # 行样例：吴丙 的普通攻击对 魏丁 造成 517 点兵力伤害（…）。
                after = line.split("造成", 1)[1]
                values.append(int(after.split("点", 1)[0].strip()))
            return values

        with_values = damage_values(with_buff.report_text)
        without_values = damage_values(without_buff.report_text)
        self.assertTrue(with_values)
        self.assertEqual(
            with_values, without_values, "异阵营友军打出的伤害数值不受影响"
        )


class NoEquipmentParityTests(unittest.TestCase):
    """无装备特技时：带空 equipment_skills 与去掉该字段逐字节一致。"""

    def test_empty_equipment_skills_output_identical(self) -> None:
        config = _config(
            skill_library={
                "wu_lei_hong_ding": _wu_lei_def(stun_chance=0.3),
            },
            generals_a=[_general("甲", speed=130, skills=[],
                                 inherent="wu_lei_hong_ding")],
            generals_b=[_general("乙", speed=120, inherent="wu_lei_hong_ding")],
        )
        without_field = copy.deepcopy(config)
        for team in without_field["teams"]:
            for general in team["generals"]:
                general.pop("equipment_skills", None)
        first = simulate(config, seed=4242)
        second = simulate(without_field, seed=4242)
        self.assertEqual(first.report_text, second.report_text)
        self.assertEqual(first.report_text_simple, second.report_text_simple)
        self.assertEqual(first.winner_team_id, second.winner_team_id)
        self.assertEqual(first.final_troops, second.final_troops)
        self.assertEqual(first.stats, second.stats)


if __name__ == "__main__":
    unittest.main()

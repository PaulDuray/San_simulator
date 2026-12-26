# -*- coding:utf-8 -*-
"""v5.35 新武将包：马超 / 华佗 / 夏侯渊 / 貂蝉 / 黄月英 + 五个自带战法。

属性取自 slgsim（初始 + 成长 × 49 = 50 级值，全部核验）；
战法描述逐字照抄 slgsim 页面原文，受X影响缩放按 v5.11 校准基准公式
（cal = (加点后面板 × 1.2 + 20) × 1.1；b = cal2 − cal1 = 92.4；
a = 184.8 − cal1；锚点 = 50级无进阶无典藏无动态全加点翻倍 / 满进阶典藏动态三倍，
基础值写 floor / rate_floor / chance_floor 保底）。

口径（每条原文片段对应至少一个 test，改口径时两处一起改）：
- 槊血纵横「获得34点武力」= 战前 attribute +34            → test_shuo_xue_attack_buff
- 槊血纵横「54%群攻」= 战前 cleave 0.54                    → test_shuo_xue_cleave
- 槊血纵横「自身为主将时，自身普通攻击有34%概率（受武力影响）
  选择敌方统率最低武将」= NORMAL_ATTACK_START + redirect_normal_attack
  （目标 SINGLE_LOWEST_DEFENSE_ENEMY，主将条件在触发器 conditions）
                                                          → test_shuo_xue_retarget_lowest_defense
                                                          → test_shuo_xue_chance_formula
                                                          → test_shuo_xue_retarget_commander_condition
- 青囊「我军群体（2人）获得40统率（受智力影响）及急救效果」
  = PRE_BATTLE group CHOOSE_N_RANDOM_TEAM(2)：attribute DEFENSE 40
  （floor 40）+ state first_aid                            → test_qing_nang_buffs_two_allies
                                                          → test_qing_nang_defense_amount
- 急救「每次受到伤害时有50%几率回复（治疗率96%，受智力影响）」
  = first_aid effect_chance 0.5 / heal_coefficient 0.96 /
  attribute INTELLIGENCE，持续 4 回合                      → test_qing_nang_first_aid_last_four_rounds
- 将行其疾「普通攻击之后，对随机敌军单体兵刃158%」
  = ASSAULT damage WEAPON 1.58（follow_up 承载命中语义）    → test_jiang_xing_damage_after_normal_attack
- 将行其疾「若命中敌军主将，则使其计穷2回合」
  = follow_up state silence + target_position COMMANDER     → test_jiang_xing_silence_only_commander
- 闭月「选择一名敌军为自身分担25%（受智力影响）伤害」
  = damage_share 挂自己（rate 0.25 受智力缩放、floor 0.25），
  分担者 = 选中的敌军（share_sharer_target TRIGGER_TARGET） → test_bi_yue_share_damage_with_chosen_enemy
- 闭月「武力最高→混乱 / 智力最高→计穷 / 否则虚弱+禁疗，1回合」
  = conditional 分支（target_is_highest_attribute）         → test_bi_yue_branches_match_target_type
- 工神「战斗前3回合，我军全体先攻，主将+30%、副将+15%」
  = PRE_BATTLE first_strike 全体 + arena_outgoing_up 分位   → test_gong_shen_first_three_rounds
- 工神「第四回合开始，我军全体造成伤害降低15%，持续2回合」
  = ROUND_START(min 4, max 4) arena_outgoing_down 0.15 d2   → test_gong_shen_down_from_round_four
- 元数据三件套 + 张角 yellow_turban + immortal 清单        → LibraryDataTests
- 负向：新键写错要报错                                    → ValidationTests
- 五将可查可战（真实库组队打一场）                        → test_new_generals_can_fight

运行：cd battle_arena && .venv/Scripts/python.exe -X utf8 -m unittest discover -s tests -p "test_new_generals_v535.py"
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle, scaling
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from battle_arena.general_progression import load_general_configs, merge_general_config
from battle_arena.runner import simulate
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

NEW_GENERALS = (
    "ma_chao",
    "hua_tuo",
    "xia_hou_yuan",
    "diao_chan",
    "huang_yue_ying",
)
NEW_SKILLS = {
    "shuo_xue_zong_heng": "槊血纵横",
    "qing_nang": "青囊",
    "jiang_xing_qi_ji": "将行其疾",
    "bi_yue": "闭月",
    "gong_shen": "工神",
}
INHERENT_BY_UID = {
    "ma_chao": "shuo_xue_zong_heng",
    "hua_tuo": "qing_nang",
    "xia_hou_yuan": "jiang_xing_qi_ji",
    "diao_chan": "bi_yue",
    "huang_yue_ying": "gong_shen",
}

# slgsim 属性表（与 generals.json 逐字核对）
EXPECTED_GENERALS = {
    "ma_chao": {
        "name": "马超", "faction": "蜀", "cost": 7, "gender": None,
        "aptitudes": {"CAVALRY": "S", "SHIELD": "B", "BOW": "B",
                      "SPEAR": "S", "SIEGE": "B"},
        "base": {"attack": 97.0, "defense": 93.0, "speed": 78.0,
                 "intelligence": 44.0, "charisma": 82.0, "politics": 26.0},
        "growth": {"attack": 2.65, "defense": 1.75, "speed": 1.17,
                   "intelligence": 0.76, "charisma": 0.6, "politics": 0.3},
        "collection": True, "dynamic": False, "troop_type": "CAVALRY",
    },
    "hua_tuo": {
        "name": "华佗", "faction": "汉", "cost": 5, "gender": None,
        "aptitudes": {"CAVALRY": "C", "SHIELD": "C", "BOW": "C",
                      "SPEAR": "C", "SIEGE": "C"},
        "base": {"attack": 12.0, "defense": 18.0, "speed": 78.0,
                 "intelligence": 83.0, "charisma": 70.0, "politics": 72.0},
        "growth": {"attack": 0.38, "defense": 1.76, "speed": 1.25,
                   "intelligence": 2.02, "charisma": 0.8, "politics": 0.7},
        "collection": False, "dynamic": False, "troop_type": "SHIELD",
    },
    "xia_hou_yuan": {
        "name": "夏侯渊", "faction": "魏", "cost": 5, "gender": None,
        "aptitudes": {"CAVALRY": "S", "SHIELD": "B", "BOW": "S",
                      "SPEAR": "B", "SIEGE": "A"},
        "base": {"attack": 91.0, "defense": 90.0, "speed": 75.0,
                 "intelligence": 68.0, "charisma": 80.0, "politics": 61.0},
        "growth": {"attack": 2.36, "defense": 1.28, "speed": 1.33,
                   "intelligence": 0.84, "charisma": 0.35, "politics": 0.21},
        "collection": True, "dynamic": False, "troop_type": "BOW",
    },
    "diao_chan": {
        "name": "貂蝉", "faction": "汉", "cost": 4, "gender": "FEMALE",
        "aptitudes": {"CAVALRY": "B", "SHIELD": "C", "BOW": "B",
                      "SPEAR": "C", "SIEGE": "C"},
        "base": {"attack": 26.0, "defense": 20.0, "speed": 77.0,
                 "intelligence": 81.0, "charisma": 94.0, "politics": 65.0},
        "growth": {"attack": 0.45, "defense": 1.89, "speed": 1.32,
                   "intelligence": 1.97, "charisma": 1.32, "politics": 0.8},
        "collection": True, "dynamic": False, "troop_type": "BOW",
    },
    "huang_yue_ying": {
        "name": "黄月英", "faction": "蜀", "cost": 4, "gender": "FEMALE",
        "aptitudes": {"CAVALRY": "C", "SHIELD": "C", "BOW": "C",
                      "SPEAR": "C", "SIEGE": "S"},
        "base": {"attack": 31.0, "defense": 58.0, "speed": 66.0,
                 "intelligence": 88.0, "charisma": 79.0, "politics": 87.0},
        "growth": {"attack": 0.46, "defense": 1.35, "speed": 1.07,
                   "intelligence": 2.01, "charisma": 0.86, "politics": 0.71},
        "collection": True, "dynamic": False, "troop_type": "SIEGE",
    },
}

# slgsim 黄月英 50 级值（curl 重抓 data-level50，校验 初始 + 成长 × 49）
HUANG_LEVEL50 = {
    "attack": 53.54, "intelligence": 186.49, "defense": 124.15,
    "speed": 118.43, "politics": 121.79, "charisma": 121.14,
}

DESCRIPTIONS = {
    "shuo_xue_zong_heng": (
        "战斗中，使自己获得34点武力及54%群攻效果，自身为主将时，"
        "自身普通攻击有34%概率（受武力影响）选择敌方统率最低武将"
    ),
    "qing_nang": (
        "战斗前4回合，使我军群体（2人）获得40统率（受智力影响）及急救效果，"
        "每次受到伤害时有50%几率回复一定兵力（治疗率96%，受智力影响）"
    ),
    "jiang_xing_qi_ji": (
        "普通攻击之后，对随机敌军单体发动一次兵刃攻击（伤害率158%）；"
        "若命中敌军主将，则使其进入计穷状态，持续2回合"
    ),
    "bi_yue": (
        "选择一名敌军为自身分担25%（受智力影响）伤害，且当目标为敌军武力最高时"
        "进入混乱状态，若为敌军智力最高时进入计穷状态，否则造成虚弱及禁疗状态，"
        "持续1回合"
    ),
    "gong_shen": (
        "战斗前3回合，使我军全体获得先攻状态，我军主将造成伤害提升30%，"
        "我军副将造成伤害提升15%；第四回合开始，我军全体造成伤害降低15%，"
        "持续2回合"
    ),
}


# ---------- 取数据 ----------


def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def _skills_doc() -> dict:
    return _load("skills.json")


def _entry(skill_id: str) -> dict:
    """读真实库里的战法条目（深拷贝）并补 id——测的就是入库后的数据。"""
    raw = _skills_doc()
    skill = json.loads(json.dumps(raw["skill_library"][skill_id]))
    skill["id"] = skill_id
    return skill


def _config_entry(skill_id: str) -> dict:
    return _load("skill_config.json")["skills"][skill_id]


# ---------- 组阵容 ----------


def _general(name: str, position: str = "COMMANDER", **extra) -> dict:
    """内联武将。武力/统率/速度/智力会被兵种适性修正（S ≈ ×1.2），
    断言数值要读实时属性。"""
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _battle(team_a: list[dict], team_b: list[dict], *, skills: dict,
            max_rounds: int = 5, seed: int = 7):
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": skills,
        "special_states": _skills_doc().get("special_states") or {},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _holder(skill_id: str, position: str = "COMMANDER", **extra) -> dict:
    extra.setdefault("speed", 300)
    return _general(
        "持有者", position=position, inherent_skill=skill_id, **extra
    )


def _neutral_entry(skill_id: str) -> dict:
    """同 id 的空被动（对照战斗用：排除战法本身以外的一切差异）。
    chance 0 的触发器永不执行，只为满足「自定义战法至少需要一个效果段」。"""
    return {
        "id": skill_id, "name": "空", "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "PRE_BATTLE_SKILL", "chance": 0,
                "actions": [
                    {
                        "type": "attribute", "attribute": "ATTACK",
                        "mode": "flat", "amount": 1,
                        "duration": 1, "removable": False,
                    }
                ],
            }
        ],
    }


# ---------- 观察 ----------


def _unit(battle, name: str):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _collect(battle, event_type) -> list:
    events: list = []
    battle.context.event_bus.subscribe(event_type, lambda e: events.append(e))
    return events


def _by_skill(events: list, skill_id: str) -> list:
    """必须在 battle.run() 之后调用（返回新列表）。"""
    return [
        e for e in events
        if (e.payload or {}).get("source_skill_id") == skill_id
    ]


def _forced_chance(battle, expected: float | None = None, *,
                   always: bool = False) -> list:
    chances: list[float] = []
    random = battle.context.random
    original = random.chance

    def forced(probability) -> bool:
        value = float(probability)
        chances.append(value)
        if always or (expected is not None and abs(value - expected) < 1e-9):
            return True
        return original(probability)

    random.chance = forced
    return chances


def _state_instances(battle, unit, state_id: str) -> list:
    return battle.context.states.find(owner_id=unit.unit_id, state_id=state_id)


# =====================================================================
# 入库数据与元数据三件套
# =====================================================================


class LibraryDataTests(unittest.TestCase):
    """五将 + 五战法的入库形状与元数据三件套（防止日后被误改）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.generals = _load("generals.json")["general_library"]
        cls.skills = _skills_doc()["skill_library"]
        cls.skill_config = _load("skill_config.json")["skills"]
        cls.general_config = _load("general_config.json")["general_configs"]
        cls.general_data = _load("general_data.json")["general_data"]

    def test_five_generals_present_with_expected_identity(self) -> None:
        for uid, expected in EXPECTED_GENERALS.items():
            general = self.generals[uid]
            self.assertEqual(general["name"], expected["name"], uid)
            self.assertEqual(general["faction"], expected["faction"], uid)
            self.assertEqual(general["command_cost"], expected["cost"], uid)
            self.assertEqual(general["star"], 5, uid)
            self.assertEqual(
                general["aptitudes"], expected["aptitudes"],
                f"{uid} 兵种适性应与 slgsim 页面一致",
            )
            if expected["gender"]:
                self.assertEqual(general.get("gender"), expected["gender"], uid)
            else:
                self.assertNotIn("gender", general, uid)
            self.assertEqual(
                general.get("collection_available"), expected["collection"], uid
            )
            self.assertEqual(
                general.get("dynamic_available"), expected["dynamic"], uid
            )
            self.assertEqual(general.get("core_general"), False, uid)
            self.assertEqual(general.get("name_duplicate_count"), 1, uid)
            self.assertEqual(general["carried_skills"], [], uid)
            self.assertEqual(general["inherent_skill"], INHERENT_BY_UID[uid], uid)

    def test_attribute_table_matches_slgsim(self) -> None:
        for uid, expected in EXPECTED_GENERALS.items():
            general = self.generals[uid]
            self.assertEqual(general["base_attributes"], expected["base"], uid)
            self.assertEqual(general["growth"], expected["growth"], uid)

    def test_huang_yue_ying_level50_cross_check(self) -> None:
        """初始 + 成长 × 49 ≈ slgsim data-level50（curl 重抓值）。"""
        general = self.generals["huang_yue_ying"]
        for key, level50 in HUANG_LEVEL50.items():
            computed = (
                general["base_attributes"][key]
                + general["growth"][key] * 49
            )
            self.assertAlmostEqual(computed, level50, places=2, msg=key)

    def test_five_skills_present_with_types(self) -> None:
        expected_types = {
            "shuo_xue_zong_heng": "PASSIVE",
            "qing_nang": "COMMAND",
            "jiang_xing_qi_ji": "ASSAULT",
            "bi_yue": "ACTIVE",
            "gong_shen": "COMMAND",
        }
        for skill_id, skill_type in expected_types.items():
            entry = self.skills[skill_id]
            self.assertEqual(entry["name"], NEW_SKILLS[skill_id], skill_id)
            self.assertEqual(entry["type"], skill_type, skill_id)

    def test_jiang_xing_assault_conventions(self) -> None:
        """突击库内惯例：发动率 60% + 进阶/典藏/动态发动率加成数组。"""
        entry = self.skills["jiang_xing_qi_ji"]
        self.assertEqual(entry["activation_chance"], 0.6)
        bonus = {
            item["source"]: item["amount"]
            for item in entry["activation_chance_bonus"]
        }
        self.assertEqual(
            bonus,
            {"ADVANCEMENT": 0.0025, "COLLECTION": 0.01, "DYNAMIC": 0.005},
        )

    def test_skill_config_descriptions_verbatim(self) -> None:
        for skill_id, description in DESCRIPTIONS.items():
            self.assertEqual(
                _config_entry(skill_id)["description"], description, skill_id
            )
            self.assertEqual(
                _config_entry(skill_id)["source"], "sanzhan_official", skill_id
            )

    def test_skill_config_tags_within_whitelist(self) -> None:
        allowed = {
            "effect": {"伤害", "控制", "增益", "减益"},
            "target": {"自身", "友军", "敌军"},
            "scope": {"单体", "群体", "全体"},
        }
        for skill_id in NEW_SKILLS:
            tags = _config_entry(skill_id)["tags"]
            self.assertEqual(
                set(tags),
                {"effect", "damage_type", "damage_state", "target", "scope",
                 "control", "buff", "debuff"},
                f"{skill_id} 标签应恰好 8 键",
            )
            for key, whitelist in allowed.items():
                self.assertTrue(
                    set(tags[key]) <= whitelist,
                    f"{skill_id}.{key}={tags[key]} 超出白名单 {whitelist}",
                )

    def test_metadata_three_piece(self) -> None:
        """② general_config.json 元数据 ③ general_data.json 对战默认。
       （① generals.json 条目由上面各用例覆盖。）"""
        for uid, expected in EXPECTED_GENERALS.items():
            config = self.general_config[uid]
            self.assertEqual(config["source"], "sanzhan_table", uid)
            self.assertEqual(config["source_title"], "三战武将表", uid)
            self.assertEqual(config["origin"], "library", uid)
            self.assertEqual(config["library_key"], uid, uid)
            self.assertEqual(
                config["inherent_skill_name"], NEW_SKILLS[INHERENT_BY_UID[uid]],
                uid,
            )
            data = self.general_data[uid]
            self.assertEqual(data["level"], 50, uid)
            self.assertEqual(data["advancement"], 0, uid)
            self.assertEqual(
                data["allocated_attributes"],
                {"attack": 0, "defense": 0, "speed": 0,
                 "intelligence": 0, "charisma": 0, "politics": 0},
                uid,
            )
            self.assertEqual(data["troop_type"], expected["troop_type"], uid)
            self.assertEqual(data["troops"], 10000, uid)
            self.assertEqual(data["position"], "COMMANDER", uid)
            self.assertEqual(data["morale"], 100, uid)

    def test_zhang_jiao_has_yellow_turban_label(self) -> None:
        self.assertIs(self.generals["zhang_jiao"].get("yellow_turban"), True)
        others = [
            uid for uid, general in self.generals.items()
            if general.get("yellow_turban")
        ]
        self.assertEqual(others, ["zhang_jiao"])

    def test_immortal_generals_in_main_library(self) -> None:
        """2026-12-26 用户裁决：张角不算仙人；仙人 = 左慈、于吉、华佗
        （华佗为本包新增）。张角只带 yellow_turban 标签。"""
        immortals = sorted(
            uid for uid, general in self.generals.items()
            if general.get("immortal")
        )
        self.assertEqual(immortals, ["hua_tuo", "yu_ji", "zuo_ci"])
        self.assertIsNone(self.generals["zhang_jiao"].get("immortal"))


# =====================================================================
# 槊血纵横（马超）
# =====================================================================


class ShuoXueZongHengTests(unittest.TestCase):
    SKILL_ID = "shuo_xue_zong_heng"

    def _enemies(self) -> list[dict]:
        return [
            _general("敌将", attack=1, speed=10, defense=500),
            _general("弱将", position="DEPUTY_1", attack=1, speed=10, defense=5),
        ]

    def test_shuo_xue_attack_buff(self) -> None:
        """「使自己获得34点武力」：与空被动对照，实时武力恰好多 34。"""
        holder = _holder(self.SKILL_ID)
        enemies = self._enemies()
        with_skill = _battle([holder], enemies,
                             skills={self.SKILL_ID: _entry(self.SKILL_ID)})
        without_skill = _battle(
            [dict(holder)], [dict(e) for e in enemies],
            skills={self.SKILL_ID: _neutral_entry(self.SKILL_ID)},
        )
        values: dict[str, float] = {}

        def probe(tag: str, battle):
            def on_round_start(event) -> None:
                if event.round_no == 1 and tag not in values:
                    values[tag] = scaling.unit_attribute_value(
                        battle.context, _unit(battle, "持有者"), "ATTACK"
                    )

            battle.context.event_bus.subscribe(
                EventType.ROUND_STARTED, on_round_start
            )

        probe("with", with_skill)
        probe("without", without_skill)
        with_skill.run()
        without_skill.run()
        self.assertAlmostEqual(values["with"], values["without"] + 34, places=6)

    def test_shuo_xue_cleave(self) -> None:
        """「54%群攻」：战前获得 cleave，rate 0.54。"""
        battle = _battle(
            [_holder(self.SKILL_ID, attack=2000)], self._enemies(),
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=2,
        )
        observed: list[float] = []

        def on_round_start(event) -> None:
            if event.round_no == 1 and not observed:
                holder = _unit(battle, "持有者")
                for item in _state_instances(battle, holder, "cleave"):
                    ratio = getattr(
                        getattr(item, "runtime_params", None), "ratio", None
                    )
                    numerator = getattr(ratio, "numerator", None)
                    denominator = getattr(ratio, "denominator", None)
                    if numerator is not None and denominator:
                        observed.append(numerator / denominator)

        battle.context.event_bus.subscribe(
            EventType.ROUND_STARTED, on_round_start
        )
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        cleave_events = [
            e for e in _by_skill(applied, self.SKILL_ID)
            if (e.payload or {}).get("state_id") == "cleave"
        ]
        self.assertTrue(cleave_events, "战前应施加群攻（cleave）")
        self.assertEqual(observed, [0.54])

    def test_shuo_xue_retarget_lowest_defense(self) -> None:
        """「自身为主将时，自身普通攻击……选择敌方统率最低武将」：
        主将携带时普攻改打敌方统率最低的副将。"""
        battle = _battle(
            [_holder(self.SKILL_ID, attack=2000)], self._enemies(),
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=2,
        )
        attacks = _collect(battle, EventType.NORMAL_ATTACK)
        battle.run()
        holder = _unit(battle, "持有者")
        weak = _unit(battle, "弱将")
        own = [
            e for e in attacks
            if e.actor_id == holder.unit_id and e.round_no <= 2
        ]
        self.assertTrue(own, "主将应有普攻")
        for event in own:
            self.assertEqual(
                event.target_id, weak.unit_id,
                "普攻应改选敌方统率最低武将（副将）",
            )

    def test_shuo_xue_chance_formula(self) -> None:
        """「34%概率（受武力影响）」= 0.34 × (实时武力 − 202.576) / 92.4，
        下限 0.34（chance_floor 保底）、上限 1.0。"""
        battle = _battle(
            [_holder(self.SKILL_ID, attack=300)], self._enemies(),
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=2,
        )
        chances = _forced_chance(battle)
        attacks: list[float] = []

        def on_round_start(event) -> None:
            if event.round_no == 1:
                attacks.append(scaling.unit_attribute_value(
                    battle.context, _unit(battle, "持有者"), "ATTACK"
                ))

        battle.context.event_bus.subscribe(
            EventType.ROUND_STARTED, on_round_start
        )
        battle.run()
        self.assertTrue(attacks)
        for attack in attacks:
            expected = min(
                1.0, max(0.34, 0.34 * (attack - 202.576) / 92.4)
            )
            self.assertTrue(
                any(abs(value - expected) < 1e-9 for value in chances),
                f"应出现 {expected:.4f} 的判定（武力 {attack:.1f}）；"
                f"实际 {sorted(set(round(v, 6) for v in chances))}",
            )

    def test_shuo_xue_retarget_commander_condition(self) -> None:
        """「自身为主将时」是改选的前提：改选触发器必须带主将条件；
        无条件段（34 武力 / 群攻）主将副将都生效。"""
        entry = _entry(self.SKILL_ID)
        redirect_triggers = [
            t for t in entry["triggers"]
            if t["event"] == "NORMAL_ATTACK_START"
        ]
        self.assertEqual(len(redirect_triggers), 1)
        self.assertEqual(
            redirect_triggers[0]["conditions"], {"owner_position": "COMMANDER"}
        )
        pre_battle = [
            t for t in entry["triggers"] if t["event"] == "PRE_BATTLE_SKILL"
        ]
        self.assertEqual(
            pre_battle[0].get("conditions", {}), {},
            "34 武力与群攻不应带主将条件",
        )


# =====================================================================
# 青囊（华佗）
# =====================================================================


class QingNangTests(unittest.TestCase):
    SKILL_ID = "qing_nang"

    def _enemies(self) -> list[dict]:
        return [_general("敌将", attack=150, speed=20)]

    def test_qing_nang_buffs_two_allies(self) -> None:
        """「我军群体（2人）」：三人队恰好 2 人获得急救（增益目标数 = 2）。"""
        team = [
            _holder(self.SKILL_ID, speed=10),
            _general("队友", position="DEPUTY_1", speed=10),
            _general("队友2", position="DEPUTY_2", speed=10),
        ]
        battle = _battle(
            team, self._enemies(),
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=2,
        )
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        buffed = {
            e.target_id for e in _by_skill(applied, self.SKILL_ID)
            if (e.payload or {}).get("state_id") == "first_aid"
        }
        team_ids = {
            u.unit_id for u in battle.context.units.values()
            if getattr(u, "team_id", None) == "A"
        }
        self.assertEqual(len(team_ids), 3)
        self.assertEqual(
            len(buffed), 2, f"我军群体（2人）应恰好覆盖 2 人，实际 {len(buffed)}"
        )
        self.assertTrue(buffed <= team_ids)

    def test_qing_nang_defense_amount(self) -> None:
        """「获得40统率（受智力影响）」：与空被动对照，
        统率增量 = max(40, 40 × (施加者智力 − 143.44) / 92.4)。"""
        holder = _holder(self.SKILL_ID, speed=300, intelligence=300)
        ally = _general("队友", position="DEPUTY_1", speed=10)
        enemies = self._enemies()
        with_skill = _battle(
            [holder, ally], enemies,
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=2,
        )
        control = _battle(
            [dict(holder), dict(ally)], [dict(e) for e in enemies],
            skills={self.SKILL_ID: _neutral_entry(self.SKILL_ID)},
            max_rounds=2,
        )
        values: dict[str, dict[str, float]] = {}

        def probe(tag: str, battle):
            def on_round_start(event) -> None:
                if event.round_no == 1 and tag not in values:
                    values[tag] = {
                        unit.name: scaling.unit_attribute_value(
                            battle.context, unit, "DEFENSE"
                        )
                        for unit in battle.context.units.values()
                        if getattr(unit, "team_id", None) == "A"
                    }

            battle.context.event_bus.subscribe(
                EventType.ROUND_STARTED, on_round_start
            )

        probe("with", with_skill)
        probe("without", control)
        with_skill.run()
        control.run()
        # 缩放读施加者实时智力（含兵种适性修正），floor 40 保底。
        holder_int = scaling.unit_attribute_value(
            with_skill.context, _unit(with_skill, "持有者"), "INTELLIGENCE"
        )
        expected_gain = max(40.0, 40.0 * (holder_int - 143.44) / 92.4)
        for name, buffed_value in values["with"].items():
            self.assertAlmostEqual(
                buffed_value - values["without"][name], expected_gain,
                places=6, msg=f"{name} 的统率增量（floor 40，智力 {holder_int}）",
            )

    def test_qing_nang_first_aid_last_four_rounds(self) -> None:
        """「战斗前4回合」= duration 4：到期以持有者行动窗口计时——
        急救/属性修饰的到期事件落在第 5 回合（持有者第 5 次行动开始）；
        受伤回复只发生在到期之前（本阵容第 1-5 回合：慢速持有者在
        第 5 回合自己行动前仍能吃到敌方攻击的回复）。"""
        battle = _battle(
            [
                _holder(self.SKILL_ID, intelligence=300, troops=100000),
                _general("队友", position="DEPUTY_1", speed=10, troops=100000),
            ],
            self._enemies(),
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=6,
        )
        _forced_chance(battle, always=True)
        recovered = _collect(battle, EventType.TROOPS_RECOVERED)
        expired = _collect(battle, EventType.STATE_EXPIRED)
        battle.run()
        # 到期事件：duration 4 → 第 5 回合（持有者行动开始阶段）
        aid_expiries = [
            e for e in expired
            if (e.payload or {}).get("state_id") == "first_aid"
        ]
        self.assertTrue(aid_expiries, "急救应正常到期")
        self.assertEqual(
            {e.round_no for e in aid_expiries}, {5},
            "战前施加 duration 4 → 急救在第 5 回合（持有者行动开始）到期",
        )
        self.assertEqual(
            {e.phase for e in aid_expiries}, {"UNIT_ACTION_START"}
        )
        buff_expiries = [
            e for e in expired
            if (e.payload or {}).get("state_id") == "runtime_attribute_bonus"
            and (e.payload or {}).get("source_skill_id") == self.SKILL_ID
        ]
        self.assertTrue(buff_expiries, "统率增益应正常到期")
        self.assertEqual(
            {e.round_no for e in buff_expiries}, {5},
            "统率增益与急救同窗口到期（第 5 回合）",
        )
        heals = _by_skill(recovered, self.SKILL_ID)
        rounds_with_heal = {e.round_no for e in heals}
        self.assertTrue(rounds_with_heal, "受伤应触发急救回复")
        self.assertLessEqual(
            max(rounds_with_heal), 5, "回复不应发生在第 5 回合到期之后"
        )
        for event in heals:
            self.assertGreater(
                int((event.payload or {}).get("actual_recovery") or 0), 0
            )


# =====================================================================
# 将行其疾（夏侯渊）
# =====================================================================


class JiangXingQiJiTests(unittest.TestCase):
    SKILL_ID = "jiang_xing_qi_ji"

    def test_jiang_xing_damage_after_normal_attack(self) -> None:
        """「普通攻击之后，对随机敌军单体兵刃158%」：突击跟随普攻，
        伤害率 1.58、兵刃类型。单敌（即敌军主将）必被命中 → 计穷。"""
        enemies = [_general("敌将", attack=1, speed=10)]
        battle = _battle(
            [_holder(self.SKILL_ID, attack=2000)], enemies,
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=2,
        )
        _forced_chance(battle, always=True)
        damage = _collect(battle, EventType.DAMAGE_DEALT)
        applied = _collect(battle, EventType.STATE_APPLIED)
        normal_attacks = _collect(battle, EventType.NORMAL_ATTACK)
        battle.run()
        holder = _unit(battle, "持有者")
        enemy = _unit(battle, "敌将")
        own_attacks = [
            e for e in normal_attacks if e.actor_id == holder.unit_id
        ]
        self.assertTrue(own_attacks, "应有普攻")
        skill_damage = _by_skill(damage, self.SKILL_ID)
        self.assertTrue(skill_damage, "突击伤害应落地")
        for event in skill_damage:
            self.assertEqual(event.target_id, enemy.unit_id)
            self.assertEqual(
                (event.payload or {}).get("damage_type"), "WEAPON"
            )
            self.assertAlmostEqual(
                (event.payload or {}).get("coefficient"), 1.58
            )
        silence = [
            e for e in _by_skill(applied, self.SKILL_ID)
            if (e.payload or {}).get("state_id") == "silence"
        ]
        self.assertTrue(silence, "命中敌军主将应计穷")
        for event in silence:
            self.assertEqual(event.target_id, enemy.unit_id)

    def test_jiang_xing_silence_only_commander(self) -> None:
        """「若命中敌军主将」：突击打中副将时绝不施加计穷。"""
        enemies = [
            _general("敌将", attack=1, speed=10),
            _general("副将", position="DEPUTY_1", attack=1, speed=10),
        ]
        battle = _battle(
            [_holder(self.SKILL_ID, attack=2000)], enemies,
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=3,
        )
        _forced_chance(battle, always=True)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        commander = _unit(battle, "敌将")
        silence = [
            e for e in _by_skill(applied, self.SKILL_ID)
            if (e.payload or {}).get("state_id") == "silence"
        ]
        for event in silence:
            self.assertEqual(
                event.target_id, commander.unit_id, "计穷只应命中敌军主将"
            )
        self.assertTrue(silence, "种子下应至少命中过一次主将，否则用例无效")


# =====================================================================
# 闭月（貂蝉）
# =====================================================================


class BiYueTests(unittest.TestCase):
    SKILL_ID = "bi_yue"

    def test_bi_yue_share_damage_with_chosen_enemy(self) -> None:
        """「选择一名敌军为自身分担25%（受智力影响）伤害」：
        分担状态挂在貂蝉自己身上，分担者 = 选中的敌军；
        敌军行动窗内貂蝉受伤 D 时，敌军按 rate 掉兵
        （rate = max(0.25, 0.25 × (貂蝉智力 − 137.5) / 92.4)）。"""
        enemy = _general("敌将", attack=200, speed=10, intelligence=10)
        battle = _battle(
            [_holder(self.SKILL_ID, speed=300, intelligence=300)],
            [enemy],
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=2,
        )
        _forced_chance(battle, always=True)
        damage = _collect(battle, EventType.DAMAGE_DEALT)
        applied = _collect(battle, EventType.STATE_APPLIED)

        windows: list[dict] = []
        current: dict = {}

        def on_action_started(event) -> None:
            actor = battle.context.units.get(event.actor_id)
            if getattr(actor, "name", "") == "敌将":
                current["troops"] = int(getattr(actor, "troops", 0))
                current["round"] = event.round_no

        def on_action_ended(event) -> None:
            actor = battle.context.units.get(event.actor_id)
            if getattr(actor, "name", "") == "敌将" and "troops" in current:
                share_loss = current["troops"] - int(
                    getattr(actor, "troops", 0)
                )
                windows.append({
                    "round": current["round"], "share_loss": share_loss,
                })
                current.clear()

        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_STARTED, on_action_started
        )
        battle.context.event_bus.subscribe(
            EventType.UNIT_ACTION_ENDED, on_action_ended
        )
        battle.run()
        holder = _unit(battle, "持有者")
        sharer = _unit(battle, "敌将")
        share_states = [
            e for e in _by_skill(applied, self.SKILL_ID)
            if (e.payload or {}).get("state_id") == "damage_share"
        ]
        self.assertTrue(share_states, "应施加伤害分担")
        self.assertEqual(
            share_states[0].target_id, holder.unit_id, "分担状态应挂在貂蝉身上"
        )
        self.assertTrue(windows, "敌军应行动过")
        holder_int = scaling.unit_attribute_value(
            battle.context, holder, "INTELLIGENCE"
        )
        rate = max(0.25, 0.25 * (holder_int - 137.5) / 92.4)
        checked = False
        for window in windows:
            hits = [
                e for e in damage
                if e.round_no == window["round"]
                and e.target_id == holder.unit_id
                and (e.payload or {}).get("source_skill_id") != self.SKILL_ID
            ]
            if not hits:
                continue
            dealt = int((hits[0].payload or {}).get("damage") or 0)
            if dealt <= 0:
                continue
            # 事件里的 damage = 分担后貂蝉实际承受的部分（dtotal × (1−rate)）；
            # 分担者掉兵 = dtotal × rate = dealt × rate / (1 − rate)。
            expected_share = round(dealt * rate / (1 - rate))
            self.assertAlmostEqual(
                window["share_loss"], expected_share, delta=2,
                msg=f"第 {window['round']} 回合：分担者应掉约 "
                    f"{expected_share} 兵（貂蝉受 {dealt}，rate {rate:.4f}）",
            )
            checked = True
        self.assertTrue(checked, "应至少验证一次分担扣兵")
        # 分担掉的兵不走伤害流程：敌将掉兵无伤害事件指向它
        #（貂蝉本方普攻除外——她的普攻目标也是敌将，这里只看敌军行动窗）。
        holder_lost = 10000 - int(getattr(holder, "troops", 0))
        sharer_lost = 10000 - int(getattr(sharer, "troops", 0))
        self.assertGreater(holder_lost, 0, "貂蝉应受到过伤害")
        self.assertGreater(sharer_lost, 0, "分担者应承担过部分伤害")

    def test_bi_yue_branches_match_target_type(self) -> None:
        """三分支：武力最高→混乱；智力最高→计穷；否则→虚弱+禁疗。"""
        enemies = [
            _general("武力最高", position="DEPUTY_1", attack=800,
                     intelligence=10, speed=10),
            _general("智力最高", position="DEPUTY_2", attack=10,
                     intelligence=800, speed=10),
            _general("平庸", attack=50, intelligence=50, speed=10),
        ]
        battle = _battle(
            [_holder(self.SKILL_ID, speed=300)], enemies,
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=6,
        )
        _forced_chance(battle, always=True)
        applied = _collect(battle, EventType.STATE_APPLIED)
        battle.run()
        allowed = {
            "武力最高": {"confusion"},
            "智力最高": {"silence"},
            "平庸": {"weakness", "healing_ban"},
        }
        seen: set[str] = set()
        for event in _by_skill(applied, self.SKILL_ID):
            state_id = (event.payload or {}).get("state_id")
            if state_id not in {
                "confusion", "silence", "weakness", "healing_ban"
            }:
                continue
            target = battle.context.units.get(event.target_id)
            name = getattr(target, "name", "")
            seen.add(name)
            self.assertIn(
                state_id, allowed.get(name, set()),
                f"{name} 只应获得 {allowed.get(name)}，实际 {state_id}",
            )
        self.assertEqual(seen, set(allowed), "三个分支都应被命中过")


# =====================================================================
# 工神（黄月英）
# =====================================================================


class GongShenTests(unittest.TestCase):
    SKILL_ID = "gong_shen"

    def _team(self) -> list[dict]:
        return [
            _holder(self.SKILL_ID, speed=10),
            _general("副将一", position="DEPUTY_1", speed=10),
            _general("副将二", position="DEPUTY_2", speed=10),
        ]

    def _enemies(self) -> list[dict]:
        # 敌方速度快但无先攻：先攻应让我方低速三人先行动。
        return [
            _general("敌将", attack=1, speed=500),
            _general("敌副", position="DEPUTY_1", attack=1, speed=500),
        ]

    def test_gong_shen_first_three_rounds(self) -> None:
        """前 3 回合（先攻 duration 3）：全体先攻（低速我方先于高速敌方行动）；
        主将造成伤害 +30%、副将 +15%。先攻在第 4 回合（持有者行动开始）
        到期——以到期事件回合锁定，不用回合内采样。"""
        battle = _battle(
            self._team(), self._enemies(),
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=4,
        )
        applied = _collect(battle, EventType.STATE_APPLIED)
        actions_started = _collect(battle, EventType.UNIT_ACTION_STARTED)
        expired = _collect(battle, EventType.STATE_EXPIRED)
        rounds_states: dict[int, set] = {}
        rates: dict[str, float] = {}

        def on_round_start(event) -> None:
            rounds_states[event.round_no] = {
                i.state_id for i in battle.context.states.find()
            }
            if event.round_no == 1 and not rates:
                commander = _unit(battle, "持有者")
                deputy = _unit(battle, "副将一")
                for unit, label in ((commander, "主将"), (deputy, "副将")):
                    for item in _state_instances(
                        battle, unit, "arena_outgoing_up"
                    ):
                        rate = getattr(
                            getattr(item, "runtime_params", None), "rate", None
                        )
                        if rate is not None:
                            rates[label] = float(rate)

        battle.context.event_bus.subscribe(
            EventType.ROUND_STARTED, on_round_start
        )
        battle.run()
        team_ids = {
            u.unit_id for u in battle.context.units.values()
            if getattr(u, "team_id", None) == "A"
        }
        round_one_order = [
            e.actor_id for e in actions_started if e.round_no == 1
        ]
        self.assertEqual(
            set(round_one_order[:3]), team_ids,
            "先攻应让我方三人先于敌方行动",
        )
        self.assertIn("first_strike", rounds_states.get(1, set()))
        # 先攻持续 3 回合：到期事件（持有者行动开始）在第 4 回合
        strike_expiries = [
            e for e in expired
            if (e.payload or {}).get("state_id") == "first_strike"
        ]
        self.assertTrue(strike_expiries, "先攻应正常到期")
        self.assertEqual(
            {e.round_no for e in strike_expiries}, {4},
            "战前施加 duration 3 → 先攻在第 4 回合（持有者行动开始）到期",
        )
        self.assertEqual(rates.get("主将"), 0.30, "主将造成伤害提升30%")
        self.assertEqual(rates.get("副将"), 0.15, "副将造成伤害提升15%")
        ups = [
            e for e in _by_skill(applied, self.SKILL_ID)
            if (e.payload or {}).get("state_id") == "arena_outgoing_up"
        ]
        self.assertEqual(
            {e.target_id for e in ups}, team_ids, "增伤应覆盖我军全体"
        )
        # 造成伤害增加（duration 3，arena 族）：到期同样在第 4 回合
        up_expiries = [
            e for e in expired
            if (e.payload or {}).get("state_id") == "arena_outgoing_up"
        ]
        self.assertTrue(up_expiries)
        self.assertEqual({e.round_no for e in up_expiries}, {4})

    def test_gong_shen_down_from_round_four(self) -> None:
        """「第四回合开始，我军全体造成伤害降低15%，持续2回合」：
        第 4 回合开始阶段施加一次（覆盖我军全体），生效第 4-5 回合，
        第 6 回合开始阶段到期移除。"""
        battle = _battle(
            self._team(), self._enemies(),
            skills={self.SKILL_ID: _entry(self.SKILL_ID)},
            max_rounds=6,
        )
        applied = _collect(battle, EventType.STATE_APPLIED)
        removed = _collect(battle, EventType.STATE_EXPIRED)
        removed += _collect(battle, EventType.STATE_REMOVED)
        battle.run()
        downs = [
            e for e in _by_skill(applied, self.SKILL_ID)
            if (e.payload or {}).get("state_id") == "arena_outgoing_down"
        ]
        self.assertTrue(downs, "第 4 回合应施加全体造成伤害降低")
        self.assertEqual(
            {e.round_no for e in downs}, {4}, "降伤只在第 4 回合施加一次"
        )
        targets = {e.target_id for e in downs}
        team_ids = {
            u.unit_id for u in battle.context.units.values()
            if getattr(u, "team_id", None) == "A"
        }
        self.assertEqual(targets, team_ids, "降伤应覆盖我军全体")
        gone_rounds = {
            e.round_no for e in removed
            if (e.payload or {}).get("state_id") == "arena_outgoing_down"
        }
        self.assertEqual(
            gone_rounds, {6}, "降伤持续 2 回合（第 4-5 回合），第 6 回合到期"
        )


# =====================================================================
# 五将可查可战（真实库组队）
# =====================================================================


class NewGeneralsBattleTests(unittest.TestCase):
    def test_hua_tuo_immortal_multiplies_attributes(self) -> None:
        """2026-12-26 用户裁决：华佗是仙人——入战后全属性 = 同配置
        非仙人单位 ×1.3（仙人在战前适性调整之后生效）；解析出的武将
        配置带 immortal 标记。"""
        from battle_arena.builder import IMMORTAL_ATTRIBUTE_MULTIPLIER

        generals_doc = _load("generals.json")
        skills_doc = _skills_doc()
        configs = load_general_configs(DATA)
        merged = {
            uid: merge_general_config(general, configs.get(uid))
            for uid, general in generals_doc["general_library"].items()
        }

        def build(with_immortal: bool):
            hua_tuo = json.loads(json.dumps(merged["hua_tuo"]))
            if not with_immortal:
                hua_tuo.pop("immortal", None)
            raw = {
                "battle_id": "v535-hua-tuo-immortal",
                "max_rounds": 1,
                "max_command_cost": 30,
                "general_library": {**merged, "hua_tuo": hua_tuo},
                "skill_library": skills_doc["skill_library"],
                "bonds": [],
                "teams": [
                    {"team_id": "A", "generals": ["hua_tuo"]},
                    {"team_id": "B", "generals": ["zhou_yu"]},
                ],
            }
            config = parse_config(raw)
            return config, build_battle(config, seed=5)

        immortal_config, immortal_battle = build(True)
        _, plain_battle = build(False)
        # 解析层 immortal 标记（详情页「仙人」标签与 ×1.3 的共同来源）
        self.assertTrue(immortal_config.teams[0].generals[0].immortal)
        values: dict[str, dict[str, float]] = {}

        def probe(tag: str, battle):
            def on_round_start(event) -> None:
                if event.round_no == 1 and tag not in values:
                    unit = next(
                        u for u in battle.context.units.values()
                        if u.team_id == "A"
                    )
                    values[tag] = {
                        attr: scaling.unit_attribute_value(
                            battle.context, unit, attr
                        )
                        for attr in ("ATTACK", "DEFENSE", "SPEED",
                                     "INTELLIGENCE", "CHARISMA", "POLITICS")
                    }

            battle.context.event_bus.subscribe(
                EventType.ROUND_STARTED, on_round_start
            )

        probe("immortal", immortal_battle)
        probe("plain", plain_battle)
        immortal_battle.run()
        plain_battle.run()
        # 防御上叠加了青囊「40 统率（受智力影响）」：仙人在适性之后、
        # 战法增益之前生效，所以期望 = (非仙人面板 − 其增益 + 仙人增益) × 1.3
        # 仅对 DEFENSE 需要此换算，其余五维没有增益、直接 ×1.3。
        def buff_amount(values_by_attr) -> float:
            live_int = values_by_attr["INTELLIGENCE"]
            return max(40.0, 40.0 * (live_int - 143.44) / 92.4)

        for attr, immortal_value in values["immortal"].items():
            plain_value = values["plain"][attr]
            if attr == "DEFENSE":
                # 仙人 ×1.3 先于战法增益：期望 = (非仙人 − 增益) × 1.3 + 增益
                expected = (
                    (plain_value - buff_amount(values["plain"]))
                    * IMMORTAL_ATTRIBUTE_MULTIPLIER
                    + buff_amount(values["immortal"])
                )
            else:
                expected = plain_value * IMMORTAL_ATTRIBUTE_MULTIPLIER
            self.assertAlmostEqual(
                immortal_value, expected,
                places=6, msg=f"{attr} 应为非仙人的 1.3 倍（增益另行叠加）",
            )

    def test_new_generals_can_fight(self) -> None:
        generals_doc = _load("generals.json")
        skills_doc = _skills_doc()
        configs = load_general_configs(DATA)
        merged = {
            uid: merge_general_config(general, configs.get(uid))
            for uid, general in generals_doc["general_library"].items()
        }
        raw = {
            "battle_id": "v535-new-generals",
            "max_rounds": 3,
            "max_command_cost": 30,
            "general_library": merged,
            "skill_library": skills_doc["skill_library"],
            "bonds": [],
            "teams": [
                {
                    "team_id": "A",
                    "generals": [
                        "ma_chao",
                        {"base": "hua_tuo", "position": "DEPUTY_1"},
                        {"base": "diao_chan", "position": "DEPUTY_2"},
                    ],
                },
                {
                    "team_id": "B",
                    "generals": [
                        "xia_hou_yuan",
                        {"base": "huang_yue_ying", "position": "DEPUTY_1"},
                        {"base": "zhou_yu", "position": "DEPUTY_2"},
                    ],
                },
            ],
        }
        config = parse_config(raw)
        self.assertEqual([len(t.generals) for t in config.teams], [3, 3])
        outcome = simulate(raw, seed=3)
        self.assertIn(outcome.winner_team_id, {"A", "B", None})


# =====================================================================
# 负向（新键的解析校验）
# =====================================================================


class ValidationTests(unittest.TestCase):
    def test_share_sharer_target_only_on_damage_share(self) -> None:
        entry = _entry("bi_yue")
        entry["actions"][0]["state_id"] = "weakness"  # 不是 damage_share
        with self.assertRaises(ConfigError):
            parse_skill_spec(
                "bi_yue", "$.skill_library.bi_yue", {"bi_yue": entry}
            )

    def test_state_target_position_rejects_bad_value(self) -> None:
        entry = _entry("jiang_xing_qi_ji")
        entry["damage"][0]["follow_up"][0]["target_position"] = "MIDDLE"
        with self.assertRaises(ConfigError):
            parse_skill_spec(
                "jiang_xing_qi_ji", "$.skill_library.jiang_xing_qi_ji",
                {"jiang_xing_qi_ji": entry},
            )

    def test_redirect_normal_attack_rejects_unknown_target(self) -> None:
        entry = _entry("shuo_xue_zong_heng")
        entry["triggers"][1]["actions"][0]["target"] = "NOT_A_TARGET"
        with self.assertRaises(ConfigError):
            parse_skill_spec(
                "shuo_xue_zong_heng", "$.skill_library.shuo_xue_zong_heng",
                {"shuo_xue_zong_heng": entry},
            )

    def test_branch_rejects_bad_highest_attribute(self) -> None:
        entry = _entry("bi_yue")
        entry["actions"][1]["branches"][0]["conditions"][
            "target_is_highest_attribute"
        ] = "LUCK"
        with self.assertRaises(ConfigError):
            parse_skill_spec(
                "bi_yue", "$.skill_library.bi_yue", {"bi_yue": entry}
            )


if __name__ == "__main__":
    unittest.main()

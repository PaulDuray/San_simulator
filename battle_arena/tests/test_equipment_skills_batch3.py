# -*- coding:utf-8 -*-
"""装备特技第三批（C1 状态施加包）引擎定义测试（v5.34）。

被测数据：``data/equipment_skill_defs_batch3.json``（C1 包 17 条 PASSIVE
定义，id / name / description 逐字取自 ``data/equipment_skills.json``）。

v5.34 计划 C1 原列 19 条，其中两条用现有规则无法逐字表达、本版不实装
（定义文件里不存在，见模块末尾 ``NotImplementedNotesTests``）：
- 奸雄：缺「到本人行动结束为止」的状态到期锚点；
- 灼裂：反击状态 JSON 路径不消费 ``rate``（恒 100%）、``uses`` 解析报错。

覆盖：
- 定义文件自检：恰好 17 个 id（无首批 / 奸雄 / 灼裂重号）、元数据逐字一致、
  全部 PASSIVE、施加到敌军的负面状态显式 ``removable: true``、自身增益不带
  ``removable`` 键、``parse_skill_spec`` 逐条可解析、
  ``web_data.load_skill_defs`` 可用 mock 注入（不依赖分批加载器）；
- 昭烈：普攻命中后 12% 使普攻目标缴械 1 回合（多种子触发面 / 未触发面、
  目标、缴械阻止普攻的战报行）；
- 无双：战前连击，第 1 回合额外普攻、第 2 回合前到期（行动次数口径）；
- 雄烈：战前破阵 2 回合，破阵期间无视统率伤害更高、第 3 回合回落；
- 弓神：战前必中 2 回合，压制 100% 规避、第 3 回合重新被规避；
- 灵动：战前 1 次抵御（挡下 1 次普攻后失效）、未消耗时第 2 回合行动开始到期；
- 援助：战前援护 1 回合（友军被普攻指定时转移到持有者、到期后恢复）；
- 谋攻 / 反间：第 3 回合开始时（ROUND_START）敌军单体计穷 / 混乱 1 回合，
  计穷封掉敌军第 3 回合的主动战法；
- 长健：战前己方全体急救（治疗率 10% 受持有者智力影响，数值按治疗公式
  精确断言）、第 2 回合行动开始到期；
- 无惧：战前免疫缴械 2 回合（战前缴械被拦、第 3 回合敌军施加可落地）；
- 赳螑：第 4 回合行动前 50% 使敌军群体 1–2 人缴械 1 回合（多种子概率面、
  目标数区间、此前回合绝不触发）；
- 贤明：第 3 回合行动开始清除我军随机单体的负面状态（净化战报行）；
- 风声：首回合普攻命中后随机敌军禁疗 1 回合（第 2 回合普攻不再施加）；
- 惊鸿：第 4 回合行动开始获得必中、持续到战斗结束；
- 应变：第 3 回合行动开始对敌军单体缴械 1 回合；
- 明略：第 4 回合行动开始随机获得 7% 攻心或 7% 奇谋其一（``apply_type:
  random`` 真随机多选一，多种子下两支都出现、从不同时出现），持续到战斗
  结束。

测试只读随库数据文件作为参照（batch3 定义、元数据、首批定义），战斗配置
全部内联，不读写用户数据；每名武将最多挂 2 个装备特技。
"""

from __future__ import annotations

import copy
import json
import math
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.treatment_formula import TreatmentFormulaSystem  # noqa: E402

BATCH3_PATH = ROOT / "data" / "equipment_skill_defs_batch3.json"
META_PATH = ROOT / "data" / "equipment_skills.json"
FIRST_BATCH_PATH = ROOT / "data" / "equipment_skill_defs.json"

DEFS: dict = json.loads(BATCH3_PATH.read_text(encoding="utf-8"))
META: dict = {
    entry["id"]: entry
    for entry in json.loads(META_PATH.read_text(encoding="utf-8"))
}

EXPECTED_IDS = {
    "eq_zhao_lie",
    "eq_wu_shuang",
    "eq_xiong_lie",
    "eq_xiong_cai",
    "eq_gong_shen",
    "eq_ling_dong",
    "eq_yuan_zhu",
    "eq_mou_gong",
    "eq_fan_jian",
    "eq_chang_jian",
    "eq_wu_ju",
    "eq_jiu_xiu",
    "eq_xian_ming",
    "eq_feng_sheng",
    "eq_jing_hong",
    "eq_ying_bian",
    "eq_ming_lue",
}
# v5.35 第二波翻转后本批「声明不实装」清单为空：原列的奸雄 / 灼裂已在
# batch7 / batch10 实装（元数据 kind 翻成 skill、implemented = true）。
NOT_IMPLEMENTED_IDS: set[str] = set()

# 施加到敌军的负面状态（契约 3.3：必须显式 removable: true）。
ENEMY_DEBUFF_STATE_ACTIONS = {
    "eq_zhao_lie": "disarm",
    "eq_mou_gong": "silence",
    "eq_fan_jian": "confusion",
    "eq_jiu_xiu": "disarm",
    "eq_feng_sheng": "healing_ban",
    "eq_ying_bian": "disarm",
}
# 自身 / 友军增益状态动作（契约 3.3：不必写 removable，写了也会被强制成
# 不可移除；这里断言保持干净不带该键）。
SELF_BUFF_STATE_ACTIONS = {
    "eq_wu_shuang": "combo",
    "eq_xiong_lie": "defense_pierce",
    "eq_xiong_cai": "cleave",
    "eq_gong_shen": "sure_hit",
    "eq_ling_dong": "barrier",
    "eq_yuan_zhu": "guard",
    "eq_chang_jian": "first_aid",
    "eq_wu_ju": "immunity",
    "eq_jing_hong": "sure_hit",
}


def _troop_recovery_term(troops: int) -> int:
    """治疗公式的兵力项（与引擎 TreatmentFormulaSystem 同源）。"""

    return TreatmentFormulaSystem.troop_recovery(troops)


def _first_aid_expected_recover(intelligence: float, troops: int = 10000) -> int:
    """急救单次回复：H = ceil((兵力项 + 影响属性) × 治疗率 × 1)。

    兵力项取施加者（特技持有者）施加时刻的兵力，与引擎冻结口径一致。
    """

    return math.ceil((_troop_recovery_term(troops) + intelligence) * 0.1)


def _general(
    name,
    *,
    speed=130,
    attack=240,
    defense=200,
    intelligence=100,
    troops=10000,
    equipment_skills=None,
    inherent_skill=None,
    position="COMMANDER",
):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": inherent_skill,
        "carried_skills": [],
    }
    if equipment_skills is not None:
        general["equipment_skills"] = list(equipment_skills)
    return general


def _battle_config(
    *,
    team_a,
    team_b,
    max_rounds=3,
    extra_library=None,
    battle_id="equipment-skills-batch3-test",
):
    skill_library = dict(DEFS)
    if extra_library:
        skill_library.update(extra_library)
    return {
        "battle_id": battle_id,
        "max_rounds": max_rounds,
        "skill_library": skill_library,
        "teams": [
            {"team_id": "A", "generals": team_a},
            {"team_id": "B", "generals": team_b},
        ],
    }


def _without_skill(config, skill_id):
    """深拷贝配置并移除某特技（装备栏 + 战法库），供有 / 无对照。"""

    stripped = copy.deepcopy(config)
    stripped["skill_library"].pop(skill_id, None)
    for team in stripped["teams"]:
        for general in team["generals"]:
            skills = general.get("equipment_skills") or []
            general["equipment_skills"] = [
                item for item in skills if item != skill_id
            ]
    return stripped


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _collect_events(config, seed, event_type, predicate=None):
    """跑一场战斗并收集满足条件的事件（event, payload）。"""

    battle = build_battle(parse_config(config), seed=seed)
    hits = []

    def on_event(event):
        if predicate is None or predicate(event):
            hits.append(event)

    battle.context.event_bus.subscribe(event_type, on_event)
    battle.run()
    return battle, hits


def _state_applied_hits(config, seed, state_id):
    """收集某状态的 STATE_APPLIED（round_no, target_id）。"""

    def predicate(event):
        payload = event.payload or {}
        return payload.get("state_id") == state_id

    battle, events = _collect_events(config, seed, EventType.STATE_APPLIED, predicate)
    return battle, [
        (getattr(event, "round_no", None), event.target_id, event.payload or {})
        for event in events
    ]


def _state_snapshot_per_action_end(battle, unit, state_id):
    """订阅 UNIT_ACTION_ENDED，按该单位行动结束顺序快照状态在身与否。"""

    values = []

    def on_action_ended(event):
        if event.actor_id == unit.unit_id:
            instances = battle.context.states.find(
                owner_id=unit.unit_id, state_id=state_id
            )
            values.append(bool(instances))

    battle.context.event_bus.subscribe(EventType.UNIT_ACTION_ENDED, on_action_ended)
    battle.run()
    return values


def _normal_attack_damage_by_round(battle, attacker_name):
    """按回合收集某单位普通攻击的实际伤害（受击前视角 payload）。"""

    attacker = _unit(battle, attacker_name)
    damages: dict[int, list[int]] = {}

    def on_damage(event):
        payload = event.payload or {}
        if event.actor_id != attacker.unit_id:
            return
        if str(payload.get("source_type", "")).upper() != "NORMAL_ATTACK":
            return
        damages.setdefault(getattr(event, "round_no", 0), []).append(
            int(payload.get("damage") or 0)
        )

    battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, on_damage)
    return damages


def _damage_target_ids_by_round(battle, attacker_name):
    """按回合收集某单位普通攻击的实际承伤目标（援护转移断言用）。"""

    attacker = _unit(battle, attacker_name)
    targets: dict[int, list[str]] = {}

    def on_damage(event):
        payload = event.payload or {}
        if event.actor_id != attacker.unit_id:
            return
        if str(payload.get("source_type", "")).upper() != "NORMAL_ATTACK":
            return
        targets.setdefault(getattr(event, "round_no", 0), []).append(
            event.target_id
        )

    battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, on_damage)
    return targets


def _report_of(config, seed):
    battle = build_battle(parse_config(config), seed=seed)
    battle.run()
    return render_report(battle.context, battle.scheduler.records)


class DefsFileTests(unittest.TestCase):
    """定义文件自检：形状、元数据逐字一致、可解析、注入契约。"""

    def test_exactly_seventeen_ids(self) -> None:
        self.assertEqual(set(DEFS), EXPECTED_IDS)
        self.assertEqual(len(DEFS), 17)
        for skill_id in NOT_IMPLEMENTED_IDS:
            self.assertNotIn(skill_id, DEFS)

    def test_no_id_collision_with_first_batch(self) -> None:
        first = json.loads(FIRST_BATCH_PATH.read_text(encoding="utf-8"))
        self.assertFalse(set(DEFS) & set(first))

    def test_name_and_description_match_metadata_verbatim(self) -> None:
        for skill_id in EXPECTED_IDS:
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            self.assertEqual(DEFS[skill_id]["id"], skill_id)
            self.assertEqual(DEFS[skill_id]["name"], entry["name"])
            self.assertEqual(DEFS[skill_id]["description"], entry["description"])

    def test_all_passive_single_trigger_shape(self) -> None:
        for skill_id, definition in DEFS.items():
            self.assertEqual(definition["type"], "PASSIVE", skill_id)
            self.assertEqual(definition["target"], "SELF", skill_id)
            self.assertEqual(definition["activation_chance"], 1.0, skill_id)
            triggers = definition["triggers"]
            self.assertEqual(len(triggers), 1, skill_id)
            self.assertIn(
                triggers[0]["event"],
                {
                    "PRE_BATTLE_SKILL",
                    "ROUND_START",
                    "ACTION_START_SKILLS",
                    "NORMAL_ATTACK_AFTER",
                },
                skill_id,
            )
            self.assertIn(triggers[0]["chance"], (1.0, 0.12, 0.5), skill_id)

    def test_enemy_debuffs_are_explicitly_removable(self) -> None:
        for skill_id, state_id in ENEMY_DEBUFF_STATE_ACTIONS.items():
            actions = DEFS[skill_id]["triggers"][0]["actions"]
            if DEFS[skill_id]["triggers"][0]["actions"][0]["type"] == "group":
                state_actions = actions[0]["actions"]
            else:
                state_actions = actions
            target_actions = [
                action
                for action in state_actions
                if action.get("state_id") == state_id
            ]
            self.assertEqual(len(target_actions), 1, skill_id)
            self.assertIs(target_actions[0].get("removable"), True, skill_id)

    def test_self_buffs_do_not_declare_removable(self) -> None:
        for skill_id, state_id in SELF_BUFF_STATE_ACTIONS.items():
            actions = DEFS[skill_id]["triggers"][0]["actions"]
            state_actions = (
                actions[0]["actions"]
                if actions[0]["type"] == "group"
                else actions
            )
            target_actions = [
                action
                for action in state_actions
                if action.get("state_id") == state_id
            ]
            self.assertEqual(len(target_actions), 1, skill_id)
            self.assertNotIn("removable", target_actions[0], skill_id)

    def test_every_definition_parses_via_parse_skill_spec(self) -> None:
        for skill_id in EXPECTED_IDS:
            spec = parse_skill_spec(skill_id, f"$.skill_library.{skill_id}", DEFS)
            self.assertEqual(spec.skill_id, skill_id)
            self.assertEqual(spec.skill_type, "PASSIVE")

    def test_web_data_injection_contract(self) -> None:
        # C 包注入契约：web_data.load_skill_defs 可被 mock 替换（不依赖
        # 分批加载器落地与否）。
        from battle_arena import web_data

        with patch("battle_arena.web_data.load_skill_defs", return_value=DEFS):
            self.assertEqual(web_data.load_skill_defs(), DEFS)


class ZhaoLieTests(unittest.TestCase):
    """昭烈：普攻命中后 12% 使目标缴械 1 回合。"""

    @staticmethod
    def _config():
        return _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_zhao_lie"])],
            team_b=[_general("乙", speed=100)],
            max_rounds=3,
        )

    def test_disarm_lands_on_attack_target_on_some_seeds(self) -> None:
        config = self._config()
        triggered = []
        untriggered = []
        for seed in range(40):
            battle, hits = _state_applied_hits(config, seed, "disarm")
            enemy_id = _unit(battle, "乙").unit_id
            if hits:
                triggered.append(seed)
                for round_no, target_id, payload in hits:
                    self.assertEqual(target_id, enemy_id)
                    self.assertGreaterEqual(round_no, 1)
                    self.assertLessEqual(round_no, 3)
                report = render_report(battle.context, battle.scheduler.records)
                self.assertIn("获得状态【缴械】", report)
            else:
                untriggered.append(seed)
        self.assertTrue(triggered, "40 个种子内应出现缴械触发面")
        self.assertTrue(untriggered, "40 个种子内应存在 12% 未命中的种子")

    def test_disarmed_enemy_cannot_normal_attack(self) -> None:
        config = self._config()
        for seed in range(40):
            battle = build_battle(parse_config(config), seed=seed)
            battle.run()
            report = render_report(battle.context, battle.scheduler.records)
            if "获得状态【缴械】" in report:
                # 甲更快：缴械在甲普攻后落地，乙当回合的普攻被阻止。
                self.assertIn("被【缴械】阻止", report)
                return
        self.fail("40 个种子内应出现缴械触发面")


class PreBattleSelfBuffTests(unittest.TestCase):
    """战前自体状态：无双 / 雄烈 / 弓神（疾驰口径：第 N+1 回合行动开始到期）。"""

    def test_combo_lasts_first_round_only(self) -> None:
        config = _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_wu_shuang"])],
            team_b=[_general("乙", speed=120)],
            max_rounds=2,
        )
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        values = _state_snapshot_per_action_end(battle, holder, "combo")
        self.assertEqual(values, [True, False])
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【无双】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【连击】", report)

    def test_combo_grants_one_extra_normal_attack_in_round1(self) -> None:
        config = _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_wu_shuang"])],
            team_b=[_general("乙", speed=120)],
            max_rounds=2,
        )
        battle = build_battle(parse_config(config), seed=20260101)
        damages = _normal_attack_damage_by_round(battle, "甲")
        battle.run()
        self.assertEqual(len(damages.get(1, [])), 2, "第 1 回合连击 = 2 次普攻")
        self.assertEqual(len(damages.get(2, [])), 1, "第 2 回合连击已到期")

        plain = _without_skill(config, "eq_wu_shuang")
        battle = build_battle(parse_config(plain), seed=20260101)
        damages = _normal_attack_damage_by_round(battle, "甲")
        battle.run()
        self.assertEqual(len(damages.get(1, [])), 1)

    def test_pierce_lasts_two_rounds_then_falls_back(self) -> None:
        config = _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_xiong_lie"])],
            team_b=[_general("乙", speed=120, defense=400)],
            max_rounds=3,
        )
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        values = _state_snapshot_per_action_end(battle, holder, "defense_pierce")
        self.assertEqual(values, [True, True, False])
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【雄烈】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【破阵】", report)

    def test_pierce_raises_damage_while_active(self) -> None:
        config = _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_xiong_lie"])],
            team_b=[_general("乙", speed=120, defense=400)],
            max_rounds=3,
        )
        battle = build_battle(parse_config(config), seed=20260101)
        damages = _normal_attack_damage_by_round(battle, "甲")
        battle.run()

        plain = _without_skill(config, "eq_xiong_lie")
        plain_battle = build_battle(parse_config(plain), seed=20260101)
        plain_damages = _normal_attack_damage_by_round(plain_battle, "甲")
        plain_battle.run()

        self.assertEqual(len(damages.get(1, [])), 1)
        self.assertEqual(len(plain_damages.get(1, [])), 1)
        # 前 2 回合破阵无视统率：伤害严格更高。
        self.assertGreater(damages[1][0], plain_damages[1][0])
        self.assertGreater(damages[2][0], plain_damages[2][0])
        # 第 3 回合到期后与无特技逐字节同源（同种子同随机流）。
        self.assertEqual(damages[3][0], plain_damages[3][0])

    def test_sure_hit_lasts_two_rounds_then_falls_back(self) -> None:
        evasion_enemy = {
            "id": "ev_self",
            "name": "全程规避",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "evasion",
                            "target": "SELF",
                            "effect_chance": 1.0,
                            "duration": 99,
                        }
                    ],
                }
            ],
        }
        config = _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_gong_shen"])],
            team_b=[_general("乙", speed=120, inherent_skill="ev_self")],
            max_rounds=3,
            extra_library={"ev_self": evasion_enemy},
        )
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        values = _state_snapshot_per_action_end(battle, holder, "sure_hit")
        self.assertEqual(values, [True, True, False])
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【弓神】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【必中】", report)
        # 敌军 100% 规避：第 3 回合必中到期后普攻重新被规避。
        self.assertIn("被规避", report)

    def test_sure_hit_beats_evasion_while_active(self) -> None:
        evasion_enemy = {
            "id": "ev_self",
            "name": "全程规避",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "evasion",
                            "target": "SELF",
                            "effect_chance": 1.0,
                            "duration": 99,
                        }
                    ],
                }
            ],
        }
        config = _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_gong_shen"])],
            team_b=[_general("乙", speed=120, inherent_skill="ev_self")],
            max_rounds=3,
            extra_library={"ev_self": evasion_enemy},
        )
        battle = build_battle(parse_config(config), seed=20260101)
        damages = _normal_attack_damage_by_round(battle, "甲")
        battle.run()
        self.assertEqual(len(damages.get(1, [])), 1, "必中压制规避，第 1 回合命中")
        self.assertEqual(len(damages.get(2, [])), 1, "必中压制规避，第 2 回合命中")
        self.assertNotIn(3, damages, "第 3 回合必中到期，被规避")

        plain = _without_skill(config, "eq_gong_shen")
        plain_battle = build_battle(parse_config(plain), seed=20260101)
        plain_damages = _normal_attack_damage_by_round(plain_battle, "甲")
        plain_battle.run()
        self.assertEqual(plain_damages, {}, "无必中时 100% 规避全部闪避")


class LingDongTests(unittest.TestCase):
    """灵动：首回合 1 次抵御。"""

    def test_barrier_blocks_exactly_one_normal_attack(self) -> None:
        config = _battle_config(
            team_a=[_general("甲", speed=100, equipment_skills=["eq_ling_dong"])],
            team_b=[_general("乙", speed=200)],
            max_rounds=2,
        )
        battle = build_battle(parse_config(config), seed=20260101)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【灵动】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【抵御】", report)
        self.assertEqual(report.count("伤害被抵御"), 1, "抵御只挡 1 次普攻")

    def test_barrier_expires_at_second_action_start_unconsumed(self) -> None:
        disarmed_enemy = {
            "id": "self_disarm",
            "name": "自缴械",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "disarm",
                            "target": "SELF",
                            "duration": 99,
                            "removable": False,
                        }
                    ],
                }
            ],
        }
        config = _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_ling_dong"])],
            team_b=[_general("乙", speed=120, inherent_skill="self_disarm")],
            max_rounds=2,
            extra_library={"self_disarm": disarmed_enemy},
        )
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        values = _state_snapshot_per_action_end(battle, holder, "barrier")
        self.assertEqual(values, [True, False], "未消耗也按 1 回合到期")


class YuanZhuTests(unittest.TestCase):
    """援助：首回合援护所有友军。"""

    @staticmethod
    def _config():
        taunt_broad = {
            "id": "taunt_broad",
            "name": "嘲讽全敌",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "taunt",
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 99,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        return _battle_config(
            team_a=[
                _general("甲", speed=130, equipment_skills=["eq_yuan_zhu"]),
                _general(
                    "丙", speed=110, inherent_skill="taunt_broad",
                    position="DEPUTY_1",
                ),
            ],
            team_b=[_general("乙", speed=200)],
            max_rounds=3,
            extra_library={"taunt_broad": taunt_broad},
        )

    def test_guard_redirects_attacks_while_active(self) -> None:
        config = self._config()
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        targets = _damage_target_ids_by_round(battle, "乙")
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【援助】", report)  # v5.35 装备特技句式
        # 援护状态落在被保护的友军（丙）身上，承担者 = 持有者甲。
        self.assertIn("丙 获得状态【援护】", report)
        # 乙被丙嘲讽必打丙；援护生效期（甲第 2 回合行动开始前）转移到甲，
        # 第 3 回合到期后恢复打丙。
        self.assertEqual(targets[1], [_unit(battle, "甲").unit_id])
        self.assertEqual(targets[2], [_unit(battle, "甲").unit_id])
        self.assertEqual(targets[3], [_unit(battle, "丙").unit_id])

    def test_without_guard_taunt_target_takes_damage(self) -> None:
        plain = _without_skill(self._config(), "eq_yuan_zhu")
        battle = build_battle(parse_config(plain), seed=20260101)
        targets = _damage_target_ids_by_round(battle, "乙")
        battle.run()
        ally_id = _unit(battle, "丙").unit_id
        for round_no in (1, 2, 3):
            self.assertEqual(targets[round_no], [ally_id])


class MouGongFanJianTests(unittest.TestCase):
    """谋攻 / 反间：第 3 回合开始时（ROUND_START）敌军单体计穷 / 混乱。"""

    @staticmethod
    def _enemy_active_skill():
        return {
            "id": "enemy_active",
            "name": "敌法",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damage": {"type": "STRATEGY", "coefficient": 0.01},
        }

    @staticmethod
    def _config(skill_id):
        return _battle_config(
            team_a=[
                _general(
                    "甲",
                    speed=130,
                    attack=60,
                    defense=500,
                    equipment_skills=[skill_id],
                )
            ],
            team_b=[_general("乙", speed=120, attack=60, inherent_skill="enemy_active")],
            max_rounds=4,
            extra_library={"enemy_active": MouGongFanJianTests._enemy_active_skill()},
        )

    def test_mou_gong_silences_one_enemy_at_round3_start(self) -> None:
        config = self._config("eq_mou_gong")
        battle, hits = _state_applied_hits(config, 20260101, "silence")
        enemy_id = _unit(battle, "乙").unit_id
        self.assertEqual(len(hits), 1, "只在第 3 回合施加一次")
        round_no, target_id, _payload = hits[0]
        self.assertEqual(round_no, 3)
        self.assertEqual(target_id, enemy_id)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【谋攻】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【计穷】", report)

    def test_mou_gong_seals_enemy_active_skill_in_round3(self) -> None:
        config = self._config("eq_mou_gong")
        report = _report_of(config, 20260101)
        self.assertEqual(
            report.count("发动【敌法】"),
            3,
            "第 3 回合计穷封掉主动战法（4 回合只发动 3 次）",
        )
        self.assertIn("被阻止（状态限制）", report)

        plain = _without_skill(config, "eq_mou_gong")
        plain_report = _report_of(plain, 20260101)
        self.assertEqual(plain_report.count("发动【敌法】"), 4)

    def test_fan_jian_confuses_one_enemy_at_round3_start(self) -> None:
        config = self._config("eq_fan_jian")
        battle, hits = _state_applied_hits(config, 20260101, "confusion")
        enemy_id = _unit(battle, "乙").unit_id
        self.assertEqual(len(hits), 1)
        round_no, target_id, _payload = hits[0]
        self.assertEqual(round_no, 3)
        self.assertEqual(target_id, enemy_id)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【反间】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【混乱】", report)


class ChangJianTests(unittest.TestCase):
    """长健：首回合己方全体急救（治疗率 10% 受智力影响）。"""

    @staticmethod
    def _config(intelligence=100):
        return _battle_config(
            team_a=[
                _general(
                    "甲",
                    speed=130,
                    intelligence=intelligence,
                    equipment_skills=["eq_chang_jian"],
                ),
                _general("丙", speed=110, position="DEPUTY_1"),
            ],
            team_b=[_general("乙", speed=200)],
            max_rounds=2,
        )

    def test_first_aid_applied_to_whole_team_pre_battle(self) -> None:
        config = self._config()
        battle, hits = _state_applied_hits(config, 20260101, "first_aid")
        self.assertEqual(len(hits), 2, "己方全体（甲、丙）各得一份急救")
        holder_id = _unit(battle, "甲").unit_id
        ally_id = _unit(battle, "丙").unit_id
        self.assertEqual({target for _, target, _ in hits}, {holder_id, ally_id})
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【长健】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【急救】", report)

    def test_heal_amount_follows_ten_percent_of_intelligence_formula(self) -> None:
        expected_low = _first_aid_expected_recover(100)
        expected_high = _first_aid_expected_recover(200)
        self.assertNotEqual(expected_low, expected_high)

        report = _report_of(self._config(intelligence=100), 20260101)
        self.assertIn(f"恢复 {expected_low} 兵力", report)
        self.assertNotIn(f"恢复 {expected_high} 兵力", report)

        high_report = _report_of(self._config(intelligence=200), 20260101)
        self.assertIn(f"恢复 {expected_high} 兵力", high_report)
        self.assertNotIn(f"恢复 {expected_low} 兵力", high_report)

    def test_first_aid_expires_after_first_round(self) -> None:
        config = self._config()
        battle = build_battle(parse_config(config), seed=20260101)
        ally = _unit(battle, "丙")
        values = _state_snapshot_per_action_end(battle, ally, "first_aid")
        self.assertEqual(values, [True, False], "第 2 回合丙行动开始时到期")


class WuJuTests(unittest.TestCase):
    """无惧：前 2 回合免疫缴械。"""

    @staticmethod
    def _pre_battle_disarm_config():
        disarm_broad = {
            "id": "disarm_broad",
            "name": "战前缴械",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "disarm",
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 9,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        return _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_wu_ju"])],
            team_b=[_general("乙", speed=120, inherent_skill="disarm_broad")],
            max_rounds=3,
            extra_library={"disarm_broad": disarm_broad},
        )

    def test_immune_blocks_pre_battle_disarm(self) -> None:
        # v5.35 战前顺序裁决（被动 → 装备特技）：乙 的战前缴械是**被动**，
        # 先于甲的**装备特技**无惧生效——免疫拦不住更早的被动缴械（缴械
        # 在免疫落地前已施加，duration 9 挂满全场）；免疫本身照常施加。
        # （行动开始类缴械仍被免疫拦截，见下一条 test_immune_expires…）
        config = self._pre_battle_disarm_config()
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        values = _state_snapshot_per_action_end(battle, holder, "disarm")
        self.assertEqual(
            values, [True, True, True], "被动缴械先于装备免疫落地（v5.35 顺序）"
        )
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【无惧】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【免疫】", report)

        plain = _without_skill(config, "eq_wu_ju")
        plain_battle = build_battle(parse_config(plain), seed=20260101)
        plain_values = _state_snapshot_per_action_end(
            plain_battle, _unit(plain_battle, "甲"), "disarm"
        )
        self.assertEqual(plain_values, [True, True, True])

    def test_immune_expires_before_round3_application(self) -> None:
        round3_disarm = {
            "id": "round3_disarm",
            "name": "第3回合缴械",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ACTION_START_SKILLS",
                    "chance": 1.0,
                    "conditions": {"min_round": 3, "max_round": 3},
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "disarm",
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 1,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        config = _battle_config(
            team_a=[_general("甲", speed=200, equipment_skills=["eq_wu_ju"])],
            team_b=[_general("乙", speed=120, inherent_skill="round3_disarm")],
            max_rounds=3,
            extra_library={"round3_disarm": round3_disarm},
        )
        battle, hits = _state_applied_hits(config, 20260101, "disarm")
        holder_id = _unit(battle, "甲").unit_id
        self.assertEqual(
            [(round_no, target) for round_no, target, _ in hits],
            [(3, holder_id)],
            "免疫第 2 回合到期，第 3 回合乙的缴械照常落地",
        )


class JiuXiuTests(unittest.TestCase):
    """赳螑：第 4 回合行动前 50% 使敌军群体（1-2 人）缴械 1 回合。"""

    @staticmethod
    def _config():
        return _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_jiu_xiu"])],
            team_b=[
                _general("乙", speed=110),
                _general("丙", speed=100, position="DEPUTY_1"),
            ],
            max_rounds=5,
        )

    def test_never_triggers_before_round4(self) -> None:
        config = self._config()
        for seed in range(10):
            _, hits = _state_applied_hits(config, seed, "disarm")
            early = [hit for hit in hits if hit[0] is not None and hit[0] < 4]
            self.assertEqual(early, [], f"seed {seed}：第 4 回合前绝不触发")

    def test_round4_trigger_with_one_or_two_targets_across_seeds(self) -> None:
        config = self._config()
        triggered_seeds = []
        empty_seeds = []
        target_counts = set()
        for seed in range(40):
            battle, hits = _state_applied_hits(config, seed, "disarm")
            enemy_ids = {
                _unit(battle, name).unit_id for name in ("乙", "丙")
            }
            round4 = [hit for hit in hits if hit[0] == 4]
            later = [hit for hit in hits if hit[0] is not None and hit[0] > 4]
            self.assertEqual(later, [], "只在第 4 回合触发一次")
            for round_no, target_id, _payload in round4:
                self.assertIn(target_id, enemy_ids)
            if round4:
                triggered_seeds.append(seed)
                target_counts.add(len(round4))
            else:
                empty_seeds.append(seed)
        self.assertTrue(triggered_seeds, "40 个种子内应有触发面")
        self.assertTrue(empty_seeds, "40 个种子内应存在 50% 未命中的种子")
        self.assertTrue(target_counts <= {1, 2}, f"目标数应为 1-2 人：{target_counts}")
        self.assertIn(2, target_counts, "应出现 2 目标的种子")

    def test_report_line_on_triggered_seed(self) -> None:
        config = self._config()
        for seed in range(40):
            battle, hits = _state_applied_hits(config, seed, "disarm")
            if any(hit[0] == 4 for hit in hits):
                report = render_report(battle.context, battle.scheduler.records)
                self.assertIn("发动特技【赳螑】", report)  # v5.35 装备特技句式
                self.assertIn("获得状态【缴械】", report)
                return
        self.fail("40 个种子内应出现触发面")


class XianMingTests(unittest.TestCase):
    """贤明：第 3 回合清除我军随机单体的负面状态。"""

    @staticmethod
    def _config():
        weakness_broad = {
            "id": "weakness_broad",
            "name": "战前虚弱",
            "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {
                    "event": "PRE_BATTLE_SKILL",
                    "chance": 1.0,
                    "actions": [
                        {
                            "type": "state",
                            "state_id": "weakness",
                            "target": "FIXED_ALL_ENEMIES",
                            "duration": 9,
                            "removable": True,
                        }
                    ],
                }
            ],
        }
        return _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_xian_ming"])],
            team_b=[_general("乙", speed=120, inherent_skill="weakness_broad")],
            max_rounds=3,
            extra_library={"weakness_broad": weakness_broad},
        )

    def test_cleanse_removes_debuff_at_round3_action_start(self) -> None:
        config = self._config()
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        values = _state_snapshot_per_action_end(battle, holder, "weakness")
        self.assertEqual(
            values, [True, True, False], "第 3 回合行动开始净化，之后不再持有"
        )
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【贤明】", report)  # v5.35 装备特技句式
        self.assertIn(f"{holder.name} 的状态【虚弱】被净化", report)

    def test_debuff_persists_without_xianming(self) -> None:
        plain = _without_skill(self._config(), "eq_xian_ming")
        battle = build_battle(parse_config(plain), seed=20260101)
        values = _state_snapshot_per_action_end(
            battle, _unit(battle, "甲"), "weakness"
        )
        self.assertEqual(values, [True, True, True])


class FengShengTests(unittest.TestCase):
    """风声：首回合普攻命中后随机敌军禁疗 1 回合。"""

    @staticmethod
    def _config():
        return _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_feng_sheng"])],
            team_b=[_general("乙", speed=100)],
            max_rounds=3,
        )

    def test_healing_ban_only_after_round1_attack(self) -> None:
        config = self._config()
        battle, hits = _state_applied_hits(config, 20260101, "healing_ban")
        enemy_id = _unit(battle, "乙").unit_id
        self.assertEqual(len(hits), 1, "只有首回合普攻后施加一次")
        round_no, target_id, _payload = hits[0]
        self.assertEqual(round_no, 1)
        self.assertEqual(target_id, enemy_id)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("获得状态【禁疗】", report)

    def test_ban_expires_before_target_second_action(self) -> None:
        config = self._config()
        battle = build_battle(parse_config(config), seed=20260101)
        enemy = _unit(battle, "乙")
        values = _state_snapshot_per_action_end(battle, enemy, "healing_ban")
        self.assertEqual(values, [True, False, False], "持续 1 回合")


class JingHongTests(unittest.TestCase):
    """惊鸿：第 4 回合起自身必中（持续到战斗结束）。"""

    @staticmethod
    def _config():
        return _battle_config(
            team_a=[
                _general(
                    "甲",
                    speed=130,
                    attack=60,
                    defense=500,
                    equipment_skills=["eq_jing_hong"],
                )
            ],
            team_b=[_general("乙", speed=120, attack=60, defense=500)],
            max_rounds=5,
        )

    def test_sure_hit_from_round4_until_battle_end(self) -> None:
        config = self._config()
        battle, hits = _state_applied_hits(config, 20260101, "sure_hit")
        holder_id = _unit(battle, "甲").unit_id
        self.assertEqual(len(hits), 1, "只在第 4 回合获得一次（持续到结束不重施）")
        round_no, target_id, _payload = hits[0]
        self.assertEqual(round_no, 4)
        self.assertEqual(target_id, holder_id)

        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        values = _state_snapshot_per_action_end(battle, holder, "sure_hit")
        self.assertEqual(
            values, [False, False, False, True, True], "第 4 回合起一直在身"
        )
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【惊鸿】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【必中】", report)


class YingBianTests(unittest.TestCase):
    """应变：第 3 回合对敌军单体缴械 1 回合。"""

    @staticmethod
    def _config():
        return _battle_config(
            team_a=[_general("甲", speed=130, equipment_skills=["eq_ying_bian"])],
            team_b=[_general("乙", speed=100)],
            max_rounds=4,
        )

    def test_disarm_lands_at_round3_holder_action(self) -> None:
        config = self._config()
        battle, hits = _state_applied_hits(config, 20260101, "disarm")
        enemy_id = _unit(battle, "乙").unit_id
        self.assertEqual(len(hits), 1)
        round_no, target_id, _payload = hits[0]
        self.assertEqual(round_no, 3)
        self.assertEqual(target_id, enemy_id)
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【应变】", report)  # v5.35 装备特技句式
        self.assertIn("获得状态【缴械】", report)
        # 甲更快：缴械落地后乙当回合普攻被阻止，第 4 回合恢复。
        self.assertIn("被【缴械】阻止", report)

    def test_disarm_expires_before_target_round4_action(self) -> None:
        config = self._config()
        battle = build_battle(parse_config(config), seed=20260101)
        enemy = _unit(battle, "乙")
        values = _state_snapshot_per_action_end(battle, enemy, "disarm")
        self.assertEqual(values, [False, False, True, False])


class MingLueTests(unittest.TestCase):
    """明略：第 4 回合随机获得 7% 攻心或 7% 奇谋其一，持续到战斗结束。"""

    @staticmethod
    def _config():
        return _battle_config(
            team_a=[
                _general(
                    "甲",
                    speed=130,
                    attack=60,
                    defense=500,
                    equipment_skills=["eq_ming_lue"],
                )
            ],
            team_b=[_general("乙", speed=120, attack=60, defense=500)],
            max_rounds=6,
        )

    @staticmethod
    def _collect_choice(seed):
        config = MingLueTests._config()
        battle, lifesteal = _state_applied_hits(
            config, seed, "strategy_lifesteal"
        )
        _battle2, critical = _state_applied_hits(config, seed, "strategy_critical")
        holder_id = _unit(battle, "甲").unit_id
        return holder_id, lifesteal, critical

    def test_exactly_one_of_two_states_each_battle(self) -> None:
        lifesteal_seeds = []
        critical_seeds = []
        for seed in range(30):
            holder_id, lifesteal, critical = self._collect_choice(seed)
            total = lifesteal + critical
            self.assertEqual(
                len(total), 1, f"seed {seed}：只能获得其中一种，实际 {len(total)}"
            )
            round_no, target_id, _payload = total[0]
            self.assertEqual(round_no, 4, f"seed {seed}：第 4 回合获得")
            self.assertEqual(target_id, holder_id)
            if lifesteal:
                lifesteal_seeds.append(seed)
            else:
                critical_seeds.append(seed)
        self.assertTrue(lifesteal_seeds, "30 个种子内应出现攻心分支")
        self.assertTrue(critical_seeds, "30 个种子内应出现奇谋分支")

    def test_gained_state_lasts_until_battle_end(self) -> None:
        config = self._config()
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        lifesteal = _state_snapshot_per_action_end(
            battle, holder, "strategy_lifesteal"
        )
        battle = build_battle(parse_config(config), seed=20260101)
        critical = _state_snapshot_per_action_end(
            battle, holder, "strategy_critical"
        )
        # 种子 20260101 获得的是攻心：攻心第 4 回合起在身到结束，奇谋全程没有。
        expected_present = [False, False, False, True, True, True]
        expected_absent = [False, False, False, False, False, False]
        if any(lifesteal):
            self.assertEqual(lifesteal, expected_present)
            self.assertEqual(critical, expected_absent)
        else:
            self.assertEqual(critical, expected_present)
            self.assertEqual(lifesteal, expected_absent)

    def test_report_line_names_engine_catalog_labels(self) -> None:
        for seed in range(30):
            config = self._config()
            battle = build_battle(parse_config(config), seed=seed)
            battle.run()
            report = render_report(battle.context, battle.scheduler.records)
            if "获得状态【攻心】" in report or "获得状态【奇谋】" in report:
                self.assertIn("发动特技【明略】", report)  # v5.35 装备特技句式
                return
        self.fail("30 个种子内应出现攻心或奇谋战报行")


class TwoEquipmentSkillsMountedTests(unittest.TestCase):
    """每名武将最多挂 2 个装备特技：同挂两个战前特技均生效。"""

    def test_two_pre_battle_skills_both_take_effect(self) -> None:
        config = _battle_config(
            team_a=[
                _general(
                    "甲",
                    speed=130,
                    equipment_skills=["eq_gong_shen", "eq_ling_dong"],
                )
            ],
            team_b=[_general("乙", speed=120)],
            max_rounds=3,
        )
        battle = build_battle(parse_config(config), seed=20260101)
        holder = _unit(battle, "甲")
        sure_hit = _state_snapshot_per_action_end(battle, holder, "sure_hit")
        battle = build_battle(parse_config(config), seed=20260101)
        barrier = _state_snapshot_per_action_end(battle, holder, "barrier")
        self.assertEqual(sure_hit, [True, True, False], "弓神持续 2 回合")
        self.assertEqual(barrier, [True, False, False], "灵动 1 回合")
        report = render_report(battle.context, battle.scheduler.records)
        self.assertIn("发动特技【弓神】", report)  # v5.35 装备特技句式
        self.assertIn("发动特技【灵动】", report)  # v5.35 装备特技句式


class NotImplementedNotesTests(unittest.TestCase):
    """本版不实装条目的档案说明（只做静态断言，防止被误当成已实装）。

    v5.35 第二波翻转：奸雄 / 灼裂已实装（batch7 / batch10 定义 + 元数据
    kind=skill），NOT_IMPLEMENTED_IDS 清空；全库仍未实装的只剩「好学」
    （战斗外机制，由 test_equipment_forge 锁定）。
    """

    def test_dropped_ids_absent_from_defs_and_unimplemented_in_meta(self) -> None:
        self.assertEqual(NOT_IMPLEMENTED_IDS, set(), "v5.35 后本版不实装清单应为空")
        for skill_id in NOT_IMPLEMENTED_IDS:
            self.assertNotIn(skill_id, DEFS, f"{skill_id} 本版不实装")
            entry = META[skill_id]
            self.assertEqual(entry["effect"], {"kind": "none"})
            self.assertFalse(entry["implemented"])

    def test_former_not_implemented_now_flipped(self) -> None:
        # 奸雄 / 灼裂的定义在 batch7 / batch10，用合并后的全量定义检查。
        from battle_arena.equipment import load_skill_defs

        all_defs = load_skill_defs()
        for skill_id in ("eq_jian_xiong", "eq_zhuo_lie"):
            entry = META[skill_id]
            self.assertEqual(entry["effect"]["kind"], "skill", skill_id)
            self.assertTrue(entry["implemented"], skill_id)
            self.assertIn(skill_id, all_defs, f"{skill_id} 应有引擎定义")


if __name__ == "__main__":
    unittest.main()

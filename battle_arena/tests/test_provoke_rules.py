# -*- coding:utf-8 -*-
"""挑拨（provoke）候选不足与重施规则（v5.41，2027-01-01 用户裁决）。

裁决原文：「一个目标已有挑拨时，不允许再被施加挑拨，除非像虎踞零陵一样
描述里写明会刷新，那么就是新的挑拨覆盖旧的挑拨，一个目标不允许存在两个
挑拨状态。」

口径 ↔ 测试：
- 任务 A（目标策略防御，provocation_integration 目标适配器）：
  ① 候选只剩施加者 → 不崩、目标 = [施加者]   → test_candidate_shortfall_targets_source
  ② 候选 2 人战法要 3 人 → 回落为 2          → test_candidate_shortfall_falls_back_to_pool
  ③ seed 146 阵容回归（主库武将 + 虎踞零陵）  → test_seed146_lineup_regression
  ④ 施加者已阵亡（不在候选）→ 维持原目标模式  → test_dead_source_keeps_original_mode
- 任务 B（重施规则，框架 _execute_state_on_target 挑拨特例 + 引擎
  provocation_conflict_adapter 明确决策）：
  ⑤ 跨来源 + refreshable → 覆盖（单实例、新施加者、目标转向） → test_cross_source_refreshable_overwrites
  ⑥ 跨来源无 refreshable → 无效（旧实例保留）                → test_cross_source_without_refreshable_rejected
  ⑦ 同来源无 refreshable → 无效                              → test_same_source_without_refreshable_rejected
  ⑧ 旧实例被压制中再施加（两种声明各一）→ 仍单实例           → test_suppressed_old_instance_refreshable / _without
  ⑨ 两个生效实例发动战法不崩、指向最近施加的施加者           → test_two_instances_latest_source_wins
  ⑩ 虎踞零陵回归：重复命中 STATE_REFRESHED、单实例            → test_hu_ju_ling_ling_provoke_single_instance

运行：.venv\\Scripts\\python.exe -X utf8 -m unittest tests.test_provoke_rules
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.state_instance import StateInstance

ROOT = Path(__file__).resolve().parents[1]


def _gen(name: str, position: str = "COMMANDER", **extra) -> dict:
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _battle(skills: dict, team_a: list[dict], team_b: list[dict], *,
            seed: int = 7, max_rounds: int = 3):
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": skills, "special_states": {},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name: str):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _history(battle, *names) -> list:
    return [e for e in battle.context.event_bus.history
            if e.event_type.name in names]


def _provoke_instances(battle, unit) -> list:
    return battle.context.states.find(
        owner_id=unit.unit_id, state_id="provoke"
    )


PROVOKER_PASSIVE = {
    # 战前挑拨敌军全体（施加者 = 携带者）
    "id": "probe_provoker", "name": "挑拨源", "type": "PASSIVE",
    "target": "SELF",
    "triggers": [{
        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
        "actions": [{"type": "state", "state_id": "provoke",
                     "target": "FIXED_ALL_ENEMIES", "duration": 9,
                     "removable": True}],
    }],
}
PROVOKER_PASSIVE_REFRESH = dict(
    PROVOKER_PASSIVE,
    id="probe_provoker_refresh",
    triggers=[{
        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
        "actions": [{"type": "state", "state_id": "provoke",
                     "target": "FIXED_ALL_ENEMIES", "duration": 9,
                     "removable": True, "refreshable": True}],
    }],
)
# 随机 N 人战法（被挑拨者携带；低伤害只做目标观测）
RANDOM_N_SKILL = {
    "id": "probe_random_n", "name": "随机多人", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "CHOOSE_N_RANDOM_ENEMIES",
    "target_count": 2,
    "actions": [{"type": "damage", "damage_type": "WEAPON",
                 "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": 2,
                 "coefficient": 0.01}],
}
RANDOM_N_SKILL_3 = dict(RANDOM_N_SKILL, id="probe_random_n3",
                        target_count=3)
RANDOM_N_SKILL_3["actions"] = [{
    "type": "damage", "damage_type": "WEAPON",
    "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": 3,
    "coefficient": 0.01}]
LOWEST_TROOPS_STRIKE = {
    # 敌方主动：战前自缴械（防普攻杀人干扰确定性）+ 打击我军兵力最低单体
    # （确定性击杀低兵力武将）
    "id": "probe_lowest_strike", "name": "斩弱", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "SINGLE_LOWEST_TROOPS_ENEMY",
    "actions": [{"type": "state", "state_id": "disarm",
                 "target": "SELF", "duration": 9},
                {"type": "damage", "damage_type": "WEAPON",
                 "target": "SINGLE_LOWEST_TROOPS_ENEMY",
                 "coefficient": 30.0}],
}


class CandidateShortfallTests(unittest.TestCase):
    """任务 A：挑拨候选不足不再崩溃，数量回落到存活候选数。"""

    def test_candidate_shortfall_targets_source(self) -> None:
        # ① 被挑拨者发动随机 2 人战法、候选只剩施加者 → 不崩、目标 = [施加者]
        skills = {
            "probe_provoker": PROVOKER_PASSIVE,
            "probe_random_n": RANDOM_N_SKILL,
            "probe_lowest_strike": LOWEST_TROOPS_STRIKE,
        }
        # 我方：施加者X（战前挑拨敌全体）、弱Y（troops=1，R1 被敌斩弱打死）
        # 敌方：斩弱C（R1 行动时杀 Y）→ 被挑拨A（R1 最后行动发动随机 2 人，
        # 此时候选只剩施加者 X）
        attacker = _gen("施加者X", speed=300, inherent_skill="probe_provoker")
        weak = _gen("弱Y", position="DEPUTY_1", speed=200, troops=1)
        slayer = _gen("斩弱C", "COMMANDER", attack=9000, speed=100,
                      inherent_skill="probe_lowest_strike")
        provoked = _gen("被挑拨A", position="DEPUTY_1", attack=1, speed=10,
                        inherent_skill="probe_random_n")
        battle = _battle(skills, [attacker, weak], [slayer, provoked],
                         max_rounds=2)
        battle.run()
        self.assertFalse(_unit(battle, "弱Y").is_alive, "前置：Y 已阵亡")
        hits = [e for e in _history(battle, "DAMAGE_DEALT")
                if (e.payload or {}).get("source_skill_id") == "probe_random_n"
                and e.round_no == 1
                and e.actor_id == _unit(battle, "被挑拨A").unit_id]
        self.assertTrue(hits, "被挑拨者应发动随机多人战法")
        self.assertEqual({e.target_id for e in hits},
                         {_unit(battle, "施加者X").unit_id},
                         "候选只剩施加者：目标 = [施加者]（数量回落，不崩）")

    def test_candidate_shortfall_falls_back_to_pool(self) -> None:
        # ② 候选 2 人而战法要 3 人 → 目标 = 施加者 + 另 1 人（数量回落为 2）
        skills = {
            "probe_provoker": PROVOKER_PASSIVE,
            "probe_random_n3": RANDOM_N_SKILL_3,
        }
        attacker = _gen("施加者X", speed=300, inherent_skill="probe_provoker")
        ally = _gen("队友W", position="DEPUTY_1", speed=200)
        provoked = _gen("被挑拨A", attack=1, speed=10,
                        inherent_skill="probe_random_n3")
        battle = _battle(skills, [attacker, ally], [provoked], max_rounds=2)
        battle.run()
        hits = [e for e in _history(battle, "DAMAGE_DEALT")
                if (e.payload or {}).get("source_skill_id") == "probe_random_n3"
                and e.actor_id == _unit(battle, "被挑拨A").unit_id]
        self.assertTrue(hits, "被挑拨者应发动随机 3 人战法")
        self.assertEqual({e.target_id for e in hits},
                         {_unit(battle, "施加者X").unit_id,
                          _unit(battle, "队友W").unit_id},
                         "候选 2 人而要 3 人：回落为施加者 + 另 1 人")

    def test_seed146_lineup_regression(self) -> None:
        # ③ 任务书崩溃阵容回归：主库武将、seed 146（原第 7 回合
        #    ValueError: unsupported Skill target-policy boundary）
        from battle_arena.web_data import build_battle_config, load_catalog

        catalog = load_catalog()
        uid = {s["id"]: s["uid"] for s in catalog.skills if s.get("id")}
        request = {
            "max_rounds": 8,
            "teams": [
                {"generals": [
                    {"uid": "sp_ma_chao", "troops": 10000,
                     "troop_type": "SPEAR",
                     "carried_skill_uids": [uid["hu_ju_ling_ling"]]},
                    {"uid": "sp_huangfu_song", "troops": 10000,
                     "troop_type": "SPEAR"},
                    {"uid": "xu_you", "troops": 10000, "troop_type": "SPEAR"},
                ]},
                {"generals": [
                    {"uid": "liu_xiu", "troops": 10000, "troop_type": "SPEAR"},
                    {"uid": "st_cao_zhang", "troops": 10000,
                     "troop_type": "SPEAR"},
                ]},
            ],
        }
        config, _ = build_battle_config(request, catalog=catalog)
        battle = build_battle(config, seed=146)
        try:
            battle.run()
        except ValueError as exc:
            self.fail(f"seed 146 阵容崩溃：{exc}")

    def test_dead_source_keeps_original_mode(self) -> None:
        # ④ 施加者已阵亡（不在候选）→ 维持原目标模式（随机），不崩溃、
        #    不强制指向已死施加者
        skills = {
            "probe_provoker": PROVOKER_PASSIVE,
            "probe_random_n": RANDOM_N_SKILL,
            "probe_lowest_strike": LOWEST_TROOPS_STRIKE,
        }
        # 我方：主将X（troops 最高，R2 斩弱杀不到）、施加者乙（troops=1，
        # 其被动挑拨敌全体，R1 被敌斩弱确定击杀）、队友丙
        # 敌方：斩弱C → R2 被挑拨A 发动随机 2 人
        # （候选 = 我军存活 [X, 丙]，施加者乙不在候选 → 维持原模式）
        holder = _gen("主将X", speed=300, troops=110000)
        source = _gen("施加者乙", position="DEPUTY_1", speed=200, troops=1,
                      inherent_skill="probe_provoker")
        spare = _gen("队友丙", position="DEPUTY_2", speed=150, troops=10000)
        slayer = _gen("斩弱C", "COMMANDER", attack=9000, speed=100,
                      inherent_skill="probe_lowest_strike")
        provoked = _gen("被挑拨A", position="DEPUTY_1", attack=1, speed=10,
                        inherent_skill="probe_random_n")
        battle = _battle(skills, [holder, source, spare],
                         [slayer, provoked], max_rounds=2)
        battle.run()
        self.assertFalse(_unit(battle, "施加者乙").is_alive,
                         "前置：施加者乙已阵亡（不在候选）")
        hits = [e for e in _history(battle, "DAMAGE_DEALT")
                if (e.payload or {}).get("source_skill_id") == "probe_random_n"
                and e.round_no == 2
                and e.actor_id == _unit(battle, "被挑拨A").unit_id]
        self.assertTrue(hits, "被挑拨者应发动随机多人战法")
        provoked_u = _unit(battle, "被挑拨A")
        alive_enemies = {
            u.unit_id
            for u in battle.context.units.values()
            if u.team_id != provoked_u.team_id and u.is_alive
        }
        hits_targets = {e.target_id for e in hits}
        self.assertEqual(hits_targets, alive_enemies,
                         "施加者不在候选：维持原目标模式（随机、按存活候选回落），"
                         "且不指向已死施加者")
        self.assertNotIn(_unit(battle, "施加者乙").unit_id, hits_targets,
                         "已阵亡施加者不应被强制为目标")


def _snapshot_provoke_by_round(battle) -> dict[int, dict[str, list[tuple[str, str | None]]]]:
    """战中快照（ROUND_ENDED 时读；战后清场读不到实例）：
    {回合: {单位名: [(instance_id, source_id), ...]}}。"""
    snap: dict[int, dict[str, list[tuple[str, str | None]]]] = {}

    def on_round_end(event) -> None:
        rows: dict[str, list[tuple[str, str | None]]] = {}
        for unit in battle.context.units.values():
            found = battle.context.states.find(
                owner_id=unit.unit_id, state_id="provoke"
            )
            if found:
                rows[getattr(unit, "name", unit.unit_id)] = [
                    (item.instance_id, item.source_id) for item in found
                ]
        snap[event.round_no] = rows

    battle.context.event_bus.subscribe(EventType.ROUND_ENDED, on_round_end)
    return snap


class ReapplicationRuleTests(unittest.TestCase):
    """任务 B1：已有挑拨时再施加——refreshable 覆盖、否则无效。"""

    def _skill(self, *, refreshable: bool, sid: str = "probe_provoker_y",
               event: str = "PRE_BATTLE_SKILL", target: str = "FIXED_ALL_ENEMIES"):
        action = {"type": "state", "state_id": "provoke",
                  "target": target, "duration": 2, "removable": True}
        if refreshable:
            action["refreshable"] = True
        return {
            "id": sid, "name": "再挑拨方", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{"event": event, "chance": 1.0,
                          "actions": [action]}],
        }

    def _battle_with_two_sources(self, *, refreshable: bool):
        skills = {
            "probe_provoker": PROVOKER_PASSIVE,
            "probe_provoker_y": self._skill(refreshable=refreshable),
        }
        first = _gen("施加者甲", speed=300, inherent_skill="probe_provoker")
        second = _gen("施加者乙", position="DEPUTY_1", speed=250,
                      inherent_skill="probe_provoker_y")
        provoked = _gen("被挑拨A", attack=1, speed=10)
        battle = _battle(skills, [first, second], [provoked], max_rounds=2)
        return battle, first, second, provoked

    def test_cross_source_refreshable_overwrites(self) -> None:
        # ⑤ 跨来源 + refreshable → 覆盖后仅一个实例、施加者 = 新来源、
        #    此后被挑拨者发动的战法指向新施加者
        random_n = dict(RANDOM_N_SKILL, id="probe_random_single",
                        target="SINGLE_RANDOM_ENEMY", target_count=None)
        random_n["actions"] = [{
            "type": "damage", "damage_type": "WEAPON",
            "target": "SINGLE_RANDOM_ENEMY", "coefficient": 0.01}]
        skills = {
            "probe_provoker": PROVOKER_PASSIVE,
            "probe_provoker_y": self._skill(refreshable=True),
            "probe_random_single": random_n,
        }
        first = _gen("施加者甲", speed=300, inherent_skill="probe_provoker")
        second = _gen("施加者乙", position="DEPUTY_1", speed=250,
                      inherent_skill="probe_provoker_y")
        provoked = _gen("被挑拨A", attack=1, speed=10,
                        inherent_skill="probe_random_single")
        battle = _battle(skills, [first, second], [provoked], max_rounds=2)
        snap = _snapshot_provoke_by_round(battle)
        battle.run()
        provoked_u = _unit(battle, "被挑拨A")
        last_rows = snap[max(snap)]
        self.assertEqual(len(last_rows.get("被挑拨A", [])), 1,
                         "一个目标不允许存在两个挑拨状态")
        self.assertEqual(last_rows["被挑拨A"][0][1],
                         _unit(battle, "施加者乙").unit_id,
                         "覆盖后施加者 = 新来源")
        removed = [e for e in _history(battle, "STATE_REMOVED")
                   if (e.payload or {}).get("state_id") == "provoke"
                   and e.target_id == provoked_u.unit_id]
        self.assertTrue(removed, "旧实例应被移除（覆盖）")
        hits = [e for e in _history(battle, "DAMAGE_DEALT")
                if (e.payload or {}).get("source_skill_id")
                == "probe_random_single"
                and e.actor_id == provoked_u.unit_id]
        self.assertTrue(hits, "被挑拨者应发动随机单体战法")
        self.assertEqual(hits[-1].target_id,
                         _unit(battle, "施加者乙").unit_id,
                         "覆盖后被挑拨者的战法指向新施加者")

    def test_cross_source_without_refreshable_rejected(self) -> None:
        # ⑥ 跨来源无 refreshable → 无效（旧实例保留、施加者不变）
        battle, first, second, provoked = self._battle_with_two_sources(
            refreshable=False)
        snap = _snapshot_provoke_by_round(battle)
        battle.run()
        provoked_u = _unit(battle, "被挑拨A")
        last_rows = snap[max(snap)]
        self.assertEqual(len(last_rows.get("被挑拨A", [])), 1,
                         "仍是旧实例（不并存）")
        self.assertEqual(last_rows["被挑拨A"][0][1],
                         _unit(battle, "施加者甲").unit_id,
                         "旧实例施加者不变")
        rejected = [e for e in _history(battle, "STATE_APPLICATION_REJECTED")
                    if (e.payload or {}).get("state_id") == "provoke"
                    and e.target_id == provoked_u.unit_id]
        self.assertTrue(rejected, "再施加应被拒绝")
        self.assertEqual(rejected[0].payload.get("reason"),
                         "REAPPLY_ALREADY_HELD",
                         "战报用现有「已持有 / 再施加无效」句式")

    def test_same_source_without_refreshable_rejected(self) -> None:
        # ⑦ 同来源无 refreshable → 无效（第二个施加被拒、第一个实例保留）
        same_source_twice = {
            "id": "probe_provoker", "name": "挑拨源", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [
                {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "provoke",
                              "target": "FIXED_ALL_ENEMIES", "duration": 9,
                              "removable": True}]},
                {"event": "ROUND_START", "chance": 1.0,
                 "actions": [{"type": "state", "state_id": "provoke",
                              "target": "FIXED_ALL_ENEMIES", "duration": 2,
                              "removable": True}]},
            ],
        }
        skills = {"probe_provoker": same_source_twice}
        provoked = _gen("被挑拨A", attack=1, speed=10)
        battle = _battle(skills, [_gen("施加者甲", speed=300,
                                       inherent_skill="probe_provoker")],
                         [provoked], max_rounds=2)
        snap = _snapshot_provoke_by_round(battle)
        battle.run()
        provoked_u = _unit(battle, "被挑拨A")
        last_rows = snap[max(snap)]
        self.assertEqual(len(last_rows.get("被挑拨A", [])), 1,
                         "同来源重复施加：仍单实例")
        rejected = [e for e in _history(battle, "STATE_APPLICATION_REJECTED")
                    if (e.payload or {}).get("state_id") == "provoke"
                    and e.target_id == provoked_u.unit_id]
        self.assertTrue(rejected, "同来源无 refreshable 再施加应被拒绝")

    def test_suppressed_old_instance_refreshable(self) -> None:
        # ⑧a 旧实例被伪报压制中 + refreshable 再施加 → 覆盖、仍单实例
        false_reporter = {
            "id": "probe_reporter", "name": "伪报器", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "false_report",
                             "target": "SINGLE_ENEMY_COMMANDER",
                             "duration": 99, "removable": True}],
            }],
        }
        skills = {
            "probe_provoker": PROVOKER_PASSIVE,
            "probe_provoker_y": self._skill(refreshable=True),
            "probe_reporter": false_reporter,
        }
        # 我方：主将甲（挑拨源，被敌方伪报压制）、丙（refreshable 再施加方）
        # 敌方：伪报敌将（战前伪报敌军主将 = 甲）、被挑拨A
        first = _gen("施加者甲", speed=300, inherent_skill="probe_provoker")
        third = _gen("再施加丙", position="DEPUTY_1", speed=250,
                     inherent_skill="probe_provoker_y")
        reporter = _gen("伪报敌将", "COMMANDER", attack=1, speed=10,
                        inherent_skill="probe_reporter")
        provoked = _gen("被挑拨A", position="DEPUTY_1", attack=1, speed=9)
        battle = _battle(skills, [first, third], [reporter, provoked],
                         max_rounds=2)
        snap = _snapshot_provoke_by_round(battle)
        battle.run()
        last_rows = snap[max(snap)]
        self.assertEqual(len(last_rows.get("被挑拨A", [])), 1,
                         "旧实例被压制中：refreshable 覆盖后仍单实例")
        self.assertEqual(last_rows["被挑拨A"][0][1],
                         _unit(battle, "再施加丙").unit_id,
                         "覆盖后施加者 = 新来源")
        rejected = [e for e in _history(battle, "STATE_APPLICATION_REJECTED")
                    if (e.payload or {}).get("state_id") == "provoke"]
        self.assertEqual(rejected, [], "refreshable 覆盖不应被拒绝")

    def test_suppressed_old_instance_without_refreshable(self) -> None:
        # ⑧b 旧实例被压制中 + 无 refreshable 再施加 → 拒绝、旧实例仍在
        false_reporter = {
            "id": "probe_reporter", "name": "伪报器", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "false_report",
                             "target": "SINGLE_ENEMY_COMMANDER",
                             "duration": 99, "removable": True}],
            }],
        }
        skills = {
            "probe_provoker": PROVOKER_PASSIVE,
            "probe_provoker_y": self._skill(refreshable=False),
            "probe_reporter": false_reporter,
        }
        first = _gen("施加者甲", speed=300, inherent_skill="probe_provoker")
        third = _gen("再施加丙", position="DEPUTY_1", speed=250,
                     inherent_skill="probe_provoker_y")
        reporter = _gen("伪报敌将", "COMMANDER", attack=1, speed=10,
                        inherent_skill="probe_reporter")
        provoked = _gen("被挑拨A", position="DEPUTY_1", attack=1, speed=9)
        battle = _battle(skills, [first, third], [reporter, provoked],
                         max_rounds=2)
        snap = _snapshot_provoke_by_round(battle)
        battle.run()
        last_rows = snap[max(snap)]
        self.assertEqual(len(last_rows.get("被挑拨A", [])), 1,
                         "无 refreshable：拒绝后仍只有旧实例（不并存）")
        self.assertEqual(last_rows["被挑拨A"][0][1],
                         _unit(battle, "施加者甲").unit_id,
                         "保留的是旧施加者的实例（压制中）")

    def test_two_instances_latest_source_wins(self) -> None:
        # ⑨ 旧存档式两个生效实例（手工构造）：被挑拨者发动战法不崩、
        #    指向最近施加（application_sequence 最大）实例的施加者
        random_n = dict(RANDOM_N_SKILL, id="probe_random_single")
        random_n["target"] = "SINGLE_RANDOM_ENEMY"
        random_n.pop("target_count", None)
        random_n["actions"] = [{
            "type": "damage", "damage_type": "WEAPON",
            "target": "SINGLE_RANDOM_ENEMY", "coefficient": 0.01}]
        skills = {"probe_random_single": random_n}
        provoked = _gen("被挑拨A", attack=1, speed=10,
                        inherent_skill="probe_random_single")
        old_source = _gen("旧施加者", "COMMANDER", speed=200)
        new_source = _gen("新施加者", position="DEPUTY_1", speed=150)
        battle = _battle(skills, [provoked], [old_source, new_source],
                         max_rounds=2)
        provoked_u = _unit(battle, "被挑拨A")

        def plant_instances(event) -> None:
            if event.round_no != 1:
                return
            units_by_name = {
                getattr(u, "name", ""): u.unit_id
                for u in battle.context.units.values()
            }
            battle.context.states.add(StateInstance(
                instance_id="manual-provoke-old",
                state_id="provoke",
                owner_id=provoked_u.unit_id,
                source_id=units_by_name["旧施加者"],
                source_skill_id="probe_manual_old",
                applied_round=1,
                applied_phase="UNIT_ACTION",
                application_sequence=901,
            ))
            battle.context.states.add(StateInstance(
                instance_id="manual-provoke-new",
                state_id="provoke",
                owner_id=provoked_u.unit_id,
                source_id=units_by_name["新施加者"],
                source_skill_id="probe_manual_new",
                applied_round=1,
                applied_phase="UNIT_ACTION",
                application_sequence=902,
            ))

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED,
                                           plant_instances)
        snap = _snapshot_provoke_by_round(battle)
        battle.run()
        last_rows = snap[max(snap)]
        self.assertEqual(len(last_rows.get("被挑拨A", [])), 2,
                         "前置：手工构造两个生效实例")
        casts = [e for e in _history(battle, "DAMAGE_DEALT")
                 if (e.payload or {}).get("source_skill_id")
                 == "probe_random_single"
                 and e.actor_id == provoked_u.unit_id]
        self.assertTrue(casts, "被挑拨者应发动随机单体战法")
        self.assertEqual(casts[-1].target_id,
                         _unit(battle, "新施加者").unit_id,
                         "两个生效实例：指向最近施加（application_sequence 最大）"
                         "实例的施加者，不崩")

    def test_hu_ju_ling_ling_provoke_single_instance(self) -> None:
        # ⑩ 虎踞零陵回归：重复命中同一目标 → 挑拨发 STATE_REFRESHED、
        #    首次之后不再重复 STATE_APPLIED（同来源 refreshable 行为不变）
        raw = json.loads((ROOT / "data" / "skills.json").read_text(
            encoding="utf-8"))
        skill = json.loads(json.dumps(raw["skill_library"]["hu_ju_ling_ling"]))
        skill["id"] = "hu_ju_ling_ling"
        holder = _gen("携带者", speed=300, inherent_skill="hu_ju_ling_ling")
        enemy = _gen("敌A", attack=1, speed=10)
        enemy2 = _gen("敌B", position="DEPUTY_1", attack=1, speed=9)
        battle = _battle({"hu_ju_ling_ling": skill},
                         [holder], [enemy, enemy2], max_rounds=2)
        battle.run()
        provoked_u = _unit(battle, "敌A")
        refreshed = [e for e in _history(battle, "STATE_REFRESHED")
                     if e.target_id == provoked_u.unit_id
                     and (e.payload or {}).get("state_id") == "provoke"]
        self.assertTrue(refreshed, "重复命中应发 STATE_REFRESHED（不并存）")
        applied = [e for e in _history(battle, "STATE_APPLIED")
                   if e.target_id == provoked_u.unit_id
                   and (e.payload or {}).get("state_id") == "provoke"]
        self.assertEqual(len(applied), 1,
                         "仅首次施加发 STATE_APPLIED（第二次走刷新 = 单实例）")


if __name__ == "__main__":
    unittest.main()

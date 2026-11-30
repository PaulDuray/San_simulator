# -*- coding:utf-8 -*-
"""刚毅 / 洞察拦截的「施加组」口径（v4.51）。

用户口径（2026-11-26）：
- 判定粒度 = **施加了几个状态**：动作里写了几个独立状态就判几次；一个
  状态不管影响几个属性都只判一次（傲睨王侯四维降低 = 1 次）。
- 实现：``admission_group`` 标签 + 施加批次。同标签同批次的申请只做一次
  判定（整组成 / 整组败）；不同时机施加的同标签状态批次不同。
- 净化 / 驱散 / 转移同样按「标签 + 批次」整组处理（一批四维降低算 1 个
  状态、占 1 个名额）；叠层上限按批次计（一批 = 1 层）。
- 偷取被刚毅挡住时，偷取方也不获得属性。
- 战报：``由于 XX 的刚毅，缴械 对 XX 无效。``（同组合并一行）
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle, report as rpt
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType

ENEMY = "SINGLE_DETERMINISTIC_ENEMY"
ATTRIBUTE_STATE = "runtime_attribute_bonus"


def _general(name, *, speed=100, skills=None):
    return {
        "name": name, "position": "COMMANDER", "troops": 20000,
        "attack": 200, "defense": 200, "speed": speed, "intelligence": 200,
        "carried_skills": skills or [],
    }


def _rigid(chance):
    """刚毅探针：战前给自己刚毅（chance = 拦截 / 净化概率）。"""

    return {
        "id": "gy", "name": "刚毅探针", "type": "PASSIVE", "target": "SELF",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
            {"type": "state", "state_id": "gang_yi", "effect_chance": chance,
             "target": "SELF", "duration": 99, "removable": False}]}],
    }


def _insight():
    return {
        "id": "ins", "name": "洞察探针", "type": "PASSIVE", "target": "SELF",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
            {"type": "state", "state_id": "insight", "target": "SELF",
             "duration": 99, "removable": False}]}],
    }


def _combat_down(**extra):
    """对敌军施加四维降低 3%（一个状态，影响四个属性）。"""

    return {
        "type": "attribute", "attribute": "combat", "mode": "percent",
        "amount": -0.03, "duration": 99, "removable": True, "target": ENEMY, **extra,
    }


def _battle(skills, teams, *, seed=0, rounds=1):
    return build_battle(parse_config({
        "max_rounds": rounds, "skill_library": skills, "teams": teams,
    }), seed=seed)


def _versus(attacker_skills, holder_skills, *, seed=0, rounds=1, skills=None):
    return _battle(
        skills or {},
        [
            {"generals": [_general("许攸", speed=300, skills=attacker_skills)]},
            {"generals": [_general("法正", speed=50, skills=holder_skills)]},
        ],
        seed=seed, rounds=rounds,
    )


def _collect(battle):
    rejected, applied, removed = [], [], []
    bus = battle.context.event_bus
    bus.subscribe(EventType.STATE_APPLICATION_REJECTED, lambda e: rejected.append(e))
    bus.subscribe(EventType.STATE_APPLIED, lambda e: applied.append(e))
    bus.subscribe(EventType.STATE_REMOVED, lambda e: removed.append(e))
    battle.run()
    return rejected, applied, removed


def _enemy_debuffs(applied, owner="B1"):
    """持有者身上来自敌军的负面状态：(状态 ID 或属性名, 批次)。"""

    rows = []
    for event in applied:
        payload = event.payload
        if payload.get("owner_id") != owner or payload.get("source_id") != "A1":
            continue
        if payload.get("state_id") == ATTRIBUTE_STATE:
            params = payload["runtime_params"]
            if params.get("amount", 0) < 0:
                rows.append((params.get("attribute"), payload.get("admission_batch")))
        elif payload.get("state_id") in ("disarm", "silence"):
            rows.append((payload["state_id"], payload.get("admission_batch")))
    return rows


def _report(battle):
    return rpt.render_report(battle.context, battle.scheduler.records)


class FourAttributesJudgedOnceTests(unittest.TestCase):
    """傲睨王侯式四维降低：整组成或整组败，不出现部分属性生效。"""

    def _run(self, seed):
        probe = {
            "id": "down", "name": "down", "type": "COMMAND", "target": ENEMY,
            "triggers": [{"event": "BATTLE_START", "chance": 1.0, "actions": [
                _combat_down(admission_group="pozhan")]}],
        }
        battle = _versus(["down"], ["gy"], seed=seed, skills={"gy": _rigid(0.5), "down": probe})
        rejected, applied, _removed = _collect(battle)
        landed = _enemy_debuffs(applied)
        blocked = sum(1 for e in rejected if e.payload.get("state_id") == ATTRIBUTE_STATE)
        return landed, blocked

    def test_all_or_nothing_across_four_attributes(self) -> None:
        saw_landed = saw_blocked = False
        for seed in range(40):
            landed, blocked = self._run(seed)
            self.assertIn(len(landed), (0, 4), f"seed {seed}: 四维须整组成或整组败，实际 {landed}")
            self.assertEqual(len(landed) + blocked, 4, f"seed {seed}: 落地与被拒应互补")
            saw_landed = saw_landed or bool(landed)
            saw_blocked = saw_blocked or bool(blocked)
        self.assertTrue(saw_landed and saw_blocked, "40 个种子内应同时出现整组生效与整组被挡")

    def test_siblings_share_one_batch(self) -> None:
        for seed in range(40):
            landed, _blocked = self._run(seed)
            if landed:
                self.assertEqual(len({batch for _name, batch in landed}), 1,
                                 "同一次施加的四个属性共享同一批次")
                return
        self.fail("40 个种子内四维降低一次都没生效")

    def test_combat_defaults_to_one_group_without_explicit_tag(self) -> None:
        probe = {
            "id": "down", "name": "down", "type": "COMMAND", "target": ENEMY,
            "triggers": [{"event": "BATTLE_START", "chance": 1.0, "actions": [
                _combat_down()]}],
        }
        battle = _versus(["down"], ["gy"], skills={"gy": _rigid(1.0), "down": probe})
        rejected, applied, _removed = _collect(battle)
        self.assertEqual(_enemy_debuffs(applied), [], "combat 多属性默认同组：100% 刚毅整组挡下")
        self.assertEqual(len(rejected), 4, "四个属性各发一条被拒事件（判定只做一次）")


class DifferentTimingTests(unittest.TestCase):
    """同标签、不同时机施加 = 不同状态（批次不同）。"""

    @staticmethod
    def _down_each_round(**extra):
        return {
            "id": "down", "name": "down", "type": "PASSIVE", "target": "SELF",
            "triggers": [{
                "event": "ACTION_START_SKILLS", "chance": 1.0,
                "conditions": {"min_round": 1, "round_step": 1},
                "actions": [_combat_down(admission_group="pozhan", **extra)],
            }],
        }

    def test_each_application_gets_its_own_batch(self) -> None:
        # v4.62 重施规则：同一战法对同种属性的重复施加覆盖（刷新）而非
        # 叠加——R1 落地 4 条；R2/R3 各刷新 4 条（批次更新为当回合值）。
        battle = _versus(["down"], [], rounds=3, skills={"down": self._down_each_round()})
        _rejected, applied, _removed = _collect(battle)
        landed = _enemy_debuffs(applied)
        self.assertEqual(len(landed), 4, "同战法同种属性：R2/R3 覆盖不叠加")
        refreshed = [
            e for e in battle.context.event_bus.history
            if e.event_type.name == "STATE_REFRESHED"
            and e.payload.get("state_id") == "runtime_attribute_bonus"
            and e.target_id == "B1"
        ]
        self.assertEqual(len(refreshed), 8, "R2/R3 各刷新 4 属性")

    def test_stack_cap_counts_batches_not_instances(self) -> None:
        battle = _versus(["down"], [], rounds=4,
                         skills={"down": self._down_each_round(max_stacks=2, stack_group="g")})
        _rejected, applied, _removed = _collect(battle)
        landed = _enemy_debuffs(applied)
        self.assertEqual(len(landed), 8, "上限 2 层 = 2 批 × 4 属性（按批次计，用户口径）")

    def test_cleanse_removes_exactly_one_whole_unit(self) -> None:
        cleanser = {
            "id": "clean", "name": "clean", "type": "PASSIVE", "target": "SELF",
            "triggers": [{"event": "ROUND_END", "chance": 1.0, "actions": [
                {"type": "cleanse", "max": 1}]}],
        }
        battle = _versus(["down"], ["clean"], rounds=2,
                         skills={"down": self._down_each_round(), "clean": cleanser})
        _rejected, _applied, removed = _collect(battle)
        removed_debuffs = [
            e.payload.get("admission_batch") for e in removed
            if e.payload.get("state_id") == ATTRIBUTE_STATE
            and e.payload.get("owner_id") == "B1" and e.payload.get("source_id") == "A1"
        ]
        # 每回合结束净化 1 个单元 = 一整批 4 个实例，且属于同一批次。
        self.assertEqual(len(removed_debuffs), 8, "2 回合各净化 1 个单元 = 2 × 4 实例")
        self.assertEqual(len(set(removed_debuffs)), 2, "被移除的是两个完整的批次")

    def test_transfer_moves_one_unit_not_all_batches(self) -> None:
        """雁行阵式转移：随机 1 种负面只转走一批（不是所有批次的四维降低）。

        阵容：敌军许攸每回合给法正降四维（3 回合 = 3 批），法正第 4 回合初
        把自己身上的 1 种负面转给许攸。
        """

        mover = {
            "id": "move", "name": "move", "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": "ROUND_START", "chance": 1.0,
                          "conditions": {"min_round": 4}, "actions": [
                {"type": "transfer", "source": "FIXED_ALL_TEAM",
                 "target": "SINGLE_DETERMINISTIC_ENEMY", "side": "debuff",
                 "kinds": 1, "duration": 1}]}],
        }
        battle = _battle(
            {"down": self._down_each_round(), "move": mover},
            [
                {"generals": [_general("许攸", speed=300, skills=["down"])]},
                {"generals": [_general("法正", speed=50, skills=["move"])]},
            ],
            rounds=4,
        )
        transferred = []
        battle.context.event_bus.subscribe(
            EventType.STATE_TRANSFERRED, lambda e: transferred.append(e)
        )
        battle.run()
        moved = [
            e.payload.get("admission_batch") for e in transferred
            if e.payload.get("state_id") == ATTRIBUTE_STATE
        ]
        self.assertEqual(len(moved), 4, "转移 1 种 = 一个完整批次（4 个属性）")
        self.assertEqual(len(set(moved)), 1, "只转走一批，不会把不同批次一起转走")


class IndependentStatesTests(unittest.TestCase):
    """动作里写了多个独立状态 → 各自判定（用户例："施加缴械和计穷"）。"""

    def _probe(self, group):
        tag = {"admission_group": "duo"} if group else {}
        return {
            "id": "apply", "name": "apply", "type": "COMMAND", "target": ENEMY,
            "triggers": [{"event": "BATTLE_START", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "disarm", "duration": 2, "removable": True,
                 "target": ENEMY, **tag},
                {"type": "state", "state_id": "silence", "duration": 2, "removable": True,
                 "target": ENEMY, **tag},
            ]}],
        }

    def _outcomes(self, group):
        outcomes = set()
        for seed in range(40):
            battle = _versus(["apply"], ["gy"], seed=seed,
                             skills={"gy": _rigid(0.5), "apply": self._probe(group)})
            _rejected, applied, _removed = _collect(battle)
            outcomes.add(frozenset(name for name, _batch in _enemy_debuffs(applied)))
        return outcomes

    def test_ungrouped_states_are_judged_independently(self) -> None:
        outcomes = self._outcomes(group=False)
        self.assertTrue(any(len(o) == 1 for o in outcomes),
                        "未分组：两个独立状态各自判定，会出现只生效一个")
        self.assertIn(frozenset(), outcomes)
        self.assertIn(frozenset({"disarm", "silence"}), outcomes)

    def test_same_tag_states_are_judged_as_one(self) -> None:
        outcomes = self._outcomes(group=True)
        self.assertEqual(outcomes, {frozenset(), frozenset({"disarm", "silence"})},
                         "同标签：缴械、计穷整组成或整组败")


class StealConservationTests(unittest.TestCase):
    """偷取守恒：被刚毅挡住时偷取方也不获得。"""

    def _run(self, seed):
        probe = {
            "id": "steal", "name": "steal", "type": "COMMAND", "target": ENEMY,
            "triggers": [{"event": "BATTLE_START", "chance": 1.0, "actions": [
                {"type": "steal", "attributes": "combat", "amount": 20, "duration": 2,
                 "max_stacks": 2, "stack_group": "duo_hun", "target": ENEMY}]}],
        }
        battle = _versus(["steal"], ["gy"], seed=seed,
                         skills={"gy": _rigid(0.5), "steal": probe})
        _rejected, applied, _removed = _collect(battle)
        victim_loss = _enemy_debuffs(applied)
        thief_gain = [
            e for e in applied
            if e.payload.get("state_id") == ATTRIBUTE_STATE and e.payload.get("owner_id") == "A1"
        ]
        return victim_loss, thief_gain

    def test_blocked_steal_grants_nothing_to_thief(self) -> None:
        saw_blocked = saw_landed = False
        for seed in range(40):
            victim_loss, thief_gain = self._run(seed)
            if victim_loss:
                self.assertEqual(len(victim_loss), 4, "偷取四维 = 一次施加 = 一个批次")
                self.assertEqual(len(thief_gain), 4, "偷取成功：偷取方获得四维")
                saw_landed = True
            else:
                self.assertEqual(thief_gain, [], "被刚毅挡住：偷取方不获得任何属性")
                saw_blocked = True
            if saw_blocked and saw_landed:
                return
        self.fail("40 个种子内应同时出现偷取成功与被挡两种结果")


class ReportTextTests(unittest.TestCase):
    """战报文案（逐字）。"""

    def _report(self, holder_skill, actions):
        probe = {
            "id": "probe", "name": "probe", "type": "COMMAND", "target": ENEMY,
            "triggers": [{"event": "BATTLE_START", "chance": 1.0, "actions": actions}],
        }
        battle = _versus(["probe"], ["holder"],
                         skills={"holder": holder_skill, "probe": probe})
        battle.run()
        return _report(battle)

    def test_single_state(self) -> None:
        report = self._report(_rigid(1.0), [
            {"type": "state", "state_id": "disarm", "duration": 2, "removable": True, "target": ENEMY},
        ])
        self.assertIn("由于 法正 的刚毅，缴械 对 法正 无效。", report)

    def test_attribute_group_is_one_line(self) -> None:
        report = self._report(_rigid(1.0), [_combat_down()])
        self.assertIn("由于 法正 的刚毅，属性降低 对 法正 无效。", report)
        self.assertEqual(report.count("对 法正 无效。"), 1, "同组四维合并成一行")

    def test_multi_state_group_is_one_line(self) -> None:
        report = self._report(_rigid(1.0), [
            {"type": "state", "state_id": "disarm", "duration": 2, "removable": True,
             "target": ENEMY, "admission_group": "duo"},
            {"type": "state", "state_id": "silence", "duration": 2, "removable": True,
             "target": ENEMY, "admission_group": "duo"},
        ])
        self.assertIn("由于 法正 的刚毅，缴械、计穷 对 法正 无效。", report)
        self.assertEqual(report.count("对 法正 无效。"), 1, "同组只出一行")

    def test_insight_wording(self) -> None:
        report = self._report(_insight(), [
            {"type": "state", "state_id": "disarm", "duration": 2, "removable": True, "target": ENEMY},
        ])
        self.assertIn("由于 法正 的洞察，缴械 对 法正 无效。", report)


if __name__ == "__main__":
    unittest.main()

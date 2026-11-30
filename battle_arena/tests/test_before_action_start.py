# -*- coding:utf-8 -*-
"""行动开始流程 7（before_action_start，v4.66）。

``ENEMY_COMMANDER_BEFORE_ACTION``（敌军主将行动前）从
``on_action_start_states``（到期移除之后、回合开始类战法之前）迁到
``on_before_action_start``（``on_action_start_skills`` 之后、
``UNIT_ACTION_START_HOOKS_SETTLED`` 屏障之前）派发：

- 派发顺序：流程 7 在行动者本人的 ``ACTION_START_SKILLS``（流程 6）
  之后——同一行动内先流程 6、后流程 7；
- v4.62 拦截在流程 7 路径同样生效：伪报未到期时重施被拒
  （已持有施加无效），到期后的重新施加仍合法；
- 伪报存续期间，被伪报主将的行动开始类指挥战法触发器仍被压制
  （v4.56 触发器停发）。

断言全部基于事件历史（战斗结束清场后查不到在场实例）。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle


def _commander(name, skills, speed):
    return {
        "name": name, "position": "COMMANDER", "troops": 50000,
        "attack": 100, "defense": 100, "speed": speed,
        "intelligence": 100, "skills": list(skills),
    }


def _probe_skill(skill_id="start_probe"):
    """行动者本人的行动开始类指挥战法（流程 6 探针）：施加洞察作标记。"""
    return {
        "id": skill_id, "type": "COMMAND", "target": "SELF",
        "triggers": [{
            "event": "ACTION_START_SKILLS", "chance": 1.0,
            "actions": [{
                "type": "state", "state_id": "insight", "target": "SELF",
                "duration": 1, "removable": True,
            }],
        }],
    }


def _strike_skill(skill_id, state_id, *, target, duration):
    """敌方主将行动前（流程 7）触发器：施加指定状态作标记。"""
    return {
        "id": skill_id, "type": "PASSIVE", "target": "SELF",
        "triggers": [{
            "event": "ENEMY_COMMANDER_BEFORE_ACTION", "chance": 1.0,
            "actions": [{
                "type": "state", "state_id": state_id, "target": target,
                "duration": duration, "removable": True,
            }],
        }],
    }


def _battle(strike, probe):
    return build_battle({
        "battle_id": "before-action-start",
        "max_rounds": 2,
        "teams": [
            {"team_id": "A", "generals": [_commander("甲", [strike], speed=100)]},
            {"team_id": "B", "generals": [_commander("乙", [probe], speed=300)]},
        ],
    }, seed=1)


def _applied(battle, state_id, target=None):
    return [
        (idx, e.target_id)
        for idx, e in enumerate(battle.context.event_bus.history)
        if e.event_type.name == "STATE_APPLIED"
        and (e.payload or {}).get("state_id") == state_id
        and (target is None or e.target_id == target)
    ]


def _rejected(battle, state_id, target=None):
    return [
        (idx, e.target_id)
        for idx, e in enumerate(battle.context.event_bus.history)
        if e.event_type.name == "STATE_APPLICATION_REJECTED"
        and (e.payload or {}).get("state_id") == state_id
        and (e.payload or {}).get("reason") == "REAPPLY_ALREADY_HELD"
        and (target is None or e.target_id == target)
    ]


class BeforeActionStartTests(unittest.TestCase):
    def test_dispatch_after_action_start_skills(self) -> None:
        # 流程 6 探针（乙的行动开始指挥战法 → 洞察自身）必须先于流程 7
        # （甲的"敌军主将行动前"触发器 → 洞察自身）。乙速度 300 先行动。
        battle = _battle(
            _strike_skill("flow7_strike", "insight",
                          target="SELF", duration=9),
            _probe_skill(),
        )
        battle.run()
        probe_marks = _applied(battle, "insight", "B1")
        strike_marks = _applied(battle, "insight", "A1")
        self.assertEqual(
            len(probe_marks), 2,
            "乙每回合行动开始各发动一次探针（R2 的洞察已到期，重施加合法）",
        )
        self.assertEqual(
            len(strike_marks), 1,
            "流程 7 每回合各触发一次；洞察已持有（不可叠加），R2 施加无效",
        )
        self.assertLess(
            probe_marks[0][0], strike_marks[0][0],
            "同一行动内：流程 6（ACTION_START_SKILLS）先于流程 7 派发",
        )
        rejects = _rejected(battle, "insight", "A1")
        self.assertEqual(len(rejects), 1, "R2 流程 7 的重施加被 v4.62 拦截")
        self.assertGreater(
            rejects[0][0], probe_marks[1][0],
            "R2 同一行动内：流程 6 探针仍先于流程 7 的无效施加",
        )

    def test_false_report_reapply_rejected_and_suppresses_command(self) -> None:
        # R1 流程 7 甲给乙施加伪报（持续 2 回合）；R2 乙行动开始：
        # 实例未到期 → 流程 7 重施被拒（v4.62 拦截在流程 7 路径生效），
        # 且伪报存续期间乙的行动开始指挥战法触发器停发（v4.56）。
        battle = _battle(
            _strike_skill("flow7_strike", "false_report",
                          target="SINGLE_RANDOM_ENEMY", duration=2),
            _probe_skill(),
        )
        battle.run()
        applied = _applied(battle, "false_report", "B1")
        self.assertEqual(len(applied), 1, "仅 R1 流程 7 首次施加落地")
        probe_marks = _applied(battle, "insight", "B1")
        self.assertEqual(
            len(probe_marks), 1,
            "R1 探针先于伪报施加照常发动；R2 被伪报压制不再发动",
        )
        self.assertLess(
            probe_marks[0][0], applied[0][0],
            "R1 同一行动内：流程 6 探针先于流程 7 的伪报施加",
        )
        rejects = _rejected(battle, "false_report", "B1")
        self.assertEqual(
            len(rejects), 1, "R2 流程 7 重施伪报被拒（已持有，未到期）",
        )


if __name__ == "__main__":
    unittest.main()

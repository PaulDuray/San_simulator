# -*- coding:utf-8 -*-
"""奇兵间道（v4.76，2026-12-02 用户口径：②段 a/b/c 与战法现有缩放一致）。

描述："战斗中，自身发动准备战法时，有75%几率（受武力影响）减少1回合准备时间；
战斗前4回合，主动战法造成的伤害提高30%（受武力影响）；第5回合时，若自身兵力
低于50%，则获得45%倒戈，否则主动战法发动率提升6%，持续到战斗结束。"

口径：
- ②"主动战法造成的伤害提高30%"：2026-12-20 增减伤框架支持按来源战法类型
  （skill_types）过滤后，按真实口径实装——`skill_types: ["ACTIVE"]`，
  只有主动战法伤害吃到加成（此前按谋略伤害提高近似，已废弃）；
- 受武力影响 a=b=1800 / c=1，与 ① prepare_hasten 一致（用户 2026-12-02）；
- 实现 = 战前 `apply_states` 施加 `arena_outgoing_up`，`duration: 4` → 持有者第 5
  回合行动开始时到期（指南 5.4.1 规范写法）。v4.76 修复：此前写在条目顶层
  `states`（解析器只认 `apply_states`），整段从未生效；当时因原生路径不缩放
  `rate` 临时改用触发器，v4.77 补齐框架后写回 `apply_states`。

① prepare_hasten 的行为用例在 tests/test_v434_skill_gaps.py。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "qi_bing_jian_dao"
SCALING = {"attribute": "ATTACK", "a": 1800, "b": 1800, "c": 1}
NUKE = {"id": "a_nuke", "type": "ACTIVE", "activation_chance": 1.0,
        "target": "SINGLE_DETERMINISTIC_ENEMY",
        "damage": {"type": "STRATEGY", "coefficient": 0.5}}


def _entry():
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    skill = json.loads(json.dumps(raw["skill_library"][SKILL_ID]))
    skill["id"] = SKILL_ID
    return skill


def _general(name, **extra):
    general = {
        "name": name, "position": "COMMANDER", "troops": 10000, "attack": 100,
        "defense": 100, "speed": 100, "intelligence": 100,
    }
    general.update(extra)
    return general


def _run(*, attack=100, with_passive=True, max_rounds=6, seed=5):
    holder = _general("持有者", attack=attack, speed=300, carried_skills=["a_nuke"])
    if with_passive:
        holder["inherent_skill"] = SKILL_ID
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry(), "a_nuke": NUKE},
        "teams": [
            {"generals": [holder]},
            {"generals": [_general("敌", attack=1, speed=10)]},
        ],
    })
    battle = build_battle(config, seed=seed)
    history = []
    for event_type in (EventType.STATE_APPLIED, EventType.STATE_EXPIRED):
        battle.context.event_bus.subscribe(
            event_type,
            lambda e: history.append(e)
            if (e.payload or {}).get("state_id") == "arena_outgoing_up" else None,
        )
    damage = []
    battle.context.event_bus.subscribe(
        EventType.DAMAGE_DEALT,
        lambda e: damage.append(e)
        if (e.payload or {}).get("source_skill_id") == "a_nuke" else None,
    )
    battle.run()
    return history, damage


def _rate(event):
    params = (event.payload or {}).get("runtime_params") or {}
    return params.get("rate") if isinstance(params, dict) else params.rate


class QiBingJianDaoEntryTests(unittest.TestCase):
    def test_damage_up_segment_shape(self) -> None:
        entry = _entry()
        # v4.76：顶层死键 states 已删；②段 = 战前 apply_states（指南 5.4.1）
        self.assertNotIn("states", entry)
        self.assertEqual([t["event"] for t in entry["triggers"]], ["ACTION_START_SKILLS"],
                         "②段不再占用触发器")
        state = entry["apply_states"][0]
        self.assertEqual(state["state_id"], "arena_outgoing_up")
        self.assertEqual(state["rate"], 0.3)
        self.assertEqual(state["rate_scaling"], SCALING, "受武力影响 a/b/c 与 ① 一致")
        self.assertEqual(entry["prepare_hasten"]["scaling"], SCALING)
        # 2026-12-20 用户手改数据，期望跟随：按战法类型过滤（主动战法伤害）
        # 取代按谋略伤害近似。
        self.assertEqual(state["skill_types"], ["ACTIVE"], "只对主动战法伤害生效")
        self.assertNotIn("damage_type", state)
        self.assertEqual(state["duration"], 4, "战斗前 4 回合")
        self.assertFalse(state["removable"])

    def test_rate_scales_with_attack(self) -> None:
        # rate = 0.3 × (武力 + 1800) / 1800：武力 100 → 0.3167；武力 2400 → 0.70
        for attack, expected in ((100, 0.3 * 1900 / 1800), (2400, 0.70)):
            with self.subTest(attack=attack):
                history, _damage = _run(attack=attack, max_rounds=1)
                applied = [e for e in history if e.event_type == EventType.STATE_APPLIED]
                self.assertEqual(len(applied), 1)
                self.assertEqual((applied[0].round_no, applied[0].phase), (0, "PRE_BATTLE"),
                                 "战前阶段施加")
                self.assertAlmostEqual(_rate(applied[0]), expected, places=9)

    def test_lasts_four_rounds_only(self) -> None:
        # 持有者第 5 回合行动开始时到期：前 4 回合谋略伤害提高，第 5 回合起与
        # 无被动的对照完全一致。
        history, with_passive = _run()
        expired = [e for e in history if e.event_type == EventType.STATE_EXPIRED]
        self.assertEqual([(e.round_no, e.phase) for e in expired],
                         [(5, "UNIT_ACTION_START")])
        _history, without = _run(with_passive=False)
        boosted = {e.round_no: e.payload["damage"] for e in with_passive}
        baseline = {e.round_no: e.payload["damage"] for e in without}
        self.assertEqual(sorted(boosted), [1, 2, 3, 4, 5, 6])
        for round_no in (1, 2, 3, 4):
            self.assertGreater(boosted[round_no], baseline[round_no],
                               f"第 {round_no} 回合谋略伤害应提高")
        for round_no in (5, 6):
            self.assertEqual(boosted[round_no], baseline[round_no],
                             f"第 {round_no} 回合已到期，不应再提高")


if __name__ == "__main__":
    unittest.main()

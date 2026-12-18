# -*- coding:utf-8 -*-
"""最终减伤有序结算、警戒并入最终减伤、伤害分担拆分（v4.45）。

用户口径（2026-11-24）：
- 先算攻方全部最终增伤；防方最终减伤按（来源战法类型档位，施加先后）逐条
  前进：被动 → 阵法 → 兵种 → 指挥 → 主动/突击，同类型先施加的先算。
- 警戒是最终减伤序列里的一条：走到它时，当前伤害值 ≥ 持有者最大兵力 6%
  才生效并消耗 1 层（每次伤害最多 1 层）；并入最终减伤乘积后被看破穿透。
- 伤害分担也是最终减伤序列里的一条：走到它时按当前伤害值拆出分担比例，
  分担者按非伤害扣兵结算（不吃增减伤）。
- 各条目之间逐条相乘；持续伤害跳伤同样适用（统一口径）。
"""

from __future__ import annotations

import unittest
from math import ceil

from battle_arena import build_battle
from battle_arena.config import parse_config
from sgs_v2.battle_core.events import EventType

XIANG_SKILL = {
    "id": "xiang_bing", "name": "象兵", "type": "TROOP",
    "required_troop_type": "CAVALRY", "special_troop_id": "XIANGBING",
    "target": "FIXED_ALL_TEAM",
    "triggers": [{
        "event": "PRE_BATTLE_SKILL", "chance": 1.0,
        "actions": [{
            "type": "state", "state_id": "xiang_bing",
            "target": "FIXED_ALL_TEAM", "duration": 99, "removable": False,
        }],
    }],
}
XIANG_STATE = {
    "name": "象兵", "side": "buff",
    "effects": [{
        "kind": "damage_deferral", "rate": 0.5, "installments": 3,
        "reduction": 0.2, "barbarian_bonus": 0.1,
    }],
}


def _general(name, position="COMMANDER", **extra):
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
        "carried_skills": [],
    }
    general.update(extra)
    return general


def _state(state_id, **params):
    return {"type": "state", "state_id": state_id, "target": "SELF", **params}


def _pre_battle(skill_id, skill_type, *actions, event="PRE_BATTLE_SKILL"):
    """战前（或指定事件）给自己施加若干状态的探针战法。"""
    return {
        "id": skill_id, "name": skill_id, "type": skill_type, "target": "SELF",
        "triggers": [{"event": event, "chance": 1.0, "actions": list(actions)}],
    }


class _Log:
    """订阅先于 battle.run：收集伤害、警戒消耗、非伤害扣兵与战报备注。"""

    def __init__(self, battle):
        self.damage = []
        self.consumed = []
        self.losses = []
        self.notes = []
        bus = battle.context.event_bus
        bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda e: self.damage.append((
                e.round_no, e.actor_id, e.target_id,
                int(e.payload.get("damage") or 0),
                e.payload.get("source_type"), e.payload.get("source_state_id"),
            )),
        )
        bus.subscribe(
            EventType.STATE_USE_CONSUMED,
            lambda e: self.consumed.append(e.payload.get("state_id")),
        )
        bus.subscribe(
            EventType.DIRECT_TROOP_LOSS,
            lambda e: self.losses.append(
                (e.target_id, int(e.payload.get("actual_loss") or 0))
            ),
        )
        bus.subscribe(
            EventType.BATTLE_NOTE,
            lambda e: self.notes.append(e.payload.get("message") or ""),
        )

    def first_hit(self, target_id="B1", attacker_id="A1"):
        for row in self.damage:
            if row[1] == attacker_id and row[2] == target_id and row[4] == "NORMAL_ATTACK":
                return row[3]
        raise AssertionError(f"没有 {attacker_id} → {target_id} 的普攻伤害")


def _run(config, seed=5):
    battle = build_battle(parse_config(config), seed=seed)
    log = _Log(battle)
    battle.run()
    return battle, log


def _duel(defender_skills, attacker_skills=(), *, seed=5, rounds=1):
    """1v1：A1 甲（先手，普攻）打 B1 乙（携带防守战法）。"""
    striker = _general("甲", speed=300, attack=1000, carried_skills=list(attacker_skills))
    holder = _general("乙", speed=50, carried_skills=list(defender_skills))
    return _run({
        "max_rounds": rounds,
        "teams": [{"generals": [striker]}, {"generals": [holder]}],
    }, seed=seed)


def _hit(defender_skills, attacker_skills=(), **kwargs):
    _battle, log = _duel(defender_skills, attacker_skills, **kwargs)
    return log.first_hit()


class FinalReductionOrderTests(unittest.TestCase):
    def test_plain_final_pool_unchanged(self) -> None:
        base = _hit([])
        self.assertEqual(base, 1871)
        # 指挥来源 50% 降低 × 被动来源 20% 降低 × 被动来源 10% 增加：逐条相乘。
        hit = _hit([
            _pre_battle("cmd_down", "COMMAND",
                        _state("arena_final_incoming_down", rate=0.5, duration=99)),
            _pre_battle("passive", "PASSIVE",
                        _state("arena_final_incoming_down", rate=0.2, duration=99),
                        _state("arena_final_incoming_up", rate=0.1, duration=99)),
        ])
        self.assertEqual(hit, ceil(1871 * 0.5 * 0.8 * 1.1))


class VigilanceInFinalPoolTests(unittest.TestCase):
    """警戒并入最终减伤：阈值看“走到它时的伤害值”，且被看破穿透。"""

    @staticmethod
    def _vigilance(skill_type="COMMAND", uses=5, rate=0.4):
        return _pre_battle("vigilance", skill_type,
                           _state("vigilance", rate=rate, uses=uses, duration=99))

    def test_vigilance_is_pierced_by_reduction_pierce(self) -> None:
        base = _hit([])
        self.assertEqual(_hit([self._vigilance()]), ceil(base * 0.6))
        pierce_all = (_pre_battle("pierce", "PASSIVE",
                                  _state("damage_reduction_pierce", rate=1.0, duration=99)),)
        self.assertEqual(_hit([self._vigilance()], pierce_all), base,
                         "看破 100% 完全穿透警戒")
        pierce_half = (_pre_battle("pierce", "PASSIVE",
                                   _state("damage_reduction_pierce", rate=0.5, duration=99)),)
        # 有效减伤乘数 = 1 − (1 − 0.6) × (1 − 0.5) = 0.8
        self.assertEqual(_hit([self._vigilance()], pierce_half), ceil(base * 0.8))

    def test_threshold_uses_value_at_vigilance_position(self) -> None:
        # 比警戒优先级高的被动减伤 50% 先算：走到警戒时 935.5 ≥ 600 → 生效。
        earlier = _pre_battle("passive_down", "PASSIVE",
                              _state("arena_final_incoming_down", rate=0.5, duration=99))
        _battle, log = _duel([earlier, self._vigilance()])
        self.assertEqual(log.first_hit(), ceil(1871 * 0.5 * 0.6))
        self.assertEqual(log.consumed.count("vigilance"), 1)

    def test_no_trigger_when_earlier_reduction_goes_below_threshold(self) -> None:
        earlier = _pre_battle("passive_down", "PASSIVE",
                              _state("arena_final_incoming_down", rate=0.8, duration=99))
        _battle, log = _duel([earlier, self._vigilance()])
        # 1871 × 20% = 374.2 < 600：警戒不生效、不消耗。
        self.assertEqual(log.first_hit(), ceil(1871 * 0.2))
        self.assertEqual(log.consumed.count("vigilance"), 0)

    def test_type_order_beats_application_order(self) -> None:
        # 被动来源的 80% 减伤在 BATTLE_START 才施加（晚于指挥来源的警戒），
        # 但按类型它排在警戒之前 → 走到警戒时 374.2 < 600，不触发。
        late_passive = _pre_battle(
            "late_passive", "PASSIVE",
            _state("arena_final_incoming_down", rate=0.8, duration=99),
            event="BATTLE_START",
        )
        _battle, log = _duel([self._vigilance(), late_passive])
        self.assertEqual(log.first_hit(), ceil(1871 * 0.2))
        self.assertEqual(log.consumed.count("vigilance"), 0,
                         "被动档先于指挥档，警戒不该触发")

    def test_same_type_orders_by_application(self) -> None:
        down = _state("arena_final_incoming_down", rate=0.8, duration=99)
        vigilance = _state("vigilance", rate=0.4, uses=5, duration=99)
        _battle, first = _duel([_pre_battle("cmd", "COMMAND", vigilance, down)])
        self.assertEqual(first.first_hit(), ceil(1871 * 0.6 * 0.2), "警戒先施加 → 先于减伤生效")
        self.assertEqual(first.consumed.count("vigilance"), 1)
        _battle, second = _duel([_pre_battle("cmd", "COMMAND", down, vigilance)])
        self.assertEqual(second.first_hit(), ceil(1871 * 0.2), "减伤先施加 → 警戒不触发")
        self.assertEqual(second.consumed.count("vigilance"), 0)

    def test_at_most_one_vigilance_layer_per_hit(self) -> None:
        _battle, log = _duel([
            _pre_battle("vigil_a", "COMMAND", _state("vigilance", rate=0.4, uses=1, duration=99)),
            _pre_battle("vigil_b", "COMMAND", _state("vigilance", rate=0.4, uses=1, duration=99)),
        ])
        self.assertEqual(log.first_hit(), ceil(1871 * 0.6))
        self.assertEqual(log.consumed.count("vigilance"), 1)


class DotTickUnifiedRuleTests(unittest.TestCase):
    """持续伤害跳伤：警戒阈值同样看“走到它时的伤害值”。"""

    @staticmethod
    def _burn():
        return {
            "id": "freeze_burn", "type": "PASSIVE", "target": "SINGLE_RANDOM_ENEMY",
            "apply_states": [{
                "state_id": "burn", "continuous_damage_coefficient": 5.0,
                "expires_round": 3,
            }],
        }

    def _ticks(self, defender_skills):
        striker = _general("甲", speed=300, inherent_skill=self._burn())
        battle, log = _run({
            "max_rounds": 2,
            "teams": [
                {"generals": [striker]},
                {"generals": [_general("乙", speed=50, carried_skills=list(defender_skills))]},
            ],
        })
        frozen = next(
            event.payload["runtime_params"]["frozen_damage_basis"]["base_damage_at_application"]
            for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and event.payload.get("state_id") == "burn"
        )
        return frozen, [row[3] for row in log.damage if row[5] == "burn"], log.consumed.count("vigilance")

    def test_tick_uses_value_at_vigilance_position(self) -> None:
        vigilance = _pre_battle("vigilance", "COMMAND",
                                _state("vigilance", rate=0.5, uses=1, duration=99))
        frozen, ticks, consumed = self._ticks([vigilance])
        # v5.13：frozen = 施加时记录的基础伤害；tick 走完整乘区（浮动随
        # 机化）。第 1 跳警戒（50%）生效并消耗唯一 1 层 → 第 2 跳显著更高
        #（减半效应远大于 ±10% 浮动）；消耗计数是警戒触发的直接证据。
        self.assertGreater(frozen, 0)
        self.assertEqual(consumed, 1)
        self.assertEqual(len(ticks), 2)
        self.assertGreater(ticks[1], ticks[0])

        earlier = _pre_battle("passive_down", "PASSIVE",
                              _state("arena_final_incoming_down", rate=0.8, duration=99))
        frozen, ticks, consumed = self._ticks([earlier, vigilance])
        # 被动终段减伤 0.8 把走到警戒时的伤害压到阈值（600）以下 → 不触发
        # 不消耗；两跳相近（同一减伤、浮动 ±10% 内）。
        self.assertGreater(frozen, 0)
        self.assertEqual(consumed, 0, "统一口径：阈值比较按走到警戒时的实时伤害值")
        self.assertAlmostEqual(ticks[0], ticks[1], delta=max(ticks) * 0.15)


class DamageShareOrderTests(unittest.TestCase):
    """伤害分担是最终减伤序列里的一条：分担者 = 施加该状态的单位。"""

    STRIKER = {"generals": [_general("甲", speed=300, attack=1000)]}

    @staticmethod
    def _base_x(skill_type):
        """同种子对照：a 的战法改为给队友施加 0% 最终增伤（给队友上状态的随机数消耗
        与正式用例一致），b 不带战法 → 甲对 b 的第一击就是未被拆分的伤害 x。"""
        a = _general("a", speed=90, troop_type="CAVALRY", inherent_skill=_pre_battle(
            "noop_probe", skill_type,
            {"type": "state", "state_id": "arena_final_incoming_up", "rate": 0.0,
             "target": "SINGLE_ALLY_PRIORITY_NOT_COMMANDER", "duration": 99},
        ))
        b = _general("b", "DEPUTY_1", speed=50, troop_type="CAVALRY")
        _battle, log = _run({"max_rounds": 1, "teams": [{"generals": [a, b]}, DamageShareOrderTests.STRIKER]})
        return log.first_hit("A2", "B1")

    def _run_share(self, skill_type):
        """a（主将）的战法为 b（副将）分担 15%；b 携带象兵。"""
        a = _general("a", speed=90, troop_type="CAVALRY", inherent_skill=_pre_battle(
            "share_probe", skill_type,
            {"type": "state", "state_id": "damage_share", "rate": 0.15,
             "target": "SINGLE_ALLY_PRIORITY_NOT_COMMANDER", "duration": 99,
             "removable": False},
        ))
        b = _general("b", "DEPUTY_1", speed=50, troop_type="CAVALRY", carried_skills=["xiang_bing"])
        return _run({
            "max_rounds": 1,
            "teams": [{"generals": [a, b]}, self.STRIKER],
            "skill_library": {"xiang_bing": XIANG_SKILL},
            "special_states": {"xiang_bing": XIANG_STATE},
        })

    def test_passive_share_comes_before_troop_deferral(self) -> None:
        x = self._base_x("PASSIVE")
        _battle, log = self._run_share("PASSIVE")
        self.assertEqual(log.losses[0], ("A1", ceil(0.15 * x)),
                         "a 的分担 = ceil(x × 15%)，走非伤害扣兵、不吃增减伤")
        self.assertEqual(log.first_hit("A2", "B1"), ceil(x * 0.85 * 0.5),
                         "b 即时扣兵 = x × 85% × 50%")
        self.assertTrue(
            any(f"b 的象兵将 {ceil(x * 0.85 * 0.5)} 点伤害延后结算" in note for note in log.notes),
            "延后部分 = x × 85% × 50%",
        )

    def test_command_share_comes_after_troop_deferral(self) -> None:
        x = self._base_x("COMMAND")
        _battle, log = self._run_share("COMMAND")
        # 象兵（兵种档）先拆一半，分担（指挥档）再按剩余的 15% 拆。
        self.assertEqual(log.losses[0], ("A1", ceil(0.15 * x * 0.5)))
        self.assertEqual(log.first_hit("A2", "B1"), ceil(x * 0.5 * 0.85))
        self.assertTrue(
            any(f"b 的象兵将 {ceil(x * 0.5)} 点伤害延后结算" in note for note in log.notes),
            "延后部分在象兵处定格 = x × 50%，不受之后分担的影响",
        )


if __name__ == "__main__":
    unittest.main()

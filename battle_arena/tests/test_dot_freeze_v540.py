# -*- coding:utf-8 -*-
"""v5.40 持续伤害冻结数值口径（用户 2026-12-29 裁决，逐字口径）。

- 「灼烧、水攻等状态伤害是按照施加状态时双方的属性、兵力、一般增减伤、
  攻方的最终增伤（其他不受战斗进程影响的数据）先算出一个冻结数值，随后
  在状态触发时，再用该冻结数值结合状态持有者的最终减伤算出真正的伤害
  数值。那么会心和奇谋只会在施加状态时判定一次，如果判定成功那么后续
  状态每次触发的伤害都包含会心/奇谋的增伤。同时，如果状态持有者没有
  任何最终减伤，那么其每一次受到的伤害数值都是完全一样的。」
- 随机浮动：持续伤害没有浮动。持有者的一般减伤按施加时的值冻结。
- 虎嗔类受到伤害率提高：只认施加时的层数。
- 立即结算 = 冻结数值 × 剩余持续回合数，再算一次持有者最终减伤
  （警戒等不反复触发）；不额外判定会心/奇谋；护卫、规避、虚弱、抵御
  照常触发，只是伤害计算特殊。
- 护卫转移：冻结数值照搬，最终减伤换成护卫来源的。
- 重施/刷新：按新一次施加重算冻结数值、重判会心。
"""

from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402
from sgs_v2.battle_core.random_system import RandomSystem  # noqa: E402

_SPECIAL = json.loads(
    (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
)["special_states"]

# ---- 探针战法 ----

# 灼烧（谋略、系数 1.0、4 回合）——默认 DOT 探针。
BURN_PROBE = {
    "name": "灼烧探针", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "burn",
         "continuous_damage_coefficient": 1.0,
         "target": "FIXED_ALL_ENEMIES", "duration": 4, "removable": True},
    ]}],
}


def _prebattle_probe(actions_or_states, *, sid="probe", trigger="PRE_BATTLE_SKILL",
                     target="SELF", round_no=None):
    """PRE_BATTLE / ROUND_START 探针：actions_or_states 为 state 动作列表
    （PRE_BATTLE）或任意动作列表（ROUND_START 指定回合）。"""

    if round_no is None:
        return {
            "id": sid, "name": sid, "type": "COMMAND", "target": "SELF",
            "triggers": [{"event": trigger, "chance": 1.0,
                          "actions": list(actions_or_states)}],
        }
    return {
        "id": sid, "name": sid, "type": "COMMAND", "target": "SELF",
        "triggers": [{"event": "ROUND_START", "chance": 1.0,
                      "conditions": {"min_round": round_no,
                                     "max_round": round_no},
                      "actions": list(actions_or_states)}],
    }


def _crit_probe(*, sid="crit_self", chance=1.0, duration=99, round_no=None):
    """会心/奇谋探针（谋略灼烧 → 奇谋）。round_no=None 时战前施加。"""
    state = {"type": "state", "state_id": "strategy_critical",
             "effect_chance": chance, "duration": duration,
             "target": "SELF", "removable": False}
    return _prebattle_probe([state], sid=sid, round_no=round_no)


def _round_start_actions(round_no, actions, *, sid):
    return {
        "id": sid, "name": sid, "type": "COMMAND", "target": "SELF",
        "triggers": [{"event": "ROUND_START", "chance": 1.0,
                      "conditions": {"min_round": round_no,
                                     "max_round": round_no},
                      "actions": list(actions)}],
    }


def _g(name, speed=100, attack=200, defense=200, intelligence=200,
       troops=10000, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": troops}
    base.update(extra)
    return base


def _battle(teams, *, skills=None, rounds=4, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skills or {},
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _events(battle, name):
    return [e for e in battle.context.event_bus.history
            if e.event_type.name == name]


def _state_ticks(battle, state_id="burn", phase=None):
    rows = []
    for e in _events(battle, "DAMAGE_DEALT"):
        payload = e.payload or {}
        if payload.get("source_state_id") != state_id:
            continue
        if phase is not None and battle_round(e) != phase:
            continue
        rows.append(int(payload.get("damage", 0)))
    return rows


def battle_round(event):
    return event.round_no


def _frozen_basis(battle, owner_id, state_id="burn"):
    """从 STATE_APPLIED 事件读施加时冻结的 basis（订阅式快照）。"""
    for event in _events(battle, "STATE_APPLIED"):
        payload = event.payload or {}
        if payload.get("state_id") != state_id or event.target_id != owner_id:
            continue
        basis = (payload.get("runtime_params") or {}).get("frozen_damage_basis")
        if basis is not None:
            return basis
    return None


class _CountingRandom(RandomSystem):
    """包装随机源：逐次计数 randint/random 消耗（委托同一序列）。"""

    def __init__(self, seed=None):
        super().__init__(seed)
        self.calls = 0

    def random(self):
        self.calls += 1
        return super().random()

    def randint(self, a, b):
        self.calls += 1
        return super().randint(a, b)


def _instrument_random(battle, seed):
    """战斗前把随机源换成计数代理，并在事件总线上挂探针——记录关键事件
    发生时刻的随机计数。返回（counter, marks）：marks[(事件名, 标签, 回合)]
    -> 该事件发布时刻的 calls 读数（同键多次取首见）。"""

    counter = _CountingRandom(seed)
    battle.context.random = counter
    marks: dict[tuple, int] = {}
    original_fire = battle.context.event_bus.publish

    def spy(**kwargs):
        event = kwargs.get("event_type")
        payload = kwargs.get("payload") or {}
        name = getattr(event, "name", str(event))
        tag = (
            payload.get("source_state_id")
            or payload.get("state_id")
            or payload.get("source_skill_id")
        )
        key = (name, tag, kwargs.get("round_no"))
        marks.setdefault(key, counter.calls)
        return original_fire(**kwargs)

    battle.context.event_bus.publish = spy
    return counter, marks


class FrozenTickIdentityTests(unittest.TestCase):
    """口径 (1)：减伤不变时连续多回合每跳数值完全相同（无随机浮动）。"""

    def test_ticks_identical_across_rounds(self) -> None:
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["probe_burn"])]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills={"probe_burn": BURN_PROBE}, rounds=4,
        )
        battle.run()
        ticks = _state_ticks(battle)
        self.assertEqual(len(ticks), 4, f"4 回合应逐跳结算：{ticks}")
        self.assertEqual(
            len(set(ticks)), 1,
            f"持有者无最终减伤时每跳数值必须完全一样（无随机浮动）：{ticks}")

    def test_source_outgoing_up_expiry_does_not_change_ticks(self) -> None:
        # 口径 (2a)：施加时已带的攻方增伤在施加后到期——跳伤不变。
        # 手算关系：普通池增伤只放大普通池部分，保底 100 在其后加入：
        # tick = ceil((plain_tick − 保底100) × 1.5 + 保底100)。
        def run(with_buff: bool):
            skills = {"probe_burn": BURN_PROBE}
            carried = ["probe_burn"]
            if with_buff:
                # +50% 造成伤害，战前施加、1 回合后到期（施加时在场）。
                skills["buff_probe"] = _prebattle_probe([
                    {"type": "state", "state_id": "arena_outgoing_up",
                     "rate": 0.5, "duration": 1, "target": "SELF",
                     "removable": False},
                ], sid="buff_probe")
                carried = ["buff_probe", "probe_burn"]
            battle = _battle(
                [
                    {"generals": [_g("A1", speed=90, intelligence=300,
                                     position="COMMANDER",
                                     troop_type="SPEAR",
                                     carried_skills=carried)]},
                    {"generals": [_g("B1", speed=60, position="COMMANDER",
                                     troop_type="SPEAR")]},
                ],
                skills=skills, rounds=3,
            )
            battle.run()
            return _state_ticks(battle)

        plain = run(False)
        buffed = run(True)
        self.assertEqual(len(plain), 3)
        expected = math.ceil((plain[0] - 100) * 1.5 + 100)
        self.assertEqual(
            buffed, [expected] * 3,
            f"每一跳都应按施加时增伤冻结（到期不影响）：{buffed} vs {plain}")

    def test_source_attribute_and_troop_changes_do_not_change_ticks(self) -> None:
        # 口径 (2b)：施加后被降智力 / 损兵——跳伤不变（对照无探针对局）。
        def run(with_probes: bool):
            skills = {"probe_burn": BURN_PROBE}
            carried = ["probe_burn"]
            if with_probes:
                skills["nerf_probe"] = _round_start_actions(2, [
                    # 智力减半 + 自损 3000 兵（不掉队）。
                    {"type": "attribute", "target": "SELF",
                     "attribute": "intelligence", "mode": "percent",
                     "amount": -0.5, "duration": 9},
                    {"type": "damage", "target": "SELF",
                     "damage_type": "STRATEGY", "coefficient": 0.4},
                ], sid="nerf_probe")
                carried = ["probe_burn", "nerf_probe"]
            battle = _battle(
                [
                    {"generals": [_g("A1", speed=90, intelligence=300,
                                     position="COMMANDER",
                                     troop_type="SPEAR",
                                     carried_skills=carried)]},
                    {"generals": [_g("B1", speed=60, position="COMMANDER",
                                     troop_type="SPEAR")]},
                ],
                skills=skills, rounds=3,
            )
            battle.run()
            return _state_ticks(battle)

        plain = run(False)
        nerfed = run(True)
        self.assertEqual(len(plain), len(nerfed))
        for index, (a, b) in enumerate(zip(plain, nerfed)):
            self.assertEqual(
                a, b,
                msg=f"施加后被降智力/损兵不应影响第 {index + 1} 跳："
                    f"{nerfed} vs {plain}")

    def test_crit_state_gained_after_application_does_not_change_ticks(self) -> None:
        # 口径 (3)：施加后才获得奇谋状态——跳伤不变（会心只在施加时判定）。
        def run(with_crit: bool):
            skills = {"probe_burn": BURN_PROBE}
            carried = ["probe_burn"]
            if with_crit:
                skills["crit_r2"] = _crit_probe(sid="crit_r2", round_no=2)
                carried = ["probe_burn", "crit_r2"]
            battle = _battle(
                [
                    {"generals": [_g("A1", speed=90, intelligence=300,
                                     position="COMMANDER",
                                     troop_type="SPEAR",
                                     carried_skills=carried)]},
                    {"generals": [_g("B1", speed=60, position="COMMANDER",
                                     troop_type="SPEAR")]},
                ],
                skills=skills, rounds=3,
            )
            battle.run()
            return _state_ticks(battle)

        plain = run(False)
        crit = run(True)
        self.assertEqual(crit, plain,
                         f"施加后获得的奇谋状态不应影响跳伤：{crit} vs {plain}")

    def test_crit_state_at_application_bakes_into_frozen_value(self) -> None:
        # 口径（对照）：施加时已带 100% 奇谋 → 冻结数值含会心增伤，之后
        # 会心状态消失也不变（每跳一致且为无会心对照的 2 倍）。
        def run(with_crit: bool):
            skills = {"probe_burn": BURN_PROBE}
            carried = ["probe_burn"]
            if with_crit:
                # 战前施加、1 回合后到期：施加时在场，第 2 跳起消失。
                skills["crit_pre"] = _crit_probe(sid="crit_pre", duration=1)
                carried = ["crit_pre", "probe_burn"]
            battle = _battle(
                [
                    {"generals": [_g("A1", speed=90, intelligence=300,
                                     position="COMMANDER",
                                     troop_type="SPEAR",
                                     carried_skills=carried)]},
                    {"generals": [_g("B1", speed=60, position="COMMANDER",
                                     troop_type="SPEAR")]},
                ],
                skills=skills, rounds=3,
            )
            battle.run()
            basis = _frozen_basis(battle, "B1")
            return _state_ticks(battle), basis

        plain_ticks, _ = run(False)
        crit_ticks, crit_basis = run(True)
        self.assertTrue(crit_basis["critical_at_application"],
                        "施加时应判定会心并写入冻结 basis")
        self.assertEqual(crit_basis["critical_state_id_at_application"],
                         "strategy_critical")
        self.assertEqual(len(set(crit_ticks)), 1,
                         f"会心状态到期后跳伤仍应不变：{crit_ticks}")
        # 会心增伤并入普通池（保底在其后）：tick = ceil((plain−100)×2+100)。
        expected = math.ceil((plain_ticks[0] - 100) * 2.0 + 100)
        self.assertEqual(
            crit_ticks, [expected] * 3,
            f"施加时奇谋增伤应烤进冻结数值：{crit_ticks} vs {plain_ticks}")


class WeaknessAtApplicationTests(unittest.TestCase):
    """口径 (4)：施加时不判定虚弱；之后每跳按施加者当前虚弱判定归零。"""

    def _run(self, *, weak_from_start: bool):
        skills = {"probe_burn": BURN_PROBE}
        carried = ["probe_burn"]
        if weak_from_start:
            skills["weak_pre"] = _prebattle_probe([
                {"type": "state", "state_id": "weakness", "duration": 99,
                 "target": "SELF", "removable": False},
            ], sid="weak_pre")
            carried = ["weak_pre", "probe_burn"]
        else:
            skills["weak_r2"] = _round_start_actions(2, [
                {"type": "state", "state_id": "weakness", "duration": 99,
                 "target": "SELF", "removable": False},
            ], sid="weak_r2")
            carried = ["probe_burn", "weak_r2"]
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=carried)]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills=skills, rounds=3,
        )
        battle.run()
        return battle

    def test_weakness_at_application_freezes_normal_value_then_zeroes(self) -> None:
        # 施加时施加者已虚弱：冻结数值与未虚弱对照完全一致（施加不判定
        # 虚弱），但之后每一跳都被虚弱归零。
        plain = self._run(weak_from_start=False)
        weak = self._run(weak_from_start=True)
        plain_basis = _frozen_basis(plain, "B1")
        weak_basis = _frozen_basis(weak, "B1")
        self.assertIsNotNone(plain_basis["tick_damage_at_application"])
        self.assertEqual(
            weak_basis["tick_damage_at_application"],
            plain_basis["tick_damage_at_application"],
            "施加时处于虚弱不应改变冻结数值（施加不判定虚弱）")
        ticks = _state_ticks(weak)
        self.assertEqual(len(ticks), 3)
        self.assertTrue(all(t == 0 for t in ticks),
                        f"施加者持续虚弱：每一跳都应归零：{ticks}")
        plain_ticks = _state_ticks(plain)
        self.assertEqual(len(plain_ticks), 3)
        self.assertGreater(plain_ticks[0], 0,
                           f"对照（虚弱第 2 回合才上）第 1 跳应正常：{plain_ticks}")
        self.assertEqual(plain_ticks[1], 0, f"对照第 2 跳起归零：{plain_ticks}")
        self.assertEqual(plain_ticks[2], 0, f"对照第 3 跳仍归零：{plain_ticks}")

    def test_weakness_gained_after_application_zeroes_later_ticks(self) -> None:
        # 施加后才被虚弱：之前的跳正常，之后的跳逐跳判定归零。
        battle = self._run(weak_from_start=False)
        ticks = _state_ticks(battle)
        self.assertEqual(len(ticks), 3)
        self.assertGreater(ticks[0], 0, f"第 1 跳不应被虚弱归零：{ticks}")
        self.assertEqual(ticks[1], 0, f"第 2 跳起施加者已虚弱：{ticks}")
        self.assertEqual(ticks[2], 0, f"第 3 跳施加者仍虚弱：{ticks}")


class HolderSideTests(unittest.TestCase):
    """口径 (5)：持有者一般减伤冻结、最终减伤实时、警戒逐跳触发。"""

    def _battle_with(self, extra_state=None, *, round_no=None, sid="provider",
                     holder_speed=60):
        """持有者（B1）带状态提供者探针 + A1 施加灼烧。extra_state 为
        state 动作键值；round_no=None 战前施加，否则指定回合施加。
        holder_speed：B1 速度（战前施加顺序按速度——需要「提供者先于灼烧
        施加」时把持有者调快）。"""
        skills = {"probe_burn": BURN_PROBE}
        b_carried = []
        if extra_state is not None:
            entry = dict(extra_state)
            entry.setdefault("target", "SELF")
            if round_no is None:
                skills[sid] = _prebattle_probe(
                    [{"type": "state", **entry}], sid=sid)
            else:
                skills[sid] = _round_start_actions(
                    round_no, [{"type": "state", **entry}], sid=sid)
            b_carried = [sid]
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["probe_burn"])]},
                {"generals": [_g("B1", speed=holder_speed, position="COMMANDER",
                                 troop_type="SPEAR",
                                 carried_skills=b_carried)]},
            ],
            skills=skills, rounds=3,
        )
        battle.run()
        return battle

    def test_holder_ordinary_reduction_gained_later_does_not_change(self) -> None:
        # 一般减伤（arena_incoming_down）施加后获得——不影响已施加状态。
        plain = self._battle_with()
        late = self._battle_with(
            {"state_id": "arena_incoming_down", "rate": 0.5,
             "duration": 9, "removable": False},
            round_no=2, sid="late_down",
        )
        plain_ticks = _state_ticks(plain)
        late_ticks = _state_ticks(late)
        self.assertEqual(len(late_ticks), 3)
        for index, (a, b) in enumerate(zip(plain_ticks, late_ticks)):
            self.assertEqual(
                a, b,
                msg=f"施加后持有者获得一般减伤不应影响第 {index + 1} 跳："
                    f"{late_ticks} vs {plain_ticks}")

    def test_holder_ordinary_reduction_at_application_is_frozen(self) -> None:
        # 一般减伤在施加时在场——烤进冻结数值（普通池内 ×0.5，保底在后），
        # 之后的失去/变化不影响（对照：施加后再消失，跳伤保持冻结值）。
        # 持有者调快（速度 200）：战前施加按速度排序，保证提供者先于灼烧。
        with_down = self._battle_with(
            {"state_id": "arena_incoming_down", "rate": 0.5,
             "duration": 1, "removable": False},
            sid="pre_down", holder_speed=200,
        )
        plain = self._battle_with(holder_speed=200)
        ticks = _state_ticks(with_down)
        plain_ticks = _state_ticks(plain)
        self.assertEqual(len(set(ticks)), 1,
                         f"一般减伤消失后跳伤仍应不变（已冻结）：{ticks}")
        expected = math.ceil((plain_ticks[0] - 100) * 0.5 + 100)
        self.assertEqual(
            ticks, [expected] * 3,
            msg=f"施加时一般减伤应烤进冻结数值（池内 ×0.5）：{ticks} vs {plain_ticks}")

    def test_holder_final_reduction_is_live_and_recovers(self) -> None:
        # 最终减伤实时：R2 获得 arena_final_incoming_down（1 回合）→
        # R2 跳减半（最终减伤乘整个冻结数值）；R3 状态消失 → 恢复全额。
        battle = self._battle_with(
            {"state_id": "arena_final_incoming_down", "rate": 0.5,
             "duration": 1, "removable": False},
            round_no=2, sid="late_final",
        )
        plain = self._battle_with()
        ticks = _state_ticks(battle)
        plain_ticks = _state_ticks(plain)
        self.assertEqual(len(ticks), 3)
        self.assertEqual(ticks[0], plain_ticks[0],
                         msg=f"R1 无最终减伤：应与对照一致：{ticks} vs {plain_ticks}")
        self.assertEqual(ticks[1], math.ceil(plain_ticks[1] * 0.5),
                         msg=f"R2 持有者最终减伤应实时生效（×0.5）：{ticks} vs {plain_ticks}")
        self.assertEqual(ticks[2], plain_ticks[2],
                         msg=f"R3 最终减伤消失应恢复：{ticks} vs {plain_ticks}")

    def test_vigilance_consumes_per_tick(self) -> None:
        # 警戒层在跳伤时正常触发：每跳生效即消耗 1 层（2 层 → 前两跳
        # 减半、第三跳恢复全额），消耗事件各 1 次。最终减伤阶段整体乘 0.5。
        skills = {"probe_burn": BURN_PROBE}
        skills["vigil_probe"] = _prebattle_probe([
            {"type": "state", "state_id": "vigilance", "rate": 0.5,
             "uses": 2, "duration": 9, "target": "SELF", "removable": False},
        ], sid="vigil_probe")
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["probe_burn"])]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR",
                                 carried_skills=["vigil_probe"])]},
            ],
            skills=skills, rounds=3,
        )
        battle.run()
        ticks = _state_ticks(battle)
        self.assertEqual(len(ticks), 3)
        plain = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["probe_burn"])]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills={"probe_burn": BURN_PROBE}, rounds=3,
        )
        plain.run()
        plain_ticks = _state_ticks(plain)
        self.assertEqual(ticks[0], math.ceil(plain_ticks[0] * 0.5),
                         msg=f"第 1 跳警戒应生效（×0.5）：{ticks} vs {plain_ticks}")
        self.assertEqual(ticks[1], math.ceil(plain_ticks[1] * 0.5),
                         msg=f"第 2 跳警戒应生效（×0.5）：{ticks} vs {plain_ticks}")
        self.assertEqual(ticks[2], plain_ticks[2],
                         msg=f"第 3 跳警戒已耗尽应恢复：{ticks} vs {plain_ticks}")
        consumed = [
            e for e in _events(battle, "STATE_USE_CONSUMED")
            if (e.payload or {}).get("state_id") == "vigilance"
        ]
        self.assertEqual(len(consumed), 2,
                         f"警戒应逐跳各消耗 1 层（共 2 次）：{len(consumed)}")


class HuChenFreezeTests(unittest.TestCase):
    """口径 (6)：虎嗔 damage_rate_taken_up 只认施加时层数。"""

    HU_CHEN_PROBE = {
        "id": "hu_chen_probe", "name": "虎嗔探针", "type": "COMMAND",
        "target": "SINGLE_RANDOM_ENEMY",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                      "actions": [{"type": "state", "state_id": "hu_chen",
                                   "duration": 99, "stack_mode": "instance",
                                   "max_stacks": 3, "removable": True,
                                   "target": "SINGLE_RANDOM_ENEMY"}]}],
    }

    def _run(self, *, pre_layers: int, r2_layers: int = 0):
        skills = {"probe_burn": BURN_PROBE}
        a_carried = ["probe_burn"]
        if pre_layers:
            skills["pre_hu"] = {
                "id": "pre_hu", "name": "pre_hu", "type": "COMMAND",
                "target": "SINGLE_RANDOM_ENEMY",
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [
                                  {"type": "repeat", "min": pre_layers,
                                   "max": pre_layers,
                                   "actions": [{"type": "state",
                                                "state_id": "hu_chen",
                                                "duration": 99,
                                                "stack_mode": "instance",
                                                "max_stacks": 3,
                                                "removable": True,
                                                "target": "SINGLE_RANDOM_ENEMY"}]}]}],
            }
            a_carried = ["pre_hu", "probe_burn"]
        b_carried = []
        if r2_layers:
            # R2 叠层探针挂在 A2（副将），避免超出携带战法槽上限。
            skills["r2_hu"] = {
                "id": "r2_hu", "name": "r2_hu", "type": "COMMAND",
                "target": "SINGLE_RANDOM_ENEMY",
                "triggers": [{"event": "ROUND_START", "chance": 1.0,
                              "conditions": {"min_round": 2, "max_round": 2},
                              "actions": [
                                  {"type": "repeat", "min": r2_layers,
                                   "max": r2_layers,
                                   "actions": [{"type": "state",
                                                "state_id": "hu_chen",
                                                "duration": 99,
                                                "stack_mode": "instance",
                                                "max_stacks": 3,
                                                "removable": True,
                                                "target": "SINGLE_RANDOM_ENEMY"}]}]}],
            }
            b_carried = []
        battle = _battle(
            [
                {"generals": [
                    _g("A1", speed=90, intelligence=300,
                       position="COMMANDER", troop_type="SPEAR",
                       carried_skills=a_carried),
                    *([_g("A2", speed=80, position="DEPUTY_1",
                          troop_type="SPEAR",
                          carried_skills=["r2_hu"])] if r2_layers else []),
                ]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR",
                                 carried_skills=b_carried)]},
            ],
            skills=skills, rounds=3,
        )
        battle.run()
        return _state_ticks(battle)

    def test_rate_taken_up_frozen_at_application_layers(self) -> None:
        plain = self._run(pre_layers=0)
        layered = self._run(pre_layers=2)
        self.assertEqual(len(plain), 3)
        # 施加时 2 层（每层 +0.3）→ 系数 1.0 + 0.6 = 1.6 倍烤进冻结数值；
        # 之后的层数变化不影响任何一跳。
        for index, (a, b) in enumerate(zip(plain, layered)):
            self.assertAlmostEqual(
                b / a, 1.6, delta=0.03,
                msg=f"第 {index + 1} 跳应按施加时 2 层虎嗔（×1.6）冻结："
                    f"{layered} vs {plain}")

    def test_layers_gained_after_application_do_not_scale(self) -> None:
        base = self._run(pre_layers=2, r2_layers=0)
        stacked = self._run(pre_layers=2, r2_layers=2)
        self.assertEqual(base, stacked,
                         f"施加后叠层不应改变跳伤（只认施加时层数）：{stacked} vs {base}")


class SettleDotFreezeTests(unittest.TestCase):
    """口径 (7)：立即结算 = 冻结数值 × 剩余跳数，最终减伤只算一次。"""

    SETTLE_PROBE = {
        "id": "settle_probe", "name": "结算探针", "type": "COMMAND",
        "target": "SELF",
        "triggers": [{"event": "ROUND_START", "chance": 1.0,
                      "conditions": {"min_round": 1, "max_round": 1},
                      "actions": [{"type": "settle_dot", "state_id": "burn",
                                   "target": "SINGLE_DETERMINISTIC_ENEMY"}]}],
    }

    def _run(self, *, vigilance: bool, crit_later: bool = False,
             seed: int = 7):
        skills = {"probe_burn": BURN_PROBE, "settle_probe": self.SETTLE_PROBE}
        a_carried = ["probe_burn"]
        if crit_later:
            skills["crit_r1"] = _crit_probe(sid="crit_r1", round_no=1)
            a_carried = ["probe_burn", "crit_r1"]
        b_carried = []
        if vigilance:
            skills["vigil_probe"] = _prebattle_probe([
                {"type": "state", "state_id": "vigilance", "rate": 0.5,
                 "uses": 1, "duration": 9, "target": "SELF",
                 "removable": False},
            ], sid="vigil_probe")
            b_carried = ["vigil_probe"]
        battle = _battle(
            [
                {"generals": [
                    _g("A1", speed=90, intelligence=300, position="COMMANDER",
                       troop_type="SPEAR", carried_skills=a_carried),
                    _g("A2", speed=80, position="DEPUTY_1",
                       troop_type="SPEAR", carried_skills=["settle_probe"]),
                ]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR", carried_skills=b_carried)]},
            ],
            skills=skills, rounds=2, seed=seed,
        )
        counter, marks = _instrument_random(battle, seed)
        battle.run()
        return battle, marks

    @staticmethod
    def _settle_damage(battle):
        """立即结算那一笔（ROUND_START 阶段、第 1 回合、灼烧来源）。"""
        return [
            int((e.payload or {}).get("damage", 0))
            for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_state_id") == "burn"
            and e.round_no == 1
            and getattr(e, "phase", None) == "ROUND_START"
        ]

    def test_settle_is_frozen_tick_times_remaining(self) -> None:
        battle, _marks = self._run(vigilance=False)
        basis = _frozen_basis(battle, "B1")
        tick = basis["tick_damage_at_application"]
        settle_rows = self._settle_damage(battle)
        self.assertEqual(len(settle_rows), 1,
                         f"第 1 回合 ROUND_START 应结算一笔（剩余 4 跳）：{settle_rows}")
        self.assertEqual(
            settle_rows[0], math.ceil(tick * 4),
            f"立即结算 = 冻结数值 × 剩余 4 跳（无最终减伤）："
            f"damage={settle_rows[0]} tick={tick}")

    def test_settle_consumes_vigilance_once(self) -> None:
        # 持有者带 1 层警戒（50%）：最终减伤只算一次——只消耗 1 层，
        # 伤害 = ceil(冻结 × 4 × 0.5)。
        battle, _marks = self._run(vigilance=True)
        basis = _frozen_basis(battle, "B1")
        tick = basis["tick_damage_at_application"]
        settle_rows = self._settle_damage(battle)
        self.assertEqual(len(settle_rows), 1)
        self.assertEqual(
            settle_rows[0], math.ceil(tick * 4 * 0.5),
            f"立即结算过一次警戒（×0.5）：damage={settle_rows[0]} tick={tick}")
        consumed = [
            e for e in _events(battle, "STATE_USE_CONSUMED")
            if (e.payload or {}).get("state_id") == "vigilance"
        ]
        self.assertEqual(len(consumed), 1,
                         f"警戒只应消耗 1 层（不按跳数反复触发）：{len(consumed)}")

    def test_settle_does_not_roll_crit_random_stream(self) -> None:
        # 施加者带会心状态（施加后才获得，冻结结果为不会心）：立即结算
        # 不掷会心——从 ROUND_STARTED 到结算伤害事件之间随机消耗为 0，
        # 数值也与无会心对照一致。
        plain, plain_marks = self._run(vigilance=False, crit_later=False)
        crit, crit_marks = self._run(vigilance=False, crit_later=True)
        self.assertEqual(
            self._settle_damage(plain), self._settle_damage(crit),
            "施加后获得的会心状态不应影响立即结算数值")
        for marks in (plain_marks, crit_marks):
            at_round = marks.get(("ROUND_STARTED", None, 1))
            at_settle = marks.get(("DAMAGE_DEALT", "burn", 1))
            self.assertIsNotNone(at_round)
            self.assertIsNotNone(at_settle)
            self.assertEqual(
                at_settle, at_round,
                "结算窗口内不应消耗任何随机数（不掷会心、无浮动）")


class EscortFreezeTests(unittest.TestCase):
    """口径 (8)：护卫转移——冻结数值照搬，最终减伤换成护卫来源的。"""

    def test_transfer_keeps_frozen_value_and_escort_final_reduction(self) -> None:
        # 灼烧只对敌主将 B1 施加（SINGLE_ENEMY_COMMANDER），B1 的跳伤被
        # 护卫者 B2 转移：冻结数值照搬（不按 B2 防御 5000 重算），最终
        # 减伤换成 B2 的（arena_final_incoming_down 50%）。
        burn_commander = dict(BURN_PROBE)
        burn_commander["triggers"] = [
            {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                {"type": "state", "state_id": "burn",
                 "continuous_damage_coefficient": 1.0,
                 "target": "SINGLE_ENEMY_COMMANDER", "duration": 4,
                 "removable": True},
            ]},
        ]
        skills = {
            "probe_burn": burn_commander,
            "escort_caster": {
                "name": "护卫施加", "type": "COMMAND", "target": "SELF",
                "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                              "actions": [
                                  {"type": "state", "state_id": "escort",
                                   "target": "FIXED_ALL_ALLIES",
                                   "duration": 5, "removable": True}]}],
            },
            "final_down": _prebattle_probe([
                {"type": "state", "state_id": "arena_final_incoming_down",
                 "rate": 0.5, "duration": 9, "target": "SELF",
                 "removable": False},
            ], sid="final_down"),
        }
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["probe_burn"])]},
                {"generals": [
                    _g("B1", speed=60, position="COMMANDER",
                       troop_type="SPEAR"),
                    _g("B2", speed=50, defense=5000, intelligence=100,
                       position="DEPUTY_1", troop_type="SPEAR",
                       carried_skills=["escort_caster", "final_down"]),
                ]},
            ],
            skills=skills, rounds=2,
        )
        battle.run()
        basis = _frozen_basis(battle, "B1")
        tick = basis["tick_damage_at_application"]
        transferred = [
            int((e.payload or {}).get("damage", 0))
            for e in _events(battle, "DAMAGE_DEALT")
            if (e.payload or {}).get("source_state_id") == "burn"
            and e.target_id == "B2"
        ]
        self.assertTrue(transferred, "灼烧跳伤应被护卫转移给 B2")
        for damage in transferred:
            self.assertEqual(
                damage, math.ceil(tick * 0.5),
                f"转移伤害 = 冻结数值照搬 × 护卫者最终减伤 0.5"
                f"（不按 B2 防御重算）：damage={damage} tick={tick}")


class RefreshTests(unittest.TestCase):
    """口径 (9)：重施/刷新按新一次施加重算冻结数值、重判会心。"""

    def _run(self, *, crit_at_refresh: bool):
        skills = {"probe_burn": BURN_PROBE}
        skills["refresh_r2"] = _round_start_actions(2, [
            # 施加者（A1）智力 +1000（此后一直在场），随后重施灼烧 →
            # 走 refresh（来源仍是 A1）。
            {"type": "attribute", "target": "SELF",
             "attribute": "intelligence", "amount": 1000, "duration": 9},
            {"type": "state", "state_id": "burn",
             "continuous_damage_coefficient": 1.0,
             "target": "FIXED_ALL_ENEMIES", "duration": 3,
             "removable": True},
        ], sid="refresh_r2")
        b_carried = []
        if crit_at_refresh:
            # 会心在 R1（刷新之前）由 A2 施加给全体友军（含 A1）：刷新
            # 重判时 A1 已带 100% 奇谋。
            skills["crit_r1"] = {
                "id": "crit_r1", "name": "crit_r1", "type": "COMMAND",
                "target": "SELF",
                "triggers": [{"event": "ROUND_START", "chance": 1.0,
                              "conditions": {"min_round": 1, "max_round": 1},
                              "actions": [
                                  {"type": "state",
                                   "state_id": "strategy_critical",
                                   "effect_chance": 1.0, "duration": 99,
                                   "target": "FIXED_ALL_ALLIES",
                                   "removable": False}]}],
            }
            b_carried = ["crit_r1"]
        battle = _battle(
            [
                {"generals": [
                    _g("A1", speed=90, intelligence=300,
                       position="COMMANDER", troop_type="SPEAR",
                       carried_skills=["probe_burn", "refresh_r2"]),
                    _g("A2", speed=80, position="DEPUTY_1",
                       troop_type="SPEAR", carried_skills=b_carried),
                ]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR", troops=50000)]},
            ],
            skills=skills, rounds=3,
        )
        battle.run()
        refreshed_basis = None
        for event in _events(battle, "STATE_REFRESHED"):
            basis = ((event.payload or {}).get("runtime_params") or {}).get(
                "frozen_damage_basis")
            if basis is not None:
                refreshed_basis = basis
        return _state_ticks(battle), refreshed_basis

    def test_refresh_recomputes_frozen_value(self) -> None:
        ticks, refreshed = self._run(crit_at_refresh=False)
        self.assertEqual(len(ticks), 3)
        # R1 仍是首施冻结的旧值；刷新发生在 R2 的 ROUND_START（先于 R2
        # 跳伤）→ R2 起用刷新后的新冻结值（智力 +1000 → 明显高于旧值），
        # 且每跳一致。
        self.assertGreater(
            ticks[1], ticks[0] * 1.3,
            f"刷新应按施加者当前属性重算冻结数值：{ticks}")
        self.assertEqual(ticks[1], ticks[2],
                         f"刷新后每跳应保持新冻结值：{ticks}")
        self.assertIsNotNone(refreshed)
        self.assertIsNotNone(refreshed.get("tick_damage_at_application"))

    def test_refresh_rerolls_critical(self) -> None:
        # 会心在施加（首施）后才获得 → 首施冻结不含会心；刷新时重新判定
        # → 刷新后的冻结数值含会心。会心并入普通池（保底在后）：
        # crit = ceil((plain − 100) × 2 + 100)。
        plain_ticks, plain_basis = self._run(crit_at_refresh=False)
        crit_ticks, crit_basis = self._run(crit_at_refresh=True)
        self.assertFalse(plain_basis.get("critical_at_application"))
        self.assertTrue(
            crit_basis.get("critical_at_application"),
            "刷新时应重新判定会心并写入新冻结 basis")
        expected = math.ceil((plain_ticks[2] - 100) * 2.0 + 100)
        self.assertEqual(
            crit_ticks[2], expected,
            msg=f"刷新重判会心应烤进新冻结数值：{crit_ticks} vs {plain_ticks}")


class RandomStreamTests(unittest.TestCase):
    """口径 (10)：施加时恰好多消耗一次会心掷点；每跳零随机消耗。"""

    def _run(self, *, crit_before: bool, seed: int = 7):
        skills = {"probe_burn": BURN_PROBE}
        carried = ["probe_burn"]
        if crit_before:
            # 50% 奇谋（概率在 (0,1)：判定恰消耗一掷）、战前施加、先于灼烧。
            skills["crit_pre"] = _crit_probe(sid="crit_pre", chance=0.5,
                                             duration=99)
            carried = ["crit_pre", "probe_burn"]
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=carried)]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills=skills, rounds=2, seed=seed,
        )
        counter, marks = _instrument_random(battle, seed)
        battle.run()
        return marks

    def test_application_consumes_exactly_one_extra_roll(self) -> None:
        plain = self._run(crit_before=False)
        crit = self._run(crit_before=True)
        at_apply_plain = plain.get(("STATE_APPLIED", "burn", 0))
        at_apply_crit = crit.get(("STATE_APPLIED", "burn", 0))
        self.assertIsNotNone(at_apply_plain)
        self.assertIsNotNone(at_apply_crit)
        self.assertEqual(
            at_apply_crit - at_apply_plain, 1,
            f"施加时带 50% 会心状态应恰好多消耗一次掷点："
            f"{at_apply_crit} vs {at_apply_plain}")

    def test_tick_consumes_zero_randoms(self) -> None:
        # 施加者带 100% 奇谋（施加时判定、烤进冻结数值），持有者无规避/
        # 免疫：伤害流程内零随机消耗（旧口径每跳掷会心 + 浮动两次）。
        # （行动开始 → 跳伤之间可能隔着普攻等其他随机消耗，故对照
        # BEFORE_DAMAGE（burn）与 DAMAGE_DEALT（burn）两点。）
        skills = {"probe_burn": BURN_PROBE,
                  "crit_pre100": _crit_probe(sid="crit_pre100", chance=1.0)}
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["crit_pre100", "probe_burn"])]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills=skills, rounds=1,
        )
        counter, marks = _instrument_random(battle, 7)
        battle.run()
        at_before = marks.get(("BEFORE_DAMAGE", "burn", 1))
        at_tick = marks.get(("DAMAGE_DEALT", "burn", 1))
        self.assertIsNotNone(at_before)
        self.assertIsNotNone(at_tick)
        self.assertEqual(
            at_tick, at_before,
            f"跳伤流程内不应消耗任何随机数（不掷会心/浮动）：{marks}")


class HandAnchorTests(unittest.TestCase):
    """口径 (11)：手算锚点——无增减伤、无会心的简单阵容逐值对照。

    阵容：A1（智力 300、兵力 10000、等级 50）战前给 B1（智力 100、
    兵力 10000、等级 50）施加灼烧（谋略、系数 1.0、无任何增减伤/状态）。

    手算（施加时）：
        等级系数 = (50 − 20) / 50 + 1 = 1.6
        属性伤害 = 300 × 1.6 − 100 × 1.6 = 320
        兵力伤害 = ceil((log2(10000) − 9) × 100) = ceil(428.771…) = 429
        基础公式 = ceil(320 + 429) = 749
        普通池（双方无增减伤、不会心）= 749 × (1+0) × (1−0) = 749
        进阶（0 阶）×1.0；保底 = min(100, ceil(10000/50)) = 100
        original = ceil(749 × 1.0 + 100) = 849
        系数 1.0 + 虎嗔 0 = 849；addition 0
        士气 100 → ×1.0；兵种克制（同为空/同兵种）×1.0
        arith = ceil(849) = 849
        攻方最终增减伤：无 → ×1.0
        冻结数值 tick = 849.0
    每跳：持有者无最终减伤 → ceil(849 × 1.0) = 849，逐跳相同。
    """

    def test_frozen_value_matches_hand_computation(self) -> None:
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER",
                                 carried_skills=["probe_burn"])]},
                {"generals": [_g("B1", speed=60, intelligence=100,
                                 position="COMMANDER")]},
            ],
            skills={"probe_burn": BURN_PROBE}, rounds=3,
        )
        battle.run()
        basis = _frozen_basis(battle, "B1")
        self.assertIsNotNone(basis)
        self.assertAlmostEqual(
            basis["tick_damage_at_application"], 849.0, delta=0.01,
            msg=f"冻结数值应等于手算值 849：{basis['tick_damage_at_application']}")
        self.assertAlmostEqual(
            basis["base_damage_at_application"], 749.0, delta=0.01,
            msg=f"基础值应等于手算值 749：{basis['base_damage_at_application']}")
        ticks = _state_ticks(battle)
        self.assertEqual(ticks, [849, 849, 849],
                         f"每跳应等于 ceil(849 × 1.0) = 849：{ticks}")


class DeadSourceTests(unittest.TestCase):
    """口径 (12)：施加者阵亡后跳伤照常，且仍带施加时的会心结果。"""

    def test_dead_source_keeps_ticking_with_frozen_crit(self) -> None:
        suicide_burn = {
            "name": "自尽灼烧", "type": "COMMAND", "target": "SELF",
            "triggers": [
                {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": "burn",
                     "continuous_damage_coefficient": 1.0,
                     "target": "FIXED_ALL_ENEMIES", "duration": 4,
                     "removable": True},
                ]},
                {"event": "ROUND_START", "chance": 1.0,
                 "conditions": {"min_round": 1, "max_round": 1},
                 "actions": [{"type": "damage", "target": "SELF",
                              "damage_type": "WEAPON",
                              "coefficient": 99}]},
            ],
        }

        def run(with_crit: bool):
            skills = {"suicide_burn": suicide_burn}
            carried = ["suicide_burn"]
            if with_crit:
                skills["crit_pre"] = _crit_probe(sid="crit_pre", chance=1.0)
                carried = ["crit_pre", "suicide_burn"]
            battle = _battle(
                [
                    {"generals": [
                        _g("A1", speed=90, position="COMMANDER",
                           troop_type="SPEAR"),
                        _g("A2", speed=80, intelligence=300,
                           position="DEPUTY_1", troop_type="SPEAR",
                           carried_skills=carried),
                    ]},
                    {"generals": [_g("B1", speed=60, position="COMMANDER",
                                     troop_type="SPEAR")]},
                ],
                skills=skills, rounds=3,
            )
            battle.run()
            return battle

        plain = run(False)
        crit = run(True)
        self.assertEqual(plain.context.units["A2"].troops, 0, "A2 应已自尽")
        self.assertEqual(crit.context.units["A2"].troops, 0, "A2 应已自尽")
        plain_ticks = _state_ticks(plain)
        crit_ticks = _state_ticks(crit)
        self.assertEqual(len(plain_ticks), 3, f"阵亡后仍应逐跳结算：{plain_ticks}")
        self.assertEqual(len(set(plain_ticks)), 1, f"阵亡后每跳不变：{plain_ticks}")
        self.assertEqual(len(set(crit_ticks)), 1, f"阵亡后每跳不变：{crit_ticks}")
        # 会心增伤并入普通池（保底在后）：crit = ceil((plain − 100) × 2 + 100)。
        expected = math.ceil((plain_ticks[0] - 100) * 2.0 + 100)
        self.assertEqual(
            crit_ticks, [expected] * 3,
            msg=f"阵亡施加者的跳伤仍应带施加时判定的会心："
                f"{crit_ticks} vs {plain_ticks}")


class FengXiaoRequirementTests(unittest.TestCase):
    """口径 (13)：requirement: continuous 的一般减伤在施加时计入。

    锋啸口径：arena_incoming_down 带 requirement: continuous 只对持续性
    状态伤害生效。v5.40 下它在施加时烤进冻结数值——施加时不在场（之后
    才获得）则对已施加状态永远无效（旧实时口径会在跳伤时生效）。
    """

    def _run(self, *, down_before_burn: bool):
        skills = {"probe_burn": BURN_PROBE}
        # 减伤提供者与灼烧都在 A1 的战前触发里：同一触发内动作按顺序执行
        # ——先施加的减伤在场时灼烧冻结（计入），后施加的不计入。
        down_state = {"type": "state", "state_id": "arena_incoming_down",
                      "rate": 0.5, "duration": 9, "requirement": "continuous",
                      "target": "SINGLE_RANDOM_ENEMY", "removable": False}
        skills["down_pre"] = _prebattle_probe([down_state], sid="down_pre")
        a_carried = (
            ["down_pre", "probe_burn"]
            if down_before_burn
            else ["probe_burn", "down_pre"]
        )
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=a_carried)]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skills=skills, rounds=2,
        )
        battle.run()
        return _state_ticks(battle)

    def test_requirement_continuous_counts_at_application(self) -> None:
        without = self._run(down_before_burn=False)
        with_down = self._run(down_before_burn=True)
        self.assertEqual(len(without), 2)
        self.assertEqual(len(with_down), 2)
        # 减伤提供者先于灼烧施加（同一触发内动作按顺序执行）→ 冻结数值
        # 已含 −50%（普通池减伤只放大普通池部分、保底在后）：
        # tick = ceil((plain − 100) × 0.5 + 100)；两跳都是该值。
        expected = math.ceil((without[0] - 100) * 0.5 + 100)
        self.assertEqual(
            with_down, [expected] * 2,
            msg=f"施加时的锋啸类减伤应计入冻结数值（×0.5 池内）："
                f"{with_down} vs {without}")


class SegmentFinalRateTests(unittest.TestCase):
    """段级最终增伤（damage 动作 final_rate）不进冻结数值。

    arena_active_final_rate 只在 damage 动作的 try 块内设置；DOT 在
    state 动作里施加（不在该窗口内）——施加时冻结不吃段级增伤。
    """

    def _run(self, *, final_rate):
        actions = [
            {"type": "damage", "damage_type": "STRATEGY",
             "coefficient": 1.0, "target": "SINGLE_DETERMINISTIC_ENEMY"},
            {"type": "state", "state_id": "burn",
             "continuous_damage_coefficient": 1.0,
             "target": "SINGLE_DETERMINISTIC_ENEMY", "duration": 4,
             "removable": True},
        ]
        if final_rate is not None:
            actions[0]["final_rate"] = final_rate
        skills = {"seg_skill": {
            "id": "seg_skill", "name": "seg", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "SINGLE_DETERMINISTIC_ENEMY",
            "actions": actions,
        }}
        battle = _battle(
            [
                {"generals": [_g("A1", speed=90, intelligence=300,
                                 position="COMMANDER", troop_type="SPEAR",
                                 carried_skills=["seg_skill"])]},
                {"generals": [_g("B1", speed=60, position="COMMANDER",
                                 troop_type="SPEAR", troops=50000)]},
            ],
            skills=skills, rounds=3,
        )
        battle.run()
        return _state_ticks(battle)

    def test_segment_final_rate_not_frozen_into_dot(self) -> None:
        without = self._run(final_rate=None)
        with_rate = self._run(final_rate=0.5)
        self.assertEqual(len(without), 3)
        self.assertEqual(len(with_rate), 3)
        self.assertEqual(
            with_rate, without,
            f"段级最终增伤不应烤进冻结数值（施加发生在 state 动作、"
            f"不在 damage 段窗口内）：{with_rate} vs {without}")


if __name__ == "__main__":
    unittest.main()

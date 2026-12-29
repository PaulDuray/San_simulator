# -*- coding: utf-8 -*-
"""大陨石术（da_yun_shi_shu，v5.39 P4，刘秀自带）。

用户原文逐字："大陨石术（指挥，发动率100%）：战斗中，若尚未召唤过【陨星】，
每回合开始时有1/3概率（每回合增加1/3）召唤一颗【陨星】：对敌军全体造成
166%伤害（受武力影响），并使受到伤害的敌军获得灼烧（伤害率66.6%，
受智力影响）和叛逃（伤害率66.6，受武力和智力中较高项影响），持续至战斗
结束；然后有66.6%概率使敌军全体获得震慑、恐惧、混乱、遇袭状态（每种
效果独立判断），持续两回合。第4回合起，每回合开始时有33.3%概率召唤一颗
【陨石】：对敌军群体造成66.6%伤害（受智力影响），并有33.3%概率立即结算
受到伤害的敌军的灼烧和叛逃伤害"

口径（用户 2026-12-28 裁决）：
- 「每回合开始时」= 携带者行动开始（ACTION_START_SKILLS），陨星、陨石相同；
- 概率分支：第 1 回合 0.3333 / 第 2 回合 0.6667 / 第 3 回合起 1.0
  （顶层 actions 模板 + 三个回合分支，操权御衡先例）；
- 恐惧 effect_chance 1.0；「立即结算」= settle_dot + cap_to_battle_end，
  状态保留、之后照常跳；「敌军群体」= 随机 2 人；
- 四种控制 = 每种整组判定一次 66.6%（group + chance_all），中了全体、2 回合。

实测（本文件锁定）：
- 陨石 = 单个多目标伤害动作 + ``follow_up_chance: 0.333`` 整批一次判定
  （v5.40：33.3% 对整次陨石判一次，不是每个目标各掷）；立即结算写在
  ``follow_up`` 里（settle_dot + cap_to_battle_end），跟随**实际受伤单位**
  ——护卫转移后为护卫来源（原目标视同规避、不结算），同一次伤害动作里
  同一单位承接两次伤害只结算一次；
- duration 99 的灼烧/叛逃跳到终局（8 回合局零到期、末回合仍在跳）；
- 结算锚定「谁被结算、结算几次、说明行、掷点次数」；结算伤害的具体
  数值口径由持续伤害冻结包（v5.40 引擎包）锁定，本文件不锚定数值。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import (  # noqa: E402
    DamageSpec,
    SettleDotActionSpec,
    parse_config,
    parse_skill_spec,
)
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "da_yun_shi_shu"
_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]
_SKILL = _LIB["skill_library"][SKILL_ID]
_LIB_MAP = {SKILL_ID: _SKILL}

ENEMIES = ("敌甲", "敌乙", "敌丙")
SEED_SPAN = 120
MAX_ROUNDS = 8


def _g(name, position="COMMANDER", speed=100, troops=60000, **extra):
    base = {
        "name": name, "position": position, "troops": troops,
        "attack": 150, "defense": 200, "speed": speed,
        "intelligence": 100, "troop_type": "SPEAR", "level": 50,
    }
    base.update(extra)
    return base


def _battle(seed, rounds=MAX_ROUNDS):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": _LIB_MAP,
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [
                _g("刘秀", speed=400, intelligence=150,
                   inherent_skill=SKILL_ID),
            ]},
            {"generals": [
                _g("敌甲", speed=100, defense=50),
                _g("敌乙", position="DEPUTY_1", speed=90, defense=50),
                _g("敌丙", position="DEPUTY_2", speed=80, defense=50),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


class _Recorder:
    """按事件收集大陨石术的全部伤害 / 状态 / 到期证据（战中快照）。"""

    def __init__(self, battle):
        self.names = {u.unit_id: u.name for u in battle.context.units.values()}
        self.meteor: list[tuple[int, str]] = []       # (回合, 目标) 166% 兵刃
        self.meteorite: list[tuple[int, str]] = []    # (回合, 目标) 66.6% 谋略
        self.settles: list[tuple[int, str, str, float]] = []  # 回合/目标/状态/系数
        self.ticks: list[tuple[int, str]] = []
        self.summons: list[int] = []                  # yun_xing 施加回合
        self.expired: list[tuple[int, str]] = []
        self.applied: list[tuple[int, str, str]] = []  # 回合/目标/状态
        bus = battle.context.event_bus
        bus.subscribe(EventType.DAMAGE_DEALT, self._on_dealt)
        bus.subscribe(EventType.STATE_APPLIED, self._on_applied)
        bus.subscribe(EventType.STATE_EXPIRED, self._on_expired)

    def _name(self, unit_id):
        return self.names.get(unit_id, unit_id)

    def _on_dealt(self, event):
        payload = dict(event.payload or {})
        if payload.get("source_skill_id") != SKILL_ID:
            # 立即结算的 DOT 伤害带 source_state_id，source_skill_id 同为本战法
            if payload.get("source_state_id") not in ("burn", "rebellion"):
                return
        round_no = event.round_no
        target = self._name(event.target_id)
        state_id = payload.get("source_state_id")
        if state_id in ("burn", "rebellion"):
            if str(payload.get("source_type")) == "SKILL":
                self.settles.append(
                    (round_no, target, state_id,
                     float(payload.get("coefficient") or 0)))
            else:
                self.ticks.append((round_no, target))
            return
        coefficient = payload.get("coefficient")
        if coefficient == 1.66:
            self.meteor.append((round_no, target))
        elif coefficient == 0.666:
            self.meteorite.append((round_no, target))

    def _on_applied(self, event):
        payload = dict(event.payload or {})
        state_id = payload.get("state_id")
        if state_id == "yun_xing":
            self.summons.append(event.round_no)
        elif state_id in ("burn", "rebellion", "stun", "fear",
                          "confusion", "ambush"):
            self.applied.append(
                (event.round_no, self._name(event.target_id), state_id))

    def _on_expired(self, event):
        payload = dict(event.payload or {})
        if payload.get("state_id") in ("burn", "rebellion"):
            self.expired.append(
                (event.round_no, self._name(event.target_id)))


def _run(seed, rounds=MAX_ROUNDS):
    battle = _battle(seed, rounds)
    recorder = _Recorder(battle)
    battle.run()
    return recorder


# ---------------------------------------------------------------------------
# 入库形状
# ---------------------------------------------------------------------------


class LibraryShapeTests(unittest.TestCase):
    def test_entry_shape(self):
        self.assertEqual(_SKILL["name"], "大陨石术")
        self.assertEqual(_SKILL["type"], "COMMAND")
        self.assertEqual(_SKILL["target"], "SELF")
        self.assertNotIn("activation_chance", _SKILL)
        special = _SPECIAL["yun_xing"]
        self.assertEqual(special["name"], "陨星")
        self.assertEqual(special["side"], "buff")
        self.assertEqual(special["effects"], [])

    def test_skill_config_entry(self):
        config = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"][SKILL_ID]
        self.assertEqual(config["source"], "sanzhan_official")
        self.assertTrue(config["description"].startswith(
            "战斗中，若尚未召唤过【陨星】"))
        self.assertTrue(config["description"].endswith(
            "立即结算受到伤害的敌军的灼烧和叛逃伤害"))
        self.assertEqual(set(config["tags"]), {
            "effect", "damage_type", "damage_state", "target",
            "scope", "control", "buff", "debuff",
        })

    def test_parsed_trigger_shape(self):
        parsed = parse_skill_spec(
            {**_SKILL, "id": SKILL_ID}, f"$.{SKILL_ID}", _LIB["skill_library"]
        )
        self.assertEqual(len(parsed.triggers), 2)
        first, second = parsed.triggers
        self.assertEqual(first.event, "ACTION_START_SKILLS")
        self.assertEqual(first.conditions.source_not_has_state, "yun_xing")
        self.assertEqual(second.event, "ACTION_START_SKILLS")
        self.assertEqual(second.chance, 0.333)
        self.assertEqual(second.conditions.min_round, 4)
        # v5.40：陨石 = 单个多目标伤害动作 + 整批一次判定的附加动作
        #（不再是「目标组包伤害 + 内层 chance_all 组包结算」）。
        self.assertEqual(len(second.actions), 1)
        damage = second.actions[0]
        self.assertIsInstance(damage, DamageSpec)
        self.assertEqual(damage.damage_type, "STRATEGY")
        self.assertEqual(damage.coefficient, 0.666)
        self.assertEqual(damage.target_mode, "CHOOSE_N_RANDOM_ENEMIES")
        self.assertEqual(damage.target_count, 2)
        self.assertIsNone(damage.target_count_max)
        self.assertEqual(damage.follow_up_chance, 0.333)
        self.assertIsNone(damage.chance_scaling)
        self.assertIsNone(damage.chance_cap)
        self.assertIsNone(damage.chance_floor)
        self.assertEqual(len(damage.follow_up), 2)
        for action in damage.follow_up:
            self.assertIsInstance(action, SettleDotActionSpec)
            self.assertTrue(action.cap_to_battle_end)
            self.assertEqual(action.target_mode, "TRIGGER_TARGET")
        self.assertEqual(
            [action.state_id for action in damage.follow_up],
            ["burn", "rebellion"],
        )

    def test_summon_chance_branches(self):
        parsed = parse_skill_spec(
            {**_SKILL, "id": SKILL_ID}, f"$.{SKILL_ID}", _LIB["skill_library"]
        )
        branches = parsed.triggers[0].actions[0].branches
        self.assertEqual(
            [(b.min_round, b.max_round, b.chance) for b in branches],
            [(None, 1, 0.3333), (2, 2, 0.6667), (3, None, 1.0)],
        )
        # 四个控制组各自 chance_all 0.666
        groups = [
            action for action in parsed.triggers[0].actions[0].template_actions
            if type(action).__name__ == "GroupActionSpec"
        ]
        self.assertEqual([g.chance_all for g in groups], [0.666] * 4)
        state_ids = [
            action.actions[0].state_id for action in groups
        ]
        self.assertEqual(state_ids, ["stun", "fear", "confusion", "ambush"])


# ---------------------------------------------------------------------------
# 陨星：概率、召唤一次、伤害、DOT、四种控制
# ---------------------------------------------------------------------------


class MeteorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {seed: _run(seed) for seed in range(1, SEED_SPAN + 1)}

    def test_summon_round_distribution_matches_thirds(self):
        rounds = [rec.summons[0] for rec in self.records.values()
                  if rec.summons]
        self.assertEqual(len(rounds), SEED_SPAN, "第 3 回合起必已召唤")
        first = rounds.count(1)
        second = rounds.count(2)
        third = rounds.count(3)
        # 1/3 → 2/3 → 1（120 种子下宽松界）
        self.assertGreaterEqual(first / SEED_SPAN, 0.22)
        self.assertLessEqual(first / SEED_SPAN, 0.45)
        self.assertGreaterEqual(second / (second + third), 0.5)
        self.assertLessEqual(second / (second + third), 0.82)
        self.assertGreater(third, 0)

    def test_summons_exactly_once_per_battle(self):
        for seed, rec in self.records.items():
            self.assertEqual(len(rec.summons), 1, f"seed={seed}")
            meteor_rounds = {r for r, _ in rec.meteor}
            self.assertEqual(
                len(meteor_rounds), 1,
                f"seed={seed} 166% 伤害只应出现在召唤回合")

    def test_meteor_hits_all_enemies_with_166_weapon(self):
        # 找一个第 1 回合就召唤的种子核对全体命中与伤害类型
        for seed, rec in self.records.items():
            if rec.summons and rec.summons[0] == 1:
                targets = {t for r, t in rec.meteor if r == 1}
                self.assertEqual(targets, set(ENEMIES), f"seed={seed}")
                break
        # 全部种子：召唤回合的 166% 目标恒为敌军全体
        for seed, rec in self.records.items():
            if not rec.summons:
                continue
            summon_round = rec.summons[0]
            targets = {t for r, t in rec.meteor if r == summon_round}
            self.assertEqual(targets, set(ENEMIES), f"seed={seed}")

    def test_burn_rebellion_land_on_damaged_targets_until_end(self):
        for seed, rec in self.records.items():
            if not rec.summons:
                continue
            summon_round = rec.summons[0]
            for state_id in ("burn", "rebellion"):
                targets = {
                    t for r, t, s in rec.applied
                    if s == state_id and r == summon_round
                }
                self.assertEqual(
                    targets, set(ENEMIES),
                    f"seed={seed} {state_id} 应落到全部受击目标")
            # duration 99：8 回合内零到期，末回合仍在跳
            self.assertEqual(rec.expired, [], f"seed={seed}")
            last_round_ticks = [t for r, t in rec.ticks if r == MAX_ROUNDS]
            self.assertTrue(last_round_ticks, f"seed={seed} 末回合应有跳伤")

    def test_four_controls_group_judged_independent(self):
        stats = {sid: 0 for sid in ("stun", "fear", "confusion", "ambush")}
        differing = 0
        for seed, rec in self.records.items():
            if not rec.summons:
                continue
            appear = []
            for state_id in stats:
                targets = {t for r, t, s in rec.applied
                           if s == state_id and r == rec.summons[0]}
                if targets:
                    # 整组判定：出现即全体
                    self.assertEqual(
                        targets, set(ENEMIES),
                        f"seed={seed} {state_id} 中了应为全体")
                    stats[state_id] += 1
                    appear.append(state_id)
            if 0 < len(appear) < 4:
                differing += 1
        for state_id, count in stats.items():
            ratio = count / SEED_SPAN
            self.assertGreaterEqual(
                ratio, 0.5, f"{state_id} 出现率 {ratio} 偏低")
            self.assertLessEqual(
                ratio, 0.85, f"{state_id} 出现率 {ratio} 偏高")
        self.assertGreater(
            differing, SEED_SPAN // 4,
            "四种控制应各自独立判定（大量种子下出现部分命中的局）")

    def test_control_durations_are_two_rounds(self):
        # 控制状态施加回合 R，到期回合应为 R+2（含失效中语义的到期窗口）
        checked = 0
        for seed in range(1, SEED_SPAN + 1):
            battle = _battle(seed)
            applied = []
            expired = []
            bus = battle.context.event_bus
            bus.subscribe(EventType.STATE_APPLIED, lambda e: applied.append(
                (e.round_no, dict(e.payload or {}).get("state_id"),
                 dict(e.payload or {}).get("duration_actions"))))
            bus.subscribe(EventType.STATE_EXPIRED, lambda e: expired.append(
                (e.round_no, dict(e.payload or {}).get("state_id"))))
            battle.run()
            for round_no, state_id, duration in applied:
                if state_id in ("stun", "fear", "confusion", "ambush"):
                    self.assertEqual(duration, 2, f"seed={seed} {state_id}")
                    checked += 1
        self.assertGreater(checked, 100)


# ---------------------------------------------------------------------------
# 陨石：第 4 回合起 33.3%、随机 2 人、66.6% 谋略、立即结算
# ---------------------------------------------------------------------------


class MeteoriteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {seed: _run(seed) for seed in range(1, SEED_SPAN + 1)}

    def test_no_meteorite_before_round_four(self):
        for seed, rec in self.records.items():
            early = [r for r, _ in rec.meteorite if r < 4]
            self.assertEqual(early, [], f"seed={seed}")

    def test_meteorite_targets_at_most_two_per_cast(self):
        casts = 0
        for seed, rec in self.records.items():
            by_round: dict[int, set] = {}
            for r, t in rec.meteorite:
                by_round.setdefault(r, set()).add(t)
            for r, targets in by_round.items():
                self.assertLessEqual(
                    len(targets), 2, f"seed={seed} r={r} 陨石目标应 <= 2")
                casts += 1
        self.assertGreater(casts, SEED_SPAN // 2, "33.3% 概率下应有大量陨石")

    def test_meteorite_chance_about_one_third(self):
        opportunities = 0
        fired = 0
        for seed, rec in self.records.items():
            rounds_with = {r for r, _ in rec.meteorite}
            for round_no in range(4, MAX_ROUNDS + 1):
                opportunities += 1
                if round_no in rounds_with:
                    fired += 1
        ratio = fired / opportunities
        self.assertGreaterEqual(ratio, 0.2)
        self.assertLessEqual(ratio, 0.5)

    def test_settle_targets_are_damaged_or_none(self):
        # v5.40 整批一次判定：同一次陨石发动里，凡是「实际受伤且持有灼烧
        # 或叛逃」的单位（基线局里即陨石伤害目标——灼烧/叛逃由陨星在召唤
        # 回合落到全体、duration 99 不到期），要么全部结算、要么全不结算；
        # 不存在一部分结算一部分不结算。
        for seed, rec in self.records.items():
            by_round: dict[int, set] = {}
            for r, t in rec.meteorite:
                by_round.setdefault(r, set()).add(t)
            settle_by_round: dict[int, set] = {}
            for r, t, _, _ in rec.settles:
                settle_by_round.setdefault(r, set()).add(t)
            for r, targets in settle_by_round.items():
                self.assertIn(
                    r, by_round, f"seed={seed} 结算回合 {r} 应先有陨石伤害")
                self.assertIn(
                    frozenset(targets),
                    {frozenset(), frozenset(by_round[r])},
                    f"seed={seed} r={r} 结算应整批一致（{sorted(targets)} vs "
                    f"{sorted(by_round[r])}）")

    def test_settle_is_one_batch_roll_for_both_dots(self):
        # 每个实际受伤者的灼烧与叛逃要么都结算、要么都不结算
        #（两个 settle_dot 共用一次 follow_up_chance 判定）。
        for seed, rec in self.records.items():
            pair: dict[tuple[int, str], set] = {}
            for r, t, state_id, _ in rec.settles:
                pair.setdefault((r, t), set()).add(state_id)
            for (r, t), states in pair.items():
                self.assertEqual(
                    states, {"burn", "rebellion"},
                    f"seed={seed} r={r} {t} 两种 DOT 应同一次判定结算")

    def test_one_follow_up_chance_roll_per_cast(self):
        # 整批一次判定落在随机流上：第 4–8 回合每回合一次触发器 0.333 掷点
        # + 每次陨石发动（触发器掷中后）恰好多一次 0.333 掷点
        #（follow_up_chance 整批掷一次；两目标也不逐人各掷）。
        for seed in range(1, 41):
            battle = _battle(seed)
            names = {u.unit_id: u.name for u in battle.context.units.values()}
            rolls: list[int] = []
            casts: set[int] = set()
            round_no = [0]
            random = battle.context.random
            original = random.chance

            def recording_chance(probability):
                if abs(probability - 0.333) < 1e-9:
                    rolls.append(round_no[0])
                return original(probability)

            def on_round(event):
                round_no[0] = event.round_no

            def on_dealt(event):
                payload = dict(event.payload or {})
                if (payload.get("source_state_id") in ("burn", "rebellion")):
                    return
                if (payload.get("source_skill_id") == SKILL_ID
                        and payload.get("coefficient") == 0.666):
                    casts.add(event.round_no)

            bus = battle.context.event_bus
            bus.subscribe(EventType.ROUND_STARTED, on_round)
            bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
            random.chance = recording_chance
            battle.run()
            self.assertEqual(
                len(rolls), 5 + len(casts),
                f"seed={seed} 0.333 掷点数应 = 5（每回合触发器）+ {len(casts)}"
                f"（每次陨石一次整批判定），实际 {rolls}")

    def test_settle_keeps_state_and_ticks_continue(self):
        # 状态保留：结算回合之后仍有正常跳伤（end_state 缺省 False）
        with_settle = [
            (seed, rec) for seed, rec in self.records.items() if rec.settles
        ]
        self.assertGreater(len(with_settle), SEED_SPAN // 4)
        for seed, rec in with_settle:
            last_settle_round = max(r for r, _, _, _ in rec.settles)
            if last_settle_round >= MAX_ROUNDS:
                continue
            later_ticks = [t for r, t in rec.ticks if r > last_settle_round]
            self.assertTrue(
                later_ticks, f"seed={seed} 结算后状态保留、应继续跳伤")
            self.assertEqual(rec.expired, [], f"seed={seed}")


# ---------------------------------------------------------------------------
# 护卫转移与去重：立即结算跟随实际受伤单位（v5.40 用户口径）
# ---------------------------------------------------------------------------


# 副将战前给全体友军施加护卫（护卫来源 = 自己），谋略范围——陨石是
# 谋略伤害，会被转移到护卫来源；状态 id 是 escort（guard 是援护且不能自施）。
_ESCORT_STRATEGY = {
    "id": "escort_strategy", "name": "护卫施加", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "escort", "target": "FIXED_ALL_ALLIES",
         "duration": 9, "removable": True,
         "redirect_damage_types": ["STRATEGY"]},
    ]}],
}


def _escort_battle(seed):
    """刘秀 vs 两名敌人：乙（副将）是护卫来源。陨石 target_count 2 = 全部
    敌人（确定性），甲的伤害被护卫转移到乙——实际受伤的只有乙。"""
    config = parse_config({
        "max_rounds": MAX_ROUNDS, "seed": seed,
        "skill_library": {SKILL_ID: _SKILL, "escort_strategy": _ESCORT_STRATEGY},
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [
                _g("刘秀", speed=400, intelligence=150,
                   inherent_skill=SKILL_ID),
            ]},
            {"generals": [
                _g("敌甲", speed=100, defense=50),
                _g("敌乙", position="DEPUTY_1", speed=90, defense=50,
                   carried_skills=["escort_strategy"]),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


class MeteoriteFollowsActualDamagedTests(unittest.TestCase):
    """护卫转移口径：结算发生在护卫来源身上、原目标不结算；护卫来源同时
    是陨石目标（承接两次伤害）时只结算一次。灼烧/叛逃由陨星在召唤回合
    落到全部敌人，双方都持有两种 DOT。"""

    @classmethod
    def setUpClass(cls):
        cls.records = {}
        for seed in range(1, 61):
            battle = _escort_battle(seed)
            names = {u.unit_id: u.name for u in battle.context.units.values()}
            damaged: dict[int, set] = {}   # 陨石伤害实际落点（护卫转移后）
            settles: list[tuple[int, str, str]] = []
            notes: list[tuple[int, str]] = []

            def on_dealt(event, names=names, damaged=damaged, settles=settles):
                payload = dict(event.payload or {})
                state_id = payload.get("source_state_id")
                if state_id in ("burn", "rebellion"):
                    if str(payload.get("source_type")) == "SKILL":
                        settles.append(
                            (event.round_no, names.get(event.target_id), state_id))
                    return
                if (payload.get("source_skill_id") == SKILL_ID
                        and payload.get("coefficient") == 0.666):
                    damaged.setdefault(event.round_no, set()).add(
                        names.get(event.target_id))

            def on_note(event, notes=notes):
                message = (event.payload or {}).get("message") or ""
                if "立即结算" in message:
                    notes.append((event.round_no, message))

            bus = battle.context.event_bus
            bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
            bus.subscribe(EventType.BATTLE_NOTE, on_note)
            battle.run()
            cls.records[seed] = (names, damaged, settles, notes)

    def test_escort_source_settles_once_original_does_not(self):
        source_name = "敌乙"
        original_name = "敌甲"
        casts = 0
        fired = 0
        for seed, (names, damaged, settles, notes) in self.records.items():
            self.assertIn(source_name, names.values(), f"seed={seed}")
            for r, targets in damaged.items():
                casts += 1
                # 两段陨石伤害（甲的被转移 + 乙自己的）实际都落在护卫来源
                self.assertEqual(
                    targets, {source_name},
                    f"seed={seed} r={r} 谋略伤害应全部转移到护卫来源")
                round_settles = [(t, s) for rr, t, s in settles if rr == r]
                if not round_settles:
                    continue
                fired += 1
                # 结算只发生在护卫来源身上；原目标（伤害被转移 = 视同规避）
                # 不结算
                settled_targets = {t for t, _ in round_settles}
                self.assertEqual(
                    settled_targets, {source_name},
                    f"seed={seed} r={r} 结算应只在护卫来源身上")
                # 去重：护卫来源承接两次伤害，每个 DOT 只结算一次
                self.assertEqual(
                    sorted(round_settles),
                    [(source_name, "burn"), (source_name, "rebellion")],
                    f"seed={seed} r={r} 承接两次伤害只结算一次")
        self.assertGreater(casts, 20, "60 种子应有足量陨石发动")
        self.assertGreater(fired, 5, "60 种子应有足量整批判定命中")

    def test_settle_notes_name_escort_source(self):
        fired = 0
        for seed, (names, damaged, settles, notes) in self.records.items():
            by_round: dict[int, list] = {}
            for r, message in notes:
                by_round.setdefault(r, []).append(message)
            for r, messages in by_round.items():
                fired += 1
                self.assertEqual(
                    len(messages), 2,
                    f"seed={seed} r={r} 两种 DOT 各一行说明行")
                for message in messages:
                    self.assertIn("刘秀 的【大陨石术】立即结算了 敌乙", message,
                                  f"seed={seed} r={r} {message!r}")
                    self.assertNotIn("敌甲", message,
                                     f"seed={seed} r={r} 原目标不应出现在说明行")
        self.assertGreater(fired, 5)


# ---------------------------------------------------------------------------
# 行为锚定：抵御 / 规避与附加效果、立即结算的通用口径（v5.25 裁决）
# ---------------------------------------------------------------------------


_BARRIER_PASSIVE = {
    "id": "barrier_passive", "name": "铁壁", "type": "PASSIVE",
    "target": "SELF",
    "triggers": [{
        "event": "ROUND_START", "chance": 1.0,
        "actions": [{"type": "state", "state_id": "barrier",
                     "duration": 1, "removable": True}],
    }],
}

_EVASION_PASSIVE = {
    "id": "evasion_passive", "name": "游走", "type": "PASSIVE",
    "target": "SELF",
    "triggers": [{
        "event": "ROUND_START", "chance": 1.0,
        "conditions": {"min_round": 4},
        "actions": [{"type": "state", "state_id": "evasion",
                     "duration": 1, "removable": True}],
    }],
}


def _battle_with_passive(seed, rounds, passive):
    """刘秀 vs 三名带同一被动的敌人（探针被动入库，其余同 _battle）。"""
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _SKILL, "probe": passive},
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [
                _g("刘秀", speed=400, intelligence=150,
                   inherent_skill=SKILL_ID),
            ]},
            {"generals": [
                _g("敌甲", speed=100, defense=50, inherent_skill="probe"),
                _g("敌乙", position="DEPUTY_1", speed=90, defense=50,
                   inherent_skill="probe"),
                _g("敌丙", position="DEPUTY_2", speed=80, defense=50,
                   inherent_skill="probe"),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


class DamageGateAnchorTests(unittest.TestCase):
    """伤害闸门口径在大陨石术上的体现（防止语义漂移无人察觉）。

    - 抵御（barrier）：伤害发生过但降为 0 → 发布 DAMAGE_DEALT
      （damage=0 且带 barrier_zero），陨星的灼烧/叛逃 follow_up 仍执行
      （v5.25 裁决：0 损兵的抵御按伤害发生过算）；陨石的立即结算同样
      照常结算被抵御目标（v5.40 整批口径沿用同一闸门）；
    - 规避（evasion）：伤害不存在，只发布 DAMAGE_PREVENTED → follow_up
      不执行；陨石的立即结算也不对被闪避目标发生（观测口径，60 种子
      × 每目标独立断言）。
    """

    def test_meteor_blocked_by_barrier_still_applies_dots(self):
        zero_hits = 0
        followed = 0
        summon_rounds = 0
        for seed in range(1, 61):
            battle = _battle_with_passive(seed, 1, _BARRIER_PASSIVE)
            names = {u.unit_id: u.name for u in battle.context.units.values()}
            meteor_hits: list[tuple[str, float, bool]] = []
            dot_applied: list[tuple[str, str]] = []

            def on_dealt(event):
                payload = dict(event.payload or {})
                if (payload.get("source_skill_id") == SKILL_ID
                        and payload.get("coefficient") == 1.66):
                    meteor_hits.append((
                        names.get(event.target_id),
                        float(payload.get("damage") or 0),
                        bool(payload.get("barrier_zero"))))

            def on_applied(event):
                payload = dict(event.payload or {})
                if payload.get("state_id") in ("burn", "rebellion"):
                    dot_applied.append((
                        names.get(event.target_id), payload.get("state_id")))

            bus = battle.context.event_bus
            bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
            bus.subscribe(EventType.STATE_APPLIED, on_applied)
            battle.run()
            if not meteor_hits:
                continue
            summon_rounds += 1
            # 三名敌人的陨星伤害全部被抵御降为 0（DAMAGE_DEALT 仍发布）
            self.assertEqual(len(meteor_hits), 3, f"seed={seed}")
            for target, damage, barrier_zero in meteor_hits:
                self.assertIn(target, ENEMIES, f"seed={seed}")
                self.assertEqual(damage, 0.0, f"seed={seed} {target}")
                self.assertTrue(barrier_zero, f"seed={seed} {target}")
                zero_hits += 1
            # 灼烧/叛逃仍落到全部受击（被抵御）目标
            targets = {target for target, _ in dot_applied}
            self.assertEqual(
                targets, set(ENEMIES),
                f"seed={seed} 被抵御后 DOT 应仍落下")
            for state_id in ("burn", "rebellion"):
                self.assertEqual(
                    sorted(t for t, s in dot_applied if s == state_id),
                    sorted(ENEMIES), f"seed={seed} {state_id}")
                followed += 1
        self.assertGreater(summon_rounds, 10,
                           "60 种子里应有足够多的第 1 回合召唤局")
        self.assertGreater(zero_hits, 30)
        self.assertGreater(followed, 20)

    def test_meteorite_evasion_prevents_settle(self):
        evaded = 0
        for seed in range(1, 61):
            battle = _battle_with_passive(seed, MAX_ROUNDS, _EVASION_PASSIVE)
            names = {u.unit_id: u.name for u in battle.context.units.values()}
            # (回合, 目标, 标签)：prevented = 陨石被规避；settle = 立即结算
            events: list[tuple[int, str, str]] = []

            def on_prevented(event):
                payload = dict(event.payload or {})
                if payload.get("source_skill_id") == SKILL_ID:
                    events.append((event.round_no, "prevented",
                                   names.get(event.target_id)))

            def on_dealt(event):
                payload = dict(event.payload or {})
                if (payload.get("source_state_id") in ("burn", "rebellion")
                        and str(payload.get("source_type")) == "SKILL"):
                    events.append((event.round_no, "settle",
                                   names.get(event.target_id)))

            bus = battle.context.event_bus
            bus.subscribe(EventType.DAMAGE_PREVENTED, on_prevented)
            bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
            battle.run()
            by_round: dict[int, list[tuple[str, str]]] = {}
            for round_no, tag, target in events:
                by_round.setdefault(round_no, []).append((tag, target))
            for round_no, rows in by_round.items():
                prevented_targets = {t for tag, t in rows if tag == "prevented"}
                settle_targets = {t for tag, t in rows if tag == "settle"}
                overlap = prevented_targets & settle_targets
                self.assertEqual(
                    overlap, set(),
                    f"seed={seed} r={round_no} 被闪避的目标不应出现立即结算")
                evaded += len(prevented_targets)
        self.assertGreater(evaded, 100, "60 种子里应有足量被闪避的陨石")

    def test_meteorite_barrier_zero_still_settles(self):
        # v5.25 口径在陨石立即结算上的体现：抵御把陨石伤害降为 0（伤害
        # 发生过）→ 该目标仍参与整批判定，判中即照常结算。
        casts = 0
        zero_hits = 0
        fired = 0
        for seed in range(1, 61):
            battle = _battle_with_passive(seed, MAX_ROUNDS, _BARRIER_PASSIVE)
            names = {u.unit_id: u.name for u in battle.context.units.values()}
            meteorite: dict[int, list[tuple[str, float, bool]]] = {}
            settles: dict[int, set] = {}

            def on_dealt(event, meteorite=meteorite, settles=settles, names=names):
                payload = dict(event.payload or {})
                state_id = payload.get("source_state_id")
                if state_id in ("burn", "rebellion"):
                    if str(payload.get("source_type")) == "SKILL":
                        settles.setdefault(event.round_no, set()).add(
                            names.get(event.target_id))
                    return
                if (payload.get("source_skill_id") == SKILL_ID
                        and payload.get("coefficient") == 0.666):
                    meteorite.setdefault(event.round_no, []).append((
                        names.get(event.target_id),
                        float(payload.get("damage") or 0),
                        bool(payload.get("barrier_zero"))))

            bus = battle.context.event_bus
            bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
            battle.run()
            for round_no, rows in meteorite.items():
                casts += 1
                targets = set()
                for target, damage, barrier_zero in rows:
                    targets.add(target)
                    self.assertEqual(damage, 0.0, f"seed={seed} r={round_no}")
                    self.assertTrue(
                        barrier_zero, f"seed={seed} r={round_no} {target}")
                    zero_hits += 1
                round_settles = settles.get(round_no, set())
                if not round_settles:
                    continue
                fired += 1
                self.assertEqual(
                    round_settles, targets,
                    f"seed={seed} r={round_no} 被抵御目标判中后应整批结算")
        self.assertGreater(casts, 20, "60 种子应有足量陨石发动")
        self.assertGreater(zero_hits, 40)
        self.assertGreater(fired, 5, "60 种子应有足量抵御后整批结算")


# ---------------------------------------------------------------------------
# 战报冒烟：一条完整战报的关键行
# ---------------------------------------------------------------------------


class ReportSmokeTests(unittest.TestCase):
    def test_report_lines_mention_mark_and_controls(self):
        from battle_arena.report import render_report

        for seed in range(1, 20):
            battle = _battle(seed)
            battle.run()
            text = render_report(battle.context, battle.scheduler.records)
            if "获得状态【陨星】" in text:
                self.assertIn("发动了【大陨石术】", text)
                self.assertIn("获得状态【灼烧】", text)
                self.assertIn("获得状态【叛逃】", text)
                controls = ("震慑", "恐惧", "混乱", "遇袭")
                appeared = [c for c in controls if f"【{c}】" in text]
                # 独立判定：不要求全出现，但至少出现一种
                self.assertTrue(appeared)
                return
        self.fail("20 个种子里应有一个召唤陨星")


if __name__ == "__main__":
    unittest.main()

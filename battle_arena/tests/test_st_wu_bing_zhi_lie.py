# -*- coding: utf-8 -*-
"""五兵之烈（st_wu_bing_zhi_lie，v5.39 P4，ST曹彰自带）。

用户原文逐字："五兵之烈（主动，发动率35%）：对敌军群体发动一次猛烈的攻击
（伤害率300.0%）。当曹彰装备不同种类武器时，将额外获得以下效果。剑：先移除
目标的有益效果再发动攻击；刀：使自身造成的攻击伤害提升15.0%，可叠加并持续
直至战斗结束；长兵：使目标获得虚弱：有30%概率无法造成伤害，持续2回合；
弓：有60.0%几率该战法目标数+1；其余武器或未装备：使目标防御属性降低36.0%
（受武力影响），持续2回合"

口径（用户 2026-12-28 裁决 / 任务包缺省；v5.41 目标发布迁移，2027-01-01）：
- R19 模板 + overrides：顶层 actions = [conditional(SKILL_TARGETS 沿用
  顶层发布目标: dispel→300%兵刃→虚弱→降防), 自身兵刃增伤]；六分支只删
  不改（v5.41 起攻击段不再是自带随机目标的 group——顶层目标 = 实际
  作用目标；弓 60% 分支改写攻击段 iterate 为 FIXED_ALL_ENEMIES，60% 只
  判一次、全体效果只结算一次）；
- 刀的增伤放在伤害之后（原文只有剑写明「先…再发动攻击」）；
- 降防缩放 a=b=557.96、c=1：降幅 = min(75%, 36% × (1 + 武力 ÷ 557.96))；
  锚点：实时武力 449.47 → 65%；604.5 及以上 → 75% 封顶；下限 36%。

实测（本文件锁定）：
- 剑分支：增益被移除的目标与受到伤害的目标是同一批（ACTIVE 来源增益，
  曹彰低速后手让敌人先挂增益）；
- 降防锚点：内联武将实时武力 = 449.47 / 604.5 / 0 / 700 四档实测降幅。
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
from battle_arena.action_specs import ConditionalActionSpec  # noqa: E402
from battle_arena.config import parse_config, parse_skill_spec  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "st_wu_bing_zhi_lie"
_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]
_SKILL = _LIB["skill_library"][SKILL_ID]

ENEMIES = ("敌甲", "敌乙", "敌丙")
SEED_SPAN = 120

# 敌方自挂增益用（ACTIVE 来源等级 1，可被同为 ACTIVE 的五兵之烈驱散）
_ENEMY_BUFF = {
    "id": "enemy_buff", "name": "蓄势", "type": "ACTIVE",
    "activation_chance": 1.0, "target": "SELF",
    "apply_states": [{
        "state_id": "arena_outgoing_up", "rate": 0.1,
        "duration": 99, "removable": True,
    }],
}


def _weapon_entry(kind):
    return {
        "item_id": "e1", "item_name": "测试武器",
        "attributes": {}, "skills": [], "weapon_kind": kind,
    }


def _general(name, position="COMMANDER", speed=100, troops=60000,
             attack=150, inherent=None, kind="__unset__"):
    entry = {
        "name": name, "position": position, "troops": troops,
        "attack": attack, "defense": 200, "speed": speed,
        "intelligence": 100, "troop_type": "SPEAR", "level": 50,
    }
    if inherent:
        entry["inherent_skill"] = inherent
    if kind != "__unset__":
        entry["equipment_loadout"] = [_weapon_entry(kind)]
    return entry


def _battle(seed, *, rounds=3, cz_speed=400, cz_attack=150, kind=None,
            enemy_buff=False, cz_troops=20000):
    library = {SKILL_ID: _SKILL}
    enemy_skill = None
    if enemy_buff:
        library["enemy_buff"] = _ENEMY_BUFF
        enemy_skill = "enemy_buff"
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": library,
        "special_states": _SPECIAL,
        "teams": [
            {"generals": [
                _general("曹彰", speed=cz_speed, attack=cz_attack,
                         inherent=SKILL_ID, kind=kind, troops=cz_troops),
            ]},
            {"generals": [
                _general("敌甲", speed=100, inherent=enemy_skill),
                _general("敌乙", position="DEPUTY_1", speed=90,
                         inherent=enemy_skill),
                _general("敌丙", position="DEPUTY_2", speed=80,
                         inherent=enemy_skill),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


class _Recorder:
    def __init__(self, battle):
        self.names = {u.unit_id: u.name for u in battle.context.units.values()}
        self.hits: list[tuple[int, str, float, str]] = []   # 回合/目标/系数/类型
        self.dispelled: list[tuple[int, str]] = []
        self.applied: list[tuple[int, str, str, object]] = []
        self.expired: list[tuple[int, str, str]] = []
        self.records = battle.scheduler.records
        bus = battle.context.event_bus
        bus.subscribe(EventType.DAMAGE_DEALT, self._on_dealt)
        bus.subscribe(EventType.STATE_REMOVED, self._on_removed)
        bus.subscribe(EventType.STATE_APPLIED, self._on_applied)
        bus.subscribe(EventType.STATE_EXPIRED, self._on_expired)

    def _name(self, unit_id):
        return self.names.get(unit_id, unit_id)

    def _on_dealt(self, event):
        payload = dict(event.payload or {})
        if payload.get("source_skill_id") != SKILL_ID:
            return
        self.hits.append((
            event.round_no, self._name(event.target_id),
            float(payload.get("coefficient") or 0),
            str(payload.get("damage_type"))))

    def _on_removed(self, event):
        payload = dict(event.payload or {})
        if payload.get("removal_reason") == "DISPEL":
            self.dispelled.append((event.round_no, self._name(event.target_id)))

    def _on_applied(self, event):
        payload = dict(event.payload or {})
        state_id = payload.get("state_id")
        if state_id in ("weakness", "arena_outgoing_up"):
            self.applied.append((
                event.round_no, self._name(event.target_id), state_id,
                payload.get("duration_actions")))

    def _on_expired(self, event):
        payload = dict(event.payload or {})
        if payload.get("state_id") in ("weakness", "arena_outgoing_up"):
            self.expired.append((
                event.round_no, self._name(event.target_id),
                payload.get("state_id")))

    def cast_target_sets(self):
        """按（回合, 施放序）聚出每次发动的目标集合。"""
        by_round: dict[int, list[str]] = {}
        for round_no, target, _, _ in self.hits:
            by_round.setdefault(round_no, []).append(target)
        return by_round


def _run(seed, **kwargs):
    battle = _battle(seed, **kwargs)
    recorder = _Recorder(battle)
    battle.run()
    return recorder, battle


def _report(battle):
    return render_report(battle.context, battle.scheduler.records)


def _casts(recorder):
    activated = [
        record for record in recorder.records
        if record.skill_id == SKILL_ID and record.status == "ACTIVATED"
    ]
    return activated


# ---------------------------------------------------------------------------
# 入库形状
# ---------------------------------------------------------------------------


class LibraryShapeTests(unittest.TestCase):
    def test_entry_shape(self):
        self.assertEqual(_SKILL["name"], "五兵之烈")
        self.assertEqual(_SKILL["type"], "ACTIVE")
        self.assertEqual(_SKILL["activation_chance"], 0.35)
        self.assertEqual(_SKILL["target"], "CHOOSE_N_RANDOM_ENEMIES")
        self.assertEqual(_SKILL["target_count"], 2)

    def test_skill_config_entry(self):
        entry = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"][SKILL_ID]
        self.assertEqual(entry["source"], "custom")
        self.assertEqual(entry["source_title"], "自定义")
        self.assertEqual(entry["library_group"], "custom")
        self.assertTrue(entry["description"].startswith(
            "对敌军群体发动一次猛烈的攻击"))
        self.assertTrue(entry["description"].endswith("持续2回合"))
        self.assertEqual(set(entry["tags"]), {
            "effect", "damage_type", "damage_state", "target",
            "scope", "control", "buff", "debuff",
        })

    def test_parsed_template_and_branch_deletions(self):
        parsed = parse_skill_spec(
            {**_SKILL, "id": SKILL_ID}, f"$.{SKILL_ID}",
            _LIB["skill_library"],
        )
        conditional = parsed.actions[0]
        # v5.41（2027-01-01 用户裁决迁移）：group 自带随机目标改 conditional
        # iterate SKILL_TARGETS——攻击段沿用顶层载体（发布）目标，不再二次
        # 随机；模板带无条件兜底分支（[{}] = 走模板），供弓 60% 分支改写
        # iterate 覆盖为敌军全体（描述「弓：目标数+1」= 每队至多 3 人的
        # 等价口径，60% 只判一次、全体效果只结算一次）。
        attack, buff = conditional.template_actions
        self.assertIsInstance(attack, ConditionalActionSpec)
        self.assertEqual(attack.iterate, "SKILL_TARGETS")
        self.assertIsNone(attack.target_count_min)
        self.assertIsNone(attack.target_count_max)
        self.assertEqual(len(attack.branches), 1, "无条件兜底分支")
        self.assertEqual(attack.branches[0].chance, 1.0)
        self.assertIsNone(attack.branches[0].patched_actions)
        self.assertFalse(attack.branches[0].retarget)
        self.assertEqual(
            [type(action).__name__ for action in attack.template_actions],
            ["DispelActionSpec", "DamageSpec", "StateSpec",
             "AttributeActionSpec"])
        self.assertEqual(buff.state_id, "arena_outgoing_up")
        self.assertEqual(buff.rate, 0.15)
        self.assertEqual(buff.damage_type, "WEAPON")
        self.assertEqual(buff.stack_mode, "accumulate")
        self.assertIsNone(buff.max_stacks)
        weakness = attack.template_actions[2]
        self.assertEqual(weakness.state_id, "weakness")
        self.assertEqual(weakness.block_probability, 0.3)
        attribute = attack.template_actions[3]
        self.assertEqual(attribute.attribute, "defense")
        self.assertEqual(attribute.amount, -0.36)
        self.assertEqual(attribute.scaling.a, 557.96)
        self.assertEqual(attribute.scaling.b, 557.96)
        self.assertEqual(attribute.scaling.c, 1)
        self.assertEqual(attribute.cap, -0.36)
        self.assertEqual(attribute.floor, -0.75)
        damage = attack.template_actions[1]
        self.assertEqual(damage.damage_type, "WEAPON")
        self.assertEqual(damage.coefficient, 3.0)

        kinds = [
            (branch.owner_weapon_kind, branch.chance,
             branch.continue_after_chance_fail,
             [type(action).__name__ for action in branch.patched_actions])
            for branch in conditional.branches
        ]
        self.assertEqual(kinds, [
            (("sword",), 1.0, False, ["ConditionalActionSpec"]),
            (("blade",), 1.0, False, ["ConditionalActionSpec", "StateSpec"]),
            (("pole",), 1.0, False, ["ConditionalActionSpec"]),
            (("bow",), 0.6, True, ["ConditionalActionSpec"]),
            (("bow",), 1.0, False, ["ConditionalActionSpec"]),
            (("other", "none"), 1.0, False, ["ConditionalActionSpec"]),
        ])
        # 弓 60% 分支把攻击段覆盖为敌军全体（FIXED_ALL_ENEMIES），其余分支
        # 全部沿用 SKILL_TARGETS（发布目标）
        bow_up = conditional.branches[3].patched_actions[0]
        self.assertEqual(bow_up.iterate, "FIXED_ALL_ENEMIES")
        for index in (0, 1, 2, 4, 5):
            attack_spec = conditional.branches[index].patched_actions[0]
            self.assertEqual(attack_spec.iterate, "SKILL_TARGETS", index)
            self.assertIsNone(attack_spec.target_count_min, index)
        # 剑保留驱散（攻击段内 1=dispel 2=damage），其余分支不含驱散
        sword_inner = [
            type(action).__name__
            for action in conditional.branches[0].patched_actions[0].template_actions
        ]
        self.assertEqual(sword_inner, ["DispelActionSpec", "DamageSpec"])
        # 长兵保留虚弱（damage + weakness）
        pole_inner = [
            type(action).__name__
            for action in conditional.branches[2].patched_actions[0].template_actions
        ]
        self.assertEqual(pole_inner, ["DamageSpec", "StateSpec"])
        self.assertEqual(
            conditional.branches[2].patched_actions[0].template_actions[1].state_id,
            "weakness")
        # 其余 / 未装备保留降防（damage + attribute）
        other_inner = [
            type(action).__name__
            for action in conditional.branches[5].patched_actions[0].template_actions
        ]
        self.assertEqual(other_inner, ["DamageSpec", "AttributeActionSpec"])


# ---------------------------------------------------------------------------
# 主体：发动率与 300% 兵刃随机 2 人
# ---------------------------------------------------------------------------


class MainEffectTests(unittest.TestCase):
    def test_activation_chance_about_35_percent(self):
        activated = failed = 0
        for seed in range(1, SEED_SPAN + 1):
            battle = _battle(seed, rounds=3, kind="sword")
            battle.run()
            for record in battle.scheduler.records:
                if record.skill_id != SKILL_ID:
                    continue
                if record.status == "ACTIVATED":
                    activated += 1
                elif record.status == "ACTIVATION_FAILED":
                    failed += 1
        total = activated + failed
        self.assertGreater(total, SEED_SPAN)
        ratio = activated / total
        self.assertGreaterEqual(ratio, 0.25, ratio)
        self.assertLessEqual(ratio, 0.46, ratio)

    def test_main_damage_300_weapon_two_random_targets(self):
        checked = 0
        for seed in range(1, 40):
            recorder, _ = _run(seed, rounds=3, kind="sword")
            by_round = recorder.cast_target_sets()
            for round_no, targets in by_round.items():
                self.assertEqual(len(targets), 2, f"seed={seed} r={round_no}")
                self.assertTrue(set(targets) <= set(ENEMIES))
                for entry in recorder.hits:
                    if entry[0] == round_no:
                        self.assertEqual(entry[2], 3.0)
                        self.assertEqual(entry[3], "WEAPON")
                checked += 1
        self.assertGreater(checked, 20)


# ---------------------------------------------------------------------------
# 剑：先移除目标的有益效果再发动攻击（同一批目标）
# ---------------------------------------------------------------------------


class SwordBranchTests(unittest.TestCase):
    def test_dispel_targets_are_the_damaged_batch(self):
        # 敌人自带 ACTIVE 来源增益（等级 1，可被 ACTIVE 的五兵之烈驱散）；
        # 曹彰低速后手：三名敌人先各自挂上增益，剑分支再「先驱散后攻击」。
        # 事件顺序断言：每个目标的驱散事件发生在其伤害事件之前。
        for seed in range(1, 30):
            battle = _battle(
                seed, rounds=1, kind="sword", cz_speed=10, enemy_buff=True)
            names = {u.unit_id: u.name for u in battle.context.units.values()}
            sequence: list[tuple[str, str]] = []  # (dispel|damage, 目标名)

            def on_removed(event):
                payload = dict(event.payload or {})
                if payload.get("removal_reason") == "DISPEL":
                    sequence.append(
                        ("dispel", names.get(event.target_id)))

            def on_dealt(event):
                payload = dict(event.payload or {})
                if payload.get("source_skill_id") == SKILL_ID:
                    sequence.append(
                        ("damage", names.get(event.target_id)))

            bus = battle.context.event_bus
            bus.subscribe(EventType.STATE_REMOVED, on_removed)
            bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
            battle.run()
            damaged = [t for kind, t in sequence if kind == "damage"]
            if not damaged:
                continue
            dispelled = [t for kind, t in sequence if kind == "dispel"]
            self.assertEqual(set(dispelled), set(damaged))
            self.assertEqual(len(dispelled), len(damaged), sequence)
            self.assertEqual(len(damaged), 2)
            # 先驱散再攻击：每个目标的 dispel 排在它自己的 damage 之前
            seen: dict[str, str] = {}
            for kind, target in sequence:
                if kind == "dispel":
                    self.assertNotIn(target, seen, sequence)
                    seen[target] = "dispel"
                else:
                    self.assertEqual(
                        seen.get(target), "dispel", sequence)
            return
        self.fail("30 个种子里应有一次发动")

    def test_undamaged_enemy_keeps_buff(self):
        for seed in range(1, 40):
            battle = _battle(
                seed, rounds=1, kind="sword", cz_speed=10, enemy_buff=True)
            names = {u.unit_id: u.name for u in battle.context.units.values()}
            enemy_ids = {uid for uid, name in names.items()
                         if name in ENEMIES}
            hits = 0
            snapshots: list[dict] = []

            def on_dealt(event):
                nonlocal hits
                payload = dict(event.payload or {})
                if payload.get("source_skill_id") != SKILL_ID:
                    return
                hits += 1
                snapshots.append({
                    names[uid]: len(battle.context.states.find(
                        owner_id=uid, state_id="arena_outgoing_up"))
                    for uid in enemy_ids
                })

            battle.context.event_bus.subscribe(
                EventType.DAMAGE_DEALT, on_dealt)
            battle.run()
            if not snapshots:
                continue
            final = snapshots[-1]
            damaged_total = sum(1 for count in final.values() if count == 0)
            self.assertEqual(damaged_total, 2, final)
            keepers = [name for name, count in final.items() if count == 1]
            self.assertEqual(len(keepers), 1, final)
            return
        self.fail("40 个种子里应有一次发动")


# ---------------------------------------------------------------------------
# 刀：自身兵刃增伤 15%/层，持续至战斗结束
# ---------------------------------------------------------------------------


class BladeBranchTests(unittest.TestCase):
    def test_self_buff_stacks_and_persists(self):
        for seed in range(1, 30):
            recorder, battle = _run(seed, rounds=4, kind="blade")
            casts = len(_casts(recorder))
            if casts < 2:
                continue
            text = _report(battle)
            self.assertIn("曹彰 获得状态【造成伤害增加】", text)
            self.assertIn("的状态【造成伤害增加】被刷新（2 层）", text)
            # 兵刃类型过滤 + 不可移除 + 持续到终局：无到期、无移除行
            self.assertNotIn("【造成伤害增加】】到期", text)
            self.assertNotIn("曹彰 的状态【造成伤害增加】被移除", text)
            self.assertNotIn("曹彰 的状态【造成伤害增加】被驱散", text)
            return
        self.fail("30 个种子里应有两层叠加")

    def test_self_buff_damage_type_weapon_and_no_expiry(self):
        for seed in range(1, 30):
            recorder, battle = _run(seed, rounds=4, kind="blade")
            if not _casts(recorder):
                continue
            buff_applied = [
                entry for entry in recorder.applied
                if entry[1] == "曹彰" and entry[2] == "arena_outgoing_up"
            ]
            self.assertTrue(buff_applied)
            # duration 99：4 回合内不到期
            self.assertEqual(
                [entry for entry in recorder.expired
                 if entry[1] == "曹彰"], [])
            return
        self.fail("30 个种子里应有一次发动")


# ---------------------------------------------------------------------------
# 长兵：虚弱 2 回合、失手率 30%
# ---------------------------------------------------------------------------


class PoleBranchTests(unittest.TestCase):
    def test_weakness_applied_two_rounds(self):
        for seed in range(1, 40):
            recorder, battle = _run(seed, rounds=4, kind="pole")
            if not _casts(recorder):
                continue
            weak = [entry for entry in recorder.applied
                    if entry[2] == "weakness"]
            self.assertTrue(weak)
            for round_no, target, _, duration in weak:
                self.assertIn(target, ENEMIES)
                self.assertEqual(duration, 2)
            # 2 回合后到期
            for round_no, target, state_id in recorder.expired:
                if state_id == "weakness":
                    self.assertIn((round_no - 2, target, "weakness", 2),
                                  [(r, t, s, d) for r, t, s, d in weak])
            return
        self.fail("40 个种子里应有一次发动")

    def test_weakness_zero_rate_about_30_percent(self):
        # 持有虚弱的敌人对曹彰造成的伤害按 30% 归零；无虚弱时恒不归零。
        zeroed = total = 0
        plain_zeroed = plain_total = 0
        cz_id = None
        for seed in range(1, 61):
            battle = _battle(seed, rounds=5, kind="pole", cz_troops=600000)
            if cz_id is None:
                cz_id = [u.unit_id for u in battle.context.units.values()
                         if u.name == "曹彰"][0]
            weak_holders: set[str] = set()

            def on_applied(event, holders=weak_holders):
                payload = dict(event.payload or {})
                if payload.get("state_id") == "weakness":
                    holders.add(event.target_id)

            def on_expired(event, holders=weak_holders):
                payload = dict(event.payload or {})
                if payload.get("state_id") == "weakness":
                    holders.discard(event.target_id)

            def on_dealt(event, holders=weak_holders):
                nonlocal zeroed, total, plain_zeroed, plain_total
                if event.target_id != cz_id:
                    return
                payload = dict(event.payload or {})
                if payload.get("source_skill_id"):
                    return  # 只统计普攻（无战法溯源的敌人普攻）
                if event.actor_id in holders:
                    total += 1
                    zeroed += int(float(payload.get("damage") or 0) == 0)
                else:
                    plain_total += 1
                    plain_zeroed += int(
                        float(payload.get("damage") or 0) == 0)

            bus = battle.context.event_bus
            bus.subscribe(EventType.STATE_APPLIED, on_applied)
            bus.subscribe(EventType.STATE_EXPIRED, on_expired)
            bus.subscribe(EventType.DAMAGE_DEALT, on_dealt)
            battle.run()
        self.assertGreater(total, 30, "虚弱覆盖下应有足量普攻样本")
        ratio = zeroed / total
        self.assertGreaterEqual(ratio, 0.15, ratio)
        self.assertLessEqual(ratio, 0.45, ratio)
        # 无虚弱窗口不归零（兵刃普攻打不死、无规避来源）
        self.assertGreater(plain_total, 30)
        self.assertEqual(plain_zeroed, 0)


# ---------------------------------------------------------------------------
# 弓：60% 三人 / 40% 两人，每次恰好其一
# ---------------------------------------------------------------------------


class BowBranchTests(unittest.TestCase):
    def test_target_count_is_exactly_two_or_three(self):
        counts = {2: 0, 3: 0}
        for seed in range(1, SEED_SPAN + 1):
            recorder, _ = _run(seed, rounds=3, kind="bow")
            for round_no, targets in recorder.cast_target_sets().items():
                # 每回合可能多次发动（不同批目标合并会串批，用战报核对）
                counts.setdefault(len(set(targets)), 0)
                counts[len(set(targets))] = counts.get(
                    len(set(targets)), 0) + 1
        self.assertEqual(set(counts), {2, 3}, counts)

    def test_three_target_ratio_about_60_percent(self):
        # 用战报按「发动」行拆批：每行发动恰好打出 2 或 3 个目标
        three = two = 0
        for seed in range(1, 81):
            battle = _battle(seed, rounds=3, kind="bow")
            battle.run()
            text = render_report(battle.context, battle.scheduler.records)
            lines = text.splitlines()
            for index, line in enumerate(lines):
                if "发动【五兵之烈】" not in line:
                    continue
                victims = 0
                for follow in lines[index + 1:index + 6]:
                    if "的【五兵之烈】对 " in follow and " 造成" in follow:
                        victims += 1
                    elif "发动【五兵之烈】" in follow:
                        break
                if victims in (2, 3):
                    if victims == 3:
                        three += 1
                    else:
                        two += 1
        total = three + two
        self.assertGreater(total, 60, (three, two))
        ratio = three / total
        self.assertGreaterEqual(ratio, 0.42, ratio)
        self.assertLessEqual(ratio, 0.78, ratio)


# ---------------------------------------------------------------------------
# 其余武器 / 未装备：降防锚点
# ---------------------------------------------------------------------------


class DefenseReductionTests(unittest.TestCase):
    def _first_reduction_percent(self, attack, kind=None, seeds=80):
        for seed in range(1, seeds):
            battle = _battle(
                seed, rounds=2, kind=kind, cz_attack=attack)
            battle.run()
            text = render_report(battle.context, battle.scheduler.records)
            for line in text.splitlines():
                if "统率 降低当前值" in line:
                    # ……的65.0%（500.0 → 175.0）……
                    segment = line.split("的")[1].split("（")[0]
                    return seed, line.strip(), float(
                        segment.replace("%", ""))
        return None, None, None

    def test_anchor_449_47_gives_65_percent(self):
        seed, line, percent = self._first_reduction_percent(449.47)
        self.assertIsNotNone(line)
        self.assertEqual(percent, 65.0, line)

    def test_cap_75_percent_at_604_5_and_above(self):
        for attack in (604.5, 700.0):
            seed, line, percent = self._first_reduction_percent(attack)
            self.assertIsNotNone(line)
            self.assertEqual(percent, 75.0, f"attack={attack} {line}")

    def test_floor_36_percent_at_zero_attack(self):
        seed, line, percent = self._first_reduction_percent(0.0)
        self.assertIsNotNone(line)
        self.assertEqual(percent, 36.0, line)

    def test_unequipped_same_as_other(self):
        for kind in ("other", None):
            seed, line, percent = self._first_reduction_percent(449.47, kind)
            self.assertIsNotNone(line)
            self.assertEqual(percent, 65.0, f"kind={kind} {line}")

    def test_reduction_last_two_rounds(self):
        for seed in range(1, 60):
            battle = _battle(seed, rounds=5, kind=None, cz_attack=300)
            names = {u.unit_id: u.name for u in battle.context.units.values()}
            applied = []
            expired = []
            bus = battle.context.event_bus
            bus.subscribe(EventType.STATE_APPLIED, lambda e: applied.append(
                (e.round_no, names.get(e.target_id),
                 dict(e.payload or {}).get("state_id"))))
            # 属性修饰到期事件：runtime_attribute_bonus
            bus.subscribe(EventType.STATE_EXPIRED, lambda e: expired.append(
                (e.round_no, names.get(e.target_id),
                 dict(e.payload or {}).get("state_id"))))
            battle.run()
            attrs = [entry for entry in applied
                     if entry[2] == "runtime_attribute_bonus"]
            if not attrs:
                continue
            self.assertTrue(all(entry[1] in ENEMIES for entry in attrs))
            # 持续 2 回合：施加回合 + 2 出现到期
            gone = [entry for entry in expired
                    if entry[2] == "runtime_attribute_bonus"]
            self.assertTrue(gone, "降防 2 回合后应到期")
            return
        self.fail("60 个种子里应有一次降防")

    def test_no_cross_branch_leakage(self):
        expectations = {
            "sword": ("虚弱", "属性修饰", "造成伤害增加"),
            "pole": ("属性修饰", "造成伤害增加"),
            "bow": ("虚弱", "属性修饰", "造成伤害增加"),
        }
        for kind, banned in expectations.items():
            for seed in range(1, 25):
                recorder, battle = _run(seed, rounds=2, kind=kind)
                if not _casts(recorder):
                    continue
                text = _report(battle)
                for fragment in banned:
                    self.assertNotIn(
                        fragment, text, f"kind={kind} 不应出现 {fragment}")
                break


if __name__ == "__main__":
    unittest.main()

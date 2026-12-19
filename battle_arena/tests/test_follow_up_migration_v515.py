# -*- coding:utf-8 -*-
"""v5.15「造成伤害并使其 XX」迁移——真实库条目的 ``damage.follow_up`` 行为。

用户裁决（2026-12-19）：
- 只绑定突击类战法，以及描述里明确写「对 xx 造成伤害，且对受到伤害的目标
  xx」的战法——库内即 6 个突击（当锋摧决 / 速乘其利 / 暴戾无仁 / 勇冠三军 /
  止戈为武 / 摧锋断刃）+ 梦·威震华夏；
- 梦·威震华夏修正为只作用于受到伤害的目标；
- 威震华夏的缴械 / 计穷改为对每名敌军独立判定（不与伤害绑定）；
- 高橹连营「受到伤害提高」补上缺的 50%（见 test_gao_lu_lian_ying.py）。

全部读真实 ``data/skills.json`` 条目（只在副本上把发动率钉成 100%）。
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
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

LIB = json.loads(
    (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
)["skill_library"]

# 原生突击战法 → 绑定的状态
NATIVE = {
    "dang_feng_cui_jue": "false_report",
    "su_cheng_qi_li": "silence",
    "bao_li_wu_ren": "confusion",
    "yong_guan_san_jun": "stun",
    "zhi_ge_wei_wu": "disarm",
}
MENG = "meng_wei_zhen_hua_xia"
WEI = "wei_zhen_hua_xia"
CUI = "cui_feng_duan_ren"
NATIVE_KEYS = ("damage", "damages", "apply_states", "recovery", "effects",
               "prepare_effects")


def _entry(skill_id, **overrides):
    skill = json.loads(json.dumps(LIB[skill_id]))
    skill["id"] = skill_id
    skill.update(overrides)
    return skill


def _g(name, position="COMMANDER", *, speed=100, troops=100000, **extra):
    base = {
        "name": name, "position": position, "attack": 100, "defense": 100,
        "speed": speed, "intelligence": 100, "troops": troops,
    }
    base.update(extra)
    return base


# 规避探针：战前给自己挂规避，生效概率由参数决定（缴械 / 规避等原生概率
# 状态由状态自身判定，effect_chance 是它的原生参数）。
def _evasion(effect_chance, skill_id="evade_self"):
    return {
        "id": skill_id, "name": "规避探针", "type": "COMMAND", "target": "SELF",
        "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [{
            "type": "state", "state_id": "evasion", "target": "SELF",
            "duration": 9, "removable": True, "effect_chance": effect_chance,
        }]}],
    }


# 副将战前给友军施加护卫（兵刃范围）——携带者自己成为护卫来源。
ESCORT_WEAPON = {
    "id": "escort_weapon", "name": "护卫施加", "type": "COMMAND",
    "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "escort", "target": "FIXED_ALL_ALLIES",
         "duration": 9, "removable": True, "redirect_damage_types": ["WEAPON"]},
    ]}],
}


def _battle(library, team_a, team_b, *, rounds=1, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed, "skill_library": library,
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _events(battle, name, **filters):
    out = []
    for event in battle.context.event_bus.history:
        if event.event_type.name != name:
            continue
        payload = event.payload or {}
        if all(payload.get(key) == value for key, value in filters.items()):
            out.append(event)
    return out


def _hits(battle, skill_id):
    """某战法造成的伤害：[(回合, 目标, 伤害)]。"""

    return [
        (event.round_no, event.target_id, int((event.payload or {}).get("damage") or 0))
        for event in _events(battle, "DAMAGE_DEALT", source_skill_id=skill_id)
    ]


def _prevented(battle, skill_id):
    """某战法被规避的伤害目标：[目标]。"""

    return [
        event.target_id
        for event in _events(battle, "DAMAGE_PREVENTED", source_skill_id=skill_id)
    ]


def _applied(battle, state_id):
    """某状态的施加事件：[(回合, 目标)]。"""

    return [
        (event.round_no, event.target_id)
        for event in _events(battle, "STATE_APPLIED", state_id=state_id)
    ]


def _normal_attack_landed(battle):
    """甲的普攻是否造成了伤害（无来源战法的伤害事件）。"""

    return [
        event for event in _events(battle, "DAMAGE_DEALT")
        if event.actor_id == "A1"
        and not (event.payload or {}).get("source_skill_id")
    ]


class _ChanceLog:
    """记录每次概率判定的概率值；``force`` 不为 None 时判定结果恒为它。"""

    def __init__(self, battle, force=None):
        self.values = []
        self.force = force
        random = battle.context.random
        original = random.chance

        def wrapped(probability, _original=original):
            self.values.append(float(probability))
            if self.force is not None:
                return self.force
            return _original(probability)

        random.chance = wrapped


def _assault_battle(skill_id, enemy, library_extra=None, *, seed=7):
    """甲携带真实突击战法（发动率钉 100%）对一名敌军打满 1 回合。"""

    return _battle(
        {skill_id: _entry(skill_id, activation_chance=1.0), **(library_extra or {})},
        [_g("甲", speed=300, carried_skills=[skill_id])],
        [enemy()],
        seed=seed,
    )


def _strike_battle(skill_id, enemies):
    """甲携带真实突击战法（发动率钉 100%），不走完整战斗。"""

    return _battle(
        {skill_id: _entry(skill_id, activation_chance=1.0)},
        [_g("甲", speed=300, carried_skills=[skill_id])],
        enemies,
    )


def _strike(battle, target_name):
    """以 target_name 为普攻目标触发甲的突击（调度器的突击入口）。"""

    target = next(unit for unit in battle.context.units.values()
                  if unit.name == target_name)
    battle.scheduler.run_assault_skills(
        battle.context.units["A1"], target.unit_id)


def _find_evaded_strike(skill_id, state_id):
    """找一个「普攻命中、但这一击被规避」的种子（规避 50%）。"""

    for seed in range(1, 80):
        battle = _assault_battle(
            skill_id,
            lambda: _g("乙", speed=50, carried_skills=["evade_self"]),
            {"evade_self": _evasion(0.5)},
            seed=seed,
        )
        battle.run()
        if (_normal_attack_landed(battle) and _prevented(battle, skill_id)
                and not _hits(battle, skill_id)):
            return battle
    return None


class AssaultEntryShapeTests(unittest.TestCase):
    """数据形状：状态挪进伤害条目的 follow_up，apply_states 键消失。"""

    def test_native_entries_carry_state_in_follow_up(self) -> None:
        for skill_id, state_id in NATIVE.items():
            with self.subTest(skill=skill_id):
                skill = LIB[skill_id]
                self.assertEqual(skill["type"], "ASSAULT")
                self.assertNotIn("apply_states", skill)
                self.assertEqual(skill["damage"][0]["follow_up"], [{
                    "type": "state", "state_id": state_id,
                    "expires_round": 1, "removable": True,
                }])

    def test_cui_feng_binds_outgoing_down_to_each_strike(self) -> None:
        group = LIB[CUI]["actions"][0]["actions"][0]
        self.assertEqual(group["type"], "group")
        self.assertEqual(len(group["actions"]), 1, "伤害与状态不再是并列的两个动作")
        damage = group["actions"][0]
        self.assertEqual(damage["type"], "damage")
        state = damage["follow_up"][0]
        self.assertEqual(state["state_id"], "arena_outgoing_down")
        self.assertEqual(state["target_attribute_below_actor"], "ATTACK")
        self.assertEqual(state["stack_mode"], "accumulate")
        self.assertNotIn("target", state)

    def test_meng_wei_zhen_is_template_with_override_branches(self) -> None:
        skill = LIB[MENG]
        self.assertEqual(skill["preparation"], "REQUIRED")
        for key in NATIVE_KEYS:
            self.assertNotIn(
                key, skill,
                "猛攻挪进施放次数分支后是纯 actions 条目——"
                "按 v4.81 选取规则不再进入 parity 金样",
            )
        conditional = skill["actions"][0]
        # v5.16：伤害与恐惧只写一遍——顶层动作模板 + 分支 overrides。
        self.assertEqual(len(conditional["actions"]), 1)
        template = conditional["actions"][0]
        self.assertEqual(template["type"], "damage")
        self.assertEqual(template["damage_type"], "WEAPON")
        self.assertEqual(template["coefficient"], 1.8)
        self.assertEqual(template["target"], "FIXED_ALL_ENEMIES")
        fear = template["follow_up"][0]
        self.assertEqual(fear["state_id"], "fear")
        self.assertNotIn("target", fear, "恐惧目标恒 = 受到这次伤害的目标")
        self.assertEqual(
            fear["target_attributes_sum_below_actor"], ["ATTACK", "INTELLIGENCE"]
        )
        self.assertEqual(fear["effect_chance"], 1.0, "模板 = 第 1 次施放")
        branches = conditional["branches"]
        self.assertEqual(len(branches), 5)
        for branch in branches:
            self.assertTrue(branch["retarget"])
            self.assertNotIn("actions", branch, "v5.16：分支不再各带完整动作")
        for index, chance in enumerate([None, 0.75, 0.5, 0.25]):
            branch = branches[index]
            self.assertEqual(
                branch["conditions"],
                {"cast_count_min": index + 1, "cast_count_max": index + 1},
            )
            if chance is None:
                self.assertNotIn("overrides", branch, "第 1 次施放直接走模板")
            else:
                self.assertEqual(
                    branch["overrides"],
                    {"1.follow_up[1]": {"effect_chance": chance}},
                )
        fallback = branches[4]
        self.assertNotIn("conditions", fallback, "兜底分支：无条件命中")
        self.assertEqual(
            fallback["overrides"], {"1": {"follow_up": None}},
            "兜底分支只有猛攻、没有恐惧",
        )

    def test_wei_zhen_rolls_per_enemy(self) -> None:
        skill = LIB[WEI]
        conditional = skill["actions"][0]
        self.assertEqual(conditional["type"], "conditional")
        self.assertEqual(
            [(a["state_id"], a["target"], a["chance"])
             for a in conditional["actions"]],
            [("disarm", "FIXED_ALL_ENEMIES", 0.5),
             ("silence", "FIXED_ALL_ENEMIES", 0.5)],
            "不再是 repeat 壳的 chance_all（整队掷一次）",
        )
        commander, other = conditional["branches"]
        self.assertEqual(commander["conditions"], {"owner_position": "COMMANDER"})
        self.assertEqual(
            commander["overrides"],
            {"1": {"chance": 0.65}, "2": {"chance": 0.65}},
        )
        self.assertTrue(commander["retarget"] and other["retarget"])
        self.assertNotIn("overrides", other)
        # 猛攻仍是原生 damages：缴械 / 计穷不与伤害绑定
        self.assertEqual(skill["damages"][0]["coefficient"], 1.8)


class AssaultEntryBindingTests(unittest.TestCase):
    """绑定后的行为：伤害真实发生才施加。"""

    def test_evaded_strike_applies_no_state(self) -> None:
        # 用户例：a 对 b 发动当锋摧决，b 规避了伤害，伪报就无法施加。
        for skill_id, state_id in NATIVE.items():
            with self.subTest(skill=skill_id):
                battle = _find_evaded_strike(skill_id, state_id)
                self.assertIsNotNone(
                    battle, "80 个种子里应存在「普攻命中、这一击被规避」的组合")
                self.assertEqual(len(_normal_attack_landed(battle)), 1)
                self.assertEqual(_prevented(battle, skill_id), ["B1"])
                self.assertEqual(_applied(battle, state_id), [])
                self.assertEqual(
                    battle.context.states.find(owner_id="B1", state_id=state_id),
                    [],
                )

    def test_target_killed_by_the_strike_gets_no_state(self) -> None:
        # 一击打死敌方副将（主将还在，战斗继续）：改写前同组的状态动作会把
        # 状态上到尸体上；绑定后跳过。用调度器的突击入口指定普攻目标。
        # （打死主将时战斗直接结束，两种写法都不会施加——区分不出来。）
        for skill_id, state_id in NATIVE.items():
            with self.subTest(skill=skill_id):
                big = _strike_battle(skill_id, [_g("丙"), _g("丁", "DEPUTY_1")])
                _strike(big, "丁")
                strike = _hits(big, skill_id)[0][2]
                self.assertEqual(_applied(big, state_id), [(0, "B2")],
                                 "扛得住时：这一击照常施加")
                small = _strike_battle(
                    skill_id, [_g("丙"), _g("丁", "DEPUTY_1", troops=strike // 2)])
                _strike(small, "丁")
                self.assertFalse(small.context.units["B2"].is_alive)
                self.assertTrue(small.scheduler._is_finalized() is False,
                                "主将还在，战斗继续")
                self.assertEqual(len(_hits(small, skill_id)), 1, "这一击照常结算")
                self.assertEqual(_applied(small, state_id), [],
                                 "目标被这一击打死，不再对其施加")
                self.assertEqual(
                    small.context.states.find(owner_id="B2", state_id=state_id),
                    [], "尸体上不留状态实例",
                )

    def test_landed_strike_applies_state_to_strike_target(self) -> None:
        # 乙带 100% 规避、丙是普通目标：找普攻选中丙的种子，状态跟着这一击落到丙。
        enemies = [
            _g("乙", speed=50, carried_skills=["evade_self"]),
            _g("丙", "DEPUTY_1", speed=40),
        ]
        for skill_id, state_id in NATIVE.items():
            with self.subTest(skill=skill_id):
                found = None
                for seed in range(1, 40):
                    battle = _battle(
                        {skill_id: _entry(skill_id, activation_chance=1.0),
                         "evade_self": _evasion(1.0)},
                        [_g("甲", speed=300, carried_skills=[skill_id])],
                        enemies, seed=seed,
                    )
                    battle.run()
                    hits = _hits(battle, skill_id)
                    if _normal_attack_landed(battle) and hits:
                        found = (battle, hits)
                        break
                self.assertIsNotNone(found, "应存在普攻选中丙的种子")
                battle, hits = found
                self.assertEqual([target for _, target, _ in hits], ["B2"])
                self.assertEqual(_applied(battle, state_id), [(1, "B2")])


class CuiFengDuanRenTests(unittest.TestCase):
    """摧锋断刃：造成伤害降低与每一击的伤害绑定。"""

    def test_only_landed_strikes_apply_outgoing_down(self) -> None:
        found = None
        for seed in range(1, 80):
            battle = _assault_battle(
                CUI,
                lambda: _g("乙", speed=50, attack=50, carried_skills=["evade_self"]),
                {"evade_self": _evasion(0.5)},
                seed=seed,
            )
            battle.run()
            landed = _hits(battle, CUI)
            prevented = _prevented(battle, CUI)
            if (_normal_attack_landed(battle) and prevented
                    and len(landed) + len(prevented) == 3):
                found = (battle, landed, prevented)
                break
        self.assertIsNotNone(found, "应存在「三次攻击部分被规避」的种子")
        battle, landed, prevented = found
        self.assertGreaterEqual(len(landed), 1)
        applied = _applied(battle, "arena_outgoing_down")
        self.assertEqual(
            [target for _, target in applied], ["B1"] * len(landed),
            "命中的每一击各施加一次；被规避的那一击不施加"
            "（改写前恒为 3 次，与是否命中无关）",
        )
        # 与伤害一一对应：每次施加都紧跟在一次伤害之后
        hit_sequences = [
            event.sequence for event in _events(battle, "DAMAGE_DEALT", source_skill_id=CUI)
        ]
        apply_sequences = [
            event.sequence
            for event in _events(battle, "STATE_APPLIED", state_id="arena_outgoing_down")
        ]
        self.assertEqual(len(hit_sequences), len(landed))
        for hit, applied_at in zip(hit_sequences, apply_sequences):
            self.assertLess(hit, applied_at)


class MengWeiZhenHuaXiaTests(unittest.TestCase):
    """梦·威震华夏：恐惧只作用于受到猛攻伤害的目标。"""

    def _cast(self, enemies, library_extra=None, *, rounds=8, seed=7,
              position="COMMANDER"):
        caster = _g("梦关羽", position, speed=300, attack=1000, intelligence=1000,
                    inherent_skill=MENG)
        team = [caster] if position == "COMMANDER" else [
            _g("主将", speed=400), caster]
        return _battle(
            {MENG: _entry(MENG, activation_chance=1.0), **(library_extra or {})},
            team, enemies, rounds=rounds, seed=seed,
        )

    def test_fear_chance_decays_with_cast_count(self) -> None:
        # 恐惧的生效概率是它的原生参数（runtime_params["probability"]）：
        # 挂到目标身上，等目标尝试发动战法时才掷骰——不是施加时掷。
        battle = self._cast([_g("乙", speed=50), _g("丙", "DEPUTY_1"),
                             _g("丁", "DEPUTY_2")])
        seen = []

        def on_applied(event):
            if (event.payload or {}).get("state_id") != "fear":
                return
            instance = battle.context.states.find(
                owner_id=event.target_id, state_id="fear")[-1]
            seen.append((
                event.round_no, event.target_id,
                getattr(instance.runtime_params, "probability", None),
            ))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
        battle.run()
        self.assertEqual(
            seen,
            [(2, "B1", 1.0), (2, "B2", 1.0), (2, "B3", 1.0),
             (4, "B1", 0.75), (4, "B2", 0.75), (4, "B3", 0.75),
             (6, "B1", 0.5), (6, "B2", 0.5), (6, "B3", 0.5),
             (8, "B1", 0.25), (8, "B2", 0.25), (8, "B3", 0.25)],
            "恐惧的生效概率按施放次数 100% / 75% / 50% / 25%",
        )
        self.assertEqual(
            battle.context.metadata["arena_cast_counts"][f"A1:{MENG}"], 4)

    def test_fear_only_on_targets_that_took_the_damage(self) -> None:
        battle = self._cast(
            [_g("乙", speed=50, carried_skills=["evade_self"]),
             _g("丙", "DEPUTY_1"), _g("丁", "DEPUTY_2")],
            {"evade_self": _evasion(1.0)},
            rounds=2,
        )
        battle.run()
        self.assertEqual([target for _, target, _ in _hits(battle, MENG)],
                         ["B2", "B3"], "乙规避了猛攻")
        self.assertEqual(_prevented(battle, MENG), ["B1"])
        self.assertEqual([target for _, target in _applied(battle, "fear")],
                         ["B2", "B3"], "规避了猛攻的敌军不获得恐惧")

    def test_fear_still_filtered_by_attribute_sum(self) -> None:
        battle = self._cast(
            [_g("乙", speed=50),
             _g("丁", "DEPUTY_1", attack=5000, intelligence=5000)],
            rounds=2,
        )
        battle.run()
        self.assertEqual([target for _, target, _ in _hits(battle, MENG)],
                         ["B1", "B2"], "两人都受到猛攻")
        self.assertEqual([target for _, target in _applied(battle, "fear")],
                         ["B1"], "武力与智力之和不低于自身的敌军不获得恐惧")

    def test_fear_follows_escort_redirect(self) -> None:
        battle = self._cast(
            [_g("乙", speed=50), _g("丙", "DEPUTY_1", carried_skills=["escort_weapon"])],
            {"escort_weapon": ESCORT_WEAPON},
            rounds=2,
        )
        battle.run()
        self.assertEqual([target for _, target, _ in _hits(battle, MENG)],
                         ["B2", "B2"], "乙的猛攻转给护卫来源丙")
        self.assertEqual([target for _, target in _applied(battle, "fear")],
                         ["B2"], "恐惧跟随实际受伤的护卫来源，乙不获得")

    def test_forced_cast_before_any_count_has_damage_but_no_fear(self) -> None:
        battle = self._cast([_g("乙", speed=50), _g("丙", "DEPUTY_1"),
                             _g("丁", "DEPUTY_2")])
        runtime = next(
            r for r in battle.context.skill_runtimes.values()
            if r.definition.skill_id == MENG and r.owner_id == "A1"
        )
        battle.scheduler.force_cast_skill(runtime)
        self.assertEqual(len(_hits(battle, MENG)), 3, "兜底分支：猛攻照常")
        self.assertEqual(_applied(battle, "fear"), [])

    def test_fifth_cast_has_damage_but_no_fear(self) -> None:
        battle = self._cast([_g("乙", speed=50), _g("丙", "DEPUTY_1"),
                             _g("丁", "DEPUTY_2")], rounds=2)
        # 已成功施放 4 次：下一次是第 5 次（恐惧概率 100% - 4×25% = 0）
        battle.context.metadata["arena_cast_counts"] = {f"A1:{MENG}": 4}
        battle.run()
        self.assertEqual(
            [(r, target) for r, target, _ in _hits(battle, MENG)],
            [(2, "B1"), (2, "B2"), (2, "B3")],
        )
        self.assertEqual(_applied(battle, "fear"), [])
        self.assertEqual(
            battle.context.metadata["arena_cast_counts"][f"A1:{MENG}"], 5)


class WeiZhenHuaXiaTests(unittest.TestCase):
    """威震华夏：缴械 / 计穷对每名敌军独立判定，且不与猛攻绑定。"""

    ENEMIES = [_g("乙", speed=50), _g("丙", "DEPUTY_1"), _g("丁", "DEPUTY_2")]

    def _cast(self, position, enemies=None, library_extra=None, *, rounds=8,
              force=None):
        guan = _g("关羽", position, speed=300, attack=1000, intelligence=1000,
                  inherent_skill=WEI)
        team = [guan] if position == "COMMANDER" else [_g("主将", speed=400), guan]
        battle = _battle(
            {WEI: _entry(WEI, activation_chance=1.0), **(library_extra or {})},
            team, self.ENEMIES if enemies is None else enemies, rounds=rounds,
            seed=7,
        )
        return battle, _ChanceLog(battle, force=force)

    def test_deputy_rolls_fifty_percent_per_enemy(self) -> None:
        battle, log = self._cast("DEPUTY_1")
        battle.run()
        self.assertEqual(log.values, [0.5] * 24, "4 次施放 × 3 名敌军 × 2 种状态")
        by_round = {}
        for round_no, target in _applied(battle, "disarm"):
            by_round.setdefault(round_no, set()).add(target)
        partial = [targets for targets in by_round.values()
                   if 0 < len(targets) < 3]
        self.assertTrue(
            partial,
            "逐目标判定：会出现只有部分敌军缴械（整队掷一次时只会全中或全不中）",
        )
        silence = {}
        for round_no, target in _applied(battle, "silence"):
            silence.setdefault(round_no, set()).add(target)
        self.assertTrue(
            any(by_round[r] != silence.get(r, set()) for r in by_round),
            "缴械与计穷各自独立判定，落点可以不同",
        )

    def test_commander_rolls_sixty_five_percent(self) -> None:
        battle, log = self._cast("COMMANDER")
        battle.run()
        self.assertEqual(log.values, [0.65] * 24, "自身为主将时提升至 65%")

    def test_not_bound_to_damage(self) -> None:
        # 乙规避了猛攻，它的缴械 / 计穷判定照常掷（不绑定）：判定强制全过时
        # 乙同样被缴械、计穷。
        enemies = [
            dict(self.ENEMIES[0], carried_skills=["evade_self"]),
            *self.ENEMIES[1:],
        ]
        battle, log = self._cast(
            "COMMANDER", enemies, {"evade_self": _evasion(1.0)},
            rounds=2, force=True,
        )
        battle.run()
        self.assertEqual(_prevented(battle, WEI), ["B1"], "乙规避了猛攻")
        # 2 回合内只施放一次（第 1 回合准备不掷）：3 名敌军 × 2 种状态
        self.assertEqual(log.values, [0.65] * 6)
        for state_id in ("disarm", "silence"):
            self.assertEqual([target for _, target in _applied(battle, state_id)],
                             ["B1", "B2", "B3"])


if __name__ == "__main__":
    unittest.main()

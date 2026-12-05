# -*- coding:utf-8 -*-
"""<战法名>（<类型>，vX.XX，YYYY-MM-DD 用户口径，<归属：某武将候选自带 / 自创>）。

描述："<逐字照抄战法描述>"（<受X影响：a=…, b=…, c=…>）

口径（每条原文片段对应一个 test，改口径时两处一起改）：
- ① "自身无法普通攻击" = 战前给自己挂 disarm            → test_pre_battle_states
- ② "获得30%倒戈"       = 战前给自己挂 weapon_lifesteal   → test_pre_battle_states
- ③ "每回合有80%概率（受武力影响）" = ACTION_START_SKILLS（携带者行动开始，见 rules R6），
                              概率 = 0.8×(武力+1600)/1600   → test_action_start_chance_formula
- ④ "对敌军全体造成兵刃伤害（伤害率116%）" = damage WEAPON 1.16 → FIXED_ALL_ENEMIES
                                                        → test_action_start_aoe_damage
- 负向：触发器里写错键会报错；条目顶层写错键不会报错（靠 validate_skills.py）
                                                        → SkillValidationTests

本文件以「万军取将」为可运行示例。复制为 tests/test_<skill_id>.py 后替换：
SKILL_ID、文件头口径、三个测试类里的断言；辅助函数原样保留。
运行：.venv\\Scripts\\python.exe -X utf8 -m unittest tests.test_<skill_id>
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle, scaling
from battle_arena.config import ConfigError, parse_config, parse_skill_spec
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "wan_jun_qu_jiang"     # ← 战法 ID（skills.json 的键）
MAX_ROUNDS = 2


# ---------- 取条目 ----------


def _entry(skill_id: str = SKILL_ID) -> dict:
    """读真实库里的条目（深拷贝）并补 id——测的就是入库后的数据。"""
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    skill = json.loads(json.dumps(raw["skill_library"][skill_id]))
    skill["id"] = skill_id
    return skill


def _library() -> tuple[dict, dict]:
    """整库 + special_states。被测战法依赖库内其他状态 / 战法时，
    传给 _battle(skills=..., special_states=...)。用到特殊状态
    （虎嗔 / 长焰 / 龙胆 / 破绽…）时必须把 special_states 一起传——
    不传会走内置兜底定义，与库内定义不一定一致（虎嗔兜底曾漏伤害率）。"""
    raw = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
    return raw["skill_library"], raw.get("special_states")


# ---------- 组阵容 ----------


def _general(name: str, position: str = "COMMANDER", **extra) -> dict:
    """内联武将。注意两点：武力/统率/速度/智力会被兵种适性放大或缩小
    （S 约 ×1.2），魅力/政治不受适性影响——断言数值要读实时属性，别用这里写的数。"""
    general = {
        "name": name, "position": position, "troops": 10000,
        "attack": 100, "defense": 100, "speed": 100, "intelligence": 100,
        "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"},
    }
    general.update(extra)
    return general


def _battle(team_a: list[dict], team_b: list[dict], *, skills: dict | None = None,
            special_states: dict | None = None, max_rounds: int = MAX_ROUNDS,
            seed: int = 5):
    """skills 缺省只放被测战法，避免库里其他战法干扰；内联武将的
    inherent_skill / carried_skills / inherent_skill 用这些 id 引用。"""
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed,
        "skill_library": skills if skills is not None else {SKILL_ID: _entry()},
        "special_states": special_states or {},
        "teams": [{"generals": team_a}, {"generals": team_b}],
    })
    return build_battle(config, seed=seed)


def _holder(**extra) -> dict:
    return _general("持有者", inherent_skill=SKILL_ID, speed=300, **extra)


def _enemies() -> list[dict]:
    # 武力 1：普攻几乎不造成伤害；速度 10：永远后手。
    return [
        _general("敌", attack=1, speed=10),
        _general("敌2", position="DEPUTY_1", attack=1, speed=10),
    ]


# ---------- 观察 ----------


def _unit(battle, name: str):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _collect(battle, event_type) -> list:
    """订阅一类事件并在战后取回。必须在 run() 之前调用：
    需要战中数值（发动率加成、在场状态）的断言只能在回调里取，战后已清场。"""
    events: list = []
    battle.context.event_bus.subscribe(event_type, lambda e: events.append(e))
    return events


def _by_skill(events: list, skill_id: str = SKILL_ID) -> list:
    """只留来源是该战法的事件（伤害 / 治疗 / 施加状态事件都带 source_skill_id）。

    必须在 battle.run() **之后**调用：它返回的是新列表，战前调用会把一份空拷贝
    固定下来（模板初版就犯过这个错）。"""
    return [e for e in events if (e.payload or {}).get("source_skill_id") == skill_id]


def _states_applied_to(events: list, unit) -> list[str]:
    return [(e.payload or {}).get("state_id") for e in events
            if e.target_id == unit.unit_id]


def _forced_chance(battle, expected: float | None = None, *, always: bool = False) -> list:
    """接管 random.chance：记录全部参与判定的概率值；等于 expected 的判定强制成功。

    用法一：把"受属性影响的概率"钉成必然触发，再数触发次数；
    用法二：expected=None 只记录，用来断言实际参与判定的概率值（公式核对）。
    """
    chances: list[float] = []
    random = battle.context.random
    original = random.chance

    def forced(probability) -> bool:
        value = float(probability)
        chances.append(value)
        if always or (expected is not None and abs(value - expected) < 1e-9):
            return True
        return original(probability)

    random.chance = forced
    return chances


# ---------- 用例 ----------


class SkillEntryTests(unittest.TestCase):
    """入库数据的形状（防止日后被误改）。"""

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "COMMAND")
        self.assertEqual([t["event"] for t in entry["triggers"]],
                         ["PRE_BATTLE_SKILL", "ACTION_START_SKILLS"])


class SkillEffectTests(unittest.TestCase):
    """逐条口径的效果：每条原文片段至少一个断言。"""

    def test_pre_battle_states(self) -> None:
        # ① 缴械 + ② 兵刃倒戈，都挂在持有者自己身上
        battle = _battle([_holder()], _enemies())
        applied = _collect(battle, EventType.STATE_APPLIED)
        normal_attacks = _collect(battle, EventType.NORMAL_ATTACK)
        battle.run()
        holder = _unit(battle, "持有者")
        states = _states_applied_to(applied, holder)
        self.assertIn("disarm", states, "① 自身无法普通攻击 = 缴械")
        self.assertIn("weapon_lifesteal", states, "② 30% 倒戈")
        self.assertEqual(
            [e for e in normal_attacks if e.actor_id == holder.unit_id], [],
            "① 持有缴械：整场没有普攻")

    def test_action_start_aoe_damage(self) -> None:
        # ③④ 每回合（持有者行动开始时），对敌军全体造成兵刃伤害 116%。
        # 时机的断言写法：记录 UNIT_ACTION_STARTED / UNIT_ACTION_ENDED，核对伤害
        # 落在持有者行动期间（见 tests/test_wan_jun_qu_jiang.py）。
        battle = _battle([_holder(attack=2000)], _enemies())   # 武力很高 → 概率封顶 100%
        damage_events = _collect(battle, EventType.DAMAGE_DEALT)
        battle.run()
        damage = _by_skill(damage_events)
        self.assertTrue(damage, "④ 携带者行动开始的兵刃应落地")
        enemies = {u.unit_id for u in battle.context.units.values()
                   if u.team_id != _unit(battle, "持有者").team_id}
        for round_no in range(1, MAX_ROUNDS + 1):
            targets = {e.target_id for e in damage if e.round_no == round_no}
            self.assertEqual(targets, enemies, f"第 {round_no} 回合：对敌军全体")
        for event in damage:
            self.assertEqual((event.payload or {}).get("damage_type"), "WEAPON", "④ 兵刃")
            self.assertAlmostEqual((event.payload or {}).get("coefficient"), 1.16, "④ 伤害率 116%")

    def test_action_start_chance_formula(self) -> None:
        # ③ 概率 = 80% × (武力 + 1600) / 1600。武力读实时值：内联的 200 会被
        # 适性放大，直接用 200 算期望会错。（回合开始时读一次武力即可——持有者
        # 没有属性增减，回合内不会变。）
        battle = _battle([_holder(attack=200)], _enemies())
        chances = _forced_chance(battle)          # 只记录，不强制
        attacks: list[float] = []
        rounds: list[int] = []

        def on_round_started(event) -> None:
            rounds.append(event.round_no)
            attacks.append(scaling.unit_attribute_value(
                battle.context, _unit(battle, "持有者"), "ATTACK"))

        battle.context.event_bus.subscribe(EventType.ROUND_STARTED, on_round_started)
        battle.run()
        self.assertEqual(rounds, list(range(1, MAX_ROUNDS + 1)))
        for round_no, attack in zip(rounds, attacks):
            expected = min(1.0, 0.8 * (attack + 1600) / 1600)
            self.assertTrue(
                any(abs(value - expected) < 1e-9 for value in chances),
                f"第 {round_no} 回合：应有 {expected:.4f} 的判定（武力 {attack:.1f}）；"
                f"实际判定值 {sorted(set(round(v, 6) for v in chances))}")


class SkillValidationTests(unittest.TestCase):
    """负向：哪些错误会在解析阶段报错、哪些不会。"""

    def test_unknown_trigger_key_is_rejected(self) -> None:
        entry = _entry()
        entry["triggers"][1]["chance_scalng"] = {"attribute": "ATTACK", "a": 1, "b": 1, "c": 1}
        with self.assertRaises(ConfigError):
            _battle([_holder()], _enemies(), skills={SKILL_ID: entry})

    def test_top_level_unknown_key_is_silently_ignored(self) -> None:
        # 条目顶层写错键不会有任何报错：把 recovery（合法键）写成 heal，解析照常
        # 通过，但这段治疗永远不会发生——这就是 scripts/validate_skills.py 第 3 项
        # 要兜底的漏洞。若框架日后开始对顶层未知键报错，把这里改成 assertRaises。
        entry = _entry()
        entry["heal"] = {"amount": 500}      # ← 应为 recovery
        spec = parse_skill_spec(
            SKILL_ID, f"$.skill_library.{SKILL_ID}", {SKILL_ID: entry})
        self.assertEqual(spec.recoveries, (), "写错的顶层键被静默忽略：没有任何治疗")


if __name__ == "__main__":
    unittest.main()

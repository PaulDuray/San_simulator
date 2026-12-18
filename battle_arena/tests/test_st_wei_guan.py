# -*- coding: utf-8 -*-
"""ST卫瓘（st_wei_guan，v5.11）+ 持节镇西。

口径（用户 2026-12-18 四项裁决）：三段加成各受施加者对应属性影响；
a/b 校准基准 = (加点后面板 × 1.2 + 20) × 1.1（×1.1 与 +20 为未来建筑
加成预留）；保「翻倍 + 三倍」两点 + floor 22 保底；「造成/受到伤害前」
含持续伤害（dot tick 也触发 BEFORE 事件）。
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
    AttributeScaling,
    parse_config,
)
from sgs_v2.battle_core.events import EventType  # noqa: E402

_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))
_SPECIAL = _LIB["special_states"]

_SKILL = _LIB["skill_library"]["st_chi_jie_zhen_xi"]
_LIB_MAP = {"st_chi_jie_zhen_xi": _SKILL}

# 卫瓘属性锚点（v5.11 解算，b=92.4）：
_CAL = {
    "ATTACK": (-124.168, 217.4, 287.4),      # (a, 面板1, 面板2)
    "INTELLIGENCE": (-116.908, 211.9, 281.9),
    "DEFENSE": (-114.268, 209.9, 279.9),
}


def _cal(panel: float) -> float:
    return (round(panel, 1) * 1.2 + 20) * 1.1


_BURN_PROBE = {
    "name": "灼烧探针", "type": "COMMAND", "target": "SELF",
    "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
        {"type": "state", "state_id": "burn",
         "continuous_damage_coefficient": 0.5,
         "target": "FIXED_ALL_ENEMIES", "duration": 3, "removable": True},
    ]}],
}


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {"name": name, "attack": attack, "defense": defense,
            "speed": speed, "intelligence": intelligence, "troops": 10000}
    base.update(extra)
    return base


def _battle(teams, *, skill_lib=None, rounds=4, seed=7):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skill_lib or {},
        "special_states": _SPECIAL,
        "teams": teams,
    })
    return build_battle(config, seed=seed)


def _history(battle, *names):
    return [
        e for e in battle.context.event_bus.history
        if e.event_type.name in names
    ]


def _team(*, with_skill=True, wei_guan_extras=None, ally_troop="SPEAR"):
    wei_guan = _g("ST卫瓘", speed=50, position="DEPUTY_1",
                  inherent_skill="st_chi_jie_zhen_xi" if with_skill else None,
                  troop_type="SPEAR")  # 枪 A 适性（×1.0）——实时=面板
    wei_guan.update(wei_guan_extras or {})
    return [
        _g("友将", speed=90, attack=250, position="COMMANDER",
           troop_type=ally_troop),
        wei_guan,
    ]


class ShapeTests(unittest.TestCase):

    def test_general_shape(self) -> None:
        g = json.loads(
            (ROOT / "data" / "generals.json").read_text(encoding="utf-8")
        )["general_library"]["st_wei_guan"]
        self.assertEqual(g["name"], "ST卫瓘")
        self.assertEqual(g["faction"], "晋")
        self.assertEqual(g["command_cost"], 6)
        self.assertEqual(g["star"], 5)
        self.assertEqual(
            g["aptitudes"],
            {"CAVALRY": "C", "SHIELD": "S", "BOW": "B",
             "SPEAR": "A", "SIEGE": "A"},
        )
        self.assertEqual(g["base_attributes"]["attack"], 88.0)
        self.assertEqual(g["growth"]["attack"], 1.62)
        self.assertEqual(g["base_attributes"]["intelligence"], 85.0)
        self.assertEqual(g["growth"]["intelligence"], 1.57)
        self.assertEqual(g["base_attributes"]["defense"], 84.0)
        self.assertEqual(g["growth"]["defense"], 1.55)
        self.assertEqual(g["base_attributes"]["speed"], 52.0)
        self.assertEqual(g["growth"]["speed"], 0.78)
        self.assertEqual(g["inherent_skill"], "st_chi_jie_zhen_xi")

    def test_skill_shape(self) -> None:
        t1, t2, t3 = _SKILL["triggers"]
        self.assertEqual(_SKILL["type"], "COMMAND")
        self.assertEqual(t1["event"], "BEFORE_DAMAGE_DEALT")
        self.assertEqual(t1["conditions"],
                         {"subject_side": "ALLY", "damage_types": ["WEAPON"]})
        self.assertEqual(t2["conditions"],
                         {"subject_side": "ALLY", "damage_types": ["STRATEGY"]})
        self.assertEqual(t3["event"], "BEFORE_DAMAGE_RECEIVED")
        self.assertEqual(t3["conditions"], {"subject_side": "ALLY"})
        for trigger, attr in ((t1, "attack"), (t2, "intelligence"),
                              (t3, "defense")):
            action = trigger["actions"][0]
            self.assertEqual(action["type"], "attribute")
            self.assertEqual(action["attribute"], attr)
            self.assertEqual(action["amount"], 22)
            self.assertEqual(action["floor"], 22)
            self.assertEqual(action["max_stacks"], 4)
            self.assertEqual(action["stack_mode"], "instance")
            self.assertEqual(action["duration"], 1)


class ScalingTests(unittest.TestCase):

    def test_anchor_points(self) -> None:
        for trigger, attribute in ((_SKILL["triggers"][0], "ATTACK"),
                                   (_SKILL["triggers"][1], "INTELLIGENCE"),
                                   (_SKILL["triggers"][2], "DEFENSE")):
            raw = trigger["actions"][0]["scaling"]
            scaling = AttributeScaling(
                attribute=raw["attribute"], a=raw["a"], b=raw["b"], c=raw["c"]
            )
            a, panel1, panel2 = _CAL[attribute]
            self.assertAlmostEqual(raw["a"], a, places=3)
            self.assertAlmostEqual(raw["b"], 92.4, places=3)
            # 校准点：翻倍（2）/ 三倍（3）
            self.assertAlmostEqual(scaling.factor(_cal(panel1)), 2.0, places=6)
            self.assertAlmostEqual(scaling.factor(_cal(panel2)), 3.0, places=6)
            # 低属性 → factor 归零（floor 22 兜底基础值）
            self.assertEqual(scaling.factor(50.0), 0.0)


class BeforeDamageBuffTests(unittest.TestCase):
    """伤害前属性 buff：影响本次伤害、叠层封顶、回合清层、不含自己。"""

    @staticmethod
    def _buff_count(battle, unit_id, attribute):
        return sum(
            1
            for inst in battle.context.states.states_of(unit_id)
            if inst.state_id == "runtime_attribute_bonus"
            and getattr(inst.runtime_params, "attribute", None) == attribute
        )

    def test_weapon_buff_raises_damage(self) -> None:
        # 同 seed 对照：友将普攻伤害——持节镇西（卫瓘武力=翻倍点）更高。
        def _run(with_skill: bool) -> int:
            battle = _battle(
                [
                    {"generals": _team(
                        with_skill=with_skill,
                        wei_guan_extras={"attack": 308.968},  # SPEAR A 适性 ×1.0 → 实时=cal1
                    )},
                    {"generals": [_g("敌", speed=60, attack=1, defense=300,
                                     position="COMMANDER",
                                     troop_type="SPEAR")]},
                ],
                skill_lib=_LIB_MAP if with_skill else {},
                rounds=1, seed=7,
            )
            battle.run()
            hits = [
                int((e.payload or {}).get("damage", 0))
                for e in _history(battle, "DAMAGE_DEALT")
                if e.actor_id == "A1" and e.target_id == "B1"
                and int((e.payload or {}).get("damage", 0)) > 0
            ]
            return sum(hits)

        with_skill = _run(True)
        without_skill = _run(False)
        self.assertGreater(without_skill, 0, "对照局友将应造成伤害")
        self.assertGreater(
            with_skill, without_skill,
            f"武力 buff 应提高本次伤害：{with_skill} vs {without_skill}",
        )

    def test_strategy_buff_intelligence(self) -> None:
        # 谋略伤害前智力 buff：卫瓘智力=翻倍点时施加 44 点。
        probe = {
            "name": "AOE谋略探针", "type": "ACTIVE",
            "activation_chance": 1.0, "target": "SELF", "triggers": [],
            "actions": [{"type": "damage", "target": "FIXED_ALL_ENEMIES",
                         "damage_type": "STRATEGY", "coefficient": 1.0}],
        }
        amounts = []
        battle = _battle(
            [
                {"generals": [
                    _g("友将", speed=90, attack=1, intelligence=300,
                       position="COMMANDER", troop_type="SPEAR",
                       carried_skills=["probe_strat"]),
                    _g("ST卫瓘", speed=50, intelligence=301.708,
                       position="DEPUTY_1",
                       inherent_skill="st_chi_jie_zhen_xi",
                       troop_type="SPEAR"),
                ]},
                {"generals": [_g("敌", speed=60, attack=1, defense=300,
                                 intelligence=10, position="COMMANDER",
                                 troop_type="SPEAR")]},
            ],
            skill_lib={**_LIB_MAP, "probe_strat": probe},
            rounds=1, seed=7,
        )

        def snap(_event) -> None:
            for inst in battle.context.states.states_of("A1"):
                if inst.state_id == "runtime_attribute_bonus":
                    params = inst.runtime_params
                    if getattr(params, "attribute", None) == "intelligence":
                        amounts.append(float(params.amount))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, snap)
        battle.run()
        self.assertTrue(amounts, "谋略造伤前应施加智力 buff")
        # SPEAR A 适性 ×1.0 → 实时智力 = cal1 = 301.708 → factor=2 → 44
        self.assertAlmostEqual(
            max(amounts), 44.0, delta=1.0,
            msg=f"翻倍点智力 buff 应约 44：{amounts}",
        )

    def test_received_buff_defense(self) -> None:
        # 受击前统率 buff：友将受普攻时施加统率 buff（影响本次防御）。
        applied = []
        battle = _battle(
            [
                {"generals": _team()},
                {"generals": [_g("敌", speed=60, attack=250,
                                 position="COMMANDER", troop_type="SPEAR")]},
            ],
            skill_lib=_LIB_MAP, rounds=1, seed=7,
        )

        def snap(_event) -> None:
            for inst in battle.context.states.states_of("A1"):
                if inst.state_id == "runtime_attribute_bonus":
                    if getattr(inst.runtime_params, "attribute", None) == "defense":
                        applied.append(1)

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, snap)
        battle.run()
        self.assertTrue(applied, "友将受击前应施加统率 buff")

    def test_stacks_cap_and_round_clear(self) -> None:
        # 同回合多次伤害逐层叠、上限 4；duration 1 的过期时点 = 下回合
        # 推进时（覆盖当回合全程）——R1 的层在 R2 开始才过期，之后重新叠。
        from sgs_v2.battle_core.events import EventType as ET
        battle = _battle(
            [
                {"generals": _team()},
                {"generals": [
                    _g("敌甲", speed=60, attack=150, position="COMMANDER",
                       troop_type="SPEAR"),
                    _g("敌乙", speed=55, attack=150, position="DEPUTY_1",
                       troop_type="SPEAR"),
                    _g("敌丙", speed=45, attack=150, position="DEPUTY_2",
                       troop_type="SPEAR"),
                ]},
            ],
            skill_lib=_LIB_MAP, rounds=3, seed=7,
        )
        seq: list[int] = []

        def snap(_event) -> None:
            seq.append(self._buff_count(battle, "A1", "defense"))

        for et in (ET.STATE_APPLIED, ET.STATE_REMOVED, ET.STATE_EXPIRED):
            battle.context.event_bus.subscribe(et, snap)
        battle.run()
        self.assertLessEqual(max(seq, default=0), 4, "统率 buff 封顶 4 层")
        self.assertTrue(
            any(after < before for before, after in zip(seq, seq[1:])),
            f"下回合推进时应出现过期下降沿：{seq}",
        )

    def test_excludes_self(self) -> None:
        # subject_side ALLY 不含卫瓘：卫瓘自己造伤/受击不吃 buff。
        battle = _battle(
            [
                {"generals": _team()},
                {"generals": [_g("敌", speed=60, attack=250,
                                 position="COMMANDER", troop_type="SPEAR")]},
            ],
            skill_lib=_LIB_MAP, rounds=1, seed=7,
        )
        battle.run()
        for attribute in ("attack", "intelligence", "defense"):
            count = self._buff_count(battle, "A2", attribute)
            self.assertEqual(
                count, 0, f"卫瓘自己不应获得 {attribute} buff"
            )

    def test_dot_triggers_before_event(self) -> None:
        # 持续伤害也派发 BEFORE：友将带灼烧被 tick → 受击前统率 buff 施加。
        battle = _battle(
            [
                {"generals": [
                    _g("友将", speed=90, attack=1, defense=10,
                       position="COMMANDER", troop_type="SPEAR"),
                    _g("ST卫瓘", speed=50, position="DEPUTY_1",
                       inherent_skill="st_chi_jie_zhen_xi",
                       troop_type="SPEAR"),
                ]},
                {"generals": [
                    _g("敌", speed=60, attack=1, intelligence=300,
                       position="COMMANDER", troop_type="SPEAR",
                       carried_skills=["probe_burn"]),
                ]},
            ],
            skill_lib={**_LIB_MAP, "probe_burn": _BURN_PROBE},
            rounds=2, seed=7,
        )
        defense_buffs = []
        before_events = 0

        def snap(_event) -> None:
            defense_buffs.append(
                self._buff_count(battle, "A1", "defense")
            )

        def count_before(event) -> None:
            nonlocal before_events
            if (event.payload or {}).get("is_periodic"):
                before_events += 1

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, snap)
        battle.context.event_bus.subscribe(EventType.BEFORE_DAMAGE, count_before)
        battle.run()
        self.assertGreater(before_events, 0, "灼烧 tick 应派发 BEFORE 事件")
        self.assertGreater(max(defense_buffs, default=0), 0,
                           "dot 受击前应施加统率 buff")


if __name__ == "__main__":
    unittest.main()

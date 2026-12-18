# -*- coding: utf-8 -*-
"""无属性伤害（DamageType.ATTRIBUTELESS）回归（v4.58，密计诛逆斩杀口径）。

- 基础伤害只有兵力伤害：兵力 ≤2000 → 兵力/2；>2000 → ceil(log2(兵力)×100)；
  保底伤害 MIN(兵力/50, 100) 照常加；
- 既非兵刃也非谋略：只匹配兵刃/谋略的类型增减伤不生效、倒戈/攻心不生效、
  会心/奇谋不参与；通用增减伤/保底/浮动/看破照常；
- 斩杀执行者为战法拥有者自身。
"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config


def _general(name: str, *, speed=300, attack=100, defense=100, intelligence=100,
             troops=100000, skills=(), **extra) -> dict:
    general = {
        "name": name,
        "position": extra.pop("position", "COMMANDER"),
        "troops": troops,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "intelligence": intelligence,
        "carried_skills": list(skills),
    }
    general.update(extra)
    return general


def _probe(coefficient: float = 1.0, troops: int = 100000) -> dict:
    return {
        "id": "al_probe",
        "name": "无属性探针",
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "cooldown_rounds": 0,
        "target": "SINGLE_RANDOM_ENEMY",
        "actions": [
            {"type": "damage", "damage_type": "ATTRIBUTELESS", "coefficient": coefficient}
        ],
    }


def _buff(action: dict, skill_id: str = "al_buff") -> dict:
    return {
        "id": skill_id,
        "name": "增益探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
             "actions": [dict(action, duration=99, removable=False)]}
        ],
    }


def _damages(battle, skill_id="al_probe") -> list[dict]:
    return [
        event.payload
        for event in battle.context.event_bus.history
        if event.event_type.name == "DAMAGE_DEALT"
        and (event.payload or {}).get("source_skill_id") == skill_id
    ]


def _run(team_a, team_b, library, *, max_rounds=1, seed=1):
    config = parse_config(
        {
            "max_rounds": max_rounds,
            "seed": seed,
            "skill_library": library,
            "teams": [{"generals": team_a}, {"generals": team_b}],
        }
    )
    battle = build_battle(config, seed=seed)
    battle.run()
    return battle


class AttributelessBaseDamageTests(unittest.TestCase):
    def test_troops_only_base_damage(self) -> None:
        # v5.13：正常兵力伤害项 ×2——10000 兵 troop_damage = ceil((log₂10000−9)×100)
        # = 429，×2 = 858；保底 MIN(10000/50, 100) = 100 → 958；
        # 浮动 86%~96% → [823, 919]。
        library = {"al_probe": _probe()}
        battle = _run(
            [_general("甲", troops=10000, skills=["al_probe"])],
            [_general("乙", speed=10, troops=100000)],
            library,
        )
        payloads = _damages(battle)
        self.assertTrue(payloads)
        damage = payloads[0]["damage"]
        self.assertGreaterEqual(damage, 823)
        self.assertLessEqual(damage, 919)

    def test_low_troop_branch(self) -> None:
        # v5.13：2000 兵 troop_damage = ceil(2000/10) = 200，×2 = 400；
        # 保底 40 → 440 → 浮动 86%~96% → [378, 422]。
        library = {"al_probe": _probe()}
        battle = _run(
            [_general("甲", troops=2000, skills=["al_probe"], speed=300)],
            [_general("乙", speed=10, troops=100000)],
            library,
        )
        payloads = _damages(battle)
        self.assertTrue(payloads)
        self.assertGreaterEqual(payloads[0]["damage"], 378)
        self.assertLessEqual(payloads[0]["damage"], 422)

    def test_no_attribute_part_attack_defense_irrelevant(self) -> None:
        # 攻方武力/智力与防方统率都不参与：翻倍后伤害不变。
        library = {"al_probe": _probe()}

        def damage_of(attack, defense, intelligence):
            battle = _run(
                [_general("甲", attack=attack, intelligence=intelligence,
                          skills=["al_probe"])],
                [_general("乙", defense=defense, speed=10)],
                library,
            )
            return _damages(battle)[0]["damage"]

        base = damage_of(100, 100, 100)
        self.assertEqual(
            base, damage_of(5000, 100, 100), "攻方武力/智力不应影响"
        )
        self.assertEqual(
            base, damage_of(100, 5000, 100), "防方统率不应影响"
        )


class AttributelessInteractionTests(unittest.TestCase):
    def test_typed_outgoing_up_does_not_apply(self) -> None:
        # 类型增减伤（兵刃/谋略限定）不生效；通用增减伤生效。
        buff_typed = _buff(
            {"type": "state", "state_id": "arena_outgoing_up", "rate": 0.5,
             "damage_type": "WEAPON", "target": "SELF"},
            skill_id="buff_typed",
        )
        buff_plain = _buff(
            {"type": "state", "state_id": "arena_outgoing_up", "rate": 0.5,
             "target": "SELF"},
            skill_id="buff_plain",
        )
        library = {
            "al_probe": _probe(0.1),
            "buff_typed": buff_typed,
            "buff_plain": buff_plain,
        }

        def damage_with(buff_id: str | None) -> int:
            skills = ["al_probe"] + ([buff_id] if buff_id else [])
            battle = _run(
                [_general("甲", skills=skills)],
                [_general("乙", speed=10)],
                library,
            )
            return _damages(battle)[0]["damage"]

        base = damage_with(None)
        self.assertEqual(damage_with("buff_typed"), base, "兵刃限定增伤不生效")
        self.assertGreater(damage_with("buff_plain"), base, "通用增伤生效")

    def test_lifesteal_does_not_trigger(self) -> None:
        buff = _buff(
            {"type": "state", "state_id": "weapon_lifesteal", "rate": 1.0,
             "target": "SELF"},
            skill_id="ls_buff",
        )
        library = {"al_probe": _probe(0.1), "ls_buff": buff}
        battle = _run(
            [_general("甲", skills=["al_probe", "ls_buff"], troops=100000)],
            [_general("乙", speed=10, troops=100000)],
            library,
        )
        # 甲行动顺序：主动战法（ATTRIBUTELESS）→ 普攻（WEAPON）。倒戈只
        # 允许由普攻触发——每次 TROOPS_RECOVERED 之前最近的伤害必须是兵刃。
        events = battle.context.event_bus.history
        last_damage_type = None
        for event in events:
            payload = event.payload or {}
            if event.event_type.name == "DAMAGE_DEALT":
                last_damage_type = payload.get("damage_type")
            elif event.event_type.name == "TROOPS_RECOVERED" and payload.get(
                "source_state_id"
            ) == "weapon_lifesteal":
                self.assertEqual(
                    last_damage_type,
                    "WEAPON",
                    "无属性伤害不应触发倒戈（只有普攻兵刃可以）",
                )
                last_damage_type = None

    def test_executioner_is_owner_itself(self) -> None:
        # 密计诛逆第 6 回合斩杀：执行者 = 战法拥有者自身。
        skill = dict(load_miji())
        library = {"miji_probe": skill}
        battle = _run(
            [_general("甲", skills=["miji_probe"], troops=100000)],
            [_general("乙", speed=10, troops=100000, attack=1, intelligence=1)],
            library,
            max_rounds=6,
            seed=5,
        )
        kills = [
            event
            for event in battle.context.event_bus.history
            if event.event_type.name == "DAMAGE_DEALT"
            and (event.payload or {}).get("damage_type") == "ATTRIBUTELESS"
        ]
        self.assertTrue(kills, "第 6 回合应造成斩杀伤害")
        self.assertTrue(
            all(event.actor_id == "A1" for event in kills),
            "斩杀执行者应为战法拥有者（A1），而非主将位覆盖",
        )


def load_miji() -> dict:
    from battle_arena.data_store import load_data_libraries

    return dict(load_data_libraries().skills["mi_ji_zhu_ni"])


if __name__ == "__main__":
    unittest.main()

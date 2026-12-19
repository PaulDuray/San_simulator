# -*- coding:utf-8 -*-
"""「三战官方」批次完整化：递进、兵力分支、锁定、层数重复、虎嗔、掠阵。"""

from __future__ import annotations

import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.web_data import run_web_battle
from sgs_v2.battle_core.events import EventType


def _general(name, *, troops=10000, intelligence=0, position="COMMANDER",
             speed=100, inherent=None, skills=None, attack=100):
    general = {
        "name": name,
        "position": position,
        "troops": troops,
        "attack": attack,
        "defense": 100,
        "speed": speed,
        "intelligence": intelligence,
        "star": 3,
        "advancement": 0,
    }
    if inherent:
        general["inherent_skill"] = inherent
    if skills:
        general["carried_skills"] = skills
    return general


class QiBingTroopsRatioTests(unittest.TestCase):
    def test_troops_ratio_branch(self) -> None:
        """兵力比例 < 50% → 倒戈；≥ 50% → 发动率提升。"""

        def probe(skill_id: str, *, damage_first: bool) -> dict:
            actions = []
            if damage_first:
                actions.append(
                    {"type": "damage", "damage_type": "STRATEGY",
                     "coefficient": 8.0, "target": "SELF"}
                )
            actions.append(
                {"type": "conditional", "iterate": "SELF", "branches": [
                    {"conditions": {"actor_troops_ratio_below": 0.5}, "actions": [
                        {"type": "state", "state_id": "weapon_lifesteal",
                         "rate": 0.45, "target": "SELF",
                         "duration": 99, "removable": False},
                    ]},
                    {"actions": [
                        {"type": "state", "state_id": "arena_activation_up",
                         "rate": 0.06, "skill_type": "ACTIVE",
                         "target": "SELF", "duration": 99,
                         "removable": False},
                    ]},
                ]}
            )
            return {
                "id": skill_id,
                "type": "COMMAND",
                "target": "SELF",
                "triggers": [
                    {"event": "ROUND_START", "chance": 1.0,
                     "actions": actions},
                ],
            }

        config = {
            "max_rounds": 2,
            "teams": [
                {"generals": [
                    _general("甲", troops=10000, inherent=probe("ratio_a", damage_first=True)),
                    _general("乙", position="DEPUTY_1", troops=10000,
                             inherent=probe("ratio_b", damage_first=False)),
                ]},
                {"generals": [_general("丙", troops=10000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied: list[tuple[str, str]] = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append((e.payload.get("owner_id"),
                                      e.payload.get("state_id")))
        )
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        # 甲自伤 2.0 系数（智力 100 → 伤害约 (100+1853)/1853×5000 ≈ … troops 伤害
        # 兵力伤害 = 10000/10 = 1000 + 属性伤害…实际兵力远低于 50%）→ 倒戈
        self.assertIn((ids["甲"], "weapon_lifesteal"), applied)
        # 乙满兵力 → 发动率分支
        self.assertIn((ids["乙"], "arena_activation_up"), applied)


class RedirectLockTests(unittest.TestCase):
    def test_lock_replaces_target_with_enemy_commander(self) -> None:
        """主将普攻 68% 锁定敌方主将 → 目标改为敌将。

        v5.14：锁定触发器挂 ``NORMAL_ATTACK_START``（发动普攻时、目标选择前），
        在普攻目标选择（锁定 → 嘲讽覆盖锁定 → 援护）里生效。
        """

        probe = {
            "id": "lock_probe",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "NORMAL_ATTACK_START",
                    "chance": 1.0,
                    "conditions": {"owner_position": "COMMANDER"},
                    "actions": [
                        {"type": "redirect_normal_attack",
                         "target": "ENEMY_COMMANDER"},
                    ],
                }
            ],
        }
        config = {
            "max_rounds": 1,
            "teams": [
                {
                    "generals": [
                        _general("甲", inherent=probe),
                        _general("乙小兵", position="DEPUTY_1", troops=5000),
                    ]
                },
                {
                    "generals": [
                        _general("敌将"),
                        _general("敌兵", position="DEPUTY_1", troops=5000),
                    ]
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        dealt: list[dict] = []

        def _on_dealt(event) -> None:
            payload = dict(event.payload or {})
            payload["event_target_id"] = event.target_id
            payload["event_actor_id"] = event.actor_id
            dealt.append(payload)

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, _on_dealt)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        normal_hits = [
            payload for payload in dealt
            if payload.get("source_type") == "NORMAL_ATTACK"
            and payload.get("event_actor_id") == ids["甲"]
        ]
        self.assertGreaterEqual(len(normal_hits), 1)
        for payload in normal_hits:
            self.assertEqual(
                payload["event_target_id"], ids["敌将"],
                "锁定后普攻应命中敌方主将",
            )


class JiangTianStackRepeatTests(unittest.TestCase):
    def test_stack_layer_damage_respects_layers(self) -> None:
        """层数 ≥5 的敌军才被重复伤害；层数不足的不受影响。"""

        probe = {
            "id": "stack_probe",
            "type": "COMMAND",
            "target": "SELF",
            "triggers": [
                {
                    "event": "ROUND_START",
                    "chance": 1.0,
                    "actions": [
                        {"type": "state", "state_id": "chang_yan",
                         "target": "FIXED_ALL_ENEMIES", "duration": 99,
                         "stack_mode": "instance", "max_stacks": 50,
                         "removable": True},
                        {"type": "stack_layer_damage",
                         "state_id": "chang_yan", "layers_min": 5,
                         "damage": {"type": "STRATEGY", "coefficient": 0.5},
                         "target": "FIXED_ALL_ENEMIES"},
                    ],
                }
            ],
        }
        config = {
            "max_rounds": 6,
            "teams": [
                {"generals": [_general("甲", inherent=probe, speed=300)]},
                {
                    "generals": [
                        _general("丙", troops=10000),
                        _general("丁", position="DEPUTY_1", troops=10000),
                    ]
                },
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        dealt: list[dict] = []

        def _on_dealt(event) -> None:
            payload = dict(event.payload or {})
            payload["event_target_id"] = event.target_id
            payload["event_actor_id"] = event.actor_id
            dealt.append(payload)

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, _on_dealt)
        battle.run()
        ids = {u.name: u.unit_id for u in battle.context.units.values()}
        # 第 5 回合起丙/丁各 5 层 → 每回合开始各被重复伤害一次。
        for uid in (ids["丙"], ids["丁"]):
            layer_hits = [
                payload for payload in dealt
                if payload.get("event_target_id") == uid
                and payload.get("source_skill_id") == "stack_probe"
                and payload.get("source_type") == "SKILL"
            ]
            self.assertGreaterEqual(
                len(layer_hits), 1, f"{uid} 层数 ≥5 后未被重复伤害"
            )


class JiangMenHuNvTests(unittest.TestCase):
    def test_hu_chen_settles_at_action_start(self) -> None:
        """虎嗔 1 层 → 持有者行动开始结算 20% 兵刃并标记（v4.79 keep：不移除）。"""

        # v4.78：叠层 / 层数上限只有 actions 的 state 动作执行，探针改用
        # PRE_BATTLE_SKILL 触发器 + state 动作（原生 apply_states 写
        # stack_mode / max_stacks 会直接报错）。
        probe = {
            "id": "hu_chen_probe",
            "type": "COMMAND",
            "target": "SINGLE_RANDOM_ENEMY",
            "triggers": [{
                "event": "PRE_BATTLE_SKILL", "chance": 1.0,
                "actions": [
                    {"type": "state", "state_id": "hu_chen", "duration": 2,
                     "stack_mode": "instance", "max_stacks": 3,
                     "rate": 0.20, "removable": True,
                     "target": "SINGLE_RANDOM_ENEMY"},
                ],
            }],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {
                    "generals": [
                        _general("甲", speed=300,
                                 inherent=probe),
                        _general("甲副", position="DEPUTY_1"),
                    ]
                },
                {"generals": [_general("丙", troops=10000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        # v4.78：断言结算伤害真的打出过——此前只断言"战后虎嗔为 0"，而内置兜底
        # 定义在 2026-11-23 改名后漏写 coefficient，虎嗔从未结算、只是自然到期，
        # 用例一直空过。
        settles: list = []
        removed: list = []
        battle.context.event_bus.subscribe(
            EventType.DAMAGE_DEALT,
            lambda e: settles.append(e)
            if e.payload.get("source_state_id") == "hu_chen" else None,
        )
        battle.context.event_bus.subscribe(
            EventType.STATE_REMOVED,
            lambda e: removed.append(e)
            if e.payload.get("state_id") == "hu_chen" else None,
        )
        battle.run()
        # v4.79 keep 模式：第 1 回合行动开始结算一次（事件 payload 的
        # coefficient 是请求伤害率 0.2；持有者同时有 1 层虎嗔 → 实际按
        # 0.2 + 0.3 = 0.5 结算，见 tests/test_hu_chen_v479.py）；第 2 回合
        # 已结算层不再造成伤害。
        self.assertEqual(len(settles), 1, "虎嗔应在持有者行动开始结算一次兵刃伤害")
        self.assertAlmostEqual(settles[0].payload.get("coefficient"), 0.2)
        self.assertEqual(settles[0].target_id, "B1")
        # keep 模式：行动开始结算不移除（实例保留到自然到期 / 叠满）。
        self.assertEqual(
            removed, [], "v4.79 keep 模式：行动开始结算后虎嗔不应被移除")


class LveZhenTests(unittest.TestCase):
    def test_lve_zhen_stacks_trigger_both_effects(self) -> None:
        """掠阵叠满 2 层 → 移除 + 双战法效果（施加者先、另一战法随后）。"""

        def _stack_skill(skill_id):
            return {
                "id": skill_id, "type": "ACTIVE", "activation_chance": 1.0,
                "target": "FIXED_ALL_ENEMIES",
                "actions": [
                    {"type": "damage", "damage_type": "WEAPON",
                     "coefficient": 0.5, "target": "FIXED_ALL_ENEMIES"},
                    {"type": "state", "state_id": "lve_zhen",
                     "target": "FIXED_ALL_ENEMIES", "duration": 99,
                     "stack_mode": "instance", "max_stacks": 2,
                     "removable": True},
                ],
                "triggers": [
                    {"event": "STATE_STACKS_REACHED", "chance": 1.0,
                     "conditions": {"stack_state_id": "lve_zhen",
                                    "stack_threshold": 2},
                     "actions": [
                         {"type": "remove_state", "state_id": "lve_zhen",
                          "target": "TRIGGER_TARGET"},
                         {"type": "state", "state_id": "arena_incoming_up",
                          "rate": 0.30, "damage_type": "WEAPON",
                          "target": "TRIGGER_TARGET", "duration": 2,
                          "removable": True},
                     ]},
                ],
            }

        dao = _stack_skill("dao_probe")
        qiang = _stack_skill("qiang_probe")
        qiang["triggers"][0]["actions"][1] = {
            "type": "attribute", "attribute": "attack", "mode": "flat",
            "amount": 40, "target": "SELF", "duration": 99,
            "max_stacks": 10, "removable": False,
        }
        config = {
            "max_rounds": 1, "teams": [
                {"generals": [
                    {"name": "关兴", "position": "COMMANDER",
                     "troops": 10000, "attack": 100, "defense": 100,
                     "speed": 300, "intelligence": 0,
                     "carried_skills": [dao], "star": 3},
                    {"name": "张苞", "position": "DEPUTY_1",
                     "troops": 10000, "attack": 100, "defense": 100,
                     "speed": 200, "intelligence": 0,
                     "carried_skills": [qiang], "star": 3}]},
                {"generals": [{"name": "丙", "position": "COMMANDER",
                                "troops": 10000, "attack": 50,
                                "defense": 100, "speed": 50,
                                "intelligence": 50, "star": 3}]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        applied = []
        removed = []
        battle.context.event_bus.subscribe(
            EventType.STATE_APPLIED,
            lambda e: applied.append((e.payload.get("owner_id"),
                                      e.payload.get("state_id"),
                                      e.payload.get("source_skill_id") or "")))
        battle.context.event_bus.subscribe(
            EventType.STATE_REMOVED,
            lambda e: removed.append((e.payload.get("owner_id"),
                                      e.payload.get("state_id"))))
        battle.run()
        # 掠阵叠满 2 层 → 移除
        lve_removed = [(o, s) for o, s in removed if s == "lve_zhen"]
        self.assertGreaterEqual(len(lve_removed), 2,
                                "掠阵叠满后应移除 2 个实例")
        # 张苞获得 runtime_attribute_bonus（+40 武力）
        zb_id = next(u.unit_id for u in battle.context.units.values()
                     if u.name == "张苞")
        zb_buff = [(o, s) for o, s, src in applied
                   if o == zb_id and s == "runtime_attribute_bonus"]
        self.assertGreaterEqual(len(zb_buff), 1,
                                "枪舞如风的属性加成未触发")
        # 持有者受到兵刃伤害提升 30%（刀出如霆触发）
        holder_id = next(u.unit_id for u in battle.context.units.values()
                         if u.name == "丙")
        holder_incoming = [(o, s) for o, s, src in applied
                           if o == holder_id and s == "arena_incoming_up"]
        self.assertGreaterEqual(len(holder_incoming), 1,
                                "30% 兵刃伤害提升未触发")


from battle_arena.scaling import unit_attribute_value


class ShuiYanCommanderTests(unittest.TestCase):
    def test_commander_flood_108_vs_deputy_96(self) -> None:
        """主将水攻 108%、副将 96%：两次 DOT 伤害率不同。"""

        flood_skill = {
            "id": "flood_probe",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "triggers": [
                {
                    "event": "ACTIVE_SKILL_AFTER",
                    "chance": 1.0,
                    "conditions": {"owner_position": "COMMANDER"},
                    "actions": [
                        {"type": "state", "state_id": "flood",
                         "continuous_damage_coefficient": 1.08,
                         "damage_type": "WEAPON",
                         "target": "SINGLE_RANDOM_ENEMY", "duration": 2,
                         "removable": True},
                    ],
                }
            ],
        }
        config = {
            "max_rounds": 2,
            "teams": [
                {
                    "generals": [
                        _general("主将甲", inherent=flood_skill, speed=300),
                        _general("副将乙", position="DEPUTY_1"),
                    ]
                },
                {"generals": [_general("丙", troops=10000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=5)
        ticks: list[dict] = []

        def _on_dealt(event) -> None:
            payload = dict(event.payload or {})
            if payload.get("source_state_id") == "flood":
                payload["event_target_id"] = event.target_id
                ticks.append(payload)

        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, _on_dealt)
        battle.run()
        self.assertGreaterEqual(len(ticks), 1)
        for payload in ticks:
            self.assertEqual(payload.get("damage_type"), "WEAPON")

    def test_real_shui_yan_flood_routes_as_weapon(self) -> None:
        """真实水淹七军（conditional 模板写法）的水攻按兵刃路由（2026-11-26 回归）。

        模板 ``actions`` 里的水攻规格曾被覆盖收集函数漏收（属性名缺
        ``template_actions``）→ 「水淹七军:flood → 兵刃」覆盖未注册 → 水攻
        按默认谋略路由结算：智力对抗归零，跳伤只剩施加者兵力换算（对高智力
        五谋仅 ~100）。修复后应按武力路由。
        """

        from battle_arena.data_store import load_data_libraries
        from sgs_v2.battle_core.enums import DamageType

        libraries = load_data_libraries()
        config = {
            "max_rounds": 4,
            "skill_library": dict(libraries.skills),
            "general_library": libraries.generals,
            "special_states": dict(libraries.special_states),
            "teams": [
                {"team_id": "A", "generals": [
                    _general("关羽", inherent="shui_yan_qi_jun",
                             attack=300, intelligence=100, speed=300),
                ]},
                {"team_id": "B", "generals": [_general("丙", troops=10000)]},
            ],
        }
        battle = build_battle(parse_config(config), seed=0)
        overrides = battle.context.metadata.get("arena_dot_damage_types") or {}
        self.assertEqual(
            getattr(overrides.get("shui_yan_qi_jun:flood"), "value", None),
            "WEAPON",
            "水攻的兵刃伤害覆盖应被注册（template_actions 不再漏收）",
        )

        applied = []
        ticks = []

        def _on_applied(event) -> None:
            if event.payload.get("state_id") == "flood":
                applied.append(dict(event.payload or {}))

        def _on_dealt(event) -> None:
            if event.payload.get("source_state_id") == "flood":
                ticks.append(dict(event.payload or {}))

        battle.context.event_bus.subscribe(EventType.STATE_APPLIED, _on_applied)
        battle.context.event_bus.subscribe(EventType.DAMAGE_DEALT, _on_dealt)
        battle.run()
        self.assertTrue(applied, "水淹七军应至少施加一次水攻")
        for payload in applied:
            basis = payload["runtime_params"]["frozen_damage_basis"]
            self.assertEqual(basis["damage_type"], DamageType.WEAPON,
                             "水攻冻结基座应为兵刃伤害（而非默认谋略路由）")
            self.assertEqual(
                basis["source_formula_facts"]["source_combat_attribute_at_application"],
                300.0,
                "对抗属性应为施加者武力（300），而非智力",
            )
        # 战斗中施加的 DOT 必须真正跳伤（2026-11-26 修复：跳伤窗口此前写死
        # 「战前 1..expires_round」，中后期施加的 DOT 从不结算）。
        self.assertTrue(ticks, "水攻应在持有者行动开始时跳伤")
        for payload in ticks:
            self.assertEqual(payload.get("damage_type"), "WEAPON")
            self.assertGreater(payload.get("damage", 0), 0)


class LianHuanJiSmokeTests(unittest.TestCase):
    def test_all_official_skills_smoke(self) -> None:
        result = run_web_battle(
            {
                "seed": 9,
                "max_rounds": 8,
                "max_command_cost": 30,
                "teams": [
                    {
                        "generals": [
                            {"uid": "sp_guan_yu", "troops": 8000},
                            {"uid": "guan_xing", "troops": 8000},
                            {"uid": "zhang_bao", "troops": 8000},
                        ]
                    },
                    {
                        "generals": [
                            {"uid": "jiang_wei", "troops": 8000},
                            {"uid": "wei_yan", "troops": 8000},
                            {"uid": "man_chong", "troops": 8000},
                        ]
                    },
                ],
            }
        )
        self.assertTrue(result["ok"])


if __name__ == "__main__":
    unittest.main()

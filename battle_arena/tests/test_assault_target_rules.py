# -*- coding:utf-8 -*-
"""突击战法目标规则（v4.67，用户口径 2026-11-29）与 5 个新增突击战法。

突击战法的目标缺省 = **触发本次突击的普攻目标**；只有战法描述明确随机 /
指定目标时才在顶层 ``target`` 写出来：

- 顶层未写 ``target``：效果段继承普攻目标（不重新选人）；
- 顶层 ``SINGLE_RANDOM_ENEMY``：效果段随机选取敌军单体；
- 顶层指定单体（如 ``SINGLE_ENEMY_COMMANDER``）：打指定目标；
- 顶层敌军全体（``FIXED_ALL_ENEMIES`` / ``ALL_SINGLE_ENEMY``，v4.69）：打全体存活
  敌军，不依赖普攻目标存活；多目标突击里不写目标的动作只打第一个结算目标；
- ``actions`` 里不写 ``target`` 的 ``damage`` / ``state``：本次突击目标
  （缺省即普攻目标），目标已阵亡则跳过、不回落自身；``recovery`` /
  ``attribute`` 等仍缺省 SELF；
- 友军 / 我军群体、动作层专用的顶层目标：构建时报错（不再静默跳过）。

断言全部基于事件历史。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from battle_arena import build_battle
from battle_arena.action_executor import _assault_default_targets
from battle_arena.config import DamageSpec, RecoverySpec, StateSpec, parse_config
from battle_arena.custom_skills import CustomSkillError
from battle_arena.scaling import unit_attribute_value
from sgs_v2.battle_core.events import EventType

ROOT = Path(__file__).resolve().parents[1]

REAL_SKILLS = (
    "su_cheng_qi_li",
    "bao_li_wu_ren",
    "yong_guan_san_jun",
    "zhi_ge_wei_wu",
    "bai_qi_jie_ying",
    "yi_qi_dang_qian",
)
# 发动率加成档（用户选定）：前 5 个照摧锋断刃，一骑当千照当锋摧决。
BONUS_CUI = [{"source": "ADVANCEMENT", "amount": 0.0025},
             {"source": "COLLECTION", "amount": 0.01},
             {"source": "DYNAMIC", "amount": 0.005}]
BONUS_DANG = [{"source": "ADVANCEMENT", "amount": 0.005},
              {"source": "COLLECTION", "amount": 0.015},
              {"source": "DYNAMIC", "amount": 0.01}]


def _general(name, position="COMMANDER", *, carried=None, troops=5000, speed=100):
    general = {
        "name": name, "position": position, "troops": troops,
        "attack": 100, "defense": 100, "speed": speed, "intelligence": 100,
    }
    if carried:
        general["carried_skills"] = carried
    return general


def _skill(skill_id, **extra):
    skill = {
        "id": skill_id, "name": skill_id, "type": "ASSAULT",
        "activation_chance": 1.0,
    }
    skill.update(extra)
    return skill


def _hit(coefficient=0.1):
    return {"type": "damage", "damage_type": "WEAPON", "coefficient": coefficient}


def _enemies():
    return [
        _general("丙"),              # B1 主将
        _general("丁", "DEPUTY_1"),  # B2
        _general("戊", "DEPUTY_2"),  # B3
    ]


def _battle(skill, *, enemies=None, inherent=None, seed=5):
    attacker = _general("甲", carried=[skill], speed=300)
    if inherent is not None:
        attacker["inherent_skill"] = inherent
    config = parse_config({
        "max_rounds": 1,
        "teams": [
            {"generals": [attacker]},
            {"generals": _enemies() if enemies is None else enemies},
        ],
    })
    return build_battle(config, seed=seed)


def _unit(battle, name):
    for unit in battle.context.units.values():
        if getattr(unit, "name", None) == name:
            return unit
    raise AssertionError(f"unit not found: {name}")


def _fire(battle, target_name="丁"):
    """以 target_name 为普攻目标触发甲的全部突击战法。"""

    battle.scheduler.run_assault_skills(
        _unit(battle, "甲"), _unit(battle, target_name).unit_id
    )


class _Log:
    """订阅先于触发：收集伤害与状态施加事件。"""

    def __init__(self, battle):
        self.hits = []
        self.states = []
        bus = battle.context.event_bus
        bus.subscribe(EventType.DAMAGE_DEALT, self.hits.append)
        bus.subscribe(EventType.STATE_APPLIED, self.states.append)

    def hits_from(self, skill_id):
        return [
            e for e in self.hits
            if (e.payload or {}).get("source_skill_id") == skill_id
        ]

    def owners(self, state_id):
        return [
            e.payload.get("owner_id") for e in self.states
            if (e.payload or {}).get("state_id") == state_id
        ]


class _Draws:
    """按方法计数随机源的每次调用（伤害波动 ``randint`` 与选人
    ``sample`` / ``choice`` 分开看）；``chance_values`` 记录概率判定的概率值。"""

    def __init__(self, battle):
        self.by_method = {}
        self.chance_values = []
        random = battle.context.random
        for name in ("chance", "randint", "choice", "sample", "shuffle"):
            original = getattr(random, name, None)
            if original is None:
                continue
            self.by_method[name] = 0
            if name == "chance":
                def wrapped(probability, _original=original, _name=name):
                    self.by_method[_name] += 1
                    self.chance_values.append(float(probability))
                    return _original(probability)
            else:
                def wrapped(*args, _original=original, _name=name, **kwargs):
                    self.by_method[_name] += 1
                    return _original(*args, **kwargs)
            setattr(random, name, wrapped)

    @property
    def picks(self) -> int:
        """随机选人次数（目标抽取）。"""

        return self.by_method.get("sample", 0) + self.by_method.get("choice", 0)


class AssaultActionDefaultTargetTests(unittest.TestCase):
    """actions 里不写 target 的伤害 / 施加状态动作 = 本次突击目标。"""

    def test_damage_and_state_actions_hit_normal_attack_target(self) -> None:
        skill = _skill(
            "default_actions",
            actions=[
                _hit(),
                {"type": "state", "state_id": "disarm",
                 "duration": 1, "removable": True},
            ],
        )
        battle = _battle(skill)
        log = _Log(battle)
        jia, ding = _unit(battle, "甲"), _unit(battle, "丁")
        troops_before = jia.troops
        _fire(battle)
        self.assertEqual(
            [e.target_id for e in log.hits_from("default_actions")], [ding.unit_id],
            "伤害落在普攻目标（不是自身，也不是随机敌军）",
        )
        self.assertEqual(log.owners("disarm"), [ding.unit_id])
        self.assertEqual(jia.troops, troops_before, "不回落到自身")

    def test_nested_repeat_actions_hit_normal_attack_target(self) -> None:
        skill = _skill(
            "nested_repeat",
            actions=[{
                "type": "repeat", "min": 3, "max": 3,
                "actions": [_hit()],
            }],
        )
        battle = _battle(skill)
        log = _Log(battle)
        _fire(battle)
        ding = _unit(battle, "丁").unit_id
        self.assertEqual(
            [e.target_id for e in log.hits_from("nested_repeat")], [ding] * 3,
            "嵌套在 repeat 里的动作同样缺省打普攻目标",
        )

    def test_attribute_action_still_defaults_to_self(self) -> None:
        skill = _skill(
            "self_buff",
            actions=[{
                "type": "attribute", "attribute": "attack", "mode": "percent",
                "amount": 0.5, "duration": 1, "removable": True,
            }],
        )
        battle = _battle(skill)
        log = _Log(battle)
        jia, ding = _unit(battle, "甲"), _unit(battle, "丁")
        attack_before = unit_attribute_value(battle.context, jia, "ATTACK")
        ding_attack_before = unit_attribute_value(battle.context, ding, "ATTACK")
        _fire(battle)
        self.assertGreater(
            unit_attribute_value(battle.context, jia, "ATTACK"), attack_before,
            "属性动作仍缺省自身",
        )
        self.assertEqual(
            unit_attribute_value(battle.context, ding, "ATTACK"), ding_attack_before
        )
        self.assertEqual(log.hits, [])

    def test_normalizer_only_rewrites_damage_and_state(self) -> None:
        damage = DamageSpec(coefficient=0.1)
        state = StateSpec(state_id="disarm")
        explicit = DamageSpec(coefficient=0.1, target_mode="SINGLE_ENEMY_COMMANDER")
        recovery = RecoverySpec(amount=100)
        out = _assault_default_targets([damage, state, explicit, recovery])
        self.assertEqual([s.target_mode for s in out],
                         ["TRIGGER_TARGET", "TRIGGER_TARGET",
                          "SINGLE_ENEMY_COMMANDER", None])
        self.assertIsNone(damage.target_mode, "不修改原对象")
        untouched = [recovery]
        self.assertIs(_assault_default_targets(untouched), untouched, "无需改写时原样返回")

    def test_missing_assault_target_skips_action_without_self_hit(self) -> None:
        # 没有突击目标（触发目标缺失）时，缺省目标的伤害动作跳过。
        skill = _skill("no_target", actions=[_hit(50.0)])
        battle = _battle(skill)
        log = _Log(battle)
        jia = _unit(battle, "甲")
        runtime = next(
            r for r in battle.scheduler._runtimes_of(jia.unit_id)
            if r.definition.skill_id == "no_target"
        )
        troops_before = jia.troops
        plan = battle.scheduler._plan_of(runtime)
        battle.systems.action_executor.execute(
            list(plan.lowered_actions) + list(plan.user_actions),
            actor=jia, source_skill_id="no_target", source_skill_type="ASSAULT",
            trigger_target=None,
        )
        self.assertEqual(log.hits_from("no_target"), [])
        self.assertEqual(jia.troops, troops_before, "不得回落到自己身上")


class AssaultTopLevelTargetTests(unittest.TestCase):
    """顶层 target 三态：未写 = 继承；显式随机；指定单体。"""

    def test_unwritten_target_inherits_without_reroll(self) -> None:
        skill = _skill("inherit", damage={"type": "WEAPON", "coefficient": 0.01})
        battle = _battle(skill)
        log = _Log(battle)
        draws = _Draws(battle)
        ding = _unit(battle, "丁").unit_id
        for _ in range(20):
            _fire(battle)
        self.assertEqual([e.target_id for e in log.hits_from("inherit")], [ding] * 20)
        self.assertEqual(draws.picks, 0, "继承普攻目标不重新选人")

    def test_explicit_random_target_rerolls(self) -> None:
        skill = _skill(
            "random", target="SINGLE_RANDOM_ENEMY",
            damage={"type": "WEAPON", "coefficient": 0.01},
        )
        battle = _battle(skill)
        log = _Log(battle)
        draws = _Draws(battle)
        for _ in range(30):
            _fire(battle)
        targets = {e.target_id for e in log.hits_from("random")}
        self.assertGreater(len(targets), 1, "显式随机：目标不恒为普攻目标")
        self.assertEqual(draws.picks, 30, "显式随机：每次发动恰好多一次选人")
        self.assertEqual(len(log.hits_from("random")), 30)

    def test_specified_target_hits_enemy_commander(self) -> None:
        skill = _skill(
            "spec", target="SINGLE_ENEMY_COMMANDER",
            damage={"type": "WEAPON", "coefficient": 0.01},
        )
        battle = _battle(skill)
        log = _Log(battle)
        draws = _Draws(battle)
        _fire(battle, "丁")
        commander = _unit(battle, "丙").unit_id
        self.assertEqual(
            [e.target_id for e in log.hits_from("spec")], [commander],
            "指定目标：打敌军主将，而不是普攻目标丁",
        )
        self.assertEqual(draws.picks, 0, "指定目标不掷骰")

    def test_ally_group_and_action_only_targets_are_rejected(self) -> None:
        # v4.69：敌军全体（FIXED_ALL_ENEMIES）已支持；友军 / 我军群体与动作层
        # 专用目标写在顶层仍报错。
        for target in ("FIXED_ALL_TEAM", "FIXED_ALL_ALLIES",
                       "SINGLE_ENEMY_SPEED_BELOW_SELF"):
            with self.subTest(target=target):
                skill = _skill(
                    "bad", target=target,
                    damage={"type": "WEAPON", "coefficient": 0.1},
                )
                with self.assertRaisesRegex(CustomSkillError, "突击战法"):
                    _battle(skill)

    def test_all_enemies_top_level_target_hits_every_enemy(self) -> None:
        for target in ("FIXED_ALL_ENEMIES", "ALL_SINGLE_ENEMY"):
            with self.subTest(target=target):
                skill = _skill(
                    "all", target=target,
                    damage={"type": "WEAPON", "coefficient": 0.01},
                )
                battle = _battle(skill)
                log = _Log(battle)
                draws = _Draws(battle)
                _fire(battle, "丁")
                enemies = {_unit(battle, n).unit_id for n in ("丙", "丁", "戊")}
                self.assertEqual(
                    [e.target_id for e in log.hits_from("all")], sorted(enemies),
                    "对敌军全体：每名存活敌军各一次",
                )
                self.assertEqual(draws.picks, 0, "全体目标不掷选人骰")

    def test_all_enemies_assault_fires_when_normal_attack_target_is_dead(self) -> None:
        # “对敌军全体”不依赖普攻目标存活：普攻目标已阵亡时照常发动，打其余敌军。
        skill = _skill(
            "all", target="FIXED_ALL_ENEMIES",
            damage={"type": "WEAPON", "coefficient": 0.01},
        )
        enemies = _enemies()
        enemies[1] = _general("丁", "DEPUTY_1", troops=200)
        battle = _battle(skill, enemies=enemies)
        log = _Log(battle)
        jia, ding = _unit(battle, "甲"), _unit(battle, "丁")
        battle.systems.action_executor.execute(
            [DamageSpec(coefficient=50.0,
                        target_mode="SINGLE_LOWEST_TROOPS_ENEMY")],
            actor=jia, source_skill_id="killer",
        )
        self.assertFalse(ding.is_alive, "前置：普攻目标丁已阵亡")
        _fire(battle)
        alive = sorted({_unit(battle, n).unit_id for n in ("丙", "戊")})
        self.assertEqual([e.target_id for e in log.hits_from("all")], alive)

    def test_untargeted_action_in_all_enemies_assault_hits_first_target_only(self) -> None:
        # 已知边界（文档 7.8）：多目标突击里不写 target 的动作只打第一个结算
        # 目标——要打全体必须在动作上显式写 target。
        skill = _skill("all", target="FIXED_ALL_ENEMIES", actions=[_hit()])
        battle = _battle(skill)
        log = _Log(battle)
        _fire(battle, "丁")
        hits = log.hits_from("all")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].target_id, _unit(battle, "丙").unit_id)

    def test_random_pure_action_skill_fires_when_normal_attack_target_is_dead(
        self,
    ) -> None:
        # 描述"随机"的纯动作型突击（摧锋断刃同款结构）不依赖普攻目标存活：
        # 普攻目标已阵亡时照常发动（不经过 0 治疗载体组）。
        skill = _skill(
            "random_actions", target="SINGLE_RANDOM_ENEMY",
            actions=[{
                "type": "group", "target": "SINGLE_ENEMY_COMMANDER",
                "chance_all": 1.0, "actions": [_hit()],
            }],
        )
        enemies = _enemies()
        enemies[1] = _general("丁", "DEPUTY_1", troops=200)
        battle = _battle(skill, enemies=enemies)
        log = _Log(battle)
        jia, ding = _unit(battle, "甲"), _unit(battle, "丁")
        battle.systems.action_executor.execute(
            [DamageSpec(coefficient=50.0,
                        target_mode="SINGLE_LOWEST_TROOPS_ENEMY")],
            actor=jia, source_skill_id="killer",
        )
        self.assertFalse(ding.is_alive, "前置：普攻目标丁已阵亡")
        draws = _Draws(battle)
        _fire(battle)
        commander = _unit(battle, "丙").unit_id
        self.assertEqual(
            [e.target_id for e in log.hits_from("random_actions")], [commander],
            "显式随机的纯动作型突击照常发动",
        )
        self.assertEqual(draws.picks, 1, "先按声明随机选出突击目标（1 次），动作打主将不再选人")

    def test_random_pure_action_untargeted_actions_follow_declared_target(self) -> None:
        # 顶层声明随机 + 动作不写目标：动作跟随按声明选出的突击目标
        # （旧行为是打到自己）。
        skill = _skill(
            "random_actions", target="SINGLE_RANDOM_ENEMY", actions=[_hit()],
        )
        battle = _battle(skill)
        log = _Log(battle)
        draws = _Draws(battle)
        jia = _unit(battle, "甲")
        troops_before = jia.troops
        for _ in range(20):
            _fire(battle)
        hits = log.hits_from("random_actions")
        enemies = {_unit(battle, n).unit_id for n in ("丙", "丁", "戊")}
        self.assertEqual(len(hits), 20)
        self.assertTrue({e.target_id for e in hits} <= enemies, "不打自己")
        self.assertGreater(len({e.target_id for e in hits}), 1, "跟随随机目标")
        self.assertEqual(draws.picks, 20, "每次发动只选一次突击目标，动作跟随不再选人")
        self.assertEqual(jia.troops, troops_before)

    def test_inherit_pure_action_skill_is_cancelled_when_target_is_dead(self) -> None:
        # 对照：缺省继承的纯动作型突击，普攻目标已阵亡则整次取消（既有行为）。
        skill = _skill("inherit_actions", actions=[{
            "type": "group", "target": "SINGLE_ENEMY_COMMANDER",
            "chance_all": 1.0, "actions": [_hit()],
        }])
        enemies = _enemies()
        enemies[1] = _general("丁", "DEPUTY_1", troops=200)
        battle = _battle(skill, enemies=enemies)
        log = _Log(battle)
        jia, ding = _unit(battle, "甲"), _unit(battle, "丁")
        battle.systems.action_executor.execute(
            [DamageSpec(coefficient=50.0,
                        target_mode="SINGLE_LOWEST_TROOPS_ENEMY")],
            actor=jia, source_skill_id="killer",
        )
        _fire(battle)
        self.assertEqual(log.hits_from("inherit_actions"), [])

    def test_after_event_trigger_target_is_actual_target_when_random(self) -> None:
        # 战法声明随机目标时，"突击后"触发器的 TRIGGER_TARGET = 实际突击目标。
        probe = {
            "id": "after_probe", "name": "突击后探针", "type": "COMMAND",
            "target": "SELF",
            "triggers": [{
                "event": "ASSAULT_SKILL_AFTER", "chance": 1.0,
                "actions": [{"type": "state", "state_id": "insight",
                             "target": "TRIGGER_TARGET", "duration": 2}],
            }],
        }
        skill = _skill(
            "random", target="SINGLE_RANDOM_ENEMY",
            damage={"type": "WEAPON", "coefficient": 0.01},
        )
        battle = _battle(skill, inherent=probe)
        log = _Log(battle)
        battle.run()
        hits = log.hits_from("random")
        self.assertTrue(hits)
        self.assertEqual(log.owners("insight"), [hits[0].target_id])


class RealDataTests(unittest.TestCase):
    """真实库条目（data/skills.json）：固定发动率跑真实数据。"""

    @classmethod
    def setUpClass(cls) -> None:
        raw = json.loads(
            (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
        )["skill_library"]
        cls.skills = {sid: raw[sid] for sid in REAL_SKILLS}
        cls.configs = json.loads(
            (ROOT / "data" / "skill_config.json").read_text(encoding="utf-8")
        )["skills"]

    def _pinned(self, skill_id):
        skill = json.loads(json.dumps(self.skills[skill_id]))
        skill["id"] = skill_id
        skill["activation_chance"] = 1.0  # 固定发动，避免 35% / 40% 偶发
        return skill

    def test_real_entry_data(self) -> None:
        expected = {
            "su_cheng_qi_li": ("速乘其利", 0.35, 1.85, "silence"),
            "bao_li_wu_ren": ("暴戾无仁", 0.35, 1.96, "confusion"),
            "yong_guan_san_jun": ("勇冠三军", 0.35, 1.8, "stun"),
            "zhi_ge_wei_wu": ("止戈为武", 0.35, 1.95, "disarm"),
        }
        for sid, (name, rate, coefficient, state_id) in expected.items():
            with self.subTest(skill=sid):
                skill = self.skills[sid]
                self.assertEqual(skill["name"], name)
                self.assertEqual(skill["type"], "ASSAULT")
                self.assertEqual(skill["activation_chance"], rate)
                self.assertNotIn("target", skill, "描述是“对目标”：不写 target = 普攻目标")
                # v5.15：「造成伤害并使其 XX」绑定——状态写在伤害条目的
                # follow_up 里，伤害真实发生才施加到实际受到伤害的目标。
                self.assertEqual(skill["damage"], [{
                    "type": "WEAPON", "coefficient": coefficient,
                    "follow_up": [{"type": "state", "state_id": state_id,
                                   "expires_round": 1, "removable": True}],
                }])
                self.assertNotIn("apply_states", skill)
        bai = self.skills["bai_qi_jie_ying"]
        self.assertEqual(bai["name"], "百骑劫营")
        self.assertEqual(bai["activation_chance"], 0.4)
        self.assertEqual(bai["target"], "SINGLE_RANDOM_ENEMY", "描述明确“随机敌军单体”")
        self.assertEqual(bai["damage"], [{"type": "WEAPON", "coefficient": 1.62}])
        self.assertEqual(bai["actions"], [{
            "type": "group", "target": "SINGLE_ENEMY_COMMANDER",
            "chance_all": 0.5,
            "actions": [{"type": "damage", "damage_type": "WEAPON",
                         "coefficient": 1.2}],
        }])
        yiqi = self.skills["yi_qi_dang_qian"]
        self.assertEqual(yiqi["name"], "一骑当千")
        self.assertEqual(yiqi["type"], "ASSAULT")
        self.assertEqual(yiqi["activation_chance"], 0.3)
        self.assertEqual(yiqi["target"], "FIXED_ALL_ENEMIES", "描述明确“对敌军全体”")
        self.assertEqual(yiqi["actions"], [{
            "type": "conditional", "iterate": "SELF",
            "actions": [{"type": "damage", "damage_type": "WEAPON",
                         "coefficient": 0.72, "target": "FIXED_ALL_ENEMIES"}],
            "branches": [
                {"conditions": {"owner_position": "COMMANDER"}, "retarget": True,
                 "overrides": {"1": {"coefficient": 1.08}}},
                {"retarget": True},
            ],
        }])
        self.assertEqual(
            self.configs["yi_qi_dang_qian"]["description"],
            "普通攻击之后，对敌军全体发动一次兵刃攻击（伤害率72%）；"
            "自身为主将时，该次兵刃攻击更为强力（伤害率108%）",
        )
        self.assertNotIn("arena_assault_strike", self.configs, "测试库旧占位条目已删除")
        for sid in REAL_SKILLS:
            self.assertEqual(
                self.skills[sid]["activation_chance_bonus"],
                BONUS_DANG if sid == "yi_qi_dang_qian" else BONUS_CUI,
            )
            self.assertIn(sid, self.configs)
            self.assertTrue(self.configs[sid]["description"])

    def test_real_inherit_skills_hit_target_and_apply_control(self) -> None:
        expected = {
            "su_cheng_qi_li": (1.85, "silence"),
            "bao_li_wu_ren": (1.96, "confusion"),
            "yong_guan_san_jun": (1.8, "stun"),
            "zhi_ge_wei_wu": (1.95, "disarm"),
        }
        for sid, (coefficient, state_id) in expected.items():
            with self.subTest(skill=sid):
                battle = _battle(self._pinned(sid))
                log = _Log(battle)
                _fire(battle)
                hits = log.hits_from(sid)
                ding = _unit(battle, "丁").unit_id
                self.assertEqual([e.target_id for e in hits], [ding])
                self.assertEqual(hits[0].payload.get("damage_type"), "WEAPON")
                self.assertAlmostEqual(hits[0].payload.get("coefficient"), coefficient)
                self.assertEqual(log.owners(state_id), [ding])

    def test_real_bai_qi_jie_ying_random_hit_and_commander_followup(self) -> None:
        commander = "丙"
        for forced, expect_followup in ((True, True), (False, False)):
            with self.subTest(forced=forced):
                battle = _battle(self._pinned("bai_qi_jie_ying"))
                log = _Log(battle)
                draws = _Draws(battle)
                random = battle.context.random
                recorded = random.chance  # 已被 _Draws 包装（记录概率值）

                def forced_chance(probability, _recorded=recorded, _result=forced):
                    # 只接管 50% 那一次判定，其余概率照常掷骰。
                    if abs(float(probability) - 0.5) < 1e-9:
                        draws.chance_values.append(float(probability))
                        return _result
                    return _recorded(probability)

                random.chance = forced_chance
                _fire(battle)
                hits = log.hits_from("bai_qi_jie_ying")
                main = [e for e in hits
                        if abs(e.payload.get("coefficient") - 1.62) < 1e-9]
                extra = [e for e in hits
                         if abs(e.payload.get("coefficient") - 1.2) < 1e-9]
                enemies = {_unit(battle, n).unit_id for n in ("丙", "丁", "戊")}
                self.assertEqual(len(main), 1)
                self.assertIn(main[0].target_id, enemies, "主伤害打随机敌军单体")
                self.assertEqual(main[0].payload.get("damage_type"), "WEAPON")
                self.assertIn(0.5, draws.chance_values, "额外一击按 50% 判定")
                if expect_followup:
                    self.assertEqual(
                        [e.target_id for e in extra],
                        [_unit(battle, commander).unit_id],
                        "判定成功：对敌军主将额外 120% 兵刃",
                    )
                else:
                    self.assertEqual(extra, [], "判定失败：没有额外一击")

    def test_real_skills_smoke_over_seeds(self) -> None:
        for sid in REAL_SKILLS:
            hits = 0
            for seed in (1, 2, 3):
                battle = _battle(self._pinned(sid), seed=seed)
                log = _Log(battle)
                battle.run()
                hits += len(log.hits_from(sid))
            with self.subTest(skill=sid):
                self.assertGreater(hits, 0, "固定发动率下整场跑完应有伤害结算")

    def test_real_yi_qi_dang_qian_commander_and_deputy_coefficients(self) -> None:
        # 主将携带：对敌军全体 108%；副将携带：72%；每名敌军各一次、不打自己。
        sid = "yi_qi_dang_qian"
        for position, coefficient in (("COMMANDER", 1.08), ("DEPUTY_1", 0.72)):
            with self.subTest(position=position):
                carrier = _general("骑将", position,
                                   carried=[self._pinned(sid)], speed=300)
                partner = _general(
                    "副将" if position == "COMMANDER" else "主帅",
                    "DEPUTY_1" if position == "COMMANDER" else "COMMANDER",
                    speed=10,
                )
                generals = [carrier, partner] if position == "COMMANDER" else [partner, carrier]
                config = parse_config({
                    "max_rounds": 1,
                    "teams": [{"generals": generals}, {"generals": _enemies()}],
                })
                battle = build_battle(config, seed=5)
                log = _Log(battle)
                carrier_unit = _unit(battle, "骑将")
                battle.scheduler.run_assault_skills(
                    carrier_unit, _unit(battle, "丁").unit_id
                )
                hits = log.hits_from(sid)
                enemy_ids = {_unit(battle, n).unit_id for n in ("丙", "丁", "戊")}
                self.assertEqual(sorted(e.target_id for e in hits), sorted(enemy_ids),
                                 "每名敌军各一次")
                self.assertEqual(
                    {round(e.payload.get("coefficient"), 6) for e in hits}, {coefficient}
                )
                self.assertEqual({e.payload.get("damage_type") for e in hits}, {"WEAPON"})
                self.assertFalse([e for e in hits if e.target_id == carrier_unit.unit_id],
                                 "不得打到自己（分支必须 retarget）")


if __name__ == "__main__":
    unittest.main()

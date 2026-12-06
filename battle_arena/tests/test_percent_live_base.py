# -*- coding: utf-8 -*-
"""v4.87 percent 基数实时化专项（A-D 块，计划 §4）。

- A：percent 施加时刻按目标实时值换算固定变化量落地（落地后不变）；
     战前阶段实时值 = 含适性与此前战前修改；两段同属性第二段基数含第一段；
- B：偷取守恒（方案甲）——被偷方降低量 D 与获得方 +D 逐位相等；recipient
     聚合 ΣD；获得侧战报按点数 + 动词（操权御衡"夺取"，其余"偷取"）；
- C：difference 缩放读双方实时差；
- D：龙胆首层快照——首层按获得时刻实时换算、后续层复制记录值、记录
     状态不在战报渲染。
"""
import unittest

from battle_arena import build_battle
from battle_arena.config import parse_config
from battle_arena.report import render_report
from battle_arena.scaling import unit_attribute_value


def _g(name, speed=100, attack=200, defense=200, intelligence=200, **extra):
    base = {
        "name": name, "attack": attack, "defense": defense,
        "speed": speed, "intelligence": intelligence, "troops": 100000,
    }
    base.update(extra)
    return base


_SPECIAL_STATES = None


def _special_states():
    global _SPECIAL_STATES
    if _SPECIAL_STATES is None:
        import json
        from pathlib import Path

        lib = json.loads(
            (Path(__file__).resolve().parent.parent / "data" / "skills.json")
            .read_text(encoding="utf-8")
        )
        _SPECIAL_STATES = lib["special_states"]
    return _SPECIAL_STATES


def _attr_delta_events(battle, skill_id, target_id):
    """收集指定技能对目标造成的属性修饰 landed delta（含 percent 换算）。"""

    out = []
    for event in battle.context.event_bus.history:
        payload = event.payload or {}
        if (
            event.event_type.name == "STATE_APPLIED"
            and payload.get("state_id") == "runtime_attribute_bonus"
            and payload.get("source_skill_id") == skill_id
            and event.target_id == target_id
        ):
            params = payload.get("runtime_params") or {}
            amount = params.get("amount")
            mode = params.get("mode")
            base = params.get("base_value")
            delta = (
                amount * base
                if mode == "percent" and base is not None
                else amount
            )
            out.append((params.get("attribute"), float(delta)))
    return out


class PercentLiveBaseTests(unittest.TestCase):
    """A 块：percent 施加时刻实时换算 + 落地不变。"""

    def _battle(self, actions, rounds=2, seed=5):
        config = parse_config({
            "max_rounds": rounds, "seed": seed,
            "skill_library": {"probe": {
                "id": "probe", "name": "探针", "type": "PASSIVE",
                "target": "SELF",
                "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                              "conditions": {"min_round": 1, "max_round": 1},
                              "actions": actions}],
            }},
            "teams": [
                {"generals": [_g("甲", speed=300, attack=200,
                                 position="COMMANDER", inherent_skill="probe")]},
                {"generals": [_g("乙", speed=50, attack=100, defense=100,
                                 intelligence=100, position="COMMANDER")]},
            ],
        })
        return build_battle(config, seed=seed)

    def test_percent_base_includes_prior_flat(self) -> None:
        # 同一动作序列：先 flat -20 再 percent -3% ——第二段基数 = 实时 80。
        battle = self._battle([
            {"type": "attribute", "target": "SINGLE_RANDOM_ENEMY",
             "attribute": "attack", "mode": "flat", "amount": -20,
             "duration": 99},
            {"type": "attribute", "target": "SINGLE_RANDOM_ENEMY",
             "attribute": "attack", "mode": "percent", "amount": -0.03,
             "duration": 99},
        ])
        battle.run()
        deltas = [d for (a, d) in _attr_delta_events(battle, "probe", "B1")
                  if a == "attack"]
        self.assertEqual(len(deltas), 2)
        self.assertAlmostEqual(deltas[0], -20.0, places=6)
        self.assertAlmostEqual(deltas[1], -2.4, places=6,
                               msg="percent 基数应含先前 flat（100-20=80×3%）")

    def test_percent_lands_fixed_after_application(self) -> None:
        # 两段 percent 来自不同战法（同技能两段会被同组覆盖刷新）：
        # 第一段 -10%（基数 100 → -10）；第二段 -10% 的基数含第一段
        # （实时 90 → -9）——第一段落地值不随后续变化漂移。
        percent = lambda skill_id: {
            "id": skill_id, "name": f"百分比{skill_id}", "type": "PASSIVE",
            "target": "SELF", "activation_chance": 1.0,
            "triggers": [{
                "event": "ACTION_START_SKILLS", "chance": 1.0,
                "conditions": {"min_round": 1, "max_round": 1},
                "actions": [{
                    "type": "attribute", "target": "SINGLE_RANDOM_ENEMY",
                    "attribute": "attack", "mode": "percent", "amount": -0.1,
                    "duration": 99,
                }],
            }],
        }
        config = parse_config({
            "max_rounds": 2, "seed": 5,
            "skill_library": {"probe": percent("probe"),
                              "probe2": percent("probe2")},
            "teams": [
                {"generals": [_g("甲", speed=300, attack=200,
                                 position="COMMANDER",
                                 inherent_skill="probe",
                                 carried_skills=["probe2"])]},
                {"generals": [_g("乙", speed=50, attack=100, defense=100,
                                 intelligence=100, position="COMMANDER")]},
            ],
        })
        battle = build_battle(config, seed=5)
        battle.run()
        deltas = [d for skill in ("probe", "probe2")
                  for (a, d) in _attr_delta_events(battle, skill, "B1")
                  if a == "attack"]
        self.assertAlmostEqual(deltas[0], -10.0, places=6)
        self.assertAlmostEqual(deltas[1], -9.0, places=6,
                               msg="第二段基数应含第一段（滚雪球口径）")


class StealConservationTests(unittest.TestCase):
    """B 块：偷取守恒（方案甲 -D/+D）+ 获得侧战报。"""

    def _battle(self, skill, seed=9):
        config = parse_config({
            "max_rounds": 1, "seed": seed,
            "skill_library": {"probe": skill},
            "special_states": _special_states(),
            "teams": [
                {"generals": [
                    {"name": "刘宏", "position": "COMMANDER", "attack": 20,
                     "defense": 60, "speed": 40, "intelligence": 110,
                     "troops": 100000, "inherent_skill": "probe"},
                ]},
                {"generals": [
                    _g("敌一", speed=300, attack=150, position="COMMANDER"),
                    _g("敌二", speed=290, attack=150, position="DEPUTY_1"),
                ]},
            ],
        })
        return build_battle(config, seed=seed)

    def _cao_quan(self, **extra):
        import json
        from pathlib import Path

        lib = json.loads(
            (Path(__file__).resolve().parent.parent / "data" / "skills.json")
            .read_text(encoding="utf-8")
        )
        skill = lib["skill_library"]["cao_quan_yu_heng"]
        skill = dict(skill)
        skill["id"] = "probe"
        skill.update(extra)
        return skill

    def test_cao_quan_conservation_and_verb(self) -> None:
        # 操权御衡（verb=夺取）：每对属性事件 -D/+D 恒等；获得侧行带
        # "来源：夺取 X"；被偷方行按"降低当前值（X）的y%"。
        battle = self._battle(self._cao_quan())
        battle.run()
        downs, ups = [], []
        for event in battle.context.event_bus.history:
            payload = event.payload or {}
            if (
                event.event_type.name == "STATE_APPLIED"
                and payload.get("state_id") == "runtime_attribute_bonus"
            ):
                params = payload.get("runtime_params") or {}
                amount, mode = params.get("amount"), params.get("mode")
                base = params.get("base_value")
                delta = (amount * base if mode == "percent" and base is not None
                         else amount)
                entry = (params.get("attribute"), float(delta))
                if payload.get("stolen_from"):
                    ups.append((payload.get("stolen_from"), *entry))
                else:
                    downs.append((event.target_id, *entry))
        self.assertTrue(ups, "应有获得侧事件")
        checked = 0
        for donor, attribute, up in ups:
            for (target_id, attr, down) in downs:
                if target_id == donor and attr == attribute:
                    self.assertAlmostEqual(down + up, 0.0, places=6,
                                           msg=f"{attribute} 守恒破坏")
                    checked += 1
        self.assertGreater(checked, 0, "获得侧事件应能对上被偷方事件")
        text = render_report(battle.context, battle.scheduler.records)
        gain_lines = [l.strip() for l in text.splitlines()
                      if "获得状态【属性修饰】" in l and "来源：夺取" in l]
        self.assertTrue(gain_lines, "获得侧应有夺取专行")
        import re
        self.assertTrue(any(
            re.search(r"（来源：夺取 敌[一二]）$", l) for l in gain_lines
        ), f"获得侧行应按点数 + 动词结尾：{gain_lines[0]}")
        pct_lines = [l for l in text.splitlines() if "当前值" in l and "%" in l]
        self.assertTrue(pct_lines, "被偷方行应按当前值百分比展示")

    def test_plain_steal_uses_default_verb(self) -> None:
        # 无 verb 键的普通偷取：获得侧行动词仍为"偷取"、守恒成立；且
        # 未声明 max_stacks → 获得侧同来源覆盖刷新（v4.87 修正口径：
        # 夺魂挟魄类语义，同属性同来源只有一份、后偷覆盖先偷）。
        skill = {
            "id": "probe", "name": "普通偷取探针", "type": "PASSIVE",
            "target": "SELF", "activation_chance": 1.0,
            "triggers": [{"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                          "actions": [{
                              "type": "steal", "target": "ALL_ENEMIES",
                              "attributes": ["attack"], "mode": "percent",
                              "amount": 0.05, "duration": 99,
                          }]}],
        }
        battle = self._battle(skill)
        battle.run()
        downs, ups = [], []
        gain_applied = 0
        for event in battle.context.event_bus.history:
            payload = event.payload or {}
            if (
                event.event_type.name == "STATE_APPLIED"
                and payload.get("state_id") == "runtime_attribute_bonus"
            ):
                params = payload.get("runtime_params") or {}
                amount, mode = params.get("amount"), params.get("mode")
                base = params.get("base_value")
                delta = (amount * base if mode == "percent" and base is not None
                         else amount)
                entry = (params.get("attribute"), float(delta))
                if payload.get("stolen_from"):
                    ups.append((payload.get("stolen_from"), *entry))
                    gain_applied += 1
                else:
                    downs.append((event.target_id, *entry))
        self.assertTrue(ups)
        for donor, attribute, up in ups:
            match = [d for (t, a, d) in downs if t == donor and a == attribute]
            self.assertTrue(match, f"{attribute} 应有对应被偷方事件")
            self.assertAlmostEqual(match[0] + up, 0.0, places=6)
        # 获得侧每属性只有 1 份施加（两目标各偷一次 → 攻击 1 份 + 刷新）
        self.assertEqual(gain_applied, 1,
                         "未声明 max_stacks 的偷取获得侧应覆盖刷新")
        text = render_report(battle.context, battle.scheduler.records)
        self.assertTrue(any(
            "来源：偷取" in l for l in text.splitlines()
        ), "普通偷取获得侧行动词应为偷取")

    def test_declared_max_stacks_gains_stack(self) -> None:
        # 操权御衡口径（描述写明"可叠加"）：steal 声明 max_stacks 时
        # 获得侧逐次独立叠加——3 回合 3 份，每份 = 当次被偷方降低量。
        skill = {
            "id": "probe", "name": "叠加偷取探针", "type": "PASSIVE",
            "target": "SELF", "activation_chance": 1.0,
            "triggers": [{"event": "ACTION_START_SKILLS", "chance": 1.0,
                          "actions": [{
                              "type": "steal", "target": "SINGLE_RANDOM_ENEMY",
                              "attributes": ["attack"], "mode": "percent",
                              "amount": 0.05, "duration": 99,
                              "max_stacks": 99,
                          }]}],
        }
        config = parse_config({
            "max_rounds": 3, "seed": 9,
            "skill_library": {"probe": skill},
            "teams": [
                {"generals": [
                    {"name": "甲", "position": "COMMANDER", "attack": 20,
                     "defense": 60, "speed": 40, "intelligence": 110,
                     "troops": 100000, "inherent_skill": "probe"},
                ]},
                {"generals": [
                    _g("乙", speed=300, attack=150, position="COMMANDER"),
                ]},
            ],
        })
        battle = build_battle(config, seed=9)
        battle.run()
        gain_events = [
            event for event in battle.context.event_bus.history
            if event.event_type.name == "STATE_APPLIED"
            and (event.payload or {}).get("stolen_from")
        ]
        self.assertEqual(len(gain_events), 3,
                         "声明 max_stacks 的偷取获得侧应逐次叠加（3 回合 3 份）")


class DifferenceLiveTests(unittest.TestCase):
    """C 块：*_DIFFERENCE 缩放读双方实时差。"""

    def test_speed_difference_reads_live(self) -> None:
        # 威武并昭场景：SPEED_DIFFERENCE 缩放挂在敌方主将行动事件上
        # （trigger_target = 敌方主将）。甲方面板 200，战前 flat +50 →
        # 实时 250；乙方主将 100。实时差 = 150 → 因子 ((150+0)/150)=1.0
        # → 数值 30。（若读面板基础差 200-100=100 → 因子 2/3 → 20。）
        skill = {
            "id": "probe", "name": "速度差探针", "type": "PASSIVE",
            "target": "SELF", "activation_chance": 1.0,
            "triggers": [
                {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                    {"type": "attribute", "target": "SELF",
                     "attribute": "speed", "mode": "flat", "amount": 50,
                     "duration": 99, "removable": False},
                ]},
                {"event": "ENEMY_COMMANDER_BEFORE_ACTION", "chance": 1.0,
                 "actions": [{
                     "type": "attribute", "target": "SELF",
                     "attribute": "speed", "mode": "flat", "amount": 30,
                     "scaling": {"attribute": "SPEED_DIFFERENCE",
                                 "a": 0, "b": 150, "c": 1},
                     "duration": 99,
                 }]},
            ],
        }
        config = parse_config({
            "max_rounds": 2, "seed": 4,
            "skill_library": {"probe": skill},
            "teams": [
                {"generals": [_g("甲", speed=200, attack=200,
                                 position="COMMANDER", inherent_skill="probe")]},
                {"generals": [_g("乙", speed=100, attack=100,
                                 position="COMMANDER")]},
            ],
        })
        battle = build_battle(config, seed=4)
        battle.run()
        # 第二笔与第一笔同技能同属性 → 同组刷新：金额走 STATE_REFRESHED
        #（其 payload 用 new_source_skill_id）。逐次刷新本身就是实时差的
        # 再证明：第 2 回合刷新金额随已变化的速度递减（30 → 26）。
        amounts = []
        for event in battle.context.event_bus.history:
            payload = event.payload or {}
            if (
                event.event_type.name in ("STATE_APPLIED", "STATE_REFRESHED")
                and payload.get("state_id") == "runtime_attribute_bonus"
                and event.target_id == "A1"
                and (
                    payload.get("source_skill_id") == "probe"
                    or payload.get("new_source_skill_id") == "probe"
                )
            ):
                params = payload.get("runtime_params") or {}
                if params.get("attribute") == "speed":
                    amounts.append(float(params.get("amount")))
        # buff +50、刷新 30 × 1.0（读面板基础差会是 20）、第 2 回合刷新
        # （速度 200+30=230，差 130 → 26）。
        self.assertEqual(len(amounts), 3, f"应有施加 + 两次刷新：{amounts}")
        self.assertAlmostEqual(amounts[0], 50.0, places=6)
        self.assertAlmostEqual(amounts[1], 30.0, places=6,
                               msg="SPEED_DIFFERENCE 应读双方实时差")
        self.assertAlmostEqual(amounts[2], 26.0, places=6,
                               msg="刷新重算应继续读实时差")


class LongDanSnapshotTests(unittest.TestCase):
    """D 块：龙胆首层快照复制 + 记录状态不渲染。"""

    ATTACK = 300.0

    def _battle(self):
        skill = {
            "id": "probe", "name": "龙胆探针", "type": "PASSIVE",
            "target": "SELF", "activation_chance": 1.0,
            "triggers": [
                # 战前：第 1 层龙胆（按面板实时换算）+ flat +100 武力
                {"event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
                    {"type": "state", "state_id": "long_dan", "target": "SELF",
                     "duration": 99, "stack_mode": "instance", "max_stacks": 7,
                     "removable": False},
                    {"type": "attribute", "target": "SELF",
                     "attribute": "attack", "mode": "flat", "amount": 100,
                     "duration": 99, "removable": False},
                ]},
                # 第 1 回合：第 2 层（武力已 +100，应复制首层记录值）
                {"event": "ROUND_START", "chance": 1.0,
                 "conditions": {"min_round": 1, "max_round": 1},
                 "actions": [
                     {"type": "state", "state_id": "long_dan",
                      "target": "SELF", "duration": 99,
                      "stack_mode": "instance", "max_stacks": 7,
                      "removable": False},
                 ]},
            ],
        }
        config = parse_config({
            "max_rounds": 2, "seed": 3,
            "skill_library": {"probe": skill},
            "special_states": _special_states(),
            "teams": [
                {"generals": [
                    {"name": "赵云", "position": "COMMANDER",
                     "attack": int(self.ATTACK), "defense": 200, "speed": 100,
                     "intelligence": 150, "troops": 100000,
                     "inherent_skill": "probe"},
                ]},
                {"generals": [
                    _g("敌一", speed=300, attack=150, position="COMMANDER"),
                ]},
            ],
        })
        return build_battle(config, seed=3)

    def test_first_layer_snapshot_and_copy(self) -> None:
        battle = self._battle()
        samples = {}

        def on_event(event):
            if event.event_type.name == "ROUND_STARTED" and event.round_no == 2:
                ctx = battle.context
                marks = ctx.states.find(state_id="long_dan_first_mark")
                self.assertTrue(marks, "应存在龙胆首层记录状态")
                samples["deltas"] = dict(
                    getattr(marks[-1].runtime_params, "snapshot_deltas", ())
                )
                samples["layers"] = len(ctx.states.find(state_id="long_dan"))
                owner = ctx.units["A1"]
                samples["attack"] = unit_attribute_value(ctx, owner, "ATTACK")
                samples["defense"] = unit_attribute_value(ctx, owner, "DEFENSE")

        battle.context.event_bus.subscribe_all(on_event)
        battle.run()

        factor = (self.ATTACK + 250.4) / 514.7
        rate = min(0.07 * factor, 0.09)
        expect_attack = self.ATTACK * rate
        expect_defense = 200.0 * rate
        self.assertEqual(samples["layers"], 2)
        self.assertAlmostEqual(samples["deltas"]["attack"], expect_attack,
                               places=6, msg="首层按施加时刻实时换算")
        self.assertAlmostEqual(samples["deltas"]["defense"], expect_defense,
                               places=6)
        # 第 2 层在武力 +100 后施加仍复制记录值 → 300+100+2×首层
        self.assertAlmostEqual(
            samples["attack"], 300 + 100 + 2 * expect_attack, places=6,
            msg="后续层应复制首层记录值",
        )
        self.assertAlmostEqual(
            samples["defense"], 200 + 2 * expect_defense, places=6,
        )

    def test_record_state_hidden_in_report(self) -> None:
        battle = self._battle()
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertNotIn("龙胆首层记录", text, "记录状态不得出现在战报")
        self.assertIn("获得状态【龙胆】", text, "龙胆本体照常渲染")


if __name__ == "__main__":
    unittest.main()

# -*- coding:utf-8 -*-
"""望族（eq_wang_zu，袁氏家谱专属特技）引擎定义测试（v5.35）。

被测数据：``data/equipment_skill_defs_batch11.json``——望族一条 PASSIVE，
id / name / description 逐字取自 ``data/equipment_skills.json``。

望族原文：「袁氏家谱专属，袁术装备时，首回合获得玉玺的概率提升至65%」。
实现口径：符命自立（fu_ming_zi_li）第 1 回合的 50% 触发器是**可覆盖入口**
（概率写在触发器上，不把 65 写死在战法里）；望族定义顶层声明
``trigger_chance_overrides``（skill_id + trigger_index + chance），builder
注册该武将战法时按绝对值替换目标触发器的概率（「提升至 65%」，非加成）。

覆盖：
- 定义文件自检：键 = id、元数据逐字一致、PASSIVE、``parse_skill_spec``
  可解析、覆盖声明形状；
- 管线：有望族 → 绑定触发器概率 0.65；无望族 → 0.5；同队另一名带
  符命自立的武将不受影响（按单位隔离，不改全局战法库）；
- 行为：固定种子（seed=5 / seed=10）下，基础 50% 第 1 回合未中（第 2
  回合必得），带望族时 65% 第 1 回合即获得玉玺；
- 越界防护：trigger_index 超出触发器数量时战斗构建报中文错。

战斗配置全部内联，``data/equipment_skills.json`` 只读作元数据参照，
不读写用户战斗数据。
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
from battle_arena.config import ConfigError, parse_config, parse_skill_spec  # noqa: E402
from battle_arena.equipment import load_skills  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

BATCH11_PATH = ROOT / "data" / "equipment_skill_defs_batch11.json"
DEFS = json.loads(BATCH11_PATH.read_text(encoding="utf-8"))
META = load_skills()
SKILLS_DOC = json.loads(
    (ROOT / "data" / "skills.json").read_text(encoding="utf-8")
)
LIBRARY = SKILLS_DOC["skill_library"]
SPECIAL_STATES = SKILLS_DOC["special_states"]

EXPECTED_IDS = frozenset({"eq_wang_zu"})


def _probe_def(skill_id="bl_active", name="普攻探针"):
    return {
        "id": skill_id,
        "name": name,
        "type": "ACTIVE",
        "activation_chance": 1.0,
        "target": "SINGLE_RANDOM_ENEMY",
        "damage": {"type": "WEAPON", "coefficient": 1.0},
    }


def _general(name, *, speed, position="COMMANDER", equipment_skills=None):
    general = {
        "name": name,
        "position": position,
        "troops": 100000,
        "attack": 240,
        "defense": 200,
        "speed": speed,
        "intelligence": 100,
        "level": 50,
        "troop_type": "CAVALRY",
        "inherent_skill": "fu_ming_zi_li",
        "carried_skills": [],
    }
    if equipment_skills is not None:
        general["equipment_skills"] = list(equipment_skills)
    return general


def _battle_config(*, holder_equipment=None, extra_library=None,
                   second_holder=False, max_rounds=2):
    """甲（自带符命自立，可选望族）对 乙；配置全部内联。"""

    library = dict(LIBRARY)
    library["bl_active"] = _probe_def()
    library.update(DEFS)
    if extra_library:
        library.update(extra_library)
    holder = _general(
        "甲", speed=300,
        equipment_skills=holder_equipment,
    )
    generals = [holder]
    if second_holder:
        generals.append(
            _general("丙", speed=200, position="DEPUTY_1")
        )
    return {
        "battle_id": "equipment-skills-batch11-test",
        "max_rounds": max_rounds,
        "skill_library": library,
        "special_states": SPECIAL_STATES,
        "teams": [
            {"team_id": "A", "generals": generals},
            {"team_id": "B", "generals": [_general("乙", speed=10)]},
        ],
    }


def _run(config, *, seed):
    battle = build_battle(parse_config(config), seed=seed)
    applied = []

    def on_applied(event):
        payload = event.payload or {}
        # 只看甲方（A1）的玉玺事件；乙也带符命自立时不算在内。
        if payload.get("state_id") == "yu_xi" and event.target_id == "A1":
            applied.append((event.round_no, event.target_id))

    battle.context.event_bus.subscribe(EventType.STATE_APPLIED, on_applied)
    battle.run()
    return battle, applied


def _fu_ming_bindings(battle, owner_id):
    return sorted(
        (
            binding.index,
            float(binding.trigger.chance),
            binding.trigger.trigger_round,
        )
        for binding in tuple(battle.systems.skill_trigger_system._bindings)
        if binding.owner_id == owner_id
        and binding.skill_id == "fu_ming_zi_li"
    )


class DefsFileTests(unittest.TestCase):
    """定义文件自检：键 = id、元数据逐字一致、可解析。"""

    def test_exactly_expected_ids(self) -> None:
        self.assertEqual(set(DEFS), set(EXPECTED_IDS))

    def test_key_equals_id_and_metadata_verbatim(self) -> None:
        for skill_id, definition in DEFS.items():
            entry = META.get(skill_id)
            self.assertIsInstance(entry, dict, f"元数据缺少 {skill_id}")
            self.assertEqual(definition["id"], skill_id, skill_id)
            self.assertEqual(definition["name"], entry["name"], skill_id)
            self.assertEqual(
                definition["description"], entry["description"], skill_id
            )
        # 武将专属门禁在元数据（item_skill_ids 按 holder_name 过滤）。
        self.assertEqual(META["eq_wang_zu"]["generals"], ["袁术"])

    def test_shape_passive_self_full_activation(self) -> None:
        definition = DEFS["eq_wang_zu"]
        self.assertEqual(definition["type"], "PASSIVE")
        self.assertEqual(definition["target"], "SELF")
        self.assertEqual(definition["activation_chance"], 1.0)
        self.assertIsInstance(definition["triggers"], list)

    def test_override_declaration(self) -> None:
        spec = parse_skill_spec(
            "eq_wang_zu", "$.skill_library.eq_wang_zu", DEFS
        )
        self.assertEqual(len(spec.trigger_chance_overrides), 1)
        override = spec.trigger_chance_overrides[0]
        self.assertEqual(override.skill_id, "fu_ming_zi_li")
        self.assertEqual(override.trigger_index, 0)
        self.assertEqual(override.chance, 0.65)
        # 战法本体不写 65：符命自立首回合触发器保持 50% 基准。
        fu_ming = parse_skill_spec(
            "fu_ming_zi_li",
            "$.skill_library.fu_ming_zi_li",
            LIBRARY,
        )
        self.assertEqual(fu_ming.triggers[0].chance, 0.5)


class OverridePlumbingTests(unittest.TestCase):
    """管线：绑定触发器概率按单位覆盖，无望族保持基准。"""

    def test_binding_chance_overridden_with_trait(self) -> None:
        battle, _ = _run(
            _battle_config(holder_equipment=["eq_wang_zu"]), seed=1
        )
        self.assertEqual(
            _fu_ming_bindings(battle, "A1"),
            [(0, 0.65, 1), (1, 1.0, 2)],
            "有望族：首回合触发器 65%，次回合必得 100%",
        )

    def test_binding_chance_base_without_trait(self) -> None:
        battle, _ = _run(_battle_config(), seed=1)
        self.assertEqual(
            _fu_ming_bindings(battle, "A1"),
            [(0, 0.5, 1), (1, 1.0, 2)],
            "无望族：首回合触发器保持 50%",
        )

    def test_per_unit_isolation(self) -> None:
        # 甲带望族、丙不带：同一战斗里两人绑定互不影响。
        battle, _ = _run(
            _battle_config(
                holder_equipment=["eq_wang_zu"], second_holder=True
            ),
            seed=1,
        )
        self.assertEqual(
            _fu_ming_bindings(battle, "A1")[0], (0, 0.65, 1), "甲（有望族）"
        )
        self.assertEqual(
            _fu_ming_bindings(battle, "A2")[0], (0, 0.5, 1), "丙（无望族）"
        )

    def test_override_ignores_skills_the_unit_lacks(self) -> None:
        # 望族声明的覆盖只作用于本单位携带的 fu_ming_zi_li；目标不在
        # 绑定里时安静跳过（本例丙没有该战法也能正常开战）。
        config = _battle_config(holder_equipment=["eq_wang_zu"])
        config["teams"][0]["generals"][0]["inherent_skill"] = "bl_active"
        battle, _ = _run(config, seed=1)
        self.assertEqual(_fu_ming_bindings(battle, "A1"), [])

    def test_out_of_range_trigger_index_fails_loudly(self) -> None:
        bad_defs = {
            "eq_bad_override": {
                "id": "eq_bad_override",
                "name": "越界探针",
                "description": "测试用：覆盖越界",
                "type": "PASSIVE",
                "activation_chance": 1.0,
                "target": "SELF",
                "trigger_chance_overrides": [
                    {
                        "skill_id": "fu_ming_zi_li",
                        "trigger_index": 5,
                        "chance": 0.65,
                    }
                ],
                "triggers": [
                    {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                     "actions": []}
                ],
            }
        }
        config = _battle_config(
            holder_equipment=["eq_bad_override"], extra_library=bad_defs
        )
        with self.assertRaises(ConfigError):
            build_battle(parse_config(config), seed=1)


class BehaviorTests(unittest.TestCase):
    """行为：固定种子下 65% 把首回合获得提前（50% 未中 → 65% 掷中）。"""

    def test_wang_zu_moves_acquisition_to_round1(self) -> None:
        for seed in (5, 10):
            _, without = _run(_battle_config(), seed=seed)
            _, with_trait = _run(
                _battle_config(holder_equipment=["eq_wang_zu"]), seed=seed
            )
            self.assertEqual(
                [round_no for round_no, _ in without], [2],
                f"seed={seed}：无望族时 50% 未中，第 2 回合必得",
            )
            self.assertEqual(
                [round_no for round_no, _ in with_trait], [1],
                f"seed={seed}：有望族时 65% 首回合即获得玉玺",
            )

    def test_acquired_stack_is_identical_shape(self) -> None:
        # 望族只改获取概率，不改玉玺效果本身：获得回合的成套状态一致。
        battle, _ = _run(
            _battle_config(holder_equipment=["eq_wang_zu"]), seed=5
        )
        params = {
            event.payload.get("state_id"): event.payload.get("runtime_params")
            for event in battle.context.event_bus.history
            if event.event_type is EventType.STATE_APPLIED
            and event.payload.get("source_skill_id") == "fu_ming_zi_li"
            and event.target_id == "A1"
            and event.round_no == 1
        }
        self.assertEqual(
            set(params), {"yu_xi", "critical", "strategy_critical",
                          "arena_activation_up"},
        )
        self.assertEqual(params["critical"]["chance"], 1.0)
        self.assertAlmostEqual(params["critical"]["round_decay"],
                               0.14285714285714285, places=18)


if __name__ == "__main__":
    unittest.main()

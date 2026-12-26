# -*- coding:utf-8 -*-
"""真实持有者集成测试（v5.35 第二波收口）。

元数据翻转后，用**真实武将库 + 真实战法定义 + 真实特技定义**验证：
给持有者穿上带对应特技的装备（走 ``web_data.build_battle_config`` 的
``equipment_loadout`` 通道：临时数据目录写 ``equipment_data.json`` 穿戴
状态），逐条断言效果真的出现。覆盖：

- 夏侯渊（将行其疾 + 奇袭）、貂蝉（闭月 + 佳人）、华佗（青囊 + 济世）、
  黄月英（工神 + 机巧）、袁术（符命自立 + 望族）、于吉（行雨）、
  左慈（奇门）、SP袁绍（号令）、孙权（千钧）、诸葛亮（天机）、
  司马懿（长虑）、张角（道纲）、关兴（龙骧）、曹操（奸雄）、
  吕蒙（乔装）、马岱（锋啸）、马超（槊血纵横）；
- 装备阶段三句文案与顺序（被动 → 装备属性 → 获得特技 → 发动特技 →
  缘分 → 阵法）；
- 破坏（equipment_disable）封印装备属性、解除后恢复（库内没有战法施加
  破坏，用内联探针战法注入）。

逐条效果断言只锁定「真实数据链路上效果出现」；数值细节（每条特技的
逐项数值）由 batch6–11 单元测试锁定，这里不重复。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import scaling  # noqa: E402
from battle_arena.builder import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.web_data import DATA_DIR, build_battle_config, build_catalog  # noqa: E402
from battle_arena.skill_trigger_system import SkillTriggerSystem  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

_COPY_IGNORE = shutil.ignore_patterns("立绘", "music", "__pycache__")

_STATE_EVENTS = ("STATE_APPLIED", "STATE_REMOVED", "STATE_EXPIRED")
_OBSERVED_EVENTS = (*_STATE_EVENTS, "DAMAGE_DEALT", "TROOPS_RECOVERED")


def _item(name, *, attributes=None, skills=None, kind="weapon"):
    return {
        "name": name,
        "type": kind,
        "quality": "legendary",
        "attributes": dict(attributes or {}),
        "skills": list(skills or []),
    }


def _make_catalog(temp_dir: str, holdings: dict[str, list[dict]]):
    """临时数据目录：整库拷贝（跳过立绘 / 音乐）+ 注入穿戴状态。"""

    data_dir = Path(temp_dir) / "data"
    shutil.copytree(DATA_DIR, data_dir, ignore=_COPY_IGNORE)
    state = {"schema_version": 1, "seq": 0, "items": {}}
    seq = 0
    for uid, items in holdings.items():
        for spec in items:
            seq += 1
            item_id = f"e9{seq:04d}"
            state["items"][item_id] = {
                "id": item_id,
                "name": spec["name"],
                "type": spec.get("type", "weapon"),
                "quality": spec.get("quality", "legendary"),
                "attributes": spec.get("attributes", {}),
                "skills": spec.get("skills", []),
                "forge_count": 1,
                "holder": uid,
                "created_at": "2026-12-26T00:00:00",
            }
    state["seq"] = seq
    (data_dir / "equipment_data.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return build_catalog(data_dir)


class _BattleResult:
    """events: [(round_no, 事件名, payload)]；subscribers 在 run 前挂好。"""

    def __init__(self, battle, events, report):
        self.battle = battle
        self.events = events
        self.report = report


def _run_real_battle(
    holdings,
    *,
    team_a,
    team_b,
    seed=1,
    max_rounds=8,
    extra_library=None,
    enemy_extra_skill=None,
    types_a=None,
    on_built=None,
):
    """真实目录 + 穿戴状态跑一场，返回 _BattleResult。

    ``on_built(battle)`` 在 build 之后、run 之前调用（挂额外订阅用）。
    """

    with tempfile.TemporaryDirectory() as temp_dir:
        catalog = _make_catalog(temp_dir, holdings)
        request = {
            "max_rounds": max_rounds,
            "seed": seed,
            "teams": [
                {
                    "generals": [
                        {
                            "uid": uid, "troops": 10000, "level": 50,
                            **(
                                {"troop_type": types_a[uid]}
                                if types_a and uid in types_a else {}
                            ),
                        }
                        for uid in team_a
                    ]
                },
                {
                    "generals": [
                        {"uid": uid, "troops": 10000, "level": 50}
                        for uid in team_b
                    ]
                },
            ],
        }
        config, _ = build_battle_config(request, catalog=catalog)
        if extra_library:
            config["skill_library"].update(extra_library)
        if enemy_extra_skill:
            config["teams"][1]["generals"][0]["carried_skills"] = [
                enemy_extra_skill
            ]
        battle = build_battle(parse_config(config), seed=seed)
        events: list[tuple[int, str, dict]] = []

        def snap(event) -> None:
            name = event.event_type.name
            if name in _OBSERVED_EVENTS:
                events.append(
                    (event.round_no, name, dict(event.payload or {}))
                )

        for name in _OBSERVED_EVENTS:
            battle.context.event_bus.subscribe(getattr(EventType, name), snap)
        if on_built is not None:
            on_built(battle)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        return _BattleResult(battle, events, report)


def _state_rate(payload) -> float:
    """runtime_params 的幅度：数值 rate 或 ExactRatio（num/den）。"""

    params = payload.get("runtime_params") or {}
    if "rate" in params:
        return float(params["rate"])
    ratio = params.get("ratio") or {}
    return float(ratio["numerator"]) / float(ratio["denominator"])


def _applied(results, state_id, *, source=None):
    return [
        (round_no, payload)
        for round_no, name, payload in results.events
        if name == "STATE_APPLIED"
        and payload.get("state_id") == state_id
        and (source is None or payload.get("source_skill_id") == source)
    ]


def _find_seed(found, *, limit=45, **kwargs):
    """种子扫描：found(results) 为真即返回该种子（找不到返回 None）。"""

    for seed in range(1, limit + 1):
        if found(_run_real_battle(seed=seed, **kwargs)):
            return seed
    return None


class _ChanceSpy:
    """记录 SkillTriggerSystem._chance 的判定值（按持有者与战法）。"""

    def __init__(self):
        self.records: list[tuple[str, str, float]] = []

    def __enter__(self):
        original = SkillTriggerSystem._chance

        def spy(system, binding, owner, event_actor=None):
            value = original(system, binding, owner, event_actor=event_actor)
            self.records.append(
                (
                    getattr(owner, "unit_id", None),
                    binding.skill_id,
                    round(float(value), 9),
                )
            )
            return value

        patcher = patch.object(SkillTriggerSystem, "_chance", spy)
        patcher.start()
        self._stop = patcher.stop
        return self

    def __exit__(self, *exc):
        self._stop()
        return False

    def values_for(self, unit_id, skill_id):
        return [
            value
            for owner, skill, value in self.records
            if owner == unit_id and skill == skill_id
        ]


# ---------------------------------------------------------------------------
# 逐持有者集成
# ---------------------------------------------------------------------------


class XiaHouYuanTests(unittest.TestCase):
    """夏侯渊：将行其疾（突击追击 + 命中主将计穷）+ 奇袭（对计穷敌追加伤害）。"""

    HOLDINGS = {"xia_hou_yuan": [_item("雕弓长箭", skills=["eq_qi_xi"])]}
    TEAM_A = ["xia_hou_yuan"]
    TEAM_B = ["guan_yu", "zhang_fei"]

    def test_silence_from_jiang_xing_qi_ji_and_qi_xi_extra_damage(self) -> None:
        def _found(results: _BattleResult) -> bool:
            silenced = _applied(results, "silence", source="jiang_xing_qi_ji")
            extra = [
                payload
                for _round, name, payload in results.events
                if name == "DAMAGE_DEALT"
                and payload.get("source_skill_id") == "eq_qi_xi"
                and int(payload.get("damage", 0) or 0) > 0
            ]
            return bool(silenced) and bool(extra)

        seed = _find_seed(
            _found, holdings=self.HOLDINGS,
            team_a=self.TEAM_A, team_b=self.TEAM_B,
        )
        self.assertIsNotNone(
            seed, "40 种子内应出现将行其疾命中主将计穷 + 奇袭追加伤害的局"
        )


class DiaoChanTests(unittest.TestCase):
    """貂蝉：闭月三分支 + 佳人（每回合 25% 回复，不取属性）。"""

    HOLDINGS = {"diao_chan": [_item("锦貂裘", skills=["eq_jia_ren"])]}
    TEAM_A = ["diao_chan", "liu_bei"]
    TEAM_B = ["lv_bu", "zhang_fei"]

    def test_jia_ren_heals_and_bi_yue_lands_a_branch(self) -> None:
        def _found(results: _BattleResult) -> bool:
            heals = [
                payload
                for _round, name, payload in results.events
                if name == "TROOPS_RECOVERED"
                and payload.get("source_skill_id") == "eq_jia_ren"
                and int(payload.get("actual_recovery", 0) or 0) > 0
            ]
            branches = [
                payload
                for _round, name, payload in results.events
                if name == "STATE_APPLIED"
                and payload.get("source_skill_id") == "bi_yue"
                and payload.get("state_id")
                in ("confusion", "silence", "weakness")
            ]
            return bool(heals) and bool(branches)

        seed = _find_seed(
            _found, holdings=self.HOLDINGS,
            team_a=self.TEAM_A, team_b=self.TEAM_B,
        )
        self.assertIsNotNone(seed, "40 种子内应出现佳人回复 + 闭月分支状态")


class HuaTuoTests(unittest.TestCase):
    """华佗：青囊（我军群体 2 人）+ 济世（20% 判定成功 → 全体）。"""

    TEAM_A = ["hua_tuo", "liu_bei", "guan_yu"]
    TEAM_B = ["zhang_fei"]

    def _first_aid_owners(self, holdings, seed):
        results = _run_real_battle(
            holdings, team_a=self.TEAM_A, team_b=self.TEAM_B, seed=seed,
            max_rounds=1,
        )
        return {
            payload.get("owner_id")
            for _round, payload in _applied(results, "first_aid")
            if payload.get("source_skill_id") == "qing_nang"
        }

    def test_ji_shi_note_clause_and_single_application(self) -> None:
        # v5.35 实测返工：①发动行带 note 效果子句；②target_all_team 在
        # group 展开前改写——每名我军只出现一次「获得」行、无「被刷新」行
        # （数值不变：统率 +40 与急救都在）。
        holdings = {"hua_tuo": [_item("青囊书", skills=["eq_ji_shi"])]}
        report = None
        for seed in range(1, 25):
            results = _run_real_battle(
                holdings, team_a=self.TEAM_A, team_b=self.TEAM_B,
                seed=seed, max_rounds=1,
            )
            if "发动特技【济世】，本场【青囊】改为以我军全体为目标" in (
                results.report
            ):
                report = results.report
                break
        self.assertIsNotNone(
            report, "25 种子内应出现济世 20% 判定成功且带 note 子句的局"
        )
        self.assertIn(
            "华佗 发动特技【济世】，本场【青囊】改为以我军全体为目标",
            report,
        )
        refreshed = [
            line for line in report.splitlines()
            if "的状态【属性修饰】被刷新" in line
            and "青囊" in line
        ]
        self.assertEqual(
            refreshed, [], f"济世生效时不应出现「被刷新」行：{refreshed}"
        )
        gained = [
            line for line in report.splitlines()
            if "获得状态【属性修饰】" in line and "青囊" in line
        ]
        owners = [line.split(" ")[0] for line in gained]
        self.assertEqual(
            len(gained), 3,
            f"青囊统率段应每名我军恰好一行「获得」：{gained}",
        )
        self.assertEqual(
            len(set(owners)), len(gained),
            f"每人只一行（无重复目标）：{owners}",
        )

    def test_ji_shi_extends_qing_nang_to_whole_team(self) -> None:
        holdings = {"hua_tuo": [_item("青囊书", skills=["eq_ji_shi"])]}

        def _found(results: _BattleResult) -> bool:
            owners = {
                payload.get("owner_id")
                for _round, payload in _applied(
                    results, "first_aid", source="qing_nang"
                )
            }
            return len(owners) == 3

        seed = _find_seed(
            _found, holdings=holdings,
            team_a=self.TEAM_A, team_b=self.TEAM_B, max_rounds=1,
        )
        self.assertIsNotNone(
            seed, "45 种子内应出现济世 20% 判定成功（青囊覆盖 3 人）的种子"
        )
        # 对照：同一数据、同一种子、无济世 → 青囊只覆盖 2 人。
        owners = self._first_aid_owners({}, seed)
        self.assertEqual(
            len(owners), 2, "无济世时青囊应只覆盖我军群体（2 人）"
        )


class HuangYueYingTests(unittest.TestCase):
    """黄月英：工神第 4 回合全体降伤 + 机巧改为随机 1 名我军。"""

    TEAM_A = ["huang_yue_ying", "liu_bei", "guan_yu"]
    TEAM_B = ["zhang_fei"]

    def _round4_outgoing_down_owners(self, holdings, seed):
        results = _run_real_battle(
            holdings, team_a=self.TEAM_A, team_b=self.TEAM_B, seed=seed,
            max_rounds=6,
        )
        return {
            payload.get("owner_id")
            for round_no, payload in _applied(results, "arena_outgoing_down")
            if payload.get("source_skill_id") == "gong_shen" and round_no == 4
        }

    def test_ji_qiao_limits_round4_debuff_to_one_ally(self) -> None:
        holdings = {"huang_yue_ying": [_item("机关兽", skills=["eq_ji_qiao"])]}
        owners = self._round4_outgoing_down_owners(holdings, seed=3)
        self.assertEqual(
            len(owners), 1,
            f"机巧生效时第 4 回合降伤应只落 1 名我军：{owners}",
        )
        owners_plain = self._round4_outgoing_down_owners({}, seed=3)
        self.assertEqual(
            len(owners_plain), 3,
            f"无机巧时第 4 回合降伤应落全体（3 人）：{owners_plain}",
        )

    def test_ji_qiao_activation_line_has_note_clause(self) -> None:
        # v5.35 实测返工：发动行带 note 效果子句。
        results = _run_real_battle(
            {"huang_yue_ying": [_item("机关兽", skills=["eq_ji_qiao"])]},
            team_a=["huang_yue_ying"], team_b=["zhang_fei"], seed=1,
        )
        self.assertIn(
            "黄月英 发动特技【机巧】，本场【工神】的降伤改为只作用于 1 名我军",
            results.report,
        )


class YuanShuTests(unittest.TestCase):
    """袁术：符命自立 + 望族（首回合获得玉玺概率 50% → 65%）。"""

    TEAM_A = ["yuan_shu"]
    TEAM_B = ["zhang_fei"]

    def test_wang_zu_overrides_first_round_chance_to_65(self) -> None:
        holdings = {"yuan_shu": [_item("袁氏家谱", skills=["eq_wang_zu"])]}
        with _ChanceSpy() as spy:
            results = _run_real_battle(
                holdings, team_a=self.TEAM_A, team_b=self.TEAM_B, seed=1
            )
        values = spy.values_for("A1", "fu_ming_zi_li")
        self.assertTrue(values, "符命自立触发器应参与判定")
        self.assertIn(
            0.65, values, f"望族应把首回合概率覆盖为 65%：{sorted(set(values))}"
        )
        # 对照：无望族 → 原 50%。
        with _ChanceSpy() as spy_plain:
            _run_real_battle(
                {}, team_a=self.TEAM_A, team_b=self.TEAM_B, seed=1
            )
        values_plain = spy_plain.values_for("A1", "fu_ming_zi_li")
        self.assertTrue(values_plain)
        self.assertNotIn(0.65, values_plain)

    def test_yu_xi_gained_in_round_one_under_wang_zu(self) -> None:
        holdings = {"yuan_shu": [_item("袁氏家谱", skills=["eq_wang_zu"])]}

        def _found(results: _BattleResult) -> bool:
            rows = [
                round_no
                for round_no, payload in _applied(results, "yu_xi")
                if payload.get("source_skill_id") == "fu_ming_zi_li"
            ]
            return rows == [1]

        seed = _find_seed(
            _found, holdings=holdings,
            team_a=self.TEAM_A, team_b=self.TEAM_B,
        )
        self.assertIsNotNone(
            seed, "45 种子内应出现望族首回合 65% 直接获得玉玺的局"
        )

    def test_wang_zu_activation_line_has_note_clause(self) -> None:
        # v5.35 实测返工：register_state_modifier 的 note 作为发动行效果
        # 子句（望族效果走 trigger_chance_overrides、动作只承载子句）。
        results = _run_real_battle(
            {"yuan_shu": [_item("袁氏家谱", skills=["eq_wang_zu"])]},
            team_a=self.TEAM_A, team_b=self.TEAM_B, seed=1,
        )
        self.assertIn(
            "袁术 发动特技【望族】，首回合获得【玉玺】的概率提升至 65%",
            results.report,
        )


class YuJiTests(unittest.TestCase):
    """于吉：行雨——兴云布雨的水攻持续回合 +1 / +2（基础 5）。"""

    def test_flood_duration_extended(self) -> None:
        results = _run_real_battle(
            {"yu_ji": [_item("太平清领道", skills=["eq_xing_yu"])]},
            team_a=["yu_ji"],
            team_b=["guan_yu", "zhang_fei"],
            seed=1,
            max_rounds=1,
        )
        # 兴云布雨的洪水以 prepared 状态战前施加（第 2 回合初转化为 flood）。
        floods = _applied(results, "flood_prepared", source="xing_yun_bu_yu")
        self.assertTrue(floods, "兴云布雨应在战前给敌军施加洪水（预备）")
        durations = {
            float(payload["runtime_params"]["payload_duration_rounds"])
            for _round, payload in floods
        }
        self.assertTrue(
            durations <= {6.0, 7.0},
            f"行雨应把水攻持续回合加到 6 或 7（基础 5）：{durations}",
        )
        # v5.35 实测返工：发动行带 note 效果子句。
        self.assertIn(
            "于吉 发动特技【行雨】，本场【兴云布雨】施加的【水攻】持续回合增加 1-2 回合",
            results.report,
        )


class ZuoCiTests(unittest.TestCase):
    """左慈：奇门——金丹秘术给仙人（华佗 / 于吉）的规避 +10 个百分点。"""

    TEAM_A = ["zuo_ci", "hua_tuo", "yu_ji"]
    TEAM_B = ["zhang_fei"]

    def _evasion_chances(self, holdings, seed=1):
        results = _run_real_battle(
            holdings, team_a=self.TEAM_A, team_b=self.TEAM_B,
            seed=seed, max_rounds=1,
        )
        chances: dict[str, float] = {}
        for _round, payload in _applied(
            results, "evasion", source="jin_dan_mi_shu"
        ):
            chances[payload.get("owner_id")] = float(
                payload["runtime_params"]["probability"]
            )
        self._last_report = results.report
        return chances

    def test_immortal_allies_get_extra_ten_points(self) -> None:
        chances = self._evasion_chances(
            {"zuo_ci": [_item("遁甲天书", skills=["eq_qi_men"])]}
        )
        self.assertEqual(
            set(chances), {"A1", "A2", "A3"}, f"金丹秘术应给全队规避：{chances}"
        )
        for unit_id in ("A1", "A2", "A3"):
            self.assertAlmostEqual(
                chances[unit_id], 0.45, places=9,
                msg=f"仙人 {unit_id} 规避 = 0.35 + 10 个百分点",
            )
        # v5.35 实测返工：发动行带 note 效果子句（作用于自己省略名字——
        # 奇门子句以效果描述开头，不带「我方」字样的人格名）。
        self.assertIn(
            "左慈 发动特技【奇门】，金丹秘术为我方仙人施加的规避率提高 10 个百分点",
            self._last_report,
        )

    def test_without_qi_men_base_thirty_five(self) -> None:
        chances = self._evasion_chances({})
        self.assertEqual(set(chances), {"A1", "A2", "A3"})
        for unit_id, chance in chances.items():
            self.assertAlmostEqual(chance, 0.35, places=9)


class SpYuanShaoTests(unittest.TestCase):
    """SP袁绍：号令——箭楼发射时机由自身行动时改为回合开始时。"""

    TEAM_A = ["sp_yuan_shao"]
    TEAM_B = ["zhang_fei"]

    def _timeline(self, holdings, seed):
        results = _run_real_battle(
            holdings, team_a=self.TEAM_A, team_b=self.TEAM_B,
            seed=seed, max_rounds=3,
        )
        return results

    def test_arrow_tower_fires_at_round_start(self) -> None:
        holdings = {"sp_yuan_shao": [_item("思召刀", skills=["eq_hao_ling"])]}
        with tempfile.TemporaryDirectory() as temp_dir:
            catalog = _make_catalog(temp_dir, holdings)
            request = {
                "max_rounds": 3,
                "seed": 1,
                "teams": [
                    {"generals": [{"uid": "sp_yuan_shao", "troops": 10000,
                                   "level": 50}]},
                    {"generals": [{"uid": "zhang_fei", "troops": 10000,
                                   "level": 50}]},
                ],
            }
            config, _ = build_battle_config(request, catalog=catalog)
            battle = build_battle(parse_config(config), seed=1)
            timeline: list[tuple[str, int]] = []

            battle.context.event_bus.subscribe(
                EventType.ROUND_STARTED,
                lambda e: timeline.append(("ROUND_START", e.round_no)),
            )
            battle.context.event_bus.subscribe(
                EventType.UNIT_ACTION_STARTED,
                lambda e: timeline.append(("ACTION", e.round_no)),
            )

            def on_applied(event) -> None:
                payload = event.payload or {}
                if (
                    payload.get("source_skill_id") == "gao_lu_lian_ying"
                    and event.round_no >= 1
                    and payload.get("state_id") in ("arena_incoming_up",
                                                    "disarm")
                ):
                    timeline.append(("FIRE", event.round_no))

            battle.context.event_bus.subscribe(
                EventType.STATE_APPLIED, on_applied
            )
            battle.run()
            fires = [item for item in timeline if item[0] == "FIRE"]
            self.assertTrue(fires, "箭楼应每回合发射")
            for kind, round_no in fires:
                before = timeline[: timeline.index((kind, round_no))]
                self.assertTrue(
                    any(
                        item == ("ROUND_START", round_no)
                        for item in before
                    ),
                    f"第 {round_no} 回合发射应在回合开始之后",
                )
                self.assertFalse(
                    any(
                        item == ("ACTION", round_no) for item in before
                    ),
                    f"第 {round_no} 回合发射应在任何单位行动之前（号令）",
                )

    def test_without_hao_ling_fires_on_own_action(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            catalog = _make_catalog(temp_dir, {})
            request = {
                "max_rounds": 3,
                "seed": 1,
                "teams": [
                    {"generals": [{"uid": "sp_yuan_shao", "troops": 10000,
                                   "level": 50}]},
                    {"generals": [{"uid": "zhang_fei", "troops": 10000,
                                   "level": 50}]},
                ],
            }
            config, _ = build_battle_config(request, catalog=catalog)
            battle = build_battle(parse_config(config), seed=1)
            timeline: list[tuple[str, int]] = []
            battle.context.event_bus.subscribe(
                EventType.ROUND_STARTED,
                lambda e: timeline.append(("ROUND_START", e.round_no)),
            )
            battle.context.event_bus.subscribe(
                EventType.UNIT_ACTION_STARTED,
                lambda e: timeline.append(("ACTION", e.round_no)),
            )

            def on_applied(event) -> None:
                payload = event.payload or {}
                if (
                    payload.get("source_skill_id") == "gao_lu_lian_ying"
                    and event.round_no >= 1
                    and payload.get("state_id") in ("arena_incoming_up",
                                                    "disarm")
                ):
                    timeline.append(("FIRE", event.round_no))

            battle.context.event_bus.subscribe(
                EventType.STATE_APPLIED, on_applied
            )
            battle.run()
            for kind, round_no in [
                item for item in timeline if item[0] == "FIRE"
            ]:
                before = timeline[: timeline.index((kind, round_no))]
                self.assertTrue(
                    any(item == ("ACTION", round_no) for item in before),
                    "无号令时箭楼在自身行动时发射",
                )


class SunQuanTests(unittest.TestCase):
    """孙权：千钧——自带战法（坐断东南）触发概率 0.75 → 0.80。"""

    TEAM_A = ["sun_quan"]
    TEAM_B = ["zhang_fei"]

    def test_qian_jun_adds_five_points_to_inherent_triggers(self) -> None:
        holdings = {"sun_quan": [_item("快航", skills=["eq_qian_jun"])]}
        with _ChanceSpy() as spy:
            _run_real_battle(
                holdings, team_a=self.TEAM_A, team_b=self.TEAM_B, seed=1
            )
        values = spy.values_for("A1", "zuo_duan_dong_nan")
        self.assertTrue(values, "坐断东南触发器应参与判定")
        for value in values:
            self.assertAlmostEqual(
                value, 0.8, places=9, msg="0.75 + 5 个百分点"
            )
        with _ChanceSpy() as spy_plain:
            _run_real_battle(
                {}, team_a=self.TEAM_A, team_b=self.TEAM_B, seed=1
            )
        for value in spy_plain.values_for("A1", "zuo_duan_dong_nan"):
            self.assertAlmostEqual(value, 0.75, places=9)


class ZhuGeLiangTests(unittest.TestCase):
    """诸葛亮：天机——自带战法（神机妙算）触发几率 0.35 → 0.39。"""

    TEAM_A = ["zhuge_liang"]
    TEAM_B = ["lv_bu"]  # 吕布自带主动战法，喂 ACTIVE_SKILL_BEFORE 触发

    def test_tian_ji_adds_four_points(self) -> None:
        holdings = {"zhuge_liang": [_item("四轮车", skills=["eq_tian_ji"])]}

        def _collect(holdings):
            with _ChanceSpy() as spy:
                _run_real_battle(
                    holdings, team_a=self.TEAM_A, team_b=self.TEAM_B, seed=3
                )
            return spy.values_for("A1", "shen_ji_miao_suan")

        values = _collect(holdings)
        self.assertTrue(values, "神机妙算触发器应参与判定（敌方需施放主动）")
        for value in values:
            self.assertAlmostEqual(value, 0.39, places=9, msg="0.35 + 4pp")
        for value in _collect({}):
            self.assertAlmostEqual(value, 0.35, places=9)


class SiMaYiTests(unittest.TestCase):
    """司马懿：长虑——攻心（strategy_lifesteal）比例相对 ×1.30（0.07 → 0.091）。"""

    TEAM_A = ["si_ma_yi"]
    TEAM_B = ["zhang_fei"]

    def test_chang_lu_multiplies_lifesteal_ratio(self) -> None:
        holdings = {"si_ma_yi": [_item("巾帼女衣", skills=["eq_chang_lu"])]}

        def _lifesteal_ratios(holdings):
            found = []
            for seed in range(1, 16):
                results = _run_real_battle(
                    holdings, team_a=self.TEAM_A, team_b=self.TEAM_B,
                    seed=seed, max_rounds=4,
                )
                for _round, payload in _applied(
                    results, "strategy_lifesteal", source="ying_shi_lang_gu"
                ):
                    ratio = payload["runtime_params"]["ratio"]
                    found.append(
                        float(ratio["numerator"]) / float(ratio["denominator"])
                    )
                if found:
                    return found
            return found

        boosted = _lifesteal_ratios(holdings)
        self.assertTrue(boosted, "鹰视狼顾应在 15 种子内施加攻心")
        for value in boosted:
            self.assertAlmostEqual(
                value, 0.091, places=9, msg="攻心比例 = 0.07 × 1.30"
            )
        plain = _lifesteal_ratios({})
        self.assertTrue(plain)
        for value in plain:
            self.assertAlmostEqual(value, 0.07, places=9)


class ZhangJiaoTests(unittest.TestCase):
    """张角：道纲——黄巾军 / 仙人（含张角自己）统率 + 自身智力 × 6%。"""

    def test_zhang_jiao_himself_gains_defense(self) -> None:
        captured: dict[str, float] = {}

        def on_built(battle) -> None:
            holder = battle.context.units["A1"]
            # 道纲在装备阶段（战前）施加；张角无智力修饰，build 后的
            # 面板值即装备阶段读取的实时智力（batch10 同口径）。
            intelligence = scaling.unit_attribute_value(
                battle.context, holder, "INTELLIGENCE"
            )
            before = scaling.unit_attribute_value(
                battle.context, holder, "DEFENSE"
            )

            def on_action(event) -> None:
                if event.round_no >= 1 and event.actor_id == "A1":
                    captured.setdefault(
                        "defense",
                        scaling.unit_attribute_value(
                            battle.context, holder, "DEFENSE"
                        ),
                    )
                    captured.setdefault("intelligence", intelligence)
                    captured.setdefault("before", before)

            battle.context.event_bus.subscribe(
                EventType.UNIT_ACTION_STARTED, on_action
            )

        results = _run_real_battle(
            {"zhang_jiao": [_item("太平要术", skills=["eq_dao_gang"])]},
            team_a=["zhang_jiao"],
            team_b=["zhang_fei"],
            seed=1,
            max_rounds=1,
            on_built=on_built,
        )
        self.assertTrue(captured, "应采样到张角行动开始时的实时统率")
        self.assertAlmostEqual(
            captured["defense"] - captured["before"],
            captured["intelligence"] * 0.06, places=6,
            msg="张角（黄巾军）统率应 + 自身智力 × 6%",
        )
        self.assertIn("【道纲】", results.report)


class GuanXingTests(unittest.TestCase):
    """关兴：龙骧——标记首次对我军主将造成伤害的目标。"""

    def test_mark_applied_to_first_attacker(self) -> None:
        results = _run_real_battle(
            {"guan_xing": [_item("青龙偃月刀", skills=["eq_long_xiang"])]},
            team_a=["guan_xing"],
            team_b=["lv_bu", "zhang_fei"],
            seed=1,
            max_rounds=3,
        )
        marks = _applied(results, "eq_long_xiang_mark", source="eq_long_xiang")
        self.assertTrue(marks, "龙骧应标记首次伤害我军主将的敌军")
        owners = {payload.get("owner_id") for _round, payload in marks}
        self.assertTrue(
            owners <= {"B1", "B2"}, f"标记应落在敌军：{owners}"
        )


class CaoCaoTests(unittest.TestCase):
    """曹操：奸雄——首回合我军群体（2-3 人）行动前洞察、行动后消失。"""

    TEAM_A = ["cao_cao", "guan_yu"]
    TEAM_B = ["zhang_fei"]

    def test_insight_on_two_or_three_allies_then_expires(self) -> None:
        holdings = {"cao_cao": [_item("倚天剑", skills=["eq_jian_xiong"])]}

        def _found(results: _BattleResult) -> bool:
            owners = {
                payload.get("owner_id")
                for _round, payload in _applied(
                    results, "insight", source="eq_jian_xiong"
                )
            }
            return 2 <= len(owners) <= 3

        seed = _find_seed(
            _found, holdings=holdings,
            team_a=self.TEAM_A, team_b=self.TEAM_B,
        )
        self.assertIsNotNone(seed, "40 种子内应出现奸雄洞察 2-3 人的局")
        results = _run_real_battle(
            holdings, team_a=self.TEAM_A, team_b=self.TEAM_B, seed=seed
        )
        expired = [
            payload
            for round_no, name, payload in results.events
            if name in ("STATE_REMOVED", "STATE_EXPIRED")
            and payload.get("state_id") == "insight"
        ]
        self.assertTrue(
            expired, "洞察应在持有者行动结束（expires_action_end）后消失"
        )


class LvMengTests(unittest.TestCase):
    """吕蒙：乔装——自带控制触发器概率 0.50 → 0.56 + 第 2 回合遇袭 1-2 人。

    白衣渡江的两个控制触发器（缴械 / 计穷，各 50%，状态动作满概率——
    控制概率由触发器承载）吃乔装登记的 `apply_chance_add`：触发器层
    +6 个百分点（`skill_trigger_system._chance` 消费，floor/cap 之前；
    与千钧 / 天机的全触发器加成叠加相加、同一控制效果不双加——控制
    动作自带掷点时由动作层加成）。掷点探针写法同孙权 / 诸葛亮条。
    """

    HOLDINGS = {"lv_meng": [_item("行商白衣", skills=["eq_qiao_zhuang"])]}
    TEAM_A = ["lv_meng"]
    TEAM_B = ["guan_yu", "zhang_fei"]

    def test_control_trigger_chance_50_to_56(self) -> None:
        from battle_arena.skill_trigger_system import SkillTriggerSystem

        class _ChanceSpy:
            def __init__(self):
                self.records = []

            def __enter__(self):
                original = SkillTriggerSystem._chance

                def spy(system, binding, owner, event_actor=None):
                    value = original(
                        system, binding, owner, event_actor=event_actor
                    )
                    self.records.append(
                        (
                            getattr(owner, "unit_id", None),
                            binding.skill_id,
                            round(float(value), 9),
                        )
                    )
                    return value

                patcher = patch.object(SkillTriggerSystem, "_chance", spy)
                patcher.start()
                self._stop = patcher.stop
                return self

            def __exit__(self, *exc):
                self._stop()
                return False

            def values_for(self, unit_id, skill_id):
                return [
                    value
                    for owner, skill, value in self.records
                    if owner == unit_id and skill == skill_id
                ]

        def _collect(holdings):
            with tempfile.TemporaryDirectory() as temp_dir:
                catalog = _make_catalog(temp_dir, holdings)
                request = {
                    "max_rounds": 3,
                    "seed": 1,
                    "teams": [
                        {"generals": [{"uid": "lv_meng", "troops": 10000,
                                       "level": 50}]},
                        {"generals": [{"uid": "zhang_fei", "troops": 10000,
                                       "level": 50}]},
                    ],
                }
                config, _ = build_battle_config(request, catalog=catalog)
                battle = build_battle(parse_config(config), seed=1)
                with _ChanceSpy() as spy:
                    battle.run()
                return spy.values_for("A1", "bai_yi_du_jiang")

        boosted = _collect(self.HOLDINGS)
        self.assertTrue(boosted, "白衣渡江控制触发器应参与判定")
        for value in boosted:
            self.assertAlmostEqual(
                value, 0.56, places=9,
                msg="乔装应让白衣渡江控制触发器 0.50 → 0.56",
            )
        for value in _collect({}):
            self.assertAlmostEqual(
                value, 0.50, places=9, msg="无乔装时控制触发器为 0.50"
            )

    def test_qiao_zhuang_activation_line_has_note_clause(self) -> None:
        # v5.35 实测返工：修饰段的 note 作为发动行效果子句（遇袭段照旧
        # 在第 2 回合有自己的发动行）。
        results = _run_real_battle(
            self.HOLDINGS, team_a=self.TEAM_A, team_b=self.TEAM_B,
            seed=1, max_rounds=3,
        )
        self.assertIn(
            "吕蒙 发动特技【乔装】，自带战法造成控制的概率提高 6 个百分点",
            results.report,
        )

    def test_round2_ambush_on_one_or_two_enemies(self) -> None:
        disarm_seen = False
        for seed in range(1, 11):
            results = _run_real_battle(
                self.HOLDINGS,
                team_a=self.TEAM_A, team_b=self.TEAM_B,
                seed=seed, max_rounds=3,
            )
            ambush = [
                (round_no, payload)
                for round_no, payload in _applied(
                    results, "ambush", source="eq_qiao_zhuang"
                )
                if round_no == 2
            ]
            self.assertTrue(ambush, f"seed={seed}：第 2 回合应使敌军遇袭")
            owners = {payload.get("owner_id") for _round, payload in ambush}
            self.assertTrue(
                owners <= {"B1", "B2"}, f"遇袭只落敌军：{owners}"
            )
            self.assertLessEqual(len(owners), 2, "敌军群体（1-2 人）")
            disarm_seen = disarm_seen or bool(
                _applied(results, "disarm", source="bai_yi_du_jiang")
            )
        # 白衣渡江的缴械在真实链路上照常施加（控制来源不被乔装破坏）。
        self.assertTrue(disarm_seen, "10 种子内白衣渡江应至少一次施加缴械")


class MaDaiTests(unittest.TestCase):
    """马岱：锋啸——我军全体受到持续性状态伤害降低 3%。"""

    def test_continuous_reduction_state_on_whole_team(self) -> None:
        results = _run_real_battle(
            {"ma_dai": [_item("斩马刀", skills=["eq_feng_xiao"])]},
            team_a=["ma_dai", "guan_yu"],
            team_b=["zhang_fei"],
            seed=1,
            max_rounds=1,
        )
        rows = _applied(
            results, "arena_incoming_down", source="eq_feng_xiao"
        )
        owners = {payload.get("owner_id") for _round, payload in rows}
        self.assertEqual(
            owners, {"A1", "A2"}, f"锋啸应覆盖我军全体：{owners}"
        )
        for _round, payload in rows:
            self.assertAlmostEqual(
                float(payload["runtime_params"]["rate"]), 0.03, places=9
            )
            self.assertEqual(
                payload["runtime_params"]["requirement"], "continuous"
            )


class MaChaoTests(unittest.TestCase):
    """马超：槊血纵横——战前 +34 武力与 54% 群攻。"""

    def test_pre_battle_attack_and_cleave(self) -> None:
        captured: dict[str, float] = {}

        def on_built(battle) -> None:
            holder = battle.context.units["A1"]
            before = scaling.unit_attribute_value(
                battle.context, holder, "ATTACK"
            )

            def on_action(event) -> None:
                if event.round_no >= 1 and event.actor_id == "A1":
                    captured.setdefault(
                        "attack",
                        scaling.unit_attribute_value(
                            battle.context, holder, "ATTACK"
                        ),
                    )
                    captured.setdefault("before", before)

            battle.context.event_bus.subscribe(
                EventType.UNIT_ACTION_STARTED, on_action
            )

        results = _run_real_battle(
            {}, team_a=["ma_chao"], team_b=["zhang_fei"],
            seed=1, max_rounds=1, on_built=on_built,
        )
        cleaves = _applied(results, "cleave", source="shuo_xue_zong_heng")
        self.assertTrue(cleaves, "槊血纵横应施加群攻状态")
        self.assertAlmostEqual(
            _state_rate(cleaves[0][1]), 0.54, places=9
        )
        self.assertTrue(captured)
        self.assertAlmostEqual(
            captured["attack"] - captured["before"], 34.0, places=6,
            msg="槊血纵横应给马超 +34 武力",
        )


# ---------------------------------------------------------------------------
# 装备阶段三句文案与顺序
# ---------------------------------------------------------------------------


class EquipmentPhaseReportTests(unittest.TestCase):
    """三句文案与顺序：被动 → 属性行 → 获得行 → 发动行 → 缘分 → 阵法。

    阵容：马超（被动自带，穿两件装备）+ 自建双壁二人（缘分「自建双壁」
    生效，自带测试阵法 / 测试兵种）。真实数据目录 + 真实穿戴通道。
    """

    TEAM_A = ["ma_chao", "my_shield_commander", "my_shield_deputy"]
    TEAM_B = ["zhang_fei"]

    def test_three_lines_in_order(self) -> None:
        holdings = {
            "ma_chao": [
                _item("白玉冠", attributes={"attack": 9.5}, kind="treasure"),
                _item("双特技宝剑", skills=["eq_man_li", "eq_chi_ji"]),
            ]
        }
        results = _run_real_battle(
            holdings, team_a=self.TEAM_A, team_b=self.TEAM_B,
            seed=1, max_rounds=1,
            # 自建双壁二人携带的玄甲盾 / 玄甲阵要求全队兵种一致（SHIELD）。
            types_a={"ma_chao": "SHIELD"},
        )
        report = results.report
        markers = [
            "马超 发动了【槊血纵横】",  # 被动
            "马超 因为 白玉冠 的作用，武力 +9.5",  # 装备属性
            "马超 获得 双特技宝剑 的【蛮力】",  # 获得特技
            "马超 获得 双特技宝剑 的【疾驰】",
            "马超 发动特技【蛮力】",  # 装备特技战前发动
            "马超 发动特技【疾驰】",
            "获得状态【先攻】",  # 缘分状态（自建双壁）
            "发动【测试阵法·玄甲阵】",  # 阵法（阵法句式无「了」）
        ]
        positions = []
        for marker in markers:
            self.assertIn(marker, report, f"战报缺少标记行：{marker}")
            positions.append(report.index(marker))
        self.assertEqual(
            positions, sorted(positions),
            f"战前阶段顺序错误：\n" + "\n".join(report.splitlines()[:40]),
        )


# ---------------------------------------------------------------------------
# 破坏封印装备属性
# ---------------------------------------------------------------------------


class CaiTaReportLineTests(unittest.TestCase):
    """踩踏扣兵行（真实定义）：无公式标注尾巴（v5.35 实测返工）。"""

    def test_ca_ta_line_has_no_formula_tail(self) -> None:
        results = _run_real_battle(
            {"guan_yu": [_item("斩马刀", skills=["eq_cai_ta"])]},
            team_a=["guan_yu", "zhang_fei"],
            team_b=["xia_hou_yuan"],
            seed=1, max_rounds=3,
        )
        lines = [
            line for line in results.report.splitlines()
            if "的【踩踏】使" in line and "损失" in line
        ]
        self.assertTrue(lines, "踩踏应在普攻后出扣兵行")
        for line in lines:
            self.assertNotIn("实时值", line, f"扣兵行不应带公式标注：{line}")
        self.assertGreaterEqual(
            len(lines), 1, f"至少一行踩踏扣兵行：{lines}"
        )
        # 全篇战报不出现公式标注（冲阵同通道）。
        self.assertNotIn("实时值", results.report)


class MixedClauseReportTests(unittest.TestCase):
    """整行决定名字规则（v5.35 第三轮实测返工）。

    装备发动行「X 发动特技【Y】，子句1；子句2；…」里：效果全部作用于
    发动者自己 → 子句照旧省略名字；只要有一条作用于别人 → 作用于自己的
    子句也带名字（名字写在子句开头）。cast_note 子句（register_state_
    modifier 的 note）是描述性文字：不参与判定、永不加前缀。
    """

    def test_jian_xiong_mixed_line_real_definition(self) -> None:
        # 奸雄给我军群体（2-3 人）洞察：混合行里自己的那条也带名字
        # （真实定义、真实穿戴，固定种子逐字断言）。
        results = _run_real_battle(
            {"cao_cao": [_item("倚天剑", skills=["eq_jian_xiong"])]},
            team_a=["cao_cao", "lv_meng", "hua_tuo"], team_b=["zhang_fei"],
            seed=1,
            types_a={"cao_cao": "BOW", "lv_meng": "BOW", "hua_tuo": "BOW"},
        )
        self.assertIn(
            "曹操 发动特技【奸雄】，华佗 获得状态【洞察】；"
            "曹操 获得状态【洞察】",
            results.report,
        )

    def test_feng_xiao_mixed_line_real_definition(self) -> None:
        # 锋啸我军全体减伤：2 人队 → 自己 + 队友各一条。
        results = _run_real_battle(
            {"ma_dai": [_item("斩马刀", skills=["eq_feng_xiao"])]},
            team_a=["ma_dai", "guan_yu"], team_b=["zhang_fei"],
            seed=1,
            types_a={"ma_dai": "SHIELD", "guan_yu": "SHIELD"},
        )
        self.assertIn(
            "马岱 发动特技【锋啸】，马岱 获得状态【受到伤害降低】；"
            "关羽 获得状态【受到伤害降低】",
            results.report,
        )

    def test_chang_jian_mixed_line_real_definition(self) -> None:
        # 长健己方全体急救：三人队 → 自己排第一且带名字。
        results = _run_real_battle(
            {"hua_tuo": [_item("青囊书", skills=["eq_chang_jian"])]},
            team_a=["hua_tuo", "guan_yu", "liu_bei"], team_b=["zhang_fei"],
            seed=1,
            types_a={"hua_tuo": "BOW", "guan_yu": "BOW", "liu_bei": "BOW"},
        )
        self.assertIn(
            "华佗 发动特技【长健】，华佗 获得状态【急救】；"
            "关羽 获得状态【急救】；刘备 获得状态【急救】",
            results.report,
        )

    def test_dao_gang_mixed_attribute_line_real_definition(self) -> None:
        # 第四轮实测返工回归锁定：道纲混合行（runtime_attribute_bonus）
        # 里作用于别人的属性文本同样以目标名字开头、自己也带名字
        # （此前返工把「别人」的名字前缀丢了）。固定种子逐字断言。
        results = _run_real_battle(
            {"zhang_jiao": [_item("太平要术", skills=["eq_dao_gang"])]},
            team_a=["zhang_jiao", "yu_ji", "hua_tuo"], team_b=["zhang_fei"],
            seed=1, max_rounds=1,
        )
        self.assertIn(
            "张角 发动特技【道纲】，张角 统率 +21.6（186.7 → 208.4）；"
            "于吉 统率 +21.6（58.8 → 80.4）；"
            "华佗 统率 +21.6（94.8 → 116.5）",
            results.report,
        )


class InlineClauseRuleTests(unittest.TestCase):
    """内联桩（build_battle 直连）覆盖规则的组合场景。

    桩定义经 ``equipment_skills`` 装备槽注入；发动头「甲 发动特技【文法
    桩】」由战前触发派发，子句规则同详版渲染层。
    """

    STUB_ID = "eq_stub_clause"

    def _report(self, actions):
        from battle_arena import build_battle as _build
        from battle_arena.config import parse_config as _parse

        stub = {
            "id": self.STUB_ID,
            "name": "文法桩",
            "type": "PASSIVE",
            "activation_chance": 1.0,
            "target": "SELF",
            "triggers": [
                {"event": "PRE_BATTLE_SKILL", "chance": 1.0,
                 "actions": actions}
            ],
        }
        holder = {
            "name": "甲", "position": "COMMANDER", "troops": 10000,
            "attack": 120, "defense": 200, "speed": 200,
            "intelligence": 100, "level": 50, "troop_type": "CAVALRY",
            "equipment_skills": [self.STUB_ID],
        }
        mate = {
            "name": "乙", "position": "DEPUTY_1", "troops": 10000,
            "attack": 120, "defense": 200, "speed": 200,
            "intelligence": 100, "level": 50, "troop_type": "CAVALRY",
        }
        enemy = {
            "name": "丙", "position": "COMMANDER", "troops": 10000,
            "attack": 10, "defense": 200, "speed": 10,
            "intelligence": 10, "level": 50, "troop_type": "CAVALRY",
        }
        battle = _build(_parse({
            "battle_id": "inline-clause-test",
            "max_rounds": 1,
            "skill_library": {self.STUB_ID: stub},
            "teams": [
                {"team_id": "A", "generals": [holder, mate]},
                {"team_id": "B", "generals": [enemy]},
            ],
        }), seed=1)
        battle.run()
        return render_report(battle.context, battle.scheduler.records)

    def test_self_first_and_last_clauses_named_when_mixed(self) -> None:
        # 混合行：自己排第一（洞察）与最后（抵御）都带名字，队友（抵御）
        # 在中间——一次覆盖两个位置。
        report = self._report([
            {"type": "state", "state_id": "insight", "target": "SELF",
             "removable": False},
            {"type": "state", "state_id": "guard",
             "target": "SINGLE_RANDOM_ALLY", "duration": 1,
             "removable": True},
            {"type": "state", "state_id": "barrier", "target": "SELF",
             "uses": 1},
        ])
        self.assertIn(
            "甲 发动特技【文法桩】，甲 获得状态【洞察】；"
            "乙 获得状态【援护】；甲 获得状态【抵御】（1 层）",
            report,
        )

    def test_cast_note_clause_has_no_prefix_in_mixed_line(self) -> None:
        # cast_note 子句在混合行里不加前缀（不参与判定）；队友效果照常
        # 带名字。
        report = self._report([
            {"type": "register_state_modifier",
             "note": "这是桩注解子句"},
            {"type": "state", "state_id": "guard",
             "target": "SINGLE_RANDOM_ALLY", "duration": 1,
             "removable": True},
        ])
        self.assertIn(
            "甲 发动特技【文法桩】，这是桩注解子句；"
            "乙 获得状态【援护】",
            report,
        )

    def test_self_only_clauses_stay_unnamed(self) -> None:
        # 效果全部作用于自己 → 照旧省略名字（躲闪式子句原样）。
        report = self._report([
            {"type": "state", "state_id": "barrier", "target": "SELF",
             "uses": 1},
        ])
        self.assertIn(
            "甲 发动特技【文法桩】，获得状态【抵御】（1 层）",
            report,
        )

    def test_mixed_attribute_clauses_all_named(self) -> None:
        # 第四轮实测返工回归锁定：属性文本（runtime_attribute_bonus）混合
        # 行——作用于自己与作用于队友的两条都带名字。
        report = self._report([
            {"type": "attribute", "attribute": "speed", "mode": "flat",
             "amount": 10, "target": "SELF", "duration": 1,
             "removable": False},
            {"type": "attribute", "attribute": "speed", "mode": "flat",
             "amount": 10, "target": "SINGLE_RANDOM_ALLY", "duration": 1,
             "removable": False},
        ])
        self.assertIn(
            "甲 发动特技【文法桩】，甲 速度 +10（200.0 → 210.0）；"
            "乙 速度 +10（200.0 → 210.0）",
            report,
        )

    def test_self_only_attribute_clause_stays_unnamed(self) -> None:
        # 属性文本只作用于自己 → 仍省略名字（蛮力 / 疾驰式）。
        report = self._report([
            {"type": "attribute", "attribute": "speed", "mode": "flat",
             "amount": 10, "target": "SELF", "duration": 1,
             "removable": False},
        ])
        self.assertIn(
            "甲 发动特技【文法桩】，速度 +10（200.0 → 210.0）",
            report,
        )


class MixedRecoveryClauseTests(unittest.TestCase):
    """混合行里的恢复子句带名字（v5.35 第三轮实测返工）。

    敌方先手 AOE 全体掉兵，甲受击触发的桩把全队一次恢复——同一发动头下
    自己与队友的恢复子句并存，自己的子句带名字。
    """

    def test_mixed_recovery_clauses_named(self) -> None:
        from battle_arena import build_battle as _build
        from battle_arena.config import parse_config as _parse

        stub = {
            "id": "eq_stub_recovery",
            "name": "混疗桩",
            "type": "PASSIVE",
            "activation_chance": 1.0,
            "target": "SELF",
            "triggers": [
                {"event": "ACTION_START_SKILLS", "chance": 1.0,
                 "actions": [
                     {"type": "recovery", "target": "FIXED_ALL_TEAM",
                      "source_troops": "CASTER", "heal_coefficient": 0.3},
                 ]}
            ],
        }
        aoe = {
            "id": "bl_probe_aoe",
            "name": "探针扇",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "FIXED_ALL_ENEMIES",
            "damage": {"type": "WEAPON", "coefficient": 0.6},
        }
        a = {
            "name": "甲", "position": "COMMANDER", "troops": 10000,
            "attack": 10, "defense": 200, "speed": 50,
            "intelligence": 100, "level": 50, "troop_type": "CAVALRY",
            "equipment_skills": ["eq_stub_recovery"],
        }
        b = {
            "name": "乙", "position": "DEPUTY_1", "troops": 10000,
            "attack": 10, "defense": 200, "speed": 50,
            "intelligence": 100, "level": 50, "troop_type": "CAVALRY",
        }
        enemy = {
            "name": "丙", "position": "COMMANDER", "troops": 10000,
            "attack": 300, "defense": 200, "speed": 200,
            "intelligence": 10, "level": 50, "troop_type": "CAVALRY",
            "inherent_skill": "bl_probe_aoe",
        }
        battle = _build(_parse({
            "battle_id": "mixed-recovery-test",
            "max_rounds": 1,
            "skill_library": {
                "eq_stub_recovery": stub, "bl_probe_aoe": aoe,
            },
            "teams": [
                {"team_id": "A", "generals": [a, b]},
                {"team_id": "B", "generals": [enemy]},
            ],
        }), seed=1)
        battle.run()
        report = render_report(battle.context, battle.scheduler.records)
        line = next(
            (text for text in report.splitlines()
             if "发动特技【混疗桩】" in text),
            None,
        )
        self.assertIsNotNone(line, "混疗桩应有发动行")
        self.assertRegex(
            line, r"^甲 发动特技【混疗桩】，甲 恢复 \d+ 兵力；"
        )
        self.assertIn("；为 乙 恢复 ", line)


class EquipmentDisableTests(unittest.TestCase):
    """破坏（equipment_disable）：装备属性状态暂停、解除后恢复。

    库内当前没有战法施加破坏（v5.35 计划 §8.5），测试注入内联探针战法：
    敌方被动在行动开始对携带装备的武将施加 1 回合破坏（最多一次）。
    """

    PROBE_ID = "probe_equipment_disable"
    PROBE_DEF = {
        "id": PROBE_ID,
        "name": "破坏探针",
        "type": "PASSIVE",
        "target": "SELF",
        "triggers": [
            {
                "event": "ACTION_START_SKILLS",
                "chance": 1.0,
                "max_fires": 1,
                "actions": [
                    {
                        "type": "state",
                        "state_id": "equipment_disable",
                        "target": "SINGLE_LOWEST_TROOPS_ENEMY",
                        "duration": 1,
                        "removable": False,
                    }
                ],
            }
        ],
    }

    def test_attribute_state_paused_then_restored(self) -> None:
        holdings = {
            "yuan_shu": [_item("白玉盾", attributes={"defense": 12.0})]
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            catalog = _make_catalog(temp_dir, holdings)
            request = {
                "max_rounds": 3,
                "seed": 1,
                "teams": [
                    {"generals": [{"uid": "yuan_shu", "troops": 10000,
                                   "level": 50}]},
                    {"generals": [{"uid": "zhang_fei", "troops": 10000,
                                   "level": 50}]},
                ],
            }
            config, _ = build_battle_config(request, catalog=catalog)
            # 库内当前没有战法施加破坏（计划 §8.5）——内联探针注入敌方携带
            # （张飞默认携带已满 2 个，直接替换腾出槽位）。
            config["skill_library"][self.PROBE_ID] = self.PROBE_DEF
            config["teams"][1]["generals"][0]["carried_skills"] = [
                self.PROBE_ID
            ]
            battle = build_battle(parse_config(config), seed=1)
            holder = battle.context.units["A1"]
            base = float(holder.defense)
            samples: list[tuple[int, float, bool]] = []

            def on_action(event) -> None:
                if event.actor_id == "A1" and event.round_no >= 1:
                    disabled = any(
                        inst.state_id == "equipment_disable"
                        for inst in battle.context.states.find(owner_id="A1")
                    )
                    samples.append(
                        (
                            event.round_no,
                            scaling.unit_attribute_value(
                                battle.context, holder, "DEFENSE"
                            ),
                            disabled,
                        )
                    )

            battle.context.event_bus.subscribe(
                EventType.UNIT_ACTION_STARTED, on_action
            )
            battle.run()
            report = render_report(
                battle.context, battle.scheduler.records
            )
        # 属性行已把 +12 施加为状态（战报可证）。
        self.assertIn("袁术 因为 白玉盾 的作用，统率 +12", report)
        disabled_rounds = [row for row in samples if row[2]]
        restored_rounds = [row for row in samples if not row[2]]
        self.assertTrue(disabled_rounds, "破坏生效期间应采样到持有者行动")
        self.assertTrue(restored_rounds, "破坏解除后应采样到持有者行动")
        for round_no, value, _disabled in disabled_rounds:
            self.assertAlmostEqual(
                value, base, places=6,
                msg=f"第 {round_no} 回合破坏生效：装备属性状态应被暂停",
            )
        for round_no, value, _disabled in restored_rounds:
            self.assertAlmostEqual(
                value, base + 12.0, places=6,
                msg=f"第 {round_no} 回合破坏解除：装备属性应恢复",
            )
        self.assertLess(
            disabled_rounds[0][0], restored_rounds[0][0],
            "应先采样到封印回合、再采样到恢复回合",
        )


if __name__ == "__main__":
    unittest.main()

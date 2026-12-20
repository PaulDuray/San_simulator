# -*- coding: utf-8 -*-
"""v5.28 简版战报「块内到达序输出」。

用户 2026-12-20 报告（seed=1 皇马枪 vs 飞天王八）：简版「威武并昭」块内，
「ST典韦 的统率提升22点」（持节镇西 flat，后到达）插在「SP马超 发动了
【威武并昭】」头与「由于SP马超的【威武并昭】的作用，SP马超 获得状态
【看破】」（看破前缀行，先到达）之间——旧 `_Block.flush` 按固定分段
（combat→flat→percent→状态→extra 殿后）输出，跨段到达序倒挂。仪器化
探测一场即命中 10+ 块（extra>flat / extra>combat-dmg / extra>combat-heal /
flat>combat-dmg / flat>combat-heal），成类问题。

v5.28 修复：块内各输出单元按「首达序」稳定排序（`_Block._mark_arrival`），
全部行文案与合并语义逐字节不变。三层用例：
1. 引擎级回归——迷你 PASSIVE（ACTION_START_SKILLS 施加带来源状态）+
   COMMAND（BEFORE_DAMAGE_RECEIVED flat）链路复现用户窗口，详/简同序；
2. 单元级 `_Block` 顺序矩阵——类别对倒挂输入，flush 输出=加入顺序；
3. 性质扫段——InstrumentedBlock 记录各 add_* 首达类别+序号，断言不存在
   「先到达但段序更靠后输出」的跨段倒挂（迷你 15 seed + 真实 catalog
   皇马枪 vs 飞天王八 3 seed），并自带扫描器灵敏度自检。
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena import report_simple as rs  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.report_simple import render_report_simple  # noqa: E402
from battle_arena.web_data import build_battle_config, load_catalog  # noqa: E402


def _g(name, position="COMMANDER", speed=100, **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 300, "defense": 200, "speed": speed,
            "intelligence": 100, "troop_type": "SPEAR"}
    base.update(extra)
    return base


# ---- 迷你链路（用户 bug 形状） ------------------------------------
# 攻方 PASSIVE：行动开始施加带来源状态（看破，块内前缀行，先到达）；
# 守方 COMMAND：BEFORE_DAMAGE_RECEIVED 给受击盟友 flat +22 统率
# （块内 rest flat 行，后到达）。守方两将都带 COMMAND：ALLY 条件不含
# 本人（_side_matches），普攻目标随 seed 变化，双持有保证受击者必非
# 触发者本人、flat 必然落在攻击方的块内。

def _skill_library():
    return {
        "wei_wu_probe": {
            "id": "wei_wu_probe", "name": "威武探针", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "ACTION_START_SKILLS",
                "actions": [{
                    "type": "state", "state_id": "damage_reduction_pierce",
                    "rate": 0.33, "duration": 1, "removable": False,
                }],
            }],
        },
        "chi_jie_probe": {
            "id": "chi_jie_probe", "name": "持节探针", "type": "COMMAND",
            "target": "SELF",
            "triggers": [{
                "event": "BEFORE_DAMAGE_RECEIVED", "chance": 1.0,
                "conditions": {"subject_side": "ALLY"},
                "actions": [{
                    "type": "attribute", "target": "TRIGGER_TARGET",
                    "attribute": "defense", "mode": "flat", "amount": 22,
                    "duration": 1,
                }],
            }],
        },
    }


def _mini_battle(seed=1, rounds=1):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": _skill_library(),
        "teams": [
            {"generals": [_g("攻方", speed=300,
                             inherent_skill="wei_wu_probe")]},
            {"generals": [
                _g("守方甲", speed=90, inherent_skill="chi_jie_probe"),
                _g("守方乙", speed=80, position="DEPUTY_1",
                   inherent_skill="chi_jie_probe"),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


# ---- 性质扫段：InstrumentedBlock + 倒挂检查 -----------------------

# 扫描类别（分类须稳健区分六类输出行；flat/percent 合并为一类——退化
# percent 行与 flat 行同形）：
_CLASS_OF = {
    "combat": "combat", "flat": "attrmod", "percent": "attrmod",
    "state": "state", "extra": "extra",
}

_RE_HEAL = re.compile(r"回复 \d+ 兵力")
_RE_DAMAGE = re.compile(r"造成 \d+ 点兵力伤害")
_RE_MOD_VICTIM = re.compile(r"受到的伤害(?:增加|降低)\d+\.\d{2}%")
_RE_MOD_ATTACKER = re.compile(r"造成伤害(?:增加|降低)\d+\.\d{2}%")
_RE_ALERT = re.compile(r"【警戒】消耗")
_RE_ATTRMOD = re.compile(r"(?:提升|降低|上升|下降)[\d.]+(?:点|%)")


def _scan_class(line: str) -> str:
    """把块内输出行按形状归类（combat → state → attrmod → extra 兜底）。"""

    if (_RE_HEAL.search(line) or _RE_DAMAGE.search(line)
            or _RE_MOD_VICTIM.search(line) or _RE_MOD_ATTACKER.search(line)
            or _RE_ALERT.search(line)):
        return "combat"
    if "获得状态【" in line and not line.startswith("由于"):
        return "state"
    if _RE_ATTRMOD.search(line):
        return "attrmod"
    return "extra"


def _find_inversions(arrivals, body_lines) -> list[str]:
    """检查块内输出顺序 vs 单元首达序；返回倒挂描述（空 = 通过）。

    两类断言（对任意输出类别对 A/B）：
    (a) A 先输出 ⟹ A 先到达（首达序最小值比较）；
    (b) A 全体先于 B 到达 ⟹ A 全体先于 B 输出。
    被治疗行「且」连入的 flat 不再单独成行（随治疗单元走、现状语义），
    从到达账本中排除。
    """

    absorbed_targets = {
        key[3] for cat, key, _ in arrivals
        if cat == "combat" and key[1] == "heal"
    }
    arr: dict[str, list[int]] = {}
    for cat, key, seq in arrivals:
        if cat == "flat" and key[2] in absorbed_targets:
            continue
        arr.setdefault(_CLASS_OF[cat], []).append(seq)
    pos_first: dict[str, int] = {}
    pos_last: dict[str, int] = {}
    for i, line in enumerate(body_lines):
        cls = _scan_class(line)
        pos_first.setdefault(cls, i)
        pos_last[cls] = i
    problems: list[str] = []
    for a in sorted(set(pos_first) & set(arr)):
        for b in sorted(set(pos_first) & set(arr)):
            if a == b:
                continue
            if pos_first[a] < pos_first[b] and min(arr[a]) > min(arr[b]):
                problems.append(
                    f"[first] {a}(首达 {min(arr[a])}) 先到达却后于 "
                    f"{b}(首达 {min(arr[b])}) 输出之前"
                )
            if max(arr[a]) < min(arr[b]) and pos_last[a] > pos_first[b]:
                problems.append(
                    f"[all] {a}(到达 {min(arr[a])}..{max(arr[a])}) 全体先于 "
                    f"{b}(首达 {min(arr[b])}) 却有行输出在其后"
                )
    return problems


class InstrumentedBlock(rs._Block):
    """探测用块：记录各 add_* 首次创建聚合单元的类别+序号，flush 后自查。"""

    registry: list["InstrumentedBlock"] = []

    def __init__(self, head: str) -> None:
        super().__init__(head)
        self.arrivals: list[tuple[str, tuple, int]] = []
        self._seq = 0
        self._seen: set[tuple] = set()
        self.inversions: list[str] = []
        InstrumentedBlock.registry.append(self)

    def _log(self, category: str, key: tuple) -> None:
        if key in self._seen:
            return
        self._seen.add(key)
        self._seq += 1
        self.arrivals.append((category, key, self._seq))

    def add_heal(self, actor_id, target_id, amount, skill_name=None):
        if (actor_id, target_id, skill_name) not in self.heals:
            self._log("combat", ("combat", "heal", actor_id, target_id,
                                 skill_name))
        super().add_heal(actor_id, target_id, amount, skill_name)

    def add_damage(self, actor_id, target_id, amount, skill_name=None,
                   modifier_lines=None):
        if (actor_id, target_id, skill_name) not in self.damages:
            self._log("combat", ("combat", "damage", actor_id, target_id,
                                 skill_name))
        super().add_damage(actor_id, target_id, amount,
                           skill_name=skill_name,
                           modifier_lines=modifier_lines)

    def add_flat(self, target_id, changes):
        for item in changes:
            attr = str(item.get("attribute", "")).lower()
            if target_id not in self.flat.get(attr, {}):
                self._log("flat", ("flat", attr, target_id))
        super().add_flat(target_id, changes)

    def add_percent(self, target_id, changes, rate):
        if target_id not in self.percent_groups:
            self._log("percent", ("percent", target_id))
        super().add_percent(target_id, changes, rate)

    def add_state(self, context, target_id, state_id, payload):
        before = len(self.state_items)
        super().add_state(context, target_id, state_id, payload)
        if len(self.state_items) > before:
            self._log("state", ("state",) + self.state_items[-1])

    def add_extra_line(self, text):
        before = self._extra_counter
        super().add_extra_line(text)
        if self._extra_counter > before:
            self._log("extra", ("extra", self._extra_counter))

    def flush(self, context):
        lines = super().flush(context)
        self.inversions = _find_inversions(self.arrivals, lines[1:])
        return lines


def _render_simple_scanned(context, records) -> tuple[str, list[str]]:
    """临时替换 _Block 为探测版渲染简版；返回 (文本, 全部块倒挂描述)。"""

    InstrumentedBlock.registry.clear()
    original = rs._Block
    rs._Block = InstrumentedBlock
    try:
        text = render_report_simple(context, records)
    finally:
        rs._Block = original
    problems: list[str] = []
    for block in InstrumentedBlock.registry:
        for inv in block.inversions:
            problems.append(f"块[{block.head}] {inv}")
    return text, problems


# ---- 1) 引擎级回归（用户 bug 复现） -------------------------------

_HEAD = "攻方 发动了【威武探针】"
_PIERCE_LINE = "由于攻方的【威武探针】的作用，攻方 获得状态【看破】"
_FLAT_RE = re.compile(r"^守方[甲乙] 的统率提升22点$")
_NA_RE = re.compile(r"^攻方 对 守方[甲乙] 发动普通攻击")
_FLAT_DETAIL_RE = re.compile(
    r"^守方[甲乙] 获得状态【属性修饰】：统率 \+22（200\.0 → 222\.0）"
    r"（来源 守方[甲乙]，持节探针）$"
)


class EngineWindowOrderTests(unittest.TestCase):
    """迷你链路复现：头行之后，看破前缀行在持节 flat 行之前（详/简一致）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.battle = _mini_battle(seed=1)
        cls.battle.run()
        cls.simple = render_report_simple(
            cls.battle.context, cls.battle.scheduler.records
        )
        cls.detail = render_report(
            cls.battle.context, cls.battle.scheduler.records
        )

    def _window(self, text: str):
        lines = text.split("\n")
        head_idx = lines.index(_HEAD)
        na_idx = next(
            i for i, l in enumerate(lines) if _NA_RE.match(l)
        )
        self.assertGreater(na_idx, head_idx, "普通攻击行应在头行之后")
        return lines, head_idx, na_idx

    def test_simple_state_prefix_line_before_flat_line(self) -> None:
        lines, head_idx, na_idx = self._window(self.simple)
        window = lines[head_idx + 1:na_idx]
        state_pos = next(
            (i for i, l in enumerate(window) if l == _PIERCE_LINE), None
        )
        flat_pos = next(
            (i for i, l in enumerate(window) if _FLAT_RE.match(l)), None
        )
        self.assertIsNotNone(
            state_pos, "窗口内应有看破前缀行：\n" + self.simple
        )
        self.assertIsNotNone(
            flat_pos, "窗口内应有持节 flat 行：\n" + self.simple
        )
        self.assertLess(
            state_pos, flat_pos,
            "看破前缀行（先到达）应在持节 flat 行（后到达）之前：\n"
            + "\n".join(lines[head_idx:na_idx + 1]),
        )

    def test_detail_window_same_order(self) -> None:
        lines, head_idx, na_idx = self._window(self.detail)
        window = lines[head_idx + 1:na_idx]
        state_pos = next(
            (i for i, l in enumerate(window) if l == _PIERCE_LINE), None
        )
        flat_pos = next(
            (i for i, l in enumerate(window) if _FLAT_DETAIL_RE.match(l)),
            None,
        )
        self.assertIsNotNone(state_pos, "详版窗口内应有看破前缀行")
        self.assertIsNotNone(flat_pos, "详版窗口内应有属性修饰行")
        self.assertLess(state_pos, flat_pos, "详版同窗口顺序应一致")


# ---- 2) 单元级 _Block 顺序矩阵 ------------------------------------

_FLAT_CHANGES = [{"attribute": "defense", "delta": 22}]
_PERCENT_CHANGES = [{"attribute": "attack", "delta": 30, "after": 330}]


class BlockOrderMatrixTests(unittest.TestCase):
    """类别对倒挂输入：flush 输出顺序 = 加入顺序（后到先加/先到后加）。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.context = _mini_battle(seed=1).context

    def _make(self):
        return rs._Block("测试头")

    # 各类别一行构造（返回可定位的完整行文案片段）
    def _add_extra(self, block):
        block.add_extra_line("特殊归因原样行XYZ")
        return "特殊归因原样行XYZ"

    def _add_flat(self, block):
        block.add_flat("B1", _FLAT_CHANGES)
        return "守方甲 的统率提升22点"

    def _add_percent(self, block):
        block.add_percent("B1", _PERCENT_CHANGES, 0.1)
        return "守方甲 武力上升10%：武力330"

    def _add_state(self, block):
        block.add_state(self.context, "B1", "weakness", {})
        return "守方甲 获得状态【虚弱】"

    def _add_damage(self, block):
        block.add_damage("A1", "B2", 500, skill_name="摧锋探针")
        return "攻方 的【摧锋探针】对 守方乙 造成 500 点兵力伤害"

    def _add_heal(self, block):
        block.add_heal("A1", "B2", 100, skill_name="治疗探针")
        return "由于攻方的【治疗探针】的作用，攻方 为 守方乙 回复 100 兵力"

    def _pairs(self):
        return [
            ("extra", "flat"), ("extra", "damage"), ("extra", "heal"),
            ("flat", "damage"), ("flat", "heal"),
            ("percent", "extra"), ("state", "extra"),
        ]

    def _adder(self, name):
        return getattr(self, f"_add_{name}")

    def test_flush_output_order_equals_add_order(self) -> None:
        for early, late in self._pairs():
            for order in ((early, late), (late, early)):
                block = self._make()
                texts = []
                for name in order:
                    texts.append(self._adder(name)(block))
                lines = block.flush(self.context)
                pos_a = lines.index(texts[0])
                pos_b = lines.index(texts[1])
                self.assertLess(
                    pos_a, pos_b,
                    f"({order[0]} → {order[1]}) 输出应等于加入顺序：\n"
                    + "\n".join(lines),
                )

    def test_flat_added_before_heal_absorbed_into_heal_line(self) -> None:
        # 现状语义保持：同目标 flat 与治疗行「且」连接，flat 不再单独成行；
        # 连接后的整行随治疗单元按其首达序输出。
        block = self._make()
        block.add_flat("B2", _FLAT_CHANGES)
        block.add_extra_line("特殊归因原样行XYZ")
        heal_text = self._add_heal(block)
        lines = block.flush(self.context)
        merged = f"{heal_text}且 守方乙 的统率提升22点"
        self.assertIn(merged, lines, "flat 应连入治疗行：\n" + "\n".join(lines))
        self.assertNotIn("守方乙 的统率提升22点", lines[1:])
        extra_idx = lines.index("特殊归因原样行XYZ")
        heal_idx = lines.index(merged)
        self.assertLess(
            extra_idx, heal_idx,
            "extra（先到）应在治疗行（后到）之前：\n" + "\n".join(lines),
        )


# ---- 3) 性质扫段（防回归） ----------------------------------------

_REAL_LINEUPS = {
    "皇马枪": [
        {"uid": "sp_ma_chao", "troops": 10000, "troop_type": "SPEAR",
         "carried_skill_uids": ["custom:dang_feng_cui_jue",
                                "custom:cui_feng_duan_ren"]},
        {"uid": "xu_you", "troops": 10000, "troop_type": "SPEAR",
         "carried_skill_uids": ["custom:lin_wei_jiu_zhu",
                                "custom:jie_fan_wei"]},
        {"uid": "sp_huangfu_song", "troops": 10000, "troop_type": "SPEAR",
         "carried_skill_uids": ["custom:bu_zhan_shi_mou",
                                "custom:cao_chuan_jie_jian"]},
    ],
    "飞天王八": [
        {"uid": "liu_bei", "troops": 10000, "troop_type": "SHIELD",
         "carried_skill_uids": ["custom:cao_chuan_jie_jian",
                                "custom:lu_li_tong_xin"]},
        {"uid": "st_wei_guan", "troops": 10000, "troop_type": "SHIELD",
         "carried_skill_uids": ["custom:gua_gu_liao_du",
                                "custom:tuo_ji_jian_xian_shi"]},
        {"uid": "st_dian_wei", "troops": 10000, "troop_type": "SHIELD",
         "carried_skill_uids": ["custom:st_bai_zhan_wu_qie",
                                "custom:tuo_st_yong_zhi_gang_yi"]},
    ],
}


class ScannerSensitivityTests(unittest.TestCase):
    """扫描器自检：人为重排出旧分段形状，断言能查出倒挂。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.context = _mini_battle(seed=1).context

    def test_scanner_detects_legacy_segment_order(self) -> None:
        block = InstrumentedBlock("测试头")
        block.add_extra_line("特殊归因原样行XYZ")  # 先到（旧实现殿后）
        block.add_flat("B1", _FLAT_CHANGES)        # 后到（旧实现段②）
        lines = block.flush(self.context)
        self.assertEqual(
            lines, ["测试头", "特殊归因原样行XYZ", "守方甲 的统率提升22点"]
        )
        # 人为模拟旧实现的固定分段输出（flat 段在 extra 段前）
        legacy_body = [lines[2], lines[1]]
        problems = _find_inversions(block.arrivals, legacy_body)
        self.assertTrue(
            problems, "扫描器应能查出旧分段倒挂（否则形同虚设）"
        )

    def test_scanner_passes_correct_order(self) -> None:
        block = InstrumentedBlock("测试头")
        block.add_extra_line("特殊归因原样行XYZ")
        block.add_flat("B1", _FLAT_CHANGES)
        lines = block.flush(self.context)
        self.assertEqual(
            _find_inversions(block.arrivals, lines[1:]), []
        )


class ArrivalOrderScanTests(unittest.TestCase):
    """性质扫段：各类块 flush 后不存在「先到达但段序更靠后输出」倒挂。"""

    def _scan(self, context, records) -> list[str]:
        _, problems = _render_simple_scanned(context, records)
        return problems

    def test_mini_config_15_seeds_no_inversion(self) -> None:
        total_blocks = 0
        for seed in range(1, 16):
            battle = _mini_battle(seed=seed)
            battle.run()
            problems = self._scan(battle.context, battle.scheduler.records)
            self.assertEqual(
                problems,
                [],
                f"迷你配置 seed {seed} 存在块内到达序倒挂：\n"
                + "\n".join(problems),
            )
            total_blocks += len(InstrumentedBlock.registry)
        # 探测必须真的挂上了（有块、块内有记录），防止扫描空转。
        self.assertGreater(total_blocks, 0)

    def test_real_catalog_huangma_qiang_vs_feitian_3_seeds(self) -> None:
        catalog = load_catalog()
        config, errs = build_battle_config(
            {"teams": [
                {"generals": _REAL_LINEUPS["皇马枪"]},
                {"generals": _REAL_LINEUPS["飞天王八"]},
            ]},
            catalog=catalog,
        )
        self.assertIsNone(errs, errs)
        total_blocks = 0
        for seed in (1, 2, 3):
            battle = build_battle(config, seed=seed)
            battle.run()
            problems = self._scan(battle.context, battle.scheduler.records)
            self.assertEqual(
                problems,
                [],
                f"真实 catalog seed {seed} 存在块内到达序倒挂：\n"
                + "\n".join(problems),
            )
            total_blocks += len(InstrumentedBlock.registry)
        self.assertGreater(total_blocks, 0)


if __name__ == "__main__":
    unittest.main()

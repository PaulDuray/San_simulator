# -*- coding:utf-8 -*-
"""统一执行路径（v4.81）——快照一致性测试。

目的：主库 / 测试库的"原生简写条目"在统一执行路径改造前后，同阵容同种子的
全场事件、战报行、施放记录必须逐字节一致。

金样生成于步骤 0（任何执行代码改动之前）；之后只比对、不重生成——
重生成必须显式 ``--regen`` 并在汇报里说明原因。

2026-12-20 用户手改数据，期望跟随：锦囊妙计 chance_scaling a/b 1853→5000，
仅文本更新金样中 ``main:jin_nang_miao_ji:*`` 100 个快照（其余条目未动）。

用法：
    .venv\\Scripts\\python.exe -X utf8 tests\\test_unified_parity.py            # 校验
    .venv\\Scripts\\python.exe -X utf8 tests\\test_unified_parity.py --regen    # 重新生成金样
    .venv\\Scripts\\python.exe -X utf8 tests\\test_unified_parity.py --regen --out 别处.json

覆盖（口径见 .zcode/plans/unified-execution-path-v4.81.md §8.3）：
- 主库原生条目 × 阵容 A（敌人属性各异）/ 阵容 B（敌人完全相同，覆盖最值并列随机）× 50 种子；
- 测试库原生条目（能过阵容校验的）× 阵容 A × 30 种子，跳过的记录原因；
- 1 套混合阵容（简写 + 动作战法同队）× 60 种子。

阵容全部内联；库数据只读；不读写用户配置。
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
import unittest
from enum import Enum
from pathlib import Path

ARENA = Path(__file__).resolve().parents[1]
if str(ARENA) not in sys.path:
    sys.path.insert(0, str(ARENA))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

GOLDEN = Path(__file__).resolve().parent / "unified_parity_golden.json"
_MAIN_RAW = json.loads((ARENA / "data" / "skills.json").read_text(encoding="utf-8"))
_TEST_RAW = json.loads((ARENA / "data" / "test_skills.json").read_text(encoding="utf-8"))
SPECIAL = _MAIN_RAW.get("special_states") or {}
NATIVE_KEYS = ("damage", "damages", "apply_states", "recovery", "effects", "prepare_effects")

MAIN_SEEDS = 50
TEST_SEEDS = 30
MIXED_SEEDS = 60


def _items(raw: dict) -> dict[str, dict]:
    lib = raw.get("skill_library", raw) if isinstance(raw, dict) else raw
    if isinstance(lib, dict):
        return {sid: {**entry, "id": sid} for sid, entry in lib.items()}
    return {entry["id"]: entry for entry in lib}


MAIN = _items(_MAIN_RAW)
TESTL = _items(_TEST_RAW)


def _dump(value):
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _dump(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {str(k): _dump(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_dump(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(str(v) for v in value)
    return value


_WATCHED = {
    "DAMAGE_DEALT", "STATE_APPLIED", "STATE_REFRESHED", "STATE_REMOVED",
    "TROOPS_RECOVERED", "UNIT_DEFEATED", "NORMAL_ATTACK", "ACTION_BLOCKED",
}


def general(name, position="COMMANDER", **extra) -> dict:
    base = {"name": name, "position": position, "troops": 10000,
            "attack": 150, "defense": 400, "speed": 100, "intelligence": 250}
    base.update(extra)
    return base


def team_a(sid: str) -> list[dict]:
    return [
        general("甲", speed=300, inherent_skill=sid),
        general("乙", "DEPUTY_1", speed=200),
        general("丙", "DEPUTY_2", speed=150),
    ]


ENEMIES_DISTINCT = [
    general("敌一", speed=60, attack=200, intelligence=300, troops=9000),
    general("敌二", "DEPUTY_1", speed=50, attack=100, intelligence=250, troops=8000),
    general("敌三", "DEPUTY_2", speed=40, attack=150, intelligence=200, troops=7000),
]
ENEMIES_IDENTICAL = [
    general("敌一", speed=60, attack=60, intelligence=120),
    general("敌二", "DEPUTY_1", speed=50, attack=60, intelligence=120),
    general("敌三", "DEPUTY_2", speed=40, attack=60, intelligence=120),
]


def _mixed_teams() -> tuple[list[dict], dict[str, dict]]:
    ids = ["lian_huan_ji", "qiang_wu_ru_feng", "wan_jun_qu_jiang", "bai_qi_jie_ying"]
    first = next((i for i in ids if i in MAIN), None)
    if first is None:
        first = next(iter(MAIN))
    second = next((i for i in ids if i != first and i in MAIN), None)
    teams = [
        general("甲", speed=300, inherent_skill=first),
        general("乙", "DEPUTY_1", speed=200, inherent_skill=second) if second else general("乙", "DEPUTY_1", speed=200),
        general("丙", "DEPUTY_2", speed=150),
    ]
    library = {i: MAIN[i] for i in (first, second) if i}
    return teams, library


def rounds_for(entry: dict) -> int:
    return 6 if entry.get("type") in ("ACTIVE", "ASSAULT") else 5


def run_signature(library: dict[str, dict], sid: str, teams_a: list[dict],
                  enemies: list[dict], seed: int, max_rounds: int) -> str:
    config = parse_config({
        "max_rounds": max_rounds, "seed": seed, "skill_library": library,
        "special_states": SPECIAL,
        "teams": [{"generals": teams_a}, {"generals": enemies}],
    })
    battle = build_battle(config, seed=seed)
    context = battle.context
    result = battle.run()
    rows, notes = [], []
    for event in context.event_bus.history:
        kind = event.event_type.name
        if kind in _WATCHED:
            payload = event.payload
            tag = (payload.get("state_id") or payload.get("source_state_id")
                   or payload.get("source_skill_id"))
            amount = (payload.get("damage") if payload.get("damage") is not None
                      else payload.get("actual_recovery"))
            rows.append([event.round_no, kind, event.actor_id, event.target_id,
                         _dump(tag), amount])
        elif kind == "BATTLE_NOTE":
            message = event.payload.get("message")
            if isinstance(message, str):
                notes.append([event.round_no, message])
    records = [
        [r.round_no, r.skill_id, r.status, list(r.target_ids),
         list(r.damage_target_ids), r.damage_total, r.recovery_total,
         list(r.applied_states)]
        for r in battle.scheduler.records
    ]
    payload = [rows, notes, records, [result.winner_team_id, result.rounds_completed]]
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def build_all() -> dict:
    """生成全部快照（步骤 0 专用；改动执行代码后禁止再调用）。"""
    cases: dict[str, str] = {}
    skipped: dict[str, str] = {}
    native_main = [sid for sid, e in MAIN.items() if any(k in e for k in NATIVE_KEYS)]
    for sid in native_main:
        entry = MAIN[sid]
        rounds = rounds_for(entry)
        library = {sid: entry}
        for label, enemies in (("A", ENEMIES_DISTINCT), ("B", ENEMIES_IDENTICAL)):
            for seed in range(1, MAIN_SEEDS + 1):
                key = f"main:{sid}:{label}:{seed}"
                cases[key] = run_signature(library, sid, team_a(sid), enemies, seed, rounds)
    for sid, entry in TESTL.items():
        if not any(k in entry for k in NATIVE_KEYS):
            continue
        rounds = rounds_for(entry)
        library = {sid: entry}
        for seed in range(1, TEST_SEEDS + 1):
            key = f"test:{sid}:{seed}"
            try:
                cases[key] = run_signature(library, sid, team_a(sid), ENEMIES_DISTINCT, seed, rounds)
            except Exception as exc:  # ConfigError 等：阵容校验不过，记为跳过
                skipped[key] = f"{type(exc).__name__}: {exc}"
                break
    mixed_teams, mixed_library = _mixed_teams()
    for seed in range(1, MIXED_SEEDS + 1):
        cases[f"mixed:{seed}"] = run_signature(
            mixed_library, "", mixed_teams, ENEMIES_DISTINCT, seed, 6)
    return {"version": 1, "cases": cases, "skipped": skipped}


class UnifiedParityTests(unittest.TestCase):
    """每个用例比对一组种子的全部签名；金样缺失/多出/不一致都算失败。"""

    @classmethod
    def setUpClass(cls):
        if not GOLDEN.exists():
            raise unittest.SkipTest(
                "缺少金样 unified_parity_golden.json；先在步骤 0 用 --regen 生成")
        cls.golden = json.loads(GOLDEN.read_text(encoding="utf-8"))

    def _verify(self, key_prefix: str, signature_for):
        cases = self.golden["cases"]
        expected = {k: v for k, v in cases.items() if k.startswith(key_prefix)}
        self.assertTrue(expected, f"金样里没有 {key_prefix} 的快照")
        for key in sorted(expected):
            actual = signature_for(key)
            self.assertEqual(
                actual, expected[key],
                f"快照不一致：{key}\n期望 {expected[key]}\n实际 {actual}")

    def _main_signature(self, sid, label):
        entry = MAIN[sid]
        enemies = ENEMIES_DISTINCT if label == "A" else ENEMIES_IDENTICAL
        return lambda key: run_signature(
            {sid: entry}, sid, team_a(sid), enemies,
            int(key.rsplit(":", 1)[1]), rounds_for(entry))

    def _test_signature(self, sid):
        entry = TESTL[sid]
        return lambda key: run_signature(
            {sid: entry}, sid, team_a(sid), ENEMIES_DISTINCT,
            int(key.rsplit(":", 1)[1]), rounds_for(entry))

    def test_golden_skips_unchanged(self):
        """测试库跳过清单必须与金样一致（防止本该跑的条目被静默跳过）。"""
        current = {}
        for sid, entry in TESTL.items():
            if not any(k in entry for k in NATIVE_KEYS):
                continue
            try:
                run_signature({sid: entry}, sid, team_a(sid), ENEMIES_DISTINCT,
                              1, rounds_for(entry))
            except Exception as exc:
                current[f"test:{sid}:1"] = f"{type(exc).__name__}: {exc}"
        self.assertEqual(current, self.golden.get("skipped", {}))

    def test_mixed_lineup(self):
        mixed_teams, mixed_library = _mixed_teams()
        self._verify("mixed:", lambda key: run_signature(
            mixed_library, "", mixed_teams, ENEMIES_DISTINCT,
            int(key.rsplit(":", 1)[1]), 6))


def _install_generated_tests():
    for sid in sorted(s for s, e in MAIN.items() if any(k in e for k in NATIVE_KEYS)):
        for label in ("A", "B"):
            def make(sid=sid, label=label):
                def test(self):
                    self._verify(f"main:{sid}:{label}:", self._main_signature(sid, label))
                return test
            setattr(UnifiedParityTests, f"test_main_{sid}_{label}", make())
    for sid in sorted(s for s, e in TESTL.items() if any(k in e for k in NATIVE_KEYS)):
        def make(sid=sid):
            def test(self):
                if f"test:{sid}:1" in self.golden.get("skipped", {}):
                    self.skipTest(self.golden["skipped"][f"test:{sid}:1"])
                self._verify(f"test:{sid}:", self._test_signature(sid))
            return test
        setattr(UnifiedParityTests, f"test_lib_{sid}", make())


_install_generated_tests()


def main() -> int:
    if "--regen" not in sys.argv:
        result = unittest.main(exit=False).result
        return 0 if result.wasSuccessful() else 1
    out = GOLDEN
    for index, arg in enumerate(sys.argv):
        if arg == "--out" and index + 1 < len(sys.argv):
            out = Path(sys.argv[index + 1])
    golden = build_all()
    out.write_text(json.dumps(golden, ensure_ascii=False, indent=0, sort_keys=True),
                   encoding="utf-8")
    print(f"金样已写入 {out}：{len(golden['cases'])} 条快照，"
          f"{len(golden['skipped'])} 条跳过")
    return 0


if __name__ == "__main__":
    sys.exit(main())

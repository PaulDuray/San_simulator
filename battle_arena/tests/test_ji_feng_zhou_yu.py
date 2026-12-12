# -*- coding: utf-8 -*-
"""疾风骤雨（ji_feng_zhou_yu，v4.96，2026-12-12，SP袁绍队主动）。

描述："随机对敌军武将发动3-4次兵刃攻击（伤害率78%，每次提升6%），
第3次和第4次攻击额外附带1回合禁疗状态。"

口径：
- 3-4 次 = repeat min/max（randint）；
- 每次提升 6% = iteration_rate_growth（加法：78/84/90/96，v4.96 新键）；
- 第 3/4 击附带禁疗 = state 动作 iteration_index_min 3（轮序门槛）；
- 每击目标独立 = group SINGLE_RANDOM_ENEMY（伤害与禁疗同击目标）。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from sgs_v2.battle_core.events import EventType  # noqa: E402

SKILL_ID = "ji_feng_zhou_yu"
_LIB = json.loads((ROOT / "data" / "skills.json").read_text(encoding="utf-8"))


def _entry():
    skill = json.loads(json.dumps(_LIB["skill_library"][SKILL_ID]))
    skill["id"] = SKILL_ID
    return skill


def _g(name, position="COMMANDER", speed=100, **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 300, "defense": 300, "speed": speed, "intelligence": 100,
            "troop_type": "SPEAR", "aptitudes": {"SPEAR": "S"}}
    base.update(extra)
    return base


def _battle(rounds=1, seed=5):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": {SKILL_ID: _entry()},
        "teams": [
            {"generals": [_g("持有者", speed=300, inherent_skill=SKILL_ID)]},
            {"generals": [_g("敌", speed=10, attack=1)]},
        ],
    })
    return build_battle(config, seed=seed)


def _history(battle, event_type, **filters):
    out = []
    for e in battle.context.event_bus.history:
        if e.event_type != event_type:
            continue
        p = e.payload or {}
        if all(p.get(k) == v for k, v in filters.items()):
            out.append(e)
    return out


class ShapeTests(unittest.TestCase):

    def test_entry_shape(self) -> None:
        entry = _entry()
        self.assertEqual(entry["type"], "ACTIVE")
        self.assertEqual(entry["activation_chance"], 0.4)
        repeat = entry["actions"][0]
        self.assertEqual(repeat["min"], 3)
        self.assertEqual(repeat["max"], 4)
        self.assertAlmostEqual(repeat["iteration_rate_growth"], 0.06)
        group = repeat["actions"][0]
        self.assertEqual(group["target"], "SINGLE_RANDOM_ENEMY")
        damage, ban = group["actions"]
        self.assertEqual(damage["damage_type"], "WEAPON")
        self.assertAlmostEqual(damage["coefficient"], 0.78)
        self.assertEqual(ban["state_id"], "healing_ban")
        self.assertEqual(ban["iteration_index_min"], 3)


class BehaviorTests(unittest.TestCase):

    def test_hits_and_growth_and_late_ban(self) -> None:
        # 强制发动（0.4 必成）与最大轮数（randint 恒 4）：每击 coefficient
        # 78/84/90/96 递增；禁疗只发生在第 3、4 击的目标上（共 2 次）。
        battle = _battle()
        original = battle.context.random.chance
        original_randint = battle.context.random.randint

        def forced(probability):
            return True if abs(float(probability) - 0.4) < 1e-9 \
                else original(probability)

        def fixed_randint(lo, hi):
            return hi if (lo, hi) == (3, 4) else original_randint(lo, hi)

        battle.context.random.chance = forced
        battle.context.random.randint = fixed_randint
        battle.run()
        damage = _history(battle, EventType.DAMAGE_DEALT, source_skill_id=SKILL_ID)
        self.assertEqual(len(damage), 4, "固定掷出 4 击")
        coefficients = [float((e.payload or {}).get("coefficient"))
                        for e in damage]
        self.assertAlmostEqual(coefficients[0], 0.78, places=6)
        self.assertAlmostEqual(coefficients[1], 0.84, places=6)
        self.assertAlmostEqual(coefficients[2], 0.90, places=6)
        self.assertAlmostEqual(coefficients[3], 0.96, places=6)
        for e in damage:
            self.assertEqual((e.payload or {}).get("damage_type"), "WEAPON")
        bans = _history(battle, EventType.STATE_APPLIED,
                        state_id="healing_ban", source_skill_id=SKILL_ID)
        # 第 3、4 击同目标时第 4 次重施走 REJECTED（ONCE 语义）——计入尝试
        rejected = _history(battle, EventType.STATE_APPLICATION_REJECTED,
                            state_id="healing_ban", source_skill_id=SKILL_ID)
        self.assertEqual(len(bans) + len(rejected), 2,
                         "第 3、4 击各附带 1 次禁疗（同目标重施被拒也计）")
        late_targets = {e.target_id for e in damage[2:]}
        self.assertTrue({e.target_id for e in bans + rejected}
                        <= late_targets)

    def test_three_hits_no_ban_before_third(self) -> None:
        # 掷出 3 击：禁疗只在第 3 击目标上出现 1 次。
        battle = _battle()
        original = battle.context.random.chance
        original_randint = battle.context.random.randint

        def forced(probability):
            return True if abs(float(probability) - 0.4) < 1e-9 \
                else original(probability)

        def fixed_randint(lo, hi):
            return 3 if (lo, hi) == (3, 4) else original_randint(lo, hi)

        battle.context.random.chance = forced
        battle.context.random.randint = fixed_randint
        battle.run()
        damage = _history(battle, EventType.DAMAGE_DEALT, source_skill_id=SKILL_ID)
        self.assertEqual(len(damage), 3)
        bans = _history(battle, EventType.STATE_APPLIED,
                        state_id="healing_ban", source_skill_id=SKILL_ID)
        self.assertEqual(len(bans), 1, "3 击时只有第 3 击附带禁疗")
        self.assertEqual(bans[0].target_id, damage[2].target_id,
                         "禁疗跟第 3 击同一目标")


if __name__ == "__main__":
    unittest.main()

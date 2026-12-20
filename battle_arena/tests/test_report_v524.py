# -*- coding: utf-8 -*-
"""v5.24 战报描述修复：刷新行来源 / 简版归因与行序 / 逐条增减伤行 / 警戒行后移。

用户 2026-12-20 裁决：
- 刷新行带「由于X的【Y】的作用」前缀，详/简一致（简版不再隐藏）；
- 简版伤害行带【战法】归因（护卫反击行内自证）、治疗行带归因，
  治疗/伤害按到达序混排（因果：受击治疗跟在伤害行后）；
- 攻方最终池逐条应用（1.3×1.2=1.56 ≠ 加总 1.5，有意变化）；
- 伤害行后逐条最终增减伤行（受方带「真实降低数值」、主语=受方；
  攻方主语=攻方），警戒消耗行紧跟伤害行。
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battle_arena import build_battle, runner  # noqa: E402
from battle_arena.config import parse_config  # noqa: E402
from battle_arena.report import render_report  # noqa: E402
from battle_arena.report_simple import render_report_simple  # noqa: E402
from battle_arena.web_data import build_battle_config, load_catalog  # noqa: E402

_LIB = None


def _g(name, position="COMMANDER", speed=100, **extra):
    base = {"name": name, "position": position, "troops": 20000,
            "attack": 300, "defense": 200, "speed": speed,
            "intelligence": 100, "troop_type": "SPEAR"}
    base.update(extra)
    return base


def _final_probe_skill():
    """受方最终减伤探针：PRE_BATTLE 给我军全体 arena_final_incoming_down 30%。"""
    return {
        "id": "final_down_probe", "name": "减伤探针", "type": "COMMAND",
        "target": "SELF",
        "triggers": [{
            "event": "PRE_BATTLE_SKILL", "chance": 1.0,
            "actions": [{
                "type": "state", "state_id": "arena_final_incoming_down",
                "target": "FIXED_ALL_TEAM", "rate": 0.3,
                "duration": 99, "removable": True,
            }],
        }],
    }


def _counter_probe_skill():
    """受击反击探针：DAMAGE_RECEIVED 对来源反击 100 兵刃（简版归因用）。"""
    return {
        "id": "counter_probe", "name": "反击探针", "type": "PASSIVE",
        "target": "SELF",
        "triggers": [{
            "event": "DAMAGE_RECEIVED", "chance": 1.0,
            "conditions": {"subject_side": "SELF"},
            "actions": [{
                "type": "damage", "target": "TRIGGER_COUNTERPART",
                "damage_type": "WEAPON", "coefficient": 0.05,
            }],
        }],
    }


_PROBES = {"final_down_probe": _final_probe_skill(),
           "counter_probe": _counter_probe_skill()}


def _battle(*, skill_lib, seed=7, rounds=2, atk_skill=None, def_skill=None):
    config = parse_config({
        "max_rounds": rounds, "seed": seed,
        "skill_library": skill_lib,
        "teams": [
            {"generals": [
                _g("攻击方", speed=300, inherent_skill=atk_skill),
            ]},
            {"generals": [
                _g("受击方", speed=100, inherent_skill=def_skill),
            ]},
        ],
    })
    return build_battle(config, seed=seed)


class RefreshSourcePrefixTests(unittest.TestCase):
    """STATE_REFRESHED 行带「由于X的【Y】的作用」前缀（详/简一致）。"""

    def _skills(self):
        return {
            # refresh 型状态：重复施加走刷新路径（refresh() API）
            "p_refresh": {
                "id": "p_refresh", "name": "刷新探针", "type": "ACTIVE",
                "activation_chance": 1.0, "cooldown_rounds": 0,
                "target": "SELF",
                "actions": [{
                    "type": "state", "state_id": "arena_incoming_down",
                    "rate": 0.1, "duration": 2, "removable": True,
                }],
            },
        }

    def test_refresh_line_has_source_prefix(self) -> None:
        battle = _battle(skill_lib=self._skills(), rounds=2, seed=7,
                         atk_skill="p_refresh")
        battle.run()
        text = render_report(battle.context, battle.scheduler.records)
        self.assertRegex(
            text, r"由于攻击方的【刷新探针】的作用，攻击方 的状态【受到伤害降低】被刷新"
        )
        simple = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn(
            "由于攻击方的【刷新探针】的作用，攻击方 的状态【受到伤害降低】被刷新",
            simple,
        )


class SimpleAttributionAndOrderTests(unittest.TestCase):
    """简版伤害/治疗行带归因 + 按到达序混排。"""

    def test_counter_damage_row_attributed_in_simple(self) -> None:
        # 受击方带反击探针：普攻伤害行后，简版反击行内自证【反击探针】。
        lib = dict(_PROBES)
        battle = _battle(skill_lib=lib, rounds=1, seed=7,
                         def_skill="counter_probe")
        battle.run()
        simple = render_report_simple(battle.context, battle.scheduler.records)
        self.assertRegex(
            simple, r"受击方 的【反击探针】对 攻击方 造成 \d+ 点兵力伤害"
        )
        # 详版同样带归因（回归保障）
        detail = render_report(battle.context, battle.scheduler.records)
        self.assertIn("【反击探针】对 攻击方", detail)

    def test_heal_row_attributed_and_after_damage(self) -> None:
        # 攻方带「受伤治疗」探针（DAMAGE_RECEIVED 触发，梦·仁德载世式）：
        # 受击方治疗行带归因且在受击方的伤害行后（因果序）。
        heal_probe = {
            "id": "heal_probe", "name": "治疗探针", "type": "PASSIVE",
            "target": "SELF",
            "triggers": [{
                "event": "DAMAGE_RECEIVED", "chance": 1.0,
                "conditions": {"subject_side": "SELF"},
                "actions": [{
                    "type": "recovery", "target": "SELF",
                    "value": 100,
                }],
            }],
        }
        lib = {"heal_probe": heal_probe}
        battle = _battle(skill_lib=lib, rounds=1, seed=7,
                         def_skill="heal_probe")
        battle.run()
        simple = render_report_simple(battle.context, battle.scheduler.records)
        lines = simple.split('\n')
        # 受击方的被动治疗行（块内）应在攻击方对其造成的伤害行后。
        damage_idx = next(
            i for i, l in enumerate(lines)
            if "攻击方" in l and "受击方" in l and "造成" in l and "伤害" in l
        )
        heal_idx = next(
            (i for i, l in enumerate(lines)
             if "治疗探针" in l and ("回复" in l or "恢复" in l)),
            None,
        )
        self.assertIsNotNone(heal_idx, "应出现带来源的治疗行：\n" + simple)
        self.assertGreater(
            heal_idx, damage_idx,
            "治疗行应在伤害行后（因果序）：\n" + "\n".join(lines),
        )


class FinalModifierRowTests(unittest.TestCase):
    """伤害行后逐条最终增减伤行（受方主语=受方、带真实降低数值）。"""

    def test_final_incoming_row_after_damage_line(self) -> None:
        lib = {"final_down_probe": _final_probe_skill()}
        battle = _battle(skill_lib=lib, rounds=1, seed=7,
                         atk_skill="final_down_probe")
        battle.run()
        detail = render_report(battle.context, battle.scheduler.records)
        lines = detail.split('\n')
        row_idx = next(
            (i for i, l in enumerate(lines)
             if "受到的伤害降低" in l and "%（真实降低数值）" in l),
            None,
        )
        self.assertIsNotNone(row_idx, "应出现受方逐条增减伤行：\n" + detail)
        # 主语 = 持有最终减伤状态的一方（探针挂在攻击方队 → 主语=攻击方），
        # 句式「由于攻击方的【减伤探针】的作用，攻击方受到的伤害降低…」。
        row = lines[row_idx]
        self.assertIn("受到的伤害降低", row)
        self.assertIn("由于攻击方的【减伤探针】的作用", row)
        # 行紧跟伤害行（上一行是伤害行）
        self.assertIn("造成", lines[row_idx - 1])

    def test_simple_final_row_after_damage_line(self) -> None:
        lib = {"final_down_probe": _final_probe_skill()}
        battle = _battle(skill_lib=lib, rounds=1, seed=7,
                         atk_skill="final_down_probe")
        battle.run()
        simple = render_report_simple(battle.context, battle.scheduler.records)
        lines = simple.split('\n')
        row_idx = next(
            (i for i, l in enumerate(lines)
             if "受到的伤害降低" in l and "%（真实降低数值）" in l),
            None,
        )
        self.assertIsNotNone(row_idx)
        self.assertIn("造成", lines[row_idx - 1])


class AlertLineOrderTests(unittest.TestCase):
    """警戒消耗行紧跟伤害行（详/简），不再出现在伤害行之前。"""

    def test_alert_consume_line_right_after_damage(self) -> None:
        catalog = load_catalog()
        lineup = {"teams": [
            {"generals": [
                {"uid": "sp_ma_chao", "troops": 10000, "troop_type": "SPEAR",
                 "carried_skill_uids": ["dang_feng_cui_jue",
                                        "cui_feng_duan_ren"]},
                {"uid": "xu_you", "troops": 10000, "troop_type": "SPEAR"},
                {"uid": "sp_huangfu_song", "troops": 10000,
                 "troop_type": "SPEAR"},
            ]},
            {"generals": [
                {"uid": "liu_bei", "troops": 10000, "troop_type": "BOW"},
                {"uid": "sp_xun_yu", "troops": 10000, "troop_type": "BOW"},
                {"uid": "st_dian_wei", "troops": 10000, "troop_type": "BOW"},
            ]},
        ]}
        config, errs = build_battle_config(lineup, catalog=catalog)
        self.assertIsNone(errs, errs)
        found = False
        for seed in (549977406, 11, 12, 13):
            result = runner.simulate(config, seed=seed)
            for text in (result.report_text, result.report_text_simple):
                lines = text.split('\n')
                for i, l in enumerate(lines):
                    if "【警戒】消耗" in l:
                        found = True
                        prev = lines[i - 1]
                        self.assertTrue(
                            ("造成" in prev and "伤害" in prev)
                            or ("受到的伤害" in prev and "%" in prev),
                            f"警戒消耗行应紧跟伤害行/其增减伤行（seed {seed}）：\n"
                            + "\n".join(lines[max(0, i - 3):i + 1]),
                        )
                        break
                if found:
                    break
            if found:
                break
        self.assertTrue(found, "多种子应出现警戒消耗行")


class SimpleRefreshShownTests(unittest.TestCase):
    """简版不再隐藏 STATE_REFRESHED（裁决：显示，与详版一致）。"""

    def test_simple_shows_refresh_line(self) -> None:
        skills = {
            "p_refresh": {
                "id": "p_refresh", "name": "刷新探针", "type": "ACTIVE",
                "activation_chance": 1.0, "cooldown_rounds": 0,
                "target": "SELF",
                "actions": [{
                    "type": "state", "state_id": "arena_incoming_down",
                    "rate": 0.1, "duration": 2, "removable": True,
                }],
            },
        }
        battle = _battle(skill_lib=skills, rounds=2, seed=7,
                         atk_skill="p_refresh")
        battle.run()
        simple = render_report_simple(battle.context, battle.scheduler.records)
        self.assertIn("被刷新", simple)


if __name__ == "__main__":
    unittest.main()

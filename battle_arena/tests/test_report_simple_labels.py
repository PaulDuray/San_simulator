# -*- coding:utf-8 -*-
"""简版战报的属性名标签（v5.35 集成补充）。

v5.35 起魅力 / 政治的属性修饰照常建状态并带数值，详版与简版战报都必须
显示中文属性名，不能漏出原始键名（charisma / politics）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ARENA = Path(__file__).resolve().parents[1]
if str(ARENA) not in sys.path:
    sys.path.insert(0, str(ARENA))

from battle_arena import report, report_simple  # noqa: E402


class SimpleReportAttributeLabelTests(unittest.TestCase):
    def test_six_attribute_labels_match_detailed_report(self) -> None:
        for key, label in report._ATTRIBUTE_LABELS.items():
            self.assertEqual(report_simple._attr_label(key), label, key)

    def test_raw_key_never_leaks_for_managed_attributes(self) -> None:
        for key in ("charisma", "politics", "CHARISMA", "Politics"):
            self.assertIn(report_simple._attr_label(key), ("魅力", "政治"), key)


if __name__ == "__main__":
    unittest.main()

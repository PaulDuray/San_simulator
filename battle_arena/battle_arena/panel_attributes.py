# -*- coding:utf-8 -*-
"""panel_attributes - 政治 / 魅力属性的收敛读取点（v5.35 装备阶段返工）。

设计（用户裁决 2026-12-26 第二次返工）：政治 / 魅力的属性效果照常创建
属性状态实例（duration 到期 / stack_group 叠加 / removable 可驱散 /
破坏封印暂停——与四维战斗属性完全一致）；读取改为拉取式：

    实时值 = 快照表基值（metadata[UNIT_STATS_KEY]，不含任何属性状态）
             + 该单位**当前生效**的 runtime_attribute_bonus 实例的该属性
               变化量合计（被破坏封印 / 暂停的不计入）

实现：基值在装配时写入 ``UnitRuntime.charisma / politics``（引擎
unit.py v5.35 新增可选字段，与快照表同源），实时值由引擎
``AttributeSystem.get_attribute`` 统一计算——其 ``StateModifierSupport``
只累计**生效中**的实例，破坏封印自动回退；``attribute_store.recompute_all``
把结果并入明文存储（四维的推送节奏不变）。

本模块是框架侧的收敛入口：政治 / 魅力的实时读取点一律走
``live_value``，基值读取点走 ``base_value``。四维战斗属性不经此模块
（仍走 attribute_store 推送通道与既有读取路径）。
"""

from __future__ import annotations

# 走「基值 + 生效状态合计」拉取通道的两个属性。
SNAPSHOT_TABLE_ATTRIBUTES = ("charisma", "politics")


def base_value(context, unit, attribute: str) -> float:
    """政治 / 魅力快照表基值（装配时写入 UnitRuntime 字段的同源数值）。"""

    from .targeting import UNIT_STATS_KEY

    attribute_key = str(attribute).lower()
    stats = (getattr(context, "metadata", None) or {}).get(UNIT_STATS_KEY) or {}
    entry = stats.get(getattr(unit, "unit_id", unit)) or {}
    raw = entry.get(attribute_key)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    field_value = getattr(unit, attribute_key, None)
    if isinstance(field_value, (int, float)) and not isinstance(field_value, bool):
        return float(field_value)
    return 0.0


def live_value(context, unit, attribute: str) -> float:
    """政治 / 魅力实时值（基值 + 生效中的属性状态合计）。

    经引擎 ``AttributeSystem``（明文存储优先，未初始化回落现算），
    与四维战斗属性同一入口（``scaling.unit_attribute_value``）。
    """

    from .scaling import unit_attribute_value

    return float(
        unit_attribute_value(context, unit, str(attribute).upper())
    )

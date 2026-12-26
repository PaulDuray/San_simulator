# -*- coding: utf-8 -*-
"""实时属性明文存储更新器（v4.87）。

架构（用户 2026-12-06 口径）：每个武将的实时属性**明文存**在
``UnitRuntime.realtime_attributes``；每次属性变化（施加 / 移除 / 到期 /
净化 / 转移 / 有效性翻转，如伪报压制、施加者阵亡）**立即重算全场**并
写入存储；读取 O(1) 直读（``AttributeSystem._get`` 优先走存储）。

变更信号源（无遗漏的保证）：
- 状态注册表物理包装（builder 挂接，v4.58 引入）：``add`` / ``replace``
  / ``remove`` —— 状态到期、净化、转移、物理删除（不发事件）全部经过；
- ``UNIT_DEFEATED`` 事件：施加者阵亡使其指挥类属性状态失效（评估期
  判定，不物理移除），必须重算。

重算采取**保守全场**策略：任一信号 → 对所有存活武将重算六维。属性
影响存在跨单位联动（伪报压在主将身上，失效的是队友的指挥属性状态），
按事件主体定位受影响者不可靠；6 武将 × 6 属性 × 遍历各自状态的微秒级
开销每场数百次，可忽略。

重算时把该单位的存储置 None 再走 ``AttributeSystem._get`` 现算（跳过
直读分支，避免自引用），算完写回。
"""

from __future__ import annotations

from sgs_v2.battle_core.events import EventType  # noqa: F401

# 六维明文存储覆盖的属性（魅力/政治不在引擎四维字段上，由 metadata
# 属性表读取——统一并入存储，读侧单一路径）。
_STORED_ATTRIBUTES = (
    "attack", "defense", "speed", "intelligence", "charisma", "politics",
)


def recompute_all(context, systems=None) -> None:
    """对全部存活（及已初始化过的）武将重算实时属性并写存储。

    ``systems`` 缺省时从 ``context.metadata`` 取登记的 AttributeSystem
    （builder 装配路径传 systems，测试可只传 context）。
    """

    if systems is None:
        attribute_system = (context.metadata or {}).get(
            "arena_attribute_system"
        )
    else:
        attribute_system = getattr(systems, "attribute_system", None)
    if attribute_system is None:
        return
    stats = (context.metadata or {}).get("arena_unit_stats") or {}
    for unit in tuple(context.units.values()):
        store = getattr(unit, "realtime_attributes", None)
        if store is None and not stats.get(unit.unit_id):
            # 从未初始化过且无魅力/政治数据源——跳过（引擎直连用例）。
            continue
        unit.realtime_attributes = None  # 退回现算，防自引用
        values: dict[str, float] = {}
        for name in ("attack", "defense", "speed", "intelligence"):
            value = attribute_system.get_attribute(context, unit, name)
            if value is not None:
                values[name] = float(value)
        # v5.35（装备阶段返工）：政治 / 魅力改走「基值 + 生效中的属性状态
        # 合计」的拉取口径——与四维一样经 AttributeSystem.get_attribute
        # 计算（基值在 UnitRuntime.charisma / politics 字段，引擎
        # StateModifierSupport 只累计生效中的实例，破坏封印自动回退），
        # 明文存储随之携带实时值。装配时未写基值（引擎直连用例，字段
        # 为 None）时保持旧行为：快照表有值才写入。
        for name in ("charisma", "politics"):
            value = attribute_system.get_attribute(context, unit, name)
            if value is not None:
                values[name] = float(value)
                continue
            entry = stats.get(unit.unit_id) or {}
            raw = entry.get(name)
            if raw is not None:
                values[name] = float(raw)
        unit.realtime_attributes = values


def initialize_store(context, systems) -> None:
    """战斗装配后首算：为每个武将建立明文存储（= 面板 + 初始状态）。"""

    attribute_system = getattr(systems, "attribute_system", None)
    if attribute_system is None:
        return
    stats = (context.metadata or {}).get("arena_unit_stats")
    for unit in tuple(context.units.values()):
        # 已有存储（重复装配）或确实无数据源时跳过，保持 None 回落现算。
        if getattr(unit, "realtime_attributes", None) is not None:
            continue
        if stats is None and attribute_system.get_attribute(
            context, unit, "attack"
        ) is None and getattr(unit, "attack", None) is None:
            continue
        unit.realtime_attributes = {}
    recompute_all(context, systems)


def install_attribute_store(context, systems) -> None:
    """装配：首算 + 状态注册表物理包装 + 阵亡钩子。

    物理包装在 builder 现有缓存失效包装处一并挂接（见 builder.py）；
    本函数只负责事件订阅部分。
    """

    def _on_unit_defeated(event) -> None:
        # 施加者阵亡 → 其指挥/被动类属性状态在评估期失效（不物理移除），
        # 持有者属性立即重算。
        recompute_all(context, systems)

    context.event_bus.subscribe(EventType.UNIT_DEFEATED, _on_unit_defeated)
    initialize_store(context, systems)

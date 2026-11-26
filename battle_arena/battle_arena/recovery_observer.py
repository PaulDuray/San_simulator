# -*- coding:utf-8 -*-
"""recovery_observer - 治疗观察器：溢出治疗量统计 + UNIT_HEALED 触发时机。

包装引擎 ``RecoverySystem``（不修改引擎）：每次 ``resolve`` 结算后——

1. 溢出治疗量 = 名义治疗量（``request.amount``，受疗修正前）− 实际回复量
   （``actual_recovery``），下限 0；按**治疗来源**累计到
   ``context.metadata[HEAL_OVERFLOW_KEY]``（unit_id → 累计兵力）。
   口径说明：受到治疗修正造成的损失也计入溢出（引擎 payload 无法区分
   修正损失与伤兵池截断）；如需严格口径需引擎补充字段。
2. 向框架触发系统派发 ``UNIT_HEALED``（subject=被治疗者、
   event_actor=治疗者、trigger_target=被治疗者，payload 带
   requested_recovery / actual_recovery / overflow）。

为什么不订阅引擎自带的 ``TROOPS_RECOVERED`` 事件：该事件只在实际回复
> 0 时发布，而"目标满血、治疗全部溢出"（actual == 0）恰恰是统计最关键
的场景，因此改为框架层包装 ``resolve``。
"""

from __future__ import annotations

# 溢出治疗量累计键（context.metadata 下，unit_id → 累计兵力）。
HEAL_OVERFLOW_KEY = "arena_heal_overflow"
# 队伍累计治疗量键（context.metadata 下，team_id → 累计兵力，只增不减）。
# dealt = 实际回复量（飞熊军口径）；named = 名义治疗量（含溢出，备用口径）。
HEAL_DEALT_TEAM_KEY = "arena_heal_dealt"
HEAL_NAMED_TEAM_KEY = "arena_heal_named"


class HealTrackingRecoverySystem:
    """透明包装 RecoverySystem：resolve 后记账并派发事件，其余委托。"""

    def __init__(self, inner, context, trigger_system) -> None:
        self._inner = inner
        self._context = context
        self._trigger_system = trigger_system

    def resolve(self, context, request):
        result = self._inner.resolve(context, request)
        self._observe(context, request, result)
        return result

    def _observe(self, context, request, result) -> None:
        actual = getattr(result, "actual_recovery", None)
        if actual is None:
            # RecoveryPreventedResult：治疗被禁疗/阵亡等拦截，不产生溢出。
            return
        requested = int(request.amount)
        if requested <= 0:
            # 框架占位/预检治疗（名义量在执行期才计算，占位效果 amount=0）
            # 不是真实的"受到治疗"，不记账、不派发。
            return
        source_id = request.source_id
        actual = int(actual)
        overflow = max(0, requested - actual)
        if overflow > 0:
            accumulators = context.metadata.setdefault(HEAL_OVERFLOW_KEY, {})
            accumulators[source_id] = (
                accumulators.get(source_id, 0) + overflow
            )
        # 队伍累计治疗量（只增不减，飞熊军等用）：按治疗来源所属队伍记账。
        source_unit = context.units.get(source_id)
        if source_unit is not None:
            team_key = getattr(source_unit, "team_id", None)
            if team_key is not None:
                dealt = context.metadata.setdefault(HEAL_DEALT_TEAM_KEY, {})
                dealt[team_key] = dealt.get(team_key, 0) + actual
                named = context.metadata.setdefault(HEAL_NAMED_TEAM_KEY, {})
                named[team_key] = named.get(team_key, 0) + requested
        if self._trigger_system is None:
            return
        target = context.units.get(request.target_id)
        if target is None:
            return
        source = context.units.get(source_id)
        self._trigger_system.on_unit_healed(
            context,
            source=source,
            target=target,
            requested=requested,
            actual=actual,
            overflow=overflow,
        )

    def __getattr__(self, name):
        return getattr(self._inner, name)


def install_heal_tracking(systems, context, trigger_system):
    """用观察器替换 ``systems.recovery_system``，并重接全部持有者。

    ``BattleSystems`` 构造时多个系统直接持有 RecoverySystem 实例引用；
    除已知清单外，再对 systems 全部属性做一次兜底扫描，引擎接线变化时
    保持覆盖。
    """

    inner = systems.recovery_system
    observer = HealTrackingRecoverySystem(inner, context, trigger_system)
    systems.recovery_system = observer
    holder_names = list(
        getattr(type(systems), "__dataclass_fields__", {}) or []
    )
    for holder_name in holder_names:
        holder = getattr(systems, holder_name, None)
        if holder is None or holder is inner or holder is observer:
            continue
        if not hasattr(holder, "__dict__"):
            continue
        for attr, value in list(vars(holder).items()):
            if value is inner:
                setattr(holder, attr, observer)
    return observer

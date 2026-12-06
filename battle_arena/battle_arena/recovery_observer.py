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

from . import meters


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
        # 累计量记账（v4.59 meters）：溢出/实际/名义三种治疗量，按治疗
        # 来源单位记入只增不减的公共存储（meters.heal_overflow 等）。
        # 治疗转移（v4.88，用户口径 3）：被 heal_transfer（移花接木）转出的
        # 治疗**算转移战法造成的治疗**——账本按转移战法施加者记（如 SP貂蝉）；
        # 持有者保留部分（无转移标记）仍按原治疗来源记。UNIT_HEALED 触发器的
        # source 维持原治疗者（物理来源语义，不受账本归属影响）。
        ledger_id = request.transfer_source_id or source_id
        if overflow > 0:
            meters.record(context, "heal_overflow", ledger_id, overflow)
        meters.record(context, "heal_dealt", ledger_id, actual)
        meters.record(context, "heal_requested", ledger_id, requested)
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

    def _observe_transfer(self, context, request, result) -> None:
        """转移子治疗记账（引擎 ``_transfer_resolved_hook`` 回调）。

        与 ``_observe`` 同一套溢出/实际/名义三账本，但锚点按转移战法
        施加者（``request.transfer_source_id``——移花接木施加者）记；
        不派发 UNIT_HEALED（触发器语义维持现状）。
        """

        actual = getattr(result, "actual_recovery", None)
        if actual is None:
            return
        requested = int(request.amount)
        if requested <= 0:
            return
        ledger_id = request.transfer_source_id or request.source_id
        actual = int(actual)
        overflow = max(0, requested - actual)
        if overflow > 0:
            meters.record(context, "heal_overflow", ledger_id, overflow)
        meters.record(context, "heal_dealt", ledger_id, actual)
        meters.record(context, "heal_requested", ledger_id, requested)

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
    # 治疗转移子治疗（v4.88）：内层递归 resolve 不经本观察器——引擎在
    # 每个转移子请求结算后回调注入的钩子，按转移战法施加者记账
    # （移花接木口径 3：转移治疗算转移战法造成的治疗）。UNIT_HEALED
    # 触发器不派发（转移子治疗的触发语义维持现状，见计划 §3-7）。
    inner._transfer_resolved_hook = observer._observe_transfer
    return observer

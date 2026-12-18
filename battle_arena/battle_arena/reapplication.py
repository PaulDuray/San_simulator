# -*- coding:utf-8 -*-
"""reapplication - 状态重施裁决（v4.62，2026-11-29 用户口径）。

依据《Guide/状态说明/各种状态详细说明.md》，同类状态重复施加的规则：

- **控制状态**（不可叠加、不可刷新）：已持有（**含失效中**——被伪报/威慑
  压制的实例仍算已持有，2026-11-29 用户确认）时再施加一律无效；
- **功能性状态**：先攻 / 遇袭 / 连击 / 必中 / 破阵 / 洞察 / 抵御 / 援护 /
  分担 / 分摊 / 铁索连环同上；免疫按"同一份免疫名单"算同类（名单不同则
  并存，各自拦截）；群攻 / 反击 / 倒戈 / 攻心"不同来源叠加、同来源刷新"
  （现状已符合，不在本模块拦截）；规避默认不可叠加不可刷新，**声明**
  ``stack_mode`` 后按声明叠加；
- **持续性状态**（DOT / 急救 / 休整）：不可叠加、新的覆盖旧的——引擎
  persistent 单实例逻辑已实现，本模块不拦截；
- **属性与数值类**：不同来源叠加、同来源刷新（数值类现状已符合；属性
  由 ``action_executor._apply_attribute_state`` 按"施加者 + 战法 + 属性 +
  模式 + 方向"做同种覆盖）；
- **特殊状态**：保持现状（本模块不拦截）。

战法描述特意声明可叠加（``stack_mode``）或可刷新（``refreshable``）时，
按声明覆盖默认规则（2026-11-29 用户口径"实际效果以战法描述为主"）。

拦截发生在**一切判定之前**（不消耗施加概率掷骰、不过刚毅/洞察，
2026-11-29 用户确认），发布 ``STATE_APPLICATION_REJECTED``
（reason=``REAPPLY_ALREADY_HELD``）供战报提示。
"""

from __future__ import annotations

from sgs_v2.battle_core.effects import ApplyStateEffect
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.effect_result import ApplyStateEffectResult

from .removability import CONTROL_STATE_IDS

# 声明登记表（builder 按 (施加者, 战法, 状态) 写入）：stack_mode / refreshable。
DECLARATIONS_KEY = "arena_reapply_declarations"

REAPPLY_ALREADY_HELD_REASON = "REAPPLY_ALREADY_HELD"
# 护卫来源限制（v5.12 用户口径）：正在给他人当护卫的单位不可被施加护卫
#（防 a/b 互为护卫的转移循环；持有者拒新护卫由 ONCE 集合已覆盖）。
ESCORT_STATE_ID = "escort"
ESCORT_SOURCE_PRESENT_REASON = "ESCORT_SOURCE_PRESENT"

# 控制状态（11 种，清单以 removability.CONTROL_STATE_IDS 为权威）已含：
# stun / silence / disarm / confusion / weakness / healing_ban / taunt /
# false_report / provoke / equipment_disable / capture。
# 功能性"不可叠加、不可刷新"（各种状态详细说明.md 第三节）：
FUNCTIONAL_ONCE_STATE_IDS = frozenset({
    "first_strike",   # 先攻
    "ambush",         # 遇袭
    "combo",          # 连击
    "sure_hit",       # 必中
    "defense_pierce", # 破阵
    "insight",        # 洞察
    "barrier",        # 抵御（不补次数）
    "chain_link",     # 铁索连环
    "damage_share",   # 分担
    "damage_split",   # 分摊
    "escort",         # 护卫（v5.09；功能 ONCE，同援护/分担口径）
    "evasion",        # 规避（默认；声明 stack_mode 后按声明叠加）
})
# 免疫：按"同一份免疫名单"算同类，单独判定（见 _immunity_blocked）。
IMMUNITY_STATE_ID = "immunity"
# 援护：引擎已按"任何来源拒绝"实现（GUARD_ALREADY_PRESENT，含专属战报），
# 保持引擎路径，不在本模块重复拦截。
EXCLUDED_STATE_IDS = frozenset({"guard"})

# 本模块拦截的完整集合。
ONCE_STATE_IDS = (CONTROL_STATE_IDS | FUNCTIONAL_ONCE_STATE_IDS) - EXCLUDED_STATE_IDS


def declaration_for(context, effect: ApplyStateEffect) -> dict:
    """读取该次施加的声明（builder 按（施加者, 战法, 状态）登记）。"""

    table = context.metadata.get(DECLARATIONS_KEY) or {}
    return (
        table.get((effect.source_id, effect.source_skill_id, effect.state_id))
        or {}
    )


def _immunity_blocked(context, effect: ApplyStateEffect) -> bool:
    """免疫：已持有**同一份免疫名单**的实例时判定为同类（无效）。"""

    incoming = frozenset(
        getattr(effect.runtime_params, "immune_states", ()) or ()
    )
    for item in context.states.find(
        owner_id=effect.owner_id, state_id=IMMUNITY_STATE_ID
    ):
        held = frozenset(
            getattr(item.runtime_params, "immune_states", ()) or ()
        )
        if held == incoming:
            return True
    return False


def immunity_blocked_by(context, owner_id: str, immune_states) -> bool:
    """无 effect 参数版本（JSON 路径在构建 effect 前判定用）。"""

    incoming = frozenset(immune_states or ())
    if not incoming:
        return False
    for item in context.states.find(
        owner_id=owner_id, state_id=IMMUNITY_STATE_ID
    ):
        held = frozenset(
            getattr(item.runtime_params, "immune_states", ()) or ()
        )
        if held == incoming:
            return True
    return False


def _escort_source_instance(context, owner_id: str):
    """escort 来源限制（v5.12 用户口径）：正在给他人当护卫——是任意
    护卫实例（与 ONCE 同口径，含失效中）的护卫来源——的单位不可被
    施加护卫。返回拦截依据的实例（None = 放行）。"""

    for instance in context.states.find(state_id=ESCORT_STATE_ID):
        params = instance.runtime_params
        protector_id = getattr(params, "protector_id", None)
        if protector_id == "__applier__":
            protector_id = instance.source_id or ""
        if protector_id and protector_id == owner_id:
            return instance
    return None


def _escort_source_rejected(context, *, owner_id, source_id, source_skill_id):
    """escort 来源限制的公共拒绝段：命中则发布 STATE_APPLICATION_REJECTED
    （reason=``ESCORT_SOURCE_PRESENT``）并返回 True。"""

    blocking = _escort_source_instance(context, owner_id)
    if blocking is None:
        return False
    context.event_bus.publish(
        event_type=EventType.STATE_APPLICATION_REJECTED,
        phase=context.current_phase,
        round_no=context.current_round,
        actor_id=source_id,
        target_id=owner_id,
        payload={
            "state_id": ESCORT_STATE_ID,
            "source_skill_id": source_skill_id,
            "reason": ESCORT_SOURCE_PRESENT_REASON,
            "reason_state_instance_id": blocking.instance_id,
        },
    )
    return True


def reapply_blocked(
    context,
    *,
    state_id: str,
    owner_id: str,
    source_id: str | None,
    source_skill_id: str | None,
) -> bool:
    """该次施加是否因"已持有（含失效中）"被判定无效。

    判定无效时在此发布 ``STATE_APPLICATION_REJECTED``
    （reason=``REAPPLY_ALREADY_HELD``）供战报提示。供两处调用：
    EffectExecutor 包装（引擎原生 / 转移 / 复制 / 散布等一切经 executor
    的施加）与 ``action_executor._execute_state``（JSON 动作的逐目标
    判定，须在施加概率掷骰与同来源刷新之前）。
    """

    if state_id not in ONCE_STATE_IDS and state_id != IMMUNITY_STATE_ID:
        return False
    table = context.metadata.get(DECLARATIONS_KEY) or {}
    declaration = table.get((source_id, source_skill_id, state_id)) or {}
    if (
        declaration.get("stack_mode") in ("accumulate", "instance")
        or declaration.get("refreshable")
    ):
        # 战法描述特意声明可叠加 / 可刷新：按声明（覆盖默认规则）。
        return False
    existing = context.states.find(owner_id=owner_id, state_id=state_id)
    if not existing:
        if state_id == ESCORT_STATE_ID:
            # v5.12：未持有护卫，但目标正在给他人当护卫（护卫来源身份）
            # ——同样拒绝（已持有优先走下方 REAPPLY_ALREADY_HELD）。
            return _escort_source_rejected(
                context,
                owner_id=owner_id,
                source_id=source_id,
                source_skill_id=source_skill_id,
            )
        return False
    if state_id == IMMUNITY_STATE_ID:
        # 免疫按"同一份免疫名单"算同类；名单不同则并存。本函数没有新申请
        # 的名单参数（JSON 路径在构建 effect 前判定），交由带参数的
        # ``check_reapply`` / 调用方处理；这里对免疫放行。
        return False
    context.event_bus.publish(
        event_type=EventType.STATE_APPLICATION_REJECTED,
        phase=context.current_phase,
        round_no=context.current_round,
        actor_id=source_id,
        target_id=owner_id,
        payload={
            "state_id": state_id,
            "source_skill_id": source_skill_id,
            "reason": REAPPLY_ALREADY_HELD_REASON,
            "reason_state_instance_id": existing[-1].instance_id,
        },
    )
    return True


def check_reapply(context, effect: ApplyStateEffect):
    """返回 None = 放行；否则返回"未落地"的执行结果（已发布拒绝事件）。"""

    state_id = effect.state_id
    if state_id not in ONCE_STATE_IDS and state_id != IMMUNITY_STATE_ID:
        return None
    declaration = declaration_for(context, effect)
    if (
        declaration.get("stack_mode") in ("accumulate", "instance")
        or declaration.get("refreshable")
    ):
        # 战法描述特意声明可叠加 / 可刷新：按声明（覆盖默认规则）。
        return None
    existing = context.states.find(
        owner_id=effect.owner_id, state_id=state_id
    )
    if not existing:
        if state_id == ESCORT_STATE_ID and _escort_source_rejected(
            context,
            owner_id=effect.owner_id,
            source_id=effect.source_id,
            source_skill_id=effect.source_skill_id,
        ):
            return ApplyStateEffectResult(effect=effect, state_instance=None)
        return None
    if state_id == IMMUNITY_STATE_ID and not _immunity_blocked(context, effect):
        return None
    context.event_bus.publish(
        event_type=EventType.STATE_APPLICATION_REJECTED,
        phase=context.current_phase,
        round_no=context.current_round,
        actor_id=effect.source_id,
        target_id=effect.owner_id,
        payload={
            "state_id": state_id,
            "source_skill_id": effect.source_skill_id,
            "reason": REAPPLY_ALREADY_HELD_REASON,
            "reason_state_instance_id": existing[-1].instance_id,
        },
    )
    return ApplyStateEffectResult(effect=effect, state_instance=None)


def install_reapplication_gate(systems, context) -> None:
    """包装 EffectExecutor：ONCE 状态已持有（含失效中）时施加无效。

    安装在概率闸门与刚毅判定之前（包装层最外圈），不消耗任何随机数。
    """

    executor = systems.effect_executor
    if getattr(executor, "_arena_reapply_gate", False):
        return

    original_execute = executor.execute

    def gated_execute(ctx, effect):
        if isinstance(effect, ApplyStateEffect):
            blocked = check_reapply(ctx, effect)
            if blocked is not None:
                return blocked
        return original_execute(ctx, effect)

    executor.execute = gated_execute  # type: ignore[method-assign]
    executor._arena_reapply_gate = True

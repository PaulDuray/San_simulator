# -*- coding:utf-8 -*-
"""pre_battle_actions - 被动 / 指挥的战前静态效果走统一执行路径（v4.81）。

引擎战前阶段（``pre_battle_scheduler``）对 PASSIVE / COMMAND 直接调用
``SkillResolver.resolve`` 并执行返回的 Effect。v4.81 起注册进引擎的运行时
只带载体定义（0 治疗占位），本模块包装 resolver：resolve 成功后改由
``ActionExecutor`` 执行计划里翻译出的动作，并给引擎返回空效果列表——
发动判定、候选预检与目标选择的随机数序列与原引擎路径完全一致。

自定义 TROOP / FORMATION 不经过这里：引擎准入走 installer 回调
（``special_skills._install_pre_battle`` → ``execute_pre_battle``），
由调度器的 ``_execute_plan`` 统一结算。
"""

from __future__ import annotations

from dataclasses import replace

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.pre_battle_scheduler import (  # noqa: E402
    _publish_pre_battle_activation_note,
)
from sgs_v2.battle_core.skill_definition import SkillType  # noqa: E402
from sgs_v2.battle_core.skill_resolver import (  # noqa: E402
    SkillResolutionStatus,
)

from .activation_rules import (  # noqa: E402
    ACTIVATION_CHANCE_MODIFIERS_KEY,
)
from .chance import unit_chance  # noqa: E402

EFFECT_PLANS_KEY = "arena_effect_plans"


def install_pre_battle_action_gate(systems, context) -> None:
    """包装 SkillResolver：被动 / 指挥的静态效果由动作执行器结算。

    只接管“计划里含简写翻译内容（``plan.lowered``）”的运行时；纯动作 /
    纯触发器型维持引擎原路径（注册的定义本身就是载体占位，行为不变）。
    """

    resolver = systems.skill_resolver
    if getattr(resolver, "_arena_pre_battle_action_gate", False):
        return

    original_resolve = resolver.resolve

    def gated_resolve(*args, **kwargs):
        if len(args) < 2:
            return original_resolve(*args, **kwargs)
        ctx, runtime = args[0], args[1]
        definition = runtime.definition
        if definition.skill_type not in (SkillType.PASSIVE, SkillType.COMMAND):
            return original_resolve(*args, **kwargs)
        if runtime.skill_slot is None:
            return original_resolve(*args, **kwargs)

        key = (
            f"{runtime.owner_id}:{int(runtime.skill_slot)}:"
            f"{definition.skill_id}"
        )
        plan = (ctx.metadata.get(EFFECT_PLANS_KEY) or {}).get(key)
        if plan is None or not getattr(plan, "lowered", False):
            return original_resolve(*args, **kwargs)

        # 战法自身发动率的 scaling / cap / floor（v4.61）：战前 / 指挥 / 被动
        # 的发动判定在引擎 SkillResolver 内按 definition.activation_chance
        # 掷骰，这里按持有者实时属性改写后再交给引擎。
        effective_definition = definition
        modifiers = (ctx.metadata.get(ACTIVATION_CHANCE_MODIFIERS_KEY) or {}).get(
            definition.skill_id
        )
        if modifiers is not None and (
            modifiers.get("scaling") is not None
            or modifiers.get("cap") is not None
            or modifiers.get("floor") is not None
        ):
            effective_definition = replace(
                effective_definition,
                activation_chance=unit_chance(
                    ctx,
                    ctx.get_unit(runtime.owner_id),
                    effective_definition.activation_chance,
                    modifiers.get("scaling"),
                    floor=modifiers.get("floor"),
                    cap=modifiers.get("cap"),
                ),
            )

        result = original_resolve(
            ctx,
            replace(runtime, definition=effective_definition),
            *args[2:],
            **kwargs,
        )
        if result.status is not SkillResolutionStatus.RESOLVED:
            return result

        actor = ctx.get_unit(runtime.owner_id)
        action_executor = getattr(systems, "action_executor", None)
        if actor is None or action_executor is None:
            return result

        # 战报发动行与引擎同款、在效果之前；返回空效果后引擎不会再发一条。
        _publish_pre_battle_activation_note(ctx, runtime)
        trigger_target = None
        if result.target_ids:
            trigger_target = ctx.get_unit(result.target_ids[0])
        action_executor.execute(
            plan.lowered_actions,
            actor=actor,
            source_skill_id=plan.skill_id,
            source_skill_slot=runtime.skill_slot,
            source_skill_type=definition.skill_type.value,
            trigger_target=trigger_target,
        )
        if plan.dispel is not None or plan.cleanse is not None:
            from .active_skills import _apply_plan_purge

            _apply_plan_purge(
                ctx,
                systems,
                plan,
                result.target_ids,
                definition.skill_type.value,
            )
        # 返回结果保持引擎原样（效果是载体占位 0 治疗，引擎执行它不会产生
        # 可见效果，也不会再发一条发动提示——空效果列表违反引擎的
        # “RESOLVED 必须带效果”约束）。
        return result

    resolver.resolve = gated_resolve  # type: ignore[method-assign]
    resolver._arena_pre_battle_action_gate = True

# -*- coding:utf-8 -*-
"""通用 uses（状态生效次数，v4.82）：任意状态可写 ``uses: N``。

语义（用户 2026-12-05 口径）：该状态实例的效果每"确实作用于一次结算 /
判定"扣 1，扣尽后状态移除。本期实装消费点：

- **增减伤族**——``arena_outgoing_*`` / ``arena_final_up`` / ``arena_final_down``
  在持有者**造成伤害**结算后扣；``arena_incoming_*`` / ``arena_final_incoming_*``
  在持有者**受到匹配类型伤害**结算后扣（``damage_type`` 不匹配不扣，与
  ``damage_rules.state_rates`` 的过滤口径一致）；
- **会心 / 奇谋**——持有者每次造成伤害（一次判定机会）扣 1，无论该次
  是否触发会心。

抵御（barrier）/ 警戒（vigilance）维持引擎 ``remaining_uses`` 通道，本模块
不介入（解析层两条都放行）。未实装消费点的状态族写 ``uses`` 在解析层报错
（不留死键）。

账本挂 ``metadata["arena_state_uses"]``，key = (owner_id, state_id,
source_skill_id)：同来源同状态只会有一份实例（v4.62 同来源=刷新），重施
时本模块在施加点覆盖账本 = 按最新施加值重置（不叠加剩余次数）。施加被
刚毅 / 免疫拒绝时账本可能残留一个无害的孤儿 key——消费扫描按"现存实例"
查账本，实例不存在就扫不到；同 key 再施加成功时自然覆盖。

消费挂点：引擎 ``DAMAGE_DEALT`` 事件（每笔伤害结算后同步发布；抵御挡下
的 0 伤也发布 ``barrier_zero``——算一次攻击机会，照扣）。耗尽移除走
``state_lifecycle_system.remove``（``remove_state`` 动作同款通道，会发
``STATE_REMOVED``；不走移除协调器的许可判定——次数耗尽是消耗，不是驱散，
不应被 ``removable: false`` 拦截）。

近似口径（留注释，测试若暴露再细化）：``state_rates`` 的
``requirement``（normal_attack / inherit_skill）过滤未在消费扫描里复刻——
带 requirement 的实例在不适用的伤害里也会被扣次数。当前库内无
requirement + uses 组合，无实际影响。
"""

from __future__ import annotations

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.events import EventType  # noqa: E402

STATE_USES_KEY = "arena_state_uses"

# track_damage_taken 原语（v4.82 击其惰归）的累计账本键：
# (owner_id, state_id, source_skill_id) -> 实际损兵累计。
TRACKED_DAMAGE_KEY = "arena_tracked_damage"

# 已实装消费点的状态（解析层放行集合 = 下表 ∪ {barrier, vigilance}）。
USES_ON_DAMAGE_DEALT = frozenset({
    # 造成侧增减伤 + 最终造成
    "arena_outgoing_up", "arena_outgoing_down",
    "arena_final_up", "arena_final_down",
    # 会心 / 奇谋：一次伤害 = 一次判定机会
    "critical", "strategy_critical",
})
USES_ON_DAMAGE_RECEIVED = frozenset({
    # 受到侧增减伤 + 最终受到（按 damage_type 匹配扣）
    "arena_incoming_up", "arena_incoming_down",
    "arena_final_incoming_up", "arena_final_incoming_down",
})
USES_CONSUMED_STATE_IDS = USES_ON_DAMAGE_DEALT | USES_ON_DAMAGE_RECEIVED
USES_ALLOWED_STATE_IDS = USES_CONSUMED_STATE_IDS | {"barrier", "vigilance"}


def register_state_uses(context, owner_id: str, state_id: str,
                        source_skill_id: str | None, uses: int) -> None:
    """施加点登记（覆盖式）：重施 = 按最新值重置。"""
    ledger = (context.metadata or {}).get(STATE_USES_KEY)
    if ledger is None:
        ledger = {}
        context.metadata[STATE_USES_KEY] = ledger
    ledger[(owner_id, state_id, source_skill_id)] = int(uses)


def _remaining_uses(context, instance) -> int | None:
    ledger = (context.metadata or {}).get(STATE_USES_KEY) or {}
    return ledger.get((instance.owner_id, instance.state_id,
                       instance.source_skill_id))


def _damage_type_matches(params, damage_type: str | None) -> bool:
    """incoming 族的类型过滤：实例限定类型且与本次伤害不一致时不扣。"""
    declared = getattr(params, "damage_type", None)
    if declared is None:
        return True
    declared_value = getattr(declared, "value", declared)
    return str(declared_value).upper() == str(damage_type or "").upper()


def consume_state_uses(context, systems, owner_id: str, family: frozenset,
                       damage_type: str | None = None) -> list:
    """对 owner 的指定族实例扣一次；返回因耗尽被移除的实例。"""

    ledger = (context.metadata or {}).get(STATE_USES_KEY) or {}
    if not ledger:
        return []
    removed = []
    lifecycle = getattr(systems, "state_lifecycle_system", None)
    for state_id in sorted(family):
        for instance in list(context.states.find(owner_id=owner_id,
                                                 state_id=state_id)):
            key = (instance.owner_id, instance.state_id,
                   instance.source_skill_id)
            if key not in ledger:
                continue  # 没写 uses（或残留孤儿 key 对不上现存实例）
            if family is USES_ON_DAMAGE_RECEIVED and not _damage_type_matches(
                instance.runtime_params, damage_type
            ):
                continue
            left = ledger[key] - 1
            if left > 0:
                ledger[key] = left
                continue
            ledger.pop(key, None)
            if lifecycle is not None:
                lifecycle.remove(context, instance.instance_id)
            removed.append(instance)
    return removed


def install_state_uses_gate(systems, context) -> None:
    """订阅 DAMAGE_DEALT：造成侧与受到侧各扣各的。"""

    bus = context.event_bus
    if (context.metadata or {}).get(f"{STATE_USES_KEY}:installed"):
        return
    context.metadata[f"{STATE_USES_KEY}:installed"] = True

    def _on_damage_dealt(event) -> None:
        payload = event.payload or {}
        damage_type = payload.get("damage_type")
        actor_id = event.actor_id
        if actor_id:
            consume_state_uses(
                context, systems, actor_id, USES_ON_DAMAGE_DEALT, damage_type
            )
        target_id = event.target_id
        if target_id:
            consume_state_uses(
                context, systems, target_id, USES_ON_DAMAGE_RECEIVED,
                damage_type,
            )

    bus.subscribe(EventType.DAMAGE_DEALT, _on_damage_dealt)


def install_tracked_damage_gate(systems, context) -> None:
    """track_damage_taken 账本维护（v4.82）：施加 / 刷新时清零重记。

    订阅 STATE_APPLIED 与 STATE_REFRESHED——新实例与同来源刷新都把该
    (owner, state, 来源战法) 的累计清零；累计发生在框架受击派发处
    （skill_trigger_system.on_damage_dealt）。
    """

    bus = context.event_bus
    if (context.metadata or {}).get(f"{TRACKED_DAMAGE_KEY}:installed"):
        return
    context.metadata[f"{TRACKED_DAMAGE_KEY}:installed"] = True

    def _reset(event) -> None:
        payload = event.payload or {}
        ledger = (context.metadata or {}).get(TRACKED_DAMAGE_KEY)
        if ledger is None:
            ledger = {}
            context.metadata[TRACKED_DAMAGE_KEY] = ledger
        ledger.pop(
            (
                payload.get("owner_id"), payload.get("state_id"),
                payload.get("source_skill_id"),
            ),
            None,
        )

    bus.subscribe(EventType.STATE_APPLIED, _reset)
    bus.subscribe(EventType.STATE_REFRESHED, _reset)

# -*- coding:utf-8 -*-
"""meters - 累计量与每战法进度账本（v4.59，2026-11-28 用户口径）。

**累计量（meter）**：只增不减的公共存储，任何战法都不得清零它。按
「贡献者单位」记账；`state_applied` 记在**施加战法的拥有者**头上（通过
施加战法槽位 + 战法 ID 反查拥有者——执行者被 `actor_override` /
`use_source_as_actor` 改写时仍归属拥有者）。

| meter | 记什么 | 贡献者 |
|---|---|---|
| heal_overflow | 溢出治疗量（名义 − 实际，下限 0） | 治疗来源 |
| heal_dealt | 实际治疗量 | 治疗来源 |
| heal_requested | 名义治疗量 | 治疗来源 |
| damage_dealt | 造成伤害量（实际扣兵，兵力不足以扣完为准） | 伤害来源 |
| damage_taken | 受到伤害量 | 受击者 |
| damage_dealt_count | 造成伤害次数 | 伤害来源 |
| damage_taken_count | 受到伤害次数 | 受击者 |
| state_applied | 状态施加次数（成功落地或刷新都算；被拦截不计） | 施加战法拥有者 |

**即时量**（v4.70，2026-11-30 用户口径）：``troops_lost`` = 当前已损失兵力
（兵力上限 − 当前兵力，阵亡按全额）。它不是账本——每次读取即时计算，不
走进度账本、不能 ``consume``（已损失兵力会随治疗回落，账本的"只增不减"
前提不成立）。写法与其它累计量相同（``coefficient_bonus.meter``）。

**进度账本**：每个伤害动作（拥有者 + 战法槽位 + 动作序号 + meter + 口径
+ 过滤条件）独立一本，记录「已消费到的读数」。`coefficient_bonus.consume`
触发时本次加成 = 当前读数 − 账本读数（下限 0），并把账本推进到**触发前**
读数——多个战法共用同一累计量互不干扰，镜像对局各算各的。

存储（context.metadata）：
- ``METERS_KEY``：``{meter: {unit_id: 值}}``
- ``PROGRESS_KEY``：``{账本键: 读数}``
"""

from __future__ import annotations

METERS_KEY = "arena_meters"
PROGRESS_KEY = "arena_bonus_progress"

# 累计量取值（coefficient_bonus.meter 允许的名字）。
METER_NAMES = (
    "heal_overflow",
    "heal_dealt",
    "heal_requested",
    "damage_dealt",
    "damage_taken",
    "damage_dealt_count",
    "damage_taken_count",
    "state_applied",
    "troops_lost",
)

# 即时量：不记账、不走进度账本（见模块说明）。
LIVE_METERS = frozenset({"troops_lost"})

# 次数类累计量（记账 amount 固定 1）。
_COUNT_METERS = frozenset(
    {"damage_dealt_count", "damage_taken_count", "state_applied"}
)

_STATE_METERS = frozenset({"state_applied"})


def _store(context) -> dict:
    return context.metadata.setdefault(METERS_KEY, {})


def record(context, meter: str, unit_id: str, amount: float = 1.0) -> None:
    """向累计量记账（只增不减）。次数类累计量忽略 amount、固定 +1。"""

    if meter in LIVE_METERS:
        raise ValueError(f"live meter is not recorded: {meter}")
    if meter not in METER_NAMES:
        raise ValueError(f"unknown meter: {meter}")
    entry = _store(context).setdefault(meter, {})
    if meter in _COUNT_METERS:
        entry[unit_id] = entry.get(unit_id, 0.0) + 1.0
    else:
        entry[unit_id] = entry.get(unit_id, 0.0) + float(amount)


def record_state_applied(
    context,
    *,
    state_id: str,
    source_unit_id: str | None,
    source_skill_id: str | None,
    source_skill_slot,
) -> None:
    """状态施加/刷新成功落地后记账：归属施加战法的拥有者。

    state_applied 按（拥有者, 状态, 施加战法）分维度存储，读取时才能
    做「只数本战法施加的」来源判定。
    """

    owner_id = None
    skill_id = str(source_skill_id) if source_skill_id else None
    if skill_id:
        owner_id = resolve_skill_owner(
            context,
            unit_id=source_unit_id,
            skill_id=skill_id,
            skill_slot=source_skill_slot,
        )
    if owner_id is None:
        # 无战法来源（缘分/装备等）：记在来源单位头上，战法维度记 "-"。
        owner_id = source_unit_id
        skill_id = skill_id or "-"
    if owner_id is None:
        return
    entry = _store(context).setdefault("state_applied", {})
    key = f"{owner_id}|{state_id}|{skill_id}"
    entry[key] = entry.get(key, 0.0) + 1.0


def resolve_skill_owner(context, *, unit_id, skill_id, skill_slot):
    """反查「（单位, 槽位) 上的战法」的拥有者；对不上再在同队伍按战法
    ID 回退定位（执行者被 actor_override 改写的场景）。找不到返回 None。
    """

    if not skill_id or not unit_id:
        return None
    skill_id = str(skill_id)
    slot_raw = skill_slot
    slots = (slot_raw, 0, 1, 2) if slot_raw is not None else (0, 1, 2)
    # 先按给定（单位, 槽位）核对。
    if slot_raw is not None:
        candidate = _slot_skill(context, unit_id, slot_raw)
        if candidate == skill_id:
            return unit_id
    unit = context.units.get(unit_id)
    if unit is None:
        return None
    team_id = getattr(unit, "team_id", None)
    if not team_id:
        return None
    for other in context.units.values():
        if getattr(other, "team_id", None) != team_id:
            continue
        for slot_value in (0, 1, 2):
            if _slot_skill(context, other.unit_id, slot_value) == skill_id:
                return other.unit_id
    return None


def _slot_skill(context, unit_id, slot_value) -> str | None:
    try:
        from sgs_v2.battle_core.skill_runtime import SkillSlot

        slot = SkillSlot(int(slot_value))
    except (TypeError, ValueError):
        return None
    runtime = context.skill_runtimes.get(unit_id, slot)
    if runtime is None:
        return None
    return runtime.definition.skill_id


def lost_troops_of(unit) -> float:
    """单位的当前已损失兵力 = 兵力上限 − 当前兵力（下限 0）。"""

    if unit is None:
        return 0.0
    max_troops = float(getattr(unit, "max_troops", 0.0) or 0.0)
    troops = float(getattr(unit, "troops", 0.0) or 0.0)
    return max(0.0, max_troops - troops)


def _live_reading(context, meter: str, scope: str, unit_id: str) -> float:
    """即时量读数：UNIT = 该单位；TEAM = 该单位所在队伍全体之和（含已阵亡）。"""

    unit = context.units.get(unit_id)
    if unit is None:
        return 0.0
    if meter == "troops_lost":
        if scope != "TEAM":
            return lost_troops_of(unit)
        team_id = getattr(unit, "team_id", None)
        return sum(
            lost_troops_of(member)
            for member in context.units.values()
            if getattr(member, "team_id", None) == team_id
        )
    raise ValueError(f"unknown live meter: {meter}")


def reading(
    context,
    meter: str,
    scope: str,
    actor_unit_id: str,
    *,
    state_id: str | None = None,
    source_skill_filter: str | None = None,
) -> float:
    """按口径读累计量当前读数。TEAM = 执行者所在队伍全体之和（含已阵亡）。

    ``state_applied``：按（拥有者, 状态, 施加战法）维度过滤——``state_id``
    必填；``source_skill_filter`` 传战法 ID 只数该战法施加的，None 不限。
    即时量（``LIVE_METERS``）不走存储，直接按单位现状计算。
    """

    if meter in LIVE_METERS:
        return _live_reading(context, meter, scope, actor_unit_id)
    entries = _store(context).get(meter) or {}
    if meter == "state_applied":
        state_part = f"|{state_id}|"
        skill_suffix = (
            f"|{source_skill_filter}" if source_skill_filter else None
        )

        def _match(entry_key: str, owner_id: str) -> bool:
            if state_part not in entry_key:
                return False
            if not entry_key.startswith(f"{owner_id}|"):
                return False
            return skill_suffix is None or entry_key.endswith(skill_suffix)

        if scope == "TEAM":
            unit = context.units.get(actor_unit_id)
            team_id = getattr(unit, "team_id", None)
            if not team_id:
                return 0.0
            total = 0.0
            for entry_key, value in entries.items():
                owner_id = entry_key.split("|", 1)[0]
                member = context.units.get(owner_id)
                if (
                    member is not None
                    and getattr(member, "team_id", None) == team_id
                    and _match(entry_key, owner_id)
                ):
                    total += float(value or 0.0)
            return total
        total = 0.0
        for entry_key, value in entries.items():
            if _match(entry_key, actor_unit_id):
                total += float(value or 0.0)
        return total
    if scope == "TEAM":
        unit = context.units.get(actor_unit_id)
        team_id = getattr(unit, "team_id", None)
        if not team_id:
            return 0.0
        total = 0.0
        for member_id, value in entries.items():
            member = context.units.get(member_id)
            if member is not None and getattr(member, "team_id", None) == team_id:
                total += float(value or 0.0)
        return total
    return float(entries.get(actor_unit_id, 0.0) or 0.0)


def ledger_key(
    owner_id: str,
    skill_slot,
    action_index: int,
    meter: str,
    scope: str,
    state_id: str | None = None,
    source_skill: str = "SELF",
) -> str:
    return "|".join(
        (
            str(owner_id),
            str(skill_slot),
            str(action_index),
            meter,
            scope,
            state_id or "",
            source_skill,
        )
    )


def progress(context, key: str, reading_value: float) -> float:
    """本次可用的加成进度 = 当前读数 − 账本读数（下限 0）。"""

    ledger = context.metadata.setdefault(PROGRESS_KEY, {})
    return max(0.0, float(reading_value) - float(ledger.get(key, 0.0) or 0.0))


def consume(context, key: str, reading_value: float) -> None:
    """触发后把账本推进到触发前读数。"""

    ledger = context.metadata.setdefault(PROGRESS_KEY, {})
    ledger[key] = float(reading_value)


def bonus_progress(context, meter: str, key: str, reading_value: float) -> float:
    """``coefficient_bonus`` 可用的加成进度。

    即时量（``LIVE_METERS``）直接取当前读数（无账本）；账本量 = 当前读数 −
    本动作账本读数（下限 0）。
    """

    if meter in LIVE_METERS:
        return max(0.0, float(reading_value))
    return progress(context, key, reading_value)


def install(context) -> None:
    """安装累计量记账订阅（伤害事件；治疗与状态施加由各自入口记账）。"""

    from sgs_v2.battle_core.events import EventType

    def _on_damage(event) -> None:
        payload = event.payload or {}
        if payload.get("sourceless"):
            # 无来源传递伤害（v4.79 铁索）：不记累计量账本（口径 2026-12-04），
            # 与"受到伤害时触发器不派发"保持一致；战报总结不受影响。
            return
        # 被规避的伤害不发布 DAMAGE_DEALT（发布的是 DAMAGE_PREVENTED），
        # 天然满足「被规避不记」；被抵御（含伤害降为 0）会照常发布，计入。
        damage = payload.get("damage")
        actor_id = event.actor_id
        target_id = event.target_id
        if actor_id:
            record(context, "damage_dealt", actor_id, float(damage or 0.0))
            record(context, "damage_dealt_count", actor_id, 1.0)
        if target_id:
            record(context, "damage_taken", target_id, float(damage or 0.0))
            record(context, "damage_taken_count", target_id, 1.0)

    def _on_state_applied(event) -> None:
        payload = event.payload or {}
        record_state_applied(
            context,
            state_id=str(payload.get("state_id") or ""),
            source_unit_id=payload.get("source_id"),
            source_skill_id=payload.get("source_skill_id"),
            source_skill_slot=payload.get("source_skill_slot"),
        )

    context.event_bus.subscribe(EventType.DAMAGE_DEALT, _on_damage)
    context.event_bus.subscribe(EventType.STATE_APPLIED, _on_state_applied)
    context.event_bus.subscribe(EventType.STATE_REFRESHED, _on_state_applied)

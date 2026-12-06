# -*- coding:utf-8 -*-
"""report_simple - 简略战报渲染器（v4.89，用户口径）。

与详版 `render_report` 同源（事件流 + 战法释放记录按 sequence 排序），
按「战法块聚合 + 散形状合并 + 未识别回退原行」生成简略文本：

- 战法块（`X 发动了【Y】` 触发头 / `X 发动【Y】` 主动施放头）内的：
  治疗 / flat 属性修饰按目标累计（无治疗的同量 flat 合并目标；治疗与
  属性同目标用「且」连接一行）；percent 属性修饰每目标一行（率 + 变化
  后值）；状态施加按（状态集合 × 目标组）合并（免疫带中文明细）；
  技能伤害按目标累计。
- 散形状：普通攻击两行并一行；状态移除 + 紧随属性修饰合并；
  状态转移三连（转出 + 双侧属性）合并。
- 隐藏：阶段行 / 开始·结束行动 / 行动顺序 / 战斗开始行（信息并入页面
  结构）；回合头 `—— 第 N 回合 ——` 与回合结束行保留（前端分页锚点）。
- 兜底：未识别的事件行按详版原样输出（简版宁多勿漏）。
"""

from __future__ import annotations

import re

from sgs_v2.battle_core.events import EventType

from .report import (
    _skill_names,
    _state_text,
    _unit_name,
    format_cast,
    format_event,
)

_CAST_HEAD_RE = re.compile(r"^(\S+) 发动了【(.+?)】$")
_APTITUDE_RE = re.compile(r"^(\S+) 以(.+?)出战（适性 (\S+)）：(.+)$")
_ATTR_PAIR_RE = re.compile(r"([\u4e00-\u9fa5]+) ([\d.]+)→([\d.]+)")


def _fmt_num(value: float) -> str:
    text = f"{value:.1f}"
    if text.endswith(".0"):
        return str(int(value))
    return text


def _attr_label(attribute: str) -> str:
    return {
        "attack": "武力", "defense": "统率",
        "speed": "速度", "intelligence": "智力",
    }.get(str(attribute).lower(), str(attribute))


def _pct_of(before: float, after: float) -> float:
    if not before:
        return 0.0
    return (after - before) / before


def _targets_text(context, target_ids) -> str:
    return "、".join(_unit_name(context, t) for t in target_ids)


def _attr_summary_after(changes) -> str:
    """percent 形态的「：武力x、统率y…」后缀（变化后值）。"""

    return "、".join(
        f"{_attr_label(item.get('attribute', ''))}"
        f"{_fmt_num(float(item.get('after', 0)))}"
        for item in changes
    )


def _rate_key(changes, rate: float | None = None) -> tuple[float, bool] | None:
    """多条属性变化的统一 (率, 方向)；率不一致返回 None。

    rate 非空时优先采用（runtime_params.amount——percent 落地值有
    舍入，delta/before 反推会抖动）。
    """

    if not changes:
        return None
    deltas = [float(c.get("delta", 0) or 0) for c in changes]
    up = (rate if rate is not None else deltas[0]) >= 0
    if not all((d >= 0) == up for d in deltas):
        return None
    if rate is not None:
        return (rate, up)
    rates = [_pct_of(float(c.get("before", 0)), float(c.get("after", 0)))
             for c in changes]
    lo, hi = min(rates), max(rates)
    if hi - lo > 0.002:
        return None
    return (sum(rates) / len(rates), up)


def _rate_desc(rate: float, up: bool, changes) -> str:
    pct = _fmt_num(round(abs(rate) * 100, 1))
    direction = "上升" if up else "下降"
    if len(changes) >= 4:
        return f"全属性{direction}{pct}%"
    labels = "、".join(
        _attr_label(c.get("attribute", "")) for c in changes
    )
    return f"{labels}{direction}{pct}%"


def _immune_detail(payload: dict, context) -> str | None:
    params = payload.get("runtime_params") or {}
    raw = params.get("immune_states")
    if not raw:
        return None
    return "、".join(_state_text(state, context) for state in raw)


class _Block:
    """战法块聚合器。"""

    def __init__(self, head: str) -> None:
        self.head = head
        # (actor_id, target_id) -> 治疗量；heal_order 记目标首现序
        self.heals: dict[tuple[str, str], int] = {}
        self.heal_order: list[str] = []
        # flat：attribute -> target -> 累计增量
        self.flat: dict[str, dict[str, float]] = {}
        # percent：target -> (率, changes)（跨事件合并同目标的多次施加）
        self.percent_groups: dict[str, tuple[float | None, list]] = {}
        # (target_id, 状态名) 保序收集
        self.state_items: list[tuple[str, str]] = []
        # 技能伤害 (actor, target) -> 累计
        self.damages: dict[tuple[str, str], int] = {}
        self.damage_order: list[tuple[str, str]] = []

    def add_heal(self, actor_id: str, target_id: str, amount: int) -> None:
        key = (actor_id, target_id)
        if key not in self.heals:
            self.heal_order.append(target_id)
        self.heals[key] = self.heals.get(key, 0) + int(amount)

    def add_flat(self, target_id: str, changes) -> None:
        for item in changes:
            attr = str(item.get("attribute", "")).lower()
            delta = float(item.get("delta", 0) or 0)
            bucket = self.flat.setdefault(attr, {})
            bucket[target_id] = bucket.get(target_id, 0.0) + delta

    def add_percent(self, target_id: str, changes, rate: float | None) -> None:
        if target_id in self.percent_groups:
            _, bucket = self.percent_groups[target_id]
            bucket.extend(changes)
            return
        self.percent_groups[target_id] = (rate, list(changes))

    def add_state(self, context, target_id: str, state_id: str,
                  payload: dict) -> None:
        name = _state_text(state_id, context)
        if state_id == "immunity":
            detail = _immune_detail(payload, context)
            if detail:
                name = f"{name}（{detail}）"
        for existing_target, existing_name in self.state_items:
            if existing_target == target_id and existing_name == name:
                return
        self.state_items.append((target_id, name))

    def add_damage(self, actor_id: str, target_id: str, amount: int) -> None:
        key = (actor_id, target_id)
        if key not in self.damages:
            self.damage_order.append(key)
        self.damages[key] = self.damages.get(key, 0) + int(amount)

    # ---- 输出 ----

    def flush(self, context) -> list[str]:
        lines: list[str] = [self.head]
        # 1) 治疗 + flat 属性（同目标「且」连接）
        flat_by_target: dict[str, list[tuple[str, float]]] = {}
        for attr, bucket in self.flat.items():
            for target_id, delta in bucket.items():
                flat_by_target.setdefault(target_id, []).append((attr, delta))
        for target_id in self.heal_order:
            parts: list[str] = []
            totals = [
                (actor_id, total)
                for (actor_id, t), total in self.heals.items()
                if t == target_id
            ]
            if totals:
                actor_name = _unit_name(context, totals[-1][0])
                total = sum(v for _, v in totals)
                parts.append(
                    f"{actor_name} 为 {_unit_name(context, target_id)} "
                    f"回复 {total} 兵力"
                )
            for attr, delta in flat_by_target.pop(target_id, []):
                direction = "提升" if delta >= 0 else "降低"
                parts.append(
                    f"{_unit_name(context, target_id)} 的"
                    f"{_attr_label(attr)}{direction}{_fmt_num(abs(delta))}点"
                )
            if parts:
                lines.append("且 ".join(parts))
        # 无治疗目标剩余的 flat：同属性同量合并目标一行
        rest_by_attr: dict[str, dict[str, float]] = {}
        for target_id, attrs in flat_by_target.items():
            for attr, delta in attrs:
                rest_by_attr.setdefault(attr, {})[target_id] = delta
        for attr, bucket in rest_by_attr.items():
            values = list(bucket.values())
            uniform = (
                max(values) - min(values) < 0.05 if values else True
            )
            if uniform:
                direction = "提升" if values[0] >= 0 else "降低"
                lines.append(
                    f"{_targets_text(context, bucket.keys())} 的"
                    f"{_attr_label(attr)}{direction}{_fmt_num(abs(values[0]))}点"
                )
            else:
                for target_id, delta in bucket.items():
                    direction = "提升" if delta >= 0 else "降低"
                    lines.append(
                        f"{_unit_name(context, target_id)} 的"
                        f"{_attr_label(attr)}{direction}"
                        f"{_fmt_num(abs(delta))}点"
                    )
        # 2) percent 行（每目标一行；四维同率 -> 全属性；率不一致退化
        #    成逐属性点数行）
        for target_id, (rate, changes) in self.percent_groups.items():
            key = _rate_key(changes, rate)
            if key is None:
                parts = []
                for c in changes:
                    delta = float(c.get("delta", 0) or 0)
                    direction = "提升" if delta >= 0 else "降低"
                    parts.append(
                        f"{_attr_label(c.get('attribute', ''))}"
                        f"{direction}{_fmt_num(abs(delta))}点"
                    )
                lines.append(
                    f"{_unit_name(context, target_id)} 的{'、'.join(parts)}"
                )
                continue
            lines.append(
                f"{_unit_name(context, target_id)} "
                f"{_rate_desc(key[0], key[1], changes)}："
                f"{_attr_summary_after(changes)}"
            )
        # 3) 状态组：状态集合相同的目标合并
        target_names: dict[str, list[str]] = {}
        for target_id, name in self.state_items:
            target_names.setdefault(target_id, []).append(name)
        grouped: dict[tuple[str, ...], list[str]] = {}
        for target_id, names in target_names.items():
            grouped.setdefault(tuple(names), []).append(target_id)
        for names, targets in grouped.items():
            body = "、".join(f"【{n}】" for n in names)
            lines.append(f"{_targets_text(context, targets)} 获得状态{body}")
        # 4) 技能伤害
        for (actor_id, target_id) in self.damage_order:
            lines.append(
                f"{_unit_name(context, actor_id)} 对 "
                f"{_unit_name(context, target_id)} 造成 "
                f"{self.damages[(actor_id, target_id)]} 点兵力伤害"
            )
        return lines


def _aptitude_line(note: str) -> str:
    """兵种适性行简写：全属性提升X% + 变化后值。"""

    match = _APTITUDE_RE.match(note)
    if not match:
        return note
    name, troop, aptitude, rest = match.groups()
    pairs = _ATTR_PAIR_RE.findall(rest)
    if not pairs:
        return note
    rates = []
    for _, before, after in pairs:
        b, a = float(before), float(after)
        rates.append(0.0 if not b else (a - b) / b)
    lo, hi = min(rates), max(rates)
    if abs(lo) < 0.005 and abs(hi) < 0.005:
        return f"{name} 以{troop}出战（适性 {aptitude}）"
    if hi - lo > 0.005:
        return note
    pct = _fmt_num(round(abs(lo) * 100))
    direction = "提升" if lo > 0 else "降低"
    values = "、".join(f"{label}{after}" for label, _, after in pairs)
    return (
        f"{name} 以{troop}出战（适性 {aptitude}），"
        f"全属性{direction}{pct}%：{values}"
    )


_HIDDEN_EVENTS = frozenset({
    EventType.PHASE_ENTERED,
    EventType.UNIT_ACTION_STARTED,
    EventType.UNIT_ACTION_ENDED,
    EventType.ACTION_ORDER_DECIDED,
    EventType.BATTLE_STARTED,
    # 状态刷新：简版低信息行（金额变化由后续聚合行体现）
    EventType.STATE_REFRESHED,
})

_PASSTHROUGH_EVENTS = frozenset({
    EventType.ROUND_STARTED,
    EventType.BATTLE_ENDED,
})


def render_report_simple(context, records) -> str:
    """事件流聚合成简略战报（与详版同排序、同回合锚点行）。"""

    names = _skill_names(context)

    # ---- 构建与详版一致的行流（event / record 混排） ----
    items: list[tuple[int, int, str, object]] = []
    for event in context.event_bus.history:
        if event.event_type in _HIDDEN_EVENTS:
            if (
                event.event_type is EventType.PHASE_ENTERED
                and (event.payload or {}).get("phase") == "PRE_BATTLE"
            ):
                metadata = getattr(context, "metadata", None) or {}
                for note in metadata.get("pre_battle_attribute_notes") or ():
                    items.append((event.sequence, 0, "apt", note))
            continue
        text = format_event(event, context, names)
        if text is None:
            continue
        items.append((event.sequence, 0, "event", event))
    for record in records:
        items.append((record.sequence, 1, "record", record))
    items.sort(key=lambda item: (item[0], item[1]))

    lines: list[str] = []
    block: _Block | None = None

    def start_block(head: str) -> None:
        nonlocal block
        flush_block()
        block = _Block(head)

    def flush_block() -> None:
        nonlocal block
        if block is not None:
            lines.extend(block.flush(context))
            block = None

    index = 0
    total = len(items)
    while index < total:
        _, _, kind, obj = items[index]

        # 兵种适性行（战前 metadata 注入）
        if kind == "apt":
            lines.append(_aptitude_line(obj))
            index += 1
            continue

        if kind == "record":
            record = obj
            if record.status in ("ACTIVATED", "PREPARED_ACTIVATED"):
                # 块头行由 flush 统一输出
                start_block(f"{record.actor_name} 发动【{record.skill_name}】")
            else:
                # 准备 / 未发动 / 被阻止等：信息行原样（详版格式）。
                flush_block()
                lines.append(format_cast(record, context))
            index += 1
            continue

        event = obj
        etype = event.event_type
        payload = event.payload or {}

        # 回合 / 战斗边界：flush 后原样输出
        if etype in _PASSTHROUGH_EVENTS:
            flush_block()
            lines.append(format_event(event, context, names))
            index += 1
            continue

        # 战法块头（被动/指挥/兵种/阵法触发）
        if etype is EventType.BATTLE_NOTE:
            message = str(payload.get("message") or "")
            if _CAST_HEAD_RE.match(message):
                start_block(message)
            else:
                flush_block()
                lines.append(format_event(event, context, names))
            index += 1
            continue

        # 普通攻击：合并其后第一条普攻伤害行
        if etype is EventType.NORMAL_ATTACK:
            flush_block()
            actor_id = event.actor_id
            target_id = event.target_id
            merged = False
            peek = index + 1
            while peek < total and items[peek][2] == "event":
                nxt = items[peek][3]
                np = nxt.payload or {}
                if (
                    nxt.event_type is EventType.DAMAGE_DEALT
                    and str(np.get("source_type", "")).upper() == "NORMAL_ATTACK"
                    and nxt.actor_id == actor_id
                    and nxt.target_id == target_id
                ):
                    damage = int(np.get("damage", 0) or 0)
                    remaining = np.get("target_remaining_troops")
                    tail = (
                        f"（剩余 {remaining}）"
                        if remaining is not None else ""
                    )
                    lines.append(
                        f"{_unit_name(context, actor_id)} 对 "
                        f"{_unit_name(context, target_id)} 发动普通攻击，"
                        f"造成 {damage} 点兵力伤害{tail}"
                    )
                    merged = True
                    index = peek + 1
                    break
                if nxt.event_type in (
                    EventType.DAMAGE_DEALT, EventType.STATE_APPLIED,
                    EventType.TROOPS_RECOVERED, EventType.NORMAL_ATTACK,
                ):
                    break
                peek += 1
            if not merged:
                lines.append(format_event(event, context, names))
                index += 1
            continue

        # 状态转移：TRANSFERRED（自带转出方恢复 changes）+ 紧随 APPLIED
        # （接收方 changes）；同 state_id 连续多对（四维各一对）合并成
        # 一组三行：转移行 + 双侧属性描述。
        if etype is EventType.STATE_TRANSFERRED:
            flush_block()
            owner_id = event.target_id
            state_id = payload.get("state_id")
            owner_changes = list(
                (payload.get("attribute_changes") or {}).get("changes") or []
            )
            owner_params = payload.get("runtime_params") or {}
            receiver = None
            recv_changes: list = []
            recv_params = {}
            peek = index + 1
            while peek < total and items[peek][2] == "event":
                nxt = items[peek][3]
                np = nxt.payload or {}
                if nxt.event_type is EventType.STATE_APPLIED                         and np.get("state_id") == state_id                         and receiver is None:
                    receiver = nxt.target_id
                    recv_changes.extend(
                        (np.get("attribute_changes") or {}).get("changes") or []
                    )
                    recv_params = np.get("runtime_params") or {}
                    peek += 1
                    continue
                if nxt.event_type is EventType.STATE_TRANSFERRED                         and np.get("state_id") == state_id                         and nxt.target_id == owner_id:
                    # 同组下一维：并入双侧 changes
                    owner_changes.extend(
                        (np.get("attribute_changes") or {}).get("changes") or []
                    )
                    peek += 1
                    while peek < total and items[peek][2] == "event":
                        nxt2 = items[peek][3]
                        np2 = nxt2.payload or {}
                        if nxt2.event_type is EventType.STATE_APPLIED                                 and np2.get("state_id") == state_id:
                            recv_changes.extend(
                                (np2.get("attribute_changes") or {}).get("changes") or []
                            )
                            peek += 1
                            break
                        peek += 1
                    continue
                break
            if receiver is not None:
                def _amount_rate(params):
                    try:
                        if str(params.get("mode", "")) == "percent":
                            return float(params.get("amount"))
                    except (TypeError, ValueError):
                        return None
                    return None

                o_rate = _amount_rate(owner_params)
                r_rate = _amount_rate(recv_params)
                o_key = _rate_key(owner_changes, o_rate) if owner_changes else None
                r_key = _rate_key(recv_changes, r_rate) if recv_changes else None
                if state_id == "runtime_attribute_bonus" and owner_changes:
                    # 状态方向按接收方 delta 符号（转出方是恢复、方向相反）
                    down = any(
                        float(c.get("delta", 0) or 0) < 0 for c in recv_changes
                    )
                    direction = "下降" if down else "上升"
                    lines.append(
                        f"{_unit_name(context, owner_id)} 的"
                        f"全属性{direction}被转移至 "
                        f"{_unit_name(context, receiver)}"
                    )
                    for unit_id, changes in (
                        (owner_id, owner_changes), (receiver, recv_changes),
                    ):
                        key = _rate_key(changes)
                        if key and len(changes) >= 4:
                            lines.append(
                                f"{_unit_name(context, unit_id)} "
                                f"{_rate_desc(key[0], key[1], changes)}："
                                f"{_attr_summary_after(changes)}"
                            )
                        else:
                            parts = []
                            for c in changes:
                                delta = float(c.get("delta", 0) or 0)
                                word = "提升" if delta >= 0 else "降低"
                                parts.append(
                                    f"{_attr_label(c.get('attribute', ''))}"
                                    f"{word}{_fmt_num(abs(delta))}点"
                                )
                            lines.append(
                                f"{_unit_name(context, unit_id)} 的"
                                f"{'、'.join(parts)}"
                            )
                    index = peek
                    continue
                label = _state_text(state_id, context)
                lines.append(
                    f"{_unit_name(context, owner_id)} 的状态【{label}】被转移至 "
                    f"{_unit_name(context, receiver)}"
                )
                index = peek
                continue
            lines.append(format_event(event, context, names))
            index += 1
            continue

        # 状态移除：与紧随的同来源属性修饰合并
        if etype is EventType.STATE_REMOVED:
            flush_block()
            owner_id = event.target_id
            state_id = payload.get("state_id")
            source_skill = payload.get("source_skill_id")
            attr_payloads = []
            peek = index + 1
            while peek < total and items[peek][2] == "event" and peek <= index + 8:
                nxt = items[peek][3]
                np = nxt.payload or {}
                if (
                    nxt.event_type is EventType.STATE_APPLIED
                    and np.get("state_id") == "runtime_attribute_bonus"
                    and nxt.target_id == owner_id
                    and np.get("source_skill_id") == source_skill
                ):
                    attr_payloads.append(np)
                    peek += 1
                    continue
                if (
                    nxt.event_type is EventType.STATE_APPLIED
                    and nxt.target_id == owner_id
                ):
                    # 同目标的其它状态施加（如重施加标记状态）：跳过不收集
                    peek += 1
                    continue
                break
            label = _state_text(state_id, context)
            base = f"{_unit_name(context, owner_id)} 的状态【{label}】被移除"
            if attr_payloads:
                changes = [
                    c
                    for np in attr_payloads
                    for c in ((np.get("attribute_changes") or {}).get("changes") or [])
                ]
                rates = {
                    (np.get("runtime_params") or {}).get("amount")
                    for np in attr_payloads
                    if str((np.get("runtime_params") or {}).get("mode", "")) == "percent"
                }
                rate = float(next(iter(rates))) if len(rates) == 1 else None
                key = _rate_key(changes, rate)
                if key and len(changes) >= 4:
                    base += (
                        f"，{_unit_name(context, owner_id)} 的"
                        f"{_rate_desc(key[0], key[1], changes)}："
                        f"{_attr_summary_after(changes)}"
                    )
                    lines.append(base)
                    index = peek
                    continue
                if changes:
                    parts = []
                    for c in changes:
                        delta = float(c.get("delta", 0) or 0)
                        direction = "提升" if delta >= 0 else "降低"
                        parts.append(
                            f"{_attr_label(c.get('attribute', ''))}"
                            f"{direction}{_fmt_num(abs(delta))}点"
                        )
                    base += (
                        f"，{_unit_name(context, owner_id)} 的{'、'.join(parts)}"
                    )
                lines.append(base)
                index = peek
                continue
            lines.append(base)
            index += 1
            continue

        # ---- 块内聚合事件（无块则按详版原样） ----
        if etype is EventType.TROOPS_RECOVERED:
            amount = int(payload.get("actual_recovery", 0) or 0)
            if block is not None and amount > 0:
                block.add_heal(event.actor_id, event.target_id, amount)
                index += 1
                continue
            lines.append(format_event(event, context, names))
            index += 1
            continue

        if etype is EventType.STATE_APPLIED:
            state_id = payload.get("state_id")
            params = payload.get("runtime_params") or {}
            if block is not None:
                if state_id == "runtime_attribute_bonus":
                    changes = (payload.get("attribute_changes") or {}).get("changes")
                    if changes:
                        if str(params.get("mode", "")) == "percent":
                            rate = params.get("amount")
                            block.add_percent(
                                event.target_id, changes,
                                float(rate) if rate is not None else None,
                            )
                        else:
                            block.add_flat(event.target_id, changes)
                        index += 1
                        continue
                else:
                    block.add_state(context, event.target_id, state_id, payload)
                    index += 1
                    continue
            lines.append(format_event(event, context, names))
            index += 1
            continue

        if etype is EventType.DAMAGE_DEALT:
            if (
                block is not None
                and payload.get("source_skill_id")
                and str(payload.get("source_type", "")).upper() != "NORMAL_ATTACK"
            ):
                block.add_damage(
                    event.actor_id, event.target_id,
                    int(payload.get("damage", 0) or 0),
                )
                index += 1
                continue
            flush_block()
            lines.append(format_event(event, context, names))
            index += 1
            continue

        # 其余（到期 / 阻止 / 被抵御 / 兵力归零 / 回合结束 / 拒绝…）原样
        flush_block()
        lines.append(format_event(event, context, names))
        index += 1

    flush_block()
    return "\n".join(lines)

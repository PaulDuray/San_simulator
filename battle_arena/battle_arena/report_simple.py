# -*- coding:utf-8 -*-
"""report_simple - 简略战报渲染器（v4.89，用户口径）。

与详版 `render_report` 同源（事件流 + 战法释放记录按 sequence 排序），
按「战法块聚合 + 散形状合并 + 未识别回退原行」生成简略文本：

- 战法块（`X 发动了【Y】` 触发头 / `X 发动【Y】` 主动施放头）内的：
  治疗 / flat 属性修饰按目标累计（无治疗的同量 flat 合并目标；治疗与
  属性同目标用「且」连接一行）；percent 属性修饰每目标一行（率 + 变化
  后值）；状态施加按（状态集合 × 目标组）合并（免疫带中文明细）；
  技能伤害按目标累计。v5.28：块内各输出单元按事件首达序输出（合并
  语义与行文案不变），取代旧的固定分段（combat→flat→percent→状态→
  extra）——分段会让先到达的行（如看破前缀行）排到后到达的行（如
  持节镇西 flat 行）之后。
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
    _final_modifier_lines,
    _remaining_layers_text,
    _skill_names,
    _skill_owner_id,
    _state_source_prefix,
    _state_text,
    _unit_name,
    format_cast,
    format_event,
)

# 战法块头：详版句「X 发动了【Y】」（非装备槽）与 v5.35 装备特技句
# 「X 发动特技【Y】」（契约 C9；效果行并入详版同一行，简版仍按块聚合）。
_CAST_HEAD_RE = re.compile(r"^(\S+) 发动(?:了|特技)【(.+?)】$")
_APTITUDE_RE = re.compile(r"^(\S+) 以(.+?)出战（适性 (\S+)）：(.+)$")
_ATTR_PAIR_RE = re.compile(r"([\u4e00-\u9fa5]+) ([\d.]+)→([\d.]+)")


def _fmt_num(value: float) -> str:
    text = f"{value:.1f}"
    if text.endswith(".0"):
        return str(int(value))
    return text


def _attr_label(attribute: str) -> str:
    # 与 report._ATTRIBUTE_LABELS 同表：v5.35 起魅力 / 政治的属性修饰也带数值
    # 进简版战报（此前引擎不读这两维，只有无数字的占位行）。
    return {
        "attack": "武力", "defense": "统率",
        "speed": "速度", "intelligence": "智力",
        "charisma": "魅力", "politics": "政治",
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


def _prefixed_state_line(event, context, names, payload: dict) -> str:
    """v4.90：块内状态施加的带来源前缀行（与详版 STATE_APPLIED 句式一致）。

    「由于{携带者}的【{战法}】的作用，{目标} 获得状态【{名}】{层数}{免疫明细}」；
    偷取获得侧等专行仍走 format_event（不在此处理）。
    """

    text = format_event(event, context, names)
    prefix = _state_source_prefix(context, payload, names)
    if not prefix:
        return text
    if payload.get("stolen_from"):
        # 偷取获得侧专行已含完整归因，不加前缀。
        return text
    skill_id = payload.get("source_skill_id")
    owner_id = _skill_owner_id(context, skill_id, payload.get("source_id"))
    if not owner_id:
        return text
    if payload.get("state_id") == "intimidation":
        # 威慑行 format_event 可能带被绑定战法后缀，直接加前缀即可。
        return f"{prefix}{text}"
    label = _state_text(payload.get("state_id"), context)
    if payload.get("state_id") == "immunity":
        detail = _immune_detail(payload, context)
        if detail:
            label = f"{label}（{detail}）"
    base = (
        f"{_unit_name(context, event.target_id)} 获得状态【{label}】"
        f"{_remaining_layers_text(payload) or ''}"
    )
    return f"{prefix}{base}"


class _Block:
    """战法块聚合器。"""

    def __init__(self, head: str) -> None:
        self.head = head
        # (actor_id, target_id, skill_name|None) -> 治疗量；v5.24 聚合键扩
        # skill——治疗行带【战法】归因，不同战法不合并（否则丢来源）。
        self.heals: dict[tuple[str, str, str | None], int] = {}
        # v5.24：治疗/伤害统一保序流——按首个事件到达序交错输出（因果：
        # 受击触发的治疗跟在其伤害行后），取代旧「治疗段全部先于伤害段」
        # 的固定分段（治疗先于伤害的因果倒挂）。
        self.combat_order: list[tuple[str, tuple]] = []
        # flat：attribute -> target -> 累计增量
        self.flat: dict[str, dict[str, float]] = {}
        # percent：target -> (率, changes)（跨事件合并同目标的多次施加）
        self.percent_groups: dict[str, tuple[float | None, list]] = {}
        # (target_id, 状态名) 保序收集
        self.state_items: list[tuple[str, str]] = []
        # 技能伤害 (actor, target, skill_name|None) -> 累计
        self.damages: dict[tuple[str, str, str | None], int] = {}
        # v5.24：伤害键 -> 最终增减伤逐条后缀行（按到达序累积，随伤害行输出）
        self.damage_modifier_lines: dict[tuple[str, str, str | None], list[str]] = {}
        # 不聚合的原样行（v4.90：块内治疗转移等特殊归因行按序输出）
        self.extra_lines: list[tuple[int, str]] = []
        self._extra_counter = 0
        # v5.28：块内输出单元首达序——各 add_* 首次创建聚合单元时登记
        # （单元键 -> 到达计数，单调递增），flush 按此排序输出。动机：旧
        # flush 固定分段会让先到达的单元排到后到达单元之后（用户实例：
        # 「威武并昭」块内，看破前缀行先于持节镇西 flat 行到达，却被
        # 分段倒挂到其后输出）。
        self._arrival_seq = 0
        self._arrival_order: dict[tuple, int] = {}

    def _mark_arrival(self, unit_key: tuple) -> None:
        """v5.28：聚合单元首次创建时登记首达序。"""

        self._arrival_seq += 1
        self._arrival_order[unit_key] = self._arrival_seq

    def add_heal(self, actor_id: str, target_id: str, amount: int,
                 skill_name: str | None = None) -> None:
        key = (actor_id, target_id, skill_name)
        if key not in self.heals:
            self.combat_order.append(("heal", key))
            self._mark_arrival(("combat", "heal", key))
        self.heals[key] = self.heals.get(key, 0) + int(amount)

    def add_flat(self, target_id: str, changes) -> None:
        for item in changes:
            attr = str(item.get("attribute", "")).lower()
            delta = float(item.get("delta", 0) or 0)
            bucket = self.flat.setdefault(attr, {})
            if target_id not in bucket:
                self._mark_arrival(("flat", attr, target_id))
            bucket[target_id] = bucket.get(target_id, 0.0) + delta

    def add_percent(self, target_id: str, changes, rate: float | None) -> None:
        if target_id in self.percent_groups:
            _, bucket = self.percent_groups[target_id]
            bucket.extend(changes)
            return
        self.percent_groups[target_id] = (rate, list(changes))
        self._mark_arrival(("percent", target_id))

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
        self._mark_arrival(("state", target_id, name))

    def add_damage(self, actor_id: str, target_id: str, amount: int,
                   skill_name: str | None = None,
                   modifier_lines: list[str] | None = None) -> None:
        key = (actor_id, target_id, skill_name)
        if key not in self.damages:
            self.combat_order.append(("damage", key))
            self._mark_arrival(("combat", "damage", key))
        self.damages[key] = self.damages.get(key, 0) + int(amount)
        if modifier_lines:
            self.damage_modifier_lines.setdefault(key, []).extend(modifier_lines)

    def add_extra_line(self, text: str) -> None:
        """v4.90：不聚合的原样行（治疗转移等特殊归因），按到达序输出。"""

        self._extra_counter += 1
        self.extra_lines.append((self._extra_counter, text))
        self._mark_arrival(("extra", self._extra_counter))

    # ---- 输出 ----

    def flush(self, context) -> list[str]:
        lines: list[str] = [self.head]
        # v5.28：先构建各输出单元（带首达序），再按首达序稳定排序输出。
        # 旧实现按固定分段（combat→flat→percent→状态→extra 殿后）输出，
        # 跨段到达序会倒挂（见 __init__ 注释）；行文案与合并语义逐字节
        # 不变，只改单元间的输出顺序。被治疗行「且」连入的 flat 随治疗
        # 单元走（现状语义），不再单独成单元参与排序。
        units: list[tuple[int, list[str]]] = []
        # 1) 治疗/伤害统一保序流（v5.24）：按组内首事件到达序交错输出，
        #    伤害行带【战法】归因（含舍身卫主反击等跨战法行）、治疗行带
        #    【战法】归因（v4.90 前只对转移治疗保真）。
        # 同目标 flat 属性与治疗行「且」连接（旧规则）：先展开 flat 待连表。
        flat_by_target: dict[str, list[tuple[str, float]]] = {}
        for attr, bucket in self.flat.items():
            for target_id, delta in bucket.items():
                flat_by_target.setdefault(target_id, []).append((attr, delta))
        for kind, key in self.combat_order:
            unit: list[str] = []
            order = self._arrival_order[("combat", kind, key)]
            if kind == "heal":
                actor_id, target_id, skill_name = key
                total = self.heals[key]
                actor_name = _unit_name(context, actor_id)
                target_name = _unit_name(context, target_id)
                parts: list[str] = []
                if skill_name:
                    parts.append(
                        f"由于{actor_name}的【{skill_name}】的作用，"
                        f"{actor_name} 为 {target_name} 回复 {total} 兵力"
                    )
                else:
                    parts.append(
                        f"{actor_name} 为 {target_name} 回复 {total} 兵力"
                    )
                # 同目标 flat 属性仍与治疗行「且」连接（旧规则保留）。
                for attr, delta in flat_by_target.pop(target_id, []):
                    direction = "提升" if delta >= 0 else "降低"
                    parts.append(
                        f"{target_name} 的"
                        f"{_attr_label(attr)}{direction}{_fmt_num(abs(delta))}点"
                    )
                unit.append("且 ".join(parts))
            else:
                actor_id, target_id, skill_name = key
                amount = self.damages[key]
                actor_name = _unit_name(context, actor_id)
                target_name = _unit_name(context, target_id)
                if skill_name:
                    unit.append(
                        f"{actor_name} 的【{skill_name}】对 {target_name} "
                        f"造成 {amount} 点兵力伤害"
                    )
                else:
                    unit.append(
                        f"{actor_name} 对 {target_name} 造成 "
                        f"{amount} 点兵力伤害"
                    )
                # v5.24：最终增减伤逐条后缀行（含警戒消耗行），紧跟伤害行
                # （粘随伤害单元，不参与排序）。
                unit.extend(self.damage_modifier_lines.get(key, ()))
            units.append((order, unit))
        # 2) 无治疗行可连的 flat：同属性同量合并目标一行（旧规则）。
        #    v5.28：均匀合并行序=桶内各 (attr, target) 首达序最小值；
        #    不均匀时逐目标行各用自身首达序。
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
                order = min(
                    self._arrival_order[("flat", attr, target_id)]
                    for target_id in bucket
                )
                units.append((order, [
                    f"{_targets_text(context, bucket.keys())} 的"
                    f"{_attr_label(attr)}{direction}{_fmt_num(abs(values[0]))}点"
                ]))
            else:
                for target_id, delta in bucket.items():
                    direction = "提升" if delta >= 0 else "降低"
                    units.append((self._arrival_order[
                        ("flat", attr, target_id)
                    ], [
                        f"{_unit_name(context, target_id)} 的"
                        f"{_attr_label(attr)}{direction}"
                        f"{_fmt_num(abs(delta))}点"
                    ]))
        # 3) percent 行（每目标一行；四维同率 -> 全属性；率不一致退化
        #    成逐属性点数行）；v5.28：每目标用首达序。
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
                units.append((self._arrival_order[("percent", target_id)], [
                    f"{_unit_name(context, target_id)} 的{'、'.join(parts)}"
                ]))
                continue
            units.append((self._arrival_order[("percent", target_id)], [
                f"{_unit_name(context, target_id)} "
                f"{_rate_desc(key[0], key[1], changes)}："
                f"{_attr_summary_after(changes)}"
            ]))
        # 4) 状态组：状态集合相同的目标合并；v5.28：组行序=组内成员
        #    (target, 状态名) 首达序最小值。
        target_names: dict[str, list[str]] = {}
        for target_id, name in self.state_items:
            target_names.setdefault(target_id, []).append(name)
        grouped: dict[tuple[str, ...], list[str]] = {}
        for target_id, names in target_names.items():
            grouped.setdefault(tuple(names), []).append(target_id)
        for names, targets in grouped.items():
            body = "、".join(f"【{n}】" for n in names)
            order = min(
                self._arrival_order[("state", target_id, name)]
                for target_id in targets for name in names
            )
            units.append((order, [
                f"{_targets_text(context, targets)} 获得状态{body}"
            ]))
        # 5) 特殊归因原样行（v4.90：块内治疗转移等）——v5.28 起不再
        #    殿后，按自身到达序输出（前缀状态行可与块内其他单元正确
        #    交错；治疗转移行的块在主循环已先行 flush，此处通常独占块）。
        for counter, text in self.extra_lines:
            units.append((self._arrival_order[("extra", counter)], [text]))
        # v5.28：按首达序稳定排序输出（各单元到达序唯一，序即输出序）。
        units.sort(key=lambda item: item[0])
        for _, unit_lines in units:
            lines.extend(unit_lines)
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
    EventType.UNIT_ACTION_ENDED,
    EventType.ACTION_ORDER_DECIDED,
    EventType.BATTLE_STARTED,
    # v5.24：STATE_REFRESHED 不再隐藏——刷新行带「由于X的【Y】的作用」
    # 来源前缀（与详版一致）；accumulate 叠层层数是有效信息。
    # UNIT_ACTION_STARTED 保留（v4.89 §10.2）：前端渲染成行动小节标题。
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
            elif record.status == "ACTIVATION_FAILED":
                # v4.90（用户口径）：简版不显示「未发动」（发动率掷骰失败
                # 的低信息行），仅详版保留；未发动不产生事件，跳过不影响
                # 块聚合，也不 flush。
                index += 1
                continue
            else:
                # 准备 / 被阻止 / 没有可选目标等：信息行原样（详版格式）。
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
                    # v5.24：最终增减伤逐条后缀行（普攻合并行同样携带）。
                    lines.extend(_final_modifier_lines(
                        context, np, names,
                        attacker=nxt.actor_id, victim_id=nxt.target_id,
                    ))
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
                        if nxt2.event_type is EventType.STATE_TRANSFERRED                                 and np2.get("state_id") == state_id                                 and nxt2.target_id == owner_id:
                            # 同组下一维的转出方（v4.90 收窄：原无条件
                            # peek+=1 会吞中间无关事件）
                            peek += 1
                            continue
                        break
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
                    and np.get("state_id") == state_id
                ):
                    # 同状态重施加（v4.90 收窄：原跳过所有同目标施加会
                    # 吞掉不同状态的行）：跳过不收集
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
                if payload.get("transfer_skill_id"):
                    # v4.90：治疗转移（移花接木等）的归因行不聚合——聚合
                    # 行「X 为 Y 回复 N 兵力」会丢「由于【移花接木】的
                    # 作用」并造成「原战法治疗敌军」的误读。先 flush 已
                    # 积累的聚合内容保持到达序，再以同块头续块、原样行进
                    # extra_lines（块尾输出）。
                    head = block.head
                    flush_block()
                    start_block(head)
                    block.add_extra_line(format_event(event, context, names))
                else:
                    # v5.24：治疗行带【战法】归因——聚合键扩 skill，同
                    # (actor, target, skill) 合并总量；无 skill 来源保持
                    # 旧句式。
                    heal_skill = payload.get("source_skill_id")
                    block.add_heal(
                        event.actor_id, event.target_id, amount,
                        names.get(heal_skill, heal_skill)
                        if heal_skill else None,
                    )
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
                    # v4.90：状态行带来源前缀（payload 有 source_skill_id）
                    # 时不进状态组聚合——组行「X 获得状态【Y】」不显示来源；
                    # 前缀行进 extra_lines 原样输出（免疫明细在此处拼装）。
                    if payload.get("source_skill_id"):
                        block.add_extra_line(
                            _prefixed_state_line(
                                event, context, names, payload
                            )
                        )
                    else:
                        block.add_state(
                            context, event.target_id, state_id, payload
                        )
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
                # v5.24：伤害行带【战法】归因（含护卫反击等跨战法行——
                # 行内自证来源，不再静默归入当前块主战法）；附最终增减伤
                # 逐条后缀行。
                dmg_skill = payload.get("source_skill_id")
                block.add_damage(
                    event.actor_id, event.target_id,
                    int(payload.get("damage", 0) or 0),
                    skill_name=names.get(dmg_skill, dmg_skill),
                    modifier_lines=_final_modifier_lines(
                        context, payload, names,
                        attacker=event.actor_id, victim_id=event.target_id,
                    ),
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
    # v4.91：最终行列表上的相邻合并 pass（同源状态 / 同目标到期 /
    # 块外属性修饰），一处实现同时覆盖块内前缀行与块外原样行。
    lines = merge_prefixed_state_runs(lines)
    lines = merge_expire_runs(lines)
    lines = merge_attribute_modifier_runs(lines)
    return "\n".join(lines)


# ============================================================
# v4.91 最终行列表相邻合并 pass
# （形状锚定：A 类 = report._state_source_prefix 前缀行 /
#   _prefixed_state_line；B 类 = format_event 到期行；C 类 =
#   report.py 属性修饰行「{attr} {提高|降低}当前值（b）的r%（b → a）」。
#   文案改动须同步这里的三组正则。）

# A 类：由于{X}的【{Y}】的作用，{T} 获得状态【{S}】{（N 层）}
_PREFIXED_STATE_RE = re.compile(
    r"^(由于.+?的作用，)(\S+) 获得状态【(.+?)】(（\d+ 层）?)?$"
)
# B 类：{T} 的状态【{S}】到期
_EXPIRE_RE = re.compile(r"^(\S+) 的状态【(.+?)】到期$")
# C 类：{T} 获得状态【属性修饰】：{attr} {提高|降低}当前值（{b}）的{r}%（{b} → {a}）（来源 …）
_ATTR_MOD_RE = re.compile(
    r"^(\S+) 获得状态【属性修饰】：([\u4e00-\u9fa5]+) (提高|降低)当前值"
    r"（([\d.]+)）的([\d.]+)%（[\d.]+ → ([\d.]+)）（来源 (.+)）$"
)


def merge_prefixed_state_runs(lines):
    """A 类：连续同前缀状态施加行——状态序列相同的目标合并成一行。

    输出：`{前缀}{目标1、目标2} 获得状态【{S1}】{层数}、【{S2}】…`；目标/
    状态按首现序，层数尾缀（在【】外）参与键（同目标重复施加去重）。
    """

    out: list[str] = []
    run: list[tuple[str, str, str, str]] = []  # (prefix, target, name, layers)
    run_prefix = None

    def flush():
        if not run:
            return
        # 按目标聚合状态序列（保序去重），再按状态序列分组目标
        target_states: dict[str, list[tuple[str, str]]] = {}
        target_order: list[str] = []
        for _prefix, target, name, layers in run:
            seq = target_states.setdefault(target, [])
            pair = (name, layers)
            if pair not in seq:
                seq.append(pair)
            if target not in target_order:
                target_order.append(target)
        groups: dict[tuple, list[str]] = {}
        group_order: list[tuple] = []
        for target in target_order:
            key = tuple(target_states[target])
            if key not in groups:
                groups[key] = []
                group_order.append(key)
            groups[key].append(target)
        for key in group_order:
            targets = "、".join(groups[key])
            states = "、".join(f"【{name}】{layers}" for name, layers in key)
            out.append(f"{run_prefix}{targets} 获得状态{states}")
        run.clear()

    for line in lines:
        match = _PREFIXED_STATE_RE.match(line)
        if match:
            prefix, target, name, layers = match.groups()
            layers = layers or ""
            if prefix != run_prefix:
                flush()
                run_prefix = prefix
            run.append((prefix, target, name, layers))
        else:
            flush()
            run_prefix = None
            out.append(line)
    flush()
    return out


def merge_expire_runs(lines):
    """B 类：连续同目标的「{T} 的状态【{S}】到期」→「…【{S1}】、【{S2}】到期」。"""

    out: list[str] = []
    run: list[tuple[str, str]] = []  # (target, state)

    def flush():
        if not run:
            return
        target = run[0][0]
        states = []
        for _, state in run:
            if state not in states:
                states.append(state)
        body = "、".join(f"【{s}】" for s in states)
        out.append(f"{target} 的状态{body}到期")
        run.clear()

    for line in lines:
        match = _EXPIRE_RE.match(line)
        if match:
            target, state = match.groups()
            if run and run[0][0] != target:
                flush()
            run.append((target, state))
        else:
            flush()
            out.append(line)
    flush()
    return out


def merge_attribute_modifier_runs(lines):
    """C 类：连续同目标同来源同率的块外属性修饰行 → 单行。

    ≥4 维 →「全属性{提升|下降}{r%}：{attr}{after}…」；不足 4 维 →
    「{attr…}提升{r%}：…」。率按块内 _rate_key 口径（极差 ≤0.2pp），
    flat 形态（+N 点）不匹配即断行保持原样。
    """

    out: list[str] = []
    run: list[dict] = []
    run_key = None  # (target, source, direction)

    def flush():
        if not run:
            return
        target = run[0]["target"]
        source = run[0]["source"]
        direction = run[0]["verb"]
        rates = [item["rate"] / 100 for item in run]
        attrs = []
        for item in run:
            if item["attr"] not in attrs:
                attrs.append(item["attr"])
        if max(rates) - min(rates) > 0.002:
            # 率不一致：保持原样
            for item in run:
                out.append(item["line"])
            run.clear()
            return
        rate_pct = _fmt_num(round(sum(rates) / len(rates) * 100, 1))
        if direction == "提高":
            word = "提升"
        else:
            word = "下降"
        attrs_text = "全属性" if len(attrs) >= 4 else "、".join(attrs)
        values = "、".join(
            f"{item['attr']}{_fmt_num(float(item['after']))}" for item in run
        )
        out.append(
            f"{target} 获得状态【属性修饰】：{attrs_text}{word}{rate_pct}%："
            f"{values}（来源 {source}）"
        )
        run.clear()

    for line in lines:
        match = _ATTR_MOD_RE.match(line)
        if match:
            target, attr, verb, _before, rate, after, source = match.groups()
            key = (target, source, verb)
            if run and run_key != key:
                flush()
            run_key = key
            run.append({
                "line": line, "target": target, "attr": attr,
                "verb": verb, "rate": float(rate), "after": after,
                "source": source,
            })
        else:
            flush()
            run_key = None
            out.append(line)
    flush()
    return out

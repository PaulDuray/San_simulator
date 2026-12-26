# -*- coding:utf-8 -*-
"""report - 事件流转中文战报 + 战斗统计。

战斗事实的唯一来源是引擎的 EventBus.history；主动战法释放的观测记录
（SkillCastRecord）按其事件序列位置合并进时间线。
"""

from __future__ import annotations

import re

from sgs_v2.battle_core.events import EventType

from .active_skills import SkillCastRecord
from .special_states import EFFECT_DOT_PENALTY, get_special_state_def

_PHASE_NAMES = {
    "PRE_BATTLE": "战前准备",
    "ROUND_START": "回合开始",
    "ACTION_ORDER": "行动顺序计算",
    "UNIT_ACTION_START": "单位行动开始",
    "UNIT_ACTION": "单位行动",
    "UNIT_ACTION_END": "单位行动结束",
    "ROUND_END": "回合结束",
    "BATTLE_END": "战斗结束",
}

_END_REASON_NAMES = {
    "COMMANDER_DEFEATED": "敌方主将阵亡",
    "MAX_ROUNDS": "达到最大回合数",
    "DRAW": "双方战平",
}

_STATE_NAMES = {
    "burn": "灼烧",
    "flood": "水攻",
    "poison": "中毒",
    "rout": "溃逃",
    "sandstorm": "沙暴",
    "rebellion": "叛逃",
    "first_aid": "急救",
    "recuperation": "休整",
    "combo": "连击",
    "evasion": "规避",
    "barrier": "抵御",
    "cleave": "群攻",
    "counterattack": "反击",
    "damage_split": "分摊",
    "damage_share": "分担",
    "insight": "洞察",
    "gang_yi": "刚毅",
    "jin_nang": "锦囊",
    "first_strike": "先攻",
    "ambush": "遇袭",
    "sure_hit": "必中",
    "defense_pierce": "破阵",
    "defense_pierce_rate": "破阵",
    "weapon_lifesteal": "兵刃吸血",
    "strategy_lifesteal": "谋略吸血",
    "jian_xiong": "奸雄",
    "chain_link": "铁索连环",
    "guard": "援护",
    "escort": "护卫",
    "vigilance": "警戒",
    "silence": "计穷",
    "disarm": "缴械",
    "confusion": "混乱",
    "weakness": "虚弱",
    "healing_ban": "禁疗",
    "taunt": "嘲讽",
    "false_report": "伪报",
    "provoke": "挑拨",
    "equipment_disable": "破坏",
    "capture": "捕获",
    "fear": "恐惧",
    "stun": "震慑",
    "critical": "会心",
    "strategy_critical": "奇谋",
    "damage_reduction_pierce": "无视减伤",
    "intimidation": "威慑",
    "runtime_attribute_bonus": "属性增益",
    "runtime_activation_rate_bonus": "发动率增益",
    "runtime_incoming_damage_reduction": "受到伤害降低",
    "runtime_outgoing_damage_reduction": "造成伤害降低",
    "runtime_damage_rate": "伤害率修正",
    "arena_outgoing_up": "造成伤害增加",
    "arena_outgoing_down": "造成伤害降低",
    "arena_incoming_up": "受到伤害增加",
    "arena_incoming_down": "受到伤害降低",
    "arena_final_up": "最终造成伤害增加",
    "arena_final_down": "最终造成伤害减少",
    "arena_final_incoming_up": "最终受到伤害增加",
    "arena_final_incoming_down": "最终受到伤害减少",
    "arena_outgoing_mod": "一般造成增减伤（旧）",
    "arena_incoming_mod": "一般受到增减伤（旧）",
    "arena_final_mod": "最终增减伤（旧）",
    "arena_activation_up": "技能发动率增加",
    "arena_activation_down": "技能发动率降低",
    "ming_ce": "明策",
    "jun_ling": "军令",
    "po_zhan": "破绽",
}


def _unit_name(context, unit_id: str | None) -> str:
    if unit_id is None:
        return "未知单位"
    unit = context.units.get(unit_id)
    return unit.name if unit is not None else unit_id


def _state_text(state_id: str | None, context=None) -> str:
    if not state_id:
        return "未知状态"
    if context is not None:
        try:
            return context.states.get_definition(state_id).name
        except KeyError:
            pass
    return _STATE_NAMES.get(state_id, state_id)


def _skill_names(context) -> dict[str, str]:
    names: dict[str, str] = {}
    for runtime in context.skill_runtimes.values():
        names[runtime.definition.skill_id] = runtime.definition.name
    return names


def _skill_owner_id(
    context, skill_id: str, preferred_id: str | None = None,
    *, team_of: str | None = None,
) -> str | None:
    """返回战法所属武将；优先采用事件给出的来源武将。

    ``team_of``（v4.85 换执行者战报句式）：两队各带同一战法时，
    优先取与该单位同队的携带者。
    """

    owners = [
        runtime.owner_id
        for runtime in context.skill_runtimes.values()
        if runtime.definition.skill_id == skill_id
    ]
    if preferred_id in owners:
        return preferred_id
    if team_of is not None and len(owners) > 1:
        team_unit = context.get_unit(team_of) if team_of in context.units else None
        if team_unit is not None:
            same_team = [
                owner for owner in owners
                if owner in context.units
                and context.get_unit(owner).team_id == team_unit.team_id
            ]
            if same_team:
                return same_team[0]
    return owners[0] if owners else preferred_id


def _skill_carrier_id(
    context, skill_id: str | None, actor_id: str | None
) -> str | None:
    """换执行者战报句式（v4.85）：返回战法携带者。

    仅当携带者可查且 ≠ 执行者（actor_id）时返回携带者；否则 None
    （调用方保持原句式）。携带者 ≠ 执行者的事件当前只有
    ``group + target_as_actor`` 一种来源。
    """
    if not skill_id:
        return None
    owner = _skill_owner_id(context, skill_id, actor_id, team_of=actor_id)
    if owner and owner != actor_id:
        return owner
    return None


def _source_text(
    context,
    payload: dict,
    skill_names: dict[str, str],
    *,
    fallback_actor_id: str | None = None,
) -> str:
    """格式化“来源武将，来源战法”，供属性/治疗等事件使用。"""

    source_id = (
        payload.get("source_id")
        or payload.get("new_source_id")
        or fallback_actor_id
    )
    skill_id = payload.get("source_skill_id") or payload.get("new_source_skill_id")
    if skill_id:
        source_id = _skill_owner_id(context, skill_id, source_id)
    parts: list[str] = []
    if source_id:
        parts.append(_unit_name(context, source_id))
    if skill_id:
        parts.append(skill_names.get(skill_id, skill_id))
    if not parts:
        return ""
    return f"（来源 {'，'.join(parts)}）"


_ATTRIBUTE_LABELS = {
    "attack": "武力",
    "defense": "统率",
    "speed": "速度",
    "intelligence": "智力",
    "charisma": "魅力",
    "politics": "政治",
}


def _skill_type_value(definition) -> str:
    value = getattr(definition, "skill_type", None)
    if hasattr(value, "value"):
        value = value.value
    return str(value or "UNKNOWN").upper()


def _skill_slot_value(runtime) -> int | None:
    slot = getattr(runtime, "skill_slot", None)
    return None if slot is None else int(slot)


def _new_skill_entry(
    skill_id: str,
    name: str,
    skill_type: str,
    slot: int | None = None,
) -> dict:
    return {
        "skill_id": skill_id,
        "name": name,
        "type": skill_type,
        "slot": slot,
        "casts": 0,
        "activations": 0,
        "trigger_count": 0,
        "damage": 0,
        "recovery": 0,
    }


def _skill_type_label(skill_type: str) -> str:
    return {
        "ACTIVE": "主动",
        "ASSAULT": "突击",
        "PASSIVE": "被动",
        "COMMAND": "指挥",
        "TROOP": "兵种",
        "FORMATION": "阵法",
    }.get(str(skill_type).upper(), str(skill_type))


def _skill_slot_label(slot: int | None) -> str:
    if slot == 0:
        return "自带"
    if slot in (1, 2):
        return "携带"
    return "其他"


def _format_attribute_delta(delta: float) -> str:
    return f"{delta:+.1f}".rstrip("0").rstrip(".")


def _format_plain_number(value: float) -> str:
    return f"{float(value):.1f}".rstrip("0").rstrip(".")


def _attribute_change_text(payload: dict) -> str | None:
    """把事件里的 attribute_changes 渲染成 `速度 +15（150 → 165）`。"""

    changes = payload.get("attribute_changes")
    if not isinstance(changes, dict):
        return None
    params = payload.get("runtime_params") or {}
    mode = params.get("mode") if isinstance(params, dict) else None
    parts: list[str] = []
    for item in changes.get("changes") or ():
        if not isinstance(item, dict):
            continue
        label = _ATTRIBUTE_LABELS.get(item.get("attribute"), item.get("attribute"))
        before = item.get("before")
        after = item.get("after")
        delta = item.get("delta")
        if not isinstance(delta, (int, float)):
            continue
        if mode == "percent":
            # percent 施加时刻实时口径（v4.87 用户确认）：X = 施加时刻的
            # 实时快照（base_value 冻结该值，delta = X × 百分比，施加后
            # 数值固定不再变）；文案"当前值"。
            amount = (
                params.get("amount") if isinstance(params, dict) else None
            )
            base_value = (
                params.get("base_value") if isinstance(params, dict) else None
            )
            resolved_base = base_value
            if not isinstance(resolved_base, (int, float)):
                if (
                    isinstance(amount, (int, float))
                    and amount
                    and isinstance(delta, (int, float))
                ):
                    resolved_base = delta / amount
            if isinstance(amount, (int, float)) and amount and resolved_base:
                verb = "降低" if amount < 0 else "提高"
                parts.append(
                    f"{label} {verb}当前值（{_format_plain_number(resolved_base)}）"
                    f"的{abs(amount) * 100:.1f}%（{before} → {after}）"
                )
            elif isinstance(before, (int, float)) and before:
                parts.append(
                    f"{label} {delta / before * 100:+.1f}%（{before} → {after}）"
                )
            else:
                parts.append(f"{label} {_format_attribute_delta(float(delta))}（{before} → {after}）")
        else:
            parts.append(f"{label} {_format_attribute_delta(float(delta))}（{before} → {after}）")
    return "、".join(parts) if parts else None


def _intimidation_bound_skill_text(payload, skill_names) -> str | None:
    bound_id = payload.get("bound_skill_id")
    if not bound_id:
        return None
    return skill_names.get(bound_id, bound_id)


def _seal_change_lines(payload, event_type, context, skill_names):
    """威慑封禁生效/解除的属性变化行（逐字文案，2026-11-28 用户确认）。

    ``payload["seal_changes"]``（到期/净化）或 ``payload["intimidation_seal_changes"]``
    （施加，经 BATTLE_NOTE 转发）：每条对应"一个受影响武将 × 一个被暂停
    状态来源"的差分，渲染为
    ``许攸 因【威慑】效果失效：速度 -36（276.7 → 240.7）（来源 许攸，解烦卫）``。
    """

    entries = payload.get(
        "seal_changes", payload.get("intimidation_seal_changes")
    )
    if not isinstance(entries, list):
        return None
    lines: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        owner = _unit_name(context, entry.get("owner_id"))
        parts: list[str] = []
        for item in entry.get("changes") or ():
            if not isinstance(item, dict):
                continue
            delta = item.get("delta")
            if not isinstance(delta, (int, float)):
                continue
            label = _ATTRIBUTE_LABELS.get(
                item.get("attribute"), item.get("attribute")
            )
            parts.append(
                f"{label} {_format_attribute_delta(float(delta))}"
                f"（{item.get('before')} → {item.get('after')}）"
            )
        if not parts:
            continue
        source_parts: list[str] = []
        if entry.get("source_id"):
            source_parts.append(_unit_name(context, entry.get("source_id")))
        source_skill_id = entry.get("source_skill_id")
        if source_skill_id:
            source_parts.append(
                skill_names.get(source_skill_id, source_skill_id)
            )
        source_text = (
            f"（来源 {'，'.join(source_parts)}）" if source_parts else ""
        )
        text = "、".join(parts)
        if event_type is EventType.STATE_APPLIED:
            lines.append(f"{owner} 因【威慑】效果失效：{text}{source_text}")
        else:
            lines.append(
                f"{owner} 因【威慑】解除，效果恢复：{text}{source_text}"
            )
    return lines or None


def _cast_sealed_by_intimidation(record, context) -> bool:
    """渲染期判断：该次施放被拒是否因为战法被威慑绑定（换用专属文案）。"""

    for instance in context.states.find(
        owner_id=record.actor_id, state_id="intimidation"
    ):
        ref = getattr(instance, "bound_provider_ref", None)
        if ref is not None and ref.skill_id == record.skill_id:
            return True
    return False


def _attribute_change_lines(
    event_type,
    payload: dict,
    target: str,
    source_text: str = "",
    context=None,
) -> list[str]:
    """属性变化行：普通属性修饰直接续在状态行后；伪报/破坏另行成行。"""

    text = _attribute_change_text(payload)
    if not text:
        return []
    stolen_from = payload.get("stolen_from")
    if stolen_from and event_type is EventType.STATE_APPLIED and context is not None:
        # v4.87 偷取获得侧专行（用户口径）：按点数 + 动词（操权御衡
        # "夺取"，其余"偷取"）；recipient 聚合（stolen_from 为 None）
        # 不走本分支。
        verb = payload.get("steal_verb") or "偷取"
        donor = _unit_name(context, stolen_from)
        delta_text = _attribute_change_text(payload)
        return [f"{target} 获得状态【属性修饰】：{delta_text}（来源：{verb} {donor}）"]
    changes = payload.get("attribute_changes") or {}
    if changes.get("cause") != "EFFECTIVENESS":
        return [f"{text}{source_text}"]
    state_label = _state_text(payload.get("state_id"))
    if event_type is EventType.STATE_APPLIED:
        return [f"{target} 因【{state_label}】效果失效：{text}{source_text}"]
    return [f"{target} 因【{state_label}】解除，效果恢复：{text}{source_text}"]


def _remaining_layers_text(payload: dict) -> str | None:
    params = payload.get("runtime_params")
    if not isinstance(params, dict):
        return None
    stacks = params.get("stacks")
    if isinstance(stacks, int) and not isinstance(stacks, bool) and stacks > 1:
        return f"（{stacks} 层）"
    uses = params.get("remaining_uses")
    if isinstance(uses, int) and not isinstance(uses, bool) and uses > 0:
        return f"（{uses} 层）"
    return None


def _suppression_note_text(payload: dict) -> str:
    """被压制（伪报等）暂未生效的属性修饰行尾标注。"""

    if not payload.get("suppressed"):
        return ""
    suppressed_by = payload.get("suppressed_by") or ()
    labels = [f"【{_state_text(state_id)}】" for state_id in suppressed_by]
    if labels:
        return f"（因{'、'.join(labels)}压制，暂未生效）"
    return "（暂未生效）"


def _state_source_prefix(
    context, payload: dict, skill_names: dict[str, str]
) -> str:
    """v4.90：无属性变化的状态行缺战法归因——生成「由于X的【Y】的作用，」前缀。

    仅 payload 带 source_skill_id 时返回前缀（携带者解析与 _source_text
    同口径）；无 skill 来源（引擎/系统施加）返回空串，保持原裸行。
    """

    skill_id = payload.get("source_skill_id")
    if not skill_id:
        # v5.24：refresh() 路径的历史 payload 只有 new_source_skill_id——兜底读取，
        # 兼容旧记录（本地重放的存档战报）。
        skill_id = payload.get("new_source_skill_id")
    if not skill_id:
        return ""
    owner_id = _skill_owner_id(
        context, skill_id,
        payload.get("source_id") or payload.get("new_source_id"),
    )
    owner = _unit_name(context, owner_id) if owner_id else None
    skill_name = skill_names.get(skill_id, skill_id)
    if owner:
        return f"由于{owner}的【{skill_name}】的作用，"
    return f"由于【{skill_name}】的作用，"


_FINAL_MODIFIER_LABELS = {
    "FINAL_INCREASE": ("造成伤害增加", "up"),
    "FINAL_REDUCTION": ("造成伤害降低", "down"),
    "FINAL_INCOMING_INCREASE": ("受到伤害增加", "up"),
    "FINAL_INCOMING_REDUCTION": ("受到伤害降低", "down"),
}


def _final_modifier_lines(
    context, payload: dict, skill_names,
    attacker=None, victim_id=None,
) -> list[str]:
    """v5.24：最终增减伤逐条描述行（用户 2026-12-20 裁决的「存储器」消费端）。

    读 DAMAGE_DEALT payload 的 ``final_modifiers``（引擎随每次伤害计算
    生成、随事件消费——输出后无残留，等效「全 true 即清理」）。受方行带
    「（真实降低数值）」，攻方行同为逐条真实值（v5.24 攻方最终池已改
    逐条应用）。句式按用户逐字模板：
    「由于a的【XX】的作用，a受到的伤害降低xx.xx%（真实降低数值）」
    「由于b的【XX】的作用，b造成伤害增加（降低）xx.xx%」
    行主语：受方行=伤害目标（victim）、攻方行=伤害来源（attacker）；
    「由于{施加者}的【来源】的作用」里的施加者=条目 owner/applied_by。
    """

    rows = payload.get("final_modifiers") or []
    if not rows:
        return []
    victim = _unit_name(context, victim_id) if victim_id else None
    attacker_name = _unit_name(context, attacker) if attacker else None
    lines: list[str] = []
    for row in rows:
        kind = str(row.get("kind", ""))
        label = _FINAL_MODIFIER_LABELS.get(kind)
        if label is None:
            continue
        text = label[0]
        source_owner_id = row.get("applied_by") or row.get("owner_id")
        source_owner = (
            _unit_name(context, source_owner_id) if source_owner_id else None
        )
        skill_id = row.get("source_skill_id")
        if skill_id:
            source_text = f"【{skill_names.get(skill_id, skill_id)}】"
        elif row.get("source_state_id"):
            state_name = _STATE_NAMES.get(row["source_state_id"])
            source_text = f"【{state_name}】" if state_name else ""
        else:
            source_text = ""
        before = float(row.get("input_damage") or 0.0)
        after = float(row.get("output_damage") or 0.0)
        pct = (abs(after - before) / before * 100) if before > 1e-9 else 0.0
        direction = "增加" if "增加" in text else "降低"
        if "受到" in text:
            who = victim or source_owner
            body = f"{who}受到的伤害{direction}{pct:.2f}%（真实降低数值）"
        else:
            who = attacker_name or source_owner
            body = f"{who}造成伤害{direction}{pct:.2f}%"
        if source_owner and source_text:
            lines.append(f"由于{source_owner}的{source_text}的作用，{body}")
        else:
            lines.append(body)
        # v5.24：警戒行紧跟其增减伤行（用户逐字句式）——
        # 「a的【警戒】消耗一层（剩余y层）」。
        consumed = row.get("alert_consumed") or {}
        if consumed:
            who = (
                _unit_name(context, consumed.get("owner_id"))
                if consumed.get("owner_id") else (victim or source_owner)
            )
            remaining = consumed.get("remaining_uses")
            if isinstance(remaining, int) and remaining > 0:
                lines.append(
                    f"{who}的【警戒】消耗{consumed.get('consumed', 1)}层"
                    f"（剩余{remaining}层）"
                )
            else:
                lines.append(
                    f"{who}的【警戒】消耗{consumed.get('consumed', 1)}层并失去"
                )
    return lines


def _append_attribute_lines(
    base: str,
    event_type,
    payload: dict,
    target: str,
    source_text: str = "",
    context=None,
    prefix: str = "",
) -> str:
    extra = _attribute_change_lines(
        event_type, payload, target, source_text, context=context
    )
    if payload.get("stolen_from") and event_type is EventType.STATE_APPLIED:
        # 偷取获得侧专行已含完整前缀，不与 base 拼接。
        return "\n".join(extra) if extra else base
    if not extra:
        note = _suppression_note_text(payload)
        if note:
            return f"{prefix}{base}{note}"
        # v4.90：无属性变化的状态行补「由于X的【Y】的作用」归因；带属性
        # 变化的行保持行尾「（来源 X，Y）」后缀不变。
        return f"{prefix}{base}"
    changes = payload.get("attribute_changes") or {}
    if changes.get("cause") == "EFFECTIVENESS":
        # v4.90：伪报/破坏等"效果失效"成行——前缀只挂状态行首。
        return "\n".join([f"{prefix}{base}", *extra])
    return f"{base}：{extra[0]}"


def _dot_penalty_event_text(context, payload, actor: str) -> str | None:
    """dot_penalty 状态结算（DAMAGE_DEALT）的数据驱动措辞。

    数值来源是 DOT 施加者，但事件归属为 DOT 持有者自身；措辞取
    dot_penalty 效果的 report_note，DOT 中文名取自其 state_id 的状态定义。
    """

    source_state_id = payload.get("source_state_id")
    if not source_state_id:
        return None
    definition = get_special_state_def(source_state_id)
    if definition is None:
        return None
    for effect in definition.effects:
        if effect.kind != EFFECT_DOT_PENALTY:
            continue
        note = effect.report_note
        if not note:
            return None
        dot_definition = context.states.get_definition(effect.penalty_state_id)
        dot_name = dot_definition.name if dot_definition is not None else effect.penalty_state_id
        damage = payload.get("damage", "?")
        return (
            f"{actor}（{dot_name}状态的持有者）{note}，"
            f"额外损失 {damage} 兵力"
        )
    return None


def _rejected_state_names(context, payload_list) -> str:
    """被拦截申请的状态名（去重、保序）；属性修饰统一叫"属性降低"。"""

    names: list[str] = []
    for payload in payload_list:
        state_id = payload.get("state_id")
        if state_id == "runtime_attribute_bonus":
            name = "属性降低"
        else:
            name = _state_text(state_id, context)
        if name not in names:
            names.append(name)
    return "、".join(names)


def _rejection_text(context, event, target, payload) -> str | None:
    """刚毅 / 洞察拦截的战报行（2026-11-26）。

    文案（用户逐字规定）：``由于 XX 的刚毅，缴械 对 XX 无效。``。
    同一施加组（标签 + 批次）的多个申请被拦下时只出一行，落在该组
    **最后一条**被拒事件上（此刻组内状态名已收齐）：
    ``由于 XX 的刚毅，缴械、技穷 对 XX 无效。``
    援护冲突（GUARD_ALREADY_PRESENT）与通用免疫不属于"无效"，不渲染。
    战报在战斗结束后渲染（历史完整），可直接回看同组事件。
    """

    reason = payload.get("reason")
    if reason not in ("GANG_YI_PROTECTION", "INSIGHT_PROTECTION"):
        return None
    holder = "刚毅" if reason == "GANG_YI_PROTECTION" else "洞察"
    group = payload.get("admission_group")
    batch = payload.get("admission_batch")
    members = [payload]
    if group is not None and batch is not None:
        members = [
            item.payload
            for item in context.event_bus.history
            if item.event_type is EventType.STATE_APPLICATION_REJECTED
            and item.target_id == event.target_id
            and item.payload.get("reason") == reason
            and item.payload.get("admission_group") == group
            and item.payload.get("admission_batch") == batch
        ]
        # 同组里最后一条被拒的成员才出整组的行，其余成员不渲染。
        last_sequence = max(
            item.sequence
            for item in context.event_bus.history
            if item.event_type is EventType.STATE_APPLICATION_REJECTED
            and item.payload.get("admission_group") == group
            and item.payload.get("admission_batch") == batch
            and item.payload.get("reason") == reason
        )
        if event.sequence != last_sequence:
            return None
    return (
        f"由于 {target} 的{holder}，{_rejected_state_names(context, members)} 对 {target} 无效。"
    )


# 隐藏记录状态（v4.87 龙胆口径）：框架内部记账（首层快照等），任何
# 状态事件都不渲染。
_HIDDEN_STATE_IDS = frozenset({"long_dan_first_mark"})


def format_event(event, context, skill_names: dict[str, str] | None = None) -> str | None:
    """把一条引擎事件格式化成中文战报行；None 表示不渲染。"""

    skill_names = skill_names or {}
    actor = _unit_name(context, event.actor_id)
    target = _unit_name(context, event.target_id)
    round_no = event.round_no
    payload = event.payload
    event_type = event.event_type
    if payload.get("state_id") in _HIDDEN_STATE_IDS:
        return None
    source_text = _source_text(
        context, payload, skill_names, fallback_actor_id=event.actor_id
    )

    if event_type is EventType.BATTLE_STARTED:
        return f"战斗开始，最大回合数 {payload.get('max_rounds', '?')}。"

    if event_type is EventType.ROUND_STARTED:
        return f"—— 第 {round_no} 回合 ——"

    if event_type is EventType.ACTION_ORDER_DECIDED:
        order = payload.get("order", [])
        names = " → ".join(_unit_name(context, unit_id) for unit_id in order)
        return f"第 {round_no} 回合行动顺序：{names}"

    if event_type is EventType.UNIT_ACTION_STARTED:
        return f"{actor} 开始行动"

    if event_type is EventType.UNIT_ACTION_ENDED:
        return f"{actor} 行动结束"

    if event_type is EventType.NORMAL_ATTACK:
        return f"{actor} 对 {target} 发动普通攻击"

    if event_type is EventType.DAMAGE_DEALT:
        penalty_text = _dot_penalty_event_text(context, payload, actor)
        if penalty_text is not None:
            return penalty_text

        if payload.get("sourceless"):
            # 无来源传递伤害（v4.79 铁索连环）：文案 2026-12-04 用户逐字给定。
            if payload.get("barrier_zero"):
                return f"由于【抵御】的效果，{target} 因【铁索连环】损失的兵力为0。"
            damage = payload.get("damage", "?")
            return f"由于【铁索连环】的效果， {target} 损失了{damage}兵力"

        def _damage_source() -> str:
            skill_id = payload.get("source_skill_id")
            if skill_id:
                return f"【{skill_names.get(skill_id, skill_id)}】"
            # 持续伤害跳伤：来源是状态而非普攻（此前误标成"普通攻击"，
            # 水攻跳伤曾被读成普攻数值过低的错觉来源之一）。
            state_id = payload.get("source_state_id")
            if state_id:
                state_name = _STATE_NAMES.get(state_id)
                if state_name:
                    return f"【{state_name}】"
                if skill_names.get(state_id):
                    return f"【{skill_names[state_id]}】"
            return "普通攻击"

        # 换执行者（v4.85，用户口径）：group + target_as_actor 的伤害
        # 行动者 ≠ 战法携带者 → "因为{携带者}的【战法】的作用，…"。
        carrier_id = _skill_carrier_id(
            context, payload.get("source_skill_id"),
            getattr(event, "actor_id", None),
        )
        if payload.get("barrier_zero"):
            remain = payload.get("target_remaining_troops", "?")
            if carrier_id:
                carrier = _unit_name(context, carrier_id)
                return (
                    f"因为{carrier}的{_damage_source()}的作用，"
                    f"{actor}对 {target} 的伤害被抵御"
                    f"（伤害降为 0，剩余 {remain}）"
                )
            return (
                f"{actor} 的{_damage_source()}对 {target} 的伤害被抵御"
                f"（伤害降为 0，剩余 {remain}）"
            )
        damage = payload.get("damage", "?")
        remain = payload.get("target_remaining_troops", "?")
        if carrier_id:
            carrier = _unit_name(context, carrier_id)
            main_line = (
                f"因为{carrier}的{_damage_source()}的作用，"
                f"{actor}对 {target} 造成 {damage} 点兵力伤害"
                f"（剩余 {remain}）"
            )
        else:
            main_line = (
                f"{actor} 的{_damage_source()}对 {target} 造成 {damage} 点兵力伤害"
                f"（剩余 {remain}）"
            )
        # v5.24：最终增减伤逐条描述行（用户裁决）——只要这个伤害受到了
        # 最终增减伤的作用，就在伤害行后按作用顺序一条条列出：
        # 「由于a的【XX】的作用，a受到的伤害降低xx.xx%（真实降低数值）」/
        # 「由于b的【XX】的作用，b造成伤害增加xx.xx%」。
        # 受方行主语=伤害目标（event.target_id）、攻方行主语=伤害来源；
        # 行内「由于{owner}的【来源】的作用」的 owner=状态施加者。
        modifier_lines = _final_modifier_lines(
            context, payload, skill_names,
            attacker=event.actor_id, victim_id=event.target_id,
        )
        if modifier_lines:
            return "\n".join([main_line, *modifier_lines])
        return main_line

    if event_type is EventType.DAMAGE_PREVENTED:
        if payload.get("reason_state_id") == "evasion":
            return f"{actor} 对 {target} 的伤害被规避"
        return f"{target} 免疫了来自 {actor} 的伤害"

    if event_type is EventType.STATE_APPLICATION_REJECTED:
        if (
            payload.get("state_id") == "intimidation"
            and payload.get("reason_rule_id")
            == "690222_INTIMIDATION_EMPTY_ELIGIBLE_POOL_UNSUPPORTED"
        ):
            return f"{target} 的战法均已失效，【威慑】施加失败"
        if payload.get("reason") == "REAPPLY_ALREADY_HELD":
            # 重施裁决（v4.62）：不可叠加、不可刷新的状态已持有（含失效中）
            # 时的重复施加（文案 2026-11-29 用户确认）。
            label = _state_text(payload.get("state_id"), context)
            return f"{target} 已持有【{label}】，施加无效。"
        if payload.get("reason") == "ESCORT_SOURCE_PRESENT":
            # 护卫来源限制（v5.12 用户口径）：正在给他人当护卫的单位
            # 不可被施加护卫（防互为护卫循环）。
            return f"{target} 正在护卫他人，无法获得【护卫】。"
        return _rejection_text(context, event, target, payload)

    if event_type is EventType.DIRECT_TROOP_LOSS:
        loss = payload.get("actual_loss", payload.get("amount", "?"))
        return f"{target} 直接损失 {loss} 兵力"

    if event_type is EventType.TROOPS_RECOVERED:
        recovery = payload.get("actual_recovery", "?")
        # 治疗转移（v4.88，用户口径）：被 heal_transfer（移花接木）转出的
        # 治疗按转移战法归因——原治疗战法不出现，避免「敌军战法治疗我军」
        # 的误读；优先级高于换执行者 / 普通句式。
        if payload.get("transfer_skill_id"):
            skill_id = payload["transfer_skill_id"]
            return (
                f"由于【{skill_names.get(skill_id, skill_id)}】的作用，"
                f"{actor}为{target}恢复{recovery}兵力"
            )
        # 换执行者（v4.85，用户口径）：执行者 ≠ 战法携带者 → 新句式；
        # 执行者 = 事件 actor（治疗事件的 source_id 是来源武将——两者
        # 在换执行者场景不同：source=携带者、actor=执行者）。
        heal_carrier = _skill_carrier_id(
            context, payload.get("source_skill_id"),
            getattr(event, "actor_id", None),
        )
        if heal_carrier:
            skill_id = payload.get("source_skill_id")
            return (
                f"因为{_unit_name(context, heal_carrier)}的"
                f"【{skill_names.get(skill_id, skill_id)}】的作用，"
                f"{actor}使 {target} 恢复 {recovery} 兵力"
            )
        return f"{target} 恢复 {recovery} 兵力{source_text or f'（来源 {actor}）'}"

    if event_type is EventType.RECOVERY_PREVENTED:
        # 治疗转移（v4.88，用户口径）：转移目标被禁疗拦截 → 逐字句式；
        # 未带转移标记的禁疗维持原行。
        if payload.get("transfer_skill_id"):
            return (
                f"由于{target}处于禁疗状态，"
                f"本次【{skill_names.get(payload['transfer_skill_id'], payload['transfer_skill_id'])}】无效。"
            )
        return f"{target} 的治疗被阻止"

    if event_type is EventType.STATE_APPLIED:
        # v5.35（装备阶段）：装备属性状态（builder 装备处理器施加，来源
        # skill_id 带 "equipment:" 前缀、无对应 SkillRuntime）不出标准
        # 「获得状态【属性修饰】」行——装备处理器已先出「X 因为 装备名
        # 的作用，…」属性行（契约 C9）。破坏封印/恢复的 EFFECTIVENESS
        # 差分行照常渲染。
        if (
            payload.get("state_id") == "runtime_attribute_bonus"
            and str(payload.get("source_skill_id") or "").startswith(
                "equipment:"
            )
            and (payload.get("attribute_changes") or {}).get("cause")
            != "EFFECTIVENESS"
        ):
            return None
        # 威慑重写（v4.57）：施加行展示被绑定的失效战法（逐字文案）。
        if payload.get("state_id") == "intimidation":
            bound = _intimidation_bound_skill_text(payload, skill_names)
            prefix = _state_source_prefix(context, payload, skill_names)
            if bound:
                return f"{prefix}{target} 获得状态【威慑】：【{bound}】失效"
            return f"{prefix}{target} 获得状态【威慑】"
        label = _state_text(payload.get("state_id"), context)
        base = f"{target} 获得状态【{label}】{_remaining_layers_text(payload) or ''}"
        return _append_attribute_lines(
            base, event_type, payload, target, source_text, context=context,
            prefix=_state_source_prefix(context, payload, skill_names),
        )

    if event_type is EventType.STATE_USE_CONSUMED:
        # v5.24：警戒消耗行改由 DAMAGE_DEALT 后缀派生（行序紧跟伤害行），
        # 独立事件行不再渲染警戒；其余 uses 状态（抵御）照旧。
        if payload.get("state_id") == "vigilance":
            return None
        label = _state_text(payload.get("state_id"), context)
        consumed = payload.get("consumed_uses", 1)
        remaining = payload.get("remaining_uses")
        if remaining == 0:
            return f"{target} 的【{label}】消耗最后 {consumed} 层并失去"
        return f"{target} 的【{label}】消耗 {consumed} 层（剩余 {remaining} 层）"

    if event_type is EventType.STATE_REFRESHED:
        label = _state_text(payload.get("state_id"), context)
        base = f"{target} 的状态【{label}】被刷新"
        remaining = _remaining_layers_text(payload)
        if remaining:
            base += remaining
        return _append_attribute_lines(
            base, event_type, payload, target, source_text, context=context,
            prefix=_state_source_prefix(context, payload, skill_names),
        )

    if event_type is EventType.STATE_REMOVED:
        reason = payload.get("removal_reason")
        if reason == "CONSUMED":
            # 消耗最后 1 层时 remove(reason="CONSUMED")，由 STATE_USE_CONSUMED 行负责展示。
            return None
        # 威慑重写（v4.57）：净化/驱散解除封禁（逐字文案；威慑是减益，
        # 只会被净化类操作移除）。
        if payload.get("state_id") == "intimidation":
            bound = _intimidation_bound_skill_text(payload, skill_names)
            base = f"{target} 的状态【威慑】被净化"
            if bound:
                base = f"{base}：【{bound}】恢复生效"
            extra = _seal_change_lines(payload, event_type, context, skill_names)
            return "\n".join([base, *extra]) if extra else base
        label = _state_text(payload.get("state_id"), context)
        if reason == "CLEANSE":
            base = f"{target} 的状态【{label}】被净化"
        elif reason == "DISPEL":
            base = f"{target} 的状态【{label}】被驱散"
        elif reason == "TRANSITION":
            base = f"{target} 的【{label}】结束（转换为后续形态）"
        elif reason == "MOVE":
            base = f"{target} 的状态【{label}】被转移"
        else:
            base = f"{target} 的状态【{label}】被移除"
        return _append_attribute_lines(
            base, event_type, payload, target, source_text, context=context
        )

    if event_type is EventType.STATE_TRANSITIONED:
        label = _state_text(payload.get("state_id"), context)
        base = f"{target} 的【{label}】结束（转换为后续形态）"
        return _append_attribute_lines(
            base, event_type, payload, target, source_text, context=context
        )

    if event_type is EventType.STATE_TRANSFERRED:
        label = _state_text(payload.get("state_id"), context)
        base = f"{target} 的状态【{label}】被转移"
        return _append_attribute_lines(
            base, event_type, payload, target, source_text, context=context
        )

    if event_type is EventType.STATE_EXPIRED:
        # 威慑重写（v4.57）：到期解除封禁（逐字文案）。
        if payload.get("state_id") == "intimidation":
            bound = _intimidation_bound_skill_text(payload, skill_names)
            base = f"{target} 的状态【威慑】到期"
            if bound:
                base = f"{base}：【{bound}】恢复生效"
            extra = _seal_change_lines(payload, event_type, context, skill_names)
            return "\n".join([base, *extra]) if extra else base
        label = _state_text(payload.get("state_id"), context)
        base = f"{target} 的状态【{label}】到期"
        remaining = _remaining_layers_text(payload)
        if remaining:
            base += f"{remaining}未消耗"
        return _append_attribute_lines(
            base, event_type, payload, target, source_text, context=context
        )

    if event_type is EventType.ACTION_BLOCKED:
        reason = payload.get("reason")
        state_id = payload.get("reason_state_id")
        if state_id:
            return f"{actor} 的行动被【{_state_text(state_id, context)}】阻止"
        return f"{actor} 的行动被阻止（{reason or '未知原因'}）"

    if event_type is EventType.COUNTER_EXECUTE:
        return f"{actor} 发动反击"

    if event_type is EventType.UNIT_DEFEATED:
        return f"※ {target} 兵力归零，无法继续战斗"

    if event_type is EventType.ROUND_ENDED:
        troop_text = "，".join(
            f"{team_id}队 {troops}"
            for team_id, troops in payload.get("team_troops", {}).items()
        )
        return f"第 {round_no} 回合结束（剩余兵力：{troop_text}）"

    if event_type is EventType.BATTLE_ENDED:
        winner = payload.get("winner_team_id")
        reason = payload.get("reason")
        reason_text = _END_REASON_NAMES.get(reason, str(reason))
        if winner is None:
            return f"战斗结束：平局（{reason_text}）"
        return f"战斗结束：{winner} 队获胜（{reason_text}）"

    if event_type is EventType.PHASE_ENTERED:
        phase = payload.get("phase")
        return f"[阶段] {_PHASE_NAMES.get(phase, phase)}"

    if event_type is EventType.BATTLE_NOTE:
        # 威慑重写（v4.57）：施加封禁后的"效果失效"行（结构化转发）。
        if payload.get("intimidation_seal_changes"):
            lines = _seal_change_lines(
                payload, EventType.STATE_APPLIED, context, skill_names
            )
            return "\n".join(lines) if lines else None
        message = str(payload.get("message") or "").strip()
        return message or None

    return None


def format_cast(record: SkillCastRecord, context) -> str:
    """把一次主动/突击战法释放格式化成战报行。"""

    target_ids = record.damage_target_ids or record.target_ids
    # 按每次命中逐个展示（可重复），重复目标不去重。
    targets = "、".join(_unit_name(context, unit_id) for unit_id in target_ids)
    target_text = f"，目标：{targets}" if targets else ""

    detail_parts: list[str] = []
    if record.damage_total:
        detail_parts.append(f"造成 {record.damage_total} 兵力伤害")
    if record.recovery_total:
        detail_parts.append(f"治疗 {record.recovery_total} 兵力")
    if record.applied_states:
        unique_states = tuple(dict.fromkeys(record.applied_states))
        states = "、".join(_state_text(state, context) for state in unique_states)
        detail_parts.append(f"施加状态 {states}")
    detail_text = f"，{'，'.join(detail_parts)}" if detail_parts else ""

    if record.status == "PREPARING":
        if detail_text:
            return (
                f"{record.actor_name} 发动【{record.skill_name}】"
                f"{target_text}{detail_text}，进入准备"
            )
        return f"{record.actor_name} 准备发动【{record.skill_name}】"
    if record.status == "PREPARED_ACTIVATED":
        return (
            f"{record.actor_name} 的【{record.skill_name}】准备完成，发动"
            f"{target_text}{detail_text}"
        )
    if record.status == "ACTIVATED":
        return f"{record.actor_name} 发动【{record.skill_name}】{target_text}{detail_text}"
    if record.status == "ACTIVATION_FAILED":
        return f"{record.actor_name} 的【{record.skill_name}】未发动"
    if record.status == "NO_VALID_TARGET":
        return f"{record.actor_name} 的【{record.skill_name}】没有可选目标"
    if record.status == "DENIED":
        # 威慑重写（v4.57）：因战法被威慑绑定被拒时，用与触发器停发一致
        # 的文案（逐字，2026-11-28 用户确认）。
        if _cast_sealed_by_intimidation(record, context):
            return (
                f"因为{record.actor_name}的威慑效果，"
                f"{record.skill_name}无法发动"
            )
        return f"{record.actor_name} 的【{record.skill_name}】被阻止（状态限制）"
    return f"{record.actor_name} 的【{record.skill_name}】结算：{record.status}"


# v5.35（契约 C9）：装备槽战法的发动头「X 发动特技【Y】」（发布于
# skill_trigger_system._publish_activation_note / _publish_skill_note）。
_EQUIPMENT_CAST_HEAD_RE = re.compile(r"^(.+) 发动特技【(.+?)】$")


def _equipment_cast_head(event, skill_names: dict[str, str]) -> dict | None:
    """识别「X 发动特技【Y】」发动头；返回合并窗口描述（None = 非发动头）。

    skill_id 优先取事件 payload（发布方附带）；缺省时按战法名反查。
    """

    if event.event_type is not EventType.BATTLE_NOTE:
        return None
    payload = event.payload or {}
    match = _EQUIPMENT_CAST_HEAD_RE.match(str(payload.get("message") or ""))
    if match is None:
        return None
    owner_id = event.actor_id
    skill_id = payload.get("skill_id")
    if not skill_id:
        skill_name = match.group(2)
        for candidate_id, candidate_name in skill_names.items():
            if candidate_name == skill_name:
                skill_id = candidate_id
                break
    return {
        "owner_id": owner_id,
        "owner_name": match.group(1),
        "skill_id": skill_id,
        "head": match.group(0),
        "clauses": [],
    }


def _is_equipment_cast_effect(event, owner_id, skill_id) -> bool:
    """事件是否归属当前发动头（同一特技 × 同一来源武将的效果事件）。"""

    if skill_id is None:
        return False
    payload = event.payload or {}
    if payload.get("source_skill_id") != skill_id:
        return False
    return (
        payload.get("source_id") == owner_id
        or payload.get("owner_id") == owner_id
        or event.actor_id == owner_id
    )


def _equipment_cast_clause(event, context, owner_id):
    """把发动头归属的效果事件渲染成「效果子句」。

    返回 ``(子句文本, 是否作用于发动者自己)``——作用于自己的子句**不带**
    名字前缀（前缀由 ``flush_cast`` 按整行统一决定：只要有一条效果作用于
    别人，作用于自己的也带名字——第三轮实测返工 2026-12-26）；作用于别人
    的子句文本已带名字。``cast_note`` 子句是描述性文字、没有目标结构：
    ``self`` 位返回 ``None``（不参与整行判定、永不加前缀）。特殊返回：
    ``""`` = 属性修饰无净变化（静默跳过）；``None`` = 无专用子句（事件按
    原样成行）。
    """

    payload = event.payload or {}
    event_type = event.event_type
    if event_type is EventType.BATTLE_NOTE and payload.get("cast_note"):
        # v5.35（主会话实测返工）：register_state_modifier 的 note 子句
        # （描述性文字，不参与整行名字判定）。
        return (str(payload["cast_note"]), None)
    if event_type in (EventType.STATE_APPLIED, EventType.STATE_REFRESHED):
        target_id = payload.get("owner_id") or event.target_id
        is_self = target_id == owner_id
        if payload.get("state_id") == "runtime_attribute_bonus":
            text = _attribute_change_text(payload)
            if text:
                # v5.35 第四轮实测返工：作用于别人的属性文本同样以目标名字
                # 开头（道纲混合行的于吉 / 华佗子句），与前几类子句同写法。
                if is_self:
                    return (text, True)
                return (f"{_unit_name(context, target_id)} {text}", False)
            # 属性修饰无净变化（同种覆盖刷新等）：不出子句也不另起一行。
            return ""
        label = _state_text(payload.get("state_id"), context)
        clause = (
            f"获得状态【{label}】{_remaining_layers_text(payload) or ''}"
            if is_self
            else (
                f"{_unit_name(context, target_id)} "
                f"获得状态【{label}】{_remaining_layers_text(payload) or ''}"
            )
        )
        return (clause, is_self)
    if event_type is EventType.TROOPS_RECOVERED:
        target_id = event.target_id
        recovery = payload.get("actual_recovery", "?")
        if target_id == owner_id:
            return (f"恢复 {recovery} 兵力", True)
        return (f"为 {_unit_name(context, target_id)} 恢复 {recovery} 兵力", False)
    if event_type is EventType.DAMAGE_DEALT:
        target_id = event.target_id
        damage = payload.get("damage", 0)
        return (
            f"对 {_unit_name(context, target_id)} 造成 {damage} 点兵力伤害",
            False,
        )
    return None


def render_report(context, records: list[SkillCastRecord]) -> str:
    """把引擎事件与战法释放记录合并为完整中文战报。

    v5.35（契约 C9）：装备槽战法的发动头是「X 发动特技【Y】」——本次
    发动的全部效果并入同一行，用「；」连接。省不省名字由整行决定
    （第三轮实测返工 2026-12-26）：效果全部作用于发动者自己时省略名字；
    只要有一条作用于别人，作用于自己的子句也带名字。非装备槽战法的
    句式与逐行渲染一律不变。
    """

    lines: list[tuple[int, int, str]] = []
    names = _skill_names(context)
    cast: dict | None = None

    def flush_cast() -> None:
        nonlocal cast
        if cast is None:
            return
        text = cast["head"]
        if cast["clauses"]:
            # 子句条目为 (文本, self 标记)：True=作用于自己（文本不带名字）、
            # False=作用于别人（文本已带名字）、None=cast_note（描述性
            # 文字，不参与判定、永不加前缀）。
            mixed = any(
                is_self is False for _clause, is_self in cast["clauses"]
            )
            rendered = []
            for clause_text, is_self in cast["clauses"]:
                if is_self and mixed:
                    rendered.append(f"{cast['owner_name']} {clause_text}")
                else:
                    rendered.append(clause_text)
            text = f"{text}，{'；'.join(rendered)}"
        lines.append((cast["sequence"], 0, text))
        cast = None

    for event in context.event_bus.history:
        if cast is not None and _is_equipment_cast_effect(
            event, cast["owner_id"], cast["skill_id"]
        ):
            clause = _equipment_cast_clause(event, context, cast["owner_id"])
            if clause == "":
                # 归属本特技但无净变化的事件（属性修饰覆盖刷新）：静默
                # 跳过，不参与整行名字判定。
                continue
            if clause is not None:
                cast["clauses"].append(clause)
                continue
            # clause is None：归属本特技但没有专用子句文案的事件：按原样
            # 成行（先收束合并行，保持行序）。
            text = format_event(event, context, names)
            if text is not None:
                flush_cast()
                lines.append((event.sequence, 0, text))
            continue
        head = _equipment_cast_head(event, names)
        if head is not None:
            flush_cast()
            head["sequence"] = event.sequence
            cast = head
            continue
        flush_cast()
        text = format_event(event, context, names)
        if text is not None:
            lines.append((event.sequence, 0, text))
        if (
            event.event_type is EventType.PHASE_ENTERED
            and (event.payload or {}).get("phase") == "PRE_BATTLE"
        ):
            metadata = getattr(context, "metadata", None) or {}
            for note in metadata.get("pre_battle_attribute_notes") or ():
                lines.append((event.sequence, 0, note))
    flush_cast()
    for record in records:
        lines.append((record.sequence, 1, format_cast(record, context)))

    lines.sort(key=lambda item: (item[0], item[1]))
    return "\n".join(text for _, _, text in lines)


def summarize(context, records: list[SkillCastRecord], result=None) -> dict:
    """聚合战斗统计（单位 / 队伍 / 战法 / 普通攻击）。"""

    units: dict[str, dict] = {}
    teams: dict[str, dict] = {}
    for unit in context.units.values():
        units[unit.unit_id] = {
            "unit_id": unit.unit_id,
            "name": unit.name,
            "team_id": unit.team_id,
            "max_troops": unit.max_troops,
            "final_troops": unit.troops,
            "damage_dealt": 0,
            "damage_taken": 0,
            "troops_recovered": 0,
            "defeated_round": None,
            "normal_attacks": 0,
            "normal_attack_damage": 0,
            # 当前倒戈/攻心等恢复都有 source_skill_id，只计入来源战法，普攻不双计。
            # 后续无来源战法的装备/缘分伤害后恢复，才按触发伤害来源归入战法或普攻。
            "normal_attack_recovery": 0,
            "skills": {},
        }
        teams.setdefault(
            unit.team_id,
            {
                "team_id": unit.team_id,
                "damage_dealt": 0,
                "damage_taken": 0,
                "troops_recovered": 0,
                "final_troops": 0,
            },
        )

    skill_names = _skill_names(context)
    for runtime in context.skill_runtimes.values():
        owner = units.get(runtime.owner_id)
        if owner is None:
            continue
        definition = runtime.definition
        owner["skills"].setdefault(
            definition.skill_id,
            _new_skill_entry(
                definition.skill_id,
                definition.name,
                _skill_type_value(definition),
                _skill_slot_value(runtime),
            ),
        )

    def ensure_skill(owner_id: str | None, skill_id: str | None) -> dict | None:
        if not owner_id or not skill_id:
            return None
        resolved_owner_id = _skill_owner_id(context, skill_id, owner_id)
        owner = units.get(resolved_owner_id or "")
        if owner is None:
            return None
        entry = owner["skills"].get(skill_id)
        if entry is None:
            entry = _new_skill_entry(
                skill_id,
                skill_names.get(skill_id, skill_id),
                "UNKNOWN",
            )
            owner["skills"][skill_id] = entry
        return entry

    trigger_keys: set[tuple] = set()

    def mark_trigger(entry: dict | None, event) -> None:
        if entry is None or entry["type"] in ("ACTIVE", "ASSAULT"):
            return
        key = (
            id(entry),
            event.round_no,
            event.phase,
        )
        if key in trigger_keys:
            return
        trigger_keys.add(key)
        entry["trigger_count"] += 1

    for record in records:
        owner = units.get(record.actor_id)
        if owner is None:
            continue
        entry = owner["skills"].get(record.skill_id)
        if entry is None:
            entry = _new_skill_entry(
                record.skill_id,
                record.skill_name,
                record.skill_type,
            )
            owner["skills"][record.skill_id] = entry
        entry["casts"] += 1
        if record.status in ("ACTIVATED", "PREPARED_ACTIVATED"):
            entry["activations"] += 1
        # 伤害/治疗由下方事件按 source_skill_id 汇总；记录只负责发动次数。

    for event in context.event_bus.history:
        payload = event.payload
        source_skill_id = payload.get("source_skill_id") or payload.get(
            "new_source_skill_id"
        )
        source_owner_id = (
            payload.get("source_id")
            or payload.get("new_source_id")
            or event.actor_id
            or payload.get("credit_owner")
        )

        if event.event_type is EventType.DAMAGE_DEALT:
            damage = int(payload.get("damage", 0) or 0)
            # 无来源传递伤害（v4.79 铁索）：事件 actor_id 为空，统计按
            # credit_owner 记施加者名下（口径 2026-12-04：计入战报总结）。
            attacker = units.get(
                event.actor_id or payload.get("credit_owner") or ""
            )
            if attacker is not None:
                attacker["damage_dealt"] += damage
                teams[attacker["team_id"]]["damage_dealt"] += damage
            defender = units.get(event.target_id or "")
            if defender is not None:
                defender["damage_taken"] += damage
                teams[defender["team_id"]]["damage_taken"] += damage

            if source_skill_id:
                entry = ensure_skill(source_owner_id, source_skill_id)
                if entry is not None:
                    entry["damage"] += damage
                    mark_trigger(entry, event)
            elif payload.get("source_type") == "NORMAL_ATTACK" and attacker:
                attacker["normal_attack_damage"] += damage

        elif event.event_type is EventType.TROOPS_RECOVERED:
            recovery = int(payload.get("actual_recovery", 0) or 0)
            healed = units.get(event.target_id or "")
            if healed is not None:
                healed["troops_recovered"] += recovery
                teams[healed["team_id"]]["troops_recovered"] += recovery

            # 治疗转移（v4.88，用户口径 3）：被 heal_transfer（移花接木）
            # 转出的治疗**算转移战法造成的治疗**——计入移花接木条目（施加者
            # 名下）；原战法条目只含持有者保留部分。受益武将/队伍按受益者
            # 记（上方），不受转移影响。
            if payload.get("transfer_skill_id"):
                entry = ensure_skill(
                    payload.get("transfer_source_id"),
                    payload["transfer_skill_id"],
                )
                if entry is not None:
                    entry["recovery"] += recovery
                continue
            if source_skill_id:
                entry = ensure_skill(source_owner_id, source_skill_id)
                if entry is not None:
                    entry["recovery"] += recovery
                    mark_trigger(entry, event)

        elif event.event_type is EventType.NORMAL_ATTACK:
            attacker = units.get(event.actor_id or "")
            if attacker is not None:
                attacker["normal_attacks"] += 1

        elif event.event_type is EventType.STATE_APPLIED:
            if source_skill_id:
                mark_trigger(
                    ensure_skill(source_owner_id, source_skill_id),
                    event,
                )

        elif event.event_type is EventType.UNIT_DEFEATED:
            defeated = units.get(event.target_id or "")
            if defeated is not None and defeated["defeated_round"] is None:
                defeated["defeated_round"] = event.round_no

    for unit in units.values():
        teams[unit["team_id"]]["final_troops"] += unit["final_troops"]
        # v5.32 统计表（网页端结果弹窗，前端按这些键名取数）：
        # - skill_damage：非普攻杀敌（战法直伤、持续伤害、反击、铁索
        #   传递等都记在 damage_dealt 里但不在 normal_attack_damage 里）；
        # - recovery_dealt：治疗输出总量（与被治疗量 troops_recovered 方向
        #   相反；normal_attack_recovery 当前恒 0，仍并入求和保持口径完整）；
        # - wounded_troops：战斗结束时刻的伤兵池（阵亡单位为 0）。
        unit["skill_damage"] = int(
            unit["damage_dealt"] - unit["normal_attack_damage"]
        )
        unit["recovery_dealt"] = int(
            unit["normal_attack_recovery"]
            + sum(skill["recovery"] for skill in unit["skills"].values())
        )
        unit["wounded_troops"] = int(
            context.units[unit["unit_id"]].wounded_troops or 0
        )

    skills: dict[str, dict] = {}
    for record in records:
        entry = skills.setdefault(
            record.skill_id,
            _new_skill_entry(
                record.skill_id,
                record.skill_name,
                record.skill_type,
            ),
        )
        entry["casts"] += 1
        if record.status in ("ACTIVATED", "PREPARED_ACTIVATED"):
            entry["activations"] += 1
        entry["damage"] += record.damage_total
        entry["recovery"] += record.recovery_total

    # 指挥/被动/兵种/阵法没有 SkillCastRecord，按事件来源补入全局统计。
    for unit in units.values():
        for skill in unit["skills"].values():
            if skill["type"] in ("ACTIVE", "ASSAULT"):
                continue
            entry = skills.setdefault(
                skill["skill_id"],
                _new_skill_entry(
                    skill["skill_id"],
                    skill["name"],
                    skill["type"],
                ),
            )
            entry["trigger_count"] += skill["trigger_count"]
            entry["damage"] += skill["damage"]
            entry["recovery"] += skill["recovery"]

    battle = {
        "winner_team_id": getattr(result, "winner_team_id", None),
        "reason": getattr(getattr(result, "reason", None), "value", None),
        "rounds_completed": getattr(result, "rounds_completed", None),
        "final_troops": dict(getattr(result, "final_troops", {}) or {}),
    }

    return {
        "battle": battle,
        "units": units,
        "teams": teams,
        "skills": skills,
        "bonds": list(context.metadata.get("arena_active_bonds") or []),
    }


def render_summary(result, stats: dict) -> str:
    """把统计结果格式化成可打印的中文摘要。"""

    battle = stats["battle"]
    winner = battle["winner_team_id"]
    reason = battle["reason"]
    reason_text = _END_REASON_NAMES.get(reason, str(reason)) if reason else "未知"
    lines = ["", "【战斗结果】"]
    lines.append(
        f"胜方：{winner + ' 队' if winner else '平局'}；"
        f"结束原因：{reason_text}；完成回合：{battle['rounds_completed']}"
    )

    lines.append("")
    lines.append("【队伍统计】")
    for team in stats["teams"].values():
        lines.append(
            f"  {team['team_id']} 队：造成伤害 {team['damage_dealt']}，"
            f"承受伤害 {team['damage_taken']}，治疗 {team['troops_recovered']}，"
            f"剩余兵力 {team['final_troops']}"
        )

    lines.append("")
    lines.append("【武将统计】")
    for unit in stats["units"].values():
        defeated = (
            f"，第 {unit['defeated_round']} 回合阵亡"
            if unit["defeated_round"] is not None
            else ""
        )
        lines.append(
            f"  {unit['name']}（{unit['team_id']} 队）："
            f"承受伤害 {unit['damage_taken']}{defeated}"
        )

        skills = sorted(
            unit.get("skills", {}).values(),
            key=lambda skill: (
                99 if skill.get("slot") is None else skill["slot"],
                skill["name"],
            ),
        )
        if skills:
            lines.append("    战法：")
            for skill in skills:
                skill_type = _skill_type_label(skill["type"])
                slot_label = _skill_slot_label(skill.get("slot"))
                if skill["type"] in ("ACTIVE", "ASSAULT"):
                    usage = f"发动 {skill['activations']}/{skill['casts']} 次"
                else:
                    usage = f"触发 {skill['trigger_count']} 次"
                lines.append(
                    f"      {skill['name']}（{slot_label}，{skill_type}）："
                    f"{usage}，伤害 {skill['damage']}，治疗 {skill['recovery']}"
                )

        lines.append(
            f"    普通攻击：{unit.get('normal_attacks', 0)} 次，"
            f"伤害 {unit.get('normal_attack_damage', 0)}，"
            f"救援 {unit.get('normal_attack_recovery', 0)}"
        )
        lines.append(
            f"    剩余兵力：{unit['final_troops']}/{unit['max_troops']}"
        )

    if stats.get("bonds"):
        lines.append("")
        lines.append("【缘分加成】")
        labels = (
            ("attack", "武力"),
            ("defense", "统率"),
            ("speed", "速度"),
            ("intelligence", "智力"),
        )
        for bond in stats["bonds"]:
            def _fmt(value):
                number = float(value)
                return int(number) if number.is_integer() else number

            parts = [
                f"{label}+{_fmt(bond[key])}"
                for key, label in labels
                if bond.get(key)
            ]
            members = "、".join(bond.get("members", ()))
            lines.append(
                f"  {bond['bond_id']}（{bond['team_id']} 队：{members}）："
                f"{'，'.join(parts)}"
            )

    return "\n".join(lines)

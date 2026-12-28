# -*- coding:utf-8 -*-
"""unit_labels - 武将标签的战斗期查询（v5.35 契约 C3）。

标签在战斗期以 unit_id 集合的形式存放在 ``context.metadata``：

- ``YELLOW_TURBAN_KEY``：黄巾军（``generals.json`` 条目字段
  ``yellow_turban: true``；v5.35 新增标签，数据侧由张角条目起用）；
- ``IMMORTALS_KEY``：仙人（``immortal: true``，既有字段，于吉 / 左慈等）。

集合由 ``builder`` 构建战斗时写入（照 ``arena_general_barbarians`` /
``arena_general_females`` 同一模板）；道纲（P6）、奇门（P5）等特技经
``unit_has_label`` 按集合判定。查不到标签集合、标签名未知或单位不在
集合内时一律返回 False，不抛异常——调用方（含 P5 的延迟导入）在任意
context 形态下都安全。

v5.39（P1「武器种类」）追加 ``WEAPON_KINDS_KEY``：unit_id → 武器种类
id 的映射表（不是集合；只登记带武器的单位），同样由 builder 写入，
``unit_weapon_kind`` 按表查询，未装备武器返回 ``"none"``。
"""

from __future__ import annotations

# builder 写入 context.metadata 的标签集合键
# （与 deferred_damage.BARBARIANS_KEY / FEMALE_GENERALS_KEY 同族命名）。
YELLOW_TURBAN_KEY = "arena_general_yellow_turbans"
IMMORTALS_KEY = "arena_general_immortals"
# v5.39（P1 武器种类）：unit_id → 武器种类 id（sword / blade / pole /
# bow / other；只登记带武器的单位）。
WEAPON_KINDS_KEY = "arena_general_weapon_kinds"

# 合法标签名 → metadata 集合键。
_LABEL_METADATA_KEYS = {
    "yellow_turban": YELLOW_TURBAN_KEY,
    "immortal": IMMORTALS_KEY,
}

# 合法标签名集合（config 解析层校验用，公开导出）。
UNIT_LABEL_NAMES = frozenset(_LABEL_METADATA_KEYS)


def unit_has_label(context, unit_id, label: str) -> bool:
    """判定单位是否带指定武将标签（契约 C3；P5 奇门 / P6 道纲使用）。

    ``label`` 取 ``"yellow_turban"``（黄巾军）/ ``"immortal"``（仙人），
    大小写不敏感。context 未登记标签集合、标签名未知或单位不在集合内时
    返回 False，不抛异常。
    """

    if context is None or not label:
        return False
    metadata = getattr(context, "metadata", None)
    if not metadata:
        return False
    metadata_key = _LABEL_METADATA_KEYS.get(str(label).strip().lower())
    if metadata_key is None:
        return False
    holders = metadata.get(metadata_key)
    if not holders:
        return False
    return unit_id in holders


def unit_weapon_kind(context, unit_id) -> str:
    """查询单位携带武器的种类（v5.39 P1「武器种类」）。

    返回五类 id（sword / blade / pole / bow / other）之一；未装备武器、
    表未登记、unit_id 为空或 context 形态异常时返回 ``"none"``，不抛
    异常（与 ``unit_has_label`` 同一安全口径；分支条件 owner_weapon_kind
    的 "none" 匹配值即来自这里）。
    """

    if context is None or not unit_id:
        return "none"
    metadata = getattr(context, "metadata", None)
    if not metadata:
        return "none"
    kinds = metadata.get(WEAPON_KINDS_KEY)
    if not isinstance(kinds, dict):
        return "none"
    kind = kinds.get(unit_id)
    if isinstance(kind, str) and kind:
        return kind
    return "none"

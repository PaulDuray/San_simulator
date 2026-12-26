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
"""

from __future__ import annotations

# builder 写入 context.metadata 的标签集合键
# （与 deferred_damage.BARBARIANS_KEY / FEMALE_GENERALS_KEY 同族命名）。
YELLOW_TURBAN_KEY = "arena_general_yellow_turbans"
IMMORTALS_KEY = "arena_general_immortals"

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

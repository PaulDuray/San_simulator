# -*- coding:utf-8 -*-
"""removability - 状态可移除性与增益/减益分类。

- 缘分施加的状态：强制不可移除；
- 自定义战法施加的状态：按实例的 ``removable``（显式值；省略时按来源类型推导）。
"""

from __future__ import annotations

from .activation_rules import (
    ARENA_ACTIVATION_DOWN_STATE_ID,
    ARENA_ACTIVATION_UP_STATE_ID,
)
from .damage_rules import (
    ARENA_FINAL_INCOMING_DOWN_STATE_ID,
    ARENA_FINAL_INCOMING_UP_STATE_ID,
    ARENA_INCOMING_DOWN_STATE_ID,
    ARENA_INCOMING_MOD_STATE_ID,
    ARENA_INCOMING_UP_STATE_ID,
    ARENA_INCREASE_STATE_IDS,
    ARENA_MODIFIER_STATE_IDS,
    ARENA_REDUCTION_STATE_IDS,
    ArenaModifierParams,
)
from .special_states import get_special_state_def

BOND_SOURCE_PREFIX = "bond:"

# 控制状态集合（2026-11-23 口径，深藏若虚"行动时处于控制状态"）：
# 震慑/技穷/缴械/混乱/虚弱/禁疗/嘲讽/伪报/挑拨/破坏/捕获；
# v4.97 加入恐惧（fear）——重施 ONCE、source_has_control_state 与
# 刚毅/洞察的负面范围随之含恐惧（引擎侧清单已先行含 fear）。
CONTROL_STATE_IDS = frozenset(
    {
        "stun",
        "silence",
        "disarm",
        "confusion",
        "weakness",
        "healing_ban",
        "taunt",
        "false_report",
        "provoke",
        "equipment_disable",
        "capture",
        "fear",
    }
)

# 状态来源战法类型的"等级"：数值越大，能移除的状态来源范围越广。
# 主动/突击 = 1，指挥 = 2，兵种 = 3，阵法 = 4，被动 = 5。
SKILL_TYPE_REMOVAL_RANK: dict[str, int] = {
    "ACTIVE": 1,
    "ASSAULT": 1,
    "COMMAND": 2,
    "TROOP": 3,
    "FORMATION": 4,
    "PASSIVE": 5,
}

# 未显式写 removable 时，按状态来源战法类型推导的默认值。
DEFAULT_REMOVABLE_SKILL_TYPES = frozenset({"ACTIVE", "ASSAULT", "COMMAND"})


BUFF_STATE_IDS = frozenset(
    {
        "first_strike",
        "sure_hit",
        "defense_pierce",
        "defense_pierce_rate",
        "evasion",
        "barrier",
        "insight",
        "combo",
        "critical",
        "strategy_critical",
        "damage_reduction_pierce",
        "weapon_lifesteal",
        "strategy_lifesteal",
        "jian_xiong",
        "vigilance",
        "first_aid",
        "recuperation",
        # “预备”形态：对持有者是即将落地的恢复，按增益处理。
        "recuperation_prepared",
        "counterattack",
        "cleave",
        "guard",
        # 护卫（v5.09 舍身卫主）：对持有者是增益，可驱散（用户口径）。
        "escort",
        "damage_share",
        "damage_split",
        "ming_ce",
        "jun_ling",
        "immunity",
        "runtime_received_recovery_bonus",
    }
)

DEBUFF_STATE_IDS = frozenset(
    {
        "silence",
        "disarm",
        "confusion",
        "weakness",
        "healing_ban",
        "taunt",
        "provoke",
        "stun",
        "false_report",
        "capture",
        "equipment_disable",
        "intimidation",
        "fear",  # v4.97：恐惧 = 负面状态（可净化，走等级净化机制）
        "ambush",
        "chain_link",
        "burn",
        "flood",
        "poison",
        "rout",
        "sandstorm",
        "rebellion",
        # “预备”形态：对持有者是即将落地的持续伤害，按减益处理。
        "burn_prepared",
        "flood_prepared",
        "poison_prepared",
        "rout_prepared",
        "sandstorm_prepared",
        "rebellion_prepared",
        "heal_transfer",
    }
)


def state_side(state_id: str, runtime_params=None) -> str | None:
    """返回 ``"buff"`` / ``"debuff"`` / ``None``。"""

    # 属性修饰：按 amount 符号分类（负值减益可被净化，也计入"负面状态"）。
    if state_id == "runtime_attribute_bonus":
        amount = getattr(runtime_params, "amount", None)
        if isinstance(amount, (int, float)) and not isinstance(amount, bool):
            if amount > 0:
                return "buff"
            if amount < 0:
                return "debuff"
        return None
    # 通用特殊状态：分类以定义 side 为准。
    special_def = get_special_state_def(state_id)
    if special_def is not None:
        return special_def.side
    if state_id == ARENA_ACTIVATION_UP_STATE_ID:
        return "buff"
    if state_id == ARENA_ACTIVATION_DOWN_STATE_ID:
        return "debuff"
    if state_id in ARENA_MODIFIER_STATE_IDS:
        if state_id in ARENA_INCREASE_STATE_IDS:
            # 「受到伤害增加」类对携带者是负面，其余「增加」是增益。
            return (
                "debuff"
                if state_id in (
                    ARENA_INCOMING_UP_STATE_ID,
                    ARENA_FINAL_INCOMING_UP_STATE_ID,
                )
                else "buff"
            )
        if state_id in ARENA_REDUCTION_STATE_IDS:
            # 「受到伤害降低」类对携带者是增益，其余「降低」是负面。
            return (
                "buff"
                if state_id in (
                    ARENA_INCOMING_DOWN_STATE_ID,
                    ARENA_FINAL_INCOMING_DOWN_STATE_ID,
                )
                else "debuff"
            )
        # 旧式有符号状态：按 rate 正负判定（受到侧符号相反）。
        if isinstance(runtime_params, ArenaModifierParams):
            rate = runtime_params.rate
            if state_id == ARENA_INCOMING_MOD_STATE_ID:
                rate = -rate
            if rate > 0:
                return "buff"
            if rate < 0:
                return "debuff"
        return None
    if state_id in DEBUFF_STATE_IDS:
        return "debuff"
    if state_id in BUFF_STATE_IDS:
        return "buff"
    return None


def default_removable_for_source(source_skill_type: str | None) -> bool:
    """未显式配置 removable 时，按状态来源战法类型推导默认值。

    主动 / 突击 / 指挥 → True；兵种 / 阵法 / 被动 → False；
    装备 / 缘分 / 来源未知 → False。
    """

    normalized = (source_skill_type or "").strip().upper()
    return normalized in DEFAULT_REMOVABLE_SKILL_TYPES


def dispeller_can_remove_source(
    dispeller_skill_type: str | None,
    source_skill_type: str | None,
) -> bool:
    """净化/驱散等级规则：施放者类型等级 ≥ 状态来源类型等级才可移除。"""

    dispeller = (dispeller_skill_type or "").strip().upper()
    source = (source_skill_type or "").strip().upper()
    dispeller_rank = SKILL_TYPE_REMOVAL_RANK.get(dispeller)
    source_rank = SKILL_TYPE_REMOVAL_RANK.get(source)
    if dispeller_rank is None or source_rank is None:
        # 装备 / 缘分 / 来源未知：任何净化驱散都不能移除。
        return False
    return source_rank <= dispeller_rank


# -*- coding:utf-8 -*-
"""removability - 状态可移除性与增益/减益分类。

- 缘分施加的状态：强制不可移除；
- 自定义战法施加的状态：按 ``apply_states[].removable``（默认 true）。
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

BOND_SOURCE_PREFIX = "bond:"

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
        "vigilance",
        "first_aid",
        "recuperation",
        # “预备”形态：对持有者是即将落地的恢复，按增益处理。
        "recuperation_prepared",
        "counterattack",
        "cleave",
        "guard",
        "damage_share",
        "damage_split",
        "ming_ce",
        "jun_ling",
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
    }
)


def state_side(state_id: str, runtime_params=None) -> str | None:
    """返回 ``"buff"`` / ``"debuff"`` / ``None``。"""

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


def is_removable(
    instance,
    *,
    removable_by_key: dict[tuple[str, str, str], bool] | None = None,
    require_dispellable_source: bool = False,
) -> bool:
    """判断一个状态实例是否允许被驱散/移除。

    ``require_dispellable_source`` 用于“净化/驱散”：
    只有来自主动/突击战法的状态可被驱散或净化；指挥/被动/兵种/阵法/装备
    来源的状态不受净化/驱散影响（但仍可能被显式移除或伪报/破坏失效）。
    """

    source_skill_id = instance.source_skill_id or ""
    if source_skill_id.startswith(BOND_SOURCE_PREFIX):
        return False
    if require_dispellable_source:
        source_skill_type = getattr(instance, "source_skill_type", None)
        if source_skill_type is not None and source_skill_type not in (
            "ACTIVE",
            "ASSAULT",
        ):
            return False
    key = (instance.owner_id, source_skill_id, instance.state_id)
    return (removable_by_key or {}).get(key, True)

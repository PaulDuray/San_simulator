from __future__ import annotations

from enum import IntEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .state_instance import StateInstance


class StatePriority(IntEnum):
    """State trigger priority inside one source-type tier."""

    LOW = 0
    NORMAL = 1
    HIGH = 2

    @classmethod
    def parse(cls, value: "StatePriority | str | int | None") -> "StatePriority":
        if value is None:
            return cls.NORMAL
        if isinstance(value, cls):
            return value
        if isinstance(value, bool):
            raise TypeError("state priority cannot be a bool")
        if isinstance(value, int):
            try:
                return cls(value)
            except ValueError as exc:
                raise ValueError(f"unsupported state priority: {value}") from exc
        if not isinstance(value, str):
            raise TypeError("state priority must be HIGH / NORMAL / LOW")
        try:
            return cls[value.strip().upper()]
        except KeyError as exc:
            raise ValueError(f"unsupported state priority: {value}") from exc


class StateSourceTier(IntEnum):
    """Source-type execution order confirmed by Guide/状态说明/状态存储器.md."""

    BOND = 0
    PASSIVE = 1
    FORMATION = 2
    TROOP = 3
    COMMAND = 4
    EQUIPMENT = 5
    ACTIVE = 6


_TIER_BY_SOURCE_TYPE = {
    "BOND": StateSourceTier.BOND,
    "PASSIVE": StateSourceTier.PASSIVE,
    "FORMATION": StateSourceTier.FORMATION,
    "TROOP": StateSourceTier.TROOP,
    "COMMAND": StateSourceTier.COMMAND,
    "EQUIPMENT": StateSourceTier.EQUIPMENT,
    "ACTIVE": StateSourceTier.ACTIVE,
    "ASSAULT": StateSourceTier.ACTIVE,
}


def source_tier(source_skill_type: str | None) -> StateSourceTier:
    """Map a source type to its tier; unresolved sources lead with BOND.

    本地口径（2026-11-19，按框架确认）：无来源战法的静态施加（阵法基座、
    配置初始化等）与缘分同档（rank 0），排在有来源战法的状态之前。
    """

    if source_skill_type is None:
        return StateSourceTier.BOND
    return _TIER_BY_SOURCE_TYPE.get(
        str(source_skill_type).strip().upper(), StateSourceTier.ACTIVE
    )


def _fallback_sequence(instance: "StateInstance") -> int:
    value = instance.instance_id
    if value.startswith("state-"):
        value = value[6:]
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def state_order_key(instance: "StateInstance") -> tuple[int, int, int, str]:
    """Order inside one owner: source tier, priority, latest apply/refresh, id."""

    priority = StatePriority.parse(instance.priority)
    sequence = instance.application_sequence or _fallback_sequence(instance)
    return (
        int(source_tier(instance.source_skill_type)),
        -int(priority),
        sequence,
        instance.instance_id,
    )


def ordered_states(instances) -> list["StateInstance"]:
    return sorted(instances, key=state_order_key)

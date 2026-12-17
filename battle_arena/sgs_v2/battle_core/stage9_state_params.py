from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .stage9_integerization import ExactRatio
from .state_runtime_params import StateRuntimeParams


@dataclass(frozen=True, slots=True)
class CleaveStateParams(StateRuntimeParams):
    """Runtime parameters for Cleave state (e.g. state 690061)."""

    ratio: ExactRatio

    def __post_init__(self) -> None:
        if not isinstance(self.ratio, ExactRatio):
            raise TypeError(f"ratio must be an ExactRatio, got {type(self.ratio)}")
        if self.ratio.numerator < 0:
            raise ValueError("Cleave ratio cannot be negative")


@dataclass(frozen=True, slots=True)
class ChainStateParams(StateRuntimeParams):
    """Runtime parameters for Chain state (e.g. state 690071).

    本地口径（2026-11-14）：
    - ``ratio``：反馈比例基准（最终伤害 × ratio）；
    - ``ratio_factor``：反馈比例的智力缩放因子（施加时冻结）；
    - ``heal_ratio`` / ``heal_factor``：反馈伤害总和的治疗比例与智力缩放
      因子（施加时冻结）；``heal_ratio`` 为 None 表示不治疗。
    """

    ratio: ExactRatio
    ratio_factor: float = 1.0
    heal_ratio: ExactRatio | None = None
    heal_factor: float = 1.0

    def __post_init__(self) -> None:
        if not isinstance(self.ratio, ExactRatio):
            raise TypeError(f"ratio must be an ExactRatio, got {type(self.ratio)}")
        if self.ratio.numerator < 0:
            raise ValueError("Chain ratio cannot be negative")
        for name, value in (("ratio_factor", self.ratio_factor), ("heal_factor", self.heal_factor)):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"Chain {name} must be numeric")
            if value < 0:
                raise ValueError(f"Chain {name} cannot be negative")
        if self.heal_ratio is not None and not isinstance(self.heal_ratio, ExactRatio):
            raise TypeError("Chain heal_ratio must be an ExactRatio or None")
        if self.heal_ratio is not None and self.heal_ratio.numerator < 0:
            raise ValueError("Chain heal ratio cannot be negative")


@dataclass(frozen=True, slots=True)
class DamageShareStateParams(StateRuntimeParams):
    """Runtime parameters for Damage Share state."""

    sharer_id: str
    ratio: ExactRatio
    # v4.96（肉身铁壁）：承担的兵刃伤害额外降低的比例（施加时冻结，
    # 0-1）；None = 无类型减免。本地伤害计算路径读取——兵刃伤害的
    # 实际分担率 = ratio × (1 - weapon_share_reduction)。
    weapon_share_reduction: ExactRatio | None = None
    # v5.08（舍身卫主，本地补丁）：承担的伤害类型范围（大写字符串元组，
    # 如 ("WEAPON",)）；None/空 = 全部类型。damage_system 与
    # damage_partition_system 两处消费点都按此过滤。
    share_damage_types: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.sharer_id, str) or not self.sharer_id.strip():
            raise ValueError("sharer_id cannot be empty or whitespace")
        if not isinstance(self.ratio, ExactRatio):
            raise TypeError(f"ratio must be an ExactRatio, got {type(self.ratio)}")
        if self.ratio.numerator < 0:
            raise ValueError("DamageShare ratio cannot be negative")
        if self.weapon_share_reduction is not None:
            if not isinstance(self.weapon_share_reduction, ExactRatio):
                raise TypeError(
                    "weapon_share_reduction must be an ExactRatio or None"
                )
            if (
                self.weapon_share_reduction.numerator < 0
                or self.weapon_share_reduction.numerator
                > self.weapon_share_reduction.denominator
            ):
                raise ValueError(
                    "weapon_share_reduction must be within [0, 1]"
                )
        if self.share_damage_types is not None:
            types = tuple(self.share_damage_types)
            if not types or not all(
                isinstance(item, str) and item and item == item.upper()
                for item in types
            ):
                raise ValueError(
                    "share_damage_types must be non-empty uppercase strings"
                )
            object.__setattr__(self, "share_damage_types", types)


@dataclass(frozen=True, slots=True)
class DistributionStateParams(StateRuntimeParams):
    """Runtime parameters for Distribution state."""

    ratio: ExactRatio

    def __post_init__(self) -> None:
        if not isinstance(self.ratio, ExactRatio):
            raise TypeError(f"ratio must be an ExactRatio, got {type(self.ratio)}")
        if self.ratio.numerator < 0:
            raise ValueError("Distribution ratio cannot be negative")


class TauntLifecycleState(str, Enum):
    ACTIVE = "ACTIVE"
    SUPPRESSED = "SUPPRESSED"


class SuppressionReason(str, Enum):
    INSIGHT = "INSIGHT"
    SOURCE_SKILL_DISABLED = "SOURCE_SKILL_DISABLED"


@dataclass(frozen=True, slots=True)
class TauntStateParams(StateRuntimeParams):
    """Runtime parameters for Taunt state (state 690106)."""

    taunt_target_id: str | None = None
    suppressors: frozenset[SuppressionReason] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if self.taunt_target_id is not None:
            if not isinstance(self.taunt_target_id, str) or not self.taunt_target_id.strip():
                raise ValueError("taunt_target_id cannot be empty or whitespace when provided")
        if not isinstance(self.suppressors, (frozenset, set)):
            raise TypeError("suppressors must be a frozenset or set of SuppressionReason")
        converted: set[SuppressionReason] = set()
        for item in self.suppressors:
            if isinstance(item, SuppressionReason):
                converted.add(item)
            elif isinstance(item, str):
                try:
                    converted.add(SuppressionReason(item))
                except ValueError:
                    raise ValueError(
                        f"Unknown arbitrary suppressor '{item}' is not a valid SuppressionReason"
                    )
            else:
                raise TypeError(
                    f"Suppressor item must be a SuppressionReason or valid str, got {type(item)}"
                )
        object.__setattr__(self, "suppressors", frozenset(converted))


@dataclass(frozen=True, slots=True)
class GuardStateParams(StateRuntimeParams):
    """Runtime parameters for Guard state (e.g. state 690098).

    State_Owner: PROTECTED_TARGET / HOLDER
    Linked_Entity: PROTECTOR

    本地口径（2026-11-14，镇扼防拒）：
    - ``dispel_chance`` / ``dispel_factor``：持有者即将被普攻（且已重定向给
      援护来源）时，按 ``dispel_chance × dispel_factor`` 概率移除攻击者的
      增益状态；None 表示无此效果。因子施加时冻结。
    """

    protector_id: str
    is_disabled: bool = False
    dispel_chance: float | None = None
    dispel_factor: float = 1.0

    def __post_init__(self) -> None:
        if not isinstance(self.protector_id, str) or not self.protector_id.strip():
            raise ValueError("protector_id must be a non-empty string")
        if not isinstance(self.is_disabled, bool):
            raise TypeError("is_disabled must be a bool")
        if self.dispel_chance is not None:
            chance = self.dispel_chance
            if isinstance(chance, bool) or not isinstance(chance, (int, float)):
                raise TypeError("dispel_chance must be numeric")
            if not 0.0 <= chance <= 1.0:
                raise ValueError("dispel_chance must be within [0, 1]")
        factor = self.dispel_factor
        if isinstance(factor, bool) or not isinstance(factor, (int, float)):
            raise TypeError("dispel_factor must be numeric")
        if factor < 0:
            raise ValueError("dispel_factor cannot be negative")


@dataclass(frozen=True, slots=True)
class CounterStateParams(StateRuntimeParams):
    """Runtime parameters for Counter state (e.g. state 690041)."""

    damage_rate: ExactRatio = ExactRatio(1, 1)

    def __post_init__(self) -> None:
        if not isinstance(self.damage_rate, ExactRatio):
            raise TypeError(f"damage_rate must be an ExactRatio, got {type(self.damage_rate)}")
        if self.damage_rate.numerator < 0:
            raise ValueError("Counter damage_rate cannot be negative")


@dataclass(frozen=True, slots=True)
class ComboStateParams(StateRuntimeParams):
    """Runtime parameters for Combo state (e.g. state 690081)."""

    remaining_actions: int | None = None
    is_suppressed: bool = False

    def __post_init__(self) -> None:
        if self.remaining_actions is not None:
            if isinstance(self.remaining_actions, bool) or not isinstance(self.remaining_actions, int):
                raise TypeError("remaining_actions must be an int or None")
            if self.remaining_actions < 0:
                raise ValueError("remaining_actions cannot be negative")
        if not isinstance(self.is_suppressed, bool):
            raise TypeError("is_suppressed must be a bool")


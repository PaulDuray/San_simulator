from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .context import BattleContext
from .damage_modifiers import (
    AppliedDamageModifier,
    DamageModifierContribution,
    DamageModifierKind,
    DamageModifierOperation,
    DamageModifierPhase,
    DamageModifierResult,
)
from .damage_probability import resolve_probability
from .equipment_effectiveness import (
    EquipmentEffectivenessBoundaryError,
    EquipmentEffectivenessPolicy,
    EquipmentEffectivenessStatus,
)
from .damage_rule_provider import DamageRuleCollection
from .numeric_validation import validate_nonnegative_finite

if TYPE_CHECKING:
    from .damage_system import DamageRequest


class DamageModifierSystem:
    """Apply typed damage modifiers after coefficient scaling, with deterministic order.

    2026-10 伤害公式重写后，``DamageSystem`` 使用三个池化入口：
    ``resolve_ordinary``（普通增减伤）、``resolve_final``（最终增减伤）与
    ``resolve_counter``（兵种克制）。``resolve`` / ``resolve_phases`` 保留为
    旧式兼容入口，不再参与正式伤害管线。
    """

    def __init__(
        self,
        equipment_effectiveness_policy: EquipmentEffectivenessPolicy | None = None,
    ) -> None:
        self._equipment_effectiveness_policy = equipment_effectiveness_policy

    @property
    def equipment_effectiveness_policy(self) -> EquipmentEffectivenessPolicy | None:
        return self._equipment_effectiveness_policy

    def _equipment_contribution_effective(
        self,
        context: BattleContext,
        contribution: DamageModifierContribution,
    ) -> bool:
        ref = contribution.equipment_contribution_ref
        if ref is None:
            return True
        if self._equipment_effectiveness_policy is None:
            raise RuntimeError("equipment-owned damage modifier has no effectiveness policy")
        decision = self._equipment_effectiveness_policy.evaluate_contribution(context, ref)
        if decision.status is EquipmentEffectivenessStatus.UNSUPPORTED_BOUNDARY:
            raise EquipmentEffectivenessBoundaryError(
                f"unsupported equipment damage-modifier boundary: {ref!r}"
            )
        return decision.effective

    def resolve(
        self,
        context: BattleContext,
        request: "DamageRequest",
        rules: DamageRuleCollection,
        scaled_damage: float,
    ) -> DamageModifierResult:
        current = validate_nonnegative_finite(scaled_damage, "scaled_damage")

        # Validate every typed contribution before scope filtering or probability resolution.
        # Malformed input must never become RNG-dependent behavior.
        for contribution in rules.modifier_contributions:
            contribution.validate_runtime_contract()
            if contribution.operation not in {
                DamageModifierOperation.MULTIPLY_FACTOR,
                DamageModifierOperation.SUBTRACT_FLAT,
                DamageModifierOperation.REDUCTION_PIERCE,
            }:
                raise ValueError(
                    f"unsupported damage modifier operation: {contribution.operation}"
                )

        applicable = tuple(
            contribution
            for contribution in rules.modifier_contributions
            if (
                contribution.applies_to(request.damage_type, request.source_type)
                and self._equipment_contribution_effective(context, contribution)
            )
        )

        pierce = tuple(
            contribution
            for contribution in applicable
            if contribution.operation is DamageModifierOperation.REDUCTION_PIERCE
        )
        if len(pierce) > 1:
            raise ValueError(
                "multiple reduction-pierce contributions require evidenced aggregation semantics"
            )
        if pierce and pierce[0].probability != 1.0:
            raise ValueError("reduction-pierce infrastructure is deterministic in Stage 8")

        ordered = tuple(
            sorted(
                (
                    contribution
                    for contribution in applicable
                    if contribution.operation is not DamageModifierOperation.REDUCTION_PIERCE
                ),
                key=lambda contribution: (contribution.phase_order, contribution.order_key),
            )
        )

        applied: list[AppliedDamageModifier] = []
        for contribution in ordered:
            if not resolve_probability(context, contribution.probability):
                continue
            if contribution.operation is DamageModifierOperation.SUBTRACT_FLAT:
                input_damage = current
                current = max(0.0, current - contribution.operand)
                applied.append(
                    AppliedDamageModifier(
                        contribution=contribution,
                        input_damage=input_damage,
                        output_damage=current,
                        original_operand=contribution.operand,
                        effective_operand=contribution.operand,
                        pierce_contributor=None,
                    )
                )
                continue
            if contribution.operation is not DamageModifierOperation.MULTIPLY_FACTOR:
                raise ValueError(
                    f"unsupported damage modifier operation: {contribution.operation}"
                )

            original_operand = contribution.operand
            effective_operand = original_operand
            pierce_source = None
            if contribution.kind is DamageModifierKind.INCOMING_REDUCTION and pierce:
                effective_operand = self._pierced_reduction_factor(
                    original_operand,
                    pierce[0].operand,
                )
                pierce_source = pierce[0].source

            input_damage = current
            current = validate_nonnegative_finite(
                input_damage * effective_operand,
                "modifier output",
            )
            applied.append(
                AppliedDamageModifier(
                    contribution=contribution,
                    input_damage=input_damage,
                    output_damage=current,
                    original_operand=original_operand,
                    effective_operand=effective_operand,
                    pierce_contributor=pierce_source,
                )
            )

        return DamageModifierResult(
            input_damage=validate_nonnegative_finite(scaled_damage, "scaled_damage"),
            output_damage=current,
            applied_modifiers=tuple(applied),
        )

    def resolve_phases(
        self,
        context: BattleContext,
        request: "DamageRequest",
        rules: DamageRuleCollection,
        scaled_damage: float,
        *,
        phases: frozenset[DamageModifierPhase],
        pierce_rate: float | None = None,
    ) -> DamageModifierResult:
        """Resolve selected phases using the Stage13-B2 aggregation contract.

        Ordinary outgoing and incoming skill modifiers are algebraic same-side
        pools. The two sides remain separate multiplicative layers. Incoming
        reduction pierce transforms only the reduction part of the incoming pool.
        CRITICAL and SINGLE_HIT remain typed non-pool phases.
        """
        current = validate_nonnegative_finite(scaled_damage, "scaled_damage")
        applicable: list[DamageModifierContribution] = []
        for contribution in rules.modifier_contributions:
            contribution.validate_runtime_contract()
            if contribution.operation is DamageModifierOperation.REDUCTION_PIERCE:
                continue
            if (
                contribution.phase in phases
                and contribution.applies_to(request.damage_type, request.source_type)
                and self._equipment_contribution_effective(context, contribution)
            ):
                applicable.append(contribution)
        applicable.sort(key=lambda c: (c.phase_order, c.order_key))

        if pierce_rate is not None and not 0.0 <= pierce_rate <= 1.0:
            raise ValueError("pierce_rate must be in [0,1]")

        admitted: list[DamageModifierContribution] = []
        for contribution in applicable:
            if contribution.operation not in {
                DamageModifierOperation.MULTIPLY_FACTOR,
                DamageModifierOperation.SUBTRACT_FLAT,
            }:
                raise ValueError(
                    f"unsupported damage modifier operation: {contribution.operation}"
                )
            if resolve_probability(context, contribution.probability):
                admitted.append(contribution)

        applied: list[AppliedDamageModifier] = []

        def apply_linear_phase(
            phase: DamageModifierPhase,
            increase_kind: DamageModifierKind,
            reduction_kind: DamageModifierKind,
            *,
            reduction_scale: float = 1.0,
        ) -> None:
            nonlocal current
            phase_items = [item for item in admitted if item.phase is phase]
            if not phase_items:
                return

            phase_base = current
            raw_net = 0.0
            for item in phase_items:
                if item.kind is increase_kind:
                    if item.operand < 1.0:
                        raise ValueError(
                            f"{increase_kind.value} MULTIPLY_FACTOR must be >= 1"
                        )
                    raw_net += item.operand - 1.0
                elif item.kind is reduction_kind:
                    if not 0.0 <= item.operand <= 1.0:
                        raise ValueError(
                            f"{reduction_kind.value} MULTIPLY_FACTOR must be in [0,1]"
                        )
                    raw_net -= (1.0 - item.operand) * reduction_scale
                else:
                    # Non-pool contribution in this phase keeps legacy typed
                    # multiplicative behavior rather than being silently folded.
                    input_damage = current
                    current = validate_nonnegative_finite(
                        current * item.operand,
                        "modifier output",
                    )
                    applied.append(
                        AppliedDamageModifier(
                            contribution=item,
                            input_damage=input_damage,
                            output_damage=current,
                            original_operand=item.operand,
                            effective_operand=item.operand,
                            pierce_contributor=None,
                        )
                    )
                    phase_base = current
                    raw_net = 0.0
                    continue

                input_damage = current
                factor = max(0.10, 1.0 + raw_net)
                current = validate_nonnegative_finite(
                    phase_base * factor,
                    "modifier output",
                )
                applied.append(
                    AppliedDamageModifier(
                        contribution=item,
                        input_damage=input_damage,
                        output_damage=current,
                        original_operand=item.operand,
                        effective_operand=(
                            0.0 if input_damage == 0.0 else current / input_damage
                        ),
                        pierce_contributor=None,
                    )
                )

        # Legacy/synthetic critical contributions remain their own typed phase.
        for item in [x for x in admitted if x.phase is DamageModifierPhase.CRITICAL]:
            input_damage = current
            current = validate_nonnegative_finite(
                current * item.operand,
                "modifier output",
            )
            applied.append(
                AppliedDamageModifier(
                    contribution=item,
                    input_damage=input_damage,
                    output_damage=current,
                    original_operand=item.operand,
                    effective_operand=item.operand,
                    pierce_contributor=None,
                )
            )

        apply_linear_phase(
            DamageModifierPhase.OUTGOING,
            DamageModifierKind.OUTGOING_INCREASE,
            DamageModifierKind.OUTGOING_REDUCTION,
        )
        apply_linear_phase(
            DamageModifierPhase.INCOMING,
            DamageModifierKind.INCOMING_INCREASE,
            DamageModifierKind.INCOMING_REDUCTION,
            reduction_scale=1.0 if pierce_rate is None else 1.0 - pierce_rate,
        )

        for item in [x for x in admitted if x.phase is DamageModifierPhase.SINGLE_HIT]:
            input_damage = current
            if item.operation is DamageModifierOperation.SUBTRACT_FLAT:
                current = max(0.0, current - item.operand)
            else:
                current = validate_nonnegative_finite(
                    current * item.operand,
                    "modifier output",
                )
            applied.append(
                AppliedDamageModifier(
                    contribution=item,
                    input_damage=input_damage,
                    output_damage=current,
                    original_operand=item.operand,
                    effective_operand=item.operand,
                    pierce_contributor=None,
                )
            )

        return DamageModifierResult(
            input_damage=validate_nonnegative_finite(scaled_damage, "scaled_damage"),
            output_damage=current,
            applied_modifiers=tuple(applied),
        )

    @staticmethod
    def _pierced_reduction_factor(original_factor: float, pierce_rate: float) -> float:
        if not 0.0 <= original_factor <= 1.0:
            raise ValueError(
                "INCOMING_REDUCTION MULTIPLY_FACTOR must be in [0, 1] for pierce"
            )
        reduction_rate = 1.0 - original_factor
        effective_reduction_rate = reduction_rate * (1.0 - pierce_rate)
        return validate_nonnegative_finite(
            1.0 - effective_reduction_rate,
            "effective incoming reduction operand",
        )

    # ------------------------------------------------------------------
    # 2026-10 伤害公式文档：普通增减伤池 / 最终增减伤池 / 兵种克制
    # ------------------------------------------------------------------

    def resolve_ordinary(
        self,
        context: BattleContext,
        request: "DamageRequest",
        rules: DamageRuleCollection | None = None,
        base_damage: float = 0.0,
        *,
        contributions=None,
        extra_increase: float = 0.0,
        pierce_rate: float | None = None,
    ) -> "OrdinaryPoolResult":
        """普通增减伤（作用于基础伤害）。

        文档口径：
            普通增伤总和 = Σ 造成伤害增加 − Σ 造成伤害降低（无上限）
            普通减伤总和 = Σ 受到伤害降低 − Σ 受到伤害增加（最多 0.9）
            普通增减伤 = (1 + 普通增伤总和) × (1 − 普通减伤总和)

        ``extra_increase`` 用于把会心/奇谋的 bonus 并入普通增伤总和。
        """

        current = validate_nonnegative_finite(base_damage, "base_damage")
        if pierce_rate is not None and not 0.0 <= pierce_rate <= 1.0:
            raise ValueError("pierce_rate must be in [0,1]")

        admitted = self._admitted_contributions(
            context,
            request,
            rules,
            contributions,
            phases=frozenset(
                {
                    DamageModifierPhase.CRITICAL,
                    DamageModifierPhase.OUTGOING,
                    DamageModifierPhase.INCOMING,
                }
            ),
        )

        pierce_items = [
            item
            for item in admitted
            if item.operation is DamageModifierOperation.REDUCTION_PIERCE
        ]
        if len(pierce_items) > 1:
            raise ValueError(
                "multiple reduction-pierce contributions require evidenced aggregation semantics"
            )
        if pierce_items:
            if pierce_items[0].probability != 1.0:
                raise ValueError(
                    "reduction-pierce infrastructure is deterministic in Stage 8"
                )
            if pierce_rate is None:
                pierce_rate = pierce_items[0].operand
        reduction_scale = 1.0 if pierce_rate is None else 1.0 - pierce_rate

        increase_total = float(extra_increase)
        incoming_reduction_total = 0.0
        applied: list[AppliedDamageModifier] = []

        for item in admitted:
            if item.operation is DamageModifierOperation.REDUCTION_PIERCE:
                continue
            if item.operation is DamageModifierOperation.SUBTRACT_FLAT:
                # 文档口径没有“普通阶段平砍”；保留旧类型语义，顺序扣除。
                input_damage = current
                current = max(0.0, current - item.operand)
                applied.append(
                    AppliedDamageModifier(
                        contribution=item,
                        input_damage=input_damage,
                        output_damage=current,
                        original_operand=item.operand,
                        effective_operand=item.operand,
                        pierce_contributor=None,
                    )
                )
                continue
            if item.operation is not DamageModifierOperation.MULTIPLY_FACTOR:
                raise ValueError(
                    f"unsupported damage modifier operation: {item.operation}"
                )

            if item.kind in (
                DamageModifierKind.OUTGOING_INCREASE,
                DamageModifierKind.CRITICAL_MULTIPLIER,
            ):
                increase_total += item.operand - 1.0
            elif item.kind is DamageModifierKind.OUTGOING_REDUCTION:
                increase_total -= 1.0 - item.operand
            elif item.kind is DamageModifierKind.INCOMING_INCREASE:
                incoming_reduction_total -= item.operand - 1.0
            elif item.kind is DamageModifierKind.INCOMING_REDUCTION:
                incoming_reduction_total += (1.0 - item.operand) * reduction_scale
            else:
                # 其他类型在普通阶段保持旧式逐条相乘，避免静默吞掉扩展。
                input_damage = current
                current = validate_nonnegative_finite(
                    current * item.operand,
                    "modifier output",
                )
                applied.append(
                    AppliedDamageModifier(
                        contribution=item,
                        input_damage=input_damage,
                        output_damage=current,
                        original_operand=item.operand,
                        effective_operand=item.operand,
                        pierce_contributor=None,
                    )
                )
                continue

            applied.append(
                AppliedDamageModifier(
                    contribution=item,
                    input_damage=current,
                    output_damage=current,
                    original_operand=item.operand,
                    effective_operand=item.operand,
                    pierce_contributor=(
                        pierce_items[0].source
                        if pierce_items
                        and item.kind is DamageModifierKind.INCOMING_REDUCTION
                        else None
                    ),
                )
            )

        reduction_total = min(0.9, incoming_reduction_total)
        factor = max(0.0, 1.0 + increase_total) * max(0.0, 1.0 - reduction_total)
        output = validate_nonnegative_finite(current * factor, "ordinary pool output")
        return OrdinaryPoolResult(
            input_damage=validate_nonnegative_finite(base_damage, "base_damage"),
            output_damage=output,
            increase_total=increase_total,
            reduction_total=reduction_total,
            applied_modifiers=tuple(applied),
        )

    def resolve_final(
        self,
        context: BattleContext,
        request: "DamageRequest",
        rules: DamageRuleCollection | None = None,
        floating_damage: float = 0.0,
        *,
        contributions=None,
        pierce_rate: float | None = None,
    ) -> DamageModifierResult:
        """最终增减伤（作用于浮动伤害）。

        文档口径：
            最终增伤总和 = Σ 最终造成伤害增加 − Σ 最终造成伤害减少
            最终减伤总和 = ∏(1 + 最终受到伤害增加) × ∏(1 − 最终受到伤害减少)
            最终伤害 = 浮动伤害 × max(0, 1 + 最终增伤总和) × 最终减伤总和

        看破只穿透目标侧的最终受到伤害减少，不穿透最终受到伤害增加。
        有效最终减伤乘数 = 1 − (1 − 原最终减伤乘数) × (1 − 看破率)。
        四个最终方向都按参数绝对值参与运算；方向由 contribution.kind 决定。
        """

        current = validate_nonnegative_finite(floating_damage, "floating_damage")
        if pierce_rate is not None and not 0.0 <= pierce_rate <= 1.0:
            raise ValueError("pierce_rate must be in [0, 1]")
        admitted = self._admitted_contributions(
            context,
            request,
            rules,
            contributions,
            phases=frozenset({DamageModifierPhase.SINGLE_HIT}),
        )

        outgoing_increase_total = 0.0
        outgoing_reduction_total = 0.0
        incoming_increase_product = 1.0
        incoming_reduction_product = 1.0
        flats: list[DamageModifierContribution] = []
        applied: list[AppliedDamageModifier] = []

        for item in admitted:
            if item.operation is DamageModifierOperation.REDUCTION_PIERCE:
                # 看破率由调用方作为 pierce_rate 传入；这里不再把
                # REDUCTION_PIERCE 当作最终池的独立乘区。
                continue
            if item.operation is DamageModifierOperation.SUBTRACT_FLAT:
                flats.append(item)
                continue
            if item.operation is not DamageModifierOperation.MULTIPLY_FACTOR:
                raise ValueError(
                    f"unsupported damage modifier operation: {item.operation}"
                )
            if item.kind is DamageModifierKind.FINAL_INCREASE:
                outgoing_increase_total += abs(item.operand - 1.0)
            elif item.kind is DamageModifierKind.FINAL_REDUCTION:
                if not 0.0 <= item.operand <= 1.0:
                    raise ValueError(
                        "FINAL_REDUCTION MULTIPLY_FACTOR must be in [0, 1]"
                    )
                outgoing_reduction_total += abs(1.0 - item.operand)
            elif item.kind is DamageModifierKind.FINAL_INCOMING_INCREASE:
                incoming_increase_product *= 1.0 + abs(item.operand - 1.0)
            elif item.kind is DamageModifierKind.FINAL_INCOMING_REDUCTION:
                if not 0.0 <= item.operand <= 1.0:
                    raise ValueError(
                        "FINAL_INCOMING_REDUCTION MULTIPLY_FACTOR must be in [0, 1]"
                    )
                incoming_reduction_product *= 1.0 - abs(1.0 - item.operand)
            elif item.kind is DamageModifierKind.SINGLE_HIT_ADJUSTMENT:
                # 旧式贡献无方向信息：≥1 视为最终造成伤害增加，<1 视为最终造成伤害减少。
                if item.operand >= 1.0:
                    outgoing_increase_total += abs(item.operand - 1.0)
                else:
                    outgoing_reduction_total += abs(1.0 - item.operand)
            else:
                raise ValueError(
                    f"unsupported final modifier kind: {item.kind}"
                )
            applied.append(
                AppliedDamageModifier(
                    contribution=item,
                    input_damage=current,
                    output_damage=current,
                    original_operand=item.operand,
                    effective_operand=item.operand,
                    pierce_contributor=None,
                )
            )

        increase_total = outgoing_increase_total - outgoing_reduction_total
        # 方案 A：先汇总最终减伤乘数，再整体看破；最终受到伤害增加不参与看破。
        if pierce_rate is None:
            effective_incoming_reduction = incoming_reduction_product
        else:
            effective_incoming_reduction = 1.0 - (
                1.0 - incoming_reduction_product
            ) * (1.0 - pierce_rate)
        reduction_total = incoming_increase_product * effective_incoming_reduction
        output = validate_nonnegative_finite(
            current * max(0.0, 1.0 + increase_total) * reduction_total,
            "final pool output",
        )
        for item in flats:
            input_damage = output
            output = max(0.0, output - item.operand)
            applied.append(
                AppliedDamageModifier(
                    contribution=item,
                    input_damage=input_damage,
                    output_damage=output,
                    original_operand=item.operand,
                    effective_operand=item.operand,
                    pierce_contributor=None,
                )
            )

        return DamageModifierResult(
            input_damage=validate_nonnegative_finite(
                floating_damage, "floating_damage"
            ),
            output_damage=output,
            applied_modifiers=tuple(applied),
        )

    def resolve_counter(
        self,
        context: BattleContext,
        request: "DamageRequest",
        rules: DamageRuleCollection | None = None,
        *,
        contributions=None,
    ) -> float:
        """兵种克制乘数（框架登记的 ±rate 关系，逐条相乘）。"""

        admitted = self._admitted_contributions(
            context,
            request,
            rules,
            contributions,
            phases=frozenset({DamageModifierPhase.COUNTER}),
        )
        multiplier = 1.0
        for item in admitted:
            if item.operation is not DamageModifierOperation.MULTIPLY_FACTOR:
                raise ValueError(
                    f"unsupported troop counter operation: {item.operation}"
                )
            multiplier *= item.operand
        return validate_nonnegative_finite(multiplier, "troop counter multiplier")

    def _admitted_contributions(
        self,
        context: BattleContext,
        request: "DamageRequest",
        rules: DamageRuleCollection | None,
        contributions,
        *,
        phases: frozenset[DamageModifierPhase],
    ) -> list[DamageModifierContribution]:
        source = (
            tuple(contributions)
            if contributions is not None
            else (() if rules is None else rules.modifier_contributions)
        )

        for contribution in source:
            contribution.validate_runtime_contract()
            if contribution.operation not in {
                DamageModifierOperation.MULTIPLY_FACTOR,
                DamageModifierOperation.SUBTRACT_FLAT,
                DamageModifierOperation.REDUCTION_PIERCE,
            }:
                raise ValueError(
                    f"unsupported damage modifier operation: {contribution.operation}"
                )

        applicable = [
            contribution
            for contribution in source
            if (
                contribution.phase in phases
                and contribution.applies_to(request.damage_type, request.source_type)
                and self._equipment_contribution_effective(context, contribution)
            )
        ]
        applicable.sort(key=lambda c: (c.phase_order, c.order_key))

        admitted: list[DamageModifierContribution] = []
        for contribution in applicable:
            if resolve_probability(context, contribution.probability):
                admitted.append(contribution)
        return admitted


@dataclass(frozen=True, slots=True)
class OrdinaryPoolResult:
    """普通增减伤池结算结果。"""

    input_damage: float
    output_damage: float
    increase_total: float
    reduction_total: float
    applied_modifiers: tuple[AppliedDamageModifier, ...]


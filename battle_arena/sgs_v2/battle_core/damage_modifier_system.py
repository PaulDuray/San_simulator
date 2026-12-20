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
from .state_ordering import StateSourceTier, source_tier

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
        # v5.25（用户裁决）：增减伤不得把伤害降为 0——普通池攻方合计
        # clamp ≥0.1（造成伤害降低合计最多削 90%）；防方 0.9 上限既有。
        factor = max(0.1, 1.0 + increase_total) * max(0.0, 1.0 - reduction_total)
        output = validate_nonnegative_finite(current * factor, "ordinary pool output")
        return OrdinaryPoolResult(
            input_damage=validate_nonnegative_finite(base_damage, "base_damage"),
            output_damage=output,
            increase_total=increase_total,
            reduction_total=reduction_total,
            applied_modifiers=tuple(applied),
        )

    @staticmethod
    def _incoming_final_order_key(indexed_entry):
        """防方最终减伤条目的结算顺序（本地口径 2026-11-24）。

        排序键 =（来源战法类型档位，施加先后，原收集顺序）：被动 → 阵法 →
        兵种 → 指挥 → 主动/突击（引擎 ``StateSourceTier``；缘分 / 无来源排最前），
        同类型先施加的先算。``priority`` 字段不参与最终减伤的排序。
        """
        index, item = indexed_entry
        source = item.source
        tier = (
            StateSourceTier.BOND
            if source.source_skill_type is None
            else source_tier(source.source_skill_type)
        )
        sequence = (
            -1 if source.application_sequence is None else source.application_sequence
        )
        return (int(tier), sequence, index)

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

        结算顺序（本地口径 2026-11-24）：先算攻方全部最终增伤；再对防方最终
        减伤条目按（来源战法类型档位，施加先后）逐条前进。条目分三类：
        - 普通条目：最终受到伤害增加 / 降低（相乘，顺序不影响终值）；
        - 条件条目（``include_if``）：走到它时按当前伤害值判定是否生效
          （如警戒的 6% 阈值；未满足则不生效、不消耗）；
        - 拆分条目（延后结算 / 分担）：走到它时按当前伤害值拆出 (1 − operand)
          交 ``on_applied`` 记账，剩余部分继续结算之后的条目。

        看破只穿透目标侧的最终受到伤害减少（整体乘数），不穿透最终受到伤害增加
        与拆分条目。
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

        flats: list[DamageModifierContribution] = []
        applied: list[AppliedDamageModifier] = []
        incoming: list[tuple[int, DamageModifierContribution]] = []
        split_kinds = (
            DamageModifierKind.FINAL_INCOMING_DEFERRAL,
            DamageModifierKind.FINAL_INCOMING_SHARE,
        )

        for index, item in enumerate(admitted):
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
            if item.kind is DamageModifierKind.FINAL_REDUCTION:
                if not 0.0 <= item.operand <= 1.0:
                    raise ValueError(
                        "FINAL_REDUCTION MULTIPLY_FACTOR must be in [0, 1]"
                    )
            elif item.kind is DamageModifierKind.FINAL_INCOMING_INCREASE:
                incoming.append((index, item))
            elif item.kind is DamageModifierKind.FINAL_INCOMING_REDUCTION:
                if not 0.0 <= item.operand <= 1.0:
                    raise ValueError(
                        "FINAL_INCOMING_REDUCTION MULTIPLY_FACTOR must be in [0, 1]"
                    )
                incoming.append((index, item))
            elif item.kind in split_kinds:
                incoming.append((index, item))
            elif item.kind not in (
                DamageModifierKind.FINAL_INCREASE,
                DamageModifierKind.SINGLE_HIT_ADJUSTMENT,
            ):
                raise ValueError(
                    f"unsupported final modifier kind: {item.kind}"
                )
            # v5.24：占位 append 移除——攻方条目在下方逐条循环、防方条目在
            # 逐条前进循环里各自带真实前后值 append（供战报逐条描述行）。

        # 第一步：攻方最终增伤（v5.24 用户裁决：改逐条应用——与防方逐条
        # 口径对称，每条算出真实值再代入公式，供战报逐条描述行取真实值）。
        # 排序沿用防方同款（来源战法类型档位 → 施加先后 → 收集序）。
        outgoing_entries: list[tuple[int, DamageModifierContribution]] = []
        for index, item in enumerate(admitted):
            if item.kind in (
                DamageModifierKind.FINAL_INCREASE,
                DamageModifierKind.FINAL_REDUCTION,
                DamageModifierKind.SINGLE_HIT_ADJUSTMENT,
            ):
                outgoing_entries.append((index, item))
        outgoing_entries.sort(key=self._incoming_final_order_key)
        outgoing_factor = 1.0
        for _entry_index, item in outgoing_entries:
            before = current * outgoing_factor
            if item.kind is DamageModifierKind.FINAL_INCREASE:
                outgoing_factor *= 1.0 + abs(item.operand - 1.0)
            elif item.kind is DamageModifierKind.FINAL_REDUCTION:
                outgoing_factor *= 1.0 - abs(1.0 - item.operand)
            else:
                # 旧式贡献无方向信息：≥1 视为最终造成伤害增加，<1 视为减少。
                if item.operand >= 1.0:
                    outgoing_factor *= 1.0 + abs(item.operand - 1.0)
                else:
                    outgoing_factor *= 1.0 - abs(1.0 - item.operand)
            applied.append(
                AppliedDamageModifier(
                    contribution=item,
                    input_damage=before,
                    output_damage=current * outgoing_factor,
                    original_operand=item.operand,
                    effective_operand=item.operand,
                    pierce_contributor=None,
                )
            )
        # v5.25（用户裁决）：攻方最终池合计 clamp ≥0.1——造成伤害最多被
        # 降至原本的 0.1。条目级 output 保持各自真实乘积（描述行显示逐条
        # 相对幅度，不受合计 clamp 影响）。
        outgoing_factor = max(0.1, outgoing_factor)

        # 第二步：防方最终减伤逐条前进——条件条目与拆分条目在各自位置按
        # “走到它时的伤害值”判定 / 拆分（见 _incoming_final_order_key）。
        incoming.sort(key=self._incoming_final_order_key)
        running_base = current
        increase_product = 1.0
        reduction_product = 1.0
        split_fired = False

        def effective_reduction() -> float:
            # 方案 A：最终受到伤害降低按整体乘数看破；最终受到伤害增加不参与看破。
            if pierce_rate is None:
                effective = reduction_product
            else:
                effective = 1.0 - (1.0 - reduction_product) * (1.0 - pierce_rate)
            # v5.25（用户裁决）：防方合计 clamp ≥0.1——受到伤害最多被降
            # 至原本的 0.1（普通池防方 0.9 上限既有）。
            return max(0.1, effective)

        def value_now() -> float:
            return running_base * outgoing_factor * (
                increase_product * effective_reduction()
            )

        applied_incoming: list[tuple[int, DamageModifierContribution]] = []
        for entry_index, item in incoming:
            before = value_now()
            if item.include_if is not None and not item.include_if(before):
                # 条件未满足（如警戒 6% 阈值）：本次不生效、不消耗。
                continue
            if item.kind in split_kinds:
                # 拆分条目：按当前位置的伤害值拆出 (1 − operand)，剩余部分继续
                # 结算之后的条目；拆分不参与看破（当前值物化为新的基数）。
                taken = before * (1.0 - item.operand)
                running_base = before * item.operand
                outgoing_factor = 1.0
                increase_product = 1.0
                reduction_product = 1.0
                split_fired = True
                if item.on_applied is not None:
                    item.on_applied(context, taken)
            else:
                if item.kind is DamageModifierKind.FINAL_INCOMING_INCREASE:
                    increase_product *= 1.0 + abs(item.operand - 1.0)
                else:
                    reduction_product *= 1.0 - abs(1.0 - item.operand)
                if item.on_applied is not None:
                    item.on_applied(context)
            applied_incoming.append((entry_index, item))
            applied.append(
                AppliedDamageModifier(
                    contribution=item,
                    input_damage=before,
                    output_damage=value_now(),
                    original_operand=item.operand,
                    effective_operand=item.operand,
                    pierce_contributor=None,
                )
            )

        if split_fired:
            output = validate_nonnegative_finite(value_now(), "final pool output")
        else:
            # 无拆分：按原收集顺序累乘，保证与有序结算之前的实现逐位一致。
            increase_product = 1.0
            reduction_product = 1.0
            for _entry_index, item in sorted(applied_incoming, key=lambda entry: entry[0]):
                if item.kind is DamageModifierKind.FINAL_INCOMING_INCREASE:
                    increase_product *= 1.0 + abs(item.operand - 1.0)
                else:
                    reduction_product *= 1.0 - abs(1.0 - item.operand)
            output = validate_nonnegative_finite(
                current * outgoing_factor * (
                    increase_product * effective_reduction()
                ),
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


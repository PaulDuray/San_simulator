from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, TYPE_CHECKING

from .context import BattleContext
from .damage_system import DamageRequest, DamageResult, DamageSystem
from .events import EventType
from .execution_right_system import DamageSettlementPermit
from .operation_identity import DamageInstanceId, OperationLineage, _forbid_ordering
from .troop_system import TroopChangeResult, TroopSystem

if TYPE_CHECKING:
    from .damage_instance_coordinator import DamageInstanceCoordinator


class SettlementOrigin(str, Enum):
    STAGE9 = "STAGE9"
    LEGACY_COMPAT = "LEGACY_COMPAT"


@dataclass(frozen=True, slots=True, order=False)
class DamageSettlementRequest:
    """Stage9 显式伤害结算指令。"""

    damage_result: DamageResult
    assigned_target_damage: int
    damage_instance_id: DamageInstanceId | None
    lineage: OperationLineage | None
    origin: SettlementOrigin

    def __post_init__(self) -> None:
        if not isinstance(self.damage_result, DamageResult):
            raise TypeError(
                f"damage_result must be DamageResult, got {type(self.damage_result)}"
            )
        if isinstance(self.assigned_target_damage, bool) or not isinstance(
            self.assigned_target_damage, int
        ):
            raise TypeError("assigned_target_damage must be an int")
        if self.assigned_target_damage < 0:
            raise ValueError("assigned_target_damage must be >= 0")
        if not isinstance(self.origin, SettlementOrigin):
            raise TypeError(f"origin must be SettlementOrigin, got {type(self.origin)}")

        if self.origin == SettlementOrigin.STAGE9:
            if self.damage_instance_id is None:
                raise ValueError("damage_instance_id is required when origin is STAGE9")
            if not isinstance(self.damage_instance_id, DamageInstanceId):
                raise TypeError(
                    f"damage_instance_id must be DamageInstanceId, got {type(self.damage_instance_id)}"
                )
            if self.lineage is None:
                raise ValueError("lineage is required when origin is STAGE9")
            if not isinstance(self.lineage, OperationLineage):
                raise TypeError(
                    f"lineage must be OperationLineage, got {type(self.lineage)}"
                )
        elif self.origin == SettlementOrigin.LEGACY_COMPAT:
            if self.damage_instance_id is not None:
                raise ValueError(
                    "damage_instance_id must be None when origin is LEGACY_COMPAT"
                )
            if self.lineage is not None:
                raise ValueError("lineage must be None when origin is LEGACY_COMPAT")
            if self.assigned_target_damage != self.damage_result.final_damage:
                raise ValueError(
                    f"assigned_target_damage ({self.assigned_target_damage}) must equal "
                    f"damage_result.final_damage ({self.damage_result.final_damage}) "
                    "when origin is LEGACY_COMPAT"
                )

    def __lt__(self, other: Any) -> bool:
        _forbid_ordering("DamageSettlementRequest", "<")

    def __le__(self, other: Any) -> bool:
        _forbid_ordering("DamageSettlementRequest", "<=")

    def __gt__(self, other: Any) -> bool:
        _forbid_ordering("DamageSettlementRequest", ">")

    def __ge__(self, other: Any) -> bool:
        _forbid_ordering("DamageSettlementRequest", ">=")


@dataclass(frozen=True, slots=True, order=False)
class DamageResolutionResult:
    """
    Model A 统一伤害结算结果。

    四层伤害事实永久分离：
    - Dtotal: damage.final_damage (Stage8 理论计算上限)
    - Dtarget: assigned_target_damage (分配到目标的结算兵力)
    - ActualTargetTroopLoss: actual_target_troop_loss (目标实际损失兵力)
    - CreditedDamage: credited_damage (显式归因层，标准单体结算等于实际扣兵)
    """

    damage: DamageResult
    assigned_target_damage: int
    actual_target_troop_loss: int
    target_troops_before: int
    target_troops_after: int
    target_defeated: bool
    credited_damage: int
    troop_change: TroopChangeResult | None
    damage_instance_id: DamageInstanceId | None = None
    lineage: OperationLineage | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.damage, DamageResult):
            raise TypeError(f"damage must be DamageResult, got {type(self.damage)}")
        if isinstance(self.assigned_target_damage, bool) or not isinstance(
            self.assigned_target_damage, int
        ):
            raise TypeError("assigned_target_damage must be an int")
        if self.assigned_target_damage < 0:
            raise ValueError("assigned_target_damage must be >= 0")
        if isinstance(self.actual_target_troop_loss, bool) or not isinstance(
            self.actual_target_troop_loss, int
        ):
            raise TypeError("actual_target_troop_loss must be an int")
        if self.actual_target_troop_loss < 0:
            raise ValueError("actual_target_troop_loss must be >= 0")
        if isinstance(self.target_troops_before, bool) or not isinstance(
            self.target_troops_before, int
        ):
            raise TypeError("target_troops_before must be an int")
        if self.target_troops_before < 0:
            raise ValueError("target_troops_before must be >= 0")
        if isinstance(self.target_troops_after, bool) or not isinstance(
            self.target_troops_after, int
        ):
            raise TypeError("target_troops_after must be an int")
        if self.target_troops_after < 0:
            raise ValueError("target_troops_after must be >= 0")
        if not isinstance(self.target_defeated, bool):
            raise TypeError("target_defeated must be a bool")
        if isinstance(self.credited_damage, bool) or not isinstance(
            self.credited_damage, int
        ):
            raise TypeError("credited_damage must be an int")
        if self.credited_damage < 0:
            raise ValueError("credited_damage must be >= 0")
        if self.actual_target_troop_loss != (
            self.target_troops_before - self.target_troops_after
        ):
            raise ValueError(
                f"actual_target_troop_loss ({self.actual_target_troop_loss}) must equal "
                f"target_troops_before ({self.target_troops_before}) - "
                f"target_troops_after ({self.target_troops_after})"
            )
        if self.troop_change is not None and not isinstance(
            self.troop_change, TroopChangeResult
        ):
            raise TypeError(
                f"troop_change must be TroopChangeResult or None, got {type(self.troop_change)}"
            )
        if self.damage_instance_id is not None and not isinstance(
            self.damage_instance_id, DamageInstanceId
        ):
            raise TypeError(
                f"damage_instance_id must be DamageInstanceId or None, got {type(self.damage_instance_id)}"
            )
        if self.lineage is not None and not isinstance(self.lineage, OperationLineage):
            raise TypeError(
                f"lineage must be OperationLineage or None, got {type(self.lineage)}"
            )
        if (self.damage_instance_id is None) != (self.lineage is None):
            raise ValueError(
                "damage_instance_id and lineage must either both be None (legacy) "
                "or both be non-None (Stage9)"
            )

    @property
    def dtotal(self) -> int:
        return self.damage.final_damage

    @property
    def requested_damage(self) -> int:
        return self.assigned_target_damage

    @property
    def defeated(self) -> bool:
        return self.target_defeated

    def __lt__(self, other: Any) -> bool:
        _forbid_ordering("DamageResolutionResult", "<")

    def __le__(self, other: Any) -> bool:
        _forbid_ordering("DamageResolutionResult", "<=")

    def __gt__(self, other: Any) -> bool:
        _forbid_ordering("DamageResolutionResult", ">")

    def __ge__(self, other: Any) -> bool:
        _forbid_ordering("DamageResolutionResult", ">=")


class DamageResolutionSystem:
    """统一协调理论伤害、实际扣兵与伤害结果事件。"""

    def __init__(
        self,
        damage_system: DamageSystem,
        troop_system: TroopSystem,
        *,
        coordinator: DamageInstanceCoordinator | None = None,
        defeat_cleanup_port: Any = None,
    ) -> None:
        self._damage = damage_system
        self._troops = troop_system
        self._coordinator = coordinator
        self._defeat_cleanup = defeat_cleanup_port


    def bind_coordinator(self, coordinator: DamageInstanceCoordinator) -> None:
        self._coordinator = coordinator

    @property
    def coordinator(self) -> DamageInstanceCoordinator | None:
        return self._coordinator

    def calculate(
        self,
        context: BattleContext,
        request: DamageRequest,
    ) -> DamageResult:
        return self._damage.calculate(context, request)

    def resolve(
        self,
        context: BattleContext,
        request: DamageRequest,
    ) -> DamageResolutionResult:
        damage = self.calculate(context, request)
        return self.apply_result(context, damage)

    def apply_result(
        self,
        context: BattleContext,
        damage: DamageResult,
    ) -> DamageResolutionResult:
        """
        Legacy full-settlement wrapper (LEGACY_COMPAT).

        每次调用均作为独立的 legacy operation，不受 Stage9 DamageInstance replay guard 约束。
        禁止添加 optional assigned_amount 参数。
        """
        legacy_request = DamageSettlementRequest(
            damage_result=damage,
            assigned_target_damage=damage.final_damage,
            damage_instance_id=None,
            lineage=None,
            origin=SettlementOrigin.LEGACY_COMPAT,
        )
        return self._settle_legacy(context, legacy_request)

    @staticmethod
    def _sourceless_payload(damage) -> dict:
        """无来源伤害（v4.79 铁索传递）的事件口径：actor_id 为空，payload
        带 ``sourceless`` 与 ``credit_owner``（框架统计按后者记施加者名下）。"""

        if not getattr(damage, "sourceless", False):
            return {}
        return {"sourceless": True, "credit_owner": damage.credit_owner}

    def _alert_consumed_detail(self, context: BattleContext, damage) -> dict | None:
        """v5.24：警戒消耗详情（挂进 final_modifiers 的警戒条目行）。

        本刀消耗的警戒实例 id 在 ``damage.alert_consumed_instance_id``；
        消耗后剩余层数/持有者/来源战法从状态实例读（消耗已结算）。
        """

        instance_id = getattr(damage, "alert_consumed_instance_id", None)
        if not instance_id:
            return None
        detail: dict = {"consumed": 1, "remaining_uses": 0}
        # 0 层耗尽时实例已从注册表移除（remove CONSUMED）——退回只报消耗。
        instance = context.states._instances.get(instance_id)
        if instance is not None:
            params = getattr(instance, "runtime_params", None)
            remaining = getattr(params, "remaining_uses", None)
            if isinstance(remaining, int):
                detail["remaining_uses"] = remaining
            detail["owner_id"] = instance.owner_id
            detail["skill_id"] = instance.source_skill_id
        return detail

    def _final_modifiers_payload(self, context: BattleContext, damage) -> list[dict]:
        """v5.24 最终增减伤「存储器」：把本次伤害最终池逐条真实前后值
        （来源战法/状态/武将、作用方向）序列化进 DAMAGE_DEALT payload，
        供渲染器在伤害行后逐条输出描述行（随事件消费，单次读取）。
        只带真正改变伤害值的条目（条件未满足/占位条目 input==output 不带）。
        警戒条目附 ``alert_consumed`` 详情（消耗层数/剩余/持有者）——渲染器
        据此在受方行后输出「警戒消耗」行（行序紧跟伤害行）。"""

        from .damage_modifiers import DamageModifierKind

        trace = getattr(damage, "pipeline_trace", None)
        modifier_result = getattr(trace, "modifier_result", None) if trace else None
        if modifier_result is None:
            return []
        alert_detail = self._alert_consumed_detail(context, damage)
        split_kinds = {
            DamageModifierKind.FINAL_INCOMING_DEFERRAL,
            DamageModifierKind.FINAL_INCOMING_SHARE,
        }
        rows: list[dict] = []
        for applied in modifier_result.applied_modifiers:
            item = applied.contribution
            delta = applied.output_damage - applied.input_damage
            if abs(delta) < 1e-12 and item.kind not in split_kinds:
                continue
            source = item.source
            row = {
                "kind": item.kind.value,
                "owner_id": source.owner_id,
                "applied_by": source.applied_by_unit_id,
                "source_skill_id": source.source_skill_id,
                "source_state_id": source.source_state_id,
                "source_state_instance_id": source.source_state_instance_id,
                "input_damage": applied.input_damage,
                "output_damage": applied.output_damage,
                "operand": applied.original_operand,
            }
            if (
                alert_detail is not None
                and item.kind is DamageModifierKind.FINAL_INCOMING_REDUCTION
                and source.source_state_id == "vigilance"
                and not any("alert_consumed" in r for r in rows)
            ):
                row["alert_consumed"] = alert_detail
            rows.append(row)
        return rows

    def _publish_prevented_event(
        self,
        context: BattleContext,
        damage: DamageResult,
        *,
        provenance_payload: dict,
    ) -> None:
        """被防止伤害的事件口径（2026-11-18 本地语义）：

        - 规避/免伤：伤害不存在，只发布 ``DAMAGE_PREVENTED``；
        - 抵御：伤害发生过但降为 0，发布 ``DAMAGE_DEALT``（damage=0 且带
          ``barrier_zero`` 标记），使造成/受到伤害类触发器照常派发。
        """

        if damage.prevented_by_state_id == "barrier":
            target = context.get_unit(damage.target_id)
            context.event_bus.publish(
                event_type=EventType.DAMAGE_DEALT,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=None if damage.sourceless else damage.source_id,
                target_id=damage.target_id,
                payload={
                    "damage": 0,
                    "requested_damage": damage.final_damage,
                    "damage_type": damage.damage_type.value,
                    "source_type": damage.source_type.value,
                    "coefficient": damage.coefficient,
                    "base_damage": damage.base_damage,
                    "scaled_damage": damage.scaled_damage,
                    "target_remaining_troops": target.troops,
                    "barrier_zero": True,
                    **self._sourceless_payload(damage),
                    **provenance_payload,
                },
            )
            return
        context.event_bus.publish(
            event_type=EventType.DAMAGE_PREVENTED,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=None if damage.sourceless else damage.source_id,
            target_id=damage.target_id,
            payload={
                "damage_type": damage.damage_type.value,
                "source_type": damage.source_type.value,
                "coefficient": damage.coefficient,
                "base_damage": damage.base_damage,
                "scaled_damage": damage.scaled_damage,
                "requested_damage": damage.final_damage,
                "reason_state_id": damage.prevented_by_state_id,
                **self._sourceless_payload(damage),
                **provenance_payload,
            },
        )

    def _settle_legacy(
        self,
        context: BattleContext,
        request: DamageSettlementRequest,
    ) -> DamageResolutionResult:
        """
        Private legacy settlement execution seam.
        """
        if not isinstance(request, DamageSettlementRequest):
            raise TypeError(
                f"request must be DamageSettlementRequest, got {type(request)}"
            )
        if request.origin != SettlementOrigin.LEGACY_COMPAT:
            raise ValueError(
                f"_settle_legacy requires LEGACY_COMPAT origin, got {request.origin}"
            )

        damage = request.damage_result
        target = context.get_unit(damage.target_id)
        target_troops_before = target.troops

        provenance_payload = {
            "source_skill_id": damage.source_skill_id,
            "source_state_id": damage.source_state_id,
            "source_state_instance_id": damage.source_state_instance_id,
            "source_generation_id": (
                str(damage.source_generation_id)
                if damage.source_generation_id is not None
                else None
            ),
        }

        if damage.prevented:
            self._publish_prevented_event(
                context,
                damage,
                provenance_payload=provenance_payload,
            )
            return DamageResolutionResult(
                damage=damage,
                assigned_target_damage=request.assigned_target_damage,
                actual_target_troop_loss=0,
                target_troops_before=target_troops_before,
                target_troops_after=target_troops_before,
                target_defeated=False,
                credited_damage=0,
                troop_change=None,
                damage_instance_id=None,
                lineage=None,
            )

        was_alive = target.is_alive
        troop_change = self._troops.apply_damage(target, request.assigned_target_damage)
        target_troops_after = target.troops
        actual_target_troop_loss = target_troops_before - target_troops_after

        context.event_bus.publish(
            event_type=EventType.DAMAGE_DEALT,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=None if damage.sourceless else damage.source_id,
            target_id=damage.target_id,
            payload={
                "damage": troop_change.actual_change,
                "requested_damage": damage.final_damage,
                "damage_type": damage.damage_type.value,
                "source_type": damage.source_type.value,
                "coefficient": damage.coefficient,
                "base_damage": damage.base_damage,
                "scaled_damage": damage.scaled_damage,
                "target_remaining_troops": troop_change.remaining_troops,
                # v5.24：最终增减伤逐条真实值（伤害后缀行的数据源）。
                "final_modifiers": self._final_modifiers_payload(context, damage),
                **self._sourceless_payload(damage),
                **provenance_payload,
            },
)

        target_defeated = was_alive and not target.is_alive
        if target_defeated:
            context.event_bus.publish(
                event_type=EventType.UNIT_DEFEATED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=None if damage.sourceless else damage.source_id,
                target_id=damage.target_id,
                payload={
                    "target_name": target.name,
                    **self._sourceless_payload(damage),
                },
            )
            defeat_cleanup = (
                self._defeat_cleanup
                or getattr(getattr(context, "systems", None), "defeat_cleanup_port", None)
            )
            if defeat_cleanup is not None:
                defeat_cleanup.commit_defeat(
                    context,
                    defeated_unit_id=target.unit_id,
                    defeat_source_ref=(
                        None if damage.sourceless else damage.source_id
                    ),
                )


        return DamageResolutionResult(
            damage=damage,
            assigned_target_damage=request.assigned_target_damage,
            actual_target_troop_loss=actual_target_troop_loss,
            target_troops_before=target_troops_before,
            target_troops_after=target_troops_after,
            target_defeated=target_defeated,
            credited_damage=actual_target_troop_loss,
            troop_change=troop_change,
            damage_instance_id=None,
            lineage=None,
        )

    def settle(
        self,
        context: BattleContext,
        request: DamageSettlementRequest,
        permit: DamageSettlementPermit,
    ) -> DamageResolutionResult:
        """
        Stage9 typed destructive settlement entry point.

        原子验证顺序：
        1. request.origin == STAGE9
        2. permit.damage_instance_id == request.damage_instance_id
        3. coordinator ownership, matching lineage, and unconsumed state
        4. 消费 permit (ONLY AFTER CONSUME 进行扣兵与事件发布)
        """
        if not isinstance(request, DamageSettlementRequest):
            raise TypeError(
                f"request must be DamageSettlementRequest, got {type(request)}"
            )
        if not isinstance(permit, DamageSettlementPermit):
            raise TypeError(f"permit must be DamageSettlementPermit, got {type(permit)}")

        if request.origin != SettlementOrigin.STAGE9:
            raise ValueError(
                f"DamageResolutionSystem.settle() requires STAGE9 origin, got {request.origin}"
            )

        if permit.damage_instance_id != request.damage_instance_id:
            raise ValueError(
                f"permit damage_instance_id ({permit.damage_instance_id}) does not match "
                f"request damage_instance_id ({request.damage_instance_id})"
            )

        if self._coordinator is None:
            raise ValueError(
                "DamageResolutionSystem has no registered DamageInstanceCoordinator to validate permit"
            )

        # 原子验证并消耗 permit (在任何扣兵与事件发布前必须先行消耗)
        self._coordinator.validate_and_consume_permit(
            context=context,
            permit=permit,
            request=request,
        )

        damage = request.damage_result
        target = context.get_unit(damage.target_id)
        target_troops_before = target.troops

        provenance_payload = {
            "source_skill_id": damage.source_skill_id,
            "source_state_id": damage.source_state_id,
            "source_state_instance_id": damage.source_state_instance_id,
            "source_generation_id": (
                str(damage.source_generation_id)
                if damage.source_generation_id is not None
                else None
            ),
        }

        if damage.prevented:
            self._publish_prevented_event(
                context,
                damage,
                provenance_payload=provenance_payload,
            )
            return DamageResolutionResult(
                damage=damage,
                assigned_target_damage=request.assigned_target_damage,
                actual_target_troop_loss=0,
                target_troops_before=target_troops_before,
                target_troops_after=target_troops_before,
                target_defeated=False,
                credited_damage=0,
                troop_change=None,
                damage_instance_id=request.damage_instance_id,
                lineage=request.lineage,
            )

        was_alive = target.is_alive
        troop_change = self._troops.apply_damage(target, request.assigned_target_damage)
        target_troops_after = target.troops
        actual_target_troop_loss = target_troops_before - target_troops_after
        credited_damage = actual_target_troop_loss

        context.event_bus.publish(
            event_type=EventType.DAMAGE_DEALT,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=None if damage.sourceless else damage.source_id,
            target_id=damage.target_id,
            payload={
                "damage": actual_target_troop_loss,
                "requested_damage": request.assigned_target_damage,
                "damage_type": damage.damage_type.value,
                "source_type": damage.source_type.value,
                "coefficient": damage.coefficient,
                "base_damage": damage.base_damage,
                "scaled_damage": damage.scaled_damage,
                "target_remaining_troops": troop_change.remaining_troops,
                # v5.24：最终增减伤逐条真实值（伤害后缀行的数据源）。
                "final_modifiers": self._final_modifiers_payload(context, damage),
                **self._sourceless_payload(damage),
                **provenance_payload,
            },
)

        target_defeated = was_alive and not target.is_alive
        if target_defeated:
            context.event_bus.publish(
                event_type=EventType.UNIT_DEFEATED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=None if damage.sourceless else damage.source_id,
                target_id=damage.target_id,
                payload={
                    "target_name": target.name,
                    **self._sourceless_payload(damage),
                },
            )
            defeat_cleanup = (
                self._defeat_cleanup
                or getattr(getattr(context, "systems", None), "defeat_cleanup_port", None)
            )
            if defeat_cleanup is not None:
                defeat_cleanup.commit_defeat(
                    context,
                    defeated_unit_id=target.unit_id,
                    defeat_source_ref=(
                        None if damage.sourceless else damage.source_id
                    ),
                )


        return DamageResolutionResult(
            damage=damage,
            assigned_target_damage=request.assigned_target_damage,
            actual_target_troop_loss=actual_target_troop_loss,
            target_troops_before=target_troops_before,
            target_troops_after=target_troops_after,
            target_defeated=target_defeated,
            credited_damage=credited_damage,
            troop_change=troop_change,
            damage_instance_id=request.damage_instance_id,
            lineage=request.lineage,
        )


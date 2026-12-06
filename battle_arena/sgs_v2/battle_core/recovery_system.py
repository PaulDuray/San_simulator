from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace as dataclass_replace
from enum import Enum

from .context import BattleContext
from .events import EventType
from .equipment_effectiveness import (
    EquipmentContributionRef,
    EquipmentEffectivenessBoundaryError,
    EquipmentEffectivenessPolicy,
    EquipmentEffectivenessStatus,
)
from .execution_right_runtime import (
    RecoveryExecutionPreventionPolicy,
    RecoveryExecutionPreventionRequest,
    RecoveryExecutionPreventionStatus,
)
from .official_state_catalog import OfficialStateId
from .stage9_integerization import ExactRatio
from .state_generation import StateApplicationGenerationId
from .troop_system import TroopChangeResult, TroopSystem


def _validate_required_id(value: str, field_name: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a str")
    if not value.strip():
        raise ValueError(f"{field_name} cannot be empty or whitespace")


def _validate_optional_id(value: str | None, field_name: str) -> None:
    if value is None:
        return
    _validate_required_id(value, field_name)


def _validate_state_provenance_pair(
    source_state_id: str | None,
    source_state_instance_id: str | None,
) -> None:
    if (source_state_id is None) != (source_state_instance_id is None):
        raise ValueError(
            "source_state_id and source_state_instance_id must both be set or both be None"
        )


class RecoveryModifierPolicy(str, Enum):
    NONE = "NONE"
    APPLY = "APPLY"


@dataclass(frozen=True, slots=True)
class RecoveryRequest:
    source_id: str | None
    target_id: str
    amount: int
    source_skill_id: str | None = None
    source_state_id: str | None = None
    source_state_instance_id: str | None = None
    source_generation_id: StateApplicationGenerationId | None = None
    modifier_policy: RecoveryModifierPolicy = RecoveryModifierPolicy.NONE
    # 治疗转移内部路由标记：转移出的治疗不再二次转移（防递归）。
    suppress_healing_transfer: bool = False
    # 治疗转移溯源（v4.88 移花接木口径）：转移部分的战报归因 / 统计 / 账本
    # 改按转移战法（施加者 + 战法 ID）记——由 _resolve_healing_transfer 在
    # 递归派发时写入；None = 非转移治疗（原治疗者/原战法语义不变）。
    transfer_skill_id: str | None = None
    transfer_source_id: str | None = None
    transfer_state_id: str | None = None

    def __post_init__(self) -> None:
        _validate_optional_id(self.source_id, "source_id")
        _validate_optional_id(self.transfer_skill_id, "transfer_skill_id")
        _validate_optional_id(self.transfer_source_id, "transfer_source_id")
        _validate_optional_id(self.transfer_state_id, "transfer_state_id")
        _validate_required_id(self.target_id, "target_id")
        _validate_optional_id(self.source_skill_id, "source_skill_id")
        _validate_optional_id(self.source_state_id, "source_state_id")
        _validate_optional_id(
            self.source_state_instance_id,
            "source_state_instance_id",
        )
        _validate_state_provenance_pair(
            self.source_state_id,
            self.source_state_instance_id,
        )
        if self.source_generation_id is not None and not isinstance(
            self.source_generation_id, StateApplicationGenerationId
        ):
            raise TypeError("source_generation_id must be a StateApplicationGenerationId or None")
        if not isinstance(self.modifier_policy, RecoveryModifierPolicy):
            raise TypeError("modifier_policy must be a RecoveryModifierPolicy")
        if isinstance(self.amount, bool) or not isinstance(self.amount, int):
            raise TypeError("amount must be an int")
        if self.amount < 0:
            raise ValueError("amount must be >= 0")

    @property
    def base_amount(self) -> int:
        """Recovery quantity before the canonical recovery-modifier stage."""
        return self.amount


@dataclass(frozen=True, slots=True)
class RecoveryModifierContribution:
    ratio: ExactRatio
    equipment_contribution_ref: EquipmentContributionRef | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.ratio, ExactRatio):
            raise TypeError("ratio must be ExactRatio")
        if self.equipment_contribution_ref is not None and not isinstance(
            self.equipment_contribution_ref, EquipmentContributionRef
        ):
            raise TypeError("equipment_contribution_ref must be EquipmentContributionRef or None")


RecoveryModifierProvider = Callable[
    [BattleContext, RecoveryRequest],
    ExactRatio | RecoveryModifierContribution,
]


class RecoveryPreventionReason(str, Enum):
    HEALING_BAN = "HEALING_BAN"
    TARGET_DEFEATED = "TARGET_DEFEATED"
    FOUNDATION_POLICY = "FOUNDATION_POLICY"


@dataclass(frozen=True, slots=True)
class RecoveryResolvedResult:
    request: RecoveryRequest
    troop_change: TroopChangeResult
    source_generation_id: StateApplicationGenerationId | None = None
    modified_recovery: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.request, RecoveryRequest):
            raise TypeError("request must be a RecoveryRequest")
        if not isinstance(self.troop_change, TroopChangeResult):
            raise TypeError("troop_change must be a TroopChangeResult")
        if self.source_generation_id is not None and not isinstance(
            self.source_generation_id, StateApplicationGenerationId
        ):
            raise TypeError("source_generation_id must be a StateApplicationGenerationId or None")
        if self.modified_recovery is not None:
            if isinstance(self.modified_recovery, bool) or not isinstance(self.modified_recovery, int):
                raise TypeError("modified_recovery must be an int or None")
            if self.modified_recovery < 0:
                raise ValueError("modified_recovery must be >= 0")

    @property
    def actual_recovery(self) -> int:
        return self.troop_change.actual_change

    @property
    def settled_request_amount(self) -> int:
        return self.request.amount if self.modified_recovery is None else self.modified_recovery


@dataclass(frozen=True, slots=True)
class RecoveryPreventedResult:
    request: RecoveryRequest
    reason: RecoveryPreventionReason
    reason_state_id: str | None
    source_generation_id: StateApplicationGenerationId | None = None
    modified_recovery: int | None = None
    reason_key: str | None = None
    internal_reason_keys: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.request, RecoveryRequest):
            raise TypeError("request must be a RecoveryRequest")
        if not isinstance(self.reason, RecoveryPreventionReason):
            raise TypeError("reason must be a RecoveryPreventionReason")
        if self.source_generation_id is not None and not isinstance(
            self.source_generation_id, StateApplicationGenerationId
        ):
            raise TypeError("source_generation_id must be a StateApplicationGenerationId or None")
        if self.modified_recovery is not None:
            if isinstance(self.modified_recovery, bool) or not isinstance(self.modified_recovery, int):
                raise TypeError("modified_recovery must be an int or None")
            if self.modified_recovery < 0:
                raise ValueError("modified_recovery must be >= 0")
        keys = tuple(self.internal_reason_keys)
        if any(not isinstance(key, str) or not key.strip() for key in keys):
            raise ValueError("internal_reason_keys must contain non-empty strings")
        object.__setattr__(self, "internal_reason_keys", keys)

        healing_ban_id = OfficialStateId.HEALING_BAN.value
        if self.reason is RecoveryPreventionReason.HEALING_BAN:
            if self.reason_state_id != healing_ban_id:
                raise ValueError(
                    "HEALING_BAN prevention must use the official healing_ban state id"
                )
        elif self.reason is RecoveryPreventionReason.TARGET_DEFEATED:
            if self.reason_state_id is not None:
                raise ValueError(
                    "TARGET_DEFEATED prevention cannot include reason_state_id"
                )
        elif self.reason is RecoveryPreventionReason.FOUNDATION_POLICY:
            if self.reason_state_id is not None:
                raise ValueError(
                    "FOUNDATION_POLICY prevention cannot include reason_state_id"
                )
            if not isinstance(self.reason_key, str) or not self.reason_key.strip():
                raise ValueError(
                    "FOUNDATION_POLICY prevention requires a non-empty reason_key"
                )

    @property
    def settled_request_amount(self) -> int:
        return self.request.amount if self.modified_recovery is None else self.modified_recovery


RecoveryResult = RecoveryResolvedResult | RecoveryPreventedResult


class RecoverySystem:
    """统一恢复结算入口；Recovery Modifier 的 second CEIL 只在这里发生。"""

    def __init__(
        self,
        troop_system: TroopSystem,
        stage11_state_runtime=None,
        recovery_modifier_provider: RecoveryModifierProvider | None = None,
        equipment_effectiveness_policy: EquipmentEffectivenessPolicy | None = None,
        execution_prevention_policy: RecoveryExecutionPreventionPolicy | None = None,
    ) -> None:
        if recovery_modifier_provider is not None and not callable(recovery_modifier_provider):
            raise TypeError("recovery_modifier_provider must be callable or None")
        self._troops = troop_system
        self._stage11 = stage11_state_runtime
        self._recovery_modifier_provider = recovery_modifier_provider
        self._equipment_effectiveness_policy = equipment_effectiveness_policy
        self._execution_prevention_policy = execution_prevention_policy
        # 治疗转移结算钩子（v4.88，框架注入）：转移子治疗走内层递归
        # resolve、不经框架观察器包装——引擎在每个转移子请求结算后回调
        # hook(context, request, result)，供框架把转移治疗记入账本
        # （移花接木口径：算转移战法造成的治疗）。None = 不回调。
        self._transfer_resolved_hook = None

    @property
    def equipment_effectiveness_policy(self) -> EquipmentEffectivenessPolicy | None:
        return self._equipment_effectiveness_policy

    @property
    def execution_prevention_policy(self) -> RecoveryExecutionPreventionPolicy | None:
        return self._execution_prevention_policy

    def _resolve_healing_transfer(self, context, target_id, modified_recovery):
        """治疗转移汇总（鸭子类型，参见 special_state_query）。

        - 独立状态参数：``healing_transfer_rate`` + ``healing_transfer_targets``
          （施加时冻结的目标 ID 元组）；
        - 特殊状态效果：``special_effects`` 中 ``kind == "healing_transfer"``，
          ``transfer_rate`` + ``transfer_targets``（施加时冻结的目标 ID 元组）。

        返回 ``(持有者保留量, [(转移目标 ID, 转移量), ...])``；无转移时 None。
        多条转移叠加后总量按原治疗量封顶；转移目标需存活且非持有者本人。
        """

        entries: list[tuple[float, tuple[str, ...], str | None, str | None, str | None]] = []
        policy = self._stage11

        def _effective(instance) -> bool:
            if policy is None:
                return True
            checker = getattr(policy, "is_effective", None)
            if checker is not None:
                return bool(checker(context, instance))
            return bool(policy.evaluate_state(context, instance).effective)

        for instance in context.states.states_of(target_id):
            if not _effective(instance):
                continue
            params = instance.runtime_params
            # 转移溯源（v4.88）：转移状态实例的施加者与施加战法（移花接木）
            # 随条目携带，供战报/统计/账本归因。
            instance_skill_id = getattr(instance, "source_skill_id", None)
            instance_source_id = getattr(instance, "source_id", None)
            rate = getattr(params, "healing_transfer_rate", None)
            targets = getattr(params, "healing_transfer_targets", None)
            if rate and targets:
                entries.append((
                    float(rate),
                    tuple(targets),
                    instance_skill_id,
                    instance_source_id,
                    instance.state_id,
                ))
            for effect in getattr(params, "special_effects", None) or ():
                if getattr(effect, "kind", None) != "healing_transfer":
                    continue
                effect_rate = getattr(effect, "transfer_rate", None)
                effect_targets = getattr(effect, "transfer_targets", None)
                if effect_rate and effect_targets:
                    entries.append((
                        float(effect_rate),
                        tuple(effect_targets),
                        instance_skill_id,
                        instance_source_id,
                        instance.state_id,
                    ))
        if not entries:
            return None

        routes: list[tuple[str, int, str | None, str | None, str | None]] = []
        transferred = 0
        for rate, targets, skill_id, source_id, state_id in entries:
            share = int(-(-int(modified_recovery * rate * 1000) // 1000))
            share = min(share, max(0, modified_recovery - transferred))
            if share <= 0:
                continue
            for candidate_id in targets:
                if candidate_id == target_id:
                    continue
                unit = context.get_unit(candidate_id)
                if unit is None or not unit.is_alive:
                    continue
                routes.append((candidate_id, share, skill_id, source_id, state_id))
                transferred += share
                break
        if not routes or transferred <= 0:
            return None
        return (modified_recovery - transferred, routes)

    @staticmethod
    def _ceil_ratio(base: int, ratio: ExactRatio) -> int:
        if isinstance(base, bool) or not isinstance(base, int):
            raise TypeError("base must be an int")
        if not isinstance(ratio, ExactRatio):
            raise TypeError("recovery modifier provider must return ExactRatio")
        if base < 0:
            raise ValueError("base must be >= 0")
        if ratio.numerator < 0:
            raise ValueError("recovery modifier ratio must be >= 0")
        if base == 0 or ratio.numerator == 0:
            return 0
        num = base * ratio.numerator
        den = ratio.denominator
        return (num + den - 1) // den

    def _apply_recovery_modifier(
        self,
        context: BattleContext,
        request: RecoveryRequest,
    ) -> int:
        if request.amount == 0 or request.modifier_policy is RecoveryModifierPolicy.NONE:
            return request.amount

        contribution = (
            ExactRatio(1, 1)
            if self._recovery_modifier_provider is None
            else self._recovery_modifier_provider(context, request)
        )
        if isinstance(contribution, RecoveryModifierContribution):
            ref = contribution.equipment_contribution_ref
            if ref is not None:
                if self._equipment_effectiveness_policy is None:
                    raise RuntimeError(
                        "equipment-owned recovery modifier has no effectiveness policy"
                    )
                decision = self._equipment_effectiveness_policy.evaluate_contribution(
                    context, ref
                )
                if decision.status is EquipmentEffectivenessStatus.UNSUPPORTED_BOUNDARY:
                    raise EquipmentEffectivenessBoundaryError(
                        f"unsupported equipment recovery-modifier boundary: {ref!r}"
                    )
                if not decision.effective:
                    return request.amount
            ratio = contribution.ratio
        else:
            ratio = contribution
        return self._ceil_ratio(request.amount, ratio)

    def resolve(
        self,
        context: BattleContext,
        request: RecoveryRequest,
    ) -> RecoveryResult:
        if not isinstance(request, RecoveryRequest):
            raise TypeError("request must be a RecoveryRequest")

        target = context.get_unit(request.target_id)

        if not target.is_alive:
            return self._prevent(
                context,
                request,
                RecoveryPreventionReason.TARGET_DEFEATED,
                reason_state_id=None,
                modified_recovery=None,
            )

        modified_recovery = self._apply_recovery_modifier(context, request)
        # 文档：最终回复不能大于目标的伤兵数。
        wounded_capacity = target.wounded_troops or 0
        if not target._wounded_pool_authoritative:
            # 兼容旧快照：与 TroopSystem.restore 的迁移缝保持一致。
            wounded_capacity = max(
                wounded_capacity, target.max_troops - target.troops
            )
        if modified_recovery > wounded_capacity:
            modified_recovery = wounded_capacity

        prevention = None
        if self._execution_prevention_policy is not None:
            prevention = self._execution_prevention_policy.evaluate(
                context,
                RecoveryExecutionPreventionRequest(
                    source_id=request.source_id,
                    target_id=request.target_id,
                    modified_recovery=modified_recovery,
                ),
            )
            if prevention.status is RecoveryExecutionPreventionStatus.UNSUPPORTED_BOUNDARY:
                raise RuntimeError(
                    "recovery execution prevention reached unsupported boundary"
                )

        healing_ban_id = OfficialStateId.HEALING_BAN.value
        if self._stage11 is not None:
            healing_banned = self._stage11.healing_block_active(
                context, target.unit_id
            )
        else:
            healing_banned = context.states.has(
                owner_id=target.unit_id, state_id=healing_ban_id
            )

        foundation_keys = (
            ()
            if prevention is None
            else tuple(cause.reason_key for cause in prevention.causes)
        )
        healing_block_applies = modified_recovery > 0 and healing_banned

        if healing_block_applies:
            return self._prevent(
                context,
                request,
                RecoveryPreventionReason.HEALING_BAN,
                reason_state_id=healing_ban_id,
                modified_recovery=modified_recovery,
                internal_reason_keys=foundation_keys + ("HEALING_BAN",),
            )

        if (
            prevention is not None
            and prevention.status is RecoveryExecutionPreventionStatus.PREVENT
        ):
            return self._prevent(
                context,
                request,
                RecoveryPreventionReason.FOUNDATION_POLICY,
                reason_state_id=None,
                modified_recovery=modified_recovery,
                reason_key=prevention.causes[0].reason_key,
                internal_reason_keys=foundation_keys,
            )

        # 治疗转移：在禁疗/准入判定之后拆分（被禁疗/阻止的治疗不转移）。
        transfer_plan = None
        if modified_recovery > 0 and not request.suppress_healing_transfer:
            transfer_plan = self._resolve_healing_transfer(
                context, target.unit_id, modified_recovery
            )
            if transfer_plan is not None:
                modified_recovery = transfer_plan[0]

        troop_change = self._troops.restore(target, modified_recovery)

        # 治疗转移（移花接木等）：持有者保留扣减后的部分，转移部分路由给
        # 各转移目标（走完整 resolve 管线，受其禁疗/受疗修正/伤兵池约束；
        # suppress 标记防递归）。
        if transfer_plan is not None:
            for (
                transfer_target_id,
                transfer_amount,
                transfer_skill_id,
                transfer_source_id,
                transfer_state_id,
            ) in transfer_plan[1]:
                transfer_request = dataclass_replace(
                    request,
                    target_id=transfer_target_id,
                    amount=transfer_amount,
                    suppress_healing_transfer=True,
                    transfer_skill_id=transfer_skill_id,
                    transfer_source_id=transfer_source_id,
                    transfer_state_id=transfer_state_id,
                )
                transfer_result = self.resolve(context, transfer_request)
                hook = getattr(self, "_transfer_resolved_hook", None)
                if hook is not None:
                    hook(context, transfer_request, transfer_result)
        result = RecoveryResolvedResult(
            request=request,
            troop_change=troop_change,
            source_generation_id=request.source_generation_id,
            modified_recovery=modified_recovery,
        )

        if troop_change.actual_change > 0:
            context.event_bus.publish(
                event_type=EventType.TROOPS_RECOVERED,
                phase=context.current_phase,
                round_no=context.current_round,
                actor_id=request.source_id,
                target_id=request.target_id,
                payload={
                    "source_id": request.source_id,
                    "source_skill_id": request.source_skill_id,
                    "source_state_id": request.source_state_id,
                    "source_state_instance_id": request.source_state_instance_id,
                    "source_generation_id": (
                        str(request.source_generation_id)
                        if request.source_generation_id
                        else None
                    ),
                    "target_id": request.target_id,
                    "base_recovery": request.amount,
                    "modified_recovery": modified_recovery,
                    "requested_recovery": modified_recovery,
                    "actual_recovery": troop_change.actual_change,
                    "remaining_troops": troop_change.remaining_troops,
                    # 治疗转移溯源（v4.88）：战报归因 / 统计 / 账本改按
                    # 转移战法记（移花接木口径）。
                    "transfer_skill_id": request.transfer_skill_id,
                    "transfer_source_id": request.transfer_source_id,
                    "transfer_state_id": request.transfer_state_id,
                },
            )

        return result

    @staticmethod
    def _prevent(
        context: BattleContext,
        request: RecoveryRequest,
        reason: RecoveryPreventionReason,
        *,
        reason_state_id: str | None,
        modified_recovery: int | None,
        reason_key: str | None = None,
        internal_reason_keys: tuple[str, ...] = (),
    ) -> RecoveryPreventedResult:
        result = RecoveryPreventedResult(
            request=request,
            reason=reason,
            reason_state_id=reason_state_id,
            source_generation_id=request.source_generation_id,
            modified_recovery=modified_recovery,
            reason_key=reason_key,
            internal_reason_keys=internal_reason_keys,
        )
        settled_request = request.amount if modified_recovery is None else modified_recovery
        context.event_bus.publish(
            event_type=EventType.RECOVERY_PREVENTED,
            phase=context.current_phase,
            round_no=context.current_round,
            actor_id=request.source_id,
            target_id=request.target_id,
            payload={
                "source_id": request.source_id,
                "source_skill_id": request.source_skill_id,
                "source_state_id": request.source_state_id,
                "source_state_instance_id": request.source_state_instance_id,
                "source_generation_id": (
                    str(request.source_generation_id)
                    if request.source_generation_id
                    else None
                ),
                "target_id": request.target_id,
                "base_recovery": request.amount,
                "modified_recovery": modified_recovery,
                "requested_recovery": settled_request,
                "reason": reason.value,
                "reason_state_id": reason_state_id,
                "reason_key": reason_key,
                # 治疗转移溯源（v4.88）：转移目标被禁疗拦截时，战报改按
                # 「本次【转移战法】无效」归因。
                "transfer_skill_id": request.transfer_skill_id,
                "transfer_source_id": request.transfer_source_id,
                "transfer_state_id": request.transfer_state_id,
            },
        )
        return result

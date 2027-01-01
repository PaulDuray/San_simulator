# -*- coding:utf-8 -*-
"""active_skills - 主动/突击战法的框架级调度。

2026 版引擎在 PRE_BATTLE 自动调度 PASSIVE / FORMATION / TROOP / COMMAND，
但回合循环只执行普通攻击（含引擎内置的突击追击状态），**不自动调度
SkillType.ACTIVE 的通用主动战法**。本模块在不修改引擎源码的前提下补齐：

- 单位行动时先判定并释放主动战法；
- 普通攻击命中后判定突击战法（继承实际目标）；
- 支持"需要准备"的主动战法（准备一回合后必发）；
- 每次释放都记录为 SkillCastRecord，供战报与统计使用。
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace

from sgs_v2.battle_core.context import BattleContext
from sgs_v2.battle_core.events import EventType
from sgs_v2.battle_core.numeric_validation import validate_probability
from sgs_v2.battle_core.provider_identity import SkillProviderRef
from sgs_v2.battle_core.skill_definition import (
    ApplyStateSkillEffectSpec,
    PreparationMode,
    RecoverySkillEffectSpec,
    SkillDefinition,
    SkillTargetMode,
    SkillType,
)
from sgs_v2.battle_core.stage10_state_params import ContinuousDamageStateParams
from sgs_v2.battle_core.skill_operation_admission import SkillOperationAdmissionRequest
from sgs_v2.battle_core.skill_resolver import SkillResolutionStatus
from sgs_v2.battle_core.skill_runtime import SkillRuntime
from sgs_v2.battle_core.target_resolution_system import (
    RedirectReason,
    TargetResolutionResult,
)
from sgs_v2.battle_core.unit import UnitRuntime

from .activation_rules import effective_activation_chance
from .custom_skills import ASSAULT_TARGET_INHERIT
from .removability import state_side
from .state_mutation import MutationKind, MutationRequest, mutate_matching
from .special_states import MING_CE_STATE_ID, MingCeStateParams
from .chance import unit_chance
from .targeting import select_targets
from .state_effect_gate import register_instance_effect_chance

STATUS_ACTIVATED = "ACTIVATED"
STATUS_ACTIVATION_FAILED = "ACTIVATION_FAILED"
STATUS_NO_VALID_TARGET = "NO_VALID_TARGET"
STATUS_DENIED = "DENIED"
STATUS_PREPARING = "PREPARING"
STATUS_PREPARED_ACTIVATED = "PREPARED_ACTIVATED"

# 准备战法第一段（prepare_effects）的元数据键后缀。
PREPARE_KEY_SUFFIX = "#prepare"
EFFECT_PLANS_KEY = "arena_effect_plans"


def _plan_has_effects(plan) -> bool:
    """执行计划是否含实际效果（v4.81：计划由动作构成，载体占位不算）。

    纯触发器型兵种/阵法（效果全写在触发器里）的计划不含任何动作，不应
    据此产生战法记录；``dispel`` / ``cleanse`` 型计划必须照常执行。
    """

    if getattr(plan, "lowered_actions", ()):
        return True
    if getattr(plan, "user_actions", ()):
        return True
    if getattr(plan, "dispel", None) is not None:
        return True
    if getattr(plan, "cleanse", None) is not None:
        return True
    return False


@dataclass(frozen=True, slots=True)
class SkillCastRecord:
    """一次战法释放的观测记录（按事件序列位置排序）。"""

    sequence: int
    round_no: int
    actor_id: str
    actor_name: str
    skill_id: str
    skill_name: str
    skill_type: str
    status: str
    target_ids: tuple[str, ...] = ()
    damage_target_ids: tuple[str, ...] = ()
    damage_total: int = 0
    recovery_total: int = 0
    applied_states: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PlanExecutionOutcome:
    resolved_any: bool
    target_ids: tuple[str, ...] = ()
    damage_target_ids: tuple[str, ...] = ()


class ActiveSkillScheduler:
    """在单位行动阶段驱动主动战法、在普攻之后驱动突击战法。"""

    ACTIVE_CAST_KEY = "arena_active_cast"
    CANCEL_ACTIVE_CAST_KEY = "arena_cancel_active_cast"

    def __init__(self, context: BattleContext, systems) -> None:
        self._context = context
        self._systems = systems
        self._preparing: set[tuple[str, int]] = set()
        self._last_cast: dict[tuple[str, str], int] = {}
        # 强制发动（force_cast / 明策）的重入深度：>0 表示正在强制发动中。
        # v4.73 由 _ming_ce_depth 改名并统一计数（明策守卫与 force_cast 共用）。
        self._force_cast_depth = 0
        self.records: list[SkillCastRecord] = []

    # ------------------------------------------------------------------ 查询
    def _runtimes_of(self, unit_id: str) -> list[SkillRuntime]:
        runtimes = [
            runtime
            for runtime in self._context.skill_runtimes.values()
            if runtime.owner_id == unit_id and runtime.enabled
        ]
        runtimes.sort(
            key=lambda item: -1 if item.skill_slot is None else int(item.skill_slot)
        )
        return runtimes

    def _admitted(self, runtime: SkillRuntime) -> bool:
        if runtime.skill_slot is None:
            return runtime.enabled
        coordinator = self._systems.skill_operation_admission_coordinator
        provider = SkillProviderRef(
            runtime.owner_id, runtime.skill_slot, runtime.definition.skill_id
        )
        decision = coordinator.evaluate(
            self._context,
            SkillOperationAdmissionRequest(
                actor_id=runtime.owner_id,
                provider_ref=provider,
                skill_type=runtime.definition.skill_type,
                preparation_mode=runtime.definition.preparation_mode,
            ),
        )
        return decision.admitted

    def _is_finalized(self) -> bool:
        return self._systems.finalization_coordinator.is_latched_or_finalized

    def _cooldown_ready(self, runtime: SkillRuntime) -> bool:
        cooldowns = self._context.metadata.get("arena_skill_cooldowns") or {}
        if runtime.skill_slot is None:
            key = f"{runtime.owner_id}:None:{runtime.definition.skill_id}"
        else:
            key = (
                f"{runtime.owner_id}:{int(runtime.skill_slot)}:"
                f"{runtime.definition.skill_id}"
            )
        rounds = int(cooldowns.get(key, 0) or 0)
        if rounds <= 0:
            return True
        last_round = self._last_cast.get(
            (runtime.owner_id, runtime.definition.skill_id)
        )
        return (
            last_round is None
            or self._context.current_round > last_round + rounds
        )

    def _mark_cast(self, runtime: SkillRuntime) -> None:
        self._last_cast[(runtime.owner_id, runtime.definition.skill_id)] = (
            self._context.current_round
        )

    def _last_sequence(self) -> int:
        history = self._context.event_bus.history
        return history[-1].sequence if history else 0

    def _activation_chance(self, runtime: SkillRuntime) -> float:
        return validate_probability(
            effective_activation_chance(self._context, self._systems, runtime),
            "effective activation_chance",
        )

    def _fear_blocks_activation(self, actor, runtime) -> bool:
        """恐惧（v4.92）：初始发动率 < 1.0 的主动/突击在恐惧持有者身上
        掷生效骰；阻止 → 出战报提示。判据读**声明值**（不计加成）。"""

        from .fear import fear_block_note, fear_blocks

        if float(runtime.definition.activation_chance) >= 1.0:
            return False
        if not fear_blocks(self._context, self._systems, actor.unit_id):
            return False
        fear_block_note(
            self._context, actor.unit_id, runtime.definition.name
        )
        return True

    def _rolls_activation(
        self, runtime: SkillRuntime, forced_rate: float | None = None
    ) -> bool:
        """判定一次战法是否发动（``forced_rate`` 用于准备战法第一段）。"""

        rate = (
            self._activation_chance(runtime)
            if forced_rate is None
            else validate_probability(forced_rate, "effective activation_chance")
        )
        if rate >= 1.0:
            return True
        if rate <= 0.0:
            return False
        return self._context.random.chance(rate)

    @contextmanager
    def _resolver_skips_activation(self):
        """框架已经自行掷骰后，让引擎解析器跳过第二次发动率判定。

        引擎的 ``SkillResolver`` 会再次读取发动率提供器；若不临时固定为 1.0，
        带负向发动率状态时同一次施放会被判定两次。
        """

        resolver = self._systems.skill_resolver
        original = getattr(resolver, "_activation_chance_provider", None)
        resolver._activation_chance_provider = lambda context, runtime: 1.0
        try:
            yield
        finally:
            resolver._activation_chance_provider = original

    def _materialize_expirations(self, definition: SkillDefinition) -> SkillDefinition:
        """把配置中的"持续回合数"换算成引擎需要的绝对到期回合。

        JSON 里 ``expires_round`` 表示持续回合数；引擎的
        ``ApplyStateSkillEffectSpec.expires_round`` 是绝对回合。两者只差
        施放时所处的回合偏移，因此在每次施放时按当前回合换算。
        """

        offset = self._context.current_round
        if offset <= 0:
            return definition

        specs: list[object] = []
        changed = False
        for spec in definition.effect_specs:
            if isinstance(spec, ApplyStateSkillEffectSpec):
                updates: dict[str, object] = {}
                duration = spec.expires_round
                if duration is not None:
                    updates["expires_round"] = duration + offset
                if updates:
                    spec = replace(spec, **updates)
                    changed = True
            specs.append(spec)

        if not changed:
            return definition
        return replace(definition, effect_specs=tuple(specs))

    # ------------------------------------------------------------------ 释放
    def execute_pre_battle(self, runtime: SkillRuntime) -> None:
        """执行自定义 TROOP / FORMATION 的战前完整效果计划。

        阵法/兵种在其**发动时机**（引擎 PRE_BATTLE 的 FORMATION / TROOP 阶段）
        先派发 ``PRE_BATTLE_SKILL`` 触发器（效果写触发器里的阵法在此落地，
        早于指挥阶段），再执行静态效果计划。
        """

        actor = self._context.get_unit(runtime.owner_id)
        if actor is None:
            return
        trigger_system = getattr(self._systems, "skill_trigger_system", None)
        if trigger_system is not None:
            trigger_system.on_pre_battle_skill(self._context, runtime)
        plan = self._plan_of(runtime)
        if plan is None:
            raise RuntimeError(
                f"找不到战法 {runtime.definition.skill_id} 的执行计划"
            )
        if not _plan_has_effects(plan):
            # 纯触发器型阵法/兵种：效果已由触发器落地，不产生空战法记录。
            return
        self._execute_plan(
            actor,
            runtime,
            plan,
            forced_rate=1.0,
            status_override=STATUS_ACTIVATED,
        )

    def run_active_skills(self, actor: UnitRuntime) -> None:
        if not actor.is_alive or self._is_finalized():
            return
        for runtime in self._runtimes_of(actor.unit_id):
            if runtime.definition.skill_type is not SkillType.ACTIVE:
                continue
            if not self._admitted(runtime):
                # 被技穷等状态阻止时，正在准备的同一战法同时被打断。
                if runtime.skill_slot is not None:
                    self._preparing.discard((actor.unit_id, int(runtime.skill_slot)))
                self._record(actor, runtime, STATUS_DENIED)
                continue
            if not self._cooldown_ready(runtime):
                continue
            if runtime.definition.preparation_mode is PreparationMode.REQUIRED:
                self._run_prepared(actor, runtime)
            else:
                self._resolve_and_execute(actor, runtime)

    def run_assault_skills(self, actor: UnitRuntime, target_id: str) -> None:
        if not actor.is_alive or self._is_finalized():
            return
        for runtime in self._runtimes_of(actor.unit_id):
            if runtime.definition.skill_type is not SkillType.ASSAULT:
                continue
            if self._assault_policy(runtime) is None:
                # 没有执行计划的旧式运行时只支持单体突击（引擎定义层无法表达
                # 随机 / 指定 / 全体策略）；v4.69 起有计划的非单体不再跳过。
                continue
            if not self._admitted(runtime):
                self._record(actor, runtime, STATUS_DENIED)
                continue
            self._resolve_and_execute(
                actor, runtime,
                inherited_target_ids=self._assault_inherited(runtime, target_id),
            )

    def _assault_policy(self, runtime: SkillRuntime) -> str | None:
        """突击战法的顶层目标策略；``None`` 表示该运行时不支持发动。"""

        plan = self._plan_of(runtime)
        if plan is not None:
            return getattr(plan, "assault_target", ASSAULT_TARGET_INHERIT)
        if runtime.definition.target_mode is SkillTargetMode.SINGLE_RANDOM_ENEMY:
            return ASSAULT_TARGET_INHERIT
        return None

    def _assault_inherited(
        self, runtime: SkillRuntime, target_id: str
    ) -> tuple[str, ...] | None:
        """突击战法的目标绑定（v4.67，用户口径）。

        缺省（顶层未写 target）继承触发本次突击的普攻目标；战法描述明确
        随机选取 / 指定目标 / 对敌军全体（顶层写了 SINGLE_RANDOM_ENEMY /
        指定单体 / FIXED_ALL_ENEMIES）时不绑定，交给执行计划按声明选人。
        """

        if self._assault_policy(runtime) != ASSAULT_TARGET_INHERIT:
            return None
        return (target_id,)

    def _notify_skill_before_cast(
        self, actor: UnitRuntime, runtime: SkillRuntime
    ) -> bool:
        """触发「发动战法」时机（``*_SKILL_BEFORE``）并返回本次发动是否被取消。

        前 = 发动判定成功、目标选择之前，是唯一可取消发动的窗口（神机妙算）；
        需准备的战法在准备回合的发动时刻触发，第二回合结算时不再触发。
        v5.14：「发动时」（``*_SKILL_CAST``，战法目标发布）改在目标确定之后
        派发（见 ``_cast_publisher``），不再在这里连发。
        """

        trigger_system = getattr(self._systems, "skill_trigger_system", None)
        if trigger_system is None:
            return False
        cast_key = self._runtime_key(runtime) or (
            f"{actor.unit_id}:{runtime.definition.skill_id}"
        )
        cast = (actor.unit_id, cast_key)
        previous_cast = self._context.metadata.get(self.ACTIVE_CAST_KEY)
        previous_cancel = self._context.metadata.get(self.CANCEL_ACTIVE_CAST_KEY)
        self._context.metadata[self.ACTIVE_CAST_KEY] = cast
        self._context.metadata.pop(self.CANCEL_ACTIVE_CAST_KEY, None)
        try:
            trigger_system.on_skill_before_cast(self._context, actor, runtime)
            cancelled = (
                self._context.metadata.get(self.CANCEL_ACTIVE_CAST_KEY) == cast
            )
        finally:
            if previous_cast is None:
                self._context.metadata.pop(self.ACTIVE_CAST_KEY, None)
            else:
                self._context.metadata[self.ACTIVE_CAST_KEY] = previous_cast
            if previous_cancel is None:
                self._context.metadata.pop(
                    self.CANCEL_ACTIVE_CAST_KEY, None
                )
            else:
                self._context.metadata[
                    self.CANCEL_ACTIVE_CAST_KEY
                ] = previous_cancel
        return cancelled

    def _cast_publisher(self, actor: UnitRuntime, runtime: SkillRuntime, phase: str):
        """「战法目标发布」（v5.14）：返回只发布一次的回调，目标确定后、效果
        结算前派发 ``*_SKILL_CAST``（payload 带目标与段标记）。载体组解析
        成功后直接调用；无载体时由动作执行器在首次选出非空目标时回调。"""

        if runtime.definition.skill_type not in (SkillType.ACTIVE, SkillType.ASSAULT):
            return None
        trigger_system = getattr(self._systems, "skill_trigger_system", None)
        if trigger_system is None:
            return None
        state = {"fired": False}

        def publish(target_ids) -> None:
            if state["fired"]:
                return
            ids = tuple(
                getattr(unit, "unit_id", unit) for unit in (target_ids or ())
            )
            if not ids:
                return
            state["fired"] = True
            if actor.is_alive and not self._is_finalized():
                trigger_system.on_skill_cast(
                    self._context, actor, runtime,
                    target_ids=ids, phase=phase,
                )

        return publish

    @staticmethod
    def _assault_target_id(
        runtime: SkillRuntime, inherited_target_ids: tuple[str, ...] | None,
        resolved_target_ids: tuple[str, ...] = (),
    ) -> str | None:
        """本次突击的目标（“发动后”事件的 TRIGGER_TARGET）。

        v4.67：效果段实际结算的目标优先——战法声明随机 / 指定目标时
        突击目标不等于普攻目标；没有效果段目标时回落继承的普攻目标。
        """

        if runtime.definition.skill_type is not SkillType.ASSAULT:
            return None
        if resolved_target_ids:
            return resolved_target_ids[0]
        if inherited_target_ids:
            return inherited_target_ids[0]
        return None

    def _run_prepared(self, actor: UnitRuntime, runtime: SkillRuntime) -> None:
        """需准备战法的事件流程（v5.14 用户口径）。

        准备回合：恐惧 → 发动率 → 发动战法（``*_SKILL_BEFORE``，神机妙算取消
        窗口）→ 准备开始（``PREPARE_SKILL_START``）→ 跳过 / 减回合判定 →
        准备前效果（目标发布随其目标选择）→ 准备前效果完成
        （``PREPARE_EFFECTS_FINISHED``）→ 开始准备（``PREPARE_STARTED``）。
        下次行动：恐惧 → 准备完成（``PREPARE_FINISHED``）→ 正式效果（目标
        发布）→ 战法发动后（``*_SKILL_AFTER``，只在这里发一次）。
        跳过准备：准备前效果完成 → 开始准备 → 准备完成（紧挨）→ 正式效果
        → 发动后，同回合完成。
        """

        key = (actor.unit_id, int(runtime.skill_slot))
        trigger_system = getattr(self._systems, "skill_trigger_system", None)
        if key in self._preparing:
            self._preparing.discard(key)

            def _on_prepared_admitted() -> None:
                # 准备完成：恐惧判定通过后、正式效果的目标选择之前。
                if trigger_system is not None:
                    trigger_system.on_prepare_finished(
                        self._context, actor, runtime
                    )

            # 第二回合不再触发「发动战法」（取消窗口留在准备回合）；目标
            # 发布照发，「战法发动后」在正式效果结算完发一次。
            self._resolve_and_execute(
                actor,
                runtime,
                forced_rate=1.0,
                status_override=STATUS_PREPARED_ACTIVATED,
                notify_active_ready=False,
                notify_active_activated=True,
                on_admitted=_on_prepared_admitted,
            )
            return

        # 恐惧（v4.92）：初始发动率 < 1.0 的准备战法在恐惧持有者身上掷
        # 生效骰（准备第二段不再判定）；阻止时发动骰不掷。
        if (
            key not in self._preparing
            and self._fear_blocks_activation(actor, runtime)
        ):
            self._record(actor, runtime, STATUS_ACTIVATION_FAILED)
            return

        rate = self._activation_chance(runtime)
        if rate >= 1.0:
            activated = True
        elif rate <= 0.0:
            activated = False
        else:
            activated = self._context.random.chance(rate)

        if activated:
            # 发动战法（神机妙算取消窗口）：被取消的发动不再有后续时机。
            if self._notify_skill_before_cast(actor, runtime):
                self._record(actor, runtime, STATUS_ACTIVATION_FAILED)
                return
            if not actor.is_alive or self._is_finalized():
                return
            if trigger_system is not None:
                # 准备开始：发动成功且未被取消后、准备前效果之前触发。
                trigger_system.on_prepare_started(self._context, actor, runtime)
            if self._try_skip_preparation(
                actor, runtime
            ) or self._try_hasten_preparation(actor, runtime):
                # 锦囊妙计类 / 准备减回合：同回合完整结算，不进入等待。
                self._execute_prepare_phase(actor, runtime)
                self._publish_prepare_wait(
                    trigger_system, actor, runtime, finished=True
                )
                self._resolve_and_execute(
                    actor,
                    runtime,
                    forced_rate=1.0,
                    status_override=STATUS_PREPARED_ACTIVATED,
                    notify_active_ready=False,
                    notify_active_activated=True,
                )
            else:
                self._execute_prepare_phase(actor, runtime)
                self._publish_prepare_wait(
                    trigger_system, actor, runtime, finished=False
                )
                self._preparing.add(key)
            self._maybe_trigger_ming_ce(actor, runtime)
        else:
            self._record(actor, runtime, STATUS_ACTIVATION_FAILED)

    def _publish_prepare_wait(
        self, trigger_system, actor: UnitRuntime, runtime: SkillRuntime,
        *, finished: bool,
    ) -> None:
        """准备前效果之后的连发时机（v5.14）：准备前效果完成（有准备前效果
        时）→ 开始准备；``finished`` 为真时紧挨着发准备完成（跳过准备 /
        强制发动，不进入等待）。"""

        if trigger_system is None:
            return
        if self._plan_of(runtime, phase="prepare") is not None:
            trigger_system.on_prepare_effects_finished(
                self._context, actor, runtime
            )
        trigger_system.on_prepare_wait_started(self._context, actor, runtime)
        if finished:
            trigger_system.on_prepare_finished(self._context, actor, runtime)

    def _try_skip_preparation(self, actor: UnitRuntime, runtime: SkillRuntime) -> bool:
        """锦囊妙计类：持有带 ``skip_prepare_chance`` 的发动率状态时掷骰。

        只取第一个匹配实例（防止多实例叠乘概率畸变）；概率在施放那一刻掷，
        而非状态施加时预掷。判定结果写入战报（BATTLE_NOTE）。
        """

        from .activation_rules import (
            ARENA_ACTIVATION_UP_STATE_ID,
            ArenaActivationRateParams,
        )

        policy = getattr(self._systems, "state_effectiveness_policy", None)
        if policy is not None:
            items = policy.effective_instances(
                self._context, actor.unit_id, ARENA_ACTIVATION_UP_STATE_ID
            )
        else:
            items = self._context.states.find(
                owner_id=actor.unit_id, state_id=ARENA_ACTIVATION_UP_STATE_ID
            )
        for item in items:
            params = item.runtime_params
            if not isinstance(params, ArenaActivationRateParams):
                continue
            if params.skip_prepare_chance is None or not params.applies_to(runtime):
                continue
            chance = params.skip_prepare_chance
            if chance >= 1.0 or self._context.random.chance(chance):
                self._publish_battle_note(
                    actor,
                    f"锦囊妙计判定成功，{runtime.definition.name}跳过准备",
                )
                return True
            self._publish_battle_note(actor, "锦囊妙计判定失败")
            return False
        return False

    def _try_hasten_preparation(self, actor: UnitRuntime, runtime: SkillRuntime) -> bool:
        """奇兵间道口径：发动准备战法进入准备时判定，成功则准备减 1 回合。

        战法级字段 ``prepare_hasten``（chance + 可选 scaling，非状态），
        按持有者登记在 metadata；概率在施放那一刻掷。当前引擎准备模型为
        二元等待（本回合开始、下回合结算），减 1 回合等价跳过等待立即结算。
        """

        rules = (self._context.metadata or {}).get(
            "arena_prepare_hasten_rules", {}
        )
        rule = rules.get(actor.unit_id)
        if not rule:
            return False
        # v4.61：scaling 可为对象或数组（倍率相加），并支持 cap / floor。
        chance = unit_chance(
            self._context,
            actor,
            rule["chance"],
            rule.get("scaling"),
            floor=rule.get("floor"),
            cap=rule.get("cap"),
        )
        if chance >= 1.0 or self._context.random.chance(chance):
            self._publish_battle_note(
                actor,
                f"准备减回合判定成功，{runtime.definition.name}立即结算",
            )
            return True
        self._publish_battle_note(actor, "准备减回合判定失败")
        return False

    def _publish_battle_note(self, owner: UnitRuntime, message: str) -> None:
        """把判定文案作为战报行写入（跟随事件时序）。"""

        self._context.event_bus.publish(
            event_type=EventType.BATTLE_NOTE,
            phase=self._context.current_phase,
            round_no=self._context.current_round,
            actor_id=owner.unit_id,
            target_id=owner.unit_id,
            payload={"message": message},
        )

    def _maybe_trigger_ming_ce(self, actor: UnitRuntime, runtime: SkillRuntime) -> None:
        """准备战法开始准备时，检查【明策】并立即发动另一个主动战法。"""

        # 守卫口径不变：强制发动进行中（含 force_cast 触发的）不再触发明策。
        if self._force_cast_depth > 0 or not actor.is_alive:
            return
        probability = None
        for instance in sorted(
            self._context.states.find(
                owner_id=actor.unit_id, state_id=MING_CE_STATE_ID
            ),
            key=lambda item: item.instance_id,
        ):
            params = instance.runtime_params
            if isinstance(params, MingCeStateParams):
                probability = params.probability
                break
        if probability is None:
            return
        if probability <= 0.0 or not self._context.random.chance(probability):
            return

        candidates = self._available_active_runtimes(
            actor.unit_id, exclude=runtime
        )
        if not candidates:
            for unit in sorted(
                self._context.units.values(), key=lambda item: item.unit_id
            ):
                if (
                    unit.unit_id == actor.unit_id
                    or unit.team_id != actor.team_id
                    or not unit.is_alive
                ):
                    continue
                candidates.extend(
                    self._available_active_runtimes(
                        unit.unit_id, exclude=runtime
                    )
                )
        if not candidates:
            return
        chosen = self._context.random.choice(candidates)
        self.force_cast_skill(chosen)

    def _available_active_runtimes(
        self, owner_id: str, *, exclude: SkillRuntime,
        skill_types: tuple[SkillType, ...] = (SkillType.ACTIVE,),
    ) -> list[SkillRuntime]:
        # 【明策】只排除本次触发它的那个战法；已处于准备中的战法仍可被
        # 【明策】再次完整结算，其原有准备状态由 _preparing 独立保留。
        # v4.73：``skill_types`` 可放宽到含 ASSAULT（force_cast 动作口径）；
        # 明策沿用缺省的仅 ACTIVE。
        result: list[SkillRuntime] = []
        for runtime in self._runtimes_of(owner_id):
            if runtime is exclude:
                continue
            if runtime.definition.skill_type not in skill_types:
                continue
            if not self._admitted(runtime) or not self._cooldown_ready(runtime):
                continue
            result.append(runtime)
        return result

    def pick_force_cast_candidate(
        self, unit: UnitRuntime, *, skill_types: tuple[SkillType, ...]
    ) -> SkillRuntime | None:
        """【force_cast】（v4.73，胜勇逐寇口径）：在 ``unit`` 所在队伍的全体
        存活单位的可用战法里均匀随机抽一个。

        可用 = 类型在 ``skill_types`` 内 + 准入通过 + 冷却就绪（准备中的仍可
        被发动，与明策一致）。先按 (单位, 战法) 对均匀抽取——所以携带可用
        战法更多的单位被选中的概率更高。没有可用战法返回 None。
        """

        if unit is None:
            return None
        candidates: list[SkillRuntime] = []
        for member in sorted(
            self._context.units.values(), key=lambda item: item.unit_id
        ):
            if member.team_id != unit.team_id or not member.is_alive:
                continue
            candidates.extend(
                self._available_active_runtimes(
                    member.unit_id, exclude=None, skill_types=skill_types
                )
            )
        if not candidates:
            return None
        return self._context.random.choice(candidates)

    def force_cast_skill(self, runtime: SkillRuntime) -> None:
        """把一个主动 / 突击战法立即完整结算，但不进入准备 / 冷却。

        v4.73 从明策的 ``_force_activate_ming_ce`` 抽出的通用入口（明策改为
        调用它，行为不变；``force_cast`` 动作也走这里）：

        - ``forced_rate=1.0``：跳过发动率掷骰；
        - ``mark_cast=False``：不写冷却、不计施放次数；
        - 不派发 BEFORE（强制发动没有取消窗口），结算结束后手动派发一次
          AFTER（强制发动的战法造成的伤害 / 发动后事件照常派发——胜勇逐寇
          "各自独立触发"）。v5.14：「战法目标发布」（CAST）照常派发，准备
          前效果段与正式段各一次——有目标发布才有「战法发动后」。
        - 突击战法不绑定普攻目标（``inherited_target_ids=None``）：缺省目标
          的突击其引擎定义是 SINGLE_RANDOM_ENEMY 占位，resolver 随机选敌
          （用户 2026-12-01 口径）；显式随机 / 指定 / 全体按各自声明选目标。
        """

        actor = self._context.get_unit(runtime.owner_id)
        if actor is None or not actor.is_alive:
            return
        if not self._admitted(runtime) or not self._cooldown_ready(runtime):
            return

        self._force_cast_depth += 1
        try:
            before = self._last_sequence()
            target_ids: list[str] = []
            prepare_plan = None
            if runtime.definition.preparation_mode is PreparationMode.REQUIRED:
                prepare_plan = self._plan_of(runtime, phase="prepare")
                if prepare_plan is not None:
                    # notify_triggers 只放开「目标发布」；发动前由
                    # notify_active_ready=False 关闭，发动后由收尾统一派发一次。
                    outcome = self._execute_plan(
                        actor,
                        runtime,
                        prepare_plan,
                        phase="prepare",
                        forced_rate=1.0,
                        status_override=STATUS_ACTIVATED,
                        mark_cast=False,
                        record_result=False,
                        notify_triggers=True,
                        notify_active_ready=False,
                        notify_active_activated=False,
                    )
                    if outcome is not None:
                        target_ids.extend(outcome.target_ids)
                # v5.14：强制发动的准备类战法不发发动前与准备开始（现状），
                # 准备前效果完成 → 开始准备 → 准备完成连发后立即走正式效果。
                self._publish_prepare_wait(
                    getattr(self._systems, "skill_trigger_system", None),
                    actor,
                    runtime,
                    finished=True,
                )

            final_plan = self._plan_of(runtime)
            if final_plan is not None:
                outcome = self._execute_plan(
                    actor,
                    runtime,
                    final_plan,
                    forced_rate=1.0,
                    status_override=STATUS_ACTIVATED,
                    mark_cast=False,
                    record_result=False,
                    notify_triggers=True,
                    notify_active_ready=False,
                    notify_active_activated=False,
                )
                if outcome is not None:
                    target_ids.extend(outcome.target_ids)
            elif prepare_plan is None:
                return

            unique_targets = tuple(dict.fromkeys(target_ids))
            damage, recovery, states, damage_targets = self._collect_outcome(
                before, runtime.definition.skill_id
            )
            self._record(
                actor,
                runtime,
                STATUS_ACTIVATED,
                sequence=before,
                target_ids=unique_targets,
                damage_target_ids=damage_targets,
                damage_total=damage,
                recovery_total=recovery,
                applied_states=states,
            )
            trigger_system = getattr(self._systems, "skill_trigger_system", None)
            if trigger_system is not None:
                trigger_system.on_skill_cast_finished(
                    self._context, actor, runtime
                )
        finally:
            self._force_cast_depth -= 1

    def _force_activate_ming_ce(self, runtime: SkillRuntime) -> None:
        """兼容别名（明策）：见 ``force_cast_skill``。"""

        self.force_cast_skill(runtime)

    def _execute_prepare_phase(
        self, actor: UnitRuntime, runtime: SkillRuntime
    ) -> None:
        """结算准备战法的第一段（发动当回合立即生效）。"""

        plan = self._plan_of(runtime, phase="prepare")
        if plan is None:
            self._record(actor, runtime, STATUS_PREPARING)
            return

        self._resolve_and_execute(
            actor,
            runtime,
            forced_rate=1.0,
            status_override=STATUS_PREPARING,
            phase="prepare",
            notify_active_ready=False,
            notify_active_activated=False,
        )

    def _plan_of(self, runtime: SkillRuntime, *, phase: str = ""):
        key = self._runtime_key(runtime, phase=phase)
        if key is None:
            return None
        plans = self._context.metadata.get(EFFECT_PLANS_KEY) or {}
        return plans.get(key)

    def _execute_plan(
        self,
        actor: UnitRuntime,
        runtime: SkillRuntime,
        plan,
        *,
        phase: str = "",
        forced_rate: float | None = None,
        status_override: str | None = None,
        inherited_target_ids: tuple[str, ...] | None = None,
        mark_cast: bool = True,
        record_result: bool = True,
        notify_triggers: bool = True,
        notify_active_ready: bool = True,
        notify_active_activated: bool = True,
        on_admitted=None,
    ) -> PlanExecutionOutcome:
        """执行战法计划（v4.81 统一执行路径：效果一律由动作执行器结算）。

        发动率只掷一次：未指定 ``forced_rate`` 时按引擎同一套发动率提供器
        计算。载体组（0 治疗占位）只在需要时解析：为施放记录 / 突击绑定 /
        ``TRIGGER_TARGET`` 组提供目标，选目标的随机数消耗与原引擎路径
        一致。``mark_cast`` / ``record_result`` / ``notify_triggers`` 供
        【明策】这类立即发动但不应进入冷却、且需要合并战报的入口使用。
        ``on_admitted``（v5.14）：恐惧 / 发动率 / 取消窗口都通过后、目标
        选择之前回调（准备类战法第二回合在此发「准备完成」）。
        """

        before = self._last_sequence()

        # 恐惧（v4.92，2026-12-07 用户更正）：每次发动结算都掷生效骰——
        # 含准备战法第二段（PREPARED_ACTIVATED）与明策/胜勇逐寇强制发动
        # （STATUS_ACTIVATED + forced_rate=1.0）；仅准备第一段
        # （STATUS_PREPARING，属于初始尝试的一部分）不重复判定。
        if (
            status_override != STATUS_PREPARING
            and self._fear_blocks_activation(actor, runtime)
        ):
            if record_result:
                self._record(
                    actor,
                    runtime,
                    STATUS_ACTIVATION_FAILED,
                    sequence=before,
                )
            return PlanExecutionOutcome(resolved_any=False)

        if not self._rolls_activation(runtime, forced_rate):
            if record_result:
                self._record(
                    actor,
                    runtime,
                    STATUS_ACTIVATION_FAILED,
                    sequence=before,
                )
            return PlanExecutionOutcome(resolved_any=False)

        if (
            notify_active_ready
            and runtime.definition.skill_type
            in (SkillType.ACTIVE, SkillType.ASSAULT)
        ):
            if self._notify_skill_before_cast(actor, runtime):
                if record_result:
                    self._record(
                        actor,
                        runtime,
                        STATUS_ACTIVATION_FAILED,
                        sequence=before,
                    )
                return PlanExecutionOutcome(resolved_any=False)
            if not actor.is_alive or self._is_finalized():
                return PlanExecutionOutcome(resolved_any=False)

        if on_admitted is not None:
            on_admitted()
            if not actor.is_alive or self._is_finalized():
                return PlanExecutionOutcome(resolved_any=False)

        resolved_any = False
        # v5.14：「战法目标发布」回调——目标确定后、效果结算前派发 *_SKILL_CAST。
        publish_cast = (
            self._cast_publisher(actor, runtime, phase) if notify_triggers else None
        )
        def _mark_resolved() -> None:
            nonlocal resolved_any
            if resolved_any:
                return
            resolved_any = True
            # 施放次数计数（本地口径）：**发动成功才计入**——发动判定
            # 失败、或判定成功后被神机妙算等取消（ACTIVATION_FAILED）
            # 都不计数。递增点在首个效果组实际结算前，保证密计诛逆类
            # “自身触发器读施放计数”在结算期间看到当次序号；
            # prepare 段与明策强制发动（mark_cast=False）不计。
            if mark_cast and phase in ("", "UNIT_ACTION"):
                counts = self._context.metadata.setdefault(
                    "arena_cast_counts", {}
                )
                key = f"{runtime.owner_id}:{runtime.definition.skill_id}"
                counts[key] = counts.get(key, 0) + 1
                # v5.35（修身）：回合级主动施放账本——本回合发动成功且是
                # 主动（ACTIVE）战法才计（突击 / 准备段 / 强制发动不计）。
                # 触发器条件 active_casts_this_round_max 按当前回合读取。
                if runtime.definition.skill_type is SkillType.ACTIVE:
                    round_ledger = self._context.metadata.setdefault(
                        "arena_round_active_casts", {}
                    )
                    round_counts = round_ledger.setdefault(
                        self._context.current_round, {}
                    )
                    round_counts[runtime.owner_id] = (
                        round_counts.get(runtime.owner_id, 0) + 1
                    )

        selected: list[str] = []
        action_executor = getattr(self._systems, "action_executor", None)

        if plan.needs_carrier and not self._is_finalized():
            # 载体组：按顶层目标解析一次（框架扩展单体目标先选人，再交
            # 引擎 resolver；“候选全灭”按无目标跳过）。突击战法（v4.67）
            # 的目标绑定也在这里落地：缺省继承触发本次突击的普攻目标。
            group_inherited = inherited_target_ids
            binding = plan.carrier_target
            if (
                group_inherited is None
                and binding is not None
                and binding.arena_spec is not None
                and not binding.arena_spec.selects_all
            ):
                selected_units = select_targets(
                    self._context, actor, binding.arena_spec
                )
                if selected_units:
                    group_inherited = (selected_units[0].unit_id,)
            definition = SkillDefinition(
                skill_id=plan.skill_id,
                name=plan.name,
                activation_chance=1.0,
                target_mode=(
                    binding.engine_mode
                    if binding is not None
                    else SkillTargetMode.SINGLE_RANDOM_ENEMY
                ),
                effect_specs=(RecoverySkillEffectSpec(0),),
                skill_type=plan.skill_type,
                preparation_mode=PreparationMode.NONE,
                target_count=plan.carrier_target_count,
            )
            group_runtime = replace(runtime, definition=definition)
            with self._resolver_skips_activation():
                try:
                    result = self._systems.skill_resolver.resolve(
                        self._context,
                        group_runtime,
                        inherited_target_ids=group_inherited,
                    )
                except ValueError as exc:
                    # 候选全灭（如目标队被歼灭）时引擎按边界抛错：
                    # 与“该组没有合法目标”同口径，跳过载体继续。
                    if "insufficient candidates" not in str(exc):
                        raise
                else:
                    if result.status is SkillResolutionStatus.RESOLVED:
                        _mark_resolved()
                        selected.extend(result.target_ids)
                        # 战法目标发布：载体目标即本次发布的目标。
                        if publish_cast is not None:
                            publish_cast(result.target_ids)
                        # 占位 0 治疗照旧交引擎执行（与原路径一致）。
                        self._execute_effects(
                            result.effects, group_runtime, phase=phase
                        )

        # 简写翻译出的组：动作执行器结算，选中目标逐组收集（施放记录与
        # 用户动作的 TRIGGER_TARGET 都取它）。
        if plan.lowered_actions and action_executor is not None:
            if not self._is_finalized():
                carrier_unit = (
                    self._context.units.get(selected[0]) if selected else None
                )
                action_executor.execute(
                    plan.lowered_actions,
                    actor=actor,
                    source_skill_id=plan.skill_id,
                    source_skill_slot=runtime.skill_slot,
                    source_skill_type=runtime.definition.skill_type.value,
                    trigger_target=carrier_unit,
                    collect_targets=selected,
                    on_first_targets=(
                        None if plan.needs_carrier else _mark_resolved
                    ),
                    on_targets_selected=publish_cast,
                )

        unique_targets = tuple(dict.fromkeys(selected))
        if not resolved_any:
            if record_result:
                self._record(
                    actor,
                    runtime,
                    status_override or STATUS_NO_VALID_TARGET,
                    sequence=before,
                    target_ids=unique_targets,
                )
            return PlanExecutionOutcome(
                resolved_any=False, target_ids=unique_targets
            )

        if mark_cast:
            self._mark_cast(runtime)

        # 计划级驱散 / 净化（顶层与准备块共用）：作用于本次选中的全部目标。
        if not self._is_finalized():
            _apply_plan_purge(
                self._context,
                self._systems,
                plan,
                unique_targets,
                runtime.definition.skill_type.value,
            )

        # 用户声明的 actions 在简写组之后执行（与原 plan.actions 位置一致）。
        if plan.user_actions and action_executor is not None:
            if not self._is_finalized():
                inherited_target = None
                if inherited_target_ids:
                    inherited_target = self._context.units.get(
                        inherited_target_ids[0]
                    )
                elif unique_targets:
                    inherited_target = self._context.units.get(
                        unique_targets[0]
                    )
                # v5.41：把载体（本次战法）选中的目标组传给动作执行器——
                # conditional 的 iterate SKILL_TARGETS 沿用它遍历，保证
                # 「战法目标发布」= 实际遍历 / 施加目标（不二次随机）。
                carrier_units = [
                    unit
                    for unit in (
                        self._context.units.get(unit_id)
                        for unit_id in unique_targets
                    )
                    if unit is not None
                ]
                action_executor.execute(
                    plan.user_actions,
                    actor=actor,
                    source_skill_id=plan.skill_id,
                    source_skill_slot=runtime.skill_slot,
                    source_skill_type=runtime.definition.skill_type.value,
                    trigger_target=inherited_target,
                    on_targets_selected=publish_cast,
                    carrier_targets=carrier_units or None,
                )

        damage, recovery, states, damage_targets = self._collect_outcome(
            before, plan.skill_id
        )
        if record_result:
            self._record(
                actor,
                runtime,
                status_override or STATUS_ACTIVATED,
                sequence=before,
                target_ids=unique_targets,
                damage_target_ids=damage_targets,
                damage_total=damage,
                recovery_total=recovery,
                applied_states=states,
            )
        if notify_triggers and notify_active_activated:
            trigger_system = getattr(self._systems, "skill_trigger_system", None)
            if trigger_system is not None:
                # “成功发动战法后”；突击战法的 TRIGGER_TARGET = 本次突击目标
                #（v4.67：效果段实际目标优先，回落继承的普攻目标）。
                trigger_system.on_skill_cast_finished(
                    self._context,
                    actor,
                    runtime,
                    target_id=self._assault_target_id(
                        runtime, inherited_target_ids, unique_targets
                    ),
                )
        return PlanExecutionOutcome(
            resolved_any=True,
            target_ids=unique_targets,
            damage_target_ids=damage_targets,
        )

    def _resolve_and_execute(
        self,
        actor: UnitRuntime,
        runtime: SkillRuntime,
        *,
        inherited_target_ids: tuple[str, ...] | None = None,
        forced_rate: float | None = None,
        status_override: str | None = None,
        phase: str = "",
        notify_active_ready: bool = True,
        notify_active_activated: bool = True,
        on_admitted=None,
    ) -> None:
        # v5.08（天下无双）：redirect_skill_targets 的目标锁在本轮结算收尾
        # 清除（含被取消/发动手等的提前返回）；准备第一段（STATUS_PREPARING）
        # 保留——锁在准备开始时置位，第二段真正结算时生效并由本次调用清除。
        keep_target_lock = status_override == STATUS_PREPARING
        try:
            self._resolve_and_execute_inner(
                actor,
                runtime,
                inherited_target_ids=inherited_target_ids,
                forced_rate=forced_rate,
                status_override=status_override,
                phase=phase,
                notify_active_ready=notify_active_ready,
                notify_active_activated=notify_active_activated,
                on_admitted=on_admitted,
            )
        finally:
            if not keep_target_lock:
                lock = self._context.metadata.get("arena_skill_target_lock")
                if lock and actor.unit_id in lock:
                    lock.remove(actor.unit_id)
                    if not lock:
                        self._context.metadata.pop(
                            "arena_skill_target_lock", None
                        )

    def _resolve_and_execute_inner(
        self,
        actor: UnitRuntime,
        runtime: SkillRuntime,
        *,
        inherited_target_ids: tuple[str, ...] | None = None,
        forced_rate: float | None = None,
        status_override: str | None = None,
        phase: str = "",
        notify_active_ready: bool = True,
        notify_active_activated: bool = True,
        on_admitted=None,
    ) -> None:
        plan = self._plan_of(runtime, phase=phase)
        if plan is not None:
            self._execute_plan(
                actor,
                runtime,
                plan,
                phase=phase,
                forced_rate=forced_rate,
                status_override=status_override,
                inherited_target_ids=inherited_target_ids,
                notify_active_ready=notify_active_ready,
                notify_active_activated=notify_active_activated,
                on_admitted=on_admitted,
            )
            return

        # 兜底：没有计划元数据的运行时（例如测试直接构造）沿用单定义路径。
        definition = self._materialize_expirations(runtime.definition)
        before = self._last_sequence()

        # 恐惧（v4.92，2026-12-07 用户更正）：每次发动结算都掷生效骰
        # （仅准备第一段 STATUS_PREPARING 不重复判定，同计划路径）。
        if (
            status_override != STATUS_PREPARING
            and self._fear_blocks_activation(actor, runtime)
        ):
            self._record(
                actor,
                runtime,
                STATUS_ACTIVATION_FAILED,
                sequence=before,
            )
            return

        if not self._rolls_activation(runtime, forced_rate):
            self._record(
                actor,
                runtime,
                STATUS_ACTIVATION_FAILED,
                sequence=before,
            )
            return

        if (
            notify_active_ready
            and runtime.definition.skill_type
            in (SkillType.ACTIVE, SkillType.ASSAULT)
        ):
            if self._notify_skill_before_cast(actor, runtime):
                self._record(
                    actor,
                    runtime,
                    STATUS_ACTIVATION_FAILED,
                    sequence=before,
                )
                return
            if not actor.is_alive or self._is_finalized():
                return

        if on_admitted is not None:
            on_admitted()
            if not actor.is_alive or self._is_finalized():
                return

        # 已由框架掷骰：解析阶段固定为 1.0，避免引擎再次判定。
        effective_runtime = replace(
            runtime, definition=replace(definition, activation_chance=1.0)
        )
        with self._resolver_skips_activation():
            result = self._systems.skill_resolver.resolve(
                self._context,
                effective_runtime,
                inherited_target_ids=inherited_target_ids,
            )
        if result.status is SkillResolutionStatus.RESOLVED:
            # v5.14：战法目标发布——目标确定后、效果结算前（兜底路径）。
            publish_cast = self._cast_publisher(actor, runtime, phase)
            if publish_cast is not None:
                publish_cast(result.target_ids)
            self._execute_effects(
                result.effects,
                effective_runtime,
                result.target_ids,
                phase=phase,
            )

        status = status_override or (
            STATUS_ACTIVATED
            if result.status is SkillResolutionStatus.RESOLVED
            else result.status.value
        )
        if result.status is not SkillResolutionStatus.RESOLVED:
            self._record(
                actor,
                runtime,
                status,
                sequence=before,
                target_ids=result.target_ids,
            )
            return

        damage, recovery, states, damage_targets = self._collect_outcome(
            before, definition.skill_id
        )
        self._record(
            actor,
            runtime,
            status,
            sequence=before,
            target_ids=result.target_ids,
            damage_target_ids=damage_targets,
            damage_total=damage,
            recovery_total=recovery,
            applied_states=states,
        )
        trigger_system = getattr(self._systems, "skill_trigger_system", None)
        if trigger_system is not None and notify_active_activated:
            trigger_system.on_skill_cast_finished(
                self._context,
                actor,
                runtime,
                target_id=self._assault_target_id(runtime, inherited_target_ids),
            )

    def _materialize_dot_window(self, effect):
        """按引擎的行动顺序规则计算持续伤害的可用回合窗口。

        定义里的窗口只承载"持续回合数"；实际起始回合取决于目标本轮是否
        已经行动，因此交给引擎的 ``calculate_lifecycle_window`` 统一计算。
        """

        params = effect.runtime_params
        if not isinstance(params, ContinuousDamageStateParams):
            return effect
        window = params.lifecycle_window
        if window is None:
            return effect
        duration = window.last_eligible_round - window.first_eligible_round + 1
        if duration < 1:
            return effect
        new_window = self._systems.state_lifecycle_system.calculate_lifecycle_window(
            self._context,
            owner_id=effect.owner_id,
            duration_rounds=duration,
        )
        return replace(
            effect, runtime_params=replace(params, lifecycle_window=new_window)
        )

    def _runtime_key(self, runtime: SkillRuntime, *, phase: str = "") -> str | None:
        if runtime.skill_slot is None:
            return None
        key = (
            f"{runtime.owner_id}:{int(runtime.skill_slot)}:"
            f"{runtime.definition.skill_id}"
        )
        if phase == "prepare":
            return f"{key}{PREPARE_KEY_SUFFIX}"
        return key

    def _execute_effects(
        self,
        effects,
        runtime: SkillRuntime,
        target_ids=(),
        *,
        phase: str = "",
    ) -> None:
        """执行解析出的 Effect 列表（v4.81 收缩后只服务载体占位与兜底直通）。

        概率 / 最终增减伤 / 生效概率覆盖随原生结算路径移除；状态施加的
        幅度与概率缩放由动作执行器在动作层结算。
        """

        from sgs_v2.battle_core.effects import ApplyStateEffect

        for effect in effects:
            # 同一次战法可能命中多个目标；一旦本次战斗已进入终局排空阶段，
            # 后续效果不再允许产生新的伤害实例，直接停止。
            if self._is_finalized():
                break
            if isinstance(effect, ApplyStateEffect):
                effect = self._materialize_dot_window(effect)
            try:
                self._systems.effect_executor.execute(self._context, effect)
            except ValueError as exc:
                if (
                    isinstance(effect, ApplyStateEffect)
                    and "already exists on unit" in str(exc)
                ):
                    self._refresh_state(effect)
                    continue
                raise

    def _refresh_state(self, effect, *, effect_chance: float | None = None) -> None:
        """把重复施加的状态按引擎的 refresh 语义延长持续时间。"""

        existing = self._context.states.find(
            owner_id=effect.owner_id, state_id=effect.state_id
        )
        if not existing:
            raise RuntimeError(
                f"无法刷新状态 {effect.state_id}：目标 {effect.owner_id} 上不存在该状态"
            )
        duration = None
        if effect.expires_round is not None:
            duration = max(1, effect.expires_round - self._context.current_round)
        slot = (
            effect.source_ref.source_skill_slot
            if effect.source_ref is not None
            else None
        )
        self._systems.state_lifecycle_system.refresh(
            self._context,
            instance_id=existing[-1].instance_id,
            source_id=effect.source_id,
            source_skill_id=effect.source_skill_id,
            source_skill_slot=slot,
            duration_rounds=duration,
            runtime_params=effect.runtime_params,
            priority=effect.priority,
            loss_conditions=effect.loss_conditions,
        )
        if effect_chance is not None:
            # 重复施加也视为一次新的施加：更新该实例冻结的触发概率。
            register_instance_effect_chance(
                self._context, existing[-1].instance_id, effect_chance
            )

    def _collect_outcome(
        self, after_sequence: int, skill_id: str
    ) -> tuple[int, int, tuple[str, ...], tuple[str, ...]]:
        damage = 0
        recovery = 0
        states: list[str] = []
        damage_targets: list[str] = []
        for event in self._context.event_bus.history:
            if event.sequence <= after_sequence:
                continue
            payload = event.payload
            if payload.get("source_skill_id") != skill_id:
                continue
            if event.event_type is EventType.DAMAGE_DEALT:
                damage += int(payload.get("damage", 0) or 0)
                # 保留每次命中的目标（可重复）：战报按命中顺序逐个展示。
                if event.target_id:
                    damage_targets.append(event.target_id)
            elif event.event_type is EventType.TROOPS_RECOVERED:
                recovery += int(payload.get("actual_recovery", 0) or 0)
            elif event.event_type is EventType.STATE_APPLIED:
                state_id = payload.get("state_id")
                if isinstance(state_id, str):
                    states.append(state_id)
        return damage, recovery, tuple(states), tuple(damage_targets)

    def _record(
        self,
        actor: UnitRuntime,
        runtime: SkillRuntime,
        status: str,
        *,
        sequence: int | None = None,
        target_ids: tuple[str, ...] = (),
        damage_target_ids: tuple[str, ...] = (),
        damage_total: int = 0,
        recovery_total: int = 0,
        applied_states: tuple[str, ...] = (),
    ) -> None:
        definition = runtime.definition
        self.records.append(
            SkillCastRecord(
                sequence=self._last_sequence() if sequence is None else sequence,
                round_no=self._context.current_round,
                actor_id=actor.unit_id,
                actor_name=actor.name,
                skill_id=definition.skill_id,
                skill_name=definition.name,
                skill_type=definition.skill_type.value,
                status=status,
                target_ids=target_ids,
                damage_target_ids=damage_target_ids,
                damage_total=damage_total,
                recovery_total=recovery_total,
                applied_states=applied_states,
            )
        )


def _apply_plan_purge(
    context, systems, plan, target_ids, skill_type_value: str
) -> None:
    """计划级驱散 / 净化（顶层与准备块共用）：作用于本次选中的全部目标。"""

    if not target_ids:
        return
    if plan.dispel is not None:
        dispel_spec = plan.dispel
        if (
            dispel_spec.max_max is not None
            and dispel_spec.max_max > (dispel_spec.max_min or 1)
        ):
            # 区间写法（追亡夺气“移除 2-4 个增益状态”）：随机取数量。
            dispel_spec = replace(
                dispel_spec,
                max=context.random.randint(
                    dispel_spec.max_min or 1, dispel_spec.max_max
                ),
            )
        apply_dispel_effects(
            context,
            systems,
            target_ids,
            dispel=dispel_spec,
            dispeller_skill_type=skill_type_value,
        )
    if plan.cleanse is not None:
        cleanse_spec = plan.cleanse
        if (
            cleanse_spec.max_max is not None
            and cleanse_spec.max_max > (cleanse_spec.max_min or 1)
        ):
            # v4.97：区间写法（随机取数量），与 dispel 同构。
            cleanse_spec = replace(
                cleanse_spec,
                max=context.random.randint(
                    cleanse_spec.max_min or 1, cleanse_spec.max_max
                ),
            )
        apply_cleanse_effects(
            context,
            systems,
            target_ids,
            cleanse=cleanse_spec,
            dispeller_skill_type=skill_type_value,
        )


def apply_dispel_effects(
    context,
    systems,
    target_ids,
    *,
    dispel=None,
    dispeller_skill_type: str | None = None,
) -> list[str]:
    """驱散：只移除**增益**（buff）。

    判定（由 ``state_mutation`` 统一执行）：
    1. 状态必须被分类为增益；
    2. 状态自身 ``removable`` 允许（显式 false 一票否决；省略时按来源类型推导）；
    3. 施放者战法类型等级 ≥ 状态来源战法类型等级。
    """

    if dispel is None:
        return []
    return mutate_matching(
        context,
        systems,
        target_ids,
        request=MutationRequest(
            MutationKind.DISPEL,
            requester_skill_type=dispeller_skill_type,
        ),
        side="buff",
        max_count=dispel.max,
    )


def apply_cleanse_effects(
    context,
    systems,
    target_ids,
    *,
    cleanse=None,
    dispeller_skill_type: str | None = None,
) -> list[str]:
    """净化：只移除**减益**（debuff），判定规则与驱散一致。"""

    if cleanse is None:
        return []
    return mutate_matching(
        context,
        systems,
        target_ids,
        request=MutationRequest(
            MutationKind.CLEANSE,
            requester_skill_type=dispeller_skill_type,
        ),
        side="debuff",
        max_count=cleanse.max,
    )




class ArenaNormalAttackSystem:
    """NormalAttackSystem 代理：先放主动战法，普攻命中后再放突击战法。"""

    def __init__(self, delegate, scheduler: ActiveSkillScheduler) -> None:
        self._delegate = delegate
        self._scheduler = scheduler

    def execute(self, context, actor, action_scope=None):
        if not actor.is_alive:
            return None

        self._scheduler.run_active_skills(actor)

        if self._scheduler._is_finalized():
            return None

        result = self._delegate.execute(context, actor, action_scope=action_scope)

        target_id = (
            getattr(result, "actual_target_id", None) if result is not None else None
        )
        if target_id is not None and actor.is_alive and self._normal_attack_hit(result):
            self._scheduler.run_assault_skills(actor, target_id)
        self._notify_normal_attack_result(context, actor, result)

        return result

    def execute_extra(self, context, actor, target_id=None):
        """执行一次不重复调度主动战法的额外普通攻击。"""

        if not actor.is_alive or self._scheduler._is_finalized():
            return None

        normal_attack_id = context.id_allocator.allocate_normal_attack_id()
        resolution = None
        if target_id is not None:
            # 援护重定向（本地口径）：额外普攻的目标若持有援护，同样转移。
            # v5.14：目标固定的额外普攻不受锁定 / 嘲讽影响（不发
            # NORMAL_ATTACK_START、不走目标选择规则），援护与目标发布照旧。
            post_redirect = target_id
            redirect_source = None
            redirect_reason = RedirectReason.NONE
            systems = self._scheduler._systems
            state_runtime = getattr(systems, "stage9_state_runtime", None)
            if state_runtime is not None:
                protector_id = state_runtime.get_guard_protector(
                    context, target_id, attacker_id=actor.unit_id
                )
                if protector_id and protector_id != target_id:
                    post_redirect = protector_id
                    redirect_source = protector_id
                    redirect_reason = RedirectReason.GUARD
            resolution = TargetResolutionResult(
                resolution_id=context.id_allocator.allocate_target_resolution_id(),
                normal_attack_id=normal_attack_id,
                intended_attack_target=target_id,
                post_redirect_actual_target=post_redirect,
                redirect_source=redirect_source,
                redirect_reason=redirect_reason,
            )
            trigger_system = getattr(
                systems, "skill_trigger_system", None
            )
            if trigger_system is not None:
                replacement = trigger_system.on_normal_attack_before(
                    context, actor, post_redirect, resolution
                )
                if replacement is not None:
                    resolution = replacement
        result = self._delegate._execute_single_hit(
            context=context,
            actor=actor,
            action_scope=None,
            normal_attack_id=normal_attack_id,
            target_resolution=resolution,
            combo_checkpoint_allowed=False,
        )
        actual_target_id = (
            getattr(result, "actual_target_id", None)
            if result is not None
            else None
        )
        if (
            actual_target_id is not None
            and actor.is_alive
            and self._normal_attack_hit(result)
        ):
            self._scheduler.run_assault_skills(actor, actual_target_id)
        self._notify_normal_attack_result(context, actor, result)
        return result

    @staticmethod
    def _normal_attack_hit(result) -> bool:
        """突击战法只在普通攻击真正命中后触发；规避/免伤不算命中。

        抵御（barrier）按命中拓扑属于已命中的 0 伤害，突击照常触发。
        护卫转移（v5.12）：原目标未受到伤害 = 普攻事件在转移时结束，
        突击与普攻命中后一并不触发（伤害层事件照常，护卫者与攻击者
        只完成伤害事件）——区别于援护（目标解析层改目标，突击照发
        打援护者）。
        """

        if result is None:
            return False
        damage = getattr(result, "damage", None)
        if damage is None:
            return False
        if getattr(damage, "redirected_to", None) is not None:
            return False
        if bool(getattr(damage, "prevented", False)):
            return (
                getattr(damage, "prevented_by_state_id", None) == "barrier"
            )
        return True

    def _notify_normal_attack_result(self, context, actor, result) -> None:
        """Notify both the main normal hit and a nested combo second hit."""

        if result is None:
            return
        # “普攻命中后”只对命中的普攻派发：被规避 / 免伤的普攻不算命中。
        if self._normal_attack_hit(result):
            self._notify_normal_attack(
                context,
                actor,
                getattr(result, "actual_target_id", None),
            )
        combo_result = getattr(result, "combo_attack_result", None)
        if combo_result is not None:
            self._notify_normal_attack_result(context, actor, combo_result)

    def _notify_normal_attack(self, context, actor, target_id):
        if target_id is None:
            return
        trigger_system = getattr(self._scheduler._systems, "skill_trigger_system", None)
        if trigger_system is not None:
            trigger_system.on_normal_attack_after(context, actor, target_id)

    def __getattr__(self, name: str):
        return getattr(self._delegate, name)


class TriggerAwareTargetResolutionSystem:
    """普攻目标流程包装器（v5.14 用户口径）。

    发动普攻（``NORMAL_ATTACK_START``，目标选择前——锁定类效果的作用点）
    → 引擎解析（混乱 > 嘲讽 > 随机敌军 → 援护）→ 目标选择规则
    （锁定 → 嘲讽覆盖锁定 → 对锁定目标重做援护）→ 普攻目标发布
    （``NORMAL_ATTACK_BEFORE``）。该包装器位于 ``NormalAttackSystem`` 与
    现有 ``ReactingTargetResolutionSystem`` 之间，全部发生在规避 / 护卫 /
    抵御之前。
    """

    def __init__(self, delegate, trigger_system) -> None:
        self._delegate = delegate
        self._trigger_system = trigger_system

    def resolve(
        self,
        context,
        attacker,
        *,
        normal_attack_id,
        resolution_id=None,
    ):
        actor = (
            attacker
            if hasattr(attacker, "unit_id")
            else context.get_unit(attacker)
        )
        # 发动普攻（目标选择前）：锁定触发器在此掷骰并写入替换目标。
        if actor is not None:
            self._trigger_system.on_normal_attack_start(context, actor)
        result = self._delegate.resolve(
            context,
            attacker,
            normal_attack_id=normal_attack_id,
            resolution_id=resolution_id,
        )
        if result is None:
            # 没有合法目标：清掉未消费的锁定，避免泄漏到下一次普攻。
            context.metadata.pop("arena_pending_attack_redirect", None)
            return None
        if actor is None:
            context.metadata.pop("arena_pending_attack_redirect", None)
            return result
        final = self._trigger_system.apply_normal_attack_target_rules(
            context, actor, result
        )
        if final is None:
            final = result
        target_id = getattr(final, "post_redirect_actual_target", None)
        if target_id is not None:
            # 普攻目标发布（含援护驱散判定）。
            self._trigger_system.on_normal_attack_before(
                context, actor, target_id, final
            )
        return final

    def __getattr__(self, name: str):
        return getattr(self._delegate, name)

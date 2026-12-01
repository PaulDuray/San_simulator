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
from .config import STATE_EFFECT_CHANCE_FIELDS
from .removability import state_side
from .state_mutation import MutationKind, MutationRequest, mutate_matching
from .special_states import MING_CE_STATE_ID, MingCeStateParams
from .scaling import (
    scale_effect_chances,
    scale_effect_specs,
    scale_state_chances,
)
from .chance import unit_chance
from .state_chance import ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY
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
PREPARE_DEFINITIONS_KEY = "arena_prepare_definitions"
_SKILL_PLAN_KEY = "arena_skill_plans"
EFFECT_PLANS_KEY = "arena_effect_plans"


def _plan_has_effects(plan) -> bool:
    """执行计划是否含实际效果。

    纯触发器型兵种/阵法（效果全写在触发器里）的计划只有一个占位的
    ``RecoverEffect(amount=0)``，不应据此产生战法记录；而 ``actions`` /
    驱散 / 净化 / 状态转换 型计划必须照常执行。
    """

    if getattr(plan, "actions", ()):
        return True
    if getattr(plan, "dispel", None) is not None:
        return True
    if getattr(plan, "cleanse", None) is not None:
        return True
    if getattr(plan, "transition_states", ()):
        return True
    for group in getattr(plan, "groups", ()):
        for spec in getattr(group, "effect_specs", ()):
            amount = getattr(spec, "amount", None)
            if isinstance(spec, RecoverySkillEffectSpec) and not amount:
                continue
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
        """触发“战法发动前”事件并返回本次发动是否被取消；未被取消时接着派发“发动时”。

        前 = 发动判定成功、效果结算前，是唯一可取消发动的窗口；
        时 = 确认执行、效果紧随其后，只观察不可取消。主动与突击共用。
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
        if not cancelled and actor.is_alive and not self._is_finalized():
            trigger_system.on_skill_cast(self._context, actor, runtime)
        return cancelled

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
        key = (actor.unit_id, int(runtime.skill_slot))
        if key in self._preparing:
            self._preparing.discard(key)
            # 准备战法在开始准备时已经触发过主动战法时机；
            # 真正结算第二段时不再重复触发。
            self._resolve_and_execute(
                actor,
                runtime,
                forced_rate=1.0,
                status_override=STATUS_PREPARED_ACTIVATED,
                notify_active_ready=False,
                notify_active_activated=False,
            )
            return

        rate = self._activation_chance(runtime)
        if rate >= 1.0:
            activated = True
        elif rate <= 0.0:
            activated = False
        else:
            activated = self._context.random.chance(rate)

        if activated:
            trigger_system = getattr(self._systems, "skill_trigger_system", None)
            if trigger_system is not None:
                # 准备战法开始准备本身即视为发动主动战法。
                # 准备事件先触发，随后主动战法即将发动事件可被敌方取消。
                trigger_system.on_prepare_started(self._context, actor, runtime)
            if self._notify_skill_before_cast(actor, runtime):
                self._record(actor, runtime, STATUS_ACTIVATION_FAILED)
                return
            if trigger_system is not None:
                trigger_system.on_skill_cast_finished(
                    self._context, actor, runtime
                )
            if actor.is_alive and not self._is_finalized():
                if self._try_skip_preparation(
                    actor, runtime
                ) or self._try_hasten_preparation(actor, runtime):
                    # 锦囊妙计类跳过准备：立即完整结算（prepare 段+正式段），
                    # 不进入等待，事件时序与正常准备一致。
                    self._execute_prepare_phase(actor, runtime)
                    self._resolve_and_execute(
                        actor,
                        runtime,
                        forced_rate=1.0,
                        status_override=STATUS_PREPARED_ACTIVATED,
                        notify_active_ready=False,
                        notify_active_activated=False,
                    )
                else:
                    self._execute_prepare_phase(actor, runtime)
                    self._preparing.add(key)
                self._maybe_trigger_ming_ce(actor, runtime)
        else:
            self._record(actor, runtime, STATUS_ACTIVATION_FAILED)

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
        - 不派发 BEFORE / CAST；结算结束后手动派发一次 AFTER（强制发动的
          战法造成的伤害 / 发动后事件照常派发——胜勇逐寇"各自独立触发"）。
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
                    outcome = self._execute_plan(
                        actor,
                        runtime,
                        prepare_plan,
                        phase="prepare",
                        forced_rate=1.0,
                        status_override=STATUS_ACTIVATED,
                        mark_cast=False,
                        record_result=False,
                        notify_triggers=False,
                        notify_active_ready=False,
                        notify_active_activated=False,
                    )
                    if outcome is not None:
                        target_ids.extend(outcome.target_ids)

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
                    notify_triggers=False,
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
    ) -> PlanExecutionOutcome:
        """按效果组逐个解析并执行（每组可独立选目标）。

        发动率只掷一次：未指定 ``forced_rate`` 时按引擎同一套发动率提供器计算。
        ``mark_cast`` / ``record_result`` / ``notify_triggers`` 供【明策】这类
        立即发动但不应进入冷却、且需要合并战报的入口使用。
        """

        before = self._last_sequence()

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

        resolved_any = False
        target_ids: list[str] = []
        # 突击战法（v4.67）的目标先按顶层声明解析：缺省继承普攻目标
        # （_assault_inherited 绑定）；显式随机 / 指定目标时不绑定，由下方
        # 效果组（纯动作型为 0 治疗载体组）按声明选人——选出的目标就是
        # 本次突击目标，效果段与不写 target 的动作都打它。
        for group in plan.groups:
            group_inherited = inherited_target_ids
            if group.target_spec is not None and not group.target_spec.selects_all:
                if group_inherited is None:
                    selected = select_targets(
                        self._context, actor, group.target_spec
                    )
                    if not selected:
                        # 该组没有合法目标；继续结算其它组。
                        continue
                    group_inherited = (selected[0].unit_id,)

            scaled_specs = scale_effect_specs(
                group.effect_specs,
                group,
                context=self._context,
                unit=actor,
            )
            definition = SkillDefinition(
                skill_id=plan.skill_id,
                name=plan.name,
                activation_chance=1.0,
                target_mode=group.target_mode,
                effect_specs=scaled_specs,
                skill_type=plan.skill_type,
                preparation_mode=PreparationMode.NONE,
                target_count=group.target_count,
            )
            definition = self._materialize_expirations(definition)
            group_runtime = replace(runtime, definition=definition)
            chances = scale_state_chances(
                group, context=self._context, unit=actor
            )
            effect_chances = scale_effect_chances(
                group, context=self._context, unit=actor
            )
            with self._resolver_skips_activation():
                try:
                    result = self._systems.skill_resolver.resolve(
                        self._context,
                        group_runtime,
                        inherited_target_ids=group_inherited,
                    )
                except ValueError as exc:
                    # 候选全灭（如目标队被歼灭）时引擎按边界抛错；
                    # 与“该组没有合法目标”同口径：跳过该组，继续结算。
                    if "insufficient candidates" in str(exc):
                        continue
                    raise
            if result.status is not SkillResolutionStatus.RESOLVED:
                # 单组无目标不应让整次战法失败：继续结算其他组。
                continue
            if not resolved_any:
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
                resolved_any = True
            target_ids.extend(result.target_ids)
            self._execute_effects(
                result.effects,
                group_runtime,
                result.target_ids,
                phase=phase,
                chances=chances,
                final_rates=group.final_rates,
                effect_chances=effect_chances,
                apply_plan=False,
            )

        unique_targets = tuple(dict.fromkeys(target_ids))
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

        # prepare 段的块级 dispel/cleanse/transition 存在 _SKILL_PLAN_KEY
        #（builder 注册）；此前无人消费——合并进本段执行（追亡夺气等）。
        extra = {}
        if phase == "prepare":
            extra = (
                self._context.metadata.get(_SKILL_PLAN_KEY) or {}
            ).get(self._runtime_key(runtime, phase="prepare")) or {}
        dispel_source = plan.dispel or extra.get("dispel")
        cleanse_source = plan.cleanse or extra.get("cleanse")
        transition_source = plan.transition_states or extra.get(
            "transition_states"
        )
        if (
            dispel_source is not None
            or cleanse_source is not None
            or transition_source
        ) and not self._is_finalized():
            if dispel_source is not None:
                dispel_spec = dispel_source
                if (
                    dispel_spec.max_max is not None
                    and dispel_spec.max_max > (dispel_spec.max_min or 1)
                ):
                    # 区间写法（追亡夺气“移除 2-4 个增益状态”）：随机取数量。
                    dispel_spec = replace(
                        dispel_spec,
                        max=self._context.random.randint(
                            dispel_spec.max_min or 1, dispel_spec.max_max
                        ),
                    )
                apply_dispel_effects(
                    self._context,
                    self._systems,
                    unique_targets,
                    dispel=dispel_spec,
                    dispeller_skill_type=runtime.definition.skill_type.value,
                )
            if cleanse_source is not None:
                apply_cleanse_effects(
                    self._context,
                    self._systems,
                    unique_targets,
                    cleanse=cleanse_source,
                    dispeller_skill_type=runtime.definition.skill_type.value,
                )
            if transition_source:
                apply_state_transitions(
                    self._context,
                    self._systems,
                    unique_targets,
                    state_ids=transition_source,
                    source_skill_id=plan.skill_id,
                    source_unit_id=actor.unit_id,
                )

        actions = getattr(plan, "actions", ())
        action_executor = getattr(self._systems, "action_executor", None)
        if actions and action_executor is not None and not self._is_finalized():
            inherited_target = None
            if inherited_target_ids:
                inherited_target = self._context.units.get(inherited_target_ids[0])
            elif unique_targets:
                inherited_target = self._context.units.get(unique_targets[0])
            action_executor.execute(
                actions,
                actor=actor,
                source_skill_id=plan.skill_id,
                source_skill_slot=runtime.skill_slot,
                source_skill_type=runtime.definition.skill_type.value,
                trigger_target=inherited_target,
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
                # （v4.67：效果段实际目标优先，回落继承的普攻目标）。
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
            )
            return

        # 兜底：没有计划元数据的运行时（例如测试直接构造）沿用单定义路径。
        definition = self._materialize_expirations(runtime.definition)
        before = self._last_sequence()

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

    def _state_chance(
        self, runtime: SkillRuntime, effect_index: int, *, phase: str = ""
    ) -> float:
        """取某个状态效果的触发概率（按目标逐个独立判定）。"""

        plans = self._context.metadata.get("arena_state_chances") or {}
        key = self._runtime_key(runtime, phase=phase)
        if key is None:
            return 1.0
        chances = plans.get(key)
        if not chances:
            return 1.0
        return chances[effect_index % len(chances)]

    def _execute_effects(
        self,
        effects,
        runtime: SkillRuntime,
        target_ids=(),
        *,
        phase: str = "",
        chances: tuple[float, ...] | None = None,
        final_rates: tuple[float | None, ...] | None = None,
        effect_chances: tuple[float | None, ...] | None = None,
        apply_plan: bool = True,
    ) -> None:
        """执行解析出的 Effect 列表；处理逐状态概率、逐段最终增减伤与驱散。"""

        from sgs_v2.battle_core.effects import ApplyStateEffect, DamageEffect

        key = self._runtime_key(runtime, phase=phase)
        if final_rates is None:
            final_rates = (
                self._context.metadata.get("arena_skill_final_rates") or {}
            ).get(key or "", ())
        previous_final_rate = self._context.metadata.get("arena_active_final_rate")

        for index, effect in enumerate(effects):
            # 同一次战法可能命中多个目标；一旦本次战斗已进入终局排空阶段，
            # 后续效果不再允许产生新的伤害实例，直接停止。
            if self._is_finalized():
                break
            effect_chance = None
            if isinstance(effect, ApplyStateEffect):
                effect = self._materialize_dot_window(effect)
                if chances is None:
                    chance = self._state_chance(runtime, index, phase=phase)
                elif chances:
                    chance = chances[index % len(chances)]
                else:
                    chance = 1.0
                if chance <= 0.0:
                    continue
                if chance < 1.0 and not self._context.random.chance(chance):
                    continue
                if effect_chances:
                    effect_chance = effect_chances[
                        index % len(effect_chances)
                    ]

            final_rate = None
            if isinstance(effect, DamageEffect) and final_rates:
                final_rate = final_rates[index % len(final_rates)]
            if final_rate is not None:
                self._context.metadata["arena_active_final_rate"] = final_rate
            previous_effect_override = self._context.metadata.get(
                ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY
            )
            if (
                isinstance(effect, ApplyStateEffect)
                and effect_chance is not None
                and effect.state_id not in STATE_EFFECT_CHANCE_FIELDS
            ):
                self._context.metadata[ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY] = {
                    "source_id": effect.source_id,
                    "owner_id": effect.owner_id,
                    "state_id": effect.state_id,
                    "chance": effect_chance,
                }
            try:
                self._systems.effect_executor.execute(self._context, effect)
            except ValueError as exc:
                if (
                    isinstance(effect, ApplyStateEffect)
                    and "already exists on unit" in str(exc)
                ):
                    self._refresh_state(effect, effect_chance=effect_chance)
                    continue
                raise
            finally:
                if isinstance(effect, ApplyStateEffect) and effect_chance is not None:
                    if previous_effect_override is None:
                        self._context.metadata.pop(
                            ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY, None
                        )
                    else:
                        self._context.metadata[
                            ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY
                        ] = previous_effect_override
                if final_rate is not None:
                    if previous_final_rate is None:
                        self._context.metadata.pop("arena_active_final_rate", None)
                    else:
                        self._context.metadata["arena_active_final_rate"] = (
                            previous_final_rate
                        )

        if not apply_plan:
            return
        plan = (self._context.metadata.get("arena_skill_plans") or {}).get(
            key or ""
        )
        if plan and target_ids and not self._is_finalized():
            if plan.get("dispel") is not None:
                apply_dispel_effects(
                    self._context,
                    self._systems,
                    target_ids,
                    dispel=plan.get("dispel"),
                    dispeller_skill_type=runtime.definition.skill_type.value,
                )
            if plan.get("cleanse") is not None:
                apply_cleanse_effects(
                    self._context,
                    self._systems,
                    target_ids,
                    cleanse=plan.get("cleanse"),
                    dispeller_skill_type=runtime.definition.skill_type.value,
                )
            transition_states = tuple(plan.get("transition_states") or ())
            if transition_states:
                apply_state_transitions(
                    self._context,
                    self._systems,
                    target_ids,
                    state_ids=transition_states,
                    source_skill_id=runtime.definition.skill_id,
                    source_unit_id=runtime.owner_id,
                )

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


def apply_state_transitions(
    context,
    systems,
    target_ids,
    *,
    state_ids,
    source_skill_id: str,
    source_unit_id: str | None,
) -> list[str]:
    """战法内部转换：结束"同一战法 + 同一施法者"施加的前置形态。

    这是战法自身的生命周期机制（例如“水攻(预备) → 水攻”），不参与跨战法
    的净化/驱散规则，因此既不检查 ``removable``，也不检查来源等级。
    """

    wanted = tuple(state_ids)
    if not wanted:
        return []
    return mutate_matching(
        context,
        systems,
        target_ids,
        request=MutationRequest(
            MutationKind.TRANSITION,
            requester_unit_id=source_unit_id,
            requester_skill_id=source_skill_id,
        ),
        state_ids=wanted,
    )


def apply_own_state_removals(
    context,
    systems,
    target_ids,
    *,
    state_ids,
    source_skill_id: str,
    source_unit_id: str | None,
) -> list[str]:
    """旧接口名兼容，等价于 :func:`apply_state_transitions`。"""

    return apply_state_transitions(
        context,
        systems,
        target_ids,
        state_ids=state_ids,
        source_skill_id=source_skill_id,
        source_unit_id=source_unit_id,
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
        """

        if result is None:
            return False
        damage = getattr(result, "damage", None)
        if damage is None:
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
    """在普通攻击目标锁定后、伤害命中判定前通知触发器。

    该包装器位于 ``NormalAttackSystem`` 与现有
    ``ReactingTargetResolutionSystem`` 之间，因此事件发生在规避/抵御之前。
    返回值为 ``None`` 时保持原目标；后续“转移普通攻击”动作可以返回替换后的
    ``TargetResolutionResult``。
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
        result = self._delegate.resolve(
            context,
            attacker,
            normal_attack_id=normal_attack_id,
            resolution_id=resolution_id,
        )
        if result is None:
            return None
        actor = (
            attacker
            if hasattr(attacker, "unit_id")
            else context.get_unit(attacker)
        )
        target_id = getattr(result, "post_redirect_actual_target", None)
        if actor is None or target_id is None:
            return result
        replacement = self._trigger_system.on_normal_attack_before(
            context, actor, target_id, result
        )
        return replacement if replacement is not None else result

    def __getattr__(self, name: str):
        return getattr(self._delegate, name)

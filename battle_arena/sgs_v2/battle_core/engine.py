from __future__ import annotations

from dataclasses import dataclass

from .battle_finalization_coordinator import FinalizationResult
from .battle_systems import BattleSystems
from .context import BattleContext, BattleResult
from .enums import BattlePhase
from .events import EventType
from .execution_right_system import (
    FutureBranchKind,
    LegacyFinalizationBarrier,
    admit_action_scope,
)
from .rule_hooks import (
    RoundEndHook,
    RoundStartHook,
    UnitActionEndHook,
    UnitActionStartHook,
)
from .dependency_evaluation import StateNode
from .pre_battle_scheduler import (
    process_pre_battle_command_skills,
    process_pre_battle_formation_skills,
    process_pre_battle_passive_skills,
    run_pre_battle_preparation_phases,
)
from .troop_admission import process_pre_battle_troop_skills


@dataclass(slots=True)
class BattleEngine:
    """战斗推进器；不认识具体状态或具体 Effect 类型。"""

    context: BattleContext
    systems: BattleSystems

    def run(self) -> BattleResult:
        if self.context.ended:
            if self.context.result is None:
                raise RuntimeError("battle ended without a result")
            return self.context.result

        self._enter_phase(BattlePhase.PRE_BATTLE)
        run_pre_battle_preparation_phases(self.context, self.systems)
        trigger_system = getattr(self.systems, "skill_trigger_system", None)
        if trigger_system is not None:
            trigger_system.on_battle_start()
        self.context.event_bus.publish(
            event_type=EventType.BATTLE_STARTED,
            phase=self.context.current_phase,
            round_no=0,
            payload={
                "battle_id": self.context.battle_id,
                "max_rounds": self.context.max_rounds,
                "units": [u.snapshot() for u in self.context.units.values()],
            },
        )
        self._snapshot_battle_base_attributes()

        # Barrier 1: INITIAL_SETTLED
        self.systems.finalization_coordinator.observe_legacy_barrier(
            self.context,
            LegacyFinalizationBarrier.INITIAL_SETTLED,
        )
        claim = self.systems.finalization_coordinator.claim_finalized_projection()
        if claim is not None:
            permit, fin_res = claim
            self.systems.finalization_coordinator.consume_projection_permit(permit)
            return self._apply_finalized_battle_result(fin_res)

        for round_no in range(1, self.context.max_rounds + 1):
            self.context.current_round = round_no

            self._enter_phase(BattlePhase.ROUND_START)
            self.context.event_bus.publish(
                event_type=EventType.ROUND_STARTED,
                phase=self.context.current_phase,
                round_no=round_no,
            )
            if round_no > 1:
                self.systems.troop_system.decay_wounded_all(
                    self.context.units.values()
                )
            self._settle_phase_expiry(
                round_no=round_no,
                phase=BattlePhase.ROUND_START.value,
            )
            self._settle_loss_conditions()
            self.systems.rule_hook_system.process(
                self.context,
                RoundStartHook(round_no=round_no),
            )
            trigger_system = getattr(self.systems, "skill_trigger_system", None)
            if trigger_system is not None:
                trigger_system.on_round_start(round_no)

            # Barrier 2: ROUND_START_HOOKS_SETTLED
            self.systems.finalization_coordinator.observe_legacy_barrier(
                self.context,
                LegacyFinalizationBarrier.ROUND_START_HOOKS_SETTLED,
            )
            claim = self.systems.finalization_coordinator.claim_finalized_projection()
            if claim is not None:
                permit, fin_res = claim
                self.systems.finalization_coordinator.consume_projection_permit(permit)
                return self._apply_finalized_battle_result(fin_res)

            self._enter_phase(BattlePhase.ACTION_ORDER)
            order = self.systems.action_order_system.determine_order(self.context)
            self.context.metadata.setdefault("round_action_orders", {})[
                round_no
            ] = [unit.unit_id for unit in order]
            self.context.event_bus.publish(
                event_type=EventType.ACTION_ORDER_DECIDED,
                phase=self.context.current_phase,
                round_no=round_no,
                payload={"order": [u.unit_id for u in order]},
            )

            for actor in order:
                if not actor.is_alive:
                    continue

                self._enter_phase(BattlePhase.UNIT_ACTION_START)
                # 行动开始事件（v4.90）：先于行动内结算发布——战报的
                # 「X 开始行动」小节标题在前，预备转换/到期等结算行随后。
                # 该事件全库仅 report.py 渲染消费，不影响任何结算顺序；
                # convert→mark_action_start 相对顺序保持不变（持续窗口按
                # “持有者本回合尚未行动”计算）。
                self.context.event_bus.publish(
                    event_type=EventType.UNIT_ACTION_STARTED,
                    phase=self.context.current_phase,
                    round_no=round_no,
                    actor_id=actor.unit_id,
                )
                # 预备状态转换：在行动开始结算（DOT/触发）之前，把到达转换
                # 回合的“X（预备）”转换为正式状态 X（继承施加时冻结的参数）。
                self._convert_prepared_states(actor.unit_id)
                self.context.action_progress.set_current_acting_unit(actor.unit_id)
                self.context.action_progress.mark_action_start(actor.unit_id, round_no)
                self._settle_loss_conditions(actor.unit_id)
                self._settle_action_start_duration_expiry(actor.unit_id)
                trigger_system = getattr(self.systems, "skill_trigger_system", None)
                if (
                    trigger_system is not None
                    and actor.is_alive
                    and not self.systems.finalization_coordinator.is_latched_or_finalized
                ):
                    trigger_system.on_action_start_states(self.context, actor)
                # on_action_start_dot 阶段：DOT（灼烧/水攻/中毒等）与休整
                # 结算，按 (priority, 来源战法类型, 施加顺序) 排序派发。
                if (
                    actor.is_alive
                    and not self.systems.finalization_coordinator.is_latched_or_finalized
                ):
                    self.systems.rule_hook_system.process(
                        self.context,
                        UnitActionStartHook(
                            round_no=round_no,
                            actor_id=actor.unit_id,
                        ),
                    )
                    self._settle_action_start_lifetimes(actor.unit_id)

                # on_action_start_special 阶段（本地扩展，2026-11-19）：
                # 依赖“是否持有某状态”才触发的特殊状态结算（藤甲点燃等），
                # 排在 DOT 之后、行动开始战法之前；由框架触发系统提供。
                if (
                    trigger_system is not None
                    and actor.is_alive
                    and not self.systems.finalization_coordinator.is_latched_or_finalized
                ):
                    special_settlement = getattr(
                        trigger_system, "on_action_start_special", None
                    )
                    if special_settlement is not None:
                        special_settlement(self.context, actor)

                # 每回合类战法发动（on_action_start_skills 阶段）：状态类
                # 效果（states/dot/special）结算之后、主动战法与普攻之前；
                # 按 被动→阵法→兵种→指挥 排序。
                if (
                    trigger_system is not None
                    and actor.is_alive
                    and not self.systems.finalization_coordinator.is_latched_or_finalized
                ):
                    trigger_system.on_action_start_skills(self.context, actor)

                # on_before_action_start 阶段（v4.66，框架提供）：行动开始
                # 战法之后、屏障之前，派发“敌军主将行动前”触发器——此时
                # 到期移除与回合开始类战法均已结算，追击施加的控制状态不再
                # 压制主将本回合已发动的回合开始类指挥/被动。
                if (
                    trigger_system is not None
                    and actor.is_alive
                    and not self.systems.finalization_coordinator.is_latched_or_finalized
                ):
                    before_start = getattr(
                        trigger_system, "on_before_action_start", None
                    )
                    if before_start is not None:
                        before_start(self.context, actor)

                # Barrier 3: UNIT_ACTION_START_HOOKS_SETTLED
                self.systems.finalization_coordinator.observe_legacy_barrier(
                    self.context,
                    LegacyFinalizationBarrier.UNIT_ACTION_START_HOOKS_SETTLED,
                )

                if (
                    actor.is_alive
                    and not self.systems.finalization_coordinator.is_latched_or_finalized
                ):
                    parent_scope = f"round_{round_no}_actor_{actor.unit_id}"
                    permit = self.systems.future_admission_gate.request_admission(
                        branch_kind=FutureBranchKind.NEXT_ACTION,
                        parent_scope_identity=parent_scope,
                        id_allocator=self.context.id_allocator,
                    )
                    if permit is not None:
                        self._enter_phase(BattlePhase.UNIT_ACTION)
                        action_scope = admit_action_scope(
                            context=self.context,
                            gate=self.systems.future_admission_gate,
                            permit=permit,
                            actor=actor,
                            parent_scope_identity=parent_scope,
                        )
                        try:
                            self.systems.action_system.execute(
                                context=self.context,
                                actor=actor,
                                action_scope=action_scope,
                            )
                        finally:
                            self.systems.finalization_coordinator.complete_action_scope(
                                context=self.context,
                                scope=action_scope,
                            )
                        # Barrier 4: ACTION_SETTLED
                        self.systems.finalization_coordinator.observe_legacy_barrier(
                            self.context,
                            LegacyFinalizationBarrier.ACTION_SETTLED,
                        )

                self._enter_phase(BattlePhase.UNIT_ACTION_END)
                self._settle_loss_conditions(actor.unit_id)
                if actor.is_alive:
                    self.systems.state_lifecycle_system.advance_action_end_durations(
                        self.context, actor.unit_id
                    )
                    # v5.35（奸雄装备特技）：「到持有者本人行动结束到期」——
                    # 行动结束结算 HOLDER_ACTION_END 域实例（洞察到本人行动
                    # 结束消失）。在行动结束触发器派发之前结算：到期移除属于
                    # 行动结束的一部分。
                    self._settle_holder_action_end_lifetimes(actor.unit_id)
                if (
                    actor.is_alive
                    and not self.systems.finalization_coordinator.is_latched_or_finalized
                ):
                    if trigger_system is not None:
                        trigger_system.on_unit_action_end(self.context, actor)
                    if not self.systems.finalization_coordinator.is_latched_or_finalized:
                        self.systems.rule_hook_system.process(
                            self.context,
                            UnitActionEndHook(
                                round_no=round_no,
                                actor_id=actor.unit_id,
                            ),
                        )
                self.context.action_progress.set_current_acting_unit(None)
                self.context.event_bus.publish(
                    event_type=EventType.UNIT_ACTION_ENDED,
                    phase=self.context.current_phase,
                    round_no=round_no,
                    actor_id=actor.unit_id,
                )

                claim = self.systems.finalization_coordinator.claim_finalized_projection()
                if claim is not None:
                    permit, fin_res = claim
                    self.systems.finalization_coordinator.consume_projection_permit(permit)
                    return self._apply_finalized_battle_result(fin_res)

            self._enter_phase(BattlePhase.ROUND_END)
            self.context.event_bus.publish(
                event_type=EventType.ROUND_ENDED,
                phase=self.context.current_phase,
                round_no=round_no,
                payload={"team_troops": self.context.troop_totals_by_team()},
            )
            self._settle_loss_conditions()
            trigger_system = getattr(self.systems, "skill_trigger_system", None)
            if (
                trigger_system is not None
                and not self.systems.finalization_coordinator.is_latched_or_finalized
            ):
                trigger_system.on_round_end(round_no)
                if not self.systems.finalization_coordinator.is_latched_or_finalized:
                    self.systems.rule_hook_system.process(
                        self.context,
                        RoundEndHook(round_no=round_no),
                    )
            self._settle_phase_expiry(
                round_no=round_no,
                phase=BattlePhase.ROUND_END.value,
            )

            # Barrier 5: ROUND_END_SETTLED
            self.systems.finalization_coordinator.observe_legacy_barrier(
                self.context,
                LegacyFinalizationBarrier.ROUND_END_SETTLED,
            )
            claim = self.systems.finalization_coordinator.claim_finalized_projection()
            if claim is not None:
                permit, fin_res = claim
                self.systems.finalization_coordinator.consume_projection_permit(permit)
                return self._apply_finalized_battle_result(fin_res)

        # Barrier 6: MAX_ROUND_SETTLED
        self.systems.finalization_coordinator.observe_legacy_barrier(
            self.context,
            LegacyFinalizationBarrier.MAX_ROUND_SETTLED,
        )
        claim = self.systems.finalization_coordinator.claim_finalized_projection()
        if claim is None:
            raise RuntimeError("MAX_ROUND_SETTLED failed to produce finalization result")
        permit, fin_res = claim
        self.systems.finalization_coordinator.consume_projection_permit(permit)
        return self._apply_finalized_battle_result(fin_res)

    def _settle_phase_expiry(self, *, round_no: int, phase: str) -> None:
        lifecycle = self.systems.state_lifecycle_system
        due = lifecycle.due_at(
            self.context,
            round_no=round_no,
            phase=phase,
        )
        if not due:
            return
        roots = tuple(StateNode(item.instance_id) for item in due)
        before = self.systems.effectiveness_transition_coordinator.capture(
            self.context, roots
        )
        removed = lifecycle.expire_at(
            self.context,
            round_no=round_no,
            phase=phase,
        )
        self.systems.effectiveness_transition_coordinator.complete_removed_nodes(
            self.context,
            before,
            tuple(StateNode(item.instance_id) for item in removed),
        )

    def _settle_loss_conditions(self, owner_id: str | None = None) -> None:
        lifecycle = self.systems.state_lifecycle_system
        due = lifecycle.due_loss_conditions(self.context, owner_id=owner_id)
        if not due:
            return
        before = self.systems.effectiveness_transition_coordinator.capture(
            self.context,
            tuple(StateNode(item.instance_id) for item in due),
        )
        removed = lifecycle.expire_loss_conditions(self.context, owner_id=owner_id)
        if removed:
            self.systems.effectiveness_transition_coordinator.complete_removed_nodes(
                self.context,
                before,
                tuple(StateNode(item.instance_id) for item in removed),
            )

    def _settle_action_start_duration_expiry(self, owner_id: str) -> None:
        """行动开始前：先移除已经历回合数达到持续时长的状态。"""

        lifecycle = self.systems.state_lifecycle_system
        due = lifecycle.due_duration_at_action_start(self.context, owner_id)
        if not due:
            return
        before = self.systems.effectiveness_transition_coordinator.capture(
            self.context,
            tuple(StateNode(item.instance_id) for item in due),
        )
        removed = lifecycle.expire_duration_at_action_start(self.context, owner_id)
        if removed:
            self.systems.effectiveness_transition_coordinator.complete_removed_nodes(
                self.context,
                before,
                tuple(StateNode(item.instance_id) for item in removed),
            )

    def _settle_action_start_lifetimes(self, owner_id: str) -> None:
        lifecycle = self.systems.state_lifecycle_system
        due = lifecycle.due_at_action_start(self.context, owner_id)
        before = None
        if due:
            before = self.systems.effectiveness_transition_coordinator.capture(
                self.context,
                tuple(StateNode(item.instance_id) for item in due),
            )
        removed = lifecycle.settle_action_start_lifetimes(
            self.context, owner_id
        )
        if before is not None and removed:
            self.systems.effectiveness_transition_coordinator.complete_removed_nodes(
                self.context,
                before,
                tuple(StateNode(item.instance_id) for item in removed),
            )

    def _settle_holder_action_end_lifetimes(self, owner_id: str) -> None:
        """v5.35（奸雄装备特技）：行动结束结算 HOLDER_ACTION_END 域实例。"""
        lifecycle = self.systems.state_lifecycle_system
        due = lifecycle.due_at_holder_action_end(self.context, owner_id)
        before = None
        if due:
            before = self.systems.effectiveness_transition_coordinator.capture(
                self.context,
                tuple(StateNode(item.instance_id) for item in due),
            )
        removed = lifecycle.settle_holder_action_end(
            self.context, owner_id
        )
        if before is not None and removed:
            self.systems.effectiveness_transition_coordinator.complete_removed_nodes(
                self.context,
                before,
                tuple(StateNode(item.instance_id) for item in removed),
            )

    def _convert_prepared_states(self, owner_id: str) -> None:
        """行动开始前：把到达转换回合的“X（预备）”转换为正式状态 X。"""

        lifecycle = self.systems.state_lifecycle_system
        due = lifecycle.due_prepared_conversions(self.context, owner_id)
        if not due:
            return
        before = self.systems.effectiveness_transition_coordinator.capture(
            self.context,
            tuple(StateNode(item.instance_id) for item in due),
        )
        removed = lifecycle.convert_prepared_states(self.context, due)
        if removed:
            self.systems.effectiveness_transition_coordinator.complete_removed_nodes(
                self.context,
                before,
                tuple(StateNode(item.instance_id) for item in removed),
            )

    def _enter_phase(self, phase: BattlePhase) -> None:
        self.context.current_phase = phase.value
        self.context.event_bus.publish(
            event_type=EventType.PHASE_ENTERED,
            phase=phase.value,
            round_no=self.context.current_round,
            payload={"phase": phase.value},
        )

    def _snapshot_battle_base_attributes(self) -> None:
        """战斗基础值快照：适性/仙人/战前阶段战法改变后的最终属性。

        战斗中施加的百分比属性状态冻结该基数；战前准备阶段（PRE_BATTLE）
        施加的状态冻结 builder 存入 metadata 的战前基础值（面板白值）。
        """

        attribute_system = self.systems.attribute_system
        stats_table = self.context.metadata.get("arena_unit_stats") or {}
        snapshot: dict[str, dict] = {}
        for unit in self.context.units.values():
            values: dict[str, float] = {}
            for attribute in (
                "attack",
                "defense",
                "speed",
                "intelligence",
                "charisma",
                "politics",
            ):
                value = attribute_system.get_attribute(
                    self.context, unit, attribute
                )
                if value is None:
                    value = stats_table.get(unit.unit_id, {}).get(attribute, 0.0)
                values[attribute] = float(value)
            snapshot[unit.unit_id] = values
        self.context.metadata["battle_base_attributes"] = snapshot

    def _apply_finalized_battle_result(
        self,
        result: FinalizationResult,
    ) -> BattleResult:
        self.systems.state_lifecycle_system.clear_all_on_battle_end(self.context)
        legacy_result = BattleResult(
            winner_team_id=result.winner_team_id,
            reason=result.reason,
            rounds_completed=result.rounds_completed,
            final_troops=dict(result.final_troops_snapshot),
        )
        self.context.ended = True
        self.context.result = legacy_result

        self._enter_phase(BattlePhase.BATTLE_END)
        self.context.event_bus.publish(
            event_type=EventType.BATTLE_ENDED,
            phase=self.context.current_phase,
            round_no=self.context.current_round,
            payload={
                "winner_team_id": legacy_result.winner_team_id,
                "reason": legacy_result.reason.value,
                "rounds_completed": legacy_result.rounds_completed,
                "final_troops": legacy_result.final_troops,
            },
        )
        return legacy_result

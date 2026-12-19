from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class EventType(str, Enum):
    CHAIN_SLOT_VISITED = "CHAIN_SLOT_VISITED"
    CHAIN_FEEDBACK = "CHAIN_FEEDBACK"
    COUNTER_EXECUTE = "COUNTER_EXECUTE"
    COUNTER_ZERO_LOSS = "COUNTER_ZERO_LOSS"
    PHASE_ENTERED = "PHASE_ENTERED"
    BATTLE_STARTED = "BATTLE_STARTED"
    ROUND_STARTED = "ROUND_STARTED"
    ACTION_ORDER_DECIDED = "ACTION_ORDER_DECIDED"
    UNIT_ACTION_STARTED = "UNIT_ACTION_STARTED"
    ACTION_BLOCKED = "ACTION_BLOCKED"
    NORMAL_ATTACK = "NORMAL_ATTACK"
    DAMAGE_PREVENTED = "DAMAGE_PREVENTED"
    # v5.11（持节镇西，本地补丁）：伤害流程入口发布；v5.12 前移到目标
    # 确定之后、一切防御判定（免伤 / 会心 / 规避 / 抵御）之前；v5.14 起
    # 护卫转移在它之前完成（只对最终伤害目标发布一次，原目标不发布）。
    # payload 无 damage（还没算）。框架拆派为 BEFORE_DAMAGE_DEALT /
    # BEFORE_DAMAGE_RECEIVED 两条触发器事件（subject 分别为攻击者/受击者，
    # trigger_target=主体）。
    BEFORE_DAMAGE = "BEFORE_DAMAGE"
    DAMAGE_DEALT = "DAMAGE_DEALT"
    TEMPORARY_POOL_UPDATED = "TEMPORARY_POOL_UPDATED"
    DIRECT_TROOP_LOSS = "DIRECT_TROOP_LOSS"
    RECOVERY_PREVENTED = "RECOVERY_PREVENTED"
    TROOPS_RECOVERED = "TROOPS_RECOVERED"
    UNIT_DEFEATED = "UNIT_DEFEATED"
    UNIT_ACTION_ENDED = "UNIT_ACTION_ENDED"
    ROUND_ENDED = "ROUND_ENDED"
    STATE_APPLIED = "STATE_APPLIED"
    STATE_REFRESHED = "STATE_REFRESHED"
    STATE_SUPPRESSED = "STATE_SUPPRESSED"
    STATE_RESUMED = "STATE_RESUMED"
    STATE_USE_CONSUMED = "STATE_USE_CONSUMED"
    STATE_REMOVED = "STATE_REMOVED"
    STATE_TRANSITIONED = "STATE_TRANSITIONED"
    STATE_TRANSFERRED = "STATE_TRANSFERRED"
    STATE_EXPIRED = "STATE_EXPIRED"
    COMBO_OPPORTUNITY_CONSUMED = "COMBO_OPPORTUNITY_CONSUMED"
    STATE_CLEARED_ON_BATTLE_END = "STATE_CLEARED_ON_BATTLE_END"
    STATE_APPLICATION_REJECTED = "STATE_APPLICATION_REJECTED"
    BATTLE_NOTE = "BATTLE_NOTE"
    DAMAGE_RESOLVED = "DAMAGE_RESOLVED"
    RECOVERY_RESOLVED = "RECOVERY_RESOLVED"
    BATTLE_ENDED = "BATTLE_ENDED"


@dataclass(frozen=True, slots=True)
class BattleEvent:
    sequence: int
    event_type: EventType
    phase: str
    round_no: int
    actor_id: str | None = None
    target_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)


EventHandler = Callable[[BattleEvent], None]


class EventBus:
    """
    同步事件总线。

    约束：
    - EventBus 只记录/分发“已经发生”的事实。
    - EventBus 不反向决定战斗结果。
    - history 是 BattleReport 的原始事件源，正式 Report 层后续再接。
    """

    def __init__(self) -> None:
        self._handlers: dict[EventType, list[EventHandler]] = {}
        self._all_handlers: list[EventHandler] = []
        self._history: list[BattleEvent] = []
        self._sequence = 0

    @property
    def history(self) -> tuple[BattleEvent, ...]:
        return tuple(self._history)

    def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
        self._handlers.setdefault(event_type, []).append(handler)

    def subscribe_all(self, handler: EventHandler) -> None:
        self._all_handlers.append(handler)

    def publish(
        self,
        *,
        event_type: EventType,
        phase: str,
        round_no: int,
        actor_id: str | None = None,
        target_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> BattleEvent:
        self._sequence += 1
        event = BattleEvent(
            sequence=self._sequence,
            event_type=event_type,
            phase=phase,
            round_no=round_no,
            actor_id=actor_id,
            target_id=target_id,
            payload=dict(payload or {}),
        )
        self._history.append(event)

        for handler in tuple(self._all_handlers):
            handler(event)

        for handler in tuple(self._handlers.get(event_type, ())):
            handler(event)

        return event

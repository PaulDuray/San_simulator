from __future__ import annotations

from dataclasses import dataclass

from .state_runtime_params import (
    EmptyStateRuntimeParams,
    StateRuntimeParams,
    validate_state_runtime_params_type,
)


@dataclass(frozen=True, slots=True)
class StateDefinition:
    """一种战斗状态的静态定义，不包含任何运行时效果。

    ``action_start_phase``（本地扩展，2026-11-19）：状态在持有者行动开始
    的结算阶段（``on_action_start_states`` / ``on_action_start_dot`` /
    ``on_action_start_special`` / ``on_action_start_skills``）。None 时按
    各结算点的内置默认口径处理（官方 DOT/休整 → dot，其余由框架兜底）。
    """

    state_id: str
    name: str
    tags: frozenset[str] = frozenset()
    runtime_params_type: type[StateRuntimeParams] = EmptyStateRuntimeParams
    action_start_phase: str | None = None

    ACTION_START_PHASES = (
        "on_action_start_states",
        "on_action_start_dot",
        "on_action_start_special",
        "on_action_start_skills",
    )

    def __post_init__(self) -> None:
        if not self.state_id:
            raise ValueError("state_id cannot be empty")
        if not self.name:
            raise ValueError("state name cannot be empty")
        if self.action_start_phase is not None and (
            self.action_start_phase not in self.ACTION_START_PHASES
        ):
            raise ValueError(
                f"unknown action_start_phase: {self.action_start_phase}"
            )

        validate_state_runtime_params_type(self.runtime_params_type)
        object.__setattr__(self, "tags", frozenset(self.tags))

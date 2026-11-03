from __future__ import annotations

from .state_definition import StateDefinition
from .state_instance import StateInstance
from .state_ordering import state_order_key


class OwnerStateMemory:
    """Read-only per-owner view over the authoritative StateRegistry."""

    __slots__ = ("_registry", "_owner_id")

    def __init__(self, registry: "StateRegistry", owner_id: str) -> None:
        self._registry = registry
        self._owner_id = owner_id

    def all(self) -> list[StateInstance]:
        return self._registry.states_of(self._owner_id)

    def by_state(self, state_id: str) -> list[StateInstance]:
        return [
            instance
            for instance in self.all()
            if instance.state_id == state_id
        ]

    def ordered(self) -> list[StateInstance]:
        return self.all()


class StateRegistry:
    """一场战斗中的状态定义、实例存储与确定性查询中心。"""

    def __init__(self) -> None:
        self._definitions: dict[str, StateDefinition] = {}
        self._instances: dict[str, StateInstance] = {}
        self._owner_instances: dict[str, dict[str, None]] = {}
        self._next_instance_sequence = 1
        self._next_application_sequence = 1

    def _index_add(self, instance: StateInstance) -> None:
        self._owner_instances.setdefault(instance.owner_id, {})[
            instance.instance_id
        ] = None
        if instance.application_sequence >= self._next_application_sequence:
            self._next_application_sequence = instance.application_sequence + 1

    def _index_remove(self, instance: StateInstance) -> None:
        owner = self._owner_instances.get(instance.owner_id)
        if owner is not None:
            owner.pop(instance.instance_id, None)
            if not owner:
                self._owner_instances.pop(instance.owner_id, None)

    def next_application_sequence(self) -> int:
        sequence = self._next_application_sequence
        self._next_application_sequence += 1
        return sequence

    def register_definition(self, definition: StateDefinition) -> None:
        if definition.state_id in self._definitions:
            raise ValueError(
                f"state definition already registered: {definition.state_id}"
            )
        self._definitions[definition.state_id] = definition

    def get_definition(self, state_id: str) -> StateDefinition:
        try:
            return self._definitions[state_id]
        except KeyError as exc:
            raise KeyError(f"unknown state_id: {state_id}") from exc

    def peek_next_instance_id(self) -> str:
        """Return the next physical id without reserving or mutating storage state."""
        return f"state-{self._next_instance_sequence:06d}"

    def next_instance_id(self) -> str:
        instance_id = self.peek_next_instance_id()
        self._next_instance_sequence += 1
        return instance_id

    def add(self, instance: StateInstance) -> StateInstance:
        if instance.state_id not in self._definitions:
            raise KeyError(f"unknown state_id: {instance.state_id}")
        if instance.instance_id in self._instances:
            raise ValueError(
                f"state instance already exists: {instance.instance_id}"
            )
        self._instances[instance.instance_id] = instance
        self._index_add(instance)
        return instance

    def replace(self, instance: StateInstance) -> StateInstance:
        """Replace an existing state instance in the registry."""
        if instance.instance_id not in self._instances:
            raise KeyError(f"unknown state instance: {instance.instance_id}")
        old = self._instances[instance.instance_id]
        if old.owner_id != instance.owner_id:
            self._index_remove(old)
            self._index_add(instance)
        if instance.application_sequence >= self._next_application_sequence:
            self._next_application_sequence = instance.application_sequence + 1
        self._instances[instance.instance_id] = instance
        return instance

    def get(self, instance_id: str) -> StateInstance:
        try:
            return self._instances[instance_id]
        except KeyError as exc:
            raise KeyError(f"unknown state instance: {instance_id}") from exc

    def remove(self, instance_id: str) -> StateInstance:
        try:
            instance = self._instances.pop(instance_id)
        except KeyError as exc:
            raise KeyError(f"unknown state instance: {instance_id}") from exc
        self._index_remove(instance)
        return instance

    def __contains__(self, instance_id: str) -> bool:
        return instance_id in self._instances

    def has_instance(self, instance_id: str) -> bool:
        return instance_id in self._instances

    def has(self, *, owner_id: str, state_id: str) -> bool:
        return any(
            instance.owner_id == owner_id and instance.state_id == state_id
            for instance in self._instances.values()
        )

    def find(
        self,
        *,
        owner_id: str | None = None,
        state_id: str | None = None,
        source_id: str | None = None,
    ) -> list[StateInstance]:
        return [
            instance
            for instance in self._instances.values()
            if (owner_id is None or instance.owner_id == owner_id)
            and (state_id is None or instance.state_id == state_id)
            and (source_id is None or instance.source_id == source_id)
        ]

    def states_of(self, owner_id: str) -> list[StateInstance]:
        ids = self._owner_instances.get(owner_id) or {}
        instances = [
            self._instances[instance_id]
            for instance_id in ids
            if instance_id in self._instances
        ]
        return sorted(instances, key=state_order_key)

    def ordered(self) -> list[StateInstance]:
        return sorted(self._instances.values(), key=state_order_key)

    def owner_memory(self, owner_id: str) -> OwnerStateMemory:
        return OwnerStateMemory(self, owner_id)

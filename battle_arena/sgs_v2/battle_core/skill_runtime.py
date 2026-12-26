from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from .skill_definition import SkillDefinition


class SkillSlot(IntEnum):
    """Authoritative holder-specific runtime skill slot domain {0..10}."""

    INHERENT = 0
    LEARNED_1 = 1
    LEARNED_2 = 2
    # 本地扩展（2026-12-26，对应 v5.33 装备系统；v5.34 扩到 8 槽）：装备
    # 特技槽。装备带来的额外战法（PASSIVE 等）按顺序注册在这些槽位，不占
    # 框架战法槽；来自这些槽的触发不受伪报压制（见
    # Guide/引擎说明/VENDORED_ENGINE_NOTICE.md v5.33 / v5.34 批次）。
    # 判定“是否装备槽”一律用模块级 is_equipment_slot(...)，不要再写死槽位。
    EQUIPMENT_1 = 3
    EQUIPMENT_2 = 4
    EQUIPMENT_3 = 5
    EQUIPMENT_4 = 6
    EQUIPMENT_5 = 7
    EQUIPMENT_6 = 8
    EQUIPMENT_7 = 9
    EQUIPMENT_8 = 10


# v5.34：全部装备特技槽（唯一事实来源；EQUIPMENT_1..8 = 3..10）。
EQUIPMENT_SKILL_SLOTS = frozenset(
    {
        SkillSlot.EQUIPMENT_1,
        SkillSlot.EQUIPMENT_2,
        SkillSlot.EQUIPMENT_3,
        SkillSlot.EQUIPMENT_4,
        SkillSlot.EQUIPMENT_5,
        SkillSlot.EQUIPMENT_6,
        SkillSlot.EQUIPMENT_7,
        SkillSlot.EQUIPMENT_8,
    }
)


def is_equipment_slot(value) -> bool:
    """value 是否是装备特技槽；接受 SkillSlot / int，其它类型 → False。"""

    if isinstance(value, SkillSlot):
        return value in EQUIPMENT_SKILL_SLOTS
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    try:
        return SkillSlot(value) in EQUIPMENT_SKILL_SLOTS
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class LoadedSkillRef:
    """Holder-specific loaded skill provenance."""

    owner_id: str
    definition: SkillDefinition
    skill_slot: SkillSlot

    def __post_init__(self) -> None:
        if not isinstance(self.owner_id, str) or not self.owner_id.strip():
            raise ValueError("owner_id cannot be empty")
        if not isinstance(self.definition, SkillDefinition):
            raise TypeError("definition must be a SkillDefinition")
        if not isinstance(self.skill_slot, SkillSlot):
            raise TypeError(f"skill_slot must be a SkillSlot, got {type(self.skill_slot)}")


@dataclass(frozen=True, slots=True)
class LoadedSkillSet:
    """Validated loadout collection for a specific holder."""

    owner_id: str
    loaded: tuple[LoadedSkillRef, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.owner_id, str) or not self.owner_id.strip():
            raise ValueError("owner_id cannot be empty")
        if not isinstance(self.loaded, tuple):
            object.__setattr__(self, "loaded", tuple(self.loaded))
        seen_slots: set[SkillSlot] = set()
        for ref in self.loaded:
            if not isinstance(ref, LoadedSkillRef):
                raise TypeError(f"All items in loaded must be LoadedSkillRef, got {type(ref)}")
            if ref.owner_id != self.owner_id:
                raise ValueError(
                    f"LoadedSkillRef owner_id '{ref.owner_id}' does not match LoadedSkillSet owner_id '{self.owner_id}'"
                )
            if ref.skill_slot in seen_slots:
                raise ValueError(
                    f"Duplicate SkillSlot {ref.skill_slot} for owner '{self.owner_id}'"
                )
            seen_slots.add(ref.skill_slot)


@dataclass(slots=True)
class SkillRuntime:
    """某携带者在当前战斗中的最小技能运行事实。"""

    definition: SkillDefinition
    owner_id: str
    skill_slot: SkillSlot | None = None
    enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.definition, SkillDefinition):
            raise TypeError("definition must be a SkillDefinition")
        if not isinstance(self.owner_id, str) or not self.owner_id.strip():
            raise ValueError("owner_id cannot be empty")
        if self.skill_slot is not None and not isinstance(self.skill_slot, SkillSlot):
            raise TypeError(f"skill_slot must be a SkillSlot or None, got {type(self.skill_slot)}")
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a bool")

    @classmethod
    def from_loaded(
        cls,
        ref: LoadedSkillRef,
        *,
        enabled: bool = True,
    ) -> SkillRuntime:
        if not isinstance(ref, LoadedSkillRef):
            raise TypeError(f"ref must be a LoadedSkillRef, got {type(ref)}")
        return cls(
            definition=ref.definition,
            owner_id=ref.owner_id,
            skill_slot=ref.skill_slot,
            enabled=enabled,
        )



from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .context import BattleContext
from .enums import TroopType
from .skill_definition import SkillDefinition
from .skill_runtime import SkillRuntime
from .unit import UnitRuntime


@dataclass(frozen=True, slots=True)
class TroopSkillConfig:
    """Static declaration consumed by the shared PRE_BATTLE admission owner."""

    skill_id: str
    name: str
    required_troop_type: TroopType
    target_special_troop_id: str
    definition_factory: Callable[[], SkillDefinition]
    requires_provider_slot: bool = False
    definition_resolver: Callable[[BattleContext, object, UnitRuntime], SkillDefinition] | None = None
    supplemental_definition_resolver: Callable[[BattleContext, object, UnitRuntime], SkillDefinition | None] | None = None
    # 自定义兵种战法的完整效果安装器；存在时跳过通用 resolver/effect_executor 路径。
    installer: Callable[[BattleContext, object, SkillRuntime], None] | None = None

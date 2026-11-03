# -*- coding:utf-8 -*-
"""special_skills - 自定义 TROOP / FORMATION 的引擎动态注册桥接。"""

from __future__ import annotations

from sgs_v2.battle_core.enums import TroopType
from sgs_v2.battle_core.formation_admission import (
    FormationSkillConfig,
    register_formation_skill_config,
    unregister_formation_skill_config,
)
from sgs_v2.battle_core.skill_definition import SkillDefinition
from sgs_v2.battle_core.troop_admission import (
    TroopSkillConfig,
    register_troop_skill_config,
    unregister_troop_skill_config,
)

PREBATTLE_SCHEDULER_KEY = "arena_prebattle_scheduler"


def _install_pre_battle(context, systems, runtime) -> None:
    """用框架 scheduler 执行完整效果计划（含 actions/dispel/triggers 登记）。"""

    scheduler = context.metadata.get(PREBATTLE_SCHEDULER_KEY)
    if scheduler is None:
        raise RuntimeError(
            "自定义 TROOP/FORMATION 缺少预战调度器："
            "请通过 build_battle() 装配战斗"
        )
    scheduler.execute_pre_battle(runtime)


def register_special_skill(spec, definition: SkillDefinition) -> None:
    """按 SkillSpec 动态注册引擎准入配置。

    动态注册发生在装配阶段、engine.run() 之前；同一 skill_id 重装时先移除
    旧配置，避免测试/多次构建时命中缓存的旧定义。
    """

    skill_id = spec.skill_id
    name = spec.display_name

    if spec.skill_type == "TROOP":
        if spec.required_troop_type is None or spec.special_troop_id is None:
            raise ValueError(f"TROOP 战法 {skill_id} 缺少兵种字段")
        unregister_troop_skill_config(skill_id)
        unregister_formation_skill_config(skill_id)
        register_troop_skill_config(
            TroopSkillConfig(
                skill_id=skill_id,
                name=name,
                required_troop_type=TroopType[spec.required_troop_type],
                target_special_troop_id=spec.special_troop_id,
                definition_factory=lambda: definition,
                installer=_install_pre_battle,
            )
        )
        return

    if spec.skill_type == "FORMATION":
        if not spec.applicable_troop_types:
            raise ValueError(f"FORMATION 战法 {skill_id} 缺少适用兵种")
        unregister_troop_skill_config(skill_id)
        unregister_formation_skill_config(skill_id)
        register_formation_skill_config(
            FormationSkillConfig(
                skill_id=skill_id,
                name=name,
                applicable_troops=tuple(
                    TroopType[item] for item in spec.applicable_troop_types
                ),
                definition_factory=lambda: definition,
                requires_provider_slot=False,
                installer=_install_pre_battle,
            )
        )
        return

    raise ValueError(f"战法 {skill_id} 不是 TROOP / FORMATION 类型")

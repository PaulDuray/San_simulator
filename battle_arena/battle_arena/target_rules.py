# -*- coding:utf-8 -*-
"""战法目标选择规则（v5.14，用户口径）。

战法目标选择 = **混乱 > 挑拨 > 锁定 > 原目标模式**，且只对**随机敌军单体 /
群体**生效：

- 带过滤的随机目标（如「速度低于自己的敌军中随机 1 人」）算随机，但挑拨 /
  锁定指定的目标必须仍在候选池内，不在则不生效；
- 敌军全体、明确指向的目标（敌军主将、属性最高 / 最低等）不受影响；
- 施放者处于混乱时挑拨与锁定都不生效（目标维持原模式选取）。

引擎 ``SkillTargetPolicy`` 适配器（载体路径）与框架动作层（实际生效点）
共用本模块的判定，保证两条路径口径一致。
"""

from __future__ import annotations

from sgs_v2.battle_core.official_state_catalog import OfficialStateId

CONFUSION_STATE_ID = OfficialStateId.CONFUSION.value
PROVOKE_STATE_ID = OfficialStateId.PROVOKE.value
# redirect_skill_targets 写入的目标锁（施放者 unit_id 列表）。
SKILL_TARGET_LOCK_KEY = "arena_skill_target_lock"

# 随机敌军单体（含带过滤的随机单体）。
RANDOM_ENEMY_SINGLE_MODES = frozenset({
    "SINGLE_RANDOM_ENEMY",
    "SINGLE_ENEMY_SPEED_BELOW_SELF",
})
# 随机敌军群体。
RANDOM_ENEMY_GROUP_MODES = frozenset({
    "CHOOSE_N_RANDOM_ENEMY",
    "CHOOSE_N_RANDOM_ENEMIES",
})


def classify_random_enemy_mode(target_mode) -> str | None:
    """目标模式分类：``"single"`` / ``"group"``；非随机敌军模式返回 ``None``。"""

    mode = (target_mode or "").upper()
    if mode in RANDOM_ENEMY_SINGLE_MODES:
        return "single"
    if mode in RANDOM_ENEMY_GROUP_MODES:
        return "group"
    return None


def actor_has_confusion(systems, context, actor_id: str) -> bool:
    """施放者是否处于生效中的混乱（混乱压过挑拨与锁定）。"""

    policy = getattr(systems, "state_effectiveness_policy", None)
    if policy is None:
        return False
    return bool(policy.has_effective(context, actor_id, CONFUSION_STATE_ID))


def provoke_source_id(systems, context, actor_id: str):
    """施放者身上唯一生效的挑拨来源；无 / 多个（引擎边界）/ 已阵亡 → ``None``。"""

    policy = getattr(systems, "state_effectiveness_policy", None)
    if policy is None:
        return None
    active = policy.effective_instances(context, actor_id, PROVOKE_STATE_ID)
    if len(active) != 1:
        return None
    source_id = active[0].source_id
    if not source_id:
        return None
    unit = context.units.get(source_id)
    if unit is None or not unit.is_alive:
        return None
    return source_id


def locked_commander_id(context, actor_id: str):
    """施放者在目标锁内时返回存活的敌方主将 id，否则 ``None``。"""

    lock = (getattr(context, "metadata", None) or {}).get(SKILL_TARGET_LOCK_KEY)
    if not lock or actor_id not in lock:
        return None
    actor = context.units.get(actor_id)
    if actor is None:
        return None
    commander = next(
        (
            unit
            for unit in context.units.values()
            if unit.team_id != actor.team_id
            and unit.is_alive
            and getattr(unit, "lineup_position", None) is not None
            and unit.lineup_position.name == "COMMANDER"
        ),
        None,
    )
    return commander.unit_id if commander is not None else None

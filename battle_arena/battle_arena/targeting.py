# -*- coding:utf-8 -*-
"""targeting - 框架层的目标模式解析与目标选择。

2026 引擎的 ``SkillTargetMode`` 只提供随机/确定/全体等基础意图，无法表达
"统率最低的敌军""兵力最高的我军""适性最低的敌军"等条件。本模块在不修改
引擎源码的前提下扩展目标语义：

- ``ALL_SINGLE_ENEMY`` / ``ALL_SINGLE_ALLY`` / ``ALL_SINGLE_TEAM``：
  全体目标，但每个目标独立执行一次效果判定（映射到引擎的 FIXED_ALL_*）；
- ``SINGLE_<HIGHEST|LOWEST>_<属性>_<ENEMY|ALLY|TEAM>``：
  按属性 / 战斗属性之和 / 兵力 / 入战兵种适性选择单体目标；
- 并列最优时随机选择（需要单体目标时）。

本模块刻意只依赖标准库，方便 ``config.py`` 在导入引擎前做目标名校验。
运行时选择只读取 ``BattleContext`` / ``UnitRuntime`` 的公开属性与框架写入
``context.metadata`` 的属性表。
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from sgs_v2.battle_core.context import BattleContext
    from sgs_v2.battle_core.unit import UnitRuntime


UNIT_STATS_KEY = "arena_unit_stats"
UNIT_APTITUDES_KEY = "arena_unit_aptitudes"

TARGET_SIDES = ("ENEMY", "ALLY", "TEAM")
TARGET_ORDERS = ("HIGHEST", "LOWEST")
SPECIAL_ACTION_TARGETS = (
    "TRIGGER_TARGET",
    "TRIGGER_COUNTERPART",
    "SINGLE_ENEMY_SPEED_BELOW_SELF",
    "ALL_ENEMIES_SPEED_BELOW_SELF",
    "SINGLE_ALLY_PRIORITY_COMMANDER",
    "SINGLE_ALLY_PRIORITY_NOT_COMMANDER",
    "SINGLE_ENEMY_COMMANDER",
    # v4.92：处于控制状态的敌军（梦·燕人咆哮偶数段；state 动作专用，
    # 执行器类内解析）。
    "CONTROLLED_ENEMIES",
)
TARGET_CRITERIA = (
    "ATTACK",
    "BUFF_COUNT",
    "DEFENSE",
    "SPEED",
    "INTELLIGENCE",
    "CHARISMA",
    "POLITICS",
    "COMBAT_TOTAL",
    "TROOPS",
    "LOST_TROOPS",
    "APTITUDE",
)

_ALL_SINGLE_ALIASES = {
    "ALL_SINGLE_ENEMY": "ALL_SINGLE_ENEMY",
    "ALL_SINGLE_ENEMIES": "ALL_SINGLE_ENEMY",
    "ALL_SINGLE_ALLY": "ALL_SINGLE_ALLY",
    "ALL_SINGLE_ALLIES": "ALL_SINGLE_ALLY",
    "ALL_SINGLE_TEAM": "ALL_SINGLE_TEAM",
    "ALL_SINGLE_ARMY": "ALL_SINGLE_TEAM",
    "ALL_SINGLE_FRIENDLY": "ALL_SINGLE_ALLY",
}

_ALL_SINGLE_ENGINE_MODES = {
    "ALL_SINGLE_ENEMY": "FIXED_ALL_ENEMIES",
    "ALL_SINGLE_ALLY": "FIXED_ALL_ALLIES",
    "ALL_SINGLE_TEAM": "FIXED_ALL_TEAM",
}

_SINGLE_TARGET_PATTERN = re.compile(
    r"^SINGLE_(HIGHEST|LOWEST)_(" + "|".join(TARGET_CRITERIA) + r")_("
    + "|".join(TARGET_SIDES)
    + r")$"
)

# 常见英文别名，便于手写配置（例如 FORCE=武力、COMMAND=统率）。
_CRITERION_ALIASES = {
    "FORCE": "ATTACK",
    "COMMAND": "DEFENSE",
    "LEADERSHIP": "DEFENSE",
    "INT": "INTELLIGENCE",
    "CHR": "CHARISMA",
    "CHARM": "CHARISMA",
    "POL": "POLITICS",
    "POLITIC": "POLITICS",
    "SUM": "COMBAT_TOTAL",
    "POWER": "COMBAT_TOTAL",
    "COMBAT_POWER": "COMBAT_TOTAL",
    "SOLDIERS": "TROOPS",
    "TROOP": "TROOPS",
    "LOSS": "LOST_TROOPS",
    "TROOP_LOSS": "LOST_TROOPS",
    "ADAPTABILITY": "APTITUDE",
}
_SIDE_ALIASES = {
    "ENEMY": "ENEMY",
    "ENEMIES": "ENEMY",
    "ALLY": "ALLY",
    "ALLIES": "ALLY",
    "TEAM": "TEAM",
    "ARMY": "TEAM",
    "FRIENDLY": "ALLY",
}


def _canonical_single_target(value: str) -> str:
    if not value.startswith("SINGLE_"):
        return value
    order, separator, remainder = value[len("SINGLE_"):].partition("_")
    if not separator or order not in TARGET_ORDERS:
        return value
    criterion, separator, side = remainder.rpartition("_")
    if not separator:
        return value
    canonical_criterion = _CRITERION_ALIASES.get(criterion, criterion)
    canonical_side = _SIDE_ALIASES.get(side, side)
    if (
        canonical_criterion not in TARGET_CRITERIA
        or canonical_side not in TARGET_SIDES
    ):
        return value
    return f"SINGLE_{order}_{canonical_criterion}_{canonical_side}"

ARENA_TARGET_MODE_NAMES = (
    *_ALL_SINGLE_ALIASES,
    *(
        f"SINGLE_{order}_{criterion}_{side}"
        for order in TARGET_ORDERS
        for criterion in TARGET_CRITERIA
        for side in TARGET_SIDES
    ),
    *SPECIAL_ACTION_TARGETS,
)


@dataclass(frozen=True, slots=True)
class ArenaTargetSpec:
    """框架扩展目标模式的运行态描述。"""

    name: str
    scope: str  # ALL / SINGLE
    side: str  # ENEMY / ALLY / TEAM
    criterion: str | None = None
    order: str | None = None

    @property
    def selects_all(self) -> bool:
        return self.scope == "ALL"


def normalize_target_name(name: str) -> str:
    value = str(name).strip().upper()
    return _ALL_SINGLE_ALIASES.get(value, value)


def canonical_target_name(name: str) -> str:
    """统一大小写、全体别名和单体属性/范围别名。"""

    return _canonical_single_target(normalize_target_name(name))


def parse_arena_target(name: str) -> ArenaTargetSpec | None:
    """返回框架扩展目标；不是扩展目标时返回 None。"""

    normalized = canonical_target_name(name)
    if normalized == "SINGLE_ENEMY_COMMANDER":
        # 敌军主将：以“是否主将”为排序键（唯一 1 分），HIGHEST 选中主将。
        return ArenaTargetSpec(
            name=normalized,
            scope="SINGLE",
            side="ENEMY",
            criterion="ENEMY_COMMANDER",
            order="HIGHEST",
        )
    if normalized in _ALL_SINGLE_ENGINE_MODES:
        return ArenaTargetSpec(
            name=normalized,
            scope="ALL",
            side=normalized.removeprefix("ALL_SINGLE_"),
        )
    match = _SINGLE_TARGET_PATTERN.match(normalized)
    if match is None:
        return None
    order, criterion, side = match.groups()
    return ArenaTargetSpec(
        name=normalized,
        scope="SINGLE",
        side=side,
        criterion=criterion,
        order=order,
    )


def is_known_arena_target_mode(name: str) -> bool:
    return canonical_target_name(name) in SPECIAL_ACTION_TARGETS or (
        parse_arena_target(name) is not None
    )


def engine_mode_name_for(name: str) -> str:
    """把框架目标名转换成引擎可接受的 ``SkillTargetMode`` 名称。

    动态单体目标使用 ``SINGLE_RANDOM_ENEMY`` 作为占位；实际目标由框架先选出，
    再以 ``inherited_target_ids`` 传给引擎解析器。全体独立判定直接映射到
    引擎已有的 FIXED_ALL_*。
    """

    normalized = canonical_target_name(name)
    if normalized in _ALL_SINGLE_ENGINE_MODES:
        return _ALL_SINGLE_ENGINE_MODES[normalized]
    if parse_arena_target(normalized) is not None:
        return "SINGLE_RANDOM_ENEMY"
    if normalized in SPECIAL_ACTION_TARGETS and normalized != "TRIGGER_TARGET":
        # 特殊目标（速度低于自身/敌军主将等）：动态选出后继承目标。
        return "SINGLE_RANDOM_ENEMY"
    return normalized

def _alive(unit: "UnitRuntime") -> bool:
    return bool(unit.is_alive)


def _candidates(
    context: "BattleContext", actor: "UnitRuntime", side: str
) -> list["UnitRuntime"]:
    if side == "ENEMY":
        units = [
            unit
            for unit in context.units.values()
            if unit.team_id != actor.team_id and _alive(unit)
        ]
    elif side == "ALLY":
        units = [
            unit
            for unit in context.units.values()
            if unit.team_id == actor.team_id
            and unit.unit_id != actor.unit_id
            and _alive(unit)
        ]
    elif side == "TEAM":
        units = [
            unit
            for unit in context.units.values()
            if unit.team_id == actor.team_id and _alive(unit)
        ]
    else:
        raise ValueError(f"unknown target side: {side}")

    return sorted(
        units,
        key=lambda unit: (
            unit.team_id,
            int(unit.lineup_position) if unit.lineup_position is not None else 9,
            unit.unit_id,
        ),
    )


def _numeric_attr(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    return float(value)


def _unit_stats(context: "BattleContext", unit: "UnitRuntime") -> dict:
    table = context.metadata.get(UNIT_STATS_KEY) or {}
    return table.get(unit.unit_id) or {}


def _aptitude_rank(context: "BattleContext", unit: "UnitRuntime") -> int:
    ranks = {"S": 4, "A": 3, "B": 2, "C": 1}
    table = context.metadata.get(UNIT_APTITUDES_KEY) or {}
    entry = table.get(unit.unit_id) or {}
    grades = entry.get("grades") or {}

    own_troop = entry.get("troop_type")
    if own_troop is None and getattr(unit, "troop_type", None) is not None:
        own_troop = unit.troop_type.value

    grade = grades.get(own_troop)
    if grade is None:
        grade = entry.get("default") or getattr(unit, "troop_aptitude", None)
    return ranks.get(str(grade or "").upper(), 0)


def target_metric(
    context: "BattleContext", unit: "UnitRuntime", criterion: str
) -> float:
    # 实时属性口径（2026-11-28）：四维比较用含属性状态的实际值。
    # v5.35（装备阶段返工）：魅力/政治改走「基值 + 生效中的属性状态合计」
    # 拉取口径（收敛到 panel_attributes.live_value），与四维一致。
    from . import panel_attributes

    if criterion == "ATTACK":
        return panel_attributes.live_value(context, unit, "ATTACK")
    if criterion == "DEFENSE":
        return panel_attributes.live_value(context, unit, "DEFENSE")
    if criterion == "SPEED":
        return panel_attributes.live_value(context, unit, "SPEED")
    if criterion == "INTELLIGENCE":
        return panel_attributes.live_value(context, unit, "INTELLIGENCE")
    if criterion == "CHARISMA":
        return panel_attributes.live_value(context, unit, "CHARISMA")
    if criterion == "POLITICS":
        return panel_attributes.live_value(context, unit, "POLITICS")
    if criterion == "COMBAT_TOTAL":
        return sum(
            panel_attributes.live_value(context, unit, key.upper())
            for key in ("attack", "defense", "speed", "intelligence")
        )
    if criterion == "TROOPS":
        return _numeric_attr(unit.troops)
    if criterion == "LOST_TROOPS":
        return max(0.0, float(unit.max_troops) - float(unit.troops))
    if criterion == "APTITUDE":
        return float(_aptitude_rank(context, unit))
    if criterion == "ENEMY_COMMANDER":
        position = getattr(unit, "lineup_position", None)
        return (
            1.0
            if position is not None and position.name == "COMMANDER"
            else 0.0
        )
    if criterion == "BUFF_COUNT":
        # 增益状态数量（含不可驱散的增益；口径与框架 side 分类一致）。
        from .removability import state_side

        return float(
            sum(
                1
                for item in context.states.find(owner_id=unit.unit_id)
                if state_side(item.state_id, item.runtime_params) == "buff"
            )
        )
    raise ValueError(f"unknown target criterion: {criterion}")


def select_targets(
    context: "BattleContext",
    actor: "UnitRuntime",
    spec: ArenaTargetSpec,
) -> list["UnitRuntime"]:
    """按框架目标描述选目标；并列最优时随机选一个。"""

    candidates = _candidates(context, actor, spec.side)
    if not candidates:
        return []
    if spec.scope == "ALL":
        return candidates
    if spec.criterion is None:
        return [context.random.choice(candidates)]

    values = {
        unit.unit_id: target_metric(context, unit, spec.criterion)
        for unit in candidates
    }
    if spec.order == "LOWEST":
        best_value = min(values.values())
    elif spec.order == "HIGHEST":
        best_value = max(values.values())
    else:  # pragma: no cover - 解析阶段已校验
        raise ValueError(f"unknown target order: {spec.order}")

    tied = [
        unit
        for unit in candidates
        if abs(values[unit.unit_id] - best_value) <= 1e-9
    ]
    if len(tied) == 1:
        return tied
    return [context.random.choice(tied)]

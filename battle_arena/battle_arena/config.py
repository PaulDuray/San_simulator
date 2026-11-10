# -*- coding:utf-8 -*-
"""config - 对战配置模型与 JSON 解析。

用户只需要描述"两支队伍 + 武将属性 + 战法"。所有校验都带字段路径，
错误信息直接指向 JSON 中的位置。

支持的技能引用形式：

1. 预设战法（字符串）：当前内置兵种/阵法预设已停用，字符串引用会报错；
   请在配置中直接使用自定义战法对象。
2. 自定义战法（对象）：``{"id": "...", "type": "ACTIVE", ...}``。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .action_specs import (
    AdvantageStateActionSpec,
    AdvantageStateBranchSpec,
    AttributeActionSpec,
    BonusSpec,
    CancelActiveSkillActionSpec,
    CleanseActionSpec,
    ConditionalActionSpec,
    ConditionalBranchSpec,
    CopyStateActionSpec,
    DispelActionSpec,
    GroupActionSpec,
    NormalAttackActionSpec,
    RepeatActionSpec,
    RepeatPerDotTypeActionSpec,
    StealActionSpec,
    TransferActionSpec,
    TriggerConditionsSpec,
    TriggerSpec,
)
from .activation_rules import ARENA_ACTIVATION_STATE_IDS
from .damage_rules import (
    ARENA_FINAL_DOWN_STATE_ID,
    ARENA_FINAL_INCOMING_DOWN_STATE_ID,
    ARENA_FINAL_STATE_IDS,
    ARENA_INCREASE_STATE_IDS,
    ARENA_MODIFIER_STATE_IDS,
    ARENA_REDUCTION_STATE_IDS,
    LEGACY_ARENA_MOD_SPLIT,
)
from .data_store import DATA_DIR, merge_config_with_data
from .targeting import (
    ARENA_TARGET_MODE_NAMES,
    canonical_target_name,
    is_known_arena_target_mode,
)

POSITION_NAMES = ("COMMANDER", "DEPUTY_1", "DEPUTY_2")
TROOP_TYPE_NAMES = ("CAVALRY", "SHIELD", "BOW", "SPEAR", "SIEGE")
TROOP_APTITUDE_NAMES = ("S", "A", "B", "C")

DEFAULT_APTITUDE_RATES = {"S": 1.20, "A": 1.00, "B": 0.85, "C": 0.70}

# 默认克制环：枪克骑由引擎内置在基础伤害公式中，框架补充其余三段与器械。
DEFAULT_TROOP_COUNTERS = (
    ("CAVALRY", "SHIELD"),
    ("SHIELD", "BOW"),
    ("BOW", "SPEAR"),
    ("CAVALRY", "SIEGE"),
    ("SHIELD", "SIEGE"),
    ("BOW", "SIEGE"),
    ("SPEAR", "SIEGE"),
)
SKILL_TYPE_NAMES = ("ACTIVE", "ASSAULT", "PASSIVE", "COMMAND", "TROOP", "FORMATION")
DAMAGE_TYPE_NAMES = ("WEAPON", "STRATEGY")
PREPARATION_NAMES = ("NONE", "REQUIRED")

# 与 sgs_v2.battle_core.skill_definition.SkillTargetMode 保持同名。
LEGACY_TARGET_MODE_NAMES = (
    "SINGLE_RANDOM_ENEMY",
    "SINGLE_DETERMINISTIC_ENEMY",
    "CHOOSE_N_RANDOM_ENEMIES",
    "CHOOSE_N_DETERMINISTIC_ENEMIES",
    "FIXED_ALL_ENEMIES",
    "SINGLE_RANDOM_ALLY",
    "SINGLE_DETERMINISTIC_ALLY",
    "CHOOSE_N_RANDOM_ALLIES",
    "CHOOSE_N_RANDOM_TEAM",
    "CHOOSE_N_DETERMINISTIC_ALLIES",
    "FIXED_ALL_ALLIES",
    "FIXED_ALL_TEAM",
    "TEAM_COMMANDER",
    "TEAM_NON_COMMANDERS",
    "SELF",
)

# 框架扩展目标：全体独立判定 + 按属性/兵力/适性选择单体目标。
TARGET_MODE_NAMES = (*LEGACY_TARGET_MODE_NAMES, *ARENA_TARGET_MODE_NAMES)

# 属性影响（scaling）可读取的数值。
SCALING_ATTRIBUTE_NAMES = (
    "ATTACK",
    "DEFENSE",
    "SPEED",
    "INTELLIGENCE",
    "CHARISMA",
    "POLITICS",
    "COMBAT_TOTAL",
    "HIGHEST_ATTRIBUTE",
    "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
    "SPEED_DIFFERENCE",
    "INTELLIGENCE_DIFFERENCE",
    "TROOPS",
    "LEVEL",
)
_SCALING_ATTRIBUTE_ALIASES = {
    "FORCE": "ATTACK",
    "COMMAND": "DEFENSE",
    "LEADERSHIP": "DEFENSE",
    "INT": "INTELLIGENCE",
    "POL": "POLITICS",
    "POLITIC": "POLITICS",
    "CHR": "CHARISMA",
    "CHARM": "CHARISMA",
    "SUM": "COMBAT_TOTAL",
    "POWER": "COMBAT_TOTAL",
    "SOLDIERS": "TROOPS",
    "HIGHEST": "HIGHEST_ATTRIBUTE",
    "MAX_ATTRIBUTE": "HIGHEST_ATTRIBUTE",
    "HIGHER_ATTACK_INTELLIGENCE": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
    "ATTACK_OR_INTELLIGENCE": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
    "SPEED_GAP": "SPEED_DIFFERENCE",
    "INTELLIGENCE_GAP": "INTELLIGENCE_DIFFERENCE",
    "INT_GAP": "INTELLIGENCE_DIFFERENCE",
}

MAX_GENERALS_PER_TEAM = 3
MAX_SKILLS_PER_GENERAL = 3
MAX_CARRIED_SKILLS = 2


class ConfigError(ValueError):
    """配置不合法时抛出，消息中包含字段路径。"""


def _fail(path: str, message: str) -> None:
    raise ConfigError(f"{path}: {message}")


def _require_mapping(raw: Any, path: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        _fail(path, f"应为 JSON 对象，实际为 {type(raw).__name__}")
    return raw


def _require_list(raw: Any, path: str) -> list[Any]:
    if not isinstance(raw, list):
        _fail(path, f"应为 JSON 数组，实际为 {type(raw).__name__}")
    return raw


def _require_str(raw: Any, path: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        _fail(path, "应为非空字符串")
    return raw.strip()


def _require_int(raw: Any, path: str, *, minimum: int | None = None,
                 maximum: int | None = None) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        _fail(path, f"应为整数，实际为 {type(raw).__name__}")
    if minimum is not None and raw < minimum:
        _fail(path, f"不能小于 {minimum}")
    if maximum is not None and raw > maximum:
        _fail(path, f"不能大于 {maximum}")
    return raw


def _require_number(raw: Any, path: str, *, minimum: float | None = None,
                    maximum: float | None = None) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        _fail(path, f"应为数值，实际为 {type(raw).__name__}")
    value = float(raw)
    if minimum is not None and value < minimum:
        _fail(path, f"不能小于 {minimum}")
    if maximum is not None and value > maximum:
        _fail(path, f"不能大于 {maximum}")
    return value


def _optional_str(raw: Any, path: str) -> str | None:
    if raw is None:
        return None
    return _require_str(raw, path)


def _optional_nonnegative_number(raw: Any, path: str) -> float | None:
    if raw is None:
        return None
    return _require_number(raw, path, minimum=0.0)


def _parse_troop_type(raw: Any, path: str) -> str:
    value = _require_str(raw, path).upper()
    if value not in TROOP_TYPE_NAMES:
        _fail(path, f"必须是 {TROOP_TYPE_NAMES} 之一")
    return value


@dataclass(frozen=True, slots=True)
class AttributeScaling:
    """属性影响：``倍率 = ((属性值 + a) / b) × c``。

    配置了 scaling 时 ``a`` / ``b`` 必填；``b`` 必须大于 0。``c`` 可省略，
    默认 1，且不能为 0。``a`` 可以为负数；如果写成小数，按向上取整
    （``ceil(a)``）参与计算。最终倍率最低为 0。
    """

    attribute: str
    a: float
    b: float
    c: float = 1.0

    def __post_init__(self) -> None:
        for name in ("a", "b", "c"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"scaling.{name} must be numeric")
            if not math.isfinite(float(value)):
                raise ValueError(f"scaling.{name} must be finite")
        a = float(self.a)
        b = float(self.b)
        c = float(self.c)
        if b <= 0:
            raise ValueError("scaling.b must be greater than 0")
        if c == 0:
            raise ValueError("scaling.c cannot be 0")
        # 只对 A 向上取整；B/C 保留原值。
        object.__setattr__(self, "a", float(math.ceil(a)))
        object.__setattr__(self, "b", b)
        object.__setattr__(self, "c", c)

    def factor(self, value: float) -> float:
        ratio = (float(value) + self.a) / self.b
        return max(0.0, ratio * self.c)


@dataclass(frozen=True, slots=True)
class DamageSpec:
    """一次伤害效果：伤害性质 + 系数 + 可选的最终增减伤与目标覆盖。"""

    damage_type: str = "WEAPON"
    coefficient: float = 1.0
    final_rate: float | None = None
    target_mode: str | None = None
    target_count: int | None = None
    scaling: AttributeScaling | None = None
    additive_damage: float = 0.0
    additive_attribute: str | None = None
    additive_ratio: float = 0.0


@dataclass(frozen=True, slots=True)
class StateSpec:
    """一次状态施加效果（可单独指定目标）。"""

    state_id: str
    expires_round: int | None = None
    expires_phase: str | None = None
    continuous_damage_coefficient: float | None = None
    chance: float = 1.0
    chance_cap: float | None = None
    # 每点武将进阶提供的施加概率绝对加成。
    chance_bonus: float | None = None
    rate: float | None = None
    # 每点武将进阶提供的增减伤幅度绝对加成（仅 arena_* 增减伤状态使用）。
    rate_bonus: float | None = None
    # 急救等恢复状态的恢复模型：TREATMENT（治疗公式）/ DAMAGE_RATIO（实际损兵比例）。
    recovery_model: str | None = None
    # 治疗公式的影响属性；只对恢复类状态生效，缺省时按 0 处理。
    attribute: str | None = None
    # 可选：仅对 WEAPON / STRATEGY 中的一种伤害类型生效；None 表示全部。
    damage_type: str | None = None
    removable: bool | None = None
    target_mode: str | None = None
    target_count: int | None = None
    skill_type: str | None = None
    skill_slot: str | None = None
    effect_chance: float | None = None
    effect_chance_cap: float | None = None
    # 每点武将进阶提供的状态自身触发概率绝对加成。
    effect_chance_bonus: float | None = None
    scaling: AttributeScaling | None = None
    chance_scaling: AttributeScaling | None = None
    effect_chance_scaling: AttributeScaling | None = None
    output_scaling: AttributeScaling | None = None
    uses: int | None = None
    rate_scaling: AttributeScaling | None = None
    rate_cap: float | None = None
    max_stacks: int | None = None
    stack_group: str | None = None
    # 施加条件：目标该属性严格低于施放者时才生效（目前用于"摧锋断刃"）。
    target_attribute_below_actor: str | None = None
    # 施加条件：仅对名单中的武将名生效（如太平道法的黄巾副将名单）。
    target_names: tuple = ()
    # 叠加方式：refresh（刷新，默认）/ accumulate（单实例累加 rate）/ instance（每层独立实例）
    stack_mode: str = "refresh"
    # 预备形态：true 时实际施加 "{state_id}_prepared"（如 flood_prepared），
    # 在 convert_round 回合的持有者行动开始时转换为正式状态并继承冻结参数。
    prepared: bool = False
    convert_round: int | None = None
    priority: str = "NORMAL"
    loss_conditions: tuple = ()
    # 仅 ``actions`` 中的 state 动作支持；施加概率的逐目标条件加成。
    bonus: tuple[BonusSpec, ...] = ()

    def chance_scaling_rule(self) -> AttributeScaling | None:
        return self.chance_scaling or self.scaling

    def effect_chance_scaling_rule(self) -> AttributeScaling | None:
        return self.effect_chance_scaling or self.scaling

    def output_scaling_rule(self) -> AttributeScaling | None:
        return self.output_scaling or self.scaling


# 这些状态在引擎里有独立的“触发时生效概率”参数；effect_chance 会写入原生字段。
# 其它状态使用框架统一的状态生效闸门。
STATE_EFFECT_CHANCE_FIELDS = {
    "disarm": "block_probability",
    "evasion": "probability",
    "first_aid": "probability",
    "recuperation": "probability",
    "critical": "chance",
    "strategy_critical": "chance",
}


@dataclass(frozen=True, slots=True)
class RecoverySpec:
    """一次治疗段（可单独指定目标）。

    ``amount`` 是固定请求量；``rate`` + ``attribute`` 表示按治疗率公式动态计算。
    """

    amount: int = 0
    target_mode: str | None = None
    target_count: int | None = None
    rate: float | None = None
    attribute: str | None = None
    source_troops: str = "CASTER"


@dataclass(frozen=True, slots=True)
class EffectRef:
    """指向效果列表中的一项，用于保留 ``effects`` 的声明顺序。"""

    kind: str
    index: int


def _default_effect_refs(damages, states, recoveries) -> tuple[EffectRef, ...]:
    refs = [EffectRef("damage", i) for i in range(len(damages))]
    refs.extend(EffectRef("state", i) for i in range(len(states)))
    refs.extend(EffectRef("recovery", i) for i in range(len(recoveries)))
    return tuple(refs)


@dataclass(frozen=True, slots=True)
class DispelSpec:
    """驱散：只作用于增益（buff）。``max`` 为每个目标最多移除数量。"""

    max: int | None = None


@dataclass(frozen=True, slots=True)
class CleanseSpec:
    """净化：只作用于减益（debuff）。``max`` 为每个目标最多移除数量。"""

    max: int | None = None


@dataclass(frozen=True, slots=True)
class EffectBlock:
    """一段可独立结算的效果集合（用于准备战法的第一段）。"""

    target_mode: str | None = None
    target_count: int | None = None
    damages: tuple[DamageSpec, ...] = ()
    states: tuple[StateSpec, ...] = ()
    recoveries: tuple[RecoverySpec, ...] = ()
    dispel: DispelSpec | None = None
    cleanse: CleanseSpec | None = None
    # 战法内部转换：只结束"同一战法、同一施法者"施加的前置形态（不受移除规则限制）。
    transition_states: tuple[str, ...] = ()
    effect_order: tuple[EffectRef, ...] = ()

    @property
    def own_states(self) -> tuple[str, ...]:
        """旧字段名兼容（语义为"转换"，见 transition_states）。"""

        return self.transition_states

    @property
    def remove_states(self) -> tuple[str, ...]:
        """更旧的字段名兼容（语义为"转换"，见 transition_states）。"""

        return self.transition_states

    @property
    def has_effects(self) -> bool:
        return bool(
            self.damages
            or self.states
            or self.recoveries
            or self.dispel is not None
            or self.cleanse is not None
            or self.transition_states
        )

    def iter_effect_refs(self) -> tuple[EffectRef, ...]:
        if self.effect_order:
            return self.effect_order
        return _default_effect_refs(self.damages, self.states, self.recoveries)


@dataclass(frozen=True, slots=True)
class SkillSpec:
    """武将携带的一个战法声明。"""

    skill_id: str
    skill_type: str | None = None
    name: str | None = None
    # TROOP 专用：必须声明基础兵种与特殊兵种身份。
    required_troop_type: str | None = None
    special_troop_id: str | None = None
    # FORMATION 专用：必须声明适用兵种列表。
    applicable_troop_types: tuple[str, ...] = ()
    activation_rate: float | None = None
    # 每点武将进阶提供的发动率绝对加成。
    activation_bonus: float | None = None
    target_mode: str | None = None
    target_count: int | None = None
    preparation: str = "NONE"
    prepare_effects: EffectBlock | None = None
    damages: tuple[DamageSpec, ...] = ()
    states: tuple[StateSpec, ...] = ()
    recoveries: tuple[RecoverySpec, ...] = ()
    dispel: DispelSpec | None = None
    cleanse: CleanseSpec | None = None
    # 战法内部转换：只结束"同一战法、同一施法者"施加的前置形态（不受移除规则限制）。
    transition_states: tuple[str, ...] = ()
    effect_order: tuple[EffectRef, ...] = ()
    level: int = 10
    actions: tuple[object, ...] = ()
    triggers: tuple[TriggerSpec, ...] = ()
    cooldown_rounds: int = 0

    @property
    def own_states(self) -> tuple[str, ...]:
        """旧字段名兼容（语义为"转换"，见 transition_states）。"""

        return self.transition_states

    @property
    def remove_states(self) -> tuple[str, ...]:
        """更旧的字段名兼容（语义为"转换"，见 transition_states）。"""

        return self.transition_states

    def iter_effect_refs(self) -> tuple[EffectRef, ...]:
        if self.effect_order:
            return self.effect_order
        return _default_effect_refs(self.damages, self.states, self.recoveries)

    @property
    def display_name(self) -> str:
        return self.name or self.skill_id


@dataclass(frozen=True, slots=True)
class GeneralConfig:
    """武将在配置中的静态描述。

    战法槽固定三个：``inherent_skill``（自带战法，槽位 0，一名武将只有一个）
    与 ``carried_skills``（携带战法，槽位 1/2，最多两个）。
    """

    name: str
    position: str
    troops: int
    attack: float
    defense: float
    speed: float
    intelligence: float | None = None
    charisma: float | None = None
    politics: float | None = None
    level: int = 50
    morale: int = 100
    troop_type: str | None = None
    troop_aptitude: str | None = None
    aptitudes: dict[str, str] = field(default_factory=dict)
    command_cost: int | None = None
    faction: str | None = None
    inherent_skill: SkillSpec | None = None
    carried_skills: tuple[SkillSpec, ...] = field(default_factory=tuple)
    star: int = 5
    advancement: int = 0
    allocated_attributes: dict[str, float] = field(default_factory=dict)
    # “仙人”：是 → 战前准备（按兵种适性调整属性后）全属性 ×1.3。
    immortal: bool = False

    @property
    def skills(self) -> tuple[SkillSpec, ...]:
        """按槽位顺序返回全部战法：自带战法在前，携带战法随后。"""

        if self.inherent_skill is None:
            return tuple(self.carried_skills)
        return (self.inherent_skill, *self.carried_skills)

    def slot_skills(self) -> tuple[tuple[int, SkillSpec], ...]:
        """返回 ``(槽位序号, 战法)``；0=自带，1/2=携带战法。

        未配置自带战法时，携带战法仍固定占用 1/2 槽，0 槽留空。
        """

        rows: list[tuple[int, SkillSpec]] = []
        if self.inherent_skill is not None:
            rows.append((0, self.inherent_skill))
        rows.extend(
            (1 + offset, spec) for offset, spec in enumerate(self.carried_skills)
        )
        return tuple(rows)


@dataclass(frozen=True, slots=True)
class BondConfig:
    """缘分/羁绊：满足成员条件时给予固定属性加成与可选状态（框架级）。"""

    bond_id: str
    members: tuple[str, ...]
    attack: float = 0.0
    defense: float = 0.0
    speed: float = 0.0
    intelligence: float = 0.0
    apply_states: tuple[StateSpec, ...] = ()


@dataclass(frozen=True, slots=True)
class TeamConfig:
    """一支队伍（1-3 名武将，有且仅有一名主将）。"""

    team_id: str
    generals: tuple[GeneralConfig, ...]


@dataclass(frozen=True, slots=True)
class BattleConfig:
    """一场对战配置。"""

    teams: tuple[TeamConfig, ...]
    max_rounds: int = 8
    battle_id: str = "arena-battle"
    bonds: tuple[BondConfig, ...] = ()
    max_command_cost: int | None = None
    aptitude_rates: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_APTITUDE_RATES)
    )
    troop_counters: tuple[tuple[str, str], ...] = DEFAULT_TROOP_COUNTERS
    counter_rate: float = 0.12

    def team(self, team_id: str) -> TeamConfig:
        for team in self.teams:
            if team.team_id == team_id:
                return team
        raise KeyError(f"unknown team: {team_id}")

    @property
    def all_generals(self) -> tuple[GeneralConfig, ...]:
        return tuple(g for team in self.teams for g in team.generals)


def parse_attribute_scaling(raw: Any, path: str) -> AttributeScaling | None:
    if raw is None:
        return None
    mapping = _require_mapping(raw, path)
    # 参数名兼容大小写：A/a、B/b、C/c 均可。
    normalized = {str(key).lower(): value for key, value in mapping.items()}
    legacy = [
        key
        for key in ("coefficient", "reference", "baseline", "base")
        if key in normalized
    ]
    if legacy:
        _fail(
            path,
            "旧字段 "
            f"{'/'.join(legacy)} 已废弃；请改用 a/b/c "
            "（倍率 = ((属性 + a) / b) × c）",
        )
    attribute = _require_str(
        normalized.get("attribute", normalized.get("stat")), f"{path}.attribute"
    ).upper()
    attribute = _SCALING_ATTRIBUTE_ALIASES.get(attribute, attribute)
    if attribute not in SCALING_ATTRIBUTE_NAMES:
        _fail(
            f"{path}.attribute",
            f"必须是 {SCALING_ATTRIBUTE_NAMES} 之一",
        )
    if "a" not in normalized:
        _fail(f"{path}.a", "必填（倍率 = ((属性 + a) / b) × c）")
    a = _require_number(normalized["a"], f"{path}.a")
    if "b" not in normalized:
        _fail(f"{path}.b", "必填（倍率 = ((属性 + a) / b) × c）")
    b = _require_number(normalized["b"], f"{path}.b")
    c = _require_number(normalized.get("c", 1.0), f"{path}.c")
    if b <= 0:
        _fail(f"{path}.b", "必须大于 0")
    if c == 0:
        _fail(f"{path}.c", "不能为 0")
    for name, value in (("a", a), ("b", b), ("c", c)):
        if not math.isfinite(value):
            _fail(f"{path}.{name}", "必须为有限数值")
    return AttributeScaling(
        attribute=attribute,
        a=a,
        b=b,
        c=c,
    )


def _apply_default_scaling(
    damages: list[DamageSpec],
    states: list[StateSpec],
    scaling: AttributeScaling | None,
) -> tuple[list[DamageSpec], list[StateSpec]]:
    """把战法级 scaling 填到未单独声明 scaling 的伤害/状态上。"""

    if scaling is None:
        return damages, states
    return (
        [
            spec if spec.scaling is not None else replace(spec, scaling=scaling)
            for spec in damages
        ],
        [
            spec if spec.scaling is not None else replace(spec, scaling=scaling)
            for spec in states
        ],
    )


def parse_damage_spec(raw: Any, path: str) -> DamageSpec:
    mapping = _require_mapping(raw, path)
    damage_type = _require_str(mapping.get("type", "WEAPON"), f"{path}.type").upper()
    if damage_type not in DAMAGE_TYPE_NAMES:
        _fail(f"{path}.type", f"必须是 {DAMAGE_TYPE_NAMES} 之一")
    coefficient = _require_number(
        mapping.get("coefficient", 1.0), f"{path}.coefficient", minimum=0.0
    )
    final_rate = mapping.get("final_rate")
    if final_rate is not None:
        final_rate = _require_number(
            final_rate, f"{path}.final_rate", minimum=-0.99
        )
    target_mode, target_count = _parse_target_fields(mapping, path)
    additive_damage = _require_number(
        mapping.get("additive_damage", 0.0),
        f"{path}.additive_damage",
        minimum=0.0,
    )
    additive_attribute = _optional_str(
        mapping.get("additive_attribute"), f"{path}.additive_attribute"
    )
    additive_ratio = _require_number(
        mapping.get("additive_ratio", 0.0),
        f"{path}.additive_ratio",
        minimum=0.0,
    )
    if additive_attribute is not None:
        additive_attribute = additive_attribute.upper()
        additive_attribute = _SCALING_ATTRIBUTE_ALIASES.get(
            additive_attribute, additive_attribute
        )
        if additive_attribute not in SCALING_ATTRIBUTE_NAMES:
            _fail(
                f"{path}.additive_attribute",
                f"必须是 {SCALING_ATTRIBUTE_NAMES} 之一",
            )
    return DamageSpec(
        damage_type=damage_type,
        coefficient=coefficient,
        final_rate=final_rate,
        target_mode=target_mode,
        target_count=target_count,
        scaling=parse_attribute_scaling(
            mapping.get("scaling"), f"{path}.scaling"
        ),
        additive_damage=additive_damage,
        additive_attribute=additive_attribute,
        additive_ratio=additive_ratio,
    )


def _normalize_arena_state(
    state_id: str, rate: float | None, path: str
) -> tuple[str, float | None]:
    """把旧式有符号 ``arena_*_mod`` 映射到方向明确的状态。"""

    split = LEGACY_ARENA_MOD_SPLIT.get(state_id)
    if split is not None:
        if rate is None:
            _fail(
                f"{path}.rate",
                "旧式增减伤状态（arena_outgoing_mod / arena_incoming_mod / "
                "arena_final_mod）必须提供 rate",
            )
        up_id, down_id = split
        if rate > 0:
            return up_id, rate
        if rate < 0:
            return down_id, -rate
        return up_id, 0.0

    if state_id in ARENA_FINAL_STATE_IDS:
        if rate is None:
            _fail(f"{path}.rate", f"状态 {state_id} 必须提供 rate")
        rate = abs(rate)
        if (
            state_id in (ARENA_FINAL_DOWN_STATE_ID, ARENA_FINAL_INCOMING_DOWN_STATE_ID)
            and rate > 0.99
        ):
            _fail(f"{path}.rate", "最终受到伤害减少幅度不能大于 0.99")
        return state_id, rate

    if state_id in ARENA_INCREASE_STATE_IDS or state_id in ARENA_REDUCTION_STATE_IDS:
        if rate is None:
            _fail(f"{path}.rate", f"状态 {state_id} 必须提供 rate（正数幅度）")
        if rate < 0:
            _fail(
                f"{path}.rate",
                "增减方向由 state_id 决定，rate 必须是 >= 0 的幅度"
                "（增加用 *_up，降低用 *_down）",
            )
        if state_id in ARENA_REDUCTION_STATE_IDS and rate > 0.99:
            _fail(f"{path}.rate", "伤害降低幅度不能大于 0.99")

    return state_id, rate


_ACTIVATION_SKILL_TYPES = frozenset({"ACTIVE", "ASSAULT", "ALL"})
_SKILL_SLOT_NAMES = ("INHERENT", "LEARNED_1", "LEARNED_2")


def _parse_activation_scope(
    state_id: str, mapping: dict[str, Any], path: str
) -> tuple[str | None, str | None]:
    """解析发动率状态的 skill_type / skill_slot 过滤条件。"""

    skill_type = mapping.get("skill_type")
    if skill_type is not None:
        skill_type = _require_str(skill_type, f"{path}.skill_type").upper()
        if skill_type not in _ACTIVATION_SKILL_TYPES:
            _fail(
                f"{path}.skill_type",
                "必须是 ACTIVE / ASSAULT / ALL 之一",
            )

    raw_slot = mapping.get("skill_slot")
    skill_slot = None
    if raw_slot is not None:
        if isinstance(raw_slot, bool):
            _fail(f"{path}.skill_slot", "应为 INHERENT / LEARNED_1 / LEARNED_2 或 0/1/2")
        if isinstance(raw_slot, int):
            if raw_slot < 0 or raw_slot >= len(_SKILL_SLOT_NAMES):
                _fail(f"{path}.skill_slot", "必须是 0/1/2")
            skill_slot = _SKILL_SLOT_NAMES[raw_slot]
        elif isinstance(raw_slot, str):
            name = raw_slot.strip().upper()
            if name in {"0", "1", "2"}:
                name = _SKILL_SLOT_NAMES[int(name)]
            if name not in _SKILL_SLOT_NAMES:
                _fail(
                    f"{path}.skill_slot",
                    "必须是 INHERENT / LEARNED_1 / LEARNED_2 或 0/1/2",
                )
            skill_slot = name
        else:
            _fail(f"{path}.skill_slot", "应为字符串或整数")

    if (
        skill_type is not None or skill_slot is not None
    ) and state_id not in ARENA_ACTIVATION_STATE_IDS:
        _fail(
            f"{path}.skill_type",
            "只有 arena_activation_up / arena_activation_down 支持 "
            "skill_type / skill_slot",
        )

    return skill_type, skill_slot


def _validate_activation_rate(
    state_id: str, rate: float | None, path: str
) -> None:
    if state_id not in ARENA_ACTIVATION_STATE_IDS:
        return
    if rate is None:
        _fail(f"{path}.rate", "技能发动率状态必须提供 rate（0.1 = 10 个百分点）")
    if rate < 0:
        _fail(
            f"{path}.rate",
            "发动率方向由 state_id 决定，rate 必须是 >= 0 的幅度"
            "（增加用 arena_activation_up，降低用 arena_activation_down）",
        )
    if rate > 1.0:
        _fail(f"{path}.rate", "发动率变化幅度不能大于 1.0")


def _parse_effect_chance(
    state_id: str, mapping: dict[str, Any], path: str
) -> float | None:
    raw = mapping.get("effect_chance")
    if raw is None:
        return None
    return _require_number(
        raw, f"{path}.effect_chance", minimum=0.0, maximum=1.0
    )


def _parse_state_priority(value: Any, path: str) -> str:
    from sgs_v2.battle_core.state_ordering import StatePriority

    try:
        return StatePriority.parse(value).name
    except (TypeError, ValueError) as exc:
        _fail(f"{path}.priority", str(exc))
        raise


def _parse_loss_conditions(value: Any, path: str) -> tuple:
    from sgs_v2.battle_core.state_loss import StateLossCondition, StateLossKind

    if value is None:
        return ()
    if not isinstance(value, list):
        _fail(f"{path}.loss_conditions", "应为数组")
    conditions = []
    for index, raw in enumerate(value):
        item_path = f"{path}.loss_conditions[{index}]"
        mapping = _require_mapping(raw, item_path)
        kind = _require_str(mapping.get("kind"), f"{item_path}.kind").upper()
        try:
            loss_kind = StateLossKind(kind)
        except ValueError:
            _fail(
                f"{item_path}.kind",
                "必须是 HOLDER_TROOPS_BELOW / ROUND_START",
            )
        try:
            if loss_kind is StateLossKind.HOLDER_TROOPS_BELOW:
                ratio = _require_number(
                    mapping.get("ratio"),
                    f"{item_path}.ratio",
                    minimum=0.0,
                    maximum=1.0,
                )
                conditions.append(StateLossCondition.holder_troops_below(ratio))
            else:
                round_no = _require_int(
                    mapping.get("round_no"),
                    f"{item_path}.round_no",
                    minimum=1,
                )
                conditions.append(StateLossCondition.round_start(round_no))
        except (TypeError, ValueError) as exc:
            _fail(item_path, str(exc))
    return tuple(conditions)


def _parse_state_bonus(
    raw: Any, path: str, state_id: str
) -> tuple[BonusSpec, ...]:
    """解析 state 动作的 ``bonus`` 对象数组。

    刻意不支持字符串简写：每条 bonus 都必须是带 ``source`` / ``amount``
    的对象，避免把“进阶数”“目标状态”等不同口径混在一个字符串里。

    兼容说明：旧配置曾在 critical / strategy_critical 上写数值 ``bonus``，
    该字段过去不会进入 StateSpec；这里继续接受数值以免破坏旧配置，但它不是
    新的条件 bonus 数组。
    """

    if raw is None:
        return ()
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if state_id in ("critical", "strategy_critical"):
            return ()
        _fail(
            f"{path}.bonus",
            "必须是对象数组；数值 bonus 只兼容 critical / strategy_critical",
        )
    if not isinstance(raw, list):
        _fail(
            f"{path}.bonus",
            "必须是对象数组；不支持字符串简写，例如 "
            "{\"source\": \"ADVANCEMENT\", \"amount\": 0.02}",
        )
    bonuses: list[BonusSpec] = []
    for index, item in enumerate(raw):
        item_path = f"{path}.bonus[{index}]"
        if not isinstance(item, dict):
            _fail(
                item_path,
                "必须是对象；不支持字符串简写，例如 "
                "{\"source\": \"ADVANCEMENT\", \"amount\": 0.02}",
            )
        mapping = _require_mapping(item, item_path)
        source = _require_str(
            mapping.get("source"), f"{item_path}.source"
        ).upper()
        if source == "STAR":
            _fail(
                f"{item_path}.source",
                "STAR 不是兼容别名；进阶数请写 ADVANCEMENT",
            )
        if source not in ("ADVANCEMENT", "TARGET_STATE"):
            _fail(
                f"{item_path}.source",
                "必须是 ADVANCEMENT / TARGET_STATE",
            )
        amount = _require_number(
            mapping.get("amount"), f"{item_path}.amount", minimum=0.0
        )

        state_id = mapping.get("state_id")
        if state_id is not None:
            state_id = _require_str(
                state_id, f"{item_path}.state_id"
            ).lower()
        if source == "TARGET_STATE":
            if state_id is None:
                _fail(
                    f"{item_path}.state_id",
                    "TARGET_STATE 必须提供被检查目标的状态 ID",
                )
        elif state_id is not None:
            _fail(
                f"{item_path}.state_id",
                "只有 TARGET_STATE 支持 state_id；进阶加成请使用 ADVANCEMENT",
            )

        required_position = _optional_str(
            mapping.get("required_owner_position"),
            f"{item_path}.required_owner_position",
        )
        if required_position is not None:
            required_position = required_position.upper()
            if required_position not in (
                *POSITION_NAMES,
                "NOT_COMMANDER",
            ):
                _fail(
                    f"{item_path}.required_owner_position",
                    "必须是 COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2",
                )

        stack_mode = str(
            mapping.get("stack_mode") or "ONCE"
        ).strip().upper()
        if stack_mode not in ("ONCE", "PER_STACK"):
            _fail(
                f"{item_path}.stack_mode",
                "必须是 ONCE / PER_STACK",
            )
        if source != "TARGET_STATE" and stack_mode != "ONCE":
            _fail(
                f"{item_path}.stack_mode",
                "只有 TARGET_STATE 支持 PER_STACK",
            )

        bonuses.append(
            BonusSpec(
                source=source,
                amount=amount,
                state_id=state_id,
                required_owner_position=required_position,
                stack_mode=stack_mode,
            )
        )
    return tuple(bonuses)


# 支持 prepared 预备形态的状态（战前施加，指定回合行动开始时转换）。
_PREPARED_CAPABLE_STATE_IDS = frozenset(
    {"burn", "flood", "poison", "rout", "sandstorm", "rebellion", "recuperation"}
)


def parse_state_spec(raw: Any, path: str) -> StateSpec:
    mapping = _require_mapping(raw, path)
    # duration / duration_phase 是 actions 风格的字段名；apply_states 里
    # 也接受（与 actions 解析保持一致），统一换成回合锚点。
    if "duration" in mapping and "expires_round" not in mapping:
        mapping = dict(mapping)
        mapping["expires_round"] = mapping.pop("duration")
    if "duration_phase" in mapping and "expires_phase" not in mapping:
        mapping = dict(mapping)
        mapping["expires_phase"] = mapping.pop("duration_phase")
    state_id = _require_str(mapping.get("state_id"), f"{path}.state_id").lower()
    expires_round = mapping.get("expires_round")
    if expires_round is not None:
        expires_round = _require_int(expires_round, f"{path}.expires_round", minimum=1)
    expires_phase = _optional_str(mapping.get("expires_phase"), f"{path}.expires_phase")
    coefficient = mapping.get("continuous_damage_coefficient")
    if coefficient is not None:
        coefficient = _require_number(
            coefficient, f"{path}.continuous_damage_coefficient", minimum=0.0
        )
    chance = _require_number(
        mapping.get("chance", 1.0), f"{path}.chance", minimum=0.0, maximum=1.0
    )
    chance_cap = mapping.get("chance_cap")
    if chance_cap is not None:
        chance_cap = _require_number(
            chance_cap,
            f"{path}.chance_cap",
            minimum=0.0,
            maximum=1.0,
        )
    chance_bonus = _optional_nonnegative_number(
        mapping.get("chance_bonus"), f"{path}.chance_bonus"
    )
    effect_chance_bonus = _optional_nonnegative_number(
        mapping.get("effect_chance_bonus"), f"{path}.effect_chance_bonus"
    )
    rate_bonus = _optional_nonnegative_number(
        mapping.get("rate_bonus"), f"{path}.rate_bonus"
    )
    rate = mapping.get("rate")
    if rate is not None:
        rate = _require_number(rate, f"{path}.rate", minimum=-0.99)
    recovery_model = _optional_str(
        mapping.get("recovery_model"), f"{path}.recovery_model"
    )
    if recovery_model is not None:
        recovery_model = recovery_model.upper()
        if recovery_model not in (
            "TREATMENT",
            "TREATMENT_AMOUNT",
            "DAMAGE_RATIO",
            "TRIGGER_DAMAGE_RATIO",
        ):
            _fail(
                f"{path}.recovery_model",
                "必须是 TREATMENT / DAMAGE_RATIO 之一",
            )
        if state_id not in ("first_aid", "recuperation"):
            _fail(
                f"{path}.recovery_model",
                "只有 first_aid / recuperation 支持 recovery_model",
            )
        if state_id == "recuperation" and recovery_model in (
            "DAMAGE_RATIO",
            "TRIGGER_DAMAGE_RATIO",
        ):
            _fail(
                f"{path}.recovery_model",
                "recuperation 只支持 TREATMENT 治疗公式",
            )
    attribute = _optional_str(mapping.get("attribute"), f"{path}.attribute")
    if attribute is not None:
        attribute = attribute.upper()
        attribute = _SCALING_ATTRIBUTE_ALIASES.get(attribute, attribute)
        if attribute not in SCALING_ATTRIBUTE_NAMES[:6]:
            _fail(
                f"{path}.attribute",
                "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE / CHARISMA / POLITICS",
            )
    removable = mapping.get("removable")
    if removable is not None and not isinstance(removable, bool):
        _fail(f"{path}.removable", "应为 true/false")
    state_id, rate = _normalize_arena_state(state_id, rate, path)
    _validate_activation_rate(state_id, rate, path)
    damage_type = mapping.get("damage_type")
    if damage_type is not None:
        damage_type = _require_str(damage_type, f"{path}.damage_type").upper()
        if damage_type not in DAMAGE_TYPE_NAMES:
            _fail(
                f"{path}.damage_type",
                f"必须是 {DAMAGE_TYPE_NAMES} 之一",
            )
        if state_id not in ARENA_MODIFIER_STATE_IDS:
            _fail(
                f"{path}.damage_type",
                "只有 arena_* 增减伤状态支持 damage_type",
            )
    skill_type, skill_slot = _parse_activation_scope(state_id, mapping, path)
    effect_chance = _parse_effect_chance(state_id, mapping, path)
    effect_chance_cap = mapping.get("effect_chance_cap")
    if effect_chance_cap is not None:
        effect_chance_cap = _require_number(
            effect_chance_cap,
            f"{path}.effect_chance_cap",
            minimum=0.0,
            maximum=1.0,
        )
    target_mode, target_count = _parse_target_fields(mapping, path)
    scaling = parse_attribute_scaling(
        mapping.get("scaling"), f"{path}.scaling"
    )
    uses = mapping.get("uses")
    if uses is not None:
        uses = _require_int(uses, f"{path}.uses", minimum=1)
    rate_cap = mapping.get("rate_cap")
    if rate_cap is not None:
        rate_cap = _require_number(rate_cap, f"{path}.rate_cap", minimum=0.0)
    max_stacks = mapping.get("max_stacks")
    if max_stacks is not None:
        max_stacks = _require_int(max_stacks, f"{path}.max_stacks", minimum=1)
    stack_group = _optional_str(mapping.get("stack_group"), f"{path}.stack_group")
    attribute_condition = _optional_str(
        mapping.get("target_attribute_below_actor"),
        f"{path}.target_attribute_below_actor",
    )
    if attribute_condition is not None:
        attribute_condition = attribute_condition.upper()
        if attribute_condition not in SCALING_ATTRIBUTE_NAMES[:6]:
            _fail(
                f"{path}.target_attribute_below_actor",
                "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE / CHARISMA / POLITICS",
            )
    stack_mode = str(mapping.get("stack_mode") or "refresh").strip().lower()
    if stack_mode not in ("refresh", "accumulate", "instance"):
        _fail(
            f"{path}.stack_mode",
            "必须是 refresh / accumulate / instance",
        )
    target_names_raw = mapping.get("target_names", [])
    target_names = tuple(
        _require_str(entry, f"{path}.target_names[{i}]")
        for i, entry in enumerate(_require_list(target_names_raw, f"{path}.target_names"))
    )
    prepared = mapping.get("prepared", False)
    if not isinstance(prepared, bool):
        _fail(f"{path}.prepared", "应为 true/false")
    convert_round = mapping.get("convert_round")
    if convert_round is not None:
        convert_round = _require_int(
            convert_round, f"{path}.convert_round", minimum=1
        )
    # 支持直接写 “flood_prepared” 形式的 state_id（等价 prepared: true）。
    if (
        not prepared
        and state_id.endswith("_prepared")
        and state_id[: -len("_prepared")] in _PREPARED_CAPABLE_STATE_IDS
    ):
        prepared = True
        state_id = state_id[: -len("_prepared")]
    if prepared:
        if state_id not in _PREPARED_CAPABLE_STATE_IDS:
            _fail(
                f"{path}.prepared",
                f"状态 {state_id} 不支持 prepared 预备形态；"
                f"支持：{' / '.join(sorted(_PREPARED_CAPABLE_STATE_IDS))}",
            )
        if convert_round is None:
            _fail(
                f"{path}.convert_round",
                "prepared 预备形态必须提供 convert_round（转换回合）",
            )
    rate_scaling = parse_attribute_scaling(
        mapping.get("rate_scaling"), f"{path}.rate_scaling"
    )
    priority = _parse_state_priority(mapping.get("priority", "NORMAL"), path)
    loss_conditions = _parse_loss_conditions(mapping.get("loss_conditions"), path)
    bonus = _parse_state_bonus(mapping.get("bonus"), path, state_id)
    return StateSpec(
        state_id=state_id,
        expires_round=expires_round,
        expires_phase=expires_phase,
        continuous_damage_coefficient=coefficient,
        chance=chance,
        chance_cap=chance_cap,
        chance_bonus=chance_bonus,
        rate=rate,
        rate_bonus=rate_bonus,
        recovery_model=recovery_model,
        attribute=attribute,
        damage_type=damage_type,
        removable=removable,
        target_mode=target_mode,
        target_count=target_count,
        skill_type=skill_type,
        skill_slot=skill_slot,
        effect_chance=effect_chance,
        effect_chance_cap=effect_chance_cap,
        effect_chance_bonus=effect_chance_bonus,
        scaling=scaling,
        chance_scaling=parse_attribute_scaling(
            mapping.get("chance_scaling"), f"{path}.chance_scaling"
        ),
        effect_chance_scaling=parse_attribute_scaling(
            mapping.get("effect_chance_scaling"),
            f"{path}.effect_chance_scaling",
        ),
        output_scaling=parse_attribute_scaling(
            mapping.get("output_scaling"), f"{path}.output_scaling"
        ),
        uses=uses,
        rate_scaling=rate_scaling,
        rate_cap=rate_cap,
        max_stacks=max_stacks,
        stack_group=stack_group,
        target_attribute_below_actor=attribute_condition,
        target_names=target_names,
        stack_mode=stack_mode,
        prepared=prepared,
        convert_round=convert_round,
        bonus=bonus,
        priority=priority,
        loss_conditions=loss_conditions,
    )


def _parse_target_fields(
    mapping: dict[str, Any], path: str
) -> tuple[str | None, int | None]:
    target_mode = _optional_str(mapping.get("target"), f"{path}.target")
    if target_mode is not None:
        target_mode = canonical_target_name(target_mode)
        if target_mode not in LEGACY_TARGET_MODE_NAMES and not is_known_arena_target_mode(
            target_mode
        ):
            _fail(
                f"{path}.target",
                "必须是引擎目标模式（如 FIXED_ALL_ENEMIES），或 "
                "ALL_SINGLE_ENEMY / ALL_SINGLE_ALLY / ALL_SINGLE_TEAM，"
                "或 SINGLE_<HIGHEST|LOWEST>_<ATTACK|DEFENSE|SPEED|"
                "INTELLIGENCE|CHARISMA|POLITICS|COMBAT_TOTAL|TROOPS|"
                "APTITUDE>_<ENEMY|ALLY|TEAM>",
            )

    target_count = mapping.get("target_count")
    if target_count is not None:
        target_count = _require_int(target_count, f"{path}.target_count", minimum=1)
    return target_mode, target_count


def _parse_damages(mapping: dict[str, Any], path: str) -> list[DamageSpec]:
    damages_raw = mapping.get("damage", mapping.get("damages"))
    damages: list[DamageSpec] = []
    if damages_raw is not None:
        entries = damages_raw if isinstance(damages_raw, list) else [damages_raw]
        for i, entry in enumerate(entries):
            damages.append(parse_damage_spec(entry, f"{path}.damage[{i}]"))
    return damages


def _parse_states(mapping: dict[str, Any], path: str) -> list[StateSpec]:
    states_raw = mapping.get("apply_states", [])
    return [
        parse_state_spec(entry, f"{path}.apply_states[{i}]")
        for i, entry in enumerate(_require_list(states_raw, f"{path}.apply_states"))
    ]


def _parse_recovery_spec(raw: Any, path: str) -> RecoverySpec:
    if isinstance(raw, dict):
        mapping = _require_mapping(raw, path)
        rate = mapping.get("rate")
        attribute = mapping.get("attribute")
        source_troops = _optional_str(
            mapping.get("source_troops"), f"{path}.source_troops"
        )
        if source_troops is not None:
            source_troops = source_troops.upper()
            if source_troops not in ("CASTER", "TARGET"):
                _fail(f"{path}.source_troops", "必须是 CASTER 或 TARGET")
        else:
            source_troops = "CASTER"
        if rate is not None:
            rate = _require_number(rate, f"{path}.rate", minimum=0.0)
            attribute_raw = _require_str(attribute, f"{path}.attribute").upper()
            attribute_name = _SCALING_ATTRIBUTE_ALIASES.get(
                attribute_raw, attribute_raw
            )
            if attribute_name not in SCALING_ATTRIBUTE_NAMES:
                _fail(
                    f"{path}.attribute",
                    f"必须是 {SCALING_ATTRIBUTE_NAMES} 之一",
                )
            amount_raw = mapping.get("amount", mapping.get("value", 0))
            amount = _require_int(amount_raw, f"{path}.amount", minimum=0)
        else:
            amount = _require_int(
                mapping.get("amount", mapping.get("value")),
                f"{path}.amount",
                minimum=0,
            )
            attribute_name = None
        target_mode, target_count = _parse_target_fields(mapping, path)
        return RecoverySpec(
            amount=amount,
            target_mode=target_mode,
            target_count=target_count,
            rate=rate,
            attribute=attribute_name,
            source_troops=source_troops,
        )
    amount = _require_int(raw, path, minimum=0)
    return RecoverySpec(amount=amount)


def _parse_recoveries(mapping: dict[str, Any], path: str) -> list[RecoverySpec]:
    recoveries_raw = mapping.get("recovery", [])
    entries = (
        recoveries_raw if isinstance(recoveries_raw, list) else [recoveries_raw]
    )
    return [
        _parse_recovery_spec(entry, f"{path}.recovery[{i}]")
        for i, entry in enumerate(entries)
    ]


def _parse_purge(
    mapping: dict[str, Any], path: str
) -> tuple[DispelSpec | None, CleanseSpec | None]:
    """解析驱散（增益）与净化（减益）。

    兼容 2026-11 之前的旧写法 ``dispel: {side: "buff"|"debuff"}``：
    ``side: buff`` 等价于 ``dispel``，``side: debuff`` 等价于 ``cleanse``。
    """

    dispel: DispelSpec | None = None
    cleanse: CleanseSpec | None = None

    dispel_raw = mapping.get("dispel")
    if dispel_raw is not None:
        dispel_mapping = _require_mapping(dispel_raw, f"{path}.dispel")
        max_raw = dispel_mapping.get("max")
        max_count = (
            None
            if max_raw is None
            else _require_int(max_raw, f"{path}.dispel.max", minimum=1)
        )
        side_raw = dispel_mapping.get("side")
        if side_raw is None:
            dispel = DispelSpec(max=max_count)
        else:
            side = _require_str(side_raw, f"{path}.dispel.side").lower()
            if side == "buff":
                dispel = DispelSpec(max=max_count)
            elif side == "debuff":
                if mapping.get("cleanse") is not None:
                    _fail(
                        path,
                        "dispel(side=debuff) 与 cleanse 不能同时出现："
                        "负面状态统一用 cleanse",
                    )
                cleanse = CleanseSpec(max=max_count)
            else:
                _fail(f"{path}.dispel.side", "必须是 buff 或 debuff")

    cleanse_raw = mapping.get("cleanse")
    if cleanse_raw is not None:
        cleanse_mapping = _require_mapping(cleanse_raw, f"{path}.cleanse")
        if "side" in cleanse_mapping:
            _fail(
                f"{path}.cleanse.side",
                "净化只作用于减益，不需要 side；要驱散增益请用 dispel",
            )
        max_raw = cleanse_mapping.get("max")
        max_count = (
            None
            if max_raw is None
            else _require_int(max_raw, f"{path}.cleanse.max", minimum=1)
        )
        cleanse = CleanseSpec(max=max_count)

    return dispel, cleanse


def _parse_transition_states(
    mapping: dict[str, Any], path: str
) -> tuple[str, ...]:
    """战法内部转换的目标形态（旧写法 own_states / remove_states 仍兼容）。"""

    present = [
        key
        for key in ("transition_states", "own_states", "remove_states")
        if mapping.get(key) is not None
    ]
    if len(present) > 1:
        _fail(
            path,
            "transition_states / own_states / remove_states 只能出现一个"
            "（推荐 transition_states）",
        )
    if not present:
        return ()
    key = present[0]
    return tuple(
        _require_str(entry, f"{path}.{key}[{i}]").lower()
        for i, entry in enumerate(_require_list(mapping.get(key), f"{path}.{key}"))
    )


_EFFECT_KIND_ALIASES = {
    "damage": "damage",
    "damages": "damage",
    "state": "state",
    "states": "state",
    "apply_state": "state",
    "recovery": "recovery",
    "heal": "recovery",
}

_LEGACY_EFFECT_KEYS = ("damage", "damages", "apply_states", "recovery")


def _ensure_no_legacy_effect_fields(mapping: dict[str, Any], path: str) -> None:
    for key in _LEGACY_EFFECT_KEYS:
        if key in mapping:
            _fail(
                f"{path}.effects",
                f"effects 不能与 {key} 同时使用：请二选一"
                "（effects 可逐项指定目标并按声明顺序结算）",
            )


def _parse_effect_entries(
    mapping: dict[str, Any], path: str
) -> tuple[list[DamageSpec], list[StateSpec], list[RecoverySpec], tuple[EffectRef, ...]]:
    """解析统一 ``effects`` 数组，保留声明顺序。"""

    entries = _require_list(mapping.get("effects"), f"{path}.effects")
    damages: list[DamageSpec] = []
    states: list[StateSpec] = []
    recoveries: list[RecoverySpec] = []
    order: list[EffectRef] = []

    for i, raw in enumerate(entries):
        item_path = f"{path}.effects[{i}]"
        item = _require_mapping(raw, item_path)
        kind_raw = _require_str(item.get("type"), f"{item_path}.type").lower()
        kind = _EFFECT_KIND_ALIASES.get(kind_raw)
        if kind is None:
            _fail(
                f"{item_path}.type",
                "必须是 damage / state / recovery 之一",
            )
        if kind == "damage":
            payload = {key: value for key, value in item.items() if key != "type"}
            payload["type"] = payload.pop("damage_type", "WEAPON")
            damages.append(parse_damage_spec(payload, item_path))
            order.append(EffectRef("damage", len(damages) - 1))
        elif kind == "state":
            states.append(parse_state_spec(item, item_path))
            order.append(EffectRef("state", len(states) - 1))
        else:
            recoveries.append(_parse_recovery_spec(item, item_path))
            order.append(EffectRef("recovery", len(recoveries) - 1))

    return damages, states, recoveries, tuple(order)


def _has_target_override(damages, states, recoveries) -> bool:
    return any(
        item.target_mode is not None or item.target_count is not None
        for item in (*damages, *states, *recoveries)
    )


def parse_effect_block(raw: Any, path: str) -> EffectBlock:
    """解析准备战法的第一段效果（发动当回合立即结算）。

    也支持简写：``prepare_effects`` 直接写数组，等价于 ``{"effects": [...]}``。
    """

    if isinstance(raw, list):
        raw = {"effects": raw}

    mapping = _require_mapping(raw, path)
    target_mode, target_count = _parse_target_fields(mapping, path)

    if "effects" in mapping:
        _ensure_no_legacy_effect_fields(mapping, path)
        damages, states, recoveries, order = _parse_effect_entries(mapping, path)
    else:
        damages = _parse_damages(mapping, path)
        states = _parse_states(mapping, path)
        recoveries = _parse_recoveries(mapping, path)
        order = ()

    damages, states = _apply_default_scaling(
        damages,
        states,
        parse_attribute_scaling(mapping.get("scaling"), f"{path}.scaling"),
    )

    block_dispel, block_cleanse = _parse_purge(mapping, path)
    block = EffectBlock(
        target_mode=target_mode,
        target_count=target_count,
        damages=tuple(damages),
        states=tuple(states),
        recoveries=tuple(recoveries),
        dispel=block_dispel,
        cleanse=block_cleanse,
        transition_states=_parse_transition_states(mapping, path),
        effect_order=order,
    )
    if not block.has_effects:
        _fail(
            path,
            "prepare_effects 至少需要 damage / apply_states / recovery / "
            "dispel / cleanse / transition_states（旧写法 own_states / remove_states）"
            "中的一项",
        )
    return block


_ACTION_ATTRIBUTE_NAMES = (
    "attack",
    "defense",
    "speed",
    "intelligence",
    "charisma",
    "politics",
)
_TRIGGER_EVENTS = (
    "BATTLE_START",
    "ROUND_START",
    "PREPARE_SKILL_START",
    "ACTIVE_SKILL_READY",
    "ACTIVE_SKILL_ACTIVATED",
    "ALLY_SKILL_ACTIVATED",
    "ALLY_CONTROL_APPLIED",
    "ALLY_NORMAL_ATTACK",
    "NORMAL_ATTACK_DEALT",
    "NORMAL_ATTACK_RECEIVED",
    "NORMAL_ATTACK_INCOMING",
    "DAMAGE_DEALT",
    "DAMAGE_RECEIVED",
    "ALLY_ACTION_START",
    "UNIT_ACTION_START",
    "SELF_ACTION_START",
    "UNIT_ACTION_END",
    "SELF_ACTION_END",
    "ALLY_ACTION_END",
    "ROUND_END",
    "ENEMY_COMMANDER_BEFORE_ACTION",
)

_TRIGGER_EVENT_ALIASES = {
    "ACTIVE_SKILL_PREPARING": "ACTIVE_SKILL_READY",
    "ACTIVE_SKILL_PREPARE": "ACTIVE_SKILL_READY",
    "ACTIVE_SKILL_BEFORE_ACTIVATION": "ACTIVE_SKILL_READY",
    "PREPARE_ACTIVE_SKILL": "ACTIVE_SKILL_READY",
    "PREPARE_SKILL_READY": "PREPARE_SKILL_START",
}


def _parse_count_range(
    mapping: dict[str, Any], path: str, *, default: int = 1
) -> tuple[int, int]:
    raw = mapping.get("target_count")
    if raw is None:
        return default, default
    if isinstance(raw, list):
        if len(raw) != 2:
            _fail(f"{path}.target_count", "范围必须是 [最小, 最大]")
        low = _require_int(raw[0], f"{path}.target_count[0]", minimum=1)
        high = _require_int(raw[1], f"{path}.target_count[1]", minimum=1)
        if low > high:
            _fail(f"{path}.target_count", "最小值不能大于最大值")
        return low, high
    value = _require_int(raw, f"{path}.target_count", minimum=1)
    return value, value


def _parse_action(raw: Any, path: str) -> object:
    mapping = _require_mapping(raw, path)
    kind = _require_str(mapping.get("type"), f"{path}.type").lower()
    if kind == "damage":
        payload = dict(mapping)
        payload["type"] = mapping.get("damage_type", "WEAPON")
        payload.pop("damage_type", None)
        return parse_damage_spec(payload, path)
    if kind == "state":
        payload = dict(mapping)
        if "duration" in payload and "expires_round" not in payload:
            payload["expires_round"] = payload.pop("duration")
        if "duration_phase" in payload and "expires_phase" not in payload:
            payload["expires_phase"] = payload.pop("duration_phase")
        return parse_state_spec(payload, path)
    if kind == "recovery":
        return _parse_recovery_spec(mapping, path)
    if kind in ("attribute", "steal"):
        target_mode = _optional_str(mapping.get("target"), f"{path}.target")
        if target_mode is None:
            target_mode = "SELF"
        target_mode = canonical_target_name(target_mode)
        duration_raw = mapping.get(
            "duration", mapping.get("duration_rounds", 1)
        )
        duration_min = None
        duration_max = None
        if isinstance(duration_raw, list):
            if len(duration_raw) != 2:
                _fail(f"{path}.duration", "范围必须是 [最小, 最大]")
            duration_min = _require_int(
                duration_raw[0], f"{path}.duration[0]", minimum=1
            )
            duration_max = _require_int(
                duration_raw[1], f"{path}.duration[1]", minimum=duration_min
            )
            duration = duration_min
        else:
            duration = _require_int(
                duration_raw, f"{path}.duration", minimum=1
            )
        max_stacks = mapping.get("max_stacks")
        if max_stacks is not None:
            max_stacks = _require_int(
                max_stacks, f"{path}.max_stacks", minimum=1
            )
        cap = mapping.get("cap")
        if cap is not None:
            cap = _require_number(cap, f"{path}.cap")
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        scaling = parse_attribute_scaling(
            mapping.get("scaling"), f"{path}.scaling"
        )
        if kind == "attribute":
            attribute = _require_str(
                mapping.get("attribute"), f"{path}.attribute"
            ).lower()
            if attribute not in _ACTION_ATTRIBUTE_NAMES:
                _fail(
                    f"{path}.attribute",
                    f"必须是 {_ACTION_ATTRIBUTE_NAMES} 之一",
                )
            mode = _require_str(
                mapping.get("mode", "flat"), f"{path}.mode"
            ).lower()
            if mode not in ("flat", "percent"):
                _fail(f"{path}.mode", "必须是 flat 或 percent")
            amount = _require_number(mapping.get("amount"), f"{path}.amount")
            removable = mapping.get("removable")
            if removable is not None and not isinstance(removable, bool):
                _fail(f"{path}.removable", "应为 true/false")
            return AttributeActionSpec(
                target_mode=target_mode,
                attribute=attribute,
                amount=amount,
                mode=mode,
                scaling=scaling,
                duration_rounds=duration,
                duration_min=duration_min,
                duration_max=duration_max,
                duration_phase=_optional_str(
                    mapping.get("duration_phase"), f"{path}.duration_phase"
                ),
                max_stacks=max_stacks,
                stack_group=_optional_str(
                    mapping.get("stack_group"), f"{path}.stack_group"
                ),
                cap=cap,
                chance=chance,
                removable=removable,
            )
        attributes_raw = _require_list(
            mapping.get("attributes"), f"{path}.attributes"
        )
        attributes = tuple(
            _require_str(item, f"{path}.attributes[{i}]").lower()
            for i, item in enumerate(attributes_raw)
        )
        for index, attribute in enumerate(attributes):
            if attribute not in _ACTION_ATTRIBUTE_NAMES:
                _fail(
                    f"{path}.attributes[{index}]",
                    f"必须是 {_ACTION_ATTRIBUTE_NAMES} 之一",
                )
        amount = _require_number(mapping.get("amount"), f"{path}.amount")
        recipient = _optional_str(mapping.get("recipient"), f"{path}.recipient")
        if recipient is not None:
            recipient = canonical_target_name(recipient)
            if not is_known_arena_target_mode(recipient) and recipient not in (
                "SELF",
                "SINGLE_RANDOM_ALLY",
                "SINGLE_RANDOM_TEAM",
            ):
                _fail(
                    f"{path}.recipient",
                    f"未知的目标模式：{recipient}",
                )
        return StealActionSpec(
            target_mode=target_mode,
            attributes=attributes,
            amount=amount,
            scaling=scaling,
            duration_rounds=duration,
            duration_phase=_optional_str(
                mapping.get("duration_phase"), f"{path}.duration_phase"
            ),
            max_stacks=max_stacks,
            stack_group=_optional_str(
                mapping.get("stack_group"), f"{path}.stack_group"
            ),
            cap=cap,
            chance=chance,
            recipient=recipient,
        )
    if kind == "transfer":
        source_mode = _require_str(mapping.get("source"), f"{path}.source")
        source_mode = canonical_target_name(source_mode)
        target_mode = _require_str(mapping.get("target"), f"{path}.target")
        target_mode = canonical_target_name(target_mode)
        state_ids_raw = mapping.get("state_ids")
        state_ids: tuple[str, ...] = ()
        if state_ids_raw is not None:
            if not isinstance(state_ids_raw, list):
                _fail(f"{path}.state_ids", "必须是字符串数组")
            state_ids = tuple(
                _require_str(item, f"{path}.state_ids[{i}]").strip().lower()
                for i, item in enumerate(state_ids_raw)
            )
            if not state_ids:
                _fail(f"{path}.state_ids", "不能为空数组")
        side = _optional_str(mapping.get("side"), f"{path}.side")
        if side is not None:
            side = side.lower()
            if side not in ("buff", "debuff"):
                _fail(f"{path}.side", "必须是 buff 或 debuff")
        if not state_ids and side is None:
            _fail(
                f"{path}",
                "state_ids 与 side 必须提供一个",
            )
        if state_ids and side is not None:
            _fail(
                f"{path}",
                "state_ids 与 side 只能提供一个",
            )
        kinds_min = 0
        kinds_max = 0
        kinds_raw = mapping.get("kinds")
        if kinds_raw is not None:
            if isinstance(kinds_raw, list):
                if len(kinds_raw) != 2:
                    _fail(f"{path}.kinds", "范围必须是 [最小, 最大]")
                kinds_min = _require_int(
                    kinds_raw[0], f"{path}.kinds[0]", minimum=0
                )
                kinds_max = _require_int(
                    kinds_raw[1], f"{path}.kinds[1]", minimum=kinds_min
                )
            else:
                kinds_min = kinds_max = _require_int(
                    kinds_raw, f"{path}.kinds", minimum=0
                )
            if kinds_max <= 0:
                _fail(f"{path}.kinds", "必须大于 0")
        duration = _require_int(
            mapping.get("duration", mapping.get("duration_rounds", 1)),
            f"{path}.duration",
            minimum=1,
        )
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        return TransferActionSpec(
            source_mode=source_mode,
            target_mode=target_mode,
            state_ids=state_ids,
            side=side,
            kinds_min=kinds_min,
            kinds_max=kinds_max,
            duration_rounds=duration,
            chance=chance,
        )
    if kind == "group":
        target_raw = mapping.get("target")
        inherit_target = mapping.get("inherit_target", False)
        if not isinstance(inherit_target, bool):
            _fail(f"{path}.inherit_target", "应为 true/false")
        if target_raw is None:
            if not inherit_target:
                _fail(
                    f"{path}.target",
                    "group 动作必须提供 target，或声明 inherit_target: true",
                )
            target_mode = None
        else:
            target_mode = canonical_target_name(_require_str(target_raw, f"{path}.target"))
        low, high = _parse_count_range(mapping, path, default=1)
        actions = _parse_actions(mapping.get("actions"), f"{path}.actions")
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        chance_cap = mapping.get("chance_cap")
        if chance_cap is not None:
            chance_cap = _require_number(
                chance_cap, f"{path}.chance_cap", minimum=0.0, maximum=1.0
            )
        return GroupActionSpec(
            target_mode=target_mode,
            actions=actions,
            target_count_min=low,
            target_count_max=high,
            chance=chance,
            chance_scaling=parse_attribute_scaling(
                mapping.get("chance_scaling"), f"{path}.chance_scaling"
            ),
            chance_cap=chance_cap,
            inherit_target=inherit_target,
        )
    if kind == "repeat_per_dot_type":
        actions = _parse_actions(mapping.get("actions"), f"{path}.actions")
        side = str(mapping.get("side") or "ENEMY").strip().upper()
        if side not in ("ENEMY", "TEAM"):
            _fail(f"{path}.side", "必须是 ENEMY 或 TEAM")
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        return RepeatPerDotTypeActionSpec(
            actions=actions,
            side=side,
            chance=chance,
        )
    if kind == "repeat":
        low = _require_int(mapping.get("min", 1), f"{path}.min", minimum=1)
        high = _require_int(mapping.get("max", low), f"{path}.max", minimum=low)
        actions = _parse_actions(mapping.get("actions"), f"{path}.actions")
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        return RepeatActionSpec(
            actions=actions, min_times=low, max_times=high, chance=chance
        )
    if kind in ("advantage_state", "attribute_advantage_state"):
        branches_raw = _require_list(
            mapping.get("branches"), f"{path}.branches"
        )
        if not branches_raw:
            _fail(f"{path}.branches", "至少需要一个分支")
        branches: list[AdvantageStateBranchSpec] = []
        for index, branch_raw in enumerate(branches_raw):
            branch_path = f"{path}.branches[{index}]"
            branch = _require_mapping(branch_raw, branch_path)
            compare_attribute = _require_str(
                branch.get("compare_attribute"),
                f"{branch_path}.compare_attribute",
            ).upper()
            if compare_attribute not in (
                "ATTACK",
                "DEFENSE",
                "SPEED",
                "INTELLIGENCE",
            ):
                _fail(
                    f"{branch_path}.compare_attribute",
                    "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE",
                )
            condition_attribute = _optional_str(
                branch.get("condition_attribute"),
                f"{branch_path}.condition_attribute",
            )
            if condition_attribute is not None:
                condition_attribute = condition_attribute.upper()
                if condition_attribute not in (
                    "ATTACK",
                    "DEFENSE",
                    "SPEED",
                    "INTELLIGENCE",
                ):
                    _fail(
                        f"{branch_path}.condition_attribute",
                        "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE",
                    )
            condition_inclusive = branch.get("condition_inclusive", False)
            if not isinstance(condition_inclusive, bool):
                _fail(
                    f"{branch_path}.condition_inclusive",
                    "应为 true/false",
                )
            independent = branch.get("independent", False)
            if not isinstance(independent, bool):
                _fail(f"{branch_path}.independent", "应为 true/false")
            target_mode = canonical_target_name(
                _require_str(
                    branch.get("target", "SELF"), f"{branch_path}.target"
                )
            )
            if (
                target_mode not in LEGACY_TARGET_MODE_NAMES
                and not is_known_arena_target_mode(target_mode)
            ):
                _fail(f"{branch_path}.target", "目标模式非法")
            branches.append(
                AdvantageStateBranchSpec(
                    compare_attribute=compare_attribute,
                    state_id=_require_str(
                        branch.get("state_id"), f"{branch_path}.state_id"
                    ).lower(),
                    target_mode=target_mode,
                    condition_attribute=condition_attribute,
                    condition_inclusive=condition_inclusive,
                    independent=independent,
                )
            )

        fallback_state_id = None
        fallback_target_mode = "SINGLE_LOWEST_TROOPS_TEAM"
        fallback_raw = mapping.get("fallback")
        if fallback_raw is not None:
            fallback = _require_mapping(fallback_raw, f"{path}.fallback")
            fallback_state_id = _require_str(
                fallback.get("state_id"), f"{path}.fallback.state_id"
            ).lower()
            fallback_target_mode = canonical_target_name(
                _require_str(
                    fallback.get("target", "SINGLE_LOWEST_TROOPS_TEAM"),
                    f"{path}.fallback.target",
                )
            )
            if (
                fallback_target_mode not in LEGACY_TARGET_MODE_NAMES
                and not is_known_arena_target_mode(fallback_target_mode)
            ):
                _fail(f"{path}.fallback.target", "目标模式非法")

        layer_value = _require_number(
            mapping.get("layer_value", 0.05),
            f"{path}.layer_value",
            minimum=0.0,
            maximum=1.0,
        )
        layer_cap = mapping.get("layer_cap")
        if layer_cap is not None:
            layer_cap = _require_number(
                layer_cap, f"{path}.layer_cap", minimum=0.0, maximum=1.0
            )
        max_stacks = _require_int(
            mapping.get("max_stacks", 7),
            f"{path}.max_stacks",
            minimum=1,
        )
        duration = _require_int(
            mapping.get("duration", 99),
            f"{path}.duration",
            minimum=1,
        )
        removable = mapping.get("removable")
        if removable is not None and not isinstance(removable, bool):
            _fail(f"{path}.removable", "应为 true/false")
        return AdvantageStateActionSpec(
            branches=tuple(branches),
            fallback_state_id=fallback_state_id,
            fallback_target_mode=fallback_target_mode,
            layer_value=layer_value,
            layer_cap=layer_cap,
            rate_scaling=parse_attribute_scaling(
                mapping.get("rate_scaling"), f"{path}.rate_scaling"
            ),
            max_stacks=max_stacks,
            duration_rounds=duration,
            removable=removable,
        )
    if kind == "conditional":
        iterate = _require_str(mapping.get("iterate"), f"{path}.iterate")
        branches_raw = _require_list(
            mapping.get("branches"), f"{path}.branches"
        )
        branches: list[ConditionalBranchSpec] = []

        def _parse_branch_retarget(branch: dict[str, Any], bp: str) -> bool:
            retarget = branch.get("retarget", False)
            if not isinstance(retarget, bool):
                _fail(f"{bp}.retarget", "应为 true/false")
            return retarget

        for index, branch_raw in enumerate(branches_raw):
            branch_path = f"{path}.branches[{index}]"
            branch = _require_mapping(branch_raw, branch_path)
            chance = _require_number(
                branch.get("chance", 1.0),
                f"{branch_path}.chance",
                minimum=0.0,
                maximum=1.0,
            )
            branches.append(
                ConditionalBranchSpec(
                    actions=_parse_actions(
                        branch.get("actions"), f"{branch_path}.actions"
                    ),
                    has_state=_optional_str(
                        branch.get("has_state"), f"{branch_path}.has_state"
                    ),
                    not_has_state=_optional_str(
                        branch.get("not_has_state"),
                        f"{branch_path}.not_has_state",
                    ),
                    side=_optional_str(
                        branch.get("side"), f"{branch_path}.side"
                    ),
                    actor_position=_optional_str(
                        branch.get("actor_position"),
                        f"{branch_path}.actor_position",
                    ),
                    target_attribute_below_actor=_optional_str(
                        branch.get("target_attribute_below_actor"),
                        f"{branch_path}.target_attribute_below_actor",
                    ),
                    chance=chance,
                    retarget=_parse_branch_retarget(branch, branch_path),
                )
            )
        return ConditionalActionSpec(iterate=iterate, branches=tuple(branches))
    if kind in ("dispel", "cleanse"):
        max_raw = mapping.get("max")
        max_count = None
        if max_raw is not None:
            max_count = _require_int(max_raw, f"{path}.max", minimum=1)
        side_raw = mapping.get("side")
        if kind == "cleanse":
            if side_raw is not None:
                _fail(
                    f"{path}.side",
                    "净化只作用于减益，不需要 side；要驱散增益请用 type=dispel",
                )
            return CleanseActionSpec(max=max_count)
        if side_raw is None:
            return DispelActionSpec(max=max_count)
        side = _require_str(side_raw, f"{path}.side").lower()
        if side == "buff":
            return DispelActionSpec(max=max_count)
        if side == "debuff":
            # 旧写法兼容：dispel(side=debuff) 等价于 cleanse。
            return CleanseActionSpec(max=max_count)
        _fail(f"{path}.side", "必须是 buff 或 debuff")
    if kind == "copy_state":
        target_mode = _require_str(mapping.get("target"), f"{path}.target")
        target_mode = canonical_target_name(target_mode)
        low, high = _parse_count_range(mapping, path, default=1)
        duration = mapping.get("duration", mapping.get("duration_rounds"))
        if duration is not None:
            duration = _require_int(duration, f"{path}.duration", minimum=1)
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        return CopyStateActionSpec(
            target_mode=target_mode,
            target_count_min=low,
            target_count_max=high,
            duration_rounds=duration,
            chance=chance,
        )
    if kind == "normal_attack":
        target_mode = _optional_str(
            mapping.get("target"), f"{path}.target"
        )
        if target_mode is not None:
            target_mode = canonical_target_name(target_mode)
            if (
                target_mode not in LEGACY_TARGET_MODE_NAMES
                and not is_known_arena_target_mode(target_mode)
            ):
                _fail(f"{path}.target", "普通攻击目标模式非法")
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        return NormalAttackActionSpec(
            target_mode=target_mode,
            chance=chance,
        )
    if kind in ("cancel_active_skill", "interrupt_active_skill"):
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        return CancelActiveSkillActionSpec(chance=chance)
    _fail(
        f"{path}.type",
        "必须是 damage / state / recovery / attribute / steal / group / "
        "repeat / conditional / advantage_state / dispel / copy_state / "
        "normal_attack / cancel_active_skill 之一",
    )
    raise AssertionError("unreachable")


def _parse_actions(raw: Any, path: str) -> tuple[object, ...]:
    if raw is None:
        return ()
    entries = _require_list(raw, path)
    return tuple(
        _parse_action(entry, f"{path}[{index}]")
        for index, entry in enumerate(entries)
    )


def _parse_triggers(raw: Any, path: str) -> tuple[TriggerSpec, ...]:
    if raw is None:
        return ()
    entries = _require_list(raw, path)
    triggers: list[TriggerSpec] = []
    for index, entry in enumerate(entries):
        trigger_path = f"{path}[{index}]"
        mapping = _require_mapping(entry, trigger_path)
        event = _require_str(
            mapping.get("event"), f"{trigger_path}.event"
        ).upper()
        event = _TRIGGER_EVENT_ALIASES.get(event, event)
        if event not in _TRIGGER_EVENTS:
            _fail(f"{trigger_path}.event", f"必须是 {_TRIGGER_EVENTS} 之一")
        conditions_mapping = _require_mapping(
            mapping.get("conditions") or {}, f"{trigger_path}.conditions"
        )
        skill_types = tuple(
            _require_str(
                item, f"{trigger_path}.conditions.skill_types[{i}]"
            ).upper()
            for i, item in enumerate(
                _require_list(
                    conditions_mapping.get("skill_types") or [],
                    f"{trigger_path}.conditions.skill_types",
                )
            )
        )
        source_slots = tuple(
            _require_str(
                item, f"{trigger_path}.conditions.source_slots[{i}]"
            ).upper()
            for i, item in enumerate(
                _require_list(
                    conditions_mapping.get("source_slots") or [],
                    f"{trigger_path}.conditions.source_slots",
                )
            )
        )
        control_states = tuple(
            _require_str(
                item, f"{trigger_path}.conditions.control_states[{i}]"
            ).lower()
            for i, item in enumerate(
                _require_list(
                    conditions_mapping.get("control_states") or [],
                    f"{trigger_path}.conditions.control_states",
                )
            )
        )
        min_round = conditions_mapping.get("min_round")
        if min_round is not None:
            min_round = _require_int(
                min_round, f"{trigger_path}.conditions.min_round", minimum=1
            )
        max_round = conditions_mapping.get("max_round")
        if max_round is not None:
            max_round = _require_int(
                max_round, f"{trigger_path}.conditions.max_round", minimum=1
            )
        source_carried_only = conditions_mapping.get(
            "source_carried_only", False
        )
        if not isinstance(source_carried_only, bool):
            _fail(
                f"{trigger_path}.conditions.source_carried_only",
                "应为 true/false",
            )
        normal_attack_roles = tuple(
            _require_str(
                item, f"{trigger_path}.conditions.normal_attack_roles[{i}]"
            ).upper()
            for i, item in enumerate(
                _require_list(
                    conditions_mapping.get("normal_attack_roles") or [],
                    f"{trigger_path}.conditions.normal_attack_roles",
                )
            )
        )
        for role in normal_attack_roles:
            if role not in ("DEALT", "RECEIVED", "ANY"):
                _fail(
                    f"{trigger_path}.conditions.normal_attack_roles",
                    "必须是 DEALT / RECEIVED / ANY",
                )
        source_is_fastest_ally = conditions_mapping.get(
            "source_is_fastest_ally", False
        )
        if not isinstance(source_is_fastest_ally, bool):
            _fail(
                f"{trigger_path}.conditions.source_is_fastest_ally",
                "应为 true/false",
            )
        target_side = _optional_str(
            conditions_mapping.get("target_side"),
            f"{trigger_path}.conditions.target_side",
        )
        if target_side is not None:
            target_side = target_side.upper()
            if target_side not in ("ENEMY", "ALLY", "TEAM"):
                _fail(
                    f"{trigger_path}.conditions.target_side",
                    "必须是 ENEMY / ALLY / TEAM",
                )
        source_has_state = _optional_str(
            conditions_mapping.get("source_has_state"),
            f"{trigger_path}.conditions.source_has_state",
        )
        source_not_has_state = _optional_str(
            conditions_mapping.get("source_not_has_state"),
            f"{trigger_path}.conditions.source_not_has_state",
        )
        if source_has_state is not None:
            source_has_state = source_has_state.lower()
        if source_not_has_state is not None:
            source_not_has_state = source_not_has_state.lower()

        def _condition_enum(name: str, allowed: tuple[str, ...]) -> str | None:
            value = _optional_str(
                conditions_mapping.get(name),
                f"{trigger_path}.conditions.{name}",
            )
            if value is None:
                return None
            value = value.upper()
            if value not in allowed:
                _fail(
                    f"{trigger_path}.conditions.{name}",
                    f"必须是 {' / '.join(allowed)} 之一",
                )
            return value

        subject_side = _condition_enum(
            "subject_side",
            ("SELF", "ALLY", "TEAM", "ENEMY", "MY_TEAM", "OUR_TEAM", "FRIENDLY"),
        )
        subject_scope = _condition_enum(
            "subject_scope", ("SINGLE", "GROUP", "ALL")
        )
        subject_position = _condition_enum(
            "subject_position", ("COMMANDER", "NOT_COMMANDER")
        )
        if subject_position is not None and subject_scope != "SINGLE":
            _fail(
                f"{trigger_path}.conditions.subject_position",
                "只有 subject_scope=SINGLE 时才能指定主将",
            )
        counterpart_side = _condition_enum(
            "counterpart_side",
            ("SELF", "ALLY", "TEAM", "ENEMY", "MY_TEAM", "OUR_TEAM", "FRIENDLY"),
        )
        subject_side = {
            "MY_TEAM": "TEAM",
            "OUR_TEAM": "TEAM",
            "FRIENDLY": "ALLY",
        }.get(subject_side, subject_side)
        counterpart_side = {
            "MY_TEAM": "TEAM",
            "OUR_TEAM": "TEAM",
            "FRIENDLY": "ALLY",
        }.get(counterpart_side, counterpart_side)
        skill_slot = _condition_enum(
            "skill_slot", ("INHERENT", "CARRIED")
        )
        damage_source_types = tuple(
            _require_str(
                item,
                f"{trigger_path}.conditions.damage_source_types[{i}]",
            ).upper()
            for i, item in enumerate(
                _require_list(
                    conditions_mapping.get("damage_source_types") or [],
                    f"{trigger_path}.conditions.damage_source_types",
                )
            )
        )
        for damage_source_type in damage_source_types:
            if damage_source_type not in (
                "NORMAL_ATTACK",
                "SKILL",
                "CONTINUOUS",
                "COUNTER",
            ):
                _fail(
                    f"{trigger_path}.conditions.damage_source_types",
                    "必须是 NORMAL_ATTACK / SKILL / CONTINUOUS / COUNTER",
                )
        damage_types = tuple(
            _require_str(
                item, f"{trigger_path}.conditions.damage_types[{i}]"
            ).upper()
            for i, item in enumerate(
                _require_list(
                    conditions_mapping.get("damage_types") or [],
                    f"{trigger_path}.conditions.damage_types",
                )
            )
        )
        for damage_type in damage_types:
            if damage_type not in ("WEAPON", "STRATEGY"):
                _fail(
                    f"{trigger_path}.conditions.damage_types",
                    "必须是 WEAPON / STRATEGY",
                )
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{trigger_path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        trigger_chance_bonus = _optional_nonnegative_number(
            mapping.get("trigger_chance_bonus"),
            f"{trigger_path}.trigger_chance_bonus",
        )
        chance_cap = mapping.get("chance_cap")
        if chance_cap is not None:
            chance_cap = _require_number(
                chance_cap,
                f"{trigger_path}.chance_cap",
                minimum=0.0,
                maximum=1.0,
            )
        once_per_round = mapping.get("once_per_round", False)
        if not isinstance(once_per_round, bool):
            _fail(f"{trigger_path}.once_per_round", "应为 true/false")
        trigger_round = mapping.get("trigger_round")
        if trigger_round is not None:
            trigger_round = _require_int(
                trigger_round, f"{trigger_path}.trigger_round", minimum=1
            )
        max_fires = mapping.get("max_fires")
        if max_fires is not None:
            max_fires = _require_int(
                max_fires, f"{trigger_path}.max_fires", minimum=1
            )
        interval = mapping.get("interval")
        if interval is not None:
            interval = _require_int(
                interval, f"{trigger_path}.interval", minimum=1
            )
        per_target_max_fires = mapping.get("per_target_max_fires")
        if per_target_max_fires is not None:
            per_target_max_fires = _require_int(
                per_target_max_fires,
                f"{trigger_path}.per_target_max_fires",
                minimum=1,
            )
        use_source_as_actor = mapping.get("use_source_as_actor", False)
        if not isinstance(use_source_as_actor, bool):
            _fail(f"{trigger_path}.use_source_as_actor", "应为 true/false")
        triggers.append(
            TriggerSpec(
                event=event,
                actions=_parse_actions(
                    mapping.get("actions"), f"{trigger_path}.actions"
                ),
                chance=chance,
                trigger_chance_bonus=trigger_chance_bonus,
                trigger_round=trigger_round,
                chance_scaling=parse_attribute_scaling(
                    mapping.get("chance_scaling"),
                    f"{trigger_path}.chance_scaling",
                ),
                chance_cap=chance_cap,
                conditions=TriggerConditionsSpec(
                    skill_types=skill_types,
                    source_owner=(
                        _optional_str(
                            conditions_mapping.get("source_owner"),
                            f"{trigger_path}.conditions.source_owner",
                        )
                        or None
                    ),
                    source_slots=source_slots,
                    control_states=control_states,
                    min_round=min_round,
                    max_round=max_round,
                    owner_position=(
                        _optional_str(
                            conditions_mapping.get("owner_position"),
                            f"{trigger_path}.conditions.owner_position",
                        )
                        or None
                    ),
                    source_carried_only=source_carried_only,
                    normal_attack_roles=normal_attack_roles,
                    source_is_fastest_ally=source_is_fastest_ally,
                    target_side=target_side,
                    source_has_state=source_has_state,
                    source_not_has_state=source_not_has_state,
                    subject_side=subject_side,
                    subject_scope=subject_scope,
                    subject_position=subject_position,
                    counterpart_side=counterpart_side,
                    skill_slot=skill_slot,
                    damage_source_types=damage_source_types,
                    damage_types=damage_types,
                ),
                once_per_round=once_per_round,
                max_fires=max_fires,
                interval=interval,
                use_source_as_actor=use_source_as_actor,
                failure_actions=_parse_actions(
                    mapping.get("failure_actions"),
                    f"{trigger_path}.failure_actions",
                ),
                on_max_fires_actions=_parse_actions(
                    mapping.get("on_max_fires_actions"),
                    f"{trigger_path}.on_max_fires_actions",
                ),
                per_target_max_fires=per_target_max_fires,
                per_target_actions=_parse_actions(
                    mapping.get("per_target_actions"),
                    f"{trigger_path}.per_target_actions",
                ),
            )
        )
    return tuple(triggers)


def parse_skill_spec(
    raw: Any, path: str, skill_library: dict[str, Any] | None = None
) -> SkillSpec:
    """解析一个战法引用。

    - 字符串：从 ``skill_library`` 按 ID 查找；找不到直接报错。
    - 对象：直接作为自定义战法声明。
    """

    if isinstance(raw, str):
        skill_id = _require_str(raw, path)
        library_entry = (skill_library or {}).get(skill_id)
        if library_entry is None:
            _fail(path, f"未知战法：{skill_id}（必须先在 skill_library 中定义）")
        mapping = _require_mapping(
            library_entry, f"$.skill_library.{skill_id}"
        )
        merged = dict(mapping)
        merged["id"] = skill_id
        return parse_skill_spec(merged, path, skill_library)

    mapping = _require_mapping(raw, path)
    skill_id = _require_str(mapping.get("id"), f"{path}.id")

    skill_type = _optional_str(mapping.get("type"), f"{path}.type")
    if skill_type is not None:
        skill_type = skill_type.upper()
        if skill_type not in SKILL_TYPE_NAMES:
            _fail(f"{path}.type", f"必须是 {SKILL_TYPE_NAMES} 之一")
    effective_type = skill_type or "ACTIVE"

    activation_rate = mapping.get("activation_rate")
    if effective_type in {"TROOP", "FORMATION"} and activation_rate is not None:
        _fail(
            f"{path}.activation_rate",
            "TROOP / FORMATION 固定战前 100% 结算，不能配置 activation_rate",
        )
    if activation_rate is not None:
        activation_rate = _require_number(
            activation_rate, f"{path}.activation_rate", minimum=0.0, maximum=1.0
        )
    activation_bonus = _optional_nonnegative_number(
        mapping.get("activation_bonus"), f"{path}.activation_bonus"
    )

    target_mode, target_count = _parse_target_fields(mapping, path)

    preparation = _require_str(
        mapping.get("preparation", "NONE"), f"{path}.preparation"
    ).upper()
    if preparation not in PREPARATION_NAMES:
        _fail(f"{path}.preparation", f"必须是 {PREPARATION_NAMES} 之一")
    if effective_type in {"TROOP", "FORMATION"} and preparation != "NONE":
        _fail(
            f"{path}.preparation",
            "TROOP / FORMATION 不支持准备，preparation 必须为 NONE",
        )

    level = _require_int(mapping.get("level", 10), f"{path}.level", minimum=1)
    cooldown_rounds = _require_int(
        mapping.get("cooldown_rounds", 0),
        f"{path}.cooldown_rounds",
        minimum=0,
    )
    if effective_type in {"TROOP", "FORMATION"} and cooldown_rounds:
        _fail(
            f"{path}.cooldown_rounds",
            "TROOP / FORMATION 不支持冷却，cooldown_rounds 必须为 0",
        )

    required_troop_type: str | None = None
    special_troop_id: str | None = None
    applicable_troop_types: tuple[str, ...] = ()
    if effective_type == "TROOP":
        required_troop_type = _parse_troop_type(
            mapping.get("required_troop_type"),
            f"{path}.required_troop_type",
        )
        special_troop_id = _require_str(
            mapping.get("special_troop_id"), f"{path}.special_troop_id"
        )
        if not special_troop_id.strip():
            _fail(f"{path}.special_troop_id", "不能为空")
        if "applicable_troop_types" in mapping:
            _fail(
                f"{path}.applicable_troop_types",
                "只有 FORMATION 使用 applicable_troop_types；TROOP 使用 required_troop_type",
            )
    elif effective_type == "FORMATION":
        if "required_troop_type" in mapping:
            _fail(
                f"{path}.required_troop_type",
                "只有 TROOP 使用 required_troop_type；FORMATION 使用 applicable_troop_types",
            )
        if "special_troop_id" in mapping:
            _fail(
                f"{path}.special_troop_id",
                "只有 TROOP 使用 special_troop_id",
            )
        raw_troops = _require_list(
            mapping.get("applicable_troop_types"),
            f"{path}.applicable_troop_types",
        )
        if not raw_troops:
            _fail(
                f"{path}.applicable_troop_types",
                "FORMATION 至少需要声明一个适用兵种",
            )
        applicable_troop_types = tuple(
            _parse_troop_type(
                item, f"{path}.applicable_troop_types[{index}]"
            )
            for index, item in enumerate(raw_troops)
        )
        if len(set(applicable_troop_types)) != len(applicable_troop_types):
            _fail(
                f"{path}.applicable_troop_types",
                "适用兵种不能重复",
            )
    else:
        for field in (
            "required_troop_type",
            "special_troop_id",
            "applicable_troop_types",
        ):
            if field in mapping:
                _fail(
                    f"{path}.{field}",
                    f"只有 TROOP / FORMATION 支持 {field}",
                )

    skill_scaling = parse_attribute_scaling(
        mapping.get("scaling"), f"{path}.scaling"
    )

    if "effects" in mapping:
        _ensure_no_legacy_effect_fields(mapping, path)
        damages, states, recoveries, effect_order = _parse_effect_entries(
            mapping, path
        )
    else:
        damages = _parse_damages(mapping, path)
        states = _parse_states(mapping, path)
        recoveries = _parse_recoveries(mapping, path)
        effect_order = ()
    damages, states = _apply_default_scaling(
        damages,
        states,
        skill_scaling,
    )
    dispel, cleanse = _parse_purge(mapping, path)
    transition_states = _parse_transition_states(mapping, path)
    actions = _parse_actions(mapping.get("actions"), f"{path}.actions")
    triggers = _parse_triggers(mapping.get("triggers"), f"{path}.triggers")

    effective_type = skill_type or "ACTIVE"
    if effective_type not in {"ACTIVE", "TROOP", "FORMATION"} and _has_target_override(
        damages, states, recoveries
    ):
        _fail(
            path,
            "只有 ACTIVE / TROOP / FORMATION 战法支持给单个效果指定 target："
            f"{effective_type} 战法由引擎统一调度，无法逐效果选目标",
        )

    prepare_effects = None
    prepare_raw = mapping.get("prepare_effects")
    if prepare_raw is not None:
        if preparation != "REQUIRED":
            _fail(
                f"{path}.prepare_effects",
                "只有 preparation = REQUIRED 的战法才能配置 prepare_effects"
                "（第一段效果 + 准备一回合 + 第二段效果）",
            )
        if effective_type != "ACTIVE":
            _fail(
                f"{path}.prepare_effects",
                "只有 ACTIVE 战法支持两段式准备效果",
            )
        prepare_effects = parse_effect_block(
            prepare_raw, f"{path}.prepare_effects"
        )
        if skill_scaling is not None:
            prepare_damages, prepare_states = _apply_default_scaling(
                list(prepare_effects.damages),
                list(prepare_effects.states),
                skill_scaling,
            )
            prepare_effects = replace(
                prepare_effects,
                damages=tuple(prepare_damages),
                states=tuple(prepare_states),
            )

    if (
        not damages
        and not states
        and not recoveries
        and dispel is None
        and cleanse is None
        and not transition_states
        and not actions
        and not triggers
    ):
        _fail(
            path,
            "自定义战法至少需要 damage / apply_states / recovery / dispel / cleanse / "
            "transition_states（旧写法 own_states / remove_states）/ actions / triggers "
            "中的一项",
        )

    return SkillSpec(
        skill_id=skill_id,
        skill_type=effective_type,
        name=_optional_str(mapping.get("name"), f"{path}.name"),
        required_troop_type=required_troop_type,
        special_troop_id=special_troop_id,
        applicable_troop_types=applicable_troop_types,
        activation_rate=activation_rate,
        activation_bonus=activation_bonus,
        target_mode=target_mode,
        target_count=target_count,
        preparation=preparation,
        prepare_effects=prepare_effects,
        damages=tuple(damages),
        states=tuple(states),
        recoveries=tuple(recoveries),
        dispel=dispel,
        cleanse=cleanse,
        transition_states=transition_states,
        effect_order=effect_order,
        level=level,
        actions=actions,
        triggers=triggers,
        cooldown_rounds=cooldown_rounds,
    )


def _split_skill_fields(mapping: dict[str, Any], path: str) -> dict[str, Any]:
    """把旧式 ``skills`` 数组展开成 ``inherent_skill`` + ``carried_skills``。

    旧写法 ``skills: [a, b, c]`` 等价于自带战法 ``a`` + 携带战法 ``b``、``c``。
    """

    if "skills" not in mapping:
        return mapping
    if "inherent_skill" in mapping or "carried_skills" in mapping:
        _fail(
            path,
            "skills 不能与 inherent_skill / carried_skills 同时使用："
            "请二选一（skills 为旧式简写，第 1 个视为自带战法）",
        )
    entries = _require_list(mapping["skills"], f"{path}.skills")
    if len(entries) > MAX_SKILLS_PER_GENERAL:
        _fail(
            f"{path}.skills",
            f"每名武将最多 {MAX_SKILLS_PER_GENERAL} 个战法"
            f"（1 个自带战法 + {MAX_CARRIED_SKILLS} 个携带战法）",
        )
    expanded = {key: value for key, value in mapping.items() if key != "skills"}
    expanded["inherent_skill"] = entries[0] if entries else None
    expanded["carried_skills"] = list(entries[1:])
    return expanded


def parse_general(
    raw: Any,
    path: str,
    general_library: dict[str, Any] | None = None,
    skill_library: dict[str, Any] | None = None,
) -> GeneralConfig:
    """解析一名武将。

    - 字符串：引用 ``general_library`` 中的完整模板。
    - 对象：直接声明；可用 ``"base": "<模板名>"`` 继承模板后再覆盖字段。
    """

    if isinstance(raw, str):
        template_name = _require_str(raw, path)
        template = (general_library or {}).get(template_name)
        if template is None:
            _fail(path, f"未知武将模板：{template_name}")
        return parse_general(
            _require_mapping(template, f"$.general_library.{template_name}"),
            path,
            general_library,
            skill_library,
        )

    mapping = _require_mapping(raw, path)

    base_name = mapping.get("base")
    if base_name is not None:
        base_key = _require_str(base_name, f"{path}.base")
        template = (general_library or {}).get(base_key)
        if template is None:
            _fail(f"{path}.base", f"未知武将模板：{base_key}")
        merged = _split_skill_fields(
            dict(_require_mapping(template, f"$.general_library.{base_key}")),
            f"$.general_library.{base_key}",
        )
        override = _split_skill_fields(
            {key: value for key, value in mapping.items() if key != "base"},
            path,
        )
        merged.update(override)
        mapping = merged

    mapping = _split_skill_fields(mapping, path)

    name = _require_str(mapping.get("name"), f"{path}.name")
    position = _require_str(
        mapping.get("position", "COMMANDER"), f"{path}.position"
    ).upper()
    if position not in POSITION_NAMES:
        _fail(f"{path}.position", f"必须是 {POSITION_NAMES} 之一")

    troops = _require_int(
        mapping.get("troops", 1000), f"{path}.troops", minimum=1
    )
    level = _require_int(
        mapping.get("level", 50), f"{path}.level", minimum=1
    )
    star = _require_int(
        mapping.get("star", 5),
        f"{path}.star",
        minimum=3,
        maximum=5,
    )
    advancement = _require_int(
        mapping.get("advancement", mapping.get("advancement_stars", 0)),
        f"{path}.advancement",
        minimum=0,
        maximum=star,
    )
    allocated_raw = mapping.get("allocated_attributes")
    allocated_attributes: dict[str, float] = {}
    if allocated_raw is not None:
        allocated_map = _require_mapping(
            allocated_raw, f"{path}.allocated_attributes"
        )
        for key, value in allocated_map.items():
            alias = _SCALING_ATTRIBUTE_ALIASES.get(
                str(key).upper(), str(key).upper()
            )
            if alias not in (
                "ATTACK",
                "DEFENSE",
                "SPEED",
                "INTELLIGENCE",
                "CHARISMA",
                "POLITICS",
            ):
                _fail(f"{path}.allocated_attributes.{key}", "未知属性")
            allocated_attributes[alias.lower()] = _require_number(
                value,
                f"{path}.allocated_attributes.{key}",
                minimum=0.0,
            )

    def _attribute_value(key: str, required: bool) -> float | None:
        raw_value = mapping.get(key)
        if raw_value is not None:
            return _require_number(raw_value, f"{path}.{key}", minimum=0.0)
        base_attributes = mapping.get("base_attributes") or {}
        growth = mapping.get("growth") or {}
        base_value = base_attributes.get(key)
        growth_value = growth.get(key)
        if base_value is None or growth_value is None:
            if required:
                _fail(f"{path}.{key}", "缺少该属性，且无法从 base_attributes / growth 推导")
            return None
        return round(
            float(base_value)
            + float(growth_value) * (level - 1)
            + float(allocated_attributes.get(key, 0.0)),
            1,
        )

    attack = _attribute_value("attack", True)
    defense = _attribute_value("defense", True)
    speed = _attribute_value("speed", True)
    intelligence = _attribute_value("intelligence", False)
    charisma = _attribute_value("charisma", False)
    politics = _attribute_value("politics", False)

    morale = _require_int(
        mapping.get("morale", 100), f"{path}.morale", minimum=0, maximum=100
    )

    troop_type = _optional_str(mapping.get("troop_type"), f"{path}.troop_type")
    if troop_type is not None:
        troop_type = troop_type.upper()
        if troop_type not in TROOP_TYPE_NAMES:
            _fail(f"{path}.troop_type", f"必须是 {TROOP_TYPE_NAMES} 之一")

    troop_aptitude = _optional_str(
        mapping.get("troop_aptitude"), f"{path}.troop_aptitude"
    )
    if troop_aptitude is not None:
        troop_aptitude = troop_aptitude.upper()
        if troop_aptitude not in TROOP_APTITUDE_NAMES:
            _fail(
                f"{path}.troop_aptitude",
                f"必须是 {TROOP_APTITUDE_NAMES} 之一",
            )

    command_cost = mapping.get("command_cost")
    if command_cost is not None:
        command_cost = _require_int(
            command_cost, f"{path}.command_cost", minimum=0, maximum=10
        )

    aptitudes_raw = mapping.get("aptitudes")
    aptitudes: dict[str, str] = {}
    if aptitudes_raw is not None:
        apt_map = _require_mapping(aptitudes_raw, f"{path}.aptitudes")
        for key, value in apt_map.items():
            troop_key = str(key).upper()
            if troop_key not in TROOP_TYPE_NAMES:
                _fail(
                    f"{path}.aptitudes.{key}",
                    f"兵种必须是 {TROOP_TYPE_NAMES} 之一",
                )
            grade = _require_str(value, f"{path}.aptitudes.{key}").upper()
            if grade not in TROOP_APTITUDE_NAMES:
                _fail(
                    f"{path}.aptitudes.{key}",
                    f"适性必须是 {TROOP_APTITUDE_NAMES} 之一",
                )
            aptitudes[troop_key] = grade

    faction = _optional_str(mapping.get("faction"), f"{path}.faction")

    # “仙人”：接受 true/false 布尔或 是/否/true/false 文本；缺省为否。
    immortal = mapping.get("immortal", False)
    if isinstance(immortal, str):
        immortal_normalized = immortal.strip().lower()
        if immortal_normalized in ("是", "true", "1", "yes"):
            immortal = True
        elif immortal_normalized in ("否", "false", "0", "no", ""):
            immortal = False
        else:
            _fail(f"{path}.immortal", "必须是 是 / 否（或 true/false）")
    if not isinstance(immortal, bool):
        _fail(f"{path}.immortal", "必须是 是 / 否（或 true/false）")

    inherent_raw = mapping.get("inherent_skill")
    inherent_skill = (
        None
        if inherent_raw is None
        else parse_skill_spec(
            inherent_raw, f"{path}.inherent_skill", skill_library
        )
    )

    carried_raw = _require_list(
        mapping.get("carried_skills", []), f"{path}.carried_skills"
    )
    if len(carried_raw) > MAX_CARRIED_SKILLS:
        _fail(
            f"{path}.carried_skills",
            f"每名武将最多 {MAX_CARRIED_SKILLS} 个携带战法"
            "（自带战法固定占用第 1 槽，共 3 槽）",
        )
    carried_skills = tuple(
        parse_skill_spec(entry, f"{path}.carried_skills[{i}]", skill_library)
        for i, entry in enumerate(carried_raw)
    )

    slot_entries: list[tuple[str, SkillSpec]] = []
    if inherent_skill is not None:
        slot_entries.append((f"{path}.inherent_skill", inherent_skill))
    slot_entries.extend(
        (f"{path}.carried_skills[{i}]", spec)
        for i, spec in enumerate(carried_skills)
    )

    seen_ids: set[str] = set()
    for label, skill in slot_entries:
        if skill.skill_id in seen_ids:
            _fail(label, f"重复的战法 ID：{skill.skill_id}")
        seen_ids.add(skill.skill_id)

    return GeneralConfig(
        name=name,
        position=position,
        troops=troops,
        attack=attack,
        defense=defense,
        speed=speed,
        intelligence=intelligence,
        charisma=charisma,
        politics=politics,
        level=level,
        morale=morale,
        troop_type=troop_type,
        troop_aptitude=troop_aptitude,
        aptitudes=aptitudes,
        command_cost=command_cost,
        faction=faction,
        inherent_skill=inherent_skill,
        carried_skills=carried_skills,
        star=star,
        advancement=advancement,
        allocated_attributes=allocated_attributes,
        immortal=immortal,
    )


def parse_team(
    raw: Any,
    path: str,
    default_team_id: str,
    general_library: dict[str, Any] | None = None,
    skill_library: dict[str, Any] | None = None,
) -> TeamConfig:
    mapping = _require_mapping(raw, path)

    team_id = _optional_str(mapping.get("team_id"), f"{path}.team_id") or default_team_id

    generals_raw = _require_list(mapping.get("generals"), f"{path}.generals")
    if not 1 <= len(generals_raw) <= MAX_GENERALS_PER_TEAM:
        _fail(f"{path}.generals", f"每队必须有 1-{MAX_GENERALS_PER_TEAM} 名武将")

    generals = tuple(
        parse_general(
            entry,
            f"{path}.generals[{i}]",
            general_library,
            skill_library,
        )
        for i, entry in enumerate(generals_raw)
    )

    commanders = [g for g in generals if g.position == "COMMANDER"]
    if len(commanders) != 1:
        _fail(f"{path}.generals", "必须有且仅有一名 position=COMMANDER 的主将")

    used_positions = [g.position for g in generals]
    if len(set(used_positions)) != len(used_positions):
        _fail(f"{path}.generals", "阵容位置重复")
    expected = set(POSITION_NAMES[: len(generals)])
    if set(used_positions) != expected:
        _fail(
            f"{path}.generals",
            f"{len(generals)} 人队伍的位置必须是 {sorted(expected)}",
        )

    return TeamConfig(team_id=team_id, generals=generals)


def _parse_library(
    raw: Any, path: str, *, forbid_base: bool = False
) -> dict[str, Any]:
    """解析 skill_library / general_library（键 → 对象）。"""

    if raw is None:
        return {}
    mapping = _require_mapping(raw, path)
    for key, value in mapping.items():
        if not isinstance(key, str) or not key.strip():
            _fail(path, "库的键必须是非空字符串")
        entry = _require_mapping(value, f"{path}.{key}")
        if forbid_base and "base" in entry:
            _fail(f"{path}.{key}", "武将模板中不能再次使用 base（禁止模板链）")
    return dict(mapping)


def parse_bond(raw: Any, path: str) -> BondConfig:
    mapping = _require_mapping(raw, path)
    bond_id = _require_str(mapping.get("id"), f"{path}.id")
    members_raw = _require_list(mapping.get("members"), f"{path}.members")
    members = tuple(
        _require_str(entry, f"{path}.members[{i}]")
        for i, entry in enumerate(members_raw)
    )
    if not members:
        _fail(f"{path}.members", "至少需要 1 名成员")
    if len(set(members)) != len(members):
        _fail(f"{path}.members", "成员不能重复")

    bonuses = {
        "attack": _require_number(mapping.get("attack", 0.0), f"{path}.attack"),
        "defense": _require_number(mapping.get("defense", 0.0), f"{path}.defense"),
        "speed": _require_number(mapping.get("speed", 0.0), f"{path}.speed"),
        "intelligence": _require_number(
            mapping.get("intelligence", 0.0), f"{path}.intelligence"
        ),
    }

    states_raw = _require_list(mapping.get("apply_states", []), f"{path}.apply_states")
    apply_states = tuple(
        parse_state_spec(entry, f"{path}.apply_states[{i}]")
        for i, entry in enumerate(states_raw)
    )
    if any(state.bonus for state in apply_states):
        _fail(
            f"{path}.apply_states",
            "缘分 apply_states 不支持 bonus；bonus 只支持 actions 中的 state 动作",
        )

    if all(value == 0 for value in bonuses.values()) and not apply_states:
        _fail(path, "缘分至少需要一项非零属性加成或一个 apply_states")

    return BondConfig(
        bond_id=bond_id,
        members=members,
        attack=bonuses["attack"],
        defense=bonuses["defense"],
        speed=bonuses["speed"],
        intelligence=bonuses["intelligence"],
        apply_states=apply_states,
    )


def _parse_aptitude_rates(raw: Any) -> dict[str, float]:
    rates = dict(DEFAULT_APTITUDE_RATES)
    if raw is None:
        return rates
    mapping = _require_mapping(raw, "$.aptitude_rates")
    for key, value in mapping.items():
        grade = str(key).upper()
        if grade not in TROOP_APTITUDE_NAMES:
            _fail(
                f"$.aptitude_rates.{key}",
                f"适性必须是 {TROOP_APTITUDE_NAMES} 之一",
            )
        rates[grade] = _require_number(
            value, f"$.aptitude_rates.{key}", minimum=0.0
        )
    return rates


def _parse_troop_counters(raw: Any) -> tuple[tuple[str, str], ...]:
    if raw is None:
        return DEFAULT_TROOP_COUNTERS
    entries = _require_list(raw, "$.troop_counters")
    relations: list[tuple[str, str]] = []
    seen: set[frozenset[str]] = set()
    for index, entry in enumerate(entries):
        pair = _require_list(entry, f"$.troop_counters[{index}]")
        if len(pair) != 2:
            _fail(f"$.troop_counters[{index}]", "必须写成 [克制方, 被克方]")
        attacker = _require_str(pair[0], f"$.troop_counters[{index}][0]").upper()
        defender = _require_str(pair[1], f"$.troop_counters[{index}][1]").upper()
        for side in (attacker, defender):
            if side not in TROOP_TYPE_NAMES:
                _fail(f"$.troop_counters[{index}]", f"兵种必须是 {TROOP_TYPE_NAMES} 之一")
        if attacker == defender:
            _fail(f"$.troop_counters[{index}]", "克制双方不能是同一兵种")
        if {attacker, defender} == {"SPEAR", "CAVALRY"}:
            _fail(
                f"$.troop_counters[{index}]",
                "枪↔骑克制已由引擎基础伤害公式实现，请勿重复配置",
            )
        pair_key = frozenset({attacker, defender})
        if pair_key in seen:
            _fail(f"$.troop_counters[{index}]", "重复的克制关系")
        seen.add(pair_key)
        relations.append((attacker, defender))
    return tuple(relations)


def _validate_bonds(bonds: tuple[BondConfig, ...], teams: tuple[TeamConfig, ...]) -> None:
    names_by_team = {
        team.team_id: {general.name for general in team.generals}
        for team in teams
    }
    all_names = set().union(*names_by_team.values())
    seen: set[str] = set()
    for bond in bonds:
        if bond.bond_id in seen:
            _fail("$.bonds", f"重复的缘分 ID：{bond.bond_id}")
        seen.add(bond.bond_id)

        missing = [name for name in bond.members if name not in all_names]
        if missing:
            _fail("$.bonds", f"缘分 {bond.bond_id} 的成员不存在：{missing}")

        same_team = [
            team_id
            for team_id, names in names_by_team.items()
            if set(bond.members) <= names
        ]
        if not same_team:
            _fail(
                "$.bonds",
                f"缘分 {bond.bond_id} 的成员必须全部在同一支队伍中",
            )


def _validate_command_cost(
    teams: tuple[TeamConfig, ...], max_command_cost: int | None
) -> None:
    if max_command_cost is None:
        return
    for team in teams:
        costs = [
            general.command_cost
            for general in team.generals
            if general.command_cost is not None
        ]
        if not costs:
            continue
        total = sum(costs)
        if total > max_command_cost:
            _fail(
                "$.teams",
                f"队伍 {team.team_id} 御值合计 {total} 超过上限 {max_command_cost}",
            )


def parse_config(raw: Any) -> BattleConfig:
    """把已解析的 JSON 对象转换成 BattleConfig。"""

    root = _require_mapping(raw, "$")
    max_rounds = _require_int(root.get("max_rounds", 8), "$.max_rounds", minimum=1)
    battle_id = _optional_str(root.get("battle_id"), "$.battle_id") or "arena-battle"

    skill_library = _parse_library(root.get("skill_library"), "$.skill_library")
    general_library = _parse_library(
        root.get("general_library"), "$.general_library", forbid_base=True
    )

    max_command_cost = root.get("max_command_cost")
    if max_command_cost is not None:
        max_command_cost = _require_int(
            max_command_cost, "$.max_command_cost", minimum=1
        )

    bonds_raw = _require_list(root.get("bonds", []), "$.bonds")
    bonds = tuple(
        parse_bond(entry, f"$.bonds[{i}]") for i, entry in enumerate(bonds_raw)
    )

    aptitude_rates = _parse_aptitude_rates(root.get("aptitude_rates"))
    troop_counters = _parse_troop_counters(root.get("troop_counters"))
    counter_rate = _require_number(
        root.get("counter_rate", 0.12),
        "$.counter_rate",
        minimum=0.0,
        maximum=0.9,
    )

    teams_raw = _require_list(root.get("teams"), "$.teams")
    if len(teams_raw) != 2:
        _fail("$.teams", f"对战必须恰好包含 2 支队伍，实际为 {len(teams_raw)}")

    teams = tuple(
        parse_team(
            entry,
            f"$.teams[{i}]",
            default_team_id=("A", "B")[i],
            general_library=general_library,
            skill_library=skill_library,
        )
        for i, entry in enumerate(teams_raw)
    )
    if teams[0].team_id == teams[1].team_id:
        _fail("$.teams", f"两支队伍的 team_id 不能相同：{teams[0].team_id}")

    _validate_bonds(bonds, teams)
    _validate_command_cost(teams, max_command_cost)

    return BattleConfig(
        teams=teams,
        max_rounds=max_rounds,
        battle_id=battle_id,
        bonds=bonds,
        max_command_cost=max_command_cost,
        aptitude_rates=aptitude_rates,
        troop_counters=troop_counters,
        counter_rate=counter_rate,
    )


def load_config(
    path: str | Path,
    *,
    data_dir: str | Path | None = None,
    include_data: bool = True,
) -> BattleConfig:
    """从 JSON 文件加载配置，并合并 data/ 中的正式武将/战法库。

    样例只负责队伍与引用 ID；data/ 是正式数据的唯一来源。传入
    ``include_data=False`` 可只解析文件本身（用于迁移/测试）。
    """

    file_path = Path(path)
    if not file_path.is_file():
        raise ConfigError(f"配置文件不存在：{file_path}")

    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{file_path} JSON 解析失败：{exc}") from exc

    if include_data:
        try:
            raw = merge_config_with_data(
                raw, data_dir=data_dir or DATA_DIR
            )
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
    return parse_config(raw)


def coerce_config(source: BattleConfig | dict | str | Path) -> BattleConfig:
    """把 BattleConfig / JSON 字典 / 配置文件路径统一转换成 BattleConfig。"""

    if isinstance(source, BattleConfig):
        return source
    if isinstance(source, dict):
        try:
            return parse_config(merge_config_with_data(source))
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
    if isinstance(source, (str, Path)):
        return load_config(source)
    raise TypeError(
        "config 必须是 BattleConfig、JSON 字典或配置文件路径，"
        f"实际为 {type(source).__name__}"
    )

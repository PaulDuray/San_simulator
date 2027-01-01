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

import copy
import json
import math
import re
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .action_specs import (
    AdvantageStateActionSpec,
    AdvantageStateBranchSpec,
    AttributeActionSpec,
    BonusSpec,
    BONUS_STACK_MODE_NAMES,
    SettleDotActionSpec,
    CancelActiveSkillActionSpec,
    CleanseActionSpec,
    ConditionalActionSpec,
    ConditionalBranchSpec,
    CopyStateActionSpec,
    DispelActionSpec,
    EchoSkillDamageActionSpec,
    EchoSkillActionActionSpec,
    ForceCastActionSpec,
    GroupActionSpec,
    HealByDamageActionSpec,
    NormalAttackActionSpec,
    DuelActionSpec,
    TargetEntrySpec,
    RATE_BONUS_SOURCE_NAMES,
    DistributeStateActionSpec,
    RedirectNormalAttackActionSpec,
    RedirectSkillTargetsActionSpec,
    RemoveStateActionSpec,
    RepeatActionSpec,
    RepeatPerDotTypeActionSpec,
    StackLayerDamageActionSpec,
    StealActionSpec,
    TransferActionSpec,
    TransferPrioritySpec,
    TransferPriorityStepSpec,
    TriggerConditionsSpec,
    TriggerSpec,
)
from .unit_labels import UNIT_LABEL_NAMES
from .equipment import WEAPON_KIND_IDS  # v5.39 P1：weapon_kind 校验
from .activation_rules import (
    ARENA_ACTIVATION_STATE_IDS,
    ARENA_ACTIVATION_UP_STATE_ID,
)
from .damage_rules import (
    ARENA_FINAL_DOWN_STATE_ID,
    ARENA_FINAL_INCOMING_DOWN_STATE_ID,
    ARENA_FINAL_STATE_IDS,
    ARENA_FLAT_REDUCTION_STATE_ID,
    ARENA_INCOMING_DOWN_STATE_ID,
    ARENA_INCOMING_UP_STATE_ID,
    ARENA_INCREASE_STATE_IDS,
    ARENA_MODIFIER_STATE_IDS,
    ARENA_OUTGOING_DOWN_STATE_ID,
    ARENA_OUTGOING_UP_STATE_ID,
    ARENA_REDUCTION_STATE_IDS,
    LEGACY_ARENA_MOD_SPLIT,
)
from .data_store import DATA_DIR, merge_config_with_data
from .special_states import (
    EFFECT_DAMAGE_DEALT_UP as SPECIAL_EFFECT_DAMAGE_DEALT_UP,
    EFFECT_DAMAGE_TAKEN_UP as SPECIAL_EFFECT_DAMAGE_TAKEN_UP,
    EFFECT_DAMAGE_RATE_TAKEN_UP as SPECIAL_EFFECT_DAMAGE_RATE_TAKEN_UP,
    EFFECT_DAMAGE_RECEIVED_DOWN as SPECIAL_EFFECT_DAMAGE_RECEIVED_DOWN,
    EFFECT_ATTRIBUTE_UP as SPECIAL_EFFECT_ATTRIBUTE_UP,
    EFFECT_ACTION_START_DAMAGE as SPECIAL_EFFECT_ACTION_START_DAMAGE,
    EFFECT_ACTION_START_DAMAGE_BRANCH as SPECIAL_EFFECT_ACTION_START_BRANCH,
    EFFECT_TRACK_DAMAGE_TAKEN as SPECIAL_EFFECT_TRACK_DAMAGE_TAKEN,
    EFFECT_CONTROL as SPECIAL_EFFECT_CONTROL,
    EFFECT_HEALING_TRANSFER as SPECIAL_EFFECT_HEALING_TRANSFER,
    EFFECT_IMMUNITY as SPECIAL_EFFECT_IMMUNITY,
    EFFECT_RECEIVED_RECOVERY_UP as SPECIAL_EFFECT_RECEIVED_RECOVERY_UP,
    EFFECT_ACTIVATION_RATE_UP as SPECIAL_EFFECT_ACTIVATION_RATE_UP,
    EFFECT_PIERCE_ON_DAMAGE as SPECIAL_EFFECT_PIERCE_ON_DAMAGE,
    EFFECT_DOT_PENALTY as SPECIAL_EFFECT_DOT_PENALTY,
    EFFECT_DAMAGE_DEFERRAL as SPECIAL_EFFECT_DAMAGE_DEFERRAL,
    EFFECT_STATES_WHILE_STATE as SPECIAL_EFFECT_STATES_WHILE_STATE,
    SPECIAL_DAMAGE_TYPE_NAMES,
    ACTION_START_PHASES,
    DEFAULT_ACTION_START_PHASE,
    HEAL_TRANSFER_STATE_ID,
    IMMUNITY_STATE_ID,
    SPECIAL_ACTIVATION_SKILL_SLOTS,
    SPECIAL_ACTIVATION_SKILL_TYPES,
    SPECIAL_ATTRIBUTE_NAMES,
    SPECIAL_CONTROL_TYPES,
    SPECIAL_DAMAGE_FILTER_NAMES,
    SPECIAL_EFFECT_KINDS,
    SPECIAL_TRANSFER_TARGET_MODES,
    SpecialStateDef,
    SpecialStateEffect,
    get_special_state_def,
    parse_string_list_field,
    register_special_state_def,
    special_state_scaling_attributes,
)
from .removability import default_removable_for_source
from .targeting import (
    ARENA_TARGET_MODE_NAMES,
    canonical_target_name,
    is_known_arena_target_mode,
)
from .meters import LIVE_METERS, METER_NAMES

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
# 持续伤害状态（DOT）额外支持的 damage_type（本地口径，十面埋伏）：
# 施加时按攻方武力/智力较高者路由（兵刃防统率 / 谋略防智力），与叛逃
# 默认路由同语义——引擎 capture 侧经 arena_dot_damage_types 哨兵消费。
# 不开放给普通 damage 动作以外的通道（arena_* 增减伤状态仍只收基础两值）。
DOT_DAMAGE_TYPE_NAMES = DAMAGE_TYPE_NAMES + (
    "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
)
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
    "DEFENSE_DIFFERENCE",
    "TROOPS",
    "LEVEL",
    # v5.35：已损失兵力占最大兵力的比例（0-1；集智「受已损失兵力影响」，
    # 因子 a=1/b=1 时倍率 = 1 + 比例，满损翻倍）。
    "TROOPS_LOST",
    # v5.35：战前随机比例（枭姬「魅力的 10%-50%」）——每场战斗掷一次，
    # 同场所有消费点共用同一掷点（缓存于 context.metadata，见 scaling.py）。
    "RANDOM_RATIO",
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
    "LEADERSHIP_DIFFERENCE": "DEFENSE_DIFFERENCE",
    "COMMAND_DIFFERENCE": "DEFENSE_DIFFERENCE",
}

MAX_GENERALS_PER_TEAM = 3
MAX_SKILLS_PER_GENERAL = 3
MAX_CARRIED_SKILLS = 2
# v5.34（装备特技槽扩容）：引擎装备槽扩为 EQUIPMENT_1..8 共 8 个
# （builder._SLOTS；每将 4 件装备 × 每件 2 特技），超出的特技没有可注册
# 的槽位——解析期显式拒绝，避免深层 IndexError。
MAX_EQUIPMENT_SKILLS = 8
# v5.35（装备阶段）：装备载荷 attributes 允许的六维键（与
# equipment.ATTRIBUTE_ORDER 一致）。
_EQUIPMENT_ATTRIBUTE_KEYS = frozenset(
    {"attack", "defense", "intelligence", "speed", "politics", "charisma"}
)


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


def _require_gender(raw: Any, path: str) -> str:
    """性别标签（v4.96 魅惑）：只接受 FEMALE / MALE（大小写不敏感）。"""
    value = _require_str(raw, path).upper()
    if value not in ("FEMALE", "MALE"):
        _fail(path, "必须是 FEMALE / MALE")
    return value


def _require_weapon_kinds(raw: Any, path: str) -> tuple[str, ...]:
    """武器种类条件（v5.39 P1）：字符串或非空字符串数组，任一匹配即真。

    合法取值 = 五类 id（sword / blade / pole / bow / other，大小写不
    敏感）加 ``"none"``（未装备武器）；缺省 / 未写返回空元组 = 不筛。
    """

    if raw is None:
        return ()
    values: list[Any]
    if isinstance(raw, str):
        values = [raw]
    elif isinstance(raw, list):
        if not raw:
            _fail(path, "应为非空字符串数组")
        values = raw
    else:
        _fail(path, "应为字符串或非空字符串数组")
    kinds: list[str] = []
    for index, item in enumerate(values):
        if not isinstance(item, str) or not item.strip():
            _fail(f"{path}[{index}]", "应为非空字符串")
        value = item.strip().lower()
        if value != "none" and value not in WEAPON_KIND_IDS:
            _fail(
                path,
                "必须是武器种类："
                + " / ".join((*WEAPON_KIND_IDS, "none")),
            )
        kinds.append(value)
    return tuple(kinds)


def _require_position(raw: Any, path: str) -> str:
    """位置条件（v4.96 肉身铁壁）：COMMANDER / NOT_COMMANDER。"""
    value = _require_str(raw, path).upper()
    if value not in ("COMMANDER", "NOT_COMMANDER"):
        _fail(path, "必须是 COMMANDER / NOT_COMMANDER")
    return value


def _require_highest_attribute(raw: Any, path: str) -> str:
    """属性最高条件（v5.35 闭月）：六维之一。"""
    value = _require_str(raw, path).upper()
    if value not in (
        "ATTACK",
        "DEFENSE",
        "SPEED",
        "INTELLIGENCE",
        "CHARISMA",
        "POLITICS",
    ):
        _fail(
            path,
            "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE / "
            "CHARISMA / POLITICS 之一",
        )
    return value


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


def _optional_probability(raw: Any, path: str) -> float | None:
    if raw is None:
        return None
    return _require_number(raw, path, minimum=0.0, maximum=1.0)


def _parse_troop_type(raw: Any, path: str) -> str:
    value = _require_str(raw, path).upper()
    if value not in TROOP_TYPE_NAMES:
        _fail(path, f"必须是 {TROOP_TYPE_NAMES} 之一")
    return value


@dataclass(frozen=True, slots=True)
class AttributeScaling:
    """属性影响：``倍率 = ((属性值 + a) / b) × c``。

    配置了 scaling 时 ``a`` / ``b`` 必填；``b`` 必须大于 0。``c`` 可省略，
    默认 1；``c=0`` 表示该 scaling 不生效（不缩放直接读原始值，倍率按
    恒等 1 处理，2026-12-20 用户口径）。``a`` 可以为负数；支持小数、
    直接参与计算（2026-11-17 起不再向上取整）。最终倍率最低为 0。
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
        # c=0（2026-12-20 用户口径）：该 scaling 不生效（不缩放直接读
        # 原始值），由求值入口按恒等倍率 1.0 处理，这里不再拒绝。
        # 2026-11-17：a 支持小数（不再向上取整；历史数据 a 均为整数，
        # 行为不变）。B/C 保留原值。
        object.__setattr__(self, "a", a)
        object.__setattr__(self, "b", b)
        object.__setattr__(self, "c", c)

    def factor(self, value: float) -> float:
        ratio = (float(value) + self.a) / self.b
        return max(0.0, ratio * self.c)


SCALING_COMBINE_MODES = ("add", "multiply")


@dataclass(frozen=True, slots=True)
class ScalingGroup:
    """多属性缩放组（v4.72，2026-11-30 用户口径）。

    JSON 三种等价写法（``parse_attribute_scaling`` 统一解析）：

    - 单对象 ``{"attribute","a","b","c"}`` → 单个 ``AttributeScaling``；
    - 裸数组 ``[{...}, {...}]`` → ``combine="add"``（缺省，与 v4.61 起的
      概率类数组写法行为一致）；
    - ``{"combine": "add"|"multiply", "factors": [{...}, {...}]}`` → 显式
      组合方式（``combine`` 省略时缺省 ``add``）。

    每个 factor 仍是 ``((属性 + a) / b) × c``；组只负责把各 factor 合成
    **一个倍率**（相加 = Σfactor，相乘 = Πfactor）。``原值 × 倍率 + 加成``
    再夹 cap / floor 的顺序由各消费点负责，组不参与。
    """

    factors: tuple[AttributeScaling, ...]
    combine: str = "add"

    def __post_init__(self) -> None:
        if self.combine not in SCALING_COMBINE_MODES:
            raise ValueError(
                f"scaling.combine must be one of {SCALING_COMBINE_MODES}"
            )
        if not self.factors:
            raise ValueError("scaling.factors must not be empty")

    def combine_factors(self, factor_values) -> float:
        """把各 factor 已算好的倍率按 ``combine`` 合成。"""

        values = [float(value) for value in factor_values]
        if self.combine == "multiply":
            result = 1.0
            for value in values:
                result *= value
            return result
        return sum(values)


@dataclass(frozen=True, slots=True)
class LabelAttributeSpec:
    """对带指定武将标签的**我方（含自身）**单位施加属性增减（v5.35 道纲）。

    目标 = 施加者所在队伍中带 ``labels`` 任一标签的单位（黄巾军 / 仙人
    集合由 builder 写入 context.metadata，经 unit_labels.unit_has_label
    判定）；数值口径与 attribute 动作一致：``amount × scaling``（施加时
    冻结，缩放读施加者实时属性）。
    """

    labels: tuple[str, ...]
    attribute: str
    amount: float
    mode: str = "flat"
    scaling: AttributeScaling | ScalingGroup | None = None
    duration_rounds: int = 1
    max_stacks: int | None = None
    stack_group: str | None = None
    removable: bool | None = None


@dataclass(frozen=True, slots=True)
class CoefficientBonusSpec:
    """伤害系数按「累计量 × 进度」加成（v4.59，2026-11-28 用户口径）。

    加成 = ``min(cap, per_unit × 进度)``，并入伤害率后再参与属性缩放。
    累计量（``meter``）是只增不减的公共存储（见 ``meters.py``）；进度 =
    当前读数 − 本动作进度账本的读数（下限 0）。``consume=True`` 表示
    "触发后重置累计进度"：触发后把本动作的账本推进到触发前读数——多个
    战法共用同一累计量互不干扰，镜像对局各算各的。

    - ``meter``：累计量取值（见 ``meters.METER_NAMES``）；v4.70 起新增即时量
      ``troops_lost``（当前已损失兵力，不走进度账本、不能 ``consume``）；
    - ``scope``：``UNIT``（缺省，只算执行者本人的贡献）/ ``TEAM``（执行者
      所在队伍全体的贡献，含已阵亡）/ ``TARGET``（v4.70，仅治疗动作：读
      **被治疗者**的量，逐目标计算）；
    - ``state_id``：仅 ``meter="state_applied"`` 时必填（要数的状态）；
    - ``source_skill``：仅 ``state_applied`` 可用；``SELF``（缺省，只数本
      战法施加的）/ ``ANY`` / 指定战法 ID。
    """

    meter: str
    per_unit: float
    scope: str = "UNIT"
    cap: float | None = None
    consume: bool = False
    state_id: str | None = None
    source_skill: str = "SELF"


@dataclass(frozen=True, slots=True)
class DamageSpec:
    """一次伤害效果：伤害性质 + 系数 + 可选的最终增减伤与目标覆盖。"""

    damage_type: str = "WEAPON"
    coefficient: float = 1.0
    final_rate: float | None = None
    target_mode: str | None = None
    target_count: int | None = None
    # 目标数量上限（target_count 写 [min, max] 范围时 ≥ target_count；
    # 每次执行在 [min, max] 内均匀随机取 N 个目标，鹰视狼顾 1-2 个口径）。
    target_count_max: int | None = None
    scaling: AttributeScaling | ScalingGroup | None = None
    # 攻方属性覆盖（2026-11-28 本地口径）：基础伤害公式的攻方属性改用
    # 该属性（读实时值）；不写时按伤害类型（兵刃武力/谋略智力）。防方
    # 属性不变。与 ATTRIBUTELESS 互斥。注意：描述里的"伤害率xx，受a影响"
    # 一律用 scaling 表达，本字段仅用于描述明确要求"攻方属性换属性"的
    # 特殊战法（当前无此战法，为后续预留）。
    attacker_attribute: str | None = None
    additive_damage: float = 0.0
    additive_attribute: str | None = None
    additive_ratio: float = 0.0
    # 伤害系数按「累计量 × 进度」加成（v4.59）。仅 actions / triggers 中的
    # damage 动作消费；effects 内联伤害忽略此字段。
    coefficient_bonus: CoefficientBonusSpec | None = None
    # 无视防御（承天靖世口径）：基础伤害公式不取防方属性。
    ignore_defense: bool = False
    # 附加动作（v5.14）：挂在「造成/受到伤害后」的动作列表——伤害真实发生
    # （实际损兵 > 0，或抵御把伤害降为 0）后执行，目标恒继承本次伤害的
    # 实际目标（护卫转移后为护卫来源）。被规避 / 免伤 / 减到 0 不执行。
    # 原生 damage 条目与 actions 的 damage 动作同款。
    follow_up: tuple = ()
    # 附加动作整批判定概率（v5.40，大陨石术陨石段口径）：None = 未写
    # （follow_up 逐伤害执行、不去重，v5.14 行为不变）。写了该键时在目标
    # 循环之前对本次伤害动作判定一次，中了则每个**实际受伤单位**
    # （resolution.damage.target_id，护卫转移后即护卫来源）各执行一次
    # follow_up，同一次伤害动作里同一单位承接多次伤害只执行第一次；
    # 未中则全部不执行。JSON 键名 follow_up_chance（0–1）与兄弟键
    # follow_up_chance_scaling / _cap / _floor（v4.61 概率类统一写法）；
    # 字段沿用通用名 chance_scaling / chance_cap / chance_floor 以复用
    # 执行侧 _action_chance（与 group 的 chance_all 共用兄弟键同例）。
    follow_up_chance: float | None = None
    chance_scaling: Any = None
    chance_cap: float | None = None
    chance_floor: float | None = None


@dataclass(frozen=True, slots=True)
class RateCountSpec:
    """状态数值 ×（指定阵营的指定类型战法总数）（v4.55，国之桢干）。

    乘在 `rate` 的缩放与 cap/floor 截取**之后**；总数为 0 时不施加该状态。
    计数口径：按携带人次计（敌方两人带同名战法算 2 个），自带 + 携带都算。
    """

    side: str = "ENEMY"
    skill_types: tuple[str, ...] = ("COMMAND", "PASSIVE")


@dataclass(frozen=True, slots=True)
class LoseTroopsActionSpec:
    """非伤害直接扣兵（v5.35，冲阵 / 踩踏口径）。

    目标直接损失 ``ceil(coefficient × attribute 实时值)`` 点兵力：不走伤害
    公式、不触发受击类效果、不发布 DAMAGE_DEALT（走引擎
    ``TroopSystem.apply_direct_loss`` 的"非伤害扣兵"通道，100% 进伤兵池，
    最低扣到 0）。``attribute`` 是执行者（动作施法者）的属性 basis，
    缺省 SPEED（"损失量为速度的 X%"），读**实时值**（含属性增减状态修正，
    与「受 X 影响」缩放同口径；2026-12-26 主会话返工，原实现误用原始值）。

    生效概率 ``chance`` 与其它概率类基键同约定（v4.61）：支持
    ``chance_scaling`` / ``chance_cap`` / ``chance_floor`` 三个兄弟键，
    经 ``unit_chance`` 统一入口按执行者实时属性求值后再掷骰
    （2026-12-26 主会话二次返工：不得对裸 chance 掷骰）。
    """

    target_mode: str
    coefficient: float
    attribute: str = "SPEED"
    chance: float = 1.0
    chance_scaling: Any = None
    chance_cap: float | None = None
    chance_floor: float | None = None


@dataclass(frozen=True, slots=True)
class RegisterStateModifierActionSpec:
    """登记状态施加修饰器（v5.35，行雨 / 济世 / 机巧 / 奇算 / 乔装 / 奇门 /
    长虑口径）。

    执行时把修饰条目写进执行者的 metadata（整场有效），后续状态施加点
    （``action_executor`` 的目标改写 / 持续回合增量 / 概率增量 / 比例乘子）
    按过滤条件读取。**只对登记之后的施加生效**：战前顺序里被动阶段先于
    装备阶段，被动型战法在战前已施加的状态吃不到修饰（库里相关自带战法
    均为指挥，都在装备阶段之后生效；2026-12-26 主会话确认口径）。过滤
    字段：``state_ids``（匹配被施加状态）、
    ``source_skill_ids``（匹配来源战法 id）、``skill_slot``（匹配来源战法
    槽位，INHERENT / LEARNED_1 / LEARNED_2）、``target_label``（目标武将
    标签，如 immortal）。操作字段必须恰好声明一个：

    - ``duration_add``：``{"min": m, "max": n}`` 每次匹配施加时独立均匀掷
      [m, n] 加到持续回合上（行雨）；
    - ``target_all_team``：true = 目标改写为我军全体存活单位（济世）；
    - ``target_random_team``：N = 目标改写为随机 N 名我军（机巧）；
    - ``effect_chance_add``：效果判定成功概率加 N 个百分点（奇算 / 奇门）；
    - ``apply_chance_add``：施加概率加 N 个百分点（乔装）——只对控制状态
      （``removability.CONTROL_STATE_IDS`` 的 12 个控制状态）生效；
    - ``rate_multiply``：状态幅度乘子（长虑，攻心比例相对 ×1.30）。

    可选 ``note``（字符串，v5.35 主会话实测返工）：这类动作没有立即可见的
    效果事件，装备槽战法发动行「X 发动特技【Y】」后面会没有效果子句——
    写了 ``note`` 就把它作为本次发动的效果子句并入发动行（如济世
    「本场【青囊】改为以我军全体为目标」）；文案写在定义 JSON 里。非装备
    槽战法使用该动作时 ``note`` 按普通说明行输出。
    """

    state_ids: tuple[str, ...] | None = None
    source_skill_ids: tuple[str, ...] | None = None
    skill_slot: str | None = None
    target_label: str | None = None
    duration_min: int | None = None
    duration_max: int | None = None
    target_all_team: bool = False
    target_random_team_count: int | None = None
    effect_chance_add: float | None = None
    apply_chance_add: float | None = None
    rate_multiplier: float | None = None
    note: str | None = None


@dataclass(frozen=True, slots=True)
class StateSpec:
    """一次状态施加效果（可单独指定目标）。"""

    state_id: str
    expires_round: int | None = None
    expires_phase: str | None = None
    # v5.35（奸雄装备特技）：「到持有者本人行动结束到期」——true 时不写
    # expires_round / expires_phase（含 duration / duration_phase），落地为
    # 引擎 HOLDER_ACTION_END 生命周期（持有者 UNIT_ACTION_END 移除）。
    expires_action_end: bool = False
    continuous_damage_coefficient: float | None = None
    chance: float = 1.0
    chance_cap: float | None = None
    chance_floor: float | None = None
    # 施加概率的来源加成数组（ADVANCEMENT / COLLECTION / DYNAMIC）。
    chance_bonus: tuple[BonusSpec, ...] = ()
    rate: float | None = None
    # 增减伤幅度的来源加成数组（仅 arena_* 增减伤状态使用）。
    rate_bonus: tuple[BonusSpec, ...] = ()
    # 状态数值 ×（指定阵营的指定类型战法总数）（v4.55 国之桢干）；
    # 乘在缩放与 cap/floor 截取之后，总数 0 → 不施加。
    rate_count: RateCountSpec | None = None
    # 急救等恢复状态的恢复模型：TREATMENT（治疗公式）/ DAMAGE_RATIO（实际损兵比例）。
    recovery_model: str | None = None
    # 治疗公式的影响属性；只对恢复类状态生效，缺省时按 0 处理。
    attribute: str | None = None
    # 可选：仅对 WEAPON / STRATEGY 中的一种伤害类型生效；None 表示全部。
    damage_type: str | None = None
    # 可选生效条件（仅 arena_outgoing_up / arena_outgoing_down 支持，
    # 2026-11-21 功不唐捐口径）："inherit_skill" = 只对自带槽战法
    # 造成的伤害生效；与 damage_type 叠加过滤。
    requirement: str | None = None
    # 可选：只对指定战法类型（SkillType 名）战法造成的伤害生效
    # （2026-12-20 奇兵间道口径）；空元组 = 不限。仅 arena_* 增减伤状态支持。
    skill_types: tuple[str, ...] = ()
    removable: bool | None = None
    target_mode: str | None = None
    target_count: int | None = None
    # v4.97：仅 state 动作——target_count 写 [最小, 最大] 区间时承载上限
    # （执行时随机取数，与 damage 动作同口径）；条目级（apply_states 等）
    # 维持只收整数。
    target_count_max: int | None = None
    skill_type: str | None = None
    skill_slot: str | None = None
    # v5.35（玉玺）：仅 arena_activation_up——准备战法适用的另一档幅度
    # （符命自立「主动战法发动几率 25%、准备战法 35%」两档口径）。
    prepared_rate: float | None = None
    # 施加组标签（2026-11-26）：同标签的多个状态动作被当作"同一个状态"
    # ——刚毅/洞察只判定一次（整组成或整组败），净化/转移整组处理。
    # 例："施加缴械和技穷"写两个 state 动作并打同一标签。
    admission_group: str | None = None
    # v5.34（天命）：目标筛选——只对与施加者（触发器拥有者）阵营相同的
    # 单位生效（含施加者自己）。配 ALL_TEAM 等队伍目标表达式使用；
    # 缺省 False = 不过滤（既有战法行为不变）。阵营缺失按空串比较。
    same_faction_as_owner: bool = False
    # 仅 arena_activation_up：可选的“跳过 1 回合准备”概率（锦囊妙计）。
    # 仅 jin_nang：非主将来源的跳过准备概率（主将用 commander_skip_prepare_chance）。
    skip_prepare_chance: float | None = None
    skip_prepare_chance_scaling: Any = None
    skip_prepare_chance_cap: float | None = None
    skip_prepare_chance_floor: float | None = None
    # 仅 arena_activation_up（v5.35 劈风）：true = 只对准备战法的发动判定生效。
    prepared_only: bool = False
    # 仅 arena_flat_reduction（v5.35 祝福）：固定减伤点数（10 = 减 10 点）。
    amount: float | None = None
    # ---- 仅 jin_nang（锦囊）：行动开始奇偶判定 + 发动率提高 ----
    # 以下原生概率参数的 _scaling / _cap / _floor（v4.61）在状态施加时
    # 按施加者属性求值并冻结进参数（与 jin_nang 奇偶概率的既有口径一致）。
    trigger_chance_odd: float | None = None
    trigger_chance_odd_scaling: Any = None
    trigger_chance_odd_cap: float | None = None
    trigger_chance_odd_floor: float | None = None
    trigger_chance_even: float | None = None
    trigger_chance_even_scaling: Any = None
    trigger_chance_even_cap: float | None = None
    trigger_chance_even_floor: float | None = None
    activation_chance_increasement: float | None = None
    commander_skip_prepare_chance: float | None = None
    commander_skip_prepare_chance_scaling: Any = None
    commander_skip_prepare_chance_cap: float | None = None
    commander_skip_prepare_chance_floor: float | None = None
    # 治疗率（heal_coefficient 类）：jin_nang 主将治疗倍率、
    # first_aid / recuperation 治疗公式回复系数（DAMAGE_RATIO 模型下为损兵比例）。
    heal_coefficient: float | None = None
    # v4.96：first_aid / recuperation 治疗系数的施加时冻结倍率
    # （heal_coefficient × 倍率，读施加者实时属性；陷阵营高顺统领分支）。
    heal_coefficient_scaling: Any = None
    # v4.96（肉身铁壁）：damage_share 承担的兵刃伤害额外降低比例
    # （0-1，施加时冻结）；仅 damage_share 可用。
    share_weapon_reduction: float | None = None
    # share_weapon_reduction 的施加时冻结缩放（读施加者实时属性；
    # 减免 = share_weapon_reduction × 倍率）。
    share_weapon_reduction_scaling: Any = None
    # v5.09（舍身卫主）：escort 护卫状态转移的伤害类型范围（大写元组，
    # 如 ("WEAPON",)）；None = 全部类型。仅 escort 可用。
    redirect_damage_types: tuple[str, ...] | None = None
    # v4.96（围师必阙）：arena 增减伤幅度每回合线性衰减比例
    #（生效 = rate × max(0, 1 − round_decay × 经过回合数)）。
    round_decay: float | None = None
    # v5.08（奉令护蜀）：命中即消耗——下一次匹配的伤害结算后整个状态
    #（含全部叠层）移除；仅 arena_* 增减伤状态支持。
    consume_on_hit: bool = False
    # v4.96（疾风骤雨）：只在 repeat 循环内生效——当前轮序（1 起）达到
    # 该下限才执行本动作（第 3/4 击附带禁疗）。
    iteration_index_min: int | None = None
    # v4.96（高橹连营）：缴械的拦截概率（每次尝试普攻时掷；1.0 = 普通
    # 缴械恒中，0.75 = 高橹连营"每回合有75%概率无法普通攻击"）。
    # v5.39（P2）：weakness 的失手概率（持有者造成伤害时按概率归零；
    # 1.0 = 恒归零 = 旧行为，0.3 = 五兵之烈"30%概率无法造成伤害"）。
    block_probability: float | None = None
    # 仅 jin_nang：主将治疗的影响属性。
    heal_attribute: str | None = None
    # 仅 chain_link：治疗比例（Σ反馈最终伤害 × heal_ratio 回兵）。
    heal_ratio: float | None = None
    # 仅 chain_link（v4.71）：治疗比例的智力缩放因子（施加时冻结为
    # heal_factor）。此前误借 effect_chance_scaling 通道，已改名并拒绝旧键。
    heal_ratio_scaling: AttributeScaling | ScalingGroup | None = None
    # 施加时冻结的状态来源智力快照（jin_nang 专用，不入 JSON）。
    source_intelligence: float = 0.0
    effect_chance: float | None = None
    effect_chance_cap: float | None = None
    effect_chance_floor: float | None = None
    # guard 专用：被援护转移的普攻上"移除攻击者增益"的概率（援护本体
    # 必定触发，无施加概率；output_scaling 冻结智力因子为 dispel_factor）。
    # dispel_chance_scaling / _cap / _floor（v4.61）施加时冻结进 dispel_chance。
    dispel_chance: float | None = None
    dispel_chance_scaling: Any = None
    dispel_chance_cap: float | None = None
    dispel_chance_floor: float | None = None
    # 状态自身触发概率的来源加成数组（ADVANCEMENT / COLLECTION / DYNAMIC）。
    effect_chance_bonus: tuple[BonusSpec, ...] = ()
    scaling: AttributeScaling | ScalingGroup | None = None
    # 概率缩放：单个 AttributeScaling 或其数组（倍率相加，v4.61）。
    chance_scaling: Any = None
    effect_chance_scaling: Any = None
    output_scaling: AttributeScaling | ScalingGroup | None = None
    uses: int | None = None
    # v5.35（灼裂）：最多生效次数——仅 counterattack（反击）支持；引擎
    # CounterSystem 每次反击实际造成伤害后扣 1、扣尽移除状态。与 uses
    #（框架账本消费集）不同通道，不走 state_uses。
    max_triggers: int | None = None
    rate_scaling: AttributeScaling | ScalingGroup | None = None
    rate_cap: float | None = None
    # 幅度下限（v4.79，与 rate_cap 对称）：缩放与来源加成之后先夹下限、
    # 再夹 rate_cap，最后 clamp 到 [0, 1]（傲睨王侯"受伤增加"不因施放者
    # 属性过低而跌破 15%）。
    rate_floor: float | None = None
    # 幅度按自身状态层数加成（v4.83，操权御衡口径）：(state_id, per_stack)——
    # 最终 rate = rate + per_stack × 自己身上 state_id 的实例数，施加时冻结
    #（与属性缩放同一施加时点；再走既有 cap/floor 与 [0,1] 夹取）。
    rate_per_stack: tuple | None = None
    # 仅通用特殊状态：rate 覆盖的目标效果 kind（缺省覆盖全部带 rate 的效果）。
    rate_kind: str | None = None
    max_stacks: int | None = None
    stack_group: str | None = None
    # 施加条件：目标该属性严格低于施放者时才生效（目前用于"摧锋断刃"）。
    target_attribute_below_actor: str | None = None
    # 施加条件（v4.92）：目标多属性之和严格低于施放者同属性和时才生效
    # （梦·威震华夏：武力+智力之和低于自身者获得恐惧）。
    target_attributes_sum_below_actor: tuple = ()
    # 施加条件（v5.35，将行其疾）：目标位置匹配才生效
    # （COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2）——
    # damage.follow_up 里的「若命中敌军主将则使其进入计穷」门。
    target_position: str | None = None
    # 仅 damage_share（v5.35，闭月）：分担者目标模式（如 TRIGGER_TARGET），
    # 施加时按施法者解析成具体 unit_id 冻结进 share_sharer_id——
    # 「选择一名敌军为自身分担伤害」（持有者=自己、分担者=敌军）。
    # 缺省仍走 "__applier__"（施加者分担，肉身铁壁口径）。
    share_sharer_target: str | None = None
    # share_sharer_target 的解析结果（施加时回填，不入 JSON）。
    share_sharer_id: str | None = None
    # 施加条件：仅对名单中的武将名生效（如太平道法的黄巾副将名单）。
    target_names: tuple = ()
    # 叠加方式：refresh（刷新，默认）/ accumulate（单实例累加 rate）/ instance（每层独立实例）。
    # v4.62：写 max_stacks 时必须同时声明 stack_mode（先登死士 / 临危救主 /
    # 经天纬地口径）。声明了叠加或 refreshable 即视为"战法描述特意声明"，
    # 覆盖重施规则表的默认（见 battle_arena/reapplication.py）。
    stack_mode: str = "refresh"
    # 仅"默认不可叠加、不可刷新"的状态有意义（控制 / 连击 / 抵御等）：
    # true = 战法描述特意声明可刷新，已持有时的重复施加改为刷新而非无效。
    refreshable: bool = False
    # 预备形态：true 时实际施加 "{state_id}_prepared"（如 flood_prepared），
    # 在 convert_round 回合的持有者行动开始时转换为正式状态并继承冻结参数。
    prepared: bool = False
    convert_round: int | None = None
    priority: str = "NORMAL"
    loss_conditions: tuple = ()
    # 仅 ``actions`` 中的 state 动作支持；施加概率的逐目标条件加成。
    bonus: tuple[BonusSpec, ...] = ()
    # 仅 immunity（免疫）：免疫的状态列表（"silence,disarm" / 数组 / 单值）。
    immune_state: Any = None
    # ---- 多候选状态选择（2026-11-21，坐断东南/鹰视狼顾/溯江摇橹口径）----
    # "random"（随机抽取 apply_amounts 个，不放回）/"sequential"（缺省，
    # 从前往后选）；候选列表见 state_candidates（解析期展开）。
    apply_type: str | None = None
    apply_amounts: int | None = None
    # 随机抽取权重：{"owned": int>=0, "lacked": int>=0}，按目标是否已持有
    # 该候选状态加权；缺省各 1（均匀）；全 0 时回退均匀。
    select_weights: dict | None = None
    # 解析期展开的候选 StateSpec（字符串候选继承动作共享参数、对象候选
    # 逐状态覆盖）；chance 类字段在候选上强制 1.0（整体判定只掷一次）。
    state_candidates: tuple = ()
    # 仅 heal_transfer / 特殊状态 healing_transfer 效果：转移目标模式
    # （SELF = 施加者；支持多值），施加时解析成具体 ID 冻结。
    transfer_target: Any = None
    # 转移目标解析结果（施加时回填，不入 JSON）。
    transfer_targets_resolved: tuple = ()

    def chance_scaling_rule(self) -> AttributeScaling | ScalingGroup | None:
        return self.chance_scaling or self.scaling

    def effect_chance_scaling_rule(self) -> AttributeScaling | ScalingGroup | None:
        return self.effect_chance_scaling or self.scaling

    def output_scaling_rule(self) -> AttributeScaling | ScalingGroup | None:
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
    "cheng_tian_guard": "chance",
    "fear": "probability",
    # v5.35（荣光）：effect_chance = 受到谋略伤害时的免疫几率（逐次掷骰）。
    "arena_strategy_immunity": "chance",
}




@dataclass(frozen=True, slots=True)
class RecoverySpec:
    """一次治疗段（可单独指定目标）。

    ``amount`` 是固定请求量；``heal_coefficient`` + ``attribute`` 表示按治疗率公式动态计算。
    ``coefficient_bonus``（v4.70）：治疗率按「累计量 × 进度」加成，写法同伤害
    动作；治疗动作额外支持 ``scope: "TARGET"``（读被治疗者的量，逐目标计算）。
    """

    amount: int = 0
    target_mode: str | None = None
    target_count: int | None = None
    # v4.97：仅 recovery 动作——区间上限（同 StateSpec.target_count_max）。
    target_count_max: int | None = None
    heal_coefficient: float | None = None
    # v5.35（契约 C8）：可省略——省略 / null / "NONE" 都表示不取属性
    # （影响属性值 = 0，最终回复 = CEIL(兵力回复 × 回复系数)）。
    attribute: str | None = None
    source_troops: str = "CASTER"
    coefficient_bonus: CoefficientBonusSpec | None = None
    # v5.41：true = 治疗量基值（heal_coefficient / amount）按本次实际目标
    # 数平分（先平分再走治疗公式；coefficient_bonus 的加成项不平分）。
    split_among_targets: bool = False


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
    """驱散：只作用于增益（buff）。``max`` 为每个目标最多移除数量。

    ``max_min``/``max_max``：区间写法（追亡夺气“移除 2-4 个增益状态”），
    执行时随机取数量；与 ``max`` 互斥使用。
    """

    max: int | None = None
    max_min: int | None = None
    max_max: int | None = None


@dataclass(frozen=True, slots=True)
class CleanseSpec:
    """净化：只作用于减益（debuff）。``max`` 为每个目标最多移除数量。

    ``max_min``/``max_max``：区间写法（v4.97，与 DispelSpec 同构），
    执行时随机取数量；与 ``max`` 互斥使用。
    """

    max: int | None = None
    max_min: int | None = None
    max_max: int | None = None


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
    effect_order: tuple[EffectRef, ...] = ()



    @property
    def has_effects(self) -> bool:
        return bool(
            self.damages
            or self.states
            or self.recoveries
            or self.dispel is not None
            or self.cleanse is not None
        )

    def iter_effect_refs(self) -> tuple[EffectRef, ...]:
        if self.effect_order:
            return self.effect_order
        return _default_effect_refs(self.damages, self.states, self.recoveries)


@dataclass(frozen=True, slots=True)
class RemovableRollSpec:
    """功不唐捐式"施加负面状态时概率性不可清除"规则（数据驱动）。"""

    side: str
    chance: float
    # 概率缩放 / 上下限（v4.61；按规则持有者属性求值，判定时实时）。
    scaling: Any = None
    cap: float | None = None
    floor: float | None = None
    # 可选：当前回合 ≥ min_round 才判定（功不唐捐官方"第 2 回合起"门槛）。
    min_round: int | None = None


@dataclass(frozen=True, slots=True)
class PrepareHastenSpec:
    """奇兵间道口径：持有者发动准备战法时，概率使其准备减 1 回合。

    战法级字段（非状态）：在准备开始那一刻掷骰，判定成功则当回合立即
    完整结算（当前引擎准备模型为二元等待，"减 1 回合"等价跳过等待）。
    ``scaling`` 为可选概率缩放（倍率公式 ((属性+a)/b)×c，如受武力影响）。
    """

    chance: float
    scaling: Any = None
    cap: float | None = None
    floor: float | None = None


@dataclass(frozen=True, slots=True)
class TriggerChanceOverrideSpec:
    """v5.35（玉玺，望族）：装备特技改写另一战法某触发器的触发概率。

    声明在**特技定义**（equipment_skill_defs_batch*.json 条目）顶层的
    ``trigger_chance_overrides`` 数组里；builder 注册该武将战法时，对
    ``skill_id`` 匹配的战法把 ``trigger_index``（触发器下标，0 起）指向
    的触发器概率改写为 ``chance``（绝对值替换，非加成——「提升至 65%」
    口径）。只改该武将本场的触发器绑定，不改全局战法库。
    """

    skill_id: str
    trigger_index: int
    chance: float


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
    activation_chance: float | None = None
    # 发动率的来源加成数组（ADVANCEMENT / COLLECTION / DYNAMIC）。
    activation_chance_bonus: tuple[BonusSpec, ...] = ()
    # 发动率的缩放 / 上下限（v4.61）：每次判定按持有者实时属性求值，
    # floor / cap 作用在全部发动率增减之后的最终值上。
    activation_chance_scaling: Any = None
    activation_chance_cap: float | None = None
    activation_chance_floor: float | None = None
    target_mode: str | None = None
    target_count: int | None = None
    preparation: str = "NONE"
    prepare_effects: EffectBlock | None = None
    damages: tuple[DamageSpec, ...] = ()
    states: tuple[StateSpec, ...] = ()
    recoveries: tuple[RecoverySpec, ...] = ()
    dispel: DispelSpec | None = None
    cleanse: CleanseSpec | None = None
    effect_order: tuple[EffectRef, ...] = ()
    level: int = 10
    actions: tuple[object, ...] = ()
    triggers: tuple[TriggerSpec, ...] = ()
    cooldown_rounds: int = 0
    # 施加状态时掷骰覆盖 removable（功不唐捐：自身施加的负面状态 70%
    # 不可被清除；判定成功 → removable=False，失败不更改）。
    removable_roll: RemovableRollSpec | None = None
    # 持有者发动准备战法时概率使其准备减 1 回合（奇兵间道，非状态）。
    prepare_hasten: PrepareHastenSpec | None = None
    # v5.35（玉玺，望族）：改写其它战法触发器概率的声明（见
    # TriggerChanceOverrideSpec）；装备特技定义专用。
    trigger_chance_overrides: tuple[TriggerChanceOverrideSpec, ...] = ()



    def iter_effect_refs(self) -> tuple[EffectRef, ...]:
        if self.effect_order:
            return self.effect_order
        return _default_effect_refs(self.damages, self.states, self.recoveries)

    @property
    def display_name(self) -> str:
        return self.name or self.skill_id


@dataclass(frozen=True, slots=True)
class EquipmentItemLoadout:
    """v5.35（装备阶段）：一件穿戴装备的战斗载荷。

    ``attributes`` 是该件装备自身的非零六维白值加成 ``(键, 数值)`` 元组
    （不含特技 bonus——v5.35 起静态属性特技由引擎定义在战前施加）；
    ``skills`` 是该件装备实际挂载的引擎特技 id，按穿戴清单顺序与
    ``GeneralConfig.equipment_skills`` 的对应片段对齐；
    ``weapon_kind``（v5.39 P1「武器种类」）是武器条目可选的种类 id
    （sword / blade / pole / bow / other，web_data 按装备目录名字归类表
    自动写入，手写配置可直接填）；非武器条目与未归类武器不带（None），
    同一武将的 loadout 里最多一个条目带（解析期校验）。
    """

    item_id: str
    item_name: str
    attributes: tuple[tuple[str, float], ...] = ()
    skills: tuple[str, ...] = ()
    weapon_kind: str | None = None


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
    # v4.74（自带战法多选一）：候选自带战法 ID 列表（含 inherent_skill 本身）。
    # 只描述"可切换范围"，不参与战斗槽位；当前选中由 general_config 的
    # inherent_skill_choice 决定（web_data 层写入 inherent_skill）。
    inherent_skill_options: tuple[str, ...] = field(default_factory=tuple)
    carried_skills: tuple[SkillSpec, ...] = field(default_factory=tuple)
    star: int = 5
    advancement: int = 0
    allocated_attributes: dict[str, float] = field(default_factory=dict)
    # “仙人”：是 → 战前准备（按兵种适性调整属性后）全属性 ×1.3。
    immortal: bool = False
    # “蛮族”（2026-11-24）：与“仙人”同类的武将标签，本身无数值效果，供兵种
    # 战法按阵容判定（象兵：蛮族统领时，部队每多 1 名蛮族武将，延后结算的
    # 伤害额外降低）；经 builder 写入 context.metadata 供框架读取。
    barbarian: bool = False
    # “黄巾军”（v5.35 道纲）：与“仙人”同类的武将标签，本身无数值效果，
    # 经 builder 写入 context.metadata 供 unit_labels 按阵容判定
    #（契约 C3；数据侧张角条目起用）。
    yellow_turban: bool = False
    # 典藏 / 动态皮肤激活标记：作为 COLLECTION / DYNAMIC 加成来源，
    # 并经 builder 写入 context.metadata 供框架各计算点读取。
    collection_skin: bool = False
    dynamic_skin: bool = False
    # “性别”标签（v4.96，魅惑）：FEMALE / MALE，缺省 None = 未标注；
    # 经 builder 写入 context.metadata 的女性集合供条件求值读取。
    gender: str | None = None
    # v5.33（装备特技）：穿戴装备带来的额外战法（来自 web_data 组装战斗
    # 配置时写入）。占用引擎装备槽 EQUIPMENT_1/2（3/4），不计入携带上限，
    # 也不参与同队同名战法 / 拓印限制等查重校验。
    equipment_skills: tuple[SkillSpec, ...] = field(default_factory=tuple)
    # v5.35（装备阶段）：每件穿戴装备的战斗载荷（item_id / 装备名 / 非零
    # 白值属性 / 已挂载特技 id）。装备的六维加成不再折进面板属性，改为
    # 装备阶段施加状态；builder 读取本清单出属性行并按件叠加。
    equipment_loadout: tuple["EquipmentItemLoadout", ...] = field(
        default_factory=tuple
    )

    @property
    def skills(self) -> tuple[SkillSpec, ...]:
        """按槽位顺序返回全部战法：自带战法在前，携带战法随后。

        装备特技（v5.33）不属于框架战法槽，不在其中（见 ``slot_skills``）。
        """

        if self.inherent_skill is None:
            return tuple(self.carried_skills)
        return (self.inherent_skill, *self.carried_skills)

    def slot_skills(self) -> tuple[tuple[int, SkillSpec], ...]:
        """返回 ``(槽位序号, 战法)``；0=自带，1/2=携带战法，3/4=装备特技。

        未配置自带战法时，携带战法仍固定占用 1/2 槽，0 槽留空。
        装备特技（v5.33）映射到引擎装备槽 EQUIPMENT_1/2，不占框架战法槽。
        """

        rows: list[tuple[int, SkillSpec]] = []
        if self.inherent_skill is not None:
            rows.append((0, self.inherent_skill))
        rows.extend(
            (1 + offset, spec) for offset, spec in enumerate(self.carried_skills)
        )
        rows.extend(
            (3 + offset, spec) for offset, spec in enumerate(self.equipment_skills)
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


# 概率类字段的统一兄弟键（v4.61）：基键 X 支持 X_scaling / X_cap / X_floor。
CHANCE_MODIFIER_SUFFIXES = ("_scaling", "_cap", "_floor")

# 状态的原生概率参数 → 施加时冻结进引擎参数的字段名（v4.61）。这些字段
# 同样支持 _scaling / _cap / _floor，按施加者属性在施加那一刻求值。
NATIVE_CHANCE_FIELDS: dict[str, tuple[str, ...]] = {
    "jin_nang": (
        "trigger_chance_odd",
        "trigger_chance_even",
        "skip_prepare_chance",
        "commander_skip_prepare_chance",
    ),
    ARENA_ACTIVATION_UP_STATE_ID: ("skip_prepare_chance",),
    "guard": ("dispel_chance",),
}

# 声明字段名 → 引擎参数类里的字段名（不一致的在此登记；未登记的同名）。
NATIVE_CHANCE_PARAM_FIELDS = {
    "trigger_chance_odd": "odd_chance",
    "trigger_chance_even": "even_chance",
}


def _parse_chance_scaling(
    raw: Any, path: str
) -> AttributeScaling | ScalingGroup | None:
    """概率缩放：单个对象、裸数组（相加）或 ``{combine, factors}``。

    v4.72 起与所有 scaling 字段统一走 ``parse_attribute_scaling``（裸数组
    解析为 ``ScalingGroup(combine="add")``，与 v4.61 起的数组相加行为一致）。
    所有概率类字段的 ``*_scaling`` 都走这里。
    """

    return parse_attribute_scaling(raw, path)


def _parse_chance_modifiers(
    mapping: dict[str, Any],
    path: str,
    key: str,
    *,
    siblings: tuple[str, ...] = (),
    prefix: str | None = None,
) -> tuple[Any, float | None, float | None]:
    """解析概率基键 ``key`` 的 ``_scaling`` / ``_cap`` / ``_floor``（v4.61）。

    所有概率类字段统一写法（2026-11-28 用户口径）：基键 ``X`` 支持兄弟键
    ``X_scaling``（对象或数组，倍率相加）、``X_cap``（上限）、``X_floor``
    （下限）；最终概率 = clamp(min(cap, max(floor, X × Σ倍率 + 加成)), 0, 1)。

    返回 ``(scaling, cap, floor)``。同前缀的其它键一律报错——写错键名
    （如 ``chance_ceil``）不会被静默忽略。``siblings`` 列出该位置另外合法的
    同前缀键（如 ``chance_bonus``）；``prefix`` 缺省即 ``key``，``chance_all``
    的兄弟键沿用 ``chance_scaling`` / ``chance_cap`` / ``chance_floor``。
    """

    stem = prefix if prefix is not None else key
    known = {key}
    known.update(stem + suffix for suffix in CHANCE_MODIFIER_SUFFIXES)
    known.update(siblings)
    unknown = sorted(
        str(name)
        for name in mapping
        if str(name).startswith(stem + "_") and str(name) not in known
    )
    if unknown:
        _fail(
            path,
            f"未知键：{', '.join(unknown)}（{key} 支持 "
            f"{stem}_scaling / {stem}_cap / {stem}_floor）",
        )
    scaling = _parse_chance_scaling(
        mapping.get(f"{stem}_scaling"), f"{path}.{stem}_scaling"
    )
    cap = _optional_probability(
        mapping.get(f"{stem}_cap"), f"{path}.{stem}_cap"
    )
    floor = _optional_probability(
        mapping.get(f"{stem}_floor"), f"{path}.{stem}_floor"
    )
    if cap is not None and floor is not None and floor > cap:
        _fail(
            f"{path}.{stem}_floor",
            f"{stem}_floor（{floor}）不能大于 {stem}_cap（{cap}）",
        )
    return scaling, cap, floor


_SCALING_GROUP_KEYS = frozenset({"combine", "factors"})
_SCALING_FACTOR_KEYS = frozenset({"attribute", "stat", "a", "b", "c"})


def parse_attribute_scaling(
    raw: Any, path: str
) -> AttributeScaling | ScalingGroup | None:
    """缩放声明：单对象 / 裸数组（相加）/ ``{combine, factors}``（v4.72）。

    - ``{"attribute","a","b","c"}`` → ``AttributeScaling``；
    - ``[{...}, {...}]`` → ``ScalingGroup(combine="add")``（缺省相加，与
      v4.61 起概率类数组的既有行为一致）；
    - ``{"combine": "add"|"multiply", "factors": [{...}, ...]}`` → 显式组合
      （``combine`` 省略时缺省 ``add``）。

    所有 scaling 字段（概率类与非概率类）统一走这里。解析期报错：``combine``
    非法、``factors`` 缺失 / 为空 / 含非对象、``factors`` 内再嵌套组、组键与
    factor 键混写、数组元素含组键。
    """

    if raw is None:
        return None
    if isinstance(raw, (AttributeScaling, ScalingGroup)):
        # 幂等：特殊状态定义合并会把已解析的 scaling 注入动作映射，
        # 同一映射二次解析时直接复用。
        return raw
    if isinstance(raw, list):
        if not raw:
            _fail(path, "scaling 数组不能为空")
        return ScalingGroup(factors=tuple(
            _parse_scaling_factor(item, f"{path}[{index}]")
            for index, item in enumerate(raw)
        ))
    mapping = _require_mapping(raw, path)
    keys = {str(key).lower() for key in mapping}
    if keys & _SCALING_GROUP_KEYS:
        # {combine, factors} 形态
        unknown = sorted(
            str(key) for key in mapping
            if str(key).lower() not in _SCALING_GROUP_KEYS
        )
        if unknown:
            _fail(
                path,
                "多属性 scaling 只接受 combine / factors 两个键"
                f"（factor 的 attribute/a/b/c 请写在 factors 的元素里），"
                f"发现：{', '.join(unknown)}",
            )
        if "factors" not in mapping:
            _fail(f"{path}.factors", "多属性 scaling 必须提供 factors 数组")
        combine_raw = mapping.get("combine", "add")
        combine = _require_str(combine_raw, f"{path}.combine").lower()
        if combine not in SCALING_COMBINE_MODES:
            _fail(
                f"{path}.combine",
                f"必须是 {' 或 '.join(SCALING_COMBINE_MODES)} 之一",
            )
        factors_raw = mapping["factors"]
        if not isinstance(factors_raw, list):
            _fail(f"{path}.factors", "必须是 factor 对象数组")
        if not factors_raw:
            _fail(f"{path}.factors", "scaling factors 不能为空")
        return ScalingGroup(
            factors=tuple(
                _parse_scaling_factor(item, f"{path}.factors[{index}]")
                for index, item in enumerate(factors_raw)
            ),
            combine=combine,
        )
    return _parse_scaling_factor(mapping, path)


def _parse_scaling_factor(raw: Any, path: str) -> AttributeScaling:
    """单个 factor ``{"attribute","a","b","c"}`` → ``AttributeScaling``。

    factor 内不允许出现组键（``combine`` / ``factors``）——防止
    ``{"attribute":..., "combine":"multiply"}`` 这类写法被静默当成相加。
    """

    if isinstance(raw, AttributeScaling):
        return raw
    if isinstance(raw, ScalingGroup):
        _fail(path, "factors 内不能再嵌套多属性组（combine / factors）")
    mapping = _require_mapping(raw, path)
    nested = sorted(
        str(key) for key in mapping
        if str(key).lower() in _SCALING_GROUP_KEYS
    )
    if nested:
        _fail(
            path,
            "单个 factor 内不能写 " + " / ".join(nested)
            + "（多属性请写在数组或 {combine, factors} 里）",
        )
    mapping = dict(mapping)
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
    # c=0 合法（2026-12-20 用户口径）：该 scaling 不生效（不缩放直接读
    # 原始值），不再拒绝。
    for name, value in (("a", a), ("b", b), ("c", c)):
        if not math.isfinite(value):
            _fail(f"{path}.{name}", "必须为有限数值")
    return AttributeScaling(
        attribute=attribute,
        a=a,
        b=b,
        c=c,
    )


def _parse_transfer_priority(raw: Any, path: str, side: str | None):
    """解析转移动作的优先状态判定链（v4.60，雁行阵伪报优先口径）。

    形如 ``{"state_ids": [...], "steps": [{"source": ..., "chance": ...,
    "chance_scaling": ...}, ...]}``；必须与 ``side`` 同用；steps 按顺序
    判定，某步成功且找到目标即命中。
    """

    if raw is None:
        return None
    if side is None:
        _fail(f"{path}", "priority 必须与 side 同用（不能与 state_ids 混用）")
    mapping = _require_mapping(raw, path)
    unknown = sorted(
        str(key)
        for key in mapping
        if key not in ("state_ids", "steps")
    )
    if unknown:
        _fail(
            f"{path}",
            f"未知键：{', '.join(unknown)}",
        )
    state_ids_raw = mapping.get("state_ids")
    if not isinstance(state_ids_raw, list) or not state_ids_raw:
        _fail(f"{path}.state_ids", "必须是至少含一项的字符串数组")
    state_ids = tuple(
        _require_str(item, f"{path}.state_ids[{i}]").strip().lower()
        for i, item in enumerate(state_ids_raw)
    )
    steps_raw = mapping.get("steps")
    if not isinstance(steps_raw, list) or not steps_raw:
        _fail(f"{path}.steps", "必须是至少含一项的数组")
    if len(steps_raw) > 4:
        _fail(f"{path}.steps", "最多 4 步")
    steps = []
    for i, step_raw in enumerate(steps_raw):
        step_path = f"{path}.steps[{i}]"
        step_mapping = _require_mapping(step_raw, step_path)
        unknown_step = sorted(
            str(key) for key in step_mapping
            if key != "source"
            and not str(key).startswith("chance")
        )
        if unknown_step:
            _fail(
                step_path,
                f"未知键：{', '.join(unknown_step)}",
            )
        source = _require_str(step_mapping.get("source"), f"{step_path}.source")
        source = canonical_target_name(source)
        chance = _require_number(
            step_mapping.get("chance", 1.0),
            f"{step_path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        # v4.61：与所有概率类字段一致，支持 chance_scaling / chance_cap /
        # chance_floor（倍率相加的数组缩放亦可）。
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            step_mapping, step_path, "chance"
        )
        steps.append(
            TransferPriorityStepSpec(
                source=source,
                chance=chance,
                chance_scaling=chance_scaling,
                chance_cap=chance_cap,
                chance_floor=chance_floor,
            )
        )
    return TransferPrioritySpec(state_ids=tuple(state_ids), steps=tuple(steps))


def _apply_default_scaling(
    damages: list[DamageSpec],
    states: list[StateSpec],
    scaling: AttributeScaling | None,
) -> tuple[list[DamageSpec], list[StateSpec]]:
    """把战法级 scaling 填到未单独声明 scaling 的伤害条目上（v4.81）。

    状态条目的旧通道 ``scaling`` 已退役（幅度缩放写 ``rate_scaling``），
    战法级缺省缩放只作用于伤害。
    """

    if scaling is None:
        return damages, states
    return (
        [
            spec if spec.scaling is not None else replace(spec, scaling=scaling)
            for spec in damages
        ],
        states,
    )


def _parse_coefficient_bonus(
    raw: Any, path: str, *, allow_target_scope: bool = False
) -> CoefficientBonusSpec | None:
    """解析伤害 / 治疗动作的 ``coefficient_bonus``（系数按累计量×进度加成）。

    ``allow_target_scope``：治疗动作传 True 才允许 ``scope: "TARGET"``（读
    被治疗者的量，v4.70）。
    """

    if raw is None:
        return None
    mapping = _require_mapping(raw, f"{path}.coefficient_bonus")
    unknown = sorted(
        str(key)
        for key in mapping
        if key
        not in ("meter", "per_unit", "scope", "cap", "consume", "state_id", "source_skill")
    )
    if unknown:
        _fail(
            f"{path}.coefficient_bonus",
            f"未知键：{', '.join(unknown)}",
        )
    meter = _require_str(mapping.get("meter"), f"{path}.coefficient_bonus.meter").lower()
    if meter not in METER_NAMES:
        _fail(
            f"{path}.coefficient_bonus.meter",
            f"必须是 {METER_NAMES} 之一",
        )
    per_unit = _require_number(
        mapping.get("per_unit"), f"{path}.coefficient_bonus.per_unit", minimum=0.0
    )
    scope = _optional_str(
        mapping.get("scope"), f"{path}.coefficient_bonus.scope"
    )
    allowed_scopes = ("UNIT", "TEAM", "TARGET") if allow_target_scope else ("UNIT", "TEAM")
    if scope is not None:
        scope = scope.upper()
        if scope not in allowed_scopes:
            _fail(
                f"{path}.coefficient_bonus.scope",
                f"必须是 {' 或 '.join(allowed_scopes)}"
                + ("" if allow_target_scope else "（TARGET 仅治疗动作可用）"),
            )
    else:
        scope = "UNIT"
    cap = mapping.get("cap")
    if cap is not None:
        cap = _require_number(
            cap, f"{path}.coefficient_bonus.cap", minimum=0.0
        )
    consume = mapping.get("consume", False)
    if not isinstance(consume, bool):
        _fail(f"{path}.coefficient_bonus.consume", "应为 true/false")
    if consume and meter in LIVE_METERS:
        # 即时量不走进度账本（已损失兵力会随治疗回落），consume 无意义。
        _fail(
            f"{path}.coefficient_bonus.consume",
            f"即时量 {meter} 不走进度账本，不能 consume",
        )
    state_id = _optional_str(
        mapping.get("state_id"), f"{path}.coefficient_bonus.state_id"
    )
    source_skill = _optional_str(
        mapping.get("source_skill"), f"{path}.coefficient_bonus.source_skill"
    )
    if meter == "state_applied":
        if not state_id:
            _fail(
                f"{path}.coefficient_bonus.state_id",
                "meter 为 state_applied 时必须指定要数的状态 ID",
            )
    else:
        if state_id is not None:
            _fail(
                f"{path}.coefficient_bonus.state_id",
                "只有 meter 为 state_applied 时才能写 state_id",
            )
        if source_skill is not None:
            _fail(
                f"{path}.coefficient_bonus.source_skill",
                "只有 meter 为 state_applied 时才能写 source_skill",
            )
    if source_skill is not None:
        source_skill = source_skill.upper()
        if source_skill != "ANY" and not re.fullmatch(
            r"[a-z][a-z0-9_]{2,63}", source_skill
        ):
            _fail(
                f"{path}.coefficient_bonus.source_skill",
                "必须是 SELF / ANY / 战法 ID",
            )
        source_skill = source_skill if source_skill in ("SELF", "ANY") else source_skill
    else:
        source_skill = "SELF"
    return CoefficientBonusSpec(
        meter=meter,
        per_unit=per_unit,
        scope=scope,
        cap=cap,
        consume=consume,
        state_id=state_id,
        source_skill=source_skill,
    )


# damage 动作（actions/triggers 中的 damage）额外支持的伤害类型（本地口径）：
# ATTRIBUTELESS 无属性伤害（密计诛逆斩杀）；HIGHER_OF_ATTACK_AND_INTELLIGENCE
# 类型跟随攻方实时武力/智力较高者（解烦卫）。
ACTION_DAMAGE_EXTRA_TYPES = ("ATTRIBUTELESS", "HIGHER_OF_ATTACK_AND_INTELLIGENCE")
# attacker_attribute 允许的属性取值。
ATTACKER_ATTRIBUTE_NAMES = (
    "ATTACK",
    "DEFENSE",
    "SPEED",
    "INTELLIGENCE",
    "HIGHEST_ATTRIBUTE",
    "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
)
# parse_damage_spec 消费的全部键；出现其它键直接报错（防静默死键，
# 2026-11-28：密计诛逆 output_scaling 曾被忽略整整一个版本）。
_DAMAGE_SPEC_KEYS = frozenset(
    {
        "type",
        "coefficient",
        "final_rate",
        "target",
        "target_count",
        "scaling",
        "attacker_attribute",
        "additive_damage",
        "additive_attribute",
        "additive_ratio",
        "coefficient_bonus",
        "ignore_defense",
        "follow_up",
        "follow_up_chance",
        "follow_up_chance_scaling",
        "follow_up_chance_cap",
        "follow_up_chance_floor",
    }
)

# 附加动作（v5.14）允许的动作类型：接受目标继承（强制目标 / TRIGGER_TARGET）
# 的简单效果动作。容器与流程类动作（group / repeat / conditional / duel /
# normal_attack / redirect_* / force_cast / cancel_active_skill 等）不支持。
# v5.40：settle_dot 加入——附加动作可立即结算本次伤害实际受伤者（护卫
# 转移后为护卫来源）身上的持续伤害（大陨石术陨石段口径），并新增整批
# 一次判定的 follow_up_chance（见 DamageSpec.follow_up_chance 注释）。
_FOLLOW_UP_ACTION_TYPES = frozenset({
    "damage", "state", "recovery", "heal_by_damage", "remove_state",
    "distribute_state", "attribute", "attributes", "steal", "transfer",
    "dispel", "cleanse", "settle_dot",
})

# parse_state_spec 消费的全部键（v4.78）：出现其它键直接报错——此前只有
# 伤害条目有未知键守卫，状态条目写错键名（或写了没有消费者的键）会被
# 静默忽略。duration / duration_phase 是 expires_round / expires_phase 的
# 别名；type 是 effects 条目的分派键；stack_group 在状态条目上没有消费者
# （只有 attribute / steal / remove_state 动作与 stack 条件支持），不在此列。
_STATE_SPEC_KEYS = frozenset(
    {
        "state_id", "state_ids", "apply_type", "apply_amounts", "select_weights",
        "type",
        "duration", "duration_phase", "expires_round", "expires_phase",
        "expires_action_end",
        "continuous_damage_coefficient",
        "chance", "chance_bonus", "chance_scaling", "chance_cap", "chance_floor",
        "effect_chance", "effect_chance_bonus", "effect_chance_scaling",
        "effect_chance_cap", "effect_chance_floor",
        "dispel_chance", "dispel_chance_scaling", "dispel_chance_cap",
        "dispel_chance_floor",
        "skip_prepare_chance", "skip_prepare_chance_scaling",
        "skip_prepare_chance_cap", "skip_prepare_chance_floor",
        "prepared_only", "amount",
        "trigger_chance_odd", "trigger_chance_odd_scaling", "trigger_chance_odd_cap",
        "trigger_chance_odd_floor",
        "trigger_chance_even", "trigger_chance_even_scaling",
        "trigger_chance_even_cap", "trigger_chance_even_floor",
        "activation_chance_increasement",
        "commander_skip_prepare_chance", "commander_skip_prepare_chance_scaling",
        "commander_skip_prepare_chance_cap", "commander_skip_prepare_chance_floor",
        "rate", "rate_bonus", "rate_count", "rate_scaling", "rate_cap",
        "rate_floor", "rate_kind", "rate_per_stack",
        "heal_coefficient", "heal_coefficient_scaling", "heal_attribute",
        "heal_ratio", "heal_ratio_scaling",
        "share_weapon_reduction", "share_weapon_reduction_scaling",
        "redirect_damage_types",
        "round_decay", "consume_on_hit", "iteration_index_min", "block_probability",
        "recovery_model", "attribute",
        "removable", "damage_type", "requirement", "skill_type", "skill_slot",
        "skill_types", "prepared_rate",
        "target", "target_count", "target_names", "target_attribute_below_actor",
        "target_attributes_sum_below_actor",
        "target_position", "share_sharer_target",
        "scaling", "output_scaling", "uses", "max_triggers",
        "immune_state", "transfer_target",
        "max_stacks", "stack_mode", "refreshable", "stack_group",
        "prepared", "convert_round", "priority", "loss_conditions",
        "bonus", "admission_group",
        "same_faction_as_owner",
    }
)
# _parse_recovery_spec 消费的全部键（value 是 amount 的别名；type 同上）。
_RECOVERY_SPEC_KEYS = frozenset(
    {
        "type",
        "amount",
        "value",
        "heal_coefficient",
        "attribute",
        "source_troops",
        "coefficient_bonus",
        "target",
        "target_count",
        # v5.41：治疗量按本次实际目标数平分（先平分再走公式）。
        "split_among_targets",
    }
)


def _reject_unknown_keys(
    mapping: dict[str, Any], allowed: frozenset, path: str, label: str
) -> None:
    unknown = sorted(str(key) for key in mapping if key not in allowed)
    if not unknown:
        return
    hint = ""
    if "stack_group" in unknown:
        hint = (
            "（stack_layer/steal/remove_state 动作与 stack 条件、以及 arena_* "
            "增减伤状态支持 stack_group）"
        )
    _fail(path, f"未知{label}键：{', '.join(unknown)}{hint}")







def _parse_damage_follow_up(raw: Any, path: str) -> tuple:
    """附加动作（v5.14）：damage 的 ``follow_up`` 动作列表。

    挂在「造成/受到伤害后」：伤害真实发生后执行，目标恒继承本次伤害的
    实际目标（``settle_dot`` 同样继承——v5.40 起可写在附加动作里，立即
    结算本次伤害实际受伤者身上的持续伤害）。解析期拒绝：写了 ``target``
    （目标恒继承）、再嵌套 ``follow_up``（只做一层）、容器与流程类动作。
    未写目标的动作规范化为 ``TRIGGER_TARGET``。
    """

    if raw is None:
        return ()
    entries = _require_list(raw, path)
    if not entries:
        _fail(path, "follow_up 不能为空列表")
    from dataclasses import fields as _dataclass_fields

    parsed: list = []
    for index, entry in enumerate(entries):
        entry_path = f"{path}[{index}]"
        mapping = _require_mapping(entry, entry_path)
        kind = _require_str(mapping.get("type"), f"{entry_path}.type").lower()
        if kind not in _FOLLOW_UP_ACTION_TYPES:
            _fail(
                f"{entry_path}.type",
                f"附加动作不支持 {kind}（只支持简单效果动作："
                f"{sorted(_FOLLOW_UP_ACTION_TYPES)}）；容器与流程类动作、"
                "需要独立目标的效果请写在 damage 之外",
            )
        if "target" in mapping:
            _fail(
                f"{entry_path}.target",
                "附加动作的目标恒继承伤害目标，不能再写 target；"
                "需要独立目标的效果请写在 damage 之外",
            )
        if "target_count" in mapping:
            _fail(
                f"{entry_path}.target_count",
                "附加动作只作用于本次伤害的目标，不能写 target_count",
            )
        if "follow_up" in mapping:
            _fail(
                f"{entry_path}.follow_up",
                "附加动作不能再嵌套 follow_up（只做一层）",
            )
        result = _parse_action(mapping, entry_path)
        for spec in result if isinstance(result, tuple) else (result,):
            names = {f.name for f in _dataclass_fields(spec)}
            if "target_mode" in names:
                spec = replace(spec, target_mode="TRIGGER_TARGET")
            parsed.append(spec)
    return tuple(parsed)


def parse_damage_spec(raw: Any, path: str) -> DamageSpec:
    mapping = _require_mapping(raw, path)
    # damage 简写（damages 数组等）历史键名是 damage_type：有的路径已先
    # 转换成 type 但保留原键（两键并存），有的原样传入。这里统一以
    # damage_type 为准规范化为 type（与既有转换语义一致），再进入未知键
    # 检查，避免把合法别名误报为死键。
    normalized = dict(mapping)
    if "damage_type" in normalized:
        normalized["type"] = normalized.pop("damage_type")
    mapping = normalized
    unknown_keys = sorted(str(key) for key in mapping if key not in _DAMAGE_SPEC_KEYS)
    if unknown_keys:
        hint = ""
        if "output_scaling" in unknown_keys:
            hint = "（output_scaling 不是有效键：伤害率缩放应写 scaling）"
        elif "metadata_rate_bonus" in unknown_keys:
            hint = (
                "（metadata_rate_bonus 已改名 coefficient_bonus："
                "meter + per_unit + scope + consume，旧字段全部废弃）"
            )
        _fail(f"{path}", f"未知伤害键：{', '.join(unknown_keys)}{hint}")
    damage_type = _require_str(mapping.get("type", "WEAPON"), f"{path}.type").upper()
    # MATCH_INCOMING：受击反击动作沿用触发事件的伤害类型（溯江摇橹）；
    # 只允许出现在触发器动作里，事件 payload 缺失或类型非法时不造成伤害。
    allowed_damage_types = (
        *DAMAGE_TYPE_NAMES,
        *ACTION_DAMAGE_EXTRA_TYPES,
        "MATCH_INCOMING",
    )
    if damage_type not in allowed_damage_types:
        _fail(
            f"{path}.type",
            f"必须是 {(*DAMAGE_TYPE_NAMES, *ACTION_DAMAGE_EXTRA_TYPES, 'MATCH_INCOMING')} 之一",
        )
    coefficient = _require_number(
        mapping.get("coefficient", 1.0), f"{path}.coefficient", minimum=0.0
    )
    final_rate = mapping.get("final_rate")
    if final_rate is not None:
        final_rate = _require_number(
            final_rate, f"{path}.final_rate", minimum=-0.99
        )
    target_mode, target_count = _parse_target_fields(mapping, path)
    count_low, count_high = _parse_count_range(mapping, path, default=1)
    if "target_count" in mapping and target_count is None:
        target_count = count_low
    elif target_count is not None and count_high != count_low and count_high != target_count:
        _fail(
            f"{path}.target_count",
            "target_count 整数与 [min, max] 范围不能混用",
        )
    if count_high != count_low and target_mode is None:
        _fail(
            f"{path}.target_count",
            "target_count 范围需要显式 target（CHOOSE_N_* 目标模式）",
        )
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
    if "metadata_rate_bonus" in mapping:
        _fail(
            f"{path}.metadata_rate_bonus",
            "已改名 coefficient_bonus（v4.59：累计量 meter + 口径 scope + 每战法进度账本；"
            "旧字段 reset_after / record_baseline_after / count_key / aggregate_scope / "
            "source_key 全部废弃，重置写 consume: true）",
        )
    coefficient_bonus = _parse_coefficient_bonus(
        mapping.get("coefficient_bonus"), path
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
    attacker_attribute = _optional_str(
        mapping.get("attacker_attribute"), f"{path}.attacker_attribute"
    )
    if attacker_attribute is not None:
        attacker_attribute = attacker_attribute.upper()
        attacker_attribute = _SCALING_ATTRIBUTE_ALIASES.get(
            attacker_attribute, attacker_attribute
        )
        if attacker_attribute not in ATTACKER_ATTRIBUTE_NAMES:
            _fail(
                f"{path}.attacker_attribute",
                f"必须是 {ATTACKER_ATTRIBUTE_NAMES} 之一",
            )
        if damage_type == "ATTRIBUTELESS":
            _fail(
                f"{path}.attacker_attribute",
                "无属性伤害不取攻方属性，不能配置 attacker_attribute",
            )
    # follow_up_chance（v5.40）：附加动作整批判定概率。兄弟键沿用 v4.61
    # 概率类统一写法（_scaling / _cap / _floor，未知键报错）；写了概率或
    # 任一兄弟键但没有 follow_up 时报错（没有作用对象，防静默死键）。
    fu_scaling, fu_cap, fu_floor = _parse_chance_modifiers(
        mapping, path, "follow_up_chance"
    )
    follow_up_chance = None
    if (
        mapping.get("follow_up_chance") is not None
        or fu_scaling is not None
        or fu_cap is not None
        or fu_floor is not None
    ):
        if "follow_up" not in mapping:
            _fail(
                f"{path}.follow_up_chance",
                "follow_up_chance（含 _scaling / _cap / _floor）需要与 "
                "follow_up 同用：没有附加动作时整批判定没有作用对象",
            )
        follow_up_chance = _require_number(
            mapping.get("follow_up_chance", 1.0),
            f"{path}.follow_up_chance",
            minimum=0.0,
            maximum=1.0,
        )
    return DamageSpec(
        damage_type=damage_type,
        coefficient=coefficient,
        final_rate=final_rate,
        target_mode=target_mode,
        target_count=target_count,
        target_count_max=(count_high if count_high != count_low else None),
        scaling=parse_attribute_scaling(
            mapping.get("scaling"), f"{path}.scaling"
        ),
        attacker_attribute=attacker_attribute,
        additive_damage=additive_damage,
        additive_attribute=additive_attribute,
        additive_ratio=additive_ratio,
        coefficient_bonus=coefficient_bonus,
        ignore_defense=bool(mapping.get("ignore_defense", False)),
        follow_up=_parse_damage_follow_up(mapping.get("follow_up"), f"{path}.follow_up"),
        follow_up_chance=follow_up_chance,
        chance_scaling=fu_scaling,
        chance_cap=fu_cap,
        chance_floor=fu_floor,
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
# arena_* 增减伤状态的 skill_types（复数，按伤害来源战法类型过滤，
# 2026-12-20 奇兵间道口径）允许值：全部 SkillType 名。
_ARENA_DAMAGE_SKILL_TYPES = frozenset(
    {"ACTIVE", "ASSAULT", "PASSIVE", "COMMAND", "TROOP", "FORMATION"}
)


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


def _validate_activation_chance(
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

    # 数字简写（2026-11-19）：1 = 高优先（最先结算）、0 = 正常、
    # -1 = 低优先（最后结算），映射到引擎 HIGH / NORMAL / LOW。
    numeric_map = {1: "HIGH", 0: "NORMAL", -1: "LOW"}
    if isinstance(value, bool):
        _fail(f"{path}.priority", "priority 不能是布尔值")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int):
        if value not in numeric_map:
            _fail(
                f"{path}.priority",
                "数字 priority 仅支持 -1 / 0 / 1（或字符串 HIGH/NORMAL/LOW）",
            )
        return numeric_map[value]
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


# state 动作的 bonus 数组允许的 source（含 TARGET_STATE 条件加成）。
_STATE_BONUS_SOURCE_NAMES = ("ADVANCEMENT", "TARGET_STATE", "COLLECTION", "DYNAMIC")


def _parse_bonus_array(
    raw: Any,
    path: str,
    *,
    field: str,
    allowed_sources: tuple[str, ...],
    allow_target_state: bool,
    allow_owner_position: bool,
) -> tuple[BonusSpec, ...]:
    """解析来源加成对象数组（source + amount）。

    只接受对象数组，不支持数值简写；同一 source 允许多条并逐条累加。
    ``allow_target_state`` 控制 TARGET_STATE 及其专属字段（state_id /
    stack_mode）；``allow_owner_position`` 控制 owner_position
    （只支持 state 动作的 bonus 数组）。
    """

    if raw is None:
        return ()
    if not isinstance(raw, list):
        _fail(
            f"{path}.{field}",
            "必须是对象数组，例如 "
            "[{\"source\": \"ADVANCEMENT\", \"amount\": 0.02}]；"
            "不再支持数值写法",
        )
    bonuses: list[BonusSpec] = []
    for index, item in enumerate(raw):
        item_path = f"{path}.{field}[{index}]"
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
        if source not in allowed_sources:
            _fail(
                f"{item_path}.source",
                "必须是 " + " / ".join(allowed_sources),
            )
        amount = _require_number(
            mapping.get("amount"), f"{item_path}.amount", minimum=0.0
        )

        state_id = mapping.get("state_id")
        if state_id is not None:
            state_id = _require_str(
                state_id, f"{item_path}.state_id"
            ).lower()

        state_ids: tuple[str, ...] = ()
        state_ids_raw = mapping.get("state_ids")
        if state_ids_raw is not None:
            if source != "TARGET_STATE":
                _fail(
                    f"{item_path}.state_ids",
                    f"只有 TARGET_STATE 支持 state_ids；{source} 加成请删除该字段",
                )
            if state_id is not None:
                _fail(
                    f"{item_path}.state_ids",
                    "state_id 与 state_ids 互斥，二选一",
                )
            if not isinstance(state_ids_raw, list) or not state_ids_raw:
                _fail(
                    f"{item_path}.state_ids",
                    "必须是非空字符串数组",
                )
            state_ids = tuple(
                _require_str(
                    item, f"{item_path}.state_ids[{i}]"
                ).lower()
                for i, item in enumerate(state_ids_raw)
            )
        if source == "TARGET_STATE":
            if not allow_target_state:
                _fail(
                    f"{item_path}.source",
                    "TARGET_STATE 只支持 actions 中 state 动作的 bonus 数组",
                )
            if state_id is None and not state_ids:
                _fail(
                    f"{item_path}.state_id",
                    "TARGET_STATE 必须提供被检查目标的状态 ID"
                    "（state_id 或 state_ids）",
                )
        elif state_id is not None:
            _fail(
                f"{item_path}.state_id",
                f"只有 TARGET_STATE 支持 state_id；{source} 加成请删除该字段",
            )

        required_position = _optional_str(
            mapping.get("owner_position"),
            f"{item_path}.owner_position",
        )
        if required_position is not None:
            if not allow_owner_position:
                _fail(
                    f"{item_path}.owner_position",
                    "owner_position 只支持 actions 中 state 动作"
                    " 的 bonus 数组",
                )
            required_position = required_position.upper()
            if required_position not in (
                *POSITION_NAMES,
                "NOT_COMMANDER",
            ):
                _fail(
                    f"{item_path}.owner_position",
                    "必须是 COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2",
                )

        stack_mode = str(
            mapping.get("stack_mode") or "ONCE"
        ).strip().upper()
        if stack_mode not in BONUS_STACK_MODE_NAMES:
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
                state_ids=state_ids,
                owner_position=required_position,
                stack_mode=stack_mode,
            )
        )
    return tuple(bonuses)


def _parse_rate_bonus(
    raw: Any, path: str, field: str
) -> tuple[BonusSpec, ...]:
    """解析进阶/典藏/动态来源加成数组（发动率、施加/触发概率、幅度）。"""

    return _parse_bonus_array(
        raw,
        path,
        field=field,
        allowed_sources=RATE_BONUS_SOURCE_NAMES,
        allow_target_state=False,
        allow_owner_position=False,
    )


def _parse_state_bonus(
    raw: Any, path: str
) -> tuple[BonusSpec, ...]:
    """解析 state 动作的 ``bonus`` 对象数组（含 TARGET_STATE 条件加成）。"""

    return _parse_bonus_array(
        raw,
        path,
        field="bonus",
        allowed_sources=_STATE_BONUS_SOURCE_NAMES,
        allow_target_state=True,
        allow_owner_position=True,
    )


# 支持 prepared 预备形态的状态（战前施加，指定回合行动开始时转换）。
_PREPARED_CAPABLE_STATE_IDS = frozenset(
    {"burn", "flood", "poison", "rout", "sandstorm", "rebellion", "recuperation"}
)

# 持续伤害状态（本地口径）：支持 damage_type 覆盖（如水淹七军的水攻为兵刃）。
_DOT_STATE_IDS = frozenset(
    {"burn", "flood", "poison", "rout", "sandstorm", "rebellion"}
)

# v4.82：uses（生效次数）允许写的状态 = 框架账本消费集（state_uses.py，
# 增减伤八向 + 最终四向 + 会心/奇谋）∪ 引擎次数通道（抵御/警戒）。
# config 不能反向导入 state_uses（解析早于战斗构建），此处独立维护，
# 两边不一致时 test_state_uses 的表一致性用例会拦住。
_USES_ALLOWED_STATE_IDS = frozenset({
    "arena_outgoing_up", "arena_outgoing_down",
    "arena_incoming_up", "arena_incoming_down",
    "arena_final_up", "arena_final_down",
    "arena_final_incoming_up", "arena_final_incoming_down",
    "critical", "strategy_critical",
    "barrier", "vigilance",
})

# “spec.rate 能映射进运行参数”的状态。v4.81 统一执行路径后幅度缩放由
# 执行器先缩放 spec.rate 再建参数（vigilance→reduction_rate、倒戈→ratio、
# 会心→bonus、转移→transfer_rate 等），原生与动作两条写法都生效——
# v4.80 只有动作路径生效（当时原生侧按旧白名单报错）。特殊状态
#（special_states 定义）另由 build_special_state_params 接收 rate，
# 检查处整体豁免。其余状态（刚毅/明策/锦囊/免疫/急救/休整/援护/持续
# 伤害/无幅度普通状态）的 spec.rate 不进参数——rate_scaling /
# rate_cap / rate_floor 写了不生效，共用解析层报错（v4.80 用户口径）。
_RATE_PARAM_STATE_IDS = frozenset(
    set(ARENA_MODIFIER_STATE_IDS)
    | {"arena_activation_up", "arena_activation_down",
       "defense_pierce_rate", "damage_reduction_pierce",
       "vigilance", "weapon_lifesteal", "strategy_lifesteal",
       "heal_transfer", "runtime_received_recovery_bonus",
       "runtime_source_recovery_bonus", "arena_strategem_damage_up",
       "cleave", "critical", "strategy_critical", "jian_xiong",
       "damage_share"}
)
# 与 custom_skills._state_params 的映射保持一致
#（有测试锁定：见 test_v480_stopgap.RateParamTableTests）。


def _parse_multi_state_spec(mapping: dict[str, Any], path: str) -> StateSpec:
    """解析多候选状态动作（``state_ids`` 列表，坐断东南"随机获得 1 种"口径）。

    - ``apply_type``：random（随机抽取，不放回）/ sequential（缺省，从前往后）；
    - ``apply_amounts``：选取数量（缺省 1）；
    - ``select_weights``：{"owned": int>=0, "lacked": int>=0}，按目标是否
      已持有候选状态加权（缺省各 1 = 均匀；全 0 回退均匀）；
    - 候选：字符串（继承动作共享参数）或对象（逐状态覆盖）；
      chance 类字段在候选上强制 1.0——整体判定概率只掷一次。
    """

    if "state_id" in mapping:
        _fail(f"{path}.state_id", "state_ids 与 state_id 不能同时提供")
    _reject_unknown_keys(mapping, _STATE_SPEC_KEYS, path, "状态")
    apply_type = _optional_str(mapping.get("apply_type"), f"{path}.apply_type")
    if apply_type is not None:
        apply_type = apply_type.lower()
        if apply_type not in ("random", "sequential"):
            _fail(f"{path}.apply_type", "必须是 random / sequential 之一")
    apply_amounts = mapping.get("apply_amounts")
    if apply_amounts is not None:
        apply_amounts = _require_int(
            apply_amounts, f"{path}.apply_amounts", minimum=1
        )
    else:
        apply_amounts = 1
    select_weights: dict | None = None
    raw_weights = mapping.get("select_weights")
    if raw_weights is not None:
        weights_mapping = _require_mapping(raw_weights, f"{path}.select_weights")
        select_weights = {}
        for key in ("owned", "lacked"):
            value = weights_mapping.get(key, 1)
            select_weights[key] = _require_int(
                value, f"{path}.select_weights.{key}", minimum=0
            )
        extra = set(weights_mapping) - {"owned", "lacked"}
        if extra:
            _fail(
                f"{path}.select_weights",
                f"只支持 owned / lacked 键，未知：{sorted(extra)}",
            )
    entries = _require_list(mapping.get("state_ids"), f"{path}.state_ids")
    if not entries:
        _fail(f"{path}.state_ids", "state_ids 不能为空")
    if apply_amounts > len(entries):
        _fail(
            f"{path}.apply_amounts",
            f"选取数量 {apply_amounts} 超过候选数 {len(entries)}",
        )
    # 整体判定概率只掷一次：chance 及其 scaling / cap / floor / bonus 属于
    # 动作顶层；候选上一律强制 1.0（v4.61 补齐——此前顶层 chance 被丢弃，
    # 候选又继承 chance_scaling 会按倍率二次判定）。
    chance = _require_number(
        mapping.get("chance", 1.0), f"{path}.chance", minimum=0.0, maximum=1.0
    )
    chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
        mapping, path, "chance", siblings=("chance_bonus",)
    )
    chance_bonus = _parse_rate_bonus(
        mapping.get("chance_bonus"), path, "chance_bonus"
    )
    shared = {
        key: value
        for key, value in mapping.items()
        if key
        not in (
            "state_ids",
            "apply_type",
            "apply_amounts",
            "select_weights",
            "chance",
            "chance_scaling",
            "chance_cap",
            "chance_floor",
            "chance_bonus",
            "type",
        )
    }
    candidates: list[StateSpec] = []
    for i, entry in enumerate(entries):
        item_path = f"{path}.state_ids[{i}]"
        if isinstance(entry, str):
            candidate = dict(shared)
            candidate["state_id"] = entry
        elif isinstance(entry, dict):
            candidate = {**shared, **entry}
            if "state_id" not in candidate:
                _fail(f"{item_path}.state_id", "候选对象必须提供 state_id")
        else:
            _fail(item_path, "候选必须是字符串或对象")
        parsed = parse_state_spec(candidate, item_path)
        candidates.append(
            replace(
                parsed,
                chance=1.0,
                chance_scaling=None,
                chance_cap=None,
                chance_floor=None,
                chance_bonus=(),
            )
        )
    return StateSpec(
        state_id=candidates[0].state_id,
        apply_type=apply_type or "sequential",
        apply_amounts=apply_amounts,
        select_weights=select_weights,
        state_candidates=tuple(candidates),
        # 共享的目标键（target / target_count）随候选继承解析；顶层
        # StateSpec 也要带上——_execute_state 先解析目标再按候选施加，
        # 此前顶层漏传导致多候选动作的目标恒为 actor 自己（v4.96 修复，
        # 魅惑 TRIGGER_COUNTERPART / 溯江摇橹 SINGLE_RANDOM_ENEMY 均中招）。
        target_mode=candidates[0].target_mode,
        target_count=candidates[0].target_count,
        same_faction_as_owner=candidates[0].same_faction_as_owner,
        chance=chance,
        chance_scaling=chance_scaling,
        chance_cap=chance_cap,
        chance_floor=chance_floor,
        chance_bonus=chance_bonus,
    )


def parse_state_spec(raw: Any, path: str) -> StateSpec:
    mapping = _require_mapping(raw, path)
    if "state_ids" in mapping:
        return _parse_multi_state_spec(mapping, path)
    # 未知键守卫放在全部专用改名守卫之后（见函数末尾），让 heal_rate /
    # activation_rate_bonus 等旧键先给出精确的改名提示。
    declared_keys = set(mapping)
    # duration / duration_phase 是 actions 风格的字段名；apply_states 里
    # 也接受（与 actions 解析保持一致），统一换成回合锚点。
    if "duration" in mapping and "expires_round" not in mapping:
        mapping = dict(mapping)
        mapping["expires_round"] = mapping.pop("duration")
    if "duration_phase" in mapping and "expires_phase" not in mapping:
        mapping = dict(mapping)
        mapping["expires_phase"] = mapping.pop("duration_phase")
    state_id = _require_str(mapping.get("state_id"), f"{path}.state_id").lower()
    if get_special_state_def(state_id) is not None:
        # 通用特殊状态：效果以定义为准，动作只允许覆盖幅度缺省。
        if mapping.get("continuous_damage_coefficient") is not None:
            _fail(
                f"{path}.continuous_damage_coefficient",
                "特殊状态不支持 continuous_damage_coefficient",
            )
        mapping = _merge_special_state_defaults(mapping, state_id, path)
    expires_round = mapping.get("expires_round")
    if expires_round is not None:
        expires_round = _require_int(expires_round, f"{path}.expires_round", minimum=1)
    expires_phase = _optional_str(mapping.get("expires_phase"), f"{path}.expires_phase")
    # v5.35（奸雄装备特技）：「到持有者本人行动结束到期」——状态不写回合
    # 锚点，改挂引擎 HOLDER_ACTION_END 生命周期（持有者 UNIT_ACTION_END 移除）。
    expires_action_end = mapping.get("expires_action_end", False)
    if not isinstance(expires_action_end, bool):
        _fail(f"{path}.expires_action_end", "应为 true/false")
    if expires_action_end:
        if expires_round is not None or expires_phase is not None:
            _fail(
                f"{path}.expires_action_end",
                "expires_action_end 与 expires_round / expires_phase（含 duration / "
                "duration_phase）互斥",
            )
    coefficient = mapping.get("continuous_damage_coefficient")
    if coefficient is not None:
        coefficient = _require_number(
            coefficient, f"{path}.continuous_damage_coefficient", minimum=0.0
        )
    chance = _require_number(
        mapping.get("chance", 1.0), f"{path}.chance", minimum=0.0, maximum=1.0
    )
    chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
        mapping, path, "chance", siblings=("chance_bonus",)
    )
    chance_bonus = _parse_rate_bonus(
        mapping.get("chance_bonus"), path, "chance_bonus"
    )
    effect_chance_bonus = _parse_rate_bonus(
        mapping.get("effect_chance_bonus"), path, "effect_chance_bonus"
    )
    rate_bonus = _parse_rate_bonus(
        mapping.get("rate_bonus"), path, "rate_bonus"
    )
    rate_count = None
    if mapping.get("rate_count") is not None:
        rate_count_raw = mapping.get("rate_count")
        if not isinstance(rate_count_raw, dict):
            _fail(f"{path}.rate_count", "必须是对象 {side, skill_types}")
        side = str(rate_count_raw.get("side", "ENEMY")).strip().upper()
        if side not in ("ENEMY", "TEAM"):
            _fail(f"{path}.rate_count.side", "必须是 ENEMY 或 TEAM")
        types_raw = rate_count_raw.get("skill_types")
        if not isinstance(types_raw, (list, tuple)) or not types_raw:
            _fail(
                f"{path}.rate_count.skill_types",
                "必须是非空数组（如 [\"COMMAND\", \"PASSIVE\"]）",
            )
        counted_types: list[str] = []
        for item in types_raw:
            name = str(item).strip().upper()
            if name not in SKILL_TYPE_NAMES:
                _fail(
                    f"{path}.rate_count.skill_types",
                    f"未知战法类型：{item}（须为 {SKILL_TYPE_NAMES} 之一）",
                )
            if name not in counted_types:
                counted_types.append(name)
        rate_count = RateCountSpec(
            side=side, skill_types=tuple(counted_types)
        )
    rate = mapping.get("rate")
    if rate is not None:
        if state_id in ("first_aid", "recuperation"):
            _fail(
                f"{path}.rate",
                "治疗率已改名 heal_coefficient（治疗公式的回复系数，"
                "DAMAGE_RATIO 模型下为损兵比例）",
            )
        rate = _require_number(rate, f"{path}.rate", minimum=-0.99)
    if state_id == "chain_link" and "effect_chance" in mapping:
        _fail(
            f"{path}.effect_chance",
            "治疗比例已改名 heal_ratio（Σ反馈最终伤害的治疗比例）",
        )
    if state_id == "chain_link":
        # v4.71：两个比例各自用专用缩放键，不再借用其它通道（无兼容别名）。
        if "output_scaling" in mapping:
            _fail(
                f"{path}.output_scaling",
                "反馈比例的智力缩放已改名 rate_scaling"
                "（不再借用 output_scaling）",
            )
        if "effect_chance_scaling" in mapping:
            _fail(
                f"{path}.effect_chance_scaling",
                "治疗比例的智力缩放已改名 heal_ratio_scaling"
                "（不再借用 effect_chance_scaling）",
            )
    elif "heal_ratio_scaling" in mapping:
        _fail(
            f"{path}.heal_ratio_scaling",
            "只有 chain_link 支持 heal_ratio_scaling（治疗比例的智力缩放）",
        )
    if state_id == "guard" and "output_scaling" in mapping:
        # v4.71：净化概率的智力缩放有专用键 dispel_chance_scaling（v4.61），
        # 不再借用 output_scaling 通道（无兼容别名）。
        _fail(
            f"{path}.output_scaling",
            "净化概率的智力缩放已改名 dispel_chance_scaling"
            "（不再借用 output_scaling）",
        )
    if "scaling" in mapping or (
        "output_scaling" in mapping and state_id not in ("chain_link", "guard")
    ):
        # v4.81 统一执行路径：状态条目的旧通道 scaling / output_scaling 退役
        #（幅度缩放写 rate_scaling；chain_link / guard 的改名提示在上方）。
        _fail(
            f"{path}.scaling" if "scaling" in mapping else f"{path}.output_scaling",
            "状态条目不再读取旧通道 scaling / output_scaling；"
            "幅度缩放写 rate_scaling（铁索反馈 / 援护净化有各自的专用键）",
        )
    if state_id == "ming_ce" and "rate" in mapping:
        _fail(
            f"{path}.rate",
            "触发概率已改名 effect_chance（明策触发概率）",
        )
    heal_ratio = mapping.get("heal_ratio")
    if heal_ratio is not None:
        if state_id != "chain_link":
            _fail(f"{path}.heal_ratio", "只有 chain_link 支持 heal_ratio（治疗比例）")
        heal_ratio = _require_number(
            heal_ratio, f"{path}.heal_ratio", minimum=0.0, maximum=1.0
        )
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
    _validate_activation_chance(state_id, rate, path)
    damage_type = mapping.get("damage_type")
    if damage_type is not None:
        damage_type = _require_str(damage_type, f"{path}.damage_type").upper()
        # 持续伤害状态额外放行 HIGHER_OF_ATTACK_AND_INTELLIGENCE（叛逃
        # 动态路由的显式写法，十面埋伏口径）；arena_* 增减伤状态不变。
        allowed_names = (
            DOT_DAMAGE_TYPE_NAMES
            if state_id in _DOT_STATE_IDS
            else DAMAGE_TYPE_NAMES
        )
        if damage_type not in allowed_names:
            _fail(
                f"{path}.damage_type",
                f"必须是 {allowed_names} 之一",
            )
        if state_id not in ARENA_MODIFIER_STATE_IDS and (
            state_id not in _DOT_STATE_IDS
        ):
            _fail(
                f"{path}.damage_type",
                "只有 arena_* 增减伤状态与持续伤害状态支持 damage_type",
            )
    requirement = _optional_str(mapping.get("requirement"), f"{path}.requirement")
    if requirement is not None:
        requirement = requirement.lower()
        if requirement not in ("inherit_skill", "normal_attack", "continuous"):
            _fail(
                f"{path}.requirement",
                "requirement 仅支持 inherit_skill（只对自带槽战法伤害生效）、"
                "normal_attack（只对普通攻击伤害生效）或 "
                "continuous（只对持续性状态伤害生效）",
            )
        if (
            requirement == "inherit_skill"
            and state_id
            not in (
                ARENA_OUTGOING_UP_STATE_ID,
                ARENA_OUTGOING_DOWN_STATE_ID,
            )
        ):
            _fail(
                f"{path}.requirement",
                "requirement=inherit_skill 仅支持 arena_outgoing_up / arena_outgoing_down",
            )
        if requirement == "normal_attack" and state_id not in ARENA_MODIFIER_STATE_IDS:
            _fail(
                f"{path}.requirement",
                "requirement=normal_attack 仅支持 arena_* 增减伤状态",
            )
        if requirement == "continuous" and state_id not in (
            ARENA_INCOMING_UP_STATE_ID,
            ARENA_INCOMING_DOWN_STATE_ID,
        ):
            _fail(
                f"{path}.requirement",
                "requirement=continuous 仅支持 arena_incoming_up / arena_incoming_down",
            )
    # skill_types（复数，2026-12-20 奇兵间道口径）：只对指定战法类型的战法
    # 伤害生效。注意与单数 skill_type（arena_activation_* 发动率过滤）区分。
    skill_types: tuple[str, ...] = ()
    raw_skill_types = mapping.get("skill_types")
    if raw_skill_types is not None:
        if isinstance(raw_skill_types, str) or not isinstance(
            raw_skill_types, (list, tuple)
        ):
            _fail(
                f"{path}.skill_types",
                "必须是战法类型数组，如 [\"ACTIVE\"]",
            )
        parsed_types: list[str] = []
        for index, item in enumerate(raw_skill_types):
            name = _require_str(
                item, f"{path}.skill_types[{index}]"
            ).upper()
            if name not in _ARENA_DAMAGE_SKILL_TYPES:
                _fail(
                    f"{path}.skill_types[{index}]",
                    "必须是 ACTIVE / ASSAULT / PASSIVE / COMMAND / "
                    "TROOP / FORMATION 之一",
                )
            if name not in parsed_types:
                parsed_types.append(name)
        if not parsed_types:
            _fail(
                f"{path}.skill_types",
                "不能为空列表（省略该键即表示不限战法类型）",
            )
        skill_types = tuple(parsed_types)
        if state_id not in ARENA_MODIFIER_STATE_IDS:
            _fail(
                f"{path}.skill_types",
                "只有 arena_* 增减伤状态支持 skill_types",
            )
    skill_type, skill_slot = _parse_activation_scope(state_id, mapping, path)
    # v5.35（玉玺）：仅 arena_activation_up——准备战法适用的另一档幅度。
    prepared_rate = mapping.get("prepared_rate")
    if prepared_rate is not None:
        if state_id != ARENA_ACTIVATION_UP_STATE_ID:
            _fail(
                f"{path}.prepared_rate",
                "只有 arena_activation_up 支持 prepared_rate"
                "（准备战法幅度，符命自立口径）",
            )
        prepared_rate = _require_number(
            prepared_rate, f"{path}.prepared_rate",
            minimum=0.0, maximum=1.0,
        )
    # v5.35（劈风）：prepared_only 仅 arena_activation_up——true = 只对准备
    # 战法（preparation_mode REQUIRED）的发动判定生效。
    prepared_only = mapping.get("prepared_only", False)
    if not isinstance(prepared_only, bool):
        _fail(f"{path}.prepared_only", "应为 true/false")
    if prepared_only and state_id != ARENA_ACTIVATION_UP_STATE_ID:
        _fail(
            f"{path}.prepared_only",
            "只有 arena_activation_up 支持 prepared_only",
        )
    # v5.35（祝福）：固定减伤点数，仅 arena_flat_reduction。
    amount = mapping.get("amount")
    if amount is not None:
        if state_id != ARENA_FLAT_REDUCTION_STATE_ID:
            _fail(
                f"{path}.amount",
                f"只有 {ARENA_FLAT_REDUCTION_STATE_ID} 支持 amount",
            )
        amount = _require_number(amount, f"{path}.amount", minimum=0.0)
    skip_prepare_chance = mapping.get("skip_prepare_chance")
    if skip_prepare_chance is not None:
        if state_id not in (ARENA_ACTIVATION_UP_STATE_ID, "jin_nang"):
            _fail(
                f"{path}.skip_prepare_chance",
                "只有 arena_activation_up / jin_nang 支持 skip_prepare_chance",
            )
        skip_prepare_chance = _require_number(
            skip_prepare_chance, f"{path}.skip_prepare_chance",
            minimum=0.0, maximum=1.0,
        )
    skip_prepare_chance_scaling, skip_prepare_chance_cap, skip_prepare_chance_floor = (
        _parse_chance_modifiers(mapping, path, "skip_prepare_chance")
    )
    # ---- jin_nang（锦囊）专用字段 ----
    if "activation_rate_bonus" in mapping:
        _fail(
            f"{path}.activation_rate_bonus",
            "已改名 activation_chance_increasement（发动率提升倍率，默认 1.0）",
        )
    trigger_chance_odd = _optional_probability(
        mapping.get("trigger_chance_odd"), f"{path}.trigger_chance_odd"
    )
    trigger_chance_odd_scaling, trigger_chance_odd_cap, trigger_chance_odd_floor = (
        _parse_chance_modifiers(mapping, path, "trigger_chance_odd")
    )
    trigger_chance_even = _optional_probability(
        mapping.get("trigger_chance_even"), f"{path}.trigger_chance_even"
    )
    trigger_chance_even_scaling, trigger_chance_even_cap, trigger_chance_even_floor = (
        _parse_chance_modifiers(mapping, path, "trigger_chance_even")
    )
    activation_chance_increasement = _optional_probability(
        mapping.get("activation_chance_increasement"), f"{path}.activation_chance_increasement"
    )
    commander_skip_prepare_chance = _optional_probability(
        mapping.get("commander_skip_prepare_chance"),
        f"{path}.commander_skip_prepare_chance",
    )
    (
        commander_skip_prepare_chance_scaling,
        commander_skip_prepare_chance_cap,
        commander_skip_prepare_chance_floor,
    ) = _parse_chance_modifiers(
        mapping, path, "commander_skip_prepare_chance"
    )
    if "heal_rate" in mapping:
        _fail(
            f"{path}.heal_rate",
            "治疗率已改名 heal_coefficient（治疗公式的回复系数 / jin_nang 主将治疗倍率）",
        )
    heal_coefficient = mapping.get("heal_coefficient")
    if heal_coefficient is not None:
        heal_coefficient = _require_number(
            heal_coefficient, f"{path}.heal_coefficient", minimum=0.0
        )
    heal_coefficient_scaling = parse_attribute_scaling(
        mapping.get("heal_coefficient_scaling"),
        f"{path}.heal_coefficient_scaling",
    )
    if heal_coefficient_scaling is not None and state_id not in (
        "first_aid",
        "recuperation",
    ):
        _fail(
            f"{path}.heal_coefficient_scaling",
            "只有 first_aid / recuperation 支持 heal_coefficient_scaling",
        )
    # v4.96（肉身铁壁）：damage_share 承担的兵刃伤害额外降低比例（施加时
    # 冻结；share_weapon_reduction_scaling 读施加者实时属性放大）。
    share_weapon_reduction = mapping.get("share_weapon_reduction")
    if share_weapon_reduction is not None:
        share_weapon_reduction = _require_number(
            share_weapon_reduction, f"{path}.share_weapon_reduction",
            minimum=0.0, maximum=1.0,
        )
        if state_id != "damage_share":
            _fail(
                f"{path}.share_weapon_reduction",
                "只有 damage_share 支持 share_weapon_reduction",
            )
    share_weapon_reduction_scaling = parse_attribute_scaling(
        mapping.get("share_weapon_reduction_scaling"),
        f"{path}.share_weapon_reduction_scaling",
    )
    if share_weapon_reduction_scaling is not None:
        if state_id != "damage_share" or share_weapon_reduction is None:
            _fail(
                f"{path}.share_weapon_reduction_scaling",
                "只有 damage_share 且声明 share_weapon_reduction 时"
                "才支持 share_weapon_reduction_scaling",
            )
    # v5.09（舍身卫主）：escort 护卫状态转移的伤害类型范围。
    redirect_damage_types_raw = mapping.get("redirect_damage_types")
    redirect_damage_types = None
    if redirect_damage_types_raw is not None:
        if state_id != "escort":
            _fail(
                f"{path}.redirect_damage_types",
                "只有 escort 支持 redirect_damage_types",
            )
        if not isinstance(redirect_damage_types_raw, list) or not all(
            isinstance(item, str) for item in redirect_damage_types_raw
        ):
            _fail(f"{path}.redirect_damage_types", "应为字符串数组")
        scoped = tuple(
            item.strip().upper() for item in redirect_damage_types_raw
        )
        if not scoped or any(
            item not in ("WEAPON", "STRATEGY") for item in scoped
        ):
            _fail(
                f"{path}.redirect_damage_types",
                "取值只能是 WEAPON / STRATEGY（至少一个）",
            )
        redirect_damage_types = tuple(dict.fromkeys(scoped))
    # v4.96（围师必阙）：arena 增减伤每回合线性衰减。
    # v5.35（玉玺）：critical / strategy_critical（会心 / 奇谋几率）同键
    # 同语义——生效几率 = effect_chance × max(0, 1 − round_decay × 经过回合数)。
    round_decay = mapping.get("round_decay")
    if round_decay is not None:
        round_decay = _require_number(
            round_decay, f"{path}.round_decay", minimum=0.0
        )
        if not (
            state_id.startswith("arena_")
            or state_id in ("critical", "strategy_critical")
        ):
            _fail(
                f"{path}.round_decay",
                "只有 arena_* 增减伤状态与 critical / strategy_critical"
                "支持 round_decay",
            )
    # v5.08（奉令护蜀）：命中即消耗——下一次匹配的伤害结算后整个状态
    #（含全部叠层）移除；仅 arena_* 增减伤状态支持。
    # v5.10（垒实迎击）：evasion 也支持——规避掷点后（无论成败）必定
    # 消耗（"下次受到伤害时规避"型一次性规避）。
    consume_on_hit = mapping.get("consume_on_hit", False)
    if not isinstance(consume_on_hit, bool):
        _fail(f"{path}.consume_on_hit", "应为 true/false")
    if consume_on_hit and not (
        state_id.startswith("arena_") or state_id == "evasion"
    ):
        _fail(
            f"{path}.consume_on_hit",
            "只有 arena_* 增减伤状态与 evasion 支持 consume_on_hit",
        )
    # v4.96（疾风骤雨）：repeat 循环内的轮序下限（运行期由执行器读）。
    iteration_index_min = mapping.get("iteration_index_min")
    if iteration_index_min is not None:
        iteration_index_min = _require_int(
            iteration_index_min, f"{path}.iteration_index_min", minimum=1
        )
    # v4.96（高橹连营）：缴械拦截概率（每次尝试普攻掷）。
    # v5.39（P2）：weakness 虚弱失手概率（持有者造成伤害时按概率归零，
    # 缺省 1.0 = 恒归零 = 旧行为；掷骰在伤害管线归零分支）。
    block_probability = mapping.get("block_probability")
    if block_probability is not None:
        block_probability = _require_number(
            block_probability, f"{path}.block_probability",
            minimum=0.0, maximum=1.0,
        )
        if state_id not in ("disarm", "weakness"):
            _fail(
                f"{path}.block_probability",
                "只有 disarm / weakness 支持 block_probability",
            )
    jin_nang_heal_attribute = _optional_str(
        mapping.get("heal_attribute"), f"{path}.heal_attribute"
    )
    if jin_nang_heal_attribute is not None:
        jin_nang_heal_attribute = jin_nang_heal_attribute.upper()
        jin_nang_heal_attribute = _SCALING_ATTRIBUTE_ALIASES.get(
            jin_nang_heal_attribute, jin_nang_heal_attribute
        )
        if jin_nang_heal_attribute not in SCALING_ATTRIBUTE_NAMES:
            _fail(
                f"{path}.heal_attribute",
                f"必须是 {SCALING_ATTRIBUTE_NAMES} 之一",
            )
    if (
        trigger_chance_odd is not None
        or trigger_chance_even is not None
        or activation_chance_increasement is not None
        or commander_skip_prepare_chance is not None
        or jin_nang_heal_attribute is not None
    ) and state_id != "jin_nang":
        _fail(
            path,
            "trigger_chance_odd / trigger_chance_even / activation_chance_increasement / "
            "commander_skip_prepare_chance / heal_attribute "
            "只有 jin_nang 支持",
        )
    if state_id == "jin_nang" and (
        trigger_chance_odd is None or trigger_chance_even is None
    ):
        _fail(
            path,
            "jin_nang 必须同时提供 trigger_chance_odd 与 trigger_chance_even",
        )
    effect_chance = _parse_effect_chance(state_id, mapping, path)
    effect_chance_scaling, effect_chance_cap, effect_chance_floor = (
        _parse_chance_modifiers(
            mapping, path, "effect_chance", siblings=("effect_chance_bonus",)
        )
    )
    dispel_chance_scaling, dispel_chance_cap, dispel_chance_floor = (
        _parse_chance_modifiers(mapping, path, "dispel_chance")
    )
    target_mode, target_count = _parse_target_fields(mapping, path)
    scaling = parse_attribute_scaling(
        mapping.get("scaling"), f"{path}.scaling"
    )
    uses = mapping.get("uses")
    if uses is not None:
        uses = _require_int(uses, f"{path}.uses", minimum=1)
        # v4.82（用户口径）：uses 通用化——效果每"确实作用于一次结算/判定"
        # 扣 1、扣尽移除。抵御/警戒维持引擎 remaining_uses 通道；增减伤族
        # 与会心/奇谋由框架账本消费（state_uses.py）；其它状态族消费点
        # 未实装，写了报错（不留死键）。
        if state_id not in _USES_ALLOWED_STATE_IDS:
            _fail(
                f"{path}.uses",
                f"状态 {state_id} 的 uses 消费点未实装（当前支持：增减伤八向"
                " / 最终四向 / 会心 / 奇谋走框架账本，抵御 barrier / 警戒 "
                "vigilance 走引擎次数）；其它状态写了不会生效，请删除该键",
            )
    max_triggers = mapping.get("max_triggers")
    if max_triggers is not None:
        # v5.35（灼裂）：最多生效次数——仅 counterattack 支持（引擎
        # CounterSystem 在每次反击实际造成伤害后扣 1、扣尽移除状态）；
        # 其它状态写了报错（不留死键）。
        max_triggers = _require_int(
            max_triggers, f"{path}.max_triggers", minimum=1
        )
        if state_id != "counterattack":
            _fail(
                f"{path}.max_triggers",
                "只有 counterattack（反击）支持 max_triggers（最多生效次数，"
                "引擎反击结算消耗）；其它状态请删除该键",
            )
    rate_cap = mapping.get("rate_cap")
    if rate_cap is not None:
        rate_cap = _require_number(rate_cap, f"{path}.rate_cap", minimum=0.0)
    rate_floor = mapping.get("rate_floor")
    if rate_floor is not None:
        rate_floor = _require_number(rate_floor, f"{path}.rate_floor", minimum=0.0)
        if rate_cap is not None and rate_floor > rate_cap:
            _fail(f"{path}.rate_floor", "rate_floor 不能大于 rate_cap")
    rate_per_stack = None
    rps_raw = mapping.get("rate_per_stack")
    if rps_raw is not None:
        if not isinstance(rps_raw, dict):
            _fail(f"{path}.rate_per_stack", "必须是 {state_id, per_stack} 对象")
        rps_state = _require_str(
            rps_raw.get("state_id"), f"{path}.rate_per_stack.state_id"
        )
        rps_per = _require_number(
            rps_raw.get("per_stack"), f"{path}.rate_per_stack.per_stack",
            minimum=0.0,
        )
        rate_per_stack = (rps_state, rps_per)
    if state_id == "chain_link" and (
        mapping.get("rate_cap") is not None or mapping.get("rate_floor") is not None
    ):
        # v4.80：铁索连环的 rate_scaling 只冻结反馈比例因子（ratio_factor），
        # rate_cap / rate_floor 在原生与动作两条路径都不读取（此前静默忽略）。
        _fail(
            f"{path}.rate_cap",
            "铁索连环（chain_link）不读取 rate_cap / rate_floor（rate_scaling "
            "只作用于反馈比例因子）；请删除这两个键",
        )
    _rate_keys = [
        key for key in ("rate_scaling", "rate_cap", "rate_floor")
        if mapping.get(key) is not None
    ]
    if (
        _rate_keys
        and state_id != "chain_link"
        and get_special_state_def(state_id) is None
        and state_id not in _RATE_PARAM_STATE_IDS
    ):
        # v4.81 统一执行路径：幅度缩放作用于“spec.rate 可映射进运行参数”
        # 的状态（增减伤 / 发动率 / 破阵 / 警戒 / 倒戈 / 会心 / 转移等，
        # 特殊状态由定义接收 rate）；刚毅 / 明策 / 锦囊 / 免疫 / 急救 /
        # 休整等写 rate_scaling 不生效——统一在共用解析层报错
        #（v4.80 用户确认口径）。
        _fail(
            f"{path}.{_rate_keys[0]}",
            f"状态 {state_id} 的运行参数不读取 rate：{' / '.join(_rate_keys)} "
            "不生效（只缩放 spec.rate 可映射进参数的状态；铁索连环走反馈"
            "比例专用通道）",
        )
    rate_kind = _optional_str(mapping.get("rate_kind"), f"{path}.rate_kind")
    if rate_kind is not None:
        rate_kind = rate_kind.lower()
        special_def_for_kind = get_special_state_def(state_id)
        if special_def_for_kind is None:
            _fail(
                f"{path}.rate_kind",
                "只有通用特殊状态支持 rate_kind",
            )
        elif rate_kind not in (
            effect.kind for effect in special_def_for_kind.effects
        ):
            _fail(
                f"{path}.rate_kind",
                "必须是该特殊状态 effects 中已有的 kind",
            )
    immune_state_raw = mapping.get("immune_state")
    if immune_state_raw is not None and state_id != IMMUNITY_STATE_ID:
        _fail(
            f"{path}.immune_state",
            f"只有 {IMMUNITY_STATE_ID}（免疫）支持 immune_state",
        )
    immune_state = None
    if immune_state_raw is not None:
        try:
            immune_state = parse_string_list_field(immune_state_raw)
        except ValueError as exc:
            _fail(f"{path}.immune_state", str(exc))
        if not immune_state:
            _fail(f"{path}.immune_state", "不能为空")
    transfer_target_raw = mapping.get("transfer_target")
    transfer_target = None
    if transfer_target_raw is not None:
        try:
            transfer_target = parse_string_list_field(transfer_target_raw)
        except ValueError as exc:
            _fail(f"{path}.transfer_target", str(exc))
        if not transfer_target:
            _fail(f"{path}.transfer_target", "不能为空")
        invalid_modes = [
            mode
            for mode in transfer_target
            if mode.upper() not in SPECIAL_TRANSFER_TARGET_MODES
        ]
        if invalid_modes:
            _fail(
                f"{path}.transfer_target",
                "必须是 "
                + " / ".join(SPECIAL_TRANSFER_TARGET_MODES)
                + f"（或其数组/逗号组合）；未知模式：{invalid_modes}",
            )
        _transfer_scope = get_special_state_def(state_id)
        if state_id != HEAL_TRANSFER_STATE_ID and (
            _transfer_scope is None
            or not any(
                effect.kind == SPECIAL_EFFECT_HEALING_TRANSFER
                for effect in _transfer_scope.effects
            )
        ):
            _fail(
                f"{path}.transfer_target",
                f"只有 {HEAL_TRANSFER_STATE_ID} 或带 healing_transfer 效果"
                "的特殊状态支持 transfer_target",
            )
    if state_id == HEAL_TRANSFER_STATE_ID and transfer_target is None:
        _fail(
            f"{path}.transfer_target",
            "heal_transfer 必须提供 transfer_target（SELF = 施加者；"
            "支持数组/逗号多值）",
        )
    max_stacks = mapping.get("max_stacks")
    if max_stacks is not None:
        max_stacks = _require_int(max_stacks, f"{path}.max_stacks", minimum=1)
    stack_group = _optional_str(mapping.get("stack_group"), f"{path}.stack_group")
    # v5.10（百战无怯）：state 动作上的 stack_group 仅 arena_* 增减伤支持
    # （叠层归属组：instance 计数 / remove_state 掉层 / 层数条件都按组，
    # 不误伤其他来源的同状态层）。
    if stack_group is not None and not state_id.startswith("arena_"):
        _fail(
            f"{path}.stack_group",
            "只有 arena_* 增减伤状态支持 stack_group（叠层归属组）",
        )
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
    # v4.92：多属性之和低于施放者（梦·威震华夏恐惧筛选）。
    attributes_sum_condition_raw = mapping.get(
        "target_attributes_sum_below_actor"
    )
    attributes_sum_condition: tuple = ()
    if attributes_sum_condition_raw is not None:
        if isinstance(attributes_sum_condition_raw, str):
            attributes_sum_condition_raw = [
                item.strip()
                for item in attributes_sum_condition_raw.split(",")
                if item.strip()
            ]
        if not isinstance(attributes_sum_condition_raw, (list, tuple)):
            _fail(
                f"{path}.target_attributes_sum_below_actor",
                "必须是属性名数组（如 [\"ATTACK\", \"INTELLIGENCE\"]）",
            )
        normalized = []
        for item in attributes_sum_condition_raw:
            name = str(item).strip().upper()
            if name not in SCALING_ATTRIBUTE_NAMES[:6]:
                _fail(
                    f"{path}.target_attributes_sum_below_actor",
                    "属性必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE"
                    " / CHARISMA / POLITICS",
                )
            normalized.append(name)
        if len(normalized) < 2:
            _fail(
                f"{path}.target_attributes_sum_below_actor",
                "至少需要两个属性（单属性用 target_attribute_below_actor）",
            )
        attributes_sum_condition = tuple(normalized)
    # v5.35（将行其疾）：目标位置匹配的施加条件
    #（damage.follow_up 里的「若命中敌军主将」门，与分支 target_position 同值域）。
    target_position_condition = _optional_str(
        mapping.get("target_position"), f"{path}.target_position"
    )
    if target_position_condition is not None:
        target_position_condition = target_position_condition.upper()
        if target_position_condition not in (
            "COMMANDER",
            "NOT_COMMANDER",
            "DEPUTY_1",
            "DEPUTY_2",
        ):
            _fail(
                f"{path}.target_position",
                "必须是 COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2",
            )
    # v5.35（闭月）：damage_share 的分担者目标模式（施加时解析成具体单位）。
    share_sharer_target = _optional_str(
        mapping.get("share_sharer_target"), f"{path}.share_sharer_target"
    )
    if share_sharer_target is not None:
        if state_id != "damage_share":
            _fail(
                f"{path}.share_sharer_target",
                "只有 damage_share 支持 share_sharer_target（分担者目标模式）",
            )
        share_sharer_target = share_sharer_target.upper()
    stack_mode = str(mapping.get("stack_mode") or "refresh").strip().lower()
    if stack_mode not in ("refresh", "accumulate", "instance"):
        _fail(
            f"{path}.stack_mode",
            "必须是 refresh / accumulate / instance",
        )
    if max_stacks is not None and stack_mode == "refresh":
        # v4.62：叠加上限必须声明叠加方式（写 max_stacks 不写 stack_mode
        # 曾被静默忽略——先登死士"可叠加 4 次"实际一直没叠过）。
        _fail(
            f"{path}.max_stacks",
            "写 max_stacks 时必须同时声明 stack_mode: accumulate / instance"
            "（不叠加请省略 max_stacks，重复施加按状态类别的默认规则处理）",
        )
    refreshable = mapping.get("refreshable", False)
    if not isinstance(refreshable, bool):
        _fail(f"{path}.refreshable", "应为 true/false")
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
    bonus = _parse_state_bonus(mapping.get("bonus"), path)
    # v5.34（天命）：同阵营筛选（仅 state 动作目标层；true = 只对与施加者
    # 同阵营的单位生效）。
    same_faction_as_owner = mapping.get("same_faction_as_owner", False)
    if not isinstance(same_faction_as_owner, bool):
        _fail(f"{path}.same_faction_as_owner", "应为 true/false")
    _reject_unknown_keys(declared_keys, _STATE_SPEC_KEYS, path, "状态")
    return StateSpec(
        state_id=state_id,
        expires_round=expires_round,
        expires_phase=expires_phase,
        expires_action_end=expires_action_end,
        continuous_damage_coefficient=coefficient,
        chance=chance,
        chance_cap=chance_cap,
        chance_bonus=chance_bonus,
        rate=rate,
        rate_bonus=rate_bonus,
        rate_count=rate_count,
        recovery_model=recovery_model,
        attribute=attribute,
        damage_type=damage_type,
        requirement=requirement,
        skill_types=skill_types,
        removable=removable,
        target_mode=target_mode,
        target_count=target_count,
        skill_type=skill_type,
        skill_slot=skill_slot,
        prepared_rate=prepared_rate,
        prepared_only=prepared_only,
        amount=amount,
        skip_prepare_chance=skip_prepare_chance,
        skip_prepare_chance_scaling=skip_prepare_chance_scaling,
        skip_prepare_chance_cap=skip_prepare_chance_cap,
        skip_prepare_chance_floor=skip_prepare_chance_floor,
        trigger_chance_odd=trigger_chance_odd,
        trigger_chance_odd_scaling=trigger_chance_odd_scaling,
        trigger_chance_odd_cap=trigger_chance_odd_cap,
        trigger_chance_odd_floor=trigger_chance_odd_floor,
        trigger_chance_even=trigger_chance_even,
        trigger_chance_even_scaling=trigger_chance_even_scaling,
        trigger_chance_even_cap=trigger_chance_even_cap,
        trigger_chance_even_floor=trigger_chance_even_floor,
        activation_chance_increasement=activation_chance_increasement,
        commander_skip_prepare_chance=commander_skip_prepare_chance,
        commander_skip_prepare_chance_scaling=commander_skip_prepare_chance_scaling,
        commander_skip_prepare_chance_cap=commander_skip_prepare_chance_cap,
        commander_skip_prepare_chance_floor=commander_skip_prepare_chance_floor,
        heal_coefficient=heal_coefficient,
        heal_coefficient_scaling=heal_coefficient_scaling,
        share_weapon_reduction=share_weapon_reduction,
        share_weapon_reduction_scaling=share_weapon_reduction_scaling,
        redirect_damage_types=redirect_damage_types,
        round_decay=round_decay,
        consume_on_hit=consume_on_hit,
        iteration_index_min=iteration_index_min,
        block_probability=block_probability,
        heal_attribute=jin_nang_heal_attribute,
        heal_ratio=heal_ratio,
        effect_chance=effect_chance,
        effect_chance_cap=effect_chance_cap,
        effect_chance_floor=effect_chance_floor,
        dispel_chance=(
            _require_number(
                mapping["dispel_chance"], f"{path}.dispel_chance",
                minimum=0.0, maximum=1.0,
            )
            if "dispel_chance" in mapping
            else None
        ),
        dispel_chance_scaling=dispel_chance_scaling,
        dispel_chance_cap=dispel_chance_cap,
        dispel_chance_floor=dispel_chance_floor,
        effect_chance_bonus=effect_chance_bonus,
        scaling=scaling,
        chance_scaling=chance_scaling,
        chance_floor=chance_floor,
        effect_chance_scaling=effect_chance_scaling,
        output_scaling=parse_attribute_scaling(
            mapping.get("output_scaling"), f"{path}.output_scaling"
        ),
        heal_ratio_scaling=parse_attribute_scaling(
            mapping.get("heal_ratio_scaling"), f"{path}.heal_ratio_scaling"
        ),
        uses=uses,
        max_triggers=max_triggers,
        rate_scaling=rate_scaling,
        rate_cap=rate_cap,
        rate_floor=rate_floor,
        rate_per_stack=rate_per_stack,
        rate_kind=rate_kind,
        immune_state=immune_state,
        transfer_target=transfer_target,
        max_stacks=max_stacks,
        stack_group=stack_group,
        target_attribute_below_actor=attribute_condition,
        target_attributes_sum_below_actor=attributes_sum_condition,
        target_position=target_position_condition,
        share_sharer_target=share_sharer_target,
        target_names=target_names,
        stack_mode=stack_mode,
        refreshable=refreshable,
        prepared=prepared,
        convert_round=convert_round,
        bonus=bonus,
        priority=priority,
        loss_conditions=loss_conditions,
        admission_group=_optional_str(
            mapping.get("admission_group"), f"{path}.admission_group"
        ),
        same_faction_as_owner=same_faction_as_owner,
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
    if target_count is not None and isinstance(target_count, list):
        # [min, max] 范围由调用方经 _parse_count_range 解析
        # （目前仅 damage 动作支持；其余效果类型此处置 None 忽略）。
        target_count = None
    elif target_count is not None:
        target_count = _require_int(target_count, f"{path}.target_count", minimum=1)
    return target_mode, target_count


def _parse_damages(
    mapping: dict[str, Any], path: str, guard=None
) -> list[DamageSpec]:
    damages_raw = mapping.get("damage", mapping.get("damages"))
    damages: list[DamageSpec] = []
    if damages_raw is not None:
        entries = damages_raw if isinstance(damages_raw, list) else [damages_raw]
        for i, entry in enumerate(entries):
            item_path = f"{path}.damage[{i}]"
            if isinstance(entry, dict) and "type" not in entry and "damage_type" in entry:
                # 与 effects 数组一致的键名兼容：damage_type 即伤害类型。
                entry = {**entry, "type": entry["damage_type"]}
            damage = parse_damage_spec(entry, item_path)
            if guard is not None:
                guard("damage", damage, item_path)
            damages.append(damage)
    return damages


def _parse_states(
    mapping: dict[str, Any], path: str, guard=None
) -> list[StateSpec]:
    states_raw = mapping.get("apply_states", [])
    states: list[StateSpec] = []
    for i, entry in enumerate(_require_list(states_raw, f"{path}.apply_states")):
        item_path = f"{path}.apply_states[{i}]"
        state = parse_state_spec(entry, item_path)
        if guard is not None:
            guard("state", state, item_path)
        states.append(state)
    return states


def _parse_recovery_spec(raw: Any, path: str) -> RecoverySpec:
    if isinstance(raw, dict):
        mapping = _require_mapping(raw, path)
        if "rate" in mapping:
            _fail(
                f"{path}.rate",
                "治疗率已改名 heal_coefficient（治疗率公式系数）",
            )
        _reject_unknown_keys(mapping, _RECOVERY_SPEC_KEYS, path, "治疗")
        # v5.41：split_among_targets——治疗量基值按本次实际目标数平分。
        # 非布尔先报；「与 heal_coefficient / amount 至少一个同写」放在
        # 治疗量解析分支之前（heal_coefficient 读取之后），只写键不写
        # 治疗量时先报这条、而不是落到 amount 缺省报错。
        split_among_targets = mapping.get("split_among_targets", False)
        if not isinstance(split_among_targets, bool):
            _fail(f"{path}.split_among_targets", "应为 true/false")
        heal_coefficient = mapping.get("heal_coefficient")
        if (
            split_among_targets
            and heal_coefficient is None
            and "amount" not in mapping
            and "value" not in mapping
        ):
            _fail(
                f"{path}.split_among_targets",
                "split_among_targets 需要与 heal_coefficient 或 amount "
                "至少一个同写",
            )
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
        if heal_coefficient is not None:
            heal_coefficient = _require_number(
                heal_coefficient, f"{path}.heal_coefficient", minimum=0.0
            )
            # v5.35（契约 C8，用户口径）：attribute 可省略——省略 / null /
            # 显式 "NONE" 都表示不取属性（影响属性值 = 0，直接用兵力回复
            # 计算）。显式写法的 NONE 映射放在 .upper() 与集合校验之前。
            if attribute is None:
                attribute_name = None
            else:
                attribute_raw = _require_str(attribute, f"{path}.attribute")
                if attribute_raw.strip().upper() == "NONE":
                    attribute_name = None
                else:
                    attribute_raw = attribute_raw.upper()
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
        # coefficient_bonus（v4.70）：只对治疗率公式有意义（固定量治疗没有
        # 系数可加）；治疗动作允许 scope: TARGET（读被治疗者的量）。
        coefficient_bonus = _parse_coefficient_bonus(
            mapping.get("coefficient_bonus"), path, allow_target_scope=True
        )
        if coefficient_bonus is not None and heal_coefficient is None:
            _fail(
                f"{path}.coefficient_bonus",
                "coefficient_bonus 需要与 heal_coefficient（治疗率公式）同用",
            )
        target_mode, target_count = _parse_target_fields(mapping, path)
        return RecoverySpec(
            amount=amount,
            target_mode=target_mode,
            target_count=target_count,
            heal_coefficient=heal_coefficient,
            attribute=attribute_name,
            source_troops=source_troops,
            coefficient_bonus=coefficient_bonus,
            split_among_targets=split_among_targets,
        )
    amount = _require_int(raw, path, minimum=0)
    return RecoverySpec(amount=amount)


def _parse_recoveries(
    mapping: dict[str, Any], path: str, guard=None
) -> list[RecoverySpec]:
    recoveries_raw = mapping.get("recovery", [])
    entries = (
        recoveries_raw if isinstance(recoveries_raw, list) else [recoveries_raw]
    )
    recoveries: list[RecoverySpec] = []
    for i, entry in enumerate(entries):
        item_path = f"{path}.recovery[{i}]"
        recovery = _parse_recovery_spec(entry, item_path)
        if guard is not None:
            guard("recovery", recovery, item_path)
        recoveries.append(recovery)
    return recoveries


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
        max_count = None
        max_min = None
        max_max = None
        if isinstance(max_raw, list):
            # v4.81 修复：区间分支此前把 {"max": …} 交给按 target_count 取值
            # 的解析器，恒回退默认 1——追亡夺气“移除 2-4 个”一直按 1 个移除。
            max_min, max_max = _parse_count_range(
                {"max": max_raw}, f"{path}.dispel.max", default=1, key="max"
            )
        elif max_raw is not None:
            max_count = _require_int(max_raw, f"{path}.dispel.max", minimum=1)
        side_raw = dispel_mapping.get("side")
        if side_raw is None:
            dispel = DispelSpec(
                max=max_count, max_min=max_min, max_max=max_max
            )
        else:
            side = _require_str(side_raw, f"{path}.dispel.side").lower()
            if side == "buff":
                dispel = DispelSpec(
                    max=max_count, max_min=max_min, max_max=max_max
                )
            elif side == "debuff":
                if mapping.get("cleanse") is not None:
                    _fail(
                        path,
                        "dispel(side=debuff) 与 cleanse 不能同时出现："
                        "负面状态统一用 cleanse",
                    )
                # v4.97：区间写法同样生效（与 dispel 同构）。
                cleanse = CleanseSpec(
                    max=max_count, max_min=max_min, max_max=max_max
                )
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
        c_max_count = None
        c_max_min = None
        c_max_max = None
        if isinstance(max_raw, list):
            # v4.97：区间写法与顶层 dispel 同构——执行时随机取数量
            # （此前区间被丢弃、静默变成不限数量）。
            c_max_min, c_max_max = _parse_count_range(
                {"max": max_raw}, f"{path}.cleanse.max", default=1, key="max"
            )
        elif max_raw is not None:
            c_max_count = _require_int(max_raw, f"{path}.cleanse.max", minimum=1)
        cleanse = CleanseSpec(max=c_max_count, max_min=c_max_min, max_max=c_max_max)

    return dispel, cleanse


def _retire_transition_states(mapping: dict[str, Any], path: str) -> None:
    """v4.81：transition_states（旧写法 own_states / remove_states）退役。"""

    for key in ("transition_states", "own_states", "remove_states"):
        if key in mapping:
            _fail(
                f"{path}.{key}",
                "transition_states（旧写法 own_states / remove_states）已于 "
                "v4.81 随统一执行路径退役。按回合数转正用状态条目的 "
                "prepared: true + convert_round；特殊状态转化用 "
                "special_states 的 convert_to / convert_round",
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
    mapping: dict[str, Any], path: str, guard=None
) -> tuple[list[DamageSpec], list[StateSpec], list[RecoverySpec], tuple[EffectRef, ...]]:
    """解析统一 ``effects`` 数组，保留声明顺序。

    ``guard``：原生条目守卫 ``(kind, spec, path)``（战法级 effects 走原生
    结算路径，v4.78 起遇到只有 JSON 动作路径支持的能力时报错）。
    """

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
            damage = parse_damage_spec(payload, item_path)
            if guard is not None:
                guard("damage", damage, item_path)
            damages.append(damage)
            order.append(EffectRef("damage", len(damages) - 1))
        elif kind == "state":
            state = parse_state_spec(item, item_path)
            if guard is not None:
                guard("state", state, item_path)
            states.append(state)
            order.append(EffectRef("state", len(states) - 1))
        else:
            recovery = _parse_recovery_spec(item, item_path)
            if guard is not None:
                guard("recovery", recovery, item_path)
            recoveries.append(recovery)
            order.append(EffectRef("recovery", len(recoveries) - 1))

    return damages, states, recoveries, tuple(order)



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
        damages, states, recoveries, order = _parse_effect_entries(
            mapping, path
        )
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
    _retire_transition_states(mapping, path)
    block = EffectBlock(
        target_mode=target_mode,
        target_count=target_count,
        damages=tuple(damages),
        states=tuple(states),
        recoveries=tuple(recoveries),
        dispel=block_dispel,
        cleanse=block_cleanse,
        effect_order=order,
    )
    if not block.has_effects:
        _fail(
            path,
            "prepare_effects 至少需要 damage / apply_states / recovery / "
            "dispel / cleanse 中的一项",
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

# attribute/attributes 动作的整值保留字：``combat`` = 四战斗属性
# （武力/统率/智力/速度，战法描述说"全属性"时默认用它），``all`` =
# 全部六属性（含魅力/政治，仅描述明说"全属性（包含魅力、政治）"时使用）。
# 保留字只支持作为整值（字符串或单元素数组），不支持嵌在数组中间。
_COMBAT_ATTRIBUTE_NAMES = ("attack", "defense", "intelligence", "speed")
_ATTRIBUTE_KEYWORD_NAMES = {
    "combat": _COMBAT_ATTRIBUTE_NAMES,
    "all": _ACTION_ATTRIBUTE_NAMES,
}

# “提高目标的最高属性”（v4.70，文昭济民口径）：attribute 动作整值保留字。
# 取哪个属性取决于每个目标当时的四维，无法在解析期展开——产出单个标记
# spec，执行期逐目标解析（见 action_executor._execute_attribute）。
HIGHEST_ATTRIBUTE_KEYWORD = "highest"


def _parse_attribute_names(raw: Any, path: str) -> tuple[str, ...]:
    """属性动作的 attribute/attributes 字段：字符串或字符串数组。

    大小写不敏感；``combat`` / ``all`` 保留字展开为对应属性元组。
    """
    if isinstance(raw, str):
        names: tuple[str, ...] = (raw.lower(),)
    elif isinstance(raw, list):
        if not raw:
            _fail(path, "不能为空数组")
        names = tuple(
            _require_str(item, f"{path}[{index}]").lower()
            for index, item in enumerate(raw)
        )
    else:
        _fail(path, "应为字符串或字符串数组")
    expanded: list[str] = []
    for index, name in enumerate(names):
        if name in _ATTRIBUTE_KEYWORD_NAMES:
            expanded.extend(_ATTRIBUTE_KEYWORD_NAMES[name])
            continue
        if name not in _ACTION_ATTRIBUTE_NAMES:
            _fail(
                f"{path}[{index}]" if len(names) > 1 else path,
                f"必须是 {_ACTION_ATTRIBUTE_NAMES} "
                f"或保留字 {tuple(_ATTRIBUTE_KEYWORD_NAMES)} 之一",
            )
        expanded.append(name)
    if len(set(expanded)) != len(expanded):
        _fail(path, "展开后的属性不能重复")
    return tuple(expanded)
_TRIGGER_EVENTS = (
    "BATTLE_START",
    "PRE_BATTLE_SKILL",
    "ROUND_START",
    "PREPARE_SKILL_START",
    # v5.14 准备流程：准备前效果完成 → 开始准备 → （下次行动）准备完成。
    "PREPARE_EFFECTS_FINISHED",
    "PREPARE_STARTED",
    "PREPARE_FINISHED",
    "ACTIVE_SKILL_BEFORE",
    "ACTIVE_SKILL_CAST",
    "ACTIVE_SKILL_AFTER",
    "ASSAULT_SKILL_BEFORE",
    "ASSAULT_SKILL_CAST",
    "ASSAULT_SKILL_AFTER",
    "NORMAL_ATTACK_START",
    "NORMAL_ATTACK_BEFORE",
    "NORMAL_ATTACK_AFTER",
    "ALLY_CONTROL_APPLIED",
    # v5.11（持节镇西）：伤害算术公式计算前（命中判定后）——触发器施加
    # 的属性 buff 影响本次伤害；payload 无 damage（阈值类条件不适用）。
    "BEFORE_DAMAGE_DEALT",
    "BEFORE_DAMAGE_RECEIVED",
    "DAMAGE_DEALT",
    "DAMAGE_RECEIVED",
    "ALLY_ACTION_START",
    "UNIT_ACTION_START",
    "SELF_ACTION_START",
    "ACTION_START_SKILLS",
    "UNIT_ACTION_END",
    "SELF_ACTION_END",
    "ALLY_ACTION_END",
    "ROUND_END",
    "ENEMY_COMMANDER_BEFORE_ACTION",
    "UNIT_HEALED",
    "STATE_STACKS_REACHED",
    # v5.35（玄妙）：规避成功——由框架触发系统订阅引擎 DAMAGE_PREVENTED
    # （reason_state_id == "evasion"）后派发；subject = 规避者。
    "EVADED",
)

# 战法发动类事件：类型已由事件名决定（不再接受 skill_types），主体缺省为
# 触发器拥有者本人。
# v4.76（2026-12-02 用户口径）：event 数组可以混装**任意**触发时机——同一组
# 动作 / 条件 / 次数上限挂多个时机（如胜勇逐寇"发动主动 / 突击战法后或造成
# 伤害后"共用一条触发器、每回合上限合计）。各时机仍按各自规则解释：战法发动
# / 普攻类事件主体缺省自己，伤害 / 受疗 / 行动类事件不套用缺省。
_SKILL_CAST_EVENTS = frozenset(
    {
        "ACTIVE_SKILL_BEFORE",
        "ACTIVE_SKILL_CAST",
        "ACTIVE_SKILL_AFTER",
        "ASSAULT_SKILL_BEFORE",
        "ASSAULT_SKILL_CAST",
        "ASSAULT_SKILL_AFTER",
    }
)
# 已退役的触发事件名（2026-11-23 改为“动作 × 时机”命名）：配置报错并提示新写法。
_RETIRED_TRIGGER_EVENTS = {
    "ACTIVE_SKILL_READY": (
        "已改名 ACTIVE_SKILL_BEFORE（成功发动主动战法前）；主体缺省为自己，"
        "观察他人发动写 subject_side"
    ),
    "ACTIVE_SKILL_ACTIVATED": "已改名 ACTIVE_SKILL_AFTER（成功发动主动战法后）",
    "ALLY_SKILL_ACTIVATED": (
        "已改名 ACTIVE_SKILL_AFTER / ASSAULT_SKILL_AFTER（两类都要时 event "
        "写数组）；主体缺省为自己，观察我军发动写 subject_side: TEAM"
    ),
    "ALLY_NORMAL_ATTACK": (
        "已改名 NORMAL_ATTACK_AFTER（普通攻击命中后）；我军普攻写 "
        "subject_side: TEAM，被攻击者阵营写 target_side"
    ),
    "NORMAL_ATTACK_DEALT": "已改名 NORMAL_ATTACK_AFTER（主体缺省即自己）",
    "NORMAL_ATTACK_RECEIVED": (
        "已改名 NORMAL_ATTACK_AFTER；自己被普攻写 subject_side: ANY + "
        "target_side: SELF"
    ),
    "NORMAL_ATTACK_INCOMING": (
        "已改名 NORMAL_ATTACK_BEFORE（普攻目标发布，主体=攻击者）；"
        "自己即将被普攻写 subject_side: ANY + target_side: SELF"
    ),
    "ACTIVE_SKILL_PREPARING": "已改名 ACTIVE_SKILL_BEFORE",
    "ACTIVE_SKILL_PREPARE": "已改名 ACTIVE_SKILL_BEFORE",
    "ACTIVE_SKILL_BEFORE_ACTIVATION": "已改名 ACTIVE_SKILL_BEFORE",
    "PREPARE_ACTIVE_SKILL": "已改名 ACTIVE_SKILL_BEFORE",
    "PREPARE_SKILL_READY": "已改名 PREPARE_SKILL_START",
}


def _parse_count_range(
    mapping: dict[str, Any], path: str, *, default: int = 1,
    key: str = "target_count",
) -> tuple[int, int]:
    raw = mapping.get(key)
    if raw is None:
        return default, default
    if isinstance(raw, list):
        if len(raw) != 2:
            _fail(f"{path}.{key}", "范围必须是 [最小, 最大]")
        low = _require_int(raw[0], f"{path}.{key}[0]", minimum=1)
        high = _require_int(raw[1], f"{path}.{key}[1]", minimum=1)
        if low > high:
            _fail(f"{path}.{key}", "最小值不能大于最大值")
        return low, high
    value = _require_int(raw, f"{path}.{key}", minimum=1)
    return value, value


def _parse_target_entries(
    target_raw: Any, path: str
) -> tuple[TargetEntrySpec, ...]:
    """数组目标条目（group / steal 共用，v4.84）：条目各自选人后按声明
    顺序拼接、不去重（刀出如霆"自身+随机友军优先张苞"、操权御衡
    "敌军全体+友军全体"）。"""
    entries: list[TargetEntrySpec] = []
    for index, item in enumerate(_require_list(target_raw, f"{path}.target")):
        item_path = f"{path}.target[{index}]"
        item_map = _require_mapping(item, item_path)
        mode = canonical_target_name(
            _require_str(item_map.get("target"), f"{item_path}.target")
        )
        if (
            mode not in LEGACY_TARGET_MODE_NAMES
            and not is_known_arena_target_mode(mode)
        ):
            _fail(f"{item_path}.target", "目标模式非法")
        count = _require_int(
            item_map.get("count", 1), f"{item_path}.count", minimum=1
        )
        priority_raw = item_map.get("priority_names", [])
        priority_names = tuple(
            _require_str(name, f"{item_path}.priority_names[{i}]")
            for i, name in enumerate(
                _require_list(priority_raw, f"{item_path}.priority_names")
            )
        )
        entries.append(
            TargetEntrySpec(mode, count=count, priority_names=priority_names)
        )
    if not entries:
        _fail(f"{path}.target", "数组目标至少需要一个条目")
    return tuple(entries)


# v5.34（echo_skill_damage）：解析动作期间可用的本场战法库（原始 dict）。
# parse_skill_spec 入口置位——引用段数值必须在解析期从库里原定义取，
# 用户改原战法时装备特技的额外一击自动跟随。
_SKILL_LIBRARY_FOR_ACTIONS: ContextVar = ContextVar(
    "arena_skill_library_for_actions", default=None
)


def _collect_damage_action_raws(raw: Any, collected: list[dict]) -> None:
    """深度优先收集 actions 树里的 ``damage`` 动作原始 dict（echo_skill_damage
    的 ``damage_index`` 计数口径）：先数当前动作，再依次下钻 ``actions`` /
    ``follow_up`` 与 ``branches[].actions``（先序遍历，从 0 起）。"""

    if not isinstance(raw, list):
        return
    for item in raw:
        if not isinstance(item, dict):
            continue
        if str(item.get("type", "")).strip().lower() == "damage":
            collected.append(item)
        for key in ("actions", "follow_up"):
            if key in item:
                _collect_damage_action_raws(item.get(key), collected)
        branches = item.get("branches")
        if isinstance(branches, list):
            for branch in branches:
                if isinstance(branch, dict):
                    _collect_damage_action_raws(
                        branch.get("actions"), collected
                    )


def _resolve_echo_damage(
    library: Any, skill_id: str, damage_index: int, path: str, target_mode: str
) -> object:
    """echo_skill_damage 的解析期取数：从本场战法库引用第 damage_index 个
    damage 动作（数值原样）。原战法不在库 → 返回 None（执行期静默空转）；
    在库但越界 → 中文报错。目标以 echo 动作声明的为准重选。"""

    if not isinstance(library, dict) or skill_id not in library:
        return None
    entry = library.get(skill_id)
    entry_mapping = _require_mapping(
        entry, f"$.skill_library.{skill_id}"
    )
    collected: list[dict] = []
    _collect_damage_action_raws(entry_mapping.get("actions"), collected)
    if damage_index >= len(collected):
        _fail(
            f"{path}.damage_index",
            f"战法 {skill_id} 的 actions 树里只有 {len(collected)} 个 "
            f"damage 动作，damage_index={damage_index} 不存在",
        )
    raw = collected[damage_index]
    payload = dict(raw)
    # 与 _parse_action 的 damage 分支同款规范化：damage_type → type。
    payload["type"] = payload.get("damage_type", "WEAPON")
    payload.pop("damage_type", None)
    resolved = parse_damage_spec(
        payload, f"$.skill_library.{skill_id}（echo 引用第 {damage_index} 个 damage 动作）"
    )
    # 目标按 echo 动作声明的重新选取（原动作的 target / target_count 不带走）。
    return replace(
        resolved,
        target_mode=target_mode,
        target_count=None,
        target_count_max=None,
    )


def _action_children(action: object) -> tuple[object, ...] | None:
    """容器动作的子动作元组（echo_skill_action 路径寻址用）；
    不是容器（没有 actions 元组）返回 None。"""

    children = getattr(action, "actions", None)
    if isinstance(children, tuple):
        return children
    return None


def _walk_parsed_action_tree(action: object):
    """先序遍历已解析动作子树（echo_skill_action 的 expect_state_id
    结构校验用）：actions / template_actions / patched_actions 元组与
    conditional 的 branches 都下钻。"""

    yield action
    for attr in ("actions", "template_actions", "patched_actions"):
        children = getattr(action, attr, None)
        if isinstance(children, tuple):
            for child in children:
                yield from _walk_parsed_action_tree(child)
    branches = getattr(action, "branches", None)
    if isinstance(branches, tuple):
        for branch in branches:
            yield from _walk_parsed_action_tree(branch)


def _resolve_echo_action(
    library: Any,
    skill_id: str,
    path: tuple[int, ...],
    expect_state_id: str | None,
    path_label: str,
) -> object:
    """echo_skill_action 的解析期取数：把引用战法**按本场库原定义解析**
    （parse_skill_spec 幂等，用户改原战法自动跟随），再按 path 逐层索引
    已解析的 actions 树取子动作。原战法不在库 → 返回 None（执行期静默
    空转）；路径越界 / 穿过非容器动作 / expect_state_id 校验不过 →
    中文报错。"""

    if not isinstance(library, dict) or skill_id not in library:
        return None
    entry = library.get(skill_id)
    entry_mapping = _require_mapping(entry, f"$.skill_library.{skill_id}")
    merged = dict(entry_mapping)
    merged["id"] = skill_id
    referenced = parse_skill_spec(
        merged, f"$.skill_library.{skill_id}", library
    )
    current: tuple[object, ...] | None = referenced.actions
    action: object | None = None
    for depth, index in enumerate(path):
        if current is None or index >= len(current):
            _fail(
                f"{path_label}.path",
                f"路径 {list(path)} 在战法 {skill_id} 的 actions 树里越界"
                f"（第 {depth} 层只有 "
                f"{len(current) if current is not None else 0} 个子动作）",
            )
        action = current[index]
        current = _action_children(action)
    if expect_state_id is not None:
        # 结构校验：解析到的动作（或其子树——如 conditional 的模板 /
        # 分支动作）里必须存在该状态段，防止原战法改结构后静默跑偏。
        found = any(
            str(getattr(node, "state_id", "") or "") == expect_state_id
            for node in _walk_parsed_action_tree(action)
        )
        if not found:
            action_type = type(action).__name__
            _fail(
                f"{path_label}.expect_state_id",
                f"路径 {list(path)} 解析到的 {action_type} 及其子树里"
                f"找不到预期的状态段 {expect_state_id}"
                f"（原战法 {skill_id} 的结构可能已变化，"
                "请核对 path / expect_state_id）",
            )
    return action


def _parse_action(raw: Any, path: str) -> object:
    mapping = _require_mapping(raw, path)
    kind = _require_str(mapping.get("type"), f"{path}.type").lower()
    if kind == "damage":
        payload = dict(mapping)
        payload["type"] = mapping.get("damage_type", "WEAPON")
        payload.pop("damage_type", None)
        # v4.81：final_rate（逐效果最终增减伤）在 damage 动作里直接生效
        #（动作执行器写入 damage_rules 读取的同一通道）。
        return parse_damage_spec(payload, path)
    if kind == "state":
        payload = dict(mapping)
        if "scaling" in payload or "output_scaling" in payload:
            state_id_raw = str(payload.get("state_id") or "").lower()
            if state_id_raw == "guard" and "output_scaling" in payload:
                # 放行给 parse_state_spec 的 v4.71 专用改名提示
                # （dispel_chance_scaling）。
                pass
            else:
                # v4.81：旧通道 scaling / output_scaling 退役——简写与 state
                # 动作同一套报错（不再有“原生写法兜底”）。
                _fail(
                    f"{path}.scaling" if "scaling" in payload else f"{path}.output_scaling",
                    "state 动作不读取旧通道 scaling / output_scaling（已退役）；"
                    "状态幅度用 rate_scaling、施加概率用 chance_scaling、"
                    "生效概率用 effect_chance_scaling",
                )
        if "duration" in payload and "expires_round" not in payload:
            payload["expires_round"] = payload.pop("duration")
        if "duration_phase" in payload and "expires_phase" not in payload:
            payload["expires_phase"] = payload.pop("duration_phase")
        if isinstance(payload.get("target_count"), list):
            # v4.97：state 动作的 target_count 支持 [最小, 最大] 区间
            # （执行时随机取数）。条目级（apply_states 等）维持只收整数。
            low, high = _parse_count_range(payload, path)
            payload = dict(payload)
            payload["target_count"] = low
            return replace(parse_state_spec(payload, path), target_count_max=high)
        return parse_state_spec(payload, path)
    if kind == "recovery":
        if isinstance(mapping.get("target_count"), list):
            # v4.97：recovery 动作的 target_count 区间（同 state 动作）。
            low, high = _parse_count_range(mapping, path)
            payload = dict(mapping)
            payload["target_count"] = low
            return replace(
                _parse_recovery_spec(payload, path), target_count_max=high
            )
        return _parse_recovery_spec(mapping, path)
    if kind == "labeled_attribute":
        # v5.35（道纲）：对带指定武将标签的我方单位（含施加者自己）施加
        # 属性增减；标签集合判定见 unit_labels。数值口径与 attribute 动作
        # 一致（amount × scaling，施加时冻结，缩放读施加者实时属性）。
        labels_raw = mapping.get("labels")
        if not isinstance(labels_raw, (list, tuple)) or not labels_raw:
            _fail(f"{path}.labels", "必须是非空字符串数组")
        labels = tuple(
            _require_str(item, f"{path}.labels[{index}]").lower()
            for index, item in enumerate(labels_raw)
        )
        unknown_labels = [item for item in labels if item not in UNIT_LABEL_NAMES]
        if unknown_labels:
            _fail(
                f"{path}.labels",
                f"必须是 {' / '.join(sorted(UNIT_LABEL_NAMES))} 之一"
                f"（未知标签：{' / '.join(unknown_labels)}）",
            )
        raw_attribute = mapping.get("attribute")
        attribute_name = _require_str(raw_attribute, f"{path}.attribute").upper()
        attribute_name = _SCALING_ATTRIBUTE_ALIASES.get(attribute_name, attribute_name)
        if attribute_name not in SCALING_ATTRIBUTE_NAMES[:6]:
            _fail(
                f"{path}.attribute",
                "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE / CHARISMA / POLITICS",
            )
        mode = _require_str(
            mapping.get("mode", "flat"), f"{path}.mode"
        ).lower()
        if mode not in ("flat", "percent"):
            _fail(f"{path}.mode", "必须是 flat 或 percent")
        amount = _require_number(mapping.get("amount"), f"{path}.amount")
        duration = _require_int(
            mapping.get("duration", 1), f"{path}.duration", minimum=1
        )
        labeled_max_stacks = mapping.get("max_stacks")
        if labeled_max_stacks is not None:
            labeled_max_stacks = _require_int(
                labeled_max_stacks, f"{path}.max_stacks", minimum=1
            )
        removable = mapping.get("removable")
        if removable is not None and not isinstance(removable, bool):
            _fail(f"{path}.removable", "应为 true/false")
        return LabelAttributeSpec(
            labels=labels,
            attribute=attribute_name,
            amount=amount,
            mode=mode,
            scaling=parse_attribute_scaling(
                mapping.get("scaling"), f"{path}.scaling"
            ),
            duration_rounds=duration,
            max_stacks=labeled_max_stacks,
            stack_group=_optional_str(
                mapping.get("stack_group"), f"{path}.stack_group"
            ),
            removable=removable,
        )
    if kind in ("attribute", "steal"):
        target_raw = mapping.get("target")
        target_entries = None
        if isinstance(target_raw, list) and kind == "steal":
            # 数组目标（v4.84）：与 group 同原语，条目按声明顺序拼接。
            target_entries = _parse_target_entries(target_raw, path)
            target_mode = None
        else:
            target_mode = _optional_str(target_raw, f"{path}.target")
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
        floor = mapping.get("floor")
        if floor is not None:
            floor = _require_number(floor, f"{path}.floor")
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        scaling = parse_attribute_scaling(
            mapping.get("scaling"), f"{path}.scaling"
        )
        if kind == "attribute":
            raw_attribute = mapping.get("attribute")
            if (
                isinstance(raw_attribute, str)
                and raw_attribute.strip().lower() == HIGHEST_ATTRIBUTE_KEYWORD
            ):
                attr_names = (HIGHEST_ATTRIBUTE_KEYWORD,)
            else:
                attr_names = _parse_attribute_names(raw_attribute, f"{path}.attribute")
            mode = _require_str(
                mapping.get("mode", "flat"), f"{path}.mode"
            ).lower()
            if mode not in ("flat", "percent"):
                _fail(f"{path}.mode", "必须是 flat 或 percent")
            amount = _require_number(mapping.get("amount"), f"{path}.amount")
            amount_bonus = _parse_rate_bonus(
                mapping.get("amount_bonus"), path, "amount_bonus"
            )
            removable = mapping.get("removable")
            if removable is not None and not isinstance(removable, bool):
                _fail(f"{path}.removable", "应为 true/false")
            # 施加组标签（2026-11-26）：多属性声明（combat / all / 数组）
            # 展开出的兄弟动作是"同一个状态"——缺省自动同组；显式
            # admission_group 可自定义标签名（战报/后续扩展用）。
            explicit_group = _optional_str(
                mapping.get("admission_group"), f"{path}.admission_group"
            )
            if explicit_group is not None and not explicit_group.strip():
                _fail(f"{path}.admission_group", "不能为空白字符串")
            if len(attr_names) > 1:
                admission_group = explicit_group or f"__auto__:{path}"
            else:
                admission_group = explicit_group
            return tuple(
                AttributeActionSpec(
                    target_mode=target_mode,
                    attribute=attribute,
                    amount=amount,
                    mode=mode,
                    scaling=scaling,
                    amount_bonus=amount_bonus,
                    duration_rounds=duration,
                    duration_min=duration_min,
                    duration_max=duration_max,
                    duration_phase=_optional_str(
                        mapping.get("duration_phase"),
                        f"{path}.duration_phase",
                    ),
                    max_stacks=max_stacks,
                    stack_group=_optional_str(
                        mapping.get("stack_group"), f"{path}.stack_group"
                    ),
                    cap=cap,
                    floor=floor,
                    chance=chance,
                    chance_scaling=chance_scaling,
                    chance_cap=chance_cap,
                    chance_floor=chance_floor,
                    removable=removable,
                    admission_group=admission_group,
                )
                for attribute in attr_names
            )
        attr_names = _parse_attribute_names(
            mapping.get("attributes"), f"{path}.attributes"
        )
        # 属性选取：缺省全部；apply_type: random = 每次执行随机抽取
        # apply_amounts 种（与 state 动作多候选的命名一致）。
        apply_type = _optional_str(mapping.get("apply_type"), f"{path}.apply_type")
        apply_amounts = mapping.get("apply_amounts")
        if apply_type is None:
            if apply_amounts is not None:
                _fail(f"{path}.apply_amounts", "apply_amounts 需要搭配 apply_type: random")
            apply_type = "all"
        else:
            apply_type = apply_type.lower()
            if apply_type not in ("all", "random"):
                _fail(
                    f"{path}.apply_type",
                    "apply_type 必须是 random（随机抽取）或 all（全部，缺省）",
                )
            if apply_type == "all":
                if apply_amounts is not None:
                    _fail(
                        f"{path}.apply_amounts",
                        "apply_type: all 偷取全部属性，不需要 apply_amounts",
                    )
            else:
                if apply_amounts is None:
                    apply_amounts = 1
                apply_amounts = _require_int(
                    apply_amounts, f"{path}.apply_amounts", minimum=1
                )
                if apply_amounts > len(attr_names):
                    _fail(
                        f"{path}.apply_amounts",
                        f"apply_amounts 不能超过属性数量（{len(attr_names)}）",
                    )
        amount = _require_number(mapping.get("amount"), f"{path}.amount")
        mode = _require_str(mapping.get("mode", "flat"), f"{path}.mode").lower()
        if mode not in ("flat", "percent"):
            _fail(f"{path}.mode", "必须是 flat 或 percent")
        # 逐目标分支（v4.83，操权御衡口径）：成功 / 失败接续动作与
        # 失败分支概率（每个失败目标执行前再掷）。
        on_success = _parse_actions(
            mapping.get("on_target_success_actions"),
            f"{path}.on_target_success_actions",
        )
        on_fail = _parse_actions(
            mapping.get("on_target_fail_actions"),
            f"{path}.on_target_fail_actions",
        )
        if (on_success or on_fail) and kind != "steal":
            _fail(f"{path}.on_target_success_actions", "只有 steal 支持（attribute 无成功/失败语义）")
        fail_chance = _require_number(
            mapping.get("fail_chance", 1.0), f"{path}.fail_chance",
            minimum=0.0, maximum=1.0,
        )
        # v4.87 偷取动词（战报文案）：操权御衡写 verb: "夺取"；缺省"偷取"。
        verb = _optional_str(mapping.get("verb"), f"{path}.verb")
        if on_fail and fail_chance is None:
            fail_chance = 1.0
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
        # 施加组标签：多属性偷取缺省同组（语义上是一个"属性偷取"状态）；
        # 随机抽取（apply_type: random）每次只偷一种属性，无需分组。
        explicit_group = _optional_str(
            mapping.get("admission_group"), f"{path}.admission_group"
        )
        if explicit_group is not None and not explicit_group.strip():
            _fail(f"{path}.admission_group", "不能为空白字符串")
        if explicit_group is not None:
            steal_group = explicit_group
        elif len(attr_names) > 1 and apply_type == "all":
            steal_group = f"__auto__:{path}"
        else:
            steal_group = None
        return StealActionSpec(
            target_mode=target_mode,
            target_entries=target_entries,
            attributes=attr_names,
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
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
            recipient=recipient,
            apply_type=apply_type,
            apply_amounts=apply_amounts or 1,
            admission_group=steal_group,
            mode=mode,
            on_target_success_actions=tuple(on_success),
            on_target_fail_actions=tuple(on_fail),
            fail_chance=fail_chance,
            verb=verb,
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
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        priority = _parse_transfer_priority(
            mapping.get("priority"), f"{path}.priority", side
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
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
            priority=priority,
        )
    if kind == "group":
        target_raw = mapping.get("target")
        inherit_target = mapping.get("inherit_target", False)
        if not isinstance(inherit_target, bool):
            _fail(f"{path}.inherit_target", "应为 true/false")
        target_as_actor = mapping.get("target_as_actor", False)
        if not isinstance(target_as_actor, bool):
            _fail(f"{path}.target_as_actor", "应为 true/false")
        if target_as_actor and inherit_target:
            _fail(
                f"{path}.target_as_actor",
                "不能与 inherit_target 同时使用",
            )
        target_entries = None
        if isinstance(target_raw, list):
            # 数组目标：条目各自选人后拼接（刀出如霆“自身+随机友军优先张苞”）。
            if inherit_target:
                _fail(
                    f"{path}.target",
                    "数组目标不能与 inherit_target 同时使用",
                )
            target_entries = _parse_target_entries(target_raw, path)
            target_mode = None
        elif target_raw is None:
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
        if "chance" in mapping:
            _fail(
                f"{path}.chance",
                "已改名 chance_all（整组只掷一次）",
            )
        chance = _require_number(
            mapping.get("chance_all", 1.0),
            f"{path}.chance_all",
            minimum=0.0,
            maximum=1.0,
        )
        # v4.61：chance_all 的兄弟键沿用 chance_scaling / chance_cap /
        # chance_floor（与 repeat / repeat_per_dot_type 一致）。
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance_all", prefix="chance"
        )
        return GroupActionSpec(
            target_mode=target_mode,
            actions=actions,
            target_count_min=low,
            target_as_actor=target_as_actor,
            target_count_max=high,
            chance_all=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
            inherit_target=inherit_target,
            target_entries=target_entries,
        )
    if kind == "repeat_per_dot_type":
        actions = _parse_actions(mapping.get("actions"), f"{path}.actions")
        side = str(mapping.get("side") or "ENEMY").strip().upper()
        if side not in ("ENEMY", "TEAM"):
            _fail(f"{path}.side", "必须是 ENEMY 或 TEAM")
        if "chance" in mapping:
            _fail(
                f"{path}.chance",
                "已改名 chance_all（整段只掷一次）",
            )
        chance = _require_number(
            mapping.get("chance_all", 1.0),
            f"{path}.chance_all",
            minimum=0.0,
            maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance_all", prefix="chance"
        )
        return RepeatPerDotTypeActionSpec(
            actions=actions,
            side=side,
            chance_all=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
        )
    if kind == "repeat":
        low = _require_int(mapping.get("min", 1), f"{path}.min", minimum=1)
        high = _require_int(mapping.get("max", low), f"{path}.max", minimum=low)
        actions = _parse_actions(mapping.get("actions"), f"{path}.actions")
        if "chance" in mapping:
            _fail(
                f"{path}.chance",
                "已改名 chance_all（整段只掷一次）",
            )
        chance = _require_number(
            mapping.get("chance_all", 1.0),
            f"{path}.chance_all",
            minimum=0.0,
            maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance_all", prefix="chance"
        )
        iteration_chance = _optional_probability(
            mapping.get("iteration_chance"), f"{path}.iteration_chance"
        )
        (
            iteration_chance_scaling,
            iteration_chance_cap,
            iteration_chance_floor,
        ) = _parse_chance_modifiers(
            mapping, path, "iteration_chance",
            siblings=("iteration_chance_decay",),
        )
        # v4.63（穷追猛打口径）：每成功一轮后的判定概率衰减量（减法）。
        # 声明衰减时概率在执行时只求值一次（见 _execute_repeat）。
        iteration_chance_decay = _optional_probability(
            mapping.get("iteration_chance_decay"),
            f"{path}.iteration_chance_decay",
        )
        if iteration_chance_decay is not None and iteration_chance is None:
            _fail(
                f"{path}.iteration_chance_decay",
                "iteration_chance_decay 必须与 iteration_chance 搭配",
            )
        # v4.96（疾风骤雨）：每轮子伤害动作的伤害率增量（加法）。
        iteration_rate_growth = mapping.get("iteration_rate_growth")
        if iteration_rate_growth is not None:
            iteration_rate_growth = _require_number(
                iteration_rate_growth, f"{path}.iteration_rate_growth"
            )
        return RepeatActionSpec(
            actions=actions, min_times=low, max_times=high, chance_all=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
            iteration_chance=iteration_chance,
            iteration_chance_scaling=iteration_chance_scaling,
            iteration_chance_cap=iteration_chance_cap,
            iteration_chance_floor=iteration_chance_floor,
            iteration_chance_decay=iteration_chance_decay,
            iteration_rate_growth=iteration_rate_growth,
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
        branches_raw = mapping.get("branches")
        conditions_top_raw = mapping.get("conditions")
        if branches_raw is None and conditions_top_raw is None:
            _fail(path, "conditional 需要 branches 或 conditions 之一")
        if branches_raw is not None and conditions_top_raw is not None:
            _fail(path, "branches 与 conditions 不能同时提供")
        # 顶层 actions 作为共享模板：分支可用 overrides 覆盖其参数
        # （藤甲兵/先登死士/飞熊军"分支仅差一个参数"写法）；
        # conditions 简单形式下顶层 actions 是条件匹配后执行的动作。
        template_raw: list[Any] | None = None
        if mapping.get("actions") is not None:
            template_raw = _require_list(
                mapping.get("actions"), f"{path}.actions"
            )
        # v5.41：遍历目标数量 target_count（整数或 [最小, 最大] 区间），
        # 解析口径与 damage / state 动作完全一致（同一 _parse_count_range：
        # 0 / 负数 / 非整数 / min > max 均解析期中文报错）。只对 CHOOSE_N_*
        # 这类消费数量的 iterate 模式生效；SELF / FIXED_ALL_* 等忽略数量
        # 的模式写了也按 damage / state 的既有行为在执行期忽略。
        target_count_min: int | None = None
        target_count_max: int | None = None
        if mapping.get("target_count") is not None:
            target_count_min, target_count_max = _parse_count_range(
                mapping, path
            )

        def _require_iterate_without_count(
            iterate_value: str, ipath: str
        ) -> str:
            # v5.41：iterate SKILL_TARGETS 沿用本次战法（载体）选中的目标组，
            # 数量由载体决定——与 target_count 同写在解析期中文报错。
            if iterate_value == "SKILL_TARGETS" and (
                target_count_min is not None or target_count_max is not None
            ):
                _fail(
                    ipath,
                    "iterate SKILL_TARGETS 沿用本次战法选中的目标组，"
                    "数量由载体决定，不能与 target_count 同写",
                )
            return iterate_value

        branches: list[ConditionalBranchSpec] = []

        def _parse_branch_retarget(branch: dict[str, Any], bp: str) -> bool:
            retarget = branch.get("retarget", False)
            if not isinstance(retarget, bool):
                _fail(f"{bp}.retarget", "应为 true/false")
            return retarget

        def _parse_branch_continue_after_chance_fail(
            branch: dict[str, Any], bp: str
        ) -> bool:
            # v5.39（追加项）：true = 条件匹配但分支概率判定失败时继续
            # 尝试后面的分支；缺省 false（概率失败即终止，与旧版一致）。
            # 写了 true 的分支必须同时带 chance，否则“继续”毫无意义且
            # 容易掩盖笔误。
            value = branch.get("continue_after_chance_fail", False)
            if not isinstance(value, bool):
                _fail(f"{bp}.continue_after_chance_fail", "应为 true/false")
            if value and branch.get("chance") is None:
                _fail(
                    f"{bp}.continue_after_chance_fail",
                    "写了 continue_after_chance_fail 的分支必须带 chance",
                )
            return value

        def _parse_branch_overrides(
            branch: dict[str, Any], bp: str
        ) -> tuple[object, ...] | None:
            raw = branch.get("overrides")
            if raw is None:
                return None
            if branch.get("actions") is not None:
                _fail(f"{bp}.overrides", "分支已有 actions 时不能再用 overrides")
            if template_raw is None:
                _fail(f"{bp}.overrides", "需要与 conditional 的顶层 actions 模板配合")
            overrides_map = _require_mapping(raw, f"{bp}.overrides")
            if not overrides_map:
                _fail(f"{bp}.overrides", "不能为空")
            # v5.16：深拷贝模板——嵌套补丁改的是本分支的副本，模板原始字典
            # 还要留给其余分支按原样解析。
            merged: list[Any] = []
            for item_index, item in enumerate(template_raw):
                item_path = f"{path}.actions[{item_index}]"
                if not isinstance(item, dict):
                    _fail(item_path, "应为对象")
                merged.append(copy.deepcopy(item))
            # v5.16：键可以带路径（"1.follow_up[1]"），补丁值为 null 表示删除
            # 被寻址的对象（整条动作 / 一个键 / 列表元素）。所有寻址按原模板
            # 位置解析，删除延后到全部补丁定位完再执行——后面的序号不串位。
            deletions: list[tuple[Any, Any, Any]] = []
            for key, patch_raw in overrides_map.items():
                key_path = f"{bp}.overrides[{key}]"
                split = _split_override_key(key)
                if split is None:
                    _fail(
                        key_path,
                        "应以动作序号开头（1 起的正整数），"
                        '如 "1"、"1.rate_scaling"、"1.follow_up[1]"',
                    )
                position, trail = split
                if not 1 <= position <= len(merged):
                    _fail(
                        key_path,
                        f"超出 actions 范围 1..{len(merged)}",
                    )
                parent: Any = merged
                accessor: Any = position - 1
                current: Any = merged[position - 1]
                walked = f"模板动作 {position}"
                for name, index in trail:
                    if not isinstance(current, dict):
                        _fail(key_path, f"{walked} 不是对象，不能用 .{name} 寻址")
                    field_label = f"{walked}.{name}"
                    if name not in current:
                        _fail(key_path, f"{walked} 没有 {name} 字段")
                    value = current[name]
                    if index is None:
                        parent, accessor, current = current, name, value
                        walked = field_label
                        continue
                    element_label = f"{field_label}[{index}]"
                    if not isinstance(value, list):
                        _fail(
                            key_path,
                            f"{field_label} 不是列表，不能用 [{index}] 寻址",
                        )
                    if not 1 <= index <= len(value):
                        _fail(key_path, f"{element_label} 超出范围 1..{len(value)}")
                    parent, accessor, current = value, index - 1, value[index - 1]
                    walked = element_label
                if patch_raw is None:
                    deletions.append((parent, accessor, current))
                    continue
                patch = _require_mapping(patch_raw, key_path)
                if not patch:
                    _fail(key_path, "不能为空")
                if "type" in patch:
                    _fail(key_path, "不允许覆盖 type")
                if not isinstance(current, dict):
                    _fail(key_path, f"{walked} 不是对象，不能用对象补丁覆盖")
                current.update(patch)
            for parent, accessor, target in deletions:
                if isinstance(parent, list):
                    # 按对象身份移除：前面的删除不改变后面键已定位到的元素。
                    for offset, item in enumerate(parent):
                        if item is target:
                            del parent[offset]
                            break
                elif isinstance(parent, dict) and parent.get(accessor) is target:
                    del parent[accessor]
            if not merged:
                _fail(f"{bp}.overrides", "不能删除全部模板动作")
            return _parse_actions(merged, f"{bp}.overrides")

        template_actions = (
            _parse_actions(template_raw, f"{path}.actions")
            if template_raw is not None
            else ()
        )

        _BRANCH_CONDITION_KEYS = frozenset({
            "has_state",
            "not_has_state",
            "has_stack_state",
            "state_layers_min",
            "stack_group",
            "side",
            "owner_position",
            "target_attribute_below_actor",
            "target_is_highest_attribute",
            "actor_troops_ratio_below",
            "subject_troops_ratio_below_actor",
            "owner_names",
            "owner_gender",
            "owner_weapon_kind",
            "target_position",
            "target_troops_ratio_above",
            "team_commander_names",
            "enemy_state_holders_min",
            "team_factions_all_distinct",
            "owner_skills_have_commander_effect",
            "has_debuff",
            # 回合范围（与触发器级同口径：min 含下界 / max 含上界，v4.84）。
            "min_round",
            "max_round",
            # 施放次数范围（v4.92，读 arena_cast_counts，梦·威震华夏）。
            "cast_count_min",
            "cast_count_max",
        })
        _CONDITION_GROUP_KEYS = frozenset({"all", "any"})

        def _parse_condition_fields(
            conditions_raw: dict[str, Any], cond_path: str
        ) -> dict[str, Any]:
            """解析扁平分支条件 + all/any 条件组为 ConditionalBranchSpec 参数。"""

            # v4.96（围师必阙）：敌方持有指定状态的人数下限。
            holders_raw = conditions_raw.get("enemy_state_holders_min")
            if holders_raw is not None:
                holders_mapping = _require_mapping(
                    holders_raw, f"{cond_path}.enemy_state_holders_min"
                )
                _holders_states = tuple(
                    _require_str(
                        item,
                        f"{cond_path}.enemy_state_holders_min.states[{i}]",
                    ).lower()
                    for i, item in enumerate(
                        _require_list(
                            holders_mapping.get("states") or [],
                            f"{cond_path}.enemy_state_holders_min.states",
                        )
                    )
                )
                _holders_count = _require_int(
                    holders_mapping.get("count", 1),
                    f"{cond_path}.enemy_state_holders_min.count",
                    minimum=1,
                )
                if not _holders_states:
                    _fail(
                        f"{cond_path}.enemy_state_holders_min.states",
                        "不能为空",
                    )
            else:
                _holders_states = ()
                _holders_count = 0
            fields: dict[str, Any] = {
                "has_state": _optional_str(
                    conditions_raw.get("has_state"),
                    f"{cond_path}.has_state",
                ),
                "not_has_state": _optional_str(
                    conditions_raw.get("not_has_state"),
                    f"{cond_path}.not_has_state",
                ),
                "has_stack_state": _optional_str(
                    conditions_raw.get("has_stack_state"),
                    f"{cond_path}.has_stack_state",
                ),
                "state_layers_min": (
                    _require_int(
                        conditions_raw["state_layers_min"],
                        f"{cond_path}.state_layers_min",
                        minimum=1,
                    )
                    if conditions_raw.get("state_layers_min") is not None
                    else None
                ),
                "stack_group": _optional_str(
                    conditions_raw.get("stack_group"),
                    f"{cond_path}.stack_group",
                ),
                # v5.39：这两个键原先 _optional_str 不校验取值，
                # 写了 TEAM / ANY / CAPTAIN 之类非法值不报错、条件恒真——
                # 与 action_executor._branch_matches 实际只认的取值对齐。
                "side": (
                    _fail(
                        f"{cond_path}.side",
                        "必须是 ALLY / ENEMY / SELF"
                        "（遍历目标相对携带者的阵营）",
                    )
                    if (_side_value := _require_str(
                        conditions_raw["side"], f"{cond_path}.side"
                    ).upper()) not in ("ALLY", "ENEMY", "SELF")
                    else _side_value
                ) if conditions_raw.get("side") is not None else None,
                "owner_position": (
                    _fail(
                        f"{cond_path}.owner_position",
                        "必须是 COMMANDER / NOT_COMMANDER /"
                        " DEPUTY_1 / DEPUTY_2",
                    )
                    if (_position_value := _require_str(
                        conditions_raw["owner_position"],
                        f"{cond_path}.owner_position",
                    ).upper()) not in (
                        "COMMANDER", "NOT_COMMANDER", "DEPUTY_1", "DEPUTY_2",
                    )
                    else _position_value
                ) if conditions_raw.get("owner_position") is not None
                else None,
                "target_attribute_below_actor": _optional_str(
                    conditions_raw.get("target_attribute_below_actor"),
                    f"{cond_path}.target_attribute_below_actor",
                ),
                "actor_troops_ratio_below": _require_number(
                    conditions_raw["actor_troops_ratio_below"],
                    f"{cond_path}.actor_troops_ratio_below",
                    minimum=0.0, maximum=1.0,
                ) if conditions_raw.get("actor_troops_ratio_below") is not None else None,
                "subject_troops_ratio_below_actor": bool(
                    conditions_raw.get("subject_troops_ratio_below_actor")
                ),
                "owner_names": tuple(
                    _require_str(
                        item,
                        f"{cond_path}.owner_names[{i}]",
                    )
                    for i, item in enumerate(
                        _require_list(
                            conditions_raw.get("owner_names") or [],
                            f"{cond_path}.owner_names",
                        )
                    )
                ),
                "owner_gender": (
                    _require_gender(
                        conditions_raw["owner_gender"],
                        f"{cond_path}.owner_gender",
                    )
                    if conditions_raw.get("owner_gender") is not None
                    else None
                ),
                "owner_weapon_kind": _require_weapon_kinds(
                    conditions_raw.get("owner_weapon_kind"),
                    f"{cond_path}.owner_weapon_kind",
                ),
                "target_position": (
                    _require_position(
                        conditions_raw["target_position"],
                        f"{cond_path}.target_position",
                    )
                    if conditions_raw.get("target_position") is not None
                    else None
                ),
                "target_is_highest_attribute": (
                    _require_highest_attribute(
                        conditions_raw["target_is_highest_attribute"],
                        f"{cond_path}.target_is_highest_attribute",
                    )
                    if conditions_raw.get("target_is_highest_attribute")
                    is not None
                    else None
                ),
                "target_troops_ratio_above": (
                    _require_number(
                        conditions_raw["target_troops_ratio_above"],
                        f"{cond_path}.target_troops_ratio_above",
                        minimum=0.0,
                        maximum=1.0,
                    )
                    if conditions_raw.get("target_troops_ratio_above")
                    is not None
                    else None
                ),
                "team_commander_names": tuple(
                    _require_str(
                        item,
                        f"{cond_path}.team_commander_names[{i}]",
                    )
                    for i, item in enumerate(
                        _require_list(
                            conditions_raw.get("team_commander_names") or [],
                            f"{cond_path}.team_commander_names",
                        )
                    )
                ),
                "enemy_state_holders_min_states": _holders_states,
                "enemy_state_holders_min_count": _holders_count,
                "team_factions_all_distinct": bool(
                    conditions_raw.get("team_factions_all_distinct")
                ),
                "owner_skills_have_commander_effect": bool(
                    conditions_raw.get("owner_skills_have_commander_effect")
                ),
                "has_debuff": bool(conditions_raw.get("has_debuff")),
                "min_round": (
                    _require_int(
                        conditions_raw["min_round"],
                        f"{cond_path}.min_round",
                        minimum=1,
                    )
                    if conditions_raw.get("min_round") is not None
                    else None
                ),
                "max_round": (
                    _require_int(
                        conditions_raw["max_round"],
                        f"{cond_path}.max_round",
                        minimum=1,
                    )
                    if conditions_raw.get("max_round") is not None
                    else None
                ),
                "cast_count_min": (
                    _require_int(
                        conditions_raw["cast_count_min"],
                        f"{cond_path}.cast_count_min",
                        minimum=1,
                    )
                    if conditions_raw.get("cast_count_min") is not None
                    else None
                ),
                "cast_count_max": (
                    _require_int(
                        conditions_raw["cast_count_max"],
                        f"{cond_path}.cast_count_max",
                        minimum=1,
                    )
                    if conditions_raw.get("cast_count_max") is not None
                    else None
                ),
            }
            for group_name in ("all", "any"):
                if conditions_raw.get(group_name) is None:
                    continue
                items_raw = _require_list(
                    conditions_raw[group_name], f"{cond_path}.{group_name}"
                )
                items: list[ConditionalBranchSpec] = []
                for item_index, item in enumerate(items_raw):
                    item_path = f"{cond_path}.{group_name}[{item_index}]"
                    item_map = _require_mapping(item, item_path)
                    unknown_item = [
                        key for key in item_map
                        if key not in _BRANCH_CONDITION_KEYS
                    ]
                    if unknown_item:
                        _fail(
                            item_path,
                            f"未知条件字段 {unknown_item}；"
                            f"条件组内不支持嵌套 all/any，"
                            f"可用：{sorted(_BRANCH_CONDITION_KEYS)}",
                        )
                    items.append(
                        ConditionalBranchSpec(
                            actions=(),
                            **_parse_condition_fields(item_map, item_path),
                        )
                    )
                fields[f"{group_name}_conditions"] = tuple(items)
            return fields

        if conditions_top_raw is not None:
            # 简单形式：{"type": "conditional", "conditions": {...}, "actions": [...]}
            # 遍历目标逐个判定条件（扁平 AND、all 组 AND、any 组 OR），
            # 匹配即执行顶层 actions（燕人咆哮"缴械或计穷"、十面埋伏）。
            if not template_actions:
                _fail(path, "conditions 简单形式需要顶层 actions")
            cond_map = _require_mapping(conditions_top_raw, f"{path}.conditions")
            unknown_top = [
                key
                for key in cond_map
                if key not in _BRANCH_CONDITION_KEYS
                and key not in _CONDITION_GROUP_KEYS
                and key != "iterate"
            ]
            if unknown_top:
                _fail(
                    f"{path}.conditions",
                    f"未知条件字段 {unknown_top}；"
                    f"可用：{sorted(_BRANCH_CONDITION_KEYS)} 或 all/any/iterate",
                )
            cond_iterate = cond_map.get("iterate")
            if cond_iterate is None:
                if mapping.get("iterate") is None:
                    _fail(
                        path,
                        "conditions 简单形式需要 iterate（顶层或 conditions 内）",
                    )
                iterate = _require_iterate_without_count(
                    _require_str(mapping.get("iterate"), f"{path}.iterate"),
                    path,
                )
            else:
                if mapping.get("iterate") is not None:
                    _fail(path, "iterate 不能同时写在顶层与 conditions 内")
                iterate = _require_iterate_without_count(
                    _require_str(
                        cond_iterate, f"{path}.conditions.iterate"
                    ),
                    path,
                )
            filter_fields = _parse_condition_fields(
                {k: v for k, v in cond_map.items() if k != "iterate"},
                f"{path}.conditions",
            )
            if filter_fields["has_stack_state"] is not None and (
                filter_fields["state_layers_min"] is None
            ):
                _fail(
                    f"{path}.conditions",
                    "has_stack_state 必须与 state_layers_min 同时提供",
                )
            return ConditionalActionSpec(
                iterate=iterate,
                branches=(),
                template_actions=template_actions,
                condition_filter=ConditionalBranchSpec(
                    actions=(), **filter_fields
                ),
                target_count_min=target_count_min,
                target_count_max=target_count_max,
            )

        iterate = _require_iterate_without_count(
            _require_str(mapping.get("iterate"), f"{path}.iterate"),
            path,
        )
        branches_raw = _require_list(branches_raw, f"{path}.branches")

        for index, branch_raw in enumerate(branches_raw):
            branch_path = f"{path}.branches[{index}]"
            branch = _require_mapping(branch_raw, branch_path)
            chance = _require_number(
                branch.get("chance", 1.0),
                f"{branch_path}.chance",
                minimum=0.0,
                maximum=1.0,
            )
            # 分支概率的 scaling / cap / floor（v4.61）。
            (
                chance_scaling,
                chance_cap,
                chance_floor,
            ) = _parse_chance_modifiers(branch, branch_path, "chance")
            flat_conditions = [
                key
                for key in branch
                if key in _BRANCH_CONDITION_KEYS
            ]
            if flat_conditions:
                _fail(
                    branch_path,
                    f"分支条件必须写在 conditions 对象内，"
                    f"发现扁平键 {flat_conditions}",
                )
            unknown_branch_keys = [
                key
                for key in branch
                if key not in ("conditions", "chance", "retarget",
                               "actions", "overrides",
                               "continue_after_chance_fail")
                and not str(key).startswith("chance_")
            ]
            if unknown_branch_keys:
                _fail(
                    branch_path,
                    f"未知分支字段 {unknown_branch_keys}；"
                    f"条件请写在 conditions 对象内",
                )
            conditions_raw = branch.get("conditions") or {}
            if not isinstance(conditions_raw, dict):
                _fail(f"{branch_path}.conditions", "应为对象")
            unknown_conditions = [
                key
                for key in conditions_raw
                if key not in _BRANCH_CONDITION_KEYS
                and key not in _CONDITION_GROUP_KEYS
            ]
            if unknown_conditions:
                _fail(
                    f"{branch_path}.conditions",
                    f"未知条件字段 {unknown_conditions}；"
                    f"可用：{sorted(_BRANCH_CONDITION_KEYS)} 或 all/any",
                )
            branch_fields = _parse_condition_fields(
                conditions_raw, f"{branch_path}.conditions"
            )
            if branch_fields["has_stack_state"] is not None and (
                branch_fields["state_layers_min"] is None
            ):
                _fail(
                    f"{path}.branches",
                    "has_stack_state 必须与 state_layers_min 同时提供",
                )
            branches.append(
                ConditionalBranchSpec(
                    actions=_parse_actions(
                        branch.get("actions"), f"{branch_path}.actions"
                    ),
                    **branch_fields,
                    chance=chance,
                    chance_scaling=chance_scaling,
                    chance_cap=chance_cap,
                    chance_floor=chance_floor,
                    retarget=_parse_branch_retarget(branch, branch_path),
                    continue_after_chance_fail=(
                        _parse_branch_continue_after_chance_fail(
                            branch, branch_path
                        )
                    ),
                    patched_actions=_parse_branch_overrides(
                        branch, branch_path
                    ),
                )
            )
        return ConditionalActionSpec(
            iterate=iterate,
            branches=tuple(branches),
            template_actions=template_actions,
            target_count_min=target_count_min,
            target_count_max=target_count_max,
        )
    if kind in ("dispel", "cleanse"):
        max_raw = mapping.get("max")
        max_count = None
        max_min = None
        max_max = None
        if isinstance(max_raw, list):
            # 区间写法 [最小, 最大]：执行时随机取数量（追亡夺气 2-4 个；
            # v4.81 修复区间分支恒回退 1 的解析错误，见 _parse_count_range）。
            max_min, max_max = _parse_count_range(
                {"max": max_raw}, f"{path}.max", default=1, key="max"
            )
        elif max_raw is not None:
            max_count = _require_int(max_raw, f"{path}.max", minimum=1)
        # v4.80：dispel / cleanse 支持 target（此前写了被静默丢弃、作用对象
        # 退化为执行者自己）；缺省 SELF，包在 group 里时由 group 的目标接管。
        target_mode, _ = _parse_target_fields(mapping, path)
        if target_mode is None:
            target_mode = "SELF"
        side_raw = mapping.get("side")
        if kind == "cleanse":
            if side_raw is not None:
                _fail(
                    f"{path}.side",
                    "净化只作用于减益，不需要 side；要驱散增益请用 type=dispel",
                )
            return CleanseActionSpec(max=max_count, max_min=max_min,
                                     max_max=max_max, target_mode=target_mode)
        if side_raw is None:
            return DispelActionSpec(max=max_count, max_min=max_min, max_max=max_max,
                                    target_mode=target_mode)
        side = _require_str(side_raw, f"{path}.side").lower()
        if side == "buff":
            return DispelActionSpec(max=max_count, max_min=max_min, max_max=max_max,
                                    target_mode=target_mode)
        if side == "debuff":
            # 旧写法兼容：dispel(side=debuff) 等价于 cleanse。
            return CleanseActionSpec(max=max_count, max_min=max_min,
                                     max_max=max_max, target_mode=target_mode)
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
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        return CopyStateActionSpec(
            target_mode=target_mode,
            target_count_min=low,
            target_count_max=high,
            duration_rounds=duration,
            chance=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
        )
    if kind == "heal_by_damage":
        ratio = _require_number(
            mapping.get("ratio"), f"{path}.ratio", minimum=0.0
        )
        target_mode = _optional_str(
            mapping.get("target"), f"{path}.target"
        )
        if target_mode is not None:
            target_mode = canonical_target_name(target_mode)
        target_count = None
        target_count_max = None
        if mapping.get("target_count") is not None:
            # v4.97：整数或 [最小, 最大] 区间（执行时随机取数），与
            # damage / group 动作同口径；此前调用不存在的解析函数崩溃。
            target_count, target_count_max = _parse_count_range(mapping, path)
        chance = _require_number(
            mapping.get("chance", 1.0), f"{path}.chance",
            minimum=0.0, maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        return HealByDamageActionSpec(
            ratio=ratio,
            target_mode=target_mode,
            target_count=target_count,
            target_count_max=target_count_max,
            ratio_scaling=parse_attribute_scaling(
                mapping.get("ratio_scaling"), f"{path}.ratio_scaling"
            ),
            chance=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
        )
    if kind == "settle_dot":
        state_id = _require_str(
            mapping.get("state_id"), f"{path}.state_id"
        ).lower()
        if state_id not in _DOT_STATE_IDS:
            raise ConfigError(
                f"{path}: settle_dot 的 state_id 必须是持续伤害状态"
                f"（{'/'.join(sorted(_DOT_STATE_IDS))}），得到 {state_id!r}"
            )
        target_mode = _optional_str(
            mapping.get("target"), f"{path}.target"
        )
        if target_mode is not None:
            target_mode = canonical_target_name(target_mode)
        target_count = None
        target_count_max = None
        if mapping.get("target_count") is not None:
            # v4.97：整数或 [最小, 最大] 区间（执行时随机取数），与
            # damage / group 动作同口径；此前调用不存在的解析函数崩溃。
            target_count, target_count_max = _parse_count_range(mapping, path)
        chance = _require_number(
            mapping.get("chance", 1.0), f"{path}.chance",
            minimum=0.0, maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        end_state = mapping.get("end_state", False)
        if not isinstance(end_state, bool):
            raise ConfigError(f"{path}: end_state 必须为布尔值")
        # v5.39（P2）：结算跳数按「目标到战斗结束还会行动的次数」封顶
        #（缺省 false = 旧口径，按实例剩余跳数全额结算）。
        cap_to_battle_end = mapping.get("cap_to_battle_end", False)
        if not isinstance(cap_to_battle_end, bool):
            raise ConfigError(f"{path}: cap_to_battle_end 必须为布尔值")
        return SettleDotActionSpec(
            state_id=state_id,
            target_mode=target_mode or "FIXED_ALL_ENEMIES",
            target_count=target_count,
            target_count_max=target_count_max,
            chance=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
            end_state=end_state,
            cap_to_battle_end=cap_to_battle_end,
        )
    if kind == "stack_layer_damage":
        state_id = _require_str(
            mapping.get("state_id"), f"{path}.state_id"
        ).lower()
        layers_min = _require_int(
            mapping.get("layers_min", 1), f"{path}.layers_min", minimum=1
        )
        target_mode = _optional_str(
            mapping.get("target"), f"{path}.target"
        )
        if target_mode is not None:
            target_mode = canonical_target_name(target_mode)
        damage_raw = mapping.get("damage") or {}
        damage_mapping = _require_mapping(damage_raw, f"{path}.damage")
        damage_type = _require_str(
            damage_mapping.get("type", "STRATEGY"), f"{path}.damage.type"
        ).upper()
        if damage_type not in DAMAGE_TYPE_NAMES:
            _fail(f"{path}.damage.type", f"必须是 {DAMAGE_TYPE_NAMES} 之一")
        coefficient = _require_number(
            damage_mapping.get("coefficient", 1.0),
            f"{path}.damage.coefficient", minimum=0.0,
        )
        chance = _require_number(
            mapping.get("chance", 1.0), f"{path}.chance",
            minimum=0.0, maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        return StackLayerDamageActionSpec(
            state_id=state_id,
            layers_min=layers_min,
            target_mode=target_mode or "FIXED_ALL_ENEMIES",
            coefficient=coefficient,
            damage_type=damage_type,
            chance=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
        )
    if kind == "remove_state":
        state_id = _require_str(
            mapping.get("state_id"), f"{path}.state_id"
        ).lower()
        target_mode = _optional_str(
            mapping.get("target"), f"{path}.target"
        )
        if target_mode is not None:
            target_mode = canonical_target_name(target_mode)
        count = mapping.get("count")
        if count is not None:
            count = _require_int(count, f"{path}.count", minimum=1)
        stack_group = _optional_str(
            mapping.get("stack_group"), f"{path}.stack_group"
        )
        return RemoveStateActionSpec(
            state_id=state_id,
            target_mode=target_mode or "TRIGGER_TARGET",
            count=count,
            stack_group=stack_group,
        )
    if kind == "distribute_state":
        state_id = _require_str(
            mapping.get("state_id"), f"{path}.state_id"
        ).lower()
        target_mode = _optional_str(
            mapping.get("target"), f"{path}.target"
        )
        if target_mode is not None:
            target_mode = canonical_target_name(target_mode)
        total = _require_int(
            mapping.get("total"), f"{path}.total", minimum=1
        )
        gap = _require_int(mapping.get("gap", 0), f"{path}.gap", minimum=0)
        removable = mapping.get("removable", False)
        if not isinstance(removable, bool):
            _fail(f"{path}.removable", "应为 true/false")
        return DistributeStateActionSpec(
            state_id=state_id,
            target_mode=target_mode or "FIXED_ALL_ENEMIES",
            total=total,
            gap=gap,
            removable=removable,
        )
    if kind == "redirect_normal_attack":
        target_mode = _require_str(
            mapping.get("target", "ENEMY_COMMANDER"), f"{path}.target"
        ).upper()
        # v5.35（槊血纵横）：除敌方主将外，也接受任意合法目标模式
        # （如 SINGLE_LOWEST_DEFENSE_ENEMY——「选择敌方统率最低武将」）。
        if (
            target_mode != "ENEMY_COMMANDER"
            and not is_known_arena_target_mode(target_mode)
        ):
            _fail(f"{path}.target", "必须是 ENEMY_COMMANDER 或合法目标名")
        return RedirectNormalAttackActionSpec(target_mode=target_mode)
    if kind == "redirect_skill_targets":
        # v5.08（天下无双）：主动战法敌方目标锁定敌方主将（ACTIVE_SKILL_BEFORE
        # 专用；敌单体→主将、敌群体→必含主将、友方/自身位点不动）。
        target_mode = _require_str(
            mapping.get("target", "ENEMY_COMMANDER"), f"{path}.target"
        ).upper()
        if target_mode != "ENEMY_COMMANDER":
            _fail(f"{path}.target", "必须是 ENEMY_COMMANDER")
        return RedirectSkillTargetsActionSpec(target_mode=target_mode)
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
        # attacker：攻击者覆盖（垂心万物“令武力最高武将尝试普攻”）。
        attacker = _optional_str(mapping.get("attacker"), f"{path}.attacker")
        if attacker is not None:
            attacker = canonical_target_name(attacker)
            if (
                attacker not in LEGACY_TARGET_MODE_NAMES
                and not is_known_arena_target_mode(attacker)
            ):
                _fail(f"{path}.attacker", "普通攻击攻击者模式非法")
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        return NormalAttackActionSpec(
            target_mode=target_mode,
            attacker=attacker,
            chance=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
        )
    if kind == "duel":
        # v4.96（天下无双）：决斗——双方轮流对对方单发普攻（发起方先手），
        # 绕过震慑/缴械、目标强制互指；每方交锋次数 exchanges。
        target_mode = _optional_str(
            mapping.get("target"), f"{path}.target"
        )
        if target_mode is not None:
            target_mode = canonical_target_name(target_mode)
            if (
                target_mode not in LEGACY_TARGET_MODE_NAMES
                and not is_known_arena_target_mode(target_mode)
            ):
                _fail(f"{path}.target", "决斗目标模式非法")
        exchanges = _require_int(
            mapping.get("exchanges", 3), f"{path}.exchanges", minimum=1
        )
        return DuelActionSpec(
            target_mode=target_mode or "SINGLE_RANDOM_ENEMY",
            exchanges=exchanges,
        )
    if kind in ("cancel_active_skill", "interrupt_active_skill"):
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        return CancelActiveSkillActionSpec(
            chance=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
        )
    if kind == "force_cast":
        # v4.73（胜勇逐寇）：立刻发动一个主动 / 突击战法，不进准备 / 冷却。
        unknown = sorted(
            str(key) for key in mapping
            if str(key) not in ("type", "target", "target_count", "skill_types")
        )
        if unknown:
            _fail(path, f"未知键：{', '.join(unknown)}（force_cast 支持 target / target_count / skill_types）")
        if "target" not in mapping:
            # 缺省：我军随机单体（含自己）——只用来定"哪支队伍"，抽取在全队进行。
            mapping = dict(mapping)
            mapping["target"] = "CHOOSE_N_RANDOM_TEAM"
            mapping["target_count"] = 1
        target_mode, _target_count = _parse_target_fields(mapping, path)
        raw_types = mapping.get("skill_types", ["ACTIVE", "ASSAULT"])
        if isinstance(raw_types, str):
            raw_types = [raw_types]
        if not isinstance(raw_types, list) or not raw_types:
            _fail(f"{path}.skill_types", "必须是非空的 ACTIVE / ASSAULT 数组")
        skill_types = []
        for index, item in enumerate(raw_types):
            name = _require_str(item, f"{path}.skill_types[{index}]").upper()
            if name not in ("ACTIVE", "ASSAULT"):
                _fail(
                    f"{path}.skill_types[{index}]",
                    "只能是 ACTIVE 或 ASSAULT（指挥 / 被动等类型没有\"发动\"语义）",
                )
            if name not in skill_types:
                skill_types.append(name)
        return ForceCastActionSpec(
            skill_types=tuple(skill_types), target_mode=target_mode,
        )
    if kind == "echo_skill_damage":
        # v5.34（天公）：引用原战法的 damage 段再结算一次（数值解析期从
        # 本场战法库取，不抄一份；目标按本动作的 target 重新选取）。
        unknown = sorted(
            str(key) for key in mapping
            if str(key) not in ("type", "skill_id", "damage_index", "target")
        )
        if unknown:
            _fail(
                path,
                f"未知键：{', '.join(unknown)}"
                "（echo_skill_damage 支持 skill_id / damage_index / target）",
            )
        skill_id = _require_str(mapping.get("skill_id"), f"{path}.skill_id")
        damage_index = _require_int(
            mapping.get("damage_index", 0),
            f"{path}.damage_index",
            minimum=0,
        )
        target_mode, _target_count = _parse_target_fields(mapping, path)
        if target_mode is None:
            _fail(
                f"{path}.target",
                "echo_skill_damage 必须提供 target（额外一击重新选取的目标模式）",
            )
        resolved = _resolve_echo_damage(
            _SKILL_LIBRARY_FOR_ACTIONS.get(),
            skill_id,
            damage_index,
            path,
            target_mode,
        )
        return EchoSkillDamageActionSpec(
            skill_id=skill_id,
            damage_index=damage_index,
            target_mode=target_mode,
            resolved_damage=resolved,
        )
    if kind == "echo_skill_action":
        # v5.34（连营）：按路径引用原战法已解析的子动作，执行期以原战法
        # id / 槽位为来源、对触发器拥有者原样执行（子动作自带的目标 /
        # 分支 / overrides 原样生效）。
        unknown = sorted(
            str(key) for key in mapping
            if str(key)
            not in ("type", "skill_id", "path", "expect_state_id")
        )
        if unknown:
            _fail(
                path,
                f"未知键：{', '.join(unknown)}"
                "（echo_skill_action 支持 skill_id / path / expect_state_id）",
            )
        skill_id = _require_str(mapping.get("skill_id"), f"{path}.skill_id")
        raw_path = mapping.get("path")
        if not isinstance(raw_path, list) or not raw_path:
            _fail(
                f"{path}.path",
                "必须是非空整数数组（逐层索引 actions 树，如 [0, 0]）",
            )
        action_path = tuple(
            _require_int(item, f"{path}.path[{index}]", minimum=0)
            for index, item in enumerate(raw_path)
        )
        expect_state_id = _optional_str(
            mapping.get("expect_state_id"), f"{path}.expect_state_id"
        )
        if expect_state_id is not None:
            expect_state_id = expect_state_id.lower()
        resolved = _resolve_echo_action(
            _SKILL_LIBRARY_FOR_ACTIONS.get(),
            skill_id,
            action_path,
            expect_state_id,
            path,
        )
        return EchoSkillActionActionSpec(
            skill_id=skill_id,
            path=action_path,
            expect_state_id=expect_state_id,
            resolved_action=resolved,
        )
    if kind == "lose_troops":
        # v5.35（冲阵 / 踩踏）：非伤害直接扣兵。
        unknown = sorted(
            str(key) for key in mapping
            if str(key) not in (
                "type", "target", "coefficient", "attribute",
                "chance", "chance_scaling", "chance_cap", "chance_floor",
            )
        )
        if unknown:
            _fail(
                path,
                f"未知键：{', '.join(unknown)}"
                "（lose_troops 支持 target / coefficient / attribute / chance"
                " / chance_scaling / chance_cap / chance_floor）",
            )
        target_mode = _optional_str(mapping.get("target"), f"{path}.target")
        if target_mode is None:
            target_mode = "TRIGGER_TARGET"
        target_mode = canonical_target_name(target_mode)
        coefficient = _require_number(
            mapping.get("coefficient"), f"{path}.coefficient", minimum=0.0
        )
        attribute = _optional_str(
            mapping.get("attribute"), f"{path}.attribute"
        )
        if attribute is None:
            attribute = "SPEED"
        attribute = attribute.strip().upper()
        if attribute not in (
            "ATTACK", "DEFENSE", "SPEED", "INTELLIGENCE", "CHARISMA", "POLITICS",
        ):
            _fail(f"{path}.attribute", "必须是武力 / 统率 / 速度 / 智力 / 政治 / 魅力之一")
        chance = _require_number(
            mapping.get("chance", 1.0), f"{path}.chance",
            minimum=0.0, maximum=1.0,
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, path, "chance"
        )
        return LoseTroopsActionSpec(
            target_mode=target_mode,
            coefficient=coefficient,
            attribute=attribute,
            chance=chance,
            chance_scaling=chance_scaling,
            chance_cap=chance_cap,
            chance_floor=chance_floor,
        )
    if kind == "register_state_modifier":
        # v5.35（行雨 / 济世 / 机巧 / 奇算 / 乔装 / 奇门 / 长虑）：
        # 登记状态施加修饰器（整场有效，施加点读取）。
        filter_keys = {"state_ids", "source_skill_ids", "skill_slot", "target_label"}
        operation_keys = {
            "duration_add",
            "target_all_team",
            "target_random_team",
            "effect_chance_add",
            "apply_chance_add",
            "rate_multiply",
        }
        unknown = sorted(
            str(key) for key in mapping
            if str(key) not in {"type", "note", *filter_keys, *operation_keys}
        )
        if unknown:
            _fail(
                path,
                f"未知键：{', '.join(unknown)}"
                "（register_state_modifier 支持过滤键 state_ids / "
                "source_skill_ids / skill_slot / target_label 与操作键 "
                + " / ".join(sorted(operation_keys)) + "）",
            )
        declared = [key for key in operation_keys if key in mapping]
        note = _optional_str(mapping.get("note"), f"{path}.note")
        if len(declared) != 1 and not (len(declared) == 0 and note):
            # 操作键必须恰好一个；例外：只写 note（v5.35 望族口径——效果走
            # 顶层 trigger_chance_overrides，动作只为发动行效果子句存在）。
            _fail(
                f"{path}.type",
                "register_state_modifier 必须且只能声明一个操作键："
                + " / ".join(sorted(operation_keys))
                + "（也可只写 note）",
            )
        raw_state_ids = mapping.get("state_ids")
        state_ids = None
        if raw_state_ids is not None:
            state_ids = tuple(
                _require_str(item, f"{path}.state_ids[{i}]").lower()
                for i, item in enumerate(_require_list(raw_state_ids, f"{path}.state_ids"))
            )
        raw_skill_ids = mapping.get("source_skill_ids")
        source_skill_ids = None
        if raw_skill_ids is not None:
            source_skill_ids = tuple(
                _require_str(item, f"{path}.source_skill_ids[{i}]")
                for i, item in enumerate(_require_list(raw_skill_ids, f"{path}.source_skill_ids"))
            )
        raw_slot = mapping.get("skill_slot")
        skill_slot = None
        if raw_slot is not None:
            skill_slot = _require_str(raw_slot, f"{path}.skill_slot").strip().upper()
            if skill_slot not in _SKILL_SLOT_NAMES:
                _fail(
                    f"{path}.skill_slot",
                    "必须是 INHERENT / LEARNED_1 / LEARNED_2",
                )
        target_label = _optional_str(
            mapping.get("target_label"), f"{path}.target_label"
        )
        if target_label is not None:
            target_label = target_label.strip().lower()
        duration_min = None
        duration_max = None
        if "duration_add" in mapping:
            raw_add = mapping.get("duration_add")
            if not isinstance(raw_add, dict):
                _fail(f"{path}.duration_add", "必须是对象 {\"min\", \"max\"}")
            duration_min = _require_int(
                raw_add.get("min"), f"{path}.duration_add.min", minimum=0
            )
            duration_max = _require_int(
                raw_add.get("max"), f"{path}.duration_add.max", minimum=duration_min
            )
        target_all_team = False
        if "target_all_team" in mapping:
            target_all_team = mapping.get("target_all_team")
            if not isinstance(target_all_team, bool):
                _fail(f"{path}.target_all_team", "应为 true/false")
        target_random_team_count = None
        if "target_random_team" in mapping:
            target_random_team_count = _require_int(
                mapping.get("target_random_team"),
                f"{path}.target_random_team", minimum=1,
            )
        effect_chance_add = None
        if "effect_chance_add" in mapping:
            effect_chance_add = _require_number(
                mapping.get("effect_chance_add"), f"{path}.effect_chance_add",
                minimum=-1.0, maximum=1.0,
            )
        apply_chance_add = None
        if "apply_chance_add" in mapping:
            apply_chance_add = _require_number(
                mapping.get("apply_chance_add"), f"{path}.apply_chance_add",
                minimum=-1.0, maximum=1.0,
            )
        rate_multiplier = None
        if "rate_multiply" in mapping:
            rate_multiplier = _require_number(
                mapping.get("rate_multiply"), f"{path}.rate_multiply", minimum=0.0
            )
        return RegisterStateModifierActionSpec(
            state_ids=state_ids,
            source_skill_ids=source_skill_ids,
            skill_slot=skill_slot,
            target_label=target_label,
            duration_min=duration_min,
            duration_max=duration_max,
            target_all_team=target_all_team,
            target_random_team_count=target_random_team_count,
            effect_chance_add=effect_chance_add,
            apply_chance_add=apply_chance_add,
            rate_multiplier=rate_multiplier,
            note=note,
        )
    _fail(
        f"{path}.type",
        "必须是 damage / state / recovery / attribute / steal / group / "
        "repeat / conditional / advantage_state / dispel / copy_state / "
        "normal_attack / cancel_active_skill / force_cast / distribute_state / "
        "echo_skill_damage / echo_skill_action / lose_troops / "
        "register_state_modifier 之一",
    )
    raise AssertionError("unreachable")


# 分支 overrides 的键（v5.16）：以动作序号开头，可以带路径——"1" 指向模板动作 1，
# "1.rate_scaling" 指向它的 rate_scaling 对象，"1.follow_up[1]" 指向它的
# follow_up 列表第 1 个元素（序号一律 1 起）。
_OVERRIDE_KEY_RE = re.compile(
    r"^(\d+)((?:\.[A-Za-z_][A-Za-z0-9_]*(?:\[\d+\])?)*)$"
)
_OVERRIDE_SEGMENT_RE = re.compile(r"\.([A-Za-z_][A-Za-z0-9_]*)(?:\[(\d+)\])?")


def _split_override_key(key: Any) -> tuple[int, list[tuple[str, int | None]]] | None:
    """把 overrides 的键拆成 (动作序号, 路径段列表)；格式不对返回 None。

    路径段是 (字段名, 列表下标或 None)：".rate_scaling" → ("rate_scaling",
    None)，".follow_up[1]" → ("follow_up", 1)。
    """
    if not isinstance(key, str):
        return None
    matched = _OVERRIDE_KEY_RE.match(key)
    if matched is None:
        return None
    # findall 对未参与匹配的组给空串而不是 None，所以按真值判断。
    trail = [
        (name, int(index) if index else None)
        for name, index in _OVERRIDE_SEGMENT_RE.findall(matched.group(2))
    ]
    return int(matched.group(1)), trail


def _parse_actions(raw: Any, path: str) -> tuple[object, ...]:
    if raw is None:
        return ()
    entries = _require_list(raw, path)
    parsed: list[object] = []
    for index, entry in enumerate(entries):
        result = _parse_action(entry, f"{path}[{index}]")
        # attribute/attributes 的数组与保留字在解析期展开为多条动作
        if isinstance(result, tuple):
            parsed.extend(result)
        else:
            parsed.append(result)
    return tuple(parsed)


_CONDITION_KEYS = frozenset({
    "skill_types",
    "source_slots",
    "control_states",
    "min_round",
    "max_round",
    "round_step",
    "owner_position",
    "source_carried_only",
    "source_is_fastest_ally",
    "source_is_highest_attribute",
    "target_side",
    "source_has_state",
    "source_not_has_state",
    "source_has_control_state",
    "source_not_has_control_state",
    "subject_side",
    "subject_scope",
    "subject_position",
    "counterpart_side",
    "actor_side",
    "skill_slot",
    "damage_source_types",
    "damage_types",
    "damage_threshold",
    "damage_max_troops_ratio_above",
    "stack_state_id",
    "stack_threshold",
    "stack_group",
    "stack_holder",
    "commander_aptitude",
    "source_skill_self",
    "source_skill_ids",
    "actor_troops_ratio_below",
    "counterpart_has_state",
    "active_casts_this_round_max",
})
# 阵营类条件（subject_side / counterpart_side）取值；MY_TEAM / OUR_TEAM /
# FRIENDLY 为旧式别名，解析时归一为 TEAM / ALLY。
_CONDITION_SIDE_VALUES = (
    "SELF",
    "ALLY",
    "TEAM",
    "ENEMY",
    "ANY",
    "MY_TEAM",
    "OUR_TEAM",
    "FRIENDLY",
)


# 已退役的触发条件字段（2026-11-23）：配置报错并提示替代写法。
_RETIRED_CONDITION_KEYS = {
    "subject_scope": (
        "事件本就按单位逐个派发，该字段没有筛选作用，直接删除即可；"
        "subject_position 现在无需它即可生效"
    ),
    "source_owner": (
        "请改用 subject_side（战法发动 / 普攻事件缺省 SELF；观察友军 / "
        "我军 / 敌军写 ALLY / TEAM / ENEMY）"
    ),
    "normal_attack_roles": (
        "请改用 subject_side（谁在普攻）与 target_side（被打的是谁）"
    ),
}


def _parse_trigger_conditions(
    conditions_mapping: dict[str, Any], base: str
) -> TriggerConditionsSpec:
    """解析触发条件：扁平字段为 AND，``all`` 组内 AND、``any`` 组内 OR；
    扁平字段与两组之间仍是 AND。组内只允许扁平条件（深度限 1）。
    """

    all_groups: list[TriggerConditionsSpec] = []
    any_groups: list[TriggerConditionsSpec] = []
    retired_keys = [
        key for key in conditions_mapping if key in _RETIRED_CONDITION_KEYS
    ]
    if retired_keys:
        _fail(
            base,
            "；".join(
                f"条件字段 {key} 已退役：{_RETIRED_CONDITION_KEYS[key]}"
                for key in retired_keys
            ),
        )
    unknown_keys = [
        key
        for key in conditions_mapping
        if key not in _CONDITION_KEYS and key not in ("all", "any")
    ]
    if unknown_keys:
        _fail(
            base,
            f"未知条件字段 {unknown_keys}；可用：{sorted(_CONDITION_KEYS)}",
        )
    for group_key, group_target in (
        ("all", all_groups),
        ("any", any_groups),
    ):
        group_raw = conditions_mapping.get(group_key)
        if group_raw is None:
            continue
        for index, item in enumerate(
            _require_list(group_raw, f"{base}.{group_key}")
        ):
            item_path = f"{base}.{group_key}[{index}]"
            item_mapping = _require_mapping(item, item_path)
            if not item_mapping:
                _fail(item_path, "条件组项不能为空")
            if "all" in item_mapping or "any" in item_mapping:
                _fail(item_path, "条件组暂不支持嵌套（深度限 1）")
            if not _CONDITION_KEYS & item_mapping.keys():
                _fail(item_path, "至少要包含一个条件字段")
            group_target.append(
                _parse_trigger_conditions(item_mapping, item_path)
            )

    skill_types = tuple(
        _require_str(
            item, f"{base}.skill_types[{i}]"
        ).upper()
        for i, item in enumerate(
            _require_list(
                conditions_mapping.get("skill_types") or [],
                f"{base}.skill_types",
            )
        )
    )
    source_slots = tuple(
        _require_str(
            item, f"{base}.source_slots[{i}]"
        ).upper()
        for i, item in enumerate(
            _require_list(
                conditions_mapping.get("source_slots") or [],
                f"{base}.source_slots",
            )
        )
    )
    control_states = tuple(
        _require_str(
            item, f"{base}.control_states[{i}]"
        ).lower()
        for i, item in enumerate(
            _require_list(
                conditions_mapping.get("control_states") or [],
                f"{base}.control_states",
            )
        )
    )
    min_round = conditions_mapping.get("min_round")
    if min_round is not None:
        min_round = _require_int(
            min_round, f"{base}.min_round", minimum=1
        )
    max_round = conditions_mapping.get("max_round")
    if max_round is not None:
        max_round = _require_int(
            max_round, f"{base}.max_round", minimum=1
        )
    round_step = conditions_mapping.get("round_step")
    if round_step is not None:
        # 周期触发：从 min_round 起每 round_step 回合一次（第 2/4/6 回合 =
        # min_round 2 + round_step 2）。
        round_step = _require_int(
            round_step, f"{base}.round_step", minimum=1
        )
        if min_round is None:
            _fail(
                f"{base}.round_step",
                "必须与 min_round 搭配使用（从 min_round 起每 round_step 回合触发一次）",
            )
    source_carried_only = conditions_mapping.get(
        "source_carried_only", False
    )
    if not isinstance(source_carried_only, bool):
        _fail(
            f"{base}.source_carried_only",
            "应为 true/false",
        )
    source_is_fastest_ally = conditions_mapping.get(
        "source_is_fastest_ally", False
    )
    if not isinstance(source_is_fastest_ally, bool):
        _fail(
            f"{base}.source_is_fastest_ally",
            "应为 true/false",
        )
    source_is_highest_attribute = _optional_str(
        conditions_mapping.get("source_is_highest_attribute"),
        f"{base}.source_is_highest_attribute",
    )
    if source_is_highest_attribute is not None:
        source_is_highest_attribute = (
            source_is_highest_attribute.upper()
        )
        if source_is_highest_attribute not in (
            "ATTACK",
            "DEFENSE",
            "SPEED",
            "INTELLIGENCE",
            "CHARISMA",
            "POLITICS",
        ):
            _fail(
                f"{base}.source_is_highest_attribute",
                "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE / "
                "CHARISMA / POLITICS 之一",
            )
    target_side = _optional_str(
        conditions_mapping.get("target_side"),
        f"{base}.target_side",
    )
    if target_side is not None:
        target_side = target_side.upper()
        if target_side not in ("SELF", "ALLY", "TEAM", "ENEMY", "ANY"):
            _fail(
                f"{base}.target_side",
                "必须是 SELF / ALLY / TEAM / ENEMY / ANY",
            )
    source_has_state = _optional_str(
        conditions_mapping.get("source_has_state"),
        f"{base}.source_has_state",
    )
    source_not_has_state = _optional_str(
        conditions_mapping.get("source_not_has_state"),
        f"{base}.source_not_has_state",
    )
    if source_has_state is not None:
        source_has_state = source_has_state.lower()
    if source_not_has_state is not None:
        source_not_has_state = source_not_has_state.lower()
    source_has_control_state = conditions_mapping.get(
        "source_has_control_state", False
    )
    if not isinstance(source_has_control_state, bool):
        _fail(
            f"{base}.source_has_control_state",
            "应为 true/false",
        )
    source_not_has_control_state = conditions_mapping.get(
        "source_not_has_control_state", False
    )
    if not isinstance(source_not_has_control_state, bool):
        _fail(
            f"{base}.source_not_has_control_state",
            "应为 true/false",
        )
    if source_has_control_state and source_not_has_control_state:
        _fail(
            base,
            "source_has_control_state 与 source_not_has_control_state 互斥",
        )

    def _condition_enum(name: str, allowed: tuple[str, ...]) -> str | None:
        value = _optional_str(
            conditions_mapping.get(name),
            f"{base}.{name}",
        )
        if value is None:
            return None
        value = value.upper()
        if value not in allowed:
            _fail(
                f"{base}.{name}",
                f"必须是 {' / '.join(allowed)} 之一",
            )
        return value

    subject_side = _condition_enum("subject_side", _CONDITION_SIDE_VALUES)
    subject_position = _condition_enum(
        "subject_position",
        ("COMMANDER", "NOT_COMMANDER", "DEPUTY_1", "DEPUTY_2"),
    )
    counterpart_side = _condition_enum("counterpart_side", _CONDITION_SIDE_VALUES)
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
    # v4.74：事件"执行者"阵营过滤（event_actor）。绝大多数事件的执行者就是
    # 拥有者（此时 SELF 恒真）；对治疗类事件（UNIT_HEALED：event_actor=治疗者）
    # 它表达"自身每次造成治疗时"这类口径。
    actor_side = _condition_enum("actor_side", _CONDITION_SIDE_VALUES)
    actor_side = {
        "MY_TEAM": "TEAM",
        "OUR_TEAM": "TEAM",
        "FRIENDLY": "ALLY",
    }.get(actor_side, actor_side)
    skill_slot = _condition_enum(
        "skill_slot", ("INHERENT", "CARRIED")
    )
    damage_source_types = tuple(
        _require_str(
            item,
            f"{base}.damage_source_types[{i}]",
        ).upper()
        for i, item in enumerate(
            _require_list(
                conditions_mapping.get("damage_source_types") or [],
                f"{base}.damage_source_types",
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
                f"{base}.damage_source_types",
                "必须是 NORMAL_ATTACK / SKILL / CONTINUOUS / COUNTER",
            )
    damage_types = tuple(
        _require_str(
            item, f"{base}.damage_types[{i}]"
        ).upper()
        for i, item in enumerate(
            _require_list(
                conditions_mapping.get("damage_types") or [],
                f"{base}.damage_types",
            )
        )
    )
    for damage_type in damage_types:
        if damage_type not in ("WEAPON", "STRATEGY", "ATTRIBUTELESS"):
            _fail(
                f"{base}.damage_types",
                "必须是 WEAPON / STRATEGY / ATTRIBUTELESS",
            )
    damage_threshold = conditions_mapping.get("damage_threshold")
    if damage_threshold is not None:
        damage_threshold = _require_int(
            damage_threshold,
            f"{base}.damage_threshold", minimum=1,
        )
    damage_max_troops_ratio_above = conditions_mapping.get(
        "damage_max_troops_ratio_above"
    )
    if damage_max_troops_ratio_above is not None:
        damage_max_troops_ratio_above = _require_number(
            damage_max_troops_ratio_above,
            f"{base}.damage_max_troops_ratio_above",
            minimum=0.0, maximum=1.0,
        )
    stack_state_id = _optional_str(
        conditions_mapping.get("stack_state_id"),
        f"{base}.stack_state_id",
    )
    if stack_state_id is not None:
        stack_state_id = stack_state_id.lower()
    stack_threshold = conditions_mapping.get("stack_threshold")
    if stack_threshold is not None:
        stack_threshold = _require_int(
            stack_threshold,
            f"{base}.stack_threshold", minimum=1,
        )
    if (stack_state_id is None) != (stack_threshold is None):
        _fail(
            f"{base}.stack_threshold",
            "stack_state_id 与 stack_threshold 必须同时提供",
        )
    stack_holder = _optional_str(
        conditions_mapping.get("stack_holder"),
        f"{base}.stack_holder",
    )
    if stack_holder is not None:
        stack_holder = stack_holder.upper()
        if stack_holder not in ("SUBJECT", "TRIGGER_TARGET"):
            _fail(
                f"{base}.stack_holder",
                "必须是 SUBJECT / TRIGGER_TARGET 之一",
            )
        if stack_state_id is None:
            _fail(
                f"{base}.stack_holder",
                "stack_holder 必须与组内 stack_state_id 同时提供",
            )
    stack_group = _optional_str(
        conditions_mapping.get("stack_group"),
        f"{base}.stack_group",
    )
    if stack_group is not None and stack_state_id is None:
        _fail(
            f"{base}.stack_group",
            "stack_group 必须与 stack_state_id 同时提供",
        )
    commander_aptitude = _optional_str(
        conditions_mapping.get("commander_aptitude"),
        f"{base}.commander_aptitude",
    )
    if commander_aptitude is not None:
        commander_aptitude = commander_aptitude.upper()
        if commander_aptitude not in TROOP_APTITUDE_NAMES:
            _fail(
                f"{base}.commander_aptitude",
                f"适性必须是 {TROOP_APTITUDE_NAMES} 之一",
            )
    source_skill_self = conditions_mapping.get("source_skill_self", False)
    if not isinstance(source_skill_self, bool):
        _fail(
            f"{base}.source_skill_self",
            "应为 true/false",
        )
    # v5.34（天公/连营）：事件主体本次发动/开始准备的战法 id 列表；
    # 必须是非空字符串数组（元素经 _require_str 校验非空），列表为空
    # （或缺省）时不判定。
    source_skill_ids = tuple(
        _require_str(
            item, f"{base}.source_skill_ids[{index}]"
        )
        for index, item in enumerate(
            _require_list(
                conditions_mapping.get("source_skill_ids") or [],
                f"{base}.source_skill_ids",
            )
        )
    )
    # v5.34（C3 周旋）：事件主体兵力比例阈值——0 < x ≤ 1（下限开区间，
    # 0 无意义）；与 conditional 分支条件 actor_troops_ratio_below 同名
    # 同口径（分支版解析允许 0，见 _parse_conditional_conditions）。
    actor_troops_ratio_below = conditions_mapping.get(
        "actor_troops_ratio_below"
    )
    if actor_troops_ratio_below is not None:
        actor_troops_ratio_below = _require_number(
            actor_troops_ratio_below,
            f"{base}.actor_troops_ratio_below",
        )
        if not (0 < actor_troops_ratio_below <= 1):
            _fail(
                f"{base}.actor_troops_ratio_below",
                "必须是大于 0 且不超过 1 的数值（当前兵力 ÷ 最大兵力 的阈值）",
            )
    # v5.35（龙骧）：事件另一方（伤害事件的对侧单位：BEFORE_DAMAGE_DEALT
    # 的受击者 / DAMAGE_RECEIVED 的攻击者）持有指定状态才判定。带 counterpart
    # 的伤害 / 行动类事件可用；无 counterpart 的事件不成立。
    counterpart_has_state = _optional_str(
        conditions_mapping.get("counterpart_has_state"),
        f"{base}.counterpart_has_state",
    )
    if counterpart_has_state is not None:
        counterpart_has_state = counterpart_has_state.lower()
    # v5.35（修身）：事件主体（缺省 = 触发器拥有者）本回合发动主动战法的
    # 次数上限（读 active_skills 的 arena_round_active_casts 账本；修身
    # 「本回合未发动过主动战法」写 0）。只计主动（ACTIVE）战法。
    active_casts_this_round_max = conditions_mapping.get(
        "active_casts_this_round_max"
    )
    if active_casts_this_round_max is not None:
        active_casts_this_round_max = _require_int(
            active_casts_this_round_max,
            f"{base}.active_casts_this_round_max", minimum=0,
        )

    return TriggerConditionsSpec(
        skill_types=skill_types,
        source_slots=source_slots,
        control_states=control_states,
        min_round=min_round,
        max_round=max_round,
        owner_position=(
            _optional_str(
                conditions_mapping.get("owner_position"),
                f"{base}.owner_position",
            )
            or None
        ),
        source_carried_only=source_carried_only,
        source_is_fastest_ally=source_is_fastest_ally,
        source_is_highest_attribute=source_is_highest_attribute,
        round_step=round_step,
        target_side=target_side,
        source_has_state=source_has_state,
        source_not_has_state=source_not_has_state,
        source_has_control_state=source_has_control_state,
        source_not_has_control_state=source_not_has_control_state,
        subject_side=subject_side,
        subject_position=subject_position,
        counterpart_side=counterpart_side,
        actor_side=actor_side,
        skill_slot=skill_slot,
        damage_source_types=damage_source_types,
        damage_types=damage_types,
        damage_threshold=damage_threshold,
        damage_max_troops_ratio_above=damage_max_troops_ratio_above,
        stack_state_id=stack_state_id,
        stack_threshold=stack_threshold,
        stack_group=stack_group,
        stack_holder=stack_holder,
        commander_aptitude=commander_aptitude,
        source_skill_self=source_skill_self,
        source_skill_ids=source_skill_ids,
        actor_troops_ratio_below=actor_troops_ratio_below,
        counterpart_has_state=counterpart_has_state,
        active_casts_this_round_max=active_casts_this_round_max,
        all_groups=tuple(all_groups),
        any_groups=tuple(any_groups),
    )


def _conditions_use_skill_types(conditions: TriggerConditionsSpec) -> bool:
    """顶层或任一条件组（all / any）里是否写了 skill_types。"""

    if conditions.skill_types:
        return True
    return any(
        _conditions_use_skill_types(group)
        for groups in (conditions.all_groups, conditions.any_groups)
        for group in groups
    )


# 触发器层级允许的字段；回合范围（min_round / max_round / round_step）属于
# 条件，必须写在 conditions 里（历史上写在触发器顶层会被静默忽略——将门虎女 /
# 以寡敌众 / 鱼鳞阵 / 非攻制胜曾因此回合限制全部失效）。
_TRIGGER_LEVEL_KEYS = frozenset({
    "event",
    "chance",
    "chance_scaling",
    "chance_cap",
    "chance_floor",
    "trigger_chance_bonus",
    "conditions",
    "actions",
    "failure_actions",
    "on_max_fires_actions",
    "cast_count_min",
    "cast_count_max",
    "trigger_round",
    "max_fires",
    "max_judgements",
    "max_fires_per_round",
    "interval",
    "per_target_max_fires",
    "once_per_round",
    "use_source_as_actor",
    "actor_override",
})


def _parse_triggers(raw: Any, path: str) -> tuple[TriggerSpec, ...]:
    if raw is None:
        return ()
    entries = _require_list(raw, path)
    triggers: list[TriggerSpec] = []
    for index, entry in enumerate(entries):
        trigger_path = f"{path}[{index}]"
        mapping = _require_mapping(entry, trigger_path)
        unknown_keys = [key for key in mapping if key not in _TRIGGER_LEVEL_KEYS]
        if unknown_keys:
            _fail(
                trigger_path,
                f"未知触发器字段 {sorted(unknown_keys)}；"
                "回合范围是条件，min_round / max_round / round_step 请写在 conditions 里",
            )
        raw_event = mapping.get("event")
        if isinstance(raw_event, list):
            # event 数组：同一组动作 / 条件 / 次数上限挂多个时机。v4.76 起
            # 数组可混装任意触发时机（此前仅限战法发动类），每个时机按各自
            # 规则解释（见 _SKILL_CAST_EVENTS 上方说明）。
            events = tuple(
                _require_str(item, f"{trigger_path}.event[{i}]").upper()
                for i, item in enumerate(raw_event)
            )
            if not events:
                _fail(f"{trigger_path}.event", "事件数组不能为空")
            if len(set(events)) != len(events):
                _fail(f"{trigger_path}.event", "事件数组不能重复")
        else:
            events = (
                _require_str(raw_event, f"{trigger_path}.event").upper(),
            )
        for name in events:
            if name in _RETIRED_TRIGGER_EVENTS:
                _fail(f"{trigger_path}.event", _RETIRED_TRIGGER_EVENTS[name])
            if name not in _TRIGGER_EVENTS:
                _fail(
                    f"{trigger_path}.event", f"必须是 {_TRIGGER_EVENTS} 之一"
                )
        event = events[0]
        conditions = _parse_trigger_conditions(
            _require_mapping(
                mapping.get("conditions") or {}, f"{trigger_path}.conditions"
            ),
            f"{trigger_path}.conditions",
        )
        if set(events) & _SKILL_CAST_EVENTS and _conditions_use_skill_types(
            conditions
        ):
            _fail(
                f"{trigger_path}.conditions.skill_types",
                "战法发动类事件的类型已由事件名决定，不要再写 skill_types；"
                "主动与突击都要观察时把 event 写成数组",
            )
        chance = _require_number(
            mapping.get("chance", 1.0),
            f"{trigger_path}.chance",
            minimum=0.0,
            maximum=1.0,
        )
        cast_count_min = mapping.get("cast_count_min")
        if cast_count_min is not None:
            cast_count_min = _require_int(
                cast_count_min,
                f"{trigger_path}.cast_count_min", minimum=1,
            )
        cast_count_max = mapping.get("cast_count_max")
        if cast_count_max is not None:
            cast_count_max = _require_int(
                cast_count_max,
                f"{trigger_path}.cast_count_max", minimum=1,
            )
        trigger_chance_bonus = _parse_rate_bonus(
            mapping.get("trigger_chance_bonus"),
            trigger_path,
            "trigger_chance_bonus",
        )
        chance_scaling, chance_cap, chance_floor = _parse_chance_modifiers(
            mapping, trigger_path, "chance"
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
        # v5.34（连营）：判定次数上限——条件满足后、掷概率前计数，无论成败
        # 都占用一次；与 max_fires（成功次数）簿记并列（见 skill_trigger_system）。
        max_judgements = mapping.get("max_judgements")
        if max_judgements is not None:
            max_judgements = _require_int(
                max_judgements, f"{trigger_path}.max_judgements", minimum=1
            )
        max_fires_per_round = mapping.get("max_fires_per_round")
        if max_fires_per_round is not None:
            max_fires_per_round = _require_int(
                max_fires_per_round,
                f"{trigger_path}.max_fires_per_round",
                minimum=1,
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
        actor_override = _optional_str(
            mapping.get("actor_override"),
            f"{trigger_path}.actor_override",
        )
        if actor_override is not None:
            actor_override = actor_override.upper()
            if actor_override not in ("COMMANDER",):
                _fail(
                    f"{trigger_path}.actor_override",
                    "actor_override 只支持 COMMANDER（动作改由主将执行）",
                )
        actions = _parse_actions(
            mapping.get("actions"), f"{trigger_path}.actions"
        )
        if (
            any(
                isinstance(action, RedirectNormalAttackActionSpec)
                for action in actions
            )
            and "NORMAL_ATTACK_START" not in events
        ):
            _fail(
                f"{trigger_path}.actions",
                "redirect_normal_attack 只能挂在 NORMAL_ATTACK_START（发动普攻时、"
                "目标选择前）；v5.14 起普攻目标选择 = 锁定 → 嘲讽覆盖锁定 → "
                "援护，锁定不再在 NORMAL_ATTACK_BEFORE（普攻目标发布）生效",
            )
        triggers.append(
            TriggerSpec(
                event=event,
                events=events,
                actions=actions,
                chance=chance,
                actor_override=actor_override,
                trigger_chance_bonus=trigger_chance_bonus,
                trigger_round=trigger_round,
                chance_scaling=chance_scaling,
                chance_cap=chance_cap,
                chance_floor=chance_floor,
                conditions=conditions,
                once_per_round=once_per_round,
                max_fires=max_fires,
                max_judgements=max_judgements,
                max_fires_per_round=max_fires_per_round,
                cast_count_min=cast_count_min,
                cast_count_max=cast_count_max,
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


def _parse_special_state_effect(raw: Any, path: str) -> SpecialStateEffect:
    """解析一条特殊状态效果原语（``special_states.*.effects`` 数组项）。"""

    mapping = _require_mapping(raw, path)
    kind = _require_str(mapping.get("kind"), f"{path}.kind").lower()
    if kind not in SPECIAL_EFFECT_KINDS:
        _fail(
            f"{path}.kind",
            f"必须是 {' / '.join(SPECIAL_EFFECT_KINDS)} 之一",
        )
    rate: float | None = None
    coefficient: float | None = None
    damage_type = None
    attribute: str | None = None
    control_type: str | None = None
    if kind in (
        SPECIAL_EFFECT_DAMAGE_TAKEN_UP,
        SPECIAL_EFFECT_DAMAGE_RATE_TAKEN_UP,
        SPECIAL_EFFECT_DAMAGE_DEALT_UP,
        SPECIAL_EFFECT_DAMAGE_RECEIVED_DOWN,
        SPECIAL_EFFECT_ATTRIBUTE_UP,
        SPECIAL_EFFECT_ACTIVATION_RATE_UP,
        SPECIAL_EFFECT_PIERCE_ON_DAMAGE,
    ):
        rate_raw = mapping.get("rate")
        if rate_raw is not None:
            rate = _require_number(rate_raw, f"{path}.rate", minimum=0.0)
        if kind in (
            SPECIAL_EFFECT_DAMAGE_TAKEN_UP,
            SPECIAL_EFFECT_DAMAGE_RATE_TAKEN_UP,
            SPECIAL_EFFECT_DAMAGE_DEALT_UP,
            SPECIAL_EFFECT_DAMAGE_RECEIVED_DOWN,
        ):
            if rate is None:
                _fail(f"{path}.rate", f"{kind} 必须提供 rate")
            raw_type = mapping.get("damage_type")
            if raw_type is not None:
                damage_type = _require_str(
                    raw_type, f"{path}.damage_type"
                ).upper()
                if damage_type not in SPECIAL_DAMAGE_FILTER_NAMES:
                    _fail(
                        f"{path}.damage_type",
                        "必须是 "
                        + " / ".join(SPECIAL_DAMAGE_FILTER_NAMES)
                        + " 之一",
                    )
        elif kind == SPECIAL_EFFECT_ATTRIBUTE_UP:
            attribute = _optional_str(
                mapping.get("attribute"), f"{path}.attribute"
            )
            if attribute is None:
                attribute = "ALL"
            attribute = attribute.upper()
            if attribute not in SPECIAL_ATTRIBUTE_NAMES:
                _fail(
                    f"{path}.attribute",
                    f"必须是 {' / '.join(SPECIAL_ATTRIBUTE_NAMES)} 之一",
                )
            if rate is None:
                _fail(f"{path}.rate", f"{kind} 必须提供 rate")
        else:
            # activation_rate_up / pierce_on_damage：rate 必填，无 attribute。
            if rate is None:
                _fail(f"{path}.rate", f"{kind} 必须提供 rate")
    if kind in (SPECIAL_EFFECT_ACTION_START_DAMAGE, SPECIAL_EFFECT_DOT_PENALTY):
        # 伤害率原语（2026-11-23 命名规范）：伤害率用 coefficient（不用 rate）。
        if "rate" in mapping:
            _fail(
                f"{path}.rate",
                f"{kind} 的伤害率已改名 coefficient",
            )
        coeff_raw = mapping.get("coefficient")
        if coeff_raw is None:
            _fail(f"{path}.coefficient", f"{kind} 必须提供 coefficient")
        coefficient = _require_number(
            coeff_raw, f"{path}.coefficient", minimum=0.0
        )
        if kind == SPECIAL_EFFECT_ACTION_START_DAMAGE:
            attribute = _optional_str(
                mapping.get("attribute"), f"{path}.attribute"
            )
            if attribute is None:
                attribute = "ALL"
            attribute = attribute.upper()
            if attribute not in SPECIAL_ATTRIBUTE_NAMES:
                _fail(
                    f"{path}.attribute",
                    f"必须是 {' / '.join(SPECIAL_ATTRIBUTE_NAMES)} 之一",
                )
    if kind == SPECIAL_EFFECT_TRACK_DAMAGE_TAKEN:
        # 纯记录原语（v4.82 击其惰归）：无参数——受击累计由框架账本承担。
        pass
    threshold_ratio: float | None = None
    heal_coefficient: float | None = None
    heal_attribute: str | None = None
    buff_state: Any = None
    fallback_damage_type: str | None = None
    fallback_coefficient: float | None = None
    if kind == SPECIAL_EFFECT_ACTION_START_BRANCH:
        # v4.82 击其惰归：行动开始按累计损兵分支结算。
        threshold_ratio = _require_number(
            mapping.get("threshold_ratio"), f"{path}.threshold_ratio",
            minimum=0.0, maximum=1.0,
        )
        if threshold_ratio <= 0.0:
            _fail(f"{path}.threshold_ratio", "必须大于 0")
        heal_coefficient = _require_number(
            mapping.get("heal_coefficient"), f"{path}.heal_coefficient",
            minimum=0.0,
        )
        heal_attribute = _require_str(
            mapping.get("heal_attribute"), f"{path}.heal_attribute"
        ).upper()
        if heal_attribute == "ALL" or heal_attribute not in SPECIAL_ATTRIBUTE_NAMES:
            _fail(
                f"{path}.heal_attribute",
                f"必须是 {[n for n in SPECIAL_ATTRIBUTE_NAMES if n != 'ALL']} 之一",
            )
        buff_raw = mapping.get("buff_state")
        if not isinstance(buff_raw, dict):
            _fail(f"{path}.buff_state", "action_start_damage_branch 必须提供 buff_state（真分支施加的状态条目）")
        buff_state = parse_state_spec(buff_raw, f"{path}.buff_state")
        fallback_damage_type = _require_str(
            mapping.get("fallback_damage_type"), f"{path}.fallback_damage_type"
        ).upper()
        if fallback_damage_type not in SPECIAL_DAMAGE_TYPE_NAMES:
            _fail(
                f"{path}.fallback_damage_type",
                f"必须是 {list(SPECIAL_DAMAGE_TYPE_NAMES)} 之一",
            )
        fallback_coefficient = _require_number(
            mapping.get("fallback_coefficient"), f"{path}.fallback_coefficient",
            minimum=0.0,
        )
    if kind == SPECIAL_EFFECT_CONTROL:
        control_type = _require_str(
            mapping.get("control_type"), f"{path}.control_type"
        ).upper()
        if control_type not in SPECIAL_CONTROL_TYPES:
            _fail(
                f"{path}.control_type",
                f"必须是 {' / '.join(SPECIAL_CONTROL_TYPES)} 之一",
            )
    penalty_state_id: str | None = None
    report_note: str | None = None
    if kind == SPECIAL_EFFECT_DOT_PENALTY:
        # dot_penalty：倍率可大于 1，coefficient 必填；state_id 必填且唯一
        # （不同 state_id 的 dot_penalty 可共存，同 state_id 刷新覆盖）；
        # damage_type 默认 STRATEGY、可配 WEAPON；report_note 用于战报。
        penalty_state_id = _require_str(
            mapping.get("state_id"), f"{path}.state_id"
        ).lower()
        raw_type = mapping.get("damage_type")
        if raw_type is not None:
            damage_type = _require_str(
                raw_type, f"{path}.damage_type"
            ).upper()
            if damage_type not in SPECIAL_DAMAGE_TYPE_NAMES:
                _fail(
                    f"{path}.damage_type",
                    "必须是 "
                    + " / ".join(SPECIAL_DAMAGE_TYPE_NAMES)
                    + " 之一",
                )
        else:
            damage_type = "STRATEGY"
        raw_note = mapping.get("report_note")
        if raw_note is not None:
            report_note = _require_str(raw_note, f"{path}.report_note")
    immune_states: tuple[str, ...] = ()
    if kind == SPECIAL_EFFECT_IMMUNITY:
        try:
            immune_states = parse_string_list_field(
                mapping.get("immune_state")
            )
        except ValueError as exc:
            _fail(f"{path}.immune_state", str(exc))
        if not immune_states:
            _fail(f"{path}.immune_state", f"{kind} 必须提供 immune_state")
    transfer_rate: float | None = None
    transfer_target: Any = None
    if kind == SPECIAL_EFFECT_RECEIVED_RECOVERY_UP:
        rate_raw = mapping.get("rate")
        if rate_raw is None:
            _fail(f"{path}.rate", f"{kind} 必须提供 rate")
        rate = _require_number(rate_raw, f"{path}.rate", minimum=0.0)
    if kind == SPECIAL_EFFECT_HEALING_TRANSFER:
        transfer_rate_raw = mapping.get("transfer_rate", mapping.get("rate"))
        if transfer_rate_raw is None:
            _fail(f"{path}.transfer_rate", f"{kind} 必须提供 transfer_rate")
        transfer_rate = _require_number(
            transfer_rate_raw, f"{path}.transfer_rate",
            minimum=0.0, maximum=1.0,
        )
        try:
            transfer_target = parse_string_list_field(
                mapping.get("transfer_target")
            )
        except ValueError as exc:
            _fail(f"{path}.transfer_target", str(exc))
        invalid_modes = [
            mode
            for mode in transfer_target
            if mode.upper() not in SPECIAL_TRANSFER_TARGET_MODES
        ]
        if invalid_modes:
            _fail(
                f"{path}.transfer_target",
                "必须是 "
                + " / ".join(SPECIAL_TRANSFER_TARGET_MODES)
                + f"（或其数组/逗号组合）；未知模式：{invalid_modes}",
            )
    skill_type: str | None = None
    skill_slot: str | None = None
    chance: float | None = None
    if kind in (
        SPECIAL_EFFECT_ACTIVATION_RATE_UP,
        SPECIAL_EFFECT_DAMAGE_DEALT_UP,
    ):
        # activation_rate_up / damage_dealt_up：可选 skill_type / skill_slot
        # 生效范围过滤（damage_dealt_up 用于"自带主动战法伤害提升"口径）。
        if rate is None:
            _fail(f"{path}.rate", f"{kind} 必须提供 rate")
        raw_skill_type = _optional_str(
            mapping.get("skill_type"), f"{path}.skill_type"
        )
        if raw_skill_type is not None:
            skill_type = raw_skill_type.upper()
            if skill_type not in SPECIAL_ACTIVATION_SKILL_TYPES:
                _fail(
                    f"{path}.skill_type",
                    "必须是 "
                    + " / ".join(SPECIAL_ACTIVATION_SKILL_TYPES)
                    + " 之一",
                )
        raw_skill_slot = _optional_str(
            mapping.get("skill_slot"), f"{path}.skill_slot"
        )
        if raw_skill_slot is not None:
            skill_slot = raw_skill_slot.upper()
            if skill_slot not in SPECIAL_ACTIVATION_SKILL_SLOTS:
                _fail(
                    f"{path}.skill_slot",
                    "必须是 "
                    + " / ".join(SPECIAL_ACTIVATION_SKILL_SLOTS)
                    + " 之一",
                )
    chance_cap: float | None = None
    chance_floor: float | None = None
    if kind == SPECIAL_EFFECT_PIERCE_ON_DAMAGE:
        raw_chance = mapping.get("chance")
        if raw_chance is None:
            _fail(f"{path}.chance", f"{kind} 必须提供 chance")
        chance = _require_number(
            raw_chance, f"{path}.chance", minimum=0.0, maximum=1.0
        )
        if rate is None:
            _fail(f"{path}.rate", f"{kind} 必须提供 rate")
        # v4.61：除内联 chance_scaling_* 外，也接受统一的 chance_scaling
        # 对象写法与 chance_cap / chance_floor。
        (
            chance_scaling_obj,
            chance_cap,
            chance_floor,
        ) = _parse_chance_modifiers(
            mapping, path, "chance",
            siblings=(
                "chance_scaling_attribute", "chance_scaling_a",
                "chance_scaling_b", "chance_scaling_c",
            ),
        )
        if isinstance(chance_scaling_obj, (ScalingGroup, tuple)):
            # v4.72：引擎侧破阵按次概率是手写公式（stage11 只读单个
            # attribute/a/b/c 拍平字段），多属性组暂不开放——唯一例外。
            _fail(f"{path}.chance_scaling", f"{kind} 只支持单个属性缩放")
        if chance_scaling_obj is not None:
            if mapping.get("chance_scaling_attribute") is not None:
                _fail(
                    f"{path}.chance_scaling",
                    f"{kind} 的 chance_scaling 与 chance_scaling_* 只能写一种",
                )
            mapping = dict(mapping)
            mapping.update(
                {
                    "chance_scaling_attribute": chance_scaling_obj.attribute.upper(),
                    "chance_scaling_a": chance_scaling_obj.a,
                    "chance_scaling_b": chance_scaling_obj.b,
                    "chance_scaling_c": chance_scaling_obj.c,
                }
            )
    elif any(str(name) == "chance" or str(name).startswith("chance_")
             for name in mapping):
        _fail(
            path,
            f"{kind} 原语不支持 chance 类字段（只有 pierce_on_damage 支持）",
        )
    # 内联属性缩放（倍率 = ((属性 + a) / b) × c，施加时按施加者属性冻结）。
    rate_scaling_attribute = _optional_str(
        mapping.get("rate_scaling_attribute"),
        f"{path}.rate_scaling_attribute",
    )
    # v4.97 效果级幅度下限（藏器/择时口径）：冻结时 `rate × 缩放` 后生效。
    rate_floor: float | None = None
    raw_rate_floor = mapping.get("rate_floor")
    if raw_rate_floor is not None:
        rate_floor = _require_number(
            raw_rate_floor, f"{path}.rate_floor", minimum=0.0
        )
        if rate is None:
            _fail(f"{path}.rate_floor", "配置 rate_floor 时必须提供 rate")
    if rate_scaling_attribute is not None:
        rate_scaling_attribute = rate_scaling_attribute.upper()
        if rate_scaling_attribute not in SCALING_ATTRIBUTE_NAMES[:6]:
            _fail(
                f"{path}.rate_scaling_attribute",
                "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE / "
                "CHARISMA / POLITICS 之一",
            )
        rate = _require_number(
            mapping.get("rate"), f"{path}.rate", minimum=0.0
        ) if rate is None else rate
        for field in ("rate_scaling_a", "rate_scaling_b", "rate_scaling_c"):
            if mapping.get(field) is None:
                _fail(
                    f"{path}.{field}",
                    "配置了 rate_scaling_attribute 时必须同时提供 a / b / c",
                )
    chance_scaling_attribute = _optional_str(
        mapping.get("chance_scaling_attribute"),
        f"{path}.chance_scaling_attribute",
    )
    if chance_scaling_attribute is not None:
        if kind != SPECIAL_EFFECT_PIERCE_ON_DAMAGE:
            _fail(
                f"{path}.chance_scaling_attribute",
                "chance_scaling_* 只有 pierce_on_damage 支持",
            )
        chance_scaling_attribute = chance_scaling_attribute.upper()
        if chance_scaling_attribute not in SCALING_ATTRIBUTE_NAMES[:6]:
            _fail(
                f"{path}.chance_scaling_attribute",
                "必须是 ATTACK / DEFENSE / SPEED / INTELLIGENCE / "
                "CHARISMA / POLITICS 之一",
            )
        for field in ("chance_scaling_a", "chance_scaling_b", "chance_scaling_c"):
            if mapping.get(field) is None:
                _fail(
                    f"{path}.{field}",
                    "配置了 chance_scaling_attribute 时必须同时提供 a / b / c",
                )
    installments: int | None = None
    reduction: float | None = None
    barbarian_bonus: float | None = None
    if kind == SPECIAL_EFFECT_DAMAGE_DEFERRAL:
        # damage_deferral（伤害延后结算，象兵口径）：rate = 延后比例（必填，
        # 开区间 (0, 1)）；installments = 分期数（缺省 3）；reduction = 结算
        # 伤害降低（缺省 0.2）；barbarian_bonus = 蛮族统领时每多 1 名蛮族
        # 武将的额外降低（缺省 0）；report_note 可选（战报措辞）。
        rate = _require_number(
            mapping.get("rate"), f"{path}.rate", minimum=0.0, maximum=1.0
        )
        if not 0.0 < rate < 1.0:
            _fail(f"{path}.rate", f"{kind} 的 rate 必须在 (0, 1) 内")
        installments = _require_int(
            mapping.get("installments", 3), f"{path}.installments", minimum=1
        )
        reduction = _require_number(
            mapping.get("reduction", 0.2), f"{path}.reduction",
            minimum=0.0, maximum=1.0,
        )
        barbarian_bonus = _require_number(
            mapping.get("barbarian_bonus", 0.0), f"{path}.barbarian_bonus",
            minimum=0.0, maximum=1.0,
        )
        raw_note = mapping.get("report_note")
        if raw_note is not None:
            report_note = _require_str(raw_note, f"{path}.report_note")
    while_state: str | None = None
    grant_states: tuple[Any, ...] = ()
    if kind == SPECIAL_EFFECT_STATES_WHILE_STATE:
        # states_while_state（持有某状态时获得状态，象兵“灼烧时获得群攻及
        # 混乱”口径）：while_state = 判定持有的状态 ID；states = 行动开始
        # 授予的状态动作列表（state 动作规格）。
        while_state = _require_str(
            mapping.get("while_state"), f"{path}.while_state"
        ).lower()
        raw_states = _require_list(mapping.get("states"), f"{path}.states")
        if not raw_states:
            _fail(f"{path}.states", f"{kind} 至少提供一个状态")
        parsed_states = []
        for index, entry in enumerate(raw_states):
            entry_path = f"{path}.states[{index}]"
            entry_mapping = _require_mapping(entry, entry_path)
            if entry_mapping.get("type", "state") != "state":
                _fail(entry_path, f"{kind} 的 states 只支持 state 动作")
            parsed_states.append(
                _parse_action(
                    {"type": "state", **entry_mapping}, entry_path
                )
            )
        grant_states = tuple(parsed_states)
    return SpecialStateEffect(
        kind=kind,
        rate=rate,
        coefficient=coefficient,
        damage_type=damage_type,
        attribute=attribute,
        control_type=control_type,
        immune_states=immune_states,
        transfer_rate=transfer_rate,
        transfer_target=transfer_target,
        chance=chance,
        chance_cap=chance_cap,
        chance_floor=chance_floor,
        rate_floor=rate_floor,
        skill_type=skill_type,
        skill_slot=skill_slot,
        chance_scaling_attribute=chance_scaling_attribute,
        chance_scaling_a=mapping.get("chance_scaling_a"),
        chance_scaling_b=mapping.get("chance_scaling_b"),
        chance_scaling_c=mapping.get("chance_scaling_c"),
        rate_scaling_attribute=rate_scaling_attribute,
        rate_scaling_a=mapping.get("rate_scaling_a"),
        rate_scaling_b=mapping.get("rate_scaling_b"),
        rate_scaling_c=mapping.get("rate_scaling_c"),
        penalty_state_id=penalty_state_id,
        report_note=report_note,
        installments=installments,
        reduction=reduction,
        barbarian_bonus=barbarian_bonus,
        while_state=while_state,
        grant_states=grant_states,
        threshold_ratio=threshold_ratio,
        heal_coefficient=heal_coefficient,
        heal_attribute=heal_attribute,
        buff_state=buff_state,
        fallback_damage_type=fallback_damage_type,
        fallback_coefficient=fallback_coefficient,
    )


def _parse_special_states(raw: Any, path: str) -> dict[str, SpecialStateDef]:
    """解析并注册数据 ``special_states`` 段（后注册覆盖同名 ID）。"""

    if raw is None:
        return {}
    mapping = _require_mapping(raw, path)
    registered: dict[str, SpecialStateDef] = {}
    for state_id, item in mapping.items():
        if not isinstance(state_id, str) or not isinstance(item, dict):
            _fail(f"{path}", "必须是 {状态ID: 定义对象} 的对象")
        item_path = f"{path}.{state_id}"
        normalized_id = state_id.strip().lower()
        name = _require_str(item.get("name"), f"{item_path}.name")
        side = str(item.get("side") or "buff").strip().lower()
        if side not in ("buff", "debuff"):
            _fail(f"{item_path}.side", "必须是 buff 或 debuff")
        effects_raw = _require_list(item.get("effects"), f"{item_path}.effects")
        # v4.83：允许零效果定义——纯计数标记状态（操权御衡的"权柄"层数，
        # 供 rate_per_stack 读取），本身无效果原语。
        if not effects_raw:
            effects_raw = []
        effects = tuple(
            _parse_special_state_effect(entry, f"{item_path}.effects[{i}]")
            for i, entry in enumerate(effects_raw)
        )
        rate = item.get("rate")
        if rate is not None:
            rate = _require_number(rate, f"{item_path}.rate", minimum=0.0)
        rate_cap = item.get("rate_cap")
        if rate_cap is not None:
            rate_cap = _require_number(rate_cap, f"{item_path}.rate_cap")
        rate_floor = item.get("rate_floor")
        if rate_floor is not None:
            rate_floor = _require_number(rate_floor, f"{item_path}.rate_floor")
            if rate_cap is not None and rate_floor > rate_cap:
                _fail(
                    f"{item_path}.rate_floor",
                    "rate_floor 不能大于 rate_cap",
                )
        settle_mode = item.get("settle_mode")
        if settle_mode is not None:
            settle_mode = str(settle_mode).strip().lower()
            if settle_mode not in ("remove", "keep"):
                _fail(
                    f"{item_path}.settle_mode",
                    "必须是 remove 或 keep",
                )
        first_layer_snapshot = item.get("first_layer_snapshot", False)
        if not isinstance(first_layer_snapshot, bool):
            _fail(
                f"{item_path}.first_layer_snapshot",
                "必须是布尔值（true / false）",
            )
        rate_scaling = parse_attribute_scaling(
            item.get("rate_scaling"), f"{item_path}.rate_scaling"
        )
        convert_to = _optional_str(item.get("convert_to"), f"{item_path}.convert_to")
        if convert_to is not None:
            convert_to = convert_to.strip().lower()
        convert_round = item.get("convert_round")
        if convert_round is not None:
            convert_round = _require_int(
                convert_round, f"{item_path}.convert_round", minimum=1
            )
        convert_duration = item.get("convert_duration")
        if convert_duration is not None:
            convert_duration = _require_int(
                convert_duration, f"{item_path}.convert_duration", minimum=1
            )
        if (convert_to is None) != (convert_round is None):
            _fail(
                item_path,
                "convert_to 与 convert_round 必须同时提供",
            )
        trigger_phase = item.get("trigger_phase")
        if trigger_phase is not None:
            trigger_phase = str(trigger_phase).strip().lower()
            if trigger_phase not in ACTION_START_PHASES:
                _fail(
                    f"{item_path}.trigger_phase",
                    "必须是 "
                    f"{', '.join(ACTION_START_PHASES)} 之一",
                )
        defn = SpecialStateDef(
            state_id=normalized_id,
            name=name,
            effects=effects,
            side=side,
            rate=rate,
            rate_scaling=rate_scaling,
            rate_cap=rate_cap,
            rate_floor=rate_floor,
            settle_mode=settle_mode or "remove",
            first_layer_snapshot=first_layer_snapshot,
            convert_to=convert_to,
            convert_round=convert_round,
            convert_duration=convert_duration,
            trigger_phase=trigger_phase or DEFAULT_ACTION_START_PHASE,
        )
        register_special_state_def(defn)
        registered[normalized_id] = defn
    # 转化目标必须在同一 special_states 段（或此前已注册）中定义。
    for normalized_id, defn in registered.items():
        if defn.convert_to is not None and get_special_state_def(
            defn.convert_to
        ) is None:
            _fail(
                f"{path}.{normalized_id}.convert_to",
                f"转化目标状态 {defn.convert_to} 未在 special_states 中定义",
            )
    return registered


def _merge_special_state_defaults(
    mapping: dict[str, Any], state_id: str, path: str
) -> dict[str, Any]:
    """状态动作未写 rate / rate_scaling / rate_cap 时按定义缺省值补齐。"""

    defn = get_special_state_def(state_id)
    if defn is None:
        return mapping
    merged = dict(mapping)
    if merged.get("rate") is None and defn.rate is not None:
        merged["rate"] = defn.rate
    if merged.get("rate_scaling") is None and defn.rate_scaling is not None:
        merged["rate_scaling"] = defn.rate_scaling
    if merged.get("rate_cap") is None and defn.rate_cap is not None:
        merged["rate_cap"] = defn.rate_cap
    if merged.get("rate_floor") is None and defn.rate_floor is not None:
        merged["rate_floor"] = defn.rate_floor
    return merged


def _parse_removable_roll(raw: Any, path: str) -> RemovableRollSpec | None:
    """解析战法级 ``removable_roll``：{"side": "debuff", "chance": 0.7}。"""

    if raw is None:
        return None
    mapping = _require_mapping(raw, path)
    side = _require_str(mapping.get("side"), f"{path}.side").lower()
    if side not in ("buff", "debuff"):
        _fail(f"{path}.side", "必须是 buff / debuff 之一")
    chance = _require_number(
        mapping.get("chance"), f"{path}.chance", minimum=0.0, maximum=1.0
    )
    min_round = mapping.get("min_round")
    if min_round is not None:
        min_round = _require_int(min_round, f"{path}.min_round", minimum=1)
    scaling, cap, floor = _parse_chance_modifiers(mapping, path, "chance")
    return RemovableRollSpec(
        side=side, chance=chance, scaling=scaling, cap=cap, floor=floor,
        min_round=min_round,
    )


def _parse_trigger_chance_overrides(
    raw: Any, path: str
) -> tuple[TriggerChanceOverrideSpec, ...]:
    """解析战法级 ``trigger_chance_overrides``（v5.35 玉玺，望族专用）。

    数组项：{"skill_id": str, "trigger_index": int>=0, "chance": 0-1}。
    """

    if raw is None:
        return ()
    entries = _require_list(raw, path)
    overrides: list[TriggerChanceOverrideSpec] = []
    for index, item in enumerate(entries):
        item_path = f"{path}[{index}]"
        mapping = _require_mapping(item, item_path)
        skill_id = _require_str(mapping.get("skill_id"), f"{item_path}.skill_id")
        trigger_index = _require_int(
            mapping.get("trigger_index"), f"{item_path}.trigger_index", minimum=0
        )
        chance = _require_number(
            mapping.get("chance"), f"{item_path}.chance",
            minimum=0.0, maximum=1.0,
        )
        unknown = [
            key for key in mapping
            if key not in ("skill_id", "trigger_index", "chance")
        ]
        if unknown:
            _fail(
                item_path,
                f"未知字段 {unknown}；可用：skill_id / trigger_index / chance",
            )
        overrides.append(
            TriggerChanceOverrideSpec(
                skill_id=skill_id,
                trigger_index=trigger_index,
                chance=chance,
            )
        )
    return tuple(overrides)


def parse_skill_spec(
    raw: Any, path: str, skill_library: dict[str, Any] | None = None
) -> SkillSpec:
    """解析一个战法引用。

    - 字符串：从 ``skill_library`` 按 ID 查找；找不到直接报错。
    - 对象：直接作为自定义战法声明。

    v5.34：解析期间把 ``skill_library`` 放进上下文（echo_skill_damage
    在动作解析期从这里取引用段数值）。
    """

    token = _SKILL_LIBRARY_FOR_ACTIONS.set(skill_library)
    try:
        return _parse_skill_spec_with_library(raw, path, skill_library)
    finally:
        _SKILL_LIBRARY_FOR_ACTIONS.reset(token)


def _parse_skill_spec_with_library(
    raw: Any, path: str, skill_library: dict[str, Any] | None = None
) -> SkillSpec:
    """parse_skill_spec 的实现体（公开入口见上）。"""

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
    if "pre_battle_stage" in mapping:
        _fail(
            f"{path}.pre_battle_stage",
            "已废弃：战前发动阶段由战法类型决定"
            "（PASSIVE / FORMATION / TROOP / COMMAND），不支持覆盖",
        )

    activation_chance = mapping.get("activation_chance")
    if effective_type in {"TROOP", "FORMATION"} and activation_chance is not None:
        _fail(
            f"{path}.activation_chance",
            "TROOP / FORMATION 固定战前 100% 结算，不能配置 activation_chance",
        )
    if activation_chance is not None:
        activation_chance = _require_number(
            activation_chance, f"{path}.activation_chance", minimum=0.0, maximum=1.0
        )
    activation_chance_bonus = _parse_rate_bonus(
        mapping.get("activation_chance_bonus"), path, "activation_chance_bonus"
    )
    activation_chance_scaling, activation_chance_cap, activation_chance_floor = (
        _parse_chance_modifiers(
            mapping, path, "activation_chance",
            siblings=("activation_chance_bonus",),
        )
    )
    if activation_chance is None and (
        activation_chance_scaling is not None
        or activation_chance_cap is not None
        or activation_chance_floor is not None
    ):
        _fail(
            f"{path}.activation_chance_scaling",
            "发动率的 scaling / cap / floor 必须与 activation_chance 搭配",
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
    if "activation_rate" in mapping:
        _fail(
            f"{path}.activation_rate",
            "已改名 activation_chance（战法发动概率）",
        )
    if "activation_bonus" in mapping:
        _fail(
            f"{path}.activation_bonus",
            "已改名 activation_chance_bonus（发动概率来源加成数组）",
        )
    if effective_type in {"TROOP", "FORMATION"} and cooldown_rounds:
        _fail(
            f"{path}.cooldown_rounds",
            "TROOP / FORMATION 不支持冷却，cooldown_rounds 必须为 0",
        )

    prepare_hasten: PrepareHastenSpec | None = None
    prepare_hasten_raw = mapping.get("prepare_hasten")
    if prepare_hasten_raw is not None:
        ph_map = _require_mapping(prepare_hasten_raw, f"{path}.prepare_hasten")
        ph_unknown = [
            key for key in ph_map if key not in ("chance", "scaling", "cap", "floor")
        ]
        if ph_unknown:
            _fail(
                f"{path}.prepare_hasten",
                f"未知字段 {ph_unknown}；可用 chance / scaling / cap / floor",
            )
        prepare_hasten = PrepareHastenSpec(
            chance=_require_number(
                ph_map.get("chance"),
                f"{path}.prepare_hasten.chance",
                minimum=0.0,
                maximum=1.0,
            ),
            # v4.61：对象级写法（本对象只描述这一个概率，兄弟键不带
            # chance_ 前缀），支持数组缩放与 cap / floor。
            scaling=_parse_chance_scaling(
                ph_map.get("scaling"), f"{path}.prepare_hasten.scaling"
            ),
            cap=_optional_probability(
                ph_map.get("cap"), f"{path}.prepare_hasten.cap"
            ),
            floor=_optional_probability(
                ph_map.get("floor"), f"{path}.prepare_hasten.floor"
            ),
        )
        if (
            prepare_hasten.cap is not None
            and prepare_hasten.floor is not None
            and prepare_hasten.floor > prepare_hasten.cap
        ):
            _fail(
                f"{path}.prepare_hasten.floor",
                f"floor（{prepare_hasten.floor}）不能大于 cap（{prepare_hasten.cap}）",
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
    _retire_transition_states(mapping, path)
    actions = _parse_actions(mapping.get("actions"), f"{path}.actions")
    triggers = _parse_triggers(mapping.get("triggers"), f"{path}.triggers")

    effective_type = skill_type or "ACTIVE"
    # v4.81：条目级 target 不再限战法类型（统一执行路径逐组选目标）。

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
        and not actions
        and not triggers
    ):
        _fail(
            path,
            "自定义战法至少需要 damage / apply_states / recovery / dispel / "
            "cleanse / actions / triggers 中的一项",
        )

    return SkillSpec(
        skill_id=skill_id,
        skill_type=effective_type,
        name=_optional_str(mapping.get("name"), f"{path}.name"),
        required_troop_type=required_troop_type,
        special_troop_id=special_troop_id,
        applicable_troop_types=applicable_troop_types,
        activation_chance=activation_chance,
        activation_chance_bonus=activation_chance_bonus,
        activation_chance_scaling=activation_chance_scaling,
        activation_chance_cap=activation_chance_cap,
        activation_chance_floor=activation_chance_floor,
        target_mode=target_mode,
        target_count=target_count,
        preparation=preparation,
        prepare_effects=prepare_effects,
        damages=tuple(damages),
        states=tuple(states),
        recoveries=tuple(recoveries),
        dispel=dispel,
        cleanse=cleanse,
        effect_order=effect_order,
        level=level,
        actions=actions,
        triggers=triggers,
        cooldown_rounds=cooldown_rounds,
        removable_roll=_parse_removable_roll(
            mapping.get("removable_roll"), f"{path}.removable_roll"
        ),
        prepare_hasten=prepare_hasten,
        trigger_chance_overrides=_parse_trigger_chance_overrides(
            mapping.get("trigger_chance_overrides"),
            f"{path}.trigger_chance_overrides",
        ),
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

    # “蛮族”：与“仙人”同类的标签，接受 true/false 布尔或 是/否/true/false
    # 文本；缺省为否。
    barbarian = mapping.get("barbarian", False)
    if isinstance(barbarian, str):
        barbarian_normalized = barbarian.strip().lower()
        if barbarian_normalized in ("是", "true", "1", "yes"):
            barbarian = True
        elif barbarian_normalized in ("否", "false", "0", "no", ""):
            barbarian = False
        else:
            _fail(f"{path}.barbarian", "必须是 是 / 否（或 true/false）")
    if not isinstance(barbarian, bool):
        _fail(f"{path}.barbarian", "必须是 是 / 否（或 true/false）")

    # “黄巾军”（v5.35 道纲）：与“仙人”同类的标签，接受 true/false 布尔或
    # 是/否/true/false 文本；缺省为否。
    yellow_turban = mapping.get("yellow_turban", False)
    if isinstance(yellow_turban, str):
        yellow_turban_normalized = yellow_turban.strip().lower()
        if yellow_turban_normalized in ("是", "true", "1", "yes"):
            yellow_turban = True
        elif yellow_turban_normalized in ("否", "false", "0", "no", ""):
            yellow_turban = False
        else:
            _fail(f"{path}.yellow_turban", "必须是 是 / 否（或 true/false）")
    if not isinstance(yellow_turban, bool):
        _fail(f"{path}.yellow_turban", "必须是 是 / 否（或 true/false）")

    collection_skin = mapping.get("collection_skin", False)
    dynamic_skin = mapping.get("dynamic_skin", False)
    for flag_name, flag_value in (
        ("collection_skin", collection_skin),
        ("dynamic_skin", dynamic_skin),
    ):
        if not isinstance(flag_value, bool):
            _fail(f"{path}.{flag_name}", "应为 true/false")

    # “性别”标签（v4.96，魅惑“自身为女性时触发几率额外受智力影响”）：
    # FEMALE / MALE，缺省 None = 未标注（按非女性处理）。
    gender = mapping.get("gender")
    if gender is not None:
        if not isinstance(gender, str) or gender.strip().upper() not in (
            "FEMALE", "MALE"
        ):
            _fail(f"{path}.gender", "必须是 FEMALE / MALE")
        gender = gender.strip().upper()

    inherent_raw = mapping.get("inherent_skill")
    inherent_skill = (
        None
        if inherent_raw is None
        else parse_skill_spec(
            inherent_raw, f"{path}.inherent_skill", skill_library
        )
    )
    # v4.74（自带战法多选一）：候选自带战法 id 列表；必须包含缺省自带。
    # 候选只是"可选清单"，战斗配置仍由 inherent_skill（或 general_config
    # 的 inherent_skill_choice）决定。
    options_raw = mapping.get("inherent_skill_options")
    inherent_skill_options: tuple[str, ...] = ()
    if options_raw is not None:
        if not isinstance(options_raw, list) or not options_raw:
            _fail(
                f"{path}.inherent_skill_options",
                "必须是至少含一项的战法 ID 数组",
            )
        seen_options: set[str] = set()
        for index, item in enumerate(options_raw):
            option_id = parse_skill_spec(
                item, f"{path}.inherent_skill_options[{index}]", skill_library
            ).skill_id
            if option_id in seen_options:
                _fail(
                    f"{path}.inherent_skill_options[{index}]",
                    f"重复的战法 ID：{option_id}",
                )
            seen_options.add(option_id)
            inherent_skill_options += (option_id,)
        default_id = inherent_skill.skill_id if inherent_skill else None
        if default_id is None or default_id not in inherent_skill_options:
            _fail(
                f"{path}.inherent_skill_options",
                f"必须包含缺省自带战法（inherent_skill：{default_id}）",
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

    # v5.33（装备特技）：穿戴装备带来的额外战法，每条定义必须在
    # skill_library 中存在（字符串引用缺失直接报“未知战法”）。不计入
    # 携带上限；与自带 / 携带战法同 ID、多条装备特技重复均放行（多件
    # 装备可带同一特技），也不参与同队同名战法 / 拓印限制查重。
    equipment_raw = _require_list(
        mapping.get("equipment_skills", []), f"{path}.equipment_skills"
    )
    equipment_skills = tuple(
        parse_skill_spec(entry, f"{path}.equipment_skills[{i}]", skill_library)
        for i, entry in enumerate(equipment_raw)
    )
    if len(equipment_skills) > MAX_EQUIPMENT_SKILLS:
        _fail(
            f"{path}.equipment_skills",
            f"装备特技最多生效 {MAX_EQUIPMENT_SKILLS} 个"
            f"（当前 {len(equipment_skills)} 个）："
            + "、".join(spec.skill_id for spec in equipment_skills),
        )

    # v5.35（装备阶段）：每件装备的战斗载荷（属性加成清单 + 挂载特技）。
    # 只由 web_data 写入；手写配置不提供时缺省为空（装备特技照常挂载，
    # 只是没有属性行 / 获得行的装备名）。展平 skills 与 equipment_skills
    # 顺序不一致时按可对齐的部分取装备名，多余槽位回退为无名。
    equipment_loadout: tuple[EquipmentItemLoadout, ...] = ()
    loadout_raw = mapping.get("equipment_loadout")
    if loadout_raw not in (None, []):
        loadout_list = _require_list(loadout_raw, f"{path}.equipment_loadout")
        entries: list[EquipmentItemLoadout] = []
        for index, entry in enumerate(loadout_list):
            entry_path = f"{path}.equipment_loadout[{index}]"
            entry_mapping = _require_mapping(entry, entry_path)
            item_id = _optional_str(
                entry_mapping.get("item_id"), f"{entry_path}.item_id"
            ) or ""
            item_name = _optional_str(
                entry_mapping.get("item_name"), f"{entry_path}.item_name"
            ) or ""
            attributes_raw = entry_mapping.get("attributes") or {}
            if not isinstance(attributes_raw, dict):
                _fail(f"{entry_path}.attributes", "必须是对象")
            attributes: list[tuple[str, float]] = []
            for key, value in attributes_raw.items():
                if key not in _EQUIPMENT_ATTRIBUTE_KEYS:
                    _fail(
                        f"{entry_path}.attributes",
                        f"未知的装备属性：{key}",
                    )
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    _fail(
                        f"{entry_path}.attributes.{key}",
                        "必须是数字",
                    )
                if float(value) != 0.0:
                    attributes.append((key, float(value)))
            skills_raw = entry_mapping.get("skills") or []
            skills_list = _require_list(skills_raw, f"{entry_path}.skills")
            skills = tuple(
                _optional_str(skill, f"{entry_path}.skills[{i}]") or ""
                for i, skill in enumerate(skills_list)
            )
            # v5.39（P1 武器种类）：可选键 weapon_kind，仅武器条目带；
            # 大小写不敏感，非法值报错并列出合法取值。
            weapon_kind: str | None = None
            weapon_kind_raw = entry_mapping.get("weapon_kind")
            if weapon_kind_raw is not None:
                if not isinstance(weapon_kind_raw, str) or not weapon_kind_raw.strip():
                    _fail(f"{entry_path}.weapon_kind", "应为非空字符串")
                weapon_kind = weapon_kind_raw.strip().lower()
                if weapon_kind not in WEAPON_KIND_IDS:
                    _fail(
                        f"{entry_path}.weapon_kind",
                        "未知的武器种类："
                        + json.dumps(weapon_kind_raw, ensure_ascii=False)
                        + "；合法取值："
                        + " / ".join(WEAPON_KIND_IDS),
                    )
            entries.append(
                EquipmentItemLoadout(
                    item_id=item_id,
                    item_name=item_name,
                    attributes=tuple(attributes),
                    skills=skills,
                    weapon_kind=weapon_kind,
                )
            )
        # v5.39（P1 武器种类）：每名武将最多一件带 weapon_kind 的装备
        #（一人只有一把武器；多把会让分支条件 owner_weapon_kind 的主体
        # 产生歧义）。
        if sum(1 for entry in entries if entry.weapon_kind is not None) > 1:
            _fail(
                f"{path}.equipment_loadout",
                "每名武将最多一件装备可带 weapon_kind（武器只有一把）",
            )
        equipment_loadout = tuple(entries)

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
        inherent_skill_options=inherent_skill_options,
        carried_skills=carried_skills,
        equipment_skills=equipment_skills,
        equipment_loadout=equipment_loadout,
        star=star,
        advancement=advancement,
        allocated_attributes=allocated_attributes,
        immortal=immortal,
        barbarian=barbarian,
        yellow_turban=yellow_turban,
        collection_skin=collection_skin,
        dynamic_skin=dynamic_skin,
        gender=gender,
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
    # 通用特殊状态定义：先于队伍解析注册（状态动作解析时查定义合并缺省值）。
    _parse_special_states(root.get("special_states"), "$.special_states")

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

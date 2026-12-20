# -*- coding:utf-8 -*-
"""special_states - 框架自有特殊状态（明策 / 军令 + 通用数据驱动特殊状态）。

通用特殊状态框架（2026-11-17）：
- 状态名与功能解绑：战法里的特殊命名状态（长焰/龙胆/虎嗔等）以
  ``special_states`` 数据段配置效果列表，施加时冻结成
  ``SpecialStateParams``，随时可改数据不改代码。
- 效果原语（effects 列表项的 ``kind``）：
  - ``damage_taken_up``  受到某类伤害增加（rate，damage_type 可选）
  - ``damage_dealt_up``  造成某类伤害增加（rate，damage_type 可选）
  - ``attribute_up``     全属性（ALL）或单属性增加（rate，百分比）
  - ``action_start_damage`` 持有者行动开始时按 rate×层数结算伤害并移除实例
  - ``control``          功能性禁用（control_type：DISARM/STUN/HEALING_BAN/SILENCE）
- 叠加规则：``stack_mode: instance``（每层一个实例），效果按实例数线性叠加。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.enums import DamageType  # noqa: E402
from sgs_v2.battle_core.state_definition import StateDefinition  # noqa: E402
from sgs_v2.battle_core.state_runtime_params import (  # noqa: E402
    ChengTianGuardStateParams,
    StateRuntimeParams,
)
from sgs_v2.battle_core.stage11_state_params import (  # noqa: E402
    JIAN_XIONG_STATE_ID,
    JianXiongStateParams,
)

MING_CE_STATE_ID = "ming_ce"
JUN_LING_STATE_ID = "jun_ling"
DEFENSE_PIERCE_RATE_STATE_ID = "defense_pierce_rate"

_STATE_NAMES = {
    MING_CE_STATE_ID: "明策",
    JUN_LING_STATE_ID: "军令",
    DEFENSE_PIERCE_RATE_STATE_ID: "破阵",
}

# ---------------------------------------------------------------- 效果原语
# 行动开始结算阶段（2026-11-19）：状态定义用 ``trigger_phase`` 声明自己
# 在持有者行动开始的哪个阶段结算；框架据此路由，改 JSON 即改时机。
ACTION_START_PHASE_STATES = "on_action_start_states"
ACTION_START_PHASE_DOT = "on_action_start_dot"
ACTION_START_PHASE_SPECIAL = "on_action_start_special"
ACTION_START_PHASE_SKILLS = "on_action_start_skills"
ACTION_START_PHASES = (
    ACTION_START_PHASE_STATES,
    ACTION_START_PHASE_DOT,
    ACTION_START_PHASE_SPECIAL,
    ACTION_START_PHASE_SKILLS,
)
# 特殊状态默认阶段：战法定义的特殊状态（锦囊判定、虎嗔伤害等）。
DEFAULT_ACTION_START_PHASE = ACTION_START_PHASE_STATES

EFFECT_DAMAGE_TAKEN_UP = "damage_taken_up"
# damage_rate_taken_up（v4.79，虎嗔口径）：持有者受到伤害时**伤害率**提高
# rate（与伤害率加减，再照常与会心、增减伤相乘；不进增减伤池）。可选
# damage_type 过滤（缺省不限类型，无属性伤害同样生效——它有伤害率）。
EFFECT_DAMAGE_RATE_TAKEN_UP = "damage_rate_taken_up"
EFFECT_DAMAGE_DEALT_UP = "damage_dealt_up"
EFFECT_DAMAGE_RECEIVED_DOWN = "damage_received_down"
EFFECT_ATTRIBUTE_UP = "attribute_up"
EFFECT_ACTION_START_DAMAGE = "action_start_damage"
EFFECT_CONTROL = "control"
EFFECT_IMMUNITY = "immunity"
EFFECT_RECEIVED_RECOVERY_UP = "received_recovery_up"
EFFECT_HEALING_TRANSFER = "healing_transfer"
EFFECT_ACTIVATION_RATE_UP = "activation_rate_up"
EFFECT_PIERCE_ON_DAMAGE = "pierce_on_damage"
# dot_penalty（2026-11-19 泛化，原藤甲点燃 burn_penalty）：持有者行动开始、
# DOT 结算后的特殊阶段，若仍持有 effect.state_id 指定的持续伤害状态，
# 按"该 DOT 状态来源 × DOT 状态持有者"的实时属性做一次 rate 倍攻击
# （damage_type 默认 STRATEGY，可配 WEAPON）；数值来源为 DOT 施加者，
# 事件/善后归属为 DOT 持有者自身；report_note 用于战报措辞。
EFFECT_DOT_PENALTY = "dot_penalty"
# damage_deferral（2026-11-24，象兵口径）：伤害延后结算——持有者受到伤害时，
# 在最终减伤序列里走到本条目，按当前伤害值拆出 rate 记入延后账本；持有者
# 随后 installments 次行动开始各结算一期，结算量再乘 (1 − reduction −
# 蛮族加成)，走非伤害扣兵通道（不走伤害管线）。
EFFECT_DAMAGE_DEFERRAL = "damage_deferral"
# states_while_state（2026-11-24，象兵口径）：持有者行动开始时若仍持有
# while_state 指定的状态，本次行动获得 grant_states（如灼烧时获得群攻与混乱）。
EFFECT_STATES_WHILE_STATE = "states_while_state"
# track_damage_taken（v4.82，击其惰归口径）：持有者每次受到伤害（不限
# 类型），实际损兵累加进框架账本（arena_tracked_damage，按
# owner+state+来源战法定位）；供 action_start_damage_branch 读取。
EFFECT_TRACK_DAMAGE_TAKEN = "track_damage_taken"
# action_start_damage_branch（v4.82，击其惰归口径）：持有者下次行动开始
#（on_action_start_states 阶段）读累计损兵：>= threshold_ratio × 最大
# 兵力 → 治疗自身（heal_coefficient × heal_attribute 实时属性）+ 施加
# buff_state；否则 → 对敌军全体 fallback_damage_type ×
# fallback_coefficient 伤害；结算后移除实例（settle_mode: remove）。
EFFECT_ACTION_START_DAMAGE_BRANCH = "action_start_damage_branch"

SPECIAL_EFFECT_KINDS = (
    EFFECT_DAMAGE_TAKEN_UP,
    EFFECT_DAMAGE_RATE_TAKEN_UP,
    EFFECT_DAMAGE_DEALT_UP,
    EFFECT_DAMAGE_RECEIVED_DOWN,
    EFFECT_ATTRIBUTE_UP,
    EFFECT_ACTION_START_DAMAGE,
    EFFECT_CONTROL,
    EFFECT_IMMUNITY,
    EFFECT_RECEIVED_RECOVERY_UP,
    EFFECT_HEALING_TRANSFER,
    EFFECT_ACTIVATION_RATE_UP,
    EFFECT_PIERCE_ON_DAMAGE,
    EFFECT_DOT_PENALTY,
    EFFECT_DAMAGE_DEFERRAL,
    EFFECT_STATES_WHILE_STATE,
    EFFECT_TRACK_DAMAGE_TAKEN,
    EFFECT_ACTION_START_DAMAGE_BRANCH,
)

# control 原语支持的禁用类型（与引擎 OfficialStateId 的控制子集对应）。
SPECIAL_CONTROL_TYPES = ("DISARM", "STUN", "HEALING_BAN", "SILENCE")

# attribute_up 支持的属性（ALL = 全属性）。
SPECIAL_ATTRIBUTE_NAMES = (
    "ALL",
    "ATTACK",
    "DEFENSE",
    "SPEED",
    "INTELLIGENCE",
    "CHARISMA",
    "POLITICS",
)

# healing_transfer 原语 transfer_target 支持的目标模式（施加时解析成
# 具体单位 ID 冻结进参数）：SELF = 施加者本人。
SPECIAL_TRANSFER_TARGET_MODES = ("SELF",)

# 伤害过滤值：WEAPON / STRATEGY 按伤害性质匹配；NORMAL_ATTACK 按伤害
# 来源（普攻）匹配（藏器待时"受到普通攻击伤害降低"口径）。
SPECIAL_DAMAGE_FILTER_NAMES = ("WEAPON", "STRATEGY", "NORMAL_ATTACK")

# activation_rate_up 原语可绑定的战法类型与槽位。
SPECIAL_ACTIVATION_SKILL_TYPES = ("ACTIVE", "ASSAULT")
SPECIAL_ACTIVATION_SKILL_SLOTS = ("INHERENT", "CARRIED")

SPECIAL_DAMAGE_TYPE_NAMES = ("WEAPON", "STRATEGY")

IMMUNITY_STATE_ID = "immunity"
HEAL_TRANSFER_STATE_ID = "heal_transfer"


def parse_string_list_field(raw) -> tuple[str, ...]:
    """解析多值字符串字段：逗号分隔字符串 / 数组 / 单值 → 元组。

    ``"silence,disarm"``、``["silence", "disarm"]``、``"silence"`` 均可。
    """

    if raw is None:
        return ()
    if isinstance(raw, str):
        items = raw.split(",")
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        raise ValueError(f"不接受的多值字段写法：{raw!r}")
    return tuple(str(item).strip().lower() for item in items if str(item).strip())


def resolve_transfer_target_ids(modes, *, holder_id: str, actor_id: str | None) -> tuple[str, ...]:
    """把转移目标模式解析成具体单位 ID（施加时冻结）。

    当前支持 ``SELF``（施加者本人）；已是指定 ID 的条目原样保留。
    """

    resolved: list[str] = []
    for mode in modes:
        normalized = str(mode).strip().upper()
        if normalized == "SELF":
            if actor_id:
                resolved.append(actor_id)
        elif normalized.startswith("#"):
            # 直接写单位 ID（内部使用）。
            resolved.append(normalized[1:].lower())
        else:
            resolved.append(str(mode).strip().lower())
    return tuple(dict.fromkeys(resolved))


@dataclass(frozen=True, slots=True)
class DefensePierceRateParams(StateRuntimeParams):
    """【破阵】每层按比例无视目标对应防御属性。"""

    rate: float = 0.0

    def __post_init__(self) -> None:
        if isinstance(self.rate, bool) or not isinstance(
            self.rate, (int, float)
        ):
            raise TypeError("rate must be an int or float")
        value = float(self.rate)
        if not math.isfinite(value):
            raise ValueError("rate must be finite")
        if not 0.0 <= value <= 1.0:
            raise ValueError("rate must be between 0.0 and 1.0")
        object.__setattr__(self, "rate", value)


@dataclass(frozen=True, slots=True)
class MingCeStateParams(StateRuntimeParams):
    """【明策】触发准备战法时的概率（施加时按来源智力冻结）。"""

    probability: float

    def __post_init__(self) -> None:
        if isinstance(self.probability, bool) or not isinstance(
            self.probability, (int, float)
        ):
            raise TypeError("probability must be an int or float")
        value = float(self.probability)
        if not math.isfinite(value):
            raise ValueError("probability must be finite")
        if not 0.0 <= value <= 1.0:
            raise ValueError("probability must be between 0.0 and 1.0")
        object.__setattr__(self, "probability", value)


@dataclass(frozen=True, slots=True)
class FearStateParams(StateRuntimeParams):
    """【恐惧】（v4.92）：压制持有者一切「初始概率 < 1.0」的主动效果。

    ``probability`` 为**生效概率**——持有者每次尝试发动概率性效果时掷骰，
    成功 → 阻止该次效果（承天守护同款逐次掷骰）；施加本身必成功（走标准
    准入管线）。值由施加动作的 ``effect_chance`` 冻结（梦·威震华夏按施放
    次数经 conditional 分支给 1.0/0.75/0.5/0.25）。
    """

    probability: float

    def __post_init__(self) -> None:
        if isinstance(self.probability, bool) or not isinstance(
            self.probability, (int, float)
        ):
            raise TypeError("probability must be an int or float")
        value = float(self.probability)
        if not math.isfinite(value):
            raise ValueError("probability must be finite")
        if not 0.0 <= value <= 1.0:
            raise ValueError("probability must be between 0.0 and 1.0")
        object.__setattr__(self, "probability", value)


@dataclass(frozen=True, slots=True)
class ImmunityStateParams(StateRuntimeParams):
    """【免疫】持有者免疫 ``immune_states`` 列表中的状态新施加。

    拦截发生在状态施加准入（模仿刚毅/洞察），不做已有状态净化。
    """

    immune_states: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        normalized = tuple(
            str(item).strip().lower() for item in self.immune_states
        )
        if not normalized:
            raise ValueError("immune_states must not be empty")
        object.__setattr__(self, "immune_states", normalized)


@dataclass(frozen=True, slots=True)
class HealTransferStateParams(StateRuntimeParams):
    """【治疗转移】持有者受到的治疗按比例转移给冻结的目标。

    ``transfer_rate`` 为转移比例；``transfer_targets`` 为施加时解析冻结的
    目标单位 ID 元组。引擎 RecoverySystem 鸭子类型读取
    ``healing_transfer_rate`` / ``healing_transfer_targets`` 属性。
    """

    transfer_rate: float
    transfer_targets: tuple[str, ...] = ()
    healing_transfer_rate: float = 0.0
    healing_transfer_targets: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if isinstance(self.transfer_rate, bool) or not isinstance(
            self.transfer_rate, (int, float)
        ):
            raise TypeError("transfer_rate must be an int or float")
        rate = float(self.transfer_rate)
        if not math.isfinite(rate):
            raise ValueError("transfer_rate must be finite")
        if not 0.0 < rate <= 1.0:
            raise ValueError("transfer_rate must be within (0.0, 1.0]")
        # 目标 ID 保持原样（单位 ID 区分大小写，如 "A1"）。
        targets = tuple(str(item).strip() for item in self.transfer_targets)
        object.__setattr__(self, "transfer_rate", rate)
        object.__setattr__(self, "transfer_targets", targets)
        # 引擎鸭子类型读取的镜像字段。
        object.__setattr__(self, "healing_transfer_rate", rate)
        object.__setattr__(self, "healing_transfer_targets", targets)


# ------------------------------------------------------- 通用特殊状态框架


@dataclass(frozen=True, slots=True)
class SpecialStateEffect:
    """特殊状态的单条效果原语（数据驱动，施加时随参数一起冻结）。

    ``immune_states``（immunity 原语）：免疫的状态 ID 列表。
    ``transfer_target``（healing_transfer 原语）：转移目标模式（数据原始值，
    SELF = 施加者）；``transfer_targets`` 为施加时解析冻结的目标 ID 元组。
    ``chance`` / ``rate`` + ``chance_scaling_*`` / ``rate_scaling_*``
    （pierce_on_damage 等原语）：按次掷骰概率与幅度及其内联属性缩放
    （倍率 = ((属性 + a) / b) × c，施加时按施加者属性冻结）。
    ``skill_type`` / ``skill_slot``（activation_rate_up 原语）：生效范围。
    ``damage_type``：WEAPON / STRATEGY 按伤害性质过滤，NORMAL_ATTACK
    按伤害来源（普攻）过滤。
    """

    kind: str
    # attribute_up 专用（v4.87 龙胆口径）：固定增量快照（属性名小写 →
    # 增量）；非 None 时求值不再 rate × 基数，逐属性加固定值。
    fixed_deltas: tuple[tuple[str, float], ...] | None = None
    rate: float | None = None
    # 伤害率原语（action_start_damage / dot_penalty，2026-11-23 命名规范）：
    # 伤害率用 coefficient，与 rate（幅度）字段区分。
    coefficient: float | None = None
    damage_type: str | None = None
    attribute: str | None = None
    control_type: str | None = None
    immune_states: tuple[str, ...] = ()
    transfer_rate: float | None = None
    transfer_target: Any = None
    transfer_targets: tuple[str, ...] = ()
    chance: float | None = None
    # pierce_on_damage：按次概率的上下限（v4.61，缩放之后截取）。
    chance_cap: float | None = None
    chance_floor: float | None = None
    # 幅度下限（v4.97，藏器/择时口径）：冻结时 `rate × 缩放` 之后生效——
    # 施加者属性被压低时幅度不再线性跌破下限（与状态条目级 rate_floor
    # v4.79 口径一致；无 rate_cap 对应项——条目级才有 cap）。
    rate_floor: float | None = None
    skill_type: str | None = None
    skill_slot: str | None = None
    chance_scaling_attribute: str | None = None
    chance_scaling_a: float | None = None
    chance_scaling_b: float | None = None
    chance_scaling_c: float | None = None
    rate_scaling_attribute: str | None = None
    rate_scaling_a: float | None = None
    rate_scaling_b: float | None = None
    rate_scaling_c: float | None = None
    # dot_penalty 原语（JSON 键 state_id / report_note）：依赖的 DOT 状态
    # ID（单个；不同 state_id 的 dot_penalty 可共存，同 state_id 刷新覆盖）
    # 与战报措辞。
    penalty_state_id: str | None = None
    report_note: str | None = None
    # damage_deferral 原语（JSON 键 installments / reduction / barbarian_bonus）：
    # 分期数、结算伤害降低、蛮族统领时每多 1 名蛮族武将的额外降低；
    # rate = 延后比例。
    installments: int | None = None
    reduction: float | None = None
    barbarian_bonus: float | None = None
    # states_while_state 原语（JSON 键 while_state / states）：持有期间判定
    # 的状态 ID，以及行动开始时授予的状态动作（已解析的 state 动作规格）。
    while_state: str | None = None
    grant_states: tuple[Any, ...] = ()
    # action_start_damage_branch 原语（v4.82 击其惰归）：真分支阈值比例
    #（× 持有者最大兵力）、治疗率与属性、真分支施加的状态动作规格（已
    # 解析）、假分支对敌军全体的伤害类型与系数。
    threshold_ratio: float | None = None
    heal_coefficient: float | None = None
    heal_attribute: str | None = None
    buff_state: Any = None
    fallback_damage_type: str | None = None
    fallback_coefficient: float | None = None


def inline_scaling_factor(
    attribute: str | None,
    a: float | None,
    b: float | None,
    c: float | None,
    attribute_values: dict[str, float] | None,
) -> float | None:
    """内联缩放倍率：``((属性值 + a) / b) × c``（与 AttributeScaling 一致）。

    ``attribute_values`` 缺少对应属性时按 0 参与；未配置缩放返回 None；
    ``c=0`` 表示该 scaling 不生效（不缩放直接读原始值，倍率恒 1，
    2026-12-20 用户口径）。
    """

    if attribute is None:
        return None
    value = float((attribute_values or {}).get(attribute, 0.0) or 0.0)
    av = float(a) if a is not None else 0.0
    bv = float(b) if b is not None else 1.0
    if bv <= 0:
        bv = 1.0
    cv = float(c) if c is not None else 1.0
    if cv == 0:
        # c=0：scaling 不生效，不缩放直接读原始值（倍率按恒等 1）。
        return 1.0
    return max(0.0, ((value + av) / bv) * cv)


@dataclass(frozen=True, slots=True)
class SpecialStateParams(StateRuntimeParams):
    """通用特殊状态参数：效果列表在施加时冻结。

    引擎侧通过 ``getattr(params, "special_effects", None)`` 鸭子类型读取
    （与 maintain_action_start 的 duck-typing 约定一致）。
    ``settle_mode``（v4.79）：``remove``（缺省，历史行为）= 行动开始结算后
    移除实例；``keep``（虎嗔口径）= 只结算未结算过的实例、打标记、不移除，
    保留到自然到期 / 叠满移除。
    """

    special_effects: tuple[SpecialStateEffect, ...] = ()
    settle_mode: str = "remove"
    # 首层记录（v4.87 龙胆口径）：记录状态用本字段存首层增量快照。
    snapshot_deltas: tuple[tuple[str, float], ...] | None = None

    def __post_init__(self) -> None:
        for effect in self.special_effects:
            if not isinstance(effect, SpecialStateEffect):
                raise TypeError(
                    "special_effects must contain SpecialStateEffect items"
                )
        if self.settle_mode not in ("remove", "keep"):
            raise ValueError(
                f"settle_mode must be 'remove' or 'keep', got {self.settle_mode!r}"
            )


@dataclass(frozen=True)
class SpecialStateDef:
    """一条特殊状态定义（来自数据 ``special_states`` 段或程序化注册）。

    ``rate`` / ``rate_scaling`` / ``rate_cap`` 是施加动作缺省值：动作未写
    ``rate`` 时按定义值参与施加时冻结（``rate_scaling`` 为 config.AttributeScaling，
    类型上保持宽松以避免与 config 的循环导入）。
    ``side`` 是增益/减益分类（buff / debuff），供驱散净化与刚毅判定。
    ``convert_to`` / ``convert_round`` / ``convert_duration``：持有者行动
    开始且回合达到 ``convert_round`` 时转换为 ``convert_to`` 状态（新状态
    持续 ``convert_duration`` 回合，效果按持有者当前属性重新冻结；
    藏器→择时口径）。
    """

    state_id: str
    name: str
    effects: tuple[SpecialStateEffect, ...]
    side: str = "buff"
    rate: float | None = None
    rate_scaling: Any = None
    rate_cap: float | None = None
    rate_floor: float | None = None
    # 行动开始结算模式（v4.79）：remove = 结算后移除（历史行为，缺省）；
    # keep = 只结算未结算实例、打标记、不移除（虎嗔口径）。
    settle_mode: str = "remove"
    # 首层快照（v4.87 龙胆口径）：施加时首层按当时实时换算增量、记入
    # 隐藏记录状态；后续层复制记录值（不作 attribute_up 通则，仅龙胆用）。
    first_layer_snapshot: bool = False
    convert_to: str | None = None
    convert_round: int | None = None
    convert_duration: int | None = None
    # 持有者行动开始的结算阶段（默认 on_action_start_states）；依赖
    # "是否持有某状态" 才触发的状态（藤甲点燃）写 on_action_start_special。
    trigger_phase: str = DEFAULT_ACTION_START_PHASE


_SPECIAL_STATE_DEFS: dict[str, SpecialStateDef] = {}


def _builtin_default_defs() -> tuple[SpecialStateDef, ...]:
    """内置缺省定义（程序化配置兜底；数据 ``special_states`` 段可覆盖）。"""

    return (
        SpecialStateDef(
            state_id="chang_yan",
            name="长焰",
            effects=(
                SpecialStateEffect(
                    kind=EFFECT_DAMAGE_TAKEN_UP,
                    rate=0.04,
                    damage_type="STRATEGY",
                ),
            ),
            side="debuff",
        ),
        SpecialStateDef(
            state_id="long_dan",
            name="龙胆",
            effects=(
                SpecialStateEffect(
                    kind=EFFECT_ATTRIBUTE_UP,
                    attribute="ALL",
                    rate=0.07,
                ),
            ),
            side="buff",
            rate=0.07,
            rate_cap=0.09,
        ),
        SpecialStateDef(
            state_id="hu_chen",
            name="虎嗔",
            effects=(
                SpecialStateEffect(
                    kind=EFFECT_ACTION_START_DAMAGE,
                    # 2026-11-23 伤害率原语改名 coefficient 后内置兜底没跟着改
                    # （仍写 rate）：不传数据 special_states 段时虎嗔的行动开始
                    # 结算因为 coefficient 为 0 被跳过。v4.78 修正。
                    coefficient=0.20,
                    damage_type="WEAPON",
                ),
                # v4.79 重做（用户口径 2026-12-03/04）：受伤提高改为伤害率加法
                # （与伤害率加减、再乘会心/增减伤），不限类型；行动开始只结算
                # 未结算层、打标记、不移除（保留到叠满 / 到期）。
                SpecialStateEffect(
                    kind=EFFECT_DAMAGE_RATE_TAKEN_UP, rate=0.3,
                ),
            ),
            side="debuff",
            settle_mode="keep",
        ),
        SpecialStateDef(
            state_id="po_zhan",
            name="破绽",
            effects=(),
            side="debuff",
        ),
        # 承天守护（v4.60）不再注册为通用特殊状态：它需要携带判定概率
        # 参数（ChengTianGuardStateParams.chance），在
        # register_special_state_definitions 里以专属 runtime_params_type
        # 注册。
    )


def register_special_state_def(defn: SpecialStateDef) -> None:
    """注册/覆盖一条特殊状态定义（后加载的库覆盖同名 ID）。"""

    if not isinstance(defn, SpecialStateDef):
        raise TypeError("defn must be a SpecialStateDef")
    _SPECIAL_STATE_DEFS[defn.state_id] = defn


def get_special_state_def(state_id: str) -> SpecialStateDef | None:
    return _SPECIAL_STATE_DEFS.get(state_id)


def resolve_action_start_phase(context, instance) -> str:
    """解析一条状态实例的持有者行动开始结算阶段。

    优先读状态定义的 ``action_start_phase``（数据 ``trigger_phase`` 注册）；
    未注册阶段的状态（锦囊等框架状态）按 ``DEFAULT_ACTION_START_PHASE``
    兜底为 on_action_start_states。
    """

    definition = context.states.get_definition(instance.state_id)
    phase = getattr(definition, "action_start_phase", None)
    if phase:
        return phase
    return DEFAULT_ACTION_START_PHASE


def all_special_state_defs() -> tuple[SpecialStateDef, ...]:
    return tuple(_SPECIAL_STATE_DEFS.values())


def build_special_state_params(
    defn: SpecialStateDef,
    *,
    rate: float | None = None,
    rate_kind: str | None = None,
    damage_type: DamageType | None = None,
    transfer_target_ids: tuple[str, ...] | None = None,
    attribute_values: dict[str, float] | None = None,
) -> SpecialStateParams:
    """把定义效果冻结成参数。

    ``rate`` 为施加动作冻结后的幅度：``rate_kind`` 为 None 时覆盖定义中
    全部带 rate 的效果，否则只覆盖该 kind 的效果。
    ``damage_type`` 为施加动作指定的伤害类型；非 None 时覆盖限制类型的效果。
    ``transfer_target_ids`` 为施加动作 ``transfer_target`` 模式解析出的目标
    ID 元组；非 None 时冻结进 healing_transfer 效果的 ``transfer_targets``。
    ``attribute_values``：施加者属性值（属性名 → 值）；效果带内联缩放
    （``rate_scaling_*`` / ``chance_scaling_*``）时按施加时属性冻结幅度/概率。
    """

    effects: list[SpecialStateEffect] = []
    for effect in defn.effects:
        merged = effect
        rate_applies = (
            rate is not None
            and effect.rate is not None
            and (rate_kind is None or effect.kind == rate_kind)
        )
        if rate_applies:
            merged = replace(merged, rate=float(rate))
        if (
            rate is not None
            and effect.coefficient is not None
            and (rate_kind is None or effect.kind == rate_kind)
        ):
            # 伤害率原语（coefficient）接受状态级 rate 覆盖时同路径替换。
            merged = replace(merged, coefficient=float(rate))
        if damage_type is not None and effect.damage_type is not None:
            merged = replace(
                merged, damage_type=str(getattr(damage_type, "value", damage_type))
            )
        if (
            transfer_target_ids is not None
            and effect.kind == EFFECT_HEALING_TRANSFER
        ):
            merged = replace(merged, transfer_targets=transfer_target_ids)
        if attribute_values is not None:
            # 只有幅度（rate）在施加时冻结；概率（chance）按项目口径
            # "概率判定时实时"，在掷骰消费点按当前属性实时计算。
            rate_factor = inline_scaling_factor(
                merged.rate_scaling_attribute,
                merged.rate_scaling_a,
                merged.rate_scaling_b,
                merged.rate_scaling_c,
                attribute_values,
            )
            if rate_factor is not None and merged.rate is not None:
                merged = replace(merged, rate=float(merged.rate) * rate_factor)
            if rate_factor is not None and merged.coefficient is not None:
                merged = replace(
                    merged, coefficient=float(merged.coefficient) * rate_factor
                )
        if merged.rate is not None and merged.rate_floor is not None:
            # v4.97 效果级 rate_floor（藏器/择时口径）：缩放冻结后夹下限。
            merged = replace(
                merged, rate=max(float(merged.rate_floor), float(merged.rate))
            )
        effects.append(merged)
    return SpecialStateParams(
        special_effects=tuple(effects),
        settle_mode=getattr(defn, "settle_mode", "remove") or "remove",
    )


def special_state_control_types(params) -> frozenset[str]:
    """读取参数里的 control 原语类型集合（供能力查询）。"""

    effects = getattr(params, "special_effects", None)
    if not effects:
        return frozenset()
    return frozenset(
        effect.control_type
        for effect in effects
        if isinstance(effect, SpecialStateEffect)
        and effect.kind == EFFECT_CONTROL
        and effect.control_type
    )


def special_state_scaling_attributes(defn: SpecialStateDef) -> tuple[str, ...]:
    """收集定义中全部内联缩放涉及的属性名（施加时按施加者取值冻结）。"""

    attrs: list[str] = []
    for effect in defn.effects:
        for attribute in (
            effect.rate_scaling_attribute,
            effect.chance_scaling_attribute,
        ):
            if attribute:
                attrs.append(attribute)
    return tuple(dict.fromkeys(attrs))


def register_special_state_definitions(registry) -> None:
    """把明策 / 军令与已注册的通用特殊状态注册进当前战斗的状态表。"""

    registry.register_definition(
        StateDefinition(
            state_id=MING_CE_STATE_ID,
            name=_STATE_NAMES[MING_CE_STATE_ID],
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=MingCeStateParams,
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=JUN_LING_STATE_ID,
            name=_STATE_NAMES[JUN_LING_STATE_ID],
            tags=frozenset({"ARENA_SPECIAL"}),
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=DEFENSE_PIERCE_RATE_STATE_ID,
            name=_STATE_NAMES[DEFENSE_PIERCE_RATE_STATE_ID],
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=DefensePierceRateParams,
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=JIAN_XIONG_STATE_ID,
            name="奸雄",
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=JianXiongStateParams,
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=IMMUNITY_STATE_ID,
            name="免疫",
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=ImmunityStateParams,
        )
    )
    registry.register_definition(
        StateDefinition(
            state_id=HEAL_TRANSFER_STATE_ID,
            name="治疗转移",
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=HealTransferStateParams,
        )
    )
    for defn in all_special_state_defs():
        registry.register_definition(
            StateDefinition(
                state_id=defn.state_id,
                name=defn.name,
                tags=frozenset({"ARENA_SPECIAL"}),
                runtime_params_type=SpecialStateParams,
                action_start_phase=defn.trigger_phase,
            )
        )
    # 承天守护（v4.60）：专属参数类型（判定概率 chance 由 effect_chance
    # 冻结；引擎谋略伤害结算读该参数）。
    registry.register_definition(
        StateDefinition(
            state_id="cheng_tian_guard",
            name="承天守护",
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=ChengTianGuardStateParams,
        )
    )
    # 恐惧（v4.92）：生效概率 probability 由 effect_chance 冻结；持有者
    # 每次尝试发动初始概率<1.0 的效果时掷骰（fear.fear_blocks）。
    registry.register_definition(
        StateDefinition(
            state_id="fear",
            name="恐惧",
            tags=frozenset({"ARENA_SPECIAL"}),
            runtime_params_type=FearStateParams,
        )
    )


# 内置缺省定义：模块加载时注册（数据 special_states 段可覆盖同名 ID）。
for _builtin in _builtin_default_defs():
    register_special_state_def(_builtin)

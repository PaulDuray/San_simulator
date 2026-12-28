from __future__ import annotations

import math
from dataclasses import dataclass

from .numeric_validation import validate_probability
from .stage9_integerization import ExactRatio
from .state_runtime_params import StateRuntimeParams


def _remaining(value: int | None, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int or None")
    if value < 0:
        raise ValueError(f"{name} cannot be negative")
    return value


def _flag(value: bool, name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{name} must be a bool")
    return value


def _ratio01(value: ExactRatio, name: str) -> ExactRatio:
    if not isinstance(value, ExactRatio):
        raise TypeError(f"{name} must be an ExactRatio")
    if value.numerator < 0 or value.numerator > value.denominator:
        raise ValueError(f"{name} must be within [0, 1]")
    return value


@dataclass(frozen=True, slots=True)
class Stage11TimedFlagParams(StateRuntimeParams):
    remaining_action_starts: int | None = None
    is_suppressed: bool = False
    source_dependent: bool = False
    strength: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "remaining_action_starts", _remaining(
            self.remaining_action_starts, "remaining_action_starts"
        ))
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")
        if isinstance(self.strength, bool) or not isinstance(self.strength, (int, float)):
            raise TypeError("strength must be numeric")
        if float(self.strength) < 0.0:
            raise ValueError("strength cannot be negative")
        object.__setattr__(self, "strength", float(self.strength))


@dataclass(frozen=True, slots=True)
class WeaknessStateParams(Stage11TimedFlagParams):
    """虚弱（v5.39 P2）：``block_probability`` = 持有者造成伤害被归零的
    概率（0-1，缺省 1.0 = 旧版恒归零）。

    仅当虚弱动作声明了 ``block_probability`` 时才由框架侧构造本类
    （custom_skills._state_params）；未声明时虚弱实例继续使用
    Stage11TimedFlagParams，事件载荷 / asdict 序列化与旧版逐字节一致
    （父类本身不加字段，共用它的 first_strike / ambush / sure_hit /
    defense_pierce / healing_ban 不受影响）。isinstance 语义：本类是
    Stage11TimedFlagParams 的子类，状态目录的 runtime_params_type 与
    转移支持（state_transfer_support）按父类匹配照常通过。
    归零判定（damage_system 虚弱分支）：多实例取第一个有效实例的概率
    （与恐惧 / 缴械的「首实例」口径一致，不叠乘）；>= 1.0 恒归零、
    <= 0 恒不归零（两者零随机消耗），其余逐次掷 context.random.chance。
    """

    block_probability: float = 1.0

    def __post_init__(self) -> None:
        super().__post_init__()
        object.__setattr__(
            self, "block_probability", validate_probability(
                self.block_probability, "block_probability"
            )
        )


@dataclass(frozen=True, slots=True)
class EvasionStateParams(StateRuntimeParams):
    probability: float = 1.0
    remaining_action_starts: int | None = None
    is_suppressed: bool = False
    source_dependent: bool = False
    # v5.10（垒实迎击）：受击必定消耗——规避掷点完成后（无论规避成功
    # 与否、所有伤害路径必经）移除本实例。"下次受到伤害时有 X% 概率
    # 规避"型一次性规避；普通规避（False）行为不变。
    consume_on_hit: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "probability", validate_probability(self.probability))
        object.__setattr__(self, "remaining_action_starts", _remaining(
            self.remaining_action_starts, "remaining_action_starts"
        ))
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")
        _flag(self.consume_on_hit, "consume_on_hit")


@dataclass(frozen=True, slots=True)
class ResistanceStateParams(StateRuntimeParams):
    remaining_uses: int = 1
    remaining_action_starts: int | None = None
    is_suppressed: bool = False
    source_dependent: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.remaining_uses, bool) or not isinstance(self.remaining_uses, int):
            raise TypeError("remaining_uses must be an int")
        if self.remaining_uses < 0:
            raise ValueError("remaining_uses cannot be negative")
        object.__setattr__(self, "remaining_action_starts", _remaining(
            self.remaining_action_starts, "remaining_action_starts"
        ))
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")


@dataclass(frozen=True, slots=True)
class DisarmStateParams(StateRuntimeParams):
    block_probability: float = 1.0
    remaining_action_starts: int | None = None
    is_suppressed: bool = False
    source_dependent: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "block_probability", validate_probability(
                self.block_probability, "block_probability"
            )
        )
        object.__setattr__(self, "remaining_action_starts", _remaining(
            self.remaining_action_starts, "remaining_action_starts"
        ))
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")


@dataclass(frozen=True, slots=True)
class StunStateParams(StateRuntimeParams):
    remaining_blocks: int = 1
    is_suppressed: bool = False
    source_dependent: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.remaining_blocks, bool) or not isinstance(self.remaining_blocks, int):
            raise TypeError("remaining_blocks must be an int")
        if self.remaining_blocks < 0:
            raise ValueError("remaining_blocks cannot be negative")
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")


@dataclass(frozen=True, slots=True)
class CriticalStateParams(StateRuntimeParams):
    # chance = 触发概率；bonus = 会心伤害**加成增量**（叠在基础 +100% 之上，
    # 2026-11-25 语义修正：旧口径 bonus 缺省 1.0，多个会心状态并存时基础
    # +100% 被重复相加成 +200%；现在基础 +100% 由 resolve_critical 只计一次，
    # 各实例 bonus 为增量、缺省 0）。
    # round_decay（v5.35 玉玺，符命自立）：生效概率每回合线性衰减比例，
    # 按实例 applied_round（获得回合）起算：
    #   生效 chance = chance × max(0, 1 − round_decay × 经过回合数)
    # 与框架 arena 增减伤 round_decay（damage_rules）同语义；衰减份额
    # ≤ 1e-9 时按 0 处理（「直至第 8 回合降至 0」的精确归零）。
    chance: float = 0.0
    bonus: float = 0.0
    round_decay: float = 0.0
    remaining_action_starts: int | None = None
    is_suppressed: bool = False
    source_dependent: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "chance", validate_probability(self.chance, "chance"))
        if isinstance(self.bonus, bool) or not isinstance(self.bonus, (int, float)):
            raise TypeError("bonus must be numeric")
        if float(self.bonus) < 0.0:
            raise ValueError("bonus cannot be negative")
        object.__setattr__(self, "bonus", float(self.bonus))
        if isinstance(self.round_decay, bool) or not isinstance(
            self.round_decay, (int, float)
        ):
            raise TypeError("round_decay must be numeric")
        if not math.isfinite(float(self.round_decay)):
            raise ValueError("round_decay must be finite")
        if float(self.round_decay) < 0.0:
            raise ValueError("round_decay cannot be negative")
        object.__setattr__(self, "round_decay", float(self.round_decay))
        object.__setattr__(self, "remaining_action_starts", _remaining(
            self.remaining_action_starts, "remaining_action_starts"
        ))
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")


@dataclass(frozen=True, slots=True)
class DamageReductionPierceStateParams(StateRuntimeParams):
    rate: float = 0.0
    remaining_action_starts: int | None = None
    is_suppressed: bool = False
    source_dependent: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "rate", validate_probability(self.rate, "pierce rate"))
        object.__setattr__(self, "remaining_action_starts", _remaining(
            self.remaining_action_starts, "remaining_action_starts"
        ))
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")


@dataclass(frozen=True, slots=True)
class LifeStealStateParams(StateRuntimeParams):
    ratio: ExactRatio = ExactRatio(0, 1)
    remaining_action_starts: int | None = None
    is_suppressed: bool = False
    source_dependent: bool = False

    def __post_init__(self) -> None:
        _ratio01(self.ratio, "ratio")
        object.__setattr__(self, "remaining_action_starts", _remaining(
            self.remaining_action_starts, "remaining_action_starts"
        ))
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")


# 乱世奸雄：持有者造成伤害后，治疗本状态的施加者（主将）。
# 治疗口径与倒戈一致：实际扣兵（或伤害分担计划）为基准，金额向上取整。
JIAN_XIONG_STATE_ID = "jian_xiong"

# v5.35（装备特技荣光）：持有者受到谋略伤害时按参数 chance 免疫此次伤害。
# 与规避同待遇：必中 / 无来源 / no_evasion 阶段不掷点；概率参数由框架
# （arena_strategy_immunity）在施加时冻结进 runtime_params.chance。
ARENA_STRATEGY_IMMUNITY_STATE_ID = "arena_strategy_immunity"

# v5.35（契约 C4，长虑）：持有者造成的奇谋（谋略会心）伤害倍率按
# (1 + Σ rate) 相对放大（基础 +100% 与各实例 bonus 之后统一相乘）。
ARENA_STRATEGEM_DAMAGE_UP_STATE_ID = "arena_strategem_damage_up"


@dataclass(frozen=True, slots=True)
class JianXiongStateParams(StateRuntimeParams):
    ratio: ExactRatio = ExactRatio(0, 1)

    def __post_init__(self) -> None:
        _ratio01(self.ratio, "ratio")


@dataclass(frozen=True, slots=True)
class AlertStateParams(StateRuntimeParams):
    remaining_uses: int = 1
    # 警戒减免幅度：该次伤害降低的比例（受智力影响，施加时冻结缩放）。
    # 注意这是幅度（rate 类）不是概率——警戒本体无触发判定。
    reduction_rate: ExactRatio = ExactRatio(0, 1)
    # Legacy serialized compatibility only. Runtime authority derives the trigger
    # threshold from holder.max_troops * 6% and ignores this field for admission.
    threshold: int = 600
    remaining_action_starts: int | None = None
    is_suppressed: bool = False
    source_dependent: bool = False
    provider_key: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.remaining_uses, bool) or not isinstance(self.remaining_uses, int):
            raise TypeError("remaining_uses must be an int")
        if self.remaining_uses < 0:
            raise ValueError("remaining_uses cannot be negative")
        _ratio01(self.reduction_rate, "reduction_rate")
        if isinstance(self.threshold, bool) or not isinstance(self.threshold, int):
            raise TypeError("threshold must be an int")
        if self.threshold < 0:
            raise ValueError("threshold cannot be negative")
        object.__setattr__(self, "remaining_action_starts", _remaining(
            self.remaining_action_starts, "remaining_action_starts"
        ))
        _flag(self.is_suppressed, "is_suppressed")
        _flag(self.source_dependent, "source_dependent")
        if self.provider_key is not None and (
            not isinstance(self.provider_key, str) or not self.provider_key.strip()
        ):
            raise ValueError("provider_key cannot be empty when provided")

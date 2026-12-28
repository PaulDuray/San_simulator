# -*- coding:utf-8 -*-
"""custom_skills - 把 JSON 中的自定义战法声明翻译成引擎的 SkillDefinition。"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.enums import BattlePhase, DamageType  # noqa: E402
from sgs_v2.battle_core.effects import ApplyStateEffect  # noqa: E402
from sgs_v2.battle_core.gang_yi_integration import (  # noqa: E402
    GANG_YI_STATE_ID,
    GangYiStateParams,
)
from .jin_nang import JIN_NANG_STATE_ID, JinNangStateParams  # noqa: E402
from sgs_v2.battle_core.skill_definition import (  # noqa: E402
    ApplyStateSkillEffectSpec,
    DamageSkillEffectSpec,
    PreparationMode,
    RecoverySkillEffectSpec,
    SkillDefinition,
    SkillTargetMode,
    SkillType,
)
from sgs_v2.battle_core.skill_runtime import SkillSlot  # noqa: E402
from .action_specs import GroupActionSpec  # noqa: E402
from sgs_v2.battle_core.stage9_state_params import (  # noqa: E402
    ChainStateParams,
    CleaveStateParams,
    ComboStateParams,
    CounterStateParams,
    DamageShareStateParams,
    GuardStateParams,
    TauntStateParams,
)
from sgs_v2.battle_core.stage10_state_params import (  # noqa: E402
    ContinuousDamageStateParams,
    FirstAidStateParams,
    PreparedStateParams,
    RecoveryModelKind,
    RecoveryPotencyContext,
    RecuperationStateParams,
)
from sgs_v2.battle_core.stage11_state_params import (  # noqa: E402
    AlertStateParams,
    CriticalStateParams,
    DamageReductionPierceStateParams,
    DisarmStateParams,
    EvasionStateParams,
    JIAN_XIONG_STATE_ID,
    JianXiongStateParams,
    LifeStealStateParams,
    ResistanceStateParams,
    Stage11TimedFlagParams,
    StunStateParams,
    WeaknessStateParams,
)
from sgs_v2.battle_core.stage9_integerization import ExactRatio  # noqa: E402
from sgs_v2.battle_core.state_modifiers import (  # noqa: E402
    ATTRIBUTE_BONUS_STATE_ID,
    AttributeBonusParams,
    BoundedAttributeBonusParams,
)
from sgs_v2.battle_core.received_recovery_modifier import (  # noqa: E402
    SOURCE_RECOVERY_BONUS_STATE_ID,
    ReceivedRecoveryBonusParams,
)


def _exact_ratio_from_float(value: float) -> ExactRatio:
    from fractions import Fraction

    fraction = Fraction(value).limit_denominator(1000000)
    return ExactRatio(fraction.numerator, fraction.denominator)
from sgs_v2.battle_core.state_generation import (  # noqa: E402
    PersistentLifecycleWindow,
)
from sgs_v2.battle_core.state_runtime_params import (  # noqa: E402
    ChengTianGuardStateParams,
    EmptyStateRuntimeParams,
)

from .action_specs import BonusSpec  # noqa: E402
from .config import (  # noqa: E402
    STATE_EFFECT_CHANCE_FIELDS,
    AttributeScaling,
    CleanseSpec,
    DispelSpec,
    SkillSpec,
    StateSpec,
)
from .special_states import (  # noqa: E402
    DEFENSE_PIERCE_RATE_STATE_ID,
    HEAL_TRANSFER_STATE_ID,
    IMMUNITY_STATE_ID,
    MING_CE_STATE_ID,
    DefensePierceRateParams,
    FearStateParams,
    HealTransferStateParams,
    ImmunityStateParams,
    MingCeStateParams,
    build_special_state_params,
    get_special_state_def,
)
from .targeting import (  # noqa: E402
    ArenaTargetSpec,
    engine_mode_name_for,
    parse_arena_target,
)
from .activation_rules import (  # noqa: E402
    ARENA_ACTIVATION_DOWN_STATE_ID,
    ARENA_ACTIVATION_STATE_IDS,
    ARENA_ACTIVATION_UP_STATE_ID,
    ArenaActivationRateParams,
)
from .damage_rules import (  # noqa: E402
    ARENA_FLAT_REDUCTION_STATE_ID,
    ARENA_INCREASE_STATE_IDS,
    ARENA_MODIFIER_STATE_IDS,
    ARENA_REDUCTION_STATE_IDS,
    ARENA_STRATEGEM_DAMAGE_UP_STATE_ID,
    ARENA_STRATEGY_IMMUNITY_STATE_ID,
    ArenaModifierParams,
    EscortStateParams,
    FlatReductionParams,
    StrategemDamageUpParams,
    StrategyImmunityParams,
)


class CustomSkillError(ValueError):
    """自定义战法声明无法转换成引擎定义时抛出。"""


# 与引擎官方状态目录的 runtime_params_type 保持一致。
_STATE_PARAM_FACTORIES = {
    "combo": ComboStateParams,
    "evasion": EvasionStateParams,
    "barrier": ResistanceStateParams,
    "counterattack": CounterStateParams,
    "first_strike": Stage11TimedFlagParams,
    "ambush": Stage11TimedFlagParams,
    "sure_hit": Stage11TimedFlagParams,
    "defense_pierce": Stage11TimedFlagParams,
    DEFENSE_PIERCE_RATE_STATE_ID: DefensePierceRateParams,
    "weapon_lifesteal": LifeStealStateParams,
    "strategy_lifesteal": LifeStealStateParams,
    JIAN_XIONG_STATE_ID: JianXiongStateParams,
    "vigilance": AlertStateParams,
    "cheng_tian_guard": ChengTianGuardStateParams,
    "silence": EmptyStateRuntimeParams,
    "disarm": DisarmStateParams,
    "confusion": EmptyStateRuntimeParams,
    "weakness": Stage11TimedFlagParams,
    "healing_ban": Stage11TimedFlagParams,
    "taunt": TauntStateParams,
    "stun": StunStateParams,
    "critical": CriticalStateParams,
    "strategy_critical": CriticalStateParams,
    "damage_reduction_pierce": DamageReductionPierceStateParams,
    "first_aid": FirstAidStateParams,
    "recuperation": RecuperationStateParams,
    "insight": EmptyStateRuntimeParams,
    "equipment_disable": EmptyStateRuntimeParams,
    "capture": EmptyStateRuntimeParams,
    "false_report": EmptyStateRuntimeParams,
    "provoke": EmptyStateRuntimeParams,
    "intimidation": EmptyStateRuntimeParams,
}

# 这些状态的参数必须携带真实对象引用或比例，JSON 入口暂不开放。
# （cleave 群攻 / damage_share 伤害分担已于 2026-11-24 开放 JSON 入口。）
_UNSUPPORTED_STATE_PARAMS = {
    "damage_split": "DistributionStateParams(ratio)",
}

# 持续伤害状态必须提供冻结的连续伤害参数与生命周期窗口。
CONTINUOUS_DAMAGE_STATES = frozenset(
    {"burn", "flood", "poison", "rout", "sandstorm", "rebellion"}
)

# effect_chance → 状态类（参数名见 config.STATE_EFFECT_CHANCE_FIELDS）。
_EFFECT_CHANCE_PARAM_CLASSES = {
    "disarm": DisarmStateParams,
    "evasion": EvasionStateParams,
    "first_aid": FirstAidStateParams,
    "recuperation": RecuperationStateParams,
    "critical": CriticalStateParams,
    "strategy_critical": CriticalStateParams,
    "cheng_tian_guard": ChengTianGuardStateParams,
    "fear": FearStateParams,
    # v5.35（荣光）：effect_chance 冻结进免疫几率参数（逐次掷骰，非施加概率）。
    ARENA_STRATEGY_IMMUNITY_STATE_ID: StrategyImmunityParams,
}


def _effect_chance_params(
    state_id: str, effect_chance: float, skill_id: str
):
    if not 0.0 <= effect_chance <= 1.0:
        raise CustomSkillError(
            f"战法 {skill_id} 的状态 {state_id} 的 effect_chance 必须在 [0, 1] 内"
        )
    param_class = _EFFECT_CHANCE_PARAM_CLASSES.get(state_id)
    if param_class is None:
        raise CustomSkillError(
            f"战法 {skill_id} 的状态 {state_id} 不支持 effect_chance；"
            f"支持：{' / '.join(sorted(_EFFECT_CHANCE_PARAM_CLASSES))}"
        )
    field_name = STATE_EFFECT_CHANCE_FIELDS[state_id]
    return param_class(**{field_name: effect_chance})


# effect_chance 已由专属参数分支冻结进原生参数的状态（刚毅 / 明策；
# 不在 _EFFECT_CHANCE_PARAM_CLASSES 里，但 _state_params 有专属分支）。
_DEDICATED_EFFECT_CHANCE_STATES = frozenset({"gang_yi", "ming_ce"})


def effect_chance_in_params(state_id: str) -> bool:
    """该状态的生效概率是否已冻结进原生参数。

    True 表示判定由状态自身完成，框架的状态生效闸门不得再判一次
    （否则重复掷骰）。
    """

    return (
        state_id in _EFFECT_CHANCE_PARAM_CLASSES
        or state_id in _DEDICATED_EFFECT_CHANCE_STATES
    )


def _first_aid_model_kind(spec: StateSpec, skill_id: str) -> RecoveryModelKind:
    raw = spec.recovery_model
    if raw is None:
        return RecoveryModelKind.TREATMENT_AMOUNT
    normalized = raw.strip().upper()
    if normalized in ("TREATMENT", "TREATMENT_AMOUNT", "FORMULA"):
        return RecoveryModelKind.TREATMENT_AMOUNT
    if normalized in ("DAMAGE_RATIO", "TRIGGER_DAMAGE_RATIO"):
        return RecoveryModelKind.TRIGGER_DAMAGE_RATIO
    raise CustomSkillError(
        f"战法 {skill_id} 的急救 recovery_model 非法：{raw}"
        "（必须是 TREATMENT / DAMAGE_RATIO）"
    )


def _state_params(spec: StateSpec, skill_id: str, attribute_values: dict | None = None):
    state_id = spec.state_id
    if spec.effect_chance is not None and not 0.0 <= spec.effect_chance <= 1.0:
        raise CustomSkillError(
            f"战法 {skill_id} 的状态 {state_id} 的 effect_chance 必须在 [0, 1] 内"
        )
    # 承天守护（v4.60）：判定概率由 effect_chance（可带 effect_chance_scaling
    # 缩放冻结）携带进状态参数；缺省 0.35 与旧引擎常量一致。
    if state_id == "cheng_tian_guard":
        chance = 0.35 if spec.effect_chance is None else float(spec.effect_chance)
        return ChengTianGuardStateParams(chance=chance)
    # 恐惧（v4.92）：effect_chance = 生效概率（冻结进参数，逐次掷骰；
    # 必须显式提供——衰减由威震华夏的 conditional 分支各给不同值）。
    if state_id == "fear":
        if spec.effect_chance is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 fear 时必须提供 effect_chance"
                "（生效概率，例如 1.0；梦·威震华夏按施放次数分支衰减）"
            )
        return FearStateParams(probability=float(spec.effect_chance))
    # 通用特殊状态：效果列表以定义为准，动作 rate（施加时已冻结）覆盖幅度。
    special_def = get_special_state_def(state_id)
    if special_def is not None:
        return build_special_state_params(
            special_def,
            rate=spec.rate,
            rate_kind=spec.rate_kind,
            transfer_target_ids=spec.transfer_targets_resolved or None,
            attribute_values=attribute_values,
        )
    if state_id == IMMUNITY_STATE_ID:
        if not spec.immune_state:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 immunity 时必须提供 immune_state"
                "（\"silence,disarm\" / 数组 / 单值）"
            )
        return ImmunityStateParams(immune_states=tuple(spec.immune_state))
    if state_id == HEAL_TRANSFER_STATE_ID:
        if spec.rate is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 heal_transfer 时必须提供 rate"
                "（转移比例，例如 0.26）"
            )
        # transfer_target 在 parse 期强校验；目标 ID 由执行期解析冻结
        # （apply_states 定义期构建时解析结果为空，执行期经 _execute_state
        # 重建参数）。
        return HealTransferStateParams(
            transfer_rate=float(spec.rate),
            transfer_targets=tuple(spec.transfer_targets_resolved),
        )
    if state_id == "runtime_received_recovery_bonus":
        if spec.rate is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 runtime_received_recovery_bonus 时"
                "必须提供 rate（受到治疗提升幅度，例如 0.16）"
            )
        return ReceivedRecoveryBonusParams(
            _exact_ratio_from_float(float(spec.rate))
        )
    # v5.35（装备特技扶危）：施疗侧恢复提升（治疗来源身上的状态）。
    if state_id == SOURCE_RECOVERY_BONUS_STATE_ID:
        if spec.rate is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {SOURCE_RECOVERY_BONUS_STATE_ID} 时"
                "必须提供 rate（造成的恢复效果提升幅度，例如 0.06）"
            )
        return ReceivedRecoveryBonusParams(
            _exact_ratio_from_float(float(spec.rate))
        )
    # v5.35（装备特技祝福）：受到普通攻击伤害减少固定点数。
    if state_id == ARENA_FLAT_REDUCTION_STATE_ID:
        if spec.amount is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {ARENA_FLAT_REDUCTION_STATE_ID} 时"
                "必须提供 amount（固定减伤点数，例如 10）"
            )
        return FlatReductionParams(amount=float(spec.amount))
    # v5.35（装备特技荣光）：受到谋略伤害时的免疫几率（effect_chance 冻结
    # 进参数，缺省 0.04；逐次掷骰、必中压制——见引擎 resolve_hit）。
    if state_id == ARENA_STRATEGY_IMMUNITY_STATE_ID:
        chance = 0.04 if spec.effect_chance is None else float(spec.effect_chance)
        return StrategyImmunityParams(chance=chance)
    # v5.35（契约 C4，长虑）：奇谋伤害提高（相对加成，乘在奇谋会心倍率上）。
    if state_id == ARENA_STRATEGEM_DAMAGE_UP_STATE_ID:
        if spec.rate is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {ARENA_STRATEGEM_DAMAGE_UP_STATE_ID} 时"
                "必须提供 rate（相对加成，例如 0.10 = 奇谋会心伤害 ×1.10）"
            )
        return StrategemDamageUpParams(rate=float(spec.rate))
    if state_id == GANG_YI_STATE_ID:
        if spec.effect_chance is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 gang_yi 时必须提供 effect_chance"
                "（0.35 = 35% 拦截/净化概率；原 rate 键已改名）"
            )
        return GangYiStateParams(float(spec.effect_chance))
    if state_id == JIN_NANG_STATE_ID:
        if spec.trigger_chance_odd is None or spec.trigger_chance_even is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 jin_nang 时必须提供 "
                "trigger_chance_odd 与 trigger_chance_even"
            )
        return JinNangStateParams(
            odd_chance=float(spec.trigger_chance_odd),
            even_chance=float(spec.trigger_chance_even),
            activation_chance_increasement=float(spec.activation_chance_increasement or 1.0),
            skip_prepare_chance=float(
                spec.skip_prepare_chance
                if spec.skip_prepare_chance is not None
                else 0.35
            ),
            commander_skip_prepare_chance=float(
                spec.commander_skip_prepare_chance
                if spec.commander_skip_prepare_chance is not None
                else 1.0
            ),
            heal_coefficient=(
                float(spec.heal_coefficient) if spec.heal_coefficient is not None else None
            ),
            heal_attribute=spec.heal_attribute or "INTELLIGENCE",
            source_intelligence=float(spec.source_intelligence or 0.0),
        )
    if state_id in ARENA_ACTIVATION_STATE_IDS:
        if spec.rate is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时必须提供 rate"
                "（正数幅度，例如 0.1 = 10 个百分点）"
            )
        if state_id == ARENA_ACTIVATION_UP_STATE_ID and spec.rate < 0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时 rate 必须 >= 0："
                "发动率方向由 state_id 决定"
            )
        if state_id == ARENA_ACTIVATION_DOWN_STATE_ID and not 0 <= spec.rate <= 1:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时 rate 必须在 [0, 1] 内"
            )
        try:
            raw_type = spec.skill_type.upper() if spec.skill_type else None
            skill_type = (
                None if raw_type in (None, "ALL") else SkillType[raw_type]
            )
        except KeyError as exc:
            raise CustomSkillError(
                f"战法 {skill_id} 的 skill_type 非法：{spec.skill_type}"
            ) from exc
        skill_slot = None
        if spec.skill_slot is not None:
            try:
                skill_slot = SkillSlot[spec.skill_slot.upper()]
            except KeyError as exc:
                raise CustomSkillError(
                    f"战法 {skill_id} 的 skill_slot 非法：{spec.skill_slot}"
                ) from exc
        return ArenaActivationRateParams(
            spec.rate,
            skill_type=skill_type,
            skill_slot=skill_slot,
            skip_prepare_chance=spec.skip_prepare_chance,
            # v5.35（玉玺）：准备战法另一档幅度 + 每回合线性衰减。
            prepared_rate=spec.prepared_rate,
            round_decay=float(spec.round_decay or 0.0),
            prepared_only=getattr(spec, "prepared_only", False),
        )
    if state_id in ARENA_MODIFIER_STATE_IDS:
        if spec.rate is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时必须提供 rate"
                "（正数幅度，例如 0.2）"
            )
        if state_id in ARENA_INCREASE_STATE_IDS and spec.rate < 0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时 rate 必须 >= 0："
                "增减方向由 state_id 决定"
            )
        if state_id in ARENA_REDUCTION_STATE_IDS and not 0 <= spec.rate < 1:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时 rate 必须在 [0, 1) 内"
            )
        damage_type = (
            DamageType[spec.damage_type]
            if spec.damage_type is not None
            else None
        )
        try:
            skill_types = tuple(
                SkillType[str(getattr(item, "value", item)).upper()]
                for item in getattr(spec, "skill_types", ()) or ()
            )
        except KeyError as exc:
            raise CustomSkillError(
                f"战法 {skill_id} 的 skill_types 非法："
                f"{tuple(getattr(spec, 'skill_types', ()) or ())}"
            ) from exc
        return ArenaModifierParams(
            spec.rate,
            damage_type=damage_type,
            requirement=spec.requirement,
            skill_types=skill_types,
            round_decay=(
                float(getattr(spec, "round_decay", 0.0) or 0.0)
            ),
            consume_on_hit=bool(getattr(spec, "consume_on_hit", False)),
            stack_group=getattr(spec, "stack_group", None),
        )
    if state_id in CONTINUOUS_DAMAGE_STATES:
        if spec.continuous_damage_coefficient is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加持续伤害状态 {state_id} 时，"
                "必须提供 continuous_damage_coefficient"
            )
        last_round = spec.expires_round or 3
        payload = ContinuousDamageStateParams(
            lifecycle_window=PersistentLifecycleWindow(
                BattlePhase.PRE_BATTLE.value, 0, 1, last_round
            )
        )
        if spec.prepared:
            # 预备形态：战前施加 “X（预备）”，convert_round 回合行动开始
            # 时转换为正式状态 X 并继承冻结参数。
            return PreparedStateParams(
                target_state_id=state_id,
                convert_round=spec.convert_round or 1,
                payload_params=payload,
                payload_coefficient=spec.continuous_damage_coefficient,
                payload_duration_rounds=last_round,
            )
        return payload
    if state_id in _UNSUPPORTED_STATE_PARAMS:
        raise CustomSkillError(
            f"战法 {skill_id} 施加状态 {state_id} 需要 "
            f"{_UNSUPPORTED_STATE_PARAMS[state_id]} 形式的参数，"
            "当前 JSON 配置暂不支持该状态"
        )
    if state_id == "vigilance":
        rate = 0.0 if spec.rate is None else float(spec.rate)
        if not 0.0 <= rate <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 vigilance 时 rate 必须在 [0, 1] 内"
                "（警戒为减免幅度：使该次伤害降低 rate，受智力影响）"
            )
        return AlertStateParams(
            remaining_uses=spec.uses or 1,
            reduction_rate=ExactRatio.from_text(str(rate)),
        )
    if state_id in ("weapon_lifesteal", "strategy_lifesteal"):
        rate = 0.0 if spec.rate is None else float(spec.rate)
        if not 0.0 <= rate <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时 rate 必须在 [0, 1] 内"
            )
        return LifeStealStateParams(ratio=ExactRatio.from_text(str(rate)))
    if state_id == "first_aid":
        if spec.heal_coefficient is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加急救时必须提供 heal_coefficient"
                "（治疗公式的回复系数，或伤害比例模型的比例）"
            )
        probability = 1.0 if spec.effect_chance is None else float(spec.effect_chance)
        heal_coefficient = float(spec.heal_coefficient)
        if heal_coefficient < 0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加急救时 heal_coefficient 必须 >= 0"
            )
        model_kind = _first_aid_model_kind(spec, skill_id)
        if model_kind is RecoveryModelKind.TRIGGER_DAMAGE_RATIO:
            potency = RecoveryPotencyContext(ratio=heal_coefficient)
        else:
            potency = RecoveryPotencyContext(heal_coefficient=heal_coefficient)
        return FirstAidStateParams(
            probability=probability,
            recovery_model_kind=model_kind,
            treatment_attribute=spec.attribute,
            recovery_potency_context=potency,
        )
    if state_id == "recuperation":
        if spec.heal_coefficient is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加休整时必须提供 heal_coefficient"
                "（治疗公式的回复系数）"
            )
        heal_coefficient = float(spec.heal_coefficient)
        if heal_coefficient < 0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加休整时 heal_coefficient 必须 >= 0"
            )
        model_kind = _first_aid_model_kind(spec, skill_id)
        if model_kind is RecoveryModelKind.TRIGGER_DAMAGE_RATIO:
            raise CustomSkillError(
                f"战法 {skill_id} 的休整不支持 DAMAGE_RATIO；"
                "休整只使用治疗公式"
            )
        probability = 1.0 if spec.effect_chance is None else float(spec.effect_chance)
        params = RecuperationStateParams(
            probability=probability,
            recovery_model_kind=RecoveryModelKind.TREATMENT_AMOUNT,
            treatment_attribute=spec.attribute,
            recovery_potency_context=RecoveryPotencyContext(
                heal_coefficient=heal_coefficient
            ),
        )
        if spec.prepared:
            # 预备形态：战前施加“休整（预备）”，convert_round 回合行动开始
            # 时转换为正式休整并继承战前冻结的治疗参数。
            return PreparedStateParams(
                target_state_id=state_id,
                convert_round=spec.convert_round or 1,
                payload_params=params,
                payload_duration_rounds=spec.expires_round or 3,
            )
        return params
    if state_id == MING_CE_STATE_ID:
        if spec.effect_chance is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {MING_CE_STATE_ID} 时必须提供 effect_chance"
                "（明策触发概率）"
            )
        return MingCeStateParams(probability=float(spec.effect_chance))
    if state_id == "chain_link":
        # 本地口径（2026-11-14）：铁索连环。
        # rate = 反馈比例（最终伤害 × ratio），heal_ratio = 治疗比例
        # （Σ反馈最终伤害 × heal_ratio 回兵）；比例的智力缩放因子经
        # rate_scaling / heal_ratio_scaling 在施加时冻结（v4.71 起专用键，
        # 此前误借 output_scaling / effect_chance_scaling——scaling.py 与
        # action_executor JSON 路径各冻结一次）。
        rate = 0.15 if spec.rate is None else float(spec.rate)
        if not 0.0 <= rate <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 chain_link 时 rate 必须在 [0, 1] 内"
            )
        params_kwargs = {
            "ratio": ExactRatio.from_text(str(rate)),
        }
        if spec.heal_ratio is not None:
            heal_ratio = float(spec.heal_ratio)
            if not 0.0 <= heal_ratio <= 1.0:
                raise CustomSkillError(
                    f"战法 {skill_id} 施加 chain_link 时 heal_ratio"
                    "（治疗比例）必须在 [0, 1] 内"
                )
            params_kwargs["heal_ratio"] = ExactRatio.from_text(str(heal_ratio))
        return ChainStateParams(**params_kwargs)
    if state_id == "damage_share":
        # 本地口径（2026-11-24）：伤害分担是最终减伤序列里的一条——目标受到
        # 伤害时，走到本条目按当前伤害值拆出 rate 给分担者，由分担者按非伤害
        # 扣兵结算（不吃增减伤）。sharer_id 用 "__applier__" 哨兵：分担者 =
        # 施加该状态的单位（“a 的被动为 b 分担伤害”：a 施加、a 分担）。
        # rate = 分担比例。
        if spec.rate is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 damage_share 时必须提供 rate（分担比例，0-1）"
            )
        rate = float(spec.rate)
        if not 0.0 < rate <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 damage_share 时 rate 必须在 (0, 1] 内"
            )
        # v4.96（肉身铁壁）：承担的兵刃伤害额外降低（施加时已由
        # ActionExecutor 按施加者属性冻结进 spec.share_weapon_reduction）。
        weapon_reduction = getattr(spec, "share_weapon_reduction", None)
        # v5.35（闭月）：share_sharer_target 解析出的分担者 unit_id
        # （施加时由 ActionExecutor 冻结进 spec.share_sharer_id）；
        # 缺省仍为 "__applier__" 哨兵（施加者分担）。
        sharer_id = getattr(spec, "share_sharer_id", None) or "__applier__"
        return DamageShareStateParams(
            sharer_id=sharer_id,
            ratio=_exact_ratio_from_float(rate),
            weapon_share_reduction=(
                _exact_ratio_from_float(float(weapon_reduction))
                if weapon_reduction is not None
                else None
            ),
        )
    if state_id == "escort":
        # v5.09（舍身卫主）：护卫——伤害目标转移给护卫来源。v5.14（用户
        # 口径）：转移在伤害流程入口、「造成/受到伤害前」之前完成——原目标
        # 不掷规避、不触发伤害前，整段流程（伤害前 → 免伤 → 会心 → 规避 →
        # 抵御 → 结算）只对护卫来源走一遍，单跳不再嵌套。protector_id 用
        # "__applier__" 哨兵，重定向器从状态实例的 source_id（施加者）解析
        # （镜像 guard）。redirect_damage_types = 转移的伤害类型范围（缺省
        # 全部）。
        scoped_types = getattr(spec, "redirect_damage_types", None)
        return EscortStateParams(
            protector_id="__applier__",
            redirect_damage_types=(
                tuple(DamageType(item) for item in scoped_types)
                if scoped_types
                else None
            ),
        )
    if state_id == "cleave":
        # 群攻（2026-11-24 开放 JSON 入口，象兵“获得 50% 群攻”口径）：
        # 普通攻击主伤害结算后，对主目标同队的其他单位追加 rate 倍派生伤害。
        rate = 0.0 if spec.rate is None else float(spec.rate)
        if not 0.0 <= rate <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 cleave 时 rate 必须在 [0, 1] 内"
            )
        return CleaveStateParams(ratio=_exact_ratio_from_float(rate))
    if state_id == "guard":
        # 本地口径（2026-11-14）：援护。protector_id 用 "__applier__" 哨兵，
        # 引擎重定向判定时从状态实例的 source_id（施加者）解析。
        # 援护本体必定触发（无施加概率）；dispel_chance = 被援护转移的普攻
        # 上"移除攻击者增益"的概率（output_scaling 冻结智力因子为 dispel_factor）。
        chance = (
            0.55 if spec.dispel_chance is None else float(spec.dispel_chance)
        )
        if not 0.0 <= chance <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 guard 时 dispel_chance 必须在 [0, 1] 内"
                "（净化攻击者增益的概率；原 rate / effect_chance 键已改名）"
            )
        return GuardStateParams(
            protector_id="__applier__",
            dispel_chance=chance,
        )
    if state_id in ("critical", "strategy_critical"):
        # 会心 / 奇谋（2026-11-25 口径）：effect_chance = 触发概率（引擎
        # chance，缺省 100%）；rate = 会心伤害**加成增量**（引擎 bonus，
        # 叠在基础 +100% 之上、缺省 0）——锦帆百翎"提高 30% 会心伤害"即
        # rate: 0.3。（2026-11-24 曾把"提高友军 6% 会心概率"误写成 rate，
        # rate 不被消费导致 100% 触发，当时改为报错；现在 rate 有明确语义。）
        chance = 1.0 if spec.effect_chance is None else float(spec.effect_chance)
        if not 0.0 <= chance <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时 effect_chance 必须在 [0, 1] 内"
            )
        bonus = 0.0 if spec.rate is None else float(spec.rate)
        if bonus < 0.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时 rate（会心伤害加成）必须 >= 0"
            )
        # v5.35（玉玺）：round_decay = 会心/奇谋几率每回合线性衰减比例
        # （config 解析时已限定只有 critical / strategy_critical / arena_*
        # 可写；衰减按状态实例的获得回合在引擎判定时实时计算）。
        return CriticalStateParams(
            chance=chance,
            bonus=bonus,
            round_decay=float(spec.round_decay or 0.0),
        )
    if spec.effect_chance is not None and state_id in _EFFECT_CHANCE_PARAM_CLASSES:
        params = _effect_chance_params(state_id, spec.effect_chance, skill_id)
        if state_id == "evasion" and getattr(spec, "consume_on_hit", False):
            # v5.10（垒实迎击）：一次性规避——掷点后（无论成败）必定消耗。
            params = replace(params, consume_on_hit=True)
        return params
    if state_id == "damage_reduction_pierce":
        rate = 0.0 if spec.rate is None else float(spec.rate)
        return DamageReductionPierceStateParams(rate=rate)
    if state_id == DEFENSE_PIERCE_RATE_STATE_ID:
        rate = 0.0 if spec.rate is None else float(spec.rate)
        if not 0.0 <= rate <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 {state_id} 时 rate 必须在 [0, 1] 内"
            )
        return DefensePierceRateParams(rate=rate)
    if state_id == JIAN_XIONG_STATE_ID:
        if spec.rate is None:
            raise CustomSkillError(
                f"战法 {skill_id} 施加奸雄时必须提供 rate（治疗比例，0-1）"
            )
        rate = float(spec.rate)
        if not 0.0 <= rate <= 1.0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加奸雄时 rate 必须在 [0, 1] 内"
            )
        return JianXiongStateParams(ratio=ExactRatio.from_text(str(rate)))
    if state_id == "counterattack":
        # 反击（v5.35 灼裂，JSON 写法壳）：rate = 反击伤害率（引擎
        # CounterStateParams.damage_rate，缺省 1.0 = 100%）；max_triggers =
        # 最多生效次数——引擎 CounterSystem 每次反击实际造成伤害后扣 1、
        # 扣尽移除状态（缺省 None = 不限次数，既有行为不变）。
        # 与 uses（框架账本消费集）不同通道，不走 state_uses。
        rate = 1.0 if spec.rate is None else float(spec.rate)
        if rate < 0:
            raise CustomSkillError(
                f"战法 {skill_id} 施加 counterattack 时 rate（反击伤害率）必须 >= 0"
            )
        params = CounterStateParams(damage_rate=_exact_ratio_from_float(rate))
        if spec.max_triggers is not None:
            params = replace(params, max_triggers=int(spec.max_triggers))
        return params
    factory = _STATE_PARAM_FACTORIES.get(state_id)
    if factory is not None:
        params = factory()
        if state_id == "barrier" and spec.uses is not None:
            # v4.80：抵御的剩余次数（描述“获得 N 次抵御”）——此前 uses 只被
            # 警戒读取，枪舞如风的“2 次抵御”一直按 1 次结算。
            params = replace(params, remaining_uses=int(spec.uses))
        if state_id == "evasion" and getattr(spec, "consume_on_hit", False):
            # v5.10（垒实迎击）：一次性规避——掷点后（无论成败）必定消耗。
            params = replace(params, consume_on_hit=True)
        if state_id == "disarm" and getattr(
            spec, "block_probability", None
        ) is not None:
            # v4.96（高橹连营）：缴械拦截概率——每次尝试普攻时掷
            #（“每回合有75%概率无法普通攻击”）；缺省 1.0 = 恒中。
            params = replace(
                params,
                block_probability=float(spec.block_probability),
            )
        if state_id == "weakness" and getattr(
            spec, "block_probability", None
        ) is not None:
            # v5.39（P2）：虚弱失手概率——持有者造成伤害时按概率归零
            #（掷骰在伤害管线虚弱分支 damage_system；0.3 = 五兵之烈
            # “30%概率无法造成伤害”）。缺省（未写键）仍构造
            # Stage11TimedFlagParams，事件载荷与旧版逐字节一致。
            params = WeaknessStateParams(
                block_probability=float(spec.block_probability)
            )
        return params
    return EmptyStateRuntimeParams()


def _default_target_name(skill_type: SkillType) -> str:
    if skill_type in (SkillType.ACTIVE, SkillType.ASSAULT):
        return "SINGLE_RANDOM_ENEMY"
    if skill_type in (SkillType.TROOP, SkillType.FORMATION):
        return "FIXED_ALL_TEAM"
    return "SELF"


# 突击战法顶层目标策略（SkillPlan.assault_target）。
ASSAULT_TARGET_INHERIT = "INHERIT"
ASSAULT_TARGET_RANDOM = "RANDOM"
ASSAULT_TARGET_SPEC = "SPEC"
# v4.69：敌军全体（FIXED_ALL_ENEMIES / ALL_SINGLE_ENEMY），resolver 自行选全体存活敌军。
ASSAULT_TARGET_ALL = "ALL"


def _assault_target_policy(
    skill_type: SkillType, base_target_name: str | None, skill_id: str
) -> str:
    """突击战法（ASSAULT）的顶层目标策略（v4.67，用户口径）。

    突击战法的目标缺省是**触发本次突击的普攻目标**；只有战法描述明确
    随机选取 / 指定目标时才在顶层 ``target`` 写出来：

    - 未写 → ``INHERIT``（引擎定义仍用 ``SINGLE_RANDOM_ENEMY`` 作单体占位，
      实际目标由调度器绑定为普攻目标）；
    - ``SINGLE_RANDOM_ENEMY`` → ``RANDOM``（效果段随机选取敌军单体）；
    - 其它框架单体目标（如 ``SINGLE_ENEMY_COMMANDER``）→ ``SPEC``；
    - ``FIXED_ALL_ENEMIES``（含别名 ``ALL_SINGLE_ENEMY``）→ ``ALL``（v4.69，
      对敌军全体；一骑当千口径）。

    友军 / 我军群体、动作层专用目标写在顶层无法由 resolver 解析，直接报错。
    """

    if skill_type is not SkillType.ASSAULT:
        return ASSAULT_TARGET_INHERIT
    if base_target_name is None:
        return ASSAULT_TARGET_INHERIT
    binding = _resolve_target_binding(base_target_name, skill_id)
    if binding.engine_mode is SkillTargetMode.FIXED_ALL_ENEMIES:
        return ASSAULT_TARGET_ALL
    if binding.engine_mode is not SkillTargetMode.SINGLE_RANDOM_ENEMY:
        raise CustomSkillError(
            f"战法 {skill_id} 是突击战法，顶层 target 只支持敌军单体或敌军全体"
            f"（不写 = 普攻目标；随机单体写 SINGLE_RANDOM_ENEMY；"
            f"指定单体如 SINGLE_ENEMY_COMMANDER；全体写 FIXED_ALL_ENEMIES）："
            f"{base_target_name}"
        )
    if binding.arena_spec is not None:
        return ASSAULT_TARGET_SPEC
    if base_target_name != "SINGLE_RANDOM_ENEMY":
        raise CustomSkillError(
            f"战法 {skill_id} 是突击战法，顶层 target 不支持 "
            f"{base_target_name}；该目标请写在 actions 的动作上"
        )
    return ASSAULT_TARGET_RANDOM


@dataclass(frozen=True, slots=True)
class TargetBinding:
    """一次目标声明解析后的引擎占位模式 + 框架扩展描述。"""

    engine_mode: SkillTargetMode
    arena_spec: ArenaTargetSpec | None = None


def _resolve_target_binding(
    name: str, skill_id: str, label: str = "目标模式"
) -> TargetBinding:
    try:
        engine_name = engine_mode_name_for(name)
        engine_mode = SkillTargetMode[engine_name]
    except (KeyError, ValueError) as exc:
        raise CustomSkillError(
            f"战法 {skill_id} 的{label}非法：{name}"
        ) from exc
    return TargetBinding(
        engine_mode=engine_mode,
        arena_spec=parse_arena_target(name),
    )


def _resolve_target_mode(
    name: str, skill_id: str, label: str = "目标模式"
) -> SkillTargetMode:
    return _resolve_target_binding(name, skill_id, label).engine_mode


def _iter_entries(damages, states, recoveries, order):
    """按声明顺序迭代 (kind, payload)。"""

    if not order:
        for damage in damages:
            yield "damage", damage
        for state in states:
            yield "state", state
        for recovery in recoveries:
            yield "recovery", recovery
        return

    for ref in order:
        if ref.kind == "damage":
            yield "damage", damages[ref.index]
        elif ref.kind == "state":
            yield "state", states[ref.index]
        elif ref.kind == "recovery":
            yield "recovery", recoveries[ref.index]
        else:
            raise CustomSkillError(f"未知的效果类型：{ref.kind}")


def _prepared_state_id(state_id: str) -> str:
    return f"{state_id}_prepared"


_TRIGGER_TARGET_NAME = "TRIGGER_TARGET"


def _is_random_single_target(name: str | None) -> bool:
    """顶层目标是否为随机单体（引用它的组要复用载体选出的那一个）。"""
    return name == "SINGLE_RANDOM_ENEMY"


def lower_plan_entries(
    *,
    skill_id: str,
    skill_type: SkillType,
    base_target_name: str | None,
    base_target_count: int | None,
    damages,
    states,
    recoveries,
    order,
) -> tuple[tuple[object, ...], bool, bool]:
    """把简写条目排成动作序列（v4.81 统一执行路径的翻译步骤）。

    - 连续且目标相同的条目并入一个 ``group``（等于原生路径里隐式的效果组）；
    - 条目未写 ``target`` 时用战法顶层目标；顶层是随机单体（或突击未写
      目标）时组写 ``TRIGGER_TARGET``，复用调度器载体选出的那一个目标，
      不二次消耗随机数——顶层目标没被任何条目引用时完全不选（与原路径
      一致，上兵伐谋口径）；
    - 返回 ``(actions, lowered, needs_carrier)``：``needs_carrier`` 表示
      调度器需要按顶层目标解析载体组（随机单体被引用 / 突击继承普攻
      目标 / 完全没有效果条目）。
    """
    default_name = base_target_name or _default_target_name(skill_type)
    assault_inherit = skill_type is SkillType.ASSAULT and base_target_name is None
    default_random = assault_inherit or _is_random_single_target(default_name)
    actions: list[object] = []
    buffer: list[object] = []
    current: tuple[str, int | None, int | None] | None = None
    needs_carrier = False

    def flush() -> None:
        nonlocal buffer, current
        if current is None or not buffer:
            buffer = []
            return
        target_name, count_min, count_max = current
        actions.append(
            GroupActionSpec(
                target_mode=target_name,
                actions=tuple(buffer),
                target_count_min=count_min or 1,
                target_count_max=count_max or count_min or 1,
            )
        )
        buffer = []

    for kind, payload in _iter_entries(damages, states, recoveries, order):
        entry_target = getattr(payload, "target_mode", None)
        if entry_target is None:
            if default_random:
                key = (_TRIGGER_TARGET_NAME, None, None)
                needs_carrier = True
            else:
                key = (default_name, base_target_count, base_target_count)
        else:
            entry_count = getattr(payload, "target_count", None)
            entry_count_max = getattr(payload, "target_count_max", None)
            if entry_count_max is not None and kind != "damage":
                raise CustomSkillError(
                    f"战法 {skill_id} 的 {kind} 条目使用了 target_count 范围"
                    "[min, max]；目标数量随机只支持 damage 条目"
                )
            key = (entry_target, entry_count, entry_count_max)
        key_name, key_count, _ = key
        if key_count is not None and not key_name.startswith("CHOOSE_N"):
            raise CustomSkillError(
                f"战法 {skill_id} 的 {kind} 条目指定了 target_count，"
                f"但目标模式 {key_name} 不是 CHOOSE_N_*"
            )
        if current is not None and current != key:
            flush()
        current = key
        buffer.append(payload)

    flush()
    lowered = bool(actions)
    return tuple(actions), lowered, (needs_carrier or not actions)


@dataclass(frozen=True, slots=True)
class SkillPlan:
    """一个战法的执行计划（v4.81 统一执行路径）。

    ``lowered_actions`` 是简写条目翻译出的 group 动作（原生路径里隐式的
    效果组）；``user_actions`` 是声明的 ``actions``，在简写组之后执行
    （与原 ``plan.actions`` 位置一致）。载体组只负责选目标：施放记录、
    突击绑定与 ``TRIGGER_TARGET`` 组都用它选出的目标。
    """

    skill_id: str
    name: str
    skill_type: SkillType
    lowered_actions: tuple[object, ...] = ()
    user_actions: tuple[object, ...] = ()
    dispel: DispelSpec | None = None
    cleanse: CleanseSpec | None = None
    # 突击战法（ASSAULT）的顶层目标策略（v4.67 用户口径）：
    # INHERIT = 未写 target，继承触发本次突击的普攻目标（缺省）；
    # RANDOM = 显式随机单体（SINGLE_RANDOM_ENEMY）；
    # SPEC = 指定单体（框架扩展目标，如 SINGLE_ENEMY_COMMANDER）；
    # ALL = 敌军全体（FIXED_ALL_ENEMIES，v4.69）。
    assault_target: str = "INHERIT"
    # 计划含简写翻译出的内容（被动 / 指挥的战前闸门按它决定是否接管）。
    lowered: bool = False
    # 调度器是否解析载体组（随机单体被引用 / 突击继承 / 无效果条目）。
    needs_carrier: bool = False
    # 载体组按谁选目标（主动段 = 顶层目标或类型缺省；准备段 = 准备块目标）。
    carrier_target: TargetBinding | None = None
    carrier_target_count: int | None = None


def build_skill_plan(spec: SkillSpec) -> SkillPlan:
    """构建完整执行计划（v4.81：简写条目翻译成动作，动作执行器唯一执行）。"""

    skill_type = SkillType[spec.skill_type or "ACTIVE"]
    lowered_actions, lowered, needs_carrier = lower_plan_entries(
        skill_id=spec.skill_id,
        skill_type=skill_type,
        base_target_name=spec.target_mode,
        base_target_count=spec.target_count,
        damages=spec.damages,
        states=spec.states,
        recoveries=spec.recoveries,
        order=spec.iter_effect_refs(),
    )
    binding = _resolve_target_binding(
        spec.target_mode or _default_target_name(skill_type), spec.skill_id
    )
    return SkillPlan(
        skill_id=spec.skill_id,
        name=spec.display_name,
        skill_type=skill_type,
        lowered_actions=lowered_actions,
        user_actions=tuple(spec.actions),
        dispel=spec.dispel,
        cleanse=spec.cleanse,
        assault_target=_assault_target_policy(
            skill_type, spec.target_mode, spec.skill_id
        ),
        lowered=lowered,
        needs_carrier=needs_carrier,
        carrier_target=binding,
        carrier_target_count=spec.target_count,
    )


def build_prepare_plan(spec: SkillSpec) -> SkillPlan | None:
    """构建准备战法第一段的执行计划。"""

    block = spec.prepare_effects
    if block is None:
        return None
    skill_type = SkillType[spec.skill_type or "ACTIVE"]

    if block.target_count is not None:
        base_count = block.target_count
    elif block.target_mode in (None, spec.target_mode):
        base_count = spec.target_count
    else:
        base_count = None
    base_name = block.target_mode or spec.target_mode

    lowered_actions, lowered, needs_carrier = lower_plan_entries(
        skill_id=spec.skill_id,
        skill_type=skill_type,
        base_target_name=base_name,
        base_target_count=base_count,
        damages=block.damages,
        states=block.states,
        recoveries=block.recoveries,
        order=block.iter_effect_refs(),
    )
    binding = _resolve_target_binding(
        base_name or _default_target_name(skill_type), spec.skill_id
    )
    return SkillPlan(
        skill_id=spec.skill_id,
        name=spec.display_name,
        skill_type=skill_type,
        lowered_actions=lowered_actions,
        dispel=block.dispel,
        cleanse=block.cleanse,
        lowered=lowered,
        needs_carrier=needs_carrier,
        carrier_target=binding,
        carrier_target_count=base_count,
    )


def build_skill_definition(spec: SkillSpec) -> SkillDefinition:
    """构建注册进引擎的载体定义（0 治疗占位）。

    只承载元数据（skill_id / 类型 / 发动率 / 顶层目标模式 / 准备模式）：
    引擎按它做准入与发动判定；实际效果由执行计划经统一执行路径结算。
    """

    skill_type = SkillType[spec.skill_type or "ACTIVE"]
    binding = _resolve_target_binding(
        spec.target_mode or _default_target_name(skill_type), spec.skill_id
    )
    preparation_mode = (
        PreparationMode.REQUIRED
        if spec.preparation == "REQUIRED"
        else PreparationMode.NONE
    )
    try:
        return SkillDefinition(
            skill_id=spec.skill_id,
            name=spec.display_name,
            activation_chance=(
                1.0 if spec.activation_chance is None else spec.activation_chance
            ),
            target_mode=binding.engine_mode,
            effect_specs=(RecoverySkillEffectSpec(0),),
            skill_type=skill_type,
            preparation_mode=preparation_mode,
            target_count=spec.target_count,
        )
    except (TypeError, ValueError) as exc:
        raise CustomSkillError(
            f"战法 {spec.skill_id} 定义不合法：{exc}"
        ) from exc


def build_apply_state_effect(
    state: StateSpec,
    *,
    owner_id: str,
    source_id: str,
    source_skill_id: str,
    offset_round: int = 0,
    attribute_values: dict | None = None,
) -> ApplyStateEffect:
    """把配置中的 StateSpec 转成可直接执行的 ApplyStateEffect（用于缘分等框架效果）。

    ``attribute_values``：施加者属性值（特殊状态效果内联缩放冻结用）。
    """

    state_id = state.state_id
    expires_round = state.expires_round
    expires_phase = state.expires_phase
    # v5.35（奸雄装备特技）：「到持有者本人行动结束到期」。解析层已保证与
    # expires_round / expires_phase 互斥；prepared 路径不复用本键。
    expires_action_end = bool(getattr(state, "expires_action_end", False))
    if expires_action_end:
        if state.prepared:
            raise CustomSkillError(
                f"状态 {state.state_id} 不支持 prepared 预备形态与 expires_action_end 同用"
            )
        expires_round = None
        expires_phase = None
    if state.prepared:
        # 预备形态：实际施加 “X（预备）”，转换回合之后的回合开始时兜底清除。
        state_id = _prepared_state_id(state_id)
        expires_round = (state.convert_round or 1) + 1
        expires_phase = BattlePhase.ROUND_START.value
    else:
        if expires_round is not None and expires_phase is None:
            expires_phase = BattlePhase.ROUND_START.value
        elif expires_phase is not None and expires_round is None:
            raise CustomSkillError(
                f"状态 {state.state_id} 指定了 expires_phase 时必须同时给出 expires_round"
            )

    params = _state_params(state, source_skill_id, attribute_values)
    if expires_round is not None and offset_round > 0:
        expires_round += offset_round
    if isinstance(params, ContinuousDamageStateParams) and params.lifecycle_window is not None:
        if offset_round > 0:
            window = params.lifecycle_window
            params = replace(
                params,
                lifecycle_window=replace(
                    window,
                    application_round=offset_round,
                    first_eligible_round=window.first_eligible_round + offset_round,
                    last_eligible_round=window.last_eligible_round + offset_round,
                ),
            )

    return ApplyStateEffect(
        state_id=state_id,
        owner_id=owner_id,
        source_id=source_id,
        source_skill_id=source_skill_id,
        expires_round=expires_round,
        expires_phase=expires_phase,
        runtime_params=params,
        priority=state.priority,
        loss_conditions=state.loss_conditions,
        removable=state.removable,
        continuous_damage_coefficient=(
            state.continuous_damage_coefficient
            if state_id == state.state_id
            else None  # “预备”路径的系数由 payload_params 单独携带
        ),
        expires_action_end=expires_action_end,
    )

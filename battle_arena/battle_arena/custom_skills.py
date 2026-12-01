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
)
from sgs_v2.battle_core.stage9_integerization import ExactRatio  # noqa: E402
from sgs_v2.battle_core.state_modifiers import (  # noqa: E402
    ATTRIBUTE_BONUS_STATE_ID,
    AttributeBonusParams,
    BoundedAttributeBonusParams,
)
from sgs_v2.battle_core.received_recovery_modifier import (  # noqa: E402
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
    ARENA_INCREASE_STATE_IDS,
    ARENA_MODIFIER_STATE_IDS,
    ARENA_REDUCTION_STATE_IDS,
    ArenaModifierParams,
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
        return ArenaModifierParams(
            spec.rate,
            damage_type=damage_type,
            requirement=spec.requirement,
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
        return DamageShareStateParams(
            sharer_id="__applier__", ratio=_exact_ratio_from_float(rate)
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
        return CriticalStateParams(chance=chance, bonus=bonus)
    if spec.effect_chance is not None and state_id in _EFFECT_CHANCE_PARAM_CLASSES:
        return _effect_chance_params(state_id, spec.effect_chance, skill_id)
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
    factory = _STATE_PARAM_FACTORIES.get(state_id)
    return factory() if factory is not None else EmptyStateRuntimeParams()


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


def _build_state_effect_spec(state, skill_id: str):
    expires_round = state.expires_round
    expires_phase = state.expires_phase
    state_id = state.state_id
    if state.prepared:
        # 预备形态：实际施加 “X（预备）”，并在转换回合之后的回合开始时
        # 兜底清除未被转换（如被驱散后残留）的预备状态。
        state_id = _prepared_state_id(state_id)
        expires_round = (state.convert_round or 1) + 1
        expires_phase = BattlePhase.ROUND_START.value
    elif expires_round is not None and expires_phase is None:
        # 引擎要求 round / phase 同时给出；默认在到期回合的回合开始时移除。
        expires_phase = BattlePhase.ROUND_START.value
    elif expires_phase is not None and expires_round is None:
        raise CustomSkillError(
            f"战法 {skill_id} 的状态 {state.state_id} 指定了 "
            "expires_phase 时必须同时给出 expires_round"
        )
    return ApplyStateSkillEffectSpec(
        state_id,
        runtime_params=_state_params(state, skill_id),
        expires_round=expires_round,
        expires_phase=expires_phase,
        continuous_damage_coefficient=state.continuous_damage_coefficient,
        priority=state.priority,
        loss_conditions=state.loss_conditions,
    )


def _build_effect_spec(kind: str, payload, skill_id: str):
    """返回 (effect_spec, chance, final_rate)。"""

    if kind == "damage":
        try:
            damage_type = DamageType[payload.damage_type]
        except KeyError as exc:
            raise CustomSkillError(
                f"战法 {skill_id} 的伤害类型非法：{payload.damage_type}"
            ) from exc
        return (
            DamageSkillEffectSpec(damage_type, coefficient=payload.coefficient),
            1.0,
            payload.final_rate,
        )
    if kind == "state":
        return (
            _build_state_effect_spec(payload, skill_id),
            payload.chance,
            None,
        )
    if kind == "recovery":
        return RecoverySkillEffectSpec(payload.amount), 1.0, None
    raise CustomSkillError(f"未知的效果类型：{kind}")

@dataclass(frozen=True, slots=True)
class EffectGroup:
    """同一目标模式下连续的一段效果。"""

    target_mode: SkillTargetMode
    target_count: int | None
    effect_specs: tuple[object, ...]
    chances: tuple[float, ...]
    final_rates: tuple[float | None, ...]
    target_spec: ArenaTargetSpec | None = None
    effect_chances: tuple[float | None, ...] = ()
    # 每个效果一个来源加成数组（ADVANCEMENT / COLLECTION / DYNAMIC）。
    chance_bonuses: tuple[tuple[BonusSpec, ...], ...] = ()
    effect_chance_bonuses: tuple[tuple[BonusSpec, ...], ...] = ()
    rate_bonuses: tuple[tuple[BonusSpec, ...], ...] = ()
    # v4.72：每项是单个 AttributeScaling 或 ScalingGroup（多属性相加 / 相乘）。
    damage_scalings: tuple[object | None, ...] = ()
    chance_scalings: tuple[object | None, ...] = ()
    effect_chance_scalings: tuple[object | None, ...] = ()
    output_scalings: tuple[object | None, ...] = ()
    # 逐效果的状态声明（非状态效果为 None）：原生路径读取 chance_cap /
    # chance_floor 与原生概率参数的 scaling / cap / floor（v4.61）。
    state_specs: tuple[object | None, ...] = ()


@dataclass(frozen=True, slots=True)
class SkillPlan:
    """一个战法的执行计划：按目标模式切分的效果组（保持声明顺序）。"""

    skill_id: str
    name: str
    skill_type: SkillType
    groups: tuple[EffectGroup, ...]
    dispel: DispelSpec | None = None
    cleanse: CleanseSpec | None = None
    transition_states: tuple[str, ...] = ()
    actions: tuple[object, ...] = ()
    # 突击战法（ASSAULT）的顶层目标策略（v4.67，用户口径）：
    # INHERIT = 未写 target，继承触发本次突击的普攻目标（缺省）；
    # RANDOM = 显式随机单体（SINGLE_RANDOM_ENEMY）；
    # SPEC = 指定单体（框架扩展目标，如 SINGLE_ENEMY_COMMANDER）；
    # ALL = 敌军全体（FIXED_ALL_ENEMIES，v4.69）。
    assault_target: str = "INHERIT"

    @property
    def own_states(self) -> tuple[str, ...]:
        """旧字段名兼容（语义为"转换"，见 transition_states）。"""

        return self.transition_states

    @property
    def effect_specs(self) -> tuple[object, ...]:
        return tuple(spec for group in self.groups for spec in group.effect_specs)

    @property
    def chances(self) -> tuple[float, ...]:
        return tuple(chance for group in self.groups for chance in group.chances)

    @property
    def final_rates(self) -> tuple[float | None, ...]:
        return tuple(rate for group in self.groups for rate in group.final_rates)


def _build_plan(
    *,
    skill_id: str,
    name: str,
    skill_type: SkillType,
    base_target_name: str | None,
    base_target_count: int | None,
    damages,
    states,
    recoveries,
    order,
    dispel: DispelSpec | None,
    cleanse: CleanseSpec | None,
    transition_states: tuple[str, ...],
    actions: tuple[object, ...] = (),
) -> SkillPlan:
    default_name = base_target_name or _default_target_name(skill_type)
    groups: list[EffectGroup] = []
    buffer_specs: list[object] = []
    buffer_chances: list[float] = []
    buffer_finals: list[float | None] = []
    buffer_effect_chances: list[float | None] = []
    buffer_chance_bonuses: list[float] = []
    buffer_effect_chance_bonuses: list[float] = []
    buffer_rate_bonuses: list[float] = []
    buffer_damage_scalings: list[object | None] = []
    buffer_chance_scalings: list[object | None] = []
    buffer_effect_chance_scalings: list[object | None] = []
    buffer_output_scalings: list[object | None] = []
    buffer_state_specs: list[object | None] = []
    current: tuple[TargetBinding, int | None] | None = None

    def flush() -> None:
        nonlocal buffer_specs, buffer_chances, buffer_finals
        nonlocal buffer_effect_chances, buffer_damage_scalings
        nonlocal buffer_chance_scalings, buffer_effect_chance_scalings
        nonlocal buffer_output_scalings, current
        nonlocal buffer_chance_bonuses, buffer_effect_chance_bonuses
        nonlocal buffer_rate_bonuses, buffer_state_specs
        if current is None:
            return
        binding, count = current
        groups.append(
            EffectGroup(
                target_mode=binding.engine_mode,
                target_count=count,
                effect_specs=tuple(buffer_specs),
                chances=tuple(buffer_chances),
                final_rates=tuple(buffer_finals),
                target_spec=binding.arena_spec,
                effect_chances=tuple(buffer_effect_chances),
                chance_bonuses=tuple(buffer_chance_bonuses),
                effect_chance_bonuses=tuple(buffer_effect_chance_bonuses),
                rate_bonuses=tuple(buffer_rate_bonuses),
                damage_scalings=tuple(buffer_damage_scalings),
                chance_scalings=tuple(buffer_chance_scalings),
                effect_chance_scalings=tuple(
                    buffer_effect_chance_scalings
                ),
                output_scalings=tuple(buffer_output_scalings),
                state_specs=tuple(buffer_state_specs),
            )
        )
        buffer_specs = []
        buffer_chances = []
        buffer_finals = []
        buffer_effect_chances = []
        buffer_chance_bonuses = []
        buffer_effect_chance_bonuses = []
        buffer_rate_bonuses = []
        buffer_damage_scalings = []
        buffer_chance_scalings = []
        buffer_effect_chance_scalings = []
        buffer_output_scalings = []
        buffer_state_specs = []

    for kind, payload in _iter_entries(damages, states, recoveries, order):
        if payload.target_mode is not None and skill_type not in (
            SkillType.ACTIVE,
            SkillType.TROOP,
            SkillType.FORMATION,
        ):
            raise CustomSkillError(
                f"战法 {skill_id} 只有 ACTIVE / TROOP / FORMATION 类型"
                "支持给单个效果指定 target"
            )

        if payload.target_mode is None:
            mode_name = default_name
            count = base_target_count
        else:
            mode_name = payload.target_mode
            count = payload.target_count

        binding = _resolve_target_binding(
            mode_name, skill_id, f"{kind} 效果的目标模式"
        )
        if binding.arena_spec is not None and skill_type not in (
            SkillType.ACTIVE,
            SkillType.TROOP,
            SkillType.FORMATION,
            # v4.67：突击战法顶层可写指定单体目标（效果段只能沿用顶层目标）。
            SkillType.ASSAULT,
        ):
            raise CustomSkillError(
                f"战法 {skill_id} 的{kind} 效果使用了扩展目标 "
                f"{binding.arena_spec.name}；扩展目标只支持 ACTIVE / "
                "TROOP / FORMATION / ASSAULT 战法"
            )
        if count is not None and not mode_name.startswith("CHOOSE_N"):
            raise CustomSkillError(
                f"战法 {skill_id} 的 {kind} 效果指定了 target_count，"
                f"但目标模式 {mode_name} 不是 CHOOSE_N_*"
            )
        if getattr(payload, "target_count_max", None) is not None:
            # 目标数量范围依赖框架逐动作执行期掷骰；引擎结算路径
            # （apply_states/effects 与战法主 damages）暂不支持。
            raise CustomSkillError(
                f"战法 {skill_id} 的 {kind} 效果使用了 target_count 范围"
                "[min, max]；目标数量随机只支持 actions / triggers 中的"
                "damage 动作"
            )

        key = (binding, count)
        if current is not None and current != key:
            flush()
        current = key
        if kind == "state" and getattr(payload, "bonus", ()):
            raise CustomSkillError(
                f"战法 {skill_id} 的 apply_states / effects 状态不支持 bonus；"
                "bonus 依赖逐目标判定，只支持 actions 中的 state 动作"
            )
        spec, chance, final_rate = _build_effect_spec(kind, payload, skill_id)
        buffer_specs.append(spec)
        buffer_chances.append(chance)
        buffer_finals.append(final_rate)
        buffer_state_specs.append(payload if kind == "state" else None)
        if kind == "state":
            buffer_effect_chances.append(payload.effect_chance)
            buffer_chance_bonuses.append(payload.chance_bonus or ())
            buffer_effect_chance_bonuses.append(
                payload.effect_chance_bonus or ()
            )
            buffer_rate_bonuses.append(payload.rate_bonus or ())
            buffer_damage_scalings.append(None)
            buffer_chance_scalings.append(payload.chance_scaling_rule())
            buffer_effect_chance_scalings.append(
                payload.effect_chance_scaling_rule()
            )
            buffer_output_scalings.append(payload.output_scaling_rule())
        elif kind == "damage":
            buffer_effect_chances.append(None)
            buffer_chance_bonuses.append(())
            buffer_effect_chance_bonuses.append(())
            buffer_rate_bonuses.append(())
            buffer_damage_scalings.append(payload.scaling)
            buffer_chance_scalings.append(None)
            buffer_effect_chance_scalings.append(None)
            buffer_output_scalings.append(None)
        else:
            buffer_effect_chances.append(None)
            buffer_chance_bonuses.append(())
            buffer_effect_chance_bonuses.append(())
            buffer_rate_bonuses.append(())
            buffer_damage_scalings.append(None)
            buffer_chance_scalings.append(None)
            buffer_effect_chance_scalings.append(None)
            buffer_output_scalings.append(None)

    flush()

    # 只有驱散/移除效果时，补一个 0 治疗段作为"目标解析载体"（不产生实际治疗）。
    if not groups:
        binding = _resolve_target_binding(default_name, skill_id)
        groups.append(
            EffectGroup(
                target_mode=binding.engine_mode,
                target_count=base_target_count,
                effect_specs=(RecoverySkillEffectSpec(0),),
                chances=(1.0,),
                final_rates=(None,),
                target_spec=binding.arena_spec,
                effect_chances=(None,),
                chance_bonuses=(0.0,),
                effect_chance_bonuses=(0.0,),
                rate_bonuses=(0.0,),
                damage_scalings=(None,),
                chance_scalings=(None,),
                effect_chance_scalings=(None,),
                output_scalings=(None,),
            )
        )

    return SkillPlan(
        skill_id=skill_id,
        name=name,
        skill_type=skill_type,
        groups=tuple(groups),
        dispel=dispel,
        cleanse=cleanse,
        transition_states=transition_states,
        actions=actions,
        assault_target=_assault_target_policy(
            skill_type, base_target_name, skill_id
        ),
    )


def build_skill_plan(spec: SkillSpec) -> SkillPlan:
    """构建完整执行计划（逐效果目标 + 声明顺序）。"""

    return _build_plan(
        skill_id=spec.skill_id,
        name=spec.display_name,
        skill_type=SkillType[spec.skill_type or "ACTIVE"],
        base_target_name=spec.target_mode,
        base_target_count=spec.target_count,
        damages=spec.damages,
        states=spec.states,
        recoveries=spec.recoveries,
        order=spec.iter_effect_refs(),
        dispel=spec.dispel,
        cleanse=spec.cleanse,
        transition_states=spec.transition_states,
        actions=spec.actions,
    )


def build_prepare_plan(spec: SkillSpec) -> SkillPlan | None:
    """构建准备战法第一段的执行计划。"""

    block = spec.prepare_effects
    if block is None:
        return None

    if block.target_count is not None:
        base_count = block.target_count
    elif block.target_mode in (None, spec.target_mode):
        base_count = spec.target_count
    else:
        base_count = None

    return _build_plan(
        skill_id=spec.skill_id,
        name=spec.display_name,
        skill_type=SkillType[spec.skill_type or "ACTIVE"],
        base_target_name=block.target_mode or spec.target_mode,
        base_target_count=base_count,
        damages=block.damages,
        states=block.states,
        recoveries=block.recoveries,
        order=block.iter_effect_refs(),
        dispel=block.dispel,
        cleanse=block.cleanse,
        transition_states=block.transition_states,
    )




def build_skill(
    spec: SkillSpec,
) -> tuple[SkillDefinition, tuple[float, ...], tuple[float | None, ...]]:
    """构建 SkillDefinition，并返回与 effect_specs 对齐的：
    - 逐效果触发概率（状态效果用，伤害/治疗固定 1.0）
    - 逐效果最终增减伤（仅伤害段可能非空）
    """

    skill_type = SkillType[spec.skill_type or "ACTIVE"]
    plan = build_skill_plan(spec)
    target_binding = _resolve_target_binding(
        spec.target_mode or _default_target_name(skill_type), spec.skill_id
    )
    target_mode = target_binding.engine_mode

    preparation_mode = (
        PreparationMode.REQUIRED
        if spec.preparation == "REQUIRED"
        else PreparationMode.NONE
    )

    try:
        definition = SkillDefinition(
            skill_id=spec.skill_id,
            name=spec.display_name,
            activation_chance=1.0 if spec.activation_chance is None else spec.activation_chance,
            target_mode=target_mode,
            effect_specs=plan.effect_specs,
            skill_type=skill_type,
            preparation_mode=preparation_mode,
            target_count=spec.target_count,
        )
    except (TypeError, ValueError) as exc:
        raise CustomSkillError(
            f"战法 {spec.skill_id} 定义不合法：{exc}"
        ) from exc

    return definition, plan.chances, plan.final_rates


def build_definition(spec: SkillSpec) -> SkillDefinition:
    """只取 SkillDefinition（兼容旧调用）。"""

    return build_skill(spec)[0]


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
    )

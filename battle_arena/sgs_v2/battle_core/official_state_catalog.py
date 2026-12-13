from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .stage9_state_params import (
    ComboStateParams,
    CleaveStateParams,
    ChainStateParams,
    CounterStateParams,
    DamageShareStateParams,
    DistributionStateParams,
    GuardStateParams,
    TauntStateParams,
)
from .state_definition import StateDefinition
from .state_registry import StateRegistry
from .state_runtime_params import EmptyStateRuntimeParams, StateRuntimeParams


class OfficialStateCategory(str, Enum):
    CONTINUOUS = "CONTINUOUS"
    FUNCTIONAL = "FUNCTIONAL"
    CONTROL = "CONTROL"
    OTHER = "OTHER"


class OfficialStateId(str, Enum):
    BURN = "burn"
    FLOOD = "flood"
    POISON = "poison"
    ROUT = "rout"
    SANDSTORM = "sandstorm"
    REBELLION = "rebellion"
    FIRST_AID = "first_aid"
    RECUPERATION = "recuperation"

    COMBO = "combo"
    EVASION = "evasion"
    BARRIER = "barrier"
    CLEAVE = "cleave"
    COUNTERATTACK = "counterattack"
    DAMAGE_SPLIT = "damage_split"
    DAMAGE_SHARE = "damage_share"
    INSIGHT = "insight"
    FIRST_STRIKE = "first_strike"
    AMBUSH = "ambush"
    SURE_HIT = "sure_hit"
    DEFENSE_PIERCE = "defense_pierce"
    WEAPON_LIFESTEAL = "weapon_lifesteal"
    STRATEGY_LIFESTEAL = "strategy_lifesteal"
    CHAIN_LINK = "chain_link"
    GUARD = "guard"
    VIGILANCE = "vigilance"

    SILENCE = "silence"
    DISARM = "disarm"
    CONFUSION = "confusion"
    WEAKNESS = "weakness"
    HEALING_BAN = "healing_ban"
    TAUNT = "taunt"
    FALSE_REPORT = "false_report"
    PROVOKE = "provoke"
    EQUIPMENT_DISABLE = "equipment_disable"
    CAPTURE = "capture"
    STUN = "stun"
    # v4.97 本地补丁：恐惧（框架 v4.92 引入的状态，纳入官方枚举以便
    # 刚毅 / 洞察清单引用）。
    FEAR = "fear"

    CRITICAL = "critical"
    STRATEGY_CRITICAL = "strategy_critical"
    DAMAGE_REDUCTION_PIERCE = "damage_reduction_pierce"
    INTIMIDATION = "intimidation"

    # 持续伤害/恢复窗口状态的“预备”形态（战前施加，指定回合行动开始时转换）。
    BURN_PREPARED = "burn_prepared"
    FLOOD_PREPARED = "flood_prepared"
    POISON_PREPARED = "poison_prepared"
    ROUT_PREPARED = "rout_prepared"
    SANDSTORM_PREPARED = "sandstorm_prepared"
    REBELLION_PREPARED = "rebellion_prepared"
    RECUPERATION_PREPARED = "recuperation_prepared"


@dataclass(frozen=True, slots=True)
class OfficialStateEntry:
    state_id: OfficialStateId
    name: str
    hint_id: int
    category: OfficialStateCategory
    official_text: str


OFFICIAL_STATE_CATALOG: tuple[OfficialStateEntry, ...] = (
    OfficialStateEntry(OfficialStateId.BURN, "灼烧", 690072, OfficialStateCategory.CONTINUOUS, "持续性状态，每回合持续对武将部队造成伤害"),
    OfficialStateEntry(OfficialStateId.FLOOD, "水攻", 690073, OfficialStateCategory.CONTINUOUS, "持续性状态，拥有该状态的武将行动时将受到伤害"),
    OfficialStateEntry(OfficialStateId.POISON, "中毒", 690074, OfficialStateCategory.CONTINUOUS, "持续性状态，拥有该状态的武将行动时将受到伤害"),
    OfficialStateEntry(OfficialStateId.ROUT, "溃逃", 690075, OfficialStateCategory.CONTINUOUS, "持续性状态，拥有该状态的武将行动时将受到伤害"),
    OfficialStateEntry(OfficialStateId.SANDSTORM, "沙暴", 690076, OfficialStateCategory.CONTINUOUS, "持续性状态，拥有该状态的武将行动时将受到伤害"),
    OfficialStateEntry(OfficialStateId.REBELLION, "叛逃", 690077, OfficialStateCategory.CONTINUOUS, "持续性状态，每回合对武将部队造成伤害，无视防御"),
    OfficialStateEntry(OfficialStateId.FIRST_AID, "急救", 690078, OfficialStateCategory.CONTINUOUS, "持续性状态，受到伤害时恢复兵力"),
    OfficialStateEntry(OfficialStateId.RECUPERATION, "休整", 690079, OfficialStateCategory.CONTINUOUS, "持续性状态，每回合恢复一次兵力"),

    OfficialStateEntry(OfficialStateId.COMBO, "连击", 690081, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，每回合可额外进行一次普通攻击"),
    OfficialStateEntry(OfficialStateId.EVASION, "规避", 690082, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，可回避伤害，规避几率为非线性叠加"),
    OfficialStateEntry(OfficialStateId.BARRIER, "抵御", 690083, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，可免疫伤害"),
    OfficialStateEntry(OfficialStateId.CLEAVE, "群攻", 690084, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，普通攻击对目标同部队其他武将造成伤害"),
    OfficialStateEntry(OfficialStateId.COUNTERATTACK, "反击", 690085, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，受到普通攻击时对攻击者造成伤害"),
    OfficialStateEntry(OfficialStateId.DAMAGE_SPLIT, "分摊", 690086, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，各目标分别承担一部分伤害"),
    OfficialStateEntry(OfficialStateId.DAMAGE_SHARE, "分担", 690087, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，为目标承担一部分伤害"),
    OfficialStateEntry(OfficialStateId.INSIGHT, "洞察", 690089, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，可免疫控制状态"),
    OfficialStateEntry(OfficialStateId.FIRST_STRIKE, "先攻", 690090, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，让武将在回合内优先行动，多名武将同时拥有先攻状态时则根据速度高低决定行动顺序"),
    OfficialStateEntry(OfficialStateId.AMBUSH, "遇袭", 690091, OfficialStateCategory.FUNCTIONAL, "功能性减益状态，让武将在回合内延后行动，多名武将同时拥有先攻状态时则根据速度高低决定行动顺序"),
    OfficialStateEntry(OfficialStateId.SURE_HIT, "必中", 690092, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，发动战法及普通攻击命中目标时无视规避及抵御"),
    OfficialStateEntry(OfficialStateId.DEFENSE_PIERCE, "破阵", 690093, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，造成伤害时无视目标统率及智力"),
    OfficialStateEntry(OfficialStateId.WEAPON_LIFESTEAL, "倒戈", 690094, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，造成兵刃伤害时，根据伤害量恢复自身一定兵力"),
    OfficialStateEntry(OfficialStateId.STRATEGY_LIFESTEAL, "攻心", 690095, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，造成谋略伤害时，根据伤害量恢复自身一定兵力"),
    OfficialStateEntry(OfficialStateId.CHAIN_LINK, "铁索连环", 690097, OfficialStateCategory.FUNCTIONAL, "功能性减益状态，任一目标受到伤害时，反馈一定百分比的伤害给其他目标"),
    OfficialStateEntry(OfficialStateId.GUARD, "援护", 690098, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，为目标承担普通攻击"),
    OfficialStateEntry(OfficialStateId.VIGILANCE, "警戒", 690099, OfficialStateCategory.FUNCTIONAL, "功能性增益状态，可减少单次受到的伤害"),

    OfficialStateEntry(OfficialStateId.SILENCE, "计穷", 690101, OfficialStateCategory.CONTROL, "控制状态，无法发动主动战法"),
    OfficialStateEntry(OfficialStateId.DISARM, "缴械", 690102, OfficialStateCategory.CONTROL, "控制状态，无法发动普通攻击"),
    OfficialStateEntry(OfficialStateId.CONFUSION, "混乱", 690103, OfficialStateCategory.CONTROL, "控制状态，战法和普通攻击无差别选择目标"),
    OfficialStateEntry(OfficialStateId.WEAKNESS, "虚弱", 690104, OfficialStateCategory.CONTROL, "控制状态，无法造成伤害"),
    OfficialStateEntry(OfficialStateId.HEALING_BAN, "禁疗", 690105, OfficialStateCategory.CONTROL, "控制状态，无法恢复兵力"),
    OfficialStateEntry(OfficialStateId.TAUNT, "嘲讽", 690106, OfficialStateCategory.CONTROL, "控制状态，强迫目标的普通攻击以自身为目标"),
    OfficialStateEntry(OfficialStateId.FALSE_REPORT, "伪报", 690107, OfficialStateCategory.CONTROL, "控制状态，无视洞察效果，使携带者的指挥战法和被动战法失效：被伪报期间这些战法的触发不发动，其施加给任何人（含队友与自身）的效果暂时失效，伪报结束后自动恢复；他人施加给被伪报武将的状态不受影响；可被净化，能否移除按状态自身可移除性与施放者战法类型等级判定"),
    OfficialStateEntry(OfficialStateId.PROVOKE, "挑拨", 690108, OfficialStateCategory.CONTROL, "控制状态，强迫目标施放的战法选择自己"),
    OfficialStateEntry(OfficialStateId.EQUIPMENT_DISABLE, "破坏", 690109, OfficialStateCategory.CONTROL, "控制状态，使目标自身的装备失效；可被净化，能否移除按状态自身可移除性与施放者战法类型等级判定"),
    OfficialStateEntry(OfficialStateId.CAPTURE, "捕获", 690110, OfficialStateCategory.CONTROL, "控制状态，无法行动和造成伤害、禁用指挥和被动战法、进入禁疗状态、无法被其友方武将选中；不可被驱散或净化，转移按状态自身可移除性与缘分规则处理"),
    OfficialStateEntry(OfficialStateId.STUN, "震慑", 690111, OfficialStateCategory.CONTROL, "控制状态，无法行动"),

    OfficialStateEntry(OfficialStateId.CRITICAL, "会心", 690070, OfficialStateCategory.OTHER, "有概率造成双倍兵刃伤害"),
    OfficialStateEntry(OfficialStateId.STRATEGY_CRITICAL, "奇谋", 690069, OfficialStateCategory.OTHER, "有概率造成双倍谋略伤害"),
    OfficialStateEntry(OfficialStateId.DAMAGE_REDUCTION_PIERCE, "看破", 690221, OfficialStateCategory.OTHER, "造成伤害时无视目标一定比例的受到伤害降低效果"),
    OfficialStateEntry(OfficialStateId.INTIMIDATION, "威慑", 690222, OfficialStateCategory.OTHER, "使目标1个战法失效，阵法除外；按普通减益处理，可被净化，能否移除按状态自身可移除性与施放者战法类型等级判定"),

    OfficialStateEntry(OfficialStateId.BURN_PREPARED, "灼烧（预备）", 690122, OfficialStateCategory.OTHER, "预备状态，指定回合行动开始时转换为灼烧，继承施加时冻结的伤害参数"),
    OfficialStateEntry(OfficialStateId.FLOOD_PREPARED, "水攻（预备）", 690123, OfficialStateCategory.OTHER, "预备状态，指定回合行动开始时转换为水攻，继承施加时冻结的伤害参数"),
    OfficialStateEntry(OfficialStateId.POISON_PREPARED, "中毒（预备）", 690124, OfficialStateCategory.OTHER, "预备状态，指定回合行动开始时转换为中毒，继承施加时冻结的伤害参数"),
    OfficialStateEntry(OfficialStateId.ROUT_PREPARED, "溃逃（预备）", 690125, OfficialStateCategory.OTHER, "预备状态，指定回合行动开始时转换为溃逃，继承施加时冻结的伤害参数"),
    OfficialStateEntry(OfficialStateId.SANDSTORM_PREPARED, "沙暴（预备）", 690126, OfficialStateCategory.OTHER, "预备状态，指定回合行动开始时转换为沙暴，继承施加时冻结的伤害参数"),
    OfficialStateEntry(OfficialStateId.REBELLION_PREPARED, "叛逃（预备）", 690127, OfficialStateCategory.OTHER, "预备状态，指定回合行动开始时转换为叛逃，继承施加时冻结的伤害参数"),
    OfficialStateEntry(OfficialStateId.RECUPERATION_PREPARED, "休整（预备）", 690128, OfficialStateCategory.OTHER, "预备状态，指定回合行动开始时转换为休整，继承施加时冻结的治疗参数"),
)

# 预备形态 → 正式状态 id 的映射（转换机制按此查表）。
PREPARED_STATE_CONVERSIONS: dict[str, str] = {
    OfficialStateId.BURN_PREPARED.value: OfficialStateId.BURN.value,
    OfficialStateId.FLOOD_PREPARED.value: OfficialStateId.FLOOD.value,
    OfficialStateId.POISON_PREPARED.value: OfficialStateId.POISON.value,
    OfficialStateId.ROUT_PREPARED.value: OfficialStateId.ROUT.value,
    OfficialStateId.SANDSTORM_PREPARED.value: OfficialStateId.SANDSTORM.value,
    OfficialStateId.REBELLION_PREPARED.value: OfficialStateId.REBELLION.value,
    OfficialStateId.RECUPERATION_PREPARED.value: OfficialStateId.RECUPERATION.value,
}


from .stage10_state_params import (
    ContinuousDamageStateParams,
    FirstAidStateParams,
    PreparedStateParams,
    RecuperationStateParams,
)
from .stage11_state_params import (
    AlertStateParams,
    CriticalStateParams,
    DamageReductionPierceStateParams,
    DisarmStateParams,
    EvasionStateParams,
    LifeStealStateParams,
    ResistanceStateParams,
    Stage11TimedFlagParams,
    StunStateParams,
)


_OFFICIAL_STATE_RUNTIME_PARAMS_TYPES: dict[OfficialStateId, type[StateRuntimeParams]] = {
    OfficialStateId.BURN: ContinuousDamageStateParams,
    OfficialStateId.FLOOD: ContinuousDamageStateParams,
    OfficialStateId.POISON: ContinuousDamageStateParams,
    OfficialStateId.ROUT: ContinuousDamageStateParams,
    OfficialStateId.SANDSTORM: ContinuousDamageStateParams,
    OfficialStateId.REBELLION: ContinuousDamageStateParams,
    OfficialStateId.FIRST_AID: FirstAidStateParams,
    OfficialStateId.RECUPERATION: RecuperationStateParams,
    OfficialStateId.CLEAVE: CleaveStateParams,
    OfficialStateId.CHAIN_LINK: ChainStateParams,
    OfficialStateId.COUNTERATTACK: CounterStateParams,
    OfficialStateId.TAUNT: TauntStateParams,
    OfficialStateId.GUARD: GuardStateParams,
    OfficialStateId.DAMAGE_SHARE: DamageShareStateParams,
    OfficialStateId.DAMAGE_SPLIT: DistributionStateParams,
    OfficialStateId.COMBO: ComboStateParams,
    OfficialStateId.EVASION: EvasionStateParams,
    OfficialStateId.BARRIER: ResistanceStateParams,
    OfficialStateId.FIRST_STRIKE: Stage11TimedFlagParams,
    OfficialStateId.AMBUSH: Stage11TimedFlagParams,
    OfficialStateId.SURE_HIT: Stage11TimedFlagParams,
    OfficialStateId.DEFENSE_PIERCE: Stage11TimedFlagParams,
    OfficialStateId.WEAPON_LIFESTEAL: LifeStealStateParams,
    OfficialStateId.STRATEGY_LIFESTEAL: LifeStealStateParams,
    OfficialStateId.VIGILANCE: AlertStateParams,
    OfficialStateId.DISARM: DisarmStateParams,
    OfficialStateId.WEAKNESS: Stage11TimedFlagParams,
    OfficialStateId.HEALING_BAN: Stage11TimedFlagParams,
    OfficialStateId.STUN: StunStateParams,
    OfficialStateId.CRITICAL: CriticalStateParams,
    OfficialStateId.STRATEGY_CRITICAL: CriticalStateParams,
    OfficialStateId.DAMAGE_REDUCTION_PIERCE: DamageReductionPierceStateParams,
    OfficialStateId.BURN_PREPARED: PreparedStateParams,
    OfficialStateId.FLOOD_PREPARED: PreparedStateParams,
    OfficialStateId.POISON_PREPARED: PreparedStateParams,
    OfficialStateId.ROUT_PREPARED: PreparedStateParams,
    OfficialStateId.SANDSTORM_PREPARED: PreparedStateParams,
    OfficialStateId.REBELLION_PREPARED: PreparedStateParams,
    OfficialStateId.RECUPERATION_PREPARED: PreparedStateParams,
}


def register_official_state_definitions(registry: StateRegistry) -> None:
    """将官方静态目录显式转换并注册为 Stage 3 / Stage 9 的 StateDefinition。"""
    for entry in OFFICIAL_STATE_CATALOG:
        params_type = _OFFICIAL_STATE_RUNTIME_PARAMS_TYPES.get(
            entry.state_id, EmptyStateRuntimeParams
        )
        registry.register_definition(
            StateDefinition(
                state_id=entry.state_id.value,
                name=entry.name,
                tags=frozenset({entry.category.value}),
                runtime_params_type=params_type,
            )
        )


STAGE10_PERSISTENT_STATE_IDS: frozenset[OfficialStateId] = frozenset(
    {
        OfficialStateId.BURN,
        OfficialStateId.FLOOD,
        OfficialStateId.POISON,
        OfficialStateId.ROUT,
        OfficialStateId.SANDSTORM,
        OfficialStateId.REBELLION,
        OfficialStateId.FIRST_AID,
        OfficialStateId.RECUPERATION,
    }
)


def get_stage10_persistent_params_type(
    state_id: OfficialStateId | str,
) -> type[StateRuntimeParams]:
    """Return the authoritative Stage 10 runtime params type for persistent states."""
    from .stage10_state_params import (
        ContinuousDamageStateParams,
        FirstAidStateParams,
        RecuperationStateParams,
    )

    if isinstance(state_id, str):
        try:
            state_id = OfficialStateId(state_id)
        except ValueError as exc:
            raise KeyError(f"Unknown official state_id: {state_id}") from exc

    if state_id in {
        OfficialStateId.BURN,
        OfficialStateId.FLOOD,
        OfficialStateId.POISON,
        OfficialStateId.ROUT,
        OfficialStateId.SANDSTORM,
        OfficialStateId.REBELLION,
    }:
        return ContinuousDamageStateParams
    elif state_id is OfficialStateId.FIRST_AID:
        return FirstAidStateParams
    elif state_id is OfficialStateId.RECUPERATION:
        return RecuperationStateParams
    else:
        raise KeyError(f"State '{state_id.value}' is not an official Stage 10 persistent state")


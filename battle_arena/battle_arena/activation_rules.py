# -*- coding:utf-8 -*-
"""activation_rules - 技能发动率增减状态。

引擎内部已有 ``runtime_activation_rate_bonus`` 状态，但其参数是有符号
``amount``，且只接受 ACTIVE / ASSAULT。框架对外提供两个方向明确的状态：

- ``arena_activation_up``  技能发动率增加
- ``arena_activation_down`` 技能发动率降低

JSON 中的 ``rate`` 始终是正数幅度，方向由 state_id 决定。发动率的最终计算
仍遵循引擎公式：``clamp(定义发动率 + 所有加成, 0, 1)``。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .bootstrap import ensure_engine_on_path

ensure_engine_on_path()

from sgs_v2.battle_core.skill_definition import PreparationMode, SkillType  # noqa: E402
from sgs_v2.battle_core.skill_runtime import SkillRuntime, SkillSlot  # noqa: E402
from sgs_v2.battle_core.state_definition import StateDefinition  # noqa: E402
from sgs_v2.battle_core.state_modifiers import (  # noqa: E402
    ACTIVATION_RATE_BONUS_STATE_ID,
    ActivationRateBonusParams,
)
from sgs_v2.battle_core.state_runtime_params import StateRuntimeParams  # noqa: E402

from .action_specs import sum_bonuses  # noqa: E402

# 与 builder.py 中的 metadata 键保持一致。
SKIN_FLAGS_KEY = "arena_skin_flags"
ACTIVATION_CHANCE_BONUS_KEY = "arena_activation_chance_bonuses"
# 战法发动率的 scaling / cap / floor（skill_id → {"scaling", "cap", "floor"}；
# v4.61），由 builder 登记并在每次发动判定时按持有者实时属性求值。
ACTIVATION_CHANCE_MODIFIERS_KEY = "arena_activation_chance_modifiers"

ARENA_ACTIVATION_UP_STATE_ID = "arena_activation_up"
ARENA_ACTIVATION_DOWN_STATE_ID = "arena_activation_down"

ARENA_ACTIVATION_INCREASE_STATE_IDS = frozenset({ARENA_ACTIVATION_UP_STATE_ID})
ARENA_ACTIVATION_REDUCTION_STATE_IDS = frozenset({ARENA_ACTIVATION_DOWN_STATE_ID})
ARENA_ACTIVATION_STATE_IDS = frozenset(
    ARENA_ACTIVATION_INCREASE_STATE_IDS | ARENA_ACTIVATION_REDUCTION_STATE_IDS
)

_STATE_NAMES = {
    ARENA_ACTIVATION_UP_STATE_ID: "技能发动率增加",
    ARENA_ACTIVATION_DOWN_STATE_ID: "技能发动率降低",
}


@dataclass(frozen=True, slots=True)
class ArenaActivationRateParams(StateRuntimeParams):
    """技能发动率增减参数。

    ``rate`` 是正数幅度（0.1 = 10 个百分点）；``skill_type=None`` 表示
    ACTIVE 与 ASSAULT 都生效；``skill_slot=None`` 表示所有战法槽位都生效。
    ``skip_prepare_chance``：可选的“跳过 1 回合准备”概率（锦囊妙计），
    仅对准备战法生效，由框架调度器在施放那一刻掷骰。
    """

    rate: float
    skill_type: SkillType | None = None
    skill_slot: SkillSlot | None = None
    skip_prepare_chance: float | None = None
    # v5.35（装备特技劈风）：True = 只对准备战法（preparation_mode REQUIRED）
    # 的发动判定生效。
    prepared_only: bool = False

    def __post_init__(self) -> None:
        if isinstance(self.rate, bool) or not isinstance(self.rate, (int, float)):
            raise TypeError("rate must be an int or float")
        value = float(self.rate)
        if not math.isfinite(value):
            raise ValueError("rate must be finite")
        if value < 0.0:
            raise ValueError("rate must be >= 0.0")
        if value > 1.0:
            raise ValueError("rate must be <= 1.0")
        object.__setattr__(self, "rate", value)

        if self.skill_type is not None:
            if not isinstance(self.skill_type, SkillType):
                raise TypeError("skill_type must be SkillType or None")
            if self.skill_type not in (SkillType.ACTIVE, SkillType.ASSAULT):
                raise ValueError("activation rate only supports ACTIVE or ASSAULT")
        if self.skill_slot is not None and not isinstance(
            self.skill_slot, SkillSlot
        ):
            raise TypeError("skill_slot must be SkillSlot or None")
        if not isinstance(self.prepared_only, bool):
            raise TypeError("prepared_only must be a bool")

        if self.skip_prepare_chance is not None:
            if isinstance(self.skip_prepare_chance, bool) or not isinstance(
                self.skip_prepare_chance, (int, float)
            ):
                raise TypeError("skip_prepare_chance must be numeric or None")
            chance = float(self.skip_prepare_chance)
            if not math.isfinite(chance) or not 0.0 <= chance <= 1.0:
                raise ValueError("skip_prepare_chance must be in [0, 1]")
            object.__setattr__(self, "skip_prepare_chance", chance)

    def applies_to(self, runtime: SkillRuntime) -> bool:
        skill_type = runtime.definition.skill_type
        if skill_type not in (SkillType.ACTIVE, SkillType.ASSAULT):
            return False
        if self.skill_type is not None and self.skill_type != skill_type:
            return False
        if self.skill_slot is not None and self.skill_slot != runtime.skill_slot:
            return False
        if self.prepared_only and (
            runtime.definition.preparation_mode is not PreparationMode.REQUIRED
        ):
            # v5.35（劈风）：只对准备战法的发动判定生效。
            return False
        return True


def register_activation_state_definitions(registry) -> None:
    """把技能发动率增减状态注册进当前战斗的状态表。"""

    for state_id, name in _STATE_NAMES.items():
        registry.register_definition(
            StateDefinition(
                state_id=state_id,
                name=name,
                tags=frozenset({"ARENA_ACTIVATION"}),
                runtime_params_type=ArenaActivationRateParams,
            )
        )


def effective_activation_chance(context, systems, runtime: SkillRuntime) -> float:
    """计算单次技能判定的有效发动率（包含引擎与框架的发动率状态）。

    注意：引擎的 ``SkillResolver`` 在解析效果时还会再检查一次发动率，
    框架调度器已经自行掷骰后会临时把该检查固定为 1.0，避免重复判定。
    """

    total = runtime.definition.activation_chance
    owner = context.units.get(runtime.owner_id)
    # 战法自身的发动率缩放（v4.61）：base × Σscaling 倍率（持有者实时属性），
    # 先于来源加成。
    modifiers = (
        context.metadata.get(ACTIVATION_CHANCE_MODIFIERS_KEY) or {}
    ).get(runtime.definition.skill_id)
    if modifiers and modifiers.get("scaling") is not None and owner is not None:
        from .chance import chance_factor_sum  # 延迟导入：避免与 scaling 成环

        total = total * chance_factor_sum(
            context, owner, modifiers["scaling"]
        )
    if owner is not None:
        bonuses = (context.metadata.get(ACTIVATION_CHANCE_BONUS_KEY) or {}).get(
            runtime.definition.skill_id, ()
        )
        collection_skin, dynamic_skin = (
            context.metadata.get(SKIN_FLAGS_KEY) or {}
        ).get(runtime.owner_id, (False, False))
        total += sum_bonuses(
            bonuses,
            advancement_stars=float(
                getattr(owner, "advancement_stars", 0) or 0
            ),
            collection_skin=collection_skin,
            dynamic_skin=dynamic_skin,
        )
    policy = systems.state_effectiveness_policy

    # 引擎内置的发动率状态（白马义从、虎豹骑、三势阵、受伤反击减发动率等）。
    for item in policy.effective_instances(
        context, runtime.owner_id, ACTIVATION_RATE_BONUS_STATE_ID
    ):
        params = item.runtime_params
        if not isinstance(params, ActivationRateBonusParams):
            continue
        if params.skill_type != runtime.definition.skill_type:
            continue
        if params.skill_slot is not None and params.skill_slot != runtime.skill_slot:
            continue
        total += params.amount

    # 框架的方向性状态。
    for state_id, sign in (
        (ARENA_ACTIVATION_UP_STATE_ID, 1.0),
        (ARENA_ACTIVATION_DOWN_STATE_ID, -1.0),
    ):
        for item in policy.effective_instances(
            context, runtime.owner_id, state_id
        ):
            params = item.runtime_params
            if isinstance(params, ArenaActivationRateParams) and params.applies_to(
                runtime
            ):
                total += sign * params.rate

    # 通用特殊状态框架：activation_rate_up 原语（择时"自带主动战法发动率
    # 提高"口径；skill_type/skill_slot 过滤，None = 全部）。
    for instance in context.states.states_of(runtime.owner_id):
        effects = getattr(instance.runtime_params, "special_effects", None)
        if not effects:
            continue
        checker = getattr(policy, "is_effective", None)
        if checker is not None:
            if not checker(context, instance):
                continue
        elif not policy.evaluate_state(context, instance).effective:
            continue
        for effect in effects:
            if getattr(effect, "kind", None) != "activation_rate_up":
                continue
            effect_skill_type = getattr(effect, "skill_type", None)
            if effect_skill_type and effect_skill_type != str(
                getattr(runtime.definition.skill_type, "value",
                        runtime.definition.skill_type)
            ):
                continue
            effect_slot = getattr(effect, "skill_slot", None)
            if effect_slot:
                # SkillSlot 是 IntEnum（INHERENT=0，LEARNED_*=1/2）。
                slot_value = int(runtime.skill_slot) if runtime.skill_slot is not None else None
                slot_kind = (
                    None
                    if slot_value is None
                    else ("INHERENT" if slot_value == 0 else "CARRIED")
                )
                if effect_slot != slot_kind:
                    continue
            total += float(getattr(effect, "rate", 0.0) or 0.0)

    # 上下限（v4.61）：作用在全部发动率增减之后的最终值上。
    if modifiers:
        if modifiers.get("floor") is not None:
            total = max(float(modifiers["floor"]), total)
        if modifiers.get("cap") is not None:
            total = min(float(modifiers["cap"]), total)
    return min(1.0, max(0.0, total))

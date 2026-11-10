# -*- coding:utf-8 -*-
"""action_specs - JSON 扩展动作与触发器的静态模型。

这些模型只描述“做什么”，执行由 ``action_executor`` 负责。
``damage`` / ``state`` / ``recovery`` 仍沿用 ``config`` 中的旧模型；
本模块补充属性修改、偷取、条件分支、随机重复、触发器与目标组。
"""

from __future__ import annotations

from dataclasses import dataclass, field

# 状态施加概率的条件加成来源。
# ADVANCEMENT：按武将进阶数加成，禁止使用 star 作为别名。
# TARGET_STATE：按被施加状态的目标当前持有的状态加成。
BONUS_SOURCE_NAMES = ("ADVANCEMENT", "TARGET_STATE")
BONUS_STACK_MODE_NAMES = ("ONCE", "PER_STACK")


@dataclass(frozen=True, slots=True)
class BonusSpec:
    """状态施加概率的条件加成。

    最终施加概率 = ``chance × chance_scaling + chance_bonus × 进阶数``
    ``+ Σ bonus.amount``，然后执行 ``chance_cap`` 并 clamp 到 [0, 1]。
    """

    source: str
    amount: float
    # 仅 TARGET_STATE 使用：检查目标身上该状态的层数。
    state_id: str | None = None
    # 仅满足该位置的拥有者才计入本条 bonus；None 表示不限制。
    required_owner_position: str | None = None
    # TARGET_STATE 的层数口径：ONCE 有任意一层只加一次；PER_STACK 每层各加一次。
    stack_mode: str = "ONCE"


@dataclass(frozen=True, slots=True)
class AttributeActionSpec:
    """对目标施加固定值/百分比属性修改。"""

    target_mode: str
    attribute: str
    amount: float
    mode: str = "flat"
    scaling: object | None = None
    duration_rounds: int = 1
    duration_min: int | None = None
    duration_max: int | None = None
    duration_phase: str | None = None
    max_stacks: int | None = None
    stack_group: str | None = None
    cap: float | None = None
    chance: float = 1.0
    removable: bool | None = None


@dataclass(frozen=True, slots=True)
class StealActionSpec:
    """从目标偷取若干属性并加给施法者。

    ``recipient`` 提供目标模式时，偷取所得改为加给该目标（单名我军），
    总量为各目标成功偷取量之和；缺省仍加给施法者本人。
    """

    target_mode: str
    attributes: tuple[str, ...]
    amount: float
    scaling: object | None = None
    duration_rounds: int = 2
    duration_phase: str | None = None
    max_stacks: int | None = None
    stack_group: str | None = None
    cap: float | None = None
    chance: float = 1.0
    recipient: str | None = None


@dataclass(frozen=True, slots=True)
class TransferActionSpec:
    """把状态从来源单位转移到接收单位（移除原实例并在新持有者上重建）。

- ``state_ids``：按状态 ID 精确筛选；``side``：按 buff/debuff 分类筛选，二选一；
- ``kinds_min`` / ``kinds_max``：从命中的状态种类中随机抽取 N 种（0 = 全部）；
- 转移后状态持续 ``duration_rounds`` 回合，来源实例随即移除。
    """

    source_mode: str
    target_mode: str
    state_ids: tuple[str, ...] = ()
    side: str | None = None
    kinds_min: int = 0
    kinds_max: int = 0
    duration_rounds: int = 1
    chance: float = 1.0


@dataclass(frozen=True, slots=True)
class GroupActionSpec:
    """先选目标，再对每个目标执行同一组动作。

    ``chance_scaling`` / ``chance_cap`` 用于“50% 概率（受智力影响）”型
    整组判定；``inherit_target`` 为 true 时跳过自身目标选择，直接沿用
    外层动作传入的强制目标（用于嵌套在 group 内做“同一目标的整组判定”）。
    """

    target_mode: str | None
    actions: tuple[object, ...]
    target_count_min: int = 1
    target_count_max: int = 1
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    inherit_target: bool = False


@dataclass(frozen=True, slots=True)
class RepeatPerDotTypeActionSpec:
    """按敌方全体持有的持续性伤害状态类别数重复执行内部动作。

    类别数 = 敌方全体存活单位身上 DOT 状态（灼烧/水攻/中毒/溃逃/沙暴/
    叛逃）的不同 state_id 种类数；为 0 时不执行。用于“敌军每有一类
    持续性伤害状态……”（如兴云布雨）。
    """

    actions: tuple[object, ...]
    side: str = "ENEMY"
    chance: float = 1.0


@dataclass(frozen=True, slots=True)
class RepeatActionSpec:
    """随机重复执行 1–N 次内部动作。"""

    actions: tuple[object, ...]
    min_times: int = 1
    max_times: int = 1
    chance: float = 1.0


@dataclass(frozen=True, slots=True)
class ConditionalBranchSpec:
    """条件分支；按声明顺序取第一个匹配分支。

    ``retarget: true`` 时分支动作不受遍历目标限制，由各动作自行选择目标
    （例如火烧连营在遍历自身的分支里对“敌军随机单体”施加灼烧）。
    """

    actions: tuple[object, ...]
    has_state: str | None = None
    not_has_state: str | None = None
    side: str | None = None
    actor_position: str | None = None
    target_attribute_below_actor: str | None = None
    chance: float = 1.0
    retarget: bool = False


@dataclass(frozen=True, slots=True)
class ConditionalActionSpec:
    """遍历一组单位，并对每个单位执行第一个匹配分支。"""

    iterate: str
    branches: tuple[ConditionalBranchSpec, ...]


@dataclass(frozen=True, slots=True)
class AdvantageStateBranchSpec:
    """按“行动者属性高于多少名敌军”叠一层状态。

    ``condition_attribute`` 用于在多个互斥分支间做取舍：
    仅当 ``compare_attribute`` 严格高于（或按 ``condition_inclusive`` 不低于）
    行动者的 ``condition_attribute`` 时，该分支才参与判定。
    ``independent=True`` 的分支不受互斥选择影响，会单独判定。
    """

    compare_attribute: str
    state_id: str
    target_mode: str = "SELF"
    condition_attribute: str | None = None
    condition_inclusive: bool = False
    independent: bool = False


@dataclass(frozen=True, slots=True)
class AdvantageStateActionSpec:
    """按属性优势给自身/友军叠加状态，并支持无层数时兜底。

    每层数值 = ``layer_value × rate_scaling``，再以 ``layer_cap`` 封顶。
    每个分支最多叠加 ``max_stacks`` 层；所有分支合计实际层数为 0 时，
    执行 ``fallback``。
    """

    branches: tuple[AdvantageStateBranchSpec, ...]
    fallback_state_id: str | None = None
    fallback_target_mode: str = "SINGLE_LOWEST_TROOPS_TEAM"
    layer_value: float = 0.05
    layer_cap: float | None = None
    rate_scaling: object | None = None
    max_stacks: int = 7
    duration_rounds: int = 99
    removable: bool | None = None


@dataclass(frozen=True, slots=True)
class DispelActionSpec:
    """驱散：只作用于增益（buff）。"""

    max: int | None = None


@dataclass(frozen=True, slots=True)
class CleanseActionSpec:
    """净化：只作用于减益（debuff）。"""

    max: int | None = None


@dataclass(frozen=True, slots=True)
class CopyStateActionSpec:
    """把触发器来源状态复制到新目标（用于机鉴先识主将反制）。"""

    target_mode: str
    target_count_min: int = 1
    target_count_max: int = 1
    duration_rounds: int | None = None
    chance: float = 1.0


@dataclass(frozen=True, slots=True)
class NormalAttackActionSpec:
    """执行额外普通攻击；多目标 target_mode 会依次对每个目标各攻击一次。"""

    target_mode: str | None = None
    chance: float = 1.0


@dataclass(frozen=True, slots=True)
class CancelActiveSkillActionSpec:
    """取消当前正在尝试发动的主动战法。"""

    chance: float = 1.0


@dataclass(frozen=True, slots=True)
class TriggerConditionsSpec:
    skill_types: tuple[str, ...] = ()
    source_owner: str | None = None  # SELF / OTHER / ANY
    source_slots: tuple[str, ...] = ()
    control_states: tuple[str, ...] = ()
    min_round: int | None = None
    max_round: int | None = None
    owner_position: str | None = None
    source_carried_only: bool = False
    normal_attack_roles: tuple[str, ...] = ()
    source_is_fastest_ally: bool = False
    target_side: str | None = None
    source_has_state: str | None = None
    source_not_has_state: str | None = None
    # 事件主体相对触发器拥有者的阵营。ALLY 不含自己，TEAM 含自己。
    subject_side: str | None = None  # SELF / ALLY / TEAM / ENEMY
    subject_scope: str | None = None  # SINGLE / GROUP / ALL
    # 仅 subject_scope=SINGLE 时可指定 COMMANDER / NOT_COMMANDER。
    subject_position: str | None = None
    # 可选的事件另一方阵营过滤。
    counterpart_side: str | None = None
    # INHERENT / CARRIED；与旧 source_slots / source_carried_only 并存。
    skill_slot: str | None = None
    # 仅用于伤害类事件。
    damage_source_types: tuple[str, ...] = ()
    damage_types: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TriggerSpec:
    event: str
    actions: tuple[object, ...] = ()
    chance: float = 1.0
    # 每点武将进阶提供的事件触发器概率绝对加成。
    trigger_chance_bonus: float | None = None
    trigger_round: int | None = None
    chance_scaling: object | None = None
    chance_cap: float | None = None
    conditions: TriggerConditionsSpec = field(
        default_factory=TriggerConditionsSpec
    )
    once_per_round: bool = False
    max_fires: int | None = None
    interval: int | None = None
    use_source_as_actor: bool = False
    failure_actions: tuple[object, ...] = ()
    on_max_fires_actions: tuple[object, ...] = ()
    per_target_max_fires: int | None = None
    per_target_actions: tuple[object, ...] = ()

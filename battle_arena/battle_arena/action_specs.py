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
# COLLECTION / DYNAMIC：按武将是否激活典藏 / 动态皮肤加成（一次性，不乘进阶数）。
# TARGET_STATE：按被施加状态的目标当前持有的状态加成（仅 state 动作的 bonus 数组）。
BONUS_SOURCE_NAMES = ("ADVANCEMENT", "TARGET_STATE", "COLLECTION", "DYNAMIC")
BONUS_STACK_MODE_NAMES = ("ONCE", "PER_STACK")

# 进阶/典藏/动态三类"来源加成"数组（activation_chance_bonus、chance_bonus、
# effect_chance_bonus、rate_bonus、trigger_chance_bonus）允许的 source。
RATE_BONUS_SOURCE_NAMES = ("ADVANCEMENT", "COLLECTION", "DYNAMIC")


@dataclass(frozen=True, slots=True)
class BonusSpec:
    """来源加成条目。

    ``ADVANCEMENT`` 的贡献 = ``amount × 武将进阶数``；
    ``COLLECTION`` / ``DYNAMIC`` 的贡献 = 武将已激活典藏 / 动态皮肤时
    ``amount``（一次性，与进阶数无关）；
    ``TARGET_STATE`` 的贡献 = ``amount × 目标身上该状态的层数``
    （仅 state 动作的 bonus 数组支持）。
    最终概率 = ``基准 × scaling + Σ 贡献``，再执行 cap 并 clamp 到 [0, 1]。
    """

    source: str
    amount: float
    # 仅 TARGET_STATE 使用：检查目标身上该状态的层数。
    state_id: str | None = None
    # 仅 TARGET_STATE 使用：多状态"任一"口径——目标持有列表中任意一个状态
    # 即计入（ONCE 只加一次；PER_STACK 按各状态层数合计），与 state_id 互斥。
    # （五雷轰顶"目标若持有水攻或沙暴状态额外+20%"：同持两种也只加一次。）
    state_ids: tuple[str, ...] = ()
    # 仅满足该位置的拥有者才计入本条 bonus；None 表示不限制。
    owner_position: str | None = None
    # TARGET_STATE 的层数口径：ONCE 有任意一层只加一次；PER_STACK 每层各加一次。
    stack_mode: str = "ONCE"


def sum_bonuses(
    bonuses,
    *,
    advancement_stars: int,
    collection_skin: bool,
    dynamic_skin: bool,
) -> float:
    """按武将状态求一组来源加成的总贡献（同 source 多条逐条累加）。"""

    total = 0.0
    for bonus in bonuses or ():
        if bonus.source == "ADVANCEMENT":
            total += float(bonus.amount) * float(advancement_stars or 0)
        elif bonus.source == "COLLECTION":
            if collection_skin:
                total += float(bonus.amount)
        elif bonus.source == "DYNAMIC":
            if dynamic_skin:
                total += float(bonus.amount)
    return total


@dataclass(frozen=True, slots=True)
class AttributeActionSpec:
    """对目标施加固定值/百分比属性修改。

    最终 amount = sign(amount) × (|amount| × scaling + Σ amount_bonus 贡献)
    （施加时冻结）：bonus 贡献跟随 amount 符号，即按"幅度"加深/加强，
    与 rate_bonus 口径一致；再执行 cap 与 floor（``cap`` 为上限
    ``min``、``floor`` 为下限 ``max``——减益写负数 floor 限制最深幅度，
    正向增益不受负数 floor 影响）。
    """

    target_mode: str
    attribute: str
    amount: float
    mode: str = "flat"
    scaling: object | None = None
    amount_bonus: tuple[BonusSpec, ...] = ()
    duration_rounds: int = 1
    duration_min: int | None = None
    duration_max: int | None = None
    duration_phase: str | None = None
    max_stacks: int | None = None
    stack_group: str | None = None
    cap: float | None = None
    floor: float | None = None
    # 施加概率：chance × Σchance_scaling 倍率 → chance_floor / chance_cap
    # （v4.61，所有概率类字段统一写法，求值见 chance.py）。
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None
    removable: bool | None = None
    # 施加组标签（2026-11-26）：同标签的状态申请被当作"同一个状态"——
    # 刚毅/洞察只判定一次、净化/转移整组处理。多属性声明（combat / 数组）
    # 展开出的兄弟动作由解析器自动打上同一标签。
    admission_group: str | None = None


@dataclass(frozen=True, slots=True)
class StealActionSpec:
    """从目标偷取若干属性并加给施法者。

    ``recipient`` 提供目标模式时，偷取所得改为加给该目标（单名我军），
    总量为各目标成功偷取量之和；缺省仍加给施法者本人。
    """

    target_mode: str
    attributes: tuple[str, ...]
    amount: float
    # 数组目标（v4.84）：条目各自选人后按声明顺序拼接（与 group 同原语）；
    # None = 未用数组（单字符串 target_mode）。
    target_entries: tuple | None = None
    scaling: object | None = None
    duration_rounds: int = 2
    duration_phase: str | None = None
    max_stacks: int | None = None
    stack_group: str | None = None
    cap: float | None = None
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None
    recipient: str | None = None
    # 属性选取：缺省 "all"（列表全部）；"random" = 每次执行从 attributes
    # 随机抽取 apply_amounts 种（整次动作抽一次，各目标被偷同一种属性）。
    apply_type: str = "all"
    apply_amounts: int = 1
    # 施加组标签（同 AttributeActionSpec）：多属性偷取缺省同组。
    admission_group: str | None = None
    # mode（v4.83）：flat（缺省，数值）或 percent（比例，按目标当前属性
    # 冻结基数——"偷取 3% 全属性"口径）。
    mode: str = "flat"
    # 逐目标分支（v4.83，操权御衡口径）：该目标偷取落地 / 判定失败后
    # 以 trigger_target=该目标 执行的动作列表；fail_chance 为每个失败
    # 目标执行 fail 分支前再掷的概率（缺省 1.0 不掷）。
    on_target_success_actions: tuple = ()
    on_target_fail_actions: tuple = ()
    fail_chance: float = 1.0
    # v4.87 战报动词：缺省"偷取"；操权御衡口径"夺取"。
    verb: str | None = None


@dataclass(frozen=True, slots=True)
class TransferPriorityStepSpec:
    """伪报优先转移的一步判定（v4.60，雁行阵口径）。

    - ``source``：在这一范围内找 ``state_ids`` 指定的状态（如
      ``TEAM_COMMANDER`` = 主将；``FIXED_ALL_TEAM`` = 我军全体）；
    - ``chance`` / ``chance_scaling`` / ``chance_cap`` / ``chance_floor``：本步
      判定概率及其缩放与上下限（倍率 = ((属性值 + a) / b) × c，与触发器
      chance_scaling 同形；config.AttributeScaling；v4.61 统一写法）。
    """

    source: str
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None


@dataclass(frozen=True, slots=True)
class TransferPrioritySpec:
    """转移动作的「优先状态」判定链（v4.60，雁行阵伪报优先口径）。

    转移执行时按 ``steps`` 顺序逐个判定：某步判定成功且在 ``source``
    范围内找到 ``state_ids`` 状态 → 优先转移该状态并停止；判定成功但
    没找到 → 才进入下一步；任一步判定失败 → 停止，回落普通抽取。
    """

    state_ids: tuple[str, ...]
    steps: tuple[TransferPriorityStepSpec, ...]


@dataclass(frozen=True, slots=True)
class TransferActionSpec:
    """把状态从来源单位转移到接收单位（v4.60 起只负责转出：来源一律
    失去状态；接收方施加被拦截时来源也不保留）。

- ``state_ids``：按状态 ID 精确筛选；``side``：按 buff/debuff 分类筛选，二选一；
- ``kinds_min`` / ``kinds_max``：从命中的状态种类中随机抽取 N 种（0 = 全部）；
- ``priority``：可选的优先状态判定链（雁行阵伪报优先口径）；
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
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None
    priority: "TransferPrioritySpec | None" = None


@dataclass(frozen=True, slots=True)
class TargetEntrySpec:
    """数组目标条目（刀出如霆“自身+随机友军优先张苞”式选人）。

    每条独立解析：``target_mode`` 选人模式；``count`` 人数；
    ``priority_names`` 优先武将名（同队存活的优先者存在则必选，
    否则按模式随机）。
    """

    target_mode: str
    count: int = 1
    priority_names: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class GroupActionSpec:
    """先选目标，再对每个目标执行同一组动作。

    ``chance_scaling`` / ``chance_cap`` 用于“50% 概率（受智力影响）”型
    整组判定；``inherit_target`` 为 true 时跳过自身目标选择，直接沿用
    外层动作传入的强制目标（用于嵌套在 group 内做“同一目标的整组判定”）；
    ``target_entries`` 为数组目标（条目各自选人后拼接），设置时优先于
    ``target_mode``。
    ``target_as_actor``（v4.56，桃园结义口径）为 true 时，组目标作为
    **执行者**执行组内动作——组内动作按各自写的目标重新选人，伤害/治疗
    的属性取执行者，战报显示“执行者 的【战法】对 …”；触发概率仍按原
    施法者判定。仅 group 动作支持。
    """

    target_mode: str | None
    actions: tuple[object, ...]
    target_count_min: int = 1
    target_count_max: int = 1
    # 整组只掷一次（chance_all）；chance_scaling / chance_cap / chance_floor
    # 修饰同一次判定。
    chance_all: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None
    inherit_target: bool = False
    target_entries: tuple[TargetEntrySpec, ...] | None = None
    target_as_actor: bool = False


@dataclass(frozen=True, slots=True)
class RepeatPerDotTypeActionSpec:
    """按敌方全体持有的持续性伤害状态类别数重复执行内部动作。

    类别数 = 敌方全体存活单位身上 DOT 状态（灼烧/水攻/中毒/溃逃/沙暴/
    叛逃）的不同 state_id 种类数；为 0 时不执行。用于“敌军每有一类
    持续性伤害状态……”（如兴云布雨）。
    """

    actions: tuple[object, ...]
    side: str = "ENEMY"
    # 整段只掷一次（chance_all）；兄弟键沿用 chance_scaling / chance_cap /
    # chance_floor（与 group 一致，v4.61）。
    chance_all: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None


@dataclass(frozen=True, slots=True)
class RepeatActionSpec:
    """随机重复执行 1–N 次内部动作。

    ``chance_all`` 为整段重复的总体判定（只掷一次）；``iteration_chance`` 为
    每轮独立判定，某轮判定失败即终止后续重复（七进七出行动开始攻击）。
    两者都支持 ``_scaling`` / ``_cap`` / ``_floor``（``chance_all`` 的兄弟键
    沿用 chance_scaling / chance_cap / chance_floor，v4.61）。
    ``iteration_chance_decay``（v4.63，穷追猛打口径）：每**成功**执行一轮后
    判定概率减去该值（减法）；声明衰减时概率在循环开始求值**一次**
    （含 scaling / cap / floor），后续判定用衰减后的值，不再重算属性倍率。
    """

    actions: tuple[object, ...]
    min_times: int = 1
    max_times: int = 1
    chance_all: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None
    iteration_chance: float | None = None
    iteration_chance_scaling: object | None = None
    iteration_chance_cap: float | None = None
    iteration_chance_floor: float | None = None
    iteration_chance_decay: float | None = None
    # v4.96（疾风骤雨）：每轮子伤害动作的伤害率增量（加法，0.06 = +6pp）。
    # 第 i 击 coefficient = 声明值 + growth × (i-1)；只作用于直接子
    # DamageSpec（嵌套 group 内的 damage 由组内声明控制）。
    iteration_rate_growth: float | None = None


@dataclass(frozen=True, slots=True)
class ConditionalBranchSpec:
    """条件分支；按声明顺序取第一个匹配分支。

    ``retarget: true`` 时分支动作不受遍历目标限制，由各动作自行选择目标
    （例如火烧连营在遍历自身的分支里对“敌军随机单体”施加灼烧）。
    ``has_stack_state`` + ``state_layers_min``（可选 ``stack_group``）：
    目标拥有指定状态的实例数达到下限才匹配（七进七出双计数状态判定）。
    """

    actions: tuple[object, ...]
    has_state: str | None = None
    not_has_state: str | None = None
    has_stack_state: str | None = None
    state_layers_min: int | None = None
    stack_group: str | None = None
    side: str | None = None
    owner_position: str | None = None
    target_attribute_below_actor: str | None = None
    # 施法者兵力比例低于阈值（当前兵力 / 最大兵力，奇兵间道）。
    actor_troops_ratio_below: float | None = None
    # 遍历目标（受击者）受击前的兵力比例严格低于触发事件对方（攻击者）
    # 当前兵力比例（先登死士；受击前兵力 = payload 剩余兵力 + 本次伤害）。
    subject_troops_ratio_below_actor: bool = False
    # 施法者（actor）名字在名单内才匹配（飞熊军董卓统领特判等）。
    owner_names: tuple[str, ...] = ()
    # 施法者性别标签匹配（v4.96 魅惑“自身为女性时”）：FEMALE / MALE，
    # 按 builder 写入 context.metadata 的女性集合判定；缺省不筛。
    owner_gender: str | None = None
    # 施法者携带武器的种类（v5.39 P1「武器种类」）：sword / blade / pole /
    # bow / other 之一或 "none"（未装备武器），字符串 / 数组任一匹配即
    # 通过；按 builder 写入 context.metadata 的武器种类表判定；缺省不筛。
    owner_weapon_kind: tuple[str, ...] = ()
    # 遍历目标的位置匹配（v4.96 肉身铁壁）：COMMANDER / NOT_COMMANDER，
    # 判 iterate 的当前目标（区别于判执行者的 owner_position）。
    target_position: str | None = None
    # 遍历目标为（相对施法者的）敌军中该属性最高的存活单位才匹配
    # （v5.35 闭月：「当目标为敌军武力最高/智力最高」）；并列也算最高。
    target_is_highest_attribute: str | None = None
    # 遍历目标当前兵力 / 最大兵力 严格高于阈值（v4.96 肉身铁壁“兵力高于70%”）。
    target_troops_ratio_above: float | None = None
    # 队伍主将名字在名单内才匹配（v4.96 肉身铁壁“若主将为孙权”）。
    team_commander_names: tuple[str, ...] = ()
    # 敌方持有任一列出状态的不同单位数达到下限才匹配（v4.96 围师必阙
    # “敌军群体（2人）处于溃逃或叛逃状态时”）。空名单 = 不筛。
    enemy_state_holders_min_states: tuple[str, ...] = ()
    enemy_state_holders_min_count: int = 0
    # 我军全员阵营互异才匹配（v4.96 潜龙阵“三名武将阵营均不相同时”）。
    team_factions_all_distinct: bool = False
    # 施法者的任意战法拥有主将效果（声明含 owner_position COMMANDER
    # 分支）才匹配（v4.96 潜龙阵“若我军主将的任意战法拥有主将效果”）。
    owner_skills_have_commander_effect: bool = False
    # 目标持有任意减益状态即匹配（十面埋伏“对有负面状态的敌军”，2026-11-22；
    # 分类复用 removability.state_side：控制/DOT/属性降低/arena 负面/特殊状态）。
    has_debuff: bool = False
    # 回合范围（v4.84，与触发器级同口径：min 含下界 / max 含上界）。
    min_round: int | None = None
    max_round: int | None = None
    # 施放次数范围（v4.92，与触发器级同口径：读 arena_cast_counts 的
    # "{执行者}:{当前战法}" 计数，含当前正在结算的这次施放；梦·威震华夏
    # 恐惧生效概率衰减分支）。
    cast_count_min: int | None = None
    cast_count_max: int | None = None
    # 分支判定概率及其缩放 / 上下限（v4.61 统一写法）。
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None
    retarget: bool = False
    # v5.39（追加项）：true = 条件已匹配但分支概率判定失败时继续尝试后面
    # 的分支（“60% 升级分支 + 无条件兜底分支”写法，五兵之烈弓分支）；
    # 缺省 false = 概率失败即终止本目标的分支尝试（与旧版逐字节一致）。
    # 声明 true 的分支必须同时带 chance（解析期校验）。
    continue_after_chance_fail: bool = False
    # all/any 条件组（2026-11-22）：组内项为扁平条件（不允许嵌套 all/any）；
    # all 全部满足才匹配、any 至少一项满足即匹配（燕人咆哮“缴械或计穷”）。
    all_conditions: tuple["ConditionalBranchSpec", ...] = ()
    any_conditions: tuple["ConditionalBranchSpec", ...] = ()
    # overrides 参数覆盖：解析期把分支声明的字段覆盖合并进模板动作后
    # 重新解析的结果；None 表示无覆盖、执行模板 actions（藤甲兵/先登死士/
    # 飞熊军"分支仅差一个参数"写法）。
    patched_actions: tuple[object, ...] | None = None


@dataclass(frozen=True, slots=True)
class DuelActionSpec:
    """决斗（v4.96 天下无双）：与单体目标轮流向对方普通攻击。

    ``exchanges`` = 每方交锋次数（3 = 双方各普攻 3 次、发起方先出手）。
    每次交锋 = 对方为强制目标的单发普攻（绕过震慑/缴械、不编排连击，
    保留规避/抵御/群攻/突击语义）；任一方阵亡立即终止。
    """

    target_mode: str = "SINGLE_RANDOM_ENEMY"
    exchanges: int = 3


@dataclass(frozen=True, slots=True)
class ConditionalActionSpec:
    """遍历一组单位，并对每个单位执行第一个匹配分支。

    ``template_actions`` 是顶层 ``actions`` 模板：分支既无自带 ``actions``
    也无 ``overrides`` 时，回退执行模板。

    简单形式（2026-11-22）：无 branches 时可用 ``condition_filter``
    （顶层 ``conditions``，支持 all/any 条件组与 ``iterate``）——遍历目标
    逐个判定条件，匹配即执行顶层 ``actions``（燕人咆哮“缴械或计穷”）。

    v5.41：``target_count``（整数或 [min, max] 区间，解析口径与 damage /
    state 动作同）限定遍历目标数，支持「对本次随机选中的 N 个敌军逐个
    判断」；``CHOOSE_N_*`` 这类消费数量的 iterate 模式生效，
    ``SELF`` / ``FIXED_ALL_*`` 等忽略数量的模式写了也按 damage / state
    既有行为在执行期忽略。
    """

    iterate: str
    branches: tuple[ConditionalBranchSpec, ...]
    template_actions: tuple[object, ...] = ()
    condition_filter: ConditionalBranchSpec | None = None
    # v5.41：遍历目标数量（None = 未写，遍历目标数维持 1）。
    target_count_min: int | None = None
    target_count_max: int | None = None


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
    """驱散：只作用于增益（buff）。``max`` 可为 [最小, 最大] 区间，
    执行时随机取人数（追亡夺气“移除 2-4 个增益状态”）。
    ``target_mode``：作用目标（v4.80；缺省 SELF，包在 group 里时由
    group 的目标接管）。"""

    max: int | None = None
    max_min: int | None = None
    max_max: int | None = None
    target_mode: str = "SELF"


@dataclass(frozen=True, slots=True)
class CleanseActionSpec:
    """净化：只作用于减益（debuff）。``max`` 可为 [最小, 最大] 区间
    （v4.97：执行时随机取数量，与 dispel 动作同构）。
    ``target_mode`` 同 dispel（v4.80）。"""

    max: int | None = None
    max_min: int | None = None
    max_max: int | None = None
    target_mode: str = "SELF"


@dataclass(frozen=True, slots=True)
class CopyStateActionSpec:
    """把触发器来源状态复制到新目标（用于机鉴先识主将反制）。"""

    target_mode: str
    target_count_min: int = 1
    target_count_max: int = 1
    duration_rounds: int | None = None
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None


@dataclass(frozen=True, slots=True)
class SettleDotActionSpec:
    """立即结算目标身上指定持续伤害状态的剩余跳数（v4.52 口径）。

    伤害率 = 剩余跳数（duration − 已行动次数）× 单跳伤害率，按施加者
    当前兵力/属性实时现算一笔；``end_state=True`` 时结算后状态按到期
    结束，缺省 False 保留状态、之后照常跳伤。v5.39（P2）：
    ``cap_to_battle_end=True`` 时结算跳数额外按「目标到战斗结束还会
    行动的次数」封顶（战报「剩余 N 回合」用封顶后的数值）。
    """

    state_id: str
    target_mode: str
    target_count: int | None = None
    # v4.97：区间写法 [最小, 最大] 的上限（target_count 承载下限）；
    # 执行时在两者间随机取数。整数写法两者相等。
    target_count_max: int | None = None
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None
    end_state: bool = False
    # v5.39（P2）：true 时结算跳数 = min(实例剩余跳数, 目标从当前时点到
    # 战斗结束还会行动的次数)；缺省 false 维持旧口径（剩余跳数全额）。
    cap_to_battle_end: bool = False


@dataclass(frozen=True, slots=True)
class StackLayerDamageActionSpec:
    """对持有指定状态且层数达标的每个目标结算一次伤害（江天长焰主将重复）。

    层数 = 目标身上该状态的实例数（instance 叠层）。
    """

    state_id: str
    layers_min: int
    target_mode: str
    coefficient: float
    damage_type: str = "STRATEGY"
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None


@dataclass(frozen=True, slots=True)
class RemoveStateActionSpec:
    """移除目标身上指定状态的实例。

    ``count=None`` 移除全部实例；``count=N`` 按施加顺序移除 N 个实例
    （七进七出龙胆“移除 1 层”）。``stack_group`` 可选，只移除该组实例。
    """

    state_id: str
    target_mode: str = "TRIGGER_TARGET"
    count: int | None = None
    stack_group: str | None = None


@dataclass(frozen=True, slots=True)
class RedirectNormalAttackActionSpec:
    """把本次普通攻击的目标锁定为指定目标（NORMAL_ATTACK_START 专用）。

    ``ENEMY_COMMANDER``：锁定敌方主将。v5.35（槊血纵横）起也接受任意合法
    目标模式（如 ``SINGLE_LOWEST_DEFENSE_ENEMY``——「选择敌方统率最低武将」）。
    v5.14 起在「发动普攻」（目标选择之前）触发时只登记意图
    （``arena_pending_attack_redirect``），由 ``apply_normal_attack_target_rules``
    在目标选择时消费：攻击者处于混乱或有生效嘲讽时不生效（嘲讽覆盖锁定），
    否则改指锁定目标并对锁定目标重做援护。
    """

    target_mode: str = "ENEMY_COMMANDER"


@dataclass(frozen=True, slots=True)
class RedirectSkillTargetsActionSpec:
    """锁定本次主动战法（含准备第二段）的敌方目标（ACTIVE_SKILL_BEFORE 专用）。

    v5.08 天下无双（用户口径）：主动战法**只有目标选择敌军时**才锁定——
    敌单体目标改写为敌方主将；敌群体（含随机 N 人）目标集合必含主将；
    友方/自身位点不动。实现经 SkillTargetPolicy 规则适配器
    （required_target_ids + preserve_cardinality），锁写入
    ``arena_skill_target_lock``、由 ``_resolve_and_execute`` 收尾清除
    （准备第一段保留到第二段结算）。
    v5.14（``target_rules``）：只对**随机敌军单体 / 群体**生效（带过滤的
    随机目标算，但主将须在候选池内；敌军全体、明确指向的目标不受影响）；
    优先级 = 混乱 > 挑拨 > 锁定——施放者混乱时不生效，单体与挑拨并存时
    让位给挑拨来源，群体则两者必含。
    """

    target_mode: str = "ENEMY_COMMANDER"


@dataclass(frozen=True, slots=True)
class DistributeStateActionSpec:
    """把 ``total`` 个状态实例按约束一次性随机分配给目标队伍（傲睨王侯）。

    cap 由队伍规模推导（``⌈total / N⌉ + gap``）：最大配额 M 在
    ``[⌈total / N⌉, cap]`` 均匀随机并指派给随机一个目标，其余目标在
    可行组合（两两差 ≤ gap、各自 ≤ M）中均匀随机分配剩余数量。
    实例施加时不带持续时间（消耗型标记状态，由 remove_state 逐层消耗）。
    """

    state_id: str
    target_mode: str
    total: int
    gap: int = 0
    removable: bool = False


@dataclass(frozen=True, slots=True)
class NormalAttackActionSpec:
    """执行额外普通攻击；多目标 target_mode 会依次对每个目标各攻击一次。

    ``attacker``：攻击者覆盖（目标模式字符串，按动作 actor 视角解析），
    用于“令某单位尝试普攻”类效果（垂心万物）；解析失败或攻击者处于
    缴械/震慑时视为尝试失败，不产生攻击、也不触发失败分支。
    """

    target_mode: str | None = None
    attacker: str | None = None
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None


@dataclass(frozen=True, slots=True)
class CancelActiveSkillActionSpec:
    """取消当前正在尝试发动的主动战法。"""

    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None


@dataclass(frozen=True, slots=True)
class ForceCastActionSpec:
    """立刻发动一个主动 / 突击战法（v4.73，胜勇逐寇口径）。

    在 ``target_mode`` 选出的单位所在队伍的全体存活单位的可用战法里均匀
    随机抽一个立即完整结算：跳过发动率、不进准备 / 冷却。``skill_types``
    限定候选类型（ACTIVE / ASSAULT）。被发动的战法造成的伤害与"发动后"
    事件照常派发。选不到可用战法则静默跳过。
    """

    skill_types: tuple[str, ...] = ("ACTIVE", "ASSAULT")
    target_mode: str = "CHOOSE_N_RANDOM_TEAM"


@dataclass(frozen=True, slots=True)
class EchoSkillDamageActionSpec:
    """v5.34（天公）：echo_skill_damage——引用另一条战法定义里第
    ``damage_index`` 个 ``damage`` 动作（按其 actions 树深度优先顺序数，
    从 0 起），以**它当时的数值**（damage_type / coefficient / scaling
    等整套）再结算一次；目标按本动作的 ``target_mode`` 重新选取。

    ``resolved_damage`` 在解析期从本场战法库里的原定义取（用户改原战法
    系数时额外一击自动跟随）；原战法不在本场战法库时为 None——执行时
    静默空转、不报错。归因优先按原战法（装备特技触发器执行时改传原战法
    的 id / 槽位），「主动战法伤害提高」类增减伤同样生效。
    """

    skill_id: str
    damage_index: int = 0
    target_mode: str | None = None
    # 解析期填充的 DamageSpec（config.parse_damage_spec 产物）；原战法
    # 不在库时保持 None。类型标注用 object 避免 action_specs 反向依赖
    # config（DamageSpec 定义在 config.py）。
    resolved_damage: object | None = None


@dataclass(frozen=True, slots=True)
class EchoSkillActionActionSpec:
    """v5.34（连营）：echo_skill_action——按路径引用另一条战法 actions
    树里的一个**已解析好的子动作**，执行期以原战法 id / 槽位为来源、对
    触发器拥有者原样执行（子动作自带的目标 / 分支 / overrides 逻辑照常
    生效——连营引用火烧连营的灼烧段，主将分支 0.98 与可净化随原定义）。

    ``path`` 逐层索引 ``actions`` 元组：``[0, 0]`` = 顶层第 0 个动作（如
    repeat）的第 0 个子动作。路径只能穿过带 ``actions`` 的容器动作
    （repeat / group 等）；``expect_state_id`` 可选——声明时校验解析结果
    是该 id 的状态动作，防止原战法改结构后静默跑偏。原战法不在本场
    战法库时 ``resolved_action`` 为 None（执行期静默空转、不报错）。
    """

    skill_id: str
    path: tuple[int, ...]
    expect_state_id: str | None = None
    # 解析期填充的已解析子动作（如 StateSpec / ConditionalActionSpec）；
    # 原战法不在库时为 None。
    resolved_action: object | None = None


@dataclass(frozen=True, slots=True)
class HealByDamageActionSpec:
    """按伤害量百分比治疗（非攻制胜/锦帆军口径）。

    治疗量 = 伤害来源量 × ratio（``ratio_scaling`` 按指定属性缩放）。
    伤害来源量取最近一次 ``damage`` 动作的实际伤害
    （``metadata["arena_last_action_damage"]``），无动作伤害时回退触发
    事件 payload 的 ``damage``（如 ``DAMAGE_DEALT`` 联动治疗）。
    """

    ratio: float
    target_mode: str | None = None  # 缺省 SELF（施法者自身）
    target_count: int | None = None
    # v4.97：区间写法 [最小, 最大] 的上限（target_count 承载下限）；
    # 执行时在两者间随机取数。整数写法两者相等。
    target_count_max: int | None = None
    ratio_scaling: object | None = None
    chance: float = 1.0
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None


def actor_troops_ratio_below(unit, threshold) -> bool:
    """兵力比例判定（共享实现）：当前兵力 ÷ 最大兵力 **低于** 阈值（严格
    小于）才成立；最大兵力缺失 / ≤0 → 比例按 0 处理（阈值 >0 时成立）。

    触发器条件与 conditional 分支条件 ``actor_troops_ratio_below`` 同一口径
    ——后者在 ``action_executor._branch_matches`` 的内联判定是本函数的
    同实现旧拷贝（该文件不在本轮白名单内，待其切换到本函数）。
    """

    max_troops = getattr(unit, "max_troops", 0) or 0
    ratio = (float(unit.troops) / max_troops) if max_troops else 0.0
    return ratio < float(threshold)


@dataclass(frozen=True, slots=True)
class TriggerConditionsSpec:
    skill_types: tuple[str, ...] = ()
    source_slots: tuple[str, ...] = ()
    control_states: tuple[str, ...] = ()
    min_round: int | None = None
    max_round: int | None = None
    # 从 min_round 起每 round_step 回合触发一次（以寡敌众：第 2/4/6 回合）；
    # 必须与 min_round 搭配。
    round_step: int | None = None
    owner_position: str | None = None
    source_carried_only: bool = False
    source_is_fastest_ally: bool = False
    # 事件主体是己方（含自己）指定属性最高的存活单位（非攻制胜：武力最高）。
    source_is_highest_attribute: str | None = None
    # 普通攻击事件：被攻击者相对触发器拥有者的阵营；伤害事件里兼作事件
    # 另一方的旧式过滤（未写 counterpart_side 时）。
    target_side: str | None = None
    source_has_state: str | None = None
    source_not_has_state: str | None = None
    # 事件主体持有 / 不持有任一控制状态（CONTROL_STATE_IDS，深藏若虚
    # "行动时处于控制状态"口径）。与 source_has_state（单状态）互不互斥。
    source_has_control_state: bool = False
    source_not_has_control_state: bool = False
    # 事件主体（战法施放者 / 普攻攻击者 / 伤害来源或受击者）相对触发器
    # 拥有者的阵营。ALLY 不含自己，TEAM 含自己，ANY 不限。战法发动与
    # 普通攻击事件缺省为 SELF（见 skill_trigger_system.DEFAULT_SELF_EVENTS）。
    subject_side: str | None = None  # SELF / ALLY / TEAM / ENEMY / ANY
    # 事件主体的阵容位置（可选，叠在 subject_side 之上）。
    subject_position: str | None = None  # COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2
    # 可选的事件另一方阵营过滤。
    counterpart_side: str | None = None
    # v4.74：事件"执行者"阵营过滤（event_actor）。治疗类事件
    # （UNIT_HEALED：event_actor=治疗者）用它表达"自身每次造成治疗时"；
    # 其余事件执行者即拥有者，SELF 恒真。
    actor_side: str | None = None  # SELF / ALLY / TEAM / ENEMY / ANY
    # INHERENT / CARRIED；与旧 source_slots / source_carried_only 并存。
    skill_slot: str | None = None
    # 仅用于伤害类事件。
    damage_source_types: tuple[str, ...] = ()
    damage_types: tuple[str, ...] = ()
    # 仅用于伤害类事件：单次伤害实际值 > 阈值才判定。
    damage_threshold: int | None = None
    # 受击者本次实际损兵 ≥ max(100, 其最大兵力 × 比例) 才判定
    # （承天靖世威慑口径，与警戒 690099 阈值公式对齐，含等于）。
    damage_max_troops_ratio_above: float | None = None
    # 仅用于 STATE_STACKS_REACHED：状态 id 与层数阈值。
    stack_state_id: str | None = None
    stack_threshold: int | None = None
    # 可选：只统计 runtime_params.stack_group 匹配的实例（文武双全
    # "武力叠满 5 层"口径——runtime_attribute_bonus 全部同 state_id）。
    stack_group: str | None = None
    # 组内 stack 条件的层数读取对象：缺省 SUBJECT（事件主体）；
    # TRIGGER_TARGET = 触发目标（傲睨王侯：被打敌军是否仍持有破绽）。
    stack_holder: str | None = None
    # 我军主将当前兵种适性等级（S/A/B/C，虚实奇谋适性分支）。
    commander_aptitude: str | None = None
    # 仅当被发动/开始准备的战法是触发器所属战法本身（水淹七军递进）。
    source_skill_self: bool = False
    # v5.34（天公/连营）：事件主体本次「发动 / 开始准备」的战法 id 在列表
    # 内才判定（列表为空则不判定）。与 source_skill_self 同一批事件、
    # 同一取值口径（读发动事件的 runtime.definition.skill_id）。
    source_skill_ids: tuple[str, ...] = ()
    # v5.34（C3 周旋）：事件主体（受击 / 行动单位）当前兵力 ÷ 最大兵力
    # **低于**阈值才成立（0 < x ≤ 1，严格小于）。与 conditional 分支条件
    # 同名同口径（判定走上方共享函数 actor_troops_ratio_below）；无可判定
    # 主体单位的事件 → 不成立。缺省 None = 不判定。
    actor_troops_ratio_below: float | None = None
    # v5.35（龙骧）：事件另一方（counterpart——伤害事件的对侧单位）持有
    # 指定状态才判定。BEFORE_DAMAGE_DEALT 的 counterpart = 本次伤害目标、
    # DAMAGE_RECEIVED 的 counterpart = 攻击者；无 counterpart 的事件
    # （ROUND_START / ROUND_END / 战法发动类）一律不成立。
    counterpart_has_state: str | None = None
    # v5.35（修身）：事件主体（缺省 = 触发器拥有者；ROUND_START / ROUND_END
    # 事件无独立主体）**本回合**发动主动战法（ACTIVE）的次数 ≤ 上限才成立
    # （读 active_skills 的 arena_round_active_casts 账本；修身「本回合未
    # 发动过主动战法」写 0）。缺省 None = 不判定。
    active_casts_this_round_max: int | None = None
    # 条件组（深度限 1，组内只允许扁平条件）：``all`` 组内 AND、
    # ``any`` 组内 OR；扁平字段与两组之间仍是 AND。
    # 七进七出双计数状态判定："any": [stack条件A, stack条件B]。
    all_groups: tuple["TriggerConditionsSpec", ...] = ()
    any_groups: tuple["TriggerConditionsSpec", ...] = ()


@dataclass(frozen=True, slots=True)
class TriggerSpec:
    event: str
    actions: tuple[object, ...] = ()
    chance: float = 1.0
    # 事件触发概率的来源加成数组（ADVANCEMENT / COLLECTION / DYNAMIC）。
    trigger_chance_bonus: tuple[BonusSpec, ...] = ()
    trigger_round: int | None = None
    chance_scaling: object | None = None
    chance_cap: float | None = None
    chance_floor: float | None = None
    conditions: TriggerConditionsSpec = field(
        default_factory=TriggerConditionsSpec
    )
    once_per_round: bool = False
    max_fires: int | None = None
    # v5.34（连营）：判定次数上限——条件满足后、掷概率前计数（无论成败都
    # 占用一次）；用满后触发器不再判定。与 max_fires（成功次数上限）簿记
    # 并列；缺省 None = 不限（既有战法行为不变）。
    max_judgements: int | None = None
    # 每回合最多成功触发次数（整场不限）；None 表示不限制。
    max_fires_per_round: int | None = None
    # 施放次数计数条件（读取 metadata["arena_cast_counts"]）。
    cast_count_min: int | None = None
    cast_count_max: int | None = None
    # 触发器动作的施法者覆盖：COMMANDER → 由拥有者所在队伍的主将执行
    # （密计诛逆/飞熊军口径；重定向，与 owner_position 筛选条件不同）。
    actor_override: str | None = None
    interval: int | None = None
    use_source_as_actor: bool = False
    failure_actions: tuple[object, ...] = ()
    on_max_fires_actions: tuple[object, ...] = ()
    per_target_max_fires: int | None = None
    per_target_actions: tuple[object, ...] = ()
    # event 写数组时绑定的全部事件（同一组动作挂多个时机）；单个事件时为空。
    events: tuple[str, ...] = ()

    @property
    def event_names(self) -> tuple[str, ...]:
        """触发器绑定的全部事件（event 为数组时多于一个）。"""
        return self.events or (self.event,)

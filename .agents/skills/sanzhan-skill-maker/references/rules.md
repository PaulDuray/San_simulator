# 易漏规则详解

> 每条：规则 → 为什么 → 自查方法 → 指南锚点（`guide_section.py show skills <锚点>`）。
> 这些都是 v4.55–v4.74 期间真实造成过"写了不生效 / 实装与描述不符"的地方。
> 与指南冲突时以指南为准，并回头修本文件。

## R1 "受属性影响"的语义——先判断是哪一类（4.4.1）

同一个词组在三类数值上规则**相反**：

| 描述里的话 | 含义 | 写法 |
|---|---|---|
| 伤害（100%，受武力影响）/（受智力影响） | 只是强调类型：兵刃 / 谋略，**不缩放** | `damage_type: WEAPON/STRATEGY`，不配 `scaling` |
| 谋略伤害（受统率影响）、兵刃伤害（受主将统率影响） | 伤害率按该属性缩放 | `scaling`，a/b/c 问用户 |
| …受智力影响，**额外**受智力影响 | 按一个再按一个 | `{"combine":"multiply","factors":[…]}` |
| 受双方智力差 / 统率差影响 | 按属性差缩放 | `INTELLIGENCE_DIFFERENCE` / `DEFENSE_DIFFERENCE` |
| 受武力和智力较高的一项影响 | 类型跟随较高者，不缩放 | `damage_type: HIGHER_OF_ATTACK_AND_INTELLIGENCE` |
| 斩杀 / 无属性伤害 | 只有兵力伤害 | `damage_type: ATTRIBUTELESS` |
| 猛攻 / 兵刃攻击（未写类型） | 默认兵刃 | `WEAPON` |
| 猛攻（受智力影响） | 谋略，不缩放 | `STRATEGY` |
| 治疗率X%（受魅力影响） | 治疗公式内置 | `recovery` + `attribute` + `heal_coefficient` |
| 治疗率X%，受已损失兵力影响 | 按被治疗者已损失兵力加成 | `coefficient_bonus: {meter: troops_lost, scope: TARGET, per_unit, cap}` |

**增减伤倍率、状态施加概率、状态触发概率**默认不参与任何计算——这些数值只要写了"受属性影响"就**必须**配缩放（`rate_scaling` / `chance_scaling` / `effect_chance_scaling`）。旧仁德载世"减伤 4% 受智力影响"就是漏了 `rate_scaling`，影响恒为 0。

描述没有提前声明兵刃 / 谋略、且"受 a 影响"的 a 不是武力 / 智力 → 非法，必须问用户。
持续伤害同理：灼烧 / 水攻 / 中毒 / 沙暴天然取智力，溃逃取武力，都不配 `scaling`。

自查：拆解表里每个"受X影响"都标出属于上表哪一行。

## R2 缩放参数 a/b/c 没有默认值，严禁编造（4.4.1 五）

倍率 = `((属性 + a) / b) × c`。历史返工多来自"该缩放没缩放"和"缩放参数凭感觉填"。确认要缩放后，把属性与 a/b/c 一并列进待确认清单；用户给出之前不写数据。参考形式：`{"attribute": "INTELLIGENCE", "a": 495, "b": 495, "c": 1}`（智力 495 时翻倍）。

## R3 键名各就各位（v4.71 / 4.3 / 5.1）

| 想缩放的量 | 键 |
|---|---|
| 触发 / 施加 / 发动率等概率 | `chance_scaling` |
| 状态生效概率 | `effect_chance_scaling` |
| 增减伤、状态幅度（`rate`） | `rate_scaling` |
| 伤害率 | `scaling` |
| 援护的驱散概率 | `dispel_chance_scaling` |
| 铁索连环治疗比例 | `heal_ratio_scaling` |

- 借用别的通道（如给援护写 `output_scaling`）现在直接报错；
- 顶层简写伤害用 `type`，`effects` / `actions` 里的 `damage` 用 `damage_type`；`damage` 动作上出现不认识的键会报错（`output_scaling` 不是伤害率的键）；
- 简写状态数组是 `apply_states`——写成 `states` 会被静默忽略（奇兵间道就这样丢过一整段效果）；
- `rate_scaling` / `rate_cap` / `rate_floor` 对所有**动作写法**都生效（v4.77 补齐原生路径缩放；v4.79 补 `rate_floor` 下限：`缩放+加成 → 先夹 floor → 再夹 cap → clamp [0,1]`，`floor > cap` 报错——傲睨王侯"受伤增加 15%"不因施放者属性低而跌破下限）。**v4.81 统一执行路径后两条写法一致**：`rate` 缩放族作用于 `spec.rate` 能落进运行参数的状态（增减伤 / 发动率 / 破阵 / 警戒 → `reduction_rate`、倒戈 / 群攻 / 伤害分担 → `ratio`、会心 → `bonus`、转移 → `transfer_rate`、特殊状态由定义接收）；进不了参数的（刚毅 / 明策 / 锦囊 / 免疫 / 急救 / 休整 / 援护 / 持续伤害 / 无幅度普通状态）两条写法都报错；铁索连环的 `rate_scaling` 走反馈因子通道（`rate_cap` / `rate_floor` 两条路径都不读，报错）。状态条目的旧通道 `scaling` / `output_scaling` **两条写法都报错**（`state` 动作 v4.80 起、原生条目 v4.81 起退役），只用专用键；战法顶层 `scaling` 只作为各**伤害条目**的缺省缩放，不再作用于状态条目；
- 增减伤状态（`arena_outgoing_up` 等）只能按伤害类型（`damage_type`）或 `requirement: normal_attack` 筛选，**不能按"主动战法来源"筛选**——"主动战法造成的伤害提高"只能按谋略 / 兵刃伤害近似，并在暂未实现清单里记一笔；
- 概率类字段支持 `X_scaling` / `X_cap` / `X_floor` 三兄弟，写错兄弟键（`chance_ceil`、给 `state` 写 `chance_all`）报错。

自查：`validate_skills.py`；再对照 `references/cheatsheet.md` §6。

## R4 回合范围是条件，不是触发器字段（6.4）

`min_round` / `max_round` / `round_step` 必须写在 `conditions` 里。写在触发器顶层现在直接报错（2026-11-25 前是静默忽略，将门虎女 / 以寡敌众 / 鱼鳞阵 / 非攻制胜的回合限制曾因此全部失效）。`round_step` 须与 `min_round` 搭配：第 2/4/6 回合 = `{"min_round": 2, "max_round": 6, "round_step": 2}`。**v4.84 起分支条件也支持 `min_round` / `max_round`**（与触发器级同口径；"第 N 回合起概率/效果切换"可用 conditional 双分支 + `overrides` 覆盖参数代替拆两条触发器——操权御衡口径；注意 branches 全不匹配 = 什么都不执行，回退分支必须显式写）。

**按回合复制粘贴的触发器要合并**（v5.16 用户规定）：垂心万物 8 条 → 2 条（奇数 / 偶数回合各一条 `round_step`），燕人咆哮 3 条 → 1 条。合并时两条口径：

- 触发器条件命中就会记一条「发动了【战法】」。"某回合起才要求主将"这类**发动资格**要留在触发器条件里，不要下放成分支条件——否则不合格的人也会多出一条没有效果的空发动战报。写法是触发器条件的 `any` 条件组：`{"min_round": 2, "round_step": 2, "max_round": 6, "any": [{"max_round": 4}, {"min_round": 6, "owner_position": "COMMANDER"}]}`（第 2/4 回人人发动，第 6 回合只有主将发动）；
- 两条触发器各自"每回合恰好一条发动"（如高橹连营首回合 / 第 2 回合起）才可以把回合条件下放到分支，合并后仍然是每回合一条发动。

## R5 "主体缺省自己"只适用于战法发动与普攻事件（6.4）

- `ACTIVE_SKILL_*` / `ASSAULT_SKILL_*` / `NORMAL_ATTACK_*`：不写 `subject_side` 时主体是自己；观察他人写 `ALLY`（不含自己）/ `TEAM`（含自己）/ `ENEMY` / `ANY`。
- `DAMAGE_DEALT` / `DAMAGE_RECEIVED` / `UNIT_HEALED` 及行动类事件**不套用缺省**：观察谁必须显式写。只看自己造成的伤害 → `DAMAGE_DEALT` + `subject_side: SELF`；"我军全体受到伤害时" → `DAMAGE_RECEIVED` + `subject_side: TEAM`；"自身每次造成治疗时" → `UNIT_HEALED` + `actor_side: SELF`（`event_actor` 是治疗者）。
- `actor_override: COMMANDER`（改由主将执行）与条件 `owner_position: COMMANDER`（携带者是否主将）是两回事。

## R6 "每回合"类效果的时机（5.4.2、6.4 事件表）

"每回合 / 回合开始 / 第 N 回合"一律用 `ACTION_START_SKILLS`（携带者行动开始时，在其状态结算之后、主动与普攻之前）。`ROUND_START` 是大回合开始（所有人行动前），**仅**描述带"战斗回合"字样时使用。两者在携带者被震慑 / 阵亡时表现不同。写拆解表时把"每回合"译成哪一个标出来让用户看到。

## R7 条件分支自选目标必须 `retarget: true`（6.3）

`conditional` 遍历 `iterate`，分支内动作默认被强制为遍历目标。分支动作要打别的目标（`SINGLE_RANDOM_ENEMY`、`TRIGGER_COUNTERPART`、`FIXED_ALL_TEAM`…）时必须写 `retarget: true`，否则目标被悄悄替换。典型：主将时概率不同的"额外效果"——`branches[0].conditions.owner_position = COMMANDER` + `overrides` 改概率，两个分支都 `retarget: true`。

**强制目标压过动作自己写的 `target`**（v5.16 逐种子对照实测）：触发器顶层的动作挪进不带 `retarget` 的分支后，`damage` 写着 `target: FIXED_ALL_ENEMIES` 也会被打到遍历目标（自己）身上。把触发器动作改写成"模板 + 分支"时，分支原先是触发器顶层动作的，一律补 `retarget: true`。

## R8 突击战法的目标与类型（7.8）

- 突击只在普攻命中后触发；顶层**不写 `target`** = 打触发它的普攻目标（描述明确写随机 / 指定 / 全体时才写）；
- 对敌军全体 → 顶层 `FIXED_ALL_ENEMIES`；此时 `TRIGGER_TARGET` 只指第一个结算目标；
- 突击 `actions` 里 `damage` / `state` 不写 `target` = 本次突击目标（目标已阵亡则跳过、不回落自身）；
- "猛攻"未写类型默认兵刃，"猛攻（受智力影响）"是谋略且不缩放；
- 被 `force_cast` 强制发动的突击不绑定普攻目标：缺省目标的突击打随机敌军。

## R9 状态重施与可移除性（5.1.3、5.1）

- 控制类（震慑 / 计穷 / 缴械 / 混乱 / 虚弱 / 禁疗 / 嘲讽 / 伪报 / 挑拨 / 破坏 / 捕获 / 恐惧）：不可叠加不可刷新，**已持有（含失效中）时再施加无效**；
- 功能类同上，抵御不补次数；持续类新覆盖旧；群攻 / 反击 / 倒戈 / 攻心不同来源叠加、同来源刷新；属性与数值类不同来源叠加、同来源刷新；
- 描述特意声明"可叠加 / 可刷新"才写 `stack_mode: accumulate`（无上限不写 `max_stacks`）/ `refreshable: true`；`max_stacks` 必须与 `stack_mode` 同写，否则报错；
- `removable` 省略时按来源战法类型推导：主动 / 突击 / 指挥 = 可移除，兵种 / 阵法 / 被动 = 不可移除；驱散 / 净化按施放者等级限制；
- 同一战法的相同 `state_id` 条目可以各写不同的 `chance` / `effect_chance`（2026-12-13 实测不再报错）；同一组目标建议保持一致，避免误读；
- 增减伤 `rate` 是正数幅度，方向由 `state_id` 决定；`*_down` 的幅度必须小于 1。

## R10 事件数组可混装任意时机，但各时机按各自规则解释（6.4，v4.76）

`event` 写成数组 = **多条单事件触发器共用动作 / 条件 / 次数上限**。2026-12-02（v4.76）之前只能装 `ACTIVE_SKILL_*` / `ASSAULT_SKILL_*` 6 个，现在任意时机都能混装（胜勇逐寇：`["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER", "DAMAGE_DEALT"]`）。注意：

- 每个时机仍按自己的规则判定：战法发动 / 普攻类事件"主体缺省自己"，`DAMAGE_*` / `UNIT_HEALED` / 行动类**不套用缺省**——混装后要观察"自己造成伤害"必须显式写 `subject_side: SELF`（对发动类事件写 SELF 与缺省等价，可以共用一个条件）；
- 数组含战法发动类事件时，条件里不能再用 `skill_types`（战法类型过滤会同时作用于其它时机，解析报错）；
- `TRIGGER_TARGET` 等事件携带的目标按实际触发的那个时机取（突击"后" = 本次突击目标，伤害后 = 受击者）；
- 同一效果有多个时机入口、描述又说"每回合最多 N 次" → 写成**一条**数组触发器，不要拆成多条（拆开上限各算，计数会偏多）。

## R11 触发上限按触发器计数（6.4）

`max_fires` / `max_fires_per_round` / `per_target_max_fires` 都以**触发器**为单位——`event` 数组算一条，上限跨数组内所有时机合计。同一效果挂两条触发器时，上限是各条各算而非合计（要合计就用数组，见 R10）。重入守卫同理按"触发器 × 时机"：触发器执行自己的动作期间，同一时机不会再触发它（防无限递归），数组里的其它时机照常触发。

## R12 "随机单体 / 群体 N 人"的写法（3、6.3）

- "我军随机单体"在 `state` 等动作上写 `target: CHOOSE_N_RANDOM_TEAM` + `target_count: 1`——`SINGLE_RANDOM_TEAM` 只是 `group` 的目标名，状态动作不认；
- "2-3 人"写 `target_count: [2, 3]`：v4.97 起所有动作（`damage` / `state` / `recovery` / `heal_by_damage` / `settle_dot` / `group`）都支持区间随机取数，不必再为此包 `group`；`CHOOSE_N_*` 目标在 `damage` / `state` 动作上用**复数**（`CHOOSE_N_RANDOM_ENEMIES`），单数只有 `group` 接受（v4.80 实测更正）；
- 人数固定时直接写整数；`repeat` 想写死次数用 `min = max`，避免随机次数截断连锁；
- "每个目标各自判定概率"在 `state` 动作上写 `chance`——`ALL_SINGLE_*` 与 `FIXED_ALL_*` 两种目标下都是**逐目标各掷一次**（v4.80 实测；语义表达用 `ALL_SINGLE_*` 更明确）。整组只掷一次的是 `group` / `repeat` 的 `chance_all` 与触发器级 `chance`；不要用 `repeat` 壳包 `chance_all` 来表达"X% 概率对全体施加、每人各自判定"（那是中了全体都中）。

## R13 累计量加成 `coefficient_bonus`（4.1、5.5）

`{meter, scope, per_unit, cap, consume}`：`meter` 是累计量（造成伤害、受到伤害、治疗量、已损失兵力等 9 种）；`scope: UNIT` 锚执行者、`TEAM` 锚队伍（换"统率最高者"不清零）、`TARGET` 仅治疗动作（被治疗者）；`consume: true` 表示本次用"触发前读数 − 上次记录"的增量并记账。`troops_lost` 是即时量，不进账本、不能 `consume`。系数问用户。

## R14 条目顶层未知键被静默忽略；条目内部的未知键会报错

`parse_skill_spec` 只读取已知字段，**顶层**写错键名不会有任何报错——触发器 / 伤害 / 条件里的未知键才报错。唯一例外是把唯一的效果字段也写没时会报"至少需要 … 中的一项"。所以：改完数据必跑 `validate_skills.py`（第 3 项专门查这个）；主库条目也不要写 `description` / `source` / `sources` / `source_title` / `library_group`（它们属于 `skill_config.json`）。v4.78 起**状态条目与治疗条目**的未知键也会报错（`未知状态键：…` / `未知治疗键：…`，原生写法与动作两条路径都生效）——傲睨王侯的 `floor`、经天纬地 / 先登死士状态条目上的 `stack_group` 两类死键就是它抓出来的。

## R15 指挥 / 被动 / 兵种 / 阵法的执行方式（2.1、7.3、7.4）

- 这四类的顶层 `actions` **不会自动执行**；效果一律写 `triggers[].actions`。"战斗中…"类常驻效果挂 `PRE_BATTLE_SKILL`（战前，早于指挥阶段；兵种 / 阵法 / 指挥都用它）或 `BATTLE_START`（所有指挥之后）；
- 指挥战法受伪报压制（持有伪报期间其回合内触发器停发）；战前效果先于敌方伪报落地是合法顺序；
- 兵种 / 阵法固定战前 100% 结算，不能写 `activation_chance` / `preparation` / `cooldown_rounds`；`effects` 六种类型都可写（被动 / 指挥在战前准备结算、突击在普攻命中后，2026-12-13 实测）；`preparation` 仅 ACTIVE。

## R16 读数口径与无属性伤害的边界（4.4.1 二、四）

- 伤害、概率、治疗、选人、属性比较一律读**实时属性**（含增减状态）；v4.87 起无例外——属性增减 / 偷取的增减数值缩放也读实时（差值类读双方实时差）；
- `ATTRIBUTELESS`：基础伤害只有兵力伤害（兵力 ≤ 2000 → 兵力/2；> 2000 → ceil(log2(兵力) × 100)），会心 / 奇谋 / 倒戈 / 攻心不生效、只匹配兵刃 / 谋略的类型增减伤不生效；任何位置的 `damage` 都可写（动作、顶层简写与 `effects` 内联，v4.81 起一致；持续伤害状态不支持），不能配 `attacker_attribute`。

## R17 全队兵种与战法类型约束（9.3）

TROOP 需全队基础兵种一致并写 `required_troop_type` + `special_troop_id`；FORMATION 需全队兵种都在 `applicable_troop_types` 里；有谋略伤害时所有参战武将都要有智力（否则"缺少 intelligence"）；DOT 必须写 `continuous_damage_coefficient`；伤害分担 `damage_share` 必须写 `rate` 且施加给队友。

## R18 原生写法与动作写法已统一（6.2.1，v4.81；2026-12-13 实测复核）

原生写法 = `damage` / `apply_states` / `recovery` / `effects` / `prepare_effects`；动作 = `actions` / `triggers[].actions` 里的 `state` / `damage` / `recovery`。**v4.81 起原生简写在构建期翻译成动作，由 `ActionExecutor` 统一执行**——v4.78 / v4.80 那条「原生写法只支持简单效果，动作专属键写了报错」已经作废。2026-12-13 逐个实测，下面这些键在原生简写里都能解析并运行：

- 状态：`stack_mode`（accumulate / instance）与 `max_stacks`、`state_ids` 多候选（+ `apply_type`，可带逐条 `target`）、`target_names` / `target_attribute_below_actor` / `admission_group` / `bonus`、`rate_count`、`rate_scaling` / `rate_cap` / `rate_floor`、`uses`、`removable`；原生施加 `gang_yi` / `ming_ce`（含 `effect_chance_scaling`）；
- 伤害：`attacker_attribute` / `additive_*` / `coefficient_bonus` / `ignore_defense`、`ATTRIBUTELESS` / `HIGHER_OF_ATTACK_AND_INTELLIGENCE` / `MATCH_INCOMING` 类型、多属性 `scaling`（数组 / `combine`）、`*_DIFFERENCE` 属性差缩放；
- 治疗：固定量 `amount` 或治疗率公式（`heal_coefficient` + `attribute` + `source_troops`），可带 `coefficient_bonus`；
- 概率类的 `chance_scaling` 也可写 `*_DIFFERENCE` 属性差缩放。

两条写法现在只剩这些差别：

- **键名形态**：原生伤害用 `type`（`damage_type` 也接受），`effects` / 动作里用 `damage_type`；原生状态写 `expires_round`（`duration` 也接受），两者都只收整数；`state` / `attribute` / `steal` 动作的 `duration` 可写 `[min, max]` 区间；
- **顶层 `target_count` 只收整数**（写区间构建期报 `CHOOSE_N target_count must be an int`）；区间只有 `damage` 动作与 `group` 支持，`state` / `recovery` 动作写区间静默忽略；
- **顶层简写 `dispel` / `cleanse` 不读 `target`**（作用于战法本次选中的目标）；要指定目标用动作写法 `{ "type": "dispel", "max": 2, "target": "FIXED_ALL_ENEMIES" }`（动作缺省 `SELF`）；`cleanse` 动作的 `max` 只收整数；
- **两条写法都报错的**：状态条目的旧通道 `scaling` / `output_scaling`；持续伤害条目写缩放（跳伤系数两条路径都不按属性缩放）；给「运行参数不读取 `rate`」的状态（急救 / 休整 / 刚毅 / 明策 / 免疫 / 援护等）写 `rate_scaling`（铁索连环的 `rate_scaling` 只进反馈因子，`rate_cap` / `rate_floor` 不读）；`uses` 写在增减伤八向 / 最终四向 / 会心 / 奇谋与抵御 / 警戒之外的状态上；分摊 `damage_split`；`transition_states` / `own_states` / `remove_states`；无属性伤害配 `attacker_attribute`；
- `removable` 两条写法都按声明值生效（省略时按来源战法类型推导：主动 / 突击 / 指挥 → 可移除，其余 → 不可移除）。

**取舍**：「打一段伤害 + 挂一个状态」且状态跟着伤害目标走（突击类的"并使其 XX"、描述写明"对受到伤害的目标"）→ 写成 `damage` 的 `follow_up`（v5.15 库内口径：当锋摧决 / 速乘其利 / 暴戾无仁 / 勇冠三军 / 止戈为武 / 摧锋断刃 / 梦·威震华夏）；目标独立、被规避也要判定的"随后施加"才用原生简写并列（`damage` + `apply_states`）。叠加、多候选、逐目标条件、治疗率公式、按累计量加成现在原生也能写。只有需要**几个效果打同一批目标**（或要 `target_as_actor` / `chance_all` 这类控制）时才包 `group`——例如将门虎女 = `group{ target, target_count, actions:[damage, state] }`，由 group 统一选目标；不要拆成两处各选各的目标。

**附加动作的概率与立即结算（v5.40）**：原文「并有 X% 概率立即结算受到伤害的敌军的 XX」是**整批一次判定**（原文无「独立判断」字样）：写 `damage` 动作的 `follow_up_chance`（0–1；兄弟键 `follow_up_chance_scaling`/`_cap`/`_floor`，须与 `follow_up` 同写、否则报错），目标循环前对本次动作判定一次——中了每个**实际受伤单位**（护卫转移后为护卫来源；被抵御照常执行、被闪避不执行）各执行一次 `follow_up`、同一单位承接多次只执行一次；未写该键则逐伤害执行、不去重。`settle_dot` 已进白名单，写在 `follow_up` 里即结算实际受伤者的持续伤害（范式：大陨石术陨石段）。

指南锚点：`guide_section.py show skills 6.2.1`。

## R19 分支只差参数 → 一律「顶层 actions 模板 + overrides」（6.3.1，v5.16 用户规定）

**规则原话**：只要分支不是改变了整个动作而是只改变部分参数的，一律用 branches + overrides 写法；只有 100% 确认 branches + overrides 满足不了的才拆开写。起因：v5.15 把梦·威震华夏写成 5 个各带完整 `actions` 的分支，彼此只差恐惧概率——"重复的代码看着非常不优雅"。`validate_skills.py` 第 6 项会把「两个分支各带 `actions` 且动作类型序列相同 / 只差末尾动作」报成问题。

- **嵌套寻址**（v5.16）：键以模板动作序号开头，可带路径——`"1.follow_up[1]": {"effect_chance": 0.75}`、`"1.rate_scaling": {"a": 300}`、`"1.actions[2].follow_up[1]"`；序号一律 1 起；
- **null 删除**（v5.16）：值为 `null` = 删除被寻址的对象——整条动作 `"1": null`、一个键 `"1": {"follow_up": null}`、列表元素 `"1.actions[3]": null`。删除按原模板位置寻址不串位，不能删光全部模板动作；
- 模板深拷贝后合并，嵌套补丁不污染模板；补丁仍不能改 `type`；分支 `overrides` 与分支 `actions` 互斥；
- **什么算"动作整体不同"**（才保留各带 `actions`）：动作类型不同（垂心万物 combo 分支的 `normal_attack` vs `damage`）、是两个完整的不同效果（先登死士偷属性 vs 压制发动率）。同一个 `state` 动作换 `state_id` 算"只差参数"（藤甲兵 / 奇兵间道）；
- **保留动作模板 + 分支 overrides 时**：分支原先是触发器顶层动作的要补 `retarget: true`（R7）；发动资格留在触发器条件（R4）；
- **行为必须逐字节不变**：改写后跑逐种子对照（`tests/test_branch_overrides_rewrite_v516.py` 的 `--print` 可重算期望值，摘要变了先归因）。不要用 `repeat`（`min = max`）合并相同的动作块——`randint` 上下界相等也消耗一次随机数。

**按回合重复一律触发条件块；主将缩放 = c:0/c:1（2026-12-20 用户立规，姜维义胆雄心范式）**：

- 同一战法不同回合 / 时机的**重复效果一律用触发条件块合并**（`min_round` / `max_round` / `round_step` 写 `conditions`），**不写重复条目**——义胆雄心的奇 / 偶回合两段效果就是两个 `round_step: 2` 触发条件块（`min_round` 1 / 2），不是 8 条按回合复制粘贴的条目；
- 分支只差参数（含「非主将不缩放」）→ 延伸 R19：顶层 `actions` 模板 + `branches` + `overrides`；
- **非主将不缩放 = 模板 `scaling` 写 `c: 0`，主将分支 override `c: 1`**（义胆雄心：模板 `{"a": 555, "b": 555, "c": 0}`，`{"conditions": {"owner_position": "COMMANDER"}, "overrides": {"2": {"scaling": {..., "c": 1}}}}`，兜底分支 `{ "retarget": true }`）。

自查：`validate_skills.py` 第 6 项零命中；合并行为改变的（如江天长焰灼烧 / 水攻两次判定合一）先问用户。

## R20 按武器种类分支：装备条目 `weapon_kind` + 条件 `owner_weapon_kind`（6.3.1，v5.39）

「当武将装备不同种类武器时获得不同效果」（五兵之烈口径）：武器条目（`equipment_loadout`）写 `weapon_kind`（`sword` 剑 / `blade` 刀 / `pole` 长兵 / `bow` 弓 / `other` 其余，大小写不敏感、非法值中文报错、每名武将最多一条带它）；分支条件写 `owner_weapon_kind`（字符串或非空数组任一匹配即真，`"none"` 匹配未装备〔含归类表外的武器名〕；主体 = 携带者本人，与 `owner_gender` 同主体；**只有分支条件、没有触发器条件**）。

- 网页端对战按当前数据目录的装备目录（`equipment_catalog.json` 顶层 `weapon_kinds`，40 个武器名与 `names.weapon` 四档不重不漏）**自动带** `weapon_kind`——目录缺失 / 损坏降级为不带键（按未装备）；手写配置直接填；
- 构建期登记 `context.metadata["arena_general_weapon_kinds"]`，查询用 `unit_labels.unit_weapon_kind(context, unit_id)`（未装备返回 `"none"`）；
- 写法：顶层动作模板的目标用 `group` 包住、由组选目标，`conditional` 的 `iterate` 写 `SELF`、分支不写 `retarget`（`retarget: true` 时动作必须自带 `target`，否则空转甚至打到自己）；分支只用 `overrides` 改 / 删步骤（见 6.3.1 末完整示例——已实跑验证四个分支的目标数，`tests/test_doc_examples.py` 固化断言）。

自查：`tests/test_weapon_kind.py` 的形状断言；分支条件键拼错会在解析期报「未知条件字段」。

## R21 概率升级分支必须 `continue_after_chance_fail`；`overrides` 不能追加动作（6.3.1，v5.39）

- 带 `chance` 的分支概率未中时，**缺省即结束本目标的分支尝试**——后面放的「兜底分支」不会生效。「X% 概率升级、不中走兜底」必须在该分支写 `continue_after_chance_fail: true`，且必须与 `chance` 同写（只写它不写 `chance` 解析报错）；
- `overrides` **只能改与删、不能追加动作**：键的动作序号不能超过模板长度（模板 2 个动作写 `"3"` 报「超出 actions 范围」）；要加动作就改顶层模板，或该分支拆开各写 `actions`；分支已有 `actions` 时不能再写 `overrides`；
- 顺带两条易错（既有行为）：降属性想限制幅度用 `floor` 不是 `cap`（执行是 `min(cap, amount)` 再 `max(floor, amount)`——降属性时 `cap` 是保底幅度、`floor` 才是封顶幅度，先例傲睨王侯）；虚弱失手概率是 `weakness` 状态动作的 `block_probability`（0–1，缺省 1.0 = 恒归零旧行为；持有者每次造成伤害逐次掷骰，普攻 / 战法伤害 / 持续伤害跳伤 / 立即结算都经过、无来源伤害不经过；此前只有 `disarm` 支持该键）。

自查：`validate_skills.py`；解析期报错信息都会带 JSON 路径。

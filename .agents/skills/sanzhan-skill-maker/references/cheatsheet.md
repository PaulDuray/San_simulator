# 速查表：字段 / 触发器 / 事件 / 目标 / 动作 / 状态

> 数据来源：`config.py`、`targeting.py`、`report.py` 与 `CUSTOM_SKILLS.md` §2–§6（2026-12-19 核对，v5.14）。
> 这里只给一行说明；细节用 `guide_section.py show skills <章节号>` 读对应章节。
> 权威清单随时可重取：`validate_skills.py --list keys|trigger-keys|events|targets|actions|state-names`。
> 本表与指南冲突时以指南为准，并回头修本表。

下文的命令都写成在 `battle_arena\` 目录下执行，`<skill>` = `.agents\skills\sanzhan-skill-maker`（见 SKILL.md）。

## 1. 战法条目顶层字段（`data/skills.json` 的条目）

| 键 | 适用 | 说明 | 详见 |
|---|---|---|---|
| `name` | 全部 | 显示名（必填） | §2 |
| `type` | 全部 | `ACTIVE`（缺省）/ `ASSAULT` / `PASSIVE` / `COMMAND` / `TROOP` / `FORMATION` | 2.1、§7 |
| `target` / `target_count` | 全部 | 外层目标；未写的效果沿用（逐效果 `target` 不限类型）。`target_count` 只配 `CHOOSE_N_*` 且顶层只收整数（区间只有 `damage` 动作与 `group` 支持） | §3 |
| `damage` / `damages` | 全部 | 简写伤害（单条用 `type`，数组项可用 `damage_type`）；未知键报错；v4.81 起与 `damage` 动作同一套能力（`scaling` / `final_rate` / `coefficient_bonus` / `ignore_defense` / `additive_*` / `ATTRIBUTELESS` 等）；`follow_up` = 附加动作列表（v5.14，见 §5 表下的说明） | 4.1、4.3、6.2.1 |
| `apply_states` | 全部 | 简写状态数组（注意键名是 **apply**_states）；v4.81 起与 `state` 动作同一套能力（`state_ids` / `bonus` / `rate_count` / `uses` / `max_stacks` / `rate_scaling` 等都读取）；旧通道 `scaling` / `output_scaling` 写了报错 | 5.1、6.2.1 |
| `recovery` | 全部 | 简写治疗：固定量 `amount`，或治疗率公式（`heal_coefficient` + `attribute` + `source_troops`） | 5.5、6.2.1 |
| `effects` | 全部六种类型 | 有序效果数组（每项 `state` / `damage` / `recovery`，可逐项写 `target`）；与 `damage` / `apply_states` / `recovery` 互斥 | 6.1、6.2、6.2.1 |
| `dispel` / `cleanse` | | 驱散增益 / 净化减益 | 5.5 |
| ~~`transition_states`~~ | | **v4.81 已退役**（解析期报错；预备形态转换由引擎自动完成） | 5.5 |
| `scaling` | | 顶层缺省属性缩放——**只作用于伤害条目**（v4.81 起不再作用于状态条目） | 4.4 |
| `activation_chance` | 主动 / 突击 | 发动率（兵种 / 阵法禁用）；兄弟键 `_scaling` / `_cap` / `_floor` | 5.1.2 |
| `activation_chance_bonus` | | 进阶等来源的发动率加成数组 | 5.1.1 |
| `preparation` | 主动 | `NONE` / `REQUIRED` | 7.6 |
| `prepare_effects` | 主动（REQUIRED） | 两段式的第一段 | 7.7 |
| `prepare_hasten` | 主动 | 跳过准备概率（对象内写 `chance` + `scaling` / `cap` / `floor`） | 7.6 |
| `cooldown_rounds` | 主动 | 成功发动后的冷却回合 | 9.3 |
| `removable_roll` | | 按等级掷骰决定可否被驱散 / 净化 | 5.1 |
| `level` | | 战法等级（缺省 10；驱散 / 净化的等级判定用） | 5.1 |
| `required_troop_type` / `special_troop_id` | 兵种 | 必填 | 7.2 |
| `applicable_troop_types` | 阵法 | 适用兵种列表 | 7.1 |
| `triggers` | 全部 | 触发器数组——被动 / 指挥的主要实现方式 | 6.4 |
| `actions` | | 过程式动作数组。**被动 / 指挥的顶层 `actions` 不会自动执行**，要写进 `triggers[].actions` | 6.3、2.1 |
| `notes` / `influence_notes` | | 仅限未实现/近似（尚未获同意）/待确认未闭环记录，不参与解析；校准推导、口径记录、版本史不写（v5.26） | — |

- **解析器对顶层未知键静默忽略**（只取上表字段）。写错键名不会有任何提示——每次改完都跑 `python <skill>\scripts\validate_skills.py`。状态条目 / 治疗条目**内部**的未知键则会报错（`未知状态键` / `未知治疗键`；状态条目上的 `stack_group` 没有消费者，同样报错）。
- **原生写法与动作写法已统一**（v4.81；v4.78 的「只支持简单效果」已作废，详见 rules R18）：`damage` / `apply_states` / `recovery` / `effects` / `prepare_effects` 在构建期翻译成动作统一执行，叠加 / 多候选 / 逐目标条件 / `rate_count` / `uses` / 治疗率公式 / `coefficient_bonus` 直接写原生字段即可；需要几个效果打同一批目标时才包 `group`。仍会报错的：状态条目的旧通道 `scaling` / `output_scaling`、持续伤害写缩放、给运行参数不读 `rate` 的状态写 `rate_scaling`、`uses` 写在不支持的状态上、`damage_split`、`transition_states`。
- 主库 `skills.json` 条目**禁止**出现 `description` / `source` / `sources` / `source_title` / `library_group`：介绍、来源、分类一律写到 `data/skill_config.json` 的同 ID 条目（测试库条目仍允许旧写法）。
- `pre_battle_stage` 已废弃（写了直接报错）。战前效果用事件 `PRE_BATTLE_SKILL`。

## 2. 触发器字段（`triggers[]`，20 个；全表 `--list trigger-keys`）

| 键 | 说明 |
|---|---|
| `event` | 事件名；可写成数组 = 多条单事件触发器共用动作 / 条件 / 上限（v4.76 起**任意时机可混装**；各时机仍按各自规则解释，见 rules R10） |
| `chance` + `chance_scaling` / `chance_cap` / `chance_floor` | 触发概率及其缩放 / 上下限（5.1.2） |
| `trigger_chance_bonus` | 来源加成数组（缩放之后相加） |
| `conditions` | 条件对象；**`min_round` / `max_round` / `round_step` 必须写在这里**（写在触发器顶层直接报错）；按回合复制粘贴的触发器要合并成 `round_step`（垂心万物 8 → 2），"第 N 回合起才要求主将"用 `any` 条件组留在触发器层（R4，v5.16）；同一战法不同回合 / 时机的重复效果**一律触发条件块合并，不写重复条目**（2026-12-20，姜维义胆雄心范式） |
| `actions` / `failure_actions` / `on_max_fires_actions` | 判定成功 / 失败 / 达到上限时执行的动作 |
| `cast_count_min` / `cast_count_max` | 按本战法的施放次数门控（`metadata["arena_cast_counts"]`） |
| `trigger_round` | 只在这一回合号触发（整数 ≥ 1；指南未记载，见 `skill_trigger_system.py` 对 `trigger_round` 的判断） |
| `max_fires` / `max_fires_per_round` | 总次数 / 每回合次数上限；**按触发器计数**（数组算一条 → 多个时机合计） |
| `interval` | 两次触发的最小间隔回合 |
| `per_target_max_fires` | 每目标次数上限 |
| `once_per_round` | 每回合只触发一次 |
| `use_source_as_actor` | 以事件主体（`event_actor`）而不是拥有者作为动作施法者 |
| `actor_override` | 改由拥有者队伍的主将执行（如 `"COMMANDER"`；与条件 `owner_position` 是两回事） |

触发器顶层出现上表以外的键 → 解析报错（"未知键"）。

## 3. 事件（32 个）

| 事件 | 时机 | 备注 |
|---|---|---|
| `PRE_BATTLE_SKILL` | 战前阶段（阵法 / 兵种发动时机），早于指挥 | 兵种 / 阵法 / 指挥的"战斗开始时"效果写这里 |
| `BATTLE_START` | 全部战前准备结束（所有指挥战法之后） | |
| `ROUND_START` | 大回合开始，所有单位行动前 | **仅**描述带"战斗回合"字样时使用 |
| `ACTION_START_SKILLS` | **携带者行动开始时**（状态结算后、主动与普攻前） | "每回合 / 回合开始 / 第 N 回合"类**一律用它**（5.4.2） |
| `ROUND_END` | 每回合结束 | "每回合结束" |
| `PREPARE_SKILL_START` / `PREPARE_EFFECTS_FINISHED` / `PREPARE_STARTED` / `PREPARE_FINISHED` | 准备战法：准备开始（发动成功且未被取消后、准备前效果前）/ 准备前效果完成 / 开始准备 / 准备完成（正式效果目标选择前） | 四个都仅拥有者本人；后三个 v5.14 新增。准备回合 = 发动战法 → 准备开始 → 准备前效果 → 准备前效果完成 → 开始准备；跳过准备与强制发动时后三个紧挨着发、同回合走完 |
| `ACTIVE_SKILL_BEFORE` / `_CAST` / `_AFTER` | 主动战法 发动战法（目标选择前，可取消）/ **战法目标发布**（目标确定后、效果前）/ 效果结算完后 | 前 = 唯一可取消的窗口、`redirect_skill_targets` 的作用点；时 = v5.14 起只观察，`TRIGGER_TARGET` 是施放者、本次目标在 payload `target_ids`，准备前效果段与正式段各发一次；后 = 只要发布过目标就发（无论是否命中），准备战法在正式效果结算完才发（v5.14），强制发动同样发 |
| `ASSAULT_SKILL_BEFORE` / `_CAST` / `_AFTER` | 突击战法同上 | "后"的 `TRIGGER_TARGET` 是本次突击目标 |
| `NORMAL_ATTACK_START` / `_BEFORE` / `_AFTER` | 发动普攻（目标选择前；`redirect_normal_attack` 的作用点，v5.14）/ 普攻目标发布（锁定 / 嘲讽 / 援护之后，只观察）/ 命中后 | 命中后：被规避 / 免伤 / 被护卫转移的普攻不触发 |
| `BEFORE_DAMAGE_DEALT` / `BEFORE_DAMAGE_RECEIVED` | 伤害前（**目标确定后、防御判定前**——规避/虚弱/抵御在其后；**护卫转移在它之前**，v5.14） | v5.11 新事件、v5.12 前移（引擎 BEFORE_DAMAGE 拆派）；造成伤害前 ≡ 受到伤害前（同一次派发拆双视角）；`TRIGGER_TARGET`=事件主体（造伤前=攻击者、受伤前=受击者）；**含持续伤害**（dot tick）与**被规避的攻击**；护卫转移局只对护卫来源派发一次（原目标不派发、不掷规避）；此时施加的属性 buff 影响本次伤害公式 |
| `DAMAGE_DEALT` | 伤害结算后（伤害来源） | **不套用"主体缺省自己"**，只看自己要写 `subject_side: SELF` |
| `DAMAGE_RECEIVED` | 伤害结算后（受击者） | "我军全体受到伤害"写 `subject_side: TEAM`（含自己） |
| `UNIT_HEALED` | 治疗结算后（被治疗者；`event_actor` = 治疗者） | "自身每次造成治疗"写 `actor_side: SELF` |
| `ALLY_CONTROL_APPLIED` | 友军被施加控制时 | |
| `ALLY_ACTION_START` / `ALLY_ACTION_END` | 友军行动开始前 / 结束 | |
| `UNIT_ACTION_START` / `UNIT_ACTION_END` | 任意单位行动开始 / 结束 | |
| `SELF_ACTION_START` / `SELF_ACTION_END` | 当前行动者行动开始 / 结束 | |
| `ENEMY_COMMANDER_BEFORE_ACTION` | 敌方主将行动前（流程 7） | v4.66 |
| `STATE_STACKS_REACHED` | 状态层数达到阈值 | 见 5.1.1 |

- 战法发动 / 普攻事件的**主体缺省是自己**；观察他人写 `subject_side`：`SELF` / `ALLY`（不含自己）/ `TEAM`（含自己）/ `ENEMY` / `ANY`。
- 伤害 / 受疗 / 行动类事件不套用缺省，观察谁必须显式写 `subject_side`（行动类事件的主体在事件名里）。
- 常用条件键：`subject_position`、`owner_position`、`target_side`、`counterpart_side`、`skill_slot`（`INHERENT` / `CARRIED`）、`source_has_state` / `source_not_has_state`、`source_has_control_state` / `source_not_has_control_state`、`damage_threshold`、`damage_max_troops_ratio_above`、`damage_types`、`damage_source_types`、`source_is_fastest_ally`、`source_is_highest_attribute`、`commander_aptitude`、`source_skill_self`、`actor_side`（6.4）。
- v4.96 新增分支条件键：`owner_gender`（施法者性别，generals.json `"gender": "FEMALE"`）、`target_position`（遍历目标位置 COMMANDER / NOT_COMMANDER）、`target_troops_ratio_above`（目标兵力比 > 阈值）、`team_commander_names`（主将名字名单）、`enemy_state_holders_min`（`{"states": [...], "count": N}` 敌方持状态人数下限）、`team_factions_all_distinct`（全员阵营互异）、`owner_skills_have_commander_effect`（任意战法含主将效果分支）。
- **分支条件键完整清单（v5.39 按代码核对补全 = `config.py` 的 `_BRANCH_CONDITION_KEYS`，25 个；判定主体分「行动者〔施法者 / 携带者〕」与「遍历目标」两类）**：

  | 键 | 一句话含义与取值 | 主体 |
  |---|---|---|
  | `has_state` / `not_has_state` | 遍历目标持有 / 不持有某状态（状态 id；多状态"或"关系写多分支） | 遍历目标 |
  | `has_stack_state` | 持有该状态的实例数 ≥ `state_layers_min`（缺省 1）；可选 `stack_group` 只数同组实例 | 遍历目标 |
  | `state_layers_min` | 实例数下限（整数 ≥ 1，与 `has_stack_state` 搭配） | 遍历目标 |
  | `stack_group` | 只统计该叠层组的实例（字符串） | 遍历目标 |
  | `side` | 遍历目标相对携带者的关系，**只有** `ALLY` 同队 / `ENEMY` 异队 / `SELF` 是携带者本人（没有 TEAM、ANY；非法值 v5.39 起解析期中文报错） | 遍历目标 |
  | `owner_position` | 行动者位置：`COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`（带潜龙阵时按有效位置判定；非法值 v5.39 起解析期中文报错） | 行动者 |
  | `owner_names` | 行动者名字在名单内（字符串数组，任一命中） | 行动者 |
  | `owner_gender` | 行动者性别 `FEMALE` / `MALE`（v4.96 魅惑） | 行动者 |
  | `owner_weapon_kind` | 行动者携带武器的种类：`sword` / `blade` / `pole` / `bow` / `other` / `none`（未装备），字符串或非空数组任一匹配（v5.39，五兵之烈） | 行动者 |
  | `target_position` | 遍历目标位置 `COMMANDER` / `NOT_COMMANDER`（v4.96 肉身铁壁） | 遍历目标 |
  | `target_attribute_below_actor` | 遍历目标该属性（实时）低于行动者同名属性（属性名同 scaling） | 双方 |
  | `target_is_highest_attribute` | 遍历目标是敌军中该属性最高的存活单位（并列也算；v5.35 闭月） | 遍历目标 |
  | `actor_troops_ratio_below` | 行动者当前兵力 / 最大兵力严格低于阈值（0–1） | 行动者 |
  | `subject_troops_ratio_below_actor` | 受击者**受击前**兵力比例严格低于攻击者当前比例（先登死士；受击触发用） | 双方 |
  | `target_troops_ratio_above` | 遍历目标当前兵力 / 最大兵力严格高于阈值（0–1；v4.96） | 遍历目标 |
  | `team_commander_names` | 我军主将名字在名单内（v4.96） | 队伍 |
  | `enemy_state_holders_min` | `{"states": [...], "count": N}` 敌方持有任一列出状态的不同单位数 ≥ N（v4.96 围师必阙） | 敌方 |
  | `team_factions_all_distinct` | 布尔：我军全员阵营互异（未标注阵营按互异成分；v4.96 潜龙阵） | 队伍 |
  | `owner_skills_have_commander_effect` | 布尔：行动者任意战法声明含主将效果分支（v4.96 潜龙阵） | 行动者 |
  | `has_debuff` | 布尔：遍历目标持有任意减益（十面埋伏口径；分类与净化一致） | 遍历目标 |
  | `min_round` / `max_round` | 当前回合 ≥ min（含下界）/ ≤ max（含上界）；与触发器级同口径（v4.84） | 回合 |
  | `cast_count_min` / `cast_count_max` | 本战法施放次数范围（读 `arena_cast_counts`；分支判定时含本次施放；v4.92 梦·威震华夏） | 行动者 |

- v4.96 新增状态键：`round_decay`（arena 增减伤每回合线性递减）、`share_weapon_reduction(+_scaling)`（damage_share 兵刃承担减免）、`heal_coefficient_scaling`（first_aid/recuperation 治疗系数冻结倍率）、`block_probability`（disarm 每次尝试普攻掷；v5.39 起也适用 weakness——持有者每次造成伤害按概率归零（规避后抵御前判定，不消耗抵御层），0–1、缺省 1.0 = 恒归零旧行为，普攻 / 战法伤害 / 持续伤害跳伤 / 立即结算都经过、无来源伤害不经过、多实例取第一个有效实例）、`iteration_index_min`（repeat 轮序门槛）。潜龙阵主将效果语义走 `_effective_position` 即时计算（不走标记状态）。
- v5.08 新增状态键：`consume_on_hit`（arena_* 增减伤命中即消耗——下一次匹配伤害全层数生效后整个状态移除，"下次普攻/下次受击"一次性蓄力；全额抵御不消耗）。观察他人普攻/施法事件（NORMAL_ATTACK_AFTER 等）必须显式写 `subject_side`（主体缺省只对拥有者本人成立；`subject_side: ALLY` 同队且不含自己）。
- v5.09 新增状态 `escort`（护卫，可驱散）+ 状态键 `redirect_damage_types`（转移类型范围 `["WEAPON"]` 等，缺省全部）：持有者被选择为伤害目标时伤害转移给施加者——**v5.14 起转移在伤害流程入口、「造成/受到伤害前」之前完成**：原目标不掷规避、不触发伤害前，整段流程（伤害前 → 免伤 → 会心 → 规避 → 虚弱 → 抵御 → 结算）只对护卫来源走一遍，按其属性结算；护卫来源自己的规避照常、必中压得住护卫来源的规避；嘲讽 / 锁定 / 援护只定普攻目标，伤害再转移；一次伤害只转移一次（单跳）；群攻锚点与反击判定跟随实际承伤者。区别于援护 guard（仅普攻、目标解析层）。v5.08 的 `share_damage_types` 已随 damage_share 承担一并移除。
- v5.10 新增状态键：`stack_group`（state 动作，仅 arena_* 增减伤——叠层归属组：instance 计数 / remove_state 掉层 / `has_stack_state`+`state_layers_min` 层数条件都只认同组，多来源叠层互不误伤，百战无怯同款）；`consume_on_hit` 扩展到 evasion（规避掷点后无论成败必定移除——「下次受击 X% 规避」一次性，必中/无来源不掷点不消耗；引擎 VENDORED v5.10 批）。恢复率类治疗统一 `heal_coefficient`（200% = 2.0）。
- v5.11 新事件 `BEFORE_DAMAGE_DEALT` / `BEFORE_DAMAGE_RECEIVED`（引擎 VENDORED v5.11 批，**v5.12 派发点前移至目标确定后、防御判定前**）：造成伤害前 ≡ 受到伤害前（同一次派发拆双视角）；含 dot tick（`is_periodic=True`）与被规避的攻击；护卫转移局只对护卫来源触发一次（v5.14 起转移在伤害前之前完成，原目标不触发）——「造成/受到伤害前」类效果（持节镇西三段属性 buff 同款）；此时 attribute 动作落地即 push 重算，**本次伤害即受影响**（v5.13 起 dot 跳的基础伤害用施加时记录值——两侧属性 buff 都不改当次跳基数，但两侧增减伤乘区实时生效）。**v5.12 护卫转移 = 普攻事件结束**：原目标未受到伤害 → 攻击者突击与普攻命中后事件一并不触发（伤害层事件照发；区别于援护改目标后突击照发打援护者）；连击照常（行动开始时获得的第二次普攻机会）。**护卫施加限制（v5.12）**：不可叠加不可刷新（ONCE，已有）+ 护卫来源不可被施加护卫（`ESCORT_SOURCE_PRESENT` 战报「正在护卫他人，无法获得【护卫】」）。**scaling 校准基准公式（v5.11 用户裁决，新武将战法 a/b 换算用）**：`cal = (加点后面板 × 1.2 + 20) × 1.1`（×1.2 盾 S 适性、+20 与 ×1.1 为未来建筑加成预留）；锚点取「无进阶典藏动态 50 级全对应属性加点 → 翻倍」「满进阶典藏动态 → 三倍」两点，`b = cal2 − cal1 = 92.4` 恒定、`a = 2b − cal1 = 184.8 − cal1`，基础值写 floor 保底。
- **目标选择优先级（v5.14，用户口径）**：普攻 = **混乱 > 嘲讽 > 锁定 > 随机敌军**，选定后再做援护（嘲讽覆盖锁定）；战法 = **混乱 > 挑拨 > 锁定 > 原目标模式**，且只对**随机敌军单体 / 群体**生效（`SINGLE_RANDOM_ENEMY` / `CHOOSE_N_RANDOM_ENEMY(IES)` / 带过滤的随机单体——指定的目标须在候选池内；敌军全体、明确指向的目标不受影响）。单体：锁定 a、b 有挑拨 → 打 b；群体：两者必含。施放者混乱时挑拨与锁定都不生效。
- **id 前缀命名规则（v5.10 起，用户定）**：三战普通武将/战法无前缀（zhou_yu / zhen_e_fang_ju）；三战 SP 武将 `sp_`（sp_zhou_yu）、拓战法 `tuo_`（tuo_zhen_e_fang_ju）；率土普通 `st_`（**武将中文名带 ST 前缀**如 ST马超 id=st_ma_chao；战法中文名不带如百战无怯 id=st_bai_zhan_wu_qie）；率土 XP 武将 `xp_`（xp_zhou_yu）；自制内容 `ex_`（EX吕布 id=ex_lv_bu）。

## 4. 目标名（96 个，常用如下；全表 `--list targets`）

| 目标 | 含义 |
|---|---|
| `SELF` | 自己 |
| `SINGLE_RANDOM_ENEMY` / `SINGLE_RANDOM_ALLY` / `SINGLE_RANDOM_TEAM` | 随机 敌军 / 友军（不含自己）/ 我军（含自己） |
| `FIXED_ALL_ENEMIES` / `FIXED_ALL_TEAM` / `FIXED_ALL_ALLIES` | 全体敌军 / 我军 / 友军 |
| `ALL_SINGLE_ENEMY` / `ALL_SINGLE_ALLY` / `ALL_SINGLE_TEAM` | 全体，但**每个目标独立判定**状态概率 |
| `CHOOSE_N_RANDOM_ENEMIES`（复数；`damage` / `state` 动作只认复数，单数只有 `group` 接受）/ `CHOOSE_N_RANDOM_TEAM` + `target_count` | 随机 N 个；"2-3 人"写 `target_count: [2, 3]`（区间仅 `damage` 动作与 `group` 支持；`N` 固定时写整数，`min=max` 的写死可避免随机截断） |
| `CHOOSE_N_DETERMINISTIC_ENEMIES` / `CHOOSE_N_DETERMINISTIC_ALLIES` | 确定性取 N 个 |
| `SINGLE_{HIGHEST\|LOWEST}_{属性}_{ENEMY\|ALLY\|TEAM}` | 某属性最高 / 最低的单体；属性：`ATTACK` `DEFENSE` `SPEED` `INTELLIGENCE` `CHARISMA` `POLITICS` `COMBAT_TOTAL` `TROOPS` `LOST_TROOPS` `APTITUDE` `BUFF_COUNT`（如"兵力最低的我军" = `SINGLE_LOWEST_TROOPS_TEAM`） |
| `SINGLE_ALLY_PRIORITY_COMMANDER` / `SINGLE_ALLY_PRIORITY_NOT_COMMANDER` | 优先主将 / 优先副将 |
| `SINGLE_ENEMY_COMMANDER` | 敌军主将 |
| `SINGLE_ENEMY_SPEED_BELOW_SELF` / `ALL_ENEMIES_SPEED_BELOW_SELF` | 速度低于自身的 一名 / 每名敌军 |
| `TEAM_COMMANDER` / `TEAM_NON_COMMANDERS` | 我军主将 / 全体副将 |
| `TRIGGER_TARGET` | 触发器的事件主体；突击里是本次突击目标（缺省即普攻目标；对全体的突击里只指第一个目标） |
| `TRIGGER_COUNTERPART` | 触发事件的对方（受击触发里 = 攻击者） |

## 5. 动作类型（24 个；全表 `--list actions`）

| `type` | 用途要点 |
|---|---|
| `damage` | 单段伤害；键是 `damage_type`（不是 `type`）；未知键报错 |
| `state` | 施加状态；`rate` / `duration` / `chance` / `effect_chance` / `stack_mode` / `max_stacks` / `removable` / `uses`（生效次数 v4.82：增减伤八向/最终四向/会心/奇谋走框架账本——每笔伤害结算扣 1、incoming 按类型匹配、扣尽移除、重施重置；抵御/警戒走引擎次数；其它族报错）；`rate_per_stack: {state_id, per_stack}`（v4.83）幅度按自身该状态层数加成（加法、施加时冻结）；不读 `scaling` / `output_scaling`（旧通道已退役，写了报错——幅度用 `rate_scaling`）；多候选用 `state_ids` + `apply_type` |
| `recovery` | 治疗：`amount` 固定量，或 `heal_coefficient` + `attribute`（治疗率）；`coefficient_bonus` 按累计量 / 已损失兵力加成 |
| `attribute` | 属性增减：`attribute`（整值保留字 `combat` 四维 / `all` 六维 / `highest`）、`mode: flat\|percent`、`amount` + `scaling` |
| `steal` | 偷属性给施法者或 `recipient`；`apply_type: random` + `apply_amounts` 随机抽属性；`mode: percent` 比例偷取 + `on_target_success_actions` / `on_target_fail_actions` / `fail_chance` 逐目标分支（v4.83）；`target` 写数组 = 与 group 同原语按声明顺序拼接（v4.84，操权御衡口径） |
| `transfer` | 状态转移（**只负责转出**，来源一律先失去）；`state_ids` 或 `side`；`priority` 优先链 |
| `group` | 先选目标再逐个执行 `actions`；`chance_all` 整组只掷一次；`target_as_actor: true` 让组目标当执行者（v4.85 战报：执行者≠携带者时伤害/被抵御/治疗行改「因为{携带者}的【{战法}】的作用，…」句式，执行者=携带者保持原句式）；`inherit_target: true` 沿用外层目标 |
| `repeat` | 随机执行 `min`–`max` 次；`chance_all`（整段一次）/ `iteration_chance`（每轮）+ `iteration_chance_decay`；`iteration_rate_growth`（v4.96 疾风骤雨：每击伤害率加法递增，子 damage 与 group 内一层生效）；子 state 动作 `iteration_index_min`（轮序门槛，第 3/4 击附带效果） |
| `repeat_per_dot_type` | 按持续伤害类别数重复 |
| `conditional` | 遍历 `iterate`，按 `branches` 顺序命中第一个；分支可写 `chance`、`overrides`、`retarget: true`；分支 `conditions` 支持 `min_round` / `max_round`（v4.84，与触发器级同口径；branches 全不匹配 = 什么都不执行，回退分支必须显式写）；分支 `chance` 未中缺省即结束本目标的分支尝试，要「未中走后面兜底」写 `continue_after_chance_fail: true`（v5.39，必须与 `chance` 同写）；`overrides` 只能改与删、不能追加动作（序号不能超模板长度）。**分支只差参数 → 一律「顶层 `actions` 模板 + `overrides`」**（R19，v5.16）：`overrides` 键 = 模板动作序号，可带路径寻址嵌套对象（`"1.follow_up[1]"`、`"1.rate_scaling"`、`"1.actions[2]"`）；值 `null` = 删除被寻址的动作 / 键 / 列表元素；只有动作整体不同才各写 `actions`；**非主将不缩放 = 模板 `scaling` 写 `c:0`、主将分支 override `c:1`**（2026-12-20，姜维义胆雄心范式） |
| `advantage_state` | 按属性优势叠层 |
| `dispel` / `cleanse` | 驱散增益 / 净化减益；支持 `target`（v4.80，缺省 `SELF`，包在 group 里时由组目标接管）、`max` 限每目标数量（整数或 `[min, max]` 区间随机；v4.97 起 cleanse 两层都支持，此前动作写区间静默变不限数量） |
| `copy_state` | 复制触发器来源的状态 |
| `normal_attack` | 额外普攻 |
| `duel` | 决斗（v4.96 天下无双）：与单体轮流互指单发普攻 `exchanges` 次（发起方先手、绕过震慑/缴械、不编排连击、群攻/突击照常触发、任一方阵亡即停） |
| `cancel_active_skill` | 取消正在发动的主动 / 突击（仅 `*_SKILL_BEFORE`） |
| `force_cast` | 立刻发动一个主动 / 突击战法（v4.73） |
| `remove_state` / `distribute_state` | 移除 / 一次性分布状态实例 |
| `stack_layer_damage` | 按目标状态层数结算伤害 |
| `redirect_normal_attack` | 普攻目标锁定敌方主将（仅 `NORMAL_ATTACK_START`，v5.14 起；挂在别的时机报错；攻击者混乱或有嘲讽时不生效） |
| `redirect_skill_targets` | 主动战法敌方目标锁定敌方主将（仅 `ACTIVE_SKILL_BEFORE`；v5.14 起只对随机敌军单体 / 群体生效——敌单体→主将、敌群体→必含主将，敌军全体 / 明确指向 / 友方 / 自身位点不动；混乱 > 挑拨 > 锁定；v5.08 天下无双） |
| `heal_by_damage` | 按伤害量比例治疗 |
| `settle_dot` | 立即结算持续伤害的剩余跳数（v5.40：伤害=冻结单跳数值×剩余跳数，最终减伤只算一次、不重掷会心/奇谋）；`cap_to_battle_end: true`（v5.39）结算跳数按「目标到战斗结束还会行动的次数」封顶 = min(实例剩余跳数, (本回合行动窗口未消耗 ? 1 : 0) + max(0, max_rounds − max(current_round, 1)))，战报 N 用封顶值、封顶 0 跳不出伤害不出说明行、`end_state` 不变；v5.40 起可写在 `damage` 的 `follow_up` 里，结算对象 = 本次伤害的实际受伤者（护卫转移后为护卫来源） |

**动作目标规则**：`damage` / `state` / `recovery` / `attribute` / `steal` 不写 `target` 默认 `SELF`；**突击战法的 `actions` 里 `damage` / `state` 不写 `target` = 本次突击目标**；`group` 必须写 `target`；`conditional` 分支动作自选目标时**必须写 `retarget: true`**（强制目标压过动作自己写的 `target`——触发器顶层动作挪进分支后也要补，v5.16）。

**附加动作 `follow_up`（v5.14）**：写在 `damage` 条目 / 动作里的动作列表，挂在「造成/受到伤害后」——这段伤害真实发生后立即执行，**目标恒继承本次伤害的实际伤害目标**（护卫转移后为护卫来源）。用于“对敌军单体造成伤害**并**使其 XX”；“随后对敌军单体施加 XX”这类目标独立的效果仍写在 `damage` 之外。触发判定同 `DAMAGE_DEALT` 触发器：实际损兵 > 0 或抵御把伤害降为 0 才执行；被规避 / 免伤 / 减到 0 / 执行权被拒不执行，目标被这段伤害打死则跳过；多目标逐个、多段逐段各判一次；顺序在「伤害后」观察者之后。内部动作不能写 `target` / `target_count`、不能再嵌套 `follow_up`，只支持 `damage` / `state` / `recovery` / `heal_by_damage` / `remove_state` / `distribute_state` / `attribute` / `attributes` / `steal` / `transfer` / `dispel` / `cleanse` / `settle_dot`（v5.40；容器与流程类动作报错）。**什么时候必须用（v5.15 用户口径）**：「对 xx 造成伤害，**并**使其 XX」这类状态跟着伤害目标走的突击战法，以及描述明确写「对受到伤害的目标 xx」的战法——状态写进 `follow_up`，不要再用 `damage` + `apply_states` 并列（并列写法被规避也施加）。库内实例：当锋摧决 / 速乘其利 / 暴戾无仁 / 勇冠三军 / 止戈为武 / 摧锋断刃 / 梦·威震华夏；其余同类句式（横扫千军、高橹连营、斩将搴旗等）按用户裁决保持并列。「X% 概率对全体施加、每人各自判定」写在 `state` 的 `chance` 上（逐目标各掷；v5.15 威震华夏缴械 / 计穷即此写法），整组只掷一次才是 `chance_all`。**整批一次判定 `follow_up_chance`（v5.40）**：`damage` 动作写 `follow_up_chance`（0–1；兄弟键 `_scaling`/`_cap`/`_floor`，须与 `follow_up` 同写、否则报错），目标循环前判定一次——中了每个**实际受伤单位**（护卫转移后为护卫来源）各执行一次、同一单位承接多次只执行一次；未写则逐伤害执行、不去重。范式：大陨石术陨石段（随机 2 敌 66.6% 谋略 + `follow_up_chance: 0.333` + 两个 `settle_dot`）。

## 6. 概率与缩放

- 倍率公式：`((属性 + a) / b) × c`，最低 0；`a` 可负，`b > 0`，`c` 缺省 1；`c=0` = 该 scaling 不生效（不缩放直接读原始值，2026-12-20 用户口径，义胆雄心姜维口径）。
- 概率类字段统一写法（v4.61）：基键 `X` + `X_scaling` / `X_cap` / `X_floor`，`最终 = clamp(min(cap, max(floor, X × 倍率 + 加成)), 0, 1)`；`X_scaling` 写 `c:0` 时倍率按 1（不缩放，基值原样参与）。基键一览：触发器 `chance`；状态 `chance` / `effect_chance` / `trigger_chance_odd` / `trigger_chance_even` / `skip_prepare_chance` / `commander_skip_prepare_chance` / `dispel_chance`；各动作 `chance`；`group` / `repeat` 的 `chance_all`（沿用 `chance_scaling`）；`iteration_chance`；战法级 `activation_chance`、`removable_roll.chance`。写错兄弟键直接报错。
- 多属性（v4.72）：单对象 / 裸数组（相加）/ `{"combine": "add"|"multiply", "factors": [...]}`。唯一例外 `pierce_on_damage.chance_scaling` 只收单对象。
- **键名对应**：概率 → `chance_scaling`；状态生效概率 → `effect_chance_scaling`；增减伤 / 状态幅度 → `rate_scaling`（兄弟键 `rate_floor` / `rate_cap`，v4.79 起幅度路径也有下限：`缩放+加成 → 先夹 floor → 再夹 cap → clamp [0,1]`；**v4.81 起两条写法一致**：`spec.rate` 能落进运行参数的状态（增减伤 / 发动率 / 破阵 / 警戒 / 倒戈 / 会心 / 群攻 / 奸雄 / 转移 / 受疗 / 伤害分担 + 特殊状态）原生与动作都生效，进不了的（刚毅 / 明策 / 锦囊 / 免疫 / 急救 / 休整 / 援护 / 持续伤害 / 无幅度普通状态）两条都报错；铁索连环的 `rate_scaling` 只进反馈因子）；伤害率 → `scaling`；援护驱散概率 → `dispel_chance_scaling`；铁索连环的治疗比例 → `heal_ratio_scaling`（仅此状态）。治疗率的属性缩放不需要缩放键：`recovery` 写 `attribute` + `heal_coefficient`，公式内置（4.4.1 表末两行）。借用别的通道会报错；**持续伤害系数不支持属性缩放**（v4.80，条目写 `scaling` / `output_scaling` 报错）
- 属性差：`INTELLIGENCE_DIFFERENCE`、`DEFENSE_DIFFERENCE`、`SPEED_DIFFERENCE`（概率类只有触发器 `chance` 支持）。
- 读数口径：数值一律读**实时属性**（含增减状态）；v4.87 起无例外（增减数值缩放也实时；percent 状态按施加时刻实时换算固定值落地）。
- `0` / `1` 的概率不消耗随机数。

## 7. 常用 `state_id`（66 个，全表 `--list state-names`）

| 类 | `state_id` = 显示名 |
|---|---|
| 持续伤害（必写 `continuous_damage_coefficient`） | `burn` 灼烧、`flood` 水攻、`poison` 中毒、`rout` 溃逃、`sandstorm` 沙暴、`rebellion` 叛逃（v5.40：施加时冻结完整单跳数值、会心判定一次；跳伤=冻结数值×持有者最终减伤，无浮动、转移照搬） |
| 控制（不可叠加不可刷新，含失效中；v4.97 起含恐惧） |
| 功能 | `first_aid` 急救、`recuperation` 休整、`first_strike` 先攻、`sure_hit` 必中、`evasion` 规避、`barrier` 抵御、`insight` 洞察、`gang_yi` 刚毅、`combo` 连击、`counterattack` 反击、`vigilance` 警戒、`defense_pierce` 破阵、`defense_pierce_rate` 部分破阵、`chain_link` 铁索连环 |
| 倒戈 / 攻心 / 会心 | `weapon_lifesteal` 倒戈（兵刃吸血）、`strategy_lifesteal` 攻心（谋略吸血）、`jian_xiong` 奸雄（需 `rate`）、`critical` 会心、`strategy_critical` 奇谋（`effect_chance` 触发概率 + `rate` 加成增量） |
| 伤害改道 | `damage_share` 分担（必写 `rate`）、`cleave` 群攻（`rate` 溅射）、`damage_split` 分摊（**未开放**，写了构建期报错） |
| 增减伤（`rate` 为正数幅度，方向由状态决定；`*_down` 幅度 < 1） | `arena_outgoing_up` 造成伤害增加、`arena_outgoing_down` 造成伤害降低、`arena_incoming_up` 受到伤害增加、`arena_incoming_down` 受到伤害降低、`arena_final_up` / `arena_final_down` 最终造成增减、`arena_final_incoming_up` / `arena_final_incoming_down` 最终受到增减（旧写法 `arena_*_mod`） |
| 发动率 | `arena_activation_up` 发动率增加（`skill_type` 缺省 = 主动与突击都生效）、`arena_activation_down` |
| 特殊 | `fear` 恐惧（v4.97 重分类：负面 + 控制，必写 `effect_chance`；可净化走等级机制、驱散不作用、刚毅 / 洞察一并生效）、`ming_ce` 明策（必写 `effect_chance`）

- `stack_mode`：`refresh`（缺省，不可叠加）/ `accumulate` / `instance`；`max_stacks` 必须与 `stack_mode` 同写；`refreshable: true` 才可刷新。
- 特殊状态定义（`special_states` 段）还有：`settle_mode: keep`（v4.79 虎嗔口径——行动开始只结算未结算层、打标记、不移除；缺省 `remove`）与原语 `damage_rate_taken_up`（受到伤害时**伤害率 + rate**，加法、不进增减伤池、缺省不限类型；虎嗔 = 20% 行动开始结算 + 30%/层伤害率）。
- `removable` 省略时按来源战法类型推导：主动 / 突击 / 指挥 = true，兵种 / 阵法 / 被动 = false。
- 状态重施规则（v4.62）与各种状态的专用参数：`show skills 5.1.3`、`5.2`；更多见 `Guide/状态说明/各种状态详细说明.md`。

## 8. 其他常量

- 伤害类型：`WEAPON` 兵刃、`STRATEGY` 谋略、`ATTRIBUTELESS` 无属性（任何位置的 `damage` 都可写；持续伤害状态不支持；不能配 `attacker_attribute`；v5.13 基础伤害 = 正常兵力伤害项 ×2）；`damage_type: HIGHER_OF_ATTACK_AND_INTELLIGENCE` 类型跟随攻方武力 / 智力较高者。
- 属性名：`ATTACK` `DEFENSE` `SPEED` `INTELLIGENCE` `CHARISMA` `POLITICS` `COMBAT_TOTAL` `TROOPS` `LOST_TROOPS` `APTITUDE` `BUFF_COUNT` `LEVEL`（+ `*_DIFFERENCE`）。
- 阵营值：`SELF` / `ALLY`（不含自己）/ `TEAM`（含自己）/ `ENEMY` / `ANY`。
- 位置值：`COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`。
- 武器种类（v5.39）：装备条目（`equipment_loadout`）的武器条目可带 `weapon_kind`，取值 `sword` 剑 / `blade` 刀 / `pole` 长兵 / `bow` 弓 / `other` 其余（归类表在 `equipment_catalog.json` 顶层 `weapon_kinds`；大小写不敏感、每名武将最多一条；网页端按数据目录自动带、手写直填；未装备 / 表外名 = `none`）。
- `skill_config.json` 条目：`description`（逐字照抄）、`tags`（恰好 8 键：`effect` `damage_type` `damage_state` `target` `scope` `control` `buff` `debuff`，每个是不重复的字符串数组）、`source` / `sources` / `source_title`；自创战法另写 `"library_group": "custom"`、`"source_title": "自定义"`。

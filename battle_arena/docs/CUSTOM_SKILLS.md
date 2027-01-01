# 自定义战法教程

> 本文只讲**战法**。武将基础资料、`general_config.json`/`general_data.json`（v4.98 分离）与升级/进阶请看
> [`CUSTOM_GENERALS.md`](CUSTOM_GENERALS.md)。
>
> 适用范围：`battle_arena` 对战框架，支持 `ACTIVE` / `ASSAULT` / `PASSIVE` /
> `COMMAND` / `TROOP` / `FORMATION` 六种底层战法类型；准备战法和两段式准备是
> `ACTIVE` 的两种写法，教程按八种展示场景分别举例。

---

## 1. 战法写在哪两个文件

| 文件 | 内容 | 是否影响战斗 |
|---|---|---|
| `data/skills.json` | 【三战】战法的 `skill_library` | 是，引擎读取 |
| `data/test_skills.json` | 【测试】战法的 `skill_library` | 是，引擎读取 |
| `data/skill_config.json` | 网页展示用的中文介绍 `description` 与标签 `tags` | 否，只影响网页展示 |

> **测试分类不提供兼容承诺**
>
> - `data/test_skills.json` / `data/test_generals.json` 里的条目**只是验证机制的临时夹具**，不是游戏内容；
> - 规则、字段或语义变更与旧条目冲突时，**直接删除旧条目并按新规则新建**，不写迁移代码、不加兼容分支、不为旧 ID 保留别名；
> - 只有【三战】分类（`skills.json` / `generals.json` / `general_config.json` / `general_data.json`（v4.98 本地）/ `skill_config.json`）需要维护与向后兼容；
> - 单元测试优先用内联最小配置构造场景，不要依赖测试库条目的具体数值。

一个战法最基本的库结构如下：

```json
{
  "skill_library": {
    "demo_slash": {
      "name": "示例·裂阵斩",
      "type": "ACTIVE",
      "activation_chance": 0.4,
      "target": "FIXED_ALL_ENEMIES",
      "damage": {
        "type": "WEAPON",
        "coefficient": 1.15
      }
    }
  }
}
```

- 对象键 `demo_slash` 就是战法 ID，必须唯一；
- 武将通过 `inherent_skill` / `carried_skills` 引用这个 ID；
- 战法可以写在 `skill_library` 中复用，也可以在武将 `skills` 中内联；库写法更适合
  正式数据，本教程默认使用 `skill_library`；
- 如果战法只用于「三战」分类，放进 `data/skills.json`；测试战法放进
  `data/test_skills.json`。

### 1.1 网页介绍与标签：`skill_config.json`

引擎只关心战法效果；网页战法库还会读取 `skill_config.json`：

```json
{
  "schema_version": 1,
  "skills": {
    "demo_slash": {
      "description": "对全体敌军造成兵刃伤害，并有概率施加缴械。",
      "tags": {
        "effect": ["伤害", "控制"],
        "damage_type": ["兵刃"],
        "damage_state": [],
        "target": ["敌军"],
        "scope": ["全体"],
        "control": ["缴械"],
        "buff": [],
        "debuff": []
      }
    }
  }
}
```

- 未展开的战法条目显示标签，展开后显示 `description`；
- 标签分类固定为 `effect` / `damage_type` / `damage_state` / `target` /
  `scope` / `control` / `buff` / `debuff`；
- 没有 `skill_config.json` 条目时，网页会回退到战法 JSON 里的旧 `description`，
  标签为空；
- `skill_config.json` **不能**替代战法效果，它不会被传给战斗引擎。

### 1.2 战法拓印：`tuo_skills.json` / `tuo_skill_config.json`（v5.18；v5.22 交互改版 + 携带限制 + 本地化）

「战法拓印」把**武将自带战法**（`inherent_skill_id` + `inherent_skill_options`，含
多选一候选）一键派生成可携带的「拓版」，不手写 JSON：

- 入口在网页战法库「隐/显」按钮下方「战法拓印」；弹窗动态槽位（已拓框 + 底部
  一个空框，初始无拓印只有空框），点空框进选择页，点候选卡即生成；已拓框右侧
  「更换」覆盖原槽，不提供删除；点已拓框看拓版详情；正文可滚动，拓印/更换后
  视图停留在目标框位置（v5.22）；
- 拓版 = 母本深拷贝，递归整棵条目树把**全部缩放系数 b +100**（a、c 不变——缩放
  对象即同时含字符串 `attribute` 与数值 `b` 的字典，散布在伤害 scaling / 概率
  chance_scaling / 幅度 rate_scaling / 生效概率 effect_chance_scaling 等处）；
  id 加 `tuo_` 前缀、名字「拓·母本名」；
- 口径与库内手工先例 `tuo_zhen_e_fang_ju`「拓·镇扼防拒」一致（其 notes：拓版
  系数 b = 母本 b + 100，a、c 不变）——b+100 使 `(属性 + a) / b` 变小，是
  「拓印可携带」的代价方向；
- 定义落 `data/tuo_skills.json`（`skill_library`），元数据落
  `data/tuo_skill_config.json`（`skills`，介绍复制母本、八键标签、
  `source: "tuo"`）；两个文件与 `skill_config.json` 同结构、独立存储；
- **纯本地（v5.22）**：两文件不进 git、不进更新包，更新换码保留本地版——拓印
  数据只属于当前设备；
- 快照语义：母本后续更新不自动同步到已拓印条目（notes 会留档拓印来源）；
- 拓版是可携带战法，单独归「拓印」分组；**限制（v5.22）：武将不能携带自己
  自带战法的拓版**（如拓·威武并昭对 SP马超不可携带，其他武将照常；服务端
  `build_battle_config` 拒绝 + 选技弹窗置灰「自己的拓印战法不可携带」）。

---

## 2. 战法顶层字段总览

| 字段 | 适用类型 | 说明 |
|---|---|---|
| `id` | 全部 | 战法 ID；库写法通常用对象键，内联写法必填 |
| `name` | 全部 | 显示名 |
| `type` | 全部 | `ACTIVE` / `ASSAULT` / `PASSIVE` / `COMMAND` / `TROOP` / `FORMATION` |
| `target` | 全部 | 默认目标模式；逐效果可覆盖（ACTIVE / TROOP / FORMATION）。**突击战法不写 = 触发本次突击的普攻目标**，只有描述明确随机 / 指定目标 / 对敌军全体时才写（v4.67 / v4.69，见 7.8） |
| `activation_chance` | ACTIVE / ASSAULT | 发动/追击概率，默认 `1.0`；TROOP/FORMATION 固定 100% |
| `preparation` | ACTIVE | `NONE`（默认）或 `REQUIRED` |
| `prepare_effects` | ACTIVE + `preparation: REQUIRED` | 准备前立即结算的第一段效果 |
| `damage` | 全部 | 伤害段；可对象或多段数组 |
| `apply_states` | 全部 | 状态数组；每个状态独立判定 |
| `recovery` | 全部 | 固定治疗量；或按治疗率公式计算（`heal_coefficient` + `attribute` + `source_troops`；2026-11-23 由 `rate` 改名） |
| `effects` | 全部六种类型（2026-12-13 实测：`PASSIVE` / `COMMAND` 在战前准备结算，`ASSAULT` 在普攻命中后，`TROOP` / `FORMATION` 需先满足准入字段） | 统一效果数组，按声明顺序执行；v4.81 起构建期翻译成动作统一执行 |
| `actions` | ACTIVE / ASSAULT / TROOP / FORMATION | 扩展动作：属性、偷取、分组、条件、额外普攻等 |
| `triggers` | 全部（尤其 PASSIVE / COMMAND） | 事件触发器：其他单位行动、回合开始/结束等 |
| `dispel` | 全部 | **驱散**：只移除增益（buff），`max` 限每个目标数量 |
| `cleanse` | 全部 | **净化**：只移除减益（debuff），`max` 限每个目标数量 |
| ~~`transition_states`~~（旧写法 `own_states` / `remove_states`） | 全部 | **已于 v4.81 退役**（主库零用量）：解析期直接报错。预备形态的转换由引擎在 `convert_round` 自动完成（见 5.4.1），不需要该键 |
| `cooldown_rounds` | ACTIVE 等 | 成功发动后的冷却回合数 |
| `required_troop_type` | TROOP | 必填，要求全队使用该兵种 |
| `special_troop_id` | TROOP | 必填，自定义特殊兵种标识 |
| `applicable_troop_types` | FORMATION | 必填且非空，允许的兵种 |
| `scaling` | 全部 | 默认属性缩放；也可写在单个效果里 |
| `activation_chance_bonus` / `chance_bonus` / `effect_chance_bonus` / `trigger_chance_bonus` / `rate_bonus` | 全部 | 来源加成对象数组：`{"source": "ADVANCEMENT" / "COLLECTION" / "DYNAMIC", "amount": 数值}`；ADVANCEMENT 按「amount × 进阶数」累计，COLLECTION / DYNAMIC 在武将激活典藏 / 动态皮肤时各加一次 amount；同 source 多条逐条累加；不写无数值效果，也不支持旧数值简写 |
| `removable_roll` | 全部 | 抗清除掷骰（2026-11-21，功不唐捐口径）：`{"side": "debuff", "chance": 0.7, "min_round": 2}`——该战法持有者每次施加匹配 side 的状态时掷一次 `chance`（可选 `min_round`：当前回合 ≥ 该值才判定，功不唐捐官方"第 2 回合起"门槛），成功则该实例 `removable=False`（不可被驱散/净化），失败不更改；状态 `removable` 本来就是显式 `false` 的不判定；增益（side 不匹配）不受影响；战法被伪报压制期间规则不生效 |
| `prepare_hasten` | 全部 | 准备减回合（2026-11-22，奇兵间道口径，非状态）：`{"chance": 0.75, "scaling": {...}}`——该战法持有者**发动准备战法进入准备时**掷一次骰（可选 `scaling` 按属性缩放概率，如受武力影响），判定成功则本次施放跳过等待、当回合立即完整结算（写战报）；判定在施放那一刻掷，不与锦囊妙计的 `skip_prepare_chance` 状态共用（互不干扰）；当前引擎准备均为 1 回合，"减 1 回合"等价立即结算，多回合准备出现时需重做计数模型 |

### 2.1 六种类型分别什么时候执行

| 类型 | 执行时机 | 能否准备 | 说明 |
|---|---|---|---|
| `ACTIVE` | 自己的行动 | 可以 | 主动战法；最常见 |
| `ASSAULT` | **普通攻击命中后** | 不可以 | 普攻被规避/免伤时不触发 |
| `PASSIVE` | 战前准备阶段一次 | 不可以 | 静态效果/触发器 |
| `COMMAND` | 战前准备阶段一次 | 不可以 | 全队指挥效果/触发器 |
| `TROOP` | 战前兵种阶段一次 | 不可以 | 每队最多 1 个，要求全队基础兵种一致 |
| `FORMATION` | 战前阵法阶段一次 | 不可以 | 每队最多 1 个，要求兵种匹配 |

> `PASSIVE` / `COMMAND` 顶层的 `actions` 不会在战前自动执行（v4.81 仍如此）；
> 这两类使用静态 `apply_states` / `damage` 简写（v4.81 起由战前闸门走统一执行
> 路径结算，见 6.2.1）和 `triggers` 中的动作。`preparation` 只对 `ACTIVE`
> 有意义。

---

## 3. `target`：战法打谁

`target` 可以写在战法外层，也可以写在单个 `damage` / `apply_states` / `effects`
项里；未写的效果沿用外层目标。

| 目标模式 | 含义 |
|---|---|
| `SELF` | 施法者自身 |
| `SINGLE_RANDOM_ENEMY` | 随机一名敌军 |
| `SINGLE_RANDOM_ALLY` | 随机一名友军（不含自己） |
| `SINGLE_ALLY_PRIORITY_NOT_COMMANDER` | 随机一名友军（不含自己），**优先副将**；无其他副将时回退随机友军（2026-11-22，镇扼防拒口径） |
| `SINGLE_RANDOM_TEAM` | 随机一名我军 |
| `FIXED_ALL_ENEMIES` | 全体敌军 |
| `FIXED_ALL_TEAM` | 全体我军（含自己） |
| `FIXED_ALL_ALLIES` | 全体友军（框架兼容写法） |
| `CHOOSE_N_RANDOM_ENEMIES` | 随机 N 名敌军，用 `target_count` 指定 N（`damage` / `state` 动作只认**复数**写法；单数 `CHOOSE_N_RANDOM_ENEMY` 只有 `group` 动作接受——v4.80 实测更正） |
| `CHOOSE_N_RANDOM_TEAM` | 随机 N 名我军，用 `target_count` 指定 N |
| `SINGLE_HIGHEST_<属性>_<ENEMY/ALLY/TEAM>` | 某属性最高的单体 |
| `SINGLE_LOWEST_<属性>_<ENEMY/ALLY/TEAM>` | 某属性最低的单体 |
| `SINGLE_HIGHEST_BUFF_COUNT_ENEMY` | 增益状态最多的单体（含不可驱散增益计入数量；并列随机） |
| `SINGLE_ENEMY_COMMANDER` | 敌军主将 |
| `ALL_SINGLE_ENEMY` | 全体敌军，每个目标独立判定状态概率 |
| `ALL_SINGLE_ALLY` / `ALL_SINGLE_TEAM` | 全体友军/我军，每个目标独立判定 |
| `SINGLE_HIGHEST_LOST_TROOPS_<ENEMY/ALLY/TEAM>` | 当前损失兵力最多 |
| `SINGLE_ENEMY_SPEED_BELOW_SELF` | 速度低于自身的一名敌军 |
| `ALL_ENEMIES_SPEED_BELOW_SELF` | 速度低于自身的每名敌军 |
| `TRIGGER_TARGET` | 触发器/突击的目标：触发器里是事件主体；突击战法里是本次突击目标（缺省即普攻目标）。突击战法 `actions` 中的 `damage` / `state` 不写 `target` 等同于它（v4.67）；对敌军全体的突击里只指向第一个结算目标（v4.69） |
| `TRIGGER_COUNTERPART` | 触发事件的对方单位（受击触发里的攻击者；先登死士偷统率，2026-11-19） |

`<属性>` 可用 `ATTACK` / `DEFENSE` / `SPEED` / `INTELLIGENCE` / `CHARISMA` /
`POLITICS` / `COMBAT_TOTAL` / `TROOPS` / `APTITUDE`。

`target_count` 只用于 `CHOOSE_N_*`，例如：

```jsonc
{
  "type": "group",
  "target": "CHOOSE_N_RANDOM_TEAM",
  "target_count": 2,
  "actions": [
    { "type": "state", "state_id": "barrier" }
  ]
}
```

> `ALL_SINGLE_ENEMY` 与 `FIXED_ALL_ENEMIES` 的差别：前者明确"每个目标分别判定
> 状态概率"。`FIXED_ALL_ENEMIES` 的状态 `chance` 在两条执行路径上**同样是逐目标
> 各掷一次**（v4.80 实测更正，此前文档写"整组只判一次"）；两者当前实际等价，
> 语义表达用 `ALL_SINGLE_*` 更明确。库内实例：威震华夏的缴械 / 计穷（v5.15 起由
> 整队掷一次改为每名敌军各掷一次，主将 65% / 副将 50%）、高橹连营的受到伤害提高
> （每次命中 50%）。

**目标数量随机**（2026-11-22，v4.31；v4.97 扩到全部动作）：动作的 `target_count` 支持
`[min, max]` 区间写法，实际目标数量每次在区间内随机抽取（含两端），
必须搭配 `CHOOSE_N_*` 目标模式（注意用复数 `CHOOSE_N_RANDOM_ENEMIES`）：

```jsonc
{ "type": "damage", "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": [1, 2] }
```

整数与区间不能混用；`group` 动作的 `target_count` 本就支持 `[min, max]` 区间，
`state` / `recovery` / `heal_by_damage` / `settle_dot` 动作的 `target_count` 同样支持整数或区间（v4.97，随机取数，与 `damage` / `group` 同口径）。**条目级**（`apply_states` / `effects` / `recovery[]` / `effects` 内联）维持只收整数。

---

## 4. 伤害参数

### 4.1 最简伤害

```jsonc
"damage": {
  "type": "WEAPON",
  "coefficient": 1.15
}
```

| 字段 | 说明 |
|---|---|
| `type` | `WEAPON` 兵刃（属性伤害取攻方武力/防方统率）；`STRATEGY` 谋略（取攻防智力）；`ATTRIBUTELESS` 无属性伤害（2026-11-28，斩杀口径：基础伤害只有兵力伤害，不吃会心奇谋/倒戈攻心/类型增减伤，见 4.4.1 二）；`HIGHER_OF_ATTACK_AND_INTELLIGENCE` 类型跟随攻方实时武力/智力较高者（解烦卫口径，武力不低于智力为兵刃）；`MATCH_INCOMING` 仅触发器动作（沿用触发事件的受击类型） |
| `coefficient` | 伤害率：`1.0` = 100%；`1.46` = 146% |
| `scaling` | 伤害率按属性缩放（“受a影响/额外受b影响/受xx差影响”的落点，判定见 4.4.1） |
| `attacker_attribute` | 攻方属性覆盖（2026-11-28，为后续特殊战法预留；当前库中无使用者）：基础伤害公式的攻方属性改用该属性（实时值，`ATTACK/DEFENSE/SPEED/INTELLIGENCE/HIGHEST_ATTRIBUTE/HIGHER_OF_ATTACK_AND_INTELLIGENCE` 之一）；防方属性不变；不写时按伤害类型。**描述里的“受a影响”不用它**（用 `scaling`）；与 `ATTRIBUTELESS` 互斥 |
| `final_rate` | 该段伤害的最终增减伤；正数增加、负数减少。原生写法与 `damage` 动作都读取（v4.81 统一执行路径；v4.78–4.80 曾只有原生读取） |
| `ignore_defense` | 无视防御（2026-11-22，承天靖世口径）：基础伤害公式不取防方属性（`DamageDefensePolicy.IGNORE_RELEVANT_TARGET_DEFENSE`，防方按 0 参与）；默认 `false` |
| `additive_damage` | 附加固定伤害（可选） |
| `additive_attribute` | 附加属性（可选；读实时属性） |
| `additive_ratio` | 附加属性比例（可选） |
| `coefficient_bonus` | 伤害系数按「累计量 × 进度」加成（v4.59 重写，替代旧 `metadata_rate_bonus`；任何位置的 `damage` 都消费（`actions` / `triggers` 动作、顶层简写与 `effects` 内联，v4.81 起一致；v4.70 起 recovery 动作也支持））：`{ "meter": 累计量（heal_overflow 溢出治疗量 / heal_dealt 实际治疗量 / heal_requested 名义治疗量 / damage_dealt 造成伤害量 / damage_taken 受到伤害量 / damage_dealt_count 造成伤害次数 / damage_taken_count 受到伤害次数 / state_applied 状态施加次数 / troops_lost 当前已损失兵力（即时量，v4.70））, "scope": "UNIT"（缺省，执行者本人的贡献）或 "TEAM"（所在队伍全体，含已阵亡）；治疗动作另可用 "TARGET"（读被治疗者的量，逐目标计算，v4.70）, "per_unit": 每 1 点累计量增加的系数, "cap": 加成上限, "consume": true = 触发后把本动作进度重置（"触发后重置累计进度"的落点；缺省 false = 只增不减）, "state_id": 仅 meter=state_applied 时必填（要数的状态）, "source_skill": 仅 state_applied 可用：SELF（缺省，只数本战法施加的）/ ANY / 指定战法 ID }`。进度 = 当前读数 − 本动作进度账本读数（下限 0）；账本按（拥有者, 战法槽位, 动作序号, meter, 口径, 过滤条件）独立，多个战法共用同一累计量互不干扰，镜像对局各算各的。典型用法：桃园结义（溢出治疗量 TEAM）与离月（溢出治疗量 UNIT）各自 `consume: true`；飞熊军（实际治疗量 TEAM，v4.59 起按描述触发后重置）；承天靖世（state_applied: intimidation）与密计诛逆（state_applied: arena_final_down，只数本战法施加的）。次数口径：每次实际扣兵计 1 次（多段每段、DOT 跳伤、被抵御与 0 伤都计），被规避不计。**v4.70 扩展**：① 即时量 `troops_lost`（当前已损失兵力 = 兵力上限 − 当前兵力，阵亡按全额）——每次读取即时计算，不走进度账本、不能 `consume`；② 口径 `TARGET`（仅治疗动作）：读**被治疗者**的量，逐目标计算；③ `recovery` 动作支持 `coefficient_bonus`（治疗率 = heal_coefficient + min(cap, per_unit × 进度)，见 5.5）；④ 修正：`consume` 后账本推进到触发前读数（此前误存本次进度，第二次消费起进度虚高） |
| `follow_up` | **附加动作**（v5.14）：动作列表。挂在「造成/受到伤害后」——这段伤害真实发生后立即执行，**目标恒继承本次伤害的实际伤害目标**（护卫转移后为护卫来源），用于“对敌军单体造成伤害**并**使其 XX”这类与伤害目标绑定的效果；目标独立的后续效果（“随后对敌军单体施加 XX”）仍写在 `damage` 之外。触发判定与 `DAMAGE_DEALT` 触发器同口径：实际损兵 > 0 或抵御把伤害降为 0 才执行；被规避、免伤、伤害减到 0、执行权被拒（俘虏）都不执行（例：b 规避了当锋摧决的伤害，伪报就无法施加）；目标被这段伤害打死则跳过；多目标逐个、多段逐段各判一次（写了 `follow_up_chance` 则整批一次判定、按实际受伤者去重，见下）；执行顺序在「造成/受到伤害后」观察者之后。内部动作**不能写** `target` / `target_count`（未写目标即伤害目标），不能再嵌套 `follow_up`（只做一层），只支持简单效果动作（`damage` / `state` / `recovery` / `heal_by_damage` / `remove_state` / `distribute_state` / `attribute` / `attributes` / `steal` / `transfer` / `dispel` / `cleanse` / `settle_dot`（v5.40，立即结算实际受伤者的持续伤害，见 4.1.1））；容器与流程类动作（`group` / `repeat` / `conditional` / `duel` / `normal_attack` / `redirect_*` / `force_cast` / `cancel_active_skill`）配置报错。原生写法（`damage` 条目）与 `damage` 动作都支持：`"damage": { "type": "STRATEGY", "coefficient": 1.82, "follow_up": [{ "type": "state", "state_id": "false_report", "duration": 1 }] }`。**库内实例（v5.15，用户裁决 2026-12-19）**：只把**突击类**战法、以及描述明确写「对 xx 造成伤害，且对受到伤害的目标 xx」的战法绑定到伤害——当锋摧决 / 速乘其利 / 暴戾无仁 / 勇冠三军 / 止戈为武（原生 `damage` 条目）、摧锋断刃（`repeat > group` 里每击的伤害，被规避的那一击不施加降伤）、梦·威震华夏（恐惧写在猛攻伤害的 `follow_up` 里——只作用于受到这次猛攻伤害的目标；按施放次数衰减的概率与「只有猛攻、没有恐惧」的兜底用分支 `overrides` 表达，见 6.3.1 的 `overrides` 节，保住「第 5 次及以后施放 / 强制发动且施放计数为 0：有伤害无恐惧」）。其余「造成伤害并使其 XX」（斩将搴旗 / 将门虎女 / 刀出如霆 / 五雷轰顶 / 疾风骤雨 / 枪舞如风 / 横扫千军 / 高橹连营等）按裁决保持伤害与状态并列——被规避也照常施加 |
| `follow_up_chance` | **附加动作整批一次判定**（v5.40，大陨石术陨石段口径）：写了该键（0–1）的伤害动作在目标循环之前对**本次动作**判定一次——中了则每个**实际受伤单位**（`resolution.damage.target_id`，护卫转移后即护卫来源）各执行一次 `follow_up`（同一次伤害动作里同一单位承接多次伤害只执行第一次）；未中则全部不执行。原文「并有33.3%概率立即结算受到伤害的敌军的灼烧和叛逃伤害」是整批一次判定（同战法陨星段的控制效果特意写了「每种效果独立判断」）——不是每个目标各掷一次。未写该键：逐伤害执行、不去重（v5.14 行为完全不变）。触发闸门不变：被规避 / 免伤 / 执行权被拒不执行；被抵御（伤害降为 0）算伤害发生过、照常执行（v5.25 口径）。兄弟键 `follow_up_chance_scaling` / `follow_up_chance_cap` / `follow_up_chance_floor`（v4.61 概率类统一写法，写法与 `chance_scaling` 等相同，未知键报错）；写了概率或任一兄弟键但没写 `follow_up` 时配置报错（没有作用对象）。示例（大陨石术陨石段）：`{ "type": "damage", "damage_type": "STRATEGY", "coefficient": 0.666, "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": 2, "follow_up_chance": 0.333, "follow_up": [{ "type": "settle_dot", "state_id": "burn", "cap_to_battle_end": true }, { "type": "settle_dot", "state_id": "rebellion", "cap_to_battle_end": true }] }` |

> **未知键直接报错**（2026-11-28 防呆）：damage 动作上出现解析器不认识的
> 键会配置报错（历史死键 `output_scaling` 曾被静默忽略）。`damages` 简写
> 数组的 `damage_type` 键仍合法（规范化为 `type`）。v4.78 起状态条目与治疗
> 条目同样有未知键守卫（`未知状态键：…` / `未知治疗键：…`），原生写法与
> 动作两条路径都生效。

### 4.1.1 立即结算持续伤害（`settle_dot`，本地口径）

> v4.97：`settle_dot` 支持显式 `target` / `target_count`（整数或区间）；此前带 `target_count` 解析期崩溃。

对持有指定持续伤害状态的目标，按「剩余跳数 × 单跳伤害率」立即结算一笔伤害（v4.52/v4.53 口径，2026-11-26/27 用户确认）：

```jsonc
{ "type": "settle_dot", "state_id": "flood", "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": [1, 2], "chance": 0.4, "end_state": false }
```

- 剩余跳数 = 持续回合数 − 已行动次数；持有者正在行动且状态早于本回合施加时，本回合行动开始那一跳已过去，再减 1；剩余为 0 时不造成伤害、不出战报；
- 伤害率 = 剩余跳数 × 状态的单跳伤害率；**伤害数值 = 状态中冻结的单跳数值 × 剩余跳数**（v5.40：施加那一刻把完整单跳数值冻结进状态——双方属性兵力、双方一般增减伤、攻方最终增伤、虎嗔施加时层数、进阶、士气、克制、保底，会心 / 奇谋施加时判定一次；详见《伤害公式.md》DOT 节），伤害类型沿用状态记录（水淹七军的水攻为兵刃）；随后对持有者的**最终减伤只结算一次**（警戒/伤害分担/伤害延后照常在序列里；对最终减伤的看破穿透取施加时冻结值）；克制、士气、随机浮动不再重判（已随冻结数值定型）；
- **与正常造成伤害行为一致（v4.53，2026-11-27）**：伤害身份 = 战法伤害——倒戈 / 攻心 / 乱世奸雄等照常生效（会心 / 奇谋 v5.40 起**不重掷**，取施加时的判定结果——施加时会心成功则这笔整笔带会心增伤），触发器的伤害来源过滤匹配"战法"；施加者被**俘虏**时这笔伤害被引擎执行权拒绝（正常战法伤害同口径，无伤害也无说明行）；
- 施加者存活与阵亡**统一口径**——都按状态中冻结的数值 × 剩余跳数结算（施加之后施加者的属性、兵力、增减伤、会心状态变化与阵亡都不影响这笔结算；旧版「阵亡走特殊分支」已随 v5.13 删除、v5.40 起施加时即冻结完整数值）；状态无冻结数值时逐级回退 v5.13 基础值通道（再退回按施加者当前兵力/属性实时计算）；
- `end_state`（缺省 false）：true 时结算提交后该状态实例按到期结束（被规避/抵御/执行权拒绝也照常结束）；false 保留状态、之后照常跳伤；`state_id` 必须是持续伤害状态（burn/flood/poison/rout/sandstorm/rebellion），否则配置报错；
- `cap_to_battle_end`（v5.39，缺省 false）：true 时结算跳数按「目标从当前时点到战斗结束还会行动的次数」封顶——封顶值 = (目标本回合行动开始窗口未消耗 ? 1 : 0) + max(0, max_rounds − max(current_round, 1))，结算跳数 = min(实例剩余跳数, 封顶值)；战报「剩余 N 回合」用封顶值；封顶到 0 跳时与剩余 0 跳同口径（不出伤害、不出说明行）；`end_state` 语义不受封顶影响（状态保留、之后照常跳）；结算途中阵亡沿用「阵亡即停」。实测口径：被震慑 / 恐惧 / 混乱 / 遇袭的单位，行动开始事件照常派发、持续伤害照常跳（压制不退还行动窗口，封顶公式照常计算）；
- 同一目标多次施加该状态会刷新合并为一个实例，结算按该实例一次；`chance` 按目标逐个判定；胜负锁存后（某个目标打死了对方主将）不再向后续目标提交伤害；
- **写在附加动作里时（v5.40），结算对象 = 本次伤害的实际受伤者**：`settle_dot` 进了 `damage` 的 `follow_up` 白名单，目标恒继承本次伤害的实际受伤单位（护卫转移后为护卫来源——伤害被转移对原目标来说视同规避，原目标不结算），配合 `follow_up_chance` 可表达「33.3% 概率立即结算受到伤害的敌军的灼烧和叛逃伤害」的整批一次判定（大陨石术陨石段，见 4.1 的 `follow_up_chance`）；
- 战报：伤害行之后紧跟一行 `X 的【战法名】立即结算了 Y 的水攻（剩余 N 回合）`（被规避/抵御时显示对应行；执行权拒绝时伤害与说明行都不发生）；
- 典型用法：水淹七军第三次及之后施放时立即结算敌军全体的水攻（不结束状态）。

### 4.2 多段伤害

```jsonc
"damage": [
  { "type": "WEAPON", "coefficient": 1.0 },
  { "type": "WEAPON", "coefficient": 0.6, "final_rate": 0.1 }
]
```

每一段会分别结算命中、会心、减伤和受击后效果。多段并不等于总伤害率简单相加，
因为每一段都可能单独触发状态/被动。

### 4.3 `effects` / `actions` 里的伤害

在 `effects` 或 `actions` 中，字段名用 `damage_type`：

```jsonc
{
  "type": "damage",
  "damage_type": "STRATEGY",
  "coefficient": 2.56,
  "target": "SINGLE_RANDOM_ENEMY"
}
```

- 顶层 `damage` 用 `type`；
- `effects` / `actions` 的伤害动作用 `damage_type`；
- 不写 `target` 时，`effects` 沿用外层 `target`；`actions` 中的 `damage` 默认目标是
  `SELF`，通常应显式写目标。**例外（v4.67）**：突击战法（`ASSAULT`）的 `actions` 里
  `damage` / `state` 不写 `target` = 本次突击目标（缺省即普攻目标），见 7.8。

### 4.4 属性缩放：`scaling`

```jsonc
"scaling": {
  "attribute": "INTELLIGENCE",
  "a": 50,
  "b": 50,
  "c": 1
}
```

倍率计算公式：

```text
倍率 = ((属性值 + a) / b) × c
```

- `a` / `b` 必填，`b > 0`；`c` 默认 1，不能为 0；
- `a` 可以为负数，小数按原值参与（2026-11-17 起不再向上取整）；
- 最终倍率最低为 0；概率类结果再 clamp 到 `[0, 1]`；
- **多属性缩放（v4.72，2026-11-30 用户口径）**——所有 scaling 字段（概率类与
  非概率类）都接受三种写法，每个 factor 仍是 `((属性 + a) / b) × c`：
  - 单对象 `{"attribute","a","b","c"}`；
  - 裸数组 `[{...}, {...}]`：各 factor **相加**（缺省，与 v4.61 起概率类数组的既有
    行为一致）；
  - `{"combine": "add"|"multiply", "factors": [{...}, {...}]}`：显式组合方式，
    `multiply` 为各 factor **相乘**；`combine` 省略时缺省 `add`。

  ```jsonc
  // 相加：倍率 = (智力+0)/200 + (统率+100)/300
  "chance_scaling": [ {"attribute":"INTELLIGENCE","a":0,"b":200}, {"attribute":"DEFENSE","a":100,"b":300} ]
  // 相乘：倍率 = ((智力+0)/200) × ((统率+100)/300)
  "rate_scaling": { "combine": "multiply", "factors": [ {"attribute":"INTELLIGENCE","a":0,"b":200},
                                                         {"attribute":"DEFENSE","a":100,"b":300} ] }
  ```

  组只负责把各 factor 合成**一个倍率**；`原值 × 倍率 + 加成` 再夹 cap / floor 的
  顺序不变。差值类属性在相乘里仍按 `max(0, 自 − 敌)` 取值——差值为负时该 factor
  为 0，整个乘积归零。解析期报错：`combine` 非 `add/multiply`、`factors` 缺失 /
  为空 / 含非对象、`factors` 内再嵌套组、组键与 factor 键混写（如
  `{"attribute":…, "combine":"multiply"}`）、裸数组为空。
- 不写 `scaling` 时倍率为 1；
- `attribute` 还支持 `INTELLIGENCE_DIFFERENCE`：按当前伤害目标的双方智力差计算，
  公式仍为 `((智力差 + a) / b) × c`，可用于“受双方智力差影响”的伤害；
- `attribute` 还支持 `DEFENSE_DIFFERENCE`（2026-11-22，承天靖世口径）：
  按攻方统率 − 防方统率（负差取 0）计算，公式仍为
  `((统率差 + a) / b) × c`，可用于“受统率差影响”的伤害。

可写在单个 `damage` 条目或 `damage` 动作上；写在战法顶层只作为各**伤害条目**的缺省缩放（v4.81 起不再作用于状态条目——状态条目的旧通道 `scaling` 已退役报错，见 5.1）。
`chance_scaling` / `effect_chance_scaling` 可分别控制施加概率和状态生效概率
（状态条目的幅度用 `rate_scaling`——`scaling` / `output_scaling` 旧通道已退役，
写了报错，见 6.2.1）。**唯一例外**：特殊状态原语 `pierce_on_damage` 的
`chance_scaling` 只收单对象（引擎侧是按单属性手写的公式）。
"额外受 b 影响"= 再按 b 缩放时，用相乘写法
`{"combine": "multiply", "factors": [a 的 factor, b 的 factor]}`（见 4.4.1）。

> **“受属性影响”的判定见 4.4.1（2026-11-28 用户口径）**：兵刃伤害
> （伤害率x%，受武力影响）/ 谋略伤害（伤害率x%，受智力影响）只强调类型，
> 不要配 `scaling`；受**其它属性**影响（如谋略伤害受统率影响）才是
> 伤害率缩放，需要 `scaling` 并向用户问 a/b/c。

#### 4.4.1 【格外重要】“受属性影响”的语义判定与缩放参数约定（2026-11-28 用户口径重写）

这一节是历次实装中**最容易出错的地方**，写战法前必须逐条核对：

**一、伤害率的“受属性影响”= 伤害率按属性缩放；等于类型默认属性时只强调类型。**

属性伤害的攻防属性永远按伤害类型取（兵刃攻方武力/防方统率、谋略攻防
双方智力），与缩放无关。判定表（2026-11-28 用户逐字口径）：

| 权威描述原文 | 含义 | JSON 写法 |
|---|---|---|
| 伤害（100%，**受武力影响**） | **兵刃伤害**（强调类型），不缩放 | `damage_type: “WEAPON”`，不配 `scaling` |
| 伤害（100%，**受智力影响**） | **谋略伤害**（强调类型），不缩放 | `damage_type: “STRATEGY”`，不配 `scaling` |
| 谋略伤害（伤害率46%，**受统率影响**） | 谋略伤害，伤害率按统率缩放 | `STRATEGY` + `scaling`（a/b/c 问用户） |
| 兵刃伤害（伤害率25%，**受主将统率影响**） | 兵刃伤害，伤害率按统率缩放 | `WEAPON` + `scaling`（a/b/c 问用户） |
| 谋略伤害（…受智力影响，**额外受智力影响**） | 谋略伤害，且倍率按智力缩放 | `STRATEGY` + `scaling`（a/b/c 问用户） |
| （…**受双方智力差影响**，A250/B350） | 伤害率按智力差缩放 | `scaling attribute: “INTELLIGENCE_DIFFERENCE”` |
| （…**受统率差影响**，无视防御） | 伤害率按统率差缩放 | `scaling attribute: “DEFENSE_DIFFERENCE”` + `ignore_defense` |
| （…**受武力和智力较高的一项影响**） | 类型跟随较高者（不缩放） | `damage_type: “HIGHER_OF_ATTACK_AND_INTELLIGENCE”` |
| **斩杀伤害 / 无属性伤害** | 基础伤害只有兵力伤害 | `damage_type: “ATTRIBUTELESS”`（见下） |
| **猛攻 / 再次发起猛攻 / 兵刃攻击**（伤害率xx%，未写类型） | **兵刃伤害**——猛攻默认兵刃（2026-11-29 用户口径） | `damage_type: “WEAPON”`（不写类型时缺省即 `WEAPON`） |
| **猛攻（伤害率xx%，受智力影响）** | **谋略伤害**（强调类型），不缩放 | `damage_type: “STRATEGY”`，不配 `scaling` |
| **治疗率X%（受魅力影响）** | 治疗公式 `attribute: "CHARISMA"`（(兵力回复项 + 魅力) × X%，加法口径） | `recovery` + `heal_coefficient` + `attribute` |
| **治疗率X%，受已损失兵力影响** | 治疗率按**被治疗者**已损失兵力加成（每点 +per_unit，封顶 cap） | `coefficient_bonus: { "meter": "troops_lost", "scope": "TARGET", "per_unit": …, "cap": … }`（v4.70；系数问用户） |

- 描述**没有提前声明**兵刃/谋略且“受a影响”的 a 不是武力/智力 → 非法，
  必须向用户确认；
- “（伤害率xx，受a影响，额外受b影响）”= 按a缩放再按b缩放（两段缩放）——
  v4.72 起写成相乘组 `{"combine": "multiply", "factors": [a, b]}`；
  “受a和b影响”未说明组合方式时先问用户（相加 / 相乘），不要自行假定；
- 持续伤害同理：灼烧/水攻/中毒/沙暴天然取双方智力（STRATEGY），溃逃取
  攻武/防统（WEAPON），叛逃按攻方武力与智力较高者动态路由——都不配
  `scaling`；只有“额外受/受差/受其它属性”才配。持续伤害状态可显式写
  `damage_type: "HIGHER_OF_ATTACK_AND_INTELLIGENCE"`（v5.23 起合法，
  十面埋伏口径）：施加时按攻方武力/智力较高者路由，冻结基数走对应防方
  属性（兵刃防统率 / 谋略防智力），与叛逃默认路由同语义；仅持续伤害状态
  支持该值，普通 damage 动作另有同名类型（见上表）。

**二、无属性伤害（`ATTRIBUTELESS`，2026-11-28 密计诛逆斩杀口径）。**

基础伤害只有兵力伤害、无属性伤害：兵力 ≤2000 → 兵力/2；>2000 →
`ceil(log2(兵力) × 100)`。既非兵刃也非谋略：**会心/奇谋不参与、倒戈/攻心
不生效**，只匹配兵刃/谋略的类型增减伤不生效；通用增减伤、进阶增减伤、
保底（`MIN(兵力/50, 100)`）、浮动（86%~96%）、看破、规避、抵御、虚弱、
警戒照常生效。任何位置的 `damage` 都可写（动作、顶层简写与 `effects`
内联；v4.81 起一致），持续伤害状态不支持；且不能配 `attacker_attribute`。

**三、增减伤倍率、状态施加概率、状态触发概率与伤害规则相反。**

这三类默认**不参与任何计算**（倍率恒为 1、概率恒为配置值），因此权威描述中只要
出现“受属性影响”字样，就表示它们**需要按属性缩放**，必须配置 `scaling`
（或对应的 `chance_scaling` / `effect_chance_scaling` / `rate_scaling`）。
例如“受到的伤害降低40%，随智力提升”、“施加概率55%，受智力影响”都要配。

**四、数值计算读实时属性（2026-11-28 全局口径；v4.87 起无例外）。**

计算伤害、概率、治疗、选人、属性比较等数值一律用**含属性增减状态的
实际值**（`scaling.unit_attribute_value`）。2026-11-28 的唯一例外「属性
增减/偷取状态的增减数值读基础值」已于 **v4.87（2026-12-06）取消**——
属性增减数值缩放同样读施加者实时属性（滚雪球 = "施加时定死"哲学，
用户确认接受）；`*_DIFFERENCE`（速度/智力/统率差）一律读双方实时差
（无对照单位时退化为自身实时值）。

实时属性的存取口径（v4.87 架构）：武将实时属性**明文存储**于引擎
`UnitRuntime.realtime_attributes`（六维），任何状态施加/刷新/移除/到期/
物理 remove/有效性翻转（伪报压制、施加者阵亡）后由框架**立即全场重算**
写回存储（新文件 `battle_arena/attribute_store.py`，builder 挂
StateRegistry 物理包装 + UNIT_DEFEATED 订阅）；读取经
`AttributeSystem._get` 直读存储（O(1)），存储未初始化回落现算。旧的
"每次读取现算 + 两层缓存"（属性世代缓存 / 状态有效性评估缓存的第一层）
已退役。测试直接改武将面板字段后需手动 `attribute_store.recompute_all
(context)` 才会进存储。

**五、【严禁编造】需要缩放时，缩放参数（a/b/c）没有默认值，必须向用户问清。**

确认某处需要缩放后，`a` / `b` / `c` 基准值**没有任何默认取值**，
绝不允许凭经验或惯例随意填写。历史上“伤害率是否缩放不问、缩放参数不问”
已多次造成实装与描述不一致的返工。正确做法：先向用户确认缩放影响属性与
a/b/c 基准，再写入配置。参考示例：机鉴先识的施加概率缩放
`{“attribute”: “INTELLIGENCE”, “a”: 495, “b”: 495, “c”: 1}`（智力 495 时
概率翻倍）即来自用户明确给定。

---

**附带防呆（2026-11-28）**：`damage` 动作上出现解析器不认识的键会直接
配置报错（历史上密计诛逆的 `output_scaling` 死键被静默忽略了一个版本）；
伤害率缩放的键是 `scaling`，`output_scaling` 不是合法键。

---

**权威数据源**：查询武将属性、适性、御值与战法类型、发动率、效果原文时，
使用 slgsim 三战数据库：

- 武将库：`https://sanzhan.slgsim.com/zh-hans/generals/{武将名}/`
  （列表页 `https://sanzhan.slgsim.com/zh-hans/generals/`）
- 战法库：`https://sanzhan.slgsim.com/zh-hans/tactics/{战法名}-{数字ID}/`
  （列表页 `https://sanzhan.slgsim.com/zh-hans/tactics/`）

页面六维属性默认展示 50 级值，初始 / 成长可切换标签查看；
新增武将时校验 `初始 + 成长 × 49 = 50 级值`。

---

## 5. 状态与三层概率

### 5.1 `apply_states` 基本写法

```jsonc
"apply_states": [
  {
    "state_id": "disarm",
    "expires_round": 2,
    "chance": 0.5,
    "effect_chance": 1.0
  },
  {
    "state_id": "burn",
    "expires_round": 3,
    "continuous_damage_coefficient": 0.5
  }
]
```

每个状态条目都支持：

| 字段 | 说明 |
|---|---|
| `state_id` | 状态 ID，小写字符串；见下方状态表 |
| `chance` | 状态**是否施加**，0–1，默认 1；每个目标独立判定 |
| `effect_chance` | 状态已存在后，每次主动触发**是否生效**，0–1，默认 1 |
| `expires_round` | 持续回合数（持有者行动次数口径） |
| `duration` | 持续时间；状态条目（`apply_states` / `effects` / `state` 动作）只接受整数（写区间报错）；只有 `attribute` / `steal` 动作的 `duration` 支持 `[2,3]` 随机区间 |
| `rate` | 增减伤/发动率等状态的正数幅度，方向由 `state_id` 决定 |
| `damage_type` | `arena_*` 增减伤状态可选限定 `WEAPON` / `STRATEGY` |
| `continuous_damage_coefficient` | 持续伤害状态必填的跳伤系数 |
| ~~`scaling`~~ | 状态条目的旧通道缩放，**三种写法写了都报错**（v4.81 退役）：幅度用 `rate_scaling`、施加概率用 `chance_scaling`、生效概率用 `effect_chance_scaling` |
| `chance_scaling` / `chance_cap` / `chance_floor` | 施加概率的缩放与上下限（所有概率类字段的统一写法见 5.1.2） |
| `bonus` | 按进阶数或目标状态增加施加概率（三种写法一致），见 5.1.1 |
| `target_names` | 仅对名单中的武将名施加（如太平道法的黄巾名单 `["张角", "张宝", "张梁"]`）；配合 `group` + `conditions.owner_position` 可实现“黄巾主将携带时黄巾副将也受益”一类判定 |
| `effect_chance_scaling` / `effect_chance_cap` / `effect_chance_floor` | 生效概率的缩放与上下限（统一写法见 5.1.2） |
| `rate_scaling` / `rate_cap` / `rate_floor` | 状态幅度（`rate`）路径的缩放与上下限（v4.79 增 `rate_floor`）：最终幅度 = `rate` × `rate_scaling` 因子 + `rate_bonus` 来源加成，**先夹 `rate_floor`、再受 `rate_cap` 钳制**并 clamp 到 [0, 1]（`rate_floor > rate_cap` 解析报错）。**动作写法**对任意消耗 `rate` 的状态生效（增减伤 / 发动率 / 破阵 / 倒戈 / 群攻 / 奸雄 / 会心加成 / 特殊状态等——先缩放再建参数）；只写 `rate_cap`（无缩放 / 加成 / 下限）也执行上限（v4.80 修复）。**原生写法与动作写法行为一致**（v4.81 统一执行路径）：增减伤八向、发动率、部分破阵 `defense_pierce_rate`、倒戈 / 群攻 / 奸雄 / 会心加成 / 治疗转移 / 受疗加成 / 伤害分担与全部特殊状态都生效；铁索连环的 `rate_scaling` 只进反馈比例因子（`ratio_factor`），`rate_cap` / `rate_floor` 两条路径都不读取、写了报错。**写了报错的**：完整破阵 `defense_pierce`（无幅度）以及刚毅 / 明策 / 免疫 / 急救 / 休整 / 援护 / 持续伤害等 `rate` 进不了运行参数的状态（见 6.2.1）。倍率按**施加时**施放者的实时属性求值并冻结进状态参数（倍率为负 → 幅度 0，状态照常施加） |
| `uses` | 状态的**生效次数**（v4.82 通用化）：效果每"确实作用于一次结算/判定"扣 1、扣尽移除。已实装消费点——增减伤八向 / 最终四向（outgoing 族在造成伤害后扣、incoming 族按 `damage_type` 匹配扣）、会心 / 奇谋（每次判定机会扣）；抵御 `barrier` / 警戒 `vigilance` 维持引擎次数通道；其它状态族写了报错（"消费点未实装"）。重施=按最新施加值重置（不叠加）。典型用法："下一个攻击的伤害提高"写 `arena_outgoing_up` + `uses: 1`（刚勇无前） |
| `rate_count` | 可选对象 `{ "side": "ENEMY", "skill_types": ["COMMAND", "PASSIVE"] }`；状态数值 ×（该阵营全体武将自带+携带中指定类型战法的总数，按携带人次计），乘在缩放与 cap/floor 截取**之后**；总数 0 时不施加该状态（v4.55，国之桢干口径；side 仅 ENEMY/TEAM，计数在战斗构建时统计）。原生写法与 `state` 动作写法都生效（v4.81 起一致） |
| `max_stacks` / `stack_mode` | 叠加上限与叠加方式：`refresh` / `accumulate` / `instance`。**写 `max_stacks` 必须同时声明 `stack_mode: accumulate` / `instance`**（v4.62，否则解析报错）；声明了叠加即视为"战法描述特意声明可叠加"，覆盖该状态的默认重施规则（见 5.1.3）。原生写法与 `state` 动作写法一致：都叠加、封顶并派发 `STATE_STACKS_REACHED`（v4.81 起） |
| `removable` | 是否允许被净化/驱散/转移移除：`true` / `false`；**省略时按状态来源战法类型推导**（主动/突击/指挥 = `true`，兵种/阵法/被动 = `false`，装备/缘分/来源未知 = `false`）。原生写法与动作写法都读取：省略时按类型推导，写了即按声明值生效（v4.81 起） |
| `refreshable` | 仅"默认不可叠加、不可刷新"的状态（控制 / 连击 / 抵御等）有意义：`true` = 战法描述特意声明可刷新，已持有时的重复施加改为刷新而非无效（v4.62） |
| `priority` / `loss_conditions` | 状态优先级与显性失去条件（进阶用法）。`priority` 支持 `-1 / 0 / 1` 数字简写（1=高优先先结算、0=默认、-1=低优先后结算）与 `HIGH / NORMAL / LOW` 字符串；**施加级**（每次施加冻结，刷新沿用本次施加值）。同阶段内结算顺序 = priority → 来源战法类型（被动→阵法→兵种→指挥→主动/突击；无来源战法与缘分同档排最前）→ 施加顺序 |

**幅度与生效概率是两条平行机制**（`rate` 路径只对 `rate` 进得了运行参数的状态有意义，见 6.2.1）：`rate` 路径走
`rate_scaling` / `rate_bonus` / `rate_cap`，`effect_chance` 路径走
`effect_chance_scaling` / `effect_chance_bonus` / `effect_chance_cap` /
`effect_chance_floor`；两条路径
互相独立、互不干扰。

> **状态移除规则（2026-11）**
>
> 0. 三个动作语义**互不重叠**：
>    **驱散**（`dispel`）只作用于增益；**净化**（`cleanse`）只作用于减益；
>    **转移**（`transfer`）把状态从一名持有者移动到另一名。属性修饰按 `amount` 符号分类——负值是减益（可净化）、正值是增益（可驱散），仅 `amount` 为 0 / 缺失时两者都不作用；真正无分类的状态既不可驱散也不可净化。
>    （第四个动作「转换」是 `transition_states` 战法键，v4.81 已退役；预备形态
>    的“预备→正式”由引擎在 `convert_round` 自动完成，不再是战法可写的动作。）
> 1. `removable: false` **一票否决**：驱散/净化/转移都不能移除（哪怕被动级）。
> 2. `removable` 省略时按**状态来源战法类型**推导默认值：
>    主动/突击/指挥 → `true`；兵种/阵法/被动 → `false`；装备/缘分/来源未知 → `false`。
> 3. 驱散、净化按**等级**判定（施放者战法类型等级 ≥ 状态来源战法类型等级）：
>
> | 施放者类型 | 可移除的状态来源 |
> |---|---|
> | 主动 / 突击 | 主动、突击 |
> | 指挥 | 主动、突击、指挥 |
> | 兵种 | 主动、突击、指挥、兵种 |
> | 阵法 | 主动、突击、指挥、兵种、阵法 |
> | 被动 | 主动、突击、指挥、兵种、阵法、被动 |
>
> 4. 状态转移（`transfer`，如雁行阵）**不受等级限制**，只受 `removable` 与缘分限制。
> 5. 「转换」原本由 `transition_states`（旧写法 `own_states` / `remove_states`）
>    承担：只结束“同一战法 + 同一施法者”施加的前置形态。**v4.81 已退役**——
>    预备形态转换是引擎按 `convert_round` 的自动行为，写该键解析期报错。
> 6. 移除请求统一交给引擎 `StateRemovalCoordinator` 裁决（框架层 adapter 最后注册，俘虏/破坏等保护优先）；
>    事件类型：`STATE_REMOVED`（驱散/净化）、`STATE_TRANSITIONED`（转换）、`STATE_TRANSFERRED`（转移），
>    payload 均带 `removal_reason`。`removable` 是状态实例自身的字段（施加时写入）。
> 7. **特殊状态口径**（2026-11）：**捕获**不可被驱散/净化；**破坏、伪报、威慑**按普通状态规则（第 1~3 条）判定。
>    旧 `ORDINARY_CLEANSE` 入口不再对伪报/威慑做特殊放行/拒绝；框架只产生 `dispel` / `cleanse`。

**三层概率**：

```text
战法发动（activation_chance）
  × 状态施加（chance）
  × 状态生效（effect_chance）
```

例如 `activation_chance: 0.5`、`chance: 0.5`、`effect_chance: 0.5` 的缴械，
单次行动被封锁的理论概率为 `12.5%`。三层相互独立，各自消耗随机数；`0/1`
边界不消耗随机数。

#### 5.1.1 `bonus`：条件施加概率（逐目标判定，三种写法一致）

`bonus` 是一个**对象数组**，用于在基础 `chance` 上追加条件概率。逐目标判定，
`actions` 的 `state` 动作与 `apply_states` / `effects` 状态条目三种写法一致（v4.81 起）。

```jsonc
{
  "type": "state",
  "state_id": "stun",
  "duration": 1,
  "chance": 0.3,
  "target": "TRIGGER_TARGET",
  "bonus": [
    { "source": "ADVANCEMENT", "amount": 0.02 },
    {
      "source": "TARGET_STATE",
      "state_id": "sandstorm",
      "amount": 0.2,
      "owner_position": "COMMANDER",
      "stack_mode": "ONCE"
    },
    {
      "source": "TARGET_STATE",
      "state_id": "flood",
      "amount": 0.2,
      "owner_position": "COMMANDER",
      "stack_mode": "ONCE"
    }
  ]
}
```

最终施加概率（对每个目标分别计算）：

```text
chance × Σ chance_scaling 倍率（对象或数组，数组时相加）
+ Σ chance_bonus 贡献（ADVANCEMENT×进阶数；COLLECTION / DYNAMIC 激活时各 +amount）
+ Σ bonus.amount
→ chance_floor → chance_cap → clamp 到 [0, 1]
```

| 字段 | 说明 |
|---|---|
| `source` | `ADVANCEMENT`：按武将进阶数加成；`COLLECTION`：武将已激活典藏皮肤（`collection_skin`）时加成；`DYNAMIC`：已激活动态皮肤（`dynamic_skin`）时加成；`TARGET_STATE`：按**被施加状态的目标**当前持有的状态加成 |
| `amount` | 每条加成的数值，`0.2` = 20 个百分点；必须是非负数值 |
| `state_id` | 仅 `TARGET_STATE` 必填（与 `state_ids` 二选一）；检查目标身上的该状态 |
| `state_ids` | 仅 `TARGET_STATE`（2026-11-22）：多状态**任一**口径——目标持有列表中任意一个状态即计入（`ONCE` 只加一次；`PER_STACK` 按列表内各状态层数合计），与 `state_id` 互斥。五雷轰顶"目标若持有水攻**或**沙暴状态额外+20%"：同持两种也只加一次，写 `{"source": "TARGET_STATE", "state_ids": ["flood", "sandstorm"], "amount": 0.2}`（旧写法两条 `state_id` 会叠加到 +40%） |
| `owner_position` | 可选：`COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`；只让满足位置的施法者计入该条 bonus |
| `stack_mode` | 仅 `TARGET_STATE`：`ONCE`（默认，有任意层只加一次）/ `PER_STACK`（每层各加一次） |

规则：

- `ADVANCEMENT` 的“进阶”是武将进阶数（`advancement_stars`），**不是星级**；
  `STAR` 不是兼容别名，会报错；
- **v5.38**：典藏 / 动态**不计入** `ADVANCEMENT` 来源（本数组仍只按进阶数
  `advancement_stars` 逐条累计）；典藏 / 动态只计入进阶增伤 / 进阶减伤与
  治疗加成（各按 +1 次进阶计，见 `CUSTOM_GENERALS.md` 的皮肤参数说明）；
- `COLLECTION` / `DYNAMIC` 是一次性加成，与进阶数无关；典藏/动态标记在
  `data/general_data.json`（v4.98 本地对战状态；网页端详情页「典」「动」按钮），
  CLI 配置可在武将对象直接写 `collection_skin: true` / `dynamic_skin: true`；
- `TARGET_STATE` 检查的是当前 `state` 动作的目标，而不是施法者自身；
  只统计当前生效的状态实例，被压制/失效的层不计入；
- 多条 `TARGET_STATE` 可以叠加。例如目标同时有沙暴和水攻时，两个
  `+0.2` 会合计 `+0.4`；
- 同一种状态的多层默认值 `ONCE` 只加一次；需要“每层都加”时写
  `PER_STACK`；
- `bonus` 只调整**状态施加概率**，不扩展伤害缩放、等级加成或其他概率；
- 每条 bonus 必须是对象，不支持字符串简写，例如 `"ADVANCEMENT:0.02"`；
  所有 bonus 类字段（含 `activation_chance_bonus` / `chance_bonus` /
  `effect_chance_bonus` / `trigger_chance_bonus` / `rate_bonus`）
  自 2026-11 起只接受对象数组，旧数值写法会报错。

> 五雷轰顶的主将状态加成就是这一机制：基础 30% 震慑，每点进阶 +2%，
> 主将时目标每有一种水攻/沙暴再 +20%。

#### 5.1.2 概率类字段的统一写法：`_scaling` / `_cap` / `_floor`（v4.61，2026-11-28 用户口径）

所有**概率类字段**（基键 `X`）都支持同样的三个兄弟键，不再因动作类型而异
（此前只有触发器 / 状态 / `group` 支持缩放与上限，其余动作写了会被静默忽略）：

| 兄弟键 | 含义 |
|---|---|
| `X_scaling` | 属性缩放：`{"attribute", "a", "b", "c"}`、其**数组**（各倍率**相加**，缺省）或 `{"combine": "add"/"multiply", "factors": [...]}`（v4.72，`multiply` 相乘）；每个倍率 = ((属性 + a) / b) × c；读执行者的**实时属性**；写法与其它 scaling 字段统一（见 4.4） |
| `X_cap` | 上限（0–1）：缩放与加成之后取 `min` |
| `X_floor` | 下限（0–1）：缩放与加成之后取 `max`；`floor` 不得大于 `cap`（解析错误） |

```text
最终概率 = clamp( min(cap, max(floor, X × 倍率 + 加成)), 0, 1 )
# 倍率：裸数组 / combine=add 为 Σ各 factor；combine=multiply 为 Π各 factor
```

先缩放、再加来源加成（`*_bonus` / `bonus`），然后 `floor`、`cap`，最后截到
[0, 1]。先缩放、再加成、再 floor / cap 的顺序不因多属性写法改变。差值类缩放
属性（`SPEED_DIFFERENCE` / `INTELLIGENCE_DIFFERENCE`，需要"对方"单位）在概率类
字段里只有**触发器** `chance` 支持（取 `max(0, 持有者 − 事件对方)`）；相乘时差值
因子为 0 则整个倍率为 0。

支持的基键一览：

| 位置 | 基键 `X` | 兄弟键 |
|---|---|---|
| 触发器 | `chance` | `chance_scaling` / `chance_cap` / `chance_floor` |
| `state` 动作 / `apply_states` / 缘分状态 | `chance`、`effect_chance`、`trigger_chance_odd`、`trigger_chance_even`、`skip_prepare_chance`、`commander_skip_prepare_chance`、`dispel_chance` | 各自的 `X_scaling` / `X_cap` / `X_floor` |
| `attribute` / `steal` / `normal_attack` / `cancel_active_skill` / `heal_by_damage` / `copy_state` / `settle_dot` / `stack_layer_damage` / `transfer` / `conditional` 分支 | `chance` | `chance_scaling` / `chance_cap` / `chance_floor` |
| `damage` 动作的附加动作整批判定 | `follow_up_chance`（v5.40） | `follow_up_chance_scaling` / `follow_up_chance_cap` / `follow_up_chance_floor`（需与 `follow_up` 同写，见 4.1） |
| `group` / `repeat` / `repeat_per_dot_type` | `chance_all` | 沿用 `chance_scaling` / `chance_cap` / `chance_floor`（不写 `chance_all_scaling`） |
| `repeat` 每轮判定 | `iteration_chance` | `iteration_chance_scaling` / `iteration_chance_cap` / `iteration_chance_floor` |
| `transfer.priority.steps[]` | `chance` | `chance_scaling` / `chance_cap` / `chance_floor` |
| 战法级 | `activation_chance`、`removable_roll.chance` | `X_scaling` / `X_cap` / `X_floor` |
| 战法级 `prepare_hasten` | `chance` | 对象内写 `scaling` / `cap` / `floor`（该对象只描述这一个概率，兄弟键不带前缀） |
| 特殊状态原语 `pierce_on_damage` | `chance` | `chance_scaling`（**只收单对象**——v4.72 多属性写法的唯一例外，引擎侧按单属性手写公式）或内联 `chance_scaling_attribute` / `_a` / `_b` / `_c`、`chance_cap` / `chance_floor` |
| `force_cast` | — | **立刻发动一个主动 / 突击战法**（v4.73，胜勇逐寇口径）：`target` 选出单位所在队伍全体存活单位的可用战法里均匀随机抽一个，立即完整结算——跳过发动率、不进准备 / 冷却、不派发 BEFORE / CAST，结束后派发 AFTER；`skill_types: ["ACTIVE","ASSAULT"]` 限定候选类型；没有可用战法则静默跳过。突击脱离普攻发动时不绑定普攻目标（缺省目标的突击打随机敌军） |

说明：

- **未知兄弟键报错**：`X_` 开头的其它键（如手误 `chance_ceil`、给 `state`
  动作写 `chance_all`）在解析期直接报"未知键"，不会被静默忽略；
- `chance` 为 1 且未写 scaling / cap / floor 时不消耗随机数（未配置新键时
  行为与旧版逐位一致）；`X_cap` / `X_floor` 单独写也生效（例如
  `effect_chance: 0.9` + `effect_chance_cap: 0.5`——v4.61 之前未配缩放 /
  加成时 cap 被忽略）；
- 状态原生概率参数（`trigger_chance_odd` / `trigger_chance_even` /
  `skip_prepare_chance` / `commander_skip_prepare_chance` / `dispel_chance`）
  在**状态施加时**按施加者属性求值并冻结进状态参数；金囊的奇偶判定概率
  未写自身缩放时沿用状态声明的 `chance_scaling`（`apply_states` 与 JSON
  动作两条路径一致——v4.61 修复：`apply_states` 路径此前完全不缩放）；
- 战法级 `activation_chance` 的 `floor` / `cap` 作用在**全部发动率增减之后**
  的最终值上，缩放先于来源加成；
- 多候选状态（`state_ids`）的**动作级** `chance` 及其兄弟键是整体判定
  （v4.61 补齐：此前动作级 `chance` 被丢弃）；候选上强制 1.0、不再判定；
- `effect_chance` 写在**没有原生概率参数**的普通状态上时，由框架的状态
  生效闸门按次判定（v4.61 补齐：JSON 动作路径此前忽略这类 `effect_chance`）；
- 引擎原生路径（`apply_states` / `effects`）的 `chance_cap` / `chance_floor`
  / `effect_chance_cap` / `effect_chance_floor` 同样生效（v4.61 补齐：此前
  原生路径只缩放不截取）；
- `transfer` 抽取多种状态时按"状态 ID × 持有者"的排序顺序展开（v4.61 修复：
  此前迭代顺序取决于进程级哈希种子，同种子两次运行结果可能不同）。

#### 5.1.3 状态重施规则（v4.62，2026-11-29 用户口径）

同一状态重复施加时，按《状态说明/各种状态详细说明.md》的类别处理：

| 类别 | 规则 | 状态 |
|---|---|---|
| 控制 | 不可叠加、不可刷新：已持有（**含失效中**）时再施加**无效** | 震慑/计穷/缴械/混乱/虚弱/禁疗/嘲讽/伪报/破坏/捕获 |
| 挑拨特例（v5.41，2027-01-01 用户裁决） | "一个目标已有挑拨时，不允许再被施加挑拨，除非像虎踞零陵一样描述里写明会刷新，那么就是新的挑拨覆盖旧的挑拨，一个目标不允许存在两个挑拨状态"——已有他源实例（含被伪报 / 威慑压制中的）时声明 `refreshable` → 覆盖（旧实例移除、新实例生效，施加者 = 新来源、时长按新施加计）；未声明 → 按上行**无效**；同来源单实例仍走既有刷新路径 | 挑拨 |
| 功能 | 同上；抵御**不补次数**；免疫按"同一份名单"算同类（名单不同则并存） | 先攻/遇袭/连击/必中/破阵/洞察/抵御/援护/分担/分摊/铁索连环/规避（未声明时） |
| 持续 | 不可叠加，新的覆盖旧的（不论来源） | 6 种 DOT + 急救/休整 |
| 功能 | 不同来源叠加、同来源刷新 | 群攻/反击/倒戈/攻心 |
| 属性与数值 | 不同来源叠加、同来源刷新（同种 = 施加者+战法+属性×模式×方向×`stack_group`） | 属性增减、伤害增减、会心/奇谋、发动率 |
| 特殊 | 保持现状 | 刚毅/看破/警戒/长焰/掠阵等 |

要点：

- "无效"= 不延长、不换来源、不换参数、抵御不补次数；**不消耗施加概率
  掷骰、不过刚毅/洞察**；战报出「X 已持有【状态】，施加无效。」；
- 声明 `stack_mode: accumulate` / `instance`（可叠加）或
  `refreshable: true`（可刷新）= "战法描述特意声明"，按声明覆盖默认规则；
- 属性覆盖走刷新通道：时长从当前回合重新计，**新的先过刚毅/洞察，被挡
  则旧状态保留**；优先级 / 失去条件 / 施加组批次随刷新更新；
- 刷新的战报行沿用「X 的状态【Y】被刷新」；叠加的提示为「获得状态【Y】
  （剩余 N 层）」/「被刷新」（含幅度合并）。

### 5.2 常用状态速查

| 分类 | `state_id` |
|---|---|
| 持续伤害（必须写 `continuous_damage_coefficient`；可选 `damage_type` 覆盖伤害性质，如水淹七军的水攻为兵刃，或 `HIGHER_OF_ATTACK_AND_INTELLIGENCE` 按攻方武力/智力较高者路由——十面埋伏口径） | `burn` 灼烧、`flood` 水攻、`poison` 中毒、`rout` 溃逃（默认兵刃）、`sandstorm` 沙暴、`rebellion` 叛逃（按攻防武力/智力取高者路由） |
| 控制 | `silence` 计穷、`disarm` 缴械、`confusion` 混乱、`weakness` 虚弱、`healing_ban` 禁疗、`taunt` 嘲讽、`provoke` 挑拨、`stun` 震慑、`false_report` 伪报、`equipment_disable` 破坏、`capture` 捕获、`intimidation` 威慑 |
| 增益/功能 | `first_aid` 急救、`recuperation` 休整、`first_strike` 先攻、`sure_hit` 必中、`evasion` 规避、`barrier` 抵御、`insight` 洞察、`gang_yi` 刚毅（见 5.2.2）、`combo` 连击、`counterattack` 反击、`vigilance` 警戒（最终减伤序列里的可消耗条目，见 5.2.6）、`defense_pierce` 完整破阵、`defense_pierce_rate` 部分破阵（`rate`）、`weapon_lifesteal` 倒戈、`strategy_lifesteal` 攻心、`jian_xiong` 奸雄（需 `rate`：持有者造成伤害后按 ceil(实际扣兵 × rate) 治疗状态施加者，如乱世奸雄副将→主将）、`chain_link` 铁索连环（专用参数，见下） |
| 增益/功能（专用参数） | `ming_ce` 明策（**必须 `effect_chance`** 触发概率：持有者开始准备战法时按此概率随机立即完整结算一个可用主动战法，不进准备/冷却；v5.14：强制发动不发「发动战法」与「准备开始」，目标发布与「战法发动后」照常——被发动的若是准备类战法，准备前效果完成 → 开始准备 → 准备完成连发后同回合走完）、`guard` 援护（`dispel_chance`：被援护转移的普攻命中后按此概率驱散攻击者的增益，默认 0.55；`dispel_chance_scaling` / `_cap` / `_floor` 施加时冻结进概率——v4.71 起为唯一通道，借用 `output_scaling` 的旧写法直接报错）、`cheng_tian_guard` 承天守护（`effect_chance` = 受到谋略伤害时改以统率参与属性对抗的判定概率，缺省 0.35，可带 `effect_chance_scaling`，施加时冻结；v4.60），`damage_reduction_pierce` 看破/无视减伤（`rate` 为穿透比例，支持 `rate_scaling` / `rate_cap`，写法见 8.3）、`critical` 会心 / `strategy_critical` 奇谋（`effect_chance` 触发概率，缺省 100%；`rate` 会心伤害加成增量，叠在基础 +100% 之上、缺省 0——"提高 30% 会心伤害"即 `rate: 0.3`；多个会心状态并存时概率相加、加成相加且基础只计一次，"提高友军 N% 会心"写 `effect_chance: 0.06` 即可） |
| 伤害改道 | `damage_share` 伤害分担（**必须 `rate`** 分担比例 (0, 1]；须施加给队友，分担者 = 施加该状态的单位；最终减伤序列里的条目，见 5.2.6）、`cleave` 群攻（`rate` 溅射比例 [0, 1]：普攻主伤害结算后，对主目标同队其他单位追加 `rate` 倍派生伤害） |
| 兵种专用 | `xiang_bing` 象兵（通用特殊状态：伤害延后结算 + 灼烧时获得群攻及混乱，见 5.2.6） |

### 5.2.1 铁索连环（`chain_link`）专用参数

```jsonc
{
  "state_id": "chain_link",
  "duration": 2,
  "removable": true,
  "rate": 0.15,                                  // 反馈比例：受到最终伤害 × 15%
  "rate_scaling": { "attribute": "INTELLIGENCE", "a": 1853, "b": 1853, "c": 1 },          // v4.71 专用键
  "heal_ratio": 0.05,                            // 治疗比例：Σ反馈最终伤害 × 5%（2026-11-23 由 effect_chance 改名）
  "heal_ratio_scaling": { "attribute": "INTELLIGENCE", "a": 1853, "b": 1853, "c": 1 },    // v4.71 专用键
}
```

- 持有者受到最终伤害时（普攻/战法/DOT 均触发），反馈 `floor(最终伤害 × rate × 智力factor)` 给**其余持有者**；
- **反馈是无来源伤害（v4.79，用户口径 2026-12-03/04）**：施加者阵亡后反馈照常（不再崩溃）。数值 = 固定基础伤害（谋略）只走目标侧管线——目标的受到伤害增减、进阶减伤、伤害浮动、警戒/分担/延后、抵御、免疫照常；施加者侧全部不参与（会心/奇谋、必中、看破、破阵、进阶增伤、保底伤害、兵种克制、士气、虚弱、造成伤害增减、倒戈/攻心/奸雄）；**不可规避**；"造成伤害时"与"受到伤害时"触发器都不派发；累计量账本双方都不记；
- 铁索触发的反馈不再触发铁索（防递归）；反击要求普攻身份，反馈不触发反击；目标侧受击类效果（警戒、抵御等）照常；
- **对战统计**：反馈伤害计入战报总结里施加者的造成伤害与来源战法伤害（事件 payload 带 `sourceless` 与 `credit_owner`），但对战中无来源（事件 `actor_id` 为空）；战报行文案（2026-12-04 用户逐字给定）：`由于【铁索连环】的效果， 武将a 损失了XXX兵力`；被抵御时：`由于【抵御】的效果，武将a 因【铁索连环】损失的兵力为0。`（对铁索状态免疫的单位不会被施加状态，无免疫文案）；
- 每次反馈遍历结束后，施加者恢复 `ceil(Σ反馈最终伤害 × heal_ratio × 智力factor)`（受疗修正/伤兵池封顶照常；施加者已阵亡则不治疗）；
- 两个智力 factor 在**施加时**按施加者智力冻结（占位数值 1853，可调）。**键名（v4.71 更正）**：反馈比例用 `rate_scaling`、治疗比例用 `heal_ratio_scaling`——此前误借 `output_scaling` / `effect_chance_scaling` 通道，旧键对 `chain_link` 直接报错；因子 1 + 智力/1853；JSON `state` 动作路径同样支持（v4.71 起此前恒为 1.0）；
- 指挥来源的链在施加者阵亡后随 provider 失效停止反馈；**主动/突击等一次性施加的链（如连环计）在施加者阵亡后状态仍在、反馈照常（v4.79）**；持有者阵亡、状态被移除后停止反馈。

竞技场（`arena_*`）增减伤与发动率状态（续 5.2 速查表）：

| 分类 | `state_id` |
|---|---|
| 增减伤 | `arena_outgoing_up` 造成伤害增加、`arena_outgoing_down` 造成伤害降低、`arena_incoming_up` 受到伤害增加、`arena_incoming_down` 受到伤害降低 |
| 最终增减伤 | `arena_final_up` / `arena_final_down` / `arena_final_incoming_up` / `arena_final_incoming_down` |
| 发动率 | `arena_activation_up` / `arena_activation_down`（配合 `rate`） |

持续伤害类型的伤害性质：`burn` / `flood` / `poison` / `sandstorm` / `rebellion`
偏谋略，`rout` 偏兵刃；具体以引擎当前状态定义为准。


### 5.2.2 刚毅（`gang_yi`）与洞察（`insight`）：负面免疫语义

```jsonc
{
  "state_id": "gang_yi",
  "duration": 1,
  "removable": true,
  "effect_chance": 0.35,                         // 拦截/净化共用概率（0.35 = 35%；原 rate 键已改名）
  "effect_chance_scaling": { "attribute": "INTELLIGENCE", "a": 1853, "b": 1853, "c": 1 }
}
```

- **负面范围**：控制（缴械/计穷/震慑/混乱/虚弱/禁疗/嘲讽/挑拨/破坏/**伪报/捕获**）
  + 威慑 + 持续伤害（灼烧/水攻/中毒/溃逃/沙暴/叛逃）及其预备形态 + 遇袭
  + 铁索连环 + 虎嗔/掠阵/枪舞标记/长焰 + 受伤提升/造成伤害降低类 arena 状态
  + **负值**属性修饰（正值为增益，不属于负面）；
- **敌军限定**：只拦截/净化**敌军来源**的负面；友军来源照常施加/持有；
- **拦截**：被施加负面时按 `effect_chance` 掷骰，**每个状态判定一次**——成功则
  该状态施加失败；失败则施加成功，且该负面后续生效（DOT tick 等）**不再判定**
  （拦截只发生在施加准入，天然满足“只判一次”）；刷新（重复施加同 id）
  算新的施加，重新判定；
- **判定粒度 = 施加了几个状态（施加组，2026-11-26）**：一个状态不管影响
  几个属性都只判一次。见下方“施加组 `admission_group`”；
- **净化**：刚毅被施加（含刷新）时，对持有者**已有的敌军负面**按状态逐个
  （施加组整组）用同一 `effect_chance` 判定一次：成功 → 移除
  （STATE_REMOVED，reason=GANG_YI_PURGE）；失败 → 保留且照常生效；
  **捕获不可被刚毅净化**（拦截新施加不受影响）；
- **伪报压制天然兼容**：刚毅实例来源为指挥/被动时，被伪报压制后实例失效，
  拦截与净化随之停止（虚实奇谋被伪报后不再施加/触发刚毅）；
- **洞察**复用同一机制，仅两点不同：范围=控制白名单 9 态（**不含**伪报/
  威慑/捕获，伪报“无视洞察”规则保留）；概率=100%（无掷骰）。洞察落地时
  **净化**已有控制（原“持有期压制”语义于 2026-11-15 废除）。

#### 施加组 `admission_group`：判定 / 净化 / 转移的粒度（2026-11-26）

一个“状态”由两个维度标识：**标签**（`admission_group`）+ **施加批次**。
同标签、同一次施加（同批次）的多个状态实例被当作**同一个状态**：

- 刚毅 / 洞察只判定一次：整组生效或整组失败；
- 净化 / 驱散按状态计名额（`max: 1` 清掉一整组），命中则整组移除；
- 转移的“随机 N 种”按「状态 × 批次」计种，只转走命中的那一批；
- 属性修饰的叠层上限按批次计：一批含多个属性算 1 层。

**不同时机施加的同标签状态批次不同**——第 1 回合与第 2 回合各触发一次
破绽降低四维，是两个状态，净化 / 转移时互不影响。

```jsonc
// 例 1：一个状态影响四个属性（傲睨王侯的破绽降低四维）——只判一次
{ "type": "attribute", "attribute": "combat", "mode": "percent", "amount": -0.03,
  "admission_group": "pozhan", "duration": 99, "max_stacks": 15, "stack_group": "ao_ni" }

// 例 2：“施加缴械和计穷”作为一个状态——两个动作打同一标签，只判一次
{ "type": "state", "state_id": "disarm", "admission_group": "jian_xie", "duration": 1 }
{ "type": "state", "state_id": "silence", "admission_group": "jian_xie", "duration": 1 }

// 例 3：互相独立的两个状态——不写标签（或写不同标签），各自判定
{ "type": "state", "state_id": "disarm", "duration": 1 }
{ "type": "state", "state_id": "silence", "duration": 1 }
```

- **缺省规则**：`attribute` 的 `combat` / `all` / 多属性数组、`steal` 的多属性
  偷取自动视为同一组（它们在语义上就是一个“属性降低 / 属性偷取”状态），
  不写标签也只判一次；显式 `admission_group` 只用于给标签起名（战报 /
  扩展用）。单属性动作、单个 `state` 动作不分组。
- **`state` 动作写法注意**：标签**不跨动作自动合并**——要合并必须显式给
  每个动作写同一个标签（如例 2）。
- **偷取守恒**：偷取被刚毅 / 洞察挡住时，偷取方也不获得属性。
- **战报**：`由于 XX 的刚毅，缴械 对 XX 无效。`；同组合并成一行
  （`由于 XX 的刚毅，缴械、计穷 对 XX 无效。`）；属性修饰显示为
  “属性降低”。

### 5.2.3 通用特殊状态（`special_states`）：状态名与功能解绑

战法里的特殊命名状态（长焰/龙胆/虎嗔等）不必再逐个写死实现：在
`skills.json` 顶层 `special_states` 段定义状态（**状态名与功能解绑，
效果以 JSON 效果列表配置、随时可改**），施加时效果随参数一起冻结。

> **使用约定（2026-11-21）**：只有当战法描述里出现明确的自定义状态名
> （如"长焰""掠阵""破绽"）或用户明确要求时，才允许新增 `special_states`
> 定义；战法内部的功能性状态（如功不唐捐的增伤）一律复用既有状态 +
> 过滤字段（如 `arena_outgoing_up` + `requirement`）表达。

```jsonc
// skills.json 顶层（与 skill_library 平级）
"special_states": {
  "chang_yan": {
    "name": "长焰",
    "side": "debuff",              // buff / debuff：驱散净化与刚毅分类
    "effects": [
      { "kind": "damage_taken_up", "damage_type": "STRATEGY", "rate": 0.04 }
    ]
  },
  "long_dan": {
    "name": "龙胆", "side": "buff",
    "effects": [ { "kind": "attribute_up", "attribute": "ALL", "rate": 0.07 } ],
    "rate": 0.07,                  // 可选：施加动作未写 rate 时的缺省幅度
    "rate_scaling": { "attribute": "ATTACK", "a": 250.4, "b": 514.7, "c": 1 },
    "rate_cap": 0.09
  },
  "hu_chen": {
    "name": "虎嗔", "side": "debuff",
    "settle_mode": "keep",       // v4.79：行动开始只结算未结算层、不移除
    "effects": [
      { "kind": "action_start_damage", "damage_type": "WEAPON", "coefficient": 0.2 },
      { "kind": "damage_rate_taken_up", "rate": 0.3 }
    ]
  }
}
```

效果原语（`effects[].kind`）：

| kind | 参数 | 语义 |
|---|---|---|
| `damage_taken_up` | `rate`、`damage_type` 可选 | 持有者受到该类伤害增加；与 `arena_*` 增减伤同池**线性叠加**（每层一条贡献） |
| `damage_rate_taken_up` | `rate`、`damage_type` 可选 | **伤害率提高**（v4.79，虎嗔口径）：持有者受到伤害时**伤害率 + rate**（与伤害率**加减**——原伤害率 100% + 两层 60% = 160%，不是 100% × 1.6），再照常乘会心 / 增减伤，**不进增减伤池**；`damage_type` 缺省不限类型（按"受到伤害时"原文；无属性伤害有伤害率，同样生效）；每层一个实例各贡献一份 rate；层数**实时读**（对普通伤害：后施加的层放大后续伤害，被移除 / 到期后不再放大；对**持续伤害跳伤只认施加时的层数**——v5.40 起施加时的层数随冻结数值定型，之后层数变化不影响已施加的跳伤）；虎嗔自身的行动开始结算也被放大 |
| `damage_dealt_up` | `rate`、`damage_type` 可选、`skill_type`（ACTIVE/ASSAULT）/`skill_slot`（INHERENT/CARRIED）可选 | 持有者造成该类伤害增加；同池线性叠加；写 `skill_type` / `skill_slot` 时只对来源战法匹配的伤害生效（按 `source_skill_id` 解析来源单位的战法运行时，普攻等无来源战法的伤害不匹配；功不唐捐"自带主动战法伤害提升"口径） |
| `attribute_up` | `rate`、`attribute`（ALL / 单属性） | 全属性或单属性百分比提升；线性叠加 |
| `action_start_damage` | `coefficient`、`damage_type` | 持有者**行动开始**时，同一状态实例按 coefficient 求和结算一次伤害。结算模式由定义的 `settle_mode` 决定（见下）；2026-11-23 伤害率原语由 `rate` 改名 `coefficient`，旧键报错 |
| `control` | `control_type`：`DISARM` / `STUN` / `HEALING_BAN` / `SILENCE` | 功能性禁用：生效即禁用（概率已在施加时结算）；缴械/震慑/禁疗/计穷引擎消费点统一裁决 |
| `immunity` | `immune_state`（`"silence,disarm"` / 数组 / 单值） | 持有者免疫列表内状态的**新施加**（模仿刚毅拦截，不做已有净化） |
| `received_recovery_up` | `rate` | 持有者受到治疗提升（与 `runtime_received_recovery_bonus` 同源线性叠加） |
| `damage_received_down` | `rate`、`damage_type`（WEAPON/STRATEGY/**NORMAL_ATTACK**） | 持有者受到该伤害的伤害降低（进 INCOMING_REDUCTION 池，线性叠加）；`NORMAL_ATTACK` 只对普攻来源生效（藏器口径） |

> **效果级 `rate_floor`**（v4.97 生效，藏器 0.3 / 择时 0.18 口径）：带 `rate_scaling_*` 的幅度原语（`damage_taken_up` / `damage_dealt_up` / `damage_received_down` /`activation_rate_up` 等）可写 `rate_floor`——施加冻结时 `rate × 缩放` 之后夹下限，施加者属性被压低时幅度不再线性跌破下限（此前该键是死键，写了静默忽略）。须与 `rate` 同写（只写 `rate_floor` 报错）。
| `activation_rate_up` | `rate`、`skill_type`（ACTIVE/ASSAULT）、`skill_slot`（INHERENT/CARRIED） | 持有者战法发动率提升（按范围过滤；择时"自带主动战法"口径） |
| `pierce_on_damage` | `chance` + `chance_scaling`（对象，单属性）或内联 `chance_scaling_*`、`chance_cap` / `chance_floor`、`rate` + `rate_scaling_*` | 持有者每次造成伤害按次掷骰 `chance`（判定时实时；缩放读持有者**实时属性**，缩放后执行 `chance_floor` / `chance_cap`——v4.61），成功则该次伤害附带 `rate` 无视防御（幅度施加时冻结；择时破阵口径） |
| `healing_transfer` | `transfer_rate`、`transfer_target`（`SELF`=施加者，多值） | 持有者受到的治疗按比例转移给目标（`transfer_target` 在施加时解析冻结；转移部分走完整治疗管线、防递归） |
| `dot_penalty` | `coefficient`、`state_id`、`damage_type`（WEAPON/STRATEGY，默认 STRATEGY）、`report_note` | DOT 惩罚（2026-11-19 泛化，原藤甲点燃 `burn_penalty`）：持有者**行动开始的 `on_action_start_special` 阶段**（DOT 结算之后、行动开始战法之前）若仍有 `state_id` 指定的持续伤害状态（如 `burn` 灼烧、`flood` 水攻），逐个该 DOT 实例按「DOT 施加者 × DOT 持有者实时属性」做 coefficient 倍攻击（伤害类型由 `damage_type` 决定；2026-11-23 伤害率原语由 `rate` 改名 `coefficient`，旧键报错；**这是独立的一笔实时伤害，不使用持续伤害的冻结数值**——v5.40 冻结口径不影响点燃）；数值来源=`stat_source_id` 重写为 DOT 施加者，事件归属=持有者自身；战报措辞由 `report_note` 数据驱动（`{持有者}（{DOT 中文名}状态的持有者）{report_note}，额外损失 X 兵力`）；DOT 施加者已阵亡则跳过该实例；一个 `dot_penalty` 只接受一个 `state_id`，不同 `state_id` 的 `dot_penalty` 可被同一武将持有并各自独立结算，相同 `state_id` 则刷新覆盖；施加时冻结的 rate 缩放不适用（coefficient>1 必须走定义效果，state 动作 rate 上限 1.0） |
| `damage_deferral` | `rate`（延后比例，开区间 (0, 1)，必填）、`installments`（分期数，缺省 3）、`reduction`（结算伤害降低，缺省 0.2）、`barbarian_bonus`（蛮族统领时每多 1 名蛮族武将的额外降低，缺省 0）、`report_note`（战报措辞，缺省“象兵”） | 伤害延后结算（2026-11-24，象兵口径）：持有者受到伤害时，本条目在最终减伤序列里按自己的来源档位排位，走到它时按**当前伤害值**拆出 `rate` 记账（定格）；之后的减伤只作用于即时部分。持有者随后 `installments` 次行动开始各结算一期，每期 = ceil(记账额 × (1 − reduction − 蛮族加成) ÷ installments)（施加者本人为蛮族时，按阵容计每多 1 名蛮族武将加一次 `barbarian_bonus`，阵亡仍算）；走非伤害扣兵（不吃增减伤、不发布 `DAMAGE_DEALT`、100% 进伤兵池）；持有者阵亡 / 战斗结束时未结算部分作废。完整示例见 5.2.6 |
| `states_while_state` | `while_state`（被监视的状态 ID，必填）、`states`（授予的 state 动作数组，至少一条，只支持 `state` 动作） | 持有某状态时获得状态（2026-11-24，象兵“自身灼烧时，获得 50% 群攻及混乱”口径）：持有者**行动开始的 `on_action_start_special` 阶段**（持续伤害结算之后）若仍生效地持有 `while_state`，把 `states` 施加给持有者本人；不再持有时什么都不做，之前授予的状态按自身时长到期。固定在 special 阶段判定（不受 `trigger_phase` 影响）：被监视的状态若在本次行动开始到期，先到期、后判定 |
| `track_damage_taken` | 无参数（v4.82，击其惰归口径） | 持有者每次受到伤害（不限类型）把**实际损兵**累计进框架账本（施加 / 刷新清零重记）；供 `action_start_damage_branch` 读取 |
| `action_start_damage_branch` | `threshold_ratio`（(0,1]，× 持有者最大兵力）、`heal_coefficient` + `heal_attribute`（真分支治疗率与属性）、`buff_state`（真分支施加的状态条目，已解析）、`fallback_damage_type`（WEAPON/STRATEGY）+ `fallback_coefficient`（假分支全体伤害） | 行动开始分支结算（v4.82，击其惰归口径）：读 `track_damage_taken` 的累计——≥ 阈值 → 恢复自身兵力（治疗率 × 施加者实时属性）+ 施加 `buff_state`；否则对存活敌军全体造成 `fallback_damage_type` × `fallback_coefficient` 伤害（逐目标查判负锁存）；结算后自移除（`settle_mode: remove` 口径） |

定义的 `effects` 允许为空数组（v4.83）——零效果纯计数标记状态（如操权御衡的「权柄」层数，供 `rate_per_stack` 读取）。施加用普通 state 动作（`"type": "state", "state_id": "chang_yan"`），
`stack_mode: instance` 逐层叠实例；动作 `rate`（施加时冻结后）覆盖定义
幅度，`rate_kind` 指定只覆盖某个 kind（虎嗔：`rate: 0.2,
rate_kind: "action_start_damage"`，伤害率提高保持 30%）。

**行动开始结算模式（`settle_mode`，v4.79）**：定义级字段，两值——
`remove`（缺省，历史行为）= 行动开始把全部实例求和结算并移除；
`keep`（虎嗔口径）= 只结算**未结算过**的实例（求和打一次）、打"已结算"
标记、**不移除**——已结算层在持有者后续行动不再造成伤害，实例保留到
自然到期 / 叠满移除。配合 `damage_rate_taken_up` 即虎嗔口径："持有者
行动开始受到 20%×未结算层数兵刃伤害（每一下同时按持有层数 +30%/层），
保留到叠满三层立即结算（60% + 90% = 150% 一击）"。

内置缺省定义：`chang_yan`（长焰）、`long_dan`（龙胆）、`hu_chen`
（虎嗔）、`po_zhan`（破绽，纯标记、无效果、不可驱散/净化——由
`distribute_state` 一次性分布、`remove_state` 逐层消耗，见 6.3.4）；
`special_states` 数据段可覆盖同名 ID。程序化配置未提供
`special_states` 段时按内置缺省注册。

**行动开始结算阶段（`trigger_phase`，2026-11-19）**：武将行动开始按
四个阶段依次结算——`on_action_start_states`（战法定义的特殊状态：
锦囊判定、虎嗔伤害等）→ `on_action_start_dot`（持续伤害：灼烧/水攻/
中毒等）→ `on_action_start_special`（依赖「是否持有某状态」检测才
触发的特殊状态：藤甲点燃等）→ `on_action_start_skills`（行动开始
战法）。特殊状态定义加 `trigger_phase` 字段声明自己在哪个阶段结算
（默认 `on_action_start_states`；不写该字段的常驻修正型状态
`attribute_up` / `damage_taken_up` 等没有行动开始结算，字段无意义）。
**改 JSON 即改状态触发时机**；`on_action_start_dot` 只对持续伤害类
状态有意义（其结算机制在引擎 DOT 管线——v5.40 起跳伤按施加时冻结数值
结算、只乘持有者当时最终减伤，见 5.4 与《伤害公式.md》DOT 节；普通特殊
状态移过去不会被结算）。同阶段内多个状态按 priority → 来源战法类型 → 施加顺序排序，
见 5.1 `priority` 字段说明。当前数据接线：`hu_chen`/`cang_qi` →
states，`teng_jia`/`teng_jia_wutu` → special，`xiang_bing` 的
`states_while_state` 效果固定在 special（DOT 之后判定）。

**状态转化**：定义可加 `convert_to` + `convert_round`（可选
`convert_duration`，缺省到战斗结束）——持有者行动开始且回合达到
`convert_round` 时移除全部实例并施加目标状态，目标效果按持有者
**当前**属性重新冻结（藏器→择时口径）。

### 5.2.4 免疫 / 治疗转移独立状态与按伤害量治疗

`immunity` 与 `heal_transfer` 也可以作为**独立状态**直接施加（效果与
特殊状态原语一致）：

```jsonc
{ "type": "state", "state_id": "immunity",
  "immune_state": "silence,disarm",   // 数组 / 逗号分隔 / 单值均可
  "target": "FIXED_ALL_TEAM", "duration": 99, "removable": false }
```

```jsonc
{ "type": "state", "state_id": "heal_transfer",
  "rate": 0.26,                       // 转移比例
  "transfer_target": "SELF",          // 转移目标模式（SELF=施加者；多值）
  "target": "FIXED_ALL_ENEMIES", "duration": 1, "removable": true }
```

- `immunity`：拦截列表内状态的**新施加**（模仿刚毅/洞察的施加拦截；
  不做已有状态净化；`STATE_APPLICATION_REJECTED` reason=
  `IMMUNITY_PROTECTION`）。
- `heal_transfer`：持有者受到的治疗按比例转移给目标（施加时按施加者
  解析冻结目标 ID）；转移部分走完整治疗管线（受转移目标的禁疗/受疗
  修正/伤兵池约束），防递归；目标死亡或状态被驱散后转移停止。
  **战报与归属（v4.88 用户口径）**：转移行按转移战法归因——
  `由于【移花接木】的作用，{原治疗者}为{转移目标}恢复{n}兵力`（原治疗
  战法不出现在转移行；优先级高于换执行者/普通治疗行句式）；转移目标被
  禁疗拦截时逐字 `由于{转移目标}处于禁疗状态，本次【移花接木】无效。`
  （持有者保留部分照常落地）。**统计与账本**：转移治疗算转移战法造成的
  治疗——计入转移战法条目（施加者名下）的 recovery，溢出账本
  （heal_overflow / heal_dealt / heal_requested）转移部分也按施加者记；
  受益武将/队伍 troops_recovered 按受益者记；UNIT_HEALED 触发器的
  source 维持原治疗者（物理来源语义）。
- `runtime_received_recovery_bonus`（受到治疗提升）已开放 JSON 入口：
  `{"state_id": "runtime_received_recovery_bonus", "rate": 0.16}`。

按伤害量百分比治疗（草船借箭反向口径：按**造成**伤害治疗）：

```jsonc
{ "type": "heal_by_damage", "ratio": 0.3,
  "ratio_scaling": { "attribute": "ATTACK", "a": 322.5, "b": 583.4, "c": 1 },
  "target": "SELF" }
```

- 来源量取最近一次 `damage` **动作**的实际伤害；本批次动作没有
  `damage` 动作时回退触发事件 payload 的 `damage`（如
  `DAMAGE_DEALT` 联动）。
- 配套触发条件与分支：
  - `conditions.source_is_highest_attribute: "ATTACK"`——事件主体是己方
    （含自己）该属性最高的存活单位（非攻制胜「武力最高武将」口径；
    建议配 `use_source_as_actor: true` 使动作以该单位为施法者）；
  - conditional 分支 `conditions.owner_names: ["董卓"]`——施法者名字匹配
    （飞熊军董卓统领特判口径）；
  - conditional 分支 `conditions.subject_troops_ratio_below_actor: true`——受击者
    **受击前**兵力比例**严格小于**攻击者当前比例（先登死士偷统率口径，
    2026-11-19；受击前兵力=事件 payload 剩余兵力+本次伤害；攻击者取
    触发事件对方单位 `TRIGGER_COUNTERPART`）。
- 遇袭（`ambush`）语义：持有者**行动滞后最后行动**（与先攻相反；
  同时持有先攻+遇袭按正常速度判定）——引擎 `ActionOrderSystem` 既有
  实现。

### 5.2.5 威慑（`intimidation`）：绑定失效一个非阵法战法（2026-11-22，2026-11-28 重写）

威慑的口径是"使持有者的**一个**除阵法外的技能失效"，不是眩晕。
**v4.57 重写（2026-11-28 用户口径）**：失效对**所有战法类型**一致生效——
此前引擎只压制引擎原生施放路径（主动/突击），JSON 触发器驱动的指挥/被动/兵种
免疫威慑；重写后统一走封禁查询（`intimidation_seal_support.py`）：

- **施加时绑定**：施加威慑时从持有者已装载的非阵法战法
  （ACTIVE/ASSAULT/PASSIVE/COMMAND/TROOP，按槽位排序）中**随机选取一个**，
  记录到威慑实例（`bound_provider_ref`）；被绑定战法随即失效：
  - 触发器一律不发动（框架 `_fire` 在条件满足、概率判定前拦截，含
    PRE_BATTLE_SKILL / 行动开始 / 受击 / ROUND_START 等全部时机）；
  - 引擎原生主动/突击不能施放，准备中的主动被打断；
  - **它已施加给任何人（含队友与自身）的状态暂停**（来源封禁：
    `state_source_seals`，状态层面按来源战法判定；执行者 ≠ 拥有者的状态
    按队伍回退定位），解除后自动恢复；
- **优先未绑定**：选取时排除已被其他威慑实例绑定的战法；若持有者全部
  非阵法战法已被威慑，则本次施加失败（发布 `STATE_APPLICATION_REJECTED`，
  规则 `690222_INTIMIDATION_EMPTY_ELIGIBLE_POOL_UNSUPPORTED`）；
- **不刷新、可多实例共存**：框架施加路径对威慑跳过同来源刷新逻辑，永远走
  引擎协调器完整施加——重复施加产生新实例（各自绑定不同战法）；
- **刚毅拒绝**：刚毅持有者免疫威慑施加；
- **可净化**：按普通负面状态规则驱散/净化（施放者等级判定照常）；
  净化后战法与其状态恢复生效；
- **自豁免**：威慑实例自身不参与"来源被封则暂停"（镜像互封不递归）；
  被伪报的持有者，其威慑照常被压制（伪报优先，同 v4.56 口径）。

战报文案（逐字，2026-11-28 用户确认）：
`X 获得状态【威慑】：【战法名】失效`；
`因为X的威慑效果，战法名无法发动`（触发器停发/施放被拒共用）；
`X 的战法均已失效，【威慑】施加失败`；
`X 的状态【威慑】到期：【战法名】恢复生效` /
`X 的状态【威慑】被净化：【战法名】恢复生效`；
来源暂停的属性变化另起一行：`Y 因【威慑】效果失效：统率 -200（320 → 120）
（来源 X，战法名）`（解除时为"解除，效果恢复"）。

典型用法（承天靖世①）：受击威慑触发器 + `state_id: "intimidation"` +
`target: "SINGLE_RANDOM_ENEMY"`。

统率守护（`cheng_tian_guard`，2026-11-22，承天靖世③）：持有者受到谋略伤害时，
引擎按概率判定（概率取自状态自身的 `effect_chance`，缺省 0.35，可带
`effect_chance_scaling` 并在施加时冻结——v4.60 起不再用常量），成功则**本次伤害**以防守方统率参与属性对抗
（`target_defense_override`，逐次判定不改状态）；守护的逐次改属性判定只作用于
实时结算——DOT 跳伤不做守护判定（v5.40 起跳伤按施加时冻结数值结算，
防方属性已在施加时计入冻结数值，并非 DOT 免防御，叛逃等 `ignore_defense` 的
持续伤害除外）；
本次伤害配置 `ignore_defense` 时不判定。

恐惧（`fear`，v4.92）：压制持有者一切**初始概率 < 1.0** 的主动效果——主动 / 突击
战法整体（在发动率掷骰之前判定，准备战法第二段不再判定）、被动 / 阵法 / 兵种 /
指挥的触发器级 `chance`、动作级 `chance`。每次尝试发动按恐惧自身的
`effect_chance`（**必填**，例如 1.0；梦·威震华夏按施放次数分支衰减
100 / 75 / 50 / 25%）掷骰，成功则阻止且原效果的骰不掷；判据读声明概率，不计
bonus 与发动率增减。写法 `{ "state_id": "fear", "effect_chance": 0.75, "expires_round": 2 }`。
归类（v4.97 重分类，2026-12-13 用户口径）：**负面状态 + 控制状态**。可被**净化**
（cleanse，走既有等级净化机制——来源战法类型等级 ≥ 恐惧来源等级才可移除，
梦·威震华夏为主动来源、任何类型都可净化）；**驱散不作用**（dispel 只作用增益）；
免疫按名单拦新施加（`immune_state` 含 `fear`）；已持有（含失效中）再施加 =
「施加无效」（不刷新时长）；刚毅 / 洞察对它一并生效——敌方施加恐惧可被刚毅拦截、
刚毅 / 洞察施加时净化已身恐惧。详见 `Guide/状态说明/状态说明.md`。

### 5.2.6 最终增减伤的结算顺序与象兵（2026-11-24）

目标侧的**最终受到伤害增加 / 降低**不是一次性合并，而是排成序列逐条结算：

- 先结算攻击方的全部最终增伤 / 减伤（线性合计）；
- 目标侧条目按来源战法类型 **被动 → 阵法 → 兵种 → 指挥 → 主动/突击** 排序，
  同类型按施加先后（先施加的先算），每一条都作用于“走到它时的伤害值”，
  条目之间相乘。例：施加顺序为 指挥 a → 兵种 b → 被动 c → 指挥 d，
  实际结算顺序为 被动 c → 兵种 b → 指挥 a → 指挥 d；
- **警戒**（`vigilance`）、**伤害分担**（`damage_share`）、**伤害延后**
  （`damage_deferral`）也是这个序列里的条目，各按自己的来源类型排位；
- 看破（`damage_reduction_pierce`）穿透最终减伤乘积，警戒同样被穿透。

**警戒**是序列里的可消耗条目：走到它时当前伤害值 ≥ max(100, 持有者最大兵力的 6%)
才按参数减伤并扣 1 层（每次伤害至多 1 层），不足则不生效、不消耗；
持续伤害跳伤同口径。排位在警戒之前的减伤会先把伤害压低，可能使警戒不再触发。

**伤害分担**（`damage_share`，2026-11-24 开放 JSON 入口）：

```jsonc
// a 的被动：为队友 b 分担 15% 伤害（须施加给队友；分担者 = 施加该状态的 a）
{ "type": "state", "state_id": "damage_share", "rate": 0.15,
  "target": "SINGLE_ALLY_PRIORITY_NOT_COMMANDER", "duration": 99, "removable": false }
```

`rate` 必填（(0, 1]）。b 受到伤害时，走到分担条目按当前伤害值拆出 15% 交 a：
a 的扣兵量在那一刻定格，走非伤害扣兵（不吃增减伤、100% 进伤兵池），也吃不到
b 身上的其他减伤；b 继续按剩余 85% 结算。a 的被动（被动档）排在 b 的象兵
（兵种档）之前：伤害 x → a 分担 0.15x → b 即时 0.425x、延后 0.425x。

**伤害延后结算**（`damage_deferral`）与**灼烧联动**（`states_while_state`）——
象兵（`xiang_bing`）的完整写法：

```jsonc
// skill_library：兵种战法，战前给全队施加状态 xiang_bing
"xiang_bing": {
  "name": "象兵", "type": "TROOP",
  "required_troop_type": "CAVALRY", "special_troop_id": "XIANGBING",
  "target": "FIXED_ALL_TEAM",
  "triggers": [{ "event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
    { "type": "state", "state_id": "xiang_bing", "target": "FIXED_ALL_TEAM",
      "duration": 99, "removable": false }]}]
}

// special_states（与 skill_library 平级）
"xiang_bing": {
  "name": "象兵", "side": "buff",
  "effects": [
    { "kind": "damage_deferral", "rate": 0.5, "installments": 3,
      "reduction": 0.2, "barbarian_bonus": 0.1 },
    { "kind": "states_while_state", "while_state": "burn",
      "states": [
        { "state_id": "cleave", "rate": 0.5, "target": "SELF",
          "duration": 1, "removable": false },
        { "state_id": "confusion", "target": "SELF",
          "duration": 1, "removable": false }]}]
}
```

- 全队每次受到伤害：走到象兵处（兵种档）按当时伤害值拆出 50% 记账，
  之后的减伤只削即时部分；拆出量定格（向上取整）。
- 持有者随后 3 次行动开始各结算一期，每期 = ceil(记账额 × 结算系数 ÷ 3)，
  结算系数 = 1 − 0.2；携带者本人为蛮族（武将字段 `barbarian`，见
  [`CUSTOM_GENERALS.md`](CUSTOM_GENERALS.md)）时，部队每多 1 名蛮族武将
  再减 0.1（按阵容计，阵亡仍算）。例：记账 936 → 每期
  ceil(936 × 0.8 ÷ 3) = 250；蛮族统领且另有 1 名蛮族武将 →
  ceil(936 × 0.7 ÷ 3) = 219。
- 结算走非伤害扣兵：不经伤害管线、不吃增减伤、不发布 `DAMAGE_DEALT`
  （不触发“受到伤害时”类效果）、100% 进伤兵池；战报单独成行
  （`X 的象兵将 N 点伤害延后结算（分 3 期，每期 P 点，待结算 T 点）` /
  `X 的象兵延后伤害结算，损失 L 点兵力（剩余 R 点待结算）`）。
- 持有者阵亡或战斗结束时，未结算部分作废；分期扣兵打死持有者时正常判负。
- 持有者行动开始（持续伤害结算之后）仍处于灼烧状态时，获得 `cleave`
  （50% 群攻）与 `confusion`（混乱），持续到本次行动结束；灼烧已到期则不再获得。
- 攻城值 / 行军速度属战略层属性，不建模（`notes` 机读镜像 + `Guide/暂未实现部分` 文档；v5.26 起 notes 只允许未实现/待确认记录）。

### 5.3 控制、增益、减益示例

```jsonc
{
  "state_id": "stun",              // 震慑：无法行动
  "chance": 0.25,                  // 25% 概率施加
  "effect_chance": 1.0,
  "expires_round": 1
}
```

```jsonc
{
  "state_id": "first_aid",         // 急救：受到伤害后按治疗率回复
  "heal_coefficient": 0.5,         // 治疗率 50%（2026-11-23 由 rate 改名）
  "attribute": "INTELLIGENCE",     // 可选：影响属性
  "chance": 1.0,
  "expires_round": 2
}
```

```jsonc
{
  "state_id": "arena_incoming_up", // 受到伤害增加
  "rate": 0.2,                     // +20%；方向由 state_id 决定
  "damage_type": "STRATEGY",       // 可选：只影响谋略伤害
  "chance": 0.5,
  "expires_round": 2
}
```

> `rate` 是正数幅度，不要用负号表达“降低”；降低使用 `*_down` 状态。
> `first_aid` / `recuperation` 默认按治疗公式计算，来源兵力/属性/进阶在施加时冻结。

### 5.4 持续伤害 DOT

```jsonc
{
  "state_id": "burn",
  "expires_round": 3,
  "continuous_damage_coefficient": 0.5
}
```

- `continuous_damage_coefficient` 必填，否则构建报错；
- DOT 在目标自己的行动开始结算，每回合最多一次；
- 完整单跳数值在施加时算出并**冻结**进状态（v5.40：施加时双方属性兵力、双方一般增减伤、攻方最终增伤、虎嗔施加时层数、进阶、士气、克制、保底；会心 / 奇谋施加时判定一次、无随机浮动），跳伤 = 冻结数值 × 持有者**当时**最终减伤（施加之后施加方属性 / 兵力 / 增减伤 / 会心变化与阵亡、持有方一般减伤变化都不影响，详见 `Guide/伤害、伤兵和回复公式/伤害公式.md` DOT 节）；
- DOT 的“施加概率”和“生效概率”仍分别使用 `chance` / `effect_chance`。

### 5.4.1 “第几回合获得什么状态”的统一实现（规范化）

凡“战斗前 x 回合获得 X”、“战斗第 N 回合（起）获得 X”这类描述，**不要**
用 `ROUND_START` 触发器逐回合模拟，统一按下表在战前准备阶段（指挥/被动/
阵法/兵种战法的 `apply_states`）一次性施加：

| 需求语义 | JSON 写法 | 行为 |
|---|---|---|
| 战斗前 x 回合获得 X | `apply_states` 战前施加 X，`duration: x` | 持有者第 x+1 回合**自身行动开始前**自动失去 X（`STATE_EXPIRED`） |
| 第 N 回合起获得持续伤害 X | 预备形态：`state_id: "X"`, `prepared: true`, `convert_round: N` | 战前施加“X（预备）”；第 N 回合目标行动开始（结算前）转换为 X 并继承战前冻结的伤害参数 |
| 第 N 回合起获得休整（到结束或 y 回合） | 预备形态：`state_id: "recuperation"`, `prepared: true`, `convert_round: N`, `duration: 99`（或 y） | 同上；治疗参数（治疗率×施放者智力）在战前冻结 |

三种模式的共同规则：

- 状态都在**战前准备阶段施加**，参数（持续伤害系数、治疗率受智力影响）
  按施加时刻的属性**冻结**，后续属性变化不影响；持续伤害的**完整单跳
  冻结数值**同样在**战前施加时刻**按当时双方属性/增减伤算好（v5.40，预备形态
  转换出的正式状态直接继承该冻结数值）；
- 转换时机在持有者**行动开始、持续结算之前**（`mark_action_start` 之前）：
  第 N 回合获得 X 的目标当回合行动时就结算第一次 DOT / 第一次治疗；
- 若第 N 回合行动开始时“X（预备）”已被移除，则**不获得** X（转换是引擎按
  `convert_round` 的自动行为，旧 `transition_states` 键已于 v4.81 退役）；
- “X（预备）”是独立状态（`X_prepared`），持续伤害类按减益、休整类按增益
  归类；默认 `removable` 随来源类型推导。

预备形态 JSON（以第 2 回合水攻为例）：

```jsonc
{
  "state_id": "flood",
  "prepared": true,
  "convert_round": 2,
  "expires_round": 5,
  "continuous_damage_coefficient": 0.72
}
```

> 跳伤系数不按属性缩放——持续伤害条目写 `scaling` / `output_scaling` 会报错，公式本身取施放者当时的智力 / 武力。

- 也可以直接把 `state_id` 写成 `flood_prepared`（等价 `prepared: true`）；
- `prepared` 目前支持六种持续伤害 `burn` / `flood` / `poison` / `rout` /
  `sandstorm` / `rebellion`，以及恢复状态 `recuperation`；`convert_round`
  必填（≥1）；
- 转换出的持续状态持续 `expires_round` 回合，从转换回合起算（第 N 回合
  行动即结算第一次 DOT）；转换出的休整同理从第 N 回合行动开始治疗；
- 官方示例：于吉「兴云布雨」（`xing_yun_bu_yu`，第 2 回合敌军全体 5 回合
  水攻）、左慈「金丹秘术」（`jin_dan_mi_shu`，前 2 回合 35% 规避 +
  第 3 回合起我军全体休整到战斗结束）。

### 5.4.2 “每回合发动”类效果的时机（2026-11-16 口径）

官方描述里的时点用词决定触发器事件：

- **“每回合……”“回合开始……”“第 N 回合……”** → `ACTION_START_SKILLS`：
  在**战法携带者的行动开始时**发动，且位于该单位的**状态类效果之后**
  （DOT 结算等已先行完成）、主动战法与普攻之前。同一携带者多个此类战法
  同时满足时，按 **被动 → 阵法 → 兵种 → 指挥** 依次发动（同类按声明顺序）。
- **发动阶段由战法类型决定**：被动 → 阵法 → 兵种 → 指挥。**不允许**用字段覆盖阶段
  （`pre_battle_stage` 已废弃，配置会直接报错）——什么类型就在什么阶段发动。
- **战前效果写 `PRE_BATTLE_SKILL`**：被动/指挥由框架在各自阶段派发；阵法/兵种由装配
  installer 在 FORMATION / TROOP 阶段派发。不要写 `BATTLE_START`——那是**所有战前阶段
  之后**，会导致效果晚于别的阶段。
- 兵种必须 `type: TROOP` + `required_troop_type` / `special_troop_id`（全队兵种一致，
  如解烦卫=枪兵）；被动必须 `type: PASSIVE`（如太平道法）。类型写错就用错阶段。
- **“战斗回合开始”“第 N 个战斗回合”** → `ROUND_START`：整场战斗的回合开始，
  所有单位行动之前。仅带“战斗回合”字样的效果使用。

指挥战法的常驻效果（如锦囊妙计给全队挂「锦囊」）应在**战前准备**通过
`apply_states` 施加，而不是每回合重新施加。

### 5.5 治疗、驱散、净化与转换

固定治疗量：

```jsonc
"recovery": [150]                 // 请求恢复 150；实际受缺失兵力/伤兵池/禁疗限制
```

按治疗率动态计算（推荐用于有属性的治疗）：

```jsonc
{
  "type": "recovery",
  "heal_coefficient": 2.56,        // 治疗率系数（2026-11-23 由 rate 改名，旧键报错）
  "attribute": "INTELLIGENCE",
  "source_troops": "CASTER",
  "target": "SINGLE_LOWEST_TROOPS_TEAM"
}
```

**不取属性的直接回复（v5.35，用户裁决）**：描述只写回复率、未写「受 X 影响」时，`recovery` 动作的 `attribute` 可**省略 / `null` / `"NONE"`**（三种写法等价，影响属性值 = 0），回复量 = CEIL(兵力回复 × 回复系数)，与施法者属性无关；显式写属性时行为不变。状态通道（first_aid / recuperation）的 `attribute` 本就可省。

**回复量乘进阶系数（v5.38）**：治疗公式为
`H = CEIL((兵力回复 + 影响属性值) × 回复系数 × (1 + 有效进阶数 × 0.02))`，
有效进阶数 = 进阶数 + (典藏已激活 ? 1 : 0) + (动态已激活 ? 1 : 0)（上限 7），
取**发动该回复的武将**（急救 / 休整等状态类取施加者、施加时冻结；自疗类取
持有者自身）。所有按回复率计算的回复——`recovery` 动作、急救 / 休整、
受击后支援、奇偶回合团队支援、锦囊主将治疗、回元累计受击回血等——都乘这个
系数；固定数值回复（`amount`）与按伤害比例回复（`heal_by_damage`、倒戈 /
攻心吸取等）不走回复率公式，不乘。

**阵亡即停（v5.38）**：执行者在动作内部阵亡（或已终局）后，该动作**剩余目标
不再结算**、不抛异常，已结算部分保持不变，对战正常继续（典型：群攻逐目标
结算中途被反击致死，此前抛 `InvalidDamageParticipantError` 整场中断）。
伤害与多层伤害动作的逐目标循环都在每次结算前检查执行者存活与终局锁存。

治疗率按累计量 / 已损失兵力加成（v4.70）：`recovery` 动作支持 `coefficient_bonus`
（写法同伤害动作），治疗率 = `heal_coefficient` + min(cap, per_unit × 进度)；
`scope: "TARGET"` 读**被治疗者**的量、逐目标计算。即时量 `troops_lost` = 被治疗者
当前已损失兵力（兵力上限 − 当前兵力），不走进度账本、不能 `consume`。治疗公式与
伤兵上限截断不变（`requested_recovery` 记的是截断后的值）。

```jsonc
// 文昭济民：治疗率 60%，受魅力和已损失兵力影响
{ "type": "recovery", "attribute": "CHARISMA", "source_troops": "CASTER",
  "heal_coefficient": 0.6,
  "coefficient_bonus": { "meter": "troops_lost", "scope": "TARGET",
                         "per_unit": 0.0002, "cap": 1.2 } }
```

**治疗平分（v5.41）**：`recovery` 写 `split_among_targets: true`：治疗量
（`heal_coefficient` / `amount`）按**实际目标数**平分——先平分再走公式、候选
不足按实际人数重平分；公式 / 进阶 / 受疗 / 伤兵池 / 事件派发不变，
`coefficient_bonus` 加成不平分；须与治疗量键至少一个同写。

驱散 / 净化 / 转换：

```jsonc
// 顶层简写：作用于战法本次选中的目标（不读取 target）
"dispel": { "max": 2 }                        // 驱散：每个目标最多移除 2 个增益
"cleanse": { "max": 2 }                       // 净化：每个目标最多移除 2 个减益
"dispel": { "max": [2, 4] }                   // 区间写法：每个目标随机移除 2-4 个（追亡夺气）

// 动作写法：支持 target（缺省 SELF = 执行者自己）
{ "type": "dispel", "max": 2, "target": "FIXED_ALL_ENEMIES" }
{ "type": "cleanse", "max": 2, "target": "SELF" }
```

- **驱散**（`dispel`）只作用于增益，**净化**（`cleanse`）只作用于减益；两者都受 `removable` 与来源等级限制（见 5.1 末尾规则表）。
- **`target`（v4.80）**：只有 `actions` 的 `dispel` / `cleanse` **动作**读取 `target`（缺省 `SELF` = 执行者自己）。顶层简写不读取 `target`——作用于战法本次选中的目标（2026-12-13 实测：顶层写 `"dispel": { "max": 2, "target": "FIXED_ALL_ENEMIES" }` 而战法外层目标是 `SELF` 时，被驱散的是自己身上的增益）。要驱散敌人：把战法外层 `target` 设为敌军，或改用动作写法 `{ "type": "dispel", "max": 2, "target": "FIXED_ALL_ENEMIES" }`（已入库的 `group` 写法照常工作）。
- 旧写法 `dispel: { "side": "buff" | "debuff" }` 仍能解析：`buff` 等价于 `dispel`，`debuff` 自动映射为 `cleanse`；新战法请直接写两个独立字段。
- `cleanse` 里写 `side` 会报错（净化天然只作用于减益）。
- `dispel` / `cleanse` 的 `max` 都支持区间写法 `[最小, 最大]`（顶层简写与动作都可以，
  v4.97 起两层一致）：执行时对每个目标随机取数量（追亡夺气“移除 2-4 个增益”；
  v4.81 修复 dispel 区间恒 1；v4.97 修复 cleanse 动作区间静默变不限数量、
  顶层写区间报错）。
- 执行顺序固定为：伤害 → 状态 → 治疗 → **驱散 → 净化** → 转移。
  （「转换」动作已随 `transition_states` 退役，v4.81。）
- 缘分、装备来源的状态任何情况下都不能被移除；属性修饰按符号分类（负值可净化、正值可驱散），真正无正负分类的状态（`amount` 为 0 / 缺失的属性修饰等）不会被驱散/净化。
- 特殊状态：捕获不可被驱散/净化；破坏、伪报、威慑按普通状态规则（`removable` + 施放者等级）判定。
- `removable` 写在状态实例上（施加时确定）；移除统一经引擎 `StateRemovalCoordinator` 判定，事件带 `removal_reason`。

---

## 6. `effects`、`actions` 与 `triggers`

### 6.1 `effects`：用一个数组控制顺序和目标

`effects` 适合“一个战法同时做多件事”，并且可以精确控制执行顺序：

```jsonc
"effects": [
  {
    "type": "state",
    "state_id": "first_aid",
    "heal_coefficient": 0.5,
    "expires_round": 2,
    "target": "SINGLE_RANDOM_ALLY"
  },
  {
    "type": "state",
    "state_id": "sure_hit",
    "expires_round": 2,
    "target": "SELF"
  },
  {
    "type": "state",
    "state_id": "arena_incoming_up",
    "rate": 0.2,
    "expires_round": 2,
    "target": "SINGLE_RANDOM_ENEMY"
  },
  {
    "type": "damage",
    "damage_type": "WEAPON",
    "coefficient": 1.5,
    "target": "FIXED_ALL_ENEMIES"
  }
]
```

`effects` 每项的 `type`：

| type | 主要字段 |
|---|---|
| `state` | `state_id` / `chance` / `effect_chance` / `rate` / `expires_round` / `duration` / `target` |
| `damage` | `damage_type` / `coefficient` / `final_rate` / `target` |
| `recovery` | `amount`（或 `value`）/ `target` |

规则：

- 六种类型都可写 `effects`（v4.81 起由统一执行路径按类型时机结算：`PASSIVE` / `COMMAND` 在战前准备、`ASSAULT` 在普攻命中后；2026-12-13 实测）；
- `effects` 按数组顺序执行；目标相同的连续效果会合并目标选择；
- 目标不同的效果各自选目标，某一组没有合法目标只跳过该组；
- `effects` 不能与旧式 `damage` / `apply_states` / `recovery` 混用；
- 不写 `target` 的效果沿用外层 `target`；
- `chance` / `final_rate` 按每个效果独立生效；`removable` 读取并按声明值生效（省略时按状态
  来源战法类型推导，见 5.1）。

### 6.2 旧式写法与 `effects` 的差别

不使用 `effects` 时，`damage` / `apply_states` / `recovery` 的固定顺序是：

```text
伤害 → 状态 → 治疗
```

因此“先加状态再打伤害”必须使用 `effects`；只加一个状态再打伤害，旧式写法通常也够用。
旧式写法也支持在每个 `damage` / `apply_states` 项上单独写 `target`。

### 6.2.1 统一执行路径：原生写法 = 动作（v4.81，2026-12-05）

**v4.81 起原生写法（`damage` / `apply_states` / `recovery` / `effects` /
`prepare_effects`）在构建期统一翻译成 `actions` 动作序列，由 `ActionExecutor`
唯一执行**：连续同目标的简写条目并入一个 `group`；条目没写目标时用顶层目标；
顶层是随机单体（或突击未写目标）时组复用载体（引擎目标选择）选出的目标，不二次
消耗随机数；顶层目标没有被任何条目引用时完全不选目标。被动的战前静态效果经
战前闸门（`pre_battle_actions.py`）改道：发动判定与目标选择仍由引擎完成（随机数
序列与原路径一致），效果由执行器结算，战报“发动了【】”与引擎同款、在效果之前。

v4.78 / v4.80 在两条路径之间设的能力边界随之**消失**——叠加、多候选、逐目标条件、
治疗率公式、属性差缩放、伤害附加键、特殊状态内联缩放、`rate_count`、`removable`、
刚毅/明策单次掷骰等，现在**两种写法行为一致**（写在哪边都生效）。历史上被报错
拦住的写法（辕门射戟定值、将门虎女虎嗔叠满分支、傲睨王侯 / 经天纬地 / 先登死士
死键）的根因即两条路径的实现分叉，本版本起不复存在。

仍然解析期报错的键（两条路径一致）：

| 报错键 | 原因 | 改写 |
|---|---|---|
| 状态条目：`scaling` / `output_scaling` | 幅度旧通道已退役（v4.81 收紧：此前动作路径静默忽略）；幅度用 `rate_scaling`、概率用 `chance_scaling` / `effect_chance_scaling` | 换键 |
| 持续伤害条目：`scaling` / `output_scaling` | 跳伤系数不按属性缩放（2026-12-04 用户确认） | 删除该键 |
| 状态条目：`uses`（增减伤八向 / 最终四向 / 会心 / 奇谋 / 抵御 / 警戒以外） | 只有这些状态族有生效次数消费点（v4.82 通用化；其余报“消费点未实装”） | 删除该键 |
| `transition_states`（旧写法 `own_states` / `remove_states`） | 已于 v4.81 退役（主库零用量；预备转换由引擎自动完成） | 删除该键 |
| 对"`spec.rate` 进不了运行参数"的状态写 `rate_scaling` / `rate_cap` / `rate_floor`（刚毅 / 明策 / 锦囊 / 免疫 / 急救 / 休整 / 援护 / 持续伤害 / 无幅度普通状态） | 幅度缩放只作用于 `rate` 能落进参数的状态：增减伤八向、发动率、破阵、警戒、倒戈、会心、群攻、奸雄、治疗转移、受疗加成、伤害分担与全部特殊状态（定义接收 `rate`） | 删除该键 |
| `chain_link` 写 `rate_cap` / `rate_floor` | `rate_scaling` 只冻结反馈比例因子（v4.80） | 删除该键 |

幅度缩放口径（v4.81 修订）：`rate_scaling` / `rate_cap` / `rate_floor` 作用于
`spec.rate` 能映射进运行参数的状态（增减伤 / 发动率 / 破阵 / 警戒 → `reduction_rate` /
倒戈·群攻·伤害分担 → `ratio` / 会心 → `bonus` / 转移 → `transfer_rate` / 特殊状态
由定义接收），**原生与动作两条写法都生效**——v4.80 只有动作路径生效（原生报错），
这是统一执行路径修复的静默差异之一。

`damage` / `state` **动作**的目标名仍只认复数 `CHOOSE_N_RANDOM_ENEMIES` 等（单数
只有 `group` 接受）；`final_rate` 两种写法都读取（v4.81）。`dispel` / `cleanse`
动作支持 `target`（v4.80 起），缺省 `SELF`。

**未知键一律报错**（v4.78）：伤害 / 状态 / 治疗条目都守卫，写错键名直接配置报错。
状态条目上的 `stack_group` 没有消费者（只有 `attribute` / `steal` / `remove_state`
动作与 `stack` 条件支持），同样报错。

原生路径 v4.78 补齐的一处内部缺陷（保留说明）：锦囊妙计经 `apply_states` 施加时，
来源智力快照此前恒为 0，现在与动作路径一样在施加时冻结。

v4.81 顺带修复的既有缺陷：`dispel` / `cleanse` 的 `max` 区间写法 `[2, 4]` 此前
被解析器误读恒为 1（追亡夺气“移除 2-4 个增益”一直按 1 个移除）；以及主库
草船借箭 `first_aid` 条目上的死键 `rate_scaling` / `rate_cap`（幅度键是
`heal_coefficient`，这两个键从未生效）已删除。

### 6.3 `actions`：属性、偷取、分组、条件和额外普攻

复杂战法用 `actions`：

```jsonc
"actions": [
  {
    "type": "attribute",
    "target": "SINGLE_HIGHEST_INTELLIGENCE_ENEMY",
    "attribute": "intelligence",
    "mode": "percent",
    "amount": -0.2,
    "duration": 2
  },
  {
    "type": "steal",
    "target": "SINGLE_RANDOM_ENEMY",
    "attributes": ["attack", "defense", "intelligence", "speed"],
    "amount": 38,
    "scaling": { "attribute": "INTELLIGENCE", "a": 250, "b": 350, "c": 1 },
    "duration": 2,
    "max_stacks": 2
  }
]
```

支持的动作：

#### `attribute` / `steal` 的多属性写法：数组与 `combat` / `all` 保留字

多个属性的变化幅度、持续时间等参数完全相同时（战法描述说“降低四维”
“提升全属性”），不必按属性重复写多个动作：

```jsonc
{ "type": "attribute", "attribute": "combat", "mode": "percent",
  "amount": -0.03, "duration": 99, "max_stacks": 5, "stack_group": "ao_ni" }
```

- `attribute` 可以是单个属性名、属性名数组（如
  `["attack", "intelligence", "defense", "charisma"]`）或保留字；
- 保留字 `combat` = 四战斗属性（武力/统率/智力/速度），战法描述说
  “全属性/四维”时用它；保留字 `all` = 全部六属性（含魅力/政治），
  仅描述明说“全属性（包含魅力、政治）”时使用；
  大小写不敏感；保留字也可以写在数组中间（如 `["combat", "charisma"]`）；
- 解析期展开为逐属性独立实例，运行时行为与分开写完全一致；
  **叠层上限按施加批次计**（2026-11-26 用户口径）：一次声明展开出的多个
  属性算 1 层——`max_stacks: 15` 即 15 批（每批含四维）；多属性声明在
  刚毅 / 洞察拦截、净化、转移时也作为一个状态整体处理（见 5.2.2 施加组）；
- `amount_bonus`（属性量来源加成数组）：口径与 `rate_bonus` 一致——
  最终 `amount = sign(amount) × (|amount| × scaling + Σ 贡献)`，bonus
  贡献**跟随 amount 符号按幅度叠加**：`-3%` 减益写正数 bonus 会削得
  更深（如 `{"source": "ADVANCEMENT", "amount": 0.005}` 每进阶再降
  0.5%），正向增益同理加强；`cap` 在 bonus 之后统一钳制；
  只允许 `ADVANCEMENT`（×进阶数）/ `COLLECTION` / `DYNAMIC`
  （一次性）来源，写法同触发器 `trigger_chance_bonus`（对象数组，
  不支持数值简写）；施加时冻结；
- `floor`（下限，2026-11-21）：`cap` 是上限（`min`），对负数 amount
  不起作用；`floor` 补下限（`max`），减益写负数（如 `floor: -0.15`
  = 降低最多 15%）、超过下限的削减被钳回；正向增益不受负数 floor
  影响。钳制顺序：scaling → amount_bonus → cap → floor（均按每次
  施加的实例计算，叠层总量仍由 `max_stacks` 控制）；
- `mode: "percent"` 施加时刻实时换算（v4.87，2026-12-06 用户口径）：
  百分比状态在**施加时**按目标**当时的实时属性**换算成固定变化量落地
  （战前阶段实时值 = 含适性与此前战前修改），落地后数值**永不再变**；
  同属性第二段的换算基数**含第一段**（滚雪球）。每个实例的贡献 =
  换算好的固定值，多实例线性相加；`flat` 模式不受影响。战报按
  "提高/降低当前值（xxx）的yyy%"展示（xxx = 施加时刻实时快照）。
  （2026-11-21 的"战前冻结面板白值 / 开战冻结战斗基础值快照"口径已退役。）
- `steal` 的 `attributes` 同样支持数组与 `combat` / `all` 保留字；
- **`highest` 保留字**（v4.70，“提高目标的最高属性”）：`attribute` 动作整值写
  `"attribute": "highest"`，施加时逐目标取其四维（武力 / 统率 / 速度 / 智力）当前
  实时值最高的一项再加成（并列取本顺序第一项）；只能整值使用（不能放进数组、
  `steal` 不支持）。例：文昭济民“友军最高属性提升”；
- **`steal` 随机抽取属性**（2026-11-24，至柔动刚口径）：`apply_type: "random"` +
  `apply_amounts: N`，每次执行从 `attributes` 里随机抽取 N 种（整次动作抽一次，各目标
  被偷同一种属性）；不写 = 偷取列表全部属性（原有行为）。`scaling` / `duration` /
  `max_stacks` / `stack_group` 照常生效，每次偷取是独立实例、各自计时，所以
  “可叠加”天然成立。键名与 `state` 动作的多候选选取一致；`attribute` 动作的 `mode`
  已表示 `flat` / `percent`，所以不用 `mode`。`apply_amounts` 超过属性数量、
  `apply_amounts` 未搭配 `apply_type: "random"` 均为解析错误：

```jsonc
{ "type": "steal", "target": "TRIGGER_COUNTERPART",   // 伤害来源（受击触发里的事件对方）
  "attributes": ["intelligence", "defense", "speed"],
  "apply_type": "random", "apply_amounts": 1,        // 随机偷 1 种
  "amount": 10,                                      // 每种偷 10 点
  "scaling": { "attribute": "INTELLIGENCE", "a": 280, "b": 380, "c": 1 },  // 按施法者智力缩放
  "duration": 5, "max_stacks": 99, "stack_group": "rou_gang" }
```
- 展开顺序决定施加顺序（combat = 武力→统率→智力→速度）；
  `conditional` 分支 `overrides` 的动作序号按展开前的书写位置解释。

| type | 用途 |
|---|---|
| `damage` | 单段伤害，`damage_type` 指定兵刃/谋略 |
| `state` | 施加状态；支持 `uses` / `rate` / `target_count`（整数或 `[min, max]` 区间随机取数，v4.97）/ `duration` / `max_stacks` / `stack_mode` / `chance`（及其 `_scaling` / `_cap` / `_floor`）/ `bonus`；`rate_per_stack: {state_id, per_stack}`（v4.83）幅度按**自己身上**该状态层数加成（加法：rate + per_stack × 层数，施加时冻结——操权御衡"受偷取属性层数影响"口径）；多候选随机选取（见下方"多候选状态选择"，此时动作级 `chance` 是整体判定）；`same_faction_as_owner: true`（v5.34，天命口径）只对**与施加者阵营相同**的单位生效（含自己；阵营取武将 `faction`，未标注阵营的单位不匹配） |
| `recovery` | 固定治疗或 `heal_coefficient` + `attribute` 按治疗率（2026-11-23 由 `rate` 改名）；可选 `target` / `target_count`（整数或区间，v4.97）；可用 `coefficient_bonus` 按累计量 / 已损失兵力加成治疗率（v4.70，见 5.5） |
| `attribute` | 固定值/百分比属性修改；`mode` 可取 `flat` / `percent`；`amount_bonus` 支持进阶/典藏/动态来源加成、`floor` 限制减益最深幅度（见下方说明） |
| `steal` | 从目标偷取属性并加给施法者；`attributes` 可多选；`target` 可写**数组目标**（v4.84，与 group 同原语：条目 `{"target": 模式, "count": n, "priority_names": [...]}` 各自选人后按声明顺序拼接，操权御衡"偷取友军全体和敌军全体"口径）；可写 `recipient` 指定收益目标（如 `SINGLE_LOWEST_DEFENSE_TEAM`），此时按总量单实例结算；`recipient: "TRIGGER_COUNTERPART"` + `target: "TRIGGER_COUNTERPART"` 可在受击触发里「偷攻击者的属性加给受击者」（先登死士口径）；`apply_type: "random"` + `apply_amounts: N` 每次执行随机抽取 N 种属性（至柔动刚口径，见上方“多属性写法”）；`mode: percent`（v4.83）按目标原始值比例偷取（"偷取3%全属性"口径）；`on_target_success_actions` / `on_target_fail_actions`（v4.83）逐目标接续动作——以 `trigger_target`=该目标执行（嵌套 `recovery` 写 `target: TRIGGER_TARGET` 治疗被偷目标；嵌套 `group` + `target_as_actor` 换执行者惩罚失败目标）；`fail_chance`（缺省 1.0）每个失败目标执行 fail 分支前再掷；
  `verb`（v4.87，可选字符串）获得侧战报的动词——缺省"偷取"，操权御衡
  写 `"verb": "夺取"`（战法描述与战报同步改"夺取"，其余偷取战法不变）；
  **守恒口径（v4.87 方案甲 + 用户修正）**：被偷方降低量 D 按其施加时刻
  实时 × 百分比换算落地，偷取方/接收者获得 **+D 固定值**——双方数值
  恒等；**获得侧叠加语义与被偷方侧对称**：默认（动作未声明 `max_stacks`）
  同来源**覆盖刷新**（"后偷覆盖先偷"，夺魂挟魄类语义），只有描述写明
  "可叠加"并在动作上声明 `max_stacks`（如操权御衡 99、夺魂挟魄"可叠2层"
  写 2）时获得侧才逐次独立叠加（同值上限）；两侧叠加模式一致才守恒
  （刷新模式每笔以最新量计、叠加模式逐笔累计）。战报获得侧行按点数
  展示：`{获得方} 获得状态【属性修饰】：武力 +D（来源：{动词} {被偷方}）`
  （刷新笔照"属性状态刷新只发首次 STATE_APPLIED"口径不重复出获得行） |
| `transfer` | 把状态从来源单位转移到接收单位（**只负责转出**，v4.60：来源一律先失去状态，接收方被刚毅 / 洞察等拦截时来源也不保留）：`source` 指定被转移方、`target` 指定接收方；`state_ids` 按状态 ID 精确筛选或 `side: "buff"/"debuff"` 按正负分类筛选（二选一）；`kinds: [1,2]` 从命中种类中随机抽取（按状态排序顺序展开）；`duration` 为转移后持续回合（默认 1）；可选 `chance`（转移动作自身的判定，支持 `_scaling` / `_cap` / `_floor`）；可选 `priority` 优先状态判定链（见 6.3.3） |
| `group` | 先选目标，再对每个目标执行内部 `actions`；`chance_all` + `chance_scaling` / `chance_cap` / `chance_floor` 可做“N% 概率（受属性影响）**整组只掷一次**”判定（2026-11-23 由 `chance` 改名，粒度显式化）；嵌套在 group 内时可写 `inherit_target: true` 省略 `target`，直接沿用外层目标（用于同一目标的整组概率判定） |
| `target_as_actor` | 仅 group 动作支持（v4.56）；设为 true 时组目标作为**执行者**执行组内动作——组内动作按各自写的目标重新选人，属性取执行者；触发概率仍按原施法者判定。战报（v4.85 用户口径）：执行者 ≠ 战法携带者时，伤害/被抵御/治疗行改为「因为{携带者}的【{战法}】的作用，{执行者}对 {目标} 造成 {n} 点兵力伤害（剩余 {r}）」/「……的伤害被抵御（伤害降为 0，剩余 {r}）」/「……使 {目标} 恢复 {n} 兵力」；执行者=携带者保持原句式「{执行者} 的【{战法}】对 …」；两队各带同一战法时归属与执行者同队的携带者 |
| `repeat` | 随机执行 `min`–`max` 次内部动作；`chance_all`（2026-11-23 由 `chance` 改名）为**整段只掷一次**的总体判定，`iteration_chance` 为每轮独立判定；两者都支持缩放与上下限（`chance_all` 沿用 `chance_scaling` / `chance_cap` / `chance_floor`，`iteration_chance` 用自身的 `_scaling` / `_cap` / `_floor`）。可选 `iteration_chance_decay`（v4.63，穷追猛打口径，必须与 `iteration_chance` 搭配）：每**成功**执行一轮后判定概率减去该值（减法），且概率在循环开始求值**一次**（含缩放），后续不再重算属性倍率——例：「80% 概率（受速度影响）额外发动一次，每额外发动一次后概率降低 25%」写 `"min": 4, "max": 4, "iteration_chance": 0.8, "iteration_chance_scaling": {...}, "iteration_chance_decay": 0.25`（次数上限 = 衰减自然归零；`min=max` 写死避免随机次数截断连锁）。可选 `iteration_rate_growth`（v4.96，疾风骤雨口径）：每轮执行的**直接子 damage 与 group 内一层 damage** 的伤害率加该值（加法，第 i 击 = 声明值 + growth×(i−1)）；「伤害率78%，每次提升6%」写 `"min": 3, "max": 4, "iteration_rate_growth": 0.06`。子 state 动作还可用 `iteration_index_min`（v4.96）：当前轮序（1 起）达到该下限才执行——「第3次和第4次攻击额外附带1回合禁疗」把 `healing_ban` 动作写 `"iteration_index_min": 3` 即可。**整组一次 ≠ 逐目标**：「X% 概率对敌军全体施加状态」要每名敌军各自判定时，不要用 `repeat` 壳包 `chance_all`（那是整队只掷一次、中了全体都中）——直接在 `state` 上写 `chance`（逐目标各掷一次，见 3.2 目标模式注）；威震华夏的缴械 / 计穷 v5.15 起即此写法 |
| `repeat_per_dot_type` | 按 `side`（`ENEMY` / `TEAM`）方全体存活单位持有的持续伤害状态**类别数**重复执行内部动作（灼烧/水攻/中毒/溃逃/沙暴/叛逃六类去重计数，为 0 不执行）。示例「兴云布雨」：敌军每有一类持续伤害，治疗我军单体并独立判定 10% 规避 / 10% 战斗属性 / 1 次抵御；`chance_all`（整段只掷一次）同样支持 `chance_scaling` / `chance_cap` / `chance_floor` |
| `conditional` | 遍历 `iterate`，按 `branches` 顺序命中第一个分支；可写 `target_count`（整数或 `[min, max]` 区间，v5.41）限定本次遍历的目标数（**不写时为 1**；只对 `CHOOSE_N_*` 生效，写在 `SELF` / `FIXED_ALL_*` 上执行期忽略）；`iterate` 可写 `"SKILL_TARGETS"`（v5.41）= 沿用本次战法（载体）选中的目标组遍历，不再随机选人——「战法目标发布」即实际施加目标（顶层已选目标时，动作内不要再对同一批人重复随机）；只对主动 / 突击战法的用户 actions 有意义，触发器等无载体路径遍历空集不执行；已阵亡目标跳过；不能与 `target_count` 同写（解析报错）；分支可写 `chance` 及其 `_scaling` / `_cap` / `_floor`（判定失败则该目标不再匹配后续分支） |
| `advantage_state` | 按行动者属性高于多少名敌军叠层；支持互斥分支、独立分支与无层数兜底 |
| `dispel` | **驱散增益**：只移除 buff（受 `removable` 与来源等级限制）；支持 `target`（v4.80，缺省 `SELF`，包在 group 里时由组目标接管）、`max` 限每个目标的移除数量，`max` 也可写 `[min, max]` 区间随机 |
| `cleanse` | **净化减益**：只移除 debuff（受 `removable` 与来源等级限制）；`target` 同 dispel（v4.80） |
| `copy_state` | 复制触发器来源的状态到新目标 |
| `normal_attack` | 额外普通攻击；可指定 `TRIGGER_TARGET` / 速度条件目标 |
| `cancel_active_skill` | 取消当前正在发动的主动 / 突击战法；仅在 `ACTIVE_SKILL_BEFORE` / `ASSAULT_SKILL_BEFORE` 触发器动作中有效 |
| `duel` | 决斗（v4.96，天下无双）：与单体目标轮流向对方普通攻击 `exchanges` 次（缺省 3，发起方先手）。每次交锋 = **强制互指的单发普攻**（绕过震慑/缴械、不编排连击；规避/抵御/伤害管线/NORMAL_ATTACK 事件保留——群攻与突击战法照常触发）；任一方阵亡立即终止。主将分支减伤等前置效果用 `conditional` + `owner_position: COMMANDER` 包住 duel 声明即可 |
| `force_cast` | **立刻发动一个主动 / 突击战法**（v4.73，胜勇逐寇口径）：在 `target` 选出单位所在的**队伍全体存活单位**的可用战法里均匀随机抽一个，立即完整结算——跳过发动率、不进准备 / 冷却、不派发 BEFORE（强制发动没有取消窗口）与准备开始；v5.14 起「战法目标发布」（CAST）照常（有目标发布才有「发动后」），结束后派发 AFTER（其伤害与"发动后"事件照常派发）。`skill_types` 限定候选类型（`ACTIVE` / `ASSAULT`，缺省两者）；`target` 只用来定"哪支队伍"（缺省 `CHOOSE_N_RANDOM_TEAM` + `target_count: 1`）。可用 = 准入通过 + 冷却就绪（准备中的仍可被发动，与明策一致）；没有可用战法则静默跳过。突击被强制发动时不绑定普攻目标：缺省目标的突击打**随机敌军**，显式随机 / 指定 / 全体按各自声明选目标。明策的"立即发动"与此共用同一入口 |
| `remove_state` | 移除目标身上指定状态的实例：`state_id` + `target`（默认 `TRIGGER_TARGET`）；`count` 缺省移除全部实例、写 N 则按施加顺序移除 N 个实例（逐层消耗式写法，见 6.3.4）；`stack_group` 可选过滤 |
| `distribute_state` | 把 `total` 个状态实例按约束一次性随机分布给目标队伍（傲睨王侯“散布 15 个破绽”口径，见 6.3.4）；`gap` 约束非最大值目标两两差；`removable` 控制分布出的状态可否驱散/净化（默认 false） |
| `stack_layer_damage` | 按目标持有指定状态的**层数**结算伤害：目标当前 `state_id` 实例数 ≥ `layers_min` 才结算，`damage.type` / `damage.coefficient` 指定伤害，`chance` / `chance_scaling` / `chance_cap` / `chance_floor` 可做概率判定（默认目标 `FIXED_ALL_ENEMIES`） |
| `redirect_skill_targets` | **战法目标锁定**（v5.08，天下无双）：仅 `target: ENEMY_COMMANDER`、仅 `ACTIVE_SKILL_BEFORE` 触发器动作中有效；锁定在本次发动的目标选择时生效，准备战法的锁保留到第二段结算。v5.14 起只对**随机敌军单体 / 群体**生效（`SINGLE_RANDOM_ENEMY` / `CHOOSE_N_RANDOM_ENEMY(IES)` / 带过滤的随机单体如 `SINGLE_ENEMY_SPEED_BELOW_SELF`——主将须在候选池内，不在则不生效）：单体改打敌方主将、群体必含主将；敌军全体、明确指向的目标（敌军主将、属性最高 / 最低等）与友方 / 自身位点不受影响。优先级 **混乱 > 挑拨 > 锁定**：施放者处于混乱时不生效；与挑拨并存时单体打挑拨来源、群体两者必含 |
| `redirect_normal_attack` | **普攻目标锁定**：把本次普通攻击的目标锁定为敌方主将；仅 `target: ENEMY_COMMANDER`、仅 `NORMAL_ATTACK_START`（发动普攻）触发器动作中有效（v5.14 起；此前挂在 `NORMAL_ATTACK_BEFORE`，现在配置报错并提示）。普攻目标选择 = 锁定 → 嘲讽覆盖锁定 → 援护：攻击者处于混乱或有生效嘲讽时不生效；锁定后的目标再做援护判定。目标固定的普攻（决斗、写了目标的 `normal_attack` 额外普攻）不经过这条链 |
| `heal_by_damage` | 按伤害量比例治疗：`ratio` + `ratio_scaling`；可选 `target` / `target_count`（整数或区间，v4.97）；来源量取最近一次 `damage` 动作的实际伤害（无则回退事件 payload），见 5.2.4 |
| `settle_dot` | 立即结算目标身上指定持续伤害状态的剩余跳数（v5.40：伤害 = 状态冻结数值 × 剩余跳数，持有者最终减伤只算一次、不重掷会心/奇谋；战法伤害身份：倒戈/攻心与正常伤害一致；`end_state` 可选结算后结束状态）；可选 `target` / `target_count`（整数或区间，v4.97），见 4.1.1 |
| `echo_skill_damage` | **引用其它战法的一段伤害再结算一次**（v5.34，天公口径）：`{"type":"echo_skill_damage","skill_id":"wu_lei_hong_ding","damage_index":0,"target":"SINGLE_RANDOM_ENEMY"}`——按 actions 树深度优先顺序引用 `skill_id` 战法的第 `damage_index` 个 damage 段（从 0 起），以它**当时的数值**（damage_type / coefficient / scaling 等）再结算一次；数值在战斗构建时从本场战法库的原定义解析（用户改原战法自动跟随，不要抄一份数值进来）；目标按本动作的 `target` 重新选取；归因按原战法（类型 / 槽位），「主动战法伤害提高」类增减伤同样生效；原战法不在本场战法库（如测试用替身武将）时动作**静默空转**、不报错；`skill_id` 必填，本场战法库里找不到对应 damage 段或下标越界 → 构建期中文报错 |
| `echo_skill_action` | **按路径引用其它战法的一个子动作原样重放**（v5.34，连营口径）：`{"type":"echo_skill_action","skill_id":"huo_shao_lian_ying","path":[0,0],"expect_state_id":"burn"}`——`path` 按 actions 树深度优先下标定位原战法的一个子动作（只能穿过 repeat / group 这类带 actions 的容器），解析期取已解析好的 spec，执行期以**原战法的 id / 槽位**为来源对触发器拥有者重放：目标、分支、overrides 全部按原定义生效（与 `echo_skill_damage` 不同，不再重新选目标）；`expect_state_id` 可选，校验该子树内包含指定状态的动作、对不上报中文错；原战法不在本场战法库 → 静默空转；路径越界 / 容器类型不符 → 构建期中文报错 |

所有带 `chance` 的动作（含上表未展开的 `attribute` / `steal` / `normal_attack` /
`cancel_active_skill` / `heal_by_damage` / `copy_state` / `settle_dot` /
`stack_layer_damage` / `transfer`）与 `conditional` 分支，概率都统一支持
`chance_scaling` / `chance_cap` / `chance_floor`，写法见 5.1.2（v4.61）。

> 别名：`advantage_state` 的旧写法 `attribute_advantage_state`、
> `cancel_active_skill` 的旧写法 `interrupt_active_skill` 均可解析；新配置建议用主名。

动作目标规则：

- `damage` / `state` / `recovery` / `attribute` / `steal` 不写 `target` 默认是 `SELF`；**突击战法（`ASSAULT`）的 `actions` 例外（v4.67）**：`damage` / `state` 不写 `target` = 本次突击目标（缺省即触发突击的普攻目标，已阵亡则跳过、不回落自身），`recovery` / `attribute` 等仍默认 `SELF`；
- `group` 必须写 `target`，内部动作强制使用组目标（`inherit_target: true` 时除外——沿用外层强制目标）；
- `conditional` 必须写 `iterate`，分支内动作使用当前遍历目标；分支可写
  `retarget: true` 让分支动作不受遍历目标限制、各自选目标（例如火烧连营
  在遍历自身的分支里对 `SINGLE_RANDOM_ENEMY` 施加灼烧）。**分支动作
  自选目标（含 `TRIGGER_COUNTERPART` / `FIXED_ALL_TEAM` 等）时必须写
  `retarget: true`**，否则动作目标会被强制为遍历目标（先登死士偷取、
  锦帆军按伤害量治疗均依赖此规则）；
- `repeat` / `repeat_per_dot_type` 自己不带目标，内部动作各自选目标；
- `normal_attack` 不写目标时交给普通攻击系统选目标，可用 `TRIGGER_TARGET` 继承突击目标；
- `TRIGGER_TARGET` 只在有触发器/突击继承目标时有效；`TRIGGER_COUNTERPART`
  只在触发动作执行期有效（受击触发里的攻击者），非触发上下文解析为空。

### 6.3.1 条件额外效果

“若目标处于某状态，额外执行一次伤害/状态”使用 `conditional`。
主动战法要判断**当前技能目标**时，写 `iterate: "TRIGGER_TARGET"`；例如：

```jsonc
[
  {
    "type": "damage",
    "damage_type": "STRATEGY",
    "target": "TRIGGER_TARGET",
    "coefficient": 1.54
  },
  {
    "type": "conditional",
    "iterate": "TRIGGER_TARGET",
    "branches": [
      {
        "conditions": { "has_state": "burn" },
        "actions": [
          {
            "type": "damage",
            "damage_type": "STRATEGY",
            "coefficient": 2.28
          }
        ]
      }
    ]
  }
]
```

“目标处于沙暴或水攻状态时使其震慑 1 回合”可以写两个分支：

```jsonc
{
  "type": "conditional",
  "iterate": "TRIGGER_TARGET",
  "branches": [
    {
      "conditions": { "has_state": "sandstorm" },
      "actions": [
        { "type": "state", "state_id": "stun", "duration": 1 }
      ]
    },
    {
      "conditions": { "has_state": "flood" },
      "actions": [
        { "type": "state", "state_id": "stun", "duration": 1 }
      ]
    }
  ]
}
```

分支条件统一写在每个分支的 **`conditions` 对象**内（扁平键会解析报错）。
可用条件键（完整清单 = `config.py` 的 `_BRANCH_CONDITION_KEYS`，共 25 个）：
`has_state`（遍历目标持有某状态；多个状态是"或"关系写多个分支）/ `not_has_state`（不持有）/ `has_stack_state`（+ `state_layers_min` 实例数下限〔缺省 1〕、可选 `stack_group` 只认同组实例）/ `side`（遍历目标相对**携带者**的关系，取值只有 `ALLY` 同队 / `ENEMY` 异队 / `SELF` 就是携带者本人——没有 TEAM、ANY）/ `owner_position`（行动者位置：`COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`，带潜龙阵时按有效位置判定）/ `owner_names`（行动者名字名单，命中任一）/ `owner_gender`（行动者性别 `FEMALE` / `MALE`，v4.96 魅惑）/ `owner_weapon_kind`（行动者携带武器的种类，v5.39，见 6.3.1 末「按武器种类分支」）/ `target_position`（**遍历目标**的位置 `COMMANDER` / `NOT_COMMANDER`，v4.96 肉身铁壁）/ `target_attribute_below_actor`（遍历目标指定属性〔实时〕低于行动者同名属性）/ `target_is_highest_attribute`（遍历目标是敌军中该属性最高的存活单位，并列也算，v5.35 闭月）/ `actor_troops_ratio_below`（行动者当前兵力 / 最大兵力严格低于阈值 0–1）/ `subject_troops_ratio_below_actor`（受击者**受击前**兵力比例严格低于攻击者当前比例，先登死士）/ `target_troops_ratio_above`（遍历目标当前兵力 / 最大兵力严格高于阈值 0–1，v4.96）/ `team_commander_names`（我军主将名字在名单内）/ `enemy_state_holders_min`（`{"states": [...], "count": N}`：敌方持有任一列出状态的不同单位数 ≥ N，v4.96 围师必阙）/ `team_factions_all_distinct`（布尔：我军全员阵营互异，v4.96 潜龙阵）/ `owner_skills_have_commander_effect`（布尔：行动者任意战法声明含主将效果分支，v4.96 潜龙阵）/ `has_debuff`（布尔：遍历目标持有**任意减益**状态，2026-11-22 十面埋伏"对有负面状态的敌军"口径；分类与净化一致）/ `min_round` / `max_round`（v4.84：回合范围，与触发器级同口径——min 含下界、max 含上界；操权御衡"第四回合起概率大幅下降"用分支双条件的口径）/ `cast_count_min` / `cast_count_max`（v4.92：本战法施放次数范围，读 `arena_cast_counts`，分支判定时含本次施放）。`side` / `owner_position` 写了非法取值不再静默恒真——v5.39 起解析期中文报错并列出合法取值（库内既有取值全合法，行为不变）。
注意：`has_state` 等状态类条件判断**遍历目标**，
`owner_position` / `owner_names` 判断**行动者（施法者）**。
分支的 `chance` 在条件命中后掷骰（每个遍历目标各一次，失败即跳过该
目标、不再尝试后续分支）。

- `has_state` 每个分支只判断一个状态；多个状态是"或"关系时写多个分支；
- 分支按声明顺序匹配，命中第一个分支后停止；
- `conditional` 内部动作默认作用于当前遍历目标；
- 需要遍历敌军全体时，把 `iterate` 改成 `ALL_ENEMIES`；
- 这类额外效果可以继续使用 `damage` / `state` / `recovery` / `group` 等动作；
- 如果只是“目标有某状态时提高施加概率”，不要拆成多个 `conditional` 分支，
  应在 `actions.state.bonus` 中使用 `source: "TARGET_STATE"`（见 5.1.1），
  这样水攻/沙暴可以相加，而且每个目标独立计算。

#### 条件组：`all` / `any` 与 `conditions` 简单形式（2026-11-22）

与触发器条件相同，**分支条件**也支持 `all` / `any` 条件组（组内为扁平
条件字典，不支持嵌套；扁平键 AND、`all` 组内 AND、`any` 组内 OR）：

```jsonc
{
  "type": "conditional",
  "iterate": "TRIGGER_TARGET",
  "branches": [
    {
      "conditions": {
        "any": [{ "has_state": "disarm" }, { "has_state": "silence" }]
      },
      "actions": [ "...": "..." ]
    }
  ]
}
```

整个 `conditional` 只有一组条件、没有多分支时，可用**简单形式**：
省去 `branches`，把条件写在顶层 `conditions`（可用 `all` / `any` 与
`iterate`），动作直接写在顶层 `actions`——遍历目标逐个判定，匹配即执行：

```jsonc
{
  "type": "conditional",
  "conditions": {
    "iterate": "FIXED_ALL_ENEMIES",
    "any": [{ "has_state": "disarm" }, { "has_state": "silence" }]
  },
  "actions": [
    { "type": "attribute", "attribute": "defense", "mode": "flat",
      "amount": -50, "duration": 2, "removable": false }
  ]
}
```

典型用法：燕人咆哮"目标处于缴械**或**计穷则统率降低 50"（同时持有两种
状态也只降 50 一次）；十面埋伏"对有负面状态的敌军造成谋略伤害"
（`conditions: {"iterate": "FIXED_ALL_ENEMIES", "has_debuff": true}`）。
`branches` 与顶层 `conditions` 互斥；简单形式必须有顶层 `actions`。

#### 分支参数覆盖：`overrides`（分支只差参数时——一律用这种写法）

**规则（2026-12-19 用户规定）**：多个分支只是触发条件和部分参数不同，**一律**
写成「`conditional` 顶层 `actions` 模板 + `branches` + `overrides`」，不要每个
分支各带一份完整 `actions`；只有 100% 确认 `overrides` 满足不了（动作整体不同，
例如动作类型不同）才拆开各写 `actions`。同一战法多条触发器只是按回合复制粘贴
的，同样要合并（`round_step` + 条件分支，见 6.4）。`validate_skills.py` 会把
「两个分支各带 `actions` 且动作类型序列相同 / 只差末尾动作」报成问题。

把公共动作写在 `conditional` 顶层的 `actions`（作为模板），分支里用
`overrides` 按动作序号（1 起）覆盖参数。

```jsonc
{
  "type": "conditional",
  "iterate": "SELF",
  "actions": [                              // 模板动作（默认分支）
    {
      "type": "state",
      "state_id": "teng_jia",
      "target": "FIXED_ALL_TEAM",
      "duration": 99,
      "removable": false
    }
  ],
  "branches": [
    {
      "conditions": { "owner_names": ["兀突骨"] },
      "retarget": true,
      "overrides": { "1": { "state_id": "teng_jia_wutu" } }
    },
    { "retarget": true }                    // 空分支 = 用模板原样执行
  ]
}
```

规则：

- `overrides` 的键以模板动作的**序号**开头（`"1"` 表示第一个动作），可以带路径
  寻址嵌套对象（v5.16）：`"1.follow_up[1]"` = 动作 1 的 `follow_up` 列表第 1 个
  元素，`"1.rate_scaling"` = 动作 1 的 `rate_scaling` 对象；路径可以多层
  （`"1.actions[2].follow_up[1]"`），序号一律 1 起；
- 值是要覆盖的字段（浅合并进被寻址的对象，没写到的字段原样保留），解析期合并后
  重新走完整校验；同一分支不能同时写 `overrides` 与分支 `actions`；
- 值为 `null` = **删除**被寻址的对象（v5.16），三种粒度：整条动作（`"1": null`）、
  一个键（`"1": {"follow_up": null}`）、列表元素（`"1.actions[3]": null`）。删除
  按原模板位置寻址，多个删除不串位；不能删光全部模板动作；
- 覆盖字段里**不允许改 `type`**（要换动作类型就直接写分支 `actions`）；
- `overrides` **只能改与删、不能追加动作**：键的动作序号不能超过模板长度（模板 2 个动作时写 `"3"` 报「超出 actions 范围」）；要加动作就改顶层模板，或该分支拆开各写 `actions`；
- 模板先深拷贝再合并：一个分支的嵌套补丁不会影响模板和其它分支；
- 命中的分支若无 `actions` 也无 `overrides`，执行模板 `actions`（空分支 `{}` 或
  `{ "retarget": true }` 就是“默认走模板”）；**没有任何分支命中时什么都不执行**
  ——想要“默认走模板”必须写一个空分支兜底（见上例）。

分支多、只差一个嵌套参数的例子——梦·威震华夏（恐惧概率按施放次数 100% / 75% /
50% / 25% 衰减；第 5 次及以后、或施放计数为 0 时只有伤害）：

```jsonc
{
  "type": "conditional",
  "iterate": "SELF",
  "actions": [                                    // 伤害与恐惧只写一遍
    {
      "type": "damage", "damage_type": "WEAPON", "coefficient": 1.8,
      "target": "FIXED_ALL_ENEMIES",
      "follow_up": [
        { "type": "state", "state_id": "fear", "duration": 1, "removable": true,
          "effect_chance": 1.0,
          "target_attributes_sum_below_actor": ["ATTACK", "INTELLIGENCE"] }
      ]
    }
  ],
  "branches": [
    { "conditions": { "cast_count_min": 1, "cast_count_max": 1 }, "retarget": true },
    { "conditions": { "cast_count_min": 2, "cast_count_max": 2 }, "retarget": true,
      "overrides": { "1.follow_up[1]": { "effect_chance": 0.75 } } },
    // …第 3、4 次施放同理（0.5 / 0.25）
    { "retarget": true, "overrides": { "1": { "follow_up": null } } }   // 兜底：只有伤害
  ]
}
```

同一动作只差“有没有某个效果”时，模板写全、不要的分支用 `null` 删：天下无双
（非主将分支 `"1": null` 删掉决斗前的减伤）、神机莫测（副将分支 `"2": null`）、
高橹连营（第 2 回合起 `"1.actions[3]": null` 删掉首回合发射的缴械）。同一个
`state` 动作只差状态时，`overrides` 也可以换 `state_id`（藤甲兵、奇兵间道）。
库内范例：飞熊军（`rate` 0.2/0.16）、先登死士（偷取上限 5/4 层）、一骑当千
（主将伤害率 `coefficient` 0.72 → 1.08，见 7.8）、扶危定倾、经天纬地、潜龙阵、
锦帆军、威震华夏、梦·燕人咆哮。

**触发器合并的三个坑**（v5.16 逐种子对照发现）：

- 触发器顶层的动作挪进条件分支后，分支必须带 `retarget: true`——否则动作被强制
  指向遍历目标（自己），`damage` 写了 `target` 也无效（燕人咆哮的全体伤害曾因此
  打到自己身上）；
- “某条件下才发动”的要求要留在**触发器条件**里，不要下放成分支条件：触发器条件
  命中就会记一条「发动了【战法】」，分支全不命中时是一条没有效果的空发动战报
  （燕人咆哮第 6 回合的副将）。“第 N 回合起才要求主将”用触发器条件的 `any`
  条件组：`{"min_round": 2, "round_step": 2, "max_round": 6, "any": [{"max_round": 4}, {"min_round": 6, "owner_position": "COMMANDER"}]}`；
- 合并触发器 / 改写法必须行为逐字节不变：不要用 `repeat`（`min = max`）去合并
  相同的动作块——`randint` 上下界相等也会消耗一次随机数，同种子战报会平移
  （高橹连营的两个常规发射块因此仍各写一份）。

#### 按回合重复 = 触发条件块 + `c:0`/`c:1` 切换（2026-12-20 用户立规，姜维义胆雄心范式）

同一战法**不同回合 / 时机的重复效果一律用触发条件块合并**（`min_round` /
`max_round` / `round_step` 写 `conditions`），**不写重复条目**；分支只差参数
一律「顶层 `actions` 模板 + `branches` + `overrides`」（上文规则延伸到
「非主将不缩放」）；**非主将不缩放 = 模板 `scaling` 写 `c: 0`、主将分支
override `c: 1`**。库内范例：姜维义胆雄心——奇 / 偶回合两个 `round_step: 2`
触发条件块（`min_round` 1 / 2），每块内「伤害 + 属性降」模板只写一遍，
主将分支覆盖 `scaling` 的 `c`：

```jsonc
{
  "event": "ACTION_START_SKILLS",
  "conditions": { "min_round": 1, "round_step": 2 },   // 奇数回合块（偶数块 min_round: 2）
  "actions": [{
    "type": "conditional",
    "iterate": "SELF",
    "actions": [                                        // 模板：伤害 + 属性降只写一遍
      { "type": "damage", "damage_type": "WEAPON", "coefficient": 1.84 },
      { "type": "attribute", "attribute": "attack", "mode": "flat", "amount": -64,
        "duration": 2, "removable": false,
        "scaling": { "attribute": "ATTACK", "a": 555, "b": 555, "c": 0 } }
    ],
    "branches": [
      { "conditions": { "owner_position": "COMMANDER" },  // 主将：缩放生效
        "overrides": { "2": { "scaling": { "attribute": "ATTACK", "a": 555, "b": 555, "c": 1 } } } },
      { "retarget": true }                                // 兜底：非主将走模板（c:0 不缩放）
    ]
  }]
}
```

#### 按武器种类分支与概率兜底（`owner_weapon_kind` / `continue_after_chance_fail`，v5.39）

装备条目（`equipment_loadout`）的**武器**条目可选 `weapon_kind` 键：取值五类 id 之一（`sword` 剑 / `blade` 刀 / `pole` 长兵 / `bow` 弓 / `other` 其余），大小写不敏感、非法值中文报错；每名武将最多一条装备带它（一人只有一把武器，多了报错）。网页端对战按当前数据目录的装备目录（`equipment_catalog.json` 顶层 `weapon_kinds` 归类表——40 个武器名与 `names.weapon` 四档不重不漏）**自动带**：目录缺失 / 损坏降级为不带键（按未装备处理）；手写配置直接填。构建期登记进 `context.metadata["arena_general_weapon_kinds"]`，`unit_labels.unit_weapon_kind(context, unit_id)` 查询，未装备返回 `"none"`。

分支条件 `owner_weapon_kind`（**主体 = 携带者本人**，与 `owner_gender` 同主体；只有分支条件、没有触发器条件）：字符串或非空字符串数组，实际种类命中任一即真；`"none"` 匹配未装备（含归类表外的武器名）。ST曹彰【五兵之烈】即按它分六路：剑先驱散有益效果、刀叠自身增伤、长兵上虚弱、弓升目标数、其余武器降防御 + 未装备兜底。

配套分支键 `continue_after_chance_fail`（布尔，缺省 `false`）：条件已匹配但分支 `chance` 判定失败时，缺省行为是**结束本目标的分支尝试**（不会落入后面的兜底分支）；写 `true` 才继续尝试后面的分支——「X% 概率升级、不中走兜底」必须用它，且必须与 `chance` 同写（只写 `continue_after_chance_fail` 不写 `chance` 解析报错）。

完整示例（被动战法，第 1 回合携带者行动开始触发一次；已实跑验证行为——`tests/test_doc_examples.py` 固化了断言。**模板用一个 `group` 包住、由组选目标**：`conditional` 的 `iterate` 写 `SELF`，分支不需要 `retarget`；若模板动作不包 `group` 而分支又写 `retarget: true`，动作必须自己带 `target`，否则空转甚至打到携带者自己，见 9.4 表末行）：

```jsonc
{
  "id": "weapon_branch_demo",
  "name": "武器分支示例",
  "type": "PASSIVE",
  "triggers": [
    {
      "event": "ACTION_START_SKILLS",
      "conditions": { "min_round": 1, "max_round": 1 },   // 第 1 回合触发一次（计数干净）
      "actions": [
        {
          "type": "conditional",
          "iterate": "SELF",
          "actions": [                                // 模板：group 选随机 2 名敌军，组内两步
            { "type": "group", "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": 2,
              "actions": [
                { "type": "damage", "damage_type": "WEAPON", "coefficient": 3.0 },
                { "type": "state", "state_id": "weakness", "duration": 2,
                  "block_probability": 0.3 }
              ] }
          ],
          "branches": [
            { "conditions": { "owner_weapon_kind": "pole" } },   // 长兵：模板原样（含虚弱）
            { "conditions": { "owner_weapon_kind": "bow" },
              "chance": 0.6,
              "continue_after_chance_fail": true,   // 弓：60% 目标数 +1，未中走下一分支
              "overrides": { "1": { "target_count": 3 } } },
            { "conditions": { "owner_weapon_kind": "bow" } },   // 弓兜底：模板原样
            { "conditions": { "owner_weapon_kind": ["sword", "blade", "other", "none"] },
              "overrides": { "1.actions[2]": null } }   // 其余武器或未装备：删掉虚弱步骤
          ]
        }
      ]
    }
  ]
}
```

实测行为（敌方 3 人、携带者各分支分别跑种子）：长兵 → 每个种子都是 2 人受伤害、2 人获得虚弱；弓 → 200 个种子里 3 人 134 次、2 人 66 次（60% 升级分支 + 兜底）；其余武器与未装备 → 2 人受伤害、无人获得虚弱。`overrides` 的键按模板位置寻址：`"1"` 指向 group（改它的 `target_count`），`"1.actions[2]"` 指向 group 内第 2 个动作（置 `null` 删除）。

武器一侧的写法（武将 `equipment_loadout`；网页端自动带，手写直填）：

```jsonc
"equipment_loadout": [
  { "item_id": "w1", "item_name": "铁枪",
    "attributes": { "attack": 10 }, "skills": [],
    "weapon_kind": "pole" }
]
```

同批相关键：虚弱（`weakness`）状态动作的 `block_probability`（0–1，缺省 1.0 = 恒归零 = 旧行为）——持有者**每次造成伤害时**逐次掷骰按概率归零（不是施加时一次定；0 / 1 边界零随机消耗），v5.40 起判定时机 = **规避之后、抵御之前**（归零不消耗抵御层、不掷随机浮动），归零范围与旧版一致（普攻 / 战法伤害 / 持续伤害跳伤 / 立即结算；无来源伤害不经过），多个虚弱实例取第一个有效实例的概率，归零沿用现有战报文案、未命中不加提示行，重施 / 净化规则不变（此前只有缴械 `disarm` 支持该键）；`settle_dot` 的 `cap_to_battle_end` 见 4.1.1。

### 6.3.2 属性优势叠层

`advantage_state` 用于“自身某属性高于多少名敌军，就给目标叠多少层状态”。它读取
`AttributeSystem` 的当前有效属性（包含属性状态与装备修正）。

```jsonc
{
  "type": "advantage_state",
  "branches": [
    {
      "compare_attribute": "ATTACK",
      "condition_attribute": "INTELLIGENCE",
      "state_id": "weapon_lifesteal",
      "target": "SELF"
    },
    {
      "compare_attribute": "INTELLIGENCE",
      "condition_attribute": "ATTACK",
      "condition_inclusive": true,
      "state_id": "strategy_lifesteal",
      "target": "SELF"
    },
    {
      "compare_attribute": "SPEED",
      "state_id": "defense_pierce_rate",
      "target": "SELF",
      "independent": true
    }
  ],
  "fallback": {
    "state_id": "evasion",
    "target": "SINGLE_LOWEST_TROOPS_TEAM"
  },
  "layer_value": 0.05,
  "rate_scaling": { "attribute": "HIGHEST_ATTRIBUTE", "a": 300, "b": 450 },
  "layer_cap": 0.075,
  "max_stacks": 7,
  "duration": 99
}
```

- 非 `independent` 分支按声明顺序做互斥选择；`condition_attribute` 用于要求
  `compare_attribute` 严格高于（或 `condition_inclusive: true` 时不低于）自身另一属性；
- `independent: true` 的分支始终参与判定；
- 每个分支统计存活敌军中对应属性严格低于行动者的数量，每名敌人叠 1 层；
- 每层数值 = `layer_value × rate_scaling`，再以 `layer_cap` 封顶；
- 每个分支最多 `max_stacks` 层；
- 所有分支实际层数为 0 时执行 `fallback`；
- `evasion` 使用 `effect_chance`，其它状态使用 `rate`；
- 状态目标可以是 `SELF`、`SINGLE_LOWEST_TROOPS_TEAM` 等已有目标模式。

`actions` 的执行范围：

- `ACTIVE` / `ASSAULT` 的顶层 `actions` 会执行；
- `TROOP` / `FORMATION` 的顶层 `actions` 在战前执行；
- `PASSIVE` / `COMMAND` 顶层 `actions` 当前不执行（请改用 `triggers[].actions`）；
- `prepare_effects` 当前不解析 `actions`。

### 6.3.3 状态转移与偷取收件人

`transfer` 把状态从来源单位搬到接收单位（移除原实例，接收方重建一个
`duration` 回合的新实例）；`steal.recipient` 让偷取收益改给指定友军。
三战阵法【雁行阵】是组合示例：

```jsonc
{
  "id": "yan_xing_zhen",
  "name": "雁行阵",
  "type": "FORMATION",
  "applicable_troop_types": ["BOW"],
  "target": "SELF",
  "triggers": [
    {
      "event": "ROUND_START",
      "chance": 0.35,
      "chance_scaling": { "attribute": "DEFENSE", "a": 570, "b": 570, "c": 1 },
      "actions": [
        {
          "type": "transfer",
          "source": "SINGLE_RANDOM_ENEMY",
          "target": "SINGLE_RANDOM_ALLY",
          "state_ids": ["arena_incoming_down", "arena_final_incoming_down"],
          "duration": 1
        }
      ]
    },
    {
      "event": "ROUND_START",
      "chance": 0.35,
      "actions": [
        {
          "type": "transfer",
          "source": "FIXED_ALL_TEAM",
          "target": "SINGLE_RANDOM_ENEMY",
          "side": "debuff",
          "kinds": [1, 2],
          "duration": 1,
          "priority": {                      // 可选：优先状态判定链（v4.60）
            "state_ids": ["false_report"],
            "steps": [
              { "source": "TEAM_COMMANDER", "chance": 0.35,
                "chance_scaling": { "attribute": "DEFENSE", "a": 570, "b": 570, "c": 1 },
                "chance_cap": 0.8 },          // 上下限可选（v4.61）
              { "source": "FIXED_ALL_TEAM", "chance": 0.35,
                "chance_scaling": { "attribute": "DEFENSE", "a": 570, "b": 570, "c": 1 } }
            ]
          }
        }
      ]
    },
    {
      "event": "ROUND_START",
      "chance": 0.35,
      "actions": [
        {
          "type": "steal",
          "target": "FIXED_ALL_ENEMIES",
          "recipient": "SINGLE_LOWEST_DEFENSE_TEAM",
          "attributes": ["defense"],
          "amount": 10,
          "scaling": { "attribute": "DEFENSE", "a": 233, "b": 233, "c": 1 },
          "duration": 1
        }
      ]
    }
  ]
}
```

规则：

- 每个触发器的 `chance` 独立判定；同一种效果需要“独立概率”时拆成多个触发器；
- `transfer.state_ids` 与 `side` 必须提供一个且只能提供一个；
- **转移只负责转出**（v4.60）：来源一律先失去状态；接收方被刚毅 / 洞察 /
  免疫等拦截时，接收方不获得、来源也不保留（旧口径"先施加后移除、施加
  失败保留来源"已废止）；
- `priority`（v4.60，雁行阵伪报优先口径）：`state_ids` + 按顺序判定的
  `steps`（每步 `source` + `chance` 及其 `_scaling` / `_cap` / `_floor`，
  最多 4 步，必须与 `side` 同用）。执行时逐步判定：某步判定成功且在其
  `source` 范围内找到 `state_ids` 状态 → 优先转移该状态（占 1 种名额，并
  从普通抽取池剔除，剩余种数 = N − 已占；v4.68 修复：此前只扣名额、未从抽取池剔除，优先状态可能被再次抽中而重复转移——同一伪报施加两次，第二份被"已持有"拦截，战报多出一行"已持有【伪报】，施加无效"）；某步成功但没找到 → 才进入
  下一步；任一步判定失败 → 停止，回落普通抽取。`source:
  "TEAM_COMMANDER"` = 我军主将，`"FIXED_ALL_TEAM"` = 我军全体（多人持有
  时随机取一人）；
- `transfer` 自身的 `chance`（默认 1）是转移动作的判定，支持
  `chance_scaling` / `chance_cap` / `chance_floor`；
- `transfer` 只搬移可移除的状态（缘分状态不可转移），失效中的状态不参与；
- `steal` 带 `recipient` 时每个目标仍分别失去 `amount`，接收者一次性获得总量；
  `scaling` 仍按施法者属性计算；
- 不写 `recipient` 时 `steal` 行为不变（收益逐目标加给施法者）。

### 6.3.4 消耗型标记状态：`distribute_state` + `remove_state`（傲睨王侯）

“散布 N 个标记，被普攻命中消耗 1 个，单个目标全部消耗时……”这类
**预分布 + 逐层消耗**效果用两个原语拼装：状态实例本身就携带“该目标还
剩几个破绽”，不需要额外的计数状态。

**分布（一次性）**：`distribute_state` 把 `total` 个实例按约束随机分给
目标队伍：

- `target` 选目标队伍（傲睨王侯用 `FIXED_ALL_ENEMIES`）；
- `gap` 约束“非最大值目标”两两差不超过 gap；最大配额上限由队伍规模
  推导：`cap = min(total, ⌈total / N⌉ + gap)`（N = 存活目标数）；
- 先在 `[⌈total/N⌉, cap]` 均匀随机抽最大配额 M 指派给随机一个目标，
  其余目标在“和为剩余量、两两差 ≤ gap、各自 ≤ M”的可行组合中均匀
  随机。例：N=3、gap=2、total=15 时只会出现 5/5/5、6/5/4、7/4/4、
  7/5/3 形分布；N=1 时全给唯一目标（15/0）；
- `removable` 控制分布出的实例可否被驱散/净化（傲睨王侯的破绽写
  `false`：破绽不可驱散/净化）。

**消耗（每次普攻命中）**：触发器动作先 `remove_state` 移除 1 个实例，
再做本层效果；"单个目标全部触发"的里程碑用 `conditional` +
`not_has_state` 实时判定（移除后身上没有破绽 → 施加虚弱与受伤增加）。

```jsonc
// 傲睨王侯骨架（数值为占位，以游戏内实装为准）
"triggers": [
  { "event": "ROUND_START", "trigger_round": 1,
    "actions": [
      { "type": "distribute_state", "state_id": "po_zhan",
        "target": "FIXED_ALL_ENEMIES", "total": 15, "gap": 2,
        "removable": false }
    ] },
  { "event": "NORMAL_ATTACK_AFTER",
    "conditions": {
      "subject_side": "TEAM", "target_side": "ENEMY",
      "all": [ { "stack_state_id": "po_zhan", "stack_threshold": 1,
                 "stack_holder": "TRIGGER_TARGET" } ] },
    "max_fires": 15,
    "actions": [
      { "type": "remove_state", "state_id": "po_zhan",
        "target": "TRIGGER_TARGET", "count": 1 },
      { "type": "attribute", "target": "TRIGGER_TARGET",
        "attribute": "combat", "mode": "percent", "amount": -0.03,
        "duration": 99, "max_stacks": 15, "stack_group": "ao_ni",
        "removable": true },
      { "type": "conditional", "iterate": "TRIGGER_TARGET",
        "branches": [ { "conditions": { "not_has_state": "po_zhan" },
          "actions": [ { "type": "state", "state_id": "weakness",
                         "duration": 1, "removable": true },
                       { "type": "state", "state_id": "arena_incoming_up",
                         "rate": 0.15, "duration": 2, "removable": true } ] } ] }
    ],
    "on_max_fires_actions": [
      { "type": "group", "target": "CHOOSE_N_RANDOM_ENEMY", "target_count": 2,
        "actions": [ { "type": "attribute", "attribute": "combat",
                       "mode": "percent", "amount": -0.2, "duration": 99,
                       "max_stacks": 1, "stack_group": "ao_ni_all",
                       "removable": true } ] }
    ] }
]
```

要点：

- 条件组内的 stack 条件写 `stack_holder: "TRIGGER_TARGET"`：层数读取
  对象从事件主体换成**触发目标**——“被打的敌军是否仍持有破绽”实时
  门控；没有破绽的目标被普攻不消耗预算（不触发、不扣 `max_fires`）；
- `max_fires: 15` 与"破绽总数恒为 15 且不可驱散”配合：第 15 次消耗
  即"场上所有破绽触发"，`on_max_fires_actions` 执行敌军群体（2 人）
  -20%（不需要队伍级"全部为 0"条件）；
- 破绽是**纯标记状态**（`special_states` 内置 `po_zhan`：无效果、
  side=debuff），本层 -3% 与最终 -20% 都是独立的 `attribute` 状态；
- 边缘情况：敌方带未触发破绽阵亡时，"全部触发"的最终 -20% 不会发生
  （总量达不到 15）——与官方口径一致的理解方式，属已知设计取舍。

### 6.3.5 多候选状态选择与 `requirement` 生效条件

**多候选随机选取**（2026-11-21，坐断东南"随机获得 1 种状态、优先不同
状态"/鹰视狼顾"攻心或奇谋二选一"/溯江摇橹"计穷或震慑随机 1 种"口径）：

```jsonc
{ "type": "state",
  "target": "SELF",
  "apply_type": "random",      // random=随机抽取；缺省 sequential（从前往后选）
  "apply_amounts": 1,          // 选取数量（不放回；缺省 1）
  "select_weights": { "owned": 0, "lacked": 1 },  // 可选，缺省各 1（均匀）
  "state_ids": [               // 候选列表（与 state_id 互斥）
    "combo",
    { "state_id": "strategy_lifesteal", "rate": 0.07,
      "max_stacks": 2, "stack_mode": "accumulate", "removable": false }
  ],
  "duration": 2, "removable": true }
```

- 候选可以是字符串（继承动作的共享参数）或对象（逐状态参数覆盖，
  覆盖动作级同名字段）；`chance` 类字段在候选上强制 1.0——整体判定
  概率只掷一次（动作级 `chance` 及其 `_scaling` / `_cap` / `_floor` /
  `chance_bonus`；v4.61 起生效，候选不继承缩放）；
- `select_weights` 按**目标当前是否已持有该候选状态**加权：坐断东南写
  `{ "owned": 0, "lacked": 1 }` = 只从目标未拥有的候选里随机，全部已
  拥有时回退均匀随机（"优先获得不同状态"）；
- `apply_amounts` 超过候选数、`state_ids` 与 `state_id` 同写、权重为负
  均为解析错误。

**`requirement` 生效条件**（`arena_*` 增减伤状态的可选过滤，按“伤害从哪来”筛选）：

```jsonc
// 功不唐捐口径：只放大持有者自带槽战法造成的伤害
{ "type": "state", "state_id": "arena_outgoing_up", "rate": 0.2,
  "requirement": "inherit_skill", "target": "SELF",
  "duration": 99, "removable": false }

// 至柔动刚口径：只降低普通攻击造成的伤害（敌我全体）
{ "type": "state", "state_id": "arena_outgoing_down", "rate": 0.35,
  "requirement": "normal_attack", "target": "FIXED_ALL_TEAM", "removable": true }
```

- `"inherit_skill"`：只对**持有者自带槽（INHERENT）战法**造成的伤害生效
  （按伤害来源战法运行时判定；普攻、携带战法伤害不匹配）；仅
  `arena_outgoing_up` / `arena_outgoing_down` 支持；
- `"normal_attack"`（2026-11-24）：只对**普通攻击来源**的伤害生效——含连击第二击与
  `normal_attack` 动作的额外普攻；突击战法、反击、持续伤害、战法的兵刃 / 谋略伤害
  都不匹配。全部 `arena_*` 增减伤状态支持，造成侧 / 受到侧均可；
- 与 `damage_type` 过滤叠加（两者同时写则都要满足）；
- 写在其它状态上为解析错误。

### 6.4 `triggers`：在其他单位行动时触发

触发器写在战法顶层，是 `PASSIVE` / `COMMAND` 实现“经天纬地、威武并昭”这类效果的
主要方式。

常用事件：

| `event` | 触发时机 |
|---|---|
| `PRE_BATTLE_SKILL` | **阵法/兵种发动时机**（战前 FORMATION / TROOP 阶段）：早于指挥阶段；阵法、兵种的效果应写在此事件 |
| `BATTLE_START` | 全部战前准备阶段结束后（所有指挥战法之后） |
| `ACTION_START_SKILLS` | **携带者行动开始时**（该单位的状态类效果结算之后、主动战法与普攻之前）；同一携带者多个时按 被动→阵法→兵种→指挥 排序。“每回合/回合开始/第 N 回合”类效果一律用此事件 |
| `ROUND_START` | **大回合开始**（所有单位行动前，每次战斗回合一次）。仅“战斗回合开始”“第 N 个战斗回合”这类带“战斗回合”字样的效果使用 |
| `PREPARE_SKILL_START` | **准备开始**：准备战法发动成功且未被取消后、准备前效果结算前（v5.14 起位于神机妙算取消窗口之后）；**仅拥有者本人开始准备时触发** |
| `PREPARE_EFFECTS_FINISHED` | **准备前效果完成**（v5.14）：准备前效果全部结算完之后、「开始准备」之前；只在写了 `prepare_effects` 时派发；仅拥有者本人 |
| `PREPARE_STARTED` | **开始准备**（v5.14）：准备前效果完成（或没有准备前效果）之后触发——进入准备等待；跳过准备 / 强制发动时紧挨着「准备完成」连发；仅拥有者本人 |
| `PREPARE_FINISHED` | **准备完成**（v5.14）：准备等待结束、正式效果的目标选择之前；仅拥有者本人 |
| `ACTIVE_SKILL_BEFORE` | **发动战法**：发动判定成功（恐惧已判定）、目标选择之前。唯一可取消发动的窗口（`cancel_active_skill`，神机妙算）；`redirect_skill_targets` 的锁定在此置位、目标选择时生效 |
| `ACTIVE_SKILL_CAST` | **战法目标发布**（v5.14 起）：目标选择完成后、效果结算前；payload 带 `target_ids`（本次发布的目标）与段标记 `phase`（准备前效果段为 `"prepare"`）；`TRIGGER_TARGET` 仍是施放者。只观察、不可取消；没有选出目标（无合法目标）则不发布。需准备的战法在准备前效果段与正式段各发布一次 |
| `ACTIVE_SKILL_AFTER` | **战法发动后**：效果全部结算完；**只要发布过目标就派发（无论有没有命中）**；准备战法只在正式效果结算完发一次（v5.14 起不再在准备回合派发）；强制发动（明策 / `force_cast`）同样派发 |
| `ASSAULT_SKILL_BEFORE` / `ASSAULT_SKILL_CAST` / `ASSAULT_SKILL_AFTER` | 突击战法的发动 / 目标发布 / 发动后，含义同主动战法；"后"的 `TRIGGER_TARGET` 是本次突击目标（目标已阵亡则本次没有触发目标） |
| `ALLY_CONTROL_APPLIED` | 友军被施加控制时 |
| `NORMAL_ATTACK_START` | **发动普攻**（v5.14）：普攻许可检查通过后、目标选择之前；此时还没有目标（不支持 `target_side`）。`redirect_normal_attack` 只在本时机生效 |
| `NORMAL_ATTACK_BEFORE` | **普攻目标发布**（v5.14 起）：目标选择完成后（锁定 / 嘲讽 / 援护都已结算）、规避 / 护卫 / 抵御之前；`TRIGGER_TARGET` = 最终普攻目标。只观察、不可改目标（锁定已前移到 `NORMAL_ATTACK_START`） |
| `NORMAL_ATTACK_AFTER` | **普通攻击命中后**：被规避 / 免伤的普攻不算命中，不触发；被护卫转移的普攻不触发（原目标视角） |
| `BEFORE_DAMAGE_DEALT` | **伤害前（目标确定后、防御判定前）**（v5.11 引入、v5.12 前移至此；引擎 `BEFORE_DAMAGE` 拆派）：主体=攻击者，`TRIGGER_TARGET`=攻击者。造成伤害前 ≡ 受到伤害前（同一次派发拆双视角）；**被规避的攻击同样派发**（先有受到伤害前才谈规避）；**护卫转移在它之前**（v5.14：只对护卫来源派发一次，原目标不派发、不掷规避）。此时施加的属性 buff 经 push 重算同步进明文存储，**本次伤害公式即受影响**。**含持续伤害**（dot tick，payload `is_periodic: true`；攻方冻结口径下攻侧 buff 不改当次跳数值、防侧实时生效）。持节镇西「造成兵刃/谋略伤害前」三段 buff 同款 |
| `BEFORE_DAMAGE_RECEIVED` | 同上，主体=受击者，`TRIGGER_TARGET`=受击者。「每次受到伤害前」类效果（含 dot）用它；被规避的攻击也派发（目标视角的「伤害来了」）；被护卫转移的攻击原目标不派发 |
| `DAMAGE_DEALT` | 伤害结算后（伤害来源）。**不在"主体缺省自己"名单里**：要只看自己造成的伤害须写 `conditions.subject_side: "SELF"`（否则任何单位造成伤害都触发）。被规避 / 免伤不派发；被抵御（降为 0）照常派发 |
| `DAMAGE_RECEIVED` | 伤害结算后（**受击者**，subject = 受击者 / event_actor = 攻击者）。要“我军全体受到伤害时”写 `conditions: {"subject_side": "TEAM"}`（TEAM 含自己）；被规避 / 免伤不派发 |
| `UNIT_HEALED` | 治疗结算后（被治疗者）：由框架治疗观察器在引擎 RecoverySystem 结算后派发，subject=被治疗者、event_actor=治疗者；名义治疗量为 0 的占位/预检治疗不派发；实际回复为 0（治疗全部溢出）也会派发；payload 含 `requested_recovery` / `actual_recovery` / `overflow`。“自身每次造成治疗时”写 `conditions: {"actor_side": "SELF"}`（v4.74 新条件键，过滤 event_actor = 治疗者） |
| `ALLY_ACTION_START` | 友军行动开始前 |
| `UNIT_ACTION_START` / `UNIT_ACTION_END` | 任意单位行动开始/结束 |
| `SELF_ACTION_START` / `SELF_ACTION_END` | 当前行动者行动开始/结束 |
| `ALLY_ACTION_END` | 友军行动结束 |
| `ENEMY_COMMANDER_BEFORE_ACTION` | 敌方主将行动前（v4.66 起在行动开始**流程 7 `before_action_start`** 派发：行动开始类战法之后、屏障之前——此时到期移除与回合开始类战法已结算完毕，本触发器施加的控制状态不再压制敌方主将本回合已发动的回合开始类指挥/被动） |
| `ROUND_END` | 每回合结束 |

战法发动与普通攻击事件只表达“动作 × 时机”，**主体缺省为自己**；观察他人、限定主将 / 副将一律写在 `conditions` 里（见下方“主体缺省为自己”）。

**事件数组（v4.76，2026-12-02 用户口径）**：`event` 可以写成数组，表示**多条单事件触发器共用同一组动作、条件与触发次数上限**。v4.76 起数组里**任意触发时机都能混装**（此前只允许主动 / 突击的前 / 时 / 后 6 类），例如胜勇逐寇的 `["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER", "DAMAGE_DEALT"]`——"成功发动主动 / 突击战法后"与"成功造成伤害后"是同一组效果，写成一条触发器后"每回合最多触发四次"才是三个时机合计（拆成两条时上限各算，计数会偏多）。注意：

- 各时机仍按各自的规则判定：战法发动 / 普攻类事件主体缺省自己，伤害 / 受疗 / 行动类事件**不套用**缺省——混装后要观察"自己造成的伤害"必须显式写 `conditions.subject_side: "SELF"`（对发动类事件写 `SELF` 与缺省等价，可以共用一个条件）；
- 数组里含战法发动类事件时，条件里不能再写 `skill_types`（解析报错：类型过滤会同时作用于其它时机）；
- 事件携带的目标（`TRIGGER_TARGET` 等）按实际触发的那个时机取：突击"后" = 本次突击目标，"造成伤害后" = 受击者；
- 重入守卫按"触发器 × 时机"：触发器执行自己的动作期间，**同一时机**不会再触发它（防无限递归），数组里的其它时机照常触发——与拆成多条单事件触发器时的行为一致。

触发器字段：

```jsonc
{
  "event": "ACTIVE_SKILL_AFTER", // 也可写数组（任意时机可混装，v4.76）：["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER", "DAMAGE_DEALT"]
  "cast_count_min": 2,          // 施放次数下限（读取 metadata["arena_cast_counts"]）
  "cast_count_max": 4,          // 施放次数上限（可选）
  "actor_override": "COMMANDER", // 触发器动作改由主将执行（可选，重定向）
  "conditions": {
    "subject_side": "TEAM",           // 谁做的；缺省 SELF（自己）
    "subject_position": "COMMANDER",  // 可选：主将 / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2
    "owner_position": "COMMANDER",
    "min_round": 1,
    "max_round": 8,
    "round_step": 2,                  // 可选：从 min_round 起每 2 回合触发一次（须与 min_round 搭配）
    "source_has_state": "jun_ling",
    "source_not_has_state": null
  },
  "chance": 0.7,
  "chance_scaling": { "attribute": "INTELLIGENCE", "a": 1853, "b": 1853, "c": 1 },
  "chance_cap": 0.85,
  "once_per_round": false,
  "max_fires": 4,
  "max_fires_per_round": 2,
  "interval": 2,
  "use_source_as_actor": false,
  "actions": [],
  "failure_actions": [],
  "on_max_fires_actions": [],
  "per_target_max_fires": 5
}
```

- `chance` 是触发器概率；`chance_scaling` / `chance_cap` / `chance_floor` 用于属性缩放与上下限；
  `chance_scaling` 还接受**多属性写法**（v4.72 与所有 scaling 字段统一，见 4.4）：
  裸数组 = 各 factor **相加**（缺省），如离月第二段
  `0.40 × [(智力+1853)/1853 + (魅力+2000)/2000]`；
  `{"combine": "multiply", "factors": [...]}` = 各 factor **相乘**。
- **回合范围是条件**：`min_round` / `max_round` / `round_step` 必须写在
  `conditions` 里（触发器顶层写这些键会直接报错；2026-11-25 前是静默忽略，
  将门虎女 / 以寡敌众 / 鱼鳞阵 / 非攻制胜的回合限制曾因此全部失效）；
  `round_step` 与 `min_round` 搭配表示"从 min_round 起每 round_step 回合
  触发一次"（以寡敌众：第 2/4/6 回合 = `{"min_round": 2, "max_round": 6, "round_step": 2}`）。
  **按回合复制粘贴的触发器要合并**（v5.16 用户规定）：垂心万物 8 条（奇数 / 偶数回合
  各复制 4 份）→ 2 条 `round_step` 触发器；燕人咆哮 3 条 → 1 条。合并时"某回合起才要求
  主将"这类**发动资格**要留在触发器条件的 `any` 组里（`{"min_round": 2, "round_step": 2,
  "max_round": 6, "any": [{"max_round": 4}, {"min_round": 6, "owner_position": "COMMANDER"}]}`），
  不要下放成分支条件——触发器条件命中就会记一条「发动了【战法】」，分支全不命中时是一条
  没有效果的空发动战报。两条触发器各自"每回合恰好一条发动"的（高橹连营首回合 / 第 2
  回合起）才可以把回合条件下放到分支（见 6.3.1 的 `overrides` 节）；
- `max_fires` / `per_target_max_fires` 限制总触发次数/每目标次数；
- `max_judgements`（v5.34，连营「首次施放只判一次」口径）：整数 ≥ 1，缺省不限——**条件满足后、掷概率前**计数，无论判定成败都占用一次；用满后该触发器不再判定（`chance` 失败也占）。被伪报 / 威慑 / 破坏 / 恐惧**拦下**的那次不消耗（触发器根本没进入判定）。与 `max_fires` 的区别：`max_fires` 统计**成功触发**次数，`max_judgements` 统计**进入判定**的次数；
- `max_fires_per_round` 限制**每回合**最多成功触发次数（只统计判定成功后的触发，判定失败不消耗）；
  计数按**触发器**（`event` 数组算一条，数组内各时机合计）——同一效果有多个时机入口、描述又要求
  "每回合最多 N 次"时，写成**一条**数组触发器，上限才是合计；拆成多条则各条各算
  （胜勇逐寇 v4.76 即由"发动后 / 伤害后"两条各 4 次合并为一条合计 4 次）；
- `once_per_round` 限制每回合一次；`interval` 控制间隔；
- `cast_count_min` / `cast_count_max` 按该战法的**施放次数**门控
  （读取 `metadata["arena_cast_counts"]`，每次 ACTIVE 战法成功施放 +1；
  典型用法：水淹七军的第 2/3/4 次施放递进效果）；
- `actor_override: "COMMANDER"` 让触发器动作由拥有者所在队伍的**主将**
  执行（重定向动作施法者；典型用法：密计诛逆"令主将对敌军全体造成兵刃
  伤害"、飞熊军"主将行动时对敌军造成谋略伤害"。与筛选条件
  `conditions.owner_position`（携带者是否主将）是两回事）；
- `conditions` 还可使用 `source_has_state` / `source_not_has_state` 检查事件来源；
  控制状态集合判定用 `source_has_control_state: true`（事件主体持有任一控制状态）/
  `source_not_has_control_state: true`（不持有任一控制状态，两者互斥）；控制状态共 11 个：
  震慑、计穷、缴械、混乱、虚弱、禁疗、嘲讽、伪报、挑拨、破坏、捕获（深藏若虚口径，2026-11-23）
  伤害类事件还可用 `damage_threshold`（单次伤害实际值 > 阈值才判定，
  如密计诛逆"造成伤害大于 300 后"），或
  `damage_max_troops_ratio_above`（2026-11-22，承天靖世口径：单次伤害
  **实际损兵** ≥ `max(100, 受击者最大兵力 × 比例)` 才判定，比例如 `0.06`
  即 6%；阈值口径与警戒一致）；
- 控制状态集合外还有更多条件字段：
  - `control_states: ["stun", "silence"]`：仅 `ALLY_CONTROL_APPLIED` 事件生效——
    筛选被施加的控制状态是否属于列表（机鉴先识口径，官方原文只列
    震慑/计穷/缴械/混乱 4 态，故不与下方 11 态集合合并）；
  - `source_is_fastest_ally: true`：事件主体是否己方速度最快的武将；
  - `source_is_highest_attribute: "INTELLIGENCE"`：事件主体是否己方该属性
    最高（ATTACK / DEFENSE / SPEED / INTELLIGENCE / CHARISMA / POLITICS）；
  - `damage_types: ["WEAPON", "STRATEGY"]`：伤害类型数组，事件伤害类型
    命中其一即通过（注意与 `damage_source_types`——伤害**来源**类型——区分）；
  - `commander_aptitude: "S"`：拥有者所在队伍**主将**的兵种适性（单值字符串；
    “S 或 A”写成 `"any": [{"commander_aptitude": "S"}, {"commander_aptitude": "A"}]`）；
  - `source_skill_self: true`：伤害必须来自本触发器所属战法自身
    （水淹七军递进"第 N 次施放"口径）；
  - `source_skill_ids: ["wu_lei_hong_ding"]`（v5.34，天公口径）：数组，事件主体本次
    「发动 / 开始准备」的战法 id 在列表内才判定（与 `source_skill_self` 同一批事件、
    同一取值口径；非空才判定）；
  - `actor_troops_ratio_below: 0.7`（v5.34，周旋 / 忠诚口径）：事件主体的
    当前兵力 ÷ 最大兵力**严格低于**该值才成立（0 < x ≤ 1；适用
    `DAMAGE_RECEIVED` 与 `ACTION_START_SKILLS`；与 `target_troops_ratio_above`——
    遍历目标的兵力比较——是两回事，本条件看的是**事件主体**）；
- 触发器动作在 `actions` 中按顺序执行，可用 `actions` 的全部动作类型。

**主体缺省为自己（2026-11-24）**

战法发动（`ACTIVE_SKILL_*` / `ASSAULT_SKILL_*`）与普通攻击（`NORMAL_ATTACK_*`）事件只表达“动作 × 时机”，名字里不带“谁”：

- 事件 = 动作 × 时机。主动、突击各有 **前 / 时 / 后**：前 = 发动判定成功、效果未结算，是唯一可取消发动的窗口；时 = 确认执行、效果紧随其后，只观察；后 = 效果全部结算完。普通攻击有 **命中前 / 命中后**（“命中时”需在引擎普攻流程插桩，暂未开放）；
- 不写 `subject_side`（且条件里完全没提主体 / 对象阵营）时，主体缺省为**自己**。观察他人写 `subject_side`：`ALLY` 友军（不含自己）/ `TEAM` 我军（含自己）/ `ENEMY` 敌军 / `ANY` 不限；
- `subject_position` 可选，叠在 `subject_side` 之上限定主将或某个副将（`COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`）；
- 把 `event` 写成数组 = 同一组动作、条件与触发次数上限观察多个时机（v4.76 起任意时机可混装：战法发动、伤害、回合、行动…，见本节开头“事件数组”）。各时机仍按各自规则判定——“主体缺省自己”只对战法发动 / 普攻类事件成立，混入伤害类事件后要观察自己须显式写 `subject_side: SELF`；
- 普通攻击事件的主体是**攻击者**，被攻击者是事件另一方：`TRIGGER_TARGET` = 被攻击者、`TRIGGER_COUNTERPART` = 攻击者；“自己被普攻”写 `subject_side: ANY` + `target_side: SELF`（被打的是我军写 `target_side: TEAM`）；
- 战法发动类事件的类型已由事件名决定，不要再写 `skill_types`；
- 已退役写法（配置报错并提示新写法）：条件字段 `subject_scope`、`source_owner`、`normal_attack_roles`，以及旧事件名 `ALLY_SKILL_ACTIVATED`、`ACTIVE_SKILL_READY`、`ACTIVE_SKILL_ACTIVATED`、`ALLY_NORMAL_ATTACK`、`NORMAL_ATTACK_DEALT`、`NORMAL_ATTACK_RECEIVED`、`NORMAL_ATTACK_INCOMING`。

伤害、受疗、行动等其余事件的主体条件（这些事件**不套用**“缺省自己”，观察谁必须显式写 `subject_side`）：

```jsonc
{
  "event": "DAMAGE_RECEIVED",
  "conditions": {
    "subject_side": "ALLY",       // SELF / ALLY / TEAM / ENEMY / ANY
    "subject_position": "COMMANDER", // 可选：COMMANDER / NOT_COMMANDER / DEPUTY_1 / DEPUTY_2
    "counterpart_side": "ENEMY",  // 可选
    "skill_slot": "CARRIED",      // INHERENT / CARRIED
    "damage_source_types": ["NORMAL_ATTACK", "SKILL"],
    "damage_threshold": 300,      // 可选：单次伤害实际值 > 阈值才判定
    "damage_max_troops_ratio_above": 0.06
                                  // 可选：实际损兵 ≥ max(100, 最大兵力×比例) 才判定
  }
}
```

- `SELF` 表示触发器拥有者自己；
- `ALLY` 表示友军，**不包含自己**；
- `TEAM` 表示我军，**包含自己**；
- `ENEMY` 表示敌军；
- `subject_position` 可取 `COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`；
- 行动开始 / 结束类事件的主体写在事件名里（`SELF_ACTION_*` / `ALLY_ACTION_*` / `UNIT_ACTION_*`）；
- `NORMAL_ATTACK_START`（发动普攻）在目标选择之前触发，是普攻锁定（`redirect_normal_attack`）的作用点；`NORMAL_ATTACK_BEFORE`（普攻目标发布）在规避 / 护卫 / 抵御之前触发，此时 `TRIGGER_TARGET` 已是锁定 / 嘲讽 / 援护之后的最终普攻目标；
- **目标选择优先级（v5.14，用户口径）**：
  - 普攻：**混乱 > 嘲讽 > 锁定 > 随机敌军**，选定后再做援护（被选择为普攻目标 → 援护者）。嘲讽覆盖锁定；攻击者处于混乱时锁定与嘲讽都不生效（敌我不分随机选人）。
  - 战法：**混乱 > 挑拨 > 锁定 > 原目标模式**，只对**随机敌军单体 / 群体**生效。单体：锁定选敌军 a、敌军 b 有挑拨 → 改打 b；群体：锁定与挑拨并存 → 两者必含（如 a、b）。敌军全体、明确指向的目标（敌军统率最低单体等）不受影响；带过滤的随机目标算随机，但指定的目标须在候选池内。施放者处于混乱时挑拨与锁定都不生效（目标维持原模式，不改为敌我不分）。
  - 伤害：**护卫**在「被选择为伤害目标」时转移（伤害流程入口），早于「造成/受到伤害前」与一切防御判定。
- `DAMAGE_*` 是伤害结算后事件，普通攻击伤害也会触发；
- 同时配置 `NORMAL_ATTACK_*` 和 `DAMAGE_*` 时，两者分别触发，不做跨事件去重；
- `source_slots` / `source_carried_only` 仍可解析（等价于 `skill_slot`），新配置请直接写 `skill_slot`；
- **伤害事件上的 runtime 条件（v5.34）**：`DAMAGE_DEALT` / `DAMAGE_RECEIVED` / `BEFORE_DAMAGE_*`
  现在可按「事件主体 + 事件里的来源战法 id」反查 runtime，使 `skill_slot` / `source_skill_ids` /
  `skill_types` 等「来源战法」类条件在伤害事件上可判定（此前这些条件只在战法发动类事件上生效）；
  既有数据没有这类组合，行为零变化（v5.34 奇袭「被自带战法伤害命中且持计穷的敌军」即依赖此能力）。

#### 条件组：`all` / `any`（同时检查多个条件）

“满足 A 且 B”或“满足 A 或 B”过去要靠拆成两个触发器互相复制条件，
现在可以在 `conditions` 里用 `all` / `any` 条件组直接表达：

```jsonc
{
  "event": "STATE_STACKS_REACHED",
  "chance": 1.0,
  "conditions": {
    "all": [
      { "stack_state_id": "arena_final_incoming_down", "stack_threshold": 7 },
      { "stack_state_id": "arena_final_up", "stack_threshold": 7 }
    ]
  },
  "actions": [
    {
      "type": "repeat",
      "min": 7,
      "max": 7,
      "actions": [{ "type": "state", "state_id": "long_dan", "...": "..." }]
    }
  ]
}
```

- `all` 数组内**全部**满足才通过（组内 AND）；`any` 数组内**至少一个**满足
  即通过（组内 OR）；扁平字段与两组之间仍是 AND；
  七进七出的“两个计数状态都叠满 7 层 → 获得 7 层龙胆”即用 `all` 合并成了
  单个触发器；
- 组内每项是**扁平条件字典**（与主体条件同一套字段），不支持嵌套
  `all` / `any`（深度限 1）；
- 注意语义差异：扁平的 `stack_state_id` / `stack_threshold` 是
  STATE_STACKS_REACHED 的**派发预过滤**（事件针对哪个状态叠满才判定），
  而条件组内的同名条件改为“持有者当前实例数 ≥ stack_threshold”的**实时判定**。
  跨状态组合判断（本例）用条件组；单一状态的叠满门控继续用扁平字段；
- 条件组内的 stack 条件可加 `stack_holder` 指定层数读取对象：缺省
  `SUBJECT`（事件主体），`TRIGGER_TARGET` = 触发目标（傲睨王侯
  “被打敌军是否仍持有破绽”的实时门控，见 6.3.4）；
- 条件组内的 stack 条件可加 `stack_group` 只统计 `runtime_params.stack_group`
  匹配的实例（2026-11-21，文武双全口径）：属性修饰全部挂在
  `runtime_attribute_bonus` 一个状态 ID 上，"武力叠满 5 层"必须按
  `stack_group` 区分——`{ "stack_state_id": "runtime_attribute_bonus",
  "stack_threshold": 5, "stack_group": "wenwu_att" }`。

准备战法的事件顺序（v5.14，用户口径；`PREPARE_*` 四个时机都只对拥有者本人成立）：

```text
准备回合（第 N 次行动）：
恐惧判定 → 发动率掷骰
→ ACTIVE_SKILL_BEFORE（发动战法；唯一可取消的窗口——神机妙算）
→ PREPARE_SKILL_START（准备开始）
→ 跳过准备 / 准备减回合判定
→ prepare_effects 的目标选择 → ACTIVE_SKILL_CAST（目标发布，phase: "prepare"）
→ 准备前效果（伤害 / 状态 … 走到「造成/受到伤害后」）
→ PREPARE_EFFECTS_FINISHED（准备前效果完成）
→ PREPARE_STARTED（开始准备）
（没写 prepare_effects：没有这里的目标发布与「准备前效果完成」）

下一次行动（第 N+1 次）：
恐惧判定 → PREPARE_FINISHED（准备完成）
→ 正式效果的目标选择 → ACTIVE_SKILL_CAST（目标发布）
→ 正式效果 → ACTIVE_SKILL_AFTER（战法发动后，只在这里发一次）
```

- 被 `ACTIVE_SKILL_BEFORE` 取消的发动不再有任何后续时机；
- 跳过准备（锦囊妙计类 / 准备减回合）与明策 / `force_cast` 强制发动：同回合走完——
  准备前效果 → 准备前效果完成 → 开始准备 → 准备完成（紧挨）→ 正式目标发布 → 正式效果 → 发动后；
  强制发动不发 `ACTIVE_SKILL_BEFORE` 与 `PREPARE_SKILL_START`；
- 正式效果结算时不会再次触发 `ACTIVE_SKILL_BEFORE` 与 `PREPARE_SKILL_START`。

---

### 6.5 v5.35 新增通用写法（2026-12-26）

本节汇总 v5.35 批次新增的触发器 / 条件 / 状态键 / 动作 / 缩放取值；装备特技
（`eq_*`，定义在 `data/equipment_skill_defs*.json`）同样走这些写法，但装备特技
定义本身不进战法库（见 `data/README.md`）。

**触发事件**

| 事件 | 含义 |
|---|---|
| `EVADED` | 规避成功（引擎 `DAMAGE_PREVENTED` 且 `reason_state_id == "evasion"`）触发，玄妙口径 |

**触发器条件**

| 条件 | 含义 |
|---|---|
| `counterpart_has_state` | 事件另一方持有指定状态 |
| `active_casts_this_round_max` | 本回合主动施放次数 ≤ N（修身口径：回合结束时未发动过主动战法 → 下回合发动率提升） |
| `source_not_has_state` | 施加者不持有指定状态（符命自立第二回合「未持有玉玺必得」） |

**状态新键**

| 键 | 含义 |
|---|---|
| `expires_action_end: true` | 到**持有者本人行动结束**到期（与 `duration` / `expires_round` / `expires_phase` 互斥；奸雄「行动后洞察消失」口径） |
| `target_position` | 命中位置才施加：`"COMMANDER"` 等位置过滤（将行其疾「命中主将计穷」口径） |
| `counterattack` 新键 `rate` | 反击伤害率（可 > 1，灼裂 125%） |
| `counterattack` 新键 `max_triggers` | 最多生效次数（实际造成伤害后扣减、扣尽移除；仅 counterattack 可写） |
| `arena_activation_up` 新键 `prepared_rate` | 准备战法另一档幅度（须与 `skill_type: ACTIVE` 同用；符命自立 25/35 口径） |
| `round_decay` 扩展 | 现在也支持 `critical` / `strategy_critical` / `arena_activation_up` 状态：生效值 = 幅度 × max(0, 1 − round_decay × 经过回合数)（玉玺逐回合衰减） |
| `requirement: "continuous"` | 仅对持续性状态伤害生效的减伤（锋啸，配 `arena_incoming_down`） |

**动作**

| 动作 | 写法 |
|---|---|
| `lose_troops` | `{"type":"lose_troops","target":"TRIGGER_TARGET","coefficient":2.8,"attribute":"SPEED"}` = 目标直接损失 `ceil(coefficient × 执行者实时属性)` 兵力（**非伤害通道**：不走伤害公式、不触发受击效果、最低扣到 0）；`chance` 支持 chance_scaling / cap / floor，经 `unit_chance` 统一概率入口（冲阵 / 踩踏口径） |
| `register_state_modifier` | 登记一个状态施加修饰器，过滤键 `state_ids` / `source_skill_ids` / `skill_slot` / `target_label`（`yellow_turban` / `immortal`）+ **恰好一个**操作键：`duration_add {min,max}` / `target_all_team` / `target_random_team N` / `effect_chance_add` / `apply_chance_add`（仅控制状态）/ `rate_multiply`。**只对登记之后的施加生效**（被动阶段已施加的状态吃不到修饰，库内相关自带均为指挥战法不受影响；济世 / 机巧 / 行雨 / 乔装 / 奇门 / 长虑口径）。**`apply_chance_add` 双层消费（乔装返工）**：控制概率由「掷点 < 1 的那一层」承载——①目标战法的控制类状态动作自带掷点（动作 `chance < 1`）→ **动作层**加成（施加概率 +N pp，既有语义）；②控制动作满概率（`chance` ≥ 1 / 缺省，控制概率由触发器承载，如白衣渡江的两个 50% 控制触发器）→ **触发器层**加成：`skill_trigger_system._chance` 对自带槽（INHERENT）里「动作树含控制类状态、且控制动作不自带掷点」的触发器触发概率 +N pp（floor / cap 之前；递归 group / branches 找控制动作）。同一控制效果只加一次、不双加；与千钧 / 天机（对自带槽全部触发器加成，走 `arena_inherent_trigger_up` 状态）叠加相加、互不覆盖；`target_label` 过滤的修饰器需要目标上下文，只在动作层消费（触发器掷点在选目标之前）。**可选键 `note`（字符串）**：这类动作没有立即可见的效果事件，装备槽战法的发动行会只有头没有子句——写了 `note` 就把它作为本次发动的效果子句（描述性文字，不参与整行名字判定、永不加前缀），如济世 `"note": "本场【青囊】改为以我军全体为目标"` → `华佗 发动特技【济世】，本场【青囊】改为以我军全体为目标`；文案写在定义 JSON 里、不写死在代码；只写 `note` 不写操作键也合法（望族口径：效果走顶层 `trigger_chance_overrides`，动作只为子句存在）；非装备槽战法按普通说明行输出。另：`target_all_team` 的目标改写发生在 group 展开之前（济世返工）——组内动作逐目标派发时不再二次改写，每名我军只出现一次「获得」行、无「被刷新」行 |
| `labeled_attribute` | 对施加者所在队伍中带任一标签的单位施加属性增减：`labels` ⊆ {`yellow_turban`, `immortal`}（道纲口径） |

**分支条件与目标模式**

| 键 | 含义 |
|---|---|
| `target_is_highest_attribute` | 分支条件：事件目标为敌方某属性最高者（`ATTACK` / `INTELLIGENCE` 等，并列也算；闭月三分支口径） |
| `share_sharer_target` | 仅 `damage_share`：分担者目标模式 `"TRIGGER_TARGET"`（闭月「选一名敌军为自身分担」口径） |
| `redirect_normal_attack` | 现在接受任意合法目标模式（槊血纵横用 `SINGLE_LOWEST_DEFENSE_ENEMY` 改打敌方统率最低） |

**缩放取值（`scaling.attribute`）**

| 取值 | 含义 |
|---|---|
| `TROOPS_LOST` | 已损失兵力比例（a=b=1 时满损翻倍；集智口径） |
| `RANDOM_RATIO` | 战前随机 10%–50%，每场一次掷点（枭姬口径） |

**战法 / 特技顶层新键**

| 键 | 含义 |
|---|---|
| `trigger_chance_overrides` | `[{"skill_id","trigger_index","chance"}]`：装备者本单位对目标战法某触发器的概率做**绝对值替换**（望族把符命自立首回合 50% 改 65% 的写法） |

**程序化注册的特殊状态（JSON `special_states` 段之外、由框架注册）**：
`arena_inherent_trigger_up`（自带槽触发概率百分点加法，千钧 / 天机）、`arena_hao_ling`
（号令标记）、`eq_long_xiang_mark`、`eq_hui_yuan`、`arena_jing_ji`、`arena_strategem_damage_up`
（奇谋伤害相对加成，`rate`；P4 通道）、`arena_flat_reduction`（普通攻击点数减伤，`amount`；祝福）、
`arena_strategy_immunity`（谋略伤害概率免疫，`effect_chance`；荣光）、`runtime_source_recovery_bonus`
（施疗侧恢复比例相对加成，`rate`；扶危）、`yu_xi`（玉玺标记，`special_states` 段）。
`prepared_only`（仅 `arena_activation_up`，劈风：只加准备战法发动率）。

**装备特技定义与装备阶段**：装备特技定义放 `data/equipment_skill_defs_batch*.json`
（加载器自动合并、id 重复中文报错），元数据在 `data/equipment_skills.json`
（`effect.kind` = `"skill"`、`implemented: true`）。战前顺序 = 被动 → 装备特技 →
缘分 → 阵法 → 兵种 → 指挥；装备六维加成在装备阶段按状态施加（三句战报：
「X 因为 装备名 的作用，…」「X 获得 装备名 的【特技】」「X 发动特技【特技】，…」）。发动行省不省名字由**整行**决定（第三轮实测返工）：效果全部作用于发动者自己时子句省略名字；只要有一条作用于别人，作用于自己的子句也带名字（如奸雄「曹操 发动特技【奸雄】，华佗 获得状态【洞察】；曹操 获得状态【洞察】」）；`note` 子句是描述性文字、永不加前缀。
政治 / 魅力的属性效果照常建状态、读取 = 基值 + 生效中状态合计（v5.35 起战斗内生效，
如灵机一动的魅力行）。

## 7. 八种战法类型示例

以下每个对象都可以直接放进 `skills.json` 的 `skill_library`（库键使用同一个 `id`）。
示例中的战法 ID 以 `demo_` 开头，避免和现有数据冲突。

### 7.1 阵法 `FORMATION`

阵法在战前阵法阶段结算，每队最多 1 个；`applicable_troop_types` 必填且不能为空：

```json
{
  "id": "demo_formation",
  "name": "示例·玄甲阵",
  "type": "FORMATION",
  "applicable_troop_types": ["SHIELD"],
  "target": "FIXED_ALL_TEAM",
  "apply_states": [
    {
      "state_id": "arena_outgoing_up",
      "rate": 0.2,
      "expires_round": 8
    }
  ]
}
```

要点：

- 只有全队兵种都在 `applicable_troop_types` 中才能装备；
- 不能写 `activation_chance` / `preparation` / `cooldown_rounds`（固定战前 100% 结算）；
- 阵法也可以对敌军造成伤害或施加负面状态，只需写相应 `target`；
- `TROOP` / `FORMATION` 支持 `effects` 和逐效果 `target`。

### 7.2 兵种 `TROOP`

兵种战法要求全队基础兵种一致，并写入一个 `special_troop_id`：

```json
{
  "id": "demo_troop",
  "name": "示例·玄甲盾",
  "type": "TROOP",
  "required_troop_type": "SHIELD",
  "special_troop_id": "DEMO_SHIELD",
  "target": "FIXED_ALL_TEAM",
  "apply_states": [
    {
      "state_id": "arena_incoming_down",
      "rate": 0.2,
      "damage_type": "WEAPON",
      "expires_round": 8
    }
  ]
}
```

- `required_troop_type` 必填：`CAVALRY` / `SHIELD` / `SPEAR` / `BOW` / `SIEGE`；
- 同队所有武将基础兵种必须一致；
- 每队最多 1 个 `TROOP`；
- 不能配置发动率或准备。

象兵（`xiang_bing`）= 兵种战法（战前给全队施加状态）+ 通用特殊状态
（伤害延后结算 + 灼烧联动），完整写法见 5.2.6。

### 7.3 被动 `PASSIVE`

被动在战前准备阶段一次性结算，适合给自己挂持续状态：

```json
{
  "id": "demo_passive",
  "name": "示例·疾行",
  "type": "PASSIVE",
  "target": "SELF",
  "apply_states": [
    {
      "state_id": "first_strike",
      "expires_round": 3
    }
  ]
}
```

注意：当前 `PASSIVE` 顶层的 `actions` 不会在战前自动执行；如果要做“触发型被动”，
请使用 `triggers`（见 8.2、8.3）。静态属性修改优先用可表达的官方状态；需要任意属性
动作时，应放进 `ACTIVE` / `ASSAULT` 的 `actions` 或触发器动作中。

### 7.4 指挥 `COMMAND`

指挥在战前准备阶段一次性结算，常见用法是给全队加抵御/减伤：

```json
{
  "id": "demo_command",
  "name": "示例·结阵自守",
  "type": "COMMAND",
  "target": "FIXED_ALL_TEAM",
  "apply_states": [
    {
      "state_id": "barrier"
    }
  ]
}
```

指挥也可以带 `triggers`，例如“友军发动战法时对敌军造成一次谋略伤害”（见 8.2）。
`COMMAND` 的状态仍按来源类型受【伪报】压制；默认 `removable` 为 `true`
（可被指挥/兵种/阵法/被动级驱散或净化，主动/突击级不行），需要完全不可移除时写 `removable: false`。

### 7.5 主动 `ACTIVE`

主动战法在自己的行动阶段发动，`activation_chance` 控制发动概率：

```json
{
  "id": "demo_active",
  "name": "示例·裂阵斩",
  "type": "ACTIVE",
  "activation_chance": 0.4,
  "target": "FIXED_ALL_ENEMIES",
  "damage": {
    "type": "WEAPON",
    "coefficient": 1.15
  },
  "apply_states": [
    {
      "state_id": "disarm",
      "chance": 0.5,
      "expires_round": 2
    }
  ]
}
```

执行顺序是**伤害 → 状态 → 治疗**。如果想让状态先施加、伤害后结算，用 `effects`：

```jsonc
"effects": [
  { "type": "state", "state_id": "arena_incoming_up", "rate": 0.2,
    "expires_round": 2, "target": "SINGLE_RANDOM_ENEMY" },
  { "type": "damage", "damage_type": "WEAPON", "coefficient": 1.5,
    "target": "FIXED_ALL_ENEMIES" }
]
```

主动战法还可以写 `cooldown_rounds`：发动成功后，接下来 N 回合不再尝试发动。

### 7.6 准备战法（单段准备）

**官方描述规范（准备效果判别）**：录入官方战法时，按原文措辞区分两种写法，
效果落段必须与之一致——

- **有准备效果的写法**：“准备一回合：**准备阶段**……；**准备完成后**……”。
  “准备阶段”的效果进 `prepare_effects`（发动当回合立即结算），
  “准备完成后”的效果进正式段（`damage` / `apply_states` / `actions` 等）。
  例：辕门射戟（准备阶段获得必中与伤害提高；准备完成后造成伤害）。
- **无准备效果的写法**：“准备一回合，……”（逗号后直接是效果）。
  全部效果进正式段，准备只是延迟一回合，**不写 `prepare_effects`**。
  例：威震华夏（准备一回合，对敌军全体猛攻并概率施加缴械、计穷——
  伤害与负面效果都在准备完成后结算）。

判别口诀：**“准备阶段”四个字出现才有第一段**；只有“准备一回合”开头的
一律是单段准备。

`preparation: "REQUIRED"` 表示本次行动先进入准备，下一次自己的行动直接发动：

```json
{
  "id": "demo_prepared",
  "name": "示例·蓄势破军",
  "type": "ACTIVE",
  "activation_chance": 0.35,
  "preparation": "REQUIRED",
  "target": "SINGLE_RANDOM_ENEMY",
  "damage": {
    "type": "WEAPON",
    "coefficient": 2.0
  }
}
```

时间线：

| 时点 | 行为 |
|---|---|
| 第 N 次行动 | 掷发动率；成功 → 进入准备中，本次不结算效果 |
| 第 N+1 次行动 | 直接发动，不再掷发动率 |
| 准备期间被计穷/阻止 | 准备取消；已经结算的第一段不会回滚 |
| 准备期间被震慑 | 跳过行动，准备保留到下一次行动 |

只有 `ACTIVE` 适合写准备。`ASSAULT` / `PASSIVE` / `COMMAND` 不要写。

**跳过准备（锦囊妙计类）**：`arena_activation_up` 状态动作支持可选字段
`skip_prepare_chance`（0-1，仅限该状态；JSON 校验拦截其他状态）。持有者在
施放**带 `preparation: REQUIRED` 的自带主动战法那一刻**按此概率掷骰：

- 掷中 → 立即完整结算（先 `prepare_effects` 第一段、后正式段），不进入
  等待；事件时序（v5.14）：`PREPARE_SKILL_START` → 准备前效果 →
  `PREPARE_EFFECTS_FINISHED` → `PREPARE_STARTED` → `PREPARE_FINISHED`
  （紧挨着开始准备）→ 正式目标发布 → 正式效果 → 战法发动后，
  全部压缩在同一动作内完成；
- 未掷中 → 走正常准备流程，下次行动结算；
- 多个带该字段的实例并存时只取第一个匹配实例，防止概率叠乘畸变；
- `skill_type` / `skill_slot` 过滤与发动率加成共用（如 `skill_slot:
  "INHERENT"` 时只对自带战法生效）。

```jsonc
{
  "type": "state",
  "state_id": "arena_activation_up",
  "rate": 1.0,
  "skill_type": "ACTIVE",
  "skill_slot": "INHERENT",
  "skip_prepare_chance": 0.35,   // 副将 35%；SP诸葛亮为主将时双写 1.0
  "target": "SINGLE_RANDOM_ALLY",
  "duration": 1,
  "removable": true
}
```

### 7.7 带准备效果的准备战法（两段式）

`prepare_effects` 描述“发动当回合立即结算的第一段”，原来的
`damage` / `apply_states` / `recovery` 描述准备完成后的第二段：

```json
{
  "id": "demo_two_phase",
  "name": "示例·先声夺人",
  "type": "ACTIVE",
  "activation_chance": 0.6,
  "target": "FIXED_ALL_ENEMIES",
  "preparation": "REQUIRED",
  "prepare_effects": {
    "target": "FIXED_ALL_ENEMIES",
    "damage": {
      "type": "WEAPON",
      "coefficient": 0.6
    },
    "apply_states": [
      {
        "state_id": "disarm",
        "chance": 0.5,
        "expires_round": 1
      }
    ]
  },
  "damage": {
    "type": "WEAPON",
    "coefficient": 1.6
  }
}
```

- 第 N 次行动：发动成功后先结算 `prepare_effects`，然后进入准备；
- 第 N+1 次行动：结算第二段 `damage` / `apply_states` 等；
- 两段各发布一次「战法目标发布」（`ACTIVE_SKILL_CAST`，payload `phase` 分别为
  `"prepare"` 与空）；「战法发动后」只在第二段结算完发一次（v5.14，完整时序见
  6.4 节「准备战法的事件顺序」）；
- 准备期间被计穷取消时，第一段已造成的伤害/状态保留；
- `prepare_effects` 只能和 `preparation: "REQUIRED"` 一起使用；
- 第一段也可以写成数组简写（等价于 `{"effects": [...]}`）：

```jsonc
"prepare_effects": [
  { "type": "state", "state_id": "sure_hit", "expires_round": 2,
    "target": "SELF" },
  { "type": "state", "state_id": "arena_outgoing_up", "rate": 0.5,
    "expires_round": 2, "target": "SELF" }
]
```

- `prepare_effects` 当前不解析 `actions`；需要复杂动作时放在顶层 `triggers` 或改用
  静态效果。

### 7.8 突击 `ASSAULT`

突击战法只在普通攻击**命中后**触发；`activation_chance` 是追击概率。

**目标规则（v4.67，2026-11-29 用户口径）**：突击战法的目标缺省是**触发本次突击的
普攻目标**；只有战法描述明确写出随机选取 / 指定目标 / 对敌军全体时，才在顶层 `target` 写出来：

| 顶层 `target` | 含义 | 对应描述 |
|---|---|---|
| **不写**（缺省） | 继承触发本次突击的普攻目标（v5.14：普攻目标发布时的最终目标——锁定 / 嘲讽 / 混乱 / 援护都已结算；伤害被护卫转移时突击不再触发） | “对目标”“对攻击目标” |
| `SINGLE_RANDOM_ENEMY` | 每次发动随机选取一名敌军单体 | “对随机敌军单体” |
| 指定单体，如 `SINGLE_ENEMY_COMMANDER` | 打指定目标 | “对敌军主将” |
| `FIXED_ALL_ENEMIES`（别名 `ALL_SINGLE_ENEMY`，v4.69） | 对全体存活敌军各结算一次；不依赖普攻目标存活 | “对敌军全体” |

其它目标（友军 / 我军群体、`SINGLE_ENEMY_SPEED_BELOW_SELF` 等动作层专用目标）写在顶层会在
构建时报错——请写在 `actions` 的动作上。

```jsonc
// 缺省：打普攻目标（速乘其利；v5.15：「并计穷」与伤害绑定 → 写进 follow_up）
{
  "id": "su_cheng_qi_li", "name": "速乘其利", "type": "ASSAULT",
  "activation_chance": 0.35,
  "damage": { "type": "WEAPON", "coefficient": 1.85,
    "follow_up": [ { "type": "state", "state_id": "silence",
                     "expires_round": 1, "removable": true } ] }
}

// 描述明确随机 + 指定目标 + 概率（百骑劫营）
{
  "id": "bai_qi_jie_ying", "name": "百骑劫营", "type": "ASSAULT",
  "activation_chance": 0.4,
  "target": "SINGLE_RANDOM_ENEMY",
  "damage": { "type": "WEAPON", "coefficient": 1.62 },
  "actions": [
    { "type": "group", "target": "SINGLE_ENEMY_COMMANDER", "chance_all": 0.5,
      "actions": [ { "type": "damage", "damage_type": "WEAPON", "coefficient": 1.2 } ] }
  ]
}

// 对敌军全体 + 按“自身为主将时”改伤害率（一骑当千，v4.69）
{
  "id": "yi_qi_dang_qian", "name": "一骑当千", "type": "ASSAULT",
  "activation_chance": 0.3,
  "target": "FIXED_ALL_ENEMIES",
  "actions": [
    { "type": "conditional", "iterate": "SELF",
      "actions": [ { "type": "damage", "damage_type": "WEAPON",
                     "coefficient": 0.72, "target": "FIXED_ALL_ENEMIES" } ],
      "branches": [
        { "conditions": { "owner_position": "COMMANDER" }, "retarget": true,
          "overrides": { "1": { "coefficient": 1.08 } } },
        { "retarget": true }          // 兜底：非主将用模板（72%）
      ] }
  ]
}
```

要点：

- 普通攻击被规避/免伤时不会触发；被**抵御**（伤害降为 0，仍算命中）时照常触发；
- `ASSAULT` 不能准备；顶层 `damage` / `apply_states` / `effects` 可以逐项写 `target`
  （v4.81 起条目级 `target` 不限类型；不写的条目等于本次突击目标）；
- 每次发动先按顶层声明解析出**本次突击目标**，效果段与 `actions` 里不写 `target` 的
  `damage` / `state` 都打它（`TRIGGER_TARGET` 同义；目标已阵亡则动作跳过、不回落自身）；
  缺省继承时普攻目标已阵亡则整次不发动，显式随机 / 指定目标 / 对敌军全体时照常选出目标；
- 给**自身**治疗 / 加增益必须显式写 `"target": "SELF"`（`recovery` / `heal_by_damage` /
  `attribute` / `steal` 不写仍默认自身）；
- `ASSAULT_SKILL_AFTER` 触发器里的 `TRIGGER_TARGET` = 本次突击目标；**对敌军全体的突击里它只指向
  第一个结算目标**，`actions` 里不写 `target` 的动作同理——要打全体必须在动作上显式写
  `"target": "FIXED_ALL_ENEMIES"`；
- “自身为主将时…”这类按位置分叉的效果写在 `actions` 的 `conditional` 里（`iterate: "SELF"` +
  分支 `conditions.owner_position` + `overrides` 改数值，见 6.3.1）；**分支必须写 `retarget: true`**，
  否则分支动作会被强制打到遍历目标 `SELF`（打到自己）；
- 执行顺序：顶层 `damage` / `apply_states` / `effects` 先结算，`actions` 后结算；
- 突击也可以带 `effects`，但只在命中后执行。

---

## 8. 特殊效果：多目标、其他单位行动触发

### 8.1 一个战法同时给友军、自己、敌军和全体结算

这是最常被写错的结构。推荐使用 `effects`，因为数组顺序就是结算顺序：

```json
{
  "id": "demo_mixed_targets",
  "name": "示例·同心协力",
  "type": "ACTIVE",
  "activation_chance": 1.0,
  "effects": [
    {
      "type": "state",
      "state_id": "first_aid",
      "heal_coefficient": 0.5,
      "expires_round": 2,
      "chance": 1.0,
      "target": "SINGLE_RANDOM_ALLY"
    },
    {
      "type": "state",
      "state_id": "sure_hit",
      "expires_round": 2,
      "target": "SELF"
    },
    {
      "type": "state",
      "state_id": "arena_incoming_up",
      "rate": 0.2,
      "expires_round": 2,
      "chance": 0.5,
      "target": "SINGLE_RANDOM_ENEMY"
    },
    {
      "type": "damage",
      "damage_type": "WEAPON",
      "coefficient": 1.5,
      "target": "FIXED_ALL_ENEMIES"
    }
  ]
}
```

执行顺序：

1. 随机友军获得急救；
2. 自己获得必中；
3. 随机敌军受到伤害增加（50% 概率）；
4. 全体敌军受到兵刃伤害。

也可以用旧式写法，在每个效果上单独写 `target`；这时执行顺序固定为
**伤害 → 状态 → 治疗**，所以“先加状态再伤害”仍然应使用 `effects`：

```jsonc
"target": "FIXED_ALL_ENEMIES",
"apply_states": [
  { "state_id": "first_aid", "heal_coefficient": 0.5, "expires_round": 2,
    "target": "SINGLE_RANDOM_ALLY" },
  { "state_id": "sure_hit", "expires_round": 2, "target": "SELF" },
  { "state_id": "arena_incoming_up", "rate": 0.2, "expires_round": 2,
    "chance": 0.5, "target": "SINGLE_RANDOM_ENEMY" }
],
"damage": {
  "type": "WEAPON",
  "coefficient": 1.5,
  "target": "FIXED_ALL_ENEMIES"
}
```

规则：

- `effects` 六种类型都可写（见 6.1）；
- 每个效果独立选目标、独立判定 `chance`；目标不同的组不会合并；
- 目标相同的连续效果只选一次目标；
- 某一组没有合法目标时只跳过该组，不会让整个战法失败；
- `effects` 不能和旧式 `damage` / `apply_states` / `recovery` 混用。

> 可运行样例：`samples/mixed_targets.json`。

### 8.2 其他单位发动战法时触发：经天纬地

「经天纬地」是 `COMMAND` 战法，但它不在战前直接结算全部效果；它监听
`ACTIVE_SKILL_AFTER` / `ASSAULT_SKILL_AFTER`，在我军发动主动/突击战法后触发。

下面是与现有数据结构一致的简化示例：

```json
{
  "id": "demo_jing_tian_wei_di",
  "name": "示例·经天纬地",
  "type": "COMMAND",
  "target": "SELF",
  "triggers": [
    {
      "event": ["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER"],
      "conditions": {
        "subject_side": "TEAM"
      },
      "chance": 0.7,
      "chance_scaling": {
        "attribute": "INTELLIGENCE",
        "a": 1853,
        "b": 1853,
        "c": 1
      },
      "chance_cap": 0.85,
      "actions": [
        {
          "type": "damage",
          "damage_type": "STRATEGY",
          "coefficient": 2.56,
          "target": "SINGLE_RANDOM_ENEMY"
        }
      ]
    },
    {
      "event": "ACTIVE_SKILL_AFTER",
      "conditions": {
        "skill_slot": "CARRIED"
      },
      "chance": 0.5,
      "actions": [
        {
          "type": "group",
          "target": "CHOOSE_N_RANDOM_TEAM",
          "target_count": 2,
          "actions": [
            {
              "type": "state",
              "state_id": "strategy_lifesteal",
              "rate": 0.1,
              "duration": 2,
              "max_stacks": 3,
              "stack_mode": "instance",
              "removable": true
            }
          ]
        }
      ]
    }
  ]
}
```

逐段理解：

1. 事件范围：第一个触发器用 `event` 数组同时观察主动与突击的“发动后”，`subject_side: "TEAM"` 表示我军（含自己）发动；
2. 战法类型由事件名决定（`ACTIVE_SKILL_*` / `ASSAULT_SKILL_*`），不再写 `skill_types`；
3. `chance` 是触发器概率；`chance_scaling` 用智力计算倍率，`chance_cap` 封顶；
4. 第一个触发器的动作是单体谋略伤害；
5. 第二个触发器要求“来源是自身、且来源是携带战法”，然后随机选择 2 名我军获得
   谋略吸血；
6. 第二个触发器不写 `subject_side`，主体缺省为自己；`skill_slot: "CARRIED"` 只匹配
   携带战法（排除自带）；
7. `COMMAND` 的静态部分在战前结算，触发器在事件发生时另行结算。

> 现有数据中的完整实现还按主将/非主将拆分了攻心数值（主将 20%，非主将 10%），
> 可以用 `owner_position` 条件或两个独立触发器表达。

### 8.3 敌方主将行动前触发：威武并昭

「威武并昭」是 `PASSIVE`，通过两个触发器实现“回合开始获得看破”和“敌方主将行动前
追加普攻”：

```json
{
  "id": "demo_wei_wu_bing_zhao",
  "name": "示例·威武并昭",
  "type": "PASSIVE",
  "target": "SELF",
  "triggers": [
    {
      "event": "ROUND_START",
      "actions": [
        {
          "type": "state",
          "state_id": "damage_reduction_pierce",
          "rate": 0.33,
          "rate_scaling": {
            "attribute": "SPEED",
            "a": 235,
            "b": 235,
            "c": 1
          },
          "rate_cap": 1.0,
          "duration": 1
        }
      ]
    },
    {
      "event": "ENEMY_COMMANDER_BEFORE_ACTION",
      "chance": 0.33,
      "chance_scaling": {
        "attribute": "SPEED_DIFFERENCE",
        "a": 260,
        "b": 260,
        "c": 1
      },
      "chance_cap": 1.0,
      "actions": [
        {
          "type": "normal_attack",
          "target": "ALL_ENEMIES_SPEED_BELOW_SELF"
        },
        {
          "type": "conditional",
          "iterate": "TEAM_COMMANDER",
          "branches": [
            {
              "conditions": { "owner_position": "COMMANDER" },
              "actions": [
                {
                  "type": "attribute",
                  "target": "SELF",
                  "attribute": "speed",
                  "amount": 9,
                  "cap": 15,
                  "duration": 99,
                  "max_stacks": 99,
                  "stack_group": "wei_wu:speed"
                }
              ]
            }
          ]
        }
      ]
    }
  ]
}
```

- `ROUND_START`：每回合开始给自己挂“看破”，`rate_scaling` 使用速度；
- `ENEMY_COMMANDER_BEFORE_ACTION`：敌方主将行动前检查，概率由双方速度差影响；
- `normal_attack` 的 `ALL_ENEMIES_SPEED_BELOW_SELF` 会为每名速度低于自身的敌军
  各执行一次普攻；
- `conditional.iterate = "TEAM_COMMANDER"` 遍历我方主将；只有
  `conditions.owner_position = "COMMANDER"` 的分支会执行，给自身叠加永久速度；
- `chance_scaling` 的 `SPEED_DIFFERENCE` 是触发器双方速度差，只有该类触发器支持。

### 8.4 其他“其他单位行动”触发器

| 需求 | 推荐事件 / 条件 |
|---|---|
| 我军（含自己）发动主动/突击后 | `event: ["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER"]` + `subject_side: "TEAM"` |
| 准备战法开始准备 | `PREPARE_SKILL_START` |
| 准备前效果结算完 | `PREPARE_EFFECTS_FINISHED` |
| 准备战法进入准备等待 | `PREPARE_STARTED` |
| 准备完成、正式效果结算前 | `PREPARE_FINISHED` |
| 发动战法（目标选择前，可取消；战法目标锁定的作用点） | `ACTIVE_SKILL_BEFORE` |
| 战法目标发布（只观察：`TRIGGER_TARGET` 是施放者，本次目标在 payload `target_ids` 里） | `ACTIVE_SKILL_CAST`——“伤害并使其 XX”这类要落到伤害目标身上的联动效果请写 `damage.follow_up`（见 4.1） |
| 自己发动主动战法后 | `ACTIVE_SKILL_AFTER`（主体缺省自己；准备战法在正式效果结算完才发） |
| 自己发动突击战法后 | `ASSAULT_SKILL_AFTER` |
| 造成/受到伤害后 | `DAMAGE_DEALT` / `DAMAGE_RECEIVED` |
| 友军被控制时反制 | `ALLY_CONTROL_APPLIED` |
| 发动普攻（目标选择前；普攻锁定的作用点） | `NORMAL_ATTACK_START` |
| 普攻目标发布（只观察最终目标） | `NORMAL_ATTACK_BEFORE` |
| 我军普攻命中后 | `NORMAL_ATTACK_AFTER` + `subject_side: "TEAM"` |
| 自己被普攻命中后 | `NORMAL_ATTACK_AFTER` + `subject_side: "ANY"` + `target_side: "SELF"` |
| 友军行动开始，且该友军持有某状态 | `ALLY_ACTION_START` + `source_has_state` |
| 任意单位行动开始/结束 | `UNIT_ACTION_START` / `UNIT_ACTION_END` |
| 自身行动开始/结束 | `SELF_ACTION_START` / `SELF_ACTION_END` |
| 敌方主将行动前 | `ENEMY_COMMANDER_BEFORE_ACTION` |

`ALLY_ACTION_START` + `source_has_state` 的典型写法：

```jsonc
{
  "event": "ALLY_ACTION_START",
  "conditions": {
    "source_has_state": "jun_ling",
    "target_side": "ENEMY"
  },
  "actions": [
    {
      "type": "damage",
      "damage_type": "STRATEGY",
      "coefficient": 0.8,
      "target": "SINGLE_RANDOM_ENEMY"
    }
  ]
}
```

这表示：只有持有【军令】的友军开始行动时，才触发后续动作。

---

### 8.x v4.96 新增条件键与状态键（队伍文件批次）

**分支条件键**（`conditional` 的 `branches[].conditions`，也适用于 `condition_filter`）：

| 键 | 语义 | 首个用例 |
|---|---|---|
| `owner_gender` | 施法者性别标签（FEMALE / MALE）；`generals.json` 武将条目加 `"gender": "FEMALE"`，经 builder 写入 metadata 女性集合判定，未标注视为非女性 | 魅惑「自身为女性时触发几率额外受智力影响」 |
| `target_position` | **遍历目标**的位置（COMMANDER / NOT_COMMANDER）——区别于判执行者的 `owner_position` | 肉身铁壁「友军主将承担 60%、其他 30%」 |
| `target_troops_ratio_above` | 遍历目标当前兵力 / 最大兵力**严格高于**阈值（0–1） | 肉身铁壁「友军兵力高于70%时增伤」 |
| `team_commander_names` | 队伍主将名字在名单内 | 肉身铁壁「若主将为孙权基础值增至30%」 |
| `enemy_state_holders_min` | `{"states": [...], "count": N}`：敌方持有任一列出状态的不同单位数 ≥ N | 围师必阙「敌军群体（2人）处于溃逃或叛逃时」 |
| `team_factions_all_distinct` | 我军全员阵营（`faction`）互异 | 潜龙阵 |
| `owner_skills_have_commander_effect` | 施法者的任意战法声明含 `owner_position: COMMANDER` 分支 | 潜龙阵「若主将的任意战法拥有主将效果」 |

**状态动作新键**：

- `round_decay`（仅 `arena_*` 增减伤）：生效幅度 = rate × max(0, 1 − decay × 经过回合数)
  （施加当回合算 0）。围师必阙「触发后每回合递减1/3」写 `"round_decay": 0.3333`。
- `share_weapon_reduction` / `share_weapon_reduction_scaling`（仅 `damage_share`）：
  承担的**兵刃**伤害额外降低比例（0–1，施加时按施加者属性冻结；引擎侧只对 WEAPON 伤害
  缩小分担率）。肉身铁壁「承担的兵刃伤害额外受统率影响降低」。
- `heal_coefficient_scaling`（仅 `first_aid` / `recuperation`）：治疗系数施加时冻结倍率
  （`heal_coefficient × 倍率`，读施加者实时属性）。陷阵营高顺统领分支。
- `block_probability`（`disarm`；v5.39 起也适用 `weakness`）：缴械的拦截概率——**每次尝试普攻时掷**
  （缺省 1.0 恒中）。高橹连营「每回合有75%概率无法普通攻击」写 0.75
  （近似口径：连击第二击各自再掷）；「并有50%概率使其受到伤害提高6%」写
  `arena_incoming_up` 状态动作自身 `"chance": 0.5`（v5.15 补齐，此前每次发射恒施加；
  与伤害并列、不绑定——伤害被规避仍判定）。虚弱（v5.39）：持有者**每次造成伤害时**按概率把伤害归零
  （逐次掷骰，缺省 1.0 = 恒归零 = 旧行为；v5.40 起判定时机 = 规避之后、抵御之前，
  归零不消耗抵御层、不掷随机浮动；范围与旧版一致——普攻 / 战法伤害 / 持续伤害跳伤 / 立即结算，
  无来源伤害不经过；多实例取第一个有效实例）——五兵之烈「长兵：虚弱有 30% 概率无法造成伤害」写 0.3，
  详见 6.3.1 末「按武器种类分支」。

**潜龙阵主将效果语义**：`_effective_position` 即时计算——队伍有人携带潜龙阵且全员阵营互异时，
副将按主将判定（战法的「自身为主将时」分支对副将生效）；主将若任意战法拥有主将效果分支则按
非主将判定（「使其失去该效果」）。战前顺序上被动先于阵法执行，故不走标记状态、每次求值即时计算。

**多候选状态动作目标修复（v4.96）**：`state_ids` 多候选动作此前顶层 StateSpec 丢失 `target`
键，目标恒为施加者自己（溯江摇橹随机敌军计穷/震慑实际施加给了持有者）；已修——共享目标键
随候选继承、顶层也带上。

## 9. 添加、运行与自检

### 9.1 放入文件

把战法对象放进 `data/skills.json`（三战 / 自定义）或 `data/test_skills.json`（测试）的
`skill_library`。**自创战法**在 `data/skill_config.json` 的同 ID 条目里写
`"library_group": "custom"`（网页端拆入「自定义」分类）与
`"source_title": "自定义"`、`"source"`（v4.65：库元数据迁入 config，
战法条目只留战斗作用字段；未写时回退条目旧字段/来源映射）：

```json
{
  "skill_library": {
    "demo_active": {
      "name": "示例·裂阵斩",
      "type": "ACTIVE",
      "activation_chance": 0.4,
      "target": "FIXED_ALL_ENEMIES",
      "damage": { "type": "WEAPON", "coefficient": 1.15 }
    }
  }
}
```

然后在武将的 `inherent_skill` 或 `carried_skills` 中引用 `demo_active`。
如果还要让网页战法库显示介绍和标签，在 `data/skill_config.json` 增加同 ID 的
`description` 和 `tags`（见 1.1）。

### 9.2 运行

```powershell
cd "d:\san simulator\battle_arena"

# 单场战报 + 统计
python -m battle_arena run samples\custom_team_library.json --seed 42

# 网页端
python -m battle_arena web --open
```

网页战法库会先显示标签，点击条目后显示 `description` 和战法元数据。

### 9.3 规则与限制速查

| 规则 | 说明 |
|---|---|
| `effects` 类型限制 | 六种类型都可写（2026-12-13 实测）：`PASSIVE` / `COMMAND` 经战前闸门在战前准备结算、`ASSAULT` 在普攻后；教程仍约定被动 / 指挥用静态 `apply_states` / `damage` 简写或 `triggers`，便于阅读 |
| `preparation` 类型限制 | 仅 `ACTIVE` |
| `prepare_effects` | 只能配合 `preparation: "REQUIRED"`，且不解析 `actions` |
| `TROOP` / `FORMATION` | 固定战前 100% 结算，不能写 `activation_chance` / `preparation` / `cooldown_rounds` |
| `TROOP` 准入 | 全队基础兵种一致；必须有 `required_troop_type` 和 `special_troop_id` |
| `FORMATION` 准入 | 全队兵种都必须在 `applicable_troop_types` 中 |
| `ASSAULT` | 只在普攻命中后触发；目标缺省继承普攻目标，对敌军全体写顶层 `FIXED_ALL_ENEMIES`（v4.69） |
| `PASSIVE` / `COMMAND` 顶层 `actions` | 不自动执行；使用静态简写（v4.81 起经战前闸门统一执行）或 `triggers[].actions` |
| 统一执行路径 | v4.81 起原生简写构建期翻译成动作、`ActionExecutor` 唯一执行——叠加、多候选、逐目标条件、治疗率公式等两种写法行为一致（见 6.2.1）；仍报错的键：状态旧通道 `scaling` / `output_scaling`、`transition_states`（退役）、`rate` 进不了参数的状态写 rate 族、越界 `uses`、`chain_link` 的 cap/floor |
| 跳伤系数缩放 | 不支持：持续伤害条目写 `scaling` / `output_scaling` 报错（v4.80），公式本身取施放者智力/武力 |
| `uses` | 抵御 / 警戒走引擎次数通道；v4.82 起增减伤八向 / 最终四向 / 会心 / 奇谋走框架账本（每作用一次扣 1，重施重置）；其它状态写了报错（不留死键） |
| `dispel` / `cleanse` 的 `target` | 支持（v4.80）：缺省 `SELF`；要作用于敌人直接写 `target`，不再必须包 `group` |
| 同一个战法的同类状态 | 相同 `state_id` 的多个条目可以各写不同的 `chance` / `effect_chance`（2026-12-13 实测不再报错）；同一组目标建议保持一致，避免误读 |
| DOT | 必须写 `continuous_damage_coefficient` |
| 增减伤 | `rate` 是正数幅度，方向由 `state_id` 决定；`*_down` 的幅度必须小于 1 |
| 最终减伤顺序 | 攻方先算；防方按来源类型 被动 → 阵法 → 兵种 → 指挥 → 主动/突击（同类型按施加先后）逐条相乘；警戒 / 伤害分担 / 伤害延后也是序列里的条目（见 5.2.6） |
| 伤害分担 `damage_share` | 必须写 `rate`（(0, 1]）且施加给队友；分担者按非伤害扣兵结算，不吃增减伤 |
| 伤害延后 `damage_deferral` | `rate` 必填且在 (0, 1) 内；`installments` ≥ 1；持有者阵亡 / 战斗结束时未结算部分作废 |
| 持有某状态时获得状态 `states_while_state` | 必须写 `while_state` 与非空 `states`（只支持 `state` 动作）；固定在行动开始的 DOT 结算之后判定 |
| 驱散 | 受 `removable` 与来源等级限制：主动/突击级只能移除主动/突击来源；缘分/装备状态不可移除 |
| `cooldown_rounds` | 非负整数；成功发动后进入冷却 |
| 概率 | `0/1` 不消耗随机数；三层概率相互独立 |
| 属性缩放 | `((属性 + a) / b) × c`，最终倍率不小于 0 |

### 9.4 常见错误

| 报错/现象 | 检查 |
|---|---|
| `未知战法` | 武将引用的 ID 是否真的在 `skill_library` 中 |
| `缺少 intelligence` | 有谋略伤害时，所有参战武将都要补智力 |
| `effects` 与 `damage/apply_states/recovery` 混用 | 只能选一种效果组织方式 |
| `effects` 写在 `PASSIVE` / `COMMAND` | 不报错、在战前准备结算（v4.81 起）；按教程约定改用静态 `apply_states` / `damage` 简写或 `triggers`，便于阅读 |
| `prepare_effects` 报错 | 是否同时写了 `preparation: "REQUIRED"` |
| `continuous_damage_coefficient` 缺失 | DOT 必须写跳伤系数 |
| 状态没有出现 | 检查 `chance` 是否为 0、目标是否合法，以及是否被洞察/免疫 |
| 状态出现但不生效 | 检查 `effect_chance`、是否被驱散，或该状态是否需要额外参数 |
| 目标不对 | 检查外层 `target`、逐效果 `target`，以及是否被 `group`/`conditional` 覆盖 |
| 战法完全没触发 | `ASSAULT` 是否命中、`ACTIVE` 是否被计穷、`PASSIVE/COMMAND` 是否使用触发器 |
| `未知状态键` / `未知治疗键` | 状态或治疗条目写错键名，或写了没有消费者的键（如状态条目上的 `stack_group`）；对照 5.1 与 6.2.1 |
| `已于 v4.81 随统一执行路径退役` | `transition_states` / `own_states` / `remove_states`——删除该键（预备转换由引擎自动完成） |
| `旧通道 scaling / output_scaling` | 状态条目的幅度旧通道已退役（v4.81）：幅度用 `rate_scaling`、概率用 `chance_scaling` / `effect_chance_scaling` |
| `持续伤害条目不支持 scaling / output_scaling` | 跳伤系数不按属性缩放（v4.80），删除该键 |
| `…的 uses 消费点未实装` | 该状态族没有生效次数消费点（当前支持：增减伤八向 / 最终四向 / 会心 / 奇谋 + 抵御 / 警戒），删除该键 |
| `不读取 rate_cap / rate_floor`（铁索连环） | 铁索的 `rate_scaling` 只作用于反馈因子，两个上限键删除（v4.80） |
| `state 动作不读取 scaling / output_scaling` | 动作路径没有旧通道缩放（v4.80），幅度用 `rate_scaling`、概率用 `chance_scaling` / `effect_chance_scaling` |
| `运行参数不读取 rate：rate_scaling / rate_cap / rate_floor 不生效` | 该状态的 `spec.rate` 落不进运行参数（刚毅 / 明策 / 锦囊 / 免疫 / 急救 / 休整 / 援护 / 持续伤害 / 无幅度普通状态），删除这些键；幅度键本身（`effect_chance` / `heal_coefficient` 等）不受影响 |
| `target: 必须是引擎目标模式`（写在 `damage` / `state` 动作上） | 动作目标用复数 `CHOOSE_N_RANDOM_ENEMIES`；单数 `CHOOSE_N_RANDOM_ENEMY` 只有 `group` 接受（v4.80 实测更正） |
| 分支条件 `side` / `owner_position` 报非法取值（v5.39 起解析期中文报错并列出合法取值） | `side` 只有 `ALLY` / `ENEMY` / `SELF`；`owner_position` 用 `COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`（此前写错静默恒真） |
| 分支写 `retarget: true` 后动作空转、甚至打到携带者自己 | `retarget: true` 解除「动作目标被强制为遍历目标」，此时动作**必须自己写 `target`**——不写的伤害 / 状态动作没有目标可打（空转）；`iterate: SELF` 时还会把无 `target` 的动作打到自己。要让**同一批目标**共享多步效果，模板用 `group` 包住、由组选目标（五兵之烈 / 6.3.1「按武器种类分支」示例口径；v5.39 实测教训） |

### 9.5 相关文件

- 武将基础资料与 `general_config.json`/`general_data.json`：[`CUSTOM_GENERALS.md`](CUSTOM_GENERALS.md)
- 回合判定顺序：[`ROUND_PHASES.md`](../../Guide/对战回合与阶段说明/ROUND_PHASES.md)
- 可运行样例：
  - `samples/custom_team_library.json`：战法库 + 武将库
  - `samples/two_phase_skill.json`：两段式准备
  - `samples/mixed_targets.json`：混合目标
  - `samples/activation_states.json`：发动率状态
  - `samples/nested_probability.json`：施加概率 + 生效概率









# 自定义战法教程

> 本文只讲**战法**。武将基础资料、`general_config.json` 与升级/进阶请看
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
> - 只有【三战】分类（`skills.json` / `generals.json` / `general_config.json` / `skill_config.json`）需要维护与向后兼容；
> - 单元测试优先用内联最小配置构造场景，不要依赖测试库条目的具体数值。

一个战法最基本的库结构如下：

```json
{
  "skill_library": {
    "demo_slash": {
      "name": "示例·裂阵斩",
      "type": "ACTIVE",
      "activation_rate": 0.4,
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

---

## 2. 战法顶层字段总览

| 字段 | 适用类型 | 说明 |
|---|---|---|
| `id` | 全部 | 战法 ID；库写法通常用对象键，内联写法必填 |
| `name` | 全部 | 显示名 |
| `type` | 全部 | `ACTIVE` / `ASSAULT` / `PASSIVE` / `COMMAND` / `TROOP` / `FORMATION` |
| `target` | 全部 | 默认目标模式；逐效果可覆盖 |
| `activation_rate` | ACTIVE / ASSAULT | 发动/追击概率，默认 `1.0`；TROOP/FORMATION 固定 100% |
| `preparation` | ACTIVE | `NONE`（默认）或 `REQUIRED` |
| `prepare_effects` | ACTIVE + `preparation: REQUIRED` | 准备前立即结算的第一段效果 |
| `damage` | 全部 | 伤害段；可对象或多段数组 |
| `apply_states` | 全部 | 状态数组；每个状态独立判定 |
| `recovery` | 全部 | 固定治疗量；按治疗率请用 `actions.recovery` |
| `effects` | ACTIVE / TROOP / FORMATION | 统一效果数组，按声明顺序执行 |
| `actions` | ACTIVE / ASSAULT / TROOP / FORMATION | 扩展动作：属性、偷取、分组、条件、额外普攻等 |
| `triggers` | 全部（尤其 PASSIVE / COMMAND） | 事件触发器：其他单位行动、回合开始/结束等 |
| `dispel` | 全部 | **驱散**：只移除增益（buff），`max` 限每个目标数量 |
| `cleanse` | 全部 | **净化**：只移除减益（debuff），`max` 限每个目标数量 |
| `transition_states`（旧写法 `own_states` / `remove_states`） | 全部 | **转换**：结束本战法自己施加的前置形态（如“预备→正式”）；不受 `removable`/等级限制 |
| `cooldown_rounds` | ACTIVE 等 | 成功发动后的冷却回合数 |
| `required_troop_type` | TROOP | 必填，要求全队使用该兵种 |
| `special_troop_id` | TROOP | 必填，自定义特殊兵种标识 |
| `applicable_troop_types` | FORMATION | 必填且非空，允许的兵种 |
| `scaling` | 全部 | 默认属性缩放；也可写在单个效果里 |
| `activation_bonus` / `chance_bonus` / `effect_chance_bonus` / `trigger_chance_bonus` / `rate_bonus` | 全部 | 进阶提供的每级加成，通常不需要手写 |

### 2.1 六种类型分别什么时候执行

| 类型 | 执行时机 | 能否准备 | 说明 |
|---|---|---|---|
| `ACTIVE` | 自己的行动 | 可以 | 主动战法；最常见 |
| `ASSAULT` | **普通攻击命中后** | 不可以 | 普攻被规避/免伤时不触发 |
| `PASSIVE` | 战前准备阶段一次 | 不可以 | 静态效果/触发器 |
| `COMMAND` | 战前准备阶段一次 | 不可以 | 全队指挥效果/触发器 |
| `TROOP` | 战前兵种阶段一次 | 不可以 | 每队最多 1 个，要求全队基础兵种一致 |
| `FORMATION` | 战前阵法阶段一次 | 不可以 | 每队最多 1 个，要求兵种匹配 |

> `PASSIVE` / `COMMAND` 顶层的 `actions` 当前不会在战前自动执行；这两类主要使用
> 静态 `apply_states` / `damage` 和 `triggers` 中的动作。`preparation` 只对
> `ACTIVE` 有意义。

---

## 3. `target`：战法打谁

`target` 可以写在战法外层，也可以写在单个 `damage` / `apply_states` / `effects`
项里；未写的效果沿用外层目标。

| 目标模式 | 含义 |
|---|---|
| `SELF` | 施法者自身 |
| `SINGLE_RANDOM_ENEMY` | 随机一名敌军 |
| `SINGLE_RANDOM_ALLY` | 随机一名友军（不含自己） |
| `SINGLE_RANDOM_TEAM` | 随机一名我军 |
| `FIXED_ALL_ENEMIES` | 全体敌军 |
| `FIXED_ALL_TEAM` | 全体我军（含自己） |
| `FIXED_ALL_ALLIES` | 全体友军（框架兼容写法） |
| `CHOOSE_N_RANDOM_ENEMY` | 随机 N 名敌军，用 `target_count` 指定 N |
| `CHOOSE_N_RANDOM_TEAM` | 随机 N 名我军，用 `target_count` 指定 N |
| `SINGLE_HIGHEST_<属性>_<ENEMY/ALLY/TEAM>` | 某属性最高的单体 |
| `SINGLE_LOWEST_<属性>_<ENEMY/ALLY/TEAM>` | 某属性最低的单体 |
| `ALL_SINGLE_ENEMY` | 全体敌军，每个目标独立判定状态概率 |
| `ALL_SINGLE_ALLY` / `ALL_SINGLE_TEAM` | 全体友军/我军，每个目标独立判定 |
| `SINGLE_HIGHEST_LOST_TROOPS_<ENEMY/ALLY/TEAM>` | 当前损失兵力最多 |
| `SINGLE_ENEMY_SPEED_BELOW_SELF` | 速度低于自身的一名敌军 |
| `ALL_ENEMIES_SPEED_BELOW_SELF` | 速度低于自身的每名敌军 |
| `TRIGGER_TARGET` | 触发器/突击继承的目标 |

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

> `ALL_SINGLE_ENEMY` 与 `FIXED_ALL_ENEMIES` 的差别：前者让每个目标分别判定状态，
> 更适合“每个敌人各自 50% 中缴械”；需要逐目标概率时优先用
> `apply_states[].chance` 或 `ALL_SINGLE_*`。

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
| `type` | `WEAPON` 兵刃（吃武力/统率）；`STRATEGY` 谋略（吃智力） |
| `coefficient` | 伤害率：`1.0` = 100%；`1.46` = 146% |
| `final_rate` | 该段伤害的最终增减伤；正数增加、负数减少 |
| `additive_damage` | 附加固定伤害（可选） |
| `additive_attribute` | 附加属性（可选） |
| `additive_ratio` | 附加属性比例（可选） |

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
  `SELF`，通常应显式写目标。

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
- `a` 可以为负数，小数会按 `ceil` 处理；
- 最终倍率最低为 0；概率类结果再 clamp 到 `[0, 1]`；
- 不写 `scaling` 时倍率为 1；
- `attribute` 还支持 `INTELLIGENCE_DIFFERENCE`：按当前伤害目标的双方智力差计算，
  公式仍为 `((智力差 + a) / b) × c`，可用于“受双方智力差影响”的伤害。

可写在顶层作为默认值，也可写在单个 `damage` / `apply_states` / `actions` 动作上。
`chance_scaling` / `effect_chance_scaling` / `output_scaling` 可分别控制施加概率、
状态生效概率和输出倍率。

> **“受智力影响”不等于 scaling**：`damage_type: "STRATEGY"` 表示谋略伤害公式使用
> 双方智力计算；普通“谋略伤害（伤害率154%，受智力影响）”不要写 `scaling`。
> 只有明确写“伤害率154%，额外受智力影响”（或“倍率额外受X影响”）时，才表示
> 伤害倍率需要按属性缩放，并需要给出 `a` / `b` / `c` 基准。

#### 4.4.1 【格外重要】“受属性影响”的语义判定与缩放参数约定

这一节是历次实装中**最容易出错的地方**，写战法前必须逐条核对：

**一、伤害率的“受属性影响”只决定伤害类型，不代表缩放。**

| 权威描述原文 | 含义 | JSON 写法 |
|---|---|---|
| 伤害（100%，**受智力影响**） | **谋略伤害**：伤害公式取攻防**双方智力** | `damage_type: "STRATEGY"`，**不配 `scaling`** |
| 伤害（100%，**受武力影响**） | **兵刃伤害**：伤害公式取攻方**武力** / 防方**统率** | `damage_type: "WEAPON"`，**不配 `scaling`** |
| 伤害（100%，受智力影响，**额外受智力影响**） | 谋略伤害，且伤害倍率按智力缩放 | `damage_type: "STRATEGY"` **+ `scaling`** |

公式出处见 `Guide/伤害、伤兵和回复公式/伤害公式.md`：属性伤害 =
进攻方属性 × [MAX(攻方等级−20, 0)/50 + 1] − 防守方属性 × [MAX(防方等级−20, 0)/50 + 1]；
兵刃取攻武/防统，谋略取攻防双方智力。持续伤害（DOT）同理：灼烧/水攻/中毒/沙暴
天然取双方智力（STRATEGY），溃逃取攻武/防统（WEAPON），叛逃按攻方武力与智力
动态选路——这些都不需要也不能配 `scaling`。

**二、增减伤倍率、状态施加概率、状态触发概率与伤害规则相反。**

这三类默认**不参与任何计算**（倍率恒为 1、概率恒为配置值），因此权威描述中只要
出现“受属性影响”字样，就表示它们**需要按属性缩放**，必须配置 `scaling`
（或对应的 `chance_scaling` / `effect_chance_scaling` / `rate_scaling`）。
例如“受到的伤害降低40%，随智力提升”、“施加概率55%，受智力影响”都要配。

**三、【严禁编造】需要缩放时，缩放参数（a/b/c）没有默认值，必须向用户问清。**

确认某处需要缩放后，`a` / `b` / `c` 基准值**没有任何默认取值**，
绝不允许凭经验或惯例随意填写。历史上“伤害率是否缩放不问、缩放参数不问”
已多次造成实装与描述不一致的返工。正确做法：先向用户确认缩放影响属性与
a/b/c 基准，再写入配置。参考示例：机鉴先识的施加概率缩放
`{"attribute": "INTELLIGENCE", "a": 495, "b": 495, "c": 1}`（智力 495 时
概率翻倍）即来自用户明确给定。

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
| `duration` | 在 `actions.state` 中表示持续时间，可写数字或 `[2,3]` 随机 |
| `rate` | 增减伤/发动率等状态的正数幅度，方向由 `state_id` 决定 |
| `damage_type` | `arena_*` 增减伤状态可选限定 `WEAPON` / `STRATEGY` |
| `continuous_damage_coefficient` | 持续伤害状态必填的跳伤系数 |
| `scaling` | 状态幅度/概率的缩放（按具体状态解释） |
| `chance_scaling` / `chance_cap` | 施加概率的缩放与上限 |
| `bonus` | 仅 `actions.state`：按进阶数或目标状态增加施加概率，见 5.1.1 |
| `target_names` | 仅对名单中的武将名施加（如太平道法的黄巾名单 `["张角", "张宝", "张梁"]`）；配合 `group` + `conditions.owner_position` 可实现“黄巾主将携带时黄巾副将也受益”一类判定 |
| `effect_chance_scaling` / `effect_chance_cap` | 生效概率的缩放与上限 |
| `max_stacks` / `stack_mode` | 叠加上限与叠加方式：`refresh` / `accumulate` / `instance` |
| `removable` | 是否允许被净化/驱散/转移移除：`true` / `false`；**省略时按状态来源战法类型推导**（主动/突击/指挥 = `true`，兵种/阵法/被动 = `false`，装备/缘分/来源未知 = `false`） |
| `priority` / `loss_conditions` | 状态优先级与显性失去条件（进阶用法） |

> **状态移除规则（2026-11）**
>
> 0. 四个动作语义**互不重叠**：
>    **驱散**（`dispel`）只作用于增益；**净化**（`cleanse`）只作用于减益；
>    **转换**（`transition_states`）只结束本战法自己施加的前置形态；
>    **转移**（`transfer`）把状态从一名持有者移动到另一名。无分类状态（如属性修饰）既不可驱散也不可净化。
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
> 5. `transition_states`（旧写法 `own_states` / `remove_states`）是**转换**：只结束“同一战法 + 同一施法者”施加的状态
>    （如“水攻(预备) → 水攻”），不参与上面的跨战法规则。
> 6. 移除请求统一交给引擎 `StateRemovalCoordinator` 裁决（框架层 adapter 最后注册，俘虏/破坏等保护优先）；
>    事件类型：`STATE_REMOVED`（驱散/净化）、`STATE_TRANSITIONED`（转换）、`STATE_TRANSFERRED`（转移），
>    payload 均带 `removal_reason`。`removable` 是状态实例自身的字段（施加时写入）。
> 7. **特殊状态口径**（2026-11）：**捕获**不可被驱散/净化；**破坏、伪报、威慑**按普通状态规则（第 1~3 条）判定。
>    旧 `ORDINARY_CLEANSE` 入口不再对伪报/威慑做特殊放行/拒绝；框架只产生 `dispel` / `cleanse`。

**三层概率**：

```text
战法发动（activation_rate）
  × 状态施加（chance）
  × 状态生效（effect_chance）
```

例如 `activation_rate: 0.5`、`chance: 0.5`、`effect_chance: 0.5` 的缴械，
单次行动被封锁的理论概率为 `12.5%`。三层相互独立，各自消耗随机数；`0/1`
边界不消耗随机数。

#### 5.1.1 `bonus`：条件施加概率（仅 `actions.state`）

`bonus` 是一个**对象数组**，用于在基础 `chance` 上追加条件概率。它只支持
`actions` 中的 `state` 动作；`apply_states` / `effects` 的状态不做逐目标
bonus 判定，配置后会直接报错。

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
      "required_owner_position": "COMMANDER",
      "stack_mode": "ONCE"
    },
    {
      "source": "TARGET_STATE",
      "state_id": "flood",
      "amount": 0.2,
      "required_owner_position": "COMMANDER",
      "stack_mode": "ONCE"
    }
  ]
}
```

最终施加概率（对每个目标分别计算）：

```text
chance × chance_scaling
+ chance_bonus × 武将进阶数
+ Σ bonus.amount
→ chance_cap → clamp 到 [0, 1]
```

| 字段 | 说明 |
|---|---|
| `source` | `ADVANCEMENT`：按武将进阶数加成；`TARGET_STATE`：按**被施加状态的目标**当前持有的状态加成 |
| `amount` | 每条加成的数值，`0.2` = 20 个百分点；必须是非负数值 |
| `state_id` | 仅 `TARGET_STATE` 必填；检查目标身上的该状态 |
| `required_owner_position` | 可选：`COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`；只让满足位置的施法者计入该条 bonus |
| `stack_mode` | 仅 `TARGET_STATE`：`ONCE`（默认，有任意层只加一次）/ `PER_STACK`（每层各加一次） |

规则：

- `ADVANCEMENT` 的“进阶”是武将进阶数（`advancement_stars`），**不是星级**；
  `STAR` 不是兼容别名，会报错；
- `TARGET_STATE` 检查的是当前 `state` 动作的目标，而不是施法者自身；
  只统计当前生效的状态实例，被压制/失效的层不计入；
- 多条 `TARGET_STATE` 可以叠加。例如目标同时有沙暴和水攻时，两个
  `+0.2` 会合计 `+0.4`；
- 同一种状态的多层默认值 `ONCE` 只加一次；需要“每层都加”时写
  `PER_STACK`；
- `bonus` 只调整**状态施加概率**，不扩展伤害缩放、等级加成或其他概率；
- 每条 bonus 必须是对象，不支持字符串简写，例如 `"ADVANCEMENT:0.02"`。

> 五雷轰顶的主将状态加成就是这一机制：基础 30% 震慑，每点进阶 +2%，
> 主将时目标每有一种水攻/沙暴再 +20%。

### 5.2 常用状态速查

| 分类 | `state_id` |
|---|---|
| 持续伤害（必须写 `continuous_damage_coefficient`） | `burn` 灼烧、`flood` 水攻、`poison` 中毒、`rout` 溃逃、`sandstorm` 沙暴、`rebellion` 叛逃 |
| 控制 | `silence` 技穷、`disarm` 缴械、`confusion` 混乱、`weakness` 虚弱、`healing_ban` 禁疗、`taunt` 嘲讽、`provoke` 挑拨、`stun` 震慑、`false_report` 伪报、`equipment_disable` 破坏、`capture` 捕获、`intimidation` 威慑 |
| 增益/功能 | `first_aid` 急救、`recuperation` 休整、`first_strike` 先攻、`sure_hit` 必中、`evasion` 规避、`barrier` 抵御、`insight` 洞察、`combo` 连击、`counterattack` 反击、`vigilance` 警戒、`defense_pierce` 完整破阵、`defense_pierce_rate` 部分破阵（`rate`）、`weapon_lifesteal` 倒戈、`strategy_lifesteal` 攻心 |
| 增减伤 | `arena_outgoing_up` 造成伤害增加、`arena_outgoing_down` 造成伤害降低、`arena_incoming_up` 受到伤害增加、`arena_incoming_down` 受到伤害降低 |
| 最终增减伤 | `arena_final_up` / `arena_final_down` / `arena_final_incoming_up` / `arena_final_incoming_down` |
| 发动率 | `arena_activation_up` / `arena_activation_down`（配合 `rate`） |

持续伤害类型的伤害性质：`burn` / `flood` / `poison` / `sandstorm` / `rebellion`
偏谋略，`rout` 偏兵刃；具体以引擎当前状态定义为准。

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
  "rate": 0.5,                     // 治疗率 50%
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
- 伤害在施加时冻结，之后使用固定值；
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
  按施加时刻的属性**冻结**，后续属性变化不影响；
- 转换时机在持有者**行动开始、持续结算之前**（`mark_action_start` 之前）：
  第 N 回合获得 X 的目标当回合行动时就结算第一次 DOT / 第一次治疗；
- 若第 N 回合行动开始时“X（预备）”已被移除，则**不获得** X（只有施加它的战法自己可以转换它，见 `transition_states`）；
- “X（预备）”是独立状态（`X_prepared`），持续伤害类按减益、休整类按增益
  归类；默认 `removable` 随来源类型推导，只有施加它的战法自己能用
  `transition_states` 转换。

预备形态 JSON（以第 2 回合水攻为例）：

```jsonc
{
  "state_id": "flood",
  "prepared": true,
  "convert_round": 2,
  "expires_round": 5,
  "continuous_damage_coefficient": 0.72,
  "scaling": { "attribute": "INTELLIGENCE", "a": 250, "b": 350, "c": 1 }
}
```

- 也可以直接把 `state_id` 写成 `flood_prepared`（等价 `prepared: true`）；
- `prepared` 目前支持六种持续伤害 `burn` / `flood` / `poison` / `rout` /
  `sandstorm` / `rebellion`，以及恢复状态 `recuperation`；`convert_round`
  必填（≥1）；
- 转换出的持续状态持续 `expires_round` 回合，从转换回合起算（第 N 回合
  行动即结算第一次 DOT）；转换出的休整同理从第 N 回合行动开始治疗；
- 官方示例：于吉「兴云布雨」（`xing_yun_bu_yu`，第 2 回合敌军全体 5 回合
  水攻）、左慈「金丹秘术」（`jin_dan_mi_shu`，前 2 回合 35% 规避 +
  第 3 回合起我军全体休整到战斗结束）。

### 5.5 治疗、驱散、净化与转换

固定治疗量：

```jsonc
"recovery": [150]                 // 请求恢复 150；实际受缺失兵力/伤兵池/禁疗限制
```

按治疗率动态计算（推荐用于有属性的治疗）：

```jsonc
{
  "type": "recovery",
  "rate": 2.56,
  "attribute": "INTELLIGENCE",
  "source_troops": "CASTER",
  "target": "SINGLE_LOWEST_TROOPS_TEAM"
}
```

驱散 / 净化 / 转换：

```jsonc
"dispel": { "max": 2 }                       // 驱散：每个目标最多移除 2 个增益
"cleanse": { "max": 2 }                      // 净化：每个目标最多移除 2 个减益
"transition_states": ["flood_prepared"]      // 转换：结束本战法自己的“水攻(预备)”
```

- **驱散**（`dispel`）只作用于增益，**净化**（`cleanse`）只作用于减益；两者都受 `removable` 与来源等级限制（见 5.1 末尾规则表）。
- 旧写法 `dispel: { "side": "buff" | "debuff" }` 仍能解析：`buff` 等价于 `dispel`，`debuff` 自动映射为 `cleanse`；新战法请直接写两个独立字段。
- `cleanse` 里写 `side` 会报错（净化天然只作用于减益）。
- `transition_states`（旧写法 `own_states` / `remove_states`）只结束**同一战法 + 同一施法者**施加的前置形态，用于“预备→正式”这类生命周期转换；不检查 `removable`，也不受来源等级限制。
- 执行顺序固定为：伤害 → 状态 → 治疗 → **驱散 → 净化** → 转换 → 转移。
- 缘分、装备来源的状态任何情况下都不能被移除；属性修饰等无正负分类的状态不会被驱散/净化。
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
    "rate": 0.5,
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

- 只有 `ACTIVE` / `TROOP` / `FORMATION` 支持 `effects`；
- `effects` 按数组顺序执行；目标相同的连续效果会合并目标选择；
- 目标不同的效果各自选目标，某一组没有合法目标只跳过该组；
- `effects` 不能与旧式 `damage` / `apply_states` / `recovery` 混用；
- 不写 `target` 的效果沿用外层 `target`；
- `chance` / `final_rate` / `removable` 按每个效果独立生效。

### 6.2 旧式写法与 `effects` 的差别

不使用 `effects` 时，`damage` / `apply_states` / `recovery` 的固定顺序是：

```text
伤害 → 状态 → 治疗
```

因此“先加状态再打伤害”必须使用 `effects`；只加一个状态再打伤害，旧式写法通常也够用。
旧式写法也支持在每个 `damage` / `apply_states` 项上单独写 `target`。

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

| type | 用途 |
|---|---|
| `damage` | 单段伤害，`damage_type` 指定兵刃/谋略 |
| `state` | 施加状态；支持 `uses` / `rate` / `duration` / `max_stacks` / `stack_mode` / `chance` / `bonus` |
| `recovery` | 固定治疗或 `rate` + `attribute` 按治疗率 |
| `attribute` | 固定值/百分比属性修改；`mode` 可取 `flat` / `percent` |
| `steal` | 从目标偷取属性并加给施法者；`attributes` 可多选；可写 `recipient` 指定收益目标（如 `SINGLE_LOWEST_DEFENSE_TEAM`），此时按总量单实例结算 |
| `transfer` | 把状态从来源单位转移到接收单位：`source` 指定被转移方、`target` 指定接收方；`state_ids` 按状态 ID 精确筛选或 `side: "buff"/"debuff"` 按正负分类筛选（二选一）；`kinds: [1,2]` 从命中种类中随机抽取；`duration` 为转移后持续回合（默认 1） |
| `group` | 先选目标，再对每个目标执行内部 `actions`；`chance` + `chance_scaling` / `chance_cap` 可做“N% 概率（受属性影响）整组判定”；嵌套在 group 内时可写 `inherit_target: true` 省略 `target`，直接沿用外层目标（用于同一目标的整组概率判定） |
| `repeat` | 随机执行 `min`–`max` 次内部动作 |
| `repeat_per_dot_type` | 按 `side`（`ENEMY` / `TEAM`）方全体存活单位持有的持续伤害状态**类别数**重复执行内部动作（灼烧/水攻/中毒/溃逃/沙暴/叛逃六类去重计数，为 0 不执行）。示例「兴云布雨」：敌军每有一类持续伤害，治疗我军单体并独立判定 10% 规避 / 10% 战斗属性 / 1 次抵御 |
| `conditional` | 遍历 `iterate`，按 `branches` 顺序命中第一个分支 |
| `advantage_state` | 按行动者属性高于多少名敌军叠层；支持互斥分支、独立分支与无层数兜底 |
| `dispel` | **驱散增益**：只移除 buff（受 `removable` 与来源等级限制） |
| `cleanse` | **净化减益**：只移除 debuff（受 `removable` 与来源等级限制） |
| `copy_state` | 复制触发器来源的状态到新目标 |
| `normal_attack` | 额外普通攻击；可指定 `TRIGGER_TARGET` / 速度条件目标 |
| `cancel_active_skill` | 取消当前正在尝试发动的主动战法；通常配合 `ACTIVE_SKILL_READY` 使用 |

动作目标规则：

- `damage` / `state` / `recovery` / `attribute` / `steal` 不写 `target` 默认是 `SELF`；
- `group` 必须写 `target`，内部动作强制使用组目标（`inherit_target: true` 时除外——沿用外层强制目标）；
- `conditional` 必须写 `iterate`，分支内动作使用当前遍历目标；分支可写
  `retarget: true` 让分支动作不受遍历目标限制、各自选目标（例如火烧连营
  在遍历自身的分支里对 `SINGLE_RANDOM_ENEMY` 施加灼烧）；
- `repeat` / `repeat_per_dot_type` 自己不带目标，内部动作各自选目标；
- `normal_attack` 不写目标时交给普通攻击系统选目标，可用 `TRIGGER_TARGET` 继承突击目标；
- `TRIGGER_TARGET` 只在有触发器/突击继承目标时有效。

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
        "has_state": "burn",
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
      "has_state": "sandstorm",
      "actions": [
        { "type": "state", "state_id": "stun", "duration": 1 }
      ]
    },
    {
      "has_state": "flood",
      "actions": [
        { "type": "state", "state_id": "stun", "duration": 1 }
      ]
    }
  ]
}
```

- `has_state` 每个分支只判断一个状态；多个状态是“或”关系时写多个分支；
- 分支按声明顺序匹配，命中第一个分支后停止；
- `conditional` 内部动作默认作用于当前遍历目标；
- 需要遍历敌军全体时，把 `iterate` 改成 `ALL_ENEMIES`；
- 这类额外效果可以继续使用 `damage` / `state` / `recovery` / `group` 等动作；
- 如果只是“目标有某状态时提高施加概率”，不要拆成多个 `conditional` 分支，
  应在 `actions.state.bonus` 中使用 `source: "TARGET_STATE"`（见 5.1.1），
  这样水攻/沙暴可以相加，而且每个目标独立计算。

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
          "duration": 1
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
- 转移按“先施加、后移除”执行：接收方准入失败（免疫等）时保留来源状态；
- `transfer` 只搬移可移除的状态（缘分状态不可转移），失效中的状态不参与；
- `steal` 带 `recipient` 时每个目标仍分别失去 `amount`，接收者一次性获得总量；
  `scaling` 仍按施法者属性计算；
- 不写 `recipient` 时 `steal` 行为不变（收益逐目标加给施法者）。

### 6.4 `triggers`：在其他单位行动时触发

触发器写在战法顶层，是 `PASSIVE` / `COMMAND` 实现“经天纬地、威武并昭”这类效果的
主要方式。

常用事件：

| `event` | 触发时机 |
|---|---|
| `BATTLE_START` | 战前准备结束后 |
| `ROUND_START` | 每回合开始 |
| `PREPARE_SKILL_START` | 准备战法发动成功、准备第一段结算前 |
| `ACTIVE_SKILL_READY` | 主动战法发动判定成功、效果结算前 |
| `ACTIVE_SKILL_ACTIVATED` | 主动战法发动后/准备战法开始准备时 |
| `ALLY_SKILL_ACTIVATED` | 旧事件：友军发动主动/突击战法后 |
| `ALLY_CONTROL_APPLIED` | 友军被施加控制时 |
| `ALLY_NORMAL_ATTACK` | 旧事件：友军造成或受到普通攻击后 |
| `NORMAL_ATTACK_DEALT` | 普通攻击结算后（攻击者） |
| `NORMAL_ATTACK_RECEIVED` | 普通攻击结算后（被攻击者） |
| `NORMAL_ATTACK_INCOMING` | 即将受到普攻，目标锁定后、规避/抵御之前 |
| `DAMAGE_DEALT` | 伤害结算后（伤害来源） |
| `DAMAGE_RECEIVED` | 伤害结算后（受伤者） |
| `ALLY_ACTION_START` | 友军行动开始前 |
| `UNIT_ACTION_START` / `UNIT_ACTION_END` | 任意单位行动开始/结束 |
| `SELF_ACTION_START` / `SELF_ACTION_END` | 当前行动者行动开始/结束 |
| `ALLY_ACTION_END` | 友军行动结束 |
| `ENEMY_COMMANDER_BEFORE_ACTION` | 敌方主将行动前 |
| `ROUND_END` | 每回合结束 |

触发器字段：

```jsonc
{
  "event": "ALLY_SKILL_ACTIVATED",
  "conditions": {
    "skill_types": ["ACTIVE", "ASSAULT"],
    "source_owner": "SELF",
    "source_carried_only": true,
    "owner_position": "COMMANDER",
    "min_round": 1,
    "max_round": 8,
    "normal_attack_roles": ["DEALT", "RECEIVED"],
    "target_side": "ENEMY",
    "source_has_state": "jun_ling",
    "source_not_has_state": null
  },
  "chance": 0.7,
  "chance_scaling": { "attribute": "INTELLIGENCE", "a": 1853, "b": 1853, "c": 1 },
  "chance_cap": 0.85,
  "once_per_round": false,
  "max_fires": 4,
  "interval": 2,
  "use_source_as_actor": false,
  "actions": [],
  "failure_actions": [],
  "on_max_fires_actions": [],
  "per_target_max_fires": 5,
  "per_target_actions": []
}
```

- `chance` 是触发器概率；`chance_scaling` / `chance_cap` 用于属性缩放与封顶；
- `max_fires` / `per_target_max_fires` 限制总触发次数/每目标次数；
- `once_per_round` 限制每回合一次；`interval` 控制间隔；
- `conditions` 还可使用 `source_has_state` / `source_not_has_state` 检查事件来源；
- 触发器动作在 `actions` 中按顺序执行，可用 `actions` 的全部动作类型。

新事件的主体条件：

```jsonc
{
  "event": "DAMAGE_RECEIVED",
  "conditions": {
    "subject_side": "ALLY",       // SELF / ALLY / TEAM / ENEMY
    "subject_scope": "SINGLE",    // SINGLE / GROUP / ALL
    "subject_position": "COMMANDER",
    "counterpart_side": "ENEMY",  // 可选
    "skill_slot": "CARRIED",      // INHERENT / CARRIED
    "damage_source_types": ["NORMAL_ATTACK", "SKILL"]
  }
}
```

- `SELF` 表示触发器拥有者自己；
- `ALLY` 表示友军，**不包含自己**；
- `TEAM` 表示我军，**包含自己**；
- `ENEMY` 表示敌军；
- `subject_scope` 只表示观察集合；`GROUP` / `ALL` 仍然按单位逐个触发，不会聚合；
- `subject_position` 仅在 `SINGLE` 时有效，可取 `COMMANDER` / `NOT_COMMANDER`；
- `NORMAL_ATTACK_INCOMING` 在规避/抵御之前触发；如果后续动作转移了目标，原目标不会消耗本次普攻的规避/抵御；
- `DAMAGE_*` 是伤害结算后事件，普通攻击伤害也会触发；
- 同时配置 `NORMAL_ATTACK_*` 和 `DAMAGE_*` 时，两者分别触发，不做跨事件去重；
- 旧字段 `source_owner`、`source_slots`、`source_carried_only`、`normal_attack_roles`、`target_side` 继续兼容。

准备战法的事件顺序：

```text
PREPARE_SKILL_START
→ ACTIVE_SKILL_READY
→ ACTIVE_SKILL_ACTIVATED
→ prepare_effects
→ 下一次行动真正结算最终效果
```

准备战法真正结算最终效果时不会再次触发 `ACTIVE_SKILL_ACTIVATED`。

---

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
- 不能写 `activation_rate` / `preparation` / `cooldown_rounds`（固定战前 100% 结算）；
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

主动战法在自己的行动阶段发动，`activation_rate` 控制发动概率：

```json
{
  "id": "demo_active",
  "name": "示例·裂阵斩",
  "type": "ACTIVE",
  "activation_rate": 0.4,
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

`preparation: "REQUIRED"` 表示本次行动先进入准备，下一次自己的行动直接发动：

```json
{
  "id": "demo_prepared",
  "name": "示例·蓄势破军",
  "type": "ACTIVE",
  "activation_rate": 0.35,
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

### 7.7 带准备效果的准备战法（两段式）

`prepare_effects` 描述“发动当回合立即结算的第一段”，原来的
`damage` / `apply_states` / `recovery` 描述准备完成后的第二段：

```json
{
  "id": "demo_two_phase",
  "name": "示例·先声夺人",
  "type": "ACTIVE",
  "activation_rate": 0.6,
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

突击战法只在普通攻击**命中后**触发；`activation_rate` 是追击概率：

```json
{
  "id": "demo_assault",
  "name": "示例·追击",
  "type": "ASSAULT",
  "activation_rate": 0.35,
  "target": "SINGLE_RANDOM_ENEMY",
  "damage": {
    "type": "WEAPON",
    "coefficient": 0.9
  }
}
```

要点：

- 普通攻击被规避/免伤时不会触发；
- `ASSAULT` 不能准备；
- 可用 `TRIGGER_TARGET` 继承本次普通攻击的目标；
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
  "activation_rate": 1.0,
  "effects": [
    {
      "type": "state",
      "state_id": "first_aid",
      "rate": 0.5,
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
  { "state_id": "first_aid", "rate": 0.5, "expires_round": 2,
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

- `effects` 只能用于 `ACTIVE` / `TROOP` / `FORMATION`；
- 每个效果独立选目标、独立判定 `chance`；目标不同的组不会合并；
- 目标相同的连续效果只选一次目标；
- 某一组没有合法目标时只跳过该组，不会让整个战法失败；
- `effects` 不能和旧式 `damage` / `apply_states` / `recovery` 混用。

> 可运行样例：`samples/mixed_targets.json`。

### 8.2 其他单位发动战法时触发：经天纬地

「经天纬地」是 `COMMAND` 战法，但它不在战前直接结算全部效果；它监听
`ALLY_SKILL_ACTIVATED`，在友军发动主动/突击战法后触发。

下面是与现有数据结构一致的简化示例：

```json
{
  "id": "demo_jing_tian_wei_di",
  "name": "示例·经天纬地",
  "type": "COMMAND",
  "target": "SELF",
  "triggers": [
    {
      "event": "ALLY_SKILL_ACTIVATED",
      "conditions": {
        "skill_types": ["ACTIVE", "ASSAULT"]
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
      "event": "ALLY_SKILL_ACTIVATED",
      "conditions": {
        "skill_types": ["ACTIVE"],
        "source_owner": "SELF",
        "source_carried_only": true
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
              "stack_group": "jing_tian_lifesteal"
            }
          ]
        }
      ]
    }
  ]
}
```

逐段理解：

1. 事件范围：`ALLY_SKILL_ACTIVATED` 只在友军（不含自己以外的随机目标）发动
   `ACTIVE` / `ASSAULT` 后检查；
2. `conditions.skill_types` 过滤战法类型；不写表示不按类型过滤；
3. `chance` 是触发器概率；`chance_scaling` 用智力计算倍率，`chance_cap` 封顶；
4. 第一个触发器的动作是单体谋略伤害；
5. 第二个触发器要求“来源是自身、且来源是携带战法”，然后随机选择 2 名我军获得
   谋略吸血；
6. `source_owner: "SELF"` 表示事件来源必须是当前战法拥有者；`source_carried_only`
   排除自带战法；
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
              "actor_position": "COMMANDER",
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
  `actor_position = "COMMANDER"` 的分支会执行，给自身叠加永久速度；
- `chance_scaling` 的 `SPEED_DIFFERENCE` 是触发器双方速度差，只有该类触发器支持。

### 8.4 其他“其他单位行动”触发器

| 需求 | 推荐事件 / 条件 |
|---|---|
| 友军发动主动/突击后 | 旧事件 `ALLY_SKILL_ACTIVATED` + `skill_types` |
| 准备战法开始准备 | `PREPARE_SKILL_START` |
| 主动战法即将发动 | `ACTIVE_SKILL_READY` |
| 发动主动战法后 | `ACTIVE_SKILL_ACTIVATED` |
| 造成/受到伤害后 | `DAMAGE_DEALT` / `DAMAGE_RECEIVED` |
| 友军被控制时反制 | `ALLY_CONTROL_APPLIED` |
| 友军普攻造成/受到伤害后 | 旧事件 `ALLY_NORMAL_ATTACK` + `normal_attack_roles` |
| 普通攻击造成/受到 | `NORMAL_ATTACK_DEALT` / `NORMAL_ATTACK_RECEIVED` |
| 即将受到普通攻击 | `NORMAL_ATTACK_INCOMING` |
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

## 9. 添加、运行与自检

### 9.1 放入文件

把战法对象放进 `data/skills.json`（三战）或 `data/test_skills.json`（测试）的
`skill_library`：

```json
{
  "skill_library": {
    "demo_active": {
      "name": "示例·裂阵斩",
      "type": "ACTIVE",
      "activation_rate": 0.4,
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
| `effects` 类型限制 | 仅 `ACTIVE` / `TROOP` / `FORMATION` |
| `preparation` 类型限制 | 仅 `ACTIVE` |
| `prepare_effects` | 只能配合 `preparation: "REQUIRED"`，且不解析 `actions` |
| `TROOP` / `FORMATION` | 固定战前 100% 结算，不能写 `activation_rate` / `preparation` / `cooldown_rounds` |
| `TROOP` 准入 | 全队基础兵种一致；必须有 `required_troop_type` 和 `special_troop_id` |
| `FORMATION` 准入 | 全队兵种都必须在 `applicable_troop_types` 中 |
| `ASSAULT` | 只在普攻命中后触发 |
| `PASSIVE` / `COMMAND` 顶层 `actions` | 当前不自动执行；使用 `triggers[].actions` |
| 同一个战法的同类状态 | 相同 `state_id` 应使用相同的 `chance` / `effect_chance`，避免构建报错 |
| DOT | 必须写 `continuous_damage_coefficient` |
| 增减伤 | `rate` 是正数幅度，方向由 `state_id` 决定；`*_down` 的幅度必须小于 1 |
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
| `effects` 用在 `PASSIVE` | 改用静态 `apply_states` 或 `triggers` |
| `prepare_effects` 报错 | 是否同时写了 `preparation: "REQUIRED"` |
| `continuous_damage_coefficient` 缺失 | DOT 必须写跳伤系数 |
| 状态没有出现 | 检查 `chance` 是否为 0、目标是否合法，以及是否被洞察/免疫 |
| 状态出现但不生效 | 检查 `effect_chance`、是否被驱散，或该状态是否需要额外参数 |
| 目标不对 | 检查外层 `target`、逐效果 `target`，以及是否被 `group`/`conditional` 覆盖 |
| 战法完全没触发 | `ASSAULT` 是否命中、`ACTIVE` 是否被计穷、`PASSIVE/COMMAND` 是否使用触发器 |

### 9.5 相关文件

- 武将基础资料与 `general_config.json`：[`CUSTOM_GENERALS.md`](CUSTOM_GENERALS.md)
- 回合判定顺序：[`ROUND_PHASES.md`](../../Guide/对战回合与阶段说明/ROUND_PHASES.md)
- 可运行样例：
  - `samples/custom_team_library.json`：战法库 + 武将库
  - `samples/two_phase_skill.json`：两段式准备
  - `samples/mixed_targets.json`：混合目标
  - `samples/activation_states.json`：发动率状态
  - `samples/nested_probability.json`：施加概率 + 生效概率









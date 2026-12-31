# 自定义武将教程

> 本文只讲**武将**。战法的字段、八种战法类型和复杂触发器请看
> [`CUSTOM_SKILLS.md`](CUSTOM_SKILLS.md)。
>
> 目标：只改 JSON，不写 Python，就能把一个三战武将加入主库，并让它出现在
> 命令行和网页武将库中。

---

## 1. 文件分工和一条数据流

新增武将需要认识的文件（v4.98，2026-12-13 起配置二次分离）：

| 文件 | 用途 | 分发方式 |
|---|---|---|
| `data/generals.json` | 三战主库武将的**基础资料**：姓名、基础属性、成长、适性、自带/携带战法 | 随库 |
| `data/general_config.json` | 武将的**库元数据**（v4.65 迁入：简介、来源标签、「自定义」标记等；v5.41 起不含立绘 image）；**不含任何对战字段** | 随库/更新包 |
| `data/general_data.json` | 武将的**对战状态**（等级、进阶、自由属性点、典藏/动态、兵种、兵种宝物、自带选择、位置/兵力/士气）+ 展示立绘地址 `image`（v5.41 迁入，为空时推导默认）；**纯本地**，`.gitignore`、更新永不触碰 | 只在本地 |
| `data/test_team_config.json` | 测试阵容条目（`__team` uid 整条，samples 内联武将）；网页端用不到 | 随库 |
| `data/test_generals.json` | 测试分类武将；三战示例不使用它 | 按分类选择 |

加载流程（合并发生在 `load_general_configs`，对调用方透明）：

```text
data/generals.json 的 general_library
        +
data/general_config.json 的 general_configs（元数据，按同一个 ID 合并）
        +
data/general_data.json 的 general_data（对战状态，按同一个 ID 合并）
        +
data/test_team_config.json 的 team_configs（测试阵容条目，整条）
        ↓
武将目录 / 队伍配置 / UnitRuntime
```

- 各文件都用**同一个武将 ID** 关联，例如 `demo_sp_ma_chao`；
- `generals.json` 顶层 `library_group.id = "main"`、`label = "三战"`；文件只存
  **战斗作用字段**——简介、来源标签、立绘、「自定义」标记等元数据在
  `general_config.json` 的同 ID 条目里（v4.65 迁入），等级/加点等对战状态在
  `general_data.json`（v4.98 迁入）；
- 自创武将：在 config 条目写 `"library_group": "custom"` 拆入网页「自定义」
  分类，并写 `"source_title": "自定义"`；
- `test_generals.json` 使用 `library_group.id = "test"`、`label = "测试"`；测试库
  条目仍带旧式元数据字段，读取时「config 优先、条目回退」；
- 不要直接修改 `battle_arena/data_store.py` 的合并逻辑，除非你在增加新的数据分类。

> config 有元数据、data 没有对战条目时（例如更新包带来的新武将），对战状态按
> **1 级裸将**兜底：0 进阶、无典藏/动态、无加点、无兵种、士气 100（v4.98 口径）。
> 要给武将配等级和自由点，在网页端操作即可（写入 data 文件）。

v5.39（2026-12-28）入库的两名新武将可作「自定义」组的现成参照：**刘秀** `liu_xiu`（汉，统御 7，骑S 盾A 弓A 枪S 器械A，初始〔武/智/统/速/政/魅〕89/95/80/92/90/90、成长〔同序〕1.80/2.35/1.87/1.38/1.88/1.66，自带大陨石术）与 **ST曹彰** `st_cao_zhang`（魏，统御 6，骑S 盾B 弓S 枪A 器械C，初始〔同序〕98/65/91/96/58/50、成长 2.16/0.65/1.87/1.68/0.50/0.43，自带五兵之烈）——两人 `general_config.json` 条目均写 `source: "custom"` / `sources: ["custom"]` / `source_title: "自定义"` / `library_group: "custom"` 归「自定义」组（刘秀 2026-12-29 用户裁决改归自定义组——用户自定义武将；ST曹彰来自率土之滨）；两人典藏 / 动态均未开放、默认兵种骑兵、立绘占位。两组条目的键形不同：三战组条目（以徐庶 `xu_shu` 为参照）照组规携带 `collection_available` / `dynamic_available` / `core_general` / `carried_skills` / `name_duplicate_count` 五个标记键（典藏 / 动态两项按实际开放情况显式写 `true` / `false`），自定义组条目（ST曹彰 / 刘秀，同既有 ST 系条目）只写 8 个基础键（aptitudes / base_attributes / command_cost / faction / growth / inherent_skill / name / star），不写这些标记键。新增武将先定分组，两条归属规则（2026-12-29 用户裁决）：(a) 用户未说明武将来源时，先上 slgsim 三战武将数据库（列表页 `https://sanzhan.slgsim.com/zh-hans/generals/`，武将详情页按中文名寻址，如 `https://sanzhan.slgsim.com/zh-hans/generals/刘备/`）查询三战里是否存在该武将、属性与自带战法是否对得上——不存在或对不上，说明这个武将不是三战的，归「自定义」组；(b) 带 ST 前缀的武将都来自率土之滨，config 简介写「ST某某（率土之滨，X阵营）」（先例：ST卫瓘「ST卫瓘（率土之滨，晋阵营）」、ST孙坚「ST孙坚（率土之滨，汉阵营）」、ST于禁「ST于禁（率土之滨，魏阵营）」）。同轮补交了 v5.35 漏交 `general_config.json` 的五条武将元数据（马超 / 华佗 / 夏侯渊 / 貂蝉 / 黄月英）——config 随库分发、缺了它网页端就少简介与立绘引用，这正是三个文件分工的意义：基础资料在 `generals.json`、展示元数据在 `general_config.json`（随库提交）、养成状态在 `general_data.json`（本地，不入库）。

**权威数据源**：查询武将阵营、星级、御值、兵种适性与六维属性（初始/成长/50 级）
时，使用 slgsim 三战武将数据库：

- 列表页：`https://sanzhan.slgsim.com/zh-hans/generals/`
- 武将详情：`https://sanzhan.slgsim.com/zh-hans/generals/{武将名}/`
  （例如 `.../generals/陆逊/`；SP 武将带 `sp-` 前缀）

页面六维属性默认展示 50 级值，可切换"初始 / 成长 / 50 级"标签；
新增武将时校验 `初始 + 成长 × 49 = 50 级值`。

---

## 2. 三战示例：新增「示例·SP马超」

下面以三战主库中的 **SP马超**（`sp_ma_chao`）为模板，新增一个不会和现有武将
重名的示例：

- 新 ID：`demo_sp_ma_chao`
- 显示名：`示例·SP马超`
- 分类：`三战`（自创武将则在 config 写 `library_group: "custom"` 拆入
  「自定义」；本示例是三战官方模板武将，保持三战）
- 自带战法：`wei_wu_bing_zhao`（威武并昭）
- 携带战法：`dang_feng_cui_jue`（当锋摧决）、`cui_feng_duan_ren`（摧锋断刃）

这三个战法都必须已经存在于同一套战法库中；本例使用的是
`data/skills.json` 里的三战战法。

### 2.1 在 `generals.json` 添加基础资料

在 `general_library` 对象里增加下面这一项（注意 ID 是对象的键）：

```json
{
  "schema_version": 1,
  "library_group": {
    "id": "main",
    "label": "三战"
  },
  "general_library": {
    "demo_sp_ma_chao": {
      "name": "示例·SP马超",
      "base_attributes": {
        "attack": 120.0,
        "defense": 90.5,
        "speed": 105.0,
        "intelligence": 37.1,
        "charisma": 62.4,
        "politics": 21.1
      },
      "growth": {
        "attack": 2.3,
        "defense": 1.8,
        "speed": 1.4,
        "intelligence": 0.9,
        "charisma": 1.0,
        "politics": 0.4
      },
      "aptitudes": {
        "CAVALRY": "S",
        "SHIELD": "B",
        "BOW": "A",
        "SPEAR": "A",
        "SIEGE": "C"
      },
      "command_cost": 7,
      "faction": "群",
      "inherent_skill": "wei_wu_bing_zhao",
      "carried_skills": [
        "dang_feng_cui_jue",
        "cui_feng_duan_ren"
      ],
      "star": 5
    }
  }
}
```

如果只是在现有文件中插入，不要重复写外层 `schema_version`、`library_group` 和
`general_library`，只把 `"demo_sp_ma_chao": { ... }` 这一项放进已有
`general_library` 内。

> **v4.65（2026-11-29）起条目里不再写** `description` / `source` / `source_title` /
> `origin` / `library_key`——这些库元数据迁到了 `general_config.json`
> 的同 ID 条目（见 2.2 与 4.1.1）；`image`（展示立绘地址）自 **v5.41** 起进一步
> 迁到本地 `general_data.json`（见 4.0 归属总表）；写错位置不会被网页端读取。

### 2.2 在 `general_data.json` 添加对战配置（config 写元数据）

对战状态写 `general_data.json` 的 `general_data` 对象（本地文件）；元数据写
`general_config.json` 的 `general_configs` 对象（随库）。以示例武将为
例，**data 半边**：

```json
{
  "schema_version": 1,
  "general_data": {
    "demo_sp_ma_chao": {
      "level": 50,
      "advancement": 5,
      "allocated_attributes": {
        "attack": 73,
        "defense": 0,
        "speed": 27,
        "intelligence": 0,
        "charisma": 0,
        "politics": 0
      },
      "collection_skin": false,
      "dynamic_skin": false,
      "troop_type": "SPEAR",
      "troop_aptitude": null,
      "position": "COMMANDER",
      "troops": 10000,
      "morale": 100,
      "troop_treasure": null,
      "troop_treasure_slot": null,
      "image": null
    }
  }
}
```

**config 半边**（同 ID，只放元数据键；v5.41 起不含 `image`）：

```json
{
  "schema_version": 2,
  "general_configs": {
    "demo_sp_ma_chao": {
      "description": "以 SP马超为模板添加的三战示例武将。",
      "source": "huangma_vs_fugui",
      "source_title": "皇马枪对富贵骑",
      "origin": "library",
      "library_key": "demo_sp_ma_chao"
    }
  }
}
```

> v4.98 起 `total_attributes` **不落盘**：六维在加载合并时按下面的公式现算
> （库基础属性改动后所有端立即生效，不再依赖快照刷新）。

这里的数值来自：

```text
当前属性 = base_attributes
         + growth × (level - 1)
         + allocated_attributes
```

例如武力：`120.0 + 2.3 × 49 + 73 = 305.7`。

`total_attributes` 是**展示/缓存字段**，加载时会按上面的公式重新计算；手工写错
不会改变最终战斗属性。保留它是为了和网页编辑后的文件格式一致，也可以省略。

### 2.3 自创武将：「自定义」分类与来源标签

在 config 同 ID 条目里补两行，即可拆入网页「自定义」分类：

```jsonc
"source_title": "自定义",
"library_group": "custom"
```

- `library_group` 只能写 `main` / `custom` / `test`，非法值回退所属文件组；
- `source` 可自由填写（如批次 ID），网页按下表映射显示；自创武将建议写
  `"source": "custom"` 并同时写 `"source_title": "自定义"`；
- 网页端选立绘后 `image` 会自动写进 data 条目（v5.41 起归本地
  `general_data.json`；立绘文件在 `data/立绘/` 目录）。

---

## 3. `generals.json` 基础字段

| 字段 | 必填 | 说明 |
|---|---|---|
| 对象键（如 `demo_sp_ma_chao`） | 是 | 武将 ID。全局唯一，供队伍、战法、配置引用 |
| `name` | 是 | 显示名；同一队不能有两个同名武将（网页会阻止） |
| `base_attributes` | 是 | 1 级基础属性，六项都要有：`attack` / `defense` / `speed` / `intelligence` / `charisma` / `politics` |
| `growth` | 是 | 每升 1 级的成长，六项都要有 |
| `aptitudes` | 建议 | 五种兵种的适性：`CAVALRY` / `SHIELD` / `SPEAR` / `BOW` / `SIEGE`，值为 `S/A/B/C`；大小写不敏感（解析器 `.upper()` 兜底，`config.py:4757`） |
| `inherent_skill` | 否 | 自带战法 ID；固定占第 1 槽，最多 1 个（v4.74 起支持 `inherent_skill_options` 多选一，见「自带战法多选一」小节） |
| `inherent_skill_options` | 否 | v4.74：候选自带战法 ID 数组（**必须包含** `inherent_skill` 本身）。写了它，网页端详情页 / 布阵页自带战法框会出现「换」按钮，可在候选间切换；当前选中存 `general_data.json` 的 `inherent_skill_choice`（v4.98 本地） |
| `carried_skills` | 否 | 携带战法 ID 数组；最多 2 个，分别占第 2/3 槽 |
| `troop_type` | 否 | 默认兵种；`general_config` 中的 `troop_type` 可覆盖 |
| `command_cost` | 否 | 御值；用于网页组队校验和展示 |
| `faction` | 否 | 阵营，例如 `魏` / `蜀` / `吴` / `群` |
| `star` | 否 | 星级，3–5，默认 5；限制进阶上限 |
| `immortal` | 否 | “仙人”：写 `true`（或 `是`）时进入战斗后全属性 +30%，时机为战前准备按兵种适性调整属性之后；不写或 `false` 视为否，兼容旧武将。详情页列传页签「生平」标题右侧显示纸质感标签「仙人」（悬停显示说明）。示例：于吉（`yu_ji`）。现状（2026-12-26 用户裁决）：仙人目前只有左慈（`zuo_ci`）、于吉、华佗（`hua_tuo`，v5.35 新增条目即带此标签）；**张角不算仙人** |
| `barbarian` | 否 | “蛮族”标签：写 `true`（或 `是`）标记该武将为蛮族，不做属性加成，供“蛮族统领”类战法判定——象兵：携带者本人为蛮族时，部队每多 1 名蛮族武将结算伤害额外降低 10%（按阵容计，阵亡仍算；见 [`CUSTOM_SKILLS.md`](CUSTOM_SKILLS.md) 5.2.6）。详情页列传页签「生平」标题右侧显示同款标签「蛮族」。示例：兀突骨（`wu_tu_gu`，主库目前唯一的蛮族武将；其自带战法藤甲兵要求盾兵，带不了需要骑兵的象兵） |
| `yellow_turban` | 否 | “黄巾军”标签（v5.35）：写 `true`（或 `是`）标记该武将为黄巾军，不做属性加成，供按标签判定的战法 / 特技判定——道纲（张角：我方黄巾军和仙人统率 + 张角智力 × 6%）。标签同样显示在详情列传页签「生平」标题右侧。示例：张角（`zhang_jiao`，主库目前唯一的黄巾军武将） |
| `name_duplicate_count` | 否 | 展示/追溯字段（工具派生）：同名武将去重计数；配置解析器忽略 |

> **v4.65**：`description` / `source` / `source_title` / `origin` / `library_key` /
> `inherent_skill_name` / `library_group` 已迁到 `general_config.json`
> 同 ID 条目（见 4.1.1）；`image` 自 v5.41 起归本地 `general_data.json`（同表）；
> 测试库条目仍保留在原处作回退。

### 3.1 六项属性

| JSON 键 | 中文 | 主要用途 |
|---|---|---|
| `attack` | 武力 | 兵刃伤害、武力相关缩放 |
| `defense` | 统率 | 受到兵刃伤害的防御项 |
| `speed` | 速度 | 行动顺序、速度差/速度类战法 |
| `intelligence` | 智力 | 谋略伤害与谋略防御 |
| `charisma` | 魅力 | 内政与扩展目标/缩放 |
| `politics` | 政治 | 内政与扩展目标/缩放 |

注意：只要场上存在**谋略伤害**，所有参战武将都必须有 `intelligence`。新增武将
时六项属性建议全部补齐，不要依赖缺省值。

### 3.2 属性公式与成长

```text
当前属性 = base_attributes[key]
         + growth[key] × (level - 1)
         + allocated_attributes[key]
```

- `level` 范围 1–50，默认 50；
- `growth` 可以是小数，参与公式后再按展示/战斗规则取整；
- 自由属性点按等级和进阶发放：
  - 10/20/30/40/50 级各获得 10 点（1 级不发放）；
  - 每进阶 1 次额外获得 10 点；
- 已分配点数之和不能超过可用点数；网页会阻止超分配，JSON 加载时也会做归一化；
- `star` 只限制进阶上限：`advancement` 不能超过 `star`。

示例中的 50 级、5 进阶：

```text
等级自由点 = 50
进阶自由点 = 5 × 10 = 50
总自由点   = 100
已分配     = 73 + 27 = 100
剩余       = 0
```

### 3.3 兵种适性

```jsonc
"aptitudes": {
  "CAVALRY": "S",
  "SHIELD": "B",
  "SPEAR": "A",
  "BOW": "A",
  "SIEGE": "C"
}
```

入战时会按当前 `troop_type` 对应的适性缩放四项战斗属性：

| 适性 | 默认倍率 |
|---|---|
| `S` | 1.20 |
| `A` | 1.00 |
| `B` | 0.85 |
| `C` | 0.70 |

- 缩放的是武力/统率/速度/智力，不缩放兵力、等级、士气；
- `troop_aptitude` 是旧式简写，只描述当前入战兵种；
- 兵种克制是另一个独立乘区，改的是伤害而不是属性；新增武将不需要自己写克制表。

### 自带战法多选一（v4.74）

部分武将有多个官方自带战法。在 `generals.json` 的武将条目里写候选清单：

```jsonc
"zhang_fei": {
  "inherent_skill": "yan_ren_pao_xiao",                       // 缺省自带（必须）
  "inherent_skill_options": ["yan_ren_pao_xiao", "wan_jun_qu_jiang"]   // 候选（必须含缺省）
}
```

- 每个武将同一时间仍只带**一个**自带战法；当前选中存 `general_data.json` 的`inherent_skill_choice`（详情页切换会写入，缺省回落 `inherent_skill`）；
- **武将详情页**：自带战法标题行出现「更换」按钮，切换持久化（写 config，之后所有对局生效）；
- **布阵页**：自带战法框出现「换」按钮，切换只影响**本局布阵**，提交对战时随
`inherent_skill_uid` 发给后端；
- 候选自带战法（无论是否选中）与普通自带一样**不能被其他武将装进携带槽**；
- 同队同名战法规则按“当前选中的自带”参与校验。
### 3.4 自带与携带战法

| 槽位 | 字段 | 数量 |
|---|---|---|
| 第 1 槽（自带） | `inherent_skill` | 最多 1 个 |
| 第 2 槽（携带 1） | `carried_skills[0]` | 最多 1 个 |
| 第 3 槽（携带 2） | `carried_skills[1]` | 最多 1 个 |

规则：

- 三个槽位的战法 ID 必须互不重复；
- 旧式 `skills: [a, b, c]` 仍可用，等价于 `inherent_skill: a` + `carried_skills: [b, c]`；
- `skills` 与 `inherent_skill` / `carried_skills` 不能混用；
- 不写自带战法时第 1 槽留空，携带战法仍占第 2/3 槽，不会前移；
- 战法 ID 必须能在 `skills.json` 或 `test_skills.json` 中找到，否则解析会报“未知战法”。

---



**兵种宝物（v4.54，2026-11-27）**：网页端武将库「兵种宝物」弹窗可为武将装备骑/盾/弓/枪宝物（每个兵种页两个框），使对应兵种适性提升一级（C→B→A→S，上限 S）。适性为 S、已持有宝物或无该兵种适性的武将不可装备（置灰并显示原因）；同兵种同槽位被后来者装备时原持有者自动卸下。详情页适性格子直接显示提升后的值并带金色上箭头，悬停显示「兵种宝物：<兵种> <基础> → <提升>」。适性框颜色统一：S 橙 / A 紫 / B 蓝 / C 绿 / 未定义灰，适性字母统一大写。

## 4. `general_data.json` 对战字段（本地）与 `general_config.json` 元数据（随库）

### 4.0 字段归属总表（v4.98 分离）

**对战字段 → `general_data.json`（本地，`.gitignore`）**：

| 字段 | 默认 | 说明 |
|---|---|---|
| `level` | `50`（创建时）/ `1`（更新包新武将兜底） | 1–50；参与属性公式、伤害等级缩放 |
| `advancement` | `0` | 0–`star`；每进阶 1 次提供 10 自由点，并参与进阶 bonus |
| `allocated_attributes` | 全 0 | 六项自由点分配；只接受非负整数 |
| `collection_skin` / `dynamic_skin` | `false` | 典藏/动态皮肤参数（各 +10 自由点）；保存在 data 文件，随对战配置传入模拟，作为战法加成数组中 `COLLECTION` / `DYNAMIC` 来源条目的判定依据（见 `docs/CUSTOM_SKILLS.md`）。**v5.38**：典藏 / 动态各按 +1 次进阶计入**有效进阶数**（= 进阶数 + 典藏 +1 + 动态 +1，上限 7），用于进阶增伤（造成伤害 × (1+幅度×n)）、进阶减伤（受到伤害 × (1−幅度×n)）与治疗加成（× (1 + n×0.02)）；战法加成数组的 `ADVANCEMENT` 来源仍只按进阶数本身累计，自由属性点规则不变 |
| `troop_type` | 基础资料中的兵种 | 入战兵种，必须是五种兵种之一 |
| `troop_aptitude` | `null` | 可选，旧式单兵种适性；优先使用 `aptitudes` 表 |
| `troop_treasure` + `troop_treasure_slot` | `null` | 兵种宝物（v4.54，2026-11-27）：骑/盾/弓/枪之一 + 槽位 0/1；每名武将至多一件，使对应兵种适性提升一级（C→B→A→S，上限 S）。网页端武将库「兵种宝物」弹窗读写；详情页「重置」会卸下宝物。生效适性在加载合并时统一计算（`aptitudes` 输出生效值、`base_aptitudes` 保留基础值），网页对战 / 命令行 / 队伍配置共用 |
| `position` | `COMMANDER` | 默认位置；队伍最终位置仍必须满足主将/副将连续规则 |
| `troops` | `1000` 或基础资料中的兵力 | 1–10000；超出会被夹到合法范围 |
| `morale` | `100` | 0–100 |
| `inherent_skill_choice` | 缺省自带 | v4.74：当前选中的自带战法 ID（详情页切换写入；缺省回落 `inherent_skill`） |
| `image` | `null` | 展示立绘地址（v5.41 迁入本地）：立绘 URL（`/api/portrait?file=立绘名`）；网页端选立绘后自动写入。为空时按本机典藏标记与立绘文件推导默认展示——典藏已点亮且目录里有典藏立绘 → 典藏 URL，否则有原皮立绘 → 原皮 URL，否则 `null`（网页显示占位图）；只读推导，不落盘 |

**元数据字段 → `general_config.json`（随库/更新包）**：

| 字段 | 默认 | 说明 |
|---|---|---|
| `description` | 无 | 武将展示说明（v4.65 迁入；详情页/列传展示） |
| `source` / `source_title` | 无 | 网页来源标签：`source` 写批次 ID，`source_title` 优先显示（缺省按 4.1.2 映射表） |
| `origin` / `library_key` | 无 | 来源元数据：主库武将写 `library` / 自己的 ID（详情页显示「武将库」） |
| `library_group` | 自动 | `main` / `custom` / `test`；网页分组标记，自创武将写 `custom` |
| `inherent_skill_name` | 无 | 可选：自带战法显示名（战法定义缺失时兜底展示） |

> **v5.41（2027-01-01）**：`image` 移出随库 config（原在上表，已归本地 data）——
> 在线更新覆盖 config、保留 data，立绘地址随库会导致「本机点亮典藏后更新把
> 立绘打回普通皮」。随库 config 条目残留的旧 `image` 键读侧忽略、不回落。

**不落盘**：`total_attributes`（六维展示属性）v4.98 起不再写任何文件，加载合并时
按 `base + growth × (level - 1) + 加点` 现算——库基础属性一改，所有端立即生效。

> `gender` 性别标签（v4.96）写 `generals.json` 武将条目（不是 config）：合法值只有
> `FEMALE` / `MALE`；经 builder 写入战斗 metadata，供魅惑等「自身为女性时」条件判定；
> 未标注视为非女性。目前只标注了需要的武将（王异 = FEMALE）。

### 4.1 为什么要拆成三个文件（v4.98，2026-12-13）

`generals.json` 是**基础资料**，`general_config.json` 是**随库分发的展示信息**，
`general_data.json` 是**只在本地保存的对战进度**。拆分动机：把项目打包成手机
APP 后，引擎/框架代码通过更新包整包替换——config 随更新包走（新武将的
简介能同步到手机），data 永不被更新触碰（手机上的加点、进阶、典藏不会丢；
v5.41 起立绘地址也在 data，更新不再影响本机立绘展示）。
网页详情页的等级、进阶、自由点、兵种、立绘和重置操作写 `general_data.json`；
简介等元数据编辑写 `general_config.json`。

`data/test_team_config.json`（v4.98 拆出）装测试阵容条目（`__team` uid，
samples 内联武将）——网页端用不到，整条随库同步。

### 4.1.1 库元数据字段（v4.65 迁入 config；v4.98 对战字段再迁 data）

`description` / `source` / `source_title` / `origin` / `library_key` /
`library_group` / `inherent_skill_name` 都写在 config 同 ID 条目里，**只描述武将
信息、不影响对战数值**；加载合并时自动带出，网页端所有编辑（等级 / 宝物 / 皮肤 /
立绘）都会保留它们。`image` 原同在此清单，自 v5.41 起归本地
`general_data.json`（为空时按本机典藏标记与立绘文件推导默认展示），见 4.0
归属总表。

### 4.1.2 `source` 来源对照表

`source_title` 缺省时网页按 `source` 值映射显示；常见值：

| `source` | 网页显示 |
|---|---|
| `sanzhan_official` | 三战官方 |
| `sanzhan_table` | 三战武将表 |
| `slgsim_wiki` | slgsim 武将图鉴（建议同时写 `source_title` 标注导入日期） |
| `huangma_vs_fugui` | 皇马枪对富贵骑 |
| `fugui_qi` | 富贵骑 |
| `wushuang_qi` | 无双骑 |
| `ai_import` | AI导入 |
| 其它 / `custom` | 原样显示（自创武将写 `custom` + `source_title: 自定义`） |

### 4.2 位置与队伍

单独一个武将的 `general_config.position` 只是默认值。真正组队时：

- 每队 1–3 人；
- 恰好 1 名 `COMMANDER`；
- 2 人队必须是 `COMMANDER + DEPUTY_1`；
- 3 人队必须是 `COMMANDER + DEPUTY_1 + DEPUTY_2`；
- 位置重复、缺少主将或位置不连续都会在解析阶段报错。

---

## 5. 加入后怎么验证

### 5.1 命令行

在 `battle_arena` 目录执行：

```powershell
python -m battle_arena run samples\huangma_vs_fugui.json --seed 42
```

示例队伍文件只引用武将 ID；它会自动合并 `data/generals.json` 与
`data/general_config.json`。如果要单独验证新武将，可以复制一个最小队伍配置，
把武将 ID 改成 `demo_sp_ma_chao`，或者直接在网页端新建队伍。

### 5.2 网页端

```powershell
python -m battle_arena web --open
```

打开「武将库」→「三战」，搜索 `示例·SP马超`；再进入布阵，把它放入一个槽位。

### 5.3 常见失败原因

| 报错/现象 | 原因 |
|---|---|
| 网页武将库没有新武将 | ID 没有放进 `generals.json` 的 `general_library`，或 JSON 语法错误 |
| `未知战法` | `inherent_skill` / `carried_skills` 引用了不存在的战法 ID |
| 属性不对 | 只写了 `base_attributes`，忘记 `growth` 或 `allocated_attributes` |
| 等级/进阶没生效 | 写进了 `generals.json`，没有写进 `general_config.json` 的同 ID 条目 |
| `advancement` 被夹小 | 超过 `star`；先把 `star` 设为 3–5 的合法值 |
| 队伍位置报错 | `general_config.position` 或队伍槽位不是连续的主将/副将组合 |
| 来源标签显示「未知来源」/ 分类不对 | 元数据写进了 `generals.json`（v4.65 起应写 `general_config.json` 同 ID 条目）；`library_group` 拼写错误也会回退默认分组 |

---

## 6. 新增武将检查清单

1. 在 `data/generals.json` 的 `general_library` 增加唯一 ID；
2. 补齐六项 `base_attributes` 与 `growth`；
3. 写 `aptitudes`（至少当前兵种）；
4. 确认 `inherent_skill` / `carried_skills` 的战法 ID 已存在；
5. 在 `data/general_config.json` 的 `general_configs` 增加同 ID 条目；
6. 设置 `level`、`advancement`、`allocated_attributes`、`troop_type`；
7. 确认自由点没有超分配，`advancement ≤ star`；
8. 在 config 同 ID 条目写元数据：`description`、`source` + `source_title`（自创写
   `custom` / `自定义`）、`origin: "library"`、`library_key: <ID>`；
9. 用网页武将库或 `python -m battle_arena run ... --seed 42` 验证。

> 战法怎么写、`skill_config.json` 的中文介绍/标签怎么维护，见
> [`CUSTOM_SKILLS.md`](CUSTOM_SKILLS.md)。


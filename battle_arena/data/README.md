# data/ - 规范化武将、战法与缘分数据

本目录是正式武将、战法与缘分数据的唯一来源。`samples/*.json` 只负责
描述对局、队伍和引用 ID；命令行与网页端都会读取这里的同名数据。

| 文件 | 内容 | 顶层字段 |
|---|---|---|
| `generals.json` | 【三战】武将库基础资料：皇马枪 + 富贵骑 + 无双骑 + 周瑜、诸葛亮、张角、于吉、左慈、陆逊、吕蒙（16 名） | `general_library`（基础资料 + `star`） |
| `general_config.json` | 所有武将的等级、进阶、兵种、自由属性分配与总属性 | `general_configs`（按武将 ID 索引） |
| `skills.json` | 【三战】战法库（38 个） | `skill_library` || `test_generals.json` | 【测试】武将库基础资料：其余示例队伍的武将、内联武将与非官方变体（44 名） | `general_library` |
| `test_skills.json` | 【测试】战法库：其余示例的自定义战法（40 个） | `skill_library` |
| `skill_config.json` | 战法中文介绍与网页端标签（按战法 ID 索引，覆盖全部 78 个战法） | `skills` |
| `bonds.json` | 缘分 | `bonds`（按 ID 索引的对象） |
| `meta.json` | 网页端默认战斗参数 + 库分组统计 | `max_rounds` / `max_command_cost` / `library_groups` 等 |
| `normal_attack/troop_function_table_1_10000.csv` | 引擎旧 `F(N)` 查表（独立运行所需；伤害/治疗已改用分段公式） | 无 JSON 顶层字段 |

> `normal_attack/` 是 2026 引擎的运行时只读数据，**不要**用
> `tools/normalize_data.py` 覆盖；它随项目内置引擎一起提供。

## 战法展示配置

`skill_config.json` 与 `skills.json` / `test_skills.json` 分离，专门维护网页端的
中文介绍和标签。网页端优先读取这里的 `description` 和 `tags`；战法 JSON 内的旧
`description` 仅作为缺失配置时的兼容回退，战法效果仍以战法 JSON 为准。

```json
{
  "schema_version": 1,
  "skills": {
    "two_phase_strike": {
      "description": "准备1回合：……",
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

标签分类固定为：作用 `effect`、伤害类别 `damage_type`、状态类伤害
`damage_state`、目标种类 `target`、数量 `scope`、控制内容 `control`、增益
`buff`、减益 `debuff`。未展开的战法条目显示标签；展开后显示 `description`。

## 状态可移除性（removable）

战法施加的每个状态都可以写 `removable: true/false`；**省略时的默认值按战法自身类型推导**
（`ACTIVE` / `ASSAULT` / `COMMAND` → `true`；`TROOP` / `FORMATION` / `PASSIVE` → `false`；
装备 / 缘分 / 来源未知 → `false`）。当前数据已把推导结果显式写入 JSON，便于审阅。

- `removable: false` 一票否决：驱散/净化/转移都不能移除；
- `removable` 是**状态实例自身的字段**（施加时写入，刷新时保留；`STATE_APPLIED` 事件的 payload 里可直接看到）；
- **驱散**（`dispel`）只作用于增益，**净化**（`cleanse`）只作用于减益；无正负分类的状态两者都不作用；
- 驱散/净化按等级判定：施放者类型 ≥ 状态来源类型（主动/突击 < 指挥 < 兵种 < 阵法 < 被动）；
- 特殊状态：捕获不可被驱散/净化；破坏、伪报、威慑按普通状态规则（`removable` + 施放者等级）判定；
- 状态转移（雁行阵）不受等级限制，但同样受 `removable` 与缘分限制；
- `transition_states`（旧写法 `own_states` / `remove_states`）只用于“结束本战法自己施加的前置形态”，不参与跨战法规则。

> **测试分类不提供兼容承诺**：`test_generals.json` / `test_skills.json` 只是验证机制的临时夹具；
> 与规则冲突时直接删除旧条目并按新规则新建，不写迁移代码、不加兼容分支。
> 只有【三战】分类（`generals.json` / `skills.json` / `general_config.json` / `skill_config.json`）需要维护与向后兼容。



武将库与战法库拆成两组，网页端按「三战 / 测试」分区展示：

| 分组 | 文件 | 内容 | 判定方式 |
|---|---|---|---|
| 三战 | `generals.json` / `skills.json` | 皇马枪（SP马超、SP皇甫嵩、许攸）、富贵骑（SP荀彧、SP郭嘉、贾诩）、无双骑（SP吕布、SP陈宫、SP高顺）、周瑜、诸葛亮、张角（AI导入）、于吉、左慈、陆逊、吕蒙及其 38 个战法 | 直接维护 `data/` 对应文件 |
| 测试 | `test_generals.json` / `test_skills.json` | 其余所有示例武将 / 战法 | 直接维护 `data/` 对应文件 |

规则：

- 主库武将使用显式键（`sp_ma_chao`、`sp_xun_yu` 等）；同名副本（示例队伍内联或 `base` 派生）会被去重，不会出现在任一库；
- 主库战法按显式 ID 保留；同名但定义不同的副本（例如示例里的另一种“当锋摧决”）保留在测试库；
- 每份文件顶层带 `library_group: {"id": "main"|"test", "label": "三战"|"测试"}`，网页端据此分组并决定编辑写回哪个文件；
- `generals.json` / `test_generals.json` 只保存基础资料：`name`、`base_attributes`、`growth`、`aptitudes`、`command_cost`、`faction`、`inherent_skill`、`carried_skills`、`image`、`description`、`star` 等；
- `general_config.json` 保存动态资料：等级 `level`、进阶 `advancement`、已分配自由点 `allocated_attributes`、选用兵种 `troop_type`、部署位置 `position`、默认兵力 `troops`、士气 `morale` 和派生 `total_attributes`；
- 当前所有武将 `star` 为 5；星级范围 3–5，进阶数不能超过星级；网页端每次只能点下一个进阶圆圈，等级只能增加；
- 自由属性点：10/20/30/40/50 级各获得 10 点（1 级不发放），每进阶 1 次额外获得 10 点；已分配点记录在 `general_config.json`；
- `arena_*` 增减伤状态支持可选 `damage_type`（`WEAPON` / `STRATEGY`）；不写表示对所有伤害生效，写了就只在对应伤害类型结算时参与；
- 调整名单后必须重跑生成脚本，并同步 `battle_arena/web_data.py` 的 `LIBRARY_GROUPS`。

## 数据维护方式

`data/` 是正式数据源；样例只写队伍和 ID 引用，例如：

```json
{
  "teams": [
    {"team_id": "A", "generals": ["sp_ma_chao", "sp_huangfu_song", "xu_you"]},
    {"team_id": "B", "generals": ["sp_xun_yu", "sp_guo_jia", "jia_xu"]}
  ]
}
```

命令行 `load_config` 会合并 `generals.json`、`skills.json`、
`test_generals.json`、`test_skills.json`，且主库优先；修改 data 中的
武将/战法后，现有样例对战会直接使用新数据。

`tools/normalize_data.py` 仅用于从旧版 `samples/*.json` 一次性迁移数据：

```powershell
# 正常执行：data/ 已存在时只提示，不覆盖
python tools/normalize_data.py

# 仅旧版样例仍内嵌 general_library/skill_library 时使用；会覆盖 data/
python tools/normalize_data.py --force
```

不要在日常维护中运行 `--force`，否则会覆盖网页端或手工对 `data/` 的修改。

## ID 约定

### 战法

- 自定义战法优先保留原 `skill_library` 的键作为 ID。
- `TROOP` 和 `FORMATION` 也是 `skill_library` 中的普通自定义战法，不再有内置预设。
- 同一 ID 在多个示例中定义完全一致时合并，`sources` 记录全部来源。
- 同一 ID 但定义不同时，后出现的定义使用 `来源__原ID`（必要时追加序号）。
- 旧内置 14 个兵种战法 / 9 个阵法已物理删除；需要兵种/阵法效果时，
  直接在 `skill_library` 中定义 `type: "TROOP"` 或 `type: "FORMATION"`。

### 武将

- 全局唯一的武将库键保持原键（如 `my_shield_commander`）。
- 多个示例共用的模板键使用 `来源__键`：
  - `my_first_team__my_commander`
  - `wushuangqi__my_commander`
- 示例队伍里的内联武将使用 `来源__team{队序号}_{人序号}`，
  例如 `xiliang_vs_baima__team0_0`。
- `derived_from` 记录该武将来自哪个 `base` 模板；不要写回 `base` 字段，
  因为 `general_library` 禁止模板链。
- `library_key`、`origin`、`source`、`source_title`、`name_duplicate_count`
  是展示/追溯元数据，配置解析器会忽略它们。

## 数据示例

`generals.json`（基础资料）：

```json
{
  "schema_version": 1,
  "general_library": {
    "my_shield_commander": {
      "name": "自建·玄甲将军",
      "source": "custom_team_library",
      "origin": "library",
      "base_attributes": {
        "attack": 112.2,
        "defense": 86.7,
        "speed": 65.8,
        "intelligence": 66.5,
        "charisma": 58.1,
        "politics": 62.3
      },
      "growth": {
        "attack": 2.2,
        "defense": 1.7,
        "speed": 0.8,
        "intelligence": 1.5,
        "charisma": 1.1,
        "politics": 1.3
      },
      "star": 5,
      "aptitudes": {"SHIELD": "S", "CAVALRY": "A"},
      "command_cost": 7,
      "faction": "魏",
      "inherent_skill": "my_command_guard",
      "carried_skills": ["test_troop_shield", "test_formation_shield"],
      "image": null,
      "description": null
    }
  }
}
```

`general_config.json`（动态资料）：

```json
{
  "schema_version": 1,
  "general_configs": {
    "my_shield_commander": {
      "level": 50,
      "advancement": 0,
      "allocated_attributes": {
        "attack": 0, "defense": 0, "speed": 0,
        "intelligence": 0, "charisma": 0, "politics": 0
      },
      "troop_type": "SHIELD",
      "troop_aptitude": null,
      "position": "COMMANDER",
      "troops": 3000,
      "morale": 100,
      "total_attributes": {
        "attack": 220.0, "defense": 170.0, "speed": 105.0,
        "intelligence": 140.0, "charisma": 112.0, "politics": 126.0
      }
    }
  }
}
```

`skills.json`：

```json
{
  "schema_version": 1,
  "skill_library": {
    "my_weapon_active": {
      "name": "裂阵斩",
      "type": "ACTIVE",
      "activation_rate": 0.4,
      "target": "FIXED_ALL_ENEMIES",
      "damage": {"type": "WEAPON", "coefficient": 1.15},
      "apply_states": [{"state_id": "disarm", "expires_round": 2, "chance": 0.5}],
      "description": "对全体敌军造成115%兵刃伤害，并有50%概率施加缴械2回合。",
      "source": "custom_team_library",
      "sources": ["custom_team_library"]
    }
  }
}
```

> 当前每个武将最大兵力为 **10000**。后续加入兵书系统后再突破该上限。
> 网页端编辑基础资料后写回 `data/generals.json`（三战）或
> `data/test_generals.json`（测试）；等级、进阶和自由点写回 `data/general_config.json`。
> 命令行读取的也是这些 data 文件。

## 与现有配置组合

规范化文件仍然兼容现有解析器。网页端后续会这样组装：

```python
generals = json.load(open("data/generals.json", encoding="utf-8"))
skills = json.load(open("data/skills.json", encoding="utf-8"))
bonds = json.load(open("data/bonds.json", encoding="utf-8"))

raw = {
    "general_library": generals["general_library"],
    "skill_library": skills["skill_library"],
    "bonds": list(bonds["bonds"].values()),
    "teams": [...],
}
```

注意：

- 只把实际出阵武将相关的缘分放进 `bonds`；现有配置要求缘分成员全部在同一队。
- 战法定义中的 `source` / `sources` / `description` 是元数据，配置解析会忽略。
- 武将的 `derived_from` / `team_index` / `general_index` 同理。
- 属性按 `base_attributes + growth × (level - 1) + allocated_attributes` 计算；网页端显示为
  `当前值 (+每级成长)`，例如 `132 (+2.2)`。
- 基础资料由网页端“编辑”写回 `generals.json` / `test_generals.json`；
  等级、进阶、自由点、兵种与总属性通过详情页写回 `general_config.json`。
  详情页“重置”会将等级恢复为 1、进阶归零并清空全部已分配自由点。
- 六项属性为：武力 `attack`、统率 `defense`、速度 `speed`、智力 `intelligence`、
  魅力 `charisma`、政治 `politics`。前四项参与战斗与兵种适性倍率；魅力/政治
  保存在数据中并可用于目标选择/扩展战法。
- 旧样本只有四项战斗属性时，`normalize_data.py` 会按智力和武力给出可编辑的
  魅力/政治估计值，之后可在网页端修改并写回 `generals.json`。
- 需要展示武将立绘时，在对应武将对象添加 `image`（URL 或静态资源路径）；
  缺省为 `null`，网页显示占位图。网页端导入的原皮立绘保存在 `data/立绘/`
  （文件名约定：`{武将名}.扩展名` 为原皮，`{武将名}-典藏` 为典藏，
  `{武将名}-{皮肤名}` 为皮肤），导入原皮会自动写 `image` 字段，
  移除原皮会自动清空（若还有其它扩展名的原皮文件则改指过去）。
- 武将可选字段 `immortal`（“仙人”）：写 `true`（或 `是`）时进入战斗后
  全属性 +30%（时机为战前准备按兵种适性调整属性之后）；不写或 `false`
  视为否，兼容旧武将。战法中文介绍与标签优先写入
  `skill_config.json`；战法 JSON 内的 `description` 仅作兼容回退。

## 当前规模

- 武将：三战 16 名（皇马枪 3 + 富贵骑 3 + 无双骑 3 + 周瑜、诸葛亮、张角、于吉、左慈、陆逊、吕蒙 7）+ 测试 44 名（含示例队伍内联武将和变体）
- 自定义战法：三战 38 个 + 测试 40 个
- 旧内置兵种/阵法：0 个（14 兵种 + 9 阵法源码已删除）
- 缘分：2 个（`自建双壁`、`自定义双壁`）


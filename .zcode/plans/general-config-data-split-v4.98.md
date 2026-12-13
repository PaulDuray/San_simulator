# 通用武将配置二次分离：general-config / general-data（v4.98）

> 2026-12-13 用户提出，为手机 APK 壳方案（代码热更新）做前置铺垫。
> 背景：general_config.json 目前混装「随库分发的武将定义信息（立绘、描述）」与
> 「纯本地的对战状态（加点、进阶、典藏、动态、兵种）」。手机 APP 更新时若整体
> 覆盖该文件会冲掉本地加点；若不覆盖则 PC 新建武将的立绘/描述到不了手机。
> 拆成两个文件后：config 随更新包走，data 只在本地保存。

## 1 目标口径（用户原话拆解）

1. `general-config`：继续装「所有 config 信息」= 武将定义/展示层（立绘、描述、来源等），
   **网页端战斗时不再读取其中的对战字段**。
2. `general-data`（新）：装本地更改后的武将对战状态（加点、进阶、典藏、动态、兵种等），
   **只在本地保存**，更新代码/更新 config 都不碰它。
3. 出现新武将时（config 有、data 无）：展示信息从 config 读入；对战状态取默认——
   **等级 1、无进阶、无典藏/动态、无加点、无兵种** 等。

解读说明（执行依据）：「config 像之前一样装所有 config 信息」指它继续持有它现在装的
**元数据类**键（GENERAL_META_KEYS），不是保留对战字段——否则「战斗时不读取」与
「新武将默认置一级」两句都无法成立。拆分后 config 里**没有任何对战字段**，
「战斗不读 config」由结构自然保证，战斗链路本身零改动。

## 2 现状盘点（2026-12-13 实查）

### 2.1 文件与结构

`data/general_config.json`：顶层 `schema_version: 1` + `general_configs`（110 条 =
71 正式武将 + 39 个 samples 阵容条目，ID 形如 `xiliang_vs_baima__team1_2`）。

条目字段全景（以 `sp_ma_chao` 为例实测）：

| 字段 | 类别 | 归属 |
|---|---|---|
| `level` / `advancement` | 对战状态（等级/进阶） | → data |
| `allocated_attributes`（六维加点） | 对战状态 | → data |
| `collection_skin` / `dynamic_skin`（典藏/动态） | 对战状态（影响自由点） | → data |
| `troop_type` / `troop_aptitude` | 对战状态（兵种） | → data |
| `troop_treasure` / `troop_treasure_slot`（兵种宝物 v4.54） | 对战状态 | → data |
| `inherent_skill_choice`（自带多选一 v4.74） | 对战状态（影响对战数值，代码注释明确不在 META_KEYS） | → data |
| `position` / `troops` / `morale` | 出战快照 | → data |
| `total_attributes` | **派生缓存**（`compute_total_attributes` = base + growth×(级−1) + 加点，general_progression.py:159；未乘兵种适性） | → **不存**，读取时重算（裁决 4 = A，§3.3） |
| `description` / `source` / `sources` / `source_title` / `library_group` / `origin` / `image` / `library_key` / `inherent_skill_name` | 元数据（= `GENERAL_META_KEYS`，general_progression.py:23） | → config |

武将库 `data/generals.json` 条目（随库，不动）：name、base_attributes、growth、aptitudes、
command_cost、faction、inherent_skill、carried_skills（携带战法在库里，本来就不在 config）、star。

### 2.2 读写链路

读取（三处入口，全部经 `merge_general_config`）：
- `battle_arena/general_progression.py:319` `merge_general_config(general, raw_config)`：
  库 + config 合并成视图（total_attributes 覆盖六维、算自由点、适性生效值）。
- `battle_arena/data_store.py:101-104`（CLI/整库加载）与 `battle_arena/web_data.py:515/587`
  （网页 build_catalog）：`load_general_configs` 后逐条 merge。

写入（9 个写点全在 `web_data.py`，经 `write_general_configs`）：

| 写点函数 | 操作（web 端点） | 拆分后写向 |
|---|---|---|
| `_create_general_config_and_write`（:1211） | 创建武将（AI 导入/手建） | 元数据→config；初始对战状态→data（初始值不变，仍 level 50 等） |
| `update_general`（:1404） | 编辑武将（/api/general/update；表单含 base_aptitudes 等） | 实施时读函数按字段分流：META 键→config，其余照旧写 generals.json |
| `update_general_config`（:1579） | 加点/进阶/等级/兵种（/api/general/config） | → data |
| `_set_general_image`（:1782）/ `select_portrait`（:1996） | 立绘设置/切换（/api/general/portrait…） | → config（image 键） |
| `set_skin_flag`（:2068） | 典藏/动态开关（/api/general/skin-flag） | → data |
| `set_inherent_skill_choice`（:2144） | 自带战法切换（/api/general/inherent-choice） | → data |
| `set_troop_treasure`（:2207，两处写） | 兵种宝物（/api/general/troop-treasure） | → data |

`ai_import.py:631/738`：AI 导入产出的 `general_config` 提案经创建入口落盘，随创建入口分流。
`tools/normalize_data.py`：数据规整脚本，实施时同步适配两文件。

前端 `app.js`：保存按端点分（`/api/general/config`、`skin-flag`、`troop-treasure`、
`inherent-choice`、`portrait*` 各自防抖保存），后端分流后**端点语义不变，前端可不动**；
仅检查 `generalConfigSaveTimer` 一段没有全量读改写 config 的路径。

## 3 拆分设计

### 3.1 两个文件

```
data/general_config.json     # 随库分发/随更新包更新；只含元数据
  { "schema_version": 2, "general_configs": { "<uid>": { …META_KEYS… } } }

data/general_data.json       # 新；纯本地，更新永不触碰；只含对战状态
  { "schema_version": 1, "general_data": { "<uid>": { …对战字段… } } }

data/test_team_config.json   # 新（2026-12-13 裁决 1）；随库同步；测试阵容条目整体搬入
  { "schema_version": 1, "team_configs": { "<source>__teamN_M": { …整条… } } }
```

- 同一 uid 两边各半边，条目维度不拆、**字段维度拆**；测试阵容条目（`__teamN_M` /
  `__2` 后缀，`tools/normalize_data.py:601` 为 samples 内联武将生成，运行时
  data_store / web_data 不读 samples）**整条**进 test_team_config——网页端用不到，
  全部随库走（裁决 1）。
- config 条目允许只有部分 META 键（现状如此）。

### 3.2 读取合并（`general_progression.py`）

1. `load_general_data` / `write_general_data`（新，与 config 版同构：缺文件返回空映射、
   `.tmp` 原子写）。
2. `merge_general_config(general, raw_meta, raw_data)`（第三参新增；旧二参调用点全项目
   仅 data_store / web_data 共 3 处，一并更新）：
   - `normalize_config` 拆两层：META 键从 meta 取并透传（防编辑抹除，v4.65 教训）；
     对战键从 data 取 + 现有校验（加点上限、inherent_skill_choice 合法性回落等）。
   - **默认兜底（新武将）**：data 无该 uid 条目时按 §1.3 展开——`level=1`、
     `advancement=0`、`allocated_attributes` 全 0、`collection_skin=dynamic_skin=false`、
     `troop_type=None`、`troop_aptitude=None`、`troop_treasure=None`、
     `inherent_skill_choice=None`、`troops`=现有创建缺省、`morale=100`
     （六维一律读取时重算——1 级即 base_attributes，无需生成快照）。
   - `troop_type=None` 的下游：战斗请求由布阵页兵种菜单提供兵种（现状链路），详情页
     显示「未设置」；不阻塞浏览，布阵时选即可。
3. 战斗链路（web_server `/api/battle`、data_store）**零改动**——视图在 merge 层就已正确。

### 3.3 `total_attributes`：读取时重算（裁决 4 = A，2026-12-13 定稿）

现状 config 里存的六维快照 = 库 base/growth + 等级 + 加点（未乘适性），是**纯派生值**。
照存的漂移：PC 上编辑武将基础属性并 push、手机更新库文件后，手机本地 data 里的旧快照
不会跟着变 → 两端六维永久不一致（除非再动一次加点）。**定稿方案（A）**：data 不存该键，
merge 时 `compute_total_attributes(general, level=…, allocated_attributes=…)` 现算
（函数已存在，即创建时写快照的同一公式），库一变所有端立即一致。实施点：

- `merge_general_config`：六维从 `compute_total_attributes` 现算，替代读存档快照；
- 9 个写点与创建流程不再维护该键；
- 迁移工具把旧快照字段**直接丢弃**（不搬进 data）。

### 3.4 写路径分流

按 §2.2 表逐函数改：`_write_config_entry(uid, meta_patch)`（只碰 config）与
`_write_data_entry(uid, data_patch)`（只碰 data）两个小助手，9 个写点各取所需；
`update_general` 实施时先读函数体确认它写 config 的键集再分流。

## 4 迁移方案新工具 `tools/split_general_config.py`（一次性，跑完留档），**三分**：
1. 读现有 `general_config.json`，逐条判定：
   - uid 含 `__team`（含 `__2` 重名后缀）→ **整条**搬入 `test_team_config.json`；
   - 正式武将 → META 键留在 config 条目，其余对战字段搬入 `general_data.json`
     （`total_attributes` 旧快照按裁决 4 **丢弃**，不迁移）；
2. config 升 `schema_version: 2`；三个文件都原子写；
3. 幂等：重跑无变化；拆完打印三文件条目数（test 39 / config 与 data 各 71）与字段抽样对照。
4. `tools/normalize_data.py` 适配：其生成与回读 `__team` 条目的路径改指向
   `test_team_config.json`（执行时读 `:601` 附近确认读写点）。
5. 验证：迁移后 `validate_skills.py --counts` 全 OK、全量测试跑基线对比（见 §5）。

手机侧（未来 APK）对应关系写进本计划备忘：更新包覆盖 `data/` 时跳过
`general_data.json`（与 general config 的本地保护同一份清单）；
`general_data.json` 加入 `.gitignore`（裁决 2）——本地状态不再弄脏工作区。

## 5 测试计划

新文件 `tests/test_general_config_split.py`：
- **默认兜底**：库里有、data 无的武将 → merge 结果 level=1、六维=base、无兵种、
  META 键（image/description）仍从 config 透传；
- **两层合并**：data 有条目时对战字段生效、config 元数据生效、互不串；
- **六维重算**（裁决 4）：data 无快照，六维 = compute(base, growth, level, 加点)；
  改库 base_attributes 后 merge 六维立即变化（不依赖再动加点刷新）；
- **写分流**：`update_general_config` 只落 data（config 文件字节不变）；`set_skin_flag`
  / `troop-treasure` / `inherent-choice` 同；`select_portrait` 只落 config；
- **创建**：新建武将两文件各得半边，初始值与现状一致（level 50 等）；
- **迁移幂等**：对临时副本跑两次拆分，结果逐字节一致；
- 全量回归：基线 1501（1497 + 2 跳 + 2 既有失败）不得新增失败；若有测试直接读
  `general_config.json` 断言对战字段（活数据测试），按 testing.md §8 归因后修正期望。

## 6 口径裁决记录（2026-12-13 用户确认）

1. **测试阵容条目**：拆出独立 `test_team_config.json`（随库整体同步）——网页端用不到，
   不进 data。✅
2. **`general_data.json` 进 `.gitignore`**。✅（`test_team_config.json` / 拆分后的
   `general_config.json` 仍是跟踪文件）
3. **PC 新建武将的初始状态只存 PC 的 data**：手机同步到新武将后从 1 级默认开始。✅
4. **`total_attributes` 读取时重算（A）**：data 不存六维快照，merge 时
   `compute_total_attributes` 现算；迁移丢弃旧快照。✅（2026-12-13 定稿，§3.3）

## 7 执行顺序

1. `general_progression.py`：load/write data + merge 三参化 + 默认兜底；
2. `data_store.py` / `web_data.py` 读取侧三处调用更新；
3. 写路径分流（9 写点 + `update_general` 现场确认）；
4. `tools/split_general_config.py` 迁移并执行；
5. 新测试 + 全量回归 + `--counts`；
6. 文档同步：README（data/ 目录树 + 两文件说明）、CUSTOM_GENERALS 教程（两镜像）、
   项目阅读指南（版本表 + 附录）、暂未实现清单（无涉及则不动）、记忆更新。

## 8 执行记录

2026-12-13 执行完毕（实现方式对计划 §3.2 有一处简化，见下）。

### 实现要点

1. **`general_progression.py`（核心）**：
   - 新常量 `GENERAL_DATA_FILE` / `TEST_TEAM_CONFIG_FILE` + `default_battle_state()`
     （1 级裸将兜底：0 进阶、无典藏/动态、无加点、无兵种/宝物、兵力 1000、士气 100）；
   - `load_general_configs` 重写：team（整条）→ config（元数据）→ data（对战状态）
     按 uid 合并；**config 有、data 无**时以 `default_battle_state()` 打底、条目自带
     字段覆盖（同时兼容旧单文件格式）；**计划 §3.2 的 merge 三参化简化掉**——合并在
     load 层完成，`merge_general_config` / `data_store` / `web_data.build_catalog`
     等 3 个调用点**零改动**（signature 不变，语义升级）；
   - `write_general_configs` 重写：`uid 含 __team` → 整条进 team 文件；其余按
     `GENERAL_META_KEYS` 分流（meta → config schema 2 / 其余 → data schema 1）；
     `total_attributes` 一律不落盘（裁决 4）；三个文件原子写（新助手
     `_write_config_document` / `_read_config_map`）；
   - 六维现算核实：`normalize_config` 本来就从 base+growth+加点现算
     `total_attributes`（从不读文件快照），裁决 4 落地为「写入侧丢弃」即可。
2. **`web_data.py`**：`_create_general_config_and_write` 回滚从「config 文件字节备份」
   改为「合并视图快照 + `write_general_configs(old_configs)` 语义恢复」（覆盖三文件）；
   `update_general_config` / `set_inherent_skill_choice` / 动态字段注释等 docstring
   改指 data 文件；其余 7 个写点经 `write_general_configs` 自动分流，零改动。
3. **迁移 `tools/split_general_config.py`**（支持 `--data-dir` 供测试副本）：
   首轮发现**幂等 bug**——重跑时已拆分的 config 不再携带对战字段、空 battle dict
   覆盖首轮拆出的状态（`general_data.json` 全变空）→ 修复为合并语义
   `{**已有, **本轮}`；从备份 `/tmp/general_config.backup-v4.98.json` 恢复重跑，
   三连跑 md5 一致（35 team / 75 config / 75 data，丢弃快照 75）。
   注：先前「正式 71」的探查用 `'__' not in uid` 粗判，4 条 `source__key` 重名变体
   非 team 条目，`"__team" in uid` 判定下 75 正确。
4. **`.gitignore`**（battle_arena/）：`data/general_data.json`(+`.tmp`) 加入。
5. **`tools/normalize_data.py`**：输出清单 docstring 更新（本就不生成该文件，仅注释）。
6. **前端 `app.js`：零改动**（端点语义不变，计划预期成立）。

### 测试

- 新 `tests/test_general_config_split.py`（11 用例）：合并读取 / team 整条 /
  1 级兜底 / 六维重算（改库立即生效）/ 四写点分流（config/data 字节级互斥）/
  创建分流 / team 写后不串文件 / 迁移工具幂等（子进程 md5 对照真实 data）。
  踩坑：`TemporaryDirectory` 被 `_, data_dir = _copy_data()` 丢弃 → GC 清目录 →
  子进程「未找到文件」；改 `addCleanup` 持引用。
- **既有测试按 §8 修正**（全部因拆分失效、逐个归因确认）：
  - `test_inherent_choice`（4 失败根因：真实 data 里张飞/刘备/关羽存有网页端
    切换的自带选择，`_fixed_dir` 只清 config 清不到 data）——固定起点两文件都清
    choice；持久化断言改读 general_data.json；
  - `test_web_data`（SkinFlag 2 / TroopTreasure 3 失败 + fixture 清理不到宝物）——
    落盘断言改读 data 文件；宝物 fixture 两文件都清；
  - `test_ai_import`（level 落盘断言）——改读 general_data.json + 补 config 元数据断言；
  - `test_cast_success_count` / `test_zhuangwang_qijin`（手工读单文件合并）——
    改 `load_general_configs`（zhuangwang 暴露张角兵种 None → 锋矢阵拒绝，同根因）；
  - `test_data_files`（setUp 读单文件 + 三处 `total_attributes` 落盘断言）——
    setUp 改合并视图；快照断言按裁决 4 改 merge 视图现算值。
- 全量回归：见验证段。

### 验证

- 全量回归：`Ran 1512 tests` = **1508 通过 + 2 跳过 + 2 既有失败**（`test_gang_yi` /
  `test_cast_count_and_threshold`，失败身份与 v4.97 基线完全一致，无新增）；
- 新测试 `test_general_config_split.py` 11 用例全过；
- `validate_skills.py --counts` 全 OK（文档计数 1512 / 135 文件已同步）；
- 迁移幂等：三连跑 md5 一致（test_team 35 / config 75 / data 75）。

### 文档同步

- `CUSTOM_GENERALS.md` 两镜像：§1 文件分工表 + 加载流程（三文件）、§2.2 示例
  （data/config 两半边、total_attributes 不落盘说明）、§4 重写（对战字段表 /
  元数据字段表 / 拆分动机 = 手机 APK 热更新）、choice 存储位置两处；
- `battle_arena/README.md`：目录树三行、皮肤/加点/编辑落盘描述、AI 导入与
  2026 映射行等 8 处；
- `data/README.md`：文件表三行、config/data 示例拆两段、动态资料说明、
  v4.65 迁移行补充、重置/皮肤引用等 7 处；
- `tools/normalize_data.py` docstring；
- 项目阅读指南：规模表 / §9 / 附录 C #9 链 / 附录 E v4.98 行；
- 记忆更新。


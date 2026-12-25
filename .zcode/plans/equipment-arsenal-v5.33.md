# v5.33 装备系统：顶栏「库藏」（装备库 / 装备铸造）实现计划

> 状态：2026-12-26 计划获批，执行中。执行记录见文末。本文件是七个子代理任务包的共同依据。

## 1. Context 与已定裁决

新增装备玩法：顶栏加「库藏」，内含「装备库」与「装备铸造」（武器 / 防具 / 坐骑 / 宝物）。装备分凡品 / 精品 / 上品 / 珍品，带属性加成与特技；武将可穿戴，属性与特技参与对战。

用户裁决（2026-12-26）：

- **评级按飞书表**：T0 传说 > T1 史诗 > T2 稀有 > T3 罕见。表里没有的、标「未评估」的，一律 T2。
- **执行方式**：按文件归属拆包，等量子代理同时启动；子代理用 `5-3-flash`（思考度已是最大）；主会话只做监控、集成复核、内置浏览器实测与收尾。
- 其余按「建议」执行：来源只做展示、四类全部可锻造；凡品 / 精品名称先拟草稿由用户改；专属特技按数据站补齐，翻羽采用「踔厉」；未收录通用特技部位：利爪 / 无畏 / 明朗 → 武器，轻盈 → 坐骑，其余 → 宝物；失败计数记在装备上；四类各一个锻造位；一将每类一件、一件一人；不做材料 / 货币 / 双倍锻造 / 锻造官 / 批量出售 / 货布商店 / 图标绘制；容量 300，丢弃二次确认；特技不受伪报影响；特技 id 前缀 `eq_`；本地文件加入 PC 与安卓保护清单。
- `data/general_config.json`、`data/team_data.json`、`samples/`、`test for balance/` 是用户本地文件，默认不提交。

## 2. 现状事实（行号为 2026-12-26 调研值，执行时复核）

- 目录：`Guide/装备/三战防具与武器名单.xlsx`，83 件（防具 14、武器 17、宝物 34、坐骑 18），见附录 1。
- 特技原文：slgsim 简中站 111 条，见附录 3；评级：飞书表 81 条，见附录 2。
- 前端：顶栏导航静态写在 `battle_arena/web/index.html:31-44`（`.top-nav` 与 `#nav-drawer`）；路由白名单 `ROUTE_TITLES`（app.js:393-399）；`render()` 按 route 分发（app.js:1025-1044）；子页范式 = 设置页 `state.settings.section` + `renderSettingsTabs`（app.js:8303-8312、8390-8458，处理器 6215-6219）；动作委托 `handleViewClick`（app.js:6186 起 if 链）、`handleViewInput`（6539-6589）；弹窗 `state.modal={kind,…}; renderModal()`（2121-2318）；本地数据写法范式 `persistTeamEntry`（3858-3891，乐观更新 + 回滚）、`playlistAction`（7756-7779）；武将详情「装备」页签占位 `renderEquipmentTab`（app.js:4933-4953，四槽 + 持有装备）；指纹 `lineupSlotData`（app.js:1177-1187）/ `lineupFingerprint`（1189-1196）；立绘组件 `portraitHtml`（1830-1840）；兵种宝物选将弹窗范式 app.js:2852-2980、请求封装 `requestTroopTreasure`（5441-5453）、`applyUpdatedGenerals`（5455-5457）。
- 后端：`/api` 顺序分发（`web_server.py` `do_GET` 329-499、`do_POST` 501-878），POST 白名单元组 543-557；错误统一 `{"ok": False, "error": "中文"}`（抛 `ConfigError`）；写后 `self.server.catalog = self._reload_catalog()`。本地文件保护清单 `app_update.py:40-51`（`PROTECTED_FILES`）；安卓 `android/app/src/main/java/com/sanarena/app/MainActivity.kt:65`（`PROTECT_FILES`）；`.gitignore` 在仓库根与 `battle_arena/` 各一份。
- 属性链路：`merge_general_config`（general_progression.py:358-391）→ `build_battle_config`（web_data.py:822-1096；`:897` 取 `attributes_at_level`，`:1018-1057` 组 general_config）→ `parse_config` → `builder.build_battle` → `_build_unit`（builder.py:321-361）。六维键：`attack` 武力 / `defense` 统率 / `speed` 速度 / `intelligence` 智力 / `charisma` 魅力 / `politics` 政治；伤害公式只用前四维。战法库注入范式 web_data.py:958-961、1014-1016。
- 引擎：`GeneralConfig`（config.py:837-904）有 `inherent_skill` / `carried_skills`（≤2），`slot_skills()` 返回 (槽位, spec)；`builder._register_skills`（builder.py:632 起）按 `general.slot_skills()` 注册 `SkillRuntime`，`_SLOTS = (INHERENT, LEARNED_1, LEARNED_2)`（builder.py:123）；引擎 `SkillSlot(IntEnum)` 在 vendored `sgs_v2/battle_core/skill_runtime.py:9-14`；发动率来源加成 `BONUS_SOURCE_NAMES` / `RATE_BONUS_SOURCE_NAMES`（action_specs.py:17-22，目前 ADVANCEMENT / COLLECTION / DYNAMIC / TARGET_STATE）；伪报压制是 vendored 本地修改（`Guide/引擎说明/VENDORED_ENGINE_NOTICE.md`）；改引擎必须在该文件追加「本地修改（日期，对应 vX.XX）」批次。
- 兵种宝物（v4.54）：只提升兵种适性一级，字段 `troop_treasure` / `troop_treasure_slot`；与装备特技无存储冲突。引擎状态 id `equipment_disable`（破坏）已被占用，装备相关命名避开。

## 3. 公共约束（每个子代理 prompt 都写）

- 仓库根 `F:/game/san simulator`，代码在 `battle_arena/battle_arena/`（前端在 `web/`，两层同名目录）。
- 解释器只能用 `F:/game/san simulator/battle_arena/.venv/Scripts/python.exe -X utf8`（在 `battle_arena` 目录下跑 `-m unittest`；裸 `python` 不可用）。版本号 v5.33。
- **只改本包列出的文件**（多路同时进行，越界即冲突）；不做任何 git 写操作；不动 `battle_arena/data/general_config.json`、`general_data.json`、`team_data.json`、`skills.json`、`skill_config.json`、`battle_arena/samples/`、`test for balance/`；不跑全量，只跑本包定向测试（全量由主会话集成后跑）。
- 测试一律用临时目录或内存数据，**绝不读写用户真实的 data/ 文件**。
- 文档 / 注释 / 路径用正斜杠或双反斜杠，避免 Windows 路径里出现 `\v`（垂直制表符 `\x0b`）。
- 网页实测（仅 E 允许）只用 ZCode 内置浏览器（skill `browser-use:control-browser`，`agent.browsers.get("iab")`），自己的标签页；绝不用系统浏览器、不带 `--open`。

## 4. 契约（并行的前提）

### 4.1 枚举

- 装备类型 `type`：`weapon` 武器 / `armor` 防具 / `mount` 坐骑 / `treasure` 宝物。
- 品质 `quality`（rank 0→3）：`common` 凡品 / `refined` 精品 / `superior` 上品 / `legendary` 珍品。
- 品质颜色（前端）：凡品 `#b9c0c8`、精品 `#5aa7e6`、上品 `#b07cf0`、珍品 `#e8a13a`。
- 特技评级 `tier`（高→低）：`T0` 传说 / `T1` 史诗 / `T2` 稀有 / `T3` 罕见。
- 特技类别 `category`：`equipment_exclusive` 装备专属 / `general_exclusive` 武将专属 / `generic` 通用。
- 特技部位 `slot`：weapon / armor / mount / treasure。
- 特技 id：`eq_` + 名称拼音（下划线分隔，全小写，如 `eq_man_li` 蛮力、`eq_chi_ji` 疾驰、`eq_wu_sheng` 武圣），由 A 一次性定好，全库唯一。
- 装备实例 id：`"e" + 6 位序号`（如 `e000001`），由本地数据的 `seq` 递增生成。
- 来源文案原样保留：锻造 / 驯马 / 寻访 / 货布商店 / 限定封赏 / 霸业限定封赏（仅展示）。

### 4.2 `data/equipment_catalog.json`（随库，A 负责创建）

```json
{
  "schema_version": 1,
  "types": [
    {"id": "weapon", "label": "武器", "glyph": "武", "attribute_pool": ["attack", "defense", "intelligence", "politics"]},
    {"id": "armor", "label": "防具", "glyph": "防", "attribute_pool": ["defense", "intelligence", "speed", "politics", "charisma"]},
    {"id": "mount", "label": "坐骑", "glyph": "骑", "attribute_pool": ["attack", "defense", "speed", "charisma"]},
    {"id": "treasure", "label": "宝物", "glyph": "宝", "attribute_pool": ["attack", "defense", "intelligence", "speed", "politics", "charisma"]}
  ],
  "attributes": [
    {"key": "attack", "label": "武力"}, {"key": "defense", "label": "统率"}, {"key": "intelligence", "label": "智力"},
    {"key": "speed", "label": "速度"}, {"key": "politics", "label": "政治"}, {"key": "charisma", "label": "魅力"}
  ],
  "qualities": [
    {"id": "common", "label": "凡品", "rank": 0, "min_total": 2.5, "max_total": 5, "color": "#b9c0c8", "base_prob": 0.64},
    {"id": "refined", "label": "精品", "rank": 1, "min_total": 4, "max_total": 8, "color": "#5aa7e6", "base_prob": 0.25},
    {"id": "superior", "label": "上品", "rank": 2, "min_total": 7, "max_total": 14, "color": "#b07cf0", "base_prob": 0.10},
    {"id": "legendary", "label": "珍品", "rank": 3, "min_total": 10, "max_total": 20, "color": "#e8a13a", "base_prob": 0.01}
  ],
  "forge": {
    "fail_base": 0.01, "fail_cap": 0.5,
    "kind_weights": {"weapon": [55, 30, 12, 3], "armor": [55, 30, 12, 3], "mount": [55, 30, 12, 3], "treasure": [55, 30, 12, 2, 0.6, 0.4]},
    "min_share": 0.1, "decimals": 2,
    "skill_count_weights": {"superior": [70, 25, 5], "legendary": [40, 45, 15]},
    "exclusive_weight": 0.25,
    "legendary_change": {"up": [0.10, 0.30], "flat": [-0.10, 0.10], "down": [-0.30, -0.10], "weights": [20, 30, 50]},
    "legendary_skill_change": {"lose": 10, "keep": 70, "same_tier": 15, "upgrade_or_gain": 5}
  },
  "names": {
    "weapon":  {"common": [...], "refined": [...], "superior": [...], "legendary": [...]},
    "armor":   {...}, "mount": {...}, "treasure": {...}
  },
  "draft_note": "凡品 / 精品通用装备名为草稿，待用户修订"
}
```

- `kind_weights`：下标 i 对应「i+1 种属性」的权重（相对值），长度不得超过该类属性池大小；实际种类数不能超过属性池大小。
- `skill_count_weights`：下标 i 对应「i 个特技」的权重。
- 具名装备（上品 / 珍品）见附录 1；凡品 / 精品草稿名见附录 1 末尾。

### 4.3 `data/equipment_skills.json`（随库，A 负责创建）

数组，每条：

```json
{
  "id": "eq_chi_ji", "name": "疾驰", "slot": "mount", "tier": "T1",
  "category": "equipment_exclusive", "equipment": "赤兔", "generals": [],
  "sources": ["驯马", "限定封赏"], "provisional_tier": false,
  "description": "赤兔专属，战斗前2回合自己获得25点速度",
  "effect": {"kind": "attribute", "bonus": {"attack": 8}} | {"kind": "skill"} | {"kind": "none"},
  "implemented": true
}
```

- `effect.kind = "attribute"`：静态属性类，`bonus` 为六维键的固定加成，**不进引擎**，由 A 的 `items_attribute_bonuses` 汇总。
- `effect.kind = "skill"`：需要在 `data/equipment_skill_defs.json` 有引擎定义；`implemented` 表示定义是否已存在。
- `effect.kind = "none"`：未实装（`implemented: false`）。
- v5.33 实装范围：静态属性类 16 个 = 蛮力、石肤、幽影、符咒、平衡、沉重、迅疾、雄姿、倔强、嘶风、利爪、无畏、轻盈、明朗、学识、幸运；引擎定义 5 个 = 疾驰、突进、护主、出奇、活力。其余 `implemented: false`。
- 兵种适性四条（骑兵、弓兵、枪兵、盾兵）**不写入**此文件。
- 评级：附录 2 为准；附录 3 中附录 2 没有的（15 个专属 + 11 个通用）与「未评估」一律 `T2` 且 `provisional_tier: true`。
- 未收录通用特技部位：利爪 / 无畏 / 明朗 → weapon，轻盈 → mount，暴躁 / 修身 / 回元 / 守心 / 集智 → treasure。`sources` 未收录的写 `[]`。
- 具名装备与其专属特技的对应由 `equipment` 字段体现；`generals` 为专属武将名数组（来自附录 3「专属武将」，按顿号拆分）。

### 4.4 `data/equipment_skill_defs.json`（随库，F 负责创建）

对象：`{"eq_chi_ji": {…引擎定义…}, …}`。引擎定义与 `skills.json` 的 `skill_library` 条目同构，并额外带 `id`、`name`、`description`（逐字取自 4.3）。v5.33 的 5 个定义都是 PASSIVE。

### 4.5 `data/equipment_data.json`（本地，不提交，更新保留；B 负责读写）

```json
{
  "schema_version": 1,
  "seq": 12,
  "items": {
    "e000001": {"id": "e000001", "name": "丈八蛇矛", "type": "weapon", "quality": "legendary",
                "attributes": {"attack": 11.27}, "skills": ["eq_xiong_lie"], "forge_count": 3,
                "holder": "zhang_fei", "created_at": "2026-12-26T12:00:00"}
  },
  "forge_slots": {"weapon": "e000001", "armor": null, "mount": null, "treasure": null},
  "last_forge": {"type": "weapon", "kind": "regen", "summary": "…", "at": "2026-12-26T12:00:00"}
}
```

- 文件缺失或为空对象时视为空库：`seq 0`、`items {}`、四个锻造位 `null`、`last_forge null`。
- 归一化时丢弃未知字段、非法类型 / 品质的条目，悬空的 `forge_slots` / `holder` 引用置空。
- `holder` 是武将 uid（`general_config` 的键）。

### 4.6 A 的纯函数接口（`battle_arena/battle_arena/equipment.py`）

```python
DATA_DIR 默认 = battle_arena/data；所有 load_* 接受 data_dir 关键字（测试传临时目录）。
load_catalog(data_dir=None) -> dict                 # 4.2
load_skills(data_dir=None) -> dict[str, dict]       # id -> 4.3 条目
load_skill_defs(data_dir=None) -> dict[str, dict]   # id -> 4.4 定义；文件缺失返回 {}
empty_state() -> dict                                # 4.5 空库
normalize_state(raw) -> dict                         # 4.5 归一化
failure_chance(forge_count) -> float                 # 本次失败概率：forge_count=该装备已锻次数；0 → 0.0；否则 min(cap, base × 2^(forge_count-1))
quality_distribution(quality) -> dict[str, float]    # 基础概率在 rank ≥ 当前品质内等比放大
generate_item(type, quality, seq, rng, *, catalog, skills, now=None) -> dict   # 4.5 的 item
items_attribute_bonuses(items, skills=None) -> dict[str, float]                 # 六维合计：item.attributes + 静态特技 bonus；无 → 六个 0.0
item_skill_ids(item, holder_name=None, skills=None) -> list[str]                # 可进引擎的特技：kind=skill 且已实装；武将专属需 holder_name ∈ generals
forge(state, type, rng=None, *, catalog, skills, now=None) -> dict              # 原地改 state，返回 outcome
```

`forge` 的 outcome：

```json
{"kind": "first|fail|regen|legendary_reroll", "type": "weapon", "forge_count_before": 0, "forge_count_after": 1,
 "fail_chance": 0.0, "quality_probs": {"common": 0.64, "refined": 0.25, "superior": 0.10, "legendary": 0.01},
 "quality_before": null, "quality_after": "refined", "item_id": "e000007", "removed_item_id": null,
 "summary": "锻造成功：获得精品「精铁剑」", "changes": ["…"]}
```

锻造规则（逐条落实）：

1. 锻造位为空（`state.forge_slots[type]` 为空或指向不存在的装备）→ **首次**：`seq += 1`，按基础概率抽品质，生成新装备入库并占位，`forge_count = 1`。`kind = "first"`。
2. 否则 `n = item.forge_count + 1`，`fail_chance = failure_chance(item.forge_count)`；抽中失败 → 删除该装备（清锻造位，`holder` 随之消失），`kind = "fail"`，`summary = "锻造失败，「<旧名>」已损毁"`。
3. 成功且当前珍品 → `kind = "legendary_reroll"`：名字、品质、`holder` 不变。
   - 属性：按权重 20/30/50 抽「提升 / 持平 / 下降」，幅度在对应区间均匀；总和 = 旧总和 × (1 + 幅度)，限制在 `[min_total, max_total]`（10–20）；各属性同比例缩放，两位小数，四舍五入误差记在最大项，保证总和守恒；属性种类不变。
   - 特技：对每个现有特技独立判定——10% 失去；70% 不变；15% 换成同部位、同评级、不在现有特技里的另一条（专属只允许本装备绑定的）；5% 换成同部位更高一级评级的特技，若已是 T0 或没有可取的，则改为「不足两个时新增一个」（从该装备的池按 4.7 抽一条不重复的）。
4. 成功且当前非珍品 → `kind = "regen"`：按 `quality_distribution(当前品质)` 抽新品质，生成新装备（新名字、新属性、新特技），**保留同一 id 与 `holder`**，替换 `items[id]`。
5. 成功后 `forge_count = n`（珍品重锻也 +1）。

属性生成：总和在 `[min_total, max_total]` 均匀取值并保留两位小数 → 按 `kind_weights` 抽种类数（不超过属性池大小）→ 属性池无放回抽种类 → 分配：每项保底 `min_share`（10%），剩余 90% 用「断棒法」（k−1 个 [0, 0.9] 均匀随机点排序成段）分配；两位小数，误差记在最大项，总和守恒。`attributes` 按六维固定顺序输出，只含抽中的键。

特技生成（仅 superior / legendary）：按 `skill_count_weights` 抽个数 → 逐个从池里抽（不重复）。池与权重见 4.7。

### 4.7 特技池

- 池 = 该装备的专属特技（`equipment == 装备名`）∪ 同部位通用特技（`category == generic` 且 `slot == 装备类型`）。
- 每抽一条：先按 `exclusive_weight`（25%）决定走专属还是通用（该分支为空则走另一支），再在分支内等概率抽未重复的。
- 无可用特技时该次抽取消（条数可能少于抽中的个数）。
- 武将专属（`generals` 非空）可以出现在池里；进引擎时只有穿戴者名字在 `generals` 内才生效。

### 4.8 B 的模块接口（`battle_arena/battle_arena/equipment_data.py`）

```python
DATA_FILENAME = "equipment_data.json"
data_path(data_dir=None) -> Path
load_state(data_dir=None) -> dict            # 读 + normalize_state；文件缺失 / 损坏 → 空库（损坏时不要抛，记日志）
save_state(state, data_dir=None) -> None     # 进程间文件锁 + 临时文件原子替换（复用 team_data._locked 的做法）
holders_map(state, public_generals=None) -> dict   # {uid: {weapon: item_id|null, armor, mount, treasure}}
public_payload(state, *, catalog=None, skills=None, capacity=300) -> dict   # GET /api/equipment 的响应体（见 4.9）
CAPACITY = 300
forge(state, type, rng=None, *, catalog, skills, now=None) -> tuple[outcome, list[str]]   # 调 equipment.forge；返回 outcome 与受影响武将 uid
set_forge_slot(state, type, item_id=None) -> list[str]
equip(state, item_id, uid) -> list[str]      # 该武将已有同类型装备则自动卸下；装备原来有人穿则自动卸下
unequip(state, item_id) -> list[str]
discard(state, item_id) -> list[str]         # 穿戴中 / 在锻造位则一并清掉
```

校验失败一律抛 `ConfigError("中文提示")`，提示文案：`锻造位类型无效`、`装备不存在`、`武将不存在`、`库藏已满（300/300），请先丢弃装备`。

### 4.9 HTTP 接口

- `GET /api/equipment` →

```json
{"ok": true, "items": [item…按 seq 升序], "holders": {uid: {weapon, armor, mount, treasure}},
 "forge_slots": {weapon, armor, mount, treasure}, "last_forge": null, "capacity": 300,
 "catalog": {"types": [...], "attributes": [...], "qualities": [...],
             "names": {type: {quality: [...]}},
             "skills": {id: {"name", "slot", "tier", "category", "description", "implemented", "effect"}}}}
```

- `POST /api/equipment`，请求体带 `action`：

| action | 额外字段 | 响应（在 GET 响应的基础上） |
|---|---|---|
| `forge` | `type` | `outcome`（4.6）、`generals`（受影响武将的公开条目数组） |
| `set-forge-slot` | `type`, `item_id`（可空） | `generals` |
| `equip` | `item_id`, `uid` | `generals` |
| `unequip` | `item_id` | `generals` |
| `discard` | `item_id` | `generals` |

写操作成功后 `self.server.catalog = self._reload_catalog()`，并返回完整的最新状态（items / holders / forge_slots / last_forge），前端直接整体替换。`generals` 的公开条目里带 `equipment_bonuses`（4.10）。

### 4.10 战斗接入（C）

- `GeneralConfig` 新增 `equipment_skills: tuple[SkillSpec, ...] = ()`，从武将配置的 `"equipment_skills": [skill_id, …]` 解析；定义须在 `skill_library`；**不计入携带上限、不参与同队同名战法与拓印限制等校验**。
- 引擎 `SkillSlot` 新增 `EQUIPMENT_1 = 3`、`EQUIPMENT_2 = 4`（vendored 修改，登记到 `VENDORED_ENGINE_NOTICE.md`）；`builder._register_skills` 为装备特技注册 `SkillRuntime`；来自这两个槽的触发**豁免伪报过滤**。
- `web_data.build_battle_config`：取属性后，对该武将穿戴的装备调用 `equipment.items_attribute_bonuses` 累加六维；调用 `equipment.item_skill_ids(item, holder_name)` 收集特技 id，写入 `general_config["equipment_skills"]`，并把 `equipment.load_skill_defs()` 里的对应定义放进 `skill_library`。穿戴数据来自 `equipment_data.load_state()`。
- 目录：`build_catalog` 给每个公开武将加 `equipment_bonuses`（六维 dict，无装备为六个 0.0）。
- **无装备数据文件、或无人穿戴时，战斗输出与改前逐字节一致**（parity / 金样不变）。
- 「自带战法发动率 +X%」类特技本版不实装，不改 `action_specs.py`（留给后续批次；若确需新增来源，放框架层并同步 CUSTOM_SKILLS 双镜像）。

### 4.11 前端标记契约（D 输出 ↔ E 写样式）

```html
<!-- 库藏页 -->
<section class="arsenal-page">
  <header class="arsenal-head">
    <h2 class="arsenal-title">库藏</h2>
    <nav class="arsenal-tabs">
      <button class="arsenal-tab is-active" data-action="arsenal-tab" data-tab="library">装备库</button>
      <button class="arsenal-tab" data-action="arsenal-tab" data-tab="forge">装备铸造</button>
    </nav>
  </header>
  <div class="arsenal-body">…</div>
</section>

<!-- 装备库 -->
<div class="equip-library">
  <div class="equip-toolbar">
    <button class="equip-filter is-open?" data-action="equip-filter" data-filter="sort">排序 ▲</button>
    <button class="equip-filter" data-action="equip-filter" data-filter="type">类型 ▲</button>
    <button class="equip-filter" data-action="equip-filter" data-filter="quality">品质 ▲</button>
    <div class="equip-filter-menu">   <!-- 只在打开时渲染，跟在对应按钮之后 -->
      <button class="equip-filter-option is-selected?" data-action="equip-filter-pick" data-filter="type" data-value="all">全部</button>…
    </div>
  </div>
  <div class="equip-list-wrap">
    <table class="equip-table">
      <thead><tr><th class="col-quality">品质</th><th class="col-type">类型</th><th class="col-holder">持有</th><th>详情</th></tr></thead>
      <tbody>
        <tr class="equip-row is-quality-legendary" data-item-id="e000001">
          <td class="equip-quality"><span class="equip-glyph">武</span><span class="equip-name">丈八蛇矛</span></td>
          <td class="equip-type">武器</td>
          <td class="equip-holder">张飞 / <button class="equip-act" data-action="equip-pick-general" data-item-id="…">穿戴</button></td>
          <td class="equip-detail">
            <span class="equip-attrs">武力+11.27</span>
            <span class="equip-skill is-unimplemented?" title="效果原文">雄烈</span>
            <span class="equip-row-actions">
              <button class="equip-act" data-action="equip-unequip" data-item-id>卸下</button>
              <button class="equip-act" data-action="equip-to-forge" data-item-id>放入锻造位</button>
              <button class="equip-act is-danger" data-action="equip-discard" data-item-id>丢弃</button>
            </span>
          </td>
        </tr>
      </tbody>
    </table>
    <p class="equip-empty">暂无装备，前往「装备铸造」锻造第一件装备。</p>
  </div>
  <footer class="equip-foot">
    <span class="equip-capacity">可容纳 <b>12</b>/300</span>
    <input class="equip-search" data-equip-search placeholder="装备名称">
  </footer>
</div>

<!-- 装备铸造 -->
<div class="forge-layout">
  <nav class="forge-types">
    <button class="forge-type is-active" data-action="forge-type" data-type="weapon">武器</button>…
  </nav>
  <section class="forge-panel">
    <p class="forge-empty">锻造位为空，本次锻造必定成功。</p>
    <!-- 或 -->
    <div class="forge-current">
      <div class="forge-item"><span class="equip-glyph">武</span><span class="equip-name is-quality-…">丈八蛇矛</span>
        <span class="equip-attrs">…</span><span class="equip-skill">…</span></div>
      <p class="forge-count">已锻造 3 次</p>
    </div>
    <div class="forge-odds">
      <p>本次失败概率 <b>1%</b></p>
      <p class="forge-quality-odds">凡品 64% · 精品 25% · 上品 10% · 珍品 1%</p>
    </div>
    <div class="forge-actions">
      <button class="btn forge-btn" data-action="forge-run">锻造</button>
      <button class="btn ghost" data-action="forge-drop">放下</button>
    </div>
    <div class="forge-result is-ok?|is-fail?">最近一次结果文案</div>
  </section>
</div>

<!-- 武将详情「装备」页签 -->
<div class="general-detail">
  <div class="detail-section">
    <div class="detail-title-row"><h3>装备</h3></div>
    <div class="equip-slots">
      <button class="equip-slot is-filled? is-quality-…?" data-action="equip-slot-pick" data-type="weapon">
        <span>武</span><small>武器</small><em class="equip-slot-name">丈八蛇矛</em>
      </button>×4
    </div>
  </div>
  <div class="detail-section">
    <h3>持有装备</h3>
    <ul class="equip-owned">
      <li class="equip-owned-row">
        <span class="equip-glyph">武</span><span class="equip-name is-quality-…">…</span><span class="equip-attrs">…</span><span class="equip-skill">…</span>
        <button class="equip-act" data-action="equip-wear" data-item-id>穿戴</button>
        <button class="equip-act" data-action="equip-unequip" data-item-id>卸下</button>
      </li>
    </ul>
  </div>
</div>
```

- 品质色类名：`is-quality-common|refined|superior|legendary`。
- 选将弹窗（穿戴时选武将）：`state.modal = {kind: "equip-pick", itemId}`，面板 `.modal-panel.equip-pick-panel`，武将行 `button.equip-pick-general[data-action="equip-pick-apply"][data-uid]`，内含 `portraitHtml` 输出与名字、该武将当前该类装备名（`.equip-pick-held`）。
- 丢弃确认：`state.modal = {kind: "equip-discard-confirm", itemId}`，面板 `.modal-panel.equip-confirm-panel`，按钮 `data-action="equip-discard-confirm"` / `close-modal`。

### 4.12 前端状态与行为（D）

- `ROUTE_TITLES` 加 `arsenal: '库藏'`；`index.html` 顶栏与抽屉在「战法库」之后加 `data-nav="arsenal"` 的「库藏」。
- `state.arsenal = { tab: 'library', sort: 'quality-desc', type: 'all', quality: 'all', query: '', openFilter: null, forgeType: 'weapon', busy: false }`；`state.equipment = null`（未加载）→ `loadEquipment()`（GET `/api/equipment`）在目录就绪后调用，失败 toast。
- 写操作封装 `equipmentAction(payload)`：`busy` 防重入 → POST → 整体替换 `state.equipment` → `applyUpdatedGenerals(payload.generals)` → `render()`；失败 toast `payload.error`。
- 排序项：品质从高到低 `quality-desc`、品质从低到高 `quality-asc`、类型 `type`、名称 `name`。类型 / 品质筛选含「全部」。
- `lineupSlotData` 每槽加 `equipment`：该武将穿戴装备的签名串（id + forge_count + 属性 + 特技，按类型排序拼接；无则空串）。
- 武将详情「详情」页与布阵卡：属性显示 = 原面板值 + `general.equipment_bonuses[key]`，装备带来的部分用 `<span class="attr-equip-bonus">+8</span>` 金色标注（沿用兵种宝物标注适性的做法）。
- 空位锻造显示「锻造位为空，本次锻造必定成功。」；结果文案：`锻造成功：获得精品「精铁剑」`、`锻造失败，「丈八蛇矛」已损毁`、`珍品重锻：属性总和提升 18%`、`珍品重锻：特技「疾驰」失去` 等，逐字由 outcome.summary 给出。

## 5. 任务包细则

### A 装备核心（文件：`battle_arena/battle_arena/equipment.py`、`data/equipment_catalog.json`、`data/equipment_skills.json`、`tests/test_equipment_forge.py`）

1. 按 4.2、4.3 建两个数据文件；附录 1 → 目录，附录 2 + 附录 3 → 特技元数据。目录读不到 xlsx 就按附录 1 手录（xlsx 仅作参照，不要在代码里读它）。
2. `equipment.py` 实现 4.6 全部函数（纯函数、随机源可注入、不读写用户真实 data；`load_*` 才读文件）。
3. 测试 `tests/test_equipment_forge.py`：固定随机源逐分支断言——首次锻造、失败（各 forge_count 的概率与封顶）、品质等比放大（四种当前品质的分布）、属性总和与上下限、种类数权重、最低占比、两位小数与总和守恒、特技个数与不重复、池的构成（专属 / 通用、部位限制）、武将专属过滤、珍品重锻三档幅度与边界（10–20）、特技四档判定、`items_attribute_bonuses` 含静态特技、数据文件自检（83 件具名装备、附录 2 的 81 条评级、无兵种适性四条、id 唯一）；再用大样本（≥ 2 万次）做分布校验（各品质频率与理论值相对误差 < 10%）。
4. 闸门：`-m unittest tests.test_equipment_forge` 全绿；数据文件 JSON 合法；`validate_skills.py` 不涉及（本包不碰 skills.json）。

### B 存储与接口（文件：`battle_arena/battle_arena/equipment_data.py`、`battle_arena/battle_arena/web_server.py`、根 `.gitignore`、`battle_arena/.gitignore`、`battle_arena/battle_arena/app_update.py`、`android/app/src/main/java/com/sanarena/app/MainActivity.kt`、`tests/test_equipment_data.py`、`tests/test_web_server.py`）

1. `equipment_data.py` 实现 4.8（引用 A 的 `battle_arena.equipment`；A 的模块尚未出现时在测试里用 `unittest.mock` 打桩，**不得自己创建 equipment.py**）。
2. `web_server.py`：import、`GET /api/equipment`、POST 白名单加 `/api/equipment`、`do_POST` 分支（五个 action），响应按 4.9；错误走既有 `ConfigError` → 400。
3. 保护清单：`app_update.py` 的 `PROTECTED_FILES` 加 `data/equipment_data.json`；两份 `.gitignore` 加 `data/equipment_data.json` 及其 `.lock` / `.tmp`（照 existing 段落写注释「v5.33 装备库纯本地数据」）；`MainActivity.kt` 的 `PROTECT_FILES` 同步加。
4. 测试：`tests/test_equipment_data.py`（临时目录：空库读写、归一化丢弃脏数据、五个操作的成功与报错文案、容量满时拒绝首次锻造、原子写）；`tests/test_web_server.py` 追加路由与校验用例（照 `test_troop_treasure_route_and_validation_errors` 的写法；**起真实服务时必须让 data 目录指向临时目录**，绝不让测试写用户真实 `data/equipment_data.json`）。
5. 闸门：`-m unittest tests.test_equipment_data tests.test_web_server` 全绿。

### C 战斗接入（文件：`battle_arena/battle_arena/web_data.py`、`config.py`、`builder.py`、`sgs_v2/battle_core/skill_runtime.py`、`Guide/引擎说明/VENDORED_ENGINE_NOTICE.md`、`tests/test_equipment_battle.py`）

1. `config.py`：`GeneralConfig.equipment_skills` 字段 + 解析 + 校验（定义须在 skill_library；不计上限、不查重）。
2. `skill_runtime.py`：`SkillSlot` 增 `EQUIPMENT_1 = 3`、`EQUIPMENT_2 = 4`；排查引擎内对槽位域 `{0,1,2}` 的硬假设并修正到最小；`builder._register_skills` 注册；伪报过滤对装备槽豁免；在 `VENDORED_ENGINE_NOTICE.md` 追加本地修改批次。
3. `web_data.py`：按 4.10 接入（穿戴数据用 `equipment_data.load_state()`；B 的模块未就绪时测试里打桩，不得自己创建该文件）；`build_catalog` 加 `equipment_bonuses`。
4. 测试 `tests/test_equipment_battle.py`：内联配置挂一个最简 PASSIVE 伪特技（用 `skill_library` 内联定义）→ 断言注册、生效、伪报豁免；`equipment_skills` 解析与校验；**无装备时 `build_battle` 输出与改前逐字节一致**（用固定种子跑一场对比 report 文本；改前后各跑一次的基线由本包自己在改动前先保存到临时目录）。
5. 闸门：`-m unittest tests.test_equipment_battle` 全绿；另跑 `tests.test_web_data`、`tests.test_config*`（如有）确认无回归。

### D 前端逻辑（文件：`battle_arena/battle_arena/web/app.js`、`battle_arena/battle_arena/web/index.html`、`tests/test_web_data.py`；**不碰 styles.css**）

1. 按 4.11、4.12 实现：导航项、路由、`state.arsenal` / `state.equipment`、`renderArsenalPage()`（两个子页）、选将与丢弃确认弹窗、`renderEquipmentTab` 实装、面板装备加成标注、指纹、`loadEquipment()` / `equipmentAction()`。标记严格照契约，类名一字不差。
2. `tests/test_web_data.py` 追加契约用例（整文件断言 + 函数切片断言，照 334-357、377-406 的写法）：导航项、路由、各 `data-action`、`/api/equipment`、`lineupSlotData` 切片含 `equipment`、`renderEquipmentTab` 不再含「暂未开放」。
3. 闸门：`node --check battle_arena/web/app.js`；`-m unittest tests.test_web_data` 全绿。

### E 前端样式（文件：`battle_arena/battle_arena/web/styles.css`；**不碰 app.js / index.html**）

1. 按 4.11 的类名写样式，全部新规则写在**文件末尾** v5.33 区块（媒体查询在基础规则之后）。横屏参考：库藏列表是一行一件（品质 / 类型 / 持有 / 详情四列，表头浅米金纸底）；竖屏参考：每件装备折成多行，筛选与搜索在列表下方。装备铸造横屏：左侧四个类型选项竖排、右侧面板；竖屏：类型选项横排在下方。武将详情装备页签沿用现有 `.equip-slots` 并补齐已穿戴态。
2. 品质色用 4.1 的四个颜色；未实装特技标签弱化（灰、虚线边）。
3. 自检：临时预览页放 `C:/Users/Administrator/AppData/Local/Temp/zcode-v533/preview/`（`<link>` 仓库 styles.css，按契约放假数据），只用内置浏览器自己的标签页，在 1280×720 / 390×844 / 360×640 / 844×390 量测不溢出。可只读使用主会话稍后起的 8123 服务（若已起）。
4. 闸门：花括号配平；文件尾为 v5.33 区块；diff 仅 styles.css。

### F 特技第一批（C 完成后启动；文件：`data/equipment_skill_defs.json`、`tests/test_equipment_skills_batch1.py`）

1. 为疾驰、突进、护主、出奇、活力写 PASSIVE 定义（id 取 A 的 `equipment_skills.json`）：前四个 =「战斗前 2 回合，自己获得 25 点对应属性」，活力 =「提高 5% 统率」。写法参考 `wei_wu_bing_zhao`（data/skills.json:1054 起，`attribute` 动作 + `min_round/max_round` 或持续时间）；`removable: false`。
2. 把 A 文件里这五条的 `implemented` 置为 true、`effect.kind = "skill"`（A 先按此写好则只核对）。
3. 测试：内联阵容 + `parse_config({"skill_library": {defs…}, …})`，`equipment_skills` 挂载，断言前 2 回合属性 +25、第 3 回合回落、活力 +5%；伪报下仍生效；无特技时无变化。
4. 闸门：`-m unittest tests.test_equipment_skills_batch1` 全绿；不动 `skills.json` / `skill_config.json`。

### G 文档（文件：`Guide/对战网页设计计划/WEB_UI_PLAN.md`、`Guide/维护注意事项.md`、`Guide/手机app设计说明/手机端说明.md`、`Guide/项目阅读指南/项目阅读指南.md`、`battle_arena/README.md`（根 README 是符号链接）、`battle_arena/data/README.md`、`AI协作日志.md`、`Guide/暂未实现部分/三战官方战法暂未实现机制.md`）

按本文件的设计与契约写：WEB_UI_PLAN 新增 Phase 28（库藏页、装备库、装备铸造、详情页装备页签、`/api/equipment`、战斗接入）；维护注意事项加「本地文件保护清单三处同步」「特技定义文件与 skills.json 分离」「改引擎槽位须登记 VENDORED」；手机端说明（库藏页竖屏、本地数据更新保留、安卓保护清单源码已改待打包）；阅读指南核对行 / 文件表 / 版本表 v5.33 行 / §9 测试表 / 文件树 / 附录；README ×2 功能描述与数据文件说明；未实装特技逐条记入「暂未实现机制」。凡用例数 / 全量结果 / 浏览器结论写「待回填」。闸门：无 `\x0b`、表格列对齐。

## 6. 执行流程（主会话）

0. 落本计划文件；记忆（本地文件默认不提交、子代理 5.3-flash、画布表格抓取要点）。
1. 同一条消息启动 A / B / C / D / E / G；C 完成并复核后启动 F。
2. 集成复核：逐包 diff → 标记 ↔ 样式类名对账 → `node --check` → 全量（基线 `Ran 1972 OK (skipped=2)`）→ 内置浏览器实测。
3. 文档计数回填 → commit `feat: v5.33 …` → `git tag -a u-<短SHA12> -m "发布 u-<短SHA12>"` → `git push origin --follow-tags`。

## 7. 验证清单

- 全量测试绿、`node --check` 通过、无装备时战斗输出与改前逐字节一致、用户数据 md5 不变（测试不落真实 data）。
- 内置浏览器（`python -m battle_arena web --port 8123`，不带 `--open`）：
  1. 顶栏与竖屏抽屉出现「库藏」，进入后默认「装备库」，空库提示正确。
  2. 装备铸造：选武器 → 空位锻造成功入库并占位；连锻到失败（用小概率可复现的方式或多次），装备消失、位清空；「放下」后位空、装备留在库中。
  3. 装备库：排序 / 类型 / 品质筛选、搜索、容量、穿戴（选将弹窗）、卸下、放入锻造位、丢弃（二次确认）。
  4. 武将详情「装备」页签：四槽与持有列表、穿戴 / 卸下；详情面板属性出现金色装备加成；布阵卡同样。
  5. 换装后旧战报失效（指纹变化）。
  6. 横屏 1280×720 与竖屏 390×844、360×640 两个子页不溢出。
  7. 手机端说明与保护清单一致（仅文档核对）。

## 8. 风险与回滚

- 引擎槽位扩展是唯一的 vendored 改动：若发现引擎对 `{0,1,2}` 假设过深，退回「特技并入自带战法槽的额外触发器」方案并上报。
- 纯增量改动、不动既有战法数据：出问题 `git revert` 单提交即可。
- 特技效果分批：未实装的在界面上明确标注，不会静默无效。

---

## 附录 1：装备目录（`Guide/装备/三战防具与武器名单.xlsx`，83 件）

- 防具 珍品（8）：金丝软甲、玄铁连环甲、八宝夜明铠、紫金狻猊甲、兽面连环铠、凤翅黄金甲、吞天麒麟甲、亮金龙鳞甲
- 防具 上品（6）：黑光铠、赤铜甲、寒铁铠、大叶青铜甲、银龙甲、镔铁重甲
- 武器 珍品（9）：七星宝刀、倚天剑、青釭剑、雌雄双股剑、古锭刀、青龙偃月刀、丈八蛇矛、铁脊蛇矛、方天画戟
- 武器 上品（8）：双铁戟、养由基弓、金马槊、百辟刀、地瓜锤、东胡飞弓、檀弓、锯齿刀
- 宝物 珍品（17）：孙子兵法、孟德新书、战国策、史记、易经、庄子、诗经、礼记、青囊书、太平清领道、伤寒杂病论、遁甲天书、太平要术、和氏璧、五岳真形图、三皇内文、长生镜
- 宝物 上品（17）：六韬、三略、孙膑兵法、墨子、魏公子兵法、商君书、周书阴符、春秋左氏传、罗绮香囊、太玄生符、老君入山符、玉龙纹璧、错金博山炉、九鼎神丹经、父己角、饕餮纹鼎、青铜博山炉
- 坐骑 珍品（13）：赤兔、绝影、的卢、爪黄飞电、白鹄、乌云踏雪、快航、四轮车、卷毛赤兔马、乌骓、追电、蹑景、翻羽
- 坐骑 上品（5）：赤电、白龙、宛天马、汗血宝马、黄骠马

凡品 / 精品通用名草稿（`draft_note` 标注，待用户修订）：

- 武器 凡品：长刀、铁枪、环首刀、手戟；精品：精铁剑、三尖刀、凤嘴刀、马槊
- 防具 凡品：皮甲、布甲、竹甲、皮盔；精品：铁札甲、锁子甲、兽皮袍、护心镜
- 坐骑 凡品：驽马、黄骒、青骢马、黑马；精品：河曲马、黑鬃马、白蹄马、灰骠
- 宝物 凡品：竹简、铜镜、陶砚、木牍；精品：玉佩、古钱、漆盒、绢图

xlsx 里坐骑行填写的专属特技与效果：赤兔·疾驰、绝影·突进、的卢·护主、爪黄飞电·出奇、白鹄·扶危、乌云踏雪·赳螑、快航·千钧、四轮车·天机；卷毛赤兔马 / 乌骓 / 追电 / 蹑景 / 翻羽写「无（仅随机携带通用坐骑特技）」——**翻羽按用户裁决采用「踔厉」**，其余四匹无专属。

## 附录 2：飞书评级表抓取结果（81 条）

格式：名称(评级, 专属装备, 来源)。来源：锻=锻造 驯=驯马 寻=寻访 货=货布商店 限=限定封赏 霸=霸业限定封赏。

**武器 29**：无双(T0,月牙戟,锻)；无双(T1,方天画戟,锻+限)；弓神(T2,养由基弓,锻+限)；神算(T2,白羽扇,锻+货)；虎峙(T2,丈八蛇矛,锻+限)；龙骧(T3,青龙偃月刀,锻+限)；雄烈(T1,丈八蛇矛,锻+货)；武圣(T1,青龙偃月刀,锻+限)；天公(T1,九节杖,锻+限)；连营(T3,雕金剑,锻)；神医(T3,银尖刀,锻)；乐奏(T2,颂瑟,锻+货)；神威(T3,湛金枪,锻+货+霸)；天命(T2,思召刀,锻+霸)；号令(T1,思召刀,锻+霸)；奇袭(T3,雕弓长箭,锻+霸)；雄才(T2,古锭刀,锻+限)；胆略(T2,青釭剑,锻+货)；奸雄(T0,倚天剑,锻)；昭烈(T2,雌雄双股剑,锻+限)；凝神(T2,通用,锻+限)；妖气(T1,通用,锻)；回响(T2,七星宝刀,锻+货)；蛮力(T2,通用,锻)；石肤(T2,通用,锻)；幽影(T2,通用,锻)；平衡(T3,通用,锻+限)；符咒(T1,通用,锻)；贤明(未评估→T2,斩蛇剑,寻访)

**防具 22**：擐甲(T1,鎏金盔,锻+货)；活力(T1,吞天麒麟甲,锻+货)；逆鳞(T2,亮金龙鳞甲,锻+限)；荣光(T3,凤翅黄金甲,锻+货)；周旋(T2,紫金狻猊甲,锻+霸)；援助(T0,八宝夜明铠,锻+霸)；佳人(T2,锦貂裘,锻+限)；奇算(T2,蚕丛锦衣,锻+霸)；华服(T1,文绣披,锻+货)；雍雅(T1,深衣,货)；精锐(T1,玄甲,锻+货)；乔装(T1,行商白衣,锻+货)；灼裂(T1,玄铁连环甲,锻+货)；灵动(T0,金丝软甲,锻+限)；沉重(T1,通用,锻)；刚毅(T3,通用,锻)；祝福(T3,通用,锻)；荆棘(T2,通用,锻+货+限)；精神(T2,通用,锻+霸)；忍让(T3,通用,锻)；躲闪(T3,通用,锻+限)；长虑(T1,巾帼女衣,货)

**坐骑 14**：赳螑(T1,乌云踏雪,驯+霸)；雄姿(T2,通用,驯+货)；倔强(T2,通用,驯+货)；护主(T1,的卢,驯+限)；扶危(T1,白鹄,驯+霸)；嘶风(T2,通用,驯+货)；突进(T1,绝影,驯)；出奇(T0,爪黄飞电,驯+霸)；疾驰(T1,赤兔,驯+限)；踩踏(T1,通用,驯+霸)；忠诚(T3,通用,驯)；迅疾(T2,通用,驯+货)；冲阵(T2,通用,驯)；天机(T0,四轮车,货)

**宝物 16**：谋攻(T1,孙子兵法,寻+货)；反间(T1,孟德新书,寻+货)；长健(T0,青囊书,寻+货)；行雨(T2,太平清领道,霸)；济世(T2,青囊书,霸)；奇门(T1,遁甲天书,霸)；道纲(T2,太平要术,霸)；王道(T0,和氏璧,寻)；望族(T3,袁氏家谱,寻+霸)；风声(T1,铃毦,寻)；机巧(T3,机关兽,寻+霸)；枭姬(T2,无,寻+霸)；刚体(T2,通用,寻+霸)；好学(T2,通用,寻+限)；机谋(T2,通用,霸)；祈祷(T3,通用,寻+货)

飞书未收录（一律 T2，`provisional_tier: true`）：专属 15 个——御策(倚天剑,曹操)、无惧(月牙戟,张辽)、踔厉(翻羽)、酣战(角端弓,太史慈)、鏖兵(织锦战袍,关银屏)、沉势(铁脊蛇矛)、劈风(斩马刀)、应变(吴起兵法)、治军(孟德新书,曹操)、明略(黑羽扇,司马懿)、锋啸(斩马刀,马岱)、惊鸿(射日弓,孙尚香)、兴师(绿沉枪,姜维)、破势(赤兔,关羽/吕布)、玄妙(青懒衣,左慈)；通用 11 个——利爪、无畏、轻盈、明朗、学识、幸运、暴躁、修身、回元、守心、集智。

## 附录 3：slgsim 简中站装备特技（111 条）

格式：名称|类别|部位|适配装备|专属武将|效果原文。「通用／未注明」在简中站未标部位；部位按附录 2（未收录的按裁决）。

```
武圣|武将专属|武器|青龙偃月刀|关羽|青龙偃月刀专属，关羽装备时，自带战法发动率增加5%
昭烈|武将专属|武器|雌雄双股剑|刘备|雌雄双股剑专属，刘备装备时，战斗中普通攻击有12%概率使目标缴械，持续1回合
无双|武将专属|武器|方天画戟|吕布|方天画戟专属，吕布装备时，战斗首回合自己获得连击状态
雄烈|武将专属|武器|丈八蛇矛|张飞|丈八蛇矛专属，张飞装备时，战斗前2回合自身获得破阵状态
奸雄|武将专属|武器|倚天剑|曹操|倚天剑专属，曹操装备时，战斗首回合我军群体（2-3人）行动前获得洞察状态，行动后洞察消失。
胆略|武将专属|武器|青釭剑|赵云|青釭剑专属，赵云装备时，提高5%会心几率和倒戈
雄才|武将专属|武器|古锭刀|孙坚、孙策、孙权|古锭刀专属，孙坚、孙策、孙权装备时，战斗首回合自己获得70%群攻
弓神|武将专属|武器|养由基弓|黄忠|养由基弓专属，黄忠装备时，战斗前2回合自己获得必中状态
回响|装备专属|武器|七星宝刀||七星宝刀专属，提高1.5%主动战法发动几率
灵动|装备专属|防具|金丝软甲||金丝软甲专属，战斗首回合自己获得1次抵御
灼裂|装备专属|防具|玄铁连环甲||玄铁连环甲专属，战斗首回合自己获得反击效果（伤害率125%），该效果最多生效2次
援助|装备专属|防具|八宝夜明铠||八宝夜明铠专属，战斗首回合自己会援护所有友军
荣光|装备专属|防具|凤翅黄金甲||凤翅黄金甲专属，受到谋略伤害时，有4%几率免疫此次伤害
活力|装备专属|防具|吞天麒麟甲||吞天麒麟甲专属，提高5%统率
逆鳞|装备专属|防具|亮金龙鳞甲||亮金龙鳞甲专属，受到伤害时，有3%几率获得10%会心，持续2回合，可叠加2次
疾驰|装备专属|坐骑|赤兔||赤兔专属，战斗前2回合自己获得25点速度
护主|装备专属|坐骑|的卢||的卢专属，战斗前2回合自己获得25点统率
出奇|装备专属|坐骑|爪黄飞电||爪黄飞电专属，战斗前2回合自己获得25点智力
突进|装备专属|坐骑|绝影||绝影专属，战斗前2回合自己获得25点武力
谋攻|装备专属|宝物|孙子兵法||孙子兵法专属，战斗第3回合开始时，对敌军单体施加计穷状态，持续1回合
反间|装备专属|宝物|孟德新书||孟德新书专属，战斗第3回合开始时，对敌军单体施加混乱状态，持续1回合
长健|装备专属|宝物|青囊书||青囊书专属，战斗首回合，己方全体获得急救效果，每次受到伤害时回复一定兵力（治疗率10%，受智力影响）
王道|装备专属|宝物|和氏璧||和氏璧专属，战斗前2回合，提高自身20%会心（触发时兵刃伤害提高100%）和奇谋几率（触发时谋略伤害提高100%）
蛮力|通用||||提高8点武力
石肤|通用||||提高8点统率
幽影|通用||||提高8点速度
符咒|通用||||提高8点智力
平衡|通用||||提高3点武力、智力、统率、速度
妖气|通用||||普通攻击后，使自身恢复一定兵力（回复率10%)
凝神|通用||||提高2%会心几率（触发时兵刃伤害提高100%）
祝福|通用||||受到普通攻击时，减少10点伤害
荆棘|通用||||受到普通攻击时，反弹5%伤害
刚毅|通用||||有1%概率不受敌军负面状态影响
躲闪|通用||||每回合有6%概率获得1次抵御
精神|通用||||降低5%受到谋略伤害
忍让|通用||||受到普通攻击时，提高3点统率，持续1回合，最多叠加3次
沉重|通用||||提升15点统率，降低5速度
迅疾|通用||||提升8点速度
忠诚|通用||||兵力低于30%时，提高10点统率、速度
冲阵|通用||||首次造成伤害时使目标损失兵力（损失量为速度的280%）
踩踏|通用||||普通攻击之后，使目标损失兵力（损失量为速度的35%）
学识|通用||||提高8点政治
幸运|通用||||提高8点魅力
好学|通用||||战斗后获得经验提高10%
刚体|通用||||降低3%受到伤害
暴躁|通用||||提高3%造成伤害
祈祷|通用||||受到治疗时，提高8%治疗效果
神算|武将专属|武器|白羽扇|诸葛亮|白羽扇专属，诸葛亮装备时，战斗首回合，我军群体受到谋略攻击的伤害降低7%（受智力影响）
天公|武将专属|武器|九节杖|张角|九节杖专属，张角装备时，自带战法发动时有70%几率会额外施放一次谋略攻击
乐奏|武将专属|武器|颂瑟|周瑜|颂瑟专属，周瑜装备时，提高3%主动战法发动几率
无惧|武将专属|武器|月牙戟|张辽|月牙戟专属，张辽装备时，战斗前2回合，自身免疫缴械状态
佳人|武将专属|防具|锦貂裘|貂蝉|锦貂裘专属，貂蝉装备时，每回合有25%几率恢复一定兵力（回复率100%)
华服|武将专属|防具|文绣披|甘宁|文绣披专属，甘宁装备时，提高12%会心伤害
乔装|武将专属|防具|行商白衣|吕蒙|行商白衣专属，吕蒙装备时，自带战法造成控制的概率提高6%，战斗第2回合，使敌军群体（1-2人）处于遇袭状态
擐甲|武将专属|防具|鎏金盔|司马懿|鎏金盔专属，司马懿装备时，战斗前4回合，受到伤害降低4%
天机|武将专属|坐骑|四轮车|诸葛亮|四轮车专属，诸葛亮装备时，自带战法的触发几率增加4%
长虑|武将专属|防具|巾帼女衣|司马懿|巾帼女衣专属，司马懿装备时，提高10%奇谋伤害，并使自身获得攻心的效果提高30%
奇门|武将专属|宝物|遁甲天书|左慈|遁甲天书专属，左慈携带时，我方仙人获得金丹秘术的规避时，额外获得10%规避
行雨|武将专属|宝物|太平清领道|于吉|太平清领道专属，于吉携带时，兴云布雨的水攻持续回合增加1-2回合
道纲|武将专属|宝物|太平要术|张角|太平要术专属，张角携带时，我方黄巾军和仙人统率属性会增加自身智力属性的6%
济世|武将专属|宝物|青囊书|华佗|青囊书专属，华佗携带时，自带战法施加目标数量20%概率变为我军全体
利爪|通用||||提高5点武力
无畏|通用||||提高5点统率
轻盈|通用||||提高5点速度
明朗|通用||||提高5点智力
雄姿|通用||||提升8点智力
倔强|通用||||提升8点统率
嘶风|通用||||提升8点武力
龙骧|武将专属|武器|青龙偃月刀|关兴|青龙偃月刀专属，关兴装备时，标记首次对我军主将造成伤害的目标，自身对该目标造成伤害提高10%
虎峙|武将专属|武器|丈八蛇矛|张苞|丈八蛇矛专属，张苞装备时，首回合提高自带战法15%发动率
赳螑|武将专属|坐骑|乌云踏雪|张飞|乌云踏雪专属，张飞携带时，第4回合行动前有50%的几率使敌军群体（1-2人）陷入缴械状态，无法进行普通攻击，持续1回合
周旋|装备专属|防具|紫金狻猊甲||紫金狻猊甲专属，自身兵力首次低于70%时，使自己获得9%倒戈，持续2回合。
机谋|通用||||自身施加的负面状态有6%的几率变为不可被清除
扶危|装备专属|坐骑|白鹄||白鹄专属，自身造成的恢复效果提升6%
连营|武将专属|武器|雕金剑|陆逊|雕金剑专属，陆逊装备时，首次施放火烧连营有30%概率额外施加1次灼烧状态
望族|武将专属|宝物|袁氏家谱|袁术|袁氏家谱专属，袁术装备时，首回合获得玉玺的概率提升至65%
贤明|装备专属|武器|斩蛇剑||斩蛇剑专属，战斗第3回合，清除我军随机单体的负面状态
奇算|武将专属|防具|蚕丛锦衣|法正|蚕丛锦衣专属，法正装备时，自带战法发动率及效果判定成功概率提升3%
机巧|武将专属|宝物|机关兽|黄月英|机关兽专属，黄月英装备时，自带战法伤害降低效果改为我军单体
风声|装备专属|宝物|铃毦||铃毦专属，战斗首回合，普通攻击后使随机敌军武将进入禁疗状态，持续1回合
奇袭|武将专属|武器|雕弓长箭|夏侯渊|雕弓长箭专属，夏侯渊装备时，自带战法对已有计穷状态的敌军额外造成一次兵刃伤害（伤害率30%）
天命|武将专属|武器|思召刀|袁绍|思召刀专属，袁绍装备时，与袁绍阵营相同的我军武将造成伤害提升2.5%
精锐|装备专属|防具|玄甲||玄甲专属，使自身受到的兵刃伤害降低5%
号令|武将专属|武器|思召刀|SP袁绍|思召刀专属，SP袁绍装备时，箭楼发射时机由自身行动时改为回合开始时
雍雅|装备专属|防具|深衣||深衣专属，自身速度降低20%，智力提升3%
神医|武将专属|武器|银尖刀|华佗|银尖刀专属，华佗装备时，战斗第5-8回合，自身获得急救效果（治疗率30%，受智力影响）
神威|武将专属|武器|湛金枪|马超|湛金枪专属，马超装备时，自身武力提升18点（受速度影响）
惊鸿|武将专属|武器|射日弓|孙尚香|射日弓专属，孙尚香装备时，战斗第4回合起，自身获得必中状态
劈风|装备专属|武器|斩马刀||斩马刀专属，准备战法发动率提升3%
千钧|武将专属|坐骑|快航|孙权|快航专属，孙权装备时，自带战法触发概率提升5%
应变|装备专属|宝物|吴起兵法||吴起兵法专属，战斗第3回合，对敌军单体施加1回合缴械状态
破势|武将专属|坐骑|赤兔|关羽、吕布|赤兔专属，关羽、吕布装备时，战斗前2回合，自身统率提升15%
玄妙|武将专属|防具|青懒衣|左慈|青懒衣专属，左慈装备时，自身规避成功后有60%概率治疗我军单体（治疗率50%）
兴师|武将专属|武器|绿沉枪|姜维|绿沉枪专属，姜维装备时，自身武力提升，提升值为智力属性的10%
枭姬|武将专属|宝物|香雪簪|孙尚香|香雪簪专属，孙尚香装备时，自身魅力属性的10%-50%转为统率和速度
明略|武将专属|武器|黑羽扇|司马懿|黑羽扇专属，司马懿装备时，战斗第4回合，自身获得7%攻心或奇谋，持续到战斗结束
锋啸|武将专属|武器|斩马刀|马岱|斩马刀专属，马岱装备时，我军全体受到持续性状态伤害降低3%
治军|武将专属|宝物|孟德新书|曹操|孟德新书专属，曹操装备时，受到伤害后自身统率提升2%，可叠加5次
沉势|装备专属|武器|铁脊蛇矛||铁脊蛇矛专属，自身速度降低15，会心率提升3%
修身|通用||||回合结束时，若自身未发动过主动战法，则自身主动战法发动率提升3%，持续1回合
回元|通用||||每累计受到最大可携带兵力25%的伤害后，治疗自身（治疗率50%，受智力影响）
守心|通用||||自身行动时，若处于控制状态，则自身受到伤害降低4%（受最高属性影响），持续1回合
踔厉|装备专属|坐骑|翻羽||翻羽专属，战斗中，自身兵力首次低于85%时，战斗属性提升3%
酣战|武将专属|武器|角端弓|太史慈|角端弓专属，太史慈装备时，发动突击战法后提升5点统率，可叠加8次
御策|武将专属|武器|倚天剑|曹操|倚天剑专属，曹操装备时，每回合提升自身智力，提升值为统率属性的2%
集智|通用||||第5回合时，提升10点智力（受已损失兵力影响）
鏖兵|武将专属|防具|织锦战袍|关银屏|织锦战袍专属，关银屏装备时，第4回合起，每回合提升2%会心
```

排除（不写入）：骑兵、弓兵、枪兵、盾兵（兵种适性提高为 S，与现有兵种宝物冲突）。

## 执行记录

- 2026-12-26 计划获批（两轮修订：用户先让抓取飞书评级表，随后裁决「评级按飞书表、未评估判 T2；拆并行、子代理 5.3-flash 思考最大」）。计划文件落地；等待启动 A–G。
- 2026-12-26 步骤 1：测试服务起在 8123（不带 `--open`）；同一条消息启动 A / B / C / D / E / G 六个子代理（`5-3-flash`），F 待 C 完成并复核后启动。启动前用户数据 md5 已记录（与 v5.32 收尾基线一致：general_config 991619db…、general_data 1178f981…、team_data 16b2cb01…、skills 60122b7a…、skill_config c9203b0e…）。补充口径：挂载进引擎的特技 id 只取 `equipment_skill_defs.json` 里实际存在的（防元数据已标实装而定义缺失）；`POST /api/equipment` 响应里的 `generals` 直接取 reload 后的目录条目，`equipment_bonuses` 由 C 在 `build_catalog` 里加。
- 2026-12-26 步骤 1 完成：A / B / C / D / E / G 六包完工 → 启动 F（特技第一批）→ 完工。主会话复核：A 锻造核心独立脚本大样本核验（首锻 64/25/10/1、精品位重锻 69.4/27.8/2.8、失败率 1%、珍品特技四档 失去 9.98%）、类名对账 67/67、C 的无装备基线 7/7 逐字节一致。C 的白名单外改动：`battle_arena/skill_trigger_system.py`（伪报压制横跨引擎与框架两侧，豁免必须两侧同步）——已认可。
- 打回与修复（均经内置浏览器实测确认）：① D 详情页「持有装备」改混合列表（穿戴中 + 库中未穿戴，最多 24 件）；② C 补「装备特技超过两槽」中文报错（`MAX_EQUIPMENT_SKILLS = 2`）；③ D `equipmentAction` 在 busy 复位前重绘导致「锻造」按钮停留禁用态、无法连续锻造；④ C 属性累加浮点误差（310.7 + 26.4 → 337.09999999999997，改两位小数）；⑤ D 负属性显示「速度+-5」→「速度-5」；⑥ 筛选菜单定位到各自按钮下方（D 加 `.equip-filter-item` 包裹 + E 改定位）。
- **事故与教训**：用临时数据目录起实测服务时，服务端 `_reload_catalog()` 固定从默认 DATA_DIR 重建并覆盖 `server.catalog`，页面加载触发 `GET /api/library` 后数据目录被切回真实目录，后续锻造把 `equipment_data.json`（28 件测试装备）写进了用户真实 `battle_arena/data/`。已停服务、删除该文件与锁文件，五个用户数据文件 md5 与基线一致（该文件此前不存在，无既有数据受影响）。此后实测脚本改为给 `_reload_catalog` 打补丁 + 写入护栏（任何写到临时目录之外的装备数据保存直接报错）。**以后用非默认数据目录起服务做任何写操作实测，必须先确认目录重载路径。**
- 契约外新增（D）：弹窗 `equip-item-pick`（点详情页装备槽选装备，`equip-item-pick-apply`）、`equip-reload`（读取失败重试）、类名 `equip-item-panel / equip-pick-item / is-current / equip-owned-actions / equip-owned-more`。布阵页武将卡不显示六维属性，金色装备加成落在武将详情「详情」页与武将库卡片（已核实属实）。
- 2026-12-26 步骤 2 集成复核完成：`node --check` 通过；类名对账 68/68；`styles.css` 花括号 1580/1580；全量 `Ran 2105 tests OK (skipped=2)`（基线 1972，+133：forge 72 / data 24 / battle 19 / skills_batch1 13 / web_server +4 / web_data +1；tests 目录 169 个 .py）；主会话复跑无装备基线对比 7 组战斗输出 + md5 全部 IDENTICAL。内置浏览器实测（临时副本 8124，1280×720 / 390×844 / 360×640 / 844×390）§7 清单七项全部通过：空态、首次锻造、重锻到失败、放下、四类入库、筛选排序搜索、穿戴（同类替换 / 顶替）、卸下、放入锻造位、丢弃二次确认、珍品重锻（赤兔 15.2 → 12.14 → 11.54 → 10.00）、详情页签（四槽 / 选装备弹窗 / 混合持有列表 / 行内卸下）、金色加成、换装后旧战报失效、战斗接入（六维差值 = 装备加成；战报「发动了【护主】统率 +25」「发动了【活力】统率提高 5%」，第 3 回合回落）。
- 实测中追加修复：⑦ 顶栏加第六个导航按钮后在 700–895px 视口横向溢出（844×390 手机横屏受影响）→ v5.33 区块新增窄屏紧凑规则（横屏 700–940px，按钮 57–110px 自适应、品牌小字隐藏），主会话复验 701 / 720 / 844 / 880 / 940 / 1024 / 1280 均无溢出；⑧ 竖屏铸造类型选项由 2×2 改一行四个。
- 步骤 3：G 完成文档回填（八份文档，无「待回填」；口径更正：详情页签混合列表与选装备弹窗、金色加成位置、框架 `skill_trigger_system.py` 两侧同步登记、`MAX_EQUIPMENT_SKILLS = 2` 扩槽规则、`_reload_catalog` 实测陷阱）；用户数据八个文件 md5 与基线一致；提交 `feat: v5.33 …` 并打 `u-` 标签双推。
- 留给用户 / 后续：凡品与精品通用装备名是草稿（`data/equipment_catalog.json` 的 `names.*.common|refined`）；未实装特技 86 条列在 `Guide/暂未实现部分/三战官方战法暂未实现机制.md` 第五节，后续每批 15–18 个；后续实装 `kind=skill` 特技前先确认每名武将可能同时生效的数量不超过 2 个（否则扩槽并登记 VENDORED）；安卓保护清单源码已改、下次打包 APK 生效；`general_config.json` / `team_data.json` 仍是 git 跟踪文件（只是不提交其改动）。
- 2026-12-26 追加（v5.33 提交后）：应用户要求在 `Guide/装备/` 新增两份参考表——《装备清单.xlsx》（115 件：四类 × 四档，列同《三战防具与武器名单.xlsx》，含专属特技与效果备注）与《特技列表.xlsx》（107 条：部位 / 评级 / 类别 / 适配装备 / 专属武将 / 来源 / 效果原文 / 是否实装 / 备注），由 `equipment_catalog.json` 与 `equipment_skills.json` 导出，外观复刻参考清单（蓝底表头、冻结首行）；子代理生成、主会话用 openpyxl 独立核对（行数、顺序、逐行与 JSON 一致）；文档同步四份（阅读指南计数与文件树、AI 协作日志、data README、维护注意事项）。备注：32 条特技的适配装备不在装备目录中（当前无法锻造获得），已在两份表的备注列标注。教训：上一轮我只说明了「交给子代理」却没有真正发出任务，用户看到的是「失败了」——说要做就必须在同一轮把任务发出去。

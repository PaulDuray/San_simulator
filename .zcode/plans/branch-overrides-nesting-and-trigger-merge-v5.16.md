# v5.16：分支只差参数一律「模板 + overrides」+ 重复触发器合并

> 计划批准：2026-12-19。承接 v5.15（`follow-up-migration-and-per-target-chance-v5.15.md`）。

## Context

**用户规定（原话）**：「只要分支不是改变了整个动作而是只改变部分参数的，那么一律用branches+overrides写法，只有百分百确认branches+overrides不能满足的才拆开写。」

起因：v5.15 把梦·威震华夏写成 5 个各带完整 `actions` 的分支，而这 5 个分支只有恐惧概率不同。现有 `overrides` 有两个缺口，所以当时才拆开写：

- 改不了嵌套动作里的单个参数（如 `follow_up` 里恐惧的 `effect_chance`），只能整段重写。
- 删不了键，兜底分支「不要恐惧」写不出来。

**用户已选的两项做法**：① 扩展 overrides；② 触发器重复也一并优化。

**盘点结论**（主库 62 处 conditional；测试库里没有 conditional）：

| 类型 | 数量 | 本轮处理 |
|---|---|---|
| 多个分支各带完整 actions，只差参数或只差一个动作 | 6 条 | 改写 |
| 多个分支各带 actions，但动作整体不同 | 4 处 | 保留 |
| 同一战法多条触发器重复 | 3 条 | 合并 |
| 跨事件重复（条件或动作随事件不同） | 2 条 | 保留 |

**硬约束：行为逐字节不变。** 只改写法，不改随机数消耗。引擎的 `randint(2, 2)` 也会消耗一次随机数，所以不用 `repeat(2)` 去合并相同的发射块——那样同种子战报会全部平移。

## 一、框架：扩展 `config.py::_parse_branch_overrides`（唯一的框架改动）

- **键语法**：`"<动作序号>"`（现状不变）或 `"<动作序号>.<键>[.<键>…]"`；列表元素写 `<键>[<序号>]`，序号一律从 1 起。
  - 例：`"1.follow_up[1]": {"effect_chance": 0.75}`、`"1.rate_scaling": {"a": 500}`、`"1.actions[3]"`。
- **补丁值**：
  - 对象 = 浅合并进被寻址的对象（现状语义，仍禁止改 `type`）。
  - `null` = 删除被寻址的对象，三种粒度：整条动作（`"1": null`）、一个键（`"1": {"follow_up": null}`）、列表元素（`"1.actions[3]": null`）。
- **实现要点**：
  - 模板先 `copy.deepcopy` 再合并，嵌套补丁不能污染模板原始字典。
  - 所有寻址按原模板位置解析，先定位后删除，删除不串位。
  - 中文报错：键格式、模板动作无该字段、不是列表、序号越界、目标不是对象、删光全部模板动作。
- **向后兼容**：库内 20 处现有 overrides 的键全是纯数字，不受影响。执行器零改动（只认 `branch.patched_actions`）。
- **顺带补一处收集遗漏**（`builder.py::_collect_state_specs`）：它遍历 `actions / branches / template_actions` 等，但漏了 `patched_actions` 与 `follow_up`。补上并用测试锁定。

## 二、数据改写（`battle_arena/data/skills.json`）

### 1. 分支改写（6 条）

| 条目 | 现状 | 改法 |
|---|---|---|
| **梦·威震华夏** | 5 个分支各带完整 damage + fear，只差 `effect_chance` | 顶层模板 1 个 damage（fear 1.0）；第 1 次施放的分支不带 overrides（走模板）；第 2–4 次 `"1.follow_up[1]": {"effect_chance": 0.75 / 0.5 / 0.25}`；兜底 `"1": {"follow_up": null}` |
| 潜龙阵 | 两个分支各带 4 个动作，只差第 4 个的 `amount`（0.05 / 0.15） | 模板取 0.15；主将效果分支 `"4": {"amount": 0.05}` |
| 锦帆军 | 甘宁分支与兜底分支是同一个 rout 状态，甘宁多一个 `chance_scaling` | 模板取兜底的 state；甘宁分支 `"1": {"chance_scaling": {…}}`；「已溃逃」分支动作整体不同，保留自带 actions |
| 天下无双 | 主将分支 = 模板 + 前置减伤状态 | 模板改为 [减伤状态, duel]；主将分支走模板；非主将分支 `"1": null` |
| 神机莫测 | 前两个分支只差一个追加的增伤状态 | 模板取 [cleanse, 增伤]；主将分支走模板；副将分支 `"2": null`；后两个分支（谋略伤害 / 补混乱）保留自带 actions |
| 奇兵间道 | 两个分支是同一个 state 动作，只差 `state_id / rate / skill_type` | 模板取兜底（发动率提升）；兵力低于一半的分支 `"1": {"state_id": "weapon_lifesteal", "rate": 0.45, "skill_type": null}` |

梦·威震华夏改写后的形态：

```json
"actions": [{
  "type": "conditional", "iterate": "SELF",
  "actions": [{ "type": "damage", "damage_type": "WEAPON", "coefficient": 1.8,
    "target": "FIXED_ALL_ENEMIES",
    "follow_up": [{ "type": "state", "state_id": "fear", "duration": 1, "removable": true,
      "effect_chance": 1.0, "target_attributes_sum_below_actor": ["ATTACK", "INTELLIGENCE"] }] }],
  "branches": [
    { "conditions": { "cast_count_min": 1, "cast_count_max": 1 }, "retarget": true },
    { "conditions": { "cast_count_min": 2, "cast_count_max": 2 }, "retarget": true,
      "overrides": { "1.follow_up[1]": { "effect_chance": 0.75 } } },
    { "conditions": { "cast_count_min": 3, "cast_count_max": 3 }, "retarget": true,
      "overrides": { "1.follow_up[1]": { "effect_chance": 0.5 } } },
    { "conditions": { "cast_count_min": 4, "cast_count_max": 4 }, "retarget": true,
      "overrides": { "1.follow_up[1]": { "effect_chance": 0.25 } } },
    { "retarget": true, "overrides": { "1": { "follow_up": null } } }
  ]
}]
```

体积从约 130 行降到约 35 行，damage 与 fear 各只写一遍。

**奇兵间道是边界条目**：两个分支换的是不同的状态。库内已有先例（藤甲兵用 overrides 换 `state_id`），所以按规则归入改写；用户若认为换状态算「整个动作不同」，可移回保留清单。

### 2. 触发器合并（3 条）

| 条目 | 现状 | 改法 |
|---|---|---|
| **垂心万物** | 8 条触发器是两套各复制 4 份（奇数回合 / 偶数回合） | 并成 2 条：`conditions: {min_round: 1, round_step: 2, max_round: 8}` 与 `{min_round: 2, round_step: 2, max_round: 8}`；动作原样 |
| **燕人咆哮** | 第 2、4 回合两条逐字节相同；第 6 回合只差系数 0.88、多一个主将条件、少一个降统率动作 | 并成 1 条：`conditions: {min_round: 2, round_step: 2, max_round: 6}`；动作改为模板 [damage 1.04, 降统率 conditional] + 两个分支：`{min_round: 6, owner_position: COMMANDER}` → `{"1": {"coefficient": 0.88}, "2": null}`；`{max_round: 4}` → 走模板（无兜底分支，第 6 回合非主将什么都不做，与现状一致）。**执行中修正**：主将要求留在触发器条件的 `any` 组里，两个分支都加 `retarget: true`——见执行记录 §3 |
| **高橹连营** | 2 条触发器只差「首回合发射多一个缴械」；发射块共 6 份、填装块 2 份 | 并成 1 条（去掉回合条件）；填装块 1 份；发射块 3 份 |

`round_step` 与 `max_round` 在 `skill_trigger_system.py:545-555` 是独立判定，可以并用。

高橹连营合并后的结构：

- **填装**：`conditional` + `conditions: {owner_position: COMMANDER}`。从「空模板 + 单分支」改成 `conditions` 简单形式，两者等价。
- **发射 ×2**：每个是一个 `conditional`，模板为 `group(SINGLE_RANDOM_ENEMY)[damage 0.82, arena_incoming_up(chance 0.5), disarm(0.75)]` + `remove_state`；分支 `max_round: 1` 走模板，分支 `min_round: 2` 用 `"1.actions[3]": null` 删掉缴械。
- **额外发射**：同上，两个分支各带 `chance 0.5 + chance_scaling`。

两个常规发射块仍各写一份。再合并只能靠 `repeat(2)`，那会多消耗随机数。判定顺序不变：先判层数，再掷额外发射的概率，再选目标。

### 3. 保留清单（动作整体不同，overrides 确认不能满足）

- **垂心万物**的 combo 分支 ×4：`normal_attack` 与 `damage` 动作类型不同，参数集不相交。
- **神机莫测**第 3、4 分支：谋略伤害 / 补混乱，是两个完整的不同动作。
- **先登死士**外层两分支：兵力高偷属性、兵力低压制发动率。
- **锦帆军**「已溃逃」分支：伤害 + 按伤害回血。
- **百战无怯**：`ROUND_START` 与 `DAMAGE_RECEIVED` 两个触发器的动作相同，但触发条件各不相同。触发器的 `event` 数组共用同一组条件，无法按事件区分。
- **七进七出**：`DAMAGE_DEALT` 与 `DAMAGE_RECEIVED` 两条只差 `state_id`，同理无法按事件区分动作。

### 4. 待用户裁决：江天长焰（本轮默认不动）

它用两个相邻的 `conditional` 分别判定「灼烧」和「水攻」，动作完全相同。合并成一个模板加两个分支后，同时处于两种状态的敌军只会判定一次 50%（现在各判一次，最多拿 2 层长焰）。这是行为变化，所以默认保持现状。用户若认可「灼烧或水攻只判一次」，再一并合并。

### 5. 条目 notes

9 条改写的条目同步实现注记。

## 三、测试

- **扩展 `tests/test_action_overrides.py`**：嵌套寻址合并、字典键寻址、三种 `null` 删除、各类报错、模板不被污染、战斗执行（嵌套补丁生效、被删动作不执行）、DOT 类型收集补丁。
- **重写形状用例**（行为用例不动）：
  - `test_follow_up_migration_v515.py` 的梦·威震华夏形状用例。
  - `test_v447_official_fixes.py::test_scaling_branch_is_ganning_only_and_critical_is_six_percent`（锦帆军）。
- **新增 `tests/test_branch_overrides_rewrite_v516.py`**（真实库条目）：各条解析后的形态 + 每条目 3 个固定种子的事件流摘要，长期锁定「行为不变」。
- **执行时核对**（只改读原始形状的断言）：`test_qi_bing_jian_dao.py`、`test_qian_long_zhen.py`、`test_tian_xia_wu_shuang.py`、`test_gao_lu_lian_ying.py`、`test_web_data.py`、`test_inherent_choice.py`。

## 四、校验与规则落盘

- **`validate_skills.py` 新增 lint**：同一 conditional 内，两个自带 `actions` 的分支，动作类型序列相同、或一方是另一方的前缀 → 报「分支只差参数，应改为顶层 actions 模板 + overrides」。改写后库内应零命中。
- **规则**：`rules.md` 新增 R19；`cheatsheet.md` 的 conditional 行与 `round_step` 行；`CUSTOM_SKILLS.md` 的 overrides 节（用户规定、新语法、梦·威震华夏范例）+ 镜像；`ai_import.py` 提示词补一句。
- **记忆**：分支写法规定存为长期规则（`branch-override-writing-rule`）。

## 五、验证

1. 全量回归：基线 1754 全绿（skipped=2），加上新增用例。
2. `validate_skills.py --counts` 全 OK，新 lint 零命中。
3. parity 金样先跑不 regen：预期零差异；出现差异必须逐条归因，不许直接 regen。
4. 逐种子改前改后对照：`git archive HEAD:battle_arena | tar -x` 对照树，9 条改写条目 × 21 组阵容 × 200 种子，事件流逐字节比对，必须零差异。
5. 反向验证：新形状用例对旧数据应失败，行为用例应通过。
6. 冒烟：9 条同场 120 个种子，0 崩溃。
7. 网页实测（ZCode 内置浏览器，不带 `--open`）：梦·威震华夏 / 高橹连营 / 垂心万物 / 燕人咆哮详情页照常渲染；打一场确认高橹连营首回合有缴械、第 2 回合起没有。

## 六、文档同步

- `CUSTOM_SKILLS.md` 两份镜像逐字节一致。
- `README.md`（battle_arena）、`data/README.md`。
- `项目阅读指南.md`：版本行、计数、附录 A 按磁盘重新生成、附录 E。
- `WEB_UI_PLAN.md` 测试计数。
- `AI协作日志.md` 日志区最上方追加一节。
- `三战官方战法暂未实现机制.md`：江天长焰待裁决留档一行。
- `VENDORED_ENGINE_NOTICE.md` 不动（引擎零改动）。

## 收尾

- commit + push：`feat: v5.16 分支只差参数一律模板+overrides（嵌套寻址 + null 删除）+ 梦·威震华夏等 6 条改写 + 垂心万物/燕人咆哮/高橹连营触发器合并`。
- 用户数据文件、`.venv/`、本地数据不入库。

## 执行记录

（2026-12-19 执行完毕，落地结果见下。）

### 1. 基线

- HEAD 对照树：`git archive HEAD:battle_arena | tar -x`。对照脚本复用 `tests/test_unified_parity.py` 的 `run_signature`，21 组阵容 × 200 种子 = 4200 个签名，0 报错。

### 2. 框架落地

- `config.py`：`_OVERRIDE_KEY_RE` / `_OVERRIDE_SEGMENT_RE` + `_split_override_key`；`_parse_branch_overrides` 改为深拷贝 + 路径寻址 + 延后删除。
- `builder.py`：`_collect_state_specs` 补 `patched_actions` 与 `follow_up`（`follow_up` 是 `config.py` 里 `DamageSpec` 的字段，不在 `action_specs.py`）。

### 3. 执行中修正（逐种子对照抓出来的两处）

第一轮对照 4200 个签名里 600 个不同，全部在燕人咆哮；逐事件比对后定位到两个原因，都出在「把触发器顶层动作挪进条件分支」这一步：

1. **强制目标压过动作自己写的 `target`**：伤害挪进不带 `retarget` 的分支后，`target: FIXED_ALL_ENEMIES` 失效，全体伤害被打到了自己身上（`A1 → A1`）。修正：两个分支都加 `retarget: true`。计划里「显式 `target` 不受强制目标影响」的假设是错的——R7 说的「分支动作被强制为遍历目标」没有例外。
2. **空发动战报**：第 6 回合副将在旧写法下触发器条件不中、不发动；合并后回合条件命中就记一条「乙 发动了【燕人咆哮】」，只是内部分支没命中——多出一条没有效果的发动行。修正：主将要求留在触发器条件的 `any` 组里（`{"min_round": 2, "round_step": 2, "max_round": 6, "any": [{"max_round": 4}, {"min_round": 6, "owner_position": "COMMANDER"}]}`），分支条件只留 `min_round: 6`。

两处修正后：库内辅助战法阵容 4200 个签名零差异；探针阵容（行为锁定用例的 21 组）同样零差异。

### 4. 落地结果

**框架**

- `config.py`：`_OVERRIDE_KEY_RE` / `_OVERRIDE_SEGMENT_RE` + `_split_override_key`；`_parse_branch_overrides` 深拷贝 + 路径寻址 + 延后删除。执行中修一个解析坑：`re.findall` 对未参与匹配的组返回空串而不是 `None`，路径段的列表下标要按真值判断。
- `builder.py`：`_collect_state_specs` 补 `patched_actions` 与 `follow_up`。
- `validate_skills.py`：第 6 项 lint（每个 conditional 最多报一次）。对 v5.15 数据报 5 处（梦·威震华夏 / 潜龙阵 / 锦帆军 / 神机莫测 / 奇兵间道），现数据 0 处。
- 引擎零改动。

**数据（9 条，均补 `notes`）**

| 条目 | 改法 |
|---|---|
| 梦·威震华夏 | 模板 [damage + `follow_up: fear` 1.0]；第 1 次施放走模板；第 2–4 次 `"1.follow_up[1]": {"effect_chance": …}`；兜底 `"1": {"follow_up": null}`（约 130 行 → 约 35 行） |
| 潜龙阵 | 模板取 15%；主将效果分支 `"4": {"amount": 0.05}` |
| 锦帆军 | 模板取兜底的溃逃状态；甘宁分支 `"1": {"chance_scaling": {…}}`；已溃逃分支保留 |
| 天下无双 | 模板 [减伤, 决斗]；非主将 `"1": null` |
| 神机莫测 | 模板 [净化, 增伤]；副将 `"2": null`；对敌 / 补混乱分支保留 |
| 奇兵间道 | 模板取发动率提升；兵力分支 `"1": {"state_id": "weapon_lifesteal", "rate": 0.45, "skill_type": null}`；兜底 `{}` |
| 垂心万物 | 8 条触发器 → 2 条（`{min_round: 1/2, round_step: 2, max_round: 8}`） |
| 燕人咆哮 | 3 条 → 1 条：触发器条件 `{min_round: 2, round_step: 2, max_round: 6, any: [{max_round: 4}, {min_round: 6, owner_position: COMMANDER}]}`；动作模板 [全体伤害, 降统率]；两个分支 `retarget: true`，第 6 回合分支 `{"1": {"coefficient": 0.88}, "2": null}` |
| 高橹连营 | 2 条 → 1 条：填装改 `conditions` 简单形式；3 个发射块各为「模板 [group(伤害, 受伤提高, 缴械), remove_state] + `max_round: 1` / `min_round: 2`（`"1.actions[3]": null`）」，额外发射的两个分支带 `chance 0.5 + chance_scaling` |

### 5. 验证

- **全量**：`Ran 1788 tests`，1786 通过、2 跳过，全绿（1754 + 19 + 15）。
- **反向验证**：`test_branch_overrides_rewrite_v516` 对着 HEAD 旧树跑——14 个形态 / 解析用例全部失败（6 failures + 8 errors），行为锁定用例通过。
- **行为锁定**：21 组阵容 × 5 种子 = 105 个事件流签名，期望值由 HEAD 旧树 `--print` 生成；阵容里的辅助战法（缴械 / 混乱 / 主将效果）是测试内联探针。
- **逐种子对照**：两套阵容（库内辅助战法 / 测试内联探针）× 9 条 × 21 组 × 200 种子，各 4200 个签名，**零差异**。
- **parity**：金样零差异，不 regen（奇兵间道带原生简写键、在金样里，同样零差异）。
- **lint**：`validate_skills.py --counts` 全 OK。
- **冒烟**：常规 + 强敌两套阵容各 120 种子共 240 场，0 崩溃；九条效果全部触发（强敌阵容跑到奇兵间道的倒戈分支）。
- **网页实测**（内置浏览器，不带 `--open`）：九个改写战法的详情页照常渲染；A 队 SP袁绍（自带高橹连营）/ 张飞（自带选燕人咆哮）/ 刘备 对 B 队关羽 / 赵云 / 孙权，种子 20261219，打到第 6 回合——高橹连营首回合两次缴械（孙权被洞察挡掉）、第 2 回合起只有伤害与「受到伤害增加」；燕人咆哮只在第 2、4 回合发动，副将第 6 回合没有空发动行。用户数据三文件 md5 前后一致。

### 6. 保留与待裁决

- 保留（动作整体不同）：垂心万物 combo 分支（`normal_attack` vs `damage`）、神机莫测对敌 / 补混乱分支、先登死士外层、锦帆军已溃逃分支。
- 保留（跨事件）：百战无怯、七进七出——两个触发器事件不同，`event` 数组共用条件与动作，合不了。
- **待用户裁决**：江天长焰——「灼烧」「水攻」两个相邻 conditional 动作相同，合并后同时持有两种状态的敌军只判一次 50%（现在各判一次、最多 2 层长焰）。问过未获答复，默认不动，已记入暂未实现机制文档。
- 奇兵间道换 `state_id` 归入「只差参数」是我的解读（藤甲兵有先例），已在计划与日志里说明可移回保留清单。

### 7. 文档

`data/README.md`、`README.md`、CUSTOM_SKILLS（`overrides` 节重写 + 6.4 触发器合并口径 + follow_up 实例措辞）+ 镜像、cheatsheet / rules（R4 / R7 补充、新增 R19）、`ai_import.py` 提示词、暂未实现机制（头部 + 燕人咆哮节 + 江天长焰待裁决）、阅读指南（头部 / 第 1 / 6 / 9 / 11 节、附录 A 按磁盘重新生成为 544 个文件、附录 C 第 16 条、附录 E v5.16 行）、WEB_UI_PLAN、AI协作日志。

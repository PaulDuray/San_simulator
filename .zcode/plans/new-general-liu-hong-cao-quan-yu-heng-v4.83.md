# 新武将刘宏 + 自带战法操权御衡 —— v4.83 计划

> 状态：v4.83 **已落地**（§9）+ v4.84 结构重构 **已落地**（§10 计划、§11 执行记录）。按 [[plan-file-convention]] 写成计划文件；执行前先读本文件。

## 1. 原文（逐字照抄）

**武将**：刘宏；阵营：汉；统御值 7；兵种适性：骑A 盾B 弓S 枪B 器械C；初始属性：武力13 智力88 统率50 速度30 政治88 魅力60；属性成长：武力0.10 智力2.22 统率1.00 速度0.80 政治1.5 魅力0.6；自带战法：操权御衡。

**操权御衡**（指挥，发动率100%）：每回合开始时，有50%概率（受智力影响）偷取友军全体和敌军全体3%全属性（可叠加），若偷取成功则治疗目标（治疗率50%），若偷取敌军失败则有100%概率使友军全属性之和最高者对目标发动一次攻击（伤害率80%，受友军单体武力或智力较高项影响）。第四回合开始，使本战法的所有概率大幅下降。自身为主将时，第三回合开始时使友军全体获得10%最终造成伤害增加（受自身偷取属性层数影响）和10%受到最终伤害降低（受自身偷取属性层数影响）并且自身获得8%受到伤害增加（受自身偷取属性层数影响），然后使友军全体分别对敌军群体造成伤害（伤害率110%，受友军单体武力或智力较高项影响）。

## 2. 已确认口径（用户 2026-12-05 答复）

| # | 问题 | 用户答复 |
|---|---|---|
| Q1 | 50% 概率的智力缩放 | **a=600, b=600, c=1** → `chance_scaling: {attribute: INTELLIGENCE, a: 600, b: 600, c: 1}` |
| Q2 | 第 4 回合"大幅下降"后的值 | **偷取属性概率 50%→10%（缩放同步适用）；偷取敌军失败使友军攻击的概率 100%→30%** |
| Q3 | 治疗率 50% 的属性 | **智力**（`heal_coefficient: 0.5, attribute: INTELLIGENCE`，公式内置） |
| Q4 | "3%全属性" | **四战斗属性**（`attributes: "combat"`：武力/统率/智力/速度） |
| Q5 | 层数公式 | **基础值 + 2% × 层数**（10%+2%/层、8%+2%/层——加法） |
| Q6 | 偷取失败的攻击 | **每个失败敌军各打一次**（逐目标失败分支） |
| Q7 | 50% 判定粒度 | **每个目标都判定一次**（框架现状即逐目标掷骰——无需 `chance_scope` 新键） |
| Q8 | 偷友军成功也算层数 | **是** |
| Q9 | 来源 | **自定义**（`library_group: "custom"`；custom 分组清单 4 武将/7 战法 → 5/8，文档同步） |
| Q10 | 层数计数粒度 | **每个成功偷取的目标 +1 层**（6 目标阵容两回合理论最多 12 层 → 第 3 回合增伤最高 34%） |
| Q11 | 第 3 回合执行时序（用户澄清） | **偷取在前、增益在中、伤害最后**：第 3 回合刘宏行动开始时先执行本轮偷取（层数先累加本轮新层），再给友军施加增减伤 / 给自己受伤增加（读到的层数**含本轮**），最后友军对敌军造成伤害 |
| Q12 | 第 4 回合概率下降时序（用户澄清） | 第 4 回合刘宏行动前的偷取**即用降后概率**（10%/30%）执行——无额外"下降"动作，两条 round 互斥触发器天然满足 |

## 3. 拆解表（口径已回填）

| # | 原文 | 时机 / 事件 | 主体 → 目标 | 数值 / 概率 | 持续 / 叠加 | 框架写法 | 测试 |
|---|---|---|---|---|---|---|---|
| 1 | 每回合开始时 | `ACTION_START_SKILLS`（指挥每回合，R6） | 自己 | — | — | 指挥触发器（round≤3 / round≥4 各一条，`max_fires` 合计防重） | 时机断言 |
| 2 | 有50%概率（受智力影响）偷取友军全体和敌军全体3%全属性（可叠加） | 同上 | 自己 → 友军全体 + 敌军全体 | 前 3 回合 0.5 × (智力+600)/600；第 4 回合起 0.1 × 同缩放；每目标 3% | 每次成功叠一层（属性状态 `stack_mode` 由 steal 既有 max_stacks/stack_group 管理） | `steal` ×2（友军组无失败分支 / 敌军组带失败分支），`attributes: "combat"`、`amount: 0.03`、`chance` + `chance_scaling`（600/600/1） | 偷取守恒、逐目标判定、两段概率切换 |
| 3 | 若偷取成功则治疗目标（治疗率50%） | 每个成功目标后 | 自己 → 该目标 | 0.5 × 施法者智力（公式内置） | 即时 | `on_target_success_actions`: `recovery`（`heal_coefficient: 0.5, attribute: INTELLIGENCE, target: TRIGGER_TARGET`） | 只治成功目标、量=公式值 |
| 4 | 若偷取敌军失败则有100%概率使友军全属性之和最高者对目标发动一次攻击（伤害率80%，受友军单体武力或智力较高项影响） | 每个失败敌军后 | **友军四维和最高者** → 该失败敌军 | 前 3 回合攻击概率 1.0；第 4 回合起 0.3；0.8 × 执行者较高项 | 即时 | 敌军组 `on_target_fail_actions` + `fail_chance`（1.0 / 0.3）：嵌套 `group`（`target: SINGLE_HIGHEST_COMBAT_TOTAL_ALLY, target_as_actor: true`）+ `damage`（`target: TRIGGER_TARGET, damage_type: HIGHER_OF_ATTACK_AND_INTELLIGENCE, coefficient: 0.8, scaling: HIGHER_OF…`） | 执行者=四维和最高、逐失败敌军各一次、第 4 回合起 30% |
| 5 | 第四回合开始，使本战法的所有概率大幅下降 | round ≥ 4 | — | 见 #2/#4 | — | 两条 round 互斥触发器（Q2 数值） | 概率切换断言 |
| 6 | 自身为主将时，第三回合开始时…… | `ACTION_START_SKILLS` + `owner_position: COMMANDER` + `min_round: 3` + `max_fires: 1` | 自己 → 友军全体 / 自己 | 一次性 | 增益 duration 99（假设区） | 触发器条件组合 | 非主将/第 3 回合前不触发 |
| 7 | 友军全体获得10%最终造成伤害增加（受层数影响） | 同上 | 自己 → 友军全体 | 0.1 + 0.02 × 层数 | 99 回合 | `arena_final_up` + **`rate_per_stack`**（新键，见 §4.2） | 幅度=0.1+2%×层数实测 |
| 8 | 10%受到最终伤害降低（受层数影响） | 同上 | 同上 | 0.1 + 0.02 × 层数 | 99 回合 | `arena_final_incoming_down` + `rate_per_stack` | 同上 |
| 9 | 自身获得8%受到伤害增加（受层数影响） | 同上 | 自己 → 自己 | 0.08 + 0.02 × 层数 | 99 回合 | `arena_incoming_up` + `rate_per_stack`（负面） | 同上 |
| 10 | 然后使友军全体分别对敌军群体造成伤害（伤害率110%，受友军单体武力或智力较高项影响） | #7-9 之后 | **每名友军各自** → 敌军全体 | 1.1 × 各自较高项 | 即时 | `group`（`target: FIXED_ALL_TEAM, target_as_actor: true`）+ `damage`（`target: FIXED_ALL_ENEMIES, damage_type: HIGHER_OF_ATTACK_AND_INTELLIGENCE, coefficient: 1.1, scaling: HIGHER_OF…`） | 每友军各一段全体伤害、属性取各自 |

**层数来源**（Q10）：每个成功偷取的目标给自身叠一层标记状态 `cao_quan_mark`（`special_states` 新增：name 权柄、side buff、effects 空——零效果纯计数、`stack_mode: instance`、`removable: false` 防净化清零；叠层动作放在每个 steal 的 `on_target_success_actions` 里）。偷友军与偷敌军都算（Q8）。

**执行时序（Q11/Q12，同一 `ACTION_START_SKILLS` 时机内按声明顺序）**：`ACTION_START_SKILLS` 派发排序键 =（档位 → 槽位 → 序号，v4.55）——同一战法内多条触发器按**声明顺序**执行。战法条目触发器顺序：①偷取（round≤3 一条）→ ②偷取（round≥4 一条，前一条 round 出界不触发）→ ③主将第 3 回合分支（min_round 3 + max_fires 1）。第 3 回合：①先跑（本轮层数先累加）→ ③读到**含本轮**的层数施加三个增益 → 友军全体伤害。第 4 回合：①不再触发、②以 10%/30% 跑。

## 4. 机制调研结论（已核实）

1. **steal**（action_executor.py:2600）：`attributes` 整值保留字 `"combat"` = 四战斗属性（**指南口径：描述说"全属性"时默认用它**）；**逐目标 `chance` 掷骰（现状即 Q7 口径）**；被偷方整组过刚毅（守恒 2026-11-26）；`max_stacks` 可叠加。
2. **换执行者**：`group` + `target_as_actor: true`（v4.56）——组内动作按各自目标重新选人、属性取执行者、逐组目标执行一次（#10"分别"天然成立）。触发器级 `actor_override` 只支持 COMMANDER（不采用）。
3. **目标名现成**：`SINGLE_HIGHEST_COMBAT_TOTAL_ALLY`（四维和最高友军，并列随机）。
4. **HIGHER_OF_ATTACK_AND_INTELLIGENCE**：伤害类型（v4.58 解烦卫先例）+ `scaling` 属性名两用。
5. **主将分支 / 回合条件**：`conditions.owner_position: "COMMANDER"` + `min_round`/`max_round`（R4）。
6. **阵营"汉"** 6 个先例；`inherent_skill` 绑定自带；custom 分组（v4.64）清单在文档里维护。

## 5. 框架改动方案（已按答复收窄为两项）

### 5.1 steal 的逐目标成功/失败分支 + 失败攻击概率

`steal` 动作新增三个键（`action_specs.py` + `config.py` 解析 + `_execute_steal`，嵌套执行复用 `ActionExecutor.execute` 与 group 同模式、失败目标作为 trigger_target 传入）：

- `on_target_success_actions`（动作数组）：该目标偷取落地后执行（#3 治疗：`recovery target: TRIGGER_TARGET`；层数叠层 `state` 动作 SELF 也放这里）。
- `on_target_fail_actions`（动作数组）：该目标判定失败后执行（#4 攻击：嵌套 `group(target_as_actor)` + `damage target: TRIGGER_TARGET`）。
- `fail_chance`（数值，缺省 1.0）：每个失败目标在执行 fail 分支前再掷一次（#4 前 3 回合 1.0 不掷、第 4 回合起 0.3）。
- **`chance_scope` 不做**（Q7 = 逐目标判定 = 现状）。

随机数流：新键只被新战法使用，无既有条目影响。

### 5.2 幅度按自身状态层数加成 `rate_per_stack`

`state` 动作新增（挂 `ActionExecutor._execute_state` 幅度计算段，施加时冻结——与属性缩放同一施加时点）：

```jsonc
"rate_per_stack": {"state_id": "cao_quan_mark", "per_stack": 0.02}
// 最终 rate = rate + per_stack × 层数（层数 = 自己身上该状态实例数），再走既有 cap/floor 与 [0,1] 夹取
```

- 与 `rate_scaling`（乘法）可并存：先乘缩放、后加层数（本战法不用缩放，只有层数）。
- 未实装校验：`rate_per_stack` 的 state_id 必须是可叠层状态（解析期查 special_states 定义或运行期自然 0 层）。

### 假设区（默认口径，冒烟时给用户核对）

- "每回合开始时" = 携带者行动开始（`ACTION_START_SKILLS`，R6 既有口径）。
- #7-9 三个增益 duration 99（一次性施加到战斗结束）。
- 层数标记 `cao_quan_mark` 不可驱散（`removable: false`）。
- #10 在 #7-9 之后同触发器顺序执行；#7-9 的层数读数含第 3 回合本轮新叠层（Q11）。
- 第 4 回合起的 10% 偷取概率仍受同一智力缩放（0.1 × (智力+600)/600）；fail_chance 0.3 无缩放（描述未写受影响）。

## 6. 实施步骤

1. **框架**：§5.1 steal 三键 + §5.2 `rate_per_stack`；`validate_skills.py` 动作键清单同步（`--list keys` 重取）。
2. **战法数据**：`skills.json`——`special_states` +1（`cao_quan_mark`）、`skill_library` +1（`cao_quan_yu_heng`，`library_group` 相关元数据在 skill_config：自定义）；`skill_config.json` +1（description 逐字照抄、tags 8 键、`library_group: "custom"`、`source_title: "自定义"`）。
3. **武将数据**：`generals.json` +1（刘宏：faction 汉、cost 7、base_aptitudes 骑A盾B弓S枪B器械C、base_attributes/growth、inherent_skill: cao_quan_yu_heng）；`general_config.json` +1（描述占位、无立绘）。
4. **测试**：`tests/test_cao_quan_yu_heng.py`（拆解表每行 ≥1 断言 + 负向：非主将/第 3 回合前/第 4 回合概率切换）+ `tests/test_steal_branches.py`（框架级三键行为）。
5. **全量 + 冒烟**：全量对比基线（1330 / 4 既有失败）；刘宏带队 40 种子冒烟对照拆解表。
6. **收尾**（finish.md 清单）：counts（武将 61 / 三战 100 / special_states 10 / custom 分组 5 武将+8 战法——**更新 v4.64 分组清单文档**）、CUSTOM_SKILLS 两镜像（6.3.3 steal 三键 + 5.1 `rate_per_stack`）、CUSTOM_GENERALS 两镜像、阅读指南 v4.83 版本行 + 计数、暂未实现清单（假设区留档）、data/README、skill references、记忆。

## 8. 完成定义

- [ ] 刘宏 + 操权御衡入库，`validate_skills.py` 全绿（武将 61 / 三战 100 / special_states 10）
- [ ] 框架两机制（steal 分支三键 / rate_per_stack）有测试；不支持组合报错不产生死键
- [ ] 拆解表每行有测试断言；全量只剩 4 个既有失败
- [ ] 冒烟统计与拆解表逐条对上；战报行（偷取/治疗/失败攻击/层数增益/全体伤害）经用户核对
- [ ] custom 分组清单（5/8）、假设区、Q10/Q11 口径留档进文档与 notes；记忆同步；不提交 git

## 9. 执行记录（2026-12-05，v4.83 落地）

### 完成情况对照（第 8 节）

- [x] 刘宏（liu_hong，汉/统御 7/适性骑A盾B弓S枪B器械C）+ 操权御衡（cao_quan_yu_heng）入库；`validate_skills.py` 全绿 + counts 全绿（**三战 100 / special_states 10 / config 139 / 武将 61 / 用例 1345 / 测试文件 109**）
- [x] 框架两机制：`steal` 三键（`on_target_success_actions` / `on_target_fail_actions` / `fail_chance` + `mode: percent` 透传）与 `rate_per_stack`——均写入 `action_specs.py` / `config.py` / `action_executor.py`；未知 mode 报错、`_STATE_SPEC_KEYS` 白名单补 `rate_per_stack`；`special_states` 允许零效果定义（`effects: []` 纯计数标记）
- [x] 测试：`test_steal_branches`（8 例）+ `test_cao_quan_yu_heng`（7 例）= 15 例全绿；**全量 1345（1341 通过，4 个既有失败不变）**；parity 3110 金样复验 79/79
- [x] 冒烟 40 种子：40/40 有活动（触发 134、伤害 62065、治疗 67949）；战报逐行核对——percent 偷取（"原始值…的3.0%"）、治疗目标、权柄叠层、失败惩罚攻击（执行者=关羽，四维和最高）、第 3 回合三友军各打三敌（"分别"）、第 4 回合降概率照常偷取
- [x] 文档：CUSTOM_SKILLS 两镜像（md5 一致 `1f122e91…`：steal 行 + state 行 rate_per_stack + 零效果定义）、阅读指南（v4.83 附录 E 行 + 计数 + §4 action_executor 行 + §9 两测试行）、data/README（计数）、暂未实现清单（头部 + 近似留档）、cheatsheet（steal/state 行）、README 计数；**custom 分组 4/7 → 5/8（test_web_data 清单与计数同步更新）**
- [ ] git 提交：未做（遵守约定）

## 11. v4.84 执行记录（2026-12-05，§10 落地）

### 完成情况对照（§10.6）

- [x] 框架机制一（分支回合条件）：A1-A4 全部落地——`_BRANCH_CONDITION_KEYS` += min_round/max_round（config.py）、`_parse_condition_fields` 解析（`_require_int minimum=1`，与触发器级同口径）、`ConditionalBranchSpec` 两字段（action_specs.py）、`_branch_matches` 两检查（action_executor.py）；conditions 简单形式与 all/any 组递归路径同时解锁
- [x] 框架机制二（steal 数组目标）：B1-B4——group 数组解析抽成模块级 `_parse_target_entries`（config.py，group 调用点改用、行为零变化）、steal 解析 `target` 为 list 且 kind=="steal" 时走 helper（attribute 类型保持旧行为）、`StealActionSpec.target_entries`（放在 amount 后避免 dataclass 默认值顺序错误）、`_execute_steal` 优先 `target_entries` 逐条 `_resolve_target_entry` 拼接
- [x] 框架新用例（C3）：`test_steal_branches.py` +7（分支回退+覆盖、简单形式 all 组、非法值报错 ×2 键 ×3 值、数组目标 16 down、count/priority、三类报错、判定门负向"友军失败不惩罚"）→ 文件 15/15
- [x] 数据重写（C1）：临时脚本 `merge_caoquan_triggers.py` 断言两段 steal 关键字段一致后合并——触发器 3→2；往返校验（target_entries 2 条目 / b0 max_round=3 回退 / b1 min_round=4 patched chance=0.1 fail_chance=0.3 / chance_scaling 保留 / 判定门 side=ENEMY）
- [x] shape 重写（C2）：`test_definition_shape` 改断言 conditional + overrides + 数组目标 + 判定门；**行为用例不改断言全过**（41/41 相关文件）
- [x] 随机流验证：进程内双构建（旧条目自 patch_v483_data.py 原样复制）20 种子 rounds 1-3 **逐事件逐位一致（20/20，含 payload）**；rounds=5 全 20 种子偏移，RNG 调用序列 diff 定位首个分歧掷点 = 第 4 回合友军偷取失败后 new 多掷一次 `chance(0.3)`（fail_chance 闸门）而 old 直接掷下一目标偷取概率——与 §10.4 预判完全一致
- [x] 全量回归：**1352 用例（1348 通过，4 个既有失败不变：cast_count/gang_yi/cang_qi×2）**，+7 框架用例零回归
- [x] counts：`validate_skills.py` 全绿 + `--counts` 全绿（用例 1352；三战 100 / special_states 10 / 武将 61 / 测试文件 109 均不变）
- [x] 冒烟 40 种子：40/40 有活动（触发 128、伤害 56139、治疗 68616、胜负 A0/B40）；战报抽查——percent 偷取行（"原始值…的3.0%"）、第 3 回合三友军分别对三敌（刘宏/关羽/张飞 各 ×3）、惩罚攻击行均在
- [x] 文档同步：CUSTOM_SKILLS 两镜像（md5 一致 `0b2aee3f…`：steal 行数组目标 + 分支条件段 min_round/max_round）、cheatsheet（steal/conditional 两行）、rules.md R4（分支回合条件 + 拆触发器替代法）、阅读指南（v4.84 版本表行 + 计数 1352 三处 + §4 action_executor 行 + §9 实测注与 2 测试行）、README（1352）、data/README（v4.84 条目）、暂未实现清单（头部 + 第 4 回合掷骰偏移行为注记）、记忆
- [ ] git 提交：未做（遵守约定）

### 执行中发现与修正

1. **基线导出脚本覆盖失误**：重构后重跑 export 脚本把参考流文件覆盖了——改用**进程内双构建对比**补救（v4.83 旧条目从入库脚本 patch_v483_data.py 原样复制进对比脚本，与 git 无关、可复现）；教训：参考基线文件命名要带版本后缀或只读。
2. **`StealActionSpec.target_entries` 字段位置**：dataclass 无默认值字段（target_mode/attributes/amount）必须在前——首插 target_mode 后报默认值顺序错误，移到 amount 后。
3. **探针事件名错**：steal 无专属事件，可观测量是 `runtime_attribute_bonus` 的 STATE_APPLIED（amount 负=被偷方、正=获得方；同状态刷新去重只发**首次**——4 次获得只 1 条事件）。
4. **目标模式名**：随机 N 人群体是 `CHOOSE_N_RANDOM_ENEMIES`（复数），`SINGLE_RANDOM_ENEMY` 不吃 count 恒 1 人；`FIXED_ALL_TEAM` 含施法者自己（操权御衡"偷自己"：-3/+3 净零但叠层照常）。
5. **事件对象读不到 round 属性**（getattr 恒 0）——偏移定位改用 RNG 调用序列 diff（monkeypatch `context.random.chance`），比事件 round 更精确。
6. **同状态重复施加只发一次 STATE_APPLIED**（普通属性状态；instance 叠层状态才每次发）——探针与测试断言均按此口径。

### 执行中发现与修正

1. **`_parse_special_states` 的 SpecialStateDef 构造被 A4 全局替换误伤**（rate_floor= 构造点匹配两处）——已撤销误插入；教训：构造点补字段必须按函数定位，不能全局替换。
2. **special_states 零效果定义被"effects 不能为空"拦截** → 放宽为合法（纯计数标记），文档同步。
3. **ALLY 侧目标语义排除自己**（targeting.py `_candidates`）——"友军四维和最高者"含刘宏本人必须用 `SINGLE_HIGHEST_COMBAT_TOTAL_TEAM`（TEAM 含施法者）。探针实测抓到（初版 ALLY 选中了 A2 而非四维和最高的 A1）。
4. **测试陷阱**：未被武将引用的战法不解析（mode 报错用例需 inherent_skill 引用）；战斗结束清场后查不到实例（percent 冻结基数断言从事件流抓）；TROOPS_RECOVERED 的 payload `source_skill_id` 存的是战法 **ID** 不是名字。
5. **skill_config tags 词表**：effect 只认 {伤害,控制,增益,减益}（"治疗"不合法——治疗语义放 buff）；`general_config` 条目必须带完整布阵字段（troops/total_attributes…），纯元数据条目会被 test_data_files 拦下。
6. **web 请求键** `carried_skill_uids`（不是 carried_skills）——冒烟时踩过。

## 10. v4.84 改造计划：操权御衡结构重构（2026-12-05，待执行）

### 10.0 起因与评估结论（已核实代码，未实施）

用户提议三条优化（原话要点）：

1. 用 conditional 的 **branches/overrides** 代替"前 3 回合 / 第 4 回合"两条触发器；
2. 偷取不再拆友军/敌军两个 steal——`target` 写**数组**（友军全体 + 敌军全体）；
3. 失败分支的惩罚攻击外包一层 **"TRIGGER_TARGET 是否为敌军"** 的判定。

评估结论（查证 config.py / action_executor.py / action_specs.py 后）：

| 提议 | 结论 | 依据 |
|---|---|---|
| ① branches/overrides | **可行，需新增分支回合条件**（小改） | overrides 按序号浅合并顶层 actions 模板（`_parse_branch_overrides`，config.py:3850），`chance`/`fail_chance` 恰是第 4 回合仅有的两个差异、都是 steal 顶层键 → 可覆盖；但 `_BRANCH_CONDITION_KEYS`（config.py:3886）无 `min_round`/`max_round`，回合数目前只有触发器级条件能判 |
| ② 数组目标 | **steal 不收数组，需新增**（复用 group 原语，小改） | steal 的 `target` 是单字符串（`_require_str`，config.py:3587）；数组目标目前仅 group 支持（条目 `{target, count, priority_names}` 各自选人后拼接，config.py:3544 + `_resolve_target_entry` action_executor.py:2933）。**不用 group 包装方案**（那会把 steal 嵌进 group、overrides 够不着嵌套动作，①②冲突） |
| ③ 敌军判定门 | **零新机制，现有键即够** | conditional `iterate: "TRIGGER_TARGET"` + 分支 `conditions: {side: "ENEMY"}` + `retarget: true`——`_branch_matches` 的 `side` 判遍历目标与 actor 的 team_id（action_executor.py:3161），fail 分支传入的 `trigger_target` 正是逐目标；语义正好实现"友军失败不触发惩罚" |

### 10.1 新机制

#### 10.1.1 分支回合条件 `min_round` / `max_round`

语义与触发器级条件**同口径**（min 含下界、max 含上界，`context.current_round` 判定）。加入后 `conditions` 简单形式（燕人咆哮式）与 `branches` 分支两处同时解锁——两处共用 `_BRANCH_CONDITION_KEYS` 白名单与 `_parse_condition_fields`。

#### 10.1.2 steal 数组目标

`steal.target` 接受与 group 相同的条目数组，各自选人后**按声明顺序拼接、不去重**（与 group 现状一致；本战法敌全体与友全体天然不相交）。数组条目/单字符串二选一；解析与校验复用 group 的既有逻辑。

#### 10.1.3 判定门（无框架改动）

见 10.0 ③。嵌套写法：fail 分支内 `conditional`（`iterate: TRIGGER_TARGET`、branches 仅一条 `side: ENEMY` + `retarget: true`）包住既有惩罚攻击 group。

### 10.2 改造点位清单

**机制一：分支回合条件**

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| A1 | `battle_arena/battle_arena/config.py` | `_BRANCH_CONDITION_KEYS`（约 L3886） | frozenset += `"min_round"`, `"max_round"` |
| A2 | `battle_arena/battle_arena/config.py` | `_parse_condition_fields`（约 L3904） | 解析两键为正整数（校验口径对齐触发器级 min_round/max_round 的解析处，实施时核对） |
| A3 | `battle_arena/battle_arena/action_specs.py` | `ConditionalBranchSpec` | += `min_round: int \| None = None`、`max_round: int \| None = None` |
| A4 | `battle_arena/battle_arena/action_executor.py` | `_branch_matches`（约 L3134） | 判定入口加两检查：`branch.min_round is not None and context.current_round < branch.min_round → False`；max_round 对称 |

**机制二：steal 数组目标**

| # | 文件 | 位置 | 改动 |
|---|---|---|---|
| B1 | `battle_arena/battle_arena/config.py` | group 数组目标解析段（L3543-3582） | 抽成共用 helper `_parse_target_entries(target_raw, path) -> tuple[TargetEntrySpec, ...]`；group 调用点改用（行为零变化） |
| B2 | `battle_arena/battle_arena/config.py` | steal 解析段（约 L3375） | `target` 为 list → 走 B1 helper 得 `target_entries`；字符串照旧 `canonical_target_name` |
| B3 | `battle_arena/battle_arena/action_specs.py` | `StealActionSpec` | += `target_entries: tuple[TargetEntrySpec, ...] \| None = None` |
| B4 | `battle_arena/battle_arena/action_executor.py` | `_execute_steal`（约 L2629） | 目标解析：`spec.target_entries` 优先——逐条 `_resolve_target_entry(...)` 拼接（与 `_execute_group` L2973 同模式）；否则 `_select_action_targets` 照旧 |

**数据与测试**

| # | 文件 | 改动 |
|---|---|---|
| C1 | `battle_arena/data/skills.json` | `cao_quan_yu_heng` 触发器 1+2 合并为一条 conditional 结构（草图见 §10.3），用临时 .py 脚本重写（嵌套结构深，勿手编 JSON） |
| C2 | `battle_arena/tests/test_cao_quan_yu_heng.py` | `test_definition_shape` 重写：3 触发器 → 2 触发器（偷取 conditional + 主将 t3 不动）新形状断言；行为用例应全部不改自过 |
| C3 | `battle_arena/tests/test_steal_branches.py` | 新增框架用例（见 §10.6） |

### 10.3 数据重写目标结构（草图）

```jsonc
// 触发器 1+2 合并（数组条目顺序保持 敌军在前——与现状随机流同序，见 §10.4）
{ "event": "ACTION_START_SKILLS", "chance": 1.0, "actions": [
  { "type": "conditional", "iterate": "SELF",
    "actions": [
      { "type": "steal",
        "target": [ {"target": "FIXED_ALL_ENEMIES"}, {"target": "FIXED_ALL_TEAM"} ],
        "attributes": "combat", "amount": 0.03, "mode": "percent", "duration": 99,
        "chance": 0.5,
        "chance_scaling": {"attribute": "INTELLIGENCE", "a": 600, "b": 600, "c": 1},
        "on_target_success_actions": [
          { "type": "state", "state_id": "cao_quan_mark", "target": "SELF",
            "duration": 99, "stack_mode": "instance", "max_stacks": 99, "removable": false },
          { "type": "recovery", "target": "TRIGGER_TARGET",
            "heal_coefficient": 0.5, "attribute": "INTELLIGENCE" } ],
        "on_target_fail_actions": [
          { "type": "conditional", "iterate": "TRIGGER_TARGET",
            "branches": [
              { "conditions": {"side": "ENEMY"}, "retarget": true,
                "actions": [ { "type": "group",
                  "target": "SINGLE_HIGHEST_COMBAT_TOTAL_TEAM", "target_as_actor": true,
                  "actions": [ { "type": "damage", "target": "TRIGGER_TARGET",
                    "damage_type": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
                    "coefficient": 0.8,
                    "scaling": {"attribute": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
                                "a": 0, "b": 500, "c": 1} } ] } ] } ] } ],
        "fail_chance": 1.0 }
    ],
    "branches": [
      { "conditions": {"max_round": 3}, "retarget": true },   // 无 actions/overrides → 回退模板
      { "conditions": {"min_round": 4}, "retarget": true,
        "overrides": {"1": {"chance": 0.1, "fail_chance": 0.3}} } ] } ] }
// 触发器 3（主将分支 owner_position + min_round 3 + max_fires 1）保持独立不动：
// max_fires 是触发器级一次性计数，折进 conditional 会第 3 回合起每轮重发、
// 三个 buff 同种覆盖刷新幅度（rate_per_stack 读到更高层数），语义即变。
```

写法要点（评估中核实的坑）：

- 分支形式 conditional 的 `iterate` **必填**（config.py:4059）——写 `SELF`；
- 两个分支都要 `retarget: true`，否则模板 steal 的目标被强制成 iterate 目标（自己）；
- branches 全不匹配时**什么都不执行**——`max_round: 3` 回退分支必须显式写；
- overrides 键是 1 起字符串序号（`"1"`）、patch 禁改 `type`、浅合并——`chance_scaling` 未覆盖则保留，合并结果与现 v4.83 round4 深拷贝数据**逐字段一致**；
- 主将触发器维持声明顺序在后（第 3 回合层数含本轮的时序不变——conditional 结构在触发器 1 位置，仍先于主将触发器）。

### 10.4 随机流影响分析（行为等价口径）

- **前 3 回合：逐位一致**（同种子同结果）。理由：conditional 本身不掷骰；分支 `chance` 缺省 1.0 不掷；数组拼接顺序 = 敌军在前（保持现"敌 steal → 友 steal"的掷骰顺序）；逐目标 chance 一掷不变；`fail_chance: 1.0` 走 `>= 1.0` 短路**不掷**；友军失败进判定门（side ENEMY 不命中）→ 无动作、不掷骰。
- **第 4 回合起：允许微小偏移**。友军失败也会先掷一次 `fail_chance 0.3` 才进判定门（现状友军 steal 无 fail 分支、不掷）→ 此后随机流错位、同种子对局结果可能不同；**语义等价**（判定门保证不打友军）。此差异留档进暂未实现清单的行为注记。
- 引擎级金样（unified_parity_golden）不覆盖战法数据，不受影响。

### 10.5 实施步骤

1. **导出参考事件流**（重构前基线）：操权御衡阵容（刘宏+关羽+张飞 vs 三敌）× 20 种子，导出 rounds 1-3 的逐事件序列（event_type + payload 摘要）存临时目录——供 §10.6 逐位对比。
2. 框架机制一（A1-A4）→ 机制二（B1-B4）；`validate_skills.py` 动作键清单同步。
3. 框架级新用例（C3）先写先过。
4. 数据重写（C1，临时 .py 脚本）→ shape 用例重写（C2）→ 行为用例跑绿。
5. 随机流对比（§10.6）→ 全量回归 → counts → 冒烟。
6. 收尾文档同步（§10.6 末项）+ 本节补执行记录。

### 10.6 验证与测试（完成定义）

**框架级新用例**（`test_steal_branches.py`）：

- [ ] 分支回合条件：`min_round: 4` 分支第 4 回合起才命中（前 3 回合执行回退/不执行）；`max_round: 3` 前 3 回合命中；`conditions` 简单形式同样可用回合条件；非法值（0/负数/非整数）解析报错。
- [ ] steal 数组目标：两条目按声明顺序拼接（敌先友后，用事件流目标序断言）；`count`/`priority_names` 条目可用；空数组/非法条目/与单字符串混写报错。
- [ ] 判定门负向：友军目标判定失败时**不**产生惩罚攻击（DAMAGE_DEALT 只落在敌军目标上）——重构后最关键的语义回归点。

**行为等价验证**：

- [ ] §10.5 步骤 1 的参考事件流对比：**rounds 1-3 同种子逐事件一致**（20/20 种子）；第 4 回合起允许偏移，抽查战报确认偏移仅源于"友军失败多掷一次 0.3"。
- [ ] `test_cao_quan_yu_heng.py` 行为用例（偷取治疗叠层 / 惩罚执行者=四维和最高 / 主将第 3 回合含本轮层数 / 非主将不触发 / 真实库冒烟）**不改断言全过**。

**回归与收尾**：

- [ ] 全量 unittest：基线 1345 / 4 既有失败不变（shape 用例改写后总数以实际为准，只允新键用例净增）。
- [ ] `validate_skills.py` 全绿 + counts 全绿（战法 100 / special_states 10 / 武将 61——条目数均不变）。
- [ ] 冒烟 40 种子：统计对照拆解表（偷取/治疗/惩罚攻击/第 3 回合增益/全体伤害均应有活动），战报抽查 percent 偷取与"分别"伤害行。
- [ ] 文档同步：CUSTOM_SKILLS 两镜像（6.3.1 conditional 条件表 + min_round/max_round 行、6.3.3 steal 行 + 数组目标，md5 一致）、cheatsheet（conditional/steal 行）、阅读指南（v4.84 版本行 + 计数）、data/README 版本注记、暂未实现清单（§10.4 第 4 回合掷骰差异留档）、skill references（rules.md 路由表若涉及）、记忆更新；不提交 git。

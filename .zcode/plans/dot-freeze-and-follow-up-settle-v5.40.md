# v5.40 计划：持续伤害结算机制重做 + 虚弱判定时机 + 大陨石术立即结算跟随实际受伤者 + 刘秀改归自定义

- 日期：2026-12-29
- 基线：main `513f12e`（v5.39），全量 `Ran 2811 tests OK (skipped=2)`、196 个测试文件
- 版本号：**v5.40**
- 状态：已批准（三次修订后定稿：① 虚弱判定时机 = 规避之后、抵御之前；② 立即结算 = 冻结数值 × 剩余回合数、最终减伤只算一次、不额外判定会心 / 奇谋）

## 一、背景

**现状（v5.13 口径）与用户实测的差距**：施加持续伤害时只冻结「基础伤害」（属性 + 兵力）；每一跳仍然实时读双方增减伤、实时掷一次会心/奇谋、实时掷一次 86%–96% 浮动。用户口径：**施加时算出一个冻结数值，每次触发只结合持有者的最终减伤**。

**虚弱的判定时机**：现在命中阶段一次性做完规避和抵御，虚弱要等伤害计算末段才判——a 虚弱时只要 b 有抵御，抵御先被消耗、虚弱走不到。用户口径是规避之后、抵御之前。

**立即结算**：现在是「记录的基础值 ×（系数 × 剩余跳数）」再走一遍完整伤害计算，会额外掷会心/奇谋。用户口径是冻结数值 × 剩余回合数、最终减伤只算一次、不额外判定会心/奇谋。

顺带改正两处 v5.39 的问题：大陨石术「立即结算」在护卫转移时落在原目标身上空转；陨石的 33.3% 实现成了每个目标各掷一次（原文「并有33.3%概率立即结算受到伤害的敌军的灼烧和叛逃伤害」与已确认口径是整批一次判定）。

## 二、已确认的口径

| 项 | 口径 |
|---|---|
| 冻结数值 | 施加时：双方属性、兵力、**双方一般增减伤**、施加方最终增伤、施加时的虎嗔层数、进阶、士气、兵种克制、保底伤害 |
| 每次触发 | 触发时照常走一遍结算流程，伤害计算 = 冻结数值 × 持有者**当时**的最终减伤（含警戒、分担、伤害延后） |
| 立即结算 | 冻结数值 × 剩余持续回合数，持有者的最终减伤**只算一次**（警戒等不反复触发）；不额外判定会心 / 奇谋；护卫、规避、虚弱、抵御照常生效，只是伤害计算特殊 |
| 随机浮动 | 持续伤害没有浮动——减伤不变时每跳完全相同 |
| 会心 / 奇谋 | 施加时判定一次；成功则之后每跳都带增伤 |
| 虎嗔类「受到伤害率提高」 | 只认施加时的层数（在增减伤之前，随冻结数值一起定） |
| 虚弱判定时机 | **规避之后、抵御之前**，所有伤害统一；施加时不判定。a 虚弱打 b：b 规避失败 → 伤害归零且不触发抵御 |
| 护卫转移 | 冻结数值照搬，最终减伤换成护卫来源的；原目标等同规避 |
| 重施 / 刷新 | 按新一次施加重算冻结数值、重判会心 |
| 大陨石术 33.3% | 整批一次判定；中了则每个**实际受伤者**各结算一次 |
| 刘秀 / 大陨石术 | 归「自定义」组（用户自定义武将） |
| ST 前缀武将 | 来自率土之滨；ST曹彰简介改为「ST曹彰（率土之滨，魏阵营）」 |

## 三、持续伤害结算机制重做

**施加时**（`ContinuousDamageBasisProducer`，在 `_freeze_continuous_params` 的既有时点）——按施加时的状态以持续伤害身份走一遍伤害计算，走到「持有者最终减伤」之前为止：

```
基础公式（施加时双方属性、兵力；叛逃无视防御；施加者看破的无视防御率）
× 普通增减伤池（施加时双方一般增减伤；会心成功时会心增伤并入；施加者看破对一般减伤的穿透）
× 进阶增减伤 + 保底伤害（施加时兵力）
× （伤害率系数 + 施加时的虎嗔加成）
× 施加时士气 × 施加时兵种克制
× 施加方的最终增减伤（合计下限 0.1）
= 冻结数值（无随机浮动、不判定虚弱）
```

**每次跳伤**（行动开始，`trigger_system.py:351`）：伤害前事件 → 免疫 → 会心（取施加时的结果，不再掷）→ 命中 / 规避 → 虚弱判定 → 抵御 → **冻结数值 × 持有者当时的最终减伤序列**（警戒、分担、延后；对最终减伤的看破穿透取施加时的值；合计下限 0.1）→ 取整。

**立即结算**（`action_executor.py:2996`）：同一套结算流程照常走——护卫转移、规避、虚弱、抵御及其事件照常生效；伤害计算 = **冻结数值 × 剩余持续回合数**（跳数口径与 `cap_to_battle_end` 封顶不变）→ 对持有者的最终减伤**只算一次**；不掷会心 / 奇谋（取施加时的结果）。伤害身份（有战法溯源即战法伤害）、说明行、`end_state` 语义不变。

**数据契约**
- `FrozenContinuousDamageBasis`（`stage10_state_params.py:277`）新增：`tick_damage_at_application`（冻结数值）、`pierce_rate_at_application`、`critical_at_application`、`critical_state_id_at_application`；`base_damage_at_application` 保留作回退。
- `DamageRequest` / `DamageEffect` 新增同名字段透传；带冻结数值的请求跳过攻方存活校验（同 `fixed_base_damage` 的既有处理）。冻结数值缺失时回退现有路径（旧 stage7 周期伤害不受影响）。
- 新字段登记消费点（`test_action_field_consumption` 守门）。

**改动点**
- `sgs_v2/battle_core/damage_system.py`：新增冻结计算入口（复用 `_calculate_flow` 各段）；`_calculate_flow` 增加「带冻结数值」分支（跳过公式、普通池、进阶、保底、系数、士气、克制、浮动；最终阶段只保留目标侧四类条目 `_TARGET_SIDE_FINAL_KINDS` + 本地警戒 / 分担）。不改变现有 `snapshot_only=True` 的语义（`test_bing_zhou_tu_qi.py:305,317` 依赖它）。
- `continuous_damage_basis_producer.py`：`freeze_base_damage` 扩展为同时产出冻结数值与会心结果；`trigger_system.py` 的跳伤请求、`action_executor.py` 的 `_execute_settle_dot` 改走新通道。
- 冻结计算必须零副作用：不派发事件、不消费状态、不改账本；随机数只允许消耗会心那一掷（施加者无会心 / 奇谋状态时零消耗）。若发现有概率型规则条目作用于持续伤害，施加时掷一次并冻结，并在回报里说明。
- 登记 `Guide/引擎说明/VENDORED_ENGINE_NOTICE.md`（v5.40 条目）。

## 四、虚弱的判定时机（所有伤害统一）

- 命中阶段由「一次性做完规避和抵御」改为三步：**规避段 → 虚弱判定 → 抵御段**（`resolve_hit` 已有的 `"evasion"` / `"no_evasion"` 两段编排可直接复用，`stage11_state_runtime.py:251`）。删除伤害计算末段的虚弱归零分支（`damage_system.py:697-705`）。
- 规避段包含必中、规避掷点、谋略概率免伤（荣光）；这一段被挡下的伤害不判虚弱。
- 虚弱判定：施加者当前处于虚弱 → 标准虚弱直接归零，带失手概率的掷一次（v5.39 的 `block_probability`）。归零时**不进入抵御段**（抵御层保留）、不进入伤害计算（不掷浮动）；结果形态沿用现状——不算规避、伤害 0、附加动作照常执行、带会心结果。无来源伤害（铁索传递）不判虚弱。
- 必中、无来源、谋略概率免伤的既有语义不变。

## 五、大陨石术立即结算跟随实际受伤者

- **数据**（`data/skills.json` 陨石段）：由「目标组内伤害 + 内层整组判定」改为单个多目标伤害动作：随机 2 名敌军受 66.6% 谋略伤害，附加动作写两个「立即结算」（灼烧、叛逃，均带 `cap_to_battle_end`），新增键 `follow_up_chance: 0.333`。
- **新键 `follow_up_chance`**（`config.py` 解析 + `action_executor.py` `_execute_damage`）：本次伤害动作**一次判定**；中了则每个实际受伤者各执行一次附加动作（同一次伤害里同一单位承接两次只结算一次）。不写该键的战法行为不变。按 v4.61 概率类字段统一写法支持 `_scaling / _cap / _floor`，掷点走 `_action_chance`（`NoBareChanceRollsTest` 守门）。
- 附加动作白名单（`config.py:1684`）加 `settle_dot`。
- 结果：被护卫转移时原目标不结算、护卫来源结算（附加动作按 `resolution.damage.target_id` 取人，`action_executor.py:1573`，已有测试锁定）；被闪避 / 规避不结算；被抵御照常结算（v5.25 口径）；「命中后」流程只认原目标（现状已符合）。
- 撤掉留档：`Guide/暂未实现部分/三战官方战法暂未实现机制.md` 5.8 节及三处指回句。

## 六、刘秀 / 大陨石术改归自定义、ST曹彰简介

- `general_config.json`：`liu_xiu` 改 `source / sources / source_title / library_group` 为自定义写法（与 ST曹彰同形）；`st_cao_zhang` 简介改「ST曹彰（率土之滨，魏阵营）」。
- `generals.json`：`liu_xiu` 改为自定义组的 8 键风格（五个标记键随组规删除；后端与前端零消费）。
- `skill_config.json`：`da_yun_shi_shu` 改自定义写法并补 `source_title`、`library_group`。
- 网页端分组实时统计随之变为三战 66 将 / 117 战法 + 自定义 14 将 / 20 战法；`meta.json` 与 `validate --counts` 的数字不变。
- 测试断言：`test_web_data.py`（计数 14 / 20、两个成员清单）、`test_new_generals_v539.py`（分组断言翻转、简介断言）、`test_da_yun_shi_shu.py` 的来源断言。

## 七、行为变化（都是本次口径的直接结果）

1. 所有带持续伤害的对局：跳伤数值变化；每跳少掷会心与浮动两次，施加时可能多掷一次会心。
2. 施加者之后的兵力、属性、增减伤、会心状态变化不再影响已施加的状态（施加者阵亡后照常跳，且仍带施加时的会心）。
3. 持有者之后的一般减伤变化不影响；最终减伤实时；虎嗔只认施加时层数。
4. 护卫转移：兵种克制不再按护卫者兵种重算（随冻结数值照搬）。
5. 立即结算：按冻结数值 × 剩余回合数计算，虎嗔加成随跳数一起放大（现状只算一次）；不再额外掷会心 / 奇谋与浮动。
6. **虚弱与抵御的先后**：现状抵御先生效（层被消耗）、不走虚弱判定；改为虚弱先生效、抵御层保留。发生过虚弱归零的对局不再消耗浮动掷点，带失手概率的虚弱掷点位置前移——这些对局的后续随机流会变。
7. 藤甲「点燃」是独立的一笔伤害，不受影响；战报的持续伤害行本来不带会心标记，不变。

## 八、测试与验证

- **新增 `tests/test_dot_freeze_v540.py`**，每条口径至少一个用例：减伤不变时多回合每跳数值完全相同；施加者之后增伤到期 / 降属性 / 损兵 / 会心状态消失都不影响；施加后获得会心状态也不影响；施加者施加时处于虚弱，冻结数值正常；施加者之后被虚弱，每跳判定；持有者之后获得一般减伤不影响、获得最终减伤才变；虎嗔只认施加时层数；护卫转移照搬冻结数值并改用护卫者最终减伤；重施刷新后重算；同种子下施加时恰好多掷一次会心（施加者带会心状态时）。另加一个**手算锚点**：构造无增减伤的简单阵容，手算冻结数值与跳伤，对照引擎输出。
- **立即结算用例**：数值 = 冻结数值 × 剩余回合数再过一次最终减伤；带警戒的持有者只触发一次警戒（只消耗 1 层）；施加者带会心状态时不再掷会心（随机流无额外消耗）；被护卫转移、被规避、施加者虚弱归零、被抵御四种场景各自照常生效。
- **新增虚弱时机用例**：a 虚弱 + b 有抵御，规避失败 → 伤害 0、抵御层保留；b 规避成功 → 算规避、不判虚弱、不消耗抵御；a 带失手概率的虚弱 → 掷中归零不消耗抵御、掷不中抵御照常生效；必中不变；持续伤害与立即结算同口径。
- **既有锚点反转**：v5.13 那批把「实时」写死的用例（`test_special_base_damage_v513.py`、`test_barrier_and_dot_freeze.py`、`test_final_reduction_order.py`、`test_settle_dot.py`、`test_rebellion_ignore_defense.py`、`test_hu_chen_v479.py`、`test_xiang_bing.py`、`test_damage_pipeline_v512.py`、`test_flow_v514_escort.py`、`test_reapplication_rules.py`、`test_state_memory.py` 等）逐条按新口径改写并注明；锚定「抵御优先于虚弱」或虚弱掷点位置的用例同样反转。
- **大陨石术**：结构断言重写；整批一次判定；护卫转移时结算护卫来源、原目标不结算；护卫来源同时是目标时只结算一次；被闪避不结算；抵御照常结算。
- **回归对照**：改前 / 改后两棵树跑同一批**不含持续伤害、不出现虚弱归零**的对局，要求逐字节一致；其余对局按预期变化并抽 3 局逐事件归因。`tests/test_unified_parity.py --regen` 重生成金样，改前 / 改后金样按「是否含持续伤害战法 / 虚弱」分类核对差异范围。
- 全量只增不减（基线 2811）；`validate_skills.py` 与 `--counts` 全过；双镜像三份逐字节一致；干净检出跑全量。
- **内置浏览器实测**：刘秀 / 大陨石术在「自定义」组可选可战；ST曹彰简介；带灼烧的对局里每跳数值一致（战报详情逐条增减伤行只剩持有者最终减伤）；大陨石术陨石整批判定。

## 九、文档同步

`伤害公式.md`（持续伤害口径段重写、立即结算、虚弱判定时机）、`状态说明.md`、`各种状态详细说明.md`（虚弱、灼烧等条目）、`CUSTOM_SKILLS.md`（持续伤害语义、`follow_up_chance`、附加动作可用立即结算）及 `battle_arena/docs/` 镜像、战法制作 skill 的 `rules.md` / `cheatsheet.md`、`CUSTOM_GENERALS.md` 双镜像（:52 范例段重写）、两份 `README.md`、`data/README.md`、项目阅读指南（版本表 v5.40）、维护注意事项、AI 协作日志（新增条目，旧日志不改）、暂未实现清单。更新说明不写数值。Gemini 的装备锻造动画内容逐字不动。

## 十、执行方式

主会话只做监控、集成复核、内置浏览器实测与收尾；子代理独立 git 工作树，集成分支验证后快进主树。

**第一波（三包并行）**
- **P1 引擎**：持续伤害冻结与触发通道 + 立即结算 + 虚弱判定时机（`sgs_v2` 引擎 + `action_executor.py` 的 `_execute_settle_dot`）+ 新口径测试 + 既有锚点测试反转。
- **P2 大陨石术**：附加动作白名单与 `follow_up_chance` + 数据改写 + 测试 + 撤 5.8 留档 + 教程章节。
- **P3 归属**：刘秀 / 大陨石术改自定义、ST曹彰简介 + 断言与相关文档。

**第二波（合入后）**
- **P4 收口测试**：剩余连带用例、金样重生成、回归对照、全量清零。
- **P5 文档**：其余文档与终值回填。

## 十一、收尾

主树快进 → 全量与校验 → 提交计划文件 → 版本化提交 `feat: v5.40 持续伤害结算机制重做（施加时冻结数值、触发时只乘持有者最终减伤、会心奇谋施加时判定一次）；立即结算改为冻结数值乘剩余回合数、最终减伤只算一次；虚弱判定时机调整为规避之后抵御之前；大陨石术立即结算跟随实际受伤者；刘秀、大陨石术改归自定义组` → `u-<12 位短SHA>` 标签双推 → 清理工作树 → 更新记忆。

---

## 附录 A：现状代码索引（2026-12-29 三路只读调研所得，行号对应 `513f12e`）

路径前缀 `battle_arena/`（引擎 = `sgs_v2/battle_core/`，框架 = `battle_arena/`）。

**施加时**
- `FrozenContinuousDamageBasis`：`stage10_state_params.py:277-301`——已有 `base_damage_at_application`（v5.13 记录的基础值）、`locked_modifier_plan`（恒空）、`locked_crit_context`（恒 None）、`formula_policy_result`（叛逃 / 破阵 → 无视防御）、`source_formula_facts`（兵力 / 属性 / 等级 / 士气 / 兵种 / 进阶 / 皮肤增量）。
- capture：`continuous_damage_basis_producer.py:162-294`（伤害类型路由 176-206；`arena_dot_damage_types` 覆盖；公式策略 208-236；来源事实 239-263）。
- `freeze_base_damage`：`continuous_damage_basis_producer.py:90-142`（只跑基础公式段 `calculate_base_damage`，`damage_system.py:1012-1057`）。
- 统一入口：`state_lifecycle_system.py:348-374` `_freeze_continuous_params`（apply :1341、refresh :1700、预备载荷 :376-433）；幂等分支看 `base_damage_at_application is not None`。
- capture 三个入口：`skill_resolver.py:603-633`（战法 / 触发器路径，发生在战法动作执行期间）、`state_lifecycle_system.py:1311-1339`（兜底）。

**每次跳伤**
- 入口：`engine.py:151-164` → `trigger_system.py:137-224`（DOT 收集、伪报暂停、威慑封印）→ `_intents_for_state`：`trigger_system.py:351-394`（`calc_basis=LIVE_RUNTIME`、`fixed_base_damage=basis.base_damage_at_application`）→ `damage_instance_coordinator.py:454-490 / 517-731` → `damage_system.calculate`。
- `_calculate_flow`（`damage_system.py:407-770`）乘区顺序：护卫转移（入口 388-405）→ BEFORE_DAMAGE（440-470）→ 规则收集（474）→ 免疫（478-496）→ 会心掷点（498-502，`_resolve_stage11_critical` 1059-1076 → `stage11_state_runtime.resolve_critical` 365-427）→ `_hit.resolve`（504-507）→ `stage11.resolve_hit(phase="full")` 规避 + 抵御（528-563）→ 公式策略（575-612）→ `fixed_base_damage`（615-617）→ 铁索拆分（634）→ 看破穿透（636-640）→ 普通池 `resolve_ordinary`（642-649）→ 进阶（651-658）→ 保底（659-661）→ 虎嗔 `_resolve_damage_rate_bonus`（669-671）→ 系数缩放（672-674）→ 克制（676-683）→ 士气（684-688）→ 随机浮动 `randint(86,96)`（689-690）→ **虚弱归零（697-705）** → `_final_stage`（718-726）→ 取整（730）。
- `resolve_hit`（`stage11_state_runtime.py:251-363`）：`phase` 取 `"full" | "evasion" | "no_evasion"`——`"evasion"` 只做必中 + 规避掷点 + 谋略概率免伤（荣光）；`"no_evasion"` 跳过规避掷点、做抵御；`"full"` 一次做完。
- `_roll`（`stage11_state_runtime.py:200-206`）：概率 ≤0 / ≥1 不消耗随机数。
- 普通池 `resolve_ordinary`：`damage_modifier_system.py:363-504`（`factor = max(0.1, 1+增伤合计) × max(0, 1−min(0.9, 减伤合计))`，会心 bonus 并入攻方增伤，看破只折算防方减伤）。
- 最终池 `resolve_final`：`damage_modifier_system.py:526-749`（第一步攻方最终增减伤逐条相乘、合计 clamp ≥0.1〔651〕；第二步防方最终减伤逐条前进——条件条目〔警戒 6% 阈值〕、拆分条目〔延后 / 分担〕、看破穿透整体乘数、合计 clamp ≥0.1〔669〕）。
- `_TARGET_SIDE_FINAL_KINDS`：`damage_system.py:253-260`（FINAL_INCOMING_INCREASE / REDUCTION / DEFERRAL / SHARE）；`_final_stage`：`damage_system.py:863-901`（`snapshot_only` 时不加本地警戒 / 分担条目）。
- `_local_target_side_entries`：`damage_system.py:772-861`（警戒条件条目：生效即消耗 1 层；分担拆分条目）。
- 规则收集（框架）：`damage_rules.py:715-1075`——兵种克制（719-743）、`arena_outgoing_up/down`（859-868，OUTGOING）、`arena_incoming_up/down`（869-877，INCOMING，锋啸 `requirement: continuous` 在此）、`arena_final_up/down`（878-888，SINGLE_HIT 攻方）、`arena_final_incoming_up/down`（896-905，SINGLE_HIT 防方）、固定减伤（907-929，仅普攻）、伤害延后拆分（931-962）、段级最终增伤 `arena_active_final_rate`（1043-1073，库内 0 处使用，只在 damage 动作的 try 块内设置 `action_executor.py:1503-1539`）。
- 虎嗔 `damage_rate_taken_up`：`damage_rules.py:504-531` `make_damage_rate_bonus_resolver`（与系数**加减**，不进增减伤池）。
- 藤甲 `dot_penalty`（点燃）：`skill_trigger_system.py:2160-2223` `_settle_dot_penalty`——独立的一笔 SKILL 身份伤害（`stat_source_id` = DOT 施加者），与冻结无关。
- 护卫转移：`calculate()` 入口（`damage_system.py:388-405`）`request.target_id` 替换为护卫来源，结果带 `redirected_to`；`resolution.damage.target_id` = 护卫来源。
- 虚弱：`stage11.weakness_blocks(context, source_id)`（v5.39 P2 按 `block_probability` 掷骰）。

**立即结算**
- `_execute_settle_dot`：`action_executor.py:2996-3164`（跳数 `dot_remaining_ticks` 518-545；封顶 `_target_actions_to_battle_end` 2969-2994；`coefficient = basis.coefficient × remaining` 3067；存活施加者 SKILL / ACTIVE_SKILL 身份 3094-3117、阵亡 CONTINUOUS 3118-3139；说明行 3140-3156；`end_state` 3157-3162）。结算不回写跳数。
- `SettleDotActionSpec`：`action_specs.py:497-521`；解析 `config.py:5507-5553`（无未知键守卫）。

**附加动作**
- 白名单 `_FOLLOW_UP_ACTION_TYPES`：`config.py:1681-1688`（不含 `settle_dot`、`group`）；`_parse_damage_follow_up`：`config.py:1774-1824`（禁 `target` / `target_count` / 嵌套 `follow_up`；spec 一律 `replace(target_mode="TRIGGER_TARGET")`）；挂载点 `config.py:1950`、`DamageSpec.follow_up` `config.py:542`。
- 执行：`action_executor.py:1466`（`_execute_damage` 目标循环）→ 1540-1549（每目标伤害后调 follow_up）→ `_damage_follow_up_due` 1558-1571（未 prevented 即触发；抵御照常）→ `_run_damage_follow_up` 1573-1592（`unit = context.units.get(damage.target_id)`，`execute(..., trigger_target=unit, forced_targets=[unit])`）。
- `_select_action_targets_base`：`action_executor.py:387-388`（`forced_targets is not None` 直接返回）。
- 「命中后」与护卫转移：`active_skills.py:1677-1699` `_normal_attack_hit`（`redirected_to` → 不命中，突击与命中后都不跑）。
- 库内 `settle_dot` 共 3 处：`skills.json:9249 / 9254`（大陨石术）、`:2594`（水淹七军，触发器级独立动作，不绑定伤害，不改）；`follow_up` 13 处（均为 state / damage 类）。

**战报**
- DOT 行走通用 DAMAGE_DEALT 渲染（`report.py:714-737` `_damage_source`，带 `source_skill_id` 时显示战法名；不显示会心标记，payload 无 `critical_triggered`）；逐条增减伤行取 `final_modifiers`（`report.py:480-560`，只认四种 FINAL_* kind；引擎 `damage_resolution_system.py:290-335`）；简版聚合 `report_simple.py:829-856`。

**金样与回归**
- `tests/test_unified_parity.py`（比对；`--regen` 重生成，可 `--out`）；金样 `tests/unified_parity_golden.json`。
- pair_regress 是会话级临时脚本，需在 `%TEMP%\zcode-v540\` 重建。
- `snapshot_only=True` 现有调用点只有 `tests/test_bing_zhou_tu_qi.py:305,317`。

**归属改动点（P3）**
- `generals.json`：`liu_xiu` 2704-2738（13 键）→ 8 键风格（对照 `st_cao_zhang` 2739-2768）。
- `general_config.json`：`liu_xiu` 718-726（`source: sanzhan_table` / `source_title: 三战武将表`，无 `sources`、`library_group`）→ 自定义写法（对照 `st_cao_zhang` 727-739）；`st_cao_zhang` 简介改「率土之滨」（先例 :629 / :641 / :653）。
- `skill_config.json`：`da_yun_shi_shu` 4607-4647（`source / sources: sanzhan_official`）→ custom + 补 `source_title`、`library_group`。
- 分组判定：`web_data.py:164-171` `_entry_group`（条目 `library_group` 优先，缺失回退文件组）；分组计数实时统计（664-680）。
- 测试：`test_web_data.py:82-83`（`(13, 19)` → `(14, 20)`）、`:125-129`、`:130-138`、`:117-124`；`test_new_generals_v539.py:11-13 / 87-96 / 124-138 / 140-154 / 156-164`；`test_da_yun_shi_shu.py:170`。
- `meta.json` 不改；`validate --counts` 数字不变。
- 文档：两份 `README.md:203 / 206 / 211 / 409 / 432`、`data/README.md:8 / 122-123 / 410-411`、`项目阅读指南.md:5 / 409 / 427`、`维护注意事项.md:4`、`CUSTOM_GENERALS.md` 双镜像 `:52`、`AI协作日志.md` 新增条目。

## 附录 B：执行记录

（随执行追加）

### B.1 基线核对与环境准备（2026-12-29）

- main = `513f12e`，标签 `u-513f12e08dd8`；主树只有本地文件改动。
- 工作树：`.zcode/worktrees/p1`（`v540/p1` 引擎）、`p2`（`v540/p2` 大陨石术）、`p3`（`v540/p3` 归属）、`integrate`（`v540/integrate` 集成）；`.zcode/worktrees/` 写入 `.git/info/exclude`；各树同步本机 `general_data.json / equipment_data.json / tuo_*.json / team_data.json` 与 samples。
- 工作树里 `git status` 显示的若干 `samples/*.json` 已修改是换行符假差异（`core.autocrlf=true`、本机文件是 LF），实际内容有差的只有主树本就修改的 `huangma_vs_fugui.json`。

### B.2 第一波：P3 归属包（完成，提交 `44af12b`）

- 改动：`general_config.json`（刘秀四键改自定义写法、ST曹彰简介改率土之滨）、`generals.json`（刘秀 13 键 → 8 键）、`skill_config.json`（大陨石术改 custom 并补 `source_title` / `library_group`）、`test_web_data.py`（14 / 20、成员清单）、`test_new_generals_v539.py`（分组断言翻转）、`test_da_yun_shi_shu.py:170`、五份文档（两份 README、`data/README.md`、项目阅读指南、维护注意事项、`CUSTOM_GENERALS.md` 双镜像 :52 重写并写入两条归属规则）。
- 实跑：定向 185 例通过；`validate_skills.py`（含 `--counts`）通过。
- 主会话复核：逐行看了数据与文档 diff，事实无误。
- 清单外发现（交 P5）：`Guide/项目阅读指南/项目阅读指南.md:405` 分组说明段写「共 12 武将 / 18 战法」，自 v5.39 起就过时（现应 14 / 20）。

### B.3 第一波：P2 大陨石术包（完成，提交 `727e795`）

- 改动：`config.py`（白名单加 `settle_dot`、`_DAMAGE_SPEC_KEYS` 加 `follow_up_chance` 及三个兄弟键、`DamageSpec` 新字段 `follow_up_chance / chance_scaling / chance_cap / chance_floor`、写了概率或兄弟键而没有 `follow_up` 报错）、`action_executor.py` 的 `_execute_damage`（目标循环前判定一次；按 `resolution.damage.target_id` 去重执行；未写键路径不变）、`skills.json` 陨石段改单个多目标伤害动作、`test_da_yun_shi_shu.py` 重写、`test_flow_v514_follow_up.py` 新增两组用例、五份文档（`CUSTOM_SKILLS.md` 双镜像、cheatsheet、rules、暂未实现清单撤 5.8）。
- 实跑：全量 `Ran 2826 tests OK (skipped=2)`（基线 2811，+15）。
- 主会话复核：代码与数据 diff 逐行看过；文档事实无误。
- 留给后续包的两点：
  1. **AI 导入提示词余量很紧**——`skill_pipeline.build_system_prompt` 拼 rules.md / cheatsheet.md 全文，硬上限 72,000 字符；P2 的新增文字曾把某个查询顶到上限，已压缩（现 69,964 / 71,857 / 65,521）。后续文档包若再增补这两份文件必须先跑 `tests.test_ai_pipeline`。
  2. cheatsheet 的 `settle_dot` 行与 `CUSTOM_SKILLS.md` 的 settle_dot 章节仍写着 v5.13 的数值口径（「基础伤害用施加时记录值、增减伤实时、可会心/奇谋」）——P2 不知道新的数值口径，由 P5 改成 v5.40 口径。
- 已知细节：`follow_up_chance` 在目标循环之前判定，目标选择结果为空时也会判定一次（库内陨石段恒有目标，无实际影响）。

### B.4 主会话独立探针：陨石判定粒度（改前 vs 集成分支）

- 脚本 `%TEMP%\zcode-v540\probe_v540.py meteorite 200`（只订阅事件总线；刘秀 vs 三敌，同 `test_da_yun_shi_shu` 的阵容）。
- 改前（主树 `513f12e`）：陨石发动 350 次，「同一发动里有人结算、有人不结算」163 次；每次发动结算人数分布 0 人 152 / 1 人 163 / 2 人 35——**证实 v5.39 实现是每个目标各掷一次**。
- 改后（集成分支 `2d22bbe`）：发动 330 次，混合 0 次；分布 0 人 224 / 2 人 106；结算率 106 / 330 ≈ 32%，与整批一次判定 33.3% 吻合。
- 探针踩坑：灼烧跳伤的伤害率也是 66.6%，识别陨石本体必须排除带 `source_state_id` 的伤害。

### B.5 集成分支现状

- `0d9ebb9` = `513f12e` + P3 + P2 + P1（三次合并均无冲突；`action_executor.py` 两个包各改一段，自动合并）。此前 `2d22bbe`（P3 + P2）上两包交叉定向测试 197 例通过；`validate_skills.py` 通过；`--counts` 余「用例数 2811 → 实际值」待终值回填（P5）。

### B.6 第一波：P1 引擎包（完成，提交 `8be68c0`）

- 改动：`damage_system.py`（`DamageRequest` 四个冻结字段；新增零副作用冻结入口 `freeze_continuous_damage` 与 `FrozenContinuousDamageComputation`；公式段抽成 `_resolve_formula_lane` / `_pre_final_arithmetic` / `_outgoing_final_multiplier` 供正常流程与冻结入口复用；`_calculate_flow` 新增冻结数值分支；防御判定改三步 + `_weakness_zeroed_result`；带冻结数值的请求跳过攻方存活校验）、`continuous_damage_basis_producer.py`（`freeze_base_damage` 同时产出冻结单跳数值 / 看破穿透率 / 会心结果；公式上下文复用 capture 锁定的那份，不重掷破阵按次概率）、`stage10_state_params.py`（`FrozenContinuousDamageBasis` 四个新字段 + 校验）、`state_lifecycle_system.py`（幂等判断改看 `tick_damage_at_application`）、`trigger_system.py`（跳伤请求带冻结四字段，缺失回退 v5.13 路径）、`effects.py`（`DamageEffect` 同名四字段）、`action_executor.py` 的 `_execute_settle_dot`（`frozen_tick_damage = 冻结单跳 × 封顶后剩余跳数`）。
- 白名单外四个框架文件零改动。段级最终增伤 `arena_active_final_rate` 有锁定测试（`test_segment_final_rate_not_frozen_into_dot`）。概率型规则条目实查全部为 1.0，不需要施加时掷点。
- 测试：新增 `test_dot_freeze_v540.py`（25 例）、`test_weakness_timing_v540.py`（12 例）；反转 `test_special_base_damage_v513.py`（2 例）、`test_settle_dot.py`（3 例）、`test_weakness_probability.py`（固定种子序列）、`test_branch_overrides_rewrite_v516.py`（锦帆军 10 个签名重生成）、`test_advancement_bonus_v538.py`（1 例）。P1 树全量 `Ran 2848 tests FAILED (failures=3)`，3 条均为金样未重生成的预期失败。
- 主会话复核：
  - 引擎 diff 逐段读过，与口径一致；快照 `snapshot_only=True` 保持 v5.39 语义（`test_bing_zhou_tu_qi.py` 未改且通过）。
  - **虎嗔旧测试未改仍通过是合理的**——`test_hu_chen_v479.py:355` 的场景是层数在施加**之前**就挂在目标身上，新旧口径结果相同；只是 :356 与 :394-396 的注释（「结算时按当时层数重放」）过时，交 P4 改注释。
- 金样对照的局限：金样只覆盖 52 个战法 id，**没有任何施加虚弱的主库战法**（施加虚弱的 10 个：傲睨王侯 / 仁德载世 / 虚实待法 / 程狄不遇 / 谋定后动？等均在覆盖外），带持续伤害的只有兴云布雨。所以「75 通过 / 3 失败」只证明了「不含持续伤害的对局逐字节一致」，**没有覆盖虚弱时机的变化**——补充对照交 P4。

### B.7 主会话独立探针：持续伤害每跳数值（改前 vs 集成分支 `0d9ebb9`）

- 脚本 `%TEMP%\zcode-v540\probe_v540.py dot 3`（刘秀 vs 三敌，seed=3；8 回合里施加者兵力从 60000 降到约 47600）。
- 改前：每个（目标, 状态）8 跳数值各不相同（498～651），随施加者损兵与随机浮动变化。
- 改后：每个（目标, 状态）8 跳数值**完全相同**（灼烧 579、叛逃 685），施加者损兵不影响；数值落在改前区间内。

### B.8 主会话独立探针：虚弱判定时机（改前 vs 集成分支 `0d9ebb9`）

- 脚本 `%TEMP%\zcode-v540\probe_v540.py weakness`（a 战前挂虚弱、第 1 回合对 b 一段确定性战法伤害；b 带抵御且规避必失败；给随机数发生器计数）。
- 改前：那段伤害被**抵御**挡下（带抵御标记），抵御层在第 1 回合被消耗；a 的两次普攻归零前仍掷了浮动；浮动掷点共 4 次。
- 改后：那段伤害被**虚弱归零**（无抵御标记），全程无抵御消耗事件；归零的伤害不再掷浮动，浮动掷点共 2 次。
- 结论：与用户口径「b 规避失败，伤害被虚弱归 0 且不触发抵御」一致；含虚弱的对局随机流必然变化，属预期。

### B.9 集成分支全量与内置浏览器实测（`0d9ebb9`）

- 全量：`Ran 2863 tests FAILED (failures=3, skipped=2)`——2863 = 2811 + P2 的 15 + P1 的 37；3 条失败均为 `test_unified_parity` 金样未重生成的预期失败（`test_lib_my_strategy_dot`、`test_main_xing_yun_bu_yu_A`、`test_main_xing_yun_bu_yu_B`），无其它失败。
- 网页服务：在集成树用 `python -m battle_arena web --host 127.0.0.1 --port 8461` 启动（不带 `--open` / `--reload`），只用内置浏览器访问，实测结束已停服务、关标签页。
- **分组与简介**：武将库显示「三战 66 名武将」「自定义 14 名武将」；刘秀与 ST曹彰都在自定义分类，三战分类无刘秀；刘秀详情「刘秀 · 自定义」「来源：自定义」、自带大陨石术；ST曹彰列传生平开头「ST曹彰（率土之滨，魏阵营）。五兵之烈：…」。
- **每跳数值一致**（A 队刘秀 vs B 队 SP皇甫嵩 / SP马超 / 许攸，种子 3）：陨星第 1 回合给三人挂灼烧与叛逃，之后每回合跳伤每个目标每种状态完全相同——许攸 71 / 93、SP皇甫嵩 61 / 63、SP马超 86 / 93，连续四轮一致，直到被净化。
- **虚弱期间归零**（B 队换上自带处兹不惑的徐庶，种子 1–6）：刘秀被处兹不惑 / 傲睨王侯挂上虚弱后，他的持续伤害跳伤、立即结算、普攻全部 0 点；虚弱到期或被移除后恢复（种子 5：到期后陨石立即结算灼烧 1615、叛逃 2440）。
- **立即结算跟随实际受伤者**：种子 1 里陨石打中许攸与徐庶，同回合两人的灼烧、叛逃都结算（整批一起结算）；种子 5 只对持有持续伤害的徐庶结算。
- 未在网页端构造的场景（由探针与单元测试覆盖）：抵御与虚弱的先后（这组阵容无人带抵御）、带最终减伤时跳伤的逐条增减伤行。
- 实测踩坑：B 队有武将带兵种战法「解烦卫」时全队须同兵种（否则对战被布阵校验拦下，与本版无关）；选将卡片同名武将（周瑜）要用来源标签区分；A、B 两队各有一个同名空位，要点开面板确认是哪一队。

### B.10 第二波：P4 收口测试与 P5 文档（集成分支 `45bf204`）

第二波在第一波合入后启动，两包并行、各自独立工作树（均基于 `0d9ebb9`）。

- **P4 收口测试**（提交 `f6c6bdc`，只含金样与一个测试文件的注释）：
  - 金样重生成：3160 条快照、2 条跳过；键集、跳过清单、版本号与改前完全一致。变化 129 条——`main:xing_yun_bu_yu:A` 50、`main:xing_yun_bu_yu:B` 50、`test:my_strategy_dot` 29，其余 3031 条逐字节一致（主会话独立比对一致）。唯一未变的 `test:my_strategy_dot:30` 实跑核实该局战法一次都没施加。
  - 改前 / 改后对照：改前树 = `git archive 513f12e` + 本机 5 个数据文件。阵容 = 19 个去重战法（11 个带持续伤害 + 10 个施加虚弱，去重）× 5 变体（无加成 / 双方都带 / 抵御 + 规避必失败 + 最终减伤 / 施加者第 2 回合虚弱 + 抵御 + 最终减伤 / 施加者第 3 回合获得会心与奇谋）× 30 种子，另为神火计加「谋略引信」变体 30 局，共 2880 局 × 2 树，0 局异常。
    - 逐字节一致 267 局：全部满足「改前无持续伤害结算且无虚弱归零」（0 违规），其中 69 局发生过抵御消耗——没有虚弱的对局即便带抵御 / 规避也逐字节一致。
    - 变化 2613 局全部归因：(a) 持续伤害跳伤 / 立即结算数值 1179；(b) 虚弱归零 1421（归零时点提前、抵御层保留 1345 + 带失手概率的虚弱掷点位置前移 76）；(c) 随机流连锁 13（全部是五兵之烈 0.3 虚弱掷点位置前移造成的「同值不同序」）。无未解释对局。
    - 掷点轨迹：2613 局的首个分歧掷点在改前树都是被移除的每跳浮动 `randint(86, 96)`。
    - 施加后获得会心 / 奇谋的 570 局：改后每组跳伤值唯一 570 / 570（改前 249 局同组多值）。
    - 覆盖：10 个施加虚弱的主库战法全部覆盖。魅惑的虚弱只有 1 回合且施加在目标行动之后，相关 19 局逐字节一致是正确行为；五兵之烈要持有者武器种类为长兵才带虚弱。
  - 虎嗔 v479 测试：三处注释按新口径更正（本用例两层虎嗔早于灼烧施加，新旧结果相同），去掉文档字符串后语法树逐字一致，用例名与断言未动。
  - 锦帆军 10 个签名变更全部源于叛逃（主会话任务描述里写成灼烧，子代理核实更正）。
- **P5 文档**（提交 `26a14e2` → `eaa2101` → `19c3807`）：首轮文档包后主会话逐句复核，打回 5 处（进阶增减伤与一般增减伤并列、第 17 步冻结公式加括号、维护注意事项原则 22 改为来源归属判定、cheatsheet 压缩并留余量、执行方式改「分两波并行」）；复核 `eaa2101` 时发现第 17 步的括号把保底关进了乘法（引擎实际是 `ceil(普通池输出 × 进阶 + 保底)`），`状态说明.md` 同一句也把保底说成了乘数，再打回两句，`19c3807` 通过。
  - AI 导入提示词：cheatsheet 较集成分支基线净减 156 字符；三个查询实测 69,808 / 71,701 / 65,365，词表拼接场景最紧 71,812（距 72,000 上限余 188）；`tests.test_ai_pipeline` 49 例通过。
- **集成验证**（`45bf204` = 基线 + 五包）：
  - 集成树全量 `Ran 2863 tests OK (skipped=2)`；`validate_skills.py` 与 `--counts` 全过（198 个测试文件 / 2863 用例）；三对镜像逐字节一致；本版没有前端文件改动。
  - Gemini 保护区：协作日志 16 行、README 5 行含保护区关键词的行全部整行保留；阅读指南有 2 行随滚动更新变动，含关键词的句段逐字保留；`WEB_UI_PLAN.md` 与 `styles.css` 零改动。
  - 干净检出对照：`git archive 45bf204` 到新空目录（1159 个文件，根 README 符号链接用 `battle_arena/README.md` 顶替）。不带本机数据文件时 `Ran 2844 tests FAILED (failures=10, errors=54, skipped=6)`；对基线 `513f12e` 做同样的干净检出，失败集合 62 条逐条相同——是既有现象（直接读真实数据目录的用例缺 `general_data.json` 等文件），本版零回归。把本机 5 个数据文件只读复制进去后 `Ran 2863 tests FAILED (failures=2, skipped=5)`，剩两条（`test_make_zip_writes_version_json`、`test_version_endpoint_has_release_fields`）都是归档目录没有 `.git`、读不到版本信息，在 git 工作树上通过。
  - 主树快进后全量 `Ran 2863 tests OK (skipped=2)`，校验与镜像同上。

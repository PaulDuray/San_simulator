---
name: sanzhan-skill-maker
description: 三国志战略版对战模拟器（F:\game\san simulator）的战法制作助手。只要用户要新增 / 创建 / 修改 / 排查一个战法（主动、突击、被动、指挥、兵种、阵法），或贴出一段战法描述要求实装 / 入库 / 制作，或要改 data/skills.json、skill_config.json、给战法补测试，或说某个战法"效果不对 / 没触发 / 数值不符 / 和描述不一致"，就用本 skill——即使用户没说"战法"二字。它用逐句拆解表、按需读指南章节、参数必问、校验与冒烟脚本、测试模板和收尾清单，避免通读项目导致上下文暴涨、漏掉规则而做出与期望不符的战法。
when_to_use: 用户给出战法描述要实装、要改现有战法的效果、或要排查某个战法的行为时。只做武将请走 Guide/自定义武将和战法教程/CUSTOM_GENERALS.md。
---

# 三战战法制作助手

把"做战法"从"通读项目然后凭感觉写"变成一条可核对的流水线：**逐句拆解 → 只读命中的指南章节 →
参数必问 → 写数据 → 机械校验 → 测试与冒烟 → 收尾同步**。每一步的产出都要能让用户一眼核对。

为什么要这样：`CUSTOM_SKILLS.md` 约 3000 行 / 182 KB、`项目阅读指南.md` 约 1550 行 / 332 KB、
`skills.json` 约 8900 行、`config.py` 约 7000 行——通读会撑爆上下文，而注意力被摊薄后最容易出错的恰恰是
后来补的规则（v4.55–v4.74 的改动大多是在修"写了不生效 / 语义判错"）。所以本 skill 的原则是：
**指南只按节读，字段名查速查表，机械的事交给脚本，拿不准的一律问用户。**

## 命令约定

所有命令在 `F:\game\san simulator\battle_arena\` 下执行（Git Bash 写法；PowerShell 把 `../` 换成 `..\`）：

```bash
PY=.venv/Scripts/python.exe -X utf8          # 裸 python 是存根（报 9009），必须用虚拟环境的解释器
SK=../.agents/skills/sanzhan-skill-maker
$PY $SK/scripts/guide_section.py  outline skills          # 指南大纲（带行号）
$PY $SK/scripts/guide_section.py  show skills 4.4.1       # 只打印某一节
$PY $SK/scripts/guide_section.py  entry <skill_id>        # 单个战法条目原文 + config 条目 + 引用它的测试
$PY $SK/scripts/validate_skills.py [--counts]             # 全库校验；--counts 另核对文档里的数字
$PY $SK/scripts/smoke_skill.py --lineup <阵容.json> --seeds 40 [--grep 关键词]
```

## 不要通读

不要整份读 `CUSTOM_SKILLS.md`、`项目阅读指南.md`、`skills.json`、`config.py`，也不要"先把项目看一遍再动手"。
需要什么就用上面的命令取什么：指南按节、战法按条目、字段名查 `references/cheatsheet.md`、源码先 `grep -n` 定位再读几十行。

## 固定事实（不要重新探索）

- 数据：`data/skills.json`（`skill_library` + `special_states`，主库）、`data/test_skills.json`（测试库）、
  `data/skill_config.json`（介绍与标签）。数量以 `validate_skills.py --counts` 为准（2027-01-01 v5.41：三战 139 / 测试 34 / 覆盖 173）。
  条目格式见 `references/cheatsheet.md` §1。
- 测试：`.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests`；基线 `Ran [第二步] tests`（v5.41 合入后终值：[第二步] 通过、2 跳过），
  无既有失败（v5.00 时代记录的 2 个失败 `test_gang_yi` / `test_cast_count_and_threshold` 早已随框架修复清零）。
  框架改动导致既有测试失效时按 `references/testing.md` §8 处理（修正期望值或删测试，不进基线）。
- 用户规则：中文交流；描述文案逐字照抄；**缩放 a/b/c 等参数没有默认值，严禁编造**；不提交 git；
  网页实测只用 ZCode 内置浏览器；测试不读写用户的真实配置（要固定起点就复制一份数据）。
- 推进方式（用户 2026-12-02 确认）：拆解表和待确认项列出来后，有待确认项就一次问完、答完直接做；
  **只有当某条原文需要新的框架机制（新键 / 新动作 / 改引擎）时，才先给方案等确认。**

## 工作流

### 第 1 步 拆解——每个原文片段落到一行

把描述按句读和语义切成原子条目，填进表里。任何一格拿不准都标 ❓，不要自己补全。

```
| # | 原文 | 时机 / 事件 | 主体 → 目标 | 数值 / 概率 | 持续 / 叠加 | 框架写法 | ❓ | 测试 |
|---|---|---|---|---|---|---|---|---|
| 1 | 每回合有80%概率（受武力影响） | 每回合 | 自己 | 0.8 × (武力+a)/b，上限 ❓ | — | 触发器 chance + chance_scaling | a/b/c；"每回合"=携带者行动开始 还是 战斗回合开始 | test_1_chance |
| 2 | 对敌军全体造成兵刃伤害（伤害率116%） | 同上 | 自己 → 敌军全体 | 1.16 | — | damage WEAPON 1.16 → FIXED_ALL_ENEMIES（受武力影响只强调类型） | — | test_2_aoe |
```

填表时对照 `references/rules.md`：每个"受X影响"标出属于 R1 表的哪一行；每个"时 / 后 / 每"译成具体事件；
"我军 / 友军 / 群体 / 单体"译成具体目标名（速查 §4）。

### 第 2 步 按需读指南——只读命中的章节

按下面的路由表执行 `show skills <锚点>`，并把速查表（`references/cheatsheet.md`）读一遍（约 200 行，替代指南 §2–§6）。
想参考同类战法：`grep -n '"state_id": "weakness"' data/skills.json` 之类找到 ID，再 `entry <id>`。
范例对照看 `references/examples.md`。

| 描述里出现 | 读这些（`show skills …`） | 必查 |
|---|---|---|
| 伤害 / 攻击 / 兵刃 / 谋略 / 猛攻 / 斩杀 / 无属性 | 4.4.1、4.1、4.3 | R1：类型默认属性只强调不缩放；`damage_type` |
| "受 X 影响"（任何数值） | 4.4.1、4.4、5.1.2 | 伤害率 vs 概率 / 增减伤规则**相反**；a/b/c 必问；"受 a 和 b 影响"问相加 / 相乘 |
| "受 … 差影响" | 4.4 | `*_DIFFERENCE` |
| "受已损失兵力 / 累计 … 影响" | 4.1（表行）、5.5 | `coefficient_bonus` |
| 指挥 / 被动 / 兵种 / 阵法 / "战斗中" | 2.1、7.4、7.3（兵种 7.2、阵法 7.1） | 顶层 `actions` 不自动执行；战前效果走 `PRE_BATTLE_SKILL`；指挥受伪报压制 |
| 准备 / "一回合准备" / 两段 | 7.6、7.7 | 官方描述判别口诀 |
| 突击 / "普通攻击之后" | 7.8 | 缺省目标 = 普攻目标；全体写 `FIXED_ALL_ENEMIES`；猛攻默认兵刃 |
| 主动战法 | 7.5 | `activation_chance`、`target` |
| 每回合 / 回合开始 / 第 N 回合 / 回合结束 | 5.4.2、6.4（事件表）、5.4.1；拿不准阶段顺序再读 `show round-phases` | R6：`ACTION_START_SKILLS` vs `ROUND_START`；回合范围写 `conditions` |
| 造成伤害时 / 受到伤害时 / 造成治疗时 | 6.4（主体缺省自己） | R5：这些事件必须显式写 `subject_side` / `actor_side` |
| 我军随机单体 / 群体（N 人）/ 兵力最低 / 属性最高 | 3、6.3 | 目标名；`CHOOSE_N_*` + `target_count`；区间只被 `damage` 与 `group` 接受 |
| 施加 … 状态 / 持续 N 回合 / 可叠加 / 可刷新 | 5.1、5.1.3、6.2.1；需要时 `show states` / `show states-detail` | R9 重施规则；`stack_mode`；`removable` 推导；R18：原生与动作写法已统一（v4.81），可叠加 / 多候选 / 逐目标条件直接写，要同目标才用 `group` |
| "有 X% 概率" | 5.1.2 | 三兄弟键；0 / 1 不掷骰 |
| 为主将时 / 副将时 / 若 … 则 | 6.3.1 | `conditional` + `owner_position` + `overrides` + `retarget: true` |
| "或" / 随机获得其中之一 | 6.3.5、6.2.1 | `state_ids` + `apply_type: random`（原生 `apply_states` 与 `state` 动作都可） |
| 转移 / 偷取 | 6.3.3 | `transfer` 只负责转出 |
| 驱散 / 净化 / 免疫 / 移除 | 5.5、6.3.4、5.2.4 | `removable` 与等级限制 |
| 立即发动 / 直接发动 | 6.3（`force_cast` 行） | 跳过发动率 / 准备 / 冷却 |
| 倒戈 / 攻心 / 会心 / 奇谋 / 连击 / 规避 / 抵御 / 先攻 / 反击 | 5.2 | `state_id` 与参数 |
| 持续伤害 / 灼烧 / 水攻 / 中毒 / 沙暴 / 溃逃 / 叛逃 | 5.4 | 必写 `continuous_damage_coefficient` |
| 伪报 / 计穷 / 缴械 / 震慑 / 威慑 / 混乱 / 挑拨 | 5.2.5、`show states` | 控制类不可叠加不可刷新 |
| 造成伤害提高 / 受到伤害降低 / 最终增减伤 / 免疫某类伤害 | 5.2.4、5.2.6 | 增减伤 `state_id`、`rate` 方向、结算顺序 |
| 出现库里没有的状态名（如"破绽""军令"） | 5.2.3 | 只有描述出现自定义状态名才允许新增 `special_states` |
| 字段名拿不准 | `references/cheatsheet.md`；`find skills <关键词> --text` | 不要猜键名——顶层写错键不会报错 |

> 修改路由表时同步 `references/routing.json`（AI 导入按它取章节）。

### 第 3 步 问用户——把 ❓ 一次问完

把拆解表里所有 ❓ 列成问题，一次问完（`AskUserQuestion`，最多 4 题一组；能给出推荐缺省的写上推荐项）。
常问的：缩放属性与 a/b/c；状态持续时间；可否叠加 / 刷新；"受 a 和 b 影响"的相加 / 相乘；
"每回合"是携带者行动开始还是战斗回合开始；目标歧义（"随机单体"是否含自己）；描述没给数值的封顶。

为什么必须问：历史上"该缩放没缩放""a/b/c 凭感觉填"造成的返工最多，而且这类错误测试全过、只有对照描述才发现不了。

答完后直接进入第 4 步。例外：某条原文现有框架表达不了（需要新键 / 新动作 / 改引擎）→ 停下，给出方案等确认。

### 第 4 步 写数据

1. `data/skills.json`：在 `skill_library` 末尾追加条目（`grep -n '"special_states"' data/skills.json` 定位；
   缩进照抄相邻条目，用 `entry <相邻 id>` 看格式）。顶层只放 `cheatsheet.md` §1 列出的战斗字段；
   **notes / influence_notes 只允许写「未实现 / 近似尚未获用户同意 / 待确认未闭环」记录**
   （v5.26 用户规定：校准推导、口径记录、版本历史、已同意的近似一律不写——
   影响因子是三战黑盒，落在数据里很奇怪；未实现部分同时写进
   `Guide/暂未实现部分/三战官方战法暂未实现机制.md`）。
2. `data/skill_config.json`：同 ID 条目——`description` 逐字照抄、`tags` 恰好 8 键（每个是不重复的字符串数组）、
   来源字段；自创战法加 `"library_group": "custom"`、`"source_title": "自定义"`。
3. 用锚点 `Edit` 插入，不要整文件重写；含嵌套引号的 Python 一律写成 `.py` 文件再执行。
4. `validate_skills.py` 必须全绿。它查的是解析器不查的东西：条目顶层未知键、主库里的元数据键、
   `skill_config` 覆盖与标签、重复 JSON 键。

### 第 5 步 测试与冒烟

1. 复制 `assets/test_template.py` 为 `tests/test_<skill_id>.py`，按 `references/testing.md` 写：
   每条原子条目 ≥ 1 个断言、入库形状断言、负向用例。陷阱清单在 testing.md §6，写之前先看。
2. 跑单文件；再跑全量并对比基线（当前基线全绿、0 失败；出现失败必须是可解释的既有失败，不得引入新失败）。
3. 冒烟：写一个阵容 JSON（与网页"对战"请求同格式），`smoke_skill.py --seeds 40`，把统计逐条对照拆解表——
   触发次数是否与时机吻合、伤害 / 治疗是否落在量级内、目标是否对。`--grep <战法名>` 可摘出战报行核对细节。
4. 需要网页实测（涉及武将携带、布阵页表现）时用 ZCode 内置浏览器，不带 `--open`。

### 第 6 步 收尾与汇报

按 `references/finish.md`：文档同步表逐项过（`--counts` 自检、两份镜像逐字节相同、暂未实现清单、
项目阅读指南版本表加行、记忆），然后按汇报格式输出：拆解表 → 实装摘要 → 测试结果 → 冒烟统计 → 文档同步 → 待确认 / 假设。

## 排查模式："效果不对 / 没触发 / 数值不符"

1. `entry <id>` 取条目，`validate_skills.py` 看有没有结构性问题（未知键、解析失败）。
2. 用 `skill_config.json` 里的 `description` 重新拆解（第 1 步的表），**不要**以现有数据反推口径。
3. 逐条对照，输出差异表：`原文 | 现有数据 | 实测（smoke 统计 / 测试）| 差异与原因`。
4. 差异属于规则误判 → 修数据并补一个能拦住它的测试；属于框架缺口 → 先给方案。
5. 修完走第 5、6 步。汇报时把差异表原样给用户。

## 十条硬规则（详见 `references/rules.md`）

1. "受武力 / 智力影响"的兵刃 / 谋略伤害只强调类型，**不配** `scaling`；受其他属性、属性差影响才缩放。概率、增减伤、状态幅度则相反：写了"受影响"就**必须**配缩放键。
2. 缩放 a/b/c 没有默认值，**问用户**。
3. 键名对应：概率 `chance_scaling`、状态生效 `effect_chance_scaling`、幅度 `rate_scaling`、伤害率 `scaling`；顶层伤害用 `type`，`actions` 里用 `damage_type`；简写状态是 `apply_states`。**原生写法（`apply_states` / `effects` / `damages` / `recovery` / `prepare_effects`）与动作写法已统一**（v4.81）——叠加、多候选、逐目标条件、治疗率公式、按累计量加成直接写原生字段即可；要"同目标"才写 `group`（R18）。
4. `min_round` / `max_round` / `round_step` 写在 `conditions` 里。同一战法不同回合 / 时机的重复效果**一律合并成触发条件块**（不写重复条目）；分支只差参数一律「顶层 `actions` 模板 + `branches` + `overrides`」；非主将不缩放 = 模板 `scaling` 写 `c:0`、主将分支 override `c:1`（R19，姜维义胆雄心范式）。
5. `DAMAGE_*`、`UNIT_HEALED`、行动类事件不套用"主体缺省自己"——必须显式写 `subject_side` / `actor_side`。
6. "每回合"默认 `ACTION_START_SKILLS`；只有写了"战斗回合"才用 `ROUND_START`。
7. `conditional` 分支动作自选目标必须 `retarget: true`。
8. 突击不写 `target` = 打普攻目标；`event` 数组可混装任意时机（v4.76），但各时机按各自规则解释（主体缺省、`TRIGGER_TARGET`）；触发上限按触发器计数——同一效果有多个时机入口时写成**一条**数组触发器，上限才合计。
9. 控制类状态已持有（含失效中）再施加无效；`max_stacks` 必须与 `stack_mode` 同写。
10. 条目顶层未知键被静默忽略（状态 / 治疗条目内部的未知键会报错）——改完数据必跑 `validate_skills.py`。

## 维护本 skill

- 指南的章节或规则变了：`guide_section.py outline skills` 重新定位锚点，同步本文件的路由表、`rules.md`、`cheatsheet.md`。
- 框架加了键 / 事件 / 动作：同步 `validate_skills.py` 的 `KNOWN_TOP_KEYS`、`ACTION_TYPES` 与 `cheatsheet.md`
  （`validate_skills.py --list keys|events|targets|trigger-keys|state-names` 可随时重取权威清单）。
- 文档计数位置变了：更新 `finish.md` 的表和 `validate_skills.py` 的 `check_counts`。
- 做完一个战法后，如果发现流程里少了某条检查，把它补进这里——用"为什么"而不是更多的 MUST。

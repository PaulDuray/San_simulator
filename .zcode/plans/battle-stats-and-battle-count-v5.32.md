# v5.32：战报弹窗「统计/详情」切换 + 布阵页「对战次数」与平均统计（五路并行）

日期：2026-12-25。计划经用户批准（ExitPlanMode，两轮修订：①对战次数框支持直接输入数值；②拆成可同时进行的部分、等量子代理同时执行、子代理 GLM-5.3 思考最高）。
**版本号更正**：批准时写作 v5.29；执行前发现 v5.29–v5.31 已被其他会话占用（c095f11 / 7b250fc / cab56b9），本功能定为 **v5.32**。

## Context

用户需求：
1. 结果弹窗标题「战报详情」→「战报」，标题旁加横向「统计/详情」切换按钮（样式仿「分页/连续」胶囊），标题+按钮整体居中；「统计」=武将统计表（武将头像、普攻杀敌、战法杀敌、救援、损失、伤兵；横屏/竖屏样式参考官方战报截图），「详情」=现有战报正文。
2. 布阵页删种子框下的「A 队尚未选择武将」提示，加「对战次数」框（上层标签、下层输入框、右侧箭头展开下拉 10/20/50/100）；**输入框支持直接输入任意数值**，下拉只是快捷值；多次对战后切换按钮变三态「平均统计/终局统计/终局详情」。

**用户裁决（原话确认）**：对战次数默认 1；默认视图=单场「详情」、多次「平均统计」；统计表侧栏「A 队 / B 队」；多次对战在统计表上方显示一行胜负场数，单场不显示。

**执行方式（用户指定）**：拆成可同时进行的部分、等量子代理同时执行。按**文件归属**拆成五路（互不重叠、无需合并），主会话只做监控、集成复核与收尾。
- 子代理定义 `C:\Users\Administrator\.zcode\agents\glm-5.3-max.md` 已建（model=GLM-5.3、thoughtLevel=max），但定义只在会话启动时加载——**本会话不识别，回退内置 `general-purpose`**（其实际模型主会话无法核实；如需严格 GLM-5.3 须新开会话）。

**默认口径（已随计划批准）**：
- 次数校验：正整数即可直接用；留空按 1；仅保留 10000 的防误输入上限（超出 toast「对战次数必须是 1–10000 的整数。」）。
- 普攻杀敌=`normal_attack_damage`；战法杀敌=该武将非普攻伤害（含战法、持续伤害、反击、铁索传递）；救援=该武将战法造成的治疗总量；损失=初始兵力−终局剩余兵力；伤兵=终局时刻伤兵池（阵亡为 0）。
- 平均统计=各场总和÷场数，四舍五入到整数；第 i 场种子=基础种子+i（与 CLI `simulate_batch` 一致）。
- 多次对战由前端循环发 N 次单场请求（按钮显示「推演中 i/N」），不做后端批量接口、不做中止按钮。
- **不做 `stats_only` / `simulate(render=)`**（偏离批准计划：实测真实 3v3 单场约 2.0 秒，引擎结算 2.03 秒——战报渲染与统计开销 <1%，跳过渲染无可测收益，徒增接口面）。

## 基线（2026-12-25，HEAD=cab56b9 v5.31）

- 全量 `Ran 1955 tests`，`FAILED (failures=3, skipped=2)`；tests 目录 164 个 .py。
- 3 个既有失败=已提交的用户手调战法数据（cd79204「补充战法数据与武将立绘」）导致的过时断言，与本功能无关，由 E 包适配测试（不动数据）：
  - `test_cao_quan_yu_heng.ShapeTests.test_definition_shape`：操权御衡 `steal.amount` 0.03→0.05；
  - `test_st_bai_zhan_wu_qie.ShapeTests.test_skill_shape`：合并触发器 conditions 补了 `subject_side: SELF`（v5.28 上报的边界，用户已自行修复）；
  - `test_st_wei_guan.ScalingTests.test_anchor_points`：持节镇西 scaling `a` −124.168→216。
- 实测耗时（皇马枪 vs 梦桃园，seed 1/2/3）：full 2.04s、engine 2.03s，均值渲染开销 0.00s。100 场 ≈ 3.5 分钟（PC）。

## 现状事实（2026-12-25 调研，行号执行时复核）

- 前端 `battle_arena/battle_arena/web/`（app.js 9210 行、styles.css 7285 行；classic script，innerHTML 全量重绘）。
- 结果弹窗 `renderResultModal()`（app.js:5965-5982），`<h2>战报详情</h2>` 仅此一处；正文 `renderReportSection()`（5853-5880）；弹窗点击处理 6858-6881；`renderResultSummary()`/`summarySkillTypeLabel`/`summarySkillSlotLabel`（5984-6047）是死代码。
- 布阵页 `renderCenter()`（1694-1716）：对战按钮、`.seed-field`、「战报」重开按钮、`.center-status`（就绪显「双方就绪」/未选将显 reason）。`battleReadiness()`（1981-2000）的 reason 另被按钮副标题与开战 toast 使用，保留。
- 浮层菜单模式：state 标志 + `data-action` + 绝对定位菜单 + `handleViewClick` 点空白关闭（6059-6070）。`runBattle()`（3586-3653）一请求一场；`handleViewInput`（6412）；`invalidateResultIfStale()`（1629）；`portraitHtml()`（1794-1804）。
- 后端 `summarize()`（report.py:1074-1299）：`stats.units[id]` 有 `max_troops/final_troops/damage_dealt/normal_attack_damage/normal_attack_recovery(恒 0)/skills{id:{damage,recovery}}`，无伤兵；伤兵池 `UnitRuntime.wounded_troops`（unit.py:43）战后不清。`run_web_battle()`（web_data.py:1107-1128）。
- 单位编号=队标+上阵序号（A1/A2…），按 `selectedSlots(team)` 顺序对位；头像 `slot.general.image`。
- 契约测试 `tests/test_web_data.py:377-407` 硬断言旧标题等；无测试引用 `.center-status`。教程 27 步不引用标题与 `.center-status`。
- 文档：WEB_UI_PLAN §11 最新为 Phase 26 ✅（v5.22），v5.29–v5.31 未入 Phase 表与版本表；`Guide/维护注意事项.md:197` 红线「不要恢复统计摘要…」需改写。

## 接口契约（并行的前提）

**A→B（HTTP）**：`/api/battle` 响应 `result.stats.units[id]` 新增 `skill_damage`、`recovery_dealt`、`wounded_troops`。

**B 内部状态**：`state.resultBatch = null`（单场）或 `{ count, wins: {A, B}, draws, units: { [unitId]: { normal_attack_damage, skill_damage, recovery_dealt, loss, wounded } } }`；`state.resultView ∈ 'avg' | 'last' | 'report'`。

**B→C（标记 ↔ 样式）**：
- 次数框：`div.seed-field.count-field > span.count-label + span.count-input-wrap[data-count-wrap] > input.count-input[data-count-input] + button.count-menu-toggle[.is-open][data-action=toggle-count-menu] + [span.count-menu[.drop-up] > button.count-option[.is-selected][data-action=pick-count] ×4]`
- 弹窗头：`header.result-head.is-unified > div.result-head-center > h2 + button.report-view-toggle[data-action=report-view] > span.report-view-half[.is-active][data-action=report-view]…`；× 位置不变
- 统计表：`div.result-body.is-stats > [p.stats-tally] + table.stats-table`；`thead th`：`th.stats-side-head` + 武将/普攻杀敌/战法杀敌/救援/损失/伤兵；`tbody tr.is-team-a|.is-team-b[.is-team-first]`，每队首行 `th.stats-side[.is-team-a|.is-team-b][rowspan]`（「A 队」/「B 队」），`td.stats-general > div.stats-portrait > (portraitHtml 输出) + span.stats-portrait-name`

## 五个并行任务包

### A 后端统计
文件：`battle_arena/battle_arena/report.py`、新 `tests/test_battle_stats_v532.py`、`tests/test_web_server.py`。
`summarize` 事件循环后（约 1250 行）每单位补三键：`skill_damage = damage_dealt - normal_attack_damage`；`recovery_dealt = normal_attack_recovery + Σ skills[].recovery`；`wounded_troops = int(context.units[unit_id].wounded_troops or 0)`。其余键与 `render_summary` 文本不变。
测试：`test_battle_stats_v532.py`（迷你内联配置 + `simulate`）——`skill_damage` 等式、DOT 计入 `skill_damage`（与无 DOT 对照）、`recovery_dealt == Σ recovery`、`wounded_troops` 等于战后 `battle.context.units[id].wounded_troops`（受伤 >0、满血与阵亡 =0）；`WebServerTests` 追加一例（三新键在响应中且自洽）。

### B 前端逻辑
文件：`battle_arena/battle_arena/web/app.js`、`tests/test_web_data.py`。**不碰 styles.css。**
1. `state` 新增 `battleCount: '1'`、`openCountMenu: false`、`battleProgress: null`、`resultBatch: null`、`resultView: 'report'`。
2. `renderCenter()`：删 `.center-status` 块；种子框后按契约加次数框（容器用 div 不用 label；`▾` 箭头按钮 `aria-label="展开对战次数选项"` + `aria-expanded`；选项 10/20/50/100，与当前值相同的加 `.is-selected`；`dropUp`=上一帧 `[data-count-wrap]` 底边距窗口底 <130px）。
3. `handleViewInput`：`[data-count-input]` → `state.battleCount = target.value`（键入即存、不重绘）。`handleViewClick`：`toggle-count-menu`、`pick-count`；点空白关闭列表加 `openCountMenu`。
4. `runBattle()`：校验次数（留空按 1；非 1–10000 整数 → toast 返回）；`state.battleProgress = { done: 0, total: n }`；循环 i=0..n-1：`seed = 基础种子 + i`；每场成功后累计 `sums` 与 `wins/draws`、`done = i+1`、`render()`（按钮主文案 n>1 显示 `推演中 ${done}/${n}`，n=1 仍「推演中…」）；任一场失败走现有 catch（丢弃已累计）。结束：`state.result`=最后一场、`resultSeed`=最后一场种子、`resultBatch = n>1 ? {…} : null`、`resultView = n>1 ? 'avg' : 'report'`、`battleProgress = null`。
5. `invalidateResultIfStale()` 同时清 `resultBatch`；守护刷新快照存取带上 `battleCount`。
6. 结果弹窗：`reportViewOptions()`（有 `resultBatch` → 平均统计/终局统计/终局详情，否则 统计/详情）；`normalizeResultView()` 把不在选项内的视图回落 `report`；`renderResultModal()`：`aria-label="战报"`、`.result-head-center`（`<h2>战报</h2>` + 胶囊；胶囊按钮 `data-view`=当前视图的下一个，每半 `data-view`=该半视图），正文 `report` → `renderReportSection(result)`，`avg`/`last` → `.result-body.is-stats`；两处注释改「战报弹窗只能通过右上角 × 关闭…」。`handleModalClick` 加 `report-view`（点非当前半切到该半、点当前半或胶囊留白轮到下一个；切到 `report` 后 `focusReportPage(state.reportPage)`）。`renderBattleStats(view)`：`last` 取 `state.result.stats.units`、`avg` 取 `resultBatch.units` ÷ count 四舍五入；行序=各队上阵序；`resultBatch` 存在时表上方 `p.stats-tally`「共 N 场：A 队胜 x、B 队胜 y、平局 z」。删除三个死函数。
7. `test_web_data.py`：改写 `test_unified_report_and_fixed_settings_controls`（`<h2>战报</h2>`、注释新文案、切片结束标记改 `function reportViewOptions`，保留四条否定断言）；新增 JS 契约断言。**不加 CSS 断言**。

### C 前端样式
文件：`battle_arena/battle_arena/web/styles.css`。**不碰 app.js。** 新规则全部追加在**文件末尾** v5.32 区块（媒体查询写在基础规则之后）：`.result-head-center`、`.report-view-toggle`/`.report-view-half`/`.is-active`（照 `.report-toggle` 胶囊配色，横向不竖排）；`.result-body.is-stats`（`flex:1 1 auto; min-height:0; overflow:auto`）；`.stats-tally`、`.stats-table`（`table-layout:fixed`、等宽数字）、表头浅米金纸底深字、数据行半透明深底细金线、`.stats-side` 蓝红渐变竖排、`tr.is-team-first` 上方 2px 金线、`.stats-portrait` 45×60（内部 `.portrait` 撑满、`object-fit:cover; object-position:center top`）、`.stats-portrait-name`；次数框 `.count-input-wrap`/`.count-input`（右内边距留箭头、居中、隐藏原生微调钮；覆盖横屏规则 `.center-column .seed-field input` 的特异度与顺序）/`.count-menu-toggle`/`.count-menu`/`.drop-up`/`.count-option`；竖屏与横屏矮窗两档媒体查询。删除 `.center-status`/`.status-dot` 规则（788-808、5501-5505）。

### D 文档同步
文件：`Guide/对战网页设计计划/WEB_UI_PLAN.md`、`Guide/维护注意事项.md`、`Guide/手机app设计说明/手机端说明.md`、`Guide/项目阅读指南/项目阅读指南.md`、`battle_arena/README.md`（根 README 是符号链接）、`AI协作日志.md`。版本 v5.32、Phase 27 ✅；测试计数写「待回填」。

### E 既有失败适配（用户手调数据）
文件：`tests/test_cao_quan_yu_heng.py`、`tests/test_st_bai_zhan_wu_qie.py`、`tests/test_st_wei_guan.py`。只适配测试到已提交数据，不动 `data/`。

## 执行流程（主会话）

0. 准备（已完成）：计划文件；子代理定义；基线全量；耗时实测。
1. 同时启动 A/B/C/D/E（各自：不跑全量只跑定向测试、不做 git 写操作、不动 `data/` 与 `samples/`）。
2. 集成复核：逐包 diff；类名对账；`node --check`；全量；内置浏览器清单。问题 `SendMessage` 打回对应子代理。
3. 回填文档计数 → commit `feat: v5.32 …` → `u-<短SHA12>` 带注释标签双推。

## 验证

- 全量（基线 1955 + 新用例，3 个既有失败由 E 修平）；`node --check battle_arena/web/app.js`。
- 内置浏览器（`python -m battle_arena web` 不带 `--open`；只用 ZCode 内置浏览器）8 项：①次数框默认 1、直接输入 7 开打 7 场、10000 可用、0/1.5/10001 toast、下拉四项与点空白关闭；②竖屏 390×844 中间区布局；③单场：标题组居中（偏差 ≤2px）、默认详情、统计表逐格一致、× 与重开；④次数 10：进度、三态默认平均统计、场数行、平均表复算、终局统计/详情；⑤换将失效；⑥360×640 与 844×390 不溢出；⑦教程两步；⑧用户数据 md5 不变。

## 实施陷阱

- styles.css 文末区块的基础规则会盖掉前部同优先级 `@media`——新规则放文件尾，媒体查询写在基础规则之后。
- 内置浏览器：rAF 内 `scrollIntoView` 不生效，连续模式定位用同步 scrollTop（现有 `focusReportPage`）；`.result-body` 必须有 `flex: 1 1 auto` 才能滚动。
- 长驻网页验证服务是旧进程——改完后端必须重启再实测。
- 脚本里写 Windows 路径 `\v532` 会变成垂直制表符——用原始字符串或正斜杠；提交前扫描文档无 `\x0b`。
- app.js 大块模板字符串替换后必跑 `node --check`。
- `state` 是 classic script 顶层变量但不在 `window` 上；页面内点击用 `evaluate(() => el.click())`。

## 风险与回滚

- B、C 并行靠类名契约对齐：集成时先做对账再进浏览器。
- 多场次耗时：单场约 2 秒（PC），100 场约 3.5 分钟，手机更慢；有进度显示。
- 纯增量改动、无引擎/随机流/数据文件变化：出问题 `git revert` 单提交即可。

## 完成定义

五包闸门通过；全量绿；内置浏览器 8 项通过；文档同步且计数回填；commit + `u-` 标签双推；`team_data.json`、`samples/`、`test for balance/` 等用户本地文件不入库。

## 执行记录

- 2026-12-25 计划批准（首轮被退回：用户要求「多次对战框要支持直接输入数值」+「拆成可同时进行的部分、召唤等量子代理同时执行，子代理用 5.3、思考度开最高」；修订版获批）。
- 2026-12-25 步骤 0：版本号更正为 v5.32（v5.29–v5.31 已被占用）；基线 `Ran 1955`，3 个既有失败（用户手调数据，归 E 包）；耗时实测渲染开销 <1% → 去掉 `stats_only`；子代理定义本会话不识别 → 回退 `general-purpose`。

### 暂停点（2026-12-25，用户要求暂停止任务、腾内存）与恢复方式

- **已完成**：步骤 0 全部（本计划文件、基线全量、耗时实测；脚本 `%TEMP%\zcode-v529\timing.py`）。子代理定义 `C:\Users\Administrator\.zcode\agents\glm-5.3-max.md` 已建且**现已被会话识别**——Agent 类型 `glm-5.3-max`（GLM-5.3、思考最高）可直接用（另有 `5-3-flash`）。
- **未开始**：步骤 1 的五个子代理**尚未启动**；当前无后台进程、无网页服务在跑，工作区除本计划文件与本会话前的 plan 文件外无本版改动。
- **恢复**：读本文件 → **同一条消息**并行启动 A/B/C/D/E（类型 `glm-5.3-max`）→ 集成复核（类名对账 → `node --check` → 全量 → 内置浏览器 8 项）→ 回填文档计数 → 提交双推。

### 子代理任务包细则（恢复时直接取用）

**公共约束（每个 prompt 都写）**：仓库根 `F:\game\san simulator`，代码在 `battle_arena\battle_arena\`（前端在 `web\`，两层同名目录）；解释器 `F:\game\san simulator\battle_arena\.venv\Scripts\python.exe -X utf8`（在 `battle_arena` 目录下跑 `-m unittest`；裸 `python` 不可用）；版本号 v5.32；只改本包列出的文件（五路同时进行，越界即冲突）；不做任何 git 写操作；不动 `battle_arena/data/`、`battle_arena/samples/`、`test for balance/`；不跑全量、只跑本包定向测试（全量由主会话集成后跑）；基线 `Ran 1955` 的 3 个既有失败归 E 包、与他包无关。

- **A 后端**（`report.py`、新 `tests/test_battle_stats_v532.py`、`tests/test_web_server.py`）：`summarize` 事件循环后（约 1250 行 `for unit in units.values(): teams[…]["final_troops"] += …` 处）每单位补三键并注释口径；先 grep `summarize` 输出的其他消费点确认加键无副作用。测试照 `tests/test_report_details.py` 的 NormalAttackStats 写法（内联 `skill_library` + `parse_config` + `simulate`）：①全体单位 `skill_damage == damage_dealt - normal_attack_damage`；②带灼烧类 DOT 的攻方其 DOT 伤害计入 `skill_damage`（对照无 DOT）；③带吸血/治疗类战法时 `recovery_dealt == Σ skills[].recovery` 且 >0；④每单位 `wounded_troops == battle.context.units[id].wounded_troops`（受伤未阵亡 >0、满血 =0、阵亡 =0）；⑤`WebServerTests` 加一例：`/api/battle` 响应各单位含三键、非负整数、自洽。闸门：`-m unittest tests.test_battle_stats_v532 tests.test_web_server` 绿。
- **B 前端逻辑**（`web\app.js`、`tests\test_web_data.py`，不碰 styles.css）：按上文 B 包 1–7 条实现，标记严格照「B→C 契约」；`dropUp` 在重绘前用上一帧 `[data-count-wrap]` 的 rect 计算；`toggle-count-menu`/`pick-count` 处理放在 `handleViewClick` 现有 `reopen-report`/`run-battle` 分支附近；点空白关闭列表（约 6062 行）加 `openCountMenu`。测试：改写 `test_unified_report_and_fixed_settings_controls`（`<h2>战报</h2>`、注释「战报弹窗只能通过右上角」、切片结束标记 `function reportViewOptions`，保留四条否定断言）+ 新增一个 JS 契约测试方法。闸门：`node --check battle_arena/web/app.js`；`tests.test_web_data` 中其改写/新增用例绿。
- **C 前端样式**（`web\styles.css`，不碰 app.js）：按上文 C 包与「B→C 契约」写；参考 `.report-toggle`（4802-4835）、`.result-head.is-unified`（6764-6786）、`.result-body.is-report`（6787-6792）、`.center-column` 竖屏 grid（5510-5531）、横屏 `.center-column .seed-field input`（5484-5494）。**自检**：在 `C:\Users\Administrator\AppData\Local\Temp\zcode-v532\preview\` 写临时 HTML（`<link>` 仓库 styles.css，按契约放假数据标记与外层 `.modal-backdrop > .result-panel.is-unified-report`、`.center-column` 壳），只用 ZCode 内置浏览器（skill `browser-use:control-browser`）打开，在 1280×720 / 390×844 / 360×640 / 844×390 量 computed style 与溢出；禁用系统浏览器与 `--open`。闸门：花括号配平、文件尾为 v5.32 区块、diff 仅 styles.css。
- **D 文档**（六文件）：锚点——WEB_UI_PLAN §4.6（约 202 行「`{队} 队尚未选择武将`」）、§7/§7.2（290-296）、§8、§9.2（约 487）/§9.3（约 508）、§10.2（约 551）、§11 表末行 Phase 26（588 行）后加 `| Phase 27 ✅ | 战报「统计/详情」切换 + 对战次数与平均统计（v5.32） | … |`（文件头第 3 行状态行不动）；维护注意事项 :197 红线改写并补两条注意事项（次数框必须支持直接输入数值；多次对战由前端循环单场请求实现）；手机端说明「统一战报显示」段 + 竖屏中间区排布；阅读指南第 5 行核对行最前插 v5.32 段、文件表 `report.py`/`web/app.js`/`web/styles.css` 三行（本版未动 runner.py、web_data.py）、版本表在 v5.28 行（约 1583 行）上方插 v5.32 行并注明「v5.29–v5.31 行未入本表」、§9 测试说明表加 `test_battle_stats_v532.py` 行、文件树按字母序插入该文件；§9 标题计数与 README 计数行（约 432、955）**不动**（主会话回填）；README 结果弹窗功能描述改写 + 补两条功能；AI协作日志在「## 日志（新的在最上）」下、2026-12-23 条目之上新增 `### 2026-12-25 · ZCode（主会话监控复核 + 五个 GLM-5.3 子代理并行实施） · v5.32 …`。功能事实取自本文件 Context/口径（**不含 stats_only**；可写「实测真实 3v3 单场约 2 秒、战报渲染开销 <1%」）；凡计数/全量结果/浏览器结论写「待回填」。闸门：Guide/ 与 README 无「战报详情」残留；六文件无 `\x0b`；表格列对齐。
- **E 既有失败适配**（`tests\test_cao_quan_yu_heng.py`、`tests\test_st_bai_zhan_wu_qie.py`、`tests\test_st_wei_guan.py`）：先 `git show cd79204 -- battle_arena/data/skills.json`（只读）看用户三处改动；只把断言适配到已提交数据、保持测试意图，不重建、不改数据：①操权御衡 `steal.amount` 0.03→0.05；②百战无怯合并触发器 conditions 现为 `{owner_position: NOT_COMMANDER, subject_side: SELF}`——形状断言更新，文件头 docstring 中「待用户裁决」的 (c)（任何单位受伤都消费）已被用户修复，可加断言「他人受伤不消费层」，(d)（DOT 跳伤是否消费，未写 damage_types）仍留注待裁决；③持节镇西 scaling a=216——读出 b 等现值，`test_anchor_points` 改为锁定已提交数值并注明用户手调（原锚点推导不再适用），不得反推用户意图。闸门：三个测试模块绿。
- 2026-12-25 **恢复执行**：仓库状态与暂停前一致（HEAD cab56b9，基线有效）；步骤 1 的五个子代理 A/B/C/D/E（类型 `glm-5.3-max`）已在同一条消息同时启动，等待完成通知后进入集成复核。
- 2026-12-25 B（前端逻辑）完成并复核通过：首轮发现统计表队伍类名输出成大写 `is-team-A/B`（契约与样式为小写），打回修正为 `is-team-a/b` 并加防回退断言；`node --check` 通过、`tests.test_web_data` 55 用例全绿。
- 2026-12-25 E（既有失败适配）完成：三模块 27 用例全绿。**E 核实并更正了背景事实**：①操权御衡五处手调在 cab56b9（v5.31）而非 cd79204；②百战无怯的 `subject_side: "SELF"` 加在**开局铺层触发器**（PRE_BATTLE_SKILL，恒真无效果）上，合并消费触发器仍只有 `owner_position`——v5.28 上报的边界 (c)「任何单位受伤都消费典韦的层」**仍未解决**，`damage_types` 也未补（DOT 仍消费）；两项继续待用户裁决，测试只识别不断言；③持节镇西仅武力/统率两条 scaling 改为 a=b（216/210），谋略条仍是 v5.11 旧校准——疑漏改，待用户确认。本文件此前「(c) 已被用户修复」的表述作废。
- 2026-12-25 A（后端统计）完成并复核通过：`report.py::summarize`（约 1250-1267 行）每单位补 `skill_damage / recovery_dealt / wounded_troops` 三键（纯加键；消费点核查无严格键集合校验）；新 `tests/test_battle_stats_v532.py` 15 用例 + `WebServerTests.test_battle_stats_fields` 1 用例，闸门 67 用例全绿。**A 的实证更正**：技能施加的 DOT 其 tick 的 DAMAGE_DEALT 带 `source_skill_id`（trigger_system.py:358 回填），会记入施加战法条目——调研时「DOT 不进任何战法条目」的说法有误；`skill_damage = damage_dealt − normal_attack_damage` 的口径不受影响。
- 2026-12-25 D（文档）完成并复核通过：六份文档同步（WEB_UI_PLAN §4/§7/§7.2/§8/§9/§10.2 + Phase 27、维护注意事项 :197 红线改写 + 两条新注意事项、手机端说明、项目阅读指南核对行/文件表/§9 测试表/版本表/附录 A、battle_arena/README、AI协作日志）；计数与实测结论留「待回填」。
- 2026-12-25 集成复核：标记 ↔ 样式类名对账通过（`count-label`、`stats-general` 沿用父级规则属正常）；`node --check` 通过；全量首跑 `Ran 1972 tests OK (skipped=2)`（= 1955 + 15 A 新用例 + 1 test_web_server + 1 test_web_data）；tests 目录 165 个 .py。
- 2026-12-25 内置浏览器实测（服务 8123，不带 `--open`）通过项：①次数框默认 1、紧跟种子框同宽、无 `.center-status`、未就绪原因仍在按钮副标题；下拉 10/20/50/100、选 20 填入收起、点空白收起；直接输入 7 即存，0/1.5/10001/−3 均 toast 且不开战。②竖屏 390×844、360×640 中间区排布正常、下拉在视口内。③单场：标题「战报」、默认详情、标题组居中偏差 0、统计表 6 行与 `state.result.stats.units` 逐格一致、伤兵列非零、× 关闭后「战报」重开保持视图、Esc 与点蒙版不关闭。④10 场：进度「推演中 i/10」、三态默认平均统计、场数行、平均表 = 总和 ÷ 10 四舍五入、终局统计 = 最后一场、最后一场种子 = 基础 + 9；直接输入 7 → 7 场。⑤换阵后结果与累计数据一并失效。⑥三视口表格不溢出。
- 2026-12-25 实测打回两处：**(a) B**——教程「关闭战报」步在战报弹出前提前跳步（既有缺陷：该步 check 是裸 `!state.reportOpen`，重阵容 1.3s 跳步而战报 2.4s 才开）→ 加闩锁 `tutorialReportSeen`（先等战报真正打开并重渲染气泡锚定 ×，再等关闭；`tutorialStop`/`tutorialGoTo` 兜底重置），文案「战报已打开」→「战报打开后」一字修正；`tests.test_web_data` 加防回退断言，55 例全绿。**(b) C**——武将名 10px 且截断（「SP皇…」）→ 改为名字排在头像右侧、下拉箭头换内联 SVG 三角。
- 2026-12-25 **C 中断**：22:41 触发 GLM-5.3 的 5 小时用量上限（23:48 重置），停在四视口视觉自检之前；代码改动已落地（括号配平 1433/1433）。用户切到计划模式要求「继续任务」→ 收尾计划获批 → 23:50 续派 C（自检）与 B（文案），并行完成。
- 2026-12-26 C 自检返回（未再改样式）后的主会话复核：横屏 1280×720、844×390 良好；**竖屏两档打回**——表头实际折成「普攻杀 / 敌」（3+1 而非 2+2）、360 宽下名字折成「SP马 / 超」。改法：竖屏改回「头像在上、名字在下」但列宽留足（名字完整）、表头保持单行；横屏保持并排并把头像名字组居中；横屏矮窗档显式复位竖屏档属性（两档在 640×400 等窗口重叠）。C 报告的「点开菜单页面自动滚动」经实测证伪（滚动位置不变，是其测试脚本自身造成）。
- 2026-12-26 主会话复验（C 改竖屏期间并行做）：教程闩锁时序正确（点击对战 0.4s 进入「关闭战报」、战报 2.5s 打开、该步未提前跳走、× 高亮、关闭后推进）；10 场批量回归抽查一致（场数行、30 格平均值逐格复算、最后一场种子 4251 = 4242 + 9）。**待前台复验**：我的标签页在后台（定时器被浏览器节流）时教程检查步出现了连跳两步（7→9），需在前台重跑确认——该现象源于既有的「轮询 400ms + 延时 350ms」在节流下重复触发，非 v5.32 引入。
- 2026-12-26 前台复验：教程流程时序正确（点击对战 0.4s 进入「关闭战报」并停住 → 2.6s 战报打开、× 高亮 → 关闭后 0.45s 推进到「查看战报」并停住；轮询采样间隔中位数 47ms 未被节流）。后台标签页节流下的连跳两步确认为测试环境假象；既有写法在定时器被节流时有重复触发的可能（如需加固：条件成立后立即 `clearInterval` 并固定目标步索引），本次未改、已向用户说明。
- 2026-12-26 C 三修完成并复核：竖屏头像在上、名字在下（32×42 / 11px 居中）、武将列 58px、表头 11px + 字距 0 单行；横屏矮窗档显式复位竖屏档属性；删除 ≤380px 特窄档；横屏 `.stats-portrait` 整组居中。主会话六视口（1280×720 / 390×844 / 375×667 / 360×640 / 640×400 / 844×390）独立量测全部达标：表头单行、六名全名单行完整、数字不换行（360 宽 5 位数字两侧余量约 10px）、无横向溢出、标题组中心偏差 ≤0.01px、胶囊与 × 在 360 宽间隙 2.4px；次数框箭头横竖屏截图确认清晰。
- 2026-12-26 全量终跑 `Ran 1972 tests OK (skipped=2)`（第一遍 1 个联网用例因瞬时 DNS 解析失败报错，网络恢复后单独重跑与全量重跑均通过）；`node --check` 通过；styles.css 7619 行、花括号 1435/1435；用户数据 md5 八个文件与实测前一致。
- 2026-12-26 文档回填完成（AI协作日志、阅读指南核对行 / §9 / 版本行 / 测试表、README 计数、WEB_UI_PLAN Phase 27 与箭头、头像排布描述）；残留扫描干净；随后提交 `feat: v5.32` 并打 `u-` 标签双推。

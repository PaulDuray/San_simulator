# 战报页分页/连续 + 详/简切换 + 回合快捷按钮 v4.89

## 1. 三个需求（用户 2026-12-06）

1. **分页/连续**（显示框右侧竖向切换按钮）：分页 = 按战前准备、第 1…8 回合分页；页内滑到底
   继续下滑 → 切下一页。连续 = 与现状大致相同，但回合间加明显分割线与适当空白，放大
   「xx回合开始/结束」字样。
2. **回合快捷按钮**：显示框下方、与「返回布阵」同行新增「准、一、二…八」，点击跳对应回合；
   最多显示到 `result.rounds_completed`。
3. **详/简**（右侧竖向切换按钮，位于分页/连续下方）：详 = 现状；简 = 简略战报（聚合规则见 §5，
   用户给了 9 类示例文案）。

三开关正交（分页×详简 = 四种组合）。

## 2. 现状调研

- 前端 `web/app.js` `renderResultModal()`（L3995-4045）：逐行战报 tab = `<pre class=
  "report-text">${esc(result.report_text)}</pre>` 纯文本；footer `.result-foot`（flex-end）只有
  返回按钮；样式 `styles.css` L2111-2131 / L3523。
- 数据流：`runner.simulate` → `render_report` → `result.report_text`（纯文本行）；`/api/battle`
  原样返回。
- 切分锚点已验证（真实阵容 1411 行）：回合头 `—— 第 N 回合 ——`；战前段 = 文件头到
  `战斗开始，最大回合数 N。` 行前；战斗结束行归最后一页尾。
- 战法块头两种形态：`X 发动了【Y】`（被动/指挥/兵种/阵法 activation note）与
  `X 发动【Y】，目标：…，施加状态 …`（主动/突击 format_cast，L861-893）。
- 简版所需的聚合信息在事件 payload 里齐备：`attribute_changes`（before/after/delta）、
  `immune_state`、转移（雁行阵 STATE_REMOVED+MOVE）、v4.88 治疗转移行、TROOPS_RECOVERED
  的 actual_recovery 等。

## 3. 方案总览

- **后端**：新文件 `battle_arena/report_simple.py`——`render_report_simple(context, records)
  -> str` 事件流聚合成简版文本（同样输出 `—— 第 N 回合 ——` 锚点行，与详版共用前端切分）；
  `runner.SimulateResult` 加 `report_text_simple` 字段；`web_server` `/api/battle` 返回多加一键。
  `report_text` 字段与其余消费者（CLI / 测试 / 冒烟脚本）不动。
- **前端**：`renderResultModal` report tab 重构 + `styles.css` 新样式；`state` 新增
  `reportLayout`（'continuous' 缺省 = 现状）/ `reportDetail`（'full' 缺省）/ `reportPage`。

## 4. 前端改动明细（需求 1 + 2）

### 4.1 布局

- report tab 主体改 flex 行：左侧滚动显示框（`report-text`，flex:1）+ 右侧窄按钮列
  （宽约 30px）：上组「分页/连续」两态竖排、下组「详/简」两态竖排（用户指定位置）。
- `result-foot` 改 `justify-content: space-between`：左侧回合快捷按钮组
  （`准 一 二 … 八`，小按钮，`max = result.rounds_completed`，当前页高亮），右侧返回按钮。

### 4.2 切分函数（纯 JS，详简两版文本通用）

`splitReportPages(text) -> { pages: [{key, label, lines}], }`：
- 页 0「战前准备」：开头到 `战斗开始，` 行前（含 `[阶段] 战前准备`）；
- 页 N「第 N 回合」：`—— 第 N 回合 ——` 行起到下一回合头前（`战斗结束：` 行归最后页尾）；
- label：准 / 一 / 二 …（`一二三四五六七八` 映射）。

### 4.3 分页模式

- 只渲染当前页行；顶部按钮 `准…` 点击 → setPage + scrollTop(0)。
- 触底续滑翻页：`wheel`/`touchmove` 监听——已触底（`scrollHeight - scrollTop - clientHeight
  < 2`）后再收到一次向下滚动才翻页（标志位 `bottomArmed`，触底时置位、翻页后复位并滚顶），
  防止惯性误触；末页不再翻。拟定点①：顶部继续上滑对称翻上一页（默认做）。

### 4.4 连续模式

- 整文渲染；回合头行与「第 N 回合结束（剩余兵力…）」行加 `report-round-head` /
  `report-round-tail` class：上下 margin、渐变分割线（border-top + 渐变伪元素）、字号放大
  （14px→15.5px）、金色/加粗。
- 拟定点②：连续模式下点回合按钮 = 平滑滚动定位到该回合头行（分页模式 = 直接切页）。

### 4.5 详/简

- 切换读取 `result.report_text_simple`（缺省回退详版）；切简后重跑切分（两版都带回合锚点）。
- 两个切换组状态存 `state`，弹窗重开保持（会话级，不落 localStorage——拟定点③）。

## 5. 简版渲染器（需求 3，`report_simple.py`）

### 5.1 块结构

- 块头 = 主动/突击施放（scheduler.records → `{actor} 发动【{skill}】`）与被动/指挥/兵种/阵法
  activation note（`{actor} 发动了【{skill}】`）。
- 块内 = 块头行之后到下一块头 / 回合头 / 下一单位行动之间的事件。
- 无块头散事件（普攻、到期、兵力归零、回合头、战斗结束）独立处理。

### 5.2 聚合规则（用户示例逐条映射）

| # | 用户示例 | 规则 |
|---|---|---|
| 1 | 兵种适性 | `SP马超 以枪兵出战（适性 S），全属性提升20%：武力390.8、统率214.4、速度240.7、智力97.4`——倍率 = (after−before)/before（取武力；四维同率写「全属性提升X%」，不同率逐属性列），只显示变化后值 |
| 2 | 解烦卫 | 块头行 + 块内属性修饰按（目标组×属性×量）合并：`SP马超、SP皇甫嵩、许攸 的速度提升36点`（同量并列目标；不同量各起一行） |
| 3 | 先登死士 | 块头行 + `刘宏、SP貂蝉、SP卢植 获得状态【免疫】（遇袭）`——immune_state 列表映射中文（遇袭/计穷/缴械/…沿用状态说明映射，缺失回退英文） |
| 4 | 傲睨王侯 | 同 3 无明细：`… 获得状态【破绽】` |
| 5 | 国之桢干 | 块头行 + 多类效果各自聚合各一行：`刘宏、SP貂蝉、SP卢植 的统率提升71.8点` + `刘宏、SP貂蝉、SP卢植 获得状态【倒戈】、【攻心】、【受到伤害降低】`（同目标组状态合并顿号连接） |
| 6 | 普攻 | 两行并一行：`SP皇甫嵩 对 刘宏 发动普通攻击，造成 183 点兵力伤害（剩余 9817）` |
| 7 | 破绽移除 | STATE_REMOVED 与其 EFFECTIVENESS 属性行合并：`刘宏 的状态【破绽】被移除，刘宏 的全属性下降4.6%：武力20.5、统率181.8、智力224.2、速度79.2`——percent 同率四维 → 「全属性{上升/下降}X%」+ 变化后值；flat 按属性列点数 |
| 8 | 雁行阵转移 | 块头行 + `刘宏 的全属性下降被转移至 SP皇甫嵩` + 双侧属性行（回复/下降，同 7 格式） |
| 9 | 移花接木 | 施放行按（状态组合×目标组）分组：`SP貂蝉 发动【移花接木】，对 刘宏、SP貂蝉、SP卢植、SP马超、许攸、SP皇甫嵩 施加状态 受到治疗提升、治疗转移 ，对 SP马超、许攸、SP皇甫嵩 施加状态 治疗转移` |
| 10 | 勠力同心 | 同块同目标的多次治疗/属性提升分别累计：`SP貂蝉 为 刘宏 回复 xxx 兵力且 刘宏 统率提升 xx 点`（两类都有才用「且」连接；只有一类只写该类；多目标各一行）；v4.88 转移治疗行同样计入对应块聚合 |

### 5.3 通则与回退

- 伤害：拟定点④——战法/反击/追击伤害按（块×目标）累计 `{施法者} 对 {目标} 造成 {总} 点
  兵力伤害`（多目标各一行）；普攻固定 6 式。
- 简版隐藏行清单（拟定点⑤）：`[阶段] …`、`X 开始行动`、`X 行动结束`、行动顺序行、
  `战斗开始，最大回合数 N。`（其信息并入页结构）；到期行保留原样（`X 的状态【Y】到期`）；
  兵力归零/战斗结束行保留。
- **回退兜底**：聚合器未识别的事件行按详版原样输出（简版不丢信息，宁多勿漏）。
- 回合头锚点行 `—— 第 N 回合 ——` 与回合结束行保留（前端分页与放大样式依赖）。

## 6. 测试

- 后端单测 `tests/test_report_simple.py`：§5.2 十条逐字断言（探针阵容复刻用户例：解烦卫
  枪兵队 / 先登 / 傲睨 / 国之桢干 / 普攻 / 破绽移除 / 雁行阵 / 移花接木 / 勠力同心聚合含
  「且」与多次累计）；未识别事件回退断言；回合锚点行存在断言。
- 回归：全量（基线 1386 / 4 个既有失败）；parity 不涉及（渲染层零参与）。
- 前端实测（ZCode 内置浏览器，按记忆要点）：四组合切换、回合按钮上限 =
  rounds_completed（构造提前结束的战斗验证只显示到「五」）、触底续滑翻页与防误触、
  连续模式分割线/放大字号、切 tab / 重开弹窗状态保持。

## 7. 收尾

阅读指南 v4.89 版本行 + 计数；README 用例数；暂未实现清单（简版聚合的近似/回退范围留档）；
计划执行记录；记忆；不提交 git。

## 8. 风险

- 简版聚合复杂度最高（十个规则 + 兜底）——回退原行策略保证正确性优先；
- 触底翻页误触（惯性滚动）——armed 标志位两次滚动确认；
- result-body 与 report-text 双层滚动的滚动容器归属需理清（分页滚动绑在 report-text 上）。

## 9. 执行记录（2026-12-06）

**后端**：`report_simple.py`（~520 行）按计划实现；实现中发现并修正：
①percent 率直读 `runtime_params.amount`（delta/before 反推有舍入抖动，扶危定倾 4.5%/4.6% 拆行）；
②percent 跨事件按目标合并（每属性独立 APPLIED → 同目标同率组一行）；③状态施加同目标同名去重
（傲睨王侯 5 层破绽重复）；④状态转移的真实形状 = TRANSFERRED（自带转出方恢复 changes）+ APPLIED
（接收方 changes）交替 ×四维、无 REMOVED——按连续对窗口合并；接收方是**绝对量搬家**（速度基数不同
率不一致）→ 逐属性点数描述、转移行不带率（`{owner} 的全属性下降被转移至 {receiver}`）；
⑤STATE_REMOVED 的 source_skill 是**原施加战法**而非移除者（合并条件=同来源同 owner 连续）；
⑥STATE_REFRESHED 加入隐藏清单（低信息行）。

**前端**：`renderResultModal` report tab 重构（`report-wrap` flex 行 + 右侧 `report-toolbar` 两组
竖排 `writing-mode: vertical-rl` 切换）；`splitReportPages` 按锚点行切页（返回按钮同行
`report-page-jump`）；触底/顶续滑两次滚动确认（armed 标志）；`bindReportScroll` 挂 wheel+touch。

**IAB 坑（重要）**：①`scrollIntoView` 在 rAF 回调里**不生效**（同步调用有效）→ 连续模式定位改同步
几何计算 `el.scrollTop += target.getBoundingClientRect().top - el.getBoundingClientRect().top`；
②`result-body` 缺 `flex: 1` 时内容把容器撑爆（滚动失效、触底判定恒真碰巧能翻页）→ 补
`.result-body.is-report { display:flex; flex:1 1 auto; }` + `.report-text { min-height:0 }`；
③evaluate 内长 setTimeout/rAF 等待会通道超时（实际已执行）——断言拆到下一个独立 evaluate。

**验证**：单测 7/7（`test_report_simple.py`）；全量 1393：1389 通过 + 4 个既有失败不变；内置浏览器
实测六项：详简切换（简 750 行 vs 详 1437 行、聚合行逐类确认）、分页（战前页 19 行、点一→R1 89 行、
高亮）、触底翻页（armed→翻页→滚顶）、连续定位（点四 → headNearTop=0）、按钮上限（1 回合战只显示
准/一）、截图视觉确认（竖排按钮/跳条/金色回合头分割线）。后端零引擎改动、parity 不涉及。

**文档**：阅读指南 v4.89 行 + 精简树 report_simple.py + 测试表 + 计数 115/1393、README 1393、
暂未实现清单（简版近似范围留档）、本节、记忆。未提交 git。

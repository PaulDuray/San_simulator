# 手机端四项修复：状态栏适配重做 + 教程气泡样式 + 教程卡步 + 竖屏详情页（v5.01）

> 2026-12-13 用户手机实测 v5.00 APK 后的四项反馈（已批准执行）。

## Context

①状态栏适配没生效（顶部仍与状态栏混淆），小白条适配要"读取手机信息，有显示才适配"；②教程文字提示太大、文字框底部不透明——缩小、改透明底+虚线框、竖屏再额外缩小；③教程第 4 步「武将框说明」用户实际去换了战法但教程不推进（后续步骤因此未验证）；④竖屏武将详情页无立绘，改上半立绘 + 下半页签内容（详情/装备/加点/列传），参考 `图片\竖屏武将详情页参考.jpg`（上部约 48% 沉浸立绘区、下部深色内容区顶部横排页签）。

**根因（调研结论）**：
- ① v5.00 把 `setOnApplyWindowInsetsListener` 挂在 WebView 本身（MainActivity.kt:169-177，已废弃 `systemWindowInsetTop`）。Android 15 强制 edge-to-edge 下挂在 WebView 上的监听拿不到真实 insets（恒 0），挂 decorView 才行（Ionic 社区同案例）。
- ④ styles.css:3692-3697 `@media (max-width: 900px)` 里 `.detail-portrait-col { display: none }`——竖屏手机宽度必命中。
- ③ 第 4 步纯 `'next'` 说明步，引擎里 check 轮询与「下一步」按钮互斥渲染（app.js:5761-5763）。

## 改动 1：状态栏 + 小白条适配重做（MainActivity.kt）

删 setupWebView 里挂在 WebView 上的旧监听，新增 `applySystemBarInsets(webView)`：
- **API ≥ 30**：`window.setDecorFitsSystemWindows(false)`（30~34 主动 opt-in，与 35+ 强制一致）+ 监听挂 `window.decorView`，`insets.getInsets(WindowInsets.Type.systemBars() or displayCutout())` 四边 padding 设到 WebView，返回 `WindowInsets.CONSUMED`；`decorView.post { requestApplyInsets() }` 保险重分发。小白条自动动态适配（systemBars 含 navigationBars：显示有值/隐藏为 0/三键较大）。displayCutout 防刘海。
- **API < 30**：系统默认已 fit，只设 `statusBarColor` 深铜 + 清 `SYSTEM_UI_FLAG_LIGHT_STATUS_BAR`。
- 两分支：`window.setBackgroundDrawable(ColorDrawable(深铜))` + 状态栏/导航栏图标浅色化（30+ 走 insetsController.setSystemBarsAppearance）——现 Light 主题默认深色图标在深底上看不见。
- 全 framework API 不引 androidx。**MainActivity 变更必须重建 APK**。

## 改动 2：教程气泡样式（styles.css + app.js）

- `.tutorial-bubble`：width 280→240px、padding 14→10px、背景半透明深底 `rgba(24,15,8,.5)`、金色虚线边框 `1px dashed #e2a558`、投影减弱；文字色系改浅（h3 15→13px、text 13→12px）。
- 文件尾新增竖屏 media：气泡 200px、h3 12px、text 11px、step-no 10px。
- `tutorialBubbleStyle`（app.js 5796-5808）按 `isPortraitMode()` 选参数（半宽 100/120、右界 innerWidth-212/252、上下偏移 160/170），替换 280px 硬编码。

## 改动 3：教程第 4 步混合等待（app.js）

- `renderTutorialStep`：渲染「下一步」按钮条件改 `waitMode === 'next' || step.wait.allowNext`（check 轮询分支不变，两路都汇 `tutorialGoTo`）。
- check 分支挂轮询前调 `step.wait.reset?.()`（重进步骤重建快照）。
- 新增 `makeSlotChangeCheck()` 工厂：闭包快照 A/B 全槽位 `uid/troopType/troops/carried/inherentSkillUid`，任一变化（换兵种/调兵力/换战法/换自带）即 true。
- 第 4 步改 `wait: { ...makeSlotChangeCheck(), allowNext: true }`，文案追加「完成其中任意一项操作后会自动继续，也可以直接点『下一步』跳过练习。」
- 其余说明步不动。

## 改动 4：竖屏详情页「上立绘下内容」（styles.css 文件尾，零 JS/DOM）

文件尾新增竖屏 media（断点 `(orientation: portrait), (max-width: 699px)`；晚于 3692 的 ≤900px 块 → 覆盖 display:none）：
- `.general-detail-layout`：单列 grid，`grid-template-rows: minmax(0,46%) minmax(44px,auto) minmax(0,1fr)`，`grid-row: 1/2/3` 显式指派（DOM 顺序 panel 在 rail 前）。
- `.detail-portrait-col`：恢复显示、右边框改下边框、grid-row:1；内部 portrait/徽章/典动/名字星环全 absolute 自适应。
- `.detail-tab-rail`：grid-row:2，横排（`writing-mode: horizontal-tb`、`flex-direction:row`、页签 flex:1 等宽、padding 8px 0）。
- `.detail-tab-panel`：grid-row:3，收紧 padding（overflow:auto 已有）。
- `.general-detail-panel`：94vh、backdrop padding 6px。
- `.modal-head` 压缩 + 半透明渐变浮在立绘上方（eyebrow 隐藏、标题缩小、关闭按钮保留——教程第 20 步 target）；`.skin-flag-buttons` 与关闭按钮重叠则下移避让（实测调）。
- 教程 13/14/18/19 步 target 在新布局下自然命中，步骤表不改。

## 文件清单

- `android/app/src/main/java/com/sanarena/app/MainActivity.kt`
- `battle_arena/battle_arena/web/app.js`
- `battle_arena/battle_arena/web/styles.css`

## 验证

1. IAB DevTools 竖屏 414×896：详情页上下布局对照参考图、四页签切换、立绘/典动/进阶可见、关闭无重叠；教程 25 步全流程（重点第 4 步两路径）；气泡样式竖屏/横屏截图；横屏 1200×800 回归。
2. 全量回归（基线 1522 = 1518+2跳+2既有失败）+ `validate_skills.py --counts`。
3. `build_apk.ps1` 重建 APK（MainActivity 变更必须重打包；首发 zip 同步新前端）→ 用户手机覆盖安装验收。

## 文档同步

APK_SHELL.md（状态栏适配节重写）、WEB_UI_PLAN.md（Phase 19 修订）、本计划执行记录、记忆 v5.01。

## 执行记录

2026-12-13 执行完毕。

1. **状态栏/小白条（MainActivity.kt）**：删旧 WebView 监听，新增
   `applySystemBarInsets(view)`——API ≥ 30：`setDecorFitsSystemWindows(false)`
   + **decorView** 挂监听（WebView 上恒 0 是根因）`getInsets(Type.systemBars()
   or displayCutout())` 四边 padding + `WindowInsets.CONSUMED` +
   `requestApplyInsets()`；API < 30 只染 statusBarColor；两分支窗口背景
   `#14110D`（网页顶栏同色系）+ insetsController 浅色图标（清
   APPEARANCE_LIGHT_STATUS_BARS/NAVIGATION_BARS）。
2. **气泡样式**：`.tutorial-bubble` 240px/10px padding/`rgba(24,15,8,.5)`
   半透明底/`1px dashed #e2a558`/文字浅色系；文件尾竖屏块 200px + 字号再缩；
   `tutorialBubbleStyle` 按 `isPortraitMode()` 分参数（半宽 100/120、高度估值
   150/168）。实测 computed：竖屏 200px / 横屏 240px。
3. **第 4 步混合等待**：`makeSlotChangeCheck()`（快照 uid/troopType/troops/
   carried/inherentSkillUid，惰性建立）+ `wait: {..., allowNext: true}`；
   `renderTutorialStep` 按钮条件改 `waitMode === 'next' || step.wait.allowNext`；
   check 分支挂轮询前调 `step.wait.reset?.()`。文案追加「完成其中任意一项操作后
   会自动继续，也可以直接点『下一步』跳过练习。」
4. **竖屏详情页**：styles.css 文件尾竖屏块——单列三行 grid（46% 立绘 /
   横排页签 / 内容）、`.detail-portrait-col` 恢复显示、页签
   `writing-mode: horizontal-tb` + flex:1 等宽、modal-head absolute 半透明渐变
   浮层、`.skin-flag-buttons { top: 58px }`（初版 46px 与关闭钮重叠 3px，
   实测调整后 9px 间隙）。零 JS/DOM 改动，教程 13/14/18/19 步 target 自然命中。

### 验证

- IAB 竖屏 414×896：**教程 25 步全流程驱动跑通**——第 4 步三情形：实际换战法
  （pick custom:bu_zhan_shi_mou）自动推进 ✓、「上一步」重进停留不误跳（reset）✓、
  「下一步」按钮推进 ✓；气泡样式截图（半透明+虚线+文字清晰）✓；
  竖屏详情页：立绘 386px≈46%、页签横排 4 枚、内容滚动正常、关闭钮与典/动 9px 间隙 ✓；
- 横屏 1200×800 回归：详情页三列 grid（510/510/58）+ 竖排页签不变、气泡 240px ✓；
- 全量 `Ran 1522` = 1518 + 2 跳 + 2 既有失败（test_gang_yi /
  test_cast_count_and_threshold，不变）；`validate_skills.py --counts` 全 OK；
- **APK 重建成功**：82,130,919 字节，签名 CN=San Arena；首发 zip 311 文件、
  v5.01 前端改动全部在包内（makeSlotChangeCheck/allowNext/竖屏气泡参数/
  虚线气泡/竖屏详情块/top 58px 六项全命中）。

### 顺带修（构建脚本）

- `build_apk.ps1` 第 7 行仓库根取上两级（`F:\game`）→ 改一级父目录
  （venv 路径找不到 python 而失败）；
- 该脚本 `Set-Content` 写 `local.properties` 的 sdk.dir 反斜杠在 properties
  里成转义序列（gradle 报「文件名、目录名或卷标语法不正确」）→ 改写正斜杠。

### 文档

APK_SHELL.md（状态栏节重写 + v5.01 修订：详情页/气泡/混合等待）、
WEB_UI_PLAN.md（Phase 20）、阅读指南附录 E（v5.01 行）、本记录、记忆 v5.01。

## 追加轮：v5.02 状态栏三路冗余 + 诊断（2026-12-13 晚）

用户真机（荣耀 500 Pro / **Android 16 (API 36)** / MagicOS 10.0.0.175）实测
v5.01 后反馈状态栏依旧未适配——decorView 挂点在 API 36 上也失败（社区有
API 36 decor 内部变化报告）。本轮不再赌单一分发路径：

1. **三路冗余取值**（`applyInsetsTo` 统一落 padding，幂等覆盖）：
   - 路 1：decorView 监听（保留；返回 insets 不再 CONSUMED，贴近官方示例）；
   - 路 2：content view（WebView，官方文档推荐挂点）也挂监听；
   - 路 3：`onWindowFocusChanged`/`onResume` 从 `decorView.rootWindowInsets`
     补读（不依赖监听分发是否到达）+ onResume 强制 `requestApplyInsets`；
2. **资源兜底**：仅状态栏 top 读 0 时用系统资源 `status_bar_height`
   （导航栏不兜底——关闭小白条时 bottom=0 是真实状态，资源值会多留边）；
3. **诊断**：`AppBridge.getInsetsDebug()` 返回
   {sdk, decorCalls, contentCalls, sbTop/sbBottom(rootWindowInsets 读值),
   resStatus/resNav(资源), padTop/padBottom(当前留白)}；设置页「当前版本」
   卡片下渲染一行小字（无桥/旧 APK 不显示——兼作 APK 新旧确认）；
4. PC 验证：Kotlin 编译过（仅既有无害 deprecation 警告）；node --check；
   IAB 无桥降级（诊断行不显示）+ mock 桥注入（诊断行渲染
   「sdk 36 · 监听 2/2 · 读值 132/24 · 资源 132/48 · 已留白 132/24」）；
5. APK 重建（82,130,919 字节）：dex 含 getInsetsDebug、首发 zip 311 文件
   含诊断行/样式——真机效果与诊断数字待用户回报。
   后端 Python 零改动（全量结果必然同基线 1522，未重跑）。

**真机诊断口径**（用户报数字时的定位表）：
- `sbTop=-1` → rootWindowInsets 整个拿不到（ROM 层分发异常）；
- `sbTop=0` 且 `resStatus>0` → ROM 报 0、资源兜底生效（padTop 应=resStatus）；
- `padTop>0` 但仍重叠 → padding 已设但 WebView 渲染层问题（换 CSS env() 方案）；
- `监听 0/0` → 两路监听都没触发（纯路 3/资源在工作）。

## 追加轮：v5.03 状态栏落点 + 更新模块缺失 + 对比度（2026-12-13 深夜）

用户真机回报诊断数字：`sdk 36 · 监听 2/2 次 · 读值 138/0 · 资源 138/2 · 已留白 138/0`
——**命中定位表第三条**：三路取值全部成功、padding 已设 138，但状态栏与顶栏
仍重叠。结合用户补充截图确认，真因锁定：**Chromium WebView 长期不渲染自身
padding**（v5.00~v5.02 三轮取值路径都没错，落点全错在 WebView 上）。

1. **padding 落点修复**：`applyInsetsTo` 改为设在 `content.parent`
   （android.R.id.content 的 ContentFrameLayout）——`insetsHost()` 取父容器，
   父容器 padding 缩小 WebView 布局边界、留白区露窗口深铜背景；诊断行
   padTop/padBottom 同步改读宿主容器。
2. **版本读取 ModuleNotFoundError 根因**：`battle_arena/app_update.py` 一直
   **untracked（从未 commit）**，make_zip 清单只收 `git ls-files` → 不进首发
   zip → 手机端 `battle_arena.app_update` 缺失（getVersion/在线/本地更新全挂；
   同漏的还有 `data/test_team_config.json` 等 6 个 untracked 文件）。
   - make_zip.py：清单改 `git ls-files` + `git ls-files --others
     --exclude-standard`（tracked + 未忽略 untracked；排除清单加 nul）——
     实测 317 文件，app_update.py/test_team_config.json 均在包；
   - MainActivity：`hasCode()` 改关键文件判定（`__init__.py`+`app_update.py`+
     `web_server.py` 齐全才有效）；缺则**保护性重建**——重建前备份
     general_data.json/.ai_settings.json/data立绘 到 cacheDir，重建后回填
     （zip 已有的同名不覆盖 = 与 app_update 保护清单同语义）。用户覆盖安装
     v5.03 首启即自愈：缺 app_update.py → 重建 → 版本/更新功能恢复 + 前端
     v5.03 + 本地数据无损。
3. **设置页对比度**（用户主诉纸质底白字不可读）：settings-card 内
   `h2`→#4a3620、`.settings-version`→#3d2e18（错误时 `.is-error` 暗红
   #9c352a）、`.settings-hint`→#6b5738——IAB 断言 computed color 生效。

### 验证

- Kotlin 编译通过；make_zip 317 文件（app_update.py/test_team_config.json/
  version.json 命中、无 nul 混入、立绘 95）；IAB 设置页配色断言
  （h2 rgb(74,54,32)/version rgb(61,46,24) on 浅米底）；
- APK 重建，dex/首发 zip 内容验证见文档同步时补充。

## 追加轮：v5.04 Chaquopy dict 转换修复（2026-12-13 深夜二）

用户 v5.03 真机回报：版本错误从 ModuleNotFoundError 变为
`TypeError: Cannot convert dict object to java.util.Map`——保护性重建已生效
（模块找到），下一环暴露：**`PyObject.toJava(Map::class.java)` 不支持
Python dict**（v5.00 起就有的潜伏 bug，此前被模块缺失挡住从未执行到）。
同一转换在在线/本地更新回调（applyUpdateAsync）与原生菜单（runUpdate）共
三处——不修则更新一跑就挂。

修复：新增 `pyDictToJson(py, obj)`（`json.dumps` → `toJava(String)`），
三处统一改为 JSON 字符串 + `org.json.JSONObject` 解析（`optBoolean/opt`）。
顺带 Kotlin 语法坑：`expr as? Full.Type\n?.let{}` 链式写法编译不过
（Incomplete code），须拆显式变量。

真机诊断 `监听 4/4 · 读值 138/0 · 已留白 138/0` 与用户未再报状态栏重叠——
**v5.03 padding 落父容器判定为生效**（待用户最终确认）。

### 教训（状态栏 saga 终章）

- **WebView.setPadding 不渲染**（Chromium 长期行为）——insets 适配的 padding
  必须落 WebView 父容器；这也是 v5.00~v5.02 三轮"取值成功却无效"的唯一原因；
- **make_zip 只收 tracked 的坑**：新文件未 commit 就不进首发 zip，且手机端
  更新入口依赖 app_update 模块本身 → 缺它 = 更新通道全断的死锁；关键文件
  清单判定 + 保护性重建是兜底。

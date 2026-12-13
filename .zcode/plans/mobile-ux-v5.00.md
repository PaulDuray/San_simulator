# 手机端体验改版：状态栏适配 + 设置页 + 竖屏下拉导航 + 新手教程（v5.00）

> 2026-12-13 用户手机实测 APK 后的四项反馈（已批准执行）。两项裁决：教程=关键操作
> 等待式（说明步点「下一步」，操作步等用户真实完成才继续）；设置页本轮只做三样
> （版本号/在线更新/本地更新；apikey 留在 AI 导入页，教程文案按此口径）。

## 1 状态栏适配（MainActivity.kt）

`setupWebView` 给 WebView 设 `setOnApplyWindowInsetsListener`（framework API 24+）：
`setPadding(0, systemWindowInsetTop, 0, systemWindowInsetBottom)`——状态栏与手势条
留白，深铜顶栏成为背景。不引 androidx。

## 2 设置页（新路由 + JS 桥；web_server 零改动）

**MainActivity** `addJavascriptInterface(AppBridge, "SanArenaBridge")`：
- `getVersion(): String`——同步调 `app_update.read_version`，首发返回 `{"source":"initial"}`；
- `updateFromGithub(callback)`——复用 runUpdate 管线，完成/失败
  `evaluateJavascript("window['<cb>'](<json>)")`；
- 本地更新走 **WebChromeClient.onShowFileChooser**：`<input type=file>` 触发 →
  Kotlin 拦截 ACTION_GET_CONTENT(zip) → 复制 cache → `apply_from_zip` →
  `evaluateJavascript("window.__onLocalUpdateResult(...)")`。原生菜单保留兜底。

**前端**：新路由 `settings`（routeFromHash 白名单 + render() 分支 +
renderSettingsPage + 顶栏按钮）。三块：版本信息（桥 getVersion；无桥显示
「网页模式」）；在线更新（busy 防重，回调提示重启生效 + 本地数据保留）；
本地更新（file input，无桥禁用）。

**make_zip.py**：打包时往 zip 根写 `version.json`
（`{source:"initial", applied_at, commit: git rev-parse --short HEAD}`）。

## 3 竖屏顶栏（styles.css 文件尾 + index.html + app.js）

- topbar 加 `.nav-toggle`（「三」圆章，仿 brand-seal）与 `.page-title`；
- 竖屏断点（`(orientation: portrait), (max-width: 699px)`，规则放文件尾）：
  隐藏 `.top-nav`、显示 nav-toggle + page-title（syncRoute 更新中文名）；
- `.nav-drawer` 下拉：五页列表（当前高亮），选中/外部点击/Esc 关闭；
  不进 state 树（classList + 委托）；
- 桌面横屏保持现有顶栏 + 加「设置」按钮。

## 4 竖屏新手教程（关键操作等待式）

**触发**：`loadCatalog` 完成后，竖屏 `matchMedia('(orientation: portrait), (max-width: 699px)')`
且 localStorage `arena_tutorial_dismissed` 未设 → modal kind `tutorial-prompt`：
「是否展示新手教程？」+「不再显示教程」checkbox + 是/否。
**仅点「否」且勾选**才写 localStorage（用户口径：中途跳过/完成都不记忆）。

**引擎**：`#tutorial-root`（z-index 高于 modal）；`TUTORIAL_STEPS` 每步
`{title, text, target, wait}`，wait ∈ `next` / `click-target` / `route:xxx` /
`check`（轮询）。高亮 = box-shadow 挖洞（0 0 0 9999px rgba(0,0,0,.55)）+ 气泡
（序号/标题/正文/上一步/下一步或等待提示/跳过教程）。

### 步骤表（~28 步，文案按用户原文）

| # | 内容 | 等待方式 |
|---|---|---|
| 1 | 欢迎语；默认展示布阵页；空白武将框可以选择武将并上阵 | next |
| 2 | 请点击 A 队主将框 | click-target |
| 3 | 在选将列表中选择 SP马超 | check: A1=sp_ma_chao |
| 4 | 武将框内容说明：兵种按钮可点击更换兵种；兵力条可拉动或改数值调整兵力；点战法框可查看/更改/卸下战法 | next |
| 5 | 请给 B 队主将框选择 SP马超 | check: B1=sp_ma_chao |
| 6 | 点击对战按钮可模拟对战；种子选择器可选不同种子做不同模拟 | next |
| 7 | 请点击对战按钮 | click-target |
| 8 | 战报已打开；请关闭战报界面 | check: !reportOpen |
| 9 | 点击战报按钮可查看刚才的战报；阵容变更后将无法查看原战报 | next |
| 10 | 请点击右上角「三」展开下拉菜单 | click-target |
| 11 | 请在菜单中点击「武将库」 | check: route=generals |
| 12 | 请点击 SP马超武将框查看详情 | check: modal=general-detail(sp_ma_chao) |
| 13 | 点击武将立绘可以更换、添加武将立绘 | next |
| 14 | 立绘底部圆圈可进阶；右上角「典」「动」圆圈激活典藏/动态 | next |
| 15 | 等级框及旁边箭头可调整等级（只能升不能降） | next |
| 16 | 选用兵种模块可更换武将默认兵种 | next |
| 17 | 点击下方携带战法框可更换默认携带战法 | next |
| 18 | 请切换到加点页签 | check: 详情页签=加点 |
| 19 | 在加点页可以给武将加点 | next |
| 20 | 请关闭武将详情页 | check: 无 general-detail |
| 21 | 请继续查看其他页面：点「三」→ 战法库 | check: route=skills |
| 22 | 战法库：点击战法可查看详情；顶栏分类可按分类查看战法 | next |
| 23 | 点「三」→ AI导入 | check: route=ai |
| 24 | AI 导入：需先在本页「设置」里配置 API Key 才能对话 | next |
| 25 | 点「三」→ 设置 | check: route=settings |
| 26 | 设置页：在线更新=从 GitHub 仓库拉取最新代码；本地更新=选择本地 zip 文件更新；更新后重启 APP 生效，本地加点/立绘保留 | next |
| 27 | 教程完成；随时可从「设置」查看版本与更新 | next（结束） |

## 5 文件清单

- `android/app/src/main/java/com/sanarena/app/MainActivity.kt`
- `android/tools/make_zip.py`；`tests/test_app_update.py` 补 version.json 用例
- `battle_arena/battle_arena/web/index.html / app.js / styles.css`

## 6 验证

1. PC 起服务 + 内置浏览器 DevTools 竖屏模拟过四项 + 横屏回归；
2. 全量回归 + `--counts`（后端仅 make_zip 变更）；
3. `build_apk.ps1` 重建 APK（首发 zip 含 version.json）→ 用户手机覆盖安装实测。

## 7 文档同步

APK_SHELL.md、WEB_UI_PLAN.md（Phase 19）、README、阅读指南版本表 v5.00、
计划执行记录、记忆。

## 8 执行记录

2026-12-13 执行完毕。

1. **状态栏适配**：`setupWebView` 加 `setOnApplyWindowInsetsListener`
   （顶 `systemWindowInsetTop` + 底 `systemWindowInsetBottom` 设 padding）。
2. **设置页 + 桥**：MainActivity 加 `AppBridge`（addJavascriptInterface
   "SanArenaBridge"：getVersion / updateFromGithub / updateFromZip）+
   `WebChromeClient.onShowFileChooser`（本地更新 zip 拦截，PICK_ZIP_WEB 分流，
   结果 evaluateJavascript 回调 `__onAppUpdate`/`__onLocalUpdateResult`）；
   `applyUpdateAsync(callbackJs)` 统一管线（null=原生弹窗菜单兜底）。
   前端新路由 `settings` + `renderSettingsPage`（三块，PC 无桥降级
   「网页模式」）；`make_zip.py` 打包写 `version.json`
   （initial + applied_at + git 短 commit）。
3. **竖屏顶栏**：初版做右上「三」按钮，**用户更正为左上「演」圆章**——
   `#brand-seal-node` click 竖屏拦截（preventDefault + 展开下拉），
   横屏保持返回布阵原链接；右侧 `page-title` 当前页名（syncRoute 更新）；
   drawer 左侧展开、当前页高亮。
4. **教程**：25 步（计划表的 27 步整理后 25）；`tutorial-prompt` modal +
   checkbox（仅点「否」且勾选才写 `arena_tutorial_dismissed`）；引擎
   wait ∈ next/click-target/check（400ms 轮询）；高亮 box-shadow 挖洞 +
   气泡（#tutorial-root z-index 200）；教程文案里 apikey 口径 =
   「在 AI 导入页右上角设置里配置」（用户裁决）。
5. **坑**：教程 check 读槽位要用 `slot.general.uid`（槽位结构
   {general, troops, level…}，slot.uid 不存在——首版卡第 3 步实测暴露）；
   气泡会盖住目标导致 Playwright actionability 超时，测试时用页面内
   `el.click()`（记忆里既有惯例）。

### 验证

- IAB DevTools 竖屏 414×896：教程 25 步全流程驱动跑通（含选将 check、
  对战→关战报、演菜单→各页面→设置页完成）；记忆口径三情形实测
  （不勾选否→再弹 ✓；勾选否→不弹且 localStorage=1 ✓）；横屏 1200×800
  顶栏 5 按钮 + 演回布阵原行为 ✓；设置页降级「网页模式」✓；
  「演」入口展开截图视觉确认（左下拉开、当前页高亮）✓；
- `test_app_update` 10 用例（+make_zip version.json）全过；
- 全量 `Ran 1522` = **1518 通过 + 2 跳过 + 2 既有失败**（不变）；
  `validate_skills.py --counts` 全 OK（1522/136）；
- **APK 重建**：82 MB（首发 zip 311 文件 = version.json d22e899 + 新前端），
  待用户手机覆盖安装实测（状态栏/设置页在线更新/演菜单/教程四项验收）。

### 文档

APK_SHELL.md（设置页/演入口/教程节）、WEB_UI_PLAN.md（Phase 19 + 1522）、
README、阅读指南（§9/附录 C 链/附录 E v5.00 行）、SKILL.md/testing.md 基线、
本记录、记忆。

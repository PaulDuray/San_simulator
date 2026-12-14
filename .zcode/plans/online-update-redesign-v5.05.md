# 在线更新模块改版：连通性测试 + 符号/进度条按钮（v5.05）

> 2026-12-14 用户需求。背景：手机在线更新不可用——国内网络等待过长 /
> 切后台再回报 `errno 103 software caused connection abort`；外国网络（VPN）
> 立刻报 `errno 111 connection refused`。

## 需求原文拆解

1. 增加「测试与 GitHub 连通性」按钮；
2. 「检查并更新」按钮点击后变为 **符号 + 进度条** 状态控件：
   - 连接 GitHub 中：符号 = 不断旋转的虚线圆圈；
   - 连接成功：符号 = 打绿色勾的方框，进度条显示更新进度；
   - 连接失败：符号 = 打红色 × 的方框，下方显示报错信息。

## 现状与根因线索

- `app_update.check_github`：`api.github.com` timeout=15s（国内等待过长）；
- `download_github_zip`：timeout=60s + `shutil.copyfileobj` 一次拷贝——
  **无进度回调**；
- 两个网络函数都走 `urllib.request.urlopen` 默认 opener（**会读环境/系统
  代理**——errno 111「立刻 refused」的高嫌疑：代理设置指向未监听端口）；
- errno 103 = 连接被系统中断（切后台限网 + 国内链路不稳）；
- Kotlin `applyUpdateAsync` 只在终态回调一次 JS（无进度通道）；
- 前端 `startAppUpdateFromGithub` 只有 `updating` 布尔 + toast 报错。

## 改动 1：app_update.py（网络层）

1. **统一直连**：`_http_json` / `download_github_zip` / 探测统一用
   `urllib.request.build_opener(urllib.request.ProxyHandler({}))`
   （禁 HTTP 层代理；VPN 的 TUN/全局模式在网络层不受影响，分应用代理也
   不依赖 http_proxy——只有读到失效代理端口才会 refused）；
2. **`probe(url, timeout=4.0)` + `ping_github(timeout=4.0)`**：轻量探测
   `api.github.com`（版本查询端点）与 `codeload.github.com`（下载端点），
   返回 `{"ok": bool, "latency_ms": int, "error": str}`（OSError 带 errno
   语义友好化）；4 秒短超时，给「测试连通性」按钮用；
3. **进度回调**：`download_github_zip(dest, ..., progress=None)`——按 64KB
   块读（替代 copyfileobj），每块后上报；`apply_from_zip` 解压阶段按 zip
   条目数上报；`apply_from_github(code_root, ..., progress=None)` 汇成阶段流：
   `check → download（0-100 按 Content-Length）→ extract（按条目数）→
   apply（换码+回填）`。progress 约定为带 `report(stage: str, done: int,
   total: int)` 方法的对象（Kotlin 传 Java 对象经 Chaquopy 直接调方法；
   Python 测试可传鸭子对象）；总进度由前端按阶段映射（download 占 0-80%，
   extract/apply 占 80-100%）；
4. **超时收紧**：check 15→8s、下载连接 timeout 60→20s（socket 级，慢速
   下载中每次 recv 不会误杀）；
5. **错误友好化**：`_friendly_error(exc)`——errno 103「连接被中断：网络
   不稳定或 APP 切到后台被限网，请保持前台重试」；errno 111「连接被拒绝：
   疑似代理配置问题（已强制直连）」；其余原样透传。中文提示 + 原始 errno
   一起返回。

## 改动 2：MainActivity.kt（桥与进度通道）

1. `AppBridge.testGithub(callback: String)`：Thread 跑 `ping_github` →
   `pyDictToJson` → `evaluateJavascript("window['<cb>'](json)")`；
2. `AppBridge.updateFromGithub(callback: String, progressCallback: String)`：
   新增内部类 `ProgressSink(jsName)`——`fun report(stage: String, done: Int,
   total: Int)`（public，Chaquopy 直接调），内部**节流**（距上次推送
   <300ms 且百分比未变则跳过）+ `webView.post { evaluateJavascript(...) }`
   推 `window['<progressCallback>']({stage, done, total})`；applyUpdateAsync
   的 block 里把 ProgressSink 作为 `callAttr("apply_from_github", codeDir,
   progressObj)` 第三参传入；
3. 终态回调（`__onAppUpdate`）保持现有 payload 结构，失败 message 用
   Python 侧友好化文本。

## 改动 3：前端（app.js + styles.css）

**状态机**（`state.settings` 替换 `updating` 布尔）：
- `githubTest: {phase: idle|running|done, api, codeload, error}`；
- `updateState: {phase: idle|connecting|downloading|applying|success|failed,
  percent, message}`（percent 为总进度 0-100，按阶段映射：download 进度 ×0.8、
  extract/apply 映射到 80-100）。

**在线更新卡 UI**：
- 新增「测试 GitHub 连通性」ghost 小按钮（主按钮上方）：点击 → running →
  结果行显示两端点状态与延迟（`api.github.com 可达（312ms）·
  codeload.github.com 可达（580ms）`）或错误详情；
- 主按钮 idle 态不变（「检查并更新（GitHub）」）；点击后整块变为状态控件：

```
[ 符号 ] [══════════════□□□□□□□□] 阶段文字
```

  - 符号三态：`is-spinning`（旋转虚线圆圈：`border: 2px dashed` + 圆形 +
    `animation: rotate 0.9s linear infinite`）/ `is-ok`（方框 +
    CSS border 画绿色勾）/ `is-fail`（方框 + 红 ×，两条旋转 45° 的短线或
    字符 ✕）；
  - 进度条：`connecting` 阶段不确定动画（斜纹滚动）；`downloading` 起真实
    百分比；`success` 满 100%；
  - 阶段文字：`连接 GitHub…` → `下载更新包 42%` → `应用更新…` →
    `更新完成，请重启 APP（本地数据已保留）`；
  - `failed`：符号红 ×，控件下方 `<p class="update-error">`（暗红、可折行）
    显示 Python 友好化错误（含 errno 原文）；
- 回调挂载：`window.__onGithubTest`、`window.__onAppUpdateProgress`（节流后
  频率 ≤3 次/秒）、现有 `__onAppUpdate`（终态）。

## 文件清单

- `battle_arena/battle_arena/app_update.py`（直连/探测/进度/超时/友好错误）
- `battle_arena/tests/test_app_update.py`（新增用例，见验证）
- `android/app/src/main/java/com/sanarena/app/MainActivity.kt`（testGithub /
  ProgressSink / updateFromGithub 签名）
- `battle_arena/battle_arena/web/app.js`（状态机 + 回调 + 卡片 UI）
- `battle_arena/battle_arena/web/styles.css`（符号三态 / 进度条 / 错误行）

## 验证

1. PC 单测（`test_app_update.py` 新增）：
   - `probe/ping_github`：本地 `http.server`（threading）起假端点，断言
     ok/latency/超时路径（mock urlopen 或本地 server 均可，不碰外网）；
   - `download_github_zip` 进度：本地 server serve 一个 zip，progress 记录
     (done, total) 单调递增、终值 = Content-Length；
   - `_friendly_error`：构造 OSError errno 103/111，断言提示语含关键词；
2. IAB（PC 无真桥）：`evaluate` 注入 mock `SanArenaBridge`（testGithub 与
   updateFromGithub 模拟阶段序列推送 `__onAppUpdateProgress`）驱动 UI 状态机
   全路径（connecting 旋转 → downloading 进度增长 → success 绿勾 100%；
   failed 红 × + 错误行；测试按钮 running/done）+ 截图核对样式；
   无桥降级（网页模式）回归；
3. 全量回归 + `validate_skills.py --counts`（Python 侧仅 app_update 变更，
   预期基线 1522 不变）；
4. `build_apk.ps1` 重建 APK（MainActivity 变更必须重装）→ 用户真机验收：
   国内网络点「测试连通性」看两端点诊断、更新失败时错误文案、外国网络
   重试（直连修复是否消除 errno 111）。

## 文档同步

APK_SHELL.md（设置页/更新流程节重写：连通性测试、进度、直连与错误口径）、
手机端说明.md（设置页一节）、WEB_UI_PLAN.md（Phase 21）、阅读指南附录 E
（v5.05 行）、本计划执行记录、记忆。

## 待用户验收口径

- 连通性按钮：国内网络大概率 api/codeload 至少一个不通——按钮的价值就是
  把「网络问题」和「APP 问题」分开；errno 111 在直连模式下若仍复现，
  下一步诊断方向是 VPN 的 TUN 拦截（连通性结果行会给出证据）。

## 执行记录

2026-12-14 执行完毕（三改动全落地）。

1. **app_update.py**：`_direct_opener()`（ProxyHandler({}) 禁 HTTP 代理）
   统一用于 `_http_json`/`probe`/`download_github_zip`；`probe(url,
   timeout=4)`（HEAD 优先 405 退 GET）+ `ping_github()`（api/codeload 两
   端点，各 {ok, latency_ms, error}）；`download_github_zip(..., progress=,
   connect_timeout=20, read_timeout=20)` 按 64KB 块读上报（total 取
   Content-Length）；`_extract_project` 按条目数上报 extract；`apply_from_zip
   (progress=)` 换码前 report("apply",1,1)；`apply_from_github(progress=)`
   阶段流 check→download→extract→apply；`_friendly_error`（errno 103/111
   语义化 + URLError reason 递归 + 其它透传）；check 超时 15→8s。
2. **MainActivity**：`AppBridge.testGithub(cb)`（Thread + pyDictToJson +
   evaluateJavascript 回调 `__onGithubTest`）；`updateFromGithub(cb,
   progressCb)` 双参——内部类 `ProgressSink`（public report(stage, done,
   total)，Chaquopy 直调；节流 <300ms 且百分比未变则跳过；mainHandler.post
   推 `__onAppUpdateProgress`）；applyUpdateAsync 的 block 里把 sink 作为
   apply_from_github 第三参。
3. **前端**：state.settings 加 `updateState{phase,percent,message}`（六态
   idle/connecting/downloading/applying/success/failed）与
   `githubTest{phase,api,codeload,error}`（旧 updating 布尔保留但全部
   引用改走 isGithubUpdateBusy()——本地更新 input/catch 与
   startAppUpdateFromLocalFile 同步切换）；总进度映射 download×0.8 /
   extract→80-95 / apply→95；`renderGithubUpdateControls()`（测试按钮+
   结果行+主控件三态符号/进度条/阶段文字/错误框）；样式
   `.update-glyph.is-spinning`（2px dashed 圆 + update-spin 0.9s）、
   `.is-ok/.is-fail`（方框 ✓/✕）、`.update-progress.is-indeterminate`
   （45° 斜纹 update-stripes 滚动）、`.update-error`（暗红框）。
4. **测试**：test_app_update 15→21 用例（ProbeAndProgressTests 6 个：
   probe 可达/不可达、下载循环单调到 total、apply 上报 extract/apply、
   errno 103/111 语义、直连 opener 抗代理环境变量）；全量
   `Ran 1546` = 1542 + 2 跳 + 2 既有失败（不变）；counts 全 OK
   （README/阅读指南四处 1540→1546 同步）。
5. **IAB mock 桥全路径**：running→done 结果行（api 可达 312ms +
   codeload 不可达 errno 111 红字）；connecting（虚线圆圈+斜纹条）；
   failed（红 ✕ 方框 + 阶段文字「更新失败」暗红 + 错误框含 errno 103
   全文）；success（绿 ✓ + 100% + 「更新完成，请重启 APP」+ toast）；
   无桥降级（测试按钮不渲染、更新卡显示「网页模式下不可用」）——五态
   截图核对样式对比度全部清晰。

### 教训

- Chaquopy 直调 Java 对象方法（ProgressSink.report）是 Python→Kotlin 回调
  的干净通道——比 evaluateJavascript 轮询省一层；
- mock 桥驱动状态机比真机联调快一个量级，阶段序列 setInterval 推送即可
  复现全部 UI 路径。

## 追加轮：v5.05b 404 根因修复（2026-12-14）

用户真机：连通性两端点都可达，点更新报 404。PC 侧实测仓库/分支/URL 全部
正常（匿名 api/commits/main=200、codeload zip=200），锁定 Kotlin 调用侧：

**根因**：`callAttr("apply_from_github", codeDir, sink)` 把 sink **按位置**
传入——Python 签名 `(code_root, repo=…, branch=…, *, progress=None)`，
keyword-only 的 progress 不能位置传参，sink 落进 **repo** 形参 → 实际请求
`https://api.github.com/repos/<ProgressSink对象>/commits/main` → 404。
连通性探测走 ping_github（不传 sink）不受影响 → "测试可达、更新 404"。

修复三处：
1. **MainActivity**：`callAttr("apply_from_github", codeDir,
   Kwarg("progress", sink))`（`com.chaquo.python.Kwarg` 显式关键字传参）；
2. **probe 语义**：HTTP 404 也算不可达（错误带「资源不存在：仓库/分支名
   不对、仓库为私有或为空」提示）——探测 URL 改为与更新请求**同构**
   （api 探 /commits/{branch}，codeload 探 zip URL），此类问题以后连通性
   测试直接暴露；
3. **错误带 URL**：check_github 捕 HTTPError → UpdateError（404 附
   "确认仓库 Public 且已 push"指引 + 完整 URL）；下载错误附 URL。

验证：test_app_update 21→23 用例（probe 404 语义——假端点补 /missing
路径、check_github 404 友好错误含 URL/Public 指引，真实打 GitHub 匿名
验证）；全量 `Ran 1548` = 1544+2跳+2 既有失败；counts 全 OK（四处
1546→1548）；Kotlin 编译 + APK 重建（dex 含 Kwarg、py 含 404 语义）。

**教训：Chaquopy callAttr 的位置实参会静默绑定到 keyword-only 前面的
默认形参**——不报 TypeError 而是"参数错位、URL 拼进对象 repr"这种远程
404，排查时先核 Kotlin→Python 的实参逐位对齐。

# 手机 APK 壳与代码热更新（v4.99）

> 2026-12-13 实施（计划 `.zcode\plans\android-apk-shell-v4.99.md`）。
> APK 只做壳：Python 运行时（Chaquopy）+ loader + WebView + 更新入口；
> 引擎/框架/数据/前端全部在 APP 私有目录 `filesDir/code/`，**日常业务改动通过热更新发布，无需重打包**；原生壳与运行时变更仍需重打包。

## 架构

```
APK 内（永不变化）                     APP 私有目录 /data/data/com.sanarena.app/files/
├── Chaquopy Python 3.14 运行时        └── code/                ← 仓库 battle_arena/ 的内容
├── loader.py（挂路径+起服务）              ├── battle_arena/     ← 框架（web/ 前端在包内）
├── assets/bootstrap/initial_code.zip      ├── sgs_v2/           ← 引擎
│   （首启释放，离线可用）                   ├── data/             ← generals/skills/config…
├── MainActivity（WebView+菜单）            │   ├── general_data.json ← 本地对战状态【保护】
│                                          │   ├── team_data.json    ← 共享队伍【按名合并】
│                                          │   ├── music/            ← 共享音乐【本地独有保留、同名仓库优先】
└── 图标「三战模拟器」                       │   └── 立绘/            ← 合并不删除【保护】
                                           ├── code_backup/       ← 上一版（回滚用）
                                           └── version.json
```

启动：`Python.start` → 首启解压快照 → HandlerThread 跑 `loader.start(code, 8000)`
（`serve_forever` 阻塞专职）→ health 轮询 → WebView 载入 `http://127.0.0.1:8000/`
（networkSecurityConfig 只放行回环明文）。serve 启动失败自动 `rollback_if_broken`
重试一次。

## 更新流程（v5.00 起入口在网页「设置」页；原生菜单保留兜底）

设置页三块（`renderSettingsPage`，路由 `#/settings`，桌面顶栏也有按钮）：

- **当前版本**：经 JS 桥 `SanArenaBridge.getVersion()` 读 `version.json`
  （首发快照自带 `source: initial` + commit，由 make_zip.py 打包时写入；
  apply 更新后被远端 version.json 覆盖）；PC 浏览器无桥 → 显示「网页模式」；
- **在线更新**（v5.05 改版）：卡内先有「**测试 GitHub 连通性**」ghost 按钮
  （`testGithub` 桥 → Python `ping_github`：分别探测 api.github.com 与
  codeload.github.com，4s 短超时，结果行显示各自可达性与延迟，不可达红字）；
  主按钮「检查并更新」点击后变为**符号 + 进度条 + 阶段文字**状态控件——
  连接中=旋转虚线圆圈+斜纹不确定进度条；成功=绿勾方框+真实百分比（download
  占 0-80%、extract/apply 80-100%，Kotlin `ProgressSink` 经 Chaquopy 直调
  `progress.report(stage, done, total)` 节流推 `__onAppUpdateProgress`）；
  失败=红 ✕ 方框+下方暗红错误框（`_friendly_error` 文案：errno 103 提示
  保持前台、errno 111 提示直连仍被拒疑似代理/VPN，均附原始错误）。
  网络层强制直连（`ProxyHandler({})` 禁 HTTP 代理；errno 111 高嫌疑是读到
  失效代理端口），check 超时 15→8s、下载连接/读 20s；
- **本地更新**：`<input type=file>` 触发 MainActivity 的
  `WebChromeClient.onShowFileChooser`（ACTION_GET_CONTENT zip）→ Kotlin 复制
  cache → `apply_from_zip` → `__onLocalUpdateResult` 回调；无桥（PC）时禁用。

原生 overflow 菜单（检查更新/zip 导入/重启）保留兜底。**v5.19：更新成功即自动重启**——前台完成经 `SanArenaBridge.restartApp()` 桥直接重启；后台完成时 Android 10+ 禁止后台拉起界面，改为「更新完成，点击重启应用」通知（点击带 `EXTRA_RESTART` 启动主界面 → onCreate 直接 `restartApp()`），回到应用也会自动重启；进程在后台被杀后重开由 `takeUpdateNotice()` 桥补一条「已更新到 Vx.xx」toast。

## 打开时自动检查 + 前台服务后台更新（v5.19）

- **自动检查**：网页加载目录就绪后调 `/api/update/check`（10 分钟节流 + 「下次再说」记 sessionStorage；断网 / 限额 / 开发树静默不弹）。本地落后弹「版本更新」弹窗（正文含远端 `Vx.xx` 与更新说明小字）；「现在更新」→ 进度条 → 自动重启。版本号与说明来源 = main head 提交说明（含 `v数字.数字` 直接用，否则取 30 个提交内最近的版本化祖先，再退 latest Release）——与 Actions 的 Release 标题规则一致，零额外维护；更新货币仍是 commit SHA（v5.07）。
- **后台更新根因与方案**：此前在线更新在网页桥线程直接跑 Python，切应用后进程失去前台优先级被系统断网（errno 103）。v5.19 起在线更新经 **`UpdateService`（前台服务，`foregroundServiceType="dataSync"`）**执行：常驻通知（「三战模拟器正在更新 · 下载中 · N%」→「安装更新中……」，低重要性静默渠道）+ 15 分钟部分唤醒锁（防熄屏 CPU 休眠使下载读超时）。本地 zip 更新与原生菜单不走服务。
- **权限**（Manifest）：`FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_DATA_SYNC`（API 34+ 必需）、`POST_NOTIFICATIONS`（API 33+ 运行时请求，拒绝不阻塞——服务照常运行只是通知不可见）、`WAKE_LOCK`。前台服务必须在应用前台时启动（桥调用发生在用户点击时，符合 Android 12+ 限制）；`START_NOT_STICKY`、服务内不初始化 Python（只从已启动进程发起）。
- **壳 ↔ 网页状态通道**：`UpdateCenter`（单例）保存快照（running 的 stage/done/total 或终态 result JSON）；`MainActivity.onResume` 注册监听并经 `window.__onAppUpdateState` 推给网页、`onPause` 注销——切后台暂停、回前台补发当前快照，弹窗据此从进度条恢复或直接进入「完成 → 重启」「失败」态。旧通道 `__onAppUpdateProgress` 由服务内 `ProgressForwarder`（节流 300ms）替代。
- **versionCode 4 / versionName 1.3**：自动重启桥与后台服务都是壳层新能力；旧 APK（3 及以下）自动检查 / 弹窗 / 进度照常（热更新），自动重启回退 toast 手动重启、无后台更新。

**apply 管线**（`battle_arena/app_update.py`，PC 可单测，`tests/test_app_update.py`
45 用例）：staging 解压 → 静态校验（web_server/核心数据齐备、skills.json 可解析）
→ **换码前合并 `team_data.json`**（本机同名优先，远端非同名补入）→ 现 code 改名 backup
→ 上位 → **保护清单回填**（`general_data.json`/
`.ai_settings.json` 整文件本地版；`data/立绘/` 合并不删——本地独有保留、zip 同名
以 zip 为准；`data/music/` 合并不删——本地独有保留、同名同样以仓库/zip 为准）→ 写 version.json → 提示重启。任何失败原地恢复；启动失败（关键文件
缺失）下次启动自动回滚 backup。

**日常更新工作流**：PC 改代码 → commit + push → 手机「设置 → 在线更新」→
重启。本地加点/进阶/典藏/自带选择/导入立绘全程无损（v4.98 拆分 + 保护清单）。

### 共享队伍文件的更新口径

- `team_data.json` 与 `general_data.json` 不同：队伍文件随库和更新包分发，但下载时不整文件覆盖本机。
- 合并身份为 NFKC、去首尾空白并 casefold 后的队伍名称。下载更新保留本机同名项，只追加本机缺少的名称；合并只校验结构，不删除另一端独有武将/战法引用。
- PC 发布前在 `battle_arena/` 运行 `.\.venv\Scripts\python.exe -X utf8 tools\sync_team_data.py`，再执行现有 commit + push。脚本读取 GitHub Raw，404 按空表处理，本机同名优先并保留远端非同名队伍，不自动执行 Git 操作。
- 本机修改/删除不通过下载强制传播；重命名不会自动清理远端旧名称。没有修订历史、墓碑或设备确认机制。
- **首次引入该功能时**，手机旧更新器尚未包含新合并代码，安全前提是手机尚无试用版 `team_data.json`；若已安装试用版，先备份该文件。更新并重启后，后续在线更新才使用新合并逻辑。

## 网页端更新通道与端口段（v5.06）

- **PC 网页端同样支持 GitHub 更新**（无壳桥时设置页同一套控件）：
  `POST /api/update/github`（幂等后台线程，跑同一 app_update 管线）+
  `GET /api/update/status`（500ms 轮询，result 单列终态）+ `GET
  /api/update/ping`（连通性）+ `GET /api/version`（版本卡显示真实
  version.json）；APP 内仍走 SanArenaBridge 双通道并存；
- **端口段**：`resolve_port`——未显式传 `--port` 时按仓库根目录名分段：
  主项目（根名不带 -clone）8300~8500、克隆（根名以 -clone 结尾）
  8700~9000；段内逐端口 bind 试探，全占则打印「计划的端口段（X~Y）无
  可用端口，请清理后台进程再尝试运行程序」退出；显式端口（手机壳
  8000、测试 0）直通不受影响；start_web.ps1 不再自带 +1..+20 试探与
  交互询问；
- **进度显示**：codeload 无 Content-Length（total=0）时进度条转不确定
  态、阶段文字显示「已下载 X MB」（Kotlin ProgressSink 与网页轮询共用
  前端格式化）；连接成功（含下载/应用中）即绿勾方框，旋转圈仅连接阶段；
- **versionCode 对齐**（MainActivity）：覆盖安装新 APK（versionCode 变化）
  触发一次保护性重建——首发 zip 是构建时点的最新 push，消除 Kotlin 新
  调用与手机旧 Python 的错位；此后仍用在线更新追 GitHub 最新。

## 版本检查：先比对再下载（v5.07）

- **版本货币是 commit SHA，不是人工版本号**：任何 push（无论是否更 v5.x
  版本号）SHA 必变，永不漏更新；v5.x 版本号保持文档层记号，不参与判定，
  小改动只推补丁不更版本号**完全不影响**更新功能；
- `apply_from_github` 在 `check_github`（一次 GitHub API 查询远端 HEAD SHA，
  不下载）之后先比版本：本地 commit 与远端一致 → 直接返回
  `already_latest`，UI 显示「本地已是最新版本，无需更新」，**零字节下载**；
  `force=True` 参数可强制重装（逃生口，UI 暂未暴露）；
- **本地 commit 来源**（`_local_commit`）：`version.json` 的 `commit` 优先
  （GitHub 更新后记 12 位、make_zip 首发快照记 7 位，前缀匹配兼容三种
  长度、大小写不敏感）；开发树没有 version.json 时回退 `git rev-parse HEAD`
  （手机/克隆没有 .git，回退自然为空 → 不跳过）；
- **开发树防倒灌**（`_up_to_date`）：git 树上本地 HEAD 领先远端
  （`merge-base --is-ancestor` 远端是本地祖先）同样视为无需更新——否则
  更新会把 F 盘工作区倒灌回远端旧码；
- **手机端零 APK 改动即生效**：JS 判定 `already_latest` 显式 flag，或
  `ok && restart_required === false` 兜底（旧 Kotlin 桥不转发 already_latest，
  但 ok 且无需重启只在「没换码」时出现）——手机在线更新拉到本改动后，
  后续再点更新即获得该提示。

## 音乐文件与原生桥（2026-12-15）

- 音乐目录为 `code/data/music/`；PC 对应 `battle_arena/data/music`。前端按文件名顺序循环播放全部音频，暂停保留当前曲目和位置。
- `SanArenaBridge` 新增 `getMusicDirectory/openMusicFolder/importMusic/exportMusic`。导入使用 `ACTION_OPEN_DOCUMENT`，导出使用 `ACTION_CREATE_DOCUMENT`，取消和失败均通过 JS 回调结束 busy；请求码与 zip 更新完全分离。
- 打开目录优先使用仅授权音乐目录的 `FileProvider` + 系统文件管理器，失败回退 `ACTION_OPEN_DOCUMENT_TREE`。部分 ROM 不支持直接定位应用私有目录，SAF 回退仍需真机确认。
- 音乐文件与立绘均可入 Git；APK 覆盖重建和代码热更新都保留本地独有文件，同名以仓库/更新包为准。
- 壳版本升级为 `versionCode 3 / versionName 1.2`，新增 `androidx.core:core:1.15.0`。APK 已完成构建、lintVitalRelease 与签名验证；真机 SAF 和目录跳转尚未验收。

## Actions 更新资产与真实下载大小

- codeload 动态分支包经常没有 `Content-Length`，仓库原始文件大小不能冒充 zip 下载大小。
- `.github/workflows/update-package.yml` 在 main push/手动触发时，用 `make_zip.py` 生成 `update.zip`，再生成 `update_manifest.json`（真实 zip 字节数、SHA-256、完整 commit），通过 `gh` 上传固定 `latest` Release。
- Release 标题为当前或最近版本化提交的 `Vx.xx`，说明与该 push 的完整更新说明一致；不得再使用 `Latest update package` 或固定包说明。纯立绘/音乐/图片提交不更新版本号、不产生新说明，沿用最近版本化提交的标题与说明。
- 更新器只接受 commit 与当前远端 SHA 完整一致的 manifest；匹配时按真实 zip 大小显示下载百分比，完成后校验长度与 SHA-256。
- Actions 未完成、404 或 manifest 为旧 commit 时回退到该远端 SHA 的 codeload 包；无大小则只显示已下载 MB，不伪造百分比。
- `already_latest` 仍在所有 manifest/包下载之前直接返回。

## 手机端 UI（v5.00；v5.01/v5.03 修订）

- **状态栏/小白条适配（v5.03）**：三路取值（v5.02）——decorView 监听 +
  content view 监听 + `onWindowFocusChanged`/`onResume` 从
  `rootWindowInsets` 补读，任一路命中即生效；状态栏 top 读 0 时用系统资源
  `status_bar_height` 兜底（导航栏**不**兜底：关闭小白条时 bottom=0 是真实
  状态）。**padding 落在 WebView 的父容器（android.R.id.content）上**——
  Chromium WebView 长期不渲染自身 padding（真机诊断「已留白 138」却仍重叠
  即此因，v5.00~v5.02 三轮取值路径都对、落点全错）。API ≥ 30
  `setDecorFitsSystemWindows(false)`；API < 30 系统默认已 fit、只染
  statusBarColor；窗口背景深铜 + 系统栏图标浅色化。**设置页「当前版本」
  卡片下有「系统栏诊断」小字行**（`SanArenaBridge.getInsetsDebug()`）——
  真机异常时按数字定位；
- **竖屏顶栏**：隐藏横向梯形导航；左上角「演」圆章 = 下拉菜单入口
  （含五页，当前页高亮；横屏保持返回布阵的原链接行为）；右侧显示当前页标题；
- **竖屏武将详情页（v5.01）**：上半立绘（46%）+ 下半内容——页签栏由右侧
  竖排改顶部横排（详情/装备/加点/列传等宽）、内容区滚动；标题栏压缩为
  半透明渐变浮层叠在立绘上方（关闭按钮保留，「典」「动」下移避让）；
  仅 styles.css 文件尾竖屏块，桌面横屏布局不变；
- **新手教程**（竖屏 only，关键操作等待式 25 步）：`loadCatalog` 后弹
  「是否展示新手教程？」+「不再显示教程」勾选——**仅点「否」且勾选**才写
  localStorage（`arena_tutorial_dismissed`）；说明步点「下一步」，操作步
  （选将/对战/关战报/进页面/切页签）等用户真实完成才自动继续；
  第 4 步「武将框说明」为**混合等待**（v5.01）：实际完成换兵种/调兵力/换战法
  任一操作自动推进，也可直接点「下一步」跳过练习（`makeSlotChangeCheck`
  槽位快照 + `allowNext`）；气泡样式（v5.01）= 半透明深底 + 金色虚线框，
  横屏 240px / 竖屏 200px 再缩字号；
  高亮 = box-shadow 挖洞 + 气泡（#tutorial-root，z-index 高于业务 modal）。
  教程脚本覆盖：布阵选将 → 对战与战报 → 「演」菜单 → 武将库详情
  （立绘/进阶典动/等级/兵种/携带/加点）→ 战法库/AI导入/设置。

## 打更新包 / 首发快照

```powershell
# 仓库任意位置（需 battle_arena\.venv 的 python——只用到标准库+git 命令）
& "F:\game\san simulator\battle_arena\.venv\Scripts\python.exe" -X utf8 `
  "F:\game\san simulator\android\tools\make_zip.py" "F:\game\san simulator\android\dist\update.zip"
```

- 清单 = `git ls-files` + `git ls-files --others --exclude-standard`
  （**tracked + 未忽略的 untracked**，v5.03 教训：app_update.py 一直没 commit、
  旧版只收 tracked 时它不进首发 zip，手机端更新模块整体缺失）；**内容 = 工作区**；
- 排除 `tests/`、`.venv/`、`__pycache__`、`$null`/`nul`；`general_data.json`
  （gitignore）不进包；立绘与音乐可跟踪/未忽略文件正常进包，目录 README 保留；
- zip 根 = 项目目录内容（包 `battle_arena/` 与 `data/` 同级），中文名带 UTF-8 标志。
- 首启关键文件判定（v5.03）：`battle_arena/{__init__,app_update,web_server}.py`
  齐全才算有效 code，缺则**保护性重建**（备份 general_data.json/.ai_settings/
  立绘 → 解压新首发 zip → 回填，zip 同名优先——与 app_update 保护清单同语义）。

## 构建 APK（只装 PC，约 750 MB；手机端零依赖）

```
android/tools/
├── jdk17/            Temurin 17（清华 Adoptium 镜像）
├── gradle-8.10.2/    （腾讯镜像；wrapper 已指向镜像）
├── android-sdk/      platforms/android-35 + build-tools/35.0.0 + platform-tools
└── downloads/        三件套原始 zip（install_env.ps1 用）
```

首次：`install_env.ps1`（解压 + licenses + 组件；组件包从腾讯 AndroidSDK 镜像手动
放置亦可）。日常：`build_apk.ps1`（图标 → 首发 zip → keystore 检查 →
`gradlew assembleRelease`）→ `android/app/build/outputs/apk/release/app-release.apk`。

签名：`android/release.keystore`（固定，**gitignore、不进更新包**）+
`keystore.properties`（随机密码首次生成）。**丢失 = 无法覆盖安装**（只能卸载重装，
本地 `general_data.json` 随卸载丢失）——请把这两个文件另行备份。

Gradle 仓库走阿里云镜像（google/public/gradle-plugin），官方源兜底。
技术栈：AGP 8.7.3 / Kotlin 2.0.21 / Gradle 8.10.2 / **Chaquopy 17.2.0 +
Python 3.14**（与 PC venv 3.14.7 同大版本）/ minSdk 24（Android 7.0+）/ arm64-v8a。

## 需要重打包 APK 的场景

- `MainActivity`、Manifest、原生 JS 桥、系统栏或文件选择器等壳层代码/配置变更；
- `loader.py`、Chaquopy/Python 版本、ABI 或网络安全配置变更；
- 新增第三方 Python 包（尤其 C 扩展）。

发布新 APK 时必须递增 `versionCode`，让覆盖安装后的首启保护性重建能够对齐首发代码。
当前引擎 + web 层零第三方依赖；普通战法、数据、前端和更新管线改动继续走热更新。
AI 导入（urllib 调 API）零障碍可用。

## 已知边界

- 实际换码后必须重启才切换代码（内存中模块还是旧版；数据文件改动即时生效——
  web 层每请求重读 `data/`）；仅返回 `already_latest`、未换码时无需重启；
- APP 后台被杀则服务停（无前台服务；自用够）；
- keystore 泄失见上文签名段。

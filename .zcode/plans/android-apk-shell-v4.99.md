# 手机 APK 壳 + 代码热更新（v4.99 计划）

> 2026-12-13 用户要求。前序：APK 方案咨询已定调（Chaquopy 壳 + filesDir 热更新 +
> GitHub/zip 更新，唯一重打包场景 = 新增第三方 C 扩展包）；v4.98 已完成 config/data
> 拆分（本地对战状态 `general_data.json` 不随更新走）——本计划是它的消费方。

## 1 目标与总原则

- **APK 只做壳**：Python 运行时（Chaquopy）+ 几十行 loader + WebView + 更新入口。
  引擎/框架/数据/前端全部放 APP 私有可写目录 `filesDir/code/`，更新只换文件。
- **改引擎/框架/战法数据/前端 = 只打 zip（或 push 到 GitHub），手机端点一下更新**，
  永不重打包 APK。
- PC 与手机跑**同一份代码同一 Python 版本**（3.14），行为零分叉。

### 调研已确认的事实（2026-12-13）

| 事实 | 结论 |
|---|---|
| web 层入口 | `web_server.serve(host, port, open_browser=False)`（:463）——干净编程入口，不开浏览器不碰 `webbrowser`；端口占用时 `create_server` 抛 OSError 返回 1 |
| AI 导入 | `ai_import.py` 纯标准库（json/re/threading/time/**urllib**/uuid/pathlib）——手机零障碍，保留 |
| 第三方依赖 | 引擎 + web 层零第三方 import（venv 的 dukpy/pillow/esprima 无引用）——APK 不带任何 pip 包 |
| Python 版本 | 项目 venv 3.14.7；Chaquopy 17.x 支持到 3.14.8 → **APK 用 3.14，同版本**（minSdk 24 / Android 7.0+） |
| 路径体系 | `DATA_DIR = Path(__file__).parents[1]/data` 等相对 `__file__` 的锚定——只要把仓库 `battle_arena/` 整体放 `filesDir/code/`，全部自洽；`.ai_settings.json` 是**相对 cwd** 的相对路径 → loader 里 `os.chdir(code/)` 后与 PC 一致 |
| 前端 | v4.94 已做竖屏（上下分布）适配；localStorage（分组折叠）需 WebView 开 DOM storage |

## 2 架构

### 2.1 目录布局

```
APK 内（永不变化）                       APP 私有目录 /data/data/<pkg>/files/
├── Chaquopy Python 3.14 运行时          └── code/                  ← 即仓库 battle_arena/ 的内容
├── assets/bootstrap/                        ├── battle_arena/       ← 框架（web/ 前端在包内）
│   ├── loader.py（几十行）                  ├── sgs_v2/             ← 引擎
│   └── initial_code.zip（首发快照）          ├── data/               ← generals/skills/config…
│                                             │   └── general_data.json ← 本地对战状态【保护】
├── MainActivity.kt（WebView+更新菜单）       ├── tools/（可选）
└── 更新页/文件选择器（SAF）                  ├── .ai_settings.json     ← AI key【保护】
                                             ├── code_backup/          ← 上一版（回滚用）
                                             └── version.json          ← {commit, time, source}
```

### 2.2 启动流程（MainActivity.onCreate）

1. `Python.start(...)`（Chaquopy 17 API）；
2. 首次启动：从 assets 释放 `initial_code.zip` → `filesDir/code/`（**离线可用**，不依赖首启联网）；
3. 专用 HandlerThread 里调 `loader.py`：`sys.path.insert(0, code)` + `os.chdir(code)` +
   `import battle_arena.web_server; serve("127.0.0.1", 8000, open_browser=False)`
   （serve_forever 阻塞该线程，正好专职服务）；
4. 轮询 `/api/health` 就绪 → `WebView.loadUrl("http://127.0.0.1:8000/")`。

WebView 要点：开 JavaScript + DOM storage；`networkSecurityConfig` 放行 127.0.0.1 明文
（targetSdk 28+ 默认禁 cleartext，loopback 也要显式放行）。权限：`INTERNET`
（更新下载 + AI 导入）。

Chaquopy 线程纪律：所有 Python 调用收口到同一个 HandlerThread（启动 / 更新 / 停止），
避免跨 Java 线程附着问题。

### 2.3 更新流程（核心 = 新 Python 模块 `battle_arena/app_update.py`，PC 可单测）

两个入口，同一套 apply 管线：

- **GitHub**（主入口；**仓库公开，2026-12-13 裁决 1——零 token 配置**）：
  `https://api.github.com/repos/{user}/{repo}/commits/{branch}` 查版本 →
  下载 `https://codeload.github.com/{user}/{repo}/zip/refs/heads/{branch}`；
- **zip 导入**（兜底）：Android SAF 文件选择器（ACTION_OPEN_DOCUMENT）选 zip →
  Kotlin 复制到 cache → 传路径进 apply。

apply 管线（原子 + 可回滚）：

1. zip 解压到临时目录（GitHub zip 根是 `{repo}-{branch}/`，剥掉；项目根 =
   其中 `battle_arena/`）；
2. `code/` → 改名 `code_backup/`（backup 最多留 1 份，旧的删）；
3. 新内容落 `code/`，然后从 backup **回填保护清单**：
   - `data/general_data.json`、`.ai_settings.json` → 整文件保留本地版（v4.98 分离的直接收益）；
   - `data/立绘/` → **合并不删除**：本地已有文件保留，zip 内新文件覆盖/新增
     （PC 配的新武将立绘能同步，手机上导入的立绘不被冲掉）；
4. **校验**：新 `code/` 上 `importlib` 干净导入 `battle_arena.web_server` +
   `load_catalog()` 成功（在隔离 sys.path 的子进程/子解释器里做，避免污染当前进程）；
5. 成功 → 写 `version.json` → 删 backup → 返回「请重启 APP 生效」；
   失败 → 删坏 `code/`、backup 恢复原名 → 返回错误信息（APP 内展示）；
6. Kotlin 侧提供「立即重启」（`Process.killProcess` + `Runtime.getRuntime().exec` 自启
   或直接 recreate + 重新走启动流程）；不重启则旧代码继续跑（服务进程还持着旧模块）。

### 2.4 与网页整合（Phase C，可选增强）

`web_server.py` 加 `/api/app/version|check|update` 路由（内部调 app_update），
前端设置区加「检查更新」按钮 + 当前版本号——更新体验全在网页内，原生菜单只留兜底。

## 3 APK 工程结构（新增 `F:\game\san simulator\android\`，不进更新包）

```
android/
├── app/build.gradle.kts      # com.chaquo.python 插件 17.x；python { version = "3.14" }；
│                             #   pip { install = [] }（空）；minSdk 24 / targetSdk 35
│                             #   applicationId/label「三战模拟器」（裁决 2）；
│                             #   signingConfig = release keystore（裁决 3，见 §4）
├── app/src/main/
│   ├── AndroidManifest.xml   # INTERNET + networkSecurityConfig(127.0.0.1)
│   ├── java/…/MainActivity.kt# 启动/WebView/更新菜单/SAF/重启
│   ├── res/mipmap-*/ic_launcher*.png  # 由 make_icon.ps1 生成（含 adaptive icon 前景）
│   └── assets/bootstrap/     # loader.py + initial_code.zip（构建时由 make_initial_zip.ps1 生成）
├── build.gradle.kts / settings.gradle.kts / gradle wrapper
├── build_apk.ps1             # 一键：make_icon → make_initial_zip → gradle assembleRelease → 输出 apk 路径
├── make_initial_zip.ps1      # 首发快照（内容同更新包 + bootstrap loader 适配）
├── make_update_zip.ps1       # git archive main -- battle_arena ':(exclude)battle_arena/tests'
│                             #   ':(exclude)battle_arena/.venv' → update-<date>.zip
│                             #   （git archive 天然只含 tracked 文件：general_data.json 已
│                             #     gitignore、untracked 立绘不进包；tracked 立绘照常同步）
├── make_icon.ps1             # 用 venv pillow 把 图片/手机图标.jpeg（裁决 2）转成
│                             #   adaptive icon：前景按安全区缩放 + 纯色背景 →
│                             #   mipmap-mdpi…xxxhdpi 各密度（48/72/96/144/192 px）
└── release.keystore          # 固定签名（gitignore，绝不进更新包/git；丢失则无法覆盖安装）
```

首发快照与更新包**同一生成器**（都从 git 工作区/HEAD 打），保证「装完的初始状态」
与「更新后的状态」结构一致。

## 4 构建环境与步骤（一次性，只装在 PC 构建机；**手机端零依赖**）

**体积澄清（2026-12-13 裁决 4）**：手机只装 APK 一个文件（预计 60-80 MB，含 Python
运行时）；3-5 GB 的 Android Studio 是 PC 开发工具。用户要求 ~500 MB 方案 →
**采用纯命令行最小构建环境**（本项目 Kotlin 只有 MainActivity，无 IDE 完全够用）：

| 组件 | 体积（约） | 用途 |
|---|---|---|
| JDK 17（Temurin zip 解压版） | ~180 MB | gradle / keytool 运行 |
| Android cmdline-tools | ~150 MB | sdkmanager |
| platform-tools | ~60 MB | adb 安装 APK |
| SDK Platform 35 + Build-Tools 35 | ~250 MB | 编译目标 |
| Gradle 8.x（wrapper 自动下载） | ~130 MB | 构建 |
| **合计** | **~750 MB** | |

步骤：

1. 按上表装最小环境（`build_apk.ps1` 里带环境自检：java/sdkmanager/缺啥报啥）；
2. `android/` 工程按 §3 建；`gradle wrapper` 首跑拉 Chaquopy 17.x；
3. 生成**固定 release keystore**（裁决 3，一次生成永久通用）：
   `keytool -genkeypair -v -keystore release.keystore -alias sanarena -keyalg RSA
   -keysize 2048 -validity 36500`；密码写 `android/keystore.properties`
   （**gitignore；绝不进 git / 更新包**——丢了就无法覆盖安装，只能卸载重装）；
   `build.gradle.kts` 读它配 signingConfig，构建走 `assembleRelease`；
4. `build_apk.ps1` → `app-release.apk` → 手机「允许未知来源」安装。

## 5 分阶段执行

### Phase A：最小壳（手机上完整玩一场）
- 建工程 + Chaquopy 3.14 跑通；loader + assets 首发快照；WebView 载入对战页；
- 验收：手机上布阵 → 对战 → 看战报/统计；竖屏布局正常；立绘显示；
  PC 端代码改动不影响（此阶段更新 = 重新打 initial zip + 手动放，验证路径体系）。

### Phase B：热更新（本计划的核心交付）
- `battle_arena/app_update.py`（check/apply/回滚/version.json/保护清单/立绘合并）
  + 单测 `tests/test_app_update.py`（临时目录模拟：假 code → apply 好包 → 保护文件保留
  /坏包 → 回滚 / 幂等重装）；
- `make_update_zip.ps1`；MainActivity 更新菜单（GitHub 拉取 + SAF zip 导入 + 重启）；
- 验收：PC 改一行前端文案 → push → 手机「检查更新」→ 重启后生效且
  `general_data.json` 与立绘导入记录无损；喂坏 zip → 自动回滚 + 错误提示。

### Phase C：打磨
- `/api/app/*` 路由 + 网页内「检查更新」按钮与版本显示；
- 图标/名称定稿（裁决 2 已定：三战模拟器 + 手机图标.jpeg）；
- 回归：竖屏布阵页/战报分页/详情弹窗/自带多选一（内存记录的 IAB 实测清单过一遍）。

## 6 测试与验收总表

| 项 | 方式 |
|---|---|
| app_update 纯逻辑 | PC 单测（临时目录 + 假包），进全量基线 |
| 服务启动/健康 | 手机首装、断网冷启、二启（端口已占提示） |
| 对战正确性 | 手机跑一场 uid 对战，结果与 PC 同 seed 一致 |
| 更新管线 | GitHub 更新、SAF zip 更新、坏 zip 回滚、双次更新 backup 轮换 |
| 本地保护 | 更新后加点/进阶/典藏/自带选择/立绘导入全保留 |
| 竖屏回归 | 布阵页 A/B 上下分布、卡片横排、战报页翻页 |

## 7 文档同步

- 新增 `Guide/对战网页设计计划/APK_SHELL.md`（架构/更新流程/构建步骤/常见故障）+
  README「手机端」一节 + 阅读指南（目录树加 `android/`、版本表）；
- `app_update.py` 进 CUSTOM_SKILLS 无关——不涉及战法框架；`--counts` 基线数字随
  新测试更新（SKILL.md / testing.md / 阅读指南同步）；
- 记忆：APK 壳落地记录（Chaquopy 版本/坑/更新清单）。

## 8 口径裁决记录（2026-12-13 用户确认，5 项全定）

1. **GitHub 仓库公开** → 更新器零 token 配置，codeload 直下。✅
2. **APP 名称「三战模拟器」**；图标源文件 `F:\game\san simulator\图片\手机图标.jpeg`
   （make_icon.ps1 用 venv pillow 转 adaptive icon）。✅
3. **固定 release keystore**（§4 步骤 3；gitignore + 不进更新包）。✅
4. **构建环境体积澄清后定为命令行最小方案（~750 MB，只装 PC）**；手机端零依赖、
   只装 APK（60-80 MB）。✅
5. **手机 Android ≥ 7.0 满足**（minSdk 24）。✅

## 9 风险与边界（留档）

- **唯一需要重打包的场景**：新增第三方 Python 包（尤其 C 扩展）。当前引擎零依赖，
  维持「只用标准库」的纪律即可永远热更新。
- Chaquopy 3.14 支持基于官方 17.x 发行说明；若 gradle sync 时发现 3.14 轮子缺失，
  回退 3.13（项目代码 `from __future__ import annotations`，无高版本语法依赖）。
- `webbrowser`/`webbrowser.open`：loader 路径 `open_browser=False` 永不触碰；
  若未来有人改默认值，Android 上 `webbrowser` 缺浏览器会抛错——loader 里可显式
  `sys.modules['webbrowser'] = Mock` 兜底。
- 更新期间正在进行的对局不受影响（旧模块仍在内存）；更新完成必须重启才切换。
- APP 后台被杀：ThreadingHTTPServer 随进程死，无前台服务（自用够了；若要后台模拟
  批量局再议前台服务）。
- keystore 与 keystore.properties 泄失 = 以后无法覆盖安装（只能卸载重装，本地
  `general_data.json` 随卸载丢失——可先用「更新页导出 data」兜底，Phase C 可选项）。

## 10 执行记录

2026-12-13 执行（Phase A + B 代码层完成；构建与手机实测待环境下载完成后进行）。

### 已完成

1. **`battle_arena/app_update.py`（Phase B 核心）**：`check_github`（公开仓库零
   token）→ `download_github_zip`（codeload）→ `apply_from_zip`（staging 解压 →
   静态校验 → code 改名 backup → 上位 → 保护清单回填 → version.json）；
   `rollback_if_broken`（web_server.py 缺失才算 broken，backup 恢复）；
   zip 中文文件名 cp437→utf-8 修复（`_fix_zip_name`，无 EFS 标志的历史包兼容）。
2. **`tests/test_app_update.py` 9 用例全过**：平面包/codeload 层级包、保护清单
   （general_data/.ai_settings 整文件保留 + 立绘合并不删 + zip 同名优先）、坏包
   原地保留、rollback、cp437 修复。
3. **`android/` 工程**：gradle 三件套（AGP 8.7.3 + Kotlin 2.0.21 + Chaquopy
   17.2 + python 3.14 + arm64-v8a）、MainActivity.kt（首启解压 assets 快照 →
   HandlerThread 跑 loader → health 轮询 → WebView；菜单：GitHub 更新 / SAF zip
   导入 / 重启（AlarmManager 自启）；serve 启动失败自动 rollback 重试一次）、
   loader.py（sys.path + chdir + webbrowser 哑模块兜底）、networkSecurityConfig
   只放行 127.0.0.1、manifest（INTERNET）。
4. **`tools/make_zip.py`**（工作区打包：git ls-files 清单 + 工作区内容，排除
   tests/.venv/__pycache__/$null；arcname 剥 git 首段——zip 根 = 项目目录内容）、
   **`tools/icon_gen.py`**（手机图标.jpeg → legacy ×5 + adaptive fg ×5 + 边缘
   平均色背景 #34120c，已跑通）、`install_env.ps1` + `build_apk.ps1`（环境自检 +
   keystore 首次生成（随机密码存 keystore.properties，gitignore）+ wrapper +
   assembleRelease）。
5. 首发 zip 已生成：311 文件 56.4 MB（含 tracked 立绘，中文名 EFS 正确）。

### 关键口径修正（执行中发现）

- **zip 层级统一为「zip 根 = 项目目录内容」**（包 `battle_arena/` 与 `data/`、
  `sgs_v2/` 同级）：git 路径首段 `battle_arena/` 即项目目录本身，make_zip 剥掉；
  codeload 包根 `{repo}-{branch}/` 在 `_locate_project_prefix` 剥掉。首版实现
  把两层搞混（staging/battle_arena/battle_arena/…），测试暴露后统一修正
  （app_update 三处校验路径 + fixture + MainActivity 首启解压同步改）。

### 待完成（环境下载中）

- ~~环境安装与构建~~ → **已完成**（见下）。

### 构建结果（2026-12-13）

- **`app-release.apk` 82 MB 已产出并签名**（`apksigner verify` = CN=San Arena）：
  arm64 Python 3.14 运行时 + 首发 zip（310 文件 59 MB，含立绘）+ MainActivity +
  loader + adaptive 图标「三战模拟器」；
- 构建三轮修错：① `pip { install() }` 空调用非法 → 删；②
  `AndroidPython` 类名实为 `com.chaquo.python.android.AndroidPlatform`（jar
  javap 确认 `Python.start(Python$Platform)`）；③ `PyObject.asMap()` 键值都是
  PyObject → 改 `toJava(Map::class.java)`；
- 构建环境坑（全部落档进记忆）：**Build-Tools 34 也要装**（AGP 8.7 传递依赖，
  从官方源自动装会挂起——手动放腾讯镜像包；r34 zip 根名 `android-14`、r35 根名
  `android-15` 都要手动改名到 build-tools/{34,35}.0.0）；**Chaquopy 构建侧调
  PC 的 `py -3.14`** 建 venv（PC pythoncore-3.14 恰好满足）；`local.properties`
  用正斜杠；wrapper distributionUrl 改腾讯镜像；官方源国内全部极慢，全镜像
  （清华 Adoptium JDK / 腾讯 gradle+SDK / 阿里云 maven）后一次通过。

### 遗留（待用户手机实测，Phase A/B 验收）

1. 手机安装（adb 或直接传 APK，允许未知来源）→ 首启 → 布阵打一场（Phase A）；
2. 菜单「检查更新（GitHub）」需先 push（当前仓库最新 commit 未含 app_update.py
   等新文件）→ 手机更新 → 重启 → 验证加点/立绘保留（Phase B）；
3. zip 导入兜底 + 坏包回滚抽查；
4. 竖屏布阵/战报页回归。

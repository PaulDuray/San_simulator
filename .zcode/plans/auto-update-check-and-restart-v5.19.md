# v5.19：打开时自动检查更新 +「版本更新」弹窗 + 更新完成自动重启 + 手机端后台更新 + 当前版本显示版本号

> 计划待批准：2026-12-19。承接 v5.18（`tuo-skill-inscription-v5.18.md`）。

## Context

用户原话（第一轮）：「手机app端和网页端在打开时都自动连接github查询仓库最新版本，如果本地版本落后于仓库版本则弹窗提示，标题为版本更新，内容为"检测到Github仓库有新版本（Vx.xx版本号）可用，是否更新？"，下方用一行小字写出版本更新说明。点击"现在更新"则下载更新文件，然后将弹窗内容更换为更新进度条，更新完成自动重启，若更新失败则显示报错原因，点击"下次再说"则不更新。此外设置的版本模块中当前版本内容不写"zip"等内容，写当前版本号，后面依然跟上次更新时间。下方的系统栏诊断小字改为"当前版本更新说明：xxxx"。」

用户追加（第二轮）：「对了，手机端在更新时如果切换软件，那么更新会失败。能否增加手机端后台更新的功能？」——并入本期（§五），与「手机端自动重启」共用同一次 APK 重建。

## 调研结论（决定实现方式）

**1. 版本号与更新说明已有机器可读来源，零新增维护。**
- `.github/workflows/update-package.yml` 每次 push 都把固定 `latest` Release 的标题写成「最近一个版本化提交」的 `Vx.xx`、正文写成该提交的完整说明（规则：提交说明里第一个 `v数字.数字`；纯素材/文档提交沿用上一个版本）。实测 Release：标题 `V5.18`、正文 = `feat: v5.18 战法拓印——…`。
- 因此「远端版本号 + 更新说明」= 远端 main 最新提交的说明（含版本号则直接用，否则取最近的版本化祖先）；本地开发树用同一条 git 规则推导。**更新货币仍是 commit SHA**（v5.07 口径不变，忘改 v 号也不会漏更新；v 号只做展示）。
- 已验证：`GET /repos/{repo}/commits?sha=main&per_page=30`（首项即 head）、`GET /repos/{repo}/commits/<7位或12位短SHA>` 均 HTTP 200；`git log -1 --format=%H%x1f%cI%x1f%B -E -i --grep='v[0-9]+\.[0-9]+'` 在开发树可用。未认证 GitHub API 限额 60 次/小时/IP。

**2. 三种运行形态，重启方式各不相同。**
- **手机壳**：Kotlin `restartApp()`（AlarmManager 自启）已存在，但只挂在原生菜单上，网页调不到——需要新增 JS 桥方法 → **必须重建 APK**（现 versionCode 3 / 1.2 → 4 / 1.3）。自动检查、弹窗、进度条走热更新即可，旧 APK 也能用；只有「自动重启」在旧 APK 上回退为提示手动重启。
- **手机端切后台失败的根因**：`AndroidManifest.xml` 只有 `INTERNET`、没有任何 Service，在线更新在网页桥线程里直接跑 Python（`applyUpdateAsync`）。切到别的应用后进程不再算前台，系统（Doze 轻度/应用待机/流量节省，以及国产 ROM 的后台冻结）切断其网络——即 v5.05 记录的「errno 103：连接被中断（切后台限网）」。网页的轮询/定时器在后台被节流不是主因。
- **PC 守护模式**（`start.bat` 默认）：守护父进程靠**每秒扫文件 mtime** 决定是否重启子进程。
- **PC 非守护模式**（README「手动启动」的 `python -m battle_arena web`）：无人帮忙重启，需服务自己拉起继任进程。

**3. 两个与新需求直接冲突的既有隐患（必须一并修，否则「更新完成自动重启」不可靠）。**
- **守护会在换码瞬间打断更新**：`apply_from_zip` 是「整目录改名换码 → 回填本地数据（general_data.json 等）→ 写 version.json」，换码一落地 watched 文件的 mtime 就变了，守护下一次扫描（≤1 秒）即 `terminate()` 子进程——落在回填中途时，新代码目录里**没有用户的养成数据**（数据还在 `code_backup`，但没人恢复）。窗口几十毫秒/每次更新，概率低但会丢数据。
- **`.venv` 被搬进 `code_backup`**：启动器的虚拟环境在项目目录内（`battle_arena\.venv`），整目录改名时一起进了备份。克隆实例现状已证实：`D:\'san simulator'-clone\code_backup\.venv` 存在、项目目录里没有 `.venv`。后果：守护按 `sys.executable`（旧路径）重启子进程会失败；用户下次 `start.bat` 被要求重建虚拟环境。

## 待确认口径（下列为默认值，批准计划时可一并调整）

| # | 口径 | 默认 | 说明 |
|---|---|---|---|
| 1 | 弹窗正文 | `检测到Github仓库有新版本（V5.19）可用，是否更新？` | 把「Vx.xx版本号」读成占位说明（同句式的「xxxx」）。若要逐字保留「版本号」三字，改成 `（V5.19版本号）` 即可 |
| 2 | 开发树（含 `.git` 的工作区，如 F: 主项目）落后远端时 | **不弹窗** | 开发树用 git 同步；弹窗的「现在更新」会用远端整包覆盖工作区。设置页「检查并更新」按钮行为不变 |
| 3 | 更新说明来源 | 版本化提交的说明（= GitHub Release 页正文），**展示时去掉 `feat:`/`fix:` 前缀与开头的版本号** | 例：`战法拓印——自带战法拓成可携带版本（b+100、tuo_ 前缀、…）`。零额外维护；若想要另写面向用户的说明，需新增手写文件（另一套方案） |
| 4 | 「下次再说」 | 本次打开不再提示；**下次打开再提示** | 同一页签内的静默刷新（v5.17）不重复弹 |
| 5 | 自动重启范围 | **所有更新入口统一「成功即自动重启」**（弹窗、设置页在线更新按钮、手机本地 zip） | 否则同一台设备上两种行为；守护模式下设置页按钮本来也会被守护重启 |
| 6 | 我补的文案 | 进度态完成时「更新完成，正在重启……」；失败态「更新失败」+ 原因 +「关闭」按钮；重启后 toast「已更新到 V5.19」；旧 APK 回退「更新完成，请重启 APP 生效（本地数据已保留）」 | 需求未指定的部分，可改 |
| 7 | 手机后台更新的通知 | 更新中：「三战模拟器正在更新」/「下载中 · 45%」→「安装更新中……」；后台完成：「更新完成」/「点击重启应用」；后台失败：「更新失败」+ 原因 | **已确认**（2026-12-19） |
| 8 | 手机在后台时更新完成 | **不自动重启**（Android 10+ 禁止后台拉起界面），改为：常驻通知变为「更新完成，点击重启应用」；用户回到应用时自动重启；点通知则直接重启 | **已确认**（2026-12-19） |

## 一、`app_update.py`：版本号推导 + 本地版本信息 + 检查接口的数据层

- `release_from_message(message)`：正则 `v(\d+)\.(\d+)`（忽略大小写，首个匹配，保留原文数字如 `5.07`）→ `{"version": "V5.18", "notes": …}`；无版本号返回 `None`。规则与 Actions 工作流一致（`ReleaseWorkflowTests` 已锁定该工作流）。
- `clean_release_notes(message)`：折叠空白/换行为一行 → 去掉开头的提交类型前缀（`feat|fix|chore|docs|refactor|test|perf|build|ci|style|revert`，可带 `(scope)`、`!`）→ 若此时以版本号开头则去掉版本号与紧随的分隔符。
- `check_github()`：新增返回 `message_full`（完整提交说明）；其余字段不变（现有测试照旧）。
- `resolve_remote_release(repo, branch)` → `{"sha","date","version","notes"}`：head 提交说明含版本号 → 直接用；否则 `commits?sha=<branch>&per_page=30` 取最近的版本化祖先；仍无 → `releases/tags/latest` 的 `name`/`body` 兜底；都没有则 `version`/`notes` 为空串（弹窗仍可显示，正文退化为不带括号）。
- `local_version_info(code_root)`：`version.json` 的 `version`/`notes`（新格式）优先；没有且 `code_root.parent/.git` 存在 → git 推导（`_git_version_info`：版本化祖先的版本号、说明、提交时间 `version_time`）。返回 `{source, applied_at, commit, version, notes, version_time}`（键按存在与否）。
- `backfill_local_release(code_root)`（**尽力而为**，失败静默）：`version.json` 有 `commit` 但没有 `version` 时，`GET commits/<commit>`（短 SHA 可用，已验证）取该提交说明推导；提交本身无版本号则 `commits?sha=<commit>&per_page=30` 取祖先；成功则把 `version`/`notes` 并写回 `version.json`。用途：**旧安装**（本次升级前的克隆/手机）与「远端 head 是非版本化提交时的更新」补上版本号，之后离线可显示。
- `check_for_update(code_root)`：开发树 → `{ok, update_available: False, dev_tree: True, local}`（**不发网络请求**）；否则 `resolve_remote_release` → `update_available = not _up_to_date(code_root, sha)` → 回填本地版本号 → `{ok, update_available, remote, local}`；任何异常 → `{ok: False, error: 友好文案}`。
- `apply_from_github`：把 `release_from_message(info["message_full"])` 传给 `apply_from_zip(release=…)`（**零额外请求**；head 非版本化时不写版本号，交给下次检查回填）。
- `apply_from_zip(…, release=None)`：`version.json` 新增 `version`/`notes`；**换码后把 `.venv` 从 `code_backup` 搬回新目录**（`backup/.venv` 存在且新目录没有时 rename；失败只告警不中断）。两条换码路径（整体改名 / 子项搬运）都覆盖。
- `android/tools/make_zip.py`：首发 `version.json` 也带 `version`/`notes`（git 推导），新 APK 首次解压即有版本号。

## 二、重启握手：守护不再打断更新，完成后精确重启一次

**`reload_server.py`**（守护父进程）——两个 flag 文件放仓库根（`PROJECT_ROOT.parent`，已 gitignore）：
- `update_hold.flag`：存在且子进程存活 → 本轮**跳过变更比对、不刷新基线快照**（只打印一次「在线更新进行中，暂缓重启……」）。flag 消失后下一轮按旧基线比对 → 文件确实变了才重启。
- `update_restart.flag`：存在 → 删除并**强制重启**（即使 watched 文件没变也重启，保证「数据/配置类更新」同样生效）；同一轮与变更比对合并，只重启一次。
- 守护启动时清理残留 flag；hold 存在但子进程已死 → 视为残留，删除并走正常逻辑。

**`web_server._run_github_update`**（服务子进程）：
- 开头写 `update_hold.flag`；`finally` 删除。
- 成功且 `restart_required`：守护模式（`BATTLE_ARENA_WEB_DAEMON=1`）→ 先写 `update_restart.flag`（`finally` 再删 hold，顺序保证无空窗）→ 守护 ≤1 秒后重启子进程。失败 / 已是最新 → 不写，文件没变守护不重启。
- **非守护模式** → `threading.Timer(1.5, _respawn_web_server)`：延迟 1.5 秒（让页面拿到终态并显示「正在重启」）后 `subprocess.Popen([sys.executable, "-X","utf8","-m","battle_arena","web","--host",host,"--port",port], cwd=仓库根, env+BATTLE_ARENA_WEB_RESPAWN=1)`，随即 `os._exit(0)`。不带 `--open`（页面已开着）。继任进程启动时若带 `BATTLE_ARENA_WEB_RESPAWN=1`，先 `_wait_port_free(port, 15s)`（无 REUSEADDR 的 bind 试探）再绑定，避免与尚未退尽的旧进程抢端口。沿用当前控制台（不脱管：不留无法关闭的后台进程）。
- 已知限制：`start.bat -NoReload` 启动的服务，自重启的继任进程会随启动窗口关闭而被结束——页面超时后提示「请重新运行 start.bat」；默认守护模式与终端手动启动不受影响。

**过渡期说明**：把本功能送到各设备的「那一次更新」仍由旧代码执行（旧守护按 mtime 重启、旧 apply 不写版本号）——升级后页面打开时的自动检查会把版本号回填上；守护父进程要等用户下次运行 `start.bat` 才换成新逻辑。

## 三、接口（`web_server.py`）

- `GET /api/version`：改为返回 `local_version_info(PROJECT_ROOT)`（`{ok, web_mode, version:{source, applied_at, commit, version, notes, version_time}}`），纯离线。
- `GET /api/update/check`（新）：`check_for_update(PROJECT_ROOT)`；远端查询结果做 5 分钟服务端缓存（同机多页签共享，省 GitHub 限额）；`dev_tree` 结果不缓存。出错返回 HTTP 200 + `{ok: False, error}`（与 `/api/update/ping` 同风格，前端统一处理）。
- `/api/update/status`、`/api/update/github` 不变。

## 四、前端（`app.js` / `index.html` / `styles.css`）

**自动检查（打开时）**
- `loadCatalog()` 成功后调用 `autoCheckUpdateOnOpen()`：节流 10 分钟（`localStorage` 时间戳，避免 v5.17 静默刷新与频繁刷新烧配额）；若该远端 SHA 已被「下次再说」（`sessionStorage`）则跳过。
- `GET /api/update/check`：`!ok`（断网/超时/限额/GitHub 不可达）或 `!update_available` → **静默，不打扰**；`update_available` → 显示弹窗。
- 新手教程进行中（`state.tutorial.active`）→ 暂缓，教程结束后再弹。

**弹窗**（独立挂载点 `#update-prompt-root`，z-index 150：盖住普通弹窗、位于 toast 与教程层之下；复用 `.modal-backdrop` / `.modal-panel` 既有响应式样式；蒙版与 Esc 不关闭）
- 待确认态：标题「版本更新」；正文见口径 1；下方一行小字 = 远端更新说明（超宽省略号，悬停看全文）；按钮「现在更新」（主按钮）、「下次再说」。
- 进度态：标题不变，内容换成进度条（复用 `.update-progress` 与现有阶段文字：下载中 · X / Y · N%、更新中 · N%；无总大小时 `is-indeterminate` + 已下载字节）。此阶段无关闭按钮。
- 完成态：「更新完成，正在重启……」。
- 失败态：「更新失败」+ 报错原因 +「关闭」。

**统一更新控制器**（弹窗与设置页「检查并更新（GitHub）」共用，替换现 `startAppUpdateFromGithub` 的轮询段）
- 进度照旧喂 `state.settings.updateState`（设置页卡片与弹窗同步显示）。
- 终态成功 → `localStorage['arena_update_done'] = 1`（重启后弹 toast「已更新到 Vx.xx」，版本号取重启后的 `/api/version`）→
  - 手机壳：有 `SanArenaBridge.restartApp` → 调用自动重启；旧 APK → 回退提示手动重启。
  - 网页：`waitForServerRestart(旧 epoch)`——每秒探 `/api/health`，epoch 变化 → `saveDaemonReloadSnapshot()` + `location.reload()`；60 秒未恢复 → 提示手动重启。轮询期间请求失败（服务正在重启）不算失败；若服务回来但 epoch 没变（被无关重启打断）→ 以 `/api/version` 的 `applied_at` 是否晚于本次更新开始时间判定，否则提示「更新未完成，请重试」。
- 终态失败 → 报错原因。已是最新 → toast「本地已是最新版本，无需更新」。
- 「下次再说」→ 关闭，记 `sessionStorage` 的远端 SHA。
- 更新成功后清除 10 分钟节流（下次打开立即复查）。
- **手机切后台 / 回到前台**（配合 §五 的前台服务）：`updateFromGithub` 只负责启动更新，真正的进度与结果由壳经 `window.__onAppUpdateState(快照)` 推送——快照 `{phase: running|done|failed, stage, done, total, result}`。页面可见时实时推；切后台期间暂停，回到前台时先补发当前快照，弹窗据此从「进度条」恢复，或直接进入「完成 → 重启」「失败」态。进程在后台被杀后重开：新进程本来就加载新代码，由壳的「待显示更新提示」标记补一条 toast。

**设置页「版本」模块**
- 当前版本：`V5.18 · 2026-12-19 20:53:40`（已安装副本取 `applied_at`；开发树取版本化提交时间；无版本号的旧数据回退旧文本，回填后自动变成版本号）。不再出现 `GitHub <sha>`、`首发版本（…）`、`更新包`、`工作区版本（未打包）`。
- 下方小字：由「系统栏诊断：sdk …」改为「当前版本更新说明：…」（一行小字，超长省略号，悬停全文；**手机与网页都显示**）。`getInsetsDebug` 桥方法保留不动，仅不再在设置页展示。
- 版本读取统一走 `/api/version`（手机端同源本地服务，旧 APK 可用）；`getVersion` 桥保留不删。
- 「在线更新」说明文字里的「更新后需重启才能生效」同步改为「更新完成后自动重启」。

## 五、手机壳（`MainActivity.kt` + 新 `UpdateService.kt`）+ APK

**5.1 自动重启桥**：新增 `@JavascriptInterface fun restartApp()`（主线程调用既有 `restartApp()`）；`applyUpdateAsync` 回调透传补充 `already_latest`、`message`、`version_label`。

**5.2 后台更新 = 前台服务（Foreground Service，类型 `dataSync`）**

原理：带常驻通知的前台服务让进程保持「前台」优先级，系统不再限制其网络、也不冻结进程——切应用、回桌面、熄屏都能继续下载与换码。

- **清单**（`AndroidManifest.xml`）新增权限 `FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_DATA_SYNC`（API 34+ 必需）、`POST_NOTIFICATIONS`（API 33+ 通知权限）、`WAKE_LOCK`；声明 `<service android:name=".UpdateService" android:exported="false" android:foregroundServiceType="dataSync"/>`。
- **`UpdateService`**：`onStartCommand` 立即 `startForeground(通知)`（API 29+ 带类型参数，以下用双参；minSdk 24 兼容）→ 独立线程调用既有 Python `apply_from_github(codeDir, Kwarg("progress", sink))`（与 serve 并发安全，只动文件不动已加载模块）→ 进度节流后刷新通知 → 结束撤下前台服务。`START_NOT_STICKY`（进程被杀后不凭空重建——服务里不初始化 Python，只从已启动的进程内发起）。
- **唤醒锁**：更新期间持有部分唤醒锁（`PARTIAL_WAKE_LOCK`，15 分钟超时），防止熄屏后 CPU 休眠让下载读超时（Python 读超时 20 秒）。
- **通知渠道**（API 26+ 必需）：低重要性、静默、`setOnlyAlertOnce`、进行中 `setOngoing(true)`；图标用系统自带的下载/完成图标。文案见口径 7。
- **触发时机**：`AppBridge.updateFromGithub` 改为启动前台服务后立即返回（在用户点「现在更新」的应用前台时刻发起，符合 Android 12+「禁止后台启动前台服务」的限制）。本地 zip 更新与原生菜单路径不走服务（无网络/兜底入口，保持原样）。
- **通知权限**：首次发起在线更新时请求 `POST_NOTIFICATIONS`（不阻塞——被拒时服务照常运行，只是通知不可见）。

**5.3 壳 ↔ 网页的状态通道**（新 Kotlin 单例 `UpdateCenter`）
- 保存当前快照（阶段 / 进度 / 终态结果）与监听器集合；`MainActivity.onResume` 注册并把当前快照推给网页，`onPause` 注销。页面可见时进度同时走既有 `ProgressSink`→`__onAppUpdateProgress`，`__onAppUpdateState` 负责恢复与终态。
- **完成时的分流**（口径 8）：应用在前台 → 推 `done` 给网页，网页调 `restartApp()` 自动重启；应用在后台 → 撤下进行中通知，改发一条「更新完成，点击重启应用」的普通通知（点击 → 带 `EXTRA_RESTART` 启动主界面 → 立即 `restartApp()`），并写入「待显示更新提示」标记；用户自己回到应用 → `onResume` 推 `done` → 网页自动重启。
- **失败**：同样推 `failed`（含原因）；后台时发「更新失败」通知，回到应用后弹窗显示失败态。
- **进程在后台被杀后重开**：`restartApp`/通知点击启动的新进程直接加载新代码；壳在成功时把版本号写进 `SharedPreferences`，网页加载时经桥 `takeUpdateNotice()` 取一次并 toast「已更新到 Vx.xx」。

**5.4 重建 APK**：`versionCode 4` / `versionName "1.3"`（每次发新 APK 必须递增，v5.06 约定），`android/build_apk.ps1`；**需要你覆盖安装**才能获得手机端后台更新与自动重启。旧 APK 上：自动检查、弹窗、进度条照常（热更新），后台更新与自动重启不可用（回退现状）。

**5.5 错误文案**：Python `_friendly_error` 的 errno 103 提示由「请保持前台重试」改为「请确认系统已允许本应用后台运行（手机管家 → 应用启动管理 / 后台活动），或回到前台重试」——装了新 APK 后仍失败，基本是 ROM 的后台权限没放开。

## 六、启动器自愈（`tools/start_web.ps1`）

`Ensure-Venv`：项目 `.venv` 不存在、而 `..\code_backup\.venv\Scripts\python.exe` 存在 → 自动搬回并提示（不再要求重建虚拟环境）。修复已被搬走的现有安装（克隆即此状态）；配合 §一的「换码后搬回」不再复发。

## 七、测试

- `tests/test_app_update.py`
  - `VersionLabelTests`：`release_from_message`（feat/fix/chore 前缀、大小写、`5.07` 保留前导零、无版本号 → None）、`clean_release_notes`（去前缀与开头版本号、折叠换行、不动正文中间的版本号）。
  - `resolve_remote_release`：假 opener 三条路径（head 版本化 / 取祖先 / Release 兜底）与 HTTP 错误。
  - `local_version_info`：新格式 `version.json`、旧格式无版本号、开发树 git 推导（临时 git 仓库）、无 git 无版本号。
  - `backfill_local_release`：短 SHA 查询成功写回、失败静默不改文件。
  - `check_for_update`：落后 / 一致 / 领先 / 开发树不发请求 / 网络错误 → `ok: False`。
  - `apply_from_zip(release=…)` 写入 `version`/`notes`；**`.venv` 换码后仍在项目目录、不在 `code_backup`**（两条换码路径各一）；`apply_from_github` 零额外请求带上版本号。
  - `MakeZipVersionTests` 扩：首发 `version.json` 含版本号与说明。
- `tests/test_web_server.py`
  - `UpdateApiTests`：`/api/update/check` 契约（mock `check_for_update`；5 分钟缓存；`dev_tree` 不缓存）、`/api/version` 新形状。
  - 握手：mock `apply_from_github`，断言运行期间 `update_hold.flag` 存在、结束后删除；守护环境 + 成功 → 写 `update_restart.flag`；失败 / 已是最新 → 不写；非守护 + 成功 → 触发 respawn 调度（mock，不真拉进程）。
  - `_respawn_args` / `_wait_port_free` 纯函数与端口探测。
  - 守护：临时项目跑真实守护——hold 存在时改 watched 文件不重启；hold 撤销 + restart flag → 恰好重启一次；残留 flag 启动时被清理。
  - errno 103 文案调整后同步 `test_friendly_error_errno_semantics` 的断言。Kotlin 侧无单元测试环境，以 APK 构建通过（清单合并、Service/UpdateCenter 编译）为准。
- 全量回归：基线 1800（1798 通过 + 2 跳过）不得引入新失败；`validate_skills.py --counts` 同步计数。

## 八、文档

`battle_arena/README.md`（守护模式节：握手与自动重启；手动启动节的限制）、`WEB_UI_PLAN.md`（§7.1 设置模块、§8.2 API：`/api/version` 新形状 + `/api/update/check`、§10 测试与验收）、`APK_SHELL.md`（权限清单、`UpdateService` 前台服务与 `UpdateCenter` 状态通道、桥方法 `restartApp`/`takeUpdateNotice`、自动检查流程、versionCode 4）、`手机端说明.md`（打开自动检查、后台更新与通知、ROM 后台权限指引：手机管家 → 应用启动管理/后台活动）、`项目阅读指南.md`（版本行、`app_update.py`/`reload_server.py`/`web_server.py` 行、测试表与计数）、`AI协作日志.md`、根 `.gitignore`（两个 flag）。零战法/引擎改动，不涉及 CUSTOM_SKILLS 与 `--counts` 的战法数。

## 九、验证

1. 单测全绿 → 全量回归 → `--counts` 全 OK。
2. **内置浏览器实测**（只用 ZCode 内置浏览器，不带 `--open`）：
   - F: 开发树真实服务：打开**不弹窗**（`/api/update/check` 返回 `dev_tree`）；设置页显示「V5.19 · <版本提交时间>」+「当前版本更新说明：…」。
   - mock 接口驱动（页面内替换 fetch，不依赖外网）：弹窗文案与布局（横屏 + 竖屏视口）、「现在更新」→ 进度条 → 重启 → toast；失败态；「下次再说」后同页签刷新不再弹；教程进行中暂缓。
   - 守护握手：临时目录起真实守护 + 假更新，确认 hold 期间改代码不重启、完成后恰好重启一次。
3. **克隆实例真实闭环**（推送后）：旧 UI 更新到 v5.19 → 重启克隆服务 → 打开自动检查回填版本号、设置页显示 `V5.19`；再推一个后续提交 → 打开克隆弹出「版本更新」→「现在更新」→ 进度条 → 自动重启 → 页面原地刷新 + toast「已更新到 V5.19」；`code_backup` 无 `.venv` 残留、项目目录 `.venv` 在位、`general_data.json`/立绘保留。
4. 手机端：热更新部分请你实测（打开弹窗、进度、设置页）；覆盖安装新 APK 后验证：
   - 自动重启：前台更新完成 → 自动重启 + toast「已更新到 Vx.xx」；
   - **后台更新**：点「现在更新」后切到其他应用 / 回桌面 / 熄屏，更新继续完成（通知栏显示进度）；后台完成 → 「更新完成，点击重启应用」通知；回到应用 → 自动重启；点通知 → 直接重启；
   - 后台失败 → 通知与回到应用后的失败态都显示原因；本地数据（养成/队伍/拓印/立绘）保留。

## 收尾

- commit：`feat: v5.19 打开时自动检查更新——版本更新弹窗（版本号 + 更新说明 + 进度条 + 自动重启）+ 手机前台服务后台更新 + 当前版本显示版本号 + 守护重启握手 + .venv 随更新保留` + push。
- 记忆：新增 v5.19 记忆（三端重启方式、前台服务后台更新、握手机制、`.venv` 隐患）；更新 `v507-update-version-check`（版本号展示层说明）。

## 风险与不做

- GitHub 未认证限额 60 次/小时/IP：每次打开 1–2 次请求（回填再多 1–2 次、仅一次），10 分钟节流；超限静默，设置页手动更新不受影响。
- 国内网络 GitHub 不可达时自动检查静默失败——弹窗不出现，手动入口照旧（v5.05 的直连与错误文案沿用）。
- 手机后台更新的边界：前台服务 + 唤醒锁覆盖「切应用 / 回桌面 / 熄屏」的常规场景；设备长时间熄屏且静止进入深度省电（Doze）、或 ROM 的「应用启动管理/后台活动」未放开时，仍可能被系统中断——失败后回前台重试即可，文案会给出后台权限指引。旧 APK 没有后台更新能力。
- Android 15 起 `dataSync` 类前台服务每 24 小时累计限时 6 小时，对几分钟的更新无影响。
- 更新说明取自提交标题，偏技术、可能较长：单行省略 + 悬停全文。
- 不做：diff/补丁包、强更、版本回退界面、手写说明文件（除非口径 3 改选）、原生菜单与本地 zip 更新的后台化。
- 过渡期那一次更新仍由旧守护逻辑处理（见 §二末）。

## 执行记录

**2026-12-19 执行完毕，全量 1830 全绿（+30 用例）。**

- **§一**：`app_update.py` 新增 `release_from_message`/`clean_release_notes`/`resolve_remote_release`（head→30 提交内版本化祖先→Release 兜底）/`_git_version_info`/`local_version_info`/`backfill_local_release`（短 SHA 查 GitHub + 祖先、失败静默）/`check_for_update`（开发树不发请求、落后或无版本号时回填一次、网络错误 ok=False）；`check_github` 加 `message_full`；`apply_from_zip(release=…)` 落盘 version/notes + `_restore_venv` 换码后从 backup 搬回 `.venv`（rename 优先、复制降级）；`apply_from_github` 用 head 说明零额外请求带版本号；`make_zip.py` 首发包带 version/notes（git 推导，规则内联——Actions 裸环境不 import 包）；errno 103 文案改后台权限指引。
- **§二**：`reload_server.py` 增 `update_hold.flag`（存在且子进程活→跳过比对不刷新基线，只提示一次；子进程已死视为残留清掉）与 `update_restart.flag`（删除并强制重启一次，与变更比对合并只重启一次），启动清理残留。`web_server.py`：`_run_github_update` 开头写 hold、成功且需重启时守护模式先写 restart 再删 hold（无空窗）；非守护模式 `threading.Timer(1.5)` → `_respawn_web_server`（Popen 继任带 `BATTLE_ARENA_WEB_RESPAWN=1`、不带 `--open`）+ `os._exit(0)`；`serve()` 记录 `_SERVING_SERVER`、respawn 环境先 `_wait_port_free(port, 15s)`。
- **§三**：`/api/version` 改返回 `local_version_info`（纯离线）；新增 `GET /api/update/check`（5 分钟缓存；`dev_tree` 与 `ok=False` 不缓存；出错 HTTP 200 + ok=False）。
- **§四 前端**：`#update-prompt-root`（z-index 150）+ `state.updatePrompt/serverStartedEpoch`；`afterFirstCatalog`（`arena_update_done` 重启落点 toast「已更新到 Vx.xx」+ 手机 `takeUpdateNotice` + 自动检查）；`autoCheckUpdateOnOpen`（10 分钟 localStorage 节流 + dismissed sha + 教程暂缓）；`renderUpdatePrompt` 四态（confirm 逐字文案 / progress 共用 `renderUpdateProgressBar` / done「更新完成，正在重启……」/ failed 原因+关闭）；`startGithubUpdateFlow(source)` 统一入口（弹窗与设置页，`handleAppUpdateResult` 按 source 分流）；`waitForServerRestart`（epoch 或 version.commit 变化 → 快照+reload；60 秒超时提示）；`__onAppUpdateState`（手机 UpdateCenter）；`initDaemonReloadWatch` 记录 epoch（不限守护）；设置页统一走 `/api/version`（手机 fetch 失败回退桥）、`formatVersionInfo` 版本号+时间（ISO 美化为 `YYYY-MM-DD HH:MM:SS`）、小字「当前版本更新说明：…」（替代系统栏诊断行，桥保留）、在线更新说明改「更新完成后自动重启」。
- **§五 手机壳**：`UpdateService.kt`（前台服务 dataSync：常驻通知进度/完成/失败三态 + 15 分钟部分唤醒锁 + `START_NOT_STICKY` + `Kwarg("progress", sink)` 铁律沿用 + 完成写 SharedPreferences 一次性提示 + `EXTRA_RESTART` 通知点击重启）；`UpdateCenter.kt`（快照单例，主线程分发）；`MainActivity`：onCreate 读 EXTRA_RESTART 直接 restartApp、onResume/onPause 注册/注销监听并推 `__onAppUpdateState`、桥 `restartApp`/`takeUpdateNotice`/`updateFromGithub`（改启动服务 + 通知权限请求）、`applyUpdateAsync` 透传 already_latest/message/version_label、删失去调用者的 ProgressSink；Manifest 四权限 + service 声明；versionCode 4/1.3。
- **§六**：`start_web.ps1` Ensure-Venv 开头检测 `code_backup\.venv` 自动搬回。
- **§七**：`test_app_update` +21（VersionLabel/ResolveRemoteRelease 假 opener 三分发/LocalVersionInfo 含临时 git 仓库/Backfill 三路/CheckForUpdate/ApplyReleaseAndVenv 两条换码路径/ApplyFromGithubRelease 零额外请求/MakeZip 扩/errno 文案）；`UpdateApiTests` +9（version 新形状、check 契约与缓存、握手 flag 成功/失败/已是最新、`_respawn_args`+`_wait_port_free`、守护集成 hold 暂缓 + restart 强制）。全量 1830 = 1828+2 跳过全绿；`--counts` 全 OK；用户数据三文件 md5 不变。
- **§九 验证（已做）**：curl——`/api/version` = V5.18+说明+提交时间、`/api/update/check` = dev_tree 不弹；IAB——开发树打开不弹、设置页 `V5.18 · 2026-12-19 20:53:40` + 更新说明小字 + 「更新完成后自动重启」、mock 注入（替换 fetch + 调 `autoCheckUpdateOnOpen`）→ 弹窗文案逐字正确（含 V5.19 与说明小字、「现在更新/下次再说」）→ 点「现在更新」→ 进度态 → mock 序列终态 + health epoch 变化 → 自动 reload 原地刷新。**测试坑**：①`/api/update/check` 缓存测试须重置模块级 `_UPDATE_CHECK_CACHED`；②守护集成测试的假子进程 `__main__.py` 必须在守护 Popen **之前**就位（缺失→首子进程启动失败走 `_FAILED`→hold 被当残留清掉）；③`reload_server._flag_path` = 项目根的 **parent**——临时项目结构 root/battle_arena 两级，flag 要写在 `root.parent` 而非 root；④status 端点终态断言用 `result` 键不是 `ok`。
- **§九 验证（收尾后做）**：克隆端到端（旧 UI 拉到 v5.19 → 重启克隆服务 → 自动回填版本号 → 再推后续提交 → 打开弹「版本更新」→ 现在更新 → 进度 → restart flag 自动重启 → 刷新 + toast；`.venv` 在项目目录、backup 无残留）；APK 构建 versionCode 4。
- **§八**：README（守护握手 + 自动重启 + 功能条目 + 手动启动限制 + 计数 1830）、WEB_UI_PLAN（7.1/8.2/10.1）、APK_SHELL（v5.19 节：自动检查/前台服务/权限/UpdateCenter/versionCode 4）、手机端说明（用户视角全重写设置页节 + 日常更新工作流）、阅读指南（版本行/用例数 1830/reload_server/web_server 行）、AI 协作日志、根 .gitignore（两 flag）。
- **收尾**：commit `feat: v5.19 打开时自动检查更新——版本更新弹窗（版本号 + 更新说明 + 进度条 + 自动重启）+ 手机前台服务后台更新 + 当前版本显示版本号 + 守护重启握手 + .venv 随更新保留` + push；记忆 v519 更新为已实施。

## 追加：v5.20 下载加速（2026-12-20，同会话延续）

用户报告克隆更新中断 + 直连太慢，要求找镜像/加速站。

- **镜像实测（2026-12-19/20，全部不可用或慢于直连）**：gh-proxy.com 16KB/12s、ghfast.top 0B、gh-proxy.net 195B（错误页）、ghproxy.cn 7KB/10s、gh.ddlc.top 17B、gh.moeyy.xyz 0B。结论：`DOWNLOAD_MIRRORS: tuple = ()` 留空默认直连，代码支持前缀拼接（镜像 URL = `前缀 + 原始 URL`），日后镜像可用填常量即生效，重试时轮换。
- **方案（并行分块 + 断点续传 + 重试）**：Release 资产（manifest 有 `zip_size_bytes`）→ `_download_parallel`：6 块并行（`_DOWNLOAD_WORKERS=6`，chunk=ceil(total/6)）、目标文件预分配 truncate(total) 后各块 `r+b` seek 偏移写、`threading.Lock` 聚合进度（done 单调、total 真实）、任一块重试耗尽则整体失败；`_download_range` 块内 Range 断点续传 + `_DOWNLOAD_RETRIES=6` 次重试（backoff 1/2/4/8/16/30s、`urls[min(attempt, len-1)]` 先镜像后直连、服务器忽略 Range 返回 200 时重置块首）；完成后统一大小 + SHA-256 双校验。codeload（无总大小）→ `_download_single_stream` 单流重试（Content-Length 作 total，"ab"/"wb" 按 done 切换）。
- **克隆实测**：81.8MB 单流 ~33KB/s → 并行 ~147KB/s（≈4.5 倍，未到 6 倍=服务端每连接限速）；此前中断的 52.4MB 包被大小校验正确拒绝（保护逻辑验证过一次真事故）。
- **修的真 bug**：并行初稿块内读到响应 EOF 为止、不按块边界截断——Range 响应从块首延伸到文件尾，6 块会越界互写同一文件（竞态腐败）。改为 `resp.read(min(_DOWNLOAD_BLOCK, end - offset))`。
- **语义变化**：截断响应从「大小校验失败」改为「连接中断」进重试（重试耗尽报「下载更新包失败（重试 N 次后仍中断，最后错误：connection closed at X < Y）」）；「更新包大小校验失败」文案保留给完成后的大小复核（更大数据/单流路径）。
- **测试**：`test_app_update` 68→72（`ParallelDownloadTests` 4 用例 + `_FakeOpener` 升级 Range/206 + 3 个既有用例适配：manifest 命中断言改「manifest → 全部 release zip」、截断改判重试、patch `_DOWNLOAD_RETRY_BACKOFF=(0.0,)` 消 61s 睡眠——套件从 67s 回到 5s）；全量 `Ran 1836` = 1834+2 跳过全绿。
- **收尾**：README（功能行 + 1836）、阅读指南（版本行/计数/`app_update.py` 行 + 测试节）、AI 协作日志 v5.20 条目；commit `feat: v5.20 下载加速——Release 资产 6 块并行 + 断点续传 + 自动重试（公共镜像实测全部不可用，DOWNLOAD_MIRRORS 留空直连）`。

### v5.20 追记：镜像采用（用户提供的两个清单页）

用户提供 zachthinking.github.io（2026-12-12 实测榜）与 freevaults.com（历史表）两页 → 对 12 个候选用真实 Release 资产 2MB Range 逐一实测：

- **采用**：`xsadwsd.kdns.fr`（291KB/s 持续 8MB）、`github.ednovas.xyz`（233KB/s）——均支持 Range/206、manifest 与直连逐字节一致。设为 `DOWNLOAD_MIRRORS` 默认值。
- 不采用：fastgit.cc（83KB/s 且 1MB 后停滞）、tvv.tw / imciel / moeyy.cn / homeboyc / ur1.fun（≤6KB/s 或 0）、bgithub.xyz / ghp.ci / 99988866（连不上）。
- **安全口径**：manifest 始终直连取（防镜像配假清单配假包）；zip 下载后仍过 manifest 的大小 + SHA-256 双校验。
- **worker 错开**：`_download_range` 加 `url_offset`，`_download_parallel` 各块 `index % 镜像数` 起步——6 块 3/3 分摊到两镜像，直连永远兜底在末位；单镜像时退化回原行为（全部先打镜像）。
- **克隆 E2E（镜像版）**：81.5MB / ~160s ≈ 510KB/s 均值（前 60s ~890KB/s；尾段一块卡慢源靠轮换重试自愈）≈ 原 v5.19 单流的 15 倍；换码 → respawn → version.json 回写 → 用户数据保留全验证。
- 测试：`ParallelDownloadTests` 第 5 用例（双镜像 3/3 分摊 + 直连零触碰）；`ReleaseAssetDownloadTests._apply` 固定空镜像（本类测路由语义）。全量 `Ran 1837` = 1835+2 跳过全绿。

### v5.21 追记：Gitee 镜像 + 下载测速择优（2026-12-20）

用户提出项目传 Gitee（https://gitee.com/paul-duray/San_simulator）、每次更新哪个快用哪个。实测：

- `repository/archive.zip?ref=xxx` 源码归档：匿名一律 404（Gitee 登录墙，hutool 对照同样 404，浏览器 UA 无效）→ 不可用。
- `archive/refs/heads/main.zip` 分支归档：404 → 不可用。
- **`archive/refs/tags/<tag>.zip` 标签归档：匿名可下**，302→`repository/blazearchive/<tag>.zip?Expires&Signature` 签名 CDN，>2MB/s（≈镜像聚合 4 倍）；忽略 Range → 只能单流。
- 同步方案（用户定）：**git 双推**——`git remote set-url --add --push origin` GitHub + Gitee 两个 push URL，一次 `git push` 推两边；前提 = 本机 SSH 公钥加到 Gitee 账号（待用户操作）。
- **发布协议**：版本化提交打 `u-<短SHA12>` 不可变标签 + `git push --follow-tags`（标签随 git 数据同步到 Gitee；漏打只丢加速不坏事）。

实现（app_update.py）：
- `GITEE_REPO = "paul-duray/San_simulator"` 常量（置空禁用、探测也不做）。
- `_gitee_tag_url(repo, sha)` / `_codeload_url(...)`（从 download_github_zip 提出）。
- `_probe_rank(targets)`：并行拉前 128KB（Range）计时，按秒/字节升序，404/超时剔除。
- `_download_zip`/`download_release_zip`/`download_github_zip` 加 `urls` 显式源列表（原样使用不做镜像展开）。
- `apply_from_github` 编排：manifest 恒直连 → 探测 [gitee 标签归档 + 镜像×2 + 直连]（manifest 未就绪时 gitee + codeload）→ Gitee 赢则单流下载（标签不可变 = 内容即验证过的提交；zip 仓库根布局 `_locate_project_prefix` 兼容；失败落 GitHub 通道），否则按探测名次排源走并行 + SHA。
- 测试：`GiteeSpeedSelectionTests` 5 用例 + `_SlowFakeOpener`（延迟/断流）；`VersionCheckTests` 假下载补 `urls` 形参；`ReleaseAssetDownloadTests._apply` 禁用 Gitee。全量 `Ran 1842` 全绿。

克隆第三次真实事故（v5.20 代码）：更新触发时 manifest 获取瞬时失败 → `_release_manifest` 容错 None → codeload 单流 ~177KB/s 下 ~120MB 仓库根包成功应用——回退链路自愈。

待办：用户把 SSH 公钥加到 Gitee 后——`git push` 补推 Gitee + `u-` 标签 → 实测 Gitee 标签归档匿名速度 + 克隆端到端走 Gitee。

### v5.21 追记二：Gitee WAF 实测、三处修复与端到端闭环（2026-12-20）

- 用户加 SSH 公钥 → 双推全通（Gitee 38785f1→7e12ec5 + 标签）。
- **标签归档实测（我们的仓库）**：142.4MB / 15.7s ≈ **8.9MB/s**（curl 侧）；zip 布局 `San_simulator-u-<短SHA>/` 仓库根结构 ✓。
- **首次克隆 E2E 失败 → 定位 Gitee WAF**：下载到 46KB 报「不是 zip」——归档入口按 UA 白名单放行签名 blazearchive CDN：`curl/*` 通过；Python-urllib、自定义 UA、裸 Mozilla 伪装（curl -A）全部被 302 到未签名 `repository/archive/` 登录墙 HTML。且拦截页秒回，测速探测会把它当「最快源」（恶性放大）。
- **三处修复**：①`_DOWNLOAD_UA = "curl/8.9.1"`（`_open_range` + `_probe_rank` 统一）；②`_probe_rank` 要求首两字节 `PK` 才计入；③单流文件起点首块校验 PK，非 zip 立即 UpdateError（内容错误非瞬态、不烧重试退避、直接落下一通道）。
- **修复后 E2E**：克隆探测选中 Gitee（total=0 单流）→ **142MB / ~14s ≈ 10MB/s** → 换码 7e12ec5 → respawn → 用户数据 md5 不变；克隆经 Gitee 通道自身拿到含测速择优的代码（通道自举）。
- **发布协议修订**：每次 push 都打 `u-<短SHA12>` 带注释标签（Action 每次 push 都重发 Release，head 无标签则该次更新探测不到 Gitee 源——丢加速不坏事）。
- 测试：`test_app_update` 78→80（探测剔除非 zip 载荷、单流首块非 zip 立即失败不重试）；全量 `Ran 1844` 全绿。

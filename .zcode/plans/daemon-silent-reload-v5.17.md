# v5.17：守护刷新不弹新页——重启后台进程时静默刷新已打开的页面

> 计划批准：2026-12-19。承接 v5.16（`branch-overrides-nesting-and-trigger-merge-v5.16.md`）。

## Context

用户找到了 Edge 不断弹新页的根因，读代码证实：`reload_server.py`（`--reload` 守护模式）里**注释写的正是目标行为**（L83-84「只在第一次启动时打开浏览器，重启不再弹页」），但实现有 bug——`--open` 被拼进固定不变的 `child_args`，之后每次代码更新重启子进程都带着它，子进程里 `web_server.serve()` 就执行 `webbrowser.open(url)`（`web_server.py:804-805`）→ 用户机器上每次后端代码变动都弹一个 Edge 新页面并抢前台。启动脚本 `tools/start_web.ps1` 默认就是 `--reload --open`（L376-377）。

**目标（用户原话归纳）**：
1. 守护模式继续在后端代码更新时重启进程（防数据过时）——保留；
2. 不再新开网页——修复 `--open` 只在首次生效；
3. 已打开的页面**原地静默刷新**（不弹前台）——页面自己检测「后端已重启」后 `location.reload()`：刷新已存在页签，不开新页、不抢前台。

首次启动仍打开一次浏览器（`start.bat` 双击后的行为不变）。

## 一、`reload_server.py`

1. `--open` 只给第一次 spawn（对齐既有注释本意）；
2. 子进程 env 加 `BATTLE_ARENA_WEB_DAEMON=1`（health 暴露守护模式）；
3. 顺带监控前端文件：`scan_snapshots()` 补扫 `battle_arena/web/` 的 `*.js/*.css/*.html`（`code_staleness` 过期扫描不动）；
4. 重启打印文案补「已打开的页面将自动刷新」。

## 二、`web_server.py`

`/api/health` 增加：
- `"daemon": os.environ.get("BATTLE_ARENA_WEB_DAEMON") == "1"`；
- `"server_started_epoch": code_staleness.LOADED_AT`（float；现有 `server_started_at` 是 HH:MM 文本且只在代码过期时出现，不能用于重启检测）。

## 三、`app.js`

守护刷新监听（约 30 行 + 快照恢复）：
- 启动 fetch `/api/health`，`daemon` false 直接返回（普通模式 / 手机端不轮询）；
- daemon true 每 2 秒轮询；`server_started_epoch` 变化 → 存布阵快照到 sessionStorage → `location.reload()`；
- 快照复用 `lineupFingerprint()` 的序列化形状（每槽 `{uid, troops, troopType, carried, inherentSkillUid, level}`）+ `state.teamTroopType` + 种子输入值；
- 启动恢复：按 L2717-2725 上将字段结构逐槽重建（`generalForUid` 解析，解析不到留空），恢复队伍兵种与种子，删除快照键；战报结果不保留。

## 四、测试（`tests/test_web_server.py`）

- health 契约：默认 `daemon == false`、`server_started_epoch` 正 float；patch env 后 `daemon == true`；
- 守护进程：首次 spawn 含 `--open`、重启后的 spawn 不含且带 env 标记；
- `scan_snapshots` 检测 `web/app.js` 变化。

## 五、验证

1. `test_web_server.py` 全绿 → 全量回归（基线 1788，skipped=2）。
2. 浏览器实测（只用 ZCode 内置浏览器，不带 `--open`）：`--reload` 启动 → `health.daemon == true`；`os.utime` 触碰 `.py` → 页面原地刷新（window 标记消失证明）、`tabs.list()` 数量不变、无 Edge；布阵保留；触碰 `web/app.js` 同样触发；普通模式 `daemon == false` 且不轮询。
3. `validate_skills.py --counts` 全 OK。

## 六、文档与记忆

README（--reload 说明）、WEB_UI_PLAN、阅读指南（v5.17 版本行 + 用例数）、AI协作日志；记忆 `web-ui-testing-zcode-iab` 根因结案 + 新 v5.17 记忆。

## 收尾

commit：`fix: v5.17 守护模式重启不再弹新页面——修复 --open 每次重启生效的 bug，改为已打开页面原地静默刷新（布阵快照保留）`。

## 执行记录

### 1. 落地（2026-12-19）

- `reload_server.py`：`spawn(*, open_browser_once=False)`——`--open` 只随第一次子进程；子进程 env 带 `BATTLE_ARENA_WEB_DAEMON=1`；`_scan_directory` 抽出后，缺省扫描并入 `battle_arena/web/` 的 js/css/html（显式传 roots 的调用方仍只扫 `.py`，既有快照测试不受影响）；重启打印改为「网页服务已重启，已打开的页面将自动刷新。」（既有守护测试断言的子串「网页服务已重启」仍命中）。
- `web_server.py`：`/api/health` 增加 `daemon`（请求时读环境变量）与 `server_started_epoch`（`code_staleness.LOADED_AT` float）。
- `app.js`：`lineupFingerprint` 的内联序列化抽成 `lineupSlotData`（指纹与快照共用）；新增守护刷新监听（`daemon` 为 true 才每 2 秒轮询；`server_started_epoch` 变化 → `saveDaemonReloadSnapshot()` → `location.reload()`）与启动恢复（`restoreDaemonReloadSnapshot` 在 `loadCatalog` 的 `indexCatalog()` 之后、`render()` 之前调用；按上场字段结构逐槽重建，解析不到的槽留空；种子经 `state.battleSeed` 回填输入框）。

### 2. 执行中修正

1. 守护 spawn 测试首次运行在临时目录清理时 PermissionError——常驻假子进程占着临时目录当 CWD；收尾补「写 stop 文件后等两个 `done_*` 标记出现」再退出 with 块。
2. 阅读指南 / 日志补丁后 `--counts` 报 README 用例数漏改（1788 → 1792），补上后全 OK。

### 3. 验证

- `test_web_server`：32 全绿（+4：health 契约、daemon 环境跟随、前端文件检测、守护 spawn 只首次 `--open` 且带环境标记）。
- 全量：`Ran 1792 tests`，1790 通过、2 跳过，全绿（1788 + 4）。
- `validate_skills.py --counts` 全 OK（战法数据零改动）。
- **内置浏览器实测**（守护 `--reload --port 8300`，复用既有页签、全程 1 个页签）：
  - health：`daemon: true`、`server_started_epoch` 1797681345.45；
  - 布阵 A0=曹操（真实选将弹窗）+ 种子 20261219 + window 标记 → `os.utime` 触碰 `recovery_observer.py` → 进程重启（epoch 1797681376.01）→ 页面**原地刷新**：标记消失、曹操（兵力 10000）与种子完整保留、页签数 1、无任何新窗口；
  - 触碰 `web/styles.css` → 同样触发（页面 `performance.timeOrigin` 对齐新进程 epoch 1797681406.14），布阵仍保留；
  - 普通模式（不带 `--reload`）：`daemon: false`；页面停留 23 秒仅 1 次 health 请求（启动 fetch，无轮询；后台服务 stdout 有缓冲，用页面 `performance.getEntriesByType('resource')` 计数）。


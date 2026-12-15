# 网页端 GitHub 更新 + 双实例端口段 + 手机端更新修复（v5.06）

> 2026-12-14 用户批准执行。手机更新不可用（红 ✕ + 进度恒 0）→ 修 UI/进度
> /版本对齐三处；PC 网页端新增 GitHub 更新通道；主项目 F:\game\san simulator
> 与克隆 D:\'san simulator'-clone 端口分段；克隆只改更新功能，其余全走在线
> 更新实测闭环。已裁决：push 范围 = 全部工作区（含立绘）。

## 改动 1：端口段

`web_server.py` 新增 `resolve_port(explicit=None)`：显式端口直通（手机 8000、
测试 0 不受影响）；未指定时按项目根目录名选段——根名以 `-clone` 结尾 →
8700-9000，否则 8300-8500；逐端口 socket.bind 试探（不设 REUSEADDR），全占
则逐字打印 `计划的端口段（{lo}~{hi}）无可用端口，请清理后台进程再尝试运行程序`
并退出。`serve/create_server` port 默认 None；`__main__.py --port` 默认 None；
`reload_server.run_with_reload` 接 None 守护内 resolve；`start_web.ps1` 删
Resolve-Port 与 8000 默认（不传 --port 让段选，-Port 显式仍透传）。

## 改动 2：网页端 GitHub 更新

后端（web_server.py）：模块级 `_UPDATE_STATE` dict + threading.Lock；
`GET /api/version`（read_version）；`GET /api/update/ping`（ping_github 同步）；
`POST /api/update/github`（幂等 daemon 线程跑 apply_from_github(progress=收集器)，
先 os.chdir 防目录锁）；`GET /api/update/status`（快照 running/stage/done/total/
ok/message/restart_required）。

前端（app.js）：无桥时在线更新卡渲染同一套控件——测试走 /api/update/ping、
更新走 POST + 500ms 轮询 status，喂同一 updateState 状态机；版本卡无桥走
/api/version；有桥仍走 SanArenaBridge。

## 改动 3：手机端修复

① 符号：downloading/applying 用绿勾 is-ok（旋转圈仅 connecting）；
② total<=0 时阶段文字「下载更新包 · 已下载 12.3 MB」+ indeterminate 条
（ProgressSink 节流按字节增量）；
③ versionCode 1→2 / versionName 1.1：MainActivity SharedPreferences 记
last_code_version，与当前 versionCode 不一致 → 保护性重建（数据回填）。

## 改动 4：git 首推与工作流

删 0 字节垃圾（官方阵容图识别（2026-12-12、属性为、battle_arena/nul）；
.gitignore 追加 .zhanlu/；git add -A + commit + push；此后每轮任务收尾
commit+push（clone 靠它拉取）。keystore/.venv 已 gitignore。

## 改动 5：克隆应用与端到端

push 后复制更新功能文件到 D:/'san simulator'-clone/（web_server.py、
__main__.py、reload_server.py、app_update.py、web/ 三件、start_web.ps1、
tests）——clone 不跑 git；克隆靠在线更新拉取后续一切改动。

## 验证

单测（resolve_port 段判定/占满文案、新端点、假 apply_from_github 状态机）+
全量 + counts；IAB 双实例（主 8300 段/克隆 8700 段）走通更新 UI；主项目 push
可见小改动 → 克隆网页更新 → 重启验证生效（闭环）；段耗尽文案；APK
versionCode 2 重建 → 手机首启对齐 + 实测在线更新。

## 文档

APK_SHELL.md、手机端说明.md、WEB_UI_PLAN Phase 23、阅读指南附录 E、本计划
执行记录、记忆；此后每轮 push 同步。

## 执行记录

2026-12-14 执行完毕。

1. **git 首推**：新建根 .gitignore（.zhanlu/、__pycache__/、.web-cdp.pid 等）
   + `git rm -r --cached .zhanlu`；删 0 字节垃圾三件；`git add -A` 提交
   8472d2f（全工作区含 4 立绘/图标/gradle-wrapper）并 push；v5.06 提交
   fcd515e push。
2. **端口段**：`resolve_port`（PROJECT_ROOT.parent.name 判段——坑：两级
   battle_arena 同名必须用 parent）+ serve/create_server port=None 默认 +
   `__main__.py --port` None + reload_server None 不传 --port +
   start_web.ps1 删 Resolve-Port/8000 默认（-Port 显式仍透传）。
3. **网页端更新**：`_UPDATE_STATE`+`_UPDATE_LOCK`+`_WebProgressCollector`+
   `_run_github_update`（os.chdir 防目录锁）；4 端点；status 端点 result
   单列（快照 ok 覆盖外层 ok 字面量的坑——POST/status 两处都改
   `{"ok": True, "running": …}` 显式构造）。
4. **前端**：webVersion 状态 + /api/version 版本卡（空→工作区版本）；
   更新卡无桥渲染同一套控件（fetch ping / POST+500ms 轮询，喂同一
   applyUpdateProgressPayload）；glyph 修复（连接成功即绿勾）；fmtUpdateBytes
   无 Content-Length 字节显示。
5. **手机端**：versionCode 2/1.1；MainActivity SharedPreferences
   last_code_version 不一致→保护性重建；APK 重建（BUILD SUCCESSFUL）。
6. **测试**：test_web_server +7（version/status 初始态/full flow mock 真
   模块/幂等/段选/占满文案）；全量 `Ran 1555` = 1551+2跳+2 既有失败；
   counts 全 OK（1555）。
7. **双实例端到端**：主实例落 **8300**、克隆落 **8700**（根名 '-clone'
   判定生效）；克隆网页 POST 更新→**真实下载 GitHub**（codeload ~54KB/s，
   status done 字节从 786KB 递增至 17MB+）；IAB 打开克隆设置页点「检查并
   更新」→ 幂等接入进行中任务，UI 断言 `downloading | 下载更新包 ·
   已下载 7.8 MB | is-indeterminate | 绿勾 is-ok`——手机症状（红叉+恒 0%）
   的 UI 根因在真数据下验证已修。下载完成后重启克隆实例验证 github 版本
   （结果见下方补记）。

### 补记：克隆更新终态与重启验证

第一次真实更新（v5.06 代码）在解压阶段失败：「更新包缺少
battle_arena/web_server.py」→ **v5.06b**：codeload 仓库 zip 是三层结构
（仓库根/项目目录/包），旧 `_locate_project_prefix` 只剥仓库根一段；改为以
`battle_arena/web_server.py` 实际位置定前缀（扁平 0 段/仓库根 2 段），旧测试
夹具少造一层已改真实层级。推送 0f2f4a4。

第二次真实更新在换码 rename 失败：`[WinError 32] battle_arena →
code_backup`。二分定位（进程内分段/启动即锁/矩阵/子树探测）→ **v5.06c**
双因：①**启动器控制台（bash/PowerShell/cmd）的 CWD 停在项目目录**——
Windows 拒绝改名任何进程的 CWD 目录，python 内 chdir 管不了父进程
（start_web.ps1 改 Set-Location 仓库根 + PYTHONPATH 解析包；serve() 启动
即 chdir 仓库根）；②**整体改名失败 → `_swap_by_children` 子项搬运兜底**
（实测子项改名不受父目录锁影响，语义等价换码，保护清单/回滚不变）。
推送 8e3f4b8。

**第三次更新成功**：45 秒下载+应用（网络快时），`result: true`；重启克隆
服务后 `/api/version` = `{"source":"github:8e3f4b883b39…","commit":
"8e3f4b883b39"}`，健康 110 武将/159 战法，`general_data.json` 本地数据保留、
backup 轮换正常——**端到端闭环达成**（用户方案验证成立：克隆仅带更新
功能文件起步，其余全部经 GitHub 在线更新获得）。

教训：①Windows 改名目录的锁在「任何以其为 CWD 的进程」上，启动器与
被启动程序都要挪 CWD；②换码必须有子项搬运兜底；③假夹具与真实打包层级
差一层是解压类 bug 的经典来源——用 `git archive --prefix` 本地秒造同构
zip 复现，省一轮 35 分钟下载。

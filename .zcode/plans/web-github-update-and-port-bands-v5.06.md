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

（待补）

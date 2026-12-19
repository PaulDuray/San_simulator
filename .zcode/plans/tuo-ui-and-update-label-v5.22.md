# v5.22：拓印弹窗改版 + 自己拓印不可携带 + 设置页版本模块（Gitee 测试/进度源标注）+ 拓印文件本地化

计划日期：2026-12-20。批准稿与执行记录见同目录历史计划惯例。

## 背景

用户要求修正两组问题后实测 Gitee 更新：①拓印弹窗固定渲染 8 个空框、不可滚动、操作后视图重置、点已拓框无详情、说明文字更换，并新增「武将不能携带自己的拓印战法」限制；②设置页更新说明小字截断（缩小字体+弹性高度）、加「测试 Gitee 连通性」按钮、主按钮改名「检查并更新」、进度条加「正在从xx（GitHub/Gitee）下载更新：」前缀。追加：**拓印两文件保留本地不上传**。下载自动择优 v5.21 已实现，本次只做 UI 呈现。

## 执行记录

（执行中逐步回填）

- 计划批准：2026-12-20。

## 执行记录

- **一、拓印弹窗**：`renderTuoModal` 动态槽位（已拓 map + 底部空框 if <8）、`tuo-modal-body` 滚动层、已拓框 `data-action="show-skill-detail"`（div + role=button，更换按钮嵌套 closest 自然优先）、`skillDetailReturnTo()`（general-detail 保留页签 / tuo 捕获滚动）、`tuoScrollTop` 捕获恢复 + `focusTuoFrame` 同步几何定位、说明小字逐字替换、`cssEscape` 兜底函数新增。handleModalClick 加 tuo 的 show-skill-detail 转发；tuo-open-picker/tuo-replace 离开时捕获；inscribeTuoSkill 成功后 focusTuoFrame。
- **二、携带限制**：`web_data.py` 携带循环前建 `own_inherent_ids`（inherent_skill_id + options），新检查 `tuo_` 前缀剥母本 ∈ own 且非 SHARED → ConfigError「不能携带自己的拓印战法」；前端 `isOwnTuoSkill` 在 skillDisabledReason 两分支（详情页更换 / 布阵槽位）置灰。
- **三、设置页**：`updateDownloadCaption` 共用（renderUpdateProgressBar + 设置页内联去重）；`updateState.downloadSource`（**不能叫 source——已被用作 UI 表面标记**）；`applyUpdateProgressPayload` 读 `payload.source`；`ping_gitee` + probe(get_first/user_agent/405 通用换方法) + `/api/update/ping?target=gitee`；前端 `startGiteeConnectivityTest`（同源 fetch，手机免新 APK）+ `state.settings.giteeTest`；`.settings-notes-line` 换行 + 11px；主按钮/连接文案改名。
- **四、手机端**：ProgressForwarder.`set_download_source`（方法名=Python 鸭子名）→ 服务级 `sinkSource` → 通知「正在从xx下载更新 · N%」+ UpdateCenter.Snapshot.source → `__onAppUpdateState` 带 source；versionCode 5 / 1.4。
- **五、拓印本地化**：git rm --cached 两文件（本地保留）+ 根 .gitignore；make_zip `EXCLUDE_FILES`；`app_update.PROTECTED_FILES` += 两文件（`_apply_protected` 整文件保留本地版）。
- **验证**：`test_app_update` 85 全绿（+5：拓印 zip 保护、ping_gitee GET优先+curl UA、405 换方法、源标注两用例）+ `TuoApiTests` own-tuo（ex_zhao_yun 携拒 / 他人 ok）；全量 `Ran 1849` 全绿。内置浏览器：初始单空框/说明逐字/overflow-y auto/拓印后 1+1 空框在底/详情往返（拓·天下无双）/滚动保留（DOM 派发 123→详情→123.2）/更换威震华夏定位目标框/SP马超置灰「自己的拓印战法不可携带」+ 关羽可带并装备/设置页 notes normal+11px/双测试按钮（Gitee 实测 api 348ms + archive 1079ms——**修了 tags 页 GET 405 的 probe 回退**）/「检查并更新」。用户数据五文件 md5 前后一致（拓印测试后从备份还原）。APK versionCode 5 / 1.4 构建成功（105.9MB）。
- **实测坑**：①Playwright 点击前自动滚容器会改写 scrollTop——恢复值=点击时刻捕获值（语义正确）；确定性断言用 DOM dispatchEvent；②选技弹窗对「刚勇无前/桃园结义」0 候选是正常（非自带战法不列）；③Gitee tags 页对 GET 405、API 对 HEAD 401——probe 的 405 回退不能只认 HEAD 路径。
- **收尾**：文档（data/README、README、CUSTOM_SKILLS+镜像、WEB_UI_PLAN Phase 26、手机端说明、阅读指南 v5.22 行 + app_update/web_data 行、AI协作日志 + 基线 1849 + 全局约定拓印本地）、记忆 v522；commit `feat: v5.22 …` + `u-<短SHA>` 标签双推。

## 克隆 Gitee 更新闭环（v5.22 自举）

- 部署 bb804ba 下载器到克隆（旧 7e12ec5 下载器有 Gitee HTML 坑，须先换）→ 触发更新 → 81.8MB release 路径（镜像取胜）完成 → 换码 bb804ba → respawn → version.json V5.22 完整说明 → 新 web_server（source 字段）与新 app.js（updateDownloadCaption）就位——克隆经自身更新链路拿到全部 v5.22 代码。
- **已知调优点（留档）**：`_probe_rank` 测 128KB 含首字节延迟，Gitee 302→CDN 的 TTFB 在小样本里吃亏——镜像 TTFB 低时即使 Gitee 持续吞吐高 10 倍也会输掉探测（本次即如此：镜像 ~350KB/s 完成而 Gitee 早前实测 10MB/s）。后续可加大探测样本（512KB~1MB）或双指标（首包延迟 + 吞吐）裁决；不影响正确性（两通道都能完成更新）。

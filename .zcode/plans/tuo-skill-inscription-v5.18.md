# v5.18：战法拓印——武将自带战法拓成可携带版本（b+100，独立存储）

> 计划批准：2026-12-19。承接 v5.17（`daemon-silent-reload-v5.17.md`）。

## Context

用户要求：战法库「隐/显」按钮下加「战法拓印」按钮 → 弹窗 8 个拓印框 → 空框点击进入选择页（只能选武将自带战法，含多选一候选）→ 拓印生成 `tuo_` 前缀、「拓·原名」、所有缩放系数 b 一律 +100（a/c 不变）的可携带战法，独立存 `data/tuo_skills.json` + `data/tuo_skill_config.json`。已拓框最右侧「更换」按钮；不提供删除；单独「拓印」分组展示（三项口径已确认）。

口径印证：库内既有 `tuo_zhen_e_fang_ju`「拓·镇扼防拒」notes 明确「拓版系数 b = 母本 b + 100，a、c 不变」——同规则手工先例，本次产品化。

调研要点：
- 携带校验按 `inherent_skill_ids` 集合过滤（`build_battle_config` L932-938、`renderSkillPickerList` L2572-2574）——拓印 id 不在集合内，天然可携带，战斗链路零改动。
- 缩放对象统一 `{attribute, a, b, c}`（139 处 a/b 一一对应、b 全显式）；`combine/factors` 现库未用但递归覆盖。
- 特殊状态在 `build_catalog` 阶段已全局注册，tuo 文件无需携带 special_states。
- 母本集合 = catalog.generals 的 `inherent_skill_id` + `inherent_skill_options`（前端直算）。
- 范式：文件照 `team_data.py`（`_locked` + `_atomic_write`）；接口照 `/api/teams`；测试照 `TeamApiTests`（`catalog.data_dir` 指临时目录）。

## 一、`tuo_data.py`（新）：路径 / derive（递归 b+100）/ create（校验 + 槽位 + 原子写）
## 二、`web_data.py`：`build_catalog` 并入 tuo 库（group=tuo）+ `_load_skill_config` 参数化读 tuo config；`GROUP_LABELS/GROUP_ORDER` 加「拓印」（空组不进 meta.groups）
## 三、`web_server.py`：POST `/api/tuo`（action=create, source_skill_id, slot?）→ 写盘 → 重建 catalog → 回写 server.catalog
## 四、前端：`renderLibraryHead` skills 分支加「战法拓印」按钮；modal kind `tuo`（8 框网格 + 更换）与 `tuo-picker`（自带候选、按武将分组、已拓禁用）；styles.css 拓印框样式
## 五、测试：`TuoApiTests`（落盘 b+100 / 满八 / 重复 / 非自带 / slot / battle 200）+ `test_tuo_skills.py`（行为冒烟）
## 六、校验与文档：validate_skills（tuo 文件存在才查）；.gitignore 补锁/临时项、本体入库；data/README、README、CUSTOM_SKILLS+镜像、WEB_UI_PLAN、阅读指南（文件数 +2）、AI协作日志
## 七、验证：单测 → 全量（基线 1792）→ --counts → 浏览器实测（拓印/携带/打一场/满 8）→ 用户数据 md5 不变

## 收尾

commit：`feat: v5.18 战法拓印——自带战法拓成可携带版本（b+100、tuo_ 前缀、独立 tuo_skills/tuo_skill_config 存储、战法库入口 + 8 槽弹窗）`。记忆：v5.18 + naming-convention-prefixes 补注。留档：更新 zip 会覆盖 tuo 两文件（与 team_data 同待遇）；拓印为母本快照、不随后续更新同步。

## 执行记录

**2026-12-19 执行完毕，全量 1800 全绿。**

- **一（tuo_data.py）**：按计划落地；`derive_tuo_entry` 深拷贝 + 递归 `bump_scaling_b`（dict 同时含字符串 `attribute` 与数值 `b` 即 b+100，覆盖数组与 combine/factors）；notes 追加「拓印自〈母本名〉（v5.18）：全部缩放系数 b +100，a、c 不变；母本后续更新不自动同步（拓印为快照）。」；`MAX_TUO_SLOTS=8`；`TuoDataError(ValueError)` 统一 400。
- **二（web_data.py）**：`GROUP_LABELS/GROUP_ORDER` 加「拓印」（三战→自定义→拓印→测试）；`_load_skill_config(filename=...)` 参数化；`build_catalog` 并入 tuo 库（`_public_custom_skill(group="tuo")`，空库不进 `meta.groups`，防御性注册顶层 special_states）；`create_tuo_skill`——母本必须自带（inherent id + options 全集）、同母本拒、满 8 拒、slot=None 追加 / 给定覆盖该槽（旧条目连同 config 移除）、`parse_skill_spec` 写盘前校验、`_locked` + `_write_json_atomic` 两文件、`build_catalog` 重建并按需回写 `_CATALOG`。
- **三（web_server.py）**：POST 白名单 + `/api/tuo` 分支（action 必须 create），返回 `{ok, skill, count}`。
- **四（前端）**：`renderLibraryHead` skills 分支「战法拓印」按钮；modal kind `tuo`（8 框网格：空框「＋ 拓印自带战法」，已拓框名/类型/id/母本 + 右下「更换」）与 `tuo-picker`（搜索框 + 按武将分组候选卡，已拓禁用标「已拓印」，`returnTo` 回拓印弹窗）；`handleViewClick` `open-tuo-modal`、`handleModalClick` `tuo-open-picker`/`tuo-replace`/`tuo-pick`、`updatePickerList` 分支、`inscribeTuoSkill`（POST → `loadCatalog()` → 回弹窗 + toast）；styles.css `.tuo-grid/.tuo-frame/.tuo-replace` 等。
- **五（测试）**：`TuoApiTests` 4 用例（只读主库 9 文件拷临时目录、每用例删两拓印文件重置；library/battle 断言改直调 `build_catalog`/`run_web_battle`——两接口走 `_reload_catalog()` 固定真实 DATA_DIR，见「坑」）；`test_tuo_skills.py` 4 用例。合计 +8。
- **六**：初始空库两文件入库；`.gitignore` 补 `data/tuo_skills.json.lock`、`data/tuo_skill_config.json.lock`、`data/tuo_skills.json.tmp`、`data/tuo_skill_config.json.tmp`（`_write_json_atomic` 的 tmp 是 `名字.json.tmp`，非前导点式）；`validate_skills.py` 拓印非空才校验（条目照主库规则 + config 覆盖检查 label 参数化），`--counts` 不计拓印；文档全同步（data/README 拓印节、battle_arena/README 功能+目录树+计数、CUSTOM_SKILLS 1.2 + 镜像 md5 一致、WEB_UI_PLAN 2.1/6/8.2/10.1、阅读指南版本行/规模表/精简树/框架表/数据表/§9/附录 A、AI协作日志）。
- **七（验证）**：全量 `Ran 1800`（1798 通过 + 2 跳过）；`--counts` 全 OK；内置浏览器实测：按钮在「隐/显」下方、8 空框、张飞组双候选、拓印「拓·燕人咆哮」成功（toast + 框内 id/母本/更换）、战法库「拓印」分组（128→129/167→168）、布阵携带拓版打一场（发动 3 次杀敌 1,641）、已拓母本禁用；用户数据三文件 md5 不变；实测数据已清、空库入库。
- **坑**：①`_reload_catalog()` 从真实 DATA_DIR 强制重建——临时目录测试下 `/api/library`、`/api/battle` 不反映临时目录拓印，改直调；②「满 8 拒第 9」测试初版数错（先拓 7 个第 8 个成功），母本候选集含一骑当千之类的多选一候选（拒绝用例须选真非自带）；③Edit 误删 `applyInherentChoice` 行尾换行把两行并作一行——node --check 前发现修复；④战法库背景表格与 picker 卡同名（燕人咆哮两处）——locator 须 `getByRole("dialog", ...)` 限定弹窗作用域。
- **收尾**：commit `feat: v5.18 战法拓印——自带战法拓成可携带版本（b+100、tuo_ 前缀、独立 tuo_skills/tuo_skill_config 存储、战法库入口 + 8 槽弹窗）` + push；记忆新增 v5.18、`naming-convention-prefixes` 拓=tuo_ 补「已产品化为拓印功能」。

# v5.26：notes/influence_notes 清理 + 更新说明规范（计划，已裁决待执行）

日期：2026-12-20。用户第 1、2 类需求。**保留范围已裁决（2026-12-20）**：按推荐——保留未实现记录（顶层 9 条 + influence_notes 23 条待调参/未配置，后者是唯一留档）+ 待用户确认未闭环项；删除其余全部；拓印自动生成 notes 豁免。

## 一、逐句拆解表

| # | 用户原文 | 口径 | 计划动作 |
|---|---|---|---|
| 1 | 「后续更新时如果只更新了武将或战法，那么更新说明不要写战法内容特别是战法内部的影响因子（影响因子在三战是黑盒，不公开，写出来会很奇怪）。更新说明只用写『本次更新增加新武将xxx及其自带战法xxx（多个武则重复列出）』、『增加了新战法xxx，xxx』」 | 更新说明（version.json → 设置页/更新弹窗展示）的文案规范 | 确定更新说明生成点（commit message / Release body），立模板；非纯武将/战法更新不受限 |
| 2 | 「将战法中所有非记录未实现部分或近似部分的 note、influence_note 删掉（我已明确同意的近似部分 note 也删）」 | 只保留「未实现/近似」记录类 notes？——**注意：用户说已同意的近似 note 也删**，即全部删除，仅保留记录「未实现部分」的 notes（近似但已同意的不算需要留档的未实现？见待确认项） | skills.json / test_skills.json 清理 + 修受影响测试 |
| 3 | 「后续写战法函数时非未实现或近似实现不允许写 note、influence_note，记到指南和记忆文件中」 | 长期写作规范 | CUSTOM_SKILLS + skill 规范 + 记忆 |

## 二、调研结论（2026-12-20 盘点）

### notes / influence_notes 现状（主库 129 法；test_skills.json 39 法零 notes）

- 顶层 `notes`：59 个战法有键（57 非空，146 条）；`influence_notes`：22 法 31 条。
- **分类**（关键词规则，同 skill 可入多类）：
  - **(a) 未实现/近似记录：顶层 11 条**——严格现行 9 条（cheng_tian_jing_shi 未配缩放 / chui_xin_wan_wu duration=1 近似+用户接受 / yu_lin_zhen 单属性占位 / xu_shi_dai_fa weakness 近似 / xian_deng_si_shi 偷取持续时间待确认 / gang_rou_bing_ji HIGHEST_ATTRIBUTE 占位 / jin_fan_jun 322/583 占位 / xiang_bing 攻城行军不建模 / gao_lu_lian_ying 缴械概率近似）；另 2 条为关键词误入（ao_ni_wang_hou、jiang_men_hu_niang——实为版本史，删）。**influence_notes (a) 23 条 / 17 法**（占位待调参 / 未配置影响=0 / 1853 占位等——多为「概率/幅度受属性影响、系数暂为 0」的待调参项）。
  - (b) 校准锚点：顶层 19 条、influence_notes 6 条 → **删**
  - (c) 口径/裁决记录：顶层 32 条、influence_notes 1 条 → **删**
  - (d) 写法说明/版本史/机制映射：顶层 84 条、influence_notes 1 条 → **删**
  - 空数组 2 个（shi_mian_mai_fu、qiong_zhi_meng_da）→ **删键**
- **耦合**：`Guide/暂未实现部分/三战官方战法暂未实现机制.md:5-6` 明文「顶层差距写在 notes（文档有镜像）；**influence_notes 的待调参项不在文档重复**」→ influence_notes 的 (a) 类是唯一留档，删除即永久丢失。
- **测试断言**：`test_xiang_bing.py:215-219` 断言 notes 含「攻城/行军/不建模」（保留类，不动）；`test_qiong_zhi_meng_da.py:214` 断言 influence_notes 非空（其 1 条属 (d)——删后须改测试）。拓印链路：`derive_tuo_entry` 自动写「拓印自〈母本名〉」notes（test_tuo_skills.py:81-85 / test_web_server.py:846-849 锁定）——**功能性 notes，豁免**。
- special_states 无 notes；唯一类似物 `effects[].report_note`（藤甲点燃战报措辞）是战报功能字段，不动。

### 更新说明链路

- **源头 = 版本化 commit message**：`app_update.py:304-326` `release_from_message`/`clean_release_notes`（折叠空白、去类型前缀/版本号）→ version.json `"notes"` → 前端更新弹窗（app.js:1362-1369）与设置页（7452-7454）。GitHub Actions（update-package.yml:44-74）`RELEASE_NOTES = git log -1 --format=%B` 纯转发 → Release body。
- **结论：内容规范 = commit message 写作规范，零代码改动**；v5.23 的 ca26db5 message 自带「a=b=810.543…78% 锚点」即用户看到的问题实例。
- 现行规定只有「来源与命名」（维护注意事项.md:76-80、AI协作日志:34），**无内容规范**——需新增。

## 三、实现方案

### A. 更新说明规范（零代码）

1. 版本化 commit message 模板（纯武将/战法更新时）：正文只写「本次更新增加新武将xxx及其自带战法xxx。」（多武将逐个列出）、「增加了新战法xxx、xxx。」——**不写数值、影响因子、机制细节**（黑盒）；非纯武将/战法更新（框架/UI/修复）不受此限，但仍避免罗列 a/b/c。
2. 落点：AI协作日志全局约定新增一条、`Guide/维护注意事项.md`「纯素材提交与 Release 命名」节增补、记忆文件。

### B. notes 清理

1. **删除**：顶层 (b)(c)(d) 共 135 条 + 2 空数组键；influence_notes (b)(c)(d) 共 8 条；ao_ni_wang_hou / jiang_men_hu_niang 的 2 条误入 (a)。
2. **保留**：顶层严格未实现 9 条；influence_notes (a) 23 条（占位/未配置——未实现记录且唯一留档）；**待确认项①②**。
3. 修测试：`test_qiong_zhi_meng_da.py:214`（influence_notes 断言改「无 influence_notes 键」或删除该断言）；拓印两测试不动（豁免）。
4. 脚本化删除（Python 遍历 + 白名单保留法：只保留清单内的条目，其余删键），`validate_skills.py` 全绿 + 全量回归。

### C. 长期规范落点

1. `.agents/skills/sanzhan-skill-maker/SKILL.md:110-112`（第 4 步「口径记录与待确认项写进 notes」→ 改「**仅未实现/近似部分可写 notes/influence_notes**（近似须尚未获用户同意；已同意的近似、校准推导、口径记录一律不写）」）。
2. `references/cheatsheet.md:36`、`references/finish.md:8`、`references/examples.md:28-29` 同步。
3. `docs/CUSTOM_SKILLS.md` 条目格式节（含 :1129「写在战法 notes 里」改口径——改为「写在暂未实现文档，notes 仅当未实现机读镜像」）。
4. `Guide/暂未实现部分/三战官方战法暂未实现机制.md:5-6` 口径微调（顶层 (a) 继续双写；influence_notes 待调参项保持唯一留档地位）。
5. 记忆文件：notes 写作纪律 + 更新说明模板。

## 四、待确认项（已全部裁决 2026-12-20）

1. ✅ **influence_notes 的 23 条「占位待调参/未配置影响=0」保留**（未实现记录且唯一留档）。
2. ✅ **「暂定 xx 待用户确认」未闭环项保留**（sheng_yong_zhu_kou 暂定 1 回合、xian_deng_si_shi 偷取持续时间等）。
3. ✅ **拓印自动生成的「拓印自〈母本名〉」notes 豁免**（功能性记录，测试锁定）。

## 四、测试与验收

- validate 全绿；全量回归（受影响断言随删改同步）；删除后 skills.json 条目顶层键不变（notes 本就是可选键）。
- 抽查暂未实现机制文档与库内「未实现」notes 的一致性。

## 五、执行记录（2026-12-20 已实施）

- **notes 清理（白名单保留法）**：脚本遍历 `data/skills.json`——KEEP 词表（未实现/暂未/未配置/占位/待调参/待确认/不建模/近似/暂定/暂用/缺失/简化实现/估算）+ 排除含版本括号「（v4./v5.）」的版本史误入条目。结果：顶层 notes 138 条删除、保留 9 条目（cheng_tian_jing_shi 未配缩放 / chui_xin_wan_wu duration=1 近似 / yu_lin_zhen 单属性占位 / xu_shi_dai_fa weakness 近似 / xian_deng_si_shi 偷取待确认 / gang_rou_bing_ji 占位 / jin_fan_jun 322/583 占位 / xiang_bing 攻城行军不建模 / gao_lu_lian_ying 缴械近似——统计口径 8+1）；influence_notes 7 条删除、18 条保留（占位待调参=唯一留档）。两处人工修正：cheng_tian_jing_shi 顶层 note 被「（v4.60）」过滤误删→从 git 找回；jiang_men_hu_niang「128% 缺失（已修复）」旧 bug 留档→删。空数组键一并移除。test_skills.json 本就无 notes。
- **测试适配**：`test_qiong_zhi_meng_da`（influence_notes 断言→断言无键，写法说明类按规范删）；`test_xiang_bing`（保留类，不动）、拓印两测试（豁免，不动）。全量 **Ran 1874 OK**。
- **写作规范落点**：SKILL.md 第 4 步 / cheatsheet §1 行 / finish.md 清单 / examples.md 示例——全部改为「notes/influence_notes 仅限未实现/近似（尚未获同意）/待确认未闭环记录」；CUSTOM_SKILLS.md 不建模条同步。暂未实现机制文档机读镜像口径不变（顶层差距继续双写 notes）。
- **更新说明模板**：AI协作日志全局约定 + `Guide/维护注意事项.md` 新增「更新说明内容规范」节——只更新武将/战法时只写「本次更新增加新武将xxx及其自带战法xxx。」「增加了新战法xxx、xxx。」，不写数值/影响因子/机制细节（源头=版本化 commit message，零代码改动）。v5.23 的 ca26db5 即问题实例（message 带了 a=b=810.543）。
- **发现留档（非本次引起）**：用户本机 `tuo_skills.json` 新拓 3 个拓版（tuo_ji_jian_xian_shi / tuo_st_dang_di_zhi_jue / tuo_st_yong_zhi_gang_yi）但 `tuo_skill_config.json` 缺对应条目——validate_skills 报 3 个「缺介绍/标签」问题；属用户本地拓印数据不完整，未动用户文件，待用户重拓或网页端补条目。

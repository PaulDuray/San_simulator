# AI 协作日志（跨工具交接）

> 本项目由多名 AI 在多个编程工具中协作修改。git log 记录「改了什么」，本文件补充
> 「谁、何时、为什么、有什么坑」。**每个 AI 在每轮任务收尾时，在「日志」区最上方
> 追加一节**，并随代码一起 commit + push。
>
> 新接手的 AI：先读本文件，再读《项目阅读指南》（`Guide/项目阅读指南/项目阅读指南.md`，
> 版本史/计数/架构以它为准）。

## 条目格式（复制此模板）

```
### YYYY-MM-DD · 工具名（模型） · 任务名/版本号
- 做了什么：一两句摘要
- 关键文件：…
- 遗留/注意：坑、待办、待用户验收的事项
```

## 全局约定（所有 AI 必须遵守）

- 与用户中文交流；UI 文案逐字照抄用户需求原文，不自造措辞。
- 测试基线：`battle_arena` 目录下 `.venv\Scripts\python.exe -m unittest discover -s tests`
  （当前全量 2935 例 = 2933 通过 + 2 跳过，全部通过——v5.41 合入后终值，含收尾补丁测试自洽化 +1）；任何改动不得引入新失败。
- git：每轮任务收尾 commit + push 到 GitHub 主仓库（v5.21 起双推：origin 的 push
  URL 同时配 GitHub 与 Gitee，`git push` 一次推两边）；**每次 push 前打 `u-<短SHA12>`
  带注释标签（`git tag -a`，轻量标签不会被 `--follow-tags` 带上）并
  `git push --follow-tags`**——Action 对每次 push 都重发 Release，head 无标签则该次
  更新探测不到 Gitee 源（丢加速不坏事，自动回 GitHub）；`.venv/`、keystore、
  `battle_arena/data/general_data.json`、`battle_arena/data/tuo_skills.json`、
  `battle_arena/data/tuo_skill_config.json`（v5.22 起拓印库纯本地）等本地数据绝不入库。**多 AI 共享工作区**：
  收尾 `git add -A` 会卷走工作区里其他 AI 的未提交改动——每个 AI 应在自己任务
  收尾时尽快提交，避免长期留未提交改动；发现自己内容被别人提交带上属正常
  （7bb5f37 首例），不必重复提交。
- **更新说明模板**（v5.26 用户规定）：版本化 commit message 的说明即玩家看到的更新说明（Release body / 设置页 / 更新弹窗）。只更新武将/战法时，说明**只写**「本次更新增加新武将xxx及其自带战法xxx。」（多武将逐个列出）、「增加了新战法xxx、xxx。」——**不写数值、影响因子（a/b/c 等三战黑盒数据）、机制细节**；框架/UI/修复类更新不受此限，但也避免罗列 a/b/c。
- **纯素材提交**：只更新立绘、音乐、参考图片等与代码无关的文件时，不升版本号、不写新更新说明或版本历史，简短 `chore:` 提交即可；Release 沿用当前 `Vx.xx` 标题和最近版本化提交的说明。
- 双实例：主项目 `F:\game\san simulator`（端口段 8300~8500）；克隆
  `D:\'san simulator'-clone`（端口段 8700~9000，字面含单引号）**只直接改更新功能、
  不跑 git**，其余一切改动一律经克隆的 GitHub 在线更新拉取（作为更新链路的实测环境）。
- 手机端（`android/`，Chaquopy + WebView 壳，热更新目录 filesDir/code）：发新 APK
  必须递增 versionCode，否则手机 code 不对齐；APK 内首发 zip = 构建时点的 push 快照。
- 前端改动（`battle_arena/battle_arena/web/` 的 index.html / styles.css / app.js）
  必须在浏览器实测验证后再收尾，不能只看代码。
- 战法/引擎类改动遵循《项目阅读指南》流程；文档同步是收尾必做项（阅读指南版本行、
  WEB_UI_PLAN、暂未实现清单等，见指南「文档同步约定」节）。

## 日志（新的在最上）

### 2027-01-01 · ZCode（GLM 主会话监控、核查、探针与收尾 + 子代理 5-3-flash 分两波独立工作树并行〔第一波 P1 框架 ∥ P3 立绘，第二波 P2 战法 ∥ P4 文档 + 第二轮挑拨修复 / SKILL_TARGETS / 目标发布迁移〕） · v5.41 框架两键（conditional `target_count` / recovery `split_among_targets`）、展示立绘地址迁本地 `general_data`、两个新战法（虎踞零陵 / 因粮于敌）、挑拨两处引擎修复与五条战法目标发布迁移
- 做了什么：计划文件 `.zcode/plans/two-skills-and-portrait-to-data-v5.41.md`。**①框架两键（P1，提交 `304d1c9`）**：conditional 新键 `target_count`（整数或 `[min, max]`，解析口径同 damage / state 的目标数）——限定本次遍历的目标数，不写默认 1，只对 `CHOOSE_N_*` 生效，写在 `SELF` / `FIXED_ALL_*` 上执行期忽略（与 damage / state 既有行为一致）；recovery 新键 `split_among_targets`（布尔，缺省 false，须与 `heal_coefficient` 或 `amount` 至少一个同写）——治疗量基值按**本次实际目标数**平分（先平分再走治疗公式，公式 / 进阶 / 受疗 / 伤兵池 / 事件派发不变；`coefficient_bonus` 加成项不平分；候选不足时按回落后的实际人数重新平分）；两键不碰引擎、不写键时行为逐字节不变（金样 3160 条零变化）；`CUSTOM_SKILLS.md` 双镜像、`cheatsheet.md`、`validate_skills.py` 已由 P1 同步。**②展示立绘迁本地（P3，提交 `ac46c60` + `ae7acb2`）**：`image` 从随库 `general_config.json` 移到本地 `general_data.json`（移出 `GENERAL_META_KEYS`、`normalize_config` 显式保留、随库 config 残留旧键读侧忽略不回落、新武将缺省 None）——根因：典藏 / 动态激活标记本在本地 data 而立绘地址随库，点亮典藏要写两个文件，在线更新覆盖 config、保留 data →「本机点亮典藏后更新把立绘打回普通皮」；`image` 为空时按本机 `collection_skin` 与立绘文件推导默认展示（典藏已点亮且有典藏立绘 → 典藏，否则有原皮 → 原皮，否则无立绘；只读不落盘、立绘目录只扫一次；「典藏优先、否则原皮」查找抽成一个函数、与点亮典藏联动切立绘共用）；其它设备更新到新版后旧版写进共享文件的手选皮肤带不过来、回到推导默认需重选一次（未更新的旧版网页端读到新 config 暂时显示无立绘）；一次性迁移 `tools/split_general_config.py`（本机 config 79 条 `image` → 0、data 75 条非空）；更新链路 / 安卓 / 前端零改动；文档由 P3 同步（`data/README.md` 立绘行、`CUSTOM_GENERALS.md` 双镜像、`battle_arena/README.md`、`维护注意事项.md`）。**③两个新战法（P2，提交 `02a8b03`）**：虎踞零陵（`hu_ju_ling_ling`，主动，发动率 55%——嘲讽 / 挑拨随机 2 名敌军各 2 回合、已处于则刷新，并给自身与目标 16% 受伤提升（不可叠加））与因粮于敌（`yin_liang_yu_di`，指挥，发动率 100%——我军全体每次造成伤害时治疗我军随机 1-3 人，率 66% 受智力影响、`split_among_targets` 平分），slgsim 查无 → 归「自定义」组；`meta.json` / `web_data` / v5.39 测试计数与自定义组清单同步（137 → 139、14 / 20 → 14 / 22）；暂未实现清单记一 38（同 ID 控制状态跨来源并存不互刷）。**④挑拨修复与目标发布迁移（第二波后续，提交 `0cd554b` / `7db4a78` / `3eb98e3`）**：conditional 新增 `iterate: "SKILL_TARGETS"`（沿用本次战法顶层选中目标遍历、`execute` 顶层 `carrier_targets` 嵌套沿用外层 finally 恢复，战报「目标」= 实际作用目标；与 `target_count` 同写解析期中文报错）；挑拨两处引擎修复——被挑拨者发动「随机 N 人」战法而候选不足时不再崩溃、回落存活数（修复前 seed 146 崩溃），重施规则按 2027-01-01 用户裁决逐字执行（描述写明刷新 → 移除他源旧实例后施加新实例、未写明 → 「已持有，施加无效」、单实例物理保证、目标策略多实例取最近施加）；五条「顶层选目标、动作内重复随机」战法迁移——十面埋伏 / 将门虎女 / 夺魂挟魄 / 神机莫测 / 五兵之烈（弓兵分支 60% 命中改为覆盖敌军全体、只结算一次），发布 = 实际作用目标；「顶层写自身 / 全体、内部动作各自声明目标」经用户认可为合理写法、不迁移；VENDORED_ENGINE_NOTICE 记 2027-01-01 本地修改批、暂未实现清单一 38 挑拨部分改已实现（嘲讽保留现状）、新增一 39（既有「顶层目标 + 动作内自选」战法发布不一致待迁移）。**⑤文档（P4，本条）**：功能点、计数与口径同步进 `battle_arena/README.md`、`data/README.md`、项目阅读指南、维护注意事项、`WEB_UI_PLAN.md`、战法 skill 文档（`SKILL.md` 固定事实 / `references/finish.md` / `references/testing.md`）九份。
- 关键文件：框架 `battle_arena/config.py`（conditional / recovery 两键与 SKILL_TARGETS 解析、`execute` 顶层 `carrier_targets`）、`battle_arena/web_data.py`（`_preferred_portrait_item` 共用查找、推导默认展示）、`tools/split_general_config.py`（一次性迁移）；引擎 `provocation_integration.py` / 挑拨目标策略 conflict adapter（候选不足回落、重施冲突，VENDORED 登记）；数据 `skills.json`（两新战法 + 五条迁移）、`skill_config.json`（173 条）、`meta.json`；测试 `tests/test_conditional_target_count.py`（13 例）/ `test_recovery_split.py`（8 例）/ `test_web_data.py`（`ImageMigrationTests` 3 例）/ `test_hu_ju_ling_ling.py`（12 例）/ `test_yin_liang_yu_di.py`（10 例）/ `test_conditional_skill_targets.py`（5 例）/ `test_provoke_rules.py`（11 例）/ `test_skill_targets_migration_v541.py`（9 例）；文档九份。
- 验证：第一波集成（P1 + P3）全量 `Ran 2887 tests OK (skipped=2)`（2863 + 框架 21 + 立绘 3；测试文件 200）；第二波合入后全量 `Ran 2935 tests OK (skipped=2)`（2887 → P2 2909 → SKILL_TARGETS 2914 → 挑拨 2925 → 迁移 2934 → 收尾补丁测试自洽化 2935；测试文件 205）；`validate_skills.py --counts` 0 个问题；主会话独立核对随库 config 79 行删除全是 `image` 行、本地 data 75 条非空逐武将一致，并亲自重跑框架键测试连同守门与金样共 100 例通过。主会话探针实测：因粮于敌 3 人局 1900 段我方伤害逐段触发、带无当飞军阵容 696 段（直接 591 + 中毒跳伤 105）逐段触发无遗漏无多余、治疗人数 1/2/3 各约三分之一且各档治疗总量持平、2 人局一人全额约三分之一 / 两人各半约三分之二；虎踞零陵敌 2 人 643 + 敌 3 人 704 次成功发动「发布 = 实际」100%（改前 210 次 141 次不一致）、被嘲讽者 3827 次普攻全部指向施加者、刷新 / 受伤提升落点 / 单实例 / 时长零违规；挑拨修复后 400 局 0 崩溃、跨来源带刷新 = 旧实例移除 + 新实例生效、不带刷新 = 「已持有，施加无效」；五条迁移 80 种子 × 4 回合十面埋伏 72 / 将门虎女 131 / 夺魂挟魄 115（另 4 次系重复偷同一目标刷新不发事件的观察盲区）/ 神机莫测 121 / 五兵之烈 72 次全部「发布 = 实际」（迁移前分别 45 / 72 / 78 / 81 / 56 次不一致）；内置浏览器实测（临时数据目录）：自定义分组两战法可见且描述逐字、布阵可携带、战报行齐全、详情页重置 → 点亮典藏 → 立绘页切换正确且只写本地 data。
- 遗留/注意：其它设备更新到新版后手动选的皮肤需重选一次（旧版写进共享文件的皮肤带不过来、回到推导默认）；未更新的旧版网页端读到新 config 暂时显示无立绘；AI 导入提示词长度处在「章节装填悬崖」——`CUSTOM_SKILLS.md` / `cheatsheet.md` / `rules.md` 不可随手压缩（P1 实测 cheatsheet+rules 合计净减 15 字符、最紧查询余量 252，压多了提示词可能跳涨约 570 字符）；暂未实现清单一 39 留档「既有『顶层目标 + 动作内自选』战法发布不一致待迁移」（五条已迁、其余按需）。

### 2026-12-29 · ZCode（GLM 主会话监控、独立探针实测与集成复核 + 子代理分两波独立工作树并行〔第一波 P1 / P2 / P3，第二波 P4 / P5〕） · v5.40 持续伤害结算机制重做、虚弱判定时机、大陨石术立即结算跟随实际受伤者、刘秀改归自定义
- 做了什么：用户实测后给出持续伤害新口径（灼烧、水攻等状态伤害按施加时双方的属性、兵力、一般增减伤、攻方最终增伤先算出一个冻结数值，触发时只用冻结数值结合状态持有者的最终减伤算出真正伤害；会心 / 奇谋只在施加时判定一次、成功则每跳都带增伤；持有者没有任何最终减伤时每一次受到的伤害数值完全一样），并裁决虚弱判定时机与立即结算口径。计划文件 `.zcode/plans/dot-freeze-and-follow-up-settle-v5.40.md`（基线 main `513f12e` = v5.39），经三次计划修订定稿——虚弱时机用户先提「挪到伤害计算完之后」随即自行撤回，定为「规避之后、抵御之前」；立即结算 = 冻结数值 × 剩余回合数、持有者最终减伤只算一次（防止警戒等反复触发）、不额外判定会心 / 奇谋，护卫 / 规避 / 虚弱 / 抵御照常触发；虎嗔类「受到伤害率提高」只认施加时层数；大陨石术「并有 33.3% 概率立即结算受到伤害的敌军」为整批一次判定（v5.39 做成了每个目标各掷一次）。执行分工：P1 引擎（持续伤害施加时冻结与触发通道 + 立即结算 + 虚弱判定时机）、P2 大陨石术（`follow_up_chance` 整批一次判定键 + 附加动作白名单加 `settle_dot` + 陨石段数据改写 + 撤暂未实现清单 5.8）、P3 归属（刘秀 / 大陨石术改归「自定义」组、ST曹彰简介改「ST曹彰（率土之滨，魏阵营）」）、P4 收口测试（金样重生成、回归对照、全量清零）、P5 文档（其余文档与终值回填）。
- 主会话独立探针实测（改前 main `513f12e` vs 集成分支 `0d9ebb9`）：①陨石判定粒度——改前 350 次发动里 163 次「同一发动有人结算、有人不结算」（逐目标各掷的实证），改后 330 次发动混合 0 次（0 人结算 224 / 2 人结算 106，结算率约 32%，与整批 33.3% 吻合）；②持续伤害每跳——改前 8 跳数值各不相同（498～651，随施加者损兵与随机浮动变化），改后每个（目标, 状态）8 跳数值完全相同（灼烧 579 / 叛逃 685）且施加者损兵不影响、数值落在改前区间内；③虚弱时机——改前伤害被抵御挡下（抵御层被消耗、归零前仍掷浮动，浮动掷点共 4 次），改后被虚弱归零（无抵御消耗事件、归零不掷浮动，浮动掷点共 2 次）。
- 关键文件：引擎 `damage_system.py`（零副作用冻结入口 `freeze_continuous_damage`、`DamageRequest` 四个冻结字段、防御判定改三步）、`continuous_damage_basis_producer.py`（`freeze_base_damage` 同时产出冻结单跳数值 / 看破穿透率 / 会心结果）、`stage10_state_params.py` / `state_lifecycle_system.py` / `trigger_system.py` / `effects.py`；框架 `action_executor.py`（`_execute_settle_dot` 改冻结数值 × 剩余跳数、`follow_up_chance` 判定）与 `config.py`（附加动作白名单加 `settle_dot`、damage 动作新键）；数据 `skills.json` 陨石段、`general_config.json` / `generals.json` / `skill_config.json`（归属三处）；测试新增 `tests/test_dot_freeze_v540.py`（25 例）/ `tests/test_weakness_timing_v540.py`（12 例）、`test_da_yun_shi_shu.py` 重写、`test_flow_v514_follow_up.py` 扩充，既有锚点按新口径反转五处（`test_special_base_damage_v513` / `test_settle_dot` / `test_weakness_probability` / `test_branch_overrides_rewrite_v516` 锦帆军签名 / `test_advancement_bonus_v538`）；文档（伤害公式、状态说明三份、ROUND_PHASES 双镜像、CUSTOM_SKILLS 双镜像、cheatsheet、暂未实现清单、两份 README、data/README、项目阅读指南、维护注意事项、本日志）。
- 验证：全量 `Ran 2863 tests OK (skipped=2)`（基线 2811 → 2863：P2 +15、P1 新增 25 + 12；测试文件 196 → 198）；`validate_skills.py` 与 `--counts` 全过；CUSTOM_SKILLS / CUSTOM_GENERALS / ROUND_PHASES 三对镜像逐字节一致；AI 导入提示词上限测试通过。
- 遗留/注意：含持续伤害 / 虚弱归零的对局随机流必然变化（每跳少掷会心与浮动两次、施加时可能多掷一次会心、带失手概率的虚弱掷点位置前移）——旧种子战报与金样按预期差异重生成；持续伤害跳伤的逐条增减伤行只剩持有者最终减伤（普通池未跑）；虎嗔加成随冻结数值定型，立即结算时随剩余跳数一起放大；AI 导入提示词字符余量紧张——cheatsheet.md 本轮压缩后（较集成分支基线净减 156 字符）三个查询实测 69,808 / 71,701 / 65,365 字符、词表拼接场景最紧 71,812（距 72,000 上限余 188），后续再改 `rules.md` / `cheatsheet.md` 必须先跑 `tests.test_ai_pipeline`（硬上限 72,000）。

### 2026-12-28 · ZCode（GLM 主会话统筹、真实 AI 实测与集成复核 + 两波 GLM-5.3 子代理〔思考度最高，用户指令 swarm it -glm5.3 max〕独立工作树并行） · v5.39 武器种类、虚弱失手概率、立即结算封顶、AI 导入改版 + 新武将刘秀 / ST曹彰
- 做了什么：计划文件 `.zcode/plans/liu-xiu-cao-zhang-ai-import-v5.39.md`（口径、分工与验收闸门详见该文件）。时间线：主会话先用用户真实 AI 服务实测与预探——发现改前系统提示词 103,132 字符（整篇教程约 9 万字符截断拼接）、每次请求约 53,589 输入 token、6 次采样 1 次返回不可解析内容而旧代码直接报错、写库前没有任何校验（模型名与连通性本身正常）；随后第一波三包并行（P1 武器种类 / P2 虚弱失手 + 立即结算封顶 / P3 AI 导入改版），两处返工（P1：网页端武器归类目录改由调用方按 `data_dir` 读一次，`a1810d1`；P2：`SettleDotActionSpec` 的 `chance_cap` / `chance_floor` 注解改回 `float | None`，`bf7d702`）；AI 导入包四轮返工（定稿 `2c0310c`——含标签词表与非中文值拦截、240 秒超时、测试实跑环境说明、side / owner_position 取值校验，以及第四轮的提示词末尾三段最小完整示例〔主动单体 / 被动 / 条件分支——回退分支显式写 `{}`，三段都实跑过 parse_config、不带缩放基准值〕、输出协议 skill 示例带 id 并要求 test_file 的 SKILL_ID 与之一致、可操作的校验文案与出路提示、数据校验失败自动发回 AI 修正一次〔仅一次、只对 create + skill 提案，返回带 auto_fix = {attempted, before, after}；解析失败重试仍是最多 2 次〕、前端门禁卡住时可直接发新消息让 AI 修正〔旧提案自动丢弃并系统提示「已丢弃未通过的提案，将按新要求重新生成。」〕等）；第一波三个 GLM-5.3 子代理 2026-12-28 23:05 因 5 小时额度用尽中断，用户重置额度后由原代理于 2026-12-29 续作；第二波两包（P4 新武将刘秀 / ST曹彰与战法大陨石术 / 五兵之烈的数据与测试、P5 全量文档同步），P5 文档包两轮返工（`8cf243b`：去中断重放三连重复 + 重写武器分支示例为 group 包模板并新建 `tests/test_doc_examples.py`；`4869d5b`：引用修正），P4 数据包返工一次（`e66d97b`：generals.json 末尾粘连行改为库风格两行 + 两个边界行为锚定用例——陨星被抵御后 follow_up 仍落下（v5.25 口径）、陨石被闪避后同回合无立即结算）。真实 AI 端到端实测（deepseek-flash）：简单主动战法一次请求 33 秒，复杂被动战法（含条件分支）单次 50–66 秒、开发期输出最高近 2 万 token（`/api/ai/chat` 单次超时因此 90 → 240 秒，连通性测试与 OCR 仍 90）；最终代码复测两条需求均一次通过——简单主动战法输入 34,210 / 输出 11,217 token、测试 4 用例，复杂被动战法输入 34,693 / 输出 15,517 token、测试 6 用例；AI 生成的测试文件一次通过率不是 100%（门禁会拦截，测试未通过块提示可把失败输出贴回对话让 AI 修正）；实测发现 AI 把标签值写成英文枚举（`damage` / `WEAPON`），返工定稿：提示词末尾附标签取值词表（运行时从库内汇总、按出现次数排序，要求只用词表里的词、新词必须是中文），写入前校验对 tags 任一取值不含中文字符的提案直接判问题不允许写入；同批返工还有：运行时清单新增分支条件键（`branch_condition_keys()` 从 `config.py` 源码提取 `_BRANCH_CONDITION_KEYS` 字面量、非 import，取不到时提示词降级「拿不准就 clarify」）、提示词附测试实跑环境说明（副本已有提案条目与 config、无本机 data 文件）；分支条件 `side`（只有 `ALLY` / `ENEMY` / `SELF`）/ `owner_position`（`COMMANDER` / `NOT_COMMANDER` / `DEPUTY_1` / `DEPUTY_2`）补取值校验（非法值解析期中文报错，此前静默恒真；库内既有取值全合法行为不变）；提示词长度终值实测 61,263 / 70,037 / 70,886 字符（无命中 / 单效果 / 关键词密集，总上限 72,000、章节预算 15,000），`skill_pipeline.py` 终版 1128 行。
- 关键文件：框架 `skill_pipeline.py`（新模块，终版 1128 行）/ `ai_import.py` / `web_server.py` / `web_data.py` / `config.py` / `builder.py` / `equipment.py` / `unit_labels.py` / `action_executor.py` / `action_specs.py` / `custom_skills.py` / `web/app.js` / `web/styles.css`；引擎 `damage_system.py` / `stage11_state_params.py` / `stage11_state_runtime.py`（虚弱失手概率批次，已登记 VENDORED）；数据 `equipment_catalog.json`（顶层 `weapon_kinds` 五类归类表）；skill 侧 `SKILL.md` + `references/routing.json`（新，35 条关键词路由）+ `rules.md` / `cheatsheet.md`；第一波测试 `test_weapon_kind.py`（35）/ `test_weakness_probability.py`（16）/ `test_settle_dot_battle_end_cap.py`（15）/ `test_ai_pipeline.py`（26 → 49）/ `test_ai_import.py`（15 → 29）；P4 侧 `generals.json` / `skills.json` / `skill_config.json` / `general_config.json`（含补交 v5.35 漏交的五条武将元数据）与其新测试由 P4 条目记账。
- 验证：五包合入后全量 `Ran 2811 tests OK (skipped=2)`（基线 2630 → 2811：第一波 +102、AI 导入第四次返工 +27、数据包 +48、文档示例测试 +4；测试文件 188 → 196）；`validate_skills.py --counts` 全 OK（三战 137 / config 171 / special_states 13 / 测试文件 196 / 用例 2811）。主会话独立探针：五兵之烈五个分支行为、降防 65% / 75% / 36% 锚点、虚弱期间普攻 227 次里 65 次零伤害；大陨石术 240 局召唤回合分布 81 / 108 / 51、四种控制各命中 154 / 161 / 156 / 159 局、陨石 1200 次机会命中 425 次、立即结算 568 次系数全部等于 0.666 × (1 + 8 − 回合)；网页端实测刘秀对 ST曹彰单挑，未装备 / 倚天剑 / 金马槊分别走降防 / 只伤害 / 伤害 + 虚弱分支。
- 遗留/注意：主库计数定为武将 78 → 80（三战 66 → 67、自定义 12 → 13）、战法 135 → 137（117 → 118、18 → 19）、`special_states` 12 → 13（空效果标记状态「陨星」，照玉玺写法）、`skill_config.json` 169 → 171；两新武将典藏 / 动态未开放、默认兵种骑兵、立绘占位；`guide` 与 README 等文档的测试文件数 / 用例数按第一波数字写入，P4 落定后补一条提交回填。
### 2026-12-28 · ZCode（GLM 主会话监控复核 + GLM-5.3-Flash 子代理分两波） · 维护（无版本号）：持节镇西手调适配 + 清理同名测试武将 + 立绘入库 + 文档数据同步
- 做了什么：用户五条裁决（不升版本号、不写更新说明）。①持节镇西谋略条缩放按用户手调改为 a=200、b=200、c=1（`11c9ba0`，与 v5.32 手调武力 / 统率两条同为 a=b），`tests/test_st_wei_guan.py` 按新口径适配（翻倍点 200、三倍点 400，`b033ae9`）——上文 v5.32 条目里「谋略条仍是 v5.11 旧校准——是否有意待用户确认」至此有了结论（旧日志按原样保留，不改）；②典藏 / 动态按钮提示不改；③删除与主库同名的 4 名示例队伍测试武将（吕布 `custom_generals__team1_0`、张辽 `custom_generals__team1_1`、曹操 `custom_generals__team0_0`、赵云 `xiliang_vs_baima__team1_1`）及其 4 条 `test_team_config.json` 配置，连带删除因此成为孤儿的 5 条测试战法（不攻 `arena_disarm_active`、当锋摧决 `arena_weapon_and_silence`、破阵摧坚 `arena_prepared_strike`、刮骨疗毒 `arena_recover_command`、横扫千军 `arena_weapon_strike`——最后一条是 v5.38 已删「马超」变体的自带）及其 `skill_config.json` 条目，`data/meta.json` 的 `library_groups` 同步为 main 78 / 135、test 39 / 34（`d784819`）；④立绘 10 张入库（华佗、夏侯渊、徐庶、貂蝉、马超、黄月英及典藏，`d8aa0fc`），`data/立绘/` 114 → 124 张；⑤文档数据同步（两份 README、阅读指南头部 / §1 / §6 / §9 / 附录 A 整树重生成、WEB_UI_PLAN、维护注意事项、本条目），并把对照金样 `tests/unified_parity_golden.json` 里 5 条已删测试战法留下的 150 条孤儿快照清理掉（`--regen` 重新生成后逐键 / 逐行比对：旧 = 新 + 恰好 150 条孤儿键，其余逐字节一致）。
- 关键文件：`battle_arena/data/test_generals.json`、`battle_arena/data/test_skills.json`、`battle_arena/data/test_team_config.json`、`battle_arena/data/skill_config.json`、`battle_arena/data/meta.json`、`battle_arena/data/立绘/`（+10 张）、`battle_arena/tests/test_st_wei_guan.py`、`battle_arena/tests/unified_parity_golden.json`、`battle_arena/README.md`、`battle_arena/data/README.md`、`Guide/项目阅读指南/项目阅读指南.md`、`Guide/对战网页设计计划/WEB_UI_PLAN.md`、`Guide/维护注意事项.md`、`AI协作日志.md`。
- 验证：合并后全量 `Ran 2630 tests OK (skipped=2)`（2635 → 2630：对照金样按每条原生测试战法生成 1 条用例，删掉的 5 条战法各带走 1 条；测试文件仍 188 个 `.py`）；`validate_skills.py` 默认模式与 `--counts` 全过（三战 135 / 测试 34 / config 169 / special_states 12 / 测试文件 188 / 用例 2630）；金样重生成前后比对通过（其余键值与文本逐字节一致，`unified_parity_golden_pre_v481.json` 历史参照未动）。
- 遗留/注意：样例配置文件 `samples\*.json` 与依赖样例的单元测试未删（`samples/` 仍为常设 12 份随库 + 24 份未提交本地实测样例）；无关孤儿 `my_final_aura` 未动；本机未入库的 `general_config.json` / `team_data.json` 本地改动与未跟踪样例照旧留在工作区，不属本轮提交。

### 2026-12-27 · ZCode（GLM 主会话监控复核 + 三个 GLM-5.3-Flash 子代理独立工作树并行 + 收口子代理） · v5.38 有效进阶数补全（直接回复 × 进阶、典藏 / 动态计入进阶）+ 删除示例队变体「马超」+ 动作内阵亡即停
- 做了什么：按用户 2026-12-27 三点需求（①删掉示例队变体「马超」及相关测试；②直接回复动作也应受进阶加成影响；③典藏 / 动态激活在计算进阶增减伤和治疗加成时都算作进阶一次）实施，计划文件 `.zcode/plans/advancement-heal-and-sample-variant-v5.38.md`（§3 口径 R1–R7；基线 = main `4935d7f` 即 v5.37）。口径摘要：R1/R2 删除示例队变体「马超」`xiliang_vs_baima__team0_1`（`test_generals.json` / `test_team_config.json` 各删一条，meta 测试库武将 44 → 43），`test_data_files.py` 主库 / 测试库重名豁免从「所有 sample_team 来源」收紧为显式历史名单 4 个 uid（其余 4 个历史变体、样例文件与迁移工具不动）；R3 所有按回复率计算的回复都乘进阶系数（补齐框架四处缺口——`action_executor._execute_recovery` 与 `skill_trigger_system` 三处；固定数值回复与按伤害比例回复不变）；R4/R6 有效进阶数 n = 进阶数 + (典藏已激活 ? 1 : 0) + (动态已激活 ? 1 : 0)，上限 7（`advancement_stars` 本身仍 0–5），用于且仅用于进阶增伤 / 进阶减伤 / 治疗加成，持续伤害施加时冻结的进阶同样取有效进阶数；R5 战法里声明的 `ADVANCEMENT` 来源加成仍只读进阶数本身；R7（主会话回归时发现的既有崩溃，顺带修）执行者在某个动作内部阵亡（或战斗已终局）后，该动作剩余的目标不再结算、不抛异常——「梦桃园」关羽发动【梦·威震华夏】打敌军全体中途被反击致死抛 `InvalidDamageParticipantError`。执行方式：P1（`63312a6`）/ P2（`c48a20f` 代码 + `52663e3` 文档）/ P3（`9236e1b`）三个 GLM-5.3-Flash 子代理在独立 git 工作树并行，主会话监控 / 集成复核 / 内置浏览器实测，收口子代理同步跨包文档与计数锚点（本条目、阅读指南、两份 README、WEB_UI_PLAN、CUSTOM_SKILLS 双镜像、维护注意事项、`validate_skills.py --counts` 锚点）。
- 关键文件：`battle_arena/data/test_generals.json`、`battle_arena/data/test_team_config.json`、`battle_arena/data/meta.json`、`tests/test_data_files.py`、`tests/test_web_data.py`、`tests/test_web_server.py`、引擎 `sgs_v2/battle_core/`（`unit.py` / `damage_system.py` / 治疗调用点 / 冻结事实，逐条登记 `Guide/引擎说明/VENDORED_ENGINE_NOTICE.md`）、框架 `builder.py` / `action_executor.py` / `skill_trigger_system.py`、新测试 `tests/test_advancement_bonus_v538.py`（32 例）/ `tests/test_dead_actor_mid_action.py`（3 例）、CUSTOM_SKILLS / CUSTOM_GENERALS 双镜像、`battle_arena/data/README.md`、`battle_arena/README.md`、`Guide/维护注意事项.md`、`Guide/暂未实现部分/三战官方战法暂未实现机制.md`、`Guide/项目阅读指南/项目阅读指南.md`、`Guide/对战网页设计计划/WEB_UI_PLAN.md`、`AI协作日志.md`。
- 验证：集成后全量 `Ran 2635 tests OK (skipped=2)`（基线 2599 → 2635，+36：P1 +1 / P2 +32 / P3 +3），测试文件 186 → 188；`validate_skills.py` 默认模式与 `--counts` 全过（三战 135 / 测试 39 / config 174 / 测试文件 188 / 用例 2635）；主会话回归：进阶 0 且无典藏 / 动态的对局与改前逐字节一致（内联 3 组 + `samples/` 全部配置 × 3 种子、用户真实队伍两两 21 组 × 3 种子，差异全部归因到带典藏 / 动态或进阶 > 0 的武将）。
- 遗留/注意：行为变化范围——武将有进阶或带典藏 / 动态皮肤时，直接回复量与进阶增减伤会变；进阶 0 且无典藏 / 动态的对局逐字节不变；固定数值回复与按伤害比例回复（倒戈 / 攻心等）不乘进阶。用户主目录仍有未提交的 `data/skills.json` 手改（`st_chi_jie_zhen_xi` 触发器）与 9 张新立绘、`picture/`、`sound/`，工作树一律用已提交版本。

### 2026-12-27 · Antigravity（主代理 Neon XHigh 统筹美术/复核验收 + 4 路并行 Neon (High) 子代理） · v5.37 装备铸造三国志国风厚涂舞台、天降扇形圣光、五档发光书法与真实打铁音效升级
- 做了什么：按用户最新美术与体验要求（弃用西式工坊风、回归《三国志·战略版》国风厚涂半写实画风，精简为「单面石墙 + 锻炉烟囱 + 铁砧」与左墙汉剑/武将盔甲/绿缨长枪、右墙传统锻造工具，融合「天降扇形圣光」、极简象牙白图标、五档光荣风发光毛笔书法词条、贴底紧凑操作区及根目录 `sound/` 真实打铁/碎裂采样），先完成美术效果图打样并获用户拍板，随后导出正式底图并拆分为 4 路零冲突高思考 Neon 子代理并行实施（后端零改动）：
  - ① **国风底图与真实采样资产**：导出 `web/forge_stage_bg.jpg`（`1280×720` 国风厚涂熄火单面石墙底图，融合 `picture/` 汉剑/长枪/石砖质感与项目武将立绘玄铁鎏金兽面鱼鳞甲风格，四周水墨暗角晕染）；`web/sfx/` 收录 4 份真实打铁/碎裂采样（`anvil_hit_1~3.mp3` + `forge_break.mp3`），`web/forge_audio.js` 升级为「真实采样 + Web Audio 混音增强」双轨引擎（含亚毫秒瞬态起音对齐与离线无损回退）。
  - ② **极简象牙白图标与五档发光书法 `web/forge_art.js`**：17 套装备图样全部重构为 `120×120` 极简象牙白扁平剪影（负空间镂空 + 品质色外辉光），同步对齐 `RUNES_SVG`/`CRACKS_SVG`；新增 `renderCalligraphySVG(text, theme)` 生成光荣/三战风格发光毛笔书法 SVG（覆盖 `匠神赐福` / `神兵降世` / `珍品铸成` / `特技觉醒` / `品质提升` 五档配色与光晕）。
  - ③ **16:9 坐标锁定与三画布特效 `web/forge_fx.js`**：舞台重构为严格 `16:9` 的 `.forge-scene`，`canvas.forge-fire-canvas` 升级为拱口裁切 3 层 FBM 湍流多火舌实时炉火 + 炽炭裂纹 + 升腾细烟 + 整面石墙/兵器动态暖橙反光（空位彻底停帧省电）；新增 `canvas.forge-beam-canvas` 实现「天降扇形圣光束」（光柱降临 → 展开成品质色扇形光锥 + 7 道丁达尔光柱 + 尘埃微粒 + 铁砧光池，底缘平滑归零）；完整实装五档书法触发优先级（`匠神赐福` > `神兵降世` > `珍品铸成` > `特技觉醒` > `品质提升`）并与第 3 锤彩蛋联动。
  - ④ **放大舞台与贴底紧凑底栏 `web/styles.css` + `web/app.js` + `tests/test_web_data.py`**：将舞台与 `.forge-info` 合并为一体化面板，收紧贴底单行装备条、缩小美化居中鎏金「锻造」按钮（`142×34px`）、动态取走提示小字与紧凑胶囊结果条（珍品胜出 `.is-gold`）；`forgeStageSnapshot` 完整透传 `skills` 副本；契约测试新增对 `/forge_stage_bg.jpg`、`/sfx/*.mp3`、`renderCalligraphySVG`、`forge-scene`、`forge-beam-canvas` 与五档书法词条的锁定。
- 关键文件：`battle_arena/battle_arena/web/forge_stage_bg.jpg`（新建）、`battle_arena/battle_arena/web/sfx/*.mp3`（新建 4 份）、`battle_arena/battle_arena/web/forge_art.js`、`battle_arena/battle_arena/web/forge_audio.js`、`battle_arena/battle_arena/web/forge_fx.js`、`battle_arena/battle_arena/web/styles.css`、`battle_arena/battle_arena/web/app.js`、`battle_arena/tests/test_web_data.py`、`Guide/对战网页设计计划/WEB_UI_PLAN.md`、`AI协作日志.md`。
- 验证：4 份 JS 全部 `node --check` 退出码 0、`styles.css` 花括号配平；全量单元测试 **`Ran 2599 tests in 155.405s OK (skipped=2)`**；隔离临时数据服务（端口 8491，真实 `equipment_data.json` 零污染）真浏览器四视口（`1280×720` / `390×844` / `360×640` / `844×390`）实机验收 0 控制台报错、0 失败请求，实测熄火待机、实时 FBM 炉火、天降扇形圣光、自然触发「特技觉醒」紫光书法、点击铁砧取走入库、切换防具动态提示与手机全屏自适应；针对首轮截屏再精调两项（扇形光锥底缘平滑归零消除截断线、`1280×720` 一屏完整无多余滚动与 `844×390` 横屏满幅 `16:9` 无两侧黑边）并二次截屏复验通过、`test_web_data` 58/58 全绿。
- 2026-12-27 性能降载、厚涂铁锤重绘、提示条消失规则与装备库按钮右对齐收尾：① **炉火与圣光 10× 级性能优化**（`forge_fx.js` + `styles.css`）：炉火/圣光两张软体积光画布物理宽封顶 `480px`（`dpr=1` GPU 双线性放大，降填 ~8× 像素）、离屏 FBM 缓冲由 `84×68` 三倍频五舌降至 `44×36` 二倍频三舌并节流至 16–21fps、预烘焙环境火光反照贴图与烟雾精灵（消除帧内渐变分配）、稳态天降扇形圣光整帧离屏缓存（`drawImage` 单次复绘 + 纯圆尘埃微粒，降载 ~96%）、静置持物态主循环节流至 ~18fps 且空前景跳过重绘、移除高热度 `is-heat-3` CSS `filter` 动画并将 `.silhouette-svg` 阴影由 4 层精简为 2 层 GPU 合成；② **三国志国风厚涂铁锤重绘**：新增透明底厚涂玄铁锻造重锤 `web/forge_hammer.png`（69KB，`380×340` 无白边，画风与 `forge_stage_bg.jpg` 墙面工具完全一致），`forge_art.js` 导出 `HAMMER_HTML` 并去塑料化同步暗铁兜底 `HAMMER_SVG`；③ **结果提示条自动消失规则**（`app.js`）：取走锻造成功装备后（槽位清空或 `dismissForgeResult('success')`）成功提示条立即消失；锻造失败提示条在切换路由、子页（装备库/装备铸造）或四类页签后自动清除（`dismissForgeResult('fail')`）；④ **装备库行尾操作按钮固定靠右与图标映射文档**：`app.js` 详情列包入 `.equip-detail-inner`（横屏 flex + `.equip-row-actions { margin-left: auto }` 固定贴齐每行最右侧，竖屏 `display: contents` 保持原折行卡片）；在 `WEB_UI_PLAN.md` 补全 17 套极简剪影与装备名关键词自动映射对照表，并同步更新 `项目阅读指南.md`、`手机端说明.md`、`battle_arena/README.md` 与 `test_web_data.py`。
- 遗留/注意：已按用户要求完成本地 commit 与 `u-<短SHA12>` 带注释标签（未执行 `git push`，交由用户自行推送）。

### 2026-12-26 · Antigravity（主代理 Neon XHigh 统筹复核验收 + 5 路并行 Neon (High) 子代理重铸） · v5.36 装备铸造精绘动画舞台、清脆金铁音效与中轴居中重构
- 做了什么：根据用户试玩反馈（初版 Helium 绘制偏粗糙、打铁声像闷鼓、精简布局与点击取走交互），拆分为 5 路零重叠模块由高思考度 Neon 子代理并行重铸（后端零改动）：
  - ① **精绘原画 `web/forge_art.js`**（`window.ForgeArt`）：双层拆分青石玄铁铸剑炉（错缝石砖 / 11 块楔形拱券石 / 兽衔铁环 / 16 块立体灼炭 / 镂空拱口供夹层流体火焰燃出）、雕塑感玄铁铁砧（微翘砧角 / 锤痕砧面 / 双铁箍老榆木墩台）、3 档压扁形变红热毛坯、八角重铁锤、17 套 `180×112` 高精度博物馆级古风器物 SVG（覆盖 145/145 装备，113 组唯一 `ffx-art-*` 渐变零冲突）与八卦铭文/熔岩裂纹 SVG；
  - ② **清脆金铁音效 `web/forge_audio.js`**（`window.ForgeAudio`）：彻底移除大鼓低音下扫，改用 `1046–1410Hz` 起步 8 组钢砧高频非谐模态簇 + 微失谐拍频 + `3800–7800Hz` 硬钢瞬态脆点合成清脆「铛！→ 铛！→ 叮锵——！」三锤递进打铁声；重做清越分档成功音（钢锋轻吟 / 双音刃鸣 / 玉磬和声 / 五声编钟龙吟）与取走收器音；精雕**火焰爆燃（WaveShaper 饱和呼轰 + 7 颗爆裂火星）+ 铁器断裂（3 连高频绷断咔嚓崩 + 5 颗碎铁渣重力二次弹跳叮当声）+ 焦烟「滋——」**失败混合音；
  - ③ **双画布特效编排 `web/forge_fx.js`**（`window.ForgeFX`）：后景 `canvas.forge-fire-canvas` 夹层实时流体多层火焰 + 砖壁/砧面漫反射摇曳光（空位待机彻底停帧省电）；前景 `canvas.forge-particles` 挥锤破风弧光拖影、十字星芒、贴合砧面透视椭圆冲击波、双层流星火花（砧面+地面双弹跳）、螺旋金箔与 22 块立体明暗崩裂残渣；完整 2+3 锤时间轴与点击铁砧装备取走微动效 `playTakeOut()`；
  - ④ **放大舞台与中轴居中样式 `web/styles.css`**：舞台放大至 PC `312px` / 竖屏 `252px` / 极窄 `228px` / 横屏矮窗 `192px`，锻炉/铁砧/图样同步放大 ~1.5×；居中装备信息条与结果条；重做居中精雕鎏金「锻造」主按钮（双层鎏金边、内嵌雕框、悬停金属扫光、熔炉脉动禁用态）与按钮下方居中取走提示小字；铁砧器物支持悬停上浮金晕与化光取走动效；
  - ⑤ **界面接入与契约测试 `index.html` / `app.js` / `tests/test_web_data.py`**：按顺序引入 `/forge_art.js` → `/forge_audio.js` → `/forge_fx.js` → `/app.js`；删除锻造次数（`.forge-count`）、概率框（`.forge-odds`）与「放下」按钮，新增随页签动态切换的取走提示（`点击铁砧上的武器/防具/坐骑/宝物图标，取走…`）及 `takeForgeSlotItem()` 点击铁砧取走逻辑（原 `equipmentAction` 结构不变）；同步更新前端契约测试锁定三模块与 17 套图样、13 项音频接口与样式配平。
- 关键文件：`battle_arena/battle_arena/web/forge_art.js`（新建）、`battle_arena/battle_arena/web/forge_audio.js`（新建）、`battle_arena/battle_arena/web/forge_fx.js`（重写）、`battle_arena/battle_arena/web/styles.css`、`battle_arena/battle_arena/web/index.html`、`battle_arena/battle_arena/web/app.js`、`battle_arena/tests/test_web_data.py`、`Guide/对战网页设计计划/WEB_UI_PLAN.md`、`Guide/手机app设计说明/手机端说明.md`、`AI协作日志.md`。
- 验证：4 份 JS 全部 `node --check` 退出码 0；全量单元测试 **`Ran 2599 tests in 152.068s OK (skipped=2)`**；隔离临时数据服务（端口 8492，带 `_reload_catalog` 补丁与 `save_state` 写入护栏，真实 `equipment_data.json` 零污染）真浏览器验收 0 控制台报错、0 失败请求，完整验证流体炉火、挥锤落点、四类精绘器物图样、四页签动态取走小字、点击铁砧取走入库、疾速连锻热度攀升与损毁回归空砧、点击跳过、切页中断与四视口（`1280×720` / `390×844` / `360×640` / `844×390`）零横向溢出；根据高清截屏复核再做最后一轮 4 项精调（`1280×720` 整页一屏零纵滚动、铁锤高举不越顶、提亮取走提示小字、微调炉砧上下边距）并复跑 `test_web_data` 58/58 全绿。
- 遗留/注意：已随 v5.36 提交并双推（GitHub + Gitee 及 `u-<短SHA12>` 标签），后续将根据用户和玩家试玩反馈持续微调视觉与音效细节。
- 2026-12-27 音效追加升级（结合根目录 `sound/` 用户搜集的真实采样）：新增 `battle_arena/battle_arena/web/sfx/`（`anvil_hit_1.mp3` 45KB / `anvil_hit_2.mp3` 24KB / `anvil_hit_3.mp3` 50KB 精裁单锤 / `forge_break.mp3` 181KB，合计 ~300KB）；`forge_audio.js` 升级为「真实采样 + Web Audio 混音增强」双轨引擎——进入铸造页时 `preload()` 后台拉取原始字节、`unlock()` 解码并自动亚毫秒瞬态起音对齐（消除 MP3 开头静音），第 1/2/3 锤以三份真实铁砧采样轮换+递进变调并叠加第 3 锤剑吟泛音，锻造成功叠加轻脆真钢砧定音，锻造失败以真实 `forge_break.mp3` 轰裂碎塌为主体混合炉火爆燃热浪、高音脆铁断口与残火焦烟「滋——」；无网络/解码失败自动无损回退原纯合成器；同步更新 `test_web_data.py` 锁定 4 份采样与引擎契约。

### 2026-12-26 · ZCode（第二波收口 GLM-5.3 子代理；第一波七包并行由主会话合并） · v5.35 回复规则 + 装备阶段 + 新武将 + 剩余 45 条特技
- 做了什么：第二波收口（第一波 P1–P7 独立工作树已由主会话逐分支合入集成分支）——①回复规则 6 处数据修正（`recovery` 删 `attribute`：百战无怯 / 垒实迎击 / 操权御衡 / 梦·仁德载世第一段 / 妖气 / 佳人；用户裁决「不受属性影响的回复直接用兵力回复计算」）+ 两个 ST 测试补「回复量 = min(CEIL(兵力回复×系数), 伤兵池)、与智力无关」断言；②袁术挂自带 `fu_ming_zi_li`（general_config 本地文件已是「符命自立」）+ 真实武将库出战两回合必得玉玺测试；③web_data 补 `yellow_turban` 透传 + 张角测试；④`equipment_skills.json` 45 条翻转（实装 77 → 106/107 只剩好学；静态 16 条 `bonus` 保留）+ forge / batch1 / batch3 / batch5 测试同步；⑤新建 `tests/test_equipment_integration_v535.py` 真实持有者集成 22 例（17 组持有者×特技 + 装备阶段三句文案顺序 + 破坏封印恢复，走 build_battle_config 的 equipment_loadout 通道、临时数据目录不碰用户数据）；⑥两份 xlsx 就地重导（特技列表 29 行 J/K 翻转、装备清单 20 行去「（未实装）」，行数不变，openpyxl 读回逐行核对）；⑦文档同步（README×2 / data/README / 维护注意事项 / 项目阅读指南版本表 v5.35 行 / CUSTOM_SKILLS 双镜像 6.5 节 / CUSTOM_GENERALS / ROUND_PHASES 双镜像 / 暂未实现机制第五节只剩好学 / VENDORED_ENGINE_NOTICE v5.35 批次 / 手机端说明 / AI协作日志）；⑧parity 金样 `--regen`（纯新增 100 条 jiang_xing_qi_ji 快照）；⑨主会话复核返工：乔装 +6pp 扩到触发器层（`skill_trigger_system._chance` 新增 `_control_trigger_bonus`——自带槽控制触发器、控制动作满概率时触发概率加成，动作自带掷点走既有动作层、不双加；与千钧 / 天机叠加），吕蒙真实断言 0.56/0.50，batch9 恒跳过用例改 monkeypatch 等价断言（skipped 回到 2）；⑩主会话内置浏览器实测后第二轮小返工（战报文案三处，数值不变）：register_state_modifier 加可选 `note` 键（发动行效果子句，文案写在定义 JSON——济世 / 机巧 / 行雨 / 奇门 / 乔装 / 望族六个定义已写；望族放宽「只写 note 无操作键」，动作登记 note_only 条目，效果走顶层 trigger_chance_overrides）、冲阵 / 踩踏扣兵行去掉「（SPEED实时值 … × N%）」公式尾巴、济世的 target_all_team 改写挪到 group 展开之前并抑制内层二次改写（每名我军一行「获得」、无「被刷新」行）；⑪第三轮实测返工（装备发动行名字规则）：省不省名字由**整行**决定——效果全部作用于自己时子句省略名字，只要有一条作用于别人，作用于自己的子句也带名字（report.py 子句渲染带 (文本, self 标记)、flush_cast 按整行统一决定前缀；cast_note 子句是描述性文字不参与判定、永不加前缀；混合恢复子句同样带名字）。混合行命中排查：奸雄（我军群体 2-3 人洞察）、道纲（黄巾军/仙人标签含自己）、长健 / 锋啸 / 神算 / 天命（FIXED_ALL_TEAM 全队状态）共 6 条——如奸雄「曹操 发动特技【奸雄】，华佗 获得状态【洞察】；曹操 获得状态【洞察】」。简版战报按块聚合不走子句合并，不受影响。新增用例 +6（奸雄/锋啸/长健真实逐字 + 内联桩位置/cast_note/全自己 + 混合恢复），用例 2594。
- 关键文件：`data/skills.json`、`data/equipment_skill_defs_batch5.json`、`data/generals.json`、`data/equipment_skills.json`、`battle_arena/web_data.py`、`tests/`（ST×2 / fu_ming_zi_li / web_data / equipment_forge / batch1 / batch3 / batch5 / 新集成文件）、`Guide/装备/` 两份 xlsx、上列全部文档。
- 遗留/注意：①「灵机一动魅力行带数值」预期落 parity 金样——实际未落（灵机一动是 actions 风格条目、不在 parity 覆盖范围），金样变化仅 jiang_xing_qi_ji 新增；②（主会话复核返工，已解决）乔装「控制判定 +6pp」初版只作用于动作层、对吕蒙真实自带（白衣渡江：两个 50% 控制触发器 + 满概率控制动作）无效——返工在 `skill_trigger_system._chance` 加触发器层消费：自带槽里「动作树含控制类状态且控制动作满概率」的触发器触发概率吃登记的 `apply_chance_add`（floor/cap 之前；控制动作自带掷点由动作层加成、同一控制效果不双加；与千钧 / 天机叠加相加）——真实断言带乔装 0.56 / 不带 0.50，遇袭段保留；③batch9 恒跳过的「unit_labels 缺失场景」用例改造为 monkeypatch 等价断言（查询抛错 / 返回 False → 奇门按无标签处理），全量回到 skipped=2；④守门测试已由主会话登记第一波新字段消费点；⑤`register_state_modifier` 只对登记之后的施加生效（库内相关自带均为指挥战法不受影响）。
- 验证：全量 `Ran 2598 tests OK (skipped=3)`（基线 2316 → 2598，新增 282；初跑记录）→ 乔装返工 + batch9 用例改造后复跑 `Ran 2598 tests OK (skipped=2)`（无恒跳过）；`validate_skills.py` 与 `--counts` 输出见交付报告；两份 xlsx 读回与 JSON 逐行一致（特技列表已实装 106）。
### 2026-12-26 · ZCode（主会话监控复核 + 第一波六个 GLM-5.3 子代理并行 + 第二波 D 整合文档子代理） · v5.34 装备特技大批实装 + 装备槽 2 → 8
- 做了什么：30 件新装备入目录（83 → 113 件：武器 15 / 防具 10 / 宝物 5）、56 条特技实装（实装 21 → 77＝静态属性类 16 + 引擎定义 61；未实装 86 → 30）、装备槽 2 → 8、威慑 / 破坏 / 不可驱散三口径落地、联动机制六件套（`source_skill_ids` / 伤害事件 runtime 条件 / `echo_skill_damage` / `echo_skill_action` / `same_faction_as_owner` / `max_judgements` / `actor_troops_ratio_below`）、两份参考表就地更新与全部文档同步。计划文件 `.zcode/plans/equipment-completion-v5.34.md`（含 §0 用户裁决六条：天公 = 五雷轰顶「随机单体谋略伤害」段额外一次；明略只获得其中一种状态；装备加成不能被驱散、只能被破坏禁用；威慑不影响装备特技、只封武将战法；分步实现；30 件装备品级按计划建议表）。
- 执行方式（用户指定 swarm it）：第一波六个子代理同时启动（GLM-5.3-Flash，思考最高）——A 目录包（`equipment_catalog.json` 30 件 + 锻造测试）/ B1 引擎包（`skill_runtime.py` 槽位 8、伪报豁免 `is_equipment_slot`、威慑跳装备槽、破坏禁用、`intrinsic_removable`、`load_skill_defs` 分批合并 + `test_equipment_slots` / `test_equipment_battle`）/ B2 联动包（联动机制四件套 + `equipment_skill_defs_batch2.json` 天公 / 奇袭 / 连营 / 天命 + `test_equipment_link_framework` / `test_equipment_skills_batch2`）/ C1 状态施加包（batch3）/ C2 数值包（batch4）/ C3 触发包（batch5）；全部通过主会话复核后启动第二波 D 整合与文档包（元数据翻转 56 条、两份 xlsx、12+ 份文档、全仓 grep）。主会话只做监控与复核；闸门 = 各包自测全绿 + B1 另跑 forge / data 回归 + B2 另跑 batch1 回归。
- 返工记录（主会话第一轮复核打回，第二轮做成精确实现）：①连营——原实现「每次施放都判定、系数固定 0.82」→ 改为「火烧连营首次施放时只判定一次 30%（`max_judgements`）+ `echo_skill_action` 引用其灼烧段原样重放」；②奇袭——原实现「对所有持计穷敌军补刀」→ 改为「按伤害事件对被自带战法伤害命中且持计穷的目标补刀」（依赖伤害事件 runtime 条件反查）；③周旋口径同样按精确实现校正（`actor_troops_ratio_below` 严格低于 70%）。
- 四条本版不实装及原因（计划 60 条 − 实装 56 条；均在「暂未实现机制」5.4 按缺口留档）：冲阵 / 踩踏——缺「直接损失兵力（不走伤害公式）」的动作（损失量 = 速度 × 280% / 35%）；奸雄——缺「到本人行动结束为止」的状态到期锚点（首回合群体洞察、行动后消失）；灼裂——反击状态缺伤害率与生效次数通道（首回合反击 125%、最多 2 次）。
- 关键文件：`battle_arena/data/`（`equipment_catalog.json` / `equipment_skills.json` / `equipment_skill_defs_batch2..5.json` 四个新文件）；引擎 `sgs_v2/battle_core/`（`skill_runtime.py` / `trigger_system.py` / `false_report_integration.py` / `intimidation_integration.py` / `intimidation_seal_support.py`）；框架（`builder.py` / `equipment.py` / `state_mutation.py` / `action_specs.py` / `action_executor.py` / `config.py` / `skill_trigger_system.py` / `web_data.py`）；测试 +6 新文件与 2 处追加；文档（README×2、维护注意事项、项目阅读指南、WEB_UI_PLAN、暂未实现机制、CUSTOM_SKILLS 双镜像——此前漂移 38 行已重新对齐、ROUND_PHASES 双镜像、手机端说明、AI协作日志、两份 xlsx）。
- 验证：全量 `Ran 2316 tests OK (skipped=2)`（基线 2105 → 2316，新增 211）——`test_equipment_forge` 74（+2）、`test_equipment_battle` 20（+1）、`test_equipment_slots` 15（新）、`test_equipment_skills_batch1` 13、`test_equipment_link_framework` 36（新）、`test_equipment_skills_batch2..5` 29 / 43 / 51 / 34（新）；`test_web_data` 56 / `test_web_server` 56 不变；无装备基线 7 组对比全部 IDENTICAL；两份 xlsx 用 openpyxl 读回逐行与 JSON 核对一致（装备清单 145 行四工作表、序号 防具 1–32 / 武器 33–72 / 宝物 73–119 / 坐骑 120–145；特技列表已实装 77 行）。
- 数据事实（只记录、不改）：马超、华佗、夏侯渊、貂蝉不在 `generals.json`；袁绍阵营为「汉」且无自带战法——对应特技（神威 / 神医 / 奇袭 / 佳人 / 天命）定义已写好，武将录入后由元数据自动生效。**留档**：装备的六维属性加成（装备自带属性 + 静态属性类特技）是开战前并入面板数值的，破坏暂时禁不掉——留到下一步单独做。
- 遗留/注意：剩余 30 条未实装按缺口分类留档（各缺一小块框架 23 / 需新机制 6 / 战斗外 1）；实装一批同步一批文档。

### 2026-12-26 · ZCode（主会话监控复核 + 七个 GLM-5.3 子代理并行实施） · v5.33 装备系统：顶栏「库藏」（装备库 / 装备铸造）
- 执行方式（用户指定，同 v5.32 模式）：按文件归属拆七包、等量子代理同时启动（子代理 5.3-flash，思考最高）——A 装备核心（`equipment.py` + `equipment_catalog.json` / `equipment_skills.json` + `test_equipment_forge.py`）/ B 存储与接口（`equipment_data.py`、`web_server.py`、`app_update.py` 保护清单、`MainActivity.kt`、两份 `.gitignore`）/ C 战斗接入（`config.py`、`builder.py`、vendored `skill_runtime.py` 槽位、`web_data.py`）/ D 前端逻辑（`app.js` / `index.html` + 契约测试）/ E 前端样式（`styles.css` 文末 v5.33 区块）/ F 特技第一批（`equipment_skill_defs.json` 五个 PASSIVE，C 完成后启动）/ G 文档（本条目与七份文档）；主会话只做监控、集成复核、内置浏览器实测与收尾。计划文件 `.zcode/plans/equipment-arsenal-v5.33.md` 为七包共同依据。
- 需求与裁决要点：评级按飞书表（T0 传说 > T1 史诗 > T2 稀有 > T3 罕见；表里没有的 / 标「未评估」的一律 T2 且 `provisional_tier`）；四类（武器 / 防具 / 坐骑 / 宝物）全部可锻造、各一个锻造位；失败计数记在装备上（1% 起逐次翻倍、封顶 50%）；凡品 / 精品通用装备名先拟草稿待用户改；翻羽专属特技采用「踔厉」；未收录通用特技部位：利爪 / 无畏 / 明朗 → 武器、轻盈 → 坐骑、其余（暴躁 / 修身 / 回元 / 守心 / 集智、学识 / 幸运）→ 宝物；容量 300、丢弃二次确认；特技不受伪报影响、id 前缀 `eq_`；本地装备数据加入 PC 与安卓保护清单；来源只做展示；不做材料 / 货币 / 双倍锻造 / 锻造官 / 批量出售 / 货布商店 / 图标绘制；`general_config.json`、`team_data.json`、`samples/`、`test for balance/` 为用户本地文件默认不提交。
- 内容概述：顶栏「战法库」后新增「库藏」（`#/arsenal`，竖屏抽屉同序）——「装备库」（排序 / 类型 / 品质筛选、搜索、容量 N/300、行内穿戴 / 卸下 / 放入锻造位 / 丢弃二次确认，未实装特技标「未实装」）与「装备铸造」（四类型 × 各一锻造位、失败概率与品质分布 64/25/10/1 展示、放下、结果文案逐字 `outcome.summary`）；武将详情「装备」页签实装（四槽点开「选装备」弹窗——库中该类型全部装备、当前穿戴标「当前穿戴」、可顶替其他武将；下方「持有装备」为混合列表：穿戴中在前可卸下、库中无人穿戴在后可穿上，最多 24 件；一将每类一件、一件一人、同类型自动顶替）；武将详情「详情」页与**武将库卡片**金色装备加成（`equipment_bonuses` + `.attr-equip-bonus`；布阵卡不显示六维、无此标注）；`GET/POST /api/equipment`（forge / set-forge-slot / equip / unequip / discard 五 action，写后整体返回最新状态）；战斗接入（六维属性累加、装备特技进引擎 `EQUIPMENT_1/2` 槽——vendored 批次登记、豁免伪报、不计携带上限不参与同名 / 拓印校验；无装备数据文件或无人穿戴时战斗输出与改前逐字节一致）；`lineupSlotData` 带装备签名，换装 / 重锻后旧战报失效。数据：`equipment_catalog.json`（83 件具名装备：防具 14 / 武器 17 / 宝物 34 / 坐骑 18 + 四档品质与锻造参数）、`equipment_skills.json`（107 条特技元数据，实装 21 个＝静态属性类 16 + 引擎定义 5）、`equipment_skill_defs.json`（首批 5 个 PASSIVE：疾驰 / 突进 / 护主 / 出奇 = 前 2 回合对应属性 +25、活力 = 统率 +5%；独立于 skills.json，不进携带库 / 拓印）、`equipment_data.json`（纯本地不提交，保护清单三处 `app_update.py` / `MainActivity.kt` / 两份 `.gitignore` 同步）；未实装 86 条逐条留档于「暂未实现机制」新增「装备特技」一节（按部位分组；后续每批 15–18 个）。
- 验证：全量 `Ran 2105 tests OK (skipped=2)`（2026-12-26；基线 1972 → 2105，新增 133）——`test_equipment_forge.py` 72、`test_equipment_data.py` 24、`test_equipment_battle.py` 19、`test_equipment_skills_batch1.py` 13、`test_web_server.py` 56（其中 v5.33 新增 4：`EquipmentApiTests`）、`test_web_data.py` 56（其中 v5.33 新增 1：`test_arsenal_equipment_frontend_contract`）；`tests/` 目录 169 个 .py；`node --check` 通过、styles.css 花括号配平。内置浏览器实测（临时数据副本；1280×720 / 390×844 / 360×640 / 844×390）八项全过：①库藏入口（顶栏与竖屏抽屉）默认「装备库」、空库提示与「可容纳 0/300」正确；②铸造：空位首锻必成占位、重锻品级不降、失败概率 1%→2%→4%→8%→16%→32%→50% 封顶、失败损毁清位、「放下」留库、珍品重锻属性三档钳 10–20 且特技 10/70/15/5 逐条判定（实测赤兔 15.2 → 12.14 → 11.54 → 10.00，途中先后失去疾驰、破势）；③装备库筛选 / 搜索 / 容量 / 穿戴顶替 / 卸下 / 放入锻造位 / 丢弃二次确认；④详情「装备」页签四槽与持有列表、点槽位开选装备弹窗、详情页金色装备加成；⑤换装 / 卸下后旧战报立即失效（指纹含装备签名）；⑥四视口两子页无横向溢出；⑦手机端说明与三处保护清单一致；⑧战斗接入：穿戴后战斗配置六维差值恰等于装备加成、战报「关羽 发动了【护主】」→「统率 +25（234.0 → 259.0）」、「EX吕布 发动了【活力】」→「统率 提高当前值（153.1）的5.0%」第 3 回合回落，无装备时战斗输出与改前逐字节一致（复跑 7 组基线对比全部 IDENTICAL）。
- 实测中发现并已修复（七项，均复验）：①「锻造」按钮操作后停留在禁用态、无法连续锻造——重绘早于 busy 复位，改为先复位再重渲染；②属性累加浮点误差（310.7 + 26.4 → 337.09999999999997）——改两位小数四舍五入；③带负值属性显示「速度+-5」→「速度-5」（含面板金色标注）；④筛选菜单原定位在工具栏左缘——D 加 `.equip-filter-item` 包裹 + E 改定位，落在各自按钮正下方（竖屏向上弹出）；⑤顶栏加第六个导航按钮后 700–895px 视口横向溢出（844×390 手机横屏受影响）——styles.css v5.33 区块新增窄屏紧凑规则；⑥武将详情「持有装备」改为混合列表（穿戴中在前 + 库中无人穿戴在后，最多 24 件）；⑦装备特技超过两个可注册槽时改中文报错（`config.py` 新增 `MAX_EQUIPMENT_SKILLS = 2`，`parse_general` 与 `web_data._apply_equipment_loadout` 两处校验，文案「装备特技最多生效 2 个（当前 N 个）：a、b、c」）。
- 实测中的事故（如实留档）：主会话用临时数据目录起实测服务时，因服务端 `ArenaRequestHandler._reload_catalog()` 固定从默认 DATA_DIR 重建并覆盖 `server.catalog`（页面 `GET /api/library` 一触发数据目录即被切回真实目录），28 件测试装备被写进了用户真实的 `battle_arena/data/equipment_data.json`；发现后立即停服并删除该文件与锁文件，八个用户数据文件 md5 与基线一致、无既有数据受影响；实测脚本此后给 `_reload_catalog` 打补丁并加写入护栏（先做「写一次 → GET /api/library → 再写一次」探针确认只落临时目录），教训已记入记忆与《维护注意事项》第六节。
- 文档：WEB_UI_PLAN（6.2 节 + Phase 28 + §1/§2/§3/§8/§9/§10/§12）、维护注意事项（本地文件保护清单三处同步 / 特技定义文件与 skills.json 分离 / 改引擎槽位须登记 VENDORED + 测试 data 目录口径）、手机端说明（库藏竖屏形态 + 纯本地数据保护「源码已改待打包」）、项目阅读指南（核对行 / 文件表 / 版本表 v5.33 行 / §9 测试表 / 附录 A / B / E）、battle_arena/README 与 data/README（库藏功能段 + 四个装备数据文件说明）、暂未实现机制（装备特技 86 条）、本条目。
- 追加（2026-12-26，用户要求）：`Guide/装备/` 追加《装备清单.xlsx》《特技列表.xlsx》两份人类可读参考表——装备目录全表（115 件：四类 × 四档品质，含专属特技与备注）与装备特技全表（107 条：部位 / 评级 / 类别 / 适配装备 / 专属武将 / 来源 / 效果原文 / 是否实装 / 备注）；格式参考《三战防具与武器名单.xlsx》，机读数据仍以 `equipment_catalog.json` / `equipment_skills.json` 为准（两表为导出参考、不参与程序读取）；纯文档 +2 文件，用例数不变 2105。

### 2026-12-25 ～ 26 · ZCode（主会话监控复核 + 五个 GLM-5.3 子代理并行实施） · v5.32 战报「统计/详情」切换 + 对战次数与平均统计
- 执行方式（用户指定）：把任务拆成可同时进行的部分、等量子代理同时执行（子代理 GLM-5.3，思考最高）；按文件归属拆五路——A 后端统计（report.py）/ B 前端逻辑（app.js + 契约测试）/ C 前端样式（styles.css）/ D 文档 / E 既有失败适配（三个与用户手调战法数据相关的过时测试断言）；主会话只做监控、集成复核、内置浏览器实测与收尾。
- 需求与四项用户裁决：①对战次数框必须支持直接输入任意正整数（下拉只是快捷值 10/20/50/100，不能改成只有下拉可选；留空按 1，仅保留 10000 防误输入上限，非法值开战时 toast「对战次数必须是 1–10000 的整数。」）；②多次对战由前端循环单场请求实现（无后端批量接口，非终局场也走同一 `/api/battle`，无 stats_only 之类分支）；③结果弹窗标题改「战报」+ 标题右侧横向胶囊切换，标题与按钮作为一组整体居中，关闭仍仅限右上角 ×；④删除布阵页种子框下状态提示行（未就绪原因只在对战按钮副标题与开战 toast）。
- ①布阵页中间列（app.js `renderCenter`）：种子框下新增「对战次数」框——上层标签「对战次数」+ 下层为数字输入框 + 输入框右侧下拉箭头（按钮背景内联 SVG 三角，静置米白带金色光晕、悬停与展开时转纯金；原 ▾ 字形在此渲染引擎下仅约 6×4px 偏弱）；直接输入键入即保存；点箭头展开下拉菜单，快捷项固定 10/20/50/100（选中即填入并收起），点空白处收起、下方空间不足时向上展开；默认 1，值随守护模式自动刷新快照恢复；删除了种子框下原先的状态提示行（就绪「双方就绪」/未选将「{队} 队尚未选择武将」）。
- ②多次对战：点「对战」后前端循环发 N 次 `POST /api/battle` 单场请求；第 i 场（i 从 0 起）种子 = 基础种子 + i（种子留空则先随机一个基础种子），与 CLI `simulate_batch` 口径一致；进行中按钮主文案「推演中 i/N」（单场仍「推演中…」）；任一场失败则整体失败（toast 报错、丢弃已累计数据）。结束后 `state.result` = 最后一场的完整结果、`state.resultBatch` = `{ count, wins: {A, B}, draws, units }`（N>1 时；N=1 为 null）；阵容指纹变化（换将/换技/兵力等）时结果与累计数据一起失效；布阵页卡片战法框的杀敌/救援等战后数字显示最后一场。实测：真实 3v3 单场约 2 秒（几乎全在引擎结算，战报渲染与统计开销 <1%）、100 场约 3.5 分钟（PC），手机更慢。
- ③结果弹窗（`renderResultModal`）：标题由「战报详情」改为「战报」，标题右侧横向胶囊切换（配色仿「分页/连续」竖排胶囊），标题与按钮一组整体居中，右上角 × 位置不变、关闭仍仅限 ×（点蒙版、Esc 不退出）。单场（次数 1）两态「统计/详情」，默认「详情」（= 逐行战报正文，「分页/连续」「详/简」照旧可用）；多次（次数 >1）三态「平均统计/终局统计/终局详情」，默认「平均统计」（终局详情 = 最后一场战报正文）。点胶囊非当前一半切到该半；点当前一半（或胶囊留白处）轮到下一视图；布阵页「战报」按钮重开保持上次视图，重新开战按默认规则重置。统计表表头「武将/普攻杀敌/战法杀敌/救援/损失/伤兵」，每行一名武将（头像 + 名字：横屏左右并排、整组在武将列内居中，立绘 45×60、名字 13px；竖屏改为头像在上、名字在下居中，32×42、11px——保证「SP皇甫嵩」等全名完整可见），A 队在上、B 队在下、各队内按上阵顺序，每队左侧竖排色条侧栏「A 队」（蓝）/「B 队」（红），表头浅米金纸底（表头在六个实测视口均单行：竖屏表头 11px、字距 0、武将列 58px；横屏矮窗档显式复位竖屏规则，两档在 640×400 这类窗口会重叠）；多次对战表上方一行「共 N 场：A 队胜 x、B 队胜 y、平局 z」，单场不显示任何胜负信息。
- ④后端与样式、测试：`report.py::summarize` 单位条目新增 `skill_damage`（= damage_dealt − normal_attack_damage）、`recovery_dealt`（= 该武将各战法条目 recovery 之和）、`wounded_troops`（终局伤兵池）三键，`/api/battle` 响应原样带出，其余键与文本战报总结不变（本版未改 runner.py / web_data.py）；styles.css 文末新增 v5.32 区块（统计表、次数框、弹窗头），删除 `.center-status` 相关规则；新增 `tests/test_battle_stats_v532.py`、`tests/test_web_server.py` 追加一例、`tests/test_web_data.py` 契约断言更新，另有三个既有失败适配（基线 `Ran 1955` 的 3 个失败 = 用户已提交的手调战法数据导致的过时断言，只适配测试、不动数据：操权御衡 `steal.amount` 等五处手调；百战无怯的 `subject_side: SELF` 加在**开局铺层触发器**上（恒真无效果），合并消费触发器仍只有 `owner_position`、`damage_types` 也未补——v5.28 上报的两处边界仍待用户裁决；持节镇西武力/统率两条 scaling 改为 a=b（216/210）、谋略条仍是 v5.11 旧校准——是否有意待用户确认）。用例：`test_battle_stats_v532.py` 15 例、`test_web_server.py` +1 例、`test_web_data.py` +1 例并改写 1 例，三个适配模块 27 例全绿。
- 口径：普攻杀敌 = 普攻造成的兵力伤害；战法杀敌 = 该武将造成的伤害中非普攻部分（含战法、持续伤害、反击、铁索传递等）；救援 = 该武将战法造成的治疗总量；损失 = 初始兵力 − 终局剩余兵力；伤兵 = 战斗结束时刻的伤兵池（阵亡为 0）；平均统计 = N 场各项总和 ÷ N 四舍五入到整数，终局统计 = 最后一场数值。
- 版本号更正缘由：计划批准时误写 v5.29，执行前发现 v5.29–v5.31 已被占用（12-22 手机加点/中文搜索/双渠道更新、12-23 播放列表等，见上方两条与 git log），更正为 v5.32。
- 验证：全量 `Ran 1972 tests OK (skipped=2)`（= 基线 1955 + 17：`test_battle_stats_v532.py` 15、`test_web_server.py` 1、`test_web_data.py` 1；tests 目录 165 个 .py），`node --check` 通过。一次全量运行中联网用例 `test_check_github_404_raises_friendly_error_with_url` 曾因瞬时 DNS 解析失败（`getaddrinfo failed`）报错，与本版无关，网络恢复后单独重跑与全量重跑均通过。
- 内置浏览器实测（服务 8123，不带 `--open`；真实阵容皇马枪 vs 梦桃园、种子 4242）全部通过：①次数框默认 1、紧跟种子框同宽，无旧状态提示行；直接输入 7 即存，0 / 1.5 / 10001 / −3 均 toast 且不开战；下拉 10/20/50/100、选 20 填入收起、点空白收起、空间不足向上展开，点开菜单不引起页面滚动；箭头三态（静置 / 悬停 / 展开）清晰，输入 1000 不与数字重叠。②单场：标题「战报」、默认详情、× 关闭后「战报」重开保持视图、Esc 与点蒙版不关闭；统计表 6 行与 `state.result.stats.units` 逐格一致。③10 场：进度「推演中 i/10」、三态默认平均统计、场数行「共 10 场：A 队胜 4、B 队胜 6、平局 0」、平均表 30 格逐格用累计值 ÷ 10 复算一致、终局统计 = 最后一场、最后一场种子 = 基础 + 9；直接输入 7 → 7 场。④六视口量测（1280×720 / 390×844 / 375×667 / 360×640 / 640×400 / 844×390）：表头全部单行、六名武将全名单行完整、数字不换行（360 宽下 5 位数字两侧余量约 10px）、无横向溢出、标题组中心偏差 ≤0.01px、胶囊不与 × 重叠（360 宽下间隙 2.4px）。⑤换阵后结果与累计数据一并失效。⑥用户数据 md5 前后一致。
- 实测顺带修复与过程：教程「关闭战报」步存在既有缺陷——战报需要约 2 秒才弹出，而该步条件是裸 `!state.reportOpen`，会在战报弹出前就提前跳到「查看战报」；加闩锁 `tutorialReportSeen`（先等战报真正打开并重渲染气泡锚定 ×，再等关闭），文案「战报已打开」改「战报打开后」，前台实测时序正确（点击对战 0.4s 进入该步并停住 → 战报打开、× 高亮 → 关闭后推进到下一步）。统计表竖屏布局经三轮定稿：名字 10px 截断（「SP皇…」）→ 改并排后表头折成「普攻杀 / 敌」→ 最终头像在上、名字在下、表头单行。C（样式）曾在四视口自检前触发模型五小时用量上限中断（代码已落地），经收尾计划批准后续作完成。
- 文档：WEB_UI_PLAN（§4/§7/§7.2/§8/§9/§10.2 + Phase 27）、维护注意事项（战报弹窗红线改写 + 两条新注意事项）、手机端说明（统一战报显示 + 竖屏中间区）、项目阅读指南（核对行/文件表/版本表 v5.32 行/§9 测试表/附录 A）、battle_arena/README、本条目。

### 2026-12-23 · Zhanlu（Kimi） · 加点右对齐与本机播放列表
- 做了什么：竖屏加点按钮、剩余点数与洗点/保存恢复右端对齐，数值区弹性伸缩，保留完整一屏和双轴位置保持。
- 数据与 API：新增 `playlist_library.py` 与 `GET/POST /api/playlists`，`data/playlists.json` 锁+原子写、gitignore+更新整文件保护；支持 CRUD、唯一置顶、增删歌曲、duplicates、非法路径与缺失文件处理，删除均不碰音乐文件。
- 界面：音乐设置新增六列播放列表、置顶/删除确认、三种模式、详情标题与简介内联编辑、应用内单/多选选歌、勾选删歌及显式创建弹窗；取消不创建，重复歌曲提示“歌曲已存在”。390px 提高表格文字对比度，390/900px 均无横向溢出。
- 播放：统一 `musicAudio` 队列，同列表续播、切换从头，loop/single/shuffle 整轮不重复；删除当前列表暂停并回目录待机，歌曲名取文件名，时长懒加载，歌手/专辑缺失显示“—”。
- 验证：后端相关 166 项 + 前端静态 54 项全过；全量 `Ran 1954` = 1950 通过 + 2 跳过 + 2 个战法数据补丁旧形状断言差异，无本次新增回归。浏览器 mock 覆盖 CRUD、置顶、编辑、三种播放顺序、续播、删除和响应式布局，截图复核表格与详情；未创建真实列表文件、未修改用户数据，未提交/推送。

### 2026-12-22 · Zhanlu（Kimi） · 加点/中文 IME/库按钮与独立双渠道更新
- 做了什么：竖屏加点页压缩属性值区、行高和 footer，390×700/844 六项属性与按钮完整显示；`renderModal()` 保存/恢复 `.detail-tab-panel` 双轴滚动，单击、长按、保存中及成功/失败均不跳位。两库搜索按 IME composition 防整页重绘，结束后统一过滤并恢复焦点；picker、AI、队名、皮肤名等输入审计无同类整页刷新。战法库隐/显与拓印竖屏同行两等分，横屏和武将库不变。
- 更新界面：GitHub/Gitee 连通性合并为一次并行测试，两行两列显示；每次「检查并更新」弹 Github/Gitee 说明与选择并记住上次，失败可重选，选择成功先关弹窗再进原进度。
- 后端：新增本机 `data/update_channel.json`（gitignore + 更新保护 + 原子写 + POST `/api/update/channel`），网页和 Android UpdateService 共用，无 Kotlin 改动。`apply_from_github(channel=auto/github/gitee)` 显式优先、缺省读本机；手动 Gitee commits 版本检查/最近 30 条祖先/backfill/标签下载零 GitHub URL，手动 GitHub 零 Gitee 探测；无记录保留旧自动测速，标签未同步不跨渠道回退，`gitee:<sha>` 正确落 commit。
- 验证：后端 143 项 + 前端静态 53 项全过；全量 `Ran 1938` = 1934 通过 + 2 跳过 + 2 个仅由用户当前 `skills.json` 调整产生的形状断言差异（干净 `31269aa` 对应用例复测通过），无本次新增回归。`node --check`、后端编译和 diff 检查通过。
- 浏览器：390×700/844 加点完整显示，单击/长按/保存双轴保持；IME 组合中 0 重绘、结束 1 次且焦点恢复；战法按钮同 top 同宽；连通性两行两列；渠道默认记忆、取消、写入失败不启动。真实 `/api/update/channel` 写入成功，更新启动被 mock 拦截，无真实下载；测试渠道文件与 localStorage 已清理。未修改用户数据，未提交/推送。

### 2026-12-20 · ZCode（GLM-5.3 监控复核 + GLM-5.3-Flash 子代理实施） · v5.28 简版战报块内到达序输出 + 百战无怯 event 数组测试适配
- 执行模式（用户指定）：主会话 GLM-5.3 只做监控与结果复核（复现阵容定位、根因链实证、倒挂探测器由主会话完成），代码与测试由 GLM-5.3-Flash 子代理（思考最高）两轮实施，每轮 diff 复核 + 全量复跑。
- **根因**（用户报告：简版「ST典韦 统率+22（来源 ST卫瓘，持节镇西）」插在「SP马超 发动了【威武并昭】」与「获得看破」之间）：seed1 皇马枪vs飞天王八实测事件序 BATTLE_NOTE(72)→看破 STATE_APPLIED(73)→持节 flat(76)→NORMAL_ATTACK(77)——v5.12 伤害管线入口（护卫转移+BEFORE_DAMAGE）先于普攻事件发布，持节 flat 落在威武并昭块内、看破之后到达；`_Block.flush` 固定分段（combat→flat→percent→状态组→extra 殿后）把先到的 extra 倒挂输出。仪器化 _Block 探测器单场 10+ 块（extra>flat / extra>combat / flat>combat 全组合；草船借箭/梦·仁德载世/勠力同心/摧锋断刃均中招）——成类问题；详版逐事件渲染无此问题（护卫归因行齐全）。
- **修复**（只动 report_simple.py `_Block`）：各 add_* 登记聚合单元首达序（combat 键 / flat (attr,target) / percent 目标 / 状态组=成员最小值 / extra 计数），flush 改「构建带序单元→稳定排序→输出」；行文案与合并语义逐字节不变，无倒挂的块输出与改前逐字节一致（seed1/2/3 简版行多重集完全一致=纯重排）。
- **验证**：`test_report_order_v528` +8（引擎级用户场景回归 / _Block 七类别对倒挂矩阵 / flat 连入治疗「且」语义 / 扫描器灵敏度自检 / 迷你 15 seed + 真实 catalog 皇马枪vs飞天王八 3 seed 零倒挂）；validate 全绿；全量 **Ran 1924** 全绿（1916+8）；四队交叉 6 阵 × 5 seed 冒烟零异常零倒挂（旧分段序仿真对照：单场最多 9 块 18 处倒挂）。
- **顺带**：百战无怯测试适应用户手改（v5.27 触发条件块规范：消费触发器 4→3、合并为 event 数组 ["ACTION_START_SKILLS","DAMAGE_RECEIVED"]——v4.76 特性，行动开始/自己受击掉层+回血断言）；**两处边界待用户裁决、测试不断言**：①无 subject_side（DAMAGE_RECEIVED 不在 DEFAULT_SELF_EVENTS 缺省集）→任何单位受伤都消费典韦的层并尝试回血；②无 damage_types 过滤→DOT 跳伤也消费。用户手改舍身卫主 chance_scaling（DEFENSE a=b=5000）随数据入库。event 数组触发器合并时 subject_side / damage_types 这类限定条件不会自动继承，需显式保留。
- 冒烟上报（非顺序类，未修）：BEFORE_DAMAGE 管线时序使持节类行先于普攻行出现（事件序忠实、详版同序）；属性修饰到期逐实例成串（v5.24 逐条口径有意行为，嫌冗长可另行裁决合并）；雁行阵多目标 delta 微差走逐目标行（旧规则既定）。
- 文档：指南（核对行 + §9 + 版本表 v5.28 行 + 文件表/测试表/文件树 + 计数 162/1924）、README×2、本条目、计划执行记录、记忆。

### 2026-12-20 · ZCode（GLM-5.3 监控复核 + GLM-5.3-Flash 子代理实施） · v5.27 四合一：c=0 缩放语义 + 叛逃无视防御 + 拓印自愈 + 增减伤按战法类型
- 执行模式（用户指定）：主会话 GLM-5.3 只做监控与结果复核，三个任务包由 GLM-5.3-Flash 子代理（思考最高）分包实施，每包 diff 复核 + 基线对照后放行。
- ①**c=0 语义**（用户裁决：c=0=不缩放直接读原始值）：config.py 两处拒绝放行；scaling.py `_factor_multiplier` 统一三层漏斗（c==0 → 恒等 1.0，multiply 组 disabled≠0）；special_states 内联与 stage11 破阵概率同步（顺带修 `or 1.0` 把 c=0 强转的隐患）；姜维义胆雄心偶数触发器 override 统一 a=b=684（用户裁决）。用户手改样式立规：按回合重复=触发条件块（round_step）+ 非主将 c:0/主将 override c:1——落 SKILL.md 硬规则/rules.md R19/cheatsheet/CUSTOM_SKILLS §6.3.1。
- ②**叛逃修复 + HIGHER_OF**：v5.13 冻结基数丢失叛逃「无视防御」——freeze_base_damage 消费 basis.formula_policy_result、calculate_base_damage 补读 ignore_defense；用户手写的 `damage_type: "HIGHER_OF_ATTACK_AND_INTELLIGENCE"`（十面埋伏）成为 DOT 状态合法值（施加时攻武/攻智高者路由）；builder 补收顶层施放动作漏项；CUSTOM_SKILLS 承天句措辞澄清——**DOT 走防御公式是现状**（Guide 伤害公式.md 92-96），被删 note「持续伤害固有不走防御公式」是误写。
- ③**拓印**：validate_skills.py 主库覆盖检查排除 tuo id（调研证实用户本机 config 三条齐全、报错为校验器误报——修正上轮「用户数据缺条目」的误判）；create_tuo_skill 双写加快照还原 + 「库有 config 无」锁内四键自愈（完全重复才 400）。
- ④**skill_types**：state 动作新键（仅 arena_* 增减伤、值 ∈ SkillType；普攻限定走既有 normal_attack 键、CONTINUOUS 显式排除——实测 DOT tick 会解析到施加战法 runtime，按官方口径排除）；奇兵间道 damage_type:STRATEGY → skill_types:["ACTIVE"]、功不唐捐补 ACTIVE。
- 验证：validate 全绿（拓印误报消）；全量 **Ran 1916** 全绿（1874+42 新用例；含三处用户手改数据适配——垂心万物签名重算 ×10、锦囊妙计 parity 金样 100 行、象兵 notes 断言改写不重建）；冒烟=姜维主将/副将（义胆雄心战报在）、程昱十面埋伏叛逃施加、魏延奇兵间道「造成伤害增加」。
- 坑与口径：`_admitted_contributions` 按 phase 过滤（普通池 OUTGOING/INCOMING）；DOT 基数在施加时刻冻结（防方属性烤进记录值、tick 不重算）；奇兵间道/十面埋伏均为自带战法（携带校验拒绝他人携带）。
- 文档：指南（核对行 + §9 + 版本表 v5.27 行 + 计数 161/1916）、README×2、本条目、SKILL/rules/cheatsheet/CUSTOM_SKILLS、计划执行记录、记忆。

### 2026-12-20 · ZCode（GLM） · v5.24–v5.26 三连：战报描述修复 + 伤害下限/触发语义 + notes 清理与更新说明规范
- 做了什么（计划 `.zcode/plans/` 三份，均含执行记录与用户逐项裁决）：**v5.24 战报描述修复**——刷新行带「由于X的【Y】的作用」来源前缀（引擎 refresh() payload 补裸 source_skill_id + 渲染器兜底 + 简版取消隐藏）；简版 _Block 聚合键扩 skill + combat_order 保序流（伤害/治疗行带战法归因、护卫反击行内自证、受击治疗跟在伤害行后——因果倒挂修复）；攻方最终池改逐条应用（用户存储器方案：与防方口径对称、每条真实前后值进 AppliedDamageModifier；多条同号乘≠加总是有意口径修正）；伤害行后逐条最终增减伤行（`final_modifiers` payload、受方带「真实降低数值」主语=受方、攻方行主语=攻方）+ 警戒消耗行紧跟伤害行（详/简一致，详版独立 STATE_USE_CONSUMED 行对 vigilance 不再渲染）。**v5.25 伤害下限 0.1 + 受击触发≥0**——普通池攻方/攻方最终池合计/防方最终池合计三处 clamp（两侧独立、极端同满最终≥1%；虚弱置 0/抵御免伤保持现状）；受击触发主 gate 改 damage<0 才拦（0 损兵也派发、follow_up 按动作发生过算；抵御不消耗口径不变）。**v5.26 notes 清理 + 更新说明规范**——白名单保留法删顶层 notes 138 留 9、influence_notes 删 7 留 18（占位待调参=唯一留档、拓印「拓印自」豁免）；写作规范落 SKILL.md/cheatsheet/finish/examples/CUSTOM_SKILLS（notes 仅限未实现/近似未同意/待确认未闭环）；更新说明模板进全局约定与维护注意事项（只更新武将/战法时只写「本次更新增加新武将xxx及其自带战法xxx。」「增加了新战法xxx、xxx。」不写数值/影响因子——源头=版本化 commit message，零代码）。
- 验证：`test_report_v524` +7 / `test_v525_floor_trigger` +7；既有适配 damage_formula（攻方逐条乘期望）/web_data（tuo 组容忍）/report_details（警戒句式「消耗1层（剩余y层）」）/follow_up（0 伤翻转）；全量 **Ran 1874** 全绿（1860+14）。复现种子 549977406 逐项对照：刷新 66 行全带来源、反击行带归因、伤害→受方增减伤→警戒消耗三行相邻、剩余 0 伤全部为虚弱置 0（裁决明示保持现状）。
- 坑与口径：①BattleContext 是 slots dataclass 不能挂动态属性——警戒消耗详情改走 payload（alert_consumed 挂 final_modifiers 警戒条目），不走事件延迟发布；②合成阵容携带键是 `carried_skill_uids`（`carried_skills` 静默忽略）、机鉴先识自带者 SP荀彧、雁行阵限弓兵；③`_admitted_contributions` 按 phase 过滤——普通池条目 phase 用 OUTGOING/INCOMING；④用户本机 tuo_skills 新拓 3 版但 tuo_skill_config 缺条目（validate 3 问，用户本地数据待补，未动）；⑤team_data.json 用户新保存「飞天王八」队（commit 时排除）。
- 文档：三份计划执行记录、项目阅读指南（核对行 + §9 + 版本表 v5.24–v5.26 行 + 计数 158/1874）、README×2 计数、维护注意事项（更新说明规范节）、AI协作日志全局约定（更新说明模板）、SKILL/cheatsheet/finish/examples/CUSTOM_SKILLS（notes 规范）、记忆。

### 2026-12-20 · ZCode（GLM） · v5.23 新武将徐庶 + 自带战法处兹不惑
- 做了什么：①`data/generals.json` 新增 `xu_shu`（徐庶，蜀，统御 6，骑S/盾B/弓A/枪B/器B，六属性与成长用户给定；无前缀，三战普通）；②`data/skills.json` 新增 `chu_zi_bu_huo`（ACTIVE 发动率 50%）——两个 group 动作：敌军群体（CHOOSE_N_RANDOM_ENEMY，target_count [2,3]）内 burn（伤害率 0.5，DOT 受智力走基础公式、禁配缩放）+ weakness；我军群体（CHOOSE_N_RANDOM_TEAM，[2,3]，含徐庶本人）内 recuperation + first_aid（attribute INTELLIGENCE + heal_coefficient 0.5 内置公式；急救不写 effect_chance=每次受伤必触发，御林阵键形）。四状态各 chance 0.5 + **共用** chance_scaling {INTELLIGENCE, a=b=810.543, c=1}，逐目标独立判定，duration 1；③`data/skill_config.json` 新增条目（description 逐字照抄用户文案、source=sanzhan_official）；④`general_config.json` 补 xu_shu 元数据（sanzhan_table，无立绘 image:null）；⑤`general_data.json` 补 xu_shu 默认条目（split 工具只落 `{}` 占位，需手动补全 troops/level，否则 test_data_files KeyError troops）。
- 校准（用户三项裁决 2026-12-20）：四施加概率共用因子 a=b=810.543——满红典藏动态 50 级全智力加点徐庶（面板=93+2.33×49+120=327.2，校准值=(327.2×1.2+20)×1.1=453.904）时 0.5×((453.904+810.543)/810.543)=78%；灼烧伤害率/治疗率的「受智力」走框架内置公式不配自定义 abc；急救受伤必触发；我军群体含徐庶本人。
- 验证：validate 全绿（三战 129 / config 168）；`tests/test_chu_zi_bu_huo.py` +10（形状×3 / 校准锚点 0.78 + 运行时掷骰值强制法 / 分组落位 + 2-3 范围 / 30 种子独立判定 / 含本人 / duration 1 到期——burn 为 DOT 施加后跳一跳再下一回合过期，测试只在第 1 回合强制发动防刷新 / 真实库 load_catalog 冒烟）；全量 `Ran 1860` 全绿（+10；基线实际 1850，文档旧记 1849 少 1 已一并修正）；smoke 40 种子 40/40 活跃、A 胜 25（战报：敌将灼烧/虚弱独立施加、徐庶本人获得急救、灼烧跳伤 91 点）。
- 坑与口径：①skill_config 的 effect 标签只允许 {伤害,控制,增益,减益}，「治疗」归 buff（金丹秘术先例）；②新武将三件套缺一不可——general_config 条目（description/source/source_title/origin）与 general_data 默认条目都有测试锁定；③CHOOSE_N_RANDOM_ENEMY（单数）与 ENEMIES 都是合法 group 模式，区间 target_count 在 group 上支持（action_executor 均匀随机取 N）。
- 文档：data/README（116→117 将 / 128→129 法 + v5.23 批次说明）、README×2（117/129/168/157 .py/1860 用例）、项目阅读指南（头部核对行 + §6 战法行 + §9 实测注 + 版本表 v5.23 行）、计划执行记录、本条目、记忆。

### 2026-12-20 · ZCode（GLM） · v5.22 拓印弹窗改版 + 自己拓印不可携带 + 设置页版本模块（Gitee 测试/进度源标注）+ 拓印文件本地化
- 做了什么：①**拓印弹窗**——固定 8 框改动态槽位（已拓 + 底部一个空框，初始仅一个空框）、正文独立滚动层 `.tuo-modal-body`、点已拓框看拓版详情（复用 skill-detail 弹窗 + `skillDetailReturnTo` 带 tuo returnTo）、说明小字换为用户逐字文案、操作后视图定位（`tuoScrollTop` 捕获/恢复 + `focusTuoFrame` 同步几何定位——沿用 team-config 捕获恢复与「rAF/scrollIntoView 在内嵌浏览器不可靠」教训）。②**携带限制**——武将不能携带自己自带战法的拓版（`web_data.py::build_battle_config` 携带循环新增 `own_inherent_ids` 检查 + 前端 `isOwnTuoSkill` 选技置灰「自己的拓印战法不可携带」；SHARED 类型豁免与自带规则一致）。③**设置页版本模块**——更新说明小字全文换行 + 11px（卡片弹性高度）；「测试 Gitee 连通性」按钮（`ping_gitee`：api/v5 仓库元数据 + tags 归档页；**坑：Gitee API 对 HEAD 一律 401、tags 页对 GET 405** → probe 加 `get_first`/`user_agent` 参数 + 405 任意方法都换下一个）；主按钮改「检查并更新」+ connecting「连接更新源……」；下载进度加源前缀「正在从Gitee/GitHub下载更新：」（`apply_from_github` 鸭子调 `progress.set_download_source` → `_UPDATE_STATE.source` → status/`__onAppUpdateState` → 前端 `updateDownloadCaption` 共用函数；注意 `updateState.source` 早已被用作 UI 表面标记，新字段叫 `downloadSource`）。④**拓印文件本地化**——git 移除跟踪 + .gitignore、make_zip 显式排除、`PROTECTED_FILES` 换码整文件保护（防过渡期旧 zip 空库覆盖）。
- 验证：全量 `Ran 1849` 全绿（+5：own-tuo 拒绝/他人可带、拓印 zip 保护、ping_gitee GET优先+curl UA、405 换方法、源标注 Gitee→GitHub 回落/Gitee 缺失标 GitHub）；内置浏览器实测：初始单空框/说明逐字/滚动+位置保留（确定性 DOM 派发点击 123→详情→123）/拓印更换定位目标框/详情往返、SP马超置灰+关羽可带并装备拓·威武并昭、设置页说明换行 11px/双测试按钮（Gitee 实测 348ms+1079ms 双可达）/主按钮文案；用户数据五文件 md5 前后一致（拓印备份还原）。APK versionCode 5 / 1.4 构建成功（手机端源前缀需要）。
- 关键文件：`battle_arena/battle_arena/web/app.js`、`web/styles.css`、`web_data.py`、`app_update.py`、`web_server.py`、`android/…/UpdateService.kt`、`UpdateCenter.kt`、`MainActivity.kt`、`android/app/build.gradle.kts`、`android/tools/make_zip.py`、`tests/test_app_update.py`、`tests/test_web_server.py`
- 遗留/注意：①拓印两文件从此纯本地——克隆/手机各自的拓印数据互不相通（git 不再分发空库，更新不再覆盖）；②Gitee 测试按钮手机端走同源 fetch（无需 versionCode 5），但源前缀通知/弹窗文案需要 versionCode 5；③`cssEscape` 兜底函数新增于 app.js（CSS.escape 缺失时正则转义）；④「检查并更新」的版本比对仍恒走 GitHub API（Gitee 只作下载源，落后不误判）。

### 2026-12-20 · ZCode（GLM） · v5.21 Gitee 镜像 + 下载测速择优（哪个快用哪个）
- 做了什么：用户提出「项目传 Gitee、每次更新哪个快用哪个」（Gitee 仓库
  https://gitee.com/paul-duray/San_simulator）。实测三条路：源码归档
  `repository/archive.zip` 匿名一律 404（Gitee 登录墙，知名仓库也一样）、分支归档
  404、**标签归档 `archive/refs/tags/<tag>.zip` 匿名可下且 >2MB/s**（302→签名
  blazearchive CDN，约为镜像聚合 4 倍；忽略 Range 只能单流）。同步方案按用户意愿
  定为 **git 双推**（origin push URL 同时配 GitHub + Gitee，一次 `git push` 推两边，
  免 token 免手动同步；Gitee 侧需把本机 SSH 公钥加到账号）。更新器侧实装「测速
  择优」：下载前对 [Gitee 标签归档 + 镜像×2 + GitHub 直连] 并行探测 128KB 计时，
  快者优先——Gitee 赢则单流下载（标签不可变 = 内容即版本判定验证过的提交，zip
  为仓库根布局、`_locate_project_prefix` 天然兼容，静态校验 + 回滚兜底），失败/未
  同步（404）/未配置自动落 GitHub 通道；Gitee 探测也顺带给镜像排序（release 路径
  按探测名次排列轮换顺序）。版本检查与 manifest **恒走 GitHub 直连**（Gitee 落后
  只影响下载源选择）。发布协议：版本化提交打 `u-<短SHA12>` 标签随双推同步。
- 关键文件：`battle_arena/battle_arena/app_update.py`（`GITEE_REPO` 常量 +
  `_gitee_tag_url`/`_codeload_url`/`_probe_rank` + `_download_zip`/`download_*_zip`
  的 `urls` 显式源列表 + `apply_from_github` 测速择优编排）、`tests/test_app_update.py`
  （`GiteeSpeedSelectionTests` 5 用例 + `_SlowFakeOpener` 延迟/断流 opener）
- 遗留/注意：①探测只在配置了 `GITEE_REPO` 且确实要下载时发生（already_latest
  提前返回零开销；`GITEE_REPO=""` 完全回到 v5.20 行为）；②Gitee blazearchive
  签名 URL 带 Expires（约 1 小时）——只影响即时下载，不影响寻址；③克隆 8700 今晚第三次真实事故：
  更新触发时 manifest 获取瞬时失败 → 按设计落 codeload 单流（~177KB/s 下完
  ~120MB 仓库根包）——回退链路再次自愈；④仓库根 zip 比精选 update.zip 大
  ~40MB（含 Guide/android/tests 等），Gitee 赢探测时下载量更大但速度快得多。
- **Gitee WAF 实测与三处修复（首次 E2E 后）**：首次克隆 E2E 下载到 46KB 报
  「不是 zip」——Gitee 归档入口按 UA 白名单放行签名 CDN：`curl/*` UA 通过，
  Python-urllib / 自定义 UA / 裸 Mozilla 伪装都被 302 到未签名的登录墙 HTML；
  且拦截页「秒回」会让测速探测把它当成最快源（恶性放大）。修复：①下载/探测统一
  `_DOWNLOAD_UA = "curl/8.9.1"`；②`_probe_rank` 要求首两字节为 zip 魔数 `PK`
  才计入排名；③单流下载在文件起点首块校验 PK，非 zip 立即 `UpdateError`
  （内容错误非瞬态，不烧重试退避，直接落下一通道）。修复后克隆 E2E：**142MB
  仓库根包 / ~14 秒 ≈ 10MB/s**，测速择优选中 Gitee、换码、respawn、用户数据
  保留全部验证。**发布协议改为每次 push 都打 `u-` 标签**（Action 每次 push 都
  重发 Release，head 无标签则该次更新无 Gitee 源）。

### 2026-12-20 · ZCode（GLM） · v5.20 下载加速——Release 资产 6 块并行 + 断点续传 + 自动重试 + GitHub 镜像（两站实测采用）
- 做了什么：用户报告克隆在线更新中断（52.4MB/81.8MB 断连，大小校验正确拒绝坏包）且直连太慢（单流 ~33KB/s）。①先实测 6 个常见公共镜像（gh-proxy.com / ghfast.top / gh-proxy.net / ghproxy.cn / gh.ddlc.top / gh.moeyy.xyz）全部不可用或慢于直连；②用户提供两个镜像清单页（zachthinking.github.io 2026-12-12 实测榜 + freevaults 历史表）→ 对 12 个候选逐个用真实 Release 资产 2MB Range 实测，**采用 2 个：xsadwsd.kdns.fr（291KB/s 持续）、github.ednovas.xyz（233KB/s）**——Range/206 支持、manifest 与直连逐字节一致；fastgit.cc 下 1MB 后停滞不采用；③并行分块：Release 资产按 manifest `zip_size_bytes` 分 6 块并行（预分配 + 偏移写、Lock 聚合进度、块内严格按块边界读），块内 Range 断点续传 + 6 次重试（backoff 1/2/4/8/16/30s），**镜像轮换带 worker 错开**（`url_offset = index % 镜像数`，6 块分摊到两个镜像、直连永远兜底在末位）；manifest 始终直连取（防镜像配假清单），zip 下载后过 manifest 大小 + SHA-256 双校验（镜像内容损坏/篡改不进换码）；codeload 回退单流重试。
- 克隆 E2E（两次真实更新）：直连 6 块并行 81.8MB ≈147KB/s（4.5 倍）；**配镜像后 ≈510KB/s 均值、前 60 秒 ~890KB/s（约 15 倍于原单流）**，尾段一块卡慢源靠轮换重试自愈完成；换码 → respawn 自动继任 → version.json 回写 → 用户数据保留全部验证。
- 关键文件：`battle_arena/battle_arena/app_update.py`（`DOWNLOAD_MIRRORS` 两站默认启用 + `_download_zip` 分发器 + `_download_parallel`/`_download_range`/`_download_single_stream`/`_open_range`/`_sha256_file`）、`tests/test_app_update.py`（`_FakeOpener` 支持 Range/206、`ParallelDownloadTests` 5 用例、既有用例适配）
- 遗留/注意：①修了并行初稿的真 bug——块内读到响应 EOF 为止不按块边界截断，6 块会越界互写同一文件（竞态腐败），已改 `read(min(BLOCK, end-offset))`；②截断响应判「连接中断」进重试而非直接报「大小校验失败」（该文案留给完成后的大小复核），相关测试 patch `_DOWNLOAD_RETRY_BACKOFF=(0.0,)` 消 61s 退避睡眠；③镜像 URL = 前缀拼接原始完整 URL，测试路由字典把镜像片段放前即可区分；④镜像为个人域名、寿命有限——失效时重试自动落直连（等同 v5.19 行为），换镜像只改 `DOWNLOAD_MIRRORS` 常量。

### 2026-12-19 · ZCode（GLM） · v5.19 打开时自动检查更新 + 版本更新弹窗 + 更新完成自动重启 + 手机前台服务后台更新

### 2026-12-19 · ZCode（GLM） · v5.19 打开时自动检查更新 + 版本更新弹窗 + 更新完成自动重启 + 手机前台服务后台更新
- 做了什么：按用户规格实装（计划 `.zcode\plans\auto-update-check-and-restart-v5.19.md`，口径 7/8 确认、1-6 默认）。①手机端与网页端
 打开后自动查 GitHub（`/api/update/check`，10 分钟节流 + sessionStorage 记「下次再说」；断网/限额/开发树静默），本地落后弹
 「版本更新」弹窗（「检测到Github仓库有新版本（V5.19）可用，是否更新？」+ 一行更新说明小字）→「现在更新」→ 进度条 →
 **更新完成自动重启** → 原地刷新 + toast「已更新到 Vx.xx」；失败显示原因。②设置页「当前版本」改显示 `V5.18 · 2026-12-19
 20:53:40`，下方小字改「当前版本更新说明：…」。③版本号/说明来源=main head 提交说明（含 `v数字.数字` 直接用，否则取 30 个
 提交内版本化祖先、再退 latest Release）——与 Actions Release 标题同规则零维护；更新货币仍是 commit SHA（v5.07 不变）；
 旧安装经 `backfill_local_release`（短 SHA 查 GitHub）回填版本号。④**手机后台更新**：在线更新挪进 `UpdateService` 前台服务
 （dataSync + 常驻通知 + 15 分钟唤醒锁），切应用/熄屏不中断（此前 errno 103 根因=桥线程跑 Python 失前台优先级被断网）；
 后台完成发「更新完成，点击重启应用」通知（Android 10+ 禁后台拉起界面），回前台经 `UpdateCenter`→`__onAppUpdateState`
 恢复弹窗状态并自动重启。
- 两个既有隐患一并修复：①**守护打断更新**——`apply_from_zip` 换码一落地 watched 文件 mtime 即变，守护 ≤1 秒 terminate
 子进程，落在 `general_data.json` 回填前会丢养成数据；修复=仓库根 `update_hold.flag`（守护暂缓重启）+ `update_restart.flag`
 （成功后精确重启一次）。②**`.venv` 被搬走**——启动器 venv 在项目目录内，整目录改名换码把它搬进 `code_backup`（克隆实例已
 证实：项目目录无 .venv、备份里有）；修复=`_restore_venv` 换码后搬回 + `start_web.ps1` 自愈。
- 验证：`test_app_update` +21、`UpdateApiTests` +9（含守护 hold/restart 集成：临时项目跑真实守护）；全量 `Ran 1830` 全绿
 （1828+2 跳过）；内置浏览器实测：开发树打开不弹（`dev_tree`）、设置页 `V5.18 · 时间` + 更新说明小字、mock 注入后弹窗文案
 逐字正确 →「现在更新」→ 进度 → 自动重启原地刷新；用户数据三文件 md5 不变。克隆端到端与手机端实测见「遗留」。
- 关键文件：`battle_arena/battle_arena/app_update.py`、`web_server.py`、`reload_server.py`、`web/app.js`、`web/styles.css`、
 `web/index.html`、`tests/test_app_update.py`、`tests/test_web_server.py`、`tools/start_web.ps1`、`android/tools/make_zip.py`、
 `android/app/src/main/java/com/sanarena/app/UpdateService.kt`（新）、`UpdateCenter.kt`（新）、`MainActivity.kt`、
 `AndroidManifest.xml`、`app/build.gradle.kts`（versionCode 4/1.3）。
- 遗留/注意：①**过渡期**——把 v5.19 送到各设备的那次更新仍由旧代码执行（旧守护 mtime 重启、旧 apply 不写版本号），升级后
 首次打开的自动检查会把版本号回填；守护父进程要等用户下次运行 start.bat 才换新逻辑。②`start.bat -NoReload` 下自动重启的
 继任进程随启动窗口关闭被结束（页面超时提示重跑 start.bat；默认守护模式不受影响）。③深度 Doze / ROM 后台管理未放开时手机
 后台更新仍可能中断（errno 103 文案已给权限指引）；Android 15 起 dataSync 前台服务 24 小时限 6 小时（对几分钟的更新无影响）。
 ④手机端自动重启与后台更新需覆盖安装 versionCode 4 的 APK（自动检查/弹窗/进度热更新即可用）。

### 2026-12-19 · ZCode（GLM-5.3） · v5.18 战法拓印——自带战法一键拓成可携带「拓版」（b+100、tuo_ 前缀、独立存储）
- 做了什么：按用户规格实装「战法拓印」（计划 `.zcode\plans\tuo-skill-inscription-v5.18.md`，三项口径经确认：候选含全部
 自带含多选一、不提供删除（更换即覆盖）、单独「拓印」分组）。战法库「隐/显」下方新增「战法拓印」按钮 → 弹窗 8 框 →
 点空框进选择页（按武将分组 + 搜索，已拓母本整卡禁用标「已拓印」）→ 点卡生成拓版：深拷贝母本、**递归整棵条目树全部缩放
 系数 b +100（a、c 不变）**、id 加 `tuo_` 前缀、名字「拓·原名」，独立存 `data/tuo_skills.json` +
 `data/tuo_skill_config.json`（快照语义，母本更新不自动同步；notes 留档来源）。口径与库内手工先例
 `tuo_zhen_e_fang_ju`「拓·镇扼防拒」（v4.96，notes 明确「拓版系数 b = 母本 b + 100」）一致——本次产品化。
- 实现：`tuo_data.py`（新，纯数据层：`derive_tuo_entry` 递归 b+100 + 两文件读写，不 import web_data 防循环）；
 `web_data.py`（`GROUP_LABELS/GROUP_ORDER` 加「拓印」（空组不进 meta.groups）、`_load_skill_config` 参数化读
 tuo config、`build_catalog` 并入拓印库、`create_tuo_skill` 校验 + 槽位 + 锁内原子写 + 重建目录）；`web_server.py`
 POST `/api/tuo`；前端 `renderTuoModal`/`renderTuoPickerModal` 两个 modal kind + `tuo-pick` 提交链。**天然可携带**：
 携带校验按 `inherent_skill_ids` 集合过滤（`build_battle_config` 与 `renderSkillPickerList` 同一集合），`tuo_` id
 不在集合内——战斗链路与选技过滤零改动。
- 验证：`TuoApiTests` 4 用例（只读主库拷临时目录走真 HTTP：落盘逐处 b=母本+100 且 a/c 不变、config 八键、满 8 拒第 9、
 同母本重复拒、可携带战法作母本拒、slot 越界/布尔拒且失败不动落盘字节、更换槽位清旧条目、拓版可进战斗构建）+
 `test_tuo_skills.py` 4 用例（derive 行为 + 拓版作自带/携带/引用特殊状态母本可跑整场）；全量 `Ran 1800` 全绿
 （1792 + 8）；内置浏览器实测闭环：按钮位置 / 8 空框 / 张飞组双候选（燕人咆哮 + 梦·燕人咆哮）/ 拓印 toast 与已拓框
 「更换」/ 战法库「拓印」分组（128→129）/ 布阵携带拓·燕人咆哮打一场（发动 3 次杀敌 1,641）/ 已拓母本禁用；
 用户数据三文件 md5 不变，实测拓印数据已清空入库空库。
- 关键文件：`battle_arena/battle_arena/tuo_data.py`、`web_data.py`、`web_server.py`、`web/app.js`、`web/styles.css`、
 `data/tuo_skills.json`、`data/tuo_skill_config.json`、`tests/test_tuo_skills.py`、`tests/test_web_server.py`。文档：
 data/README（拓印节）、battle_arena/README、CUSTOM_SKILLS 1.2 + 镜像、WEB_UI_PLAN（2.1/6/8.2/10.1）、阅读指南、
 `validate_skills.py`（拓印非空才校验、--counts 不计拓印）。
- 遗留/注意：①在线更新 zip 会用仓库快照覆盖 tuo 两文件（与 team_data.json 同待遇）——本地拓印未提交会在更新后回退，
 后续可仿 `sync_team_data.py` 做合并（本期不做）；②测试环境里 `/api/library` GET 与 `/api/battle` POST 走
 `_reload_catalog()`（固定从真实 DATA_DIR 强制重载），临时目录测试须直调 `build_catalog`/`run_web_battle`——生产
 无此问题；③`_locked` 的锁文件 `tuo_skills.json.lock` 创建后保留（与 team_data 锁同待遇，已 gitignore）。

### 2026-12-19 · ZCode（GLM-5.3） · v5.17 守护刷新不弹新页——重启后台进程时已打开页面原地静默刷新（布阵保留）
- 做了什么：用户定位到 Edge 反复弹新页的根因（守护程序每次重启都开新页面），按其要求改成「依旧刷新后台进程，但不新开网页、
 刷新已有网页且后台静默」（计划 `.zcode\plans\daemon-silent-reload-v5.17.md`）。**根因**：`reload_server.py`
 注释本写着「只在第一次启动时打开浏览器，重启不再弹页」，实现却把 `--open` 拼进固定不变的 `child_args`——每次代码更新重启
 子进程都带着它，`web_server.serve()` 里的 `webbrowser.open` 每次执行；`start_web.ps1` 默认 `--reload --open`，AI 每次改
 后端代码用户机器就弹一个 Edge 新页面并抢前台（2026-11-28/29 两次纠正的 Edge 弹窗由此而来，当时我自查没找到来源——结案）。
- 改动：①`reload_server.spawn(open_browser_once=...)`——`--open` 只随第一次子进程；②子进程 env 加
 `BATTLE_ARENA_WEB_DAEMON=1`，`/api/health` 暴露 `daemon` 与秒级 `server_started_epoch`（`server_started_at` 是 HH:MM
 文本且仅在代码过期时出现，同分钟重启会撞值，不能用于检测）；③守护缺省扫描并入前端 `web/` 的 js/css/html（前端更新同样触发
 重启与页面刷新；`code_staleness` 过期扫描仍只看 `.py`）；④`app.js` 守护刷新监听——`daemon` 为 true 才每 2 秒轮询，
 `server_started_epoch` 变化即把布阵快照（复用 `lineupFingerprint` 的槽位序列化 + 队伍兵种 + 种子）存 sessionStorage 后
 `location.reload()`：刷新当前页签，不新开页面、不弹前台；启动时恢复快照，战报结果不保留。普通启动与手机端本地服务不轮询；
 首次启动仍打开一次浏览器（start.bat 行为不变）。
- 验证：`test_web_server` +4（health 契约 / daemon 环境跟随 / 前端文件检测 / 守护 spawn 只首次 `--open` 且带环境标记——临时项目
 跑真实守护），32 全绿；全量 `Ran 1792` 全绿（1788 + 4）；内置浏览器实测：触碰 `recovery_observer.py` 与 `styles.css` 各触发一次
 重启，页面均原地刷新（window 标记消失、`performance.timeOrigin` 对齐新进程）、曹操 + 种子 20261219 经快照完整保留、页签数始终 1、
 全程无新窗口；普通模式页面停留 23 秒仅 1 次 health 请求（无轮询）。
- 关键文件：`battle_arena/battle_arena/reload_server.py`、`web_server.py`、`web/app.js`、`tests/test_web_server.py`。文档：
 `battle_arena/README.md`（守护模式节）、WEB_UI_PLAN、阅读指南、计划执行记录。
- 遗留/注意：①重启间隙（约 1–2 秒）进行中的请求会失败一次——既有行为，刷新后自愈；②战报结果不做快照（进程已重启，旧战报本就
 失效）；③守护测试的常驻假子进程要在收尾等它们看到 stop 自行退出，否则占着临时目录当 CWD、Windows 清理报 PermissionError；
 ④后台服务的 stdout 有缓冲，起服务后日志看不到启动行，用 `curl /api/health` 探端口、用页面
 `performance.getEntriesByType('resource')` 数请求。

### 2026-12-19 · ZCode（GLM-5.4） · v5.16 分支只差参数一律「动作模板 + overrides」（嵌套寻址 + null 删除）+ 6 条分支改写 + 3 条触发器合并
- 做了什么：用户规定「只要分支不是改变了整个动作而是只改变部分参数的，那么一律用 branches + overrides 写法，只有百分百确认 branches + overrides 不能满足的才拆开写」——起因是 v5.15 把梦·威震华夏写成 5 个各带完整 `actions` 的分支（彼此只差恐惧概率）。用户选定：**扩展 overrides**（嵌套寻址 + `null` 删除）而不是拆开写；**触发器重复也一并优化**（计划 `.zcode\plans\branch-overrides-nesting-and-trigger-merge-v5.16.md`）。硬约束：只改写法，**行为逐字节不变**。
- 框架：`config.py::_parse_branch_overrides`——键可带路径寻址嵌套对象（`"1.follow_up[1]": {"effect_chance": 0.75}`、`"1.rate_scaling"`、`"1.actions[3]"`，序号一律 1 起），值为 `null` 删除被寻址的动作 / 键 / 列表元素；模板深拷贝后合并（嵌套补丁不污染模板），删除按原模板位置延后执行（不串位），不能删光全部动作，嵌套补丁禁改 `type`；向后兼容库内 20 处纯数字键。`builder._collect_state_specs` 补收 `patched_actions` 与 `follow_up`（此前经这两条路施加的持续伤害状态不进 DOT 伤害类型覆盖）。`validate_skills.py` 新增第 6 项：同一 conditional 里两个分支各带 `actions` 且动作类型序列相同 / 只差末尾动作 → 报问题（对 v5.15 数据报 5 处，现数据 0 处）。引擎零改动。
- 数据：梦·威震华夏——1 个动作模板（伤害 + `follow_up: fear` 1.0）+ 4 个只带条件的分支（第 2–4 次施放 `"1.follow_up[1]"` 覆盖恐惧 `effect_chance` 0.75 / 0.5 / 0.25）+ 兜底 `"1": {"follow_up": null}`，约 130 行 → 约 35 行；潜龙阵（`"4".amount` 0.15 → 0.05）；锦帆军（甘宁分支 `"1".chance_scaling`；已溃逃分支动作整体不同保留）；天下无双（模板 [减伤, 决斗]，非主将 `"1": null`）；神机莫测（模板 [净化, 增伤]，副将 `"2": null`；对敌 / 补混乱分支保留）；奇兵间道（模板发动率提升，兵力低于一半的分支换 `state_id` / `rate` 并 `skill_type: null`——边界条目，换状态算「只差参数」，藤甲兵有先例）；垂心万物 8 条触发器 → 2 条（奇数 / 偶数回合 `round_step`）；燕人咆哮 3 条 → 1 条；高橹连营 2 条 → 1 条（发射块模板含缴械，第 2 回合起 `"1.actions[3]": null`；发射块 6 份 → 3 份，两个常规发射块仍各写一份——套 `repeat(2)` 会让每回合多消耗一个随机数）。9 个条目补 `notes`。
- 验证：全量 `Ran 1788` 全绿（1754 + 19 + 15：`test_action_overrides` 10 → 29、新增 `test_branch_overrides_rewrite_v516` 15 用例）；**反向验证**——新文件对着 HEAD 旧树跑，14 个形态 / 解析用例全部失败、行为锁定用例通过；parity 金样零差异、不 regen；**逐种子对照**——`git archive HEAD:battle_arena` 对照树，9 条 × 21 组阵容 × 200 种子，两套阵容（库内辅助战法 / 测试内联探针）各 4200 个签名零差异；smoke 两套阵容 240 种子 0 崩溃（九条效果全部触发，强敌阵容跑到奇兵间道的倒戈分支）；网页实测（内置浏览器 8300）九个详情页 + 一场对局：高橹连营首回合带缴械、第 2 回合起只有伤害与受到伤害增加；燕人咆哮副将第 6 回合没有空发动行；用户数据三文件 md5 前后一致。
- 关键文件：`battle_arena/battle_arena/config.py`、`builder.py`、`ai_import.py`（提示词补一句）、`battle_arena/data/skills.json`、`tests/test_action_overrides.py`、`tests/test_branch_overrides_rewrite_v516.py`（新）、`tests/test_follow_up_migration_v515.py` / `test_v447_official_fixes.py` / `test_gao_lu_lian_ying.py`（形状断言）、`.agents/skills/sanzhan-skill-maker/scripts/validate_skills.py` 与 `references/rules.md`（R4 / R7 补充、新增 R19）/ `cheatsheet.md`。文档：`data/README.md`、`README.md`、CUSTOM_SKILLS + 镜像、暂未实现机制、阅读指南（附录 A 按磁盘重新生成为 544 个文件）、WEB_UI_PLAN、计划执行记录。
- 遗留/注意：①**触发器动作挪进条件分支的两个坑**（逐种子对照第一轮 600 个差异全部出在燕人咆哮）——分支不带 `retarget: true` 时动作被强制指向遍历目标（自己），`damage` 写了 `target` 也无效，全体伤害打到了自己身上；「某回合起才要求主将」这类发动资格下放成分支条件后，不合格的人也会多出一条没有效果的「发动了【战法】」空战报——要留在触发器条件的 `any` 组里。②不要用 `repeat`（`min = max`）合并相同的动作块：引擎 `randint` 上下界相等也消耗一次随机数，同种子战报会平移。③`overrides` 只在解析期起作用（`patched_actions`），执行器与前端都不读它；删除全部模板动作、嵌套补丁改 `type`、给标量字段写对象补丁都报中文错误。④**按规则保留**（动作整体不同 / 跨事件）：垂心万物 combo 分支（`normal_attack` vs `damage`）、神机莫测对敌 / 补混乱分支、先登死士外层、锦帆军已溃逃分支；百战无怯 / 七进七出两条触发器事件不同、条件或动作随事件不同，`event` 数组合不了。⑤**待用户裁决**：江天长焰「灼烧」「水攻」两个相邻 conditional 动作相同——合并后同时持有两种状态的敌军只判一次 50%（现在各判一次、最多 2 层长焰），是行为变化，默认不动（问过未获答复）。⑥奇兵间道换 `state_id` 归入「只差参数」是我的解读，用户若认为换状态算「整个动作不同」可移回保留清单。

### 2026-12-19 · ZCode（GLM-5.4） · v5.15「造成伤害并使其 XX」迁移 damage.follow_up + 威震华夏逐目标判定 + 高橹连营补 50%
- 做了什么：按用户对 v5.14 盘点清单的四点裁决迁移（计划 `.zcode\plans\follow-up-migration-and-per-target-chance-v5.15.md`）。**裁决**：①只绑定突击类战法与描述明确写「对 xx 造成伤害，且对受到伤害的目标 xx」的战法；②「所有概率对群体 / 全体施加的战法改为逐单体判定」的范围经追问裁定**只限这次清单**（威震华夏、高橹连营），库里其余 17 条整组一次的写法不动；③摧锋断刃绑定、横扫千军不绑定（伤害被规避仍判定震慑）；④高橹连营「受到伤害提高」补 50%。**纯数据改动，引擎与框架零改动。**
- 数据：当锋摧决 / 速乘其利 / 暴戾无仁 / 勇冠三军 / 止戈为武——删 `apply_states`，状态原键移入 `damage[0].follow_up`；摧锋断刃——`repeat(3) > group` 里每击的状态移入该击伤害的 `follow_up`；梦·威震华夏——删顶层 `damages`，猛攻按施放次数分支各带 `follow_up: fear`（恐惧只作用于受到这次猛攻伤害的目标），**另加只打猛攻的兜底分支**（伤害挪进分支后，「第 5 次及以后施放 / 明策强制发动且施放计数为 0」会没有分支命中——兜底分支保住改写前「有伤害无恐惧」的口径）；威震华夏——去 `repeat` 壳，缴械 / 计穷 state 自身 `chance` 0.5、主将分支 overrides 0.65（每名敌军各掷一次；不与猛攻绑定）；高橹连营——6 处 `arena_incoming_up` 补 `chance: 0.5`（与伤害并列，不绑定）；9 个条目补 `notes`。
- 验证：新增 `test_follow_up_migration_v515`（17 用例，全读真实库条目）+ `test_gao_lu_lian_ying` 追加 3；`test_assault_target_rules` 形状断言改写；**反向验证**——新测试对着 HEAD 旧数据跑，11 个迁移相关用例失败、5 个行为不变用例通过；全量 `Ran 1754` 全绿（1736 − 2 + 20：梦·威震华夏改纯 actions 条目后退出 parity 选取，少 2 个生成用例）；parity 先比对后 regen 3310 → 3210——移除 100 = 梦·威震华夏，变化 88 = 威震华夏（每次施放 2 次判定 → 6 次，随机流平移），五个原生突击与全部未涉及条目 / 混合阵容**零差异**；梦·威震华夏用旧条目复算 98 个差异种子，**事件集合完全相同、只是顺序**（恐惧从「全体伤害打完后统一挂」变为「逐目标紧跟各自的伤害」）；smoke 9 条目同场 120 种子 0 崩溃（九个效果全部真实触发）；网页实测（8123 内置浏览器）九条目战报 + 九个详情页，用户数据三文件 md5 前后一致。
- 关键文件：`battle_arena/data/skills.json`、`tests/test_follow_up_migration_v515.py`（新）、`tests/test_gao_lu_lian_ying.py`、`tests/test_assault_target_rules.py`、`tests/unified_parity_golden.json`。文档：`data/README.md`、`README.md`、CUSTOM_SKILLS + 镜像、ROUND_PHASES + 镜像、cheatsheet / rules、暂未实现机制、状态说明、阅读指南、WEB_UI_PLAN。
- 遗留/注意：①**按裁决未绑定**（保持伤害与状态并列、被规避也施加）：横扫千军、威震华夏、高橹连营、斩将搴旗、将门虎女、刀出如霆、五雷轰顶、疾风骤雨、枪舞如风 + 测试库 3 条；②盘点发现两条描述与写法不一致、按范围裁定本轮不动——**刚柔并济**（描述「每个目标独立判定」、实现是触发器级整组一次）、**垒实迎击**（注记明示整组一次），已记入暂未实现机制近似表待以后裁决；③恐惧的 `effect_chance` 是**状态生效概率**（挂在实例 `runtime_params.probability`，等目标尝试发动战法时才掷），不是施加概率——测它要读实例参数，.spy `random.chance` 看不到；④击杀场景要打死**副将**才能区分新旧写法（打死主将战斗直接结束，两种写法都不施加）；⑤`follow_up` 里每条动作必须显式带 `type`（原生 `apply_states` 条目不带，直接搬过去解析报错）；⑥parity 只选「含原生简写键」的条目——条目改成纯 `actions` 后会退出金样，重生时其快照移除，用例数随之变化；⑦阅读指南附录 A 完整文件树自 2026-12-13 起一直没重生成（v5.14 收尾写的「附录 A 同步」没做到），本轮按磁盘重新生成为 543 个文件，并在附录 C 记了一条坑。

### 2026-12-19 · ZCode（GLM-5.4） · v5.14 事件与伤害流程完善（护卫前移 + 目标选择优先级 + 战法时机/准备流程 + 附加动作）
- 做了什么：按用户重申的普攻 / 战法两条流程落地（计划 `.zcode\plans\flow-rework-escort-targeting-prepare-followup-v5.14.md`）。①**护卫转移前移**到伤害流程入口（「被选择为伤害目标」）——早于「造成/受到伤害前」与一切防御判定，原目标不掷规避、不触发伤害前，整段流程只对护卫来源走一遍；②**普攻目标选择 = 锁定 → 嘲讽覆盖锁定 → 援护**（新时机 `NORMAL_ATTACK_START`「发动普攻」是 `redirect_normal_attack` 的作用点，`NORMAL_ATTACK_BEFORE` 改为「普攻目标发布」只观察）；③**战法目标选择 = 混乱 > 挑拨 > 锁定**，只对随机敌军单体 / 群体生效（新模块 `target_rules.py`，载体路径与动作层共用；单体并存不再触发引擎 ValueError）；④**战法时机**：`*_SKILL_CAST` 改为「战法目标发布」（目标确定后，payload `target_ids` / `phase`）；准备流程重排——发动战法（取消窗口）→ `PREPARE_SKILL_START` → 准备前效果 → `PREPARE_EFFECTS_FINISHED` → `PREPARE_STARTED`，下次行动 `PREPARE_FINISHED` → 正式效果 → `*_SKILL_AFTER`（只发一次）；⑤**附加动作** `damage.follow_up`（挂「造成/受到伤害后」，同 `DAMAGE_DEALT` 口径，目标恒继承实际伤害目标；不设「伤害完成」时机——用户否决第一版计划）。
- 引擎（VENDORED v5.14 批）：`damage_system.calculate` 改薄包装（入口咨询重定向器换目标，返回值统一 `redirected_to`），原流程体 `_calculate_flow` 单次 `resolve_hit(phase="full")`（删两段编排与 `_escort_consumed`）；`normal_attack_system` 普攻 fact / 群攻锚点 / 反击判定改用 `damage.target_id`；`cleave_derived_damage_system._event` 事件目标跟随 `result.target_id`；`provocation_integration` 删死开关（`CONFUSION_CONTROLS_TARGET_DECISION` 从未被写入），混乱直接压过挑拨。
- 框架要点：`TriggerAwareTargetResolutionSystem.resolve`（发动普攻 → 引擎解析 → `apply_normal_attack_target_rules` → 目标发布 + 援护驱散）；`_cast_publisher` 一次性回调（载体解析成功直接发，无载体由 `_FIRST_TARGET_HOOK` ContextVar 在首次选出非空目标时发）；`_execute_plan(on_admitted=)` 在恐惧 / 发动率 / 取消窗口之后回调（准备完成在此发）；强制发动（明策 / `force_cast`）**补发目标发布**（v4.73 的「不派发 CAST」作废——否则出现「发发动后却不发目标发布」）；`follow_up` 解析期拒绝 target / target_count / 嵌套 / 容器与流程动作 / 空列表。数据只动两处：陷阵突袭、天下无双的锁定触发器 `NORMAL_ATTACK_BEFORE` → `NORMAL_ATTACK_START`。
- 验证：新增 5 文件 37 用例（`test_flow_v514_escort` 8 / `_normal_attack` 7 / `_skill_targets` 7 / `_preparing` 6 / `_follow_up` 9）；既有修订 7 文件；全量 `Ran 1736` 全绿；parity 金样零差异不 regen（锁定类是纯触发器条目不在金样内）——改用 `git archive HEAD:battle_arena` 自包含对照树定向比对：陷阵突袭 + 嘲讽 67% / 33% → **100% 打嘲讽来源**，无嘲讽分布不变、胜负 60/60 不变，准备类 + 发动后观察者从准备回合挪到正式回合；smoke 3 阵容 × 40 种子 0 崩溃；网页实测（8123 内置浏览器）三场景通过（嘲讽期内敌方主将普攻全打 ST神吕布、典韦护卫转移伤害落护卫来源、辕门射戟两回合战报行不变）。
- 关键文件：`sgs_v2/battle_core/damage_system.py`、`normal_attack_system.py`、`cleave_derived_damage_system.py`、`provocation_integration.py`；`battle_arena/target_rules.py`（新）、`active_skills.py`、`skill_trigger_system.py`、`action_executor.py`、`builder.py`、`config.py`、`action_specs.py`、`custom_skills.py`、`data/skills.json`、`tests/test_flow_v514_*.py`。
- 遗留/注意：①`PREPARE_*` 四时机与 `*_SKILL_BEFORE/AFTER` 一样**只对拥有者本人成立**——测试探针必须挂施放者自己的战法；明策只在「有准备战法开始准备」时触发，测强制发动要另备一个准备战法来触发它；②`*_SKILL_CAST` 的 `TRIGGER_TARGET` 是**施放者**（目标在 payload `target_ids`），按目标联动请写 `damage.follow_up`；③锁定掷骰前移到选目标之前、准备类「发动后」挪到第二回合——带陷阵突袭 / 天下无双或准备类 + 发动后观察者的对局同种子 RNG 流平移，对照旧战报时先想到这点；④引擎 `counterattack` 状态库内不可配置，反击跟随护卫转移只有代码审读、未单测；⑤**库内「造成伤害并使其 XX」句式战法本轮未迁移到 `follow_up`**（仍是伤害与状态各自结算、伤害被规避状态照常施加），盘点清单在计划文件执行记录里，待用户逐个裁决后另起一轮；⑥parity 金样不含纯触发器条目，此类改动归因走自包含对照树；⑦文档：ROUND_PHASES / CUSTOM_SKILLS（追平 v5.11 起的镜像滞后）/ cheatsheet / VENDORED / 状态说明两篇 / 暂未实现机制 / README×2 / 阅读指南均已同步。

### 2026-12-19 · ZCode（GLM-5.3） · v5.13 特殊基础伤害统一口径（dot 记录基础伤害数值 + cleave 完整流程 + 无属性兵力项×2）
- 做了什么：按用户四项裁决 + 转移修正统一「特殊基础伤害」口径——施加/触发时用特殊计算的伤害值**代替基础伤害**再走正常伤害计算流程。①dot：施加那一刻按双方实时属性/兵力跑基础公式记录进状态（`base_damage_at_application`），tick 走 LIVE 管线 + `fixed_base_damage`（复用铁索的固定基础伤害通道）——乘区全实时、**可会心/奇谋**（实时掷施加者会心状态）、**转移不重算**（记录值跟随护卫递归）；②settle_dot 存活/阵亡统一同口径；③cleave 群攻派生从手搓管线改走完整 `calculate`（防御链+乘区+会心+分区，结算目标跟随 result.target_id 支持护卫转移）；④无属性伤害改 `troop_damage(兵力) × 2`。
- 引擎（VENDORED v5.13 批）：**FROZEN_APPLICATION 结算路径整体退役**（`_calculate_frozen_application`/`_calculate_base_damage_from_frozen_facts` 删、构造即 raise；枚举与 frozen_basis 字段留作快照载体）；`freeze_final_damage` 改名 `freeze_base_damage`（烤终段数字/施加时会心掷点/修饰计划锁定三机制退役）；新公共方法 `calculate_base_damage`（只跑公式段）；`is_periodic` 改按 `source_type is CONTINUOUS`；validate 放宽（fixed_base_damage 非空的 LIVE 请求跳过攻方存活校验）。
- 验证：`test_special_base_damage_v513` 8 用例；既有修订 7 文件（旧冻结口径断言反转/区间化）；全量 `Ran 1699` 全绿；parity regen 3310 条 **229 条变化全为 dot 条目**（兴云布雨 100+血溅黄砂 100+my_strategy_dot 29，逐条归因=乘区实时+会心掷点平移 RNG）；smoke 40 种子 0 崩溃；网页实测（8313）dot 施加/跳伤/到期/刷新行正常、奇谋数值触发对照（6519 vs 2500）、战报伤害行无会心标记=项目既有口径（普攻会心同）。
- 关键文件：`sgs_v2/battle_core/damage_system.py`、`continuous_damage_basis_producer.py`、`stage10_state_params.py`、`trigger_system.py`、`effects.py`、`state_lifecycle_system.py`、`cleave_derived_damage_system.py`、`battle_systems.py`、`battle_arena/action_executor.py`、`tests/test_special_base_damage_v513.py`。
- 遗留/注意：①测 dot 用例必须从 **STATE_APPLIED 事件 payload** 读 basis（战斗结束清场 STATE_CLEARED_ON_BATTLE_END，终态查 states 无效）；②施加者阵亡场景必须用副将自杀（主将阵亡=全灭判负终结战斗）；③dot 会心战报行与普攻一致**不带「会心」标记**（项目既有口径，非回归）；④预备形态（prepared）的基础伤害记录时点=**战前施加时刻**（`_freeze_prepared_payload` 战前捕获、转换直接继承）；⑤cleave 若用 plan_derived 会双重分担——必须 `partition.plan(context, id, result)`。

### 2026-12-18 · ZCode（GLM-5.3） · v5.12 伤害流程改造（BEFORE_DAMAGE 前移 + 护卫转移终结普攻事件 + 护卫来源施加限制）
- 做了什么：按用户对伤害流程的三点裁决改造管线——①「受到伤害前」事件前移到目标确定后、一切防御判定之前（造成伤害前 ≡ 受到伤害前，同一次派发拆双视角；被规避/被转移的攻击同样先派发；护卫转移后对护卫者从头走伤害流程，原目标与护卫者各一次）；②护卫转移 = 普攻事件结束（`DamageResult.redirected_to` 标记 → 突击与普攻命中后一并不触发，伤害层事件照发；连击照常）；③护卫来源不可被施加护卫（新 `ESCORT_SOURCE_PRESENT` + 战报行）。事件顺序维持「受到伤害后 → 突击 → 命中后」（用户裁决对齐三战实际，实测发现的顺序倒挂不修）。
- 关键事实（讨论阶段实测确认，写进 v5.12 计划）：护卫转移局 `actual_target_id` 仍是原目标（resolution 解析期产物）而 `damage.target_id` 是护卫者（递归结果）——突击与 NORMAL_ATTACK_AFTER 的 target 都=原目标，突击伤害还会被护卫再转移一次（护卫者一回合双挡）；guard 援护在目标解析层改目标（突击照发打援护者、命中后 target=援护者）；guard+escort 并存时伤害链 a→（援护）c→（c 的护卫）b 两跳。
- 引擎（VENDORED v5.12 批）：`damage_system.py` 派发块挪到 L393 前（is_periodic 按 FROZEN basis 判定，删 frozen 内部派发）、`DamageResult.redirected_to` 字段 + 递归 replace 标记。框架：`active_skills.py._normal_attack_hit` 加 redirected_to 判未命中；`reapplication.py` 加 `_escort_source_instance/_escort_source_rejected`（两路径挂点，含失效中实例）；`report.py` 拒绝句式。
- 验证：`test_damage_pipeline_v512` 7 用例；全量 `Ran 1691` 全绿；parity+lowering 94 零变化（金样不含持节镇西/舍身卫主——纯 triggers 条目被 NATIVE 过滤器排除、链零掷点）；smoke 40 种子 0 崩溃；网页实测（8312 内置浏览器）孙坚+典韦 vs 于禁——转移句式/护卫到期后直伤+勇挚刚毅反击/当敌制决 12 层无上限/战报弹窗全正常。
- 关键文件：`sgs_v2/battle_core/damage_system.py`、`battle_arena/active_skills.py`、`reapplication.py`、`report.py`、`tests/test_damage_pipeline_v512.py`。
- 遗留/注意：①若未来出现 chance<1 的 BEFORE 订阅者，派发点前移会平移共享 RNG 流中骰的位置、转移局多掷一次（当前库内无此形态）；②「即将受到伤害」第二段事件（护卫后、抵御前）语义占位未实装（无消费者）；③连击与普攻命中无关是引擎既有行为（checkpoint 只查存活/眩晕/缴械），与用户确认口径一致。

### 2026-12-18 · ZCode（GLM-5.3） · v5.11 ST卫瓘/ST孙坚/ST于禁 + 三自带（持节镇西/勇挚刚毅/当敌制决）+ BEFORE_DAMAGE 新事件
- 做了什么：新增率土三武将 st_wei_guan（**晋——新阵营**，styles.css `[data-faction^="晋"]` 青玄配色）/ st_sun_jian（汉）/ st_yu_jin（魏）与三自带战法；引擎与框架落地「造成/受到伤害前」新事件（VENDORED 第 v5.11 批）。
- 引擎：`EventType.BEFORE_DAMAGE`——`damage_system.calculate()` 在命中判定后、公式解析读属性**之前**派发（payload 含 damage_type/source_type/source_skill_id/source_state_id/is_periodic）；snapshot_only 纯预演不派发；dot 冻结基座路径在 `_calculate_frozen_application` 开头单独派发（is_periodic=True，用户裁决「含持续伤害」）；无订阅者零 RNG（parity 金样零变化证实）。框架 `on_damage_before` 拆派 **BEFORE_DAMAGE_DEALT**（subject=攻击者）/ **BEFORE_DAMAGE_RECEIVED**（subject=受击者），trigger_target=事件主体；damage_types/damage_source_types 条件自动生效；attribute 动作此时落地即 push 重算，**本次伤害即受影响**（攻方冻结口径下攻侧 buff 不改当次 dot 跳数值、防侧实时生效）。
- 用户四项口径裁决：①持节镇西三段加成各受对应属性影响；②**a/b 校准基准 =（加点后面板 × 1.2 + 20）× 1.1**（×1.2 盾 S 适性、+20 与 ×1.1 为未来建筑加成预留——当前无建筑实战值低于校准点属预期）；③三锚点不共线 → 保「翻倍 + 三倍」两点 + floor 保底（22 点 / 5% / 8%）；④BEFORE 含持续伤害。解算：b = cal2−cal1 = **92.4** 恒定、a = 184.8−cal1（六值见 skills.json notes）。
- 战法口径：持节镇西（COMMAND）友军全体（不含自己）兵刃造伤前武+22 / 谋略造伤前智+22 / 受伤前统+22，duration 1 + instance + max_stacks 4——**引擎 duration 1 过期时点 = 下回合推进时（覆盖当回合全程）**，notes 与测试均按实际语义校准；勇挚刚毅（PASSIVE）受兵刃 60% 单体反击 / 受谋略 40% 群体（CHOOSE_N_RANDOM_ENEMY 2，「敌军群体」三战口径）/ 受超 10% 兵力伤害双增益（兵刃增伤 accumulate 4 层 + 受疗提升 instance 4 层）；当敌制决（COMMAND）战前自减伤 50% 整场 + 受击后来源受伤 +8% accumulate **无上限**（不写 max_stacks）。
- 数据：孙坚政 72/1.10、魅 90/1.42 自定；于禁政 57/0.7、魅 53/0.4 照搬三战普通于禁（slgsim curl data-initial/data-growth 校验 50 级 91.3 ✓）；general_data 兜底三将按 st_dian_wei 模板补形状（空 dict 会挂 test_general_attributes 的 troops 键）。
- 验证：+22 用例三文件（test_st_wei_guan 9 / test_st_sun_jian 7 / test_st_yu_jin 6）；全量 `Ran 1684` 全绿；parity+lowering 94 用例零变化；smoke 40 种子三将同队 0 崩溃；counts 116 将 / 128 法 / custom 12 将 18 法。**坑**：T2 群体反击断言用敌方自缴械隔离 T1（放完主动仍普攻）；T3 大伤害阈值 1000 需敌攻 600+（attack 300 vs defense 1 只有 881）；A 适性下测试属性直接设 cal 值（×1.0 换算别绕弯）。
- 关键文件：`sgs_v2/battle_core/events.py`、`damage_system.py`、`battle_arena/skill_trigger_system.py`、`builder.py`、`config.py`、`data/generals.json`、`general_config.json`、`skills.json`、`skill_config.json`、`web/styles.css`、`tests/test_st_{wei_guan,sun_jian,yu_jin}.py`、`tests/test_web_data.py`。
- 遗留/注意：无。晋阵营徽记为文字+CSS 配色（faction 自由字符串无枚举），用户网页端可自行查看效果。

### 2026-12-17 · ZCode（GLM-5.3） · v5.10 率土双战法（百战无怯/垒实迎击）+ 前缀大整理（EX/小写 st_）
- 做了什么：新增率土之滨战法百战无怯（st_bai_zhan_wu_qie）/ 垒实迎击（st_lei_shi_ying_ji），并确立 id 前缀命名规则（三战无前缀/sp_/tuo_；率土 st_/xp_；自制 ex_，已固化 cheatsheet）。
- 前缀大整理（用户四项裁决）：①仓库实际不存在「XP吕布/XP陈宫/XP高顺」——真实身份是 SP吕布/SP陈宫/SP高顺（sp_lv_bu 等）+ xp赵云（xp_zhao_yun），四个全改 ex_（EX吕布/EX陈宫/EX高顺/EX赵云）；②ST 批 4 将 6 法 id 大写 ST_ 统一小写 st_（显示名不变；「ST_」字面只出现在 id，ST_TROOPS 等常量不受影响——替换规则限定 `ST_(?=[a-z])`）；活数据 general_data/team_data 键迁移（张飞 custom:ST_xian_qu_tu_ji → 小写）；陷阵营 owner_names SP高顺→EX高顺；parity 金样 100 行纯 id 字符串替换。
- 框架 v5.10 批：①`ArenaModifierParams.stack_group` + state 动作键（仅 arena_*）——叠层归属组：instance 计数（action_executor 按组过滤）/ remove_state 掉层（原有过滤）/ has_stack_state 层数条件（原有）都只认同组，多来源叠层互不误伤；②evasion `consume_on_hit`（引擎 VENDORED v5.10 批：规避掷点后无论成败必定移除；必中/无来源/no_evasion 不掷点不消耗；无此类实例 RNG 零变化——parity 证实）。
- 战法口径：百战无怯整段限副将——开局 3 层封顶（instance×3 相加 60%）→ 回合开始/受兵刃谋略伤害各掉 1 层并回血（heal_coefficient 2.0 受智力、无层不回血）→ 造成伤害（任意来源）+1 层；垒实迎击主效果不限副将——受普攻 50% 回血 + 50% 净化（用户裁决移除全部负面按项目等级机制、描述改写）+ 必发获得规避（一次性、不可叠加）；副将每回合开始 50% 援护友军全体。
- 验证：全量 `Ran 1662` 全绿（+23 用例两新文件）；parity 94 用例过、金样仅 id 替换；smoke 40 种子百战无怯 412 触发/垒实迎击 93 触发；counts custom 9 将 15 法。
- 遗留/注意：战斗结束会清场（STATE_CLEARED_ON_BATTLE_END）——终态层数断言必须用订阅式快照（事件回调里数实例）；嘲讽是施加给敌方的 debuff（持有者被迫攻击施加者），探针别加在自己身上；敌方带主动战法时放完仍普攻，「谋略不触发」类测试要给敌方自缴械隔离。

### 2026-12-17 · ZCode（GLM-5.3） · v5.09 舍身卫主改版：护卫状态（伤害目标转移）
- 做了什么：v5.08 典韦承担机制的结构缺陷（damage_share 是最终减伤条目、受「最终减伤最高 90%」约束——友军仍吃 10%）改为「护卫」状态：持有者即将受到伤害时**伤害目标转移**给护卫来源（典韦）。三轮用户裁决：防御顺序（同一目标）＝**规避 → 护卫 → 抵御**（规避成功则护卫不参与不消耗；护卫无效才到抵御）；转移视作一次新的伤害事件（对典韦重掷规避/抵御、按其属性状态结算）；必中只压制规避/抵御、对转移本身无效；嘲讽/锁定只决定原定目标；范围=所有兵刃类型伤害（含兵刃 dot）全部伤害源；单跳；可驱散；护卫≠援护（guard 仅普攻、目标解析层，维持现状）。
- 引擎（VENDORED v5.09 批）：`resolve_hit` 拆 phase（full/evasion/no_evasion）+ `damage_system.set_damage_target_redirector` 注入 + `calculate()` 两段编排（递归重走、`_escort_consumed` 单跳）；无护卫时两段合计与原单次 RNG 逐位一致——**parity 金样零变化证实**。v5.08 的 `share_damage_types` 三处一并移除（唯一使用者即本条目，VENDORED v5.08 批改写为已撤销）。
- 框架：`damage_rules.py` 新状态 escort（EscortStateParams + redirect_damage_types None=全部 + make_escort_damage_redirector：类型范围/来源阵亡/来源=攻击者/来源=目标四处无效）；builder 注入；config 键 `redirect_damage_types`（仅 escort）；report「护卫」；removability 增益可驱散；reapplication 功能 ONCE。
- 关键文件：`sgs_v2/battle_core/{stage11_state_runtime,damage_system,damage_partition_system,stage9_state_params}.py`、`battle_arena/{damage_rules,builder,config,custom_skills,report,removability,reapplication}.py`、`data/skills.json`、`data/skill_config.json`、`tests/test_st_dian_wei.py`（7→23 用例）。
- 验证：全量 `Ran 1639` **全绿**（2 skipped 既有）——v4.97 起 2 个既有活数据失败（test_gang_yi / test_cast_count_and_threshold）本次一并修稳（lineup/合并视图显式 troop_type；gang_yi 端到端补传 special_states 段——cang_qi 定义在数据段，此前靠全量跑测模块间全局注册顺序兜底，单跑会 KeyError）；已在 HEAD 工作树复现两失败为既有、与 v5.09 无关。parity 94 用例全过金样零变化（不 regen）；smoke 40 种子舍身卫主 40/40 场均 862、战报「护卫」施加/到期/被驱散正常；counts OK。
- 遗留/注意：战报里被护卫者无转移备注行（伤害行天然显示「敌方 → 典韦」，计划里已记录「代价小则省略」取舍）；谋略照常打被护卫者；单体随机探针在护卫转移改变 RNG 流后可能连续选中典韦——相关断言用 AOE 探针（test 注释有说明）。

### 2026-12-17 · Zhanlu（Kimi） · 队伍配置滚动保持与详情兵力编辑
- 做了什么：`renderModal()` 统一捕获/恢复 `.team-config-list.scrollTop`，覆盖新建、换将/交换、下阵、兵种、兵力、战法、命名、删除及失败回滚；关闭后归零，重开回顶部。
- 做了什么：详情删除等级装饰条，在原位置加入兵力滑杆和数值输入；选用兵种移到适性标题右侧并加黑色内凹竖线。`/api/general/config` 接收校验 `troops`，只改武将默认值，不联动当前布阵或已保存队伍。
- 验证：相关 66 项通过；全量 `Ran 1599` = 1595 通过 + 2 跳过 + 2 既有兵种配置错误，无新增失败。`node --check`、`py_compile` 和 `git diff --check` 通过。
- 浏览器验证：900px 横屏覆盖 11 类队伍操作与重开归零；390px 竖屏保存中/后均保持滚动。兵力滑杆同步、Enter+change 去重、非法值回退、1/10000 边界、当前/已存槽位不联动均通过；截图复核轨道清晰、标题竖线和无横向溢出。控制台 0 错误，唯一 warning 为故意输入 `bad` 的原生数值提示。未修改真实用户数据，未提交/推送。

### 2026-12-16 · Zhanlu（Kimi） · 教程交互、队伍槽位与立绘删除安全
- 做了什么：教程扩为 27 步，新增 A/B 队一键上/下阵与队伍配置步骤；气泡支持 Pointer Capture 拖拽、选中描边、视口边界限制，位置按步骤 ID 与横竖屏存入 `arena_tutorial_bubble_positions`，仅本机保存。
- 做了什么：新增统一清理和步骤过渡函数，换步/跳过清除高亮、监听器、计时器及教程弹窗/菜单；队伍简卡支持红 × 下阵和同 UID 槽位交换；立绘删除增加名称确认；「演」圆章仅视觉左移 4px。
- 验证：静态 51 项通过；全量 `Ran 1595`，新增用例无失败，2 个既有兵种配置错误不变；GitHub DNS 造成的 1 个瞬时网络错误单独重跑通过，恢复后等价 1591 通过 + 2 跳过 + 2 既有错误。
- 浏览器验证：iframe 390px/900px 验证拖拽与刷新恢复、横竖屏独立记忆、菜单/队伍配置步骤推进、跳过清理、交换/下阵和立绘取消/确认；圆章计算样式 `left:-4px`，无水平溢出。未修改真实队伍文件或立绘文件，未提交/推送。

### 2026-12-16 · Zhanlu（Kimi） · 全模式页面容器与库页对齐（仅 CSS）
- 做了什么：恢复 `.view` 与顶栏同宽居中和顶部留白；桌面库标题区首行统一 108px；武将库按钮组微调下移对齐返回按钮；战法库单按钮独立限宽；竖屏 actions、数量、工具区统一 grid 行并复位 transform，解决按钮数量导致的漂移。未改 JavaScript、HTML、Python、Android 或用户数据。
- 关键文件：`battle_arena/battle_arena/web/styles.css`、`battle_arena/tests/test_web_data.py`、README、WEB_UI_PLAN、手机端说明、维护注意事项。
- 验证：静态 50 项通过；全量 `Ran 1594` = 1590 通过 + 2 跳过 + 2 既有兵种配置错误；iframe 900px 横屏两库按钮 left/top/width/height 完全一致，390px 竖屏两库坐标也完全一致，顶栏与 `.view` 左右边界相等、顶部间距明确，控制台 0 错误。
- 遗留/注意：只完成布局与文档变更，未重建 APK；`team_data.json` 用户改动未提交。

### 2026-12-16 · Zhanlu（Kimi） · 统一精简战报、固定设置栏与音符状态
- 做了什么：横竖屏结果页统一为居中「战报详情」+正文，移除统计摘要/胜负/种子/返回按钮；右侧同列详简、分页连续、上下回合，正文与工具列独立滚动，矮屏可操作。竖屏设置 tabs 改 fixed 底部并读取 `sbBottom`；音符暂停灰白、播放亮橘 + 较暗白框线，无背景填充。教程关闭文案同步。
- 关键文件：`battle_arena/battle_arena/web/app.js`、`web/styles.css`、`battle_arena/tests/test_web_data.py`、`battle_arena/tests/test_app_update.py`、相关 Guide。
- 验证：相关 50 项通过；全量 `Ran 1593` = 1589 通过 + 2 跳过 + 2 既有兵种配置错误；iframe 真实加载同应用，390×700 竖屏 fixed 栏滚动前后 top 不变、48px 导航栏留白 136px；900×360 横屏工具列 client 220 / scroll 359，可独立滚动，准→一→二→一、末页禁用、Esc/蒙版不退出、×关闭正常。
- 兼容修正：`MakeZipVersionTests` 不再要求首发 `team_data.json` 必须为空，改为 schema/teams 类型断言，用户队伍保留且测试通过。未重建 APK，未提交用户 `team_data.json` 改动。

### 2026-12-15 · Zhanlu（Kimi） · 音乐文件与 Release 规则（无版本号）
- 做了什么：加入 4 个共享音乐文件；Release 标题改为当前/最近版本化提交的 `Vx.xx`，说明使用对应 push 的完整更新说明，移除固定包说明；纯立绘/音乐/图片提交不升版本、不写新说明的规则写入维护文档、阅读指南和全局约定。
- 关键文件：`.github/workflows/update-package.yml`、`battle_arena/data/music/`、`Guide/维护注意事项.md`、`Guide/项目阅读指南/项目阅读指南.md`、`APK_SHELL.md`。
- 验证：相关 51 项通过；全量 `Ran 1592` = 1588 通过 + 2 跳过 + 2 既有错误；文档计数校验通过。无版本号、无新更新说明、无 APK 重建。

### 2026-12-15 · Zhanlu（Kimi） · v5.08 顶栏细节、共享素材与真实下载进度
- 做了什么：品牌/音符改同容器 12px 等距；暂停为无外框暗色音符、播放为白色凸起按钮；五个横屏导航等宽居中。立绘与音乐可入 Git，仓库同名优先、本地独有保留。新增 Actions 每次 main push 发布真实 update.zip 与 manifest（zip 字节数/SHA-256/完整 commit），匹配时真实百分比、损坏拒绝、未就绪回退该 SHA 的 codeload。进度条改黑底金边实芯，文字在左下；在线更新说明按用户原文替换。
- 关键文件：`web/index.html`、`web/app.js`、`web/styles.css`、`app_update.py`、`.github/workflows/update-package.yml`、`android/tools/make_update_manifest.py`、`tests/test_app_update.py`、`tests/test_web_data.py`。
- 验证：相关 49 项通过；全量 `Ran 1590` = 1586 通过 + 2 跳过 + 2 既有错误；浏览器实测品牌两处 12px 间距、暂停/播放计算样式、下载 40%/未知 MB/更新 85% 和文字左下位置，最终控制台 0 错误。
- 遗留/注意：Actions 必须等实际 push 后才能验证；浏览器自动化仍固定竖屏，横屏多尺寸未实测。本次不改 Android 原生桥、不重建 APK。计划/参考图与其他 AI 的未提交内容未主动提交。

### 2026-12-15 · Zhanlu（Kimi） · 顶栏、背景音乐与设置页改版
- 做了什么：横屏导航改深色金属按钮/亮金当前页/点击下沉；新增音符播放菜单与 `data/music` 全目录循环、暂停续播；设置页改版本/音乐选项卡，横屏 1:5 侧栏、竖屏底部横排；PC 增加音乐 API/导入导出，Android 增加 SAF 与 FileProvider 桥。音乐本地保留、同名本地优先，不入 Git。
- 关键文件：`music_library.py`、`web_server.py`、`app_update.py`、`web/index.html`、`web/app.js`、`web/styles.css`、`MainActivity.kt`、`AndroidManifest.xml`、`music_file_paths.xml`、`build.gradle.kts`。
- 验证：全量 `Ran 1576` = 1572 通过 + 2 跳过 + 2 既有错误；临时 WAV 实测导入、a→b→a 循环、长音频暂停续播和导出 SHA-256 一致；APK 构建/lintVitalRelease/apksigner 通过，versionCode 3 / 1.2，SHA-256 `A26A67A14ADD243D36CB3406FD57409B33F7FDEC00559ABDCDB0EEF0A02FEFE6`。
- 遗留/注意：浏览器自动化实际验收为竖屏 583×711，横屏多档视口受工具限制未实测；Android 真机 SAF、取消回调和目录打开/SAF 回退待用户验收；部分 ROM 不支持直接定位应用私有目录。测试音频已全部清理。

### 2026-12-17 · ZCode (GLM) · v5.08 ST神吕布/ST典韦/ST马岱 + 三自带被动
- 做了什么：三名 ST 武将入库（custom 6→9 将/10→13 法；典韦政治/魅力 29+0.1/58+0.12
  取 slgsim 官方值）。两框架扩展 + 一引擎补丁：`redirect_skill_targets` 新动作
  （主动战法敌方目标锁定主将——动作层 `_apply_skill_target_lock` 才是生效点 +
  SkillTargetPolicy 适配器双保险；顺带修 damage 动作 TRIGGER_COUNTERPART 恒空的
  既有缺口）、`consume_on_hit` 状态键（马岱一次性结算清零）、`share_damage_types`
  引擎键（典韦只承担兵刃；VENDORED v5.08 批）。
- 关键文件：action_specs/config/action_executor/builder/active_skills/
  damage_rules/skill_trigger_system/custom_skills + sgs_v2 三文件（VENDORED）+
  四个 data JSON + 三个测试文件。
- 遗留/注意：①「天下无双」与官方吕布自带同名不同 id，同队被同名唯一拒绝；
  ②观察他人事件（NORMAL_ATTACK_AFTER 等）必须显式 `subject_side`，ALLY 不含自己；
  ③split 工具幂等契约=general_data 次序跟 config 序（8300 服务器按 config 序回写，
  与工具追加序一致，注意新增武将后跑一次工具规范化）；④全量 1623 = 1619+2跳+
  2既有（同日另一 AI +37 用例已并入基线）。

### 2026-12-15 · ZCode (GLM) · v5.07a 修复启动器文件检查误报（用户实报）
- 做了什么：用户运行 start_web.ps1 报「项目文件不完整」清单全红。根因是
  v5.06c 的回归——当时把控制台 CWD 挪到仓库根（防 Windows 目录锁卡死换码
  rename），但 `Test-ProjectFiles` 清单仍是相对路径，从此解析到仓库根下不存在的
  `battle_arena\__main__.py`（实际在 `battle_arena\battle_arena\`）。修复：清单
  用 `Join-Path $ProjectRoot` 锚定，与 CWD 解耦。
- 关键文件：`battle_arena/tools/start_web.ps1`（仅 Test-ProjectFiles 一处；其余
  检查/启动均绝对路径或 PYTHONPATH，不受影响）。
- 遗留/注意：①若在**克隆**上遇到此报错：克隆的 ps1 还是旧版，先直接命令启动
  （仓库根为 CWD + PYTHONPATH 指向克隆 battle_arena）再走网页在线更新拉到本修复，
  或从 F 盘复制该文件；②教训已记：改启动器必须跑 `-CheckOnly` **和**一次真实
  启动，不能只验证当时关心的路径。

### 2026-12-15 · ZCode (GLM) · v5.07 在线更新先比版本再下载
- 做了什么：用户手机实测更新功能可用后提出「不检查版本直接下载 60MB」。裁决
  **以 commit SHA 为版本货币**（不用人工版本号——小改动只推补丁不更 v 号也不
  影响更新，任何 push SHA 必变）：`apply_from_github` 在 check_github 后比对
  本地 commit（version.json 优先，7/12/40 位前缀匹配；开发树回退 git HEAD），
  一致直接返回 already_latest 零字节下载；git 树「本地领先远端」也跳过（防
  F 盘工作区被远端旧码倒灌）。手机端**零 APK 改动**（JS 以
  `ok && restart_required === false` 兜底判定，在线更新拉到本改动后即生效）。
- 关键文件：`battle_arena/battle_arena/app_update.py`（_local_commit/_up_to_date/
  force）、`web_server.py`（already_latest 状态）、`web/app.js`（文案与判定）。
- 遗留/注意：①force=True 逃生口 UI 暂未暴露；②克隆（version.json=8e3f4b8）与
  手机在下次点更新时会真实下载一次拿到本改动，之后再点应答「已是最新」——
  可作验收口径；③全量 `Ran 1562` = 1558+2跳+2既有失败（新增 6 用例）。

### 2026-12-15 · ZCode (GLM) · 关闭双实例；建立本交接日志
- 应用户要求停止主项目（8300）与克隆（8700）两个网页实例，端口已确认释放
  （用户即将用其他 AI 做前端显示效果改善，故先腾出环境）。
- 建立 `AI协作日志.md` 作为跨工具交接渠道；回补 2026-12-13 起的手机端/更新功能脉络。

### 2026-12-14 ~ 12-15 · ZCode (GLM) · v5.06/06b/06c 网页端 GitHub 更新 + 端口段 + 手机更新修复
- 做了什么：PC 网页端新增 GitHub 在线更新（`/api/version`、`/api/update/ping|github|status`
  四端点，无桥时前端 fetch + 500ms 轮询）；端口分段 resolve_port（主 8300~8500 /
  克隆 8700~9000，占满逐字提示后退出）；手机端更新三修（连接成功即绿勾、无
  Content-Length 显示已下载 MB、versionCode 1→2 首启保护性重建）。
- 关键文件：`battle_arena/battle_arena/web_server.py`、`app_update.py`、`web/app.js`、
  `web/styles.css`、`tools/start_web.ps1`、`android/.../MainActivity.kt`、
  `android/app/build.gradle.kts`。
- 遗留/注意：① codeload zip 是三层结构（仓库根/项目目录/包），`_locate_project_prefix`
  按 `battle_arena/web_server.py` 实际位置定前缀（v5.06b 修）；② Windows 下换码 rename
  会被「以项目目录为 CWD 的任何进程」锁死——启动器已 Set-Location 仓库根、serve() 启动
  即 chdir、`_swap_by_children` 子项搬运兜底（v5.06c 修）；③ status 端点终态单列
  `result` 键（快照 ok 键覆盖外层 ok 字面量的坑）；④ 克隆经 GitHub 更新到 8e3f4b8
  **端到端闭环已验证**；⑤ APK versionCode 2（83.9MB）已重建，**待用户手机覆盖安装实测**。
- 提交：fcd515e / 0f2f4a4 / 8e3f4b8 / 37535aa。

### 2026-12-13 ~ 12-14 · ZCode (GLM) · v4.99 ~ v5.05b 手机端 APK 壳系列
- 做了什么：v4.99 APK 壳（Chaquopy 17.2.0 + Python 3.14 + WebView，filesDir/code 热更新，
  GitHub 公开仓库零 token）；v5.00 手机端体验改版（设置页、竖屏「演」圆章下拉、25 步
  等待式教程）；v5.01 四项修复（教程气泡、第 4 步混合等待、竖屏详情页上立绘下页签）；
  v5.02~5.04 状态栏 saga 终章（**Chromium WebView 不渲染自身 padding，padding 须落
  android.R.id.content 父容器**；app_update.py untracked 未进首发 zip 的死锁修复；
  Chaquopy `toJava(Map)` 不支持 Python dict → json 中转）；v5.05/05b 在线更新改版
  （连通性测试按钮、符号+进度条三态、`_direct_opener` 强制直连、**callAttr 的
  keyword-only 形参必须 `Kwarg("name", v)` 显式传**，否则位置实参静默绑错形参）。
- 关键文件：`android/`（MainActivity.kt、build.gradle.kts、build_apk.ps1）、
  `battle_arena/battle_arena/app_update.py`、`web/app.js`。

### 2026-12-12 及更早 · ZCode (GLM) · v4.x 引擎与战法迭代
- 做了什么：战法引擎统一执行路径（v4.81）、状态重施/偷取/uses/恐惧等机制、多批新武将
  新战法、战报详简与分页（v4.89/4.91）、布阵页改版（v4.94）、梦系列战法（v4.92/4.93）、
  config/data 拆分（v4.98）等。
- 遗留/注意：此段历史详见 git log 与《项目阅读指南》附录 E（版本行/计数）；
  `.zcode/plans/` 内有各轮计划文件（含执行记录）。

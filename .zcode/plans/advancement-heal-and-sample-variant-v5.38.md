# v5.38 计划：进阶加成补全（直接回复 × 进阶、典藏 / 动态计入进阶）+ 删除示例队变体「马超」

> 2026-12-27。基线 = main `4935d7f`（v5.37，标签 `u-4935d7f68f05`）。v5.35 收尾后用户提出三点（下方 §1）。本文件是计划 + 包间契约 + 执行记录。

## 1. 用户原话（逐字）

「1.删掉示例队变体「马超」及相关测试。2.直接回复动作是什么意思，不受属性影响的回复吗？不受属性影响的回复也应当受进阶加成影响。前n回合的状态一般都指在战前准备阶段施加duration为n的状态，这个目前的实现应该没问题。3.典藏和动态激活在计算进阶增减伤和治疗加成时都算作进阶一次，目前实现了吗？我忘记了。」

## 2. 调研结论（2026-12-27，主会话实读 `4935d7f`）

- **示例队变体「马超」** = `xiliang_vs_baima__team0_1`（样例「西凉对白马」A 队第二席的内联武将，`origin: sample_team`），由旧迁移工具 `tools/normalize_data.py` 导入测试库，存在于 `data/test_generals.json`（`general_library`）与 `data/test_team_config.json`（`team_configs`）。v5.35 入库官方马超 `ma_chao` 后成为「真身对真身」重名。
  - 没有任何测试按 uid 引用它；`test_general_config_split.py` 引用的是同一阵的 `xiliang_vs_baima__team1_2`（另一席）。**更正**：v5.35 收尾汇报里说它「被 test_team_config / README / test_general_config_split 引用」，其中测试一项不准确。
  - 相关的是计数：`data/meta.json` 的 `library_groups.test.generals = 44`、`tests/test_web_data.py:84`、`tests/test_web_server.py:103`、`battle_arena/README.md:204/431`、`battle_arena/data/README.md:14`。
  - 用户本地数据（`general_config.json` / `general_data.json` / `team_data.json` / `equipment_data.json` / `tuo_*.json`）对它 0 引用，删除不影响保存的队伍。
  - 测试库里另有 4 个同类历史变体与主库重名（吕布 `custom_generals__team1_0`、张辽 `custom_generals__team1_1`、曹操 `custom_generals__team0_0`、赵云 `xiliang_vs_baima__team1_1`），`test_data_files.py::test_main_and_test_generals_do_not_share_names` 为「所有 sample_team 来源」设了豁免。本次不动这 4 个。
- **直接回复动作** = 战法发动当时立刻回复兵力的 `recovery` 动作（百战无怯「恢复一定兵力（恢复率200%）」、佳人等）；区别于「急救 / 休整」这类先挂状态、之后触发才回血的持续状态。与「受不受属性影响」无关：公式 H = CEIL((兵力回复 + 影响属性值) × 回复系数 × (1 + 进阶数量 × 0.02)) 里，属性项与进阶系数是两个独立因子。
  - 治疗公式 `TreatmentFormulaSystem.calculate` 的进阶乘区靠调用方传 `modifiers=TreatmentModifierSnapshot(red_pool_multiplier=ExactRatio(100 + 2n, 100))`。
  - **已传（乘进阶）**：引擎三处——`after_damage_support.py:150`、`periodic_team_support.py:140`、`state_lifecycle_system.py:521`（急救 / 休整，施加时冻结）。
  - **未传（恒为 1，缺口）**：框架四处——`action_executor.py:2739`（`_execute_recovery`，所有直接回复动作）、`skill_trigger_system.py:2081`（行动开始伤害分支回血）、`:2727`、`:3185`（累计受伤回血）。
- **典藏 / 动态计入进阶**：**未实现**。`UnitRuntime.advancement_stars` = `general.advancement`（进阶数本身，校验 0–5）；`collection_skin` / `dynamic_skin` 目前只用于 ① 各 +10 点自由属性点（`general_progression.skin_free_points`）② 战法里显式声明的 `COLLECTION` / `DYNAMIC` 来源加成（经 `context.metadata[SKIN_FLAGS_KEY]`）。
  - 进阶增减伤：`damage_system.py::_advancement_rate` = `[2 + (等级 − 30) / 20] × 进阶数量 / 100`（30 级后生效），读 `source.advancement_stars` / `target.advancement_stars`；持续伤害在施加时冻结（`FrozenSourceFormulaFacts.source_advancement_stars_at_application`，校验上限 5）。
  - 治疗加成：上述三处引擎调用点都读 `advancement_stars`。
- 「前 N 回合」：用户确认现状没问题，不动。
- 工作区现状（不动）：用户未提交的 `data/skills.json` 改动（`st_chi_jie_zhen_xi` 触发器手改）、9 张新立绘（华佗 / 夏侯渊 / 马超 / 黄月英 / 庞统 及典藏）、`picture/`、`sound/`。工作树用已提交的 `skills.json`。

## 3. 口径

| 编号 | 口径 |
|---|---|
| R1 | 删除 `xiliang_vs_baima__team0_1`：`test_generals.json`、`test_team_config.json` 各删一条；`meta.json` 测试库武将 44 → 43；相关计数断言与文档同步。 |
| R2 | 「相关测试」的实际处理：没有需要删除的测试；改两处计数断言（44 → 43）；`test_main_and_test_generals_do_not_share_names` 的豁免从「所有 sample_team 来源」收紧为「显式历史名单 4 个 uid」——以后再有示例变体与主库重名会直接报错。其余 4 个历史变体、样例文件 `samples/xiliang_vs_baima.json`、迁移工具都不动。 |
| R3 | **所有按回复率计算的回复都乘进阶系数**：H = CEIL((兵力回复 + 影响属性值) × 回复系数 × (1 + n × 0.02))，n = 治疗来源武将的有效进阶数（施加该治疗效果的武将，与急救类一致）。包括框架四处缺口调用点。固定数值回复（`amount`）、按伤害比例回复（`heal_by_damage`、倒戈 / 攻心等）不走回复率公式，不变。 |
| R4 | **有效进阶数** n = 进阶数 + (典藏已激活 ? 1 : 0) + (动态已激活 ? 1 : 0)，用于且仅用于：进阶增伤（造成伤害 × (1 + 幅度)）、进阶减伤（受到伤害 × (1 − 幅度)）、治疗加成（× (1 + n × 0.02)）。持续伤害施加时冻结的进阶同样取有效进阶数。幅度公式与「30 级后生效」不变。 |
| R5 | **不纳入**（按用户表述只算了增减伤与治疗加成）：战法里声明的 `ADVANCEMENT` 来源加成（发动率 / 施加概率 / 触发概率 / 幅度按进阶数）仍只读进阶数本身；`COLLECTION` / `DYNAMIC` 来源照旧按显式声明生效；自由属性点规则不变。 |
| R6 | `advancement_stars` 本身仍限定 0–5、含义不变（进阶数）；有效进阶数上限 7。 |
| R7 | **（主会话回归时发现的既有崩溃，顺带修）**执行者在某个动作内部阵亡后，该动作剩余的目标不再结算，不抛异常。「梦桃园」关羽发动【梦·威震华夏】打敌军全体，中途被 EX赵云【拓·舍身卫主】反击致死，`_execute_damage` 的逐目标循环只查终局锁存、没查执行者存活 → `InvalidDamageParticipantError: damage source is dead`。复现：进阶 0 且无典藏 / 动态时「梦桃园 vs 飞天赵云」种子 2。 |

## 4. 执行方式

两个子代理（`5-3-flash`，思考度最大）在独立 git 工作树里并行，主会话监控 / 集成复核 / 浏览器实测 / 收尾（见 [[execution-mode-parallel-subagents]]）。集成后由一个收口子代理同步跨包文档与计数锚点。

| 包 | 内容 | 白名单 |
|---|---|---|
| P1 示例队变体 | R1 / R2 | `data/test_generals.json`、`data/test_team_config.json`、`data/meta.json`、`tests/test_data_files.py`、`tests/test_web_data.py`、`tests/test_web_server.py`、`battle_arena/README.md`（仅「44 名」两处）、`battle_arena/data/README.md`（仅「44 名」一处） |
| P2 进阶与回复 | R3–R6 | 引擎 `sgs_v2/battle_core/`（`unit.py`、`damage_system.py`、治疗调用点、冻结事实）、框架 `builder.py`、`action_executor.py`、`skill_trigger_system.py`、受影响的既有测试、新测试、技术文档（CUSTOM_SKILLS 双镜像、CUSTOM_GENERALS 双镜像、VENDORED_ENGINE_NOTICE、README 的技术条目、`data/README.md` 技术说明、维护注意事项、暂未实现机制如有） |
| P3 阵亡后崩溃 | R7 | `action_executor.py`（`_execute_damage` 目标循环的存活守卫，定点改动）、新测试 `tests/test_dead_actor_mid_action.py`、因口径需要调整的既有测试 |
| 收口 | 跨包文档 | `AI协作日志.md`、`Guide/项目阅读指南/项目阅读指南.md`（版本表 / 核对行 / 用例数）、两份 README 的用例数锚点、`validate_skills.py --counts` 全过 |

工作树（`F:\game\san simulator\.zcode\worktrees\`，从 `4935d7f` 拉出，已同步用户本地数据与 `samples/`，`skills.json` 用已提交版本）：`p1-sample-variant`（`v538/p1-sample-variant`）、`p2-advancement`（`v538/p2-advancement`）、`p3-dead-actor`（`v538/p3-dead-actor`）、`integrate`（`v538/integrate`）。

公共约束沿用 v5.35 计划 §2：只改白名单；不做 git 写操作（仅限自己工作树内 `git add <具体文件>` + `git commit`，不 push / stash / merge）；不动用户本地数据与 `samples/`；既有战法定义只读；不用系统浏览器、不带 `--open`；引擎改动逐条登记；自检报告如实，数值结论必须有实跑输出（清单里每一行都要实跑提取，不写「按公式推演」）。

## 5. 主会话验证

- 基线：`4935d7f` 全量 `Ran 2599 tests OK (skipped=2)`。收尾时全量只增不减、`validate_skills.py` 与 `--counts` 全过。
- 回归：改前树（`4935d7f`）与改后树跑同一批用例——内联 3 组 + `samples/` 全部配置 × 3 种子；差异只允许出现在「进阶 > 0 或带典藏 / 动态的武将造成的伤害、受到的伤害、回复量」上，逐项归因。
- 定点探针：直接回复（进阶 0 / 3）、急救（典藏 / 动态）、进阶增减伤（5 红 + 典藏 + 动态、30 级以下）、持续伤害冻结值、`ADVANCEMENT` 来源加成不受影响。
- 内置浏览器实测（临时数据副本 + 写入护栏）：网页端给武将开典藏 / 动态后跑一局，回复量与伤害按新口径。

## 6. 收尾

集成分支合并 → 主树快进（保留用户未提交的 `skills.json` 改动与新立绘）→ 全量 / validate / 回归 / 浏览器 → 收口子代理同步文档 → 提交计划文件 → `u-<12位短SHA>` 标签双推 → 清理工作树 / 分支 / exclude → 更新记忆。

## 7. 执行记录（主会话追加）

- 2026-12-27：调研完成（§2）。发现 main 已前进到 `4935d7f`（v5.36 / v5.37 为另一会话的装备铸造动画），版本号改用 v5.38、基线换为 `4935d7f`；最初按 `edead79` 建的三棵工作树已删除重建。干净树全量 `Ran 2599 tests OK (skipped=2)`。计划落盘，派出 P1 / P2。
- 改前对照：无进阶内联 3 组（合计指纹 `30e2a0c4…`）与 `samples/` 36 份 × 3 种子已落盘；真实队伍对照脚本 `%TEMP%\zcode-v538\real_regress.py`（用户保存的 7 支队伍两两互打 21 组 × 3 种子，三种数据变体：现状 / 关典藏动态 / 进阶与皮肤全清零）在改前树上各成局 45（「马岱法官」队的 SP法正 没有默认兵种而藤甲兵要求全队同兵种，18 局配置报错，改前改后一致）。独立探针 `%TEMP%\zcode-v538\probe_v538.py` 的改前数值：直接回复倍率恒为 1.00；急救 ×1.00 / ×1.06 / ×1.10（典藏动态未计）；进阶 5 + 典藏 + 动态的增伤 / 减伤仍为 ×1.15 / ×0.85。
- P1 返回 `63312a6`：复核通过（两份 JSON 各删一条、计数 44 → 43、豁免收紧为 4 个显式历史 uid、新增用例），全量 `Ran 2600 tests OK`；合入集成分支 `926a6fb`。它顺带查出：`validate --counts` 的用例数锚点有 3 处仍写 2598（v5.36 / v5.37 留下的旧账），另有 3 处文档还写「测试库 44 名」——留收口。
- 回归中发现既有崩溃（R7）：`plain` 变体「梦桃园 vs 飞天赵云」种子 2 抛 `InvalidDamageParticipantError: damage source is dead: A2`。新建工作树 `p3-dead-actor` 派出 P3。
- P2 返回 `c48a20f`（代码）/ `52663e3`（文档）：复核通过——`UnitRuntime.effective_advancement_stars`（`min(7, 进阶 + 典藏 + 动态)`）与模块级鸭子函数 `effective_advancement_stars(unit)`；进阶增减伤、三处引擎治疗调用点、四处框架直接回复调用点都改读有效进阶数；`FrozenSourceFormulaFacts` 新增 `source_skin_advancement_stars_at_application`（施加时冻结皮肤增量）；新测试 32 例；CUSTOM_SKILLS / CUSTOM_GENERALS 双镜像逐字节一致、VENDORED_ENGINE_NOTICE 已登记。合入集成分支 `5923d7c`，集成态全量 `Ran 2632 tests OK`。P2 如实备注（均未改）：`_frozen_advancement_out_multiplier` 自 v5.13 起没有调用方；锦囊主将治疗的 `source_intelligence` 是施加时冻结智力；`UnitRuntime.snapshot()` 没有皮肤字段（只有 `engine.py` 的调试导出用到它，不影响行为）。
- P3 返回 `9236e1b`：复核通过——`action_executor.py` 的 `_execute_damage` 与 `_execute_stack_layer_damage` 目标循环开头加「执行者阵亡或战斗终局即 `return`」，与动作循环入口同一口径；新测试 `tests/test_dead_actor_mid_action.py` 3 例。合入集成分支 `d6a3404`，集成态全量 `Ran 2635 tests OK (skipped=2)`（基线 2599，+P1 1 / +P2 32 / +P3 3），测试文件 186 → 188。
- 最终集成态复核（对照树 = `git archive d6a3404` + 本地数据）：崩溃局正常结束（`plain` 种子 2：B 胜 3 回合；**用用户真实对战状态的种子 5 在改前代码上同样崩溃**，改后 B 胜 8 回合）；内联无进阶 3 组合计指纹仍为 `30e2a0c4…`；探针：直接回复 ×1.0000 / ×1.0619 / ×1.1401，急救 ×1.0000 / ×1.0606 / ×1.1422，进阶 5 + 典藏 + 动态的增伤 / 减伤 ×1.2100 / ×0.7900（30 级 ×1.0000），`advancement_stars` 仍为 5、有效进阶数 7。
- 回归归因：`samples/` 36 份 × 3 种子里 10 份纯内联逐字节一致、17 份改前就报配置错误（不变）、9 份引用真实主力武将有差异（预期）；「马岱法官」队 18 局配置报错（SP法正 没有默认兵种而藤甲兵要求全队同兵种，改前改后一致）；`plain` 变体 44 局逐字节一致。
- **等价性检验**（`%TEMP%\zcode-v538\equiv_check.py`）：只做事件归因不够严谨，改为在改后代码上临时打「旧行为补丁」（框架两处模块读 0、引擎与伤害读进阶数本身、冻结皮肤增量置 0）后与改前逐字节比对——通过即证明改后的全部行为变化只来自 R3 / R4。第一次实现有概念错误（只把有效进阶数改回进阶数，还原不了「直接回复改前不乘进阶」），冒烟 6 局不一致后改成完整补丁，冒烟 6/6 一致再全量重跑。
- 等价性检验结果（无装备条件，用户保存的 7 支队伍两两互打 21 组 × 3 种子 + `samples/` 36 份 × 3 种子）：`plain`「改后 + 补丁 = 改前」44 局，唯一差异是 R7 修掉的崩溃局（改前报错、改后正常），改后原样 44 局与改前完全一致；`skins_off` 45 / 45 一致（改后原样 45 局全有变化，预期）；`real` 45 / 45 一致（原样 45 局全有变化，预期）；样例 57 / 57 一致（原样 30 局一致、27 局有变化）；两侧同样的配置报错 18 + 18 + 18 + 51 局不变。
- 内置浏览器实测（集成分支代码 + 临时数据副本 + 写入护栏，端口 8126）：一键上阵「梦桃园」vs「飞天赵云」，种子 2 → B 胜 4 回合、种子 5 → B 胜 8 回合，两局页面战报与集成代码离线重放（同一请求体、同一数据目录）**逐字节一致**（md5 `7150ca56…` / `b35805fd…`），战报弹窗「统计 / 详情」与武将统计表正常。公式调用对照：梦·仁德载世的直接回复改前 `modifiers=None`（215 / 858），改后乘区 1.14（245 / 979）。实测后服务已停、进程已退出。
- 检验覆盖缺口补测：前面三种变体与样例都是「无装备条件」（副本里没放 `equipment_data.json`），而网页端对战会按 `equipment_data.json` 自动给武将带上已保存的装备（`web_data._apply_equipment_loadout`），浏览器实测时种子 5 的真实数据崩溃就只出现在带装备时。补跑 `equipped` 变体（主目录数据原样复制到 `%TEMP%`：含装备与你手改的 `skills.json`，不做任何改写）：「改后 + 补丁 = 改前」45 / 45 一致，改后原样 45 局全有变化（预期），两侧同样配置报错 18 局不变。
- 收口子代理返回 `0ad70da`（集成分支 HEAD，父提交 `d6a3404`）：`AI协作日志.md` 新增 v5.38 条目；阅读指南头部核对行 / 统计口径（610 → 642 个文件，按磁盘实点）/ 代码规模表 / §9 标题与清单（188 / 2635）/ 版本表 v5.38 行 / 「测试库 44 名」两处 → 43；`battle_arena/README.md` 用例数锚点 + 功能特性条目 + 「v5.38 的新增覆盖」段挪到 v5.35 段之后并补齐三包 + 把过期的「三战 122 武将」纠正为实点数 78（`generals.json` 78 条 = 三战 66 + 自定义 12；旧数 122 是把测试库 44 也加了进去）；`data/README.md`「测试 44 名」→ 43；`WEB_UI_PLAN.md` 测试库 44 → 43；CUSTOM_SKILLS 双镜像补「阵亡即停（v5.38）」段；维护注意事项新增固定原则第 12 条。主会话复核：提交只含这 8 份文档；全量 `Ran 2635 tests OK (skipped=2)`；`validate_skills.py` 与 `--counts`（18 条锚点）我亲自复跑全过；两份双镜像逐字节一致。
- 收口子代理「发现但未改」（均不在白名单，留给用户裁决）：`data/README.md:410` 仍写「三战 72 名」「special_states 11 个」（实况 78 / 12）；`WEB_UI_PLAN.md` 多处旧数（generals 66、skills 120、skill_config 159、特技实装 77、「现三战 66/120 + 测试 44/39」）；`AI协作日志.md` 全局约定区「当前全量 1954 例」是 v5.24 时代的旧数；阅读指南附录 A 的树体是 v5.33 世代快照、未整体重生成；`data/meta.json` 的 `library_groups.main` 仍是 v4.96 快照（66 将 / 120 战法，网页端分组计数由 `build_catalog` 实时统计，不受影响）。
- 前端里典藏 / 动态按钮的提示只写「获得 10 点自由属性点」，没提现在还各按 1 次进阶计入进阶加成（`web/app.js` 的「典」「动」按钮 title 与激活成功 toast）——属于界面文案，未经用户确认不改，已向用户提议。
- 主树快进 `4935d7f` → `0ad70da`（30 个文件；主树未提交的本地文件与分支改动零重叠，`skills.json` 手改与本地数据原样保留）。主树全量 `Ran 2635 tests`、**2 条失败**（`test_st_wei_guan.ScalingTests.test_anchor_points`、`BeforeDamageBuffTests.test_strategy_buff_intelligence`）：原因是你未提交的 `skills.json` 手改把持节镇西的缩放常数从 `a: -116.908, b: 92.4` 改成了 `a: 200, b: 200`，这两条用例守的就是校准锚点。已用临时树验证与 v5.38 无关——改前代码（`4935d7f`）配这份手改同样 2 条失败，改后代码配已提交的 `skills.json` 全过。`validate_skills.py` 与 `--counts` 在主树全过。

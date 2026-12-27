# 2026-12-28 维护：持节镇西手调适配 + 清理同名测试武将 + 立绘入库 + 文档数据同步（无版本号）

> 基线 = main `9389656`（v5.38，标签 `u-9389656b73e9`）。本轮**不更新版本号、不写更新说明、不打 `u-` 标签**，只做普通提交并推送。本文件是计划 + 包间契约 + 执行记录。

## 1. 用户原话（逐字，2026-12-28）

「1.持节镇西的缩放常数改变是我有意做的。2.典藏和动态按钮的提示不用更改。3.与主库同名的测试武将、示例武将等都删掉，相关的测试文件也清理掉。4.提交立绘，不用更新版本号也不用更新说明。5.同步文档数据。WEB_UI_PLAN.md、协作日志等的数据你要注意一下，我用gemini改了装备锻造的锻造动画，不要把相关的数据和描述给删改了。」

## 2. 调研结论（主会话实读 `9389656` + 主目录现状）

- **持节镇西**（`st_chi_jie_zhen_xi`）：你的未提交手改只动了谋略条一个缩放块——`a: -116.908, b: 92.4` → `a: 200, b: 200`（`c: 1` 不变）。这与 v5.32 你手调武力 / 统率两条（216/216、210/210，提交 `cd79204`）是同一种改法：a=b、c=1 → factor = max(0, (x + a) / b × c) = 1 + 面板/b，翻倍点 = b、三倍点 = 2b。v5.32 时测试按这个口径适配过，这次照同一先例办。受影响的只有 `tests/test_st_wei_guan.py` 两条：`ScalingTests.test_anchor_points`（守旧锚点）与 `BeforeDamageBuffTests.test_strategy_buff_intelligence`（卫瓘智力 301.708 时期望约 44；新口径下 factor = 1 + 301.708/200 = 2.50854 → 22 × 2.50854 = 55.188，正是主树全量里看到的 55.18788）。文档里没有任何一处写持节镇西的校准数值，只有该测试文件的注释。
- **与主库同名的测试库武将**：恰好 4 名，全部 `origin: sample_team`（界面标签「示例队伍」）——吕布 `custom_generals__team1_0`、张辽 `custom_generals__team1_1`、曹操 `custom_generals__team0_0`、赵云 `xiliang_vs_baima__team1_1`。它们各有：`test_generals.json` 一条、`test_team_config.json` 一条（该文件按武将 uid 存对战配置）。你的本地数据（`team_data.json` / `general_data.json` / `general_config.json` / `equipment_data.json` / 拓印库）对它们 0 引用，`samples/` 也不按 uid 引用——删除不会让保存的队伍缺将。
- **删除后变成孤儿的测试战法**（测试库里只剩这 4 人用）：`arena_disarm_active` 不攻（吕布携带）、`arena_weapon_and_silence` 当锋摧决（张辽自带）、`arena_prepared_strike` 破阵摧坚（赵云自带）、`arena_recover_command` 刮骨疗毒（曹操携带）；另有一条上一轮留下的孤儿 `arena_weapon_strike` 横扫千军（v5.38 已删的「马超」变体的自带）。五条在 `skill_config.json` 里各有条目。`tools/skill_descriptions.py` 与 `tests/test_runner.py` 各有引用，需随删。无关的既有孤儿 `my_final_aura` 终局压制不动。
- **「相关的测试文件」**：全仓库只有 `tests/test_data_files.py` 按 uid 引用这 4 名（豁免名单 `HISTORICAL_SAMPLE_TEAM_COLLISIONS`）；计数断言在 `tests/test_web_data.py`、`tests/test_web_server.py`；`data/meta.json` 的 `library_groups.test` 是 43 / 39。依赖样例文件的 `test_runner.py` / `test_builder.py` / `test_general_config_split.py` 用的是别的样例武将，不受影响，不删。**样例配置文件 `samples/*.json` 不动**（独立的示例配置，单元测试在用；旧迁移工具 `tools/normalize_data.py` 是一次性工具、默认不覆盖 `data/`，不改）。
- **立绘**：未跟踪的正好 10 张——华佗、夏侯渊、徐庶、貂蝉、马超、黄月英 的原皮 + 后五名的典藏立绘，全部是合法 PNG（358–845 KB），命名符合「`{名}.png` / `{名}-典藏.png`」约定（武将条目的 `image` 为空，界面按文件名取图）。
- **文档旧数**（上一轮收口子代理查出、未改）：
  - `battle_arena/data/README.md:410`「三战 72 名」实为 78（差的 6 名 = 徐庶 + v5.35 五名）；`:411`「`special_states` 段 11 个」实为 12。
  - `Guide/对战网页设计计划/WEB_UI_PLAN.md`：`:47` 武将 66（实 78 = 三战 66 + 自定义 12）、`:49` 战法 120 / special_states 11（实 135 / 12，分组 117 + 18）、`:54` skill_config 159（实 174，清理后 169）、`:58` 特技实装 77（实 106/107）、`:660`「现三战 66/120 + 测试 44/39」、`:708`「实装 77 个」、`:781`「现 159 个全部覆盖」。
  - `AI协作日志.md:23`（全局约定区）「当前全量 1954 例…」是 v5.24 时代的旧数。
  - 阅读指南附录 A 的树体是 v5.33 世代快照；`data/meta.json` 的 `library_groups.main`（66 / 120）是 v4.96 快照（网页端分组数由 `build_catalog` 实时统计，不受影响——是否顺手同步见 §3-R8）。
- **Gemini（Antigravity）写的锻造动画内容**（必须原样保留）：`AI协作日志.md` 的 v5.37 条目（约 54–64 行）与 v5.36 条目（约 65–76 行）；`battle_arena/README.md:201`「装备铸造舞台与装备库细节优化（v5.36–v5.37）」；阅读指南头部的 v5.37「此前」段与版本表 v5.36 / v5.37 两行；`WEB_UI_PLAN.md` 里库藏 / 铸造相关章节；`battle_arena/battle_arena/web/styles.css` 的 v5.37 段注释。本轮只改这些文件里的**计数类数字**，不动上述任何一句描述。

## 3. 口径

| 编号 | 口径 |
|---|---|
| R1 | 持节镇西手调按 v5.32 先例适配：谋略条并入「a=b、c=1」一套锚点（翻倍点 200、三倍点 400），删掉旧的 v5.11 谋略锚点分支；`test_strategy_buff_intelligence` 改用新翻倍点 200（期望 44）。你的数据改动原样入库，不由我们改写。 |
| R2 | 典藏 / 动态按钮提示不改。 |
| R3 | 删除 4 名同名示例队伍武将及其 `test_team_config.json` 配置条目；删除因此变成孤儿的 5 条测试战法及其 `skill_config.json` 条目；`meta.json` 测试组 43 / 39 → 39 / 34。样例文件、无关孤儿、迁移工具不动。 |
| R4 | 「相关的测试文件」= `test_data_files.py` 的豁免名单与相关用例（名单清空后改为零容忍）、三处计数断言、`test_runner.py` 对已删战法的引用；不删任何测试文件。 |
| R5 | 立绘 10 张直接提交，不带版本号、不写更新说明。 |
| R6 | 文档数据同步到清理后的现状：上面列出的旧数逐条改对，阅读指南头部 / 代码规模表 / §1 / §6 / §9 / 附录 A 按磁盘重数并整体重生成树体；`validate_skills.py --counts` 全过。 |
| R7 | Gemini 的锻造动画相关数据与描述逐字保留。每个被改的文档改完后自动比对：所有含「铸造 / 锻造 / forge / sfx / 打铁 / 圣光 / 书法 / 舞台」的行必须与改前逐字节一致。 |
| R8 | `data/meta.json` 的 `library_groups.main`（66 / 120）顺手同步为实况（78 / 135）——它与测试组数字在同一个对象里，一并校准。 |
| R9 | 协作日志新增一条不带版本号的维护条目（日期 + 五条裁决 + 验证），插在 v5.38 条目之前；全局约定区的全量数更新。 |

## 4. 执行方式

主会话只做环境准备、监控、集成复核与收尾；代码与文档交给子代理（`5-3-flash`，思考度最大）。按文件归属拆包，全部在独立 git 工作树里做（`.zcode/worktrees/`，基线 = 做完第 0 步后的 main HEAD，已同步你的本地数据文件）。

| 包 | 内容 | 白名单 |
|---|---|---|
| 第 0 步（主会话） | 两条直接提交：① 立绘 10 张；② 你手改的 `data/skills.json`（只有谋略条 a / b 两行） | — |
| Q1 持节镇西适配 | R1 | `battle_arena/tests/test_st_wei_guan.py` |
| Q3 同名武将清理 | R3 / R4 | `data/test_generals.json`、`data/test_team_config.json`、`data/test_skills.json`、`data/skill_config.json`（仅 5 条）、`data/meta.json`、`tests/test_data_files.py`、`tests/test_web_data.py`、`tests/test_web_server.py`、`tests/test_runner.py`、`tools/skill_descriptions.py` |
| Q5 文档同步（Q1 / Q3 合入后启动） | R6–R9 | `battle_arena/README.md`、`battle_arena/data/README.md`、`Guide/项目阅读指南/项目阅读指南.md`、`Guide/对战网页设计计划/WEB_UI_PLAN.md`、`Guide/维护注意事项.md`（仅「最近核对」行）、`AI协作日志.md` |
| 收尾（主会话） | 集成复核 → 主树快进 → 主树全量 / validate → 推送（不打标签）→ 清理 → 记忆 | — |

公共约束：只改白名单；不做 git 写操作（仅限自己工作树内 `git add <具体文件>` + `git commit`，不 push / stash / merge / reset）；不动用户本地数据与 `samples/`；既有战法定义只读；不用系统浏览器；解释器用 `battle_arena/.venv/Scripts/python.exe -X utf8`；全量测试放前台跑完（超时给足）再一次性回报；自检报告如实，数值结论必须有实跑输出。

## 5. 验证

- Q1 后：`test_st_wei_guan` 9 条全过；全量 2635 条在已提交数据下全过（主树此前的 2 条失败消失）。
- Q3 后：全量只减不增（若有用例合并则如实记录条数变化）；`validate_skills.py` 默认模式全过；独立清点：测试库武将 39、测试战法 34、`skill_config` 169。
- Q5 后：`validate_skills.py --counts` 全过；R7 的逐字节比对全过；双镜像文档（如有涉及）一致。
- 主树（带你的本地数据）全量全过、`validate` 两项全过；推送后本地与远端一致。

## 6. 执行记录（主会话追加）

- 2026-12-28：调研完成（§2），计划落盘。
- 第 0 步（主会话直接提交，均在本地未推送）：`d8aa0fc` 立绘 10 张（华佗、夏侯渊、徐庶、貂蝉、马超、黄月英 及典藏；核对过都是合法 PNG、命名符合约定）；`11c9ba0` 你手改的 `data/skills.json`（提交前逐行核对：差异只有持节镇西 INTELLIGENCE 缩放块的 a、b 两行）。更正：上一轮汇报里把这批立绘说成「含庞统」，实际是徐庶。
- 工作树（基线 `11c9ba0`，已同步本地数据文件与样例）：`q1-chizhen`（`maint/q1-chizhen`）、`q3-dups`（`maint/q3-dups`）、`integrate-m`（`maint/integrate-m`）；`.zcode/worktrees/` 重新写进 `.git/info/exclude`。Q1 与 Q3 两个子代理（`5-3-flash`）同时派出。
- Q1 返回 `b033ae9`：只改 `tests/test_st_wei_guan.py`（+22 / −36）——谋略条并入 `_NEW_CAL`（200, 200.0, 400.0），删掉旧 `_CAL` 特判分支与只为它服务的 `_cal()` 辅助函数，`test_strategy_buff_intelligence` 改用新翻倍点 200（期望 44）；定向 9 条全过，全量 `Ran 2635 tests OK (skipped=2)`。主会话复核 diff 无误，合入集成分支 `448cd4f`。它查出阅读指南约 489 / 1706 行与协作日志历史条目里有「谋略条仍是 v5.11 旧校准——是否有意待用户确认」的旧注记（留 Q5 追加结论）。
- Q3 返回 `d784819`：`test_generals.json` −4、`test_team_config.json` −4、`test_skills.json` −5、`skill_config.json` −5（数据文件共 436 行纯删除、零重排，重写前先证明了 dump 配方能逐字节重建原文件）；`meta.json` 分组统计 main 78 / 135、test 39 / 34；`test_data_files.py` 豁免名单删除、重名零容忍、删除项防回归断言、meta 分组数改为与库文件条目数动态相等；`test_web_data.py` / `test_web_server.py` 计数 39 / 34；`test_runner.py` 去掉对已删战法 id 的过滤；`tools/skill_descriptions.py` 删 5 条硬编码介绍。复核：删前脚本确认同名武将恰好 4 名、5 条战法在其余测试武将中无人使用。合入集成分支 `d4cd7bf`。
- 集成态（Q1 + Q3）全量 `Ran 2630 tests OK (skipped=2)`：2635 → 2630，少的 5 条是 `test_unified_parity` 按每条原生测试战法生成的用例随删除带走；此前主树的 2 条持节镇西失败消失。
- Q3 查出 `tests/unified_parity_golden.json` 与 `_pre_v481.json` 各有被删战法的 150 条孤儿快照（金样「只比对不重生成」未动）。交给 Q5：只对现行金样做 `--regen` 到临时文件、断言「旧 = 新 + 恰好这 150 条孤儿键、其余逐字节一致」后落地；`_pre_v481.json` 是历史参照不动。
- Q5（文档数据同步 + 金样清理）在 `integrate-m` 工作树派出：七类文档的现状数字逐处改对、阅读指南附录 A 按口径脚本重生成、协作日志新增不带版本号的维护条目、Gemini 的 v5.36 / v5.37 锻造动画条目与描述逐字保留并自动比对。
- Q5 返回两个提交：`04cd7e7` 金样清理（`--regen` 到临时文件后比对：旧 3310 / 新 3160、删除 150、新增 0、共同键值差异 0；文本上只少 150 行，其余逐字节一致；`_pre_v481.json` 未动）；`9bf574f` 文档同步（两份 README、阅读指南 31 处 + 附录 A 整树重生成、`WEB_UI_PLAN.md` 9 处、维护注意事项、协作日志新增无版本号条目；`validate --counts` 全过；Gemini 内容保护自检通过）。
- 主会话复核 Q5：独立比对金样（逐键）与 Gemini 内容（协作日志 v5.36 / v5.37 条目、版本表两行逐字节相同；六份文档里含「铸造 / 锻造 / forge…」的行改前改后多重集合一致，阅读指南只多出附录 A 的 7 条 forge 素材文件名清单、被改的三行长行匹配词两侧逐字保留）。通读新增文字发现四处不符合事实，打回更正 → `0424872`：①「原 v5.38 回归临时样例 24 个已删」不实（那 24 份未提交样例只有一批，是 v5.38 收尾说明把同一批文件误记成两批，没有文件被删）；②`WEB_UI_PLAN.md` 把 v4.96 的分组快照（66 / 120）写成「v5.38 时」；③两处追记把手调谋略条的主语写成了「维护」（实际是用户手调、维护只原样入库并适配测试）；④ `meta.json` 一行仍写「弱校验」（Q3 已改成与库文件条目数严格相等）。
- 主树快进 `11c9ba0` → `0424872`（与本地未提交文件零重叠）；主树全量 `Ran 2630 tests OK (skipped=2)`（带用户本地数据，此前 2 条持节镇西失败消失）；`validate_skills.py` 默认模式与 `--counts` 全过。
- 遗留（如实记录）：无关的既有孤儿测试战法 `my_final_aura`（终局压制）未动；样例配置 `samples\custom_generals.json`、`samples\xiliang_vs_baima.json` 里仍有同名示例武将与战法的内联定义（样例自包含，按口径不动）；`tools\normalize_data.py` 是一次性迁移工具未动；`meta.json` 的 `source_files` / `generated_from` 仍记着样例名（来源记录，无计数语义）。

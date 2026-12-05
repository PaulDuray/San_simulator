# 新建项目级 skill：`sanzhan-skill-maker`（三战战法制作助手）

## Context

项目体量已经很大：`CUSTOM_SKILLS.md` 2802 行 / 159 KB，`项目阅读指南.md` 1151 行 / 229 KB，`skills.json` 7039 行，`config.py` 7000+ 行。让 AI"通读项目再写战法"既撑爆上下文，又会漏规则——v4.55–v4.74 的大量改动本身就是"写了不生效 / 语义判错"的返工（缩放该配没配、a/b/c 凭感觉填、回合范围写在触发器顶层被忽略、突击目标默认值、状态重施、conditional 分支忘写 `retarget`……）。另有两个结构性漏洞：**战法条目顶层的未知键会被 `parse_skill_spec` 静默忽略**（触发器/伤害/条件里的未知键才报错）；文档计数（战法数/用例数）多次漏更（现存 `README.md`"906 个用例""40 个测试战法"已过期）。

目标：把"做战法"变成一套**分段、可核对、按需读取**的流程——逐句拆解 → 只读命中的指南章节 → 参数必问 → 机械校验 → 测试+冒烟 → 收尾清单。已确认口径：调用名 `sanzhan-skill-maker`；全套（文档 + 脚本 + 模板）；有待确认项就一次问完、答完直接做，只有需要新增框架机制（新键/新动作/改引擎）时才先给方案。

## 位置与结构

`F:\game\san simulator\.agents\skills\sanzhan-skill-maker\`（项目级，随仓库走；ZCode 规则：`name` = 目录名、小写 kebab-case；frontmatter 只用 `name` / `description`（≤1024 字符，触发词放前 ~250 字）+ 可选 `when_to_use`，多写键会导致 `safeToAutoLoad=false`；SKILL.md 正文 < 500 行，细节放 `references/` 按需读）。

```
SKILL.md              工作流 + 拆解表模板 + 路由表 + 十条硬规则 + 排查模式（目标 ≤ 350 行）
references/
  cheatsheet.md       字段/触发器字段/事件名/目标名/动作类型/概率三兄弟键/stack_mode/常用 state_id 速查
  rules.md            易漏规则详解（每条带"为什么" + 指南锚点；含 4.4.1 判定表精简版，注明以指南为准）
  examples.md         3 个范例：万军取将（指挥·战前+回合开始）/ 胜勇逐寇（conditional·overrides·force_cast·group）/ 文昭济民（coefficient_bonus·recovery·highest）+ 各自 skill_config 条目与测试文件位置
  testing.md          测试配方 + 测试陷阱清单（震慑只挡一次、战后清场、自我连锁、内联属性经等级推导…）
  finish.md           收尾文档同步清单 + 计数位置表
scripts/
  guide_section.py    只打印指南某一节 / 大纲 / 单个战法条目（纯标准库）
  validate_skills.py  全库校验 + 计数核对
  smoke_skill.py      多种子冒烟统计（无头拿"对战统计表"数据）
assets/
  test_template.py    测试文件模板
```

## SKILL.md 设计

**description**（中文、偏"推"）：凡是要新增/创建/修改/排查战法（主动/突击/被动/指挥/兵种/阵法），或给出战法描述要求实装/入库，或要改 `data/skills.json`、`skill_config.json`、补战法测试，或说某战法"效果不对/没触发/数值不符"——即使没说"战法"二字也触发。

**固定事实块**：根路径；解释器 `battle_arena\.venv\Scripts\python.exe -X utf8`（裸 `python` 是存根报 9009）；测试命令与基线（1141 用例、4 个既有失败：test_cang_qi ×2、test_gang_yi、test_cast_count_and_threshold）；不提交 git；网页实测只用内置浏览器；真实数据测试用临时副本；数据文件用锚点 Edit、不整文件重写；含嵌套引号的 Python 写成 .py 文件执行。

**六步工作流**：
1. **拆解**——把描述逐句拆成原子条目表：`# | 原文 | 时机/事件 | 主体 | 目标 | 数值/概率 | 持续/叠加 | 框架写法 | 待确认❓ | 对应测试`。每条原文都必须落到一行，任何拿不准的格标 ❓。
2. **路由读指南**——按路由表用 `guide_section.py` 只读命中的章节；字段名查 `references/cheatsheet.md`；参考同类战法用 `guide_section.py entry <id>`，不通读 `skills.json` / `CUSTOM_SKILLS.md` / 项目阅读指南。
3. **问用户**——所有 ❓ 一次问完：缩放 a/b/c（严禁编造，指南 4.4.1 五）、持续时间、叠加/刷新方式、"受a和b影响"的相加/相乘、目标歧义、"每回合"是开始还是结束。答完直接做；若某条需要新框架机制 → 停下先给方案。
4. **写数据**——`data/skills.json` 条目（只放战斗字段；`description/source/...` 禁入主库）+ `data/skill_config.json`（description 逐字照抄、tags 8 个固定键、来源字段；自创写 `library_group: custom`）→ 跑 `validate_skills.py`。
5. **测试与冒烟**——复制 `assets/test_template.py` 为 `tests/test_<skill>.py`，每条原子条目 ≥1 个断言 + 负向用例；新测试全过；全量回归与基线一致；`smoke_skill.py` 用真实阵容跑 N 种子，把统计逐条对照拆解表。
6. **收尾**——按 `references/finish.md` 同步文档与计数（`validate_skills.py --counts` 自检），汇报格式固定为：拆解表 + 统计 + 偏差/假设。

**路由表**（句式 → 必读章节 → 必查点，约 20 行），覆盖：兵刃/谋略/猛攻/斩杀/无属性 → 4.4.1 + 4.1；"受X影响"（伤害率 vs 概率/增减伤/治疗，规则相反）→ 4.4.1 一/三 + 5.1.2；"受差影响" → 4.4 末尾；"受已损失兵力/累计量影响" → 4.1 coefficient_bonus 行 + 5.5；指挥/被动/兵种/阵法 → 2.1 + 7.3/7.4（战前效果走 `PRE_BATTLE_SKILL`）；准备/两段式 → 7.6/7.7；突击 → 7.8（缺省目标=普攻目标、全体写 `FIXED_ALL_ENEMIES`、分支 `retarget: true`）；"每回合/回合开始/结束/第N回合" → 6.4 事件表 + 5.4.1 + `ROUND_PHASES.md`；"造成/受到伤害时、治疗时" → 6.4 主体缺省自己（`subject_side` / `actor_side`）；"我军随机单体 / 群体(2-3人)" → 3 目标名表 + 6.3（`CHOOSE_N_RANDOM_TEAM` + `target_count` 区间，`min=max` 写死）；施加状态/持续/叠加/刷新 → 5.1 + 5.1.3 + `Guide/状态说明/`；概率 → 5.1.2；主将/副将分支 → 6.3.1 conditional + `owner_position`；二选一 → 6.3.5；转移/偷取 → 6.3.3；驱散/净化/免疫 → 6.3.4 + 5.2.5；"立即发动" → 6.3 `force_cast`；自定义状态名 → 5.2.3；伪报/计穷/缴械/震慑 → 5.2.5 + 状态说明。

**十条硬规则**（正文内，各带 why；详解在 rules.md）：受属性影响的语义判定；a/b/c 必问；chance/rate/coefficient 与 `rate_scaling`/`heal_ratio_scaling`/`chance_scaling` 键名对应；回合范围必须写进 `conditions`；`DAMAGE_*`/`UNIT_HEALED` 不套用"主体缺省自己"；conditional 分支自选目标必写 `retarget: true`；状态重施（控制含失效中无效、`max_stacks` 必配 `stack_mode`）；突击缺省目标；`damage` 动作未知键会报错而条目顶层未知键静默忽略（靠脚本查）；自创战法的元数据只进 `skill_config.json`。

**排查模式**（"效果不符"）：`entry <id>` 取条目 → 按描述重新拆解 → 输出"原文 | 现有数据 | 实测统计 | 差异"对照表 → 修复后走同一套验证。

**维护说明**：指南章节/规则变动后同步路由表与 rules.md（`guide_section.py outline` 重新定位锚点）；脚本里的静态清单（顶层键、tags 键）标注"随框架更新"。

## 脚本要点

- `guide_section.py`：`outline <doc>`（标题+行号）、`show <doc> <锚点>`（从该标题到下一个同级或更高级标题前，按标题文本定位，行号不漂移）、`find <关键词>`（搜标题）、`entry <skill_id>`（打印 `skills.json` / `test_skills.json` 里的条目 + `skill_config.json` 条目 + 所在行号）。文档别名：`skills` / `generals` / `guide` / `unimpl` / `data-readme` / `readme` / 状态说明各文件。UTF-8 输出，纯标准库。
- `validate_skills.py`：① 两库全部条目过 `parse_skill_spec`；② 条目顶层未知键（静态已知键清单）；③ 主库禁入的元数据键；④ `skill_config.json` 覆盖全部 ID 且 `description` + 8 个 tags 键齐全；⑤ JSON 重复键；`--counts` 另算实际数量（三战/测试战法、config、special_states、测试文件数、用例数）并核对文档里的数字（`data/README.md` 当前规模、`README.md` L152-153/L331/L812、项目阅读指南 L4/L50-61/L322-326/L374-376），输出 OK/STALE + 文件行号。脚本自行把 `battle_arena\` 加入 `sys.path`。
- `smoke_skill.py`：输入 = 网页 `/api/battle` 同格式阵容 JSON → `load_catalog()` + `build_battle_config(request, catalog=…)`（`web_data.py:771`）→ 对 `start..start+N` 个种子调 `runner.simulate` → 汇总 `stats['skills']`（casts / activations / trigger_count / damage / recovery，`report.py:969-1000`）+ 胜负与平均回合；`--filter <skill_id>`。只读数据、不写盘。
- `assets/test_template.py`：以 `tests/test_wan_jun_qu_jiang.py` 与 `test_sp_zhen_ji.py` 为蓝本——`_entry()` / `_general()` / `_build()`（真实库 + special_states）/ `_unit()` / `_force_chance()`（接管并记录 `battle.context.random.chance`）+ 按原子条目命名的测试类骨架 + 文件头口径约定。

## 文档与记忆

- 顺手修正两处过期计数：`battle_arena/README.md`"906 个用例"→ 实测数、"test_skills 40 个"→ 39（实施时以 `--counts` 实测为准）。
- `项目阅读指南.md`：版本表新增 v4.75 行；按附录 D.3 核对文件总数/§1 树/附录 A 是否需计入新目录（以 D.1 计数命令口径为准）；维护约定补一句"改 CUSTOM_SKILLS.md 的规则或章节后同步 skill 的 references"。
- 记忆：项目事实（skill 存在、如何维护、脚本用法）+ 文档同步规则扩展。

## 验证

1. 脚本：`outline skills` 列出带行号的大纲；`show skills 4.4.1` 输出 L331–396 那一节；`entry wan_jun_qu_jiang` 打印条目；`validate_skills.py` 全 OK，`--counts` 先报出两处过期计数、修正后全 OK；`smoke_skill.py` 用张飞（`inherent_skill_uid` 切万军取将）对两队杂兵跑 40 种子，万军取将 trigger_count / damage > 0。
2. 模板：临时复制为 `tests/test_template_smoke.py` 跑通后删除。
3. 发现与加载：新一轮对话里 skill 出现在可用列表，`/skill sanzhan-skill-maker` 能加载。
4. 试跑（按 skill-creator 的循环，每条一轮、与你一起看结果与过程）：①一条中等复杂度的新指挥战法描述（含受属性影响的概率、2-3 人群体、主将分支）——检查是否产出拆解表、只读了命中的章节、参数问了一次、校验/测试/冒烟/收尾全走完；②一条歧义描述（"受武力和智力影响"未说组合方式）——必须发问而不是自行假定；③一条排查请求（"万军取将伤害不对"）——应产出对照表。①建议用你下一条真实需求，否则我在临时数据副本上用虚构战法试。
5. 不提交 git。
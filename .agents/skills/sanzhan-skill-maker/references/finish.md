# 收尾清单：文档同步与汇报

> 用户的硬规则（2026-11-29）：**每个任务收尾前**必须更新所有相关指南，全同步完才算完成。
> 计数不用手算：`python <skill>\scripts\validate_skills.py --counts` 会核对下表所有数字并报出过期项。

## 1. 数据与代码

- [ ] `data/skills.json`：新条目追加在 `skill_library` 末尾（`grep -n '"special_states"' data/skills.json` 定位）；条目只放战斗字段；`notes` / `influence_notes` 仅限未实现/近似（尚未获同意）/待确认未闭环记录（v5.26 用户规定——校准推导、口径、版本史一律不写）。
- [ ] `data/skill_config.json`：同 ID 条目——`description` 逐字照抄、`tags` 恰好 8 键、来源字段；自创战法加 `"library_group": "custom"`、`"source_title": "自定义"`。
- [ ] `tests/test_<skill_id>.py`：见 `testing.md`。
- [ ] 需要时把战法挂到武将（`generals.json` 的 `inherent_skill` / 候选 `inherent_skill_options`，或由用户在网页端携带）。
- [ ] `validate_skills.py` 全绿；`validate_skills.py --counts` 全 OK。

## 2. 文档同步表

| 文件 | 什么时候改 | 改什么 |
|---|---|---|
| `battle_arena/data/README.md` | 新增 / 删除战法 | 文件表里 `skills.json` / `test_skills.json` 的计数（2027-01-01 v5.41 在 L13 / L15）、"当前规模"行（L414）、"覆盖全部 N 个战法"（L16）；行号以 `--counts` 实际报出为准 |
| `battle_arena/README.md` | 新增 / 删除战法；新增测试 | "数据来自…"行的战法数（2027-01-01 v5.41 在 L209–210）、目录树里的计数（L435–L438）、用例数（L993）；行号以 `--counts` 实际报出为准 |
| `Guide/项目阅读指南/项目阅读指南.md` | 每个任务 | **附录 E 版本表加一行**（格式照上一行：版本 / 日期 / 做了什么 / 改了哪些文件 / 口径）；§6 的战法数（2027-01-01 v5.41 在 L415 / L425）；§9 标题与实测注、代码规模表的用例数与测试文件数（L482 / L484 / L57）；新增 / 删除文件时还要改：开头文件总数（L4）、§1 精简树（test_skills 在 L236）、对应分节表、附录 A 完整树（附录 D.3）；行号以 `--counts` 实际报出为准 |
| `Guide/暂未实现部分/三战官方战法暂未实现机制.md` | 新战法有未实现 / 近似部分 | 头部"最近更新"行；逐战法明细里加条目（🟢 完全 / 🟡 近似 / 🔴 未实现）。全复现的也要在头部特殊说明里记一笔 |
| `Guide/自定义武将和战法教程/CUSTOM_SKILLS.md` **和** `battle_arena/docs/CUSTOM_SKILLS.md` | 新增 / 修改了机制、键、事件、目标名、动作 | 对应章节（用 `guide_section.py outline skills` 定位）。**两份必须逐字节相同** |
| `CUSTOM_GENERALS.md` 两镜像 | 涉及武将字段 | 同上 |
| `Guide/引擎说明/VENDORED_ENGINE_NOTICE.md` | 改了 `sgs_v2` 引擎 | 记录改动 |
| 本 skill：`SKILL.md` 路由表、`references/rules.md`、`references/cheatsheet.md`、`references/finish.md` | 指南的规则 / 章节 / 计数位置变了 | 同步锚点与规则摘要；`validate_skills.py` 的静态清单（`KNOWN_TOP_KEYS` 等）随框架更新；基线数字在 `SKILL.md`「固定事实」与 `references/testing.md` §7 |
| 记忆（`san-simulator-project-facts.md` 等） | 每个任务 | 版本事实、踩坑、用户口径 |

## 3. 镜像校验（附录 D.2）

三对镜像应逐字节相同。PowerShell：

```powershell
$pairs = @(
  @('battle_arena\docs\ROUND_PHASES.md','Guide\对战回合与阶段说明\ROUND_PHASES.md'),
  @('battle_arena\docs\CUSTOM_GENERALS.md','Guide\自定义武将和战法教程\CUSTOM_GENERALS.md'),
  @('battle_arena\docs\CUSTOM_SKILLS.md','Guide\自定义武将和战法教程\CUSTOM_SKILLS.md')
)
foreach ($p in $pairs) { Write-Output ((Split-Path $p[0] -Leaf) + ' same=' + ((Get-FileHash $p[0]).Hash -eq (Get-FileHash $p[1]).Hash)) }
```

Git Bash：`cmp -s a b && echo same`。改了一份就复制到另一份，不要分别编辑。

## 4. 其他硬规则

- 不提交 git（用户自己提交）。
- 网页实测只用 ZCode 内置浏览器，不带 `--open`。
- 跑测试 / 冒烟不读写用户的真实配置；需要固定起点的数据就复制一份到临时目录。
- 数据文件用锚点 `Edit`，不整文件重写；含嵌套引号的 Python 写成 `.py` 文件执行，不塞进 `bash -c` / heredoc。

## 5. 汇报格式（给用户）

1. **拆解表**（最终版，含用户确认的口径）。
2. 实装摘要：战法 ID、类型、触发器 / 动作结构一句话。
3. 测试：新增文件与用例数；全量回归结果与基线对比。
4. 冒烟统计：`smoke_skill.py` 的表格（阵容、种子数、触发 / 伤害 / 治疗）。
5. 文档同步：逐项列出改了哪些文件。
6. 待确认 / 假设：原文没给、由你暂定的所有东西（持续时间、叠加方式、时机选择等）。

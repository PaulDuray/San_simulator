# 梦·燕人咆哮条目改写（v4.93）

日期：2026-12-08。性质：v4.92 战法的**数据改写 + 用户平衡调整**，零框架改动。

## 1. 背景

用户嫌 v4.92 的梦·燕人咆哮条目冗长，自行改写时把 `branches` 写到了**触发器顶层**
（`branches` 是 `actions` 内 `{"type": "conditional"}` 动作的字段，触发器不认识 →
解析报错「未知触发器字段 ['branches']」；报错后半句"min_round 请写在 conditions 里"
是未知触发器字段的固定提示语，与本问题无关）。修正写法已过用户确认。

用户在改写中同时做了平衡调整（均确认为有意）：

| 项 | v4.92 原版 | 用户新版 |
|---|---|---|
| 基础伤害率 / 递增 | 88% +4%/次 | **90% +6%/次**（description 已同步） |
| 奇数段事件 | ROUND_START | **ACTION_START_SKILLS**（张飞自己行动开始；阵亡后不再触发） |
| 偶数段统率降持续 | 1 回合 | **2 回合**（平衡调整） |
| 偶数段事件 | ROUND_START | ACTION_START_SKILLS（同上） |

## 2. 用户已确认口径（2026-12-08）

1. **战斗最多八回合** → R7 是最后一个奇数回合，`min_round: 7`（无上界）即完整覆盖；
   不存在"封顶 vs 无限递增"问题。**暂未实现清单里「R9 起封顶 104%」的近似留档删除**
   （R9 不存在，查表分支已是完整实现，不再是近似）。
2. 偶数分支 `duration: 2` 是有意的平衡调整，保留。

## 3. 数据改写（data/skills.json）

奇数触发器替换为（偶数触发器保持用户版不动）：

```json
{
  "event": "ACTION_START_SKILLS",
  "chance": 1.0,
  "conditions": { "min_round": 1, "round_step": 2 },
  "actions": [
    {
      "type": "conditional",
      "actions": [
        { "type": "damage", "damage_type": "WEAPON", "coefficient": 0.90,
          "target": "FIXED_ALL_ENEMIES" }
      ],
      "branches": [
        { "conditions": { "min_round": 7 },
          "overrides": { "1": { "coefficient": 1.08 } }, "retarget": true },
        { "conditions": { "min_round": 5, "max_round": 5 },
          "overrides": { "1": { "coefficient": 1.02 } }, "retarget": true },
        { "conditions": { "min_round": 3, "max_round": 3 },
          "overrides": { "1": { "coefficient": 0.96 } }, "retarget": true },
        { "retarget": true }
      ]
    }
  ]
}
```

修正用户版的四个问题：

1. `branches` 从触发器顶层移入 conditional 动作（报错根因）；
2. 三个 overrides 分支补 `retarget: true`——否则 ACTION_START_SKILLS 的分支目标被
   强制为触发目标（张飞自己），R3/R5/R7 兵刃伤害打自己（v4.92 实现时踩过）；
3. `0.102`/`0.108` 笔误改 `1.02`/`1.08`（coefficient 是小数倍率）；
4. 兜底分支 `{"retarget": true}` 保留（R1 用模板 0.90；conditional 分支必须留无条件
   兜底，否则 R1 三分支全不匹配、什么都不执行）。

分支数 5→4（含兜底），比原版更短。

`skill_config.json` description 用户已同步为「伤害率90%，每次发动增加6%」，核对逐字即可。

## 4. 测试同步（tests/test_meng_skills_fear.py）

`MengYanRenPaoXiaoTests` 用内联战法定义（独立于库条目测机制），现与库数据脱节
（0.88/0.92/0.96 + ROUND_START vs 库 0.90/0.96/1.02/1.08 + ACTION_START_SKILLS）。
同步内联定义与断言到新口径：ACTION_START_SKILLS、0.90/0.96/1.02/1.08、偶数段
duration 2。`test_inherent_choice.py` 只断言 options 列表，不受影响。

## 5. 文档同步

1. 暂未实现清单：**删除**「梦·燕人咆哮 R9 起封顶 104%」留档条目（§2.1）；
   顶部「最近更新」行改写（保留梦·威震华夏第五次起无恐惧那条）。
2. 项目阅读指南：版本表加 v4.93 行；v4.92 行内「R9 起封顶 104%」表述加同日修订
   指针（不重写历史行）。
3. 战法数/用例数不变（104 / 1420），`--counts` 应全绿。
4. 记忆：v492 记忆文件补一条修订注；**「战斗最多八回合」入项目事实**
   （max_rounds 官方上限 8——影响一切"无限递增/衰减"类效果的设计，超过 R8 的分支
   无意义）。

## 6. 验证

1. `validate_skills.py` 全绿（当前 1 个解析失败应清零）。
2. `test_meng_skills_fear.py` 单文件全过。
3. 全量回归：1420 用例、4 个既有失败不变（test_cang_qi ×2、test_gang_yi、
   test_cast_count_and_threshold）。
4. parity 金样：张飞缺省自带是 yan_ren_pao_xiao（梦版只是 options 之一），预计
   0 变化；跑一遍实锤，若有变化先归因再决定是否 regen。
5. smoke（可选）：张飞 inherent_skill_uid=custom:meng_yan_ren_pao_xiao 对杂兵队
   20 种子，确认奇数回合伤害率落在 90%→108% 阶梯、偶数回合统率降行正常。

## 7. 执行记录

（待执行后填写）

## 7. 执行记录（2026-12-08，用户「执行计划」）

全部按计划落地，零框架改动。

**数据**：skills.json 奇数触发器按计划改写（conditional iterate SELF + damage 模板
0.90 + 四分支全 retarget:true：R7 min_round:7→1.08 / R5→1.02 / R3→0.96 / 兜底）。
**实现中发现并补**：conditional 分支形式还需 `iterate`（解析报「iterate: 应为非空
字符串」；参考藤甲兵/飞熊军写 `"iterate": "SELF"`——循环一次、分支条件匹配、retarget
让动作自选目标），计划初稿漏了这一点。

**测试**：MengYanRenPaoXiaoTests 内联定义同步新口径（ACTION_START_SKILLS、模板+
overrides 形态、rounds=7、四次伤害比值断言 90/96/102/108；偶数段 duration 2）——
12/12 过。

**意外发现与处理：用户手改误伤（重要）**。全量回归出现第 5 个失败
`JunLingTests.test_command_buffs_are_nonremovable_and_false_report_suppresses`
（基线 4 个之外）。定位：与本次改动无关——用户手改 skills.json 时把治军严明
（jun_ling 状态 + 统智+20% 属性）与威武并昭（穿透 + 速度叠层）共 4 处
`removable: false` 翻成了 `true`。机制：PASSIVE 驱散者类型等级 5 ≥ COMMAND 来源
等级 2（removability.py SKILL_TYPE_REMOVAL_RANK），removable:true 后 PASSIVE 驱散
即可移除 jun_ling → 断言 removed==[] 失败（burn 的 false 未被动过 → 不是全局替换，
是精准误触）。处理：4 处恢复 false（既定设计有测试锚定）；generals.json 的
carried_skills/growth 变化是用户网页端自己的配置，未动。**教训：用户手改数据文件
后跑全量，新失败先做「HEAD vs 工作区逐战法结构化 diff」定位归属，再决定恢复还是
保留——不要假设新失败是自己改出来的。**

**验证**：validate_skills 全绿；全量 1420（1414 通过 + 4 既有失败不变：
test_cang_qi ×2 / test_gang_yi / test_cast_count_and_threshold）；parity 83/83 OK
（张飞缺省自带是原版燕人咆哮，梦版不入 parity 场景，0 变化实锤）；冒烟：真实库
条目 + 无自带杂兵确定性跑，奇数回合伤害比值 1.0/1.066/1.132/1.144（期望
1.0667/1.1333/1.2，±5% 浮动内）、无控制目标时无统率降行（CONTROLLED_ENEMIES 空
集正确）。

**文档**：本节、指南（v4.93 版本行 + 三处计数 1418→1420 + v4.92 行 R9 表述加修订
指针）、README 用例数、暂未实现清单（R9 留档删除）、记忆（v493 更新为已实施 +
项目事实加「战斗最多八回合」）。未提交 git。

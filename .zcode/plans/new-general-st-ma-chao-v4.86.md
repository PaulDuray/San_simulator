# 新武将 ST马超 + 血溅黄砂 + 先驱突击 —— v4.86 计划

> 状态：**已执行完毕（2026-12-06，8 条口径全确认，执行记录见 §7）**。按 [[plan-file-convention]] 写成计划文件。

## 1. 原文（逐字照抄）

**武将**：ST马超（`ST_ma_chao`）；阵营：群；兵种适性：骑兵S 盾兵B 弓兵C 枪兵S（**器械未给 → Q1**）；统御：7；初始属性：武力97 智力45 统率91 速度92 政治30 魅力30；属性成长：武力2.78 智力0.52 统率1.84 速度1.54 政治0.5 魅力0.5；自带战法：血溅黄砂。

**血溅黄砂**（被动，发动率100%）：战斗中，自身无法发动主动战法但使自身造成的兵刃伤害提升120%。

**先驱突击**（`ST_xian_qu_tu_ji`，指挥，发动率100%）：战斗前3回合，自身获得先攻及连击状态，并使自身武力提高30。

## 2. 拆解表

| # | 原文 | 时机 / 事件 | 主体 → 目标 | 数值 / 概率 | 持续 / 叠加 | 框架写法 | ❓ | 测试 |
|---|---|---|---|---|---|---|---|---|
| 1 | 血溅黄砂：战斗中，自身无法发动主动战法 | 战前（被动静态，被动→…→指挥排序最先） | 自己 → 自己 | — | 整场（duration 99） | `state_id: "silence"`（计穷=禁主动战法，库内官方同义描述多处）+ `removable` Q4 | Q4 | 带 40% 主动战法探针跑多回合断言零发动（SKILL_CAST 计数=0） |
| 2 | 但使自身造成的兵刃伤害提升120% | 战前（被动静态） | 自己 → 自己 | `arena_outgoing_up` rate 1.2 + `damage_type: "WEAPON"`（无"受影响"→ 无缩放） | duration 99、removable false（奇兵间道被动先例） | 与 #1 同在顶层 `apply_states`（PASSIVE + 原生两条件——奇兵间道同构） | — | 施加事件 payload rate=1.2 + damage_type；带/不带血溅黄砂对照普攻伤害比 ≈ 2.2 倍 |
| 3 | 先驱突击：战斗前3回合，自身获得先攻及连击状态 | `PRE_BATTLE_SKILL`（指挥战前，国之桢干同构） | 自己 → 自己 | — | duration 3（=前 3 回合：持有者第 4 回合行动开始时到期，奇兵间道 notes 口径） | `state first_strike` + `state combo`（removable Q5） | Q5 | 前 3 回合持有 first_strike/combo、第 4 回合行动开始后消失（事件流断言，防战斗结束清场坑） |
| 4 | 并使自身武力提高30 | 同上 | 自己 → 自己 | `attribute` flat 30（ATTACK） | duration 3、removable Q5（国之桢干 attribute 先例 true） | 同触发器第三动作 | Q5 | 前 3 回合实时武力 = 基础+30、第 4 回合回落 |

两战法结构草图：

```jsonc
// ST_xue_jian_huang_sha（ID 见 Q6）：被动静态，奇兵间道同构
{ "name": "血溅黄砂", "type": "PASSIVE", "target": "SELF",
  "apply_states": [
    { "state_id": "silence", "target": "SELF", "duration": 99,
      "removable": false /* Q4 */ },
    { "state_id": "arena_outgoing_up", "target": "SELF", "rate": 1.2,
      "damage_type": "WEAPON", "duration": 99, "removable": false }
  ] }

// ST_xian_qu_tu_ji：指挥战前，国之桢干同构
{ "name": "先驱突击", "type": "COMMAND", "target": "SELF",
  "triggers": [ { "event": "PRE_BATTLE_SKILL", "actions": [
    { "type": "state", "state_id": "first_strike", "target": "SELF",
      "duration": 3, "removable": true /* Q5 */ },
    { "type": "state", "state_id": "combo", "target": "SELF",
      "duration": 3, "removable": true /* Q5 */ },
    { "type": "attribute", "target": "SELF", "attribute": "ATTACK",
      "mode": "flat", "amount": 30, "duration": 3, "removable": true /* Q5 */ }
  ] } ] }
```

## 3. 机制调研结论（已核实，只读）

1. **计穷 = 无法发动主动战法**：库内官方描述多处同义（如 skill_config"施加技穷2回合，使其无法发动主动战法"）；`silence` 即计穷，控制类 ONCE（不可叠加不可刷新，v4.62）——只施加一次无重施问题。
2. **自施 silence 不过刚毅/洞察**：`gang_yi_integration.py:142 _is_enemy_source` ——刚毅只拦**来源为敌军**的负面（`source.team_id != owner.team_id`）；血溅黄砂自己给自己上计穷不会被己方刚毅拦。
3. **被动静态效果先例（奇兵间道）**：`type: PASSIVE` + 顶层 `apply_states`（v4.81 起经 `pre_battle_actions.py` 闸门统一执行）；`arena_outgoing_up` 支持 `damage_type` 过滤（奇兵间道 STRATEGY 先例）；其条目 notes 原话"**duration 4：持有者第 5 回合行动开始时到期**"——"战斗前 N 回合"= duration N 的口径有先例背书。
4. **指挥战前先例（国之桢干）**：`COMMAND` + `PRE_BATTLE_SKILL` 触发器 + `attribute` flat 与 `state` 混合动作——先驱突击完全同构。
5. **first_strike / combo 均为现成功能状态**（`state` 动作直接施加，库内先例 duration 99 removable true）。
6. **战前阶段排序**：被动→阵法→兵种→指挥（口径 2026-11-24）——血溅黄砂（被动）先于先驱突击（指挥）施加，无交互（ST马超 两效果不冲突：禁主动不影响的先攻连击普攻）。
7. **special_states 零新增**；引擎零改动；两战法全部现成键。

## 4. 待确认项（一次问完，答完直接做）

| # | 问题 | 推荐缺省 |
|---|---|---|
| Q1 | 兵种适性**器械**未给 | C |
| Q2 | 星级 star 未给 | 5 |
| Q3 | 来源分组：custom 分组 5 武将/8 战法 → **6/9**（v4.83 扩组先例，需你批准；test_web_data 清单同步） | custom |
| Q4 | 血溅黄砂的"无法发动主动战法"（自施计穷）**可否被驱散/净化**：推荐 `removable: false`——否则敌方一个净化就白嫖 120% 增伤，且这是被动代价不是敌方 debuff；增伤部分同 false（奇兵间道被动先例） | 均不可驱散 |
| Q5 | 先驱突击三效果（先攻/连击/武力+30）可否被驱散：推荐 true（国之桢干 attribute 与 first_strike 库内先例均 true） | 可驱散 |
| Q6 | 血溅黄砂战法 ID 未给（先驱你给了 `ST_xian_qu_tu_ji`）：`ST_xue_jian_huang_sha`（与先驱同前缀风格）？ | ST_xue_jian_huang_sha |
| Q7 | 先驱突击是否设为 ST马超 的**默认携带**（generals.json `carried_skills`）：推荐不设（入库战法布阵自由携带，与库内正式武将一致） | 不设 |
| Q8 | 立绘：无（占位，同刘宏 v4.83） | 无 |

## 5. 实施步骤

1. **数据**：`skills.json` skill_library +2（§2 草图）；`generals.json` +1（`ST_ma_chao`：群/7/骑S盾B弓C枪S器械Q1/base/成长/inherent=血溅黄砂 ID/star Q2）；`skill_config.json` +2（description 逐字照抄、tags 8 键、来源 Q3）；`general_config.json` +1（元数据 + **完整布阵字段**——v4.83 教训：level 1 固定起点、troops/total_attributes 必带，纯元数据条目会被 test_data_files 拦）。
2. **测试** `tests/test_st_ma_chao.py`：入库形状（武将 + 两战法字段）；计穷禁主动（40% 主动探针 8 回合断言 SKILL_CAST=0 + 战报无"发动了"行）；增伤 1.2（STATE_APPLIED payload rate=1.2 & damage_type=WEAPON + 带对照探针伤害比）；先驱 3 回合（前 3 回合持有 first_strike/combo、实时武力+30，第 4 回合行动开始后消失——事件流断言）；先驱到期后血溅黄砂增伤仍在（duration 99 不受影响）；tag 词表注意（effect 只认 {伤害，控制，增益，减益}）。
3. **回归**：全量对比基线 1357/4；`validate_skills.py` 全绿 + counts（**三战 100→102、武将 61→62、config 139→141、special_states 10 不变**；Q3=custom 则分组 6/9 + test_web_data 同步）。
4. **冒烟**：ST马超（带先驱 + 一个主动战法）vs 皇马枪 40 种子——主动零发动、连击普攻伤害量级、第 4 回合连击消失；战报行抽查（"获得状态【计穷】/【先攻】/【连击】"）。
5. **收尾**（finish.md 清单）：CUSTOM_SKILLS 两镜像（若涉及被动/指挥写法引用）、CUSTOM_GENERALS 两镜像、阅读指南 v4.86 版本行 + 计数、data/README、暂未实现清单（假设区留档）、README、skill references、记忆；不提交 git。

## 6. 完成定义

- [ ] ST马超 + 两战法入库，validate + counts 全绿（102/62/10；custom 6/9 若 Q3）
- [ ] 拆解表 4 行各有断言：主动零发动、增伤 1.2 实测、先驱前 3 回合三效果与第 4 回合到期
- [ ] 全量只剩 4 个既有失败；冒烟统计与拆解表逐条对上
- [ ] Q4-Q8 口径答复留档；文档/记忆同步；不提交 git

## 7. 执行记录（2026-12-06，v4.86 落地）

### 口径回填（§4 用户 8 条答复）

器械 C / star 5 / custom（6 武将/10 战法，用户批准）/ 计穷+增伤均不可驱散 / 先驱三效果可驱散 / 血溅黄砂 ID = `ST_xue_jian_huang_sha` / 先驱不设默认携带 / 无立绘。

### 完成情况对照（§6）

- [x] 四文件入库：skills.json +2、generals.json +1（ST_ma_chao）、skill_config.json +2（tags 8 键）、general_config.json +1（完整布阵字段 level 1 固定起点）；`validate_skills.py` 全绿
- [x] counts 全绿：**三战 102 / 武将 62 / config 141 / special_states 10 / 用例 1367 / 测试文件 111**；custom 6/10（test_web_data 清单与计数同步）
- [x] 拆解表 4 行断言全过：计穷禁主动（8 回合零 ACTIVE_SKILL_CAST）、增伤 payload rate 1.2 + damage_type WEAPON、先驱前 3 回合三效果 + 第 4 回合到期、武力 +30
- [x] 全量回归：**1367（1363 通过，恰好 4 个既有失败）**；parity 金样 regen 3210 条（+100：新战法×2 阵容×50 种子）81/81
- [x] 冒烟 40 种子：桃园主动零发动 **40/40**（计穷生效）、先攻+连击首回合并施加 **40/40**、第 4 回合起到期 31/40（其余战斗提前结束）；战报逐行核对（"ST马超 发动了【血溅黄砂】/【先驱突击】"、武力 +30 显示 67.9→97.9、"状态【先攻】到期"）
- [x] 文档同步：data/README（v4.86 条目 + 计数 102/141/规模行）、README（62/102/1367）、阅读指南（v4.86 版本表行 + 计数 1367/111/458 + §9 实测注 + test_st_ma_chao 行）、暂未实现清单头部（完整实现无近似）、test_web_data、记忆；CUSTOM_SKILLS/CUSTOM_GENERALS 两镜像无需改（纯现成键组合）；git 未提交

### 执行中发现与修正

1. **金样缺新条目**：`test_unified_parity` 对新战法报错（金样无 ST_xue_jian_huang_sha 快照）——`--regen` 3210 条（+100），81/81 全绿（v4.82 同款流程）。
2. **伤害对照的 RNG 与非线性坑**：不同 inherent 组合改变 RNG 流 → 同种子伤害掷点错位（首测 1.689）；对照改为"完整血溅黄砂 vs 只保留计穷的副本"（状态施加不消耗随机数、掷点逐位一致）；且伤害公式含防御项非线性 + 兵力上限截断——attack 200 时比 1.97、800 时 2.119、2000 时 2.1649（5000 触发截断反降到 1.35）——最终 attack 2000 + delta 0.05 过。实时武力对照同理只做方向断言。
3. **冒烟断言的战前回合号**：PRE_BATTLE 事件 `round_no=0`（首版过滤 r==1 得 0/40）——改 r<=1 后 40/40。
4. **网页端数据再次漂移**：SP卢植配置带雁行阵（限弓兵）→ 冒烟阵容 A 队须全 `troop_type: BOW`；B 队带解烦卫（SPEAR）→ 全 SPEAR（v4.85 同款教训）。

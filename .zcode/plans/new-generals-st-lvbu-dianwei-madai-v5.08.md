# 新增 ST神吕布 / ST典韦 / ST马岱 + 三自带被动（v5.08）

> 2026-12-17 用户批准执行。四项口径已裁决：①典韦政治/魅力执行时抓 slgsim
> 官方值（https://sanzhan.slgsim.com/zh-hans/generals/典韦/）；②锁定敌方主将
> = 普攻+主动都锁——主动战法**只有目标选择敌军时**才锁定（单体→改打敌方
> 主将；群体→目标集合必含主将；友方/自身目标不动）；③马岱叠层**一次性结算
> 清零**；④马岱触发不含自己（actor_side ALLY）。2 处框架扩展 + 1 处引擎补丁。

## 侦查结论（现成机制）

- 嘲讽 = 内置 `taunt` 状态（目标=施加者自动成立，custom_skills.py:150 已接线，
  库内首个使用者）；洞察 = `insight` 状态；反击目标 = `TRIGGER_COUNTERPART`；
- 普攻锁定 = `redirect_normal_attack` 动作（仅 NORMAL_ATTACK_BEFORE，
  target 必须 ENEMY_COMMANDER）；
- 「仅普攻来源」= conditions `damage_source_types: ["NORMAL_ATTACK"]`
  （SourceType 枚举：NORMAL_ATTACK/ACTIVE_SKILL/ASSAULT/…）；
- 承担伤害 = 周泰 `damage_share` 状态（rate 比例，**当前不分伤害类型**）；
- 马岱三入口 = [NORMAL_ATTACK_AFTER, ACTIVE_SKILL_AFTER, ASSAULT_SKILL_AFTER]
  一条数组触发器；actor 过滤 = conditions `actor_side: ALLY`。

## 拆解表

### ST_tian_xia_wu_shuang 天下无双（PASSIVE，发动率100%）
| # | 原文 | 时机/事件 | 主体→目标 | 数值/概率 | 持续 | 写法 |
|---|---|---|---|---|---|---|
| 1 | 战斗开始后前4回合，使自身获得：嘲讽敌军全体 | PRE_BATTLE_SKILL | 自己→敌全体 | — | 4 | state taunt → FIXED_ALL_ENEMIES duration 4 |
| 2 | 武力提高45点 | 同上 | 自己 | +45 flat | 4 | attribute attack flat 45 |
| 3 | 每次普攻有30%概率锁定敌方主将，并进入洞察状态 | NORMAL_ATTACK_BEFORE（max_round 4） | 自己 | 0.3 | 洞察1 | redirect_normal_attack + insight duration 1 |
| 4 | 释放主动战法有30%概率锁定敌方主将（仅敌方位点：单体→主将/群体→必含主将），并进入洞察 | ACTIVE_SKILL_BEFORE（max_round 4） | 自己 | 0.3 | 洞察1 | **新动作 redirect_skill_targets** + insight |
| 5 | 受到普通攻击后对伤害来源反击（伤害率200%，受武力影响） | DAMAGE_RECEIVED（max_round 4） | 自己→伤害来源 | 2.0 | — | conditions {subject_side SELF, damage_source_types [NORMAL_ATTACK]} → damage WEAPON 2.0 → TRIGGER_COUNTERPART（受武力影响=只强调类型，R1） |

### ST_she_shen_wei_zhu 舍身卫主（PASSIVE）
| # | 原文 | 时机/事件 | 主体→目标 | 数值/概率 | 持续 | 写法 |
|---|---|---|---|---|---|---|
| 1 | 自身受到敌军伤害时，有60%概率对伤害来源反击（伤害率120%，受武力影响） | DAMAGE_RECEIVED | 自己→伤害来源 | 0.6 / 1.2 | 全战斗 | conditions {subject_side SELF, counterpart_side ENEMY} → damage WEAPON 1.2 → TRIGGER_COUNTERPART |
| 2 | 自身为副将时，战斗开始后前三回合，敌军对友军全体造成的兵刃伤害由自身承担 | PRE_BATTLE_SKILL | 自己→除己外友军全体 | 承担100% | 3 | conditional owner_position=副将 → iterate ALL_ALLIES → damage_share rate 1.0 duration 3 + **share_damage_types ["WEAPON"]** |

### ST_feng_ling_hu_shu 奉令护蜀（PASSIVE）
| # | 原文 | 时机/事件 | 主体→目标 | 数值/概率 | 持续 | 写法 |
|---|---|---|---|---|---|---|
| 1 | 友军全体（不含自己）发动普攻/主动/突击后 | [NORMAL_ATTACK_AFTER, ACTIVE_SKILL_AFTER, ASSAULT_SKILL_AFTER] | 友军动作→自己 | — | — | 数组触发器 chance 1.0 + actor_side ALLY |
| 2 | 自身下次普攻造成伤害提升35%（受武力影响），可叠5次，一次性结算清零 | 叠层+普攻结算 | 自己 | 0.35×(武力+95)/175，单层夹0.8 | 至消耗 | **电荷特殊状态**（出伤钩子） |
| 3 | 自身下次受到伤害降低20%（受统率影响），可叠5次，一次性结算清零 | 叠层+受击结算 | 自己 | 0.2×(统率+80)/160，单层夹0.9 | 至消耗 | 同上（受击钩子，不限伤害类型） |

## 框架/引擎改动

1. **redirect_skill_targets 新动作**：ACTIVE_SKILL_BEFORE 专用；敌单体→
   ENEMY_COMMANDER、敌群体→必含主将（随机 N 人主将占一席）、友方/自身不动。
2. **马岱电荷特殊状态**：special_states + 叠层原语 + 出伤（普攻）/受击两处
   一次性结算清零钩子（仿 v4.82 track_damage_taken 原语模式）。
3. **damage_share 类型范围**（sgs_v2 引擎小补丁）：share 参数加
   share_damage_types（缺省=全部，周泰零变化）；damage_system.py share 拾取处
   按 request.damage_type 过滤；VENDORED_ENGINE_NOTICE 登记。

## 武将数据

| uid | name | 阵营/统御 | 骑/盾/弓/枪/器 | 初始(武智统速) | 成长 | 政治/魅力(初始+成长) | 自带 |
|---|---|---|---|---|---|---|---|
| ST_shen_lv_bu | ST神吕布 | 群/8 | S/A/S/S/C | 108/28/92/100 | 3.95/0.39/2.42/2.42 | 抄 lv_bu 13+0.08 / 40+0.58 | ST_tian_xia_wu_shuang |
| ST_dian_wei | ST典韦 | 魏/6 | B/S/C/S/C | 102/33/97/35 | 2.5/0.33/2.00/0.51 | slgsim 官方值（执行时抓） | ST_she_shen_wei_zhu |
| ST_ma_dai | ST马岱 | 蜀/6 | S/B/C/A/C | 92/72/86/88 | 2.03/0.94/1.77/1.41 | 抄 ma_dai 54+0.5 / 74+0.8 | ST_feng_ling_hu_shu |

star 5；general_config 照 ST_xue_jian_huang_sha 形状（custom 组/自定义来源）。

## 验证

三测试文件 + 框架单测（redirect 三分支/share 过滤/电荷清零）；全量基线
1562 = 1558+2跳+2既有不退；parity --regen 归因；smoke 40 种子三阵容；
IAB 武将库 custom 9 将/13 法。counts：主库 120→123、总计 159→162、
武将 110→113。

## 假设（如遇矛盾再问）

洞察 duration 1；star 5；神吕布政治/魅力含成长全抄吕布；天下无双全部子效果
限前 4 回合；马岱减伤不限伤害类型。

## 执行记录（2026-12-17）

1. **典韦官方值**：curl sanzhan.slgsim.com（-L + UA 才 200）取 data-initial/growth——
   政治 29/0.1、魅力 58/0.12（校验 29+49×0.1=33.9 ✓）。
2. **框架1 redirect_skill_targets**：spec/config/executor + builder 注册
   SkillTargetPolicy 适配器 + `_resolve_and_execute` 薄包装清锁（准备第一段保留）。
   **执行中发现动作层目标选择才是实际生效点**（库内主动动作都重声明 target，
   引擎 policy 只管顶层解析）→ 加 `_apply_skill_target_lock` 包装
   `_select_action_targets`（敌单体改写、群体末位替换保 RNG、TRIGGER_*/forced
   不套）。**顺带修既有缺口：damage 动作不传 event_actor——TRIGGER_COUNTERPART
   对伤害动作恒解析为空**（旧库 4680 行反击只能写 SINGLE_RANDOM_ENEMY 的根因）。
3. **框架2 consume_on_hit**：ArenaModifierParams 新字段 + config 解析 +
   custom_skills 桥接 + on_damage_dealt 消费钩子（requirement/damage_type
   复查、still-held 守卫）；test_action_field_consumption 登记 EXTERNAL_CONSUMERS。
4. **引擎3 share_damage_types**：DamageShareStateParams 字段 + damage_system
   与 damage_partition_system（plan() 透传 damage_type）两处过滤 + VENDORED
   登记 v5.08 批。
5. **数据**：三战法（notes 记口径）+ 三武将（神吕布政治魅力抄 lv_bu 13+0.08/40+0.58、
   马岱抄 ma_dai 54+0.5/74+0.8）+ skill_config（tags 词表只用 敌军/友军/自身——
   「敌军全体」非法）+ general_config。
6. **执行中坑**：①马岱触发条件 actor_side ALLY 不触发——**观察他人事件必须显式
   subject_side**（主体缺省只对拥有者成立），改 subject_side ALLY（同队不含自己）；
   ②引擎主动与普攻同轮发生（放主动仍普攻）——「战法伤害不消耗」断言改为
   「每个移除事件前最近一笔伤害必须是普攻」；③split 工具 os.replace 被 8300
   服务器瞬态读锁拒（mv 能过）→ 工具逻辑重生成 + 两步替换；**幂等契约 =
   general_data 顶层次序跟 general_config 序**（工具从 legacy 重建时 config 序）；
   ④服务器写了 ST 空壳 general_data 条目 → 按 ST_ma_chao 模板补默认形状；
   ⑤「天下无双」与官方吕布自带同名（不同 id）——同队被同名唯一拒绝，测试/冒烟
   阵容避开；⑥御值上限 20（神吕布 8+马岱 6+? 需配 ≤6）与藤甲兵全队盾兵约束。
7. **验证**：三测试文件 24 用例；全量 `Ran 1623` = 1619+2跳+2既有（另一 AI
   同日 +37 用例队伍滚动/兵力编辑，基线 1599→1623 含其 24+37）；parity --regen
   3310 条；smoke 40×3；8300 实库 113/162/custom 9/13；counts 全绿（顺带修
   data/README 与根 README 陈年 66 武将滞后→113）。

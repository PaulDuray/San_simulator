# v5.24：战报描述修复（归因 / 行序 / 刷新行 / 逐条增减伤行 / 简版治疗倒挂）（已实施，2026-12-20）

日期：2026-12-20。用户四类需求的第 3 类（战报描述）。种子 549977406，阵容见文末。
四项待确认已全部裁决（见 §三 末「待确认项汇总」+ 裁决③设计）：简版刷新行显示 / 治疗聚合键扩 skill 保序混排 / **攻方最终池逐条真实值 + 增减伤存储器（用户方案）** / 当敌制决无需改数据。
复现产物：`battle_arena/repro_549977406.txt`（近似阵容——拓版战法用母本 id 替代：拓·机鉴先识→ji_jian_xian_shi、拓·当敌制决→st_dang_di_zhi_jue、拓·勇挚刚毅→st_yong_zhi_gang_yi、拓·垒实迎击→st_lei_shi_ying_ji）。

## 一、逐句拆解表

| # | 现象（用户原文摘录） | 位置 | 根因方向 | 计划动作 |
|---|---|---|---|---|
| 1 | 「极个别情况下典韦通过舍身卫主对敌方造成伤害时战报行会直接显示 ST典韦对xxx造成xxx点兵力伤害，丢失了关于舍身卫主的描述」 | 简版块内（详版正常） | 反击伤害事件的 source_skill 丢失或简版聚合分组键缺 skill | 修复归因链路 |
| 2 | 「当敌制诀给敌方施加受到伤害增加时，如果敌方已有来自当敌制诀的受到伤害增加状态，那么只会在详细状态下显示 xx的受到伤害增加状态被刷新（y层），丢失了关于当地制诀的描述」 | 详版刷新行（简版同查） | 刷新行（STATE_REFRESHED）不带来源前缀 | 刷新行补「由于A的【XX】的作用」前缀 |
| 3 | 「将当敌制诀的受到伤害增加改为 accumulate」 | st_dang_di_zhi_jue 数据 | 当前 stack_mode 待调研确认 | 改 accumulate（含拓版同步口径） |
| 4 | 「看看刷新型状态还有没有存在类似的描述丢失问题（详/简都要查）」 | 全库 refresh 型状态 | 同 #2 | 普遍修复 + 盘点清单 |
| 5 | 「目前警戒的消耗在伤害行之前，修改为警戒行紧跟在伤害行之后」 | 警戒（机鉴先识 uses）消耗行 | 事件顺序 | 消耗行时点后移 |
| 6 | 「在伤害行后增加关于最终受到伤害增加/降低类状态的描述……只要这个伤害受到了最终增减伤的作用，就一条条列出来：『由于a的XXXX的作用，a受到的伤害降低xx.xx%（真实降低数值）』『a的【警戒】消耗一层（剩余y层）』『由于b的XXXX的作用，b造成伤害增加（降低）xx.xx%』，顺序与伤害计算时作用顺序一样」 | 详+简伤害行后 | 需伤害管线逐乘区埋点 | 新增逐条增减伤行（大项） |
| 7 | 「简状态下治疗行出现在伤害行之前……马超发动摧锋断刃后，先出现刘备仁德载世和皇甫嵩草船借箭治疗行（治疗行缺失了仁德载世和草船借箭的描述）才出现马超和典韦的造成伤害行，因果倒挂」 | 简版战法块内行序 | 简版聚合排序 | 治疗行排到伤害行后 + 治疗行补归因 |

## 二、复现证据（种子 549977406，近似阵容）

- 0 点伤害大量出现：`SP马超 的【摧锋断刃】对 ST典韦 造成 0 点兵力伤害`（与用户截图一致）
- 刷新行无来源（66 行）：`ST典韦 的状态【受到伤害降低】被刷新（2 层）`
- 简版块内无归因伤害行：`ST典韦 对 SP马超 造成 2264 点兵力伤害`（用户截图）
- 简版治疗倒挂：摧锋断刃块内 3 行 `刘备 为 ST典韦 回复 712 兵力`（无归因）先于伤害行（用户截图）
- 警戒消耗行在伤害行前：`ST典韦 的【警戒】消耗 1 层（剩余 2 层）` → `SP马超 对 ST典韦 发动普通攻击，造成 632 点兵力伤害`（用户截图；近似复现中机鉴先识未发动，需按用户战报核对）

## 三、实现方案（战报链路调研已完成）

### 因果链（调研定位，文件:行号）

| # | 现象 | 根因（已定位） |
|---|---|---|
| 1 | 简版反击丢舍身卫主归因 | 引擎侧归因完整（`action_executor.py:1077` → `damage_resolution_system.py:345-349` payload 带 source_skill_id；详版 `report.py:632-690` 正常显示）。丢失在简版：`report_simple.py:203-207` `add_damage` 只存 (actor, target, amount) 丢 skill；flush 伤害行（303-308）无战法段；且 DAMAGE_RECEIVED 触发无「发动了【…】」块头（`skill_trigger_system.py:57-68` ACTIVATION_NOTE_EVENTS 不含它），反击行静默落入攻击方（如摧锋断刃）的块内 |
| 2 | 刷新行无来源 | 两个 STATE_REFRESHED 发布点 payload 形状不同：`state_lifecycle_system.py:660-693`（commit_application_transaction）带裸 `source_skill_id`（有前缀）；`state_lifecycle_system.py:1712-1758`（`refresh()` API——被 stage10 持久状态重施加 / damage_received_reaction / pre_attack_reaction 调用）只发 `old/new_source_skill_id`。而 `_state_source_prefix`（`report.py:453-472`）只读 `source_skill_id`（对比 `_source_text` line 189 同时读 new_ 前缀）→ 裸行 |
| 5 | 警戒消耗行在伤害前 | 纯事件顺序：警戒在 `damage_system.calculate` 最终减伤阶段同步消耗（`damage_system.py:760-803` → `stage11_state_runtime.py:590-604` consume_alert_use → `_publish_consumed` 229-247），DAMAGE_DEALT 在结算后才发布（`damage_resolution_system.py:380-398`）；EventBus 按 publish 保序（`events.py:94-114`），两个渲染器都按 sequence 输出。简版里 STATE_USE_CONSUMED 还走兜底分支（`report_simple.py:749-751`）先 flush 截断当前块 |
| 7a | 简版治疗在伤害前 | `_Block.flush` 固定分段：治疗+flat → percent → 状态组 → 技能伤害 → extra（`report_simple.py:217-313`），聚合期间不保留到达序 |
| 7b | 简版治疗丢归因 | `add_heal`（`report_simple.py:171-175`）只存 (actor, target, amount) 丢 payload/source_skill_id；flush 治疗行文案（231-237）无战法段；仅 transfer_skill_id 有 v4.90 保真特例（674-693） |

### 修复设计（初稿，待伤害管线调研补 #6 埋点）

1. **简版伤害行带归因**（#1）：`add_damage` 增加 skill 维度——伤害累加键改为 (actor, target, source_skill_id)；flush 伤害行有 skill 时输出「A 的【XX】对 B 造成 N 点兵力伤害」；无 skill 保持现句式。跨战法反击行（skill ≠ 块主战法）两种方案：a) 直接以带归因行落在当前块内（保持块结构，行内自证来源）；b) flush 当前块再开反击者新块。**拟选 a**（简版块语义=「动作块」，行内归因已足够，不破坏现有块聚合测试）。
2. **刷新行补来源**（#2/#4）：统一 refresh() 路径 payload——在 `state_lifecycle_system.py:1712-1758` 发布时补裸 `source_skill_id`（取 new_source_skill_id 同值），`_state_source_prefix` 同时读 `new_source_skill_id` 兜底；详版刷新行恢复「由于A的【XX】的作用，B 的状态【YY】被刷新（N层）」。简版：STATE_REFRESHED 现被隐藏（`report_simple.py:344-352`）——按用户「详/简都要查」：简版是否也显示刷新行？**待确认项①**（拟：简版继续隐藏但入块状态组计数不受影响；或简版也显示带归因刷新行）。
3. **当敌制决改 accumulate**（#3）：**调研确认现状已是 accumulate**（skills.json st_dang_di_zhi_jue `"stack_mode": "accumulate"` 约 9001 行，无上限、duration 99）——用户看到的「被刷新（y 层）」正是 accumulate 叠层的既有文案（report.py:781 + `_remaining_layers_text` 428-438），**真正缺陷只是刷新行来源前缀丢失（#2 修复即覆盖）**，数据无需改。拓版（tuo_st_dang_di_zhi_jue）由 `derive_tuo_entry` 全树复制保留 stack_mode，执行时以测试验证。汇报时向用户澄清此点。库内真 refresh 型「受到伤害增加」：傲睨王侯（0.15 duration 2）、锋矢阵（0.2 duration 99）、水淹七军（0.2 duration 1）——刷新行来源修复后它们同样受益。
4. **警戒消耗行 + 逐条最终增减伤行**（#5/#6 统一为「伤害后缀行」机制）：
   - 数据基础（调研确认可用）：`AppliedDamageModifier`（damage_modifiers.py:193-200）已带 contribution（owner/applied_by/source_skill_id/source_state_id/instance_id）+ `input_damage/output_damage`；`DamageResult.pipeline_trace`（damage_system.py:205、组装 719-735）已含 `modifier_result.applied_modifiers`，能按顺序区分 CRITICAL/OUTGOING/INCOMING + FINAL 两段——**框架目前零消费**，正好接手。
   - **最终池防方逐条已有真实前后值**（damage_modifier_system.py:651-684 `before → value_now()`，顺序=applied_incoming 排序 633）→ 受方行「由于a的【XX】的作用，a受到的伤害降低xx.xx%（真实降低数值）」取 input→output 相对降幅；**警戒本身是 FINAL_INCOMING_REDUCTION 条目**（damage_system.py:760-803，include_if=伤害≥threshold、每次最多 1 层）→ 其行自然在此序列中，后跟消耗行。
   - **最终池攻方是加总**（627-629，无逐条真实贡献）→ 攻方行「由于b的【XX】的作用，b造成伤害增加（降低）xx.xx%」显示**声明幅度**（条目 operand 相对值）——用户例句恰只在受方提「真实降低数值」，此解读自洽（待确认项③）。
   - **发布方式**：不在引擎 `resolve_final` 循环内发事件（会排到伤害行前，同警戒现状）；改为 `damage_resolution_system.py:380-398/525-543` 发布 DAMAGE_DEALT 时把 `applied_modifiers`（最终池段+警戒消耗标志）序列化进 payload，或框架 `_execute_damage`（action_executor.py:1068-1093）在 DAMAGE_DEALT 后发合成事件（sequence 更晚→行天然在伤害行后）。**警戒 STATE_USE_CONSUMED 从 calculate 内同步发布（stage11_state_runtime.py:229-247）改为延迟到伤害事件后**（或并入合成事件），同时消掉「简版兜底 flush 截断块」问题（report_simple.py:749-751）。
   - 详版渲染：`format_event` DAMAGE_DEALT 分支（report.py:632-690）返回多行（先例 STATE_REMOVED 803 `"\n".join`）；简版：后缀行走 extra_lines 保序。
   - 范围：**仅最终池**（用户原话「最终受到伤害增加/降低类状态」「最终增减伤」）——普通池（arena_incoming_up/down、outgoing_up/down）不逐条列（其施加行已由状态行覆盖）。
5. **简版治疗行序 + 归因**（#7）：flush 分段顺序改为按**首个事件到达序**输出（治疗/伤害统一保序队列，或最小改动：把技能伤害段与治疗段合成按到达序的混合队列）；治疗行补归因——`add_heal` 保留 source_skill_id，flush 行输出「由于A的【XX】的作用，A 为 B 回复 N 兵力」（无来源保持现句式）。**待确认项②**：治疗聚合（同 (actor,target) 合并总量）与保序的取舍——同块内同来源同目标仍合并、不同来源分行？拟：聚合键扩为 (actor, target, skill)，行内带【XX】，顺序按组内首事件序。

### 待确认项汇总（2026-12-20 用户已全部裁决）

① **简版刷新行**：✅ **确认显示**——详/简一致，刷新行带「由于A的【XX】的作用」前缀（去掉 report_simple.py:344-352 对 STATE_REFRESHED 的隐藏）。
② **简版治疗聚合与保序**：按拟案执行——聚合键扩为 (actor, target, skill)，行内带【XX】，治疗/伤害按组内首事件到达序混排（因果顺序：受击触发的治疗跟在其伤害行后）。
③ **增减伤行口径**：✅ 用户方案（见下方「攻方最终池逐条真实值 + 增减伤存储器」）——攻方不采用「声明幅度」，与受方同为真实值。
④ **当敌制决已是 accumulate**：无需改数据，刷新行来源修复即解决；拓版 derive 保真以测试验证。

### 裁决③设计：攻方最终池逐条真实值 + 增减伤临时存储器（用户 2026-12-20 方案）

用户原话口径：「攻方的最终造成伤害提高和降低也是需要计算得出真实值后再代入计算公式中」——**攻方最终池从加总改为逐条应用**（与防方 2026-11-24 逐条口径对称）：

1. **逐条化**（damage_modifier_system.py `resolve_final` 627-629）：`outgoing_factor = max(0, 1+Σ增−Σ减)` 改为攻方条目同防方排序后逐条应用（`factor ∏= (1±|operand−1|)`），每条记录 `before → after` 真实前后值。**数值行为有意变化**：多条同号时逐条乘 > 加总（如 +30%+20%：1.56 vs 1.5）——视为用户裁决的口径修正，全量基线对比逐一归因，变化清单留档。
2. **增减伤临时存储器**（用户提议机制）：每次伤害计算时，把各条最终增减伤的 {数值、来源战法/状态、来源武将、input→output} 存入 per-伤害记录——落地即 `DamageResult.pipeline_trace.modifier_result.applied_modifiers`（天然随每次 calculate 新建、随 DAMAGE_DEALT 事件消费，等效于「输出完毕即清理」；无需跨伤害手动清空）。「是否已描述标签（初始 false→输出置 true→全 true 清理）」等效为**同一伤害事件的描述行只渲染一次**（渲染时按 payload 消费，天然单次）——如实现中发现需要跨事件防重（如群攻/转移递归），再按用户原案加显式标签位。
3. **描述行读取**：详/简渲染 DAMAGE_DEALT 时读存储器，按作用顺序逐条输出——受方「由于a的【XX】的作用，a受到的伤害降低xx.xx%（真实降低数值）」、攻方「由于b的【XX】的作用，b造成伤害增加（降低）xx.xx%」（xx.xx% = 该条 input→output 真实相对值）；警戒条目行后跟「a的【警戒】消耗一层（剩余y层）」。
4. 与 v5.25 的耦合：攻方最终池逐条化后，v5.25 的攻方 clamp 点从「加总 factor」移到「逐条 ∏ 合计」——v5.25 在 v5.24 之后执行，届时在逐条结果上 clamp ≥0.1。

### 关键锚点速查

- 详版行分发：`report.py:597-893`（伤害 632-695 / 治疗 719-754 / 施加 756-769 / 消耗 771-777 / 刷新 779-788）
- 前缀/来源：`_state_source_prefix` 453-472（只读 source_skill_id）/ `_source_text` 175-199（读 new_）/ `_skill_carrier_id` 158-172
- 简版：`_Block` 150-213、flush 217-313、主循环 360-760（治疗入块 674-693、伤害入块 732-747、兜底 749-751）、`_HIDDEN_EVENTS` 344-352
- 引擎：STATE_REFRESHED 两发布点 660-693 / 1712-1758；警戒消耗 `damage_system.py:760-803` + `stage11_state_runtime.py:229-247, 590-604`；DAMAGE_DEALT 发布 `damage_resolution_system.py:285/381/526` + provenance 345-349
- 测试：`test_report_simple.py`（BlockAggregate/StateSourcePrefix/TransferHealAttribution/LineMerge）、`test_report_details.py`（CuiFengDuanRen 343 含 STATE_REFRESHED 断言 425-450、recovery_shows_source_skill 586、layer_states 613、accumulate_refresh_wording 617）、`test_report_wording.py`、`test_st_dian_wei.py`、`test_flow_v514_escort.py`、`test_guard_redirect.py`

## 四、测试与验收

- 复现对照：种子 549977406 + 相同阵容，改动前后战报 diff——刷新行带来源、警戒行在伤害后、逐条增减伤行出现且顺序正确、简版治疗行在伤害后且带归因、简版舍身卫主反击行带归因。
- 单测：每项修复 ≥1 用例（详/简两渲染器）。
- 全量回归 + 冒烟。

## 五、用户阵容（截图转录）

- A 队「同样能 · 胜×3」：SP马超（枪·主将，威武并昭 + 当锋摧决 + 摧锋断刃）、许攸（枪·副将，傲睨王侯 + 临危救主 + 拓·垒实迎击）、SP皇甫嵩（枪·副将，扶危定倾 + 不战而谋 + 草船借箭）
- B 队「阵营兵盛」：刘备（主将，梦·仁德载世 + 草船借箭 + 戮力同心）、ST卫瓘（盾·副将，持节镇西 + 刮骨疗毒 + 拓·机鉴先识）、ST典韦（盾·副将，舍身卫主 + 拓·当敌制决 + 拓·勇挚刚毅）
- 注：拓版战法数值与本机不同（用户本机 tuo_skills.json 为本地数据），验收以行为/句式为准；最终对照以用户重跑同种子为准（编号 549977406）。

## 七、执行记录（2026-12-20 已实施）

- **①刷新行来源**：引擎 `state_lifecycle_system.refresh()` payload 补裸 `source_id`/`source_skill_id`；渲染器 `_state_source_prefix` 兜底读 `new_source_skill_id`/`new_source_id`（旧存档兼容）；简版取消隐藏 STATE_REFRESHED。验证：复现种子 66 条刷新行全部带来源。
- **②简版归因与行序**：`_Block` 聚合键扩 skill（伤害/治疗键三元组 + combat_order 保序流）；伤害行「A 的【XX】对 B 造成 N 点」、治疗行「由于A的【XX】的作用，A 为 B 回复 N 兵力」；同目标 flat 属性仍与治疗行「且」连接（旧规则保留）；普攻合并分支同样追加快捷后缀行。验证：舍身卫主反击行带归因、裸技能伤害行清零、治疗行带归因且在伤害行后。
- **③攻方最终池逐条化（用户存储器方案）**：`resolve_final` 攻方条目按（类型档位→施加先后→收集序）逐条 ∏ 应用，每条 AppliedDamageModifier 带真实 before/after；删除首循环占位 append。有意变化：多条同号时乘 ≠ 加总（1.3×1.2=1.56 vs 1.5），`test_final_contributions_use_absolute_magnitude` 期望值更新（150→156 / 110→104）。
- **④逐条增减伤行 + 警戒行后移**：
  - `damage_resolution_system._final_modifiers_payload(context, damage)` 把最终池条目（真实前后值、来源 skill/state/owner）序列化进两处 DAMAGE_DEALT payload（`final_modifiers` 键）；警戒消耗详情（owner/skill/consumed/remaining——从 `damage.alert_consumed_instance_id` 查实例，0 层耗尽退回只报消耗）挂进警戒条目 `alert_consumed`。
  - 渲染：详版 DAMAGE_DEALT 分支拼 `_final_modifier_lines`（受方行主语=event.target、攻方行主语=event.actor、来源前缀用条目 owner；句式按用户逐字模板）；简版块内伤害与普攻合并行同样携带。警戒行「a的【警戒】消耗1层（剩余y层）」/耗尽「消耗1层并失去」紧跟其增减伤行；详版 STATE_USE_CONSUMED 分支对 vigilance 返回 None（防重复），其余 uses 状态（抵御）照旧。
  - 验证（种子 549977406 + 雁行阵/机鉴先识阵容）：伤害行→「由于SP荀彧的【机鉴先识】的作用，ST典韦受到的伤害降低22.24%（真实降低数值）」→「ST典韦的【警戒】消耗1层（剩余1层）」三行相邻，详/简一致。
- **测试**：`tests/test_report_v524.py` +7（刷新前缀详/简、简版反击归因、治疗归因+因果序、受方后缀行详/简、警戒相邻多种子、简版刷新显示）；既有 3 处适配（damage_formula 期望值、web_data tuo 组容忍、report_details 警戒句式）。全量 **Ran 1867 OK**（1860+7）。
- **坑**：BattleContext 是 slots dataclass 不能挂动态属性（延迟发布方案放弃，改 payload 派生）；合成阵容携带键是 `carried_skill_uids`（`carried_skills` 被静默忽略）、机鉴先识自带者是 SP荀彧、雁行阵限弓兵。

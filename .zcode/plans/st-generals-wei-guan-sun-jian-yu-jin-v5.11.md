# v5.11：ST卫瓘/ST孙坚/ST于禁 + 持节镇西/勇挚刚毅/当敌制决 + BEFORE 伤害前双事件

> 2026-12-18 用户四项口径裁决后批准执行。

## 口径（用户裁决全文）

1. 持节镇西三段加成**各受对应属性影响**（武力段受武、智力段受智、统率段受统）；
   校准按「全对应属性加点」。
2. **a/b 校准基准 = (加点后面板值 × 1.2 + 20) × 1.1**（×1.1 与 +20 为未来
   建筑加成预留——当前无建筑时实战值低于校准点，属预期）。
3. 三个锚点（基础/翻倍/三倍）不共线（加点差 50 与 70）→ **保翻倍+三倍两点，
   同时写 floor 保底基础值**（22 点 / 5% / 8%）。
4. 「造成伤害前/受到伤害前」**含持续伤害**（dot tick 也触发）。

## 武将数据

| 将 | id | 阵营 | cost | 适性 | 武/智/统/速 base+growth | 政/魅 |
|---|---|---|---|---|---|---|
| ST卫瓘 | st_wei_guan | **晋（新）** | 6 | 骑C盾S弓B枪A器A | 88/1.62、85/1.57、84/1.55、52/0.78 | 自定 84/1.35、68/1.00 |
| ST孙坚 | st_sun_jian | 汉 | 7 | 骑A盾S弓B枪S器A | 84/2.07、62/0.85、83/2.18、56/1.18 | 自定 72/1.10、90/1.42 |
| ST于禁 | st_yu_jin | 魏 | 6 | 骑C盾S弓C枪A器A | 85/2.00、62/0.8、90/2.10、43/0.58 | curl slgsim 抓（50级政≈91.37/魅≈37.2 参照） |

## a/b 解算公式

- 面板 = base + growth×49 + 加点（round 1 位；配置1=+50、配置2=+120）。
- 校准值 cal = (面板 × 1.2 + 20) × 1.1；**b = cal2 − cal1 = 92.4（恒定）**；
  **a = 184.8 − cal1**；c = 1。
- 预期 a：卫瓘武 −124.17 / 智 −116.91 / 统 −114.27；孙坚武 −147.93 /
  统 −153.74；于禁统 −157.83（执行时脚本按项目 round 精算为准）。
- floor：22 / 0.05 / 0.08。

## 改动

### 引擎/框架（VENDORED v5.11 批）
- `damage_system.py`：calculate() 命中判定后、公式解析（约 574 行）前派发
  **BEFORE_DAMAGE_DEALT**（subject=攻击者，trigger_target=攻击者）与
  **BEFORE_DAMAGE_RECEIVED**（subject=受击者，trigger_target=受击者）；
  payload 含 damage_type/source_type/source_skill_id；dot 真实结算路径
  同样派发（攻侧 buff 不改当次 dot 数值——来源冻结；防侧实时生效）；
  纯预演不派发。无订阅者零 RNG。
- `skill_trigger_system.py` 双事件适配（条件口径同 DAMAGE_DEALT/RECEIVED）；
  `config.py` _TRIGGER_EVENTS + 文档。
- attribute 动作 amount_scaling/amount_floor 键确认（缺则补）；
  runtime_received_recovery_bonus 的 rate_floor 验证（缺则冻结点后夹小补）。

### 战法
- **st_chi_jie_zhen_xi 持节镇西**（COMMAND）：三触发器
  BEFORE_DAMAGE_DEALT [WEAPON]/[STRATEGY] + BEFORE_DAMAGE_RECEIVED，
  conditions subject_side ALLY → attribute TRIGGER_TARGET flat 22 ×
  scaling{对应属性 a/b} floor 22，duration 1 + instance + max_stacks 4。
- **st_yong_zhi_gang_yi 勇挚刚毅**（PASSIVE）：受兵刃 60% 单体反击 1.0；
  受谋略 40% 打 CHOOSE_N_RANDOM_ENEMY 2 兵刃 0.8；受超 10% 最大兵力伤害
  → outgoing_up 0.05(WEAPON, ATTACK scaling, floor) accumulate max 4 +
  received_recovery_bonus 0.05(DEFENSE scaling, floor) instance max 4，均 99。
- **st_dang_di_zhi_jue 当敌制决**（COMMAND）：战前 incoming_down 0.5/99；
  受击 → TRIGGER_COUNTERPART incoming_up 0.08(DEFENSE scaling, floor)
  accumulate 无上限 99 removable true。

### 数据/测试/文档
- generals.json + general_config.json（custom 组簇 st_ma_dai 后）+
  skill_config.json（tags 词表合规）+ styles.css 晋配色行 + split 规范化。
- test_st_wei_guan / test_st_sun_jian / test_st_yu_jin 三新文件；
  test_web_data (12,18)；test_data_files 新将断言。
- 全量（基线 1662）+ parity 零变化 + smoke 40 种子 + counts
  （README 113→116 将、125→128 法）。
- VENDORED v5.11 批 / cheatsheet 新事件 / CUSTOM_SKILLS.md / 阅读指南
  v5.11 行 / AI协作日志 / 本记录 / 记忆；commit + push。

## 边界

- 护卫递归重定向按新伤害再触发 BEFORE（语义=新事件）。
- 校准含建筑预留——当前实战值低于 44/66 等校准点（用户预期）。
- attribute 叠层 instance+duration 1 组合行为测试验证。
- 「敌军群体」= 2 人（三战口径默认，批准稿口径）。

## 执行记录

**2026-12-18 执行完毕，全量 `Ran 1684` 全绿（1682 通过 + 2 跳过）。**

1. **引擎（VENDORED 第 v5.11 批）**：`events.py` 加 `BEFORE_DAMAGE`；`damage_system.calculate()` 命中判定后、公式解析前派发（payload：damage_type/source_type/source_skill_id/source_state_id/is_periodic=False）；snapshot_only=True 不派发；`_calculate_frozen_application` 开头同款派发（is_periodic=True）。无订阅者零 RNG——parity+lowering 94 用例零变化证实。
2. **框架**：`skill_trigger_system.on_damage_before` 拆派 `BEFORE_DAMAGE_DEALT`（subject=攻击者、trigger_target=攻击者）+ `BEFORE_DAMAGE_RECEIVED`（subject=受击者、trigger_target=受击者）；target_side 兼作过滤事件集合加双事件；`builder.py` 订阅；`config.py` `_TRIGGER_EVENTS` 加双事件。amount 通道 scaling/cap/floor 键已存在零改动。
3. **a/b 精算**（b=92.4）：卫瓘武 a=−124.168（面板1 217.4 / cal1 308.968）、智 −116.908（211.9）、统 −114.268（209.9）；孙坚武 −147.928（235.4 / 332.728）、统 −153.736（239.8 / 338.536）；于禁统 −157.828（242.9 / 342.628）。
4. **数据**：三将入库（generals 72 条 + general_config custom 组 + 晋阵营 CSS `[data-faction^="晋"]`）；general_data 兜底按 st_dian_wei 模板补形状（split 空条目会挂 test_general_attributes）；三战法入库（skills 128 条 + skill_config 167 条）；孙坚政 72/1.10、魅 90/1.42 自定；于禁政 57/0.7、魅 53/0.4（slgsim curl data-initial/data-growth，校验 57+0.7×49=91.3 ✓）。
5. **战法落地口径**：持节镇西三触发器（BEFORE_DAMAGE_DEALT [WEAPON]→attack 22 / [STRATEGY]→intelligence 22 / BEFORE_DAMAGE_RECEIVED→defense 22，均 scaling+floor 22 + instance + max_stacks 4 + duration 1）；勇挚刚毅三触发器（60% 单体反击 / 40% group CHOOSE_N_RANDOM_ENEMY [2,2] 包 damage 0.8 / damage_max_troops_ratio_above 0.10 双增益 accumulate+instance 各 max 4 duration 99）；当敌制决两触发器（战前 arena_incoming_down 0.5 duration 99 / 受击 arena_incoming_up 0.08 TRIGGER_COUNTERPART accumulate 无上限 duration 99 removable）。
6. **执行中发现并校准**：①duration 1 的过期时点=**下回合推进时**（覆盖当回合全程，非回合结束立即清）——notes 第 5 条与测试断言按引擎实际语义改写；②「敌军群体」group 包裹 damage（CHOOSE_N_RANDOM_ENEMY 须 group 动作）；③runtime_received_recovery_bonus 同源叠层用 stack_mode instance。
7. **测试**：+22 用例三文件——test_st_wei_guan（9）、test_st_sun_jian（7：T2 群体反击用敌方自缴械隔离 T1、T3 阈值 1000 需敌攻 600+）、test_st_yu_jin（6：运行时首层 16%=cal1 校准点、6 回合叠层超 4 证无上限）；test_web_data (9,15)→(12,18) + custom 清单 +3 将 +3 法。
8. **验证**：全量 1684 全绿；parity+lowering 94 用例零变化；smoke 40 种子三将同队 0 崩溃；counts 根 README 113→116 将 / 125→128 法 / 9→12 名 custom、data/README 同步（含 66→72 修正）。
9. **文档**：VENDORED v5.11 批、cheatsheet（事件表双行 + v5.11 注记含校准基准公式）、CUSTOM_SKILLS 事件表、阅读指南 §9 实测行 + 版本表 v5.11 行 + 测试文件数 143→146、AI协作日志、本记录、记忆 v511。


# 舍身卫主改版：damage_share → 护卫状态（伤害目标转移）（v5.09）

> 2026-12-17 用户三轮裁决后批准执行。v5.08 的 damage_share 承担在结算序列里
> 是最终减伤条目、受「最终减伤最高 90%」约束（友军仍吃到 10%）——改为
> 「护卫」状态：伤害目标**转移**给护卫来源（典韦）。

## 口径（三轮裁决全文）

1. **防御判定顺序（同一目标）＝规避 → 护卫 → 抵御**：先掷目标规避，规避
   成功则无伤害事件（护卫不参与、不消耗）；规避失效则到护卫——护卫有效
   （类型在范围、护卫者可用）即转移目标，护卫无效（类型不符/护卫者阵亡等）
   才轮到原目标抵御。
2. **转移视作一次新的伤害事件**：对典韦重新走完整防御判定（典韦的规避→
   抵御）与结算（增减伤/警戒/属性全按典韦）。
3. **转移不是规避**：必中只压制规避/抵御，对护卫转移本身无效。
4. 嘲讽/锁定/随机选目标只决定原定目标，不影响随后的转移（ST神吕布 30%
   锁定主将照样被转移）。
5. 转移范围＝**所有兵刃类型伤害**（含兵刃型持续伤害；谋略照常打友军）；
   **全部伤害源**（普攻/战法动作/反击/群攻派生/铁索反馈）；一次伤害只
   转移一次（单跳）。
6. **护卫≠援护**：援护（guard）维持现状（目标解析层、仅普攻）；护卫是
   新状态、`redirect_damage_types` 可配置（方便后续扩展）；可驱散。
7. 「相当于规避」只是描述被护卫者的观感——不是机制等同。

## 管线事实（已核实）

- `Stage11StateRuntime.resolve_hit`（sure_hit 读 source；规避→抵御按 target）
  在 `DamageSystem.calculate()` 内部调用（damage_system.py:438）；
- `calculate()` 是所有伤害路径必经点（战法动作/dot 基座/coordinator/
  legacy resolve）；
- 注入先例 `set_damage_rate_bonus_resolver`（v4.79）；
- v5.08 的 `share_damage_types` 引擎键唯一使用者即本次被替换的典韦条目
  ——一并移除（引擎回归干净，git 历史留档）。

## 改动

### 引擎（vendored v5.09 批；顺带撤销 v5.08 批）
- `stage11_state_runtime.py`：`resolve_hit(..., *, phase="full"|"evasion"|
  "no_evasion"="full")`——`evasion` 只做 sure_hit+规避；`no_evasion` 跳过
  规避（抵御照常）；`full` 维持现行为（cleave_derived 等其余调用方零变化）。
- `damage_system.py`：`set_damage_target_redirector(fn)` + `calculate()`
  命中块两段编排：①`resolve_hit(phase="evasion", 原目标)`；②规避失效 →
  咨询重定向器：护卫有效 → `replace(request, target_id=典韦)` →
  `resolve_hit(phase="full", 典韦)`；护卫无效 → `resolve_hit(phase=
  "no_evasion", 原目标)`。无护卫时两段合计与现状 RNG 逐位一致。
- 移除 share_damage_types：damage_system / damage_partition_system 过滤、
  `DamageShareStateParams` 字段、config 键、custom_skills 桥接、
  test_action_field_consumption 登记；VENDORED v5.08 批条目改写 + v5.09 批。

### 框架
- `damage_rules.py`：`EscortStateParams`（protector 哨兵 `"__applier__"`→
  source_id 镜像 guard；`redirect_damage_types: tuple | None`，None=全部）+
  注册 `escort`（report.py 名「护卫」）+ `make_escort_damage_redirector(
  systems)`：目标持有生效 escort 且类型在范围 → 返回 protector；protector
  阵亡/==攻击者 → 无效。builder.py 注入。
- `config.py` + `custom_skills.py`：state 动作新键 `redirect_damage_types`
  （仅 escort，WEAPON/STRATEGY 数组）。
- 战报行天然显示「敌方 → 典韦」；如代价小加转移备注行，否则省略并记录。

### 数据：舍身卫主（60% 反击触发器不动）
PRE_BATTLE_SKILL + `owner_position: NOT_COMMANDER` → iterate ALL_ALLIES
施加 `escort` duration 3 removable true `redirect_damage_types: ["WEAPON"]`；
notes 重写。

## 验证

1. test_st_dian_wei 重写承担段：兵刃伤害（战法/普攻）打主将 → 主将零伤害
   事件、典韦掉血；谋略照常；兵刃 dot 转移；主将典韦不施加；结算按典韦
   （增减伤对照）；反击不变；shape 改 escort。
2. 防御顺序：主将规避探针（成功局无事件护卫不触发/失败局转移）；
   典韦规避探针（转移后再掷）；主将抵御+谋略（护卫无效路径抵御照常）。
3. 必中无效：sure_hit 攻击者 + 被护卫主将 → 转移照常、伤害落典韦。
4. 嘲讽/锁定联动：天下无双阵容（嘲讽+30% 锁定主将 vs 典韦护卫队）；
   chance 1.0 redirect 探针锁定被护卫主将 → 伤害仍落典韦。
5. 框架单测（类型范围/protector 阵亡/protector=攻击者）；consumption 换登记。
6. 全量 1623 基线不退（周泰必须不退）；parity 金样 diff 为空（不 regen）。
7. smoke 40 种子典韦阵容；counts 复核同步。

## 边界

- 单跳：典韦身上的护卫不再链式转移；
- 规避成功 → 护卫不触发不消耗；护卫转移路径上原目标抵御不被消耗；
- AOE 逐笔转移（典韦可能同轮吃多段）；混乱等友军来源兵刃伤害同样转移；
- 援护（guard）语义不变：同持时普攻先被援护在目标解析层转移。

## 执行记录（2026-12-17，全部完成）

### 引擎（VENDORED v5.09 批）
- `stage11_state_runtime.py`：`resolve_hit` 加 `phase="full"|"evasion"|"no_evasion"`
  形参（evasion 只掷规避后返回未阻止；no_evasion 跳规避抵御照常；full 原样）。
- `damage_system.py`：`set_damage_target_redirector` 注入点 + `calculate()`
  命中块两段编排 + `_escort_consumed` 递归单跳；已回退 v5.08 的
  `_local_target_side_entries` 类型过滤。
- `damage_partition_system.py` / `stage9_state_params.py`：share_damage_types
  全部移除（v5.08 批随之撤销，VENDORED 已改写为「已移除」）。

### 框架
- `damage_rules.py`：`EscortStateParams`（protector 哨兵 `__applier__`→
  source_id；`redirect_damage_types: tuple | None`）+ `register_escort_state_definition`
  + `make_escort_damage_redirector(systems)`（policy.effective_instances 枚举；
  类型范围/protector 阵亡/==攻击者/==目标 四处无效）。
- `builder.py`：注册 escort 定义 + `set_damage_target_redirector` 注入。
- `config.py`：StateSpec 字段/解析/键清单 share_damage_types → redirect_damage_types
  （仅 escort，WEAPON/STRATEGY 数组）。`custom_skills.py`：escort 分支构造
  EscortStateParams；damage_share 桥接删 types。
- `report.py`「护卫」；`removability.py` BUFF_STATE_IDS + escort（可驱散）；
  `reapplication.py` FUNCTIONAL_ONCE + escort。

### 数据
- `skills.json` 舍身卫主：第 2 触发器 iterate ALL_ALLIES 施加 escort
  duration 3 removable true `redirect_damage_types:["WEAPON"]`；notes 六条
  全口径重写。`skill_config.json`：description 与 tags（伤害承担→护卫）。

### 测试与验证
- `test_st_dian_wei.py` 重写承担段（7 → 23 用例）并全绿：施加排除自己/
  兵刃普攻+战法+溃逃 dot 转移/谋略照常（AOE 探针——单体随机在转移改变
  RNG 流后会连续选中典韦，不适合断言）/结算按典韦防御对照（50 vs 500）/
  主将不施加/duration 3 到期/防御顺序三态（主将规避先行、典韦规避转移后
  再掷、谋略路径抵御照常消耗）/必中压不住转移/锁定（redirect_skill_targets
  chance 1.0 探针）与嘲讽目标照样转移/redirector 四边界单测/转移伤害触发
  60% 反击联动/真实数据冒烟。
- `test_action_field_consumption`：share_damage_types → redirect_damage_types 登记。
- **全量 `Ran 1639` 全绿（2 skipped 既有）**——v4.97 起 2 个既有活数据失败
  （test_gang_yi / test_cast_count_and_threshold：马岱基础条目自带藤甲兵
  要求 troop_type，活 general_data 刘备被清空）本次一并修稳：lineup/
  合并视图显式指定 troop_type + gang_yi 端到端补传 special_states 段
  （cang_qi 定义在数据段，此前靠全量跑测模块间全局注册顺序兜底）。
  已在 HEAD 工作树复现两失败为既有、与 v5.09 无关。
- parity：`test_unified_parity` + `test_unified_lowering` 94 用例全过、
  **金样文件零变化**（不 regen）——两段编排 RNG 等价证实。
- smoke 40 种子（周泰+ST典韦+吕布 vs 马超队）：舍身卫主 40/40 有活动、
  142 触发、场均伤害 862；战报「护卫」施加/到期/被驱散行正常。
- counts：test_web_data 52 用例全过；validate_skills 全过。

### 文档
VENDORED（v5.08 批改写为已移除 + v5.09 批）、cheatsheet（删
share_damage_types 行 + escort 行）、状态说明两篇（护卫条目 + ONCE 清单）、
项目阅读指南（§9 实测行 + 版本表 v5.09 行）、本记录、AI协作日志、记忆。

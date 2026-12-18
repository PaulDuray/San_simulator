# v5.12：伤害流程改造——BEFORE_DAMAGE 前移 + 护卫转移终结普攻事件 + 护卫来源施加限制

> 2026-12-18 用户三点裁决 + 两点确认后批准执行。

## Context（用户裁决原文要点）

1. **「受到伤害前」在目标选取后**（防御判定前）：规避是规避伤害，得先有「受到伤害前」才谈规避（剑捅过来时躲，不能剑没捅就躲开）。**造成伤害前与受到伤害前是同一个时机**——引擎每段伤害流程只派发一次 `BEFORE_DAMAGE`，框架拆派 `BEFORE_DAMAGE_DEALT`（视角=攻击者）与 `BEFORE_DAMAGE_RECEIVED`（视角=受击者）：a 对 b 造成伤害，b 受到伤害前 ≡ a 造成伤害前，同源、同时机、同 payload（现状 `on_damage_before` 即此结构，本轮仅挪引擎派发点）。护卫转移后，被转移的伤害流程对护卫者从目标选取后重新开始——原目标 a 与护卫者 b 各经历一次「伤害前」时机。
2. **护卫转移 = 普攻事件结束**：c 普攻 a、伤害转移给 b 时，a 没受到伤害 → c 不触发突击、不发普攻命中后；b 只是伤害目标不是普攻目标，b/c 只完成伤害事件（DAMAGE_DEALT/RECEIVED 照发）——否则护卫与援护（目标解析层改目标、突击照发打援护者）无区别。
3. **事件顺序按当前**：受到伤害后 → 突击 → 命中后（对齐三战实际，不修顺序倒挂）。
4. **护卫施加限制**：不可叠加、不可刷新（现状已满足）；**护卫持有者和护卫来源不可被施加护卫**（来源限制为新增）。
5. **连击照常触发**：连击是行动开始时获得的第二次普攻机会，与第一次命中无关；护卫转移只终结本次普攻事件的衍生（突击/命中后）。

## 一、引擎：BEFORE_DAMAGE 派发点前移（VENDORED v5.12 批）

`sgs_v2/battle_core/damage_system.py`：

- LIVE 路径：L544-568 派发块整体挪到 L393（prevention 抵御段）之前、L388 参与者校验之后——「目标确定后、一切防御判定前」。`if not snapshot_only:` 守卫保留。
- 护卫递归（L486-491）重入 calculate → 对护卫者自动再派发（原目标+护卫者各一次，零额外代码）。
- dot 路径统一：删 `_calculate_frozen_application` L911-937 派发块；新派发点按 `request.calculation_basis == FROZEN_APPLICATION` 判定 `is_periodic=True`（其规避/护卫/抵御在调用方 L450-522 已先行）。
- payload 键不变（request 构造字段）；damage_threshold / damage_max_troops_ratio_above 无 damage 永不匹配语义保持。
- 行为变化（预期内）：被规避的攻击与 dot tick 也派发；护卫转移局原目标+护卫者各一次。

## 二、引擎+框架：护卫转移标记回传 → 突击/命中后不触发

- `DamageResult`（frozen dataclass）加字段 `redirected_to: str | None = None`。
- 护卫递归处：接住结果后 `dataclasses.replace(result, redirected_to=护卫者id)`（prevented 变体同样生效）。
- `battle_arena/active_skills.py` `_normal_attack_hit`（L1551-1567）加 `redirected_to is not None → return False`——突击（L1542-1547）与 NORMAL_ATTACK_AFTER（共用判定）一并不触发。
- 不动：连击 checkpoint（与命中无关）；引擎内部 followup seam；伤害层事件照发。

## 三、框架：护卫来源不可被施加护卫

- ①②现状已满足（escort 在 reapplication.py FUNCTIONAL_ONCE_STATE_IDS）。
- 新增③：`reapplication.py` 加 escort 专属判定——遍历 `context.states.find(state_id="escort")`（含失效中，与 ONCE 同口径），解析 protector（`__applier__` → source_id），目标=任一 protector 则拒。挂点：`reapply_blocked`（JSON 路径）+ `install_reapplication_gate`（引擎路径）。
- 新 reason `ESCORT_SOURCE_PRESENT` + report.py 战报行 `"{target} 正在护卫他人，无法获得【护卫】。"`。

## 四、测试

- 新建 `tests/test_damage_pipeline_v512.py` 8 用例：同时机双视角 / 被规避也派发 / 转移局双派发 / 转移后突击+命中后不触发 / 转移后连击照常 / 护卫来源拒施加 / dot 照常派发 / redirected_to 标记。
- 回归：test_st_wei_guan（9）+ test_st_dian_wei（23）重点；全量 1684 零新失败；parity 金样预期零变化（不含持节镇西/舍身卫主、链零掷点）；smoke 40 种子。

## 五、文档

持节镇西 notes 时点改写；VENDORED v5.11 批描述修正 + v5.12 批新增；CUSTOM_SKILLS L2012-2013；cheatsheet L76/L95；阅读指南 v5.12 行 + §9；AI协作日志；记忆。「即将受到伤害」第二段事件本轮不加（无消费者），文档注明占位。

## 边界

- 快照（snapshot_only）不派发（现状口径）。
- 若未来出现 chance<1 的 BEFORE 订阅者，派发点前移会平移共享 RNG 流中骰的位置、转移局多掷一次——当前库内无此形态，记录在案。

## 执行记录

**2026-12-18 执行完毕，全量 `Ran 1691` 全绿（1689 通过 + 2 跳过）。**

1. **引擎**：`damage_system.py`——BEFORE_DAMAGE 派发块从公式前挪到参与者校验后（prevention 之前），`is_periodic` 按 `calculation_basis is FROZEN_APPLICATION` 判定；删 `_calculate_frozen_application` 内部派发（注释改 v5.12 口径）；护卫递归改接住结果后 `replace(escort_result, redirected_to=护卫者id)`；`DamageResult` 加 `redirected_to: str | None = None` 字段（带默认值，现有构造零改动）。
2. **框架**：`active_skills.py._normal_attack_hit` 加 `redirected_to is not None → return False`（docstring 补 v5.12 口径）——突击与 NORMAL_ATTACK_AFTER（共用判定）在转移局一并不触发；`reapplication.py` 加 `ESCORT_STATE_ID`/`ESCORT_SOURCE_PRESENT_REASON` 常量 + `_escort_source_instance`（find 全场 escort、`__applier__` 哨兵解析、含失效中）+ `_escort_source_rejected`（公共拒绝段），挂进 `reapply_blocked`（existing 为空分支）与 `check_reapply`；`report.py` 加拒绝句式「{target} 正在护卫他人，无法获得【护卫】。」。
3. **测试**：新建 `tests/test_damage_pipeline_v512.py` 7 用例（计划 8 条中「redirected_to 标记单测」并入用例 4 的行为断言——DAMAGE_RECEIVED 是框架内部事件不上总线，改为注释说明）。执行中修正：探针 JSON 括号笔误、combo_self 未注册、DAMAGE_RECEIVED 不上总线。
4. **验证**：test_damage_pipeline_v512 7 全绿；重点回归（st_wei_guan/st_dian_wei/st_sun_jian/st_yu_jin/parity/lowering）139 全绿——**parity 金样零变化**（金样不含持节镇西/舍身卫主）；全量 `Ran 1691` 全绿（基线 1684 + 7）；smoke 40 种子（卫瓘+典韦+孙坚 vs 关羽+张飞速乘其利+于禁）0 崩溃；本地 render_report 验证拒绝句式与转移句式；网页实测（8312 内置浏览器，孙坚+典韦 vs 于禁）——转移句式（「对 ST孙坚 发动普通攻击」→ 伤害落 ST典韦）、护卫到期后直伤+勇挚刚毅反击、当敌制决 12 层无上限、战报弹窗分页/详简/回合切换正常。
5. **文档**：持节镇西 notes[0] 时点改写；VENDORED（v5.11 批压缩改写 + v5.12 批新增）；CUSTOM_SKILLS 事件表两行改写；cheatsheet 事件表行 + v5.11 注记扩写（v5.12 前移 + 转移终结普攻事件 + 施加限制）；阅读指南 §9 实测行（147 文件/1691 用例）+ 版本表 v5.12 行（v5.11 行机制描述改为以 v5.12 为准的指针式）；AI协作日志；本记录；记忆。


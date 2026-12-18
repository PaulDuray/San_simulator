# v5.13：特殊基础伤害统一改版——dot 记录基础伤害数值 + cleave 走完整流程 + 无属性公式兵力项×2

> 2026-12-19 用户四项裁决 + 转移口径修正后批准执行。

## Context（用户裁决原文要点）

统一「特殊基础伤害」口径：施加/触发时用特殊计算的伤害值**代替基础伤害**，再走正常伤害计算流程（防御链照走、增减伤实时）。
1. **dot**：施加那一刻取攻守双方属性和兵力按正常公式算出**基础伤害数值、记录到状态中**；tick 时代入该数值作为基础伤害，按攻守双方实际状态算最终伤害（不吃实时属性和兵力、**吃攻守两侧增减伤**）；**被转移时基础伤害仍由已记录数值代替，不按防方数值重新计算**；**可触发会心/奇谋**（实时掷施加者的会心状态）。
2. **cleave 群攻派生**改走完整伤害流程（现状绕过公式与全部乘区，只走规避/抵御）。
3. **无属性伤害**改用正常兵力伤害项 ×2（`troop_damage`：≤2000→兵力/10、>2000→(log₂−9)×100，×2；10000 兵 1329→858、2000 兵 1000→400）。
4. **settle_dot（一次性结算）统一**：施加者存活/阵亡都按已记录的基础伤害数值代替，也可触发会心/奇谋。

## 一、引擎：dot「记录基础伤害数值」重构（VENDORED v5.13 批）

- **施加时记录数值**（`continuous_damage_basis_producer.py`）：capture 时用施加时刻双方实时属性/兵力跑一遍基础公式（weapon/strategy 公式的属性项+兵力项，不含乘区），结果存入 `FrozenContinuousDamageBasis` 新字段 `base_damage_at_application: float`。原 `freeze_final_damage` 烤终段数字机制（施加时 snapshot_only 跑完整管线回填 `fixed_final_damage`）**退役**；施加时一次性会心掷点（`locked_crit_context`）与来源侧修饰计划锁定（`locked_modifier_plan`）一并退役——全部改 tick 实时。
- **tick 构造**（`trigger_system.py` L347-433）：ContinuousDamageStateParams 分支改 `calculation_basis=LIVE_RUNTIME` + `fixed_base_damage=base_damage_at_application`（走 damage_system L627-631 的既有固定基础伤害通道）；coefficient 照常在乘区段乘（记录值=纯基础伤害不含战法系数）。`DamageEffect` 补 `fixed_base_damage` 字段透传（effects.py to_request 现不透传）。
- **乘区全实时**：普通增减伤/进阶/克制/士气/浮动/警戒/分担/延后/看破/arena/虎嗔 rate_bonus——攻守两侧都实时；烘焙系数重放退役。
- **会心解锁**：`_resolve_stage11_critical` 删除「CONTINUOUS 恒 False」与 FROZEN locked_crit_context 分支——tick 实时掷（施加者的会心/奇谋状态）；ATTRIBUTELESS 恒 False 保留。
- **转移不重算**：`fixed_base_damage` 跟随 request 走护卫递归——基础伤害数值不变，护卫者只接实时增减伤乘区与规避/抵御（天然满足）。
- **`_calculate_frozen_application` 整体退役**；FROZEN_APPLICATION 枚举与 `frozen_basis` 字段保留（快照载体）。`is_periodic` 判定改为 `frozen_basis is not None or source_type is CONTINUOUS`。
- **validate 放宽**：`_validate_participants` 对 `fixed_base_damage is not None` 的 LIVE 请求跳过攻方存活校验（阵亡施加者的 dot 照常结算；其会心状态读不到=不会心）。

## 二、框架：settle_dot 统一 + cleave 改造

- `action_executor.py` `_execute_settle_dot`（L2384-2440）：存活与阵亡分支统一——LIVE_RUNTIME + `fixed_base_damage=记录值`（coefficient×remaining 跳数语义、source_type 溯源保留）。
- `cleave_system.create_effect` 改构造正常 DamageEffect：`fixed_base_damage=floor(主目标实际损兵×ratio)`、`damage_type=main.damage_type`、source_type=CLEAVE，走 `damage_instance_coordinator.execute_damage_effect`（完整结算：BEFORE_DAMAGE → 规避/护卫/抵御 → 乘区/会心/浮动 → 终段 → 分区/扣兵/事件/吸血 aftermath）；`cleave_derived_damage_system` 手搓管线退役。

## 三、无属性公式

`damage_system._calculate_attributeless_base_damage` 改为 `WeaponDamageFormula.troop_damage(troops) × 2`；保底/浮动借兵刃照旧；`enums.py` 注释同步；密计诛逆数值变化核对 skill_config 描述。

## 四、测试

新建 `tests/test_special_base_damage_v513.py` 8 用例（攻方实时增减伤/不吃实时属性兵力/转移不重算/会心可触发/settle_dot 统一/阵亡照常/cleave 完整流程/无属性新公式）；既有断言旧冻结口径的用例修订；全量回归 + parity regen（约 130 条 dot 相关 + cleave 待确认）逐类归因 + smoke 40 种子 + 网页实测。

## 五、文档

VENDORED v5.13 批；`Guide/伤害、伤兵和回复公式/`（dot 节重写 + 无属性公式）；cheatsheet；CUSTOM_SKILLS 持续伤害节；状态说明若提烤数字同步；skills.json notes（虎嗔烘焙、灼烧/溃逃冻结表述）；阅读指南 v5.13 行 + §9；AI协作日志；本文件执行记录；记忆。

## 边界/风险

- RNG 流大变（每跳会心掷点、cleave 乘区浮动）→ 金样 regen 预期内，归因留档。
- 等级不快照（不变量）；士气/克制/浮动/进阶/保底归乘区类实时（保底用攻方实时兵力）；REBELLION 破阵类公式策略实时 resolve。
- 铁索不动；dot 与铁索共用「固定基础伤害」通道。

## 执行记录（2026-12-19 完成）

**引擎（VENDORED v5.13 批）**：
- `stage10_state_params.py`：`FrozenContinuousDamageBasis` 加 `base_damage_at_application: float | None = None`（记录值通道；None 时 tick 退回 LIVE 公式实时计算）。
- `damage_system.py`：新公共方法 `calculate_base_damage`（validate → collect → formula_policy resolve → 按 damage_type 调三个基础公式段，跳过乘区）；FROZEN_APPLICATION 构造即 raise（`_calculate_frozen_application` 与 `_calculate_base_damage_from_frozen_facts` 整体删除，枚举与 frozen_basis 字段留作快照载体）；`is_periodic` 改 `source_type is CONTINUOUS`；`_resolve_stage11_critical` 删「CONTINUOUS 恒 False」与 locked_crit_context 分支（ATTRIBUTELESS 恒 False 保留）；validate 放宽（`fixed_base_damage is not None` 的 LIVE 请求跳过攻方存活校验）；`_calculate_attributeless_base_damage` 改 `WeaponBaseDamageFormula.troop_damage(troops) × 2`。
- `continuous_damage_basis_producer.py`：`freeze_final_damage` 改名 `freeze_base_damage`（调 calculate_base_damage 记录数值；capture 删第 4 步掷点与修饰计划锁定；清 unused imports）。
- `trigger_system.py`：ContinuousDamageStateParams 分支改 `LIVE_RUNTIME + fixed_base_damage=记录值`；PeriodicDamageStateParams 分支补 `fixed_base_damage=None`。
- `effects.py`：`DamageEffect.fixed_base_damage` 字段 + to_request 透传；FROZEN 校验改 raise。
- `cleave_derived_damage_system.py`：构造注入 damage_system；派生改 `DamageRequest(fixed_base_damage=floor(主目标损兵×ratio), source_type=NORMAL_ATTACK)` 走完整 calculate；partition.plan 替代 plan_derived（防双重分担）；结算目标跟随 result.target_id（护卫转移支持）；imports 清理。

**框架**：
- `action_executor.py` `_execute_settle_dot`：存活/阵亡分支统一（LIVE + 记录值；删「阵亡走 fixed_final_damage×剩余跳数」特殊分支）。
- `battle_systems.py`：CleaveDerivedDamageResolver 构造传 damage_system。

**测试**：
- 新增 `test_special_base_damage_v513.py` 8 用例全绿：记录值存在（STATE_APPLIED payload 读）/攻方实时增减伤（R2 增伤对照首跳相等次跳>1.3×）/属性兵力冻结（双方 buff ±12% 内不变）/转移不重算（B2 统率 1000 高防下 transferred≥base×0.5）/dot 可奇谋（100% 奇谋对照 >1.6×）/阵亡施加者照常（副将自杀、主将存活——主将阵亡=全灭判负）/cleave 完整流程（BEFORE_DAMAGE 派发断言）/无属性新公式（2000→400、10000→858）。
- 既有修订 7 文件：test_settle_dot（live_formula 断言反转相等+口径注释、dead_source 改区间断言）、test_barrier_and_dot_freeze（3 用例精确等式改 assertLess）、test_yu_ji_xing_yun_bu_yu / test_state_memory（字段读换 base_damage_at_application）、test_attributeless_damage（区间 [823,919]/[378,422]）、test_final_reduction_order（警戒用例改动态断言）、test_xiang_bing（延后/蛮族/群攻比例断言）。
- 全量 `Ran 1699` 全绿（1697 通过 + 2 跳过）；parity regen 3310 条，229 条变化**全部为 dot 条目**（main:xing_yun_bu_yu 100 + main:st_xue_jian_huang_sha 100 + test:my_strategy_dot 29），逐类归因=乘区实时化+会心掷点平移 RNG；smoke 40 种子（dot/cleave/无属性混合阵容）0 崩溃。

**网页实测（8313 内置浏览器 + API）**：
- 周瑜 vs 陆逊：dot 施加（「获得状态【灼烧】」）/跳伤（「的【火烧连营】对 周瑜 造成 X 点兵力伤害」）/到期/刷新行渲染正常；战报弹窗分页/详简/回合切换正常。
- dot 奇谋数值触发验证（脚本）：施加者带 strategy_critical 100% → 6519 vs 无奇谋 2500（>2×）；战报伤害行**不带会心标记**为项目既有口径（普攻会心同样不带），非回归。

**文档**：VENDORED v5.13 批；伤害公式（DOT 节重写+无属性行）；状态说明（DOT 节重写）；CUSTOM_SKILLS（settle_dot 节统一口径+5.4 持续伤害行+承天守护 DOT 表述+预备形态记录时点=战前施加时刻——`_freeze_prepared_payload` 战前捕获转换继承，代码证实）；cheatsheet（持续伤害行/settle_dot 行/无属性行/BEFORE 事件攻方口径）；skills.json 持节镇西 notes（攻方冻结口径→记录值口径）；阅读指南 v5.13 行+§9（148 文件/1699 用例）；AI协作日志（含测试基线 1599→1699 修正）；本执行记录；记忆 v513。

**执行中修正**（与计划的偏差）：
- 计划原案「转移时清空 target override」被用户否决（裁决：记录数值直接用 fixed_base_damage、转移不重算）——比原案更简单，零额外代码。
- cleave 原计划走 `cleave_system.create_effect` + damage_instance_coordinator，实际保留 `cleave_derived_damage_system._resolve` 骨架、内部改走完整 calculate（对外行为一致，改动面更小）。
- 会心战报行验证：原计划「战报 dot 双倍跳呈现」，实测项目既有口径伤害行不带会心标记，数值放大由单测覆盖。

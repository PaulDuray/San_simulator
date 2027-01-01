# 内置引擎副本说明

`battle_arena` 目录自本版本起包含运行所需的 2026 战斗引擎副本，可以脱离外部
`sgs-v2-battle-system-main(2026)` 仓库独立运行。

## 来源

```text
sgs-v2-battle-system-main(2026)/sgs_v2/
sgs-v2-battle-system-main(2026)/data/normal_attack/
```

同步日期：2026-10-26

## 内置内容

| 本目录路径 | 内容 |
|---|---|
| `sgs_v2/` | 2026 引擎全部生产 Python 源码（143 个 `.py` 文件，未包含 `__pycache__`） |
| `data/normal_attack/troop_function_table_1_10000.csv` | 引擎旧 `F(N)` 全量查表，`N=1..10000`（伤害/治疗均已改用分段公式） |

> **本地修改（2026-10-26）**：按 `Guide/伤害、伤兵和回复公式/` 下的伤兵/伤害/治疗文档
> 与 `Guide/状态说明/状态说明.md` 重写了伤害、治疗与状态计时，直接修改了内置引擎的
> `weapon_damage_formula.py`、`strategy_damage_formula.py`、`damage_system.py`、
> `damage_modifier_system.py`、`damage_modifiers.py`、`battle_systems.py`、
> `treatment_formula.py`、`additive_treatment_formula.py`、`recovery_system.py`、
> `stage10_state_params.py`、`state_instance.py`、`state_lifecycle_system.py`、
> `state_application.py`、`state_transfer_support.py`、`engine.py`、`stage11_state_runtime.py`，
> 并新增 `state_classification.py`。
> 这些文件不再是原始 2026 副本；升级引擎时必须重新应用本项目的公式/状态补丁。
>
> **本地修改（2026-10-26，属性公式统一）**：框架属性影响统一为
> `((属性 + a) / b) × c`（`a`/`b` 必填、`b>0`、`c` 默认 1、`a` 小数向上取整；**2026-11-17 起 `a` 支持小数、不再向上取整**）。
> 旧 14 个兵种战法文件与 9 个阵法文件已物理删除；`troop_admission.py` /
> `formation_admission.py` 只保留通用准入逻辑。`TROOP` / `FORMATION` 现在通过
> `battle_arena/special_skills.py` 从 JSON 动态注册；不再有旧预设目录或
> `SpecialTroopId` 枚举。升级引擎后需要重新应用这项删改。
>
> **本地修改（2026-10-26，警戒阈值）**：`stage11_state_runtime.alert_threshold`
> 改为 `max(100, 最大兵力 × 6%)`，与机鉴先识/警戒文档的“最低 100 兵力”一致。
>
> **本地修改（2026-10-26，普攻/敌方主将行动触发器）**：`engine.py` 在
> `UNIT_ACTION_START` 钩子后调用 `SkillTriggerSystem.on_unit_action_start`；
> `battle_systems.py` 增加 `arena_normal_attack_system` 组合根字段。
> 升级引擎后需重新应用该钩子，否则 `ENEMY_COMMANDER_BEFORE_ACTION` 触发器不生效。

> **本地修改（2026-10-27，公式细节对齐）**：`damage_system._advancement_rate` 改为文档口径
> `[2 + (等级 − 30) / 20] × 进阶数量 / 100`（仅 30 级后生效，无进阶数据恒为 1，替换旧的
> `1 ± 0.02 × 进阶数量`）；最终伤害去掉「最低 1」，改为 `0 if ≤0 else ceil(x)`；
> `troop_system.apply_direct_loss` 使伤害分担/分散等**非伤害扣兵全额（100%）进入伤兵池**；
> `treatment_formula` 的「影响属性值」负数截断为 0。升级引擎后需重新应用这些补丁。

> **本地修改（2026-10-27，战报细节与伪报口径）**：
> - `state_lifecycle_system` 在状态事件里附带 `attribute_changes`（`before` / `after` / `delta`），覆盖
>   `runtime_attribute_bonus` 的施加/移除/到期，以及 `false_report` / `equipment_disable` 造成的
>   "效果失效/恢复"；`battle_systems` 把 `attribute_system` 注入状态生命周期。`STATE_REFRESHED`
>   payload 额外带 `source_id` / `source_skill_id`，供战报显示属性变化的战法来源。
> - `stage11_state_runtime` 对警戒/抵御扣层时发布 `STATE_USE_CONSUMED`（含剩余层数），末层以
>   `reason="CONSUMED"` 移除；`events.py` 新增该事件类型。
> - `false_report_integration` 改为**按状态持有者**压制：只让被伪报者身上来源为指挥/被动的状态失效，
>   其战法施加给队友的状态不再连带失效（旧"按战法归属"的 provider 压制实现已移除）。
> - `report.py` 渲染属性变化、层数消耗、伪报/破坏失效行。

> **本地修改（2026-11-04，状态移除分层）**：
> - `state_removal.py` 的 `RemovalOperation` 新增 `DISPEL` / `CLEANSE` / `SELF_TRANSITION` / `STATE_MOVE`；
>   `capture_integration` / `sabotage_integration` 把前两者视同 `ORDINARY_CLEANSE`（俘虏继续拒绝、破坏继续放行）。
> - `state_instance.py` / `effects.ApplyStateEffect` / `effect_executor.py` / `state_lifecycle_system.py`
>   新增并透传实例字段 `removable: bool | None`（施加时写入，刷新时保留）；`_event_payload` 附带该字段。
> - `state_lifecycle_system.remove()` 按 reason 分事件：`SELF_TRANSITION` → `STATE_TRANSITIONED`、
>   `STATE_MOVE` → `STATE_TRANSFERRED`（payload reason 归一为 `TRANSITION` / `MOVE`），其余仍为 `STATE_REMOVED`；
>   `events.py` 新增两个事件类型。
> - 游玩侧四种动作统一经 `StateRemovalCoordinator`（`battle_arena/state_mutation.py`），
>   `battle_arena/removal_policy.py` 的 adapter 最后注册，保护类规则优先。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-10，净化/驱散契约统一）**：
> - `state_removal.py` 新增 `CLEANSE_OPERATIONS`（`ORDINARY_CLEANSE` / `DISPEL` / `CLEANSE`），补全操作与策略注释；`battle_core/__init__.py` 导出。
> - `capture_integration` / `sabotage_integration` 改用统一集合，规则 ID 重命名为 `*_GAMEPLAY_CLEANSE_*` 与 `*_ENGINE_BOUNDARY_*`；行为不变（捕获拒绝、破坏允许）。
> - `false_report_integration`：取消「普通净化无条件放行」，净化类操作交回框架通用规则（`removable` + 施放者等级）；特殊净化/脚本移除此类引擎边界保留。
> - `intimidation_integration`：取消「普通净化拒绝」，威慑按普通减益处理；特殊净化/脚本移除此类引擎边界保留。
> - `official_state_catalog` 重写伪报/破坏/捕获/威慑中文描述；`effects.RemoveStateEffect`、`state_lifecycle_system.remove`、转移模块补充契约注释（`RemoveStateEffect` 仅用于引擎内部基础设施，绕过策略）。
> - 框架侧 `state_mutation.mutate_matching` 修复：先做权限过滤，再按 `max_count` 截断，受保护状态不占移除名额。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-18，规避/抵御事件口径与 DOT 冻结）**：
> - `damage_resolution_system` 新增 `_publish_prevented_event`：抵御发布 `DAMAGE_DEALT`（damage=0、`barrier_zero` 标记），规避/免伤只发布 `DAMAGE_PREVENTED`；两个结算点（LEGACY/STAGE9）都接入。
> - `damage_system` 快照口径（`snapshot_only=True`）：冻结数字剔除目标侧最终受到伤害增加/降低（`FINAL_INCOMING_*`），施加时不消耗警戒；`stage11_state_runtime.adjust_alert` 新增 `threshold_candidate`（阈值比较用冻结数字）；`stage10_state_params` 移除 `fixed_alert_consumed_instance_id`；`continuous_damage_basis_producer` 冻结时不再存警戒实例 ID。
> - `damage_received_reaction` 受击后反应门槛改为 `actual_target_troop_loss < 0`（与框架抵御口径一致）。
> - 框架 `skill_trigger_system.on_damage_dealt` 对 `barrier_zero` 放行派发；`active_skills` 普攻命中判定放行抵御；`report.py` 渲染"伤害被抵御/被规避"。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-19，数值来源改写与行动开始阶段路由）**：
> - `damage_system.DamageRequest` / `effects.DamageEffect` 新增 `stat_source_id`：数值管线（规则收集/公式/士气/克制/看破/穿透/突击）按该单位实时状态计算，`DamageResult.source_id` 仍为原 `source_id`（事件与善后归属不变）。藤甲点燃用。
> - `state_definition.StateDefinition` 新增 `action_start_phase: str | None`（四阶段值校验：`on_action_start_states` / `on_action_start_dot` / `on_action_start_special` / `on_action_start_skills`）；框架 `special_states` 注册时按数据 `trigger_phase` 传入。
> - `trigger_system.collect` 的 UnitActionStartHook DOT 分支：定义声明了非 dot 阶段的状态不进引擎收集（交给框架对应阶段结算）；DOT 收集结果本就按 `state_order_key`（priority → 来源战法类型 → 施加顺序）排序。
> - `state_ordering.source_tier(None)` 改为 BOND（rank 0 排最前，本地口径：无来源战法的静态施加与缘分同档；原口径为 ACTIVE 排最后）。
> - `engine.py` 行动开始管线改为：states（框架）→ dot（`rule_hook_system`）→ **special（`trigger_system.on_action_start_special`，藤甲点燃等，本地扩展阶段）** → skills（框架）；原 `on_action_start_tail` 尾部钩子已删除。
> - `battle_core/__init__.py` 导出 `state_order_key`（框架排序复用）。
>
> **本地修改（2026-11-19，dot_penalty 泛化，仅框架侧）**：框架原语
> `burn_penalty` 改名 `dot_penalty`（无兼容别名），新增 `state_id`（指定依赖
> 的 DOT 状态）、`damage_type`（默认 STRATEGY/可配 WEAPON）、`report_note`
> （战报措辞数据驱动，替换 report.py 硬编码 `teng_jia` 分支）；本批只改
> `battle_arena/`（special_states/config/skill_trigger_system/report/skills.json），
> 未触碰引擎文件。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-22，奸雄状态与治疗取整统一）**：
> - `stage11_state_params.py` 新增 `JIAN_XIONG_STATE_ID`（`jian_xiong`）与
>   `JianXiongStateParams`（`ratio`）：持有者造成伤害后治疗**状态施加者**（如乱世奸雄
>   副将→主将）；基准与倒戈一致（实际扣兵 / 伤害分担计划），金额向上取整。
> - `stage11_state_runtime.py` 新增 `jian_xiong_instances` 查询（与伤害类型无关）。
> - `stage11_attacker_recovery.py` 的 `_ceil_ratio` 改为接收 `ExactRatio`；主伤害与
>   群攻两条路径在倒戈循环后追加奸雄治疗（`RecoveryRequest.target_id = instance.source_id`，
>   来源仍是造成伤害的持有者）。
> - `recovery_opportunity_system.py` 的 `TRIGGER_DAMAGE_RATIO`（急救伤害比例模型）
>   由 `round` 改为 **ceil**（比率按 `ExactRatio.from_text(str(ratio))` 还原为精确分数，
>   避免浮点伪进位）；治疗取整口径统一为向上取整。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-22，承天靖世统率守护）**：
> - `damage_system.py`（63-66 行新增常量、1132 行附近判定点）：新增
>   `CHENG_TIAN_GUARD_CHANCE = 0.35`（占位数值，待接统率缩放）——实时谋略伤害结算时，
>   目标持有 `cheng_tian_guard` 则按该概率判定，成功后本次伤害改以防守方统率参与
>   属性对抗；DOT 冻结基座与 `ignore_defense` 伤害不判定。
> - `weapon_damage_formula.py`（84、97 行附近）：`WeaponBaseDamageFormula.calculate`
>   新增 `target_defense_override: float | None` 参数——override 非 None 时防守方
>   抗性改取该值（承天靖世③用）。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-23，治疗率字段改名 `heal_coefficient`，对应 v4.39）**：
> - `stage10_state_params.py`（63 行附近）：`RecoveryPotencyContext.base_rate` →
>   `heal_coefficient`（治疗类字段命名规范收尾：概率→`chance`、幅度→`rate`、
>   治疗率/伤害率→`coefficient` 族）。
> - 消费点同步改读：`recovery_opportunity_system.py`（268-280 行附近的治疗公式调用）、
>   `normal_attack_followup.py`（415 行附近）、`after_damage_support.py` /
>   `periodic_team_support.py` 的 `recovery_rate` → `heal_coefficient`（战报行键同步）。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-24，最终减伤有序结算 + 警戒并入 + 伤害分担拆分，对应 v4.45）**：
> - `damage_rule_models.py`：`RuleContributionSource` 新增 `source_skill_type` / `application_sequence`
>   （最终减伤序列的排序依据：来源战法类型档位 → 施加先后）。
> - `damage_modifiers.py`：`DamageModifierKind` 新增 `FINAL_INCOMING_DEFERRAL`（伤害延后）与
>   `FINAL_INCOMING_SHARE`（伤害分担）；`DamageModifierContribution` 新增 `include_if`（按走到该条目时的
>   伤害值决定是否生效）与 `on_applied`（条目生效后的回调：扣警戒层 / 延后记账 / 记录分担量）。
> - `damage_modifier_system.py`：`resolve_final` 改为**有序逐条**结算——攻方最终增伤/减伤先线性合计；
>   防方最终受到伤害增加/降低按（来源档位, 施加顺序）排序后逐条作用于“走到它时的伤害值”，
>   拆分类条目把当前值定格为后续结算的基数；无拆分类条目时按原收集顺序累乘（结果与旧实现逐位一致）。
> - `damage_system.py`：警戒由“最终减伤之后的独立调整”改为最终减伤序列里的条目
>   （`_local_target_side_entries` + `_final_stage`，三个结算点统一调用）——走到警戒时的伤害值
>   ≥ `max(100, 最大兵力 × 6%)` 才生效并扣 1 层（每次伤害至多 1 层），并入减伤乘积后被看破穿透；
>   持续伤害跳伤同口径（取代 2026-11-18 批次的 `adjust_alert` / `threshold_candidate` 冻结数字比较）。
>   `DamageResult` 新增 `shared_damage`；新增 `bind_stage9_state_runtime`（框架无 `context.systems`，
>   由 `battle_systems` 注入 Stage9 运行时）；冻结快照剔除全部目标侧最终类条目。
> - `stage11_state_runtime.py`：移除 `adjust_alert` / `AlertAdjustment`，新增 `alert_candidates` /
>   `consume_alert_use`（扣层时仍发布 `STATE_USE_CONSUMED`）。
> - `damage_partition_system.py`：分区计划优先使用伤害管线已在最终减伤序列里拆出的分担量
>   （`DamageResult.shared_damage`）。
> - `stage9_state_runtime.py` / `state_lifecycle_system.py`：`damage_share` 的 `sharer_id="__applier__"`
>   哨兵在施加时解析为施加者。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-25，会心伤害聚合口径，对应 v4.48）**：
> - `stage11_state_params.py`：`CriticalStateParams.bonus` 缺省 `1.0` → `0.0`，
>   含义改为"会心伤害**加成增量**"。
> - `stage11_state_runtime.resolve_critical`：多会心状态并存时概率相加、
>   **基础 +100% 只计一次**（返回 `bonus = 1.0 + Σ增量`）——旧口径每个实例
>   `bonus=1.0` 逐个相加，两个会心并存时会心伤害被重复计入成 +200%
>   （鹰视狼顾主将双奇谋等场景受影响）。
> - 框架侧（`battle_arena/custom_skills.py`，非引擎文件）：会心/奇谋 JSON
>   支持 `effect_chance`（触发概率）+ `rate`（会心伤害加成增量）双键。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-26，施加组 admission_group，对应 v4.51）**：
> - `state_instance.py` / `effects.py`：`StateInstance` 与 `ApplyStateEffect` 新增
>   `admission_group`（施加组标签）与 `admission_batch`（施加批次）两个字段。
> - `effect_executor.py`：把 `effect.admission_group / admission_batch` 透传给
>   `state_lifecycle_system.apply`。
> - `state_lifecycle_system.py`：`apply` 与 `_apply_internal` 接收并写入实例
>   （两处 `StateInstance` 构造点）；`apply` 的拦截判定改调
>   `gang_yi_integration.admission_verdict`；事件 payload 附带组字段。
> - `gang_yi_integration.py`：新增 `admission_verdict`（同组同批次只判定一次，
>   结果缓存在 `metadata["arena_admission_group_verdicts"]`）；刚毅净化
>   `_run_purge` 改为按「标签 + 批次」整组掷骰、整组移除。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-26，刷新持续伤害丢失冻结数字，对应 v4.52）**：
> - `state_lifecycle_system.refresh()`：`_freeze_continuous_params`（施加时锁定
>   `fixed_final_damage`）从「替换 `frozen_damage_basis` **之前**」移到**之后**——
>   此前先冻结、随后用未冻结的新基座覆盖，刷新（同一目标再次施加水攻/灼烧等）
>   后 `fixed_final_damage` 变为 None（实测 872 → None），之后的跳伤退回按施加时
>   快照公式重算的备用路径。冻结幂等：基座已带固定数字（预备转换继承）时不重复结算。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-27，伪报重做 + 状态目录描述更正，对应 v4.56）**：
> - `trigger_system.py`：`collect()` 与 `collect_after_damage()` 新增伪报压制过滤——被伪报的
>   指挥/被动战法所施加的状态触发（DOT 跳伤 / 休整 / 急救 / 状态驱动触发器）暂停；
> - `official_state_catalog.py`：伪报描述更正（触发不发动 + 他人施加不受影响）。
> 框架侧 `skill_trigger_system.py` 触发器停发与 `action_executor.py` 基线读取不在本文件范围。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-28，威慑重写：封禁对所有战法类型生效，对应 v4.57）**：
> - 新增 `intimidation_seal_support.py`：封禁查询支持（`effective_intimidation_keys` /
>   `is_skill_sealed` / `state_source_seals` / `iter_states_sourced_by`；来源按
>   （单位,槽位）核对、`use_source_as_actor` 场景按队伍回退定位）；
> - `intimidation_integration.py`：状态有效性适配器工厂化
>   （`make_intimidation_state_effectiveness_adapter`），在原 provider 依赖传播之外
>   新增来源封禁压制（规则 `690228_INTIMIDATION_SOURCE_SKILL_SEALED`）：被封战法
>   施加给任何人的状态暂停，威慑实例自身豁免（防镜像互封递归）；其余 adapter
>   （刚毅拒绝 / CREATE / 绑定提交 / provider 压制 / 准备打断 / 移除边界）不变；
> - `state_lifecycle_system.py`：`_event_payload` 带绑定战法（`bound_skill_id` /
>   `bound_slot`）；`_apply_intimidation_shared_foundation` 提交前快照受影响武将、
>   提交后发布"效果失效"行（BATTLE_NOTE 结构化）；`_commit_expiry_batch` /
>   `settle_action_start_lifetimes` / 单实例到期 / `remove()` 四条移除路径先快照
>   后差分，事件 payload 附 `seal_changes`（到期/净化的"效果恢复"行数据源）；
> - `trigger_system.py`：`collect()` 新增来源封禁过滤（DOT 跳伤 / 休整 /
>   状态驱动触发器暂停，与伪报过滤并列）。
> 框架侧 `skill_trigger_system.py` 触发器停发 + 状态结算暂停、`action_executor.py`
> 威慑不走同来源刷新、`report.py` 五条封禁文案不在本文件范围。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-28，无属性伤害 + 攻方属性覆盖 + 谋略公式 Intelligence 兜底放宽，对应 v4.58）**：
> - `enums.py`：`DamageType` 新增 `ATTRIBUTELESS`（无属性伤害，密计诛逆斩杀口径）；
> - `damage_system.py`：基础伤害分支新增无属性伤害（`_calculate_attributeless_base_damage`：
>   兵力 ≤2000 → 兵力/2，>2000 → ceil(log2(兵力)×100)，仅兵力伤害无属性项）；
>   `_formula_for` 对 ATTRIBUTELESS 借兵刃公式对象（保底/浮动与类型无关）；
>   `_resolve_stage11_critical` 对 ATTRIBUTELESS 返回未触发（不参与会心/奇谋）；
>   `DamageRequest` 新增 `source_offense_override`（攻方属性覆盖，attacker_attribute 落点）；
> - `stage11_state_runtime.py`：`resolve_critical` / `lifesteal_instances` 对 ATTRIBUTELESS
>   早退（会心奇谋不参与、倒戈攻心不生效）；
> - `outgoing_damage_reduction.py`：不战蚀谋"造成伤害降低"的类型白名单放开为全类型；
> - `effects.py`：`DamageEffect` 新增 `source_offense_override` 并透传；
> - `weapon_damage_formula.py` / `strategy_damage_formula.py`：`calculate()` 新增
>   `source_offense_override`（攻方属性覆盖，与 target_defense_override 对称）；
>   谋略公式攻方智力缺省检查在覆盖时不触发。
> 框架侧实时属性口径（scaling 实时化 + 世代缓存 + state_effect_gate 评估缓存 +
> builder 登记与失效钩子）、damage 动作类型集合拆分、attacker_attribute 解析、
> 未知键报错不在本文件范围。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-28，承天守护判定概率可配置，对应 v4.60）**：
> - `state_runtime_params.py`：新增 `ChengTianGuardStateParams`（字段 `chance`，
>   缺省 0.35 与旧常量一致）；
> - `damage_system.py`：删除常量 `CHENG_TIAN_GUARD_CHANCE`，谋略伤害结算改为
>   读持有者身上**生效中的**守护实例参数 `chance`（多实例取最高）掷骰——
>   修复被伪报压制的守护实例仍参与判定的旧问题；掷骰无条件消耗随机数，
>   保证不同 chance 配置下随机数序列一致。
> 框架侧 `cheng_tian_guard` 接入 effect_chance 体系（参数工厂 + 字段表 +
> `_state_params` 专属分支）不在本文件范围。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-28，破阵按次概率读实时属性 + 上下限，对应 v4.61）**：
> - `stage11_state_runtime.py`：`_pierce_chance` 的属性缩放改读**实时值**
>   （战斗登记了 `AttributeSystem` 时经框架键 `arena_attribute_system`
>   读取含状态修正的属性；未登记时回退基础值——与 v4.58 实时属性口径
>   一致），并在缩放之后执行 `chance_floor` / `chance_cap`。未配置新键且
>   属性无增减时结果与原实现一致。
> 框架侧概率类字段统一解析与求值（`battle_arena/chance.py`）不在本文件范围。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-11-29，行动开始新增流程 7 before_action_start，对应 v4.66）**：
> - `engine.py`：单位行动开始流水线在 `on_action_start_skills`（每回合类战法）
>   之后、`UNIT_ACTION_START_HOOKS_SETTLED` 屏障之前插入 `on_before_action_start`
>   调用（带与其它阶段一致的存活 / 未锁存终局守卫，`getattr` 兜底保持旧框架兼容）。
>   该阶段由框架 `SkillTriggerSystem.on_before_action_start` 提供：派发
>   `ENEMY_COMMANDER_BEFORE_ACTION`（敌军主将行动前）触发器——此前该事件在框架
>   `on_action_start_states`（到期移除之后、回合开始类战法之前）派发，追击施加的
>   控制状态（威武并昭 + 当锋摧决伪报）会形成"到期移除 → 立即重施"循环、整回合
>   压制敌方主将的回合开始类指挥/被动。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-01，BattleSystems 增加 active_skill_scheduler 槽位，对应 v4.73）**：
> - `battle_systems.py`：`BattleSystems` 新增 `active_skill_scheduler: object = field(init=False, default=None)`
>   （与既有的 `action_executor` / `skill_trigger_system` / `arena_normal_attack_system` 同款）。
>   `BattleSystems` 是 slots dataclass，框架无法动态挂属性；`force_cast` 动作（胜勇逐寇
>   "立刻发动一个主动 / 突击战法"）需要经它取调度器。`builder.build_battle` 负责赋值。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-04，铁索连环传递伤害改无来源，对应 v4.79 缺口 36）**：
> - `damage_system.py`：`DamageRequest` / `DamageResult` 新增 `sourceless` / `credit_owner`；
>   `_validate_participants` 无来源时跳过"施加者阵亡"校验；`calculate` 无来源时跳过
>   全部施加者侧步骤（会心 `_resolve_stage11_critical`、HIT 系统规则、看破
>   `_stage11_pierce_rate`、破阵 `break_formation_active` / `defense_pierce_rate`、
>   施加者进阶增伤、保底 `guaranteed_damage`、兵种克制、士气、虚弱），目标侧与伤害
>   浮动照常；`_prevented_result` 及三处 `DamageResult` 构造透传新字段。
> - `damage_rule_provider.py`：`StateDamageRuleProvider.collect` 无来源时只读目标身上的状态。
> - `stage11_state_runtime.py`：`resolve_hit` 新增 `sourceless` 参数——不读必中、不掷规避
>   （不可规避），抵御照常消耗并抵挡。
> - `chain_system.py`：`_settle_feedback` 的 lineage `physical_attacker=None`（施加者回复
>   自然归零）、`credit_owner=施加者`；请求 `sourceless=True` + `source_skill_id=施加链的战法`。
> - `damage_resolution_system.py`：`_sourceless_payload` 帮助函数；无来源伤害事件
>   `actor_id=None`、payload 带 `sourceless: true` + `credit_owner`（`DAMAGE_DEALT` /
>   `UNIT_DEFEATED` / 抵御 zero 事件 / `DAMAGE_PREVENTED` 共 6 处发布点）；
>   `commit_defeat` 的 `defeat_source_ref` 无来源时为 None。
> - 框架侧配套：`damage_rules.py` 无来源时跳过施加者侧条目（兵种克制 / 造成伤害增减 /
>   `damage_dealt_up` / 旧式 mod / 段级 final）；`report.py` 统计按 `credit_owner` 归施加者
>   名下、战报行文案逐字（用户 2026-12-04 给定）；`meters.py` 传递伤害不记累计量账本；
>   `skill_trigger_system.on_damage_dealt` 的象兵延后备注提前到来源判空之前。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-04，伤害率加成钩子（虎嗔 damage_rate_taken_up），对应 v4.79 缺口 37）**：
> - `damage_system.py`：`DamageSystem` 新增可注入的 `_damage_rate_bonus_resolver`
>   （`set_damage_rate_bonus_resolver` / `_resolve_damage_rate_bonus`，builder 装配时由框架
>   注入 `(context, request) -> float`）。三处乘法点：LIVE 路径 `scaled_damage =
>   original × (coefficient + bonus)`（`snapshot_only=True` 的冻结快照**不计**加成，否则
>   DOT 冻结一次、跳伤结算一次双重放大）；冻结数字结算路径（`FROZEN_APPLICATION` 且
>   `fixed_final_damage` 非空）按**烘焙系数** `frozen_basis.coefficient` 重放
>   `× (bake_coef + bonus) / bake_coef`（settle_dot 一次结算 N 跳时 `request.coefficient`
>   是 N×系数，不能用 request 系数）；冻结 facts 重算路径按跳数同倍放大 bonus。
> - 框架侧：`damage_rules.make_damage_rate_bonus_resolver(systems)` 遍历目标身上生效中的
>   特殊状态求和 `damage_rate_taken_up` 效果的 rate（有效性策略与 `damage_taken_up` 同一套）；
>   `builder.build_battle` 注入。语义（用户 2026-12-03/04 口径）：与伤害率**加减**后统一
>   缩放，再照常乘会心 / 增减伤，不进增减伤池；缺省不限伤害类型（无属性伤害有伤害率，
>   同样生效）；层数实时读。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-06，实时属性明文存储 + 龙胆首层固定增量，对应 v4.87）**：
> - `unit.py`：`UnitRuntime` 新增字段 `realtime_attributes: dict[str, float] | None`
>   （缺省 None = 未初始化；kw_only、repr=False）。框架 `attribute_store.py` 在每次
>   状态增删改后全场重算写回；战斗结束清场后回 None（回落现算 = 面板值）。
> - `attribute_system.py`：`_get` 开头直读存储——`store = getattr(unit,
>   "realtime_attributes", None)`，`isinstance(store, dict) and attribute in store`
>   时返回 `float(store[attribute])`；否则走原有现算路径（引擎直连用例不受影响）。
> - `state_modifiers.py`：`modify_attribute` 的 attribute_up 分支在按
>   `rate × base_value` 求值前优先读效果级 `fixed_deltas`（属性名小写 → 固定增量
>   元组）——非空时 `percent_total += dict(fixed).get(wanted, 0.0)` 并跳过该效果的
>   rate 求值（龙胆首层快照口径：后续层复制首层固定值，不随基数变）。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-06，治疗转移溯源，对应 v4.88）**：
> - `recovery_system.py`：①`RecoveryRequest` 新增可选字段
>   `transfer_skill_id` / `transfer_source_id` / `transfer_state_id`
>   （`__post_init__` 经 `_validate_optional_id` 校验）——由
>   `_resolve_healing_transfer` 在递归派发时写入（转移状态实例的施加者
>   与施加战法）；②`_resolve_healing_transfer` 的 entries/routes 携带
>   来源三元组（独立 `healing_transfer_rate` 参数与特殊状态
>   `healing_transfer` 效果两路都带）；③转移递归派发透传三字段；
>   ④`TROOPS_RECOVERED` / `RECOVERY_PREVENTED` payload 输出三键；
>   ⑤`RecoverySystem.__init__` 新增可注入回调 `_transfer_resolved_hook`
>   ——转移子治疗走内层递归 `self.resolve`、不经框架观察器包装，引擎在
>   每个转移子请求结算后回调 `hook(context, request, result)`（builder
>   经 `recovery_observer.install_heal_tracking` 注入
>   `observer._observe_transfer`，框架按转移战法施加者记账）。升级引擎后
>   需重新应用本批补丁。

> **本地修改（2026-12-13，恐惧重分类，对应 v4.97）**：
> - `official_state_catalog.py`：`OfficialStateId` 枚举加入 `FEAR = "fear"`（框架 v4.92 引入的状态纳入官方枚举，供下列两清单引用）。
> - `gang_yi_integration.py`：`GANG_YI_NEGATIVE_STATE_IDS` 加入 `fear`——刚毅的负面范围含恐惧：敌方施加恐惧可被刚毅拦截（`GANG_YI_PROTECTION`）、刚毅施加时净化已身恐惧（`GANG_YI_PURGE`）。
> - `insight_integration.py`：`INSIGHT_PROTECTED_STATE_IDS` 加入 `fear`——洞察的保护/净化范围含恐惧（施加时净化已身恐惧，`INSIGHT_PURGE`）。
> 同批框架侧（不在本文件范围）：`removability.py` 的 `state_side("fear")` 返回 debuff、框架 `CONTROL_STATE_IDS` 加入 `fear`。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-07，行动开始事件前移，对应 v4.90）**：
> - `engine.py`：单位行动开始管线里 `UNIT_ACTION_STARTED` 事件移到 `_convert_prepared_states` / `mark_action_start` **之前**发布——战报的「X 开始行动」小节标题在前，预备转换 / 到期等结算行随后。该事件全库仅 `report.py` 渲染消费，不影响任何结算顺序（convert → mark_action_start 相对顺序不变，持续窗口仍按“持有者本回合尚未行动”计算）。
> 同批框架侧（不在本文件范围）：`report.py` 状态施加来源前缀「由于{携带者}的【{战法}】的作用」、简版隐藏未发动行。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-07，恐惧状态归类，对应 v4.92）**：
> - `state_classification.py`：引擎侧硬控制清单 `CONTROL_STATE_IDS` 加入 `fear`——`is_control_state` 为真，供 `CONTROLLED_ENEMIES` 等目标判定与状态信息里的 `is_control` 标记。恐惧的压制判定本身在框架 `battle_arena/fear.py`，引擎无其它改动。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-12，队伍文件批次，对应 v4.96）**：
> - `stage9_state_params.py`：`DamageShareStateParams` 新增可选字段
>   `weapon_share_reduction: ExactRatio | None = None`（0–1，肉身铁壁
>   「承担的兵刃伤害额外受统率影响降低」，施加时由框架按施加者属性
>   冻结写入；`__post_init__` 校验类型与区间）。
> - `damage_system.py`：最终减伤阶段的 damage_share 条目构造处，持有
>   `weapon_share_reduction` 且 `request.damage_type is DamageType.WEAPON`
>   时把拆分比例折算为 `ratio × (1 − reduction)`（其余伤害类型不变；
>   分担量经 pre_shared 传给分区规划，规划沿用已拆值不再二次折算）。
> - `normal_attack_system.py`：①`execute(..., ignore_controls: bool = False)`
>   ——跳过震慑/缴械准入检查（决斗途中双方不受控制；缺省 False 不影响
>   现有调用）；②新公开方法 `execute_forced_single_attack(context, actor,
>   target_id)`——对指定目标的单发普攻（构造 `TargetResolutionResult`
>   锁定互指目标、绕过控制、不编排连击，保留规避/抵御/伤害管线/
>   NORMAL_ATTACK 事件，群攻与突击照常触发）——`battle_arena` 的
>   `duel` 动作（天下无双）逐交锋调用。升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-17，ST武将批次，对应 v5.08；其中 share_damage_types
> 三处于同日 v5.09 批移除）**：
> - ~~`stage9_state_params.py`：`DamageShareStateParams` 的
>   `share_damage_types` 字段~~（v5.09 移除——舍身卫主改护卫后引擎回归
>   干净，git 历史留档）。
> - ~~`damage_system.py` / `damage_partition_system.py` 的类型过滤~~
>   （v5.09 移除，同上）。
> 升级引擎后无需重放本批（已全部撤销）。

> **本地修改（2026-12-17，护卫状态批次，对应 v5.09）**：
> - `stage11_state_runtime.py`：`resolve_hit(..., *, phase="full" |
>   "evasion" | "no_evasion")`——`evasion` 只做 sure_hit + 规避掷点后
>   返回未阻止结果；`no_evasion` 跳过规避掷点、抵御照常；`full` 维持
>   原行为（cleave_derived 等其余调用方零变化）。
> - `damage_system.py`：新增 `set_damage_target_redirector(fn)` 注入点
>   （builder 装配时注入 `make_escort_damage_redirector`）；
>   `calculate()` 命中块两段编排实现「规避 → 护卫 → 抵御」防御顺序：
>   ① `resolve_hit(phase="evasion", 原目标)` 掷规避（规避成功则无伤害
>   事件、护卫不参与）；② 规避失效后咨询重定向器——护卫有效则以
>   `replace(request, target_id=护卫来源)` **递归调用 `calculate()`**
>   （`_escort_consumed=True` 保证单跳；转移视作一次新的伤害事件，
>   对护卫来源重新走完整防御判定与结算）；③ 护卫无效则
>   `resolve_hit(phase="no_evasion", 原目标)` 抵御照常。无护卫时两段
>   合计与原单次 `full` 的 RNG 消费逐位一致（parity 金样零变化验证）。
>   快照（snapshot_only）不转移。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-17，率土战法批次，对应 v5.10）**：
> - `stage11_state_params.py`：`EvasionStateParams` 新增可选字段
>   `consume_on_hit: bool = False`（一次性规避标记）。
> - `stage11_state_runtime.py`：`resolve_hit` 规避段收集
>   `consume_on_hit=True` 的实例，**掷点完成后（无论规避成败）逐个
>   移除**（走 `_consume_resistance` 同款 lifecycle.remove("CONSUMED")
>   通道）——垒实迎击「下次受到伤害时有50%概率规避、必定消耗」口径。
>   必中 / 无来源 / no_evasion 阶段不掷点也就不消耗（保留到下次）；
>   无 consume_on_hit 实例时行为与 RNG 零变化（parity 金样不动）。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-18，ST武将批次二，对应 v5.11；派发时点已于同日
> v5.12 批前移，见下）**：
> - `events.py`：`EventType` 新增 `BEFORE_DAMAGE`（伤害前事件）。
> - `damage_system.py`：`calculate()` 派发 `BEFORE_DAMAGE`（payload 含
>   `damage_type` / `source_type` / `source_skill_id` / `source_state_id` /
>   `is_periodic`）；FROZEN_APPLICATION（dot）路径同口径派发——用户口径
>   「造成/受到伤害前」含持续伤害。无订阅者时零 RNG 消费（parity 金样
>   零变化验证）。

> **本地修改（2026-12-18，伤害流程改造，对应 v5.12）**：
> - `damage_system.py`：**BEFORE_DAMAGE 派发点前移**——从命中判定后、
>   公式解析前，移到参与者校验后、一切防御判定（免疫 prevention/会心/
>   命中/规避/护卫转移/抵御）之前（用户口径：规避是规避伤害，得先有
>   「受到伤害前」；造成伤害前 ≡ 受到伤害前，同一次派发由框架拆双视角）。
>   被规避或被转移的攻击同样先派发；护卫递归重入 calculate 对护卫者
>   再派发（原目标与护卫者各一次）。dot 路径统一：删除
>   `_calculate_frozen_application` 内部派发，`is_periodic` 改按
>   `calculation_basis is FROZEN_APPLICATION` 判定（其规避/抵御在调用方
>   stage11 已先行）。`snapshot_only` 纯预演不派发（不变）。
> - `damage_system.py`：`DamageResult` 新增字段 `redirected_to:
>   str | None = None`——护卫递归返回值经 `replace(result, redirected_to=
>   护卫者id)` 标记（转移 = 新伤害事件，本结果即对护卫者结算）。
> - 普攻层（框架 `active_skills.py._normal_attack_hit`）据此判定
>   「原目标未命中」：转移后突击与普攻命中后事件一并不触发（普攻事件
>   在转移时结束，伤害层事件照常）——区别于援护（目标解析层改目标，
>   突击照发打援护者）。
> - 护卫施加限制（框架 `reapplication.py`，非引擎）：正在给他人当护卫
>   的单位不可被施加护卫（`ESCORT_SOURCE_PRESENT`，含失效中实例、
>   与 ONCE 同口径）。
升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-19，特殊基础伤害统一改版，对应 v5.13）**：
> - `stage10_state_params.py`：`FrozenContinuousDamageBasis` 新增可选字段
>   `base_damage_at_application: float | None = None`——施加时刻按双方
>   实时属性/兵力跑基础公式得出的基础伤害数值（不含乘区与战法系数）；
>   None 时 tick 退回 LIVE 公式实时计算。
> - `damage_system.py`：新增公共方法 `calculate_base_damage(context,
>   request) -> float`（validate → collect rules → formula_policy resolve →
>   按 damage_type 调 weapon/strategy/attributeless 基础公式段），供施加
>   方在施加时刻记录基础伤害数值。
> - `damage_system.py`：**FROZEN_APPLICATION 结算路径整体退役**——
>   `_calculate_frozen_application` 与 `_calculate_base_damage_from_frozen_
>   facts` 删除；枚举与 `frozen_basis` 字段保留（快照载体），构造
>   FROZEN_APPLICATION 请求直接 raise。dot tick 改走 LIVE 管线 +
>   `fixed_base_damage=base_damage_at_application`（复用既有「固定基础
>   伤害」通道，跳过属性/兵力/等级公式直接进乘区；乘区全实时）。
>   `is_periodic` 判定改按 `source_type is CONTINUOUS`（v5.12 的
>   BEFORE_DAMAGE 派发语义不变，dot 照常派发）。
> - `damage_system.py`：`_resolve_stage11_critical` 删「CONTINUOUS 恒
>   False」与 FROZEN locked_crit_context 分支——**dot tick 可会心/奇谋**
>   （实时掷施加者的会心状态；ATTRIBUTELESS 恒 False 保留）。
>   `_validate_participants` 放宽：`fixed_base_damage is not None` 的 LIVE
>   请求跳过攻方存活校验（阵亡施加者的 dot 照常结算，其会心状态读
>   不到 = 不会心）。
> - `damage_system.py`：`_calculate_attributeless_base_damage` 改为
>   `WeaponBaseDamageFormula.troop_damage(troops) × 2`（废弃独立兵力
>   公式，复用正常兵力伤害项后翻倍）。
> - `continuous_damage_basis_producer.py`：`freeze_final_damage` 改名
>   `freeze_base_damage`——调 `calculate_base_damage` 记录基础伤害数值，
>   不再烤终段数字；施加时一次性会心掷点（locked_crit_context）与
>   来源侧修饰计划锁定（locked_modifier_plan）退役，全部改 tick 实时。
> - `cleave_derived_damage_system.py`：派生伤害从手搓管线（只掷规避/
>   抵御、绕过乘区）改为构造 `DamageRequest(fixed_base_damage=
>   floor(主目标实际损兵×ratio), source_type=NORMAL_ATTACK)` 走完整
>   `calculate`（防御链 + 乘区 + 会心 + 分区/扣兵/事件/aftermath），
>   结算目标跟随 `result.target_id`（支持护卫转移）；构造函数注入
>   `damage_system`。
升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-19，事件与伤害流程完善，对应 v5.14）**：
> - `damage_system.py`：**护卫转移前移到伤害流程入口**。`calculate()` 改为
>   薄包装——非 `snapshot_only` 时先咨询 `_target_redirector(context,
>   request)`（带 `stat_source_id` 的请求按来源身份咨询），命中则把请求的
>   `target_id` 换成护卫来源后调 `_calculate_flow`，返回值统一
>   `replace(result, redirected_to=护卫来源)`（v5.12 的「转移后突击 / 命中后
>   不触发」判定不变）。原流程体更名 `_calculate_flow`：删除「规避 → 重定向
>   → 递归 → no_evasion」两段编排与 `_escort_consumed` 参数，改为单次
>   `resolve_hit(phase="full")`——`BEFORE_DAMAGE`、免疫、会心、规避、抵御、
>   公式、结算只对护卫来源走一遍；原目标不掷规避、不派发伤害前。`resolve_hit`
>   的 `phase` 参数保留（其他调用方与测试用缺省值）。
> - `normal_attack_system.py`：普攻 fact 的目标、群攻锚点与引擎反击判定由
>   `actual_target_id`（原目标）改为 `damage.target_id`（实际承伤者）——
>   原目标未受伤不再反击，群攻锚在护卫来源上。
> - `cleave_derived_damage_system.py`：`_event` 新增关键字参数
>   `target_id=None`，群攻派生的事件目标与兵力快照改用 `result.target_id`
>   （跟随护卫转移）。
> - `provocation_integration.py`：混乱压过挑拨——删除要求
>   `restriction_keys` 带 `CONFUSION_CONTROLS_TARGET_DECISION` 标记的判定
>   （该标记从未被生产代码写入，等同死码），改为直接查施放者是否处于生效
>   中的混乱（`has_effective(CONFUSION)`）。
> - `events.py`：仅更正 `BEFORE_DAMAGE` 注释（目标确定后、防御判定前；
>   护卫转移在它之前），无代码变化。
> 引擎反击状态（`counterattack`）库内不可配置，反击跟随点只有代码审读、
> 未单测。
升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-26，装备特技槽位与伪报豁免，对应 v5.33）**：
> - `skill_runtime.py`：`SkillSlot` 槽位域由 {0, 1, 2} 扩为 {0, 1, 2, 3, 4}，
>   新增 `EQUIPMENT_1 = 3` / `EQUIPMENT_2 = 4`——装备特技（穿戴装备带来的
>   PASSIVE 等额外战法，由框架 `builder._register_skills` 经
>   `GeneralConfig.equipment_skills` 注册）占用这两个槽，不占框架战法槽。
> - `trigger_system.py`（顶部新增 `from .skill_runtime import SkillSlot`）：
>   `_state_suppressed_by_false_report` 新增装备槽豁免——状态来源槽位为
>   `EQUIPMENT_1/2` 时不受伪报压制（用户裁决：特技不受伪报影响）；
>   DOT 跳伤 / 休整 / 急救 / 状态驱动触发的既有判定不变。
> - `false_report_integration.py`（顶部新增 `from .skill_runtime import SkillSlot`）：
>   新增常量 `FALSE_REPORT_EXEMPT_SKILL_SLOTS`；
>   `make_false_report_source_effectiveness_adapter` 对来源槽位为装备槽的
>   状态提前返回无压制；`make_false_report_provider_suppression_adapter`
>   对槽位为装备槽的战法（`runtime.skill_slot`）提前返回无压制
>   （静态贡献与发动准入都不受伪报影响）。
> - 其余对 `SkillSlot(int(...))` 的既有消费点（`intimidation_seal_support` /
>   `meters` / `SkillRuntimeRegistry` 等）按 IntEnum 值域工作，扩域后无需
>   改动；框架侧配套（`battle_arena/skill_trigger_system.py` 的两处伪报
>   停发豁免、`builder._SLOTS` 扩为五槽）不在本文件范围。
升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-26，装备特技槽扩容 / 威慑排除装备槽 / 破坏封印装备槽，对应 v5.34）**：
> - `skill_runtime.py`：`SkillSlot` 槽位域由 {0..4} 扩为 {0..10}——新增
>   `EQUIPMENT_3..EQUIPMENT_8 = 5..10`（每将 4 件装备 × 每件 2 特技，共
>   8 个引擎装备槽）；新增模块级 `EQUIPMENT_SKILL_SLOTS`（frozenset，8 槽
>   唯一事实源）与 `is_equipment_slot(value)`（接受 SkillSlot / int，其它
>   类型 → False）——判定"是否装备槽"一律走它，不再写死槽位。
> - `trigger_system.py`（顶部 import 改为
>   `from .skill_runtime import is_equipment_slot`）：`_state_suppressed_
>   by_false_report` 的装备槽豁免改用 `is_equipment_slot(来源槽位)`——
>   原来写死 EQUIPMENT_1/2，扩槽后 EQUIPMENT_3..8 来源的状态会被误判为
>   受伪报压制。
> - `false_report_integration.py`（顶部 import 改为
>   `from .skill_runtime import EQUIPMENT_SKILL_SLOTS, is_equipment_slot`）：
>   `FALSE_REPORT_EXEMPT_SKILL_SLOTS` 改为 `EQUIPMENT_SKILL_SLOTS` 的别名
>   （常量保留兼容）；`false_report_source_effectiveness_adapter`（来源
>   状态豁免）与 `false_report_provider_suppression_adapter`（provider
>   渠道豁免）两处判定改走 `is_equipment_slot(...)`，原因同上。
> - `intimidation_integration.py`（import 增 `is_equipment_slot`）：
>   `intimidation_eligible_provider_pool` 枚举可封池时跳过装备槽——用户
>   裁决「威慑不影响装备特技，只封印武将战法」，可封范围 =
>   INHERENT / LEARNED_1 / LEARNED_2（`resolve_source_provider_keys` 的
>   `(0, 1, 2)` 回退扫描保持不变）。
> - `intimidation_seal_support.py`（新增破坏封印装备槽，用户裁决：装备
>   的加成不能被驱散，只能被破坏禁用）：①新增 `EQUIPMENT_DISABLE_STATE_ID`
>   与 `equipment_disabled(context, policy, owner_id)`（持有者身上是否有
>   生效中的破坏实例）；②`is_skill_sealed` 对装备槽槽位改判破坏（威慑
>   可封池不含装备槽，两条封印来源互不重叠）；③`state_source_seals`
>   对「来源槽位是装备槽且来源单位被破坏」的状态实例追加返回来源单位
>   身上的破坏实例作压制原因（结构与威慑封印一致：消费方按
>   instance_id + 生效代次跟踪，破坏解除/到期后自动恢复；引擎侧经
>   `make_intimidation_state_effectiveness_adapter` 生效——装备特技施加
>   的属性增益 / DOT 等随之暂停，框架侧经 `_instance_sealed_by_intimidation`
>   生效——藏器待时转化 / 虎嗔 / dot_penalty / states_while_state / 锦囊
>   等行动开始结算暂停）。递归守卫沿用既有 `_intimidation_seal_guard`。
> 框架侧配套（不在本文件范围）：`builder._SLOTS` 扩为 11 槽、
> `config.MAX_EQUIPMENT_SKILLS = 8`、`equipment.load_skill_defs` 分批加载
> （主文件 + `equipment_skill_defs_batch*.json` 合并）、
> `skill_trigger_system` 伪报豁免两处改 `is_equipment_slot` + `_fire` 内
> 破坏闸门（只对装备槽；出战报提示「因为{武将名}处于破坏状态，{特技名}
> 无法发动」，独立去重集合 `arena_sabotage_notes`）、
> `state_mutation.intrinsic_removable` 对「装备槽来源且对该持有者是增益」
> 的状态强制不可移除（与缘分同待遇，不看定义里的 `removable`；施加到
> 敌军的负面状态不受此限）。
升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-26，v5.35 第二波七包引擎改动，逐条以
> `git diff 1705834..HEAD -- battle_arena/sgs_v2` 为准）**：
> - `intimidation_seal_support.py::resolve_source_provider_keys`：认
>   `equipment:` 前缀来源——无 runtime 的纯装备来源（装备阶段属性状态，
>   `source_skill_id = equipment:<item_id>`）直接合成 provider 键，破坏
>   生效时装备属性状态与装备特技一起封印、解除后恢复（对应 P1）。
> - `unit.py`：`UnitRuntime` 新增 `charisma` / `politics` 两个可选字段
>   （非负校验随既有字段）——政治 / 魅力属性效果的载体（对应 P1 第二轮
>   返工：状态照常建、读取 = 基值 + 生效中状态合计，框架侧
>   `panel_attributes.py` 拉取）。
> - `state_lifetime.py`：`StateLifetimeDomain.HOLDER_ACTION_END` +
>   `holder_action_end()`（到持有者本人行动结束到期的新生命周期锚点，
>   奸雄口径）（对应 P3）。
> - `state_lifecycle_system.py`：`apply` 新 kwarg `expires_action_end`、
>   新增 `settle_holder_action_end` 结算（对应 P3）。
> - `engine.py`：`UNIT_ACTION_END` 段结算 `HOLDER_ACTION_END` 生命周期
>   （对应 P3）。
> - `effects.py`：`ApplyStateEffect.expires_action_end`（对应 P3）。
> - `effect_executor.py`：透传 `expires_action_end`（对应 P3）。
> - **`damage_system.py`：BEFORE_DAMAGE 事件派发前移到规则收集之前**
>   （对应 P3，超授权范围、主会话裁定接受）——「造成 / 受到伤害前」
>   触发器施加的状态现在参与当次伤害，此前只能影响下一次（龙骧 +10%
>   因此才能落进首击）；伤害流程既有测试（v512 / v514 / 护卫重定向 /
>   伤害公式）与全量均无回归。
> - `stage11_state_params.py`：新增两个参数类常量（`arena_flat_reduction`
>   点数减伤、`arena_strategy_immunity` 谋略概率免疫）（对应 P4）。
> - `stage11_state_runtime.py::resolve_hit`：新参 `damage_type`——谋略
>   伤害掷 `arena_strategy_immunity`（荣光，与规避同待遇：必中 / 洞察
>   压制规避时不生效）；`resolve_critical`：奇谋分支乘
>   `arena_strategem_damage_up`（长虑 ×1.10）、逐实例按获得回合衰减
>   `CriticalStateParams.round_decay`（玉玺曲线）（对应 P4 / P7）。
> - `damage_system.py`：伤害调用点传 `damage_type`（对应 P4）。
> - `received_recovery_modifier.py`：施疗侧 `runtime_source_recovery_bonus`
>   （扶危 ×1.06）（对应 P4）。
> - `state_modifiers.py`：注册新参数类 + 冲突规则（对应 P4）。
> - `stage9_state_params.py`：`CounterStateParams` 新增 `rate`（反击伤害
>   率，可 >1）与 `max_triggers`（最多生效次数）（对应 P6）。
> - `counter_system.py`：`_consume_trigger`——反击实际造成伤害后扣减
>   次数、扣尽移除状态（灼裂「最多生效 2 次」）（对应 P6）。
> - `stage11_application_policy.py`：`_MUTABLE` 加 COUNTERATTACK（反击
>   次数扣减的授权闸门，不加则灼裂第二次反击崩溃；P6 越界、主会话
>   认可）（对应 P6）。
> - P2 / P5 零改动。
> 框架侧配套（不在本文件范围）：`builder.py` 装备阶段处理器（战前顺序
> 被动 → 装备 → 缘分 → 阵法 → 兵种 → 指挥、三句战报）、新模块
> `panel_attributes.py` / `unit_labels.py`、`web_data.py` 的
> `equipment_loadout` 通道与 `yellow_turban` 透传、`config.py` /
> `action_executor.py` / `custom_skills.py` / `scaling.py` / `damage_rules.py`
> / `activation_rules.py` / `recovery_system.py` / `skill_trigger_system.py`
> / `state_uses.py` / `state_chance.py` / `jin_nang.py` 的定点扩展；
> `register_state_modifier` 只对登记之后的施加生效。
升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-27，v5.38 进阶与回复批次，逐条以
> `git diff 4935d7f..HEAD -- battle_arena/sgs_v2` 为准）**：
> - `unit.py`：`UnitRuntime` 新增 `collection_skin` / `dynamic_skin` 两个
>   可选布尔字段（kw_only，bool 校验同 `military_books_active`，缺省
>   False）与只读属性 `effective_advancement_stars`（= 进阶数 + 典藏 +1
>   + 动态 +1，上限 7；`advancement_stars` 本身仍 0–5、含义不变），以及
>   鸭子兼容模块函数 `effective_advancement_stars(unit)`（无新字段的
>   鸭子对象回落 `advancement_stars`）（对应 R4 / R6）。
> - `damage_system.py`：`_advancement_out_multiplier` /
>   `_advancement_in_multiplier` 改用有效进阶数（R4）；`_frozen_advancement_
>   out_multiplier` 合并冻结的皮肤增量取幅度。
> - `stage10_state_params.py`：`FrozenSourceFormulaFacts` 新增
>   `source_skin_advancement_stars_at_application`（0–2，缺省 0）——施加
>   时冻结典藏 / 动态增量，纯进阶数字段保持 0–5 原口径（既有构造方与
>   用例行为不变；选「新增字段」而非「放宽原字段上限」以保持语义与
>   向后兼容，对应 R4）。
> - `continuous_damage_basis_producer.py`：施加时冻结皮肤增量（跳伤的
>   进阶增伤按施加时有效进阶数）。
> - `after_damage_support.py` / `periodic_team_support.py` /
>   `state_lifecycle_system.py`：治疗公式的进阶乘区
>   `(1 + n × 0.02)` 改用有效进阶数（受击后支援取 provider、奇偶回合
>   支援取 performer、急救 / 休整施加时冻结取施加者）（对应 R3 / R4）。
> 框架侧配套（不在本文件范围）：`builder.py` 构造 `UnitRuntime` 时传入
> 皮肤标记（`SKIN_FLAGS_KEY` 照旧供战法来源加成）、`action_executor.py`
> `_execute_recovery` 回复率公式带进阶乘区、`skill_trigger_system.py`
> 击其惰归分支回血 / 锦囊主将治疗 / 回元累计受击回血三处带进阶乘区
> （进阶分别取状态来源 applier / 状态来源 source / 持有者 target 自身）。
升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-28，虚弱失手概率，对应 v5.39 P2）**：
> - `stage11_state_params.py`：新增 `WeaknessStateParams`——`Stage11TimedFlagParams`
>   的子类，仅多一个 `block_probability: float = 1.0` 字段（`__post_init`
>   先走父类校验、再 `validate_probability` 夹 0-1）。父类本身未加字段：
>   共用它的 first_strike / ambush / sure_hit / defense_pierce /
>   healing_ban 与未写键的 weakness，参数对象、`asdict` 事件载荷与旧版
>   逐字节一致；只有框架侧声明了 `block_probability` 的虚弱实例才换用
>   新类（isinstance 按父类匹配，状态目录 `runtime_params_type`、
>   `state_transfer_support` 的转移重置分支均不变）。
> - `stage11_state_runtime.py`：`Stage11StateRuntime` 新增
>   `weakness_blocks(context, source_id)`。无虚弱实例返回 False；首实例
>   参数无 `block_probability`（旧版参数类）返回 True（两者都零随机
>   消耗，与旧 `weakness_active` 行为完全一致）；带概率时多实例取第一
>   个有效实例（`effective_instances` 按 applied_round / instance_id
>   排序，与恐惧 / 缴械「首实例」口径一致，不叠乘），经 `_roll`：
>   ≥1.0 恒归零、≤0 恒不归零（零随机消耗），否则掷
>   `context.random.chance`。`weakness_active` 原样保留。
> - `damage_system.py`：伤害管线虚弱归零分支的判定由 `weakness_active`
>   （持有即恒归零）换成 `weakness_blocks`（按概率）。归零判定范围不变：
>   仍只在非 sourceless 请求上判定（普攻 / 战法伤害 / 持续伤害跳伤 /
>   立即结算等有来源伤害都经过，无来源伤害不经过），归零后的
>   `zeroed_by = "weakness"` 事实与战报文案不变。
> - 随机流影响：不写新键时逐字节不变（对照实测 28 份战报 / 状态快照
>   md5 一致）；写 `block_probability` 且 0 < p < 1 时，持有者每次伤害
>   结算在虚弱分支多消耗一次 `random.random()`，其后随机流相应平移
>   （新键语义本身）。p = 0 / 1 不消耗随机数。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2026-12-29，持续伤害冻结数值 + 虚弱判定时机，对应 v5.40）**：
> - `stage10_state_params.py`：`FrozenContinuousDamageBasis` 新增四个带
>   默认值的字段——`tick_damage_at_application`（施加时冻结的完整单跳
>   数值）、`pierce_rate_at_application`（施加时对目标侧最终减伤的看破
>   穿透率）、`critical_at_application` / `critical_state_id_at_application`
>   （施加时判定的会心/奇谋结果）；`base_damage_at_application`（v5.13）
>   保留作回退。校验同 DamageRequest 同名字段。
> - `damage_system.py`：
>   - `DamageRequest` 新增 `frozen_tick_damage` / `frozen_pierce_rate` /
>     `frozen_critical_triggered` / `frozen_critical_state_id`；带
>     `frozen_tick_damage` 的请求与 `fixed_base_damage` 同款跳过攻方存活
>     校验；字段为 None 时走现有路径，行为不变。
>   - 新增 `freeze_continuous_damage(context, request, *, formula_context)`
>     零副作用入口：以持续伤害身份按施加时状态走「基础公式 → 普通池
>     （会心增伤并入）→ 进阶 + 保底 → 虎嗔/系数 → 士气/克制 → 攻方最终
>     增减伤（clamp ≥0.1）」到持有者最终减伤之前为止；不派发事件、不
>     消费状态、不掷浮动、不判虚弱。公式段抽成 `_resolve_formula_lane` /
>     `_pre_final_arithmetic` / `_outgoing_final_multiplier` 与
>     `_calculate_flow` 复用（逐语句一致，`snapshot_only=True` 语义不变）。
>   - `_calculate_flow` 新增「带冻结数值」分支：跳过公式、普通池、进阶、
>     保底、虎嗔、系数、士气、克制与随机浮动；最终阶段 contributions 只
>     保留 `_TARGET_SIDE_FINAL_KINDS` 四类条目 + 本地警戒/分担，穿透用
>     冻结值；会心不掷、取冻结结果；`base_damage`/`scaled_damage` 填冻结
>     数值，`calculation_basis` 仍为 LIVE_RUNTIME。
>   - 防御判定改三步：`resolve_hit(phase="evasion")`（必中 + 规避掷点 +
>     谋略概率免伤）→ 虚弱判定（`weakness_blocks`，非 sourceless）→
>     `resolve_hit(phase="no_evasion")`（抵御）。虚弱归零提前到伤害计算
>     之前：归零不消耗抵御层、不掷随机浮动；结果形态不变（prevented=
>     False、final_damage=0、`zeroed_by_state_id="weakness"`、DAMAGE_DEALT
>     照发、附加动作照常）。`snapshot_only` 预演不在三步段内，仍在原
>     位置按 v5.39 语义判虚弱（随机流与旧快照逐位一致）。新增
>     `_weakness_zeroed_result` 构造归零结果（base/scaled 无计算值：
>     带冻结数值填冻结数值、否则 0；下游无逻辑依赖，仅事件载荷）。
> - `continuous_damage_basis_producer.py`：`freeze_base_damage` 扩展为
>   同时产出冻结单跳数值、看破穿透率与会心结果（会心判定一次，公式
>   上下文用 capture 锁定的那份，不重掷破阵按次概率）；失败逐级退回
>   v5.13 基础值通道 / 未冻结 basis。
> - `state_lifecycle_system.py`：`_freeze_continuous_params` 幂等判断改看
>   `tick_damage_at_application`（apply / refresh / 预备载荷同口）。
> - `trigger_system.py`：`_intents_for_state` 的 stage10 DOT 跳伤请求带
>   冻结数值四字段；basis 无冻结数值时回退 v5.13 `fixed_base_damage`
>   路径；旧 stage7 `PeriodicDamageStateParams` 不变。
> - `effects.py`：`DamageEffect` 同名四字段并在 `to_request` 透传。
> - 随机流影响：持续伤害每跳不再掷会心与浮动（各少一次），施加时可能
>   多掷一次会心（施加者带概率在 (0,1) 的会心/奇谋状态时）；发生过虚弱
>   归零的对局不再消耗浮动掷点、带 `block_probability` 的虚弱掷点位置
>   前移——这些对局的后续随机流平移。
> 升级引擎后需重新应用本批补丁。

> **本地修改（2027-01-01，挑拨候选不足与重施规则，对应 v5.41）**：
> - `provocation_integration.py`：
>   - 目标策略适配器删除「`CHOOSE_N` 且 `len(raw_candidate_ids) < requested_count`
>     → UNSUPPORTED」分支（2026-11-16 用户口径废除 BU-P09「候选不足即拒绝」时
>     此处漏改；库内零挑拨使用从未触发，v5.41 seed 146 挑拨 + 五兵之烈候选
>     不足复现 `ValueError: unsupported Skill target-policy boundary`）。删除后
>     落到常规返回 `required_target_ids=(source_id,), preserve_cardinality=True`，
>     数量由基类回落到存活候选数（候选只剩施加者 → 目标 = [施加者]；候选
>     2 人而战法要 3 人 → [施加者 + 随机 1 人]）。
>   - 多实例防御改取最近施加：`len(active) != 1 → UNSUPPORTED` 分支删除，
>     改 `max(active, key=application_sequence)` 取最近施加的生效实例的施加者
>     （旧存档 / 测试构造的多实例不再崩溃）。
>   - 常量 `PROVOCATION_CHOOSE_N_INSUFFICIENT_RULE_ID` 删除（全库无引用）、
>     `PROVOCATION_MULTISOURCE_BOUNDARY_RULE_ID` 删除（同）；`PROVOCATION_
>     REAPPLICATION_BOUNDARY_RULE_ID` 的值改为
>     `690108_PROVOCATION_REAPPLICATION_REJECTED`（金样无引用，安全）。
>   - `provocation_conflict_adapter` 改为明确决策（2027-01-01 用户裁决）：
>     目标已有挑拨实例（任何来源，含被伪报 / 威慑压制中的）且新施加来源
>     不同（或多实例）时——施加声明 `refreshable`（查框架声明登记表
>     `arena_reapply_declarations`）→ `REPLACE` 最近施加实例（旧实例移除、
>     新实例生效，施加者 = 新来源、时长按新施加计）；未声明 →
>     `REJECT_CONFLICT`。同来源单实例返回 None，沿用既有刷新路径
>     （虎踞零陵 `STATE_REFRESHED` 行为不变）。注意：框架 JSON 施加路径在
>     进入引擎 conflict 决策之前已由 `reapplication.reapply_blocked` 先行
>     拒绝 / 放行，引擎侧决策主要覆盖引擎原生施加路径。
> - `battle_arena/action_executor.py`（框架）：`_execute_state_on_target`
>   新增挑拨特例——目标已有挑拨实例（`states.find`，含压制中）且存在
>   他源实例时：声明 `refreshable` → 经 `state_lifecycle_system.remove`
>   移除他源实例后照常施加（覆盖）；未声明 → 防御性 return（正常已被
>   `reapply_blocked` 以 `REAPPLY_ALREADY_HELD` 拒绝，句式不变）。同来源
>   单实例不进特例，走既有同来源刷新。
> - 行为变化：挑拨满足「一个目标任意时刻至多一个实例」；候选不足回落
>   不再崩溃；跨来源覆盖后战报为 `STATE_REMOVED`（旧实例）+
>   `STATE_APPLIED`（新实例，施加者 = 新来源）；无 `refreshable` 的
>   再施加保持 `STATE_APPLICATION_REJECTED`（`REAPPLY_ALREADY_HELD`）。
> 升级引擎后需重新应用本批补丁。


`tools/normalize_data.py` 只生成 `data/generals.json`、`skills.json`、`test_generals.json`、
`test_skills.json`、`bonds.json`、`meta.json`，不会覆盖 `data/normal_attack/`。

## 加载顺序

`battle_arena/bootstrap.py` 会优先检查：

```text
<battle_arena 项目根>/sgs_v2/battle_core/__init__.py
<battle_arena 项目根>/data/normal_attack/troop_function_table_1_10000.csv
```

两者都存在时，把项目根目录放到 `sys.path` 最前面，因此 `import sgs_v2`
一定解析到内置副本。

只有在项目内副本缺失时，才回退到旧工作区：

```text
<项目根>/../sgs-v2-battle-system-main(2026)
```

## 更新方式

1. 用同版本的 2026 引擎覆盖 `sgs_v2/`，排除 `__pycache__` 与 `*.pyc`；
2. 用同版本覆盖 `data/normal_attack/troop_function_table_1_10000.csv`；
3. 覆盖后重新应用本地伤害公式补丁（见上）；新增扩展仍放在 `battle_arena/battle_arena/`；
4. 运行 `python -m unittest discover -s tests -q` 验证。

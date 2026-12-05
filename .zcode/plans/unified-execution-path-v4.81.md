# 统一执行路径 v4.81 —— 执行计划

> 状态：**计划已确认，尚未实施**。写于 2026-12-05。执行前先通读本文件；行号是 2026-12-05 的实测值，动手时以 `grep -n` 为准。
> 关联记忆：`unified-execution-path-plan`、`v480-stopgap-round2`、`native-vs-action-path-audit`、`doc-sync-all-guides`、`baseline-compare-method`。

## 0. 速查

**一句话目标**：原生简写在构建期翻译成动作，`ActionExecutor` 成为战法效果的唯一执行者；删除原生专属的缩放、概率表、逐效果执行循环和 v4.78 / v4.80 原生守卫；引擎（`sgs_v2/`）零改动；主库 19 条原生条目同种子逐事件零漂移。

### 0.1 口径

| # | 口径 | 来源 |
|---|---|---|
| C1 | 方向：简写翻译成动作、动作执行器唯一 | 用户看过方案后逐条答复并要求出执行计划，视为认可 |
| C2 | 简写保留为语法糖，两库数据与语法不变 | 默认口径，用户未反对 |
| C3 | `transition_states` 退役，连同旧名 `own_states` / `remove_states` | 用户确认（"1.确认"） |
| C4 | 删除旧路径与改道同版本连做，版本号 v4.81 | 用户确认（"2.删除旧路径和改道同版本连做"） |
| C5 | 加"字段消费登记"检查 | 用户确认（"4.增加'字段消费登记'检查"） |
| C6 | 顶层目标没被任何条目引用时不选目标（上兵伐谋零漂移） | 我提出的修正，用户未反对 |
| C7 | "去载体组"不排期 | 默认口径，用户未反对 |

实施时照做的默认口径（用户未逐条确认，汇报时列出）：

- D1 顶层 `scaling` 只填充伤害条目；状态条目要缩放写专用键。两库 0 用量。
- D2 状态条目上的旧通道 `scaling` / `output_scaling` 退役：报错并提示专用键。`guard + output_scaling` 继续放行，留给 v4.71 的改名提示。两库 0 用量。
- D3 状态条目的 `removable` 声明值生效，不再校验"与战法类型推导一致"。
- D4 同来源重复施加按 v4.62 重施规则处理（同来源刷新）；重施裁决先于施加概率掷骰。
- D5 `state_mutation` 的 `MutationKind.TRANSITION` 及 `test_state_mutation.py` 保留（内部能力，只是没有配置入口了）。
- D6 顶层 / 块级 `dispel` / `cleanse` 保留为计划级后置步骤，不翻译进 `actions`；目标 = 本次战法选中的全部目标。
- D7 载体组保留（只负责选目标和施放记录）。
- D8 解除"只有 ACTIVE / TROOP / FORMATION 支持给单个条目写 `target`"和"扩展目标只支持 ACTIVE / TROOP / FORMATION / ASSAULT"两条限制。理由（"由引擎统一调度，无法逐效果选目标"）已不存在。

### 0.2 术语

| 术语 | 含义 |
|---|---|
| 简写（原生写法） | `damage` / `damages` / `apply_states` / `recovery` / `effects` / `prepare_effects`，以及顶层 `dispel` / `cleanse` |
| 动作写法 | `actions` / `triggers[].actions` |
| 翻译（lowering） | 构建期把简写条目排成动作序列 |
| 效果组（`EffectGroup`） | 原生路径把"目标相同且相邻"的条目自动切成的段，等于隐式的 `group` 动作 |
| 载体组 | 纯动作战法补的"治疗 0 点"占位效果组，只负责按顶层目标选一次目标；选出的目标给 `TRIGGER_TARGET` 用，也写进施放记录 |
| 三入口 | 见 2.1 |

## 1. 背景

v4.78 / v4.80 两轮止血后，同一个状态或伤害条目写进简写和写进动作，仍然是两套代码在结算。审计查出 8 处静默差异，其中 7 处已用守卫或补丁关闭，但守卫是黑名单，新键仍可能再次出现"写了不生效"。本任务把两套合成一套，让每个键只有一个消费点。

## 2. 现状事实

### 2.1 原生结算的三个入口

| 入口 | 覆盖 | 执行者 | 框架介入 |
|---|---|---|---|
| ① `ActiveSkillScheduler._execute_plan` 的效果组循环（active_skills.py:830-905） | 主动 / 突击施放、准备段、兵种 / 阵法战前（`execute_pre_battle` L268） | `scale_effect_specs` → 引擎 `SkillResolver.resolve` → `_execute_effects` 逐效果执行 | 缩放在施放时做 |
| ② 引擎 `pre_battle_scheduler.py`（L130、L204） | 被动 / 指挥的战前静态效果 | 引擎自己直接调 resolver 和 executor | `state_scaling` 闸门包住 resolver；`state_chance` 闸门包住 executor；builder 登记概率表 |
| ③ `_resolve_and_execute` 兜底（L1057-1140） | 没有计划元数据的运行时（测试直接构造） | 同① | — |

调度器外壳（发动掷骰、发动前通知、施放计数、战报记录、发动后触发器）两条路径已经共用；`_execute_plan` 末尾本来就会执行 `plan.actions`（L979-994）。`DamageSpec` / `StateSpec` / `RecoverySpec` 两条路径也是同一批数据类。

### 2.2 原生专属代码（约 1,400 行）

| 文件 | 函数 / 常量（行号） | 处置 |
|---|---|---|
| scaling.py | `scale_effect_specs` L423-628、`scale_state_chances` L631-646、`scale_effect_chances` L649-673、`_state_spec_at` L355、`_chance_bounds` L364、`_chance_factor_at` L375、`_apply_native_chance` L385 | 删。保留 `unit_chance`、`scaling_group_value`、`scaling_factor`、`unit_attribute_value` 等 |
| state_scaling.py | 整个文件（195 行） | 改写为 `pre_battle_actions.py`，见 5.4 |
| state_chance.py | `ENGINE_STATE_CHANCES_KEY`、`_chance_of`、`_skip_by_chance`、`register_engine_state_chance` L118-147、闸门里的引擎概率部分 | 删一半。**保留** `CONFIGURED_EFFECT_CHANCES_KEY`、`register_configured_effect_chance` L150-187、闸门的配置概率部分——缘分加成的 `effect_chance` 在用（builder.py:904-921） |
| active_skills.py | `_execute_effects` L1192-1316、`_state_chance` L1178、`_refresh_state` L1318、`_materialize_dot_window` L1142、`_materialize_expirations` L238、`apply_state_transitions` L1468、`apply_own_state_removals` L1499、`_plan_has_effects` L71 | 见 5.2 |
| custom_skills.py | `_iter_entries` L702、`_build_state_effect_spec` L729、`_build_effect_spec` L758、`EffectGroup` L784、`SkillPlan` L808、`_build_plan` L846-1051、`build_skill` L1106 | 见 5.1 |
| builder.py | `_register_engine_chances` L484、`_register_effect_chances` L512、L683-691 的元数据登记、`_register_prepare_phase` L756-792 的大部分、常量 L120-122 | 见 5.7 |
| config.py | `_reject_native_damage` L1465、`_reject_native_state` L1510、`_reject_native_recovery` L1649、`_native_entry_guard` L1668、`_NATIVE_FORMS` L1433、`NATIVE_RATE_PARAM_STATE_IDS` L594、`CONTINUOUS_DAMAGE_STATE_IDS` L602 | 见 5.8 |

保留不动的共用件：`apply_dispel_effects`（L1412）、`apply_cleanse_effects`（L1443）、`build_apply_state_effect`（缘分也用）、`custom_skills.CONTINUOUS_DAMAGE_STATES`、`_state_params`、`state_effect_gate.py`、`reapplication.py`、`removability.py`。

### 2.3 依赖面

- 测试：101 个文件，约 63 个夹具用简写（18 个完全不用动作）→ 语法必须保留。碰内部实现的约 11 个文件，见 8.2。
- 数据：主库原生条目 19 条（含 `prepare_effects` 的 2 条：辕门射戟、追亡夺气；简写与 `actions` 混用的 3 条：威震华夏、穷追猛打、百骑劫营）；测试库 37/39。
- `final_rate`、顶层 `transition_states`、顶层 `scaling`、状态条目 `scaling`：两库 0 用量（`final_rate` 测试库 2 条）。
- `report.py` / `web_data.py` / `ai_import.py` 不读 `definition.effect_specs` 和计划。
- 测试库里会踩到翻译边缘的条目：`dual_strike`、`mixed_support`、`my_mixed_strike`、`yuanmensheji`（条目自带随机目标）；`my_strip`、`my_dispel`（只有 `dispel` / `cleanse`）。

### 2.4 实验结论（原型翻译，临时目录探针）

- 17 条主库原生条目 × 150 种子，同阵容对跑全场事件：按 4 的规则翻译后 **16 条 150/150 完全一致**。
- 上兵伐谋在"顶层目标没被引用就不选"后，三种阵容各 150 种子全场完全一致。
- 指挥 / 被动 6 条是用 `PRE_BATTLE_SKILL` 触发器形式对照的，只证明执行器等价，闸门时序靠步骤 0 的快照验证。
- 辕门射戟、追亡夺气两条准备段今天没有动作形式可对照，靠快照验证。
- 探针脚本：`C:\Users\Administrator\AppData\Local\Temp\inherent_fix\` 下的 `unify_drift_probe.py`（`lower()` 原型、`run()`、比对）、`unify_q3.py`、`unify_q3b.py`、`soak_v480.py`。

## 3. 目标架构

```
写法（都保留）                                      统一表示                     唯一执行者
────────────────────────────────────              ───────────────────────      ─────────────────────
damage / damages / apply_states / recovery  ─┐
effects / prepare_effects                    ├─ lower() ─▶ SkillPlan.actions ─▶ ActionExecutor
顶层 dispel / cleanse（后置步骤）             │              (+ prepare 计划)        │
actions / triggers[].actions ─────────────────┘                                     ▼
                                                                        引擎原语（不动）
三个入口都调它：① _execute_plan（主动 / 突击 / 准备段 / 兵种 / 阵法）   effect_executor.execute
               ② 战前闸门（被动 / 指挥静态，仍挂在引擎 resolver 上）    ApplyStateEffect / DamageEffect / RecoverEffect
               ③ 触发器 _run_actions（现状已是）
```

`SkillPlan` 新形状：

```python
@dataclass(frozen=True, slots=True)
class SkillPlan:
    skill_id: str
    name: str
    skill_type: SkillType
    actions: tuple[object, ...] = ()        # 简写翻译出的 group 在前，用户写的 actions 在后
    dispel: DispelSpec | None = None        # 顶层或准备块的 dispel（后置步骤）
    cleanse: CleanseSpec | None = None
    assault_target: str = "INHERIT"
    lowered: bool = False                   # 含简写翻译出的内容
    needs_carrier: bool = False             # 是否解析载体组，见 4.3
    # 载体组按谁选目标：主动段 = 顶层目标（或类型缺省），准备段 = 准备块的目标。
    # TargetBinding（engine_mode + arena_spec）是现有数据类，保留。
    carrier_target: TargetBinding | None = None
    carrier_target_count: int | None = None
```

`groups` / `transition_states` / `effect_specs` / `chances` / `final_rates` / `own_states` 全部删除。准备段仍是一个独立的 `SkillPlan`（`build_prepare_plan`），注册在 `EFFECT_PLANS_KEY` 的 prepare 键下。

## 4. 翻译规则

### 4.1 顺序与分组

| # | 规则 |
|---|---|
| L1 | 顺序不变：`damage` → `damages` → `apply_states` → `recovery`；写了 `effects` 按 `effect_order`；`prepare_effects` 数组按书写顺序 |
| L2 | 连续且目标相同的条目并入一个 `GroupActionSpec`（沿用现在 L969-972 的 flush 逻辑） |
| L3 | 条目没写 `target` 用战法顶层目标（缺省同现在：主动 / 突击 `SINGLE_RANDOM_ENEMY`，兵种 / 阵法 `FIXED_ALL_TEAM`，其余 `SELF`） |
| L4 | 组内动作就是解析出的 `DamageSpec` / `StateSpec` / `RecoverySpec` 本身，不改字段 |
| L5 | 用户写的 `actions` 原样接在翻译出的组之后（今天也是先结算效果组再执行 `plan.actions`） |

### 4.2 组目标怎么写

| 条目引用的目标 | 组的写法 |
|---|---|
| 条目自带目标 | `target` = 该目标名，`target_count` = 条目的 |
| 顶层目标是随机单体（`SINGLE_RANDOM_ENEMY`，或突击未写目标） | `target: "TRIGGER_TARGET"`，复用调度器已选出的那一个，不二次抽选 |
| 顶层目标是其它（`SELF` / `FIXED_ALL_*` / `CHOOSE_N_*` / 属性最值等） | `target` = 顶层目标名，`target_count` = 顶层的 |
| 同一个随机顶层目标被多个不相邻的组引用 | 第一组 `TRIGGER_TARGET`，之后的组写原目标名自己抽（两库 0 用量，仅作规则备案） |

### 4.3 载体组什么时候解析

| 情况 | 是否解析载体 | `unique_targets` 来源 |
|---|---|---|
| 纯动作战法（`lowered` 为假） | 解析（现状不变） | 载体 |
| 有组用了 `TRIGGER_TARGET` | 解析（这一下等于原生那一次选择） | 载体 |
| 没有任何效果组，只有 `dispel` / `cleanse` | 解析（现状不变） | 载体 |
| 其它翻译计划 | **不解析** | 执行器回传的本战法选中的全部目标（去重，保序） |

突击未写顶层目标时，`inherited_target_ids` 直接作为载体结果，不抽选（现状不变）。

### 4.4 例子

当锋摧决（数据不变）：

```json
"damage": [{"type": "STRATEGY", "coefficient": 1.82}],
"apply_states": [{"state_id": "false_report", "expires_round": 1, "removable": true}]
```

翻译为：

```json
[{"type": "group", "target": "TRIGGER_TARGET", "actions": [
  {"type": "damage", "damage_type": "STRATEGY", "coefficient": 1.82},
  {"type": "state", "state_id": "false_report", "expires_round": 1, "removable": true}]}]
```

## 5. 逐文件改动

### 5.1 custom_skills.py

- `_build_plan` → 改写为 `lower_plan(...)`，按第 4 节产出 `GroupActionSpec`；删除 `EffectGroup`、`_iter_entries`、`_build_state_effect_spec`、`_build_effect_spec`。
- 删除 L923-931、L943-954 两条类型限制（D8）；保留 L955-959 的"`target_count` 只配 `CHOOSE_N_*`"校验；L960-967 的"条目 `target_count` 范围"限制改为：`damage` 条目允许范围（动作支持），状态 / 治疗条目仍只收整数。
- `build_skill_plan` / `build_prepare_plan` 签名不变，内部调 `lower_plan`；两者都填 `carrier_target` / `carrier_target_count`（主动段取顶层目标或类型缺省，准备段取准备块目标，规则同现在 `build_prepare_plan` L1081-1086）。
- `build_skill` → 改名 `build_skill_definition(spec)`，只返回载体 `SkillDefinition`（`effect_specs=(RecoverySkillEffectSpec(0),)`，`target_mode` = 顶层目标的引擎模式）。`build_definition` 若无人用则删。
- `_plan_has_effects`（在 active_skills.py）改为：`plan.actions or plan.dispel or plan.cleanse`。

### 5.2 active_skills.py

`_execute_plan` 新流程（外壳不变）：

```
发动掷骰、发动前通知：不变
若 plan.needs_carrier：
    载体解析沿用现在的步骤，但载体定义改由计划提供（EffectGroup 删除后没有现成的载体组）：
      有 inherited_target_ids（突击继承普攻目标）→ 直接用它，不抽选
      否则 carrier_target.arena_spec 存在且不是全体类 → 先 select_targets，取第一个
      再用 SkillDefinition(effect_specs=(RecoverySkillEffectSpec(0),), target_mode=carrier_target.engine_mode,
                           target_count=carrier_target_count) 交引擎 resolver 解析（包在 _resolver_skips_activation 里，
                           "insufficient candidates" 视为无目标），返回的 0 治疗照旧交引擎执行
    resolved_any、施放计数递增点、unique_targets 都来自载体
否则（翻译计划且不需要载体）：
    collect = []
    action_executor.execute(plan.actions, ..., collect_targets=collect,
                             on_first_targets=<递增施放计数并置 resolved_any>)
    unique_targets = collect 去重保序；resolved_any = bool(collect)
未解析到任何目标 → 记 NO_VALID_TARGET（不变）
mark_cast、_collect_outcome、_record、on_skill_cast_finished：不变
后置：plan.dispel / plan.cleanse 作用于 unique_targets（现有函数，不变）
```

要点：

- **施放计数递增点必须保持在"首个效果组选出目标之后、结算之前"**（密计诛逆类触发器在结算期间要看到当次序号）。靠 `on_first_targets` 回调实现，不能改成执行前或执行后统一递增。
- 载体分支里 `trigger_target` = `unique_targets[0]`（现状）；非载体分支里 `trigger_target` = 回传目标的第一个（等于今天混合战法的 `unique_targets[0]`）。
- 删除 L924-935、L969-977 的 `transition_states` 段；`extra = _SKILL_PLAN_KEY[...]` 的查找删除，准备块的 `dispel` / `cleanse` 直接读准备计划对象。
- `_execute_effects` 收缩为只服务"载体 0 治疗"和兜底分支：遍历效果 → 执行；兜底里的 `ApplyStateEffect` 保留 DOT 窗口换算和 "already exists → 刷新"。删除概率、`final_rate`、`ACTIVE_EFFECT_CHANCE_OVERRIDE_KEY` 三段逻辑。
- `_resolve_and_execute` 兜底分支保留（引擎原生定义直通），去掉 `chances` / `final_rates` 元数据读取。
- `_state_chance` 删除；`apply_state_transitions` / `apply_own_state_removals` 删除。
- `_materialize_expirations`、`_materialize_dot_window`、`_refresh_state` 若只剩兜底分支在用则保留，否则删。

### 5.3 action_executor.py

- `_execute_damage`：支持 `spec.final_rate`。每个目标结算前写 `context.metadata["arena_active_final_rate"]`，`try/finally` 还原原值。`damage_rules.py:751` 的读取点不动。
- `execute(...)` 新增 `collect_targets=None`、`on_first_targets=None`，只在顶层调用传入，递归调用不传。
- `_execute_group`：选出目标后，若 `collect_targets is not None`：列表为空且目标非空时先调 `on_first_targets()`，再追加目标的 `unit_id`。

### 5.4 state_scaling.py → pre_battle_actions.py

文件改名，内容改写为 `install_pre_battle_action_gate(systems, context)`，仍然包住 `systems.skill_resolver.resolve`：

```
定义是 ACTIVE / ASSAULT，或运行时没有槽位，或没有计划，或计划不是 lowered → 原样调原 resolve（现状）
否则：
    发动率的 scaling / cap / floor 改写（现有 L165-187 逻辑原样保留）
    result = 原 resolve(载体定义)           # 发动掷骰、候选预检、选目标的随机数序列与现状一致
    result 不是 RESOLVED → 返回 result
    发战报行"X 发动了【Y】"（措辞与引擎 _publish_pre_battle_activation_note 一致，在效果之前）
    action_executor.execute(plan.actions, actor=持有者, source_skill_id, source_skill_slot,
                            source_skill_type, trigger_target=单体目标时选出的第一个)
    返回 effects 为空的 result               # 引擎不再执行占位治疗
```

安装点：builder.py:1144。新文件要同步进项目阅读指南的文件清单。

### 5.5 state_chance.py

删除引擎概率表这一半；闸门只保留"配置的生效概率"部分（缘分在用）。模块 docstring 同步改写。

### 5.6 scaling.py

删除 2.2 表中的 7 个函数。删前 `grep -rn` 确认无其它引用。

### 5.7 builder.py

- `_register_skills`：`definition = build_skill_definition(spec)`；删除 `_register_engine_chances` / `_register_effect_chances` 两个调用与函数；删除 `_STATE_CHANCE_KEY` / `_SKILL_FINAL_KEY` / `_SKILL_PLAN_KEY` 的登记；保留冷却、发动率加成与缩放、准备加速、抗清除掷骰的登记。
- `_register_prepare_phase`：只登记准备计划到 `EFFECT_PLANS_KEY`；删除 `PREPARE_DEFINITIONS_KEY` 相关代码。
- `_apply_bonds` 不动。

### 5.8 config.py

- 删除 2.2 表里的 4 个守卫函数、`_NATIVE_FORMS`、`NATIVE_RATE_PARAM_STATE_IDS`、`CONTINUOUS_DAMAGE_STATE_IDS`。
- `_parse_effect_entries` / `_parse_damages` / `_parse_states` / `_parse_recoveries` / `parse_effect_block` 去掉 `native_guard` 参数。
- 删除 damage 动作里 `final_rate` 报错的那段（约 L3409）。
- `_apply_default_scaling`：只填伤害条目（D1）。
- 状态条目的 `scaling` / `output_scaling`：统一按现在 F3 的报错处理（D2）。
- 保留：G4（`uses` 只认 `barrier` / `vigilance`）、`chain_link` 的 `rate_cap` / `rate_floor` 报错、v4.78 的条目未知键报错。这些是共享解析器里的校验，两条路径本来一致。
- 退役 `transition_states`，见第 6 节。

### 5.9 validate_skills.py

`KNOWN_TOP_KEYS` 删除 `transition_states` / `own_states` / `remove_states`。

## 6. 退役 transition_states 及旧名

退役 = 解析期报错并提示替代写法（不静默忽略）：

> `transition_states` / `own_states` / `remove_states` 已于 v4.81 退役。按回合数转正用状态条目的 `prepared: true` + `convert_round`；特殊状态转化用 `special_states` 的 `convert_to` / `convert_round`。

引用点（框架）：

- config.py：`_parse_transition_states` L3093-3110；`SkillSpec.transition_states` 与 `own_states` 等兼容属性 L672-695；`EffectBlock` 同名 L756-785；`parse_effect_block` L3236、L3243 的报错文案；`parse_skill_spec` L6074、L6123、L6130、L6155。在 `parse_skill_spec` 与 `parse_effect_block` 开头各加一个"出现即报错"。
- custom_skills.py：`SkillPlan.transition_states` / `own_states` L818-831、`_build_plan` 参数 L859 / L1046 / L1069 / L1100。
- active_skills.py：L85、L933-935、L969-977、L1307-1313、`apply_state_transitions`、`apply_own_state_removals`。
- builder.py：L686-691、L787-792。
- state_mutation.py / removal_policy.py 的 `MutationKind.TRANSITION`：保留（D5）。

测试：`test_config.py`（6 处解析断言 → 改为断言报错）、`test_yu_ji_xing_yun_bu_yu.py`（L487-498 一个用例用它结束自己施加的状态 → 删除该用例或改用 `remove_state` 动作达到同样目的）。

## 7. 字段消费登记检查

新增 `tests/test_action_field_consumption.py`。

- 枚举对象：`action_executor._execute_one` 分发的全部动作数据类，以及它们直接嵌套的数据类（`CoefficientBonusSpec`、`BonusSpec`、`AttributeScaling` / `ScalingGroup` 等）。
- 判定：每个字段名必须在 `action_executor.py` 源码里以属性读取出现（正则 `\.字段名\b` 或 `"字段名"` / `'字段名'`）；没出现的，必须在测试文件顶部的登记表里写明消费模块，并在该模块源码里出现。
- 豁免表 `EXEMPT = {(类名, 字段名): "原因"}`，给经 `replace()` / `dataclasses.fields` 批量处理的字段用，每条必须写原因。
- 失败信息列出字段和两种处理方式（在执行器里读它，或登记 / 豁免并写原因）。
- 性质说明：这是文本级检查，只能抓"任何地方都没读"的字段（`final_rate` 就属于这一类），抓不到"读了但分支进不去"的字段。文档里不要把它说成语义证明。

首次运行预计会报出若干现存字段。逐个核实：

1. 确实是死键 → 能修就修（让执行器读它），修不了就让解析期报错，并写进行为变化清单。
2. 是在别的模块消费 → 登记消费模块。
3. 是豁免情形 → 写进豁免表并注明原因。
4. 拿不准设计意图 → 列出来问用户，不自作主张。

## 8. 测试计划

### 8.1 新增

| 文件 | 内容 |
|---|---|
| `tests/test_unified_parity.py` + `tests/unified_parity_golden.json` | 快照一致性，见 8.3 |
| `tests/test_unified_lowering.py` | 翻译规则逐条：分组、`TRIGGER_TARGET` 的使用、载体解析条件、准备段、后置 `dispel` / `cleanse`、`final_rate` 生效、`transition_states` 报错、施放计数递增点、施放记录目标、被动 / 指挥静态经闸门执行（与另一武将的 `PRE_BATTLE_SKILL` 触发器的先后顺序、战报行、`activation_chance` 缩放） |
| `tests/test_action_field_consumption.py` | 第 7 节 |

### 8.2 改写（碰内部实现的文件）

| 文件 | 受牵连内容 | 处理 |
|---|---|---|
| `test_v478_native_guards.py`（22 例） | 整个文件在断言"简写写了动作键会报错" | 改为断言这些键在简写里**生效**（每条一个行为断言）；动作侧的断言（未知键报错等）保留 |
| `test_v480_stopgap.py`（21 例） | `NativeGuardV480Tests` 的 G1-G3、`NativeRateTableConsistencyTests` | G1-G3 改为正向行为测试；一致性测试类删除。G4、铁索、F1-F5、枪舞如风的用例保留 |
| `test_native_state_rate_scaling.py`（6 例） | 直接调 `scale_effect_specs` | 改为经简写跑一场断言参数 |
| `test_advancement_bonuses.py`（11 例） | 调 `scale_*` 三个函数、`EffectGroup`、`build_skill_plan` | 改为行为断言 |
| `test_tactical_extensions.py`（28 例） | `scale_*`、`SkillResolver`、`ENGINE_STATE_CHANCES_KEY`、`build_skill_plan` | 逐例改写或删除 |
| `test_state_chance_bonus.py`（18 例） | `build_skill_plan` | 改为行为断言 |
| `test_builder.py`（59 例） | `build_skill`、`arena_effect_plans` 形状、`PREPARE_DEFINITIONS_KEY`、`final_rate` | 按新形状改写 |
| `test_states.py`（8 例） | `build_skill` / `build_definition` | 改用 `build_skill_definition` |
| `test_config.py`（61 例，涉 3 例） | `transition_states` 解析、`final_rate` 解析 | 前者改断言报错；后者不变 |
| `test_yu_ji_xing_yun_bu_yu.py`（17 例，涉 1 例） | 用 `transition_states` | 删除或改写 |
| `test_state_mutation.py` | `MutationKind.TRANSITION` | 不动（D5） |

原则：改断言必须能说出"行为为什么该变"。说不出就是回归，要修代码。

### 8.3 快照一致性测试规范

- **必须在步骤 0、任何执行代码改动之前生成**；之后只比对，不重生成（重生成要显式 `--regen`，并在汇报里说明原因）。
- 每场签名 = 以下内容的 SHA1：
  - 全场事件：`DAMAGE_DEALT` / `STATE_APPLIED` / `STATE_REFRESHED` / `STATE_REMOVED` / `TROOPS_RECOVERED` / `UNIT_DEFEATED` / `NORMAL_ATTACK` / `ACTION_BLOCKED`，每行（回合、类型、执行者、目标、状态或来源战法、数值）；
  - 全部 `BATTLE_NOTE` 的（回合、文案）；
  - 全部施放记录（回合、战法、状态、目标、命中目标、伤害合计、治疗合计、施加的状态）。
- 覆盖：
  - 主库 19 条原生条目 × 2 套阵容 × 50 种子。阵容 A 敌人属性各不相同；阵容 B 敌人完全相同（覆盖最值目标并列随机）。
  - 测试库全部原生条目（能通过阵容校验的）× 30 种子。
  - 1 套混合阵容（简写战法 + 动作战法同队，取主库真实条目）× 60 种子。
- 阵容全部内联，不读写用户配置；库数据只读。
- 验收：**全部命中**。任何不一致都要先归因，归因不到"有意变化"就是回归。
- 跨进程可复现：步骤 0 连续生成两次，两次文件必须逐字节相同。
- 预算：约 3,500 场，按探针实测每场约 12 毫秒，全量测试增加约 40 秒。超预算就减半种子数。

## 9. 分步实施与验收闸门

命令约定（在 `F:\game\san simulator\battle_arena\` 下）：

```
PY=.venv/Scripts/python.exe -X utf8
$PY -m unittest discover -s tests
$PY ../.agents/skills/sanzhan-skill-maker/scripts/validate_skills.py --counts
md5sum data/skills.json data/skill_config.json data/generals.json data/general_config.json data/test_skills.json
md5sum "../Guide/自定义武将和战法教程/CUSTOM_SKILLS.md" docs/CUSTOM_SKILLS.md
```

### 步骤 0 固化基线（不动任何执行代码）

1. 记录 5 个数据文件的 md5。
2. 备份将被改动的文件到 `C:\Users\Administrator\AppData\Local\Temp\inherent_fix\backup_v481\`（保留相对路径）。
3. 写 `test_unified_parity.py`，生成快照夹具；连续生成两次比对。
4. 跑全量，记录基线：`Ran 1221 tests`，4 个既有失败（`test_cang_qi` ×2、`test_gang_yi`、`test_cast_count_and_threshold`）。
5. 浸泡基线：用 `soak_v480.py` 的做法生成 200 套随机真实阵容，各跑若干种子，记录每场（胜方、回合数）存成 JSON，同时记下当时的数据 md5。

闸门：快照跨进程一致；基线数字已记录。

### 步骤 1 翻译 + 三入口改道 + 新能力

内容：5.1、5.2、5.3、5.4、5.7，以及 5.8 里的 `final_rate` 放行、`_apply_default_scaling`、去掉 `native_guard` 传参但**先不删守卫函数**（直接不调用）。

闸门：快照全部命中；全量失败不超过基线（碰内部实现的测试此时会报错，先记下清单）。

### 步骤 2 删除旧路径与守卫、退役、字段消费登记

内容：5.5、5.6、5.8 的删除部分、5.9、第 6 节、第 7 节、8.2 的测试改写、`tests/test_unified_lowering.py`。

闸门：全量重新基线（只允许那 4 个既有失败）；`grep -rn` 确认下列符号在 `battle_arena/` 和 `tests/` 里 0 引用：`scale_effect_specs`、`scale_state_chances`、`scale_effect_chances`、`EffectGroup`、`NATIVE_RATE_PARAM_STATE_IDS`、`CONTINUOUS_DAMAGE_STATE_IDS`（config 的）、`ENGINE_STATE_CHANCES_KEY`、`arena_skill_final_rates`、`arena_prepare_definitions`、`transition_states`、`_reject_native_`、`install_state_scaling_gate`。

### 步骤 3 端到端验证

闸门：全量；`validate_skills.py --counts` 全绿；数据 md5 与步骤 0 一致；浸泡 0 崩溃；浸泡结果与步骤 0 的 JSON 逐场比对，不一致的场次逐场归因。

### 步骤 4 文档同步与记忆

见第 12 节。完成后提醒用户：运行中的网页服务仍是旧代码，需要重启。

每完成一个步骤在聊天里报一次闸门结果。遇到第 7 节第 4 种情况（拿不准设计意图）才停下来问，其余不停。

## 10. 行为变化清单（汇报时逐条列出）

有意的变化：

1. 简写获得全部动作能力：叠加、多候选、逐目标条件、治疗率公式、累计量加成、刚毅 / 明策等，写进简写也能正确结算。v4.78 / v4.80 的原生守卫作废。
2. `transition_states` / `own_states` / `remove_states` 解析报错。
3. 状态条目的旧通道 `scaling` / `output_scaling` 报错并提示专用键；顶层 `scaling` 只填伤害。
4. `removable` 声明值生效，不再校验与推导一致。
5. `final_rate` 在任何 `damage` 动作里可用（原来动作里报错）。
6. 重施裁决先于施加概率掷骰；同来源重复施加按重施规则。
7. 简写的条目 `target` 不再限战法类型（D8）。
8. 实例的 `removable` 属性由空变为显式值，驱散 / 净化行为不变。

不应发生的变化（由快照和浸泡把关）：同种子下的事件、伤害值、战报、胜负。

## 11. 风险与回滚

| 风险 | 应对 |
|---|---|
| 快照不命中 | 先归因。允许的原因只有第 10 节 5-7 条波及的场面；其它一律修到命中 |
| 准备段、战前闸门时序没有事前对照 | 快照按真实时序采集，步骤 1 直接验证 |
| 测试大面积受牵连 | 8.2 逐文件处理，说不出行为理由的断言变化视为回归 |
| 字段消费登记首次运行报出一批字段 | 按第 7 节四分类处理，拿不稳的问用户 |
| 删除不可逆 | 步骤 0 已备份；回滚 = 从备份拷回。不做任何 git 操作，是否提交由用户决定 |
| 用户中途在网页端改数据 | 步骤 3 比对前先核对数据 md5，不一致就重新采集浸泡基线再比 |

## 12. 文档同步清单

| 文件 | 要改的地方 |
|---|---|
| `Guide/自定义武将和战法教程/CUSTOM_SKILLS.md` 与 `battle_arena/docs/CUSTOM_SKILLS.md`（两份逐字节一致） | L106 顶层键表的 `transition_states` 行删除；L477、L493 执行顺序里的转换步骤删除；L1126-1129 预备状态一节里"只有施加它的战法自己可以转换它，见 `transition_states`"改写；L1214-1221 示例与说明删除；§6.2.1 整节作废，改写为"简写可用全部动作键"；§5.1 的 `scaling` 旧通道说明；§9.3 / §9.4 速查表；补一节"简写的翻译规则"（第 4 节的用户版） |
| `Guide/项目阅读指南/项目阅读指南.md` | 架构描述由两条路径改为一条；文件清单加 `pre_battle_actions.py`、删 `state_scaling.py`；测试表加 3 个新文件、改 2.2 涉及的行；坑 16（L1019）改写；版本表加 v4.81 行；文件数、测试文件数、用例数 |
| `Guide/对战回合与阶段说明/ROUND_PHASES.md` 与 `battle_arena/docs/ROUND_PHASES.md` | L321 一行；战前静态效果的执行者说明 |
| `Guide/状态说明/状态说明.md` | L43 转换一条删除 |
| `Guide/状态说明/状态移除机制整改计划.md` | L9 属历史记录，加一句"v4.81 起配置键退役，机制保留" |
| `README.md` 与 `battle_arena/README.md` | L478、L490 示例里的 `transition_states`；L568 是版本历史，保留原文；用例数 |
| `battle_arena/data/README.md` | L63；加 v4.81 条目 |
| `Guide/暂未实现部分/三战官方战法暂未实现机制.md` | 头部"最近更新"；核对有没有因简写限制而记的近似项可以划掉 |
| `.agents/skills/sanzhan-skill-maker/` | `SKILL.md` 基线与硬规则 3；`references/rules.md` R3、R14、R18；`references/cheatsheet.md` L22 及所有"原生写法"说明；`references/testing.md` 基线与陷阱；`references/finish.md` 计数位置 |
| `VENDORED_ENGINE_NOTICE.md` | 不动（引擎零改动） |
| 记忆 | `unified-execution-path-plan` 改为已实施；`v480-stopgap-round2` 的"统一执行路径仍未做"改掉；索引 |

## 13. 实施陷阱

- 解释器用 `battle_arena\.venv\Scripts\python.exe -X utf8`，裸 `python` 是存根。含嵌套引号的 Python 写成 `.py` 文件再跑。
- 对照实验里敌人属性必须各不相同：最值目标（兵力最低 / 攻击最高 / 智力最低）并列时是随机挑的（targeting.py:374），属性相同会让目标看起来"变了"。
- 测缩放要选倍率不等于 1 的属性值；概率落在 0 或 1 不掷骰。
- `ArenaBattle` 是 slots 类，不能挂属性；订阅要在 `run()` 之前。
- 主动战法的 `PRE_BATTLE_SKILL` 触发器不派发；`triggers[].actions` 不继承顶层 `target`。
- 战报的"目标"取 `damage_target_ids or target_ids`（report.py:748）。
- 浸泡时随机阵容的 `ConfigError`（阵法兵种、御值、同名战法、兵种战法唯一）是跳过，不是崩溃。
- 测试不读写用户真实配置；数据只读。
- 终端 grep 中文乱码时用 Read 工具或 Python 脚本。

## 14. 完成定义

- [ ] 快照测试全部命中，且夹具生成于步骤 0 之后未被重生成
- [ ] 全量测试只剩 4 个既有失败（或已说明变化原因），新基线已写进各处文档
- [ ] `validate_skills.py --counts` 全绿
- [ ] 5 个数据文件 md5 与步骤 0 一致
- [ ] 浸泡 0 崩溃，与基线逐场比对的不一致已全部归因
- [ ] 步骤 2 列出的旧符号 0 引用
- [ ] 字段消费登记测试通过，报出的字段已四分类处理并列进汇报
- [ ] 第 12 节逐项完成，`CUSTOM_SKILLS` 两份镜像 md5 一致
- [ ] 向用户汇报：改动清单、第 10 节行为变化、测试结果、默认口径 D1-D8、字段登记的核实结果、提醒重启网页服务
- [ ] 未做任何 git 提交


## 15. 执行记录（2026-12-05，v4.81 落地）

### 完成情况对照（第 14 节）

- [x] 快照测试全部命中——金样在执行中**两次显式重生成**（原因见下），当前 3010 条快照 77/77 通过；步骤 0 的原始旧金样存档为 `tests/unified_parity_golden_pre_v481.json`
- [x] 全量测试 1309 用例：1305 通过，**4 个既有失败不变**（test_cast_count_and_threshold、test_gang_yi、test_cang_qi ×2）
- [x] `validate_skills.py --counts` 全绿（三战 97 / 测试 39 / 用例 1309 / 测试文件 104）
- [x] 数据 md5：`skill_config` / `generals` / `general_config` / `test_skills` 与步骤 0 一致；**`skills.json` 有意变更**（草船借剑 `first_aid` 死键删除，`2d44563d…` → `cb463a07…`，行为零变化——见"执行中发现"③）
- [x] 浸泡比对 147 场（基线生成时 213 场非法组合跳过）：0 崩溃；10 场不一致全部胜负与原因不变、仅回合数 ±1-3，逐场归因——lineup 4/107（yuan_men_she_ji → D4-refresh ×6 场）、lineup 65（my_weapon_active → D4-rollskip ×1）、lineup 69（mixed_support → RNG-API ×1）、lineup 83（my_mixed_strike → RNG-API ×3 场中计 3 种子里 3 场）；基线生成时的 2 场既有崩溃（准备类多段伤害击杀后继续打同一目标）复现口径不变、未修
- [x] 旧符号 0 引用（grep 全框架与 tests；`transition_states` 的 14 处命中全部是退役函数 `_retire_transition_states` 本体 + 2 个调用点 + 断言退役报错的测试，属有意保留）
- [x] 字段消费登记通过：首报 29 个 StateSpec 字段 → 15 个登记 EXTERNAL_CONSUMERS（custom_skills._state_params 消费 12 + builder.refreshable + 原有 3）、16 个 EXEMPT（15 个 NATIVE_CHANCE_FIELDS 动态 getattr 三兄弟 + output_scaling 退役通道）
- [x] 第 12 节文档清单逐项完成（CUSTOM_SKILLS 两镜像 md5 一致 `cf8b5b6a…`、项目阅读指南 v4.81 行 + 计数、ROUND_PHASES 两镜像、暂未实现清单、README 用例数 1309、data/README v4.81 条目、skill references cheatsheet/rules、记忆）
- [ ] git 提交：未做（遵守约定）

### 金样两次重生成的原因

1. **dispel 区间修复**（执行中发现①）：`_parse_count_range` 硬编码读 `target_count` 键，`dispel`/`cleanse` 的 `max: [2,4]` 两条调用路径（config.py L2809/L4077）传 `{"max": …}` 进去恒回退默认 (1,1)——追亡夺气"移除 2-4 个增益"自入库起一直按 1 个移除。修复后 `--regen`，96 条快照变化**全部**是 `main:zhuang_wang_duo_qi`（唯一写区间 dispel 的战法），影响面精确。
2. **`_RATE_PARAM_STATE_IDS` 表方向修正**（执行中发现②）：改完 dispel 后 validator 暴露 5 个主库战法解析失败——表照搬了 v4.80 **原生侧**白名单（"运行参数带 rate 字段"），但 v4.81 统一路径后全路径走动作侧"先缩放 spec.rate 再建参数"通道（vigilance→reduction_rate、倒戈→ratio、会心→bonus、转移→transfer_rate、受疗→rate、群攻/奸雄/伤害分担同），这些写法**一直生效**。修法：表扩为"spec.rate 可映射进运行参数"的集合 + 特殊状态（special_states 定义）整体豁免（long_dan 定义自带的 rate/rate_cap/rate_scaling 合并键不再是"条目写的键"）。修正后 `--regen` 复核：相对上一份金样**零额外变化**（96 条差异仍全部是 dispel 修复的 zhuang_wang_duo_qi）。
3. **草船借剑死键清理**（执行中发现③）：first_aid 的幅度键是 `heal_coefficient`，条目写的 `rate_scaling`（DEFENSE 400/400）+ `rate_cap: 0.56` 从未生效（缩放分支条件 `spec.rate is not None` 恒假）。0.28×2=0.56 的吻合说明当年有设计意图，但引擎从未实现 heal_coefficient 缩放通道。处置：删除死键（行为零变化）；若要"急救率受统率影响"真实生效需要新的框架机制（heal_coefficient 缩放键），留待用户后续决定。

### 执行中对计划的偏离与补充

- **表语义修订**（见上②）是计划"新增共用校验"一项在落地时的必要修正：计划原文沿用 v4.80 口径"无 rate 参数状态的 rate 缩放族报错"，实测发现照此会拦掉动作侧 5 个主库条目（ji_jian_xian_shi 警戒、yi_hua_jie_mu 转移/受疗、guo_zhi_zhen_gan 倒戈、qi_jin_qi_chu 龙胆）——这些正是 v4.80 审计"ratio 类与特殊状态 rate 缩放失效"差异在统一路径下**自然修复**的体现，报错反而与"8 处差异全部关闭"的目标矛盾。修订后的口径：**报错集合 = spec.rate 进不了运行参数的状态**（刚毅/明策/锦囊/免疫/急救/休整/援护/持续伤害/无幅度普通状态）。
- 计划步骤 2d 的"14 个测试文件"实为 15 个（test_state_mutation.py 在最终全量时才暴露漏改——导入已删除的 `apply_state_transitions`；删除该 API 的直接用例 `test_transition_records_reason`，保留 26 个语义测试）。
- 新增 `tests/test_unified_lowering.py` 11 例中两处测试期望在编写时写错（闸门顺序写反——静态解析在引擎循环内先于触发器派发，这正是旧路径顺序；激活缩放 0.8 误当 0.9——cap 0.7 才能同时验证缩放与封顶），已修正并加注释说明。

### 最终状态

- 框架：`battle_arena/battle_arena/` 37 个 .py（+`pre_battle_actions.py`、-`state_scaling.py`）；引擎 sgs_v2 零改动，VENDORED_ENGINE_NOTICE 未动。
- 测试：104 个文件 / 1309 用例（新增 3 个：test_unified_parity / test_unified_lowering / test_action_field_consumption；金样 `unified_parity_golden.json` 3010 条 + skips 锁定）。
- 数据：仅 skills.json 变（草船借剑死键）。

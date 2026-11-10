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
| `sgs_v2/` | 2026 引擎全部生产 Python 源码（141 个 `.py` 文件，未包含 `__pycache__`） |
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
> `((属性 + a) / b) × c`（`a`/`b` 必填、`b>0`、`c` 默认 1、`a` 小数向上取整）。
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

`tools/normalize_data.py` 只生成 `data/generals.json`、`skills.json`、`test_generals.json`、
`test_skills.json`、`bonds.json`、`meta.json`，
`bonds.json`、`meta.json`，不会覆盖 `data/normal_attack/`。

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

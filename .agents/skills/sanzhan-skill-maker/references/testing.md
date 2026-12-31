# 测试配方与陷阱

> 模板：`assets/test_template.py`（以万军取将为例，可直接复制运行）。下面讲"为什么这样写"。

## 1. 文件与结构

- 路径 `battle_arena/tests/test_<skill_id>.py`；单文件自包含（项目测试没有共享 fixture，辅助函数各文件自带）。
- 文件头 docstring 写：描述原文（逐字）+ 口径编号 ↔ 测试方法的对应。改口径时两处一起改。
- 三个测试类：`SkillEntryTests`（入库形状，防误改）/ `SkillEffectTests`（每条原子条目 ≥ 1 个断言）/ `SkillValidationTests`（负向）。
- 运行单个文件：在 `battle_arena\` 下 `.venv\Scripts\python.exe -X utf8 -m unittest tests.test_<skill_id>`。

## 2. 组阵容

1. **测入库后的数据**：`_entry()` 从 `data/skills.json` 深拷贝条目并补 `id`。需要改参数做对照时再改这份拷贝。
2. **内联武将**：`_general(name, position, **extra)`——不查武将库，属性直接写。注意武力 / 统率 / 速度 / 智力会被兵种适性修正（S ≈ ×1.2、A ×1.0、B ≈ ×0.85），魅力 / 政治不受影响。断言数值时读实时属性：`scaling.unit_attribute_value(battle.context, unit, "ATTACK")`。
3. **只放被测战法**：`_battle(..., skills={SKILL_ID: entry})` 缺省不加载整库，避免别的战法干扰。条目依赖库内其他状态 / 战法时传 `_library()` 的整库。
4. `parse_config` → `build_battle(config, seed=seed)` → `battle.run()`。战前阶段（`PRE_BATTLE_SKILL`）在 `run()` 内执行。

## 3. 观察

- 事件枚举 `sgs_v2.battle_core.events.EventType`。常用：`STATE_APPLIED` / `STATE_REFRESHED` / `STATE_REMOVED`、`DAMAGE_DEALT` / `DAMAGE_PREVENTED`、`TROOPS_RECOVERED`、`NORMAL_ATTACK`、`ROUND_STARTED` / `ROUND_ENDED`、`UNIT_DEFEATED`、`ACTION_BLOCKED`。
- 事件字段：`actor_id` / `target_id` / `round_no`；`payload` 里 `source_skill_id`、`state_id`、`damage_type`、`coefficient`、`damage`。按 `source_skill_id` 过滤就能把效果归到被测战法。
- **订阅必须在 `run()` 之前**；按战法过滤必须在 `run()` **之后**（过滤返回新列表）。
- 需要战中数值（发动率加成、在场状态实例、实时属性）只能在回调里取——`run()` 结束后战场已清场。

## 4. 确定性

- 固定 `seed`；给持有者高速度（如 300）、敌人低速度（10）固定行动顺序；敌人 `attack: 1` 让普攻几乎无伤。
- 概率落在 (0, 1) 之外时引擎不掷骰（`0` / `1` 不消耗随机数），所以要核对概率公式得把属性安排在概率介于 0 和 1 之间的区间，再用 `_forced_chance(battle)` 记录实际判定值。
- 想让"受属性影响的概率"必然触发：`_forced_chance(battle, expected=0.9)` 把等于 0.9 的判定强制成功。

## 5. 断言要点

- 每条原子条目至少一个断言；目标集合、伤害类型、系数、持续时间、叠加层数逐项核。
- 负向：写错键在 `parse_config` 阶段抛 `ConfigError`（触发器 / 伤害 / 条件里的未知键）；顶层未知键不抛（见 `SkillValidationTests` 的说明，靠 `validate_skills.py`）。
- 入库形状：断言真实条目的 `type`、触发器事件序列等，防止日后被误改（胜勇逐寇的 `test_real_entry_shape` 就拦下过一次误改）。

## 6. 陷阱清单（都踩过）

| 陷阱 | 表现 | 对策 |
|---|---|---|
| 震慑只阻挡**一次**行动 | 第 2 回合就恢复行动 | "无法普攻 / 不能行动"类断言只保证第 1 回合 |
| 战后清场 | `run()` 之后读不到发动率加成、状态实例 | 在 `ROUND_STARTED` 等回调里读取并暂存 |
| 带伤害的战法自我连锁 | 自己的伤害触发自己的 `DAMAGE_DEALT` 触发器 | 期望值按连锁计算；需要时用 `max_fires_per_round` 封顶 |
| 我方反击也算"自身造成伤害" | 测"敌方伤害不触发"时被反击干扰 | 先让己方无法反击（缴械 / 震慑） |
| 内联属性被适性放大 | 用写入值算期望概率对不上 | 读 `scaling.unit_attribute_value` 实时值 |
| 概率 0 / 1 不掷骰 | `chances` 里没有记录 | 把属性安排在 (0, 1) 区间 |
| 战前效果先于敌方伪报 | 指挥的战前段不会被伪报挡住 | 伪报用例只断言回合内触发器停发 |
| 主将阵亡即判负锁存 | 战斗提前结束，后续断言落空 | 双方给足兵力、压低敌方攻击 |
| 真实数据被测试改写 | 用户在网页端的改动被测试"还原" | 读写配置的测试一律用数据副本（`test_inherent_choice.py` 的 `_fixed_dir()`） |
| 幅度 / 概率缩放按**施加时**的实时属性冻结 | 对局中被降属性后，同一战法各次施加的幅度不同（辕门射戟开局 72%、被傲睨王侯降到 0）；用入场属性算的期望只对"第一次施加"成立 | 断言盯住第一次施加，或在 `STATE_APPLIED` 回调里同时读施放者当时的属性现算期望；见 `test_yuan_men_she_ji.py` |
| 随机动作的用例靠运气 | `force_cast` 这类随机抽取随 RNG 消耗顺序漂移而时过时不过（合并触发器、增删触发器都会改变随机数消耗） | 让候选唯一（如持有者只带指挥、可被强制的只有队友那一个战法），不要靠种子碰巧 |
| 数组触发器的重入守卫按"触发器 × 时机" | 自身动作期间同一时机不再触发、其它时机照常 | 期望次数 = 外部事件数 + 跨时机连锁；见 `tests/test_trigger_event_array.py` |
| 以为原生写法只能写简单效果 | v4.78–v4.80 的旧规则；v4.81 起原生与动作统一，`state_ids` / `bonus` / `rate_count` / `uses` / 治疗率公式 / `coefficient_bonus` 直接写原生字段就生效（R18） | 不必为这些能力改写 `group`，需要「同目标」时才包；真正会报错的只剩：状态条目的旧通道 `scaling` / `output_scaling`、给运行参数不读 `rate` 的状态写 `rate_scaling`、`uses` 写在不支持的状态上、`damage_split`、`transition_states` |
| 特殊状态要传库内 `special_states` | 直接 `parse_config` 不传时走内置兜底定义，可能与库内定义不同（虎嗔兜底曾漏 `coefficient`，行动开始不结算） | 测特殊状态时把 `skills.json` 的 `special_states` 段一起传（或用 `load_data_libraries()`） |
| 虎嗔类行动开始结算（v4.79 keep：不清空） | 以为行动开始结算 = 清空、叠满不可达——实际 `settle_mode: keep` 只结算未结算层并打标记、不移除；`duration: N` 的层从施加起跨持有者 **N+1 次行动**才到期（单关银屏每回合叠 1 层第 3 回合即 3 层） | 测"叠满"既可用探针同回合叠 N 层，也可直接跑 3 回合；比值断言用 `scaled_damage`（乘在增减伤前的原始值，无浮动、比值精确），最终 `damage` 有 86%~96% 浮动需放大容差 |
| 只断言"战后状态为 0" | 状态可能只是自然到期，效果从未发生（`test_hu_chen_settles_at_action_start` 曾因此空过） | 断言效果事件本身（如 `DAMAGE_DEALT` 的 `source_state_id`） |
| 行动开始结算击杀持有者 / 施加者已阵亡 | v4.78 前整场对战抛错（镜像关银屏阵容概率复现） | 已修（结算循环确认实例仍在、来源阵亡跳过本次结算）；见 `ActionStartDamageSettleRobustnessTests` |

## 7. 全量回归

```
cd battle_arena
.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
```

基线（2027-01-01，v5.41 合入后终值）：`Ran [第二步] tests`，[第二步] 通过、2 跳过，无既有失败（v5.00 时代记录的 2 个失败 `test_gang_yi` / `test_cast_count_and_threshold` 早已随框架修复清零）。新战法的相关测试必须全过；出现失败必须是可解释的既有失败，不得引入新失败。若基线变了，以 `validate_skills.py --counts` 的用例数和实际输出为准更新本文件与项目阅读指南。

v4.80 补充陷阱（都实测过）：测属性缩放必须选**倍率 ≠ 1** 的属性值（智力 100 时 `a=176, b=276` 的倍率恰为 1.0，缩放是否生效完全看不出来——连环计"两路一致"的误判就是这么来的）；`ACTIVE` 战法的 `PRE_BATTLE_SKILL` 触发器**不派发**（战前探针用 PASSIVE / COMMAND）；`triggers[].actions` 里的动作**不继承顶层 `target`**（缺省 SELF）；普攻也会触发铁索反馈，测反馈比值要么全队自缴械、要么把反馈基数锁定成唯一伤害源。

## 8. 框架改动导致既有测试失效时的处理（2026-12-13 用户规定）

改动（新键生效 / 口径变更 / 行为修正）让**改动前就已存在**的测试失败时，先归因再二选一，不允许把失败留进基线：

1. **修正期望值**（默认）：改动经确认正确（按裁决口径的新测试全过 + 行为符合预期）后，把旧期望改成新口径的值——注释写明新口径依据与推导（例：`test_cang_qi.test_inherent_only_boost` 在效果级 `rate_floor` 生效后从 `0.5 + 0.08×缩放` 改为 `0.5 + max(0.18, 0.08×缩放)`）。同文件里**同性质**的过期期望（如同一批老占位缩放系数）顺手一并修正。
2. **删除测试**：仅当该测试保护的口径已被裁决明确废弃、没有新口径可断言时才整条/整文件删除，并在汇报里说明删了什么、为什么。

判断"是否因改动失效"的依据：对比改动前后的失败输出——实际值变了（或从通过变失败）= 因改动失效；失败值逐位相同 = 与改动无关的既有失败，**不顺手修**（除非与被修的失败同文件同性质，见 1）。

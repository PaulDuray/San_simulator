# 新战法计划：刚勇无前（被动）+ 击其惰归（主动）——v4.82

> 状态：**口径已全部确认（2026-12-05 用户两轮答复），待执行**。本文按 [[plan-file-convention]] 写成计划文件；执行前先读本文件。

## 1. 原文（逐字照抄）

- **刚勇无前**（被动，发动率 100%）：战斗中，受到兵刃伤害后，下回合行动时，提高20%会心并使下一个攻击的伤害提高65%，持续1回合。
- **击其惰归**（主动，发动率 40%）：自身在下回合行动前，若受到超过最大兵力20%的伤害，则恢复自身兵力（治疗率296%，受统率影响）并降低25%受到谋略伤害（受统率影响），持续1回合，否则对敌军全体造成兵刃伤害（伤害率154%）。

## 2. 已确认口径（用户 2026-12-05 答复）

| # | 问题 | 用户答复 |
|---|---|---|
| Q1 | "提高20%会心" | **会心率 +20%** → `critical` 的 `effect_chance: 0.2`（`rate` 缺省 0） |
| Q2 | "下一个攻击的伤害提高65%"如何限定一次 | **将 `uses` 扩展到所有状态**（框架解除抵御/警戒白名单）；刚勇无前的增伤写 `uses: 1`（详见 §4.1——原 remove_state 触发器方案作废，也不再有"身上有其它来源增伤会不会误删"的问题：每个实例各记各的次数，互不影响） |
| Q3 | 刚勇无前重复受伤=刷新不叠加、duration 实测锁定 | **确认** |
| Q4/Q5 | 击其惰归结构与受伤口径 | **不做准备战法**——施加状态记录受伤数值，下次行动前在 `on_action_start_states` 阶段按记录值结算（§4.2） |
| Q6 | 减伤 `rate_scaling`（统率） | **a=250, b=350, c=1，封顶 50%** → `rate_cap: 0.5` |
| 追加 | 假设区三条（阈值 `≥` 无保底、"下一个攻击"=一次伤害结算、duration 99+自移除） | **确认** |

## 3. 机制调研结论（已核实，实施时直接引用）

1. **会心**（CUSTOM_SKILLS 5.2）：`critical` 的 `effect_chance` = 会心率（缺省 100%）、`rate` = 会心伤害加成增量；多会心并存**概率相加**、加成相加且基础只计一次。
2. **`uses` 现状**：解析层白名单在 config.py:2385（只有 `barrier` / `vigilance`，其它状态写 `uses` 报错）；运行参数 `remaining_uses` 由 `ResistanceStateParams` / `AlertStateParams` 携带，引擎在 `stage11_state_runtime.py`（L111/177/217/570 一带）以 `replace(params, remaining_uses=n-1)` 的参数替换式逐次消耗、耗尽即失效/移除。
3. **`damage_max_troops_ratio_above` 是单次口径**（skill_trigger_system.py:405-414）：读事件 payload 的该次伤害，只能在 `DAMAGE_RECEIVED` 瞬间判定；击其惰归的累计口径由新机制承担（§4.2）。
4. **特殊状态框架**（5.2.3）：`special_states` 数据段定义（side / effects 原语 / rate 族 / settle_mode）；行动开始结算是 `on_action_start_states` 阶段的特殊状态部分（流程 5，按 **来源档位 → 优先级 → 施加顺序** 排序）；`action_start_damage` 原语先例（虎嗔）：行动开始按层结算一次伤害、`settle_mode: remove`（缺省）结算后自移除。
5. **增减伤 / 治疗率**：`arena_incoming_down`（`rate` 0.25 + `damage_type: STRATEGY` + `rate_scaling` DEFENSE a250/b350/c1 + `rate_cap: 0.5`，v4.81 起两条写法一致）；`recovery` 治疗公式 `heal_coefficient 2.96 × attribute DEFENSE` 公式内置。
6. **状态到期 vs 特殊结算顺序**：行动开始四阶段路由 states→dot→special→skills——到期移除在 states 步、特殊状态结算在其后，因此**记录状态不能靠 duration 到期收尾**，用 `settle_mode: remove` + `duration: 99` 兜底（虎嗔同款）。
7. **两层缓存教训**：属性世代缓存 + 状态有效性评估缓存的失效必须挂 StateRegistry 物理包装（`states.remove` 不发事件）——uses 耗尽移除实例时走同一通道，防止缓存脏读。

## 4. 框架改动方案（两项，均已获用户方向确认）

### 4.1 `uses` 通用化（刚勇无前用 `uses: 1` 实现"仅下一个攻击"）

**语义**：`uses: N` = 该状态实例的效果**被消费 N 次**后状态移除（每次"效果确实作用于一次结算/判定"扣 1）。

**实现**（框架层，引擎不动）：

1. **解析层**（config.py:2366-2386）：删白名单——`uses` 任意状态可写；但为不留死键，仍校验"该状态族有已实装的消费点"，未实装的状态族报错（消息："状态 X 的 uses 消费点未实装"，替换现白名单消息）。
2. **次数携带**：外挂账本 `metadata["arena_state_uses"]`（`instance_id → 剩余次数`），施加/刷新时初始化（重施=按最新施加值重置，v4.62 刷新口径）。不逐个改参数类（引擎参数类冻结，只读）。
3. **消费点（本期实装清单）**：
   - **增减伤族**（`arena_outgoing_*` / `arena_incoming_*` / `arena_final_*`）：实例的修正**确实作用于一次伤害结算**才扣——outgoing 族在自己造成伤害结算后扣；incoming 族（含 `damage_type` 过滤）在受到匹配类型伤害结算后扣；不匹配的类型不扣。挂点在伤害结算完成处（实施时按 `damage_rules.py` 现状选最小侵入位：结算尾回调或事件处），扣尽经 StateRegistry 物理包装移除（发 STATE_REMOVED，reason 复用抵御耗尽口径）。
   - **会心/奇谋**（`critical` / `strategy_critical`）：一次会心判定读取即扣 1（无论该次是否触发会心——"使用一次判定机会"口径；实施时如发现引擎判定路径难挂钩，改"触发才扣"并回报差异）。
   - **抵御/警戒**：维持引擎现状（`remaining_uses` 通道不变，账本不重复介入）。
4. **战报**：增减伤/会心的 uses 耗尽移除是否出行——实施时按抵御耗尽先例拟一条，冒烟时给用户核对（可裁）。
5. 刚勇无前最终写法：`{"state_id": "arena_outgoing_up", "rate": 0.65, "uses": 1, "duration": D}`——第一笔伤害结算吃到 65% 增伤后实例即移除；会心 `critical`（`effect_chance: 0.2`）**不带 uses**（"持续1回合"= 该次行动期间会心率都 +20%）。`D` 用测试锁定（敌先手/后手两种受伤位置，预期 1 或 2）。

### 4.2 击其惰归：记录状态 + on_action_start_states 结算（用户指定架构）

**不做准备战法**。结构：主动 40% 发动（本回合行动时）→ 给**自己**施加特殊状态 `ji_qi_tuo_gui`（duration 99）→ 状态在持有者每次受到伤害时**累计实际损兵** → 下次行动开始的 `on_action_start_states` 阶段读累计值分支结算 → 结算后自移除（settle_mode: remove）。

需要**两个新特殊状态原语**（`special_states.py` + 受击钩子）：

1. **`track_damage_taken`**（通用记录原语）：持有者每次受到伤害（不限类型），把该次实际损兵累加进状态实例运行数据 `tracked_damage`。挂点复用受击结算后的现有钩子位（实施时查 `damage_taken_up` / `damage_received_down` 原语的挂点同位）。
2. **`action_start_damage_branch`**（行动开始分支结算原语）：持有者行动开始时读 `tracked_damage`：
   - **真分支**（`tracked_damage ≥ threshold_ratio × max_troops`）：恢复自身兵力（治疗率 296% × 施加者实时统率，走 `treatment_formula_system`）+ 施加 `arena_incoming_down`（STRATEGY、0.25、rate_scaling DEFENSE 250/350/1、cap 0.5、duration 1）；
   - **假分支**：对敌军全体造成兵刃伤害（154%，复用 `action_start_damage` 的伤害执行路径，目标参数化为敌军全体）；
   - 结算后移除状态（缺省 remove）。

参数放 `special_states` 定义（虎嗔模式：定义即战法专属）：

```jsonc
"ji_qi_tuo_gui": {
  "name": "击其惰归", "side": "buff",
  "effects": [
    {"kind": "track_damage_taken"},
    {"kind": "action_start_damage_branch",
     "threshold_ratio": 0.2,
     "heal": {"heal_coefficient": 2.96, "attribute": "DEFENSE"},
     "buff_state": {"state_id": "arena_incoming_down", "rate": 0.25,
                    "damage_type": "STRATEGY",
                    "rate_scaling": {"attribute": "DEFENSE", "a": 250, "b": 350, "c": 1},
                    "rate_cap": 0.5, "duration": 1},
     "fallback_damage": {"damage_type": "WEAPON", "coefficient": 1.54}}
  ]
}
```

战法条目：

```jsonc
"ji_qi_tuo_gui": {
  "name": "击其惰归", "type": "ACTIVE", "activation_chance": 0.4,
  "target": "SELF",
  "apply_states": [{"state_id": "ji_qi_tuo_gui", "duration": 99, "stack_mode": "refresh"}]
}
```

- 重复发动（状态还在时再发动）：同来源重施=**刷新**（累计清零重记）——`stack_mode: "refresh"` 显式声明。
- 治疗按**结算时**施加者（= 持有者自己）的实时统率（自施加状态，与"受统率影响"字面一致）。
- 战报：结算行（治疗/全体兵刃/减伤施加）实施时按现成行格式拟，冒烟时给用户核对。

### 假设区（已随追加确认；实现细节仍在此列出备查）

- 阈值判定取 `≥`、**无** max(100, …) 保底。
- "下一个攻击" = 一次伤害结算（多段战法只有第一段吃增伤——与 uses: 1 消费口径一致）。
- `duration: 99` + 结算自移除；持有者在结算前阵亡则状态随单位出局清理。
- uses 与重施：再施加按最新值重置（不叠加剩余次数）。
- 会心 uses 的消费口径：判定读取即扣（若引擎挂点不便，改触发才扣并回报）。

## 5. 实施步骤

1. **框架 A（uses 通用化，§4.1）**：config 解析放宽 + 账本 + 增减伤/会心消费点 + 抵御/警戒回归不动；`validate_skills.py` 若有 state 键清单同步。
2. **框架 B（击其惰归原语，§4.2）**：`special_states.py` 两个原语 + 受击累计挂点 + 行动开始分支结算 + `config.py` 原语解析（未知 kind 报错）；`--list state-names` 重取权威清单。
3. **数据**：`data/skills.json`——`special_states` +1（`ji_qi_tuo_gui`）、`skill_library` +2（`gang_yong_wu_qian` / `ji_qi_tuo_gui`，锚点 Edit）；`data/skill_config.json` +2 条（description 逐字照抄、tags 8 键、来源 `sanzhan_official`；不绑定自带槽，走携带）。
   - 刚勇无前条目形状：`type: PASSIVE` + `target: SELF` + 触发器（`DAMAGE_RECEIVED` + `damage_types: ["WEAPON"]` + `chance: 1.0`，主体受击者=自己，R5 显式核对）→ `group(SELF)` 施加 critical（effect_chance 0.2, duration D）+ arena_outgoing_up（0.65, uses 1, duration D）。
4. **测试**：
   - `tests/test_state_uses.py`（新，uses 框架）：任意状态可写 uses；增减伤消费（outgoing 一次伤害后移除、incoming 按类型过滤扣减、多实例互不影响——两个来源各 uses:1 时各扣各的）；会心消费；未实装族报错；重施重置；耗尽移除走物理包装（缓存失效）。
   - `tests/test_gang_yong_wu_qian.py`：受兵刃触发 / 受谋略不触发（负向）；会心率提升；增伤仅第一笔（多段第二笔回落）；敌先手/后手 duration 覆盖；重复受伤刷新。
   - `tests/test_ji_qi_tuo_gui.py`：累计记录（多笔、不分类型）；真分支（治疗量=公式、减伤幅度=缩放后、仅谋略生效兵刃不受影响）；假分支（敌全体 154% 兵刃）；结算后移除；再发动刷新重记；镜像不串线。
   - 全量对比基线：1309 用例、4 个既有失败。
5. **冒烟**：`smoke_skill.py` 40 种子，统计对照拆解表；uses 耗尽战报行、击其惰归结算行文案给用户核对。
6. **收尾**（finish.md 清单）：`validate_skills.py --counts`（三战 97→99、special_states 8→9、用例数与文件数更新）；CUSTOM_SKILLS 两镜像（5.1 `uses` 行重写——"任意状态可写、消费点清单"、5.2.3 原语表 +2、会心/一次性增伤写法）；阅读指南 v4.82 版本行 + §9 测试表 + special_states 计数；暂未实现清单（假设区留档）；data/README（v4.82 条目：uses 通用化 + 两原语 + 两战法）；skill references（cheatsheet `uses` 行与原语表）；记忆更新。

## 6. 完成定义

- [ ] 两个战法入库且 `validate_skills.py` 全绿（三战 99 + 测试 39、special_states 9）
- [ ] uses 通用化：增减伤/会心消费点实装且有测试；未实装族报错不产生死键；抵御/警戒行为不变（回归）
- [ ] 拆解表每行有对应测试断言；全量只剩 4 个既有失败
- [ ] 冒烟统计与拆解表逐条对上；uses 耗尽与击其惰归结算的战报行经用户核对
- [ ] 假设区留档进暂未实现清单与 notes；文档与记忆同步完成；不提交 git

## 7. 执行记录（2026-12-05，v4.82 落地）

### 完成情况对照（第 6 节）

- [x] 两战法入库，`validate_skills.py` 全绿 + counts 全绿（三战 99 / special_states 9 / config 138 / 用例 1330 / 测试文件 107）
- [x] uses 通用化：`state_uses.py`（新文件）——账本按 (owner, state, 来源战法)、施加点乐观登记（覆盖式，重施=重置）；消费订阅 DAMAGE_DEALT（outgoing/final/critical 扣造成者、incoming/final_incoming 扣受击者且按 ArenaModifierParams.damage_type 匹配）；耗尽 `lifecycle.remove` 移除；未实装族解析报错（config `_USES_ALLOWED_STATE_IDS` 与 state_uses 表一致性有测试锁定）；抵御/警戒不受影响（回归 48/48）
- [x] 两原语：`track_damage_taken`（skill_trigger_system.on_damage_dealt 累计 + STATE_APPLIED/REFRESHED 清零订阅）+ `action_start_damage_branch`（行动开始分支：治疗走 treatment_formula_system、buff_state 走 ActionExecutor forced_targets、假分支逐目标查判负锁存；结算后移除并清账本）
- [x] 测试：新增 test_state_uses（8）+ test_gang_yong_wu_qian（6）+ test_ji_qi_tuo_gui（5）= 19 例全绿；全量 1330（1326 通过，**4 个既有失败不变**）；parity 金样 regen 3110 条（+100：两新战法 ×2 阵容 ×50 种子）79/79
- [x] 冒烟 40 种子：击其惰归两分支均有活动（假分支敌全体兵刃 540/666/681、真分支治疗合计 7645）；刚勇无前触发 89 次（增益型不直接造伤，会心状态获得/刷新/移除战报齐全）
- [x] 文档：CUSTOM_SKILLS 两镜像（md5 一致）、阅读指南（v4.82 版本行 + 计数 + state_uses 框架行 + 3 个测试行）、data/README（v4.82 条目 + 计数）、暂未实现清单（头部 + 近似留档）、skill references（cheatsheet uses 行）、README 计数
- [ ] git 提交：未做（遵守约定）

### 执行中发现与修正

1. **DAMAGE_RECEIVED 缺省不筛主体**（既有框架行为）：刚勇无前首版漏写 `subject_side`，调试发现"甲打乙的兵刃伤害"也会触发甲的"受击"触发器（`_dispatch_event` 全量迭代绑定，主体筛选只靠 conditions 的 subject_side；库内全部既有 DAMAGE_RECEIVED 条目都显式写了 TEAM/SELF）。已补 `subject_side: "SELF"` 并写入版本行教训。
2. **战斗结束清场**：结束后 `states` 被引擎清空——断言"实例仍在"必须在事件流内做（测试用 DAMAGE_DEALT 订阅快照），不能在 `run()` 之后查。
3. **duration 1 已覆盖"下次行动"**：乙先手每回合普攻打甲 → 每回合刷新重施加（v4.62 同来源刷新），实测 duration 1/2/3 行为一致（基线 97/91 → 149/142，两回合都吃到增伤）——按字面"持续1回合"取 duration 1。
4. **冒烟阵容的请求键**是 `carried_skill_uids`（不是 carried_skills）；标签词表用"自身"不用"自己"（test_data_files 断言拦截）。
5. skills.json 整体重排（json.dumps indent=2）顺带规范化了两处历史手工格式（枪舞如风 target_count 缩进、文件尾换行），diff 无内容丢失。

### 假设区最终口径（已随计划确认）

阈值 `>= threshold_ratio × max_troops`、无 100 保底；"下一个攻击"= 一次伤害结算；记录状态 duration 99 + 结算自移除；持有者结算前阵亡随单位清理。

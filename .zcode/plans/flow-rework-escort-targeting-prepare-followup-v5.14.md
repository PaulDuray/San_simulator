# v5.14：事件与伤害流程完善——护卫时机前移 + 目标选择优先级（锁定/嘲讽/挑拨/混乱）+ 战法时机（目标发布/准备流程）+ 附加动作

> 2026-12-19 用户批准。流程口径以本文「新流程」为准，文档同步时照此写入
> `Guide/对战回合与阶段说明/ROUND_PHASES.md`。

## Context

用户重申了普攻与战法两条流程，并修正了护卫转移时机（原在伤害计算内部、
原目标先掷规避）。对照代码实测，现状五处不符：

1. 护卫转移在伤害计算内部，原目标先掷规避、原目标与护卫者各触发一次伤害前；
2. 普攻是「嘲讽 → 援护 → 锁定」，锁定压过嘲讽；
3. 战法锁定与挑拨单体并存时直接崩溃（`skill_resolver.py:540` ValueError）；
4. 锁定对所有敌方目标生效（含明确指向的）；挑拨在动作层完全没有处理；
5. `ACTIVE_SKILL_CAST` 在选目标之前就发，准备类战法的「战法发动后」在准备回合就发。

## 已裁决口径

- **护卫**在「被选择为伤害目标」转移，早于「造成/受到伤害前」；原目标不掷规避、
  不触发伤害前，只有攻击者与护卫来源触发。
- **普攻**：锁定 → 嘲讽覆盖锁定 → 援护。**战法**：锁定 → 挑拨覆盖；两者只对
  随机敌军单体/群体生效（带过滤的随机目标算，但指定目标须在候选池内）；敌军
  全体、明确指向、目标固定的普攻（决斗、指定目标的额外普攻）不受影响。
- **混乱**压过锁定/嘲讽/挑拨。
- 神机妙算取消窗口留在「发动战法」；护卫转移后「命中后」不发而「战法发动后」照发。
- **准备类战法**：现有「准备开始」事件（`PREPARE_SKILL_START`，库内千里走单骑
  在用）保留在准备前效果之前（挪到取消窗口之后）；准备前效果之后另发新事件。
- **不设「伤害完成」时机**：伤害动作的附加动作模块挂在「造成/受到伤害后」。
  例：b 规避了当锋摧决的伤害，伪报就不施加。

## 新流程（定稿）

**普攻**：发动普攻前（许可检查）→ 发动普攻 `NORMAL_ATTACK_START`（新）→ 普攻
目标选择（混乱 > 嘲讽 > 锁定 > 随机）→ 被选择为普攻目标（援护）→ 普攻目标发布
`NORMAL_ATTACK_BEFORE` → 伤害目标选择 → 被选择为伤害目标（护卫）→ 造成/受到
伤害前 → 造成/受到伤害时（规避、抵御、伤害计算）→ 造成/受到伤害后 → 突击 →
普攻命中后。

**战法**：发动战法前（许可检查）→ 发动战法 `*_SKILL_BEFORE`（神机）→ 准备检查
→ 战法目标选择（混乱 > 挑拨 > 锁定 > 原模式）→ 被选择为战法目标 → 战法目标发布
`*_SKILL_CAST` → 伤害目标选择 → 护卫 → 伤害前 → 伤害时 → 伤害后 → 战法发动后
`*_SKILL_AFTER`。

准备检查分支：发「准备开始」`PREPARE_SKILL_START` → 无准备前效果：发「开始
准备」`PREPARE_STARTED`（新）→ 下次行动发「准备完成」`PREPARE_FINISHED`（新）→
正式流程；有准备前效果：准备前效果走战法目标选择到造成/受到伤害后 → 发「准备
前效果完成」`PREPARE_EFFECTS_FINISHED`（新）→ 开始准备 → 下次行动准备完成 →
正式流程。跳过准备（锦囊妙计/准备减回合）与明策强制发动：开始准备、准备完成
紧挨着发，同回合走完。

「被选择为普攻/战法/伤害目标」三个时机只做内部步骤，用来容纳援护、护卫以及
后续可能出现的其他状态，不做成可挂触发器的事件。

## 一、引擎：护卫转移前移（VENDORED v5.14 批）

`sgs_v2/battle_core/damage_system.py`

- `calculate()` 改为薄包装：非 `snapshot_only` 时先咨询
  `_target_redirector(context, request)`，命中则 `replace(request,
  target_id=护卫者)`，再走原流程，返回值统一 `replace(result,
  redirected_to=护卫者)`（命中与被规避两条路径都标记）。
- 原流程体改名 `_calculate_flow`：删除两段编排块（evasion → 重定向 → 递归 →
  no_evasion），改为单次 `resolve_hit(phase="full")`；移除 `_escort_consumed`
  参数。效果：BEFORE_DAMAGE、免疫、会心、规避、抵御、公式全部只对护卫者走一遍。
- `stage11_state_runtime.resolve_hit` 的 `phase` 参数保留不动。

护卫跟随点补齐（伤害实际落在谁身上就按谁算）

- `normal_attack_system.py`：群攻锚点与引擎反击判定的目标由 `actual_target_id`
  改为 `damage.target_id`。现状原目标没受伤却会反击、群攻锚在原目标上。
- `cleave_derived_damage_system.py` `_event`：事件目标改用 `result.target_id`。
- `battle_arena/action_executor.py` `_record_last_action_damage`：记录
  `damage_result.target_id`。

## 二、普攻目标选择（框架）

`battle_arena/active_skills.py` `TriggerAwareTargetResolutionSystem.resolve`、
`battle_arena/skill_trigger_system.py`

- 新增时机 `NORMAL_ATTACK_START`（发动普攻，目标选择前）与适配方法
  `on_normal_attack_start`：先派发它，再调引擎解析（混乱 > 嘲讽 > 随机 > 援护）。
- 新方法 `apply_normal_attack_target_rules`：原目标处于混乱 → 不动；有生效嘲讽 →
  不动（嘲讽覆盖锁定）；否则若锁定触发器写了 `arena_pending_attack_redirect` 且
  目标存活 → 改指敌军主将并对新目标重做援护与援护驱散（沿用
  `on_normal_attack_before` 里现有的 LOCK/GUARD 替换逻辑）。
- `on_normal_attack_before` 只保留「普攻目标发布」派发，不再处理锁定。
- `execute_extra(target_id=...)`：不发 `NORMAL_ATTACK_START`、不受锁定/嘲讽；
  援护与目标发布照旧。决斗与反击本来就不经过这条链，不动。
- `battle_arena/config.py` `_parse_triggers`：`redirect_normal_attack` 只允许挂在
  `NORMAL_ATTACK_START` 上，别处报错。

## 三、战法目标选择（引擎适配器 + 动作层）

- `battle_arena/builder.py` `_make_skill_target_lock_adapter`：施放者处于混乱 →
  不生效；单体目标且施放者有生效挑拨 → 让位（崩溃随之消失）。
- `sgs_v2/battle_core/provocation_integration.py`：删掉永不生效的
  `CONFUSION_CONTROLS_TARGET_DECISION` 判定，改为直接查施放者是否处于混乱（VENDORED）。
- `battle_arena/action_executor.py` `_apply_skill_target_lock` 改为
  `_apply_skill_target_rules`（实际生效点，现状完全不处理挑拨）：
  - 仅对随机敌军模式生效：`SINGLE_RANDOM_ENEMY`、`CHOOSE_N_RANDOM_ENEMY(IES)`、
    `SINGLE_ENEMY_SPEED_BELOW_SELF`。
  - 混乱 → 不动。挑拨来源在候选池内：单体 → 挑拨来源；群体 → 必含。无挑拨
    （单体）或群体：锁定主将且须在候选池内。
  - 候选池由 `_select_action_targets_base` 抽出的小函数提供。无锁定/挑拨/混乱时
    逻辑与随机数消耗零变化。

## 四、战法时机与准备流程（框架）

`battle_arena/active_skills.py`、`skill_trigger_system.py`

- `ACTIVE/ASSAULT_SKILL_CAST`（战法目标发布）从 `_notify_skill_before_cast` 里移出，
  改在目标确定后派发，payload 带目标与段标记；`TRIGGER_TARGET` 仍为施放者。挂点：
  载体组解析成功后立即发；无载体时由 `_select_action_targets` 包装层在首次选出
  非空目标时回调。准备前效果段与正式段各发一次。
- `_run_prepared` 重排：
  - 准备回合：恐惧 → 发动率 → `*_SKILL_BEFORE`（取消窗口）→ `PREPARE_SKILL_START`
    → 跳过/减回合判定 → 准备前效果（`CAST` 随目标选择发）→
    `PREPARE_EFFECTS_FINISHED` → `PREPARE_STARTED` → 明策。
  - 第二回合：恐惧 → `PREPARE_FINISHED` → 正式计划 → `*_SKILL_AFTER`（只在这里发一次）。
  - 跳过准备：准备前效果 → 准备前效果完成 → 开始准备 → 准备完成 → 正式计划 →
    发动后，同回合完成。
- `force_cast_skill`（明策/强制发动）：不发发动前与准备开始（现状），中间补三个
  新事件，发动后在最后。
- 三个新事件 `restrict_owner=True`，与 `on_prepare_started` 同款；战报行
  「准备发动…进入准备」「准备完成，发动」不变。

## 五、附加动作（挂「造成/受到伤害后」，不新增时机）

- `battle_arena/config.py` `parse_damage_spec` + `_DAMAGE_SPEC_KEYS`：新增
  `follow_up`（动作列表，经 `_parse_actions`）。解析期拒绝：内部动作写 `target`、
  再嵌套 `follow_up`、容器与流程类动作（group/repeat/conditional/duel/normal_attack/
  redirect/force_cast/cancel）。未写目标的动作规范化为 `TRIGGER_TARGET`。
- 触发判定与「伤害后」触发器完全一致：实际损兵 > 0，或抵御把伤害降为 0；被规避、
  免伤、减到 0、执行权被拒（俘虏）都不执行。
- `battle_arena/action_executor.py` `_execute_damage`：拿到 `damage_result` 后按上面
  判定，若 `damage_result.target_id` 存活且战斗未终结 →
  `self.execute(spec.follow_up, trigger_target=该单位)`。目标继承伤害目标，护卫转移
  后落护卫来源。
- 执行顺序：伤害后观察者 → 附加动作，与现行原生写法「伤害之后接施加状态」的顺序一致。
- `DamageSpec` 加字段；`test_action_field_consumption` 自动覆盖。

## 六、数据

- `data/skills.json`：陷阵突袭、天下无双的锁定触发器事件 `NORMAL_ATTACK_BEFORE`
  → `NORMAL_ATTACK_START`，其余不动。天下无双同触发器里的洞察照旧生效。
- 库内「造成…伤害并使其 XX」句式战法本轮不迁移。执行时用脚本盘点清单交用户逐个
  裁决，另起一轮迁移。

## 七、测试

新增 `test_flow_v514_escort.py` / `test_flow_v514_normal_attack.py` /
`test_flow_v514_skill_targets.py` / `test_flow_v514_preparing.py` /
`test_flow_v514_follow_up.py`。

既有测试修订：`test_st_dian_wei.py`、`test_damage_pipeline_v512.py`、
`test_trigger_timings.py`、`test_official_completion.py`、
`test_action_timing_events.py`、`test_st_shen_lv_bu.py`、`test_official_round2.py`。

## 八、文档

`ROUND_PHASES.md`（2.4.1 普攻内部顺序、准备战法步骤、单次伤害结算、判定时点速查表、
两条流程定稿）；`VENDORED_ENGINE_NOTICE.md` v5.14 批；`CUSTOM_SKILLS.md` 与
cheatsheet（事件表 +4、`NORMAL_ATTACK_BEFORE` 语义、锁定适用范围与优先级、
`follow_up` 键、准备流程）；`状态说明.md`（嘲讽/挑拨/护卫/援护/混乱条目）；
`暂未实现部分`（混乱对战法目标只压制锁定与挑拨）；过期注释清理；阅读指南 v5.14 行
与 §9；AI协作日志。

## 验证

1. 每节落地后跑对应新旧测试，全部完成后全量回归（基线 1699 全绿）。
2. parity：先跑不 regen 看 diff。预期变化两类——带锁定触发器的队伍（锁定掷骰前移
   到选目标之前）、准备类战法与「战法发动后」观察者同队；逐类归因后 regen。
3. smoke 40 种子：舍身卫主 + 天下无双 + 陷阵突袭 + 需准备战法 + 发动后观察者混合阵容。
4. 网页实测（内置浏览器）。

## 收尾

commit + push；计划文件补执行记录；记忆。

## 风险

- RNG 流：锁定掷骰与选目标的先后互换、准备类「发动后」后移，都会平移相关对局的
  随机数。parity 金样若含这些队伍会出现预期内变化，按类归因留档。
- 引擎三处改动（护卫前移、反击与群攻锚点、挑拨适配器）升级引擎后需重放，登记 VENDORED。

## 执行记录（2026-12-19 执行完毕）

### 1. 落地结果

- **引擎（VENDORED v5.14 批）**：`damage_system.calculate` 改薄包装（入口咨询
  重定向器换目标，返回值统一 `redirected_to`），原流程体 `_calculate_flow` 单次
  `resolve_hit(phase="full")`；`normal_attack_system` 普攻 fact / 群攻锚点 / 反击判定
  改用 `damage.target_id`；`cleave_derived_damage_system._event` 事件目标跟随
  `result.target_id`；`provocation_integration` 删死开关，混乱直接压过挑拨；
  `events.py` 仅更正注释。
- **框架**：新 `target_rules.py`；`active_skills.py`（`TriggerAwareTargetResolutionSystem`、
  `_cast_publisher`、`_execute_plan(on_admitted=)`、`_run_prepared` 重排、
  `_publish_prepare_wait`）；`skill_trigger_system.py`（`NORMAL_ATTACK_START`、
  `apply_normal_attack_target_rules`、`on_normal_attack_before` 只发布、`on_skill_cast`、
  三个 `PREPARE_*` 事件）；`action_executor.py`（`_CURRENT_SYSTEMS` / `_FIRST_TARGET_HOOK`
  ContextVar、`execute(on_targets_selected=)`、`_apply_skill_target_rules`、附加动作执行）；
  `builder.py`（挑拨适配器的混乱判定）；`config.py`（事件表 +4、`redirect_normal_attack`
  只允许 `NORMAL_ATTACK_START`、`DamageSpec.follow_up` 与 `_parse_damage_follow_up`）。
- **数据**：`skills.json` 陷阵突袭、天下无双的锁定触发器事件 + 天下无双 notes。
- **测试**：新增 `test_flow_v514_escort`（8）/ `_normal_attack`（7）/ `_skill_targets`（7）/
  `_preparing`（6）/ `_follow_up`（9）；既有修订 7 文件。

### 2. 执行中修正（偏离计划之处）

1. **强制发动补发目标发布**：v4.73 起 `force_cast_skill`（明策 / `force_cast`）不派发
   BEFORE / CAST。v5.14 把 CAST 改成「战法目标发布」后，就成了「发发动后却不发目标
   发布」，与「只要有目标发布就发发动后」矛盾——现改为照常发目标发布（准备前效果段与
   正式段各一次），BEFORE / `PREPARE_SKILL_START` 仍不发（没有取消窗口）。
2. **锁定 + 援护并存时的驱散意图目标**：旧实现锁定后再被援护时，`intended_attack_target`
   取锁定前的目标，导致援护驱散永不触发；现锁定后被援护时意图目标 = 锁定目标。
3. **援护驱散只在一处掷**：规则函数（`apply_normal_attack_target_rules`）不掷驱散，
   统一在目标发布（`on_normal_attack_before`）处按最终结果判定，避免双掷。
4. **附加动作解析期拒绝**：计划列了 target / 嵌套 / 容器与流程类；实际另拒绝
   `target_count` 与空列表。
5. **`_record_last_action_damage` 的目标**：执行器返回 `DamageEffectResult`，取
   `resolution.damage.target_id`（跟随护卫转移）。
6. **cleave 锚点测试的 setup**：原目标受护时溅射还会再转给护卫者，测试不具区分性——
   改为让护卫者被主伤害打死，断言溅射落在原目标与第三人。
7. **`PREPARE_*` 事件 `restrict_owner=True`**：测试探针必须挂施放者自己的战法；明策只在
   「有准备战法开始准备」时触发，测强制发动要另备一个准备战法来触发它。
8. **计划「既有测试修订」里的 `test_official_round2`**（跳过准备）实际无需改动。
9. **未单测**：引擎反击状态（`counterattack`）库内不可配置，反击跟随护卫转移只有代码审读。

### 3. 验证

- 全量 `Ran 1736`，1734 通过、2 跳过，全绿。
- parity 金样零差异、不 regen（锁定类是纯触发器条目不在金样内）。改用
  `git archive HEAD:battle_arena` 自包含对照树定向比对（60 种子）：陷阵突袭 + 嘲讽
  67% / 33% → **100% 打嘲讽来源**；无嘲讽分布不变（锁定掷骰前移致逐种子平移，胜负 60/60
  不变）；准备类 + 发动后观察者从准备回合挪到正式回合。
- smoke：3 阵容 × 40 种子 × 8 回合 0 崩溃（护卫 + 锁定 + 嘲讽 / 挑拨 + 准备 + 观察者 +
  附加动作 + 神机 / 锦囊 / 援护混合）。
- 网页实测（8123 内置浏览器）：EX高顺（陷阵突袭）前 4 回合嘲讽期内普攻全打 ST神吕布、
  到期后恢复；ST典韦护卫转移伤害落护卫来源；EX吕布辕门射戟两回合战报行不变。
- `validate_skills.py --counts` 全 OK；三份文档镜像 `same=True`。

### 4. 库内「造成伤害并使其 XX」盘点清单（待用户逐个裁决，本轮不迁移）

> **状态更新（2026-12-19）**：本清单已按 **v5.15** 执行，裁决与落地结果见
> `follow-up-migration-and-per-target-chance-v5.15.md`——迁移 7 条（6 个突击 + 梦·威震华夏）；
> 横扫千军 / 威震华夏 / 高橹连营及其余条目按裁决不绑定。下文为裁决当时的盘点原文，留档。

现状：这些战法的伤害与状态落在**同一次目标选择**的同一批目标上，但伤害被护卫转移时
状态仍落原目标、伤害被规避时状态照常施加。迁到 `damage.follow_up` 后：状态跟随实际伤害
目标、伤害被规避 / 减到 0 时不施加、目标被打死则跳过。已实测 `follow_up` 在 `group`、
`repeat>group`、触发器动作、`conditional` 分支覆盖的 `group` 四种位置都落在各自伤害目标上。

**甲类：伤害与状态同目标（候选迁移）**

| # | 库 | id | 名称 | 描述原句 | 现行写法 | 迁移注意 |
|---|---|---|---|---|---|---|
| 1 | 三战 | `dang_feng_cui_jue` | 当锋摧决（突击） | 普通攻击命中后对目标造成182%谋略伤害，并施加伪报1回合 | 顶层 `damage` + `apply_states(false_report)` | — |
| 2 | 三战 | `su_cheng_qi_li` | 速乘其利（突击） | 对目标发动一次兵刃攻击（185%）并计穷1回合 | 顶层 `damage` + `apply_states(silence)` | — |
| 3 | 三战 | `bao_li_wu_ren` | 暴戾无仁（突击） | 兵刃攻击（196%），并使其进入混乱状态，持续1回合 | 顶层 `damage` + `apply_states(confusion)` | — |
| 4 | 三战 | `yong_guan_san_jun` | 勇冠三军（突击） | 猛攻（180%），并使其进入震慑状态，持续1回合 | 顶层 `damage` + `apply_states(stun)` | — |
| 5 | 三战 | `zhi_ge_wei_wu` | 止戈为武（突击） | 兵刃攻击（195%）并对其施加1回合缴械 | 顶层 `damage` + `apply_states(disarm)` | — |
| 6 | 三战 | `wei_zhen_hua_xia` | 威震华夏（主动·准备） | 对敌军全体进行猛攻（180%）并有50%概率（主将65%）施加1回合缴械、计穷 | 顶层 `damages` + `actions`：conditional（主将分支 overrides）→ `repeat(min=max=1, chance_all 0.5)` → `state(disarm / silence, FIXED_ALL_ENEMIES)` | **概率语义会变**：现在是「整组一次判定，中则全体施加」；改 follow_up 后变成「每个受击目标各掷一次」 |
| 7 | 三战 | `meng_wei_zhen_hua_xia` | 梦·威震华夏（主动·准备） | 猛攻（180%），并使**受到伤害的目标**中武力与智力之和低于自身的敌军单体获得恐惧（每发动一次概率 −25%） | 顶层 `damages` + `actions`：conditional 按施放次数四分支 → `state(fear, FIXED_ALL_ENEMIES, target_attributes_sum_below_actor, effect_chance 1 / .75 / .5 / .25)` | 原文写「受到伤害的目标」，现行不看是否真受到伤害；同 #6 逐目标判定 |
| 8 | 三战 | `zhan_jiang_qian_qi` | 斩将搴旗（主动） | 对敌军群体（2人）造成兵刃伤害（118%），并有50%概率（受武力影响）对其施加1回合计穷 | `group(随机敌军 2 人)`：`damage` → `state(silence, chance 0.5 + scaling)` | — |
| 9 | 三战 | `jiang_men_hu_niang` | 将门虎女（主动） | 对敌军群体（2人）造成兵刃伤害（128%）及虎嗔；叠满 3 次时立即结算虎嗔并造成1回合震慑 | `group(随机敌军 2 人)`：`damage` → `state(hu_chen)`；叠满触发器 `STATE_STACKS_REACHED`：虎嗔结算 `damage` → `state(stun)` 同打 `TRIGGER_TARGET` | 两处都要迁 |
| 10 | 三战 | `dao_chu_ru_ting` | 刀出如霆（主动） | 对敌军单体造成兵刃伤害（180%）及掠阵状态，重复3次 | `repeat(3) > group(随机敌军单体)`：`damage` → `state(lve_zhen)` | — |
| 11 | 三战 | `wu_lei_hong_ding` | 五雷轰顶（主动·准备） | 5次136%谋略攻击，每次独立选择目标；每次伤害后有30%概率施加震慑1回合 | `repeat(5) > group(随机敌军单体)`：`damage` → `state(stun, chance 0.3 + TARGET_STATE bonus)` | — |
| 12 | 三战 | `ji_feng_zhou_yu` | 疾风骤雨（主动） | 3-4次兵刃攻击，第3次和第4次攻击额外附带1回合禁疗 | `repeat(3-4) > group`：`damage` → `state(healing_ban, iteration_index_min 3)` | — |
| 13 | 三战 | `cui_feng_duan_ren` | 摧锋断刃（突击） | 3次兵刃攻击（66%）；**若目标武力低于自身**，使其造成伤害降低20%（1回合，可叠加） | `repeat(3) > group(随机敌军单体)`：`damage` → `state(arena_outgoing_down, target_attribute_below_actor ATTACK)` | 分号后的条件句，是否算绑定需裁决 |
| 14 | 三战 | `gao_lu_lian_ying` | 高橹连营（指挥） | 对敌军单体造成兵刃伤害（82%）并有50%概率使其受到伤害提高6%（可叠加2次），首回合额外造成缴械 | 触发器 `ACTION_START_SKILLS`：conditional → `group(随机敌军单体)` × 2-3 发：`damage` → `state(arena_incoming_up 0.06)` →（首回合）`state(disarm)` | 现行写法里「受到伤害提高」**没带 50% 概率**（每次发射必施加）——v4.96 落地口径，与描述字面不同，迁移时一并裁决 |
| 15 | 三战 | `qiang_wu_ru_feng` | 枪舞如风（主动） | 自身本回合发动普通攻击后，对目标造成兵刃伤害（240%）及掠阵状态 | 触发器 `NORMAL_ATTACK_AFTER`：`damage(TRIGGER_TARGET)` → `state(lve_zhen, TRIGGER_TARGET)` | — |
| 16 | 三战 | `heng_sao_qian_jun` | 横扫千军（主动） | 对敌军全体造成100%兵刃伤害，若目标已处于缴械或计穷状态则有30%概率使目标处于震慑状态 | `damage(敌军全体)` → `conditional(iterate 敌军全体, any(has_state disarm / silence)) > state(stun, chance 0.3)` | 「使目标处于震慑」的目标是受击目标；伤害被规避时是否还能震慑需裁决 |
| 17 | 测试 | `arena_weapon_and_silence` | 当锋摧决（主动） | 对随机敌军造成140%兵刃伤害，并施加技穷2回合 | 顶层 `damage` + `apply_states(silence)` | 用户举例的原型 |
| 18 | 测试 | `my_strategy_dot` | 焚营燎原（主动） | 对随机敌军造成80%谋略伤害，并施加灼烧3回合 | 顶层 `damage` + `apply_states(burn)` | — |
| 19 | 测试 | `my_weapon_active` | 裂阵斩（主动） | 对全体敌军造成115%兵刃伤害，并有50%概率施加缴械2回合 | 顶层 `damage` + `apply_states(disarm, chance 0.5)` | — |

**乙类：目标独立或顺序相反（不建议迁移，列出备查）**

- 辕门射戟（三战 / 测试库）：伤害打属性最高单体，状态给敌军全体。
- 连环计、十面埋伏、神机莫测、火烧连营：先施加状态、后造成伤害。
- 锦帆军：普攻后给目标溃逃，走 `NORMAL_ATTACK_AFTER`（本就只在命中后触发）。
- 神火计：「造成谋略伤害后 50% 对目标施加灼烧」走 `DAMAGE_DEALT` 触发器（本就只在真实
  伤害后触发，目标即实际受击者）。
- 测试库同心协力 / 同心破阵：状态先于伤害且目标各异。

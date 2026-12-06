# 治疗转移战报归因 + 统计归属（移花接木）v4.88

## 1. 背景（用户 2026-12-06 报告 + 三条口径）

治疗被 `heal_transfer`（移花接木）转移时，转移目标的战报行**沿用原治疗战法归因**，产生误导：

- 例 1：SP貂蝉移花接木把敌军的临危救主治疗转给我军 → 战报显示「因为敌军a的【临危救主】的作用，敌军b使 我军c 恢复 xx 兵力」——读起来像敌军在治疗我军；
- 例 2：刘宏操权御衡治疗敌军（`on_target_success` 的 recovery 目标=被偷敌军）被转移 → 「因为刘宏的【操权御衡】的作用，刘宏使 XX 恢复 xx 兵力」——看起来像操权御衡直接治疗了转移目标。

## 2. 现状调研结论

- 转移结算在引擎 `recovery_system.py` `_resolve_healing_transfer`（L429-441 调用点）：转移部分用
  `dataclass_replace(request, target_id=转移目标, amount=转移量, suppress_healing_transfer=True)`
  递归 `resolve`——**request 的 source_id / source_skill_id 原样保留**（原治疗者 + 原战法），
  事件、战报、统计、账本完全不知道发生了转移、是谁转移的。
- 转移行渲染在 `report.py` TROOPS_RECOVERED 分支（L687-702）：v4.85 换执行者句式（例 1）/ 普通
  句式 `（来源 {actor}）`（例 2）——两个分支都会误导。
- `heal_transfer` 库内唯一消费者 = 移花接木（`transfer_target: SELF`，挂 FIXED_ALL_ENEMIES）；
  测试库无。特殊状态原语 `healing_transfer`（锦帆军等）库内 0 命中——同一结算点，顺带覆盖。
- `heal_transfer` 状态实例的 `source_skill_id` = 移花接木、`source_id` = SP貂蝉（executor state
  动作施加时携带）✓——转移来源（战法 + 施加者）直接从实例读，不写死"移花接木"。
- 统计三处消费点：`report.summarize` 战法条目 recovery（按 source_owner + source_skill 归属）；
  武将/队伍 `troops_recovered`（按**受益者**记，天然正确）；`recovery_observer.py` 溢出账本
  （`meters.heal_overflow / heal_dealt / heal_requested` 按 `request.source_id` 治疗来源单位记）。

## 3. 触点清单与处置

| # | 触点 | 现状 | 处置 |
|---|---|---|---|
| 1 | TROOPS_RECOVERED 转移行 | 原战法归因（两种句式都误导） | **本次修复**（口径①） |
| 2 | RECOVERY_PREVENTED 转移目标被禁疗 | 「{目标} 的治疗被阻止」，无转移归因 | **本次修复**（口径②） |
| 3 | 战法统计条目：转移治疗量计入**原战法** recovery | 敌军战法统计含转给我军的治疗量 | **本次修复**（口径③：改归移花接木条目） |
| 4 | 溢出账本 `heal_overflow`（及 heal_dealt / heal_requested） | 转移部分按原治疗来源记 | **本次修复**（口径③：改按转移战法施加者记） |
| 5 | 武将 / 队伍 troops_recovered | 按受益者（转移目标）记 | 不动（天然正确：受益队即"队伍的治疗账本"） |
| 6 | 持有者保留部分的治疗行 / 保留部分统计与账本 | 原句式、归原战法 | 不动（正确：确实是原战法治疗） |
| 7 | UNIT_HEALED 触发器事件的 source（"受到治疗时"类触发判定） | 转移部分 source=原治疗者 | **留档不改**（口径③限定"治疗账本"；触发器的物理来源语义保持，避免误伤 subject_side 判定） |
| 8 | 雁行阵 `transfer` 动作（转移**状态**非治疗） | 无治疗行 | 无此问题 |

## 4. 口径（用户三条，2026-12-06 确认）

1. **转移行句式**：`由于【移花接木】的作用，{a}为{b}恢复{xxx}兵力`
   - a = 原治疗实际来源武将（转移 request 的 source_id）、b = 转移目标；
   - 动词与现有治疗行统一用「恢复」（用户口径 1）；
   - 战法名按项目惯例加【】；**原治疗战法不出现在转移行**；
   - 优先级高于 v4.85 换执行者句式与普通句式。
2. **转移目标禁疗**：转移部分被禁疗拦截时逐字
   `由于{b}处于禁疗状态，本次【移花接木】无效。`
   - b = 被转移治疗的目标；句式按用户原句（「由于武将a（被移花接木转移治疗的目标）处于禁疗
     状态，本次移花接木无效。」去注释），战法名加【】为拟定；
   - 语义 = 转移量蒸发、持有者保留部分照常落地（与现有拆分时序一致：转移拆分在持有者禁疗
     判定之后，持有者不被影响）。
3. **统计与账本归属**：移花接木转移的治疗**算该战法造成的治疗**——
   - 战法统计表：转移量计入移花接木条目（携带者名下）的 recovery；原战法条目只含保留部分；
   - 溢出账本：转移部分的 `heal_overflow / heal_dealt / heal_requested` 按转移战法施加者记
     （meters 键从原治疗来源改锚 SP貂蝉）；
   - 留档：若移花接木与桃园类 heal_overflow 消费战法同队，桃园加成来源随之变化（口径推论，
     行为变化留档）；被禁疗拦截的转移量不进任何账本（无 TROOPS_RECOVERED，现状不变）。

## 5. 改动点位

### 5.1 引擎（`sgs_v2/battle_core/recovery_system.py`，VENDORED_ENGINE_NOTICE 登记）

1. `RecoveryRequest` 加三个可选字段（平铺风格 + `__post_init__` `_validate_optional_id`）：
   - `transfer_skill_id: str | None = None`（转移状态实例的施加战法）；
   - `transfer_source_id: str | None = None`（转移状态实例的施加者——统计/账本归属锚点）；
   - `transfer_state_id: str | None = None`（转移状态 ID，调试用）。
2. `_resolve_healing_transfer`：entries / routes 携带来源实例的
   `(source_skill_id, source_id, state_id)`（独立参数与特殊状态效果两路都带）；routes 扩为
   `(candidate_id, share, skill_id, source_id, state_id)`。
3. 转移递归派发（L455-467）：`dataclass_replace(..., transfer_skill_id=..., transfer_source_id=...,
   transfer_state_id=...)`。
4. TROOPS_RECOVERED / RECOVERY_PREVENTED 事件 payload 透传这三个键。

### 5.2 框架战报（`battle_arena/report.py`）

- TROOPS_RECOVERED 分支开头判 `payload.get("transfer_skill_id")`：真值 → 口径①句式
  （顺序：转移 > 换执行者 > 普通）。
- RECOVERY_PREVENTED 分支判转移标记 → 口径②句式（未带标记的禁疗行维持「{目标} 的治疗被阻止」）。

### 5.3 框架统计与账本

- `report.py` summarize 的 TROOPS_RECOVERED 归属：payload 带转移标记时
  `ensure_skill(payload["transfer_source_id"], payload["transfer_skill_id"])` 并
  `entry["recovery"] += recovery`（移花接木是 ACTIVE，`mark_trigger` 天然跳过，无触发计数变化）；
  武将/队伍 troops_recovered 按受益者记，不动。
- `recovery_observer.py` `_observe`：记账锚点改
  `ledger_id = request.transfer_source_id or request.source_id`
  ——转移部分的溢出/实际/名义三账本都记转移施加者；UNIT_HEALED 派发的 source 维持原治疗者
  （口径③限定账本，触发器语义不动，留档）。

### 5.4 不改

持有者保留行与其统计/账本（#6）；UNIT_HEALED source（#7）；雁行阵（#8）；引擎其余零改动。

## 6. 测试（新增 `tests/test_heal_transfer_wording.py`）

1. 移花接木转移敌军治疗：探针阵容（敌方治疗者 ACTION_START 治疗自己/队友 + 我方对照治疗者），
   SP貂蝉对敌治疗者挂 `heal_transfer(transfer SELF)` → 断言：
   - 转移行逐字 `由于【移花接木】的作用，{敌治疗者}为{SP貂蝉}恢复{n}兵力`；
   - 转移行不含原治疗战法名；持有者保留行仍为原句式；
   - 转移量 = ceil(转移率 × 修改后治疗量)（守恒：保留 + 转移 ≤ 原量）。
2. 换执行者 + 转移叠加（复刻例 1）：group `target_as_actor` 治疗被转移 → 转移行仍走新句式、
   a = 实际执行治疗的武将、v4.85 句式不出现在转移行。
3. 操权御衡 + 敌方移花接木（复刻例 2）：刘宏夺取敌军成功的 `on_target_success` 治疗被转移 →
   转移行新句式。
4. 禁疗（口径②）：转移目标带 healing_ban → `由于{b}处于禁疗状态，本次【移花接木】无效。`
   逐字；持有者保留部分照常落地。
5. 统计与账本（口径③）：`summarize` 里移花接木条目（SP貂蝉名下）recovery = 转移量合计、
   原治疗战法条目 recovery 只含保留部分；`meters` 三账本按 SP貂蝉记（转移部分）；
   受益武将/队伍 troops_recovered 含转移量。
6. 回归：全量（基线 1380 / 4 个既有失败）；parity regen（TROOPS_RECOVERED 签名只收
   amount/tag，新增 payload 键不影响 rows；转移行文案不进签名——预计 0 变化，regen 验证）；
   冒烟：SP貂蝉真实库 40 种子零崩溃 + 转移行/统计抽样。

## 7. 收尾

- CUSTOM_SKILLS 两镜像：`heal_transfer` / 移花接木说明补转移行句式 + 统计归属；
- 阅读指南 v4.88 版本行 + 计数；VENDORED_ENGINE_NOTICE（RecoveryRequest 三字段 + payload
  透传）；暂未实现清单（桃园联动行为变化留档 + UNIT_HEALED source 边界留档）；计划执行记录；
  记忆；不提交 git。

## 8. 执行记录（2026-12-06）

**E1（引擎）**：`RecoveryRequest` 三溯源字段 + `_resolve_healing_transfer` routes 携带
`(skill_id, source_id, state_id)`（两路 entries 都带）+ 递归派发透传 + TROOPS_RECOVERED /
RECOVERY_PREVENTED payload 输出。

**E2（框架）**：report 转移行「由于【移花接木】的作用，{a}为{b}恢复{n}兵力」（动词按用户
口径 1 用「恢复」）+ 禁疗行「由于{b}处于禁疗状态，本次【移花接木】无效。」；summarize 转移
归属（transfer_skill_id 真值 → ensure_skill(transfer_source_id, transfer_skill_id)，跳过
mark_trigger——移花接木是 ACTIVE 本就不计触发）；observer 账本锚点
`transfer_source_id or source_id`。

**发现并修复的盲区**：转移子治疗在引擎内层递归 `self.resolve(...)`（self=内层 RecoverySystem），
**绕过框架观察器包装**——修正前转移治疗从未进任何账本（实测 heal_dealt 只含保留部分 257，
转移 362 无记录）。修法：引擎 `RecoverySystem` 新增可注入 `_transfer_resolved_hook`（沿用
`_damage_rate_bonus_resolver` 模式），`install_heal_tracking` 注入
`observer._observe_transfer`（同一套三账本、锚点转移施加者、不派发 UNIT_HEALED）。

**测试**：`test_heal_transfer_wording.py` 6 组全绿。调试三坑：①D 组禁疗探针误伤敌治疗者
（FIXED_ALL_ENEMIES 从貂蝉侧=A 队）→ 改 FIXED_ALL_TEAM 自伤；②C 组速度序（貂蝉必须先于
刘宏行动挂转移）+ 貂蝉须带自损（满血溢出无 TROOPS_RECOVERED 行）；③summarize 返回 dict
非三元组。**全量 1386：1382 通过 + 4 个既有失败不变**；parity regen **0 变化**（与计划预判
一致）；冒烟：SP貂蝉 vs 刘宏真实库 40 种子（转移行 37/40、零「由于操权御衡的作用」残留、
零崩溃）。

**文档**：CUSTOM_SKILLS 两镜像 heal_transfer 段、阅读指南 v4.88 版本行、README 1386、
VENDORED_ENGINE_NOTICE（五点补丁）、暂未实现清单（留档边界五条）、本节。未提交 git。

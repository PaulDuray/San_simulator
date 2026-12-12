# v4.90 战报三问题：预备转换行序 / 状态施加来源句式 / 简版隐藏未发动行

> 用户 2026-12-06 报告三问题（只出计划，未实施；问题 3 经澄清为**需求**：简版隐藏
> 未发动行）。基线：全量 1393 tests / 4 个既有失败。
> 涉及文件：`sgs_v2/battle_core/engine.py`（仅一处事件顺序）、`battle_arena/report.py`、
> `battle_arena/report_simple.py`、`tests/`。

---

## §1 问题 1：预备转换行出现在「行动阶段开始」标题之前

### 1.1 根因（已实锤，seed=1 全 BOW 阵容复现）

引擎 `engine.py:125-135` 当前顺序：

```python
self._enter_phase(BattlePhase.UNIT_ACTION_START)
self._convert_prepared_states(actor.unit_id)      # ← 转换事件先发
self.context.action_progress.set_current_acting_unit(actor.unit_id)
self.context.action_progress.mark_action_start(actor.unit_id, round_no)
self.context.event_bus.publish(UNIT_ACTION_STARTED, ...)   # ← 行动标题事件后发
self._settle_loss_conditions(...)
self._settle_action_start_duration_expiry(...)
```

战报实际形状（错位）：

```
SP皇甫嵩 行动结束              ← 上一武将段末尾
[阶段] 单位行动开始
SP皇甫嵩 获得状态【水攻】        ← 转换 APPLIED（错位：在标题前）
SP皇甫嵩 的状态【水攻（预备）】被移除
SP皇甫嵩 开始行动               ← 行动标题（应在前）
SP皇甫嵩 的状态【受到伤害降低】到期   ← 到期行（位置正确，在标题后）
```

即：预备转换的 APPLIED/REMOVED 事件先于 `UNIT_ACTION_STARTED` 发布，导致转换描述落在
上一武将段末尾或回合开始与行动标题之间（首个行动者时）。详简两版同病（简版靠同一事件流）。

### 1.2 同类问题排查结论（全引擎扫过）

`UNIT_ACTION_START` 相位内、事件发布**之前**只调用了 `_convert_prepared_states` 一处；
其余行动内结算（损失条件、duration 到期 `_settle_action_start_duration_expiry`、
回合开始类触发 `on_action_start_states`、DOT/休整 `UnitActionStartHook`、
藤甲点燃类 `on_action_start_special`、每回合战法 `on_action_start_skills`、
v4.66 `on_before_action_start`）全部在事件之后，行序正确。
回合级事件（回合开始类战法）位于回合头与首个行动标题之间，属正常归属，不算错位。
**→ 预备转换是唯一错位源，本问题一并解决所有同类。**

### 1.3 修法：`UNIT_ACTION_STARTED` 发布前移（引擎一处，最小改动）

把 publish 块移到 `_enter_phase` 之后、`_convert_prepared_states` 之前：

```python
self._enter_phase(BattlePhase.UNIT_ACTION_START)
# v4.90：行动开始事件先发——战报行动小节标题先出现，预备转换等
# 行动内结算行排在标题之后。convert 仍在 mark_action_start 之前
# （持续窗口按"持有者本回合尚未行动"计算，见 convert_prepared_states）。
self.context.event_bus.publish(UNIT_ACTION_STARTED, ...)
self._convert_prepared_states(actor.unit_id)
self.context.action_progress.set_current_acting_unit(actor.unit_id)
self.context.action_progress.mark_action_start(actor.unit_id, round_no)
```

**安全性论证**：
- `convert → set_current_acting_unit → mark_action_start` 三者相对顺序不变——
  `convert_prepared_states` docstring 要求转换必须在 `mark_action_start` 之前（持续窗口
  按"本回合尚未行动"重算），保持满足；
- `UNIT_ACTION_STARTED` 全库消费者只有 `report.py:595`（渲染「X 开始行动」行），
  无任何框架逻辑/触发器监听它（已 grep 框架 + 引擎）；
- 无随机数消耗变化 → 对局结果、parity 金样、统计全部不变；只有战报行序变化
  （这正是目的）。

### 1.4 测试与验证

- `tests/test_yu_ji_xing_yun_bu_yu.py:402-425` 现有断言**明确锁定旧行序**
  （`applied_index < action_started_index`）——需翻转为新序（转换行在
  `UNIT_ACTION_STARTED` 之后、仍在其余结算之前）；冻结参数继承、持续窗口 2-6 回合
  断言不动；
- 新增断言：详版战报中「{武将} 开始行动」行号 < 同回合该武将「获得状态【水攻】」行号；
  简版同样断言（行动小节标题在前）；
- 全量回归 1393（4 既有失败不变）；parity 抽查无变化。

---

## §2 问题 2：战法施加状态缺「来源战法」描述（如白衣渡江缴械）

### 2.1 根因（已实锤）

`report.py` STATE_APPLIED 分支：`_append_attribute_lines(base, ...)` 在**无属性变化**
（`extra` 为空）时直接返回裸 `base`——`source_text` 被整体丢弃：

```python
if not extra:
    note = _suppression_note_text(payload)
    if note: return f"{base}{note}"
    return base            # ← source_text 丢失 →「于吉 获得状态【缴械】」
```

控制类/功能类状态（缴械、计穷、震慑、免疫、规避、抵御…）都没有
`attribute_changes`，所以全部裸行；带属性数值的状态（属性修饰）走 extra 分支，
行尾带「（来源 X，Y）」后缀——这就是为什么只有这类行缺来源。

**事件侧不缺数据**：实测一场 273 个 STATE_APPLIED 事件 100% 带
`source_id` + `source_skill_id`（白衣渡江缴械 → `A2/bai_yi_du_jiang`；水攻转换 →
`A1/xing_yun_bu_yu`，转换继承原施加来源）。纯渲染层问题。

### 2.2 全库排查清单

- **伤害行**：随机 38 场扫描，所有非普攻伤害行均带【战法】引用（DOT/突击/指挥/
  被动伤害全有归因）——**无需改**；
- **治疗行**：已有「（来源 X，Y）」/ v4.85、v4.88 句式——无需改；
- **施加状态行**（本问题主体）：无来源前缀的状态家族实测有——缴械、计穷、震慑、
  免疫、规避、必中、看破、抵御、混乱、急救、治疗转移、权柄、长焰、虎嗔、掠阵、
  刚毅、锦囊、技能发动率增加、休整、攻心、倒戈、受到/造成伤害增减、最终增减伤…
  即**全部非属性修饰状态**（清点于随机阵容实测，非穷举名单，按"extra 为空"判定即可全覆盖）；
- **STATE_REFRESHED（被刷新）**：同样裸行，同病；
- **不在本轮范围**（说明留档）：STATE_REMOVED（到期/转换/被移除）行不属"战法作用"
  语义；被驱散/被净化行缺"驱散者"归因——引擎 payload 无驱散者 id（source_skill 是
  原施加者），要加需动引擎，且用户未提，本轮不做。

### 2.3 修法：来源前缀句式（report.py 渲染层）

新助手 `_state_source_prefix(context, payload, skill_names)`：payload 有
`source_skill_id` 时返回 `由于{携带者}的【{战法}】的作用，`（携带者解析复用
`_skill_owner_id`，与 `_source_text` 同口径；无 skill 来源返回空串）。应用点：

1. **STATE_APPLIED 通用分支**：`_append_attribute_lines` 加 `prefix` 参数——仅当
   `not extra`（无属性变化）时输出 `prefix + base(+note)`；有 extra 的属性修饰行
   **保持现有「（来源 X，Y）」后缀**（拟定点②）；
2. **威慑专行**：`f"{prefix}{target} 获得状态【威慑】：【{bound}】失效"`；
3. **偷取获得侧专行**：自带「（来源：夺取 X）」完整前缀，**不加**新前缀（保持现状）；
4. **STATE_REFRESHED 分支**：同 1 的 prefix 逻辑——裸刷新行变
   `由于{X}的【{Y}】的作用，{Z} 的状态【{W}】被刷新（剩余…）`。

目标句式（拟定点①默认）：
`由于吕蒙的【白衣渡江】的作用，于吉 获得状态【缴械】`
（base 部分保留原有空格「{目标} 获得状态【…】」；前缀内部无空格，与 v4.85/v4.88
句式一致。用户原话含空格「由于 吕蒙 【白衣渡江】的作用， 于吉 …」，若要逐字保留说一声。）

**简版联动**：块外状态行走 `format_event` 自动获得新前缀；块内状态聚合为
「施加状态 X」、归因由块头「X 发动【Y】」承担——简版无需另改。

### 2.4 测试

- 新文件 `tests/test_state_source_wording.py`：白衣渡江缴械行逐字断言（固定阵容+种子
  扫描定位）；兴云布雨「水攻（预备）」施加行带前缀；自施状态（操权御衡→权柄）带前缀；
  被刷新行带前缀；属性修饰行仍是后缀（回归）；无 skill 来源时无前缀（直接构造
  payload 单测 `format_event`）；
- 清点更新受影响旧断言：`grep 获得状态【 tests/` 共 13 处（6 文件）、`被刷新` 2 处，
  逐条改写。

---

## §3 问题 3（需求，用户 2026-12-06 澄清）：「简」版隐藏「未发动」行

### 3.1 需求

用户澄清：**不是 bug**——希望「简」状态下逐行战报**不再显示**武将的主动/突击战法
「未发动」行（发动率掷骰失败的低信息行），仅在「详」状态显示。

### 3.2 修法（report_simple.py 一处）

`render_report_simple` 的 record 分支：

```python
else:
    if record.status == "ACTIVATION_FAILED":
        # v4.90：简版隐藏「未发动」行（详版保留）；不 flush——未发动的
        # cast 不产生事件，跳过不影响块聚合。
        index += 1
        continue
    flush_block()
    lines.append(format_cast(record, context))
```

- 详版 `report.py` 不动；
- **隐藏范围（拟定点③）**：默认只藏 `ACTIVATION_FAILED`（「X 的【Y】未发动」）；
  「准备发动」「被阻止/威慑无法发动」「没有可选目标」属于有意义的信息（下回合预告、
  压制效果、目标不足），默认保留。要一起藏说一声。

### 3.3 顺带发现的简版真丢行 bug（同族，建议本轮一起修）

1. **块内治疗转移丢归因（实测复现，例子见 §3.4）**：带 `transfer_skill_id` 的
   `TROOPS_RECOVERED` 进块聚合后渲染成「{执行者} 为 {目标} 回复 N 兵力」，
   「由于【移花接木】的作用」归因丢失，且读起来像原战法把血加给了敌军。
   修法：块内遇到带 `transfer_skill_id` 的治疗→不聚合，原样行存入
   `block.extra_lines`（flush 时输出）；
2. **REMOVED 合并 peek 过宽（潜伏）**：窗口内"同目标其它状态施加跳过不收集"会吞掉
   **不同**状态的施加行（原意只是跳过被移除标记状态的重施加）。修法：跳过条件收窄为
   同 `state_id` 重施加；
3. **TRANSFERRED 内层 peek 过宽（潜伏）**：找下一维接收方时无条件 `peek += 1` 吞掉
   中间无关事件。修法：只允许跳过同 state_id 的 APPLIED/TRANSFERRED，其它即 break。

### 3.4 移花接木丢归因实例（阵容：于吉/吕蒙/刘宏 vs SP皇甫嵩/SP马超/SP貂蝉[移花接木]，seed=2）

刘宏（A 队）发动操权御衡治疗己方，被 SP貂蝉（B 队）的移花接木把治疗转移到 B 队——

详版（正确，逐字）：

```
刘宏 获得状态【权柄】
由于【移花接木】的作用，刘宏为SP貂蝉恢复149兵力
刘宏 恢复 270 兵力（来源 刘宏，操权御衡）
```

简版（现状，归因丢失）：

```
刘宏 发动了【操权御衡】
刘宏 为 SP貂蝉 回复 411 兵力      ← 读起来像操权御衡给敌军 SP貂蝉加血
SP貂蝉 为 SP皇甫嵩 回复 549 兵力   ← 同样丢失移花接木归因
刘宏 的武力提升9点
...
```

即：转移治疗的行被并入原治疗战法的块里聚合成普通治疗行，「移花接木转移」这层
信息完全消失且产生「敌军战法治疗我军」的误读（v4.88 详版修的正是这个问题，
简版聚合层又把它弄丢了）。实测该场战斗详版 13 行移花接木相关行、简版丢 4 行
治疗转移行。

### 3.5 测试

- `tests/test_report_simple.py`：固定阵容+种子断言简版**不含**「未发动」行、详版**含**；
  「准备发动/被阻止」行简版仍在；块内转移治疗行保留「由于【移花接木】的作用…」逐字；
  REMOVED peek 后异状态施加行不被吞（构造阵容断言）。

---

## §4 实施顺序与验证

1. 引擎顺序调整（§1.3）→ 翻转 test_yu_ji 断言 + 新增行序断言；
2. report.py 来源前缀（§2.3）→ 新测试文件 + 旧断言清点更新；
3. report_simple.py：隐藏未发动行（§3.2）+ 三处顺带修（§3.3）→ 简版测试补充（§3.5）；
4. 全量回归（预期 1393+N 新增，4 既有失败不变）；parity 抽查（应 0 变化）；
   `validate_skills.py --counts`（不涉及数据文件，计数应不变）；
5. 内置浏览器实测：**taskkill 重启 8123 服务后**——详简两版转换行在行动小节标题后、
   缴械行带「由于吕蒙的【白衣渡江】的作用」、简版**无**未发动行（详版有）、
   简版移花接木转移治疗行在；截图。

## §5 文档同步

阅读指南 v4.90 版本行（含三问题修法与「唯一错位源=预备转换」结论）、
`test_state_source_wording.py` 测试表行、引擎改动注记（UNIT_ACTION_STARTED 前移及
理由）、本计划执行记录、记忆更新（v4.90 + 陈旧服务坑重申）。不提交 git。

## §6 拟定点（默认值可直接执行）

1. **句式空格**（§2.3）：默认 `由于吕蒙的【白衣渡江】的作用，于吉 获得状态【缴械】`
   （前缀无空格、base 保留原空格）；要逐字照抄用户带空格版说一声；
2. **覆盖范围**：默认只给**目前无来源**的行（非属性修饰状态施加/刷新）加前缀，
   属性修饰行保持「（来源 X，Y）」后缀；要全部统一成前缀说一声；
3. **简版「未发动」隐藏范围**（§3.2）：默认只藏「X 的【Y】未发动」；
   「准备发动」「被阻止/威慑无法发动」「没有可选目标」默认保留；要一并隐藏说一声；
4. **简版顺带三修**（§3.3）：默认一起做（含移花接木块内归因修复，实例 §3.4）；
   只修三个主问题本身的话说一声。

## 7. 执行记录（2026-12-07，用户「执行计划。」）

**§1 引擎行序**：`engine.py` UNIT_ACTION_STARTED 发布块前移到 `_convert_prepared_states`
之前；`test_yu_ji_xing_yun_bu_yu.py` 行序断言翻转（applied > action_started）。
3 种子 parity 哈希一致（胜负/回合数/最终兵力），确认仅行序变化。

**§2 来源前缀**：report.py 新 `_state_source_prefix`（`_skill_owner_id` 同口径）；
`_append_attribute_lines` 加 `prefix` 参数——无 extra 时输出 `prefix + base(+note)`，
有 extra（属性修饰）保持「（来源 X，Y）」后缀；威慑专行加前缀；STATE_REFRESHED 同前缀。
**执行中发现并补修**：EFFECTIVENESS 失效行（伪报：状态行+「因【伪报】效果失效」双行形态）
此前把前缀整段丢弃——前缀只挂状态行首
（UI 实测发现：周瑜替刘宏阵容 seed=2 出现裸「刘宏 获得状态【伪报】」）。

**§3 简版**：①record 分支 `ACTIVATION_FAILED` 直接跳过（不 flush）；②块内
`TROOPS_RECOVERED` 带 `transfer_skill_id` → flush 已积累聚合内容后以同块头续块、
原样行进 `extra_lines`（块尾输出）——实测移花接木 5/5 归因行保留；③REMOVED peek
跳过条件收窄为同 `state_id`；④TRANSFERRED 内层 peek 只允许同 state_id APPLIED/TRANSFERRED；
⑤块内 STATE_APPLIED 带 `source_skill_id` 时走 `_prefixed_state_line`（免疫明细拼装保留、
偷取获得侧专行不动、威慑直接加前缀），否则维持状态组聚合。
**UI 实测还发现**：治疗转移测试探针按真实库写法（rate + transfer_target: SELF +
target: FIXED_ALL_TEAM）即可驱动，无需框架改动。

**测试**：`test_report_simple.py` 7→12（未发动隐藏/准备保留/前缀行/转移归因/既有聚合回归）；
全量 1398：1392 通过 + 4 个既有失败不变（test_cang_qi ×2、test_gang_yi、
test_cast_count_and_threshold；另确认一个与本项目改动无关的既有引擎 KeyError 崩溃
——威慑 provider 适配器引用已移除状态实例，sun_quan/sp_fa_zheng/nested_probability
vs sp_zhen_ji/sp_zhu_jun/sp_cao_cao seed=4 在 pristine HEAD 同样崩溃，留档待查）。

**验证**：8123 服务 taskkill 重启后内置浏览器实测（于吉/刘宏/周瑜 vs
SP皇甫嵩/SP马超/SP貂蝉[移花接木]，全队弓兵，seed=2）：详简两版转换行在「SP马超行动阶段开始」
标题后、缴械/计穷/抵御/伪报行带「由于X的【Y】的作用」前缀（裸行 0）、详版未发动 12 行/
简版 0 行、简版移花接木归因行保留；双版截图确认。**注意**：网页端吕蒙与刘宏同队会因
「无当飞军 vs 先登死士」兵种战法唯一校验拒绝布阵（正确行为），实测用周瑜替刘宏。

**文档**：阅读指南 v4.90 行 + 计数 1398 + 测试表行更新、README 计数、暂未实现清单
最近更新行、本节、记忆。未提交 git。

### 7.1 同日补漏（用户报告：携带战法选择页出现张飞的「万军取将」）

**根因**：前端 `app.js indexCatalog()` 构建 `inherentSkillIds` 只收各武将**当前选中**的
`inherent_skill_id`；v4.74 多选一候选里**未选中**的自带（张飞·万军取将、刘备·仁德载世）
不在集合里 → 携带战法选择页的过滤（6 处 `inherentSkillIds.has(skill.id)`）全部放行。
后端 `web_data._inherent_skill_ids` 本就含候选（布阵提交校验正确），纯前端显示漏。
**修**：`indexCatalog` 补 `inherent_skill_options` 全部入集（一行循环）。
**实测**：重启服务后于吉携带1 选择页 52 项，万军取将/仁德载世均不出现；搜索「万军取将」
→「没有匹配的战法。」。数据零改动、Python 测试不涉及。

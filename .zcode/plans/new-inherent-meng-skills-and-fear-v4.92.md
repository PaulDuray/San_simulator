# v4.92 张飞/关羽梦系列可选自带 + 新状态「恐惧」

> 用户 2026-12-07 需求（只出方案，未实施）。基线：全量 1406 tests / 4 个既有失败（v4.91 后）。
> 涉及：`data/skills.json`、`data/generals.json`、`data/skill_config.json`、
> `battle_arena/special_states.py`、引擎 `state_classification.py`、
> `active_skills.py` / `skill_trigger_system.py` / `action_executor.py`（恐惧拦截）、
> `report.py`（状态名/文案）、`Guide/状态说明/`、测试。

## §0 调研结论（写方案前已核实）

- 张飞 `inherent_skill_options = [yan_ren_pao_xiao, wan_jun_qu_jiang]`（多选一先例 v4.74）；
  关羽 `inherent_skill = wei_zhen_hua_xia`、**无 options 字段**——需新建
  `[wei_zhen_hua_xia, meng_wei_zhen_hua_xia]`。
- 梦系列入库先例：`meng_ren_de_zai_shi` 在 skill_config 无 `library_group`（=主库三战组，
  非 custom）——两个新战法同款。
- 概率掷骰点（恐惧要拦的入口）实测：
  ①主动/突击发动率：`active_skills._rolls_activation`（准备类同入口）；
  ②触发器级 chance<1：鱼鳞阵抵御 `chance: 0.25`、解烦卫 `chance: 0.3`（`skill_trigger_system` 掷骰）；
  ③动作级 chance<1：操权御衡 steal `chance: 0.5`（夺取+成败分支整组挂在该概率上）。
- 操权御衡第 3 回合组（触发器 `chance: 1.0` + `conditions min_round:3`）无概率判定 →
  与用户口径一致：不受恐惧影响。
- `chance: 1.0` 是数据模板惯例（燕人咆哮等无概率被动也写 1.0）→ 压制判据必须是
  **有效概率 < 1**，不能是"声明了 chance 字段"。
- 神火计是 PASSIVE（带概率触发）→ 按口径被压 ✓。
- 引擎 `CONTROL_STATE_IDS`（state_classification.py）：stun/disarm/silence/confusion/taunt/
  provoke/capture/intimidation/ambush/chain_link——恐惧拟加入（拟定点④）。
- 条件键已有 `target_attribute_below_actor`（单属性）；无奇偶回合键；分支条件无
  cast_count；meter 无"本战法触发计数"；触发器级有 `cast_count_min/max`（读
  `arena_cast_counts`，主动战法成功施放计数 v4.73）。
- 特殊状态参数带判定概率的先例：承天守护 `ChengTianGuardStateParams.probability`
  （每次结算掷骰）——恐惧同款设计。

## §1 新状态：恐惧（fear）

### 1.1 语义（用户口径逐条映射）

「使状态持有者无法发动战法的主动效果」＝**压制一切初始概率低于 1.0 的主动效果**。

**判据（用户澄清，2026-12-07）**：看**初始（声明）概率**，不计 bonus 或发动率增加类
效果（锦囊妙计、竭力佐谋等）——例：当锋摧决初始 35%，被竭力佐谋加成后仍按 35%<1 判定
→被压制；反之声明 1.0 的（如燕人咆哮）即使被降发动率也不受恐惧影响。

| 效果类别 | 恐惧下的表现 | 用户例证 |
|---|---|---|
| 主动/突击战法整体（含准备类；判初始发动率<1） | 掷生效骰，成功→无法发动 | 神火计完全无法生效 |
| 被动/阵法/兵种/指挥的触发器级概率（初始 chance<1） | 掷生效骰，成功→该次触发不发生 | 鱼鳞阵概率获得抵御；解烦卫概率额外伤害及"未造成伤害则治疗"分支 |
| 动作级概率（初始 chance<1） | 掷生效骰，成功→该动作不发生（含其成败分支组） | 操权御衡夺取属性+失败后友军攻击；但第 3 回合组正常 |
| 初始概率=1.0/未声明（含被加成堆到 1.0 的——判据只看初始值） | 完全正常生效 | 燕人咆哮、以寡敌众、义胆雄心、操权御衡第 3 回合组 |

### 1.2 生效概率方案（拟定点①，推荐 B）

- **方案 B（推荐）**：施加必成功（状态一定挂上，走标准管线：刚毅/免疫/抵御照常拦施加）；
  状态参数带 `probability`（承天守护先例）；持有者**每次**尝试发动概率性效果时掷该概率，
  成功→阻止。战报仅在阻止成功时出行动。
- 方案 A（备选）：施加时刻一次性掷骰，失败=不获得状态（≈施加概率，仅战报时序不同）。

### 1.3 实现要点

- `FearStateParams(probability)`（special_states.py；skills.json `special_states` 段注册
  `fear`，side=debuff、removable、duration 由施加方给）。
- 新 helper `fear_blocks(context, unit_id) -> bool`（battle_arena 层，如 `fear.py`）：
  查持有者**有效**恐惧实例 → 掷 `probability` → True=阻止。无恐惧实例时**零随机数消耗、
  零开销**（设计约束：保证未上阵梦·威震华夏的对局随机流与旧版完全一致 → parity 0 变化）。
- 三个接入点（掷骰**之前**短路，阻止的效果不再掷自己的骰；判据一律读**声明/初始值**
  ——`runtime.definition.activation_chance`、触发器 `chance` 字段、动作 `chance` 字段，
  不读 effective/加成后值）：
  1. `active_skills._rolls_activation` 入口（覆盖主动/突击/准备；判初始发动率<1；阻止时
     记 DENIED 类战报行，句式见拟定点⑧）；
  2. `skill_trigger_system` 触发器 chance<1 掷骰前（判声明 chance<1；主体=触发战法持有者；
     阻止=停发，伪报先例）；
  3. `action_executor` 动作级 chance 掷骰前（判声明 chance<1；主体=动作执行者；
     阻止=跳过该动作及其分支组）。
- 施加侧：威震华夏用 state 动作施加，`probability` 由战法数据注入运行参数。
- 引擎清单：`CONTROL_STATE_IDS` + `report._STATE_NAMES`（恐惧）+ `Guide/状态说明/` 新页。

## §2 梦·燕人咆哮（meng_yan_ren_pao_xiao，张飞可选自带，被动 100%）

拆解：
- 奇数回合：对敌军全体兵刃伤害，伤害率 88% + 每次发动 +4%（用户序列
  R1=88/R3=92/…/R7=104%——**注意等差 4% 推到 R7=100%、R9=104%**，与用户写的
  "R7=104%"矛盾，拟定点②）。
- 偶数回合：所有**处于控制状态**的敌军统率降低 50%（持续拟定点③，默认 1 回合）。

实现选型：
- 奇偶分支：新触发器条件键 `round_parity: "odd" | "even"`（一处框架小键，两条触发器用）；
  备选=每回合一条 min/max 分支（零框架改动但 8 条）。
- 伤害率递增（按拟定点②结果二选一）：
  - 等差（推荐）：新 meter `self_trigger_count`（meters.py 注册 + 触发器 fired 计数点
    amount+1），伤害 `coefficient_bonus {meter: self_trigger_count, per_unit: 0.04}`——
    支持任意 max_rounds；
  - 字面查表：conditional 按 min_round/max_round 写死 88/92/96/104（仅 max_rounds=8 有效）。
- 偶数段目标：新目标模式 `CONTROLLED_ENEMIES`（targeting 层筛 `is_control_state` 持有者；
  空集则无动作）；统率降低 = `attribute` 动作 defense percent -0.5 duration 1。
- 顶层 `triggers` 两条 ROUND_START（各带 parity 条件）。

## §3 梦·威震华夏（meng_wei_zhen_hua_xia，关羽可选自带，主动 50%）

拆解：
- 准备 1 回合（`preparation: REQUIRED`，prepare_effects 空）；
- 对敌军全体猛攻（兵刃，伤害率 180%，`FIXED_ALL_ENEMIES`）；
- 受伤目标中**所有**「武力+智力之和 < 自身」的敌军单体各自获得恐惧（用户澄清
  2026-12-07：全部符合者都施加，不取最低/随机），持续 1 回合；
- 恐惧生效概率按本战法施加次数衰减：100% / 75% / 50% / 25%（第四次），第五次起拟定点⑥。

实现选型：
- 武智和筛选 + 全体施加：新分支条件键
  `target_attributes_sum_below_actor: ["attack", "intelligence"]`
  （`target_attribute_below_actor` 的多属性和扩展，同族命名）；
  动作形状 = `conditional iterate: TRIGGER_TARGET`（受伤目标逐个判定）+
  该条件分支 → `state fear`——iterate 逐目标筛选正是操权御衡 steal 的既有形状，
  符合者各自施加，无需新目标模式；
- 概率衰减：conditional 四分支读施放计数——分支条件缺 cast_count，新增分支条件键
  `cast_count_max`（复用触发器级 `arena_cast_counts` 语义，0/1/2/≥3 → 1.0/0.75/0.5/0.25，
  ≥4 次分支按拟定点⑥定 0 或 0.25）。

## §4 数据入库清单

- `skills.json`：`meng_yan_ren_pao_xiao`（PASSIVE）、`meng_wei_zhen_hua_xia`（ACTIVE
  准备）、`special_states.fear` 定义；战法数 102→104。
- `generals.json`：张飞 options 追加；关羽**新建** options（原自带 + 新战法）。
- `skill_config.json`：两条目（description 逐字照抄用户原文、tags 8 键、source 自拟
  `sanzhan_official` 先例同 meng_ren_de_zai_shi）。
- 主库三战组（非 custom）；counts 核对（102→104、config 同步）。

## §5 引擎/框架改动汇总（全部小键 + 三处拦截）

1. `fear` 状态全链（参数类/清单/状态说明/战报名）+ `fear_blocks` helper；
2. 三处概率入口接 `fear_blocks`（**短路在掷骰前、判初始声明概率<1**；无恐惧零消耗）；
3. 新条件键：`round_parity`（触发器级）、`target_attributes_sum_below_actor`（分支级）、
   `cast_count_max`（分支级）；
4. 新目标模式：`CONTROLLED_ENEMIES`（燕人咆哮偶数段用；威震华夏恐惧筛选走 iterate
   条件，无需新目标模式）；
5. （若拟定点②选等差）新 meter `self_trigger_count`。
- **parity 目标：0 变化**（恐惧不出场随机流不变；v4.86 教训——新战法必须跑 parity 抽查
  确认）。

## §6 测试计划（新文件 tests/test_meng_skills_fear.py）

- 恐惧语义矩阵（逐条对应用户例证）：主动/突击（含准备）被禁；初始 chance=1 被动/触发器/
  动作正常（含被降发动率后仍正常）；触发器级初始 chance<1 被禁（鱼鳞阵式探针）；动作级
  初始 chance<1 被禁（操权御衡式探针：steal 与其成败分支整组不发动、第 3 回合组正常）；
  **初始概率判定不计加成**（竭力佐谋/锦囊妙计式探针：初始 35% 的主动战法被加成后仍被禁；
  初始 1.0 的加成后照常）；效果概率掷骰消耗计数（阻止后原骰不掷）；
- 生效概率衰减：4 次施加 100/75/50/25（固定种子断言每次掷骰结果与行为）；
- 梦·燕人咆哮：奇数回合伤害序列（R1/R3/R5/R7 逐回合断言伤害率）、偶数回合统率降低
  只中控制状态持有者（缴械者中、无状态者不中）、50% 数值；
- 梦·威震华夏：准备时序、180% 兵刃全体、恐惧施加=**受伤目标中全部武智和低于关羽者各自
  获得**（构造 2 高 1 低目标断言只有低的获得）、持续 1 回合；
- 施加侧：恐惧可被刚毅/免疫/抵御拦（各一例）；
- 回归：全量 1406+N、parity 抽查、counts。

## §7 文档同步

阅读指南 v4.92 行（两战法 + 恐惧机制 + 新键清单）、`Guide/状态说明/恐惧`、
CUSTOM_SKILLS 镜像、data/README、暂未实现清单（若有近似处）、计划执行记录、记忆。
不提交 git。

## §8 拟定点

1. **恐惧生效概率语义**：默认方案 B（施加必挂 + 每次尝试掷生效骰，阻止成功才出战报行）；
   要方案 A（施加时一次判定）说一声；
2. **燕人咆哮伤害率序列**：你写「第七回合104%」，但 88+4×(次数-1) 的等差推到
   R7=100%、R9=104%——默认按**等差**（R1/3/5/7/9=88/92/96/100/104，支持超 8 回合）；
   若确实要 R7=104（跳过 100）说一声（改查表）；
3. **偶数回合统率降低持续**：默认 1 回合（当回合生效、回合结束到期）、可驱散；
4. **恐惧是否算控制状态**：默认算（进 CONTROL_STATE_IDS——燕人咆哮偶数段能选中恐惧者、
   免疫/净化按控制类归类、战报 is_control 标志）；
5. ~~威震华夏恐惧单体选取~~ **已确认（2026-12-07 用户澄清）**：施加给受伤目标中
   **所有**「武智和<关羽自身」的敌军单体（各自获得，不取最低/随机）——§3 已按此更新；
6. **恐惧概率第五次起**：默认继续等差到 0%（第五次起仅剩猛攻）；要 floor 25% 说一声；
7. ~~恐惧压制判据~~ **已确认（2026-12-07 用户澄清）**：判**初始概率 < 1.0**，不计
   bonus/发动率增加（锦囊妙计、竭力佐谋类加成不改变判定）；突击每次普攻后的发动判定
   都算一次"尝试"（每次掷骰）——§1.1/§1.3/§5 已按此更新；
8. **战报文案**：施加行「{目标} 获得状态【恐惧】」；阻止行
   「因为{持有者}的恐惧效果，【{战法}】无法发动」（与伪报/威慑句式族一致）、掷骰未阻止
   不出行动——要调整说一声。

## 9. 执行记录（2026-12-07，用户「全部确认，执行计划。」）

**拟定点全按默认（①②③④⑥⑧）+ 二轮澄清（⑤⑦）**。
**框架/引擎改动**：①恐惧链——`FearStateParams(probability)`（special_states.py + 内置 StateDefinition 注册；effect_chance 冻结、`_EFFECT_CHANCE_PARAM_CLASSES`/`STATE_EFFECT_CHANCE_FIELDS` 登记使 effect_chance_in_params 豁免框架二次掷骰）、`_state_params` fear 分支（必须显式 effect_chance）、新 `fear.py`（fear_blocks：无恐惧零随机；fear_block_note 同持有者×战法×回合去重「因为X的恐惧效果，Y无法发动」）、引擎 `CONTROL_STATE_IDS` + report `_STATE_NAMES` 加 fear；三处拦截（`_fear_blocks_activation` 挂 _execute_plan/fallback 的 forced_rate=None 初始尝试与 _run_prepared 初始 roll【准备第二段不重判】、触发器 chance<1 掷骰前、`_execute_one` 动作 chance<1【动作含成败分支组整体跳过】）。
②`target_attributes_sum_below_actor`（StateSpec 状态条件， `_state_condition_matches` 求和比较）——威震华夏恐惧筛选实际走 state 动作级条件而非 iterate（TRIGGER_TARGET 在主动施放中只含单体）。
③`cast_count_min/max`（分支条件键；`_branch_matches` 加 source_skill_id 参数读 arena_cast_counts，计数在效果结算前递增=含本次施放）。
④`CONTROLLED_ENEMIES` 目标模式（targeting SPECIAL_ACTION_TARGETS + state/attribute 动作入口预解析 `_controlled_enemy_targets`，有效控制 判定走 state_effectiveness_policy）。
**未用新 meter**：燕人咆哮奇数段用 min_round+round_step:2 触发 + conditional 回合分支查表（R9 起封顶 104%，暂未实现清单留档）。
**实现中发现并修**：①conditional iterate SELF 分支未 retarget 时动作被强制目标=遍历目标（伤害打自己）——branches 补 retarget: true；②CONTROLLED_ENEMIES 最初只接了 state 动作路径，attribute 动作补同样预解析；③skill_runtimes.get 需要 (owner, slot) 双键——改按 skill_id 线性查找。
**数据**：skills.json 两战法 + generals.json 张飞 options 三候选/关羽新建 options + skill_config 两条目（description 逐字）。
**测试**：`test_meng_skills_fear.py` 10 用例全过；`test_inherent_choice` 候选清单断言更新（张飞 3 候选/关羽新增断言）；金样 `--regen`（+100 快照、既有 0 改动=parity 0 变化确认）；全量 1418：1412 通过 + 4 既有失败不变；counts 全绿（104 战法/143 config/1418 用例/116 测试文件）。
**浏览器实测**（重启 8123）：张飞自带多选一弹窗三候选（含梦·燕人咆哮）、携带选择页搜「梦」无结果（v4.90 inherentSkillIds 集合自动覆盖新 options）、seed=5 API 冒烟恐惧施加/拦截行双版齐全、简版截图（合并行+行动小节）。
**文档**：阅读指南 v4.92 行 + 计数、两 README、data/README、状态说明.md 恐惧小节、暂未实现清单（燕人咆哮 R9+ 封顶留档）、本节、记忆。未提交 git。

### 9.1 同日更正（用户）：恐惧判定覆盖每次发动结算

**更正内容**：准备战法第二段（PREPARED_ACTIVATED）与明策/胜勇逐寇强制发动（force_cast_skill，actor=被强制者本人）也要按恐惧生效概率判定；仅准备第一段（STATUS_PREPARING，属于初始尝试的一部分）不重复判定。
**实现**：`_execute_plan` 与 fallback 两处 gate 的条件从 `forced_rate is None` 改为 `status_override != STATUS_PREPARING`——强制发动（STATUS_ACTIVATED + forced_rate=1.0）与二段（PREPARED_ACTIVATED）均落入判定；`_run_prepared` 初始 gate 保留。
**测试**：新增两个确定性用例（直接调 `_resolve_and_execute(forced_rate=1.0, status_override=PREPARED_ACTIVATED)` 与 `force_cast_skill`，断言恐惧 1.0 下伤害不发生 + 阻止行出现；端到端种子法不可靠——阻止行可能来自初始尝试）；全量 1420：1414 通过 + 4 既有失败不变。

# v4.73：新增指挥战法「胜勇逐寇」+ 新动作 `force_cast`

## Context

新增胜勇逐寇（指挥，100%）："自身成功发动主动/突击战法或造成伤害后，有概率触发以下效果，每个效果独立判定且每回合最多触发四次：40% 概率使我军随机单体对敌军随机单体发动一次攻击（伤害率 120%，受我军单体武力或智力最高一项影响）；40% 概率使我军随机单体获得连击状态或 4% 主动/突击战法发动率提升；4% 概率使我军随机单体立刻发动一个不需要准备和冷却的主动或突击战法。"

调研结论：
- 第 1 段、第 2 段**现有能力可完整表达**：`group(target: SINGLE_RANDOM_TEAM, target_as_actor: true)` 让我军随机单体当执行者，`damage_type: HIGHER_OF_ATTACK_AND_INTELLIGENCE` 的类型与属性都读执行者；二选一用 `state_ids` + `apply_type: "random"`（溯江摇橹同款）。
- 第 3 段**没有数据写法**：动作类型里只有取消类、没有发动类。"立即完整结算、不进准备/冷却"的现成实现是明策的 `_force_activate_ming_ce`（`active_skills.py:619-692`），但它只筛 ACTIVE、候选顺序"本人优先"，需要抽成通用入口。
- 触发事件：`event: ["ACTIVE_SKILL_AFTER","ASSAULT_SKILL_AFTER"]` + 独立的 `DAMAGE_DEALT`（`subject_side: "SELF"`）；事件数组不能混装非发动类事件。
- 全库零命中，`sheng_yong_zhu_kou` 未占用；不绑定武将（你没指定）。

已确认口径：第三段概率**就是 4%**；**两个条件各自独立触发**（战法打伤害 → 发动后 1 轮 + 伤害后 1 轮）；**每段各自**最多 4 次/回合；突击**直接发动**，缺省目标的突击打**随机敌军**。

## 改动

### 1. 新动作 `force_cast`（代码，唯一的框架改动）

- **`active_skills.py`**：从 `_force_activate_ming_ce` 抽出通用入口 `force_cast_skill(runtime, *, notify=True)`——语义不变（`forced_rate=1.0` 跳发动率、`mark_cast=False` 不进冷却、不派发 BEFORE/CAST、结束后手动派发 AFTER）；新增 `pick_force_cast_candidate(team_of: unit, *, skill_types)`：在**全队存活单位**的可用运行时里均匀随机抽一个（可用 = 准入通过 + 冷却就绪；准备中的仍可被发动，与明策一致），`skill_types` 可含 `ASSAULT`。明策改为调用通用入口（行为不变：仍本人优先、只选 ACTIVE）。
- **突击脱离普攻**：不绑定普攻目标（`inherited_target_ids=None`）——缺省目标的突击引擎定义是 `SINGLE_RANDOM_ENEMY` 占位，resolver 会随机选敌，正好符合你的口径，无需额外逻辑；显式随机/指定/全体的突击按各自声明选目标。
- **重入守卫**：`force_cast` 内部复用 `_ming_ce_depth` 同款计数器（改名 `_force_cast_depth`，保留旧名别名）——强制发动期间胜勇逐寇的三段触发器**照常可触发**（按"各自独立触发"口径），只防无限递归。
- **`config.py`**：新增 `ForceCastActionSpec(skill_types: tuple[str,...] = ("ACTIVE","ASSAULT"), target_mode="SINGLE_RANDOM_TEAM")` 与解析分支（`skill_types` 只接受 ACTIVE/ASSAULT，未知键报错）。
- **`action_executor.py`**：新增 `_execute_force_cast`——选出的单位若没有可用战法则静默跳过；调度器经 `self._systems` 上的新增属性 `active_skill_scheduler` 取（`builder.py` 注册）。

### 2. 数据（`data/skills.json` + `data/skill_config.json`）

```jsonc
"sheng_yong_zhu_kou": {
  "name": "胜勇逐寇", "type": "COMMAND", "target": "SELF",
  "triggers": [
    // ── 第 1 段：40% 我军随机单体攻击敌军随机单体 ──
    { "event": ["ACTIVE_SKILL_AFTER","ASSAULT_SKILL_AFTER"], "chance": 0.4, "max_fires_per_round": 4,
      "actions": [{ "type": "group", "target": "SINGLE_RANDOM_TEAM", "target_as_actor": true,
        "actions": [{ "type": "damage", "damage_type": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
                      "coefficient": 1.2, "target": "SINGLE_RANDOM_ENEMY" }] }] },
    { "event": "DAMAGE_DEALT", "conditions": { "subject_side": "SELF" }, "chance": 0.4, "max_fires_per_round": 4, "actions": [ …同上 ] },
    // ── 第 2 段：40% 连击 或 4% 主动/突击发动率 ──
    { … "actions": [{ "type": "state", "target": "SINGLE_RANDOM_TEAM", "apply_type": "random",
        "state_ids": [{ "state_id": "combo", "duration": 1, "removable": true },
                      { "state_id": "arena_activation_up", "rate": 0.04, "duration": 1, "removable": true }] }] },
    // ── 第 3 段：4% 我军随机单体立刻发动一个主动/突击 ──
    { … "chance": 0.04, "actions": [{ "type": "force_cast", "target": "SINGLE_RANDOM_TEAM" }] },
  ],
  "notes": [ /* 口径记录 */ ]
}
```
- "每段各自最多 4 次"= 每段的两条触发器（发动后 / 伤害后）**各带 `max_fires_per_round: 4`**——这是现有能力的粒度（上限按触发器计）。若你要的是"每段跨两类事件合计 4 次"，需要新增跨触发器共享上限的能力，我会在实施时先按现有粒度落地并在 notes 标注，你确认后再扩展。
- 第 1 段伤害：类型跟随执行者武力/智力较高者（v4.58 口径"类型默认属性只强调不缩放"），不另配 `scaling`。
- 第 2 段持续时间你没给，暂定 **1 回合**（`duration: 1`），在 `influence_notes` 标注待你确认。
- `skill_config.json`：描述逐字照抄；tags（增益 / 群体 / 友军、敌军）。

### 3. 测试

- 新增 `tests/test_sheng_yong_zhu_kou.py`：
  - 触发：主动战法发动后 / 突击发动后 / 造成伤害后各判一次（战法打伤害 = 2 轮）；敌军造成伤害不触发；持有者被伪报时停发。
  - 第 1 段：执行者是随机我军、目标是随机敌军、伤害类型跟随执行者较高属性、系数 1.2。
  - 第 2 段：连击或发动率 +4% 二选一；发动率对主动与突击都生效。
  - 第 3 段：被发动的战法 `ACTIVATED`、未进冷却（同回合可再发动）、准备战法跳过准备直接结算；候选含突击；缺省目标的突击打随机敌军。
  - 每段每触发器每回合上限 4 次。
- 明策回归：`tests/test_special_generals.py::MingCeTests` 不动，作为"行为不变"对照。
- 全量回归（既有 4 失败不变）。

### 4. 文档

- **CUSTOM_SKILLS 两镜像**：动作表加 `force_cast`；触发器章节补"成功发动"与"造成伤害后"各自独立的说明。
- **暂未实现清单**：新增 🟢 胜勇逐寇条目（机制完整；持续时间待确认项记入）。
- 项目阅读指南 v4.73 行 + 计数（战法 102 → 103，用例数）；记忆。

## 验证

1. 新测试全过；全量回归仅既有 4 失败；
2. 明策既有测试不变（通用入口抽取的行为零变化证据）；
3. 真实数据冒烟：带胜勇逐寇 + 主动 + 突击 + 准备战法的队伍跑 80 种子——三段效果都有落地、每段每回合不超过 4 次、强制发动的战法不进冷却；
4. 不提交 git。
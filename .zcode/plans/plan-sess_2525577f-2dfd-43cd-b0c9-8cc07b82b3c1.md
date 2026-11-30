# v4.69：新增突击战法「一骑当千」+ 突击战法支持"对敌军全体"

## Context

新增突击战法一骑当千（发动率 30%）："普通攻击之后，对敌军全体发动一次兵刃攻击（伤害率72%）；自身为主将时，该次兵刃攻击更为强力（伤害率108%）"。

调研发现两处现有能力不够，需要先补：

- **"对敌军全体"走不通**：v4.67 把突击顶层目标限定为单体（`custom_skills._assault_target_policy` 构建报错 + `active_skills.run_assault_skills` 跳过非单体），现有测试还断言 `FIXED_ALL_ENEMIES` 必须被拒。引擎 resolver 对全体目标本身没问题（`inherited_target_ids=None` 时选中全体存活敌军各结算一次）。
- **"主将时更强力"只能用 `conditional` 表达**：`damage` 动作写条件键会报错。库里已有同款惯例——扶危定倾"模板动作 + 按主将 `overrides` 改数值"（`skills.json:412-451`）。

已确认口径：加成照当锋摧决；测试库同名占位条目删除、样例里庞德改用新战法。

## 改动

### 1. 突击战法支持敌军全体目标（代码 2 处）

- **`battle_arena/custom_skills.py`**：`_assault_target_policy` 新增策略 `ASSAULT_TARGET_ALL = "ALL"`——顶层 `target` 的引擎模式为 `FIXED_ALL_ENEMIES`（含别名 `ALL_SINGLE_ENEMY`）时返回它；友军 / 我军群体与动作层专用目标仍报错（报错文案改为"只支持敌军单体或敌军全体"）。
- **`battle_arena/active_skills.py`**：`run_assault_skills` 的守卫改为按策略判断——新增 `_assault_policy(runtime)`（有执行计划取 `plan.assault_target`；无计划的旧式运行时仅放行单体，其余跳过），非单体不再被一律跳过。`_assault_inherited` 对非 INHERIT 返回 None，resolver 自行选全体。
- 已知边界（写进文档，不扩展）：多目标突击里 `ASSAULT_SKILL_AFTER` 的 `TRIGGER_TARGET` 与不写目标的动作只指向第一个结算目标，要打全体必须显式写 `target`。

### 2. 数据

**`data/skills.json` +1**（`skill_library` 末尾）：
```jsonc
"yi_qi_dang_qian": {
  "name": "一骑当千", "type": "ASSAULT", "activation_chance": 0.3,
  "activation_chance_bonus": [ADVANCEMENT 0.005, COLLECTION 0.015, DYNAMIC 0.01],  // 当锋摧决档
  "target": "FIXED_ALL_ENEMIES",
  "actions": [{
    "type": "conditional", "iterate": "SELF",
    "actions": [{ "type": "damage", "damage_type": "WEAPON", "coefficient": 0.72, "target": "FIXED_ALL_ENEMIES" }],
    "branches": [
      { "conditions": { "owner_position": "COMMANDER" }, "retarget": true, "overrides": { "1": { "coefficient": 1.08 } } },
      { "retarget": true }
    ]
  }]
}
```
两个分支都写 `retarget: true`——否则分支动作会被强制打到遍历目标 `SELF`（打到自己）。

**`data/skill_config.json` +1**：description 逐字照抄你的文本，tags（兵刃 / 群体 / 敌军），来源 `sanzhan_official`。

**删除测试库旧条目 `arena_assault_strike`**（5 处引用）：
- `data/test_skills.json` 删条目；`data/skill_config.json` 删对应 config（守卫要求 config 键集 = 两库战法 ID 并集）；`tools/skill_descriptions.py:32` 删该行。
- `samples/xiliang_vs_baima.json` 庞德：内联占位定义改为 `"carried_skills": ["yi_qi_dang_qian"]`（按 ID 引用主库，样例格式本就支持）。
- `data/test_generals.json` 庞德：`inherent_skill: null`、`carried_skills: ["yi_qi_dang_qian"]`（与生成器 `normalize_data.py` 的处理一致）。
- **写成"携带"而非"自带"的原因**：网页端规则是"任何武将的自带战法都不能被其他武将携带"（`web_data._inherent_skill_ids`）。若把一骑当千设为测试武将庞德的自带战法，所有武将在网页上都携带不了它。

### 3. 测试

- 更新 `tests/test_assault_target_rules.py`：`test_non_single_or_action_only_targets_are_rejected` 改为断言友军群体 / 动作层专用目标仍被拒；新增规则用例——顶层 `FIXED_ALL_ENEMIES` 打全体存活敌军（3敌→3次伤害、不掷选人骰、普攻目标已阵亡时照常发动）。
- 新增真实数据用例：主将携带 → 每名敌人伤害系数 1.08；副将携带 → 0.72；各恰好一次且不打自己；发动率 0.3、加成、config 描述。
- 样例队伍随机流会变：`tests/test_runner.py` 里依赖固定 seed=1 的 `test_prepared_skill_reaches_prepared_state` 若失败则另选固定 seed；其余为冒烟断言不受影响。
- 全量回归（既有 4 个失败不变）。

### 4. 文档（全同步）

- **CUSTOM_SKILLS 两镜像**：7.8 目标规则表加 `FIXED_ALL_ENEMIES` 行并改"非单体报错"措辞，要点补"多目标突击的 TRIGGER_TARGET 只指向第一个目标"；6.3.1 `overrides` 段补一骑当千为"按主将位置改伤害率"示例；9.3 速查 `ASSAULT` 行。
- README `ASSAULT` 行、ROUND_PHASES 两镜像第 12 步与两份 xlsx 备注补"或敌军全体"。
- 计数：三战 92→93（项目阅读指南 L324 与 v4.69 行、README、data/README）；测试战法 40→39（config 覆盖总数仍 132）；用例数。
- 暂未实现清单若提及一骑当千则更新；记忆（项目事实 v4.69 段 + 索引）。

## 验证

1. 新测试全过；全量回归仅既有 4 失败；
2. 真实数据冒烟：主将 / 副将各带一骑当千跑 80 种子——发动率约 30%、每次发动打全体存活敌军、系数 1.08 / 0.72、无自身伤害；样例 `xiliang_vs_baima.json` 跑通且战报出现一骑当千；
3. 网页目录（进程内 `load_catalog` + `curl /api/library`，不起浏览器）：一骑当千可见、旧占位条目消失、测试武将庞德默认携带一骑当千、其它武将仍可携带它；
4. 不提交 git；运行中的网页服务需重启才生效（不代为重启）。
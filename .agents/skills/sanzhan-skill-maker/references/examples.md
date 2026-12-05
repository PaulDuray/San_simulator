# 范例：原文片段 → 框架写法

> 四个真实条目，各演示一类写法。原文随时可重取：`python <skill>\scripts\guide_section.py entry <id>`
> （打印 skills.json / skill_config.json 里的条目原文和引用它的测试文件）。JSON 为节选，以库里为准。

## 例 1 万军取将 `wan_jun_qu_jiang`——指挥 · 战前自挂状态 · 受属性影响的概率 · 全体伤害

描述："战斗中，自身无法普通攻击但获得30%倒戈，且每回合有80%概率（受武力影响）对敌军全体造成兵刃伤害（伤害率116%）。"

| # | 原文片段 | 时机 / 主体 / 目标 | 框架写法 | 规则 |
|---|---|---|---|---|
| ① | 自身无法普通攻击 | 战前 / 自己 | `state` → `disarm`（持有即 100% 封普攻；库内首个负面自挂） | R15 |
| ② | 获得30%倒戈 | 战前 / 自己 | `state` → `weapon_lifesteal`，`rate: 0.3` | 速查 §7 |
| ③ | 每回合有80%概率（受武力影响） | 携带者行动开始 | `chance: 0.8` + `chance_scaling {ATTACK, a1600, b1600, c1}` + `chance_cap: 1.0`（a/b/c 用户给定） | R1、R2、R6 |
| ④ | 对敌军全体造成兵刃伤害（伤害率116%） | 敌军全体 | `damage` `WEAPON` `1.16` → `FIXED_ALL_ENEMIES`；受武力影响只强调类型，不配 `scaling` | R1 |

```jsonc
"wan_jun_qu_jiang": {
  "name": "万军取将", "type": "COMMAND", "target": "SELF",
  "triggers": [
    { "event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
      { "type": "state", "state_id": "disarm", "target": "SELF", "duration": 99, "removable": true },
      { "type": "state", "state_id": "weapon_lifesteal", "rate": 0.3, "target": "SELF", "duration": 99, "removable": true }] },
    { "event": "ACTION_START_SKILLS", "chance": 0.8,
      "chance_scaling": { "attribute": "ATTACK", "a": 1600, "b": 1600, "c": 1 }, "chance_cap": 1.0,
      "actions": [{ "type": "damage", "damage_type": "WEAPON", "coefficient": 1.16, "target": "FIXED_ALL_ENEMIES" }] }
  ],
  "notes": ["自身无法普通攻击 = 缴械 disarm", "30% 倒戈 = weapon_lifesteal", "每回合 80% × (武力+1600)/1600，cap 1.0；全体兵刃 116%"],
  "influence_notes": []
}
```

③④ 按 R6 挂 `ACTION_START_SKILLS`（携带者行动开始；v4.76 由 `ROUND_START` 改正——"每回合"不是"战斗回合"）。
测试：`tests/test_wan_jun_qu_jiang.py`（断言全体兵刃全部落在持有者行动期间；模板 `assets/test_template.py` 即以它为例）。

`skill_config.json` 同 ID 条目（介绍逐字照抄；tags 恰好 8 键）：

```jsonc
"wan_jun_qu_jiang": {
  "description": "战斗中，自身无法普通攻击但获得30%倒戈，且每回合有80%概率（受武力影响）对敌军全体造成兵刃伤害（伤害率116%）。",
  "tags": { "effect": ["减益", "增益"], "damage_type": ["兵刃"], "damage_state": [],
            "target": ["自身", "敌军"], "scope": ["群体"], "control": ["缴械"], "buff": ["倒戈"], "debuff": [] },
  "source": "sanzhan_official", "sources": ["sanzhan_official"]
}
```

## 例 2 胜勇逐寇 `sheng_yong_zhu_kou`——指挥 · 多时机数组触发器 · 组目标当执行者 · 多候选 · 强制发动

描述："自身成功发动主动/突击战法或造成伤害后，有概率触发以下效果，每个效果独立判定且每回合最多触发四次：40% 概率使我军随机单体对敌军随机单体发动一次攻击（伤害率120%，受我军单体武力或智力最高一项影响）；40% 概率使我军随机单体获得连击状态或4%主动/突击战法发动率提升；4% 概率使我军随机单体立刻发动一个不需要准备和冷却的主动或突击战法。"

| # | 原文片段 | 框架写法 | 规则 |
|---|---|---|---|
| ① | 成功发动主动/突击战法**或**造成伤害后 | **一条**触发器：`event: [ACTIVE_SKILL_AFTER, ASSAULT_SKILL_AFTER, DAMAGE_DEALT]` + `subject_side: SELF`（伤害后不套用"主体缺省自己"；对发动类事件写 SELF 与缺省等价） | R5、R10 |
| ② | 每回合最多触发四次 | 同一条触发器 `max_fires_per_round: 4`——跨三个时机合计（v4.76 前拆成两条各 4 次，计数偏多） | R11 |
| ③ | 我军随机单体…对敌军随机单体发动攻击 | `group` `target: SINGLE_RANDOM_TEAM` + `target_as_actor: true`，内层 `damage` `HIGHER_OF_ATTACK_AND_INTELLIGENCE` `1.2` → `SINGLE_RANDOM_ENEMY` | 速查 §5 |
| ④ | 获得连击**或**4% 发动率提升 | `state` `CHOOSE_N_RANDOM_TEAM` + `target_count: 1` + `apply_type: random` + `state_ids: [combo, arena_activation_up rate 0.04]` | R12 |
| ⑤ | 立刻发动一个不需要准备和冷却的主动/突击 | `force_cast` `target: CHOOSE_N_RANDOM_TEAM` + `target_count: 1` | 速查 §5 |

```jsonc
"sheng_yong_zhu_kou": {
  "name": "胜勇逐寇", "type": "COMMAND", "target": "SELF",
  "triggers": [
    // 段一：40% 我军随机单体攻击敌军随机单体
    { "event": ["ACTIVE_SKILL_AFTER", "ASSAULT_SKILL_AFTER", "DAMAGE_DEALT"], "chance": 0.4,
      "max_fires_per_round": 4, "conditions": { "subject_side": "SELF" },
      "actions": [{ "type": "group", "target": "SINGLE_RANDOM_TEAM", "target_as_actor": true,
        "actions": [{ "type": "damage", "damage_type": "HIGHER_OF_ATTACK_AND_INTELLIGENCE",
                      "coefficient": 1.2, "target": "SINGLE_RANDOM_ENEMY" }] }] },
    // 段二：40% 连击 或 发动率 +4%（event / conditions 同上）
    { "event": ["…同上…"], "chance": 0.4, "max_fires_per_round": 4, "conditions": { "subject_side": "SELF" },
      "actions": [{ "type": "state", "target": "CHOOSE_N_RANDOM_TEAM", "target_count": 1, "apply_type": "random",
        "state_ids": [{ "state_id": "combo", "duration": 1, "removable": true },
                      { "state_id": "arena_activation_up", "rate": 0.04, "duration": 1, "removable": true }] }] },
    // 段三：4% 立刻发动
    { "event": ["…同上…"], "chance": 0.04, "max_fires_per_round": 4, "conditions": { "subject_side": "SELF" },
      "actions": [{ "type": "force_cast", "target": "CHOOSE_N_RANDOM_TEAM", "target_count": 1 }] }
  ]
}
```

段一的攻击若由持有者执行，其伤害照旧再判一次"造成伤害后"（重入守卫按"触发器 × 时机"，用户确认保留）。
tags：`"effect": ["增益"], "buff": ["连击", "发动率提升"]`。测试：`tests/test_sheng_yong_zhu_kou.py`（含 `test_real_entry_shape` 断言真实条目的触发器形状）；数组语义的框架用例在 `tests/test_trigger_event_array.py`。

## 例 3 文昭济民 `wen_zhao_ji_min`——指挥 · 按属性缩放的属性提升 · 回合结束概率 · 随机 2-3 人治疗 · 已损失兵力加成

描述："战斗中，自身全属性和友军最高属性提升（提升值相当于自身魅力的16%），且每回合结束有50%概率（受魅力影响）治疗我军群体（2-3人）（治疗率60%，受魅力和已损失兵力影响）。"

| # | 原文片段 | 框架写法 | 规则 |
|---|---|---|---|
| ① | 自身全属性提升（自身魅力的16%） | `attribute` `attribute: combat`（四维）`mode: flat` `amount: 1` + `scaling {CHARISMA, a0, b6.25, c1}`（1/6.25 = 16%） | 速查 §5 |
| ② | 友军最高属性提升 | `attribute: highest` → `FIXED_ALL_ALLIES` | 速查 §5 |
| ③ | 每回合结束有50%概率（受魅力影响） | `ROUND_END` + `chance 0.5` + `chance_scaling {CHARISMA, a300, b400, c1}` | R1、R2 |
| ④ | 治疗我军群体（2-3人） | `group` `CHOOSE_N_RANDOM_TEAM` + `target_count: [2, 3]`（区间只有 damage 与 group 接受） | R12 |
| ⑤ | 治疗率60%，受魅力影响 | `recovery` `attribute: CHARISMA` `heal_coefficient: 0.6`（公式内置，无缩放键） | R1 |
| ⑥ | 受已损失兵力影响 | `coefficient_bonus {meter: troops_lost, scope: TARGET, per_unit, cap}`（被治疗者口径；系数用户给定） | R13 |

```jsonc
"wen_zhao_ji_min": {
  "name": "文昭济民", "type": "COMMAND", "target": "SELF",
  "triggers": [
    { "event": "PRE_BATTLE_SKILL", "chance": 1.0, "actions": [
      { "type": "attribute", "target": "SELF", "attribute": "combat", "mode": "flat", "amount": 1,
        "scaling": { "attribute": "CHARISMA", "a": 0, "b": 6.25, "c": 1 }, "duration": 99, "removable": true },
      { "type": "attribute", "target": "FIXED_ALL_ALLIES", "attribute": "highest", "mode": "flat", "amount": 1,
        "scaling": { "attribute": "CHARISMA", "a": 0, "b": 6.25, "c": 1 }, "duration": 99, "removable": true }] },
    { "event": "ROUND_END", "chance": 0.5,
      "chance_scaling": { "attribute": "CHARISMA", "a": 300, "b": 400, "c": 1 },
      "actions": [{ "type": "group", "target": "CHOOSE_N_RANDOM_TEAM", "target_count": [2, 3],
        "actions": [{ "type": "recovery", "attribute": "CHARISMA", "source_troops": "CASTER", "heal_coefficient": 0.6,
                      "coefficient_bonus": { "meter": "troops_lost", "scope": "TARGET", "per_unit": 0.00013, "cap": 1.0 } }] }] }
  ]
}
```

tags：`"effect": ["增益"], "buff": ["属性提升", "兵力恢复"]`。测试：`tests/test_sp_zhen_ji.py`（含 `_force_skill_chance` 钉概率的写法）。

## 例 4 梦·仁德载世 `meng_ren_de_zai_shi`——受到伤害时治疗 · 造成治疗时给减伤 · 主将分支改概率

描述："战斗中，我军全体每次受到伤害时自身有50%概率（受智力影响）治疗我军兵力最低单体（治疗率50%）。每回合治疗我军群体（2-3人，治疗率68%，受智力影响）。自身每次造成治疗时，使治疗目标受到伤害降低4%（受智力影响），持续1回合，且有10%概率对敌军单体施加虚弱状态，持续1回合。自身为主将时，施加虚弱状态的概率提高至25%。"

```jsonc
// ① 我军全体每次受到伤害时……治疗我军兵力最低单体
{ "event": "DAMAGE_RECEIVED", "chance": 0.5,
  "chance_scaling": { "attribute": "INTELLIGENCE", "a": 1000, "b": 1000, "c": 1 },
  "conditions": { "subject_side": "TEAM" },            // R5：受击类事件必须显式写阵营；TEAM 含自己
  "actions": [{ "type": "recovery", "attribute": "INTELLIGENCE", "heal_coefficient": 0.5,
                "target": "SINGLE_LOWEST_TROOPS_TEAM" }] }

// ③ 自身每次造成治疗时 → 减伤（可叠加）+ 虚弱（主将 25%）
{ "event": "UNIT_HEALED", "chance": 1.0,
  "conditions": { "actor_side": "SELF" },             // R5：event_actor 是治疗者
  "actions": [
    { "type": "state", "state_id": "arena_incoming_down", "rate": 0.04,
      "rate_scaling": { "attribute": "INTELLIGENCE", "a": 1000, "b": 1000, "c": 1 },   // R1：增减伤写了受影响就必须缩放
      "target": "TRIGGER_TARGET", "duration": 1, "removable": true, "stack_mode": "accumulate" },  // R9
    { "type": "conditional", "iterate": "SELF",
      "actions": [{ "type": "state", "state_id": "weakness", "target": "SINGLE_RANDOM_ENEMY",
                    "chance": 0.1, "duration": 1, "removable": true }],
      "branches": [
        { "conditions": { "owner_position": "COMMANDER" }, "retarget": true, "overrides": { "1": { "chance": 0.25 } } },
        { "retarget": true } ],                        // R7：分支动作自选目标 → 两个分支都 retarget
    } ] }
```

测试：`tests/test_meng_ren_de_zai_shi.py`。

# v5.23：新武将徐庶 + 自带战法「处兹不惑」（计划，待确认后执行）

日期：2026-12-20。用户原文为唯一口径；本计划按 sanzhan-skill-maker 流程产出。

## 一、校准精算（按 v5.11 用户裁决口径）

- 面板（满红典藏动态 50 级全智力加点）= base + growth×49 + 加点120（配置2 满进阶典藏动态）
  = 93 + 2.33×49 + 120 = 327.17 → **round 1 位 = 327.2**
- 校准值 cal = (327.2 × 1.2 + 20) × 1.1 = 412.64 × 1.1 = **453.904**
- 概率公式（速查 §6）：最终 = 0.5 × ((智 + a)/b × c)。要求 cal 点 = 0.78：
  (453.904 + a)/b = 1.56，**a = b** → b = 453.904/0.56 = 810.5428… → **a = b = 810.543（3 位小数，v5.11 风格），c = 1**
- 验算：(453.904 + 810.543)/810.543 = 1.5600002 → 0.5×1.56 = **0.78 ✓**
- 执行时用脚本按项目 round 规则复算（预期一致）。

**「四个影响因子 abc 一致」的解读（待确认项①）**：四个 = **四个施加概率**（灼烧/虚弱/休整/急救各 0.5 受智力），共用上表 a/b/c。灼烧伤害率与治疗率的「受智力」按框架既有口径——灼烧 `continuous_damage_coefficient` **禁止**配缩放（v4.80；v5.13 起 DOT 施加时按攻方实时属性跑基础公式记录基数，谋略通道天然含智力）；休整/急救治疗率写 `attribute: INTELLIGENCE` + `heal_coefficient` 走**内置公式**（库内 休整58%受智 / 急救60%受智 先例同款），不配自定义 abc。

## 二、逐句拆解表

| # | 原文 | 时机/事件 | 主体→目标 | 数值/概率 | 持续/叠加 | 框架写法 | ❓ | 测试 |
|---|---|---|---|---|---|---|---|---|
| 1 | 处兹不惑（主动，发动率50%） | 行动轮主动判定 | 自己 | activation_chance 0.5 | — | type ACTIVE | — | test_activation |
| 2 | 使敌军群体（2-3人）有50%概率（受智力影响）陷入灼烧（伤害率50%，受智力影响） | 战法效果 | 自己→随机2-3敌 | chance 0.5 + chance_scaling(智, a=b=810.543, c=1)；灼烧系数 0.5（DOT 基础公式含施加者智力） | duration 1，可驱散 | group{target: CHOOSE_N_RANDOM_ENEMY, target_count:[2,3]} → state burn（逐目标各掷） | ①因子解读 | test_burn |
| 3 | （同目标群）虚弱状态 | 同上 | 同上 | chance 0.5 + 同 chance_scaling | duration 1 | group 内并列 state weakness（无幅度键，固定效果） | — | test_weakness_independent |
| 4 | 使我军群体（2-3人）有50%概率（受智力影响）进入休整（治疗率50%，受智力影响） | 同上 | 自己→随机2-3我军(含自己) | chance 0.5 + 同 chance_scaling；heal_coefficient 0.5 + attribute INTELLIGENCE（内置公式） | duration 1 | group{target: CHOOSE_N_RANDOM_TEAM, target_count:[2,3]} → state recuperation | ②急救内部概率 | test_recuperation |
| 5 | 急救（治疗率50%，受智力影响）状态 | 同上 | 同上 | chance 0.5 + 同 chance_scaling；heal_coefficient 0.5（recovery_model DAMAGE_RATIO？照草船先例核对） | duration 1 | 同 group 内 state first_aid；effect_chance 不写=受伤必触发 | ② | test_first_aid |
| 6 | 每种状态独立判定 | — | — | 四个 chance 逐目标各掷 | — | state 自身 chance（速查 §5 follow_up 注：逐目标各掷） | — | test_independence |
| 7 | 均持续一回合 | — | — | duration 1 ×4 | refresh 缺省（不可叠加） | duration 1 | — | test_expiry |

## 三、数据草案

**武将**（`data/generals.json`，三战普通无前缀）：`xu_shu` 徐庶，蜀，统御 6，适性 骑S/盾B/弓A/枪B/器B，武 64/0.3、智 93/2.33、统 87/1.70、速 48/0.51、政 80/0.79、魅 81/1.05（用户给定，全自定无需 slgsim 抓取），`inherent_skill: chu_zi_bu_huo`；无本地立绘（占位显示，同 SP马超先例）。general_config 无条目（无多选一）。

**战法**（`data/skills.json` 主库追加）：
```json
"chu_zi_bu_huo": {
  "name": "处兹不惑", "type": "ACTIVE",
  "activation_chance": 0.5,
  "target": "SELF",
  "actions": [
    { "type": "group", "target": "CHOOSE_N_RANDOM_ENEMY", "target_count": [2, 3],
      "actions": [
        { "type": "state", "state_id": "burn", "chance": 0.5,
          "chance_scaling": { "attribute": "INTELLIGENCE", "a": 810.543, "b": 810.543, "c": 1 },
          "continuous_damage_coefficient": 0.5, "duration": 1, "removable": true },
        { "type": "state", "state_id": "weakness", "chance": 0.5,
          "chance_scaling": { 同上 }, "duration": 1, "removable": true }
      ] },
    { "type": "group", "target": "CHOOSE_N_RANDOM_TEAM", "target_count": [2, 3],
      "actions": [
        { "type": "state", "state_id": "recuperation", "chance": 0.5,
          "chance_scaling": { 同上 }, "attribute": "INTELLIGENCE",
          "heal_coefficient": 0.5, "duration": 1, "removable": true },
        { "type": "state", "state_id": "first_aid", "chance": 0.5,
          "chance_scaling": { 同上 }, "attribute": "INTELLIGENCE",
          "heal_coefficient": 0.5, "duration": 1, "removable": true }
      ] }
  ],
  "notes": [ 校准推导（面板327.2 / cal 453.904 / a=b=810.543 / 概率78%锚点）、四概率共用因子、DOT 与治疗率受智力走内置口径 ]
}
```
（急救键形按草船/军令先例核对：`recovery_model` 是否需要、`effect_chance` 缺省语义——执行时以 `entry first_aid 用例` + 5.2 节为准。）

**skill_config**：description 逐字照抄用户文案；tags 八键（effect: 伤害/治疗/减益/增益、damage_state: 灼烧、target: 敌军/我军、scope: 群体、control: 虚弱?…执行时按 8 键模板归类）；三战来源字段照既有三战条目。

## 四、执行步骤

1. 待确认项回答后：generals.json / skills.json / skill_config.json 三处锚点追加；`validate_skills.py` 全绿 + `--counts`（武将 116→117、战法 128→129）。
2. 测试 `tests/test_chu_zi_bu_huo.py`（模板）：入库形状（两 group、四 state、共用 chance_scaling、a=b）；**校准断言**（面板 327.2 → chance=0.78，直接调倍率解算或大样本统计）；独立判定（同回合 burn 与 weakness 不同目标组合）；敌我分组正确（灼烧/虚弱仅敌、休整/急救仅我军含自己）；2-3 人范围；duration 1 到期；徐庶武将构建 + 组队打一场。全量回归（基线 1849 全绿）。
3. 冒烟 `smoke_skill.py --seeds 40`：发动次数、四状态施加率（≈0.5×实测倍率）、休整/急救治疗量级、灼烧跳伤量级。
4. 文档同步：data/README（generals/skills 行计数）、README×2 计数、阅读指南版本行 v5.23 + 计数 1849+N、AI协作日志、本计划执行记录、记忆。

## 五、待确认项（已全部裁决，2026-12-20 用户确认）

1. **「四个影响因子」= 四个施加概率共用 a=b=810.543** ✓（推荐项采纳）；灼烧伤害率与治疗率的「受智力」按框架内置公式（DOT 基础伤害含施加者智力、治疗 attribute+heal_coefficient 内置倍率）不配自定义 abc。
2. **急救每次受伤必触发** ✓（推荐项采纳；effect_chance 不写——草船 70%、军令 40% 是显式写了概率的先例，处兹不惑描述未写内部概率）。
3. **我军群体（2-3人）含徐庶本人** ✓（推荐项采纳；CHOOSE_N_RANDOM_TEAM 语义）。

## 六、执行记录

- 2026-12-20 三项裁决确认后开始执行；急救「治疗率50%受智力」键形核对：军令（zhi_jun_yan_ming）first_aid 即 `attribute: DEFENSE, heal_coefficient: 0.6` 无 recovery_model——处兹不惑照此写 `attribute: INTELLIGENCE, heal_coefficient: 0.5`，无 effect_chance。
- 数据落盘：generals.json（xu_shu，追加于 st_yu_jin 后）/ skills.json（chu_zi_bu_huo，skill_library 末尾）/ skill_config.json（sanzhan_official）；validate 全绿，三战 128→129、config 167→168。
- 测试 `tests/test_chu_zi_bu_huo.py` 10 用例；两处断言修正：a=b>0 时 factor(0)=1（0 智力仍基准 50%，非 0）；burn 到期=施加后跳一跳的下一回合（DOT 语义），改「仅第 1 回合强制发动 + rounds=3」防刷新干扰。
- 全量回归揪出三处元数据规范并补齐：①general_config.json 缺 xu_shu 条目（补 sanzhan_table + inherent_skill_name）；②effect 标签「治疗」不在 {伤害,控制,增益,减益} 白名单——归 buff（金丹秘术先例）；③test_split_tool_idempotent 揭示 general_data.json 需与拆分工具输出同步——跑 `tools/split_general_config.py` 只落 `"xu_shu": {}` 占位（备份/还原校验过，其余零改动），手动补全默认条目（level 50 / advancement 0 / CAVALRY / troops 10000，照 zhou_tai）。
- 全量 `Ran 1860` 全绿（+10；基线实测 1850——文档旧记 1849 少 1，本轮一并修正为 1860）。smoke 40 种子：40/40 活跃、137 次发动尝试 / 67 生效、场均伤害 428 + 治疗 1386；战报抽样确认敌将灼烧/虚弱独立（赵云只中灼烧）、我军含徐庶本人（获得急救）、灼烧跳伤 91 点。
- 文档同步：data/README（116→117 将 / 128→129 法 + v5.23 批次）、README×2（117/129/168/157 .py/1860 用例）、项目阅读指南（头部核对行 + §6 + §9 实测注 + 版本表 v5.23 行）、AI协作日志、本记录、记忆。commit `feat: v5.23 …` + u- 标签双推。

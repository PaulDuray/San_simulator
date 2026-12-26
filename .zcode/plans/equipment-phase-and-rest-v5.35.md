# v5.35 计划与执行记录：回复规则 + 新武将 + 装备阶段 + 剩余 29 条特技

> 状态：2026-12-26 计划获批，第一波执行中。子代理开工前先读 §2（公共约束）与 §3（契约），再读自己那一包。

## 1. 用户裁决（逐字）

1. 回复规则：「不受属性影响的回复直接回复就好（比如百战无怯的“恢复一定兵力（恢复率200%）”，括号中只声明了回复率但没说受什么属性影响，那么就直接回复不计算属性），因为治疗公式是“最终回复=（兵力回复+影响属性值）*回复系数*（1+进阶数量*0.02）”，没有影响属性值时直接用兵力回复计算就好。」
   → 现有定义改 6 处：百战无怯、垒实迎击、妖气、佳人、操权御衡、梦·仁德载世第一段（用户选「6 处全改」）。梦·仁德载世第二段写了「受智力影响」，不动。
2. 新武将：马超、华佗、夏侯渊、貂蝉（数据取 slgsim）；机巧 / 望族一并补齐（用户选「一并补齐」）→ 新增黄月英 + 自带「工神」，给袁术补自带「符命自立」并实装玉玺机制。
3. 装备阶段：
   - 「装备的六维属性加成（非装备特技）应当在战前准备阶段作为状态施加给持有武将，比如武将a持有武力+10且有蛮力特技的雕金剑，那么在战前准确阶段武将a先因为雕金剑本身的属性加成获得10点武力，文案写“武将a 因为 雕金剑 的作用，xxx”；然后再获得雕金剑的“蛮力”，文案写“武将a 获得 雕金剑 的【蛮力】”。【蛮力】的真正生效时间时战前准备战法阶段的装备阶段，在所有武将的被动战法战前效果生效后，装备特技再生效，以【蛮力】为例文案为“武将a 发动特技【蛮力】，xxxx”。」
   - 编排（用户答复）：「装备阶段先出全体武将的属性行，再出全体的获得特技行。战前准备阶段特技生效节点在战法阶段的被动发动之后，阵法之前。原先的排序被动、阵法、兵种、指挥、装备特技、缘分有误，应该是被动、装备特技、缘分、阵法、兵种、指挥，修正一下，并记得修改相应文件。」
   - 发动行格式（用户选）：这次发动的全部效果并入同一行，用「；」连接；作用于自己的省略名字，作用于别人的带名字。
4. 回复规则的「顺带发现」本版不改：直接回复动作不乘进阶系数（只有急救 / 休整类状态乘）。用户批准计划时未要求统一。
5. 表格里是主会话拟的默认口径（见 §5），用户批准计划时未提异议。
6. 仙人标签（2026-12-26 用户在第一波执行中答复，逐字）：「张角不算仙人，仙人目前只有左慈、于吉和华佗。」→ 张角只加黄巾军标签；华佗条目加 `immortal: true`（既有规则：入战后全属性 +30% + 详情页「仙人」标签）。

## 2. 公共约束（每个子代理必须遵守）

- 项目根 `F:\game\san simulator`，代码在 `battle_arena/`；解释器一律 `battle_arena/.venv/Scripts/python.exe -X utf8`（裸 `python` 是 WindowsApps 存根，exit 9009）。
- **只改本包白名单内的文件**；确实需要白名单外的文件才能完成时，停下，在报告里写明文件与原因，不要擅自改（本包自己的新测试文件除外）。
- **不做任何 git 写操作**（add / commit / stash / checkout / reset 等一律不许），提交由主会话统一做。
- **不动用户本地数据**：`data/general_config.json`、`data/general_data.json`、`data/team_data.json`、`data/equipment_data.json`、`tuo_skills.json`、`tuo_skill_config.json`、`samples/`、`test for balance/`。唯一例外是「新武将包」按三件套流程**追加**新武将条目（见 P2），不得改动任何既有条目的内容（P2 里列明的两处除外）。
- **用户手写的既有战法定义只读**：`data/skills.json`、`data/skill_config.json` 的既有条目不改，只允许追加新条目。`equipment_skills.json`（特技元数据）、两份 xlsx、所有文档第二波统一改，本波不碰；但要在报告里给出第二波需要的信息。
- **不跑全量测试**（主会话统一跑）；只跑本包的新测试 + 与本包改动直接相关的既有测试文件。
- 不用系统浏览器、任何命令都不带 `--open`；第一波不需要浏览器。
- **独立工作树**（2026-12-26 派出前定稿：7 包不共用一棵树，避免撞到别人的半成品）：每个子代理只在自己的 git 工作树里工作，绝不改主工作树 `F:\game\san simulator\battle_arena` 下的文件（主树只读参考）。

  | 包 | 工作树（`F:\game\san simulator\.zcode\worktrees\` 下） | 分支 |
  |---|---|---|
  | P1 | `p1-equipment` | `v535/p1-equipment` |
  | P2 | `p2-generals` | `v535/p2-generals` |
  | P3 | `p3-trigger` | `v535/p3-trigger` |
  | P4 | `p4-rules` | `v535/p4-rules` |
  | P5 | `p5-actions` | `v535/p5-actions` |
  | P6 | `p6-counter` | `v535/p6-counter` |
  | P7 | `p7-jade` | `v535/p7-jade` |

  - 工作树从 `1705834` 拉出，用户的本地数据文件（`general_config.json` / `general_data.json` / `team_data.json` / `equipment_data.json` / `tuo_*.json` / `test_team_config.json` / `samples`）已同步进去；没有 `.venv` 与立绘。解释器用主树的 `F:/game/san simulator/battle_arena/.venv/Scripts/python.exe -X utf8`，工作目录设为自己工作树的 `battle_arena`（已验证导入的是工作树里的代码）。
  - git 规则：只允许在自己的工作树里 `git add <具体文件>` + `git commit`；不 push、不 stash、不 checkout / rebase / merge、不动别的分支。本地数据文件一律不提交（P2 的改动留在工作树里，由主会话搬回主树）。收尾必须提交自己改过的全部文件（本地数据除外），报告给出提交短 SHA 与 `git status --short` 原文。
  - 白名单仍然要严守（主会话最后逐分支合并，白名单就是为了避免合并冲突）；`config.py` / `action_executor.py` / `skills.json` 等大文件只做定点改动、不整文件重写，减少合并冲突面。
- 引擎目录 `battle_arena/sgs_v2/battle_core/` 是 vendored 代码，能不改就不改；必须改的，在报告里逐条列出（文件 / 函数 / 改了什么），供 VENDORED 登记与文档同步。
- **自检报告必须如实**：写测试命令与输出原文（Ran / OK / FAIL 数）；任何近似、未完成、跳过的事项单列，不得把近似写成已完成。数值类结论要有可复现的脚本或测试。
- 行号都是调研时的近似值，以 grep 为准。

## 3. 包间契约

| 编号 | 契约 | 提供方 → 使用方 |
|---|---|---|
| C1 | 新武将 uid：`ma_chao` 马超、`hua_tuo` 华佗、`xia_hou_yuan` 夏侯渊、`diao_chan` 貂蝉、`huang_yue_ying` 黄月英 | P2 → 全体 |
| C2 | 新战法 id：`shuo_xue_zong_heng` 槊血纵横、`qing_nang` 青囊、`jiang_xing_qi_ji` 将行其疾、`bi_yue` 闭月、`gong_shen` 工神（P2）；`fu_ming_zi_li` 符命自立（P7）。P2 负责把袁术的 `inherent_skill` 挂成 `fu_ming_zi_li` | P2 / P7 → 全体 |
| C3 | 武将标签：`generals.json` 条目字段 `yellow_turban: true`（黄巾军，新增）、`immortal: true`（仙人，既有字段）。P2 负责在数据上给张角加 `yellow_turban`；P6 负责战斗期标签集合与查询函数 `battle_arena/unit_labels.py::unit_has_label(context, unit_id, label) -> bool`（`label` 取 `"yellow_turban"` / `"immortal"`）。P5 用奇门、P6 用道纲。P5 的测试若在 P6 完成前需要它，用 monkeypatch 打桩，**不要自建同名文件** | P2 / P6 → P5 / P6 |
| C4 | 奇谋伤害提高状态 id：`arena_strategem_damage_up`（state，`rate` 为相对加成，作用于持有者造成的奇谋会心伤害）。P4 提供通道，P5 的长虑写 `rate: 0.10` | P4 → P5 |
| C5 | 特技定义文件：`data/equipment_skill_defs_batch6.json`（P1：16 条静态属性特技）/ `batch7`（P3）/ `batch8`（P4）/ `batch9`（P5）/ `batch10`（P6）/ `batch11`（P7）。加载器 `equipment.load_skill_defs` 自动合并 `batch*.json`，id 重复会报中文错 | 各包 |
| C6 | 测试文件：`tests/test_equipment_phase.py`（P1）/ `test_equipment_skills_batch7.py` … `batch11.py`（P3–P7）/ `tests/test_new_generals_v535.py`（P2）/ `tests/test_fu_ming_zi_li.py`（P7）/ `tests/test_recovery_no_attribute.py`（P4） | 各包 |
| C7 | 装备来源标记：装备槽 `SkillSlot.EQUIPMENT_*`（判定入口 `skill_runtime.is_equipment_slot`）；装备来源状态的 `source_skill_id` 沿用既有 `equipment:` 前缀约定（`resolve_source_skill_type` 对该前缀返回 `"EQUIPMENT"`） | 既有 |
| C8 | 回复写法：`recovery` 动作与 first_aid / recuperation 状态的 `attribute` 可省略；省略 / `null` / `"NONE"` 都表示不取属性（影响属性值 = 0） | P4 → 第二波 |
| C9 | 发动行句式（装备槽来源）：`{武将} 发动特技【{特技名}】，效果1；效果2`；获得行 `{武将} 获得 {装备名} 的【{特技名}】`；属性行 `{武将} 因为 {装备名} 的作用，{属性变化文本}`（属性变化文本沿用 `_attribute_change_text` 现有写法，如 `武力 +10（240.0 → 250.0）`）。**子句名字规则（实测返工后定稿，见 §7 第三 / 四轮）**：省不省名字由整行决定——效果全部作用于发动者自己时子句省略名字；只要有一条作用于别人，作用于自己的子句也带名字（四类子句同此规则：状态获得 / 属性文本 / 恢复 / 伤害）；`note` 子句是描述性文字，不参与判定、永不加前缀 | P1 |

## 4. 任务包

### P1 装备阶段（子代理：装备阶段）

**目标**：战前顺序改为 被动 → 装备特技 → 缘分 → 阵法 → 兵种 → 指挥；装备属性加成改状态；三句战报文案；16 条静态属性特技补引擎定义；破坏可禁用装备属性状态。

**文件白名单**：`battle_arena/builder.py`（`ArenaBattle.run` 注册区 + 新的装备处理器）、`battle_arena/web_data.py`、`battle_arena/equipment.py`、`battle_arena/report.py`、`battle_arena/report_simple.py`、`battle_arena/intimidation_seal_support.py`、`battle_arena/skill_trigger_system.py`（只动 `_publish_activation_note` 一带，P3 同时在改其它区域）、`battle_arena/config.py`（仅在需要传字段时定点加）、`data/equipment_skill_defs_batch6.json`、`tests/test_equipment_phase.py`、`tests/test_equipment_battle.py`、`tests/test_equipment_skills_batch1.py`。

**调研落点**：
- 战前流程：`sgs_v2/battle_core/pre_battle_scheduler.py` `run_pre_battle_preparation_phases`（:214-228）：validate → 被动（`process_pre_battle_passive_skills` :105-137）→ 阵法 → 兵种 → 指挥；每阶段末尾跑自定义处理器列表（`_CUSTOM_PASSIVE_PROCESSORS` 等）。战前顺序 `pre_battle_order.py:69-77`。
- 注册点 `builder.py:268-297` `ArenaBattle.run`：被动处理器 `_stage_processor("PASSIVE")`（:287-289，当前把装备槽 PASSIVE 也派发了）、指挥处理器、缘分状态处理器（:275-282，当前注册为 COMMAND 处理器所以排在指挥之后）。
- 属性状态通道照缘分 `builder.py:854-923` `_apply_bond_states`（`build_apply_state_effect` → `effect_executor.execute`）；`StateInstance` 有 `source_id / source_skill_id / source_skill_slot / runtime_params / removable`；`modifier_conflict_rule` 按 (source_id, source_skill_id, slot, attribute) 判重，每件装备用不同的 `source_skill_id` 即可叠加。
- 破坏：`intimidation_seal_support.py:85-114` `resolve_source_provider_keys` 对无 runtime 的纯装备来源返回空，要在函数开头加「`source_skill_id` 带 `equipment` 前缀 → 直接合成键」的分支。
- 战报：`report.py:270-320` `_attribute_change_text`；STATE_APPLIED（:858-867，句式 `{target} 获得状态【{label}】`）；BATTLE_NOTE（:989-997，message 原样成行）；`skill_trigger_system.py:994-1046` `_publish_activation_note`；`report_simple.py:40` `_CAST_HEAD_RE`（只认 `X 发动了【Y】`）。
- `web_data.py:852-899` `_apply_equipment_loadout`（当前把加成累加进 `attributes`）、`:830-849` `_equipment_bonuses_by_uid`；`equipment.py:480-507` `items_attribute_bonuses`、`:510-530` `item_skill_ids`。
- 锁旧行为的测试：`tests/test_equipment_battle.py:532-705`、`tests/test_equipment_skills_batch1.py:283-374`。

**口径**：
1. 装备阶段 = 被动阶段处理器之后、阵法之前。实现：`_stage_processor("PASSIVE")` 不再派发装备槽 runtime；在被动阶段自定义处理器列表里依次挂「装备处理器」「缘分处理器」（缘分从指挥处理器列表挪过来），引擎调度器零改动。`Guide/…/ROUND_PHASES.md` 的同步由第二波做。
2. 装备处理器内：① 全体武将（战前顺序）的装备属性状态，每件装备的每个属性变化出一行属性行；② 全体武将的「获得【特技】」行，每个特技一行（含没有战前效果、战斗中才触发的特技）；③ 按战前顺序逐武将派发其装备槽的战前触发（PRE_BATTLE_SKILL 等）。
3. 属性行的 xxx 沿用现有属性变化文本；一件装备多个属性就多行。装备没有属性加成则不出属性行。
4. 发动行：装备槽来源的一次发动合并成一行（契约 C9）。战斗中触发的装备特技同样处理。简版战报要认得新句头。
5. 装备属性状态：来源标装备槽、不可驱散（`state_mutation.intrinsic_removable` 已有装备来源增益强制不可移除的规则，确认覆盖到新状态）；破坏生效时该武将的装备属性状态与装备特技一起被封印，解除后恢复。
6. 16 条静态属性特技（`equipment_skills.json` 里 `effect.kind == "attribute"` 的那 16 条：蛮力、石肤、平衡、学识、幸运、刚体、沉重、迅疾、利爪、无畏、轻盈、明朗、雄姿、倔强、嘶风、虎峙——以实际 grep 为准）各写一条引擎定义（`PASSIVE` + 战前 `PRE_BATTLE_SKILL` + `attribute` 动作），数值逐字取元数据的描述；`items_attribute_bonuses` 不再把它们算进面板。
7. `web_data._apply_equipment_loadout` 不再改写面板属性，改为把装备加成清单（装备 uid、装备名、属性、数值）传给 builder；`build_catalog` 给前端显示用的 `equipment_bonuses` 保持不变，详情页显示的属性数值不能变。
8. 无装备对战输出：除缘分相关行序外必须逐字节不变（主会话用基线核对）。有装备对局数值会变（被动战法的战前换算不再含装备加成），这是用户确认的设计。

**测试闸门**：`tests/test_equipment_phase.py` 覆盖——三句文案逐字；顺序（被动行 → 属性行 → 获得行 → 发动行 → 缘分 → 阵法 → 兵种 → 指挥）；一件装备两个特技、两件装备叠加；破坏封印 / 解除恢复；驱散无效；16 条静态特技生效；无装备时战报与行为不变。更新两个旧测试里锁「配置属性 = 面板 + 装备加成」的断言。跑 `test_equipment_forge`、`test_equipment_data`、`test_equipment_battle`、`test_equipment_skills_batch1` 到 `batch5` 确认不回归。

### P2 新武将（子代理：新武将）

**目标**：5 名武将 + 5 个自带战法入库，走元数据三件套；给张角加黄巾军标签；给袁术挂自带 `fu_ming_zi_li`。

**文件白名单**：`data/generals.json`、`data/skills.json`、`data/skill_config.json`（只追加新条目）、`data/general_config.json` 与 `data/general_data.json`（只追加 5 名新武将的条目；另允许改袁术条目的自带战法名）、`battle_arena/` 下为槊血纵横「普攻目标改选」与闭月等必须的代码（先查先例，能纯数据写就不改代码；要改引擎目录的按公共约束报告）、`tests/test_new_generals_v535.py`。

**数据（slgsim，已按「初始 + 成长 × 49 ≈ 50 级」校验；黄月英的属性抓取结果不可靠，必须自己用 curl 重抓 `data-initial / data-growth / data-level50` 三个 HTML 属性；做法见记忆与 `.agents/skills/sanzhan-skill-maker/`）**：

| uid | 名 | 阵营·星·统御 | 适性 骑/盾/弓/枪/器 | 武力 初/成 | 智力 初/成 | 统率 初/成 | 速度 初/成 | 政治 初/成 | 魅力 初/成 | 默认兵种 |
|---|---|---|---|---|---|---|---|---|---|---|
| `ma_chao` | 马超 | 蜀·5·7 | S/B/B/S/B | 97/2.65 | 44/0.76 | 93/1.75 | 78/1.17 | 26/0.30 | 82/0.60 | 骑兵 |
| `hua_tuo` | 华佗 | 汉·5·5 | C/C/C/C/C | 12/0.38 | 83/2.02 | 18/1.76 | 78/1.25 | 72/0.70 | 70/0.80 | 盾兵 |
| `xia_hou_yuan` | 夏侯渊 | 魏·5·5 | S/B/S/B/A | 91/2.36 | 68/0.84 | 90/1.28 | 75/1.33 | 61/0.21 | 80/0.35 | 弓兵 |
| `diao_chan` | 貂蝉 | 汉·5·4 | B/C/B/C/C | 26/0.45 | 81/1.97 | 20/1.89 | 77/1.32 | 65/0.80 | 94/1.32 | 弓兵 |
| `huang_yue_ying` | 黄月英 | 蜀·5·4 | C/C/C/C/S | 自抓 | 自抓 | 自抓 | 自抓 | 自抓 | 自抓 | 器械 |

- `base_attributes` = 初始值，`growth` = 成长（键：attack 武力 / intelligence 智力 / defense 统率 / speed 速度 / politics 政治 / charisma 魅力）。貂蝉、黄月英写 `gender: "FEMALE"`。`star: 5`；`collection_available` / `dynamic_available` 照 slgsim 页头的「有典藏」「动态」与否；`name_duplicate_count`、`core_general` 照同批次既有条目（徐庶 `xu_shu`，generals.json:2489-2523 是权威样例）。
- 自带战法（原文逐字）：
  - 槊血纵横（被动 100%）：「战斗中，使自己获得34点武力及54%群攻效果，自身为主将时，自身普通攻击有34%概率（受武力影响）选择敌方统率最低武将」。群攻走 cleave（象兵 `skills.json:8837-8847`）；「34%（受武力影响）」按 v5.11 校准；普攻目标改选先查万军取将 `wan_jun_qu_jiang`（:4378）等先例。
  - 青囊（指挥 100%）：「战斗前4回合，使我军群体（2人）获得40统率（受智力影响）及急救效果，每次受到伤害时有50%几率回复一定兵力（治疗率96%，受智力影响）」。先例：鱼鳞阵 `yu_lin_zhen`（:4671，first_aid）、处兹不惑（群体 2 人）。
  - 将行其疾（突击 60%）：「普通攻击之后，对随机敌军单体发动一次兵刃攻击（伤害率158%）；若命中敌军主将，则使其进入计穷状态，持续2回合」。先例：速乘其利 / 暴戾无仁 / 百骑劫营 / 勇冠三军。
  - 闭月（主动 75%）：「选择一名敌军为自身分担25%（受智力影响）伤害，且当目标为敌军武力最高时进入混乱状态，若为敌军智力最高时进入计穷状态，否则造成虚弱及禁疗状态，持续1回合」。目标 = 随机敌军单体；分担走 damage_share（肉身铁壁 `rou_shen_tie_bi` :7865）。
  - 工神（指挥 100%）：「战斗前3回合，使我军全体获得先攻状态，我军主将造成伤害提升30%，我军副将造成伤害提升15%；第四回合开始，我军全体造成伤害降低15%，持续2回合」」。
- 元数据三件套（缺一不可，都有测试锁定）：① `generals.json` 条目；② `general_config.json` 条目（description / source=`sanzhan_table` / source_title / origin / inherent_skill_name）；③ `general_data.json` 默认条目——先跑 `tools/split_general_config.py`，它只落 `"uid": {}` 占位，必须手动补全 level 50 / advancement 0 / allocated zeros / troop_type / troops 10000（照 `zhou_tai`），否则 `test_data_files` KeyError troops；`test_split_tool_idempotent` 要求落盘格式与 `write_general_configs` 输出一致。
- `skill_config.json` 标签白名单：effect ⊆ {伤害, 控制, 增益, 减益}（治疗归 buff）；target ⊆ {自身, 友军, 敌军}；scope ⊆ {单体, 群体, 全体}。
- 张角条目加 `"yellow_turban": true`（仙人标签 `immortal` 维持现状，报告里列出库里哪些武将带 `immortal: true`）；袁术条目 `inherent_skill` 改为 `fu_ming_zi_li`，`general_config.json` 里袁术的 inherent_skill_name 同步为「符命自立」（战法定义本体由 P7 写，测试时若 P7 尚未落盘可临时内联桩）。
- 传承战法不做（万箭齐发、倾国倾城）；既有条目一律不动（所向披靡 35% 不改）。
- 计数锚点（供第二波改文档）：主库武将 +5、三战战法 +5（P7 再 +1）。`validate_skills.py --counts` 会因文档未同步而报计数，属预期，报告里写明新计数即可。

**测试闸门**：`tests/test_new_generals_v535.py`——五将可查可战；五个战法逐条效果断言（槊血纵横武力 +34 与 cleave 54%、主将普攻改选；青囊 4 回合 2 人统率与急救；将行其疾普攻后追击与命中主将计穷；闭月三分支；工神前 3 回合增益与第 4 回合降伤）。跑 `test_data_files`、`test_general_config_split`。

### P3 触发器层（子代理：触发器层）

**特技**：千钧、天机、号令、玄妙、修身、回元、龙骧、守心、奸雄、荆棘。

**文件白名单**：`battle_arena/skill_trigger_system.py`（除 `_publish_activation_note` 一带外的区域；P1 只动那一带）、`battle_arena/action_specs.py`、`battle_arena/config.py`（条件 / 状态键解析处定点）、`battle_arena/state_uses.py`、`battle_arena/active_skills.py`（仅计数条件需要的定点改动）、引擎里为「到本人行动结束到期」与「规避成功事件」必须改的点、`data/equipment_skill_defs_batch7.json`、`tests/test_equipment_skills_batch7.py`。

**调研落点**：触发器概率加成状态在 `skill_trigger_system.py:178-249` 的判定处加；规避成功事件（`DAMAGE_PREVENTED` 带 `reason_state_id`，目前没有独立的 EVADED 事件）；回合级主动施放计数在 `active_skills.py:952-963`；累计伤害账本在 `state_uses.py:48`；触发器事件改写在 `skill_trigger_system.py:153-158`（注册区，号令把高橹连营的 `ACTION_START_SKILLS` 触发改成 `ROUND_START`）；奸雄需要 `StateLifetimeDomain` 加「持有者行动结束」锚点（引擎 vendored，报告里登记）。

**口径**（§5 有表）：千钧 / 天机 = 自带槽战法内触发器概率 +5 / +4 个百分点（状态只作用于持有者自己的自带槽）；号令；玄妙（EVADED 后 60% 治疗我军单体，治疗率 50%，不取属性）；修身；回元；龙骧（纯数据：`DAMAGE_RECEIVED` + `subject_position / subject_side / actor_side` + `max_fires: 1`，`BEFORE_DAMAGE_DEALT` + `stack_holder: TRIGGER_TARGET`）；守心（纯数据：`SELF_ACTION_START` + `source_has_control_state` + `HIGHEST_ATTRIBUTE` 缩放）；奸雄正规实现；荆棘 = 受普通攻击后对攻击者造成「本次所受伤害 × 5%」的伤害（数值取自事件，不要在定义里写死）。

**测试闸门**：`tests/test_equipment_skills_batch7.py` 每条特技至少一个效果断言；触发器类（千钧 / 天机 / 号令）用内联桩自带战法验证「只影响自带槽、百分点加法」。跑既有 `test_equipment_skills_batch2` / `batch5`（触发类先例）确认不回归。

### P4 伤害与治疗（子代理：伤害治疗）

**内容**：回复规则（代码）+ 祝福、锋啸、荣光、扶危、劈风 + 奇谋伤害提高通道。

**文件白名单**：`battle_arena/config.py`（`_parse_recovery_spec` :3140-3203 与 `_SCALING_ATTRIBUTE_ALIASES` :188）、`battle_arena/action_executor.py`（**只动** recovery 动作通道 :2329-2337 一处）、`battle_arena/damage_rules.py`、`battle_arena/activation_rules.py`、`battle_arena/custom_skills.py`、`battle_arena/recovery_system.py` 或引擎里施疗侧加成 / 奇谋伤害必须改的点、`data/equipment_skill_defs_batch8.json`、`tests/test_equipment_skills_batch8.py`、`tests/test_recovery_no_attribute.py`。

**口径**：
1. 回复规则（契约 C8）：`_parse_recovery_spec` 不再因写了 `heal_coefficient` 而强制 `attribute`；省略 / `null` / `"NONE"` → `attribute_name = None`；`action_executor.py:2330` 去掉 `or "INTELLIGENCE"` 兜底，属性项取 0。状态通道（first_aid / recuperation）的 `attribute` 本就可省，确认 `None` 一路透传为 0。`jin_nang.py:38` 与 `skill_trigger_system.py:1768` 的缺省值不动（现有数据都显式写了）。
2. 数据的 6 处修正**不在本包做**（第二波统一改），本包只交代码 + 内联测试。
3. 祝福 = 受普通攻击伤害减 10 点（来源过滤 FLAT_REDUCTION，`damage_rules.py:459-489`）；锋啸 = 我军全体持续状态伤害 ×0.97（CONTINUOUS，`damage_rules.py:196`）；荣光 = 每次谋略伤害 4% 免疫（PROBABILISTIC_PREVENTION，与规避同待遇：必中 / 洞察压制规避时不生效）；扶危 = 自己造成的恢复 ×1.06（`recovery_system.py:346-371`）；劈风 = 准备战法发动率 +3 个百分点（`activation_rules.py:94-103` 的 `prepared_only`）。
4. 奇谋伤害提高通道（契约 C4）：状态 `arena_strategem_damage_up`，`rate` 相对加成，乘在奇谋会心伤害倍率上。

**测试闸门**：`tests/test_recovery_no_attribute.py`（省略 / null / NONE 三种写法；回复量 = CEIL(兵力回复 × 回复系数)；显式写属性时行为不变）；`tests/test_equipment_skills_batch8.py` 每条效果断言 + 奇谋通道断言。跑既有回复相关测试（`test_st_bai_zhan_wu_qie`、`test_st_lei_shi_ying_ji`、急救类）确认不回归。

### P5 动作执行层（子代理：动作执行层）

**特技**：冲阵、踩踏、奇算、乔装、行雨、济世、机巧、奇门、长虑。

**文件白名单**：`battle_arena/action_executor.py`（**不动** recovery 通道那一处）、`battle_arena/jin_nang.py`、`battle_arena/config.py`（动作 / 修饰键解析处定点）、`battle_arena/state_chance.py`、引擎里直接扣兵必须改的点（`TroopSystem.apply_direct_loss` 已有，应不必改）、`data/equipment_skill_defs_batch9.json`、`tests/test_equipment_skills_batch9.py`。

**调研落点**：直接扣兵动作 `lose_troops`（引擎 `TroopSystem.apply_direct_loss` 已有，象兵在用）；效果判定概率 `action_executor.py:1615-1634` + `state_chance.py`；控制施加概率 `action_executor.py:982-1006`（遇袭 `ambush` 状态已存在）；参数修饰（持续回合增量、目标 / 目标数量改写、规避概率增量、回复比例增量）落在状态施加处。

**口径**（§5 有表）：
- 冲阵 = 首次造成伤害后，目标直接损失「速度原始值 × 280%」兵力（不算伤害：不走伤害公式、不触发受击效果、最低扣到 0）；踩踏 = 普通攻击之后，目标（继承普攻目标）直接损失「速度 × 35%」。
- 奇算 = 自带槽战法发动率 +3 个百分点 + 效果判定成功概率 +3 个百分点；乔装 = 自带槽战法控制判定概率 +6 个百分点，另加「第 2 回合随机 1–2 名敌军进入遇袭」。
- 行雨 = 兴云布雨施加的水攻，每次施加时独立掷 +1 / +2 回合（各 50%）。
- 济世 = 战前判一次 20%，该场青囊（`qing_nang`）的「我军群体（2 人）」改为我军全体。
- 机巧 = 工神（`gong_shen`）第 4 回合的降伤改为随机 1 名我军。
- 奇门 = 金丹秘术给带 `immortal` 标签的我军规避时，规避率 +10 个百分点（标签查询见契约 C3）。
- 长虑 = `arena_strategem_damage_up` rate 0.10（P4 提供）+ 自身攻心回复比例相对 ×1.30。
- 「自带槽」= `SkillSlot.INHERENT` 及其多选一的等价槽，先 grep 确认枚举名。

**测试闸门**：`tests/test_equipment_skills_batch9.py` 每条效果断言；依赖别包产物的（青囊 / 工神 / 奇谋通道 / 标签函数）用内联桩或 monkeypatch，不等进度；P4 的通道没就绪时长虑的奇谋断言可延后并在报告里注明。跑既有 `test_equipment_skills_batch2`（联动先例）确认不回归。

### P6 反击与属性（子代理：反击属性）

**特技**：灼裂、道纲、枭姬、集智；另交标签查询函数。

**文件白名单**：引擎反击参数通道（`sgs_v2/battle_core/counter_system.py`、`stage9_state_params.py`）、`battle_arena/custom_skills.py`（反击状态参数 :662-690 一带）、`battle_arena/scaling.py`、`battle_arena/builder.py`（**只动**武将标签 metadata 集合那一带，约 :1006-1018，P1 在改 `ArenaBattle.run`）、`battle_arena/unit_labels.py`（新建）、`battle_arena/config.py`（缩放因子 / 属性动作键定点）、`battle_arena/action_executor.py`（仅枭姬的属性换算需要时定点改）、`data/equipment_skill_defs_batch10.json`、`tests/test_equipment_skills_batch10.py`。

**口径**：
- 灼裂 = 战斗首回合自己获得反击，伤害率 125%，最多生效 2 次（反击状态补「伤害率 / 次数」通道：`rate` → `damage_rate` + 次数）。
- 道纲 = 我军中带 `yellow_turban` 或 `immortal` 标签者（含张角自己）统率 + 张角智力原始值 × 6%（战前，实时智力）。
- 枭姬 = 战前随机取 10%–50%，魅力的该比例加到统率与速度（魅力本身不扣）。
- 集智 = 第 5 回合智力 +10，「受已损失兵力影响」= 已损失兵力占最大兵力 100% 时翻倍（`scaling.py` 加 TROOPS_LOST 缩放因子）。
- 标签：`builder.py` metadata 集合照 `BARBARIANS_KEY` / `FEMALE_GENERALS_KEY` 的模板加 `YELLOW_TURBAN_KEY = "yellow_turban"` 与 `IMMORTALS_KEY = "immortal"`；`unit_labels.py::unit_has_label(context, unit_id, label)`（契约 C3）。

**测试闸门**：`tests/test_equipment_skills_batch10.py` 每条效果断言 + 标签函数断言（张角带标签、不带标签的武将为 False）。

### P7 玉玺（子代理：玉玺）

**内容**：袁术自带被动「符命自立」`fu_ming_zi_li`（含玉玺机制）+ 望族。

**文件白名单**：`data/skills.json`、`data/skill_config.json`（只追加 `fu_ming_zi_li`）、`battle_arena/config.py`（需要的键定点）、引擎里会心 / 奇谋几率与逐回合衰减必须改的点、`data/equipment_skill_defs_batch11.json`、`tests/test_fu_ming_zi_li.py`、`tests/test_equipment_skills_batch11.py`。袁术条目挂自带由 P2 做（契约 C2）。

**原文（slgsim）**：符命自立（被动 100%）：「战斗前2回合中任一回合，自身获得玉玺，提高100%会心几率及奇谋几率，每回合逐渐降低，直至战斗第8回合降至0」「自身为主将时，提高主动战法发动几率（25%，准备战法为35%），同样会逐渐降低」。望族：「袁氏家谱专属，袁术装备时，首回合获得玉玺的概率提升至65%」。

**口径**：
- 玉玺获取：第 1 回合 50% 获得，否则第 2 回合必得；望族把第 1 回合的概率改为 65%。
- 玉玺效果：会心几率与奇谋几率各 +100 个百分点起，逐回合等差衰减到第 8 回合归 0（第 1 回合获得：每回合 −100/7；第 2 回合获得：每回合 −100/6）。自身为主将时主动战法发动率 +25 个百分点（准备战法 +35），同法衰减。
- 先查引擎现有的会心 / 奇谋几率判定点（记忆：伤害流程里「可会心 / 奇谋」已存在）与发动率判定点，把衰减值接进去；没有「逐回合衰减」的通用件就做一个最小的（状态带「获得回合」，每回合开始重算数值）。

**测试闸门**：`tests/test_fu_ming_zi_li.py`（两回合内必得；第 1 回合会心 / 奇谋几率与第 8 回合归 0 的数值曲线；主将发动率衰减）；`tests/test_equipment_skills_batch11.py`（望族把首回合概率改成 65%）。

### 第二波（1 个子代理，第一波全过之后启动）

1. 回复规则 6 处数据修正：`data/skills.json` 的 `st_bai_zhan_wu_qie`、`st_lei_shi_ying_ji`、`cao_quan_yu_heng`、梦·仁德载世 `meng_ren_de_zai_shi` 第一段（第二段不动）；`data/equipment_skill_defs_batch5.json` 的 `eq_yao_qi`、`eq_jia_ren`。两个 ST 测试的说明文字同步。
2. `data/equipment_skills.json` 翻转本版实装的 29 + 16 条（`effect.kind` 改 `"skill"`、`implemented: true`），只剩「好学」未实装。
3. 在现有工作簿上就地重导 `Guide/装备/装备清单.xlsx` 与 `特技列表.xlsx`（工具链见记忆 `xlsx-toolchain-zcode-python`、版式见 `equipment-list-and-skill-list-xlsx`）。
4. 文档同步：README ×2（武将 / 战法计数）、`data/README.md`、维护注意事项、项目阅读指南（附录版本行）、CUSTOM_SKILLS 双镜像（本版全部新写法）、ROUND_PHASES 双镜像（被动 → 装备特技 → 缘分 → 阵法 → 兵种 → 指挥）、暂未实现机制第五节（只剩好学 + 玉玺等新机制说明）、VENDORED_ENGINE_NOTICE（登记第一波全部引擎改动）、手机端说明里的计数、AI 协作日志、更新说明。
5. 重生成 parity 金样（`unified_parity_golden.json`）。

## 5. 特技口径表（29 条，主会话默认口径，用户批准计划时未提异议）

| 特技 | id | 原文要点 | 口径 | 包 |
|---|---|---|---|---|
| 祝福 | `eq_zhu_fu` | 受到普通攻击时，减少10点伤害 | 普通攻击来源伤害减 10 点 | P4 |
| 荆棘 | `eq_jing_ji` | 受到普通攻击时，反弹5%伤害 | 反弹本次所受伤害的 5% | P3 |
| 锋啸 | `eq_feng_xiao` | 我军全体受到持续性状态伤害降低3% | 持续状态伤害 ×0.97 | P4 |
| 劈风 | `eq_pi_feng` | 准备战法发动率提升3% | 准备战法 +3 个百分点 | P4 |
| 修身 | `eq_xiu_shen` | 回合结束时未发动过主动战法 → 发动率提升3%，持续1回合 | 下回合主动发动率 +3 个百分点 | P3 |
| 回元 | `eq_hui_yuan` | 每累计受到最大可携带兵力25%的伤害后治疗自身（50%，受智力影响） | 累计账本，每满 25% 治疗一次 | P3 |
| 守心 | `eq_shou_xin` | 行动时处于控制状态 → 受到伤害降低4%（受最高属性影响），持续1回合 | 纯数据 | P3 |
| 集智 | `eq_ji_zhi` | 第5回合提升10点智力（受已损失兵力影响） | 已损失 100% 时翻倍 | P6 |
| 枭姬 | `eq_xiao_ji` | 魅力属性的10%-50%转为统率和速度 | 战前随机幅度，魅力不扣 | P6 |
| 玄妙 | `eq_xuan_miao` | 规避成功后 60% 治疗我军单体（治疗率50%） | 不取属性 | P3 |
| 荣光 | `eq_rong_guang` | 受到谋略伤害时 4% 几率免疫 | 与规避同待遇 | P4 |
| 扶危 | `eq_fu_wei` | 自身造成的恢复效果提升6% | ×1.06 | P4 |
| 冲阵 | `eq_chong_zhen` | 首次造成伤害时使目标损失兵力（速度的280%） | 直接扣兵，不算伤害 | P5 |
| 踩踏 | `eq_cai_ta` | 普通攻击之后使目标损失兵力（速度的35%） | 同上，继承普攻目标 | P5 |
| 龙骧 | `eq_long_xiang` | 标记首次对我军主将造成伤害的目标，对其伤害提高10% | 纯数据 | P3 |
| 奸雄 | `eq_jian_xiong` | 首回合我军群体（2-3人）行动前获得洞察，行动后消失 | 正规实现 | P3 |
| 灼裂 | `eq_zhuo_lie` | 首回合自己获得反击（伤害率125%），最多生效2次 | 反击通道 | P6 |
| 千钧 | `eq_qian_jun` | 孙权：自带战法触发概率提升5% | 自带槽触发器 +5 个百分点 | P3 |
| 天机 | `eq_tian_ji` | 诸葛亮：自带战法的触发几率增加4% | 自带槽触发器 +4 个百分点 | P3 |
| 奇算 | `eq_qi_suan` | 法正：自带战法发动率及效果判定成功概率提升3% | 两项各 +3 个百分点 | P5 |
| 乔装 | `eq_qiao_zhuang` | 吕蒙：自带战法造成控制的概率提高6%，第 2 回合敌军群体（1-2人）遇袭 | +6 个百分点 + 遇袭 | P5 |
| 长虑 | `eq_chang_lu` | 司马懿：提高10%奇谋伤害，攻心效果提高30% | ×1.10；攻心比例相对 ×1.30 | P5 |
| 行雨 | `eq_xing_yu` | 于吉：兴云布雨的水攻持续回合增加1-2回合 | 每次施加各掷 +1 / +2 | P5 |
| 济世 | `eq_ji_shi` | 华佗：自带战法施加目标数量20%概率变为我军全体 | 战前判一次 | P5 |
| 机巧 | `eq_ji_qiao` | 黄月英：自带战法伤害降低效果改为我军单体 | 随机 1 名我军 | P5 |
| 奇门 | `eq_qi_men` | 左慈：我方仙人获得金丹秘术的规避时额外获得10%规避 | 规避率 +10 个百分点 | P5 |
| 号令 | `eq_hao_ling` | SP袁绍：箭楼发射时机改为回合开始时 | 触发事件改写 | P3 |
| 道纲 | `eq_dao_gang` | 张角：我方黄巾军和仙人统率增加自身智力的6% | 标签 + 属性 | P6 |
| 望族 | `eq_wang_zu` | 袁术：首回合获得玉玺的概率提升至65% | 见 P7 | P7 |

## 8. 第一波新增写法 / 引擎改动 / 计数汇总（供第二波文档同步）

### 8.1 元数据翻转清单（`data/equipment_skills.json`：`effect.kind` → `"skill"`、`implemented` → `true`；静态 16 条保留 `effect.bonus`）

- P1 静态属性 16：`eq_man_li` 蛮力、`eq_shi_fu` 石肤、`eq_you_ying` 幽影、`eq_fu_zhou` 符咒、`eq_ping_heng` 平衡、`eq_chen_zhong` 沉重、`eq_xun_ji` 迅疾、`eq_xue_shi` 学识、`eq_xing_yun` 幸运、`eq_li_zhua` 利爪、`eq_wu_wei` 无畏、`eq_qing_ying` 轻盈、`eq_ming_lang` 明朗、`eq_xiong_zi` 雄姿、`eq_jue_jiang` 倔强、`eq_si_feng` 嘶风（`implemented` 已是 true，只改 `kind`）
- P3 10：`eq_qian_jun`、`eq_tian_ji`、`eq_hao_ling`、`eq_xuan_miao`、`eq_xiu_shen`、`eq_hui_yuan`、`eq_long_xiang`、`eq_shou_xin`、`eq_jian_xiong`、`eq_jing_ji`
- P4 5：`eq_zhu_fu`、`eq_feng_xiao`、`eq_rong_guang`、`eq_fu_wei`、`eq_pi_feng`
- P5 9：`eq_chong_zhen`、`eq_cai_ta`、`eq_qi_suan`、`eq_qiao_zhuang`、`eq_xing_yu`、`eq_ji_shi`、`eq_ji_qiao`、`eq_qi_men`、`eq_chang_lu`
- P6 4：`eq_zhuo_lie`、`eq_dao_gang`、`eq_xiao_ji`、`eq_ji_zhi`
- P7 1：`eq_wang_zu`

合计 45 条；翻转后已实装 77 → **106 / 107**，只剩「好学」（战斗外）。`test_equipment_forge.py::test_implemented_77` 需改为 106。

### 8.2 计数（供 README / data/README / 阅读指南 / validate --counts）

- 主库武将 73 → **78**（+5）；文档口径「117 名」→ 122（主库 78 + 测试库 44）。
- 战法：主库 168 → **174**（P2 +5、P7 +1）；三战分组 129 → **135**；`skill_config` 168 → 174；`special_states` 11 → 12（玉玺 `yu_xi`）。测试库 39 不变。
- 用例数：以第二波全量实测为准（P2 报告时 README「用例数」锚点早已过期：写 1972、v5.34 实为 2316）。

### 8.3 新增写法（CUSTOM_SKILLS 双镜像用）

**P1 装备阶段**
- general 条目新键 `equipment_loadout`（仅 web_data 写入，手写配置可省略）：`[{"item_id", "item_name", "attributes": {非零白值}, "skills": [特技 id]}]`。
- 战前顺序：被动触发器 → 装备阶段（全体属性行 → 全体获得行 → 装备特技战前发动）→ 缘分 → 阵法 → 兵种 → 指挥。被动阶段排序用白值速度（装备属性尚未施加），其后各阶段取实时速度。
- 战报句式：`X 因为 装备名 的作用，武力 +10（240.0 → 250.0）` / `X 获得 装备名 的【特技】` / `X 发动特技【特技】，效果1；效果2`（一次发动一行；作用于自己省略名字）。
- 破坏可封印装备属性状态（`resolve_source_provider_keys` 认 `equipment:` 前缀）。
- `items_attribute_bonuses`（详情页显示）：`implemented` 且 `effect` 带 `bonus` 就计入，不再看 `kind`。
- 行为变化：装备白值不再被兵种适性 / 仙人 ×1.3 缩放；装备特技的免疫类效果拦不住被动阶段的战前控制（无惧用例期望随之改变）。
- 政治与魅力：第二轮返工后定稿（状态照常建 + 读取 = 基值 + 生效中状态合计）。

**P2 新武将**
- 状态新键 `target_position`（如 `"COMMANDER"`，命中位置才施加）；`share_sharer_target`（仅 damage_share，分担者目标模式，闭月用 `"TRIGGER_TARGET"`）；分支条件 `target_is_highest_attribute`（`ATTACK` / `INTELLIGENCE` 等，并列也算）；`redirect_normal_attack` 现接受任意合法目标模式（槊血纵横用 `SINGLE_LOWEST_DEFENSE_ENEMY`）。
- 武将条目：`immortal`（仙人）华佗、`yellow_turban`（黄巾军）张角。
- 持续时间：战前施加 duration N = 生效 N 回合（到期在持有者第 N+1 回合行动开始时结算）。

**P3 触发器层**
- 触发事件 `EVADED`（规避成功；引擎 `DAMAGE_PREVENTED` 且 `reason_state_id == "evasion"`）。
- 触发器条件 `counterpart_has_state`（事件另一方持状态）、`active_casts_this_round_max`（本回合主动施放次数上限）。
- 状态新键 `expires_action_end: true`（到持有者本人行动结束到期；与 duration / expires_round / expires_phase 互斥）。
- 程序化注册的特殊状态：`arena_inherent_trigger_up`（自带槽触发概率百分点加法）、`arena_hao_ling`（号令标记）、`eq_long_xiang_mark`、`eq_hui_yuan`、`arena_jing_ji`。
- 守心的「受最高属性影响」沿用傲睨王侯的占位校准（a=322 / b=583 / c=1），待用户调参。

**P4 伤害与治疗**
- `recovery` 的 `attribute` 可省略 / `null` / `"NONE"`（影响属性值 = 0）。
- 状态：`arena_flat_reduction`（`amount` 点数，祝福）；`requirement: "continuous"`（仅 arena_incoming_up/down，锋啸）；`arena_strategy_immunity`（`effect_chance`，荣光）；`runtime_source_recovery_bonus`（`rate`，施疗侧，扶危）；`prepared_only`（仅 arena_activation_up，须与 `skill_type: ACTIVE` 同用，劈风）；`arena_strategem_damage_up`（`rate`，奇谋伤害相对加成）。

**P5 动作执行层**
- 动作 `lose_troops`：`{"type":"lose_troops","target":"TRIGGER_TARGET","coefficient":2.8,"attribute":"SPEED"}` = 目标损失 `ceil(coefficient × 执行者实时属性)` 兵力（非伤害通道，不触发受击效果）；`chance` 支持 chance_scaling / cap / floor，经 `unit_chance` 求值。
- 动作 `register_state_modifier`（过滤键 `state_ids` / `source_skill_ids` / `skill_slot` / `target_label` + 恰好一个操作键 `duration_add {min,max}` / `target_all_team` / `target_random_team N` / `effect_chance_add` / `apply_chance_add`（仅控制状态）/ `rate_multiply`）。**只对登记之后的施加生效**（被动阶段已施加的状态吃不到修饰）。

**P6 反击与属性**
- counterattack 状态新键：`rate` = 反击伤害率（可 >1）、`max_triggers` = 最多生效次数（仅 counterattack）。
- 动作 `labeled_attribute`：对施加者所在队伍中带任一标签的单位施加属性增减（`labels` ⊆ {`yellow_turban`, `immortal`}）。
- 缩放取值 `TROOPS_LOST`（已损失兵力比例，a=b=1 时满损翻倍）、`RANDOM_RATIO`（战前随机 10%–50%，每场一次掷点）。
- 标签查询 `battle_arena/unit_labels.py::unit_has_label(context, unit_id, "yellow_turban" | "immortal")`。

**P7 玉玺**
- 战法 / 特技顶层 `trigger_chance_overrides: [{"skill_id","trigger_index","chance"}]`：装备者本单位对目标战法某触发器的概率做绝对值替换（望族用）。
- `arena_activation_up` 新键 `prepared_rate`（准备战法另一档幅度）；`round_decay` 扩展到 `critical` / `strategy_critical` / `arena_activation_up`（生效值 = 幅度 × max(0, 1 − round_decay × 经过回合数)）。
- 新特殊状态 `yu_xi`（玉玺标记）。

### 8.4 引擎（`battle_arena/sgs_v2/battle_core/`）改动登记（VENDORED_ENGINE_NOTICE）

- P1：`intimidation_seal_support.py::resolve_source_provider_keys` 认 `equipment:` 前缀来源。（第二轮返工如有追加以其报告为准）
- P3：`state_lifetime.py`（`StateLifetimeDomain.HOLDER_ACTION_END` + `holder_action_end()`）；`state_lifecycle_system.py`（`apply` 新 kwarg `expires_action_end`、`settle_holder_action_end`）；`engine.py`（`UNIT_ACTION_END` 段结算）；`effects.py`（`ApplyStateEffect.expires_action_end`）；`effect_executor.py`（透传）；**`damage_system.py`：BEFORE_DAMAGE 事件派发前移到规则收集之前**（「造成 / 受到伤害前」触发器施加的状态现在参与当次伤害；此前只能影响下一次）。
- P4：`stage11_state_params.py`（两个常量）；`stage11_state_runtime.py::resolve_hit`（新参 `damage_type`，谋略伤害的 `arena_strategy_immunity` 掷点）与 `resolve_critical`（奇谋分支乘 `arena_strategem_damage_up`）；`damage_system.py`（调用点传 `damage_type`）；`received_recovery_modifier.py`（施疗侧 `runtime_source_recovery_bonus`）；`state_modifiers.py`（注册 + 冲突规则）。
- P6：`stage9_state_params.py`（`CounterStateParams.max_triggers`）；`counter_system.py`（`_consume_trigger`，反击实际造成伤害后扣减、扣尽移除）；`stage11_application_policy.py`（`_MUTABLE` 加 COUNTERATTACK）。
- P7：`stage11_state_params.py`（`CriticalStateParams.round_decay`）；`stage11_state_runtime.py::resolve_critical`（逐实例按获得回合衰减）。
- P2：零改动。P5：零改动。

### 8.5 其它第二波待办

- web_data 武将装配补 `"yellow_turban": coerce_bool(general.get("yellow_turban"), False)`（P6 发现；集成后加测试）。
- 袁术 `generals.json` 条目 `inherent_skill: "fu_ming_zi_li"`（`general_config.json` 本地文件里 `inherent_skill_name` 已是「符命自立」）。
- 真实持有者集成测试：济世 / 机巧 / 行雨 / 奇门 / 号令 / 千钧 / 天机 / 长虑 / 道纲 / 龙骧 / 奸雄 / 乔装 / 锋啸 / 望族 / 奇袭 / 佳人 用真实定义各跑一遍。
- 已知引擎时序（不在本版改）：状态到期在持有者本人行动开始时结算，「前 N 回合」的状态在第 N+1 回合持有者行动前仍短暂在场。
- 直接回复动作不乘进阶系数（本版不改）。

## 6. 主会话验证

- **回归口径更新（2026-12-26 集成中发现）**：v5.33 基线脚本的 2 组「真实阵容」用例是「取武将库目录前 12 名」组成的（`picked[:6]` / `picked[6:12]`），P2 新增 5 名武将后目录变长、选取顺延，第二队里换进了新的官方貂蝉，胜负随之改变——是**输入变了**而非引擎回归（更正：最初误记为「同名示例队貂蝉被抢解析」，经核对库里除官方貂蝉外只有 SP貂蝉，没有重名条目）。这两组不再作回归基准。改用：① 同一脚本的 3 组内联用例；② `%TEMP%\zcode-v535\samples_regress.py`（用户 `samples/` 下全部 36 份配置 × 3 个种子，其中 17 份是改前就无法运行的本地文件，前后异常一致）。P2–P7 合入后：3 组内联逐字节一致，样例 36 / 36 一致。
- 逐提交二分脚本：`%TEMP%\zcode-v535\bisect_integrate.py`（在集成分支各合并提交上重跑基线）。
- 改前基线：`C:\Users\Administrator\AppData\Local\Temp\zcode-v535\before_tree`（改前代码树副本，无 `equipment_data.json`），输出在 `…\zcode-v535\before`（5 组：3 内联 + 2 真实阵容）。改后用同一脚本跑改后树，差异只允许出现在缘分相关行序。
- 用户数据 md5 在 `…\zcode-v535\md5_before.txt`；`general_config.json` / `general_data.json` 的改前副本在 `…\zcode-v535\backup\`（P2 会追加 5 名武将，收尾时做 diff 确认只有追加）。
- 全量：`cd battle_arena && .venv/Scripts/python.exe -X utf8 -m unittest discover -s tests`，基线 `Ran 2316 tests OK (skipped=2)`。
- 内置浏览器实测清单：装备阶段三句文案与顺序；破坏封印装备属性；五个新武将可选可战、佳人 / 奇袭生效；百战无怯回复量 = CEIL(兵力回复 × 2.0)。

## 7. 执行记录（主会话追加）

- 2026-12-26 计划获批；改前基线树与 md5 已留；第一波 7 个子代理派出。
- 派出前调整：
  - 7 包不共用主树，各在独立 git 工作树里做（见 §2），主会话最后逐分支合并；已验证工作树里导入的是副本代码。
  - 袁术挂自带战法改由第二波做（符命自立在 P7 的工作树里写，合并前 P2 的树里没有这个战法）。
  - 基线用例实为 5 组（3 内联 + 2 真实阵容），改前输出在 `%TEMP%\zcode-v535\before`。
  - P1 的自查：复制自己的工作树、删掉 `equipment_data.json` 后跑 `baseline_runner_v534.py`，与 before 逐文件比对并归因。
  - P5 的长虑引用 P4 的 `arena_strategem_damage_up`、P5 的奇门依赖 P6 的 `unit_labels.py`：各自用内联桩 / skipUnless 守卫，合并后由主会话复验。
- 集成分支 `v535/integrate`（工作树 `.zcode/worktrees/integrate`）逐包合并记录：
  - P6 `a0aecea` → 合并 `bbc597e`。越界认可：`sgs_v2/battle_core/stage11_application_policy.py` 的 `_MUTABLE` 加 COUNTERATTACK（反击次数扣减的授权闸门，不加则灼裂第二次反击崩溃）。
  - P7 `6857bce` → 合并 `b3fa563`（无冲突）。
  - P4 `61bf219` → 合并 `0fbf718`；冲突 4 处（`activation_rules.py` 参数类字段、`config.py` 状态键解析 ×2、`custom_skills.py` 参数构造）均为「两边都留」。
  - P5 `ae97d3c` → 第一次返工 `406a5b3`（扣兵改读实时属性）→ 合并 `c995f7f`（冲突 1 处：`action_executor.py` 导入块）；第二次返工 `aaa476b`（lose_troops 概率走 `unit_chance` 统一入口，补 chance_scaling/cap/floor）→ 合并无冲突。
  - P2 `233ba50` → 合并（冲突 1 处：`config.py` 的 `_STATE_SPEC_KEYS`）；返工 `8e1a705`（青囊两段改 4、工神先攻改 3、测试改以到期事件锁定）→ 合并无冲突，探针复核到期行落到第 5 回合。
  - P3 `936a7d6` + `7843a6d` → 合并 `2eff647`（冲突 1 处：`config.py` `_parse_recovery_spec`，P3 与 P4 实现同一契约 C8，取 P4 的版本）。引擎改动 6 处（state_lifetime / state_lifecycle_system / engine / effects / effect_executor / damage_system），其中 **`damage_system.py` 把 BEFORE_DAMAGE 事件派发前移到规则收集之前**（否则龙骧的 +10% 只能影响下一次伤害）——超授权范围，主会话裁定接受：伤害流程既有测试（v512 / v514 / 护卫重定向 / 伤害公式）与全量均无回归；需在最终报告里作为行为变化告知用户，并写进 VENDORED 登记与 CUSTOM_SKILLS。
  - P1 `d10c439` → 第一次返工 `91327b1`（政治 / 魅力直写快照表——**否决**：灵机一动的魅力加成有 `duration [2,3]` 且可叠加，直写会永不到期并无限累加）→ 第二次返工 `9e93471`（政治 / 魅力照常建状态、读取 = 基值 + 生效中状态合计；引擎 `unit.py` 的 `UnitRuntime` 加 `charisma` / `politics` 两个可选字段）→ 合并 `2fc7aac`（无冲突）。
  - 守门测试 `tests/test_action_field_consumption.py` 由主会话登记新字段消费点（`max_triggers`、`prepared_rate`、`prepared_only`、`amount`、`share_sharer_id`、`expires_action_end`、`LabelAttributeSpec`），已随 `2658d18` 提交（同批：冲阵零速度用例适配装备获得行）；`report_simple._attr_label` 补魅力 / 政治标签（集成时发现简版战报漏出原始键名 charisma）另有一次提交 + `tests/test_report_simple_labels.py`。
- 合并后复验（七包齐全）：全量 `Ran 2552 tests`，失败 5 = 元数据未翻转 2 + parity 金样待重生成 2 + 冲阵用例句式 1（已修）。样例回归（36 份 × 3 种子）：**数值结果全部一致**；战报差异只有两类——缘分行按新顺序前移（3 局）、灵机一动的魅力加成现在带数值（其余）。
- 返工记录：
  - P5：① 冲阵 / 踩踏用「速度原始值」→ 改实时属性（项目「按属性换算一律实时属性」口径，且装备阶段先施加坐骑属性状态）；② `_execute_lose_troops` 裸掷骰命中 `NoBareChanceRollsTest` 守卫 → 改走统一概率入口。
  - P2：报告称「战前施加的状态 duration N 生效 N+1 回合」并据此把青囊写 3、工神先攻写 2。主会话用真实武将库实测（seed 7）：到期行出现在第 4 / 第 3 回合的「回合开始」阶段，实际只覆盖前 3 / 前 2 回合——**战前 duration N = 生效 N 回合，各族一致**。打回：青囊两段改 4、先攻改 3、测试改以到期行为准；另核对青囊缩放算式（关羽恰好 +40）与闭月分担持续时间。
  - P1：① 学识 / 幸运（政治 / 魅力）走引擎定义后没有实时读取方 → 第一次返工改成直写快照表（否决，见 §7 合并记录）→ 第二次返工改为「照常建状态 + 拉取读取」；② batch2–5 / slots / link_framework 的 50 处句式断言由 P1 更新；③ 显示契约：翻转只改 `kind`、保留 `bonus`，`items_attribute_bonuses` 不再看 `kind`；④ 装备阶段之后各阶段排序本来就取实时速度（有测试证据），被动阶段按白值速度。
  - 用户 2026-12-26 追问「把之前的貂蝉删掉，只保留三战官方貂蝉」——核实后无旧貂蝉可删（库里只有官方貂蝉与 SP貂蝉），系主会话此前误报，已向用户更正；测试库有示例队变体「马超」，是否删除待用户裁决。
- 第二波（1 个子代理，在集成分支上）提交：`a319b76`（回复规则 6 处 + 袁术挂自带 + web_data 黄巾军透传）、`c92586d`（元数据翻转 45 条 → 106 / 107）、`3be401b`（真实持有者集成测试 22 例）、`3c08b02`（parity 金样纯新增 100 条）、`176968c`（两份 xlsx 就地重导）、`278ff33`（全指南同步 13 份）、`e34254c`（validate 计数锚点）。主会话复核后打回：乔装在真实吕蒙身上无效果（白衣渡江的控制概率在触发器上，动作层加成无处体现）→ 返工 `022597f`（+6 个百分点扩到「自带槽里施加控制类状态的触发器」，真实断言 0.50 → 0.56；恒跳过用例改为等价断言）+ `30e87c2`（文档）。
- 主树快进：先把第二波写进主树的两份 xlsx 还原到 HEAD（内容与分支提交逐字节相同），`git merge --ff-only v535/integrate` → 主树 `30e87c2`；`bring_back_generals.py` 把 5 名新武将的条目写回主树 `general_config.json`（+45 行）/ `general_data.json`（+85 行），只有追加；`test_team_config.json` 未变。主树全量 `Ran 2583 tests OK (skipped=2)`，validate 与 `--counts` 全过；内联基线 3 组逐字节一致；样例回归数值零差异。
- 内置浏览器实测（临时副本 + 写入护栏，8126 端口）：装备阶段三句文案与顺序逐字正确（被动 → 全体属性行 → 全体获得行 → 发动行 → 指挥）；五名新武将在库、华佗列传页签「仙人」标签；袁术第 2 回合获得玉玺；乔装第 2 回合遇袭。发现 3 处文案瑕疵，已交第二波做最后润色：① `register_state_modifier` 类特技的发动行只有头没有效果（望族 / 机巧 / 行雨 / 奇门 / 济世 / 乔装）→ 加 `note` 子句；② 冲阵 / 踩踏扣兵行的「（SPEED实时值 … × N%）」尾巴去掉；③ 济世生效时青囊多出一组「被刷新」行。
- 文案润色（集成分支）：`b31b89a`（定义加可选 `note` 键作为发动行效果子句；扣兵行去尾巴；`target_all_team` 的目标改写挪到 group 展开之前，每名我军只出一次「获得」行）+ `a4d315d`（文档与计数锚点 2588）。主树快进到 `a4d315d`，内置浏览器用重建后的数据副本复测，三处确认生效。
  - 教训：改了特技定义后，测试服务的数据副本仍是旧定义——第一次复测看到「发动行还是空的」，其实是副本没换。重启测试服务必须带 `--fresh` 重建副本并重新造数（`populate_v535.py`），复测前先 grep 副本里的定义文件。
- 第三轮返工（合并发动行的名字规则）：实测发现「曹操 发动特技【奸雄】，袁术 获得状态【洞察】；吕蒙 获得状态【洞察】；获得状态【洞察】」——作用在自己身上的那句省略了名字，夹在别人中间不知所指。规则补充为契约 C9 的定稿版（省不省名字由整行决定）。`2f9912e`（`report.py` 渲染层：`_equipment_cast_clause` 返回「子句 + 是否作用于自己」，`flush_cast` 按整行补名字；7 个用例）+ `69a7af7`（CUSTOM_SKILLS 双镜像）。
- 第四轮返工：主会话用「返工前后两棵树跑同一批场景」的探针（`%TEMP%\zcode-v535\probe_mixed_clause.py <代码树>`）复核 `2f9912e`，发现回归——作用于别人的**属性文本**子句丢了名字（道纲：`…张角 统率 +21.6（186.7 → 208.4）；统率 +21.6（58.8 → 80.4）；统率 +21.6（94.8 → 116.5）`）。原因：属性文本分支改元组时漏了别人的前缀；上一轮新增的 7 个用例没有覆盖属性文本混合，排查清单里道纲一行是「按公式推演」而非实跑。打回 → `b7ea8d8`（补回名字 + 道纲三人真实逐字用例 + 内联桩两用例），计数锚点 2598。
- 终验（主树 `b7ea8d8`）：全量 `Ran 2598 tests OK (skipped=2)`；validate 与 `--counts` 全过（17 处锚点 = 2598）。两树探针八场景对比：混合行（道纲 / 奸雄 / 天命 / 长健）自己与别人的子句都带名字，只有自己的行（蛮力 / 道纲单人 / 佳人）逐字不变。内置浏览器三局复测一致：「曹操 发动特技【奸雄】，吕蒙 获得状态【洞察】；曹操 获得状态【洞察】；袁术 获得状态【洞察】」「张角 发动特技【道纲】，张角 统率 +22.4（186.7 → 209.1）；左慈 统率 +22.4（72.9 → 95.3）；于吉 统率 +22.4（58.8 → 81.1）」。
- 收尾：七棵包工作树与 `v535/p1`–`p7` 分支已删（各树只剩本地数据副本、提交全部在 main），集成分支工作树随提交删除；用户本地数据 `general_config.json` +45 行、`general_data.json` +85 行（相对改前只有追加），`team_data.json` / `equipment_data.json` / `tuo_*.json` / `test_team_config.json` 的 md5 与改前一致。
- 遗留待裁决（用户未答复，保持现状）：测试库里的示例队变体「马超」（`xiliang_vs_baima__team0_1`，origin sample_team）是否删除、只留官方马超。

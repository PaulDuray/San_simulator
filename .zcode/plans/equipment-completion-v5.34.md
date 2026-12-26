# v5.34 计划：补全 30 件装备 + 装备特技大批实装（60 条）

> 状态：2026-12-26 计划获批（带六条裁决），执行方式 = swarm it（第一波 6 个子代理并行 + 第二波整合文档）。
> v5.33 的落地架构见 `equipment-arsenal-v5.33.md`（装备核心 / 存储 / 战斗接入 / 前端）。

## 0. 用户裁决（2026-12-26，逐字）

1. 天公的额外施放一次谋略攻击指的是五雷轰顶的「对敌军随机单体造成谋略伤害」额外触发一次。
2. 明略只能获得其中一种状态。
3. 装备的加成不能被驱散，只能被破坏禁用。
4. 威慑不影响装备特技，只封印武将战法。
5. 分步实现（本版 60 条，其余分后续版本）。
6. 30 件装备品级按计划里的建议表（未提异议）。

## 1. 背景

- 具名装备 83 件；特技 107 条里有 32 条的适配装备不在目录（30 件：武器 15 / 防具 10 / 宝物 5），锻造不出来。
- 未实装 86 条：直接可写 60 / 各缺一小块框架 19 / 需新机制 6 / 战斗外 1（好学）。
- 每将最多 4 件 × 每件 2 特技 = 8 个引擎特技，引擎只有 2 个装备槽 → 必须先扩到 8。

## 2. 公共约束（每个子代理 prompt 都带）

- **只改本包白名单内的文件**；发现需要改白名单外的文件：停下来，在最终报告里写明「需要谁改什么」，不要自己改。
- **不做任何 git 写操作**（add / commit / tag / stash / checkout 都不许）。
- **不动用户本地数据**：`battle_arena/data/general_config.json`、`team_data.json`、`general_data.json`、`equipment_data.json`、`battle_arena/samples/`、`test for balance/`。
- **不改用户手改的战法 / 武将数据**：`data/skills.json`、`skill_config.json`、`general_config.json`、`generals.json`、`tuo_*`、`test_team_config.json` 等——只读。
- **不跑全量测试**，只跑本包测试文件 + 白名单内列出的既有测试文件。
- 不用浏览器、不起网页服务（实测由主会话做）。
- 解释器一律 `F:\game\san simulator\battle_arena\.venv\Scripts\python.exe -X utf8`（裸 `python` 是 WindowsApps 存根，不可用）；在 `F:\game\san simulator\battle_arena` 下跑 `-m unittest tests.<模块名>`。
- 不改前端（`web/app.js`、`styles.css`、`index.html`）。
- 战法定义写法遵循项目既有规范：先读 `F:\game\san simulator\.agents\skills\sanzhan-skill-maker\SKILL.md` 与它指向的指南章节（逐句拆解、参数语义、校验与测试模板）。要点：
  - `description` / `name` **逐字取自** `data/equipment_skills.json` 对应条目；
  - 「受 X 影响」按项目语义（v4.58）与校准基准（v5.11：(面板×1.2+20)×1.1、b=92.4 恒定）；没有写「受 X 影响」的数值不缩放；
  - 属性 scaling `c = 0` = 不缩放、读原值（v5.27）；
  - 分支只差条件或部分参数时用「顶层 actions 模板 + branches + overrides」（v5.16）；
  - 定义里的 `notes` 只准写「未实现 / 待确认」类说明（v5.24–26）；
  - 中文报错文案；测试用内联战斗配置 + 临时目录，不读写真实数据目录。
- **同文件并行编辑纪律**（B1 与 B2 都会改 `config.py`、`skill_trigger_system.py` 的不同区域）：每次编辑前重新 `Read` 该区域；编辑后用 `grep` 确认自己的改动仍在、对方区域未被覆盖；绝不整文件重写（不用 Write 覆盖这两个文件）。
- 做不到就如实报告：某条用现有规则确实写不了、或需要改白名单外的引擎代码 → 本版留「未实装」，写进最终报告的「未完成与原因」，不要硬凑。
- 最终报告格式：① 改了哪些文件（逐个列出）② 新增 / 修改的测试与通过数（贴命令与 `Ran N tests OK` 末行）③ 逐条特技的实装口径一句话（写进定义的数值、时机、目标）④ 新增机制说明（给文档包用：字段名、取值、语义、先例）⑤ 未完成与原因 ⑥ 需要主会话或用户裁决的事项。

## 3. 契约（包间对齐用）

### 3.1 装备槽 2 → 8（B1 实现，其余包依赖）

- `sgs_v2/battle_core/skill_runtime.py`：`SkillSlot` 增 `EQUIPMENT_3..EQUIPMENT_8 = 5..10`；新增模块级
  `EQUIPMENT_SKILL_SLOTS = frozenset({...EQUIPMENT_1..EQUIPMENT_8})` 与 `is_equipment_slot(value) -> bool`（接受 `SkillSlot` / int / 其它 → False）作为唯一事实来源。
- `battle_arena/builder.py` `_SLOTS` 补齐到 11 个；`battle_arena/config.py` `MAX_EQUIPMENT_SKILLS = 8`（报错文案格式不变）；`config.GeneralConfig.slot_skills()` 已是 `3 + offset`，无需改。
- 伪报豁免四处（vendored `trigger_system.py:103-109`、`false_report_integration.py:63-64` 的 `FALSE_REPORT_EXEMPT_SKILL_SLOTS`、框架 `skill_trigger_system.py:681` 与 `:697-700`）全部改用 `is_equipment_slot`。
- 改完的口径：**每名武将最多 8 个引擎装备特技；第 9 个报「装备特技最多生效 8 个（当前 N 个）：a、b…」**。

### 3.2 定义文件分批加载（B1 实现）

- `battle_arena/equipment.py` 的 `load_skill_defs(data_dir=None)`：读 `equipment_skill_defs.json`（首批 5 条，不动）+ 同目录下所有 `equipment_skill_defs_batch*.json`（按文件名排序），合并为 id → 定义。
- 同一 id 出现在两个文件 → `EquipmentError("装备特技定义重复：eq_xxx（a.json 与 b.json）")`。
- 文件全缺 → `{}`（保持现有降级）。单个 batch 文件不是 dict → 同样报 `EquipmentError`。
- 本版新增文件：`equipment_skill_defs_batch2.json`（B2：天公 / 奇袭 / 连营 / 天命）、`batch3`（C1）、`batch4`（C2）、`batch5`（C3）。
- **C 包的测试一律直接 `json.load` 自己的 batch 文件并用 `unittest.mock.patch("battle_arena.web_data.load_skill_defs", return_value=DEFS)` 注入**，不要依赖合并加载器（B1 可能还没落地）。

### 3.3 装备给的增益不可驱散（B1 实现，引擎强制）

- `battle_arena/state_mutation.py` `intrinsic_removable()`：状态实例的 `source_skill_slot` 是装备槽、且该状态对持有者是增益（`removability.state_side(...) == "buff"`，含正向 `runtime_attribute_bonus`）→ 一律 `False`（与缘分同待遇，不看定义里写的 `removable`）。
- 装备特技施加到**敌军身上的负面状态**（缴械 / 计穷 / 混乱 / 禁疗等）不受此限：按定义里的显式 `removable` 走 → **C / B2 包给敌军负面状态必须显式写 `"removable": true`**（与战法惯例一致），否则会按来源类型默认成不可移除。
- 自身 / 友军的增益状态不必写 `removable`（写了也会被强制成不可移除）；`attribute` 动作照首批写 `removable: false`。

### 3.4 威慑只封武将战法（B1 实现）

- `sgs_v2/battle_core/intimidation_integration.py` `intimidation_eligible_provider_pool`：枚举时跳过装备槽（`is_equipment_slot(slot)` → continue）。
- `intimidation_seal_support.py:87` 的 `(0, 1, 2)` 回退扫描保持不变（只有这三槽可被封）。
- 口径：威慑只封 INHERENT / LEARNED_1 / LEARNED_2。

### 3.5 破坏禁用装备特技（B1 实现）

- 持有者身上有**生效中的** `equipment_disable`（破坏）状态时，其全部装备槽战法视为被封印：触发器不发动、已施加的状态暂停，破坏被净化后自动恢复——复用威慑的封印机制。
- 实现落点：
  - `intimidation_seal_support.py` 新增 `equipment_disabled(context, policy, owner_id) -> bool`（用 `policy.effective_instances(context, owner_id, "equipment_disable")`）；`is_skill_sealed(...)` 在 `skill_slot` 是装备槽且 `equipment_disabled` 时返回 `True`；`state_source_seals(context, policy, instance)` 对「来源槽位是装备槽且来源单位被破坏」的实例返回对应的压制原因（引擎与框架两侧都经这两个函数，所以一处实现两边生效）。
  - 框架 `skill_trigger_system.py` `_fire` 内紧邻 `_suppressed_by_intimidation` 处加破坏闸门，并照 `_publish_intimidation_note` 的去重方式（同武将 / 同特技 / 同时机 / 同回合一次）出战报提示，文案暂定：`因为{武将名}处于破坏状态，{特技名}无法发动`（**待用户确认**，在报告里标出）。
- 战报里破坏状态施加行沿用既有「破坏」标签（`report.py:71`）。

### 3.6 本版不做、必须留档

- **六维属性加成（装备自带属性 + `kind: attribute` 静态特技）目前是开战前并入面板数值的，破坏暂时禁不掉。** 改它要动所有伤害公式读取属性的入口，且当前没有任何战法施加破坏——留到下一步单独做，文档里写明。

### 3.7 新条件 `source_skill_ids`（B2 实现）

- `TriggerConditionsSpec` 增 `source_skill_ids: tuple[str, ...] = ()`；JSON 写法 `"source_skill_ids": ["wu_lei_hong_ding"]`。
- 语义：事件主体本次「发动 / 开始准备」的战法 id 在列表内（非空才判定；与既有 `source_skill_self` 同一批事件、同一取值口径）。
- 落点：`action_specs.py:711` 附近（字段）、`config.py:5185 / 5557-5600` 附近（解析：必须是非空字符串数组、元素非空）、`skill_trigger_system.py:375-381` 附近（判定）。

### 3.8 新动作 `echo_skill_damage`（B2 实现，天公用）

```json
{"type": "echo_skill_damage", "skill_id": "wu_lei_hong_ding", "damage_index": 0, "target": "SINGLE_RANDOM_ENEMY"}
```

- 语义：引用另一条战法定义里第 `damage_index` 个 `damage` 动作（按其 `actions` 树深度优先顺序数，从 0 起），以**它当时的数值**（damage_type / coefficient / scaling 等）再打一次；目标按本动作的 `target` 重新选取。
- 数值必须在战斗构建时从战法库里的原定义取，**不许在天公的定义里抄一份 136%**（用户改五雷轰顶时自动跟随）。
- 原战法不在本场战法库（如测试用替身武将）→ 动作静默空转，不报错。
- `skill_id` 必填、本场战法库里找不到对应 `damage` → 构建期中文报错。
- 归因：优先按原战法（五雷轰顶：主动、自带槽）结算与计数——「主动战法伤害提高」类增减伤同样生效；战报要让读者看懂是【天公】触发的额外一次。若按原战法归因需要动白名单外的核心代码，退而以【天公】名义结算，并在报告里说明。
- 解析落点在 `config.py`（动作解析处）、执行落点在 `action_executor.py`。

### 3.9 新目标筛选「与自身同阵营」（B2 实现，天命用）

- 战斗单位已带 `faction`（`builder.py:369`，来自 `generals.json` 的 `"faction"`）。
- 天命：战斗开始时，对**与持有者阵营相同的我军武将（含持有者自己）**施加「造成伤害提高 2.5%」，持续到战斗结束。
- 实现方式由 B2 定（优先复用现有目标表达式 + 一个布尔筛选字段，如 `"same_faction_as_owner": true`）；若必须改 `builder.py`（B1 的文件）→ 停下报告，不要自己改。

### 3.10 定义文件格式

与首批一致：`{ "eq_xxx": {"id","name","description","type":"PASSIVE","activation_chance":1.0,"target":"SELF","triggers":[...]} }`。
武将专属（只对某武将生效）由元数据 `generals` 在穿戴时过滤（`equipment.item_skill_ids`），定义里不写武将条件。
「获得某状态」类的持续回合、目标数量逐字按原文；原文写「持续到战斗结束」用 `duration: 99`。

## 4. 任务包

### 第一波（6 个子代理同时启动，模型 `5-3-flash`，思考度最大）

| 包 | 白名单 | 产出 |
|---|---|---|
| **A 目录包** | `battle_arena/data/equipment_catalog.json`；`battle_arena/tests/test_equipment_forge.py` | 30 件装备进目录 + 件数 / 绑定断言 |
| **B1 引擎包** | `sgs_v2/battle_core/` 下 `skill_runtime.py`、`trigger_system.py`、`false_report_integration.py`、`intimidation_integration.py`、`intimidation_seal_support.py`；`battle_arena/` 下 `builder.py`、`equipment.py`、`state_mutation.py`、`web_data.py`（仅 :890 附近注释）；`config.py` **仅** `MAX_EQUIPMENT_SKILLS` 与注释；`skill_trigger_system.py` **仅** 伪报豁免两处 + `_fire` 内破坏闸门与提示；`Guide/引擎说明/VENDORED_ENGINE_NOTICE.md`；测试 `tests/test_equipment_battle.py`、`tests/test_equipment_skills_batch1.py`、新 `tests/test_equipment_slots.py` | 契约 3.1–3.6 |
| **B2 联动包** | `battle_arena/` 下 `action_specs.py`、`action_executor.py`；`config.py` **仅** 条件 `source_skill_ids` 与新动作 / 新筛选的解析；`skill_trigger_system.py` **仅** 条件判定；`battle_arena/data/equipment_skill_defs_batch2.json`；新测试 `tests/test_equipment_link_framework.py`、`tests/test_equipment_skills_batch2.py` | 契约 3.7–3.9 + 天公 / 奇袭 / 连营 / 天命 |
| **C1 状态施加包** | `battle_arena/data/equipment_skill_defs_batch3.json`；新 `tests/test_equipment_skills_batch3.py` | 19 条 |
| **C2 数值包** | `battle_arena/data/equipment_skill_defs_batch4.json`；新 `tests/test_equipment_skills_batch4.py` | 21 条 |
| **C3 触发包** | `battle_arena/data/equipment_skill_defs_batch5.json`；新 `tests/test_equipment_skills_batch5.py` | 16 条 |

**闸门**（各包自测通过才算完成）：`python -X utf8 -m unittest tests.<本包测试模块>` 全绿；B1 另跑 `tests.test_equipment_data`、`tests.test_equipment_forge` 确认未破坏；B2 另跑 `tests.test_equipment_skills_batch1` 确认未破坏。

### 第二波（1 个子代理，第一波全部通过后启动）：D 整合与文档包

- `battle_arena/data/equipment_skills.json`：60 条改 `effect.kind = "skill"`、`implemented = true`（以「定义文件里实际存在的 id」为准，逐个核对）。
- 重新导出 `Guide/装备/装备清单.xlsx`（按用户工作区里的新版式：武器 / 防具 / 坐骑 / 宝物 四个工作表，各表珍品→上品→精品→凡品，序号在 防具 → 武器 → 宝物 → 坐骑 间连续；用 openpyxl 在现有工作簿上插行，保留用户的样式）与 `Guide/装备/特技列表.xlsx`（单表 11 列，更新「是否已实装」「备注」）。工具链：表格技能的托管 `zcode-python`（含 openpyxl），不往项目 .venv 装东西。
- 文档同步：`battle_arena/README.md`、`battle_arena/data/README.md`、`Guide/维护注意事项.md`、`Guide/项目阅读指南/项目阅读指南.md`（含版本表新行）、`Guide/对战网页设计计划/WEB_UI_PLAN.md`、`Guide/暂未实现部分/三战官方战法暂未实现机制.md`（装备特技节改为剩余 26 条 + 新机制说明 + 3.6 留档）、`AI协作日志.md`、更新说明（按模板；不写影响因子）、战法写法指南里动作 / 条件清单补 `echo_skill_damage`、`source_skill_ids`、同阵营筛选、装备槽与不可驱散口径。
- 全部「83 件」→「113 件」，「实装 21 个」→「实装 81 个＝静态属性类 16 + 引擎定义 65」，未实装 86 → 26。

## 5. 特技分配表（60 条）

**B2（4）**：天公（张角：五雷轰顶每次发动时 70%，其「随机单体谋略伤害」段额外触发一次，不含震慑判定）、奇袭（夏侯渊：自带战法对已有计穷状态的敌军额外一次兵刃伤害 30%）、连营（陆逊：首次施放火烧连营时 30%，对本次目标额外施加 1 次灼烧）、天命（袁绍：同阵营我军造成伤害 +2.5%，整场）。

**C1 状态施加（19）**：昭烈（刘备：普攻后 12% 目标缴械 1 回合）、无双（吕布：首回合连击）、雄烈（张飞：前 2 回合破阵）、奸雄（曹操：首回合我军群体 2–3 人行动前洞察、行动后消失）、雄才（首回合 70% 群攻）、弓神（黄忠：前 2 回合必中）、灵动（首回合 1 次抵御）、灼裂（首回合反击 125%，最多生效 2 次）、援助（首回合援护所有友军）、谋攻（第 3 回合开始时敌军单体计穷 1 回合）、反间（同时机混乱）、长健（首回合我军全体急救，治疗率 10% 受智力影响）、无惧（张辽：前 2 回合免疫缴械）、赳螑（张飞：第 4 回合行动前 50%，敌军群体 1–2 人缴械 1 回合）、贤明（第 3 回合清除我军随机单体负面状态）、风声（首回合普攻后随机敌军禁疗 1 回合）、惊鸿（孙尚香：第 4 回合起必中）、应变（第 3 回合敌军单体缴械 1 回合）、明略（司马懿：第 4 回合随机获得 7% 攻心或 7% 奇谋，各 50%，只能一种，持续到战斗结束）。

**C2 数值（21）**：武圣（关羽：自带发动率 +5%，整场）、虎峙（张苞：首回合自带发动率 +15%）、回响（主动战法发动率 +1.5%）、乐奏（周瑜：主动战法发动率 +3%）——四条沿用 `arena_activation_up` 先例（`skills.json` 锦囊妙计 / 千里走单骑）；胆略（赵云：会心 5% 与倒戈 5%，倒戈口径按项目既有定义）、王道（前 2 回合会心 20% 与奇谋 20%）、凝神（会心 2%）、精神（受到谋略伤害 −5%）、刚体（受到伤害 −3%）、暴躁（造成伤害 +3%）、祈祷（受到治疗时治疗效果 +8%）、神算（诸葛亮：首回合我军群体受到谋略伤害 −7%，受智力影响；「我军群体」按项目惯例含本人）、华服（甘宁：会心伤害 +12%）、擐甲（司马懿：前 4 回合受到伤害 −4%）、精锐（受到兵刃伤害 −5%）、雍雅（速度 −20%，智力 +3%）、神医（华佗：第 5–8 回合自身急救，治疗率 30% 受智力影响）、神威（马超：武力 +18，受速度影响）、破势（关羽 / 吕布：前 2 回合统率 +15%）、兴师（姜维：武力提升，值为智力的 10%）、沉势（速度 −15，会心率 +3%）。未写回合的一律整场。

**C3 受击与回合触发（16）**：逆鳞（受到伤害 3% → 10% 会心 2 回合，可叠 2 次）、妖气（普攻后回复 10%）、刚毅（1% 刚毅）、躲闪（每回合 6% 获得 1 次抵御）、忍让（受到普攻时统率 +3 一回合，可叠 3 次）、忠诚（兵力低于 30% 时统率、速度 +10）、冲阵（首次造成伤害时目标损失兵力 = 速度 × 280%）、踩踏（普攻后目标损失兵力 = 速度 × 35%）、佳人（貂蝉：每回合 25% 回复 100%）、周旋（兵力首次低于 70% → 9% 倒戈 2 回合）、机谋（自身施加的负面状态 6% 不可清除，先例 `removable_roll` / 功不唐捐）、治军（曹操：受到伤害后统率 +2%，可叠 5 次）、踔厉（兵力首次低于 85% → 战斗属性 +3%）、酣战（太史慈：发动突击战法后统率 +5，可叠 8 次）、御策（曹操：每回合智力提升，值为统率的 2%）、鏖兵（关银屏：第 4 回合起每回合会心 +2%）。

## 6. 30 件装备品级表（A 包）

| 类型 | 珍品 | 上品 |
|---|---|---|
| 武器 | 白羽扇、九节杖、颂瑟、月牙戟、湛金枪、绿沉枪、黑羽扇、射日弓、思召刀、斩蛇剑 | 雕金剑、雕弓长箭、银尖刀、斩马刀、角端弓 |
| 防具 | 鎏金盔、玄甲、深衣、蚕丛锦衣、织锦战袍 | 锦貂裘、文绣披、行商白衣、巾帼女衣、青懒衣 |
| 宝物 | 香雪簪 | 袁氏家谱、机关兽、铃毦、吴起兵法 |

结果：113 件 = 武器 32（珍 19 / 上 13）、防具 24（珍 13 / 上 11）、宝物 39（珍 18 / 上 21）、坐骑 18（珍 13 / 上 5，不变）。

## 7. 主会话集成复核与验证

1. 六包报告逐项复核（文件是否越界：`git status --porcelain` 对照白名单）。
2. 第二波 D 启动 → 完成后：
   - 全量 `cd battle_arena && .venv/Scripts/python.exe -X utf8 -m unittest discover -s tests`（基线 2105 OK，只增不减；联网用例偶发 DNS 失败重跑即可）。
   - **无装备基线**：`%TEMP%\zcode-v533\c\baseline_runner.py <输出目录>` 跑 7 组，与 `c/baseline` 逐字节比对（槽位扩容、威慑 / 破坏、新条件不得影响任何现有战法）。
   - 内置浏览器实测（临时数据副本 + `%TEMP%\zcode-v533\main\serve_temp.py` 的 `_reload_catalog` 补丁与写入护栏；不带 `--open`）：锻造出思召刀等新装备 → 装备库显示 → 武将穿戴 → 对战与战报（新特技行、破坏 / 威慑行为如可构造）→ 一身 8 个特技不报错 →「未实装」标记正确。
   - 两份 xlsx 与 JSON 逐行核对；用户数据文件 md5 前后不变（`general_config.json`、`team_data.json`、`general_data.json`、`equipment_data.json`、`tuo_*`）。
3. 收尾：`git add` 仅本版文件（含两份 xlsx；用户的本地数据文件不加）→ commit `feat: v5.34 补全 30 件装备、装备特技槽扩到 8、实装 60 条特技` → `git tag -a u-<短SHA12> -m "发布 u-<短SHA12>"` → `git push origin --follow-tags`（GitHub + Gitee）→ 更新记忆。

## 8. 执行记录

- 2026-12-26：计划获批（修订版）。用户数据文件 md5 快照存 `%TEMP%\zcode-v534\md5_before.txt`。第一波 6 包启动。
- A 目录包完成并经主会话复核：只改两个白名单文件；`test_equipment_forge` 74 例 OK（72 + 2）；113 件计数与品级表一致，30 件新装备的 32 条专属特技全部进池（`_skill_pool` 是确定性纯函数，无随机源）。
- B1 引擎包完成并经主会话复核：闸门 146 例 OK；另回归威慑 / 状态移除相关 8 个既有模块 159 例 OK。落点：`skill_runtime.is_equipment_slot` / `EQUIPMENT_SKILL_SLOTS`（唯一事实源，`FALSE_REPORT_EXEMPT_SKILL_SLOTS` 成其别名）；威慑可封池跳过装备槽；`is_skill_sealed` 对装备槽改判破坏、`state_source_seals` 对装备来源状态返回破坏实例；`state_mutation.intrinsic_removable` 装备来源增益强制不可移除；`load_skill_defs` 分批合并；`_fire` 里破坏闸门在威慑判定之前、威慑改为 `elif`（非装备槽行为逐位等价）；战报提示 `因为{武将名}处于破坏状态，{特技名}无法发动`（独立去重集合 `arena_sabotage_notes`）。
- C2 数值包完成并经主会话复核：21 条全部实装，51 例 OK；只新增两个文件。a/b 取值按 v5.11 校准（a = 184.8 − cal1、b = 92.4、基础值写 floor）；神医按急救公式取智力（同陷阵营先例）；倒戈 = `weapon_lifesteal`。数据事实：马超、华佗不在 `generals.json`（定义照写，穿戴时由元数据过滤）。
- B2 联动包第一轮：天公 / 天命 / 三个新机制通过；连营（每次施放都判、系数固定 0.82）与奇袭（对所有持计穷敌军补刀）两处口径偏差被打回，要求做成精确口径（连营：首次施放只判一次 + 引用火烧连营灼烧段；奇袭：按伤害事件对命中且持计穷的目标补刀，做不到则本版不实装）。数据事实（B2 报告）：夏侯渊不在 `generals.json`；袁绍阵营为「汉」且无自带战法。
- B2 第二轮（通过）：新增触发器字段 `max_judgements`（掷概率前计数、成败都占用）、动作 `echo_skill_action`（按路径原样重放原战法子动作，`expect_state_id` 做子树校验）、伤害事件上的 runtime 条件反查（`skill_slot` / `source_skill_ids` / `skill_types` 在 `DAMAGE_DEALT` / `DAMAGE_RECEIVED` / `BEFORE_DAMAGE_*` 上可判定）。连营 = 首次施放判定一次 30% + 重放火烧连营 `[0, 0]` 灼烧段（主将 0.98 / 其余 0.82 自动跟随，归因火烧连营）；奇袭 = `DAMAGE_DEALT` + 自带槽来源 + 目标持计穷 → 对被打者补一次兵刃 30%。主会话独立审计：全部数据文件里「伤害事件 + runtime 条件」只有奇袭一条，既有战法零变化。
- B2 第三轮（通过）：触发器条件 `actor_troops_ratio_below`（0 < x ≤ 1，严格小于，与分支条件共用 `action_specs.actor_troops_ratio_below`）。
- C1 状态施加包（通过）：17 / 19，43 例 OK。奸雄（缺「到本人行动结束为止」的到期锚点）、灼裂（反击状态缺伤害率 / 次数通道）本版不做。明略用 `apply_type: random` + `apply_amounts: 1`（鹰视狼顾同款）随机二选一。谋攻 / 反间「第 3 回合开始时」走 `ROUND_START`；应变 / 贤明 / 明略 / 惊鸿走 `ACTION_START_SKILLS` + `min/max_round`（库内先例）。
- C3 触发包（通过）：14 / 16。冲阵、踩踏（缺「直接损失兵力」动作）本版不做。第一轮周旋「首次」未强制被打回 → 第三轮框架件落地后改为触发层条件 + `max_fires: 1`，整场只一次、持续 2 回合；忠诚改用同一触发层条件，行为不变（低于 30% 期间刷新、回复后保留——引擎无按条件移除增益的机制，notes 留档）。34 例 OK。
- 第一波结果：本版实装 56 条（联动 4 / 状态施加 17 / 数值 21 / 触发 14），奸雄、灼裂、冲阵、踩踏移入 v5.35。
- 第一波后全量 `Ran 2307 tests OK (skipped=2)`；最终版全量 `Ran 2316 tests OK (skipped=2)`（2105 + 211）。模块用例数：forge 74 / battle 20 / slots 15 / batch1 13 / link_framework 36 / batch2 29 / batch3 43 / batch4 51 / batch5 34；web_data 56、web_server 56 不变。
- 无装备基线：在临时副本（`%TEMP%\zcode-v534\after_tree`，不含 `equipment_data.json`）上用 `baseline_runner_v534.py` 跑 7 组，与 v5.33 基线逐字节比对 **全部 IDENTICAL**（含两组真实阵容的战斗配置与用户数据文件 md5）。
- 真实数据冒烟（`e2e_real.py`，元数据内存翻转、状态不落盘）：张角 + 九节杖 80 种子 55 场出现「张角的【天公】触发，额外施放一次【五雷轰顶】的伤害」，额外一击无震慑判定；陆逊 + 雕金剑出现连营行；袁绍 + 思召刀天命只给袁绍（同队张角群 / 陆逊吴，阵营筛选正确）。注意：元数据未翻转前 `item_skill_ids` 不收集任何新特技——第二波翻转是生效前提。
- 第二波 D 整合与文档包启动（元数据翻转 56 条、两份 xlsx 就地改、文档同步）。
- D 完成并经主会话复核：`equipment_skills.json` 恰好 56 ×（`kind` + `implemented`）两行；已实装 77 = 静态 16 + 引擎定义 61。`装备清单.xlsx` 在用户工作簿上插行（武器 33–72 / 防具 1–32 / 宝物 73–119 / 坐骑 120–145，四表版式与样式保留），`特技列表.xlsx` 107 行 J / K 列与元数据逐行一致。D 越界改了两个测试文件的旧断言（`EXPECTED_ENGINE_SKILLS` 改为从五个定义文件取并集、`test_implemented_21 → 77`、首批的「未实装不收集」夹具由武圣换成奸雄）——主会话追认。`CUSTOM_SKILLS.md` 双镜像此前已漂移 38 行（Guide 侧滞后），以 docs 侧为准对齐；核对 HEAD 版本：Guide 侧独有的 5 行均为 docs 侧已更新句子的旧写法，未丢内容。
- 整合后全量 `Ran 2316 tests OK (skipped=2)`（`full_final2.log`）。
- 内置浏览器实测（临时副本 `%TEMP%\zcode-v534\run\data` + `serve_temp_v534.py` 的 `_reload_catalog` 补丁与写入护栏，8125 端口）：库藏页新装备带专属特技显示、已实装正常 / 未实装（号令）弱化（`.is-unimplemented`）、目录元数据已实装 77；装备铸造两次成功且按钮不卡禁用态；写入护栏探针（锻造 → 页面 GET /api/library → 放下 → 再锻造）后真实 `equipment_data.json` md5 与 mtime 均未变；布阵页选将 → 对战：关羽一身 4 件 8 个特技（精锐 / 刚体 / 武圣 / 回响 / 凝神 / 暴躁 / 疾驰 / 破势）全部出现在战报、无「最多生效」报错，张角【天公】、司马懿【擐甲】触发；武将详情「装备」页签四槽与混合持有列表正常。
- 实测中的小坑：选将弹窗渲染约需 700ms（350ms 时点卡片无效）；张角与陆逊默认都带「士别三日」，同队会报「同队不能携带同名战法」（用户配置所致，非本版问题）；对战请求体清空携带战法的键是 `carried_skill_uids`。
- 收尾：六个用户数据文件 md5 与开工前一致；临时服务已停。

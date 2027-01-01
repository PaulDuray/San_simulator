# data/ - 规范化武将、战法与缘分数据

本目录是正式武将、战法与缘分数据的唯一来源。`samples/*.json` 只负责
描述对局、队伍和引用 ID；命令行与网页端都会读取这里的同名数据。

| 文件 | 内容 | 顶层字段 |
|---|---|---|
| `generals.json` | 【三战】武将库基础资料：皇马枪 + 富贵骑 + 无双骑 + 周瑜、诸葛亮、张角、于吉、左慈、陆逊、吕蒙 + 「三战武将表」批次 38 名（SP曹操、SP貂蝉、SP关羽、SP法正、刘备、赵云、曹操、司马懿、张辽、张飞、关羽等，见第 6 节）+ EX赵云 + SP卢植 + slgsim 图鉴批次（2026-11-19：董卓、兀突骨、麴义、甘宁；2026-11-27：SP卢植；2026-12-12：周泰、SP袁绍、吕布、程普；2026-12-17 ST 批次：ST神吕布、ST典韦、ST马岱；2026-12-18 ST 批次：ST卫瓘（晋，新阵营）/ ST孙坚 / ST于禁；2026-12-20：徐庶（蜀，用户给定，自带处兹不惑）；2026-12-26 v5.35：马超 / 华佗 / 夏侯渊 / 貂蝉 / 黄月英；2026-12-28 v5.39：刘秀（汉，统御 7，骑S 盾A 弓A 枪S 器械A，自带大陨石术，自定义组〔2026-12-29 用户裁决〕）/ ST曹彰（魏，统御 6，骑S 盾B 弓S 枪A 器械C，自带五兵之烈，自定义组；两人典藏 / 动态未开放、默认骑兵、立绘占位）；主库现共 80 名（其中 14 名归「自定义」组；另有测试库 39 名）；张角加 `yellow_turban: true`（黄巾军）、华佗加 `immortal: true`（仙人）；袁术挂自带 `fu_ming_zi_li`） | `general_library`（基础资料 + `star`） |
| `general_config.json` | 武将库元数据（v4.98：简介/来源/分组标记；不含对战字段；随库提交，界面读取；v5.39 补交 v5.35 漏交的马超 / 华佗 / 夏侯渊 / 貂蝉 / 黄月英五条，另入库刘秀、ST曹彰〔当时一并入库的贾诩 / 徐庶两条立绘 image 已随 v5.41 迁本地 general_data.json〕，共 82 → 89 条；v5.41：展示立绘地址 `image` 移出本文件归本地，条目不再携带该键） | `general_configs`（按武将 ID 索引） |
| `general_data.json` | 武将对战状态（v4.98，本地 `.gitignore`：等级、进阶、加点、典藏/动态、兵种、宝物、自带选择；v5.41 起另存展示立绘地址 `image`，为空时网页端按本机典藏标记与立绘文件推导默认展示；六维读取时现算不落盘） | `general_data`（按武将 ID 索引） |
| `test_team_config.json` | 测试阵容条目（v4.98 拆出：`__team` uid 整条，随库同步） | `team_configs`（按条目 ID 索引） |
| `team_data.json` | 共享队伍配置：草稿与满 3 人正式队伍；仅保存武将 uid、兵种、兵力和战法选择，不保存养成快照 | `schema_version` / `teams`（按 team_id 索引） |
| `skills.json` | 【三战】战法库（139 个，v5.41：新增自定义批次两战法——虎踞零陵（`hu_ju_ling_ling`，主动，发动率 55%：嘲讽 / 挑拨随机 2 名敌军各 2 回合、已处于则刷新，并给自身与目标 16% 受伤提升（不可叠加））与因粮于敌（`yin_liang_yu_di`，指挥，发动率 100%：我军全体每次造成伤害时治疗我军随机 1-3 人，率 66% 受智力影响、`split_among_targets` 平分），slgsim 查无、归「自定义」组；五条战法目标发布迁移——十面埋伏 / 将门虎女 / 夺魂挟魄 / 神机莫测 / 五兵之烈「顶层选目标 + 动作内重复随机」改 conditional `iterate: "SKILL_TARGETS"`，发布 = 实际作用目标，效果口径不变；v5.40：大陨石术陨石段改写——单个多目标伤害动作 + `follow_up_chance: 0.333` 整批一次判定 + 两个 `settle_dot` 附加动作（灼烧 / 叛逃，均 `cap_to_battle_end`）；v5.39：刘秀自带大陨石术（指挥，发动率 100%）+ ST曹彰自带五兵之烈（主动，发动率 35%，按武器种类分支——顶层动作模板 + 六个分支只用 overrides 删除不需要的步骤）；v5.35：马超 / 华佗 / 夏侯渊 / 貂蝉 / 黄月英五个自带（槊血纵横 / 青囊 / 将行其疾 / 闭月 / 工神）+ 袁术符命自立；v5.23：徐庶自带处兹不惑（敌我双群体 2-3 人四状态独立判定，四施加概率共用智力因子 a=b=810.543——满红典藏动态 50 级全智力 78% 锚点；急救不写 effect_chance=受伤必触发）；v5.14：陷阵突袭 / 天下无双的普攻锁定触发器改挂 `NORMAL_ATTACK_START`（发动普攻时登记、目标选择时生效），伤害条目新增 `follow_up` 附加动作键；v5.15：「造成伤害并使其 XX」句式迁移 `damage.follow_up`——当锋摧决 / 速乘其利 / 暴戾无仁 / 勇冠三军 / 止戈为武 / 摧锋断刃 / 梦·威震华夏（状态只在伤害真实发生后落到实际受伤的目标），威震华夏缴械 / 计穷改每名敌军独立判定，高橹连营「受到伤害提高」补 50% 概率；v5.16：分支只差条件与部分参数一律「动作模板 + overrides」——梦·威震华夏 / 潜龙阵 / 锦帆军 / 天下无双 / 神机莫测 / 奇兵间道改写，垂心万物 / 燕人咆哮 / 高橹连营按回合复制的触发器合并，行为不变；v5.11 新增 ST 批次：持节镇西（ST卫瓘）/ 勇挚刚毅（ST孙坚）/ 当敌制决（ST于禁），依赖 v5.11 新事件 `BEFORE_DAMAGE_DEALT` / `BEFORE_DAMAGE_RECEIVED`；v5.10 新增率土批次：百战无怯 / 垒实迎击（id 前缀 st_）；v5.08 新增 ST 批次：天下无双（ST神吕布）/ 舍身卫主（ST典韦）/ 奉令护蜀（ST马岱）；含 v4.96 队伍批次 16 个：神射 / 勇烈持重 / 御敌屏障 / 盛气凌敌 / 横扫千军 / 斩将搴旗 / 守望相助 / 陷阵营 / 魅惑 / 拓·镇扼防拒 / 肉身铁壁 / 围师必阙 / 疾风骤雨 / 高橹连营 / 天下无双 / 潜龙阵；含 2026-11-29 突击批次：速乘其利 / 暴戾无仁 / 百骑劫营 / 勇冠三军 / 止戈为武，2026-11-30 突击一骑当千与指挥文昭济民、2026-12-01 指挥胜勇逐寇、2026-12-02 张飞候选万军取将 / 刘备候选梦·仁德载世、2026-12-07 张飞候选梦·燕人咆哮 / 关羽候选梦·威震华夏）+ `special_states` 段（13 个，v4.87 新增 `long_dan_first_mark` 隐藏记录状态；v5.35 新增 `yu_xi` 玉玺标记；v5.39 新增 `yun_xing` 陨星——大陨石术的空效果标记状态，照玉玺写法） | `skill_library` / `special_states` |
| `test_generals.json` | 【测试】武将库基础资料：其余示例队伍的武将、内联武将与非官方变体（39 名；2026-12-28 维护删与主库同名的 4 名示例武将） | `general_library` |
| `test_skills.json` | 【测试】战法库：其余示例的自定义战法（34 个；2026-12-28 维护删 5 条孤儿测试战法；v4.69 删除占位战法 arena_assault_strike，样例庞德改携带官方一骑当千） | `skill_library` |
| `skill_config.json` | 战法中文介绍与网页端标签 + 库元数据（v4.65：`source`/`sources`/`source_title`/`library_group` 从战法条目迁入；按战法 ID 索引，覆盖全部 173 个战法） | `skills` |
| `tuo_skills.json` | 战法拓印库（v5.18）：「战法库 → 战法拓印」生成的拓版战法定义——深拷贝母本、全部缩放系数 b +100（a、c 不变）、id 加 `tuo_` 前缀、名字「拓·原名」；最多 8 个，快照语义（母本更新不自动同步） | `skill_library` |
| `tuo_skill_config.json` | 拓印战法元数据（v5.18）：介绍（复制母本 description）与八键标签，`source: "tuo"` / `source_title: "拓印"`；结构同 skill_config.json | `skills` |
| `equipment_catalog.json` | 装备目录（v5.33，随库；v5.34 扩到 113 件）：武器 / 防具 / 坐骑 / 宝物四类型与属性池、四档品质（凡品 64% / 精品 25% / 上品 10% / 珍品 1%，含品质色与属性总和区间）、锻造参数（失败概率 1% 起逐次翻倍封顶 50%、属性种类与特技个数权重、珍品重锻三档与特技四档判定）、113 件具名装备（武器 32 / 防具 24 / 宝物 39 / 坐骑 18）与凡品 / 精品草稿名（`draft_note` 标注，待用户修订）；v5.39 顶层新增 `weapon_kinds` 武器种类归类表（五类：剑 sword 6 / 刀 blade 12 / 长兵 pole 10 / 弓 bow 6 / 其余 other 6，与 `names.weapon` 四档 40 名不重不漏；`equipment.weapon_kind_of` 按名字查表，网页端对战据此给武器条目自动带 `weapon_kind`，名字不在表内视同未装备） | `schema_version` / `types` / `attributes` / `qualities` / `forge` / `names` / `weapon_kinds` |
| `equipment_skills.json` | 装备特技元数据（v5.33，随库；v5.35 起实装 106 = 静态属性类 16 + 引擎定义 90，只剩「好学」未实装）：107 条（slgsim 简中站效果原文；`eq_` 前缀 id），含部位 / 评级（T0–T3 按飞书表，未收录与未评估一律 T2 且 `provisional_tier: true`）/ 类别（装备专属 / 武将专属 / 通用）/ 适配装备与专属武将 / 来源 / 效果原文；`effect.kind` = `attribute`（静态属性；v5.35 翻转后 16 条静态的 kind 也为 `skill`、`bonus` 保留供详情页显示）/ `skill`（须有引擎定义）/ `none`（未实装）；兵种适性四条（骑兵 / 弓兵 / 枪兵 / 盾兵）不写入（与兵种宝物冲突） | 数组（加载为 id → 条目） |
| `equipment_skill_defs.json` | 装备特技引擎定义（v5.33，随库）：与 `skills.json` 的 `skill_library` 条目同构、另带 `id` / `name` / `description`；首批 5 个 PASSIVE（疾驰 / 突进 / 护主 / 出奇 = 战斗前 2 回合对应属性 +25，活力 = 统率 +5%）。**独立于 skills.json**：不进携带战法库、不参与同队同名战法校验、不进战法拓印；特技不受伪报影响，威慑只封武将战法 | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch2.json` | 装备特技引擎定义（v5.34，随库）：联动 4 个——天公（张角 / 九节杖：引用五雷轰顶随机单体谋略伤害段额外结算一次）、奇袭（夏侯渊 / 雕弓长箭：自带战法伤害命中且持计穷的敌军补刀）、连营（陆逊 / 雕金剑：火烧连营首次施放原样重放灼烧段）、天命（袁绍 / 思召刀：战斗开始同阵营我军造成伤害 +2.5%） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch3.json` | 装备特技引擎定义（v5.34，随库）：状态施加类 17 个（昭烈 / 无双 / 雄烈 / 雄才 / 弓神 / 灵动 / 援助 / 谋攻 / 反间 / 长健 / 无惧 / 赳螑 / 贤明 / 风声 / 惊鸿 / 应变 / 明略） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch4.json` | 装备特技引擎定义（v5.34，随库）：数值类 21 个（发动率 / 会心 / 倒戈 / 增减伤 / 属性提升等，a / b 按 v5.11 校准基准） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch5.json` | 装备特技引擎定义（v5.34，随库）：受击与回合触发类 14 个（逆鳞 / 妖气 / 刚毅 / 躲闪 / 忍让 / 忠诚 / 周旋 / 机谋 / 治军 / 踔厉 / 酣战 / 御策 / 鏖兵 / 佳人） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch6.json` | 装备特技引擎定义（v5.35，随库）：静态属性类 16 个（蛮力 / 石肤 / 幽影 / 符咒 / 平衡 / 沉重 / 迅疾 / 学识 / 幸运 / 利爪 / 无畏 / 轻盈 / 明朗 / 雄姿 / 倔强 / 嘶风——属性加成改由装备阶段按状态施加，`items_attribute_bonuses` 不再把它们算进面板） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch7.json` | 装备特技引擎定义（v5.35，随库）：触发器类 10 个（千钧 / 天机 / 号令 / 玄妙 / 修身 / 回元 / 龙骧 / 守心 / 奸雄 / 荆棘） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch8.json` | 装备特技引擎定义（v5.35，随库）：伤害与治疗类 5 个（祝福 / 锋啸 / 荣光 / 扶危 / 劈风） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch9.json` | 装备特技引擎定义（v5.35，随库）：动作执行类 9 个（冲阵 / 踩踏 / 奇算 / 乔装 / 行雨 / 济世 / 机巧 / 奇门 / 长虑） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch10.json` | 装备特技引擎定义（v5.35，随库）：反击与属性类 4 个（灼裂 / 道纲 / 枭姬 / 集智） | `eq_*` → 引擎定义 |
| `equipment_skill_defs_batch11.json` | 装备特技引擎定义（v5.35，随库）：望族（袁术 / 袁氏家谱：`trigger_chance_overrides` 把符命自立首回合概率改 65%） | `eq_*` → 引擎定义 |
| `equipment_data.json` | 装备库本地数据（v5.33，**不提交、更新保留**）：装备实例（`e` + 6 位序号、名称 / 类型 / 品质 / 属性 / 特技 / `forge_count` / `holder`）、四个锻造位、最近一次锻造结果；容量 300（满时拒绝首次锻造）；gitignore + 更新整文件保护（`app_update.py` / `MainActivity.kt` / 两份 `.gitignore` 三处同步） | `schema_version` / `seq` / `items` / `forge_slots` / `last_forge` |
| `bonds.json` | 缘分 | `bonds`（按 ID 索引的对象） |
| `meta.json` | 网页端默认战斗参数 + 库分组统计 | `max_rounds` / `max_command_cost` / `library_groups` 等 |
| `normal_attack/troop_function_table_1_10000.csv` | 引擎旧 `F(N)` 查表（独立运行所需；伤害/治疗已改用分段公式） | 无 JSON 顶层字段 |
| `music/` | 共享背景音乐目录：按文件名顺序循环播放，支持 mp3/ogg/wav/m4a | 音频可入 Git 并随更新包下载；仓库同名优先，本地独有文件保留 |

> `normal_attack/` 是 2026 引擎的运行时只读数据，**不要**用
> `tools/normalize_data.py` 覆盖；它随项目内置引擎一起提供。

## 共享队伍配置（team_data.json）

- 队伍通过「武将库 → 队伍配置」创建；命名后立即保存草稿，集满 3 人才显示在布阵页 A/B 队标签的「一键上阵」列表。
- 每个槽位保存 `general_uid / troops / troop_type / inherent_skill_uid / carried_skill_uids[2]`；等级、进阶、加点、典藏动态等在应用队伍时读取当前 `general_data.json`，不会复制进队伍文件。
- 文件随 GitHub 和 zip 更新分发。下载更新时以本机为准：规范化名称相同的队伍保留本机版本，远端仅补入本机没有的队伍名称。
- PC 发布前运行 `tools/sync_team_data.py`：同样以本机同名版本优先，并把远端非同名队伍补入本机文件，再按现有流程提交、推送。
- 修改和删除只影响当前设备；重命名相当于新的合并名称，不会自动删除其他端的旧名称。文件没有修订历史、墓碑或设备确认清单。
- 合并只校验 JSON 结构，不因另一端缺少武将或战法引用而丢弃条目；当前端无法展示或应用时给出原因。

## 战法拓印（tuo_skills.json / tuo_skill_config.json，v5.18；v5.22 本地化）

- 入口：战法库「隐/显」按钮下方的「战法拓印」；弹窗动态槽位——已拓印战法框 + 底部一个空框（初始无拓印时只有空框），点空框进选择页，只能选武将自带战法（`inherent_skill_id` + `inherent_skill_options`，含多选一候选）；正文可滚动，拓印/更换后视图停留在目标框位置，点已拓框可看战法详情（v5.22）。
- 拓版规则与库内手工先例 `tuo_zhen_e_fang_ju`「拓·镇扼防拒」一致（其 notes：拓版系数 b = 母本 b + 100，a、c 不变）：递归整棵条目树，凡同时含字符串 `attribute` 与数值 `b` 的缩放对象一律 b +100；id 为 `tuo_<母本id>`，名字为「拓·母本名」。
- 槽位语义：空框拓印追加第一个空位（满 8 拒绝）；已拓框右侧「更换」覆盖该槽（旧条目连同元数据一并移除）；不提供删除；同母本不可重复拓印。
- 快照语义：拓版是母本的深拷贝，母本后续更新（含战法重做、数值调整）不会自动同步到已拓印条目。
- **携带限制（v5.22）**：武将不能携带自己自带战法的拓版（如拓·威武并昭对 SP马超不可携带，其他武将照常）；服务端 `build_battle_config` 拒绝 + 选技弹窗置灰（「自己的拓印战法不可携带」）双重把关；兵种/阵法类与自带规则一致豁免。
- **纯本地数据（v5.22）**：两文件不再进 git、不进更新包（make_zip 显式排除）、更新换码时整文件保留本地版（与 general_data.json 同待遇）；新环境缺失按空库、首次拓印自动落盘；写盘带文件锁与原子写（`.lock` / `.tmp` 已 gitignore）。

## 装备库藏（equipment_catalog.json / equipment_skills.json / equipment_skill_defs.json / equipment_data.json，v5.33）

- **入口与玩法**：网页端顶栏「库藏」（「战法库」之后）内含「装备库」与「装备铸造」两个子页。装备分凡品 / 精品 / 上品 / 珍品四档（品质色 `#b9c0c8` / `#5aa7e6` / `#b07cf0` / `#e8a13a`），带属性加成与特技；武将可穿戴（一将每类一件、一件一人，同类型自动顶替），穿戴后属性与已实装特技参与对战。锻造：四类型各一个锻造位，空位必定成功，已有装备按本次失败概率（1% 起逐次翻倍、封顶 50%）判定，失败即损毁并清位；珍品可反复重锻（属性幅度三档 + 特技四档判定）；容量 300，满时拒绝首次锻造。接口 `GET/POST /api/equipment`（forge / set-forge-slot / equip / unequip / discard 五 action）。
- **哪些随库、哪个不提交**：`equipment_catalog.json`（目录与锻造参数）、`equipment_skills.json`（107 条特技元数据）、`equipment_skill_defs.json`（特技引擎定义，首批 5 个 PASSIVE）三份**随库分发**，更新照常覆盖；`equipment_data.json`（装备实例 / 锻造位 / 锻造计数）为**纯本地文件**——不进 git、不进更新包、更新换码时整文件保留本地版（与 general_data.json 同待遇）；新环境缺失按空库、首次锻造自动落盘；写盘带文件锁与原子写（`.lock` / `.tmp` 已 gitignore）。保护清单三处同步（`app_update.py` 的 `PROTECTED_FILES`、安卓 `MainActivity.kt` 的 `PROTECT_FILES`、仓库根与 `battle_arena/` 两份 `.gitignore`），详见 `Guide/维护注意事项.md`。
- **参考全表（导出参考、不参与程序读取）**：装备目录与特技的人类可读全表在 `Guide/装备/装备清单.xlsx`（145 行四个工作表：武器 / 防具 / 坐骑 / 宝物，各表按 珍品 → 上品 → 精品 → 凡品 排序，序号在 防具 → 武器 → 宝物 → 坐骑 之间连续，含专属特技与备注）与 `Guide/装备/特技列表.xlsx`（107 条：部位 / 评级 / 类别 / 适配装备 / 来源 / 效果 / 是否实装）；机读数据仍以 `equipment_catalog.json` / `equipment_skills.json` 为准，两份表格是导出的参考，不参与程序读取。
- **实装范围**：v5.35 起实装 106 条——静态属性类 16 个（蛮力 / 石肤 / 幽影 / 符咒 / 平衡 / 沉重 / 迅疾 / 雄姿 / 倔强 / 嘶风 / 利爪 / 无畏 / 轻盈 / 明朗 / 学识 / 幸运；v5.35 起走 batch6 引擎定义，属性加成在战前装备阶段按状态施加）+ 引擎定义 90 个（v5.33 首批 5 个：疾驰 / 突进 / 护主 / 出奇 = 战斗前 2 回合对应属性 +25，活力 = 统率 +5%；v5.34 新增 56 个；v5.35 新增 29 个，见上表 batch6..11 六个文件）。唯一未实装：「好学」（战斗外机制）：界面上标「未实装」、不进战斗，留档见 `Guide/暂未实现部分/三战官方战法暂未实现机制.md`「装备特技」一节。
- **战斗接入与兼容**：`build_battle_config` 保持面板白值，把每件装备的六维加成清单（`equipment_loadout`）传给 builder——v5.35 装备阶段在被动之后、缘分之前逐件施加属性状态并出三句战报（「X 因为 装备名 的作用，…」「X 获得 装备名 的【特技】」「X 发动特技【特技】，…」，装备白值不再被兵种适性 / 仙人 ×1.3 缩放；详情页显示用的 `equipment.items_attribute_bonuses` 合计口径不变）；已实装特技写入 `general_config["equipment_skills"]` 并注入当局 `skill_library`（只取 `equipment_skill_defs.json` 与 `equipment_skill_defs_batch2..11.json` 合并后实际存在的 id；引擎 `SkillSlot` 的 `EQUIPMENT_1..8` 共 8 个装备槽，不计携带上限、不参与同队同名战法与拓印校验，触发豁免伪报，威慑只封武将战法；持有者处于破坏状态时其全部装备特技暂被禁用、净化后自动恢复；装备来源的增益不可驱散；单将同时生效上限 `MAX_EQUIPMENT_SKILLS = 8`）；`data/equipment_skills.json` 缺失时降级为空（静态属性不合计、引擎特技不收集）；**无装备数据文件或无人穿戴时，战斗输出与改前逐字节一致**（v5.34 重跑 7 组基线对比全部 IDENTICAL）。

## 战法展示配置

`skill_config.json` 与 `skills.json` / `test_skills.json` 分离，专门维护网页端的
中文介绍和标签。网页端优先读取这里的 `description` 和 `tags`；战法 JSON 内的旧
`description` 仅作为缺失配置时的兼容回退，战法效果仍以战法 JSON 为准。

```json
{
  "schema_version": 1,
  "skills": {
    "two_phase_strike": {
      "description": "准备1回合：……",
      "tags": {
        "effect": ["伤害", "控制"],
        "damage_type": ["兵刃"],
        "damage_state": [],
        "target": ["敌军"],
        "scope": ["全体"],
        "control": ["缴械"],
        "buff": [],
        "debuff": []
      }
    }
  }
}
```

标签分类固定为：作用 `effect`、伤害类别 `damage_type`、状态类伤害
`damage_state`、目标种类 `target`、数量 `scope`、控制内容 `control`、增益
`buff`、减益 `debuff`。未展开的战法条目显示标签；展开后显示 `description`。

## 状态可移除性（removable）

战法施加的每个状态都可以写 `removable: true/false`；**省略时的默认值按战法自身类型推导**
（`ACTIVE` / `ASSAULT` / `COMMAND` → `true`；`TROOP` / `FORMATION` / `PASSIVE` → `false`；
装备 / 缘分 / 来源未知 → `false`）。当前数据已把推导结果显式写入 JSON，便于审阅。

- `removable: false` 一票否决：驱散/净化/转移都不能移除；
- `removable` 是**状态实例自身的字段**（施加时写入，刷新时保留；`STATE_APPLIED` 事件的 payload 里可直接看到）；
- **驱散**（`dispel`）只作用于增益，**净化**（`cleanse`）只作用于减益；无正负分类的状态两者都不作用；
- 驱散/净化按等级判定：施放者类型 ≥ 状态来源类型（主动/突击 < 指挥 < 兵种 < 阵法 < 被动）；
- 特殊状态：捕获不可被驱散/净化；破坏、伪报、威慑按普通状态规则（`removable` + 施放者等级）判定；
- 状态转移（雁行阵）不受等级限制，但同样受 `removable` 与缘分限制；
- `transition_states`（旧写法 `own_states` / `remove_states`）已于 v4.81 退役：写了直接报错（主库零用量）；预备形态的转换由引擎在 `convert_round` 自动完成，不需要该键。

> **测试分类不提供兼容承诺**：`test_generals.json` / `test_skills.json` 只是验证机制的临时夹具；
> 与规则冲突时直接删除旧条目并按新规则新建，不写迁移代码、不加兼容分支。
> 只有【三战】分类（`generals.json` / `skills.json` / `general_config.json` / `skill_config.json`）需要维护与向后兼容。



武将库与战法库网页端按「三战 / 自定义 / 测试」分区展示（v4.64：自创条目从三战拆出，带金色三角折叠，状态存浏览器 localStorage）：

| 分组 | 文件 | 内容 | 判定方式 |
|---|---|---|---|
| 三战 | `generals.json` / `skills.json` | 三战官方批次与皇马枪（SP马超、SP皇甫嵩、许攸）、富贵骑（SP荀彧、SP郭嘉、贾诩）、三战武将表批次等（config 未标记 `library_group` 的全部） | 直接维护 `data/` 对应文件 |
| 自定义 | main 文件的条目 + 两个 config 里的 `library_group: "custom"` 标记 | EX吕布、EX陈宫、EX高顺、EX赵云 + 自带战法辕门射戟/明策连环/治军严明/七进七出 + 并州突骑、追亡夺气、穷追猛打 + ST马超 / ST神吕布 / ST典韦 / ST马岱 / ST卫瓘 / ST孙坚 / ST于禁 / 刘宏 / 马超等 v5.35 批次 + ST曹彰（v5.39，自带五兵之烈）+ 刘秀（v5.39，自带大陨石术；2026-12-29 用户裁决改归自定义组）+ 虎踞零陵 / 因粮于敌（v5.41，slgsim 查无）（共 14 武将 / 22 战法） | config 条目写 `"library_group": "custom"` 且 `"source_title": "自定义"`（v4.65：写在 skill_config.json / general_config.json，不再写库文件） |
| 测试 | `test_generals.json` / `test_skills.json` | 其余所有示例武将 / 战法 | 直接维护 `data/` 对应文件 |

规则：

- 主库武将使用显式键（`sp_ma_chao`、`sp_xun_yu` 等）；同名副本（示例队伍内联或 `base` 派生）会被去重，不会出现在任一库；
- 主库战法按显式 ID 保留；同名但定义不同的副本（例如示例里的另一种“当锋摧决”）保留在测试库；
- 每份文件顶层带 `library_group: {"id": "main"|"test", "label": "三战"|"测试"}`，网页端据此分组并决定编辑写回哪个文件；
- v4.65：元数据迁入 config——战法的 `description`/`source`/`sources`/`source_title`/`library_group` 写 skill_config.json（战法条目只留战斗作用字段；`notes`/`influence_notes` 仍在条目）；武将的 `description`/`source`/`source_title`/`origin`/`library_key`/`inherent_skill_name`/`library_group` 写 general_config.json（武将条目只留战斗作用字段与 `name_duplicate_count`）。config 优先，库条目旧字段作为测试库/未迁移条目的回退；`library_group` 只能取 main/custom/test 之一，非法值回退所属文件组；立绘选择自 v5.41 起写本地 general_data.json 的 `image`（不再随库；随库 config 残留的旧 image 键读侧忽略、不回落，展示只由 data 的 image 与推导决定）；
- `generals.json` / `test_generals.json` 只保存基础资料（v4.65 后主库条目只留战斗作用字段）：`name`、`base_attributes`、`growth`、`aptitudes`、`command_cost`、`faction`、`inherent_skill`、`carried_skills`、`star`、`name_duplicate_count` 等（测试库条目仍带 `image`/`description`/来源字段，作回退）；
- `general_data.json` 保存对战状态（v4.98 起本地）：等级 `level`、进阶 `advancement`、已分配自由点 `allocated_attributes`、典藏皮肤参数 `collection_skin`、动态皮肤参数 `dynamic_skin`、选用兵种 `troop_type`、部署位置 `position`、默认兵力 `troops`、士气 `morale`、兵种宝物 `troop_treasure` + `troop_treasure_slot`（v4.54：骑/盾/弓/枪之一 + 槽位 0/1，每名武将至多一件，使对应兵种适性提升一级、上限 S）、自带选择 `inherent_skill_choice`（v4.74）、展示立绘地址 `image`（v5.41 迁入本地，为空时按本机典藏标记与立绘文件推导默认展示）；六维 `total_attributes` 不落盘（读取时现算）；
- 当前所有武将 `star` 为 5；星级范围 3–5，进阶数不能超过星级；网页端每次只能点下一个进阶圆圈，等级只能增加；
- 自由属性点：10/20/30/40/50 级各获得 10 点（1 级不发放），每进阶 1 次额外获得 10 点；激活典藏皮肤 / 动态皮肤再各获得 10 点；已分配点记录在 `general_data.json`（v4.98 本地）；
- **v5.38**：典藏 / 动态除了各 +10 自由点，还各按 +1 次进阶计入**有效进阶数**（= 进阶数 + 典藏 +1 + 动态 +1，上限 7）——只用于进阶增伤 / 进阶减伤与治疗加成（× (1 + n×0.02)）；战法加成数组的 `ADVANCEMENT` 来源与自由属性点规则不变，`advancement_stars` 本身仍 0–5；
- 典藏/动态皮肤参数为单向开关（详情页「典」「动」按钮点亮后不可取消）：激活典藏时立绘优先切为典藏（无典藏且动态未点亮时切原皮）；典藏或动态任一点亮后，立绘管理页不能切换回原皮（可切换典藏/其他皮肤）；详情页「重置」是唯一熄灭入口，会同时清空等级/进阶/自由点并把立绘切回原皮（无原皮文件时保持当前立绘）；
- `arena_*` 增减伤状态支持可选 `damage_type`（`WEAPON` / `STRATEGY`）；不写表示对所有伤害生效，写了就只在对应伤害类型结算时参与；
- 触发器 damage 动作支持 `damage_type: "MATCH_INCOMING"`（溯江摇橹）：反击伤害类型沿用触发事件的受击类型；受击类型不是兵刃/谋略时不反击；
- `normal_attack` 动作支持可选 `attacker`（目标模式字符串，垂心万物）：以该模式解析的单位为攻击者发动一次额外普攻；解析失败或攻击者处于缴械/震慑时视为尝试失败，不产生攻击；
- `arena_activation_up` 状态动作支持可选 `skip_prepare_chance`（0-1，锦囊妙计）：持有者施放自带准备战法那一刻按此概率跳过准备、立即完整结算；主将/副将差异用 owner_position 双写触发器表达；
- 触发条件支持 `commander_aptitude`（S/A/B/C，虚实奇谋）：我军主将当前兵种适性等于指定等级时触发；
- 战前发动阶段由战法类型决定（被动→阵法→兵种→指挥），**不支持阶段覆盖**（`pre_battle_stage` 已废弃会报错）：兵种写 `type: TROOP`+`required_troop_type`+`special_troop_id`（解烦卫=枪兵），被动写 `type: PASSIVE`（太平道法）；战前效果一律写 `PRE_BATTLE_SKILL`；
- 2026-11-17 新能力：目标 criterion 新增 `BUFF_COUNT`（增益状态最多单体，含不可驱散增益计入数量）与目标模式 `SINGLE_ENEMY_COMMANDER`（敌军主将）；`dispel.max` 支持 `[最小, 最大]` 区间（随机取数量）；`remove_state` 支持 `count`（按施加序移除 N 个实例）与 `stack_group` 过滤；`repeat` 支持 `iteration_chance`（每轮独立判定，失败即终止）与 `iteration_chance_decay`（v4.63，每成功一轮后判定概率减该值；衰减模式下概率只在循环开始求值一次，穷追猛打口径）；`conditional` 分支支持 `has_stack_state`+`state_layers_min`+`stack_group`（状态实例数下限）；
- **通用特殊状态框架**（2026-11-17）：`skills.json` 顶层 `special_states` 段（与 `skill_library` 平级）定义特殊命名状态——状态名与功能解绑，效果以 JSON 效果列表配置、随时可改。定义形如 `{"状态ID": {"name": 名称, "side": "buff"/"debuff", "effects": [...], "rate"/"rate_scaling"/"rate_cap"/"rate_floor" 可选缺省, "settle_mode": "remove"(缺省)/"keep"(v4.79)}}`；效果原语 `kind`：`damage_taken_up` / `damage_dealt_up`（`rate` + 可选 `damage_type`，与 arena 增减伤同池线性叠加）、`damage_rate_taken_up`（v4.79 虎嗔口径：持有者受到伤害时**伤害率 + rate**——与伤害率加减再乘会心/增减伤，不进增减伤池；缺省不限类型、无属性伤害同样生效；层数实时读，虎嗔自身结算也被放大）、`attribute_up`（`rate` + `attribute` ALL/单属性）、`action_start_damage`（持有者行动开始按层求和结算一次伤害；`settle_mode: keep` 时只结算未结算层并打标记、不移除——虎嗔口径）、`control`（`control_type`: `DISARM`/`STUN`/`HEALING_BAN`/`SILENCE`，生效即禁用）、`immunity`（`immune_state` 多值，免疫列表内状态的新施加）、`received_recovery_up`（`rate`，受到治疗提升）、`healing_transfer`（`transfer_rate` + `transfer_target` 模式（SELF=施加者，多值），治疗按比例转移给目标）、`damage_received_down`（`rate` + `damage_type` 支持 `NORMAL_ATTACK` 按普攻来源过滤，受到伤害降低）、`activation_rate_up`（`rate` + `skill_type`/`skill_slot` 过滤，战法发动率提升）、`pierce_on_damage`（`chance`+`chance_scaling_*` 判定时实时 + `rate`+`rate_scaling_*` 施加时冻结，造成伤害按次掷骰附带破阵）。定义支持内联效果级缩放 `rate_scaling_attribute`/`rate_scaling_a/b/c`（与 `chance_scaling_*`），施加时按施加者属性冻结幅度；定义支持 `convert_to`+`convert_round`（可选 `convert_duration`）状态转化（持有者行动开始达到回合时移除并施加目标状态，效果按当前属性重新冻结；藏器→择时）。已实现：藏器待时（藏器→择时完整链路）。施加用普通 state 动作（`state_id` 指向特殊状态），`stack_mode: instance` 线性叠层；动作 `rate`（施加时冻结后）覆盖定义幅度，`rate_kind` 指定只覆盖某 kind。v4.87 新增定义键 `first_layer_snapshot`（布尔，仅龙胆用）：施加时首层按目标当时实时属性 × 有效 rate 换算固定增量（`SpecialStateEffect.fixed_deltas`，引擎 attribute_up 分支逐属性查表相加），并写入隐藏记录状态 `<state_id>_first_mark`（`snapshot_deltas` 存值、effects 空、不渲染战报）整场；后续层一律复制记录值（清空后再获得仍读记录）。内置缺省：`chang_yan`（长焰）、`long_dan`（龙胆）、`hu_chen`（虎嗔，v4.79 重做：伤害率提高 + keep 结算），数据段同名 ID 覆盖；已迁移：江天长焰、将门虎女、七进七出（龙胆从 4×`runtime_attribute_bonus` 改为 `long_dan` 实例）；
- **恐惧与队伍文件批次新键**（2026-12-07 v4.92、2026-12-12 v4.96）：恐惧 `fear`——压制持有者一切初始概率 < 1.0 的主动效果，每次尝试发动时按 `effect_chance` 掷骰；`duel` 决斗动作（天下无双）；分支条件键 `owner_gender` / `target_position` / `target_troops_ratio_above` / `team_commander_names` / `enemy_state_holders_min` / `team_factions_all_distinct` / `owner_skills_have_commander_effect`；状态键 `round_decay`（arena 增减伤逐回合递减）、`share_weapon_reduction`（分担的兵刃伤害额外降低）、`heal_coefficient_scaling`（急救 / 休整治疗系数缩放）、`block_probability`（缴械每次普攻的拦截概率）；`repeat` 的 `iteration_rate_growth`（逐击递增伤害率）与 `iteration_index_min`（轮序门槛）。详见 `docs/CUSTOM_SKILLS.md` 8.x；
- **虎嗔重做**（2026-12-04，v4.79 用户逐条口径）：持有者受到伤害时伤害率 +30%/层（与伤害率**加减**——100% 兵刃两层变 160%，再照常乘会心/增减伤；不限类型，无属性伤害同样生效）；行动开始只结算未结算层（求和打一次）、打标记、不移除（已结算层后续行动不再伤害）；持续到战斗结束（`duration: 99`）；叠满三层立即结算 = 伤害率 0.6 + 虎嗔 0.9 = **150% 一击**（将门虎女叠满触发器写 `damage coefficient 0.6`，管线再加 90%）+ 震慑 1 回合 + 关银屏 8% 兵刃增伤 + 移除全部虎嗔。`duration: N` 的层从施加起跨持有者 N+1 次行动才到期（实测）；
- **铁索连环传递伤害改无来源**（2026-12-04，v4.79 用户口径）：施加者阵亡后反馈照常（修复浸泡 2 次的 `InvalidDamageParticipantError` 崩溃）。数值只走目标侧：受到伤害增减、目标进阶减伤、浮动、警戒/分担/延后、抵御照常；施加者侧全部不参与（会心/必中/看破/破阵/进阶增伤/保底/克制/士气/虚弱/造成伤害增减/倒戈攻心）；不可规避；两类伤害触发器都不派发；累计量账本双方都不记；**统计仍计入施加者（战报总结按 payload `credit_owner` 归名）与来源战法**；战报行文案用户逐字给定（见 `docs/CUSTOM_SKILLS.md` 5.2.1）。指挥来源的链随 provider 失效停止反馈、主动来源（连环计）照常；
- **状态幅度下限 `rate_floor`**（2026-12-04，v4.79）：与 `rate_cap` 对称，最终幅度 = `rate` × 缩放 + 来源加成后**先夹下限、再夹上限**，最后 clamp [0,1]；`rate_floor > rate_cap` 解析报错；JSON 动作路径与引擎原生路径（`apply_states`/`effects`）行为一致；傲睨王侯破绽叠满后的受伤增加写 `rate_floor: 0.15`（此前 `floor` 是死键，v4.78 报错后移除）；
- **两条执行路径第二轮止血**（2026-12-05，v4.80，2026-12-04 只读审计 + 用户逐条确认）：原生守卫补 4 条——施加刚毅/明策（双重掷骰）、对无 `rate` 参数的状态（倒戈/群攻/奸雄/会心/特殊状态等；增减伤/发动率/破阵与铁索 `rate_scaling` 放行）写 `rate_scaling`/`rate_cap`/`rate_floor`、持续伤害条目写旧通道 `scaling`/`output_scaling`（跳伤系数两条路径都不再按属性缩放）、抵御/警戒以外的 `uses`；动作侧修 3 处——`state` 动作只写 `rate_cap` 也执行上限（此前不生效）、动作施加铁索时 `rate_scaling` 只进反馈因子（此前把倍率乘进 `ratio` 又乘 `ratio_factor` 双重放大）、`dispel`/`cleanse` 动作支持 `target`（此前写了被丢弃、作用对象退化成施法者自己）；`state` 动作写 `scaling`/`output_scaling` 报错（此前静默忽略）。数据修正：枪舞如风（张苞）按描述改 `group`（我军群体 **2-3 人**）+ 抵御 `uses: 2`——此前 `uses` 只对警戒生效，"2 次抵御"一直按 1 次结算；两个战法库对全部新守卫 0 命中。
- **刚勇无前 + 击其惰归与 uses 通用化**（2026-12-05，v4.82，用户逐条确认）：①`uses`（生效次数）扩展——增减伤八向 / 最终四向 / 会心 / 奇谋状态可写（新文件 `state_uses.py`：账本按 owner+state+来源战法，每笔伤害结算后扣 1、incoming 族按 damage_type 匹配扣、扣尽走 lifecycle.remove 移除并清账本；重施=按最新值重置；抵御/警戒维持引擎次数通道；其它状态族消费点未实装写了报错）；②新特殊状态原语两个——`track_damage_taken`（持有者受击累计实际损兵进账本，施加/刷新清零重记）与 `action_start_damage_branch`（行动开始读累计：≥ threshold_ratio×最大兵力 → 治疗 heal_coefficient×heal_attribute + 施加 buff_state；否则对敌军全体 fallback 伤害；结算后自移除）；③新战法【刚勇无前】gang_yong_wu_qian（被动：受兵刃伤害 → 会心 +20%（critical effect_chance）+ 下一击增伤 65%（arena_outgoing_up `uses:1`）；duration 1、重复受伤刷新；DAMAGE_RECEIVED 必须显式 `subject_side: SELF`——缺省不筛主体，库内全部既有条目都显式写了）与【击其惰归】ji_qi_tuo_gui（主动 40%：施加记录状态，下次行动开始按受伤 ≥ 20% 最大兵力分支——治疗 296%×统率 + 谋略减伤 25%（统率缩放 a250/b350/c1 封顶 50%）持续 1 回合 / 否则敌军全体兵刃 154%）。验证：全量 1330 用例仅 4 个既有失败；冒烟 40 种子击其惰归两分支均有活动（治疗 7645 / 假分支全体伤害）、刚勇无前触发 89 次（增益型不直接造伤）。
- **新武将 ST马超 + 血溅黄砂 + 先驱突击**（2026-12-06，v4.86，custom 分组 6 武将/10 战法——用户批准扩组）：st_ma_chao（群/统御 7/骑S盾B弓C枪S器械C/star 5/自带血溅黄砂）。①血溅黄砂 st_xue_jian_huang_sha（被动静态，奇兵间道同构）：自施计穷 silence（duration 99 removable false——「无法发动主动战法」官方同义口径；自施 debuff 来源为友军、不过己方刚毅/洞察（gang_yi_integration 敌军来源限定））+ arena_outgoing_up rate 1.2 damage_type WEAPON（duration 99 removable false——被动代价类不可驱散，防驱散白嫖）。②先驱突击 st_xian_qu_tu_ji（指挥，国之桢干同构）：PRE_BATTLE_SKILL 三动作——first_strike / combo / attribute ATTACK flat 30，各 duration 3 removable true（「战斗前3回合」= 持有者第 4 回合行动开始时到期，奇兵间道口径）。引擎与 special_states 零改动；parity 金样 regen 3210 条（+100：新战法×2 阵容×50 种子）。
- **换执行者战报句式**（2026-12-05，v4.85，用户口径）：`group + target_as_actor` 执行者 ≠ 战法携带者时，伤害/被抵御/治疗战报行改为「因为{携带者}的【{战法}】的作用，{执行者}对 {目标} 造成 {n} 点兵力伤害（剩余 {r}）」等（`report.py` 独改；执行者=携带者保持原句式；两队同带同一战法时归属与执行者同队的携带者；查不到携带者回退旧句式）。同轮诊断：刘宏汉弓桃园伤害暴涨 = 操权御衡逐目标治疗溢出喂满 `heal_overflow`（实测伤害率 0.7→2.47）——两战法按描述正确执行的组合强度，用户确认维持现状。
- **操权御衡结构重构**（2026-12-05，v4.84，用户提议三点、评估确认后实施）：①conditional 分支条件新增 `min_round`/`max_round`（与触发器级同口径：min 含下界、max 含上界；`conditions` 简单形式与 `branches` 分支两处同时可用）；②`steal.target` 支持数组目标——与 `group` 同原语（条目 `{"target", "count", "priority_names"}` 各自选人后按声明顺序拼接、不去重）。数据：cao_quan_yu_heng 触发器 3→2——前 3 回合/第 4 回合两条 steal 触发器合并为一条 conditional（`max_round: 3` 回退分支 + `min_round: 4` `overrides {"1": {"chance": 0.1, "fail_chance": 0.3}}`），友军/敌军两 steal 合并数组目标 `[FIXED_ALL_ENEMIES, FIXED_ALL_TEAM]`，惩罚攻击外包判定门 conditional（`iterate: TRIGGER_TARGET` + `side: ENEMY`——友军失败不惩罚，描述原文口径）；主将触发器独立不动。行为：前 3 回合同种子逐事件一致（20/20）；第 4 回合起唯一差异 = 友军偷取失败也先掷一次 `fail_chance` 才进判定门（语义等价、随机流偏移，有意留档）。
- **统一执行路径**（2026-12-05，v4.81，用户确认口径后实施）：原生简写（`damage`/`apply_states`/`recovery`/`effects`/`prepare_effects` + 顶层 `dispel`/`cleanse`）构建期翻译成动作、`ActionExecutor` 唯一执行，被动/指挥战前静态效果经 `pre_battle_actions.py` 闸门改道（发动判定与目标选择仍由引擎完成）；`transition_states`（旧名 `own_states`/`remove_states`）与状态条目旧通道 `scaling`/`output_scaling` 退役报错；`rate` 缩放族口径修订——作用于 `spec.rate` 能落进运行参数的状态（增减伤/发动率/破阵/警戒/倒戈/会心/群攻/奸雄/转移/受疗/伤害分担 + 特殊状态由定义接收），原生与动作两条写法一致生效（v4.80 审计的 8 处静默差异全部关闭）；`dispel`/`cleanse` 的 `max` 区间 `[2,4]` 修复（此前恒解析为 1，追亡夺气“移除 2-4 个”一直按 1 个移除）。数据修正：草船借箭 `first_aid` 条目删除死键 `rate_scaling`/`rate_cap`（幅度键是 `heal_coefficient`，两键从未生效，行为不变）。
- **支撑能力批次**（2026-11-17）：①`immunity` 通用免疫状态：`{"state_id": "immunity", "immune_state": "silence,disarm"（数组/逗号/单值多选一）}`，拦截列表内状态的**新施加**（模仿刚毅拦截；不做已有净化）；②`heal_transfer` 治疗转移状态：`{"state_id": "heal_transfer", "rate": 0.26, "transfer_target": "SELF"}`（持有者受到的治疗按比例转移给冻结目标；转移部分走完整治疗管线、受转移目标禁疗/伤兵池约束、防递归）；③`runtime_received_recovery_bonus`（受到治疗提升）开放 JSON 入口（`rate` 必填）；④`heal_by_damage` 动作：`{"type": "heal_by_damage", "ratio": 0.3, "ratio_scaling": {...}, "target": "SELF"}` 按最近一次 `damage` 动作实际伤害（无则回退触发事件 payload `damage`）的百分比治疗；⑤触发条件 `source_is_highest_attribute: "ATTACK"`（事件主体是己方该属性最高的存活单位）；⑥conditional 分支 `owner_names: [名字...]`（施法者名字匹配，飞熊军董卓统领特判）；⑦遇袭=行动滞后最后行动、先攻=率先行动、双持按正常速度判定（引擎 `ActionOrderSystem` 既有实现，本轮补测试锁定）；已接入：飞熊军（受疗提升 16%/董卓 20%）、移花接木（受疗提升 18% + 敌军治疗 26% 转移）、非攻制胜（武力最高者兵刃伤害治疗兵力最低 20%）、锦帆军（已溃逃目标 110% 兵刃 + 恢复伤害量 30%）、先登死士（免疫遇袭）、刚柔并济（免疫禁疗）；
- `AttributeScaling` 的 `a` 支持小数（2026-11-17 起不再向上取整；历史整数 a 行为不变）；
- 阵法/兵种效果用 `PRE_BATTLE_SKILL` 触发器（阵法/兵种发动时机，早于指挥阶段）；`BATTLE_START` 是全部战前阶段结束之后，仅用于其他战法；
- 战报提示（2026-11-16）：战前准备、大回合开始、武将行动开始时，战法发动会先打印 `X 发动了【战法名】`（同回合同战法去重）；纯触发器战法只在触发器真正触发时打印，静态效果类战法在战前准备阶段打印；
- 触发器事件选择（2026-11-16 口径）：“每回合/回合开始/第 N 回合”类效果用 `ACTION_START_SKILLS`（携带者行动开始时，状态类效果之后；同类按 被动→阵法→兵种→指挥 排序）；仅“战斗回合开始/第 N 个战斗回合”用 `ROUND_START`；
- `jin_nang`（锦囊，锦囊妙计）：指挥战法在战前准备以 `apply_states` 施加给全队（`target: FIXED_ALL_TEAM`）；持有者行动开始按 `trigger_chance_odd`/`trigger_chance_even` 判定（`chance_scaling` 按**状态来源**智力缩放并冻结），触发后获得自带主动战法发动率提高，并在发动成功进入准备后再按 `skip_prepare_chance` 判定跳过；来源为主将时额外治疗兵力最低单体（`heal_coefficient`、`heal_attribute`，取来源智力——v4.78 修复：原生 `apply_states` 路径的来源智力快照此前恒为 0）且跳过概率用 `commander_skip_prepare_chance`；
- 触发条件支持 `source_skill_self: true`（水淹七军/枪舞如风）：仅当被发动/开始准备的战法是触发器所属战法本身时触发（递进类战法锚定“施放本战法”）；
- **回合范围条件与触发器层级校验**（2026-11-25）：`min_round` / `max_round` 写在 `conditions` 里；新增 `round_step`（与 `min_round` 搭配，从 min_round 起每 N 回合触发一次，以寡敌众第 2/4/6 回合 = `{"min_round": 2, "max_round": 6, "round_step": 2}`）；触发器**顶层**写未知字段（含回合字段）直接报错——此前静默忽略，将门虎女 / 以寡敌众 / 鱼鳞阵 / 非攻制胜的回合限制曾因此失效；
- **原生写法的能力边界**（2026-12-03，v4.78）：`damage` / `apply_states` / `recovery` / `effects` / `prepare_effects` 只支持简单效果；状态叠加（`stack_mode` / `max_stacks`）、多候选（`state_ids`）、`transfer_target`、逐目标条件（`target_names` / `target_attribute_below_actor` / `admission_group` / `bonus`）、`rate_count`、治疗率公式、伤害附加键、属性差缩放、带内联缩放的特殊状态，只有 `actions` / `triggers` 的 `state` / `damage` / `recovery` 动作执行——写进原生字段解析期报错（此前静默忽略）；`removable` 在原生写法里不读取（按战法类型推导，写不一致的值报错）；状态 / 治疗条目未知键报错（状态条目上的 `stack_group` 没有消费者）。同批入库修正：将门虎女 128% 伤害与虎嗔改写为同一个 `group` 动作（原生路径不执行叠加、从不派发叠满触发；叠满触发器补 `actor_side: SELF` 与结算后移除虎嗔）；清除三处死键（傲睨王侯受伤增加的 `floor`、经天纬地 / 先登死士状态条目上的 `stack_group`）。**v4.81 起统一执行路径落地，本条“只有动作路径执行”的边界已取消**——原生简写构建期翻译成动作，两种写法行为一致；仍报错的只剩状态条目旧通道缩放、`transition_states`、`rate` 进不了参数的状态写 rate 族、越界 `uses` 与 `chain_link` 的 cap/floor。详见 `docs/CUSTOM_SKILLS.md` 6.2.1；
- **会心 / 奇谋**（2026-11-25 口径）：`effect_chance` = 触发概率（"提高友军 6% 会心"写 `effect_chance: 0.06`，多实例概率相加；锦帆军曾误写 `rate` 导致 100% 触发、普攻伤害翻倍）；`rate` = 会心伤害加成增量，叠在基础 +100% 之上（锦帆百翎"提高 30% 会心伤害"即 `rate: 0.3`）；多会心并存加成相加且基础只计一次；"友军"不含施加者自己（`FIXED_ALL_ALLIES` / `CHOOSE_N_RANDOM_ALLIES`）；
- **部队类“全体普攻触发”写法**（2026-11-25，锦帆军口径）：`NORMAL_ATTACK_AFTER` + `conditions.subject_side: "TEAM"` + `use_source_as_actor: true`——全队成员的普攻都触发，且动作执行者 = 发动普攻的单位（`owner_names` 判定普攻者、`heal_by_damage` 的 SELF = 普攻者、缩放按普攻者属性冻结）；缺 `use_source_as_actor` 时动作始终由携带者执行；
- 战法发动 / 普通攻击触发事件按“动作 × 时机”命名，**主体缺省为自己**（2026-11-24）：`ACTIVE_SKILL_BEFORE/CAST/AFTER`、`ASSAULT_SKILL_BEFORE/CAST/AFTER`（发动 / 战法目标发布 / 效果结算完后）、`NORMAL_ATTACK_START/BEFORE/AFTER`（发动普攻 / 普攻目标发布 / 普攻命中后，被规避不算命中）；观察他人写 `subject_side`（ALLY/TEAM/ENEMY/ANY），`subject_position` 限主将 / 副将，主动与突击都要观察时 `event` 写数组；自己被普攻写 `subject_side: ANY` + `target_side: SELF`；旧事件名与条件字段 `subject_scope` / `source_owner` / `normal_attack_roles` 已退役（配置报错并提示新写法）；`PREPARE_SKILL_START` 仅拥有者本人开始准备时触发；
- **v5.14（2026-12-19）事件与伤害流程**：新增 `NORMAL_ATTACK_START`（发动普攻，目标选择前——`redirect_normal_attack` 只能挂它，挂在别的时机报错）与 `PREPARE_EFFECTS_FINISHED` / `PREPARE_STARTED` / `PREPARE_FINISHED`（准备前效果完成 / 开始准备 / 准备完成，仅拥有者本人）；`*_SKILL_CAST` 改为「战法目标发布」（目标确定后，`TRIGGER_TARGET` 是施放者）、`*_SKILL_AFTER` 对准备战法挪到正式效果之后、强制发动也派发目标发布；`NORMAL_ATTACK_BEFORE` 改为「普攻目标发布」（只观察）。目标选择优先级：普攻 混乱 > 嘲讽 > 锁定 > 随机（嘲讽覆盖锁定），战法 混乱 > 挑拨 > 锁定（只对随机敌军单体 / 群体生效）。库内改动只有陷阵突袭、天下无双两个触发器的事件名与其 notes；
- arena 增减伤状态 `requirement` 新增 `normal_attack`（2026-11-24，至柔动刚）：只对普通攻击来源的伤害生效（含连击第二击 / 额外普攻；突击、反击、持续伤害、战法伤害不匹配），全部 `arena_*` 增减伤状态支持（`inherit_skill` 仍仅 `arena_outgoing_up/down`）；`steal` 动作新增 `apply_type: "random"` + `apply_amounts: N`（每次执行从 `attributes` 随机抽取 N 种属性，缺省全部；缩放 / 持续 / 叠层照常，每次偷取独立实例）；受击触发里“偷伤害来源”写 `target: "TRIGGER_COUNTERPART"`；至柔动刚据此完整实现（敌我全体普攻伤害降低 35%、自身受到伤害时偷取伤害来源智/统/速随机一种、我军普攻后谋略伤害）；
- `group` 动作 `target` 支持数组条目 `[{"target": 模式, "count": 人数, "priority_names": [武将名...]}, ...]`（刀出如霆倒戈=固定自身+随机友军优先张苞）：每条独立选人后拼接，`priority_names` 同队存活者优先者必选；
- **目标数不足自动回落**（2026-11-16 口径）：群体（CHOOSE_N）/全体目标在符合条件的目标只剩更少人时，自动回落到存活数（如水淹七军打唯一存活敌军仍正常发动，只命中 1 人）；候选为 0 时按无目标处理；
- `gang_yi`（刚毅）状态：`rate` = 拦截/净化共用概率（`rate_scaling` 施加时冻结智力因子，虚实奇谋 0.35/1853 占位）。持有者被**敌军**施加负面状态时按概率判定一次（成功→施加失败；失败→照常生效且不再判定）；施加刚毅时对已有敌军负面逐个判定净化（**捕获不可净化**）；负面范围=控制（含伪报/捕获）+威慑+持续伤害及预备形态+遇袭+铁索+虎嗔/掠阵/枪舞标记/长焰+受伤提升/造成伤害降低类 arena 状态+负值属性修饰；刷新负面重新判定；来源为指挥/被动的刚毅被伪报压制后自动失效；
- `insight`（洞察）2026-11-15 改造：拦截新控制（白名单 9 态不变、100%）+ **施加时净化已有控制（100%）**；原“持有期压制已身控制”语义废除；伪报/威慑/捕获仍不在洞察范围；
- `conditional` 分支 `actor_position` 支持 `COMMANDER` / `NOT_COMMANDER`（威震华夏正式段位置分支；分支 `chance` 失败即终止，不落入下一分支；v5.15 起威震华夏的缴械 / 计穷改写为 state 自身 `chance` 逐目标各掷，不再用 `repeat` 壳的 `chance_all`）；
- `group` 动作 `target_count` 支持区间写法 `[最小, 最大]`（随机取人数，虚实奇谋刚毅 2-3 人）；
- 调整名单后必须重跑生成脚本，并同步 `battle_arena/web_data.py` 的 `LIBRARY_GROUPS`。

## 数据维护方式

`data/` 是正式数据源；样例只写队伍和 ID 引用，例如：

```json
{
  "teams": [
    {"team_id": "A", "generals": ["sp_ma_chao", "sp_huangfu_song", "xu_you"]},
    {"team_id": "B", "generals": ["sp_xun_yu", "sp_guo_jia", "jia_xu"]}
  ]
}
```

命令行 `load_config` 会合并 `generals.json`、`skills.json`、
`test_generals.json`、`test_skills.json`，且主库优先；修改 data 中的
武将/战法后，现有样例对战会直接使用新数据。

`tools/normalize_data.py` 仅用于从旧版 `samples/*.json` 一次性迁移数据：

```powershell
# 正常执行：data/ 已存在时只提示，不覆盖
python tools/normalize_data.py

# 仅旧版样例仍内嵌 general_library/skill_library 时使用；会覆盖 data/
python tools/normalize_data.py --force
```

不要在日常维护中运行 `--force`，否则会覆盖网页端或手工对 `data/` 的修改。

## ID 约定

### 战法

- 自定义战法优先保留原 `skill_library` 的键作为 ID。
- `TROOP` 和 `FORMATION` 也是 `skill_library` 中的普通自定义战法，不再有内置预设。
- 同一 ID 在多个示例中定义完全一致时合并，`sources` 记录全部来源。
- 同一 ID 但定义不同时，后出现的定义使用 `来源__原ID`（必要时追加序号）。
- 旧内置 14 个兵种战法 / 9 个阵法已物理删除；需要兵种/阵法效果时，
  直接在 `skill_library` 中定义 `type: "TROOP"` 或 `type: "FORMATION"`。

### 武将

- 全局唯一的武将库键保持原键（如 `my_shield_commander`）。
- 多个示例共用的模板键使用 `来源__键`：
  - `my_first_team__my_commander`
  - `wushuangqi__my_commander`
- 示例队伍里的内联武将使用 `来源__team{队序号}_{人序号}`，
  例如 `xiliang_vs_baima__team0_0`。
- `derived_from` 记录该武将来自哪个 `base` 模板；不要写回 `base` 字段，
  因为 `general_library` 禁止模板链。
- `library_key`、`origin`、`source`、`source_title`、`name_duplicate_count`
  是展示/追溯元数据，配置解析器会忽略它们。v4.65 起主库条目的这些字段
  （除 `name_duplicate_count`）移至 `skill_config.json` / `general_config.json`；v4.98 对战字段再迁 `general_data.json`
  （测试库条目仍保留在原处）；

## 数据示例

`generals.json`（基础资料）：

```json
{
  "schema_version": 1,
  "general_library": {
    "my_shield_commander": {
      "name": "自建·玄甲将军",
      "source": "custom_team_library",
      "origin": "library",
      "base_attributes": {
        "attack": 112.2,
        "defense": 86.7,
        "speed": 65.8,
        "intelligence": 66.5,
        "charisma": 58.1,
        "politics": 62.3
      },
      "growth": {
        "attack": 2.2,
        "defense": 1.7,
        "speed": 0.8,
        "intelligence": 1.5,
        "charisma": 1.1,
        "politics": 1.3
      },
      "star": 5,
      "aptitudes": {"SHIELD": "S", "CAVALRY": "A"},
      "command_cost": 7,
      "faction": "魏",
      "inherent_skill": "my_command_guard",
      "carried_skills": ["test_troop_shield", "test_formation_shield"],
      "image": null,
      "description": null
    }
  }
}
```

`general_config.json`（元数据，v4.98 只剩展示信息；v5.41 起不再携带 `image` 键）与 `general_data.json`（对战状态，本地）：

```json
{
  "schema_version": 2,
  "general_configs": {
    "my_shield_commander": {
      "description": null,
      "source": "test",
      "origin": "library",
      "library_key": "my_shield_commander"
    }
  }
}
```

```json
// general_data.json —— 对战状态（本地）
{
  "schema_version": 1,
  "general_data": {
    "my_shield_commander": {
      "level": 50,
      "advancement": 0,
      "allocated_attributes": {
        "attack": 0, "defense": 0, "speed": 0,
        "intelligence": 0, "charisma": 0, "politics": 0
      },
      "collection_skin": false,
      "dynamic_skin": false,
      "troop_type": "SHIELD",
      "troop_aptitude": null,
      "position": "COMMANDER",
      "troops": 3000,
      "morale": 100,
      "image": null
    }
  }
}
```

`skills.json`：

```json
{
  "schema_version": 1,
  "skill_library": {
    "my_weapon_active": {
      "name": "裂阵斩",
      "type": "ACTIVE",
      "activation_chance": 0.4,
      "target": "FIXED_ALL_ENEMIES",
      "damage": {"type": "WEAPON", "coefficient": 1.15},
      "apply_states": [{"state_id": "disarm", "expires_round": 2, "chance": 0.5}],
      "description": "对全体敌军造成115%兵刃伤害，并有50%概率施加缴械2回合。",
      "source": "custom_team_library",
      "sources": ["custom_team_library"]
    }
  }
}
```

> 当前每个武将最大兵力为 **10000**。后续加入兵书系统后再突破该上限。
> 网页端编辑基础资料后写回 `data/generals.json`（三战）或
> `data/test_generals.json`（测试）；等级、进阶和自由点写回 `data/general_data.json`（v4.98 本地）。
> 命令行读取的也是这些 data 文件。

## 与现有配置组合

规范化文件仍然兼容现有解析器。网页端后续会这样组装：

```python
generals = json.load(open("data/generals.json", encoding="utf-8"))
skills = json.load(open("data/skills.json", encoding="utf-8"))
bonds = json.load(open("data/bonds.json", encoding="utf-8"))

raw = {
    "general_library": generals["general_library"],
    "skill_library": skills["skill_library"],
    "bonds": list(bonds["bonds"].values()),
    "teams": [...],
}
```

注意：

- 只把实际出阵武将相关的缘分放进 `bonds`；现有配置要求缘分成员全部在同一队。
- 战法定义中的 `source` / `sources` / `description` 是元数据，配置解析会忽略。v4.65 起主库战法的这些字段写在 `skill_config.json`；
- 武将的 `derived_from` / `team_index` / `general_index` 同理。
- 属性按 `base_attributes + growth × (level - 1) + allocated_attributes` 计算；网页端显示为
  `当前值 (+每级成长)`，例如 `132 (+2.2)`。
- 基础资料由网页端“编辑”写回 `generals.json` / `test_generals.json`；
  等级、进阶、自由点、典藏/动态皮肤参数、兵种与总属性通过详情页写回
  `general_data.json`。详情页“重置”会将等级恢复为 1、进阶归零、清空
  全部已分配自由点，熄灭典藏/动态皮肤参数（立绘切回原皮）并卸下兵种宝物。
- 六项属性为：武力 `attack`、统率 `defense`、速度 `speed`、智力 `intelligence`、
  魅力 `charisma`、政治 `politics`。前四项参与战斗与兵种适性倍率；魅力/政治
  保存在数据中并可用于目标选择/扩展战法。
- 旧样本只有四项战斗属性时，`normalize_data.py` 会按智力和武力给出可编辑的
  魅力/政治估计值，之后可在网页端修改并写回 `generals.json`。
- 需要展示武将立绘时，在 `general_data.json` 对应条目写 `image`
  （URL 或静态资源路径；v5.41 起归本地，不再写 generals 条目或
  general_config）；缺省为空，网页端按本机典藏标记与立绘文件推导默认
  展示（典藏点亮且有典藏立绘 → 典藏，否则有原皮立绘 → 原皮，否则显示
  占位图）。网页端导入的原皮立绘保存在 `data/立绘/`
  （文件名约定：`{武将名}.扩展名` 为原皮，`{武将名}-典藏` 为典藏，
  `{武将名}-{皮肤名}` 为皮肤），导入原皮会自动写 `image` 字段，
  移除原皮会自动清空（若还有其它扩展名的原皮文件则改指过去）。
- 武将可选字段 `immortal`（“仙人”）：写 `true`（或 `是`）时进入战斗后
  全属性 +30%（时机为战前准备按兵种适性调整属性之后）；不写或 `false`
  视为否，兼容旧武将。
- 武将可选标签 `barbarian`（“蛮族”）：写 `true`（或 `是`）标记蛮族；
  不做属性加成，供“蛮族统领”类战法判定（象兵：携带者本人为蛮族时，
  部队每多 1 名蛮族武将结算伤害额外降低 10%，按阵容计、阵亡仍算）。
  主库目前只有兀突骨（`wu_tu_gu`）带此标签。
- “仙人”“蛮族”标签的网页展示（2026-11-25）：显示在武将详情**列传页签
  「生平」标题右侧**，白色纸质感小标签（参考 `图片/标签样式参考.png`），
  悬停显示说明；详情页签下方不再显示备注行。武将 `description` 同时是
  列传页正文。战法中文介绍与标签优先写入
  `skill_config.json`；战法 JSON 内的 `description` 仅作兼容回退。
- **最终减伤有序结算 / 警戒 / 伤害分担**（2026-11-24）：目标侧最终受到伤害
  增加/降低按来源类型 被动 → 阵法 → 兵种 → 指挥 → 主动/突击（同类型按施加
  先后）逐条相乘；警戒与伤害分担也是序列里的条目——警戒走到自己排位时伤害
  ≥ max(100, 持有者最大兵力 6%) 才生效并扣 1 层（每次伤害至多 1 层，持续伤害跳伤同
  口径），且被看破穿透；`damage_share`（必须 `rate`，施加给队友，分担者 =
  施加该状态的单位）与 `cleave`（`rate`）开放 JSON 入口，分担者按非伤害扣兵
  结算、不吃增减伤。
- **象兵**（`xiang_bing`，兵种战法，2026-11-24）：`skill_library` 里是战前给
  全队施加状态 `xiang_bing` 的 TROOP 战法（需要骑兵）；`special_states.xiang_bing`
  定义两个效果原语——`damage_deferral`（`rate` 0.5 / `installments` 3 /
  `reduction` 0.2 / `barbarian_bonus` 0.1：持有者每次受到伤害拆出 50% 延后，
  随后 3 次行动开始各结算一期，走非伤害扣兵、不吃增减伤、不发布
  `DAMAGE_DEALT`；持有者阵亡 / 战斗结束时未结算部分作废）与
  `states_while_state`（`while_state: burn` 时行动开始获得 `cleave` 50% +
  `confusion`，持续到本次行动结束）。攻城值 / 行军速度属战略层属性，不建模
  （写在战法 `notes`）。写法见 `docs/CUSTOM_SKILLS.md` 5.2.6。

## 当前规模

- 武将：三战 80 名（皇马枪 3 + 富贵骑 3 + 无双骑 3 + 周瑜、诸葛亮、张角、于吉、左慈、陆逊、吕蒙 7 + 「三战武将表」批次 38 + EX赵云 1 + SP卢植 1 + slgsim 图鉴批次 4 + 刘宏 / ST马超 + 2026-12-12 队伍批次 4 名：周泰 / SP袁绍 / 吕布 / 程普 + v5.08 ST 批次 3 名：ST神吕布 / ST典韦 / ST马岱 + v5.11 ST 批次 3 名：ST卫瓘（晋，新阵营）/ ST孙坚 / ST于禁 + v5.23 徐庶 1 名 + v5.35 批次 5 名：马超 / 华佗 / 夏侯渊 / 貂蝉 / 黄月英 + v5.39 批次 2 名：刘秀（自定义组〔2026-12-29 用户裁决〕）/ ST曹彰（自定义组）；其中「自定义」分组 14 名）+ 测试 39 名（含示例队伍内联武将和变体——v5.38 已删「马超」变体 xiliang_vs_baima__team0_1；2026-12-28 维护又删与主库同名的 4 名：吕布 custom_generals__team1_0、张辽 custom_generals__team1_1、曹操 custom_generals__team0_0、赵云 xiliang_vs_baima__team1_1）
- 自定义战法：三战 139 个 + 测试 34 个（v5.11 ST 批次 3 个：持节镇西（ST卫瓘）/ 勇挚刚毅（ST孙坚）/ 当敌制决（ST于禁）；v5.10 率土批次 2 个：百战无怯 / 垒实迎击；v5.08 ST 批次 3 个：天下无双（ST神吕布）/ 舍身卫主（ST典韦）/ 奉令护蜀（ST马岱）；2026-12-28 维护删 5 条与已删示例武将绑定的孤儿测试战法：不攻 arena_disarm_active / 当锋摧决 arena_weapon_and_silence / 破阵摧坚 arena_prepared_strike / 刮骨疗毒 arena_recover_command / 横扫千军 arena_weapon_strike；v5.39 新增大陨石术（刘秀自带；2026-12-29 用户裁决随刘秀改归自定义组）/ 五兵之烈（ST曹彰自带，自定义组 18 → 19）；v5.41 新增虎踞零陵（hu_ju_ling_ling，主动，发动率 55%）/ 因粮于敌（yin_liang_yu_di，指挥，发动率 100%），slgsim 查无，自定义组 20 → 22；`special_states` 段 13 个）
- 装备（v5.34）：113 件具名装备（武器 32 / 防具 24 / 宝物 39 / 坐骑 18，另有凡品 / 精品草稿名待用户修订）+ 装备特技 107 条（实装 106 个＝静态属性类 16 + 引擎定义 90；仅「好学」标「未实装」不进战斗）
- 旧内置兵种/阵法：0 个（14 兵种 + 9 阵法源码已删除）
- 缘分：2 个（`自建双壁`、`自定义双壁`）

## 「三战武将表」批次（2026-11-14 导入，38 名）

来源：飞书《三国志战略版｜武将列表》多维表格，`source` 均为
`sanzhan_table`（网页端显示「三战武将表」）。包含 SP曹操、SP貂蝉、
SP关羽、SP法正、SP诸葛亮、SP甄姬、SP黄忠、SP周瑜、SP吕蒙、SP朱儁、
马岱、刘备、张辽、王元姬、郭嘉、张飞、关羽、庞统、王异、司马懿、满宠、
郝昭、程昱、荀攸、乐进、姜维、魏延、关兴、张苞、关银屏、赵云、曹操、
孙权、太史慈、陆抗、袁术、袁绍、沮授。

约定：

- 这些武将只写入基础资料（属性 / 成长 / 适性 / 统御值 / 阵营 / 星级），
  自带战法记录在 `inherent_skill_name`（仅名称）；其中 26 名的自带战法
  已按 slgsim 战法详情页创建（见下节），`inherent_skill_name` 保留为
  参照；SP甄姬的「文昭济民」已于 2026-11-30 按用户给定口径创建（v4.70，指挥，见 `skills.json`），`inherent_skill_name` 同样保留为参照；
- `collection_available` / `dynamic_available` 记录官方典藏 / 动态皮肤
  开放状态（与玩家激活状态 `general_data.json` 的 `collection_skin` /
  `dynamic_skin` 是两回事）；
- `core_general` 记录官方"名将核心"标记；
- 兵种适性含五项（骑/盾/弓/枪/器械）；表中的水军适性暂未收录；
- 全部 50 级、零进阶、满兵（10000）入库。

## 「三战官方」战法批次（2026-11-14 导入，26 个）

来源：sanzhan.slgsim.com 战法详情页（效果原文逐字提取），
`source` 均为 `sanzhan_official`（网页端显示「三战官方」），对应
「三战武将表」批次中 26 名武将的自带战法。数据约定：

- 描述与标签维护在 `data/skill_config.json`（与其它战法一致）；
- 战法条目上的 `influence_notes` 逐条记录官方"受XX影响"公式形状；
  伤害率/治疗率按项目系数语义规范**内置生效**（2026-11-28 用户口径：
  兵刃（受武力）/谋略（受智力）只强调类型不缩放；受其它属性影响 =
  伤害率按该属性缩放（scaling，基准用户给定）；受双方xx差影响 = 按属性差
  缩放；治疗率受X影响 = 治疗公式 `attribute` 字段）；**概率/幅度类影响
  按用户要求当前为 0**（未配 scaling，系数待用户后续调参）；
  所有数值计算读实时属性（属性增减数值除外，见 CUSTOM_SKILLS 4.4.1）；
- 战法条目上的 `notes` 记录引擎暂无法表达而简化的机制；
- 铁索连环 `chain_link`、援护 `guard` 已于 2026-11-14 开放 JSON 入口，群攻 `cleave` 与伤害分担 `damage_share` 于 2026-11-24 开放（写法见 `docs/CUSTOM_SKILLS.md` 5.2）；目前仍不可配置的只剩分摊 `damage_split`。


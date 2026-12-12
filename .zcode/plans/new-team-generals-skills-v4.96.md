# 按队伍文件入库缺失武将与战法（v4.96，含框架改动）

日期：2026-12-12。状态：**计划已定稿，待执行**（用户「保存计划文件，等会执行」）。
执行前先读本文件。

## 0. 已确认口径（用户 2026-12-12）

1. **复杂机制全部完整实现（含框架/引擎改动）**——不做「近似 + 暂未实现标注」路线；
2. **太史慈顺带补 `inherent_skill`（神射）**；
3. **约 12 处「受X影响」缩放 a/b/c：执行期分批问全**（项目规则严禁编造，每批 ≤4 题）；
4. 既有硬规则照旧：中文交流、描述逐字照抄、不提交 git、测试不读写用户真实配置、
   新战法必须 parity `--regen`、网页实测只用 ZCode 内置浏览器。

来源：`队伍/核弹张.md、温侯.md、SP都督弓.md、慷慨弓.md`（2026-12-12 生成）。
全程走 skill `sanzhan-skill-maker` 流水线：拆解表 → 按需读指南 → 问参 → 写数据 →
`validate_skills.py` → 测试 → 冒烟 → 收尾同步。

## 1. 缺口清单（已对库核实）

### 武将 4 名（ID 全部空闲）

slgsim 六维已抓取并逐项校验「初始+成长×49=50级」（抓取数据在
`%TEMP%\v494_probe\slgsim_out\generals_parsed2.json`；丢了也没关系，
`队伍/*.md` 里的面板就是 初始+成长，照抄即可）。

| 武将 | ID | 阵营/星/御 | 适性（骑盾弓枪器） | 自带 |
| --- | --- | --- | --- | --- |
| 周泰 | `zhou_tai` | 吴/5/6 | S S A A C | 肉身铁壁 |
| SP袁绍 | `sp_yuan_shao` | 群/5/7 | B A S B S | 高橹连营 |
| 吕布 | `lv_bu` | 群/5/7 | S B S A C | 天下无双 |
| 程普 | `cheng_pu` | 吴/5/5 | B A A S B | 勇烈持重 |

另：`tai_shi_ci` 补 `inherent_skill: "shen_she"`（太史慈在库但无自带）。
武将落 `data/generals.json` 主库 + `general_config.json`（v4.65 元数据迁移约定：
description/source/source_title/library_key 等），无立绘走首字回退，不加图。

六维（初始+成长，照抄队伍文件）：
- 周泰 武91+1.91 智48+0.77 统84+2.08 速53+0.84 政38+0.31 魅60+0.13
- SP袁绍 武69+2.06 智70+2.07 统81+2.01 速62+1.04 政73+0.81 魅90+1.05
- 吕布 武100+3.04 智26+0.27 统97+1.40 速74+1.41 政13+0.08 魅40+0.58
- 程普 武79+1.19 智79+1.44 统84+2.06 速52+0.89 政74+0.31 魅85+0.43

### 战法 16 个（库 104 → 120）

自带 5：**肉身铁壁**（周泰）、**高橹连营**（SP袁绍）、**天下无双**（吕布）、
**勇烈持重**（程普）、**神射**（太史慈补带）。
携带 11：**潜龙阵、盛气凌敌、御敌屏障、横扫千军、斩将搴旗、陷阵营、疾风骤雨、
围师必阙、魅惑、守望相助、拓·镇扼防拒**。

效果原文（slgsim 逐字）在四个队伍 md 里已齐全，`skill_config.json` 的
description 直接照抄。ID 拼音：rou_shen_tie_bi / gao_lu_lian_ying /
tian_xia_wu_shuang / yong_lie_chi_zhong / shen_she / qian_long_zhen /
sheng_qi_ling_di / yu_di_ping_zhang / heng_sao_qian_jun / zhan_jiang_qian_qi /
xian_zhen_ying / ji_feng_zhou_yu / wei_shi_bi_que / mei_huo /
shou_wang_xiang_zhu / tuo_zhen_e_fang_ju。

### 可复用的既有实现（执行时 `entry <id>` 对照）

- damage_share 伤害分担：`custom_skills.py:531`（肉身铁壁的承担）；
- 叛逃（威谋靡亢 `wei_mou_mi_kang` skills.json:5917）、休整（乘敌不虞 :5892）、
  溃逃（锦帆军）、连击（先驱突击）、cleave 群攻（custom_skills.py:166 已开放）；
- **镇扼防拒 `zhen_e_fang_ju`（skills.json:3408）= 拓版母本**（guard 援护 +
  recuperation 休整 + 智力缩放）；
- 兵种战法范式：藤甲兵/锦帆军/先登死士（陷阵营）；
- owner_names 统领分支（解烦卫 韩当段，陷阵营高顺段同型）；
- 每回合最多 1 次（溯江摇橹）、多次独立选目标（摧锋断刃）、iteration_chance_decay
  （穷追猛打——疾风骤雨递增的姊妹键）、条件分支 subject_troops_ratio_below_actor
  （肉身铁壁 70% 阈值的姊妹条件）。

## 2. 框架改动清单（用户选定「全部完整实现」）

| # | 战法 | 缺口 | 拟落点 |
| --- | --- | --- | --- |
| 1 | 天下无双 | 决斗：双方轮流普攻×3、自身先手、走普攻管线（触发突击/群攻）、决斗中绕过缴械/震慑 | 新动作 `duel`：`action_specs.py` + `action_executor.py`（尽量不动引擎） |
| 2 | 高橹连营 | 箭楼：初始 10 层、每回合消耗 2 发射 2 次、50%（受武力）+1 次、归零失效、主将每回合回填 1 | special_states 新原语：可消耗层数计数状态（consume_stacks + 每回合触发读层数） |
| 3 | 潜龙阵 | ①阵营互异条件 ②副将可触发主将效果 ③主将效果被抑制 + 属性降为 5% | 新条件键 `team_factions_all_distinct`；战斗级标记（贯穿 conditional 的 owner_position 求值点） |
| 4 | 围师必阙 | 谋略减伤 39% 触发后每回合递减 1/3 | 状态新键 `round_decay`（生效幅度 = rate × (1−decay)^经过回合数） |
| 5 | 疾风骤雨 | 3-4 次随机兵刃、伤害率 78% 每击 +6% | repeat/iteration 新键 `iteration_rate_growth: 0.06` + 次数区间 [3,4]（若 repeat 不支持区间一并补） |
| 6 | 肉身铁壁 | 承担 30%/主将 60%；承担的**兵刃**伤害额外受统率降低；友军兵力>70% 增伤 18%（受统率） | damage_share 增强：伤害类型过滤 + 缩放；条件键「兵力比>阈值」（0.7） |
| 7 | 魅惑 | 女性时触发率受智力加成 | generals 数据补 `gender` 标签（先只标相关：王异=女）+ 条件键 `owner_gender` |
| 8 | 拓·镇扼防拒 | 受普攻时 45%（受智力）移除攻击者**增益** | dispel 补「只驱正面」selectivity（v4.81 target 支持之上） |

纯配置（零框架）：御敌屏障、盛气凌敌、横扫千军、斩将搴旗、勇烈持重、陷阵营、
守望相助、神射。

## 3. 执行步骤

0. 本文件即计划；执行时先跑
   `$SK/scripts/guide_section.py outline skills` 路由按需读节 + 速查表读一遍。
1. **问参**（AskUserQuestion 分批，≤4 题/批）：全部「受X影响」的 a/b/c 与存疑
   时机/目标一次问完。已知必问：肉身铁壁×2（承伤兵刃降低、增伤 18%）、高橹连营
   （50%）、天下无双（主将减伤 7%）、围师必阙×3+（39%、叛逃 120% 武或智、虚弱
   15%、四维 20%）、魅惑（女性智力加成）、守望相助×2（+24、88%）、拓镇扼×3
   （45%、165%、45%）、斩将搴旗（50%）、陷阵营（60% 受智力）。
   拆解表逐条列 ❓，不漏问、不自答。
2. **段A**：4 武将入库 + 太史慈补自带 + 8 个纯配置战法 + 各自测试 +
   `validate_skills.py` 全绿。
3. **段B**（框架小改）：魅惑、拓·镇扼防拒、肉身铁壁、围师必阙（改动 4/6/7/8）。
4. **段C**（框架大改）：疾风骤雨、高橹连营、天下无双、潜龙阵（改动 1/2/3/5）。
   **每条先写最小方案（落点/影响面/既有判定回归点）再动**；潜龙阵的主将效果
   抑制标记与决斗动作风险最高。
5. 每战法 `tests/test_<id>.py`（原子条目 ≥1 断言 + 入库形状 + 负向），跑单文件
   → 全量（基线 1420/4，失败不得超出那 4 个）。
6. **段D 收尾**：新战法 parity `--regen`；`smoke_skill.py --seeds 40` 用队伍文件
   阵容（核弹张/温侯/SP都督弓/慷慨弓 各一份 lineup JSON，与网页对战请求同格式）；
   内置浏览器抽样实测（新武将选将/携带、陷阵营盾兵约束、决斗战报表现）；
   文档全同步：CUSTOM_SKILLS 两镜像（新键）、CUSTOM_GENERALS、data/README、
   暂未实现清单核对（应为空）、阅读指南 v4.96 版本行 + 计数（战法 120/武将 65/
   用例数）、sanzhan-skill-maker 的 cheatsheet + `validate_skills.py KNOWN_TOP_KEYS`、
   VENDORED_ENGINE_NOTICE（若触引擎）、记忆。

## 4. 验证与风险

- 每步：`validate_skills.py` → 单测 → 全量对基线 → smoke 40 种子逐条对照拆解表 →
  parity `--regen`。
- 风险最高：潜龙阵标记贯穿 conditional 求值（可能影响既有 owner_position 用例）、
  决斗动作（新执行路径）。两处动完立即全量回归。
- 不提交 git；固定数据用临时副本。

## 5. 执行记录（2026-12-12/13，全部完成）

**段A（纯配置 8 战法 + 4 武将）**：heal_coefficient_scaling 新键（config.py StateSpec
4 处 + action_executor 冻结块）；generals.json 4 将 + tai_shi_ci 补 shen_she +
wang_yi 补 gender FEMALE；skills/skill_config 8 条。横扫千军 damage 动作暴露
「actions 不继承顶层 target」坑——显式 target FIXED_ALL_ENEMIES（打自己 bug）。

**段B（框架小改 4）**：
- 魅惑：gender 全链路（GeneralConfig 字段 + builder FEMALE_GENERALS_KEY 集合 +
  web_data 透传 + 分支条件 owner_gender）；state_ids 三选一。
  **顺带修框架 bug：多候选状态（state_ids）顶层丢 target → 目标恒为 actor**
  （溯江摇橹同中招；_parse_multi_state_spec 顶层补 target_mode/target_count）。
- 拓·镇扼防拒：零框架（母本 guard dispel 已是驱增益语义），b=900 三处。
- 肉身铁壁：引擎 DamageShareStateParams.weapon_share_reduction + damage_system
  兵刃折算；分支键 target_position / target_troops_ratio_above / team_commander_names。
- 围师必阙：ArenaModifierParams.round_decay + damage_rules 消费折算；条件键
  enemy_state_holders_min；R2 rebellion 1.2（引擎原生武智最高+无视防御）。

**段C（框架大改 4）**：
- 疾风骤雨：repeat iteration_rate_growth（逐击加法递增，深入 group 一层替换）+
  state 动作 iteration_index_min（轮序门槛，_repeat_iteration_index 栈）。
- 高橹连营：arrow_tower 计数状态（builder 注册；stack_mode instance 叠加、
  remove_state count 1 消耗、主将每回合填装）；disarm block_probability 0.75
  （每次尝试普攻掷）。**坑：conditional 动作级 chance 不存在——额外发射概率
  写在分支级 chance + chance_scaling**。
- 天下无双：新动作 duel（DuelActionSpec + _execute_duel）；引擎公开
  execute_forced_single_attack（强制互指单发普攻、绕过控制、不编排连击）+
  execute(ignore_controls)。**坑：conditional 无匹配分支时整体跳过（不执行
  模板）——兜底分支 {} 缺省 forced=[iterate 目标]=自己，duel 需 retarget: true**。
- 潜龙阵：条件键 team_factions_all_distinct + owner_skills_have_commander_effect
  （扫 skill_trigger_system._bindings）；_effective_position 即时计算副将↔主将
  （**不走标记状态**——战前顺序被动先于阵法，状态来不及落地）。**坑：15%/5%
  两段 attribute 同种覆盖（后施覆盖先施）——改单一 conditional 互斥分支**。

**段D（验证与收尾）**：validate 120+39 全绿；全量 1474（1470 通过 + 4 既有失败
= cang_qi×2 / gang_yi / cast_count，与本版无关）；parity --regen 3310 条自洽
（83 测试 OK）；三队伍 smoke 40 种子全部 16 战法有活动（温侯队潜龙阵 0/40 =
群群魏不互异，正确行为）；IAB 实测：4 新将选将/自带显示、吕布天下无双决斗
战报交替普攻 3 轮先手正确、主将减伤先行。meta.json 计数 main 66 将/120 战法。

**用户给定缩放参数汇总**（问参三批，2026-12-12）：肉身铁壁承伤 327/增伤 381；
围师 398；魅惑 1066（45%→60%）；拓镇扼 b+100=900；斩将搴旗 1044（50%→70%）；
守望相助 608（+24→+40）；陷阵营高顺 500；高橹连营 50%（498，→84%）；
天下无双主将减伤 7%（564，→12.5%）。执行时未能确认归属的候选值 417/371
（执行记录：417.75 = 张飞武力 F 值、疑为记忆压缩混入）未采用——围师主将 45%
分支沿用同 b=398 只换基础值。

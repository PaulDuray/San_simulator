## Context

导入都督队（周瑜 + 陆逊 + 吕蒙），配置经用户确认：周瑜（已有）携带夺魂挟魄（`duo_hun_xie_po` 项目已有，name 即"夺魂挟魄"）+ 风助火势（已有）；陆逊（**新建**，御 7）自带火烧连营（新）、携带士别三日 + 刮骨疗毒（均已有）；吕蒙（**新建**，御 6）自带白衣渡江（新）、携带无当飞军（新）+ 草船借箭（已有）。需新建 2 武将 + 3 战法。

同时落实用户澄清的**系数语义规范**与两点教程缺口：

1. **伤害属性取用（项目公式已实现，教程已有规范）**：兵刃（WEAPON）= 攻方武力 vs 防方统率；谋略（STRATEGY）= 攻防**双方智力**（`weapon_damage_formula.py` 攻 `get_attack`/防 `get_defense`；`strategy_damage_formula.py` 双方 `get_intelligence`；官方文档 `Guide/伤害、伤兵和回复公式/伤害公式.md` 同文）。战法描述"伤害（x%，受智力影响）"即指该取用规则，**不配 scaling**；只有"额外受 X 影响"才配 `scaling`。DOT 归类：灼烧/水攻/中毒/沙暴 → STRATEGY，溃逃 → WEAPON，叛逃按攻方武智动态。
2. **教程缺口（本任务补充）**：a) 增减伤倍率、状态施加概率、状态触发概率出现"受属性影响"= **需要缩放**（与伤害规则不同，倍率/概率默认不计算）；b) **格外重要**：确认需要缩放后，缩放参数（a/b/c）没有默认值，**必须向用户问清，严禁编造**——"伤害率是否缩放、不问缩放参数已多次出问题"。
3. 按规范核对已实装战法：兴云布雨水攻 72%（FLOOD→STRATEGY 天然取双方智力）实装配了智力 scaling 需**删除**；士别三日 180% 谋略未配 scaling 本就正确（撤回上轮"补 scaling"的想法）；三仙其余战法均符合。

## 改动内容

### 1. 数据（一次性脚本，执行后删除）
- `data/generals.json`：
  - `lu_xun`：吴 5 星御 7、适性骑C盾B弓S枪A器A、初始 {武69/智95/统94/速39/政87/魅90}、成长 {0.42/2.60/1.88/0.72/1.27/0.90}、inherent `huo_shao_lian_ying`、carried `["shi_bie_san_ri", "gua_gu_liao_du"]`
  - `lv_meng`：吴 5 星御 6、适性骑B盾B弓S枪S器S、初始 {武81/智89/统91/速37/政78/魅82}、成长 {1.68/1.95/1.35/0.59/0.65/1.02}、inherent `bai_yi_du_jiang`、carried `["wu_dang_fei_jun", "cao_chuan_jie_jian"]`
  - `zhou_yu.carried_skills` = `["duo_hun_xie_po", "feng_zhu_huo_shi"]`
- `data/skills.json` 新增 3 战法（**全部不配 scaling**）：
  - **火烧连营**（ACTIVE 50%，陆逊自带）：`repeat` 2-3 次——每次先 `conditional` iterate SELF 按 `actor_position` 差异化施加灼烧（主将 0.98 / 副将 0.82，`duration: 3`，灼烧 DOT 天然取双方智力）；再 `conditional` iterate ALL_ENEMIES `has_state: burn` 触发 62% 谋略焚营伤害（`damage_type: STRATEGY`）。震慑追击省略（汇总注明）
  - **白衣渡江**（COMMAND 100%，吕蒙自带）：`apply_states` 全队 `barrier`（duration 1，首回合抵御）；`triggers` 两条 `DAMAGE_DEALT`（subject SELF，damage_types [WEAPON]/[STRATEGY]，chance 0.5、once_per_round）→ `TRIGGER_TARGET` 缴械 2 回合 / 计穷 1 回合
  - **无当飞军**（TROOP，`required_troop_type: "BOW"`、`special_troop_id: "WUDANG_FEIJUN"`）：全队统率+22、速度+22（duration 99）；`group` CHOOSE_N_RANDOM_ENEMY ×2 施加 `poison`（chance 0.8、duration 3、系数 0.80）
- **修正兴云布雨**（既有条目）：水攻 `scaling` 字段删除（保留 `continuous_damage_coefficient: 0.72`；FLOOD→STRATEGY 已天然取双方智力）
- 士别三日**不改**（未配 scaling 本就正确）
- `data/skill_config.json`：3 个新战法描述（slgsim 原文整理）+ tags（值域受限）
- `data/general_config.json`：`lu_xun`（BOW）/ `lv_meng` 条目（total_attributes = 初始 + 成长×49）
- `data/meta.json`：main 16 武将 / 38 战法
- `data/generals.json` 的 `zhou_yu.carried_skills` 更新

### 2. 教程补充（用户明确要求）+ 权威库网址
- `docs/CUSTOM_SKILLS.md`（+ Guide 镜像）：在既有"受智力影响不等于 scaling"规范（L248-251）附近**补充两点**：
  1. 倍率/概率类约定：增减伤倍率、状态施加概率、状态触发概率**默认不计算**，描述中出现"受属性影响"即需要配 `scaling`（与伤害的属性取用规则不同，明确对比说明）
  2. **格外重要**警告块：确认需要缩放后，`scaling` 的 a/b/c 参数**没有默认值，必须向用户问清，严禁编造**——"伤害率是否缩放、不问缩放参数已多次出问题"
  并引用官方公式出处 `Guide/伤害、伤兵和回复公式/伤害公式.md`（兵刃=攻武/防统，谋略=攻防双方智力）
- `docs/CUSTOM_GENERALS.md`、`docs/CUSTOM_SKILLS.md`（+ Guide 镜像）：新增"权威数据源"指引——武将库 `https://sanzhan.slgsim.com/zh-hans/generals/{武将名}/`、战法库 `https://sanzhan.slgsim.com/zh-hans/tactics/{战法名}-{数字ID}/`（列表页 `/zh-hans/generals/`、`/zh-hans/tactics/`）
- `battle_arena/ai_import.py` prompt：同步倍率/概率缩放约定、缩放参数必须问用户、两个网址
- `data/README.md`、`README.md`、`Guide/项目阅读指南/项目阅读指南.md`：规模 16 武将 / 38 战法、主库描述加陆逊、吕蒙（都督队）

### 3. 测试（新文件 `tests/test_du_du_dui.py`，复用三仙测试 helper 模式）
- 数据断言：三人挂载、三个新战法结构、兴云布雨水攻无 scaling
- 语义断言：
  - 火烧连营（陆逊副将）：灼烧 DOT 施加（0.82）、焚营谋略伤害发生
  - 白衣渡江：全队 barrier 第 2 回合行动开始前到期；兵刃伤害触发缴械、谋略伤害触发计穷（once_per_round）
  - 无当飞军（弓兵队伍）：全队统率/速度 +22、敌军 2 人中毒 DOT
  - 周瑜挂载夺魂挟魄（偷属性生效）+ 风助火势（灼烧追加 228%）smoke
  - 兴云布雨回归：水攻 DOT 仍施加、系数 0.72

### 4. 验证
- `.venv\Scripts\python.exe -m unittest discover -s tests` 全量通过（392 + 新增）
- 浏览器实测：布阵都督队（周瑜/陆逊/吕蒙）对战，逐行战报确认：火烧连营灼烧与焚营、白衣渡江首回合抵御与缴械/计穷、无当飞军统率速度加成与中毒、夺魂挟魄偷属性、风助火势灼烧追加、兴云布雨水攻正常
- 结束后停服务器、更新记忆测试数
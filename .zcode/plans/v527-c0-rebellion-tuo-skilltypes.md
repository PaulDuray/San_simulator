# v5.27：c=0 缩放语义 + 叛逃无视防御修复 + 拓印校验误报/自愈 + 增减伤按战法类型 + 触发条件块规范（计划，已批准）

日期：2026-12-20。用户四项需求，三路 Explore 调研 + 三项裁决（姜维 override 改 684 / 功不唐捐顺手补 ACTIVE / 合一个 v5.27）。
**执行模式（用户指定）**：GLM-5.3（主会话）只做监控与结果复核；实际代码改动与测试由子代理 GLM-5.3-Flash（general-purpose，思考最高）执行，每包一个、复核不过关打回重做。

## 调研结论摘要

1. **拓印误报**：用户本机 `tuo_skill_config.json` 三条齐全（拓印 API `web_data.py:1547-1548` 成对原子写正常）；3 个报错来自 `validate_skills.py:425-426` 主库覆盖检查误用含 tuo id 的 merged 集合。真实缺口路径存在（双写无回滚），顺手加固。
2. **DOT 防御**：现状 DOT 冻结基数走防御公式（Guide 伤害公式.md 92-96 明文），被删 note 表述错误；**真 bug=叛逃**——v5.13 迁移后 `freeze_base_damage`（continuous_damage_basis_producer.py:83-125）裸请求恒 NORMAL，叛逃「无视防御」丢失（旧 FROZEN 结算执行 IGNORE_RELEVANT_TARGET_DEFENSE）。修复两函数，tick 不动，测试影响极小。
3. **c=0**：当前两层拒绝（config.py:322-323、1158-1159）→ 用户姜维数据已写 c:0，全量红，须最先落地。主路径漏斗 `scaling_group_value`（scaling.py:239-283）一处分支覆盖 16 消费点；两条内联（special_states.py:384-404、stage11_state_runtime.py:443-448）同步。multiply 组 disabled=1.0。
4. **来源增减伤**：`_resolve_damage_source_runtime`（damage_rules.py:417-435）现成可查来源战法类型；最小设计=state 动作 `skill_types` 数组键 → ArenaModifierParams → state_rates() 过滤 → 四组 add_pair 自动继承。奇兵间道 damage_type:STRATEGY → skill_types:["ACTIVE"]；功不唐捐补同键。

## 任务包

### 包 1：c=0 语义（前置解红）
config.py 两处放行 + scaling.py 恒等分支 + 两内联同步 + docstring/cheatsheet 口径 + 姜维 override 684 + `tests/test_scaling_c0.py`（c=0 读原值/multiply 组恒等/姜维加载与主将切换）。

### 包 2：叛逃修复 + 拓印误报/自愈
continuous_damage_basis_producer.freeze_base_damage 消费 basis.formula_policy_result（或 rebellion → ignore_defense=True）+ damage_system.calculate_base_damage 补 ignore_defense 覆盖；CUSTOM_SKILLS.md:1039 措辞澄清；validate_skills.py:426 排除 tuo id；web_data.create_tuo_skill 双写回滚（照 create_skill:1444-1461）+「库有 config 无」自愈补写（复用 :1509-1516 四键）；测试：叛逃基数无防方属性断言 + TuoApiTests 自愈用例。

### 包 3：增减伤按战法类型 + 数据 + 规范
config.py 解析 skill_types（复数、∈ SkillType、允许键集）→ ArenaModifierParams.skill_types → state_rates() 过滤（runtime None 或类型不匹配不生效）；奇兵间道/功不唐捐数据 + tags；`tests/test_skill_types_damage_source.py`；规范文档：义胆雄心样式立规（触发条件块合并重复 / 分支只差参数 overrides / 非主将 c:0）落 SKILL.md 硬规则 + rules.md R19 扩展 + CUSTOM_SKILLS §6.3.1 + cheatsheet。

## 验证与收尾（GLM-5.3 复核）

每包：diff 复核 → 全量（基线 1874，包 1 后恢复绿）→ validate 全绿（拓印误报消除）。冒烟：姜维主将/非主将、十面埋伏叛逃跳伤、奇兵间道只吃主动。收尾：本文件执行记录、README/阅读指南/AI协作日志/记忆同步；不重建已删 note、不动用户手改字段（除裁决 684）；team_data.json 不入库；更新说明按 v5.26 模板；commit + u- 标签双推。

## 执行记录

- 2026-12-20 计划批准，包 1 派出（子代理 GLM-5.3-Flash）。

## 执行记录（2026-12-20 已实施，三包子代理 + 主会话复核）

- **包 1（c=0，GLM-5.3-Flash）**：config.py 两处放行 + docstring；scaling.py `_factor_multiplier` 统一三层漏斗（单/鸭子/组，multiply disabled=1.0）；special_states.inline_scaling_factor 与 stage11._pierce_chance 同步（顺带修 `or 1.0` 把 c=0 强转隐患）；姜维 override 684；cheatsheet 口径；`test_scaling_c0.py` +21（含姜维主将/副将真实战斗）；test_tactical_extensions 两处「c=0 拒绝」断言随裁决更新。基线对照法（stash 本包）证实净效果 +21 用例、修复姜维解析 ERROR、零新增失败。
- **包 2（叛逃+拓印）**：freeze_base_damage 消费 basis.formula_policy_result（IGNORE → ignore_defense=True）+ calculate_base_damage 补读；新增 DOT 覆盖哨兵 `HIGHER_OF_ATTACK_AND_INTELLIGENCE`（`_route_higher_of` 施加时攻武/攻智高者路由）+ config 仅 _DOT_STATE_IDS 放行 + builder dot_overrides 补收顶层施放动作（十面埋伏受益）；validate_skills 主库检查排除 tuo id；create_tuo_skill 双写快照还原 + config 残缺自愈（完全重复才 400）；CUSTOM_SKILLS 承天句澄清 + HIGHER_OF 文档。`test_rebellion_ignore_defense.py` +7（防智 800 时叛逃 1561 恒定 vs 灼烧 281 对照）+ TuoApiTests 自愈用例。3 errors 消除、validate 全绿。
- **包 3（skill_types+数据+规范+适配）**：ArenaModifierParams.skill_types + state_rates 过滤（CONTINUOUS 显式排除——实测 DOT tick 会解析到施加战法 runtime，按官方口径排除）+ config 解析（仅 arena_*、值 ∈ SkillType、单复数键不冲突）；奇兵间道 STRATEGY→skill_types:["ACTIVE"] + tags 去谋略、功不唐捐补 ACTIVE；用户手改数据适配——垂心万物签名重算 ×10（用户补 chance/rate_scaling）、锦囊 parity 金样 100 行（a/b 1853→5000）、象兵 notes 断言改写（不重建 note，镜像在暂未实现文档确认）；义胆雄心范式落 SKILL/rules/cheatsheet/CUSTOM_SKILLS 四处。`test_skill_types_damage_source.py` +13。
- **复核（GLM-5.3）**：三包 diff 逐文件复核通过；全量 `Ran 1916 OK`（1874+42）独立复跑确认；validate 全绿；冒烟=姜维主将/副将（义胆雄心在战报）、程昱十面埋伏叛逃施加（自带者纠错：魏延=奇兵间道、程昱=十面埋伏）、魏延奇兵间道「造成伤害增加」。
- **发现修正**：上轮「用户本机拓印 config 缺条目」为误判——validate 口径 bug，用户数据齐全（已向用户更正）。
- 文档：指南（核对行+§9+版本表 v5.27 行+计数 161/1916）、README×2、AI协作日志、SKILL/rules/cheatsheet/CUSTOM_SKILLS、本记录、记忆。

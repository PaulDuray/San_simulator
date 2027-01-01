# v5.41 计划：新增战法虎踞零陵 / 因粮于敌 + 武将展示立绘改存本地

> 口径裁决：2026-12-31（用户）；计划批准与执行：2027-01-01。
> 执行方式（用户指示）：**全部由子代理 5-3-flash（思考度最大）执行，主会话只负责监控与核查。**

## 一、背景

基线 = main `e65f47ac565f`（v5.40），全量 2863 例 / 198 个测试文件；本轮版本号 **v5.41**。

两件事：
1. **新增两个战法**。slgsim 三战数据站（索引 417 条 + sitemap）都查不到这两个名字，按归属规则归**自定义组**，只入库为可携带战法、不挂武将自带。两个战法都能用现有机制写，只有两处需要给框架加键。
2. **武将展示立绘地址迁移**。立绘地址 `image` 存在随库共享的 `general_config.json`，而典藏 / 动态激活标记在本地的 `general_data.json`；点亮典藏要写两个文件，更新包覆盖前者、保留后者，两边各自漂移 → 「激活了典藏却显示普通立绘」。

## 二、已确认的口径（用户 2026-12-31 裁决）

| 项 | 口径 |
|---|---|
| 虎踞零陵「敌军群体」 | 随机 2 人 |
| 「受到的伤害提升 16%」持续 | 2 回合 |
| 因粮于敌人数不足 | 按实际人数重新平分（总量恒 66%） |
| 因粮于敌触发范围 | 每次伤害都触发——含持续伤害跳伤、群体 / 多段伤害逐段，无次数上限 |

不再另问：
- id：`hu_ju_ling_ling`、`yin_liang_yu_di`；`skill_config.json` 写 `source: custom`、`source_title: 自定义`、`library_group: custom`。
- 虎踞零陵：嘲讽与挑拨同时施加；「已处于」在施加**之前**判断；主动战法默认可被驱散；「不可叠加」= 同一战法重复施加只刷新不叠。
- 因粮于敌：三档等概率各 1/3；「我军」含携带者本人；治疗按携带者智力算；指挥战法默认受伪报压制。

## 三、框架两处小改（P1）

纯框架层，不碰引擎，不写新键时行为逐字节不变。

1. **条件分支支持目标数 `target_count`**：`conditional` 现在只按 `iterate` 选目标且不带数量（`action_executor.py:4777`），无法「对本次随机选中的 2 个敌军逐个判断」。`config.py` 的 conditional 解读 `target_count`（整数或 `[min,max]`），`ConditionalActionSpec` 加字段，`_execute_conditional` 把数量传给目标选择；不写时仍为 1。
2. **治疗平分 `split_among_targets`**：`recovery` 解析加布尔键（缺省 false，须与 `heal_coefficient` 或 `amount` 同写）；`_execute_recovery` 在目标确定后，每目标治疗量 = 原值 ÷ 本次实际目标数（候选不足回落后的数量），再照常走既有公式。

登记与守门：`test_action_field_consumption` 登记两个新键；`validate_skills.py` 已知键清单同步；新测试 `tests/test_conditional_target_count.py`、`tests/test_recovery_split.py`。

AI 导入提示词余量：`cheatsheet.md` 距 72,000 上限只剩 188 字符，说明进 `cheatsheet.md` / `rules.md` 前必须先压缩——相对基线净增 ≤ 0、留 ≥ 150 字符余量。

## 四、两个战法（P2，依赖 P1）

**虎踞零陵**：

```jsonc
"hu_ju_ling_ling": {
  "name": "虎踞零陵", "type": "ACTIVE", "activation_chance": 0.55,
  "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": 2,
  "actions": [{
    "type": "conditional", "iterate": "CHOOSE_N_RANDOM_ENEMIES", "target_count": 2,
    "actions": [   // 模板 = 目标已处于嘲讽或挑拨时的全部效果
      { "type": "state", "state_id": "taunt",    "duration": 2, "refreshable": true },
      { "type": "state", "state_id": "provoke",  "duration": 2, "refreshable": true },
      { "type": "state", "state_id": "arena_incoming_up", "rate": 0.16, "duration": 2, "removable": true },
      { "type": "conditional", "iterate": "SELF",
        "actions": [{ "type": "state", "state_id": "arena_incoming_up", "rate": 0.16,
                      "duration": 2, "removable": true, "target": "SELF" }],
        "branches": [{ "retarget": true }] }
    ],
    "branches": [
      { "conditions": { "any": [{ "has_state": "taunt" }, { "has_state": "provoke" }] } },
      { "overrides": { "3": null, "4": null } }           // 未处于：只施加
    ]
  }]
}
```

须实测确认：① 同一目标再次被命中 → `STATE_REFRESHED` 且嘲讽 / 挑拨仍各 1 个实例；② 「战法目标发布」= 实际被施加状态的两名敌军（不一致时改用火烧连营范式，顶层 `target: SELF`）；③ `has_state` 对被伪报 / 威慑压制中的实例是否算「已处于」——如实回报。

已知边界：目标身上的嘲讽来自别的战法（库里只有天下无双）时，再施加是多一个并存实例而不是刷新它；挑拨目前没有其它来源。

**因粮于敌**：

```jsonc
"yin_liang_yu_di": {
  "name": "因粮于敌", "type": "COMMAND", "activation_chance": 1.0, "target": "SELF",
  "triggers": [{
    "event": "DAMAGE_DEALT", "chance": 1.0,
    "conditions": { "subject_side": "TEAM" },
    "actions": [{ "type": "recovery", "attribute": "INTELLIGENCE", "heal_coefficient": 0.66,
                  "split_among_targets": true,
                  "target": "CHOOSE_N_RANDOM_TEAM", "target_count": [1, 3] }]
  }]
}
```

三档等概率由 `target_count: [1, 3]` 的区间随机给出；不用三分支（分支把 33 / 22 写死，人数不足时无法重平分）。

配套：`skill_config.json` 两条（`description` 逐字照抄、tags 恰好 8 键）；`notes` / `influence_notes` 不写；测试 `tests/test_hu_ju_ling_ling.py`、`tests/test_yin_liang_yu_di.py`；冒烟 `smoke_skill.py --seeds 40`。

## 五、立绘地址迁到本地（P3）

| 环节 | 改动 |
|---|---|
| 键归属（`general_progression.py`） | `GENERAL_META_KEYS` 去掉 `image`；`normalize_config` 显式保留 `image`；`default_battle_state()` 加 `"image": None` |
| 写入（`web_data.py` `_set_general_image`） | 逻辑不变，`write_general_configs` 自动把 `image` 落进 `general_data.json`；`create_general` 提案里的 `image` 改进 data 条目 |
| 推导默认（`build_catalog`） | 合并视图里 `image` 为空时按本机状态推导：典藏已点亮且有典藏立绘文件 → 典藏；否则有原皮文件 → 原皮；否则无立绘。只读不落盘 |
| 一次性迁移 | `tools/split_general_config.py --data-dir data`（主会话在集成后对本机做，先备份） |
| 测试库 | `test_generals.json` 的 `image: null` 残留不动 |
| 更新链路 / 安卓 / 前端 | 零改动 |

## 六、行为变化与影响

1. 因粮于敌每次触发总治疗率 66%，1 / 2 / 3 人各拿 66% / 33% / 22%；只剩 2 人时两档都是各 33%。
2. 我军每段伤害（含跳伤、多段）各触发一次、无上限。
3. 虎踞零陵对已处于状态的敌方目标：自身也吃到 16% 受伤提升（原文如此）。
4. 立绘一次性影响：本机现有展示由迁移保留；其它设备更新后手动选的皮肤回到推导默认，需重选；未更新的旧版网页端暂时显示无立绘。
5. `general_config.json` 本版会改并提交（删 `image` 键）；`general_data.json` 照旧不提交。

## 七、测试与验证

- 全量只增不减（基线 2863）；`validate_skills.py` 与 `--counts` 全过；三对镜像逐字节一致。
- 主会话独立探针：虎踞零陵刷新 + 单实例 + 双方受伤提升；因粮于敌 ≥ 200 次触发的人数分布与 66 / 33 / 22；立绘只写 data 不写 config、无 `image` 时推导默认。
- 内置浏览器实测（临时数据目录 + 写入护栏）。
- 干净检出对照：归档 + 本机 5 个数据文件，预期只剩 2 条非 git 目录用例失败。

## 八、文档同步

- `CUSTOM_SKILLS.md` 双镜像（6.3 条件分支 `target_count`、5.5 治疗 `split_among_targets`）；`cheatsheet.md` / `rules.md`（先压缩）。
- 战法文档：`battle_arena/README.md`、`battle_arena/data/README.md`、项目阅读指南（版本表 v5.41 行、附录 A）、AI 协作日志新增条目、暂未实现清单（跨来源刷新边界一条）。
- 立绘文档：`data/README.md`、`docs/CUSTOM_GENERALS.md` 双镜像、`battle_arena/README.md` 立绘两行、`Guide/维护注意事项.md`。
- 顺手：`sanzhan-skill-maker/SKILL.md`「固定事实」更新为当前值。
- Gemini 的装备锻造动画内容逐字不动；`AI协作日志.md` 只新增条目。

## 九、拆包

- **第一波（并行）**：P1 框架两键 ∥ P3 立绘迁移（含其文档）。
- **第二波（第一波合入后）**：P2 两个战法（含暂未实现清单一条）∥ P4 文档收口。

## 十、收尾

集成全量与校验 → 干净检出 → 主会话探针与浏览器实测 → 本机数据迁移 → 主树快进 → 全量 → 版本化提交 `feat: v5.41 …` → `u-<12 位短SHA>` 标签双推 → 清理工作树 → 更新记忆。

## 附录：执行记录

### A.1 调研与环境（2026-12-31 ～ 2027-01-01）

- 计划阶段三路只读调研：① 战法机制现状（嘲讽 `taunt` 管普攻、挑拨 `provoke` 管「随机敌军单体 / 群体」战法目标；控制类默认已持有再施加无效，`refreshable: true` 放行；`recovery` 无平分机制；`DAMAGE_DEALT` + `subject_side: TEAM` 含自己、持续伤害跳伤也派发）；② 立绘地址读写链路（`GENERAL_META_KEYS` 含 `image`、唯一写入口 `_set_general_image`、更新保护清单）；③ 入库流程与来源（slgsim 索引 417 条 + sitemap 均无这两个战法）。
- 调研中发现条件分支动作选目标时不带数量，无法「对本次随机选中的 2 个敌军逐个判断」→ 增补为框架键 `target_count`；用户对因粮于敌选「按实际人数重新平分」→ 原三分支写法（33 / 22 写死）无法满足，改为 `target_count: [1, 3]` + 治疗平分键 `split_among_targets`。
- 用户裁决四项：敌军群体 = 随机 2 人；受伤提升持续 2 回合；人数不足按实际人数重新平分；触发范围 = 每次伤害都触发（含持续伤害跳伤、多段逐段、无上限）。执行方式按用户指示：子代理 5-3-flash（思考度最大），主会话只监控核查。
- 基线 main `e65f47ac565f`，全量 2863 / 198 文件。工作树 `.zcode/worktrees/{integrate,p1,p3}`（第二波加 `p2`、`p4`），各树同步本机 5 个数据文件副本（不同步 samples）。

### A.2 第一波 P3 立绘迁移（提交 `ac46c60` + 复核补漏 `ae7acb2`）

- 代码：`GENERAL_META_KEYS` 去掉 `image`、新增 `GENERAL_IMAGE_KEY`；`normalize_config` 显式保留 `image`；`default_battle_state()` 加 `image: None`；`load_general_configs` 对随库 config 残留的 `image` 键读侧丢弃。「典藏优先、否则原皮」抽成 `_preferred_portrait_item`，点亮典藏联动与推导默认共用；`_derive_default_image` 在 `build_catalog` 里对合并视图推导（立绘目录只扫一次建索引，目录缺失降级 `None`）；`create_general` 提案里的 `image` 收进 data 半边；`split_general_config.py` 逻辑不变（直接引用白名单）。
- 数据迁移（树内副本）：config 带 `image` 键 79 条（非空 75）→ 0 条；data 非空 75 条。主会话独立核对：`general_config.json` 差异 −79 +0 全是 `image` 行，89 个条目逐条只少该键；data 75 条非空逐武将与迁移前一致。
- 测试：`ImageMigrationTests` 3 例（写操作只动 data、无值时推导且不落盘、随库残留键被忽略）；既有归属断言翻转；`test_portrait_delete_updates_listing_and_image` 固定「未点亮典藏」起点。全量 2866 OK。
- 复核打回三处：`CUSTOM_GENERALS.md` 双镜像文件分工表（第 18 行）漏改；`test_data_files.py` 的「`generals.json` 不得回添已迁字段」清单应保留 `image`（任务书措辞误导）；`tools/normalize_data.py` 文件头注释。补提交后通过。
- 主会话全库搜索漏网表述：阅读指南 `:213`（目录树注释仍写「立绘」在 config）、`WEB_UI_PLAN.md:471`、维护注意事项 `:193`（已知问题行）留给文档收口包。

### A.3 第一波 P1 框架两键（提交 `304d1c9`）

- `conditional` 的 `target_count`：解析复用 `_parse_count_range`（与 damage / state 同一套中文报错），`ConditionalActionSpec` 加 `target_count_min/max`，`_execute_conditional` 透传数量；不写时为 1。写到 `SELF` / `FIXED_ALL_*` 等不消费数量的目标上时解析期不报错、执行期忽略，与 damage / state 既有行为一致。
- `recovery` 的 `split_among_targets`：`RecoverySpec` 加布尔字段；`_execute_recovery` 目标确定后 `share_count = 实际目标数`，`heal_coefficient` / `amount` 基值除以 N 后再走既有流程（`coefficient_bonus` 加成项不平分）。
- `validate_skills.py` 只有条目顶层键与动作类型清单，两个动作内部键由真实解析器校验（只补注释）；`test_action_field_consumption` 走「执行器读取」路径无需登记。
- 新测试 `test_conditional_target_count.py` 13 例、`test_recovery_split.py` 8 例（含候选不足按实际人数重平分、平分后进阶系数照常）。
- AI 导入提示词：`cheatsheet.md` 21,922 → 21,872 字符；三查询实测 69,758 / 71,748 / 65,315，最紧查询余量 252（`rules.md` 未加说明）。子代理提示：提示词长度处在「章节装填悬崖」——再压缩 `rules.md` / `cheatsheet.md` / `CUSTOM_SKILLS.md` 5.5 节约 100 字符会多装一节、使最紧查询跳涨约 570 字符，文档包不得大幅压缩这三份。
- 主会话亲自重跑两个新测试 + 守门 + 金样（未重生成）共 100 例通过——不写新键时全库战法行为零变化。

### A.4 第一波集成（`cccbbd5`）

- 集成分支 = 基线 + P3 + P1，集成全量 `Ran 2887 tests OK (skipped=2)`（2863 + 3 + 21），200 个测试文件。

### A.5 第二波 P2 两个新战法（`02a8b03` → 复核打回 → `0cd554b` → 再打回修引擎）

- 首轮 `02a8b03`：虎踞零陵 / 因粮于敌入库（自定义组，`skill_config.json` 171 → 173、`meta.json` 137 → 139），两个测试文件 22 例，全量 2909；暂未实现清单条目 38（同 ID 控制状态跨来源并存不互刷）。
- **主会话探针发现「目标发布 ≠ 实际施加」**：虎踞零陵首轮写法是「顶层目标 + 动作内 conditional 自选 2 人」，敌 3 人时 210 次成功发动有 141 次发布的目标与实际施加的不是同一批。根因是既有框架行为——调度器解析载体目标后立即发布，随后执行用户动作时只传首个目标，conditional 再独立随机一次（两次抽样）。打回：`execute()` 新增顶层参数 `carrier_targets`（实例态、嵌套沿用、finally 恢复）+ conditional 新增 `iterate: "SKILL_TARGETS"`（遍历载体目标组的存活单位；无载体时空集不执行；与 `target_count` 同写解析期中文报错）。
- 续作 `0cd554b`：上述两处落点在 `action_executor.py`（`execute` 签名与恢复、`_execute_conditional` 分支）、`active_skills.py`（用户动作处传入 `unique_targets` 对应单位）、`config.py`（三个 iterate 分支套校验）；虎踞零陵改用该写法（每次施放少一次随机抽样）；新增框架测试 `test_conditional_skill_targets.py` 5 例、发布一致性测试改敌 3 人锁 100%；`cheatsheet.md` 净减 1 字符、最紧查询余量 252 → 249（来自 `CUSTOM_SKILLS.md` 6.3 行补句被路由带入；约束「净增 ≤ 0、余量 ≥ 150」满足，**接受不再压缩**——提示词处在章节装填悬崖）；暂未实现清单新增条目 39（既有「顶层目标 + 动作内自选目标」战法同样发布不一致，本版只记录、不改它们的数据，是否迁移待用户逐条裁决）。主会话亲自重跑金样（未重生成）+ 新框架测试 + 两战法 + AI 导入提示词共 154 例通过。
- **主会话探针复测发现引擎崩溃**：敌 2 人、seed 146、第 7 回合，`ValueError: unsupported Skill target-policy boundary`。根因在引擎挑拨目标适配器 `sgs_v2/battle_core/provocation_integration.py`——被挑拨者发动「随机 N 人」战法且候选人数 < N 时直接返回「不支持的边界」；基类目标选取早在 2026-11-16 就按用户口径废除了同类边界（「群体目标数不足时回落到存活数」），这里是漏改。库内此前零使用挑拨，这条路从未被走到；虎踞零陵上线后对方任何「随机 N 人」主动战法在我方减员后都会触发，必须修。修法：删除该分支，落到常规「必须包含施加者」，由基类回落数量。主会话已在仓库外临时副本（`0cd554b` 导出 + 临时补丁）上验证 seed 146 不再崩溃。

### A.6 暂停点（2027-01-01，用户休息，续作从这里开始）

| 项 | 状态 |
|---|---|
| 主树 | `main = e65f47a`（v5.40），未动；本机数据迁移未做 |
| `integrate` | `cccbbd5`（P3 + P1，全量 2887） |
| `p2` | `0cd554b`，**未合入集成**——挑拨崩溃待打回第三轮 |
| `p4` | `96b1710`（第一步已复核），第二步等终值通知 |
| 主会话探针 | 因粮于敌 ✓、立绘 ✓；虎踞零陵在 `0cd554b` 上因崩溃未跑完 |

**续作步骤**：
1. 打回 P2（同一个子代理，新提交）：删 `provocation_integration.py` 里「被挑拨者发动 CHOOSE_N 且候选数 < N → 不支持的边界」分支，落到 `required_target_ids=(source_id,), preserve_cardinality=True`；无引用的常量 `PROVOCATION_CHOOSE_N_INSUFFICIENT_RULE_ID` 一并删；新测试（候选只剩施加者 1 人 / 候选 2 人 < N=3 回落为 2 人 / seed 146 阵容回归 / 施加者已阵亡维持原模式）；登记 `Guide/引擎说明/VENDORED_ENGINE_NOTICE.md`（照 v5.40 条目格式追加 v5.41 批）；暂未实现清单条目 38 补记「挑拨多实例并存时目标策略仍是不支持边界」（如实测，不修）；金样零变化 + 全量。P2 存疑 1（最紧查询余量 252 → 249）**接受不再压缩**；存疑 3（条目 39 迁移范围）本版不动，收尾时列表交用户裁决。
2. 复核 → 合入 `v541/integrate` → 探针 `huju 200`（敌 2/3 人发布 == 实际、含 seed 146）。
3. 通知 P4 第二步：回填终值（全量 = 2914 + 第三轮新增、测试文件 203 个、P2 两文件用例数、VENDORED v5.41 条目、引擎修复一句）、`git merge v541/integrate`、`--counts` 全 OK；追加事项：`WEB_UI_PLAN.md:471` 同句过期表述、阅读指南 `:427` / `:212` 过期数字、协作日志「文档五份」与「P2 尚未合入」改完成态、README 更新说明补全量 Ran 行、两战法一句话效果描述。
4. 集成全量 / `validate_skills.py`（含 `--counts`）/ 三对镜像 cmp / 干净检出对照 → 内置浏览器实测（临时数据目录 + 写入护栏）→ 本机数据迁移（备份 → split 工具 → 核对 config 0 条、data 75 条非空）→ 主树快进 → 全量 → 版本化提交 → `u-` 标签双推 → 清理五棵工作树与 `%TEMP%\zcode-v541\` → 记忆改写为落地记录。

**探针**（`C:\Users\Administrator\AppData\Local\Temp\zcode-v541\`，位置传参 `<battle_arena 目录> <模式> [参数]`）：`probe2_v541.py` 模式 `huju [seeds]` / `yinliang [seeds]` / `yinliang2 [seeds]` / `yinliang3 [seeds]` / `portrait [uid]`；`find_crash.py <目录>`（400 局扫崩溃）、`crash_scene.py <目录> <seed> <敌人数>`（崩溃现场）、`count_provoked.py`（未跑完）；副本 `base-02a8b03\`（打回前写法，反向验证用）与 `fix-probe\`（`0cd554b` + 临时补丁）。目录若被清理，重新 `git archive` 导出即可。

### A.7 续作：用户两项裁决（2027-01-01，逐字）

> 1.五兵之烈、火烧连营等既有战法同样存在「发布目标 ≠ 实际目标」迁到新写法。2.一个目标已有挑拨时，不允许再被施加挑拨，除非像虎踞零陵一样描述里写明会刷新，那么就是新的挑拨覆盖旧的挑拨，一个目标不允许存在两个挑拨状态。

- **裁决 1 → 条目 39 迁移**：既有「顶层目标 + 动作内自选目标」的战法迁到 `iterate: SKILL_TARGETS`。先只读盘点全名单（逐条对照描述判断「动作内选的就是本战法目标」还是「描述里是另一批目标」），迁移实施在 P2 第三轮合入集成后另派一包（避免与第三轮在 `skills.json` / 暂未实现清单上冲突）。
- **裁决 2 → 挑拨重施规则**：目标已有挑拨（任何来源，含被压制中的）时，默认不允许再施加（无效、不并存、不崩溃）；施加方声明 `refreshable: true`（描述写明刷新）→ 新的覆盖旧的（旧实例移除、施加者 = 新来源）；引擎保证任何时刻一个目标最多一个挑拨实例；目标策略遇到多实例不再崩溃（取最近施加的）。只针对挑拨——嘲讽的跨来源并存仍是条目 38 现状。
- **拆包调整**：P2 第三轮 = 挑拨候选不足崩溃修复（A.5）+ 挑拨重施规则 + 测试 + `VENDORED_ENGINE_NOTICE.md` v5.41 条目 + 文档（条目 38 挑拨部分改写、`CUSTOM_SKILLS.md` 双镜像重施规则表加挑拨特例）。收尾步骤相应变为：第三轮合入 → 迁移包 → P4 第二步 → 集成全量 → 浏览器实测 → 本机迁移 → 主树快进。
- **主会话现状探针**（打回前副本，两个不同来源的挑拨先后施加到同一批敌人，脚本 `provoke_reapply_now.py`）：已有挑拨、第二来源不带刷新 → 已被拒（`REAPPLY_ALREADY_HELD`，战报「已持有【挑拨】，施加无效」），单实例，被挑拨者的随机两人战法实际目标 = 施加者 + 另一人——「默认不允许再施加」现状已满足；第二来源带 `refreshable: true` → 跨来源**并存**成两个实例，被挑拨者一发动战法就崩溃（`len(active) != 1`）——要改成「新的覆盖旧的」；单来源而我方只剩 1 人 → 崩溃（候选不足）。
- **探针坑**：动作不写 `target` 就是作用于自身（`_select_action_targets_base` 的 `if not target_mode: return [actor]`），顶层 `target` 不会下发给 `actions` 里的动作——探针战法的 `damage` 写在 `actions` 里却没带 `target`，伤害打到了自己，一度被误当成「挑拨把战法引向自己」。库内真实写法是 `group` 自带随机目标、组内动作继承（五兵之烈）或动作自带 `target`。

### A.8 第三轮 `7db4a78` 已复核合入；迁移范围重定（2027-01-01）

- **第三轮（P2，`7db4a78`）**：引擎 `provocation_integration.py` 删除「候选不足 → 不支持边界」与「多实例 → 不支持边界」两处，目标策略取最近施加的生效实例；冲突适配器改为「声明刷新 → 覆盖最近实例 / 未声明 → 拒绝」（引擎原生路径的后备，JSON 施加路径不经过它）。框架 `action_executor.py` 施加入口加挑拨特例：目标已有他源实例时，声明 `refreshable` → 移除他源实例后照常施加（`STATE_REMOVED` + `STATE_APPLIED`），未声明 → 不施加（此前 `reapply_blocked` 已按「已持有，施加无效」拒绝）；同来源仍走既有刷新路径。实测现状：跨来源不带刷新本来就已被拒；带刷新原本并存成两个实例后崩溃。新增 `test_provoke_rules.py` 11 例；`VENDORED_ENGINE_NOTICE.md` 追加 v5.41 批；条目 38 挑拨部分改为已实现；`CUSTOM_SKILLS.md` 双镜像重施规则表加挑拨特例行。主会话亲自跑闸门 165 例通过（金样零变化）、崩溃种子跑通、重施探针符合裁决。子代理如实备注：状态转移管线把挑拨转移给已持有挑拨的目标时不经冲突适配器，理论可瞬时并存（目标策略兜底不崩）——记入清单。
- 合入集成 `9c395a3`（P3 + P1 + P2 三轮）。
- **用户对写法的口径（2027-01-01，逐字要点）**：「让战法内部的动作目标强制服从战法本身的目标……是不合理的，很多战法的目标包含了敌我全体，但其必定发动的效果目标只包含自身或我军……将战法顶层目标写成自身，然后内部动作再各自声明目标，这才是合理的。」→ 顶层写自身 / 全体、内部动作各自声明目标是合理写法，**不属于「发布 ≠ 实际」问题，不迁**（火烧连营 + 另 17 条同族）；`iterate: SKILL_TARGETS` 只是条件分支的可选取值（沿用顶层已选中的那批目标、不另抽一次），不写时行为不变。
- **用户反馈（已存记忆 `explain-plan-and-impact-before-asking`）**：「你下次说要更改写法的时候不能直接问我是否同意，你要说清楚你的计划和改动的影响再征询我的意见。」
- **五兵之烈的做法（用户裁决，逐字）**：「弓兵分支内再嵌套分支，60%概率覆盖目标为敌军全体，否则伤害动作目标不变。」——与描述「目标数 +1」等价（每队最多 3 人）。
- **待迁同类（顶层已选目标、动作内对同一批人重复随机）**：五兵之烈 / 十面埋伏 / 将门虎女（随机 2 人再随机 2 人）+ 夺魂挟魄 / 神机莫测（随机 1 人再随机 1 人）。影响：每次发动少一次随机抽样（随机流变化 → 金样重生成并逐条归因）、各自专项测试更新、条目 39 改写。已向用户讲清计划与影响后重新征询范围。

### A.9 迁移包派出；集成 `9c395a3` 验证；浏览器实测第一轮（2027-01-01）

- **用户确认迁移 5 条**（讲清计划与影响后）：五兵之烈（弓兵分支按「60% 概率覆盖目标为敌军全体」的嵌套分支做）、十面埋伏、将门虎女、夺魂挟魄、神机莫测；合理写法的 18 条不动、只改清单表述。迁移包 P5 在工作树 `.zcode/worktrees/p5`（分支 `v541/p5`，基于集成 `9c395a3`）执行：5 条数据 + 新测试 `test_skill_targets_migration_v541.py` + 受影响既有测试 + 金样重生成与逐条归因 + 条目 39 / 38 文档 + `CUSTOM_SKILLS.md` 双镜像 6.3 补一句 + README 两处；`cheatsheet.md` / `rules.md` 不动。
- **集成 `9c395a3`**（P3 + P1 + P2 三轮）：全量 `Ran 2925 tests OK (skipped=2)`；`validate_skills.py` 全过（三战 139 / 测试 34）；`--counts` 报 11 处文档计数待回填（README `:207` / `:991`、阅读指南 `:5` / `:57` / `:415` / `:482` / `:484`）；三对镜像（`ROUND_PHASES.md` 在 `Guide/对战回合与阶段说明/`、`CUSTOM_GENERALS.md`、`CUSTOM_SKILLS.md`）逐字节一致。探针：400 局扫崩溃 0 次（敌 2 / 3 人各 200 局，含 seed 146）；虎踞零陵 `huju 200`——敌 2 人 643 次、敌 3 人 704 次成功发动全部零违规（「目标发布 ≠ 实际施加」0 次，打回前是 210 次里 141 次；被嘲讽者普攻 1638 + 2189 次全部指向施加者；刷新 / 受伤提升落点 / 单实例 / 时长全对）；因粮于敌带跳伤阵容 696 段（直接 591 + 跳伤 105）逐段触发、各档合计持平。主会话三项探针（虎踞零陵 / 因粮于敌 / 立绘）至此全部通过。
- **内置浏览器实测第一轮**（临时数据目录服务，端口 8141，`%TEMP%\zcode-v541\serve_temp_v541.py`）：战法库「自定义」分组两条可见、描述逐字、类型 / 发动率 / 标签正确；布阵页可携带；种子 1–5 与 7 对战正常，战报行齐全——首次命中「目标：A、B，施加状态 嘲讽、挑拨」，再次命中「状态【嘲讽】被刷新」「【挑拨】被刷新」+ 目标与自身「获得状态【受到伤害增加】」，两目标都刷新时自身第二次是「被刷新」（不可叠加），未处于的目标只有控制状态；到期与被净化移除；被嘲讽者普攻全部指向施加者、被挑拨者发动的随机两人战法目标必含施加者；因粮于敌每段伤害后都有治疗行，两人各 200 / 三人各 134 / 单人 385。详情页：重置 → 典藏 / 动态可点、立绘回原皮；点亮典藏 → 立绘切典藏、「典藏皮肤已激活，自由属性点上限 +10。」；立绘页典藏「切换」→ 「已切换为「典藏」立绘。」；全程只写临时副本的 `general_data.json`（随库 `general_config.json` 立绘键 0 条）。武将库卡片可访问名里的「无立绘」是图片替代文字，截图确认立绘都正常显示。
- **实测环境教训**（已更新记忆 `temp-data-server-reload-catalog-trap`）：handler 里 `set_skin_flag` / `select_portrait` / `save_portrait` / `delete_portrait` 四个接口不传 catalog，函数内回退到全局 `load_catalog()` = 真实数据目录——第一次点「典」打到的是真实目录，只因真实数据里该武将典藏已点亮而提前返回没写入；开测前的护栏探针也因同一原因「提前返回」而属于无效验证。修正启动脚本（包装四个函数注入临时 catalog）、把真实两文件备份到仓库外后重做探针：选典藏未点亮的刘秀，返回 `changed: true` 且临时副本更新，真实两文件 md5 / 修改时间 / 目录清单与备份一致。

### A.10 迁移包 `3eb98e3` 复核合入；集成 `a492e19`；浏览器补测（2027-01-01）

- **迁移包（P5，`3eb98e3`）**：只动 `skills.json` 的 5 条——十面埋伏 / 将门虎女：`group`（自带随机 2 敌）→ `conditional { conditions: { iterate: SKILL_TARGETS } }`；夺魂挟魄：steal 去掉自带单体目标、外包 `conditional SKILL_TARGETS`；神机莫测：混乱施加外包 `conditional SKILL_TARGETS`，第二段「对自身以外全体判定」不动；五兵之烈：外层 `conditional(iterate SELF)` 武器分支派发器保留，攻击段改为 `conditional(iterate SKILL_TARGETS, branches: [{}])`，弓 60% 分支的 override 由 `target_count: 3` 改为 `iterate: FIXED_ALL_ENEMIES`——60% 只判一次、全体只结算一次，其余五分支逐字节未动。框架零改动。`skill_config.json` 描述未改。新增 `tests/test_skill_targets_migration_v541.py` 9 例；`test_st_wu_bing_zhi_lie.py` 结构断言改新形状；`test_branch_overrides_rewrite_v516.py` 神机莫测 15 条签名重算（14 变 1 不变，逐行归因）。金样 `test_unified_parity` 3160 案零变化（5 条都是 `actions` 型，不在原生简写金样集合）——未重生成。文档：暂未实现清单条目 39 改 🟢 已迁移并列 16 条合理写法、条目 38 补状态转移管线一句；`CUSTOM_SKILLS.md` 双镜像 6.3 补一句；README 两处。子代理如实备注：「嵌套分支」落在 iterate SELF 的分支层（放进按目标遍历的攻击段内部会掷两次 60%、打两次全体）；战报「目标：…」行显示本次伤害目标集合；夺魂挟魄重复偷同一目标时刷新不发目标侧事件（观察盲区）；临时脚本在 `F:\game\tmp_v541_p5\`。
- **主会话复核**：闸门 193 例通过（金样零变化）、`validate_skills.py` 全过、镜像一致；主会话探针（`migration_probe.py`，80 种子 × 4 回合，敌 3 人全存活，只看迁移段）——十面埋伏 72 / 将门虎女 131 / 夺魂挟魄 115（另 4 次刷新盲区）/ 神机莫测 121 / 五兵之烈 72 次「发布 = 实际」，迁移前副本分别 45 / 72 / 78 / 81 / 56 次不一致。探针口径教训：同一战法的其它段（十面埋伏后半段、神机莫测第二段对自身以外全体判定——含友军，描述原文如此、虎嗔触发器的后续伤害、夺魂给自身的属性）不能算进「迁移段实际目标」。
- 合入集成 `a492e19`；集成全量与 `--counts` 在跑；P4 第二步已通知（含合并冲突处理：`data/README.md` 的 `skills.json` 行、README 更新说明）。
- **浏览器补测**（重建副本后，关银屏〔携带夺魂挟魄〕/ 程昱 / 贾诩 vs ST曹彰 / 刘秀 / 徐庶，种子 1–6）：将门虎女「目标：徐庶、ST曹彰」两人各受伤并获得虎嗔；五兵之烈「目标：关银屏、程昱」两人各受伤；夺魂挟魄「目标：徐庶」单体；十面埋伏禁疗 / 叛逃落在载体 2 人、后半段谋略伤害打有负面状态的 3 人；神机莫测第一条混乱落在发布的单体、第二段按描述对自身以外全体判定。

### A.11 P4 文档包合入；干净检出对照发现并修掉测试对本机数据的依赖；本机迁移（2027-01-01）

- **P4 文档包复核与合入**（`92bd85d` → 集成 `3e9f5e7`）：9 份文档 65 增 / 44 删，代码、数据、测试零差异。Gemini（Antigravity）锻造动画内容逐字未动（协作日志 14 行 / WEB_UI_PLAN 20 行 / README 5 行原样保留；阅读指南头部两行只是纯插入 v5.41 的「最近核对」内容）。README 更新说明两条（v5.41 主条目与「目标发布迁移」条目）都保留；挑拨规则在逐字引用用户裁决后补了一句实现落点（不含数值）。`--counts` 17 项 OK、三对镜像一致；集成全量 `Ran 2934 tests OK (skipped=2)`；`tests.test_ai_pipeline` 49 例 OK。
- **干净检出对照发现测试缺陷**：归档 `3e9f5e7` + 本机 5 个数据文件（未迁移形态）跑全量，比预期多 1 条——`test_general_config_split.LoadMergeTests.test_load_merges_meta_and_data` 报 `KeyError: 'image'`；再查「完全没有 `general_data.json` 的全新克隆」形态：v5.40 基线本来就有 62 条既有失败（装备 / 兵种 / 武将选择等测试依赖本机数据文件，范围外未动），v5.41 相对基线新增 4 条（`test_web_data` 的 `ImageMigrationTests` 三条 + `WebDataTests.test_portrait_delete_updates_listing_and_image`）。根因：`general_data.json` 不进 git，P3 在工作树里跑过迁移工具，工作树的数据文件是已迁移形态，测试在那儿通过，掩盖了对本机数据文件内容 / 存在的依赖。产品代码没有问题——新代码读旧形态数据（条目无 `image` 键）与无数据文件都正常：`build_catalog` 119 名武将，展示走推导默认（典藏已点亮 → 典藏，否则原皮）。
- **修复**（子代理，P3 树快进到集成后提交 `b2aecad`，8 个文件 = 2 个测试 + 6 个文档计数，产品代码与数据零改动）：`test_general_config_split` 四处改成「在临时副本里显式写入已知值再断言」——`test_load_merges_meta_and_data`（level 33 / CAVALRY / 合并演示.png）、`test_total_attributes_recomputed_from_library`（原断言 405.7 隐含依赖本机 level 50 / 加点 93，改写入 level 40 / 加点 30 → 319.7）、`test_split_tool_idempotent`（幂等改为两次运行互比，不再拿真实 data 目录当基准）、`test_meta_only_general_falls_back_to_level_one`（unlink 前判存在）；新增旧设备形态用例 `test_legacy_data_entry_without_image_key_derives_portrait`（data 条目在但没有 `image` 键 → 读取不抛异常，典藏点亮推导典藏立绘、熄灭推导原皮）。`test_web_data` 四处：`ImageMigrationTests._temp_data` 在副本没有数据文件时补最小空文档、条目缺失按 `default_battle_state()` 起底、重置前重建 catalog。用例 2934 → 2935（测试文件仍 205）。子代理报的「疑似产品问题」（重置立绘时用传入 catalog 里的展示值判断是否已在原皮）经核实不是缺陷：`/api/general/config` 每次请求都 `_reload_catalog()`，拿到的是新鲜值；它测试里遇到的失败是持有了写操作之前的旧 catalog。
- **三形态核对**：已迁移形态——集成全量 `Ran 2935 tests OK (skipped=2)`（三个全量并行跑时出现过 1 条守护握手时序用例与 1 条端口探测用例偶发失败，单独跑 4 遍与串行全量都通过，判定为并行负载 / 端口冲突）；旧形态数据文件——干净归档全量只剩 2 条既有的非 git 目录失败；无数据文件——与 v5.40 基线差集新增失败为无（62 → 56 条）。
- **本机迁移（顺序修正）**：原计划写的是「主树快进 → 跑拆分工具」，但一快进，随库 `general_config.json` 就被换成已删 `image` 的版本，本机 75 条立绘地址会来不及搬。改为：先用集成树 `tools/split_general_config.py --data-dir <主树 data>` 处理旧 config → 核对 → `git checkout` 还原 config → 快进。迁移前把 `general_config.json` / `general_data.json` / `test_team_config.json` 备份到仓库外（`%TEMP%\zcode-v541\real_backup_final\`，md5 `2154935e19` / `c632529dd8` / `cb4b7c05`）并存下迁移前的 79 条 `image` 映射。结果：config 与集成版本逐字节一致（89 条、`image` 键 0）；data 79 条带键 / 75 条非空，逐武将等于迁移前 config，除新增键外零差异；`test_team_config.json` 字节不变。预演时另确认：如果不迁移只靠推导默认，ST马岱会从手选的原皮变成典藏（它典藏已点亮）——本机迁移把手选原皮保留了下来。
- **主树**：`main` 快进到 `b2aecad`；主树全量 `Ran 2935 tests OK (skipped=2)`、`--counts` 17 项 OK、三对镜像一致；用主树新代码实测 119 名武将中迁移前有展示地址的 75 名全部不变；五个本地数据文件除 `general_data.json` 新增立绘键外 md5 未变。

# 恐惧重分类 + 四键生效修复 + 网页端卡片取数（v4.97 计划）

> 创建：2026-12-13；同日按用户第二轮裁决更新（四键全部修正为生效；P1/P2 确认）。
> 用户裁决原话：
> 「1.恐惧设为负面状态、控制状态，可净化，走等级净化机制。」「修复网页端中间槽位空着时，靠右武将的战后卡片取不到数据。」
> 「1.特殊状态的rate_floor、heal_by_damage的target_count、cleanse 动作 max 写区间（包括cleanse写[1,2]也需要修正为在1,2间随机取数）和 state / recovery 动作 target_count 写区间都应该修正为生效；2.恐惧进控制清单后刚毅/洞察对它一并生效，重复施加恐惧 = 施加无效不刷新。」
> （"rate / recovery 动作"按上文理解为 **state** / recovery 动作。）
> 本文件为计划，**尚未实施**。执行前先读本文件。

---

## 0. 本轮确认结论（2026-12-13 实测，只读探针，未改任何文件）

### 0.1 缩放 `a` 的取整现状：**取完整数（带小数），不取整**

- 代码：`config.py:322-326` 注释「2026-11-17：a 支持小数（不再向上取整）」，`AttributeScaling.__post_init__` 直接 `float(self.a)`；`factor()` 用原值 `(属性 + a) / b × c`。
- 实测：`a=50.5, b=100, c=1, 属性=100` → 倍率 **1.505**（ceil 会是 1.51）；`a=-0.5` → **0.995**。
- **过时的只有两处 docstring**：`config.py:299-300`、`scaling.py:12-13` 仍写「按 ceil(a) 向上取整」→ §4 顺带修正。

### 0.2 特殊状态**效果级** `rate_floor`：**死键（不生效）——本次修为生效（§3 C-1）**

- `data/skills.json` 两处写在 `special_states.*.effects[]` 内：`cang_qi`（藏器）`0.3`、`ze_shi`（择时）`0.18`。
- 证据：`SpecialStateEffect` 无 `rate_floor` 字段；`_parse_special_state_effect`（config.py:5466）逐键读取、多余键静默忽略；`build_special_state_params`（special_states.py:566）冻结只乘 `inline_scaling_factor`，无 floor 夹取。
- 实测：施加者 `DEFENSE=0` → 藏器冻结 `rate=0.2`（若生效应 0.3）；`ATTACK=0` → 择时 `rate=0.08`（应 0.18）。
- 生效的另一层（不动）：定义顶层 / 状态条目级 `rate_floor`（config.py:5929 → `_merge_special_state_defaults` → `action_executor.py:1228`）——傲睨王侯 0.15 正常。
- 行为影响面：仅藏器 / 择时两个状态、且仅持有者防御 < 146.5 / 攻击 < 192.5（缩放倍率 < 1.5）时幅度被抬回下限；默认属性（293/385 → 倍率 2）行为不变。

### 0.3 三个静默/崩溃问题：详细例子与影响（复现要点留档；修复见 §3）

**C. `heal_by_damage` / `settle_dot` 带 `target_count` → 解析期 `NameError`**

```jsonc
"actions": [{ "type": "heal_by_damage", "ratio": 0.3,
              "target": "CHOOSE_N_RANDOM_TEAM", "target_count": 2 }]
```

- `NameError: name '_parse_target_count_fields' is not defined`（`config.py:4531` 与 `4567` 调用了不存在的函数；不带 `target_count` 正常）。
- 解析期崩溃、非 ConfigError、无 JSON 路径；网页端落 `except Exception` → **HTTP 500「服务器内部错误：name … is not defined」**（web_server 只把 ConfigError 包装成 400 中文）。
- 库内 3 处 `heal_by_damage`/`settle_dot`（非攻制胜、锦帆军、水淹七军）都**不带** `target_count` → 修复零既有影响。

**D. `cleanse` 动作 `max` 写区间 → 静默变成「不限数量」**

```jsonc
"actions": [{ "type": "cleanse", "max": [1, 2], "target": "SELF" }]
```

- 解析层把区间解析进 `max_min/max_max`，但 `CleanseActionSpec` 只有 `max` 单字段，构造时（config.py:4482）区间被丢弃 → `CleanseSpec(max=None)` = 不限数量。
- 实测（3 个可净化减益在身）：`max:[1,2]` → **3 个全被净化**（与不写 `max` 相同）；`max:2` → 正常移除 2。
- 不对称：`dispel` 动作同写法正常（追亡夺气在用）；顶层简写 `cleanse` 写区间**报错**。→ §3 C-3 两层都修。
- 库内 9 处 cleanse 动作：8 处不写 `max`、1 处 `max:1` 整数 → 修复零既有影响。

**E. `state` / `recovery` 动作 `target_count` 写区间 → 静默按「未写」（缺省 1 人）**

```jsonc
"actions": [{ "type": "state", "state_id": "weakness", "expires_round": 3,
              "target": "CHOOSE_N_RANDOM_ENEMIES", "target_count": [2, 3] }]
```

- `parse_state_spec` / `_parse_recovery_spec` 的 `target_count` 只收整数，区间静默丢弃；`CHOOSE_N_*` 缺省 1 人。
- 实测：3 敌军 `[2,3]` → **1 人**中状态（与不写逐种子相同）；recovery 7 种子受治疗人数 `[2,3]` 与不写分布完全一致（0,0,1,1,0,1,1），`2` 为（1,1,2,1,1,2,1）。→ §3 C-4。

---

## 1. 改动 A：恐惧重分类（负面 + 控制，可净化，走等级净化机制）

### 1.1 现状（2026-12-13 核对）

| 层 | 现状 |
|---|---|
| 引擎 `state_classification.CONTROL_STATE_IDS` | **已含 `fear`**（`is_control`、`CONTROLLED_ENEMIES`）——不动 |
| 框架 `removability.state_side("fear")` | 返回 `None` → 驱散/净化都不作用 |
| 框架 `removability.CONTROL_STATE_IDS`（11 态） | 不含 `fear`（重施 ONCE / `source_has_control_state` 不算它） |
| removable 推导 | 按来源类型：梦·威震华夏 = ACTIVE → `true` |
| 免疫 | `immune_state` 名单含 `fear` 照常拦新施加 |

### 1.2 目标口径（用户裁决，含第二轮确认）

1. 恐惧 = **负面状态（debuff）**：可被**净化**（cleanse）；驱散（dispel）仍只作用增益。
2. 净化走**既有等级机制** `dispeller_can_remove_source`（施放者类型 ≥ 来源类型 6×6 表），不新建机制；梦·威震华夏为 ACTIVE 来源（最低档）任何类型可净化。
3. 恐惧 = **控制状态**：引擎清单已含；框架 `CONTROL_STATE_IDS` 补入（11 → 12 态）。
4. **（P1 已确认）** 刚毅 / 洞察对恐惧一并生效：敌方施加恐惧可被刚毅拦截；刚毅施加时的净化、洞察的施加时净化把已身恐惧算控制。
5. **（P2 已确认）** 重复施加恐惧 = 「施加无效」：不刷新时长、不换来源、不耗施加骰、不过刚毅（控制类 ONCE 缺省路径）。

### 1.3 改动点（全部框架层，引擎零改动）

1. **`removability.py`**：`state_side` 让 `fear` 返回 `"debuff"`（加入 `DEBUFF_STATE_IDS` 或显式分支，以实现顺手为准）；等级表不动。
2. **`removability.py` `CONTROL_STATE_IDS`** 加 `"fear"` → 重施 ONCE、`source_has_control_state`、刚毅 / 洞察范围（其负面范围若以该清单为准）随之生效，逐条按 1.2-4/5 验证。
3. **文档**：状态说明（两份清单成员数 12 态 + 恐惧归类行）、CUSTOM_SKILLS 5.2.5 恐惧段 + docs 镜像、README 状态速查恐惧行、skill `cheatsheet.md` 控制行加 `fear`、ROUND_PHASES 恐惧速查行、记忆。VENDORED 不动（引擎无改动）。
4. **数据**：零改动（removable 推导已给 `true`）。

### 1.4 测试

1. 净化移除恐惧：ACTIVE 来源恐惧被 PASSIVE / COMMAND / ACTIVE 净化者移除；COMMAND 来源恐惧被 ACTIVE 净化者拒绝（证明走等级表）。
2. 驱散不作用恐惧；免疫 `fear` 拦新施加（既有用例回归）。
3. 重复施加 → 「施加无效」、时长不刷新（战报行断言）。
4. 刚毅拦截敌方恐惧施加；洞察施加时净化已身恐惧。
5. 恐惧压制行为整体回归（既有 test_fear 全过）。

### 1.5 验证

- 全量基线（1468 通过 / 2 跳过 / 4 既有失败）+ 上述新用例；库内无净化命中恐惧的对局 → parity 预期 0 变化，跑 `--regen` 对照确认；`--counts` 全 OK。

---

## 2. 改动 B：网页端中间槽位空着时战后卡片取数修复

### 2.1 现状（2026-12-13 内置浏览器已复现）

`web/app.js` `unitStatFor(team, slotIndex)` 按界面槽位拼 `{team}{槽位+1}`（右侧卡取 `A3`）；对战请求经 `selectedSlots` 压缩、后端按上阵顺序编号（两人 → `A1/A2`）。复现：A 队「SP马超 / 空 / 许攸」vs「SP荀彧」种子 7——许攸实际 `A2` 剩 9,897，卡片显示 10,000 / 10,000、统计 0、无阵亡角标；兵力条（按 team_id 汇总）正确。

### 2.2 修复方案

- `unitStatFor` 改按**上阵序号**取数（`state.teams[team].filter(Boolean).indexOf(slot)`；映射不到返回 `null` 与现状一致）。`defeated` / `nowTroops` / `fieldSkillStat` / 普攻统计都经它，改一处即可；`teamFinalTroops`、`lineupFingerprint` 勿动。
- 纯前端改动（一个函数），后端 / 数据零改动。

### 2.3 验证与文档

- 内置浏览器：复现场景修复后许攸卡 9,897 / 10,000、统计非 0；满员 / 单人阵容回归；移除武将后 fingerprint 失效照常。`node --check app.js`；test_web_data / test_web_server 回归。
- `WEB_UI_PLAN.md` 4.6 已知问题段改为已修复（v4.97）；阅读指南附录 C/E 相应行。

---

## 3. 改动 C：四个「写了不生效」修正为生效（用户裁决 2026-12-13）

> 统一口径（执行后生效）：
> - **动作级 `target_count`**（`state` / `recovery` / `heal_by_damage` / `settle_dot`）：整数或 `[min, max]` 区间，区间在执行时**随机取数**（与 `damage` 动作 / `group` 现行一致）；**条目级**（`apply_states[]` / `recovery[]` / `effects[]`）维持只收整数（现状报错不变）。
> - **`cleanse` / `dispel` 的 `max`**（动作与顶层简写两层）：整数或区间，区间随机取数（`dispel` 已支持，`cleanse` 动作 + 顶层补齐对齐）。
> - **特殊状态效果级 `rate_floor`**：冻结时生效，顺序与条目级 v4.79 口径一致（`rate × 缩放` → 先夹 floor → 再夹 cap）。

### C-1 效果级 `rate_floor`（藏器 0.3 / 择时 0.18 生效）

- `special_states.py` `SpecialStateEffect` 加字段 `rate_floor: float | None = None`。
- `config.py` `_parse_special_state_effect` 读取 `rate_floor`（number ≥ 0）。
- `special_states.py` `build_special_state_params` 冻结：`rate × rate_factor` 之后 `rate = max(rate_floor, rate)`（只夹 `rate`，不夹 `coefficient`——库内无该组合）。
- 数据零改动。测试：冻结层（防御 0 → 藏器 rate=0.3；防御 293 → 0.4 不变）+ 实战一例（压低持有者防御后普攻降伤 operand ≥ 0.3）。

### C-2 `heal_by_damage` / `settle_dot` 的 `target_count`（修 NameError 并支持）

- `config.py:4529-4531 / 4565-4567`：改用 `_parse_count_range({"target_count": …}, path, default=1, key="target_count")` 取 `(low, high)`。
- `HealByDamageActionSpec` / `SettleDotActionSpec` 各加 `target_count_max: int | None = None`（保留 `target_count` 承载 low，执行侧 `spec.target_count or 1` 既有读法兼容）。
- 执行侧（`action_executor.py` 两动作入口的目标选择处）照现成模式（参考 839-840 行 `count_min = spec.target_count or 1; count_max = spec.target_count_max or count_min`）补区间随机。
- 测试：整数 2 → 2 人；区间 [1,2] → 多种子人数 ∈ {1,2}；不带 → 原行为；解析不再抛 NameError。

### C-3 `cleanse` 的 `max` 区间（动作 + 顶层简写）

- `action_specs.py` `CleanseActionSpec` 加 `max_min: int | None = None` / `max_max: int | None = None`（与 `DispelActionSpec` 同构）。
- `config.py` 动作解析（4476-4482）构造时传入 `max_min/max_max`；顶层简写段（3039-3057）放开区间（与顶层 `dispel` 一致，原来写区间报错）。
- `action_executor.py` `_execute_cleanse` 照 `_execute_dispel`（2559-2563）补区间随机取数。
- 测试：3 减益在身 `max:[1,2]` → 多种子移除数 ∈ {1,2}（不再 3 个全清）；`max:2` / 不写 `max` 行为不变；顶层简写区间同测。

### C-4 `state` / `recovery` 动作的 `target_count` 区间

- `config.py` `parse_state_spec` / `_parse_recovery_spec` 的 `target_count` 解析改 `_parse_count_range`；`StateSpec` / `RecoverySpec` 各加 `target_count_max: int | None = None`。
- 执行侧 `_execute_state` / `_execute_recovery` 目标选择处补区间随机（同 C-2 模式）。
- 条目级（`apply_states[]` 等）维持整数（不动）。
- 测试：3 敌军 `[2,3]` → 多种子 2-3 人；`2` → 2 人；recovery 同测。

### C 验证

- 全量 + 每键新用例；parity：C-2/3/4 库内零命中 → 0 变化；**C-1 预期少量变化**（仅藏器 / 择时持有者防御 < 146.5 / 攻击 < 192.5 的对局），`--regen` 后逐条归因。
- `validate_skills.py` 全绿；数据文件零改动。

### C 文档同步

- CUSTOM_SKILLS：§3（`target_count` 区间适用范围——动作级四动作 + 既有 damage/group）、§5.2.3/5.2.4（效果级 `rate_floor` 生效语义）、§5.5（cleanse `max` 区间口径）、§6.2/6.3；+ docs 镜像。
- README：常见报错表相关行更新（cleanse 区间行改为支持；`a` 取整行）；状态速查不动。
- skill `cheatsheet.md`（dispel/cleanse 行、state 动作 `target_count`、特殊状态段）与 `rules.md` R12（区间适用范围扩到四动作）。
- 阅读指南：附录 C 新增行、§11 相关文件行、附录 E 版本行。

---

## 4. 顺带文档修正（零风险，同批）

1. `config.py:299-300`、`scaling.py:12-13` docstring：删「按 ceil(a) 向上取整」→「`a` 可为小数，直接参与计算（2026-11-17 起不再取整）」。
2. `action_specs.py:299-301` 关于 `iteration_rate_growth` 的过时注释更正。

## 5. 拟定点

（无——P1/P2 已确认并入 §1.2；四键方案已裁决并入 §3。）

## 6. 执行顺序（批准后）

1. 改动 C（四键生效：config / action_specs / special_states / action_executor + 测试）→ 全量 + parity 归因。
2. 改动 A（恐惧：removability 2 处 + 测试）→ 全量 + parity。
3. 改动 B（app.js 一个函数）→ 内置浏览器复现场景回归。
4. 顺带 docstring（§4）→ 文档同步全清单（1.3-③ + C 文档同步）→ `--counts` / 镜像 cmp / 记忆更新。
5. 执行记录写回本文件 §7。

## 7. 执行记录（2026-12-13 实施）

**改动 C（四键生效）**：
- C-1 效果级 `rate_floor`：`SpecialStateEffect.rate_floor` 新字段 + `_parse_special_state_effect` 读取（无 `rate` 报错）+ `build_special_state_params` 冻结夹取。实测：藏器 DEF=0→0.3 / DEF=293→0.4；择时 ATK=0→0.18（默认 385 时 0.16→0.18，floor 高于常规值——数据意图即"保底 18%"）。
- C-2 `heal_by_damage` / `settle_dot`：解析改 `_parse_count_range`（NameError 修复），`HealByDamageActionSpec` / `SettleDotActionSpec` 加 `target_count_max`；执行侧 drawn 模式（区间才掷骰，RNG 流与旧整数路径一致），显式写 `target_count` 对 FIXED_ALL_* 也截取。实测 target_count=2 → 恰 2 人受治疗；[1,2] → {1,2}。
- C-3 `cleanse` max 区间：`CleanseSpec` / `CleanseActionSpec` 加 `max_min/max_max`；动作解析、顶层简写（含 dispel(side=debuff) 旧写法）传区间；`_execute_cleanse` 与计划级 `_apply_plan_purge` 各补随机取数。实测（3 减益在身）动作 [1,2]→{1,2}、2→2、不写→3；顶层 [1,2]→{1,2}。注意：顶层 cleanse 无载体效果时引擎不发动（既有边界，库内零先例）。
- C-4 `state` / `recovery` 动作区间：`StateSpec` / `RecoverySpec` 加 `target_count_max`，`kind == "state"/"recovery"` 分支解析区间（`replace` 回填 max），执行侧照 damage 动作模式传 count_min/count_max。实测 [2,3]→2-3 人、2→2 人、不写→1 人。条目级维持整数（静默忽略区间——维持现状，未改报错）。

**改动 A（恐惧重分类）**：
- 框架 `removability.py`：`DEBUFF_STATE_IDS` / `CONTROL_STATE_IDS` 加 `fear`。
- **引擎 3 文件**（计划原判"零引擎改动"不成立——刚毅/洞察的负面范围在引擎静态清单）：`official_state_catalog.py` 加 `FEAR` 枚举；`gang_yi_integration.GANG_YI_NEGATIVE_STATE_IDS` / `insight_integration.INSIGHT_PROTECTED_STATE_IDS` 加 `OfficialStateId.FEAR.value`。已登记 VENDORED_ENGINE_NOTICE。
- 实测：净化移除 ACTIVE 来源恐惧 ✅；COMMAND 来源恐惧挡住 ACTIVE 净化者（等级表）✅；驱散不作用 ✅；重复施加无新 STATE_APPLIED（施加无效）✅；刚毅 `GANG_YI_PURGE` 净化已有恐惧 + `GANG_YI_PROTECTION` 拦截新施加 ✅；洞察 `INSIGHT_PURGE` ✅。
- 测试：`tests/test_fear_reclassify_v497.py` 13 用例 + `tests/test_v4_97_key_effects.py` 18 用例全过；既有 `test_meng_skills_fear` 回归全过。

**改动 B（网页卡片）**：`app.js` `unitStatFor` 按上阵序号取数；内置浏览器复现场景（马超/空/许攸 种子 7）修复后许攸卡 9,897/10,000、普攻统计非 0；满员/单人回归正常；`node --check` 通过。

**顺带**：`config.py` / `scaling.py` 的 `a` 取整 docstring 更正。`action_specs.py` 的 `iteration_rate_growth` 注释核对后**并无过时**（上轮疑为行号错位），未改。

**验证**：全量 `Ran 1501 tests`——首跑 1495 通过 + 4 个既有失败（`test_inherent_only_boost` 实际值 0.6423→0.68 = floor 生效的直接证据）；parity 金样 83 全过 0 变化（金样阵容属性不落在藏器/择时 floor 区间——比计划预期干净）；`validate_skills.py --counts` 全 OK；网页服务重启后 `code_stale: false`，test_web_data/server 全过。**收尾修正（2026-12-13 用户追加规定：因改动失效的既有测试要么修正要么删除，不进基线）**：`test_cang_qi` 两条过期期望按新口径修正——`test_inherent_only_boost` 期望改 `0.5 + max(0.18, 0.08×缩放)`（floor 生效，实际 0.68）；`test_normal_attack_only_reduction` 的老占位系数 322/583 改真实数据 293/293（同文件同性质顺手修——与本次改动无关但失败机制相同）。单文件 5 用例全绿；复跑全量基线收敛为 **1497 通过 + 2 跳过 + 2 既有失败**（`test_gang_yi` / `test_cast_count_and_threshold`）。

**文档**：CUSTOM_SKILLS（§3/§4.1.1/§5.2.3 效果级 rate_floor/§5.2.5 恐惧归类/§5.5 cleanse 区间/§6.3 动作表）+ docs 镜像逐字节一致、状态说明（12 态 + 恐惧归类重写）、README（恐惧行/报错表/重施行/1501）、WEB_UI_PLAN（已知问题已修复 + 1501）、ROUND_PHASES 恐惧速查行 + 镜像、skill cheatsheet（控制行含 fear / dispel-cleanse 行）/ rules（R9 控制类含恐惧 / R12 区间全动作）、阅读指南（§9 134/1501、规模表、附录 C #23、附录 E v4.97 行）、VENDORED。

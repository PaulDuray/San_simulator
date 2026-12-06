## 7. 执行记录（2026-12-06）

**E 块（架构）**：`UnitRuntime.realtime_attributes`（unit.py）+ `attribute_store.py`
（`recompute_all` / `initialize_store`；charisma/politics 读 `arena_unit_stats` 原值）；
builder 的 StateRegistry 物理包装改为**先 original 落地再重算**（初版顺序反了 → 重算读不到
新状态 → 全量 42 失败，修复后归零）；世代计数保留（state_effect_gate 第二层缓存仍用），
`scaling.py` 第一层 `_attr_cache` 读缓存退役（函数无消费者）。
`tests/test_attribute_store.py` 5 例全绿；全量 1372 恰好 4 个历史遗留失败（E 块零行为证明）。

**A 块**：`_apply_attribute_state` 的 `frozen_base` 改 `unit_attribute_value`（施加时刻实时），
引擎 `amount × base_value` 公式不变（落地数值天然固定）；战报「原始值」→「当前值」。

**B 块**：`_apply_attribute_state` 返回 landed delta（`_landed_delta`：percent = amount×base、
flat = amount）；steal 循环收集 `stolen: dict[attr, D]`，获得侧 flat +D、`max_stacks=99` 逐目标
独立叠加；`_mark_steal_gain_event(since=pre_len)` 只扫新增事件段给 STATE_APPLIED 补
`stolen_from`/`steal_verb`（recipient 分支补 `since` 缺参——全量首跑抓出 2 个 ERROR）；
report 获得侧专行「（来源：{动词} {被偷方}）」不拼 base 前缀。`steal.verb` 键三处
（config/action_specs/skills.json 操权御衡「夺取」）+ skill_config description 全量替换。
守恒探针 8/8（含偷自己 A1）。

**C 块**：`_scaled_amount` 改 `unit_attribute_value` + `difference_map` 三键双方实时差
（`other=None` 时回落 `unit_attribute_value(actor, *_DIFFERENCE)` = 自身实时值，与旧退化
口径一致）。

**D 块**：`SpecialStateEffect.fixed_deltas` / `SpecialStateParams.snapshot_deltas` /
`SpecialStateDef.first_layer_snapshot`；引擎 attribute_up 分支优先查表加固定增量；
`ActionExecutor._apply_first_layer_snapshot`（记录状态 `<state_id>_first_mark` 无效果
不驱散整场；首层 = 六维实时 × 有效 rate；后续层复制）；skills.json `long_dan` 定义加
`first_layer_snapshot: true` + 新增 `long_dan_first_mark`；report `_HIDDEN_STATE_IDS`
过滤全部状态事件。首层探针：武力 300×7.4855%=22.4566、+100 后第二层仍复制、不渲染。

**坑**：config.py `first_layer_snapshot` 传参先于解析赋值落地（NameError）——补
`item.get` 布尔校验；SPEED_DIFFERENCE 单测场景要挂 ENEMY_COMMANDER_BEFORE_ACTION
（ACTION_START 的 trigger_target 是行动者自己，差恒 0——旧代码同样）；同技能同属性
第二笔走 STATE_REFRESHED（payload 用 `new_source_skill_id`）。

**测试**：新增 `test_percent_live_base.py` 7 例 + `test_attribute_store.py` 5 例；重写
test_battle_base_split ×3（实时口径 132/120）、test_report_details（当前值）、
test_live_attributes（-60 实时缩放）、test_reapplication_rules steal（获得侧 3 份叠加）、
test_scaling_combine（手动 recompute_all）。**全量 1379：1375 通过 + 4 个既有失败不变**
（test_cang_qi ×2、test_gang_yi、test_cast_count_and_threshold）。

**parity**：regen 3210 条，18 条变化全部 = `main:xing_yun_bu_yu`（A/B 两阵容 ×9 种子）——
兴云布雨 repeat_per_dot_type 的 combat +10% 滚雪球（A 块预期）；归因清楚。

**冒烟**：操权御衡真实库 40 种子（夺取行 40/40、零「偷取」残留、权柄 40/40）+
XP赵云 20 种子（记录状态零泄漏；龙胆本体 7 层门槛仅 1 场达成，符合稀有度）。

**文档**：CUSTOM_SKILLS 两镜像（4.4.1 四重写 + percent 段 + steal.verb/守恒）、阅读指南
（v4.87 版本行 + 精简树 attribute_store.py + 测试表两行 + 计数 113/1379）、README 1379、
data/README（special_states 11 + first_layer_snapshot 说明）、VENDORED_ENGINE_NOTICE
（三处引擎补丁）、暂未实现清单（v4.87 条目 + 获得侧叠加行为留档）、skill references
（rules/cheatsheet 基础值例外取消）、counts 全绿。未提交 git。
## 7. 执行记录（2026-12-06）

**E 块（架构）**：（unit.py）+ 
（ / ；charisma/politics 读  原值）；
builder 的 StateRegistry 物理包装改为**先 original 落地再重算**（初版顺序反了 → 重算读不到
新状态 → 全量 42 失败，修复后归零）；世代计数保留（state_effect_gate 第二层缓存仍用），
 第一层  读缓存退役（函数无消费者）。
 5 例全绿；全量 1372 恰好 4 个历史遗留失败（E 块零行为证明）。

**A 块**： 的  改 （施加时刻实时），
引擎  公式不变（落地数值天然固定）；战报「原始值」→「当前值」。

**B 块**： 返回 landed delta（：percent = amount×base、
flat = amount）；steal 循环收集 ，获得侧 flat +D、 逐目标
独立叠加； 只扫新增事件段给 STATE_APPLIED 补
/（recipient 分支补  缺参——全量首跑抓出 2 个 ERROR）；
report 获得侧专行「（来源：{动词} {被偷方}）」不拼 base 前缀。 键三处
（config/action_specs/skills.json 操权御衡「夺取」）+ skill_config description 全量替换。
守恒探针 8/8（含偷自己 A1）。

**C 块**： 改  +  三键双方实时差
（ 时回落  = 自身实时值，与旧退化
口径一致）。

**D 块**： /  /
；引擎 attribute_up 分支优先查表加固定增量；
（记录状态  无效果
不驱散整场；首层 = 六维实时 × 有效 rate；后续层复制）；skills.json  定义加
 + 新增 ；report 
过滤全部状态事件。首层探针：武力 300×7.4855%=22.4566、+100 后第二层仍复制、不渲染。

**坑**：config.py  传参先于解析赋值落地（NameError）——补
 布尔校验；SPEED_DIFFERENCE 单测场景要挂 ENEMY_COMMANDER_BEFORE_ACTION
（ACTION_START 的 trigger_target 是行动者自己，差恒 0——旧代码同样）；同技能同属性
第二笔走 STATE_REFRESHED（payload 用 ）。

**测试**：新增  7 例 +  5 例；重写
test_battle_base_split ×3（实时口径 132/120）、test_report_details（当前值）、
test_live_attributes（-60 实时缩放）、test_reapplication_rules steal（获得侧 3 份叠加）、
test_scaling_combine（手动 recompute_all）。**全量 1379：1375 通过 + 4 个既有失败不变**
（test_cang_qi ×2、test_gang_yi、test_cast_count_and_threshold）。

**parity**：regen 3210 条，18 条变化全部 = （A/B 两阵容 ×9 种子）——
兴云布雨 repeat_per_dot_type 的 combat +10% 滚雪球（A 块预期）；归因清楚。

**冒烟**：操权御衡真实库 40 种子（夺取行 40/40、零「偷取」残留、权柄 40/40）+
XP赵云 20 种子（记录状态零泄漏；龙胆本体 7 层门槛仅 1 场达成，符合稀有度）。

**文档**：CUSTOM_SKILLS 两镜像（4.4.1 四重写 + percent 段 + steal.verb/守恒）、阅读指南
（v4.87 版本行 + 精简树 attribute_store.py + 测试表两行 + 计数 113/1379）、README 1379、
data/README（special_states 11 + first_layer_snapshot 说明）、VENDORED_ENGINE_NOTICE
（三处引擎补丁）、暂未实现清单（v4.87 条目 + 获得侧叠加行为留档）、skill references
（rules/cheatsheet 基础值例外取消）、counts 全绿。未提交 git。

**修正轮（2026-12-06，用户澄清）**：偷取**获得侧叠加语义**——用户口径"默认只能刷新不能叠加，
只有描述写明叠加（操权御衡）才叠加"。B 块初版把获得侧写成无条件 `max_stacks=99` 逐笔叠加，改错；
修正为 `max_stacks=spec.max_stacks`（与被偷方侧对称，恰好恢复 v4.86 HEAD 旧语义：无声明的偷取
同来源覆盖刷新、有声明的按声明值叠层）。数据：操权御衡 steal 补 `max_stacks: 99`（描述"可叠加"）；
夺魂挟魄本就声明 2（"可叠2层"）不动。顺带修掉 `_apply_attribute_state` 有界分支两处 `return False`
漏改（签名改 `float | None` 时遗漏——False 会被偷取循环误当 delta=-0.0 结算出 +0 获得状态）。
验证：test_reapplication_rules 恢复"获得侧只一份"断言、test_percent_live_base 拆默认刷新/声明叠加
两用例（+1 例）；真实条目探针（夺魂挟魄每属性 ≤2、操权御衡 20 笔叠加）；全量 1380 恰好 4 个既有
失败；parity **0 变化**（steal 走 actions 不入 parity 原生简写集，操权御衡补声明与代码写死 99 等价）；
冒烟 40+20 种子复跑全过。

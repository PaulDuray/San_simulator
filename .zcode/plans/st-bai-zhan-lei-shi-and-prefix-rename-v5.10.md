# v5.10：率土双战法（百战无怯/垒实迎击）+ 前缀大整理（EX/小写 st_）

> 2026-12-17 用户四项裁决后批准执行。

## 口径（用户裁决全文）

1. **改名对象**：仓库实际是 SP吕布/SP陈宫/SP高顺（sp_lv_bu/sp_chen_gong/
   sp_gao_shun，「无双骑」自制组）+ xp赵云（xp_zhao_yun）——四个全改 EX
   （ex_lv_bu/ex_chen_gong/ex_gao_shun/ex_zhao_yun；显示名 EX吕布/EX陈宫/
   EX高顺/EX赵云）。SP/xp 前缀腾给三战 SP 武将 / 率土 XP 武将规则用。
2. **ST 前缀统一小写 st_**：现有 4 将（ST_ma_chao/ST_shen_lv_bu/ST_dian_wei/
   ST_ma_dai）+ 6 法（ST_xue_jian_huang_sha/ST_tian_xia_wu_shuang/
   ST_she_shen_wei_zhu/ST_feng_ling_hu_shu/ST_xian_qu_tu_ji）id 全改 st_；
   显示名不变（ST马超、血溅黄砂、天下无双、舍身卫主、奉令护蜀、先驱突击）。
3. **百战无怯层数循环**：开局 3 层封顶；每回合开始、每次受兵刃/谋略伤害后
   各掉 1 层并回血（恢复率 200% 受智力影响，无层不回血）；造成伤害后
   （任意来源：普攻/战法/反击）+1 层不超 3；受击掉层发生在本次伤害结算后；
   整段限副将（owner_position NOT_COMMANDER 套全部触发器）。
4. **垒实迎击**：受普攻伤害时 50% 回血（恢复率 200% 受智力）+ 50% 净化
   （用户裁决：**直接移除自身全部负面**，按项目净化等级机制，入库描述同步
   改写）+ 必发获得规避（下次受击 50% 概率规避、**必定消耗、不可叠加**
   ——完整实现）；副将时每回合开始 50% 几率援护友军全体（guard duration 1）。
   三主效果不限副将（仅援护段限副将）。

命名规则（固化进 cheatsheet）：三战普通无前缀 / sp_（SP 武将）/ tuo_（拓）；
率土 st_（武将中文名带 ST 前缀、战法中文名不带）/ xp_（率土 XP 武将）；
自制 ex_。

## 调研事实（三个 Explore 子代理 + 本地核实）

- 全仓库不存在「XP吕布/XP陈宫/XP高顺」（0 命中）；实际是 SP 三将 + xp赵云。
- instance 叠层：同 state_id 全实例计数（action_executor.py:1693 注释
  「跨来源统一计数」）；remove_state 支持 stack_group 过滤（2513-2515，读
  runtime_params.stack_group）；同种判定按 (来源战法, stack_group) 分组
  （2769-2782）；条件 has_stack_state+stack_group 已支持（config.py:4244）。
- ArenaModifierParams 现无 stack_group 字段；state 动作写 stack_group 报错
  「状态条目上的 stack_group 没有消费者」（config.py:1465-1468）。
- evasion：引擎掷点后不消耗实例（stage11_state_runtime.py:273-293 非线性
  合成 1-Π(1-p)）；uses 不支持 evasion（_USES_ALLOWED_STATE_IDS 不含）；
  consume_on_hit 仅 arena_*（config.py:2497-2500）。
- cleanse 裸动作=移除自身全部可移除负面（勇烈持重 skills.json:7424 同款）；
  等级规则按净化者自身类型（PASSIVE=rank5 基本全清）。
- 恢复率 200% = heal_coefficient 2.0（刮骨疗毒 2.56 同量级；公式
  回复量 = (兵量函数(兵力)+属性)×rate×倍率）。
- 动作级 chance 仅 state 等少数动作支持；「两个独立 50%」拆两条同事件
  触发器（bu_zhan_shi_mou 模式）。
- ROUND_START 事件合法（虚实奇谋先例）；触发器级 chance 通用。
- guard：镇扼防拒单体先例；「友军全体」用 conditional iterate ALL_ALLIES
  （舍身卫主范式）；guard 重施被引擎拒绝（GUARD_ALREADY_PRESENT）。
- 箭楼范式（高橋连营）：repeat N×state(instance) 开局多层 + conditional
  has_stack_state 门控 + remove_state count 1 掉层。

## 改动

### 一、框架/引擎扩展（v5.10 批）

**1. 增减伤层 stack_group**（百战无怯掉层不误伤其他来源的 incoming_down）：
- `damage_rules.py`：ArenaModifierParams 加 `stack_group: str | None = None`。
- `config.py`：state 动作放开 stack_group 键（仅 arena_* 允许，透传）。
- `custom_skills.py`：ArenaModifierParams 构造透传。
- `action_executor.py`：instance 模式 max_stacks 计数按组过滤（spec.stack_group
  存在时只数同组实例）。

**2. evasion 受击必定消耗**（vendored v5.10 批）：
- `stage11_state_params.py`：EvasionStateParams 加 `consume_on_hit: bool = False`。
- `stage11_state_runtime.py`：规避掷点完成后（无论成败、所有伤害路径必经）
  移除全部 consume_on_hit=True 的 evasion 实例（_consume_resistance 同款
  lifecycle 通道）。无此类实例时行为/RNG 零变化。
- `config.py`：consume_on_hit 键放开 evasion；`custom_skills.py`：evasion
  构造路径透传。
- 不可叠加：evasion 默认 FUNCTIONAL_ONCE ✓ 零改动。

### 二、前缀大整理（纯 id/名称替换）

generals.json / skills.json / skill_config.json / general_config.json /
general_data.json / team_data.json（活数据本地文件）/ tools/normalize_data.py
/ 测试（test_data_files、test_web_data、test_zhuangwang_qijin、
test_cao_quan_yu_heng、test_special_generals、test_xian_zhen_ying、
test_st_* 四件套）/ 文档（阅读指南、WEB_UI_PLAN、data/README、
队伍/无双骑.md、队伍/温侯.md）。陷阵营 owner_names ["高顺","SP高顺"] →
["高顺","EX高顺"]。立绘 ST马超.jpg 按中文名寻址不动。

### 三、战法条目（见计划正文触发器表，批准稿全文如上口径节）

### 四、测试（两新文件 + consumption 登记 + 改名回归 + 全量/parity/smoke/counts）

### 五、文档（VENDORED v5.10 批 / cheatsheet 命名规则与新键 / README 计数 /
阅读指南 v5.10 行 / AI协作日志 / 本记录 / 记忆；commit + push）

## 边界/风险

- ST_→st_ 纯字符串替换（「ST_」形态只在 id）；逐文件替换后 grep 复核零残留。
- 活数据改键在 8300 服务器 --reload 下自动生效；收尾前复核键形。
- guard 每回合重施的 already-present 时序用测试验证。
- 百战无怯受击掉层在伤害结算后派发——本次伤害按掉层前减伤结算。

## 执行记录

（2026-12-17 全部完成，commit 见 git log v5.10。）

### 框架/引擎
- `damage_rules.py`：ArenaModifierParams + `stack_group` 字段（校验非空）。
- `config.py`：`_STATE_SPEC_KEYS` + stack_group；state 动作仅 arena_* 允许
  （新报错文案）；consume_on_hit 放开 evasion。
- `custom_skills.py`：ArenaModifierParams 构造透传 stack_group；evasion 两条
  构造路径（effect_chance 早退 + 工厂）补 consume_on_hit。
- `action_executor.py`：instance 模式 max_stacks 计数按组过滤。
- `stage11_state_params.py` + `stage11_state_runtime.py`（VENDORED v5.10 批）：
  EvasionStateParams.consume_on_hit；规避掷点后移除全部一次性实例
  （lifecycle.remove("CONSUMED")）；必中/无来源/no_evasion 不掷点不消耗。

### 前缀大整理
- 批量文本替换 23 文件（6 json + 10 测试 + normalize + 5 文档）：
  `ST_(?=[a-z])`→st_、sp_lv_bu/sp_chen_gong/sp_gao_shun/xp_zhao_yun→ex_*、
  SP吕布/SP陈宫/SP高顺/xp赵云→EX*；grep 复核零残留、JSON 完好、
  ST_TROOPS 等常量不受影响。
- split 工具重跑（幂等恢复）；validate_skills 全过。

### 战法条目与测试
- st_bai_zhan_wu_qie（四触发器全带 NOT_COMMANDER）+ st_lei_shi_ying_ji
  （三受击触发器 + ROUND_START 援护）入库；skill_config tags 按词表修正
  （effect 无「恢复」——恢复属 buff「兵力恢复」）。
- test_st_bai_zhan_wu_qie.py（11 用例）+ test_st_lei_shi_ying_ji.py（12 用例）；
  test_web_data custom 9 将 15 法；test_action_field_consumption 登记
  stack_group / evasion consume_on_hit；v478 守卫测试改口径。
- 实施教训：①战斗结束清场——终态层数断言用订阅式快照；②嘲讽探针要
  施加给敌方；③敌方主动战法放完仍普攻——谋略隔离测试用自缴械探针；
  ④测试循环漏 battle.run() 会静默 0 事件（本次绕大圈的根因）。

### 验证
- 全量 `Ran 1662` 全绿（2 skipped 既有）；parity 94 用例过、金样仅
  100 行 id 替换（机制零变化）；smoke 40 种子：百战无怯 412 触发
  （治疗 593349——200% 恢复率量级符合）、垒实迎击 93 触发；counts OK。

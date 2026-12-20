# v5.28：简版战报块内改「到达序输出」（顺序错乱修复）

日期：2026-12-20。用户报告：持节镇西给典韦提升统率的行在简版里插在「SP马超 发动了【威武并昭】」与「获得看破」之间；要求排查详/简类似顺序错乱并一并修复，多跑覆盖不同类型战法的模拟。
**执行模式（用户指定）**：GLM-5.3 只监控复核；代码与测试由子代理 GLM-5.3-Flash（思考最高）执行。

## 根因（已实测确认，seed=1 皇马枪 vs 飞天王八）

- 事件序（详版正确）：`BATTLE_NOTE 威武并昭(72)` → `STATE_APPLIED 看破(73)` →（v5.12 伤害管线入口：护卫转移+BEFORE_DAMAGE）`STATE_APPLIED 持节镇西 flat(76)` → `NORMAL_ATTACK(77)`。
- 简版 `_Block.flush()`（report_simple.py:228-339）**固定分段输出**：combat(治疗/伤害) → rest flat → percent → 状态组 → extra_lines 殿后。看破行走 extra_lines（段5）、持节 flat 走中段（段2），到达序被倒挂 → 输出「发动→持节→看破」。
- 仪器化 `_Block` 探测器（到达序 vs 段序）在 seed 1 一场内命中 10+ 块，类别覆盖 `extra>flat`（本 bug，另见草船借箭急救/仁德载世/勠力同心虚弱）、`extra>combat-dmg/heal`（摧锋断刃先施状态后打伤害）、`flat>combat-dmg/heal`（持节 BEFORE_DAMAGE flat 先于其防的伤害行）——**成类问题，非孤例**。
- 详版逐事件渲染天然有序，同窗口无错乱；护卫（舍身卫主）归因行齐全。

## 修复设计（只动 report_simple.py `_Block`）

保持全部行文案与合并语义不变（heal+flat「且」连接、flat 同属性同量合并、percent 分组、状态集合分组、伤害后缀增减伤行），**只改输出顺序为到达序**：
- `_Block` 增加单调到达计数；各 add_* 记录聚合单元的首达序：combat 键首加序、flat (attr,target) 首达序、percent 每目标首达序、状态组取成员最小首达序、extra 行自身计数。
- `flush()` 把各单元（行组）带序号收集，稳定排序后输出；伤害后缀行粘随其伤害单元；连入治疗行的 flat 随治疗单元。
- 效果：无倒挂的块输出逐字节不变（最小 diff）；有倒挂的块按真实到达序输出。

## 任务包（子代理）

1. 按上述设计改 `_Block`（含 v5.28 注释）；不改 report.py/引擎/数据。
2. 新增 `tests/test_report_order_v528.py`：
   - 引擎级回归：迷你配置复现用户 bug（攻方 PASSIVE ACTION_START 施带来源状态 + 守方 COMMAND BEFORE_DAMAGE_RECEIVED flat），断言简版「头→看破行→持节行」；
   - 单元级：`_Block` 各类别两两倒挂输入 → 输出=到达序；
   - 性质扫段：仪器化 `_Block` 断言零跨段倒挂（迷你配置 15 seed + 真实 catalog 皇马枪vs飞天王八 3 seed）。
3. 广泛冒烟：用户四队交叉 6 组 × 5 seed，零异常零倒挂；发现其他描述错误同包修复（同类顺序）或上报。
4. 全量 `unittest discover` 保持绿（基线 Ran 1916 OK, 2 skipped）；既有断言若因顺序修正而变，逐条核实为到达序修正后更新并列明。

## 验收（GLM-5.3 复核）

- diff 只在 report_simple.py + 新测试（+ 可能的既有测试顺序断言更新）；
- seed 1 皇马枪vs飞天王八 简版窗口=「发动→看破→持节→普攻→伤害」；
- 探测器全场零倒挂；全量绿。

## 执行记录

- 2026-12-20 根因定位完成（本文件上文），任务包已派子代理 GLM-5.3-Flash。

## 执行记录（2026-12-20 已实施，子代理两轮 + 主会话复核）

- **轮 1（GLM-5.3-Flash）**：`report_simple.py::_Block` 首达序登记（`_arrival_seq`/`_arrival_order`——combat 键 / flat (attr,target) / percent 目标 / 状态组=成员最小值 / extra 计数）+ flush 重构为「构建带序单元→稳定排序→输出」；行文案与合并语义逐字节不变（治疗「且」连接、rest 同属性合并、percent 分组、状态组×目标、伤害后缀增减伤行粘随伤害单元）。新增 `tests/test_report_order_v528.py` 8 用例。广泛冒烟：用户四队交叉 6 阵 × seed 1..5 = 30 场零异常零倒挂；旧分段序仿真对照单场最多 9 块 18 处倒挂（皇马枪vs飞天王八 seed1）。上报三项非顺序类观察（BEFORE_DAMAGE 管线时序读感 / 属性修饰到期逐实例成串=有意 / 雁行阵微差逐目标行=既定）。
- **轮 2（GLM-5.3-Flash）**：百战无怯测试适配（用户手改触发器 4→3、消费触发器合并为 event 数组 ["ACTION_START_SKILLS","DAMAGE_RECEIVED"]；归因限定断言——self-action/self-receipt 掉层+回血、封顶 3、无层不消费；c/d 边界只记录不断言）。event 数组支持链路确认：config.py:5647-5665 解析展开校验 + TriggerSpec.events + skill_trigger_system 按 event_names 派发过滤。边界实测：**c** 无 subject_side（DAMAGE_RECEIVED 不在 DEFAULT_SELF_EVENTS）→任何单位受伤都消费层；**d** 无 damage_types →DOT 跳伤也消费——均待用户裁决。validate 全绿。
- **复核（GLM-5.3）**：两轮 diff 逐文件复核（report_simple.py 纯排序重排、行表达式零改动）；seed1 皇马枪vs飞天王八简版窗口=发动→看破→持节→普攻→伤害（与详版一致）；全量 `Ran 1924 OK (skipped=2)` 主会话独立复跑确认；新测试 8 用例独立复跑 OK。
- 数据随行：用户手改百战无怯触发器合并 + 舍身卫主 chance_scaling（DEFENSE a=b=5000）+ skill_config 描述同步入库；team_data.json（用户新队）不入库。
- 文档：指南（核对行 / §9 / 版本表 v5.28 行 / 文件表 / 测试表 / 文件树 + 计数 162/1924——顺带修掉 v5.27 行内一处隐藏 \x0b 乱字符）、README×2、AI协作日志、本记录、记忆。

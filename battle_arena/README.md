# battle_arena - 三国志战略版通用对战框架

**本项目基于[GitHub - lxy2005051020-commits/sgs-v2-battle-system: 三国志战略版战斗模拟器 V2：阶段 2 基础 BattleSystem · GitHub](https://github.com/lxy2005051020-commits/sgs-v2-battle-system)，对原项目的引擎进行修改并外加框架，相对完善的实现了对三战战斗的模拟。**

**注意：本项目纯ai生成，无人工代码。如果有看不懂得，请问ai，因为我也看不懂。**

只写"武将 + 战法"的 JSON，一条命令得到完整战报与胜负统计。

- **内置引擎**：`sgs_v2/` 与 `data/normal_attack/` 已随 `battle_arena` 一起提供；复制整个 `battle_arena` 目录即可独立运行。Python 解释器/`.venv` 除外，`start.bat` 可重建。内置引擎保持原样，只通过公开接口扩展。
- **零第三方依赖**：配置与运行只用 Python 标准库。

## 快速开始

> **独立运行**：本目录已经内置 `sgs_v2/` 引擎源码和 `data/normal_attack/` 查表文件，不需要再准备外部 2026 引擎仓库。只要保持目录结构完整，在装有 Python 3.10+ 的环境中复制 `battle_arena` 到其他位置也能运行（`.venv` 可由 `start.bat` 重建）。

先确认 `python` 可用（PowerShell 里如果是 Windows 应用商店别名，命令会**没有任何输出**、退出码 `9009`）：

```powershell
python --version
Get-Command python     # 若指向 WindowsApps\python.exe，改用 py -3
```

```powershell
cd "d:\san simulator\battle_arena"

# 单场对战（固定种子，可复现）
python -m battle_arena run samples/xiliang_vs_baima.json --seed 42

# 只看统计，不打印逐行战报
python -m battle_arena run samples/xiliang_vs_baima.json --seed 42 --no-report

# 蒙特卡洛：200 场胜率
python -m battle_arena run samples/xiliang_vs_baima.json --repeat 200 --seed 100 --no-report

# 富贵骑：3 将 9 战法（扩展 actions/triggers 示例）
python -m battle_arena run samples/fugui_qi.json --seed 1

# 皇马枪 vs 富贵骑：50 级满兵、9 战法新样例
python -m battle_arena run samples/huangma_vs_fugui.json --seed 1

# 启动网页端布阵与对战（首次自动创建 .venv）
.\start.bat
```

Python API：

```python
from battle_arena import simulate, simulate_batch

result = simulate("samples/xiliang_vs_baima.json", seed=42)
print(result.report_text)     # 逐行中文战报
print(result.summary_text)    # 队伍 / 武将战法 / 普攻统计

batch = simulate_batch("samples/xiliang_vs_baima.json", repeat=200, seed=100)
print(batch.to_text())        # 胜率 / 平均回合
```

`simulate` 与 `simulate_batch` 的 `config` 参数接受三种形式：JSON 字典、
`.json` 文件路径、`BattleConfig`。

## 网页端布阵与对战

### Windows 一键启动

双击项目根目录的 **`start.bat`** 即可。

首次运行会：

1. 检查项目内 `.venv` 是否存在且可导入项目；
2. 缺失时自动探测本机 Python 3.10+（支持 `py` 启动器和多版本选择）；
3. 询问是否在本项目目录创建 `.venv`；
4. 环境齐全后启动后台，并自动打开浏览器。

如果电脑没有 Python 3.10+，脚本会提示下载地址并询问是否打开下载页面。
安装完成后重新双击 `start.bat` 即可。

可选参数：

```powershell
start.bat -CheckOnly      # 只检查环境，不启动
start.bat -NoBrowser      # 启动后台但不打开浏览器
start.bat -NoReload       # 关闭守护模式（默认开启，见下）
start.bat -Port 9000      # 指定首选端口；被占用时自动向后寻找
```

**守护模式（默认开启）**：网页服务由一个守护父进程托管，每秒扫描框架层与
引擎层的 `.py` 修改时间，检测到后端代码更新就自动重启服务（数据文件本就
每次请求重读，不受影响）。重启瞬间进行中的请求会失败一次，页面重试即可。
重启后新代码若有语法错误，服务子进程启动失败，此时守护进程**保持运行**并
提示「网页服务启动失败」——修好代码保存后自动重启，不需要手动重开；
服务正常运行后退出（如被外部结束）则守护进程按原退出码返回。
不开守护时（`-NoReload` 或 `python -m battle_arena web` 不带 `--reload`），
**后端代码改动必须手动重启网页服务**——旧进程遇到新代码写入数据里的新键，
会报出"未知字段"类看似配置错误的提示（接口会附带"请重启网页服务"的过期
提示，`/api/health` 也会返回 `code_stale` 字段）。

虚拟环境固定创建在项目目录：

```text
battle_arena/
└── .venv/
```

本项目不依赖第三方包，所以创建虚拟环境不会下载额外依赖。

### 手动启动

如果已经通过 `start.bat` 创建了 `.venv`：

```powershell
cd "d:\san simulator\battle_arena"
.\.venv\Scripts\python.exe -m battle_arena web --open
# 或指定地址/端口：
.\.venv\Scripts\python.exe -m battle_arena web --host 127.0.0.1 --port 8000
```

也可以使用本机真实 Python（本机 `python` 若为应用商店别名，请改用 `py -3`）：

```powershell
py -3 -m battle_arena web --open
```

浏览器打开 `http://127.0.0.1:8000/` 后可以：

- 左右各 3 个武将槽位，共 6 槽；选择武将后自动带出自带战法与默认携带战法；
- 3 个战法槽：自带战法锁定，两个携带槽可从战法库更换；武将的自带战法只能出现在对应武将的自带槽位，不能装配到任何携带槽（选将时默认携带中的自带战法会自动过滤）；
- 每名武将最大兵力 10000；点击兵力条展开滑杆，右侧“同步”按钮复制到同队所有武将；
- 队伍面板显示总御值/上限、总兵力、兵种选择、同阵营与缘分加成；
- 武将属性包含武力/统率/速度/智力四项战斗属性，以及魅力/政治两项内政属性；
- 点击武将库卡片打开武将详情 modal；详情只允许点击右上角“-”关闭，点击蒙版或按 Esc 不会退出；布局为左侧立绘列（立绘、阵营徽记、进阶星环）+ 右侧纵向页签「详情 / 装备 / 加点 / 列传」；
- 点击详情页立绘进入立绘页；姓名与进阶星环周围区域有透明覆盖层，点击不触发跳转，星环圆圈仍可逐级进阶；
- 立绘页按「原皮 / 典藏 / 皮肤」管理外观：点击「＋ 导入立绘」选择图片后先进入「裁切立绘预览」，预览区带棋盘格底（透明图片一眼可辨），虚线框标出网页端实际展示的 4:3（高:宽）区域（可拖动调整，框外部分导入时裁掉），点「确认导入」上传（另可「重新选择」「取消」）；内容完全透明的图片会被拒绝并提示；每个外观右上角「×」移除该外观（移除原皮会同步清空武将 `image` 字段）；点击外观卡片展开大图，按 Esc 或「×」收起；非当前外观的展示框下有「切换」按钮（当前外观显示「当前」标记），点击即把武将立绘切换为该外观：切换为典藏会自动点亮「典」；典藏/动态任一激活后不能切换回原皮（典藏与其他皮肤仍可切换）；
- 详情页立绘右上角有「典」「动」两个圆形按钮，激活后显示金色：按下「典」激活典藏皮肤参数并把立绘切为典藏（无典藏立绘且动态未点亮时切原皮），按下「动」只激活动态皮肤参数、不改变立绘；两者各获得 10 点自由属性点（与一次进阶相同），均为单向开关、点亮后不可再次点击取消；参数保存在 `data/general_config.json`（`collection_skin` / `dynamic_skin`）并随对战配置传入模拟，作为战法加成数组中 `COLLECTION` / `DYNAMIC` 来源条目的判定依据（见 `docs/CUSTOM_SKILLS.md`）；战法未配置相应来源条目时无数值效果；
- 详情页签显示等级（附进度条）、兵力条、选用兵种、兵种适性、六项属性与每级成长、自带/默认携带战法；星级圆圈点击下一个逐级进阶，进阶数不能超过星级，每进阶 1 次获得 10 点自由属性点；
- 武将等级为 10 的整数倍（10/20/30/40/50）时获得 10 点自由属性点，1 级不发放；
- 等级与进阶只能增加，不能通过输入或点击降低；「洗点」（重置）会把等级恢复为 1、进阶归零、清空全部已分配自由点，并熄灭典藏/动态皮肤参数、把立绘切回原皮（无原皮文件时保持当前立绘）；
- 加点页签为暂存式分配：`＋`/`−` 调整（长按 `＋` 连续分配），属性显示「当前值 → 预览值 (+N)」，剩余点数实时扣减，点「保存」后一次性写回 `data/general_config.json`；
- 装备页签预留武器/防具/坐骑/宝物四槽位（装备系统未开放）；列传页签显示武将描述文本；
- 武将详情支持编辑六项基础属性、成长、兵种适性和阵营，并按所在分组写回 `data/generals.json`（三战）或 `data/test_generals.json`（测试）；等级、进阶、兵种与自由点写回 `data/general_config.json`；
- 武将自带战法可点击查看详情；战法库条目未展开时显示作用/伤害/目标/控制等标签，展开后查看完整中文介绍与使用条件；
- 右上角“武将库”“战法库”“AI导入”进入对应页面；
- AI导入页支持输入武将/战法文字设计稿，AI按教程生成 JSON，预览确认后写入三战或测试分类；
- 武将支持可选参数“仙人”（`immortal`）：进入战斗后全属性 +30%（战前按兵种适性调整属性之后生效）；不写默认为否，兼容旧武将；
- 武将支持可选标签“蛮族”（`barbarian`）：不做属性加成，供“蛮族统领”类战法判定（象兵：携带者本人为蛮族时，部队每多 1 名蛮族武将结算伤害额外降低 10%）；不写默认为否；
- “仙人”“蛮族”标签显示在武将详情列传页签「生平」标题右侧的白色纸质感小标签（悬停显示说明）；战法发动概率列读 `activation_chance` 显示（非主动/突击类型缺省 100%）；
- 最终减伤有序结算（2026-11-24）：目标侧最终受到伤害增加/降低按来源类型 被动 → 阵法 → 兵种 → 指挥 → 主动/突击（同类型按施加先后）逐条相乘；警戒、伤害分担、伤害延后都是序列里的条目，警戒走到自己排位时伤害 ≥ max(100, 最大兵力 6%) 才生效并扣 1 层，且被看破穿透；
- 象兵（`xiang_bing`，兵种战法）：将受到伤害的 50% 延后于 3 回合内逐步结算（结算伤害降低 20%），自身灼烧时获得 50% 群攻及混乱；延后部分走非伤害扣兵（不吃增减伤、不触发“受到伤害时”类效果），战报单独成行；攻城值 / 行军速度不建模；
- 持续伤害支持“预备”形态（如「水攻（预备）」）：战前施加，到指定回合目标行动开始时转换为正式状态并继承施加时冻结的伤害参数；被移除则不转换；
- 对战按钮调用现有引擎，结果面板展示统计摘要与逐行战报。

数据来自 [`data/`](data/README.md)（**三战** 62 武将 / 102 战法 +
**测试** 44 武将 / 39 战法，2 缘分）；`data/` 是正式数据源，
样例只保存队伍与引用 ID。网页端仅使用 Python 标准库，不引入第三方依赖。
武将库与战法库按「三战 / 测试」分组展示。`data/` 是正式数据源；`samples/` 中的对局只保存队伍与 ID 引用，CLI 的 `load_config` 会自动合并主库/测试库。
旧内置 14 个兵种战法 / 9 个阵法已物理删除；现在 `TROOP` / `FORMATION`
与其它自定义战法一样写在 `skill_library` 或武将 `skills` 中。
设计说明见 [`WEB_UI_PLAN.md`](WEB_UI_PLAN.md)。

## 从零自定义武将 / 战法（5 分钟）

**第 1 步：复制起步模板**

```powershell
cd "d:\san simulator\battle_arena"
Copy-Item samples/my_first_team.json samples/my_team.json
```

`my_first_team.json` 里已经包含：战法库、武将库、两支队伍、缘分。
改完保存即可，不需要写 Python。

**第 2 步：只改这三块**

| 想改什么 | 改哪里            | 关键字段                                                                                                                                         |
| -------- | ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| 武将面板 | `general_library` | `name` / `position` / `troops` / `attack` / `defense` / `speed` / `intelligence` / `charisma` / `politics` / `troop_type` / `aptitudes`          |
| 战法效果 | `skill_library`   | `type` / `target` / `activation_chance` / `damage` / `apply_states` / `recovery`；两段式准备用 `prepare_effects`；一个战法打不同目标用 `effects` |
| 谁上阵   | `teams`           | 字符串 = 引用武将库模板；`{"base": "模板名", "name": "别名", ...}` = 继承后覆盖                                                                  |

战法槽位固定 3 个：`inherent_skill`（自带，1 个）+ `carried_skills`（携带，最多 2 个）。

**第 3 步：运行**

```powershell
# 单场：完整中文战报 + 统计
python -m battle_arena run samples/my_team.json --seed 42

# 只看统计
python -m battle_arena run samples/my_team.json --seed 42 --no-report

# 蒙特卡洛：200 场胜率 / 平均回合
python -m battle_arena run samples/my_team.json --repeat 200 --seed 100 --no-report
```

**第 4 步：看结果**

- 逐行战报：谁发动了什么战法、打了谁、造成多少伤害、获得/移除了什么状态；
  属性类状态会写出变化量、前后属性值与来源战法（如 `速度 +36（173.6 → 209.6）（来源 许攸，解烦卫）`），
  警戒/抵御按层显示（`获得状态【警戒】（2 层）`、`消耗 1 层（剩余 2 层）`），
  伪报/破坏造成的属性失效也会单独成行；
- `【武将统计】`：每名武将在同一块内列出「自带/携带战法」的伤害、治疗和发动/触发次数，再列普通攻击次数/伤害、承伤、剩余兵力与阵亡回合；指挥/被动战法没有统一发动率时，使用“触发”显示可观测效果次数；
- 战法来源会写到属性变化、治疗和伤害行里，例如 `恢复 67 兵力（来源 SP皇甫嵩，草船借箭）`；
- `【缘分加成】`：哪些缘分生效；
- `--repeat` 输出各队胜率、平局率、平均完成回合。

**最小骨架**（一个武将 + 一个战法，方便先跑通再逐步加内容）：

```jsonc
{
  "max_rounds": 4,
  "teams": [
    {
      "generals": [
        {
          "name": "甲",
          "position": "COMMANDER",
          "troops": 5000,
          "attack": 200,
          "defense": 120,
          "speed": 110,
          "inherent_skill": {
            "id": "my_hit",
            "name": "试刀",
            "type": "ACTIVE",
            "activation_chance": 1.0,
            "target": "SINGLE_RANDOM_ENEMY",
            "damage": { "type": "WEAPON", "coefficient": 1.5 }
          }
        }
      ]
    },
    {
      "generals": [
        {
          "name": "乙",
          "position": "COMMANDER",
          "troops": 5000,
          "attack": 150,
          "defense": 100,
          "speed": 90
        }
      ]
    }
  ]
}
```

**常见报错 → 原因**

| 报错                                                            | 原因                                                                                                        |
| --------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| `未知战法`                                                      | `skill_library` 中没有该 ID；请先定义战法                                                                   |
| `缺少 intelligence：本场存在谋略伤害战法`                       | 任意战法有 `STRATEGY` 伤害时，所有参战武将都要写 `intelligence`                                             |
| `每名武将最多 2 个携带战法`                                     | `carried_skills` 超过 2 个；自带战法请写 `inherent_skill`                                                   |
| `skills 不能与 inherent_skill / carried_skills 同时使用`        | 旧式 `skills` 简写与显式槽位只能二选一                                                                      |
| `只有 preparation = REQUIRED 的战法才能配置 prepare_effects`    | 两段式准备必须写 `preparation: "REQUIRED"`                                                                  |
| `只有 ACTIVE / TROOP / FORMATION 战法支持给单个效果指定 target` | 逐效果目标仅限这三种类型                                                                                    |
| `必须提供 continuous_damage_coefficient`                        | 灼烧/水攻/中毒/溃逃/沙暴/叛逃必须给跳伤系数                                                                 |
| `必须提供 rate`                                                 | 8 个伤害增减伤状态 + 2 个发动率状态必须给幅度；普通方向必须非负，四个最终方向允许负参数                     |
| `rate 必须是 >= 0`                                              | 方向由 `state_id` 决定（`*_up` / `*_down`），不要用负数                                                     |
| `同一个状态 ... 不同的 chance`                                  | 同一个战法内相同 `state_id` 必须使用相同的 `chance`                                                         |
| `effect_chance 必须在 [0, 1] 内`                                | 触发时生效概率越界                                                                                          |
| `需要 ... 形式的参数，当前 JSON 配置暂不支持`                   | 群攻/铁索/援护/分担/分摊需要对象引用或比例                                                                  |
| 命令**没有任何输出**，`$LASTEXITCODE` 是 `9009`                 | PowerShell 的 `python` 是 Windows 应用商店别名：改用 `py -3` 或 `Get-Command python` 找到真实路径后直接运行 |
| `应为 JSON 对象，实际为 list`                                   | 该字段要写对象却写成了数组；`prepare_effects` 现支持数组简写，其余字段请写成对象                            |

固定 `--seed` 可复现；报错信息会带 JSON 路径（例如 `$.teams[0].generals[0].apply_states[1].state_id`），
按路径定位即可。

**接下来读**

- 武将自定义（以三战 SP马超为示例，含 `generals.json` + `general_config.json`）：[`docs/CUSTOM_GENERALS.md`](docs/CUSTOM_GENERALS.md)
- 战法自定义（全部参数、八种类型、混合目标与触发器）：[`docs/CUSTOM_SKILLS.md`](docs/CUSTOM_SKILLS.md)
- 一回合内的精确判定顺序：[`docs/ROUND_PHASES.md`](docs/ROUND_PHASES.md)
- 更多示例：`samples/two_phase_skill.json`（两段式准备）、`samples/mixed_targets.json`（混合目标）、
  `samples/activation_states.json`（发动率状态 + 状态概率）、`samples/nested_probability.json`（施加概率 + 生效概率）、
  `samples/custom_team_library.json`（完整战法库/武将库）

## 目录结构

```text
battle_arena/
├── start.bat                 # Windows 一键启动
├── .venv/                    # 项目虚拟环境（由启动器生成，已 gitignore）
├── .gitignore
├── sgs_v2/                   # 内置 2026 战斗引擎（独立运行必需）
│   ├── __init__.py
│   └── battle_core/          # 引擎全部生产代码
├── docs/                     # 随项目附带的中文教程与回合阶段说明
│   ├── CUSTOM_GENERALS.md
│   ├── CUSTOM_SKILLS.md
│   └── ROUND_PHASES.md
├── battle_arena/
│   ├── bootstrap.py      # 优先把项目内置 sgs_v2 加入 sys.path
│   ├── config.py         # JSON 配置 schema + 校验 + 加载
│   ├── data_store.py     # data/ 主库/测试库合并（样例只引用 ID）
│   ├── special_skills.py # 自定义 TROOP/FORMATION → 引擎动态准入
│   ├── special_states.py # 明策 / 军令等框架特殊状态
│   ├── custom_skills.py  # 自定义战法 → SkillDefinition
│   ├── active_skills.py  # 主动/突击战法调度（框架级补齐）
│   ├── action_specs.py   # 扩展 actions / triggers 模型
│   ├── action_executor.py # 属性修改/偷取/治疗率/条件/重复动作执行
│   ├── skill_trigger_system.py # 准备/主动/伤害/普攻/回合/行动触发器
│   ├── activation_rules.py # 技能发动率增减状态
│   ├── state_chance.py   # PASSIVE/COMMAND 等战前状态的概率闸门
│   ├── state_effect_gate.py # 状态触发概率（主动触发入口）与生效闸门
│   ├── damage_rules.py   # 兵种克制 + 一般/最终增减伤 + 增减伤状态
│   ├── deferred_damage.py # 伤害延后结算账本（象兵）：拆分记账 + 行动开始分期结算
│   ├── removability.py   # 状态可移除判定与正负分类
│   ├── state_mutation.py # 状态变更唯一出口（驱散/净化/转换/转移）
│   ├── removal_policy.py # 把四种动作接入引擎 StateRemovalPolicy（最后注册）
│   ├── builder.py        # 配置 → BattleContext / BattleSystems / BattleEngine
│   ├── report.py         # 事件 → 中文战报 + 统计
│   ├── runner.py         # 单场模拟 / 蒙特卡洛
│   ├── targeting.py      # 扩展目标模式与单体目标选择
│   ├── scaling.py        # 属性对战法/状态数值的影响
│   ├── state_scaling.py  # 战前战法状态按施加时属性缩放
│   ├── ai_import.py     # OpenAI 兼容 AI/OCR 与安全导入提案
│   ├── web_data.py      # 网页端目录、请求转换与对战结果
│   ├── web_server.py    # 标准库 HTTP 服务 + JSON API
│   ├── web/              # 原生 HTML/CSS/JS 网页端
│   │   ├── index.html
│   │   ├── styles.css
│   │   ├── app.js
│   │   └── bg.png        # 水墨背景图（三战视觉改版）
│   └── __main__.py       # CLI（run / web）
├── data/
│   ├── generals.json     # 【三战】武将基础资料（11 名，含 star）
│   ├── general_config.json # 全部武将的等级/进阶/兵种/自由点/总属性
│   ├── skills.json       # 【三战】战法（29 个）
│   ├── test_generals.json # 【测试】武将基础资料（示例队伍与变体，44 名）
│   ├── test_skills.json  # 【测试】战法库（示例自定义战法，39 个）
│   ├── skill_config.json # 战法中文介绍与网页端展示标签（68 个）
│   ├── bonds.json        # 规范化缘分
│   ├── meta.json         # 网页端默认战斗参数 + 分组统计
│   └── normal_attack/    # 引擎旧 F(N) 查表（伤害/治疗已改分段公式）
│       └── troop_function_table_1_10000.csv
├── tools/
│   ├── normalize_data.py # 旧样例一次性迁移工具（默认不覆盖 data/）
│   ├── skill_descriptions.py # 旧版战法中文简介迁移表（网页现用 data/skill_config.json）
│   └── start_web.ps1     # 环境检查 / 创建 .venv / 启动后台
├── samples/
│   ├── xiliang_vs_baima.json   # 自定义西凉铁骑/白马义从 + 主动/突击/准备/谋略战法
│   ├── custom_generals.json    # 自定义阵法/兵种效果 + 指挥治疗 + 缴械/技穷控制
│   ├── custom_team_library.json# 战法库 + 武将库（推荐写法）
│   ├── fugui_qi.json          # 富贵骑：3 将 9 战法 + 自建测试队
│   ├── two_phase_skill.json    # 两段式准备战法（第一段立即结算 + 准备 + 第二段）
│   ├── mixed_targets.json      # 逐效果目标（队友/自己/敌军/全体敌军）
│   ├── activation_states.json  # 技能发动率增加/降低 + 状态施加概率
│   ├── nested_probability.json # 指挥 50% 施加缴械 + 缴械 50% 触发
│   ├── my_first_team.json      # 起步模板：复制一份改成自己的队伍
│   └── minimal_custom.json     # 单个自定义武将 + 单个自定义战法（最小示例）
├── tests/                      # unittest 用例
└── VENDORED_ENGINE_NOTICE.md   # 内置引擎来源与同步说明
```

## 网页端数据与设计计划

- 规范化数据：[`data/README.md`](data/README.md)
- 数据维护：直接修改 `data/`（主库 `generals.json` / `skills.json`，测试库 `test_generals.json` / `test_skills.json`，动态武将配置 `general_config.json`，战法介绍/标签 `skill_config.json`）；命令行和网页端都读取这些文件。**测试库条目只是验证夹具**：与规则冲突时直接删除重建，只有三战库需要向后兼容。
- 网页端实现：`python -m battle_arena web --open`
- 设计与实施记录：[`WEB_UI_PLAN.md`](WEB_UI_PLAN.md)

### AI 导入

网页端顶栏的「AI导入」只支持**武将/战法文字设计稿**，不处理普通问答、代码生成、
修改或删除现有数据。

- AI 与 OCR 只支持 OpenAI 兼容接口；
- 输入框上方提供「武将模板」「战法模板」按钮，点击后按固定格式填入设计稿模板，方便快速导入；
- 页面左上角显示对话累计 token 消耗（输入/输出），AI 每条回复下方小字显示该次用量；用量仅在本页内存中累计；
- 设置弹窗提供「清除配置」按钮，一键清空已保存的 API Key（保留来源、模型名称与 API 地址）；
- 设置保存在项目根目录 `.ai_settings.json`，已加入 `.gitignore`，API Key 不回传页面；
- 可选配置 OCR 模型用于图片识别；
- 一次只生成一个武将或一个战法；
- 没有明确“三战 / 测试”分类时会先追问；普通“受智力影响”只决定伤害类型，
  “受属性影响”按系数语义规范判定（受其它属性影响/受差影响需要缩放基准，缺少基准时 AI 会追问）；
- AI 生成结果先显示预览，确认后才写入 `data/`，不会直接覆盖现有条目。

## 新增武将 / 战法教程

- 武将自定义（三战示例、基础资料、等级/进阶/自由点、`general_config.json`）：[`docs/CUSTOM_GENERALS.md`](docs/CUSTOM_GENERALS.md)
- 战法自定义（参数、类型示例、状态、准备、混合目标、触发器）：[`docs/CUSTOM_SKILLS.md`](docs/CUSTOM_SKILLS.md)

## 配置说明

顶层字段：

| 字段               | 类型   | 必填 | 说明                                                   |
| ------------------ | ------ | ---- | ------------------------------------------------------ |
| `teams`            | 数组   | 是   | 必须恰好 2 支队伍                                      |
| `max_rounds`       | 整数   | 否   | 最大回合数，默认 8                                     |
| `battle_id`        | 字符串 | 否   | 战斗标识                                               |
| `skill_library`    | 对象   | 否   | 可复用战法库：键 = 战法 ID，值 = 战法定义              |
| `general_library`  | 对象   | 否   | 可复用武将库：键 = 模板名，值 = 武将定义               |
| `bonds`            | 数组   | 否   | 缘分（框架级属性加成 + 可选开局状态，成员须同队）      |
| `max_command_cost` | 整数   | 否   | 每队御值上限（仅校验，不参与战斗数值）                 |
| `aptitude_rates`   | 对象   | 否   | 适性属性倍率，默认 `S/A/B/C = 1.2/1.0/0.85/0.7`        |
| `troop_counters`   | 数组   | 否   | 兵种克制关系 `[克制方, 被克方]`，默认骑→盾/盾→弓/弓→枪 |
| `counter_rate`     | 数值   | 否   | 克制幅度，默认 `0.12`（±12%）                          |

队伍字段：`team_id`（默认 A / B）、`generals`（1–3 名）。
`generals` 元素支持三种写法：完整对象、字符串（引用武将模板）、
`{"base": "模板名", ...覆盖字段}`。
武将字段：

| 字段                           | 类型   | 必填 | 说明                                                                  |
| ------------------------------ | ------ | ---- | --------------------------------------------------------------------- |
| `name`                         | 字符串 | 是   | 武将名                                                                |
| `position`                     | 枚举   | 是   | `COMMANDER` / `DEPUTY_1` / `DEPUTY_2`，队伍位置必须连续且恰有一名主将 |
| `troops`                       | 整数   | 是   | 初始兵力；网页端上限 10000，核心 JSON 当前不强制该上限                |
| `attack` / `defense` / `speed` | 数值   | 是   | 基础三维                                                              |
| `intelligence`                 | 数值   | 否   | 谋略伤害/防御使用，缺省时引擎按默认处理                               |
| `charisma`                     | 数值   | 否   | 魅力；内政/目标选择使用，不参与引擎伤害公式                           |
| `politics`                     | 数值   | 否   | 政治；内政/目标选择使用，不参与引擎伤害公式                           |
| `level`                        | 整数   | 否   | 默认 50，参与伤害等级缩放                                             |
| `morale`                       | 整数   | 否   | 默认 100，参与士气伤害系数                                            |
| `troop_type`                   | 枚举   | 否   | `CAVALRY` / `SHIELD` / `BOW` / `SPEAR` / `SIEGE`                      |
| `troop_aptitude`               | 枚举   | 否   | 简写：当前入战兵种适性，按倍率缩放四项属性                            |
| `aptitudes`                    | 对象   | 否   | 各兵种适性表，如 `{"CAVALRY":"S","SHIELD":"A"}`                       |
| `command_cost`                 | 整数   | 否   | 御值 0–10，配合 `max_command_cost` 校验                               |
| `faction`                      | 字符串 | 否   | 阵营，部分阵法/战法会读取                                             |
| `inherent_skill`               | 战法   | 否   | 自带战法，固定占第 1 槽（`SkillSlot.INHERENT`）                       |
| `carried_skills`               | 数组   | 否   | 携带战法，最多 2 个，占第 2/3 槽（`LEARNED_1/2`）                     |
| `skills`                       | 数组   | 否   | 旧式简写：`[a,b,c]` = 自带 a + 携带 b、c，最多 3 个                   |

战法槽位固定三个：**1 个自带（固定）+ 2 个携带（空槽）**。

```jsonc
{
  "name": "自建·玄甲将军",
  "inherent_skill": "my_command_guard",            // 自带战法 → SkillSlot.INHERENT
  "carried_skills": ["my_active_heal", "my_final_aura"]    // 携带战法 → LEARNED_1 / LEARNED_2
}
```

- `carried_skills` 最多 2 个；`skills` 与 `inherent_skill`/`carried_skills` 不能混用；
- 旧写法 `"skills": [a, b, c]` 等价于 `inherent_skill: a` + `carried_skills: [b, c]`；
- 不写 `inherent_skill` 时第 1 槽留空，携带战法仍占第 2/3 槽；
- 三个槽位战法 ID 必须互不重复；
- `base` 继承模板时自带战法保留，`carried_skills` 可整体覆盖。

战法本身有两种写法：

```jsonc
// 所有战法都必须定义在 skill_library 或这里；旧预设 ID 已删除。
// 可直接写自定义战法对象：
"skills": [
  {
    "id": "my_active",
    "name": "自定义主动",
    "type": "ACTIVE",              // ACTIVE / ASSAULT / PASSIVE / COMMAND / TROOP / FORMATION
    "activation_chance": 0.35,       // 发动率，默认 1.0
    "target": "FIXED_ALL_ENEMIES", // SkillTargetMode 同名枚举
    "preparation": "REQUIRED",     // 需要准备一回合
    "prepare_effects": {            // 第一段：发动当回合立即结算（可选）
      "target": "SELF",             // 默认沿用外层 target
      "apply_states": [
        { "state_id": "barrier", "expires_round": 2 }
      ]
    },
    "damage": { "type": "WEAPON", "coefficient": 1.46, "final_rate": 0.3 },
    "apply_states": [
      {
        "state_id": "disarm",
        "expires_round": 2,   // expires_round = 持续回合数
        "chance": 0.5,         // 每个目标独立判定；ACTIVE/ASSAULT/PASSIVE/COMMAND 均支持
        "removable": true      // true / false；省略时按来源战法类型推导
      },
      {
        "state_id": "arena_final_up",
        "rate": 0.2,           // 最终伤害 +20%（方向由 state_id 决定）
        "expires_round": 2
      }
    ],
    "recovery": [120],
    "dispel": { "max": 2 },                        // 驱散增益（可选，受 removable/来源等级限制）
    "cleanse": { "max": 2 },                       // 净化减益（可选，受 removable/来源等级限制）
    "transition_states": ["flood_prepared"]        // 转换：结束本战法自己的前置形态（可选）
  }
]
```

- `damage` 可写单个对象或数组；`type` 支持 `WEAPON`（兵刃）与 `STRATEGY`（谋略）；
  技能级 `damage`/`damages` 简写同时接受 `damage_type` 键（与 `effects` 数组一致）；
  触发器 damage 动作另支持 `MATCH_INCOMING`（溯江摇橹）：伤害类型沿用触发事件的
  受击类型，受击非兵刃/谋略时不反击；
- 特殊状态：捕获不可被驱散/净化；破坏、伪报、威慑按 `removable` + 施放者等级判定；
- `prepare_effects` 用于"第一段立即结算 + 准备一回合 + 第二段"的两段式战法，必须配合
  `preparation: "REQUIRED"`；它支持 `target / target_count / effects / damage / apply_states /
  recovery / dispel / cleanse / transition_states`，每个效果也可以单独写 `target`；
- `prepare_effects` 也可直接写数组（等价于 `{"effects": [...]}`）；一段里要打不同目标时用逐效果
  `target` 或 `effects` 即可，不需要拆战法；
- `damage[].final_rate` = 该段伤害的最终方向修正；正数进入“最终造成伤害增加”，负数进入“最终造成伤害减少”（幅度取绝对值）；
- `arena_outgoing_up` / `arena_outgoing_down` / `arena_incoming_up` / `arena_incoming_down` /
  `arena_final_up` / `arena_final_down` / `arena_final_incoming_up` / `arena_final_incoming_down`
  为方向明确的增减伤状态；普通方向必须给非负 `rate`，最终方向允许负参数并按绝对值计算；
  旧 ID `arena_*_mod` 仍兼容，会按 `rate` 正负自动拆分；
- **存在谋略伤害时，所有参战武将都必须提供 `intelligence`**（引擎的谋略公式需要双方智力）。
- `target_count` 仅在 `CHOOSE_N_*` 目标模式下使用；`group` 动作支持区间写法
  `[最小, 最大]`（随机取人数，如虚实奇谋刚毅 2-3 人）；
- `group` 动作 `target` 支持**数组条目**（刀出如霆“自身+随机友军优先张苞”）：
  每条 `{ "target": 模式, "count": 人数, "priority_names": [武将名...] }`
  独立选人后拼接；`priority_names` 中存在同队存活者则必选，否则按模式随机；
- `normal_attack` 动作支持可选 `attacker`（目标模式字符串，垂心万物）：以该模式解析的
  单位为攻击者尝试普攻；解析失败或攻击者处于缴械/震慑时视为尝试失败，不产生攻击；
- `arena_activation_up` 状态动作支持可选 `skip_prepare_chance`（0-1，锦囊妙计）：持有者
  施放自带准备战法那一刻按此概率跳过准备、立即完整结算（详见 `docs/CUSTOM_SKILLS.md` 7.6）；
- 触发条件支持 `commander_aptitude`（S/A/B/C，虚实奇谋）：我军主将当前兵种适性
  等于指定值时触发；
- 触发条件支持 `source_skill_self: true`（水淹七军）：仅当被发动/开始准备的
  战法就是触发器所属战法本身时触发——发动携带战法不算（递进类战法用）；
  不写该条件时 `ACTIVE_SKILL_AFTER` 对拥有者本人发动的任何主动战法都成立
  （神火计“自身发动主动战法后”口径）；
- **战法发动 / 普通攻击触发事件按“动作 × 时机”命名，主体缺省为自己**（2026-11-24）：
  `ACTIVE_SKILL_BEFORE` / `_CAST` / `_AFTER`、`ASSAULT_SKILL_BEFORE` / `_CAST` / `_AFTER`
  （成功发动主动 / 突击战法的前 / 时 / 后；“前”可取消发动），`NORMAL_ATTACK_BEFORE` /
  `NORMAL_ATTACK_AFTER`（普攻命中前 / 后；被规避不算命中）。观察他人写
  `subject_side`（ALLY / TEAM / ENEMY / ANY），限定主将 / 副将写 `subject_position`；
  主动与突击都要观察时 `event` 写数组（v4.76 起数组可混装任意触发时机：多条单事件触发器
  共用动作 / 条件 / 上限，各时机仍按各自规则判定）；自己被普攻写 `subject_side: ANY` +
  `target_side: SELF`。旧事件名（`ALLY_SKILL_ACTIVATED` / `ACTIVE_SKILL_READY` /
  `ACTIVE_SKILL_ACTIVATED` / `ALLY_NORMAL_ATTACK` / `NORMAL_ATTACK_DEALT|RECEIVED|INCOMING`）
  与条件字段 `subject_scope` / `source_owner` / `normal_attack_roles` 已退役；
- `PREPARE_SKILL_START` 仅在拥有者本人开始准备时触发；观察他人发动的打断类效果写
  `ACTIVE_SKILL_BEFORE` + `subject_side: ENEMY`；
- arena 增减伤状态的 `requirement` 新增 `"normal_attack"`（2026-11-24，至柔动刚）：只对
  **普通攻击来源**的伤害生效（含连击第二击与 `normal_attack` 动作的额外普攻；突击、
  反击、持续伤害、战法伤害都不匹配），全部 `arena_*` 增减伤状态支持；
  `"inherit_skill"` 仍仅 `arena_outgoing_up` / `arena_outgoing_down`；
- `steal` 动作新增 `apply_type: "random"` + `apply_amounts: N`（2026-11-24）：每次执行
  从 `attributes` 随机抽取 N 种属性（不写 = 全部，原有行为不变），`scaling` / `duration` /
  `max_stacks` / `stack_group` 照常生效；受击触发里“偷伤害来源”写
  `"target": "TRIGGER_COUNTERPART"`；
- `conditional` 分支 `actor_position` 支持 `COMMANDER` / `NOT_COMMANDER`；分支
  `chance` 失败即终止（不会落入下一分支）。
- **持续伤害状态**（`burn`/`flood`/`poison`/`rout`/`sandstorm`/`rebellion`）必须提供
  `continuous_damage_coefficient`；可用回合窗口由框架调用引擎的
  `calculate_lifecycle_window` 计算，在目标行动开始时结算。
- `cleave` / `chain_link` / `guard` / `damage_share` / `damage_split` 需要带对象引用或比例的
  专用参数，当前 JSON 入口暂不开放（会给出明确报错）。

### 战法发动提示（2026-11-16）

战报会在**战前准备**（`BATTLE_START` 触发器 / 被动·指挥静态效果）、
**大回合开始**（`ROUND_START`）、**武将行动开始时**（`ACTION_START_SKILLS` 等）
打印 `X 发动了【战法名】`，随后才是效果行；同一回合内同一战法只打印一次。
状态驱动的效果（锦囊）在判定成功时同样打印来源战法的发动提示。

### 战前发动阶段由战法类型决定（2026-11-16）

战前准备顺序固定为 **被动 → 阵法 → 兵种 → 指挥**，且**阶段由战法类型决定，不支持覆盖**
（配置里出现 `pre_battle_stage` 会直接报错）：

- 被动/指挥：框架在各自阶段注册处理器，派发该类型战法的 `PRE_BATTLE_SKILL` 触发器；
- 阵法/兵种：装配 installer 在 FORMATION / TROOP 阶段派发；
- 战前效果统一写 `PRE_BATTLE_SKILL`，不要写 `BATTLE_START`（那是全部战前阶段之后）。

### 追亡夺气批次能力（2026-11-17）

- 目标：`SINGLE_HIGHEST_BUFF_COUNT_ENEMY`（增益状态最多敌军单体，含不可驱散增益计入
  数量）、`SINGLE_ENEMY_COMMANDER`（敌军主将）；
- `dispel.max` 支持区间 `[最小, 最大]`（执行时随机取数量）；
- `remove_state` 支持 `count`（按施加序移除 N 个实例）与 `stack_group` 过滤；
- `repeat` 支持 `iteration_chance`（每轮独立判定，失败即终止本轮后续重复）；
- `conditional` 分支支持 `has_stack_state` / `state_layers_min` / `stack_group`
  （按状态实例数下限匹配；注意龙胆类“每层=多属性实例”时 layers 按实例数计）；
- `AttributeScaling.a` 支持小数（不再向上取整）；
- 修复：`prepare_effects` 块级 `dispel` / `cleanse` / `transition_states` 此前注册后
  无人消费（从未执行），现在 prepare 段结算时执行。

### 阵法 / 兵种发动时机（2026-11-16）

`PRE_BATTLE_SKILL`：在战前 FORMATION / TROOP 阶段（该战法自己的发动时机）派发，
早于指挥阶段。阵法与兵种的效果应写在 `PRE_BATTLE_SKILL` 触发器里；写
`BATTLE_START` 会拖到所有指挥战法之后，属于错误时机。纯触发器型阵法不产生
空战法记录（战报只有一行 `X 发动了【阵法】` + 效果行）。

### 行动开始类时机（2026-11-16）

- `ACTION_START_SKILLS`：**携带者行动开始时**（该单位状态类效果结算之后、主动战法与
  普攻之前）发动“每回合”类战法；同一携带者多个时按 被动 → 阵法 → 兵种 → 指挥 排序。
  官方描述中的“每回合”“回合开始”“第 N 回合”默认用此事件；
- `ROUND_START`：**大回合开始**（所有单位行动前），仅“战斗回合开始”“第 N 个战斗回合”
  这类明确写“战斗回合”的效果使用；
- 指挥常驻效果（如锦囊妙计给全队挂「锦囊」）在**战前准备**用 `apply_states` 施加。

### 扩展目标模式

除了引擎原有的 `SINGLE_RANDOM_ENEMY` / `FIXED_ALL_ENEMIES` 等模式，框架还支持：

| 目标                                        | 含义                                                                  |
| ------------------------------------------- | --------------------------------------------------------------------- |
| `ALL_SINGLE_ENEMY`                          | 全体敌军；每个目标独立执行效果判定（50% 状态 = 每名敌军各掷一次 50%） |
| `ALL_SINGLE_ALLY`                           | 全体友军（不含自己）；每个目标独立判定                                |
| `ALL_SINGLE_TEAM`                           | 全体我军（含自己）；每个目标独立判定                                  |
| `SINGLE_HIGHEST_<属性>_<ENEMY\|ALLY\|TEAM>` | 选择指定范围内属性最高的单体目标                                      |
| `SINGLE_LOWEST_<属性>_<ENEMY\|ALLY\|TEAM>`  | 选择指定范围内属性最低的单体目标                                      |
| `SINGLE_ALLY_PRIORITY_COMMANDER`            | 优先主将、否则随机友军（不含自己；仅用于 `actions`）                  |

`<属性>` 可取：`ATTACK`（武力）、`DEFENSE`（统率）、`SPEED`（速度）、
`INTELLIGENCE`（智力）、`CHARISMA`（魅力）、`POLITICS`（政治）、
`COMBAT_TOTAL`（武力+统率+速度+智力）、`TROOPS`（当前兵力）、
`APTITUDE`（目标自身入战兵种的适性，S > A > B > C）。

示例：

```jsonc
"target": "ALL_SINGLE_ENEMY"                  // 全体敌军，每个目标独立判定
"target": "SINGLE_LOWEST_DEFENSE_ENEMY"       // 统率最低的敌军
"target": "SINGLE_HIGHEST_INTELLIGENCE_TEAM"  // 智力最高的我军（含自己）
"target": "SINGLE_LOWEST_APTITUDE_ENEMY"      // 适性最低的敌军
```

- 单体模式出现并列最优时，随机选择其中一个（使用战斗种子，可复现）；
- `APTITUDE` 按目标自己的 `troop_type` 在该武将 `aptitudes` 中的等级比较；
  未配置适性时按最低处理；
- `ALL_SINGLE_*` 与 `SINGLE_*` 扩展目标只能用于 **ACTIVE / TROOP / FORMATION** 的逐效果 `target` 或外层 `target`。

### 属性影响（scaling）

`damage[]` / `apply_states[]` 可以声明属性对数值的影响：

```jsonc
"damage": {
  "type": "STRATEGY",
  "coefficient": 1.5,
  "scaling": {
    "attribute": "INTELLIGENCE", // 取施法者当前属性
    "a": 50,                     // 必填；可为负数，小数按 ceil(a) 向上取整
    "b": 50,                     // 必填；必须大于 0
    "c": 1                       // 选填，默认 1；不能为 0
  }
},
"apply_states": [
  {
    "state_id": "burn",
    "chance": 0.6,
    "effect_chance": 0.5,
    "continuous_damage_coefficient": 0.8,
    "scaling": {
      "attribute": "INTELLIGENCE",
      "a": 50,
      "b": 50,
      "c": 1
    }
  }
]
```

- 倍率公式：`((属性值 + a) / b) × c`；不写 `scaling` 时倍率恒为 **1**；
  `a` / `b` 必填，`b > 0`；`c` 缺省 1 且不能为 0；`a` 为小数时按 `ceil(a)` 向上取整；
- 最终伤害率/概率 = 基础值 × 倍率（例如基础伤害率 100%、武力 50、a/b/c=50/50/1 →
  `((50+50)/50)×1×100% = 200%`）；
- 倍率最低为 0；概率类结果再 clamp 到 `[0, 1]`；
- 也可以把 `scaling` 写在战法对象顶层，作为所有未单独声明效果的默认规则；
- 伤害的 `scaling` 缩放 `coefficient`；
- 状态的 `scaling` 同时作用于 `chance`（施加概率）、`effect_chance`（触发概率）、
  `continuous_damage_coefficient`（持续伤害输出）以及状态幅度 `rate`（如增减伤/发动率）；
  `effect_chance` 的缩放只在该状态显式配置了 `effect_chance` 时生效；
- 也可以用 `chance_scaling` / `effect_chance_scaling` / `output_scaling` 分别覆盖；
- 概率缩放可再写 `chance_cap` / `chance_floor`（`effect_chance_*` 同理）限制上下限；**所有概率类字段**（触发器 / 各动作的 `chance`、`chance_all`、`iteration_chance`、状态原生概率参数、战法级发动率等）统一支持 `X_scaling` / `X_cap` / `X_floor`，写错兄弟键会报错（v4.61，见 CUSTOM_SKILLS 5.1.2）；`actions` 中的 `state` / `attribute` 可写 `removable: false`；
- 进阶 bonus：`activation_bonus`（发动率）、`chance_bonus`（施加率）、`effect_chance_bonus`（状态自身触发率）、`trigger_chance_bonus`（事件触发器概率）、`rate_bonus`（仅 `arena_*` 增减伤幅度）；
  实际值 = 属性缩放后的值 + bonus × 武将进阶数，再执行 `*_cap` 并 clamp；未配置时按 0 处理；
- `actions.state.bonus` 支持按武将进阶（`ADVANCEMENT`，不是 `star`）或目标当前状态（`TARGET_STATE`）追加施加概率；
  `TARGET_STATE` 可用 `required_owner_position` 限定主将，并用 `stack_mode: ONCE / PER_STACK` 控制多层只算一次或每层都算；
  该字段只支持 `actions` 中的 `state`，且必须是对象数组；详见 [`docs/CUSTOM_SKILLS.md`](docs/CUSTOM_SKILLS.md)；
- 字段名兼容大小写（`a/A`、`b/B`、`c/C`）；旧的 `coefficient` / `reference` 已废弃，
  配置后会直接报错并提示迁移；
- 持续伤害系数和状态触发概率在**施加时**计算并冻结；之后施法者属性再变化，
  已施加状态的输出/触发概率不会改变；
- ACTIVE/ASSAULT 每次施放时按当前属性计算；
- PASSIVE/COMMAND 等战前战法的非状态效果（如伤害）按**战前准备时**属性计算；
  如果这些战法施加状态，状态相关数值按**状态施加时**属性计算；
- 可用属性：`ATTACK` / `DEFENSE` / `SPEED` / `INTELLIGENCE` / `CHARISMA` /
  `POLITICS` / `COMBAT_TOTAL` / `TROOPS` / `LEVEL`。

复杂战法（属性偷取、条件分支、每回合/友军发动/受控触发）可用
`actions` / `triggers`；字段与示例见
[`docs/CUSTOM_SKILLS.md`](docs/CUSTOM_SKILLS.md)
的第 6 节“effects、actions 与 triggers”。

### 逐效果指定目标（同一个战法打不同目标）

默认整个战法共用一个 `target`。如果希望"给随机队友加状态、给自己加状态、给随机敌军加负面、再打伤害"，
可以给每个效果单独写 `target`；用 `effects` 还能精确控制执行顺序：

```jsonc
{
  "id": "mixed_support",
  "type": "ACTIVE",
  "activation_chance": 1.0,
  "effects": [
    { "type": "state", "state_id": "first_aid", "rate": 0.5,
      "expires_round": 2, "target": "SINGLE_RANDOM_ALLY" },
    { "type": "state", "state_id": "sure_hit", "expires_round": 2,
      "target": "SELF" },
    { "type": "state", "state_id": "arena_incoming_up", "rate": 0.2,
      "expires_round": 2, "target": "SINGLE_RANDOM_ENEMY" },
    { "type": "damage", "damage_type": "WEAPON", "coefficient": 1.5,
      "target": "FIXED_ALL_ENEMIES" }
  ]
}
```

- `effects` 的每项 `type` = `state` / `damage` / `recovery`，按数组顺序结算；
- 也可以不写 `effects`，在 `apply_states[]` / `damage[]` / `recovery[]` 单项里写 `target`
  （此时顺序固定为 伤害 → 状态 → 治疗）；
- 没写 `target` 的项沿用外层 `target`；目标相同的连续效果只选一次目标；
- 只有 **ACTIVE** 支持；`effects` 不能与旧式三个字段混用；
- 某一组没有合法目标只会跳过该组，不会让整个战法失败。

可运行示例：`samples/mixed_targets.json`。

### 状态名速查（`state_id`）

写 `apply_states[].state_id` 时用小写字符串；战报显示官方中文名。

| 分类                                               | `state_id`                                                                                                                                                                                                                                                                                                   |
| -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 持续伤害（需 `continuous_damage_coefficient`）     | `burn` 灼烧、`flood` 水攻、`poison` 中毒、`rout` 溃逃、`sandstorm` 沙暴、`rebellion` 叛逃                                                                                                                                                                                                                    |
| 控制                                               | `silence` 计穷、`disarm` 缴械、`confusion` 混乱、`weakness` 虚弱、`healing_ban` 禁疗、`taunt` 嘲讽、`provoke` 挑拨、`stun` 震慑、`false_report` 伪报、`equipment_disable` 破坏、`capture` 捕获、`intimidation` 威慑                                                                                          |
| 增益                                               | `combo` 连击、`evasion` 规避、`barrier` 抵御、`insight` 洞察、`first_strike` 先攻、`sure_hit` 必中、`defense_pierce` 破阵（完整无视）、`defense_pierce_rate` 破阵（按 `rate` 部分无视）、`counterattack` 反击、`jian_xiong` 奸雄（需 `rate`：持有者造成伤害后治疗状态施加者，如乱世奸雄的副将→主将）         |
| 会心/奇谋                                          | `critical` 会心、`strategy_critical` 奇谋（`effect_chance` 触发概率，缺省 100%；`rate` 会心伤害加成增量，叠在基础 +100% 上，缺省 0；多状态并存概率相加、加成相加且基础只计一次）                                                                                                                             |
| 功能减益                                           | `ambush` 遇袭                                                                                                                                                                                                                                                                                                |
| 增减伤（方向由 `state_id` 决定；最终方向取绝对值） | `arena_outgoing_up` 造成伤害增加、`arena_outgoing_down` 造成伤害降低、`arena_incoming_up` 受到伤害增加、`arena_incoming_down` 受到伤害降低、`arena_final_up` 最终造成伤害增加、`arena_final_down` 最终造成伤害减少、`arena_final_incoming_up` 最终受到伤害增加、`arena_final_incoming_down` 最终受到伤害减少 |
| 发动率（`rate` 为正数幅度）                        | `arena_activation_up` 技能发动率增加、`arena_activation_down` 技能发动率降低                                                                                                                                                                                                                                 |
| 默认数值为 0（🟡）                                  | `weapon_lifesteal` 倒戈、`strategy_lifesteal` 攻心、`vigilance` 警戒、`damage_reduction_pierce` 看破                                                                                                                                                                                                         |
| 暂不支持（⛔）                                      | `cleave` 群攻、`chain_link` 铁索连环、`guard` 援护、`damage_share` 分担、`damage_split` 分摊                                                                                                                                                                                                                 |

完整表格（含引擎枚举名与参数说明）见
[`docs/CUSTOM_SKILLS.md`](docs/CUSTOM_SKILLS.md) 的 **5.2 常用状态速查**。

发动率状态示例：

```jsonc
"apply_states": [
  {
    "state_id": "arena_activation_up",
    "rate": 0.15,           // +15 个百分点
    "skill_type": "ACTIVE", // ACTIVE / ASSAULT / ALL（默认 ALL）
    "skill_slot": "INHERENT", // 可选，默认全部槽位
    "chance": 0.8,          // 80% 概率施加（支持 PASSIVE/COMMAND）
    "expires_round": 3
  }
]
```

有效发动率 = `clamp(定义发动率 + 引擎加成 + up − down, 0, 1)`；
框架自行掷骰后会让引擎解析器跳过第二次判定，避免同一次施放判定两次。

### 状态生效概率（`effect_chance`）

`chance` 是“是否施加”，`effect_chance` 是“状态触发时是否生效”：

```jsonc
"apply_states": [
  {
    "state_id": "disarm",
    "chance": 0.5,         // 50% 概率施加缴械
    "effect_chance": 0.5,  // 缴械每次检查时 50% 概率生效
    "expires_round": 2
  }
]
```

所有可施加状态都支持 `effect_chance`，默认 `1.0`。其中缴械（`block_probability`）、
规避/急救/休整（`probability`；急救和休整另需 `rate`）、会心/奇谋（`chance`）写入引擎原生参数；
持续伤害/持续恢复/规则钩子等主动触发在每次触发时按 `effect_chance` 掷一次，失败只跳过本次触发。

> 状态的来源类型顺序：缘分 → 被动 → 阵法 → 兵种 → 指挥 → 装备 → 主动/突击；
> 同档再按 `priority`（`HIGH` / `NORMAL` / `LOW`，默认普通）和最近一次施加/刷新顺序。
> 显性失去条件可用 `loss_conditions`（如 `HOLDER_TROOPS_BELOW`），与 `expires_*` 为 OR；
> 不写条件不会仅因回合开始或兵力低而默认移除。

## 战法执行路径

| 战法类型                                                | 由谁调度                          | 时机                                                 |
| ------------------------------------------------------- | --------------------------------- | ---------------------------------------------------- |
| `PASSIVE`                                               | 2026 引擎                         | PRE_BATTLE 阶段 1                                    |
| `FORMATION`                                             | 2026 引擎（含准入/安装）          | PRE_BATTLE 阶段 2，每队最多 1 个阵法，校验适用兵种   |
| `TROOP`                                                 | 2026 引擎（兵种准入/进阶）        | PRE_BATTLE 阶段 3，要求兵种与携带者匹配              |
| `COMMAND`                                               | 2026 引擎                         | PRE_BATTLE 阶段 4                                    |
| `ACTIVE`（`preparation: REQUIRED` + `prepare_effects`） | 框架调度                          | 发动当回合结算第一段 → 进入准备 → 下次行动结算第二段 |
| `ACTIVE`                                                | **本框架** `ActiveSkillScheduler` | 单位行动内、普通攻击之前                             |
| 需要准备的 `ACTIVE`                                     | **本框架**                        | 首回合掷骰进入准备，下次行动必发                     |
| `ASSAULT` | **本框架** | 普通攻击命中后触发；目标缺省继承普攻实际目标，战法描述明确随机 / 指定目标时从其顶层 `target` 声明，`actions` 里不写目标的 `damage` / `state` 打本次突击目标（v4.67）；对敌军全体写顶层 `FIXED_ALL_ENEMIES`（v4.69） |

框架层的补充逻辑：

- 技穷/震慑等状态限制通过引擎的 `SkillOperationAdmissionCoordinator` 裁决；
- 重复施加不可叠加状态（如缴械）时按引擎 `refresh` 语义延长持续时间；
- 战斗进入终局排空阶段后不再产生新的伤害实例。

## 输出

- **战报**：阶段、行动顺序、战法发动/未发动/准备、普攻与伤害、状态获得/刷新/到期、
  属性变化量与前后值、警戒/抵御层数消耗、伪报/破坏导致的属性失效、
  治疗、行动被阻止、阵亡、回合与最终结果。
- **统计**：每支队伍与每名武将的造成伤害 / 承受伤害 / 治疗 / 剩余兵力 / 阵亡回合，
  以及每个战法的施放次数、发动次数、伤害与治疗。

## 可复现性

相同配置 + 相同 `seed` → 完全一致的战报与结果。批量模拟时第 i 场使用 `seed + i`。

## 测试

```powershell
cd "d:\san simulator\battle_arena"
python -m unittest discover -s tests -v
```

1393 个用例覆盖：配置校验、TROOP/FORMATION 自定义与准入、自定义战法装配、AI 导入、
伤害公式（兵力伤害/保底/增减伤池/器械克制）、伤兵与治疗公式、状态行动次数计时与驱散规则、
特殊状态（捕获/破坏/伪报/威慑）的净化契约、目标扩展（全体独立判定/属性/兵力/适性）、
属性影响、准备战法、突击追击、同种子一致性、伤害统计守恒、批量胜率、网页 API 与 CLI、
通用特殊状态框架（special_states 数据段：伤害/属性/破阵/免疫/治疗转移/控制原语）与
免疫/治疗转移/按伤害量治疗/行动序（先攻-遇袭）等支撑能力、
奸雄状态（副将造成伤害按 ceil(实际扣兵 × rate) 治疗状态施加者）、
最终减伤有序结算 / 警戒并入与看破穿透 / 伤害分担排位 / 象兵延后结算与蛮族标签、
将门虎女 / 以寡敌众 / 锦帆军完整实现（round_step 周期条件、触发器顶层未知字段报错、会心触发概率 effect_chance）、
原生写法能力边界（v4.78：`apply_states` / `effects` / `prepare_effects` / `damages` / `recovery` 写了动作专属键解析期报错、
状态与治疗条目未知键报错）、战前触发器速度顺序、锦囊妙计主将治疗取来源智力、
虎嗔行动开始结算的三处崩溃回归（击杀持有者 / 施加者已阵亡 / 层数伤害判负后继续结算）。

## 回合阶段详解

一个回合内各判定点的完整顺序（战前准备 → 回合准备/开始 → 行动 → 行动结束 → 回合结束）见
[`docs/ROUND_PHASES.md`](docs/ROUND_PHASES.md)。

## 已知边界

- 2026 引擎的装备、军书等高级机制未在 JSON 配置中开放（`UnitRuntime` 支持，但本框架暂未映射）；星级/进阶已通过 `general_config.json` 映射到 `UnitRuntime`。
- 连续伤害的生命周期窗口采用"从准备回合起的持续回合数"近似，用于可玩性验证；引擎对其有更细的 Research 合同。
- 本框架不修改内置 `sgs_v2` 任何源码，仅通过其公开导出与 `BattleSystems` 组合根扩展主动战法调度。内置副本的来源与同步方式见 [`VENDORED_ENGINE_NOTICE.md`](VENDORED_ENGINE_NOTICE.md)。

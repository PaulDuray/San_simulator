# battle_arena - 三国志战略版通用对战框架

**本项目基于[GitHub - lxy2005051020-commits/sgs-v2-battle-system: 三国志战略版战斗模拟器 V2：阶段 2 基础 BattleSystem · GitHub](https://github.com/lxy2005051020-commits/sgs-v2-battle-system)，对原项目的引擎进行修改并外加框架，相对完善的实现了对三战战斗的模拟。**

**注意：本项目纯ai生成，无人工代码。如果有看不懂得，请问ai，因为我也看不懂。**

只写"武将 + 战法"的 JSON，一条命令得到完整战报与胜负统计。

- **内置引擎**：`sgs_v2/` 与 `data/normal_attack/` 已随 `battle_arena` 一起提供；复制整个 `battle_arena` 目录即可独立运行。Python 解释器/`.venv` 除外，`start.bat` 可重建。内置引擎以上游原样为基础，日常扩展只走 `battle_arena` 框架层；另有若干批本地补丁（战前触发器排序、状态重施、行动开始事件顺序等），逐批登记在 `Guide/引擎说明/VENDORED_ENGINE_NOTICE.md`。
- **零第三方依赖**：配置与运行只用 Python 标准库。

## 快速开始

> **独立运行**：本目录已经内置 `sgs_v2/` 引擎源码和 `data/normal_attack/` 查表文件，不需要再准备外部 2026 引擎仓库。只要保持目录结构完整，在装有 Python 3.10+ 的环境中复制 `battle_arena` 到其他位置也能运行（`.venv` 可由 `start.bat` 重建）。

先确认 `python` 可用（PowerShell 里如果是 Windows 应用商店别名，命令会**没有任何输出**、退出码 `9009`）：

```powershell
python --version
Get-Command python     # 若指向 WindowsApps\python.exe，改用 py -3
```

```powershell
cd "F:\game\san simulator\battle_arena"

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

## 手机 APK（三战模拟器）

APK 只做壳（Chaquopy Python 3.14 + WebView，Android 7.0+ / arm64）：引擎、框架、数据、
前端全部在 APP 私有目录。**日常业务代码无需重打包**——PC 上 commit + push 后，手机
「设置 → 在线更新」即可拉取（或导入 zip 包）；PC 网页端设置页也支持 GitHub 在线更新。
本地加点/进阶/典藏/自带选择/导入立绘有保护清单，更新时保留。需要重打包的场景包括
`MainActivity`、Manifest、`loader.py`、网络安全配置、Python 运行时或 ABI 变更，以及新增
第三方 Python 包；发布新 APK 还必须递增 `versionCode`。当前引擎与 web 层零第三方依赖。
构建环境只装 PC（约 750 MB 命令行方案），手机端零依赖。架构、构建与更新流程见
[`Guide/对战网页设计计划/APK_SHELL.md`](../Guide/对战网页设计计划/APK_SHELL.md)。

发布含共享队伍的版本前，先在 `battle_arena/` 运行
`.\.venv\Scripts\python.exe -X utf8 tools\sync_team_data.py`，把 GitHub 远端非同名队伍补入本机并保留本机同名版本，再提交、推送。手机下载更新时同样保留本机同名队伍，仅合入缺失名称；本机删除不会强制传播。

Actions 的 `latest` 标签和更新资产名保持固定；Release 标题使用当前/最近版本化提交的 `Vx.xx`，说明使用对应 push 的完整更新说明。只更新立绘、音乐、参考图片等纯素材时不递增版本号、不写新更新说明。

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
引擎层的 `.py` 以及前端 `web/` 的 js/css/html 修改时间，检测到代码更新就自动
重启服务（数据文件本就每次请求重读，不受影响）。重启瞬间进行中的请求会失败
一次，页面重试即可。**重启不会打开新页面（v5.17）**：`--open` 只在守护进程
第一次启动时生效；已打开的页面每 2 秒轻量轮询 `/api/health` 的
`server_started_epoch`，检测到进程重启后**原地静默刷新**（刷新当前页签，不
弹前台；布阵 / 兵种 / 种子经 sessionStorage 快照保留，战报结果不保留）——
普通启动与手机端本地服务 `daemon` 为 false，不轮询。
重启后新代码若有语法错误，服务子进程启动失败，此时守护进程**保持运行**并
提示「网页服务启动失败」——修好代码保存后自动重启，不需要手动重开；
服务正常运行后退出（如被外部结束）则守护进程按原退出码返回。
**在线更新与守护的握手（v5.19）**：网页端发起在线更新时，服务子进程在仓库根
写 `update_hold.flag`——守护看到它就**暂缓重启**（换码一落地 watched 文件即
变，立刻重启会打断本地数据回填）；更新成功后写 `update_restart.flag` 请求守护
**精确重启一次**（数据 / 配置类更新也生效）。更新成功后页面自动等待重启完成
（epoch 或 `version.json` 的 commit 变化）并原地刷新，toast 提示新版本号。
不开守护时（`-NoReload` 或 `python -m battle_arena web` 不带 `--reload`），
**后端代码改动必须手动重启网页服务**——旧进程遇到新代码写入数据里的新键，
会报出"未知字段"类看似配置错误的提示（接口会附带"请重启网页服务"的过期
提示，`/api/health` 也会返回 `code_stale` 字段）；在线更新在非守护模式下会
自己拉起继任进程再退出（自动重启仍生效；但 `start.bat -NoReload` 启动的
服务，继任进程会随启动窗口关闭而被结束——页面超时后提示重新运行 start.bat）。

虚拟环境固定创建在项目目录：

```text
battle_arena/
└── .venv/
```

本项目不依赖第三方包，所以创建虚拟环境不会下载额外依赖。

### 手动启动

如果已经通过 `start.bat` 创建了 `.venv`：

```powershell
cd "F:\game\san simulator\battle_arena"
.\.venv\Scripts\python.exe -m battle_arena web --open
# 或指定地址/端口：
.\.venv\Scripts\python.exe -m battle_arena web --host 127.0.0.1 --port 8000
```

也可以使用本机真实 Python（本机 `python` 若为应用商店别名，请改用 `py -3`）：

```powershell
py -3 -m battle_arena web --open
```

浏览器打开 `http://127.0.0.1:8000/` 后可以：

- 顶部对峙兵力条（A 队 | VS | B 队：按本队满编填充，满兵时整条亮到 VS；点击某一侧数值区域可下拉逐人调兵），其下 A / B 两队左右对峙、队内各 3 张武将卡横排（手机竖屏改为上下分布）；选择武将后自动带出自带战法与默认携带战法；
- 点击顶部「A 队 / B 队」标签可打开队伍操作：「一键上阵」列出 `data/team_data.json` 中已满 3 人的队伍并一次性替换对应阵容，「一键下阵」清空该队三槽；另一队和当前种子不变，旧战报随阵容变化失效；
- 「武将库 → 队伍配置」支持新建、命名、草稿续配、重命名和删除；三槽简卡只显示立绘、名称、兵种、兵力与自带/携带战法名。配置自动写入共享 `data/team_data.json`，应用时读取当前武将养成数据；
- 「战法库 → 战法拓印」（v5.18，「隐/显」按钮下方）：弹窗内 8 个拓印框，点空框进选择页（只能选武将自带战法，含多选一候选，按武将分组 + 搜索）；拓印生成可携带的「拓版」——id 加 `tuo_` 前缀、名字「拓·原名」、全部缩放系数 b +100（a、c 不变），独立存 `data/tuo_skills.json` + `data/tuo_skill_config.json`（快照语义：母本更新不自动同步）；已拓框最右侧「更换」按钮覆盖原槽位（旧条目移除），不提供删除；同母本不可重复拓印、满 8 拒绝新拓；拓版单独归「拓印」分组（空组不显示），可装进任意武将携带位；
- **库藏（v5.33）**：顶栏「战法库」之后新增「库藏」入口（竖屏抽屉同序），内含「装备库 / 装备铸造」两个子页。装备分凡品 / 精品 / 上品 / 珍品四档（灰 / 蓝 / 紫 / 金），带属性加成与特技（未实装的弱化显示并标「未实装」，不进战斗）；装备库支持品质 / 类型 / 名称排序、类型与品质筛选、名称搜索与容量上限（可容纳 N/300），每件装备行内可穿戴（选将弹窗，一将每类一件、一件一人，同类型自动顶替）、卸下、放入锻造位、丢弃（二次确认）。装备铸造四类型各一个锻造位：空位锻造必定成功，已有装备显示已锻造次数、本次失败概率（1% 起逐次翻倍、封顶 50%）与品质分布（凡品 64% · 精品 25% · 上品 10% · 珍品 1%），「放下」把装备放回库中，锻造失败装备损毁、锻造位清空；接口 `GET/POST /api/equipment`（forge / set-forge-slot / equip / unequip / discard 五 action）。穿戴装备的属性加成与已实装特技（`eq_` 前缀，引擎 `EQUIPMENT_1..8` 共 8 个装备槽、豁免伪报、不计携带上限、单将同时生效上限 `MAX_EQUIPMENT_SKILLS = 8`；威慑只封武将战法不封装备特技，持有者处于破坏状态时其全部装备特技暂被禁用、净化后自动恢复，装备来源的增益不可驱散）参与对战——v5.35 起装备六维加成不再改写面板，改为战前准备阶段「装备阶段」按状态施加（顺序在被动之后、缘分之前；装备白值不再被兵种适性 / 仙人 ×1.3 缩放；详情页显示的金色加成合计不变），`data/equipment_skills.json` 缺失时降级为空（静态属性不合计、引擎特技不收集），挂载进引擎的特技 id 只取 `equipment_skill_defs.json` 与 `equipment_skill_defs_batch2..11.json` 合并后实际存在的；换装 / 重锻后旧战报随指纹失效；装备实例存本地 `data/equipment_data.json`（不进 Git、更新整文件保留，保护清单见 `Guide/维护注意事项.md`）；
- **装备阶段与新战前顺序（v5.35）**：战前准备顺序改为 被动 → 装备特技 → 缘分 → 阵法 → 兵种 → 指挥。装备六维属性加成在装备阶段作为状态施加并出三句战报：先全体武将属性行「X 因为 装备名 的作用，武力 +10（240.0 → 250.0）」、再全体获得行「X 获得 装备名 的【特技】」、最后按战前顺序派发装备特技战前发动行「X 发动特技【特技】，效果1；效果2」（一次发动合并一行）；装备白值不再被兵种适性 / 仙人 ×1.3 缩放，被动阶段排序用白值速度（装备属性尚未施加）、其后各阶段取实时速度；战前施加的状态 duration N = 生效 N 回合（到期在持有者第 N+1 回合行动开始时结算）；「造成 / 受到伤害前」触发器施加的状态现在参与当次伤害（BEFORE_DAMAGE 派发前移到规则收集之前）；装备特技的免疫类效果拦不住被动阶段的战前控制（新顺序的必然结果）；破坏（equipment_disable）可封印装备属性状态、解除后恢复；
- **回复规则（v5.35，用户裁决）**：描述只写回复率、未写「受 X 影响」的回复不再取属性——`recovery` 动作的 `attribute` 可省略 / `null` / `"NONE"`（影响属性值 = 0），回复量 = CEIL(兵力回复 × 回复系数)；百战无怯 / 垒实迎击 / 操权御衡 / 梦·仁德载世第一段 / 妖气 / 佳人共 6 处定义同步；
- **五名新武将与玉玺（v5.35）**：马超（槊血纵横）/ 华佗（青囊，仙人）/ 夏侯渊（将行其疾）/ 貂蝉（闭月）/ 黄月英（工神）入库并实装自带战法；袁术挂自带「符命自立」——第 1 回合 50%（望族特技提升至 65%）/ 第 2 回合必得玉玺，会心与奇谋几率 +100% 起逐回合等差衰减到第 8 回合归 0，主将主动发动率 +25（准备战法 +35）同法衰减；政治与魅力的战法加成以前在战斗中不产生数值效果、现在生效（如灵机一动的魅力行）；
- 3 个战法槽：自带战法不可卸下（有多候选的武将可点开弹窗切换，仅本局生效，v4.74）；两个携带槽空槽点击直接选战法，已装备的点击弹出小菜单（战法详情 / 更换战法 / 卸下战法）；其他武将的自带战法不能装配到携带槽——兵种 / 阵法类除外（如藤甲兵可被任意武将携带）；同队不能有同名战法，兵种 / 阵法各只能带 1 个；
- 每名武将最大兵力 10000；卡内常显细滑杆，点击数值可直接输入，顶部兵力条实时同步；
- 队伍信息面板已移除（v4.94）：每队块顶部一行阵营文字（等待上阵 / 阵营·X / 同阵营·X ×N / 阵营混杂）；兵种在武将卡上选择、对全队生效；御值只在超过上限时作为未就绪原因提示；缘分不展示但仍参与战斗；
- 武将属性包含武力/统率/速度/智力四项战斗属性，以及魅力/政治两项内政属性；
- 点击武将库卡片打开武将详情 modal；详情只允许点击右上角“×”关闭，点击蒙版或按 Esc 不会退出；布局为左侧立绘列（立绘、阵营徽记、进阶星环）+ 右侧纵向页签「详情 / 装备 / 加点 / 列传」；
- 点击详情页立绘进入立绘页；姓名与进阶星环周围区域有透明覆盖层，点击不触发跳转，星环圆圈仍可逐级进阶；
- 立绘页按「原皮 / 典藏 / 皮肤」管理外观：点击「＋ 导入立绘」选择图片后先进入「裁切立绘预览」，预览区带棋盘格底（透明图片一眼可辨），虚线框标出网页端实际展示的 4:3（高:宽）区域（可拖动调整，框外部分导入时裁掉），点「确认导入」上传（另可「重新选择」「取消」）；内容完全透明的图片会被拒绝并提示；每个外观右上角「×」移除该外观（移除原皮会同步清空武将 `image` 字段）；点击外观卡片展开大图，按 Esc 或「×」收起；非当前外观的展示框下有「切换」按钮（当前外观显示「当前」标记），点击即把武将立绘切换为该外观：切换为典藏会自动点亮「典」；典藏/动态任一激活后不能切换回原皮（典藏与其他皮肤仍可切换）；
- 详情页立绘右上角有「典」「动」两个圆形按钮，激活后显示金色：按下「典」激活典藏皮肤参数并把立绘切为典藏（无典藏立绘且动态未点亮时切原皮），按下「动」只激活动态皮肤参数、不改变立绘；两者各获得 10 点自由属性点（与一次进阶相同），均为单向开关、点亮后不可再次点击取消；参数保存在 `data/general_data.json`（v4.98 本地对战状态；`collection_skin` / `dynamic_skin`）并随对战配置传入模拟，作为战法加成数组中 `COLLECTION` / `DYNAMIC` 来源条目的判定依据（见 `docs/CUSTOM_SKILLS.md`）；战法未配置相应来源条目时无数值效果；
- 详情页签显示等级（附进度条）、兵力条、选用兵种、兵种适性、六项属性与每级成长、自带/默认携带战法；星级圆圈点击下一个逐级进阶，进阶数不能超过星级，每进阶 1 次获得 10 点自由属性点；
- 武将等级为 10 的整数倍（10/20/30/40/50）时获得 10 点自由属性点，1 级不发放；
- 等级与进阶只能增加，不能通过输入或点击降低；「洗点」（重置）会把等级恢复为 1、进阶归零、清空全部已分配自由点，并熄灭典藏/动态皮肤参数、把立绘切回原皮（无原皮文件时保持当前立绘）；
- 加点页签为暂存式分配：`＋`/`−` 调整（长按 `＋` 连续分配），属性显示「当前值 → 预览值 (+N)」，剩余点数实时扣减，点「保存」后一次性写回 `data/general_data.json`（v4.98 本地对战状态）；
- 装备页签（v5.33 实装）：武器/防具/坐骑/宝物四槽（点槽位打开「选装备」弹窗——列出库中该类型全部装备，当前穿戴的排最前标「当前穿戴」，可顶替其他武将的装备），下方「持有装备」为混合列表（该武将穿戴中的在前带「卸下」，库中无人穿戴的在后带「穿戴」，按类型再品质从高到低、最多 24 件，超出提示点击上方装备槽）；详情「详情」页与武将库卡片的属性数值对装备带来的部分用金色标注（布阵页武将卡不显示六维、无此标注）；列传页签显示武将描述文本；
- 武将详情支持编辑六项基础属性、成长、兵种适性和阵营，并按所在分组写回 `data/generals.json`（三战）或 `data/test_generals.json`（测试）；等级、进阶、兵种与自由点写回 `data/general_data.json`（v4.98 本地对战状态）；
- 武将自带战法可点击查看详情；战法库条目未展开时显示作用/伤害/目标/控制等标签，展开后查看完整中文介绍与使用条件；
- 右上角“武将库”“战法库”“AI导入”进入对应页面；
- 武将库 / 战法库 / 选择弹窗按「三战 / 自定义 / 拓印 / 测试」分组展示（拓印组只在有拓版时出现，v5.18），分组标题可三角折叠（状态存浏览器 `localStorage`，v4.64）；武将库「隐/显」「兵种宝物」「队伍配置」与战法库「隐/显」「战法拓印」为象牙白纸质按钮，手机竖屏单行横排，其他布局保持竖排；**战法拓印弹窗（v5.22 改版）**：动态槽位（已拓框 + 底部一个空框，初始仅一个空框）、正文可滚动且操作后视图停在目标框、点已拓框看拓版详情；**武将不能携带自己自带战法的拓版**（选技置灰「自己的拓印战法不可携带」+ 服务端拒绝；拓印两文件纯本地：不进 git、不进更新包、换码保留本地版）；
- 横屏顶栏导航使用等宽深色金属按钮、居中文字与当前页亮金描边；品牌「三国演武场」旁的音符菜单提供「播放 / 暂停」，按文件名顺序循环播放 `data/music/` 内全部音乐，暂停后保留曲目和位置；暂停为无外框灰白音符，播放为亮橘音符 + 较暗白框线与轻微发散光，均不填充背景；
- 设置页分为「版本 / 音乐」选项卡：横屏左侧竖排模块标题，手机竖屏固定于视口底部并读取 `sbBottom` 留出系统导航栏空间，内容可独立滚动；当前版本、在线更新和本地更新归入版本模块。音乐模块显示实际存储目录，并提供「打开 / 导入 / 导出」，PC 与 App 均支持文件操作；
- **打开时自动检查更新（v5.19）**：手机端与网页端页面打开后自动查 GitHub（同浏览器 10 分钟节流；断网 / 超限静默），本地落后时弹「版本更新」弹窗（正文含远端 `Vx.xx` 与一行更新说明小字）；「现在更新」→ 弹窗内容换成进度条 → 更新完成自动重启（守护模式由 restart flag 精确重启；非守护自拉继任进程；手机端走 `restartApp` 桥，旧 APK 回退提示手动重启）→ 页面原地刷新 + toast「已更新到 Vx.xx」；失败显示原因；「下次再说」本次打开不再提示。设置页「当前版本」显示版本号 + 上次更新时间，下方小字「当前版本更新说明：…」；开发树（含 `.git` 的工作区）不弹窗（用 git 同步）；手机端在线更新由前台服务后台执行（切应用 / 熄屏不中断，通知栏显示进度；后台完成发「更新完成，点击重启应用」通知）；**下载加速（v5.20）**——Release 资产按 manifest 总大小分 6 块并行下载（镜像 + 直连实测聚合约 15 倍于原单流，均值 ~510KB/s），块内断点续传 + 自动重试（镜像轮换带 worker 错开、直连永远兜底），manifest 始终直连取、zip 下载后过大小 + SHA-256 双校验（镜像损坏/篡改不进换码）；codeload 回退单流重试；镜像 `DOWNLOAD_MIRRORS` 默认启用 2026-12-20 实测可用的 xsadwsd.kdns.fr 与 github.ednovas.xyz（个人域名，失效自动落直连）；**测速择优（v5.21）**——下载前对 [Gitee 标签归档（`u-<短SHA>` 不可变标签，git 双推同步，实测 ~10MB/s）+ 镜像 + 直连] 并行探测 128KB，快者优先（探测须过 zip 魔数校验，拦截页不算源；Gitee 赢则单流、失败自动落 GitHub 通道），版本检查与 manifest 恒走 GitHub；下载 UA 统一 `curl/*`（Gitee 归档入口按 UA 白名单放行签名 CDN，Python-urllib/自定义 UA 会被重定向到登录墙 HTML）；**下载源标注（v5.22）**——进度文字/通知显示「正在从Gitee/GitHub下载更新：N%」（设置页与弹窗共用 `updateDownloadCaption`；手机端需 versionCode 5），设置页另有「测试 Gitee 连通性」按钮（api/v5 + tags 归档页，405 自动换方法）、主按钮名「检查并更新」；
- 全模式页面容器：`.view` 与顶栏同宽并居中，顶部留白 20px（小屏 16px），内容不贴视口边界或顶栏；两库标题与“隐/显”尺寸、坐标一致，桌面首行统一 108px，移动端武将库三按钮三等分、战法库双按钮两等分，切换页面不跳动；
- 立绘与音乐可入 Git 并随更新包下载；本地独有文件保留，同名以仓库为准。Actions 在 main push 后生成真实 `update.zip` 与含字节数/SHA-256/commit 的 Release manifest，匹配时显示真实下载百分比，未就绪自动回退 codeload；
- AI导入页支持输入武将/战法文字设计稿，AI按教程生成 JSON，预览确认后写入三战或测试分类；
- 武将支持可选参数“仙人”（`immortal`）：进入战斗后全属性 +30%（战前按兵种适性调整属性之后生效）；不写默认为否，兼容旧武将；
- 武将支持可选标签“蛮族”（`barbarian`）：不做属性加成，供“蛮族统领”类战法判定（象兵：携带者本人为蛮族时，部队每多 1 名蛮族武将结算伤害额外降低 10%）；不写默认为否；
- 武将支持可选标签“黄巾军”（`yellow_turban`，v5.35）：不做属性加成，供“道纲”类按标签判定的战法与特技判定（张角已标注）；标签同样显示在详情列传页签「生平」标题右侧；
- “仙人”“蛮族”标签显示在武将详情列传页签「生平」标题右侧的白色纸质感小标签（悬停显示说明）；战法发动概率列读 `activation_chance` 显示（非主动/突击类型缺省 100%）；
- 最终减伤有序结算（2026-11-24）：目标侧最终受到伤害增加/降低按来源类型 被动 → 阵法 → 兵种 → 指挥 → 主动/突击（同类型按施加先后）逐条相乘；警戒、伤害分担、伤害延后都是序列里的条目，警戒走到自己排位时伤害 ≥ max(100, 最大兵力 6%) 才生效并扣 1 层，且被看破穿透；
- 象兵（`xiang_bing`，兵种战法）：将受到伤害的 50% 延后于 3 回合内逐步结算（结算伤害降低 20%），自身灼烧时获得 50% 群攻及混乱；延后部分走非伤害扣兵（不吃增减伤、不触发“受到伤害时”类效果），战报单独成行；攻城值 / 行军速度不建模；
- 持续伤害支持“预备”形态（如「水攻（预备）」）：战前施加，到指定回合目标行动开始时转换为正式状态并继承施加时冻结的伤害参数；被移除则不转换；
- **对战次数框（v5.32）**：随机种子框下方新增「对战次数」框，可直接输入任意正整数（留空按 1、键入即保存，仅保留 10000 的防误输入上限；0、小数、负数、超过 10000 开战时 toast「对战次数必须是 1–10000 的整数。」），输入框右侧下拉箭头展开快捷项 10 / 20 / 50 / 100（点空白处收起、下方空间不足时向上展开），值随守护模式刷新快照恢复；种子框下原状态提示行已删除，未就绪原因看对战按钮副标题；
- **多次对战与战报弹窗（v5.32）**：对战次数 >1 时前端循环发 N 次 `/api/battle` 单场请求（第 i 场种子 = 基础种子 + i，与 CLI `simulate_batch` 口径一致），进行中按钮显示「推演中 i/N」，任一场失败则整体失败。结果弹窗为居中的「战报」标题 + 右侧横向胶囊切换：单场两态「统计 / 详情」（默认详情），多次对战三态「平均统计 / 终局统计 / 终局详情」（默认平均统计，终局详情 = 最后一场战报正文；点当前一半或胶囊留白处轮换视图，「战报」按钮重开时保持上次视图）。统计表表头「武将 / 普攻杀敌 / 战法杀敌 / 救援 / 损失 / 伤兵」，每行一名武将（头像 + 名字），A 队在上、B 队在下、各队内按上阵顺序，左侧竖排色条侧栏；多次对战时表上方显示「共 N 场：A 队胜 x、B 队胜 y、平局 z」，平均统计 = N 场各项总和 ÷ N 四舍五入，单场不显示胜负信息。详情视图右侧同列提供「分页 / 连续」「详 / 简」及「▲ / 当前回合 / ▼」，正文和工具列独立滚动，矮屏按钮也能完整露出。旧版统计摘要、胜负/种子标题、两队统计卡与“返回布阵”不再展示；仅右上角 × 关闭（蒙版和 Esc 不退出），布阵页保留战后数据（卡片战法框数字为最后一场），中间列「战报」按钮可重开，阵容或兵力一变即失效（累计统计一并失效）。
- 新手教程共 27 步：第 10 步引导 A/B 队一键上阵与下阵，队伍配置说明位于关闭武将详情之后；气泡内部非按钮区域可拖拽，按「步骤 ID × 横竖屏」分别记忆位置到本机 `localStorage`（`arena_tutorial_bubble_positions`，不入 Git），跳过/完成会清理高亮阴影、监听器和教程弹窗；
- 队伍简卡立绘右上角红色 × 可下阵；选中同队已有武将时与当前槽交换位置，不复制同名武将，同名不同 UID 仍禁止；配置列表在当前会话中保存并恢复 `scrollTop`，新建、换将、兵种、兵力、战法、命名、删除及保存重绘均不跳顶，彻底关闭后重新打开回到顶部；
- 武将详情删除等级装饰条，在原位置提供紧凑兵力滑杆与数值输入（1–10000，拖动实时同步、松手保存，Enter/失焦提交）；只修改武将默认兵力，不覆盖当前布阵或已保存队伍。选用兵种移至“兵种适性”标题右侧，以黑色内凹竖线分隔，编辑/重置按钮保留；
- 立绘删除前弹「确认删除（立绘名称）吗？」确认框，取消或 Esc 不删除、不展开大图，只有确认后才调用删除 API；顶栏「演」圆章仅视觉左移 4px，不改变顶栏或内容容器边界；
- 手机竖屏加点页压缩属性值区、行高与按钮间距，加点按钮、剩余点数与「洗点 / 保存」恢复右端对齐，中间空白随屏幕与数值宽度弹性收缩；390px 常见宽度下六项属性与 footer 可完整显示，单击、长按、保存中及成功/失败后保持 `.detail-tab-panel` 的双轴滚动位置，关闭详情或离开页签才清零。武将库/战法库搜索支持中文 IME composition，组合中不整页重绘，结束后统一过滤并恢复焦点/光标；picker、AI、队名、皮肤名等输入不替换输入节点；
- 战法库竖屏「隐/显」与「战法拓印」两个按钮同行等宽，武将库三按钮及横屏布局不变；
- 设置页将 GitHub/Gitee 连通性合并为一次并行测试，两行分别显示，每行两个端点各占一半；每次「检查并更新」弹渠道选择并记住上次选择。手动 GitHub 仅走 Release/codeload 与 GitHub 镜像，手动 Gitee 的版本检查、祖先说明和 `u-<短SHA>` 标签下载完全独立、零 GitHub 请求；失败不自动换渠道，可重新选择。本机 `data/update_channel.json` 仅保存渠道且更新保护、不入 Git；自动流程无记录时保留旧测速择优，Android 后台下载与重启接口不变；
- 音乐设置新增本机“播放列表”：六列表格、唯一置顶（原置顶退居第二）、删除二次确认、循环/随机/单曲循环、详情标题与简介内联编辑、应用内单/多选选歌、重复歌曲提示及勾选删歌，所有删除均不删除音乐文件。新建弹窗只有点击“创建”才落盘，取消无副作用；同列表续播、切换列表从头开始，随机模式整轮不重复。列表存 `data/playlists.json`（gitignore + 更新整文件保护），歌曲名取文件名、时长懒加载，歌手/专辑缺失显示“—”；
- **装备铸造舞台与装备库细节优化（v5.36–v5.37）**：装备铸造页升级为三国志国风厚涂单面石墙舞台（`web/forge_stage_bg.jpg` + `web/forge_hammer.png` + `web/forge_art.js` / `forge_audio.js` / `forge_fx.js` + `web/sfx/*.mp3`）：左墙陈列汉剑、玄铁鎏金兽面盔甲与绿缨长枪，右墙悬挂传统锻造工具，居中为熄火/炽燃汉风砖石拱炉与前景铁砧；支持轻量化 FBM 炉火与预烘焙动态火光、天降扇形圣光束（稳态整帧缓存）、17 套按装备名自动匹配的极简象牙白剪影图标（新增装备免改动画，完整关键词映射表见 `WEB_UI_PLAN.md`）、五档光荣风发光毛笔书法彩蛋词条（`匠神赐福 / 神兵降世 / 珍品铸成 / 特技觉醒 / 品质提升`）、真实打铁/碎裂采样混音音效、点击铁砧图标直接取走入库、贴底紧凑操作区及结果提示自动消失规则（取走成功装备立即隐藏、失败提示切页隐藏）；装备库行尾「放入锻造位」「丢弃」操作按钮固定对齐每行最右侧；
- **进阶与回复加成补全 + 动作内阵亡即停（v5.38）**：典藏 / 动态皮肤各按 +1 次计入**有效进阶数**（进阶数 + 典藏 +1 + 动态 +1，上限 7），接入进阶增伤 / 进阶减伤 / 治疗加成；所有按回复率计算的回复（含「百战无怯」等直接回复动作——`recovery` 动作、急救 / 休整、受击后支援、奇偶回合团队支援、锦囊主将治疗、回元）都乘进阶系数 (1 + 0.02n)；固定数值回复与按伤害比例回复（倒戈 / 攻心等）不变，战法里声明的 `ADVANCEMENT` 来源加成仍只读进阶数本身；删除示例队变体「马超」（测试库武将 44 → 43）；执行者在某个动作内部阵亡（或战斗已终局）后，该动作剩余目标不再结算、不抛异常（修复「梦桃园」关羽【梦·威震华夏】群攻中途被反击致死抛 `InvalidDamageParticipantError` 的崩溃）——进阶 0 且无典藏 / 动态的对局逐字节不变；
- **新武将刘秀 / ST曹彰与武器种类框架（v5.39）**：新增武将刘秀（汉，统御 7，骑S 盾A 弓A 枪S 器械A，自带指挥战法【大陨石术】，归「自定义」组）与 ST曹彰（魏，统御 6，骑S 盾B 弓S 枪A 器械C，自带主动战法【五兵之烈】，归「自定义」组），两人典藏 / 动态未开放、默认兵种骑兵、立绘占位；主库武将 78 → 80（三战 66 → 67、自定义 12 → 13）、战法 135 → 137（三战 117 → 118、自定义 18 → 19）（2026-12-29 用户裁决：刘秀 / 大陨石术为自定义，改归自定义组；现为三战 66 将 / 117 战法 + 自定义 14 将 / 20 战法）、`special_states` 12 → 13（新增空效果标记状态【陨星】，照玉玺写法）、`skill_config.json` 169 → 171；本轮并补交 v5.35 漏交的五条武将元数据（马超 / 华佗 / 夏侯渊 / 貂蝉 / 黄月英）。框架新能力：装备目录 `equipment_catalog.json` 顶层新增 `weapon_kinds` 五类归类表（剑 / 刀 / 长兵 / 弓 / 其余，40 个武器名与 `names.weapon` 四档不重不漏，守门测试 `tests/test_weapon_kind.py`）；装备条目（`equipment_loadout`）的武器条目可选 `weapon_kind` 键——网页端对战按当前数据目录的装备目录自动带（目录缺失 / 损坏降级为不带键），手写配置可直接填；每名武将最多一条带它（多了报错），取值大小写不敏感、非法值中文报错；构建期登记 `context.metadata["arena_general_weapon_kinds"]`，查询函数 `unit_weapon_kind(context, unit_id)` 未装备返回 `"none"`；分支条件新增 `owner_weapon_kind`（字符串或非空字符串数组，任一匹配即真，可用 `"none"` 匹配未装备，主体 = 携带者本人、与 `owner_gender` 同主体；只有分支条件、没有触发器条件）；虚弱（`weakness`）状态动作新增 `block_probability`（0–1，缺省 1.0 = 恒归零 = 旧行为；持有者每次造成伤害时逐次掷骰按概率归零，归零范围与旧版一致——普攻、战法伤害、持续伤害跳伤、立即结算，无来源伤害不经过；多个虚弱实例取第一个有效实例的概率；此前只有缴械支持该键，引擎补丁已登记 VENDORED）；`settle_dot` 新增 `cap_to_battle_end`（缺省 false = 按实例剩余跳数全额结算的旧口径；true 时结算跳数按「目标从当前时点到战斗结束还会行动的次数」封顶 = min(实例剩余跳数, (目标本回合行动开始窗口未消耗 ? 1 : 0) + max(0, max_rounds − max(current_round, 1)))，战报「剩余 N 回合」用封顶值，封顶到 0 跳不出伤害不出说明行，`end_state` 语义不变）；分支键 `continue_after_chance_fail`（布尔，缺省 false = 条件已匹配但概率判定失败即结束本目标的分支尝试（旧版行为）；true = 继续尝试后面的分支；写了 true 必须同时带 `chance`，否则解析报错）——五兵之烈「弓 60% 几率目标数 +1、不中走其余武器兜底」即用该写法；
- **AI 导入改版（v5.39）**：提示词改为单一事实源 = 战法制作 skill 文件（任务说明与输出协议 + `references/rules.md` / `cheatsheet.md` 全文 + 按关键词命中的指南章节 + 运行时清单〔事件 / 动作 / 目标 / 状态名 / 顶层键，取自框架源码〕+ 测试模板全文 + 库摘要），章节预算 15,000 字符、提示词总上限 72,000 字符（终值实测 61,263 / 70,037 / 70,886 字符——无命中 / 单效果 / 关键词密集，上限 72,000）；新数据 `references/routing.json`（35 条「关键词 → 指南章节」路由，锚点守门测试保证可定位）；skill 目录缺失时降级为内置最小规则摘要并在提案上标注。解析失败自动重试最多 2 次（重试时把 AI 原文放回对话并要求只输出 JSON），仍失败才报错并附 AI 原文开头 500 字；网络错误不重试。提案协议新增可选 `breakdown`（拆解表：原文 / 时机 / 目标 / 数值依据 / 存疑）与 `test_file`（`{filename, content}`），要求 AI 先给拆解表再给数据再给测试文件，战法提案必须带 `test_file`。写入前强制校验（顶层未知键、单条战法解析、`skill_config` 条目〔介绍非空、标签八键〕、写入主库的自创战法归 `custom` 组〔缺省自动补〕），不通过不能写入。新端点：`POST /api/ai/smoke {proposal_id, seeds?}`（默认 20 个种子、上限 200，全部内联阵容——携带者与两名队友对三名木桩，不读写任何数据文件）与 `POST /api/ai/test-run {proposal_id}`（AI 生成的测试写进系统临时目录的数据副本、子进程实跑、60 秒超时、跑完清理；主进程不加载 AI 生成的代码）。写入门禁 = 校验通过 + 冒烟通过 + 测试实跑通过才允许「确认写入」；通过后测试文件落到 `battle_arena/tests/`（文件名白名单 `test_[a-z0-9_]{1,60}.py`，同名已存在则拒绝）；被拒的提案保留，可补跑后再试。前端提案卡新增拆解表、「写入前校验」结果、「冒烟统计」与运行 / 重跑按钮、「测试文件」与运行 / 重跑按钮及运行输出末尾，按钮旁写明不能写入的原因。提示词末尾附「标签取值词表」（运行时从库内汇总、按出现次数排序），要求 tags 的值只能用词表里的词、确需新词也必须是中文词；写入前校验新增一条——tags 任一取值不含中文字符即判为问题、不允许写入（起因：真实 AI 实测把标签写成 `damage` / `WEAPON` 这类英文枚举）。提示词另附测试实跑环境说明（副本的 `data/skills.json`〔测试库 `data/test_skills.json`〕的 `skill_library` 下已有提案条目、`data/skill_config.json` 已有它的 config；副本里没有 `general_data.json`、`equipment_data.json`、`tuo_*.json` 等本机文件）；`/api/ai/chat` 单次请求超时 90 → 240 秒（复杂战法单次 50–66 秒；最终代码上真实 AI 复测两条需求均一次通过：简单主动战法输入 34,210 / 输出 11,217 token、测试 4 用例；复杂被动战法（含条件分支）输入 34,693 / 输出 15,517 token、测试 6 用例；连通性测试与 OCR 仍 90 秒）；测试未通过块内新增提示「可以把上方的失败输出贴到对话框里，让 AI 按报错修正测试文件后重新生成提案。」；运行时清单含分支条件键（`skill_pipeline.branch_condition_keys()` 从 `config.py` 源码提取 `_BRANCH_CONDITION_KEYS` 字面量——源码提取、不是 import，取不到时清单为空、提示词降级为「拿不准就 clarify」，守门测试在 `tests/test_ai_pipeline.py`）；第四次返工定稿再补：①提示词末尾附三段最小完整示例——主动单体兵刃伤害（顶层简写伤害 + 简写状态）/ 被动战法（触发器 + 概率 + 伤害与状态）/ 条件分支（conditional + has_state + overrides，回退分支显式写 `{}`），三段都实跑过 `parse_config`，示例不带具体缩放基准值、避免 AI 照搬数值；②输出协议里 skill 示例带 id，并写明 id 必须写在 skill 对象里、test_file 的 SKILL_ID 与之一致（起因：真实 AI 漏 id 导致校验与冒烟不过），校验问题文案改成可操作的（如「提案缺少 test_file（AI 生成的测试文件）：让 AI 按测试模板补上后再导入」）、校验未通过块加出路提示；③数据校验不通过时自动把问题发回 AI 修正一次——仅一次、只对 create + skill 提案的数据校验（不对冒烟 / 测试失败做），修正轮结果无论是否通过都返回，返回里带 `auto_fix = {attempted, before, after}` 两份问题清单（解析失败的重试仍是最多 2 次，两件事分开）；④前端提案卡被门禁卡住（校验 / 冒烟 / 测试未通过、「确认写入」禁用）时允许直接发新消息让 AI 修正，旧提案自动丢弃并出系统提示「已丢弃未通过的提案，将按新要求重新生成。」，只有「确认写入」可用时才拦「请先确认或取消当前导入提案。」。武将提案沿用既有校验路径，不要求冒烟 / 测试；OCR、提案 15 分钟内存存储未变；

数据来自 [`data/`](data/README.md)（**三战** 80 武将 / 137 战法，其中 14 名武将 / 20 个战法归「自定义」组 +
**测试** 39 武将 / 34 战法，2 缘分；装备系统另有 `equipment_catalog.json` 113 件具名装备、
`equipment_skills.json` 107 条特技元数据（实装 106，只剩「好学」）与 `equipment_skill_defs.json` + `equipment_skill_defs_batch2..11.json` 共 106 条特技引擎定义（v5.33 首批、v5.34 扩充、v5.35 补齐 45 条），
装备实例存本地 `equipment_data.json`（不进 Git、更新保留））；`data/` 是正式数据源，
样例只保存队伍与引用 ID。网页端仅使用 Python 标准库，不引入第三方依赖。
武将库与战法库按「三战 / 自定义 / 测试」三个分组展示（自定义 = 主库内 `library_group: "custom"` 的 14 名武将 / 20 个战法，v4.64 起；v5.10 前缀规则：三战普通无前缀 / sp_（SP）/ tuo_（拓），率土 st_（武将中文名带 ST、战法不带）/ xp_（率土 XP），自制 ex_）。`samples/` 中的对局只保存队伍与 ID 引用，CLI 的 `load_config` 会自动合并主库 / 测试库。
旧内置 14 个兵种战法 / 9 个阵法已物理删除；现在 `TROOP` / `FORMATION`
与其它自定义战法一样写在 `skill_library` 或武将 `skills` 中。
设计说明见 [`Guide/对战网页设计计划/WEB_UI_PLAN.md`](../Guide/对战网页设计计划/WEB_UI_PLAN.md)（2026-12-13 已按代码实际核对更新）。

## 从零自定义武将 / 战法（5 分钟）

**第 1 步：复制起步模板**

```powershell
cd "F:\game\san simulator\battle_arena"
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
| `transition_states（旧写法 own_states / remove_states）已于 v4.81 随统一执行路径退役` | 状态转换旧键已删除：按回合数转正写状态条目的 `prepared: true` + `convert_round`；特殊状态转化用 `special_states` 的 `convert_to` / `convert_round` |
| `必须提供 continuous_damage_coefficient`                        | 灼烧/水攻/中毒/溃逃/沙暴/叛逃必须给跳伤系数                                                                 |
| `必须提供 rate`                                                 | 8 个伤害增减伤状态 + 2 个发动率状态必须给幅度；普通方向必须非负，四个最终方向允许负参数                     |
| `rate 必须是 >= 0`                                              | 方向由 `state_id` 决定（`*_up` / `*_down`），不要用负数                                                     |
| `状态条目不再读取旧通道 scaling / output_scaling` | 状态条目的幅度缩放写 `rate_scaling`，施加 / 生效概率写 `chance_scaling` / `effect_chance_scaling`；战法顶层 `scaling` 只作用于伤害条目 |
| `effect_chance 必须在 [0, 1] 内`                                | 触发时生效概率越界                                                                                          |
| `…需要 DistributionStateParams(ratio) 形式的参数，当前 JSON 配置暂不支持该状态` | 只有分摊 `damage_split` 未开放；群攻 / 铁索连环 / 援护 / 分担可直接配置 |
| `施加 fear 时…` 等解析报错 | 报错带 JSON 路径（`$.teams[...]`）；v4.97 起 `heal_by_damage` / `settle_dot` 带 `target_count` 不再崩溃（支持整数或区间） |
| 命令**没有任何输出**，`$LASTEXITCODE` 是 `9009`                 | PowerShell 的 `python` 是 Windows 应用商店别名：改用 `py -3` 或 `Get-Command python` 找到真实路径后直接运行 |
| `应为 JSON 对象，实际为 list`                                   | 该字段要写对象却写成了数组；`prepare_effects` 现支持数组简写，其余字段请写成对象                            |
| `治疗率已改名 heal_coefficient` | 急救 / 休整的回复系数键是 `heal_coefficient`，写 `rate` 报错 |
| `施加 fear 时必须提供 effect_chance` | 恐惧（`fear`）必须写生效概率，例如 `"effect_chance": 1.0` |
| `…的 uses 消费点未实装` | `uses` 只对增减伤八向 / 最终四向 / 会心 / 奇谋与抵御 / 警戒有效，其它状态删除该键 |
| `effects 不能与 damage / apply_states / recovery 同时使用` | `effects` 与旧式三字段二选一（可与顶层 `dispel` / `cleanse` 并存） |

固定 `--seed` 可复现；报错信息会带 JSON 路径（例如 `$.teams[0].generals[0].apply_states[1].state_id`），
按路径定位即可。

**接下来读**

- 武将自定义（以三战 SP马超为示例，含 `generals.json` + `general_config.json`/`general_data.json`）：[`docs/CUSTOM_GENERALS.md`](docs/CUSTOM_GENERALS.md)
- 战法自定义（全部参数、八种类型、混合目标与触发器）：[`docs/CUSTOM_SKILLS.md`](docs/CUSTOM_SKILLS.md)
- 一回合内的精确判定顺序：[`docs/ROUND_PHASES.md`](docs/ROUND_PHASES.md)
- 更多示例：`samples/two_phase_skill.json`（两段式准备）、`samples/mixed_targets.json`（混合目标）、
  `samples/activation_states.json`（发动率状态 + 状态概率）、`samples/nested_probability.json`（施加概率 + 生效概率）、
  `samples/custom_team_library.json`（完整战法库/武将库）、`samples/wushuangqi.json`（自定义武将 + 4 个战法 vs 测试队）；
  12 个样例 2026-12-13 逐个实跑通过。

## 目录结构

```text
battle_arena/
├── start.bat                 # Windows 一键启动
├── .venv/                    # 项目虚拟环境（由启动器生成，已 gitignore）
├── .gitignore
├── README.md                 # 本文件（仓库根目录的 README.md 是指向它的符号链接）
├── sgs_v2/                   # 内置 2026 战斗引擎（独立运行必需；本地补丁见 Guide/引擎说明/VENDORED_ENGINE_NOTICE.md）
│   ├── __init__.py
│   └── battle_core/          # 引擎全部生产代码（143 个 .py）
├── docs/                     # 中文教程与回合阶段说明（Guide 下三份文件的逐字节镜像）
│   ├── CUSTOM_GENERALS.md
│   ├── CUSTOM_SKILLS.md
│   └── ROUND_PHASES.md
├── battle_arena/             # 框架层（51 个 .py）：日常改动的唯一正确位置
│   ├── __init__.py           # 对外 API：simulate / simulate_batch
│   ├── __main__.py           # CLI（run / web）
│   ├── bootstrap.py          # 定位内置 sgs_v2 并加入 sys.path
│   ├── config.py             # JSON 配置模型 + 带 JSON 路径的校验 + 加载
│   ├── data_store.py         # data/ 主库/测试库合并（样例只引用 ID）
│   ├── general_progression.py # 武将养成：等级自由点、进阶、加点合并
│   ├── team_data.py          # 共享队伍 CRUD、原子写入与按名称合并
│   ├── music_library.py      # 本地音乐目录、循环列表、导入导出与路径安全
│   ├── playlist_library.py   # 本机播放列表、置顶、增删歌曲与原子写入
│   ├── special_skills.py     # 自定义 TROOP/FORMATION → 引擎动态准入
│   ├── custom_skills.py      # JSON 战法 → SkillDefinition（原生简写构建期翻译成动作）
│   ├── special_states.py     # 通用特殊状态框架（special_states 数据段）
│   ├── pre_battle_actions.py # 被动 / 指挥的战前闸门（v4.81 统一执行路径）
│   ├── active_skills.py      # 主动 / 突击 / 准备战法调度
│   ├── action_specs.py       # 扩展 actions / triggers 模型
│   ├── action_executor.py    # 扩展动作执行（属性 / 偷取 / 条件 / 重复 / 决斗…）
│   ├── skill_trigger_system.py # 触发器派发（战前 / 回合 / 行动 / 战法 / 普攻 / 伤害）
│   ├── jin_nang.py           # 锦囊状态参数（锦囊妙计）
│   ├── activation_rules.py   # 技能发动率增减状态
│   ├── state_chance.py       # effect_chance 登记表
│   ├── state_effect_gate.py  # 状态触发概率闸门
│   ├── chance.py             # 概率类字段统一求值（缩放 → 加成 → floor → cap）
│   ├── reapplication.py      # 状态重施裁决（v4.62）
│   ├── state_uses.py         # 通用 uses 生效次数账本（v4.82）
│   ├── fear.py               # 恐惧状态（v4.92）
│   ├── meters.py             # 累计量与 coefficient_bonus 账本
│   ├── damage_rules.py       # 兵种克制 + 一般 / 最终增减伤 + final_rate
│   ├── deferred_damage.py    # 伤害延后结算账本（象兵）
│   ├── attribute_store.py    # 实时属性明文存储（v4.87）
│   ├── removability.py       # 状态可移除判定与正负分类
│   ├── state_mutation.py     # 状态变更唯一出口（驱散 / 净化 / 转换 / 转移）
│   ├── removal_policy.py     # 四种动作接入引擎 StateRemovalPolicy
│   ├── recovery_observer.py  # 治疗观察器（溢出治疗统计 + UNIT_HEALED）
│   ├── builder.py            # 配置 → BattleContext / BattleSystems / BattleEngine
│   ├── scaling.py            # 属性缩放（含多属性相加 / 相乘）
│   ├── targeting.py          # 扩展目标模式与单体目标选择
│   ├── report.py             # 事件 → 中文战报 + 统计
│   ├── report_simple.py      # 简略战报渲染（v4.89）
│   ├── runner.py             # 单场模拟 / 蒙特卡洛
│   ├── ai_import.py          # OpenAI 兼容 AI/OCR 与安全导入
│   ├── equipment.py          # 装备核心：目录 / 特技加载、锻造与品质分布（v5.33）
│   ├── equipment_data.py     # 装备库本地数据读写与五个操作（v5.33）
│   ├── web_data.py           # 网页端目录、请求转换与对战结果
│   ├── web_server.py         # 标准库 HTTP 服务 + JSON API
│   ├── reload_server.py      # 网页服务守护模式
│   ├── code_staleness.py     # 后端代码过期检测
│   └── web/                  # 原生 HTML/CSS/JS 网页端
│       ├── index.html
│       ├── styles.css
│       ├── app.js
│       └── bg.png            # 水墨背景图（三战视觉改版）
├── data/                     # 正式数据（约定见 data/README.md）
│   ├── generals.json         # 【三战】武将基础资料（80 名，含 star；其中 14 名归「自定义」组；v5.35 新增马超 / 华佗 / 夏侯渊 / 貂蝉 / 黄月英，张角黄巾军标签；v5.39 新增刘秀（自定义组）/ ST曹彰（自定义组））
│   ├── general_config.json   # 武将展示元数据（v4.98：仅简介/来源/立绘等，随库）
│   ├── general_data.json     # 武将对战状态（v4.98：等级/进阶/加点/典藏动态/宝物；本地，.gitignore）
│   ├── test_team_config.json # 测试阵容条目（v4.98 拆出，随库同步）
│   ├── team_data.json        # 共享队伍配置（草稿/满3人队伍；按名称合并，本机同名优先）
│   ├── tuo_skills.json       # 战法拓印库（v5.18：拓版战法定义，tuo_ 前缀、b+100；随库同步）
│   ├── tuo_skill_config.json # 拓印战法元数据（v5.18：介绍/标签/来源，规则同 skill_config）
│   ├── equipment_catalog.json # 装备目录（v5.34：113 件具名装备 + 四档品质与锻造参数；随库）
│   ├── equipment_skills.json  # 装备特技元数据（v5.35：107 条，实装 106 个；随库）
│   ├── equipment_skill_defs.json # 装备特技引擎定义（v5.33：首批 5 个 PASSIVE；随库）
│   ├── equipment_skill_defs_batch2.json # 装备特技引擎定义（v5.34：联动 4 个：天公 / 奇袭 / 连营 / 天命）
│   ├── equipment_skill_defs_batch3.json # 装备特技引擎定义（v5.34：状态施加 17 个）
│   ├── equipment_skill_defs_batch4.json # 装备特技引擎定义（v5.34：数值 21 个）
│   ├── equipment_skill_defs_batch5.json # 装备特技引擎定义（v5.34：触发 14 个）
│   ├── equipment_skill_defs_batch6.json # 装备特技引擎定义（v5.35：静态属性类 16 个——属性改装备阶段状态施加）
│   ├── equipment_skill_defs_batch7.json # 装备特技引擎定义（v5.35：触发器类 10 个）
│   ├── equipment_skill_defs_batch8.json # 装备特技引擎定义（v5.35：伤害与治疗类 5 个）
│   ├── equipment_skill_defs_batch9.json # 装备特技引擎定义（v5.35：动作执行类 9 个）
│   ├── equipment_skill_defs_batch10.json # 装备特技引擎定义（v5.35：反击与属性类 4 个）
│   ├── equipment_skill_defs_batch11.json # 装备特技引擎定义（v5.35：望族）
│   ├── equipment_data.json    # 装备库本地数据（v5.33：不提交、更新保留，容量 300）
│   ├── music/README.md       # 共享音乐目录说明（音频可入 Git，仓库同名优先）
│   ├── playlists.json        # 本机播放列表（gitignore + 更新保护，不入库）
│   ├── skills.json           # 【三战】战法（137 个，其中 20 个归「自定义」组）+ special_states 段（13 个，v5.35 新增玉玺，v5.39 新增陨星）
│   ├── skill_config.json     # 战法中文介绍、展示标签与战法展示元数据（171 个）
│   ├── test_generals.json    # 【测试】武将基础资料（39 名）
│   ├── test_skills.json      # 【测试】战法库（34 个）
│   ├── bonds.json            # 规范化缘分（2 个）
│   ├── meta.json             # 网页端默认战斗参数 + 分组统计
│   ├── normal_attack/        # 引擎旧 F(N) 查表（伤害/治疗已改分段公式）
│   │   └── troop_function_table_1_10000.csv
│   ├── 立绘/                 # 武将立绘
│   └── README.md
├── tools/
│   ├── normalize_data.py     # 旧样例一次性迁移工具（默认不覆盖 data/）
│   ├── skill_descriptions.py # 旧版战法中文简介迁移表（网页现用 data/skill_config.json）
│   ├── sync_team_data.py     # PC 发布前合并 GitHub 队伍（本机同名优先，不自动 git 操作）
│   └── start_web.ps1         # 环境检查 / 创建 .venv / 启动后台
├── samples/                  # 12 个对局样例（只保存队伍与 ID 引用）
│   ├── xiliang_vs_baima.json   # 自定义西凉铁骑/白马义从 + 主动/突击/准备/谋略战法
│   ├── custom_generals.json    # 自定义阵法/兵种效果 + 指挥治疗 + 缴械/计穷控制
│   ├── custom_team_library.json# 战法库 + 武将库（推荐写法）
│   ├── fugui_qi.json           # 富贵骑：3 将 9 战法 + 自建测试队
│   ├── huangma_vs_fugui.json   # 皇马枪 vs 富贵骑：50 级满兵
│   ├── wushuangqi.json         # 自定义武将 + 4 个战法 vs 测试队
│   ├── two_phase_skill.json    # 两段式准备战法（第一段立即结算 + 准备 + 第二段）
│   ├── mixed_targets.json      # 逐效果目标（队友/自己/敌军/全体敌军）
│   ├── activation_states.json  # 技能发动率增加/降低 + 状态施加概率
│   ├── nested_probability.json # 指挥 50% 施加缴械 + 缴械 50% 触发
│   ├── my_first_team.json      # 起步模板：复制一份改成自己的队伍
│   └── minimal_custom.json     # 单个自定义武将 + 单个自定义战法（最小示例）
└── tests/                      # unittest 用例（196 个 .py + 2 个对照金样 JSON，2811 个用例）
```

## 网页端数据与设计计划

- 规范化数据：[`data/README.md`](data/README.md)
- 数据维护：直接修改 `data/`（主库 `generals.json` / `skills.json`，测试库 `test_generals.json` / `test_skills.json`，武将对战状态 `general_data.json`（本地）+ 武将元数据 `general_config.json`，战法介绍/标签 `skill_config.json`）；命令行和网页端都读取这些文件。**测试库条目只是验证夹具**：与规则冲突时直接删除重建，只有三战库需要向后兼容。
- 网页端实现：`python -m battle_arena web --open`
- 设计与实施记录：[`Guide/对战网页设计计划/WEB_UI_PLAN.md`](../Guide/对战网页设计计划/WEB_UI_PLAN.md)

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
- **提示词单一事实源（v5.39）**：系统提示词不再拼接整篇教程，改由 `battle_arena/skill_pipeline.py` 组装战法制作 skill 文件（任务说明与输出协议 + `references/rules.md` / `cheatsheet.md` 全文 + 按关键词命中的指南章节〔路由表 `references/routing.json`，35 条「关键词 → 指南章节」〕+ 运行时清单〔事件 / 动作 / 目标 / 状态名 / 顶层键，取自框架源码〕+ 测试模板全文 + 库摘要）；章节预算 15,000 字符、提示词总上限 72,000 字符（终值实测 61,263 / 70,037 / 70,886 字符——无命中 / 单效果 / 关键词密集，上限 72,000）；skill 目录缺失时降级为内置最小规则摘要并在提案上标注；提示词末尾附「标签取值词表」（运行时从库内汇总、按出现次数排序），要求 tags 的值只能用词表里的词、确需新词也必须是中文词——写入前校验对 tags 任一取值不含中文字符的提案直接判问题、不允许写入；`/api/ai/chat` 单次请求超时 90 → 240 秒（连通性测试与 OCR 仍 90 秒）；
- **解析失败自动重试（v5.39）**：AI 返回不可解析内容时自动重试最多 2 次（重试时把 AI 原文放回对话并要求只输出 JSON），仍失败才报错并附 AI 原文开头 500 字；网络错误不重试；
- **拆解表与测试文件（v5.39）**：战法提案先给 `breakdown` 拆解表（原文 / 时机 / 目标 / 数值依据 / 存疑），再给数据，再给 `test_file`（`{filename, content}`）；战法提案必须带 `test_file`；
- **写入前强制校验（v5.39）**：生成提案即校验、确认写入再校验——顶层未知键、单条战法解析、`skill_config` 条目（介绍非空、标签八键）、写入主库的自创战法归 `custom` 组（缺省自动补）；不通过不能写入；`web_data.create_skill` 补 `skill_config` 侧元数据落库；
- **自动冒烟与测试实跑（v5.39）**：`POST /api/ai/smoke {proposal_id, seeds?}`（默认 20 个种子、上限 200，全部内联阵容——携带者与两名队友对三名木桩，不读写任何数据文件）；`POST /api/ai/test-run {proposal_id}`（AI 生成的测试写进系统临时目录的数据副本、子进程实跑、60 秒超时、跑完清理，主进程不加载 AI 生成的代码；提示词附测试实跑环境说明——副本的 `data/skills.json`〔测试库 `data/test_skills.json`〕的 `skill_library` 下已有提案条目、`data/skill_config.json` 已有它的 config，副本里没有 `general_data.json`、`equipment_data.json`、`tuo_*.json` 等本机文件；测试未通过块内提示「可以把上方的失败输出贴到对话框里，让 AI 按报错修正测试文件后重新生成提案。」）；
- **写入门禁（v5.39）**：校验通过 + 冒烟通过 + 测试实跑通过才允许「确认写入」；通过后测试文件落到 `battle_arena/tests/`（文件名白名单 `test_[a-z0-9_]{1,60}.py`，同名已存在则拒绝）；被拒的提案保留，可补跑后再试；前端提案卡显示拆解表、校验结果、冒烟统计与测试运行输出，按钮旁写明不能写入的原因；
- 武将提案沿用既有校验路径，不要求冒烟 / 测试；OCR、提案 15 分钟内存存储未变；
- AI 生成结果先显示预览，确认后才写入 `data/`，不会直接覆盖现有条目。

## 新增武将 / 战法教程

- 武将自定义（三战示例、基础资料、等级/进阶/自由点、v4.98 config/data 分离）：[`docs/CUSTOM_GENERALS.md`](docs/CUSTOM_GENERALS.md)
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
| `troop_counters`   | 数组   | 否   | 兵种克制关系 `[克制方, 被克方]`，默认骑→盾、盾→弓、弓→枪 + 骑/盾/弓/枪→器械（共 7 对；枪→骑由引擎内置在基础伤害公式里） |
| `counter_rate`     | 数值   | 否   | 克制幅度，默认 `0.12`（±12%）                          |
| `special_states`   | 对象   | 否   | 通用特殊状态数据段：键 = 状态 ID，值 = 特效定义（库内实例在 `data/skills.json`） |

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
| `star` / `advancement` | 整数 | 否 | 星级（默认 5）与进阶数；进阶数不能超过星级，进阶点数参与战法加成（`*_bonus`） |
| `allocated_attributes` | 对象 | 否 | 已分配的自由属性点，叠加到基础属性上 |
| `collection_skin` / `dynamic_skin` | 布尔 | 否 | 典藏 / 动态皮肤参数（战法加成数组中 `COLLECTION` / `DYNAMIC` 来源条目的判定依据）；v5.38 起各按 +1 次进阶计入**有效进阶数**（= 进阶数 + 典藏 +1 + 动态 +1，上限 7），用于进阶增伤 / 进阶减伤（幅度 `[2 + (等级−30)/20] × n/100`，30 级后生效）与治疗加成（× (1 + n×0.02)）；`ADVANCEMENT` 来源加成仍只按进阶数本身 |
| `immortal` / `barbarian` | 布尔 | 否 | 「仙人」（战前全属性 +30%）/「蛮族」标签（蛮族统领类战法判定） |
| `gender` | 字符串 | 否 | `MALE` / `FEMALE`，供 `owner_gender` 类条件读取（v4.96） |
| `inherent_skill_options` | 数组 | 否 | 自带战法多选一的候选 ID 清单（v4.74） |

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
    "cleanse": { "max": 2 }                        // 净化减益（可选，受 removable/来源等级限制）
    // 旧键 transition_states / own_states / remove_states（状态转换）已于 v4.81 退役报错：
    // 按回合数转正写状态条目的 "prepared": true + "convert_round"；特殊状态转化用 special_states 的 convert_to / convert_round。
  }
]
```

- `damage` 可写单个对象或数组；`type` 支持 `WEAPON`（兵刃）、`STRATEGY`（谋略）与 `ATTRIBUTELESS`（无属性，v4.58：只有兵力伤害，不吃会心 / 奇谋 / 类型增减伤）；
  技能级 `damage`/`damages` 简写同时接受 `damage_type` 键（与 `effects` 数组一致）；
  触发器 damage 动作另支持 `MATCH_INCOMING`（溯江摇橹）：伤害类型沿用触发事件的
  受击类型，受击非兵刃/谋略时不反击；
- 特殊状态：捕获不可被驱散/净化；破坏、伪报、威慑按 `removable` + 施放者等级判定；
- `prepare_effects` 用于"第一段立即结算 + 准备一回合 + 第二段"的两段式战法，必须配合
  `preparation: "REQUIRED"`；它支持 `target / target_count / effects / damage / apply_states /
  recovery / dispel / cleanse`，每个效果也可以单独写 `target`；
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
  （发动 / 目标发布 / 效果结算完后；“发动”在目标选择之前、可取消；“目标发布”与“发动后”
  在目标确定之后，v5.14），`NORMAL_ATTACK_START` / `NORMAL_ATTACK_BEFORE` /
  `NORMAL_ATTACK_AFTER`（发动普攻 / 普攻目标发布 / 普攻命中后；被规避不算命中；
  v5.14 新增“发动普攻”——`redirect_normal_attack` 只挂它）。观察他人写
  `subject_side`（ALLY / TEAM / ENEMY / ANY），限定主将 / 副将写 `subject_position`；
  主动与突击都要观察时 `event` 写数组（v4.76 起数组可混装任意触发时机：多条单事件触发器
  共用动作 / 条件 / 上限，各时机仍按各自规则判定）；自己被普攻写 `subject_side: ANY` +
  `target_side: SELF`。旧事件名（`ALLY_SKILL_ACTIVATED` / `ACTIVE_SKILL_READY` /
  `ACTIVE_SKILL_ACTIVATED` / `ALLY_NORMAL_ATTACK` / `NORMAL_ATTACK_DEALT|RECEIVED|INCOMING`）
  与条件字段 `subject_scope` / `source_owner` / `normal_attack_roles` 已退役；
- `PREPARE_SKILL_START` 仅在拥有者本人开始准备时触发；观察他人发动的打断类效果写
  `ACTIVE_SKILL_BEFORE` + `subject_side: ENEMY`；
- **目标选择优先级（v5.14，2026-12-19）**：普攻 = 混乱 > 嘲讽 > 锁定 > 随机敌军，选定后做援护
  （嘲讽覆盖锁定）；战法 = 混乱 > 挑拨 > 锁定 > 原目标模式，只对随机敌军单体 / 群体生效
  （`redirect_skill_targets` 只改随机敌军目标，敌军全体与明确指向的目标不受影响）；
- **护卫转移（v5.14）**：在伤害流程入口（被选择为伤害目标时）完成，早于「造成/受到伤害前」
  与一切防御判定——原目标不掷规避，整段流程只对护卫来源走一遍；普攻被转移后「命中后」与
  突击不触发、战法「发动后」照发；
- **准备流程（v5.14）**：准备回合 = 发动战法 → `PREPARE_SKILL_START` → 准备前效果 →
  `PREPARE_EFFECTS_FINISHED` → `PREPARE_STARTED`；下一次行动 `PREPARE_FINISHED` → 正式效果
  → 战法发动后（只发一次）。后三个仅拥有者本人，跳过准备 / 强制发动时紧挨着发；
- **附加动作 `follow_up`（v5.14）**：写在 `damage` 条目 / 动作里的动作列表，挂在「造成/受到
  伤害后」、目标恒继承该次伤害的实际目标——用于“造成伤害并使其 XX”；被规避 / 减到 0 不执行；
  v5.15 起库内 7 条按此迁移（当锋摧决 / 速乘其利 / 暴戾无仁 / 勇冠三军 / 止戈为武 / 摧锋断刃 /
  梦·威震华夏，用户裁决：只绑定突击类与描述写明「对受到伤害的目标」的战法）——状态只在伤害
  真实发生后落到实际受伤的目标，护卫转移时落护卫来源，目标被这一击打死则跳过；
- **逐目标概率（v5.15，范围按用户裁决只限两条）**：威震华夏的缴械 / 计穷由整队掷一次
  （`repeat` 壳 `chance_all`）改为每名敌军各掷一次（state 自身 `chance`，主将 65% / 副将 50%，
  不与猛攻绑定）；高橹连营「受到伤害提高」补上描述里的 50% 概率（与伤害并列，不绑定）；
- **分支写法（v5.16，用户规定）**：多个分支只是触发条件和部分参数不同，一律写成
  「`conditional` 顶层 `actions` 模板 + `branches` + `overrides`」，只有动作整体不同才
  各写 `actions`；`overrides` 的键可带路径寻址嵌套对象（`"1.follow_up[1]": {"effect_chance": 0.75}`、
  `"1.actions[3]"`），值为 `null` 表示删除被寻址的动作 / 键 / 列表元素（`"1": null`、
  `"1": {"follow_up": null}`）；模板深拷贝后合并，删除按原模板位置解析，不能删光全部动作。
  库内 6 条按此改写（梦·威震华夏 / 潜龙阵 / 锦帆军 / 天下无双 / 神机莫测 / 奇兵间道），
  垂心万物 / 燕人咆哮 / 高橹连营按回合复制的触发器合并（8 → 2、3 → 1、2 → 1）——
  **行为逐字节不变**（改前改后 9 条 × 21 组阵容 × 200 种子签名零差异）。合并触发器的
  两个口径：分支动作原是触发器顶层动作的必须补 `retarget: true`（强制目标压过动作自己
  写的 `target`）；「某回合起才要求主将」这类发动资格留在触发器条件里（`any` 条件组），
  下放成分支条件会多出一条没有效果的空发动战报。`builder` 收集 DOT 伤害类型覆盖时
  补收分支 `patched_actions` 与 `damage.follow_up`；`validate_skills.py` 第 6 项查
  「分支各带 `actions` 且只差参数」；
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
- 群攻 `cleave`（`rate` 溅射比例）、铁索连环 `chain_link`（`rate` 反馈比例 + `heal_ratio` 治疗比例，
  缩放专用键 `rate_scaling` / `heal_ratio_scaling`）、援护 `guard`（`dispel_chance`，默认 0.55）、
  伤害分担 `damage_share`（`rate` 分担比例，须施加给队友）、恐惧 `fear`（负面 + 控制，
  可净化走等级机制）都可直接写在 `apply_states[]` 里；
  只有分摊 `damage_split` 需要带对象引用的专用参数，当前 JSON 入口不开放（构建时报错）。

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
  无人消费（从未执行），现在 prepare 段结算时执行（其中 `transition_states` 已于 v4.81 退役报错）。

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
| `SINGLE_HIGHEST_BUFF_COUNT_ENEMY`            | 增益状态最多的敌军单体（含不可驱散增益；并列随机）                    |
| `SINGLE_ENEMY_COMMANDER`                     | 敌军主将                                                              |
| `SINGLE_ALLY_PRIORITY_NOT_COMMANDER`         | 优先副将、否则随机友军（不含自己）                                    |
| `SINGLE_HIGHEST_LOST_TROOPS_<ENEMY\|ALLY\|TEAM>` | 当前损失兵力最多的单体                                           |
| `SINGLE_ENEMY_SPEED_BELOW_SELF`              | 速度低于自身的一名敌军                                                |
| `CHOOSE_N_RANDOM_ENEMIES` / `CHOOSE_N_RANDOM_TEAM` | 随机 N 名敌军 / 我军，用 `target_count` 指定 N                   |
| `TRIGGER_TARGET` / `TRIGGER_COUNTERPART`     | 触发器 / 突击的目标；触发事件的对方单位                               |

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
- 扩展目标不限战法类型（v4.81 起）：外层 `target`、逐效果 `target`、`actions` / `triggers` 里的 `target` 都可以写；
  完整清单与 `CHOOSE_N_*`、`TRIGGER_*` 的用法见 [`docs/CUSTOM_SKILLS.md`](docs/CUSTOM_SKILLS.md) 第 3 节。

### 属性影响（scaling）

`damage[]` 用 `scaling` 声明属性对伤害系数的影响；状态条目用 `rate_scaling` / `chance_scaling` / `effect_chance_scaling` 分键缩放（旧通道 `scaling` / `output_scaling` 已于 v4.81 退役报错）：

```jsonc
"damage": {
  "type": "STRATEGY",
  "coefficient": 1.5,
  "scaling": {
    "attribute": "INTELLIGENCE", // 取施法者实时属性
    "a": 50,                     // 必填；可为负数；小数不取整
    "b": 50,                     // 必填；必须大于 0
    "c": 1                       // 选填，默认 1；不能为 0
  }
},
"apply_states": [
  {
    "state_id": "disarm",
    "chance": 0.6,
    "chance_scaling": { "attribute": "INTELLIGENCE", "a": 50, "b": 50, "c": 1 },          // 施加概率缩放
    "effect_chance": 0.5,
    "effect_chance_scaling": { "attribute": "INTELLIGENCE", "a": 50, "b": 50, "c": 1 },  // 生效概率缩放
    "expires_round": 2
  },
  {
    "state_id": "arena_outgoing_up",
    "rate": 0.2,
    "rate_scaling": { "attribute": "INTELLIGENCE", "a": 50, "b": 50, "c": 1 },           // 幅度缩放
    "rate_cap": 0.6,
    "expires_round": 2
  }
]
```

- 倍率公式：`((属性值 + a) / b) × c`；不写 `scaling` 时倍率恒为 **1**；
  `a` / `b` 必填，`b > 0`；`c` 缺省 1 且不能为 0；`a` 可为小数（2026-11-17 起不再向上取整）；属性一律读含状态修正的实时值；
  `scaling` 也可写数组（多属性倍率相加）或 `{ "combine": "multiply", "factors": [...] }`（相乘，v4.72）；
- 最终伤害率/概率 = 基础值 × 倍率（例如基础伤害率 100%、武力 50、a/b/c=50/50/1 →
  `((50+50)/50)×1×100% = 200%`）；
- 倍率最低为 0；概率类结果再 clamp 到 `[0, 1]`；
- 也可以把 `scaling` 写在战法对象顶层，作为各**伤害条目**的缺省缩放（v4.81 起不再作用于状态条目）；
- 伤害的 `scaling` 缩放 `coefficient`；
- 状态条目分键缩放：`chance_scaling`（施加概率）、`effect_chance_scaling`（触发 / 生效概率，只在该状态显式配置了 `effect_chance` 时有意义）、`rate_scaling`（状态幅度，如增减伤 / 发动率）；
  持续伤害系数不按属性缩放（写了报错）；铁索连环用 `rate_scaling`（反馈比例）与 `heal_ratio_scaling`（治疗比例），援护用 `dispel_chance_scaling`；
- 概率缩放可再写 `chance_cap` / `chance_floor`（`effect_chance_*` 同理）限制上下限；**所有概率类字段**（触发器 / 各动作的 `chance`、`chance_all`、`iteration_chance`、状态原生概率参数、战法级发动率等）统一支持 `X_scaling` / `X_cap` / `X_floor`，写错兄弟键会报错（v4.61，见 CUSTOM_SKILLS 5.1.2）；`actions` 中的 `state` / `attribute` 可写 `removable: false`；
- 进阶 bonus：`activation_bonus`（发动率）、`chance_bonus`（施加率）、`effect_chance_bonus`（状态自身触发率）、`trigger_chance_bonus`（事件触发器概率）、`rate_bonus`（仅 `arena_*` 增减伤幅度）；
  实际值 = 属性缩放后的值 + bonus × 武将进阶数，再执行 `*_cap` 并 clamp；未配置时按 0 处理；
- `bonus`（条件施加概率）支持按武将进阶（`ADVANCEMENT`，不是 `star`）或目标当前状态（`TARGET_STATE`）追加施加概率；
  `TARGET_STATE` 可用 `required_owner_position` 限定主将，并用 `stack_mode: ONCE / PER_STACK` 控制多层只算一次或每层都算；
  `apply_states[]` / `effects` 状态条目与 `actions` 的 `state` 动作三种写法一致（v4.81 起逐目标判定），必须是对象数组；详见 [`docs/CUSTOM_SKILLS.md`](docs/CUSTOM_SKILLS.md)；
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
    { "type": "state", "state_id": "first_aid", "heal_coefficient": 0.5,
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
- 六种类型都可写 `effects`（被动 / 指挥在战前准备结算、突击在普攻命中后）；`effects` 不能与旧式 `damage` / `apply_states` / `recovery` 混用（写了报错）；
- 某一组没有合法目标只会跳过该组，不会让整个战法失败。

可运行示例：`samples/mixed_targets.json`。

### 状态名速查（`state_id`）

写 `apply_states[].state_id` 时用小写字符串；战报显示官方中文名。

| 分类                                               | `state_id`                                                                                                                                                                                                                                                                                                   |
| -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 持续伤害（需 `continuous_damage_coefficient`）     | `burn` 灼烧、`flood` 水攻、`poison` 中毒、`rout` 溃逃、`sandstorm` 沙暴、`rebellion` 叛逃                                                                                                                                                                                                                    |
| 控制                                               | `silence` 计穷、`disarm` 缴械、`confusion` 混乱、`weakness` 虚弱、`healing_ban` 禁疗、`taunt` 嘲讽、`provoke` 挑拨、`stun` 震慑、`false_report` 伪报、`equipment_disable` 破坏、`capture` 捕获、`intimidation` 威慑                                                                                          |
| 增益                                               | `combo` 连击、`evasion` 规避、`barrier` 抵御、`insight` 洞察、`first_strike` 先攻、`sure_hit` 必中、`defense_pierce` 破阵（完整无视）、`defense_pierce_rate` 破阵（按 `rate` 部分无视）、`counterattack` 反击、`jian_xiong` 奸雄（需 `rate`：持有者造成伤害后治疗状态施加者，如乱世奸雄的副将→主将）         |
| 增益/功能（专用参数） | `first_aid` 急救、`recuperation` 休整（回复系数写 `heal_coefficient`；写 `rate` 报错）、`gang_yi` 刚毅、`ming_ce` 明策（必须 `effect_chance`）、`guard` 援护（`dispel_chance`，默认 0.55）、`cheng_tian_guard` 承天守护（`effect_chance`，默认 0.35） |
| 恐惧（v4.92；v4.97 重分类） | `fear`（**必须写 `effect_chance`**）：压制持有者一切初始概率 < 1.0 的主动效果；**负面 + 控制状态**：可净化（走等级净化机制）、驱散不作用、重复施加无效、刚毅 / 洞察一并生效 |
| 生效次数（v4.82） | 增减伤八向 / 最终四向 / 会心 / 奇谋与 `barrier` 抵御 / `vigilance` 警戒可写 `uses`（每作用一次扣 1，重施重置）；其它状态写了报错 |
| 会心/奇谋                                          | `critical` 会心、`strategy_critical` 奇谋（`effect_chance` 触发概率，缺省 100%；`rate` 会心伤害加成增量，叠在基础 +100% 上，缺省 0；多状态并存概率相加、加成相加且基础只计一次）                                                                                                                             |
| 功能减益                                           | `ambush` 遇袭                                                                                                                                                                                                                                                                                                |
| 增减伤（方向由 `state_id` 决定；最终方向取绝对值） | `arena_outgoing_up` 造成伤害增加、`arena_outgoing_down` 造成伤害降低、`arena_incoming_up` 受到伤害增加、`arena_incoming_down` 受到伤害降低、`arena_final_up` 最终造成伤害增加、`arena_final_down` 最终造成伤害减少、`arena_final_incoming_up` 最终受到伤害增加、`arena_final_incoming_down` 最终受到伤害减少 |
| 发动率（`rate` 为正数幅度）                        | `arena_activation_up` 技能发动率增加、`arena_activation_down` 技能发动率降低                                                                                                                                                                                                                                 |
| 默认数值为 0（🟡）                                  | `weapon_lifesteal` 倒戈、`strategy_lifesteal` 攻心、`vigilance` 警戒、`damage_reduction_pierce` 看破                                                                                                                                                                                                         |
| 伤害改道 | `cleave` 群攻（`rate` 溅射比例）、`chain_link` 铁索连环（`rate` 反馈比例 + `heal_ratio` 治疗比例）、`damage_share` 分担（`rate` 分担比例，须施加给队友） |
| 暂不支持（⛔） | `damage_split` 分摊（需要带对象引用的专用参数） |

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
规避 / 急救 / 休整（`probability`；急救和休整另需 `heal_coefficient`）、会心 / 奇谋（`chance`）、
承天守护与恐惧（**必须写**）写入引擎原生参数，按状态自身语义生效；
持续伤害 / 持续恢复 / 规则钩子等主动触发在每次触发时按 `effect_chance` 掷一次，失败只跳过本次触发。
每个 `effect_chance` 都可以带 `effect_chance_scaling` / `effect_chance_cap` / `effect_chance_floor`（v4.61 统一写法）。

> 状态的来源类型顺序：缘分 → 被动 → 阵法 → 兵种 → 指挥 → 装备 → 主动/突击；
> 同档再按 `priority`（`HIGH` / `NORMAL` / `LOW`，默认普通）和最近一次施加/刷新顺序。
> 显性失去条件可用 `loss_conditions`（如 `HOLDER_TROOPS_BELOW`），与 `expires_*` 为 OR；
> 不写条件不会仅因回合开始或兵力低而默认移除。

## 战法执行路径

| 战法类型                                                | 由谁调度                          | 时机                                                 |
| ------------------------------------------------------- | --------------------------------- | ---------------------------------------------------- |
| `PASSIVE`                                               | 框架 `pre_battle_actions.py` 闸门（v4.81；发动判定与目标选择仍由引擎完成） | PRE_BATTLE 阶段 1                                    |
| `FORMATION`                                             | 2026 引擎（含准入/安装）          | PRE_BATTLE 阶段 2，每队最多 1 个阵法，校验适用兵种   |
| `TROOP`                                                 | 2026 引擎（兵种准入/进阶）        | PRE_BATTLE 阶段 3，要求兵种与携带者匹配              |
| `COMMAND`                                               | 框架 `pre_battle_actions.py` 闸门（v4.81；发动判定与目标选择仍由引擎完成） | PRE_BATTLE 阶段 4                                    |
| `ACTIVE`（`preparation: REQUIRED` + `prepare_effects`） | 框架调度                          | 发动当回合结算第一段 → 进入准备 → 下次行动结算第二段 |
| `ACTIVE`                                                | **本框架** `ActiveSkillScheduler` | 单位行动内、普通攻击之前                             |
| 需要准备的 `ACTIVE`                                     | **本框架**                        | 首回合掷骰进入准备，下次行动必发                     |
| `ASSAULT` | **本框架** | 普通攻击命中后触发；目标缺省继承普攻实际目标，战法描述明确随机 / 指定目标时从其顶层 `target` 声明，`actions` 里不写目标的 `damage` / `state` 打本次突击目标（v4.67）；对敌军全体写顶层 `FIXED_ALL_ENEMIES`（v4.69） |

框架层的补充逻辑：

- 技穷/震慑等状态限制通过引擎的 `SkillOperationAdmissionCoordinator` 裁决；
- 状态重施（v4.62；恐惧 v4.97 起也在控制类：重复施加无效）
  属性与数值类不同来源叠加、同来源刷新；描述声明可叠加 / 可刷新时用 `stack_mode` / `refreshable` 覆盖默认规则；
- 战斗进入终局排空阶段后不再产生新的伤害实例。

## 输出

- **战报**：阶段、行动顺序、战法发动/未发动/准备、普攻与伤害、状态获得/刷新/到期、
  属性变化量与前后值、警戒/抵御层数消耗、伪报/破坏导致的属性失效、
  治疗、行动被阻止、阵亡、回合与最终结果。
- **统计**：每支队伍与每名武将的造成伤害 / 承受伤害 / 治疗 / 剩余兵力 / 阵亡回合，
  以及每个战法的施放次数、发动次数、伤害与治疗。
- **简略战报**（v4.89）：`result.report_text_simple`，按战法块聚合、相邻行合并；网页端「简」切换使用。

## 可复现性

相同配置 + 相同 `seed` → 完全一致的战报与结果。批量模拟时第 i 场使用 `seed + i`。

## 测试

```powershell
cd "F:\game\san simulator\battle_arena"
python -m unittest discover -s tests            # 全量；已有 .venv 时把 python 换成 .\.venv\Scripts\python.exe
```

2811 个用例覆盖
伤害公式（兵力伤害/保底/增减伤池/器械克制）、伤兵与治疗公式、状态行动次数计时与驱散规则、
特殊状态（捕获/破坏/伪报/威慑）的净化契约、目标扩展（全体独立判定/属性/兵力/适性）、
属性影响、准备战法、突击追击、同种子一致性、伤害统计守恒、批量胜率、网页 API 与 CLI、
通用特殊状态框架（special_states 数据段：伤害/属性/破阵/免疫/治疗转移/控制原语）与
免疫/治疗转移/按伤害量治疗/行动序（先攻-遇袭）等支撑能力、
奸雄状态（副将造成伤害按 ceil(实际扣兵 × rate) 治疗状态施加者）、
最终减伤有序结算 / 警戒并入与看破穿透 / 伤害分担排位 / 象兵延后结算与蛮族标签、
将门虎女 / 以寡敌众 / 锦帆军完整实现（round_step 周期条件、触发器顶层未知字段报错、会心触发概率 effect_chance）、
原生写法能力边界（v4.78 止血 → v4.81 统一执行路径：`apply_states` / `effects` / `prepare_effects` / `damages` / `recovery` 在构建期翻译成动作统一执行，与 `actions` 行为一致；状态与治疗条目未知键报错）、战前触发器速度顺序、锦囊妙计主将治疗取来源智力、
虎嗔行动开始结算的三处崩溃回归（击杀持有者 / 施加者已阵亡 / 层数伤害判负后继续结算）。
v4.82 起的新增覆盖：通用 `uses` 账本与特殊状态新原语、偷取（steal）成功 / 失败分支与按层加成、
统一执行路径的原生 / 动作对照金样（`unified_parity_golden*.json`）、状态重施规则、概率类字段统一写法、
伤害受累计量影响（`coefficient_bonus`）、实时属性明文存储、治疗转移溯源与溢出统计、
简版战报渲染与行合并、恐惧 / 决斗 / 突击新战法、队伍文件批次 16 个战法等。
v5.14 / v5.15 的新增覆盖：护卫前移、普攻与战法目标选择优先级、准备流程四时机、
`damage.follow_up` 附加动作（语义 + 真实库条目迁移：被规避不施加 / 击杀跳过 / 护卫跟随 /
施放次数衰减 / 兜底分支）、威震华夏逐目标判定、高橹连营 50% 判定。
v5.16 的新增覆盖：`overrides` 嵌套寻址 / `null` 删除 / 各类报错 / 模板不被污染 /
战斗执行，DOT 类型收集补丁；9 条改写条目的形态 + 行为锁定（`test_branch_overrides_rewrite_v516`：
21 组阵容 × 5 种子的事件流签名与改写前一致）。
v5.33 的新增覆盖（装备系统，2026-12-26）：锻造 first / fail / regen / legendary_reroll 四分支与失败概率封顶、
品质分布等比放大与大样本校验、属性断棒法分配与总和守恒、特技池（专属 / 通用、部位限制）与武将专属过滤、
装备数据文件自检（83 件具名 / 评级 / id 唯一）、本地存储与 `/api/equipment` 五 action（容量 300、
报错文案、原子写）、战斗接入（`equipment_skills` 注册 / 伪报豁免 / 无装备时输出逐字节不变——7 组基线对比全部 IDENTICAL）、
首批 5 个装备特技（疾驰 / 突进 / 护主 / 出奇 前 2 回合 +25、活力 统率 +5%）与前端契约——
`test_equipment_forge` 72、`test_equipment_data` 24、`test_equipment_battle` 19、`test_equipment_skills_batch1` 13、
`test_web_server` +4（EquipmentApiTests）、`test_web_data` +1；全量 `Ran 2105 tests OK (skipped=2)`（基线 1972 → 2105，新增 133）。
v5.34 的新增覆盖（装备特技大批实装，2026-12-26）：装备槽 2 → 8（`SkillSlot.EQUIPMENT_3..8`、`EQUIPMENT_SKILL_SLOTS` / `is_equipment_slot` 唯一判定入口、第 9 个中文报错）、定义文件分批合并加载（重复 id / 非 dict 文件中文报错）、威慑只封武将战法（可封范围 = 自带 / 携带两槽）、破坏禁用装备特技（触发器不发动、状态暂停、净化后恢复、战报去重提示）、装备来源增益不可驱散（`intrinsic_removable`）、联动机制（触发条件 `source_skill_ids`、伤害事件 runtime 条件、动作 `echo_skill_damage` / `echo_skill_action`、目标筛选 `same_faction_as_owner`、触发器 `max_judgements`、条件 `actor_troops_ratio_below`）与新增 56 条特技定义——
`test_equipment_forge` 74（+2）、`test_equipment_battle` 20（+1）、`test_equipment_slots` 15（新）、`test_equipment_skills_batch1` 13、`test_equipment_link_framework` 36（新）、`test_equipment_skills_batch2` 29（新）、`test_equipment_skills_batch3` 43（新）、`test_equipment_skills_batch4` 51（新）、`test_equipment_skills_batch5` 34（新）、`test_web_data` 56 / `test_web_server` 56 不变；无装备基线 7 组对比全部 IDENTICAL；全量 `Ran 2316 tests OK (skipped=2)`（基线 2105 → 2316，新增 211）。
v5.35 的新增覆盖（回复规则 + 装备阶段 + 新武将 + 剩余 45 条特技，2026-12-26）：回复规则 attribute 可省略（省略 / null / NONE 三写法 + CEIL(兵力回复 × 回复系数) 与智力无关 + 显式属性旧行为不变）、装备阶段三句文案与战前顺序（被动 → 装备 → 缘分 → 阵法 → 兵种 → 指挥、两件装备叠加、破坏封印与解除恢复、驱散无效、无装备输出不变）、政治 / 魅力状态化（照常建状态 + 拉取读取）、五名新武将与五个自带战法逐条效果（槊血纵横 / 青囊 / 将行其疾 / 闭月 / 工神，含到期事件锁定）、触发器层十特技（千钧 / 天机 / 号令 / 玄妙 / 修身 / 回元 / 龙骧 / 守心 / 奸雄 / 荆棘）、伤害与治疗五特技（祝福 / 锋啸 / 荣光 / 扶危 / 劈风）与奇谋伤害提高通道、动作执行层九特技（冲阵 / 踩踏 / 奇算 / 乔装 / 行雨 / 济世 / 机巧 / 奇门 / 长虑）、反击与属性四特技（灼裂 / 道纲 / 枭姬 / 集智）与标签函数、玉玺（符命自立两回合必得 / 衰减曲线 / 主将发动率衰减 + 望族 65%）、真实持有者集成 22 例（`test_equipment_integration_v535`）、守门测试登记新字段消费点——乔装触发器层返工（+6pp 扩到自带槽控制触发器——白衣渡江 0.50 → 0.56，控制动作自带掷点走动作层、不双加）、batch9 标签缺失场景用例改 monkeypatch 等价断言——全量 `Ran 2598 tests OK (skipped=2)`（基线 2316 → 2598，新增 282；skipped 2 = 既有联网 / 环境用例，无恒跳过）。
v5.38 的新增覆盖（示例队变体清理 + 有效进阶数 + 动作内阵亡即停，2026-12-27）：示例队变体「马超」删除回归
（`test_data_files.py` +1 例 `test_ma_chao_sample_variant_removed`——测试库武将 44 → 43，主库 / 测试库重名豁免
收紧为显式历史名单 4 个 uid）、有效进阶数（`tests/test_advancement_bonus_v538.py` 32 例：进阶 + 典藏 +1 + 动态 +1，上限 7）
接入进阶增减伤（`scaled_damage` 跨同种子对局精确预测）与治疗加成（回复行按触发时刻兵力精确断言；
框架 recovery 动作 / 急救冻结 / 引擎支援两通道 / 击其惰归分支 / 锦囊主将治疗 / 回元全乘进阶系数），
典藏 / 动态不计入 `ADVANCEMENT` 来源加成，固定数值回复不乘进阶，持续伤害跳伤按施加时有效进阶数、
执行者在动作内部阵亡（或战斗已终局）后剩余目标不再结算、不抛异常（`tests/test_dead_actor_mid_action.py` 3 例）——
全量 `Ran 2635 tests OK (skipped=2)`（基线 2599 → 2635，新增 36；测试文件 186 → 188）。
2026-12-28 维护（无版本号）：删除与主库同名的 4 名示例队伍测试武将（吕布 `custom_generals__team1_0`、张辽 `custom_generals__team1_1`、曹操 `custom_generals__team0_0`、赵云 `xiliang_vs_baima__team1_1`）及其 4 条 `test_team_config.json` 配置，连带删除因此成为孤儿的 5 条测试战法（不攻 `arena_disarm_active` / 当锋摧决 `arena_weapon_and_silence` / 破阵摧坚 `arena_prepared_strike` / 刮骨疗毒 `arena_recover_command` / 横扫千军 `arena_weapon_strike`——最后一条是 v5.38 已删「马超」变体的自带）及其 `skill_config.json` 条目；持节镇西谋略条缩放按用户手调 a=200、b=200（c=1，与武力 / 统率两条同为 a=b）适配测试（翻倍点 200、三倍点 400）；对照金样同步清理 150 条孤儿快照（用例 2635 → 2630 的 -5 来自对照金样按每条原生测试战法生成 1 条用例，删掉的 5 条战法各带走 1 条；测试文件仍 188 个 `.py`）——全量 `Ran 2630 tests OK (skipped=2)`。
v5.39 版本化提交说明（定稿原文）：feat: v5.39 新增武将刘秀、ST曹彰及自带战法大陨石术、五兵之烈；修复 AI 导入并强制走战法制作流程（按规则与命中章节提示、写入前校验、自动冒烟与测试）。日期 2026-12-28；上一版 v5.38（2026-12-27）。
v5.39 的新增覆盖（武器种类 + 虚弱失手概率 + 立即结算封顶 + AI 导入改版，2026-12-28）：`test_weapon_kind.py` 35 例（归类表与 `names.weapon` 四档 40 名不重不漏、`weapon_kind_of` 查表与降级、装备条目 `weapon_kind` 解析校验〔大小写不敏感 / 非法值中文报错 / 每人最多一条〕、构建期登记与 `unit_weapon_kind` 查询、`owner_weapon_kind` 分支匹配〔字符串 / 数组 / none / 手写配置直填〕、网页端按数据目录自动带与目录缺失降级）；`test_weakness_probability.py` 16 例（`block_probability` 逐次掷骰、0/1 边界零随机消耗、多实例取第一个有效实例、归零范围 = 普攻 / 战法伤害 / 持续伤害跳伤 / 立即结算、无来源伤害不经过、战报文案不变、重施 / 净化规则不变）；`test_settle_dot_battle_end_cap.py` 15 例（封顶公式 = min(实例剩余跳数, 目标到战斗结束还会行动的次数)、战报「剩余 N 回合」用封顶值、封顶 0 跳不出伤害不出说明行、`end_state` 语义不变、被震慑 / 恐惧 / 混乱 / 遇袭单位行动开始事件照常派发持续伤害照常跳、结算途中阵亡即停）；`test_ai_pipeline.py` 26 → 49 例（四轮返工累计 +23——第四轮补提示词三段最小完整示例 / 输出协议 id 约定 / 自动修正一次 / 门禁卡住可直发；提示词单一事实源组装与预算 / 上限、routing.json 锚点可定位、解析失败重试与报错附原文、提案 `breakdown` / `test_file` 协议、写入前校验、`/api/ai/smoke` 内联阵容与种子上限、`/api/ai/test-run` 临时目录子进程与超时清理、写入门禁三条件、测试文件名白名单与同名拒绝、skill 目录缺失降级）；`test_ai_import.py` 15 → 29 例（新增 skill_pipeline 接线、`create_skill` 补 `skill_config` 元数据落库等，四轮返工累计 +14）——全量 `Ran 2811 tests OK (skipped=2)`（基线 2630 → 2811：第一波 +102、AI 导入第四次返工 +27、数据包 +48、文档示例测试 +4；测试文件 188 → 196：第一波四文件 + `test_ai_import` 扩充，再加 `test_da_yun_shi_shu.py` 19 例（大陨石术，含 v5.25 抵御口径与闪避边界锚定）、`test_st_wu_bing_zhi_lie.py` 19 例（五兵之烈五分支）、`test_new_generals_v539.py` 10 例（刘秀 / ST曹彰数据形状与行为）、`test_doc_examples.py` 4 例（文档示例固化））。

2026-12-13 v4.97 实测：1497 通过、2 跳过、2 个既有失败（`test_gang_yi` / `test_cast_count_and_threshold`——`base` 引用正式武将而其兵种为空）。`test_cang_qi` 两条过期期望已按 v4.97 改动效果修正（效果级 `rate_floor` 生效 → `0.5 + max(0.18, …)`；老占位系数 → 真实 293/293）——框架改动让既有测试失效时按新口径修正或删除，不进基线（2026-12-13 用户规定）。

## 回合阶段详解

一个回合内各判定点的完整顺序（战前准备 → 回合准备/开始 → 行动 → 行动结束 → 回合结束）见
[`docs/ROUND_PHASES.md`](docs/ROUND_PHASES.md)。

## 已知边界

- 2026 引擎的装备、军书等高级机制未在 JSON 配置中开放（`UnitRuntime` 支持，但本框架暂未映射）；星级/进阶已通过武将配置（v4.98 起对战状态在 `general_data.json`）映射到 `UnitRuntime`。
- 连续伤害的生命周期窗口采用"从准备回合起的持续回合数"近似，用于可玩性验证；引擎对其有更细的 Research 合同。
- 日常扩展只通过 `sgs_v2.battle_core` 的公开导出与 `BattleSystems` 组合根完成，不改引擎；例外是若干批已登记的本地补丁（战前触发器排序、状态重施包装、行动开始事件顺序、恐惧归类等）。内置副本的来源、补丁清单与升级时的重放步骤见 [`Guide/引擎说明/VENDORED_ENGINE_NOTICE.md`](../Guide/引擎说明/VENDORED_ENGINE_NOTICE.md)。

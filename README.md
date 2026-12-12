# ok-dnfm

[English](README_en.md) | 中文

《地下城与勇士：起源》（DNF 手游）的自动化助手，基于 [ok-script](https://github.com/ok-oldking/ok-script) 3.x 编写。
本项目是把旧版 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 工程 `MAA-Dnfm` 的功能任务用 ok-script 重新实现的结果：
截图与操作全部走 Androws 模拟器的 ADB（纯 ADB 模式，不依赖 Windows 窗口截图）。

## 功能任务

| 任务 | 说明 |
| --- | --- |
| 切换-下个角色 | 打开「挑战进度」面板，选中当前角色的下一行，点「开始游戏」切换角色 |
| 批量-角色日常 | 按「角色进度」表的顺序逐个角色补齐今天还没完成的日常，已完成的直接跳过，中途停掉再跑会接着补 |
| 商城-特别关注 | 进商城 → 左下「特别关注」页签 → 有可买的就点「购买」（灰色=今天已买） |
| 世界-每日喊话 | 打开聊天面板 → 「世界」频道 → 喇叭还有次数就发一条喊话 |
| 邮件-角色邮件 | 打开邮箱 → 「角色邮件」页签 → 有未领取就「领取全部物品」 |
| 刷新-神秘商店 | 城镇「冒险」→「神秘商店」→ 右侧有「购买」就结算，没有就点「免费 立即刷新」，直到免费次数用完 |
| 分解-装备分解 | 城镇「背包」→「分解」→ 分解装备，含确认弹窗与「获得道具」收尾 |

所有任务都从城镇界面开始，结束后默认回到城镇。每个任务逐步「在哪识别、点了什么、怎么算成功」
的详细流程见 **[docs/task-flows.md](docs/task-flows.md)**。

批量任务里每个角色跑哪几项在「游戏 → 角色设置」页勾选（每个角色一行五个复选框：
商城 / 喊话 / 邮件 / 神秘 / 分解，勾选立即保存到 `configs/character_daily.json`，**按角色昵称保存**，
名单重排不会错位），执行顺序固定为 商城 → 喊话 → 邮件 → 神秘 → 分解；某一行五项全不勾 = 跳过这个角色；
名单里还没配置过的角色按五项全开处理。

批量任务以「角色进度」表为准：按角色名单从上往下，只补今天还没 ✓ 的项，五项都完成的角色整段跳过，
所以**中途停掉（或某天没跑完）再运行会接着上次的进度往下走**，不会从头重跑；全部完成时直接返回，
一次都不会点。逐屏找角色靠 OCR 昵称模糊匹配（相似度 ≥ 0.6，认不出再按原文兜底），切不到的角色记进
「结果」后继续下一个。

所有任务都能随时停止：收到停止后不会再点任何按钮，也不会执行「返回城镇」收尾。
跑批量时如果显示器休眠（Androws 省电模式/锁屏），任务会自动唤醒屏幕（按唤醒键 + 向右滑解锁）再继续，
不会因为一帧全黑就中断。

## 环境要求

- Windows 10/11
- Python 3.12（本项目锁定 `>=3.12,<3.13`）
- Androws（腾讯手游助手）已登录游戏；分辨率支持任意 16:9 横屏（实测 `1360x762`、`1920x1080`），画面所在的 ADB display id 会自动探测
  （结果写在 `configs/display.json`，需要固定时设环境变量 `DNFM_DISPLAY_ID`）
- adb server 端口**自动探测**（Androws 每次重启都可能换端口），设备 serial 一般为 `emulator-5554`；
  探测结果写在 `configs/adb_port.json`，需要固定时设环境变量 `DNFM_ADB_PORT`
- 模拟器重启后如果 adb server 还活着却一直返回空设备列表（上一轮的 `adb` 守护进程占着端口），
  程序会等 20 秒仍未拿到设备就自动重启该 server 把设备接回来，界面上不用做任何操作
- 「显示设置」调整 Androws 游戏窗口需要**以管理员身份运行**本程序（Androws 是管理员进程），
  界面里有「以管理员身份重启」按钮

## 安装

**普通用户**：从 [Releases](https://github.com/creepy-ky/ok-dnfm/releases) 下载安装器：

| 文件 | 大小 | 说明 |
| --- | --- | --- |
| `ok-dnfm-win32-online-setup-<版本>.exe` | 约 4 MB | 在线安装器：首次启动时下载 Python 与依赖，之后自动检查更新 |
| `ok-dnfm-win32-release-setup-<版本>.exe` | 约 175 MB | 离线安装器：Python 与依赖全部打包，装完即用，不依赖网络 |
| `ok-dnfm-win32-release-<版本>.zip` | 约 240 MB | 免安装包：解压后运行 `ok-dnfm.cmd`，不带启动器与自动更新 |

装好后从开始菜单 / 桌面快捷方式启动，PyAppify 启动器会在启动时检查新版本。

**开发者**：在本仓库里手动建虚拟环境（与安装器无关）：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --index-url https://pypi.org/simple/ --upgrade pip
python -m pip install --index-url https://pypi.org/simple/ --no-deps --upgrade -r requirements.txt
```

`requirements.txt` 是 Qt profile 的锁定文件（ok-script `3.0.0b3`），直接依赖维护在 `pyproject.toml`。

## 使用

### 图形界面

**普通用户**：装好后直接从快捷方式启动，启动器会自动检查更新。

**开发者**：用手动建好的虚拟环境启动，注意**必须用虚拟环境里的 Python**：

```powershell
.\.venv\Scripts\python.exe main.py           # 正常启动
.\.venv\Scripts\python.exe main_debug.py     # 开发模式，带调试日志
```

> 直接敲 `python main.py` 会用系统 Python，依赖都装在 `.venv` 里，会报
> `ModuleNotFoundError: No module named 'ok'`。要么用上面的完整路径，要么先
> `.\.venv\Scripts\Activate.ps1` 激活虚拟环境。

界面里点选任务即可运行；任务的「演练模式」配置开启后只做识别与导航，
不会点「购买 / 分解 / 领取 / 发送」这类会改变游戏数据的按钮。

日志页只保留任务相关日志（框架噪音已过滤，单行超长会截断）；想看 ok-script 的完整日志，
先设 `$env:DNFM_VERBOSE_LOGS = "1"` 再启动。

左侧栏「游戏」「开发」分组下有几个自定义页面：

- **角色进度**：今天的日常进度看板——页头（日期 + 重置所有角色记录 + 刷新）、大号数字摘要卡
  （还剩几项 + 分段进度）、左边角色名单（圆形序号 + 完成数，默认滚到当前角色）、右边选中角色的
  五项明细（标题 + 原因 + 状态标签 + 重置当前角色记录）。数据来自 `configs/dnf_state.json`
  （跨天自动清零）；「重置所有角色记录」清空全部角色（带确认），选中角色时也可以只清这一个，
  点「打开进度表」可直接打开 `configs/char_progress.md`；选中角色的右上角还有「标记完成」，
  一次把五项记为已完成（带确认，只改进度表、不操作游戏，原因记作「手动标记完成」）。
- **角色设置**：给每个角色勾选要跑哪几项日常，点一下即保存到 `configs/character_daily.json`
  （按昵称保存）；顶部「按任务项批量」选一项后「全部勾选 / 全部取消」只动这一项（其它项保持
  不动），页头还有「全部勾选 / 全部取消 / 刷新」，五项全不勾 = 跳过这个角色。
- **显示设置**（开发）：把 Androws 游戏窗口调成常见 16:9 分辨率（1280x720 / 1366x768 / 1600x900 /
  1920x1080 / 2560x1440，下拉只列不超过「渲染分辨率」和「实测能铺满的最大画面」的档位），
  或点「贴合画面」按实测画面自动缩窗口（窗口最小化或被完全遮住时会提示先放到前台）。
  只改窗口大小，不改游戏内渲染分辨率；Androws 是管理员进程，
  本程序也要以管理员身份运行，界面里有「以管理员身份重启」按钮（需要 `pywin32`，随 ok-script 一起装）。
- **角色名单**（开发）：改名、增删、拖顺序——名单是所有页面的源头（批量任务的扫描顺序、
  「角色设置」的勾选行、「角色进度」的列表都来自它）。每行有「上移 / 下移 / 删除」，
  卡片右上角可以「新增角色」「恢复内置默认」，页头是「重新读取 / 保存」。保存后写在
  `configs/characters.json`（序号自动重排 1..N），并顺带把 `configs/character_daily.json` 里
  按昵称存的勾选跟着改名搬家、把 `configs/dnf_state.json` 里按序号存的进度按昵称重映射，
  所以改顺序不会让今天的进度错位。**保存后立刻重读名单**：其它页面（角色进度、角色设置）会被
  直接通知重建，正在运行的任务也是按最新名单匹配昵称，不需要重启软件。

界面整体换了一套 ok-bd2 风格的配色：`src/ui/style/` 里是配色 token（浅色/深色两套都覆盖）、QSS、
MiSans 字体（`assets/fonts/`，随仓库分发）和常用组件；`src/config.py` 在 Qt 应用建好后调用
`install_ui_style()` 装上，主色固定为 ok-bd2 的蓝（`#0F6CBD`）。

自定义页面（角色进度、角色设置、角色名单、显示设置）和库自带的页面（任务、日志、设置、通知、诊断）用同一套刻度，
所以切页时不会一会儿紧一会儿松：

- 间距只从 `src/ui/style/layout.py` 取，全部是 4 的倍数——页面块间距 `PAGE_GAP` 直接引用库的
  `PAGE_SPACING`（24），卡片内边距 `CARD_MARGINS`（20/16）、行内边距 `LIST_ROW_MARGINS`（20/9）、
  控件间距 `GAP_SM`/`GAP_MD` 等；页面里不再出现裸数字。
- 字号只由 `src/ui/style/qss.py` 的角色阶梯给（`display` 20/700 页面标题、`subtitle` 15/600 卡片标题、
  `strong` 13/600、`body`/`secondary` 13/12.5 正文、`caption` 12 说明），widget 里不写 `setFont`。
- 带横线的列表（角色进度明细、角色设置名单）跟库的 `SettingRow` 一样画：卡片左右不留白、行自己带
  20px 内边距，分隔线因此横跨整行、滚动条贴着卡片边缘。

### 命令行单任务

命令行的 Python 同样要用虚拟环境里的那个（下面用 `$py` 简写）：

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py tests\run_task.py mail          # 邮件
& $py tests\run_task.py shop          # 商城-特别关注
& $py tests\run_task.py shout         # 世界-喊话
& $py tests\run_task.py mystic        # 神秘商店
& $py tests\run_task.py dismantle     # 分解
& $py tests\run_task.py switch        # 切换-下个角色
& $py tests\run_task.py batch         # 批量-角色日常
```

设置环境变量 `DNFM_DRY_RUN=1` 等价于给所有任务打开演练模式：

```powershell
$env:DNFM_DRY_RUN = "1"; & ".\.venv\Scripts\python.exe" tests\run_task.py batch
```

> 图形界面开着时，ok-script 的单实例保护会拦住命令行任务；`tests/run_task.py`
> 已设置 `check_mutex = False`，仍建议先关掉界面再跑命令行。

## 角色名单

批量任务需要知道角色序号与名字，名单按以下顺序查找：

1. `configs/characters.override.json`（本地覆盖，优先级最高）
2. `configs/characters.json`（运行期目录，已在 .gitignore 中）
3. `assets/characters.json`（随仓库分发的默认名单）

格式与旧版 MAA 工程一致：

```json
{
  "total": 19,
  "characters": [
    { "index": 1, "name": "清浅酒洗涟漪" },
    { "index": 2, "name": "芙若芊芷茹芸" }
  ]
}
```

`index` 是 1 起的序号，名字用于和「挑战进度」面板里的昵称做匹配。
每日完成状态与进度表写在 `configs/dnf_state.json` 和 `configs/char_progress.md`（跨天自动重置）。

名单变了（增删角色、改名）重启程序即可：界面按最新名单显示，「角色设置」「角色进度」自动跟上。
勾选结果按**角色昵称**存在 `configs/character_daily.json`（`{"names": {"清浅酒洗涟漪": ["商城", …]}}`），
所以名单重排、插号都不会让勾选错位；首次运行会尝试从旧版任务配置里的 `NN.角色名` 迁移一次。
改名的角色等同于新角色（按五项全开），旧昵称的记录留在文件里但不再显示。

| 想改什么 | 位置 |
| --- | --- |
| 每个角色跑哪几项日常 | 「游戏 → 角色设置」页的复选框（存 `configs/character_daily.json`，按昵称保存） |
| 角色名单（姓名/序号） | `configs/characters.override.json` → `configs/characters.json` → `assets/characters.json` |

新出现的角色（名单里有、还没配置过）默认五项全开；不想跑就在「角色设置」里点掉，五项全不勾 = 跳过这个角色。

## 实现要点

- **纯 ADB**：`src/dnf/androws.py` 在 `src/config.py` 被导入时打补丁，把 ok-script 的
  `DeviceManager.adb` 指向探测到的 adb server（先设 `ADBUTILS_ADB_PATH` 为 Androws 自带 adb，
  避免版本不一致的 adb 顶掉它的 daemon），截图用 `exec-out screencap -p -d <display>`，
  点击/滑动/按键/输入统一带同一个 display id，并阻止 ok-script 杀 adb server。
  抓帧有 0.2 秒缓存：同一轮里多次 `refresh_frame()` 不会重复 screencap（1080p 一次约 0.5 秒）。
- **display id 自动探测**：游戏画面可能不在 ADB display 2 上（换分辨率/多开后会变）。
  `discover_display_id()` 按 `DNFM_DISPLAY_ID` 环境变量 → 上次成功的 id（`configs/display.json`）
  → `dumpsys display` 里的 displayId → 常见 id（2/3/1/4/0）逐个 `screencap` 验证：
  横屏且宽 ≥ 1000 才算命中。抓帧失败会自动重建 adb client 并重新探测一次。
- **adb 端口自动探测**：Androws 每次重启都可能换端口，`discover_port()` 按
  `DNFM_ADB_PORT` 环境变量 → 上次成功的端口（`configs/adb_port.json`）→ 常见端口
  （5038/5037/15118/5555）→ 本机所有监听端口 的顺序探测，用 adb 的 `host:version`
  握手确认、再用 `adb -P <port> devices` 挑出「有 `emulator-5554` 在线设备」的那个；
  一个都没有时才用 Androws 自带的 adb 在 5038 上拉起 daemon。运行中端口变了
  （模拟器重启）`do_screencap()` / `refresh_phones()` 会自动重新探测一次。
- **省电模式/锁屏自动唤醒**：Androws 的显示器休眠时，ADB 抓到的帧要么几乎全黑
  （均值约 2.6），要么停在带「省电模式 / 滑动关闭」提示的锁屏页（均值 12–15）。
  `ensure_awake()` 在每步开始和每轮循环检查：帧均值 ≤ 8 或 OCR 到省电提示文字，
  就发 `KEYCODE_WAKEUP` 再向右滑解锁；暗色判定阈值取 8 而不是 25，
  避免把地下城这类深色场景误判成锁屏（`POWER_SAVE_HINTS` 里的文字命中优先）。
- **坐标系**：所有 ROI 都是相对比例，模板与操作按当前帧尺寸缩放，`1360x762` 与 `1920x1080`
  都能直接跑；MAA 版的模板/ROI 以 `1300x768`（含顶部 40px Androws 工具栏）为基准，
  用 `box_maa()` / `box_rel()` 换算。`tests/build_templates.py` 会把 MAA 的模板 PNG
  放大 ≈1.0464 倍后写入 `assets/templates/<名字>_1360x762_<x>_<y>.png`。
- **识别优先用 OCR**：商城页签、按钮文字、神秘商店价格、角色名等都以 OCR 为准，
  模板只用于图标锚点，因为旧模板在不同分辨率/缩放下有偏移。
- **等待靠轮询**：点完按钮用 `wait_for()` 等「目标界面出现/消失」，命中立刻继续，
  不再写死 `sleep(1.8)`；同一帧内不重复抓图（0.2 秒缓存）。
- **神秘商店是购物车制**：每次刷新后游戏会把该轮金币商品自动勾进购物车，点右下角
  「购买」→ 弹窗「购买物品」→ 再点「购买」→ 「完成购买」弹窗点「确认」。
  所以任务只做两件事：**有「购买」按钮就结算，没有就点「免费 立即刷新」**；
  千万不要去点左边的商品卡（那是往购物车里加购，会把一堆东西一次买光）。
  刷新前还会读「每日免费刷新 x/5」兜底——OCR 常把「免费」读丢（「立即刷新」会读成「立服刷断」），
  按钮文字不可靠时按剩余次数判断；次数读不到、又什么都没做，会记「失败/跳过」而不是算完成。
- **日志只留有用的**：`src/dnf/log_noise.py` 给 ok-script 的 logger 挂过滤器，
  丢掉 FeatureSet/MainWindow geometry/adb_connect 之类的框架噪音，OCR 初始化只留首尾两行，
  单行超过 320 字符截断；`DNFM_VERBOSE_LOGS=1` 可关掉过滤（VERBOSE 模式下后续 `apply()`
  也不会把过滤器补回去，见 `log_noise._active`）。
- **分辨率自适应**：`check_resolution()` 接受任意 16:9 横屏，只有画面 < 960x540、
  竖屏或宽高比偏离 16:9 超过 6% 才拒绝启动任务，避免坐标错位后乱点。
- **批量以进度表为准**：`pending_targets()` 按名单顺序算「还有哪几项没 ✓」，只跑这些项；
  不再用 `guard` 保险丝和 `excluded` 集合（列表有限，每个角色最多跑一次）；
  逐屏找角色用 `scan_for_character()`（人数多时多滑几屏，最多 16 屏），切不到只记入「结果」不中断整批。
- **进商城更稳**：切角色后先 `wait_town_ready(8)` 等城镇顶栏渲染完整，入口最多重试 6 轮，
  每轮顺手关掉挡住顶栏的签到/活动弹窗；点不到会回城等界面重渲染再试。进商城后还要等
  `left_menu_ready()` 确认左侧页签栏画出来，再找「特别关注」（否则上滑只会把列表推走）；
  页签栏有回弹动画，点之前用 `stable_match()` 要求连续两帧位置一致，点完再用
  `is_special_follow()`（「总价格」/「累积积分」）确认，点错页签就退回商城首页重试，
  绝不在别的页签点「购买」。
- **窗口尺寸调整**：`src/dnf/game_window.py` 依次尝试 **pygetwindow → 两步 SetWindowPos →
  MoveWindow** 改 Androws 游戏窗口客户区（最大化/最小化先 restore），哪种先把客户区改成目标
  尺寸就算成功（±4px 校验，返回消息里写明用的哪种）。客户区 = 游戏画面 + 40px 工具栏
  （`GAME_TOOLBAR_HEIGHT`）；下拉档位受「渲染分辨率」和 `configs/game_window.json` 里实测能
  铺满的最大画面限制；抓画面用 `PrintWindow(PW_RENDERFULLCONTENT)`（DWM 合成窗口用它才不回
  黑图），失败退 `PW_CLIENTONLY`、再退屏幕拷贝（`CAPTUREBLT` 用 `0x40000000` 常量）；
  「贴合画面」跳过顶部工具栏、用灰度标准差切掉留白，并按 16:9 由高度推宽度（避免黑边/边框
  让宽度越量越窄）。Androws 是管理员进程，本程序需要以管理员身份运行才能改它的窗口。
- **界面风格**：`src/ui/style/` 一套 ok-bd2 配色（浅/深两套 token / QSS / MiSans 字体 /
  常用组件），`install_ui_style()` 在 QApplication 建好后调用；字体在 `assets/fonts/`，随仓库分发。
- **搜索区域必须显式传入**：ok-script 的 `find_one(name)` 不传 `box` 只在模板自身标注位置
  的极小范围内搜索，因此所有调用都通过 `DnfBaseTask.box_maa()` / `box_rel()` 传入区域。

## 测试

```powershell
.\run_tests.ps1                     # 只跑 tests/Test*.py 的离线单元测试
# 如果 PowerShell 禁止运行脚本（ExecutionPolicy），可以直接用：
& ".\.venv\Scripts\python.exe" -m unittest discover -s tests -p "Test*.py"

$py = ".\.venv\Scripts\python.exe"
& $py tests\probe_state.py          # 抓一帧，打印 is_town 与各模板得分（需要游戏在城镇）
& $py tests\probe_screen.py         # 抓一帧做全屏 OCR
& $py tests\debug_town.py           # 打印 is_town 每个判据的命中情况
& $py tests\build_templates.py      # 从 MAA 工程重新生成模板（需 D:\WorkSpace\MAA-Dnfm）
```

## 已知限制

- 只支持 Androws 模拟器的纯 ADB 模式；MuMu / 雷电 / Windows 窗口截图未适配。
- 分辨率不再是硬限制：模板与 ROI 都按相对比例换算，`1360x762` / `1920x1080` 等 16:9 横屏都能跑；
  只有画面太小（< 960x540）、竖屏或宽高比偏离 16:9 超过 6% 才会报错。
- 破坏性操作（购买、分解、领取、发送喊话）只在演练模式下验证到点击前一步，
  首次正式运行建议先逐个任务手动确认一遍。
- 商城的「特别关注」可买判定依赖 OCR 识别左下页签与右下「购买」按钮的位置与颜色。
- 「显示设置」只能改 Androws 游戏窗口大小，改不了游戏内渲染分辨率；窗口能显示的最大画面受渲染分辨率
  限制（下拉会自动过滤），且需要本程序以管理员身份运行（Androws 是管理员进程）。
- 界面配色跟随系统深浅色（浅/深两套 token 都换成了 ok-bd2 的色板），MiSans 字体随 `assets/fonts/` 分发。

## 打包与发布

发布走 PyAppify：**推一个 `v*` 标签就自动出包**，不需要本地装 Rust/MSVC 或 Python 打包工具。

```powershell
pwsh scripts\release.ps1 -Note "本次更改说明"   # 升版本 + 写 CHANGELOG + 提交 + 打 tag + 推送
```

推送后 `.github/workflows/build.yml` 在 `windows-latest` 上用
[ok-oldking/pyappify-action](https://github.com/ok-oldking/pyappify-action) 构建，产物挂到对应 Release：

| 产物 | 说明 |
| --- | --- |
| `ok-dnfm-win32-online-setup-<版本>.exe` | 在线安装器（只带 launcher，首启动拉代码与依赖） |
| `ok-dnfm-win32-release-setup-<版本>.exe` | 离线安装器（Python + 依赖全打包） |
| `ok-dnfm-win32-release-<版本>.zip` | 免安装包（解压跑 `ok-dnfm.cmd`） |

配置在 `pyappify.yml`：`git_url` 指向本仓库（launcher 靠它 clone 代码并自动更新），
`keep_releases: 5` 只保留最近 5 个版本的 tag。更新说明取自 `CHANGELOG.md`
（格式：`## <tag>` 起版本、`- ` 起条目）。

> 本地手动打包也可以用官方预编译启动器：把 [Releases](https://github.com/ok-oldking/pyappify/releases)
> 里的 `pyappify.exe` 放到仓库根（与 `pyappify.yml` 同级）双击，它会 clone 代码、下载 Python、
> 安装依赖并生成 `data/`；把 `pyappify.exe + pyappify.yml + data/` 一起分发即是离线全量包。

## 致谢

- [ok-script](https://github.com/ok-oldking/ok-script)
- [MaaFramework](https://github.com/MaaXYZ/MaaFramework)（原工程 `MAA-Dnfm` 的模板与流程来源）
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR)
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)

使用 ok-script 的项目需标注 [ok-script 官网](https://ok-script.com) 或
[GitHub 仓库](https://github.com/ok-oldking/ok-script)。

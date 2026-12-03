# ok-dnfm

[English](README_en.md) | 中文

《地下城与勇士：起源》（DNF 手游）的自动化助手，基于 [ok-script](https://github.com/ok-oldking/ok-script) 3.x 编写。
本项目是把旧版 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 工程 `MAA-Dnfm` 的功能任务用 ok-script 重新实现的结果：
截图与操作全部走 Androws 模拟器的 ADB（纯 ADB 模式，不依赖 Windows 窗口截图）。

## 功能任务

| 任务 | 说明 |
| --- | --- |
| 切换-下个角色 | 打开「挑战进度」面板，选中当前角色的下一行，点「开始游戏」切换角色 |
| 批量-角色日常 | 打开「挑战进度」面板，找「神秘商店」列为「可刷新」的角色，切换过去依次跑所选日常，直到没有可刷新角色 |
| 商城-特别关注 | 进商城 → 左下「特别关注」页签 → 有可买的就点「购买」（灰色=今天已买） |
| 世界-每日喊话 | 打开聊天面板 → 「世界」频道 → 喇叭还有次数就发一条喊话 |
| 邮件-角色邮件 | 打开邮箱 → 「角色邮件」页签 → 有未领取就「领取全部物品」 |
| 刷新-神秘商店 | 城镇「冒险」→「神秘商店」→ 右侧有「购买」就结算，没有就点「免费 立即刷新」，直到免费次数用完 |
| 分解-装备分解 | 城镇「背包」→「分解」→ 分解装备，含确认弹窗与「获得道具」收尾 |

所有任务都从城镇界面开始，结束后默认回到城镇。每个任务逐步「在哪识别、点了什么、怎么算成功」
的详细流程见 **[docs/task-flows.md](docs/task-flows.md)**。批量任务里每个角色跑哪几项是单独勾选的
（「批量-角色日常」的配置页按角色名单列出 `01.清浅酒洗涟漪`、`02.芙若芊芷茹芸`… 每行五个复选框：
商城 / 喊话 / 邮件 / 神秘 / 分解），执行顺序固定为 商城 → 喊话 → 邮件 → 神秘 → 分解；
某一行全部取消勾选 = 跳过这个角色；名单里还没配置过的角色按五项全开处理。

批量任务**没有数量上限**：只要「挑战进度」里还有角色的「神秘商店」显示「可刷新」，就会一直处理下去，
想中途停下点界面上的停止（或按 `F9`）即可。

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

## 安装

**最简单**：双击 `安装.cmd`，它会创建 `.venv`、升级 pip、安装依赖并自检。

手动安装等价于：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --index-url https://pypi.org/simple/ --upgrade pip
python -m pip install --index-url https://pypi.org/simple/ --no-deps --upgrade -r requirements.txt
```

`requirements.txt` 是 Qt profile 的锁定文件（ok-script `3.0.0b3`），直接依赖维护在 `pyproject.toml`。

## 使用

### 图形界面

**最简单**：双击 `启动.cmd`（无控制台窗口）。想看日志就双击 `启动-调试.cmd`。

也可以手动启动，注意**必须用虚拟环境里的 Python**：

```powershell
.\.venv\Scripts\python.exe main.py           # 正常启动
.\.venv\Scripts\python.exe main_debug.py     # 开发模式，带调试日志
```

> 直接敲 `python main.py` 会用系统 Python，依赖都装在 `.venv` 里，会报
> `ModuleNotFoundError: No module named 'ok'`。要么用上面的完整路径，要么先
> `.\.venv\Scripts\Activate.ps1` 激活虚拟环境。

界面里点选任务即可运行；任务的「dry run」配置开启后只做识别与导航，
不会点「购买 / 分解 / 领取 / 发送」这类会改变游戏数据的按钮。

日志页只保留任务相关日志（框架噪音已过滤，单行超长会截断）；想看 ok-script 的完整日志，
先设 `$env:DNFM_VERBOSE_LOGS = "1"` 再启动。

左侧栏「游戏 → 角色进度」是一张只读的进度表：按角色名单列出今天五项日常的完成情况
（✓ 完成 / ✗ 失败或跳过 / — 今天还没跑，当前角色带 ▶ 标记），点「刷新」重新读取
`configs/dnf_state.json`，点「打开进度表」直接打开 `configs/char_progress.md`。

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

名单变了（增删角色、改名）重启程序即可：启动时会按最新名单补齐每个角色一组的勾选项，
名单里不存在的旧编号条目会自动清掉。相关配置有两处：

| 想改什么 | 位置 |
| --- | --- |
| 每个角色跑哪几项日常 | 「批量-角色日常」配置页的复选框（存 `configs/DnfBatchDailyTask.json`） |
| 角色名单（姓名/序号） | `configs/characters.override.json` → `configs/characters.json` → `assets/characters.json` |

新出现的角色（名单里有、配置页里还没这一行）默认五项全开；不想跑就把对应的复选框点掉，
全部点掉表示跳过这个角色。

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
- **日志只留有用的**：`src/dnf/log_noise.py` 给 ok-script 的 logger 挂过滤器，
  丢掉 FeatureSet/MainWindow geometry/adb_connect 之类的框架噪音，OCR 初始化只留首尾两行，
  单行超过 320 字符截断；`DNFM_VERBOSE_LOGS=1` 可关掉过滤。
- **分辨率自适应**：`check_resolution()` 接受任意 16:9 横屏，只有画面 < 960x540、
  竖屏或宽高比偏离 16:9 超过 6% 才拒绝启动任务，避免坐标错位后乱点。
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

## 打包（免安装便携版）

已经打好的包：`dist/ok-dnfm-win32-portable.zip`（约 250 MB），解压后双击
`ok-dnfm.cmd` 即可运行，**目标机器不需要装 Python**：

```
ok-dnfm-portable/
  runtime/            内置 Python 3.12 + 全部依赖
  app/                程序本体（src、assets/templates、icons、i18n）
  ok-dnfm.cmd         正常启动（无控制台）
  ok-dnfm-debug.cmd   带控制台启动，出错能看到堆栈
  使用说明.txt
```

重新打包的办法（在本仓库根目录）：

1. 准备一个干净目录，只放运行需要的文件：
   `main.py`、`requirements.txt`、`assets/`、`icons/`、`i18n/`、`src/`；
2. 复制一份 CPython 3.12 解释器作为 `runtime/`（只需
   `python.exe`/`pythonw.exe`/`python3.dll`/`python312.dll`/`vcruntime140*.dll`、
   `DLLs/`、`Lib/` 去掉 `site-packages`/`test`/`idlelib`/`tkinter`/`ensurepip`、
   `Lib/site-packages/pip`）；
3. `runtime\python.exe -m pip install --no-deps -r app\requirements.txt`；
4. 写好 `ok-dnfm.cmd` 后用 zip/7z 打包。

> 想走 PyAppify 的正式安装包（`setup.exe`，带自动更新），仓库里已附 `pyappify.yml`：
> 推送到 GitHub 打 `v*` 标签，用
> [ok-oldking/pyappify-action](https://github.com/ok-oldking/pyappify-action) 构建即可。
> 本地构建该 launcher 需要 Rust + MSVC 工具链（因为它要现场编译 launcher），
> 所以便携版没有走这条路。

## 致谢

- [ok-script](https://github.com/ok-oldking/ok-script)
- [MaaFramework](https://github.com/MaaXYZ/MaaFramework)（原工程 `MAA-Dnfm` 的模板与流程来源）
- [OnnxOCR](https://github.com/ok-oldking/OnnxOCR)
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)

使用 ok-script 的项目需标注 [ok-script 官网](https://ok-script.com) 或
[GitHub 仓库](https://github.com/ok-oldking/ok-script)。

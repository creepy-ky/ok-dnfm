# 任务流程详解

本文按任务拆解 `src/tasks/` 下的实际执行流程：从「在哪开始识别」到「点了哪几个按钮」、
「怎么判定成功/失败」以及「失败后进度表记什么」。写代码或排查问题前先看这里，
改流程时请同步更新本文（README 的「实现要点」只放结论，细节以本文为准）。

对应代码版本：v1.5 系列（2026-12）。代码位置一律用「文件:行号」标注，行号会随改动漂移，
以函数名为准。

---

## 1. 通用机制

### 1.1 每个任务都长这样

所有任务都继承 `src/tasks/DnfBaseTask.py` 的 `DnfBaseTask`，`run()` 的形状固定：

```
ensure_game_ready()          # 等模拟器/游戏就绪，唤醒屏幕，确保在城镇或能回到城镇
  ├─ 主流程（各任务自己实现，每一步都可 check_stop）
  └─ finally: ensure_return_to_town() + finish()   # 收尾回城（停止时跳过）
```

`ensure_game_ready()`（`src/tasks/DnfBaseTask.py:178`）内部：

1. 轮询等待一帧能抓到的画面（默认 20 秒）；
2. `ensure_awake()`：画面几乎全黑（均值 ≤ 8）或 OCR 到「省电模式 / 滑动关闭」提示时，
   发 `KEYCODE_WAKEUP` 并向右滑解锁，最多 3 次；
3. 如果当前不在城镇，调用 `ensure_return_to_town()` 退回城镇。

### 1.2 界面识别：OCR 优先、模板只当图标锚点

- 文字类判断（页签名、按钮名、价格、角色名）一律用 OCR：`ocr_match(text, box=...)`
  返回第一个命中的文本块（`Found`，带 `center()`）；`ocr_texts(roi)` 一次拿回整个区域的文本列表。
- 图标类锚点才用模板：`find_tpl(name, box=..., threshold=...)`，模板在
  `assets/templates/<名字>_<宽>x<高>_<x>_<y>.png`。
- **所有搜索都必须显式传 `box`**：ok-script 的 `find_one()` 不传 `box` 时只在模板自己标注的
  极小范围内搜索，等于没搜。统一用 `box_rel((x, y, w, h))`（相对比例，随分辨率缩放）
  或 `box_maa(x, y, w, h)`（MAA 1300x768 基准坐标，自动换算到当前帧）。

### 1.3 等待：轮询代替固定 sleep

- 点击用 `click_found(found, '中文标签', after_sleep=...)`：日志里会写出「点了什么、在哪」，
  方便事后对日志。
- 「点完等界面出现」用 `wait_for(getter, timeout=..., interval=0.2)`，命中立刻返回；
  不要写死 `sleep(1.8)`。
- 可滚动列表（商城页签栏等）有回弹动画，滑动后第一帧的坐标可能差一整行：点这种列表项前用
  `stable_match(match, roi, tries=3, tolerance=0.02, settle=0.35)`，连续两次命中位置偏差在
  画面 2% 以内才返回，避免点进隔壁页签。
- 界面的关闭/出现判断都基于「当前帧」，同一帧内不要反复 `refresh_frame()`。

### 1.4 停止（F9 / 界面停止按钮）

- `check_stop()` 在任务的关键节点轮询停止请求，命中就抛 `TaskDisabledException`。
- 子任务把该异常原样向上抛，不吞掉；批量任务捕获后记录「已停止（已处理 N 个角色）」再抛。
- `finish()` 检测到停止请求时**不执行**「返回城镇」，把收尾留给框架（否则用户会觉得停不下来）。

### 1.5 演练模式（dry run）

- 全局：环境变量 `DNFM_DRY_RUN=1`；单个任务：任务配置页的「演练模式」勾选项
  （配置键就叫 `演练模式`，随界面语言翻译成 "dry run"）。
- 演练时任务照常识别和导航，但**不点**「购买 / 分解 / 领取 / 发送」这类改变游戏数据的按钮：
  - 商城：只记录「购买按钮可点」；
  - 神秘商店：只记录购物车消耗，不结算、不刷新；
  - 邮件：只记录未领取数量；
  - 喊话：不发送；
  - 分解：只验证到分解页，不点「分解」；
  - 批量：只列出每个角色要跑哪几项，不切换角色（`DNFM_DRY_SWITCH=1` 可连切换一起演练）。

### 1.6 结束收尾

`finish()`（`src/tasks/DnfBaseTask.py:661`）：任务配置 `任务结束返回城镇` 为真（默认）
且没有停止请求时，`ensure_return_to_town(3)` 回到城镇；回不去只警告、不判失败。

关面板（`close_panel()`）先点左上返回箭头，最多点 2 次；界面标题还没变说明中间压着确认弹窗，
再按一次返回键兜底（`press_back()`），不再多做无用工。

### 1.7 分辨率与 ADB display id

- 帧尺寸不再固定：`check_resolution()` 接受任意 16:9 横屏（实测 `1360x762`、`1920x1080`），
  只有画面 < 960x540、竖屏或宽高比偏离 16:9 超过 6% 才报错。
- 所有 ROI 都是相对比例；MAA 模板坐标通过 `box_maa()` 换算。
- 画面所在的 ADB display id 自动探测（`src/dnf/androws.py` 的 `discover_display_id()`）：
  `DNFM_DISPLAY_ID` 环境变量 → `configs/display.json` 记忆 → `dumpsys display` 里的
  displayId → 常见 id（2/3/1/4/0）逐个抓帧验证「横屏且宽 ≥ 1000」。
  抓帧、点击、滑动、按键、输入统一使用 `display_for_input()`；端口探测见 README。

### 1.8 日志过滤

`src/dnf/log_noise.py` 给 `logging.getLogger("ok")` 的所有 handler 挂 `NoiseFilter`：

- 丢掉框架噪音（FeatureSet / MainWindow geometry / adb_connect already connected / TaskExecutor:start execute 等）；
- OCR 初始化只保留首尾两行；
- 单行超过 320 字符截断；
- `DNFM_VERBOSE_LOGS=1` 可关掉过滤，看框架完整日志。注意过滤器一旦按 VERBOSE 方式装上，
  后续 `apply()` 也不会再把它补回 handler（`log_noise._active`），否则任务初始化时会「偷偷」恢复过滤。

### 1.9 显示设置：游戏窗口尺寸（`src/dnf/game_window.py`）

Androws 的虚拟屏分辨率存在它自己的加密配置里，adb 的 `wm size` 改不动；但「地下城与勇士：起源」
是普通 Windows 窗口，界面「游戏 → 显示设置」通过改窗口尺寸间接调游戏画面：

- 窗口客户区 = 游戏画面 + Androws 顶部工具栏 `GAME_TOOLBAR_HEIGHT = 40` 像素，
  `client_target_size()` / `game_view_size()` 负责加减这 40px，否则画面会被裁掉一条；
- 下拉档位来自 `androws.GAME_SIZES`（1280x720 / 1366x768 / 1600x900 / 1920x1080 / 2560x1440），
  再用 `effective_limit()` 取「渲染分辨率」与「实测能铺满的最大画面（`configs/game_window.json`）」
  中较小的那个过滤，避免选了更大的档位只得留白；
- `resize_game_window()` 按 **pygetwindow → 两步 SetWindowPos → MoveWindow** 依次尝试，
  谁先把客户区改成目标尺寸就算成功，返回消息里写明哪种策略生效：
  - 最大化/最小化状态下改尺寸不生效，`_restore_if_needed()` 用 `GetWindowPlacement` 判断后先 `SW_RESTORE`；
  - pygetwindow 的 `resizeTo` 内部同样走 SetWindowPos，但会先 restore，部分窗口只吃这一套；
  - 两步 SetWindowPos 先差 1px 再落目标尺寸，逼 Androws 重新排版一次；
  - 每种策略后都等 `_wait_client_size()`（±4px，最多 1s）确认，失败换下一种；
- 「贴合画面」= `fit_window_to_content()`：先拒绝最小化的窗口（提示先还原），再用
  `capture_client()` 抓客户区——`PrintWindow` 先试 `PW_RENDERFULLCONTENT`（2，DWM 合成窗口
  用它才不回黑图），失败退回 `PW_CLIENTONLY`（1），再失败才屏幕拷贝（`BitBlt` 的
  `CAPTUREBLT` 在 win32con 没有，用 `_captureblt()` 给 0x40000000）；`content_bbox()` 用每行/
  每列灰度标准差切掉留白，`skip_top=GAME_TOOLBAR_HEIGHT` 跳过一直有内容的工具栏；量到的
  高度按 **16:9 推宽度**（竖边黑边和窗口边框会让直接量到的宽度偏小，越缩越窄），再缩窗口；
  窗口被别的程序完全遮住时提示「把游戏窗口放到前台再试」；
- Androws.exe 是管理员进程，本程序也必须以管理员身份运行，否则窗口 API 报错误 5（UIPI）；
  界面提示并提供「以管理员身份重启」（`ShellExecuteW("runas")`，UAC 取消算失败）；
- 只改窗口大小，**不改游戏内渲染分辨率**；顶部设备栏显示的分辨率要等 ok-script 刷新设备后才更新。

---

## 2. 进度与状态

### 2.1 状态文件

`configs/dnf_state.json`（`src/dnf/daily_state.py`）：

```json
{
  "date": "2026-12-04",
  "current": 3,
  "chars": {
    "3": {"shop": true, "shop_reason": "今天已购买", "shout": true, "shout_reason": "已发送喊话"}
  }
}
```

- `KINDS = ('shop', 'shout', 'mail', 'mystic', 'dismantle')` 就是五项日常的顺序；
- `current` 是「当前角色」的名单序号，批量切换前写入；
- 跨天自动清空 `chars`（`load_state()` 发现 `date` 不是今天就重建）；
- 界面「角色进度」页页头的「重置所有角色记录」清空所有角色的今日记录（`reset_all_characters()`，
  保留当前角色指针）；右侧明细卡的「重置当前角色记录」只清选中角色的这五项
  （`reset_character()`），两个都要二次确认。

`configs/character_daily.json`（同模块）存「每个角色要跑哪几项」：

```json
{ "names": { "清浅酒洗涟漪": ["商城", "喊话", "邮件", "神秘", "分解"] }, "updated": "2026-12-04" }
```

- **按角色昵称**保存，不是按名单序号，所以名单重排/插号不会让勾选错位；
- 一项都不勾 = 跳过这个角色；没出现过的角色按五项全开；
- 界面「角色设置」页顶部是「按任务项批量」：选一项任务后点「全部勾选 / 全部取消」，
  只动这一项（`set_label_for_all_characters()`），其它项保持不动；
- 首次启动会尝试从旧的「批量-角色日常」配置 `configs/DnfBatchDailyTask.json`
  里的 `NN.角色名: [...]` 迁移一次（`_migrate_daily_choices()`）。

### 2.2 三种结果

| 结果 | 含义 | 进度表符号 |
| --- | --- | --- |
| `mark_done(kind, reason)` | 今天这件事已完成（含「本来就没得做」，如邮件 0/101、分解没有装备） | ✓ |
| `mark_skipped(kind, reason)` | 今天需要做但没做成（没能进入界面、点了没反应） | ✗ |
| 未写入 | 还没跑过 | — |

`reason` 会写进 `dnf_state.json` 与 `configs/char_progress.md`（给用户看的 Markdown 表格），
GUI「游戏 → 角色进度」页读的就是同一份数据。

### 2.3 完成即完成，不在同一轮里重试

`mark_done` 后同一角色当天不会再跑这一项：批量任务先算 `pending_choices_for(index)`，
把进度表里已经是 ✓ 的项过滤掉，只补剩下的；五项都 ✓ 的角色整个跳过。所以中途停掉再跑，
会接着上次的进度往下走，不会从头重跑（单任务仍然可以直接跑，不看进度）。

---

## 3. 任务：切换-下个角色（`dnf_char.py` 的 `DnfSwitchCharacterTask`）

目标：把游戏切到「挑战进度」里当前角色（带 ▶ 的那行）的下一行。

```
入城镇 → 点「选角」打开挑战进度面板
  → 逐屏扫描行（最多 8 屏，向下滑，滑到底停）
  → 找第一行「神秘商店」列为「可刷新」、且名字不在 exclude 里的角色
  → 点该行（x=0.30 避开右侧数值列）→ 点「开始游戏」
  → 等灰色按钮/等待进城镇（最多 45 秒）→ wait_town_ready（最多约 20 秒）
```

关键判断：

- **面板身份**：`is_char_panel()` 要求 OCR 到「挑战进度」或「开始游戏」。
- **开面板按钮**：优先 OCR「选角」，退到 `select_char_btn` 模板（0.55）。
- **行扫描** `scan_rows()`：只在 `MYSTIC_COLUMN_ROI`（右侧神秘商店列）OCR 状态
  （「可刷新」/ 倒计时 `\d{1,2}:\d{2}:\d{2}`），行中心必须在列表区上下 3% 内
  （太靠边的滚动截断行不算），相同 y（25 像素内）去重；名字从 `NAME_COLUMN_ROI` 取，
  用 `NAME_NOISE`（套装/级/每日/每周）过滤，并优先匹配名单里的昵称。
- **名字 → 名单序号** `match_roster_index()`：去掉非汉字后用
  `difflib.SequenceMatcher` 比相似度，≥ 0.6 才算命中；仍认不出时用「上一行序号 ±1」按
  列表顺序补齐（`fill_row_indices()`）。
- **点行**：`click_relative(0.30, y)`，因为右侧数值列（抗魔值）不可点。
- **「开始游戏」灰色** = 该行就是当前角色：`is_gray_button()` 用色度 < 30 且亮度 20–130 判断，
  这种情况直接关面板返回。
- **滚动**：在列表区内从 y=0.80 滑到 0.58（步长小于一屏），不要点面板左右两边的 ‹ ›
  （那是页签列切换）。
- 等不到城镇 → 任务失败，由批量任务决定是否排除该角色。

---

## 4. 任务：批量-角色日常（`DnfBatchDailyTask`）

这是唯一会「跑很久」的任务，也是唯一会改其他任务进度的任务。

### 4.1 勾选从哪来（「游戏 → 角色设置」页）

每个角色要跑哪几项不再放在任务配置页，而是独立页面「角色设置」，点复选框即写
`configs/character_daily.json`（按昵称保存，见 2.1）。批量任务只读这份数据：

- `daily_choices_for(index)` → `daily_state.daily_labels_for(index)`：没配置过 = 五项全开；
- 复选框全不勾 = 该角色跳过（`pending_choices_for()` 返回空）；
- 「全部勾选 / 全部取消 / 刷新」三个按钮批量写同一份文件；名单变了只影响显示，不影响已存勾选。

### 4.2 主循环

```
ensure_game_ready()
targets = pending_targets()        # 按名单顺序：还有未完成项的角色（含要补的 choices）
if not targets: 直接返回成功（"今天的日常都已经完成"）
for target in targets:
    check_stop()
    if dry_run 且 DNFM_DRY_SWITCH != '1': 只记录要跑哪几项，不切换
    switch_to_character(target)    # 见 4.4
    if 切不到: skipped.append(角色)；continue（下次再跑会接着补）
    set_current_index(序号)
    processed += 1
    run_daily_for_character(target['choices'])   # 只跑未完成的项
info_set('结果', '批量日常结束（跑了 N 个角色，切不到的 M 个：…）')
finally: write_progress_markdown() + finish()
```

不再有 `guard` 保险丝和 `excluded` 集合：`targets` 是启动时按进度表算好的有限列表，
每个角色最多跑一次，跑完就结束；「可刷新」只用于「切换-下个角色」，与批量无关。

### 4.3 单个角色的日常（`run_daily_for_character()`）

- 只跑 `target['choices']`（进度表里还没 ✓ 的项），顺序仍固定 `DAILY_CHOICES`：商城 → 喊话 → 邮件 → 神秘 → 分解。
- 每个子任务用 `run_child_task()` 跑（临时替换 `info`，避免不同任务共用状态）；
  演练模式下临时设 `DNFM_DRY_RUN=1`，跑完还原。
- 子任务返回 False → `mark_skipped(该 kind, '任务未成功完成')`，继续下一项；
- 抛 `TaskDisabledException` → 原样抛出（用户在停止，整个批量一起停）；
- 其他异常 → `mark_skipped(该 kind, f'失败：{错误}')`，继续下一项。

### 4.4 切到某个角色（`switch_to_character()`）

```
open_char_panel() → scan_for_character(index, name)   # 逐屏往下滑找名单里的这一行
  找不到 → close_char_panel() 重开面板再找一遍（面板可能停在上次滑到的位置）
  → click_row(0.30, y) → tap_start_game() → wait_town()
```

`scan_for_character()` 最多滑 `min(16, max(3, 名单人数 // 3 + 2))` 屏（人数多时多滑几屏，
但不超过 16）；行的序号用 OCR 昵称模糊匹配（`match_roster_index`，相似度 ≥ 0.6），
匹配不上再按昵称原文兜底；某一屏和上一屏名字完全一样就认为到底了。

### 4.5 停止与兜底

- 用户停止 → 记录「已停止（已跑 N 个角色）」后抛给框架，finally 里写进度表；
- 切不到的角色不会让整批失败：记进 `skipped` 继续下一个，最后在「结果」里列出；
- 进度表是唯一真相：这次没跑完的项仍是 —/✗，下次运行会自动补。

---

## 5. 任务：商城-特别关注（`dnf_shop.py`）

判定规则（与 MAA 版一致，见文件头注释）：

| 右下「购买」按钮状态 | 结论 |
| --- | --- |
| 灰色 | 今天已经买过 → 完成 |
| 可点 | 点「购买」→ 弹窗点「确认」→ 完成 |
| 没有按钮但弹「暂时没有可以购买的特别关注道具」 | 完成 |

流程：

```
ensure_game_ready()
 → 不在城镇先回城；再 wait_town_ready(timeout=8) 等顶栏画完整（切角色后城镇 UI 可能还没渲染）
 → ensure_mall_open()  最多 4 次: 已在商城→过; 活动弹窗→ESC; 不在城镇→回城; 点右上「商城」
 → open_special_follow(): 左侧 OCR「特别关注」，没有就上滑页签栏（最多 4 次；
   页签栏还没渲染出来时先等它渲染，不滑——滑了会把列表推走反而更找不到）
      点开前用 stable_match() 要求连续两帧同一位置（页签栏有回弹动画，第一帧坐标可能差一整行，
      直接点会点进隔壁「充值」）；点完用 is_special_follow() 确认，不是就 back_to_mall_home() 重试
 → buy_or_done(): 先 is_special_follow() 二次确认（不在特别关注页绝不点购买）
   → detect_buy_button() → 灰/可点判定 → 点购买后 wait_for(确认弹窗, 3s)
 → 成功 mark_done 并 info_set('结果')；失败 mark_skipped
finally: finish()
```

细节：

- `tap_mall_entry()` 最多 6 轮，每轮都做「关活动弹窗 → 窄 ROI OCR → 整条顶栏两个更宽 ROI →
  `mall_entry` 模板 0.55 → 整条顶栏低阈值 0.45」，每次间隔 0.8s；点不到会截图留档；
- 顶栏被「每日签到/活动」弹窗挡住时，先用 `is_event_modal()` 判断并 `dismiss_event_modal()` 关掉；
- `ensure_mall_open()` 在入口找不到且还有重试次数时，回城镇 `wait_town_ready(6)` 再试，
  让界面重新渲染；进商城后还会 `wait_for(left_menu_ready, 3s)` 等左侧页签栏画出来；
- `stable_match(match, roi, tries=3, tolerance=0.02, settle=0.35)`：连续两次 OCR 命中位置偏差
  在画面 2% 以内才算稳定，返回稳定的 Box（最多 3 次尝试，最后退回最后一次命中）；
- `is_special_follow()` 用「特别关注」页独有的文字判断：底部结算条的「总价格」
  （`(0.05, 0.78, 0.60, 0.22)`）或右上「累积积分」（`(0.45, 0.05, 0.55, 0.14)`；
  不用「商品名称」——商城首页的搜索框也写着它）；
- 点错页签时 `back_to_mall_home()` 点 `PANEL_BACK_XY` 退回商城首页；一步退到城镇就重新
  `ensure_mall_open()`，否则等 `is_mall()` 恢复；
- 活动弹窗用 `KEYCODE_ESCAPE` 关闭（display id 会用 `display_for_input()`）；
- 「购买」灰色判定只有色度 < 30 且亮度 20–130：商店界面是亮色，灰色按钮几乎无饱和；
- 「确认」按钮要求中心 x > 画宽 45%，避开左边「取消」；
- 空提示区域 `EMPTY_TIP_ROI` 命中「暂时没有 / 没有可以购买」也算完成。

---

## 6. 任务：世界-每日喊话（`dnf_shout.py`）

目标：在世界频道把今天的喇叭用掉（至少发一条）。

```
ensure_game_ready() → 不在城镇先回城
→ open_chat(): 最多 4 次；先 OCR/模板点聊天条并 wait_chat_open(2s)，
   再按 CHAT_ENTRY_POINTS 四个固定点试；点歪了回城重试
→ select_world_tab(): 页签列 OCR「世界」
→ 读喇叭状态 shout_remaining_kind(): shout_pending 模板=还有次数 / shout_done=用完
   done → mark_done('喇叭次数已用完')
→ 发送: 点输入框 → 输入 '1' → 回车收输入法 → 校验输入框里真的有字
   （占位「请输入消息」不算；没提交就点 IME 的「确定」再校验）
   → find_send_button()（OCR「发送」→ send_btn 模板 → 底部小区域）
   → 点发送 → wait_shout_sent()（6 次轮询：toast「使用了喇叭」/「次数已用完」/ 输入框被清空）
   → 失败重试最多 3 次
→ close_chat(); ensure_return_to_town(3)
```

细节：

- 喊话内容固定为 `SHOUT_TEXT = '1'`，避免敏感词；
- 输入法回车可能只是「确认候选词」，所以必须校验输入框内容，不能点完就发；
- 关闭聊天优先 `chat_close` 模板 / OCR「×」，都没有才按返回键。

---

## 7. 任务：邮件-角色邮件（`dnf_mail.py`）

目标：把「角色邮件」页签里未领取的邮件领掉；`0/101` 视为已完成。

```
ensure_game_ready() → 不在城镇先回城
→ open_mailbox(): mailbox_entry 模板(0.75) 或 OCR「邮箱」→ wait_until(mail_ui_visible, 5s)
→ claim_character_mail() 最多 3 轮:
     char_mail_count() 读「N/101」
     N==0 或中间出现「未收到邮件」→ mark_done(mail, ...)
     点「领取全部物品」→ 点「确认」→ 再读计数
     0/101 → mark_done；弹「没有可领取/暂无可领取」→ mark_done
     仍非空 → 下一轮；3 轮后仍失败 → mark_skipped
→ close_mailbox(); finish()
```

细节：

- 计数解析 `_COUNT_RE = r'(\d+)\s*/\s*101'`，先找「角色邮件」标签再在该标签附近取数字，
  排除「冒险团邮件 / 官方邮件」两行（y 距离 ±70 内才算同一行）；
- 领取按钮：claim_all 模板（0.45）→ OCR「领取全部物品 / 领取全部 / 领取」→
  最后固定点 (0.522, 0.928)；
- 确认按钮：claim_confirm 模板 / OCR「确认」，6 × 0.4s 内没出现就继续下一轮；
- 演练模式只记录未领取数量，不点领取。

---

## 8. 任务：刷新-神秘商店（`dnf_mystic.py`）

**核心机制：购物车制。** 每次刷新后，游戏会把该轮金币商品自动勾进右下角购物车；
点「购买」→ 弹窗「购买物品 / 确定要购买 N 个物品吗？」→ 再点「购买」。
所以任务只做两件事：**有「购买」按钮就结算，没有就点「免费 立即刷新」**；
**绝不能点左边的商品卡**（那是加购，会把一堆东西一次买光）。

```
ensure_game_ready() → 不在城镇先回城
→ open_mystic_shop() 最多 3 次:
     adventure_entry 模板(0.85) 或 OCR「冒险」
     → menu_mystic_shop 模板(0.80) 或 OCR「神秘商店」
     → 10 × 0.6s 轮询：先 is_mystic_shop()，再要求「免费次数可读」或「刷新按钮有字」才算真进店
       （只看到左上角标题时底部按钮还没渲染，误判会导致后面「不再免费」直接停）
→ refresh_and_buy() 循环（最多 limit*2+4 轮，limit 默认 5）:
     有「购买」按钮 → buy_current_cart()（演练模式只记录）→ finish_purchase()
     没有「购买」且免费次数 > 0 → tap_free_refresh()
     免费次数为 0 或达到上限 → 停
→ 成功 mark_done('刷新 N 次，购买 M 次[，剩余免费 K]')；进不去 mark_skipped；
  一次没刷新也没购买、又读不到免费次数 → mark_skipped('没读到免费刷新次数，未刷新也未购买')，不记完成
finally: finish()
```

细节：

- 免费次数计数器：`COUNTER_RE = (\d+)\s*/\s*(\d+)`，在读到的列表里排除「总数 50」的每周计数，
  取「当前/上限」；`_free_counter(tries=2)` 读不到会等 0.4s 重读，仍读不到返回 `None`。
- `refresh_is_free()`：按钮文字里有没有「免费」；读不到文字时返回 `None`（不知道）。
- `tap_refresh()` 因此不只看按钮文字：文字没有「免费」时，用「每日免费刷新 x/5」的剩余次数兜底
  （OCR 常把「免费」读丢，实测「立即刷新」会读成「立服刷断」），剩余次数 > 0 就继续刷。
- 购买结算 `finish_purchase()`：最多 8 次；出现「金币不足 / 无法购买 / 已达上限」等失败提示时
  点确认并放弃；出现「确认 / 确定」就点；购买按钮消失 = 结算完成。
- 购买后弹「购买物品」找不到「购买」按钮时，尝试关闭弹窗，避免卡死。
- 演练模式不点购买、不刷新（否则会真的消耗免费次数）。

---

## 9. 任务：分解-装备分解（`dnf_dismantle.py`）

### 9.1 界面识别（按标题判断，不按坐标猜）

- `current_panel_title()`：一次 OCR 取左上角标题区，区分「普通标题」（背包/分解）与弹窗标题；
- `is_backpack()` 要求标题是「背包」；`in_backpack()` 用标题校验，避免把城镇三个橙色按钮误判；
- `open_backpack()`：城镇「背包」入口（backpack_entry 模板 / OCR「背包」）→ 等标题变「背包」；
- `open_dismantle_panel(entry)`：点背包里的「分解」标签 → 等标题变「分解」→ 返回「分解」按钮位置。

### 9.2 确认弹窗（新的快速实现）

旧版用「固定 sleep + 全屏 OCR」查确认按钮，慢且容易点错。现在：

- `CONFIRM_BTN_ROI = (0.36, 0.55, 0.30, 0.42)`：一条窄区域，只 OCR「分解」按钮，
  一次约 50ms；
- `confirm_layers(timeout=20, quiet=0.9)` 边轮询边点，返回三种结果：
  - `'done'`：点到了确认按钮，随后出现「获得道具」类弹窗并点掉；
  - `'nothing'`：`NO_ITEMS_ROI` 出现「没有可选择」→ 没有可分解装备；
  - `'unknown'`：超时也没弹确认 → 记失败并截图。

### 9.3 主流程（可续跑、可重复）

```
ensure_game_ready() → check_stop()
若当前标题已是「分解」→ 直接用当前「分解」按钮（上次中断留下的界面）
否则 打开背包 → 打开分解页（拿不到按钮就 mark_skipped 返回）
点「分解」→ confirm_layers():
    done    → mark_done('分解完成')
    nothing → mark_done('没有可分解的装备')   # 和「邮件 0/101 即完成」一致
    unknown → mark_skipped('点了「分解」但没有出现确认弹窗')
finally: ensure_return_to_town(4) + finish()
```

- 重复运行安全：停在分解页会直接续跑；没有装备也算完成，不会因为空背包一直失败；
- 演练模式：只验证到分解页（`tap_dismantle` 返回 False 且 `dry_run` 时视为成功），不点分解。

---

## 10. 任务：刷图-自动刷本（`dnf_dungeon.py`）

```text
run():
  ensure_game_ready()
  读城镇疲劳：0 → 直接结束（「疲劳为 0，未刷图」）
  loop:
    从城镇：open_commission() → open_daily_tab() → open_dungeon_group()
            → select_dungeon(目标副本) → select_difficulty(难度)
            读「选择地下城」疲劳：0 或 ≤ 保留疲劳 → 结束
            入场按钮置灰 → 结束
            ensure_burn_toggle(设置里的「疲劳值燃烧」)
            dry_run → 停在选图界面，不点入场
            tap_enter() ≠ ok → 结束
    等 in_battle（15s）→ battle_loop(单图超时)
    结算界面：优先「再次挑战」→ 直接等下一场；否则「返回城镇」
    战斗异常 → 回城，本次记为失败；连续复活失败则停
```

- **入口链**：城镇右侧「委托」（模板 `commission_entry`，缺模板时 OCR「委托」）→ 面板左侧
  「每日玩法」→ 内容区「勇地下城」卡片 → 「选择地下城」；左侧列表可上滑（最多 6 屏），
  点中后要确认右侧标题已变成目标副本名；
- **疲劳读数**：`0/100` 这类文字用 `COUNTER_RE` 解析；城镇读左上角，选图界面读右侧；
  读不到时用「入场按钮底色饱和度」兜底判断能不能进；
- **疲劳值燃烧**：选图界面右上角「关 / 开」两格纯像素比亮度（关=91 / 开=29，比值 1.25），
  和设置不一致就点一下，切不动只告警继续；
- **战斗**：没有自动战斗，全部靠按键——`game_keys.binding_keycode()` 查「开发 → 游戏按键」的
  绑定（方向键 ↑↓←→、技能 21 个槽位、普攻默认 X），`adb shell input -d <display> keyevent`；
  没绑键时退回「推摇杆 + 点屏幕技能位」；
- **技能冷却**：按「技能冷却(秒)」（默认 8s）在内存里记冷却，冷却中的技能跳过，避免空放；
- **卡死判定**：画面抽样均值 20s 不变 → 脱困（技能 + 四向推进 + 点地移动；连续第 2 次才按返回并点「继续」）；
- **结算**：「再次挑战」优先，「返回城镇」兜底，都认不出就回城结束；
- 结果写 `info_set('结果', '刷了 N 次，剩余疲劳 x/y')`，截图存 `刷图-第N次-<outcome>`；
- 演练模式：只走到选图界面；技能键没绑时不要开刷图（会在战斗里乱点屏幕）。

---

## 11. 调试与排查

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py tests\run_task.py shop        # 单任务（mail/shop/shout/mystic/dismantle/switch/batch）
& $py tests\probe_state.py          # 打印 is_town 与模板得分
& $py tests\probe_screen.py         # 全屏 OCR
& $py tests\probe_androws.py        # adb 端口/display/设备状态
& $py tests\debug_town.py           # is_town 各判据命中情况
```

常见现象与原因：

| 现象 | 先看 |
| --- | --- |
| 抓到的帧全黑 | 省电模式/锁屏，`ensure_awake()` 是否命中；display id 是否探测错 |
| 点歪 / 找不到按钮 | 分辨率比例是否 16:9；`box_rel` 的 ROI 是相对当前帧的 |
| 日志被框架噪音淹没 | `DNFM_VERBOSE_LOGS=1` 可看全量；否则任务日志里应有 `left_click 标签` |
| 批量「没跑完」 | 进度表里 —/✗ 的项才是下次要补的；`pending_targets()` 是否按名单顺序全部列出 |
| 批量切不到某个角色 | 选角面板里那一屏是否滑到；`scan_for_character()` 的名字模糊匹配是否 ≥ 0.6 |
| 停不下来 | 是否在某处裸 `sleep()` 而没有 `check_stop()` |
| 商城入口找不到 | 切角色后城镇顶栏可能还没渲染；`tap_mall_entry()` 会重试 6 轮并关掉签到/活动弹窗，`ensure_mall_open()` 还会回城重试 |
| 进商城后找不到「特别关注」 | 页签栏可能还没画出来（`left_menu_ready()`），任务会先等渲染再上滑 |
| 点「特别关注」却进了「充值」/别的页签 | 页签栏回弹导致点在第一帧的旧坐标；`stable_match()` 会连续两帧确认位置；点错后 `back_to_mall_home()` 退回重试 |
| 神秘商店「0 次刷新也算完成」/直接停 | 免费次数读不到时 `_free_counter(tries=2)` 会重读；一次没刷新也没购买会记 skipped 而不是完成 |
| 显示设置调整失败 | 窗口是否最大化（会先 restore）；日志里会写明是 pygetwindow / SetWindowPos / MoveWindow 哪种生效 |
| 显示设置报「需要管理员」 | Androws 是管理员进程，本程序也要用「以管理员身份重启」 |
| 点「贴合画面」提示抓不到画面 | 窗口被别的程序完全遮住或被最小化；把它放到前台再试（`measure_content()` 会先跳过 40px 工具栏） |

---

## 12. 维护约定

1. 新任务继承 `DnfBaseTask`，`run()` 里用 `ensure_game_ready()` 开头、`finally: finish()` 结尾；
2. 所有点击用 `click_found(found, '中文标签')`，保证日志可读；
3. 等待界面变化用 `wait_for()`，不要新增固定 `sleep()`；
4. 每个「跳过/失败」分支都写 `mark_skipped(kind, 原因)`，否则进度表会显示「—」让人误以为没跑；
5. 改界面流程后同步更新本文与 README 的「功能任务」表；
6. 界面间距只从 `src/ui/style/layout.py` 取（4 的倍数：`GAP_XS` 4 / `GAP_SM` 8 / `GAP_MD` 12 /
   `GAP_LG` 16 / `GAP_XL` 20，卡片 `CARD_MARGINS`，行 `LIST_ROW_MARGINS`），字号只挑
   `qss.py` 的角色（`display`/`title`/`subtitle`/`strong`/`body`/`secondary`/`caption`），
   页面里不要写裸数字或 `setFont`；自定义页面继承 `StyledTab`，卡片用 `card()` / `bare_card()`。

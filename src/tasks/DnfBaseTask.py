"""DNF 手游任务的公共基类。

这里集中处理 MAA 版（MaaFramework）移植过来时反复用到的三件事：

1. **坐标空间换算**：原项目的模板与 ROI 都以 1300x768 的窗口坐标为基准（顶部 40px 是
   Androws 自己的工具栏），而 ok-script 拿到的帧是 1360x762 的游戏画面。本模块提供
   :meth:`DnfBaseTask.box_maa` / :meth:`DnfBaseTask.click_maa` 做换算，任务代码里仍然写
   原项目的 ROI，便于对照。
2. **界面状态判断**：城镇 / 商城 / 「信息」面板 / 灰色遮罩弹窗，逻辑与 MAA 版一致。
3. **回到城镇**：原 ``EnsureReturnToTown`` 的等价实现（点返回箭头 / 关键盘返回键 / 等动画）。
"""

import functools
import os
import time

import numpy as np
from ok import og
from ok.task.exceptions import TaskDisabledException
from ok.task.task import BaseTask
from ok.util.logger import Logger

from src.dnf import androws, daily_state
from src.dnf.androws import display_for_input
from src.dnf.log_noise import apply as apply_log_noise

logger = Logger.get_logger(__name__)

#: 参考帧分辨率（模板、ROI 都以它为基准换算相对比例）
FRAME_WIDTH = 1360
FRAME_HEIGHT = 762
#: 实测可用的分辨率（只用于报错提示；实际按宽高比自动适配）
SUPPORTED_SIZES = ((1360, 762), (1920, 1080), (1600, 900), (1280, 720))
#: 帧小了 OCR / 模板都会失准
MIN_FRAME_WIDTH = 960
MIN_FRAME_HEIGHT = 540
#: 原版画面的宽高比（1360x762 ≈ 1.7848）
FRAME_RATIO = FRAME_WIDTH / FRAME_HEIGHT
#: 宽高比容差：16:9 的 1920x1080 是 1.7778，差 0.4%，留 6% 空间
FRAME_RATIO_TOLERANCE = 0.06
#: 原 MAA 项目的窗口坐标系（顶部 40 行为 Androws 工具栏）
MAA_WIDTH = 1300
MAA_HEIGHT = 768
MAA_GAME_TOP = 40
MAA_GAME_HEIGHT = MAA_HEIGHT - MAA_GAME_TOP

#: 聊天面板左侧页签列（综合/世界/普通/招募/私信/系统/公会/战斗/阵营）
CHAT_TAB_ROI = (0.0, 0.0, 0.10, 0.88)
#: 只在聊天面板页签列里出现的字样
CHAT_TAB_TEXTS = ('综合', '招募', '私信')
#: 聊天面板右上角的关闭按钮
CHAT_CLOSE_ROI = (0.50, 0.04, 0.14, 0.13)


def _wrap_daily_timing(cls):
    """给带 ``DAILY_KIND`` 的任务子类包一层计时，把每次 run 的用时写进角色进度。"""
    kind = cls.__dict__.get('DAILY_KIND')
    run = cls.__dict__.get('run')
    if not kind or not callable(run) or getattr(run, '_records_daily_time', False):
        return

    @functools.wraps(run)
    def timed_run(self, *args, **kwargs):
        started = time.monotonic()
        try:
            return run(self, *args, **kwargs)
        finally:
            try:
                daily_state.record_time(kind, time.monotonic() - started)
            except Exception:  # 统计失败不能影响任务本身
                logger.exception('记录任务用时失败')

    timed_run._records_daily_time = True
    cls.run = timed_run


class DnfBaseTask(BaseTask):
    """所有 DNF 任务共用的基类。"""

    #: 该子类对应的日常类别（见 ``daily_state.KINDS``）；None 表示不计入角色进度用时
    DAILY_KIND = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        _wrap_daily_timing(cls)

    #: 左上角标题栏里能认出来的界面（点左上角返回箭头退出）
    PANEL_TITLES = ('神秘商店', '商城', '背包', '邮箱', '拍卖行', '图鉴', '成就')
    #: 弹窗形态的界面（点右上角 X 退出）
    PANEL_MODAL_TITLES = ('分解',)
    #: 左上角返回箭头 ≈(24,28)
    PANEL_BACK_XY = (0.018, 0.037)
    #: 弹窗右上角 X ≈(1283,80)
    PANEL_CLOSE_XY = (0.943, 0.105)
    PANEL_TITLE_ROI = (0.0, 0.0, 0.28, 0.10)
    PANEL_MODAL_TITLE_ROI = (0.30, 0.04, 0.42, 0.10)
    #: Androws 锁屏页上的提示文字（看到这些就说明显示器休眠了）
    POWER_SAVE_HINTS = ('省电模式', '滑动关闭', '滑动')
    #: 整帧平均亮度低于这个值就当作彻底黑屏（省电模式休眠实测 2.6）
    SLEEP_DARK_MEAN = 8.0

    #: 「信息」面板的特征文字
    CHAR_INFO_TEXTS = ('基础属性', '特殊属性值', '套装效果', '信息')
    #: 左上角标题栏 + 中间弹窗标题合并成一次 OCR 的扫描区
    PANEL_SCAN_ROI = (0.0, 0.0, 0.75, 0.12)
    #: 「购买成功 / 获得道具」这类居中提示框的扫描区（只有一个确认键，没有取消键）
    POPUP_ROI = (0.28, 0.20, 0.44, 0.62)
    #: 弹窗里出现这些词说明是「二次确认」框，绝不盲点确认键，交给返回键处理
    POPUP_DANGER_TEXTS = ('取消', '确认', '分解', '购买', '出售', '丢弃', '使用', '删除')
    #: 提示框上可以直接点的确认按钮文字
    POPUP_OK_TEXTS = ('确定', '知道了')

    def is_gray_button(self, box, label='按钮'):
        """按钮是否为灰色（不可点）：灰度低、亮度中等。"""
        frame = self.frame
        if frame is None or box is None:
            return False
        center_x, center_y = box.center()
        half = max(min(box.width, box.height) // 3, 8)
        region = frame[max(center_y - half, 0):center_y + half, max(center_x - half, 0):center_x + half]
        if region.size == 0:
            return False
        pixels = region.reshape(-1, region.shape[-1]).astype(np.int16)
        chroma = int(np.max(pixels, axis=1).mean() - np.min(pixels, axis=1).mean())
        brightness = int(pixels.mean())
        self.log_debug(f'{label} chroma={chroma} brightness={brightness}')
        return chroma < 30 and 20 < brightness < 130

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # config_logger() 会重建 stdout handler 并清空过滤器，这里每次任务初始化补一遍
        apply_log_noise()
        self._enabled_when_started = None
        self.default_config.update({
            '任务结束返回城镇': True,
            '演练模式': False,
        })
        self.config_description.update({
            '任务结束返回城镇': '任务结束后自动返回城镇界面',
            '演练模式': '只做识别与导航，不点击购买/分解/领取等会改变游戏数据的按钮',
        })

    def config_value(self, key, default=None):
        """读当前配置值。

        ok-script 把用户改过的值存在 ``self.config`` 里，``self.default_config`` 只是默认值；
        读 ``default_config`` 会忽略 GUI 上的修改，所以统一走这里。
        """
        config = getattr(self, 'config', None)
        if config is not None and key in config:
            return config.get(key, default)
        return self.default_config.get(key, default)

    @property
    def dry_run(self):
        """是否为演练模式（不执行破坏性操作）。"""
        return bool(self.config_value('演练模式', False)) or os.environ.get('DNFM_DRY_RUN') == '1'

    def stop_requested(self):
        """GUI 的停止按钮/热键是否被按下。

        ok-script 的停止方式是 ``executor.stop_current_task()`` → ``task.disable()``
        （``ok/task/TaskExecutor.py:496``），任务被禁用后框架会在下一次 ``sleep`` 里抛
        ``TaskDisabledException``；进程退出（``exit_event``）则会让 ``sleep`` 直接
        ``sys.exit(0)``。批量任务里有大量 ``try/except`` 与自建循环，必须显式检查，
        否则会把这两个信号一起吞掉，表现就是「点停止没反应」。
        """
        executor = getattr(self, 'executor', None)
        exit_event = getattr(executor, 'exit_event', None)
        if exit_event is not None and exit_event.is_set():
            return True
        enabled_now = getattr(self, '_enabled', None)
        if getattr(self, '_enabled_when_started', None) is None:
            # 第一次检查发生在任务刚开始跑的时候，记下当时的开关状态，
            # 这样命令行直接 run（没经过 enable）也不会误判成「被停止」。
            self._enabled_when_started = enabled_now
            return False
        return self._enabled_when_started is True and enabled_now is False

    def check_stop(self):
        """被要求停止时抛 ``TaskDisabledException``，让 ok-script 正常收尾。"""
        if self.stop_requested():
            self.log_info('收到停止指令，结束当前任务')
            raise TaskDisabledException()

    def sleep_step(self, seconds):
        """分片 sleep：``self.sleep`` 每 100ms 会检查一次停止信号。"""
        if seconds and seconds > 0:
            self.sleep(seconds)
        self.check_stop()

    def frame_is_dark(self, threshold=8.0):
        """画面是否彻底黑掉（Androws 省电模式休眠时实测均值 2.6，点亮锁屏后 12.4）。

        阈值取 8：地下城这类深色场景平均亮度也有 30 以上，用 25 会误判成锁屏并乱滑屏幕。
        """
        frame = self.frame
        return frame is None or float(frame.mean()) < threshold

    def is_power_save_screen(self):
        """是否停在 Androws 的「滑动关闭省电模式」锁屏页。

        这一页不是纯黑（均值约 12–15），且画面上只有一行提示文字，靠 OCR 判断最稳。
        """
        frame = self.frame
        if frame is None:
            return False
        mean = float(frame.mean())
        if mean < self.SLEEP_DARK_MEAN:
            return True
        if mean > 25.0:
            # 正常游戏画面（含地下城这种深色场景）都在 25 以上，省一次 OCR
            return False
        return bool(self.ocr_match(self.POWER_SAVE_HINTS, box=self.box_rel((0.20, 0.70, 0.60, 0.18)), log=True))

    def ensure_awake(self, max_tries=3):
        """把 Androws 的省电模式/锁屏唤醒。

        显示器休眠后 ``screencap -d 2`` 抓到的是一张全黑图（实测均值 2.6），此时所有 OCR
        与模板匹配都会失败。唤醒流程实测有效：``KEYCODE_WAKEUP`` 点亮 → 在「滑动关闭省电
        模式」胶囊上向右滑（(545,614) → (1050,614)）解锁。
        """
        for attempt in range(max_tries):
            if not self.is_power_save_screen():
                return True
            self.log_info(f'画面疑似省电模式/锁屏，尝试唤醒（第 {attempt + 1} 次）')
            self.press_key('KEYCODE_WAKEUP')
            self.sleep(1.0)
            self.refresh_frame()
            if not self.is_power_save_screen():
                return True
            self.swipe_relative(0.40, 0.806, 0.772, 0.806, duration=0.8, settle_time=1.5)
            self.sleep(0.8)
            self.refresh_frame()
        return not self.is_power_save_screen()

    def ensure_game_ready(self, wait_seconds=20):
        """确保 DNF 在前台，画面已唤醒，并且能抓到画面。"""
        if getattr(self, '_skip_next_game_ready', False):
            # 批量任务刚确认过城镇已就绪，紧接着跑的子任务不用再花两帧和一次 adb 检查重复确认
            self._skip_next_game_ready = False
            self.check_stop()
            return True
        device_manager = self.executor.device_manager
        if not device_manager.adb_check_in_front([androws.DNF_PACKAGE]):
            self.log_info('DNF 手游不在前台，正在启动…')
            self.adb_shell(f'am start -n {androws.DNF_ACTIVITY}')
            self.sleep(3)
        self.next_frame()
        if not self.ensure_awake():
            self.log_warning('唤醒屏幕失败，任务可能会因为画面全黑而失败')
        for _ in range(max(wait_seconds, 1)):
            frame = self.next_frame()
            if frame is not None:
                height, width = frame.shape[:2]
                self.check_resolution(width, height)
                return True
            self.sleep(1)
        raise Exception('抓取游戏画面失败，请确认 Androws 模拟器已启动且 DNF 手游正在运行')

    # ------------------------------------------------------------------ 坐标换算
    @staticmethod
    def _rel_maa(box):
        """把 MAA 窗口坐标 (x, y, w, h) 换算成 1360x762 帧上的相对比例。"""
        x, y, w, h = box
        y = max(y - MAA_GAME_TOP, 0)
        return (x / MAA_WIDTH, y / MAA_GAME_HEIGHT, w / MAA_WIDTH, h / MAA_GAME_HEIGHT)

    def box_maa(self, x, y, w, h, name=None, pad=0.0):
        """用 MAA 的 ROI 坐标定义搜索区域。

        :param pad: 额外外扩的比例（0.02 表示四周各外扩 2% 画面尺寸）。
            原项目的 ROI 常常刚好卡住模板边缘，导致 ok-script 的搜索区域把模板裁掉一半，
            匹配分数被压低，因此移植时按需外扩。
        """
        rel_x, rel_y, rel_w, rel_h = self._rel_maa((x, y, w, h))
        if pad:
            rel_x = max(rel_x - pad, 0.0)
            rel_y = max(rel_y - pad, 0.0)
            rel_w = min(rel_w + 2 * pad, 1.0 - rel_x)
            rel_h = min(rel_h + 2 * pad, 1.0 - rel_y)
        # 原项目的 ROI 有的贴到画面最右侧（如 [900,600,450,160]），换算后会超出 1.0，
        # 这里统一夹紧，避免 box_of_screen 抛出 width/height 非法的异常。
        rel_x = min(max(rel_x, 0.0), 0.98)
        rel_y = min(max(rel_y, 0.0), 0.98)
        rel_w = max(min(rel_w, 1.0 - rel_x), 0.01)
        rel_h = max(min(rel_h, 1.0 - rel_y), 0.01)
        return self.box_of_screen(rel_x, rel_y, width=rel_w, height=rel_h, name=name)

    def click_maa(self, x, y, after_sleep=0.5):
        """点击 MAA 窗口坐标 (x, y) 对应的位置。"""
        rel_x = x / MAA_WIDTH
        rel_y = max(y - MAA_GAME_TOP, 0) / MAA_GAME_HEIGHT
        self.click_relative(rel_x, rel_y, after_sleep=after_sleep)

    def ocr_roi(self, roi, match=None, log=False):
        """按 ``(x, y, 宽, 高)`` 相对比例做 OCR（ok 的 ocr 第 3/4 个参数是终点坐标）。"""
        x, y, width, height = roi
        return self.ocr(x, y, x + width, y + height, match=match, log=log)

    def press_key(self, keycode):
        """直接给 Androws 发一个 Android keyevent。

        注意：不要用 ok 的 ``self.send_key()``——它只接受「设置」里配置的游戏热键名，
        传 ``KEYCODE_ENTER`` 这类原始键码会抛 ``HotkeyConfigException``。
        """
        if not keycode.startswith('KEYCODE_'):
            keycode = f'KEYCODE_{keycode}'
        self.adb_shell(f'input -d {display_for_input()} keyevent {keycode}')

    def press_enter(self):
        """按回车：提交并收起安卓输入法（聊天输入后必须走这一步）。"""
        self.press_key('KEYCODE_ENTER')

    def press_back(self):
        """按返回键。"""
        self.press_key('KEYCODE_BACK')

    def box_rel(self, roi, name=None, pad=0.0):
        """用相对比例 (x, y, w, h) 定义搜索区域。

        ok-script 的 ``box_of_screen(x, y, to_x, to_y)`` 第 3、4 个参数是**终点**而不是宽高，
        这里统一封装成 (x, y, 宽, 高) 的写法，避免传错。
        """
        x, y, w, h = roi
        if pad:
            x = max(x - pad, 0.0)
            y = max(y - pad, 0.0)
            w = min(w + 2 * pad, 1.0 - x)
            h = min(h + 2 * pad, 1.0 - y)
        return self.box_of_screen(x, y, width=w, height=h, name=name)

    # ------------------------------------------------------------------ 帧与设备
    def frame_size(self):
        """当前游戏画面的分辨率 (宽, 高)。"""
        try:
            frame = self.frame
        except Exception:  # noqa: BLE001 - 没有 executor 的离线测试会抛异常
            frame = None
        if frame is not None and getattr(frame, 'ndim', 0) >= 2:
            height, width = frame.shape[:2]
            if width and height:
                return int(width), int(height)
        try:
            width, height = int(self.width), int(self.height)
            if width and height:
                return width, height
        except Exception:  # noqa: BLE001
            pass
        return FRAME_WIDTH, FRAME_HEIGHT

    @property
    def frame_width(self):
        return self.frame_size()[0]

    @property
    def frame_height(self):
        return self.frame_size()[1]

    def check_resolution(self, width=None, height=None):
        """校验画面分辨率：允许任意 16:9 附近的横屏分辨率（1360x762 / 1920x1080 …）。"""
        if width is None or height is None:
            width, height = self.frame_size()
        width, height = int(width), int(height)
        if width < MIN_FRAME_WIDTH or height < MIN_FRAME_HEIGHT or width <= height:
            raise Exception(f'游戏分辨率 {width}x{height} 太小或方向不对，'
                            f'请在 Androws 设置里改成横屏 16:9（如 1920x1080）')
        ratio = width / height
        if abs(ratio - FRAME_RATIO) > FRAME_RATIO_TOLERANCE:
            raise Exception(f'游戏分辨率 {width}x{height}（宽高比 {ratio:.3f}）和原版 '
                            f'{FRAME_WIDTH}x{FRAME_HEIGHT}（{FRAME_RATIO:.3f}）差别太大，'
                            f'请在 Androws 设置里改成 16:9 的横屏分辨率（1920x1080 / 1360x762）')
        if (width, height) != (FRAME_WIDTH, FRAME_HEIGHT):
            last = getattr(self, '_logged_frame_size', None)
            if last != (width, height):
                self._logged_frame_size = (width, height)
                self.log_info(f'当前游戏分辨率 {width}x{height}，按 {FRAME_WIDTH}x{FRAME_HEIGHT} '
                              f'的模板比例自动适配')
        return width, height

    def refresh_frame(self):
        """抓一帧并检查分辨率与游戏是否在前台。"""
        frame = self.next_frame()
        if frame is None:
            raise Exception('抓取游戏画面失败，请确认 Androws 模拟器已启动且 DNF 手游正在运行')
        height, width = frame.shape[:2]
        self.check_resolution(width, height)
        return frame

    def refresh_frame_safe(self, tries=3, interval=0.5, quiet=False):
        """抓一帧，失败时短间隔重试；全部失败返回 False 而不抛异常。

        抓帧（adb screencap）偶尔会失败（模拟器短暂卡顿），原来直接 ``refresh_frame()``
        会把整个批量任务打断；轮询类等待改用这个方法，抓不到帧就继续等。
        用户点停止时的 ``TaskDisabledException`` 原样抛出。
        """
        for attempt in range(max(int(tries), 1)):
            self.check_stop()
            try:
                self.refresh_frame()
                return True
            except TaskDisabledException:
                raise
            except Exception as error:  # noqa: BLE001
                if attempt + 1 >= tries:
                    if not quiet:
                        self.log_warning(f'抓取游戏画面失败：{error}')
                    return False
                if not quiet and attempt == 0:
                    self.log_warning(f'抓取游戏画面失败，正在重试：{error}')
                self.sleep(interval)
        return False

    # ------------------------------------------------------------------ 界面判断
    def find_tpl(self, name, box=None, threshold=0.0, use_gray_scale=False):
        """按 ok-script 的模板匹配找一个模板，返回 Box 或 None。"""
        return self.find_one(name, box=box, threshold=threshold, use_gray_scale=use_gray_scale)

    def tap_tpl(self, name, box=None, threshold=0.0, after_sleep=0.8, relative_x=0.5, relative_y=0.5):
        """找到模板并点击，返回是否成功。"""
        found = self.find_tpl(name, box=box, threshold=threshold)
        if found is None:
            return False
        self.click_box(found, relative_x=relative_x, relative_y=relative_y, after_sleep=after_sleep)
        return True

    def click_found(self, found, label=None, relative_x=0.5, relative_y=0.5, after_sleep=1.0):
        """点中识别到的目标，并把中文标签写进框架那条点击日志。

        ok-script 的 ``click_box`` 会打印 ``left_click <box.name> (x, y)``，所以给 Box 换个
        中文名字就足够说明「点了什么」，不必再单独 ``log_info('点「X」 @(x, y)')`` 打一遍重复行。
        """
        if found is None:
            return False
        if label:
            try:
                found.name = label
            except Exception:  # pragma: no cover - Box 理论上可写，兜底不影响点击
                pass
        return self.click_box(found, relative_x=relative_x, relative_y=relative_y, after_sleep=after_sleep)

    def ocr_match(self, match, box=None, threshold=0):
        """OCR 并在结果里找匹配项，返回第一个 Box 或 None。"""
        found = self.ocr(box=box, match=match, threshold=threshold)
        return found[0] if found else None

    def ocr_texts(self, roi, name=None):
        """对一块区域只做**一次** OCR，返回 ``[(文本, Box), ...]``。

        大区域 OCR 一次约 0.5s，逐条文字各 OCR 一遍会成倍变慢，所以需要在一堆文字里
        找关键词时统一走这里。
        """
        boxes = self.ocr(box=self.box_rel(roi, name=name))
        return [(box.name or '', box) for box in boxes]

    def ocr_contains(self, text, roi):
        """ROI 内任一 OCR 文本包含 ``text`` 时返回 True。

        OCR 会把相邻图标文字合并成一个框（顶栏常识别成「商城冒险任务」），
        所以只关心「有没有这个词」时用子串判断，不要用精确匹配的 ocr_match。
        """
        return any(text in value for value, _ in self.ocr_texts(roi))

    def wait_for(self, getter, timeout=3.0, interval=0.2):
        """反复抓帧并调用 ``getter()``，返回第一个真值；超时返回最后一次结果。

        比「固定 sleep + 重试 6 次」快得多：界面一就绪立刻返回。
        """
        deadline = time.time() + timeout
        result = None
        while True:
            self.check_stop()
            self.next_frame()
            result = getter()
            if result:
                return result
            if time.time() >= deadline:
                return result
            self.sleep(interval)

    # ------------------------------------------------------------------ 聊天面板
    def is_chat_open(self):
        """聊天面板是否开着。

        城镇界面上的聊天条 / 麦克风一直都在，光看「冒险」「背包」这些按钮判断不出聊天
        面板是否盖在上面（面板打开后城镇 HUD 仍然可见）。所以单独认两个特征：面板右上角
        的关闭按钮，或左侧的页签列（综合/招募/私信 只在聊天面板里出现）。
        """
        if self.find_tpl('chat_close', box=self.box_maa(400, 0, 400, 240), threshold=0.45):
            return True
        for text in CHAT_TAB_TEXTS:
            if self.ocr_match(text, box=self.box_rel(CHAT_TAB_ROI)) is not None:
                return True
        return False

    def close_chat(self, max_tries=5):
        """关掉聊天面板，返回关完之后是否已看不到聊天面板。"""
        for _ in range(max_tries):
            if not self.refresh_frame_safe(tries=1, quiet=True):
                self.sleep(0.5)
                continue
            if not self.is_chat_open():
                return True
            close = self.find_tpl('chat_close', box=self.box_maa(400, 0, 400, 240), threshold=0.45)
            if close is None:
                close = self.ocr_match('×', box=self.box_rel(CHAT_CLOSE_ROI))
            if close is None:
                close = self.ocr_match('X', box=self.box_rel(CHAT_CLOSE_ROI))
            if close is not None:
                self.click_found(close, '关闭聊天', after_sleep=0.8)
            else:
                self.back(after_sleep=0.8)
        self.refresh_frame_safe(tries=2, interval=0.4, quiet=True)
        return not self.is_chat_open()

    def is_town(self):
        """是否为城镇主界面（对齐 MAA 版 _is_town_ui，阈值按 1360x762 实机得分调整）。"""
        if self.find_tpl('mall_back', box=self.box_maa(0, 0, 360, 160), threshold=0.55):
            return False
        if self.find_tpl('mystic_back', box=self.box_maa(0, 0, 286, 138), threshold=0.78):
            return False
        if self.find_tpl('chat_close', box=self.box_maa(400, 0, 400, 240), threshold=0.45):
            return False
        # 聊天面板开着时城镇按钮仍然可见，必须单独排除，否则会误判成「已经在城镇」
        if self.is_chat_open():
            return False
        # 城镇右下固定有「冒险」「背包」两个按钮，同时命中基本可以确定在城镇
        adventure = self.find_tpl('adventure_entry', box=self.box_maa(1000, 520, 300, 240, pad=0.02),
                                  threshold=0.85)
        backpack = self.find_tpl('backpack_btn', box=self.box_maa(900, 600, 450, 160, pad=0.02),
                                 threshold=0.80)
        if adventure is not None and backpack is not None:
            return True
        if self.find_tpl('select_char_btn', box=self.box_maa(0, 0, 220, 220, pad=0.02), threshold=0.55):
            return True
        if self.ocr_match('选角', box=self.box_maa(0, 0, 240, 220)):
            return True
        if self.ocr_match('背包', box=self.box_maa(900, 600, 460, 168)):
            return True
        return False

    def stable_match(self, match, roi, tries=3, tolerance=0.02, settle=0.35):
        """连续两次 OCR 命中同一位置才算稳定，返回那个 Box。

        左侧页签栏这类可以滚动的列表有回弹动画：滑动后截到的坐标可能和松手后
        真实位置差一整行，直接点会点到隔壁页签（实测点「特别关注」进了「充值」）。
        """
        previous = None
        for _ in range(max(int(tries), 2)):
            self.refresh_frame()
            found = self.ocr_match(match, box=self.box_rel(roi))
            width, height = self.frame_size()
            if found is not None and previous is not None:
                if (abs(found.y - previous.y) <= tolerance * height
                        and abs(found.x - previous.x) <= tolerance * width):
                    return found
            previous = found
            self.sleep(settle)
        return previous

    def wait_town_ready(self, timeout=25.0):
        """等城镇界面**真正渲染完成**再开始干活。

        切换角色后会出现一段「城镇骨架但按钮还没出来」的过渡帧，此时 OCR 找不到
        「商城」「冒险」，直接跑任务就会报「没找到城镇的商城入口」。
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.check_stop()
            if not self.refresh_frame_safe(tries=1, quiet=True):
                self.sleep(0.5)
                continue
            if not self.is_town():
                self.sleep(0.5)
                continue
            # 顶栏相邻图标常被 OCR 合并成一个框（「商城冒险任务」「拍卖行商城冒险任务」），
            # 精确匹配 '商城' 永远失败，会白白等到超时。这里只判断文字里是否包含。
            mall_visible = self.ocr_contains('商城', (0.45, 0.0, 0.55, 0.14))
            adventure_visible = self.ocr_contains('冒险', (0.72, 0.84, 0.28, 0.16))
            if mall_visible and adventure_visible:
                self.sleep(0.8)
                return True
            self.sleep(0.5)
        self.log_warning('等待城镇界面渲染超时')
        return False

    def is_char_info_panel(self):
        """「信息」面板是否打开（左上角误点会打开它，且它不响应返回键）。

        整帧 OCR 一次约 0.5s，原来是「4 条文字各 OCR 一遍」，最坏要 2s 以上；这里合并成一次。
        """
        boxes = self.ocr(box=self.box_maa(0, 0, MAA_WIDTH, MAA_HEIGHT))
        text = ''.join(box.name or '' for box in boxes)
        return any(hint in text for hint in self.CHAR_INFO_TEXTS)

    def dismiss_char_info_panel(self):
        if not self.is_char_info_panel():
            return False
        self.log_info('关闭「信息」面板')
        self.click_relative(0.956, 0.123, after_sleep=0.6)
        return True

    def is_event_modal(self):
        """灰色半透明遮罩弹窗（对齐 MAA 版灰度检测）。"""
        frame = self.frame
        if frame is None:
            return False
        height, width = frame.shape[:2]
        gray = frame.mean(axis=2)
        left = gray[:, int(width * 0.01):max(int(width * 0.07), int(width * 0.01) + 1)]
        center = gray[int(height * 0.30):int(height * 0.70), int(width * 0.32):int(width * 0.68)]
        if left.size == 0 or center.size == 0:
            return False
        return float(left.mean()) < 75 and float(center.mean()) > 130 and float(center.mean() - left.mean()) > 70

    def dismiss_event_modal(self):
        """点一下弹窗外面把它关掉。"""
        if not self.is_event_modal():
            return False
        self.click_relative(0.5, 0.5, after_sleep=0.8)
        return True

    def close_overlays(self, max_tries=3):
        """关掉可能挡住操作的「信息」面板与弹窗。"""
        for _ in range(max_tries):
            if self.dismiss_char_info_panel():
                continue
            if self.dismiss_event_modal():
                continue
            return False
        return True

    # ------------------------------------------------------------------ 返回城镇
    def is_char_panel(self):
        """「挑战进度」选角面板是否打开（返回键关不掉它，必须点右上角 X）。"""
        if self.ocr_match('挑战进度', box=self.box_rel((0.30, 0.05, 0.42, 0.10))) is not None:
            return True
        return self.ocr_match('开始游戏', box=self.box_rel((0.72, 0.84, 0.24, 0.14))) is not None

    def close_char_panel(self):
        """关掉「挑战进度」面板（点右上角 X ≈(1280,80)）。"""
        if not self.is_char_panel():
            return False
        self.log_info('关闭「挑战进度」面板')
        self.click_relative(0.941, 0.105, after_sleep=0.3)
        self.wait_for(lambda: not self.is_char_panel(), timeout=1.8, interval=0.25)
        return True

    def current_panel_title(self):
        """读标题判断停在哪个界面，返回界面名；城镇/无法识别时返回 None。

        原来 ``ensure_return_to_town`` 直接拿 ``mall_back`` 模板去点左上角，在城镇里会误匹配
        到角色头像附近，点到 (61,28) 打开「角色信息」面板。改成「先认标题、再点该界面的
        返回位置」就不会乱点。
        """
        # 弹窗盖在别的界面上，先认弹窗标题，否则会被底下的「背包」标题骗到
        boxes = self.ocr_texts(self.PANEL_SCAN_ROI)
        # 弹窗标题在画面中间，左上角的普通标题在左边，用坐标区分，只 OCR 一次
        modal_left = self.frame_width * self.PANEL_MODAL_TITLE_ROI[0] - 6
        for text, box in boxes:
            if box.x >= modal_left:
                for title in self.PANEL_MODAL_TITLES:
                    if title in text:
                        return title
        for text, box in boxes:
            if box.x < modal_left:
                for title in self.PANEL_TITLES:
                    if title in text:
                        return title
        return None

    def close_panel(self):
        """按标题关掉当前界面（商城/背包/分解/邮箱/神秘商店…），返回是否做了关闭动作。"""
        title = self.current_panel_title()
        if title is None:
            return False
        x, y = self.PANEL_CLOSE_XY if title in self.PANEL_MODAL_TITLES else self.PANEL_BACK_XY
        width, height = self.frame_size()
        self.log_info(f'关闭「{title}」界面 @({round(x * width)}, {round(y * height)})')
        for _ in range(2):
            self.click_relative(x, y, after_sleep=0.3)
            # 等标题消失（通常 0.3–0.8s），比固定 sleep 快，也不会因为动画没结束再点第二次
            changed = self.wait_for(lambda: self.current_panel_title() != title, timeout=1.2, interval=0.2)
            if changed:
                return True
            # 标题没变：多半是「二级页返回一级页」（商城-特别关注 → 商城首页），再点一次就到了
            self.log_debug(f'「{title}」界面还在，再点一次返回')
        # 两次都没关掉：通常是中间还压着一个确认弹窗挡住了返回箭头，补一次返回键
        self.log_debug(f'「{title}」界面还在，按返回键兜底')
        self.press_back()
        if self.wait_for(lambda: self.current_panel_title() != title, timeout=1.5, interval=0.25):
            return True
        return True

    def dismiss_result_popup(self):
        """点掉「购买成功 / 获得道具」这类居中提示框上的「确定」。

        商城点完「确认购买」会弹一个居中的结果框，它把左上角的「商城」标题盖住，导致
        :meth:`current_panel_title` 返回 None、:meth:`close_panel` 直接不做任何动作，
        收尾就卡在商城里（表现为「任务结束但没回到城镇界面」）。

        为了不误点破坏性操作，只要弹窗里同时出现「取消 / 确认 / 分解 / 购买…」这类字眼
        （说明是二次确认框），这里一律不点，交给返回键。
        """
        boxes = self.ocr(box=self.box_rel(self.POPUP_ROI))
        names = [(box.name or '').strip() for box in boxes]
        for name in names:
            if any(danger in name for danger in self.POPUP_DANGER_TEXTS):
                return False
        for box, name in zip(boxes, names):
            if name in self.POPUP_OK_TEXTS:
                self.log_info(f'关闭提示框「{name}」')
                self.click_found(box, name, after_sleep=0.8)
                return True
        return False

    def tap_known_back_buttons(self):
        """标题 OCR 认不出来时的兜底：用「商城 / 神秘商店」的返回箭头模板点左上角。"""
        for name, roi, threshold in (('mall_back', (0, 0, 360, 160), 0.55),
                                     ('mystic_back', (0, 0, 286, 138), 0.78)):
            found = self.find_tpl(name, box=self.box_maa(*roi), threshold=threshold)
            if found is not None:
                self.log_info(f'按模板「{name}」返回城镇')
                self.click_found(found, name, after_sleep=0.8)
                return True
        return False

    def ensure_return_to_town(self, max_tries=6):
        """离开商城 / 背包 / 邮件 / 聊天等界面，直到看见城镇主界面。

        之前是 ``attempt % 2 == 0`` 只 sleep、奇数轮才按返回键，3 次尝试实际只按了 1 次
        返回键；商城「确认购买」后的结果弹窗又把标题遮住，于是 3 轮全部空转，直接报
        「任务结束但没回到城镇界面」。现在每轮都真的做动作，顺序：

        1. 认标题点该界面的返回箭头（二级页会自动连点两次）；
        2. 标题认不出来时，用「商城 / 神秘商店」返回箭头的模板硬点左上角
           （实测游戏的 ``KEYCODE_BACK`` 在商城里经常被吞掉，模板更好使）；
        3. 关「挑战进度」选角面板 / 「信息」面板；
        4. 点掉居中提示框的「确定」（带「取消」的二次确认框一律不点）；
        5. 最后才按返回键。
        """
        for attempt in range(max_tries):
            self.check_stop()
            if not self.refresh_frame_safe(tries=1, quiet=True):
                self.sleep(0.5)
                continue
            if self.frame_is_dark():
                # 跑到一半显示器休眠了，先唤醒再继续判断
                self.ensure_awake()
                self.refresh_frame_safe(tries=2, interval=0.4, quiet=True)
            if self.is_town():
                return True
            if self.close_char_panel():
                continue
            if self.close_panel():
                continue
            if self.tap_known_back_buttons():
                # 标题被弹窗盖住时，靠左上角返回箭头的模板硬点一下（实测这招才真的管用，
                # 游戏的 KEYCODE_BACK 在商城里经常被吞掉）
                self.sleep(0.4)
                continue
            if self.dismiss_char_info_panel():
                self.sleep(0.4)
                continue
            if self.dismiss_result_popup():
                continue
            self.log_debug(f'按返回键退出当前界面（第 {attempt + 1} 次）')
            self.press_back()
            self.sleep(0.8)
        self.refresh_frame_safe(tries=2, interval=0.4, quiet=True)
        if self.is_town():
            return True
        if self.tap_known_back_buttons():
            self.sleep(0.8)
            self.refresh_frame_safe(tries=2, interval=0.4, quiet=True)
        return self.is_town()

    # ------------------------------------------------------------------ 任务收尾
    def run_child_task(self, task_class):
        """跑同一个进程里的另一个任务，并返回它自己的结果。

        ``BaseTask.run_task_by_class`` 只转调 ``task.run()``、把返回值丢了，导致批量任务
        无法区分「任务成功但没事可做」和「任务失败」，所以这里自己实现一遍。
        """
        task = self.get_task_by_class(task_class)
        if task is None:
            raise RuntimeError(f'任务未注册：{getattr(task_class, "__name__", task_class)}')
        old_info = getattr(task, 'info', None)
        task.info = self.info
        if getattr(self, '_game_ready_verified', False):
            task._skip_next_game_ready = True
        try:
            return bool(task.run())
        finally:
            task.info = old_info

    def finish(self):
        """任务内统一的收尾：按配置回到城镇。"""
        if self.stop_requested():
            # 用户点了停止：不要再跑去点「返回城镇」，把停止信号留给框架收尾
            self.log_info('已停止，跳过回城收尾')
            return False
        if self.config_value('任务结束返回城镇', True):
            if not self.ensure_return_to_town(4):
                title = self.current_panel_title()
                self.log_warning(f'任务结束但没回到城镇界面（当前界面：{title or "未知"}）')
        return True


def app_globals():
    """ok-script 的全局单例（src/globals.py 的 Globals）。"""
    return og.my_app


def bgr_median(frame, box):
    """取一个区域的像素中位数，用于简单的颜色判断。"""
    if frame is None or box is None:
        return None
    region = frame[box.y:box.y + box.height, box.x:box.x + box.width]
    if region.size == 0:
        return None
    return np.median(region.reshape(-1, region.shape[-1] if region.ndim == 3 else 1), axis=0)

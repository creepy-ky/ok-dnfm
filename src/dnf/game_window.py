"""调整 Androws 游戏窗口（「地下城与勇士：起源」）的大小。

Androws 的虚拟屏分辨率存在它自己的加密配置里，adb 的 ``wm size`` 改不动；
但游戏窗口本身是普通的 Windows 窗口，可以把客户区调成想要的尺寸。
注意：Androws.exe 是管理员进程，本程序也必须以管理员身份运行，否则
``SetWindowPos`` 会被系统拒绝（错误 5）。本模块都不抛异常，统一返回
``(ok, message)``，消息里会说明原因与下一步该怎么做。
"""

from __future__ import annotations

import json
import os
import time


def _log(message):
    """写进 ok-script 日志（日志文件 + GUI 日志页），失败也不影响功能。"""
    try:
        import logging

        logging.getLogger('ok').info(f'window: {message}')
    except Exception:  # noqa: BLE001 - 日志失败无所谓
        pass

GAME_WINDOW_CLASSES = ('Qt5152QWindowIcon',)
GAME_WINDOW_TITLES = ('地下城与勇士', 'Androws')
MIN_WINDOW_WIDTH = 480
ELEVATION_HINT = '需要以管理员身份运行本程序才能调整 Androws 窗口（Androws 是管理员进程）'

#: Androws 窗口客户区顶部有一条自己的工具栏（MAA 版记作 40px、游戏区 728/768）。
#: 客户区高度 = 游戏画面高度 + 这条工具栏，否则画面会被裁掉一截。
GAME_TOOLBAR_HEIGHT = 40

try:  # 只有在 Windows 上才可用
    import win32con
    import win32gui
    import pywintypes
except ImportError:  # pragma: no cover - 非 Windows 环境
    win32con = win32gui = pywintypes = None


def _windows():
    if win32gui is None:
        raise RuntimeError('调整游戏窗口大小只支持 Windows')


def find_game_window():
    """找到 Androws 游戏主窗口，返回 ``(hwnd, title)``；找不到返回 ``None``。"""
    _windows()
    found = []

    def _enum(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        if win32gui.GetClassName(hwnd) not in GAME_WINDOW_CLASSES:
            return
        title = win32gui.GetWindowText(hwnd)
        if not any(key in title for key in GAME_WINDOW_TITLES):
            return
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        if right - left < MIN_WINDOW_WIDTH:
            return
        found.append((hwnd, title))

    win32gui.EnumWindows(_enum, None)
    return found[0] if found else None


def client_size(hwnd):
    """客户区尺寸（不含标题栏和边框）。"""
    _windows()
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    return right - left, bottom - top


def frame_delta(hwnd):
    """窗口尺寸与客户区尺寸的差（标题栏 + 边框）。"""
    _windows()
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    width, height = client_size(hwnd)
    return (right - left) - width, (bottom - top) - height


def target_window_size(border_width, border_height, width, height):
    """换算成 SetWindowPos 需要的整窗尺寸（``height`` 是客户区高度）。"""
    return int(width) + int(border_width), int(height) + int(border_height)


def client_target_size(width, height):
    """游戏画面尺寸 → 需要的客户区尺寸（补上 Androws 顶部工具栏）。"""
    return int(width), int(height) + GAME_TOOLBAR_HEIGHT


def game_view_size(client_width, client_height):
    """客户区尺寸 → 实际游戏画面尺寸（扣掉 Androws 顶部工具栏）。"""
    return int(client_width), max(int(client_height) - GAME_TOOLBAR_HEIGHT, 0)


def _captureblt():
    # win32con 没有 CAPTUREBLT 常量，直接给值
    return getattr(win32con, 'CAPTUREBLT', 0x40000000)


def _print_window(hwnd, hdc, flags):
    """pywin32 不导出 PrintWindow，直接调 user32；返回 0/1 表示是否成功。"""

    import ctypes

    user32 = ctypes.windll.user32
    user32.PrintWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
    user32.PrintWindow.restype = ctypes.c_bool
    return bool(user32.PrintWindow(ctypes.c_void_p(hwnd), ctypes.c_void_p(hdc), ctypes.c_uint(flags)))


def _grab_screen_region(hwnd):
    """从屏幕 DC 直接拷贝窗口客户区（PrintWindow 抓不到时的兜底，要求窗口可见）。"""
    _windows()
    try:
        import numpy as np
        import win32ui
    except ImportError:  # pragma: no cover
        return None
    client_left, client_top, client_right, client_bottom = win32gui.GetClientRect(hwnd)
    width = client_right - client_left
    height = client_bottom - client_top
    if width <= 0 or height <= 0:
        return None
    origin_x, origin_y = win32gui.ClientToScreen(hwnd, (0, 0))
    screen_dc = win32gui.GetDC(0)
    try:
        source_dc = win32ui.CreateDCFromHandle(screen_dc)
        memory_dc = source_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source_dc, width, height)
        memory_dc.SelectObject(bitmap)
        memory_dc.BitBlt((0, 0), (width, height), source_dc, (origin_x, origin_y),
                         win32con.SRCCOPY | _captureblt())
        info = bitmap.GetInfo()
        bits = bitmap.GetBitmapBits(True)
        array = np.frombuffer(bits, dtype=np.uint8).reshape(info['bmHeight'], info['bmWidth'], 4)
        return array[:, :, :3].copy()
    except Exception as error:  # noqa: BLE001 - 兜底路径失败就当没抓到
        _log(f'拷贝屏幕失败：{error}')
        return None
    finally:
        win32gui.ReleaseDC(0, screen_dc)


def capture_client(hwnd=None):
    """用 PrintWindow 抓窗口客户区，返回 BGR 的 numpy 数组；失败返回 ``None``。"""
    _windows()
    window = find_game_window() if hwnd is None else (hwnd, '')
    if window is None:
        return None
    hwnd = window[0]
    try:
        import numpy as np
        import win32ui
        width, height = client_size(hwnd)
        if width <= 0 or height <= 0:
            return None
        hwnd_dc = win32gui.GetDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(bitmap)
        # 2 = PW_RENDERFULLCONTENT（DWM 合成窗口必须用它才不会回黑图），失败再退回 1
        if not _print_window(hwnd, save_dc.GetSafeHdc(), 2):
            _print_window(hwnd, save_dc.GetSafeHdc(), 1)
        bits = bitmap.GetBitmapBits(True)
        image = np.frombuffer(bits, dtype=np.uint8).reshape(height, width, 4)[:, :, :3].copy()
        win32gui.DeleteObject(bitmap.GetHandle())
        save_dc.DeleteDC()
        mfc_dc.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwnd_dc)
        if image.std() < 3.0:
            # PrintWindow 对某些硬件加速窗口只会回一张纯色，退回屏幕拷贝
            fallback = _grab_screen_region(hwnd)
            if fallback is not None:
                return fallback
        return image
    except Exception as error:  # noqa: BLE001 - 抓图失败不影响主流程
        _log(f'抓游戏窗口失败：{error}')
        return _grab_screen_region(hwnd)


def content_bbox(image, min_contrast=6.0, skip_top=0):
    """找出画面里「有内容」的区域，返回 ``(x, y, w, h)``；全空白返回 ``None``。

    Androws 放大窗口后不一定跟着重绘游戏画布，剩下的地方是纯色留白；
    这里用每行/每列的灰度标准差把留白切掉，用来判断画面有没有铺满。
    ``skip_top`` 用来跳过客户区顶部那条 Androws 自己的工具栏（它一直有内容，
    会让人误以为画面铺满了）。
    """
    if image is None:
        return None
    try:
        import numpy as np
    except ImportError:  # pragma: no cover
        return None
    array = np.asarray(image)
    if array.ndim == 3:
        gray = array[:, :, :3].astype(np.float32).mean(axis=2)
    else:
        gray = array.astype(np.float32)
    if gray.size == 0:
        return None
    offset = max(0, min(int(skip_top), gray.shape[0] - 1))
    if offset:
        gray = gray[offset:, :]
    if gray.size == 0:
        return None
    columns = np.where(gray.std(axis=0) > min_contrast)[0]
    rows = np.where(gray.std(axis=1) > min_contrast)[0]
    if columns.size == 0 or rows.size == 0:
        return None
    left, right = int(columns[0]), int(columns[-1])
    top, bottom = int(rows[0]) + offset, int(rows[-1]) + offset
    return left, top, right - left + 1, bottom - top + 1


def _repo_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _limit_path():
    return os.path.join(_repo_root(), 'configs', 'game_window.json')


def saved_max_canvas():
    """读「Androws 实际能画出来的最大画面」记录，返回 ``(w, h)`` 或 ``None``。"""
    try:
        with open(_limit_path(), encoding='utf-8') as handle:
            data = json.load(handle)
        size = data.get('max_canvas')
        if isinstance(size, list) and len(size) == 2:
            return int(size[0]), int(size[1])
    except (OSError, ValueError):
        pass
    return None


def remember_canvas(size):
    """记下实测到能铺满的最大画面（只往大了记，避免一次误测把上限压低）。"""
    if not size:
        return
    width, height = int(size[0]), int(size[1])
    if width < MIN_WINDOW_WIDTH:
        return
    current = saved_max_canvas()
    if current is not None and current[0] >= width:
        return
    try:
        os.makedirs(os.path.dirname(_limit_path()), exist_ok=True)
        with open(_limit_path(), 'w', encoding='utf-8') as handle:
            json.dump({'max_canvas': [width, height],
                       'updated': time.strftime('%Y-%m-%d %H:%M:%S')},
                      handle, ensure_ascii=False, indent=2)
        _log(f'记录最大画面 {width}*{height}')
    except OSError as error:
        _log(f'记录最大画面失败：{error}')


def effective_limit(render=None):
    """下拉可选的上限：渲染分辨率和「实测最大画面」取更小的那个。"""
    saved = saved_max_canvas()
    if not render:
        return saved
    if not saved:
        return tuple(render)
    return (min(int(render[0]), saved[0]), min(int(render[1]), saved[1]))


def filter_sizes(sizes, limit=None, minimum=MIN_WINDOW_WIDTH):
    """只保留宽度不超过上限的档位。

    Androws 的画布最多和游戏渲染分辨率一样大，选更大的档位只会得到留白或拉伸，
    所以下拉里只放「不超过渲染分辨率」的尺寸。
    """
    if not sizes:
        return []
    if not limit:
        return [tuple(size) for size in sizes]
    limit_width = int(limit[0])
    return [tuple(size) for size in sizes
            if minimum <= int(size[0]) <= limit_width]


def measure_content(hwnd=None):
    """实测「游戏画面实际画了多大」，返回 ``(客户区(w,h), 画面(w,h))``；抓不到返回 ``None``。"""
    _windows()
    window = find_game_window() if hwnd is None else (hwnd, '')
    if window is None:
        return None
    hwnd = window[0]
    client = client_size(hwnd)
    image = capture_client(hwnd)
    # 客户区顶部那条是 Androws 自己的标题栏，一直有内容，量之前先跳掉
    bbox = content_bbox(image, skip_top=GAME_TOOLBAR_HEIGHT)
    if bbox is None:
        return client, None
    # 游戏画布固定 16:9，用「量到的高度」推宽度最稳：竖边黑边和窗口边框
    # 都会让直接量出来的宽度少几个像素，按高度推就不会越缩越小。
    height = min(bbox[3], max(client[1] - GAME_TOOLBAR_HEIGHT, 1))
    width = min(client[0], int(round(height * 16 / 9)))
    return client, (width, height)


def fit_window_to_content(hwnd=None):
    """把窗口缩到「刚好装下 Androws 实际画出来的画面」，去掉留白。"""
    window = find_game_window() if hwnd is None else (hwnd, '')
    if window is None:
        return False, '没找到 Androws 游戏窗口，请先在 Androws 里打开游戏'
    if win32gui.IsIconic(window[0]):
        return False, '游戏窗口现在是最小化的，请先还原窗口再点「贴合画面」'
    measured = measure_content(window[0])
    if measured is None:
        return False, '没找到 Androws 游戏窗口，请先在 Androws 里打开游戏'
    _, content = measured
    if content is None:
        return False, '抓不到游戏画面：窗口可能被别的程序完全遮住，或被最小化了；把游戏窗口放到前台再试一次'
    width, height = content
    if width < MIN_WINDOW_WIDTH:
        return False, f'画面尺寸异常（{width}*{height}），请手动调整窗口'
    return resize_game_window(width, height, hwnd=hwnd)


def _is_elevation_error(error):
    """SetWindowPos/MoveWindow 因权限（UIPI）失败时返回 True。"""
    if getattr(error, 'winerror', None) == 5:
        return True
    text = str(error).lower()
    return 'access' in text or '拒绝访问' in text


def current_window_size(hwnd=None):
    """当前游戏窗口的客户区尺寸 ``(width, height)``；找不到窗口或没有 pywin32 返回 ``None``。"""
    try:
        _windows()
    except RuntimeError:
        return None
    window = find_game_window() if hwnd is None else (hwnd, '')
    if window is None:
        return None
    try:
        return client_size(window[0])
    except pywintypes.error:
        return None


def current_game_size(hwnd=None):
    """当前游戏画面的尺寸 ``(width, height)``（客户区去掉 40px 工具栏）。"""
    size = current_window_size(hwnd)
    if not size:
        return None
    return game_view_size(*size)


def _restore_if_needed(hwnd):
    """最大化/最小化时先还原：窗口在最大化状态下改尺寸不会生效。"""
    try:
        # pywin32 没有 IsZoomed，用 GetWindowPlacement 的 showCmd 判断
        show_command = win32gui.GetWindowPlacement(hwnd)[1]
        if show_command in (win32con.SW_SHOWMAXIMIZED, win32con.SW_SHOWMINIMIZED):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            time.sleep(0.25)
    except pywintypes.error:
        pass


def _resize_with_pygetwindow(hwnd, left, top, width, height):
    """pygetwindow 的 ``resizeTo``（内部同样走 SetWindowPos，但会先 restore）。"""
    import pygetwindow

    title = win32gui.GetWindowText(hwnd)
    windows = [window for window in pygetwindow.getWindowsWithTitle(title) if window._hWnd == hwnd]
    window = windows[0] if windows else pygetwindow.Win32Window(hwnd)
    window.restore()
    window.resizeTo(width, height)
    return 'pygetwindow'


def _resize_with_setwindowpos(hwnd, left, top, width, height):
    """两步 SetWindowPos：先差 1px 再落到目标尺寸，逼 Androws 重新排版一次。"""
    flags = (win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE
             | win32con.SWP_SHOWWINDOW | win32con.SWP_FRAMECHANGED)
    win32gui.SetWindowPos(hwnd, 0, left, top, width + 1, height + 1, flags)
    time.sleep(0.12)
    win32gui.SetWindowPos(hwnd, 0, left, top, width, height, flags)
    return 'SetWindowPos'


def _resize_with_movewindow(hwnd, left, top, width, height):
    """MoveWindow：效果与 SetWindowPos 类似，但会带上重绘标志。"""
    win32gui.MoveWindow(hwnd, left, top, width, height, True)
    return 'MoveWindow'


def _wait_client_size(hwnd, width, height, tries=10):
    """等客户区变成目标尺寸，返回实测 ``(w, h)``；窗口被关掉返回 ``None``。"""
    actual = (0, 0)
    for _ in range(tries):
        time.sleep(0.1)
        try:
            actual = client_size(hwnd)
        except pywintypes.error:
            return None
        if abs(actual[0] - width) <= 4 and abs(actual[1] - height) <= 4:
            return actual
    return actual


def resize_game_window(width, height, hwnd=None):
    """把游戏画面调成 ``width x height``（客户区会自动加上 Androws 工具栏高度）。

    依次尝试 pygetwindow → 两步 SetWindowPos → MoveWindow，谁先把客户区
    改成目标尺寸就算成功；返回的消息里会写明是哪一种生效的。
    """
    try:
        _windows()
    except RuntimeError as error:
        return False, str(error)
    window = find_game_window() if hwnd is None else (hwnd, '')
    if window is None:
        return False, '没找到 Androws 游戏窗口，请先在 Androws 里打开游戏'
    hwnd = window[0]
    if not win32gui.IsWindow(hwnd):
        return False, '游戏窗口已关闭，请重新打开游戏'
    try:
        border_width, border_height = frame_delta(hwnd)
    except pywintypes.error as error:
        return False, f'读取窗口尺寸失败：{error}'
    client_width, client_height = client_target_size(width, height)
    target_width, target_height = target_window_size(border_width, border_height,
                                                     client_width, client_height)
    size_text = f'{width}*{height}'
    _restore_if_needed(hwnd)
    left, top, _, _ = win32gui.GetWindowRect(hwnd)

    strategies = (
        ('pygetwindow', _resize_with_pygetwindow),
        ('SetWindowPos', _resize_with_setwindowpos),
        ('MoveWindow', _resize_with_movewindow),
    )
    last_error = None
    for name, action in strategies:
        try:
            used = action(hwnd, left, top, target_width, target_height)
        except Exception as error:  # noqa: BLE001 - ImportError / pywintypes.error 都跳过换下一种
            if _is_elevation_error(error):
                return False, ELEVATION_HINT
            last_error = error
            _log(f'{name} 调整失败：{error}')
            continue
        actual = _wait_client_size(hwnd, client_width, client_height)
        if actual is None:
            return False, '游戏窗口已关闭，请重新打开游戏'
        if abs(actual[0] - client_width) <= 4 and abs(actual[1] - client_height) <= 4:
            return True, (f'游戏窗口已调整为 {size_text}（窗口客户区 {actual[0]}*{actual[1]}'
                          f'，用 {used}）')
        _log(f'{name} 之后客户区是 {actual[0]}*{actual[1]}，期望 {client_width}*{client_height}')
    if last_error is not None:
        return False, f'调整窗口失败：{last_error}'
    return False, (f'窗口没有变成 {client_width}*{client_height}'
                   f'（当前 {actual[0]}*{actual[1]}），请手动调整试试')

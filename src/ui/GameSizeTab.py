"""显示设置：调整 Androws 游戏窗口大小。

Androws 的虚拟屏分辨率（游戏渲染分辨率）保存在它自己的加密配置里，adb 的
``wm size`` 改不动（返回 ``Physical size: 0x0``）；但「地下城与勇士：起源」是
一个普通的 Windows 窗口，可以直接把它的客户区调成常见分辨率。

注意：Androws.exe 是管理员进程，本程序也要以管理员身份运行，否则
``SetWindowPos`` 会被系统拒绝（错误 5）。界面会提示，并提供「以管理员身份重启」。
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QVBoxLayout

from ok.core.icons import Icon
from ok.ui.qt.kit import Button, Label, show_toast
from ok.ui.qt.kit.cards import Card as KitCard
from ok.ui.qt.widget.CustomTab import CustomTab
from src.dnf import androws, game_window
from src.ui.style.widgets import InfoBanner, PageHeader


class _ResizeWorker(QThread):
    """在后台线程里改窗口尺寸，避免界面临时卡住。"""

    finished_with = Signal(bool, str)

    def __init__(self, width, height, parent=None, fit=False):
        super().__init__(parent)
        self.width = width
        self.height = height
        self.fit = fit

    def run(self):
        try:
            if self.fit:
                ok_result, message = game_window.fit_window_to_content()
            else:
                ok_result, message = game_window.resize_game_window(self.width, self.height)
        except Exception as error:  # noqa: BLE001 - 任何异常都反馈到界面
            ok_result, message = False, f'调整窗口失败：{error}'
        self.finished_with.emit(bool(ok_result), message)


class GameSizeTab(CustomTab):
    """一键把 Androws 游戏窗口调成常见分辨率。"""

    icon = Icon.GAME

    @property
    def name(self):
        return '显示设置'

    def __init__(self):
        super().__init__()
        self.worker = None
        self.vBoxLayout.setSpacing(16)

        self.header = PageHeader('显示设置',
                                 subtitle='只调整 Androws 游戏窗口，游戏内渲染分辨率不变。')
        self.refresh_button = self.header.add_button('刷新', variant='subtle', size='small', icon='refresh')
        self.refresh_button.clicked.connect(self.refresh_current)
        self.add_widget(self.header)

        card, layout = self._card()
        self.current_label = Label('当前窗口：读取中…', 'secondary')
        layout.addWidget(self.current_label)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.size_box = QComboBox()
        self.size_box.setFixedWidth(150)
        row.addWidget(self.size_box)

        self.apply_button = Button('应用', variant='primary', size='small')
        self.apply_button.clicked.connect(self._on_apply)
        row.addWidget(self.apply_button)

        self.elevate_button = Button('以管理员身份重启', variant='tonal', size='small')
        self.elevate_button.clicked.connect(self._on_elevate)
        row.addWidget(self.elevate_button)

        self.fit_button = Button('贴合画面', variant='secondary', size='small')
        self.fit_button.clicked.connect(self._on_fit)
        row.addWidget(self.fit_button)
        row.addStretch(1)
        layout.addLayout(row)

        self.status_label = Label('', 'secondary', word_wrap=True)
        layout.addWidget(self.status_label)
        self.add_widget(card)

        self.add_widget(InfoBanner(
            '只调整 Androws 游戏窗口，游戏内渲染分辨率不变。'
            '窗口能显示的最大画面取决于游戏渲染分辨率，所以下拉里只列出不超过它的档位。',
            tone='accent',
            icon_name='info'))

        self.add_widget(InfoBanner(
            'Androws 是管理员进程：若提示需要权限，请点「以管理员身份重启」，'
            '或关闭本程序后用「右键 → 以管理员身份运行」重新打开。',
            tone='accent',
            icon_name='info'))
        self.vBoxLayout.addStretch(1)
        self.refresh_current()

    # ------------------------------------------------------------------ 界面
    def _card(self, look: str = 'default'):
        card = KitCard(look=look)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)
        return card, layout

    # ------------------------------------------------------------------ 交互
    def _set_busy(self, busy, message=''):
        self.apply_button.setEnabled(not busy)
        self.size_box.setEnabled(not busy)
        self.refresh_button.setEnabled(not busy)
        self.fit_button.setEnabled(not busy)
        if message:
            self.status_label.setText(message)

    def _on_apply(self):
        size = self.size_box.currentData()
        if not size:
            return
        width, height = size
        self._set_busy(True, f'正在把窗口调整为 {androws.format_size((width, height))}…')
        self.worker = _ResizeWorker(width, height, self)
        self.worker.finished_with.connect(self._on_finished)
        self.worker.start()

    def _on_fit(self):
        self._set_busy(True, '正在按实测画面尺寸贴合窗口…')
        self.worker = _ResizeWorker(0, 0, self, fit=True)
        self.worker.finished_with.connect(self._on_finished)
        self.worker.start()

    def _on_finished(self, success, message):
        self._set_busy(False, message)
        logging.getLogger('ok').info(f'显示设置：{message}')
        show_toast(self, message, tone='success' if success else 'danger')
        self.refresh_current(keep_status=True)

    def _on_elevate(self):
        if not relaunch_as_admin():
            self.status_label.setText('以管理员身份重启失败，请手动右键程序 → 以管理员身份运行')

    # ------------------------------------------------------------------ 展示
    def _frame_size(self):
        """优先用 executor 已经知道的画面尺寸，避免每次切页都 screencap 一次。"""
        try:
            device_manager = self.executor.device_manager
            width, height = device_manager.width, device_manager.height
            if width and height:
                return int(width), int(height)
        except Exception:  # noqa: BLE001 - executor 还没就绪就用探测结果
            pass
        try:
            return androws.current_frame_size()
        except Exception:  # noqa: BLE001 - 探测失败就当不知道
            return None

    def refresh_current(self, keep_status=False):
        client = game_window.current_window_size()
        if client is None:
            self.current_label.setText('当前窗口：没找到 Androws 游戏窗口（请先在 Androws 里打开游戏）')
        else:
            view = game_window.game_view_size(*client)
            frame = self._frame_size()
            text = f'窗口客户区：{client[0]}*{client[1]}　·　游戏画面：约 {view[0]}*{view[1]}'
            if frame:
                text += f'　·　渲染：{frame[0]}*{frame[1]}'
            self.current_label.setText(text)
            self._reload_sizes(frame)
            self._select_nearest(view)
        if not keep_status:
            self.status_label.setText('')

    def _reload_sizes(self, limit=None):
        """按「渲染分辨率 + 实测能铺满的最大画面」重建下拉档位。"""
        render = limit if limit else self._frame_size()
        available = game_window.effective_limit(render)
        options = game_window.filter_sizes(androws.GAME_SIZES, available)
        if not options:
            options = [tuple(size) for size in androws.GAME_SIZES]
        current = self.size_box.currentData() if self.size_box.count() else None
        self.size_box.blockSignals(True)
        self.size_box.clear()
        for width, height in options:
            self.size_box.addItem(androws.format_size((width, height)), (width, height))
        self.size_box.blockSignals(False)
        if current in options:
            self.size_box.setCurrentIndex(options.index(current))

    def _select_nearest(self, size):
        width, height = size
        best_index, best_gap = 0, None
        for index in range(self.size_box.count()):
            option_width, option_height = self.size_box.itemData(index)
            gap = abs(option_width - width) + abs(option_height - height)
            if best_gap is None or gap < best_gap:
                best_index, best_gap = index, gap
        self.size_box.setCurrentIndex(best_index)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_current()


def relaunch_as_admin():
    """用管理员权限重新启动本程序，返回是否成功发起（UAC 取消也算失败）。"""

    if sys.platform != 'win32' or not sys.executable:
        return False
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), 'main.py')
    try:
        result = ctypes.windll.shell32.ShellExecuteW(
            None, 'runas', sys.executable, f'"{script}"', os.path.dirname(script), 1)
    except Exception:  # noqa: BLE001 - 用户取消 UAC 也会抛
        return False
    return result > 32

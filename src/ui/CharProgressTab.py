"""「角色进度」页：在左侧栏「游戏」分组下查看所有角色的今日日常完成情况。

数据来自 ``configs/dnf_state.json``（批量任务与单任务共用），跨天会自动清零，
所以这里只需要读当天状态，不用自己判断日期。
"""

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from ok.core.icons import Icon
from ok.ui.qt.kit.buttons import Button
from ok.ui.qt.kit.labels import Label
from ok.ui.qt.widget.CustomTab import CustomTab

from src.dnf import daily_state


DONE_COLOR = QColor('#3fa34d')
FAIL_COLOR = QColor('#d05b5b')
IDLE_COLOR = QColor('#9a9a9a')


class CharProgressTab(CustomTab):
    """按角色列出今日五项日常的完成状态。"""

    icon = Icon.PEOPLE

    COLUMNS = ('角色',) + tuple(daily_state.LABELS[kind] for kind in daily_state.KINDS) + ('完成',)

    @property
    def name(self):
        return '角色进度'

    def __init__(self):
        super().__init__()
        self.summary = Label('', 'secondary')
        self.hint = Label('✓ 已完成 · ✗ 失败或跳过 · — 今天还没跑 · 点「刷新」重新读取', 'caption')

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(12)
        header_layout.addWidget(self.summary, 1)
        refresh_button = Button('刷新', variant='secondary', size='small')
        refresh_button.clicked.connect(self.refresh)
        header_layout.addWidget(refresh_button)
        open_button = Button('打开进度表', variant='subtle', size='small')
        open_button.clicked.connect(self.open_progress_file)
        header_layout.addWidget(open_button)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(360)
        self.table.verticalHeader().setDefaultSectionSize(34)
        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(self.COLUMNS)):
            header_view.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)

        self.add_widget(header)
        self.add_card('今日角色进度', self.table)
        self.add_widget(self.hint)
        self.refresh()

    # ------------------------------------------------------------------ 数据
    def refresh(self):
        rows = daily_state.progress_rows()
        state = daily_state.load_state()
        current = state.get('current')
        current_name = daily_state.roster_name(int(current)) if current else '未记录'
        done = sum(row['done'] for row in rows)
        total = sum(row['total'] for row in rows)
        date = state.get('date') or ''
        self.summary.setText(
            f'{date} · 当前角色 {current_name} · 今日完成 {done}/{total} · 名单 {len(rows)} 人'
        )
        self.table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            self._fill_row(row_index, row)

    def _fill_row(self, row_index, row):
        name_item = QTableWidgetItem(('▶ ' if row['current'] else '') + row['name'])
        name_item.setToolTip(f"序号 {row['index']:02d}")
        font = name_item.font()
        font.setBold(bool(row['current']))
        name_item.setFont(font)
        self.table.setItem(row_index, 0, name_item)

        for column, mark in enumerate(row['marks'], start=1):
            item = QTableWidgetItem(mark)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if mark == '✓':
                item.setForeground(QBrush(DONE_COLOR))
            elif mark == '✗':
                item.setForeground(QBrush(FAIL_COLOR))
            else:
                item.setForeground(QBrush(IDLE_COLOR))
            reason = row['reasons'][column - 1]
            item.setToolTip(reason or mark)
            self.table.setItem(row_index, column, item)

        done_item = QTableWidgetItem(f"{row['done']}/{row['total']}")
        done_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        font = done_item.font()
        font.setBold(row['done'] == row['total'])
        done_item.setFont(font)
        if row['done'] == row['total']:
            done_item.setForeground(QBrush(DONE_COLOR))
        self.table.setItem(row_index, len(self.COLUMNS) - 1, done_item)

    # ------------------------------------------------------------------ 交互
    def open_progress_file(self):
        path = daily_state.write_progress_markdown() or daily_state.progress_file()
        if os.path.isfile(path):
            os.startfile(path)

    def showEvent(self, event):
        super().showEvent(event)
        # 每次切到这一页都重新读一次，任务跑完回来能直接看到最新进度
        self.refresh()

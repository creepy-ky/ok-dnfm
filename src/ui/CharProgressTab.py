"""「角色进度」页：照 ok-bd2 首页的版式展示今天的角色日常进度。

版式来自 ok-bd2 的「一键完成日常」：页头一行（标题 + 日期 + 灰色说明 + 重置/刷新）、
大号数字摘要卡（还剩几项 + 分段进度 + 主按钮），然后左右两栏——左边是角色名单
（圆形序号 + 完成数标签，默认滚到当前角色），右边是选中角色的五项明细（每项一行
标题 + 原因 + 状态标签）。

数据仍来自 :mod:`src.dnf.daily_state`：``configs/dnf_state.json`` 由「批量-角色日常」
和各个单任务共同写入，跨天自动清零，所以这里只读当天状态。
"""

import os
from datetime import date as date_type

from PySide6.QtCore import QPoint, QSize, QTimer, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ok.core.icons import Icon
from ok.ui.qt.kit import Button, Label, Pill, confirm, show_toast
from ok.ui.qt.kit.theme import set_style_property

from src.dnf import daily_state
from src.ui.style import layout
from src.ui.style.widgets import (
    DetailRow,
    Divider,
    IconBadge,
    PageHeader,
    SegmentProgress,
    StatBlock,
    StepRow,
    StyledTab,
    bare_card,
    card,
    chip,
)

WEEKDAYS = ('周一', '周二', '周三', '周四', '周五', '周六', '周日')

#: 五种日常在界面上的状态文案（``marks`` 里的符号决定配色）
STATE_TEXT = {'done': '已完成', 'fail': '失败或跳过', 'idle': '还没跑'}


def _format_date(value) -> str:
    """``2026-12-04`` → ``12月4日 周五``；解析不了就原样返回。"""

    try:
        parsed = date_type.fromisoformat(str(value))
    except (TypeError, ValueError):
        return str(value or '')
    return f'{parsed.month}月{parsed.day}日 {WEEKDAYS[parsed.weekday()]}'


def _mark_state(mark: str) -> str:
    return {'✓': 'done', '✗': 'fail'}.get(mark, 'idle')


def _plain_name(name: str) -> str:
    """名单里的名字带 ``01.`` 前缀，列表左边已经有序号了，这里把它去掉。"""

    head, _, rest = str(name).partition('.')
    return rest.strip() if head.isdigit() and rest.strip() else str(name)


def _describe(state: str, reason) -> str:
    """明细行的说明：只在原因里有中文时展示原因，否则退回状态文案。

    有些任务把 OCR 原文或标记键当成原因写进状态（例如 ``char_mail_0_101``），
    直接显示很怪，所以英文/纯符号的原因一律忽略。
    """

    text = str(reason or '').strip()
    if any('\u4e00' <= char <= '\u9fff' for char in text):
        return text
    return STATE_TEXT[state]


def _format_duration(seconds) -> str:
    """把秒数写成「12.3 秒」「2 分 10 秒」这样的中文用时。"""
    try:
        value = float(seconds)
    except (TypeError, ValueError):
        return ''
    if value < 0:
        return ''
    if value < 60:
        return f'{value:.1f} 秒'
    minutes, rest = divmod(int(round(value)), 60)
    if minutes < 60:
        return f'{minutes} 分 {rest} 秒'
    hours, minutes = divmod(minutes, 60)
    return f'{hours} 小时 {minutes} 分'


def _total_seconds(row) -> float:
    """该角色今天已经记录到的各项用时之和（秒）。"""
    total = 0.0
    for value in row.get('times') or ():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            total += float(value)
    return total


class CharacterList(QScrollArea):
    """角色列表滚动区。

    只报一个小的 sizeHint：清单有十几二十人，如果按内容总高去报，
    左边这张卡会硬把整行撑高，右边的明细卡就被拉出一大截空白。
    """

    def sizeHint(self):
        hint = super().sizeHint()
        return QSize(hint.width(), 300)

    def minimumSizeHint(self):
        return QSize(140, 120)


class CharProgressTab(StyledTab):
    """按角色列出今日五项日常的完成状态。"""

    icon = Icon.PEOPLE

    @property
    def name(self):
        return '角色进度'

    def __init__(self):
        super().__init__()
        self._rows: list[dict] = []
        self._rows_by_index: dict[int, StepRow] = {}
        self._detail_chips: dict[str, Label] = {}
        self._detail_rows: dict[str, DetailRow] = {}
        self._selected_index = None
        self._last_current = None
        self._syncing = False
        # 自动刷新：页面显示着就每 2 秒看一次状态文件，有变化才重建列表
        self._signature = None
        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(2000)
        self._auto_timer.timeout.connect(self._auto_refresh)

        self.header = PageHeader(
            '角色进度',
            subtitle='点任意一行看该角色的五项明细；进度由「批量-角色日常」写入，跨天清零。',
        )
        self.reset_button = self.header.add_button('重置所有角色记录', variant='subtle', size='small', icon='reset')
        self.reset_button.clicked.connect(self._reset_all)
        self.refresh_button = self.header.add_button('刷新', icon='refresh')
        self.refresh_button.clicked.connect(self.refresh)
        self.add_widget(self.header)

        self.add_widget(self._build_summary())
        self.addLayout(self._build_columns())
        self.refresh()

    # ------------------------------------------------------------- 界面搭法

    def _build_summary(self):
        summary_card, column = card('hero')
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(layout.GAP_XL)
        self.summary_figure = StatBlock('0/0', '今日完成')
        row.addWidget(self.summary_figure, 0, Qt.AlignmentFlag.AlignTop)

        text = QVBoxLayout()
        text.setContentsMargins(0, layout.GAP_XS, 0, 0)
        text.setSpacing(layout.GAP_XS)
        self.summary_title = Label('今日日常', 'subtitle')
        self.summary_desc = Label('', 'secondary', word_wrap=True)
        self.summary_progress = SegmentProgress(1, 0)
        text.addWidget(self.summary_title)
        text.addWidget(self.summary_desc)
        text.addSpacing(layout.GAP_XS)
        text.addWidget(self.summary_progress)
        row.addLayout(text, 1)

        self.open_button = Button('打开进度表', variant='primary', icon='folder')
        self.open_button.clicked.connect(self.open_progress_file)
        row.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(row)
        return summary_card

    def _build_columns(self):
        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(layout.GAP_LG)
        columns.addWidget(self._build_list_card(), 1)
        columns.addWidget(self._build_detail_card(), 1)
        return columns

    def _build_list_card(self):
        list_card, column = card()
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(layout.GAP_SM)
        head.addWidget(Label('角色名单', 'subtitle'))
        self.list_meta = Label('', 'caption')
        head.addWidget(self.list_meta)
        head.addStretch(1)
        column.addLayout(head)

        self.list_area = CharacterList()
        self.list_area.setFrameShape(QFrame.Shape.NoFrame)
        self.list_area.setWidgetResizable(True)
        self.list_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        # 让滚动区的 sizeHint 用自己的小尺寸，而不是 19 行内容的总高，
        # 否则左卡片会硬把整行撑高，右卡片的明细就被拉出一大截空白。
        self.list_body = QWidget()
        self.list_layout = QVBoxLayout(self.list_body)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(0)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.list_area.setWidget(self.list_body)
        # 滚动区自己不画底色，卡片的面色直接透出来（深色主题下这一点尤其明显）
        for widget in (self.list_area, self.list_area.viewport(), self.list_body):
            widget.setAutoFillBackground(False)
        column.addWidget(self.list_area, 1)
        return list_card

    def _build_detail_card(self):
        # 卡片左右不留白：标题行和明细行各自带 20，分隔线才能横跨整行
        detail_card = bare_card()
        column = QVBoxLayout(detail_card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(layout.GAP_MD)
        head.addWidget(IconBadge('users'), 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(layout.GAP_XS)
        self.detail_name = Label('—', 'subtitle')
        self.detail_meta = Label('', 'caption')
        text.addWidget(self.detail_name)
        text.addWidget(self.detail_meta)
        head.addLayout(text, 1)
        self.detail_pill = Pill('未开始')
        head.addWidget(self.detail_pill, 0, Qt.AlignmentFlag.AlignTop)
        self.detail_done_button = Button('标记完成', icon='check', variant='subtle', size='small')
        self.detail_done_button.setEnabled(False)
        self.detail_done_button.setToolTip('把选中的角色五项日常直接记为已完成（只改进度表，不动游戏）')
        self.detail_done_button.clicked.connect(self._mark_selected)
        head.addWidget(self.detail_done_button, 0, Qt.AlignmentFlag.AlignTop)
        self.detail_reset_button = Button('重置当前角色记录', icon='reset', variant='subtle', size='small')
        self.detail_reset_button.setEnabled(False)
        self.detail_reset_button.clicked.connect(self._reset_selected)
        head.addWidget(self.detail_reset_button, 0, Qt.AlignmentFlag.AlignTop)
        head_box = QVBoxLayout()
        # 标题行下面留 12，再压分隔线，否则线会贴着「今日 x/y」那行
        head_box.setContentsMargins(*layout.CARD_HEAD_MARGINS[:3], layout.GAP_MD)
        head_box.setSpacing(layout.GAP_SM)
        head_box.addLayout(head)
        column.addLayout(head_box)
        column.addWidget(Divider())

        # 五行明细贴在一起排（行底各有一条细线），中间不再留卡片行距
        rows = QVBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        for position, kind in enumerate(daily_state.KINDS):
            if position:
                # 跟「角色设置」一样用 1px 分隔线，而不是给每行加下边框（最后一行就不会多一条）
                rows.addWidget(Divider())
            status = chip(STATE_TEXT['idle'], 'idle')
            row = DetailRow(daily_state.LABELS[kind], STATE_TEXT['idle'], status)
            self._detail_chips[kind] = status
            self._detail_rows[kind] = row
            rows.addWidget(row)
        column.addLayout(rows)
        # 卡片跟着右栏一起被拉高，剩下的高度留在最后，别让标题行被撑开
        column.addStretch(1)

        return detail_card

    # ------------------------------------------------------------------ 数据
    @staticmethod
    def _make_signature(rows, state) -> tuple:
        """进度快照：只有它变了才重建列表，避免定时刷新把界面刷得闪。"""
        return (
            state.get('date'),
            state.get('current'),
            tuple(
                (row.get('index'), row.get('name'), row.get('done'),
                 tuple(row.get('marks') or ()), tuple(row.get('reasons') or ()),
                  tuple(row.get('times') or ()),
                  bool(row.get('current')))
                for row in rows
            ),
        )

    def refresh(self):
        rows = daily_state.progress_rows()
        state = daily_state.load_state()
        self._rows = rows
        self._signature = self._make_signature(rows, state)
        self.header.set_meta(_format_date(state.get('date')))

        done = sum(row['done'] for row in rows)
        total = sum(row['total'] for row in rows)
        left = total - done
        finished_chars = sum(1 for row in rows if row['done'] == row['total'])
        failed_chars = sum(1 for row in rows if '✗' in row['marks'])
        current = state.get('current')
        current_name = daily_state.roster_name(int(current)) if current is not None else '未记录'

        self.summary_figure.set_value(f'{done}/{total}')
        self.summary_title.setText('今日日常 · 全部完成' if left == 0 and total else f'今日日常 · 还剩 {left} 项')
        if rows:
            self.summary_desc.setText(
                f'当前角色 {current_name} · 名单 {len(rows)} 人 · 已跑完 {finished_chars} 人'
                + (f' · 有 {failed_chars} 人有失败' if failed_chars else '')
            )
        else:
            self.summary_desc.setText('还没有角色名单，先运行一次「批量-角色日常」或编辑 configs/characters.json。')
        self.summary_progress.set_progress(finished_chars, len(rows) or 1, failed_chars)

        self._rebuild_rows(current)
        self.list_meta.setText(f'共 {len(rows)} 人')

    def _rebuild_rows(self, current):
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows_by_index.clear()

        for row in self._rows:
            step = StepRow(badge=f"{row['index']:02d}", title=_plain_name(row['name']),
                           subtitle=self._row_subtitle(row), clickable=True)
            step.set_badge(f"{row['index']:02d}",
                           current=bool(row['current']),
                           failed='✗' in row['marks'])
            step.add_trailing(Pill(f"{row['done']}/{row['total']}", self._pill_tone(row)))
            step.clicked.connect(lambda index=row['index']: self._select(index))
            self._rows_by_index[row['index']] = step
            self.list_layout.addWidget(step)

        if not self._rows:
            self.list_layout.addWidget(Label('暂无角色', 'secondary'))

        target = self._target_selection(current, self._last_current, self._selected_index, self._rows)
        self._last_current = current
        self._select(target)

    @staticmethod
    def _target_selection(current, last_current, selected_index, rows):
        """重建列表时应该选中哪一行。

        批量任务把「当前角色」换到下一个时，光标跟着换到新角色；
        没换角色（只是某项进度变化）时，保留用户手动点选的那一行。
        """
        indexes = {row['index'] for row in rows}
        if current is not None and current != last_current:
            if current in indexes:
                return current
            return rows[0]['index'] if rows else None
        if selected_index is not None and selected_index in indexes:
            return selected_index
        if current is not None and current in indexes:
            return current
        return rows[0]['index'] if rows else None

    @staticmethod
    def _row_subtitle(row) -> str:
        if row['done'] == row['total']:
            text = f"今日 {row['done']}/{row['total']} 已全部完成"
        else:
            text = ''
            for position, mark in enumerate(row['marks']):
                if mark == '✗':
                    reason = row['reasons'][position]
                    text = reason or f"{daily_state.LABELS[daily_state.KINDS[position]]}失败"
                    break
            if not text:
                text = '今天还没开始' if row['done'] == 0 else f"今日 {row['done']}/{row['total']}"
        total = _total_seconds(row)
        if total > 0:
            text += f" · 总用时 {_format_duration(total)}"
        return text

    @staticmethod
    def _pill_tone(row) -> str:
        if row['done'] == row['total']:
            return 'success'
        if '✗' in row['marks']:
            return 'danger'
        return 'neutral'

    # ------------------------------------------------------------------ 选中
    def _select(self, index):
        """高亮一行并把它填进右侧明细。"""

        target = None
        for row in self._rows:
            if row['index'] == index:
                target = row
                break
        if target is None and self._rows:
            target = self._rows[0]
        self._selected_index = target['index'] if target else None
        if hasattr(self, 'detail_reset_button'):
            # 没有角色可重置时按钮变灰，避免点了没反应
            self.detail_reset_button.setEnabled(self._selected_index is not None)
        if hasattr(self, 'detail_done_button'):
            self.detail_done_button.setEnabled(self._selected_index is not None)
        for row_index, step in self._rows_by_index.items():
            step.set_selected(row_index == self._selected_index)
        if self._selected_index is not None:
            # 布局还没算完就滚是滚不动的，等一小会儿再按行位置直接设滚动条。
            # 这里只记序号：刷新可能重建行，闭包里拿旧控件会撞上已删除的 C++ 对象。
            QTimer.singleShot(60, lambda: self._reveal_index(self._selected_index))

        if target is None:
            self.detail_name.setText('—')
            self.detail_meta.setText('还没有角色')
            self.detail_pill.setText('未开始')
            return

        self.detail_name.setText(f"{target['index']:02d}. {_plain_name(target['name'])}")
        meta = f"今日 {target['done']}/{target['total']}"
        total = _total_seconds(target)
        if total > 0:
            meta += f" · 总用时 {_format_duration(total)}"
        self.detail_meta.setText(meta)
        self.detail_pill.setText(f"{target['done']}/{target['total']}")
        self.detail_pill.set_tone(self._pill_tone(target))

        times = target.get('times') or ()
        for position, kind in enumerate(daily_state.KINDS):
            mark = target['marks'][position]
            reason = target['reasons'][position]
            state = _mark_state(mark)
            status = self._detail_chips[kind]
            status.setText('已完成' if state == 'done' else '失败' if state == 'fail' else '还没跑')
            set_style_property(status, 'state', state)
            row = self._detail_rows.get(kind)
            if row is not None:
                text = _describe(state, reason)
                parts = []
                # 说明跟右边的状态标签一样就没必要再写一遍（「还没跑 / 还没跑」）
                if text != status.text():
                    parts.append(text)
                duration = _format_duration(times[position]) if position < len(times) else ''
                if duration:
                    parts.append(f'用时 {duration}')
                row.set_description(' · '.join(parts))

    def _reveal_index(self, index):
        widget = self._rows_by_index.get(index)
        if widget is None:
            return
        try:
            self._reveal(widget)
        except RuntimeError:  # 行已经被重建掉了
            pass

    def _reveal(self, widget):
        """把选中的行滚进可视区（布局完成后按行位置直接设滚动条最稳）。"""

        if widget is None or not widget.isVisible():
            return
        viewport = self.list_area.viewport()
        top = widget.mapTo(viewport, QPoint(0, 0)).y()
        if 0 <= top and top + widget.height() <= viewport.height():
            return
        self.list_area.verticalScrollBar().setValue(max(0, widget.y() - layout.GAP_XS))

    # ------------------------------------------------------------------ 交互
    def _reset_all(self):
        if not confirm(self, '重置所有角色记录',
                       '把所有角色今天的五项日常记录清空？下次运行会从第一个角色重新开始。',
                       ok_text='全部重置', danger=True):
            return
        daily_state.reset_all_characters()
        self.refresh()
        show_toast(self, '已重置所有角色的今日记录', tone='success')

    def _reset_selected(self):
        if self._selected_index is None:
            return
        name = daily_state.roster_name(int(self._selected_index))
        if not confirm(self, '重置当前角色记录', f'把 {name} 的五项日常记录清空？下次运行会重新开始。', ok_text='重置', danger=True):
            return
        daily_state.reset_character(int(self._selected_index))
        self.refresh()
        show_toast(self, f'已重置 {name} 的今日记录', tone='success')

    def _mark_selected(self):
        """把选中的角色一键记成五项全完成（手动补记，不操作游戏）。"""

        if self._selected_index is None:
            return
        index = int(self._selected_index)
        name = daily_state.roster_name(index)
        if not confirm(self, '标记当前角色完成',
                       f'把 {name} 的五项日常都记成已完成？\n只改进度表，不会操作游戏。',
                       ok_text='标记完成'):
            return
        if not daily_state.mark_character_done(index):
            show_toast(self, '没有可标记的角色', tone='error')
            return
        self.refresh()
        show_toast(self, f'已把 {name} 标记为五项全完成', tone='success')

    def reload_roster(self):
        """名单被「开发 → 角色名单」改过之后，由那边直接调用来重建列表。"""

        self.refresh()

    def open_progress_file(self):
        path = daily_state.write_progress_markdown() or daily_state.progress_file()
        if os.path.isfile(path):
            os.startfile(path)

    def showEvent(self, event):
        super().showEvent(event)
        # 每次切到这一页都重新读一次，任务跑完回来能直接看到最新进度
        self.refresh()
        if not self._auto_timer.isActive():
            self._auto_timer.start()

    def hideEvent(self, event):
        # 页面不可见时停掉定时器，不占资源
        if self._auto_timer.isActive():
            self._auto_timer.stop()
        super().hideEvent(event)

    def _auto_refresh(self):
        """批量任务运行中定时刷新：状态没变就不动，变了才重建。"""
        if not self.isVisible():
            return
        rows = daily_state.progress_rows()
        if not rows and self._rows:
            # 文件正被写入/读失败时不把已有列表清空
            return
        state = daily_state.load_state()
        signature = self._make_signature(rows, state)
        if signature == self._signature:
            return
        self.refresh()

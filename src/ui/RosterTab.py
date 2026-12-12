"""「角色名单」页：在「开发」分组里编辑全部角色。

名单是整条链路的源头：``批量-角色日常`` 按序号扫选角面板、``切换-下个角色`` 找下一个可刷
商店的角色、``角色设置`` 的勾选行、``角色进度`` 的列表，全都来自
:func:`src.dnf.daily_state.load_roster`。

因为名单在程序启动时就被各页面读进内存了，这里改完不即时生效——保存后提示重启软件，
重启后「角色进度」「角色设置」就会按新名单显示。
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ok.core.icons import Icon
from ok.ui.qt.kit import Button, Label, show_toast

from src.dnf import daily_state
from src.ui.style import layout
from src.ui.style.widgets import InfoBanner, PageHeader, StyledTab, bare_card

#: 内置默认名单（随仓库分发；用户删掉自己的名单时可以拿它兜底）
BUILTIN_ROSTER = os.path.join(daily_state.app_root(), 'assets', 'characters.json')


class RosterTab(StyledTab):
    """编辑角色名单：改名、增删、调顺序。"""

    icon = Icon.PEOPLE
    #: 挂到左侧「开发」分组（见 src/ui/section_patch.py）
    section = 'develop'

    @property
    def name(self):
        return '角色名单'

    def __init__(self):
        super().__init__()
        #: [{'original': 行原名, 'widget': QLineEdit}, ...]
        self.rows: list[dict] = []

        self.header = PageHeader(
            '角色名单',
            subtitle='这里的顺序就是批量任务扫角色的顺序。保存后会立刻重读名单，'
                     '「角色进度」「角色设置」跟着刷新；正在运行的任务也是按最新名单匹配昵称。',
        )
        self.reload_button = self.header.add_button('重新读取', variant='subtle', size='small',
                                                    icon='refresh')
        self.reload_button.clicked.connect(self.reload)
        self.save_button = self.header.add_button('保存', variant='primary', size='small', icon='check')
        self.save_button.clicked.connect(self.save)
        self.add_widget(self.header)

        self.banner = InfoBanner(
            '名单已保存并重新读取：角色进度、角色设置已按新名单刷新，不需要重启软件。',
            tone='accent',
            icon_name='info')
        self.banner.setVisible(False)
        self.add_widget(self.banner)

        self.add_widget(self._build_card())
        self.reload()

    # ------------------------------------------------------------- 界面搭法
    def _build_card(self):
        list_card = bare_card()
        outer = QVBoxLayout(list_card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(*layout.CARD_HEAD_MARGINS)
        head.setSpacing(layout.GAP_SM)
        head.addWidget(Label('角色名单', 'subtitle'))
        self.summary = Label('', 'caption')
        head.addWidget(self.summary)
        head.addStretch(1)
        add_button = Button('新增角色', variant='subtle', size='small', icon='check')
        add_button.clicked.connect(self.add_row)
        head.addWidget(add_button)
        default_button = Button('恢复内置默认', variant='subtle', size='small', icon='reset')
        default_button.clicked.connect(self.restore_builtin)
        head.addWidget(default_button)
        outer.addLayout(head)

        scroll = QScrollArea(list_card)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(*layout.LIST_BODY_MARGINS)
        self.body_layout.setSpacing(0)
        scroll.setWidget(self.body)
        # 滚动区不自绘底色，露出卡片本体（深色主题下不这样就有一块白）
        for widget in (scroll, scroll.viewport(), self.body):
            widget.setAutoFillBackground(False)
        outer.addWidget(scroll, 1)
        return list_card

    def _clear_body(self):
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _row_widget(self, position, entry):
        """一行：序号 + 昵称输入框 + 上移/下移/删除。"""

        row = QWidget(self.body)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(*layout.LIST_ROW_MARGINS)
        row_layout.setSpacing(layout.ROW_GAP)

        badge = Label(f'{position:02d}', role='caption')
        badge.setObjectName('stepBadge')
        badge.setFixedSize(layout.BADGE_SIZE, layout.BADGE_SIZE)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row_layout.addWidget(badge)

        edit = QLineEdit(entry['name'], row)
        edit.setPlaceholderText('角色昵称（游戏里选角面板显示的名字）')
        edit.setMinimumWidth(layout.NAME_MIN_WIDTH)
        entry['widget'] = edit
        row_layout.addWidget(edit, 1)

        up = Button('上移', variant='subtle', size='small')
        up.clicked.connect(lambda _checked=False, i=position - 1: self.move_row(i, -1))
        row_layout.addWidget(up)
        down = Button('下移', variant='subtle', size='small')
        down.clicked.connect(lambda _checked=False, i=position - 1: self.move_row(i, 1))
        row_layout.addWidget(down)
        delete = Button('删除', variant='danger', size='small')
        delete.clicked.connect(lambda _checked=False, i=position - 1: self.delete_row(i))
        row_layout.addWidget(delete)
        return row

    def _toast(self, message, tone='neutral'):
        show_toast(self, message, tone=tone)

    def _render(self):
        self._clear_body()
        if not self.rows:
            self.body_layout.addWidget(Label('名单是空的，点右上角「新增角色」加一个', role='secondary'))
            self.rows = []
            self.rows = [dict(entry) for entry in self.rows]
        for position, entry in enumerate(self.rows, start=1):
            self.body_layout.addWidget(self._row_widget(position, entry))
        self.summary.setText(f'共 {len(self.rows)} 个角色')

    # ------------------------------------------------------------- 数据
    def _sync_from_edits(self):
        for entry in self.rows:
            widget = entry.get('widget')
            if widget is not None:
                entry['name'] = widget.text()

    def reload(self):
        """丢掉未保存的改动，重新从磁盘读名单。"""

        self.rows = [{'original': character['name'], 'name': character['name'], 'widget': None}
                     for character in daily_state.load_roster()]
        self.banner.setVisible(False)
        self._render()

    def restore_builtin(self):
        """用随仓库分发的 assets/characters.json 覆盖当前编辑内容（还要点保存才落盘）。"""

        import json

        try:
            with open(BUILTIN_ROSTER, 'r', encoding='utf-8') as file:
                data = json.load(file)
        except (OSError, ValueError) as error:  # noqa: BLE001 - 读不到就提示一下
            self._toast(f'读不到内置默认名单：{error}')
            return
        characters = data.get('characters') if isinstance(data, dict) else None
        if not characters:
            self._toast('内置默认名单是空的')
            return
        self.rows = [{'original': str(item.get('name') or '').strip(),
                      'name': str(item.get('name') or '').strip(),
                      'widget': None} for item in characters]
        self.banner.setVisible(False)
        self._render()
        self._toast(f'已载入内置默认名单（{len(self.rows)} 个），点「保存」才会生效')

    def add_row(self):
        self._sync_from_edits()
        self.rows.append({'original': '', 'name': '', 'widget': None})
        self._render()

    def move_row(self, position, step):
        self._sync_from_edits()
        target = position + step
        if position < 0 or position >= len(self.rows) or target < 0 or target >= len(self.rows):
            return
        self.rows[position], self.rows[target] = self.rows[target], self.rows[position]
        self._render()

    def delete_row(self, position):
        self._sync_from_edits()
        if 0 <= position < len(self.rows):
            removed = self.rows.pop(position)
            self._render()
            name = (removed.get('name') or '').strip()
            if name:
                self._toast(f'已移出「{name}」（点「保存」才会落盘）')

    def save(self):
        self._sync_from_edits()
        names = [entry['name'] for entry in self.rows]
        _, error = daily_state.normalize_roster_names(names)
        if error:
            self._toast(error)
            return
        # 保留「行原名 → 新名」的对应关系，让「角色设置」里的勾选跟着名字走
        renames = {}
        for entry in self.rows:
            original = (entry.get('original') or '').strip()
            name = (entry.get('name') or '').strip()
            if original and name and original != name:
                renames[original] = name
        try:
            payload = daily_state.save_roster(names, renames=renames)
        except ValueError as error:  # noqa: BLE001 - 校验失败直接提示
            self._toast(str(error))
            return
        except OSError as error:  # noqa: BLE001 - 写盘失败（文件被占用等）
            self._toast(f'保存名单失败：{error}')
            return
        self.rows = [{'original': character['name'], 'name': character['name'], 'widget': None}
                     for character in daily_state.load_roster()]
        self._render()
        synced = self._notify_pages()
        self.banner.setVisible(True)
        if synced:
            self._toast(f'已保存 {payload["total"]} 个角色，其它页面已按新名单刷新', tone='success')
        else:
            self._toast(f'已保存 {payload["total"]} 个角色', tone='success')

    def _notify_pages(self):
        """让已经打开的页面重读名单（角色进度 / 角色设置 / 以后加的同类页面）。"""

        window = self.window()
        pages = getattr(window, '_pages', None) or {}
        synced = 0
        for page in pages.values():
            if page is self:
                continue
            hook = getattr(page, 'reload_roster', None)
            if not callable(hook):
                continue
            try:
                hook()
                synced += 1
            except Exception:  # noqa: BLE001 - 单个页面刷新失败不该让保存失败
                continue
        return synced

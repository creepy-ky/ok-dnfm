"""「游戏按键」页：按游戏里「技能键设置」的版式，把方向键和技能键绑上去。

版式照游戏内的面板来：左边方向键摆成十字（↑ 在上，← ↓ → 在下），右边技能位
按 6 / 7 / 7 三排铺开，每一格显示当前绑定的键；点一格、按一下新键就保存。
绑定存在 ``configs/game_keys.json``。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ok.core.icons import Icon
from ok.ui.qt.kit import Button, Label, show_toast
from ok.ui.qt.kit.cards import Card as KitCard
from ok.ui.qt.widget.CustomTab import CustomTab

from src.dnf import game_keys
from src.ui.style.widgets import PageHeader

#: 技能位分三排，和游戏里一致：7 / 7 / 7
_SKILL_ROWS = (7, 7, 7)

#: Qt 里带名字的特殊键
_SPECIAL = {
    Qt.Key.Key_Up: 'UP', Qt.Key.Key_Down: 'DOWN', Qt.Key.Key_Left: 'LEFT', Qt.Key.Key_Right: 'RIGHT',
    Qt.Key.Key_Space: 'SPACE', Qt.Key.Key_Return: 'ENTER', Qt.Key.Key_Enter: 'ENTER',
    Qt.Key.Key_Tab: 'TAB', Qt.Key.Key_Escape: 'ESC',
}


def _key_name(event):
    """把一次按键事件变成 ``game_keys`` 里的键名；不认识的返回空串。"""

    key = event.key()
    if key in _SPECIAL:
        return _SPECIAL[key]
    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        return chr(ord('A') + key - Qt.Key.Key_A)
    if Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
        return chr(ord('0') + key - Qt.Key.Key_0)
    if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
        return 'F%d' % (key - Qt.Key.Key_F1 + 1)
    text = (event.text() or '').strip().upper()
    if len(text) == 1 and text.isalnum():
        return text
    symbol = (event.text() or '').strip()
    if symbol in game_keys.SYMBOL_KEYS:
        return symbol
    return ''


class KeyButton(Button):
    """方块按键：点一下变成「请按键…」，按下目标键就回调出去。"""

    def __init__(self, key, on_capture, side=64, parent=None):
        super().__init__(game_keys.key_label(key), variant='secondary', size='normal', parent=parent)
        self._on_capture = on_capture
        self._capturing = False
        self._key = key
        self.setFixedSize(side, side)
        self.clicked.connect(self._start)

    def set_key(self, key):
        self._capturing = False
        self._key = key
        self.setText(game_keys.key_label(key))

    def _start(self):
        self._capturing = True
        self.setText('…')
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event):
        if not self._capturing:
            super().keyPressEvent(event)
            return
        if event.key() == Qt.Key.Key_Escape:
            self._capturing = False
            self.set_key(self._key)
            self.clearFocus()
            return
        name = _key_name(event)
        if not name:
            event.ignore()
            return
        self._capturing = False
        self.clearFocus()
        self.set_key(name)
        self._on_capture(name)


class GameKeysTab(CustomTab):
    """方向键十字 + 技能位三排。"""

    icon = Icon.GAME
    #: 让 MainWindow 把这一页挂到「开发」分组（见 src/ui/section_patch.py）
    section = 'develop'

    @property
    def name(self):
        return '游戏按键'

    def __init__(self):
        super().__init__()
        self._buttons = {}
        self.vBoxLayout.setSpacing(16)

        self.header = PageHeader(
            '游戏按键',
            subtitle='按游戏里「技能键设置」的键位来绑：点一格、按一下游戏里现在用的键，立刻保存。',
        )
        self.reset_button = self.header.add_button('恢复默认', variant='subtle', size='small', icon='reset')
        self.reset_button.clicked.connect(self._reset)
        self.add_widget(self.header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(16)
        body.addWidget(self._build_direction_card(), 0)
        body.addWidget(self._build_skill_card(), 1)
        self.addLayout(body)
        self._load()

    # ------------------------------------------------------------- 界面搭法
    def _card(self, title, hint=None):
        card = KitCard(look='default')
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(Label(title, role='body'))
        if hint:
            layout.addWidget(Label(hint, role='caption'))
        return card, layout

    def _tile(self, key_id, caption, side, parent):
        """一格：方块按钮 + 下面的小字说明。"""

        cell = QWidget(parent)
        layout = QVBoxLayout(cell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        button = KeyButton('', lambda key, item=key_id: self._capture(item, key), side=side)
        self._buttons[key_id] = button
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        if caption:
            text = Label(caption, role='caption')
            text.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            layout.addWidget(text)
        return cell

    def _build_direction_card(self):
        card, layout = self._card('方向键', '和游戏里一样摆成十字')
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        # ↑ 在上；(1,0)=← (1,1)=↓ (1,2)=→
        placements = {'up': (0, 1), 'left': (1, 0), 'down': (1, 1), 'right': (1, 2)}
        for key_id, label, _default in game_keys.DIRECTIONS:
            row, column = placements[key_id]
            grid.addWidget(self._tile(key_id, label, 58, card), row, column)
        layout.addLayout(grid)
        layout.addStretch(1)
        return card

    def _build_skill_card(self):
        card, layout = self._card('技能键', '默认对应游戏里 - ` [ 3 4 5 6 / Q W E R T X C / A S D F G B V')
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        skills = [item for item in game_keys.default_bindings() if item['group'] == 'skill']
        position = 0
        for row, count in enumerate(_SKILL_ROWS):
            for column in range(count):
                if position >= len(skills):
                    break
                item = skills[position]
                grid.addWidget(self._tile(item['id'], str(position + 1), 60, card), row, column)
                position += 1
        layout.addLayout(grid)
        layout.addStretch(1)
        return card

    # ------------------------------------------------------------------ 数据
    def _load(self):
        for item in game_keys.load_bindings():
            button = self._buttons.get(item['id'])
            if button is not None:
                button.set_key(item['key'])

    def _capture(self, key_id, key):
        items = game_keys.set_binding(key_id, key)
        name = next((item['name'] for item in items if item['id'] == key_id), key_id)
        self._load()
        show_toast(self, f'已把「{name}」绑到 {game_keys.key_label(key)}', tone='success', duration=2200)

    def _reset(self):
        game_keys.reset_bindings()
        self._load()
        show_toast(self, '已恢复默认键位', tone='success')

    def showEvent(self, event):
        super().showEvent(event)
        self._load()

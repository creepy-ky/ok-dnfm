"""ok-bd2 风格的页面零件。

这些部件都直接搭在 ok-script 的 ``kit`` 上（Label/Button/Pill/Card 那一套），
只是把 ok-bd2 网页端的排版习惯搬过来：页头一行标题加日期、大号数字摘要、
分段进度条、浅蓝信息横幅、带圆形序号的列表行。
"""

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ok.ui.qt.kit.buttons import Button
from ok.ui.qt.kit.icons import icon as kit_icon
from ok.ui.qt.kit.labels import Label
from ok.ui.qt.kit.theme import set_style_property, theme

CHIP_STATES = ('done', 'fail', 'idle', 'live')


class Divider(QFrame):
    """一条 1px 的分隔线（颜色取 ``separator`` 令牌）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('divider')
        self.setFixedHeight(1)


class PageHeader(QWidget):
    """页头：``标题 + 日期`` 一行，下面一行灰色说明，右侧放操作按钮。"""

    def __init__(self, title: str, meta: str = '', subtitle: str = '', parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.title_label = Label(title, 'display', self)
        self.meta_label = Label(meta, 'caption', self)
        self.meta_label.setVisible(bool(meta))
        row.addWidget(self.title_label)
        row.addWidget(self.meta_label, 0, Qt.AlignmentFlag.AlignBottom)
        row.addStretch(1)
        self.actions = QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(8)
        row.addLayout(self.actions)
        column.addLayout(row)

        self.subtitle_label = Label(subtitle, 'secondary', self, word_wrap=True)
        self.subtitle_label.setVisible(bool(subtitle))
        column.addWidget(self.subtitle_label)

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions.addWidget(widget)
        return widget

    def add_button(self, text: str, variant: str = 'secondary', icon=None, size: str = 'normal') -> Button:
        return self.add_action(Button(text, icon=icon, variant=variant, size=size))

    def set_meta(self, text: str) -> None:
        self.meta_label.setText(text)
        self.meta_label.setVisible(bool(text))

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))


class StatBlock(QWidget):
    """大号数字 + 下方小字说明，ok-bd2 摘要卡里的「0/8 今日完成」。

    大号数字不在 ok-script 的 ``ROLES`` 里，所以这里直接用 ``QLabel`` 挂
    ``role="figure"`` 属性——样式表照样能选中它。
    """

    def __init__(self, value: str = '', caption: str = '', parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        self.value_label = QLabel(value, self)
        self.value_label.setProperty('role', 'figure')
        self.caption_label = QLabel(caption, self)
        self.caption_label.setProperty('role', 'figure-sub')
        column.addWidget(self.value_label)
        column.addWidget(self.caption_label)

    def set_value(self, value: str) -> None:
        self.value_label.setText(value)

    def set_caption(self, caption: str) -> None:
        self.caption_label.setText(caption)


class SegmentProgress(QWidget):
    """分段进度条：每件日常一段，完成蓝色、失败红色、未跑灰色。

    ok-bd2 的首页摘要就是这么画的，比一条通长的 QProgressBar 更容易看出还剩几项。
    """

    HEIGHT = 6
    GAP = 4

    def __init__(self, total: int = 1, done: int = 0, failed: int = 0, parent=None):
        super().__init__(parent)
        self._total = max(1, int(total))
        self._done = int(done)
        self._failed = int(failed)
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(60)
        theme.changed.connect(self.update)

    def set_progress(self, done: int, total: int = None, failed: int = 0) -> None:
        self._done = int(done)
        self._failed = int(failed)
        if total is not None:
            self._total = max(1, int(total))
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        total = self._total
        width = self.width() - self.GAP * (total - 1)
        if width <= 0:
            return
        segment = width / total
        radius = self.HEIGHT / 2
        accent = theme.accent()
        danger = theme.color('danger')
        empty = QColor(theme.color('border_strong'))
        for position in range(total):
            if position < self._failed:
                color = danger
            elif position < self._done:
                color = accent
            else:
                color = empty
            painter.setBrush(color)
            painter.drawRoundedRect(
                QRectF(position * (segment + self.GAP), 0, segment, self.HEIGHT), radius, radius)


class InfoBanner(QFrame):
    """浅蓝信息横幅：左侧一个图标，右侧可以挂一个按钮。"""

    def __init__(self, text: str = '', tone: str = 'accent', icon_name: str = 'info', parent=None):
        super().__init__(parent)
        self.setObjectName('infoBanner')
        self.setProperty('tone', tone)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)
        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(16, 16)
        self._icon_name = icon_name
        self._refresh_icon()
        layout.addWidget(self.icon_label, 0, Qt.AlignmentFlag.AlignTop)
        self.text_label = Label(text, 'secondary', self, word_wrap=True)
        layout.addWidget(self.text_label, 1)
        self.actions = QHBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)
        self.actions.setSpacing(8)
        layout.addLayout(self.actions)
        theme.changed.connect(self._refresh_icon)

    def _refresh_icon(self) -> None:
        token = 'warning' if self.property('tone') == 'warning' else 'accent'
        pixmap = kit_icon(self._icon_name, token).pixmap(QSize(16, 16), self.devicePixelRatioF())
        self.icon_label.setPixmap(pixmap)

    def set_text(self, text: str) -> None:
        self.text_label.setText(text)

    def add_action(self, widget: QWidget) -> QWidget:
        self.actions.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget

    def add_button(self, text: str, variant: str = 'secondary', size: str = 'small') -> Button:
        return self.add_action(Button(text, variant=variant, size=size))


class IconBadge(QLabel):
    """圆角方形图标徽章（浅主色底 + 主色图标），ok-bd2 详情卡左上角那个。"""

    def __init__(self, icon_name: str, size: int = 30, token: str = 'accent', parent=None):
        super().__init__(parent)
        self.setObjectName('iconBadge')
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_name = icon_name
        self._token = token
        self._refresh()
        theme.changed.connect(self._refresh)

    def _refresh(self) -> None:
        side = max(12, self.width() - 12)
        self.setPixmap(kit_icon(self._icon_name, self._token).pixmap(QSize(side, side), self.devicePixelRatioF()))


def chip(text: str, state: str = 'idle', parent=None) -> Label:
    """一个状态小标签：``state`` 取 done / fail / idle / live。"""

    if state not in CHIP_STATES:
        raise ValueError(f'unknown chip state: {state!r}')
    label = Label(text, 'chip', parent)
    label.setProperty('state', state)
    label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return label


class StepRow(QFrame):
    """列表行：圆形序号 + 标题/说明 + 一排小标签 + 右侧控件，整行可点。"""

    clicked = Signal()

    def __init__(self, badge: str = '', title: str = '', subtitle: str = '', parent=None, clickable: bool = True):
        super().__init__(parent)
        self.setObjectName('stepRow')
        self.setProperty('selected', False)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumHeight(54)
        self._clickable = clickable
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 12, 8)
        layout.setSpacing(12)
        self.badge_label = QLabel(badge, self)
        self.badge_label.setObjectName('stepBadge')
        self.badge_label.setFixedSize(26, 26)
        self.badge_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge_label.setProperty('current', False)
        self.badge_label.setProperty('failed', False)
        layout.addWidget(self.badge_label, 0, Qt.AlignmentFlag.AlignVCenter)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        self.title_label = Label(title, 'strong', self)
        self.subtitle_label = Label(subtitle, 'caption', self)
        self.subtitle_label.setVisible(bool(subtitle))
        text.addWidget(self.title_label)
        text.addWidget(self.subtitle_label)
        layout.addLayout(text, 0)
        layout.addStretch(1)

        self.chips = QHBoxLayout()
        self.chips.setContentsMargins(0, 0, 0, 0)
        self.chips.setSpacing(6)
        layout.addLayout(self.chips)
        self.trailing = QHBoxLayout()
        self.trailing.setContentsMargins(0, 0, 0, 0)
        self.trailing.setSpacing(8)
        layout.addLayout(self.trailing)

    # ---------------------------------------------------------------- 内容
    def set_badge(self, text: str, current: bool = False, failed: bool = False) -> None:
        self.badge_label.setText(text)
        set_style_property(self.badge_label, 'current', current)
        set_style_property(self.badge_label, 'failed', failed)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))

    def add_chip(self, widget: QWidget) -> QWidget:
        self.chips.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget

    def clear_chips(self) -> None:
        while self.chips.count():
            item = self.chips.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def add_trailing(self, widget: QWidget) -> QWidget:
        self.trailing.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget

    def set_selected(self, selected: bool) -> None:
        set_style_property(self, 'selected', bool(selected))

    # ---------------------------------------------------------------- 点击
    def mouseReleaseEvent(self, event) -> None:
        if self._clickable and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


def card_title(text: str, meta: str = '', right: QWidget = None, parent=None) -> QWidget:
    """卡片内部的第一行：标题 + 计数 + 右侧控件。"""

    holder = QWidget(parent)
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    layout.addWidget(Label(text, 'subtitle', holder))
    if meta:
        layout.addWidget(Label(meta, 'caption', holder))
    layout.addStretch(1)
    if right is not None:
        layout.addWidget(right, 0, Qt.AlignmentFlag.AlignVCenter)
    return holder

class DetailRow(QFrame):
    """紧凑明细行：左侧「标题 + 说明」，右侧控件，行底一条细线。

    比 ok-script 的 ``SettingRow`` 更适合「五项日常」这种一屏要放好几条的场合。
    """

    def __init__(self, title: str, description: str = '', control: QWidget = None, parent=None):
        super().__init__(parent)
        self.setObjectName('detailRow')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 9, 0, 10)
        layout.setSpacing(12)

        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(3)
        self.title_label = Label(title, 'strong', self)
        self.description_label = Label(description, 'secondary', self, word_wrap=True)
        self.description_label.setVisible(bool(description))
        column.addWidget(self.title_label)
        column.addWidget(self.description_label)
        layout.addLayout(column, 1)

        self.control = control
        if control is not None:
            layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)

    def set_description(self, text: str) -> None:
        self.description_label.setText(text)
        self.description_label.setVisible(bool(text))

"""「角色设置」页：给每个角色勾选要跑哪些日常。

以前这些复选框是「批量-角色日常」任务自己的配置项，藏在「运行 → 任务」里；现在搬到
独立的「游戏 → 角色设置」页面，批量和单任务都从这里读同一份数据：

* 勾选结果存在 ``configs/character_daily.json``，**按角色昵称**保存，
  所以名单重排（改顺序、插号）不会让勾选错位；
* 一个角色五项全不勾 = 跳过这个角色；
* 名单里没配置过的角色按「五项全开」处理。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ok.core.icons import Icon
from ok.ui.qt.kit import Button, Label, show_toast

from src.dnf import daily_state
from src.ui.style import layout
from src.ui.style.widgets import Divider, PageHeader, StyledTab, bare_card


class CharacterSettingsTab(StyledTab):
    """每个角色一行的日常勾选。"""

    icon = Icon.PEOPLE

    @property
    def name(self):
        return '角色设置'

    def __init__(self):
        super().__init__()
        self._boxes: dict[int, dict[str, QCheckBox]] = {}
        self._names: dict[int, str] = {}

        self.header = PageHeader(
            '角色设置',
            subtitle='勾选每个角色要跑哪些日常；「批量-角色日常」按这里的勾选执行，五项全不勾 = 跳过该角色。',
        )
        self.all_button = self.header.add_button('全部勾选', variant='subtle', size='small', icon='check')
        self.all_button.clicked.connect(lambda: self._set_all(True))
        self.none_button = self.header.add_button('全部取消', variant='subtle', size='small', icon='reset')
        self.none_button.clicked.connect(lambda: self._set_all(False))
        self.refresh_button = self.header.add_button('刷新', icon='refresh')
        self.refresh_button.clicked.connect(self.refresh)
        self.add_widget(self.header)

        self.add_widget(self._build_kind_card())
        self.add_widget(self._build_card())
        self.refresh()

    # ------------------------------------------------------------- 界面搭法
    def _build_kind_card(self):
        """按任务项批量勾选：选一个任务项，对它执行全部勾选 / 全部取消。"""

        kind_card = bare_card()
        row = QHBoxLayout(kind_card)
        row.setContentsMargins(*layout.CARD_MARGINS)
        row.setSpacing(layout.ROW_GAP)
        row.addWidget(Label('按任务项批量：', role='secondary'))
        self.kind_combo = QComboBox(kind_card)
        self.kind_combo.setMinimumWidth(layout.COMBO_MIN_WIDTH)
        for kind in daily_state.KINDS:
            self.kind_combo.addItem(daily_state.LABELS[kind])
        row.addWidget(self.kind_combo)
        yes = Button('全部勾选', variant='subtle', size='small', icon='check')
        yes.clicked.connect(lambda: self._set_kind(self.kind_combo.currentText(), True))
        row.addWidget(yes)
        no = Button('全部取消', variant='subtle', size='small', icon='reset')
        no.clicked.connect(lambda: self._set_kind(self.kind_combo.currentText(), False))
        row.addWidget(no)
        row.addWidget(Label('只影响所选任务项，其它项保持不动', role='caption'))
        row.addStretch(1)
        return kind_card

    def _set_kind(self, label_text, enabled):
        if not label_text:
            return
        daily_state.set_label_for_all_characters(label_text, enabled)
        self.refresh()
        self._status(f'已把「{label_text}」对全部角色{"勾选" if enabled else "取消"}')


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
        self._boxes = {}
        self._names = {}

    def _build_row(self, index, name, labels):
        """一行：序号 + 昵称 + 五个复选框。"""

        row = QWidget(self.body)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(*layout.LIST_ROW_MARGINS)
        row_layout.setSpacing(layout.ROW_GAP)

        badge = Label(f'{index:02d}', role='caption')
        badge.setObjectName('stepBadge')
        badge.setFixedSize(layout.BADGE_SIZE, layout.BADGE_SIZE)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row_layout.addWidget(badge)

        title = Label(name, role='strong')
        title.setMinimumWidth(layout.NAME_MIN_WIDTH)
        row_layout.addWidget(title)
        row_layout.addStretch(1)

        boxes = {}
        checked_labels = set(labels)
        for kind in daily_state.KINDS:
            label_text = daily_state.LABELS[kind]
            box = QCheckBox(label_text, row)
            box.setChecked(label_text in checked_labels)
            box.stateChanged.connect(lambda _state, i=index: self._on_toggle(i))
            row_layout.addWidget(box)
            boxes[label_text] = box

        self._boxes[index] = boxes
        self._names[index] = name
        return row

    # ------------------------------------------------------------- 数据
    def refresh(self):
        self._clear_body()
        roster = daily_state.load_roster()
        choices = daily_state.load_daily_choices()
        if not roster:
            self.body_layout.addWidget(Label('没有读到角色名单（configs/characters.json）', role='secondary'))
            self.summary.setText('角色名单为空')
            return
        for position, entry in enumerate(roster):
            index = entry['index']
            if position:
                divider = Divider(self.body)
                self.body_layout.addWidget(divider)
            labels = choices.get(entry['name'], list(daily_state.LABELS.values()))
            self.body_layout.addWidget(self._build_row(index, entry['name'], labels))
        self.body_layout.addStretch(1)
        self._update_summary()

    def reload_roster(self):
        """名单被「开发 → 角色名单」改过之后，由那边直接调用来重建勾选行。"""

        self.refresh()

    def _update_summary(self):
        total = len(self._boxes)
        full = sum(1 for boxes in self._boxes.values() if all(box.isChecked() for box in boxes.values()))
        none = sum(1 for boxes in self._boxes.values() if not any(box.isChecked() for box in boxes.values()))
        self.summary.setText(f'共 {total} 个角色 · 五项全勾 {full} 个 · 一项都没勾 {none} 个')

    def _current_labels(self, index):
        boxes = self._boxes.get(index) or {}
        return [label for label in daily_state.LABELS.values() if boxes.get(label) and boxes[label].isChecked()]

    def _on_toggle(self, index):
        labels = self._current_labels(index)
        daily_state.set_daily_labels(index, labels)
        self._update_summary()
        name = self._names.get(index, '')
        if labels:
            self._status(f'已保存 {name}：{"、".join(labels)}')
        else:
            self._status(f'已保存 {name}：一项都不跑（跳过这个角色）')

    def _set_all(self, checked):
        roster = daily_state.load_roster()
        choices = {}
        for entry in roster:
            choices[entry['name']] = list(daily_state.LABELS.values()) if checked else []
        daily_state.save_daily_choices(choices)
        self.refresh()
        self._status('已把全部角色设为五项全勾' if checked else '已把全部角色设为一项都不跑')

    def _status(self, message):
        show_toast(self, message, tone='success', duration=2500)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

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
    QGridLayout,
    QHBoxLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ok.core.icons import Icon
from ok.ui.qt.kit import Button, Label, show_toast
from ok.ui.qt.kit.cards import Card as KitCard
from ok.ui.qt.widget.CustomTab import CustomTab

from src.dnf import daily_state
from src.ui.style.widgets import Divider, PageHeader


class CharacterSettingsTab(CustomTab):
    """每个角色一行的日常勾选。"""

    icon = Icon.PEOPLE

    @property
    def name(self):
        return '角色设置'

    def __init__(self):
        super().__init__()
        self._boxes: dict[int, dict[str, QCheckBox]] = {}
        self._names: dict[int, str] = {}
        self.vBoxLayout.setSpacing(16)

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

        self.summary = Label('', role='secondary')
        self.add_widget(self.summary)

        self.add_widget(self._build_card())
        self.refresh()

    # ------------------------------------------------------------- 界面搭法
    def _build_card(self):
        card = KitCard(look='default')
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(card)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(20, 12, 20, 16)
        self.body_layout.setSpacing(0)
        scroll.setWidget(self.body)
        outer.addWidget(scroll)
        return card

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
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 8, 0, 8)
        layout.setSpacing(12)

        badge = Label(f'{index:02d}', role='caption')
        badge.setFixedWidth(28)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(badge)

        title = Label(name, role='body')
        title.setMinimumWidth(180)
        layout.addWidget(title)
        layout.addStretch(1)

        boxes = {}
        checked_labels = set(labels)
        for kind in daily_state.KINDS:
            label_text = daily_state.LABELS[kind]
            box = QCheckBox(label_text, row)
            box.setChecked(label_text in checked_labels)
            box.stateChanged.connect(lambda _state, i=index: self._on_toggle(i))
            layout.addWidget(box)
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

"""「刷图-自动刷本」页：把刷本任务从「任务」搬到「游戏」分组下。

任务本体还是 ``src/tasks/dnf_dungeon.py`` 里那个一次性任务（``visible = False``，
所以不再出现在「任务」列表里）；这一页只负责：显示它的设置项、给一个「运行任务」
按钮，运行逻辑复用 ok-script 的 ``start_task``。
"""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout

from ok.core.icons import Icon
from ok.ui.qt.kit import Button, Label, show_toast
from ok.ui.qt.tasks.config_form import ConfigForm
from ok.ui.qt.tasks.tasks_page import start_task

from src.ui.style import layout
from src.ui.style.widgets import InfoBanner, PageHeader, StyledTab, card, card_title


class DungeonTab(StyledTab):
    """刷本任务的独立页面。"""

    icon = Icon.GAME

    @property
    def name(self):
        return '刷图-自动刷本'

    def __init__(self):
        super().__init__()
        self.form = None
        self._retries = 0

        self.header = PageHeader(
            '刷图-自动刷本',
            subtitle='城镇「委托」→ 每日玩法 → 勇者地下城 → 能源熔炉-普通，按疲劳循环刷；疲劳为 0 自动结束。',
        )
        self.add_widget(self.header)

        action_card, action_column = card()
        action_column.addWidget(card_title('运行'))
        self.status_label = Label('状态：读取中…', 'secondary')
        action_column.addWidget(self.status_label)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(layout.GAP_MD)
        self.run_button = Button('运行任务', variant='primary', size='small')
        self.run_button.clicked.connect(self._run)
        row.addWidget(self.run_button)
        row.addStretch(1)
        action_column.addLayout(row)
        self.add_widget(action_card)

        self.hint = InfoBanner('这个任务会真的进副本刷图，演练模式在下面的设置里单独控制。', tone='info')
        self.add_widget(self.hint)

        self.config_card, self.config_column = card()
        self.config_column.addWidget(card_title('任务设置'))
        self.add_widget(self.config_card)

    # ------------------------------------------------------------------ 内部
    def _task(self):
        try:
            from src.tasks.dnf_dungeon import DnfDungeonFarmTask
        except Exception:  # noqa: BLE001 - 任务模块导入失败时页面仍然可用
            return None
        if not self.executor:
            return None
        try:
            return self.executor.get_task_by_class(DnfDungeonFarmTask)
        except Exception:  # noqa: BLE001
            return None

    def _ensure_form(self):
        task = self._task()
        if task is None or self.form is not None:
            return task
        self.form = ConfigForm(task, task.config, task.default_config, task.config_description,
                               task.config_type, self.config_card)
        self.config_column.addWidget(self.form)
        return task

    def _refresh_status(self):
        task = self._ensure_form()
        if task is None:
            self.status_label.setText('状态：还没读到刷本任务…')
            self.run_button.setEnabled(False)
            # 首次显示时任务可能还没注册好，隔一会儿再试几次
            if self._retries < 5:
                self._retries += 1
                QTimer.singleShot(800, self._refresh_status)
            return
        self._retries = 0
        self.run_button.setEnabled(not task.enabled)
        self.status_label.setText('状态：运行中…' if task.enabled else '状态：未运行')

    def _run(self):
        task = self._ensure_form()
        if task is None:
            show_toast(self, '没找到刷本任务', tone='danger')
            return
        if task.enabled:
            show_toast(self, '任务已经在运行了', tone='warning')
            return
        start_task(task, self)
        self._refresh_status()
        show_toast(self, '已开始运行「刷图-自动刷本」', tone='success')

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_status()

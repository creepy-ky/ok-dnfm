"""把「任务」页的折叠分区从 ok-script 原生的两段改成三段：自动 / 手动 / 其他。

ok-script 原生只有「手动（On-demand）」和「触发任务（Triggers）」两个分区，
所有一次性任务都堆在「手动」里。这里给 ``TasksPage`` 包一层：

* 自动：批量-角色日常（会自己遍历角色、按时段循环跑的日常）
* 手动：其余单个日常任务（商城 / 喊话 / 邮件 / 神秘商店 / 分解）
* 其他：切换-下个角色、诊断

页面顺序为 自动 → 手动 → 其他（触发任务分区保留在最后，没有触发任务时自动隐藏）。
"""

PATCH_FLAG = '_dnf_task_section_patch'

#: 任务类名 -> 分区（没有列出的都归「手动」）
AUTO_TASKS = ('DnfBatchDailyTask',)
OTHER_TASKS = ('DnfSwitchCharacterTask', 'DiagnosisTask', 'DiagTask')


def _group_of(task) -> str:
    name = type(task).__name__
    if name in AUTO_TASKS:
        return 'auto'
    if name in OTHER_TASKS:
        return 'other'
    return 'manual'


def install():
    """幂等的补丁安装；没有界面依赖时静默跳过。"""

    try:
        from PySide6.QtCore import QTimer
        import ok.ui.qt.tasks.tasks_page as tp
    except Exception:  # pragma: no cover - 无界面环境
        return

    base = tp.TasksPage
    if getattr(base, PATCH_FLAG, False):
        return

    class DnfTasksPage(base):
        _dnf_task_section_patch = True

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.auto_section = tp.TaskSection(tp._app_tr('自动'), tp.task_category_icon(tp.KIND_ALL, 'timer'))
            self.other_section = tp.TaskSection(tp._app_tr('其他'), tp.task_category_icon(tp.KIND_ALL, 'tasks'))
            self.auto_section.toggled.connect(lambda _on: self._layout_sections())
            self.other_section.toggled.connect(lambda _on: self._layout_sections())
            column = self.list_column
            while column.count():
                column.takeAt(0)
            for section in (self.auto_section, self.onetime_section, self.other_section, self.trigger_section):
                column.addWidget(section)
            column.addStretch(0)
            self.onetime_section.set_title(tp._app_tr('手动'), tp.task_category_icon(tp.KIND_ONETIME, 'bolt'))
            self.refresh_tasks()

        def _sections(self):
            sections = []
            auto = getattr(self, 'auto_section', None)
            other = getattr(self, 'other_section', None)
            if auto is not None:
                sections.append(auto)
            sections.append(self.onetime_section)
            if other is not None:
                sections.append(other)
            sections.append(self.trigger_section)
            return sections

        def _section_of_row(self, row):
            for section in self._sections():
                if row in section.rows:
                    return section
            return self.trigger_section if row.is_trigger else self.onetime_section

        def refresh_tasks(self) -> None:
            self.onetime_tasks, self.trigger_tasks = self.collect_tasks()
            self.rows = {}
            auto_rows = []
            manual_rows = []
            other_rows = []
            for task in self.onetime_tasks:
                row = self._make_row(task, False)
                group = _group_of(task)
                if group == 'auto':
                    auto_rows.append(row)
                elif group == 'other':
                    other_rows.append(row)
                else:
                    manual_rows.append(row)
            trigger_rows = [self._make_row(task, True) for task in self.trigger_tasks]
            if getattr(self, 'auto_section', None) is not None:
                self.auto_section.set_rows(auto_rows)
            self.onetime_section.set_rows(manual_rows)
            if getattr(self, 'other_section', None) is not None:
                self.other_section.set_rows(other_rows)
            self.trigger_section.set_rows(trigger_rows)
            self._build_filters()
            selected = self.selected_task if self.selected_task in self.rows else None
            if selected is None and (self.onetime_tasks or self.trigger_tasks):
                selected = (self.onetime_tasks or self.trigger_tasks)[0]
            self.select_task(selected)
            self._apply_filter()

        def _apply_filter(self) -> None:
            key = self.current_filter()
            sections = self._sections()
            for section in sections:
                shown = 0
                for row in section.rows:
                    visible = tp.matches_filter(row.task, key, row.is_trigger)
                    row.setVisible(visible)
                    shown += visible
                section.setVisible(shown > 0)
                section.set_count_text(str(shown))
                section.set_collapsible(key == tp.KIND_ALL)
            self._title_sections(key)
            if self.selected_task in self.rows and self.rows[self.selected_task].isHidden():
                first = next((row.task for section in sections for row in section.rows if not row.isHidden()), None)
                self.select_task(first)
            self._layout_sections()

        def _title_sections(self, key: str) -> None:
            super()._title_sections(key)
            auto = getattr(self, 'auto_section', None)
            other = getattr(self, 'other_section', None)
            if auto is not None:
                auto.set_title(tp._app_tr('自动'), tp.task_category_icon(tp.KIND_ALL, 'timer'))
            self.onetime_section.set_title(tp._app_tr('手动'), tp.task_category_icon(tp.KIND_ONETIME, 'bolt'))
            if other is not None:
                other.set_title(tp._app_tr('其他'), tp.task_category_icon(tp.KIND_ALL, 'tasks'))

        def _layout_sections(self) -> None:
            manual = self.onetime_section
            trigger = self.trigger_section
            auto = getattr(self, 'auto_section', None)
            other = getattr(self, 'other_section', None)
            sections = [section for section in (auto, manual, other, trigger) if section is not None]
            for section in sections:
                section.setMaximumHeight(16777215)
            for section in (auto, other):
                if section is None or section.isHidden():
                    continue
                if not section.is_expanded():
                    section.setMaximumHeight(section.header.height() + 2)
                else:
                    section.setMaximumHeight(
                        min(tp.TRIGGER_LIST_MAX_HEIGHT, section.content_height()) + section.header.height() + 2)
            trigger_alone = manual.isHidden() or not manual.is_expanded()
            if not trigger.is_expanded():
                trigger.setMaximumHeight(trigger.header.height() + 2)
            elif not trigger_alone and not trigger.isHidden():
                trigger.setMaximumHeight(
                    min(tp.TRIGGER_LIST_MAX_HEIGHT, trigger.content_height()) + trigger.header.height() + 2)
            if not manual.is_expanded():
                manual.setMaximumHeight(manual.header.height() + 2)
            grows = False
            for section in sections:
                grow = (not section.isHidden()) and section.is_expanded()
                self.list_column.setStretchFactor(section, 1 if grow else 0)
                grows = grows or grow
            self.list_column.setStretch(self.list_column.count() - 1, 0 if grows else 1)

        def select_task(self, task) -> None:
            if self.selected_task in self.rows:
                self.rows[self.selected_task].set_selected(False)
            self.selected_task = task
            row = self.rows.get(task)
            if row is not None:
                row.set_selected(True)
                section = self._section_of_row(row)
                QTimer.singleShot(0, row, lambda: section.scroll.ensureWidgetVisible(row))
            self.detail.show_task(task, row.is_trigger if row is not None else False)

    tp.TasksPage = DnfTasksPage

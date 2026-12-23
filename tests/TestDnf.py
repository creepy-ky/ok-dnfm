"""ok-dnfm 的离线单元测试（不连模拟器、不改游戏状态）。

只测纯逻辑：名单/状态读写、进度表生成、MAA 坐标换算、邮箱计数解析。
真机流程验证请用 ``tests/run_task.py`` 与 ``tests/probe_*.py``。
"""

import io
import json
import logging
import os
import re
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from src.dnf import androws, daily_state, game_window, log_noise
from src.dnf.regions import REGIONS
from src.tasks import dnf_mystic
from src.tasks.DnfBaseTask import DnfBaseTask, FRAME_HEIGHT, FRAME_WIDTH, MAA_GAME_HEIGHT, MAA_GAME_TOP, MAA_WIDTH


def maa_to_frame(x, y):
    """MAA 窗口坐标 (1300x768，含 40px 工具栏) → 1360x762 帧像素坐标。"""
    rel_x = x / MAA_WIDTH
    rel_y = max(y - MAA_GAME_TOP, 0) / MAA_GAME_HEIGHT
    return round(rel_x * FRAME_WIDTH), round(rel_y * FRAME_HEIGHT)


class TestRegions(unittest.TestCase):

    def test_every_region_is_usable(self):
        for name, (x, y, width, height) in REGIONS.items():
            with self.subTest(name=name):
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                self.assertGreater(width, 0)
                self.assertGreater(height, 0)
                self.assertLessEqual(width, FRAME_WIDTH)
                self.assertLessEqual(height, FRAME_HEIGHT)

    def test_known_regions(self):
        self.assertEqual(REGIONS['mailbox_entry'], (0, 400, 400, 300))
        self.assertEqual(REGIONS['adventure_entry'], (1000, 520, 300, 240))
        self.assertEqual(REGIONS['select_char_btn'], (0, 0, 220, 220))


class TestCoordinateMapping(unittest.TestCase):

    def test_game_area_corners(self):
        # MAA 帧顶部 40px 是 Androws 工具栏，不算游戏画面
        self.assertEqual(maa_to_frame(0, MAA_GAME_TOP), (0, 0))
        self.assertEqual(maa_to_frame(MAA_WIDTH, MAA_GAME_TOP), (FRAME_WIDTH, 0))
        self.assertEqual(maa_to_frame(MAA_WIDTH // 2, MAA_GAME_TOP + MAA_GAME_HEIGHT // 2),
                         (FRAME_WIDTH // 2, FRAME_HEIGHT // 2))

    def test_town_backpack_button(self):
        # 实机：1360x762 帧上「背包」图标中心 (1294, 698)
        frame_x, frame_y = maa_to_frame(1237, 707)
        self.assertAlmostEqual(frame_x, 1294, delta=3)
        self.assertAlmostEqual(frame_y, 698, delta=6)

    def test_select_char_button(self):
        # 实机：帧上「选角」文字中心 (52, 111) → MAA (50, 146)
        frame_x, frame_y = maa_to_frame(50, 146)
        self.assertAlmostEqual(frame_x, 52, delta=3)
        self.assertAlmostEqual(frame_y, 111, delta=4)


class TestMailCount(unittest.TestCase):

    def test_parse_counts(self):
        self.assertEqual(daily_state.parse_mail_count('角色邮件 (12/101)'), 12)
        self.assertEqual(daily_state.parse_mail_count('官方邮件 0/101'), 0)
        self.assertIsNone(daily_state.parse_mail_count('每周 45/50'))
        self.assertIsNone(daily_state.parse_mail_count('没有数字'))


class TestDailyState(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'configs'), exist_ok=True)
        roster = {'total': 2, 'characters': [
            {'index': 1, 'name': '清浅酒洗涟漪'},
            {'index': 2, 'name': '芙若芊芷茹芸'},
        ]}
        path = os.path.join(self.tmp, 'configs', 'characters.json')
        with open(path, 'w', encoding='utf-8') as file:
            json.dump(roster, file, ensure_ascii=False)
        self.patches = [
            mock.patch.object(daily_state, 'app_root', return_value=self.tmp),
            mock.patch.object(daily_state, '_today', return_value='2026-12-01'),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def test_roster_and_format(self):
        roster = daily_state.load_roster()
        self.assertEqual(len(roster), 2)
        self.assertEqual(daily_state.roster_name(2), '芙若芊芷茹芸')
        self.assertEqual(daily_state.format_character(1, '清浅酒洗涟漪'), '01.清浅酒洗涟漪')

    def test_mark_done_and_progress_markdown(self):
        daily_state.set_current_index(2)
        daily_state.mark_done('shop', '完成')
        daily_state.mark_done('shout', '完成')
        self.assertTrue(daily_state.is_done('shop', index=2))
        self.assertFalse(daily_state.is_done('mail', index=2))

        path = daily_state.write_progress_markdown()
        self.assertIsNotNone(path)
        with open(path, encoding='utf-8') as file:
            text = file.read()
        self.assertIn('# 今日各角色完成状态', text)
        self.assertIn('| 角色 | 商城 | 喊话 | 邮件 | 神秘 | 分解 |', text)
        self.assertIn('| 01.清浅酒洗涟漪 | ✗ | ✗ | ✗ | ✗ | ✗ |', text)
        self.assertTrue(re.search(r'\| 02\.芙若芊芷茹芸 \| ✓ \| ✓ \| ✗ \| ✗ \| ✗ \| ←', text))

    def test_state_resets_on_new_day(self):
        daily_state.set_current_index(1)
        daily_state.mark_done('shop', '完成')
        self.assertTrue(daily_state.is_done('shop', index=1))
        with mock.patch.object(daily_state, '_today', return_value='2026-12-02'):
            self.assertFalse(daily_state.is_done('shop', index=1))

    def test_progress_rows_for_gui(self):
        # 「角色进度」页面：✓ 完成 / ✗ 失败或跳过 / — 没跑过，当前角色带 current 标记
        daily_state.set_current_index(1)
        daily_state.mark_done('shop', '完成')
        daily_state.mark_skipped('mail', '任务未成功完成')
        rows = daily_state.progress_rows()
        self.assertEqual(2, len(rows))
        first, second = rows
        self.assertEqual('01.清浅酒洗涟漪', first['name'])
        self.assertEqual(['✓', '—', '✗', '—', '—'], first['marks'])
        self.assertEqual(1, first['done'])
        self.assertEqual(5, first['total'])
        self.assertTrue(first['current'])
        self.assertEqual('任务未成功完成', first['reasons'][2])
        self.assertEqual(['—', '—', '—', '—', '—'], second['marks'])
        self.assertFalse(second['current'])

    def test_record_time_and_progress_rows(self):
        # 「角色进度」页面：每个角色的每个日常用时（秒）
        daily_state.set_current_index(1)
        daily_state.record_time('shop', 12.34)
        daily_state.record_time('mystic', 95.2)
        rows = daily_state.progress_rows()
        first = rows[0]
        self.assertEqual(12.3, first['times'][daily_state.KINDS.index('shop')])
        self.assertEqual(95.2, first['times'][daily_state.KINDS.index('mystic')])
        self.assertIsNone(first['times'][daily_state.KINDS.index('shout')])
        self.assertIsNone(rows[1]['times'][0])
        daily_state.reset_character(1)
        self.assertIsNone(daily_state.progress_rows()[0]['times'][0])

    def test_daily_task_run_records_time(self):
        class _FakeDailyTask(DnfBaseTask):
            DAILY_KIND = 'shop'

            def run(self):
                return True

        daily_state.set_current_index(1)
        task = object.__new__(_FakeDailyTask)
        self.assertTrue(task.run())
        entry = daily_state.load_state()['chars']['1']
        self.assertIn('shop_seconds', entry)
        self.assertGreaterEqual(entry['shop_seconds'], 0)


class TestPerCharacterDailyChoices(unittest.TestCase):
    """批量-角色日常按「角色设置」里每个角色的勾选执行。"""

    @staticmethod
    def _make_task():
        from src.tasks import dnf_char

        task = dnf_char.DnfBatchDailyTask.__new__(dnf_char.DnfBatchDailyTask)
        task.default_config = {}
        task.config = {}
        return task

    @staticmethod
    def _labels(task, index, chosen):
        with mock.patch.object(daily_state, 'daily_labels_for', lambda _index: chosen):
            return [label for label, _option, _class, _kind in task.daily_choices_for(index)]

    def test_checked_items_filter_tasks(self):
        task = self._make_task()
        self.assertEqual(['邮件', '分解'], self._labels(task, 3, ['邮件', '分解']))

    def test_missing_key_means_all_five(self):
        # 没配置过的角色按五项全开处理
        task = self._make_task()
        everything = ['商城', '喊话', '邮件', '神秘', '分解']
        self.assertEqual(everything, self._labels(task, 5, everything))
        self.assertEqual(everything, self._labels(task, None, everything))

    def test_empty_selection_returns_nothing(self):
        task = self._make_task()
        self.assertEqual([], self._labels(task, 7, []))

    def test_default_config_holds_no_per_character_keys(self):
        # 勾选已经搬到「游戏 → 角色设置」，任务自己的配置里不该再出现 01.xxx 这类键
        from src.tasks import dnf_char

        task = object.__new__(dnf_char.DnfBatchDailyTask)
        task.default_config = {}
        task.config_description = {}
        task.config_type = {}
        task.config = {}
        with mock.patch('ok.task.task.BaseTask.__init__', lambda self, *a, **k: None):
            dnf_char.DnfBatchDailyTask.__init__(task)
        self.assertNotIn('max characters', task.default_config)
        self.assertEqual([], [key for key in task.default_config if key[:2].isdigit()])


class TestProgressDrivenBatch(unittest.TestCase):
    """批量-角色日常按进度表执行：已完成的项跳过，五项全完成的角色不出现。"""

    @staticmethod
    def _make_task(labels_by_index, done_by_index):
        from src.tasks import dnf_char

        task = dnf_char.DnfBatchDailyTask.__new__(dnf_char.DnfBatchDailyTask)
        task.default_config = {}
        task.config = {}
        patches = [
            mock.patch.object(daily_state, 'daily_labels_for', lambda index: labels_by_index.get(index, [])),
            mock.patch.object(daily_state, 'done_of', lambda index: done_by_index.get(index, [False] * len(daily_state.KINDS))),
        ]
        return task, patches

    @staticmethod
    def _labels(choices):
        return [label for label, _option, _class, _kind in choices]

    def test_pending_choices_skip_finished_items(self):
        everything = ['商城', '喊话', '邮件', '神秘', '分解']
        task, patches = self._make_task({1: everything}, {})
        with patches[0], patches[1]:
            # 商城、分解已经 ✓，这次只补中间三项
            done = [True, False, False, False, True]
            self.assertEqual(['喊话', '邮件', '神秘'], self._labels(task.pending_choices_for(1, done=done)))

    def test_pending_targets_follow_roster_order(self):
        everything = ['商城', '喊话', '邮件', '神秘', '分解']
        roster = [{'index': 1, 'name': '甲'}, {'index': 2, 'name': '乙'}, {'index': 3, 'name': '丙'}]
        done = {1: [True] * 5,                       # 今天全做完了 → 整段跳过
                2: [False] * 5,                      # 一项没做 → 五项全补
                3: [True, True, True, True, False]}  # 只差分解
        task, patches = self._make_task({1: everything, 2: everything, 3: everything}, done)
        with patches[0], patches[1], mock.patch.object(daily_state, 'load_roster', lambda: roster):
            targets = task.pending_targets()
        self.assertEqual([2, 3], [target['index'] for target in targets])
        self.assertEqual(everything, self._labels(targets[0]['choices']))
        self.assertEqual(['分解'], self._labels(targets[1]['choices']))

    def test_character_without_choices_is_skipped(self):
        task, patches = self._make_task({1: ['邮件'], 2: []}, {})
        roster = [{'index': 1, 'name': '甲'}, {'index': 2, 'name': '乙'}]
        with patches[0], patches[1], mock.patch.object(daily_state, 'load_roster', lambda: roster):
            targets = task.pending_targets()
        self.assertEqual([1], [target['index'] for target in targets])

    def test_nothing_pending_means_empty(self):
        task, patches = self._make_task({1: ['邮件']}, {1: [True] * 5})
        with patches[0], patches[1], mock.patch.object(daily_state, 'load_roster', lambda: [{'index': 1, 'name': '甲'}]):
            self.assertEqual([], task.pending_targets())

    def test_run_walks_every_pending_character_in_order(self):
        """run() 按名单顺序逐个切、切不到的跳过继续、只跑缺的项。"""
        everything = ['商城', '喊话', '邮件', '神秘', '分解']
        roster = [{'index': index, 'name': f'角色{index}'} for index in range(1, 5)]
        done = {1: [True] * 5,                        # 全完成 → 不出现在计划里
                2: [True, True, True, True, False],   # 只补分解
                3: [False] * 5,                       # 切不到 → 跳过继续
                4: [False] * 5}
        task, patches = self._make_task({index: everything for index in range(1, 5)}, done)
        switched, ran, lines = [], [], []

        task.check_stop = lambda: None
        task.ensure_game_ready = lambda: None
        task.finish = lambda: None
        task.info_set = lambda *args, **kwargs: None
        task.log_info = lambda message: lines.append(message)
        task.log_warning = lambda message: lines.append(message)
        task.log_error = lambda message: lines.append(message)
        task.switch_to_character = lambda target: switched.append(target['index']) or target['index'] != 3
        task.run_daily_for_character = lambda choices, index=None: ran.append((index, self._labels(choices))) or len(choices)

        with patches[0], patches[1], mock.patch.object(daily_state, 'load_roster', lambda: roster), \
                mock.patch.object(daily_state, 'set_current_index', lambda index: None), \
                mock.patch.object(daily_state, 'write_progress_markdown', lambda: None):
            self.assertTrue(task.run())

        self.assertEqual([2, 3, 4], switched)                      # 1 号全完成，不该被切换
        self.assertEqual([(2, ['分解']), (4, everything)], ran)     # 3 号切失败，后面照常继续
        self.assertTrue(any('切不到 03.角色3' in line for line in lines))


class TestDailyChoicesStorage(unittest.TestCase):
    """``configs/character_daily.json`` 的读写与旧数据迁移。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'configs'), exist_ok=True)
        roster = {'total': 2, 'characters': [
            {'index': 1, 'name': '清浅酒洗涟漪'},
            {'index': 2, 'name': '芙若芊芷茹芸'},
        ]}
        with open(os.path.join(self.tmp, 'configs', 'characters.json'), 'w', encoding='utf-8') as file:
            json.dump(roster, file, ensure_ascii=False)
        self.patches = [mock.patch.object(daily_state, 'app_root', return_value=self.tmp),
                        mock.patch.object(daily_state, '_today', return_value='2026-12-01')]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def test_roundtrip_by_name(self):
        self.assertTrue(daily_state.set_daily_labels(2, ['邮件', '分解']))
        self.assertEqual(['邮件', '分解'], daily_state.daily_labels_for(2))
        # 没配置过的角色默认五项全开
        self.assertEqual(['商城', '喊话', '邮件', '神秘', '分解'], daily_state.daily_labels_for(1))
        with open(daily_state.daily_choices_file(), encoding='utf-8') as file:
            saved = json.load(file)
        self.assertIn('芙若芊芷茹芸', saved['names'])

    def test_empty_means_skip(self):
        daily_state.set_daily_labels(1, [])
        self.assertEqual([], daily_state.daily_labels_for(1))

    def test_bad_labels_are_ignored(self):
        daily_state.set_daily_labels(1, ['邮件', '不存在'])
        self.assertEqual(['邮件'], daily_state.daily_labels_for(1))

    def test_migrates_legacy_batch_config(self):
        # 旧配置文件里除了名单，还混着当时任务的英文配置键，迁移时应当只挑名单
        legacy = {'01.清浅酒洗涟漪': ['喊话'], '02.芙若芊芷茹芸': ['商城', '分解'],
                  'back to town after task': True, 'dry run': False}
        with open(os.path.join(self.tmp, 'configs', 'DnfBatchDailyTask.json'), 'w', encoding='utf-8') as file:
            json.dump(legacy, file, ensure_ascii=False)
        self.assertEqual(['喊话'], daily_state.daily_labels_for(1))
        self.assertEqual(['商城', '分解'], daily_state.daily_labels_for(2))

    def test_reset_all(self):
        daily_state.set_daily_labels(1, [])
        daily_state.reset_daily_choices()
        self.assertEqual(['商城', '喊话', '邮件', '神秘', '分解'], daily_state.daily_labels_for(1))

    def test_disable_one_kind_for_all_characters(self):
        daily_state.set_daily_labels(1, ['邮件'])
        daily_state.set_label_for_all_characters('邮件', False)
        roster = daily_state.load_roster()
        for entry in roster:
            self.assertNotIn('邮件', daily_state.daily_labels_for(entry['index']))

    def test_enable_one_kind_for_all_characters(self):
        daily_state.set_daily_labels(1, [])
        daily_state.set_label_for_all_characters('分解', True)
        roster = daily_state.load_roster()
        for entry in roster:
            self.assertIn('分解', daily_state.daily_labels_for(entry['index']))

    def test_reset_all_characters_clears_progress(self):
        daily_state.mark_done('shop', 1)
        daily_state.mark_done('mail', 2)
        daily_state.reset_all_characters()
        self.assertFalse(any(daily_state.done_of(1)))
        self.assertFalse(any(daily_state.done_of(2)))
        self.assertEqual([False] * len(daily_state.KINDS), daily_state.done_of(1))


class TestTaskConfigKeys(unittest.TestCase):
    """任务配置键改成中文后，读配置必须走新键，旧英文键不再生效。"""

    @staticmethod
    def _task(**config):
        from src.tasks.DnfBaseTask import DnfBaseTask

        task = object.__new__(DnfBaseTask)
        task.default_config = {'任务结束返回城镇': True, '演练模式': False}
        task.config = dict(config)
        return task

    def test_dry_run_reads_chinese_key(self):
        self.assertFalse(self._task().dry_run)
        self.assertTrue(self._task(**{'演练模式': True}).dry_run)
        # 老配置里的英文键不再被读取，避免同一个开关有两套键
        self.assertFalse(self._task(**{'dry run': True}).dry_run)

    def test_dry_run_env_switch(self):
        with mock.patch.dict(os.environ, {'DNFM_DRY_RUN': '1'}):
            self.assertTrue(self._task().dry_run)



class TestResizeStrategies(unittest.TestCase):
    """``resize_game_window`` 按 pygetwindow → SetWindowPos → MoveWindow 依次尝试。"""

    def _patch_common(self, stack):
        stack.append(mock.patch.object(game_window, '_windows', lambda: None))
        stack.append(mock.patch.object(game_window, 'find_game_window', return_value=(1, 'game')))
        stack.append(mock.patch.object(game_window, 'frame_delta', return_value=(8, 4)))
        stack.append(mock.patch.object(game_window, '_restore_if_needed', lambda hwnd: None))
        # 1280*720 的目标客户区是 1280*760
        stack.append(mock.patch.object(game_window, '_wait_client_size', return_value=(1280, 760)))
        stack.append(mock.patch.object(game_window.win32gui, 'IsWindow', return_value=True))
        stack.append(mock.patch.object(game_window.win32gui, 'GetWindowRect',
                                       return_value=(0, 0, 100, 100)))
        for patch in stack:
            patch.start()

    def test_falls_back_when_pygetwindow_missing(self):
        order = []
        patches = []

        def missing(*_args):
            order.append('pygetwindow')
            raise ImportError("No module named 'pygetwindow'")

        def succeed(*_args):
            order.append('setwindowpos')
            return 'SetWindowPos'

        try:
            self._patch_common(patches)
            patches.append(mock.patch.object(game_window, '_resize_with_pygetwindow', missing))
            patches.append(mock.patch.object(game_window, '_resize_with_setwindowpos', succeed))
            for patch in patches[-2:]:
                patch.start()
            ok, message = game_window.resize_game_window(1280, 720)
        finally:
            for patch in reversed(patches):
                patch.stop()
        self.assertTrue(ok)
        self.assertIn('SetWindowPos', message)
        self.assertIn('1280*760', message)
        self.assertEqual(['pygetwindow', 'setwindowpos'], order)

    def test_reports_failure_when_size_never_matches(self):
        patches = [mock.patch.object(game_window, '_resize_with_pygetwindow',
                                     mock.Mock(return_value='pygetwindow')),
                   mock.patch.object(game_window, '_resize_with_setwindowpos',
                                     mock.Mock(return_value='SetWindowPos')),
                   mock.patch.object(game_window, '_resize_with_movewindow',
                                     mock.Mock(return_value='MoveWindow'))]
        try:
            self._patch_common(patches)
            # 最后再打一次补丁，让实测尺寸永远停在不匹配的值
            patches.append(mock.patch.object(game_window, '_wait_client_size',
                                             return_value=(1366, 807)))
            patches[-1].start()
            ok, message = game_window.resize_game_window(1280, 720)
        finally:
            for patch in reversed(patches):
                patch.stop()
        self.assertFalse(ok)
        self.assertIn('1280*760', message)


class TestStopSignal(unittest.TestCase):
    """GUI 停止按钮（task.disable()）与进程退出（exit_event）都要能被任务感知。"""

    @staticmethod
    def _make_task(enabled=True, exit_set=False):
        import threading

        from src.tasks.DnfBaseTask import DnfBaseTask

        event = threading.Event()
        if exit_set:
            event.set()

        class _Task(DnfBaseTask):
            # BaseTask.executor 是只读 property，这里用类属性覆盖掉好塞假 executor
            executor = mock.Mock(exit_event=event)

        task = object.__new__(_Task)
        task._enabled_when_started = None
        task._enabled = enabled
        return task

    def test_running_task_is_not_stopped(self):
        task = self._make_task(enabled=True)
        self.assertFalse(task.stop_requested())

    def test_disabled_task_is_stopped(self):
        task = self._make_task(enabled=True)
        self.assertFalse(task.stop_requested())  # 第一次调用只记录初始状态
        task._enabled = False  # GUI 点停止 → executor.stop_current_task() → task.disable()
        self.assertTrue(task.stop_requested())

    def test_exit_event_stops_task(self):
        task = self._make_task(enabled=True, exit_set=True)
        self.assertTrue(task.stop_requested())

    def test_command_line_run_is_not_treated_as_stopped(self):
        # 命令行 run_task 不会经过 enable()，_enabled 本来就是 False
        task = self._make_task(enabled=False)
        self.assertFalse(task.stop_requested())
        self.assertFalse(task.stop_requested())

    def test_check_stop_raises_framework_exception(self):
        from ok.task.exceptions import TaskDisabledException

        task = self._make_task(enabled=True, exit_set=True)
        task.log_info = lambda *a, **k: None
        with self.assertRaises(TaskDisabledException):
            task.check_stop()


class TestI18n(unittest.TestCase):

    def test_catalogs_are_readable(self):
        import gettext

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for language in ('zh_CN', 'en_US'):
            mo_path = os.path.join(root, 'i18n', language, 'LC_MESSAGES', 'ok.mo')
            with self.subTest(language=language):
                self.assertTrue(os.path.isfile(mo_path), f'缺少 {mo_path}')
                with open(mo_path, 'rb') as file:
                    translation = gettext.GNUTranslations(file)
                self.assertTrue(translation.gettext('切换-下个角色'))


class TestDismantleConfirmStatus(unittest.TestCase):
    """分解确认环节必须区分「真分解了 / 没装备可分解 / 根本没弹窗」。"""

    def _make_task(self):
        from types import SimpleNamespace

        from src.tasks import dnf_dismantle as module

        class _StubTask(module.DnfDismantleTask):
            # width/height/frame 在基类是只读 property，这里用类属性盖掉
            width = FRAME_WIDTH
            height = FRAME_HEIGHT
            frame = None

        task = object.__new__(_StubTask)
        task.next_frame = lambda *args, **kwargs: None
        task.sleep = lambda *args, **kwargs: None
        task.check_stop = lambda *args, **kwargs: None
        task.log_info = lambda *args, **kwargs: None
        task.log_warning = lambda *args, **kwargs: None
        task.log_debug = lambda *args, **kwargs: None
        task.screenshot = lambda *args, **kwargs: None
        task.box_rel = lambda roi, name=None, pad=0.0: SimpleNamespace(
            x=0, y=0, width=10, height=10)
        return task, module, SimpleNamespace

    def test_nothing_when_page_says_no_items(self):
        task, module, _ = self._make_task()
        task.ocr_match = lambda match, box=None, threshold=0: (
            mock.Mock(name='box', center=lambda: (604, 370))
            if isinstance(match, str) and '没有可选择' in match else None)
        with mock.patch.object(module, 'FIRST_CONFIRM_TIMEOUT', 0.05):
            self.assertEqual(task.confirm_layers(), 'nothing')

    def test_unknown_when_no_dialog_appears(self):
        task, module, _ = self._make_task()
        task.ocr_match = lambda match, box=None, threshold=0: None
        with mock.patch.object(module, 'FIRST_CONFIRM_TIMEOUT', 0.05):
            self.assertEqual(task.confirm_layers(), 'unknown')

    def test_done_when_confirm_clicked(self):
        task, module, _ = self._make_task()
        clicked = []
        confirm = mock.Mock(name='confirm', center=lambda: (800, 600))
        queue = [confirm, None, None, None]

        def fake_ocr(match, box=None, threshold=0):
            return queue.pop(0) if queue else None

        task.ocr_match = fake_ocr
        task.click_box = lambda box, *args, **kwargs: clicked.append(box)
        with mock.patch.object(module, 'FIRST_CONFIRM_TIMEOUT', 0.05):
            self.assertEqual(task.confirm_layers(quiet=0.01), 'done')
        self.assertEqual(len(clicked), 1)


class TestLogNoise(unittest.TestCase):
    """GUI 日志页只保留有用的任务日志。"""

    def _record(self, message, thread='TaskExecutor'):
        record = logging.LogRecord('ok.demo', logging.INFO, 'demo.py', 1, message, None, None)
        record.threadName = thread
        return record

    def test_framework_noise_is_dropped(self):
        noise = log_noise.NoiseFilter()
        for message in (
                'FeatureSet:read_from_json D:\\WorkSpace\\ok-dnfm\\assets',
                'screenshot:remove_old_files D:\\WorkSpace\\ok-dnfm\\screenshots',
                'handler:handler stopping RefreshAdb',
                'MainWindow:Window geometry updated: 1200x800',
                'DeviceManager:adb_connect already connected emulator-5554',
                'pyappify_startup:get_startup_version_change from_version='):
            self.assertFalse(noise.filter(self._record(message)), message)

    def test_ocr_init_keeps_only_summary(self):
        noise = log_noise.NoiseFilter()
        thread = log_noise.OCR_INIT_THREAD
        self.assertFalse(noise.filter(self._record("init onnxocr {'use_openvino': True}", thread)))
        self.assertTrue(noise.filter(self._record('start init default ocr', thread)))
        self.assertTrue(noise.filter(self._record('default ocr init end, cost: 0.96s', thread)))

    def test_task_lines_are_kept(self):
        noise = log_noise.NoiseFilter()
        for message in (
                'DnfShopSpecialFollowTask:left_click 商城入口 (985, 75) after_sleep 0.6',
                'DnfDismantleTask:left_click 确认（第 2 层） (779, 476) after_sleep 0.45',
                'DnfBatchDailyTask:===== [3] 谏训语诫谈 开始跑日常：[商城, 喊话, 邮件, 神秘, 分解] =====',
                'Use adb capture {\'address\': \'emulator-5554\'}'):
            self.assertTrue(noise.filter(self._record(message)), message)

    def test_long_line_is_truncated(self):
        noise = log_noise.NoiseFilter()
        record = self._record("ok:ok-script init 1.1.0 config: {'a': 1}" + 'x' * 500)
        self.assertTrue(noise.filter(record))
        message = record.getMessage()
        self.assertTrue(message.startswith('[系统] '), message)
        self.assertLessEqual(len(message), log_noise.MAX_MESSAGE_CHARS + 2 + len('[系统] '))

    def test_task_lines_get_task_prefix(self):
        noise = log_noise.NoiseFilter()
        record = self._record('DnfShopSpecialFollowTask:left_click 商城入口 (985, 75) after_sleep 0.6')
        self.assertTrue(noise.filter(record))
        message = record.getMessage()
        self.assertIn('[任务]', message)
        self.assertIn('[商城-特别关注]', message)
        self.assertIn('left_click 商城入口', message)
        self.assertNotIn('DnfShopSpecialFollowTask:', message)

    def test_system_lines_get_system_prefix(self):
        noise = log_noise.NoiseFilter()
        record = self._record('MainWindow:main window __init__')
        self.assertTrue(noise.filter(record))
        self.assertEqual(record.getMessage(), '[系统] MainWindow:main window __init__')

    def test_decorate_is_idempotent_across_handlers(self):
        noise = log_noise.NoiseFilter()
        record = self._record('DnfShopSpecialFollowTask:left_click 商城入口 (985, 75)')
        self.assertTrue(noise.filter(record))
        first = record.getMessage()
        # 同一条记录还会经过 ok logger 的其它 handler，过滤器会再跑一遍
        self.assertTrue(noise.filter(record))
        self.assertEqual(record.getMessage(), first)
        self.assertEqual(record.getMessage().count('[任务]'), 1)

    def test_task_lines_carry_character_tag(self):
        noise = log_noise.NoiseFilter()
        record = self._record('DnfMysticShopTask:entry 神秘商店')
        with mock.patch.object(log_noise, '_current_character_tag', return_value='02.芙若芊芷茹芸'):
            self.assertTrue(noise.filter(record))
        self.assertIn('[02.芙若芊芷茹芸]', record.getMessage())
        self.assertIn('[刷新-神秘商店]', record.getMessage())


class TestProgressSignature(unittest.TestCase):
    """角色进度页自动刷新：只有进度快照变了才重建界面。"""

    @classmethod
    def setUpClass(cls):
        from src.ui import CharProgressTab as tab_module
        from src.ui.CharProgressTab import CharProgressTab
        cls._make = staticmethod(CharProgressTab._make_signature)
        cls._pick = staticmethod(CharProgressTab._target_selection)
        cls._fmt = staticmethod(tab_module._format_duration)

    def _rows(self, done=0, marks=None, times=None):
        return [{
            'index': 1,
            'name': '清浅酒洗涟漪',
            'done': done,
            'marks': marks or ('', '', '', '', ''),
            'reasons': ('', '', '', '', ''),
            'times': times or (None, None, None, None, None),
            'current': True,
        }]

    def test_signature_stable_for_same_state(self):
        state = {'date': '2026-12-14', 'current': 1}
        self.assertEqual(self._make(self._rows(), state), self._make(self._rows(), state))

    def test_signature_changes_when_mark_changes(self):
        state = {'date': '2026-12-14', 'current': 1}
        before = self._make(self._rows(), state)
        after = self._make(self._rows(done=1, marks=('ok', '', '', '', '')), state)
        self.assertNotEqual(before, after)

    def test_signature_changes_when_day_changes(self):
        rows = self._rows()
        self.assertNotEqual(
            self._make(rows, {'date': '2026-12-14'}),
            self._make(rows, {'date': '2026-12-15'}),
        )

    def test_signature_changes_when_time_changes(self):
        state = {'date': '2026-12-14', 'current': 1}
        before = self._make(self._rows(), state)
        after = self._make(self._rows(times=(12.3, None, None, None, None)), state)
        self.assertNotEqual(before, after)

    def test_format_duration(self):
        self.assertEqual('12.3 秒', self._fmt(12.34))
        self.assertEqual('1 分 35 秒', self._fmt(95))
        self.assertEqual('', self._fmt(None))

    def _two_rows(self):
        return [dict(self._rows()[0], index=1), dict(self._rows()[0], index=2)]

    def test_selection_follows_next_character(self):
        rows = self._two_rows()
        self.assertEqual(self._pick(2, 1, 1, rows), 2)

    def test_selection_keeps_manual_choice_within_same_character(self):
        rows = self._two_rows()
        self.assertEqual(self._pick(1, 1, 2, rows), 2)

    def test_selection_defaults_to_current(self):
        rows = self._two_rows()
        self.assertEqual(self._pick(2, None, None, rows), 2)


class TestResolution(unittest.TestCase):
    """分辨率适配：16:9 附近都接受，方向或比例不对才报错。"""

    def setUp(self):
        self.task = object.__new__(DnfBaseTask)
        self.task.log_info = lambda message: None

    def test_reference_and_1080p_pass(self):
        for width, height in ((1360, 762), (1920, 1080), (1600, 900), (1280, 720)):
            self.assertEqual(self.task.check_resolution(width, height), (width, height))

    def test_portrait_or_small_rejected(self):
        with self.assertRaises(Exception):
            self.task.check_resolution(1080, 1920)
        with self.assertRaises(Exception):
            self.task.check_resolution(800, 600)

    def test_odd_ratio_rejected(self):
        with self.assertRaises(Exception):
            self.task.check_resolution(1024, 768)


class TestGameSizes(unittest.TestCase):
    """界面上的分辨率选项与校验。"""

    def test_offered_sizes(self):
        self.assertEqual(androws.GAME_SIZES, ((1280, 720), (1366, 768), (1600, 900),
                                              (1920, 1080), (2560, 1440)))

    def test_is_supported_size(self):
        for size in androws.GAME_SIZES:
            self.assertTrue(androws.is_supported_size(*size))
        self.assertFalse(androws.is_supported_size(1024, 768))
        # 1300*730 已经按需求去掉，不再算受支持的档位
        self.assertFalse(androws.is_supported_size(1300, 730))
        self.assertFalse(androws.is_supported_size('x', 'y'))

    def test_format_size(self):
        self.assertEqual(androws.format_size((1920, 1080)), '1920*1080')
        self.assertEqual(androws.format_size((1366, 768)), '1366*768')

    def test_filter_sizes_by_render_limit(self):
        sizes = androws.GAME_SIZES
        self.assertEqual(game_window.filter_sizes(sizes, (1920, 1080)),
                         [(1280, 720), (1366, 768), (1600, 900), (1920, 1080)])
        self.assertEqual(game_window.filter_sizes(sizes, (1360, 762)), [(1280, 720)])
        self.assertEqual(game_window.filter_sizes(sizes, (1300, 730)), [(1280, 720)])
        self.assertEqual(game_window.filter_sizes(sizes, None), list(sizes))
        self.assertEqual(game_window.filter_sizes(sizes, (900, 600)), [])

    def test_effective_limit_prefers_smaller(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, 'configs', 'game_window.json')
            with mock.patch.object(game_window, '_limit_path', return_value=target):
                self.assertEqual(game_window.effective_limit((1920, 1080)), (1920, 1080))
                self.assertIsNone(game_window.saved_max_canvas())
                game_window.remember_canvas((1600, 900))
                self.assertEqual(game_window.saved_max_canvas(), (1600, 900))
                self.assertEqual(game_window.effective_limit((1920, 1080)), (1600, 900))
                self.assertEqual(game_window.effective_limit((1360, 762)), (1360, 762))
                game_window.remember_canvas((1280, 720))
                self.assertEqual(game_window.saved_max_canvas(), (1600, 900))


class TestGameWindow(unittest.TestCase):
    """窗口尺寸换算（游戏画面 → 客户区 → 整窗）。"""

    def test_target_window_size_adds_border(self):
        self.assertEqual(game_window.target_window_size(8, 4, 1928, 1084), (1936, 1088))
        self.assertEqual(game_window.target_window_size(0, 0, 1280, 760), (1280, 760))

    def test_client_target_adds_toolbar(self):
        self.assertEqual(game_window.client_target_size(1280, 720), (1280, 760))
        self.assertEqual(game_window.client_target_size(1920, 1080), (1920, 1120))

    def test_game_view_removes_toolbar(self):
        self.assertEqual(game_window.game_view_size(1281, 759), (1281, 719))
        self.assertEqual(game_window.game_view_size(1280, 720), (1280, 680))
        self.assertEqual(game_window.game_view_size(1280, 20), (1280, 0))

    def test_elevation_hint_is_actionable(self):
        self.assertIn('管理员', game_window.ELEVATION_HINT)

    def test_content_bbox_detects_padding(self):
        import numpy as np
        image = np.full((940, 1600, 3), 255, np.uint8)
        rng = np.random.default_rng(7)
        image[0:720, 0:1280] = rng.integers(0, 255, (720, 1280, 3), dtype=np.uint8)
        self.assertEqual(game_window.content_bbox(image), (0, 0, 1280, 720))

    def test_content_bbox_blank(self):
        import numpy as np
        self.assertIsNone(game_window.content_bbox(np.full((300, 400, 3), 255, np.uint8)))
        self.assertIsNone(game_window.content_bbox(None))


class TestMysticParsing(unittest.TestCase):
    """神秘商店的「免费刷新」判定：OCR 经常把「立即刷新」读错，不能因此误判成不免费。"""

    def _task(self):
        task = object.__new__(dnf_mystic.DnfMysticShopTask)
        task.log_info = lambda msg: None
        task.log_warning = lambda msg: None
        task.log_debug = lambda msg: None
        task.sleep = lambda seconds: None
        return task

    def test_refresh_is_free_reads_button_text(self):
        task = self._task()
        task._refresh_text = lambda: '1000免费立即刷新'
        self.assertTrue(task.refresh_is_free())
        task._refresh_text = lambda: '立服刷断'
        self.assertFalse(task.refresh_is_free())
        task._refresh_text = lambda: ''
        self.assertIsNone(task.refresh_is_free())

    def test_free_counter_skips_weekly_limit(self):
        task = self._task()
        task.ocr_roi = lambda roi, log=False: [
            SimpleNamespace(name='每周45/50'),
            SimpleNamespace(name='每日免费刷新 3/5'),
        ]
        self.assertEqual(task._free_counter(), 3)

    def test_free_counter_unreadable_returns_none(self):
        task = self._task()
        task.ocr_roi = lambda roi, log=False: [SimpleNamespace(name='每日免费刷新')]
        self.assertIsNone(task._free_counter())

    def test_free_counter_zero_is_zero(self):
        task = self._task()
        task.ocr_roi = lambda roi, log=False: [SimpleNamespace(name='每日免费刷新 0/5')]
        self.assertEqual(task._free_counter(), 0)

    def test_free_counter_rejects_weekly_misread(self):
        """每周 45/50 被 OCR 读成 45/5 时不能当成 45 次免费。"""
        task = self._task()
        task.ocr_roi = lambda roi, log=False: [SimpleNamespace(name='每周45/5')]
        self.assertIsNone(task._free_counter())

    def test_free_counter_rejects_implausible_values(self):
        task = self._task()
        task.ocr_roi = lambda roi, log=False: [SimpleNamespace(name='每日免费刷新 7/5')]
        self.assertIsNone(task._free_counter())
        task.ocr_roi = lambda roi, log=False: [SimpleNamespace(name='每日免费刷新 3/50')]
        self.assertIsNone(task._free_counter())

    def test_used_refreshes_requires_sane_counters(self):
        task = self._task()
        self.assertEqual(task._used_refreshes(5, 3), 2)
        self.assertIsNone(task._used_refreshes(5, None))
        self.assertIsNone(task._used_refreshes(None, 3))
        self.assertIsNone(task._used_refreshes(3, 5))
        self.assertIsNone(task._used_refreshes(5, 6))

    def _runner_task(self, counters, limit=99):
        """构造一个只跑 refresh_and_buy 的假任务：免费次数按 counters 逐轮返回。"""
        task = self._task()
        task.config_value = lambda key, default=None: limit
        task.check_stop = lambda: None
        task.refresh_frame = lambda: None
        task.coin_cost_text = lambda: ''
        task.buy_button = lambda: None
        task.tap_refresh = lambda: True
        values = list(counters)
        task._free_counter = lambda tries=2: values.pop(0) if values else None
        return task

    def test_refresh_and_buy_caps_displayed_count_at_game_max(self):
        """配置写得再大、读数再怪，显示的刷新次数也不会超过游戏给的 5 次。"""
        task = self._runner_task([5, 4, 3, 2, 1, 0], limit=99)
        bought, refreshed, remaining = task.refresh_and_buy()
        self.assertEqual(bought, 0)
        self.assertEqual(refreshed, 5)
        self.assertEqual(remaining, 0)

    def test_refresh_and_buy_counts_from_free_counter(self):
        """免费次数没减少（点击没生效）时不能把次数算上去狂点。"""
        task = self._runner_task([5, 5, 5, 5], limit=5)
        bought, refreshed, remaining = task.refresh_and_buy()
        self.assertEqual(bought, 0)
        self.assertLessEqual(refreshed, 5)
        self.assertEqual(remaining, 5)

    def test_refresh_round_numbers_follow_refreshes_not_purchases(self):
        """「第 N 轮」只跟免费刷新走：购买后重新看页面不算新的一轮，也不会超过 5 轮。"""
        task = self._runner_task([5, 5, 5, 4, 4, 3, 3, 2, 2, 1, 1, 0, 0], limit=5)
        lines = []
        task.log_info = lines.append
        task.log_warning = lines.append
        pending_buy = [True]
        task.buy_button = lambda: 'buy' if pending_buy else None

        def _buy():
            pending_buy.pop(0)
            return True

        task.buy_current_cart = _buy
        bought, refreshed, remaining = task.refresh_and_buy()
        self.assertEqual(bought, 1)
        self.assertEqual(refreshed, 5)
        self.assertEqual(remaining, 0)
        self.assertEqual(1, sum(1 for line in lines if line.startswith('第 1 轮')))
        for number in range(1, 6):
            self.assertTrue(any(line.startswith(f'第 {number} 轮') for line in lines), lines)
        self.assertFalse(any('第 6 轮' in line for line in lines), lines)


class TestRosterEdit(unittest.TestCase):
    """「开发 → 角色名单」背后的名单读写：校验、重排、改名搬家。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'configs'), exist_ok=True)
        self.patches = [mock.patch.object(daily_state, 'app_root', return_value=self.tmp),
                        mock.patch.object(daily_state, '_today', return_value='2026-12-01')]
        for patch in self.patches:
            patch.start()
        self._write_roster(['清浅酒洗涟漪', '芙若芊芷茹芸', '迹逝迁遥迎返'])

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def _write_roster(self, names):
        payload = {'total': len(names),
                   'characters': [{'index': i, 'name': n} for i, n in enumerate(names, 1)]}
        with open(os.path.join(self.tmp, 'configs', 'characters.json'), 'w', encoding='utf-8') as file:
            json.dump(payload, file, ensure_ascii=False)

    def test_normalize_strips_and_drops_blank(self):
        cleaned, error = daily_state.normalize_roster_names([' 甲 ', '', '   ', '乙'])
        self.assertIsNone(error)
        self.assertEqual(['甲', '乙'], cleaned)

    def test_normalize_rejects_duplicate(self):
        _, error = daily_state.normalize_roster_names(['甲', '甲'])
        self.assertEqual('角色昵称重复：甲', error)

    def test_normalize_rejects_empty(self):
        _, error = daily_state.normalize_roster_names(['', '  '])
        self.assertEqual('至少要保留一个角色', error)

    def test_save_writes_continuous_index(self):
        daily_state.save_roster(['乙', '甲'])
        with open(os.path.join(self.tmp, 'configs', 'characters.json'), encoding='utf-8') as file:
            saved = json.load(file)
        self.assertEqual(2, saved['total'])
        self.assertEqual([1, 2], [item['index'] for item in saved['characters']])
        self.assertEqual(['乙', '甲'], daily_state.roster_names())

    def test_write_path_falls_back_to_configs(self):
        # 只有随仓库分发的 assets 名单时，编辑结果要落到 configs，别弄脏仓库
        os.remove(os.path.join(self.tmp, 'configs', 'characters.json'))
        os.makedirs(os.path.join(self.tmp, 'assets'), exist_ok=True)
        with open(os.path.join(self.tmp, 'assets', 'characters.json'), 'w', encoding='utf-8') as file:
            json.dump({'total': 1, 'characters': [{'index': 1, 'name': '甲'}]}, file, ensure_ascii=False)
        expected = os.path.join(self.tmp, 'configs', 'characters.json')
        self.assertEqual(expected, daily_state.roster_write_path())
        daily_state.save_roster(['甲', '乙'])
        self.assertTrue(os.path.exists(expected))

    def test_rename_moves_daily_choices(self):
        daily_state.set_daily_labels(2, ['邮件'])
        daily_state.save_roster(['清浅酒洗涟漪', '芙若芊芷茹云', '迹逝迁遥迎返'],
                                renames={'芙若芊芷茹芸': '芙若芊芷茹云'})
        with open(daily_state.daily_choices_file(), encoding='utf-8') as file:
            saved = json.load(file)
        self.assertIn('芙若芊芷茹云', saved['names'])
        self.assertNotIn('芙若芊芷茹芸', saved['names'])

    def test_reorder_remaps_progress_by_name(self):
        state = daily_state.load_state()
        state.setdefault('chars', {})['1'] = {'商城': {'status': 'ok'}}
        daily_state.save_state(state)
        daily_state.save_roster(['迹逝迁遥迎返', '清浅酒洗涟漪', '芙若芊芷茹芸'])
        reloaded = daily_state.load_state()
        # 「清浅酒洗涟漪」从 1 号挪到 2 号，进度要跟着走
        self.assertEqual({'商城': {'status': 'ok'}}, reloaded['chars'].get('2'))
        self.assertNotIn('1', reloaded['chars'])


class TestMarkCharacterDone(unittest.TestCase):
    """进度页的「标记完成」：一键把五项记成已完成。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'configs'), exist_ok=True)
        with open(os.path.join(self.tmp, 'configs', 'characters.json'), 'w', encoding='utf-8') as file:
            json.dump({'total': 2, 'characters': [{'index': 1, 'name': '甲'},
                                                  {'index': 2, 'name': '乙'}]},
                      file, ensure_ascii=False)
        self.patches = [mock.patch.object(daily_state, 'app_root', return_value=self.tmp),
                        mock.patch.object(daily_state, '_today', return_value='2026-12-12')]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def test_marks_all_five_of_that_character_only(self):
        self.assertTrue(daily_state.mark_character_done(2))
        self.assertEqual([True] * 5, daily_state.done_of(2))
        self.assertEqual([False] * 5, daily_state.done_of(1))
        entry = daily_state.load_state()['chars']['2']
        self.assertEqual('手动标记完成', entry.get('shop_reason'))

    def test_overwrites_partial_progress(self):
        daily_state.mark_done('shop', index=1)
        daily_state.mark_skipped('mail', index=1)
        daily_state.mark_character_done(1)
        self.assertEqual([True] * 5, daily_state.done_of(1))

    def test_progress_rows_report_full(self):
        daily_state.mark_character_done(1)
        rows = daily_state.progress_rows()
        by_index = {row['index']: row for row in rows}
        self.assertEqual(5, by_index[1]['done'])
        self.assertEqual(0, by_index[2]['done'])


class TestDismantleActionButton(unittest.TestCase):
    """分解页的「分解」按钮不能被底部导航条里的同名标签顶替。"""

    def _make_task(self):
        from types import SimpleNamespace

        from src.tasks import dnf_dismantle as module

        class _StubTask(module.DnfDismantleTask):
            width = FRAME_WIDTH
            height = FRAME_HEIGHT
            frame = None
            dry_run = False

        task = object.__new__(_StubTask)
        task.next_frame = lambda *args, **kwargs: None
        task.sleep = lambda *args, **kwargs: None
        task.check_stop = lambda *args, **kwargs: None
        task.log_info = lambda *args, **kwargs: None
        task.log_warning = lambda *args, **kwargs: None
        task.log_debug = lambda *args, **kwargs: None
        task.log_error = lambda *args, **kwargs: None
        task.screenshot = lambda *args, **kwargs: None
        task.box_rel = lambda roi, name=None, pad=0.0: SimpleNamespace(
            x=0, y=0, width=10, height=10)
        task.clicks = []
        task.click_found = lambda box, name=None, after_sleep=0.0: task.clicks.append(name)
        return task, module

    def test_action_band_sits_above_nav_row(self):
        task, module = self._make_task()
        action_top, action_bottom = module.DISMANTLE_ACTION_ROI[1], (
            module.DISMANTLE_ACTION_ROI[1] + module.DISMANTLE_ACTION_ROI[3])
        entry_top = module.DISMANTLE_ENTRY_ROI[1]
        self.assertLessEqual(action_bottom, entry_top)
        self.assertLessEqual(action_bottom, 0.9)

    def test_waits_then_gives_up_without_button(self):
        task, module = self._make_task()
        task.dismantle_button = lambda: None
        task.ocr_match = lambda *args, **kwargs: None
        with mock.patch.object(module, 'DISMANTLE_BUTTON_TIMEOUT', 0.05):
            self.assertFalse(task.tap_dismantle())
        self.assertEqual([], task.clicks)

    def test_nothing_when_page_says_no_items_while_waiting(self):
        task, module = self._make_task()
        task.dismantle_button = lambda: None
        task.ocr_match = lambda match, box=None, threshold=0: (
            mock.Mock() if isinstance(match, str) and '没有可选择' in match else None)
        with mock.patch.object(module, 'DISMANTLE_BUTTON_TIMEOUT', 0.05):
            self.assertFalse(task.tap_dismantle())
        self.assertEqual([], task.clicks)

    def test_gray_button_is_not_clicked(self):
        task, module = self._make_task()
        button = mock.Mock()
        button.center.return_value = (1617, 939)
        task.dismantle_button = lambda: button
        task.is_gray_button = lambda box, label='按钮': True
        self.assertFalse(task.tap_dismantle())
        self.assertEqual([], task.clicks)

    def test_clicks_button_in_dry_run(self):
        task, module = self._make_task()
        button = mock.Mock()
        button.center.return_value = (1617, 939)
        task.dismantle_button = lambda: button
        task.is_gray_button = lambda box, label='按钮': False
        task.dry_run = True
        self.assertFalse(task.tap_dismantle())
        self.assertEqual([], task.clicks)

    def test_clicks_button_when_ready(self):
        task, module = self._make_task()
        button = mock.Mock()
        button.center.return_value = (1617, 939)
        task.dismantle_button = lambda: button
        task.is_gray_button = lambda box, label='按钮': False
        task.dry_run = False
        self.assertTrue(task.tap_dismantle())
        self.assertEqual(['分解'], task.clicks)


class TestChatPanelGuards(unittest.TestCase):
    """聊天面板开着时的误判与空等（另一台机器 27 角色的日志里出现过）。"""

    def _source(self, relative):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return io.open(os.path.join(root, relative), encoding='utf-8').read()

    def test_base_task_owns_chat_helpers(self):
        # is_chat_open / close_chat 必须放在基类，is_town() 才能排除聊天面板
        source = self._source('src/tasks/DnfBaseTask.py')
        self.assertIn('def is_chat_open(self)', source)
        self.assertIn('def close_chat(self', source)
        self.assertIn('if self.is_chat_open():', source)

    def test_shout_task_inherits_chat_helpers(self):
        source = self._source('src/tasks/dnf_shout.py')
        self.assertNotIn('def is_chat_open(self)', source)
        self.assertNotIn('def close_chat(self', source)
        self.assertIn('close_chat_and_finish()', source)

    def test_char_panel_closes_chat_first(self):
        source = self._source('src/tasks/dnf_char.py')
        panel = source[source.index('def open_char_panel'):source.index('def is_name_text')]
        self.assertIn('self.is_chat_open()', panel)
        self.assertIn('self.close_chat()', panel)
        self.assertIn('self.close_overlays()', panel)

    def test_char_list_scrolls_to_top_first(self):
        source = self._source('src/tasks/dnf_char.py')
        finder = source[source.index('def find_next_refreshable'):source.index('def switch_character')]
        self.assertIn('self.scroll_to_top()', finder)

    def test_batch_scan_checks_visible_screen_before_scrolling_to_top(self):
        source = self._source('src/tasks/dnf_char.py')
        scanner = source[source.index('def _target_above'):source.index('def switch_to_character')]
        self.assertIn('self.wait_scan_rows()', scanner)
        self.assertIn('_target_above(rows, index)', scanner)
        self.assertIn('self.scroll_to_top()', scanner)
        # 先看当前屏幕；只有目标在上方时才滑到顶部
        self.assertLess(scanner.index('self.wait_scan_rows()'),
                        scanner.index('self.scroll_to_top()'))

    def test_batch_scan_waits_for_list_load(self):
        source = self._source('src/tasks/dnf_char.py')
        scanner = source[source.index('def scan_for_character'):source.index('def switch_to_character')]
        self.assertIn('self.wait_scan_rows()', scanner)
        self.assertIn('def wait_scan_rows', source)

    def test_switch_character_uses_shop_column_guard(self):
        source = self._source('src/tasks/dnf_char.py')
        finder = source[source.index('def find_next_refreshable'):source.index('def switch_character')]
        self.assertIn('self.ensure_shop_column()', finder)

    def test_batch_aborts_after_two_switch_failures(self):
        source = self._source('src/tasks/dnf_char.py')
        self.assertIn('switch_failures += 1', source)
        self.assertIn('switch_failures >= 2', source)

    def test_mystic_shop_needs_two_signals(self):
        source = self._source('src/tasks/dnf_mystic.py')
        shop = source[source.index('def is_mystic_shop'):source.index('def _refresh_text')]
        self.assertIn('and self._free_counter', shop)


class TestCharPanelScanFallback(unittest.TestCase):
    """选角面板的行识别不依赖神秘商店列：该列认不出时用昵称列兜底。"""

    @staticmethod
    def _box(name, y, height=20):
        return SimpleNamespace(name=name, y=y, height=height)

    @staticmethod
    def _task(states, names):
        from src.tasks import dnf_char
        class _StubTask(dnf_char.DnfSwitchCharacterTask):
            # width/height/frame 在基类是只读 property，这里用类属性盖掉
            width = 1360
            height = 762
            frame = None

        task = object.__new__(_StubTask)
        task.ocr_roi = lambda roi, log=False: states if roi == dnf_char.MYSTIC_COLUMN_ROI else names
        return task

    def _patches(self):
        roster = [{'index': 1, 'name': '清浅酒洗涟漪'}, {'index': 2, 'name': '芙若芊芷茹芸'}]
        return [
            mock.patch.object(daily_state, 'load_roster', lambda: roster),
            mock.patch.object(daily_state, 'roster_names', lambda: [item['name'] for item in roster]),
        ]

    def test_rows_fall_back_to_name_column_when_mystic_column_empty(self):
        names = [self._box('清浅酒洗涟漪', 180), self._box('芙若芊芷茹芸', 236),
                 self._box('天帝', 200), self._box('244,871', 180), self._box('套装 I', 180),
                 self._box('正线', 185)]
        task = self._task([], names)
        first, second = self._patches()
        with first, second:
            rows = task.scan_rows()
        self.assertEqual([1, 2], [row['index'] for row in rows])
        self.assertEqual(['清浅酒洗涟漪', '芙若芊芷茹芸'], [row['name'] for row in rows])
        self.assertTrue(all(not row['refreshable'] for row in rows))

    def test_rows_use_mystic_column_when_available(self):
        states = [self._box('可刷新', 180), self._box('09:04:04', 236)]
        names = [self._box('清浅酒洗涟漪', 180), self._box('芙若芊芷茹芸', 236)]
        task = self._task(states, names)
        first, second = self._patches()
        with first, second:
            rows = task.scan_rows()
        self.assertEqual(2, len(rows))
        self.assertEqual(['清浅酒洗涟漪', '芙若芊芷茹芸'], [row['name'] for row in rows])
        self.assertTrue(rows[0]['refreshable'])
        self.assertEqual('09:04:04', rows[1]['state'])

    def test_rows_mix_mystic_and_name_fallback(self):
        states = [self._box('可刷新', 180)]
        names = [self._box('清浅酒洗涟漪', 180), self._box('芙若芊芷茹芸', 236)]
        task = self._task(states, names)
        first, second = self._patches()
        with first, second:
            rows = task.scan_rows()
        self.assertEqual([1, 2], [row['index'] for row in rows])
        self.assertEqual('', rows[1]['state'])

    def test_wait_scan_rows_polls_until_list_loads(self):
        calls = []
        task = self._task([], [])
        task.refresh_frame = lambda: None
        task.sleep = lambda seconds: None

        def fake_scan():
            calls.append(1)
            return [{'index': 1, 'name': '清浅酒洗涟漪'}] if len(calls) >= 3 else []

        task.scan_rows = fake_scan
        rows = task.wait_scan_rows(attempts=12)
        # 第 3 次首次非空、第 4 次再次相同 → 连续两次一致才返回
        self.assertEqual(4, len(calls))
        self.assertEqual('清浅酒洗涟漪', rows[0]['name'])

    def test_wait_scan_rows_waits_for_partial_rows_to_finish(self):
        calls = []
        task = self._task([], [])
        task.refresh_frame = lambda: None
        task.sleep = lambda seconds: None
        partial = [{'index': 8, 'name': '桃榆枝枫林析', 'online': False}]
        full = [{'index': 8, 'name': '桃榆枝枫林析', 'online': False},
                {'index': 9, 'name': '线绊纤纺纱缘', 'online': True}]

        def fake_scan():
            calls.append(1)
            if len(calls) == 1:
                return partial
            return full

        task.scan_rows = fake_scan
        rows = task.wait_scan_rows(attempts=12)
        # 第 1 次只有 1 行（动画中），第 2/3 次都是完整的 2 行
        self.assertEqual(3, len(calls))
        self.assertEqual(2, len(rows))

    def test_wait_scan_rows_gives_up_after_attempts(self):
        calls = []
        task = self._task([], [])
        task.refresh_frame = lambda: None
        task.sleep = lambda seconds: None
        task.scan_rows = lambda: calls.append(1) or []
        self.assertEqual([], task.wait_scan_rows(attempts=4))
        self.assertEqual(4, len(calls))

    def test_rows_mark_online_row_from_badge(self):
        states = [self._box('可刷新', 180), self._box('可刷新', 236)]
        names = [self._box('在线', 170), self._box('清浅酒洗涟漪', 180),
                 self._box('芙若芊芷茹芸', 236)]
        task = self._task(states, names)
        first, second = self._patches()
        with first, second:
            rows = task.scan_rows()
        self.assertTrue(rows[0]['online'])
        self.assertFalse(rows[1]['online'])
        self.assertEqual(['清浅酒洗涟漪', '芙若芊芷茹芸'], [row['name'] for row in rows])

    def test_name_text_rejects_antimagic_and_placeholder(self):
        task = self._task([], [])
        self.assertFalse(task.is_name_text('❄214,129元素圣灵'))
        self.assertFalse(task.is_name_text('创建角色'))
        self.assertTrue(task.is_name_text('清浅酒洗涟漪'))

    def test_rows_ignore_antimagic_line_and_placeholder(self):
        names = [self._box('清浅酒洗涟漪', 180), self._box('❄214,129元素圣灵', 205),
                 self._box('创建角色', 300)]
        task = self._task([], names)
        first, second = self._patches()
        with first, second:
            rows = task.scan_rows()
        self.assertEqual(1, len(rows))
        self.assertEqual('清浅酒洗涟漪', rows[0]['name'])

    def test_scan_rows_reads_roster_once(self):
        roster = [{'index': 1, 'name': '清浅酒洗涟漪'}, {'index': 2, 'name': '芙若芊芷茹芸'}]
        calls = []

        def load_roster():
            calls.append(1)
            return roster

        names = [self._box('清浅酒洗涟漪', 180), self._box('芙若芊芷茹芸', 236)]
        task = self._task([], names)
        with mock.patch.object(daily_state, 'load_roster', load_roster), \
                mock.patch.object(daily_state, 'roster_names', lambda: [item['name'] for item in roster]):
            rows = task.scan_rows()
        self.assertEqual(1, len(calls))
        self.assertEqual([1, 2], [row['index'] for row in rows])


class TestBatchOptimizations(unittest.TestCase):
    """批量-角色日常优化：抓帧重试、在线判定、滚动方向与按钮轮询。"""

    @staticmethod
    def _base_task():
        task = DnfBaseTask.__new__(DnfBaseTask)
        task.check_stop = lambda: None
        task.sleep = lambda seconds: None
        task.log_warning = lambda message: None
        task.log_info = lambda message: None
        return task

    @staticmethod
    def _batch_task():
        from src.tasks import dnf_char
        task = dnf_char.DnfBatchDailyTask.__new__(dnf_char.DnfBatchDailyTask)
        task.check_stop = lambda: None
        task.sleep = lambda seconds: None
        task.log_warning = lambda message: None
        task.log_info = lambda message: None
        return task

    def test_refresh_frame_safe_retries_until_success(self):
        task = self._base_task()
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise Exception('抓取游戏画面失败')

        task.refresh_frame = flaky
        self.assertTrue(task.refresh_frame_safe(tries=3))
        self.assertEqual(3, len(calls))

    def test_refresh_frame_safe_returns_false_after_failures(self):
        task = self._base_task()
        task.refresh_frame = mock.Mock(side_effect=Exception('抓取游戏画面失败'))
        self.assertFalse(task.refresh_frame_safe(tries=2))
        self.assertEqual(2, task.refresh_frame.call_count)

    def test_refresh_frame_safe_propagates_stop_exception(self):
        from ok.task.exceptions import TaskDisabledException
        task = self._base_task()
        task.refresh_frame = mock.Mock(side_effect=TaskDisabledException())
        with self.assertRaises(TaskDisabledException):
            task.refresh_frame_safe(tries=3)

    def test_ensure_game_ready_consumes_skip_flag(self):
        task = self._base_task()
        task._skip_next_game_ready = True
        self.assertTrue(task.ensure_game_ready())
        self.assertFalse(task._skip_next_game_ready)

    def test_run_child_task_skips_child_ready_wait_when_parent_verified(self):
        parent = self._base_task()
        parent._game_ready_verified = True
        parent.info = object()
        child = SimpleNamespace(run=lambda: True)
        parent.get_task_by_class = lambda task_class: child
        self.assertTrue(parent.run_child_task(object))
        self.assertTrue(child._skip_next_game_ready)

    def test_online_target_skips_click_and_start_game(self):
        task = self._batch_task()
        task.open_char_panel = lambda: True
        task.scan_for_character = lambda index, name: {'index': 1, 'name': '甲', 'online': True, 'state': ''}
        task.click_row = lambda row: self.fail('在线角色不该点行')
        task.tap_start_game = lambda: self.fail('在线角色不该点开始游戏')
        closed, ready = [], []
        task.close_char_panel = lambda: closed.append(1) or True
        task.wait_town_ready = lambda timeout=10: ready.append(timeout) or True
        with mock.patch.object(daily_state, 'format_character', lambda index, name=None: f'{index:02d}.{name}'):
            self.assertTrue(task.switch_to_character({'index': 1, 'name': '甲'}))
        self.assertEqual([1], closed)
        self.assertEqual([10], ready)

    def test_scan_for_character_scrolls_to_top_when_target_is_above(self):
        task = self._batch_task()
        rows_page = [{'index': 5, 'name': '戊'}, {'index': 6, 'name': '己'}]
        top_page = [{'index': 1, 'name': '甲'}]
        pages = [rows_page, top_page]
        task.wait_scan_rows = lambda: pages.pop(0)
        tops = []
        task.scroll_to_top = lambda: tops.append(1)
        roster = [{'index': 1, 'name': '甲'}, {'index': 5, 'name': '戊'}, {'index': 6, 'name': '己'}]
        with mock.patch.object(daily_state, 'load_roster', lambda: roster), \
                mock.patch.object(daily_state, 'format_character', lambda index, name=None: f'{index:02d}.{name}'):
            row = task.scan_for_character(1, '甲')
        self.assertEqual(1, row['index'])
        self.assertEqual([1], tops)

    def test_scan_for_character_falls_back_to_top_after_down_scan_misses(self):
        task = self._batch_task()
        task.wait_scan_rows = lambda: [{'index': None, 'name': ''}]
        tops = []
        task.scroll_to_top = lambda: tops.append(1)
        task._scan_down_for_character = mock.Mock(side_effect=[None, {'index': 1, 'name': '甲'}])
        with mock.patch.object(daily_state, 'format_character', lambda index, name=None: f'{index:02d}.{name}'):
            row = task.scan_for_character(1, '甲')
        self.assertEqual(1, row['index'])
        self.assertEqual([1], tops)

    def test_wait_town_checks_immediately_without_sleeping_first(self):
        task = self._batch_task()
        sleeps = []
        task.sleep = lambda seconds: sleeps.append(seconds)
        task.refresh_frame_safe = lambda tries=1, quiet=False: True
        task.is_town = lambda: True
        task.wait_town_ready = lambda timeout=10: True
        self.assertTrue(task.wait_town(timeout=5))
        self.assertEqual([], sleeps)

    def test_wait_town_recovers_after_capture_failure(self):
        task = self._batch_task()
        attempts = []

        def safe(tries=1, quiet=False):
            attempts.append(1)
            return len(attempts) >= 2

        task.refresh_frame_safe = safe
        task.is_town = lambda: True
        task.sleep = lambda seconds: None
        task.wait_town_ready = lambda timeout=10: True
        warnings = []
        task.log_warning = lambda message: warnings.append(message)
        self.assertTrue(task.wait_town(timeout=5))
        self.assertGreaterEqual(len(attempts), 2)
        self.assertTrue(any('抓取游戏画面失败' in message for message in warnings))

    def test_tap_start_game_polls_until_button_is_enabled(self):
        task = self._batch_task()
        task.box_rel = lambda roi: None
        task.refresh_frame_safe = lambda tries=2, interval=0.3, quiet=True: True
        task.ocr_match = lambda text, box=None: SimpleNamespace(name='开始游戏')
        grays = iter([True, False])
        task.is_gray_button = lambda found: next(grays)
        task.sleep = lambda seconds: None
        clicks = []
        task.click_found = lambda found, label, after_sleep=0: clicks.append((label, after_sleep))
        self.assertTrue(task.tap_start_game())
        self.assertEqual([('开始游戏', 1.0)], clicks)

    def test_tap_start_game_skips_when_selected_character_is_current(self):
        task = self._batch_task()
        task.box_rel = lambda roi: None
        task.refresh_frame_safe = lambda tries=2, interval=0.3, quiet=True: True
        task.ocr_match = lambda text, box=None: SimpleNamespace(name='开始游戏')
        task.is_gray_button = lambda found: True
        task.sleep = lambda seconds: None
        closed = []
        task.close_char_panel = lambda: closed.append(1) or True
        task.click_found = lambda *args, **kwargs: self.fail('灰按钮不该点')
        self.assertTrue(task.tap_start_game())
        self.assertEqual([1], closed)

    def test_ocr_contains_accepts_merged_top_bar_text(self):
        task = self._base_task()
        task.ocr_texts = lambda roi: [('拍卖行商城冒险任务', None), ('角色', None)]
        self.assertTrue(task.ocr_contains('商城', (0.45, 0.0, 0.55, 0.14)))
        self.assertFalse(task.ocr_contains('活动', (0.45, 0.0, 0.55, 0.14)))

    def test_wait_town_ready_accepts_merged_ocr_labels(self):
        task = self._base_task()
        task.box_rel = lambda roi: None
        task.refresh_frame_safe = lambda tries=1, quiet=True: True
        task.is_town = lambda: True
        task.ocr_texts = lambda roi: ([('拍卖行商城冒险任务', None)] if roi[1] == 0.0
                                      else [('角色打造冒险背包', None)])
        self.assertTrue(task.wait_town_ready(timeout=2))


class TestBatchSwitchSimulation(unittest.TestCase):
    """模拟批量-角色日常：跑完一个角色的日常后，按昵称匹配选角面板并顺序切到下一个角色。"""

    ROSTER = [
        {'index': 1, 'name': '清浅酒洗涟漪'},
        {'index': 2, 'name': '芙若芊芷茹芸'},
        {'index': 3, 'name': '迹逝迁遥迎返'},
    ]
    LABELS = ['商城', '喊话']
    # 面板上 OCR 出来的昵称：1 号故意带错字，验证模糊匹配
    PANEL_NAMES = {1: '清浅酒洗涟旖', 2: '芙若芊芷茹芸', 3: '迹逝迁遥迎返'}

    def _run_batch(self, done_marks=None):
        from src.tasks import dnf_char

        roster = self.ROSTER
        done = {item['index']: list((done_marks or {}).get(item['index'], [False] * len(daily_state.KINDS)))
                for item in roster}
        events, lines, clicked, scrolled = [], [], [], []
        current = {'index': None}

        task = dnf_char.DnfBatchDailyTask.__new__(dnf_char.DnfBatchDailyTask)
        task.default_config = {}
        task.config = {}
        task._enabled_when_started = None

        def scan_rows():
            rows = []
            for position, entry in enumerate(roster):
                display = self.PANEL_NAMES[entry['index']]
                rows.append({
                    'y': 200 + position * 56,
                    'name': display,
                    'refreshable': False,
                    'state': '',
                    'index': task.match_roster_index(display),
                })
            return rows

        def click_row(row):
            clicked.append(row['index'])

        def tap_start_game():
            if clicked:
                events.append(('switch', clicked[-1]))
            return True

        class_to_kind = {class_name: kind for _label, _option, _module, class_name, kind
                         in dnf_char.DAILY_CHOICES}

        def run_child_task(task_class):
            kind = class_to_kind[task_class.__name__]
            done[current['index']][daily_state.KINDS.index(kind)] = True
            events.append(('task', current['index'], kind))
            return True

        def set_current_index(index):
            current['index'] = int(index)
            events.append(('current', current['index']))

        def mark_done(kind, reason=None, index=None):
            target = current['index'] if index is None else int(index)
            done[target][daily_state.KINDS.index(kind)] = True
            return True

        task.check_stop = lambda: None
        task.ensure_game_ready = lambda: None
        task.finish = lambda: None
        task.info_set = lambda *args, **kwargs: None
        task.log_info = lambda message: lines.append(message)
        task.log_warning = lambda message: lines.append(message)
        task.log_error = lambda message: lines.append(message)
        task.open_char_panel = lambda: True
        task.close_char_panel = lambda: None
        task.scroll_to_top = lambda: scrolled.append('top')
        task.scroll_rows = lambda: scrolled.append('down')
        task.wait_scan_rows = scan_rows
        task.scan_rows = scan_rows
        task.click_row = click_row
        task.tap_start_game = tap_start_game
        task.wait_town = lambda: True
        task.run_child_task = run_child_task

        patches = [
            mock.patch.object(daily_state, 'load_roster', lambda: roster),
            mock.patch.object(daily_state, 'roster_names', lambda: [item['name'] for item in roster]),
            mock.patch.object(daily_state, 'roster_name',
                              lambda index: next((item['name'] for item in roster
                                                  if item['index'] == index), '')),
            mock.patch.object(daily_state, 'format_character',
                              lambda index, name=None: f'{index:02d}.{name or ""}'),
            mock.patch.object(daily_state, 'daily_labels_for', lambda index: self.LABELS),
            mock.patch.object(daily_state, 'done_of',
                              lambda index: list(done.get(int(index), [False] * len(daily_state.KINDS)))),
            mock.patch.object(daily_state, 'current_index', lambda: current['index']),
            mock.patch.object(daily_state, 'set_current_index', set_current_index),
            mock.patch.object(daily_state, 'mark_done', mark_done),
            mock.patch.object(daily_state, 'mark_skipped', lambda *args, **kwargs: False),
            mock.patch.object(daily_state, 'write_progress_markdown', lambda: None),
            mock.patch.object(daily_state, 'record_time', lambda *args, **kwargs: None),
            mock.patch.dict(os.environ, {'DNFM_DRY_RUN': '0'}, clear=False),
        ]
        for patch in patches:
            patch.start()
        try:
            self.assertTrue(task.run())
        finally:
            for patch in reversed(patches):
                patch.stop()
        return events, done, lines, scrolled

    def test_completes_tasks_then_switches_in_roster_order(self):
        events, done, _lines, scrolled = self._run_batch()

        # 切换顺序 = 名单顺序（1 号靠模糊匹配 OCR 错字「清浅酒洗涟旖」认出）
        self.assertEqual([1, 2, 3], [event[1] for event in events if event[0] == 'switch'])
        # 当前屏幕能看到下一个角色，不需要滚动列表
        self.assertEqual([], scrolled)
        # 每个角色先跑完勾选的日常，再切下一个
        self.assertEqual(
            [('task', 1, 'shop'), ('task', 1, 'shout'),
             ('task', 2, 'shop'), ('task', 2, 'shout'),
             ('task', 3, 'shop'), ('task', 3, 'shout')],
            [event for event in events if event[0] == 'task'])
        for index in (1, 2, 3):
            self.assertTrue(done[index][daily_state.KINDS.index('shop')])
            self.assertTrue(done[index][daily_state.KINDS.index('shout')])
            self.assertFalse(done[index][daily_state.KINDS.index('mail')])

    def test_fully_done_character_is_skipped_before_switch(self):
        events, _done, _lines, _scrolled = self._run_batch({2: [True] * len(daily_state.KINDS)})
        self.assertEqual([1, 3], [event[1] for event in events if event[0] == 'switch'])

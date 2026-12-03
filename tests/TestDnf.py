"""ok-dnfm 的离线单元测试（不连模拟器、不改游戏状态）。

只测纯逻辑：名单/状态读写、进度表生成、MAA 坐标换算、邮箱计数解析。
真机流程验证请用 ``tests/run_task.py`` 与 ``tests/probe_*.py``。
"""

import json
import logging
import os
import re
import tempfile
import unittest
from unittest import mock

from src.dnf import daily_state, log_noise
from src.dnf.regions import REGIONS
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


class TestPerCharacterDailyChoices(unittest.TestCase):
    """批量-角色日常按角色勾选日常的选择逻辑。"""

    @staticmethod
    def _make_task(config):
        from src.tasks import dnf_char

        task = dnf_char.DnfBatchDailyTask.__new__(dnf_char.DnfBatchDailyTask)
        task.default_config = {}
        task.config = config
        return task

    def test_checked_items_filter_tasks(self):
        task = self._make_task({daily_state.format_character(3): ['邮件', '分解']})
        labels = [label for label, _option, _class, _kind in task.daily_choices_for(3)]
        self.assertEqual(['邮件', '分解'], labels)

    def test_missing_key_means_all_five(self):
        # 「设置」里已经没有全局日常勾选了，没有独立配置的角色按五项全开处理
        task = self._make_task({})
        labels = [label for label, _option, _class, _kind in task.daily_choices_for(5)]
        self.assertEqual(['商城', '喊话', '邮件', '神秘', '分解'], labels)
        labels = [label for label, _option, _class, _kind in task.daily_choices_for(None)]
        self.assertEqual(['商城', '喊话', '邮件', '神秘', '分解'], labels)

    def test_default_config_has_no_max_characters(self):
        # 「批量-角色日常」不再限制单次处理数量，配置里也不该再出现 max characters
        from src.tasks import dnf_char

        task = object.__new__(dnf_char.DnfBatchDailyTask)
        task.default_config = {}
        task.config_description = {}
        task.config_type = {}
        task.config = {}
        with mock.patch.object(dnf_char.DnfBatchDailyTask, 'sync_character_configs', lambda self: None), \
                mock.patch('ok.task.task.BaseTask.__init__', lambda self, *a, **k: None):
            dnf_char.DnfBatchDailyTask.__init__(task)
        self.assertNotIn('max characters', task.default_config)

    def test_empty_selection_returns_nothing(self):
        task = self._make_task({daily_state.format_character(7): []})
        self.assertEqual([], task.daily_choices_for(7))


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
        self.assertLessEqual(len(record.getMessage()), log_noise.MAX_MESSAGE_CHARS + 2)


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


if __name__ == '__main__':
    unittest.main()
"""ok-dnfm 的离线单元测试（不连模拟器、不改游戏状态）。

只测纯逻辑：名单/状态读写、进度表生成、MAA 坐标换算、邮箱计数解析。
真机流程验证请用 ``tests/run_task.py`` 与 ``tests/probe_*.py``。
"""

import json
import os
import re
import tempfile
import unittest
from unittest import mock

from src.dnf import daily_state
from src.dnf.regions import REGIONS
from src.tasks.DnfBaseTask import FRAME_HEIGHT, FRAME_WIDTH, MAA_GAME_HEIGHT, MAA_GAME_TOP, MAA_WIDTH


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


class TestPerCharacterDailyChoices(unittest.TestCase):
    """批量-角色日常按角色勾选日常的选择逻辑。"""

    @staticmethod
    def _make_task(config):
        from src.tasks import dnf_char

        task = dnf_char.DnfBatchDailyTask.__new__(dnf_char.DnfBatchDailyTask)
        task.default_config = {}
        task.config = config
        task.get_global_config = lambda name: {
            'Shop Special Follow': False,
            'World Daily Shout': False,
            'Mail Claim': True,
            'Mystic Shop': True,
            'Dismantle Gear': False,
        }
        return task

    def test_checked_items_filter_tasks(self):
        task = self._make_task({daily_state.format_character(3): ['邮件', '分解']})
        labels = [label for label, _option, _class, _kind in task.daily_choices_for(3)]
        self.assertEqual(['邮件', '分解'], labels)

    def test_missing_key_falls_back_to_global_option(self):
        task = self._make_task({})
        labels = [label for label, _option, _class, _kind in task.daily_choices_for(5)]
        self.assertEqual(['邮件', '神秘'], labels)
        labels = [label for label, _option, _class, _kind in task.daily_choices_for(None)]
        self.assertEqual(['邮件', '神秘'], labels)

    def test_empty_selection_returns_nothing(self):
        task = self._make_task({daily_state.format_character(7): []})
        self.assertEqual([], task.daily_choices_for(7))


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


if __name__ == '__main__':
    unittest.main()

"""临时验证脚本：检查「按标题关界面」的改动在真机上是否成立。

用法：``python tests/verify_panels.py``

只在需要人工核对时跑（会打开商城再关掉），不属于单元测试。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import config

# 允许在 GUI 开着的时候单独跑（否则会撞单实例互斥）
config['check_mutex'] = False

from ok import run_task

from src.tasks.DnfBaseTask import DnfBaseTask


class VerifyPanelsTask(DnfBaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '面板识别验证'
        self.description = '打开商城/背包后按标题关闭，验证 ensure_return_to_town 的新逻辑'

    def _report(self, tag):
        self.refresh_frame()
        print(f'[{tag}] title={self.current_panel_title()!r} is_town={self.is_town()}', flush=True)

    def run(self):
        self.ensure_game_ready()
        self._report('start')

        found = self.ocr_match('商城', box=self.box_rel((0.55, 0.0, 0.45, 0.14)))
        if found is None:
            print('没找到「商城」入口', flush=True)
            return False
        self.click_box(found, after_sleep=2.0)
        self._report('after_open_mall')

        self.close_panel()
        self.sleep(1.2)
        self._report('after_close_panel')

        if not self.is_town():
            self.ensure_return_to_town(4)
            self._report('after_ensure_town')

        found = self.ocr_match('背包', box=self.box_rel((0.86, 0.84, 0.14, 0.16)))
        if found is not None:
            self.click_box(found, after_sleep=2.0)
            self._report('after_open_backpack')
            self.close_panel()
            self.sleep(1.2)
            self._report('after_close_backpack')

        ok = self.ensure_return_to_town(4)
        self._report('final')
        print(f'ensure_return_to_town -> {ok}', flush=True)
        return ok


if __name__ == '__main__':
    run_task(config, task=VerifyPanelsTask)

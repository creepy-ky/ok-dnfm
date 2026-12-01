"""开发期探针任务：验证 ok-script + Androws 适配层是否工作正常。

用法：``.venv\\Scripts\\python.exe tests\\probe_task.py``
"""

import os
import sys

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_ROOT)
os.chdir(APP_ROOT)

from ok import run_task  # noqa: E402

from src.config import config  # noqa: E402
from src.tasks.DnfBaseTask import DnfBaseTask  # noqa: E402


class ProbeTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '探针任务'
        self.description = '检查截图、模板匹配与界面判断'

    def run(self):
        frame = self.refresh_frame()
        self.log_info(f'帧尺寸 {frame.shape}')
        self.log_info(f'模拟器设备 {self.executor.device_manager.device}')
        self.log_info(f'是否城镇界面 {self.is_town()}')
        for name in ('mailbox_entry', 'backpack_btn', 'adventure_entry', 'select_char_btn', 'mall_entry',
                     'special_follow', 'chat_dialog'):
            self.log_info(f'{name} -> {self.find_tpl(name)}')
        return True


if __name__ == '__main__':
    run_task(config, task=ProbeTask)

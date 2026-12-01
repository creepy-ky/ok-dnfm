"""调试：全屏模板匹配的得分与坐标，确认置信度尺度。"""

import os
import sys

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_ROOT)
os.chdir(APP_ROOT)

import cv2  # noqa: E402

from ok import run_task  # noqa: E402

from src.config import config  # noqa: E402
from src.tasks.DnfBaseTask import DnfBaseTask  # noqa: E402


class DebugScoreTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '模板得分调试'
        self.description = '打印全屏模板匹配得分'

    def run(self):
        frame = self.refresh_frame()
        cv2.imwrite(os.path.join('.probe', 'debug_frame.png'), frame)
        feature_set = self.executor.feature_set
        for name in ('mailbox_entry', 'backpack_btn', 'adventure_entry', 'select_char_btn', 'mall_entry'):
            feature_set.ensure_feature(name)
            feature = feature_set.feature_dict.get(name)
            if feature is None:
                self.log_info(f'{name}: 未加载')
                continue
            result = cv2.matchTemplate(frame, feature.mat, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)
            self.log_info(f'{name}: 全屏最高分={max_val:.3f} @{max_loc} 模板尺寸={feature.mat.shape[1]}x{feature.mat.shape[0]}')
            found = self.find_one(name, threshold=0.5)
            self.log_info(f'{name}: find_one(0.5)={found}')
        return True


if __name__ == '__main__':
    run_task(config, task=DebugScoreTask)

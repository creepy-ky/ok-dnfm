"""调试模板匹配：打印 FeatureSet 的加载情况与得分。"""

import os
import sys

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_ROOT)
os.chdir(APP_ROOT)

import cv2  # noqa: E402

from ok import run_task  # noqa: E402

from src.config import config  # noqa: E402
from src.tasks.DnfBaseTask import DnfBaseTask  # noqa: E402


class DebugTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '模板调试'
        self.description = '打印模板匹配细节'

    def run(self):
        frame = self.refresh_frame()
        feature_set = self.executor.feature_set
        self.log_info(f'load_success={feature_set.load_success} width={feature_set.width} height={feature_set.height}')
        self.log_info(f'template_folder={feature_set.template_folder}')
        self.log_info(f'特征数={len(feature_set.feature_dict)} 名字={sorted(feature_set.feature_dict)[:8]}')
        self.log_info(f'feature_exists={feature_set.feature_exists("mailbox_entry")}')
        box = feature_set.box_dict.get('mailbox_entry')
        self.log_info(f'box_dict[mailbox_entry]={box}')
        found = self.find_one('mailbox_entry', threshold=0.4)
        self.log_info(f'find_one(mailbox_entry, 0.4)={found}')
        found = self.find_one('mailbox_entry', threshold=0.2, box=self.box_of_screen(0.0, 0.60, width=0.40, height=0.40))
        self.log_info(f'find_one(mailbox_entry, 0.2, box)={found}')
        template = cv2.imread(os.path.join('assets', 'templates', sorted(os.listdir('assets/templates'))[0]))
        self.log_info(f'first template shape={template.shape}')
        return True


if __name__ == '__main__':
    run_task(config, task=DebugTask)

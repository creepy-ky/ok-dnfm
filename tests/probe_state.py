"""打印当前界面的判定细节，便于调阈值与 ROI。

用法::

    python tests/probe_state.py
"""

import os
import sys

import cv2

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_ROOT)
os.chdir(APP_ROOT)

from ok import run_task  # noqa: E402

from src.config import config  # noqa: E402
from src.tasks.DnfBaseTask import DnfBaseTask  # noqa: E402

TEMPLATES = {
    'select_char_btn': (0, 0, 220, 220),
    'mall_entry': (800, 0, 500, 180),
    'mall_back': (0, 0, 360, 160),
    'chat_close': (400, 0, 400, 240),
    'adventure_entry': (1000, 520, 300, 240),
    'backpack_btn': (900, 600, 450, 160),
    'mailbox_entry': (0, 400, 400, 300),
    'special_follow': (0, 400, 280, 320),
    'buy_btn': (900, 550, 320, 170),
    'buy_btn_disabled': (900, 550, 320, 170),
    'mystic_back': (0, 0, 286, 138),
    'refresh_btn': (900, 560, 400, 180),
    'free_count_label': (900, 0, 400, 140),
    'dismantle_btn': (900, 500, 400, 240),
    'char_mail_tab': (0, 50, 260, 420),
    'claim_all': (490, 530, 560, 238),
    'confirm_btn': (500, 280, 640, 260),
}


class ProbeStateTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '界面探测'
        self.description = '打印模板得分与 OCR 结果'

    def run(self):
        frame = self.refresh_frame()
        os.makedirs('.probe', exist_ok=True)
        cv2.imwrite(os.path.join('.probe', 'state.png'), frame)
        self.log_info(f'帧={frame.shape}  is_town={self.is_town()}  is_char_info={self.is_char_info_panel()}')
        for name, roi in TEMPLATES.items():
            box = self.box_maa(*roi, pad=0.02)
            found = self.find_tpl(name, box=box, threshold=0.3)
            if found is None:
                self.log_info(f'模板 {name}: 未命中')
            else:
                self.log_info(f'模板 {name}: {found.confidence:.3f} @{found.center()} {found.width}x{found.height}')
        for label, (x, y, w, h) in {
            '左上': (0.0, 0.0, 0.35, 0.22),
            '顶部': (0.55, 0.0, 0.45, 0.14),
            '左下': (0.0, 0.60, 0.40, 0.40),
            '右下': (0.75, 0.85, 0.25, 0.15),
            '中央': (0.25, 0.25, 0.50, 0.50),
        }.items():
            boxes = self.ocr(box=self.box_of_screen(x, y, width=w, height=h))
            text = ' | '.join(f'{(item.name or "")}@({item.center()[0]},{item.center()[1]})' for item in boxes)
            self.log_info(f'OCR {label}: {text}')
        return True


if __name__ == '__main__':
    run_task(config, task=ProbeStateTask)

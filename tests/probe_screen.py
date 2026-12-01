"""把当前屏幕的 OCR 结果按区域打出来，用于标定任意界面的控件坐标。"""

from ok import run_task

from src.config import config
from src.tasks.DnfBaseTask import DnfBaseTask


class ProbeScreenTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'ProbeScreenTask'

    def dump(self, label, roi):
        x, y, width, height = roi
        boxes = self.ocr_roi(roi, log=False)
        self.log_info(f'--- {label} ---')
        if not boxes:
            self.log_info('   (无文本)')
        for box in boxes:
            self.log_info(f'   "{box.name}" @({box.x},{box.y},{box.width}x{box.height}) conf={box.confidence}')

    def run(self):
        self.ensure_game_ready()
        self.refresh_frame()
        self.screenshot('probe_screen', frame=self.frame)
        self.log_info(f'is_town={self.is_town()}')
        self.dump('全屏', (0.0, 0.0, 1.0, 1.0))
        return True


if __name__ == '__main__':
    run_task(config, task=ProbeScreenTask)

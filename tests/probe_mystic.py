"""打开神秘商店后，把底部区域和货架区域的 OCR 结果全部打出来，用于标定坐标。"""

from ok import run_task

from src.config import config
from src.tasks.dnf_mystic import DnfMysticShopTask


class ProbeMysticTask(DnfMysticShopTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'ProbeMysticTask'

    def dump(self, label, x, y, to_x, to_y):
        boxes = self.ocr(x, y, to_x, to_y, log=False)
        self.log_info(f'--- {label} ---')
        for box in boxes:
            self.log_info(f'   "{box.name}" @({box.x},{box.y},{box.width}x{box.height}) conf={box.confidence}')
        if not boxes:
            self.log_info('   (无文本)')

    def run(self):
        self.ensure_game_ready()
        if not self.open_mystic_shop():
            self.log_error('没进入神秘商店')
            return False
        self.sleep(0.8)
        self.refresh_frame()
        self.screenshot('probe_mystic', frame=self.frame)
        self.dump('底部整行 (0.0,0.78)-(1.0,1.0)', 0.0, 0.78, 1.0, 1.0)
        self.dump('货架右侧 (0.55,0.08)-(1.0,0.80)', 0.55, 0.08, 1.0, 0.80)
        self.dump('左上标题 (0.0,0.0)-(0.45,0.16)', 0.0, 0.0, 0.45, 0.16)
        self.log_info(f'is_mystic_shop={self.is_mystic_shop()} free_remaining={self.free_remaining()}')
        return True


if __name__ == '__main__':
    run_task(config, task=ProbeMysticTask)

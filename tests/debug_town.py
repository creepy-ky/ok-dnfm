"""打印 is_town() 各判据在**当前帧**上的命中情况，便于定位误判。"""

from ok import run_task

from src.config import config
from src.tasks.DnfBaseTask import DnfBaseTask


class DebugTownTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'DebugTownTask'

    def check(self, label, name, box, threshold):
        found = self.find_tpl(name, box=box, threshold=threshold)
        score = f'{found.confidence:.1f}' if found is not None else '-'
        where = f'@({found.x},{found.y})' if found is not None else ''
        self.log_info(f'{label:22s} {name:18s} thr={threshold:.2f} score={score} {where}')
        return found

    def run(self):
        self.ensure_game_ready()
        self.refresh_frame()
        self.log_info('--- 反例判据（命中即判非城镇） ---')
        self.check('mall_back', 'mall_back', self.box_maa(0, 0, 360, 160), 0.55)
        self.check('mystic_back', 'mystic_back', self.box_maa(0, 0, 286, 138), 0.78)
        self.check('chat_close', 'chat_close', self.box_maa(400, 0, 400, 240), 0.55)
        self.log_info('--- 正例判据 ---')
        self.check('adventure_entry', 'adventure_entry', self.box_maa(1000, 520, 300, 240, pad=0.02), 0.85)
        self.check('backpack_btn', 'backpack_btn', self.box_maa(900, 600, 450, 160, pad=0.02), 0.80)
        self.check('select_char_btn', 'select_char_btn', self.box_maa(0, 0, 220, 220, pad=0.02), 0.55)
        self.log_info(f'最终 is_town={self.is_town()}')
        return True


if __name__ == '__main__':
    run_task(config, task=DebugTownTask)

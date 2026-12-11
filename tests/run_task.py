"""在无界面模式下直接跑一个 DNF 任务，方便调试。

用法::

    python tests/run_task.py mail

可用的任务名见下方 ``TASKS``。
"""

import os
import sys

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_ROOT)
os.chdir(APP_ROOT)

from ok import run_task  # noqa: E402

from src.config import config  # noqa: E402
from src.tasks.dnf_char import DnfBatchDailyTask, DnfSwitchCharacterTask  # noqa: E402
from src.tasks.dnf_dismantle import DnfDismantleTask  # noqa: E402
from src.tasks.dnf_dungeon import DnfDungeonFarmTask  # noqa: E402
from src.tasks.dnf_mail import DnfMailClaimTask  # noqa: E402
from src.tasks.dnf_mystic import DnfMysticShopTask  # noqa: E402
from src.tasks.dnf_shop import DnfShopSpecialFollowTask  # noqa: E402
from src.tasks.dnf_shout import DnfWorldDailyShoutTask  # noqa: E402

TASKS = {
    'shop': DnfShopSpecialFollowTask,
    'shout': DnfWorldDailyShoutTask,
    'mail': DnfMailClaimTask,
    'mystic': DnfMysticShopTask,
    'dismantle': DnfDismantleTask,
    'dungeon': DnfDungeonFarmTask,
    'switch': DnfSwitchCharacterTask,
    'batch': DnfBatchDailyTask,
}

# GUI 开着的时候也能单独跑一个任务做验证（否则会撞单实例互斥）
config['check_mutex'] = False


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in TASKS:
        print(f'用法: python tests/run_task.py <{"|".join(TASKS)}>')
        return 1
    task = TASKS[sys.argv[1]]
    result = run_task(config, task=task)
    print(f'\n===== {task.__name__} 结果: {result} =====')
    return 0 if result else 2


if __name__ == '__main__':
    sys.exit(main())

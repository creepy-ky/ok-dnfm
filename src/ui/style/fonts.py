"""MiSans 字体：ok-bd2 的界面就画在这个字体上。

字体随仓库放在 ``assets/fonts``（小米免费商用字体，许可证见同目录 LICENSE.txt），
启动时注册给 Qt；找不到就退回系统里最接近的中文无衬线字体，界面不会变成方块。
"""

import os
from pathlib import Path

#: QSS 里用的字体族列表（先 MiSans，再退回系统字体）
FONT_FAMILY = '"MiSans", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "PingFang SC", sans-serif'
MONO_FONT_FAMILY = '"Cascadia Mono", "JetBrains Mono", "Consolas", monospace'

#: QFont.setFamilies 用的候选列表，顺序同 FONT_FAMILY
FAMILIES = ('MiSans', 'Microsoft YaHei UI', 'Microsoft YaHei', 'Segoe UI', 'PingFang SC')

FONT_FILES = ('MiSans-Regular.otf', 'MiSans-Bold.otf')

_loaded = False
_available = False


def app_root() -> Path:
    """项目根目录（``src/ui/style/fonts.py`` 往上四层）。"""

    return Path(__file__).resolve().parents[3]


def fonts_dir() -> Path:
    return app_root() / 'assets' / 'fonts'


def available() -> bool:
    """MiSans 是否真的注册成功（决定是否在日志里提示回退）。"""

    return _available


def register() -> bool:
    """把 MiSans 注册进 Qt；重复调用只会执行一次。"""

    global _loaded, _available
    if _loaded:
        return _available
    _loaded = True

    from PySide6.QtGui import QFontDatabase

    registered = []
    for name in FONT_FILES:
        path = fonts_dir() / name
        if not path.is_file():
            continue
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id >= 0:
            registered.extend(QFontDatabase.applicationFontFamilies(font_id))
    _available = 'MiSans' in registered
    if not _available:
        _log_missing()
    return _available


def _log_missing() -> None:
    try:
        from ok import Logger

        Logger.get_logger(__name__).warning(f'MiSans 字体未加载，退回系统字体：{fonts_dir()}')
    except Exception:  # 日志系统还没起来时，界面照样能跑
        pass

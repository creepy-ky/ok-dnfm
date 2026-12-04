"""把 ok-bd2 的设计系统装进 ok-script 的 Qt 界面。

时机有讲究，分两步：

1. :func:`install` 在 ``src/config.py`` 导入时调用，此时还没有 ``QApplication``，
   所以它只替换 ``ok.ui.qt.util.app.init_app_config``，把真正的安装动作挂在它后面。
2. :func:`apply` 在 ``init_app_config()`` 建完 ``QApplication`` 之后立刻执行：
   换令牌、注册 MiSans、固定主色、接管样式表。这些都必须早于 ``MainWindow``
   第一次 ``theme.install()``，否则会先闪一帧默认配色再刷新。
"""

import importlib
import logging

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from src.ui.style import fonts, qss, tokens

logger = logging.getLogger(__name__)

_hooked = False
_applied = False


def install() -> None:
    """让 ok-script 在建完 QApplication 后自动套用 ok-bd2 外观。"""

    global _hooked
    if _hooked:
        return
    _hooked = True
    module = importlib.import_module('ok.ui.qt.util.app')
    if getattr(module, '_style_hooked', False):
        return
    original = module.init_app_config

    def init_app_config(*args, **kwargs):
        app, locale = original(*args, **kwargs)
        apply()
        return app, locale

    module.init_app_config = init_app_config
    module._style_hooked = True


def apply() -> None:
    """就地改造 ok-script 的设计系统，可重复调用。"""

    global _applied
    if _applied:
        return
    _applied = True

    tokens.apply()
    fonts.register()
    manager = tokens.theme_module().theme
    _pin_accent(manager)
    qss.install()
    app = QApplication.instance()
    if app is not None:
        # 没有套用样式表的窗口（菜单、提示框）也退回同一套字体。
        app.setFont(QFont(fonts.FONT_FAMILY))
    manager.set_accent(tokens.ACCENT)
    logger.info('界面风格已安装：主色 %s，字体 %s', tokens.ACCENT, fonts.FONT_FAMILY)


def _pin_accent(manager) -> None:
    """主色固定为 ok-bd2 的蓝，不再跟随 Windows 系统强调色。"""

    original = manager.set_accent

    def set_accent(_color=None) -> None:
        original(tokens.ACCENT)

    manager.set_accent = set_accent

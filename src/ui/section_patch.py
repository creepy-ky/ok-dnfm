"""让「自定义页」也能挂到「开发」分组。

ok-script 的 ``MainWindow`` 把 ``custom_tabs`` 里的页面一律放进「游戏」分组，
这里包一层 ``add_page``：页面自己声明了 ``section`` 就用它的，没声明照旧。
"""

PATCH_FLAG = '_dnf_section_patch'


def install():
    """幂等的补丁安装；``ok`` 的界面依赖没装好时静默跳过。"""

    try:
        from ok.ui.qt.MainWindow import MainWindow
    except Exception:  # pragma: no cover - 无界面环境
        return

    if getattr(MainWindow, PATCH_FLAG, False):
        return

    original = MainWindow.add_page

    def add_page(self, widget, icon=None, text=None, section=None, bottom=False):
        preferred = getattr(widget, 'section', None)
        if preferred:
            section = preferred
        return original(self, widget, icon, text, section, bottom)

    MainWindow.add_page = add_page
    setattr(MainWindow, PATCH_FLAG, True)

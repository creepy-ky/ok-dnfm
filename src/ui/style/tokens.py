"""ok-bd2 界面配色的令牌表。

数值直接取自 ok-bd2 网页端样式表 ``:root`` 里的 CSS 变量（同一套设计系统），
这里把它们覆盖到 ok-script 自带的主题管理器上，见 :func:`apply`。
"""

import importlib

#: ok-bd2 的主色（Windows/Edge 蓝），界面里的主按钮、选中态、进度条都用它
ACCENT = '#0F6CBD'

LIGHT = {
    'window': '#F7F7F8',
    'sidebar': '#EFEFF1',
    'surface': '#FFFFFF',
    'surface_alt': '#FAFAFB',
    'control': '#FFFFFF',
    'control_hover': '#F1F1F3',
    'control_pressed': '#E9E9EC',
    'border': '#E3E3E7',
    'border_strong': '#D4D4D8',
    'separator': '#E9E9EC',
    'text': '#18181B',
    'text_secondary': '#52525B',
    'text_tertiary': '#6B6B74',
    'text_disabled': '#A1A1AA',
    'switch_off': '#8E8E96',
    'success': '#18752F',
    'warning': '#8A5C00',
    'danger': '#B42318',
    'info': '#0B6E7F',
}

DARK = {
    'window': '#121218',
    'sidebar': '#101015',
    'surface': '#17171E',
    'surface_alt': '#1B1B23',
    'control': '#22222B',
    'control_hover': '#2A2A35',
    'control_pressed': '#1D1D25',
    'border': '#262630',
    'border_strong': '#33333F',
    'separator': '#22222B',
    'text': '#EDEDF2',
    'text_secondary': '#A6A6B3',
    'text_tertiary': '#9494A1',
    'text_disabled': '#6E6E7A',
    'switch_off': '#4A4A57',
    'success': '#4ADE80',
    'warning': '#F5B83D',
    'danger': '#F87171',
    'info': '#58B7C7',
}


def theme_module():
    """ok-script 的主题模块（注意 ``ok.ui.qt.kit.theme`` 这个名字在包里被单例遮住了）。"""

    return importlib.import_module('ok.ui.qt.kit.theme')


def apply() -> None:
    """就地覆盖光/暗两套令牌，让所有 ``theme.color(...)`` 取到 ok-bd2 的颜色。"""

    module = theme_module()
    module.LIGHT_TOKENS.update(LIGHT)
    module.DARK_TOKENS.update(DARK)

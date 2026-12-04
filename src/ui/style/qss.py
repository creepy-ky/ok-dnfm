"""ok-bd2 的排版阶梯与组件样式。

配色由 :mod:`src.ui.style.tokens` 覆盖，这里只在 ok-script 生成的样式表**之后**
追加一段覆盖规则：字号阶梯按 ok-bd2 的 ``--fs-*`` 走，另外补上它有几个而 Qt 套件
里没有的部件（信息横幅、执行顺序行、圆形序号、状态小标签…）。

Qt 的样式表对同一选择器是「后写的生效」，所以这里不需要重复整份模板，ok-script
以后新增的组件也仍然能拿到基础样式。
"""

import importlib
from string import Template

from src.ui.style import fonts, tokens

#: 追加在 ok-script 样式表之后的覆盖规则（``$name`` 由 :func:`_context` 填）
EXTRA = """
/* ---------------- ok-bd2 字号阶梯（--fs-*） ---------------- */
QLabel[role="display"] { font-size: 20px; font-weight: 700; }
QLabel[role="title"] { font-size: 15px; font-weight: 700; }
QLabel[role="subtitle"] { font-size: 15px; font-weight: 600; }
QLabel[role="strong"] { font-size: 13px; font-weight: 600; }
QLabel[role="body"] { font-size: 13px; }
QLabel[role="secondary"] { font-size: 12.5px; color: $text_secondary; }
QLabel[role="caption"] { font-size: 12px; color: $text_tertiary; }
QLabel[role="section"] { font-size: 11.5px; font-weight: 600; color: $text_tertiary; }
QLabel[role="figure"] { font-size: 30px; font-weight: 700; color: $text; }
QLabel[role="figure-sub"] { font-size: 11.5px; font-weight: 500; color: $text_tertiary; }

/* ---------------- 卡片 ---------------- */
Card { border-radius: 12px; }
Card[look="hero"] { border-radius: 14px; }
Card[look="inset"] { border-radius: 10px; }

/* ---------------- 信息横幅 ---------------- */
QFrame#infoBanner {
    background: $accent_wash;
    border: 1px solid $accent_wash_line;
    border-radius: 10px;
}
QFrame#infoBanner[tone="warning"] { background: $warning_wash; border: 1px solid $warning_wash_line; }
QFrame#infoBanner[tone="neutral"] { background: $surface_alt; border: 1px solid $border; }

/* ---------------- 列表行（ok-bd2 的执行顺序行） ---------------- */
QFrame#stepRow { background: transparent; border: 1px solid transparent; border-radius: 10px; }
QFrame#stepRow:hover { background: $control_hover; }
QFrame#stepRow[selected="true"] { background: $accent_soft; border-color: $accent_line_soft; }
QLabel#stepBadge {
    background: $control_hover;
    border-radius: 13px;
    color: $text_secondary;
    font-size: 11.5px;
    font-weight: 600;
}
QLabel#stepBadge[current="true"] { background: $accent_soft_strong; color: $accent_ink; }
QLabel#stepBadge[failed="true"] { background: $danger_soft; color: $danger; }

/* ---------------- 图标徽章、纵向分隔 ---------------- */
QLabel#iconBadge { background: $accent_soft; border-radius: 9px; }
QFrame#detailRow {
    background: transparent;
    border: none;
    border-bottom: 1px solid $line;
}
QFrame#detailRow QLabel { background: transparent; }
QFrame#divider { background: $separator; max-height: 1px; border: 0; }

/* ---------------- 状态小标签 ---------------- */
QLabel[role="chip"] { font-size: 11.5px; border-radius: 6px; padding: 1px 8px; }
QLabel[role="chip"][state="done"] { color: $success; background: $success_soft; border: 1px solid $success_line; }
QLabel[role="chip"][state="fail"] { color: $danger; background: $danger_soft; border: 1px solid $danger_line; }
QLabel[role="chip"][state="idle"] { color: $text_tertiary; background: $control_hover; border: 1px solid $border; }
QLabel[role="chip"][state="live"] { color: $accent_ink; background: $accent_soft; border: 1px solid $accent_line; }

/* ---------------- 表格：细横线代替网格 ---------------- */
QTableView { gridline-color: transparent; }
QTableView::item { border-bottom: 1px solid $separator; }
QHeaderView::section {
    background: $surface_alt;
    color: $text_tertiary;
    font-size: 11.5px;
    font-weight: 600;
    border-bottom: 1px solid $border;
}
"""


def _kit_theme():
    return tokens.theme_module()


def _context(manager) -> dict:
    theme = _kit_theme()
    rgba = theme.rgba
    accent = manager.accent()
    token = manager.tokens()
    warning = theme.QColor(token['warning'])
    danger = theme.QColor(token['danger'])
    success = theme.QColor(token['success'])
    return {
        'text': token['text'],
        'text_secondary': token['text_secondary'],
        'text_tertiary': token['text_tertiary'],
        'surface_alt': token['surface_alt'],
        'control_hover': token['control_hover'],
        'border': token['border'],
        'border_strong': token['border_strong'],
        'line': token['border'],
        'line_strong': token['border_strong'],
        'separator': token['separator'],
        'accent': accent.name(),
        'accent_ink': '#6CB6F7' if manager.is_dark() else '#0F5FA6',
        'accent_soft': rgba(accent, 0.14),
        'accent_soft_strong': rgba(accent, 0.18),
        'accent_line': rgba(accent, 0.6),
        'accent_line_soft': rgba(accent, 0.55),
        'accent_wash': rgba(accent, 0.07),
        'accent_wash_line': rgba(accent, 0.16),
        'warning_wash': rgba(warning, 0.12),
        'warning_wash_line': rgba(warning, 0.32),
        'success': success.name(),
        'success_soft': rgba(success, 0.1),
        'success_line': rgba(success, 0.3),
        'danger': danger.name(),
        'danger_soft': rgba(danger, 0.12),
        'danger_line': rgba(danger, 0.45),
    }


def build_stylesheet(manager) -> str:
    """ok-script 原样式表 + ok-bd2 的覆盖规则。"""

    base = _original(manager)
    return f'{base}\n{Template(EXTRA).substitute(_context(manager))}\n'


_original = None


def install() -> None:
    """让 ok-script 的 ``theme.stylesheet()`` 用上这里的样式表与字体。"""

    global _original
    module = importlib.import_module('ok.ui.qt.kit.qss')
    if getattr(module, '_ok_bd2_installed', False):
        return
    # 原样式表在调用时才读这两个模块级变量，先换成 MiSans，再接管整个函数。
    module.FONT_FAMILY = fonts.FONT_FAMILY
    module.MONO_FONT_FAMILY = fonts.MONO_FONT_FAMILY
    _original = module.build_stylesheet
    module.build_stylesheet = build_stylesheet
    module._ok_bd2_installed = True

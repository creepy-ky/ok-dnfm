"""MAA 版项目的 ROI（模板搜索区域）表。

坐标全部沿用 MAA 项目的 **1300x768 窗口坐标系**（顶部 40px 是 Androws 的工具栏），
这样迁移过来的任务代码可以和原 pipeline JSON 里的 ``roi`` 一一对照。
真正换算到 1360x762 游戏画面由 :meth:`src.tasks.DnfBaseTask.box_maa` 完成。

模板素材文件名里的位置也取自这里，见 ``tests/build_templates.py``。
"""

# 模板名 -> (x, y, w, h)，坐标系 1300x768
REGIONS = {
    # 城镇 / 通用
    'select_char_btn': (0, 0, 220, 220),
    'mall_entry': (850, 0, 300, 160),
    'mall_back': (0, 0, 360, 160),
    'chat_close': (400, 0, 400, 240),
    'adventure_entry': (1000, 520, 300, 240),
    'backpack_btn': (900, 600, 450, 160),
    # 商城-特别关注
    'special_follow': (0, 400, 280, 320),
    'special_follow_empty': (0, 400, 280, 320),
    'buy_btn': (900, 550, 320, 170),
    'buy_btn_disabled': (900, 550, 320, 170),
    'shop_confirm_btn': (500, 280, 640, 260),
    # 世界-每日喊话
    'chat_dialog': (400, 560, 520, 160),
    'chat_entry': (280, 560, 420, 160),
    'world_channel': (0, 40, 280, 520),
    'shout_done': (60, 540, 420, 180),
    'shout_pending': (60, 540, 420, 180),
    'input_hint': (120, 560, 780, 160),
    'input_bar': (120, 560, 780, 160),
    'send_btn': (450, 600, 280, 120),
    'keyboard_ok': (1050, 580, 280, 140),
    # 邮件
    'mailbox_entry': (0, 400, 400, 300),
    'char_mail_tab': (0, 50, 260, 420),
    'char_mail_tab_body': (0, 50, 260, 420),
    'char_mail_tab_title': (0, 50, 260, 420),
    'mail_back': (0, 0, 280, 140),
    'claim_all': (490, 530, 560, 238),
    'claim_confirm': (360, 240, 580, 360),
    # 神秘商店
    'mystic_back': (0, 0, 286, 138),
    'mystic_entry': (900, 400, 400, 300),
    'menu_mystic_shop': (1000, 300, 300, 400),
    'refresh_btn': (900, 560, 400, 180),
    'mystic_buy_btn': (900, 550, 320, 170),
    'dlg_buy': (500, 280, 640, 260),
    'done_confirm': (500, 280, 640, 260),
    'free_count_label': (900, 0, 400, 140),
    'free_count_zero': (900, 0, 400, 140),
    'free_digits_nonzero': (900, 0, 400, 140),
    'free_digits_zero': (900, 0, 400, 140),
    # 分解装备
    'dismantle_btn': (900, 500, 400, 240),
    'dismantle_action_btn': (900, 560, 400, 180),
    'dismantle_confirm_btn': (500, 280, 640, 260),
    # 选角
    'online_badge': (0, 0, 700, 700),
    'online_char_card': (0, 0, 700, 700),
    'shop_refreshable': (700, 0, 660, 500),
    'page_next': (700, 600, 300, 160),
    'page_prev': (300, 600, 300, 160),
    'start_game_btn': (400, 500, 600, 268),
}


def region(name, default=None):
    """取模板对应的 MAA ROI，没有登记就返回 default。"""
    return REGIONS.get(name, default)

"""商城-特别关注：打开商城 → 切到「特别关注」页签 → 购买可买道具。

对应 MAA 版的管线 ``Shop.SpecialFollow`` + 自定义动作 ``EnsureMallOpen`` /
``AdbSwipeLeftMenu`` / ``ShopSpecialFollowBuyOrDone`` / ``EnsureReturnToTown``。

判定规则（与 MAA 版一致）：

* 右下角「购买」按钮是**灰色** ⇒ 今天已经买过了，任务完成；
* 「购买」可点 ⇒ 点它，然后在弹窗里点「确认」；
* 弹「暂时没有可以购买的特别关注道具」也算完成。

DNF 手游的界面文字很规整，因此这里以 OCR 为主、模板为辅（模板只用于图标类锚点）。
"""

import numpy as np

from ok import Icon

from src.dnf import daily_state
from src.tasks.DnfBaseTask import DnfBaseTask

#: 城镇右上角「商城」入口所在区域 (x, y, 宽, 高)
MALL_ENTRY_ROI = (0.55, 0.0, 0.45, 0.14)
#: 商城界面左上角标题
MALL_TITLE_ROI = (0.0, 0.0, 0.28, 0.16)
#: 商城左侧页签栏
LEFT_MENU_ROI = (0.0, 0.04, 0.24, 0.96)
#: 右下角「购买」按钮
BUY_ROI = (0.62, 0.70, 0.38, 0.30)
#: 「确认」弹窗按钮的两个候选搜索区
CONFIRM_ROIS = ((0.30, 0.30, 0.45, 0.45), (0.20, 0.25, 0.60, 0.55))
#: 「暂时没有可以购买的特别关注道具」提示所在区域
EMPTY_TIP_ROI = (0.12, 0.28, 0.76, 0.42)


class DnfShopSpecialFollowTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '商城-特别关注'
        self.description = '打开商城→特别关注，购买可购买的道具（灰色购买按钮视为今日已完成）'
        self.icon = Icon.SYNC

    # ------------------------------------------------------------------ 界面判断
    def is_mall(self):
        """是否停在商城界面（左上角有返回箭头或「商城」标题，且已不在城镇）。"""
        if self.is_town():
            return False
        if self.find_tpl('mall_back', box=self.box_maa(0, 0, 360, 160, pad=0.01), threshold=0.55):
            return True
        return self.ocr_match('商城', box=self.box_rel(MALL_TITLE_ROI)) is not None

    def patch_is_gray(self, box):
        """判断一个按钮区域是不是灰色（不可点击）。"""
        frame = self.frame
        if frame is None or box is None:
            return False
        center_x, center_y = box.center()
        half = max(min(box.width, box.height) // 3, 8)
        region = frame[max(center_y - half, 0):center_y + half, max(center_x - half, 0):center_x + half]
        if region.size == 0:
            return False
        pixels = region.reshape(-1, region.shape[-1]).astype(np.int16)
        chroma = int(np.max(pixels, axis=1).mean() - np.min(pixels, axis=1).mean())
        brightness = int(pixels.mean())
        self.log_debug(f'按钮颜色 chroma={chroma} brightness={brightness}')
        return chroma < 30 and 20 < brightness < 130

    # ------------------------------------------------------------------ 进入商城
    def tap_mall_entry(self, max_tries=3):
        """点城镇右上角的「商城」入口（切换角色后城镇可能还没渲染完，允许重试）。"""
        for attempt in range(max_tries):
            self.refresh_frame()
            found = self.ocr_match('商城', box=self.box_rel(MALL_ENTRY_ROI))
            if found is not None:
                self.log_info(f'点商城入口 @{found.center()}')
                self.click_box(found, after_sleep=1.8)
                return True
            if attempt == 0:
                # 范围可能因为界面缩放而变化，退一步在整个顶部栏里找
                for roi in ((0.45, 0.0, 0.55, 0.14), (0.30, 0.0, 0.70, 0.16)):
                    found = self.ocr_match('商城', box=self.box_rel(roi))
                    if found is not None:
                        self.log_info(f'点商城入口 @{found.center()}')
                        self.click_box(found, after_sleep=1.8)
                        return True
                found = self.find_tpl('mall_entry', box=self.box_maa(800, 0, 500, 180, pad=0.02),
                                      threshold=0.55)
                if found is not None:
                    self.log_info(f'点商城图标 @{found.center()}')
                    self.click_box(found, after_sleep=1.8)
                    return True
            self.sleep(1.0)
        self.log_warning('没找到城镇的「商城」入口')
        return False

    def ensure_mall_open(self, max_tries=4):
        """确保进入商城界面。"""
        for attempt in range(max_tries):
            self.refresh_frame()
            if self.is_mall():
                return True
            if self.is_event_modal():
                self.log_info('关掉活动弹窗')
                self.executor.device_manager.shell('input -d 2 keyevent KEYCODE_ESCAPE')
                self.sleep(0.8)
                continue
            if not self.is_town():
                self.ensure_return_to_town(3)
                continue
            if not self.tap_mall_entry():
                return False
            self.sleep(0.6 + 0.5 * attempt)
        self.refresh_frame()
        ok = self.is_mall()
        if not ok:
            self.log_warning('没能进入商城界面')
        return ok

    # ------------------------------------------------------------------ 特别关注页签
    def scroll_left_menu(self):
        """把商城左侧页签栏往上推一屏，露出下面的页签。"""
        self.log_debug('上滑页签栏找「特别关注」')
        self.swipe_relative(0.08, 0.90, 0.08, 0.30, duration=0.4, settle_time=0.7)

    def open_special_follow(self, max_swipes=4):
        """在商城左侧页签里找到并点开「特别关注」。"""
        for attempt in range(max_swipes + 1):
            self.refresh_frame()
            found = self.ocr_match('特别关注', box=self.box_rel(LEFT_MENU_ROI))
            if found is not None:
                self.log_info(f'打开「特别关注」页签 @{found.center()}')
                self.click_box(found, after_sleep=1.5)
                return True
            if attempt < max_swipes:
                self.scroll_left_menu()
        self.log_warning('没找到「特别关注」页签')
        return False

    # ------------------------------------------------------------------ 购买
    def detect_buy_button(self):
        """返回 (是否灰色, Box) 或 (None, None)。"""
        self.refresh_frame()
        found = self.ocr_match('购买', box=self.box_rel(BUY_ROI))
        if found is None:
            return None, None
        return self.patch_is_gray(found), found

    def has_empty_tip(self):
        """是否弹出了「暂时没有可以购买的特别关注道具」。"""
        return self.ocr_match(['暂时没有', '没有可以购买'],
                              box=self.box_rel(EMPTY_TIP_ROI)) is not None

    def tap_confirm_if_present(self):
        """点购买弹窗里的「确认」（优先右侧，避开「取消」）。"""
        for roi in CONFIRM_ROIS:
            found = self.ocr_match('确认', box=self.box_rel(roi))
            if found is not None and found.center()[0] > self.width * 0.45:
                self.log_debug(f'OCR 命中「确认」 @{found.center()}')
                self.click_box(found, after_sleep=0.9)
                return True
        return False

    def buy_or_done(self):
        """特别关注主逻辑，返回 (成功, 原因)。"""
        gray, found = self.detect_buy_button()
        if found is None:
            return False, '找不到「购买」按钮'
        self.log_info(f'「购买」按钮 @{found.center()} 灰色={gray}')
        if gray:
            return True, '「购买」按钮为灰色（今日已购买或暂无可买）'
        if self.dry_run:
            return True, '演练模式：检测到可购买，但未点击购买'
        self.click_box(found, after_sleep=0.9)
        for _ in range(4):
            self.refresh_frame()
            if self.tap_confirm_if_present():
                return True, '已购买并确认'
            if self.has_empty_tip():
                return True, '暂无可以购买的特别关注道具'
            self.sleep(0.5)
        return False, '点了购买但没等到确认弹窗'

    # ------------------------------------------------------------------ 主流程
    def run(self):
        self.ensure_game_ready()
        self.check_stop()
        if not self.ensure_mall_open():
            daily_state.mark_skipped('shop', '未能进入商城')
            return False
        try:
            if not self.open_special_follow():
                daily_state.mark_skipped('shop', '没找到特别关注页签')
                return False
            success, reason = self.buy_or_done()
            self.log_info(f'商城-特别关注：{reason}')
            if success:
                daily_state.mark_done('shop', reason)
                self.info_set('结果', reason)
            else:
                daily_state.mark_skipped('shop', reason)
            return success
        finally:
            self.finish()

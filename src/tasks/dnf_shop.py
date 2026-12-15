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
from src.dnf.androws import display_for_input
from src.tasks.DnfBaseTask import DnfBaseTask

#: 城镇右上角「商城」入口所在区域 (x, y, 宽, 高)
MALL_ENTRY_ROI = (0.55, 0.0, 0.45, 0.14)
#: 商城界面左上角标题
MALL_TITLE_ROI = (0.0, 0.0, 0.28, 0.16)
#: 商城左侧页签栏
LEFT_MENU_ROI = (0.0, 0.04, 0.24, 0.96)
#: 左侧页签栏里常见的页签名（用来判断页签栏是否已经渲染出来）
MENU_HINTS = ('推荐', '特别关注', '道具', '装扮', '积分商城', '充值')
#: 「特别关注」页独有的文字（用来确认点开的确实是这一页；避免用「商品名称」，
#: 因为商城首页的搜索框也写着「输入商品名称」）
SPECIAL_MARKERS = (
    ('总价格', (0.05, 0.78, 0.60, 0.22)),
    ('累积积分', (0.45, 0.05, 0.55, 0.14)),
)
#: 右下角「购买」按钮
BUY_ROI = (0.62, 0.70, 0.38, 0.30)
#: 「确认」弹窗按钮的两个候选搜索区
CONFIRM_ROIS = ((0.30, 0.30, 0.45, 0.45), (0.20, 0.25, 0.60, 0.55))
#: 「暂时没有可以购买的特别关注道具」提示所在区域
EMPTY_TIP_ROI = (0.12, 0.28, 0.76, 0.42)


class DnfShopSpecialFollowTask(DnfBaseTask):

    DAILY_KIND = 'shop'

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
    def tap_mall_entry(self, max_tries=6):
        """点城镇右上角的「商城」入口。

        切换角色后城镇 UI 可能还没画完，或者中间弹出「每日签到/活动」弹窗把顶栏挡住，
        所以每一轮都做一遍「关弹窗 → 窄 ROI → 整条顶栏 → 模板」再等 0.8s 重试。
        """
        for attempt in range(max_tries):
            self.refresh_frame()
            if self.is_event_modal():
                self.log_info('关掉挡住顶栏的活动弹窗')
                self.dismiss_event_modal()
                self.sleep(0.4)
                self.refresh_frame()
            found = self.ocr_match('商城', box=self.box_rel(MALL_ENTRY_ROI))
            if found is None:
                # 范围可能因为界面缩放/分辨率变化而不准，退一步在整个顶部栏里找
                for roi in ((0.45, 0.0, 0.55, 0.14), (0.30, 0.0, 0.70, 0.16)):
                    found = self.ocr_match('商城', box=self.box_rel(roi))
                    if found is not None:
                        break
            if found is None:
                found = self.find_tpl('mall_entry', box=self.box_maa(800, 0, 500, 180, pad=0.02),
                                      threshold=0.55)
                if found is not None:
                    self.click_found(found, '商城图标', after_sleep=0.6)
                    return True
                # 再退一步：整条顶栏用低阈值找图标（顶栏渲染慢/被半透明提示挡住时 OCR 会失败）
                found = self.find_tpl('mall_entry', box=self.box_rel((0.45, 0.0, 0.55, 0.16)),
                                      threshold=0.45)
            if found is not None:
                self.click_found(found, '商城入口', after_sleep=0.6)
                return True
            self.sleep(0.8)
        self.log_warning('没找到城镇的「商城」入口')
        self.screenshot('没找到城镇的商城入口')
        return False

    def ensure_mall_open(self, max_tries=4):
        """确保进入商城界面。"""
        for attempt in range(max_tries):
            if self.is_mall():
                return True
            if self.is_event_modal():
                self.log_info('关掉活动弹窗')
                self.executor.device_manager.shell(
                    f'input -d {display_for_input()} keyevent KEYCODE_ESCAPE')
                self.sleep(0.6)
                continue
            if not self.is_town():
                self.ensure_return_to_town(3)
                continue
            if not self.tap_mall_entry():
                if attempt + 1 < max_tries:
                    # 顶栏一直读不到：回城镇（顺手关掉残留面板）等界面重新渲染再试
                    self.log_info('商城入口没找到，回城镇等界面重新渲染后重试')
                    self.ensure_return_to_town(2)
                    self.wait_town_ready(timeout=6)
                    continue
                return False
            # 点完就轮询，命中立刻返回，不做固定 sleep
            if self.wait_for(self.is_mall, timeout=4.0, interval=0.25):
                # 商城面板出现后页签栏还可能没画出来，等它渲染好再往下走
                self.wait_for(self.left_menu_ready, timeout=3.0, interval=0.3)
                return True
        self.next_frame()
        ok = self.is_mall()
        if not ok:
            self.log_warning('没能进入商城界面')
        return ok

    # ------------------------------------------------------------------ 特别关注页签
    def scroll_left_menu(self):
        """把商城左侧页签栏往上推一屏，露出下面的页签。"""
        self.log_debug('上滑页签栏找「特别关注」')
        self.swipe_relative(0.08, 0.90, 0.08, 0.30, duration=0.4, settle_time=0.7)

    def left_menu_ready(self):
        """左侧页签栏是否已经画出来（刚进商城时可能只有背景）。"""
        boxes = self.ocr_roi(LEFT_MENU_ROI, log=False)
        texts = [(box.name or '') for box in boxes]
        return any(hint in text for hint in MENU_HINTS for text in texts)

    def is_special_follow(self):
        """当前是不是「特别关注」页（表头/底部结算条是它独有的）。"""
        for text, roi in SPECIAL_MARKERS:
            if self.ocr_match(text, box=self.box_rel(roi)) is not None:
                return True
        return False

    def back_to_mall_home(self):
        """从误打开的页面（充值/其它页签）退回商城首页；退到城镇就重新进商城。"""
        self.log_info('返回商城首页')
        self.click_relative(*self.PANEL_BACK_XY, after_sleep=0.9)
        if self.wait_for(self.is_town, timeout=1.5, interval=0.25):
            # 一步退到城镇了（当前页没有二级页），重新进商城
            return self.ensure_mall_open()
        return self.wait_for(self.is_mall, timeout=2.0, interval=0.25)

    def open_special_follow(self, max_swipes=4):
        """在商城左侧页签里找到并点开「特别关注」。

        页签栏可滚动且有回弹动画，坐标必须「连续两帧一致」才点；点完还要确认真的
        进了特别关注页，否则退回商城首页重试（实测曾点到「充值」）。
        """
        for attempt in range(max_swipes + 1):
            found = self.stable_match('特别关注', LEFT_MENU_ROI)
            if found is not None:
                self.click_found(found, '特别关注', after_sleep=1.0)
                if self.wait_for(self.is_special_follow, timeout=2.5, interval=0.25):
                    return True
                self.log_warning('点开后不是「特别关注」页，退回商城首页重试')
                self.back_to_mall_home()
                continue
            if attempt < max_swipes:
                # 页签栏还没画出来时别滑，先等它渲染（滑了会把列表推走，反而更找不到）
                if not self.left_menu_ready():
                    self.log_debug('商城页签栏还没渲染出来，稍等再找')
                    self.sleep(0.8)
                    continue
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
                self.click_found(found, '确认购买', after_sleep=0.9)
                return True
        return False

    def buy_or_done(self):
        """特别关注主逻辑，返回 (成功, 原因)。"""
        if not self.is_special_follow():
            # 万一停在别的页签（如「充值」），绝不在这里点「购买」
            return False, '当前不在「特别关注」页，没有点击任何购买按钮'
        gray, found = self.detect_buy_button()
        if found is None:
            return False, '找不到「购买」按钮'
        if gray:
            return True, '「购买」按钮为灰色（今日已购买或暂无可买）'
        if self.dry_run:
            self.log_info(f'「购买」按钮可点 @{found.center()}，演练模式不点')
            return True, '演练模式：检测到可购买，但未点击购买'
        self.click_found(found, '购买', after_sleep=0.9)
        if self.wait_for(self.tap_confirm_if_present, timeout=3.0, interval=0.3):
            return True, '已购买并确认'
        if self.has_empty_tip():
            return True, '暂无可以购买的特别关注道具'
        return False, '点了购买但没等到确认弹窗'

    # ------------------------------------------------------------------ 主流程
    def run(self):
        self.ensure_game_ready()
        self.check_stop()
        # 顶栏还没画出来时直接找「商城」必然失败，先等城镇渲染完整（最多 8s，正常 1s 内返回）
        if not self.is_town():
            self.ensure_return_to_town(3)
        if not self.is_town():
            daily_state.mark_skipped('shop', '不在城镇界面')
            return False
        self.wait_town_ready(timeout=8)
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

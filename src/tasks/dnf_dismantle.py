"""分解-装备分解：城镇→背包→分解→确认（两层）→获得道具→回城。

对应 MAA 版的 ``Dismantle.Gear`` 管线 + 自定义动作 ``DismantleGear``：

1. 城镇右下角点「背包」；
2. 背包界面右下角点「分解」，进入分解页（游戏自己按筛选条件勾好要分解的装备）；
3. 点分解页右下角橙色的「分解」按钮；
4. 依次点掉「确定要分解 / 含高价值的道具」两层确认弹窗；
5. 「获得道具」弹窗点确认，然后回城镇。

注意：这是**破坏性**操作，演练模式（``dry run``）只走到第 3 步之前就停下。
"""

from ok import Icon

from src.dnf import daily_state
from src.tasks.DnfBaseTask import DnfBaseTask

#: 城镇右下角「背包」
BACKPACK_ROI = (0.88, 0.86, 0.12, 0.14)
#: 背包界面右下角的「分解」入口
DISMANTLE_ENTRY_ROI = (0.72, 0.84, 0.28, 0.16)
#: 分解页右下角橙色的「分解」按钮
DISMANTLE_ACTION_ROI = (0.72, 0.84, 0.28, 0.16)
#: 确认弹窗的「确认」按钮（右半边，避开「取消」）
CONFIRM_ROIS = ((0.30, 0.30, 0.45, 0.45), (0.20, 0.25, 0.60, 0.55))
#: 「获得道具」弹窗的确认
REWARD_CONFIRM_ROIS = ((0.30, 0.55, 0.45, 0.35), (0.20, 0.45, 0.60, 0.50))

#: 「获得道具」弹窗的识别文字
REWARD_TEXTS = ('获得道具', '获得了', '分解成功')
#: 第一层确认弹窗里会出现的关键词
CONFIRM_HINTS = ('确定要分解', '高价值', '出售/分解', '分解')


class DnfDismantleTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '分解-装备分解'
        self.description = '城镇→背包→分解→两层确认→获得道具→回城（演练模式下不会真的分解）'
        self.icon = Icon.GAME

    # ------------------------------------------------------------------ 界面判断
    def is_backpack(self):
        """背包界面：能同时看到「背包」和「分解」字样。"""
        backpack = self.ocr_match('背包', box=self.box_rel((0.0, 0.0, 0.35, 0.20)))
        if backpack is None:
            return False
        return self.ocr_match('分解', box=self.box_rel(DISMANTLE_ENTRY_ROI)) is not None

    def is_dismantle_panel(self):
        """分解页：顶部标题是「分解」，且底部有橙色「分解」按钮。"""
        title = self.ocr_match('分解', box=self.box_rel((0.30, 0.0, 0.42, 0.14)))
        if title is None:
            return False
        return self.find_tpl('dismantle_action_btn', box=self.box_rel(DISMANTLE_ACTION_ROI),
                             threshold=0.48) is not None or \
            self.ocr_match('分解', box=self.box_rel(DISMANTLE_ACTION_ROI)) is not None

    def reward_dialog_visible(self):
        return self.ocr_match(list(REWARD_TEXTS), box=self.box_rel((0.20, 0.20, 0.60, 0.60))) is not None

    # ------------------------------------------------------------------ 导航
    def open_backpack(self, max_tries=4):
        for attempt in range(max_tries):
            self.refresh_frame()
            if self.is_backpack():
                return True
            if not self.is_town():
                self.ensure_return_to_town(3)
                continue
            found = self.find_tpl('backpack_btn', box=self.box_maa(900, 600, 450, 160, pad=0.02),
                                  threshold=0.80)
            if found is None:
                found = self.ocr_match('背包', box=self.box_rel(BACKPACK_ROI))
            if found is None:
                found = self.ocr_match('背包', box=self.box_rel((0.86, 0.84, 0.14, 0.16)))
            if found is None:
                # 城镇按钮还没渲染出来（刚切角色/刚回城）时先等一等再重试，别一次就放弃
                self.log_warning(f'没找到「背包」入口（第 {attempt + 1}/{max_tries} 次），等界面就绪后重试')
                self.wait_town_ready(timeout=6)
                continue
            self.log_info(f'打开背包 @{found.center()}')
            self.click_box(found, after_sleep=1.4)
            for _ in range(6):
                self.sleep(0.5)
                self.refresh_frame()
                if self.is_backpack():
                    return True
        self.log_warning('没能打开背包')
        self.screenshot('没能打开背包', frame=self.frame)
        return False

    def open_dismantle_panel(self):
        """背包 → 分解页。"""
        found = self.find_tpl('dismantle_btn', box=self.box_rel(DISMANTLE_ENTRY_ROI), threshold=0.48)
        if found is None:
            boxes = self.ocr_roi(DISMANTLE_ENTRY_ROI, match='分解')
            found = boxes[0] if boxes else None
        if found is None:
            self.log_warning('背包里没找到「分解」入口')
            return False
        self.log_info(f'进入分解页 @{found.center()}')
        self.click_box(found, after_sleep=1.4)
        for _ in range(6):
            self.sleep(0.4)
            self.refresh_frame()
            if self.is_dismantle_panel():
                return True
        self.log_warning('没能进入分解页')
        return False

    # ------------------------------------------------------------------ 分解
    def tap_dismantle(self):
        """点分解页的橙色「分解」按钮（真正会分解装备）。"""
        found = self.find_tpl('dismantle_action_btn', box=self.box_rel(DISMANTLE_ACTION_ROI),
                              threshold=0.48)
        if found is None:
            boxes = self.ocr_roi(DISMANTLE_ACTION_ROI, match='分解')
            found = boxes[-1] if boxes else None
        if found is None:
            self.log_warning('没找到分解页的「分解」按钮')
            return False
        if self.dry_run:
            self.log_info(f'演练模式：已定位「分解」按钮 @{found.center()}，跳过真正的分解')
            return False
        self.log_info(f'点「分解」 @{found.center()}')
        self.click_box(found, after_sleep=1.4)
        return True

    def tap_text_confirm(self, rois=None, hint=None):
        """在给定区域里找「确认」并点（只点右半边，避开「取消」）。"""
        for roi in (rois or CONFIRM_ROIS):
            found = self.ocr_match('确认', box=self.box_rel(roi))
            if found is not None and found.center()[0] > self.width * 0.45:
                self.log_info(f'点「确认」{hint or ""} @{found.center()}')
                self.click_box(found, after_sleep=1.0)
                return True
        return False

    def confirm_layers(self, max_tries=6):
        """点掉两层确认，最后点掉「获得道具」。"""
        for attempt in range(max_tries):
            self.refresh_frame()
            if self.reward_dialog_visible():
                if self.tap_text_confirm(REWARD_CONFIRM_ROIS, hint='（获得道具）'):
                    self.log_info('分解成功，已确认获得道具')
                    return True
                return False
            hint = None
            for text in CONFIRM_HINTS:
                if self.ocr_match(text, box=self.box_rel((0.20, 0.15, 0.60, 0.70))) is not None:
                    hint = text
                    break
            if not self.tap_text_confirm(hint=hint):
                if attempt == 0:
                    self.log_debug('没有出现确认弹窗（可能没有可分解的装备）')
                return True
            self.sleep(0.6)
        return self.reward_dialog_visible() is False

    def close_backpack(self, max_tries=4):
        for _ in range(max_tries):
            self.refresh_frame()
            if self.is_town():
                return True
            self.back(after_sleep=0.9)
        return self.ensure_return_to_town(3)

    # ------------------------------------------------------------------ 主流程
    def run(self):
        self.ensure_game_ready()
        self.check_stop()
        if not self.open_backpack():
            daily_state.mark_skipped('dismantle', '没能打开背包')
            return False
        try:
            if not self.open_dismantle_panel():
                daily_state.mark_skipped('dismantle', '没能进入分解页')
                return False
            if not self.tap_dismantle():
                reason = '演练模式：只验证到分解页，未执行分解'
                self.log_info(reason)
                self.info_set('结果', reason)
                if self.dry_run:
                    return True
                daily_state.mark_skipped('dismantle', '没能点击分解')
                return False
            ok = self.confirm_layers()
            reason = '分解完成' if ok else '分解未完成'
            if ok:
                daily_state.mark_done('dismantle', reason)
            else:
                daily_state.mark_skipped('dismantle', reason)
            self.log_info(f'分解-装备分解：{reason}')
            self.info_set('结果', reason)
            return ok
        finally:
            self.close_backpack()
            self.finish()

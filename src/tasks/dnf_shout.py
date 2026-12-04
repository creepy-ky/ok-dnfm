"""世界-每日喊话：在世界频道发一条喊话，用完每日喇叭就结束。

对应 MAA 版的 ``Chat.WorldDailyShout`` 管线：

1. 城镇点聊天条 / 麦克风打开聊天面板；
2. 点左侧「世界」页签；
3. 左下角有喇叭图标 + 剩余次数：次数为 0（``shout_done`` 模板）说明今天已喊过；
4. 还有次数就点输入框、输入 ``1``、点「发送」，然后关掉聊天面板回城。
"""

import time

import numpy as np
from ok import Icon

from src.dnf import daily_state
from src.tasks.DnfBaseTask import DnfBaseTask

#: 聊天面板左侧页签列（综合/世界/普通/招募/私信/系统/公会/战斗/阵营）
CHAT_TAB_ROI = (0.0, 0.0, 0.10, 0.88)
#: 「世界」页签（左列第二行）
WORLD_TAB_ROI = (0.0, 0.08, 0.09, 0.10)
#: 左下角喇叭图标 + 剩余次数
MEGAPHONE_ROI = (0.0, 0.86, 0.17, 0.14)
#: 输入框 / 发送按钮 / 关闭按钮
INPUT_ROI = (0.10, 0.88, 0.32, 0.11)
#: 输入框里「文字」的那一小块（空白时是占位文字「请输入消息」）
INPUT_CONTENT_ROI = (0.135, 0.912, 0.13, 0.065)
SEND_ROI = (0.43, 0.87, 0.11, 0.12)
#: 更宽的「发送」搜索范围（面板宽度不同时用）
WIDE_SEND_ROI = (0.34, 0.85, 0.30, 0.15)
#: 输入法右下角「确定」的位置（1920x1080 实测 ≈(1855,1026)）
#: 它只负责把输入法收起，**不是**发送按钮，点偏了会把白色候选条留在原地
IME_CONFIRM_POINT = (0.966, 0.950)
#: 发送结果提示条的大致范围
TOAST_ROI = (0.10, 0.15, 0.80, 0.45)
CLOSE_ROI = (0.50, 0.04, 0.14, 0.13)
#: 城镇里聊天条的点击位置（相对比例）
CHAT_ENTRY_POINTS = ((0.515, 0.866), (0.44, 0.885), (0.62, 0.90), (0.35, 0.93))

#: 输入框空/非空判定用的像素平均绝对差阈值
INPUT_DIFF_THRESHOLD = 6.0

#: 喊话内容（MAA 版固定发 1）
SHOUT_TEXT = '1'


class DnfWorldDailyShoutTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '世界-每日喊话'
        self.description = '在世界频道喊话（喇叭次数用完即完成），完成后自动关掉聊天回城'
        self.icon = Icon.RINGER

    # ------------------------------------------------------------------ 聊天面板
    def is_chat_open(self):
        """左侧页签列出现「综合 / 世界 / 招募」说明聊天面板已打开。"""
        for text in ('综合', '招募', '私信'):
            if self.ocr_match(text, box=self.box_rel(CHAT_TAB_ROI)) is not None:
                return True
        return False

    def open_chat(self, max_tries=4):
        """打开聊天面板（模板 → 固定点依次尝试，每次都用 OCR 校验）。"""
        for _ in range(max_tries):
            self.refresh_frame()
            if self.is_chat_open():
                return True
            for name, roi, threshold in (('chat_entry', (280, 560, 420, 160), 0.60),
                                         ('chat_dialog', (400, 560, 520, 160), 0.60)):
                found = self.find_tpl(name, box=self.box_maa(*roi, pad=0.03), threshold=threshold)
                if found is None:
                    continue
                self.click_found(found, '聊天条', after_sleep=1.0)
                if self.wait_chat_open(2.0):
                    return True
                break
            for rel_x, rel_y in CHAT_ENTRY_POINTS:
                self.click_relative(rel_x, rel_y, after_sleep=1.0, name='聊天区')
                if self.wait_chat_open(2.5):
                    return True
                self.refresh_frame()
                if not self.is_town():
                    # 点歪打开了别的面板（邮箱 / 角色信息 / 语音菜单），退回城镇再试
                    self.log_info('点歪打开了别的面板，退回城镇重试')
                    self.ensure_return_to_town(3)
                    break
        self.log_warning('没能打开聊天面板')
        return False

    def wait_chat_open(self, timeout=3.0):
        """在 timeout 内轮询聊天面板是否已经打开。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.refresh_frame()
            if self.is_chat_open():
                return True
            self.sleep(0.3)
        return False

    def select_world_tab(self):
        """点「世界」页签。"""
        found = self.ocr_match('世界', box=self.box_rel(WORLD_TAB_ROI))
        if found is None:
            found = self.ocr_match('世界', box=self.box_rel(CHAT_TAB_ROI))
        if found is None:
            self.log_warning('没找到「世界」页签')
            return False
        self.click_found(found, '世界频道', after_sleep=0.9)
        return True

    # ------------------------------------------------------------------ 喇叭次数
    def shout_remaining_kind(self):
        """返回 ``'pending'``（还有次数）/ ``'done'``（已用完）/ ``None``（没识别到）。"""
        box = self.box_rel(MEGAPHONE_ROI)
        if self.find_tpl('shout_pending', box=box, threshold=0.60) is not None:
            return 'pending'
        if self.find_tpl('shout_done', box=box, threshold=0.60) is not None:
            return 'done'
        return None

    # ------------------------------------------------------------------ 发送
    def chat_input_box(self):
        """聊天面板底部的输入框（找不到就用固定比例）。"""
        for hints in ('请输入消息', ['请输入', '消息'], ['请输入', '输入消息']):
            box = self.ocr_match(hints, box=self.box_rel(INPUT_ROI))
            if box is not None:
                return box
        return self.box_rel(INPUT_ROI)

    def input_region(self):
        """截取输入框里「文字」的那一小块，用于像素比对。

        单个「1」太窄，OCR 认不出来（实测输入框里只有「1」时 OCR 结果恒为空），
        所以「输入框里有没有字」只能靠和空白占位态比像素。
        """
        frame = self.frame
        if frame is None:
            return None
        box = self.box_rel(INPUT_CONTENT_ROI)
        region = frame[box.y:box.y + box.height, box.x:box.x + box.width]
        return region if region is not None and region.size else None

    @staticmethod
    def region_changed(before, after, threshold=INPUT_DIFF_THRESHOLD):
        """两块区域的平均绝对差是否超过阈值（形状不一致视为变化）。"""
        if before is None or after is None or before.shape != after.shape:
            return True
        diff = np.abs(before.astype(np.int16) - after.astype(np.int16))
        return float(diff.mean()) > threshold

    def chat_input_has_text(self, blank=None):
        """输入框里是否已经有内容（占位文字「请输入消息」不算）。

        先看占位文字在不在：它出现就说明输入框是空的——这比「OCR 认输入框里的字」可靠得多，
        单独一个「1」太窄，OCR 根本读不出来（这正是以前误判「输入框是空的」的原因）。
        占位文字不在时，再用 ``blank``（输入前的占位态像素）比对一次。
        """
        if self.ocr_match(['请输入消息', '请输入'], box=self.box_rel(INPUT_ROI)) is not None:
            return False
        if blank is None:
            return True
        return self.region_changed(blank, self.input_region())

    def find_send_button(self):
        """找游戏自带的「发送」按钮：OCR → 模板。

        以前这里有个写死的兜底坐标（相对 0.480/0.925），输入法弹出时正好点在那条白色
        候选条上，既没发出消息也没收起输入法。现在找不到就不点。
        """
        for roi in (SEND_ROI, WIDE_SEND_ROI):
            box = self.ocr_match('发送', box=self.box_rel(roi))
            if box is not None:
                return box
        return self.find_tpl('send_btn', box=self.box_maa(450, 600, 280, 120, pad=0.05),
                             threshold=0.50)

    def wait_send_button(self, timeout=4.0):
        """等「发送」按钮重新露出来（收起输入法有动画），返回按钮框，超时返回 None。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.refresh_frame()
            box = self.find_send_button()
            if box is not None:
                return box
            self.sleep(0.3)
        return None

    def clear_chat_input(self):
        """清空输入框里的草稿（重试时别把「1」叠成「11」）。"""
        for _ in range(4):
            self.press_key('KEYCODE_DEL')
        self.sleep(0.3)

    def type_shout_text(self, blank=None):
        """点输入框 → 清掉旧草稿 → 输入内容 → 回车收起输入法，返回输入框里是否真的有字。"""
        box = self.chat_input_box()
        self.click_found(box, '聊天输入框', after_sleep=0.8)
        # 重试时先把上一次留下的「1」删掉，否则会叠成「11」
        self.clear_chat_input()
        self.input_text(SHOUT_TEXT)
        self.sleep(0.5)
        self.refresh_frame()
        self.press_enter()
        self.sleep(0.8)
        self.refresh_frame()
        if self.chat_input_has_text(blank):
            return True
        # 回车没把输入法收起来：点输入法右下角的「确定」让它收起，再校验一次
        self.log_info('输入法还挡着，点输入法的「确定」收起')
        self.click_relative(*IME_CONFIRM_POINT, after_sleep=0.8)
        self.refresh_frame()
        return self.chat_input_has_text(blank)

    def send_shout(self):
        """在输入框里发一条喊话。

        点输入框会弹出**安卓输入法**，屏幕底部整条（包括游戏自带的「发送」按钮）都被
        白色候选条盖住；所以输入完先用 ``KEYCODE_ENTER`` 让输入法收起，再**等 OCR 真的
        找到「发送」**才去点它，点完用「提示条 / 喇叭归零 / 输入框变回占位文字」确认。
        """
        if self.dry_run:
            self.log_info('演练模式：已定位输入框，跳过发送喊话')
            return False
        blank = self.input_region()
        for attempt in range(1, 4):
            self.check_stop()
            self.refresh_frame()
            if not self.is_chat_open():
                self.log_info('聊天面板不见了，重新打开')
                if not self.open_chat():
                    return False
            if not self.type_shout_text(blank):
                self.log_warning(f'第 {attempt} 次：输入框里没有内容，重试')
                continue
            send = self.wait_send_button()
            if send is None:
                self.log_warning(f'第 {attempt} 次：没等到「发送」按钮，重试')
                continue
            self.click_found(send, '发送', after_sleep=1.5)
            if self.wait_shout_sent(blank):
                return True
            self.log_warning(f'第 {attempt} 次：点了发送但没确认到结果，重试')
        self.log_warning('重试 3 次仍没能发出喊话')
        return False

    def wait_shout_sent(self, blank=None, max_tries=6):
        """确认喊话真的发出去了。

        判据：「使用了喇叭」类提示条 / 喇叭次数归零 / 输入框变回占位文字（像素基线比对）。
        以前拿「OCR 读不到输入框内容」当成功，可 OCR 本来就认不出一个「1」，于是根本没
        发出去也会被判成功。
        """
        for _ in range(max_tries):
            self.refresh_frame()
            toast = self.ocr_match(['使用了喇叭', '使用了世界喇叭'], box=self.box_rel(TOAST_ROI))
            if toast is not None:
                self.log_info('提示：使用了喇叭')
                return True
            toast = self.ocr_match(['免费次数', '次数已用完', '喇叭不足'], box=self.box_rel(TOAST_ROI))
            if toast is not None:
                self.log_info(f'提示：{toast.name}')
                return True
            if self.shout_remaining_kind() == 'done':
                self.log_info('喇叭次数已归零')
                return True
            if blank is not None and not self.chat_input_has_text(blank):
                self.log_info('输入框已清空，喊话已发出')
                return True
            self.sleep(0.5)
        self.log_warning('点了发送，但没等到发送成功的提示')
        return False

    def close_chat(self, max_tries=4):
        """关掉聊天面板并回到城镇。"""
        for _ in range(max_tries):
            self.refresh_frame()
            if self.is_town():
                return True
            close = self.find_tpl('chat_close', box=self.box_maa(400, 0, 400, 240, pad=0.03),
                                  threshold=0.55)
            if close is None:
                close = self.ocr_match('×', box=self.box_rel(CLOSE_ROI))
            if close is not None:
                self.click_found(close, '关闭聊天', after_sleep=0.8)
            else:
                self.back(after_sleep=0.8)
        self.refresh_frame()
        if self.is_town():
            return True
        return self.ensure_return_to_town(3)

    # ------------------------------------------------------------------ 主流程
    def run(self):
        self.ensure_game_ready()
        self.check_stop()
        if not self.is_town():
            self.ensure_return_to_town(3)
        if not self.open_chat():
            daily_state.mark_skipped('shout', '没能打开聊天面板')
            return False
        try:
            if not self.select_world_tab():
                daily_state.mark_skipped('shout', '没能切到世界频道')
                return False
            kind = self.shout_remaining_kind()
            self.log_info(f'喇叭状态：{kind}')
            if kind == 'done':
                reason = '喇叭次数已用完，今日喊话已完成'
                daily_state.mark_done('shout', reason)
                self.info_set('结果', reason)
                return True
            if not self.send_shout():
                self.log_warning('喊话没有发出')
                daily_state.mark_skipped('shout', '喊话没有发出')
                return False
            reason = '已发送喊话'
            daily_state.mark_done('shout', reason)
            self.info_set('结果', reason)
            return True
        finally:
            self.close_chat()
            self.finish()

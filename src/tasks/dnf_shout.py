"""世界-每日喊话：在世界频道发一条喊话，用完每日喇叭就结束。

对应 MAA 版的 ``Chat.WorldDailyShout`` 管线：

1. 城镇点聊天条 / 麦克风打开聊天面板；
2. 点左侧「世界」页签；
3. 左下角有喇叭图标 + 剩余次数：次数为 0（``shout_done`` 模板）说明今天已喊过；
4. 还有次数就点输入框、输入 ``1``、点「发送」，然后关掉聊天面板回城。
"""

import time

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
SEND_ROI = (0.43, 0.87, 0.11, 0.12)
#: 更宽的「发送」搜索范围（面板宽度不同时用）
WIDE_SEND_ROI = (0.34, 0.85, 0.30, 0.15)
#: 「发送」按钮的兜底位置（1360x762 下 ≈(661, 714)）
SEND_FALLBACK_ROI = (0.480, 0.925, 0.012, 0.014)
#: 输入法右下角「确定」的位置（相对比例）
IME_CONFIRM_POINT = (0.972, 0.918)
#: 发送结果提示条的大致范围
TOAST_ROI = (0.10, 0.15, 0.80, 0.45)
CLOSE_ROI = (0.50, 0.04, 0.14, 0.13)
#: 城镇里聊天条的点击位置（相对比例）
CHAT_ENTRY_POINTS = ((0.515, 0.866), (0.44, 0.885), (0.62, 0.90), (0.35, 0.93))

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
                self.log_info(f'点聊天条 @{found.center()}')
                self.click_box(found, after_sleep=1.0)
                if self.wait_chat_open(2.0):
                    return True
                break
            for rel_x, rel_y in CHAT_ENTRY_POINTS:
                self.log_info(f'点聊天区 @({int(rel_x * self.width)},{int(rel_y * self.height)})')
                self.click_relative(rel_x, rel_y, after_sleep=1.0)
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
        self.log_info(f'切到「世界」频道 @{found.center()}')
        self.click_box(found, after_sleep=0.9)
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

    def chat_input_has_text(self):
        """输入框里是否已经有内容（占位文字不算）。"""
        boxes = self.ocr(box=self.box_rel(INPUT_ROI))
        for box in boxes:
            text = (box.name or '').strip()
            if not text or text in ('请输入消息', '请输入', '消息'):
                continue
            return True
        return False

    def find_send_button(self):
        """找游戏自带的「发送」按钮：OCR → 模板 → 固定位置兜底。"""
        for roi in (SEND_ROI, WIDE_SEND_ROI):
            box = self.ocr_match('发送', box=self.box_rel(roi))
            if box is not None:
                return box
        box = self.find_tpl('send_btn', box=self.box_maa(450, 600, 280, 120, pad=0.05), threshold=0.50)
        if box is not None:
            return box
        return self.box_rel(SEND_FALLBACK_ROI) if SEND_FALLBACK_ROI else None

    def type_shout_text(self):
        """点输入框 → 输入内容 → 回车收起输入法，然后确认输入框里真的有字。"""
        box = self.chat_input_box()
        self.log_info(f'点聊天输入框 @{box.center()}')
        self.click_box(box, after_sleep=1.0)
        self.input_text(SHOUT_TEXT)
        self.sleep(0.4)
        self.press_enter()
        self.sleep(1.0)
        self.refresh_frame()
        if self.chat_input_has_text():
            return True
        # 回车没提交：可能是输入法还开着，点输入法右下角的「确定」
        self.log_info('输入框还是空的，点输入法的「确定」')
        self.click_relative(*IME_CONFIRM_POINT, after_sleep=1.0)
        self.refresh_frame()
        return self.chat_input_has_text()

    def send_shout(self):
        """在输入框里发一条喊话。

        注意：点输入框会弹出**安卓输入法**，整个聊天面板被顶上去、游戏自带的「发送」
        按钮被遮住。所以输入完必须先用 ``KEYCODE_ENTER`` 让输入法提交并收起，再点「发送」。
        （MAA 版也是 ``AdbInputText(text=1, enter=true)``。）
        """
        if self.dry_run:
            self.log_info('演练模式：已定位输入框，跳过发送喊话')
            return False
        for attempt in range(1, 4):
            if not self.type_shout_text():
                self.log_warning(f'第 {attempt} 次：输入框里没有内容，重试')
                continue
            send = self.find_send_button()
            if send is None:
                self.log_warning(f'第 {attempt} 次：没找到「发送」按钮，重试')
                continue
            self.log_info(f'点「发送」 @{send.center()}')
            self.click_box(send, after_sleep=1.8)
            if self.wait_shout_sent():
                return True
            self.refresh_frame()
            if not self.chat_input_has_text():
                self.log_info('输入框已清空，视为已发送')
                return True
            self.log_warning(f'第 {attempt} 次：点了发送但输入框没清空，重试')
        self.log_warning('重试 3 次仍没能发出喊话')
        return False

    def wait_shout_sent(self, max_tries=6):
        """确认喊话真的发出去了（「使用了喇叭」提示 / 喇叭次数归零 / 次数不足提示）。"""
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
            if not self.chat_input_has_text():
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
                self.click_box(close, after_sleep=0.8)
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

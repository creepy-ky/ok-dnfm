"""邮件-角色邮件：领取当前角色的邮件。

对应 MAA 版 ``agent/custom/action/mail.py`` 的 ``MailClaimOrDone``：

1. 城镇点「邮箱」进入邮箱界面；
2. OCR 左侧「角色邮件」页签上的 ``N/101``，``N=0``（或中间显示「未收到邮件」）视为已完成；
3. 否则点「领取全部物品」→ 弹窗「确认」→ 等到 ``0/101``，最多重试 3 轮；
4. 点返回箭头离开邮箱，再回到城镇。
"""

import re
import time

from ok import Icon

from src.dnf import daily_state, regions
from src.tasks.DnfBaseTask import DnfBaseTask


class DnfMailClaimTask(DnfBaseTask):

    DAILY_KIND = 'mail'

    #: 左侧页签上的邮件计数，形如 ``(2/101)``
    _COUNT_RE = re.compile(r'(\d+)\s*/\s*101')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '邮件-角色邮件'
        self.description = '领取当前角色的角色邮件（0/101 视为已完成），完成后可选择自动回城'
        self.icon = Icon.PEOPLE

    # ------------------------------------------------------------------ 界面识别
    def _ocr_join(self, x, y, w, h, match=None):
        """OCR 一个相对区域并拼接文本。"""
        box = self.box_of_screen(x, y, width=w, height=h)
        boxes = self.ocr(box=box, match=match)
        return ''.join(item.name or '' for item in boxes)

    def mail_ui_visible(self):
        text = self._ocr_join(0.0, 0.04, 0.30, 0.30)
        joined = text.replace(' ', '')
        return '角色邮件' in joined or '冒险团邮件' in joined or '官方邮件' in joined

    def char_mail_count(self):
        """OCR 左侧页签列，按「角色邮件」标签就近取 N/101。"""
        box = self.box_of_screen(0.0, 0.05, width=0.24, height=0.45)
        boxes = self.ocr(box=box) or []
        texts = [((item.name or '').replace(' ', ''), item) for item in boxes]
        label = next((item for name, item in texts if '角色邮件' in name), None)
        if label is not None:
            found = self._COUNT_RE.search(label.name or '')
            if found:
                return int(found.group(1))
            best = None
            for name, item in texts:
                if '冒险团' in name or '官方' in name:
                    continue
                found = self._COUNT_RE.search(name)
                if not found:
                    continue
                if item.y < label.y - 8 or item.y > label.y + label.height + 70:
                    continue
                distance = abs(item.y - label.y) + abs(item.x - label.x) * 0.2
                if best is None or distance < best[0]:
                    best = (distance, int(found.group(1)))
            if best is not None:
                return best[1]
            self.log_debug(f'认出「角色邮件」页签但没有数量文本: {[name for name, _ in texts]}')
            return None
        # 没认出「角色邮件」标签时，退回整列文本里的第一个 N/101（跳过冒险团、官方行）
        for name, _ in texts:
            if '冒险团' in name or '官方' in name:
                continue
            found = self._COUNT_RE.search(name)
            if found:
                return int(found.group(1))
        joined = ''.join(name for name, _ in texts)
        if '角色邮件' in joined:
            found = self._COUNT_RE.search(joined)
            if found:
                return int(found.group(1))
        return None

    def char_mail_is_empty(self):
        """0/101 或中间显示「未收到邮件」即视为没有邮件。"""
        count = self.char_mail_count()
        center = self._ocr_join(0.25, 0.30, 0.50, 0.40).replace(' ', '')
        if count is not None:
            if count > 0:
                return False
            self.log_debug(f'角色邮件 0/101，中间 OCR={center!r}')
            return True
        return '未收到邮件' in center

    # ------------------------------------------------------------------ 交互动作
    def open_mailbox(self):
        """城镇界面点开「邮箱」。"""
        box = self.box_maa(*regions.REGIONS['mailbox_entry'])
        self.refresh_frame()
        found = self.find_tpl('mailbox_entry', box=box, threshold=0.75)
        if found is None:
            # 兜底：OCR「邮箱」两个字
            found = self.ocr_match('邮箱', box=self.box_of_screen(0.0, 0.60, width=0.40, height=0.40))
        if found is None:
            return False
        self.click_found(found, '邮箱', after_sleep=1.2)
        ok = self.wait_until(self.mail_ui_visible, time_out=5, settle_time=0.3)
        if not ok:
            self.log_warning('点了邮箱但没有认出邮箱界面')
        return ok

    def click_claim_all(self):
        """点「领取全部物品」。"""
        hit = None
        for x, y, w, h in ((0.38, 0.70, 0.50, 0.30), (0.30, 0.65, 0.55, 0.35)):
            found = self.find_tpl('claim_all', box=self.box_of_screen(x, y, width=w, height=h), threshold=0.45)
            if found is not None and (hit is None or found.confidence > hit.confidence):
                hit = found
        if hit is not None:
            self.log_debug(f'模板命中「领取全部物品」 {hit.confidence:.3f} @({hit.x},{hit.y})')
            self.click_box(hit, after_sleep=0.6)
            return True
        for x, y, w, h in ((0.38, 0.70, 0.50, 0.30), (0.30, 0.65, 0.55, 0.35)):
            found = self.ocr_match(['领取全部物品', '领取全部', '领取'],
                                   box=self.box_of_screen(x, y, width=w, height=h))
            if found is not None:
                self.log_debug(f'OCR 命中「领取全部物品」 @({found.x},{found.y})')
                self.click_box(found, after_sleep=0.6)
                return True
        self.log_warning('没找到「领取全部物品」，用固定坐标兜底')
        self.click_relative(0.522, 0.928, after_sleep=0.6)
        return True

    def click_claim_confirm(self):
        """领取后弹窗的「确认」。"""
        for x, y, w, h in ((0.28, 0.32, 0.44, 0.45), (0.20, 0.25, 0.60, 0.55)):
            box = self.box_of_screen(x, y, width=w, height=h)
            found = self.find_tpl('claim_confirm', box=box, threshold=0.50)
            if found is not None:
                self.log_debug(f'模板命中「确认」 {found.confidence:.3f} @({found.x},{found.y})')
                self.click_box(found, after_sleep=0.5)
                return True
            found = self.ocr_match('确认', box=box)
            if found is not None:
                self.log_debug(f'OCR 命中「确认」 @({found.x},{found.y})')
                self.click_box(found, after_sleep=0.5)
                return True
        return False

    def close_mailbox(self):
        """点返回箭头离开邮箱界面。"""
        found = self.find_tpl('mail_back', box=self.box_maa(*regions.REGIONS['mail_back']), threshold=0.55)
        if found is not None:
            center_x, center_y = found.center()
            self.click_relative(max(center_x - 36, 10) / self.width, center_y / self.height, after_sleep=0.9)
            return True
        title = self.ocr_match('邮箱', box=self.box_of_screen(0.0, 0.0, width=0.30, height=0.12))
        if title is not None:
            center_x, center_y = title.center()
            if center_x > 60:
                self.click_relative((center_x - 40) / self.width, center_y / self.height, after_sleep=0.9)
                return True
        self.log_debug('用固定坐标点返回箭头')
        self.click_relative(30 / self.width, 28 / self.height, after_sleep=0.9)
        return True

    # ------------------------------------------------------------------ 主流程
    def claim_character_mail(self):
        """``MailClaimOrDone`` 的等价实现，返回是否成功。"""
        self.refresh_frame()
        if self.char_mail_is_empty():
            self.log_info('角色邮件 0/101，今天无需领取')
            daily_state.mark_done('mail', 'char_mail_0_101')
            return True
        if self.dry_run:
            self.log_info('演练模式：检测到角色邮件未领取，跳过领取')
            return False
        claimed = False
        for attempt in range(3):
            self.check_stop()
            self.refresh_frame()
            if self.char_mail_is_empty():
                daily_state.mark_done('mail', 'empty_mid_retry')
                return True
            if not self.click_claim_all():
                self.log_warning(f'第 {attempt + 1} 次点「领取全部物品」失败')
                self.sleep(0.5)
                continue
            claimed = True
            for _ in range(6):
                self.sleep(0.4)
                self.refresh_frame()
                if self.click_claim_confirm():
                    continue
                if self.ocr_match(('没有可领取', '暂无可领取', '无可领取'),
                                  box=self.box_rel((0.20, 0.20, 0.60, 0.60))) is not None:
                    # 角色邮件里其实没有可领的东西，点「领取全部物品」只会弹提示
                    self.log_info('没有可领取的邮件')
                    daily_state.mark_done('mail', 'nothing_to_claim')
                    return True
                if self.char_mail_is_empty():
                    self.log_info('邮件已领取完毕（0/101）')
                    daily_state.mark_done('mail', 'claimed_now_0_101')
                    return True
            self.log_debug(f'第 {attempt + 1} 次领取后仍未清空，重试')
        self.refresh_frame()
        if claimed and self.char_mail_is_empty():
            daily_state.mark_done('mail', 'claimed_late_empty')
            return True
        # 点过「领取全部物品」后计数已经是 0，也算今天没有邮件可领，不要报失败
        if claimed and self.char_mail_count() == 0:
            self.log_info('角色邮件 0/101，无需领取')
            daily_state.mark_done('mail', 'count_0_after_click')
            return True
        self.log_warning('领取邮件失败')
        return False

    def run(self):
        self.ensure_game_ready()
        self.check_stop()
        if not self.is_town():
            self.ensure_return_to_town(3)
        if not self.open_mailbox():
            self.log_error('没有找到「邮箱」入口，请确认游戏停在城镇界面')
            return False
        try:
            success = self.claim_character_mail()
        finally:
            self.close_mailbox()
            self.finish()
        self.info_set('结果', '已领取' if success else '领取失败')
        return success

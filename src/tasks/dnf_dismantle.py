"""分解-装备分解：城镇→背包→分解→确认（两层）→获得道具→回城。

对应 MAA 版的 ``Dismantle.Gear`` 管线 + 自定义动作 ``DismantleGear``：

1. 城镇右下角点「背包」；
2. 背包界面右下角点「分解」，进入分解页（游戏自己按筛选条件勾好要分解的装备）；
3. 点分解页右下角橙色的「分解」按钮；
4. 依次点掉「确定要分解 / 含高价值的道具」两层确认弹窗；
5. 「获得道具」弹窗点确认，然后回城镇。

注意：这是**破坏性**操作，演练模式（``dry run``）只走到第 3 步之前就停下。
"""

import time

from ok import Icon

from src.dnf import daily_state
from src.tasks.DnfBaseTask import DnfBaseTask

#: 城镇右下角「背包」
BACKPACK_ROI = (0.88, 0.86, 0.12, 0.14)
#: 背包界面右下角的「分解」入口（在导航条那一行上，y 约 1.0 附近）
DISMANTLE_ENTRY_ROI = (0.72, 0.90, 0.28, 0.10)
#: 分解页右下角橙色的「分解」按钮：比导航条高一行，所以纵向只取 0.80–0.90，
#: 否则慢机器上按钮还没渲染出来时，模板/OCR 会匹配到底部导航条里的「分解」标签。
DISMANTLE_ACTION_ROI = (0.70, 0.80, 0.30, 0.10)
#: 点「分解」前最多等这个按钮出现多久（慢机器上分解页要 1–3s 才渲染完）
DISMANTLE_BUTTON_TIMEOUT = 6.0
#: 确认弹窗里「确认」按钮所在的窄条（两层确认 + 「获得道具」的确认都在这里，
#: 只 OCR 这一小块约 50ms，比整块弹窗 0.5s 快一个数量级）。
#: 实测按钮纵坐标随弹窗内容在 460–700 之间变化（20 级小号弹窗更靠下，640–700），
#: 所以纵向留足 0.55–0.97；横向靠 x > 0.45*width 过滤掉左边的「取消」。
CONFIRM_BTN_ROI = (0.36, 0.55, 0.30, 0.42)
#: 分解页没有装备可分解时的提示文字位置
NO_ITEMS_ROI = (0.24, 0.40, 0.52, 0.20)
#: 等第一个确认弹窗出现的上限（点了「分解」之后正常 0.2–0.6s 就会弹）
FIRST_CONFIRM_TIMEOUT = 3.0

#: 「获得道具」弹窗的识别文字
REWARD_TEXTS = ('获得道具', '获得了', '分解成功')


class DnfDismantleTask(DnfBaseTask):

    DAILY_KIND = 'dismantle'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '分解-装备分解'
        self.description = '城镇→背包→分解→两层确认→获得道具→回城（演练模式下不会真的分解）'
        self.icon = Icon.GAME

    # ------------------------------------------------------------------ 界面判断
    def in_backpack(self):
        """当前是否停在背包界面（靠左上角标题判断）。"""
        return self.current_panel_title() == '背包'

    def backpack_entry(self):
        """背包界面右下角的「分解」入口；只有确认在背包里才算数。

        城镇右下角同样是三个橙色圆按钮，只用模板匹配会误判成「已经在背包里」，
        所以先用标题 OCR 把界面身份确认下来。已经停在分解页时不能再找这个入口
        （分解页右下角也有橙色「分解」按钮，会点到空处把面板关掉）。
        """
        if self.current_panel_title() != '背包':
            return None
        return self.find_tpl('dismantle_btn', box=self.box_rel(DISMANTLE_ENTRY_ROI), threshold=0.45)

    def dismantle_button(self):
        """分解页右下角橙色的「分解」按钮；只有确认在分解页时才算数。"""
        if self.current_panel_title() != '分解':
            return None
        found = self.find_tpl('dismantle_action_btn', box=self.box_rel(DISMANTLE_ACTION_ROI),
                              threshold=0.45)
        if found is not None:
            return found
        # 橙色按钮的清屏截图和模板差异较大，模板经常只有 0.3 左右，退回 OCR 取最右那个「分解」
        boxes = self.ocr_roi(DISMANTLE_ACTION_ROI, match='分解')
        return boxes[-1] if boxes else None

    def is_backpack(self):
        return self.in_backpack()

    def is_dismantle_panel(self):
        return self.current_panel_title() == '分解'

    def reward_dialog_visible(self):
        return self.ocr_match(list(REWARD_TEXTS), box=self.box_rel((0.20, 0.20, 0.60, 0.60))) is not None

    # ------------------------------------------------------------------ 导航
    def open_backpack(self, max_tries=3, timeout=4.0):
        """进背包并返回「分解」入口的 Box（已经在背包里就直接返回，找不到返回 None）。"""
        entry = self.backpack_entry()
        if entry is not None:
            return entry
        for attempt in range(max_tries):
            title = self.current_panel_title()
            if title == '分解':
                # 上一轮停在分解页没关掉，交给 run() 直接用分解按钮
                return None
            if title not in (None, '背包'):
                self.log_info(f'当前停在「{title}」界面，先关掉')
                self.close_panel()
                self.sleep(0.4)
                continue
            if title is None and not self.is_town():
                self.log_info('不在城镇界面，先回到城镇')
                self.ensure_return_to_town(2)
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
                if not self.wait_town_ready(timeout=6):
                    continue
                continue
            self.click_found(found, '打开背包', after_sleep=0.5)
            entry = self.wait_for(self.backpack_entry, timeout=timeout)
            if entry is not None:
                return entry
            self.log_warning(f'背包没打开（第 {attempt + 1}/{max_tries} 次）')
        self.log_warning('没能打开背包')
        self.screenshot('没能打开背包', frame=self.frame)
        return None

    def open_dismantle_panel(self, entry=None, timeout=3.5):
        """背包 → 分解页，返回分解页「分解」按钮的 Box（失败返回 None）。"""
        found = entry or self.backpack_entry()
        if found is None:
            boxes = self.ocr_roi(DISMANTLE_ENTRY_ROI, match='分解')
            found = boxes[0] if boxes else None
        if found is None:
            self.log_warning('背包里没找到「分解」入口')
            return None
        self.click_found(found, '进入分解页', after_sleep=0.5)
        button = self.wait_for(self.dismantle_button, timeout=timeout)
        if button is None:
            self.log_warning('没能进入分解页')
        return button

    # ------------------------------------------------------------------ 分解
    def tap_dismantle(self, button=None):
        """点分解页的橙色「分解」按钮（真正会分解装备）。

        慢机器上分解页要一两秒才渲染完，这时底部导航条里也有「分解」两个字，容易被
        误点成「重新进入分解页」（点了没反应、也没有确认弹窗）。所以这里：
        1) 只在按钮那一条 ROI 里找，找不到就等（最多 ``DISMANTLE_BUTTON_TIMEOUT``）；
        2) 仍然找不到但页面写着「没有可选择」→ 按没有可分解装备处理；
        3) 找到了但按钮是灰的 → 同样按没有可分解装备处理。
        """
        found = button
        if found is None:
            deadline = time.time() + DISMANTLE_BUTTON_TIMEOUT
            attempt = 0
            while found is None and time.time() < deadline:
                attempt += 1
                found = self.dismantle_button()
                if found is None:
                    if self.ocr_match('没有可选择', box=self.box_rel(NO_ITEMS_ROI)) is not None:
                        self.log_info('没有可分解的装备')
                        return False
                    if attempt > 1:
                        self.log_info(f'等「分解」按钮出现（第 {attempt} 次）')
                    self.sleep(0.5)
                    self.next_frame()
        if found is None:
            self.log_warning('没找到分解页的「分解」按钮')
            self.screenshot('没找到分解按钮', frame=self.frame)
            return False
        if self.is_gray_button(found):
            self.log_info('「分解」按钮是灰的（没有可分解的装备）')
            return False
        if self.dry_run:
            self.log_info(f'演练模式：已定位「分解」按钮 @{found.center()}，跳过真正的分解')
            return False
        self.click_found(found, '分解', after_sleep=0.5)
        return True

    def confirm_layers(self, timeout=20.0, quiet=0.9):
        """点掉两层确认，最后点掉「获得道具」。

        每个弹窗的确认按钮都落在中间那条窄 ROI 里，所以只 OCR 那一小块（约 50ms/次），
        原来「4 条关键词各 OCR 一遍 + 两块大 ROI」一次就要 2s 以上。

        返回 ``'done'``（真的点了确认）、``'nothing'``（页面明说没有可分解的装备）、
        ``'unknown'``（既没弹窗也没有提示，不能当作成功）。
        """
        clicked = 0
        last_click = 0.0
        started = time.time()
        deadline = started + timeout
        while time.time() < deadline:
            self.check_stop()
            self.next_frame()
            found = self.ocr_match('确认', box=self.box_rel(CONFIRM_BTN_ROI))
            if found is not None and found.center()[0] > self.width * 0.45:
                self.click_found(found, f'确认（第 {clicked + 1} 层）' if clicked else '确认',
                                 after_sleep=0.45)
                clicked += 1
                last_click = time.time()
                continue
            if clicked:
                # 点过确认后，连续一小段时间没有新弹窗就认为结算完了
                if time.time() - last_click >= quiet:
                    break
            else:
                # 没有可分解的装备时分解页会显示提示文字，别傻等
                if self.ocr_match('没有可选择', box=self.box_rel(NO_ITEMS_ROI)) is not None:
                    self.log_info('没有可分解的装备')
                    return 'nothing'
                if time.time() - started >= FIRST_CONFIRM_TIMEOUT:
                    break
            self.sleep(0.15)
        if clicked:
            self.log_info('分解成功，已确认获得道具')
            return 'done'
        self.log_warning('点了「分解」之后没有出现确认弹窗')
        self.screenshot('分解没有出现确认弹窗', frame=self.frame)
        return 'unknown'

    # ------------------------------------------------------------------ 主流程
    def run(self):
        self.ensure_game_ready()
        self.check_stop()
        # 上一轮如果停在分解页，直接用当前的分解按钮，不再往回走
        button = self.dismantle_button() if self.current_panel_title() == '分解' else None
        if button is not None:
            self.log_info('已经停在分解页，继续分解')
        else:
            entry = self.open_backpack()
            if entry is None and self.current_panel_title() != '分解':
                daily_state.mark_skipped('dismantle', '没能打开背包')
                return False
            if entry is not None:
                button = self.open_dismantle_panel(entry)
            else:
                button = self.dismantle_button()
            if button is None:
                daily_state.mark_skipped('dismantle', '没能进入分解页')
                return False
        try:
            if not self.tap_dismantle(button):
                reason = '演练模式：只验证到分解页，未执行分解'
                self.log_info(reason)
                self.info_set('结果', reason)
                if self.dry_run:
                    return True
                daily_state.mark_skipped('dismantle', '没能点击分解')
                return False
            status = self.confirm_layers()
            if status == 'done':
                reason = '分解完成'
                daily_state.mark_done('dismantle', reason)
                self.log_info(f'分解-装备分解：{reason}')
                self.info_set('结果', reason)
                return True
            if status == 'nothing':
                # 没有可分解的装备也算今天的分解做完了（和「邮件 0/101 即完成」一致）
                reason = '没有可分解的装备'
                daily_state.mark_done('dismantle', reason)
                self.log_info(f'分解-装备分解：{reason}')
                self.info_set('结果', reason)
                return True
            reason = '点了「分解」但没有出现确认弹窗'
            daily_state.mark_skipped('dismantle', reason)
            self.log_warning(f'分解-装备分解：{reason}')
            self.info_set('结果', reason)
            return False
        finally:
            # 直接按标题关界面（≈每次 30ms），不再用「按返回键重试 4 次」的旧写法
            self.ensure_return_to_town(4)
            self.finish()

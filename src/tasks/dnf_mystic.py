"""刷新-神秘商店：城镇「冒险」→「神秘商店」→ 用掉每日免费刷新并购买。

对应 MAA 版的管线 ``MysticShop.DailyRefreshBuy`` + 自定义动作 ``EnterMysticShop`` /
``RefreshBuyMysticShop``。

**关键机制（2026-12-01 实机确认）**：神秘商店是「购物车」式界面——

* 每次刷新后，游戏会把该轮**金币商品自动勾进购物车**（卡片亮金色边框），右下角显示
  ``消耗金币 N`` 并出现「购买」按钮；
* 点「购买」→ 弹窗「购买物品 / 确定要购买 N 个物品吗？」→ 再点「购买」才真正结算；
* **不要**去点左边的商品卡片：点一下是往购物车里**加**一件，点得越多花得越多
  （旧实现就是这么把 6 件一口气买光的）。

所以循环只有两种动作：

1. 右侧有「购买」按钮 → 点它，再点弹窗里的「购买」；
2. 右侧没有「购买」按钮 → 点底部的「免费 立即刷新」，直到免费次数用完。
"""

import re

from ok import Icon
from ok.task.exceptions import TaskDisabledException

from src.dnf import daily_state
from src.tasks.DnfBaseTask import DnfBaseTask

#: 城镇右下角「冒险」按钮
ADVENTURE_ROI = (0.72, 0.84, 0.28, 0.16)
#: 「冒险」上方的一排二级菜单（团本竞拍/成就/排名/图鉴/神秘商店/兑换商店）
ADVENTURE_MENU_ROI = (0.55, 0.72, 0.45, 0.14)
#: 左下角「每日免费刷新 x/5 / 角色刷新限制 每周 N/50」
FREE_COUNT_ROI = (0.13, 0.81, 0.36, 0.12)
#: 底部「1000 免费 立即刷新」按钮
REFRESH_ROI = (0.41, 0.85, 0.24, 0.11)
#: 右下角购物车「购买」按钮（弹窗里的「购买」在 x≈0.49，靠 ROI 右移区分）
RIGHT_BUY_ROI = (0.68, 0.66, 0.32, 0.30)
#: 购买弹窗里的「购买」按钮
DIALOG_BUY_ROI = (0.40, 0.66, 0.20, 0.14)
#: 购买弹窗关闭按钮（右上角 X）
DIALOG_CLOSE_ROI = (0.63, 0.21, 0.09, 0.09)
#: 「消耗金币」读数，用来判断购物车里有没有东西
COIN_COST_ROI = (0.66, 0.70, 0.34, 0.12)

#: ``5/5`` 这类计数
COUNTER_RE = re.compile(r'(\d+)\s*/\s*(\d+)')
#: 游戏每天给的免费刷新次数（界面固定 5）
DAILY_FREE_MAX = 5
#: 结算弹窗正中的「确认」按钮（弹窗随商品数量变高，用条带而不是固定点）
CONFIRM_ROI = (0.30, 0.55, 0.40, 0.20)
#: 结算弹窗里的提示文字（「完成购买」横幅/「获得了N种道具」）；注意「完成购买」也会出现在
#: 已买过的商品卡上，所以只用来打日志，不用来判断弹窗是否还在
DONE_TEXTS = ('获得了', '购买成功')
#: 购买失败提示
FAIL_TEXTS = ('金币不足', '余额不足', '钻石不足', '无法购买', '已达到上限')


class DnfMysticShopTask(DnfBaseTask):

    DAILY_KIND = 'mystic'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '刷新-神秘商店'
        self.description = '冒险→神秘商店，有购买按钮就买、没有就点免费刷新，用完自动回城'
        self.icon = Icon.UPDATE
        self.default_config.update({
            'max refreshes': 5,
        })
        self.config_description.update({
            'max refreshes': '最多用掉几次每日免费刷新（游戏每天 5 次，留空或 0 表示用满）',
        })

    # ------------------------------------------------------------------ 界面判断
    def is_mystic_shop(self):
        """是否在神秘商店里（不在城镇，且能看到标题或刷新按钮）。"""
        if self.is_town():
            return False
        if self.ocr_match('神秘商店', box=self.box_rel((0.0, 0.0, 0.14, 0.06))):
            return True
        # 底栏文字经常被聊天条/滚动公告污染，必须同时看到刷新按钮文字和免费次数才算在店里
        return self._refresh_text() != '' and self._free_counter(tries=1) is not None

    def _refresh_text(self):
        """刷新按钮上的文字（含「免费」时说明当前刷新不花钻石）。"""
        boxes = self.ocr_roi(REFRESH_ROI, log=False)
        return ''.join((box.name or '').replace(' ', '') for box in boxes)

    def _free_counter(self, tries=2):
        """解析「每日免费刷新 x/5」，返回剩余次数（排除「每周 N/50」）。

        刚进商店时按钮文字可能还没渲染出来，读不到就稍等重试。
        只接受 **个位数的总量**（每日 x/5）：每周计数 45/50 会 OCR 成 45/5 之类的
        三四个数字，如果不加限制，会把「每周 45/50」误读成 45 次剩余免费，
        进而一口气刷十几次。
        """
        for attempt in range(max(int(tries), 1)):
            boxes = self.ocr_roi(FREE_COUNT_ROI, log=False)
            joined = ' '.join((box.name or '') for box in boxes)
            for current, total in COUNTER_RE.findall(joined):
                total = total.strip()
                current = current.strip()
                # 每周限制的总量是 50（两位数字），每日的是 5（一位数字）
                if len(total) != 1 or len(current) > 2:
                    continue
                total_value = int(total)
                current_value = int(current)
                if 1 <= total_value <= DAILY_FREE_MAX and 0 <= current_value <= total_value:
                    return current_value
            if attempt + 1 < max(int(tries), 1):
                self.sleep(0.4)
        return None

    def refresh_is_free(self):
        """刷新按钮上有没有「免费」字样；读不到文字时返回 None（不知道）。"""
        text = self._refresh_text()
        if not text:
            return None
        return '免费' in text

    def buy_button(self):
        """右下角购物车「购买」按钮（灰掉的「购买」不算）。"""
        found = self.find_tpl('buy_btn', box=self.box_rel(RIGHT_BUY_ROI, pad=0.01), threshold=0.60)
        if found is not None:
            return found
        return self.ocr_match('购买', box=self.box_rel(RIGHT_BUY_ROI))

    def coin_cost_text(self):
        """读数条带里的「消耗金币 …」；条带也可能扫到右侧的道具名，只保留带数字的片段。"""
        boxes = self.ocr_roi(COIN_COST_ROI, log=False)
        texts = [(box.name or '').replace(' ', '') for box in boxes]
        kept = [text for text in texts if '消耗' in text or re.search(r'\d', text)]
        return ''.join(kept[:2])

    # ------------------------------------------------------------------ 进入商店
    def tap_adventure(self):
        """点城镇右下角的「冒险」按钮。"""
        found = self.find_tpl('adventure_entry', box=self.box_maa(1000, 520, 300, 240, pad=0.02),
                              threshold=0.85)
        if found is None:
            found = self.ocr_match('冒险', box=self.box_rel(ADVENTURE_ROI))
        if found is None:
            self.log_warning('没找到「冒险」按钮')
            return False
        self.click_found(found, '冒险', after_sleep=0.9)
        return True

    def tap_mystic_menu_item(self):
        """在冒险二级菜单里点「神秘商店」。"""
        found = self.find_tpl('menu_mystic_shop', box=self.box_maa(1000, 300, 300, 400, pad=0.03),
                              threshold=0.80)
        if found is None:
            found = self.ocr_match('神秘商店', box=self.box_rel(ADVENTURE_MENU_ROI))
        if found is None:
            self.log_debug('二级菜单里没看到「神秘商店」')
            return False
        self.click_found(found, '神秘商店', after_sleep=1.6)
        return True

    def open_mystic_shop(self, max_tries=3):
        """两级进入神秘商店。"""
        for attempt in range(max_tries):
            self.refresh_frame()
            if self.is_mystic_shop():
                return True
            if not self.is_town():
                self.ensure_return_to_town(3)
                continue
            if not self.tap_adventure():
                return False
            if not self.tap_mystic_menu_item():
                self.sleep(0.8 + 0.4 * attempt)
                continue
            for _ in range(10):
                self.sleep(0.6)
                self.refresh_frame()
                # 不能只看 is_mystic_shop：它允许「只看到左上角标题」就算进店，
                # 此时底部的免费次数/刷新按钮还没渲染，后面会误判「不再免费」。
                if not self.is_mystic_shop():
                    continue
                if self._free_counter(tries=1) is not None or self._refresh_text():
                    return True
        self.log_warning('没能进入神秘商店')
        return False

    # ------------------------------------------------------------------ 购买
    def tap_dialog_buy(self):
        """弹窗「购买物品」里的「购买」。"""
        found = self.find_tpl('dlg_buy', box=self.box_rel(DIALOG_BUY_ROI), threshold=0.60)
        if found is None:
            found = self.ocr_match('购买', box=self.box_rel(DIALOG_BUY_ROI))
        if found is None:
            return False
        self.click_found(found, '弹窗购买', after_sleep=1.4)
        return True

    def finish_purchase(self, max_tries=8):
        """结算弹窗 → 点「确认」→ 等购物车清空。

        弹窗高度随商品数量变化（1 件时「购买」在 y≈512，2 件时在 y≈565），所以按钮位置
        一律现找；判断「买完了」的依据是**右侧购物车「购买」按钮消失**，而不是靠
        「完成购买」这类文字——后者在已买过的商品卡上也有。
        """
        for _ in range(max_tries):
            self.refresh_frame()
            fail = self.ocr_match(list(FAIL_TEXTS), box=self.box_rel((0.15, 0.15, 0.70, 0.70)))
            if fail is not None:
                self.log_warning(f'购买失败：{fail.name}')
                confirm = self.ocr_match(['确认', '确定'], box=self.box_rel(CONFIRM_ROI))
                if confirm is not None:
                    self.click_found(confirm, '购买失败确认', after_sleep=0.8)
                return False
            confirm = self.ocr_match(['确认', '确定'], box=self.box_rel(CONFIRM_ROI))
            if confirm is not None:
                self.click_found(confirm, '确认结算', after_sleep=1.2)
                continue
            if self.buy_button() is None:
                return True
            self.sleep(0.6)
        return self.buy_button() is None

    def buy_current_cart(self):
        """买下购物车里当前勾选的商品；返回是否买到。"""
        found = self.buy_button()
        if found is None:
            return False
        cost = self.coin_cost_text()
        if self.dry_run:
            self.log_info(f'演练模式：购物车待结算 {cost or "(未读到)"} @{found.center()}，跳过购买')
            return False
        self.click_found(found, f'购买（{cost or "?"}）', after_sleep=1.4)
        if not self.tap_dialog_buy():
            self.log_warning('购买弹窗里没找到「购买」，尝试关掉弹窗')
            close = self.find_tpl('done_confirm', box=self.box_rel(DIALOG_CLOSE_ROI), threshold=0.55)
            if close is None:
                close = self.ocr_match('关闭', box=self.box_rel(DIALOG_CLOSE_ROI))
            if close is not None:
                self.click_found(close, '关闭购买弹窗', after_sleep=0.8)
            return False
        bought = self.finish_purchase()
        if bought:
            self.log_info(f'购买完成（{cost or "?"}）')
        return bought

    # ------------------------------------------------------------------ 刷新
    def tap_refresh(self):
        """点一次「免费 立即刷新」。

        OCR 经常把「免费」读丢（实测「立即刷新」读成「立服刷断」），所以按钮文字
        不可靠时用「每日免费刷新 x/5」的剩余次数兜底判断。
        """
        free = self.refresh_is_free()
        if free is not True:
            remaining = self._free_counter()
            if remaining is not None and remaining > 0:
                self.log_info(f'刷新按钮没读到「免费」（{self._refresh_text()}），'
                              f'但免费次数还有 {remaining}，继续刷新')
            else:
                self.log_info(f'刷新不再免费（{self._refresh_text()}），停止刷新')
                return False
        found = self.ocr_match('立即刷新', box=self.box_rel(REFRESH_ROI))
        if found is None:
            found = self.ocr_match('刷新', box=self.box_rel(REFRESH_ROI))
        if found is None:
            self.log_warning('没找到「立即刷新」按钮')
            return False
        self.click_found(found, '免费刷新', after_sleep=1.8)
        return True

    @staticmethod
    def _used_refreshes(start, remaining):
        """根据「免费刷新次数」前后读数算实际用掉的次数；读数不可信返回 None。"""
        if start is None or remaining is None:
            return None
        if not (0 <= remaining <= start <= DAILY_FREE_MAX):
            return None
        return start - remaining

    def refresh_and_buy(self, max_loops=None):
        """有购买按钮就买，没有就免费刷新，直到免费次数用完。"""
        limit = self.config_value('max refreshes', DAILY_FREE_MAX)
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = DAILY_FREE_MAX
        if limit <= 0:
            limit = DAILY_FREE_MAX
        # 游戏每天只给 5 次免费刷新，配置写得再大也不会超过它
        limit = min(limit, DAILY_FREE_MAX)
        start_remaining = self._free_counter()
        if start_remaining is not None:
            limit = min(limit, start_remaining)
        loops = max_loops or (limit * 2 + 6)
        bought = 0
        refreshed = 0
        last_remaining = start_remaining
        shown_round = None
        for loop in range(loops):
            self.check_stop()
            self.refresh_frame()
            remaining = self._free_counter()
            if remaining is not None:
                last_remaining = remaining
            cost = self.coin_cost_text()
            # 「轮」只跟免费刷新走：购买后重新看页面不算新的一轮
            if refreshed != shown_round:
                shown_round = refreshed
                if refreshed == 0:
                    self.log_info(f'初始页面：免费刷新剩余 {remaining}，购物车 {cost or "空"}')
                else:
                    self.log_info(f'第 {refreshed} 轮：免费刷新剩余 {remaining}，购物车 {cost or "空"}')
            if self.buy_button() is not None:
                if self.buy_current_cart():
                    bought += 1
                    continue
                if self.dry_run:
                    return bought, min(refreshed, limit), last_remaining
                self.log_warning('购买没有走通，停止购买')
                return bought, min(refreshed, limit), last_remaining
            # 免费次数前后读数能对上时，以它为准（显示次数不会超过 5）
            used = self._used_refreshes(start_remaining, remaining)
            if used is not None:
                refreshed = used
            if refreshed >= limit:
                self.log_info(f'已经刷新 {refreshed} 次，到达上限')
                break
            if remaining is not None and remaining <= 0:
                self.log_info('每日免费刷新已用完')
                break
            if not self.tap_refresh():
                break
            refreshed = min(refreshed + 1, limit, DAILY_FREE_MAX)
            after = self._free_counter(tries=2)
            if remaining is not None and after is not None and after >= remaining:
                # 点了刷新但免费次数没变：可能点击没生效，不能算次数也不能继续空点
                self.log_warning(f'点了刷新但免费次数还是 {after}，停止刷新')
                break
        return bought, min(refreshed, limit), last_remaining

    # ------------------------------------------------------------------ 主流程
    def run(self):
        self.ensure_game_ready()
        if not self.open_mystic_shop():
            daily_state.mark_skipped('mystic', '没能进入神秘商店')
            return False
        bought = refreshed = 0
        remaining = None
        try:
            bought, refreshed, remaining = self.refresh_and_buy()
        except TaskDisabledException:
            # 用户点了停止：原样往上抛，不要被「单个任务异常」的兜底吞掉
            raise
        except Exception as error:  # 别让单个任务异常打断整轮批量
            self.log_error(f'神秘商店流程出错：{error}')
            daily_state.mark_skipped('mystic', f'出错：{error}')
            return False
        finally:
            self.finish()
        if remaining is None and refreshed == 0 and bought == 0:
            # 免费次数读不到、也什么都没干：不能记完成，否则会像 #11 角色那样「0 次刷新也算完成」
            reason = '没读到免费刷新次数，未刷新也未购买'
            self.log_warning(f'刷新-神秘商店：{reason}')
            daily_state.mark_skipped('mystic', reason)
            self.info_set('结果', reason)
            return False
        reason = f'刷新 {refreshed} 次，购买 {bought} 次'
        if remaining:
            reason += f'，剩余免费 {remaining}'
        self.log_info(f'刷新-神秘商店：{reason}')
        daily_state.mark_done('mystic', reason)
        self.info_set('结果', reason)
        return True

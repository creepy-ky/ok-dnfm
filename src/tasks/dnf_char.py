"""切换角色 / 批量角色日常。

对应 MAA 版的 ``Char.SwitchNext``（切换-下个角色）与 ``Char.BatchRefreshableDailies``
（批量-角色日常）。

游戏里的「选角」按钮（城镇左上 ≈(52,111)）会打开「挑战进度」面板，面板每行一个角色：

* 昵称 / 职业 / 抗魔值
* 疲劳值
* 神秘商店：显示倒计时 ``09:03:53`` = 还没到刷新时间；显示「可刷新」= 今天还能刷新
* 底部有「玩法设置」「选择角色」「开始游戏」

「切换-下个角色」仍然按**神秘商店可刷新**挑人：「可刷新」说明这个角色今天还没被处理过。
「批量-角色日常」不看这个倒计时了——它只说明商店能不能刷，跟今天还有哪些角色没跑日常
没有必然关系。批量改成以进度表（``configs/char_progress.md``，由
:mod:`src.dnf.daily_state` 维护）为准：名单从上往下一个角色一个角色地补，进度表里已经是
✓ 的项直接跳过，五项都 ✓ 的角色整段跳过，所以中途停掉再跑会接着上次的进度往下走。

选中某行后底部「开始游戏」会变成橙色可点，点它切换角色。
"""

import difflib
import os
import re
import time

import numpy as np
from ok import Icon
from ok.task.exceptions import TaskDisabledException

from src.dnf import daily_state
from src.tasks.DnfBaseTask import DnfBaseTask

#: 城镇左上「选角」按钮
SELECT_CHAR_ROI = (0.0, 0.10, 0.10, 0.08)
#: 「挑战进度」面板的标题
PANEL_TITLE_ROI = (0.30, 0.05, 0.42, 0.10)
#: 面板里的角色行区域（不含表头与底部按钮）
ROWS_ROI = (0.04, 0.21, 0.92, 0.66)
#: 「神秘商店」列（「可刷新」/倒计时）
MYSTIC_COLUMN_ROI = (0.39, 0.21, 0.12, 0.66)
#: 昵称列（含行首头像上的「在线」角标）
NAME_COLUMN_ROI = (0.06, 0.21, 0.26, 0.66)
#: 「神秘商店」表头（确认列页签上能看到神秘商店列）
SHOP_HEADER_ROI = (0.34, 0.14, 0.24, 0.10)
#: 面板左侧 ``‹`` 列页签切换按钮
SHOP_PAGE_PREV = (0.045, 0.53)
#: 底部「开始游戏」
START_GAME_ROI = (0.72, 0.84, 0.24, 0.14)
#: 面板左右两侧的 ``‹ ›`` 切的是列页签（疲劳值/神秘商店 ↔ 复仇草原/吞噬之谷…）；
#: 只在确认「神秘商店」表头不可见时点左侧 ``‹`` 切回带神秘商店的那一页
#: 行内点击位置（避开右侧数值列）
ROW_CLICK_X = 0.30
#: 列表滚动：从这一行滑到另一行（屏幕高度比例，步长故意小于一屏，让被截断的行下次完整出现）
SCROLL_FROM_Y = 0.80
SCROLL_TO_Y = 0.58

#: 「可刷新」文字
REFRESHABLE_TEXT = '可刷新'
#: 倒计时文字，如 ``09:03:53``
COUNTDOWN_RE = re.compile(r'\d{1,2}:\d{2}:\d{2}')
#: 抗魔值（``244,871`` / ``198.214``）——不是昵称
ANTIMAGIC_RE = re.compile(r'^\d{1,3}[,.]\d{3}$')
ANTIMAGIC_INLINE_RE = re.compile(r'\d{1,3}\s*[,.]\s*\d{3}')
#: 行内不是昵称的文字（套装名、纯数字、在线角标等）
NAME_NOISE = ('套装', '级', '每日', '每周', '在线')
NAME_PLACEHOLDERS = ('创建角色', '删除角色', '新建角色')

#: 日常选项：中文勾选名 → 全局配置选项名 / 模块 / 类名 / 进度表类型
DAILY_CHOICES = (
    ('商城', 'Shop Special Follow', 'src.tasks.dnf_shop', 'DnfShopSpecialFollowTask', 'shop'),
    ('喊话', 'World Daily Shout', 'src.tasks.dnf_shout', 'DnfWorldDailyShoutTask', 'shout'),
    ('邮件', 'Mail Claim', 'src.tasks.dnf_mail', 'DnfMailClaimTask', 'mail'),
    ('神秘', 'Mystic Shop', 'src.tasks.dnf_mystic', 'DnfMysticShopTask', 'mystic'),
    ('分解', 'Dismantle Gear', 'src.tasks.dnf_dismantle', 'DnfDismantleTask', 'dismantle'),
)
#: 每个角色都能勾选的全部日常（GUI 里的复选框文字，勾选结果存在「角色设置」页面）
DAILY_LABELS = tuple(label for label, _option, _module, _class, _kind in DAILY_CHOICES)


class DnfSwitchCharacterTask(DnfBaseTask):
    """切换-下个角色：切到下一个「神秘商店可刷新」的角色。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '切换-下个角色'
        self.description = '打开选角面板，切到下一个神秘商店可刷新的角色'
        self.icon = Icon.PEOPLE

    # ------------------------------------------------------------------ 面板
    def is_char_panel(self):
        if self.ocr_match('挑战进度', box=self.box_rel(PANEL_TITLE_ROI)) is not None:
            return True
        return self.ocr_match('开始游戏', box=self.box_rel(START_GAME_ROI)) is not None

    def open_char_panel(self, max_tries=3):
        for attempt in range(max_tries):
            if not self.refresh_frame_safe(tries=2, interval=0.4, quiet=True):
                self.sleep(0.5)
                continue
            if self.is_char_panel():
                return True
            if self.is_chat_open():
                # 聊天面板会盖住左上角的「选角」按钮，先关掉
                self.close_chat()
                if self.refresh_frame_safe(tries=2, interval=0.4, quiet=True) and self.is_char_panel():
                    return True
            if not self.is_town():
                self.ensure_return_to_town(3)
                continue
            found = self.ocr_match('选角', box=self.box_rel(SELECT_CHAR_ROI))
            if found is None:
                found = self.find_tpl('select_char_btn', box=self.box_maa(0, 0, 220, 220, pad=0.02),
                                      threshold=0.55)
            if found is None:
                self.log_warning('没找到「选角」按钮')
                return False
            self.click_found(found, '选角', after_sleep=0.6)
            deadline = time.time() + 6.0
            while time.time() < deadline:
                self.check_stop()
                if self.refresh_frame_safe(tries=1, quiet=True) and self.is_char_panel():
                    return True
                self.sleep(0.3)
        self.log_warning('没能打开选角面板')
        # 把可能开着的面板关掉并回城，别把烂摊子留给后面的角色
        self.close_overlays()
        self.ensure_return_to_town(2)
        return False

    @staticmethod
    def is_name_text(text):
        """判断 OCR 文字像不像昵称（排除抗魔值、套装名、疲劳值）。"""
        text = (text or '').strip()
        if len(text) < 2 or text.isdigit() or ANTIMAGIC_RE.match(text):
            return False
        if ANTIMAGIC_INLINE_RE.search(text) or ',' in text or '，' in text:
            # 抗魔值行（例如「❄214,129元素圣灵」）不是昵称
            return False
        if any(noise in text for noise in NAME_NOISE):
            return False
        if any(placeholder in text for placeholder in NAME_PLACEHOLDERS):
            # 列表底部的「创建角色」占位行不是角色
            return False
        return not any(char.isdigit() for char in text[:1])

    @staticmethod
    def name_key(text):
        """只保留汉字，去掉 OCR 噪声（字母、数字、标点）。"""
        return ''.join(char for char in (text or '') if '\u4e00' <= char <= '\u9fff')

    def match_roster_index(self, text, roster=None):
        """把 OCR 出来的昵称对到名单序号；容忍 OCR 错字（相似度 ≥ 0.6）。"""
        key = self.name_key(text)
        if len(key) < 2:
            return None
        if roster is None:
            roster = daily_state.load_roster() or []
        best_ratio, best_index = 0.0, None
        for entry in roster:
            name = self.name_key(entry.get('name'))
            if not name:
                continue
            if name == key or key in name or name in key:
                return entry['index']
            ratio = difflib.SequenceMatcher(None, key, name).ratio()
            if ratio > best_ratio:
                best_ratio, best_index = ratio, entry['index']
        return best_index if best_ratio >= 0.6 else None

    def fill_row_indices(self, rows):
        """按面板顺序补齐没认出来的行：列表顺序 = 名单顺序，邻居的序号 ±1 就是它。"""
        for position, row in enumerate(rows):
            if row.get('index') is not None:
                continue
            guesses = []
            for offset in range(position - 1, -1, -1):
                if rows[offset].get('index') is not None:
                    guesses.append(rows[offset]['index'] + (position - offset))
                    break
            for offset in range(position + 1, len(rows)):
                if rows[offset].get('index') is not None:
                    guesses.append(rows[offset]['index'] - (offset - position))
                    break
            if guesses and len(set(guesses)) == 1:
                row['index'] = guesses[0]

    def pick_name(self, names, row_y, roster_names=None):
        """在一行里挑出昵称：优先命中角色名单的候选，否则取最长的候选（昵称比职业/角标长）。"""
        candidates = [box for box in names
                      if self.is_name_text(box.name) and abs(box.y + box.height / 2 - row_y) < 50]
        candidates.sort(key=lambda box: (-len(self.name_key(box.name)), box.y))
        if not candidates:
            return ''
        if roster_names is None:
            roster_names = daily_state.roster_names()
        for box in candidates:
            text = (box.name or '').strip()
            if any(name and (name in text or text in name) for name in roster_names):
                return text
        return (candidates[0].name or '').strip()

    def scan_rows(self):
        """扫描当前可见的角色行：``[{'y': 行中心, 'name': 昵称, 'refreshable': bool, 'state': 原文}]``。

        列表滚动时最上面一行会被截掉一半，名字 OCR 出来是残字，因此行中心太靠近
        区域顶部/底部的行一律忽略，避免把残行当成新角色。

        行优先从「神秘商店」列的「可刷新」/倒计时文字定位；如果这一列没认到
        （列页签停在别的页，或这个账号的界面里这一列内容不一样），再用昵称列兜底，
        这样批量任务仍能靠昵称找到角色。
        """
        top_limit = self.height * (ROWS_ROI[1] + 0.03)
        bottom_limit = self.height * (ROWS_ROI[1] + ROWS_ROI[3] - 0.03)
        row_tolerance = max(self.height * 0.05, 25)
        states = self.ocr_roi(MYSTIC_COLUMN_ROI, log=False)
        names = self.ocr_roi(NAME_COLUMN_ROI, log=False)
        roster = daily_state.load_roster() or []
        roster_names = [entry.get('name') or '' for entry in roster if entry.get('name')]
        rows = []
        for box in states:
            text = (box.name or '').replace(' ', '')
            if not (REFRESHABLE_TEXT in text or COUNTDOWN_RE.search(text)):
                continue
            y = box.y + box.height // 2
            if not (top_limit <= y <= bottom_limit):
                continue
            if any(abs(y - row['y']) < row_tolerance for row in rows):
                continue
            rows.append({
                'y': y,
                'name': self.pick_name(names, y, roster_names=roster_names),
                'refreshable': REFRESHABLE_TEXT in text,
                'state': text,
                'is_refreshable_box': box,
            })
        # 神秘商店列认不出来的行（列页签不同、账号没开这列等）用昵称列兜底补上。
        name_boxes = []
        for box in names:
            if not self.is_name_text(box.name):
                continue
            y = box.y + box.height // 2
            if top_limit <= y <= bottom_limit:
                name_boxes.append((y, box))
        for y, box in sorted(name_boxes, key=lambda item: item[0]):
            if any(abs(y - row['y']) < row_tolerance for row in rows):
                continue
            rows.append({
                'y': y,
                'name': '',
                'refreshable': False,
                'state': '',
            })
        rows.sort(key=lambda row: row['y'])
        online_ys = [box.y + box.height // 2 for box in names
                     if '在线' in (box.name or '').replace(' ', '')]
        online_tolerance = max(self.height * 0.07, 35)
        for row in rows:
            row['online'] = any(abs(y - row['y']) <= online_tolerance for y in online_ys)
            if not row['name']:
                row['name'] = self.pick_name(names, row['y'], roster_names=roster_names)
            row['index'] = self.match_roster_index(row['name'], roster=roster)
        self.fill_row_indices(rows)
        roster_name_by_index = {entry.get('index'): entry.get('name') or '' for entry in roster
                                if entry.get('index') is not None}
        for row in rows:
            if not row['name'] and row.get('index') is not None:
                row['name'] = roster_name_by_index.get(row['index'], '')
        return rows

    def click_row(self, row):
        # 名字交给下面那行 left_click 日志，避免同一个动作打两遍
        self.click_relative(ROW_CLICK_X, row['y'] / self.height, after_sleep=0.4,
                            name=f'角色 {row["name"] or "?"}')

    def tap_start_game(self, wait_ready=2.5):
        """点底部「开始游戏」；按钮灰色说明选中的就是当前在线角色，关掉面板即可。

        刚点完角色行时按钮可能还被上一屏的灰色状态盖着，所以这里抓新帧轮询一小会儿再判断。
        """
        deadline = time.time() + wait_ready
        found = None
        gray = False
        while True:
            self.check_stop()
            if self.refresh_frame_safe(tries=2, interval=0.3, quiet=True):
                found = self.ocr_match('开始游戏', box=self.box_rel(START_GAME_ROI))
                if found is not None:
                    gray = self.is_gray_button(found)
                    if not gray:
                        break
            if time.time() >= deadline:
                break
            self.sleep(0.25)
        if found is None:
            self.log_warning('没找到「开始游戏」按钮')
            return False
        if gray:
            # 选中的就是当前在线角色，「开始游戏」是灰的，点了也不会切换
            self.log_info('选中的就是当前角色，无需切换')
            self.close_char_panel()
            return True
        self.click_found(found, '开始游戏', after_sleep=1.0)
        return True

    def wait_town(self, timeout=45):
        """等角色加载进城镇，并等城镇按钮真正渲染出来。"""
        started = time.time()
        deadline = started + timeout
        failures = 0
        while time.time() < deadline:
            self.check_stop()
            if not self.refresh_frame_safe(tries=1, quiet=True):
                failures += 1
                if failures == 1:
                    self.log_warning('抓取游戏画面失败，继续等待进入城镇…')
                self.sleep(0.5)
                continue
            failures = 0
            waited = time.time() - started
            if self.is_town():
                self.log_info(f'已进入城镇（等待 {waited:.0f}s）')
                remaining = min(max(timeout - waited, 10.0), 25.0)
                if not self.wait_town_ready(timeout=remaining):
                    self.log_warning('进入城镇后界面仍未渲染完成，继续尝试')
                return True
            self.sleep(0.5)
        self.log_warning('等待进入城镇超时')
        return False

    def scroll_rows(self):
        """在角色列表里往下滚动一屏。

        注意：面板左右两侧的 ``‹ ›`` 箭头切的是**列页签**（疲劳值/神秘商店 ↔ 复仇草原/吞噬之谷），
        不是角色分页；角色多的时候只能在列表里上下滑。
        """
        self.swipe_relative(0.5, SCROLL_FROM_Y, 0.5, SCROLL_TO_Y, duration=0.5, settle_time=1.0)
        return True

    @staticmethod
    def row_key(row):
        """跳过判定用的行标识：优先名单序号，其次昵称/状态原文。"""
        if row.get('index') is not None:
            return row['index']
        return row.get('name') or row.get('state') or ''

    def scroll_to_top(self, max_swipes=None):
        """先把角色列表滑到最上面。

        面板打开时经常正停在当前角色那一行，只往下扫会漏掉上方的角色。
        """
        if max_swipes is None:
            max_swipes = max(8, len(daily_state.load_roster() or []) + 2)
        previous = None
        for _ in range(max_swipes):
            self.check_stop()
            if not self.refresh_frame_safe(tries=1, quiet=True):
                self.sleep(0.4)
                continue
            rows = self.scan_rows()
            names = tuple(row['name'] for row in rows)
            if previous is not None and names == previous:
                return True
            previous = names
            self.swipe_relative(0.5, SCROLL_TO_Y, 0.5, SCROLL_FROM_Y, duration=0.5, settle_time=1.0)
        return True

    def shop_column_visible(self):
        """当前列页签上是否能看到「神秘商店」列。"""
        return self.ocr_match('神秘商店', box=self.box_rel(SHOP_HEADER_ROI)) is not None

    def ensure_shop_column(self, max_clicks=8):
        """切列页签，直到「神秘商店」列可见（列页签不对时「切换到可刷新角色」会找不到人）。"""
        for _ in range(max_clicks + 1):
            if not self.refresh_frame_safe(tries=2, interval=0.4, quiet=True):
                self.sleep(0.4)
                continue
            if self.shop_column_visible():
                return True
            self.click_relative(SHOP_PAGE_PREV[0], SHOP_PAGE_PREV[1], after_sleep=0.8,
                                name='切列页签')
        return self.refresh_frame_safe(tries=2, interval=0.4, quiet=True) and self.shop_column_visible()

    def wait_scan_rows(self, attempts=12, interval=0.4, stable=2):
        """等选角列表加载出来。

        面板刚打开时标题、按钮先出现，角色行可能还在加载；这时 OCR 一行都认不到，
        不能直接判定「没找到角色」，要轮询几秒等列表渲染完。角色行是一行行渲染的，
        第一次扫到非空结果时可能只有一两行（曾出现首屏只认到 1 行），所以还要等连续
        ``stable`` 次结果一致才算加载完成。
        """
        previous = None
        same = 0
        for attempt in range(attempts):
            if self.refresh_frame_safe(tries=1, quiet=True):
                rows = self.scan_rows()
                names = tuple((row.get('index'), row.get('name'), row.get('online')) for row in rows)
                if rows and names == previous:
                    same += 1
                    if same >= stable:
                        return rows
                else:
                    same = 1 if rows else 0
                    previous = names if rows else None
            if attempt < attempts - 1:
                self.sleep(interval)
        return []

    def find_next_refreshable(self, max_scrolls=8, exclude=None):
        """从头往下找第一个「可刷新」的行；``exclude`` 里 ``row_key()`` 命中的行跳过。"""
        excluded = {key for key in (exclude or ()) if key != ''}
        self.ensure_shop_column()
        self.scroll_to_top()
        previous = None
        for step in range(max_scrolls + 1):
            self.check_stop()
            if step == 0:
                rows = self.wait_scan_rows()
            else:
                if not self.refresh_frame_safe(tries=2, interval=0.4, quiet=True):
                    break
                rows = self.scan_rows()
            self.log_info(f'第 {step + 1} 屏识别到 {len(rows)} 行：'
                          + ', '.join(f'{row["name"] or "?"}={row["state"]}' for row in rows))
            for row in rows:
                if row['refreshable'] and self.row_key(row) not in excluded:
                    return row
            names = tuple(row['name'] for row in rows)
            if step == max_scrolls or (previous is not None and names == previous):
                break
            previous = names
            self.scroll_rows()
        return None

    def switch_character(self):
        """核心切换逻辑，供批量任务复用。返回是否切换成功。"""
        if not self.open_char_panel():
            return False
        row = self.find_next_refreshable()
        if row is None:
            self.log_info('没有「神秘商店可刷新」的角色了')
            return False
        if self.dry_run:
            self.log_info(f'演练模式：将切换到 {row["name"] or "下一个可刷新角色"}，跳过切换')
            return False
        self.click_row(row)
        if not self.tap_start_game():
            return False
        return self.wait_town()

    def run(self):
        self.ensure_game_ready()
        try:
            if self.is_char_panel():
                row = self.find_next_refreshable()
                if row is None:
                    self.log_info('没有可刷新的角色')
                    return True
                if self.dry_run:
                    self.log_info(f'演练模式：目标角色 {row["name"]}（{row["state"]}），跳过切换')
                    return True
                self.click_row(row)
                ok = self.tap_start_game() and self.wait_town()
            else:
                ok = self.switch_character()
            self.info_set('结果', '已切换角色' if ok else '未切换')
            return ok
        finally:
            self.finish()


class DnfBatchDailyTask(DnfSwitchCharacterTask):
    """批量-角色日常：按进度表从上往下，把每个角色今天还没完成的日常补齐。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '批量-角色日常'
        self.description = '按「角色进度」表的顺序逐个角色补齐今天还没完成的日常，已完成的直接跳过'
        self.icon = Icon.APPLICATION

    def sync_character_configs(self):
        """兼容旧调用：每个角色要跑哪些日常已经搬到「游戏 → 角色设置」页面。"""
        return None

    def all_daily_choices(self):
        """五项全开，用于角色没有单独勾选行时的兜底。"""
        return [(label, option, task_class, kind) for label, option, module, class_name, kind in DAILY_CHOICES
                if (task_class := self._task_class(module, class_name))]

    def daily_choices_for(self, index):
        """返回该角色勾选中的 ``(勾选名, 选项名, 任务类, 进度表类型)`` 列表。

        勾选结果由「游戏 → 角色设置」页面写入 ``configs/character_daily.json``；
        名单里没有这个角色、或没配置过时按「五项全开」处理。
        """
        selected = daily_state.daily_labels_for(index)
        return [(label, option, task_class, kind) for label, option, module, class_name, kind in DAILY_CHOICES
                if label in selected and (task_class := self._task_class(module, class_name))]

    def pending_choices_for(self, index, done=None):
        """该角色今天还没在进度表里打勾的日常（只算它在「角色设置」里勾选的项）。"""
        if done is None:
            done = daily_state.done_of(index)
        finished = {kind for kind, flag in zip(daily_state.KINDS, done) if flag}
        return [choice for choice in self.daily_choices_for(index) if choice[3] not in finished]

    def pending_targets(self):
        """按名单顺序列出还要跑的角色：``[{'index', 'name', 'choices'}]``。

        名单顺序就是进度表的行序；今天五项都已完成、或没勾选任何日常的角色不会出现在这里。
        """
        targets = []
        for character in daily_state.load_roster():
            index = int(character.get('index') or 0)
            choices = self.pending_choices_for(index)
            if choices:
                targets.append({'index': index,
                                'name': character.get('name') or '',
                                'choices': choices})
        return targets

    @staticmethod
    def _task_class(module_name, class_name):
        module = __import__(module_name, fromlist=[class_name])
        return getattr(module, class_name)

    # ------------------------------------------------------------------ 日常任务
    def find_roster_index(self, name):
        """把面板上的昵称对到名单里的序号（容忍 OCR 错字）。"""
        return self.match_roster_index(name)

    def run_daily_for_character(self, choices, index=None):
        """在一个角色上依次跑它勾选的日常，返回成功的任务数。"""
        done = 0
        # 批量任务在演练模式下，子任务也必须演练（否则 GUI 里只勾了批量的小勾也会真买东西）
        previous = os.environ.get('DNFM_DRY_RUN')
        try:
            if self.dry_run:
                os.environ['DNFM_DRY_RUN'] = '1'
            for label, _option, task_class, kind in choices:
                self.check_stop()
                self.log_info(f'--- 运行 {label}：{task_class.__name__} ---')
                try:
                    if self.run_child_task(task_class):
                        done += 1
                    else:
                        # 任务自己判定「没做成功」（例如没找到背包入口），不能算完成
                        self.log_warning(f'{label}（{task_class.__name__}）没有成功完成')
                        daily_state.mark_skipped(kind, '任务未成功完成', index=index)
                except TaskDisabledException:
                    # 用户点了停止：原样往上抛，不能被「单个任务失败」的兜底吞掉
                    raise
                except Exception as error:
                    self.log_error(f'{label}（{task_class.__name__}）失败：{error}')
                    daily_state.mark_skipped(kind, f'失败：{error}', index=index)
        finally:
            if self.dry_run:
                if previous is None:
                    os.environ.pop('DNFM_DRY_RUN', None)
                else:
                    os.environ['DNFM_DRY_RUN'] = previous
        return done

    # ------------------------------------------------------------------ 切换角色
    @staticmethod
    def _target_above(rows, index):
        """当前屏能认出的角色序号全都大于目标序号 → 目标还在屏幕上方。"""
        known = [row.get('index') for row in rows if row.get('index') is not None]
        return bool(known) and min(known) > index

    def _scan_down_for_character(self, rows, index, name, max_scrolls):
        """从当前屏往下找目标行；找不到返回 ``None``。"""
        key = self.name_key(name)
        previous = None
        screen = 1
        while True:
            self.check_stop()
            found = self._match_panel_row(rows, index, key)
            if found is not None:
                return found
            if not rows:
                return None
            names = tuple(row.get('name') or '' for row in rows)
            if names == previous:
                return None
            previous = names
            if screen > max_scrolls:
                return None
            self.log_info(f'第 {screen} 屏没有 {daily_state.format_character(index, name)}，往下滑')
            self.scroll_rows()
            if not self.refresh_frame_safe(tries=2, interval=0.4, quiet=True):
                self.sleep(0.4)
                if not self.refresh_frame_safe(tries=2, interval=0.4, quiet=True):
                    return None
            rows = self.scan_rows()
            screen += 1

    def scan_for_character(self, index, name, max_scrolls=None):
        """在选角面板里找名单序号 ``index`` 的那一行，找不到返回 ``None``。

        打开面板时当前在线角色在屏幕中间，目标通常就在可见区域，先直接匹配当前屏幕；
        如果当前屏能认出的序号全都比目标大，说明目标在上方，先滑到顶部再往下找；
        往下找完还没找到（目标行序号没认出来时），再滑回顶部兜底找一遍。
        """
        if max_scrolls is None:
            roster_size = max(len(daily_state.load_roster() or []), 1)
            max_scrolls = min(16, max(3, roster_size // 3 + 2))
        rows = self.wait_scan_rows()
        if not rows:
            self.log_warning('选角面板里没有识别到任何角色行（昵称列和神秘商店列都没认出来）')
            return None
        label = daily_state.format_character(index, name)
        started_at_top = False
        if self._target_above(rows, index):
            self.log_info(f'{label} 在当前屏幕上方的角色里，先滑到顶部')
            self.scroll_to_top()
            started_at_top = True
            rows = self.wait_scan_rows()
        found = self._scan_down_for_character(rows, index, name, max_scrolls)
        if found is not None:
            return found
        if started_at_top:
            return None
        self.log_info(f'当前屏往下没找到 {label}，滑到顶部再找一遍')
        self.scroll_to_top()
        rows = self.wait_scan_rows()
        return self._scan_down_for_character(rows, index, name, max_scrolls)

    @staticmethod
    def _match_panel_row(rows, index, key):
        """在已识别的面板行里找目标：优先名单序号，其次昵称原文（去 OCR 噪声后）相同。"""
        for row in rows:
            if row.get('index') == index:
                return row
        if key:
            for row in rows:
                if DnfSwitchCharacterTask.name_key(row.get('name')) == key:
                    return row
        return None

    def switch_to_character(self, target):
        """切到进度表上的这个角色：开面板 → 找到它那一行 → 开始游戏 → 等进城镇。"""
        index, name = target['index'], target['name']
        label = daily_state.format_character(index, name)
        if not self.open_char_panel():
            return False
        row = self.scan_for_character(index, name)
        if row is None:
            # 面板可能还停在上次滑到的位置，关掉重开再从头找一遍
            self.close_char_panel()
            if not self.open_char_panel():
                return False
            row = self.scan_for_character(index, name)
        if row is None:
            self.log_warning(f'选角面板里没找到 {label}，跳过这个角色')
            return False
        self.log_info(f'切换到 {label}（面板 {row.get("name") or "?"}={row.get("state") or "?"}）')
        if row.get('online'):
            self.log_info(f'{label} 已是当前在线角色，无需切换')
            self.close_char_panel()
            return self.wait_town_ready(timeout=10)
        self.click_row(row)
        if not self.tap_start_game():
            return False
        return self.wait_town()

    # ------------------------------------------------------------------ 主流程
    def run(self):
        self.ensure_game_ready()
        self._game_ready_verified = False
        processed = 0
        skipped = []
        try:
            targets = self.pending_targets()
            if not targets:
                reason = '进度表里今天的日常都已经完成，不用再跑'
                self.log_info(reason)
                self.info_set('结果', reason)
                return True
            self.log_info(f'按进度表顺序，还有 {len(targets)} 个角色要补：'
                          + '、'.join(daily_state.format_character(item['index'], item['name'])
                                     for item in targets))
            switch_failures = 0
            for target in targets:
                self.check_stop()
                index, name = target['index'], target['name']
                label = daily_state.format_character(index, name)
                labels = [choice[0] for choice in target['choices']]
                chosen = len(self.daily_choices_for(index))
                if len(target['choices']) < chosen:
                    self.log_info(f'{label} 已完成 {chosen - len(target["choices"])} 项，这次只补 {labels}')
                if self.dry_run and os.environ.get('DNFM_DRY_SWITCH') != '1':
                    self.log_info(f'演练模式：{label} 要跑 {labels}，跳过切换与日常'
                                  '（设 DNFM_DRY_SWITCH=1 可连切换一起演练）')
                    continue
                if not self.switch_to_character(target):
                    self._game_ready_verified = False
                    switch_failures += 1
                    self.log_warning(f'切不到 {label}，先跳过（下次再跑会接着补）')
                    skipped.append(label)
                    if switch_failures >= 2:
                        self.log_warning('连续两个角色都切不过去，判定界面异常，本轮中止'
                                         '（先把游戏切回城镇再重跑）')
                        for rest in targets[targets.index(target) + 1:]:
                            skipped.append(daily_state.format_character(rest['index'], rest['name']))
                        break
                    continue
                switch_failures = 0
                self._game_ready_verified = True
                daily_state.set_current_index(index)
                processed += 1
                self.log_info(f'===== [{processed}] {label} 开始跑日常：{labels} =====')
                count = self.run_daily_for_character(target['choices'], index=index)
                self.log_info(f'===== [{processed}] {label} 完成 {count}/{len(target["choices"])} 项 =====')
            reason = f'批量日常结束（跑了 {processed} 个角色'
            if skipped:
                reason += f'，切不到的 {len(skipped)} 个：{"、".join(skipped)}'
            reason += '）'
            if self.dry_run and os.environ.get('DNFM_DRY_SWITCH') != '1':
                reason = f'演练模式：按进度表还要跑 {len(targets)} 个角色，没有真的切换和执行'
            self.info_set('结果', reason)
            self.log_info(reason)
            return True
        except TaskDisabledException:
            reason = f'已停止（已跑 {processed} 个角色）'
            self.info_set('结果', reason)
            self.log_info(reason)
            raise
        finally:
            daily_state.write_progress_markdown()
            self.finish()

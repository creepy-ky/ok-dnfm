"""刷图-自动刷本：城镇「委托」→ 每日玩法 → 勇地下城 → 能源熔炉-普通 → 循环刷本。

MAA 版没有对应的刷图管线（``resource/base/pipeline`` 里只有 char/chat/dismantle/mail/
mystic_shop/shop 六个），所以这个任务是**全新实现**，界面坐标全部来自本仓库 1920x1080
实机截图，模板统一按 1360x762 命名放进 ``assets/templates``。

界面链（2026-12-10 实测）：

1. 城镇右侧「委托」按钮（相对 0.954 / 0.644，带红点）→ 打开「委托」面板；
2. 「委托」面板左侧页签：每日玩法 / 每周玩法 / 特殊玩法 / 团队模式 / 世界领主，
   **每日玩法是默认页**，日常地下城里有一张「勇地下城」卡片
   （副标题「每日无入场次数限制（需消耗疲劳值）」）；
3. 点卡片进「选择地下城」：左侧是可滚动的副本列表，右侧是入场等级 / **疲劳值 x/100**
   / 主要奖励，底部是难度切换 ``‹ 普通 ›``，右下是 ``组队`` ``入场``；
4. 疲劳 0 时「入场」置灰——这是判断能不能进的最终依据（疲劳读数读不到时也靠它）。

战斗没有自动战斗，只能脚本操作：**按「开发 → 游戏按键」里绑的方向键 / 技能键发按键**
（默认方向键 ↑↓←→，技能 Q W E R T X C / A S D F G B V），普通攻击默认 X，用来补刀和
收掉落；没绑键或认不出键名时退回「推摇杆 + 点屏幕技能位」。掉落三管齐下：识别「拾取」
提示直接点、点角色周围地面（点击拾取）、再补一发普攻。战斗用「帧驱动」的小节拍循环
（约 0.5s 一拍），而不是长按或固定 sleep，这样结算界面一出现就能立刻跳出。
"""

import re
import time

from ok import Icon

from src.dnf import game_keys
from src.dnf.androws import display_for_input
from src.tasks.DnfBaseTask import DnfBaseTask

# ---------------------------------------------------------------- 相对坐标（1920x1080 实测）
#: 城镇右侧「委托」入口
COMMISSION_ENTRY_ROI = (0.86, 0.55, 0.14, 0.20)
#: 委托面板左侧页签
COMMISSION_TABS_ROI = (0.0, 0.09, 0.15, 0.55)
#: 委托面板右侧内容（「勇地下城」卡片所在）
DUNGEON_GROUP_ROI = (0.16, 0.38, 0.80, 0.25)
#: 选择地下城：左侧副本列表
DUNGEON_LIST_ROI = (0.0, 0.08, 0.25, 0.78)
#: 选择地下城：右侧信息区（副本标题）
DUNGEON_INFO_TITLE_ROI = (0.62, 0.08, 0.38, 0.14)
#: 选择地下城：右侧「疲劳值 x/100」
FATIGUE_ROI = (0.62, 0.26, 0.38, 0.11)
#: 选择地下城：底部难度 ``‹ 普通 ›``
DIFFICULTY_ROI = (0.60, 0.80, 0.26, 0.09)
DIFFICULTY_PREV_XY = (0.638, 0.834)
DIFFICULTY_NEXT_XY = (0.787, 0.834)
#: 右下角「入场」按钮
ENTER_BTN_ROI = (0.83, 0.91, 0.16, 0.08)
#: 「疲劳值燃烧」开关上「关」「开」两格的相对位置（选择地下城界面右上角）
BURN_OFF_XY = (0.945, 0.068)
BURN_ON_XY = (0.981, 0.068)
#: 取样的半边长（按 1080p 标定，运行时按画面高度缩放）
BURN_PATCH_HALF = 18
#: 选中那格的背景亮得多（实测 关=91/开=29），用比值判断，避免整体明暗变化误判
BURN_ON_RATIO = 1.25


def burn_is_on(off_mean, on_mean, ratio=BURN_ON_RATIO):
    """按两格背景亮度判断「疲劳值燃烧」当前是不是开着。"""
    return on_mean > off_mean * ratio


#: 任务设置页的默认值与说明（放到模块级，方便单元测试直接断言）
DEFAULT_CONFIG = {
    '疲劳值燃烧': True,
    '保留疲劳': 10,
    '目标副本': '能源熔炉',
    '难度': '普通',
    '最多刷几次': 0,
    '单图超时（秒）': 180,
    '卡死判定（秒）': 20,
    '技能冷却(秒)': 8,
}
DEFAULT_CONFIG_DESCRIPTION = {
    '疲劳值燃烧': '进副本前把游戏右上角的「疲劳值燃烧」调成这个状态（开启＝疲劳消耗翻倍）',
    '保留疲劳': '剩余疲劳 ≤ 这个值就停。燃烧疲劳要至少 10 点才能开，所以默认留 10',
    '目标副本': '要刷的副本名（左侧列表里显示的名字，默认能源熔炉）',
    '难度': '副本难度：普通 / 冒险 / 勇士',
    '最多刷几次': '最多刷几次；0 = 只受疲劳限制，刷到入场按钮变灰为止',
    '单图超时（秒）': '单张图最长耗时（秒），超时按失败处理并尝试退出副本',
    '卡死判定（秒）': '画面连续多少秒没有变化就判定卡住，尝试脱困',
    '技能冷却(秒)': '技能按下后大约多少秒不能再用；冷却中的技能会被跳过，避免空放',
}
#: 城镇左上角疲劳读数
TOWN_FATIGUE_ROI = (0.05, 0.05, 0.16, 0.07)

# ---------------------------------------------------------------- 战斗界面
#: 左下摇杆（取自 1360x762 实机截图，中心 ≈ (105, 690)）
JOYSTICK_ROI = (0.02, 0.70, 0.26, 0.28)
JOYSTICK_CENTER = (0.077, 0.906)
#: 右下技能簇：实测 Q/W/E/R/T (x≈0.38–0.54, y≈0.89) 与 A/S/D/F/G/B (y≈0.97) 两排
SKILL_KEYS = (
    (0.382, 0.892),  # Q
    (0.422, 0.890),  # W
    (0.456, 0.890),  # E
    (0.511, 0.899),  # R
    (0.541, 0.895),  # T
    (0.538, 0.974),  # G（大招 / 觉醒）
    (0.578, 0.976),  # B
    (0.422, 0.970),  # S
)
#: 药水：红球（生命）与蓝球（魔法），血少了先吃药再打
POTION_HP_XY = (0.324, 0.953)
POTION_MP_XY = (0.701, 0.894)
#: 普通攻击（X）：清怪补刀与拾取掉落都靠它
ATTACK_XY = (0.585, 0.904)
#: 走位方向对应的「游戏按键」绑定 id
DIRECTION_IDS = ('up', 'right', 'down', 'left')
#: 技能循环用的绑定 id：技能面板里带字母的那些（Q W E R T C / A S D F G B V）
SKILL_BINDING_IDS = tuple('skill_%d' % index for index in (8, 9, 10, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21))
#: 普通攻击的绑定 id：「技能键设置」第二排第 6 个，默认就是 X
ATTACK_BINDING_ID = 'skill_13'
#: 点地移动 / 点地拾取的撒点（相对坐标，围绕角色中心）
TAP_MOVE_POINTS = (
    (0.62, 0.55), (0.38, 0.55), (0.50, 0.38),
    (0.50, 0.70), (0.68, 0.68), (0.32, 0.68),
)
#: 结算界面特征文字
RESULT_ROI = (0.18, 0.28, 0.64, 0.55)
RESULT_TEXTS = ('再次挑战', '返回城镇', '通关', '结算')
#: 复活弹窗
REVIVE_ROI = (0.22, 0.26, 0.56, 0.50)
REVIVE_TEXTS = ('复活', '复活币')
#: 「拾取」提示（有就点，没有说明走过去就自动捡）
PICKUP_ROI = (0.35, 0.45, 0.30, 0.30)
PICKUP_TEXTS = ('拾取', '捡起')
#: 战斗界面右上角的「复活币次数」
BATTLE_HINT_ROI = (0.70, 0.00, 0.30, 0.06)
BATTLE_HINTS = ('复活币', '无法控制', '组合体')

#: ``0/100`` 这类疲劳读数
COUNTER_RE = re.compile(r'(\d+)\s*/\s*(\d+)')
#: 单个技能最多连续点几下（避免长 CD 时狂点）
SKILL_BURST = 2


class DnfDungeonFarmTask(DnfBaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = '刷图-自动刷本'
        self.description = '委托→每日玩法→勇地下城→能源熔炉-普通，循环刷到疲劳为 0'
        self.icon = Icon.UPDATE
        #: 从「任务」列表里藏起来，只在「刷图-自动刷本」页上跑
        self.visible = False
        self.default_config.update(DEFAULT_CONFIG)
        self.config_description.update(DEFAULT_CONFIG_DESCRIPTION)
        #: 战斗节拍状态（每次进图重置）
        self._battle_state = None

    # ---------------------------------------------------------------- 基础读数
    @staticmethod
    def _split_counter(text):
        """从 ``'疲劳值 12/100'`` 里解析 ``(12, 100)``，读不到返回 ``(None, None)``。"""
        found = COUNTER_RE.search((text or '').replace(' ', ''))
        if not found:
            return None, None
        return int(found.group(1)), int(found.group(2))

    def _texts_in(self, roi, name=None):
        """一次 OCR 拿到某区域的所有文字，返回 ``[(文本, Box), ...]``。"""
        try:
            return self.ocr_texts(roi, name=name)
        except Exception:  # pragma: no cover - OCR 异常不该让任务直接崩
            return []

    def _find_text(self, roi, needles, name=None):
        """在区域里找包含任一关键词的文本，返回 ``(文本, Box)`` 或 ``None``。"""
        for text, box in self._texts_in(roi, name=name):
            for needle in needles:
                if needle and needle in text:
                    return text, box
        return None

    def _has_text(self, roi, needles, name=None):
        return self._find_text(roi, needles, name=name) is not None

    def _burn_patch_mean(self, cx_rel, cy_rel):
        """取「关」「开」两格中心的背景平均亮度（不用 OCR，纯像素）。"""
        image = self.frame
        if image is None:
            return 0.0
        height, width = image.shape[:2]
        half = max(8, int(BURN_PATCH_HALF * height / 1080))
        cx, cy = int(cx_rel * width), int(cy_rel * height)
        patch = image[max(cy - half, 0):cy + half, max(cx - half, 0):cx + half]
        if patch.size == 0:
            return 0.0
        return float(patch.mean())

    def burn_enabled(self):
        """游戏里「疲劳值燃烧」当前是否开启。"""
        return burn_is_on(self._burn_patch_mean(*BURN_OFF_XY),
                          self._burn_patch_mean(*BURN_ON_XY))

    def burn_setting(self):
        """任务设置里的「疲劳值燃烧」开关，默认开。"""
        return bool(self.config_value('疲劳值燃烧', True))

    def ensure_burn_toggle(self, enabled):
        """把游戏里的「疲劳值燃烧」开关调成设置里的状态；调不动只告警，不挡刷图。"""
        self.next_frame()
        current = self.burn_enabled()
        self.log_info(f'疲劳值燃烧：当前 {"开" if current else "关"}，'
                      f'目标 {"开" if enabled else "关"}')
        if current == enabled:
            return True
        self.click_relative(*(BURN_ON_XY if enabled else BURN_OFF_XY),
                            after_sleep=0.9,
                            name=f'疲劳值燃烧-{"开" if enabled else "关"}')
        self.next_frame()
        # 有的版本切换会弹确认框
        confirm = self.ocr_match(('确认', '确定'), box=self.box_rel((0.28, 0.52, 0.44, 0.22)))
        if confirm is not None:
            self.click_found(confirm, label='确认开启疲劳值燃烧', after_sleep=0.8)
            self.next_frame()
        if self.burn_enabled() != enabled:
            self.log_warning('疲劳值燃烧开关没切过来（可能点偏或需要手动开），继续按现有状态刷')
            return False
        return True

    def _find_tpl_safe(self, name, roi, threshold=0.62):
        """模板匹配，但模板还没做进 coco_annotations 时安静地返回 None（退回 OCR）。

        这几个模板（委托入口、勇地下城卡片、入场按钮）是后补的，先跑 OCR 兜底，
        等 ``tests/build_templates.py`` 把它们生成出来再自动用上。
        """
        try:
            return self.find_tpl(name, box=self.box_rel(roi, pad=0.01), threshold=threshold)
        except Exception:  # pragma: no cover - 缺模板不该让任务直接崩
            return None

    def read_fatigue(self, where='town'):
        """读疲劳值 ``(当前, 上限)``；读不到返回 ``(None, None)``。"""
        roi = FATIGUE_ROI if where == 'dungeon' else TOWN_FATIGUE_ROI
        for text, _box in self._texts_in(roi, name='疲劳值'):
            current, total = self._split_counter(text)
            if current is not None and total:
                return current, total
        return None, None

    # ---------------------------------------------------------------- 界面判断
    def is_commission_panel(self):
        """是否在「委托」面板（标题 + 左侧页签）。"""
        if self.is_town():
            return False
        if not self._has_text((0.0, 0.0, 0.22, 0.10), ('委托',), name='委托标题'):
            return False
        return self._has_text(COMMISSION_TABS_ROI, ('每日玩法', '每周玩法'), name='委托页签')

    def is_dungeon_select(self):
        """是否在「选择地下城」界面。"""
        return self._has_text((0.0, 0.0, 0.30, 0.10), ('选择地下城',), name='选择地下城')

    def in_battle(self):
        """是否在副本战斗中（右上角复活币 / 中部「无法控制」等特征）。"""
        if self.is_town() or self.is_dungeon_select():
            return False
        return self._has_text(BATTLE_HINT_ROI, BATTLE_HINTS, name='战斗特征')

    def is_result(self):
        """是否出现结算界面。"""
        return self._has_text(RESULT_ROI, RESULT_TEXTS, name='结算')

    def is_revive_dialog(self):
        return self._has_text(REVIVE_ROI, REVIVE_TEXTS, name='复活弹窗')

    def enter_button(self):
        """右下角「入场」按钮。"""
        found = self._find_tpl_safe('enter_btn', ENTER_BTN_ROI, threshold=0.70)
        if found is not None:
            return found
        return self.ocr_match('入场', box=self.box_rel(ENTER_BTN_ROI, name='入场'))

    def enter_enabled(self):
        """入场按钮是否可点（置灰说明疲劳不够或条件不满足）。

        先用疲劳读数兜底判断；读数拿不到时退回「按钮底色是不是金色」：
        金色按钮饱和度明显高于灰掉的按钮。
        """
        current, _total = self.read_fatigue('dungeon')
        if current is not None:
            return current > 0
        found = self.enter_button()
        if found is None:
            return False
        return self._looks_enabled(found)

    def _looks_enabled(self, box):
        """按按钮底色饱和度猜「亮 / 灰」。"""
        try:
            import cv2

            frame = self.frame
            if frame is None:
                return True
            height, width = frame.shape[:2]
            x1 = max(int((box.x + box.width * 0.25)), 0)
            y1 = max(int((box.y + box.height * 0.30)), 0)
            x2 = min(int((box.x + box.width * 0.75)), width - 1)
            y2 = min(int((box.y + box.height * 0.80)), height - 1)
            if x2 <= x1 or y2 <= y1:
                return True
            crop = frame[y1:y2, x1:x2]
            hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
            return float(hsv[:, :, 1].mean()) > 60.0
        except Exception:  # pragma: no cover - 取不到帧时不要误判成「不可点」
            return True

    # ---------------------------------------------------------------- 导航
    def open_commission(self):
        """城镇 → 「委托」面板。"""
        if self.is_commission_panel():
            return True
        found = self._find_tpl_safe('commission_entry', COMMISSION_ENTRY_ROI)
        if found is None:
            found = self.ocr_match('委托', box=self.box_rel(COMMISSION_ENTRY_ROI, name='委托'))
        if found is None:
            self.log_warning('没找到城镇右侧的「委托」按钮')
            return False
        self.click_found(found, '委托', after_sleep=1.0)
        return self.wait_for(self.is_commission_panel, timeout=4.0) is not None

    def open_daily_tab(self):
        """委托面板 → 「每日玩法」页签（默认页，已经在就不点）。"""
        if not self.is_commission_panel():
            return False
        tab = self._find_text(COMMISSION_TABS_ROI, ('每日玩法',), name='每日玩法')
        if tab is None:
            self.log_warning('委托面板里没找到「每日玩法」页签')
            return False
        self.click_found(tab[1], '每日玩法', after_sleep=0.8)
        return True

    def open_dungeon_group(self):
        """点「勇地下城」卡片，进入「选择地下城」。"""
        if self.is_dungeon_select():
            return True
        found = self._find_tpl_safe('yong_dungeon_card', DUNGEON_GROUP_ROI)
        if found is not None:
            self.click_found(found, '勇地下城', after_sleep=1.6)
            if self.wait_for(self.is_dungeon_select, timeout=5.0) is not None:
                return True
        match = self._find_text(DUNGEON_GROUP_ROI, ('勇地下城', '勇士地下城'), name='勇地下城')
        if match is None:
            self.log_warning('委托面板里没找到「勇地下城」卡片')
            return False
        self.click_found(match[1], '勇地下城', after_sleep=1.6)
        return self.wait_for(self.is_dungeon_select, timeout=5.0) is not None

    def _selected_dungeon_title(self):
        """右侧信息区里的副本标题，用来确认「点中的就是目标副本」。"""
        texts = [text for text, _box in self._texts_in(DUNGEON_INFO_TITLE_ROI, name='副本标题')]
        return ''.join(texts)

    def _scroll_dungeon_list(self):
        """在左侧列表里往上滑一屏，露出下面的副本。"""
        width, height = self.frame_size()
        x = int(width * 0.12)
        from_y = int(height * 0.72)
        to_y = int(height * 0.26)
        self.swipe(x, from_y, x, to_y, duration=0.45, after_sleep=0.6)
        return True

    def select_dungeon(self, name, max_scrolls=6):
        """在「选择地下城」里选中目标副本，并确认右侧标题已切换。"""
        target = (name or '').strip()
        if not target:
            return False
        for attempt in range(max_scrolls + 1):
            self.check_stop()
            match = self._find_text(DUNGEON_LIST_ROI, (target,), name='副本列表')
            if match is not None:
                self.click_found(match[1], f'副本 {target}', after_sleep=1.2)
                title = self._selected_dungeon_title()
                if target in title:
                    self.log_info(f'已选中副本「{title}」')
                    return True
                self.log_warning(f'点了「{target}」但右侧标题是「{title}」，重试')
            if attempt < max_scrolls:
                self._scroll_dungeon_list()
        self.log_warning(f'没能在列表里找到副本「{target}」')
        return False

    def current_difficulty(self):
        """底部难度文字（普通 / 冒险 / 勇士）。"""
        texts = [text for text, _box in self._texts_in(DIFFICULTY_ROI, name='难度')]
        return ''.join(texts)

    def select_difficulty(self, name, max_tries=4):
        """按底部的 ``‹ 难度 ›`` 把难度切到目标值。"""
        target = (name or '').strip()
        if not target:
            return True
        for _ in range(max_tries):
            self.check_stop()
            text = self.current_difficulty()
            if target in text:
                return True
            self.click_relative(*DIFFICULTY_PREV_XY, after_sleep=0.8)
            if target in self.current_difficulty():
                return True
            self.click_relative(*DIFFICULTY_NEXT_XY, after_sleep=0.8)
        self.log_warning(f'难度没能切到「{target}」（当前读到「{self.current_difficulty()}」）')
        return False

    def tap_enter(self):
        """点「入场」。返回 ``'ok'`` / ``'disabled'`` / ``'missing'``。"""
        found = self.enter_button()
        if found is None:
            return 'missing'
        if not self.enter_enabled():
            return 'disabled'
        self.click_found(found, '入场', after_sleep=1.6)
        return 'ok'

    # ---------------------------------------------------------------- 战斗
    def _frame_signature(self):
        """画面指纹：抽样后求均值，用来判断「卡住不动」。"""
        try:
            frame = self.frame
            if frame is None:
                return None
            small = frame[::24, ::24]
            return float(small.mean())
        except Exception:  # pragma: no cover
            return None

    def _battle_state_init(self):
        self._battle_state = {
            'tick': 0,
            'skill_index': 0,
            'pickup_index': 0,
            'direction': 0,
            'last_signature': None,
            'last_change_at': time.time(),
            'revives': 0,
            'stuck_count': 0,
            #: 技能冷却表 {binding_key_id: 冷却结束时间}，冷却中的技能不再空按
            'cooldowns': {},
            #: 摇杆推不动时改成点地移动（见 _escape_stuck）
            'tap_move': False,
        }

    def _keycode(self, key_id):
        """查「游戏按键」里某个绑定对应的 keycode；没绑或认不出返回 None。"""
        try:
            return game_keys.binding_keycode(key_id)
        except Exception:  # pragma: no cover - 读配置失败就退回点屏幕
            return None

    def _send_keycode(self, code, after_sleep=0.05):
        self.adb_shell(f'input -d {display_for_input()} keyevent {int(code)}')
        if after_sleep:
            self.sleep(after_sleep)

    def _attack(self, times=1, after_sleep=0.12):
        """普通攻击：优先按绑定的 X 键，没绑才去点屏幕上的 X。"""
        code = self._keycode(ATTACK_BINDING_ID)
        for _ in range(max(int(times), 1)):
            if code is not None:
                self._send_keycode(code, 0)
                self.sleep(after_sleep)
            else:
                self.click_relative(ATTACK_XY[0], ATTACK_XY[1], after_sleep=after_sleep,
                                    name='普通攻击')

    def _tap_move(self, point, after_sleep=0.35):
        """点地面走过去（摇杆不可用时的备用移动方式）。"""
        self.click_relative(point[0], point[1], after_sleep=after_sleep, name='点地移动')

    def _move(self, direction):
        """推进一段：优先按绑定的方向键，其次推摇杆，最后点地。"""
        state = self._battle_state
        if state.get('tap_move'):
            point = TAP_MOVE_POINTS[state['pickup_index'] % len(TAP_MOVE_POINTS)]
            state['pickup_index'] += 1
            self._tap_move(point, after_sleep=0.5)
            return
        keycode = self._keycode(DIRECTION_IDS[direction % len(DIRECTION_IDS)])
        if keycode is not None:
            for _ in range(3):
                self._send_keycode(keycode, 0.09)
            return
        width, height = self.frame_size()
        cx = int(width * JOYSTICK_CENTER[0])
        cy = int(height * JOYSTICK_CENTER[1])
        radius = int(min(width, height) * 0.09)
        offsets = ((0, -1), (1, 0), (0, 1), (-1, 0))
        dx, dy = offsets[direction % len(offsets)]
        self.swipe(cx, cy, cx + dx * radius, cy + dy * radius, duration=0.45, after_sleep=0.05)

    def _skill_cooldown_seconds(self):
        """技能冷却秒数（读「技能冷却(秒)」配置），读不到就用 8 秒。"""
        try:
            value = self.config_value('技能冷却(秒)', 8)
        except Exception:  # pragma: no cover - 配置缺失时兜底
            return 8.0
        try:
            return max(float(value or 8), 1.0)
        except (TypeError, ValueError):  # pragma: no cover - 配置被写成非数字
            return 8.0

    def _cast_skill(self):
        """放技能：轮着按绑定的技能键，但跳过还在冷却的（冷却里再按只会空放）。"""
        state = self._battle_state
        cooldowns = state.setdefault('cooldowns', {})
        now = time.time()
        total = len(SKILL_BINDING_IDS)
        key_id = None
        for step in range(total):
            candidate = SKILL_BINDING_IDS[(state['skill_index'] + step) % total]
            if now >= cooldowns.get(candidate, 0.0):
                key_id = candidate
                state['skill_index'] = (state['skill_index'] + step + 1) % total
                break
        if key_id is None:
            # 全部在冷却：这一拍就交给普通攻击，不空按技能
            return
        cooldowns[key_id] = now + self._skill_cooldown_seconds()
        code = self._keycode(key_id)
        if code is not None:
            self._send_keycode(code, 0.08)
            return
        point = SKILL_KEYS[state['skill_index'] % len(SKILL_KEYS)]
        self.click_relative(point[0], point[1], after_sleep=0.08)

    def _try_pickup(self):
        """拾取掉落：有「拾取」提示就点它；否则对着角色周围点地 + 补普攻。"""
        match = self._find_text(PICKUP_ROI, PICKUP_TEXTS, name='拾取')
        if match is not None:
            self.click_found(match[1], '拾取', after_sleep=0.2)
            return True
        state = self._battle_state
        point = TAP_MOVE_POINTS[state['pickup_index'] % len(TAP_MOVE_POINTS)]
        state['pickup_index'] += 1
        self._tap_move(point, after_sleep=0.3)
        self._attack(1, after_sleep=0.1)
        return False

    def battle_loop(self, timeout):
        """帧驱动的战斗循环，直到结算 / 超时。返回 ``'result'`` / ``'timeout'`` / ``'revive_fail'``。"""
        self._battle_state_init()
        deadline = time.time() + max(float(timeout), 10.0)
        stuck_seconds = float(self.config_value('卡死判定（秒）', 20) or 20)
        while time.time() < deadline:
            self.check_stop()
            self.next_frame()
            if self.is_result():
                return 'result'
            if self.is_revive_dialog():
                if self._battle_state['revives'] >= 1:
                    self.log_warning('又一次弹复活框，按失败退出副本')
                    return 'revive_fail'
                self._battle_state['revives'] += 1
                self.log_info('复活弹窗：点「复活」')
                match = self._find_text(REVIVE_ROI, ('复活',), name='复活')
                if match is not None:
                    self.click_found(match[1], '复活', after_sleep=1.5)
                continue

            signature = self._frame_signature()
            state = self._battle_state
            if signature is not None and signature != state['last_signature']:
                state['last_signature'] = signature
                state['last_change_at'] = time.time()
            elif time.time() - state['last_change_at'] > stuck_seconds:
                self.log_warning(f'画面 {round(stuck_seconds)}s 没变化，尝试脱困')
                self._escape_stuck()
                state['last_change_at'] = time.time()

            state['tick'] += 1
            # 每 6 拍换一次推进方向，避免一直往同一个方向顶墙
            if state['tick'] % 6 == 1:
                state['direction'] += 1
            self._move(state['direction'])
            for _ in range(SKILL_BURST):
                self._cast_skill()
            # 技能间隙补一发普通攻击（X）：清怪补刀、走过掉落也能收
            self._attack(1, after_sleep=0.06)
            if state['tick'] % 4 == 0:
                self._try_pickup()
        return 'timeout'

    def _escape_stuck(self):
        """卡住时的脱困动作。

        第 1 轮只按技能 + 摇杆四向：副本里按返回键会弹出暂停菜单，点不好反而更卡；
        连续第 2 次卡住才按返回，并立刻把可能出现的暂停菜单点掉「继续」。
        """
        state = self._battle_state
        state['stuck_count'] = state.get('stuck_count', 0) + 1
        for point in SKILL_KEYS:
            self.click_relative(point[0], point[1], after_sleep=0.08)
        self._attack(2, after_sleep=0.1)
        for direction in range(4):
            self._move(direction)
        # 推了四向还没动静，多半是摇杆坐标不对：改成点地移动继续刷
        if not state.get('tap_move'):
            state['tap_move'] = True
            self.log_info('摇杆推不动，改用点地移动')
            for point in TAP_MOVE_POINTS[:3]:
                self._tap_move(point, after_sleep=0.4)
        if state['stuck_count'] >= 2:
            self.press_back()
            self.sleep(0.8)
            resume = self._find_text((0.28, 0.28, 0.44, 0.48), ('继续', '取消'), name='暂停菜单')
            if resume is not None:
                self.click_found(resume[1], '继续', after_sleep=0.8)

    def _finish_run(self, name):
        """结算界面：优先「再次挑战」，否则回城。返回 ``'again'`` / ``'town'`` / ``'unknown'``。"""
        width, height = self.frame_size()
        for text, box in self._texts_in(RESULT_ROI, name='结算按钮'):
            if '再次挑战' in text:
                self.click_found(box, '再次挑战', after_sleep=2.0)
                return 'again'
        match = self._find_text(RESULT_ROI, ('返回城镇', '返回'), name='返回城镇')
        if match is not None:
            self.click_found(match[1], '返回城镇', after_sleep=2.0)
            return 'town'
        self.log_warning(f'结算界面没找到按钮（截图 {name}）')
        return 'unknown'

    # ---------------------------------------------------------------- 主流程
    def run(self):
        self.log_info('刷图-自动刷本：准备进入副本')
        self.ensure_game_ready()
        town_fatigue, town_fatigue_total = self.read_fatigue('town')
        if town_fatigue == 0:
            self.log_info('城镇疲劳读数为 0，今天不刷了')
            self.info_set('结果', '疲劳为 0，未刷图')
            return True

        runs = 0
        max_runs = int(self.config_value('最多刷几次', 0) or 0)
        reserve = int(self.config_value('保留疲劳', 10) or 0)
        target = self.config_value('目标副本', '能源熔炉') or '能源熔炉'
        difficulty = self.config_value('难度', '普通') or '普通'
        timeout = self.config_value('单图超时（秒）', 180) or 180
        #: 已经点过「再次挑战」，下一轮直接等战斗界面，不用再去城镇导航
        entering = False

        while True:
            self.check_stop()
            if max_runs and runs >= max_runs:
                self.log_info(f'已达到配置上限 {max_runs} 次，停止')
                break
            if not entering:
                if not self.is_dungeon_select():
                    if not self.open_commission() or not self.open_daily_tab() \
                            or not self.open_dungeon_group():
                        self.log_warning('没能回到「选择地下城」界面')
                        break
                if not self.select_dungeon(target):
                    break
                self.select_difficulty(difficulty)
                current, total = self.read_fatigue('dungeon')
                if current == 0:
                    self.log_info(f'疲劳 0/{total}，刷图结束')
                    break
                if current <= reserve:
                    self.log_info(f'疲劳 {current}/{total}，已到保留线 {reserve}，刷图结束')
                    break
                if not self.enter_enabled():
                    self.log_info('入场按钮不可点（疲劳不足？），刷图结束')
                    break
                self.ensure_burn_toggle(self.burn_setting())
                if self.dry_run:
                    self.log_info('演练模式：停在「选择地下城」，不点入场')
                    break
                result = self.tap_enter()
                if result != 'ok':
                    self.log_warning(f'入场失败（{result}），刷图结束')
                    break
                self.log_info(f'第 {runs + 1} 次进图（疲劳 {current}/{total}）')
            if self.wait_for(self.in_battle, timeout=15.0) is None:
                self.log_warning('没进到战斗界面，按失败处理')
                self.ensure_return_to_town()
                break
            entering = False
            runs += 1
            outcome = self.battle_loop(timeout)
            self.screenshot(f'刷图-第{runs}次-{outcome}')
            if outcome != 'result':
                self.log_warning(f'本次战斗异常结束（{outcome}），回城')
                self.ensure_return_to_town()
                if outcome == 'revive_fail':
                    break
                continue
            action = self._finish_run(f'刷图-第{runs}次-结算')
            if action == 'again':
                entering = True
                continue
            self.ensure_return_to_town()
            if action == 'unknown':
                break

        self.ensure_return_to_town()
        current, total = self.read_fatigue('town')
        summary = f'刷了 {runs} 次' + (f'，剩余疲劳 {current}/{total}' if current is not None else '')
        self.log_info(summary)
        self.info_set('结果', summary)
        return True

"""游戏内按键绑定（方向键 + 技能键）。

对应界面「开发 → 游戏按键」：游戏里改过键位之后，在这里重新绑一遍，
自动化任务（喊话、战斗、走位）按这份映射发按键。

存到 ``configs/game_keys.json``，只记 ``{绑定 id: 键名}``，键名用统一写法：
方向键 ``UP`` / ``DOWN`` / ``LEFT`` / ``RIGHT``，字母 ``Q``、数字 ``3``、
符号 ``-`` / `` ` `` / ``[``，空格 ``SPACE``、回车 ``ENTER``、制表 ``TAB``、
功能键 ``F1``…``F12``。
"""

import json
import os

#: 方向键（id, 界面名, 默认键）
DIRECTIONS = (
    ('up', '上', 'UP'),
    ('down', '下', 'DOWN'),
    ('left', '左', 'LEFT'),
    ('right', '右', 'RIGHT'),
)

#: 技能键默认绑定：照游戏「技能键设置」面板，三排共 21 个
#: 第一排 ``- ` [ 3 4 5 6``，第二排 ``Q W E R T X C``，第三排 ``A S D F G B V``
SKILL_KEYS = (
    '-', '`', '[', '3', '4', '5', '6',
    'Q', 'W', 'E', 'R', 'T', 'X', 'C',
    'A', 'S', 'D', 'F', 'G', 'B', 'V',
)

#: 符号键（界面上标一个字，adb 里有对应 keycode 的那些）
SYMBOL_KEYS = ('-', '·', '[', ']', '=', ';', ',', '.', '/', '\\', '`', "'")

#: 键名 → 界面显示
_SYMBOLS = {'UP': '↑', 'DOWN': '↓', 'LEFT': '←', 'RIGHT': '→'}

#: 键名 → Android keycode（发 adb input keyevent 时用）
_KEYCODES = {
    'UP': 19, 'DOWN': 20, 'LEFT': 21, 'RIGHT': 22,
    'SPACE': 62, 'ENTER': 66, 'TAB': 61, 'ESC': 111,
}
_KEYCODES.update({str(digit): 7 + digit for digit in range(10)})
_KEYCODES.update({chr(code): 29 + code - ord('A') for code in range(ord('A'), ord('Z') + 1)})
_KEYCODES.update({'F%d' % index: 131 + index - 1 for index in range(1, 13)})
_KEYCODES.update({
    '-': 69, '=': 70, '[': 71, ']': 72, '\\': 73, ';': 74,
    "'": 75, ',': 55, '.': 56, '/': 76, '`': 68, '·': 68,
})


def app_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def keys_file():
    return os.path.join(app_root(), 'configs', 'game_keys.json')


def default_bindings():
    """返回 ``[{id, name, group, key}, ...]``，顺序先方向键后技能键。"""

    items = []
    for key_id, label, key in DIRECTIONS:
        items.append({'id': key_id, 'name': label, 'group': 'direction', 'key': key})
    for position, key in enumerate(SKILL_KEYS, start=1):
        items.append({'id': 'skill_%d' % position, 'name': '技能 %d' % position,
                      'group': 'skill', 'key': key})
    return items


def _read_json(path, fallback):
    try:
        with open(path, encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return fallback


def load_bindings():
    """读取当前绑定；没配过的项回落到默认值。"""

    stored = _read_json(keys_file(), {})
    saved = stored.get('keys') if isinstance(stored, dict) else None
    if not isinstance(saved, dict):
        saved = {}
    items = default_bindings()
    for item in items:
        value = saved.get(item['id'])
        if isinstance(value, str) and value.strip():
            item['key'] = normalize_key(value)
    return items


def save_bindings(items):
    payload = {
        'keys': {item['id']: normalize_key(item['key']) for item in items},
        'updated': _today(),
    }
    path = keys_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    return path


def set_binding(key_id, key):
    """改一项并立刻落盘，返回改完后的整份绑定。"""

    items = load_bindings()
    for item in items:
        if item['id'] == key_id:
            item['key'] = normalize_key(key)
    save_bindings(items)
    return items


def reset_bindings():
    save_bindings(default_bindings())
    return load_bindings()


def normalize_key(name):
    """把任意写法收敛成统一键名（大小写、别名）。"""

    if not isinstance(name, str) or not name.strip():
        return 'SPACE' if name == ' ' else ''
    text = name.strip()
    upper = text.upper()
    aliases = {'ARROWUP': 'UP', 'ARROWDOWN': 'DOWN', 'ARROWLEFT': 'LEFT', 'ARROWRIGHT': 'RIGHT',
               'RETURN': 'ENTER', 'ESCAPE': 'ESC', ' ': 'SPACE'}
    if upper in aliases:
        return aliases[upper]
    if upper in ('UP', 'DOWN', 'LEFT', 'RIGHT', 'SPACE', 'ENTER', 'TAB', 'ESC'):
        return upper
    if len(upper) == 1 and upper.isalnum():
        return upper
    if text == '·':
        # 老版本把这一格记成了「·」，按现在游戏里的实际键位当作反引号
        return '`'
    if text in SYMBOL_KEYS:
        return text
    if upper.startswith('F') and upper[1:].isdigit() and 1 <= int(upper[1:]) <= 12:
        return upper
    return text


def key_label(key):
    """界面显示用的短标签：方向键用箭头，其余原样。"""

    return _SYMBOLS.get(normalize_key(key), normalize_key(key))


def keycode_for(key_name):
    """键名 → Android keycode；不认识或没绑返回 ``None``。"""

    if not key_name:
        return None
    name = str(key_name).strip()
    return _KEYCODES.get(normalize_key(name))


def binding_key(key_id):
    """某个绑定 id 当前绑的键名（``up`` / ``skill_13`` …），没有返回 ``None``。"""

    for item in load_bindings():
        if item['id'] == key_id:
            return item['key']
    return None


def binding_keycode(key_id):
    """某个绑定 id 对应的 Android keycode。"""

    return keycode_for(binding_key(key_id))


def adb_keycode(key):
    """键名对应的 Android keycode；不认识返回 ``None``。"""

    return _KEYCODES.get(normalize_key(key))


def _today():
    from datetime import date
    return date.today().isoformat()

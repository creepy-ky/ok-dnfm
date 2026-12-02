"""角色名单与每日完成状态。

对应 MAA 版项目的 ``utils/char_roster.py`` + ``utils/daily_outcome.py``：

* 名单：``configs/characters.json``（可被 ``configs/characters.override.json`` 覆盖）
* 当前角色与今日完成情况：``configs/dnf_state.json``
* 给用户看的进度表：``configs/char_progress.md``
"""

import json
import os
import re
from datetime import date

#: 五件日常，顺序即批量任务里的执行顺序
KINDS = ('shop', 'shout', 'mail', 'mystic', 'dismantle')
LABELS = {'shop': '商城', 'shout': '喊话', 'mail': '邮件', 'mystic': '神秘', 'dismantle': '分解'}
OPTION_NAMES = {
    'shop': 'Shop Special Follow',
    'shout': 'World Daily Shout',
    'mail': 'Mail Claim',
    'mystic': 'Mystic Shop',
    'dismantle': 'Dismantle Gear',
}


def app_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _config_path(name):
    return os.path.join(app_root(), 'configs', name)


def roster_file():
    """名单文件：优先用户覆盖文件，其次运行目录，最后随仓库分发的默认名单。

    ``configs/`` 是运行期目录（已被 .gitignore 忽略），所以把默认名单放在
    ``assets/characters.json``，这样全新克隆的仓库也能直接跑批量任务。
    """
    override = _config_path('characters.override.json')
    if os.path.isfile(override):
        return override
    local = _config_path('characters.json')
    if os.path.isfile(local):
        return local
    return os.path.join(app_root(), 'assets', 'characters.json')


def state_file():
    return _config_path('dnf_state.json')


def progress_file():
    return _config_path('char_progress.md')


def _read_json(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as file:
            return json.load(file)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ---------------------------------------------------------------------- 角色名单
def load_roster():
    """读取角色名单，返回 ``[{'index': 1, 'name': '...'}, ...]``。"""
    data = _read_json(roster_file(), {})
    characters = data.get('characters') if isinstance(data, dict) else None
    if not characters:
        return []
    roster = []
    for position, character in enumerate(characters, start=1):
        index = int(character.get('index') or position)
        roster.append({'index': index, 'name': str(character.get('name') or '').strip()})
    roster.sort(key=lambda item: item['index'])
    return roster


def roster_names():
    """名单里的全部昵称（用于从 OCR 结果里挑出真正的昵称）。"""
    return [character['name'] for character in load_roster() if character['name']]


def roster_name(index):
    for character in load_roster():
        if character['index'] == index:
            return character['name']
    return ''


def format_character(index, name=None):
    """``01.清浅酒洗涟漪`` 这样的展示名。"""
    name = roster_name(index) if name is None else name
    return f'{index:02d}.{name}' if name else f'{index:02d}'


# ---------------------------------------------------------------------- 每日状态
def _today():
    return date.today().isoformat()


def load_state():
    """读取状态，跨天自动清空完成标记。"""
    state = _read_json(state_file(), {})
    if not isinstance(state, dict):
        state = {}
    if state.get('date') != _today():
        state = {'date': _today(), 'current': state.get('current'), 'chars': {}}
        save_state(state)
    state.setdefault('chars', {})
    return state


def save_state(state):
    _write_json(state_file(), state)


def current_index():
    value = load_state().get('current')
    return int(value) if value else None


def set_current_index(index):
    state = load_state()
    state['current'] = int(index)
    save_state(state)
    write_progress_markdown()


def mark_done(kind, reason=None, index=None):
    """标记当前角色（或指定角色）的某件日常为已完成。"""
    if kind not in KINDS:
        raise ValueError(f'unknown daily kind {kind}')
    index = current_index() if index is None else index
    if index is None:
        return False
    state = load_state()
    entry = state['chars'].setdefault(str(index), {})
    entry[kind] = True
    if reason:
        entry[f'{kind}_reason'] = reason
    save_state(state)
    write_progress_markdown()
    return True


def mark_skipped(kind, reason=None, index=None):
    """标记为「跳过」，在进度表里与失败（✗）一样不算完成。"""
    index = current_index() if index is None else index
    if index is None:
        return False
    state = load_state()
    entry = state['chars'].setdefault(str(index), {})
    entry[kind] = False
    if reason:
        entry[f'{kind}_reason'] = reason
    save_state(state)
    write_progress_markdown()
    return True


def is_done(kind, index=None):
    index = current_index() if index is None else index
    if index is None:
        return False
    return bool(load_state()['chars'].get(str(index), {}).get(kind))


def done_of(index):
    entry = load_state()['chars'].get(str(index), {})
    return [bool(entry.get(kind)) for kind in KINDS]


def reset_character(index):
    state = load_state()
    state['chars'][str(index)] = {}
    save_state(state)


# ---------------------------------------------------------------------- 进度表
def write_progress_markdown():
    """把今日进度写成 markdown 表格，返回写入的文件路径（没有名单时返回 None）。"""
    roster = load_roster()
    if not roster:
        return None
    state = load_state()
    chars = state['chars']
    current = state.get('current')
    lines = ['# 今日各角色完成状态', '', f'日期：`{_today()}`', '']
    if current:
        lines += [f'当前角色：`{format_character(int(current))}`', '']
    lines.append('| 角色 | ' + ' | '.join(LABELS[kind] for kind in KINDS) + ' |')
    lines.append('| --- | ' + ' | '.join('---' for _ in KINDS) + ' |')
    for character in roster:
        index = character['index']
        entry = chars.get(str(index), {})
        marks = ['✓' if entry.get(kind) else '✗' for kind in KINDS]
        row = f'| {format_character(index)} | ' + ' | '.join(marks) + ' |'
        if current and int(current) == index:
            row += ' ←'
        lines.append(row)
    with open(progress_file(), 'w', encoding='utf-8') as file:
        file.write('\n'.join(lines) + '\n')
    return progress_file()


def parse_mail_count(text):
    """从 ``2/101`` 这样的文本里解析出 N。"""
    if not text:
        return None
    match = re.search(r'(\d+)\s*/\s*101', text.replace(' ', ''))
    return int(match.group(1)) if match else None


# ---------------------------------------------------------------------- GUI 视图数据
def progress_rows():
    """「角色进度」页面用的数据：名单里每个角色一行，带今日五项完成情况。

    每行的 ``marks`` 里 ✓ 已完成、✗ 失败/跳过、— 今天还没跑过。
    """
    roster = load_roster()
    if not isinstance(roster, list):
        return []
    state = load_state()
    chars = state['chars'] if isinstance(state.get('chars'), dict) else {}
    current = state.get('current')
    rows = []
    for character in roster:
        index = int(character.get('index') or 0)
        entry = chars.get(str(index)) or {}
        marks = []
        reasons = []
        for kind in KINDS:
            value = entry.get(kind)
            if value is True:
                marks.append('✓')
            elif value is False:
                marks.append('✗')
            else:
                marks.append('—')
            reasons.append(entry.get(f'{kind}_reason'))
        rows.append({
            'index': index,
            'name': format_character(index, character.get('name')),
            'marks': marks,
            'reasons': reasons,
            'done': sum(1 for kind in KINDS if entry.get(kind) is True),
            'total': len(KINDS),
            'current': current is not None and int(current) == index,
        })
    return rows

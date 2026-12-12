"""腾讯 Androws 模拟器 + DNF 手游的 ok-script 适配层。

ok-script 默认假设目标是 127.0.0.1:5037 的普通 adb 设备，截图与点击都不带 display 参数；
而 DNF 手游跑在 Androws 的 ``display 2``（HDMI 虚拟屏）上：

* Androws 自带的 adb server **端口每次重启都可能变**（常见 5038，也可能是别的），
  因此端口由 :func:`discover_port` 自动探测：adb host 协议握手 + ``adb devices`` 校验，
  结果记在 ``configs/adb_port.json``，也可用环境变量 ``DNFM_ADB_PORT`` 强制指定；
* ``screencap -p`` 不加 ``-d 2`` 只能抓到 480x320 的安卓桌面，必须 ``screencap -p -d 2``（1360x762）；
* ``input tap`` 也必须带 ``-d 2``，并且坐标与截图坐标 **1:1 恒等**；
* Androws 重启 adb server 后有时**不会自动把设备挂上来**（5038 上 daemon 活着、
  ``adb devices`` 却是空的，界面显示「未选择游戏」）：此时用虚拟机里 adbd 的
  5555 端口手动 ``adb connect`` 一次即可恢复（虚拟机 IP 从 AndrowsVfs 的 SSH 连接里取）。

因此本模块在 ``ok.OK(...).start()`` 之前打补丁：把 ok-script 的 adb 客户端指向探测到的端口，
把截图和所有输入指令都补上 ``-d 2``。所有适配都集中在 :func:`install`。
"""

import glob
import json
import os
import re
import shutil
import socket
import subprocess
import time

#: Androws adb server 的默认端口。注意：Androws 每次重启都可能换端口，
#: 真正的端口由 :func:`discover_port` 自动探测，这里只作为最后的兜底。
DEFAULT_ADB_PORT = 5038
#: 兼容旧名字（有些脚本会 import 它）
ADB_SERVER_PORT = DEFAULT_ADB_PORT
#: 常见候选端口：5038 是典型的 Androws 端口，5037 是通用 adb 端口
KNOWN_ADB_PORTS = (5038, 5037, 15118, 5555, 5556)
#: DNF 手游所在的 display id 的兜底值。注意：Androws 重启后 HDMI 虚拟屏的 id 会变，
#: 真正的 id 由 :func:`discover_display_id` 自动探测，这里只作为最后的兜底。
DISPLAY_ID = 2
#: 兼容旧名字
DEFAULT_DISPLAY_ID = DISPLAY_ID
#: 常见候选 display id（探测失败时按顺序试）
KNOWN_DISPLAY_IDS = (2, 3, 1, 4, 0)
#: 设备序列号（Androws 的 uuid 可能变，这里用作首选，找不到时退化为第一个设备）
PREFERRED_SERIAL = 'emulator-5554'
#: DNF 手游包名与主 Activity
DNF_PACKAGE = 'com.tencent.tmgp.dnf'
DNF_ACTIVITY = 'com.tencent.tmgp.dnf/com.tencent.tmgp.dnf.DNFMainActivity'

#: 已确认可用的端口缓存
_PORT_STATE = {'port': None}
#: 已确认可用的 display id 缓存
_DISPLAY_STATE = {'id': None}
#: 截图缓存：1080p 下一次 screencap 约 0.5s，0.2s 内的重复抓取直接复用
_SCREEN_CACHE = {'frame': None, 'ts': 0.0}
_SCREEN_CACHE_INTERVAL = 0.2
#: 最近一次抓到的画面分辨率（界面切页时不必每次都重新 screencap）
_FRAME_SIZE = {'size': None}

#: 界面上可选的分辨率（16:9 横屏）
GAME_SIZES = ((1280, 720), (1366, 768), (1600, 900), (1920, 1080), (2560, 1440))

_ADB_GLOBS = [
    r'D:\Program Files\Tencent\Androws\Application\*\adb.exe',
    r'D:\Program Files\Tencent\Androws\Application\AndrowsData\Component\Androws-*\adb.exe',
]


def _version_key(path):
    match = re.search(r'(\d+(?:\.\d+)+)', path)
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split('.'))


def find_adb():
    """定位 Androws 自带的 adb.exe（按版本号取最新，可用环境变量 DNFM_ADB_PATH 覆盖）。

    除了 Androws 的默认安装目录，还会看环境变量里的 Program Files、其它盘符，以及
    「Androws 正在运行时它自己的 exe 所在目录」——换台机器（装在 D 盘之外）时也能找到。
    """
    override = os.getenv('DNFM_ADB_PATH')
    if override and os.path.isfile(override):
        return override
    patterns = list(_ADB_GLOBS)
    for root in {os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)')}:
        if root:
            patterns.append(os.path.join(root, 'Tencent', 'Androws', 'Application', '*', 'adb.exe'))
    for drive in ('C:', 'D:', 'E:', 'F:', 'G:'):
        patterns.append(drive + r'\Program Files\Tencent\Androws\Application\*\adb.exe')
        patterns.append(drive + r'\Program Files (x86)\Tencent\Androws\Application\*\adb.exe')
        patterns.append(drive + r'\Tencent\Androws\Application\*\adb.exe')
    candidates = []
    for pattern in patterns:
        candidates.extend(p for p in glob.glob(pattern) if os.path.isfile(p))
    if not candidates:
        candidates.extend(_adb_from_running_androws())
    if not candidates:
        candidates.extend(_adb_from_registry())
    if not candidates:
        local = os.environ.get('LOCALAPPDATA')
        if local:
            for pattern in (r'Programs\Androws\Application\*\adb.exe',
                            r'Androws\Application\*\adb.exe'):
                candidates.extend(p for p in glob.glob(os.path.join(local, pattern)) if os.path.isfile(p))
    if not candidates:
        system_adb = shutil.which('adb')
        if system_adb:
            return system_adb
        raise FileNotFoundError(
            '未找到 Androws 自带的 adb.exe（已查 DNFM_ADB_PATH、Program Files、各盘 Tencent 目录、'
            '运行中的 Androws 进程、注册表、LOCALAPPDATA、PATH）。如果这台机器用的是别的模拟器，'
            '请设置环境变量 DNFM_ADB_PATH 指向它的 adb.exe')
    return max(candidates, key=_version_key)


def _adb_from_registry():
    """从注册表卸载项里找 Androws 的安装目录（换机器时路径千奇百怪，注册表最靠谱）。"""
    try:
        import winreg
    except ImportError:
        return []
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
        (winreg.HKEY_CURRENT_USER, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
    )
    found = []
    for hkey, sub in roots:
        try:
            with winreg.OpenKey(hkey, sub) as key:
                count = winreg.QueryInfoKey(key)[0]
                for index in range(count):
                    try:
                        name = winreg.EnumKey(key, index)
                        with winreg.OpenKey(key, name) as entry:
                            display = _reg_str(entry, 'DisplayName')
                            if 'androws' not in (display or '').lower():
                                continue
                            location = _reg_str(entry, 'InstallLocation') or ''
                            icon = _reg_str(entry, 'DisplayIcon') or ''
                            for base in (location, os.path.dirname(icon.strip('"'))) if location or icon else ():
                                if not base or not os.path.isdir(base):
                                    continue
                                parent = os.path.dirname(base)
                                for root in (base, parent):
                                    for pattern in ('adb.exe', r'*\adb.exe', r'*\*\adb.exe'):
                                        found.extend(
                                            p for p in glob.glob(os.path.join(root, pattern))
                                            if os.path.isfile(p))
                    except OSError:
                        continue
        except OSError:
            continue
    return found


def _reg_str(key, name):
    try:
        import winreg

        value, _type = winreg.QueryValueEx(key, name)
        return str(value)
    except (OSError, ImportError):
        return ''


def _adb_from_running_androws():
    """从正在运行的 AndrowsVfs / Androws 进程的 exe 路径反推 adb.exe 位置。"""
    found = []
    try:
        import psutil

        for proc in psutil.process_iter(['name', 'exe']):
            info = proc.info or {}
            name = (info.get('name') or '').lower()
            if not name.startswith('androws'):
                continue
            exe = info.get('exe') or ''
            if not exe:
                continue
            base = os.path.dirname(exe)
            for pattern in ('adb.exe', r'*\\adb.exe', r'*\\*\\adb.exe', r'*\\*\\*\\adb.exe'):
                found.extend(p for p in glob.glob(os.path.join(base, pattern)) if os.path.isfile(p))
    except Exception:  # noqa: BLE001 - 探测失败就退回默认路径
        return []
    return found


def _adb_path_or_none():
    """``adb_path()`` 的安全版本：找不到 adb 时返回 None 并记一条日志，绝不抛异常。"""
    try:
        return adb_path()
    except FileNotFoundError as exc:
        _log(str(exc))
        return None


def adb_path():
    """返回 adb.exe 路径（结果缓存，避免每次 glob）。"""
    cached = getattr(adb_path, '_cached', None)
    if cached and os.path.isfile(cached):
        return cached
    path = find_adb()
    adb_path._cached = path
    if not getattr(adb_path, '_logged', False):
        adb_path._logged = True
        _log(f'使用 adb：{path}')
    return path


def _log(message):
    try:
        from ok.util.logger import Logger

        Logger.info(f'androws: {message}')
    except Exception:  # noqa: BLE001 - 日志失败不能影响主流程
        pass


def _port_config_path():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, 'configs', 'adb_port.json')


def _saved_port():
    try:
        with open(_port_config_path(), encoding='utf-8') as handle:
            port = int(json.load(handle).get('port') or 0)
    except (OSError, ValueError, TypeError):
        return None
    return port or None


def _remember_port(port):
    _PORT_STATE['port'] = port
    try:
        path = _port_config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'port': port, 'updated': time.strftime('%Y-%m-%d %H:%M:%S')}, handle)
    except OSError:
        pass


def adb_handshake(port, timeout=0.5):
    """用 adb 的 host 协议握手：返回 ``OKAY`` 说明这个端口上跑着 adb server。"""
    try:
        with socket.create_connection(('127.0.0.1', int(port)), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(b'000Chost:version')
            return sock.recv(4) == b'OKAY'
    except (OSError, ValueError):
        return False


def _run_text(args, timeout=8.0):
    """跑一个命令并返回文本（Windows 上 netstat 的输出是 GBK，不能强行按 UTF-8 解）。"""
    try:
        completed = subprocess.run(
            args, capture_output=True, timeout=timeout,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except (OSError, subprocess.SubprocessError):
        return ''
    raw = completed.stdout or b''
    for encoding in ('utf-8', 'gbk', 'latin-1'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return ''


def listening_ports():
    """本机回环地址上正在 LISTENING 的端口（解析 netstat，不依赖第三方库）。"""
    ports = set()
    for line in _run_text(['netstat', '-ano', '-p', 'tcp']).splitlines():
        if 'LISTENING' not in line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        host, _, port = parts[1].rpartition(':')
        if port.isdigit() and host in ('127.0.0.1', '0.0.0.0', '[::]', '[::1]', '::'):
            ports.add(int(port))
    return ports


def adb_devices(port, timeout=10.0):
    """``adb -P <port> devices`` 的结果：[(serial, state), ...]。"""
    exe = _adb_path_or_none()
    if not exe:
        return []
    devices = []
    for line in _run_text([exe, '-P', str(port), 'devices'], timeout=timeout).splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))
    return devices


#: Androws 虚拟机（Android）里 adbd 监听的端口
GUEST_ADB_PORT = 5555
#: 手动 adb connect 的节流状态：设备列表为空时最多每 5s 尝试一次，别把刷新拖慢
_CONNECT_STATE = {'ts': 0.0}
#: 「server 活着但设备为空」的起始时间 / 上次重启 server 的时间 / 模拟器进程探测缓存
_EMPTY_STATE = {'since': 0.0}
_SERVER_RESTART = {'ts': 0.0}
_EMULATOR_PROBE = {'ts': 0.0, 'value': None}
_CONNECT_INTERVAL = 5.0


def _tcp_open(host, port, timeout=0.4):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def guest_candidates():
    """和 Androws 虚拟机同网段的候选 IP（用来手动 adb connect）。

    Androws 的 adb server 有时不会自动把设备挂上来（重启模拟器/adb 之后最常见）：
    daemon 在 5038 上活着，``adb devices`` 却是空的，界面就显示「未选择游戏」。
    此时虚拟机里的 adbd 仍然在 5555 上等着，只是没人去连。

    虚拟机 IP 不用猜：AndrowsVfs 会一直保持一条到虚拟机的 SSH(22) 连接，
    从 netstat 里读它的对端地址即可。也可以用环境变量 ``DNFM_GUEST_IP`` 强制指定。
    """
    override = (os.getenv('DNFM_GUEST_IP') or '').strip()
    if override:
        return [override]
    hosts = []
    for line in _run_text(['netstat', '-ano', '-p', 'tcp']).splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[3] != 'ESTABLISHED':
            continue
        host, _, port = parts[2].rpartition(':')
        if port != '22' or not host.startswith('192.168.'):
            continue
        if host not in hosts:
            hosts.append(host)
    return hosts


def _has_dnf(port, serial):
    exe = _adb_path_or_none()
    if not exe:
        return False
    text = _run_text(
        [exe, '-P', str(port), '-s', serial, 'shell', f'pm path {DNF_PACKAGE}'], timeout=10.0)
    return 'package:' in text


def connect_guest(port):
    """设备列表为空时，用 ``adb connect <虚拟机IP>:5555`` 把游戏挂回来。

    只在 5555 真的连得上、而且连上之后确认装了 DNF 才保留设备，避免留下不相干的设备。
    """
    exe = _adb_path_or_none()
    if not exe:
        return False
    for host in guest_candidates():
        if not _tcp_open(host, GUEST_ADB_PORT):
            continue
        address = f'{host}:{GUEST_ADB_PORT}'
        _run_text([exe, '-P', str(port), 'connect', address], timeout=10.0)
        online = [serial for serial, state in adb_devices(port) if state == 'device']
        if address not in online:
            continue
        if _has_dnf(port, address):
            _log(f'adb 没有自动挂载设备，已手动连接 {address}')
            return True
        _run_text([exe, '-P', str(port), 'disconnect', address], timeout=8.0)
    return False


def _autoconnect(port):
    """设备列表为空时按节流手动连一次虚拟机，返回「这次是否真的连上了新设备」。"""
    now = time.time()
    if now - _CONNECT_STATE.get('ts', 0.0) < _CONNECT_INTERVAL:
        return False
    _CONNECT_STATE['ts'] = now
    if adb_devices(port):
        return False
    return connect_guest(port)


def _port_score(port):
    """给候选端口打分：有 DNF 设备最好，其次有任何在线设备。"""
    devices = adb_devices(port)
    online = [serial for serial, state in devices if state == 'device']
    if PREFERRED_SERIAL in online:
        return 3
    if online:
        return 2
    if devices:
        return 1
    return 0


def discover_port(force=False):
    """找出当前 Androws adb server 的端口。

    Androws 每次重启都可能换端口（不一定是 5038），所以按
    ``DNFM_ADB_PORT`` 环境变量 → 上次成功的端口 → 常见端口 → 本机所有监听端口
    的顺序探测，并优先选择「有设备（尤其是 emulator-5554）」的那个 server。
    """
    env = os.getenv('DNFM_ADB_PORT', '').strip()
    if env.isdigit() and adb_handshake(int(env)):
        _remember_port(int(env))
        return int(env)

    if not force:
        cached = _PORT_STATE.get('port')
        if cached and adb_handshake(cached):
            return cached

    candidates = []
    saved = _saved_port()
    if saved:
        candidates.append(saved)
    candidates.extend(KNOWN_ADB_PORTS)

    checked = set()
    alive = []
    for port in candidates:
        if port in checked:
            continue
        checked.add(port)
        if adb_handshake(port):
            alive.append(port)

    if not alive:
        # 常见端口都没有，就扫一遍本机监听端口（adb server 一定是 adb 握手的）
        for port in sorted(listening_ports() - checked):
            if adb_handshake(port, timeout=0.3):
                alive.append(port)

    if not alive:
        return None

    scored = [(_port_score(port), index, port) for index, port in enumerate(alive)]
    best = max(score for score, _index, _port in scored)
    group = [port for score, _index, port in scored if score == best]
    # 同样可用时优先 Androws 的常见端口，其次按候选顺序（上次成功 → 5038 → 5037 → ...）
    best_port = DEFAULT_ADB_PORT if DEFAULT_ADB_PORT in group else group[0]
    _remember_port(best_port)
    if best_port != DEFAULT_ADB_PORT:
        _log(f'探测到 adb server 端口 {best_port}（候选 {alive}）')
    return best_port


def new_adb_client(force_port_discovery=False):
    """创建指向当前 Androws adb server 的 adbutils 客户端（找不到 adb 时抛 FileNotFoundError）。"""
    import adbutils

    # 必须让 adbutils 使用 Androws 自带的 adb 客户端：客户端/服务端版本不一致时，
    # adbutils 会尝试 start-server 并杀掉 Androws 的 daemon。
    os.environ['ADBUTILS_ADB_PATH'] = adb_path()
    port = discover_port(force=force_port_discovery) or DEFAULT_ADB_PORT
    return adbutils.AdbClient(host='127.0.0.1', port=port, socket_timeout=4)


def new_adb_client_or_none(force_port_discovery=False):
    """``new_adb_client`` 的安全版本：找不到 adb / 建客户端失败时返回 None 并记日志。"""
    try:
        return new_adb_client(force_port_discovery=force_port_discovery)
    except FileNotFoundError as exc:
        _log(str(exc))
    except Exception as exc:  # noqa: BLE001 - adb 不可用不能打断设备刷新
        _log(f'创建 adb 客户端失败：{exc!r}')
    return None


def server_alive(port=None):
    """adb server 是否在监听（不传端口则自动探测）。"""
    return adb_handshake(port or discover_port() or DEFAULT_ADB_PORT)


def ensure_server(timeout=15.0):
    """确保 Androws 的 adb server 在跑并有设备，返回它的端口（找不到返回 None）。

    模拟器重启、adb server 被结束之后 ``iter_device()`` 只会返回空列表，界面就会显示
    「未选择游戏」。这里先自动探测已有端口；端口在但设备列表为空时手动 ``adb connect``
    （见 :func:`connect_guest`）；一个端口都没有时才用 Androws 自带的 adb.exe 拉起 daemon。
    """
    port = discover_port()
    if port:
        _autoconnect(port)
        return port
    exe = _adb_path_or_none()
    if not exe:
        return None
    try:
        subprocess.Popen(
            [exe, '-P', str(DEFAULT_ADB_PORT), 'start-server'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except OSError:
        return None
    deadline = time.time() + timeout
    while time.time() < deadline:
        if adb_handshake(DEFAULT_ADB_PORT):
            # daemon 刚起来时设备列表可能还是 offline，给它一点时间握手
            time.sleep(0.8)
            _remember_port(DEFAULT_ADB_PORT)
            _autoconnect(DEFAULT_ADB_PORT)
            return DEFAULT_ADB_PORT
        time.sleep(0.3)
    return None


def _list_devices(client):
    try:
        return list(client.iter_device())
    except Exception:
        return []


def androws_running():
    """Androws 模拟器进程是否在跑（用于判断「要不要救 adb」）。结果缓存 10s。"""
    now = time.time()
    if _EMULATOR_PROBE['value'] is not None and now - _EMULATOR_PROBE['ts'] < 10:
        return _EMULATOR_PROBE['value']
    value = False
    try:
        import psutil

        for proc in psutil.process_iter(['name']):
            name = (proc.info.get('name') or '').lower()
            if name in ('androws.exe', 'androwsfg.exe', 'androwssvr.exe'):
                value = True
                break
    except Exception:
        try:
            tasklist = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'tasklist.exe')
            value = 'Androws' in _run_text([tasklist, '/FI', 'IMAGENAME eq Androws.exe', '/NH'])
        except Exception:
            value = False
    _EMULATOR_PROBE.update({'ts': now, 'value': value})
    return value


def stale_server_decision(now, since, last_restart, emulator_running,
                          grace=20.0, interval=60.0):
    """要不要因为「server 活着但没设备」重启 adb server。

    返回 ``(should_restart, new_since)``。``since`` 是设备列表开始变空的时间戳（0 表示
    还没记录过）；第一次发现为空只记录时间，持续 ``grace`` 秒仍为空才动手，避免跟正在
    启动中的模拟器抢 adb；两次重启之间至少隔 ``interval`` 秒。
    """
    if not since:
        return False, now
    if now - since < grace:
        return False, since
    if last_restart and now - last_restart < interval:
        return False, since
    if not emulator_running:
        return False, since
    return True, since


def restart_adb_server(port=None, wait=6.0):
    """重启僵死的 adb server 并等设备回来（成功返回 True）。"""
    port = port or _PORT_STATE.get('port') or DEFAULT_ADB_PORT
    adb = _adb_path_or_none()
    _SERVER_RESTART['ts'] = time.time()
    if not adb:
        return False
    for args in (['kill-server'], ['start-server']):
        try:
            subprocess.run(
                [adb, '-P', str(port)] + args, timeout=8,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        except (OSError, subprocess.SubprocessError):
            return False
        if args[0] == 'kill-server':
            time.sleep(0.8)
    deadline = time.time() + wait
    while time.time() < deadline:
        if adb_handshake(port, timeout=0.6) and any(
                state == 'device' for _, state in adb_devices(port, timeout=6.0)):
            _EMPTY_STATE['since'] = 0.0
            _log(f'androws: adb server（端口 {port}）僵死了，重启后设备回来了')
            return True
        time.sleep(0.4)
    return False


def pick_device(client):
    """挑选 DNF 手游所在的设备：优先首选 serial，否则第一个已安装 DNF 的设备。

    任何一步失败（找不到 adb、server 不可用、设备查询异常）都返回 ``None``，
    绝不向调用方抛异常——设备刷新跑在 ok-script 的循环里，抛异常会让界面卡在
    「未选择游戏」且每次刷新都刷一条错误日志。
    """
    if client is None:
        return None
    try:
        return _pick_device(client)
    except FileNotFoundError as exc:
        _log(str(exc))
    except Exception as exc:  # noqa: BLE001 - 刷新失败不该打断整个应用
        _log(f'挑选 adb 设备失败：{exc!r}')
    return None


def _pick_device(client):
    ensure_server()
    devices = _list_devices(client)
    if not devices:
        # daemon 在、设备却没挂上来（模拟器重启后很常见）：手动连一次虚拟机再看
        if _autoconnect(_PORT_STATE.get('port') or DEFAULT_ADB_PORT):
            devices = _list_devices(client)
    if not devices:
        port = _PORT_STATE.get('port') or DEFAULT_ADB_PORT
        if adb_handshake(port):
            should_restart, since = stale_server_decision(
                time.time(), _EMPTY_STATE['since'], _SERVER_RESTART['ts'], androws_running()
            )
            _EMPTY_STATE['since'] = since
            if should_restart and restart_adb_server(port):
                devices = _list_devices(client)
        else:
            _EMPTY_STATE['since'] = 0.0
    if not devices:
        return None
    _EMPTY_STATE['since'] = 0.0
    for device in devices:
        if device.serial == PREFERRED_SERIAL:
            return device
    for device in devices:
        try:
            if DNF_PACKAGE in (device.shell(f'pm path {DNF_PACKAGE}') or ''):
                return device
        except Exception:
            continue
    return devices[0]


def screencap(client, device, display_id=None):
    """按 display 抓一帧（BGR ndarray），失败返回 None。"""
    import cv2
    import numpy as np

    if display_id is None:
        display_id = current_display_id(client, device)
    try:
        raw = client.shell(['exec-out', f'screencap -p -d {display_id}'], encoding='utf-8', timeout=10)
    except Exception:
        # adbutils 的 encoding 参数对二进制不友好，退回到 adb_device.shell 的 raw bytes 通道
        try:
            raw = device.shell(f'screencap -p -d {display_id}', encoding=None, timeout=10)
        except Exception:
            return None
    if not raw:
        return None
    if isinstance(raw, str):
        raw = raw.encode('latin-1', 'ignore')
    frame = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    return frame


def _display_config_path():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(root, 'configs', 'display.json')


def _saved_display_id():
    try:
        with open(_display_config_path(), 'r', encoding='utf-8') as fp:
            return int(json.load(fp)['display'])
    except Exception:
        return None


def _remember_display_id(display_id):
    if _DISPLAY_STATE.get('id') == display_id:
        return
    _DISPLAY_STATE['id'] = display_id
    try:
        path = _display_config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fp:
            json.dump({'display': display_id, 'updated': time.strftime('%Y-%m-%d %H:%M:%S')}, fp)
    except Exception:
        pass
    _log(f'游戏画面所在的 display id = {display_id}（记录到 configs/display.json）')


def _dumpsys_display_ids(client, device):
    """从 dumpsys display 里挑出「横屏且有面积」的 display id。"""
    try:
        text = device.shell('dumpsys display', timeout=10) or ''
    except Exception:
        return []
    sizes = {}
    for match in re.finditer(r'DisplayDeviceInfo\{"([^"]+)":.*?(\d+) x (\d+)', text, re.S):
        name, width, height = match.group(1), int(match.group(2)), int(match.group(3))
        sizes[name] = max(width, height)
    found = []
    for match in re.finditer(r'mBaseDisplayInfo=DisplayInfo\{"([^"]+)", displayId (\d+)', text):
        name, display_id = match.group(1), int(match.group(2))
        longest = sizes.get(name)
        if longest is None or longest < 1000:
            continue
        found.append((longest, display_id))
    found.sort(reverse=True)
    return [display_id for _, display_id in found]


def _probe_display(client, device, display_id):
    """用 screencap 验证某个 display id 是否是游戏画面（横屏、宽度 >= 1000）。"""
    frame = screencap(client, device, display_id)
    if frame is None or getattr(frame, 'ndim', 0) != 3:
        return None
    height, width = frame.shape[:2]
    if width >= 1000 and width >= height:
        return frame
    return None


def display_for_input():
    """输入指令（tap/swipe/keyevent/text）要用的 display id；没探测过就现场探测一次。"""
    if _DISPLAY_STATE.get('id') is not None:
        return _DISPLAY_STATE['id']
    try:
        return discover_display_id()
    except Exception:
        return DEFAULT_DISPLAY_ID


def discover_display_id(client=None, device=None, force=False):
    """探测 DNF 画面所在的 display id（Androws 重启后这个 id 会变）。"""
    env = os.getenv('DNFM_DISPLAY_ID')
    if env:
        try:
            _remember_display_id(int(env))
            return int(env)
        except ValueError:
            pass
    if not force and _DISPLAY_STATE.get('id') is not None:
        return _DISPLAY_STATE['id']
    if client is None:
        client = new_adb_client_or_none()
    if client is None:
        return None
    if device is None:
        device = pick_device(client)
    if device is None:
        return DEFAULT_DISPLAY_ID

    candidates = []
    if not force:
        saved = _saved_display_id()
        if saved is not None:
            candidates.append(saved)
    candidates.extend(_dumpsys_display_ids(client, device))
    for display_id in KNOWN_DISPLAY_IDS:
        if display_id not in candidates:
            candidates.append(display_id)

    for display_id in candidates:
        if _probe_display(client, device, display_id) is not None:
            _remember_display_id(display_id)
            return display_id
    return _DISPLAY_STATE.get('id') or DEFAULT_DISPLAY_ID


def current_display_id(client=None, device=None):
    """当前使用的 display id（已缓存；未探测过则现场探测一次）。"""
    if _DISPLAY_STATE.get('id') is not None:
        return _DISPLAY_STATE['id']
    return discover_display_id(client=client, device=device)


def forget_display_id():
    """丢掉缓存的 display id（抓不到画面时用）。"""
    _DISPLAY_STATE['id'] = None


def forget_screen_cache():
    """丢掉缓存的截图（切换分辨率后必须调用，否则会一直读到旧尺寸的帧）。"""
    _SCREEN_CACHE['frame'] = None
    _SCREEN_CACHE['ts'] = 0.0


def is_supported_size(width, height):
    """是否是界面上提供的那几种分辨率。"""
    try:
        size = (int(width), int(height))
    except (TypeError, ValueError):
        return False
    return size in GAME_SIZES


def format_size(size):
    """``(1920, 1080)`` → ``1920*1080``。"""
    return f'{int(size[0])}*{int(size[1])}'


def current_frame_size(client=None, device=None, force=False):
    """当前游戏画面的分辨率 (宽, 高)，抓不到返回 None。

    界面每次切页都会问一次，而一次 screencap 在 1080p 要 0.5s 以上，所以缓存最近
    一次结果；``force=True`` 时强制重新抓一帧。
    """
    if not force and _FRAME_SIZE.get('size'):
        return _FRAME_SIZE['size']
    if client is None:
        client = new_adb_client_or_none()
    if client is None:
        return None
    if device is None:
        device = pick_device(client)
    if device is None:
        return _FRAME_SIZE.get('size')
    forget_screen_cache()
    frame = screencap(client, device)
    if frame is None:
        return _FRAME_SIZE.get('size')
    height, width = frame.shape[:2]
    _FRAME_SIZE['size'] = (int(width), int(height))
    return _FRAME_SIZE['size']


def _patch_device_manager():
    from ok.device.DeviceManager import DeviceManager

    def adb_property(self):
        if self._adb is None:
            with self._adb_lock:
                if self._adb is None:
                    self._adb = new_adb_client_or_none()
        return self._adb

    def refresh_phones(self, current=False):
        # 设备刷新跑在 ok-script 的循环里：这里抛任何异常都会让界面卡在「未选择游戏」，
        # 而且每 2 秒刷一条错误日志。所以整段兜住，失败就安静等下轮刷新。
        try:
            if self.adb_capture_config is None:
                return
            device = pick_device(self.adb)
            if device is None:
                # 模拟器刚重启时 adb server 的端口会变，换一个 client 重新探测一次
                with self._adb_lock:
                    self._adb = new_adb_client_or_none(force_port_discovery=True)
                device = pick_device(self.adb)
            if device is None:
                return
            imei = PREFERRED_SERIAL
            if current:
                preferred = self.get_preferred_device()
                if preferred is not None and preferred.get('imei') != imei:
                    return
            for existing in self.device_dict.values():
                if existing.get('adb_imei') == imei:
                    return
            width, height = self.get_resolution(device)
            self.device_dict[imei] = {
                'address': device.serial, 'device': 'adb', 'connected': True, 'imei': imei,
                'nick': 'Androws', 'player_id': -1,
                'resolution': f'{width}x{height}', 'adb_imei': imei,
            }
        except Exception as exc:  # noqa: BLE001 - 刷新失败不能打断设备发现
            # 只打一行 type+message：ok 的 do_refresh 也会打 traceback，两处都出错时
            # 日志里真正有用的就是这一句原因。
            _log(f'刷新设备失败：{type(exc).__name__}: {exc}')

    def do_screencap(self, device=None):
        # 1920x1080 时一次 screencap 要 ~0.5s（模拟器侧 PNG 编码），而任务的等待循环会
        # 每 0.15~0.2s 抓一次。极短时间内的重复抓取直接复用上一帧，既省时间又不会读到
        # 太旧的画面（界面动画本身也要 0.3s 以上才稳定）。
        now = time.time()
        cached = _SCREEN_CACHE.get('frame')
        if cached is not None and now - _SCREEN_CACHE.get('ts', 0.0) < _SCREEN_CACHE_INTERVAL:
            return cached
        if device is None:
            device = self.device
        if device is None:
            device = pick_device(self.adb)
        if device is None:
            return None
        frame = screencap(self.adb, device)
        if frame is None:
            # 模拟器重启后端口和 display id 都可能变：重建 client 重新探测再抓一次
            with self._adb_lock:
                self._adb = new_adb_client_or_none(force_port_discovery=True)
            device = pick_device(self.adb)
            if device is None:
                return None
            forget_display_id()
            frame = screencap(self.adb, device)
        if frame is not None:
            _SCREEN_CACHE['frame'] = frame
            _SCREEN_CACHE['ts'] = time.time()
            height, width = frame.shape[:2]
            _FRAME_SIZE['size'] = (int(width), int(height))
        return frame

    def refresh_emulators(self, current=False):
        # 关掉 ok-script 的模拟器自动发现：它会把 MuMu / 雷电等写进设备列表，
        # 然后尝试连它们的 adb（端口不对还会拖慢启动）。这里只认 Androws。
        return {}

    def try_kill_adb(self):
        # 绝对不要杀 adb：端口由 discover_port() 自动探测，杀掉 daemon 只会让游戏暂时连不上。
        from ok.util.logger import Logger
        Logger.get_logger(__name__).debug('skip killing adb (Androws server is managed by the emulator)')

    def adb_kill_server(self, kill_server=True):
        return None

    def adb_start_package(self, package=None, *args, **kwargs):
        device = self.device or pick_device(self.adb)
        if device is None:
            return False
        if package in (None, DNF_PACKAGE):
            device.shell(f'am start -n {DNF_ACTIVITY}')
        else:
            device.shell(f'monkey -p {package} -c android.intent.category.LAUNCHER 1')
        return True

    DeviceManager.adb = property(adb_property)
    DeviceManager.refresh_phones = refresh_phones
    DeviceManager.refresh_emulators = refresh_emulators
    DeviceManager.do_screencap = do_screencap
    DeviceManager.try_kill_adb = try_kill_adb
    DeviceManager.adb_kill_server = adb_kill_server
    DeviceManager.adb_start_package = adb_start_package


def _patch_adb_interaction():
    import cv2

    from ok.device.interaction_methods.adb import ADBInteraction
    from ok.device.interaction_methods.keys import ADB_KEY_MAP

    def click(self, x=-1, y=-1, move_back=False, name=None, down_time=0.01, move=True, key=None):
        if x < 0 or y < 0:
            from ok.util.logger import Logger
            Logger.get_logger(__name__).warning(f'skip click on invalid coordinate {x} {y}')
            return
        self.device_manager.shell(f'input -d {display_for_input()} tap {round(x)} {round(y)}')

    def swipe(self, from_x, from_y, to_x, to_y, duration, settle_time=0):
        duration = int(duration)
        if duration <= 30:
            self.click(from_x, from_y)
            return
        self.device_manager.shell(
            f'input -d {display_for_input()} swipe {round(from_x)} {round(from_y)} {round(to_x)} {round(to_y)} {duration}')

    def send_key(self, key, down_time=0.02, hwnd=None):
        if key in ADB_KEY_MAP:
            key = ADB_KEY_MAP[key]
        self.device_manager.shell(f'input -d {display_for_input()} keyevent {key}')

    def input_text(self, text):
        self.device_manager.shell(f'input -d {display_for_input()} text {text}')

    ADBInteraction.click = click
    ADBInteraction.swipe = swipe
    ADBInteraction.send_key = send_key
    ADBInteraction.input_text = input_text
    return cv2


def guard_check_device_error(original):
    """包装 ok 的 ``StartController.check_device_error``。

    ok-script 的这个方法先取 ``device['nick']`` 再判断 ``if not device``，所以一个设备都
    没选上时会抛 ``TypeError: 'NoneType' object is not subscriptable``，用户只能看到这句
    玄学错误。这里先判空，给出「没有选择游戏」的正常提示。
    """

    def check_device_error(self):
        from ok import og

        try:
            device = og.device_manager.get_preferred_device()
        except Exception:  # noqa: BLE001 - 取设备失败就当成没设备
            device = None
        if not device:
            return self.tr('No game selected!')
        return original(self)

    check_device_error._dnf_guarded = True
    return check_device_error


def _patch_start_controller():
    from ok.core.start_controller import StartController

    current = StartController.check_device_error
    if getattr(current, '_dnf_guarded', False):
        return
    StartController.check_device_error = guard_check_device_error(current)


def install():
    """打上 Androws 适配补丁，可重复调用。"""
    if getattr(install, '_installed', False):
        return
    _patch_device_manager()
    _patch_adb_interaction()
    try:
        _patch_start_controller()
    except Exception as exc:  # noqa: BLE001 - ok 版本差异不该让应用起不来
        _log(f'补丁 StartController 失败：{exc!r}')
    install._installed = True

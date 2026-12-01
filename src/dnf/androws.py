"""腾讯 Androws 模拟器 + DNF 手游的 ok-script 适配层。

ok-script 默认假设目标是 127.0.0.1:5037 的普通 adb 设备，截图与点击都不带 display 参数；
而 DNF 手游跑在 Androws 的 ``display 2``（HDMI 虚拟屏）上：

* Androws 自带的 adb server 监听的是 **5038** 端口（5037 上没有 daemon）；
* ``screencap -p`` 不加 ``-d 2`` 只能抓到 480x320 的安卓桌面，必须 ``screencap -p -d 2``（1360x762）；
* ``input tap`` 也必须带 ``-d 2``，并且坐标与截图坐标 **1:1 恒等**。

因此本模块在 ``ok.OK(...).start()`` 之前打补丁：把 ok-script 的 adb 客户端指向 5038，
把截图和所有输入指令都补上 ``-d 2``。所有适配都集中在 :func:`install`。
"""

import glob
import os
import re

#: Androws 自带 adb server 的端口（5037 上没有 daemon，误用会拉起一个新的 server 并杀掉 Androws 的）
ADB_SERVER_PORT = 5038
#: DNF 手游所在的 display id（display 2，1360x762）
DISPLAY_ID = 2
#: 设备序列号（Androws 的 uuid 可能变，这里用作首选，找不到时退化为第一个设备）
PREFERRED_SERIAL = 'emulator-5554'
#: DNF 手游包名与主 Activity
DNF_PACKAGE = 'com.tencent.tmgp.dnf'
DNF_ACTIVITY = 'com.tencent.tmgp.dnf/com.tencent.tmgp.dnf.DNFMainActivity'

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
    """定位 Androws 自带的 adb.exe（按版本号取最新，可用环境变量 DNFM_ADB_PATH 覆盖）。"""
    override = os.getenv('DNFM_ADB_PATH')
    if override and os.path.isfile(override):
        return override
    candidates = []
    for pattern in _ADB_GLOBS:
        candidates.extend(p for p in glob.glob(pattern) if os.path.isfile(p))
    if not candidates:
        raise FileNotFoundError(
            '未找到 Androws 自带的 adb.exe，请确认腾讯 Androws 模拟器已安装（可用 DNFM_ADB_PATH 指定）')
    return max(candidates, key=_version_key)


def adb_path():
    """返回 adb.exe 路径（结果缓存，避免每次 glob）。"""
    cached = getattr(adb_path, '_cached', None)
    if cached and os.path.isfile(cached):
        return cached
    path = find_adb()
    adb_path._cached = path
    return path


def new_adb_client():
    """创建指向 Androws adb server（5038）的 adbutils 客户端。"""
    import adbutils

    # 必须让 adbutils 使用 Androws 自带的 adb 客户端：客户端/服务端版本不一致时，
    # adbutils 会尝试 start-server 并杀掉 Androws 的 daemon。
    os.environ['ADBUTILS_ADB_PATH'] = adb_path()
    return adbutils.AdbClient(host='127.0.0.1', port=ADB_SERVER_PORT, socket_timeout=4)


def pick_device(client):
    """挑选 DNF 手游所在的设备：优先 5038 上的首选 serial，否则第一个已安装 DNF 的设备。"""
    try:
        devices = list(client.iter_device())
    except Exception:
        return None
    if not devices:
        return None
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


def screencap(client, device, display_id=DISPLAY_ID):
    """按 display 抓一帧（BGR ndarray），失败返回 None。"""
    import cv2
    import numpy as np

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


def _patch_device_manager():
    from ok.device.DeviceManager import DeviceManager

    def adb_property(self):
        if self._adb is None:
            with self._adb_lock:
                if self._adb is None:
                    self._adb = new_adb_client()
        return self._adb

    def refresh_phones(self, current=False):
        if self.adb_capture_config is None:
            return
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

    def do_screencap(self, device=None):
        if device is None:
            device = self.device
        if device is None:
            device = pick_device(self.adb)
        if device is None:
            return None
        return screencap(self.adb, device, DISPLAY_ID)

    def refresh_emulators(self, current=False):
        # 关掉 ok-script 的模拟器自动发现：它会把 MuMu / 雷电等写进设备列表，
        # 然后尝试连它们的 adb（端口不对还会拖慢启动）。这里只认 Androws。
        return {}

    def try_kill_adb(self):
        # 绝对不要杀 adb：如果拉起来的是 5037 上的通用 adb，Androws 的 5038 daemon 会被顶掉。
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
        self.device_manager.shell(f'input -d {DISPLAY_ID} tap {round(x)} {round(y)}')

    def swipe(self, from_x, from_y, to_x, to_y, duration, settle_time=0):
        duration = int(duration)
        if duration <= 30:
            self.click(from_x, from_y)
            return
        self.device_manager.shell(
            f'input -d {DISPLAY_ID} swipe {round(from_x)} {round(from_y)} {round(to_x)} {round(to_y)} {duration}')

    def send_key(self, key, down_time=0.02, hwnd=None):
        if key in ADB_KEY_MAP:
            key = ADB_KEY_MAP[key]
        self.device_manager.shell(f'input -d {DISPLAY_ID} keyevent {key}')

    def input_text(self, text):
        self.device_manager.shell(f'input -d {DISPLAY_ID} text {text}')

    ADBInteraction.click = click
    ADBInteraction.swipe = swipe
    ADBInteraction.send_key = send_key
    ADBInteraction.input_text = input_text
    return cv2


def install():
    """打上 Androws 适配补丁，可重复调用。"""
    if getattr(install, '_installed', False):
        return
    _patch_device_manager()
    _patch_adb_interaction()
    install._installed = True

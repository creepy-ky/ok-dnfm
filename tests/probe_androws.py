"""一次性探测脚本：验证 Androws 截图/模板缩放假设。

用法: .venv\\Scripts\\python.exe tests\\probe_androws.py
"""
import glob
import os
import subprocess
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.dnf.androws import DEFAULT_ADB_PORT, adb_devices, adb_path, discover_port  # noqa: E402

DISPLAY_ID = "2"
PROBE = os.path.join(ROOT, ".probe")
MAA_IMAGE = r"D:\WorkSpace\MAA-DNFm\resource\base\image"
SCALE = 1360 / 1300


def find_adb():
    try:
        return adb_path()
    except FileNotFoundError:
        return "adb"


def shot(adb, port):
    # serial 不一定叫 emulator-5554：adb connect 挂上来的设备是 <虚拟机IP>:5555
    online = [serial for serial, state in adb_devices(port) if state == "device"]
    serial = "emulator-5554" if "emulator-5554" in online else (online[0] if online else None)
    args = [adb, "-P", str(port)] + (["-s", serial] if serial else [])
    out = subprocess.run(args + ["exec-out", f"screencap -p -d {DISPLAY_ID}"],
                         capture_output=True, check=True)
    img = cv2.imdecode(np.frombuffer(out.stdout, np.uint8), cv2.IMREAD_COLOR)
    return img


def main():
    os.makedirs(PROBE, exist_ok=True)
    adb = find_adb()
    port = discover_port() or DEFAULT_ADB_PORT
    print("adb =", adb)
    print("port =", port)
    img = shot(adb, port)
    print("frame shape", None if img is None else img.shape)
    if img is None:
        return 1
    cv2.imwrite(os.path.join(PROBE, "shot.png"), img)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    results = []
    for path in sorted(glob.glob(os.path.join(MAA_IMAGE, "**", "*.png"), recursive=True)):
        name = os.path.relpath(path, MAA_IMAGE).replace("\\", "/")[:-4]
        tpl = cv2.imread(path)
        if tpl is None:
            continue
        for scale in (SCALE, 1.0):
            tpl_s = cv2.resize(tpl, None, fx=scale, fy=scale,
                               interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
            if tpl_s.shape[0] > gray.shape[0] or tpl_s.shape[1] > gray.shape[1]:
                continue
            g = cv2.cvtColor(tpl_s, cv2.COLOR_BGR2GRAY)
            res = cv2.matchTemplate(gray, g, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)
            results.append((name, scale, max_val, max_loc, tpl_s.shape))

    results.sort(key=lambda r: -r[2])
    print(f"{'name':<34}{'scale':>7}{'score':>8}   loc")
    for name, scale, score, loc, shape in results:
        if score < 0.5:
            continue
        print(f"{name:<34}{scale:>7.4f}{score:>8.3f}   {loc} {shape[1]}x{shape[0]}")

    # 标注图
    debug = img.copy()
    for name, scale, score, loc, shape in results:
        if score >= 0.7:
            cv2.rectangle(debug, loc, (loc[0] + shape[1], loc[1] + shape[0]), (0, 255, 0), 2)
            cv2.putText(debug, f"{score:.2f}", (loc[0], max(loc[1] - 4, 10)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
    cv2.imwrite(os.path.join(PROBE, "matched.png"), debug)
    print("saved", os.path.join(PROBE, "matched.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())

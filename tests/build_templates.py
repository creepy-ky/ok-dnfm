"""把 MAA 版项目的模板图片转换成 ok-script 的模板素材。

ok-script 的模板文件名带几何信息：``<名字>_<参考宽>x<参考高>_<x>_<y>.png``，
参考分辨率用 1360x762（Androws display 2 的游戏画面），x/y 取 MAA 项目里的 ROI 坐标换算而来。

用法（在项目根目录）：``.venv\\Scripts\\python.exe tests\\build_templates.py``
"""

import glob
import json
import os
import sys

import cv2

APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_ROOT)

from src.dnf.regions import REGIONS  # noqa: E402

MAA_IMAGE_ROOT = r'D:\WorkSpace\MAA-Dnfm\resource\base\image'
TARGET_FOLDER = os.path.join(APP_ROOT, 'assets', 'templates')
FRAME_WIDTH, FRAME_HEIGHT = 1360, 762
MAA_WIDTH, MAA_HEIGHT, MAA_TOP = 1300, 768, 40
SCALE_X = FRAME_WIDTH / MAA_WIDTH
SCALE_Y = FRAME_HEIGHT / (MAA_HEIGHT - MAA_TOP)


def template_position(name, width, height):
    """按 MAA ROI 算出模板在 1360x762 画面中的落点。"""
    roi = REGIONS.get(name)
    if roi is None:
        return 0, 0
    x, y, w, h = roi
    px = int(round(x * SCALE_X))
    py = int(round(max(y - MAA_TOP, 0) * SCALE_Y))
    return min(px, FRAME_WIDTH - width), min(py, FRAME_HEIGHT - height)


def convert_all():
    os.makedirs(TARGET_FOLDER, exist_ok=True)
    for old in glob.glob(os.path.join(TARGET_FOLDER, '*.png')):
        os.remove(old)
    converted = []
    for path in sorted(glob.glob(os.path.join(MAA_IMAGE_ROOT, '**', '*.png'), recursive=True)):
        name = os.path.splitext(os.path.basename(path))[0]
        image = cv2.imread(path)
        if image is None:
            print(f'[skip] 读不出图片 {path}')
            continue
        height, width = image.shape[:2]
        new_width = max(1, int(round(width * SCALE_X)))
        new_height = max(1, int(round(height * SCALE_Y)))
        resized = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA
                             if SCALE_X < 1 else cv2.INTER_LINEAR)
        px, py = template_position(name, new_width, new_height)
        out_name = f'{name}_{FRAME_WIDTH}x{FRAME_HEIGHT}_{px}_{py}.png'
        cv2.imwrite(os.path.join(TARGET_FOLDER, out_name), resized)
        converted.append(out_name)
    return converted


def write_empty_coco():
    """保持一个合法的空 COCO 文件，模板走 assets/templates 目录扫描。"""
    path = os.path.join(APP_ROOT, 'assets', 'coco_annotations.json')
    with open(path, 'w', encoding='utf-8') as file:
        json.dump({'images': [], 'annotations': [], 'categories': []}, file, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    names = convert_all()
    write_empty_coco()
    print(f'共转换 {len(names)} 个模板到 {TARGET_FOLDER}')

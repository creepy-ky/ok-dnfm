import os

from ok import ConfigOption

from src.dnf.androws import install as install_androws


def _disable_pyappify_update_check():
    """没通过 PyAppify 安装时，GUI 的「检查更新」会抛 RuntimeError，这里把它变成「没有可用版本」。

    ok-script 的 AboutTab 用 ``pyappify.get_version_list`` 建更新卡片，而这份 pyappify 只是
    运行时库（没有安装器写入的 app_version / 版本清单），调用会报
    ``PyAppify does not support checking for updates for pyappify_version: None``。
    把它替换成返回空列表的函数，界面就只显示「没有可用版本」，不再刷错误日志。
    """
    try:
        import pyappify
    except Exception:  # pragma: no cover - 没装 qt 依赖时不需要补丁
        return
    if getattr(pyappify, 'app_version', None):
        return  # 真·PyAppify 安装，保留官方更新能力

    def _no_versions(*_args, **_kwargs):
        return []

    pyappify.get_version_list = _no_versions


# 必须先打上 Androws 的 adb 适配补丁（5038 端口 + display 2），再让 ok-script 初始化设备
install_androws()
_disable_pyappify_update_check()

version = "1.0.0"
# 上传时由 scripts/bump_version.py 与 pyproject.toml 同步，打包时 PyAppify 也可能覆盖

gui_config = {
    'type': 'qt',
    'window_size': {
        'width': 1200,
        'height': 800,
        'min_width': 700,
        'min_height': 500,
    },
}

# 默认勾选项：只对「批量-角色日常」里没有单独配置的角色生效
# （批量任务会按角色名单为每个角色生成一组独立勾选）
daily_option = ConfigOption('Daily Tasks', {
    'Shop Special Follow': True,
    'World Daily Shout': True,
    'Mail Claim': True,
    'Mystic Shop': True,
    'Dismantle Gear': True,
}, description='默认日常：角色没有单独勾选时使用这套（批量-角色日常）')

config = {
    'custom_tasks': False,
    'debug': False,
    'gui': gui_config,
    'config_folder': 'configs',
    'global_configs': [daily_option],
    'gui_icon': 'icons/icon.png',
    'wait_until_before_delay': 0,
    'wait_until_check_delay': 0,
    'wait_until_settle_time': 0,
    'ocr': {
        'lib': 'onnxocr',
        'auto_simplify': True,
        'params': {
            'use_openvino': True,
        }
    },
    # 只使用腾讯 Androws 模拟器：设备由 src/dnf/androws.py 接管（adb server 5038, display 2）
    'adb': {},
    'start_timeout': 120,
    'supported_resolution': {
        'ratio': '16:9',
        'min_size': (1280, 720),
        'resize_to': [(1360, 762)],
    },
    'screenshots_folder': "screenshots",
    'gui_title': 'DNF 手游助手',
    'template_matching': {
        'coco_feature_json': os.path.join('assets', 'coco_annotations.json'),
        'default_horizontal_variance': 0.002,
        'default_vertical_variance': 0.002,
        'default_threshold': 0.8,
    },
    'version': version,
    'my_app': ['src.globals', 'Globals'],
    'onetime_tasks': [
        ["src.tasks.dnf_shop", "DnfShopSpecialFollowTask"],
        ["src.tasks.dnf_shout", "DnfWorldDailyShoutTask"],
        ["src.tasks.dnf_mail", "DnfMailClaimTask"],
        ["src.tasks.dnf_mystic", "DnfMysticShopTask"],
        ["src.tasks.dnf_dismantle", "DnfDismantleTask"],
        ["src.tasks.dnf_char", "DnfSwitchCharacterTask"],
        ["src.tasks.dnf_char", "DnfBatchDailyTask"],
        ["ok", "DiagnosisTask"],
    ],
}

"""精简日志输出：丢掉框架的噪音行，只留下任务过程。

ok-script 会把大量和任务无关的行写进 ``logs/ok-script.log``（GUI 的「日志」页读的
就是这个文件），比如每次读模板都打印一条 assets 绝对路径、窗口每次移动都打一行几何
信息、每次 OCR 初始化又是十几行……这些对排查任务问题没有帮助，却把真正的任务日志
淹没了。

这里给 ``logging.getLogger("ok")`` 的 handler 挂一个过滤器：handler 级别的过滤器对
所有经它写出的记录生效（父 logger 的过滤器不会作用于子 logger 传播上来的记录，所以
只能挂在 handler 上）。

设环境变量 ``DNFM_VERBOSE_LOGS=1`` 可关掉过滤，看框架的完整日志。
"""

from __future__ import annotations

import logging
import os

# 消息里出现这些片段就丢掉（框架内部噪音）
NOISE_PARTS = (
    'FeatureSet:read_from_json ',  # 每读一次模板就打一条 assets 绝对路径
    'FeatureSet:FeatureSet: Width and height changed',  # 帧尺寸变化
    'screenshot:remove_old_files ',  # 截图目录清理
    'handler:handler stopping ',  # 关闭时的刷屏
    'MainWindow:Window geometry updated',  # 窗口每次移动/缩放
    'ok:do_init, config: {',  # 启动时整份配置 dump
    'ok:SetProcessDpiAwareness',  # 启动诊断
    'ok:use_dml result is',  # 启动诊断
    'ok:pyappify  app_version',  # 启动诊断
    'gpu_driver_settings:',  # 显卡滤镜/HDR 探测，一次 7 行
    'start_controller:do_start: call do_refresh',
    'start_controller:start_device: ',  # 和 use adb capture 重复
    'start_controller:check_device_error',  # 「not connected」这句在已连接时也打，容易误导
    'start_controller:test check_device_error',
    'install ocr translations error for',  # INFO 级别却写着 error，容易误判
    'start_controller:enabled task <',  # 打的是对象地址
    'DeviceManager:adb_connect already connected',  # 每次刷新设备都重复
    'DeviceManager:__init__ ',  # 设备管理器构造
    'pyappify_startup:get_startup_version_change',  # 每次启动/检查更新都打一遍
    'TaskExecutor:queued onetime_task',  # 任务排队信息（下面还有一行「开始执行」）
    'TaskExecutor:get queued onetime_task',
    'TaskExecutor:start execute',
    'TaskExecutor:Executor destroy',
    'ok:run one-time task without ui',  # 收尾那行 task finished 已经说明跑完了
    # 手动停止是正常操作：框架会把「任务被禁用→抛 TaskDisabledException」这两行按 INFO 打出来，
    # 我们自己已经会打「已停止（已跑 N 个角色）」，这里不再重复，免得被当成报错。
    'TaskExecutor:TaskDisabledException, continue',
    'is disabled, raise Exception',
)

# 超长行（主要是启动时的配置 dump）截断，日志页不用横向拖
MAX_MESSAGE_CHARS = 320

# OCR 初始化那一大段只保留首尾两行
OCR_INIT_THREAD = 'DefaultOCRInit'
OCR_INIT_KEEP = ('start init default ocr', 'default ocr init end')

#: 任务类名 → 界面上显示的任务名（日志里给任务行打上中文任务名）
TASK_LABELS = {
    'DnfBatchDailyTask': '批量-角色日常',
    'DnfShopSpecialFollowTask': '商城-特别关注',
    'DnfWorldDailyShoutTask': '世界-每日喊话',
    'DnfMailClaimTask': '邮件-角色邮件',
    'DnfMysticShopTask': '刷新-神秘商店',
    'DnfDismantleTask': '分解-装备分解',
    'DnfSwitchCharacterTask': '切换-下个角色',
    'DiagnosisTask': '诊断',
    'DiagTask': '诊断',
}


def _current_character_tag() -> str:
    """当前角色（由批量/切换任务写入状态文件），读不到就不显示。"""
    try:
        from src.dnf import daily_state
        index = daily_state.current_index()
        if index is None:
            return ''
        return daily_state.format_character(int(index))
    except Exception:  # noqa: BLE001 - 日志装饰失败不能影响业务
        return ''


def decorate_message(message: str) -> str:
    """给日志行加分类前缀，让日志页一眼看出是任务日志还是系统日志。

    - 任务日志：``[任务][02.芙若芊芷茹芸][商店-特别关注] 原始内容``
    - 系统日志：``[系统] 原始内容``

    同一条记录会依次经过 ok logger 的多个 handler（stdout/stderr/文件），
    每个 handler 都会过滤一次，所以这里要做成幂等的。
    """
    if message.startswith('[任务] ') or message.startswith('[系统] '):
        return message
    head, sep, body = message.partition(':')
    if sep and head.endswith('Task') and head.replace('_', '').isalnum():
        label = TASK_LABELS.get(head, head)
        character = _current_character_tag()
        parts = ['[任务]']
        if character:
            parts.append(f'[{character}]')
        parts.append(f'[{label}]')
        return ' '.join(parts) + f' {body.lstrip()}'
    return f'[系统] {message}'


_installed = False


class NoiseFilter(logging.Filter):
    """把框架噪音丢掉，其余加上「任务/系统」前缀后放行。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # 消息格式坏了就别拦，交给后面
            return True
        for part in NOISE_PARTS:
            if part in message:
                return False
        if record.threadName == OCR_INIT_THREAD:
            if not any(keep in message for keep in OCR_INIT_KEEP):
                return False
            record.msg = decorate_message(message)
            record.args = ()
            return True
        if message.startswith('ok:ok-script init'):
            # 这行后面跟着整份配置 dump，只留版本、入口和 pid
            message = message.split(' config:')[0]
        if len(message) > MAX_MESSAGE_CHARS:
            # 主要是启动那行把整份配置 dump 出来，截断后日志页不用横向拖
            message = message[:MAX_MESSAGE_CHARS] + ' …'
        record.msg = decorate_message(message)
        record.args = ()
        return True


_filter = NoiseFilter()

# 装过滤器时确定一次：VERBOSE 模式下 apply() 也不能再把过滤器挂回去
_active = True


def apply() -> None:
    """把过滤器补到 ``ok`` logger 现有的每个 handler 上（幂等）。

    ``config_logger()`` 会重建 stdout handler 并清空它的过滤器，所以每次任务初始化时
    再补一遍，命令行和 GUI 的日志才一致。
    """
    if not _active:
        return
    logger = logging.getLogger('ok')
    # 挂在 logger 上最稳：``config_logger()`` 重建 handler、清空 handler.filters 都不影响
    if _filter not in logger.filters:
        logger.addFilter(_filter)
    for handler in list(logger.handlers):
        if any(isinstance(existing, NoiseFilter) for existing in handler.filters):
            continue
        handler.addFilter(_filter)


def install(verbose: bool | None = None) -> bool:
    """挂上过滤器，返回是否真的启用（已装过/VERBOSE 模式返回 False）。"""
    global _installed
    global _active
    if _installed:
        apply()
        return False
    if verbose is None:
        verbose = os.environ.get('DNFM_VERBOSE_LOGS') == '1'
    _installed = True
    _active = not verbose
    if verbose:
        return False

    logger = logging.getLogger('ok')
    apply()
    # config_logger() 之后还会再往这个 logger 上挂 handler，所以把 addHandler 也接一层
    original_add_handler = logger.addHandler

    def add_handler(handler):
        if not any(isinstance(existing, NoiseFilter) for existing in handler.filters):
            handler.addFilter(_filter)
        return original_add_handler(handler)

    logger.addHandler = add_handler
    return True


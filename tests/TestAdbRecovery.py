"""adb server 僵死恢复与 show_toast 调用签名的回归测试。"""

import ast
import glob
import io
import os
import unittest

from src.dnf import androws


class TestStaleAdbServer(unittest.TestCase):
    """adb server 活着却没设备时的重启判定。"""

    def test_first_empty_just_records_time(self):
        restart, since = androws.stale_server_decision(100.0, 0.0, 0.0, True)
        self.assertFalse(restart)
        self.assertEqual(100.0, since)

    def test_within_grace_does_not_restart(self):
        restart, since = androws.stale_server_decision(110.0, 100.0, 0.0, True)
        self.assertFalse(restart)
        self.assertEqual(100.0, since)

    def test_restarts_after_grace_when_emulator_runs(self):
        restart, since = androws.stale_server_decision(130.0, 100.0, 0.0, True)
        self.assertTrue(restart)
        self.assertEqual(100.0, since)

    def test_throttles_repeated_restarts(self):
        restart, _ = androws.stale_server_decision(140.0, 100.0, 120.0, True)
        self.assertFalse(restart)

    def test_does_not_restart_without_emulator(self):
        restart, _ = androws.stale_server_decision(130.0, 100.0, 0.0, False)
        self.assertFalse(restart)

    def test_pick_device_returns_none_when_nothing_listens(self):
        class _Client:
            def iter_device(self):
                return []

        original = androws.adb_handshake
        androws.adb_handshake = lambda *a, **k: False
        try:
            self.assertIsNone(androws.pick_device(_Client()))
        finally:
            androws.adb_handshake = original

    def test_pick_device_accepts_none_client(self):
        self.assertIsNone(androws.pick_device(None))

    def test_pick_device_swallows_unexpected_errors(self):
        """设备刷新跑在 ok 的循环里，任何异常都必须变成 None 而不是冒上去。"""
        original = androws._pick_device

        def boom(_client):
            raise TypeError("'NoneType' object is not subscriptable")

        androws._pick_device = boom
        try:
            self.assertIsNone(androws.pick_device(object()))
        finally:
            androws._pick_device = original

    def test_new_adb_client_or_none_swallows_missing_adb(self):
        original = androws.new_adb_client
        androws.new_adb_client = lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError('no adb'))
        try:
            self.assertIsNone(androws.new_adb_client_or_none())
        finally:
            androws.new_adb_client = original

    def test_adb_path_or_none_swallows_missing_adb(self):
        original = androws.find_adb
        androws.find_adb = lambda: (_ for _ in ()).throw(FileNotFoundError('no adb'))
        original_cached = getattr(androws.adb_path, '_cached', None)
        if hasattr(androws.adb_path, '_cached'):
            delattr(androws.adb_path, '_cached')
        try:
            self.assertIsNone(androws._adb_path_or_none())
        finally:
            androws.find_adb = original
            if original_cached is not None:
                androws.adb_path._cached = original_cached

    def test_find_adb_honours_env_override(self):
        import sys

        previous = os.environ.get('DNFM_ADB_PATH')
        os.environ['DNFM_ADB_PATH'] = sys.executable
        try:
            self.assertEqual(sys.executable, androws.find_adb())
        finally:
            if previous is None:
                os.environ.pop('DNFM_ADB_PATH', None)
            else:
                os.environ['DNFM_ADB_PATH'] = previous

    def test_registry_lookup_never_raises(self):
        self.assertIsInstance(androws._adb_from_registry(), list)


class TestToastCalls(unittest.TestCase):
    """show_toast(parent, message) 必须带 parent，否则运行时报 TypeError。"""

    def test_show_toast_always_passes_parent(self):
        problems = []
        for path in glob.glob(os.path.join('src', 'ui', '*.py')):
            tree = ast.parse(io.open(path, encoding='utf-8').read(), filename=path)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                name = getattr(func, 'id', None) or getattr(func, 'attr', None)
                if name != 'show_toast':
                    continue
                first = node.args[0] if node.args else None
                if not isinstance(first, ast.Name) or first.id not in ('self', 'parent', 'widget'):
                    problems.append('%s:%s' % (path, node.lineno))
        self.assertEqual([], problems, 'show_toast 没有传第一个 parent 参数')


class TestCheckDeviceErrorGuard(unittest.TestCase):
    """ok 的 check_device_error 在没选设备时会 None['nick'] 崩，必须被挡掉。"""

    def _make_self(self):
        class _Self:
            def tr(self, text):
                return text

        return _Self()

    def test_returns_no_game_selected_when_device_missing(self):
        import ok

        class _Original:
            def __call__(self):
                raise AssertionError('原方法不该被调用')

        original = androws.guard_check_device_error(_Original())
        previous = ok.og.device_manager
        ok.og.device_manager = type('DM', (), {'get_preferred_device': lambda self: None})()
        try:
            self.assertEqual('No game selected!', original(self._make_self()))
        finally:
            ok.og.device_manager = previous

    def test_delegates_when_device_present(self):
        import ok

        sentinel = object()

        def original(self):
            return sentinel

        original._dnf_guarded = False
        guarded = androws.guard_check_device_error(original)
        previous = ok.og.device_manager
        ok.og.device_manager = type(
            'DM', (), {'get_preferred_device': lambda self: {'nick': 'Androws', 'device': 'adb'}})()
        try:
            self.assertIs(sentinel, guarded(self._make_self()))
        finally:
            ok.og.device_manager = previous


if __name__ == '__main__':
    unittest.main()

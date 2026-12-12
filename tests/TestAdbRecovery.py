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


if __name__ == '__main__':
    unittest.main()

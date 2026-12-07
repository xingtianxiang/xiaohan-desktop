"""System-wide behavior without writing the test runner's desktop cursor state."""
from io import BytesIO
import unittest
from unittest.mock import Mock

from shell.cursor_theme import ROLES
from shell.system_cursors import serve, SYSTEM_IDS


class SystemCursorTests(unittest.TestCase):
    def setUp(self):
        self.native = Mock()
        self.native.load.side_effect = lambda role, size: role
        self.replies = BytesIO()

    def run_session(self):
        serve(self.native, BytesIO(b'48\n'), self.replies)

    def test_eof_restores_after_all_roles_are_ready(self):
        self.run_session()
        self.assertEqual(set(SYSTEM_IDS), set(ROLES))
        self.assertEqual(self.replies.getvalue(), b'ready\n')
        self.assertEqual([c.args for c in self.native.replace.call_args_list],
                         [(role, role) for role in SYSTEM_IDS])
        self.assertEqual([c.args for c in self.native.load.call_args_list],
                         [(role, 48) for role in SYSTEM_IDS])
        self.native.reload.assert_called_once()
        self.native.user.DestroyCursor.assert_not_called()

    def test_partial_apply_restores_and_releases_unconsumed_handles(self):
        self.native.replace.side_effect = [None, OSError('role unavailable')]
        with self.assertRaisesRegex(OSError, 'unavailable'):
            self.run_session()
        self.assertEqual(self.replies.getvalue(), b'')
        self.native.reload.assert_called_once()
        self.assertEqual([c.args[0] for c in self.native.user.DestroyCursor.call_args_list],
                         list(SYSTEM_IDS)[1:])

    def test_missing_image_does_not_touch_desktop(self):
        self.native.load.side_effect = ['handle', OSError('missing')]
        with self.assertRaisesRegex(OSError, 'missing'):
            self.run_session()
        self.native.replace.assert_not_called()
        self.native.reload.assert_not_called()
        self.native.user.DestroyCursor.assert_called_once_with('handle')

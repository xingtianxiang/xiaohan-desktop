import os
from pathlib import Path
import tempfile
import tkinter as tk
import unittest

from core.paths import ASSETS
from shell.cursor_theme import CursorTheme, ROLES


@unittest.skipUnless(os.name == 'nt', 'Windows cursor resources')
class CursorThemeTests(unittest.TestCase):
    def test_system_roles_and_toggle(self):
        from contextlib import chdir

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            theme = CursorTheme(root, True)
            self.assertEqual(Path.cwd(), Path(folder))
            entry = tk.Entry(root)
            theme.apply(entry)
            self.assertEqual(str(entry.cget('cursor')), theme.specs['IBeam'])
            for role in ROLES:
                with self.subTest(role=role):
                    data = (ASSETS / 'cursors' / (role + '.cur')).read_bytes()
                    self.assertEqual([data[i] for i in (6, 22, 38)], [32, 48, 64])
                    theme.role(root, role)
                    if role in theme.preview_handles:
                        self.assertTrue(theme.preview_handles[role])
                    else:
                        self.assertEqual(str(root.cget('cursor')), theme.specs[role])
            theme.role(root, 'Arrow')
            theme.set_enabled(False)
            self.assertEqual(str(root.cget('cursor')), '')
            theme.set_enabled(True)
            self.assertEqual(str(root.cget('cursor')), theme.specs['Arrow'])

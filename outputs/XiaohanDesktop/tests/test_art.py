"""Painted menu icons: a missing file returns None, a found one is scaled into its box."""
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from PIL import Image

from features import art


class PictureTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        patcher = mock.patch.object(art, 'ASSETS', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        art.picture.cache_clear()
        self.addCleanup(art.picture.cache_clear)

    def paint(self, name, size):
        path = self.root/f'{name}.png'
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGBA', size, (200, 80, 60, 255)).save(path)

    def test_missing_picture_is_none(self):
        self.assertIsNone(art.picture('ui/tools/feed', (44, 40)))

    def test_picture_keeps_its_shape_inside_the_box(self):
        self.paint('ui/jobs/typist', (300, 150))
        self.assertEqual(art.picture('ui/jobs/typist', (120, 120)).size, (120, 60))

    def test_anchored_picture_fills_the_box(self):
        self.paint('ui/tools/feed', (300, 150))
        framed = art.picture('ui/tools/feed', (172, 112), 'bottom')
        self.assertEqual(framed.size, (172, 112))
        self.assertEqual(framed.getchannel('A').getbbox(), (0, 26, 172, 112))
        self.assertEqual(art.picture('ui/tools/feed', (172, 112), 'center').getchannel('A').getbbox(), (0, 13, 172, 99))


if __name__ == '__main__':
    unittest.main()

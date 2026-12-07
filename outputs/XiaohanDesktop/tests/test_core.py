import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from core.graph import GraphRegistry
from core.rules import ACTIONS, load_activities
from core.scenes import DESKTOP_SIZE, OUTDOOR_SIZE, SceneStack

APP = Path(__file__).resolve().parents[1]


class CoreBoundaryTests(unittest.TestCase):
    def test_core_runs_without_tkinter(self):
        code = ('import sys; import core.state, core.rules, core.graph, core.director, core.scenes, core.paths; '
                'print("tkinter" in sys.modules)')
        out = subprocess.run([sys.executable, '-c', code], cwd=APP, capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), 'False')


class ActivityTableTests(unittest.TestCase):
    def load(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'activities.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            return load_activities(path)

    def test_shipped_table_loads(self):
        self.assertEqual(self.load(ACTIONS), ACTIONS)

    def test_missing_activity_is_refused(self):
        data = dict(ACTIONS)
        del data['feed']
        with self.assertRaisesRegex(ValueError, 'feed'):
            self.load(data)

    def test_unknown_effect_is_refused(self):
        data = json.loads(json.dumps(ACTIONS))
        data['snack']['effects']['luck'] = 3
        with self.assertRaisesRegex(ValueError, 'snack'):
            self.load(data)

    def test_negative_duration_is_refused(self):
        data = json.loads(json.dumps(ACTIONS))
        data['walk']['duration'] = -1
        with self.assertRaisesRegex(ValueError, 'walk'):
            self.load(data)


class GraphRegistryTests(unittest.TestCase):
    def test_timing_needs_fps_or_ms(self):
        with self.assertRaisesRegex(ValueError, 'fps 或 ms'):
            GraphRegistry({'walk': {'normal': {'loop': {'frames': ['a', 'b']}}}})

    def test_ms_must_match_frames(self):
        with self.assertRaisesRegex(ValueError, 'ms'):
            GraphRegistry({'walk': {'normal': {'loop': {'frames': ['a', 'b'], 'ms': [100]}}}})

    def test_per_frame_hold_and_stage_override(self):
        graphs = GraphRegistry({'blink': {'normal': {'loop': {
            'frames': ['{p}_open', '{p}_shut'], 'ms': [900, 100],
            'by_stage': {'1': {'frames': ['{p}_wide', '{p}_shut']}}}}}})
        self.assertEqual(graphs.frame('blue', 0, 'blink', .85), 'blue_puppy_open')
        self.assertEqual(graphs.frame('blue', 0, 'blink', .95), 'blue_puppy_shut')
        self.assertEqual(graphs.frame('blue', 0, 'blink', 1.85), 'blue_puppy_open')
        self.assertEqual(graphs.frames('red', 1, 'blink'), ('red_wide', 'red_shut'))

    def test_missing_mode_and_phase_fall_back(self):
        graphs = GraphRegistry({'idle': {'normal': {'single': {'frames': ['{o}_{a}']}}}})
        self.assertEqual(graphs.frame('yellow', 1, 'idle', 3, mode='normal', phase='start'), 'yellow_adult')

    def test_unknown_mode_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'ill'):
            GraphRegistry({'idle': {'ill': {'single': {'frames': ['x']}}}})


class SceneStackTests(unittest.TestCase):
    def test_overlays_close_in_order_and_restore_size(self):
        scenes = SceneStack()
        scenes.go('outdoor')
        scenes.push('fetch', OUTDOOR_SIZE)
        scenes.push('tug', (480, 300), back=(10, 20))
        with self.assertRaises(RuntimeError):
            scenes.pop('fetch')
        self.assertEqual(scenes.pop('tug').back, (10, 20))
        self.assertEqual(scenes.top.size, OUTDOOR_SIZE)
        self.assertEqual(scenes.pop('fetch').opened_from, 'outdoor')
        with self.assertRaises(RuntimeError):
            scenes.pop('outdoor')

    def test_fetch_remembers_the_desktop_it_came_from(self):
        scenes = SceneStack()
        scenes.go('outdoor')
        self.assertEqual(scenes.push('fetch', OUTDOOR_SIZE, opened_from='desktop').opened_from, 'desktop')

    def test_going_to_a_base_closes_overlays(self):
        scenes = SceneStack()
        scenes.push('game', (420, 330), back=(0, 0))
        scenes.go('desktop')
        self.assertEqual((scenes.top.kind, scenes.top.size), ('desktop', DESKTOP_SIZE))
        self.assertIsNone(scenes.find('game'))


if __name__ == '__main__':
    unittest.main()

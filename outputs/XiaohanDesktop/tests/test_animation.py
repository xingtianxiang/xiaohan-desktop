from pathlib import Path
from types import SimpleNamespace
import hashlib
import unittest
from PIL import Image, ImageChops
from shell.pet_window import DesktopPet
from core.graph import GRAPHS, AGES
from features.care_motion import bowl_frame, snack_frame, sleep_frame
from features.mouse_play import Petting
from features.farewell import farewell_pose
from core.state import BIG, PetState, OUTFITS, STAGES
from core.scenes import SceneStack

ASSETS = Path(__file__).resolve().parents[1] / 'assets'


class AgeAnimationTests(unittest.TestCase):
    def setUp(self):
        self.app = DesktopPet.__new__(DesktopPet)
        self.app.state = PetState()
        self.app.action_started = 100
        self.app.paused = False
        self.app.pause_started = 0.
        self.app.typing = SimpleNamespace(keyboard=SimpleNamespace(error=None, last_activity=-100))
        self.app.action = None
        self.app.scenes = SceneStack()
        self.app.outing = SimpleNamespace(walk_clock=0.)
        self.app.jobs = SimpleNamespace(graph=None)
        self.app.petting = Petting()
        self.app.napping = False

    def test_all_age_outfit_frames_exist_and_fit(self):
        for name in GRAPHS.required_assets(OUTFITS):
            with self.subTest(name=name), Image.open(ASSETS / (name + '.png')) as image:
                self.assertEqual(image.size, (256, 256))
                alpha = image.getchannel('A').point(lambda a: 255 if a >= 128 else 0)
                left, top, right, bottom = alpha.getbbox()
                self.assertGreater(left, 0)
                self.assertGreater(top, 0)
                self.assertLess(right, 256)
                self.assertLess(bottom, 256)

    def test_low_needs_override_typing_but_not_care(self):
        for key,motion in (('food','hungry'),('water','thirsty'),('energy','tired')):
            for outfit in OUTFITS:
                for stage in range(len(AGES)):
                    self.app.state=PetState();self.app.state.stage=stage;self.app.state.outfit=outfit
                    self.app.state.values[key]=10;self.app.typing.keyboard.last_activity=100;self.app.action=None
                    name,typing=self.app.pose(100.1)
                    self.assertIn(name,GRAPHS.frames(outfit,stage,motion));self.assertFalse(typing)
                    self.app.action='water'
                    self.assertIn(self.app.pose(100.1)[0],GRAPHS.frames(outfit,stage,'drink'))

    def test_petting_shows_the_idle_painting_over_need_poses(self):
        for stage in range(len(AGES)):
            self.app.state=PetState();self.app.state.stage=stage;self.app.state.values['food']=10
            self.app.petting=Petting();self.app.petting.hold(100,101)
            self.assertEqual(self.app.pose(100.5),('blue_'+AGES[stage],False))
            self.assertIn(self.app.pose(103)[0],GRAPHS.frames('blue',stage,'hungry'))

    def test_napping_shows_sleep_frames_until_an_action_starts(self):
        for stage in range(len(AGES)):
            self.app.state=PetState();self.app.state.stage=stage;self.app.state.values['food']=10
            self.app.napping=True;self.app.action=None
            self.assertIn(self.app.pose(100.1)[0],GRAPHS.frames('blue',stage,'sleep'))
            self.app.action='water'
            self.assertIn(self.app.pose(100.1)[0],GRAPHS.frames('blue',stage,'drink'))
        self.app.napping=False

    def test_actions_route_to_distinct_age_art_not_scaled_adult(self):
        actions = {'feed':'eat', 'water':'drink', 'sleep':'sleep', 'walk':'walk', 'ball':'walk', 'toy':'play'}
        for outfit in OUTFITS:
            self.app.state.outfit = outfit
            for action, motion in actions.items():
                paths = []
                pixels = []
                for stage in range(len(AGES)):
                    self.app.state.stage = stage
                    self.app.action = action
                    name, typing = self.app.pose(100)
                    self.assertFalse(typing)
                    self.assertIn(name, GRAPHS.frames(outfit, stage, motion))
                    paths.append(name)
                    with Image.open(ASSETS / (name + '.png')) as image:
                        pixels.append(hashlib.sha256(image.tobytes()).hexdigest())
                self.assertEqual(len(set(paths)), len(AGES), (outfit, action))
                self.assertEqual(len(set(pixels)), len(AGES), (outfit, action))

    def test_snack_biscuit_appears_and_disappears_without_a_bowl(self):
        self.app.action = 'snack'
        for outfit in OUTFITS:
            for stage, age in enumerate(AGES):
                self.app.state.outfit, self.app.state.stage = outfit, stage
                name, typing = self.app.pose(100)
                self.assertEqual(name, f'{outfit}_{age}')
                self.assertFalse(typing)
                with Image.open(ASSETS / (name + '.png')) as source:
                    start = snack_frame(source, stage, 0)
                    bite = snack_frame(source, stage, .88)
                    done = snack_frame(source, stage, 2.8)
                self.assertTrue(ImageChops.difference(start, bite).getbbox(alpha_only=False))
                self.assertEqual(start.tobytes(), done.tobytes())
                self.assertEqual(start.crop((0, 222, 256, 256)).tobytes(),
                                 bite.crop((0, 222, 256, 256)).tobytes())

    def test_sleep_and_bowls_move_without_shifting_contact_pixels(self):
        for outfit in OUTFITS:
            for stage in range(len(AGES)):
                for pose in ('eat', 'drink', 'sleep'):
                    with self.subTest(outfit=outfit, stage=stage, pose=pose), Image.open(
                        ASSETS / (GRAPHS.frames(outfit, stage, pose)[0] + '.png')
                    ) as source:
                        moving = sleep_frame(source, 1.3) if pose == 'sleep' else bowl_frame(source, pose, stage, .26)
                        original = sleep_frame(source, 0) if pose == 'sleep' else bowl_frame(source, pose, stage, 0)
                        self.assertTrue(ImageChops.difference(original, moving).getbbox(alpha_only=False))
                        self.assertEqual(original.crop((0, 227, 256, 256)).tobytes(),
                                         moving.crop((0, 227, 256, 256)).tobytes())

    def test_farewell_changes_the_pose_and_keeps_the_paws_planted(self):
        for outfit in OUTFITS:
            for age in AGES:
                with self.subTest(outfit=outfit,age=age), Image.open(
                    ASSETS / f'{outfit}_{age}.png'
                ) as image:
                    standing=image.convert('RGBA')
                    alpha=standing.getchannel('A')
                    bounds=alpha.point(lambda a:255 if a>=128 else 0).getbbox()
                    _,top,_,bottom=bounds
                    ground=(0,round(top+.84*(bottom-top)),256,256)
                    moving=farewell_pose(standing,bounds,.48).getchannel('A')
                    self.assertTrue(ImageChops.difference(alpha,moving).getbbox())
                    self.assertEqual(alpha.crop(ground).tobytes(),moving.crop(ground).tobytes())

    def test_typing_all_stages_then_stopping_and_action_priority(self):
        for outfit in OUTFITS:
            for stage, age in enumerate(AGES):
                self.app.state.outfit, self.app.state.stage = outfit, stage
                self.app.typing.keyboard.last_activity = 100
                self.app.action = None
                name, typing = self.app.pose(100.1)
                self.assertTrue(typing)
                self.assertIn(name, GRAPHS.frames(outfit, stage, 'type'))
                self.assertEqual(self.app.pose(101), (f'{outfit}_{age}', False))
                self.app.action = 'water'
                name, typing = self.app.pose(100.2)
                self.assertFalse(typing)
                self.assertIn(name, GRAPHS.frames(outfit, stage, 'drink'))

    def test_cycles_contain_different_drawings(self):
        for outfit in OUTFITS:
            for stage in range(len(AGES)):
                for motion in GRAPHS.motions:
                    hashes = set()
                    for name in GRAPHS.frames(outfit, stage, motion):
                        hashes.add(hashlib.sha256((ASSETS / (name + '.png')).read_bytes()).hexdigest())
                    self.assertGreater(len(hashes), 1, (outfit, stage, motion))

    def test_promoting_and_changing_outfit_during_action(self):
        self.app.action = 'sleep'
        self.assertTrue(self.app.pose(100)[0].startswith('blue_puppy_sleep'))
        self.app.state.companion_seconds = STAGES[BIG][0]
        self.app.state.values['bond'] = STAGES[BIG][1]
        self.app.state.promote()
        self.app.state.select_stage(BIG)
        self.assertTrue(self.app.pose(100)[0].startswith('blue_sleep'))
        self.app.state.outfit = 'yellow'
        self.assertTrue(self.app.pose(100)[0].startswith('yellow_sleep'))

if __name__ == '__main__':
    unittest.main()

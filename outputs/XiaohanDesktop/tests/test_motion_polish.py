"""Card 1-H: body tweens, blinks, the cats' petting bend, card buttons and the compositor's reused canvas images."""
import math
import os
import tkinter as tk
import unittest
from pathlib import Path

from PIL import Image, ImageChops

from features import blink, cat_motion, companions
from features.body_motion import BOUNCE_DECAY, BREATH_DEPTH, BREATH_SECONDS, CARRY_STRETCH, HOP_PX, HOP_SECONDS, Body, stretch
from features.mouse_play import HEADS, IDLE_WAG_EVERY, IDLE_WAG_PX, idle_tail
from shell import card_ui, compositor

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
from core.graph import AGES  # noqa: E402


class BodyTests(unittest.TestCase):
    def test_breathing_stays_within_its_depth_and_repeats(self):
        body = Body()
        heights = [body.pose(t / 20, 'awake')[2] for t in range(200)]
        self.assertAlmostEqual(min(heights), 1, places=3)
        self.assertAlmostEqual(max(heights), 1 + BREATH_DEPTH['awake'], places=3)
        self.assertAlmostEqual(body.pose(1.234, 'awake')[2], body.pose(1.234 + BREATH_SECONDS['awake'], 'awake')[2])
        self.assertEqual(body.pose(5, None), (0., 1., 1.))

    def test_hop_crouches_rises_and_lands_with_a_settling_bounce(self):
        body = Body()
        body.hop(10)
        crouch = body.pose(10.04, None)
        self.assertEqual(crouch[0], 0)
        self.assertLess(crouch[2], 1)
        top = max(body.pose(10 + t / 100, None)[0] for t in range(int(HOP_SECONDS * 100)))
        self.assertAlmostEqual(top, HOP_PX, delta=.3)
        self.assertLess(body.pose(10 + HOP_SECONDS + .01, None)[2], 1)  # squashed on landing
        self.assertAlmostEqual(body.pose(10 + HOP_SECONDS + 8 * BOUNCE_DECAY, None)[2], 1, places=3)
        self.assertFalse(body.animating(10 + HOP_SECONDS + 8 * BOUNCE_DECAY))

    def test_a_carried_partner_stretches_and_a_dropped_one_squashes(self):
        body = Body()
        body.pick_up(3)
        self.assertAlmostEqual(body.pose(3.5, None)[2], 1 + CARRY_STRETCH, places=4)
        self.assertLess(body.pose(3.5, None)[1], 1)  # thinner while stretched
        body.put_down(4)
        self.assertLess(body.pose(4.001, None)[2], 1)
        self.assertTrue(body.animating(4.1))

    def test_stretch_keeps_her_feet_and_reuses_steps(self):
        art = Image.open(ASSETS / 'blue_adult.png').convert('RGBA').resize((240, 240), Image.Resampling.LANCZOS)
        same, steps = stretch(art, 1., 1.)
        self.assertIs(same, art)
        self.assertEqual(steps, (0, 0))
        taller, steps = stretch(art, 1., 1.012)
        self.assertEqual(taller.width, 240)
        self.assertEqual(taller.height, 240 + math.ceil(steps[1] / 4))
        # Her feet keep their distance from the bottom edge, which the window anchors; only the head rises.
        self.assertEqual(art.height - art.getchannel('A').getbbox()[3], taller.height - taller.getchannel('A').getbbox()[3])
        self.assertEqual(stretch(art, 1., 1.0121)[1], steps)


class BlinkTests(unittest.TestCase):
    def test_both_eyes_are_found_on_every_standing_painting(self):
        for outfit in ('blue', 'red', 'yellow'):
            for stage, age in enumerate(AGES):
                with self.subTest(outfit=outfit, age=age):
                    image = Image.open(ASSETS / f'{outfit}_{age}.png').convert('RGBA')
                    eyes = blink.find_eyes(image, HEADS[stage])
                    self.assertEqual(len(eyes), 2)
                    (lx, ly, _, _), (rx, ry, _, _) = eyes
                    cx, cy = HEADS[stage]['centre']
                    self.assertLess(lx, rx)
                    self.assertLess(max(ly, ry), cy + HEADS[stage]['radius'] * .35)

    def test_lids_only_touch_the_eyes_and_keep_the_outline(self):
        images = {}
        companions.load_art(ASSETS, images)
        for name, eyes in blink.CAT_EYES.items():
            with self.subTest(name=name):
                image = images[name]
                for level in (1, 2):
                    closed = blink.lidded(image, eyes, level)
                    changed = ImageChops.difference(image, closed).convert('RGB').getbbox()
                    self.assertIsNotNone(changed)
                    reach = max(max(hw, hh) for _, _, hw, hh in eyes) * 2 + 6
                    self.assertGreaterEqual(changed[0], min(x for x, _, _, _ in eyes) - reach)
                    self.assertLessEqual(changed[2], max(x for x, _, _, _ in eyes) + reach)
                    self.assertEqual(image.getchannel('A').tobytes(), closed.getchannel('A').tobytes())

    def test_a_blink_closes_and_opens_and_waits_between_blinks(self):
        blinker = blink.Blinker(seed=1)
        blinker.level(0)  # plans the first blink
        blinker.trigger(10)
        self.assertEqual([blinker.level(10 + t) for t in (.01, .1, .17, .25)], [1, 2, 1, 0])
        later = [blinker.level(11 + t / 10) for t in range(80)]
        self.assertIn(2, later)  # it blinks again by itself within a few seconds


class CatPettingTests(unittest.TestCase):
    def setUp(self):
        self.images = {}
        companions.load_art(ASSETS, self.images)

    def test_feet_stay_planted_while_head_ears_and_tail_move(self):
        for family, parts in cat_motion.STAND_PARTS.items():
            with self.subTest(family=family):
                image = self.images[family + '_stand']
                bent = cat_motion.petted_frame(image, cat_motion.RIGS[family], parts, 1., .2)
                self.assertEqual(image.getchannel('A').getbbox()[3], bent.getchannel('A').getbbox()[3])
                (bx, by), (tx, ty) = parts['tail']
                tail = (min(bx, tx), min(by, ty), max(bx, tx) + 1, max(by, ty) + 1)
                self.assertIsNotNone(ImageChops.difference(image.crop(tail), bent.crop(tail)).getbbox())

    def test_petting_swings_the_tail_faster_and_wider(self):
        idle = [cat_motion.tail_swing(t / 50, 0.) for t in range(100)]
        petted = [cat_motion.tail_swing(t / 50, 1.) for t in range(100)]
        crossings = lambda values: sum(1 for a, b in zip(values, values[1:]) if a * b < 0)
        self.assertGreater(crossings(petted), crossings(idle) * 3)
        self.assertGreater(max(map(abs, petted)), max(map(abs, idle)) * 2)
        wag = [idle_tail(t / 50, 0.) for t in range(int(IDLE_WAG_EVERY * 50))]
        self.assertGreater(max(map(abs, wag)), IDLE_WAG_PX * .85)
        self.assertLessEqual(max(map(abs, wag)), IDLE_WAG_PX)
        # Between sways the tail rests, so the idle painting stays the same (and cached).
        self.assertGreater(wag.count(0.), len(wag) / 3)
        self.assertEqual(idle_tail(1.3, 1.), 0.)


class CardUiTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_card_button_works_like_the_tk_buttons_it_replaces(self):
        clicks = []
        button = card_ui.CardButton(self.root, '喝水', lambda: clicks.append(1), width=6)
        self.assertEqual(button.cget('text'), '喝水')
        self.assertEqual(str(button['state']), 'normal')
        button.invoke()
        button.configure(state='disabled', text='已关闭')
        button.invoke()
        self.assertEqual(clicks, [1])
        self.assertEqual(str(button['state']), 'disabled')
        self.assertEqual(button['text'], '已关闭')
        self.assertEqual(button.cget('width'), 6)
        self.assertGreaterEqual(button.winfo_reqwidth(), 6 * button.typeface.measure('0'))

    def test_faces_and_meters_are_reused(self):
        self.assertIs(card_ui.face_photo(60, 40), card_ui.face_photo(60, 40))
        self.assertIsNot(card_ui.face_photo(60, 40, 'hover'), card_ui.face_photo(60, 40))
        self.assertEqual(card_ui.pill(50, 6, .5, '#2e796c').size, (50, 6))
        self.assertIs(card_ui.pill_photo(50, 6, .501, '#2e796c'), card_ui.pill_photo(50, 6, .499, '#2e796c'))

    @unittest.skipUnless(os.name == 'nt', 'the layered compositor is Windows only')
    def test_canvas_images_reuse_one_tk_photo_per_slot(self):
        canvas = tk.Canvas(self.root)
        compositor_active = compositor._active
        compositor._active = True
        self.addCleanup(setattr, compositor, '_active', compositor_active)
        first = compositor.canvas_image(Image.new('RGBA', (30, 20)), canvas, 'pet_sprite')
        second = compositor.canvas_image(Image.new('RGBA', (40, 20)), canvas, 'pet_sprite')
        other = compositor.canvas_image(Image.new('RGBA', (10, 10)), canvas, 'typing_flame')
        self.assertEqual(str(first), str(second))
        self.assertNotEqual(str(first), str(other))
        self.assertEqual((second.width(), second.height()), (40, 20))
        self.assertIs(compositor._sources[str(second)], second)


if __name__ == '__main__':
    unittest.main()

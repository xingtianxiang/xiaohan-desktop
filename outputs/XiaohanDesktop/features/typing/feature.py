"""She follows your typing: paws on the two big keys, the pressed key floating up and flames that grow with speed.

Only the time of the last key press, an event count and a decaying rate stay in memory. Which key went down is
read only while keycaps are shown; nothing is saved or sent anywhere.
"""
import json
from pathlib import Path

from core.graph import AGES
from core.state import OUTFITS
from features.typing.flame import TypingFlame
from features.typing.keyboard_activity import KeyboardActivity
from features.typing.typing_keys import KEYCAP_SECONDS, draw_typing_keys, vk_label

# She keeps typing this long after the last key press.
TYPING_HOLD = .8


class TypingFeature:
    def __init__(self, pet, boards_path):
        self.pet = pet
        self.boards = json.loads(Path(boards_path).read_text(encoding='utf-8'))
        for outfit in OUTFITS:
            for age in AGES:
                if f'{outfit}_{age}' not in self.boards:
                    raise RuntimeError(f'缺少键盘位置：{outfit}_{age}')
        self.flame = TypingFlame(pet.images)
        self.keyboard = KeyboardActivity()
        self.keyboard.start()
        self.keycaps = []
        self.key_seen = 0.
        self.error_shown = False
        self.sync()

    def sync(self):
        """Which keys go down is read only while keycaps are on and she follows typing."""
        state = self.pet.state
        capture = state.key_bubbles and state.keyboard_enabled
        self.keyboard.capture_keys = capture
        if not capture:
            self.keyboard.keys.clear()
            self.keycaps = []

    def report_error(self):
        if self.keyboard.error and not self.error_shown:
            self.error_shown = True
            self.pet.say(self.keyboard.error, 15)

    def take_keys(self, now):
        for at, vk in list(self.keyboard.keys):
            if at > self.key_seen:
                self.key_seen = at
                label = vk_label(vk)
                if label:
                    self.keycaps.append((at, label))
        self.keycaps = [keycap for keycap in self.keycaps if now-keycap[0] < KEYCAP_SECONDS]

    def draw_keys(self, canvas, now, left, top, size, font, ink, board=None):
        state = self.pet.state
        if board is None:
            board = self.boards[f'{state.outfit}_{AGES[state.stage]}']
        draw_typing_keys(canvas, self.keycaps, now, left, top, size, board, font, ink)

    @property
    def animating(self):
        return bool(self.flame.level or self.keycaps)

    def stop(self):
        self.keyboard.stop()

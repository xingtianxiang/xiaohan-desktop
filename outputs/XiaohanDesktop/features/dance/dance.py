"""汉堡's stage dance, generated with Jimeng (即梦) and played in the pet window with its soundtrack.

work/build_dance_video.py turns the generated clip into the two assets. The "AI生成" mark the clip
carries in its corner is part of the frames and stays visible.
"""
import os
import subprocess
import sys

from PIL import Image

from features.art import rounded_mask

FPS = 24
STAGE_SIZE = (480, 270)
CORNER = 12
STOP_BUTTON = (STAGE_SIZE[0] - 80, 10, STAGE_SIZE[0] - 10, 40)


def start_sound(path):
    """Starts the soundtrack without blocking and returns a function that stops it."""
    try:
        if os.name == 'nt':
            import winsound
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return lambda: winsound.PlaySound(None, 0)
        if sys.platform == 'darwin':
            return subprocess.Popen(['afplay', str(path)]).terminate
    except (RuntimeError, OSError):
        pass  # No audio device or player: she still dances, silently.
    return None


class DanceVideo:
    def __init__(self, frames, sound):
        self.frames, self.sound = frames, sound
        self.clip = None
        self.stop_sound = None
        self.corners = rounded_mask(STAGE_SIZE, CORNER)

    def open(self):
        if self.clip is None:
            self.clip = Image.open(self.frames)
        return self.clip

    def play(self, with_sound=True):
        self.stop()
        if with_sound:
            self.stop_sound = start_sound(self.sound)

    def stop(self):
        if self.stop_sound is not None:
            self.stop_sound()
            self.stop_sound = None

    def frame(self, elapsed):
        clip = self.open()
        # Animated WebP decodes forward from the current frame, so playback only pays for new frames.
        clip.seek(min(clip.n_frames - 1, max(0, int(elapsed * FPS))))
        frame = clip.convert('RGB')
        frame.putalpha(self.corners)
        return frame

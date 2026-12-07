"""Whole-body tweens on the desktop: breathing, squash and rebound, a hop when clicked and the stretch of being
carried. They stretch the finished sprite about the feet and lift it, so 汉堡 and every cat share them without
per-painting rigs; head, ears and tail stay with features/mouse_play.py and the cat poses.
"""
import math

from PIL import Image

# One breath every few seconds, deepest asleep. Values are the vertical stretch at a full breath.
BREATH_SECONDS = {'awake': 3.2, 'asleep': 4.6}
BREATH_DEPTH = {'awake': .012, 'asleep': .024}
# Horizontal give per unit of vertical stretch, so squashes look like they keep their volume.
WIDEN = .55
# A landing settles like a soft spring: about two visible bounces in a quarter second.
BOUNCE_DECAY = .085
BOUNCE_PERIOD = .19
# A click makes the partner spring up a little: crouch, air time and the landing bounce.
HOP_SECONDS = .34
HOP_PX = 7.
HOP_CROUCH = .05
# Picked up the partner stretches out under the hand; the stretch eases in and the drop lands with a bounce.
CARRY_STRETCH = .045
CARRY_EASE = .12
DROP_SQUASH = .07
# Stretch steps fine enough to look continuous (quarter pixels at 240 px), coarse enough to reuse frames.
STEPS_PER_PX = 4


def now_and_then(now, hz, cycles, every):
    """A sway of `cycles` waves at `hz` that starts every `every` seconds and eases in and out, between -1 and 1;
    still in between. While the tail rests the painting does not change, so the idle frames come from the caches
    in shell/pet_window.py instead of being bent again on every tick."""
    t = now % every
    span = cycles / hz
    if t >= span:
        return 0.
    return math.sin(math.pi * t / span) * math.sin(math.tau * hz * t)


def _ease(t):
    t = min(1., max(0., t))
    return t * t * (3 - 2 * t)


class Body:
    """The tween state for one companion on the desktop."""

    def __init__(self):
        self.bounces = []  # (start, strength)
        self.hop_started = -1e9
        self.carried_since = self.dropped_at = None

    def land(self, now, strength):
        """Squash on landing, then rebound; strength is the first squash (0.06 is a firm landing)."""
        self.bounces = [b for b in self.bounces if now - b[0] < 6 * BOUNCE_DECAY] + [(now, strength)]

    def hop(self, now):
        if now - self.hop_started >= HOP_SECONDS:
            self.hop_started = now
            self.land(now + HOP_SECONDS, .05)

    def pick_up(self, now):
        if self.carried_since is None:
            self.carried_since = now

    def put_down(self, now):
        if self.carried_since is not None:
            self.carried_since = None
            self.dropped_at = now
            self.land(now, DROP_SQUASH)

    def pose(self, now, breathing='awake'):
        """(lift px, x scale, y scale) about the feet at this moment."""
        y = 1.
        if breathing:
            period, depth = BREATH_SECONDS[breathing], BREATH_DEPTH[breathing]
            y += depth * (.5 - .5 * math.cos(math.tau * now / period))
        lift = 0.
        t = now - self.hop_started
        if 0 <= t < HOP_SECONDS:
            if t < .08:
                y -= HOP_CROUCH * math.sin(math.pi * t / .08)
            else:
                air = math.sin(math.pi * (t - .08) / (HOP_SECONDS - .08))
                lift = HOP_PX * air
                y += .025 * air
        if self.carried_since is not None:
            y += CARRY_STRETCH * _ease((now - self.carried_since) / CARRY_EASE)
        for start, strength in self.bounces:
            t = now - start
            if t >= 0:
                y -= strength * math.exp(-t / BOUNCE_DECAY) * math.cos(math.tau * t / BOUNCE_PERIOD)
        x = 1 - WIDEN * (y - 1)
        return lift, x, y

    def animating(self, now):
        """Whether anything beyond breathing is moving."""
        return (now - self.hop_started < HOP_SECONDS or self.carried_since is not None
                or any(now - start < 6 * BOUNCE_DECAY for start, _ in self.bounces))


def stretch(image, x_scale, y_scale):
    """The sprite scaled about the middle of its bottom edge, in whole quarter-pixel steps of height.

    The resize box takes fractional source rows, so a breath moves the head smoothly instead of a pixel at a time.
    Returns the image and the scales actually used, which key a cache of finished frames.
    """
    width, height = image.size
    y_steps = round((y_scale - 1) * height * STEPS_PER_PX)
    x_steps = round((x_scale - 1) * width * STEPS_PER_PX)
    if not y_steps and not x_steps:
        return image, (0, 0)
    new_height = height + math.ceil(y_steps / STEPS_PER_PX) if y_steps > 0 else height + math.floor(y_steps / STEPS_PER_PX)
    new_width = width + round(x_steps / STEPS_PER_PX)
    exact_y = 1 + y_steps / (height * STEPS_PER_PX)
    exact_x = 1 + x_steps / (width * STEPS_PER_PX)
    # Source rows that land on the new rows, counted up from the feet; above the painting is transparent.
    source_top = height - new_height / exact_y
    source_left = (width - new_width / exact_x) / 2
    if source_top < 0 or source_left < 0:
        pad_y, pad_x = math.ceil(-min(0, source_top)), math.ceil(-min(0, source_left))
        padded = Image.new('RGBA', (width + 2 * pad_x, height + pad_y))
        padded.paste(image, (pad_x, pad_y))
        image, source_top, source_left = padded, source_top + pad_y, source_left + pad_x
        width, height = image.size
    box = (source_left, source_top, width - source_left, height)
    return image.resize((new_width, new_height), Image.Resampling.BICUBIC, box=box), (x_steps, y_steps)

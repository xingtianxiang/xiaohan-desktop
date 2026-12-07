"""Short game sounds, synthesised with the standard library: plucks, dings, thumps, rising and falling notes.

Nothing is read from outside the program. Each sound is rendered once into a WAV file in a cache folder the first
time it is wanted (a few milliseconds) and played without waiting: winsound on Windows, afplay on macOS. On
Windows a new sound cuts the one still playing, which suits these short cues. The 声音 setting
(PetState.sound) turns all of them off, and the dance's soundtrack with them.
"""
import array
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import wave

RATE = 22050
PEAK = .55  # of full scale: cues under the user's own music, never over it
# Bump when a recipe changes, so cached files from an older build are not played.
VERSION = 1
CACHE = Path(tempfile.gettempdir())/'xiaohan-sounds'/f'v{VERSION}'

C4, E4, G4, A4, C5, D5, E5, G5, A5, C6 = 261.6, 329.6, 392.0, 440.0, 523.3, 587.3, 659.3, 784.0, 880.0, 1046.5


def _silence(seconds):
    return [0.] * round(seconds * RATE)


def _note(freq, seconds, *, end=None, decay=6., attack=.004, harmonics=((1, 1.),), shape='sine'):
    """One note gliding from freq to end with an exponential decay; harmonics are (multiple, gain)."""
    end = end or freq
    count = round(seconds * RATE)
    out, phase = [], 0.
    for i in range(count):
        t = i / RATE
        f = freq * (end / freq) ** (i / max(1, count - 1))
        phase += math.tau * f / RATE
        if shape == 'triangle':
            value = 2 / math.pi * math.asin(math.sin(phase))
        else:
            value = sum(gain * math.sin(phase * multiple) for multiple, gain in harmonics)
        envelope = min(1., t / attack) * math.exp(-decay * t)
        out.append(value * envelope)
    return out


def _pluck(freq, seconds=.18, **kwargs):
    return _note(freq, seconds, decay=kwargs.pop('decay', 16.), harmonics=((1, 1.), (2, .35), (3, .12)), **kwargs)


def _bell(freq, seconds=.5):
    return _note(freq, seconds, decay=7., harmonics=((1, 1.), (2.76, .3), (5.4, .12)))


def _noise(seconds, *, smooth=.2, decay=12., seed=1, sweep=None):
    """Filtered noise: smooth near 1 is a dull thump, near 0 a hiss; sweep (start, end) moves the filter."""
    rng = random.Random(seed)
    count = round(seconds * RATE)
    out, level = [], 0.
    for i in range(count):
        a = smooth if sweep is None else sweep[0] + (sweep[1] - sweep[0]) * i / count
        level += (rng.uniform(-1, 1) - level) * (1 - a)
        t = i / RATE
        out.append(level * min(1., t / .003) * math.exp(-decay * t))
    return out


def _mix(*parts):
    """parts are (start seconds, samples, gain)."""
    length = max(round(start * RATE) + len(samples) for start, samples, _ in parts)
    out = [0.] * length
    for start, samples, gain in parts:
        offset = round(start * RATE)
        for i, value in enumerate(samples):
            out[offset + i] += value * gain
    return out


def _seq(notes, gap, make=_pluck):
    return _mix(*[(i * gap, make(freq), 1.) for i, freq in enumerate(notes)])


RECIPES = {
    # Shared
    'start': lambda: _seq((G4, C5), .09),
    'record': lambda: _mix((0, _seq((C5, E5, G5, C6), .07), 1.), (.3, _bell(C6 * 2, .6), .4)),
    'tier': lambda: _mix((0, _bell(G5, .5), .8), (.12, _bell(C6, .6), .8)),
    # 接零食
    'catch': lambda: _pluck(880, .14, end=990),
    'bone': lambda: _seq((988, 1319), .06),
    'combo': lambda: _mix((0, _pluck(1175, .2), 1.), (0, _pluck(1568, .2), .6)),
    'gold': lambda: _mix((0, _seq((C5, E5, G5, C6), .06), 1.), (.25, _bell(C6 * 1.5, .5), .5)),
    'hurt': lambda: _mix((0, _note(200, .28, end=110, decay=9.), 1.), (0, _noise(.15, smooth=.85, decay=20.), .5)),
    'rain': lambda: _seq((1568, 2093, 1760, 2349), .05),
    # 猜球
    'lift': lambda: _mix((0, _note(520, .09, decay=40.), .8), (0, _noise(.05, smooth=.5, decay=60.), .4)),
    'swap': lambda: _noise(.04, smooth=.3, decay=90., seed=3),
    'correct': lambda: _mix((0, _bell(E5 * 2, .45), 1.), (.08, _bell(G5 * 2, .5), .7)),
    'wrong': lambda: _note(330, .32, end=220, decay=6., shape='triangle'),
    'sniff': lambda: _mix(*[(i * .11, _noise(.07, smooth=.1, decay=30., seed=5 + i), .6) for i in range(3)]),
    # 跨栏
    'jump': lambda: _note(330, .15, end=660, decay=10.),
    'crash': lambda: _mix((0, _noise(.3, smooth=.9, decay=10., seed=7), 1.), (0, _note(150, .3, end=80, decay=8.), .8)),
    # 爪印记忆: a pentatonic step per paw print
    'pad0': lambda: _note(C5, .35, decay=7., harmonics=((1, 1.), (4, .2))),
    'pad1': lambda: _note(E5, .35, decay=7., harmonics=((1, 1.), (4, .2))),
    'pad2': lambda: _note(G5, .35, decay=7., harmonics=((1, 1.), (4, .2))),
    'pad3': lambda: _note(A5, .35, decay=7., harmonics=((1, 1.), (4, .2))),
    'pad_wrong': lambda: _note(160, .3, decay=7., harmonics=((1, 1.), (2, .5), (3, .3))),
    # 拔玩具
    'pull': lambda: _pluck(440, .16, end=520),
    'perfect': lambda: _mix((0, _pluck(660, .16, end=780), 1.), (.05, _bell(1319, .35), .6)),
    'miss': lambda: _note(200, .2, decay=12., shape='triangle'),
    'growl': lambda: [v * (.6 + .4 * math.sin(math.tau * 9 * i / RATE))
                      for i, v in enumerate(_noise(.55, smooth=.93, decay=2.5, seed=11))],
    'hold': lambda: _note(300, .4, end=420, decay=3., harmonics=((1, 1.), (2, .4))),
    'win': lambda: _seq((C5, E5, G5), .1),
    'lose': lambda: _seq((G4, E4, C4), .12, make=lambda f: _note(f, .25, decay=8., shape='triangle')),
    # 扔球
    'throw': lambda: _noise(.32, decay=6., seed=13, sweep=(.92, .3)),
    'land': lambda: _noise(.12, smooth=.88, decay=25., seed=17),
    'ring': lambda: _mix((0, _bell(1568, .4), 1.), (.1, _bell(2093, .45), .8)),
    'return': lambda: _pluck(660, .16),
    'object': lambda: _note(300, .4, end=600, decay=4., harmonics=((1, 1.), (2, .25))),
}


def render(name):
    """The samples of one sound, scaled to PEAK."""
    samples = RECIPES[name]()
    top = max(1e-9, max(abs(v) for v in samples))
    return [v / top * PEAK for v in samples]


def write(name, path):
    samples = array.array('h', (round(v * 32767) for v in render(name)))
    if sys.byteorder == 'big':
        samples.byteswap()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    with wave.open(str(temp), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(samples.tobytes())
    temp.replace(path)


class Sounds:
    """Plays cues by name when enabled() is true; a missing audio device or player only means silence."""

    def __init__(self, enabled, cache=CACHE):
        self.enabled = enabled
        self.cache = cache
        self.played = []  # the names played, newest last, for checks

    def file(self, name):
        path = self.cache/f'{name}.wav'
        if not path.exists():
            write(name, path)
        return path

    def play(self, name):
        if not self.enabled() or name not in RECIPES:
            return
        self.played = (self.played + [name])[-32:]
        try:
            path = self.file(name)
            if os.name == 'nt':
                import winsound
                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            elif sys.platform == 'darwin':
                subprocess.Popen(['afplay', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (RuntimeError, OSError):
            pass

    def play_events(self, names):
        """Several things can happen in one frame; Windows plays one sound at a time, so the one that matters."""
        if names:
            self.play(max(names, key=lambda name: PRIORITY.get(name, 0)))


# Higher wins when several cues fall in the same frame.
PRIORITY = {'record': 9, 'tier': 8, 'gold': 7, 'win': 7, 'lose': 7, 'object': 6, 'crash': 6, 'wrong': 6, 'hurt': 6,
            'pad_wrong': 6, 'miss': 5, 'growl': 5, 'correct': 4, 'ring': 4, 'perfect': 4, 'combo': 4, 'hold': 4,
            'bone': 3, 'rain': 3, 'start': 2}

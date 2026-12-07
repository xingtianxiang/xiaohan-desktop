"""Which painting to show: graphs from content/graphs.json, looked up by outfit, age, kind, mode and phase.

Placeholders in frame names: {o} outfit, {a} age name, {p} motion prefix (the outfit alone for adults,
whose sequences keep their original file names, otherwise outfit_age).
"""
import json
import math
from pathlib import Path

from core.paths import CONTENT

# One painted age per growth stage in core/state.py: small is the puppy, big the adult.
AGES = ('puppy', 'adult')
# Body size of each age's paintings against the adult's, wherever she is drawn (desktop, fetch, tug, games, trips).
AGE_SCALE = (.70, 1.)
FETCH_POSES = ('pickup', 'turnquarter', 'turnfront', 'run0', 'run1', 'run2', 'run3', 'drop')
MODES = ('normal',)
PHASES = ('start', 'loop', 'end', 'single')


def prefix(outfit, stage):
    return outfit if AGES[stage] == 'adult' else f'{outfit}_{AGES[stage]}'


def fetch_asset(outfit, stage, pose):
    return f'{prefix(outfit, stage)}_fetch_{pose}'


class Graph:
    """Frames shown at a constant fps, or each for its own number of seconds."""

    def __init__(self, frames, fps=None, seconds=None):
        self.frames, self.fps, self.seconds = tuple(frames), fps, seconds
        if seconds is not None:
            self.ends, total = [], 0.
            for length in seconds:
                total += length
                self.ends.append(total)

    def frame(self, elapsed):
        elapsed = max(0, elapsed)
        if self.fps is not None:
            return self.frames[int(elapsed*self.fps) % len(self.frames)]
        t = elapsed % self.ends[-1]
        return self.frames[next(i for i, end in enumerate(self.ends) if t < end)]


class GraphRegistry:
    def __init__(self, data, source='graphs'):
        self.data, self.source = data, source
        for kind, modes in data.items():
            for mode, phases in self._items(modes, f'{kind}'):
                if mode not in MODES:
                    raise ValueError(f'{source}: {kind} 的状态 {mode} 不在 {", ".join(MODES)} 中')
                for phase, spec in self._items(phases, f'{kind}.{mode}'):
                    if phase not in PHASES:
                        raise ValueError(f'{source}: {kind}.{mode} 的阶段 {phase} 不在 {", ".join(PHASES)} 中')
                    self._check(spec, f'{kind}.{mode}.{phase}')
                    if 'by_stage' not in spec:
                        continue
                    for stage, override in self._items(spec['by_stage'], f'{kind}.{mode}.{phase}.by_stage'):
                        if stage not in [str(age) for age in range(len(AGES))]:
                            raise ValueError(f'{source}: {kind} 的年龄覆盖只能是 0 到 {len(AGES)-1}')
                        self._check({**spec, **override}, f'{kind}.{mode}.{phase}.by_stage.{stage}')

    def _items(self, value, where):
        if not isinstance(value, dict) or not value:
            raise ValueError(f'{self.source}: {where} 必须是非空对象')
        return value.items()

    def _check(self, spec, where):
        frames, fps, ms = spec.get('frames'), spec.get('fps'), spec.get('ms')
        if not (isinstance(frames, list) and frames and all(isinstance(f, str) for f in frames)):
            raise ValueError(f'{self.source}: {where} 缺少帧列表')
        def positive(v):
            return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and v > 0
        if len(frames) > 1 and (fps is None) == (ms is None):
            raise ValueError(f'{self.source}: {where} 需要 fps 或 ms 二选一')
        if fps is not None and not positive(fps):
            raise ValueError(f'{self.source}: {where} 的 fps 不合法')
        if ms is not None and not (isinstance(ms, list) and len(ms) == len(frames) and all(map(positive, ms))):
            raise ValueError(f'{self.source}: {where} 的 ms 需与帧数一致且为正数')

    @classmethod
    def load(cls, path):
        return cls(json.loads(Path(path).read_text(encoding='utf-8')), Path(path).name)

    @property
    def kinds(self):
        return tuple(self.data)

    @property
    def motions(self):
        """Kinds that loop through several paintings, as opposed to single poses such as idle."""
        return tuple(kind for kind, modes in self.data.items() if 'loop' in modes['normal'])

    def graph(self, outfit, stage, kind, *, mode='normal', phase='loop'):
        """Falls back to the normal mode, then to the loop and single phases."""
        modes = self.data[kind]
        for m in dict.fromkeys((mode, 'normal')):
            for p in dict.fromkeys((phase, 'loop', 'single')):
                spec = modes.get(m, {}).get(p)
                if spec is not None:
                    spec = {**spec, **spec.get('by_stage', {}).get(str(stage), {})}
                    names = {'o': outfit, 'a': AGES[stage], 'p': prefix(outfit, stage)}
                    frames = [name.format(**names) for name in spec['frames']]
                    seconds = [v/1000 for v in spec['ms']] if 'ms' in spec else None
                    return Graph(frames, spec.get('fps', 1 if seconds is None else None), seconds)
        raise KeyError(f'{kind} 没有 {mode}/{phase} 动画')

    def frames(self, outfit, stage, kind, **where):
        return self.graph(outfit, stage, kind, **where).frames

    def frame(self, outfit, stage, kind, elapsed, **where):
        return self.graph(outfit, stage, kind, **where).frame(elapsed)

    def required_assets(self, outfits):
        names = []
        for outfit in outfits:
            for stage in range(len(AGES)):
                names.extend(fetch_asset(outfit, stage, pose) for pose in FETCH_POSES)
                for kind, modes in self.data.items():
                    for mode, phases in modes.items():
                        for phase in phases:
                            names.extend(self.frames(outfit, stage, kind, mode=mode, phase=phase))
        return list(dict.fromkeys(names))


GRAPHS = GraphRegistry.load(CONTENT/'graphs.json')


def standing(outfit, stage):
    """Her plain standing painting, which the procedural care, head and hop motions start from."""
    return GRAPHS.frame(outfit, stage, 'idle', 0)

"""Which scene owns the pet window, and where each one hands the window back when it closes.

The bottom of the stack is the desktop or an outing; fetch, tug of war, mini games and the dance stage
are pushed on top and popped when they close.
"""
from dataclasses import dataclass
from typing import Optional

DESKTOP_SIZE = (280, 300)
OUTDOOR_SIZE = (420, 330)
BASES = ('desktop', 'outdoor')
OVERLAYS = ('fetch', 'tug', 'game', 'stage')


@dataclass(frozen=True)
class Scene:
    kind: str
    size: tuple
    # Window position (x, y) to restore when this scene closes; None leaves the window where it is.
    back: Optional[tuple] = None
    # Base the scene was opened from: fetch started from the desktop returns there instead of to the park.
    opened_from: Optional[str] = None


class SceneStack:
    def __init__(self):
        self.scenes = [Scene('desktop', DESKTOP_SIZE)]

    @property
    def top(self):
        return self.scenes[-1]

    @property
    def base(self):
        return self.scenes[0]

    def go(self, kind):
        """Start over from a base scene, closing every overlay."""
        if kind not in BASES:
            raise ValueError(f'{kind} 不是基础场景')
        self.scenes = [Scene(kind, DESKTOP_SIZE if kind == 'desktop' else OUTDOOR_SIZE)]

    def push(self, kind, size, *, back=None, opened_from=None):
        """opened_from defaults to the current base; pass it when the base changed on the way in."""
        if kind not in OVERLAYS:
            raise ValueError(f'{kind} 不是叠加场景')
        scene = Scene(kind, tuple(size), back, opened_from or self.base.kind)
        self.scenes.append(scene)
        return scene

    def pop(self, kind):
        if len(self.scenes) == 1 or self.top.kind != kind:
            raise RuntimeError(f'当前场景是 {self.top.kind}，不能关闭 {kind}')
        return self.scenes.pop()

    def find(self, kind):
        return next((scene for scene in reversed(self.scenes) if scene.kind == kind), None)

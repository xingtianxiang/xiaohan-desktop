"""Which painting she shows this frame. Layers are asked in order and the first answer wins.

Scenes that draw the whole window (tug of war, mini games, the dance stage) bypass this entirely.
"""
from dataclasses import dataclass
from typing import Callable, Optional

from core.graph import GRAPHS, fetch_asset, standing
from core.rules import ACTIONS
from core.state import NEEDS, NAP_AFTER_SECONDS

# The toilet screen covers her between these seconds; she walks to and from it outside them.
TOILET_HIDDEN = (1.5, 6.5)
# Share of the fetch round spent on the pickup, turn and carry paintings; she runs after the ball before.
FETCH_POSED = (.44, .97)
# She chases the ball faster than she strolls.
CHASE_SPEED = 1.4
# A quiet minute lets her settle; in the last minute before a nap she rests her chin.
SETTLE_AFTER = 60
REST_BEFORE_NAP = 60
BLUE_QUIET_POSES = {
    0: ('blue_puppy_cuddle', 'blue_puppy_cushion'),
    2: ('blue_watch', 'blue_chinrest'),
}
CARE_MOTIONS = ('eat', 'drink', 'play', 'sleep')


@dataclass(frozen=True)
class Moment:
    outfit: str
    stage: int
    now: float
    paused: bool = False
    pause_started: float = 0.
    action: Optional[str] = None
    action_started: float = 0.
    outdoor: bool = False
    walk_clock: float = 0.
    # FETCH_POSES entry of the throw at a given time; only asked during the posed share of a round.
    fetch_pose: Optional[Callable[[float], str]] = None
    petting: bool = False
    napping: bool = False
    low_need: Optional[str] = None
    waiting_for_ball: bool = False
    typing: bool = False
    # Graph kind of the job she is doing, if any.
    job: Optional[str] = None
    desktop_idle_seconds: float = 0.


def paused(m):
    """Paused with nothing to do she lies down; an activity freezes on the frame it had reached."""
    if m.paused and m.action is None:
        return GRAPHS.frame(m.outfit, m.stage, 'sleep', 0), False
    return None


def activity(m):
    if m.action is None:
        return None
    now = m.pause_started if m.paused else m.now
    elapsed = now - m.action_started
    o, s = m.outfit, m.stage
    if m.action == 'toilet':
        hidden = TOILET_HIDDEN[0] <= elapsed <= TOILET_HIDDEN[1]
        return (standing(o, s) if hidden else GRAPHS.frame(o, s, 'walk', elapsed)), False
    if m.action == 'ball':
        progress = elapsed/ACTIONS['ball']['duration']
        if FETCH_POSED[0] <= progress < FETCH_POSED[1]:
            return fetch_asset(o, s, m.fetch_pose(now)), False
        return GRAPHS.frame(o, s, 'walk', m.walk_clock + max(0, elapsed)*CHASE_SPEED), False
    if m.action == 'walk':
        return GRAPHS.frame(o, s, 'walk', m.walk_clock if m.outdoor else elapsed), False
    if m.action == 'toy':
        return GRAPHS.frame(o, s, 'play', 0), False
    pose = ACTIONS[m.action]['pose']
    if pose in CARE_MOTIONS:
        return GRAPHS.frame(o, s, pose, elapsed), False
    if pose == 'shy':
        return GRAPHS.frame(o, s, 'shy', 0), False
    # Snacks, petting and the dance animate her standing painting procedurally.
    return standing(o, s), False


def job(m):
    """Working beside you: typing, delivering papers, posing or training."""
    if m.job is not None and not m.paused:
        return GRAPHS.frame(m.outfit, m.stage, m.job, m.now), False
    return None


def reaction(m):
    if m.petting:
        return standing(m.outfit, m.stage), False
    return None


def ambient(m):
    o, s = m.outfit, m.stage
    if m.napping:
        return GRAPHS.frame(o, s, 'sleep', m.now), False
    if m.low_need is not None:
        return GRAPHS.frame(o, s, NEEDS[m.low_need][0], m.now), False
    if m.waiting_for_ball:
        return GRAPHS.frame(o, s, 'walk', m.walk_clock), False
    if m.typing:
        return GRAPHS.frame(o, s, 'type', m.now), True
    if not m.outdoor and o == 'blue' and s in BLUE_QUIET_POSES and m.desktop_idle_seconds >= SETTLE_AFTER:
        settled, resting = BLUE_QUIET_POSES[s]
        pose = resting if m.desktop_idle_seconds >= NAP_AFTER_SECONDS - REST_BEFORE_NAP else settled
        return pose, False
    return None


LAYERS = (paused, activity, job, reaction, ambient)


def pose(m):
    """(painting name, whether she is typing) for this moment."""
    for layer in LAYERS:
        answer = layer(m)
        if answer is not None:
            return answer
    return standing(m.outfit, m.stage), False

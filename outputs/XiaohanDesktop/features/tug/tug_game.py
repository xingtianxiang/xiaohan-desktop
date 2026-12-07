"""Tug of war: best of three rounds, one timed strike per beat, and her big pulls to hold against.

Once or twice a round she braces for a big pull: the beat before, she drops low and growls (`warning`); on the
pull itself the player has to hold the key down instead of tapping, or the toy slides her way. How hard she pulls
all along (`strength`) follows her age and mood. What happens goes to `events` for the sounds.
"""
import math
import random

BEAT_SECONDS = 1.12
GREEN_START = .57
GREEN_END = .85
BEAT_CENTER = (GREEN_START+GREEN_END)/2
COMBO_STEP = .028
COMBO_BONUS_STEPS = 3
# Her big pull runs over this part of its beat; letting go for longer than SLIP_SECONDS of it loses it.
SURGE_START = .2
SURGE_END = .9
SURGE_PULL = 1.05  # advantage per second she takes while the player is not holding
SLIP_SECONDS = .12
HOLD_BONUS = .22
POINTS = {'perfect': 2, 'hit': 1, 'held': 3}
ROUND_WIN_POINTS = 5


def strength_for(stage, mood):
    """How hard she pulls: a puppy gives way sooner, a happy dog pulls harder."""
    return (.68, .9)[stage]*(.85+.3*mood/100)


class TugRound:
    def __init__(self, duration, strength=1., rng=None):
        self.duration = duration
        self.strength = strength
        self.elapsed = 0.
        self.advantage = 0.
        self.pull = 0.
        self.brace = 0.
        self.hits = 0
        self.combo = 0
        self.best_combo = 0
        self.result = None
        self.started = False
        self.running = False
        self.previous = None
        self.impulse = 0.
        self.last_beat = -1
        self.last_feedback = ''
        self.points = 0
        self.holding = False
        self.hold_beat = None
        self.slipped = {}  # surge beat: seconds not held during the pull
        self.surges_done = set()
        self.holds = 0
        self.events = []
        rng = rng or random.Random()
        beats = int(duration/BEAT_SECONDS)
        # One or two big pulls, never on the first two beats or the last, and not back to back.
        choices = list(range(2, max(3, beats-1)))
        first = rng.choice(choices)
        self.surge_beats = {first}
        later = [beat for beat in choices if abs(beat-first) >= 2]
        if later and rng.random() < .6:
            self.surge_beats.add(rng.choice(later))
        self.warned = set()

    @property
    def beat(self):
        return int(self.elapsed/BEAT_SECONDS)

    @property
    def phase(self):
        return self.elapsed/BEAT_SECONDS-self.beat

    @property
    def feedback(self):
        return self.last_feedback if self.last_beat==self.beat else ''

    @property
    def warning(self):
        """The beat before a big pull: she drops low and growls."""
        return self.running and self.beat+1 in self.surge_beats

    @property
    def surging(self):
        return self.running and self.beat in self.surge_beats and SURGE_START <= self.phase < SURGE_END

    @property
    def surge_beat(self):
        return self.running and self.beat in self.surge_beats

    @property
    def surge(self):
        return max(0., math.sin(self.elapsed*math.tau/2.7+.5))**4

    @property
    def reach(self):
        return min(1.,1.65*self.pull)

    @property
    def lean(self):
        crouch = .35 if self.warning else .55 if self.surging else 0.
        return min(1., self.brace*(1-self.reach)+crouch)-self.reach

    def strike(self, now):
        if self.result is not None:
            return False
        if not self.running:
            self.started=self.running=True
            self.previous=now
            return True
        if self.beat in self.surge_beats:
            # On her big pull the key is held, not tapped.
            if self.phase < SURGE_END and self.hold_beat != self.beat:
                self.holding, self.hold_beat = True, self.beat
                self.last_beat = self.beat
            return True
        if self.beat==self.last_beat:
            return False
        self.last_beat=self.beat
        phase=self.phase
        if phase<GREEN_START:
            self.last_feedback='early'
            self.combo=0
            self.events.append('miss')
        elif phase>GREEN_END:
            self.last_feedback='late'
            self.combo=0
            self.events.append('miss')
        else:
            accuracy=1-abs(phase-BEAT_CENTER)/(GREEN_END-BEAT_CENTER)
            self.last_feedback='perfect' if accuracy>=.65 else 'hit'
            self.points+=POINTS[self.last_feedback]
            self.events.append('perfect' if self.last_feedback=='perfect' else 'pull')
            self.hits+=1
            self.combo+=1
            self.best_combo=max(self.best_combo,self.combo)
            bonus=min(COMBO_BONUS_STEPS,self.combo-1)*COMBO_STEP
            self.advantage=min(1.,self.advantage+.32+.13*accuracy+bonus)
            self.impulse=.82+.35*accuracy+bonus
        return True

    def release(self, now):
        self.holding = False

    def pause(self):
        self.running=False
        self.holding=False
        if self.result is None:
            self.impulse=0.

    def advance(self, now):
        dt = 0. if self.previous is None else min(.10, max(0., now-self.previous))
        self.previous = now
        self.pull+=(self.impulse-self.pull)*(1-math.exp(-17*dt))
        self.impulse*=math.exp(-4.5*dt)
        surge=self.surge
        brace_target = (.13+.87*surge) if self.running else 0.
        self.brace += (brace_target-self.brace)*(1-math.exp(-16*dt))
        if not self.running:
            return False
        self.elapsed = min(self.duration, self.elapsed+dt)
        beat = self.beat
        if beat+1 in self.surge_beats and beat not in self.warned:
            self.warned.add(beat)
            self.events.append('growl')
        if beat in self.surge_beats:
            held = self.holding and self.hold_beat == beat
            if self.surging and not held:
                self.slipped[beat] = self.slipped.get(beat, 0.)+dt
                self.advantage = max(-1., self.advantage-SURGE_PULL*self.strength*dt)
            if self.phase >= SURGE_END and beat not in self.surges_done:
                self.surges_done.add(beat)
                self.last_beat = beat
                if self.slipped.get(beat, 0.) <= SLIP_SECONDS:
                    self.holds += 1
                    self.points += POINTS['held']
                    self.advantage = min(1., self.advantage+HOLD_BONUS)
                    self.impulse = 1.
                    self.last_feedback = 'held'
                    self.events.append('hold')
                else:
                    self.combo = 0
                    self.last_feedback = 'slipped'
                    self.events.append('miss')
        elif self.combo and (beat>self.last_beat+1 or beat>self.last_beat and self.phase>GREEN_END):
            self.combo=0
        if self.advantage<1.:
            self.advantage=max(-1.,self.advantage-(.145+.23*surge)*self.strength*dt)
        if -1. < self.advantage < 1. and self.elapsed < self.duration:
            return False
        if not self.hits and not self.holds:
            self.result = 'idle'
        elif self.advantage > .12:
            self.result = 'player'
        elif self.advantage < -.12:
            self.result = 'dog'
        else:
            self.result = 'tie'
        self.pause()
        return True


class TugMatch:
    """Best of three rounds. A round with no pull at all before any other ends the match as 'idle'."""
    ROUNDS = 3

    def __init__(self, duration, strength=1., rng=None):
        self.duration, self.strength = duration, strength
        self.rng = rng or random.Random()
        self.rounds = []
        self.wins = {'player': 0, 'dog': 0}
        self.result = None
        self.round = self.new_round()

    def new_round(self):
        round_ = TugRound(self.duration, self.strength, self.rng)
        self.rounds.append(round_)
        return round_

    @property
    def score(self):
        """The best two rounds: each its pulls and holds, plus ROUND_WIN_POINTS when won. Counting every round would
        pay a three-round match more than a clean two-nil."""
        rounds = sorted((r.points+(ROUND_WIN_POINTS if r.result == 'player' else 0) for r in self.rounds), reverse=True)
        return sum(rounds[:2])

    def round_over(self):
        """Count the round just finished; True when the match is decided."""
        finished = self.round.result
        if finished == 'idle' and len(self.rounds) == 1:
            self.result = 'idle'
            return True
        if finished in self.wins:
            self.wins[finished] += 1
        if max(self.wins.values()) >= 2 or len(self.rounds) >= self.ROUNDS:
            player, dog = self.wins['player'], self.wins['dog']
            self.result = 'player' if player > dog else 'dog' if dog > player else 'tie'
            return True
        return False

    def next_round(self):
        if self.result is None and self.round.result is not None:
            self.round = self.new_round()
        return self.round

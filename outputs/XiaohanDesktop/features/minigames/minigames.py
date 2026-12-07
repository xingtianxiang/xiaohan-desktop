"""Rules for the four arcade games: catching treats, the cup shuffle, the hurdle run and paw memory.

Only rules live here, in window pixels of GAME_SIZE, so every game can be played headless in tests.
Each game starts in 'ready', runs in 'playing' and stops in 'over'; score is what the best record keeps.
What happens is also appended to `events` by name (features/sound.py has a cue for each); the scene takes them.
"""
import math
import random

GAME_SIZE = (420, 330)


def smooth(t):
    t = min(1., max(0., t))
    return t * t * (3 - 2 * t)


class MiniGame:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.phase = 'ready'
        self.score = 0
        self.elapsed = 0.
        self.events = []

    @property
    def over(self):
        return self.phase == 'over'

    def start(self):
        if self.phase == 'ready':
            self.phase = 'playing'
            self.events.append('start')

    def advance(self, dt, pointer=None):
        if self.phase != 'playing':
            return
        self.elapsed += dt
        self.step(dt, pointer)

    def step(self, dt, pointer):
        raise NotImplementedError

    def press(self, x=None, y=None):
        self.start()

    def release(self):
        pass

    def take_events(self):
        events, self.events = self.events, []
        return events


class Falling:
    VALUES = {'biscuit': 1, 'bone': 3, 'gold': 10, 'chocolate': 0, 'grapes': 0}
    GOLD_SLOWNESS = .55  # the golden bone drifts down, so a player sees it coming and can go for it

    def __init__(self, kind, x, speed, spin):
        self.kind, self.x, self.y, self.speed, self.spin = kind, x, -24., speed, spin

    @property
    def good(self):
        return self.VALUES[self.kind] > 0


class CatchGame(MiniGame):
    """She runs along the floor after the cursor; treats score, chocolate and grapes cost a heart.

    A round lasts ROUND_SECONDS unless the hearts run out. Every falling treat throws a shadow on the floor, and a
    bad one is never dropped where it would close the only way to a good one. Catching in a row multiplies the
    points; a golden bone drifts down once a round, and later on a short rain of treats may come.
    """
    FLOOR = 300
    LIVES = 3
    ROUND_SECONDS = 90.
    DOG_SPEED = 560.
    LANE = (36, GAME_SIZE[0] - 36)
    CATCH_HALF = 34
    COMBO_STEPS = ((20, 4), (10, 3), (5, 2))  # catches in a row: multiplier
    # A bad treat keeps this far from any treat landing within CLEAR_SECONDS of it, so there is room to dodge.
    CLEAR_PX = 85
    CLEAR_SECONDS = .45
    RAIN_SECONDS = 5.
    RAIN_GAP = .13

    def __init__(self, catch_height, mouth_offset, rng=None):
        super().__init__(rng)
        # Mouth height above the floor and its sideways offset towards the way she faces.
        self.catch_y = self.FLOOR - catch_height
        self.mouth_offset = mouth_offset
        self.x = GAME_SIZE[0] / 2
        self.facing_right = False
        self.moving = False
        self.lives = self.LIVES
        self.combo = 0
        self.items = []
        self.next_spawn = .6
        self.pops = []
        self.hurt_until = -1.
        self.ended_by = None
        self.gold_at = self.rng.uniform(20, 70)
        rains = [self.rng.uniform(32, 58)]
        if self.rng.random() < .6:
            rains.append(self.rng.uniform(64, 80))
        self.rains = rains

    @staticmethod
    def fall_speed(t):
        return min(470., 150. + 8.5 * t)

    @staticmethod
    def spawn_gap(t):
        return max(.34, .95 - .017 * t)

    @staticmethod
    def bad_chance(t):
        return min(.30, .16 + .004 * t)

    @property
    def mouth_x(self):
        return self.x + (self.mouth_offset if self.facing_right else -self.mouth_offset)

    @property
    def raining(self):
        return any(start <= self.elapsed < start + self.RAIN_SECONDS for start in self.rains)

    @property
    def multiplier(self):
        return next((times for count, times in self.COMBO_STEPS if self.combo >= count), 1)

    @property
    def remaining(self):
        return max(0., self.ROUND_SECONDS - self.elapsed)

    def arrival(self, item):
        return (self.catch_y - item.y) / item.speed

    def clear_spot(self, x, arrive, only_bad=False):
        return all(abs(x - item.x) >= self.CLEAR_PX for item in self.items
                   if abs(self.arrival(item) - arrive) < self.CLEAR_SECONDS and not (only_bad and item.good))

    def fair_x(self, arrive, bad):
        for _ in range(8):
            x = self.rng.uniform(30, GAME_SIZE[0] - 30)
            if self.clear_spot(x, arrive, only_bad=not bad):
                return x
        return None

    def spawn(self, kind=None):
        t = self.elapsed
        speed = self.fall_speed(t) * self.rng.uniform(.88, 1.12)
        if kind is None:
            if not self.raining and self.rng.random() < self.bad_chance(t):
                kind = self.rng.choice(('chocolate', 'grapes'))
            else:
                kind = 'bone' if self.rng.random() < .15 else 'biscuit'
        if kind == 'gold':
            speed *= Falling.GOLD_SLOWNESS
        arrive = (self.catch_y + 24) / speed
        # A bad treat keeps clear of everything landing about when it does, and a good one of the bad ones. With
        # no fair spot a bad treat becomes a biscuit, and a biscuit with none waits for the next drop.
        x = self.fair_x(arrive, kind in ('chocolate', 'grapes'))
        if x is None and kind in ('chocolate', 'grapes'):
            kind = 'biscuit'
            x = self.fair_x(arrive, False)
        if x is None:
            return
        self.items.append(Falling(kind, x, speed, self.rng.uniform(-90, 90)))

    def step(self, dt, pointer):
        if pointer is not None:
            target = min(self.LANE[1], max(self.LANE[0], pointer[0]))
            move = max(-self.DOG_SPEED * dt, min(self.DOG_SPEED * dt, target - self.x))
            self.moving = abs(move) > .5
            if self.moving:
                self.facing_right = move > 0
            self.x += move
        was_raining = self.raining
        if self.gold_at is not None and self.elapsed >= self.gold_at:
            self.spawn('gold')
            self.gold_at = None
        self.next_spawn -= dt
        while self.next_spawn <= 0:
            self.spawn()
            if self.elapsed > 35 and not self.raining and self.rng.random() < .3:
                self.spawn()
            gap = self.RAIN_GAP if self.raining else self.spawn_gap(self.elapsed)
            self.next_spawn += gap * self.rng.uniform(.8, 1.2)
        kept = []
        for item in self.items:
            before = item.y
            item.y += item.speed * dt
            if before < self.catch_y <= item.y and abs(item.x - self.mouth_x) <= self.CATCH_HALF:
                self.eat(item)
                if self.over:
                    return
            elif item.y < self.FLOOR + 30:
                kept.append(item)
            elif item.good:
                self.combo = 0
        self.items = kept
        self.pops = [pop for pop in self.pops if self.elapsed - pop[3] < .8]
        if self.raining and not was_raining:
            self.events.append('rain')
        if self.elapsed >= self.ROUND_SECONDS:
            self.ended_by = 'time'
            self.phase = 'over'

    def eat(self, item):
        if item.good:
            self.combo += 1
            times = self.multiplier
            points = Falling.VALUES[item.kind] * times
            self.score += points
            self.pops.append((item.x, self.catch_y, f'+{points}' + (f' ×{times}' if times > 1 else ''), self.elapsed))
            self.events.append('gold' if item.kind == 'gold' else 'combo' if self.combo in (5, 10)
                               else 'bone' if item.kind == 'bone' else 'catch')
            return
        self.lives -= 1
        self.combo = 0
        self.hurt_until = self.elapsed + .8
        self.pops.append((item.x, self.catch_y, '-1 ♥', self.elapsed))
        self.events.append('hurt')
        if self.lives <= 0:
            self.ended_by = 'hearts'
            self.phase = 'over'


class ShellGame(MiniGame):
    """She hides the ball under a cup; the cups move faster each round. Three wrong picks end the game.

    Twice a game 汉堡 may be asked to sniff a cup first: she wags at the right one and turns away from a wrong
    one. From round 4 some moves are feints (two cups start towards each other and go back), from round 6 a cup
    may hop over another instead of passing beside it.
    """
    BASE = 262
    CUP_SIZE = (70, 66)
    SHOW = (.3, .7, .3)
    REVEAL = 1.1
    LIVES = 3
    SNIFFS = 2
    SNIFF_SECONDS = 1.4
    FASTEST = .22  # seconds a move takes at most rounds; faster than this the eye cannot follow at all

    def __init__(self, rng=None):
        super().__init__(rng)
        self.round = 0
        self.cups = 0
        self.slot_of = []
        self.ball = 0
        self.stage = 'idle'
        self.timer = 0.
        self.moves = []
        self.move_time = 0.
        self.picked = None
        self.correct = None
        self.lives = self.LIVES
        self.sniffs = self.SNIFFS
        self.sniff_armed = False
        self.sniffed = None

    @staticmethod
    def cup_count(round_number):
        return 3 if round_number < 5 else 4

    @staticmethod
    def swap_count(round_number):
        return min(18, 4 + 2 * (round_number - 1))

    @classmethod
    def swap_seconds(cls, round_number):
        return max(cls.FASTEST, .5 * .88 ** (round_number - 1))

    def slot_x(self, slot):
        left, right = (100, 320) if self.cups == 3 else (75, 345)
        return left + (right - left) * slot / (self.cups - 1)

    def start(self):
        if self.phase == 'ready':
            self.phase = 'playing'
            self.events.append('start')
            self.next_round()

    def next_round(self):
        self.round += 1
        cups = self.cup_count(self.round)
        if cups != self.cups:
            self.cups = cups
            self.slot_of = list(range(cups))
        self.ball = self.rng.randrange(self.cups)
        self.picked = self.correct = self.sniffed = None
        self.sniff_armed = False
        self.moves = []
        for _ in range(self.swap_count(self.round)):
            first, second = self.rng.sample(range(self.cups), 2)
            pairs = [(first, second)]
            if self.cups == 4 and self.round >= 7 and self.rng.random() < .4:
                pairs.append(tuple(c for c in range(4) if c not in (first, second)))
            roll = self.rng.random()
            kind = 'fake' if self.round >= 4 and roll < .2 else 'over' if self.round >= 6 and roll < .45 else 'swap'
            self.moves.append((kind, pairs))
        self.stage, self.timer = 'show', 0.
        self.move_time = self.swap_seconds(self.round)
        self.events.append('lift')

    def cup_position(self, cup):
        """Cup centre x, lift above the ground and depth (-1 behind, 1 in front) for drawing and clicks."""
        x = self.slot_x(self.slot_of[cup])
        lift, depth = 0., 0.
        if self.stage == 'show' and cup == self.ball:
            up, hold, down = self.SHOW
            lift = 46 * (smooth(self.timer / up) if self.timer < up + hold else 1 - smooth((self.timer - up - hold) / down))
        elif self.stage == 'shuffle' and self.moves:
            progress = min(1., self.timer / self.move_time)
            kind, pairs = self.moves[0]
            for index, (a, b) in enumerate(pairs):
                if cup in (a, b):
                    other = b if cup == a else a
                    start, end = self.slot_x(self.slot_of[cup]), self.slot_x(self.slot_of[other])
                    leads = (cup == a) == (index % 2 == 0)
                    if kind == 'fake':
                        # Both start towards each other and go back to their places.
                        x = start + (end - start) * .32 * math.sin(math.pi * progress)
                        depth = (1 if leads else -1) * .5 * math.sin(math.pi * progress)
                    else:
                        x = start + (end - start) * smooth(progress)
                        depth = (1 if leads else -1) * math.sin(math.pi * progress)
                        if kind == 'over' and leads:
                            lift = 58 * math.sin(math.pi * progress)
        elif self.stage in ('reveal', 'missed') and cup in (self.picked, self.ball):
            lift = 46 * smooth(self.timer / .3)
        return x, lift, depth

    def step(self, dt, pointer):
        self.timer += dt
        if self.stage == 'show' and self.timer >= sum(self.SHOW):
            self.stage, self.timer = 'shuffle', 0.
            if self.moves:
                self.events.append('swap')
        elif self.stage == 'shuffle':
            while self.moves and self.timer >= self.move_time:
                kind, pairs = self.moves.pop(0)
                if kind != 'fake':
                    for a, b in pairs:
                        self.slot_of[a], self.slot_of[b] = self.slot_of[b], self.slot_of[a]
                self.timer -= self.move_time
                if self.moves:
                    self.events.append('swap')
            if not self.moves:
                self.stage, self.timer = 'choose', 0.
        elif self.stage == 'sniff' and self.timer >= self.SNIFF_SECONDS:
            self.stage, self.timer = 'choose', 0.
        elif self.stage == 'reveal' and self.timer >= self.REVEAL:
            self.next_round()
        elif self.stage == 'missed' and self.timer >= self.REVEAL:
            if self.lives > 0:
                self.next_round()
            else:
                self.phase = 'over'

    def cup_at(self, x, y):
        width, height = self.CUP_SIZE
        for cup in range(self.cups):
            cx, _, _ = self.cup_position(cup)
            if abs(x - cx) <= width / 2 and self.BASE - height <= y <= self.BASE:
                return cup
        return None

    def arm_sniff(self):
        """The 「让汉堡闻」 button: the next cup clicked is sniffed instead of picked."""
        if self.phase == 'playing' and self.stage == 'choose' and self.sniffs > 0:
            self.sniff_armed = not self.sniff_armed

    def press(self, x=None, y=None):
        if self.phase == 'ready':
            self.start()
            return
        if self.phase != 'playing' or self.stage != 'choose' or x is None:
            return
        cup = self.cup_at(x, y)
        if cup is None:
            return
        if self.sniff_armed:
            self.sniff_armed = False
            self.sniffs -= 1
            self.sniffed = cup
            self.stage, self.timer = 'sniff', 0.
            self.events.append('sniff')
            return
        self.picked = cup
        self.correct = cup == self.ball
        if self.correct:
            self.score += 1
            self.events.append('correct')
        else:
            self.lives -= 1
            self.events.append('wrong')
        self.stage, self.timer = ('reveal' if self.correct else 'missed'), 0.


class Hurdle:
    WIDTH = 14
    # A tap peaks near 60px: clear over the low bar, short of the high one, which needs a held jump.
    HEIGHTS = {'low': 30, 'high': 64}

    def __init__(self, kind, x):
        self.kind, self.x = kind, x

    @property
    def height(self):
        return self.HEIGHTS[self.kind]


class HurdleGame(MiniGame):
    """She runs right ever faster; a tap clears low hurdles, holding longer clears the high ones."""
    GROUND = 292
    RUN_X = 118
    JUMP_SPEED = 560.
    HOLD_GRAVITY = 1250.
    FALL_GRAVITY = 2600.
    HOLD_LIMIT = .26
    PIXELS_PER_METRE = 40.
    PAIR_GAP = .55  # seconds between the two bars of a low pair

    def __init__(self, half_width, rng=None):
        super().__init__(rng)
        # Half the width of her paws' footprint; she clips a hurdle while her feet are below its bar.
        self.half_width = half_width
        self.height = 0.
        self.rise = 0.
        self.holding = False
        self.hold_time = 0.
        self.distance = 0.
        self.hurdles = []
        self.next_gap = 260.
        self.crashed = None

    @staticmethod
    def speed(t):
        return min(560., 230. + 7.5 * t)

    @property
    def airborne(self):
        return self.height > 0 or self.rise > 0

    def press(self, x=None, y=None):
        if self.phase == 'ready':
            self.start()
            return
        if self.phase == 'playing' and not self.airborne:
            self.rise = self.JUMP_SPEED
            self.holding = True
            self.hold_time = 0.
            self.events.append('jump')

    def release(self):
        self.holding = False

    def step(self, dt, pointer):
        speed = self.speed(self.elapsed)
        self.distance += speed * dt
        self.score = int(self.distance / self.PIXELS_PER_METRE)
        if self.airborne:
            self.hold_time += dt
            held = self.holding and self.rise > 0 and self.hold_time < self.HOLD_LIMIT
            self.rise -= (self.HOLD_GRAVITY if held else self.FALL_GRAVITY) * dt
            self.height += self.rise * dt
            if self.height <= 0:
                self.height = self.rise = 0.
        for hurdle in self.hurdles:
            hurdle.x -= speed * dt
        self.hurdles = [h for h in self.hurdles if h.x > -40]
        last = self.hurdles[-1].x if self.hurdles else -1e9
        if GAME_SIZE[0] + 30 - last >= self.next_gap:
            self.add_hurdles(speed)
        for hurdle in self.hurdles:
            overlap = abs(hurdle.x - self.RUN_X) <= self.half_width + Hurdle.WIDTH / 2
            if overlap and self.height < hurdle.height:
                self.crashed = hurdle
                self.phase = 'over'
                self.events.append('crash')
                return

    def add_hurdles(self, speed):
        x = GAME_SIZE[0] + 30
        if self.elapsed > 20 and self.rng.random() < .25:
            # Far enough apart for two separate taps: at 0.32 s the second tap had a 0.1 s window and the
            # pair could only be cleared by a long press, against the rule the start card teaches.
            self.hurdles += [Hurdle('low', x), Hurdle('low', x + self.PAIR_GAP * speed)]
        else:
            self.hurdles.append(Hurdle('high' if self.rng.random() < min(.5, .15 + .012 * self.elapsed) else 'low', x))
        # At least about a second between landings, so every hurdle can be read and jumped.
        self.next_gap = max(220., speed * self.rng.uniform(.95, 1.7))


class MemoryGame(MiniGame):
    """Paw prints light up in order, each with its own note; repeat them. Each round adds a step and plays it
    faster. Every CHECKPOINT rounds the game keeps a checkpoint, and once a game a miss goes back to it."""
    PADS = 4
    CENTRES = ((84, 248), (168, 248), (252, 248), (336, 248))
    RADIUS = 36
    START_LENGTH = 3
    INPUT_LIMIT = 4.
    PRESS_LIGHT = .2
    CHECKPOINT = 3

    def __init__(self, rng=None):
        super().__init__(rng)
        self.sequence = []
        self.round = 0
        self.stage = 'idle'
        self.timer = 0.
        self.entered = 0
        self.pressed = None
        self.wrong = None
        self.saved = None  # (round, sequence length) to go back to
        self.retry_used = False
        self.last_lit = None

    @staticmethod
    def flash_seconds(round_number):
        return max(.22, .55 * .92 ** (round_number - 1))

    @staticmethod
    def gap_seconds(round_number):
        return max(.08, .25 * .92 ** (round_number - 1))

    def start(self):
        if self.phase == 'ready':
            self.phase = 'playing'
            self.events.append('start')
            self.sequence = [self.rng.randrange(self.PADS) for _ in range(self.START_LENGTH - 1)]
            self.next_round()

    def next_round(self):
        self.round += 1
        self.sequence.append(self.rng.randrange(self.PADS))
        self.stage, self.timer, self.entered = 'watch', -.5, 0

    @property
    def lit(self):
        """The pad shown lit right now, or None."""
        if self.stage == 'watch' and self.timer >= 0:
            flash, gap = self.flash_seconds(self.round), self.gap_seconds(self.round)
            index, offset = divmod(self.timer, flash + gap)
            if index < len(self.sequence) and offset < flash:
                return self.sequence[int(index)]
        if self.stage in ('repeat', 'good') and self.pressed is not None and self.pressed[1] > self.elapsed:
            return self.pressed[0]
        if self.stage == 'wrong':
            return self.sequence[self.entered] if int(self.timer * 4) % 2 == 0 else None
        return None

    @property
    def can_resume(self):
        return self.saved is not None and not self.retry_used

    def step(self, dt, pointer):
        self.timer += dt
        flash, gap = self.flash_seconds(self.round), self.gap_seconds(self.round)
        if self.stage == 'watch':
            lit = self.lit
            if lit is not None and lit != self.last_lit:
                self.events.append(f'pad{lit}')
            self.last_lit = lit
            if self.timer >= len(self.sequence) * (flash + gap):
                self.stage, self.timer = 'repeat', 0.
        elif self.stage == 'repeat' and self.timer >= self.INPUT_LIMIT:
            self.miss('slow')
        elif self.stage == 'good' and self.timer >= .6:
            if self.round % self.CHECKPOINT == 0:
                self.saved = (self.round, len(self.sequence))
                self.events.append('tier')
            self.next_round()
        elif self.stage == 'wrong' and self.timer >= 1.2:
            if self.can_resume:
                # Back to the checkpoint: its first steps stay, the next one is new.
                self.retry_used = True
                self.round, length = self.saved
                del self.sequence[length:]
                self.next_round()
            else:
                self.phase = 'over'

    def miss(self, why):
        self.wrong = why
        self.stage, self.timer = 'wrong', 0.
        self.events.append('pad_wrong')

    def pad_at(self, x, y):
        for pad, (cx, cy) in enumerate(self.CENTRES):
            if math.hypot(x - cx, y - cy) <= self.RADIUS:
                return pad
        return None

    def press(self, x=None, y=None):
        if self.phase == 'ready':
            self.start()
            return
        if self.phase != 'playing' or self.stage != 'repeat' or x is None:
            return
        pad = self.pad_at(x, y)
        if pad is None:
            return
        self.pressed = (pad, self.elapsed + self.PRESS_LIGHT)
        if pad != self.sequence[self.entered]:
            self.miss(pad)
            return
        self.events.append(f'pad{pad}')
        self.entered += 1
        self.timer = 0.
        if self.entered == len(self.sequence):
            self.score = max(self.score, self.round)
            self.stage, self.timer = 'good', 0.

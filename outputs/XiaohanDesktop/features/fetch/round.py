"""A round of fetch: five balls, each with a ring on the grass to land in and a wind to allow for.

Distances are in throw power (0 to 1, features/fetch/fetch_game.throw_point), so the ring, the wind and the score
all use the scale the power bar shows. The preview on the power bar ignores the wind; reading the wind and letting
go early or late is the skill. Now and then 汉堡 brings back something other than the ball.
"""
import random

BALLS = 5
TARGETS = (.22, .95)  # where rings are put, in power
RING = .09  # within this much power of the centre: 1 point
BULL = .03  # within this: 3 points
WIND_STEP = .03  # power per wind level
WIND_LEVELS = 4
OBJECT_CHANCE = .18
OBJECTS = {
    'stick': '汉堡叼回来一根树枝，球呢？',
    'slipper': '汉堡叼回来一只拖鞋，不知道是谁家的',
    'pinecone': '汉堡叼回来一颗松果，看起来很得意',
}


class FetchRound:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.thrown = 0
        self.returned = 0
        self.points = []
        self.pending = None  # (effective power, points) of the ball in the air
        self.carry = None  # what she brings back from the ball in the air, if not the ball
        self.over = False
        self.target = self.wind = 0.
        self.plan()

    def plan(self):
        self.target = self.rng.uniform(*TARGETS)
        self.wind = self.rng.randint(-WIND_LEVELS, WIND_LEVELS) * WIND_STEP

    @property
    def score(self):
        return sum(self.points)

    @property
    def in_air(self):
        return self.pending is not None

    def points_for(self, power):
        off = abs(power - self.target)
        return 3 if off <= BULL else 1 if off <= RING else 0

    def throw(self, power):
        """The power the ball really flies with once the wind has had its say."""
        effective = min(1., max(0., power + self.wind))
        self.pending = (effective, self.points_for(effective))
        self.thrown += 1
        self.carry = (self.rng.choice(sorted(OBJECTS))
                      if self.thrown > 1 and self.rng.random() < OBJECT_CHANCE else None)
        return effective

    def land(self):
        """The ball is down: its points count. Returns them."""
        _, points = self.pending
        self.points.append(points)
        self.pending = None
        return points

    def back(self):
        """She has brought it back; the next ball gets a new ring and wind, or the round is over."""
        if self.pending is not None:
            self.land()
        self.returned += 1
        self.carry = None
        if self.returned >= BALLS:
            self.over = True
        else:
            self.plan()


def wind_text(wind):
    level = round(abs(wind) / WIND_STEP)
    if not level:
        return '无风'
    return f'{"顺风" if wind > 0 else "逆风"} {level} 级'

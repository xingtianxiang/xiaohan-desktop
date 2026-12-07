"""When a cat is the desktop partner, it sits at the side of 汉堡's games and hosts them.

图图 washes a paw between rounds, 小黑 taps the cups while they move, 小白 hisses when a round goes wrong. Only
the cats' existing paintings are used (features/companions.py), moved by small program actions: a hop for a
success, turning away or crouching for a miss.
"""
import math

from PIL import Image, ImageOps, ImageTk

SUCCESS = {'correct', 'combo', 'gold', 'win', 'ring', 'tier', 'record', 'hold', 'perfect'}
FAILURE = {'wrong', 'hurt', 'crash', 'lose', 'pad_wrong', 'miss'}
CHEER_SECONDS = .5
SULK_SECONDS = .9
LINES = {'tutu': '图图在一边洗着爪子主持', 'black': '小黑蹲在一边帮忙敲桶', 'white': '小白坐在一边当裁判'}


class Host:
    def __init__(self, who):
        self.who = who
        self.cheered = self.sulked = -1e9

    def react(self, events, now):
        if SUCCESS & set(events):
            self.cheered = now
        if FAILURE & set(events):
            self.sulked = now

    def pose(self, now, busy=False):
        """(pose, lift px, facing away) for this moment; busy is true while the game's pieces move."""
        if now - self.sulked < SULK_SECONDS:
            return {'white': ('hiss', 0., False), 'black': ('crouch', 0., False)}.get(self.who, ('sit', 0., True))
        age = now - self.cheered
        if age < CHEER_SECONDS:
            return ('paw' if self.who == 'black' else 'sit'), 10 * math.sin(math.pi * age / CHEER_SECONDS), False
        if self.who == 'black' and busy:
            return ('paw' if int(now * 4) % 2 else 'sit'), 0., False
        if self.who == 'tutu' and now % 4 > 2.8:
            return 'groom', 0., False
        return 'sit', 0., False


class HostArt:
    """Tk photos of the host's paintings and its shadow, for canvases that have no other image cache."""

    def __init__(self, master, images):
        self.master, self.images, self.photos = master, images, {}

    def host(self, name, size, flip):
        key = (name, size, flip)
        if key not in self.photos:
            image = self.images[name].resize((size, size), Image.Resampling.LANCZOS)
            self.photos[key] = ImageTk.PhotoImage(ImageOps.mirror(image) if flip else image, master=self.master)
        return self.photos[key]

    def shadow(self, width):
        from features.minigames.game_view import shadow
        width = max(12, round(width / 4) * 4)
        if ('shadow', width) not in self.photos:
            self.photos['shadow', width] = ImageTk.PhotoImage(shadow(width), master=self.master)
        return self.photos['shadow', width]


def draw_host(canvas, art, state, host, now, x, feet, size, *, busy=False, faces_right=True):
    """art gives host(name, size, flip) and shadow(width) photos; the cats' paintings face left unflipped."""
    from features.companions import sprite
    pose, lift, away = host.pose(now, busy)
    name = sprite(state, host.who, pose, now)
    flip = faces_right != away
    canvas.create_image(x, feet + 6, image=art.shadow(size * .5), tags='game_host')
    canvas.create_image(x, feet - lift + size * .04, image=art.host(name, size, flip), anchor='s', tags='game_host')

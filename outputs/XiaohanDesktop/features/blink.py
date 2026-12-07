"""Blinks for the desktop's standing paintings: lids painted over the eyes in the colour of the fur around them.

汉堡's eyes are found on her paintings as the two dark round marks highest on her head. The cats' eyes are
annotated, since 小黑's yellow eyes are lighter than its fur. A blink swaps the painting for a half-closed and
then a closed variant for a few frames, so head, ears and tail still bend it as usual.
"""
import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageMath, ImageStat

# Eye centre and half width and height on the cats' 256 px standing paintings, read off 6x proofs.
CAT_EYES = {
    'tutu_stand': ((54, 111.5, 4.5, 2.), (72.5, 111.5, 5., 2.)),
    'tutu_kitten_stand': ((50, 118, 5., 4.5), (75, 122.5, 6.5, 4.)),
    'black_stand': ((24, 114, 3., 3.5), (43, 117.5, 5.5, 3.5)),
    'white_stand': ((34, 129, 3.5, 3.5), (52, 134, 5.5, 3.)),
    'white_kitten_stand': ((24.5, 117, 4., 6.), (48, 121, 7., 5.5)),
}
# Half-closed, closed, half-closed: about a fifth of a second, like a relaxed blink.
BLINK_SECONDS = .2
HALF = .06
# Seconds between blinks when nothing prompts one.
GAP = (2.8, 6.5)
INK = (58, 43, 42)
SUPERSAMPLE = 4


def _blobs(dark, box):
    """Connected dark areas in box: (pixel count, left, top, right, bottom)."""
    x0, y0, x1, y1 = box
    seen, found = set(), []
    for y in range(y0, y1):
        for x in range(x0, x1):
            if (x, y) in seen or not dark(x, y):
                continue
            stack, xs, ys = [(x, y)], [], []
            seen.add((x, y))
            while stack:
                px, py = stack.pop()
                xs.append(px)
                ys.append(py)
                for nx, ny in ((px+1, py), (px-1, py), (px, py+1), (px, py-1)):
                    if x0 <= nx < x1 and y0 <= ny < y1 and (nx, ny) not in seen and dark(nx, ny):
                        seen.add((nx, ny))
                        stack.append((nx, ny))
            found.append((len(xs), min(xs), min(ys), max(xs), max(ys)))
    return found


def find_eyes(image, head):
    """The two eyes on one of 汉堡's paintings, or None; head is its mouse_play.HEADS entry."""
    cx, cy = head['centre']
    r = head['radius']
    pixels = image.load()

    def dark(x, y):
        red, green, blue, alpha = pixels[x, y]
        return alpha > 200 and .3*red + .59*green + .11*blue < 85
    box = (max(0, cx-round(1.1*r)), max(0, cy-r), min(image.width, cx+round(1.1*r)), min(image.height, cy+round(.35*r)))
    # Eye-sized round marks, highest first; the nose sits lower than both eyes.
    marks = sorted((b for b in _blobs(dark, box) if 5 <= b[0] <= 160 and 2 <= b[3]-b[1]+1 <= 18 and 2 <= b[4]-b[2]+1 <= 18),
                   key=lambda b: b[2]+b[4])
    for index, a in enumerate(marks):
        for b in marks[index+1:]:
            if abs((a[2]+a[4])-(b[2]+b[4]))/2 <= .35*r and abs((a[1]+a[3])-(b[1]+b[3]))/2 >= .25*r:
                return tuple(((m[1]+m[3])/2, (m[2]+m[4])/2, (m[3]-m[1]+1)/2, (m[4]-m[2]+1)/2)
                             for m in sorted((a, b), key=lambda m: m[1]))
    return None


def _fur(region, hole, eye_size):
    """The region with the hole filled from the fur around it: a blur of the surroundings, normalised by how
    much of each neighbourhood counts, so the lid takes on the gradient of the face.

    Only opaque pixels near the ring's own colour count, so the nose, the other side of a blaze or the
    transparent edge of the painting do not tint the lid.
    """
    rgb = region.convert('RGB')
    ring = ImageChops.subtract(hole.filter(ImageFilter.MaxFilter(3)), hole)
    ring = ImageChops.multiply(ring, region.getchannel('A').point(lambda a: 255 if a > 200 else 0))
    median = tuple(round(v) for v in ImageStat.Stat(rgb, ring).median) if ring.getbbox() else (240, 232, 226)
    distance = ImageChops.difference(rgb, Image.new('RGB', rgb.size, median)).convert('L')
    known = ImageChops.multiply(ImageChops.invert(hole), distance.point(lambda d: 255 if d < 40 else 0))
    known = ImageChops.multiply(known, region.getchannel('A').point(lambda a: 255 if a > 200 else 0))
    radius = max(2., eye_size)
    weight = known.filter(ImageFilter.GaussianBlur(radius))
    bands = []
    for band, fallback in zip(rgb.split(), median):
        spread = ImageChops.multiply(band, known).filter(ImageFilter.GaussianBlur(radius))
        filled = ImageMath.eval('convert(min(a*255/max(b, 1), 255), "L")', a=spread, b=weight)
        # Where too little fur counts nearby, fall back to the ring's colour.
        bands.append(Image.composite(filled, Image.new('L', band.size, fallback), weight.point(lambda w: 255 if w > 12 else 0)))
    return Image.merge('RGB', bands).convert('RGBA')


def lidded(image, eyes, level):
    """The painting with lids half (level 1) or fully (level 2) over each eye."""
    out = image.copy()
    s = SUPERSAMPLE
    for eye in eyes:
        x, y, hw, hh = eye
        left, top = int(x-2*hw-5), int(y-2*hh-5)
        width, height = int(x+2*hw+5)-left+1, int(y+2*hh+5)-top+1
        lid = Image.new('L', (width*s, height*s))
        draw = ImageDraw.Draw(lid)
        # The lid reaches a little past the eye so its dark rim is covered too.
        oval = ((x-hw-1.8-left)*s, (y-hh-1.8-top)*s, (x+hw+1.8-left)*s, (y+hh+1.8-top)*s)
        draw.ellipse(oval, fill=255)
        hole = lid.resize((width, height), Image.Resampling.BOX).point(lambda a: 255 if a else 0)
        edge = y-hh*.05 if level == 1 else y+hh*.2
        if level == 1:
            # The upper lid has come halfway down: the lower half of the eye still shows.
            draw.rectangle((0, (edge-top)*s, width*s, height*s), fill=0)
        line = Image.new('L', (width*s, height*s))
        curve = [((x+hw*t*1.15-left)*s, (edge+(hh*.35 if level == 2 else hh*.12)*(1-t*t)-top)*s)
                 for t in (i/8-1 for i in range(17))]
        ImageDraw.Draw(line).line(curve, fill=230, width=round((1.5 if level == 2 else 1.1)*s), joint='curve')
        lid, line = lid.resize((width, height), Image.Resampling.BOX), line.resize((width, height), Image.Resampling.BOX)
        region = out.crop((left, top, left+width, top+height))
        region = Image.composite(_fur(region, hole, (hw+hh)/2+1), region, lid)
        region = Image.composite(Image.new('RGBA', region.size, INK+(255,)), region, line)
        # Lids only cover fur: keep the painting's own transparency.
        region.putalpha(out.crop((left, top, left+width, top+height)).getchannel('A'))
        out.paste(region, (left, top))
    return out


class Blinker:
    """When the partner blinks: every few seconds on its own, and at once when something happens to it."""

    def __init__(self, seed=None):
        self.random = random.Random(seed)
        self.started = -1e9
        self.next = None

    def trigger(self, now):
        if now-self.started >= BLINK_SECONDS:
            self.started = now

    def level(self, now):
        """0 open, 1 half closed, 2 closed."""
        if self.next is None or now >= self.next:
            if self.next is not None:
                self.trigger(now)
            # Now and then a quick double blink.
            gap = self.random.uniform(*GAP)
            self.next = now+(BLINK_SECONDS+.12 if self.random.random() < .15 else gap)
        t = now-self.started
        if not 0 <= t < BLINK_SECONDS:
            return 0
        return 1 if t < HALF or t >= BLINK_SECONDS-HALF else 2

    def animating(self, now):
        return 0 <= now-self.started < BLINK_SECONDS+.05

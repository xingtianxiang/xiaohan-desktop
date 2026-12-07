"""Painted art for the desktop's menus: the hover-menu and "more" panel icons and the job icons.

The files live in assets/ subfolders (assets/ui/tools, assets/ui/jobs) and are looked up with picture(); a missing
one returns None and the caller keeps its own drawing or plain text. rounded_mask() shapes the scene windows.
"""
from functools import lru_cache

from PIL import Image, ImageDraw

from core.paths import ASSETS


def rounded_mask(size, radius):
    """A rounded-rectangle alpha mask drawn at 4x and averaged down, so its corners blend with the desktop."""
    big = Image.new('L', (size[0]*4, size[1]*4), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, size[0]*4-1, size[1]*4-1), radius*4, fill=255)
    return big.resize(size, Image.Resampling.BOX)


@lru_cache(maxsize=256)
def picture(name, box, anchor=None):
    """Painted art from assets/<name>.png scaled to fit box (width, height), or None when there is none.

    anchor 'center' or 'bottom' pads the result to exactly box, so it can stand in for a drawing of that size;
    without it the scaled image keeps its own shape. The cached image is shared, so callers must not draw on it.
    """
    path = ASSETS/f'{name}.png'
    if not path.is_file():
        return None
    with Image.open(path) as image:
        image = image.convert('RGBA')
    scale = min(box[0]/image.width, box[1]/image.height)
    size = (max(1, round(image.width*scale)), max(1, round(image.height*scale)))
    image = image.resize(size, Image.Resampling.LANCZOS)
    if anchor is None:
        return image
    framed = Image.new('RGBA', box)
    framed.alpha_composite(image, ((box[0]-size[0])//2, (box[1]-size[1])//2 if anchor == 'center' else box[1]-size[1]))
    return framed

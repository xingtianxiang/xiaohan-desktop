"""Per-pixel alpha for the pet window on Windows: the Tk canvas stays the display list, Pillow draws it.

Tk gives Windows windows only a 1-bit colour key, which cut the fur's soft edge at alpha 128. Here the
window's native frame is a layered window: after each render the canvas items are read back in stacking
order, drawn into one RGBA frame and handed to UpdateLayeredWindow, which blends every pixel with the
desktop. Features keep drawing on the canvas and checks keep finding items by tag; only what reaches the
screen changes. Measurements and limits: work/desktop-qa/layered-alpha/conclusion.md.
https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-updatelayeredwindow

A canvas whose background is the transparent key colour is see-through; any other background is opaque.
Tk must not get -alpha or -transparentcolor on this window afterwards (they switch the window to
SetLayeredWindowAttributes); if a caller does, the next frame restores the layered style.
"""
import ctypes
from ctypes import wintypes
from io import BytesIO
import math
import os
from pathlib import Path
import tkinter as tk
import weakref

from PIL import Image, ImageDraw, ImageFont, ImageTk

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x80000
SWP_NOZORDER, SWP_NOACTIVATE = 0x4, 0x10
ULW_ALPHA = 2
AC_SRC_OVER, AC_SRC_ALPHA = 0, 1
BI_RGB = DIB_RGB_COLORS = 0
ERROR_INVALID_PARAMETER = 87
# Pixels fainter than this are dropped: a layered window takes clicks on every pixel with alpha above 0,
# and the keying haze left on some paintings would otherwise catch clicks around her.
CLICK_ALPHA = 16
FONT_DIR = Path(os.environ.get('WINDIR', 'C:/Windows'))/'Fonts'
# Font files for the families the pet window uses, (regular, bold) as (file, face index in a collection).
FONT_FILES = {
    'microsoft yahei ui': (('msyh.ttc', 1), ('msyhbd.ttc', 1)),
    'microsoft yahei': (('msyh.ttc', 0), ('msyhbd.ttc', 0)),
    'segoe ui': (('segoeui.ttf', 0), ('segoeuib.ttf', 0)),
    'segoe ui symbol': (('seguisym.ttf', 0), ('seguisym.ttf', 0)),
}
# Tk finds a font for glyphs the chosen one lacks (♥ ✦ ▶); Pillow does not, so try these in order.
FALLBACK_FAMILIES = ('segoe ui symbol', 'microsoft yahei ui')
OPTIONS = {
    'image': ('image', 'anchor'),
    'text': ('text', 'fill', 'font', 'anchor', 'width', 'justify'),
    'rectangle': ('fill', 'outline', 'width'),
    'oval': ('fill', 'outline', 'width'),
    'arc': ('fill', 'outline', 'width', 'start', 'extent', 'style'),
    'polygon': ('fill', 'outline', 'width', 'smooth', 'splinesteps'),
    'line': ('fill', 'width', 'smooth', 'splinesteps', 'capstyle', 'arrow', 'arrowshape'),
}


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte),
                ('SourceConstantAlpha', ctypes.c_ubyte), ('AlphaFormat', ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG),
                ('biPlanes', wintypes.WORD), ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD),
                ('biSizeImage', wintypes.DWORD), ('biXPelsPerMeter', wintypes.LONG), ('biYPelsPerMeter', wintypes.LONG),
                ('biClrUsed', wintypes.DWORD), ('biClrImportant', wintypes.DWORD)]


if os.name == 'nt':
    _user32 = ctypes.WinDLL('user32', use_last_error=True)
    _gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
    _user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    _user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                            ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                            wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
    _user32.UpdateLayeredWindow.restype = wintypes.BOOL
    _user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    _user32.SetWindowPos.restype = wintypes.BOOL
    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT,
                                        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    _gdi32.CreateDIBSection.restype = ctypes.c_void_p
    _gdi32.SelectObject.argtypes = [wintypes.HDC, ctypes.c_void_p]
    _gdi32.SelectObject.restype = ctypes.c_void_p
    _gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]


# ImageTk.PhotoImage keeps no Pillow image, so every source is recorded as it is pasted into Tk.
_sources = weakref.WeakValueDictionary()
# Set once a Compositor exists: from then on pet-canvas images need no Tk pixels.
_active = False
# One blank Tk photo per (widget, use), reused frame after frame.
_slots = {}


class CanvasImage:
    """A pet-canvas image whose pixels only the compositor draws.

    Tk's own drawing of the layered window is never shown, yet uploading every animation frame into a Tk
    photo and placing it cost about 23 ms a tick (measured while she was petted). A 1x1 blank photo carries
    the item's name; width() and height() report the picture's size. Each use (slot) keeps one photo: deleting
    a Tk image makes Tk redraw the layered canvas, about 3.6 ms each time. Images shown together need different
    slots, and the image must not change afterwards.
    """

    def __init__(self, image, master, slot):
        key = (str(master), slot)
        # A window made again under a new Tk root has the same path but a new interpreter.
        if key not in _slots or _slots[key].tk is not master.tk:
            _slots[key] = tk.PhotoImage(master=master, width=1, height=1)
        self.photo = _slots[key]
        self._source = image if image.mode == 'RGBA' else image.convert('RGBA')
        _sources[str(self.photo)] = self

    def __str__(self):
        return str(self.photo)

    def width(self):
        return self._source.width

    def height(self):
        return self._source.height


def picture(photo):
    """The Pillow image a pet-canvas photo shows, for checks that read its pixels."""
    return photo._source if isinstance(photo, CanvasImage) else ImageTk.getimage(photo)


def canvas_image(image, master, slot):
    """What to place on the pet canvas for a Pillow image: compositor pixels on Windows, a Tk photo elsewhere."""
    return CanvasImage(image, master, slot) if _active else ImageTk.PhotoImage(image, master=master)


def track_photo_sources():
    """Record the Pillow image behind every ImageTk.PhotoImage, keyed by its Tk image name.

    PhotoImage.__init__ pastes its image too, so wrapping paste covers every way one is filled,
    including the ones features/companions.py creates.
    """
    cls = ImageTk.PhotoImage
    if getattr(cls, '_sources_tracked', False):
        return
    paste = cls.paste

    def tracked_paste(self, im, *args, **kwargs):
        paste(self, im, *args, **kwargs)
        self._source = im.convert('RGBA') if im.mode != 'RGBA' else im.copy()
        _sources[str(self)] = self

    cls.paste = tracked_paste
    cls._sources_tracked = True


class LayeredSurface:
    """The window's pixels, handed to UpdateLayeredWindow as a premultiplied 32-bit bitmap."""

    def __init__(self):
        self.dc = _gdi32.CreateCompatibleDC(None)
        if not self.dc:
            raise ctypes.WinError(ctypes.get_last_error())
        self.size = self.bitmap = self.previous = self.hwnd = None
        self.bits = ctypes.c_void_p()
        self.blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)

    def adopt(self, hwnd):
        """Make sure hwnd is layered; False when that took a change, so the next frame must be sent."""
        style = _user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        if hwnd == self.hwnd and style & WS_EX_LAYERED:
            return True
        # Clearing the bit first also drops attributes Tk set with SetLayeredWindowAttributes.
        _user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style & ~WS_EX_LAYERED)
        _user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED)
        self.hwnd = hwnd
        return False

    def present(self, frame):
        """Show a straight-alpha RGBA frame; Pillow's BGRa packer premultiplies, as AC_SRC_ALPHA requires."""
        if frame.size != self.size:
            self._allocate(frame.size)
        data = frame.tobytes('raw', 'BGRa')
        ctypes.memmove(self.bits, data, len(data))
        size, source = wintypes.SIZE(*frame.size), wintypes.POINT(0, 0)
        for attempt in range(2):
            if _user32.UpdateLayeredWindow(self.hwnd, None, None, ctypes.byref(size), self.dc, ctypes.byref(source),
                                           0, ctypes.byref(self.blend), ULW_ALPHA):
                return
            error = ctypes.get_last_error()
            if error != ERROR_INVALID_PARAMETER or attempt:
                raise ctypes.WinError(error)
            # Tk set -alpha or -transparentcolor on the window since the last frame.
            hwnd, self.hwnd = self.hwnd, None
            self.adopt(hwnd)

    def _allocate(self, size):
        self._release()
        # A negative height makes the DIB top-down, the row order Pillow uses.
        header = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=size[0], biHeight=-size[1],
                                  biPlanes=1, biBitCount=32, biCompression=BI_RGB)
        self.bitmap = _gdi32.CreateDIBSection(self.dc, ctypes.byref(header), DIB_RGB_COLORS, ctypes.byref(self.bits), None, 0)
        if not self.bitmap:
            raise ctypes.WinError(ctypes.get_last_error())
        self.previous = _gdi32.SelectObject(self.dc, self.bitmap)
        self.size = size

    def _release(self):
        if self.bitmap:
            _gdi32.SelectObject(self.dc, self.previous)
            _gdi32.DeleteObject(self.bitmap)
            self.bitmap = None

    def close(self):
        self._release()
        if self.dc:
            _gdi32.DeleteDC(self.dc)
            self.dc = None


def pixel(value):
    """Tk's rounding from canvas to window coordinates (half away from zero)."""
    return int(value+.5) if value > 0 else int(value-.5)


def blit(frame, image, x, y):
    """alpha_composite that clips at every edge of the frame."""
    if x >= frame.width or y >= frame.height or x+image.width <= 0 or y+image.height <= 0:
        return
    frame.alpha_composite(image, (max(x, 0), max(y, 0)), (max(-x, 0), max(-y, 0)))


def spline(points, closed, steps):
    """Tk's smooth=true curve: quadratic Bézier pieces through the midpoints of the control polygon."""
    count = len(points)
    if count < 3:
        return points
    middle = lambda a, b: ((a[0]+b[0])/2, (a[1]+b[1])/2)
    if closed:
        pieces = [(middle(points[i-1], points[i]), points[i], middle(points[i], points[(i+1) % count])) for i in range(count)]
    else:
        pieces = [(points[0] if i == 1 else middle(points[i-1], points[i]), points[i],
                   points[-1] if i == count-2 else middle(points[i], points[i+1])) for i in range(1, count-1)]
    curve = [pieces[0][0]]
    for start, control, end in pieces:
        for step in range(1, steps+1):
            t = step/steps
            curve.append(tuple((1-t)**2*s+2*(1-t)*t*c+t*t*e for s, c, e in zip(start, control, end)))
    return curve


class Fonts:
    """Pillow fonts and Tk's own vertical metrics for each Tk font description on the canvas."""

    def __init__(self, tk):
        self.tk = tk
        self.scaling = float(tk.call('tk', 'scaling'))
        self.specs, self.files, self.coverage = {}, {}, {}

    def file(self, family, bold, size):
        files = FONT_FILES.get(family, FONT_FILES['microsoft yahei ui'])
        name, index = files[1 if bold else 0]
        key = (name, index, size)
        if key not in self.files:
            self.files[key] = ImageFont.truetype(str(FONT_DIR/name), size, index=index)
        return self.files[key]

    def spec(self, description):
        if description not in self.specs:
            actual = dict(zip(*[iter(self.tk.splitlist(self.tk.call('font', 'actual', description)))]*2))
            metrics = dict(zip(*[iter(self.tk.splitlist(self.tk.call('font', 'metrics', description)))]*2))
            size = int(actual['-size'])
            # Tk sizes are points when positive and pixels when negative.
            pixels = -size if size < 0 else max(1, round(size*self.scaling))
            bold = actual['-weight'] == 'bold'
            family = str(actual['-family']).lower()
            chain = [self.file(family, bold, pixels)]
            chain += [self.file(name, bold, pixels) for name in FALLBACK_FAMILIES if name != family]
            self.specs[description] = (chain, int(metrics['-ascent']), int(metrics['-linespace']))
        return self.specs[description]

    def has(self, font, char):
        """Whether the font draws the character itself rather than its missing-glyph box."""
        if char.isspace():
            return True
        key = (id(font), char)
        if key not in self.coverage:
            self.coverage[key] = self._shape(font, char) != self._shape(font, '\uffff')
        return self.coverage[key]

    @staticmethod
    def _shape(font, char):
        left, top, right, bottom = font.getbbox(char)
        image = Image.new('L', (max(1, right-left), max(1, bottom-top)))
        ImageDraw.Draw(image).text((-left, -top), char, font=font, fill=255)
        return image.size, image.tobytes()

    def runs(self, chain, text):
        """The text split into (font, part) pieces, each part drawn by the first font that has it."""
        pieces = []
        for char in text:
            font = next((f for f in chain if self.has(f, char)), chain[0])
            if pieces and pieces[-1][0] is font:
                pieces[-1][1] += char
            else:
                pieces.append([font, char])
        return pieces

    def length(self, chain, text):
        return sum(font.getlength(part) for font, part in self.runs(chain, text))


def wrap(text, width, measure):
    """Tk's -width wrapping: break at the last space that fits, else between characters."""
    lines = []
    for paragraph in text.split('\n'):
        if width <= 0:
            lines.append(paragraph)
            continue
        line = ''
        for char in paragraph:
            if not line or measure(line+char) <= width:
                line += char
                continue
            cut = line.rfind(' ')
            if cut > 0:
                lines.append(line[:cut])
                line = line[cut+1:]+char
            else:
                lines.append(line)
                line = char
        lines.append(line)
    return lines


class Compositor:
    """Draws the pet canvas into the layered window after every render."""

    def __init__(self, root, canvas, transparent):
        global _active
        track_photo_sources()
        _active = True
        self.root, self.canvas, self.transparent = root, canvas, transparent
        self.surface = LayeredSurface()
        self.fonts = Fonts(root.tk)
        self.colours = {}
        self.read_back = {}
        self.shown = self.frame = None
        self.keep_frame = False
        self.clip = [0 if value < CLICK_ALPHA else value for value in range(256)]

    def place(self, width, height, x, y):
        """Move the native window now, after Tk was told the same geometry.

        Raising a layered window makes Tk re-read where the window is, which drops a geometry change still
        waiting for Tk's idle time; moving the window directly keeps Tk and the screen in step.
        """
        if self.root.winfo_ismapped():
            _user32.SetWindowPos(int(self.root.wm_frame(), 16), None, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE)

    def colour(self, name):
        if name not in self.colours:
            self.colours[name] = tuple(value >> 8 for value in self.canvas.winfo_rgb(name))
        return self.colours[name]

    def source(self, name):
        photo = _sources.get(name)
        if photo is not None:
            return photo._source, id(photo._source)
        # A Tk image nobody pasted through ImageTk: read it back once.
        if name not in self.read_back:
            data = self.canvas.tk.call(name, 'data', '-format', 'png')
            self.read_back[name] = Image.open(BytesIO(data if isinstance(data, bytes) else data.encode('latin-1'))).convert('RGBA')
        return self.read_back[name], name

    def items(self):
        canvas = self.canvas
        listed = []
        for item in canvas.find_all():
            kind = canvas.type(item)
            if kind not in OPTIONS or canvas.itemcget(item, 'state') == 'hidden':
                continue
            options = tuple(canvas.itemcget(item, key) for key in OPTIONS[kind])
            image = self.source(options[0]) if kind == 'image' and options[0] else None
            listed.append((kind, tuple(canvas.coords(item)), options, image))
        return listed

    def present(self):
        """Send the canvas to the screen when it changed since the last frame."""
        root = self.root
        if not root.winfo_ismapped():
            return
        canvas = self.canvas
        size = (int(canvas.cget('width')), int(canvas.cget('height')))
        background = canvas.cget('bg')
        items = self.items()
        # Drawing rounds to whole pixels, so sub-pixel drift (her idle bob) does not need a new frame.
        key = (size, background, [(kind, tuple(map(pixel, coords)), options, image and image[1])
                                  for kind, coords, options, image in items])
        if not self.surface.adopt(int(root.wm_frame(), 16)):
            self.shown = None
        if key == self.shown:
            return
        frame = Image.new('RGBA', size, (0, 0, 0, 0) if background == self.transparent else self.colour(background)+(255,))
        for kind, coords, options, image in items:
            getattr(self, 'draw_'+kind)(frame, coords, options, image and image[0])
        if self.keep_frame:
            # As drawn, before faint pixels are dropped, for checks that pick pixels by their alpha.
            self.frame = frame.copy()
        frame.putalpha(frame.getchannel('A').point(self.clip))
        self.surface.present(frame)
        self.shown = key

    def draw_image(self, frame, coords, options, image):
        if image is None:
            return
        anchor = options[1]
        x, y = pixel(coords[0]), pixel(coords[1])
        if anchor in ('n', 'center', 's'):
            x -= image.width//2
        elif anchor in ('ne', 'e', 'se'):
            x -= image.width
        if anchor in ('w', 'center', 'e'):
            y -= image.height//2
        elif anchor in ('sw', 's', 'se'):
            y -= image.height
        blit(frame, image, x, y)

    def draw_text(self, frame, coords, options, _):
        text, fill, font, anchor, width, justify = options
        if not text or not fill:
            return
        chain, ascent, linespace = self.fonts.spec(font)
        measure = lambda line: self.fonts.length(chain, line)
        lines = wrap(text, pixel(float(width)), measure)
        widths = [measure(line) for line in lines]
        block_width, block_height = math.ceil(max(widths)), linespace*len(lines)
        x, y = pixel(coords[0]), pixel(coords[1])
        if anchor in ('n', 'center', 's'):
            x -= block_width//2
        elif anchor in ('ne', 'e', 'se'):
            x -= block_width
        if anchor in ('w', 'center', 'e'):
            y -= block_height//2
        elif anchor in ('sw', 's', 'se'):
            y -= block_height
        pad = linespace
        mask = Image.new('L', (block_width+2*pad, block_height+2*pad))
        draw = ImageDraw.Draw(mask)
        for row, (line, line_width) in enumerate(zip(lines, widths)):
            left = pad+{'center': (block_width-line_width)/2, 'right': block_width-line_width}.get(justify, 0)
            baseline = pad+row*linespace+ascent
            for piece_font, part in self.fonts.runs(chain, line):
                draw.text((left, baseline), part, font=piece_font, fill=255, anchor='ls')
                left += piece_font.getlength(part)
        # Ink with the glyph coverage as alpha; drawing straight onto see-through pixels would darken the edges.
        layer = Image.new('RGBA', mask.size, self.colour(fill)+(255,))
        layer.putalpha(mask)
        blit(frame, layer, x-pad, y-pad)

    @staticmethod
    def _box(coords, width):
        """Fill box and outline box in Pillow's inclusive terms for Tk's x1 y1 x2 y2 and line width."""
        x1, y1, x2, y2 = (pixel(v) for v in coords)
        out, extra = width//2, (width-1)//2
        return (x1, y1, x2-1, y2-1), (x1-out, y1-out, x2+extra, y2+extra)

    def draw_rectangle(self, frame, coords, options, _):
        fill, outline, width = options
        width = pixel(float(width)) if outline else 0
        inner, outer = self._box(coords, width)
        draw = ImageDraw.Draw(frame)
        if fill and inner[2] >= inner[0] and inner[3] >= inner[1]:
            draw.rectangle(inner, fill=self.colour(fill))
        if width:
            draw.rectangle(outer, outline=self.colour(outline), width=width)

    def draw_oval(self, frame, coords, options, _):
        fill, outline, width = options
        width = pixel(float(width)) if outline else 0
        inner, outer = self._box(coords, width)
        draw = ImageDraw.Draw(frame)
        if fill and inner[2] >= inner[0] and inner[3] >= inner[1]:
            draw.ellipse(inner, fill=self.colour(fill))
        if width:
            draw.ellipse(outer, outline=self.colour(outline), width=width)

    def draw_arc(self, frame, coords, options, _):
        fill, outline, width, start, extent, style = options
        start, extent = float(start), float(extent)
        # Tk turns counter-clockwise from three o'clock, Pillow clockwise.
        begin, end = (-(start+extent), -start) if extent > 0 else (-start, -(start+extent))
        width = pixel(float(width)) if outline else 0
        inner, outer = self._box(coords, width)
        draw = ImageDraw.Draw(frame)
        if style == 'arc':
            if width:
                draw.arc(outer, begin, end, fill=self.colour(outline), width=width)
            return
        shape = draw.pieslice if style == 'pieslice' else draw.chord
        if fill:
            shape(inner, begin, end, fill=self.colour(fill))
        if width:
            shape(outer, begin, end, outline=self.colour(outline), width=width)

    def draw_polygon(self, frame, coords, options, _):
        fill, outline, width, smooth, steps = options
        points = [(pixel(x), pixel(y)) for x, y in zip(coords[::2], coords[1::2])]
        if smooth not in ('0', 'false', ''):
            points = [(pixel(x), pixel(y)) for x, y in spline(points, True, int(steps))]
        if len(points) < 2:
            return
        draw = ImageDraw.Draw(frame)
        if fill:
            draw.polygon(points, fill=self.colour(fill))
        width = pixel(float(width))
        if outline and width:
            draw.line(points+[points[0]], fill=self.colour(outline), width=width, joint='curve')

    def draw_line(self, frame, coords, options, _):
        fill, width, smooth, steps, capstyle, arrow, arrowshape = options
        if not fill:
            return
        points = [(x, y) for x, y in zip(coords[::2], coords[1::2])]
        if smooth not in ('0', 'false', ''):
            points = spline(points, points[0] == points[-1], int(steps))
        width = max(1, pixel(float(width)))
        colour = self.colour(fill)
        draw = ImageDraw.Draw(frame)
        heads = []
        if arrow in ('first', 'both'):
            heads.append((points[1], points[0]))
        if arrow in ('last', 'both'):
            heads.append((points[-2], points[-1]))
        for back, tip in heads:
            neck, length, half = (float(v) for v in self.canvas.tk.splitlist(arrowshape))
            dx, dy = tip[0]-back[0], tip[1]-back[1]
            norm = math.hypot(dx, dy) or 1
            ux, uy = dx/norm, dy/norm
            half += width/2
            draw.polygon([tip, (tip[0]-ux*length-uy*half, tip[1]-uy*length+ux*half), (tip[0]-ux*neck, tip[1]-uy*neck),
                          (tip[0]-ux*length+uy*half, tip[1]-uy*length-ux*half)], fill=colour)
        draw.line([(pixel(x), pixel(y)) for x, y in points], fill=colour, width=width, joint='curve' if width > 2 else None)
        if capstyle == 'round' and width > 2:
            radius = width/2
            for x, y in (points[0], points[-1]):
                draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=colour)

    def close(self):
        self.surface.close()

"""The desktop menus' card look, matching the mini games' cards: rounded cream cards on a soft shadow.

The panels keep their Tk widgets, which checks drive by name, so the look comes from four parts: Windows 11 rounds
the panel windows and gives them the system shadow (DWM), buttons are CardButton canvases showing a Pillow card face
for each state, meters are rounded pills, and panels fade in and out over about 150 ms.
"""
import ctypes
from collections import OrderedDict
from ctypes import wintypes
import os
import time
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from shell.desktop_platform import UI_FONT

PAPER = '#fffaf2'
INK = '#30504c'
TEAL = '#2e796c'
DISABLED_INK = '#97a59b'
TRACK = (229, 233, 223)
# Card faces per state: fill, outline, shadow strength, vertical offset of the card (px).
FACES = {
    'normal': ((250, 246, 237), (233, 226, 211), 40, 0),
    'hover': ((255, 252, 245), (79, 150, 136), 62, -1),
    'pressed': ((229, 239, 231), (46, 121, 108), 16, 1),
    'disabled': ((245, 242, 235), (236, 231, 221), 0, 0),
}
RADIUS = 9
OPEN_MS = 150
CLOSE_MS = 120
# Windows 11 window attributes: corner preference (round) and the 1 px border colour.
DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND = 33, 2
DWMWA_BORDER_COLOR = 34
BORDER = 0x00d3dccf  # COLORREF is 0x00BBGGRR: a soft sage edge
NO_BORDER = 0xFFFFFFFE  # DWMWA_COLOR_NONE
# A new panel waits nearly transparent until Tk has painted each of its widgets, and at most this long. Fully
# transparent would not do: Windows sends no paint messages to the widgets of a window at alpha 0.
PAINT_LIMIT_MS = 250
HIDDEN_ALPHA = .01


def _rgb(colour):
    if isinstance(colour, tuple):
        return colour
    colour = colour.lstrip('#')
    return tuple(int(colour[i:i+2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(round(x+(y-x)*t) for x, y in zip(a, b))


_photos = OrderedDict()


def _cached_photo(key, make):
    """Tk photos of finished faces and pills, shared by every widget; the oldest go first."""
    if key in _photos:
        _photos.move_to_end(key)
    else:
        _photos[key] = ImageTk.PhotoImage(make())
        if len(_photos) > 256:
            _photos.popitem(last=False)
    return _photos[key]


def card_face(width, height, state='normal', fill=None, background=PAPER):
    """A rounded card with its shadow, drawn at 2x and reduced, on an opaque background of the panel's colour.

    background None leaves the corners and shadow see-through (RGBA), for cards drawn on the layered pet window.
    """
    face_fill, outline, shadow, offset = FACES[state]
    if fill is not None and state != 'disabled':
        # A selected or highlighted card keeps its own tint, a little lighter when hovered.
        face_fill = _mix(_rgb(fill), (255, 255, 255), .25) if state == 'hover' else _rgb(fill)
        outline = FACES['hover'][1] if state == 'normal' else outline
    s = 2
    image = Image.new('RGBA', (width*s, height*s), (0, 0, 0, 0) if background is None else _rgb(background)+(255,))
    if shadow:
        layer = Image.new('RGBA', image.size)
        ImageDraw.Draw(layer).rounded_rectangle((2*s, (3+offset)*s, (width-2)*s, (height-1)*s), RADIUS*s,
                                                fill=(40, 75, 60, shadow))
        image.alpha_composite(layer.filter(ImageFilter.GaussianBlur(2*s)))
    top = (1+offset)*s
    ImageDraw.Draw(image).rounded_rectangle((1*s, top, (width-1)*s-1, (height-3+offset)*s), RADIUS*s,
                                            fill=face_fill+(255,), outline=outline+(255,), width=s)
    if background is None:
        # Reduced premultiplied, so the see-through corners do not pull dark colour into the edge.
        return image.convert('RGBa').resize((width, height), Image.Resampling.LANCZOS).convert('RGBA')
    return image.resize((width, height), Image.Resampling.LANCZOS).convert('RGB')


def face_photo(width, height, state='normal', fill=None, background=PAPER):
    return _cached_photo(('face', width, height, state, fill, background),
                         lambda: card_face(width, height, state, fill, background))


def pill(width, height, fraction, colour, background=PAPER, track=TRACK):
    """A rounded meter: the track, and the filled part with round ends, drawn at 4x and reduced."""
    s = 4
    image = Image.new('RGB', (width*s, height*s), _rgb(background))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, width*s-1, height*s-1), height*s/2, fill=_rgb(track))
    filled = round(width*s*max(0., min(1., fraction)))
    if filled >= height*s/2:
        draw.rounded_rectangle((0, 0, filled-1, height*s-1), height*s/2, fill=_rgb(colour))
    return image.resize((width, height), Image.Resampling.LANCZOS)


def pill_photo(width, height, fraction, colour, background=PAPER):
    # Meters move in whole pixels, so their photos are reused.
    steps = round(width*max(0., min(1., fraction)))
    return _cached_photo(('pill', width, height, steps, colour, background),
                         lambda: pill(width, height, steps/width, colour, background))


def _dwm(win, attribute, value):
    if os.name != 'nt' or not win.winfo_exists():
        return
    try:
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(int(win.wm_frame(), 16)), attribute,
                                                   ctypes.byref(value), ctypes.sizeof(value))
    except (OSError, AttributeError):
        pass


def round_window(win):
    """Rounded corners and the system shadow on Windows 11; other systems keep the square window."""
    win.update_idletasks()
    _dwm(win, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.c_int(DWMWCP_ROUND))
    # DWM draws the border even while the window is transparent, so it comes with the fade.
    _dwm(win, DWMWA_BORDER_COLOR, ctypes.c_uint(NO_BORDER))


def _ease_out(t):
    return 1-(1-t)**3


def fade_in(win, duration=OPEN_MS):
    """Opens the window from transparent with an ease-out once Tk has painted its widgets, so it settles rather
    than pops or shows half-drawn cards."""
    pending, started = set(), []

    def collect(widget):
        # Widgets laid out in the window; a page the panel has put away (no manager) is skipped with its contents.
        for child in widget.winfo_children():
            if child.winfo_manager():
                pending.add(str(child))
                collect(child)
    collect(win)

    def step():
        if not win.winfo_exists():
            return
        t = min(1., (time.monotonic()-started[0])*1000/duration)
        win.attributes('-alpha', HIDDEN_ALPHA+(1-HIDDEN_ALPHA)*_ease_out(t))
        if t < 1:
            win.after(15, step)
        else:
            _dwm(win, DWMWA_BORDER_COLOR, ctypes.c_uint(BORDER))

    def begin():
        if not started and win.winfo_exists():
            started.append(time.monotonic())
            step()

    def exposed(event):
        pending.discard(str(event.widget))
        if not pending:
            win.after_idle(begin)  # Tk draws the exposed widgets at idle time
    for name in pending:
        win.nametowidget(name).bind('<Expose>', exposed, add='+')
    win.attributes('-alpha', HIDDEN_ALPHA)
    win.after(PAINT_LIMIT_MS if pending else 1, begin)


def fade_out(win, duration=CLOSE_MS):
    """Fades the window away and then destroys it; it takes no more clicks meanwhile."""
    if not win.winfo_exists():
        return
    started = time.monotonic()
    if os.name == 'nt':
        win.attributes('-disabled', True)
    _dwm(win, DWMWA_BORDER_COLOR, ctypes.c_uint(NO_BORDER))
    start = float(win.attributes('-alpha'))

    def step():
        if not win.winfo_exists():
            return
        t = min(1., (time.monotonic()-started)*1000/duration)
        if t >= 1:
            win.destroy()
            return
        win.attributes('-alpha', start*(1-_ease_out(t)))
        win.after(15, step)
    step()


class CardButton(tk.Canvas):
    """A card that works like the panels' tk.Button: text, image, compound, command, state, bg and fg, invoke(),
    and Return or space when it has the focus. It runs its command when a press is released over it."""

    OWN = ('text', 'command', 'image', 'compound', 'justify', 'anchor', 'width', 'bg', 'fg', 'state', 'font')

    def __init__(self, parent, text='', command=None, *, image=None, compound='center', justify='center',
                 anchor='center', width=0, bg=None, fg=INK, state='normal', font=(UI_FONT, 9), padx=9, pady=6,
                 background=None):
        background = background or parent.cget('bg')
        super().__init__(parent, highlightthickness=0, bd=0, bg=background, cursor='hand2', takefocus=1)
        # The panel colour as RGB, whatever Tk name it was given by (such as SystemButtonFace).
        self.background = tuple(value >> 8 for value in self.winfo_rgb(background))
        self.padx, self.pady = padx, pady
        self.options = dict(text=text, command=command, image=image, compound=compound, justify=justify,
                            anchor=anchor, width=width, bg=bg, fg=fg, state=state, font=font)
        self.hovered = self.pressed = False
        self.typeface = tkfont.Font(root=parent, font=font)
        for sequence, handler in (('<Enter>', self._enter), ('<Leave>', self._leave), ('<ButtonPress-1>', self._press),
                                  ('<ButtonRelease-1>', self._release), ('<Return>', self._key), ('<space>', self._key),
                                  ('<FocusIn>', self._redraw), ('<FocusOut>', self._redraw), ('<Configure>', self._redraw)):
            self.bind(sequence, handler, add='+')
        self._measure()
        # Drawn now at the requested size, so a new panel shows its cards on its first paint.
        self._redraw()

    # Tk-button compatibility.
    def configure(self, cnf=None, **kw):
        kw = {**(cnf or {}), **kw}
        own = {key: kw.pop(key) for key in list(kw) if key in self.OWN}
        if 'font' in own:
            self.typeface = tkfont.Font(root=self, font=own['font'])
        state_changed = 'state' in own and own['state'] != self.options['state']
        self.options.update(own)
        if state_changed and (theme := getattr(self._root(), 'burger_cursors', None)):
            theme.apply(self)
        if kw:
            super().configure(**kw)
        if own:
            self._measure()
            self._redraw()

    config = configure

    def cget(self, key):
        return self.options[key] if key in self.OWN else super().cget(key)

    __getitem__ = cget

    def __setitem__(self, key, value):
        self.configure(**{key: value})

    def invoke(self):
        if self.options['state'] != 'disabled' and self.options['command']:
            return self.options['command']()

    # Size and drawing.
    def _measure(self):
        text = str(self.options['text'])
        lines = text.split('\n') if text else []
        text_width = max((self.typeface.measure(line) for line in lines), default=0)
        text_height = self.typeface.metrics('linespace')*len(lines)
        image = self.options['image']
        icon = (image.width(), image.height()) if image else (0, 0)
        gap = 3 if image and lines else 0
        if self.options['compound'] == 'top':
            width, height = max(text_width, icon[0]), icon[1]+gap+text_height
        elif self.options['compound'] == 'left':
            width, height = icon[0]+gap+2+text_width, max(icon[1], text_height)
        else:
            width, height = max(text_width, icon[0]), max(text_height, icon[1])
        width = max(width, self.options['width']*self.typeface.measure('0'))
        super().configure(width=width+2*self.padx+2, height=height+2*self.pady+3)

    def _state(self):
        if self.options['state'] == 'disabled':
            return 'disabled'
        if self.pressed:
            return 'pressed'
        return 'hover' if self.hovered or self.focus_get() is self else 'normal'

    def _redraw(self, event=None):
        width, height = self.winfo_width(), self.winfo_height()
        if width < 4 or height < 4:
            width, height = int(super().cget('width')), int(super().cget('height'))
        state = self._state()
        offset = FACES[state][3]
        self.delete('all')
        self.create_image(0, 0, anchor='nw', image=face_photo(width, height, state, self.options['bg'], self.background))
        text, image = str(self.options['text']), self.options['image']
        ink = DISABLED_INK if state == 'disabled' else self.options['fg']
        middle = (height-2)/2+offset
        compound, left_aligned = self.options['compound'], self.options['anchor'] == 'w'
        if image and compound == 'top':
            line = self.typeface.metrics('linespace')*max(1, len(text.split('\n')))
            top = (height-2-image.height()-3-line)/2+offset
            self.create_image(width/2, top, image=image, anchor='n')
            self.create_text(width/2, top+image.height()+3, text=text, fill=ink, font=self.typeface,
                             justify=self.options['justify'], anchor='n')
        elif image and compound == 'left':
            self.create_image(self.padx+1, middle, image=image, anchor='w')
            self.create_text(self.padx+1+image.width()+5, middle, text=text, fill=ink, font=self.typeface,
                             justify=self.options['justify'], anchor='w')
        else:
            if image:
                self.create_image(width/2, middle, image=image)
            x = self.padx+1 if left_aligned else width/2
            self.create_text(x, middle, text=text, fill=ink, font=self.typeface,
                             justify=self.options['justify'], anchor='w' if left_aligned else 'center')

    # Pointer and keys.
    def _enter(self, event):
        self.hovered = True
        self._redraw()

    def _leave(self, event):
        self.hovered = self.pressed = False
        self._redraw()

    def _press(self, event):
        if self.options['state'] == 'disabled':
            return
        self.pressed = True
        self._redraw()

    def _release(self, event):
        inside = 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        clicked = self.pressed and inside
        self.pressed = False
        self._redraw()
        if clicked:
            self.invoke()

    def _key(self, event):
        self.invoke()
        return 'break'

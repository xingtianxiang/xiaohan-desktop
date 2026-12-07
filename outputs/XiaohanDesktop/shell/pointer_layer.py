"""A click-through Windows drawing surface for stars outside the pet window."""
import ctypes
from ctypes import wintypes
import tkinter as tk

from features.mouse_play import CIRCLE_MAX_PX
from shell.desktop_platform import TRANSPARENT


class PointerLayer:
    def __init__(self, root):
        self.window = win = tk.Toplevel(root, takefocus=False)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes('-toolwindow', True, '-topmost', True, '-transparentcolor', TRANSPARENT)
        self.canvas = tk.Canvas(win, bg=TRANSPARENT, highlightthickness=0)
        self.canvas.pack(expand=True, fill='both')
        self.origin = None
        self.visible = False

    def show(self, centre):
        radius = CIRCLE_MAX_PX+8
        origin = tuple(round(v)-radius for v in centre)
        if origin != self.origin:
            self.window.geometry(f'{2*radius}x{2*radius}+{origin[0]}+{origin[1]}')
            self.origin = origin
        if not self.visible:
            # Apply to the native wrapper before showing it so even the bright pixels pass clicks.
            win = self.window
            win.update_idletasks()
            user = ctypes.windll.user32
            hwnd = wintypes.HWND(int(win.tk.call('wm','frame',win._w),16))
            style = user.GetWindowLongW(hwnd,-20)
            user.SetWindowLongW(hwnd,-20,style | 0x20 | 0x08000000 | 0x80000)
            win.deiconify()
            self.visible = True
        self.canvas.delete('pointer_trail')

    def hide(self):
        if self.visible:
            self.window.withdraw()
            self.visible = False

"""Windows cursors scoped to this Tk interpreter and its windows."""
import tkinter as tk


ROLES = {
    'Arrow': '普通选择', 'Hand': '链接选择', 'IBeam': '文字选择',
    'SizeAll': '移动', 'SizeWE': '↔ 水平', 'SizeNS': '↕ 垂直',
    'SizeNWSE': '↖↘ 对角线', 'SizeNESW': '↗↙ 对角线',
    'Help': '帮助', 'AppStarting': '后台工作', 'Wait': '等待',
    'Crosshair': '精确选择', 'NWPen': '手写', 'No': '不可用',
    'UpArrow': '候选选择', 'Pin': '位置选择', 'Person': '人员选择',
}


class CursorTheme:
    def __init__(self, root, enabled):
        import ctypes
        from ctypes import wintypes as W
        from shell.system_cursors import SYSTEM_IDS

        self.root = root
        self.enabled = enabled
        # Tk's named Windows cursors share the system handles at their active size.
        self.specs = {
            'Arrow': 'arrow', 'Hand': 'hand2', 'IBeam': 'ibeam', 'SizeAll': 'size',
            'SizeWE': 'size_we', 'SizeNS': 'size_ns', 'SizeNWSE': 'size_nw_se',
            'SizeNESW': 'size_ne_sw', 'Help': 'question_arrow', 'AppStarting': 'starting',
            'Wait': 'wait', 'Crosshair': 'crosshair', 'No': 'no', 'UpArrow': 'uparrow',
        }
        # Tk 8.6 has no symbolic names for these three Windows roles.
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.user.LoadCursorW.argtypes = [W.HINSTANCE, ctypes.c_void_p]
        self.user.LoadCursorW.restype = W.HANDLE
        self.user.SetCursor.argtypes = [W.HANDLE]
        self.user.SetCursor.restype = W.HANDLE
        self.preview_handles = {role: self.user.LoadCursorW(None, SYSTEM_IDS[role])
                                for role in ROLES if role not in self.specs}
        root.bind_all('<Map>', self.on_map, add='+')
        self.apply(root)

    def on_map(self, event):
        if isinstance(event.widget, tk.Misc):
            self.apply(event.widget)

    def apply(self, widget):
        if 'cursor' not in widget.keys():
            return
        if not hasattr(widget, '_original_cursor'):
            widget._original_cursor = str(widget.cget('cursor'))
        native = widget._original_cursor
        role = getattr(widget, '_burger_role', None)
        if role is None:
            role = {'hand2': 'Hand', 'xterm': 'IBeam'}.get(native)
            if native == 'hand2' and 'state' in widget.keys() and str(widget.cget('state')) == 'disabled':
                role = 'No'
            if not native and isinstance(widget, (tk.Tk, tk.Toplevel)):
                role = 'Arrow'
        target = self.specs.get(role, native) if self.enabled else native
        if str(widget.cget('cursor')) != target:
            widget.configure(cursor=target)

    def role(self, widget, role):
        if getattr(widget, '_burger_role', None) != role:
            if role in self.preview_handles and not getattr(widget, '_native_preview_bound', False):
                widget.bind('<Enter>', self.native_preview, add='+')
                widget.bind('<Motion>', self.native_preview, add='+')
                widget._native_preview_bound = True
            widget._burger_role = role
            self.apply(widget)

    def native_preview(self, event):
        handle = self.preview_handles.get(event.widget._burger_role)
        if self.enabled and handle:
            self.user.SetCursor(handle)

    def set_enabled(self, enabled):
        self.enabled = enabled
        def refresh(widget):
            if widget.winfo_ismapped() or widget is self.root:
                self.apply(widget)
            for child in widget.winfo_children():
                refresh(child)
        refresh(self.root)

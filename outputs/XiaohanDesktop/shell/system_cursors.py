"""Temporary Windows cursor scheme. The helper reloads the user's saved scheme on pipe EOF."""
import ctypes
from ctypes import wintypes as W
import os
import subprocess
import sys

from core.paths import APP_DIR, ASSETS
from core.state import CURSOR_SIZES, DEFAULT_CURSOR_SIZE


SYSTEM_IDS = {
    'Arrow': 32512, 'IBeam': 32513, 'Wait': 32514, 'Crosshair': 32515, 'UpArrow': 32516,
    'NWPen': 32631, 'SizeNWSE': 32642, 'SizeNESW': 32643, 'SizeWE': 32644, 'SizeNS': 32645,
    'SizeAll': 32646, 'No': 32648, 'Hand': 32649, 'AppStarting': 32650, 'Help': 32651,
    'Pin': 32671, 'Person': 32672,
}
IMAGE_CURSOR = 2
LR_LOADFROMFILE = 0x10
SPI_SETCURSORS = 0x57


class WindowsCursors:
    def __init__(self):
        self.user = u = ctypes.WinDLL('user32', use_last_error=True)
        u.LoadImageW.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT]
        u.LoadImageW.restype = W.HANDLE
        u.SetSystemCursor.argtypes = [W.HANDLE, W.DWORD]
        u.DestroyCursor.argtypes = [W.HANDLE]
        u.SystemParametersInfoW.argtypes = [W.UINT, W.UINT, W.LPVOID, W.UINT]

    def load(self, role, size):
        handle = self.user.LoadImageW(None, str(ASSETS/'cursors'/(role+'.cur')), IMAGE_CURSOR,
                                      size, size, LR_LOADFROMFILE)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def replace(self, role, handle):
        if not self.user.SetSystemCursor(handle, SYSTEM_IDS[role]):
            raise ctypes.WinError(ctypes.get_last_error())

    def reload(self):
        # Windows reloads the configured .cur/.ani files, including animation frames.
        if not self.user.SystemParametersInfoW(SPI_SETCURSORS, 0, None, 0):
            raise ctypes.WinError(ctypes.get_last_error())


def serve(native, commands, replies):
    request = commands.readline().strip()
    sizes = {str(size).encode('ascii'): size for size in CURSOR_SIZES}
    if request not in sizes:
        return
    size = sizes[request]
    loaded = {}
    applied = False
    try:
        for role in SYSTEM_IDS:
            loaded[role] = native.load(role, size)
        for role in SYSTEM_IDS:
            native.replace(role, loaded[role])
            del loaded[role]  # SetSystemCursor consumes this private handle on success.
            applied = True
        replies.write(b'ready\n')
        replies.flush()
        commands.readline()  # The parent's pipe also closes when its process is killed.
    finally:
        for handle in loaded.values():
            native.user.DestroyCursor(handle)
        if applied:
            native.reload()


def worker():
    # pythonw and windowed PyInstaller builds can have sys.std* = None.
    import msvcrt
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetStdHandle.argtypes = [W.DWORD]
    kernel.GetStdHandle.restype = W.HANDLE
    def pipe(number, flags, mode):
        fd = msvcrt.open_osfhandle(kernel.GetStdHandle(number), flags | os.O_BINARY)
        return os.fdopen(fd, mode)
    with pipe(-10, os.O_RDONLY, 'rb') as commands, pipe(-11, os.O_WRONLY, 'wb') as replies:
        try:
            serve(WindowsCursors(), commands, replies)
        except OSError as exc:
            replies.write((str(exc)+'\n').encode('utf-8'))
            return 1
    return 0


class SystemCursorSession:
    def __init__(self):
        self.process = None
        self.size = None

    def enable(self, size=DEFAULT_CURSOR_SIZE):
        if size not in CURSOR_SIZES:
            raise ValueError('汉堡指针大小不合法')
        previous = self.size if self.process and self.process.poll() is None else None
        if previous == size:
            return
        self.close()
        try:
            self.start(size)
        except OSError:
            if previous is not None:
                self.start(previous)
            raise

    def start(self, size):
        command = [sys.executable]
        if not getattr(sys, 'frozen', False):
            command.extend(['-B', str(APP_DIR/'app.py')])
        command.append('--cursor-session')
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            process.stdin.write(f'{size}\n'.encode('ascii'))
            process.stdin.flush()
            reply = process.stdout.readline()
            if reply != b'ready\n':
                raise OSError(reply.decode('utf-8').strip() or '指针进程未能启动')
        except BaseException:
            process.communicate()
            raise
        self.process = process
        self.size = size

    def close(self):
        if self.process is None:
            return
        process = self.process
        process.communicate()
        if process.returncode:
            WindowsCursors().reload()
        self.process = None

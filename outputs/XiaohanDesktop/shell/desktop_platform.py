"""Desktop paths and native window conventions."""
from pathlib import Path
import os
import sys

from core.paths import APP_DIR

IS_MAC=sys.platform=='darwin'
UI_FONT='PingFang SC' if IS_MAC else 'Microsoft YaHei UI'
TRANSPARENT='systemTransparent' if IS_MAC else '#ff00ff'

if os.name=='nt':
    import ctypes
    from ctypes import wintypes

    class _MonitorInfo(ctypes.Structure):
        _fields_=[('cbSize',wintypes.DWORD),('rcMonitor',wintypes.RECT),('rcWork',wintypes.RECT),('dwFlags',wintypes.DWORD)]

    _user32=ctypes.WinDLL('user32',use_last_error=True)
    _user32.MonitorFromPoint.argtypes=[wintypes.POINT,wintypes.DWORD]
    _user32.MonitorFromPoint.restype=wintypes.HMONITOR
    _user32.GetMonitorInfoW.argtypes=[wintypes.HMONITOR,ctypes.POINTER(_MonitorInfo)]
    _user32.GetMonitorInfoW.restype=wintypes.BOOL
    _user32.FindWindowW.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR]
    _user32.FindWindowW.restype=wintypes.HWND
    MONITOR_DEFAULTTONEAREST=2
    SW_RESTORE=9

# The standalone client (outputs/XiaohanClient, Windows only): beside the program in the portable bundle,
# or next to this program's folder in the repository. Its window title is set in XiaohanClient/Program.cs.
TOWN_EXE=(APP_DIR/'XiaohanTown.exe',APP_DIR.parent/'XiaohanClient'/'XiaohanTown.exe')
TOWN_TITLE='小汉的家 · 锦天花苑'


def screen_bounds(widget,x,y):
    """Return (left, top, right, bottom) of the monitor nearest to screen point (x, y).

    Tk's winfo_screenwidth/height only describe the primary monitor on Windows, which kept the
    pet off secondary screens. MonitorFromPoint picks the monitor under the point, or the nearest
    one when monitors are rearranged:
    https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-monitorfrompoint
    """
    if os.name!='nt':
        return 0,0,widget.winfo_screenwidth(),widget.winfo_screenheight()
    monitor=_user32.MonitorFromPoint(wintypes.POINT(round(x),round(y)),MONITOR_DEFAULTTONEAREST)
    info=_MonitorInfo(cbSize=ctypes.sizeof(_MonitorInfo))
    if not _user32.GetMonitorInfoW(monitor,ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    rect=info.rcMonitor
    return rect.left,rect.top,rect.right,rect.bottom


def town_exe():
    return next((path for path in TOWN_EXE if path.is_file()),None)


def bring_to_front(title):
    """Restore and focus the top-level window with exactly this title; False when there is none."""
    if os.name!='nt':
        return False
    hwnd=_user32.FindWindowW(None,title)
    if not hwnd:
        return False
    _user32.ShowWindow(hwnd,SW_RESTORE)
    _user32.SetForegroundWindow(hwnd)
    return True


def default_data_path():
    if sys.platform=='darwin':
        return Path.home()/'Library/Application Support/XiaohanDesktop/pet.json'
    base=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else APP_DIR
    return base/'data/pet.json'


class MacInstanceLock:
    """Hold the flock descriptor until exit; deleting the lock file would race."""
    def __init__(self,path):
        self.path=Path(path);self.file=None

    def acquire(self):
        import fcntl
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.file=self.path.open('a')
        try:fcntl.flock(self.file,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            self.close();return False
        return True

    def close(self):
        if self.file:
            self.file.close();self.file=None

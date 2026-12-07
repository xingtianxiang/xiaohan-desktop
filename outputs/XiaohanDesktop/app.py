"""Command-line entry: single-instance lock, the pet window, hidden check flags and the update hand-over."""
import argparse
import ctypes
import os
import sys
if __name__ == '__main__' and os.name == 'nt' and sys.argv[1:] == ['--cursor-session']:
    from shell.system_cursors import worker
    raise SystemExit(worker())

from pathlib import Path
import tkinter as tk
from tkinter import messagebox

from core.story_progress import StoryStore, active_story
from features import updater
from shell.desktop_platform import IS_MAC, default_data_path, MacInstanceLock
from shell.pet_window import DesktopPet

def install_update(install_dir,pid):
    """Runs from the staged new build: replace the old program files, then start the pet again."""
    staged=Path(sys.executable).resolve().parent
    try:
        updater.wait_for_exit(pid)
        updater.apply_update(staged,install_dir)
    except updater.UpdateError as exc:
        root=tk.Tk();root.withdraw()
        messagebox.showerror('小汉更新失败',str(exc),parent=root);root.destroy()
    if (install_dir/updater.EXE_NAME).is_file():
        updater.launch(install_dir)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--data',type=Path,default=default_data_path())
    parser.add_argument('--smoke',type=Path)
    parser.add_argument('--verify-package',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--verify-mac',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--apply-update',type=Path,help=argparse.SUPPRESS)
    parser.add_argument('--wait-pid',type=int,help=argparse.SUPPRESS)
    # Test hooks: a local manifest (file: URLs allowed) and a scripted update run.
    parser.add_argument('--update-manifest',help=argparse.SUPPRESS)
    parser.add_argument('--verify-update',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.apply_update:
        if args.wait_pid is None: parser.error('--apply-update 需要 --wait-pid')
        install_update(args.apply_update,args.wait_pid)
        return
    # Smoke checks rewrite growth, outfit and settings, and skip the single-instance lock.
    if args.smoke and args.data.resolve()==default_data_path().resolve():
        parser.error('--smoke 会改写存档，请用 --data 指定一个隔离的测试存档路径')
    if os.name=='nt':
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except OSError:
            pass
    root=tk.Tk();root.withdraw()
    mutex=None;mac_lock=None
    if IS_MAC and not args.verify_mac:
        mac_lock=MacInstanceLock(Path(args.data).with_suffix('.lock'))
        try:acquired=mac_lock.acquire()
        except OSError as exc:
            messagebox.showerror('启动失败',f'无法打开存档目录：{exc}');root.destroy();return
        if not acquired:
            messagebox.showinfo('小汉已经在陪你啦','将鼠标移到小汉身上即可看到互动图标。');root.destroy();return
    if os.name=='nt' and not (args.smoke or args.verify_package or args.verify_update):
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_bool,ctypes.c_wchar_p]
        kernel.CreateMutexW.restype=ctypes.c_void_p
        mutex=kernel.CreateMutexW(None,False,'Local\\XiaohanDesktopCompanion')
        if not mutex:
            messagebox.showerror('启动失败','无法创建单实例锁');root.destroy();return
        if ctypes.get_last_error()==183:
            messagebox.showinfo('小汉已经在陪你啦','将鼠标移到小汉身上即可看到互动图标。');root.destroy();return
    story_dir=os.environ.get('XIAOHAN_STORY_DIR')
    if story_dir is None and args.smoke:
        story_dir=args.smoke.resolve()/'story-profile'
    active_story.set(StoryStore(story_dir))
    try:
        app=DesktopPet(root,args.data,args.smoke,args.update_manifest)
    except (OSError,ValueError,KeyError,RuntimeError) as exc:
        if mac_lock:mac_lock.close()
        messagebox.showerror('小汉未能启动',f'{exc}\n\n已有存档不会被覆盖。');root.destroy();return
    root.deiconify()
    if args.verify_mac:
        from checks.mac_check import schedule
        schedule(app,args.verify_mac)
    if args.verify_package:
        from checks.package_check import schedule
        schedule(app,args.verify_package)
    if args.smoke:
        from checks.smoke import schedule
        schedule(app,args.smoke)
    if args.verify_update:
        from checks.update_check import schedule
        schedule(app,args.verify_update)
    if os.name == 'nt' and not (args.smoke or args.verify_package or args.verify_update):
        from shell.system_cursors import SystemCursorSession
        app.system_cursors = SystemCursorSession()
    try:
        if app.system_cursors and app.state.system_burger_cursor:
            try:
                app.system_cursors.enable(app.state.cursor_size)
            except OSError as exc:
                app.cursors.set_enabled(False)
                app.state.system_burger_cursor = False
                messagebox.showwarning('汉堡指针', f'Windows 无法开启汉堡指针。\n{exc}', parent=root)
        root.mainloop()
    finally:
        if app.system_cursors:
            app.system_cursors.close()
    if mac_lock:mac_lock.close()
    if mutex:
        kernel.CloseHandle.argtypes=[ctypes.c_void_p];kernel.CloseHandle(mutex)

if __name__=='__main__':
    main()

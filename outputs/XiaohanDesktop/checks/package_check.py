"""Opt-in checks run against an extracted disposable release, never a live save."""
import json
from pathlib import Path
import sys
import time
import traceback
from PIL import Image
from core.graph import GRAPHS
from core.state import BIG, PetState, OUTFITS, STAGES, TOILET_URGENT_SECONDS
from core.rules import ACTIONS


def schedule(app, output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    results=[]
    initial=app.state.__dict__.copy()

    def check(name, condition):
        results.append({'name':name,'passed':bool(condition)})
        if not condition:raise AssertionError(name)

    def capture(name, window):
        app.root.update_idletasks()
        if window is app.root:
            app.compositor.keep_frame = True
            app.compositor.shown = None
            app.compositor.present()
            image = app.compositor.frame
        else:
            import ctypes
            from ctypes import wintypes
            from shell.compositor import LayeredSurface
            surface = LayeredSurface()
            try:
                width, height = window.winfo_width(), window.winfo_height()
                surface._allocate((width, height))
                hwnd = wintypes.HWND(int(window.wm_frame(), 16))
                if not ctypes.windll.user32.PrintWindow(hwnd, wintypes.HDC(surface.dc), 2):
                    raise OSError('PrintWindow failed')
                ctypes.windll.gdi32.GdiFlush()
                raw = ctypes.string_at(surface.bits, width*height*4)
                image = Image.frombytes('RGB', (width, height), raw, 'raw', 'BGRX')
            finally:
                surface.close()
        image.save(output/(name+'.png'))

    def run():
        try:
            check('frozen_executable',getattr(sys,'frozen',False))
            check('portable_save_location',app.data_path==Path(sys.executable).resolve().parent/'data/pet.json')
            check('keyboard_listener_registered',app.typing.keyboard.ready.is_set() and not app.typing.keyboard.error and bool(app.typing.keyboard.hwnd))
            check('all_pet_assets_loaded',all(n in app.images for n in GRAPHS.required_assets(OUTFITS)))
            check('desktop_visible',app.root.winfo_ismapped() and app.desktop.winfo_ismapped())
            capture('desktop',app.root)
            app.state.change_companion('tutu')
            for stage,size in ((0,162),(BIG,240)):
                app.state.stage=stage
                app.render(time.monotonic())
                check(f'tutu_stage_{stage}_size',app.hit[2]==size)
                capture(f'tutu-stage-{stage}',app.root)
            for who in ('tutu','black','white'):
                app.state.change_companion(who)
                for stage in (0,BIG):
                    app.state.stage=stage
                    now=time.monotonic()
                    app.typing.keyboard.key_event(65,True,now)
                    app.typing.keyboard.key_event(65,False,now)
                    app.typing.take_keys(now+.05)
                    app.render(now+.05)
                    check(f'{who}_{stage}_keyboard','_typing_' in app.hit[3] and bool(app.desktop.find_withtag('keycap_label')))
                    check(f'{who}_{stage}_effect',not app.desktop.find_withtag('typing_flame'))
                    if stage==BIG:
                        capture(who+'-typing',app.root)
                    app.typing.keyboard.last_activity=-1e10
                    app.stroke_pet()
                    app.render(now+.25)
                    check(f'{who}_{stage}_stroke',app.petting.active(now+.25) and any(key[0]=='cat' and key[4] for key in app.poses))
                    app.cancel_action()
                    app.petting.stop()
            app.state.change_companion('burger')
            app.state.outfit='blue'
            app.state.stage=BIG
            check('pet_adult_burger',app.start_action('pet'))
            app.render(time.monotonic())
            check('contented_burger_shown',app.hit[3]=='blue_contented')
            capture('burger-contented',app.root)
            app.cancel_action()
            app.state.stage=initial['stage']
            from types import SimpleNamespace
            click=SimpleNamespace(x=140,y=210,x_root=app.root.winfo_rootx()+140,y_root=app.root.winfo_rooty()+210)
            app.press(click);app.release(click);app.root.update()
            expected={'feed','water','outdoor','sleep','jobs','toilet','pet','toy','wardrobe','more','burger','tutu','black','white'}
            check('single_menu_all_direct_actions',set(app.buttons)==expected and all(b.winfo_ismapped() for b in app.buttons.values()))
            check('menu_fits',all(b.winfo_rooty()+b.winfo_height() <= app.toolbar.winfo_rooty()+app.toolbar.winfo_height() for b in app.buttons.values()))
            capture('menu',app.toolbar)
            app.buttons['black'].invoke()
            check('one_click_starts_handoff',app.handoff and app.handoff[0]=='black' and app.toolbar is None)
            app.render(app.handoff[1]+4)
            check('handoff_finishes',app.state.companion=='black')
            app.show_toolbar();app.buttons['burger'].invoke();app.render(app.handoff[1]+4)
            app.show_toolbar();app.root.update()
            app.buttons['feed'].event_generate('<ButtonPress-1>',x=32,y=30)
            check('feeding_from_icon',app.action=='feed')
            app.render(time.monotonic());app.cancel_action()
            for action in ('water','sleep','toy'):
                check(action+'_starts',app.start_action(action))
                app.render(time.monotonic());app.cancel_action()
            for outfit in OUTFITS:
                for stage in range(len(STAGES)):
                    for motion in GRAPHS.motions:
                        for name in GRAPHS.frames(outfit,stage,motion):
                            app.photo(name,(160,160))
            check('all_age_outfit_frames_decode',True)
            app.popup();app.root.update()
            check('more_and_growth_panel',app.more is not None and 'toilet' in app.more.bars)
            from shell.system_cursors import WindowsCursors, SYSTEM_IDS
            from core.state import CURSOR_SIZES
            native = WindowsCursors()
            app.more.show('settings')
            for size in CURSOR_SIZES:
                app.more.cursor_sizes[size].invoke()
                for role in SYSTEM_IDS:
                    cursor = native.load(role, size)
                    native.user.DestroyCursor(cursor)
                check(f'cursor_settings_and_assets_{size}', app.state.cursor_size == size)
            app.more.cursor_sizes[48].invoke()
            capture('more',app.more.win);app.close_more()
            for scene in ('park','snow'):
                app.outing.go(scene,walk=False);app.render(time.monotonic());app.root.update()
                check(scene+'_rendered',app.scene_photo is not None)
            capture('outdoor',app.root)
            check('fetch_opens',app.fetch.open())
            app.fetch.throw(.65);check('fetch_throw_starts',app.action=='ball')
            for progress in (.2,.5,.7,.9):
                app.action_started=time.monotonic()-progress*ACTIONS['ball']['duration']
                app.render(time.monotonic())
            check('fetch_return_frames_render',True)
            app.cancel_action();app.outing.go(None)
            app.state.toilet_seconds=TOILET_URGENT_SECONDS
            check('toilet_starts',app.start_action('toilet'))
            app.action_started=time.monotonic()-3;app.render(time.monotonic())
            check('toilet_privacy_screen',bool(app.desktop.find_withtag('toilet_screen')))
            app.cancel_action();app.state.toilet_seconds=0
            app.state.outfit='red';app.state.scene='snow'
            check('portable_save_written',app.save() and app.data_path.is_file())
            saved=PetState.load(app.data_path)
            check('portable_save_read_back',saved.outfit=='red' and saved.scene=='snow')
        except Exception:
            results.append({'name':'exception','passed':False,'detail':traceback.format_exc()})
        finally:
            (output/'result.json').write_text(json.dumps({'initial':initial,'checks':results},ensure_ascii=False,indent=2),encoding='utf-8')
            app.close()
    app.root.after(1000,run)

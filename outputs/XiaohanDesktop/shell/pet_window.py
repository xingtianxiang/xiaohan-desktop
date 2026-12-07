"""The transparent pet window: input, hover tools, rendering and the tick that drives every feature."""
from collections import OrderedDict
import ctypes
import math
import os
from pathlib import Path
import time
import tkinter as tk
from tkinter import messagebox
from tkinter import font as tkfont

from PIL import Image, ImageTk, ImageOps

from shell.cursor_theme import CursorTheme
from core import director
from core.economy import SETTINGS, grant_starter
from core.graph import AGE_SCALE, GRAPHS, standing
from core.paths import APP_DIR
from core.rules import ACTIONS, MINI_GAMES
from core.scenes import SceneStack
from core.state import PetState, STAGES, OUTFITS, NEED_ACTIONS, NAP_AFTER_SECONDS
from features import art, cat_motion, companions
from features.blink import CAT_EYES, Blinker, find_eyes, lidded
from features.body_motion import STEPS_PER_PX, Body, stretch
from core.state import COMPANIONS
from features.care_motion import bowl_frame, snack_frame, sleep_frame
from features.dance.scene import DanceScene
from features.farewell import FarewellAnimation
from features.fetch.fetch_game import walk_position
from features.fetch.scene import FetchScene
from features.jobs import JobFeature
from features.minigames.scene import GameScene
from features.mouse_play import (ART, HEADS, PET_HOLD, PET_RELEASE, CIRCLE_MAX_PX, TURN_SECONDS, CircleGesture, StarTrail, Facing,
                                 HeadRig, PetDetector, Petting, body_middle, head_point, heart_positions, idle_tail, pose_frame)
from features.outdoor.outdoor import OutdoorRenderer
from features.outdoor.scene import Outing
from features.outdoor.trip_view import draw_scene_button, draw_scene_controls, draw_scene_notice
from features.tug.scene import TugScene
from features.typing.feature import TYPING_HOLD, TypingFeature
from features.typing.keyboard_activity import user_idle_seconds
from features.updates import UpdateFeature
from features.work_break import WorkBreak
from shell.card_ui import CardButton, face_photo, fade_in, fade_out, round_window
from shell.compositor import Compositor, canvas_image
from features.sound import Sounds
from shell.desktop_platform import IS_MAC, UI_FONT, TRANSPARENT, screen_bounds
from shell.more_panel import CareStatusStrip, MorePanel

BASE=APP_DIR
KEY=TRANSPARENT
PAPER='#fffaf2'
INK='#30504c'
TEAL='#368b7d'
TOOLBAR_WIDTH=284
TOOLBAR_HEIGHT=330
PRIMARY_TILES=((('feed','喂食'),('water','喝水'),('outdoor','出门'),('sleep','睡觉')),
               (('toilet','上厕所'),('pet','摸摸'),('toy','小游戏'),('jobs','打工')))
SECONDARY_TILES=(('wardrobe','换装'),('more','更多'))
# Hover-menu tiles, and the tint of the companion or outfit in use (as the panel's selected buttons).
TILE=(66,68)
CHOSEN='#dce9df'
RECALL_WIDTH=108
RECALL_HEIGHT=36
RESUME_WIDTH=112
# Seconds for one round of the paper delivery across the window.
PAPER_ROUND=12
# Posed and stretched frames kept for reuse: a wag or a breath repeats, so its frames come round again.
# Kept apart, so a breath over a moving pose cannot push the posed frames out.
POSE_CACHE=48
STRETCH_CACHE=32
# Pixels a press may travel before it counts as picking her up rather than a click.
CLICK_PX=8
SAVE_HINT=('小汉会继续陪你，但进度暂时存不下来。请退出后把整个“小汉”文件夹移到桌面或 D 盘等普通文件夹再打开，'
           '不要放在微信、QQ 的接收文件夹或 Program Files 里。')

class DesktopPet:
    def __init__(self,root,data_path,smoke=None,update_manifest=None):
        self.root,self.data_path,self.smoke=root,Path(data_path),smoke
        self.scenes=SceneStack()
        self.state=PetState.load(data_path)
        self.system_cursors = None
        self.cursors = CursorTheme(root, self.state.system_burger_cursor) if os.name == 'nt' else None
        root.burger_cursors = self.cursors
        self.images={p.stem:Image.open(p).convert('RGBA') for p in (BASE/'assets').glob('*.png')
                     if not p.stem.endswith('_gait')}
        for name in GRAPHS.required_assets(OUTFITS):
            if name not in self.images: raise RuntimeError('缺少素材：'+name)
        for name in ('dance_stage.webp','dance_stage.wav'):
            if not (BASE/'assets'/name).is_file(): raise RuntimeError('缺少素材：'+name)
        companions.load_art(BASE/'assets', self.images)
        self.handoff = None
        self.handoff_window = None
        self.handoff_photos = []
        # (pose, until): the story pose a cat keeps after a handoff (companions.settle_pose).
        self.settle = None
        self.fetch=FetchScene(self,BASE/'assets/fetch-anchors.json')
        self.outdoor_renderer=OutdoorRenderer(self.images); self.scene_photo=None
        self.fire_photo=None; self.more=None; self.last_panel_refresh=0.
        self.work_break=WorkBreak()
        self.sounds=Sounds(lambda:self.state.sound)
        self.tug_scene=TugScene(self)
        self.dance=DanceScene(self,BASE/'assets/dance_stage.webp',BASE/'assets/dance_stage.wav')
        self.games=GameScene(self)
        self.outing=Outing(self)
        self.napping=False; self.nap_energy=0.; self.rest_state='rest'
        self.space_down=False; self.space_reset=None
        self.tk_images={}; self.action=None; self.action_started=0.; self.paused=False; self.closing=False
        self.pause_started=0.; self.hidden=False
        self.notice='鼠标移到我身上试试'; self.notice_until=time.monotonic()+6
        self.notice_font=tkfont.Font(root=root,family=UI_FONT,size=9)  # sizes the status card to its text
        self.last_tick=time.monotonic(); self.last_save=self.last_tick
        self.save_error_shown=False
        self.typing=TypingFeature(self,BASE/'assets/typing-keyboards.json')
        self.jobs=JobFeature(self)
        self.drag=None; self.toolbar=None; self.status_strip=None; self.chooser=None; self.hide_job=None
        self.buttons={}; self.hit=None; self.tool_art={}
        self.scene_controls={};self.pressed_control=None;self.compositor=None
        root.title('小汉 · 桌面宠物'); root.overrideredirect(True); root.attributes('-topmost',True); root.configure(bg=KEY)
        if IS_MAC: root.wm_attributes('-transparent',True)
        position=self.state.window_position or (root.winfo_screenwidth()-330,root.winfo_screenheight()-380)
        placed=self.place_pet_window(*position)
        self.desktop=tk.Canvas(root,width=280,height=300,bg=KEY,highlightthickness=0); self.desktop.pack()
        # Windows shows the canvas through a layered window with per-pixel alpha; Mac's -transparent already blends.
        self.compositor=Compositor(root,self.desktop,KEY) if os.name=='nt' else None
        if os.name=='nt':
            # after() waits on the 15.6 ms system tick, so 33 ms frames alternate between 31 and 47 ms; a 1 ms
            # period keeps them even (work/desktop-qa/layered-alpha/conclusion.md). Released in finish_close.
            ctypes.windll.winmm.timeBeginPeriod(1)
        self.desktop.bind('<Enter>',lambda e:self.cancel_hide()); self.desktop.bind('<Leave>',lambda e:self.defer_hide())
        # Tk reports the cursor position on request; no system-wide mouse hook is installed.
        self.stroke=PetDetector(); self.facing=Facing(); self.petting=Petting(); self.circle=CircleGesture()
        self.trail = StarTrail()
        self.trail_layer = None
        self.pointer=root.winfo_pointerxy
        self.rigs={}; self.art_cache={}; self.poses=OrderedDict(); self.stretches=OrderedDict(); self.sprite_photo=None
        self.body=Body(); self.turn_landed=None; self.blinker=Blinker(); self.eyes={}
        self.desktop.bind('<Motion>',self.pointer_motion)
        self.desktop.bind('<ButtonPress-1>',self.press); self.desktop.bind('<B1-Motion>',self.move)
        self.desktop.bind('<ButtonRelease-1>',self.release); self.desktop.bind('<Button-3>',self.popup)
        self.desktop.bind('<KeyPress-space>',self.space_press)
        self.desktop.bind('<KeyRelease-space>',self.space_release)
        if IS_MAC:
            self.desktop.bind('<Button-2>',self.popup)
            self.desktop.bind('<Control-Button-1>',self.popup)
            root.bind('<Command-q>',lambda event:self.request_exit())
            root.createcommand('::tk::mac::Quit',self.request_exit)
        root.bind('<Escape>',self.escape)
        root.bind('<FocusOut>',lambda e:root.after_idle(self.cancel_unfocused_gesture))
        root.protocol('WM_DELETE_WINDOW',self.request_exit); root.after(80,self.tick)
        self.updates=UpdateFeature(self,update_manifest)
        if grant_starter(self.state):
            self.say(f'送你 {SETTINGS["starter"]["coins"]} 枚骨头币，打工和小游戏还能再赚',10)
            self.save()
        if self.compositor:
            # Map and layer the window off screen first, so the canvas Tk paints itself is never on the desktop.
            root.geometry('+-32000+-32000'); root.deiconify(); root.update_idletasks()
            self.show_frame()
            self.set_geometry(self.width,self.height,*placed)

    @property
    def outdoor(self): return self.scenes.base.kind=='outdoor'

    @property
    def fetch_mode(self): return self.scenes.find('fetch') is not None

    @property
    def tug(self): return self.tug_scene.round

    @property
    def game(self): return self.games.game

    @property
    def width(self): return self.handoff_window[2] if self.handoff_window else self.scenes.top.size[0]

    @property
    def height(self): return self.scenes.top.size[1]

    def art(self,name,size,flip=False):
        """A painting at this size, mirrored when she faces right; kept for reuse."""
        key=(name,size,flip)
        if key not in self.art_cache:
            im=ImageOps.fit(self.images[name],size,Image.Resampling.LANCZOS) if name.startswith('scene_') else self.images[name].resize(size,Image.Resampling.LANCZOS)
            self.art_cache[key]=ImageOps.mirror(im) if flip else im
        return self.art_cache[key]

    def photo(self,name,size,flip=False):
        """The painting as a Tk image, for menus and buttons outside the pet window."""
        key=(name,size,flip)
        if key not in self.tk_images:
            self.tk_images[key]=ImageTk.PhotoImage(self.art(name,size,flip),master=self.root)
        return self.tk_images[key]

    @staticmethod
    def cached(cache,limit,key,make):
        """A sprite frame from a cache of recent frames, made when missing."""
        if key in cache:
            cache.move_to_end(key)
        else:
            cache[key]=make()
            if len(cache)>limit:cache.popitem(last=False)
        return cache[key]

    def say(self,text,seconds=4): self.notice,self.notice_until=text,time.monotonic()+seconds

    def write_save(self):
        try: self.state.save(self.data_path)
        except OSError as exc: return str(exc)
        self.save_error_shown=False
        return ''

    def save(self):
        error=self.write_save()
        if not error: return True
        # Autosave runs every 30 seconds; a modal box each time would make the pet unusable.
        if self.save_error_shown: self.say('存档失败，进度暂时没有保存',6)
        else:
            self.save_error_shown=True
            messagebox.showerror('存档失败',error+'\n\n'+SAVE_HINT,parent=self.root)
        return False

    def press(self,e):
        if self.handoff:return
        for key,(left,top,right,bottom) in self.scene_controls.items():
            if left<=e.x<=right and top<=e.y<=bottom:
                self.pressed_control=key;self.drag=None;return
        if self.game is not None:
            self.desktop.focus_force()
            if not self.paused:
                self.game.press(e.x,e.y)
                self.games.cue()
            return
        if self.tug is not None or self.action=='dance':
            # Focus lets Esc reach the window; neither scene can be dragged.
            self.desktop.focus_force()
            return
        if self.fetch.press(e): return
        self.drag=(e.x_root,e.y_root,self.root.winfo_x(),self.root.winfo_y())

    def move(self,e):
        if self.tug is not None:
            return
        if self.drag:
            sx,sy,x,y=self.drag
            if abs(e.x_root-sx)+abs(e.y_root-sy)>=CLICK_PX:
                self.body.pick_up(time.monotonic())
                if self.cursors: self.cursors.role(self.desktop, 'SizeAll')
            self.state.window_position=self.place_pet_window(x+e.x_root-sx,y+e.y_root-sy)
            self.place_toolbar()

    def release(self,e):
        if self.cursors: self.cursors.role(self.desktop, None)
        if self.pressed_control is not None:
            key=self.pressed_control;self.pressed_control=None
            box=self.scene_controls.get(key)
            if box and box[0]<=e.x<=box[2] and box[1]<=e.y<=box[3]:self.control(key)
            return
        if self.game is not None:
            self.game.release()
            return
        if self.tug is not None:
            return
        if self.fetch.release(e): return
        if self.drag:
            self.settle=None
            if abs(e.x_root-self.drag[0])+abs(e.y_root-self.drag[1])<CLICK_PX:
                # A click gets a little hop and a blink from her as well as the menu.
                self.body.hop(time.monotonic())
                self.blinker.trigger(time.monotonic())
                self.show_toolbar()
            else:
                self.body.put_down(time.monotonic())
                self.save()
        self.drag=None

    def floating(self,width,height):
        win=tk.Toplevel(self.root); win.overrideredirect(True); win.attributes('-topmost',True)
        win.configure(bg=PAPER); win.geometry(f'{width}x{height}')
        win.bind('<Enter>',lambda e:self.cancel_hide()); win.bind('<Leave>',lambda e:self.defer_hide())
        return win

    def show_toolbar(self):
        self.cancel_hide()
        if (self.handoff or self.hidden or self.paused or self.more or self.outdoor or self.outing.picker or self.tug is not None
                or self.action=='dance' or self.game is not None): return
        if self.toolbar and self.toolbar.winfo_exists(): return
        self.toolbar=self.floating(TOOLBAR_WIDTH,TOOLBAR_HEIGHT); self.buttons={}
        self.add_partner_row()
        # Everyday care and the economy get the big tiles; the rest sit in a row of small chips below.
        for keys in PRIMARY_TILES:
            line=tk.Frame(self.toolbar,bg=PAPER); line.pack(fill='x',padx=5,pady=(3,0))
            for column,(key,title) in enumerate(keys):
                # A card tile: the painted icon over its name, lifting under the pointer like the game cards.
                tile=tk.Canvas(line,width=TILE[0],height=TILE[1],bg=PAPER,highlightthickness=0,cursor='hand2')
                tile.grid(row=0,column=column,pady=1); line.columnconfigure(column,weight=1,uniform='tile')
                tile.create_image(0,0,anchor='nw',image=face_photo(*TILE),tags='face')
                self.tool_icon(tile,key); tile.create_text(TILE[0]/2,55,text=title,fill=INK,font=(UI_FONT,9))
                for sequence,state in (('<Enter>','hover'),('<Leave>','normal'),('<ButtonPress-1>','pressed')):
                    tile.bind(sequence,lambda e,t=tile,s=state:t.itemconfigure('face',image=face_photo(*TILE,s)),add='+')
                self.bind_tool(tile,key)
        chips=tk.Frame(self.toolbar,bg=PAPER); chips.pack(fill='x',padx=7,pady=(5,5))
        for column,(key,title) in enumerate(SECONDARY_TILES):
            chip=CardButton(chips,title,padx=4,pady=4)
            chip.grid(row=0,column=column,sticky='ew',padx=(0,3) if column<len(SECONDARY_TILES)-1 else 0)
            chips.columnconfigure(column,weight=1,uniform='chip')
            self.bind_tool(chip,key)
        self.status_strip=CareStatusStrip(self.toolbar,lambda:self.popup(page='care'))
        self.status_strip.pack(padx=6,pady=(0,7))
        self.status_strip.bind('<Enter>',lambda event:self.cancel_hide(),add='+')
        self.status_strip.bind('<Leave>',lambda event:self.defer_hide(),add='+')
        self.status_strip.refresh(self.state)
        self.toolbar.update_idletasks()
        self.toolbar.geometry(f'{max(TOOLBAR_WIDTH,self.toolbar.winfo_reqwidth())}x{self.toolbar.winfo_reqheight()}')
        self.place_toolbar()
        round_window(self.toolbar)
        fade_in(self.toolbar)

    def bind_tool(self,widget,key):
        # Added to the widget's own hover and press looks; the action fires on the press, as before.
        widget.bind('<Enter>',lambda e:self.cancel_hide(),add='+')
        widget.bind('<Leave>',lambda e:self.defer_hide(),add='+')
        widget.bind('<Button-1>',lambda e:self.toolbar_action(key,e),add='+'); self.buttons[key]=widget

    def tool_icon(self,c,key):
        """The painted hover-menu icon from assets/ui/tools when there is one, else the drawn one."""
        if key not in self.tool_art:
            made=art.picture('ui/tools/'+key,(44,40),'center')
            self.tool_art[key]=None if made is None else ImageTk.PhotoImage(made,master=self.root)
        if self.tool_art[key] is None: self.draw_icon(c,key)
        else: c.create_image(TILE[0]/2,26,image=self.tool_art[key])

    def draw_icon(self,c,key):
        if key=='feed':
            for x,y in [(23,22),(31,19),(39,22)]: c.create_oval(x-4,y-4,x+4,y+4,fill='#d7a064',outline='')
            c.create_polygon(13,25,51,25,46,40,18,40,fill='#85beb4',outline=TEAL,width=2); c.create_line(12,25,52,25,fill=TEAL,width=3)
        elif key=='water':
            c.create_polygon(32,9,18,29,19,37,25,42,39,42,45,37,46,29,fill='#86bed5',outline='#4f8da9',width=2,smooth=True)
            c.create_line(25,29,24,33,28,37,fill='white',width=2,smooth=True)
        elif key=='pet': c.create_polygon(32,40,14,25,15,16,23,12,32,20,41,12,49,16,50,25,fill='#e8a3a1',outline='#c77f7c',width=2,smooth=True)
        elif key=='toy':
            c.create_line(21,32,32,26,44,19,fill='#b6544b',width=7,smooth=True,capstyle='round')
            c.create_line(24,30,38,22,fill='#efb093',width=2,capstyle='round')
            c.create_oval(12,27,25,40,fill=PAPER,outline='#b6544b',width=4)
            c.create_oval(40,12,53,25,fill=PAPER,outline='#b6544b',width=4)
        elif key=='outdoor':
            c.create_rectangle(29,29,35,43,fill='#bc9467',outline='')
            c.create_polygon(32,8,15,29,24,29,18,36,46,36,40,29,49,29,fill='#89b78b',outline='#638e68',width=2)
        elif key=='wardrobe': c.create_polygon(23,13,16,17,10,27,19,31,22,25,22,42,43,42,43,25,46,31,55,27,49,17,41,13,36,19,28,19,fill='#e9c976',outline='#b49d56',width=2)
        elif key=='sleep':
            c.create_oval(18,10,46,40,fill='#e8ca79',outline=''); c.create_oval(29,6,51,30,fill=PAPER,outline='')
        elif key=='toilet':
            c.create_polygon(17,15,45,15,52,39,12,39,fill='#dcebe2',outline=TEAL,width=2)
            c.create_line(21,20,41,20,46,34,18,34,21,20,fill='#8ebba8',width=2)
            c.create_oval(27,26,37,33,fill=TEAL,outline='')
            for px,py in ((24,23),(30,21),(36,21),(41,24)):c.create_oval(px-2,py-2,px+2,py+2,fill=TEAL,outline='')
        elif key=='jobs':
            c.create_rectangle(25,12,39,18,outline='#8a6440',width=3)
            c.create_rectangle(13,17,51,41,fill='#c69a64',outline='#8a6440',width=2)
            c.create_line(13,27,51,27,fill='#8a6440',width=2); c.create_rectangle(29,24,35,30,fill='#f0d39a',outline='')
        elif key=='shop':
            c.create_rectangle(15,24,49,42,fill=PAPER,outline=TEAL,width=2); c.create_rectangle(27,30,37,42,fill='#e8c976',outline='')
            for index,colour in enumerate(('#e8a3a1',PAPER,'#e8a3a1',PAPER,'#e8a3a1')):
                c.create_polygon(11+index*8.4,24,11+(index+1)*8.4,24,11+(index+1)*8.4,15,11+index*8.4,15,fill=colour,outline='#c77f7c')
        elif key=='client':
            c.create_rectangle(12,14,51,39,fill='#c5dfdb',outline=TEAL,width=2)
            c.create_line(32,39,32,45,23,45,41,45,fill=TEAL,width=2)
            c.create_line(24,26,39,26,fill=TEAL,width=2,arrow='last')
        elif key=='bag':
            c.create_rectangle(18,16,46,44,fill='#86bed5',outline='#4f8da9',width=2)
            c.create_arc(18,8,46,26,start=0,extent=180,style='arc',outline='#4f8da9',width=3)
            c.create_rectangle(22,26,42,36,fill='#b7d8e5',outline='#4f8da9'); c.create_line(32,26,32,30,fill='#4f8da9',width=2)
        else:
            for x in (19,32,45): c.create_oval(x-3,24,x+3,30,fill=TEAL,outline='')

    def place_toolbar(self):
        if self.more: self.more.place()
        if self.outing.picker:self.outing.picker.place()
        if not self.toolbar: return
        x,y=self.root.winfo_x(),self.root.winfo_y()
        left,top,right,bottom=screen_bounds(self.root,x+self.width/2,y+self.height/2)
        width=max(TOOLBAR_WIDTH,self.toolbar.winfo_reqwidth())
        height=self.toolbar.winfo_reqheight()
        tx=x-width-4 if x-left>=width+4 else x+self.width+4; ty=y+60
        tx=max(left,min(right-width,tx)); ty=max(top,min(bottom-height,ty))
        self.toolbar.geometry(f'+{tx}+{ty}')
        if self.chooser:
            cy=ty+height+4
            if cy+160>bottom: cy=ty-164
            cx=max(left,min(right-276,tx))
            self.chooser.geometry(f'+{cx}+{max(top,cy)}')

    def cancel_hide(self):
        if self.hide_job: self.root.after_cancel(self.hide_job); self.hide_job=None

    def defer_hide(self): self.cancel_hide(); self.hide_job=self.root.after(450,self.maybe_hide)

    def maybe_hide(self):
        self.hide_job=None; px,py=self.root.winfo_pointerxy()
        if self.more or self.outing.picker: return
        for win in (self.toolbar,self.chooser):
            if win and win.winfo_exists():
                x,y=win.winfo_rootx(),win.winfo_rooty()
                if x<=px<x+win.winfo_width() and y<=py<y+win.winfo_height(): return
        rx,ry=px-self.root.winfo_rootx(),py-self.root.winfo_rooty()
        if self.outdoor and 0<=rx<self.width and 0<=ry<290:return
        if self.pet_at(rx,ry):return
        self.hide_tools()

    def pet_at(self,rx,ry):
        """Whether a point in the pet window lands on her fur rather than a transparent margin."""
        if not self.hit:return False
        left,top,size,name,flip=self.hit
        if not (left<=rx<left+size and top<=ry<top+size):return False
        im=self.images[name]; ix=min(im.width-1,int((rx-left)*im.width/size)); iy=min(im.height-1,int((ry-top)*im.height/size))
        if flip:ix=im.width-1-ix
        return im.getpixel((ix,iy))[3]>40

    def pet_zone(self,rx,ry):
        """None off her fur, 'head' on her head, otherwise 'body'."""
        if not self.pet_at(rx,ry):return None
        left,top,size,_,flip=self.hit
        if self.state.companion != 'burger':
            base = companions.sprite(self.state,self.state.companion,'stand',0)
            hx,hy = cat_motion.RIGS[base.removesuffix('_stand')].head
            hx = ART-hx if flip else hx
            return 'head' if math.hypot((rx-left)*ART/size-hx,(ry-top)*ART/size-hy) <= 42 else 'body'
        hx,hy=head_point(self.state.stage,(left,top,size/ART),not flip)
        return 'head' if math.hypot(rx-hx,ry-hy)<=HEADS[self.state.stage]['radius']*size/ART*1.1 else 'body'

    def pointer_motion(self,e):
        if self.cursors and not self.drag:
            over_button = any(x1 <= e.x <= x2 and y1 <= e.y <= y2 for x1,y1,x2,y2 in self.scene_controls.values())
            self.cursors.role(self.desktop, 'Hand' if over_button else None)
        if self.outdoor or self.hidden or self.paused or self.action or self.fetch_mode or self.tug is not None:
            self.stroke.reset();return
        if self.stroke.feed(e.x,e.y,time.monotonic(),self.pet_zone(e.x,e.y)):self.stroke_pet()

    def stroke_pet(self):
        now=time.monotonic()
        # She leans into every rub; the 摸摸 reward and its message only come when it is off cooldown,
        # and while it cools down she just enjoys it instead of nagging.
        self.petting.hold(now,now+PET_HOLD)
        if self.state.check('pet',time.time()):return False
        if not self.start_action('pet'):return False
        self.say('好舒服～再摸摸',3)
        return True

    def facing_applies(self,typing):
        return not typing and self.action in (None,'pet') and not self.paused and not self.fetch_mode and not self.outdoor

    def clear_trail(self):
        self.circle.reset()
        self.trail.reset()
        if self.trail_layer:
            self.trail_layer.hide()

    def follow_pointer(self,now):
        if self.handoff or self.hidden or self.paused:
            self.clear_trail()
            return
        if self.outdoor or self.fetch_mode or self.tug is not None or self.game or self.action not in (None,'pet'):
            self.facing.rest()
            self.petting.stop()
            self.clear_trail()
            return
        if self.action=='pet':
            self.petting.hold(now,self.action_started+ACTIONS['pet']['duration']-PET_RELEASE)
        rx,ry=self.root.winfo_rootx(),self.root.winfo_rooty()
        canvas=(rx+self.width/2-120,ry+275-240,240/ART)
        pointer=self.pointer()
        self.facing.update(now,pointer,self.state.stage,canvas,petting=self.petting.amount(now),follow=self.state.mouse_follow)
        if self.drag or self.toolbar or self.chooser or self.more or self.action or self.petting.active(now):
            self.clear_trail()
            return
        middle = body_middle(self.state.stage,canvas,self.facing.left)
        if self.trail.flash_at is not None:
            if now-self.trail.flash_at >= self.trail.FLASH:
                self.clear_trail()
                if self.state.can_dance:
                    self.start_action('dance')
                return
        else:
            near = math.dist(pointer,middle) <= CIRCLE_MAX_PX
            if not near or now-self.trail.moved >= self.trail.FADE and self.trail.points:
                self.circle.reset()
            self.trail.follow(pointer if near else None, now)
            if near and self.circle.feed(pointer,middle,now,self.pet_at(pointer[0]-rx,pointer[1]-ry)):
                self.trail.flash_at = now
        if os.name=='nt':
            if now-self.trail.moved < self.trail.FADE or self.trail.flash_at is not None:
                if self.trail_layer is None:
                    from shell.pointer_layer import PointerLayer
                    self.trail_layer = PointerLayer(self.root)
                self.trail_layer.show(middle)
                self.trail.draw(self.trail_layer.canvas,self.trail_layer.origin,now,self.circling())
            elif self.trail_layer:
                self.trail_layer.hide()

    def circling(self):
        return abs(sum(step for _,step in self.circle.steps)) >= math.pi/4

    def posed_art(self,name,flip,size,x_scale,y_scale,tail,idle):
        """Her painting with head, ears and tail bent and squashed for a hop; idle paintings bend, others only squash."""
        head=tuple(round(v*4)/4 for v in self.facing.head) if idle else (0.,0.)
        ears=round(self.facing.ears*50)/50 if idle else 0.
        # Half-pixel tail steps: a wag then repeats the same few frames and they come from the cache.
        tail=round(tail*2)/2 if idle else 0.
        dims=(round(size*x_scale),round(size*y_scale))
        if head==(0.,0.) and not ears and not tail:return self.art(name,dims,flip)
        def bend():
            if name not in self.rigs:self.rigs[name]=HeadRig(self.images[name],self.state.stage)
            return pose_frame(self.rigs[name],flip=flip,head=head,ears=ears,tail=tail).resize(dims,Image.Resampling.LANCZOS)
        return self.cached(self.poses,POSE_CACHE,(name,flip,dims,head,ears,tail),bend)

    def cat_art(self,name,family,flip,dims,strength,swing):
        """A cat's standing painting leaning into a hand by strength (0 to 1), ears folded, tail at swing radians."""
        step=round(strength*8)
        swing=round(swing/.03)*.03
        if not step and not swing:return self.art(name,dims,flip)
        def bend():
            frame=cat_motion.petted_frame(self.images[name],cat_motion.RIGS[family],cat_motion.STAND_PARTS[family],step/8,swing)
            frame=frame.resize(dims,Image.Resampling.LANCZOS)
            return ImageOps.mirror(frame) if flip else frame
        return self.cached(self.poses,POSE_CACHE,('cat',name,flip,dims,step,swing),bend)

    def blinking(self,name,now):
        """The painting with lids for this moment of a blink, or the painting itself when the eyes are open."""
        level=0 if self.paused else self.blinker.level(now)
        if not level:return name
        if name not in self.eyes:
            stage=self.state.stage
            self.eyes[name]=(CAT_EYES.get(name) or
                             (find_eyes(self.images[name],HEADS[stage]) if name==standing(self.state.outfit,stage) else None))
        if not self.eyes[name]:return name
        variant=f'{name}_blink{level}'
        if variant not in self.images:self.images[variant]=lidded(self.images[name],self.eyes[name],level)
        return variant

    def stretched(self,image,x_scale,y_scale,keep=True):
        """The finished sprite with the body tween applied (see features/body_motion.py)."""
        if not keep:return stretch(image,x_scale,y_scale)[0]
        key=(id(image),round((x_scale-1)*image.width*STEPS_PER_PX),round((y_scale-1)*image.height*STEPS_PER_PX))
        # The entry keeps the source image, so its id cannot pass to another image while it is cached.
        return self.cached(self.stretches,STRETCH_CACHE,key,lambda:(image,stretch(image,x_scale,y_scale)[0]))[1]

    def breathing(self,now):
        """How she breathes right now: slow and deep asleep, still while paused or tucked away."""
        if self.paused or self.hidden:return None
        if self.action=='sleep' or self.napping and self.action is None:return 'asleep'
        return 'awake'

    def land_turn(self,now):
        """A turn is a little hop; once it lands the partner settles with a small rebound."""
        started=self.facing.turn_started
        if started!=self.turn_landed and now-started>=TURN_SECONDS:
            self.turn_landed=started
            if now-started<TURN_SECONDS+.2:self.body.land(now,.035)

    def hide_tools(self):
        self.outing.close_picker()
        self.cancel_hide()
        for win in (self.chooser,self.toolbar):
            if win: fade_out(win)
        self.chooser=self.toolbar=self.status_strip=None; self.buttons={}

    def toolbar_action(self,key,event=None):
        if key=='wardrobe': self.open_wardrobe()
        elif key=='outdoor': self.outing.pick()
        elif key=='more': self.popup(event)
        elif key=='toy': self.popup(event,page='games')
        elif key=='feed': self.start_action('feed')
        elif key=='jobs': self.popup(event,page='jobs')
        else: self.start_action(key)

    def add_partner_row(self):
        row=tk.Frame(self.toolbar,bg=PAPER)
        row.pack(fill='x',padx=5,pady=(3,1))
        for who, title in COMPANIONS.items():
            active = who == self.state.companion
            name = companions.sprite(self.state, who, 'sit', 0)
            tile = CardButton(row, ('✓ ' if active else '')+title, lambda key=who: self.switch_partner(key),
                              image=self.photo(name,(44,44)), compound='top', bg=CHOSEN if active else None,
                              fg=TEAL if active else INK, padx=3, pady=4)
            tile.pack(side='left', expand=True, fill='both', padx=1, pady=3)
            tile.bind('<Enter>', lambda e: self.cancel_hide(), add='+')
            tile.bind('<Leave>', lambda e: self.defer_hide(), add='+')
            self.buttons[who] = tile

    def switch_partner(self, who):
        if who == self.state.companion or self.handoff:
            self.hide_tools()
            return
        if self.action or self.outdoor or self.paused or self.jobs.run or self.game or self.tug or self.fetch_mode:
            self.say('等这次互动结束再换伙伴吧')
            return
        self.hide_tools()
        self.drag=None
        self.settle=None
        self.start_handoff_window()
        self.handoff = (who, time.monotonic())
        self.hit = None
        self.stroke.reset()
        self.petting.stop()
        self.clear_trail()
        self.render(time.monotonic())

    def start_handoff_window(self):
        x,y=self.root.winfo_rootx(),self.root.winfo_rooty()
        foot=x+self.width//2
        bounds=screen_bounds(self.root,foot,y+150)
        if os.name=='nt':
            from ctypes import byref, sizeof, wintypes
            from shell.desktop_platform import _user32, _MonitorInfo, MONITOR_DEFAULTTONEAREST
            monitor=_user32.MonitorFromPoint(wintypes.POINT(foot,y+150),MONITOR_DEFAULTTONEAREST)
            info=_MonitorInfo(cbSize=sizeof(_MonitorInfo))
            if _user32.GetMonitorInfoW(monitor,byref(info)):
                r=info.rcWork;bounds=(r.left,r.top,r.right,r.bottom)
        left,top,right,bottom=bounds
        width=min(companions.STAGE_WIDTH,right-left)
        origin=max(left,min(foot-width//2,right-width))
        stage_y=max(top,min(y,bottom-self.height))
        self.handoff_window=(x,y,width)
        self.handoff_foot=foot-origin
        self.handoff_floor_shift=max(-30,min(18,y-stage_y))
        self.handoff_ball=self.handoff_ball_hit=None
        self.desktop.configure(width=width)
        self.set_geometry(width,self.height,origin,stage_y)

    def end_handoff(self):
        self.handoff=None
        self.handoff_photos.clear()
        if self.handoff_window:
            x,y,_=self.handoff_window
            self.handoff_window=None
            self.resize_window((x,y))

    def open_wardrobe(self):
        if self.state.companion != 'burger':
            self.hide_tools()
            self.say(COMPANIONS[self.state.companion]+'现在穿的是自己的装扮')
            return
        opening=self.chooser is None
        if self.chooser: self.chooser.destroy()
        self.chooser=self.floating(290,170)
        for i,(key,title) in enumerate(OUTFITS.items()):
            worn=key==self.state.outfit
            tile=tk.Canvas(self.chooser,width=92,height=162,bg=PAPER,highlightthickness=0,cursor='hand2')
            tile.grid(row=0,column=i,padx=(5 if i==0 else 1,1),pady=4)
            tile.create_image(0,0,anchor='nw',image=face_photo(92,162,fill=CHOSEN if worn else None),tags='face')
            tile.create_image(46,104,image=self.photo(standing(key,self.state.stage),(90,100)),anchor='s')
            tile.create_text(46,122,text=title,fill=INK,font=(UI_FONT,9))
            tile.create_text(46,143,text='✓ 已穿上' if worn else '穿这套',fill=TEAL,font=(UI_FONT,9))
            for sequence,state in (('<Enter>','hover'),('<Leave>','normal'),('<ButtonPress-1>','pressed')):
                tile.bind(sequence,lambda e,t=tile,s=state,w=worn:t.itemconfigure('face',image=face_photo(92,162,s,CHOSEN if w else None)))
            tile.bind('<Button-1>',lambda e,k=key:self.change_outfit(k),add='+')
            tile.bind('<Enter>',lambda e:self.cancel_hide(),add='+'); tile.bind('<Leave>',lambda e:self.defer_hide(),add='+')
        self.place_toolbar()
        round_window(self.chooser)
        if opening:fade_in(self.chooser)

    def change_outfit(self,key):
        self.state.outfit=key; self.save(); self.say('换上'+OUTFITS[key]+'啦')
        if self.chooser: self.open_wardrobe()

    def control(self,key):
        """A button drawn inside the pet window was clicked."""
        if key=='resume':self.toggle_pause()
        elif key=='recall':self.show_pet()
        elif key=='home':self.outing.go(None)
        elif key=='scene':self.outing.pick()
        elif key=='more':self.popup()
        elif key=='care':self.popup(page='care')
        elif key=='leave_fetch':self.fetch.close()
        elif key=='retry_fetch':self.fetch.new_round()
        elif key=='leave_tug':self.tug_scene.close()
        elif key=='retry_tug':self.tug_scene.retry()
        elif key=='stop_dance':self.cancel_action()
        elif key=='leave_game':self.games.close()
        elif key=='start_game':self.game.start()
        elif key=='serve_meal':self.games.serve()
        elif key=='stop_job':self.jobs.stop()
        elif key=='retry_game':self.games.retry()
        elif key=='sniff_cup':self.games.sniff()
        elif key in NEED_ACTIONS.values():self.start_action(key)
        elif key=='walk':
            if self.action=='walk':self.cancel_action()
            else:self.start_action('walk')
        elif key=='ball':
            self.fetch.open()

    def place_pet_window(self,x,y):
        left,top,right,bottom=screen_bounds(self.root,x+self.width/2,y+self.height/2)
        x=max(left,min(right-self.width,x))
        y=max(top,min(bottom-self.height,y))
        self.set_geometry(self.width,self.height,x,y)
        return x,y

    def set_geometry(self,width,height,x,y):
        self.root.geometry(f'{width}x{height}+{x}+{y}')
        if self.compositor:self.compositor.place(width,height,x,y)

    def resize_window(self,position=None):
        if position is None:
            position=self.state.window_position or (self.root.winfo_x(),self.root.winfo_y())
        self.place_pet_window(*position)
        self.desktop.configure(width=self.width,height=self.height)

    def hide_pet(self):
        if self.hidden:return
        self.end_handoff()
        self.root.update_idletasks()
        self.dance.end()
        if self.game is not None:self.games.close()
        x,y=self.root.winfo_x(),self.root.winfo_y()
        if self.state.window_position is None:
            self.state.window_position=(x,y)
        self.stop_gesture()
        self.close_more()
        self.hide_tools()
        self.drag=self.pressed_control=None
        self.hidden=True
        self.typing.flame.update(time.monotonic(),False,False)
        left,top,right,bottom=screen_bounds(self.root,x+self.width/2,y+self.height/2)
        edge_x=left+6 if x+self.width/2<(left+right)/2 else right-RECALL_WIDTH-6
        edge_y=max(top,min(bottom-RECALL_HEIGHT,y+(self.height-RECALL_HEIGHT)//2))
        self.desktop.configure(width=RECALL_WIDTH,height=RECALL_HEIGHT)
        self.set_geometry(RECALL_WIDTH,RECALL_HEIGHT,edge_x,edge_y)
        self.render(time.monotonic())
        self.save()

    def show_pet(self):
        if not self.hidden:return
        self.hidden=False
        self.resize_window()
        self.render(time.monotonic())

    def draw_recall(self):
        """While she is tucked away the window is only this button at the screen edge."""
        c=self.desktop;c.delete('all')
        c.create_rectangle(0,0,RECALL_WIDTH-1,RECALL_HEIGHT-1,fill='#e3eee3',outline=TEAL,tags='recall_button')
        c.create_text(RECALL_WIDTH/2,RECALL_HEIGHT/2,text='叫回小汉',fill=INK,font=(UI_FONT,10,'bold'),tags='recall_button')
        self.scene_controls={'recall':(0,0,RECALL_WIDTH-1,RECALL_HEIGHT-1)}

    def draw_resume(self):
        """继续陪伴 over whatever scene is paused, ahead of that scene's own buttons."""
        box=(self.width//2-RESUME_WIDTH//2,self.height-36,self.width//2+RESUME_WIDTH//2,self.height-6)
        draw_scene_button(self.desktop,box,'▶  继续陪伴','resume_button')
        self.scene_controls={'resume':box,**self.scene_controls}

    def show_frame(self):
        if self.compositor:self.compositor.present()

    def popup(self,event=None,*,page='home'):
        self.stop_gesture()
        if self.more:
            if self.more.page==page:self.close_more()
            else:self.more.show(page)
            return
        self.hide_tools();self.more=MorePanel(self)
        if page!='home':self.more.show(page)

    def close_more(self):
        if self.more:
            fade_out(self.more.win);self.more=None

    def set_option(self,key,value):
        if key == 'system_burger_cursor' and self.cursors:
            if self.system_cursors:
                try:
                    if value:
                        self.system_cursors.enable(self.state.cursor_size)
                    else:
                        self.system_cursors.close()
                except OSError as exc:
                    messagebox.showerror('汉堡指针', f'Windows 无法切换指针。\n{exc}', parent=self.root)
                    return
            self.cursors.set_enabled(value)
        if key == 'cursor_size' and self.system_cursors and self.state.system_burger_cursor:
            try:
                self.system_cursors.enable(value)
            except OSError as exc:
                messagebox.showerror('汉堡指针', f'Windows 无法调整大小。\n{exc}', parent=self.root)
                return
        setattr(self.state,key,value)
        if key in ('key_bubbles','keyboard_enabled'):self.typing.sync()
        if key=='break_reminders': self.work_break=WorkBreak()
        if key=='update_checks' and value: self.updates.request()
        self.save()
        self.say(f'指针大小：{value} px' if key == 'cursor_size' else ('已开启' if value else '已关闭'))

    def select_stage(self,stage):
        if self.action:
            self.say('等这次互动结束，再换个模样吧');return False
        error=self.state.select_stage(stage)
        if error:self.say(error);return False
        self.fetch.cancel_charge()
        self.save();self.say('现在是'+STAGES[stage][2]+COMPANIONS[self.state.companion]+'啦')
        self.render(time.monotonic())
        if self.more:self.more.refresh()
        return True

    def snooze_break(self):
        self.work_break.snooze(); self.say('好，5 分钟后再叫你')

    def stop_gesture(self):
        if self.tug is not None:
            self.tug.pause()
            if self.space_reset is not None:
                self.root.after_cancel(self.space_reset)
            self.clear_space()
        if self.game is not None:
            self.clear_space()
        self.fetch.cancel_charge()

    def cancel_unfocused_gesture(self):
        if self.closing: return
        focused=self.root.focus_displayof()
        if focused is None or focused.winfo_toplevel()!=self.root: self.stop_gesture()

    def escape(self,event=None):
        if self.hidden or self.closing:return 'break'
        if self.more:self.close_more()
        elif self.outing.picker:self.outing.close_picker()
        elif self.tug is not None:self.tug_scene.close()
        elif self.game is not None:self.games.close()
        elif self.action=='dance':self.cancel_action()
        elif self.toolbar:self.hide_tools()
        elif self.fetch.escape():pass
        elif self.outdoor: self.outing.go(None)
        return 'break'

    def space_press(self,event=None):
        """Space is the button in tug of war and the mini games; one press per stroke."""
        if self.tug is None and self.game is None:
            return
        if self.space_reset is not None:
            # Some platforms emit an immediate release/press pair for repeat.
            self.root.after_cancel(self.space_reset)
            self.space_reset=None
            return 'break'
        if not self.paused and not self.space_down:
            self.space_down=True
            if self.game is not None:self.games.space()
            else:self.tug_scene.space()
        return 'break'

    def space_release(self,event=None):
        if self.tug is None and self.game is None:
            return
        if self.space_down and self.space_reset is None:
            self.space_reset=self.root.after_idle(self.clear_space)
        return 'break'

    def clear_space(self):
        self.space_down=False
        self.space_reset=None
        if self.game is not None:self.games.space_released()
        elif self.tug is not None:self.tug_scene.space_released()

    def toggle_pause(self):
        now=time.monotonic()
        if self.paused:
            if self.handoff:
                who, since = self.handoff
                self.handoff = (who, since+now-self.pause_started)
            if self.action:
                self.action_started+=now-self.pause_started
            self.paused=False
            self.say('继续陪你啦',2)
        else:
            self.dance.end()
            self.stop_gesture()
            self.hide_tools()
            self.paused=True
            self.pause_started=now
            self.work_break.update(now,None,False)
        self.last_tick=now
        if not self.hidden:
            self.render(now)
        if self.more:
            self.more.refresh()

    def start_action(self,key):
        if self.handoff:
            self.say('伙伴正在交接')
            return False
        if key=='ball': return self.fetch.open()
        if key in MINI_GAMES: return self.games.open(key)
        if self.paused: self.say('已暂停，请先继续陪伴'); return False
        if key in ('toy','walk','dance') and self.jobs.block(): self.say(self.jobs.block()); return False
        care_while_walking=self.outdoor and self.action=='walk' and key in NEED_ACTIONS.values()
        if self.action and not care_while_walking:
            self.say('等这次互动结束再来吧'); return False
        error=self.state.check(key,time.time())
        if error: self.say(error); return False
        self.fetch.cancel_charge()
        now=time.monotonic()
        if key=='toy':
            self.tug_scene.open(now)
            return True
        if care_while_walking:self.outing.walk_resume=now-self.action_started
        self.action,self.action_started=key,now
        if key in ('feed','water','snack'):
            self.body.hop(now)
            self.blinker.trigger(now)
        if key=='dance':self.dance.start()
        if self.outdoor and key in NEED_ACTIONS.values():self.close_more()
        self.say(ACTIONS[key]['label']+'中…',ACTIONS[key]['duration']+1)
        return True

    def cancel_action(self):
        if self.tug is not None:
            self.tug_scene.close()
            return
        if self.game is not None:
            self.games.close()
            return
        self.fetch.cancel_charge()
        if self.action=='dance':self.dance.stop()
        self.action=None
        self.outing.resume_walk(self.pause_started if self.paused else time.monotonic())
        self.say('好啦，继续陪着你')

    def open_stage(self,kind,size):
        """The window grows into a scene of this size, bottom-centred where she stood."""
        x,y=self.root.winfo_x(),self.root.winfo_y()
        width,height=self.width,self.height
        self.scenes.push(kind,size,back=(x,y))
        self.resize_window((x+(width-self.width)//2,y+height-self.height))

    def close_stage(self,kind):
        self.resize_window(self.scenes.pop(kind).back)

    def pose(self,now,desktop_idle_seconds=0.):
        needs=self.state.low_needs()
        return director.pose(director.Moment(
            outfit=self.state.outfit,stage=self.state.stage,now=now,
            paused=self.paused,pause_started=self.pause_started,
            action=self.action,action_started=self.action_started,
            outdoor=self.outdoor,walk_clock=self.outing.walk_clock,
            fetch_pose=lambda at:self.fetch.current(at)[0].pose,
            petting=self.petting.active(now),napping=self.napping,
            desktop_idle_seconds=desktop_idle_seconds if self.state.companion == 'burger' else 0.,
            low_need=needs[0] if needs else None,waiting_for_ball=self.fetch_mode,
            job=self.jobs.graph if not self.napping else None,
            typing=(not self.paused and self.state.keyboard_enabled and not self.typing.keyboard.error
                    and now-self.typing.keyboard.last_activity<TYPING_HOLD)))

    def render(self,now,desktop_idle_seconds=0.):
        if self.hidden:
            self.draw_recall()
        else:
            self.draw_scene(now,desktop_idle_seconds)
            if self.paused:self.draw_resume()
        self.show_frame()

    def draw_scene(self,now,desktop_idle_seconds=0.):
        if self.paused:
            now=self.pause_started
        c=self.desktop; c.delete('all')
        self.scene_controls={}
        if self.handoff:
            target, since = self.handoff
            if self.action or self.outdoor or self.tug or self.game or self.fetch_mode:
                self.end_handoff()
            elif now-since < companions.DURATION:
                companions.draw_handoff(self, target, now-since)
                return
            else:
                final_pose = companions.HANDOFFS[self.state.companion,target][1][-1]
                self.facing.rest()
                self.facing.left = not final_pose[3]
                pose = companions.settle_pose(target, final_pose[2])
                self.settle = (pose, now+companions.SETTLE_SECONDS) if pose else None
                self.state.change_companion(target)
                self.end_handoff()
                self.save()
                self.say(COMPANIONS[target]+'来陪你啦', 2)
        if self.tug is not None:
            self.tug_scene.render()
            return
        if self.game is not None:
            self.games.render()
            return
        if self.action=='dance':
            self.dance.render(now-self.action_started)
            return
        name,typing=self.pose(now,desktop_idle_seconds)
        x,y=self.width/2,275; elapsed=now-self.action_started; flip=False
        walk_clock=self.outing.walk_clock
        if self.outdoor and (self.action=='walk' or walk_clock>0 or self.fetch_mode and self.action is None and not self.paused):
            x,y,flip=walk_position(walk_clock)
        elif self.action=='walk':
            progress=min(1,elapsed/ACTIONS[self.action]['duration']); x=self.width*.28+self.width*.44*math.sin(progress*math.pi); flip=progress>.5
        elif self.jobs.graph=='walk' and self.action is None and not self.napping and not self.paused:
            # Delivering papers: back and forth across the window, one round every PAPER_ROUND seconds.
            progress=now%PAPER_ROUND/PAPER_ROUND; x=self.width*.28+self.width*.44*math.sin(progress*math.pi); flip=progress>.5
        base_size=174 if self.outdoor else 240
        size=base_size if name.endswith(('puppy','adult')) else round(base_size*AGE_SCALE[self.state.stage])
        cat = self.state.companion != 'burger' and not self.outdoor
        if cat:
            if self.settle and now>=self.settle[1]:
                # Up from the pose the cat kept after the handoff, with a little bounce.
                self.settle=None
                self.body.land(now,.05)
            pose = companions.desktop_pose(self, typing, now)
            base_pose = {'type':'sit', 'rub':'stand'}.get(pose,pose)
            name = companions.sprite(self.state, self.state.companion, base_pose, now)
            family = name.rsplit('_',1)[0]
            cat_rig = cat_motion.RIGS[family]
            if pose == 'type':
                name = cat_motion.interaction_art(self,name,pose,now)
            size = companions.desktop_size(self.state, self.state.companion)
        elif not self.outdoor and name == 'blue_adult' and (self.action == 'pet' or self.petting.active(now)):
            name = 'blue_contented'
        care=None
        if not cat and self.action in ('snack','sleep','feed','water'):
            outfit,stage=self.state.outfit,self.state.stage
            care_pose=ACTIONS[self.action]['pose']
            care_name=standing(outfit,stage) if self.action=='snack' else GRAPHS.frame(outfit,stage,care_pose,0)
            source=self.outdoor_renderer.lit_artwork(self.state.scene,care_name) if self.outdoor else self.images[care_name]
            if self.action=='snack':
                care=snack_frame(source,stage,elapsed)
            elif self.action=='sleep':
                care=sleep_frame(source,elapsed)
            else:
                care=bowl_frame(source,care_pose,stage,elapsed)
            care=care.resize((size,size),Image.Resampling.LANCZOS)
        fetch=None
        if self.action=='ball':
            fetch,body_size=self.fetch.current(now)
            x,y,flip=fetch.x,fetch.ground,fetch.flip
            size=round(size*fetch.scale)
        self.typing.flame.update(now,typing,not cat and self.state.flames and self.state.keyboard_enabled and not self.paused and not self.action and not self.fetch_mode,speed=self.typing.keyboard.speed(now))
        # Keep the fade at the typing body's scale when its pose returns to idle.
        fire_size=round(base_size*AGE_SCALE[self.state.stage])
        fire=self.typing.flame.image(now,fire_size,fade_alpha=self.outdoor or IS_MAC)
        if self.outdoor:
            if fetch is None: y=246
            if fetch is not None:
                origin_name=GRAPHS.frame(self.state.outfit,self.state.stage,'walk',walk_clock)
                frame=self.outdoor_renderer.compose_fetch(self.state.scene,self.state.outfit,self.state.stage,body_size,fetch,origin_name)
            else:frame=self.outdoor_renderer.compose(self.state.scene,name,size,x,y,flip,fire,pet=care)
            self.scene_photo=canvas_image(frame,self.root,'outdoor_scene')
            c.create_image(0,0,anchor='nw',image=self.scene_photo,tags='outdoor_scene')
            self.hit=None
            if self.fetch_mode:
                charging,error=self.fetch.draw_controls(c,now)
            else:
                self.scene_controls=draw_scene_controls(c,self.state.scene,self.action=='walk',self.paused)
        else:
            if fire is not None:
                self.fire_photo=canvas_image(fire,self.root,'typing_flame')
                c.create_image(x,y,image=self.fire_photo,anchor='s',tags='typing_flame')
            lift=0.
            if cat:
                flip = not self.facing.left
                dims=(size,size)
                if pose=='stand' and self.facing.turning(now):
                    flip,lift,sx,sy=self.facing.view(now)
                    lift *= size/base_size
                    dims=(round(size*sx),round(size*sy))
                if pose in ('stand','rub') and family in cat_motion.STAND_PARTS:
                    petting=self.petting.amount(now) if pose=='rub' else 0.
                    # Her lean pulses a little while the hand keeps moving.
                    strength=petting*(.74+.26*math.sin((now-self.petting.started)*4.6))
                    swing=0. if self.paused else cat_motion.tail_swing(now,petting)
                    image=self.cat_art(self.blinking(name,now),family,flip,dims,strength,swing)
                else:
                    image = self.art(name,dims,flip)
            elif self.facing_applies(typing):
                flip,lift,x_scale,y_scale=self.facing.view(now)
                tail=self.petting.tail(now)+idle_tail(now,self.petting.amount(now)) if not self.paused else 0.
                idle=name in (standing(self.state.outfit,self.state.stage),'blue_contented')
                image=self.posed_art(self.blinking(name,now),flip,size,x_scale,y_scale,tail,idle)
            else:image=self.art(name,(size,size),flip)
            if care is not None:image=care
            self.land_turn(now)
            body_lift,x_scale,y_scale=self.body.pose(now,self.breathing(now))
            lift+=body_lift*size/base_size
            self.sprite_photo=canvas_image(self.stretched(image,x_scale,y_scale,keep=care is None),self.root,'pet_sprite')
            if care is not None:self.care_photo=self.sprite_photo
            c.create_image(x,y-lift,image=self.sprite_photo,anchor='s',tags='pet_sprite')
            if os.name!='nt' and not self.paused:
                self.trail.draw(c,(self.root.winfo_rootx(),self.root.winfo_rooty()),now,self.circling())
            self.hit=(x-size/2,y-lift-size,size,name,flip)
            if cat and self.action in ('feed','snack','water'):
                bowl_x = x+(47 if flip else -47)
                c.create_arc(bowl_x-15,y-15,bowl_x+15,y, start=180,extent=180,
                             fill='#93bdc4',outline='#597e84',width=2)
                c.create_oval(bowl_x-14,y-10,bowl_x+14,y-5,
                              fill='#b5e2ea' if self.action=='water' else '#ba8958',outline='#6c8585')
            if typing and self.typing.keycaps:
                board = cat_motion.keyboard_board(cat_rig,flip) if cat else None
                self.typing.draw_keys(c,now,x-size/2,y-lift-size,size,UI_FONT,INK,board)
        if self.jobs.flash(now) and self.action is None and not self.outdoor:
            for dx,dy,glyph in ((-size*.42,-size*.85,'✦'),(size*.4,-size*.7,'✧')):
                c.create_text(x+dx,y+dy,text=glyph,fill='#f2c14e',font=(UI_FONT,16,'bold'),tags='job_flash')
            c.create_text(x,y-size-4,text='咔嚓',fill=TEAL,font=(UI_FONT,10,'bold'),tags='job_flash')
        if self.action=='toilet' and 1.2<elapsed<6.8:
            screen_size=round(base_size*AGE_SCALE[self.state.stage])
            self.draw_toilet_screen(c,x,y,screen_size,elapsed)
        if self.action=='pet' or self.petting.active(now):
            if self.outdoor:heart_x,heart_top,since=x,y-size+40,elapsed
            elif cat:
                hx,hy=cat_rig.head
                heart_x=x-size/2+(ART-hx if flip else hx)*size/ART
                heart_top=y-size+(hy-42)*size/ART
                since=now-self.petting.started
            else:
                heart_x,head_y=head_point(self.state.stage,(x-size/2,y-size,size/ART),not flip)
                heart_top,since=head_y-HEADS[self.state.stage]['radius']*size/ART,now-self.petting.started
            for hx,hy,font_size in heart_positions(since,heart_x,heart_top,5 if self.action=='pet' else 2):
                c.create_text(hx,hy,text='♥',fill='#d58988',font=('Segoe UI',font_size),tags='pet_heart')
        if self.action=='ball' and elapsed/ACTIONS['ball']['duration']>.92:
            c.create_text(x,y-size-10,text='✦  好棒！  ✦',fill=TEAL,font=(UI_FONT,11,'bold'))
        reminder=self.state.break_reminders and self.work_break.due and not self.paused
        need_text=self.state.need_text() if self.action in (None,'walk') else ''
        care_action=None
        if self.outdoor and need_text and not (self.paused or reminder or self.fetch.charge.started is not None):
            care_action=NEED_ACTIONS[self.state.low_needs()[0]]
            if not self.state.check(care_action,time.time()):
                self.scene_controls[care_action]=draw_scene_notice(c,need_text,care_action)
            else:
                care_action=None
        working=self.jobs.run is not None
        if not self.paused and (now<self.notice_until or self.fetch_mode or reminder or need_text or working):
            text=(self.work_break.text() if reminder else fetch.message if self.action=='ball' else self.notice if now<self.notice_until
                  else self.jobs.status() if working else need_text or '她正等着你的下一球')
            if self.fetch_mode and self.action in (None,'walk') and not reminder:
                if charging:text='松手抛出 · 移出场景松手或 Esc 取消'
                elif now>=self.notice_until:text=error or '按住左键蓄力 · 松手抛出 · Esc 返回'
            if self.outdoor and not self.fetch_mode:
                if care_action is None:draw_scene_notice(c,text)
            else:
                right=self.width-4
                if working and not self.outdoor:
                    box=(self.width-52,self.height-25,self.width-5,self.height-3)
                    self.scene_controls['stop_job']=box
                    draw_scene_button(c,box,'停止','job_stop')
                    right=box[0]-2
                # The same rounded card as the menus (card 1-H), as wide as its line of text.
                measure=self.notice_font.measure(text)
                width=min(right-4,measure+28)//2*2
                lines=math.ceil(measure/(width-16))
                height=26+16*(lines-1)
                top=self.height-1-height
                c.create_image((4+right-width)//2,top,anchor='nw',image=face_photo(width,height,background=None),tags='status_card')
                c.create_text((4+right)/2,top+(height-2)/2,text=text,width=width-16,fill=INK,font=(UI_FONT,9),tags='status_notice')

    def draw_toilet_screen(self,c,x,ground,size,elapsed):
        top=ground-size*.94;left=x-size*.48;panel=size*.32
        for index,color in enumerate(('#b9d1bc','#d9e5ce','#afc9b0')):
            x0=left+index*panel;offset=size*.035 if index%2 else 0
            c.create_polygon(x0,top+offset,x0+panel,top+(0 if offset else size*.035),x0+panel,ground-4,x0,ground-4,
                             fill=color,outline='#6f977e',width=2,tags='toilet_screen')
            for u in (.18,.5,.82):
                c.create_line(x0+panel*u,top+size*.12,x0+panel*u,ground-10,fill='#9cb79d',tags='toilet_screen')
        c.create_text(x,top+size*.47,text='稍等一下'+'.'*(int(elapsed)%3+1),fill=INK,font=(UI_FONT,9),tags='toilet_screen')

    def tick(self):
        if self.closing: return
        now=time.monotonic(); dt=now-self.last_tick; self.last_tick=now
        previous_unlocked=self.state.unlocked_stage
        self.outing.tick(dt)
        idle=user_idle_seconds()
        self.work_break.update(now,idle,self.state.break_reminders and not self.paused)
        busy=(self.tug is not None or self.game is not None or self.fetch_mode
              or self.action not in (None,'pet','sleep'))
        napping=(not busy and not self.outdoor and not self.paused
                 and idle is not None and idle>=NAP_AFTER_SECONDS)
        if napping!=self.napping:self.change_nap(napping)
        self.rest_state='nap' if napping else 'busy' if busy or self.jobs.run else 'rest'
        user_active=idle is not None and idle<NAP_AFTER_SECONDS
        if not self.paused: self.state.tick(dt,user_active,self.rest_state)
        self.jobs.tick(min(max(dt,0),10),user_active)
        if self.tug is not None:
            self.tug_scene.tick(now)
        elif self.game is not None:
            self.games.tick(dt)
        elif not self.paused and self.action and now-self.action_started>=ACTIONS[self.action]['duration']:
            key=self.action; self.action=None
            if key=='dance':self.dance.stop()
            self.state.finish(key,time.time(),already_started=True)
            self.say('她收起耳朵了，摸摸她吧' if key=='tap' else ACTIONS[key]['label']+'完成啦')
            if key=='ball':self.fetch.finished()
            self.outing.resume_walk(now)
            self.save()
        if previous_unlocked!=self.state.unlocked_stage:
            self.say('解锁'+STAGES[self.state.unlocked_stage][2]+'啦！在“更多”里选择模样',10)
            self.save()
        self.typing.report_error()
        self.updates.poll()
        if self.closing: return
        self.follow_pointer(now)
        self.typing.take_keys(now)
        if not self.hidden:
            self.render(now, idle or 0.)
        if (self.more or self.status_strip) and now-self.last_panel_refresh>.25:
            if self.more:self.more.refresh()
            if self.status_strip:self.status_strip.refresh(self.state)
            self.last_panel_refresh=now
        if now-self.last_save>30:
            self.save()
            self.last_save=now
        animated=(now-self.trail.moved < self.trail.FADE or self.handoff is not None or self.tug is not None or self.game is not None
                  or (self.state.keyboard_enabled and now-self.typing.keyboard.last_activity<TYPING_HOLD)
                  or self.jobs.graph=='type' or self.typing.animating or self.action in ('ball','snack','sleep','feed','water','dance','pet')
                  or self.fetch.charge.started is not None or self.facing.animating(now) or self.petting.active(now)
                  or self.body.animating(now) or self.blinker.animating(now))
        # Breathing alone is slow enough for 15 frames a second; anything else that moves gets 30.
        interval = 180 if self.paused or self.hidden else 33 if animated else 66
        if self.handoff and not self.paused:interval=20
        remaining = interval - round((time.monotonic()-now)*1000)
        self.root.after(max(1,remaining),self.tick)

    def change_nap(self,napping):
        """She naps while the computer sits untouched and says how much energy it brought back."""
        if napping:
            self.nap_energy=self.state.values['energy']
        else:
            gained=self.state.values['energy']-self.nap_energy
            if gained>=1:self.say(f'睡醒啦，体力恢复了 {gained:.0f}',5)
        self.napping=napping

    def begin_close(self):
        if self.closing:
            return False
        error=self.write_save()
        if error and not messagebox.askyesno('存档失败',error+'\n\n这次的进度没能保存，仍然退出小汉吗？',
                                             icon='warning',parent=self.root):
            return False
        self.closing=True
        self.end_handoff()
        self.dance.end()
        if self.game is not None:self.games.close()
        self.stop_gesture()
        self.close_more()
        self.hide_tools()
        return True

    def finish_close(self):
        self.typing.stop()
        if self.compositor:
            ctypes.windll.winmm.timeEndPeriod(1)
            self.compositor.close()
        self.root.destroy()

    def request_exit(self):
        if not self.begin_close():
            return
        self.desktop.pack_forget()
        self.scenes.go('desktop')
        self.resize_window()
        self.root.deiconify()
        canvas=tk.Canvas(self.root,width=self.width,height=self.height,bg=KEY,highlightthickness=0)
        canvas.pack()
        if self.compositor:self.compositor.canvas=canvas
        art=self.images[companions.sprite(self.state,self.state.companion,'sit',0)]
        self.farewell=FarewellAnimation(canvas,art,self.finish_close,self.show_frame)

    def close(self):
        if self.begin_close():
            self.finish_close()

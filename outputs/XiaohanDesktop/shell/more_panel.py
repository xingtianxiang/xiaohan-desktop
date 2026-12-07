"""Companion actions with separate views for growth, care and settings."""
import tkinter as tk

from PIL import ImageTk

from shell.cursor_theme import ROLES
from shell.card_ui import CardButton, face_photo, fade_in, pill_photo, round_window
from shell.desktop_platform import UI_FONT, screen_bounds
from core.rules import ACTIONS, MINI_GAMES
from core.state import CURSOR_SIZES, ENERGY_HOURLY, NAP_AFTER_SECONDS, STAGES, NEED_LOW, NEED_CRITICAL
from features import art
from features.minigames.game_view import UNITS
from features.outdoor.trip_view import CARE_LABELS
from shell.economy_pages import PAGES
from version import VERSION

PAPER = '#fffaf2'
INK = '#30504c'
MUTED = '#64766d'
TEAL = '#2e796c'
TRACK = '#e5e9df'
CARD = '#f4f1e8'
CARD_LINE = '#e3dccb'
# The colour of a card's face, behind meters drawn on a card (shell/card_ui.FACES['normal']).
FACE = (250, 246, 237)
OVERVIEW_VALUES = (('food','饱腹'),('water','水分'),('energy','体力'),('mood','心情'))
# Home page sections: (title, ((key, button text), ...)). Keys ending in › open a page or the client window.
HOME_SECTIONS = (
    ('照顾', (('feed','喂食'),('water','喝水'),('sleep','睡觉'),('toilet','上厕所'))),
    ('玩耍', (('games','小游戏 ›'),('ball','扔球'),('walk','散步'),('dance','跳舞'),('tap','轻拍'))),
    ('生活', (('jobs','打工 ›'),)),
)
# Buttons that only open somewhere else stay available while she is busy.
NAVIGATION = ('games','jobs')
# Painted icons (assets/ui/tools) shown above the home buttons' text; a button without one keeps plain text.
HOME_ICONS = {'feed':'feed','water':'water','sleep':'sleep','toilet':'toilet','games':'toy','ball':'fetch',
              'walk':'outdoor','dance':'dance','tap':'pet','jobs':'jobs','shop':'shop','bag':'bag'}
HOME_ICON = (30, 26)
PAGE_TITLES = {'home': '小汉', 'growth': '成长', 'care': '照顾状态', 'settings': '设置', 'games': '小游戏',
               **{page: title for page, (title, _) in PAGES.items()}}
ENERGY_NOTES = {
    'nap': f'她在打盹，体力恢复得快，每小时约 +{ENERGY_HOURLY["nap"]}。',
    'rest': (f'体力恢复：安静待着每小时约 +{ENERGY_HOURLY["rest"]}\n'
             f'离开电脑 {NAP_AFTER_SECONDS // 60} 分钟她会打盹，每小时约 +{ENERGY_HOURLY["nap"]}\n'
             f'点“睡觉”最快，一次 +{ACTIONS["sleep"]["effects"]["energy"]}'),
    'busy': '玩耍、散步会消耗体力，停下来后会慢慢恢复。',
}


def care_meter_color(value):
    return TEAL if value>=NEED_LOW else '#b66c58' if value<NEED_CRITICAL else '#c99463'


class CareStatusStrip(tk.Canvas):
    """The four needs and the coins as a card at the foot of the hover menu; a click opens the care page."""

    WIDTH, HEIGHT = 268, 54

    def __init__(self, parent, open_details):
        super().__init__(parent,width=self.WIDTH,height=self.HEIGHT,bg=PAPER,highlightthickness=0,cursor='hand2',
                         takefocus=True)
        self.face=self.create_image(0,0,anchor='nw',image=face_photo(self.WIDTH,self.HEIGHT))
        self.gauges={}
        for index,(key,title) in enumerate(OVERVIEW_VALUES):
            left=10+61*index
            right=left+49
            self.create_text(left,13,text=title,anchor='w',fill=INK,font=(UI_FONT,8))
            number=self.create_text(right,13,anchor='e',fill=MUTED,font=(UI_FONT,8))
            bar=self.create_image(left,23,anchor='nw')
            self.gauges[key]=(left,right,number,bar)
        self.create_text(256,27,text='›',fill=TEAL,font=(UI_FONT,11,'bold'))
        self.coins=self.create_text(10,41,anchor='w',fill=TEAL,font=(UI_FONT,8,'bold'))
        for sequence,state in (('<Enter>','hover'),('<Leave>','normal'),('<ButtonPress-1>','pressed')):
            self.bind(sequence,lambda event,state=state:self.itemconfigure(self.face,image=face_photo(self.WIDTH,self.HEIGHT,state)))
        self.bind('<ButtonRelease-1>',lambda event:open_details())
        self.bind('<Return>',lambda event:open_details())
        self.bind('<space>',lambda event:open_details())

    def refresh(self,state):
        for key,(left,right,number,bar) in self.gauges.items():
            value=state.need_level(key)
            color=care_meter_color(value)
            self.itemconfigure(number,text=f'{value:.0f}',fill=MUTED if value>=NEED_LOW else color)
            self.itemconfigure(bar,image=pill_photo(right-left,6,value/100,color,FACE))
        self.itemconfigure(self.coins,text=f'骨头币 {state.coins}')


class MorePanel:
    def __init__(self, app):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title('小汉 · 更多')
        self.win.overrideredirect(True)
        self.win.attributes('-topmost', True)
        self.win.configure(bg=PAPER)
        self.win.bind('<Escape>', self.escape)
        self.win.protocol('WM_DELETE_WINDOW', app.close_more)

        body = tk.Frame(self.win, bg=PAPER, padx=14, pady=12)
        body.pack(fill='both', expand=True)
        header = tk.Frame(body, bg=PAPER)
        header.pack(fill='x', pady=(0,12))
        self.back = self.button(header, '‹ 返回', lambda: self.show('settings' if self.page == 'cursors' else 'home'))
        self.title = tk.Label(header, bg=PAPER, fg=INK, font=(UI_FONT,14,'bold'))
        self.title.pack(side='left')
        self.close_button = self.button(header, '×  关闭', app.close_more)
        self.close_button.pack(side='right')

        self.pages = {page: tk.Frame(body, bg=PAPER) for page in PAGE_TITLES}
        self.build_home(self.pages['home'])
        self.build_growth(self.pages['growth'])
        self.build_care(self.pages['care'])
        if app.cursors:
            self.pages['cursors'] = tk.Frame(body, bg=PAPER)
            self.build_cursors(self.pages['cursors'])
        self.build_settings(self.pages['settings'])
        self.build_games(self.pages['games'])
        self.extra = {page: page_class(self, self.pages[page]) for page, (_, page_class) in PAGES.items()}
        self.page = None
        self.feedback = ''
        self.show('home')
        self.win.lift()
        round_window(self.win)
        fade_in(self.win)
        self.close_button.focus_force()

    def escape(self, event=None):
        self.app.close_more()
        return 'break'

    @staticmethod
    def label(parent, text='', **kwargs):
        return tk.Label(parent, text=text, bg=PAPER, fg=INK, anchor='w', font=(UI_FONT,9), **kwargs)

    @staticmethod
    def button(parent, text, command, **kwargs):
        """A card button (shell/card_ui.py); it takes the tk.Button options the panel uses."""
        return CardButton(parent, text, command, **kwargs)

    def home_action(self, key):
        if key in ('games','jobs'):self.show(key)
        else:self.perform(key)

    def perform(self, key):
        self.feedback = '' if self.app.start_action(key) else self.app.notice
        if self.app.more is self:
            self.refresh()

    def build_home(self, body):
        # What she needs at a glance: coins, the four values and what she is doing right now.
        self.overview = tk.Frame(body, bg=CARD, padx=10, pady=8, highlightbackground=CARD_LINE, highlightthickness=1)
        self.overview.pack(fill='x', pady=(0,8))
        top = tk.Frame(self.overview, bg=CARD)
        top.pack(fill='x')
        self.coins = tk.Label(top, bg=CARD, fg=TEAL, font=(UI_FONT,11,'bold'))
        self.coins.pack(side='left')
        self.doing = tk.Label(top, bg=CARD, fg=INK, font=(UI_FONT,9), anchor='e')
        self.doing.pack(side='right')
        meters = tk.Frame(self.overview, bg=CARD)
        meters.pack(fill='x', pady=(6,0))
        self.meters = {}
        for column,(key,title) in enumerate(OVERVIEW_VALUES):
            cell = tk.Frame(meters, bg=CARD)
            cell.grid(row=0,column=column,sticky='ew',padx=(0,8) if column<3 else 0)
            meters.columnconfigure(column, weight=1, uniform='meter')
            text = tk.Label(cell, bg=CARD, fg=INK, font=(UI_FONT,8), anchor='w')
            text.pack(fill='x')
            bar = tk.Canvas(cell, width=56, height=6, bg=CARD, highlightthickness=0)
            bar.pack(fill='x', pady=(2,0))
            # Drawn again once the grid has given the bar its real width.
            bar.bind('<Configure>', lambda event: self.refresh_overview())
            self.meters[key] = (text, bar, title)
        self.actions, self.home_icons = {}, {}
        for title,entries in HOME_SECTIONS:
            heading = self.label(body, title)
            heading.configure(fg=MUTED)
            heading.pack(fill='x')
            row = tk.Frame(body, bg=PAPER)
            row.pack(fill='x', pady=(2,6))
            for column,(key,text) in enumerate(entries):
                button = self.button(row, text, lambda k=key: self.home_action(k))
                icon = art.picture('ui/tools/'+HOME_ICONS[key], HOME_ICON, 'center')
                if icon is not None:
                    self.home_icons[key] = ImageTk.PhotoImage(icon, master=body)
                    button.configure(image=self.home_icons[key], compound='top')
                button.grid(row=0,column=column,sticky='nsew',padx=(0,5) if column<len(entries)-1 else 0)
                row.columnconfigure(column, weight=1, uniform='home_'+title)
                self.actions[key] = button

        self.status = tk.Frame(body, bg=PAPER)
        self.end = self.button(self.status, '结束互动', self.app.cancel_action)
        self.activity = self.label(self.status, justify='left', wraplength=250)
        self.activity.pack(side='left', fill='x', expand=True)

        self.snooze = self.button(body, '5 分钟后提醒', self.app.snooze_break)
        self.update_row = tk.Frame(body, bg=PAPER)
        self.update_label = self.label(self.update_row, justify='left', wraplength=180)
        self.update_label.configure(fg=TEAL)
        self.update_label.pack(side='left', fill='x', expand=True)
        self.update_button = self.button(self.update_row, '更新', self.start_update)
        self.update_button.pack(side='right')
        self.divider = tk.Frame(body, bg=TRACK, height=1)
        self.divider.pack(fill='x', pady=(6,10))
        nav = tk.Frame(body, bg=PAPER)
        nav.pack(fill='x')
        self.sections = {}
        for index,page in enumerate(('growth','care','settings')):
            button = self.button(nav, PAGE_TITLES[page]+' ›', lambda p=page: self.show(p))
            button.grid(row=0,column=index,sticky='ew',padx=(0,6) if index<2 else 0)
            nav.columnconfigure(index, weight=1, uniform='section')
            self.sections[page] = button

        footer = tk.Frame(body, bg=PAPER)
        footer.pack(fill='x', pady=(8,0))
        self.pause = self.button(footer, '暂停陪伴', self.app.toggle_pause)
        self.pause.pack(side='left', expand=True, fill='x')
        self.hide = self.button(footer, '暂时收起', self.app.hide_pet)
        self.hide.pack(side='left',expand=True,fill='x',padx=(6,0))
        self.home = self.button(footer, '回到桌面', lambda: self.app.outing.go(None))

    def build_growth(self, body):
        self.subtitle = self.label(body)
        self.subtitle.pack(fill='x', pady=(0,10))
        stages = tk.Frame(body, bg=PAPER)
        stages.pack(fill='x')
        self.stage_buttons = {}
        for stage in range(len(STAGES)):
            button = self.button(stages, '', lambda s=stage: self.app.select_stage(s), width=8)
            button.grid(row=0,column=stage,sticky='ew',padx=(0,6) if stage<len(STAGES)-1 else 0)
            stages.columnconfigure(stage, weight=1, uniform='stage')
            self.stage_buttons[stage] = button
        progress_header = tk.Frame(body, bg=PAPER)
        progress_header.pack(fill='x', pady=(12,3))
        self.growth_title = self.label(progress_header)
        self.growth_title.pack(side='left')
        self.growth_percent = self.label(progress_header)
        self.growth_percent.configure(fg=TEAL)
        self.growth_percent.pack(side='right')
        self.growth_bar = tk.Canvas(body, width=276, height=10, bg=PAPER, highlightthickness=0)
        self.growth_bar.pack(fill='x')
        self.growth_bar.bind('<Configure>', lambda event: self.refresh_growth())
        self.growth = self.label(body, justify='left', wraplength=276, height=2)
        self.growth.pack(fill='x', pady=(4,0))

    def build_care(self, body):
        self.bars = {}
        for index,(key,title) in enumerate((('food','饱腹'),('water','水分'),('energy','体力'),('mood','心情'),('toilet','如厕'))):
            column = index%2
            cell = tk.Frame(body, bg=PAPER)
            cell.grid(row=index//2,column=column,sticky='ew',padx=(0,10) if column==0 else 0,pady=(0,9))
            body.columnconfigure(column, weight=1, uniform='care')
            label = self.label(cell)
            label.pack(fill='x')
            bar = tk.Canvas(cell,width=128,height=6,bg=PAPER,highlightthickness=0)
            bar.pack(fill='x',pady=(4,0))
            bar.bind('<Configure>', lambda event: self.refresh_care())
            self.bars[key] = (label,bar,title)
        self.toilet_button = self.button(body, '上厕所', lambda: self.perform('toilet'))
        self.toilet_button.grid(row=2,column=1,sticky='ew',pady=(0,6))
        self.outdoor_care = tk.Frame(body, bg=PAPER)
        self.outdoor_care.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(0,6))
        self.care_actions = {}
        for column,key in enumerate(('feed','water','sleep')):
            button = self.button(self.outdoor_care, CARE_LABELS[key], lambda k=key: self.perform(k))
            button.grid(row=0,column=column,sticky='ew',padx=(0,6) if column<2 else 0)
            self.outdoor_care.columnconfigure(column,weight=1,uniform='care_action')
            self.care_actions[key] = button
        self.care_feedback = self.label(body, justify='left', wraplength=270)
        self.care_feedback.grid(row=4,column=0,columnspan=2,sticky='ew')
        self.care_feedback.grid_remove()
        self.energy_note = self.label(body, justify='left', wraplength=270)
        self.energy_note.configure(fg=MUTED)
        self.energy_note.grid(row=5,column=0,columnspan=2,sticky='ew',pady=(2,0))

    def build_games(self, body):
        self.game_buttons = {}
        for index,key in enumerate(('toy',*MINI_GAMES)):
            row,column = divmod(index,2)
            button = self.button(body, '', lambda k=key: self.perform(k), justify='left')
            button.grid(row=row,column=column,sticky='ew',padx=(0,6) if column==0 else 0,pady=(0,6),ipady=2)
            body.columnconfigure(column, weight=1, uniform='game')
            self.game_buttons[key] = button
        self.games_note = self.label(body, justify='left', wraplength=270)
        self.games_note.configure(fg=MUTED)
        self.games_note.grid(row=3,column=0,columnspan=2,sticky='ew',pady=(2,0))

    def start_update(self):
        self.app.updates.start()
        self.refresh()

    def build_cursors(self, body):
        self.label(body, '移到名称上试用指针，也可以在下方选字。').pack(anchor='w', pady=(0,8))
        samples = tk.Frame(body, bg=PAPER)
        samples.pack(fill='x')
        for index, (role, title) in enumerate(ROLES.items()):
            cell = tk.Label(samples, text=title, bg=CARD, fg=INK, padx=6, pady=5, font=(UI_FONT,9))
            cell.grid(row=index//3, column=index%3, padx=2, pady=2, sticky='ew')
            samples.columnconfigure(index%3, weight=1)
            self.app.cursors.role(cell, role)
        sample = tk.Entry(body, font=(UI_FONT,10))
        sample.insert(0, '拖动选中这行字')
        sample.pack(fill='x', pady=(10,0))

    def build_settings(self, body):
        self.switches = {}
        switches = [('keyboard_enabled','跟着打字'),('flames','打字火光'),('key_bubbles','显示按下的键'),
                    ('mouse_follow','看向鼠标'),('sound','声音 · 小游戏和跳舞'),
                    ('break_reminders','休息提醒 · 60 / 10 分钟')]
        if self.app.updates.supported:
            switches.append(('update_checks','自动检查更新'))
        if self.app.cursors:
            switches.insert(0, ('system_burger_cursor', '汉堡指针 · 整个桌面'))
        for key,title in switches:
            row = tk.Frame(body, bg=PAPER)
            row.pack(fill='x', pady=(0,6))
            self.label(row, title).pack(side='left')
            button = self.button(row, '', lambda k=key: self.toggle_setting(k), width=7)
            button.pack(side='right')
            self.switches[key] = button
            if key == 'system_burger_cursor':
                sizes = tk.Frame(body, bg=PAPER)
                sizes.pack(fill='x', pady=(0,8))
                self.label(sizes, '指针大小').pack(side='left')
                self.cursor_sizes = {}
                for size in reversed(CURSOR_SIZES):
                    option = self.button(sizes, f'{size} px', lambda n=size: self.select_cursor_size(n))
                    option.pack(side='right', padx=(3,0))
                    self.cursor_sizes[size] = option
        if self.app.cursors:
            self.cursor_preview = self.button(body, '试用汉堡指针 ›', lambda: self.show('cursors'))
            self.cursor_preview.pack(anchor='e', pady=(0,6))
        self.rest_status = self.label(body)
        self.rest_status.pack(fill='x', pady=(2,4))
        self.version_status = self.label(body, justify='left', wraplength=276)
        self.version_status.configure(fg=MUTED)
        self.version_status.pack(fill='x', pady=(0,10))
        self.exit_button = self.button(body, '退出小汉', self.app.request_exit)
        self.exit_button.pack(anchor='e')

    def select_cursor_size(self, size):
        if self.app.state.cursor_size != size:
            self.app.set_option('cursor_size', size)
            self.refresh()

    def toggle_setting(self, key):
        self.app.set_option(key, not getattr(self.app.state,key))
        self.refresh()

    def show(self, page):
        if self.page is not None:
            self.pages[self.page].pack_forget()
        self.page = page
        self.feedback = ''
        self.title.configure(text='汉堡指针' if page == 'cursors' else PAGE_TITLES[page])
        if page=='home':
            self.back.pack_forget()
        else:
            self.back.pack(side='left', before=self.title, padx=(0,8))
        self.pages[page].pack(fill='x')
        self.refresh()
        self.close_button.focus_set()

    def fit(self):
        self.win.update_idletasks()
        width = max(318, self.win.winfo_reqwidth())
        height = self.win.winfo_reqheight()
        if (width,height) != (getattr(self,'width',0),getattr(self,'height',0)):
            self.width,self.height = width,height
            self.win.geometry(f'{width}x{height}')
            self.place()

    def place(self):
        root = self.app.root
        rx,ry = root.winfo_x(),root.winfo_y()
        left,top,right,bottom = screen_bounds(root,rx+self.app.width/2,ry+self.app.height/2)
        x = rx-self.width-8 if rx-left>=self.width+8 else rx+self.app.width+8
        y = ry+self.app.height-self.height
        x = max(left,min(right-self.width,x))
        y = max(top,min(bottom-self.height,y))
        self.win.geometry(f'+{x}+{y}')

    def refresh(self):
        app,state = self.app,self.app.state
        busy = app.action is not None
        if self.page=='home':
            self.refresh_overview()
            for key,button in self.actions.items():
                if key == 'dance' and state.can_dance != bool(button.grid_info()):
                    if state.can_dance:
                        button.grid()
                    column = button.grid_info()['column']
                    if not state.can_dance:
                        button.grid_remove()
                    row = button.master
                    row.columnconfigure(column, weight=int(state.can_dance),
                                        uniform=row.grid_columnconfigure(0,'uniform') if state.can_dance else '')
                blocked = key not in NAVIGATION and (busy and not (key=='ball' and app.action=='walk') or app.paused)
                button.configure(state='disabled' if blocked else 'normal')
            self.pause.configure(text='▶  继续陪伴' if app.paused else 'Ⅱ  暂停陪伴',
                                 bg='#dce9df' if app.paused else None)
            if app.outdoor and not self.home.winfo_manager():
                self.home.pack(side='left',expand=True,fill='x',padx=(6,0))
            elif not app.outdoor:
                self.home.pack_forget()
            status = ('已暂停陪伴' if app.paused else ACTIONS[app.action]['label']+'中' if busy
                      else self.feedback or state.need_text())
            self.activity.configure(text=status, wraplength=172 if busy and not app.paused else 270)
            self.end.configure(state='normal' if busy and not app.paused else 'disabled')
            if busy and not app.paused and not self.end.winfo_manager():
                self.end.pack(side='right')
            elif not busy or app.paused:
                self.end.pack_forget()
            if status and not self.status.winfo_manager():
                self.status.pack(fill='x',pady=(0,6),after=self.overview)
            elif not status:
                self.status.pack_forget()
            due = state.break_reminders and app.work_break.due and not app.paused
            self.snooze.configure(state='normal' if due else 'disabled')
            if due and not self.snooze.winfo_manager():
                self.snooze.pack(fill='x',pady=(0,6),after=self.status if status else self.overview)
            elif not due:
                self.snooze.pack_forget()
            update = app.updates.text()
            if update:
                self.update_label.configure(text=update)
                self.update_button.configure(state='disabled' if app.updates.install_job else 'normal')
                if not self.update_row.winfo_manager():
                    self.update_row.pack(fill='x', pady=(2,4), before=self.divider)
            else:
                self.update_row.pack_forget()
        elif self.page=='growth':
            self.subtitle.configure(text=f'亲密 {state.values["bond"]:.0f}  ·  陪伴 {state.companion_seconds/3600:.1f} 小时')
            for stage,button in self.stage_buttons.items():
                locked = stage>state.unlocked_stage
                selected = stage==state.stage
                label = STAGES[stage][2]
                status = f'{STAGES[stage][0]//3600}小时解锁' if locked else '✓ 使用中' if selected else '选择'
                button.configure(text=label+'\n'+status,state='disabled' if locked or busy else 'normal',
                                 bg='#dce9df' if selected else None,fg=TEAL if selected else INK)
            self.refresh_growth()
        elif self.page=='care':
            self.refresh_care()
            if app.outdoor:
                self.outdoor_care.grid()
            else:
                self.outdoor_care.grid_remove()
            available = not app.paused and (not busy or app.outdoor and app.action=='walk')
            for button in (self.toilet_button,*self.care_actions.values()):
                button.configure(state='normal' if available else 'disabled')
            if self.feedback:
                self.care_feedback.configure(text=self.feedback)
                self.care_feedback.grid()
            else:
                self.care_feedback.grid_remove()
        elif self.page=='games':
            for key,button in self.game_buttons.items():
                best = state.best_scores.get(key,0)
                detail = '7 秒踩节拍对拉' if key=='toy' else f'最高 {best} {UNITS[key]}' if best else '还没有记录'
                button.configure(text=ACTIONS[key]['label']+'\n'+detail,
                                 state='disabled' if busy or app.paused or app.outdoor else 'normal')
            note = (self.feedback or ('回到桌面再玩小游戏吧' if app.outdoor else state.play_block())
                    or '每局按得分记录最高分；有得分就领奖励，同一个游戏 30 秒领一次')
            self.games_note.configure(text=note)
        elif self.page in self.extra:
            self.extra[self.page].refresh()
        elif self.page=='settings':
            if app.cursors:
                for size, option in self.cursor_sizes.items():
                    selected = size == state.cursor_size
                    option.configure(text=('✓ ' if selected else '') + f'{size} px',
                                     bg='#dce9df' if selected else None, fg=TEAL if selected else INK)
                self.cursor_preview.configure(state='normal' if state.system_burger_cursor else 'disabled')
            for key,button in self.switches.items():
                enabled = getattr(state,key)
                button.configure(text='已开启' if enabled else '已关闭',fg=TEAL if enabled else MUTED)
            self.rest_status.configure(text=app.work_break.text() if state.break_reminders else '休息提醒已关闭')
            self.version_status.configure(text=f'版本 {VERSION}'+(' · '+app.updates.status if app.updates.supported else ''))
        self.fit()

    def refresh_overview(self):
        app,state = self.app,self.app.state
        self.coins.configure(text=f'骨头币 {state.coins}')
        doing = ('已暂停陪伴' if app.paused else app.jobs.status().split(' · 已赚')[0] if app.jobs.run
                 else ACTIONS[app.action]['label']+'中' if app.action else '在你身边')
        self.doing.configure(text='正在：'+doing)
        for key,(text,bar,title) in self.meters.items():
            value = state.need_level(key)
            text.configure(text=f'{title} {value:.0f}')
            bar.delete('all')
            bar.create_image(0,0,anchor='nw',image=pill_photo(max(6,bar.winfo_width()),6,value/100,care_meter_color(value),CARD))

    def refresh_care(self):
        state = self.app.state
        low,urgent = state.low_needs(),state.urgent_needs()
        for key,(label,bar,title) in self.bars.items():
            value = state.need_level(key)
            if key=='toilet':
                label.configure(text='如厕 · '+('很急' if key in urgent else '想上厕所' if key in low else '舒适'))
            else:
                label.configure(text=f'{title}  {value:.0f}'+(' · 偏低' if key in low else ''))
            color = care_meter_color(value)
            bar.delete('all')
            bar.create_image(0,0,anchor='nw',image=pill_photo(max(6,bar.winfo_width()),6,value/100,color))
        self.energy_note.configure(text=ENERGY_NOTES[self.app.rest_state])

    def refresh_growth(self):
        state = self.app.state
        fraction = state.growth_fraction()
        complete = state.unlocked_stage==len(STAGES)-1
        self.growth_title.configure(text='成长形态全部解锁' if complete else f'下一阶段 · {STAGES[state.unlocked_stage+1][2]}')
        percent = 100 if fraction==1 else int(fraction*100)
        self.growth_percent.configure(text='已完成' if complete else f'陪伴进度 {percent}%')
        bar = self.growth_bar
        width = max(12,bar.winfo_width())
        bar.delete('all')
        bar.create_image(5,1,anchor='nw',image=pill_photo(width-10,8,0.,TEAL),tags='track')
        filled = round((width-10)*fraction)
        if filled>0:
            # The fill is its own rounded pill, as wide as the progress, over the track.
            bar.create_image(5,1,anchor='nw',image=pill_photo(max(8,filled),8,1.,TEAL),tags='progress')
        self.growth.configure(text=state.growth_progress()+ ('\n互动结束后可切换' if self.app.action else ''))

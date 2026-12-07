"""The jobs page of the "more" panel; the kitchen, shop and garden live in the standalone client (outputs/XiaohanClient).

The page builds its widgets once and only updates text and state on refresh, since the panel refreshes four
times a second while it is open.
"""
import tkinter as tk

from PIL import ImageTk

from core.economy import JOBS, effect_text, job_lock
from features import art

MUTED = '#64766d'
JOB_ICON = (36, 36)


class Page:
    def __init__(self, panel, body):
        self.panel, self.app = panel, panel.app
        self.coins = panel.label(body)
        self.coins.configure(fg=MUTED)
        self.coins.pack(fill='x', pady=(0, 6))
        self.build(body)
        self.note = panel.label(body, justify='left', wraplength=270)
        self.note.configure(fg=MUTED)
        self.note.pack(fill='x', pady=(4, 0))

    def build(self, body):
        raise NotImplementedError

    def grid(self, parent, count):
        for column in range(2):
            parent.columnconfigure(column, weight=1, uniform='economy')
        return [dict(row=i//2, column=i % 2, sticky='ew', padx=(0, 6) if i % 2 == 0 else 0, pady=(0, 6), ipady=2)
                for i in range(count)]

    def act(self, done):
        """Run an action and show why it failed, the way the panel's other pages do."""
        self.panel.feedback = '' if done else self.app.notice
        if self.app.more is self.panel:
            self.panel.refresh()

    def refresh(self):
        self.coins.configure(text=f'骨头币 {self.app.state.coins}')
        self.update()
        self.note.configure(text=self.panel.feedback or self.hint())

    def update(self):
        pass

    def hint(self):
        return ''


class JobsPage(Page):
    def build(self, body):
        self.running = tk.Frame(body, bg=body['bg'])
        self.status = self.panel.label(self.running, justify='left', wraplength=180)
        self.status.pack(side='left', fill='x', expand=True)
        self.stop = self.panel.button(self.running, '停止打工', lambda: self.act(self.app.jobs.stop()))
        self.stop.pack(side='right')
        self.cells = tk.Frame(body, bg=body['bg'])
        self.cells.pack(fill='x')
        self.buttons, self.icons = {}, {}
        for key, place in zip(JOBS, self.grid(self.cells, len(JOBS))):
            button = self.panel.button(self.cells, '', lambda k=key: self.act(self.app.jobs.start(k)), justify='left',
                                       anchor='w')
            icon = art.picture('ui/jobs/'+key, JOB_ICON, 'center')
            if icon is not None:
                self.icons[key] = ImageTk.PhotoImage(icon, master=body)
                button.configure(image=self.icons[key], compound='left')
            button.grid(**place)
            self.buttons[key] = button

    def update(self):
        app = self.app
        run = app.jobs.run
        if run and not self.running.winfo_manager():
            self.running.pack(fill='x', pady=(0, 6), before=self.cells)
        elif not run:
            self.running.pack_forget()
        if run:
            self.status.configure(text=app.jobs.status())
        for key, button in self.buttons.items():
            job = JOBS[key]
            locked = job_lock(app.state, key)
            pay = effect_text({k: v for k, v in job['per_minute'].items()})
            button.configure(text=f'{job["label"]} · {job["minutes"]} 分钟\n{locked or "每分钟 "+pay}',
                             state='disabled' if locked or run or app.paused or app.action else 'normal')

    def hint(self):
        return '只在你用电脑时计时，离开 5 分钟她会打盹，打工也跟着暂停；做完才有完成奖励'


PAGES = {'jobs': ('打工', JobsPage)}

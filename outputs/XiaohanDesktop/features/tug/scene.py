"""Tug of war: space on the green beat pulls the rope, held through her big pulls; best of three rounds.

A finished match can be played again at once. The match's rewards follow its result, as long as the toy is not
cooling down; while it is, the match is played for fun and says so.
"""
import random
import time

from PIL import Image, ImageTk

from core.graph import AGE_SCALE, GRAPHS
from core.rules import ACTIONS
from features.minigames import tiers
from features.minigames.host import Host, HostArt
from features.tug.tug_game import TugMatch, strength_for
from features.tug.tug_view import POSE_STEPS, TUG_EXIT, TUG_RETRY, TUG_SIZE, draw_tug, toy_tip, tug_pose

VALUE_NAMES = {'mood': '心情', 'bond': '亲密', 'energy': '体力', 'food': '饱腹', 'water': '水分'}


class TugScene:
    def __init__(self, pet):
        self.pet = pet
        self.match = None
        self.frames = {}
        self.host = self.host_art = None
        self.reward = ''

    @property
    def round(self):
        return None if self.match is None else self.match.round

    def new_match(self):
        state = self.pet.state
        self.match = TugMatch(ACTIONS['toy']['duration'], strength_for(state.stage, state.values['mood']),
                              random.Random())
        self.reward = ''

    def open(self, now):
        pet = self.pet
        pet.hide_tools()
        pet.close_more()
        pet.drag = pet.pressed_control = None
        origin = (pet.root.winfo_x(), pet.root.winfo_y())
        self.new_match()
        self.host = Host(pet.state.companion) if pet.state.companion != 'burger' else None
        if self.host_art is None:
            self.host_art = HostArt(pet.root, pet.images)
        pet.action, pet.action_started = 'toy', now
        pet.scenes.push('tug', TUG_SIZE, back=origin)
        pet.resize_window(origin)
        pet.render(now)
        pet.desktop.focus_force()

    def retry(self):
        self.new_match()

    def close(self):
        pet = self.pet
        completed = self.match.result in ('player', 'dog', 'tie')
        pet.stop_gesture()
        self.match = None
        self.host = None
        pet.action = None
        pet.scene_controls = {}
        pet.pressed_control = None
        pet.resize_window(pet.scenes.pop('tug').back)
        pet.say('小汉玩得很开心' if completed else '小汉把玩具收好啦')

    def space(self):
        match = self.match
        if match.result is not None:
            self.new_match()
            return
        if match.round.result is not None:
            match.next_round()
        match.round.strike(time.monotonic())
        self.cue()

    def space_released(self):
        if self.match is not None and self.match.result is None:
            self.match.round.release(time.monotonic())

    def cue(self, extra=()):
        events = self.match.round.events + list(extra)
        self.match.round.events = []
        if events:
            self.pet.sounds.play_events(events)
            if self.host is not None:
                self.host.react(events, time.monotonic())

    def tick(self, now):
        pet = self.pet
        if pet.paused or self.match.result is not None:
            return
        if not self.match.round.advance(now):
            self.cue()
            return
        pet.stop_gesture()
        decided = self.match.round_over()
        result = self.match.result if decided else self.match.round.result
        self.cue(['win'] if result == 'player' else ['lose'] if result == 'dog' else [])
        if decided and self.match.result != 'idle':
            self.finish()

    def finish(self):
        state = self.pet.state
        error = state.check('toy', time.time())
        if error:
            self.reward = '这场不加奖励：'+error
        else:
            state.finish('toy', time.time(), already_started=True)
            self.reward = ' · '.join(f'{VALUE_NAMES[k]} {v:+g}' for k, v in ACTIONS['toy']['effects'].items())
        self.pet.save()

    def render(self):
        pet = self.pet
        outfit, stage = pet.state.outfit, pet.state.stage
        name = GRAPHS.frame(outfit, stage, 'play', 0)
        size = round(218*AGE_SCALE[stage])
        round_ = self.match.round
        level = round(max(-1., min(1., round_.lean))*POSE_STEPS)
        for step in (0, level):
            if (name, step) not in self.frames:
                art = tug_pose(pet.images[name], step/POSE_STEPS)
                tip = toy_tip(art)
                sprite = art.resize((size, size), Image.Resampling.LANCZOS)
                self.frames[name, step] = ImageTk.PhotoImage(sprite, master=pet.root), tip
        sprite, tip = self.frames[name, level]
        rest_tip = self.frames[name, 0][1]
        summary = tiers.summary('toy', self.match.score) if self.match.result not in (None, 'idle') else ''
        draw_tug(pet.desktop, sprite, size, tip, rest_tip, self.match, pet.paused, summary=summary,
                 reward=self.reward, host=self.host, host_art=self.host_art, state=pet.state, now=time.monotonic())
        pet.scene_controls = {'leave_tug': TUG_EXIT}
        if self.match.result is not None:
            pet.scene_controls['retry_tug'] = TUG_RETRY

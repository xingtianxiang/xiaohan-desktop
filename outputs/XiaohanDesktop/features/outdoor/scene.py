"""Outings: the picker cards, switching between the desktop, the park and the snow garden, and the walk clock."""
from features.outdoor.trip_view import TripPicker

# One tick of walking never advances more than this, so a stalled window does not teleport her.
MAX_WALK_STEP = .25


class Outing:
    def __init__(self, pet):
        self.pet = pet
        self.picker = None
        self.walk_clock = 0.
        # Seconds already walked when care or a throw interrupted the walk; it resumes from there afterwards.
        self.walk_resume = None

    def go(self, scene, walk=True):
        """scene is 'park' or 'snow', or None for the desktop. Unfinished walks and throws end without reward."""
        pet = self.pet
        if scene and pet.action not in (None, 'walk', 'ball'):
            pet.say('等这次互动结束，再一起出门吧')
            return False
        if scene and pet.jobs.block():
            pet.say(pet.jobs.block())
            return False
        if pet.tug is not None:
            pet.tug_scene.close()
        pet.hide_tools()
        pet.scene_controls = {}
        pet.pressed_control = None
        pet.fetch.cancel_charge()
        self.walk_resume = None
        if pet.action in ('walk', 'ball'):
            pet.cancel_action()
        self.walk_clock = 0.
        pet.scenes.go('outdoor' if scene else 'desktop')
        if scene:
            pet.state.scene = scene
        pet.resize_window()
        pet.place_toolbar()
        pet.save()
        pet.say('一起去走走吧' if scene else '回到你身边啦')
        if scene and walk:
            pet.start_action('walk')

    def pick(self):
        pet = self.pet
        if self.picker:
            self.picker.win.lift()
            return
        pet.fetch.cancel_charge()
        pet.hide_tools()
        pet.close_more()
        self.picker = TripPicker(pet)

    def close_picker(self):
        if self.picker:
            self.picker.win.destroy()
            self.picker = None

    def resume_walk(self, now):
        pet = self.pet
        if self.walk_resume is not None:
            pet.action = 'walk'
            pet.action_started = now-self.walk_resume
            self.walk_resume = None

    def tick(self, dt):
        pet = self.pet
        waiting = pet.fetch_mode and pet.action is None and not pet.state.low_needs()
        if not pet.paused and pet.outdoor and (pet.action == 'walk' or waiting):
            self.walk_clock += min(max(dt, 0), MAX_WALK_STEP)

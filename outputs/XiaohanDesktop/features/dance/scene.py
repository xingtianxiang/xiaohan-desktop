"""The window becomes a small stage and plays the dance clip with its sound; it cannot be dragged meanwhile."""
from features.dance.dance import STAGE_SIZE, STOP_BUTTON, DanceVideo
from features.outdoor.trip_view import draw_scene_button
from shell.compositor import canvas_image


class DanceScene:
    def __init__(self, pet, clip, sound):
        self.pet = pet
        self.video = DanceVideo(clip, sound)
        self.photo = None

    def start(self):
        pet = self.pet
        pet.close_more()
        pet.hide_tools()
        pet.open_stage('stage', STAGE_SIZE)
        self.video.play(pet.state.sound)

    def stop(self):
        self.video.stop()
        self.pet.close_stage('stage')

    def end(self):
        """Pausing, hiding or quitting cuts a dance short without a message."""
        if self.pet.action == 'dance':
            self.stop()
            self.pet.action = None

    def render(self, elapsed):
        pet = self.pet
        self.photo = canvas_image(self.video.frame(elapsed), pet.root, 'dance_stage')
        pet.desktop.create_image(0, 0, image=self.photo, anchor='nw', tags='dance_stage')
        # The stop button only covers the clip while the cursor is over the stage.
        px, py = pet.pointer()
        if 0 <= px-pet.root.winfo_rootx() < pet.width and 0 <= py-pet.root.winfo_rooty() < pet.height:
            draw_scene_button(pet.desktop, STOP_BUTTON, '× 停止', 'dance_stop')
            pet.scene_controls['stop_dance'] = STOP_BUTTON
        pet.hit = None

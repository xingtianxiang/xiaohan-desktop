"""Mini games in a 420x330 scene bottom-centred where she stood; a scored round may earn the game's reward
and a few bone coins."""
import time

from core.economy import earn, game_coins
from core.rules import ACTIONS
from features.minigames import tiers
from features.minigames.game_view import GameArt, catch_geometry, draw_game, hurdle_half_width
from features.minigames.host import Host
from features.minigames.minigames import GAME_SIZE, CatchGame, HurdleGame, MemoryGame, ShellGame

VALUE_NAMES = {'mood': '心情', 'bond': '亲密', 'energy': '体力', 'food': '饱腹', 'water': '水分'}


class GameScene:
    def __init__(self, pet):
        self.pet = pet
        self.game = self.key = self.result = self.art = self.host = None

    def open(self, key):
        pet = self.pet
        if pet.paused:
            pet.say('已暂停，请先继续陪伴')
            return False
        if pet.action or pet.tug is not None:
            pet.say('等这次互动结束再来吧')
            return False
        if pet.outdoor or pet.fetch_mode:
            pet.say('回到桌面再玩小游戏吧')
            return False
        error = pet.jobs.block() or pet.state.play_block()
        if error:
            pet.say(error)
            return False
        pet.close_more()
        pet.hide_tools()
        pet.drag = pet.pressed_control = None
        if self.art is None:
            self.art = GameArt(pet.root, pet.images, pet.outdoor_renderer)
        now = time.monotonic()
        self.key, self.game, self.result = key, self.new(key), None
        # A cat partner hosts 汉堡's games from the side (features/minigames/host.py).
        self.host = Host(pet.state.companion) if pet.state.companion != 'burger' else None
        pet.action, pet.action_started = key, now
        pet.open_stage('game', GAME_SIZE)
        pet.render(now)
        pet.desktop.focus_force()
        return True

    def new(self, key):
        stage = self.pet.state.stage
        if key == 'catch':
            return CatchGame(*catch_geometry(stage))
        if key == 'hurdle':
            return HurdleGame(hurdle_half_width(stage))
        return ShellGame() if key == 'shell' else MemoryGame()

    def retry(self):
        error = self.pet.state.play_block()
        if error:
            self.close()
            self.pet.say(error)
            return
        self.game, self.result = self.new(self.key), None

    def score(self):
        state = self.pet.state
        key, score = self.key, self.game.score
        before = tiers.reached(key, state.best_scores.get(key, 0))
        record = score > 0 and state.record_score(key, score)
        after = tiers.reached(key, state.best_scores.get(key, 0))
        reward = '这局没有得分，再试一次吧'
        if score > 0:
            error = state.check(key, time.time())
            if error:
                reward = '这局不加奖励：'+error
            else:
                state.finish(key, time.time(), already_started=True)
                coins = game_coins(key, score)
                earn(state, coins)
                reward = ' · '.join([f'{VALUE_NAMES[k]} {v:+g}' for k, v in ACTIONS[key]['effects'].items()]
                                    + [f'骨头币 +{coins}'])
        note = {'time': '时间到', 'hearts': '心用完了'}.get(getattr(self.game, 'ended_by', None), '')
        self.result = dict(score=score, record=record, reward=reward, note=note)
        # Only good news gets a sound here; the miss that ended the round has just played its own.
        if after is not None and after != before:
            self.pet.sounds.play('tier')
        elif record:
            self.pet.sounds.play('record')
        self.pet.save()

    def close(self):
        pet = self.pet
        pet.clear_space()
        self.game = self.key = self.result = None
        pet.action = None
        pet.scene_controls = {}
        pet.pressed_control = None
        self.host = None
        pet.close_stage('game')
        pet.say('下次再一起玩')

    def space(self):
        if self.game.over:
            self.retry()
        else:
            self.game.press()
            self.cue()

    def space_released(self):
        self.game.release()

    def sniff(self):
        self.game.arm_sniff()

    def tick(self, dt):
        pet = self.pet
        if not pet.paused:
            px, py = pet.pointer()
            self.game.advance(min(dt, .05), (px-pet.root.winfo_rootx(), py-pet.root.winfo_rooty()))
            self.cue()
            if self.game.over and self.result is None:
                self.score()

    def cue(self):
        """What happened since the last frame: a sound, and the host's reaction."""
        events = self.game.take_events()
        if events:
            self.pet.sounds.play_events(events)
            if self.host is not None:
                self.host.react(events, time.monotonic())

    def render(self):
        pet = self.pet
        pet.scene_controls = draw_game(pet.desktop, self.art, self.key, self.game, outfit=pet.state.outfit,
                                       stage=pet.state.stage, paused=pet.paused,
                                       best=pet.state.best_scores.get(self.key, 0), result=self.result,
                                       host=self.host, state=pet.state, now=time.monotonic())
        pet.hit = None

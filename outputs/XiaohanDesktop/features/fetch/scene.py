"""Throw and fetch: hold the left button to charge, release to throw; she chases, picks up and carries it back.

The page keeps her current walk going while you charge. Cancelling a throw earns nothing; each ball she brings
back counts, as before. Five balls make a round (features/fetch/round.py): each has a ring on the grass and a
wind, the points add up, and the round ends with a result card and 「再来一局」.
"""
import json
import time
from pathlib import Path

from core.graph import AGE_SCALE, AGES, FETCH_POSES, fetch_asset
from core.rules import ACTIONS
from core.scenes import OUTDOOR_SIZE
from core.state import OUTFITS
from features.fetch.fetch_game import ThrowCharge, fetch_frame, throw_point, walk_position
from features.fetch.round import BALLS, BULL, OBJECTS, RING, FetchRound, wind_text
from features.fetch.throw_controls import draw_round_card, draw_throw_controls
from features.minigames import tiers
from features.minigames.host import Host, HostArt, draw_host
from features.outdoor.trip_view import draw_scene_button

# The throw area sits between the header buttons and the notice line.
THROW_TOP = 37
NOTICE_HEIGHT = 26
LEAVE_BUTTON = (328, 3, 412, 35)
CARE_BUTTON = (264, 3, 322, 35)
RETRY_BUTTON = (160, 214, 260, 246)
LAND_AT = .30  # share of the throw at which the ball is down (fetch_game.fetch_frame)
HOST_SPOT = (40, 296, 66)


class FetchScene:
    def __init__(self, pet, anchors_path):
        self.pet = pet
        self.anchors = json.loads(Path(anchors_path).read_text(encoding='utf-8'))
        for outfit in OUTFITS:
            for stage in range(len(AGES)):
                for pose in FETCH_POSES:
                    if fetch_asset(outfit, stage, pose) not in self.anchors:
                        raise RuntimeError('缺少捡球动作定位数据')
        self.power, self.count = .55, 0
        self.charge = ThrowCharge()
        self.origin = walk_position(0.)
        self.round = None
        self.host = self.host_art = None

    def open(self):
        pet = self.pet
        if pet.paused:
            pet.say('已暂停，请先继续陪伴')
            return False
        if pet.action not in (None, 'walk'):
            pet.say('先结束当前互动，再来扔球吧')
            return False
        if pet.jobs.block():
            pet.say(pet.jobs.block())
            return False
        pet.close_more()
        pet.hide_tools()
        opened_from = pet.scenes.base.kind
        if not pet.outdoor:
            walking_started = pet.action_started if pet.action == 'walk' else None
            pet.outing.go('park', walk=False)
            if walking_started is not None:
                pet.action, pet.action_started = 'walk', walking_started
        pet.scenes.push('fetch', OUTDOOR_SIZE, opened_from=opened_from)
        pet.resize_window()
        pet.notice_until = 0
        self.host = Host(pet.state.companion) if pet.state.companion != 'burger' else None
        if self.host_art is None:
            self.host_art = HostArt(pet.root, pet.images)
        self.new_round()
        return True

    def new_round(self):
        self.round = FetchRound()
        self.mark()

    def mark(self):
        """The ring for the next ball on the grass, under her (features/outdoor/outdoor.py)."""
        renderer = self.pet.outdoor_renderer
        renderer.carry_object = None
        if self.round is None or self.round.over:
            renderer.ground_marks = ()
            return
        x, _, ground, _ = throw_point(1, self.round.target)
        ring, bull = 130*RING+4, 130*BULL+3  # landing x moves 130 px across the whole power range
        renderer.ground_marks = ((x, ground, ring, ring*.34, (255, 240, 190, 70), (226, 160, 64, 210)),
                                 (x, ground, bull, bull*.4, (232, 118, 84, 150), (186, 78, 50, 230)))

    def close(self):
        pet = self.pet
        self.round = None
        self.host = None
        self.mark()
        if pet.scenes.find('fetch').opened_from == 'desktop':
            pet.outing.go(None)
            return
        self.cancel_charge()
        pet.scenes.pop('fetch')
        if pet.action == 'ball':
            pet.cancel_action()
        if pet.action in (None, 'walk'):
            pet.say('接着散步吧' if pet.action == 'walk' else '在这里歇一会儿吧')

    def begin_charge(self):
        pet = self.pet
        pet.drag = None
        if not pet.fetch_mode or pet.paused or pet.action not in (None, 'walk') or self.round and self.round.over:
            return False
        error = pet.state.check('ball', time.time())
        if error:
            pet.say(error)
            return False
        if not self.charge.begin(time.monotonic()):
            return False
        pet.desktop.focus_set()
        pet.desktop.grab_set()
        return True

    def cancel_charge(self):
        pet = self.pet
        self.charge.cancel()
        if pet.root.grab_current() == pet.desktop:
            pet.desktop.grab_release()

    def throw(self, power):
        pet = self.pet
        if not pet.fetch_mode or pet.paused or pet.action not in (None, 'walk'):
            return False
        error = pet.state.check('ball', time.time())
        if error:
            pet.say(error)
            return False
        now = time.monotonic()
        pet.outing.walk_resume = now-pet.action_started if pet.action == 'walk' else None
        self.origin = walk_position(pet.outing.walk_clock)
        power = min(1., max(0., power))
        wind = wind_text(self.round.wind) if self.round else ''
        # The wind carries the ball further or holds it back; the flight and the landing use what it ends up with.
        self.power = self.round.throw(power) if self.round else power
        pet.outdoor_renderer.carry_object = self.round.carry if self.round else None
        pet.action, pet.action_started = 'ball', now
        pet.say(f'看球，力度 {round(power*100)}%' + (f' · {wind}' if wind and wind != '无风' else ''))
        pet.sounds.play('throw')
        return True

    def current(self, now):
        pet = self.pet
        if pet.paused:
            now = pet.pause_started
        elapsed = now-pet.action_started
        if self.round and self.round.in_air and elapsed/ACTIONS['ball']['duration'] >= LAND_AT:
            points = self.round.land()
            pet.say({3: '正中靶心 +3', 1: '进圈了 +1'}.get(points, '没进圈'), 3)
            pet.sounds.play('ring' if points else 'land')
            if self.host is not None:
                self.host.react(['ring' if points else 'miss'], now)
        outfit, stage = pet.state.outfit, pet.state.stage
        anchors = {pose: self.anchors[fetch_asset(outfit, stage, pose)] for pose in FETCH_POSES}
        size = round(174*AGE_SCALE[stage])
        sample = fetch_frame(elapsed/ACTIONS['ball']['duration'], self.power, size, anchors, self.origin)
        return sample, size

    def in_throw_area(self, x, y):
        return 0 <= x < self.pet.width and THROW_TOP <= y < self.pet.height-NOTICE_HEIGHT

    def press(self, event):
        """Pressing inside the throw area starts charging (or is swallowed when charging is refused)."""
        pet = self.pet
        if pet.fetch_mode and THROW_TOP <= event.y < pet.height-NOTICE_HEIGHT:
            self.begin_charge()
            return True
        return False

    def release(self, event):
        pet = self.pet
        if self.charge.started is None:
            return False
        power = self.charge.release(time.monotonic())
        self.cancel_charge()
        if pet.fetch_mode and self.in_throw_area(event.x, event.y):
            self.throw(power)
        else:
            pet.say('这球先不扔，重新蓄力吧')
        return True

    def escape(self):
        """Esc first drops a charge, then leaves the page."""
        if self.charge.started is not None:
            self.cancel_charge()
            self.pet.say('已取消蓄力')
            return True
        if self.pet.fetch_mode:
            self.close()
            return True
        return False

    def finished(self):
        pet = self.pet
        self.count += 1
        carried = self.round.carry if self.round else None
        if self.round:
            self.round.back()
            self.mark()
        # Something else brought back is told with the ball's number; an urgent need still follows it.
        said = f'第 {self.count} 球：{OBJECTS[carried]}' if carried else f'第 {self.count} 球带回来了'
        if pet.state.urgent_needs():
            pet.say(said+'。'+pet.state.check('ball', time.time()), 5)
        else:
            pet.say(said if carried else said+'，再来一球吧', 5)
        if carried:
            pet.sounds.play('object')
        if self.round and self.round.over:
            pet.sounds.play('tier' if tiers.reached('ball', self.round.score) is not None else 'win')
        elif not carried:
            pet.sounds.play('return')

    def draw_controls(self, canvas, now):
        """Power bar, header buttons and count; returns (charging, why a throw is refused) for the notice line."""
        pet = self.pet
        charging = self.charge.started is not None
        power = self.charge.power(now) if charging else self.power if pet.action else 0.
        error = '陪伴已暂停' if pet.paused else pet.state.check('ball', time.time())
        if self.host is not None:
            x, feet, size = HOST_SPOT
            draw_host(canvas, self.host_art, pet.state, self.host, now, x, feet, size)
        status = wind = None
        if self.round:
            ball = min(BALLS, self.round.thrown+(0 if self.round.in_air or pet.action == 'ball' else 1))
            status = f'第 {ball}/{BALLS} 球 · {self.round.score} 分'
            wind = wind_text(self.round.wind) if not self.round.over else None
        draw_throw_controls(canvas, power, charging, pet.action not in (None, 'walk'), error, self.count, status, wind,
                            self.round.wind if self.round else 0.)
        if self.round and self.round.over:
            draw_round_card(canvas, self.round.score, tiers.summary('ball', self.round.score), RETRY_BUTTON)
            pet.scene_controls['retry_fetch'] = RETRY_BUTTON
        scene = pet.state.scene
        back_label = (('‹  回雪地' if scene == 'snow' else '‹  回公园')
                      if pet.scenes.find('fetch').opened_from == 'outdoor' else '‹  回桌面')
        pet.scene_controls['leave_fetch'] = LEAVE_BUTTON
        draw_scene_button(canvas, LEAVE_BUTTON, back_label, 'close_scene')
        if not pet.paused and pet.action in (None, 'walk'):
            pet.scene_controls['care'] = CARE_BUTTON
            draw_scene_button(canvas, CARE_BUTTON, '照顾', 'trip_care')
        return charging, error

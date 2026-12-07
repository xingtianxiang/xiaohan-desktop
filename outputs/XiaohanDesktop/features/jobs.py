"""Paid work: she works beside you while you use the computer and is paid minute by minute in bone coins.

A shift only counts while you are at the computer, pauses for care and naps, and ends early, keeping what she
has earned, when a need becomes urgent. It is not saved; quitting ends the shift with the pay already received.
"""
import time

from core.economy import JOBS, JobRun, effect_text, job_lock

# Flashes of the camera during the modelling job.
FLASH_EVERY, FLASH_SECONDS = 3., .18


class JobFeature:
    def __init__(self, pet):
        self.pet = pet
        self.run = None
        self.waiting = False

    @property
    def graph(self):
        return self.run.job['graph'] if self.run else None

    def block(self):
        """Why something else cannot start during a shift, or ''."""
        return '先停下打工，再一起玩吧' if self.run else ''

    def start(self, key):
        pet = self.pet
        if pet.paused:
            pet.say('已暂停，请先继续陪伴')
            return False
        if self.run:
            pet.say('她已经在打工了')
            return False
        if pet.action or pet.tug is not None or pet.game is not None or pet.outdoor:
            pet.say('先结束当前互动，回到桌面再去打工吧')
            return False
        locked = job_lock(pet.state, key)
        if locked:
            pet.say(f'{JOBS[key]["label"]}要{locked}')
            return False
        error = pet.state.play_block()
        if error:
            pet.say(error)
            return False
        self.run = JobRun(key)
        pet.hide_tools()
        pet.say(f'开始{JOBS[key]["label"]}，你用电脑时她就在旁边干活', 6)
        return True

    def stop(self, message=None):
        if not self.run:
            return False
        run, self.run = self.run, None
        pet = self.pet
        pet.say(message or f'{run.job["label"]}先到这里，已赚 {self.earned_text(run)}', 6)
        pet.save()
        return True

    @staticmethod
    def earned_text(run):
        parts = []
        if 'coins' in run.job['per_minute'] or run.paid['coins']:
            parts.append(f'{int(run.paid["coins"])} 枚骨头币')
        others = {k: round(v, 1) for k, v in run.paid.items() if k != 'coins' and v}
        if others:
            parts.append(effect_text(others))
        return '、'.join(parts) or '0 枚骨头币'

    def tick(self, dt, user_active):
        pet, run = self.pet, self.run
        if run is None:
            return
        counting = user_active or run.job['count_idle']
        self.waiting = not counting
        if pet.paused or not counting or pet.napping or pet.action not in (None, 'pet'):
            return
        result = run.advance(pet.state, dt)
        if result == 'done':
            self.stop(f'{run.job["label"]}完成啦，一共 {self.earned_text(run)}，含完成奖励')
        elif result == 'tired':
            self.stop(f'她撑不住了，{run.job["label"]}先停下，已赚 {self.earned_text(run)}。'+pet.state.play_block())

    def status(self):
        run = self.run
        minutes, seconds = divmod(int(run.remaining), 60)
        text = f'{run.job["label"]} · 剩 {minutes}:{seconds:02d} · 已赚 {self.earned_text(run)}'
        return text+(' · 等你回来' if self.waiting else '')

    def flash(self, now=None):
        """Whether the camera is flashing right now (modelling job only)."""
        if self.graph != 'idle':
            return False
        now = time.monotonic() if now is None else now
        return now % FLASH_EVERY < FLASH_SECONDS

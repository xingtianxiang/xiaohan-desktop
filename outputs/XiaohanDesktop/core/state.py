"""Local care state and save file. Actions award effects only after their animation completes."""
import json
import math
import os
import stat
import time
from pathlib import Path

from core.rules import ACTIONS, MINI_GAMES
from core.story_progress import memories_done, publish_pet

# Growth: small, then big after 20 hours of company and bond 20 (docs/redesign-vpet.md, user 2026-12-06). With the
# story gates on, big also waits for the client's memory chapters C0 to C6 (core/story_progress.py).
STAGES = ((0, 0, '小体型'), (20*3600, 20, '大体型'))
BIG = 1
CURSOR_SIZES = (32, 48, 64)
DEFAULT_CURSOR_SIZE = 48
# Saves before version 4 had three stages: puppy, teen and adult. Teen and adult both earned the big form.
OLD_STAGES = {0: 0, 1: BIG, 2: BIG}
OUTFITS = {'blue': '蓝色胸背', 'red': '红色领巾', 'yellow': '暖黄背心'}
SCENES = {'home': '温暖小屋', 'park': '阳光公园', 'snow': '雪地花园'}
# Shared game thresholds for need animations, meter colors and play guards.
NEED_LOW = 25
NEED_CRITICAL = 12
TOILET_REMIND_SECONDS = 2*3600
TOILET_URGENT_SECONDS = 3*3600
TOILET_FULL_SECONDS = 4*3600
TOILET_MIN_INTERVAL = 30*60
NEEDS = {
    'water': ('thirsty','喝水'),
    'food': ('hungry','吃饭'),
    'energy': ('tired','休息'),
    'toilet': ('potty','上厕所'),
}
NEED_ACTIONS = {'food': 'feed', 'water': 'water', 'energy': 'sleep', 'toilet': 'toilet'}
# Antivirus and file indexers briefly open new files without delete sharing.
SAVE_REPLACE_ATTEMPTS = 3
SAVE_RETRY_SECONDS = .1
# Energy per hour: she tires slowly while busy, recovers while left in peace, and faster while
# napping, which she does once the computer has had no input for NAP_AFTER_SECONDS.
ENERGY_HOURLY = {'busy': -1, 'rest': 10, 'nap': 40}
NAP_AFTER_SECONDS = 300
COMPANIONS = {'burger': '汉堡', 'tutu': '图图', 'black': '小黑', 'white': '小白'}
INITIAL_VALUES = dict(food=65., water=65., energy=80., mood=75., bond=10.)
SAVE_VERSION = 4
FULL = 95
FULL_MESSAGES = {'food': '已经吃饱啦，稍后再喂吧', 'water': '现在不渴，水碗已经备好啦', 'energy': '现在精神很好，陪她玩一会儿吧'}

def make_writable(path):
    """Clear the Windows read-only flag that WeChat puts on files in its received-file folder.

    os.replace onto a read-only target fails with WinError 5 even when the folder is writable.
    """
    if os.name == 'nt' and path.exists() and not os.access(path, os.W_OK):
        path.chmod(stat.S_IREAD | stat.S_IWRITE)


class PetState:
    def __init__(self):
        self.values = INITIAL_VALUES.copy()
        self.resting_companions = {}
        self.companion_seconds = 0.
        self.toilet_seconds = 0.
        self.stage = 0
        self.unlocked_stage = 0
        self.companion = 'burger'
        self.outfit = 'blue'
        self.scene = 'home'
        self.window_position = None
        self.system_burger_cursor = False
        self.cursor_size = DEFAULT_CURSOR_SIZE
        self.keyboard_enabled = True
        self.flames = True
        self.break_reminders = True
        self.update_checks = True
        self.mouse_follow = True
        self.key_bubbles = True
        # Game cues and the dance soundtrack (features/sound.py). Saves from before it default to on.
        self.sound = True
        self.best_scores = {}
        self.cooldowns = {}
        self.completed = 0
        self.created = time.time()
        self.coins = 0
        self.coin_stats = {'earned': 0, 'spent': 0}
        self.starter_gift = False
        self.story_imported = True
        # Not saved: whether the story lets her grow big, refreshed from story.xml on load and on every save.
        self._memories_done = True

    @property
    def can_dance(self):
        return self.companion == 'burger'

    def change_companion(self, who):
        if who == self.companion:
            return
        if who not in COMPANIONS:
            raise ValueError('没有这个伙伴')
        self.resting_companions[self.companion] = dict(values=self.values, cooldowns=self.cooldowns,
                                                       toilet_seconds=self.toilet_seconds)
        saved = self.resting_companions.pop(who, {})
        self.values = saved.get('values', INITIAL_VALUES.copy())
        self.cooldowns = saved.get('cooldowns', {})
        self.toilet_seconds = saved.get('toilet_seconds', 0.)
        self.companion = who

    def tick(self, seconds, active, rest='busy'):
        """rest is 'busy' during play and walks, 'rest' when she is left in peace, 'nap' while she naps."""
        seconds = min(max(seconds, 0), 10)
        self.toilet_seconds=min(TOILET_FULL_SECONDS,self.toilet_seconds+seconds)
        if active:
            self.companion_seconds += seconds
        for key, hourly in [('food', 3), ('water', 4), ('mood', .5)]:
            self.values[key] = max(0, self.values[key] - seconds * hourly / 3600)
        self.values['energy'] = min(100, max(0, self.values['energy'] + seconds * ENERGY_HOURLY[rest] / 3600))
        self.promote()

    def promote(self):
        for i, (seconds, bond, _) in enumerate(STAGES):
            if self.companion_seconds >= seconds and self.values['bond'] >= bond and (i < BIG or self._memories_done):
                self.unlocked_stage = max(self.unlocked_stage, i)

    def select_stage(self, stage):
        if type(stage) is not int or stage not in range(len(STAGES)):
            return '没有这个成长形态'
        if stage > self.unlocked_stage:
            return '这个形态还没有解锁'
        self.stage = stage
        return ''

    def growth_progress(self):
        if self.unlocked_stage == len(STAGES)-1:
            return '全部已解锁，选择你想陪伴的模样'
        seconds,bond,title=STAGES[self.unlocked_stage+1]
        minutes=math.ceil(max(0,seconds-self.companion_seconds)/60)
        hours,minutes=divmod(minutes,60)
        remaining=[]
        if hours or minutes:remaining.append(f'陪伴 {hours}小时{minutes:02d}分')
        if self.values['bond']<bond:remaining.append(f'亲密 {math.ceil(bond-self.values["bond"])}')
        if not self._memories_done:remaining.append('在客户端走完回忆篇')
        return title+'还差：'+' · '.join(remaining)

    def growth_fraction(self):
        if self.unlocked_stage==len(STAGES)-1:return 1.
        start=STAGES[self.unlocked_stage][0]
        end=STAGES[self.unlocked_stage+1][0]
        return min(1.,max(0.,(self.companion_seconds-start)/(end-start)))

    def need_level(self,key):
        if key!='toilet':return self.values[key]
        points=((0,100),(TOILET_REMIND_SECONDS,NEED_LOW),(TOILET_URGENT_SECONDS,NEED_CRITICAL),(TOILET_FULL_SECONDS,0))
        for (start,high),(end,low) in zip(points,points[1:]):
            if self.toilet_seconds<=end:
                return high-(high-low)*(self.toilet_seconds-start)/(end-start)
        return 0.

    def low_needs(self):
        return tuple(sorted((key for key in NEEDS if self.need_level(key)<NEED_LOW or key=='toilet' and self.toilet_seconds>=TOILET_REMIND_SECONDS),key=self.need_level))

    def urgent_needs(self):
        return tuple(key for key in self.low_needs() if self.need_level(key)<NEED_CRITICAL or key=='toilet' and self.toilet_seconds>=TOILET_URGENT_SECONDS)

    def need_text(self):
        needs=self.low_needs()
        if not needs:return ''
        if needs==('toilet',):
            return '憋得好急，带我上厕所吧' if self.urgent_needs() else '想上厕所啦，带我去一下吧'
        prefix='急需' if self.urgent_needs() else '我需要'
        return prefix+'、'.join(NEEDS[key][1] for key in needs)

    def check(self, action, now, *, effects=None):
        """effects is what a bought item or a cooked dish gives; it skips the action's cooldown and is refused
        only when the value it mostly fills is already full."""
        if action not in ACTIONS:
            return '没有这个互动'
        if action == 'dance' and not self.can_dance:
            return '目前只有汉堡会跳舞'
        if effects is not None:
            filled = [key for key in FULL_MESSAGES if effects.get(key, 0) > 0]
            main = max(filled, key=lambda key: effects[key], default=None)
            return FULL_MESSAGES[main] if main and self.values[main] >= FULL else ''
        remaining = ACTIONS[action]['cooldown'] - (now - self.cooldowns.get(action, -1e20))
        if ACTIONS[action]['cooldown'] and remaining > 0:
            return f'让她缓一缓，{math.ceil(remaining)} 秒后再来'
        if action in ('feed', 'snack') and self.values['food'] >= FULL:
            return FULL_MESSAGES['food']
        if action == 'water' and self.values['water'] >= FULL:
            return FULL_MESSAGES['water']
        if action == 'toilet' and self.toilet_seconds<TOILET_MIN_INTERVAL:
            return '暂时还不需要上厕所，等一会儿吧'
        if action in ('walk', 'ball', 'toy', *MINI_GAMES):
            error=self.play_block()
            if error:
                return error
        if action == 'sleep' and self.values['energy'] >= 98:
            return '现在精神很好，陪她玩一会儿吧'
        return ''

    def play_block(self):
        urgent=self.urgent_needs()
        return '先'+NEEDS[urgent[0]][1]+'，再一起玩吧' if urgent else ''

    def record_score(self, game, score):
        """Keeps the best score per game; True when this score beats the record."""
        if score <= self.best_scores.get(game, 0):
            return False
        self.best_scores[game] = score
        return True

    def finish(self, action, now, *, already_started=False, effects=None):
        """effects replaces the action's own reward for items and dishes, which leave its cooldown alone."""
        if not already_started:
            error = self.check(action, now, effects=effects)
            if error:
                return error
        self.apply(ACTIONS[action]['effects'] if effects is None else effects)
        if action=='toilet':self.toilet_seconds=0.
        if effects is None:
            self.cooldowns[action] = now
        self.completed += 1
        self.promote()
        return ''

    def apply(self, effects):
        for key, value in effects.items():
            self.values[key] = min(100, max(0, self.values[key] + value))

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        publish_pet(self, BIG)
        payload = {'version': SAVE_VERSION, **{key: value for key, value in self.__dict__.items() if not key.startswith('_')}}
        temp = path.with_suffix('.tmp')
        make_writable(temp)
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        for attempt in range(SAVE_REPLACE_ATTEMPTS):
            make_writable(path)
            try:
                temp.replace(path)
                return
            except PermissionError:
                if attempt == SAVE_REPLACE_ATTEMPTS-1:
                    raise
                time.sleep(SAVE_RETRY_SECONDS)

    @classmethod
    def load(cls, path):
        state = cls()
        if not Path(path).exists():
            state._memories_done = memories_done()
            publish_pet(state, BIG)
            return state
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('values'), dict) or not isinstance(data.get('cooldowns'), dict):
            raise ValueError('存档结构不合法')
        if data.get('version') not in (1, 2, 3, SAVE_VERSION):
            raise ValueError('不支持的存档版本')
        def number(value, low, high):
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError('存档数值不合法')
            return value
        state.values = {key: number(data['values'][key], 0, 100) for key in state.values}
        state.companion_seconds = number(data['companion_seconds'], 0, 1e12)
        state.toilet_seconds = number(data.get('toilet_seconds',0.),0,TOILET_FULL_SECONDS)
        stages = range(len(STAGES)) if data['version'] >= 4 else OLD_STAGES
        state.stage = data['stage']
        if type(state.stage) is not int or state.stage not in stages:
            raise ValueError('成长阶段不合法')
        # Legacy saves used stage for both appearance and earned growth.
        state.unlocked_stage = data.get('unlocked_stage', state.stage)
        if type(state.unlocked_stage) is not int or state.unlocked_stage not in stages or state.stage>state.unlocked_stage:
            raise ValueError('已解锁阶段不合法')
        if data['version'] < 4:
            # Growth already earned is kept, story or not (docs/redesign-vpet.md, user 2026-12-06).
            state.stage, state.unlocked_stage = OLD_STAGES[state.stage], OLD_STAGES[state.unlocked_stage]
        state.outfit, state.scene = data['outfit'], data['scene']
        if state.outfit not in OUTFITS or state.scene not in SCENES:
            raise ValueError('装扮或场景不合法')
        state.companion = data.get('companion', 'burger')
        if not isinstance(state.companion, str) or state.companion not in COMPANIONS:
            raise ValueError('桌面伙伴不合法')
        resting = data.get('resting_companions', {})
        if not isinstance(resting, dict):
            raise ValueError('伙伴状态不合法')
        for who, profile in resting.items():
            if who not in COMPANIONS or who == state.companion or not isinstance(profile,dict):
                raise ValueError('休息中的伙伴不合法')
            values, cooldowns = profile.get('values'), profile.get('cooldowns')
            if not isinstance(values,dict) or values.keys() != INITIAL_VALUES.keys() or not isinstance(cooldowns,dict):
                raise ValueError('伙伴照顾记录不合法')
            state.resting_companions[who] = dict(
                values={k:number(v,0,100) for k,v in values.items()},
                cooldowns={k:number(v,0,1e12) for k,v in cooldowns.items() if k in ACTIONS},
                toilet_seconds=number(profile.get('toilet_seconds'),0,TOILET_FULL_SECONDS))
        position = data.get('window_position')
        if isinstance(position,list) and len(position)==2 and all(type(value) is int for value in position):
            state.window_position = tuple(position)
        for key in ('keyboard_enabled', 'flames'):
            if type(data[key]) is not bool:
                raise ValueError('设置不合法')
            setattr(state, key, data[key])
        if type(data.get('break_reminders', True)) is not bool:
            raise ValueError('休息提醒设置不合法')
        state.break_reminders = data.get('break_reminders', True)
        if type(data.get('update_checks', True)) is not bool:
            raise ValueError('检查更新设置不合法')
        state.update_checks = data.get('update_checks', True)
        state.cursor_size = data.get('cursor_size', DEFAULT_CURSOR_SIZE)
        if type(state.cursor_size) is not int or state.cursor_size not in CURSOR_SIZES:
            raise ValueError('汉堡指针大小不合法')
        state.system_burger_cursor = data.get('system_burger_cursor', False)
        if type(state.system_burger_cursor) is not bool:
            raise ValueError('汉堡指针设置不合法')
        if type(data.get('mouse_follow', True)) is not bool:
            raise ValueError('看向鼠标设置不合法')
        state.mouse_follow = data.get('mouse_follow', True)
        if type(data.get('key_bubbles', True)) is not bool:
            raise ValueError('显示按键设置不合法')
        state.key_bubbles = data.get('key_bubbles', True)
        if type(data.get('sound', True)) is not bool:
            raise ValueError('声音设置不合法')
        state.sound = data.get('sound', True)
        scores = data.get('best_scores', {})
        if not isinstance(scores, dict) or any(key not in MINI_GAMES for key in scores):
            raise ValueError('最高分记录不合法')
        state.best_scores = {key: int(number(value, 0, 1e9)) for key, value in scores.items()}
        state.cooldowns = {key: number(value, 0, 1e12) for key, value in data['cooldowns'].items() if key in ACTIONS}
        state.completed = number(data['completed'], 0, 1e12)
        state.created = number(data['created'], 0, 1e12)
        if data['version'] >= 2:
            # Saves from the removed Python client window may still hold its bag, recipe stars, orders, garden and
            # home; the desktop has no use for them, so they are left out on load and not written again.
            state.coins = int(number(data['coins'], 0, 1e9))
            stats = data['coin_stats']
            if not isinstance(stats, dict) or set(stats) != {'earned', 'spent'}:
                raise ValueError('骨头币记录不合法')
            state.coin_stats = {key: int(number(value, 0, 1e12)) for key, value in stats.items()}
            if type(data['starter_gift']) is not bool:
                raise ValueError('新手礼包记录不合法')
            state.starter_gift = data['starter_gift']
        state.story_imported = data.get('story_imported', False)
        if type(state.story_imported) is not bool:
            raise ValueError('主线迁移标记无效')
        state._memories_done = memories_done()
        state.promote()
        publish_pet(state, BIG)
        return state

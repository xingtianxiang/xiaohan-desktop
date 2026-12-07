"""Bone coins on the desktop: paid jobs, mini-game pay and the one-time welcome. Balance lives in content/*.json.

Coins are whole numbers and never go below zero. Jobs pay as they go and add a bonus only when they finish.
Cooking, shopping and the garden belong to the standalone client (outputs/XiaohanClient), which keeps its own save.
"""
import json
import math

from core.paths import CONTENT
from core.rules import VALUE_KEYS
from core.state import NEED_LOW, STAGES

REWARD_KEYS = ('coins', *VALUE_KEYS)


def _read(name):
    return json.loads((CONTENT/name).read_text(encoding='utf-8'))


def _number(value, low=0):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value) and value >= low


def _effects(value, where, keys=VALUE_KEYS):
    if not isinstance(value, dict) or any(k not in keys or not _number(v, -1e9) for k, v in value.items()):
        raise ValueError(f'{where} 的效果不合法')
    return value


def load_jobs(data, where='jobs.json'):
    fields = {'label', 'graph', 'unlock_stage', 'minutes', 'per_minute', 'finish_bonus', 'finish_extra',
              'hourly_cost', 'count_idle'}
    for key, job in data.items():
        if set(job) != fields:
            raise ValueError(f'{where}: {key} 的字段应为 {"、".join(sorted(fields))}')
        if job['unlock_stage'] not in range(len(STAGES)) or not _number(job['minutes'], 1):
            raise ValueError(f'{where}: {key} 的解锁阶段或时长不合法')
        _effects(job['per_minute'], f'{where}: {key}.per_minute', REWARD_KEYS)
        _effects(job['finish_extra'], f'{where}: {key}.finish_extra', REWARD_KEYS)
        _effects(job['hourly_cost'], f'{where}: {key}.hourly_cost')
        if not _number(job['finish_bonus']) or type(job['count_idle']) is not bool:
            raise ValueError(f'{where}: {key} 的完成奖励或计时方式不合法')
    return data


JOBS = load_jobs(_read('jobs.json'))
SETTINGS = _read('economy.json')


def effect_text(effects, names=None):
    names = names or {'food': '饱腹', 'water': '水分', 'energy': '体力', 'mood': '心情', 'bond': '亲密', 'coins': '骨头币'}
    return ' '.join(f'{names[k]}{v:+g}' for k, v in effects.items() if v)


def earn(state, coins):
    if coins > 0:
        state.coins += coins
        state.coin_stats['earned'] += coins


def grant_starter(state):
    """The one-time welcome of a few bone coins."""
    if state.starter_gift:
        return False
    earn(state, SETTINGS['starter']['coins'])
    state.starter_gift = True
    return True


def game_coins(game, score):
    rule = SETTINGS['game_coins']
    if score <= 0:
        return 0
    return max(1, min(rule['max'], int(score // rule['points_per_coin'][game])))


class JobRun:
    """One shift. Time counts only while it is told she is working; pay arrives minute by minute."""

    def __init__(self, key):
        self.key, self.job = key, JOBS[key]
        self.worked = 0.
        self.paid = {k: 0. for k in REWARD_KEYS}
        self.coin_fraction = 0.
        self.bonus = {}
        self.done = False

    @property
    def length(self):
        return self.job['minutes']*60

    @property
    def remaining(self):
        return max(0., self.length-self.worked)

    def efficiency(self, state):
        rule = SETTINGS['jobs']
        low = [key for key in ('food', 'water') if state.values[key] < NEED_LOW]
        factor = rule['low_need_factor']**len(low)
        if not state.low_needs() and state.values['mood'] >= rule['happy_mood']:
            factor *= rule['happy_factor']
        return factor

    def _pay(self, state, rewards, scale):
        for key, amount in rewards.items():
            value = amount*scale
            if key == 'coins':
                self.coin_fraction += value
                whole = int(self.coin_fraction)
                self.coin_fraction -= whole
                earn(state, whole)
                self.paid['coins'] += whole
            else:
                state.apply({key: value})
                self.paid[key] += value

    def advance(self, state, seconds):
        """Work for some seconds; returns 'done', 'tired' (an urgent need stops the shift unpaid) or ''."""
        if self.done:
            return 'done'
        if state.urgent_needs():
            return 'tired'
        seconds = min(max(seconds, 0.), self.remaining)
        if seconds:
            self.worked += seconds
            self._pay(state, self.job['per_minute'], self.efficiency(state)*seconds/60)
            state.apply({key: -hourly*seconds/3600 for key, hourly in self.job['hourly_cost'].items()})
        if state.urgent_needs():
            return 'tired'
        if self.remaining <= 0:
            bonus = {key: round(self.paid[key]*self.job['finish_bonus'], 1) for key in self.job['per_minute']}
            bonus['coins'] = int(bonus.get('coins', 0))
            for key, value in self.job['finish_extra'].items():
                bonus[key] = bonus.get(key, 0)+value
            self._pay(state, {k: v for k, v in bonus.items() if v}, 1)
            self.bonus, self.done = bonus, True
            return 'done'
        return ''


def job_lock(state, key):
    """'' when her growth allows the job, otherwise which stage unlocks it."""
    stage = JOBS[key]['unlock_stage']
    return '' if state.unlocked_stage >= stage else f'{STAGES[stage][2]}解锁'

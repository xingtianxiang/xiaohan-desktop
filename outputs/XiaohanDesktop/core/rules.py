"""Activity balance read from content/activities.json. Effects apply only after an activity completes."""
import json
import math
from pathlib import Path

from core.paths import CONTENT

VALUE_KEYS = ('food', 'water', 'energy', 'mood', 'bond')
FIELDS = ('label', 'duration', 'cooldown', 'pose', 'effects')
# Arcade games end by their own rules, so their duration is unused; rewards follow the cooldown.
MINI_GAMES = ('catch', 'shell', 'hurdle', 'memory')
# Keys the program starts by name; a content file without one of them cannot run.
REQUIRED = ('feed', 'snack', 'water', 'toilet', 'pet', 'toy', *MINI_GAMES, 'ball', 'walk', 'sleep', 'tap', 'dance')


def load_activities(path):
    """Seconds are active companionship, not wall age. Raises ValueError on a malformed file."""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError(f'{path}: 活动表必须是对象')
    missing = [key for key in REQUIRED if key not in data]
    if missing:
        raise ValueError(f'{path}: 缺少活动 {", ".join(missing)}')
    def number(value):
        return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value) and value >= 0
    for key, entry in data.items():
        if not isinstance(entry, dict) or set(entry) != set(FIELDS):
            raise ValueError(f'{path}: 活动 {key} 的字段应为 {", ".join(FIELDS)}')
        if not (isinstance(entry['label'], str) and isinstance(entry['pose'], str)
                and number(entry['duration']) and number(entry['cooldown'])):
            raise ValueError(f'{path}: 活动 {key} 的名称、动作或时长不合法')
        effects = entry['effects']
        if not isinstance(effects, dict) or any(k not in VALUE_KEYS or isinstance(v, bool)
                                                or not isinstance(v, (int, float)) for k, v in effects.items()):
            raise ValueError(f'{path}: 活动 {key} 的效果不合法')
    return data


ACTIONS = load_activities(CONTENT/'activities.json')

"""Bronze, silver and gold for each game, and how far the next one is: the reason to play one more round.

Thresholds were set from work/play_minigames.py: bronze is about where a new player ends a first good round,
silver a regular's good round and gold an expert's. Nothing new is saved; the four arcade games measure from
their best score (PetState.best_scores), tug of war and fetch from the round just played.
"""
TIERS = {
    'catch': (110, 135, 150),
    'shell': (5, 9, 13),
    'hurdle': (100, 250, 600),
    'memory': (3, 6, 9),
    'toy': (22, 29, 34),
    'ball': (5, 9, 12),
}
NAMES = ('铜牌', '银牌', '金牌')
UNITS = {'catch': '分', 'shell': '关', 'hurdle': '米', 'memory': '关', 'toy': '分', 'ball': '分'}


def reached(key, score):
    """The best tier this score earns (0 bronze, 1 silver, 2 gold), or None."""
    passed = [index for index, bar in enumerate(TIERS[key]) if score >= bar]
    return passed[-1] if passed else None


def next_goal(key, score):
    """(tier index, points still missing) for the next tier above this score, or None at gold."""
    for index, bar in enumerate(TIERS[key]):
        if score < bar:
            return index, bar - score
    return None


def summary(key, score):
    """One line for the result card, e.g. 「银牌 · 离金牌还差 12 分」."""
    unit = UNITS[key]
    tier = reached(key, score)
    goal = next_goal(key, score)
    have = NAMES[tier] if tier is not None else '还没有奖牌'
    if goal is None:
        return f'{have} · 三档都拿到了'
    index, missing = goal
    return f'{have} · 离{NAMES[index]}还差 {missing} {unit}'

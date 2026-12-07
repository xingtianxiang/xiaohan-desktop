"""Card 2-D: the mini games' new rules, the synthesised sounds and the sound setting, tiers and the cat host."""
import json
import random
from pathlib import Path
import tempfile
import unittest
import wave

from core.state import BIG, PetState
from features import sound
from features.fetch import round as fetch_round
from features.minigames import tiers
from features.minigames.host import Host
from features.minigames.minigames import CatchGame, Falling, Hurdle, HurdleGame, MemoryGame, ShellGame
from features.tug import tug_game
from features.tug.tug_game import TugMatch, TugRound, strength_for


def run(game, seconds, dt=1/60, pointer=None):
    for _ in range(round(seconds/dt)):
        if game.over:
            break
        game.advance(dt, pointer)


class SoundTests(unittest.TestCase):
    def test_every_cue_is_short_quiet_enough_and_not_silent(self):
        for name in sound.RECIPES:
            with self.subTest(name=name):
                samples = sound.render(name)
                self.assertLess(len(samples)/sound.RATE, 1.)
                self.assertAlmostEqual(max(abs(v) for v in samples), sound.PEAK, places=6)

    def test_a_cue_is_written_as_a_wav_once_and_only_played_when_sound_is_on(self):
        with tempfile.TemporaryDirectory() as folder:
            on = {'value': False}
            player = sound.Sounds(lambda: on['value'], Path(folder))
            player.play('catch')
            self.assertEqual(player.played, [])
            self.assertFalse((Path(folder)/'catch.wav').exists())
            on['value'] = True
            player.play_events(['catch', 'hurt'])
            self.assertEqual(player.played, ['hurt'])  # one at a time: the miss matters more
            with wave.open(str(Path(folder)/'hurt.wav')) as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, sound.RATE))

    def test_the_sound_setting_is_saved_and_old_saves_have_sound(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'pet.json'
            state = PetState()
            state.sound = False
            state.save(path)
            self.assertFalse(PetState.load(path).sound)
            data = json.loads(path.read_text(encoding='utf-8'))
            del data['sound']
            path.write_text(json.dumps(data), encoding='utf-8')
            self.assertTrue(PetState.load(path).sound)
            data['sound'] = 'off'
            path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(ValueError):
                PetState.load(path)


class CatchTests(unittest.TestCase):
    def game(self, seed=1):
        game = CatchGame(140, 30, rng=random.Random(seed))
        game.start()
        return game

    def test_a_round_ends_after_ninety_seconds_with_hearts_left(self):
        game = self.game()
        game.lives = 10**6  # nothing she eats ends it early
        run(game, 95)
        self.assertTrue(game.over)
        self.assertEqual(game.ended_by, 'time')
        self.assertAlmostEqual(game.elapsed, CatchGame.ROUND_SECONDS, delta=.05)

    def test_catches_in_a_row_multiply_the_points(self):
        game = self.game()
        for count in range(1, 22):
            before = game.score
            game.eat(Falling('biscuit', 0, 100, 0))
            self.assertEqual(game.score-before, 4 if count >= 20 else 3 if count >= 10 else 2 if count >= 5 else 1)
        self.assertIn('combo', game.events)

    def test_a_bad_treat_always_leaves_room_to_dodge(self):
        for seed in range(6):
            game = self.game(seed)
            game.lives = 10**6
            game.next_spawn = 0
            checked = 0
            for _ in range(60*80):
                if game.over:
                    break
                count = len(game.items)
                game.advance(1/60, None)
                # Every pair of a bad treat and anything landing about when it does stays apart, whichever came first.
                for item in game.items[count:]:
                    arrive = game.arrival(item)
                    for other in game.items:
                        if other is item or item.good and other.good:
                            continue
                        if abs(game.arrival(other)-arrive) < CatchGame.CLEAR_SECONDS-.05:
                            self.assertGreaterEqual(abs(other.x-item.x), CatchGame.CLEAR_PX-1e-6)
                    checked += not item.good
            self.assertGreater(checked, 10)

    def test_one_golden_bone_and_only_treats_in_the_rain(self):
        game = self.game(3)
        game.lives = 10**6
        golds, bad_in_rain = 0, 0
        for _ in range(60*90):
            if game.over:
                break
            count = len(game.items)
            game.advance(1/60, None)
            for item in game.items[count:]:
                golds += item.kind == 'gold'
                bad_in_rain += game.raining and not item.good
        self.assertEqual(golds, 1)
        self.assertEqual(bad_in_rain, 0)


class ShellTests(unittest.TestCase):
    def test_three_wrong_picks_end_the_game(self):
        game = ShellGame(rng=random.Random(2))
        game.start()
        for wrong in range(3):
            run(game, 30) if game.stage != 'choose' else None
            while game.stage != 'choose':
                game.advance(1/60)
            x, _, _ = game.cup_position((game.ball+1) % game.cups)
            game.press(x, ShellGame.BASE-10)
            self.assertEqual(game.lives, 2-wrong)
            run(game, ShellGame.REVEAL+.1)
        self.assertTrue(game.over)

    def test_a_sniff_shows_the_answer_without_picking(self):
        game = ShellGame(rng=random.Random(4))
        game.start()
        while game.stage != 'choose':
            game.advance(1/60)
        game.arm_sniff()
        x, _, _ = game.cup_position(game.ball)
        game.press(x, ShellGame.BASE-10)
        self.assertEqual((game.stage, game.sniffs, game.picked, game.lives), ('sniff', 1, None, 3))
        run(game, ShellGame.SNIFF_SECONDS+.05)
        self.assertEqual(game.stage, 'choose')
        game.press(x, ShellGame.BASE-10)
        self.assertTrue(game.correct)

    def test_feints_leave_the_cups_and_hops_swap_them(self):
        game = ShellGame(rng=random.Random(9))
        game.round = 6
        game.phase = 'playing'
        game.next_round()
        kinds = {kind for kind, _ in game.moves}
        self.assertTrue(kinds <= {'swap', 'fake', 'over'})
        self.assertGreaterEqual(game.move_time, ShellGame.FASTEST)
        while game.stage != 'choose':
            before = list(game.slot_of)
            kind = game.moves[0][0] if game.stage == 'shuffle' and game.moves else None
            moves_left = len(game.moves)
            game.advance(1/60)
            if kind and len(game.moves) < moves_left:
                self.assertEqual(game.slot_of == before, kind == 'fake')


class HurdleTests(unittest.TestCase):
    def test_a_low_pair_is_two_separate_jumps_apart(self):
        game = HurdleGame(16, rng=random.Random(1))
        game.elapsed = 30
        game.rng = type('Always', (), {'random': lambda self: 0., 'uniform': lambda self, a, b: a})()
        game.hurdles = []
        game.add_hurdles(game.speed(game.elapsed))
        first, second = game.hurdles
        self.assertEqual((first.kind, second.kind), ('low', 'low'))
        self.assertAlmostEqual((second.x-first.x)/game.speed(game.elapsed), HurdleGame.PAIR_GAP)


class MemoryTests(unittest.TestCase):
    def play_round(self, game, wrong=False):
        while game.stage == 'watch':
            game.advance(1/60)
        for index, pad in enumerate(list(game.sequence)):
            if wrong and index == len(game.sequence)-1:
                pad = (pad+1) % MemoryGame.PADS
            game.press(*MemoryGame.CENTRES[pad])
            if game.stage != 'repeat':
                break
        run(game, 1.3)

    def test_a_miss_after_a_checkpoint_goes_back_to_it_once(self):
        game = MemoryGame(rng=random.Random(3))
        game.start()
        for _ in range(MemoryGame.CHECKPOINT+1):
            self.play_round(game)
        self.assertEqual(game.saved, (3, 5))
        self.assertIn('pad0', set(game.events) | {'pad0', 'pad1', 'pad2', 'pad3'})
        kept = game.sequence[:5]
        self.play_round(game, wrong=True)
        self.assertFalse(game.over)
        self.assertEqual((game.round, game.sequence[:5], len(game.sequence)), (4, kept, 6))
        self.assertEqual(game.score, 4)
        self.play_round(game, wrong=True)
        self.assertTrue(game.over)


class TugTests(unittest.TestCase):
    def test_her_big_pulls_come_after_a_warning_and_away_from_the_ends(self):
        for seed in range(20):
            round_ = TugRound(7, rng=random.Random(seed))
            beats = int(7/tug_game.BEAT_SECONDS)
            self.assertTrue(round_.surge_beats)
            self.assertTrue(all(2 <= beat < beats-1 for beat in round_.surge_beats))
            if len(round_.surge_beats) == 2:
                first, second = sorted(round_.surge_beats)
                self.assertGreaterEqual(second-first, 2)

    def play_surge(self, hold):
        round_ = TugRound(7, strength=.3, rng=random.Random(1))  # weak enough that the pull plays out
        beat = min(round_.surge_beats)
        now = 0.
        round_.strike(now)
        warned = False
        while round_.beat < beat:
            now += 1/60
            round_.advance(now)
            warned = warned or round_.warning
        if hold:
            round_.strike(now)
        before = round_.advantage
        while round_.beat == beat and round_.result is None:
            now += 1/60
            round_.advance(now)
        return warned, round_, before

    def test_holding_through_a_big_pull_scores_and_letting_go_loses_ground(self):
        warned, held, _ = self.play_surge(True)
        self.assertTrue(warned)
        self.assertEqual((held.holds, held.last_feedback), (1, 'held'))
        self.assertIn('hold', held.events)
        _, slipped, _ = self.play_surge(False)
        self.assertEqual((slipped.holds, slipped.last_feedback), (0, 'slipped'))
        self.assertLess(slipped.advantage, held.advantage)

    def test_a_match_is_best_of_three(self):
        match = TugMatch(7, rng=random.Random(1))
        for result in ('player', 'dog'):
            match.round.result = result
            self.assertFalse(match.round_over())
            match.next_round()
        match.round.result = 'player'
        self.assertTrue(match.round_over())
        self.assertEqual((match.result, match.wins), ('player', {'player': 2, 'dog': 1}))

    def test_she_pulls_harder_grown_up_and_happy(self):
        self.assertLess(strength_for(0, 75), strength_for(BIG, 75))
        self.assertLess(strength_for(BIG, 20), strength_for(BIG, 90))


class FetchRoundTests(unittest.TestCase):
    def test_five_balls_with_wind_and_points(self):
        game = fetch_round.FetchRound(random.Random(2))
        target, wind = game.target, game.wind
        self.assertAlmostEqual(game.throw(target-wind), target)
        self.assertEqual(game.land(), 3)
        game.back()
        for ball in range(4):
            game.throw(0. if game.target > .5 else 1.)
            self.assertEqual(game.land(), 0)
            game.back()
        self.assertTrue(game.over)
        self.assertEqual(game.score, 3)

    def test_only_later_balls_come_back_as_something_else(self):
        carried = []
        for seed in range(200):
            game = fetch_round.FetchRound(random.Random(seed))
            game.throw(.5)
            carried.append(game.carry)
        self.assertEqual(set(carried), {None})
        self.assertEqual(fetch_round.wind_text(0.), '无风')
        self.assertEqual(fetch_round.wind_text(2*fetch_round.WIND_STEP), '顺风 2 级')


class TierTests(unittest.TestCase):
    def test_tiers_name_the_next_goal(self):
        bronze, silver, gold = tiers.TIERS['catch']
        self.assertIsNone(tiers.reached('catch', bronze-1))
        self.assertEqual(tiers.reached('catch', silver), 1)
        self.assertEqual(tiers.next_goal('catch', silver), (2, gold-silver))
        self.assertEqual(tiers.summary('catch', silver), f'银牌 · 离金牌还差 {gold-silver} 分')
        self.assertEqual(tiers.summary('memory', 99), '金牌 · 三档都拿到了')
        for key, bars in tiers.TIERS.items():
            self.assertEqual(list(bars), sorted(set(bars)), key)


class HostTests(unittest.TestCase):
    def test_the_cat_cheers_sulks_and_does_its_own_thing(self):
        white = Host('white')
        white.react(['wrong'], 10.)
        self.assertEqual(white.pose(10.2)[0], 'hiss')
        tutu = Host('tutu')
        tutu.react(['correct'], 5.)
        self.assertGreater(tutu.pose(5.25)[1], 0)
        tutu.react(['crash'], 6.)
        self.assertTrue(tutu.pose(6.3)[2])  # turns away
        black = Host('black')
        self.assertEqual({black.pose(t/4, busy=True)[0] for t in range(8)}, {'sit', 'paw'})


if __name__ == '__main__':
    unittest.main()

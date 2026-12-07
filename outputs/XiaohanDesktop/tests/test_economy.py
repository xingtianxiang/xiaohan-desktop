import json
import tempfile
import unittest
from pathlib import Path

from core.economy import JOBS, SETTINGS, JobRun, game_coins, grant_starter, job_lock
from core.rules import ACTIONS
from core.state import BIG, PetState, SAVE_VERSION


class WalletTests(unittest.TestCase):
    def test_starter_gift_is_given_once(self):
        state = PetState()
        self.assertTrue(grant_starter(state))
        self.assertEqual(state.coins, SETTINGS['starter']['coins'])
        self.assertFalse(grant_starter(state))
        self.assertEqual(state.coins, SETTINGS['starter']['coins'])

    def test_game_coins_follow_the_score_within_limits(self):
        self.assertEqual(game_coins('catch', 0), 0)
        self.assertEqual(game_coins('catch', 4), 1)
        self.assertEqual(game_coins('catch', 37), 3)
        self.assertEqual(game_coins('hurdle', 9999), 5)

    def test_free_food_costs_bond(self):
        state = PetState()
        bond = state.values['bond']
        state.finish('feed', 1000.)
        self.assertEqual(state.values['bond'], bond+ACTIONS['feed']['effects']['bond'])
        self.assertLess(ACTIONS['feed']['effects']['bond'], 0)


class JobTests(unittest.TestCase):
    def state(self):
        state = PetState()
        state.values.update(food=80., water=80., energy=90., mood=70.)
        return state

    def test_shift_pays_by_the_minute_and_adds_the_bonus_once(self):
        state, job = self.state(), JobRun('typist')
        for _ in range(29):
            self.assertEqual(job.advance(state, 60), '')
        self.assertEqual(state.coins, 58)
        self.assertEqual(job.advance(state, 60), 'done')
        self.assertEqual(state.coins, 60+12)
        self.assertEqual(job.advance(state, 60), 'done')
        self.assertEqual(state.coins, 72+0, 'a finished shift pays nothing more')

    def test_low_food_and_water_slow_the_pay(self):
        state, job = self.state(), JobRun('typist')
        state.values.update(food=20., water=20.)
        job.advance(state, 600)
        self.assertEqual(state.coins, int(2*10*.75*.75))

    def test_an_urgent_need_stops_the_shift_and_keeps_the_pay(self):
        state, job = self.state(), JobRun('paperboy')
        job.advance(state, 120)
        state.values['water'] = 10
        self.assertEqual(job.advance(state, 60), 'tired')
        self.assertEqual(state.coins, 6, 'no pay for time she could not work')

    def test_training_earns_bond_and_a_finish_extra(self):
        state, job = self.state(), JobRun('handshake')
        bond = state.values['bond']
        self.assertEqual(job.advance(state, JOBS['handshake']['minutes']*60), 'done')
        self.assertAlmostEqual(state.values['bond'], bond+.2*15+2, places=6)
        self.assertEqual(state.coins, 0)

    def test_jobs_unlock_with_growth(self):
        state = PetState()
        self.assertEqual(job_lock(state, 'typist'), '')
        self.assertEqual(job_lock(state, 'paperboy'), '')
        self.assertEqual(job_lock(state, 'model'), '大体型解锁')
        state.unlocked_stage = BIG
        self.assertEqual(job_lock(state, 'model'), '')


class SaveTests(unittest.TestCase):
    def test_wallet_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'pet.json'
            state = PetState()
            grant_starter(state)
            state.coin_stats['spent'] = 12
            state.save(path)
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['version'], SAVE_VERSION)
            loaded = PetState.load(path)
            self.assertEqual((loaded.coins, loaded.coin_stats, loaded.starter_gift),
                             (state.coins, state.coin_stats, True))

    def test_data_of_the_removed_client_window_is_dropped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'pet.json'
            PetState().save(path)
            data = json.loads(path.read_text(encoding='utf-8'))
            old = dict(inventory={'chicken': 1, 'carrot@2': 3}, recipe_stars={'chicken_rice': 3}, order='beef_stew',
                       order_day='2026-11-28', garden={'plots': []}, home_entered=True, home_tracks=[[1, 2, 3]],
                       manners=2)
            data.update(old, coins=7)
            path.write_text(json.dumps(data), encoding='utf-8')
            loaded = PetState.load(path)
            self.assertEqual(loaded.coins, 7)
            loaded.save(path)
            self.assertFalse(set(old) & set(json.loads(path.read_text(encoding='utf-8'))))

    def test_version_one_save_gains_an_empty_wallet(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'pet.json'
            PetState().save(path)
            data = json.loads(path.read_text(encoding='utf-8'))
            for key in ('coins', 'coin_stats', 'starter_gift'):
                del data[key]
            data['version'] = 1
            path.write_text(json.dumps(data), encoding='utf-8')
            loaded = PetState.load(path)
            self.assertEqual((loaded.coins, loaded.starter_gift), (0, False))

    def test_negative_coins_are_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'pet.json'
            PetState().save(path)
            data = json.loads(path.read_text(encoding='utf-8'))
            data['coins'] = -3
            path.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(ValueError):
                PetState.load(path)


if __name__ == '__main__':
    unittest.main()

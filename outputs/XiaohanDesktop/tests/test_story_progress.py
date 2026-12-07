import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from core.state import BIG, PetState, STAGES
from core.story_progress import StoryProgress, StoryStore, active_story


class StoryChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = StoryStore(self.root / 'profile', mac=False)
        token = active_story.set(self.store)
        self.addCleanup(active_story.reset, token)

    def test_new_player_survives_restarts_and_changing_save(self):
        for name in ('portable/pet.json', 'elsewhere/pet.json'):
            path = self.root / name
            pet = PetState.load(path)
            pet.save(path)
            PetState.load(path)
        self.assertEqual(self.store.sync(), StoryProgress())
        self.store.sync(chapter=5)
        PetState.load(path)
        self.assertEqual(self.store.sync().chapters, 1 << 5)

    def test_old_pet_growth_and_all_companions(self):
        path = self.root / 'pet.json'
        pet = PetState()
        pet.unlocked_stage = BIG
        pet.change_companion('black')
        pet.save(path)
        data = json.loads(path.read_text(encoding='utf-8'))
        del data['story_imported']
        path.write_text(json.dumps(data), encoding='utf-8')
        state = PetState.load(path)
        self.assertEqual((state.stage, state.companion), (0, 'black'))
        self.assertEqual(self.store.sync(), StoryProgress(15, 'large', True, False))
        self.store.sync(chapter=6)
        PetState.load(path)
        self.assertEqual(self.store.sync().chapters, 79)

    def test_big_waits_for_the_memory_chapters_while_the_gates_are_on(self):
        path = self.root / 'pet.json'
        pet = PetState.load(path)
        pet.companion_seconds, pet.values['bond'] = STAGES[BIG][0], STAGES[BIG][1]
        pet.save(path)
        self.store.path.write_text(self.store.path.read_text().replace('gates="0"', 'gates="1"'))
        for chapter in range(6):
            self.store.sync(chapter=chapter)
            state = PetState.load(path)
            self.assertEqual(state.unlocked_stage, 0, chapter)
            self.assertIn('回忆篇', state.growth_progress())
        self.store.sync(chapter=6)
        state = PetState.load(path)
        self.assertEqual(state.unlocked_stage, BIG)
        self.assertNotIn('回忆篇', state.growth_progress())
        self.assertEqual(self.store.read().growth, 'large')

    def test_a_pet_that_grew_big_before_the_gates_keeps_it(self):
        path = self.root / 'pet.json'
        pet = PetState.load(path)
        pet.unlocked_stage = pet.stage = BIG
        pet.save(path)
        self.store.path.write_text(self.store.path.read_text().replace('gates="0"', 'gates="1"'))
        self.assertEqual((PetState.load(path).stage, PetState.load(path).unlocked_stage), (BIG, BIG))

    def test_growth_does_not_grant_missing_branches(self):
        self.store.sync()
        self.store.path.write_text(self.store.path.read_text().replace('gates="0"', 'gates="1"'))
        for chapter in (0, 1, 2, 3, 6, 4):
            self.store.sync(chapter=chapter)
        self.assertFalse(self.store.sync(adult=True).today_open(7))
        self.assertTrue(self.store.sync(chapter=5).today_open(7))
        self.assertFalse(self.store.sync().today_open(8))
        self.assertTrue(self.store.sync(chapter=7).today_open(8))

    def test_concurrent_updates_preserve_fields(self):
        with ThreadPoolExecutor(4) as pool:
            futures = [pool.submit(self.store.sync, chapter=i) for i in range(9)]
            futures.append(pool.submit(self.store.sync, adult=True, legacy=True))
            for f in futures:
                f.result()
        self.assertEqual(self.store.sync(), StoryProgress(511, 'large', True, False))

    def test_mac_needs_no_client(self):
        with patch('core.story_progress.sys.platform', 'darwin'), patch.dict(os.environ, XIAOHAN_STORY_DIR=str(self.root)):
            profile = StoryStore().sync()
        self.assertEqual(profile, StoryProgress(511, 'small', True, False))

    def test_invalid_story_preserved_and_old_pet_can_retry(self):
        path = self.root / 'pet.json'
        PetState().save(path)
        data = json.loads(path.read_text(encoding='utf-8'))
        del data['story_imported']
        path.write_text(json.dumps(data))
        for raw in (b'<broken', b'<story version="2"/>', b'<story version="1" chapters="512" gates="0" growth="small" legacy="0"/>'):
            self.store.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.store.sync(chapter=2)
            with self.assertLogs('core.story_progress', level='WARNING'):
                pet = PetState.load(path)
                pet.save(path)
            self.assertEqual(self.store.path.read_bytes(), raw)
            self.assertFalse(json.loads(path.read_text(encoding='utf-8'))['story_imported'])
        self.store.path.unlink()
        PetState.load(path)
        self.assertTrue(self.store.sync().legacy)

    @unittest.skipUnless(os.name == 'nt', 'Windows .NET 客户端互操作')
    def test_real_client_and_desktop_contend_for_same_byte(self):
        framework = Path(os.environ['WINDIR']) / 'Microsoft.NET'
        compiler = next((p for p in (framework / 'Framework64/v4.0.30319/csc.exe',
                                     framework / 'Framework/v4.0.30319/csc.exe') if p.is_file()), None)
        if not compiler:
            self.skipTest('本机无 .NET Framework 编译器')
        source = Path(__file__).resolve().parents[2] / 'XiaohanClient/StoryProgress.cs'
        if not source.is_file():
            self.skipTest('此桌宠发行仓库不包含独立客户端')
        driver = self.root / 'Peer.cs'
        driver.write_text('''using System;
namespace HanTown {
    class Peer {
        static void Main(string[] args){
            var store=new StoryStore(args[0]);
            Console.WriteLine("ready");
            var progress=store.Sync(chapter:5);
            Console.WriteLine(progress.Adult && progress.Legacy ? "merged" : "missing");
        }
    }
}''')
        exe = self.root / 'peer.exe'
        subprocess.run([compiler, '/nologo', '/out:'+str(exe), source, driver], check=True)
        self.store.sync(adult=True, legacy=True)
        # Hold the actual Windows byte across process startup, then let both writers proceed.
        with self.store._locked():
            peer = subprocess.Popen([exe, self.store.path.parent], stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True)
            self.assertEqual(peer.stdout.readline().strip(), 'ready')
            with self.assertRaises(subprocess.TimeoutExpired):
                peer.wait(.15)
        self.store.sync(chapter=6)
        out, err = peer.communicate(timeout=8)
        self.assertEqual((peer.returncode, out.strip(), err), (0, 'merged', ''))
        self.assertEqual(self.store.sync(), StoryProgress(111, 'large', True, False))

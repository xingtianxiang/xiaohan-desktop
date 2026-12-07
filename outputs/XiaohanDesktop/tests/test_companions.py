import json
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest

from core.state import BIG, COMPANIONS, PetState, STAGES
from features.companions import POSES, load_art, DURATION, HANDOFFS, desktop_pose, sample, sprite


class CompanionTests(unittest.TestCase):
    def test_every_pair_finishes_with_its_incoming_pet_at_centre(self):
        self.assertEqual(set(HANDOFFS),set(permutations(COMPANIONS,2)))
        for pair,(outgoing,incoming) in HANDOFFS.items():
            with self.subTest(pair=pair):
                self.assertGreater(abs(sample(outgoing,DURATION)[0]-140),220)
                self.assertEqual(sample(incoming,DURATION)[:2],(140,0))
                for track in (outgoing,incoming):
                    times = [beat[0] for beat in track]
                    self.assertEqual(times, sorted(set(times)))
                    self.assertLessEqual(times[-1], DURATION)

    def test_contact_landmarks_and_hold_for_each_age(self):
        from math import dist
        from PIL import Image
        from features import companions as c
        assets=Path(__file__).resolve().parents[1]/'assets'
        images={}
        for file in assets.glob('*.png'):
            if file.stem.startswith('blue') and not file.stem.endswith('_gait'):
                with Image.open(file) as im:images[file.stem]=im.convert('RGBA')
        c.load_art(assets,images)
        pet=SimpleNamespace(state=PetState(),images=images,width=736,height=300,handoff_foot=368,
                            handoff_floor_shift=0,facing=SimpleNamespace(left=True),
                            fetch=SimpleNamespace(anchors=json.loads((assets/'fetch-anchors.json').read_text())))
        for stage in range(len(STAGES)):
            pet.state.stage=stage
            for pair,(mark,idx,tip,other,kind) in c.IMPACTS.items():
                with self.subTest(stage=stage,pair=pair):
                    pet.state.companion=pair[0]
                    still,_,_=c.choreography(pet,pair[1],mark)
                    for offset in (.001,.040,.0799):
                        self.assertEqual(still,c.choreography(pet,pair[1],mark+offset)[0])
                    self.assertNotEqual(still,c.choreography(pet,pair[1],mark+.100)[0])
                    if other and other!='ball' and 'hiss' not in kind:
                        self.assertLessEqual(dist(still[idx].point(tip),still[1-idx].point(other)),2)
        self.assertEqual(c.sprite(pet.state,'burger','look',0),c.sprite(pet.state,'burger','stand',0))


    def test_plain_muzzle_removes_orange_without_punching_alpha(self):
        import colorsys
        from PIL import Image
        from features.companions import plain_muzzle
        assets=Path(__file__).resolve().parents[1]/'assets'
        anchors=json.loads((assets/'fetch-anchors.json').read_text())
        for name,anchor in anchors.items():
            if not name.endswith(('pickup','drop')):continue
            with self.subTest(name=name), Image.open(assets/(name+'.png')) as source:
                src=source.convert('RGBA')
                dst=plain_muzzle(src,anchor)
                from PIL import ImageDraw, ImageOps
                alpha=dst.getchannel('A')
                exterior=ImageOps.expand(alpha.point(lambda a:255 if a else 0),1)
                ImageDraw.floodfill(exterior,(0,0),127)
                # Cleared pixels may join the outside silhouette, never form a hole in fur.
                for pos,(old,new) in enumerate(zip(src.getchannel('A').getdata(),alpha.getdata())):
                    if old and not new:
                        self.assertEqual(exterior.getpixel((1+pos%src.width,1+pos//src.width)),127)
                x=round(src.width*(.5+anchor['ball'][0]));y=round(src.height*(1-anchor['ball'][1]))
                radius=round(src.width*anchor['radius']*1.7)+3
                area=(x-radius,y-radius,x+radius+1,y+radius+1)
                def orange_count(im):
                    total=0
                    for r,g,b,a in im.crop(area).getdata():
                        hue,sat,val=colorsys.rgb_to_hsv(r/255,g/255,b/255)
                        total+=a>=128 and 13<=hue*360<=48 and sat>=.39 and val>=.46
                    return total
                self.assertGreater(orange_count(src),0)
                self.assertEqual(orange_count(dst),0)

    def test_turn_is_a_short_jump_and_flips_at_the_apex(self):
        from features import companions as c
        for pair,tracks in c.HANDOFFS.items():
            for i,track in enumerate(tracks):
                for initial in ((True,False) if i==0 else (None,)):
                    turns=c.turn_schedule(track,initial,c.IMPACTS[pair][0])
                    for t,facing in turns:
                        with self.subTest(pair=pair,time=t):
                            self.assertAlmostEqual(c.turn_pose(turns,t)[0],.55)
                            self.assertEqual(c.turn_pose(turns,t)[1],7)
                            self.assertGreater(c.turn_pose(turns,t+.038)[2],0)
                            for side in (-1,1):
                                self.assertEqual(c.turn_pose(turns,t+side*.05),(1.,0.,0.))

    def test_switch_round_trip_isolates_care_and_keeps_coins(self):
        state = PetState()
        state.values['food'] = 31
        state.toilet_seconds = 900
        state.cooldowns['feed'] = 17000
        state.coins = 2
        state.change_companion('white')
        self.assertNotEqual(state.values['food'],31)
        self.assertEqual((state.toilet_seconds,state.cooldowns),(0,{}))
        state.values['food'] = 92
        with TemporaryDirectory() as folder:
            path = Path(folder)/'pet.json'
            state.save(path)
            state = PetState.load(path)
        self.assertEqual((state.companion,state.values['food']),('white',92))
        state.change_companion('burger')
        self.assertEqual((state.values['food'],state.toilet_seconds,state.cooldowns['feed']),(31,900,17000))
        self.assertEqual(state.coins,2)

    def test_old_save_defaults_to_original_dog(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'pet.json'
            PetState().save(path)
            data = json.loads(path.read_text(encoding='utf-8'))
            del data['companion'],data['resting_companions']
            path.write_text(json.dumps(data),encoding='utf-8')
            self.assertEqual(PetState.load(path).companion,'burger')

    def test_cats_stand_awake_and_curl_up_for_sleep(self):
        pet = SimpleNamespace(napping=False, action=None, petting=SimpleNamespace(active=lambda now: False),
                              jobs=SimpleNamespace(graph=None))
        self.assertEqual(desktop_pose(pet, False, 0), 'stand')
        pet.napping = True
        self.assertEqual(desktop_pose(pet, False, 0), 'sleep')
        pet.action = 'feed'
        self.assertEqual(desktop_pose(pet, False, 0), 'crouch')
        pet.action,pet.napping = 'sleep',False
        self.assertEqual(desktop_pose(pet, False, 0), 'sleep')

    def test_dance_belongs_to_burger(self):
        state = PetState()
        for who in COMPANIONS:
            state.change_companion(who)
            self.assertEqual(not state.check('dance', 1000), who == 'burger')

    def test_tutu_age_selects_a_complete_set_of_paintings(self):
        images = {}
        load_art(Path(__file__).resolve().parents[1]/'assets', images)
        state = PetState()
        for stage in range(len(STAGES)):
            state.stage = stage
            prefix = 'tutu_kitten_' if stage < BIG else 'tutu_'
            for pose in ('stand',*POSES):
                name = sprite(state,'tutu',pose,0)
                self.assertEqual(name, prefix+pose)
                self.assertEqual(images[name].size,(256,256))
                self.assertIsNotNone(images[name].getbbox())

    def test_white_art_tracks_growth_for_every_pose(self):
        state = PetState()
        for stage, prefix in enumerate(('white_kitten_', 'white_')):
            state.stage = stage
            for pose in ('sit','walk','run','hiss','groom','paw','sleep','crouch'):
                name = sprite(state,'white',pose,0)
                self.assertTrue(name.startswith(prefix))
                self.assertEqual('kitten' in name,stage<BIG)


def stage_pet(stage):
    """A handoff stage without a window: the paintings, anchors and the 736px stage the pet window opens."""
    from PIL import Image
    assets=Path(__file__).resolve().parents[1]/'assets'
    images={}
    for file in assets.glob('*.png'):
        if file.stem.startswith('blue') and not file.stem.endswith('_gait'):
            with Image.open(file) as im:images[file.stem]=im.convert('RGBA')
    load_art(assets,images)
    pet=SimpleNamespace(state=PetState(),images=images,width=736,height=300,handoff_foot=368,handoff_floor_shift=0,
                        facing=SimpleNamespace(left=True),
                        fetch=SimpleNamespace(anchors=json.loads((assets/'fetch-anchors.json').read_text())))
    pet.state.stage=stage
    return pet


class HandoffActingTests(unittest.TestCase):
    """Card 2-C: the twelve handoffs played closer to docs/redesign-vpet.md."""

    def test_a_peek_shows_only_the_scripted_width_at_every_age(self):
        from features import companions as c
        for stage in range(len(STAGES)):
            pet=stage_pet(stage)
            for pair,(index,start,until,side,reveal) in c.PEEKS.items():
                pet.state.companion=pair[0]
                beat=c.IMPACTS[pair][0]
                for at,shown in reveal[1:]:
                    if not start<=at<until-.2:continue
                    with self.subTest(stage=stage,pair=pair,at=at):
                        # Rehearsal time runs HOLD behind the clock after the contact beat.
                        d=c.choreography(pet,pair[1],at+(c.HOLD if at>beat else 0))[0][index]
                        self.assertTrue(d.peek)
                        art=pet.images[d.name];l,_,r,_=art.getbbox()
                        if d.flipped:l,r=art.width-r,art.width-l
                        left,right=d.x-d.w/2+l*d.w/art.width,d.x-d.w/2+r*d.w/art.width
                        inside=min(right,pet.width)-max(left,0)
                        self.assertAlmostEqual(inside,shown,delta=2)
                        self.assertTrue(left<0 if side=='left' else right>pet.width)

    def test_shuffling_never_pulls_black_across_tutu(self):
        from features import companions as c
        pet=stage_pet(BIG)
        pet.state.companion='black'
        for step in range(round(c.DURATION*50)):
            black,tutu=c.choreography(pet,'tutu',step/50)[0]
            if black.opacity>.01 and tutu.opacity>.01:
                self.assertLess(black.x,tutu.x,step/50)

    def test_hiss_bubbles_are_two_separate_pictures(self):
        import os
        import tkinter as tk
        from features import companions as c
        from shell import compositor
        if os.name!='nt':self.skipTest('the layered compositor is Windows only')
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        active=compositor._active;compositor._active=True;self.addCleanup(setattr,compositor,'_active',active)
        pet=SimpleNamespace(root=root,desktop=tk.Canvas(root),width=736,height=300,handoff_photos=[])
        c.callout(pet,100,100,'哈',.1)
        c.callout(pet,200,100,'!',.1)
        first,second=pet.handoff_photos
        self.assertNotEqual(str(first),str(second))
        self.assertNotEqual(compositor.picture(first).tobytes(),compositor.picture(second).tobytes())

    def test_the_new_cat_keeps_its_last_pose_for_a_while(self):
        from features import companions as c
        for pair,(_,incoming) in HANDOFFS.items():
            pose=c.settle_pose(pair[1],incoming[-1][2])
            self.assertEqual(pose is None,pair[1]=='burger' or incoming[-1][2] not in c.SETTLE_POSES)
        pet=SimpleNamespace(napping=False,action=None,petting=SimpleNamespace(active=lambda now:False),
                            jobs=SimpleNamespace(graph=None),settle=('sleep',10.))
        self.assertEqual(desktop_pose(pet,False,9.9),'sleep')
        self.assertEqual(desktop_pose(pet,False,10.),'stand')
        pet.action='feed'
        self.assertEqual(desktop_pose(pet,False,5.),'crouch')

    def test_burger_leans_in_blinks_and_flattens_her_ears(self):
        from PIL import ImageChops
        from features import companions as c
        pet=stage_pet(BIG)
        # The acting plays where no drawing has been made: 汉堡 in another outfit or at another age.
        for name in [k for k in pet.images if k.startswith('handoff_')]:del pet.images[name]
        pet.state.companion='burger'
        lean=c.choreography(pet,'tutu',1.25)[0][0]
        self.assertEqual(lean.bend[:3],('dog',BIG,-6))  # forward is towards smaller x on her paintings
        self.assertIsNotNone(ImageChops.difference(c.actor_image(pet,lean),pet.images[lean.name]).getbbox())
        blink=c.choreography(pet,'tutu',1.52+.08+.1)[0][0]
        self.assertTrue(blink.name.endswith('_blink2'))
        backing=c.choreography(pet,'tutu',2.2)[0][0]
        self.assertEqual(backing.bend[4],1.)

    def test_standing_cats_swish_their_tails(self):
        from features import companions as c
        pet=stage_pet(BIG)
        pet.state.companion='tutu'
        swings={c.choreography(pet,'black',t/20)[0][0].bend for t in range(12,34)}
        self.assertGreater(len(swings),3)
        self.assertTrue(all(b==() or b[:2]==('cat','tutu') for b in swings))

    def test_a_handoff_drawing_takes_its_moment_only_for_the_look_it_was_drawn_for(self):
        from features import companions as c
        pet=stage_pet(BIG)
        pet.state.companion='burger'
        start,until=c.HANDOFF_ART['burger','tutu'][0][1:3]
        moment=start+(until-start)/2+c.HOLD
        drawing=pet.images.pop('handoff_burger_blink',pet.images['blue_adult'])  # a stand-in if not made
        self.assertNotIn('handoff', c.choreography(pet,'tutu',moment)[0][0].name)  # not made: borrowed pose
        pet.images['handoff_burger_blink']=drawing
        self.assertEqual(c.choreography(pet,'tutu',moment)[0][0].name,'handoff_burger_blink')
        self.assertNotEqual(c.choreography(pet,'tutu',until+.3)[0][0].name,'handoff_burger_blink')
        pet.state.stage=0  # drawn as a grown dog: the younger 汉堡 keeps the borrowed pose
        self.assertNotEqual(c.choreography(pet,'tutu',moment)[0][0].name,'handoff_burger_blink')

    def test_the_peek_stops_xiaohei_at_her_rump_without_turning_its_approach_back(self):
        from features import companions as c
        pet=stage_pet(BIG)
        pair=('burger','black');track=c.HANDOFFS[pair][1]
        drawing=pet.images.pop('handoff_black_peek',pet.images['blue_adult'])
        self.assertEqual(c.art_shift(pet,pair,1,.85),0.)  # no drawing: the borrowed crouch keeps its place
        pet.images['handoff_black_peek']=drawing
        self.assertGreater(c.art_shift(pet,pair,1,.85),60)
        xs=[c.sample(track,i/100)[0]+c.art_shift(pet,pair,1,i/100) for i in range(104)]
        self.assertTrue(all(b<=a+1e-6 for a,b in zip(xs,xs[1:])))

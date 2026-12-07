"""Desktop companion artwork and the twelve directed handoffs from docs/redesign-vpet.md."""
import math
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from bisect import bisect_right

from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageFont

from core.graph import AGE_SCALE, GRAPHS, fetch_asset, standing
from core.state import BIG
from features import cat_motion
from features.blink import CAT_EYES, find_eyes, lidded
from features.mouse_play import HEADS, HeadRig
from shell.compositor import canvas_image

POSES = ('sit', 'walk', 'crouch', 'paw', 'hiss', 'groom', 'sleep', 'stride')
DURATION = 4.0
# Each track follows one actor: (seconds, centre x on the 280px desktop, pose, facing right, lift).
# Keys change the drawing on the beat; feet travel continuously between marks. The incoming partner reaches
# the centre before its last story pose, so that pose is what it keeps after the handoff (settle_pose).
HANDOFFS = {
    ('burger', 'tutu'): (
        # Nose up to his face; tapped, she blinks, backs off two steps and only then turns and runs.
        [(0,140,'sit',1), (.85,140,'look',1), (1.15,152,'look',1), (1.6,150,'look',1),
         (1.8,146,'look',1,4), (1.95,142,'look',1), (2.12,136,'look',1,4), (2.27,132,'look',1),
         (2.45,131,'walk',0), (3.15,-140,'run',0)],
        [(0,410,'walk',0), (.75,238,'sit',0), (1.3,232,'paw',0), (1.75,233,'paw',0),
         (1.95,234,'sit',0), (2.55,234,'sit',0), (3.05,140,'groom',0)]),
    ('tutu', 'burger'): (
        [(0,140,'sit',1), (.8,89,'sit',1), (1.48,93,'paw',1), (1.8,100,'crouch',1),
         (2.15,145,'run',1,8), (2.8,420,'run',1)],
        # She waits wagging over the dropped ball, stays put after he runs, steps to the empty spot.
        [(0,415,'carry',0), (.95,204,'carry',0), (1.25,197,'drop',0), (1.6,200,'sit',0),
         (2.55,200,'sit',0), (3.05,140,'look',0)]),
    ('burger', 'black'): (
        [(0,140,'sit',0), (.8,125,'sit',0), (1.4,120,'look',0), (1.9,91,'walk',0),
         (2.1,86,'look',1), (2.35,105,'run',1), (2.95,422,'run',1)],
        [(0,410,'crouch',0), (.72,200,'crouch',0), (1.03,185,'paw',0), (1.4,202,'walk',1),
         (1.95,305,'run',1), (2.44,242,'crouch',0), (2.9,159,'walk',0), (3.3,140,'sit',1)]),
    ('black', 'burger'): (
        # 小黑 lets her sniff the raised paw, puts it down, looks down at her a beat and walks off.
        [(0,140,'sit',1), (.75,99,'sit',1), (1.12,101,'paw',1), (1.7,100,'paw',1),
         (1.85,100,'sit',1), (2.15,100,'sit',1), (2.35,98,'walk',0), (3.0,-137,'walk',0)],
        [(0,414,'sniff',0), (.95,201,'sniff',0), (1.48,183,'sniff',0), (1.97,172,'sniff',0),
         (2.82,141,'sniff',0), (3.1,140,'look',0), (3.25,140,'look',0,5), (3.42,140,'look',0)]),
    ('burger', 'white'): (
        # 小白 stares from a distance; 汉堡 trots up to its nose.
        [(0,140,'sit',1), (.95,140,'look',1), (1.0,140,'walk',1), (1.3,172,'sniff',1), (1.5,176,'sniff',1),
         (1.73,150,'look',1,16), (1.93,126,'look',1), (2.09,122,'run',0), (2.75,-140,'off',0)],
        # 小白 stays on its feet watching her go and only then takes the spot and sits.
        [(0,405,'walk',0), (.61,270,'crouch',0), (1.34,266,'crouch',0), (1.48,266,'hiss',0),
         (1.9,268,'stand',0), (2.55,268,'stand',0), (3.1,140,'sit',0)]),
    ('white', 'burger'): (
        [(0,140,'sit',0), (.55,140,'sit',1), (1.3,140,'sit',1), (1.45,140,'walk',0),
         (2.3,-145,'off',0)],
        # Half her face round the edge of the stage; ducks to the nose tip; looks again, tiptoes in.
        [(0,575,'look',0), (.4,476,'look',0), (.74,476,'look',0), (.86,514,'look',0),
         (1.55,514,'look',0), (1.75,476,'look',0), (1.95,476,'look',0), (2.05,476,'walk',0),
         (3.4,140,'walk',0), (3.55,140,'sit',0)]),
    ('tutu', 'black'): (
        # Standing, so his tail can swish (cat_motion.petted_frame); pinned, he looks back, then leaves.
        [(0,140,'sit',0), (.5,74,'stand',0), (1.85,74,'stand',0), (2.0,62,'stand',1),
         (2.3,62,'stand',1), (2.45,60,'walk',0), (3.15,-145,'walk',0)],
        # After the press 小黑 sits back with the paw still up, so 图图's look round does not run into it.
        [(0,410,'crouch',0), (.68,168,'crouch',0), (1.5,168,'crouch',0), (1.68,160,'paw',0),
         (2.05,192,'paw',0), (2.35,192,'paw',0), (2.6,186,'crouch',0), (2.95,163,'crouch',0),
         (3.3,140,'crouch',0)]),
    ('black', 'tutu'): (
        # Three times 图图 shuffles closer and 小黑 makes room; the third time 小黑 gets up.
        [(0,140,'sit',1), (.85,140,'sit',1), (.92,132,'sit',1,4), (1.0,124,'sit',1),
         (1.6,124,'sit',1), (1.67,116,'sit',1,4), (1.75,108,'sit',1), (2.25,108,'sit',1),
         (2.4,106,'stand',1), (2.75,106,'stand',1), (2.9,104,'walk',0), (3.55,-145,'walk',0)],
        [(0,410,'walk',0), (.65,226,'sit',0), (.78,226,'sit',0), (.86,218,'sit',0,4),
         (.95,210,'sit',0), (1.15,210,'sit',1), (1.32,210,'sit',0), (1.42,202,'sit',0,4),
         (1.5,194,'sit',0), (1.9,194,'sit',0), (1.98,186,'sit',0,4), (2.05,178,'sit',0),
         (2.95,178,'sit',0), (3.4,140,'sleep',0)]),
    ('tutu', 'white'): (
        [(0,140,'groom',0), (.7,96,'groom',0), (2.15,96,'groom',0), (2.35,96,'walk',0),
         (3.1,-140,'walk',0)],
        # Hiss ignored: 小白 freezes standing, sits quietly, and once 图图 has gone sits up proudly.
        [(0,410,'walk',0), (.78,232,'walk',0), (1.05,214,'hiss',0), (1.4,226,'stand',0),
         (1.75,226,'stand',0), (1.95,227,'sit',0), (2.95,227,'sit',0), (3.4,140,'sit',0)]),
    ('white', 'tutu'): (
        # Face to face both sidestep the same way twice (ACTING lanes); 小白 squeezes past in front,
        # looks back from the edge and leaves.
        [(0,140,'sit',1), (.6,152,'stand',1), (1.6,152,'stand',1), (1.75,154,'walk',1),
         (2.7,395,'stand',1), (2.85,395,'stand',0), (3.2,395,'stand',1), (3.35,399,'walk',1),
         (3.85,470,'walk',1)],
        # Two standing cats need about a body and a half between them face to face.
        [(0,410,'walk',0), (.65,300,'stand',0), (1.45,300,'stand',0), (1.6,300,'sit',0),
         (2.35,300,'sit',0), (2.95,140,'sleep',0)]),
    ('black', 'white'): (
        [(0,140,'sit',0), (.62,105,'crouch',1), (1.03,115,'crouch',1), (1.45,136,'crouch',1),
         (1.9,119,'crouch',1), (2.12,106,'crouch',1,13), (2.38,79,'run',0), (2.94,-140,'run',0)],
        # Bumped, 小白 rubs its nose, walks to the spot and is still rubbing it there.
        [(0,410,'walk',0), (.77,220,'walk',0), (1.05,207,'sit',0), (1.53,198,'sit',1),
         (1.91,196,'crouch',0), (2.14,214,'sit',0,14), (2.35,214,'groom',0), (2.8,214,'groom',0),
         (2.95,212,'walk',0), (3.35,140,'groom',0)]),
    ('white', 'black'): (
        [(0,140,'sit',0), (.7,128,'sit',0), (1.18,115,'crouch',0), (1.62,106,'crouch',0),
         (1.92,53,'run',0,24), (2.28,-140,'run',0)],
        # Only the paw shows round the edge, taps twice and goes; 小黑 walks in from the other side.
        [(0,-235,'paw',1,-70), (.5,-212,'paw',1,-70), (.68,-212,'paw',1,-63), (.86,-212,'paw',1,-70),
         (1.04,-212,'paw',1,-63), (1.22,-212,'paw',1,-70), (1.36,-240,'off',1,-70), (2.2,415,'off',0),
         (2.24,415,'walk',0), (2.9,140,'walk',0), (3.0,140,'sit',0), (3.45,140,'sit',0),
         (3.6,140,'paw',0), (3.8,140,'sit',0)]),
}

# Secondary motion over the tracks, per actor (outgoing, incoming). Times are rehearsal seconds.
#   head (start, end, forward, down): 汉堡's head in art pixels, forward being the way she faces
#   ears (start, end, amount): 汉堡's ears, -1 pricked to 1 flat
#   wag (start, end, px, hz): 汉堡's tail; swish (start, end, radians, hz): a standing cat's tail
#   blink (time, ...): one blink; shut (start, end): eyes squeezed shut (standing paintings only)
#   sway (start, end, px, hz): the body shifting side to side; bob (start, end, share, hz): small dips,
#   as licking a paw; tall (start, end, share): sitting up, chest out
#   lane ((time, depth), ...): steps towards (lower) or away from (higher) the viewer
ACTING = {
    ('burger', 'tutu'): (
        dict(head=[(.9, 1.42, 6, 1), (1.46, 2.1, -4, -1)], ears=[(.85, 1.42, -.4), (1.46, 2.5, 1.)],
             wag=[(.85, 1.42, 6, 2.4)], blink=[1.52, 1.74]),
        dict(bob=[(3.1, 4.0, .02, 2.2)])),
    ('tutu', 'burger'): (
        {},
        dict(wag=[(1.6, 2.45, 8, 2.6)], ears=[(1.6, 2.5, -.3), (3.45, 4.0, -.6)],
             head=[(1.6, 2.2, 0, 2), (3.05, 3.4, 3, 4), (3.45, 4.0, 2, -3)], blink=[3.62])),
    ('burger', 'black'): (
        dict(ears=[(1.15, 2.3, -.8)], blink=[1.2], head=[(1.4, 1.9, 4, 0), (2.1, 2.35, 4, -1)]),
        {}),
    ('black', 'burger'): (
        dict(tall=[(1.9, 2.15, -.04)]),
        dict(ears=[(3.1, 4.0, -.9)], head=[(3.1, 3.55, 0, -3), (3.55, 4.0, 5, 0)], blink=[3.18])),
    ('burger', 'white'): (
        dict(ears=[(.5, 1.5, -.5), (1.56, 2.1, 1.)], wag=[(.6, 1.35, 7, 2.6)],
             head=[(.5, 1.3, 3, 0), (1.56, 2.0, -5, -1)], shut=[(1.58, 1.76)]),
        dict(swish=[(1.9, 2.6, .12, 1.6)], blink=[2.3])),
    ('white', 'burger'): (
        {},
        dict(head=[(.4, .74, 4, 0), (1.75, 2.05, 5, 0)], ears=[(.4, .74, -.5), (1.75, 2.05, -.6)],
             blink=[1.85], tall=[(2.05, 3.4, -.04)], wag=[(3.7, 4.0, 8, 2.4)])),
    ('tutu', 'black'): (
        dict(swish=[(.5, 1.75, .26, 1.3)], blink=[2.1]),
        dict(sway=[(.75, 1.62, 3.5, 1.3)])),
    ('black', 'tutu'): (
        # Up on its feet a step in front of 图图, so its look past him is not hidden behind him.
        dict(blink=[2.55], lane=[(2.25, 0.), (2.4, -.06), (2.85, -.06), (3.0, 0.)]),
        {}),
    ('tutu', 'white'): (
        dict(bob=[(.7, 2.15, .02, 2.2)]),
        dict(blink=[1.5], tall=[(3.45, 4.0, .05)])),
    ('white', 'tutu'): (
        dict(lane=[(.5, 0.), (.6, .2), (.78, .2), (.95, 0.), (1.15, 0.), (1.35, .45), (1.7, .45), (2.0, .1),
                   (2.6, .1), (2.8, 0.)], blink=[2.95]),
        dict(lane=[(.5, 0.), (.6, .2), (.78, .2), (.95, 0.), (1.15, 0.), (1.35, .45), (2.35, .45), (2.95, 0.)])),
    ('black', 'white'): (
        {},
        dict(bob=[(2.35, 2.8, .025, 2.4), (3.35, 4.0, .025, 2.4)])),
    ('white', 'black'): (
        {},
        {}),
}
# The nine handoff drawings (card 2-C's list, assets/companions/handoff/) and the moments they play, in place of
# the pose borrowed there: {pair: [(actor index, from, until, drawing, facing right or None to keep the track's)]}.
# Each is drawn for one look only: 汉堡 in blue as a grown dog, 图图 and 小白 grown; other looks keep the borrowed pose.
HANDOFF_ART = {
    ('burger', 'tutu'): [(0, 1.46, 2.0, 'burger_blink', None), (1, 1.76, 1.95, 'tutu_tuck', None)],
    ('tutu', 'burger'): [(0, 1.45, 1.62, 'tutu_swat', None), (0, 1.62, 1.82, 'tutu_tuck', None)],
    ('burger', 'black'): [(1, .72, .98, 'black_peek', None), (0, 1.16, 1.5, 'burger_blink', None)],
    # The startle lasts until she turns, so her smile does not come back in between. burger_glance came out as a
    # worried trot without the look back: it is her push-off as she turns to go.
    ('burger', 'white'): [(0, 1.58, 2.09, 'burger_startle', None), (0, 2.09, 2.3, 'burger_glance', None),
                          (1, 1.58, 1.9, 'white_hush', None)],
    # The hush is drawn sitting: it is 小白 sitting quietly until 图图 has gone, not the freeze, which is standing.
    ('tutu', 'white'): [(1, 1.75, 2.9, 'white_hush', None)],
    # Its body already faces the way out; the look back covers both turns of the track (2.85 s and 3.2 s).
    ('white', 'tutu'): [(0, 2.82, 3.25, 'white_lookback', True)],
    ('black', 'white'): [(0, 1.97, 2.32, 'black_flinch', None)],
}


def drawing_ready(pet, drawing):
    """Whether a handoff drawing has been made and fits the companion's current look."""
    if 'handoff_'+drawing not in pet.images:
        return False
    who = drawing.split('_')[0]
    if who == 'burger':
        return pet.state.outfit == 'blue' and pet.state.stage == BIG
    return who == 'black' or pet.state.stage == BIG


def handoff_drawing(pet, pair, index, t):
    """(drawing, facing right or None) for this actor at rehearsal time t, or None."""
    for actor, start, until, drawing, facing in HANDOFF_ART.get(pair, ()):
        if actor == index and start <= t < until and drawing_ready(pet, drawing):
            return drawing, facing
    return None


# Where a drawing has to stand elsewhere than the borrowed pose did to be seen: {drawing: (track px, seconds eased
# in before its moment, seconds eased out at the end of it)}. 小黑 would peek from behind 汉堡's body, where nothing of
# it shows: it stops short at her rump, peeks round it, then darts behind her for the tap. The long ease in keeps its
# approach moving one way only.
ART_SHIFT = {'black_peek': (70, .6, .12)}


def art_shift(pet, pair, index, t):
    """Track px added to this actor's x at rehearsal time t."""
    for actor, start, until, drawing, _ in HANDOFF_ART.get(pair, ()):
        if actor == index and drawing in ART_SHIFT and drawing_ready(pet, drawing):
            dx, lead, trail = ART_SHIFT[drawing]
            if start-lead <= t < until:
                return dx*_ease((t-start+lead)/lead)*(1-_ease((t-until+trail)/trail))
    return 0.


# Peeking round the edge of the stage: (actor index, from, until, side, ((time, px shown), ...)). In that
# window the actor is placed so the given width of its painting shows inside the stage edge, whatever its
# age's painting; it is not pulled inside, and it eases back onto its track over the window's last 0.2 s.
# 小黑's paw peek is lowered (negative lift) so the paw taps the floor; the rest of it is off the stage.
PEEKS = {('white', 'burger'): (1, 0., 2.05, 'right', ((0, 0), (.4, 62), (.74, 62), (.86, 14), (1.55, 14),
                                                       (1.75, 62), (1.95, 62))),
         ('white', 'black'): (1, 0., 1.36, 'left', ((0, 0), (.5, 34), (1.22, 34), (1.36, 0)))}
FEATHER = 12  # px over which a peeking actor fades out at the stage edge
ACT_RAMP = .12
# After a handoff the cat that took over keeps its last story pose this long before standing up.
SETTLE_SECONDS = 6.
SETTLE_POSES = ('sit', 'groom', 'sleep', 'crouch')


def sample(track, elapsed):
    index = max(0, bisect_right(track, elapsed, key=lambda beat: beat[0])-1)
    beat = track[index]
    following = track[min(index+1, len(track)-1)]
    t, x, pose, right, *lift = beat
    end, dest, _, _, *dest_lift = following
    share = min(1., max(0., (elapsed-t)/(end-t))) if end > t else 0.
    # Match velocity across intermediate marks in the same direction; plant the feet at reversals.
    def tangent(i):
        if i <= 0 or i >= len(track)-1:
            return 0.
        before,here,after = track[i-1:i+2]
        a = (here[1]-before[1])/(here[0]-before[0])
        b = (after[1]-here[1])/(after[0]-here[0])
        return 2*a*b/(a+b) if a*b>0 else 0.
    u = share
    drift = (end-t)*u*(1-u)*((1-u)*tangent(index)-u*tangent(index+1))
    share = u*u*(3-2*u)
    height = (lift or [0])[0]*(1-share)+(dest_lift or [0])[0]*share
    travel = (dest-x)*share+drift
    # Use planted poses on held beats and actual steps on long moves between story poses.
    if abs(dest-x) >= 30 and pose in ('sit','groom','sleep','hiss','crouch','stand'):
        pose = 'walk'
        right = dest > x
    if pose in ('walk','run','stride'):
        if abs(dest-x) <= 2:
            pose = 'sit'
        else:
            height += 3.5*abs(math.sin(math.pi*travel/23))
    return x+travel, height, pose, right


def load_art(assets, images):
    def unpack(filename, keys, columns):
        with Image.open(assets/'companions'/filename) as sheet:
            for i,key in enumerate(keys):
                x,y = i%columns*256,i//columns*256
                images[key] = sheet.crop((x,y,x+256,y+256)).convert('RGBA')

    for who in ('black','white','white_kitten','tutu'):
        unpack(who+'.png', [who+'_'+pose for pose in POSES], 4)
    unpack('standing.png', [who+'_stand' for who in ('white_kitten','white','black','tutu')], 2)
    unpack('tutu_kitten.png', ['tutu_kitten_'+pose for pose in ('stand',*POSES)], 3)
    # The handoff drawings (work/generate_handoff_art.py), where they have been made: see HANDOFF_ART.
    for path in sorted((assets/'companions'/'handoff').glob('*.png')):
        with Image.open(path) as drawing:
            images['handoff_'+path.stem] = drawing.convert('RGBA')


def sprite(state, who, pose, elapsed):
    if who == 'burger':
        if pose == 'look':
            return standing(state.outfit,state.stage)
        if pose in ('sniff','drop','carry'):
            frame = {'sniff':'pickup','drop':'drop','carry':'run0'}[pose]
            return fetch_asset(state.outfit,state.stage,frame)
        if pose in ('run','walk'):
            return GRAPHS.frame(state.outfit,state.stage,'walk',elapsed)
        return standing(state.outfit,state.stage)
    if pose in ('run','walk'):
        pose = 'walk' if int(elapsed*6)%2 == 0 else 'stride'
    if who in ('white','tutu') and state.stage < BIG:
        return who+'_kitten_'+pose
    return who+'_'+pose


def desktop_size(state, who):
    if who == 'burger' or (who == 'tutu' and state.stage >= BIG):
        return 240
    return 162 if who in ('white','tutu') and state.stage < BIG else 205


# Coordinates are annotated on 108-square proofs of the unflipped 256-square cells:
# nose, leading paw, forehead (between ears), and horizontal half width of the torso.
# Convert once to the centre-x / height-above-bottom convention used by fetch-anchors.json.
def _rig(row):
    nx, ny, px, py, hx, hy, body = row
    return {'nose':(nx/108-.5,1-ny/108),'paw':(px/108-.5,1-py/108),
            'head':(hx/108-.5,1-hy/108),'half':body/108}

_CAT_MARKS = {
    'tutu':[(46,47,34,99,48,33,22),(16,56,15,98,24,46,27),(20,92,22,100,27,77,25),
            (43,43,12,52,48,32,22),(18,54,27,100,23,44,28),(36,57,35,58,43,41,22),
            (16,91,31,99,25,75,29),(14,54,9,101,22,43,28)],
    'tutu_kitten':[(41,53,32,100,47,41,20),(16,68,17,99,23,55,25),(18,96,18,100,25,82,25),
            (42,55,16,65,48,43,20),(16,65,28,101,25,51,24),(35,64,31,67,41,53,20),
            (17,94,35,100,25,82,26),(15,65,9,99,23,54,24)],
    'black':[(42,50,37,100,46,35,21),(16,62,17,101,23,48,24),(13,84,17,100,26,69,26),
            (45,50,16,64,47,37,20),(20,50,34,100,29,40,22),(38,58,36,62,43,45,20),
            (22,94,31,100,30,77,26),(17,66,10,100,25,53,26)],
    'white':[(42,55,32,100,46,44,20),(20,66,13,100,25,55,24),(18,93,22,101,23,81,25),
            (44,55,17,60,48,43,19),(24,56,35,100,28,45,22),(37,59,35,64,41,48,20),
            (26,91,37,99,31,80,25),(16,65,9,100,23,53,24)],
    'white_kitten':[(55,46,36,99,57,31,22),(21,57,14,99,28,44,25),(19,82,20,100,26,69,26),
            (47,48,13,57,50,33,22),(18,55,28,101,26,40,26),(40,58,37,66,44,45,21),
            (23,90,34,99,30,75,26),(18,62,11,100,27,47,26)]}
CAT_RIGS={family:{pose:_rig(row) for pose,row in zip(POSES,rows)} for family,rows in _CAT_MARKS.items()}
DOG_RIGS={pose:_rig(row) for pose,row in {
    'stand':(30,38,27,99,33,26,25),'carry':(95,48,95,98,86,33,28),
    'sniff':(85,94,68,99,82,77,25),'drop':(85,94,68,99,82,77,25),
    'walk':(96,42,85,100,89,29,30),'run':(97,41,87,100,90,29,30)}.items()}

# Contact marks use rehearsal time in seconds. A glance or a feint has no physical target.
# Columns: time, initiating actor (0 outgoing), anchor, receiving anchor, gesture.
IMPACTS={
    ('burger','tutu'):(1.42,1,'paw','head','tap'),
    ('tutu','burger'):(1.56,0,'paw','ball','ball'),
    ('burger','black'):(1.12,1,'paw','shoulder','tap'),
    ('black','burger'):(1.44,1,'nose','paw','sniff'),
    ('burger','white'):(1.54,1,'nose','nose','hiss'),
    ('white','burger'):(.66,0,'nose',None,'peek'),
    ('tutu','black'):(1.75,1,'paw','tail','tap'),
    # The shuffle is a shove, not a meeting of two landmarks: locking hip to hip pulled 小黑 across him.
    ('black','tutu'):(1.50,1,'hip',None,'nudge'),
    ('tutu','white'):(1.17,1,'nose','nose','quiet_hiss'),
    ('white','tutu'):(1.98,0,'nose',None,'pass'),
    ('black','white'):(1.97,1,'nose','nose','bump'),
    ('white','black'):(1.80,0,'paw',None,'pounce')}
HOLD=.08
PREP=.10
STAGE_WIDTH=736

def _unit(t):
    return min(1.,max(0.,t))

def _ease(t):
    v=_unit(t)
    return v*v*(3-2*v)

def _window(t,start,end,ramp=ACT_RAMP):
    return _ease((t-start)/ramp)*(1-_ease((t-end)/ramp))

def _keyed(points,t):
    for (a,va),(b,vb) in zip(points,points[1:]):
        if t<b:return va+(vb-va)*_ease((t-a)/(b-a))
    return points[-1][1]

def acting(pair,index,t):
    """One actor's secondary motion at rehearsal time t (see ACTING); every cue eases in and out."""
    cues=ACTING.get(pair,({},{}))[index]
    out=dict(forward=0.,down=0.,ears=0.,tail=0.,swing=0.,lid=0,sway=0.,squash=0.,lane=0.)
    for start,end,forward,down in cues.get('head',()):
        w=_window(t,start,end);out['forward']+=w*forward;out['down']+=w*down
    for start,end,amount in cues.get('ears',()):
        out['ears']+=_window(t,start,end)*amount
    for channel,key in (('wag','tail'),('swish','swing'),('sway','sway')):
        for start,end,size,hz in cues.get(channel,()):
            out[key]+=_window(t,start,end)*size*math.sin(math.tau*hz*(t-start))
    for start,end,share,hz in cues.get('bob',()):
        out['squash']+=_window(t,start,end)*share*max(0.,math.sin(math.tau*hz*(t-start)))
    for start,end,share in cues.get('tall',()):
        out['squash']-=_window(t,start,end,.18)*share
    for at in cues.get('blink',()):
        age=t-at
        if 0<=age<.2:out['lid']=max(out['lid'],2 if .06<=age<.14 else 1)
    for start,end in cues.get('shut',()):
        if start<=t<end:out['lid']=2
    if 'lane' in cues:out['lane']=_keyed(cues['lane'],t)
    out['ears']=max(-1.,min(1.,out['ears']))
    return out

_EYES={}
def _lidded(pet,name,level):
    """The painting with lids for a blink (features/blink.py), registered beside the pet's own blinks."""
    if not level:return name
    if name not in _EYES:
        stage=pet.state.stage
        _EYES[name]=(CAT_EYES.get(name) or
                     (find_eyes(pet.images[name],HEADS[stage]) if name==standing(pet.state.outfit,stage) else None))
    if not _EYES[name]:return name
    variant=f'{name}_blink{level}'
    if variant not in pet.images:pet.images[variant]=lidded(pet.images[name],_EYES[name],level)
    return variant

_RIGS={}
_BENT=OrderedDict()
BENT_CACHE=64

def actor_image(pet,d):
    """The painting an actor shows: its sprite, bent by its secondary motion when it has any."""
    image=pet.images[d.name]
    if not d.bend:return image
    key=(d.name,d.bend)
    if key in _BENT:
        _BENT.move_to_end(key)
        return _BENT[key]
    if d.bend[0]=='dog':
        _,stage,hx,hy,ears,tail=d.bend
        if (d.name,stage) not in _RIGS:_RIGS[d.name,stage]=HeadRig(image,stage)
        bent=_RIGS[d.name,stage].frame((hx,hy),ears,tail)
    else:
        _,family,swing=d.bend
        bent=cat_motion.petted_frame(image,cat_motion.RIGS[family],cat_motion.STAND_PARTS[family],0.,swing)
    _BENT[key]=bent
    if len(_BENT)>BENT_CACHE:_BENT.popitem(last=False)
    return bent

def settle_pose(who,pose):
    """The story pose a cat keeps for SETTLE_SECONDS after taking over, or None."""
    return pose if who!='burger' and pose in SETTLE_POSES else None

@dataclass
class Dancer:
    who:str
    name:str
    x:float
    ground:float
    lift:float
    w:int
    h:int
    flipped:bool
    depth:float
    opacity:float
    rig:dict
    lean:float=0.
    bend:tuple=()
    peek:bool=False

    def point(self,key):
        if key in ('hip','tail','shoulder'):
            side=1 if self.who!='burger' or not any(q in self.name for q in ('fetch','walk')) else -1
            u={'hip':.13,'tail':.28,'shoulder':-.09}[key]*side
            v={'hip':.26,'tail':.16,'shoulder':.47}[key]
        else:
            u,v=self.rig[key]
        return (round(self.x-self.w/2)+(.5+(-u if self.flipped else u))*self.w+self.lean*v*self.h,
                round(self.ground-self.lift)-v*self.h)

def plain_muzzle(image, anchor):
    """Recolour the painted ball and its edge, preserving the muzzle and its alpha silhouette."""
    art=image.copy()
    cx=round(art.width*(.5+anchor['ball'][0]))
    cy=round(art.height*(1-anchor['ball'][1]))
    radius=math.ceil(art.width*anchor['radius']*1.7)+3
    pixels=art.load()
    # Pickup paintings include a dark nose just above the ball. Keep neutral fur and
    # nose ink; sample adjacent pale cheek hair for the saturated paint underneath.
    fur=[]
    for y in range(max(0,cy-radius*3),min(art.height,cy-radius)):
        for x in range(max(0,cx-radius*2),min(art.width,cx+radius)):
            r,g,b,a=pixels[x,y]
            if a>220 and r>160 and max(r,g,b)-min(r,g,b)<52:
                fur.append((r,g,b))
    fur.sort(key=sum)
    middle=fur[len(fur)//3:2*len(fur)//3] or [(226,215,205)]
    paint={}
    for x in range(max(0,cx-radius),min(art.width,cx+radius+1)):
        for y in range(max(0,cy-radius),min(art.height,cy+radius+1)):
            r,g,b,a=pixels[x,y]
            if a and r-g>11 and g-b>7 and r-b>36:
                pixels[x,y]=(*middle[(x//3+2*y)%len(middle)],a)
                if a>=96 and r>130 and r-g>37 and g-b>18:
                    paint.setdefault(x,[]).append(y)
    # Restore the short chin at the upper rim. Below it the ball protrudes into
    # the background: trim its outside contour, never cut a disk through the jaw.
    if paint:
        xs=[x for x,rows in paint.items() if len(rows)>=2]
        if xs:
            left,right=min(xs),max(xs)
            for x in range(max(0,left-2),min(art.width,right+3)):
                rows=paint[min(xs,key=lambda v:abs(v-x))]
                top,bottom=min(rows),max(rows)
                edge=top+round(1+2*max(0,1-((2*x-left-right)/max(1,right-left))**2))
                end=min(art.height-1,bottom+4)
                if end<art.height-1 and pixels[x,end][3]>100:
                    continue
                for y in range(edge+1,end+1):
                    pixels[x,y]=(0,0,0,0)
                if pixels[x,edge][3]:
                    shade=middle[len(middle)//4]
                    pixels[x,edge]=(*(round(v*.86) for v in shade),pixels[x,edge][3])
    return art


TURN_SECONDS=.096

def turn_schedule(track, initial_right, contact):
    """Map actual facing changes onto the wall clock, keeping the hit stop motionless."""
    turns=[]
    right=initial_right
    for moment in sorted({row[0] for row in track}|({.12} if initial_right is not None else set())):
        facing=bool(sample(track,moment)[3])
        if initial_right is not None and moment<.12:
            continue
        if right is not None and facing!=right:
            when=moment if moment<contact else moment+HOLD
            if moment<contact:when=min(when,contact-TURN_SECONDS/2)
            else:when=max(when,contact+HOLD+TURN_SECONDS/2)
            turns.append((when,facing))
        right=facing
    return turns


def turn_pose(turns, elapsed):
    for mark,_ in turns:
        distance=(elapsed-mark)/(TURN_SECONDS/2)
        if abs(distance)<=1:
            arc=1-_ease(abs(distance))
            landing=math.sin(math.pi*_unit((distance-.52)/.48))
            return 1-.45*arc,7*arc,.065*landing
    return 1.,0.,0.


def _frame(state,who,pose,t,images,fetch):
    name=sprite(state,who,pose,t)
    if who!='burger':
        family,key=name.rsplit('_',1)
        return name,CAT_RIGS[family].get(key,CAT_RIGS[family]['sit']),False
    walking=pose in ('sniff','drop','carry','walk','run')
    rig=DOG_RIGS.get(pose,DOG_RIGS['stand'])
    if pose in ('sniff','drop','carry'):
        ball=fetch[name]['ball']
        # Fetch paintings have different cropping for each outfit and age. The mouth
        # sits just above the painted ball; the forehead follows the mouth for pickup.
        rig=dict(rig);rig['ball']=tuple(ball)
        rig['nose']=(ball[0],ball[1]+fetch[name]['radius']*1.10)
        if pose=='sniff':rig['head']=(ball[0]-.04,rig['nose'][1]+.15)
        if pose in ('sniff','drop'):
            plain=name+'_handoff_plain'
            if plain not in images:
                images[plain]=plain_muzzle(images[name],fetch[name])
            name=plain
    return name,rig,walking

@lru_cache(maxsize=48)
def _track_turns(pair,index,initial):
    return turn_schedule(HANDOFFS[pair][index],initial,IMPACTS[pair][0])


def choreography(pet,target,elapsed):
    pair=(pet.state.companion,target)
    beat,initiator,tip,other,kind=IMPACTS[pair]
    # During the hold every channel, including the gait frame and effects, sees the same clock.
    phase=elapsed-beat
    t=elapsed if phase<0 else beat+max(0.,phase-HOLD)
    approach=_ease((t-beat+.18)/.18)
    release=_ease((t-beat)/.23)
    lock=approach*(1-release)
    recoil=math.sin(math.pi*_unit((t-beat)/.40))*(1-_unit((t-beat)/.55))
    prep=math.sin(math.pi*_unit((t-beat+PREP)/PREP))
    width=pet.width;center=width/2
    anchor=pet.handoff_foot
    center+= (anchor-center)*(1-_ease(t/.55)+_ease((t-3.35)/.55))
    floor=275+pet.handoff_floor_shift
    dancers=[]
    for index,(who,track) in enumerate(zip(pair,HANDOFFS[pair])):
        x,lift,pose,right=sample(track,t)
        act=acting(pair,index,t)
        visibility=1.
        if index==1:visibility=_ease(t/.28)
        else:
            last=track[-1][0]
            visibility=1-_ease((t-last+.22)/.22)
        if pose=='off':visibility=0.
        # While the actor passes behind its partner the feet climb an arc, not a straight horizontal line.
        arc=math.sin(math.pi*_unit((t-.48)/2.48))
        depth=(.65*arc if (pair==('burger','black') and index==1 or
                              pair==('black','white') and index==0) else .10*arc)
        if kind=='pass':depth*=1.25
        depth+=.54*(1-visibility)+act['lane']
        stride=pose in ('walk','run','stride')
        if who==pair[0] and t<.12:pose='stand';right=not pet.facing.left
        # The cat keeps its last story pose into the pet window (settle_pose); 汉堡 is standing already.
        if who==target and elapsed>DURATION-.15:
            right=track[-1][3]
            if who=='burger':pose='stand'
        # Stage the contact painting before its mark, so the paw leads the body.
        if beat-.13<=t<=beat+.12:
            if index==initiator and tip=='paw' and who!='burger':pose='paw'
            if kind=='bump':pose='crouch'
            if pair==('burger','tutu') and who=='burger' and pet.state.stage==BIG:pose='look'
            if index==initiator and 'hiss' in kind:pose='hiss'
            if kind=='ball' and index!=initiator:pose='sit'
            if kind=='sniff' and index!=initiator:pose='paw'
        name,rig,art_right=_frame(pet.state,who,pose,t,pet.images,pet.fetch.anchors)
        bend=()
        if who=='burger' and pose in ('look','sit','stand'):
            name=_lidded(pet,name,act['lid'])
            # Her paintings face left: forward is towards smaller x.
            shape=(round(-act['forward']),round(act['down']),round(act['ears'],1)+0.,round(act['tail']))
            if any(shape):bend=('dog',pet.state.stage,*shape)
        elif who!='burger' and pose=='stand':
            name=_lidded(pet,name,act['lid'])
            swing=round(act['swing']/.03)*.03
            if swing:bend=('cat',sprite(pet.state,who,'stand',0).rsplit('_',1)[0],swing)
        drawing=handoff_drawing(pet,pair,index,t)
        if drawing:
            # Its own painting for this moment, at the scale of the standing paintings and facing left unflipped.
            name,bend,art_right='handoff_'+drawing[0],(),False
            # 汉堡's drawings are fitted to her standing painting; a fetch frame's rig faces the other way.
            if who=='burger':rig=DOG_RIGS['stand']
        sign=1 if right else -1
        size=desktop_size(pet.state,who)
        if who=='burger' and art_right:size*= AGE_SCALE[pet.state.stage]
        size*=min(1.,width/STAGE_WIDTH)*(1-.21*depth)
        initial=not pet.facing.left if index==0 else None
        turns=_track_turns(pair,index,initial)
        turn,hop,landing=turn_pose(turns,elapsed)
        right=initial if initial is not None else bool(sample(track,0)[3])
        for mark,new_right in turns:
            if elapsed>=mark:right=new_right
        if drawing and drawing[1] is not None:
            # A drawing that sets its own facing does not turn, so the turn's squash would only flicker.
            right=drawing[1];turn,hop,landing=1.,0.,0.
        sign=1 if right else -1
        gait=math.sin(2*math.pi*t*5) if stride else 0
        squash=((-.028 if pose=='look' else 0)+.035*max(0.,gait)+(.08*prep if index==initiator else .12*recoil)
                +act['squash'])
        if kind=='ball' and index!=initiator:
            x+=65*_ease((t-1.13)/.30)*(1-_ease((t-2.04)/.58))
            depth+=.23*lock
        if index==initiator:x-=sign*10*prep
        if index!=initiator and kind not in ('quiet_hiss','pass','ball'):x+=(-1 if index==0 else 1)*24*recoil
        if kind=='bump' and index==initiator:x+=15*recoil
        if kind=='pounce' and index==initiator:lift+=26*recoil
        x+=act['sway']
        x+=art_shift(pet,pair,index,t)
        x=center+(x-140)*min(1.20,(width-40)/600)+sign*2*gait
        dancers.append(Dancer(who,name,x,floor-45*depth,lift+abs(gait)*2+hop,
            max(1,round(size*max(.55,turn*(1+squash+landing)))),max(1,round(size*(1-squash-landing)*(1-.23*lock if who=='burger' and pose=='look' else 1))),
            bool(right)!=art_right,depth,visibility,rig,(.045+.015*gait)*sign if stride and who!='burger' else 0.,
            bend,pair in PEEKS and PEEKS[pair][0]==index and PEEKS[pair][1]<=t<PEEKS[pair][2]))
    if pair in PEEKS:
        index,_,until,side,reveal=PEEKS[pair]
        d=dancers[index]
        if d.peek:
            art=pet.images[d.name];l,_,r,_=art.getbbox()
            if d.flipped:l,r=art.width-r,art.width-l
            shown=_keyed(reveal,t)
            at=width-shown-l*d.w/art.width+d.w/2 if side=='right' else shown-r*d.w/art.width+d.w/2
            d.x+=(at-d.x)*(1-_ease((t-until+.2)/.2))
    a,b=dancers[initiator],dancers[1-initiator]
    # Disc separation on a common floor band. Depth permits a silhouette to occlude another lane.
    gap=dancers[1].x-dancers[0].x
    gap_needed=sum(d.w*d.rig['half'] for d in dancers)+4
    overlap=max(0.,gap_needed-abs(gap))*(1-_unit(abs(a.depth-b.depth)/.42))*(1-lock)
    split=math.copysign(overlap/2,gap)
    dancers[0].x-=split;dancers[1].x+=split
    if other and other!='ball':
        ax,ay=a.point(tip);bx,by=b.point(other)
        # The ignored hiss is said from a body's length away; 汉堡 gets it nose to nose.
        air_gap=90 if kind=='quiet_hiss' else 16 if 'hiss' in kind else 0
        dx=(bx-ax+math.copysign(air_gap,a.x-b.x))*lock/2
        a.x+=dx;b.x-=dx
        # Raise the lower landmark; neither actor sinks through the contact plane.
        if 'hiss' not in kind:
            if ay>by:a.lift+=(ay-by)*lock
            else:b.lift+=(by-ay)*lock
    for d in dancers:
        if not d.peek:d.x=min(width-d.w/2,max(d.w/2,d.x))
    # Clamp the visible paintings together. Clamping padded PNG rectangles independently
    # would pull touching noses apart when a lowered fetch head moves upward.
    visible=[d for d in dancers if d.opacity>.01 and not d.peek]
    high=pet.height;low=0
    for d in visible:
        art=pet.images[d.name];box=art.getbbox()
        high=min(high,d.ground-d.lift-d.h+box[1]*d.h/art.height)
        low=max(low,d.ground-d.lift-d.h+box[3]*d.h/art.height)
    offset=max(0,2-high)-max(0,low-pet.height+2)
    for d in dancers:d.ground+=offset
    return dancers,t,kind

@lru_cache(maxsize=192)
def _foot_shadow(radius,strength):
    # A feathered contact shadow: densest under the feet, fading to nothing at the ellipse's edge.
    ry=max(2,round(radius*.14))
    alpha=Image.new('L',(2*radius+1,2*ry+1))
    alpha.putdata([round(255*max(0.,1-((x-radius)/radius)**2-((y-ry)/ry)**2)**1.6*strength/12)
                   for y in range(alpha.height) for x in range(alpha.width)])
    im=Image.new('RGBA',alpha.size,(110,104,92,255))
    im.putalpha(alpha)
    return im

def _shadow(pet,d):
    strength=_unit(1-d.lift/110)*d.opacity
    if strength<=.05:return
    radius=max(3,round(d.w*d.rig['half']*(.55+.33*strength)))
    art=_foot_shadow(radius,max(1,round(5*strength)))
    photo=canvas_image(art,pet.root,'handoff_shadow_'+d.who);pet.handoff_photos.append(photo)
    pet.desktop.create_image(round(d.x),round(d.ground-d.h*.035),image=photo,tags='handoff_shadow')

def _paint_actor(pet,d):
    im=actor_image(pet,d).resize((d.w,d.h),Image.Resampling.BILINEAR)
    if d.flipped:im=ImageOps.mirror(im)
    if d.lean:
        im=im.transform(im.size,Image.Transform.AFFINE,(1,d.lean,-d.lean*d.h,0,1,0),Image.Resampling.BILINEAR)
    alpha=im.getchannel('A')
    if d.depth>.03:im=Image.blend(im,Image.new('RGBA',im.size,'#D7DCD4'),.17*d.depth)
    if d.opacity<1:alpha=alpha.point(lambda a:round(a*d.opacity))
    if d.peek:
        # Round the edge of the stage the actor fades out instead of ending at a hard line.
        left=round(d.x-d.w/2)
        ramp=Image.new('L',(d.w,1))
        ramp.putdata([round(255*_unit(min((left+c)/FEATHER,(pet.width-left-c)/FEATHER))) for c in range(d.w)])
        alpha=ImageChops.multiply(alpha,ramp.resize((d.w,d.h)))
    im.putalpha(alpha)
    photo=canvas_image(im,pet.root,'handoff_actor_'+d.who);pet.handoff_photos.append(photo)
    pet.desktop.create_image(round(d.x-d.w/2),round(d.ground-d.lift)-d.h,image=photo,anchor='nw',
                             tags=('handoff_actor','handoff_'+d.who))

@lru_cache(maxsize=2)
def _bubble_art(text):
    art=Image.new('RGBA',(56,52))
    draw=ImageDraw.Draw(art)
    draw.rounded_rectangle((2,2,53,42),radius=14,fill='#FFFDF6',outline='#573C40',width=3)
    draw.polygon(((17,39),(15,49),(29,40)),fill='#FFFDF6')
    draw.line(((17,41),(15,49),(28,41)),fill='#573C40',width=3)
    for family in ('msyhbd.ttc','PingFang.ttc','NotoSansCJK-Bold.ttc','DejaVuSans.ttf'):
        try:
            font=ImageFont.truetype(family,36)
            break
        except OSError:
            continue
    else:font=ImageFont.load_default()
    draw.text((28,22),text,font=font,fill='#A94437',anchor='mm')
    return art


def callout(pet,x,y,text,age):
    scale=(.6+.55*_ease(age/.08) if age<.08 else 1.15-.15*_ease((age-.08)/.04))
    image=_bubble_art(text).resize((round(56*scale),round(52*scale)),Image.Resampling.LANCZOS)
    if age>.52:
        fade=1-_unit((age-.52)/.12)
        image.putalpha(image.getchannel('A').point(lambda a:round(a*fade)))
    x=min(pet.width-image.width/2,max(image.width/2,x))
    y=min(pet.height-image.height/2,max(image.height/2,y))
    # One slot per text: the hiss shows「哈」and「!」in the same frame.
    photo=canvas_image(image,pet.root,'handoff_callout_'+text)
    pet.handoff_photos.append(photo)
    pet.desktop.create_image(round(x),round(y),image=photo,tags='handoff_effect')


def draw_handoff(pet,target,elapsed):
    actors,t,kind=choreography(pet,target,elapsed)
    beat,initiator,tip,other,_=IMPACTS[pet.state.companion,target]
    c=pet.desktop;pet.handoff_photos=[]
    for d in actors:_shadow(pet,d)
    for d in sorted(actors,key=lambda actor:-actor.depth):
        if d.opacity>.01:_paint_actor(pet,d)
    striker=actors[initiator];receiver=actors[1-initiator]
    x,y=striker.point(tip);direction=1 if receiver.x>x else -1
    age=t-beat
    if kind=='ball' and 1.18<=t<2.43:
        # After the drop the ball stays put until the paw strikes its left edge.
        if age<=0:
            drop=pet.handoff_ball
            if drop is None:
                ball_name=fetch_asset(pet.state.outfit,pet.state.stage,'drop')
                u,v=pet.fetch.anchors[ball_name]['ball']
                drop=(receiver.x-u*receiver.w,receiver.ground-v*receiver.h)
                pet.handoff_ball=drop
            f=_ease((t-1.26)/.30)
            px=drop[0]*(1-f)+(x+6)*f;py=drop[1]*(1-f)+y*f-8*math.sin(math.pi*f)
            pet.handoff_ball_hit=(px,py)
        else:
            px,py=pet.handoff_ball_hit or (x+6,y)
            px+=220*age;py=min(striker.ground-8,py+180*age*age)-abs(math.sin(age*15))*max(0,9-14*age)
        px=min(pet.width-8,max(8,px));c.create_oval(px-6,py-6,px+6,py+6,fill='#E4A043',outline='#996336',tags='handoff_ball')
    effect_age=elapsed-beat
    if 0<=effect_age<.64 and ('hiss' in kind or kind=='peek'):
        bx,by=receiver.point('head')
        callout(pet,x-direction*22,y-39,'哈' if 'hiss' in kind else '!',effect_age)
        if kind=='hiss':callout(pet,bx+direction*31,by-42,'!',effect_age)
    if 0<=effect_age<.28:
        q=effect_age/.28
        if kind in ('tap','bump','ball'):
            # Leave the touching paw/noses visible inside the ring.
            for j in range(6):
                angle=j*math.tau/6-.5
                inner=11+13*q;outer=inner+13*(1-q)+3
                line=(x+math.cos(angle)*inner,y+math.sin(angle)*inner,
                      x+math.cos(angle)*outer,y+math.sin(angle)*outer)
                c.create_line(*line,fill='#814D34',width=4,tags='handoff_effect')
                c.create_line(*line,fill='#FFDE83',width=2,tags='handoff_effect')
        if kind in ('pounce','bump'):
            for j in range(3):
                yy=y-14+j*8
                c.create_line(x-direction*(39+10*q),yy,x-direction*14,yy-2,
                              fill='#8B6259',width=3,tags='handoff_effect')
    if .22<=age<=.43 and kind in ('tap','hiss','bump','pounce','pass'):
        q=(age-.22)/.21
        for i in (-2,-1,1,2):
            u=receiver.x+i*(4+q*6);v=receiver.ground-7-math.sin(q*math.pi)*abs(i)*3
            c.create_oval(u-2,v-1,u+2,v+1,outline='',fill='#BFAB92',tags='handoff_dust')



def desktop_pose(pet, typing, now):
    if pet.action == 'sleep' or pet.napping and pet.action is None:
        return 'sleep'
    if pet.action in ('feed','water','meal','snack'):
        return 'crouch'
    if pet.action == 'pet' or pet.petting.active(now):
        return 'rub'
    if pet.action == 'gift':
        return 'groom'
    if pet.action == 'tap':
        return 'hiss'
    if typing or pet.jobs.graph == 'type':
        return 'type'
    if pet.jobs.graph == 'walk' or pet.action == 'walk':
        return 'walk'
    settle = getattr(pet, 'settle', None)
    if settle and pet.action is None and now < settle[1]:
        return settle[0]
    return 'stand' if pet.action is None else 'sit'

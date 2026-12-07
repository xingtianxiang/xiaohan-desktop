"""Desktop cat motion, registered to each companion's original 256px paintings."""
import math
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from features.body_motion import now_and_then


@dataclass(frozen=True)
class CatRig:
    paws: tuple
    toes_y: int
    head: tuple
    lift: int
    lean: int
    accent: str


# Paw centres on the sitting painting, and muzzle centre on the standing painting.
RIGS = {
    'tutu': CatRig((102, 123), 243, (65, 116), 10, 7, '#baa5be'),
    'tutu_kitten': CatRig((85, 109), 240, (64, 124), 8, 8, '#baa5be'),
    'black': CatRig((94, 102), 232, (49, 110), 6, 10, '#87aaa2'),
    'white': CatRig((82, 99), 239, (47, 130), 9, 7, '#97b3cc'),
    'white_kitten': CatRig((146, 175), 181, (56, 112), 7, 8, '#97b3cc'),
}


# Ear tips, and the tail's root and tip, on the standing paintings the cats are petted in (read off 2x proofs).
STAND_PARTS = {
    'tutu': dict(ears=((47, 75), (97, 80)), tail=((190, 165), (215, 235))),
    'tutu_kitten': dict(ears=((49, 72), (111, 82)), tail=((196, 150), (219, 225))),
    'black': dict(ears=((28, 78), (69, 87)), tail=((190, 140), (238, 190))),
    'white': dict(ears=((31, 94), (76, 106)), tail=((165, 174), (235, 189))),
    'white_kitten': dict(ears=((18, 64), (89, 75)), tail=((159, 149), (239, 189))),
}
# Petted, the ears fold back outward and down by this much (px) and the tail swings faster and wider.
EAR_FOLD = (4., 6.)
EAR_REACH = 15.
TAIL_REACH = 28.
IDLE_SWING = (.07, .5)  # radians, Hz; two slow swishes every IDLE_SWING_EVERY seconds
IDLE_SWING_EVERY = 10.
PETTED_SWING = (.22, 2.6)


def keyboard_board(rig, flip=False):
    centre = sum(rig.paws) / 2
    if flip:
        centre = 256 - centre
    return dict(left=centre-68, right=centre+68, front=(0, rig.toes_y-2), depth=24)


def bend(image, offset, step=16):
    # An inverse mesh gives adjacent cells the same edges and keeps planted feet fixed.
    mesh = []
    for y in range(0, 256, step):
        for x in range(0, 256, step):
            quad = []
            for u,v in ((x,y),(x,y+step),(x+step,y+step),(x+step,y)):
                dx,dy = offset(u,v)
                quad.extend((u-dx,v-dy))
            mesh.append(((x,y,x+step,y+step),quad))
    return image.transform(image.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)


def tail_swing(now, petting):
    """Tail angle in radians: a slow idle sway that a petting hand (0 to 1) turns into a quick swish."""
    idle = IDLE_SWING[0]*now_and_then(now, IDLE_SWING[1], 2, IDLE_SWING_EVERY)
    petted = PETTED_SWING[0]*math.sin(math.tau*PETTED_SWING[1]*now)
    return idle*(1-petting)+petted*petting


def petted_frame(image, rig, parts, strength, swing):
    """The standing painting leaning into a hand (strength 0 to 1), ears folded by as much, tail at swing radians."""
    hx,hy = rig.head
    (bx,by),(tx,ty) = parts['tail']
    length = math.hypot(tx-bx, ty-by)
    ux,uy = (tx-bx)/length, (ty-by)/length
    centre = sum(x for x,_ in parts['ears'])/2
    def offset(x,y):
        weight = math.exp(-((x-hx)/82)**2-((y-hy)/75)**2)*min(1.,max(0.,(238-y)/50))
        dx,dy = -rig.lean*strength*weight, -rig.lift*strength*weight
        for ex,ey in parts['ears']:
            reach = max(0., 1-math.hypot(x-ex, y-ey)/EAR_REACH)**1.5*strength
            dx += math.copysign(EAR_FOLD[0], ex-centre)*reach
            dy += EAR_FOLD[1]*reach
        along = ((x-bx)*ux+(y-by)*uy)/length
        across = abs((x-bx)*uy-(y-by)*ux)
        if along > 0 and across < TAIL_REACH and swing:
            # Swing about the root, growing towards the tip and fading off the tail's sides.
            angle = swing*min(1., along)**1.3*(1-across/TAIL_REACH)
            rx,ry = x-bx, y-by
            dx += rx*(math.cos(angle)-1)-ry*math.sin(angle)
            dy += rx*math.sin(angle)+ry*(math.cos(angle)-1)
        return dx,dy
    return bend(image, offset, 8)


def type_frame(image, rig, beat):
    board = keyboard_board(rig)
    left,right = board['left'],board['right']
    front = board['front'][1]
    top = front-board['depth']
    centre = (left+right)/2
    active = None if beat == 0 else (beat-1)//4
    press = (0, .43, 1., .48, .13)[0 if beat == 0 else 1+(beat-1)%4]
    frame = image.copy()
    draw = ImageDraw.Draw(frame)
    if rig.toes_y < 200:
        for x in (left+12,right-15):
            draw.rounded_rectangle((x,front,x+5,243),2,fill='#958879')
    draw.rounded_rectangle((left-2,top-4,right+2,front+8),6,fill='#776e66')
    draw.rounded_rectangle((left-2,top-5,right+2,front+4),6,fill='#d6caba',outline='#887e74')
    for row in range(3):
        for col in range(10):
            x=left+6+col*12.5
            y=top-1+row*7
            lit = active is not None and row==1 and col==(3 if active==0 else 5) and press>.7
            draw.rounded_rectangle((x,y+int(lit),x+10,y+5),2,fill=rig.accent if lit else '#fbf4e6')
    draw.rounded_rectangle((centre-19,front-3,centre+19,front+1),2,fill='#f8efdf')
    # Composite fur from the actual forelegs over the keys; move each toe independently.
    # Crop at the wrist so the shoulder remains joined to the original sitting body.
    for side,px in enumerate(rig.paws):
        lift = round(4 + (0 if active != side else 8*(1-press)))
        dx = (-5 if side==0 else 5) if rig is RIGS['black'] else 0
        mask=Image.new('L',image.size)
        ImageDraw.Draw(mask).ellipse((px-10,rig.toes_y-36,px+10,rig.toes_y+2),fill=255)
        paw=image.copy()
        paw.putalpha(ImageChops.multiply(image.getchannel('A'),mask.filter(ImageFilter.GaussianBlur(1))))
        frame.alpha_composite(paw,(dx,-lift))
    return frame


def interaction_art(pet, base, pose, now):
    """The sitting painting at the keyboard; pose is always 'type' (petting bends the standing art instead)."""
    rig = RIGS[base.rsplit('_',1)[0]]
    keyboard = pet.typing.keyboard
    age = max(0.,now-keyboard.last_activity)
    if pet.jobs.graph == 'type' and age >= .8:
        age = now % .32
        side = int(now/.32)%2
    else:
        side = keyboard.count%2
    beat = 1+side*4+min(3,int(age/.045)) if age < .18 else 0
    name = f'{base}_typing_{beat}'
    if name not in pet.images:
        pet.images[name] = type_frame(pet.images[base],rig,beat)
    return name

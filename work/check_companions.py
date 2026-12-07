"""Exercise all twelve desktop partner changes from the Tk launcher using a temporary save.

Windows: python work/check_companions.py <output-directory>
"""
import argparse
import ctypes
from pathlib import Path
import sys
import subprocess
import tempfile
import time
import tkinter as tk

from PIL import Image

APP = Path(__file__).resolve().parents[1]/'outputs/XiaohanDesktop'
sys.path.insert(0, str(APP))
from core.state import BIG, STAGES, COMPANIONS, PetState
from features.companions import HANDOFFS
from shell.pet_window import DesktopPet


def orange_at_rendered_muzzle(pet, actor):
    import colorsys
    from shell.compositor import picture
    item=pet.desktop.find_withtag('handoff_burger')[0]
    name=pet.desktop.itemcget(item,'image')
    photo=next(ref for ref in pet.handoff_photos if str(ref)==name)
    raster=picture(photo)
    u,v=actor.rig.get('ball',actor.rig['nose'])
    x=round((.5+(-u if actor.flipped else u))*actor.w);y=round((1-v)*actor.h)
    radius=max(5,round(actor.w*.055))
    count=0
    for r,g,b,a in raster.crop((x-radius,y-radius,x+radius+1,y+radius+1)).getdata():
        hue,sat,val=colorsys.rgb_to_hsv(r/255,g/255,b/255)
        count+=a>=128 and 13<=hue*360<=48 and sat>=.39 and val>=.46
    return count


def check_stage_motion(pet, root, route):
    from math import dist
    from features import companions as motion
    starting_age = pet.state.stage
    pet.state.unlocked_stage=BIG
    for stage in range(len(STAGES)):
        pet.select_stage(stage)
        errors=[];holds=[];turn_scales=[];mouth_counts=[]
        for target in route:
            source=pet.state.companion
            root.update_idletasks()
            home=(root.winfo_rootx(),root.winfo_rooty())
            pet.switch_partner(target)
            mark,index,tip,other,kind=motion.IMPACTS[source,target]
            start=pet.handoff[1]
            assert pet.width>280
            for j,tr in enumerate(HANDOFFS[source,target]):
                turns=motion.turn_schedule(tr,not pet.facing.left if j==0 else None,mark)
                for turn_at,_ in turns:
                    scale,hop,_=motion.turn_pose(turns,turn_at)
                    assert .55-1e-6<=scale<=.56 and 6<=hop<=8
                    turn_scales.append(scale)
            for step in range(round(motion.DURATION*50)+1):
                at=min(motion.DURATION-.001,step/50)
                actors,_,_=motion.choreography(pet,target,at)
                for d in actors:
                    # A peek (companions.PEEKS) is cut by the stage edge on purpose.
                    if d.opacity<=.01 or d.peek:continue
                    im=pet.images[d.name];l,top,r,b=im.getbbox()
                    if d.flipped:l,r=im.width-r,im.width-l
                    left=round(d.x-d.w/2);upper=round(d.ground-d.lift)-d.h
                    assert left+l*d.w/im.width>=-1 and left+r*d.w/im.width<=pet.width+1,(stage,source,target,at)
                    assert upper+top*d.h/im.height>=-1 and upper+b*d.h/im.height<=pet.height+1,(stage,source,target,at)
            for sample_time in (mark-.10,mark,mark+.04,mark+.0799,mark+.14):
                pet.render(start+sample_time);root.update_idletasks()
                assert pet.desktop.find_withtag('handoff_actor')
            if (source,target) in (('burger','tutu'),('burger','white'),('black','burger')):
                at=1.56 if target=='white' else 1.44
                pet.render(start+at)
                actor=next(d for d in motion.choreography(pet,target,at)[0] if d.who=='burger')
                count=orange_at_rendered_muzzle(pet,actor)
                assert count==0,(stage,source,target,count)
                mouth_counts.append(count)
            first=motion.choreography(pet,target,mark)[0]
            same=0
            for ms in range(100):
                if motion.choreography(pet,target,mark+ms/1000)[1]==mark:same+=1
            assert 79<=same<=81,(kind,same)
            holds.append(same-1)  # elapsed between first and last identical millisecond sample
            if other and other!='ball' and 'hiss' not in kind:
                errors.append(dist(first[index].point(tip),first[1-index].point(other)))
            if kind=='ball':
                pet.render(start+mark);ax,ay=pet.handoff_ball_hit
                x,y=first[index].point(tip);errors.append(dist((ax-6,ay),(x,y)))
            pet.render(start+motion.DURATION+.01);root.update_idletasks()
            assert pet.width==280 and (root.winfo_rootx(),root.winfo_rooty())==home
            assert pet.state.companion==target
        assert len(mouth_counts)==3
        print('stage %d: mouth orange pixels %s; turn minimum %.2f; apex 7 px; turn 96 ms'%
              (stage,mouth_counts,min(turn_scales)),flush=True)
        assert max(errors)<=2
        print('stage %d: 12/12; hold %d–%d ms; anchor max %.2f px; bounds & return OK'%
              (stage,min(holds),max(holds),max(errors)),flush=True)
    pet.select_stage(starting_age)



def run(out):
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    out.mkdir(exist_ok=True,parents=True)
    route = ('white','black','white','tutu','black','burger','black','tutu','white','burger','tutu','burger')
    with tempfile.TemporaryDirectory(prefix='xiaohan-desktop-partners-') as folder:
        path = Path(folder)/'pet.json'
        root = tk.Tk()
        root.withdraw()
        pet = DesktopPet(root,path)
        pet.typing.keyboard.stop()
        root.deiconify()
        pet.root.geometry('+320+180')
        # Solid test backdrop keeps the user's desktop out of the recording.
        pet.desktop.configure(bg='#e4edeb')
        root.update()
        def choose(who):
            pet.desktop.event_generate('<ButtonPress-1>',x=140,y=220)
            pet.desktop.event_generate('<ButtonRelease-1>',x=140,y=220)
            root.update()
            assert set(COMPANIONS) | {'feed','more'} <= pet.buttons.keys(), list(pet.buttons)
            pet.buttons[who].invoke()
        def shot():
            root.update_idletasks()
            pet.compositor.keep_frame = True
            pet.compositor.shown = None
            pet.compositor.present()
            frame = pet.compositor.frame
            background = Image.new('RGB', frame.size, '#e4edeb')
            background.paste(frame, mask=frame.getchannel('A'))
            return background
        frames, seen = [], set()
        try:
            choose('burger')
            assert pet.handoff is None
            for target in route:
                source = pet.state.companion
                choose(target)
                start = time.monotonic()
                recording = {source,target}=={'white','burger'}
                same_frame = False
                while pet.handoff:
                    root.update()
                    same_frame |= len(pet.desktop.find_withtag('handoff_actor'))==2
                    if recording:
                        frames.append(shot())
                    assert time.monotonic()-start < 7, target
                    time.sleep(.075)
                assert same_frame and pet.state.companion == target
                assert PetState.load(path).companion == target
                if target != 'burger':
                    assert pet.hit and pet.hit[3].startswith(target+'_'), pet.hit
                if recording:
                    frames.extend([shot()]*5)
                seen.add((source,target))
            assert seen==set(HANDOFFS)
            check_stage_motion(pet,root,route)
            choose('white')
            pet.render(pet.handoff[1]+4)
            assert pet.hit[3].startswith('white_kitten_')
            pet.state.unlocked_stage = BIG
            pet.select_stage(BIG)
            pet.render(time.monotonic())
            assert pet.hit[3].startswith('white_') and 'kitten' not in pet.hit[3]
            pet.state.values['food']=34
            assert pet.start_action('feed')
            pet.action_started-=20
            root.after(180,root.quit)
            root.mainloop()
            assert pet.state.values['food']>34 and pet.action is None
            pet.notice_until=0
            pet.render(time.monotonic())
            shot().save(out/'成年小白.png')
            frames[0].save(out/'小白与汉堡.gif',save_all=True,append_images=frames[1:],duration=85,loop=0)
        finally:
            pet.close()
        subprocess.run([sys.executable, '-B', __file__, '--reopen', str(path)], check=True)
    print('PASS 12 directed switches, current selection, both white forms, feeding, re-open')


def reopen(path):
    root=tk.Tk()
    root.withdraw()
    reopened=DesktopPet(root,path)
    try:
        reopened.render(time.monotonic())
        assert reopened.state.companion=='white' and reopened.hit[3].startswith('white_')
    finally:
        reopened.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path',type=Path)
    parser.add_argument('--reopen', action='store_true')
    args=parser.parse_args()
    if args.reopen: reopen(args.path)
    else: run(args.path)

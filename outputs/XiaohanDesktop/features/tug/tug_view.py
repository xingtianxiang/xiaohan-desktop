"""Draw the original red toy with a moveable grip for the user's end."""
import math
from statistics import median
from PIL import Image

from shell.desktop_platform import UI_FONT
from features.fetch.fetch_game import ramp
from features.outdoor.trip_view import INK, TEAL, draw_scene_button, pill
from features.tug.tug_game import GREEN_START, GREEN_END, SURGE_END, SURGE_START

TUG_SIZE = (384, 314)
TUG_EXIT = (304, 9, 372, 41)
TUG_RETRY = (142, 214, 242, 244)
CARD = (52, 78, 332, 252)
POSE_STEPS = 24
CORAL = '#c4514d'
ROUND_TEXT = {'player':'你赢了这局', 'dog':'小汉赢了这局', 'tie':'这局打平', 'idle':'踩准绿区才有拉力'}
MATCH_TEXT = {'player':'你赢了这场', 'dog':'小汉赢了这场', 'tie':'这场打平', 'idle':'踩准绿区才有拉力'}
# What she does once the match is over; her own drawing stays the same, so it is told.
AFTER_TEXT = {'player':'小汉不服气，咬着玩具还想再来', 'dog':'小汉叼着玩具得意地甩了甩头', 'tie':'小汉摇着尾巴，还没玩够'}
TAP_TEXT = {'perfect':'正中节拍','hit':'拉住了','early':'这拍按早了','late':'这拍按晚了',
            'held':'顶住了','slipped':'没顶住，被她拽过去了'}
HOST_SPOT = (350, 240, 62)


def toy_tip(image):
    # The dangling end is the rightmost red cloth in the play pose.
    pixels = image.load()
    candidates = []
    for y in range(image.height*3//5,image.height):
        for x in range(image.width*2//3,image.width):
            r,g,b,a = pixels[x,y]
            if a>=128 and r>g+32 and r>b+25:
                candidates.append((x,y))
    tip = max(x for x,_ in candidates)
    return tip,median(y for x,y in candidates if x>=tip-6)


def tug_pose(image, lean):
    """Move the body in either direction while pinning the painted feet."""
    if not lean:
        return image
    width,height = image.size
    xs = (*range(0,width,8),width)
    ys = (*range(0,height,8),height)
    nodes = {}
    for y in ys:
        for x in xs:
            hip = (1-ramp(x,70,119))*(1-ramp(y,164,208))
            neck = ramp(x,80,128)*(1-ramp(y,188,225))
            cloth = ramp(x,175,202)*ramp(y,188,226)
            if lean>0:
                dx=9*hip+29*neck+15*cloth
                dy=-25*hip+25*neck+13*cloth
            else:
                # The shoulder and muzzle give more than the tip of the toy.
                # Keep the end of the painted cloth clear of the sprite edge.
                cloth_travel=16-9*ramp(x,200,244)
                dx=7*hip+31*neck+cloth_travel*cloth
                dy=2*hip+9*neck+3*cloth
            nodes[x,y] = (x+lean*dx,y+lean*dy)
    mesh = []
    for top,bottom in zip(ys,ys[1:]):
        for left,right in zip(xs,xs[1:]):
            mesh.append(((left,top,right,bottom),
                         (*nodes[left,top],*nodes[left,bottom],*nodes[right,bottom],*nodes[right,top])))
    return image.transform(image.size,Image.Transform.MESH,mesh,Image.Resampling.BILINEAR)


def result_card(canvas):
    """The game cards' soft panel, made once per canvas."""
    if not hasattr(canvas, 'tug_card'):
        from PIL import ImageTk
        from features.minigames.game_view import soft_card
        canvas.tug_card = ImageTk.PhotoImage(soft_card(CARD[2]-CARD[0], CARD[3]-CARD[1]), master=canvas)
    return canvas.tug_card


def draw_tug(canvas, sprite, size, tip, rest_tip, match, paused, summary='', reward='', host=None, host_art=None,
             state=None, now=0.):
    game = match.round
    if host is not None:
        from features.minigames.host import draw_host
        x, feet, host_size = HOST_SPOT
        draw_host(canvas, host_art, state, host, now, x, feet, host_size, faces_right=False)
    center = 130 + 23*game.advantage+6*game.reach
    baseline = 241
    canvas.create_oval(center-58,baseline-15,center+55,baseline-3,fill='#e4e6d9',outline='')
    canvas.create_image(center,baseline,image=sprite,anchor='s',tags='tug_pet')
    left = center-size/2
    join_x = left + tip[0]*size/256
    join_y = baseline-size + tip[1]*size/256
    grip_x = min(TUG_SIZE[0]-28,left+rest_tip[0]*size/256+49+game.pull*35+game.advantage*9)
    grip_y = baseline-size+rest_tip[1]*size/256-8-game.pull*10
    sag = 9*(1-max(game.reach,game.brace))
    cord = (join_x-5,join_y, (join_x+grip_x)/2, (join_y+grip_y)/2+sag, grip_x-10,grip_y)
    canvas.create_line(*cord,fill='#733b36',width=12,smooth=True,capstyle='round',tags='tug_cord')
    canvas.create_line(*cord,fill='#c4514d',width=8,smooth=True,capstyle='round')
    canvas.create_line(*cord,fill='#e07867',width=2,smooth=True,capstyle='round')
    grip = (grip_x-15,grip_y-13,grip_x+15,grip_y+13)
    canvas.create_oval(*grip,fill='#fff4da',outline='#b44b45',width=6,tags='tug_grip')
    if game.pull>.18 and not paused:
        canvas.create_oval(grip_x-18,grip_y-16,grip_x+18,grip_y+16,outline='#f4d79b',width=2)

    pill(canvas,(12,10,287,70))
    canvas.create_text(27,25,text='拔玩具',anchor='w',fill=INK,font=(UI_FONT,12,'bold'))
    wins = match.wins
    canvas.create_text(90,25,text=f'第{len(match.rounds)}局 {wins["dog"]}:{wins["player"]}',anchor='w',
                       fill=INK,font=(UI_FONT,9),tags='tug_tally')
    remaining = math.ceil(game.duration-game.elapsed)
    if game.elapsed>0 and game.result is None:
        canvas.create_text(278,25,text=f'剩 {remaining} 秒',anchor='e',fill=INK,font=(UI_FONT,9))
    streak=game.best_combo if game.result else game.combo
    if streak>=2 and game.result is None:
        canvas.create_text(192,25,text=f'{streak} 连击',fill='#a34733',font=(UI_FONT,10,'bold'),tags='tug_combo')
    canvas.create_text(29,51,text='小汉',anchor='w',fill=INK,font=(UI_FONT,9))
    canvas.create_text(269,51,text='你',anchor='e',fill=INK,font=(UI_FONT,9))
    canvas.create_line(65,51,240,51,fill='#e0e9de',width=8,capstyle='round')
    middle = (65+240)/2
    canvas.create_line(middle,44,middle,58,fill='#839b91',width=1)
    marker = middle+game.advantage*80
    canvas.create_oval(marker-6,45,marker+6,57,fill=TEAL,outline='#fffaf0',width=1,tags='tug_score')
    draw_scene_button(canvas,TUG_EXIT,'× 退出','tug_exit')

    if paused:
        return
    if match.result is not None:
        canvas.create_image(CARD[0],CARD[1],image=result_card(canvas),anchor='nw',tags='tug_card')
        middle = (CARD[0]+CARD[2])/2
        if match.result == 'idle':
            canvas.create_text(middle,130,text=MATCH_TEXT['idle'],fill=INK,font=(UI_FONT,12,'bold'),tags='tug_result')
            canvas.create_text(middle,160,text='指针进绿区时按空格，她猛拉时按住',fill='#6f8580',font=(UI_FONT,9))
        else:
            canvas.create_text(middle,104,text=f'{match.score} 分',fill=TEAL,font=(UI_FONT,20,'bold'),tags='tug_result')
            canvas.create_text(middle,132,text=f'{MATCH_TEXT[match.result]} · {wins["dog"]}:{wins["player"]}',
                               fill=CORAL if match.result=='player' else INK,font=(UI_FONT,10,'bold'))
            canvas.create_text(middle,152,text=summary,fill='#a56a1e',font=(UI_FONT,9,'bold'),tags='tug_tier')
            canvas.create_text(middle,172,text=AFTER_TEXT[match.result],fill=INK,font=(UI_FONT,9))
            canvas.create_text(middle,194,text=reward,fill='#6f8580',font=(UI_FONT,8),width=256,justify='center')
        draw_scene_button(canvas,TUG_RETRY,'再来一场','tug_retry',active=True)
        return

    pill(canvas,(12,248,372,306))
    message = '按空格继续' if game.started else '按空格开始'
    if game.result is not None:
        message = f'{ROUND_TEXT[game.result]} · 按空格开始第 {len(match.rounds)+1} 局'
    timing_ready = game.running and not game.feedback and GREEN_START<=game.phase<=GREEN_END
    big_pull = game.surge_beat
    if game.running:
        if game.warning:
            message='她要猛拉了，下一拍按住空格'
        elif big_pull and game.phase<SURGE_END:
            message='顶住了……' if game.holding else '按住空格，顶住'
        else:
            message=TAP_TEXT.get(game.feedback,'现在按空格' if timing_ready else '指针进绿区时按空格')
    color = (CORAL if game.warning or big_pull and not game.holding else
             TEAL if timing_ready or game.feedback in ('perfect','hit','held') else INK)
    canvas.create_text(192,265,text=message,fill=color,font=(UI_FONT,10,'bold'),tags='tug_status')
    left,right,y = 34,350,288
    canvas.create_line(left,y,right,y,fill='#dce5db',width=9,capstyle='round',tags='tug_timing')
    if big_pull:
        # Her big pull is held through, from where it starts to where it ends.
        canvas.create_line(left+(right-left)*SURGE_START,y,left+(right-left)*SURGE_END,y,
                           fill='#e39a8a' if not game.holding else '#55a48a',width=9,capstyle='round',tags='tug_timing')
    else:
        glow = '#55a48a' if timing_ready else '#82b8a1'
        canvas.create_line(left+(right-left)*GREEN_START,y,left+(right-left)*GREEN_END,y,
                           fill=glow,width=9,capstyle='round',tags='tug_timing')
    marker = left+(right-left)*game.phase
    canvas.create_oval(marker-5,y-5,marker+5,y+5,fill='#fff9e9',outline=TEAL,width=2,tags='tug_beat')

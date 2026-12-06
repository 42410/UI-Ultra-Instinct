#!/usr/bin/env python3
"""
toonvid.py - code-based cartoon video engine in ONE file.
Vector cartoon characters (cat, dog, mouse + any colours) -> animated from a simple story JSON -> MP4 with synthesized music, sound effects,
optional spoken voices with lip-sync and subtitles.  No accounts, no uploads, no limits on length or number of videos.

SETUP (once)     pip install skia-python numpy pillow      and install ffmpeg (optional: espeak-ng for voices)
CHECK            python toonvid.py doctor
QUICK START      python toonvid.py example 04 -o talk.json        write an example story
                 python toonvid.py sheet talk.json                PNG preview of stills (seconds)
                 python toonvid.py render talk.json               -> talk.mp4
LONG VIDEOS      python toonvid.py random --minutes 10 --seed 7 --render -w 8
GITHUB           python toonvid.py github-setup                   GitHub Actions workflow: GitHub renders your videos in the cloud
MORE             python toonvid.py docs     (story format)      python toonvid.py list     (every pose/prop/sound name)
EXTEND           python toonvid.py plugin-template                add your own props, poses, characters, sounds (no need to edit this file)

Limits: flat 2D vector style (not photoreal/3D); 16:9; cat/dog/mouse species (colour variants unlimited); voices are robotic (espeak-ng).
"""
import os, sys, json, math, random, hashlib, subprocess, time, glob, shutil, importlib.util, wave, argparse
from multiprocessing import Pool
try:
    import numpy as np
    import skia
except ImportError as _e:
    sys.exit(f"Missing Python package ({_e}).  Run:  pip install skia-python numpy pillow")

# ################################################################################################
# REGISTRY  (everything - poses, props, sounds, music, backgrounds - is looked up by name here; plugins add to it)
# ################################################################################################
import types as _types
_PROPS, _FX, _BEH, _BGS, _SFX, _MUSIC = {}, {}, {}, {}, {}, {}
_POSES = {'quad': {}, 'mouse': {}}; _EXPRS = {}; _CHARS = {}
def _dec(d):
    def reg(name):
        def f(fn): d[name] = fn; return fn
        return f
    return reg
def _sfx_reg(name, gain=0.5):
    def f(fn): _SFX[name] = (fn, gain); return fn
    return f
def _pose_reg(kind, name, **params): _POSES[kind][name] = params
def _expr_reg(name, **params): _EXPRS[name] = params
def _char_reg(name, base, palette=None): _CHARS[name] = dict(base=base, palette=palette or {})
R = _types.SimpleNamespace(PROPS=_PROPS, FX=_FX, BEHAVIORS=_BEH, BGS=_BGS, SFX=_SFX, MUSIC=_MUSIC, POSES=_POSES, EXPRS=_EXPRS, CHARS=_CHARS,
                           prop=_dec(_PROPS), fx=_dec(_FX), behavior=_dec(_BEH), background=_dec(_BGS), sfx=_sfx_reg, music=_dec(_MUSIC),
                           pose=_pose_reg, expr=_expr_reg, character=_char_reg)


# ################################################################################################
# DRAWING: characters, props, backgrounds
# ################################################################################################
import skia, math, random
import numpy as np

W, H = 1280, 720

# ---------------------------------------------------------------- basics
def rgb(h, a=255):
    h = h.lstrip('#')
    a = int(max(0, min(255, a)))
    return skia.ColorSetARGB(a, int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

def lerp(a, b, k): return a + (b - a) * k
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def ease(k): k = clamp(k); return k * k * (3 - 2 * k)
def eout(k): k = clamp(k); return 1 - (1 - k) ** 3
def ein(k): k = clamp(k); return k ** 3
def back(k, s=1.9):
    k = clamp(k); return 1 + (s + 1) * (k - 1) ** 3 + s * (k - 1) ** 2
def seg(t, a, b): return clamp((t - a) / (b - a))
def mix(a, b, k): return {key: (lerp(a[key], b[key], k) if isinstance(a[key], (int, float)) else
                                 (tuple(lerp(x, y, k) for x, y in zip(a[key], b[key])) if isinstance(a[key], tuple) else b[key] if k > .5 else a[key]))
                          for key in a}

def P(color=None, style='fill', w=1, shader=None, blur=0):
    p = skia.Paint(AntiAlias=True)
    if shader is not None: p.setShader(shader)
    else: p.setColor(color)
    if style == 'stroke':
        p.setStyle(skia.Paint.kStroke_Style); p.setStrokeWidth(w)
        p.setStrokeCap(skia.Paint.kRound_Cap); p.setStrokeJoin(skia.Paint.kRound_Join)
    if blur: p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
    return p

OUT = rgb('#4a2410')
INK = rgb('#3a1a0a')

def ell(c, x, y, rx, ry, fill, rot=0, out=OUT, ow=4):
    rx = max(rx, .01); ry = max(ry, .01)
    c.save(); c.translate(x, y); c.rotate(rot)
    r = skia.Rect.MakeLTRB(-rx, -ry, rx, ry)
    if fill is not None: c.drawOval(r, P(fill))
    if out is not None and ow > 0: c.drawOval(r, P(out, 'stroke', ow))
    c.restore()

def make_blob(pts, smooth=True, closed=True):
    path = skia.Path()
    n = len(pts)
    if smooth:
        mids = [((pts[i][0] + pts[(i + 1) % n][0]) / 2, (pts[i][1] + pts[(i + 1) % n][1]) / 2) for i in range(n)]
        path.moveTo(*mids[-1])
        for i in range(n):
            path.quadTo(pts[i][0], pts[i][1], mids[i][0], mids[i][1])
    else:
        path.moveTo(*pts[0])
        for p in pts[1:]: path.lineTo(*p)
    if closed: path.close()
    return path

def blob(c, pts, fill, out=OUT, ow=4, smooth=True):
    path = make_blob(pts, smooth)
    if fill is not None: c.drawPath(path, P(fill))
    if out is not None and ow > 0: c.drawPath(path, P(out, 'stroke', ow))
    return path

def line(c, p0, p1, w, color, bend=0):
    path = skia.Path(); path.moveTo(*p0)
    if bend:
        mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]; L = math.hypot(dx, dy) + 1e-6
        path.quadTo(mx - dy / L * bend, my + dx / L * bend, *p1)
    else: path.lineTo(*p1)
    c.drawPath(path, P(color, 'stroke', w))

def limb(c, p0, p1, w, fill, out=OUT, ow=4, bend=0):
    path = skia.Path(); path.moveTo(*p0)
    mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]; L = math.hypot(dx, dy) + 1e-6
    path.quadTo(mx - dy / L * bend, my + dx / L * bend, *p1)
    c.drawPath(path, P(out, 'stroke', w + 2 * ow))
    c.drawPath(path, P(fill, 'stroke', w))

def star(c, x, y, r, rot=0, fill=None, out=OUT):
    fill = fill or rgb('#ffe03a')
    pts = []
    for i in range(10):
        a = rot + i * math.pi / 5 - math.pi / 2
        rr = r if i % 2 == 0 else r * .45
        pts.append((x + rr * math.cos(a), y + rr * math.sin(a)))
    blob(c, pts, fill, out, 3, smooth=False)

def puff(c, x, y, r, a=0.6, col='#fff3df'):
    c.drawCircle(x, y, r, P(rgb(col, int(255 * clamp(a)))))

def shadow(c, x, y, w, a=70):
    c.save(); c.translate(x, y)
    c.drawOval(skia.Rect.MakeLTRB(-w, -w * .12, w, w * .12), P(rgb('#3a1c10', a), blur=6))
    c.restore()

# ---------------------------------------------------------------- props
def cheese(c, x, y, s=1, rot=0, sx=1, sy=1):
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(s * sx, s * sy)
    front = [(-75, 0), (75, 0), (75, -46), (-75, -70)]
    top = [(-75, -70), (75, -46), (108, -64), (-42, -94)]
    side = [(75, 0), (108, -18), (108, -64), (75, -46)]
    blob(c, front, rgb('#ffc928'), INK, 4, False)
    blob(c, side, rgb('#e6a410'), INK, 4, False)
    blob(c, top, rgb('#ffe466'), INK, 4, False)
    for (hx, hy, r) in [(-35, -34, 15), (28, -22, 11), (-8, -12, 8), (50, -36, 7)]:
        ell(c, hx, hy, r, r * .8, rgb('#e09a0c'), out=None)
        ell(c, hx, hy + 2, r * .75, r * .55, rgb('#c98208'), out=None)
    for (hx, hy, r) in [(20, -78, 10), (-18, -84, 7)]:
        ell(c, hx, hy, r, r * .4, rgb('#e6b92c'), -12, out=None)
    ell(c, 92, -40, 6, 9, rgb('#c98208'), -20, out=None)
    c.restore()

def crumb(c, x, y, r, rot, a=255):
    c.save(); c.translate(x, y); c.rotate(rot)
    blob(c, [(-r, -r * .6), (r, -r * .8), (r * .8, r * .7), (-r * .7, r * .6)], rgb('#ffd23a', a), INK, 2, False)
    c.restore()

def mousehole(c, x, y, s=1):
    c.save(); c.translate(x, y); c.scale(s, s)
    arch = skia.Path()
    arch.moveTo(-62, 0); arch.lineTo(-62, -84); arch.cubicTo(-62, -150, 62, -150, 62, -84); arch.lineTo(62, 0); arch.close()
    c.drawPath(arch, P(rgb('#a8672f')))
    c.drawPath(arch, P(INK, 'stroke', 6))
    inner = skia.Path()
    inner.moveTo(-46, 0); inner.lineTo(-46, -82); inner.cubicTo(-46, -132, 46, -132, 46, -82); inner.lineTo(46, 0); inner.close()
    sh = skia.GradientShader.MakeRadial((0, -50), 80, [rgb('#3a2a3a'), rgb('#120a14')], [0, 1])
    c.drawPath(inner, P(shader=sh))
    c.drawPath(inner, P(INK, 'stroke', 3))
    # wood grain on frame
    for gx in (-56, 54): line(c, (gx, -8), (gx, -80), 2, rgb('#7d4519'))
    c.restore()

def trap(c, x, y, s=1, snapped=False, rot=0, lift=0, sx=1, sy=1):
    """wooden trap; lift = hinge angle in degrees (board rotates about its right edge)"""
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(s * sx, s * sy)
    c.translate(120, 0); c.rotate(-lift); c.translate(-120, 0)
    top = [(-130, -34), (130, -34), (168, -84), (-92, -84)]
    front = [(-130, 0), (130, 0), (130, -34), (-130, -34)]
    side = [(130, 0), (168, -50), (168, -84), (130, -34)]
    blob(c, front, rgb('#b87333'), INK, 4, False)
    blob(c, side, rgb('#8f5420'), INK, 4, False)
    blob(c, top, rgb('#e2aa68'), INK, 4, False)
    for gx in (-100, -40, 30, 90): line(c, (gx, -6), (gx + 4, -28), 2, rgb('#8a5120'))
    for gy in (-50, -66): line(c, (-100 + (-34 - gy) * .76, gy), (130 + (-34 - gy) * .76, gy), 2, rgb('#b98348'))
    ell(c, -50, -58, 38, 9, rgb('#ffd23a'), out=INK, ow=3)
    for i in range(7):
        xx = 20 + i * 11
        line(c, (xx, -58), (xx + 8, -80), 4.5, rgb('#9aa1b0'))
    if snapped:
        line(c, (-70, -60), (120, -66), 7, rgb('#aeb5c4'))
        line(c, (-70, -60), (-70, -72), 7, rgb('#aeb5c4'))
    else:
        bar = skia.Path(); bar.moveTo(-70, -60); bar.cubicTo(-70, -190, 110, -200, 110, -72)
        c.drawPath(bar, P(INK, 'stroke', 10)); c.drawPath(bar, P(rgb('#c4cad6'), 'stroke', 5.5))
    c.restore()

def burst(c, x, y, r, rot=0, fill='#fff3a0'):
    pts = []
    for i in range(16):
        a = rot + i * math.pi / 8
        rr = r if i % 2 == 0 else r * .5
        pts.append((x + rr * math.cos(a), y + rr * math.sin(a)))
    blob(c, pts, rgb(fill), rgb('#ff9d1a'), 3, False)

# ---------------------------------------------------------------- characters
CAT = dict(fur=rgb('#f4901f'), dark=rgb('#c85a10'), light=rgb('#ffe5b5'), paw=rgb('#fff1dc'), ear_in=rgb('#ff9fb0'),
           iris=rgb('#5aa04a'), nose=rgb('#ff8fa3'), kind='cat')
DOG = dict(fur=rgb('#fff0d8'), dark=rgb('#a45a22'), light=rgb('#fffaf0'), paw=rgb('#fffaf0'), ear_in=rgb('#7b4217'),
           iris=rgb('#5a3410'), nose=rgb('#2a1a1a'), kind='dog')

QD = dict(bx=0, by=-58, brx=92, bry=46, br=0, hx=96, hy=-100, hr=0, hs=1.2,
          f1=(62, -6), f2=(88, -6), b1=(-64, -6), b2=(-88, -6),
          ta=200, tc=40, tl=80, eo=1.0, lid=0.0, lx=0.5, ly=0.0, bro=0.0, mo=0.15, tg=0.0, smile=0.4, ear=0.0, blush=0.0)

def eyes_mouth(c, who, p, ex=28, ey=-6, er=(19, 23)):
    k = who['kind']
    eo = p['eo']
    for s in (-1, 1):
        cx = s * ex
        rx, ry = er[0], er[1] * eo
        ell(c, cx, ey, rx, ry, rgb('#ffffff'), ow=4)
        ix = cx + p['lx'] * 7 * (1 if True else s)
        iy = ey + p['ly'] * 9
        c.save()
        cl = skia.Path(); cl.addOval(skia.Rect.MakeLTRB(cx - rx, ey - ry, cx + rx, ey + ry))
        c.clipPath(cl, doAntiAlias=True)
        ell(c, ix, iy, 13, 16 * min(eo, 1.15), who['iris'], out=None)
        ell(c, ix, iy, 8, 11 * min(eo, 1.15), rgb('#120a0a'), out=None)
        c.drawCircle(ix - 3, iy - 5, 3.4, P(rgb('#ffffff')))
        if p['lid'] > 0:
            ly = ey - ry + p['lid'] * ry * 2
            c.drawRect(skia.Rect.MakeLTRB(cx - rx - 4, ey - ry - 6, cx + rx + 4, ly), P(who['fur']))
            line(c, (cx - rx - 4, ly), (cx + rx + 4, ly), 4, OUT)
        c.restore()
        ell(c, cx, ey, rx, ry, None, ow=4)
        # brows
        yi = ey - ry - 10 + p['bro'] * .5 - (eo - 1) * 6
        yo = ey - ry - 10 - p['bro'] * .5 - (eo - 1) * 6
        bc = who['dark'] if k == 'cat' else who['dark']
        line(c, (s * 9, yi), (s * (ex + 20), yo), 7, bc)

def mouth(c, who, p, y=36, x=0, w=1.0):
    mo, sm = p['mo'], p['smile']
    if mo < .06:
        pth = skia.Path(); pth.moveTo(x - 20 * w, y - 3 * sm); pth.quadTo(x - 10 * w, y + 12 * sm + 2, x, y)
        pth.quadTo(x + 10 * w, y + 12 * sm + 2, x + 20 * w, y - 3 * sm)
        c.drawPath(pth, P(OUT, 'stroke', 4))
        return
    rx = (11 + 14 * mo + 4 * sm) * w; ry = 3 + 24 * mo
    c.save(); c.translate(x, y + ry * .45)
    pth = skia.Path()
    pth.moveTo(-rx, -ry * .35); pth.quadTo(0, -ry * .9 - sm * 3, rx, -ry * .35)
    pth.cubicTo(rx * .9, ry * 1.2, -rx * .9, ry * 1.2, -rx, -ry * .35); pth.close()
    c.drawPath(pth, P(rgb('#6e1626')))
    c.save(); c.clipPath(pth, doAntiAlias=True)
    if p['tg'] > 0:
        ell(c, 0, ry * (.55 + .25 * p['tg']), rx * .62, ry * .62 * p['tg'] + 3, rgb('#ff7f99'), out=rgb('#c0405a'), ow=2)
    c.restore()
    c.drawPath(pth, P(OUT, 'stroke', 4))
    c.restore()

def head_cat(c, who, p):
    # ears
    ea = p['ear']
    for s in (-1, 1):
        c.save(); c.rotate(s * ea, s * 34, -40)
        blob(c, [(s * 18, -48), (s * 30, -100), (s * 40, -108), (s * 62, -34)], who['fur'], OUT, 4)
        blob(c, [(s * 26, -52), (s * 36, -90), (s * 52, -50)], who['ear_in'], None, 0)
        c.restore()
    ell(c, 0, 0, 68, 56, who['fur'])
    # forehead stripes
    cl = skia.Path(); cl.addOval(skia.Rect.MakeLTRB(-68, -56, 68, 56))
    c.save(); c.clipPath(cl, doAntiAlias=True)
    for sx_ in (-1, 0, 1):
        line(c, (sx_ * 16, -58), (sx_ * 12, -34), 7, who['dark'], bend=4)
    for s in (-1, 1):
        for yy in (-18, 6):
            line(c, (s * 72, yy), (s * 54, yy + 4), 6, who['dark'])
    c.restore()
    ell(c, 0, 0, 68, 56, None)
    ell(c, -15, 24, 25, 19, who['light'], out=None)
    ell(c, 15, 24, 25, 19, who['light'], out=None)
    ell(c, 0, 34, 22, 14, who['light'], out=None)
    eyes_mouth(c, who, p, 28, -6, (19, 24))
    blob(c, [(-8, 12), (8, 12), (0, 22)], who['nose'], OUT, 3)
    mouth(c, who, p, 38)
    for s in (-1, 1):
        for i, a in enumerate((-12, 0, 12)):
            line(c, (s * 40, 28 + i * 5), (s * (86), 28 + i * 9 + a), 2.5, rgb('#fff6e8'))
    if p['blush'] > 0:
        for s in (-1, 1): ell(c, s * 46, 20, 12, 8, rgb('#ff6f8a', int(130 * p['blush'])), out=None)

def head_dog(c, who, p):
    ea = p['ear']
    for s in (-1, 1):
        c.save(); c.translate(s * 56, -32); c.rotate(s * (14 + ea))
        ell(c, 0, 34, 26, 48, who['dark'], ow=4)
        ell(c, s * -3, 30, 14, 34, rgb('#b8702f'), out=None)
        c.restore()
    ell(c, 0, 0, 66, 56, who['fur'])
    cl = skia.Path(); cl.addOval(skia.Rect.MakeLTRB(-66, -56, 66, 56))
    c.save(); c.clipPath(cl, doAntiAlias=True)
    ell(c, 38, -6, 36, 34, who['dark'], out=None, rot=10)
    ell(c, -30, -52, 30, 20, who['dark'], out=None)
    c.restore()
    ell(c, 0, 0, 66, 56, None)
    ell(c, 0, 24, 38, 28, who['light'])
    eyes_mouth(c, who, p, 28, -8, (18, 22))
    ell(c, 0, 8, 17, 11, who['nose'], ow=3)
    c.drawCircle(-5, 4, 3.5, P(rgb('#ffffff', 190)))
    line(c, (0, 18), (0, 28), 3, OUT)
    mouth(c, who, p, 40, 0, 1.0)
    if p['blush'] > 0:
        for s in (-1, 1): ell(c, s * 48, 22, 11, 7, rgb('#ff6f8a', int(130 * p['blush'])), out=None)

def quad(c, who, x, y, s=1.0, flip=1, pose=None, sx=1.0, sy=1.0, rot=0.0, **ov):
    p = dict(QD)
    if pose: p.update(pose)
    p.update(ov)
    cat = who['kind'] == 'cat'
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(s * flip * sx, s * sy)
    bx, by, brx, bry = p['bx'], p['by'], p['brx'], p['bry']
    # tail
    base = (bx - brx * .85, by - bry * .1)
    ta = math.radians(p['ta']); tip = (base[0] + p['tl'] * math.cos(ta), base[1] + p['tl'] * math.sin(ta))
    limb(c, base, tip, 22 if cat else 17, who['fur'], bend=p['tc'])
    if cat: ell(c, tip[0], tip[1], 12, 12, who['dark'], out=OUT, ow=3)
    else: ell(c, tip[0], tip[1], 10, 10, who['dark'], out=OUT, ow=3)
    # back legs
    hip = (bx - brx * .55, by + bry * .45)
    for pp in (p['b2'], p['b1']):
        limb(c, hip, pp, 30, who['fur'], bend=-10)
        ell(c, pp[0] + 6, pp[1] - 2, 21, 13, who['paw'], ow=3.5)
    # body
    c.save(); c.translate(bx, by); c.rotate(p['br'])
    ell(c, 0, 0, brx, bry, who['fur'])
    cl = skia.Path(); cl.addOval(skia.Rect.MakeLTRB(-brx, -bry, brx, bry))
    c.save(); c.clipPath(cl, doAntiAlias=True)
    if cat:
        for i in range(5):
            xx = -brx * .6 + i * brx * .32
            line(c, (xx, -bry - 4), (xx - 8, -bry * .15), 12, who['dark'], bend=6)
    else:
        ell(c, -22, -20, 40, 34, who['dark'], out=None)
    ell(c, 10, bry * .75, brx * .7, bry * .45, who['light'], out=None)
    c.restore()
    ell(c, 0, 0, brx, bry, None)
    c.restore()
    # front legs
    sh = (bx + brx * .55, by + bry * .3)
    for pp in (p['f2'], p['f1']):
        limb(c, sh, pp, 28, who['fur'], bend=8)
        ell(c, pp[0] + 6, pp[1] - 2, 21, 14, who['paw'], ow=3.5)
        if cat:
            for k in (-1, 0, 1): line(c, (pp[0] + 12 + k * 6, pp[1] - 6), (pp[0] + 16 + k * 6, pp[1] + 5), 2, OUT)
    # head
    c.save(); c.translate(p['hx'], p['hy']); c.rotate(p['hr']); c.scale(p['hs'], p['hs'])
    (head_cat if cat else head_dog)(c, who, p)
    c.restore()
    c.restore()

# ---- mouse
MD = dict(hx=0, hy=-96, hr=0, bx=0, by=-42, br=0, lh=(-30, -50), rh=(30, -50), lf=(-16, -4), rf=(16, -4),
          ta=190, tw=30, tl=70, eo=1.0, lid=0.0, lx=0.0, ly=0.0, bro=0.0, mo=0.15, tg=0.0, smile=0.5, crown=0.0, ear=0.0, teeth=1.0, hold=0.0, blush=0.0)
_MG = rgb('#8f96ab'); _ML = rgb('#d4d8e4'); _MP = rgb('#ffb3c6')

def mouse(c, x, y, s=1.0, flip=1, pose=None, sx=1.0, sy=1.0, rot=0.0, pal=None, **ov):
    pal = pal or {}
    MOUSE_GREY = pal.get('fur', _MG); MOUSE_LIGHT = pal.get('light', _ML); MOUSE_PINK = pal.get('pink', _MP)
    p = dict(MD)
    if pose: p.update(pose)
    p.update(ov)
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(s * flip * sx, s * sy)
    bx, by = p['bx'], p['by']
    # tail
    base = (bx - 20, by + 14); ta = math.radians(p['ta'])
    tip = (base[0] + p['tl'] * math.cos(ta), base[1] + p['tl'] * math.sin(ta))
    limb(c, base, tip, 7, MOUSE_PINK, ow=3, bend=p['tw'])
    # legs
    for fp, sd in ((p['lf'], -1), (p['rf'], 1)):
        limb(c, (bx + sd * 12, by + 22), fp, 14, MOUSE_GREY, ow=3.5)
        ell(c, fp[0] + 5, fp[1] - 2, 15, 8, MOUSE_LIGHT, ow=3)
    # body
    c.save(); c.translate(bx, by); c.rotate(p['br'])
    ell(c, 0, 0, 31, 40, MOUSE_GREY)
    ell(c, 4, 8, 18, 27, MOUSE_LIGHT, out=None)
    c.restore()
    # arms
    for hp, sd in ((p['lh'], -1), (p['rh'], 1)):
        limb(c, (bx + sd * 22, by - 14), hp, 11, MOUSE_GREY, ow=3.5, bend=sd * 6)
        ell(c, hp[0], hp[1], 8.5, 8.5, MOUSE_LIGHT, ow=3)
    if p['hold'] > 0:
        cheese(c, (p['lh'][0] + p['rh'][0]) / 2 - 8, (p['lh'][1] + p['rh'][1]) / 2 + 34 * p['hold'], p['hold'])
    # head
    c.save(); c.translate(p['hx'], p['hy']); c.rotate(p['hr'])
    for sd in (-1, 1):
        c.save(); c.rotate(sd * p['ear'], sd * 24, -20)
        ell(c, sd * 38, -34, 31, 31, MOUSE_GREY)
        ell(c, sd * 38, -34, 20, 20, MOUSE_PINK, out=None)
        c.restore()
    ell(c, 0, 0, 44, 39, MOUSE_GREY)
    ell(c, 0, 14, 26, 20, MOUSE_LIGHT, out=None)
    eyes_mouth(c, dict(kind='mouse', fur=MOUSE_GREY, dark=rgb('#5a5f73'), iris=rgb('#4a3a2a')), p, 17, -6, (13.5, 17))
    ell(c, 0, 12, 7.5, 5.5, rgb('#ff7f9f'), ow=2.5)
    # mouth
    if p['mo'] < .06:
        pth = skia.Path(); pth.moveTo(-16, 26); pth.quadTo(-8, 26 + 8 * p['smile'], 0, 22); pth.quadTo(8, 26 + 8 * p['smile'], 16, 26)
        c.drawPath(pth, P(OUT, 'stroke', 3))
        if p['teeth'] > 0:
            c.drawRect(skia.Rect.MakeLTRB(-6, 24, 0, 33), P(rgb('#ffffff'))); c.drawRect(skia.Rect.MakeLTRB(0, 24, 6, 33), P(rgb('#ffffff')))
            c.drawRect(skia.Rect.MakeLTRB(-6, 24, 6, 33), P(OUT, 'stroke', 2))
    else:
        mouth(c, dict(kind='mouse'), p, 30, 0, .7)
    for sd in (-1, 1):
        for a in (-8, 6): line(c, (sd * 22, 20), (sd * 56, 20 + a), 2, rgb('#fff6e8'))
    if p['blush'] > 0:
        for sd in (-1, 1): ell(c, sd * 31, 16, 8, 5, rgb('#ff6f8a', int(140 * p['blush'])), out=None)
    if p['crown'] > 0:
        c.save(); c.translate(0, -66 - (1 - p['crown']) * 40); c.scale(p['crown'], p['crown']); c.rotate(-6)
        blob(c, [(-26, 0), (26, 0), (30, -34), (14, -20), (0, -40), (-14, -20), (-30, -34)], rgb('#ffd23a'), INK, 3.5, False)
        for xx, yy in ((-30, -34), (0, -40), (30, -34)): c.drawCircle(xx, yy, 4, P(rgb('#ff5a6a')))
        ell(c, 0, -8, 5, 4, rgb('#5ad0ff'), out=INK, ow=2)
        c.restore()
    c.restore()
    c.restore()

# ---------------------------------------------------------------- backgrounds
def _grad(y0, y1, cols, pos=None, x=0):
    return skia.GradientShader.MakeLinear([(x, y0), (x, y1)], cols, pos)

def _skyline(c, rnd, base_y, col, hmin, hmax, wmin, wmax, win=None, period=W):
    x = -40
    while x < period + 40:
        w = rnd.uniform(wmin, wmax); h = rnd.uniform(hmin, hmax)
        c.drawRect(skia.Rect.MakeLTRB(x, base_y - h, x + w, base_y + 4), P(col))
        if rnd.random() < .35:  # spire
            c.drawPath(make_blob([(x + w * .25, base_y - h), (x + w * .5, base_y - h - rnd.uniform(40, 90)), (x + w * .75, base_y - h)], False), P(col))
        if win:
            for wy in range(int(base_y - h + 12), int(base_y - 10), 18):
                for wx in range(int(x + 8), int(x + w - 8), 14):
                    if rnd.random() < .45: c.drawRect(skia.Rect.MakeLTRB(wx, wy, wx + 5, wy + 8), P(win))
        x += w + rnd.uniform(-4, 8)

def make_layers(kind='porch', seed=1, hy=520, tone=0):
    rnd = random.Random(seed)
    layers = {}
    # far layer: sky + skyline
    s = skia.Surface(W, H); c = s.getCanvas()
    top = [rgb('#5f9de6'), rgb('#9cc4f2'), rgb('#ffd1a0')] if tone == 0 else [rgb('#6a7bd0'), rgb('#c79ad6'), rgb('#ffb38a')]
    c.drawRect(skia.Rect.MakeLTRB(0, 0, W, H), P(shader=_grad(0, hy, top, [0, .6, 1])))
    c.drawCircle(W * .72, hy - 150, 150, P(shader=skia.GradientShader.MakeRadial((W * .72, hy - 150), 180, [rgb('#fff4cf', 200), rgb('#fff4cf', 0)], [0, 1])))
    _skyline(c, rnd, hy - 20, rgb('#8aa6dd'), 90, 230, 40, 80, rgb('#c8d8ff', 160))
    _skyline(c, rnd, hy, rgb('#6f86c9'), 60, 160, 50, 90, rgb('#e8e0ff', 140))
    layers['far'] = s.makeImageSnapshot().makeWithFilter(None, skia.ImageFilters.Blur(2.5, 2.5), skia.IRect.MakeWH(W, H), skia.IRect.MakeWH(W, H))[0] if False else s.makeImageSnapshot()
    # mid layer: porch buildings / foliage (transparent)
    s2 = skia.Surface(W, H); c = s2.getCanvas(); c.clear(skia.ColorTRANSPARENT)
    if kind == 'porch':
        # warm facade with windows and columns, trees
        x = 0
        while x < W:
            ww = rnd.uniform(150, 260)
            col = rnd.choice(['#e8c690', '#dfb780', '#efd2a2', '#d9a977'])
            c.drawRect(skia.Rect.MakeLTRB(x, hy - rnd.uniform(200, 330), x + ww, hy + 6), P(rgb(col)))
            x += ww
        for xx in range(0, W, 110):
            wy = hy - rnd.uniform(80, 200)
            c.drawRect(skia.Rect.MakeLTRB(xx + 18, wy, xx + 70, wy + 74), P(rgb('#89b4ea')))
            c.drawRect(skia.Rect.MakeLTRB(xx + 18, wy, xx + 70, wy + 74), P(rgb('#7a4a22'), 'stroke', 5))
            line(c, (xx + 44, wy), (xx + 44, wy + 74), 3, rgb('#7a4a22'))
        for tx in range(30, W, 230):
            for _ in range(6):
                c.drawCircle(tx + rnd.uniform(-45, 45), hy - rnd.uniform(70, 170), rnd.uniform(40, 70), P(rgb(rnd.choice(['#5fa043', '#4a8c3a', '#78b650']))))
        for px in range(60, W, 320):
            c.drawRect(skia.Rect.MakeLTRB(px, hy - 230, px + 38, hy + 6), P(rgb('#fff0d6')))
            c.drawRect(skia.Rect.MakeLTRB(px, hy - 230, px + 38, hy + 6), P(INK, 'stroke', 3))
    else:  # wall
        c.drawRect(skia.Rect.MakeLTRB(0, 0, W, hy + 6), P(shader=_grad(0, hy, [rgb('#9aa7bd'), rgb('#c5b8b0')])))
        for row in range(0, hy, 56):
            off = (row // 56 % 2) * 60
            for cx_ in range(-60, W + 60, 120):
                c.drawRect(skia.Rect.MakeLTRB(cx_ + off + 2, row + 2, cx_ + off + 118, row + 54), P(rgb('#ffffff', 22)))
                c.drawRect(skia.Rect.MakeLTRB(cx_ + off, row, cx_ + off + 120, row + 56), P(rgb('#6a6070', 90), 'stroke', 2))
        c.drawRect(skia.Rect.MakeLTRB(0, hy - 34, W, hy + 6), P(rgb('#8a5a35')))
        c.drawRect(skia.Rect.MakeLTRB(0, hy - 34, W, hy + 6), P(INK, 'stroke', 3))
        # window w/ city
        wx0, wy0, wx1, wy1 = 90, 70, 350, 400
        wsurf = skia.Surface(W, H); wc = wsurf.getCanvas()
        wc.drawRect(skia.Rect.MakeLTRB(0, 0, W, H), P(shader=_grad(wy0, wy1, [rgb('#6aa6ee'), rgb('#ffd0a0')])))
        _skyline(wc, random.Random(seed + 9), wy1 - 30, rgb('#7088c8'), 80, 190, 30, 60, rgb('#dfe6ff', 150), W)
        c.save(); c.clipRect(skia.Rect.MakeLTRB(wx0, wy0, wx1, wy1)); c.drawImage(wsurf.makeImageSnapshot(), 0, 0); c.restore()
        c.drawRect(skia.Rect.MakeLTRB(wx0, wy0, wx1, wy1), P(rgb('#7a4a22'), 'stroke', 14))
        line(c, ((wx0 + wx1) / 2, wy0), ((wx0 + wx1) / 2, wy1), 8, rgb('#7a4a22'))
        line(c, (wx0, (wy0 + wy1) / 2), (wx1, (wy0 + wy1) / 2), 8, rgb('#7a4a22'))
    layers['mid'] = s2.makeImageSnapshot()
    # floor layer (period W)
    s3 = skia.Surface(W, H); c = s3.getCanvas(); c.clear(skia.ColorTRANSPARENT)
    c.drawRect(skia.Rect.MakeLTRB(0, hy, W, H), P(shader=_grad(hy, H, [rgb('#d49a5c'), rgb('#b97a3e')])))
    ys = [hy]
    y = hy; step = 14
    while y < H:
        y += step; step *= 1.22; ys.append(y)
        line(c, (0, y), (W, y), 3, rgb('#6a3a16', 140))
    for i in range(len(ys) - 1):
        stag = (i % 2) * 90 + 30
        for xx in range(-200, W + 200, 180):
            xx2 = xx + stag * (1 + i * .08)
            line(c, (xx2, ys[i]), (xx2 + 6, ys[i + 1]), 2.5, rgb('#6a3a16', 120))
    # sheen
    c.drawRect(skia.Rect.MakeLTRB(0, hy, W, hy + 40), P(shader=_grad(hy, hy + 40, [rgb('#ffe6b8', 120), rgb('#ffe6b8', 0)])))
    layers['floor'] = s3.makeImageSnapshot()
    layers['hy'] = hy
    return layers

def draw_layers(c, L, off=0.0, far_k=.05, mid_k=.25, blur=False):
    def tile(img, o):
        o = o % W
        c.drawImage(img, -o, 0); c.drawImage(img, W - o, 0)
    tile(L['far'], off * far_k)
    tile(L['mid'], off * mid_k)
    tile(L['floor'], off)

_vig = None
def vignette(c, warm=True):
    global _vig
    if _vig is None:
        s = skia.Surface(W, H); cc = s.getCanvas()
        sh = skia.GradientShader.MakeRadial((W / 2, H / 2), W * .62, [rgb('#1a0a20', 0), rgb('#1a0a20', 0), rgb('#1a0a20', 120)], [0, .55, 1])
        cc.drawRect(skia.Rect.MakeLTRB(0, 0, W, H), P(shader=sh))
        sh2 = skia.GradientShader.MakeLinear([(0, 0), (W, H)], [rgb('#ffb060', 26), rgb('#8070ff', 16)])
        cc.drawRect(skia.Rect.MakeLTRB(0, 0, W, H), P(shader=sh2))
        _vig = s.makeImageSnapshot()
    c.drawImage(_vig, 0, 0)


def head_only(c, who, x, y, s=1.0, rot=0.0, flip=1, pose=None, **ov):
    p = dict(QD); p['hs'] = 1.0
    if pose: p.update(pose)
    p.update(ov)
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(s * flip, s)
    c.scale(p['hs'], p['hs'])
    (head_cat if who['kind'] == 'cat' else head_dog)(c, who, p)
    c.restore()

def excl(c, x, y, s=1.0, rot=0.0, a=255):
    c.save(); c.translate(x, y); c.rotate(rot); c.scale(s, s)
    blob(c, [(-9, -46), (9, -46), (6, -12), (-6, -12)], rgb('#ff4a4a', a), INK, 3, True)
    c.drawCircle(0, 0, 6.5, P(rgb('#ff4a4a', a))); c.drawCircle(0, 0, 6.5, P(INK, 'stroke', 3))
    c.restore()

def drop(c, x, y, s=1.0, a=230):
    c.save(); c.translate(x, y); c.scale(s, s)
    blob(c, [(0, -14), (8, 2), (0, 9), (-8, 2)], rgb('#7fd0ff', a), rgb('#2a78b0'), 2)
    c.restore()


_LAYER_CACHE = {}
def get_layers(kind, seed, tone, hy):
    key = (kind, seed, tone, hy)
    if key not in _LAYER_CACHE:
        _LAYER_CACHE[key] = make_layers(kind, seed, hy, tone)
    return _LAYER_CACHE[key]

# ################################################################################################
# POSES, EXPRESSIONS, MOTION BEHAVIORS
# ################################################################################################
"""Built-in poses, facial expressions and motion behaviors."""
import math

sn = math.sin

# ------------------------------------------------------------------ helpers (also used by plugins)
def gallop_pose(phase):
    k = .5 + .5 * sn(phase)
    return dict(f1=(lerp(40, 138, k), lerp(-8, -52, k)), f2=(lerp(74, 166, k), lerp(-8, -38, k)),
                b1=(lerp(-40, -128, k), lerp(-8, -44, k)), b2=(lerp(-72, -154, k), lerp(-8, -30, k)), br=-9 * k + 3), k

def sneak_pose(ph):
    a = sn(ph); b = sn(ph + math.pi)
    return dict(by=-48, bry=36, hy=-84, f1=(58 + 20 * a, -8 - 12 * max(0, a)), f2=(92 + 20 * b, -8 - 12 * max(0, b)),
                b1=(-60 + 16 * b, -8 - 10 * max(0, b)), b2=(-92 + 16 * a, -8 - 10 * max(0, a)))

def mouse_run(phase, hold=.75):
    a = sn(phase)
    return dict(lf=(-14 + 24 * a, -4 - 14 * max(0, -a)), rf=(14 - 24 * a, -4 - 14 * max(0, a)),
                lh=(-16, -44), rh=(26, -48), hold=hold, by=-42 + 3 * abs(sn(phase)), br=-8,
                tw=34 * sn(phase * .5), ta=190 + 14 * a)

# ------------------------------------------------------------------ poses
PRONE = dict(by=-38, brx=98, bry=36, hx=106, hy=-70, f1=(80, -8), f2=(120, -8), b1=(-72, -8), b2=(-104, -8), ta=200, tl=90, tc=-30)

R.pose('quad', 'stand')
R.pose('quad', 'prone', **PRONE)
R.pose('quad', 'flat', by=-36, bry=32, brx=104, hx=108, hy=-60, f1=(90, -8), f2=(130, -8), b1=(-84, -8), b2=(-116, -8), ta=200, tl=90, tc=-30)
R.pose('quad', 'sneak', **dict(PRONE, **sneak_pose(0)))
R.pose('quad', 'crouch', by=-44, bry=38, hx=104, hy=-78, f1=(70, -8), f2=(104, -8), b1=(-60, -8), b2=(-92, -8), ta=190, tl=80)
R.pose('quad', 'sit', **dict(PRONE, by=-52, br=-14, hx=96, hy=-110, f1=(58, -8), f2=(94, -8), b1=(10, -8), b2=(-40, -8), ta=-40, tl=80))
R.pose('quad', 'shock', by=-62, br=10, hx=70, hy=-148, f1=(54, -150), f2=(86, -142), b1=(-30, -8), b2=(30, -8), ta=190, tl=50)
R.pose('quad', 'recline', by=-62, brx=90, bry=46, br=-30, hx=66, hy=-150, f1=(30, -150), f2=(52, -138), b1=(78, -14), b2=(112, -8), ta=-100, tl=90, tc=40)
R.pose('quad', 'air', by=-62, br=0, f1=(90, -110), f2=(120, -86), b1=(-40, -90), b2=(-80, -70), ta=-120, tl=95)
R.pose('quad', 'leap', br=-8, f1=(150, -64), f2=(176, -50), b1=(-128, -46), b2=(-154, -34))
R.pose('quad', 'cheer', by=-62, br=8, hx=70, hy=-148, f1=(70, -160), f2=(100, -150), b1=(-30, -8), b2=(30, -8), ta=-60, tl=70)

R.pose('mouse', 'stand')
R.pose('mouse', 'sit', by=-30, lf=(-30, -2), rf=(34, -2), lh=(-34, -50), rh=(34, -52))
R.pose('mouse', 'hold', hold=.75, lh=(-16, -44), rh=(26, -48))
R.pose('mouse', 'arms_up', lh=(-20, -90), rh=(24, -92))
R.pose('mouse', 'cheer', lh=(-34, -104), rh=(38, -108))
R.pose('mouse', 'scared', lh=(-40, -90), rh=(40, -92), br=-8)
R.pose('mouse', 'flat', by=-26, lf=(-30, -2), rf=(30, -2), lh=(-34, -20), rh=(34, -20))

# ------------------------------------------------------------------ expressions
R.expr('neutral')
R.expr('happy', smile=1.0, mo=0.0, eo=1.0)
R.expr('grin', smile=1.0, mo=.35)
R.expr('angry', bro=24, eo=1.1, mo=.5, smile=-.4, ear=-20)
R.expr('shout', mo=.9, tg=1, bro=22, eo=1.15, smile=-.2)
R.expr('shock', eo=1.5, mo=.95, bro=-14, ear=-20, smile=-.2)
R.expr('scared', eo=1.4, mo=.7, bro=-18, smile=-.5, ear=-14)
R.expr('sleepy', lid=1.0, eo=1.0, mo=.1, smile=.4)
R.expr('drowsy', lid=.55, mo=0, smile=-.7, bro=-12, eo=1.0)
R.expr('smug', lid=.45, smile=1.0, mo=0, bro=-6, blush=.3, eo=.95)
R.expr('sneaky', eo=.9, lid=.35, mo=0, smile=1.0, bro=-10)
R.expr('laugh', mo=.8, tg=1, smile=1.0, eo=.9, lid=.5, blush=.8)
R.expr('dizzy', eo=1.3, mo=.5, tg=1, smile=-.7, bro=-12)
R.expr('sad', lid=.3, smile=-1.0, bro=-16, mo=0)
R.expr('tongue', mo=.6, tg=1, smile=.6)
R.expr('love', blush=1.0, smile=1.0, eo=1.15, mo=.2)
R.expr('worried', eo=1.2, bro=-12, smile=-.5, mo=.15)
R.expr('proud', lid=.2, smile=1.0, mo=0, blush=.4, bro=-4)

# ------------------------------------------------------------------ behaviors  (return dy, rot)
@R.behavior('none')
def b_none(p, u, t, is_mouse, bp): return 0.0, 0.0

@R.behavior('breathe')
def b_breathe(p, u, t, is_mouse, bp):
    sp = bp.get('speed', 1.0); a = sn(u * 2.4 * sp + bp.get('phase', 0))
    if is_mouse:
        p['by'] += 1.5 * a; p['hy'] += 1.0 * a; p['hr'] += 2 * sn(u * 1.6 * sp); p['tw'] = p.get('tw', 30) + 12 * sn(u * 3 * sp)
    else:
        p['bry'] += 2 * a; p['hr'] += 2 * sn(u * 1.7 * sp); p['hy'] += 1.5 * a
        p['ta'] += 18 * sn(u * 3.2 * sp); p['ear'] += 2 * sn(u * 5 * sp)
    return 0.0, 0.0

@R.behavior('gallop')
def b_gallop(p, u, t, is_mouse, bp):
    sp = bp.get('speed', 1.0)
    if is_mouse:
        p.update(mouse_run(u * 25 * sp + bp.get('phase', 0), p.get('hold', 0) or bp.get('hold', 0)))
        return 0.0, 0.0
    g, k = gallop_pose(u * 11.5 * sp + bp.get('phase', 0))
    p.update(g); p['hr'] -= 4 * k
    p['ta'] = 190 - 20 * k
    return -bp.get('bounce', 50) * k, 0.0
R.BEHAVIORS['run'] = b_gallop

@R.behavior('sneak')
def b_sneak(p, u, t, is_mouse, bp):
    sp = bp.get('speed', 1.0)
    if is_mouse:
        p.update(mouse_run(u * 9 * sp, p.get('hold', 0))); return 0.0, 0.0
    p.update(sneak_pose(u * 7 * sp + bp.get('phase', 0))); return 0.0, 0.0

@R.behavior('laugh')
def b_laugh(p, u, t, is_mouse, bp):
    lg = abs(sn(u * 9)); p['mo'] = .75 + .2 * lg; p['tg'] = 1; p['eo'] = .9 - .5 * lg; p['lid'] = .5
    p['hr'] += 8 * sn(u * 9); p['hy'] += 5 * lg
    return 0.0, 2 * sn(u * 9)

@R.behavior('shiver')
def b_shiver(p, u, t, is_mouse, bp):
    p['hr'] += 3 * sn(u * 45); return 1.5 * sn(u * 50), 0.0

@R.behavior('dizzy')
def b_dizzy(p, u, t, is_mouse, bp):
    p['lx'] = sn(u * 9); p['ly'] = math.cos(u * 9); p['hr'] += 5 * sn(u * 7)
    return 0.0, 0.0

@R.behavior('wag')
def b_wag(p, u, t, is_mouse, bp):
    if not is_mouse: p['ta'] += 55 * sn(u * 26)
    return 0.0, 0.0

@R.behavior('bounce')
def b_bounce(p, u, t, is_mouse, bp):
    return -bp.get('amp', 24) * abs(sn(u * bp.get('speed', 5) * 1.0)), 0.0

@R.behavior('spin')
def b_spin(p, u, t, is_mouse, bp):
    return 0.0, 360 * bp.get('speed', 1.0) * u

@R.behavior('snore')
def b_snore(p, u, t, is_mouse, bp):
    a = sn(u * 2.2); p['bry'] = p.get('bry', 46) + 2 * a; p['hr'] += 2 * a; p['ta'] += 30 * sn(u * 4)
    return 0.0, 0.0

# ################################################################################################
# BUILT-IN PROPS, EFFECTS, BACKGROUNDS
# ################################################################################################
"""Built-in props, effects and backgrounds."""
import math, random
import skia

sn = math.sin
def _anchor(v, ctx):
    f = v.get('follow')
    if f and f in ctx['pos']:
        a = ctx['pos'][f]
        return a['x'] + v.get('dx', 0) * a['flip'], a['y'] + v.get('dy', 0)
    return v.get('x', 640) + v.get('dx', 0), v.get('y', 650) + v.get('dy', 0)

# ================================================================ backgrounds
@R.background('porch')
def bg_porch(seed, tone, hy): return get_layers('porch', int(seed), int(tone), int(hy))
@R.background('wall')
def bg_wall(seed, tone, hy): return get_layers('wall', int(seed), int(tone), int(hy))

# ================================================================ props   fn(c, v, u, t)
@R.prop('cheese')
def p_cheese(c, v, u, t): cheese(c, v['x'], v['y'], v.get('scale', .85), v.get('rot', 0), v.get('sx', 1), v.get('sy', 1))
@R.prop('bone')
def p_bone(c, v, u, t):
    s, rot = v.get('scale', 1), v.get('rot', 0)
    c.save(); c.translate(v['x'], v['y']); c.rotate(rot); c.scale(s, s)
    for sx_ in (-1, 1):
        for sy_ in (-1, 1): ell(c, sx_ * 62, sy_ * 13, 17, 15, rgb('#fff6e6'), ow=4)
    c.drawRoundRect(skia.Rect.MakeLTRB(-62, -14, 62, 14), 8, 8, P(rgb('#fff6e6')))
    line(c, (-58, -14), (58, -14), 4, OUT); line(c, (-58, 14), (58, 14), 4, OUT)
    for sx_ in (-1, 1):
        for sy_ in (-1, 1): ell(c, sx_ * 62, sy_ * 13, 17, 15, None, ow=4)
    ell(c, 0, -4, 40, 5, rgb('#ffffff', 160), out=None)
    c.restore()
@R.prop('peel')
def p_peel(c, v, u, t):
    c.save(); c.translate(v['x'], v['y']); c.rotate(v.get('rot', 0)); c.scale(v.get('scale', 1.2), v.get('scale', 1.2))
    blob(c, [(-50, 0), (-20, -18), (30, -16), (54, 0), (20, 8), (-20, 8)], rgb('#ffe135'), INK, 4)
    blob(c, [(-20, -10), (-60, -30), (-30, -2)], rgb('#f2c800'), INK, 3)
    blob(c, [(20, -10), (60, -34), (36, -2)], rgb('#f2c800'), INK, 3)
    c.restore()
@R.prop('trap')
def p_trap(c, v, u, t): trap(c, v['x'], v['y'], v.get('scale', 1.25), bool(v.get('snapped', False)), v.get('rot', 0), v.get('lift', 0), v.get('sx', 1), v.get('sy', 1))
@R.prop('hole')
def p_hole(c, v, u, t): mousehole(c, v['x'], v['y'], v.get('scale', 1.25))
@R.prop('chair')
def p_chair(c, v, u, t):
    s = v.get('scale', 1.0); crack = v.get('crack', 0); trem = v.get('tremble', 0)
    c.save(); c.translate(v['x'] + trem * sn(crack * 90), v['y'])
    cheese(c, 50 * s, -90 * s, 1.15 * s, rot=-4); cheese(c, 0, 0, 1.5 * s)
    if crack > 0:
        pth = skia.Path(); pth.moveTo(40 * s, -40 * s); pth.lineTo(25 * s, -22 * s); pth.lineTo(48 * s, -10 * s); pth.lineTo(20 * s, 0)
        c.drawPath(pth, P(INK, 'stroke', 3 + 2 * crack))
    c.restore()
@R.prop('throne')
def p_throne(c, v, u, t):
    s = v.get('scale', 1.0); x, y = v['x'], v['y']
    cheese(c, x + 70 * s, y - 70 * s, 1.1 * s); cheese(c, x, y, 1.45 * s)
@R.prop('crumb')
def p_crumb(c, v, u, t): crumb(c, v['x'], v['y'], v.get('r', 8), v.get('rot', 0))
@R.prop('star')
def p_star(c, v, u, t): star(c, v['x'], v['y'], v.get('r', 20), v.get('rot', 0))
@R.prop('ball')
def p_ball(c, v, u, t):
    x, y, r = v['x'], v['y'], v.get('r', 34); rot = v.get('rot', 0)
    c.save(); c.translate(x, y); c.rotate(rot)
    ell(c, 0, 0, r, r, rgb(v.get('color', '#ff5a5a')), ow=4)
    cl = skia.Path(); cl.addOval(skia.Rect.MakeLTRB(-r, -r, r, r)); c.save(); c.clipPath(cl, doAntiAlias=True)
    c.drawRect(skia.Rect.MakeLTRB(-r, -r * .2, r, r * .25), P(rgb('#ffffff'))); c.restore()
    ell(c, 0, 0, r, r, None, ow=4); ell(c, -r * .35, -r * .4, r * .22, r * .12, rgb('#ffffff', 170), -30, out=None)
    c.restore()
@R.prop('box')
def p_box(c, v, u, t):
    x, y, s = v['x'], v['y'], v.get('scale', 1); w, h = v.get('w', 120) * s, v.get('h', 90) * s
    blob(c, [(x - w / 2, y), (x + w / 2, y), (x + w / 2, y - h), (x - w / 2, y - h)], rgb(v.get('color', '#c98f55')), INK, 4, False)
    line(c, (x, y), (x, y - h), 5, rgb('#e8cfa0'))
@R.prop('text')
def p_text(c, v, u, t): _text(c, v['x'], v['y'], str(v.get('text', '')), v.get('size', 60), v.get('color', '#ffffff'), v.get('rot', 0), 255)

_FONT = {}
def _text(c, x, y, s, size, color, rot=0, alpha=255, center=True):
    key = int(size)
    if key not in _FONT:
        try:
            tf = skia.FontMgr.RefDefault().matchFamilyStyle(None, skia.FontStyle.Bold())
        except Exception: tf = None
        f = skia.Font(tf, size) if tf else skia.Font(None, size)
        _FONT[key] = f
    f = _FONT[key]; w = f.measureText(s)
    c.save(); c.translate(x, y); c.rotate(rot)
    ox = -w / 2 if center else 0
    c.drawString(s, ox, size * .35, f, P(rgb('#2a1408', alpha), 'stroke', max(4, size * .14)))
    c.drawString(s, ox, size * .35, f, P(rgb(color, alpha)))
    c.restore()

# ================================================================ fx   fn(c, v, u, t, ctx)   u = seconds since fx start
@R.fx('dust')
def f_dust(c, v, u, t, ctx):
    x, y = _anchor(v, ctx); fl = v.get('flip', ctx['pos'].get(v.get('follow'), {}).get('flip', 1))
    n, rate, speed, size = int(v.get('n', 6)), v.get('rate', 3), v.get('speed', 360), v.get('size', 26)
    for k in range(n):
        ph = (u * rate + k / n) % 1.0
        puff(c, x - fl * ph * speed * .5, y - 8 - 26 * ph, 8 + size * ph, .75 * (1 - ph), v.get('color', '#fff0d8'))

@R.fx('speedlines')
def f_speed(c, v, u, t, ctx):
    rnd = random.Random(7)
    for i in range(int(v.get('n', 10))):
        y = rnd.uniform(110, 690); L = rnd.uniform(160, 420); sp = v.get('speed', 2200) * rnd.uniform(.7, 1.2)
        x = W + 500 - ((u * sp + rnd.uniform(0, 1700)) % (W + 700))
        line(c, (x, y), (x + L, y), rnd.uniform(2, 4.5), rgb('#ffffff', int(v.get('alpha', 100))))

@R.fx('stars')
def f_stars(c, v, u, t, ctx):
    x, y = _anchor(v, ctx); n, r = int(v.get('n', 4)), v.get('r', 15); rx, ry = v.get('rx', 90), v.get('ry', 80)
    items = []
    for i in range(n):
        a = t * 5.5 + i * 2 * math.pi / n
        items.append((sn(a), x + rx * math.cos(a), y + ry * sn(a) * .35, r * (1 + .25 * sn(a)), a))
    for z, sx_, sy_, rr, a in sorted(items): star(c, sx_, sy_, rr, a * .7)

@R.fx('excl')
def f_excl(c, v, u, t, ctx):
    x, y = _anchor(v, ctx); s = v.get('scale', 1.3) * back(clamp(u / .3))
    excl(c, x, y + v.get('jitter', 5) * sn(u * 30), s, v.get('rot', 6))

@R.fx('sweat')
def f_sweat(c, v, u, t, ctx):
    x, y = _anchor(v, ctx)
    for k in range(int(v.get('n', 3))):
        a = (u * 2.4 + k * .3) % 1
        drop(c, x + k * 14, y + 22 * a, .9, 220 * (1 - a))

@R.fx('zzz')
def f_zzz(c, v, u, t, ctx):
    x, y = _anchor(v, ctx)
    for i in range(3):
        a = (u * .7 + i / 3) % 1; zx = x + a * 50 + 8 * sn(a * 9); zy = y - a * 120; s = .6 + a
        c.save(); c.translate(zx, zy); c.scale(s, s)
        pth = skia.Path(); pth.moveTo(-10, -10); pth.lineTo(10, -10); pth.lineTo(-10, 10); pth.lineTo(10, 10)
        c.drawPath(pth, P(INK, 'stroke', 9)); c.drawPath(pth, P(rgb('#cfe6ff', int(255 * (1 - a))), 'stroke', 5)); c.restore()

@R.fx('burst')
def f_burst(c, v, u, t, ctx):
    x, y = _anchor(v, ctx); d = v.get('dur', .3)
    if u < d: burst(c, x, y, v.get('r', 150) * eout(u / d), u * 5, v.get('color', '#fff7b0'))

@R.fx('puff')
def f_puff(c, v, u, t, ctx):
    x, y = _anchor(v, ctx); d = v.get('dur', .6); k = clamp(u / d)
    puff(c, x, y, v.get('r', 120) * eout(k), v.get('alpha', .5) * (1 - k), v.get('color', '#fff3c0'))

@R.fx('pieces')
def f_pieces(c, v, u, t, ctx):
    ox, oy = _anchor(v, ctx); rnd = random.Random(int(v.get('seed', 3))); ground = v.get('ground', 690)
    for i in range(int(v.get('n', 26))):
        ang = rnd.uniform(-math.pi * .95, -math.pi * .05); sp = rnd.uniform(260, 900)
        x = ox + math.cos(ang) * sp * u; y = oy + math.sin(ang) * sp * u + 900 * u * u
        y = min(y, ground)
        r = rnd.uniform(6, 16) if (i % 4) else rnd.uniform(26, 40)
        if i % 4 == 0: cheese(c, x, y, r / 80 * 1.6, rot=u * rnd.uniform(-400, 400))
        else: crumb(c, x, y, r, u * rnd.uniform(-900, 900))

@R.fx('sparkle')
def f_sparkle(c, v, u, t, ctx):
    x, y = _anchor(v, ctx)
    for j in range(int(v.get('n', 3))):
        a = (u * 1.3 + j * .33) % 1
        if a < .5: star(c, x + (j - 1) * 55, y - a * 40, 8 * (1 - a * 1.5), a * 6, rgb('#fff7b0'), rgb('#ffbf2a'))

@R.fx('hearts')
def f_hearts(c, v, u, t, ctx):
    x, y = _anchor(v, ctx)
    for j in range(int(v.get('n', 3))):
        a = (u * .8 + j / 3) % 1; hx, hy = x + (j - 1) * 40 + 10 * sn(a * 8), y - a * 110; s = 10 + 8 * (1 - a)
        pts = [(hx, hy + s), (hx - s * 1.3, hy - s * .2), (hx - s * .7, hy - s), (hx, hy - s * .4), (hx + s * .7, hy - s), (hx + s * 1.3, hy - s * .2)]
        blob(c, pts, rgb('#ff6b8a', int(255 * (1 - a))), rgb('#a8284a', int(255 * (1 - a))), 2.5)

@R.fx('caption')
def f_caption(c, v, u, t, ctx):
    """screen-space text: set "screen": true (default) so it is not affected by the camera."""
    d = v.get('dur', 3.0); a = min(clamp(u / .25), clamp((d - u) / .25)) if d else clamp(u / .25)
    _text(c, v.get('x', 640), v.get('y', 90), str(v.get('text', '')), v.get('size', 56), v.get('color', '#ffffff'), v.get('rot', 0), int(255 * a))

# ################################################################################################
# AUDIO SYNTH: sound effects and music styles
# ################################################################################################
"""Synthesized sound: SFX library, music styles and the track builder (numpy only, no samples needed)."""
import math, wave
import numpy as np

SR = 44100
_rng = np.random.default_rng(4)

# ------------------------------------------------------------------ synth primitives (usable from plugins)
def T(d): return np.arange(int(SR * d)) / SR
def tri(ph): return 2 / np.pi * np.arcsin(np.sin(ph))
def saw(ph): return 2 * ((ph / (2 * np.pi)) % 1) - 1
def sqr(ph): return np.sign(np.sin(ph))
def note(m): return 440 * 2 ** ((m - 69) / 12)

def lp(x, fc):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR); X *= 1 / (1 + (f / fc) ** 4); return np.fft.irfft(X, len(x))
def hp(x, fc):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR); X *= (f / fc) ** 4 / (1 + (f / fc) ** 4); return np.fft.irfft(X, len(x))
def noise(d, fc=None, hf=None):
    n = _rng.standard_normal(max(2, int(SR * d)))
    if fc: n = lp(n, fc)
    if hf: n = hp(n, hf)
    return n / (np.abs(n).max() + 1e-9)
def env(n, a=.005, r=.1, curve=3):
    e = np.ones(n); na = max(1, int(a * SR)); nr = max(1, min(n, int(r * SR)))
    e[:na] = np.linspace(0, 1, na)[:n]; e[-nr:] *= np.linspace(1, 0, nr) ** curve
    return e
def slide(f0, f1, d, wave_fn=np.sin, vib=0, vf=6, a=.01, r=.05):
    t = T(d); f = f0 * (f1 / f0) ** (t / d) + vib * np.sin(2 * np.pi * vf * t)
    return wave_fn(2 * np.pi * np.cumsum(f) / SR) * env(len(t), a, r, 1)
def pluck(f, d=.2, w=tri, dec=14):
    t = T(d); return w(2 * np.pi * f * t) * np.exp(-dec * t)
def stab(freqs, d=.12, fc=2500):
    t = T(d); return lp(sum(sqr(2 * np.pi * f * t) for f in freqs) / len(freqs) * np.exp(-18 * t), fc)
def kick():
    t = T(.18); return np.sin(2 * np.pi * np.cumsum(45 + 90 * np.exp(-30 * t)) / SR) * np.exp(-16 * t)
def snare():
    t = T(.14); return (noise(.14, hf=1200) * .8 + np.sin(2 * np.pi * 190 * t) * .5) * np.exp(-26 * t)
def hat(): return noise(.04, hf=6000) * np.exp(-T(.04) * 90) * .5
def swoosh(d=.45, f0=400, f1=3500):
    return hp(lp(noise(d), f1), f0) * np.sin(np.pi * T(d) / d) ** 2

class Track:
    def __init__(self, dur):
        self.N = int(SR * dur); self.buf = np.zeros(self.N)
    def put(self, t0, sig, g=1.0):
        i = int(t0 * SR)
        if i >= self.N or i + len(sig) <= 0: return
        a = max(0, -i); i = max(0, i); j = min(self.N, i + len(sig) - a); self.buf[i:j] += sig[a:a + j - i] * g

# ------------------------------------------------------------------ SFX   fn(dur=None, pitch=1.0) -> array
def _s(name, gain=.5):
    return R.sfx(name, gain)

@_s('pop', .5)
def _pop(dur=None, pitch=1.0): return slide(300 * pitch, 1300 * pitch, .18, np.sin, 0, 0, .005, .02)
@_s('squeak', .3)
def _squeak(dur=None, pitch=1.0): return lp(slide(700 * pitch, 1500 * pitch, .22, saw, 0, 0, .005, .05), 2500)
@_s('whoosh', .5)
def _whoosh(dur=None, pitch=1.0): return swoosh(dur or .45, 400, 3500)
@_s('boing', .35)
def _boing(dur=None, pitch=1.0): return lp(slide(200 * pitch, 900 * pitch, dur or .35, tri, vib=120, vf=22, a=.01, r=.1), 3000)
@_s('slide_up', .3)
def _sup(dur=None, pitch=1.0): return slide(300 * pitch, 1400 * pitch, dur or .35, np.sin, 0, 0, .01, .05)
@_s('slide_down', .3)
def _sdn(dur=None, pitch=1.0): return slide(1400 * pitch, 250 * pitch, dur or .4, np.sin, 0, 0, .01, .1)
@_s('snap', 1.0)
def _snap(dur=None, pitch=1.0):
    s = np.zeros(int(SR * .6)); n = noise(.06, hf=1500) * np.exp(-T(.06) * 45); s[:len(n)] += n
    th = np.sin(2 * np.pi * (60 + 120 * np.exp(-30 * T(.5))) * T(.5)) * np.exp(-T(.5) * 10); s[:len(th)] += th
    s += lp(slide(2200, 300, .6, tri), 6000) * np.exp(-T(.6) * 5) * .5
    return s
@_s('slam', .9)
def _slam(dur=None, pitch=1.0):
    s = np.zeros(int(SR * .4)); s += np.sin(2 * np.pi * 60 * T(.4)) * np.exp(-T(.4) * 8)
    s += noise(.4, fc=2500) * np.exp(-T(.4) * 12) * .8; return s
@_s('thud', .6)
def _thud(dur=None, pitch=1.0):
    s = kick() * .9; n = noise(.2, fc=800) * np.exp(-T(.2) * 15) * .6; out = np.zeros(max(len(s), len(n))); out[:len(s)] += s; out[:len(n)] += n; return out
@_s('boom', 1.0)
def _boom(dur=None, pitch=1.0):
    n = int(SR * 1.6); s = np.zeros(n); t = T(1.6)
    s += np.sin(2 * np.pi * (38 + 40 * np.exp(-4 * t)) * t) * np.exp(-3 * t)
    s[:int(SR * .18)] += kick() * 1.2
    q = lp(noise(1.4), 3500) * np.exp(-T(1.4) * 3.2) * .9; s[:len(q)] += q
    h = hp(noise(.5), 800) * np.exp(-T(.5) * 9) * .5; s[:len(h)] += h; return s
@_s('crash', .8)
def _crash(dur=None, pitch=1.0): return noise(.9, hf=700) * np.exp(-T(.9) * 5)
@_s('sparkle', .2)
def _sparkle(dur=None, pitch=1.0):
    s = np.zeros(int(SR * .9))
    for i, f in enumerate([1568, 1976, 2349, 2637]):
        p = pluck(f * pitch, .5, np.sin, 6); a = int(i * .08 * SR); s[a:a + len(p)] += p[:len(s) - a]
    return s
@_s('ding', .2)
def _ding(dur=None, pitch=1.0): return pluck(1568 * pitch, .5, np.sin, 5)
@_s('gasp', .4)
def _gasp(dur=None, pitch=1.0): return noise(.3, fc=3000, hf=500) * np.sin(np.pi * T(.3) / .3)
@_s('raspberry', .35)
def _rasp(dur=None, pitch=1.0): return noise(.35, fc=1500, hf=200) * (.6 + .4 * np.sign(np.sin(2 * np.pi * 30 * T(.35)))) * np.exp(-T(.35) * 3)
@_s('skid', .35)
def _skid(dur=None, pitch=1.0): return noise(dur or .25, hf=1800) * np.exp(-T(dur or .25) * 7)
@_s('twang', .4)
def _twang(dur=None, pitch=1.0): return lp(slide(2200 * pitch, 300 * pitch, .6, tri), 6000) * np.exp(-T(.6) * 5)
@_s('whiff', .15)
def _whiff(dur=None, pitch=1.0): return slide(1200, 400, .4, np.sin, 0, 0, .01, .1)
@_s('crack', .6)
def _crack(dur=None, pitch=1.0): return noise(.1, hf=700) * np.exp(-T(.1) * 40)
@_s('splat', .6)
def _splat(dur=None, pitch=1.0):
    n = noise(.3, fc=900) * np.exp(-T(.3) * 12); s = np.zeros(len(n)); s += n; k = np.sin(2 * np.pi * 90 * T(.25)) * np.exp(-T(.25) * 14); s[:len(k)] += k * .7; return s
@_s('giggle', .22)
def _giggle(dur=None, pitch=1.0):
    d = dur or 1.1; n = int(d / .085); s = np.zeros(int(SR * d))
    for i in range(n):
        p = slide((1000 + 100 * (i % 4)) * pitch, (1250 + 100 * (i % 4)) * pitch, .07, np.sin, 0, 0, .005, .03); a = int(i * .085 * SR)
        if a + len(p) <= len(s): s[a:a + len(p)] += p * (1 if i % 7 else .3)
    return s
@_s('scream', .3)
def _scream(dur=None, pitch=1.0): return lp(slide(520 * pitch, 980 * pitch, dur or .7, saw, vib=40, vf=9, a=.01, r=.1), 2600)
@_s('yelp', .22)
def _yelp(dur=None, pitch=1.0): return lp(slide(300 * pitch, 220 * pitch, dur or .8, saw, vib=20, vf=8, a=.02, r=.1), 1800)
@_s('meow', .3)
def _meow(dur=None, pitch=1.0):
    d = dur or .6; t = T(d); f = (600 + 300 * np.sin(np.pi * t / d)) * pitch + 12 * np.sin(2 * np.pi * 7 * t)
    return lp(saw(2 * np.pi * np.cumsum(f) / SR), 2200) * env(len(t), .05, .2, 1)
@_s('bark', .4)
def _bark(dur=None, pitch=1.0):
    d = .16; t = T(d); f = (330 - 140 * t / d) * pitch
    return (lp(saw(2 * np.pi * np.cumsum(f) / SR), 1600) + noise(d, fc=1500) * .3) * np.exp(-t * 10)
@_s('crumbs', .25)
def _crumbs(dur=None, pitch=1.0):
    d = dur or 2.0; s = np.zeros(int(SR * d)); r = np.random.default_rng(9)
    for _ in range(int(d * 20)):
        a = int(r.uniform(0, d - .05) ** 1 * SR); p = noise(.03, hf=2500) * np.exp(-T(.03) * 120) * r.uniform(.3, 1)
        s[a:a + len(p)] += p
    return s
@_s('footsteps', .15)
def _steps(dur=None, pitch=1.0):
    d = dur or 1.0; s = np.zeros(int(SR * d)); step = .0852 / pitch
    for i in range(int(d / step)):
        a = int(i * step * SR); p = noise(.03, hf=2000) * np.exp(-T(.03) * 100); s[a:a + len(p)] += p[:len(s) - a]
    return s
@_s('wah', .4)
def _wah(dur=None, pitch=1.0):
    s = np.zeros(int(SR * 2.6))
    for st, (m, d) in zip([0, .5, 1.0, 1.5], [(58, .45), (57, .45), (56, .45), (55, 1.0)]):
        sig = lp(slide(note(m) * pitch, note(m - .4) * pitch, d, saw, note(m) * .012, 5.5, .04, .15), 1400); a = int(st * SR); s[a:a + len(sig)] += sig
    return s
@_s('fanfare', .3)
def _fanfare(dur=None, pitch=1.0):
    s = np.zeros(int(SR * 1.2))
    for st, m, d in zip([0, .2, .4, .6], [60, 64, 67, 72], [.18, .18, .18, .6]):
        sig = lp(slide(note(m) * pitch, note(m) * pitch, d, saw, note(m) * .006, 6, .01, .1), 2800); a = int(st * SR); s[a:a + len(sig)] += sig
    return s
@_s('plinks', .22)
def _plinks(dur=None, pitch=1.0):
    s = np.zeros(int(SR * 2.4))
    for i, m in enumerate([60, 64, 67, 72, 67, 64, 60, 59, 60, 64, 67, 72]):
        p = pluck(note(m + 12) * pitch, .2, tri, 9) * (1 - i / 18); a = int(i * .18 * SR); s[a:a + len(p)] += p
    return s
@_s('kick', .55)
def _kick(dur=None, pitch=1.0): return kick()
@_s('snare', .45)
def _snare(dur=None, pitch=1.0): return snare()
@_s('party_horn', .3)
def _horn(dur=None, pitch=1.0): return lp(slide(500 * pitch, 520 * pitch, dur or .5, saw, 8, 20, .02, .1), 2000)

# ------------------------------------------------------------------ music styles   fn(tr, t0, dur, bpm, gain)
def _loop(t0, dur, step):
    t = t0; i = 0
    while t < t0 + dur - 1e-6: yield i, t; t += step; i += 1

@R.music('sneaky')
def m_sneaky(tr, t0, dur, bpm=100, g=1.0):
    seq = [45, 46, 45, 44, 45, 46, 47, 46]; st = 60 / bpm / 2 * 1.0
    for i, t in _loop(t0, dur, .3):
        tr.put(t, pluck(note(seq[i % 8]), .28, tri, 10), .5 * g)
        if i % 2 == 0: tr.put(t + .15, pluck(note(seq[i % 8] + 24), .1, sqr, 30), .08 * g)
        if i % 2 == 1: tr.put(t, noise(.03, hf=3000) * np.exp(-T(.03) * 90), .15 * g)

@R.music('chase')
def m_chase(tr, t0, dur, bpm=176, g=1.0):
    b = 60 / bpm; bass = [45, 45, 48, 45, 50, 48, 45, 43]; mel = [69, 72, 76, 72, 74, 72, 69, 67]
    for i, t in _loop(t0, dur, b):
        tr.put(t, pluck(note(bass[i % 8]), b * .9, tri, 9), .5 * g)
        tr.put(t, kick() if i % 2 == 0 else snare(), (.55 if i % 2 == 0 else .45) * g)
        tr.put(t + b / 2, hat(), .28 * g); tr.put(t + b / 2, stab([note(57), note(60), note(64)], .1), .22 * g)
        tr.put(t, pluck(note(mel[i % 8]), b * .8, sqr, 10), .1 * g)

@R.music('lounge')
def m_lounge(tr, t0, dur, bpm=140, g=1.0):
    for i, t in _loop(t0, dur, .42): tr.put(t, pluck(note([48, 50, 52, 50][i % 4]), .35, tri, 7), .3 * g)
    for i, t in _loop(t0 + .2, dur, .84): tr.put(t, stab([note(60), note(63), note(67)], .4, 1500), .18 * g)

@R.music('smug')
def m_smug(tr, t0, dur, bpm=140, g=1.0):
    for i, t in _loop(t0, dur, .42): tr.put(t, pluck(note([48, 55, 52, 55][i % 4]), .35, tri, 7), .35 * g)
    for i, t in _loop(t0 + .2, dur, .84): tr.put(t, stab([note(60), note(64), note(67)], .3, 1800), .2 * g)

@R.music('happy')
def m_happy(tr, t0, dur, bpm=140, g=1.0):
    b = 60 / bpm; mel = [72, 76, 79, 76, 74, 77, 81, 77]
    for i, t in _loop(t0, dur, b / 2):
        tr.put(t, pluck(note(mel[i % 8]), b * .45, tri, 10), .22 * g)
        if i % 2 == 0: tr.put(t, pluck(note([48, 55, 53, 55][(i // 2) % 4]), b * .8, tri, 8), .35 * g)
        if i % 4 == 2: tr.put(t, snare(), .2 * g)
        if i % 4 == 0: tr.put(t, kick(), .3 * g)

@R.music('sad')
def m_sad(tr, t0, dur, bpm=70, g=1.0):
    for i, t in _loop(t0, dur, 1.0): tr.put(t, pluck(note([45, 43, 41, 40][i % 4]), 1.0, tri, 3), .3 * g)
    for i, t in _loop(t0 + .5, dur, 2.0): tr.put(t, stab([note(57), note(60), note(64)], .8, 1200), .12 * g)

@R.music('tension')
def m_tension(tr, t0, dur, bpm=120, g=1.0):
    n = int(dur / .045)
    for i in range(n):
        tr.put(t0 + i * .045, snare() * (.1 + i / max(1, n) * .5), .6 * g) if i % 2 == 0 else None
    for i, t in _loop(t0, dur, .5): tr.put(t, pluck(note(36 + (i % 2)), .45, tri, 6), .4 * g)

@R.music('dizzy')
def m_dizzy(tr, t0, dur, bpm=100, g=1.0):
    for i, m in enumerate([60, 64, 67, 72, 67, 64, 60, 59, 60, 64, 67, 72]):
        if i * .18 < dur: tr.put(t0 + i * .18, pluck(note(m + 12), .2, tri, 9), .22 * g * (1 - i / 18))
    for i, t in _loop(t0, dur, .3): tr.put(t, pluck(note(45 + (i % 2) * 7), .25, tri, 10), .3 * g)

@R.music('none')
def m_none(tr, t0, dur, bpm=0, g=1.0): pass


# ################################################################################################
# ENGINE: story interpreter, actors, camera, validation, plugins
# ################################################################################################
"""Story interpreter + renderer.  A story is a JSON file: scenes -> actors / props / fx / camera / sfx / music."""
import os, sys, json, math, hashlib, subprocess, time, glob, shutil, importlib.util
from multiprocessing import Pool
import skia

EASE = {'linear': lambda k: k, 'smooth': ease, 'out': eout, 'in': ein, 'back': back}
TUPLE_KEYS = {'f1', 'f2', 'b1', 'b2', 'lh', 'rh', 'lf', 'rf'}
sn = math.sin

def _num(x): return isinstance(x, (int, float)) and not isinstance(x, bool)

# ================================================================ value specs
def val(spec, u, dur=None):
    """number | [from,to] | [[t,v],[t,v,'ease'],...] | {'from','to','t0','t1','ease'} | {'base':spec,'add':[{sin|arc|shake}...]}"""
    if spec is None: return 0.0
    if _num(spec): return float(spec)
    if isinstance(spec, (list, tuple)):
        if spec and isinstance(spec[0], (list, tuple)):
            ks = sorted(spec, key=lambda k: k[0])
            if u <= ks[0][0]: return float(ks[0][1])
            for a, b in zip(ks, ks[1:]):
                if u <= b[0]:
                    e = EASE[b[2] if len(b) > 2 else 'smooth']
                    return lerp(a[1], b[1], e((u - a[0]) / max(1e-9, b[0] - a[0])))
            return float(ks[-1][1])
        if len(spec) == 2: return lerp(spec[0], spec[1], ease(u / dur)) if dur else float(spec[0])
        raise ValueError(f'bad value spec {spec}')
    if isinstance(spec, dict):
        if 'base' in spec: x = val(spec['base'], u, dur)
        elif 'from' in spec:
            t0 = spec.get('t0', 0); t1 = spec.get('t1', dur or 1)
            x = lerp(spec['from'], spec['to'], EASE[spec.get('ease', 'smooth')](clamp((u - t0) / max(1e-9, t1 - t0))))
        else: x = 0.0
        for comp in spec.get('add', []):
            if 'sin' in comp:
                if comp.get('t0', 0) <= u <= comp.get('t1', 1e9):
                    x += comp['sin'] * sn(u * comp.get('freq', 1) * 2 * math.pi + comp.get('phase', 0))
            elif 'arc' in comp:
                k = (u - comp['t0']) / max(1e-9, comp['t1'] - comp['t0'])
                if 0 <= k <= 1: x += comp['arc'] * sn(math.pi * k) ** comp.get('pow', 1.0)
            elif 'shake' in comp:
                k = (u - comp['t0']) / comp.get('dur', .4)
                if 0 <= k <= 1: x += comp['shake'] * (1 - k) ** 2 * sn(k * comp.get('freq', 36))
            else: raise ValueError(f'unknown add component {comp}')
        return x
    raise ValueError(f'bad value spec {spec!r}')

def evalparams(d, u, dur):
    out = {}
    for k, v in d.items():
        if k in ('type', 'id', 'follow', 'attach', 'text', 'color', 'from', 'to', 'screen', 'z', 'states', 'set', 'palette', 'headonly', 'shadow'):
            out[k] = v
        elif isinstance(v, (str, bool)) or v is None: out[k] = v
        else: out[k] = val(v, u, dur)
    return out

def _active(spec, u, dur):
    return spec.get('from', 0) <= u <= spec.get('to', dur + 1)

# ================================================================ characters
def resolve_char(story, name):
    chars = story.get('characters', {})
    chain = []; n = name
    while n in chars or n in R.CHARS:
        d = chars.get(n) or R.CHARS[n]; chain.append(d.get('palette', {})); n = d['base']
    if n not in ('cat', 'dog', 'mouse'): raise ValueError(f"unknown character type '{name}'")
    pal = {}
    for p in reversed(chain): pal.update(p)
    return n, pal

def _palette(base_who, pal):
    who = dict(base_who)
    for k, v in pal.items(): who[k] = rgb(v) if isinstance(v, str) else v
    return who

def _full(kind, st):
    p = dict(QD if kind == 'quad' else MD)
    pose = st.get('pose', 'stand'); ex = st.get('expr', 'neutral')
    if pose not in R.POSES[kind]: raise ValueError(f"unknown pose '{pose}' for {kind} (try: {', '.join(R.POSES[kind])})")
    if ex not in R.EXPRS: raise ValueError(f"unknown expression '{ex}' (try: {', '.join(R.EXPRS)})")
    p.update(R.POSES[kind][pose]); p.update(R.EXPRS[ex]); p.update({k: tuple(v) if k in TUPLE_KEYS else v for k, v in st.get('params', {}).items()})
    return p

def _mixd(a, b, k):
    out = {}
    for key in set(a) | set(b):
        x, y = a.get(key, b.get(key)), b.get(key, a.get(key))
        if isinstance(x, tuple): out[key] = tuple(lerp(i, j, k) for i, j in zip(x, y))
        elif _num(x) and _num(y): out[key] = lerp(x, y, k)
        else: out[key] = y if k > .5 else x
    return out

def eval_actor(a, u, dur, t, story, talk=()):
    base_name, pal = resolve_char(story, a['type'])
    pal = dict(pal); pal.update(a.get('palette', {}))
    is_mouse = base_name == 'mouse'; kind = 'mouse' if is_mouse else 'quad'
    states = sorted(a.get('states') or [{'t': 0}], key=lambda s: s.get('t', 0))
    fulls = [_full(kind, s) for s in states]
    i = 0
    for j, s in enumerate(states):
        if s.get('t', 0) <= u: i = j
    p = fulls[i]
    if i > 0: p = _mixd(fulls[i - 1], fulls[i], ease((u - states[i].get('t', 0)) / max(1e-6, states[i].get('blend', .15))))
    beh, bp = 'breathe', {}
    for s in states[:i + 1]:
        beh = s.get('behavior', beh); bp = s.get('bparams', bp) if 'bparams' in s else bp
    if beh not in R.BEHAVIORS: raise ValueError(f"unknown behavior '{beh}' (try: {', '.join(R.BEHAVIORS)})")
    ev = {k: val(v, u, dur) for k, v in a.get('set', {}).items() if k not in TUPLE_KEYS}
    p.update({k: v for k, v in ev.items()})
    for k in TUPLE_KEYS:
        if k in a.get('set', {}): p[k] = tuple(a['set'][k])
    dy, rot = R.BEHAVIORS[beh](p, u, t, is_mouse, bp)
    for k in ('eo', 'lid', 'mo'):   # re-apply explicit overrides that behaviors may have touched
        if k in ev and beh not in ('laugh',): p[k] = ev[k]
    for tk in talk:   # lip-sync: mouth follows the loudness of the spoken line
        if tk['actor'] == a['id'] and tk['t'] <= u < tk['t'] + tk['dur']:
            env = tk['env']; lv = env[min(len(env) - 1, int((u - tk['t']) * 100))] if env else .5
            p['mo'] = clamp(.1 + lv * .95); p['tg'] = 0.0; p['hr'] += 3 * lv * sn(u * 14); dy -= 2.5 * lv
    x, y = val(a.get('x', 640), u, dur), val(a.get('y', 650), u, dur)
    return dict(kind=kind, base=base_name, pal=pal, p=p, x=x, y=y, dy=dy, rot=rot + val(a.get('rot', 0), u, dur),
                scale=val(a.get('scale', 1.0), u, dur), flip=a.get('flip', 1) if not isinstance(a.get('flip', 1), (dict, list)) else (1 if val(a['flip'], u, dur) >= 0 else -1),
                sx=val(a.get('sx', 1), u, dur), sy=val(a.get('sy', 1), u, dur))

def draw_actor(c, a, info):
    who = None
    x, y, s, fl = info['x'], info['y'] + info['dy'], info['scale'], info['flip']
    if a.get('shadow', True) and not a.get('headonly'):
        h = max(0, -info['dy']); gw = (58 if info['kind'] == 'mouse' else 150) * s * max(.4, 1 - h / 420)
        shadow(c, info['x'] + 20 * fl * s, info['y'] + (6 if info['kind'] == 'mouse' else 8), gw, 60 if h < 5 else 45)
    if info['kind'] == 'mouse':
        mouse(c, x, y, s, fl, info['p'], info['sx'], info['sy'], info['rot'], pal={k: rgb(v) if isinstance(v, str) else v for k, v in info['pal'].items()})
    else:
        who = _palette(CAT if info['base'] == 'cat' else DOG, info['pal'])
        if a.get('headonly'): head_only(c, who, x, y, s, info['rot'], fl, pose=info['p'])
        else: quad(c, who, x, y, s, fl, info['p'], info['sx'], info['sy'], info['rot'])

# ================================================================ scene rendering
_bg_cache = {}
_STORY_DIR = '.'
def get_bg(bg):
    kind = bg.get('kind', 'porch')
    if kind == 'image':
        path = bg['file'] if os.path.isabs(bg['file']) else os.path.join(_STORY_DIR, bg['file'])
        key = ('image', path, os.path.getmtime(path))
        if key not in _bg_cache:
            img = skia.Image.MakeFromEncoded(skia.Data.MakeFromFileName(path))
            if img is None: raise ValueError(f'cannot read image {path}')
            sf = skia.Surface(W, H); cc = sf.getCanvas(); sc = max(W / img.width(), H / img.height())
            cc.save(); cc.translate((W - img.width() * sc) / 2, (H - img.height() * sc) / 2); cc.scale(sc, sc); cc.drawImage(img, 0, 0); cc.restore()
            e = skia.Surface(1, 1); e.getCanvas().clear(skia.ColorTRANSPARENT)
            _bg_cache[key] = {'far': sf.makeImageSnapshot(), 'mid': e.makeImageSnapshot(), 'floor': e.makeImageSnapshot(), 'hy': bg.get('hy', 520)}
        return _bg_cache[key]
    if kind not in R.BGS: raise ValueError(f"unknown background '{kind}' (try: {', '.join(R.BGS)}, image)")
    key = (kind, bg.get('seed', 3), bg.get('tone', 0), bg.get('hy', 520))
    if key not in _bg_cache: _bg_cache[key] = R.BGS[kind](*key[1:])
    return _bg_cache[key]

def _wrap(text, n):
    words, lines, cur = text.split(), [], ''
    for w_ in words:
        if len(cur) + len(w_) + 1 > n and cur: lines.append(cur); cur = w_
        else: cur = (cur + ' ' + w_).strip()
    if cur: lines.append(cur)
    return lines[:2] if len(lines) > 2 else lines

def render_frame(c, scene, u, t, story, talk=()):
    dur = scene['duration']; cam = scene.get('camera', {})
    z = max(1.0, val(cam.get('zoom', 1.2), u, dur)); cx = val(cam.get('x', 640), u, dur); cy = val(cam.get('y', 500), u, dur); roll = val(cam.get('roll', 0), u, dur)
    cx = clamp(cx, W / (2 * z), W - W / (2 * z)); cy = clamp(cy, H / (2 * z), H - H / (2 * z))
    c.save(); c.translate(W / 2, H / 2); c.rotate(roll); c.scale(z, z); c.translate(-cx, -cy)
    bg = scene.get('bg', {})
    L = get_bg(bg); draw_layers(c, L, val(bg.get('off', 0), u, dur), bg.get('far_k', .05), bg.get('mid_k', .25))
    ctx = {'pos': {}, 'story': story}
    items = []; order = 0
    for pr in scene.get('props', []):
        if not _active(pr, u, dur): continue
        v = evalparams(pr, u, dur); v.setdefault('x', 640); v.setdefault('y', 650)
        v['_u'] = u - pr.get('from', 0)
        items.append(('prop', pr, v, order)); order += 1
    actor_info = []
    for a in scene.get('actors', []):
        if not _active(a, u, dur): continue
        info = eval_actor(a, u, dur, t, story, talk)
        ctx['pos'][a['id']] = dict(x=info['x'], y=info['y'] + info['dy'], flip=info['flip'], scale=info['scale'])
        actor_info.append((a, info))
    for pr, v in [(i[1], i[2]) for i in items]:
        at = pr.get('attach')
        if at and at in ctx['pos']:
            ap = ctx['pos'][at]; v['x'] = ap['x'] + pr.get('dx', 0) * ap['flip']
            v['y'] = ap['y'] + pr.get('dy', 0)
            if 'rot' in pr and ap['flip'] < 0: v['rot'] = -v['rot']
    drawables = []
    for kind, pr, v, o in items:
        drawables.append((pr.get('z', v['y']), o, kind, pr, v))
    for a, info in actor_info:
        drawables.append((a.get('z', info['y']), 1000 + len(drawables), 'actor', a, info))
    drawables.sort(key=lambda d: (d[0], d[1]))
    for z_, o, kind, spec, v in drawables:
        if kind == 'prop':
            if spec['type'] not in R.PROPS: raise ValueError(f"unknown prop '{spec['type']}' (try: {', '.join(R.PROPS)})")
            R.PROPS[spec['type']](c, v, v['_u'], t)
        else: draw_actor(c, spec, v)
    screen_fx = []
    for f in scene.get('fx', []):
        if not _active(f, u, dur): continue
        if f['type'] not in R.FX: raise ValueError(f"unknown fx '{f['type']}' (try: {', '.join(R.FX)})")
        v = evalparams(f, u, dur); fu = u - f.get('from', 0)
        if f.get('screen', f['type'] == 'caption'): screen_fx.append((f, v, fu))
        else: R.FX[f['type']](c, v, fu, t, ctx)
    c.restore()
    vignette(c)
    for f, v, fu in screen_fx: R.FX[f['type']](c, v, fu, t, ctx)
    for tk in talk:   # subtitles
        if tk.get('sub') and tk['t'] <= u < tk['t'] + tk['dur'] + .25:
            al = min(clamp((u - tk['t']) / .1), clamp((tk['t'] + tk['dur'] + .25 - u) / .2)); lines = _wrap(tk['text'], 36)
            for i, l in enumerate(lines): _text(c, 640, 668 - (len(lines) - 1 - i) * 46, l, 38, tk.get('color', '#ffffff'), 0, int(255 * al))
    # transitions / flashes
    def veil(color, a):
        if a > 0: c.drawRect(skia.Rect.MakeLTRB(0, 0, W, H), P(rgb(color, int(255 * clamp(a)))))
    intro = scene.get('intro'); outro = scene.get('outro')
    if intro:
        it = intro if isinstance(intro, dict) else {'type': intro}; d = it.get('dur', .25)
        if u < d: veil('#000000' if it['type'] == 'fade' else '#ffffff', 1 - u / d)
    if outro:
        ot = outro if isinstance(outro, dict) else {'type': outro}; d = ot.get('dur', .4)
        if u > dur - d: veil('#000000' if ot['type'] == 'fade' else '#ffffff', (u - (dur - d)) / d)
    for fl in scene.get('flashes', []):
        if fl['t'] <= u <= fl['t'] + fl.get('dur', .12): veil(fl.get('color', '#ffffff'), fl.get('alpha', 1) * (1 - (u - fl['t']) / fl.get('dur', .12)))

# ================================================================ validation
def validate(story):
    errs = []
    scenes = story.get('scenes')
    if not scenes: return ['story has no "scenes"']
    for i, s in enumerate(scenes, 1):
        tag = f'scene {i}'
        if not _num(s.get('duration')) or s['duration'] <= 0: errs.append(f'{tag}: needs a positive "duration"')
        bk = s.get('bg', {}).get('kind', 'porch')
        if bk == 'image':
            fp = s['bg'].get('file', '')
            if not os.path.exists(fp if os.path.isabs(fp) else os.path.join(_STORY_DIR, fp)): errs.append(f"{tag}: background image '{fp}' not found")
        elif bk not in R.BGS: errs.append(f"{tag}: unknown bg kind '{bk}' (have: {', '.join(R.BGS)}, image)")
        ids = set()
        for a in s.get('actors', []):
            if 'id' not in a: errs.append(f'{tag}: actor without "id"'); continue
            ids.add(a['id'])
            try: resolve_char(story, a.get('type', '?'))
            except ValueError as e: errs.append(f'{tag}: {e}')
            for st in a.get('states', []):
                if 'pose' in st and st['pose'] not in set(R.POSES['quad']) | set(R.POSES['mouse']): errs.append(f"{tag}: unknown pose '{st['pose']}'")
                if 'expr' in st and st['expr'] not in R.EXPRS: errs.append(f"{tag}: unknown expression '{st['expr']}'")
                if 'behavior' in st and st['behavior'] not in R.BEHAVIORS: errs.append(f"{tag}: unknown behavior '{st['behavior']}'")
        for p in s.get('props', []):
            if p.get('type') not in R.PROPS: errs.append(f"{tag}: unknown prop '{p.get('type')}' (have: {', '.join(R.PROPS)})")
        for f in s.get('fx', []):
            if f.get('type') not in R.FX: errs.append(f"{tag}: unknown fx '{f.get('type')}' (have: {', '.join(R.FX)})")
        for q in s.get('sfx', []):
            if q.get('name') not in R.SFX: errs.append(f"{tag}: unknown sfx '{q.get('name')}' (have: {', '.join(R.SFX)})")
        for q in s.get('say', []):
            if q.get('actor') not in ids: errs.append(f"{tag}: say cue refers to unknown actor '{q.get('actor')}'")
            if not str(q.get('text', '')).strip(): errs.append(f'{tag}: say cue without text')
        m = s.get('music'); ms = m if isinstance(m, str) else (m or {}).get('style')
        if ms and ms not in R.MUSIC: errs.append(f"{tag}: unknown music '{ms}' (have: {', '.join(R.MUSIC)})")
    return errs

# ================================================================ plugins
def load_plugins(dirs):
    n = 0
    for d in dirs:
        for f in sorted(glob.glob(os.path.join(d, '*.py'))):
            if os.path.basename(f).startswith('_'): continue
            spec = importlib.util.spec_from_file_location('toonvid_plugin_' + os.path.basename(f)[:-3], f)
            m = importlib.util.module_from_spec(spec); m.__dict__.update({k: v for k, v in globals().items() if not k.startswith('__')}); spec.loader.exec_module(m); n += 1
    return n


# ################################################################################################
# EXTRA BACKGROUNDS  (procedural - no image files needed)
# ################################################################################################
def _layers(hy, far=None, mid=None, floor=None):
    def mk(fn):
        s = skia.Surface(W, H); c = s.getCanvas(); c.clear(skia.ColorTRANSPARENT)
        if fn: fn(c)
        return s.makeImageSnapshot()
    return {'far': mk(far), 'mid': mk(mid), 'floor': mk(floor), 'hy': hy}

def _vgrad(y0, y1, cols, pos=None): return skia.GradientShader.MakeLinear([(0, y0), (0, y1)], cols, pos)
def _fill(c, x0, y0, x1, y1, col): c.drawRect(skia.Rect.MakeLTRB(x0, y0, x1, y1), P(col))
def _floor_lines(c, hy, col, a=110, step0=14):
    y, step = hy, step0
    while y < H:
        y += step; step *= 1.22; line(c, (0, y), (W, y), 3, rgb(col, a))

@R.background('room')
def bg_room(seed, tone, hy):
    wall = ['#f6d9a8', '#cfe3f5', '#f5c6d6'][int(seed) % 3]
    def far(c):
        _fill(c, 0, 0, W, hy + 6, rgb(wall))
        for x in range(0, W, 160): _fill(c, x, 0, x + 80, hy, rgb('#ffffff', 28))
        _fill(c, 0, hy - 90, W, hy + 6, rgb('#a9703d')); line(c, (0, hy - 90), (W, hy - 90), 5, INK)
    def mid(c):
        for fx_, fy_, fw, fh in [(120, 90, 150, 190), (520, 70, 190, 150), (960, 100, 140, 180)]:
            _fill(c, fx_, fy_, fx_ + fw, fy_ + fh, rgb('#7a4a22')); _fill(c, fx_ + 10, fy_ + 10, fx_ + fw - 10, fy_ + fh - 10, rgb('#9ccf9c' if fx_ % 2 else '#9cc3f0'))
        for bx in range(30, W, 90): blob(c, [(bx, 30), (bx + 60, 30), (bx + 30, 78)], rgb(['#ff5a6a', '#ffd23a', '#5ad0ff', '#7ae07a'][(bx // 90) % 4]), INK, 3, False)
        line(c, (0, 30), (W, 30), 4, INK)
    def floor(c):
        c.drawRect(skia.Rect.MakeLTRB(0, hy, W, H), P(shader=_vgrad(hy, H, [rgb('#d98c5f'), rgb('#b8643a')])))
        for y in range(hy, H, 36): line(c, (0, y), (W, y), 3, rgb('#6a3a16', 90))
    return _layers(hy, far, mid, floor)

@R.background('park')
def bg_park(seed, tone, hy):
    rnd = random.Random(int(seed))
    def far(c):
        c.drawRect(skia.Rect.MakeLTRB(0, 0, W, hy + 6), P(shader=_vgrad(0, hy, [rgb('#5fb0ff'), rgb('#bfe6ff'), rgb('#fff3c8')], [0, .65, 1])))
        for _ in range(6):
            cx_, cy_ = rnd.uniform(0, W), rnd.uniform(40, 220)
            for k in range(4): ell(c, cx_ + k * 40, cy_ + (k % 2) * 8, rnd.uniform(40, 70), rnd.uniform(20, 32), rgb('#ffffff', 220), out=None)
        for x in range(-100, W + 200, 420): ell(c, x, hy + 10, 360, 120, rgb('#93d37e'), out=None)
        for x in range(60, W + 200, 380): ell(c, x, hy + 20, 300, 90, rgb('#76bb62'), out=None)
    def mid(c):
        for tx in range(70, W, 260):
            h = rnd.uniform(130, 220)
            _fill(c, tx - 12, hy - h * .55, tx + 12, hy + 6, rgb('#8a5a2e'))
            for k in range(5): ell(c, tx + rnd.uniform(-48, 48), hy - h * .75 + rnd.uniform(-34, 34), rnd.uniform(46, 66), rnd.uniform(40, 56), rgb(rnd.choice(['#4fa04a', '#5fb455', '#3f8c40'])), out=None)
        for x in range(0, W, 46): _fill(c, x, hy - 56, x + 28, hy + 4, rgb('#fff6e0')); _fill(c, x, hy - 56, x + 28, hy - 48, rgb('#e6d6b0'))
        _fill(c, 0, hy - 40, W, hy - 30, rgb('#fff6e0'))
    def floor(c):
        c.drawRect(skia.Rect.MakeLTRB(0, hy, W, H), P(shader=_vgrad(hy, H, [rgb('#86d36f'), rgb('#4f9f45')])))
        _floor_lines(c, hy, '#2f7a30', 70)
        for _ in range(90):
            x, y = rnd.uniform(0, W), rnd.uniform(hy + 10, H); line(c, (x, y), (x - 3, y - 9), 2.5, rgb('#2f7a30', 150)); line(c, (x, y), (x + 4, y - 8), 2.5, rgb('#2f7a30', 150))
    return _layers(hy, far, mid, floor)

@R.background('night')
def bg_night(seed, tone, hy):
    rnd = random.Random(int(seed))
    def far(c):
        c.drawRect(skia.Rect.MakeLTRB(0, 0, W, hy + 6), P(shader=_vgrad(0, hy, [rgb('#0b1030'), rgb('#1c2a6a'), rgb('#6a4f9f')], [0, .6, 1])))
        for _ in range(80): c.drawCircle(rnd.uniform(0, W), rnd.uniform(0, hy * .7), rnd.uniform(1, 2.6), P(rgb('#ffffff', rnd.randint(120, 255))))
        c.drawCircle(W * .75, 140, 120, P(shader=skia.GradientShader.MakeRadial((W * .75, 140), 130, [rgb('#fff6d0', 120), rgb('#fff6d0', 0)], [0, 1])))
        c.drawCircle(W * .75, 140, 58, P(rgb('#fff3c4'))); pass
        _skyline(c, rnd, hy - 10, rgb('#161c48'), 100, 250, 40, 80, rgb('#ffd98a', 200)); _skyline(c, rnd, hy + 4, rgb('#0f1438'), 60, 170, 50, 90, rgb('#ffcf6a', 170))
    def mid(c):
        for x in range(140, W, 400):
            _fill(c, x - 5, hy - 250, x + 5, hy + 6, rgb('#1a1a2e')); c.drawCircle(x, hy - 258, 70, P(shader=skia.GradientShader.MakeRadial((x, hy - 258), 80, [rgb('#ffe9a0', 170), rgb('#ffe9a0', 0)], [0, 1])))
            ell(c, x, hy - 256, 16, 12, rgb('#ffe9a0'), out=INK, ow=3)
    def floor(c):
        c.drawRect(skia.Rect.MakeLTRB(0, hy, W, H), P(shader=_vgrad(hy, H, [rgb('#3a4270'), rgb('#232848')])))
        _floor_lines(c, hy, '#12152e', 150)
    return _layers(hy, far, mid, floor)

@R.background('beach')
def bg_beach(seed, tone, hy):
    rnd = random.Random(int(seed))
    def far(c):
        c.drawRect(skia.Rect.MakeLTRB(0, 0, W, hy + 6), P(shader=_vgrad(0, hy, [rgb('#4fb0ff'), rgb('#a6e0ff'), rgb('#fff1c9')], [0, .55, 1])))
        c.drawCircle(W * .7, 130, 150, P(shader=skia.GradientShader.MakeRadial((W * .7, 130), 160, [rgb('#fffbe0', 200), rgb('#fffbe0', 0)], [0, 1])))
        c.drawRect(skia.Rect.MakeLTRB(0, hy - 110, W, hy + 6), P(shader=_vgrad(hy - 110, hy, [rgb('#2aa6d9'), rgb('#6fd3f0')])))
        for k in range(26): x = rnd.uniform(0, W); y = rnd.uniform(hy - 100, hy - 8); line(c, (x, y), (x + 40, y), 3, rgb('#ffffff', 180))
    def mid(c):
        for x in range(160, W, 430):
            pth = skia.Path(); pth.moveTo(x, hy + 4); pth.quadTo(x + 30, hy - 120, x - 10, hy - 230)
            c.drawPath(pth, P(INK, 'stroke', 24)); c.drawPath(pth, P(rgb('#a9703d'), 'stroke', 16))
            for k in range(6): ell(c, x - 10 + 62 * math.cos(k * 1.05), hy - 232 + 28 * math.sin(k * 1.05), 62, 15, rgb('#3fae4a'), math.degrees(k * 1.05), INK, 3)
    def floor(c):
        c.drawRect(skia.Rect.MakeLTRB(0, hy, W, H), P(shader=_vgrad(hy, H, [rgb('#f5dda4'), rgb('#dcb878')])))
        for _ in range(140): c.drawCircle(rnd.uniform(0, W), rnd.uniform(hy + 6, H), rnd.uniform(1, 2.6), P(rgb('#b8914f', 140)))
    return _layers(hy, far, mid, floor)

@R.background('kitchen')
def bg_kitchen(seed, tone, hy):
    def far(c):
        _fill(c, 0, 0, W, hy + 6, rgb('#fbe7c6')); _fill(c, 0, hy - 230, W, hy + 6, rgb('#f4f1ea'))
        for x in range(0, W, 70): line(c, (x, hy - 230), (x, hy), 2, rgb('#c9c2b0'))
        for y in range(int(hy - 230), hy, 70): line(c, (0, y), (W, y), 2, rgb('#c9c2b0'))
        _fill(c, 0, hy - 4, W, hy + 6, rgb('#8a5a35'))
    def mid(c):
        for x in range(40, W, 330):
            _fill(c, x, 30, x + 290, 190, rgb('#b9783f')); line(c, (x + 145, 30), (x + 145, 190), 4, INK)
            c.drawRect(skia.Rect.MakeLTRB(x, 30, x + 290, 190), P(INK, 'stroke', 4)); c.drawCircle(x + 130, 120, 7, P(rgb('#e6e6e6'))); c.drawCircle(x + 160, 120, 7, P(rgb('#e6e6e6')))
        _fill(c, 520, 230, 760, hy - 250, rgb('#8ec9ff')); c.drawRect(skia.Rect.MakeLTRB(520, 230, 760, hy - 250), P(rgb('#7a4a22'), 'stroke', 10))
    def floor(c):
        y, step, row = hy, 14, 0
        while y < H:
            y2 = y + step
            n = max(4, int(W / (step * 3.2)))
            for k in range(-1, n + 1):
                x0 = k * W / n + (row % 2) * W / n / 2
                c.drawRect(skia.Rect.MakeLTRB(x0, y, x0 + W / n, y2 + 1), P(rgb('#ffffff' if (k + row) % 2 else '#d86a5a')))
            y = y2; step *= 1.22; row += 1
        line(c, (0, hy), (W, hy), 3, INK)
    return _layers(hy, far, mid, floor)

# ################################################################################################
# EXTRAS THAT USED TO BE THE EXAMPLE PLUGIN (now built in): cake prop, joy_jump, beg pose, applause, party music, white dog
# ################################################################################################
@R.prop('cake')
def p_cake(c, v, u, t):
    x, y, s = v['x'], v['y'], v.get('scale', 1.0)
    c.save(); c.translate(x, y); c.scale(s, s)
    blob(c, [(-90, 0), (90, 0), (90, -60), (-90, -60)], rgb('#f7c6d9'), INK, 4, False)
    blob(c, [(-70, -60), (70, -60), (70, -112), (-70, -112)], rgb('#fff1dc'), INK, 4, False)
    for i in range(7): ell(c, -84 + i * 28, -58, 14, 12, rgb('#ffffff'), ow=3)
    n = int(v.get('candles', 3))
    for k in range(n):
        cx_ = -40 + k * (80 / max(1, n - 1)) if n > 1 else 0
        c.drawRect(skia.Rect.MakeLTRB(cx_ - 5, -148, cx_ + 5, -112), P(rgb(['#5ad0ff', '#ffd23a', '#7ae07a'][k % 3])))
        fl = 1 + .15 * math.sin(t * 14 + k); ell(c, cx_, -158, 6 * fl, 11 * fl, rgb('#ffb02e'), out=INK, ow=2)
    c.restore()

@R.behavior('joy_jump')
def b_joy_jump(p, u, t, is_mouse, bp):
    k = abs(math.sin(u * bp.get('speed', 4))); p['eo'] = 1.1; p['smile'] = 1.0; p['mo'] = .4
    return -bp.get('height', 70) * k, 6 * math.sin(u * bp.get('speed', 4))

R.pose('quad', 'beg', by=-80, br=-35, hx=70, hy=-150, f1=(40, -120), f2=(66, -110), b1=(20, -8), b2=(-40, -8), ta=-30, tl=80)
R.character('white_dog', 'dog', {'fur': '#ffffff', 'dark': '#8a8f9c', 'light': '#ffffff', 'ear_in': '#555a66'})

@R.sfx('applause', .35)
def _applause(dur=None, pitch=1.0):
    d = dur or 2.0; n = noise(d, fc=6000, hf=1500); e = np.clip(T(d) / .2, 0, 1) * np.clip((d - T(d)) / .5, 0, 1)
    clap = (np.random.default_rng(3).random(len(n)) > .9985).astype(float)
    return n * e * .5 + lp(clap, 5000) * 6 * e

@R.music('party')
def m_party(tr, t0, dur, bpm=150, g=1.0):
    b = 60 / bpm; mel = [72, 74, 76, 79, 76, 74, 72, 67]; t = t0; i = 0
    while t < t0 + dur - 1e-6:
        tr.put(t, pluck(note(mel[i % 8]), b * .45, tri, 9), .25 * g)
        if i % 2 == 0: tr.put(t, pluck(note([48, 55, 50, 55][(i // 2) % 4]), b * .9, tri, 8), .35 * g); tr.put(t, kick(), .3 * g)
        else: tr.put(t, hat(), .25 * g)
        if i % 4 == 2: tr.put(t, snare(), .22 * g)
        t += b / 2; i += 1

# ################################################################################################
# VOICE  (offline text-to-speech + lip-sync)   scene key:  "say": [{"t":1.0,"actor":"cat","text":"Hello!"}]
# Uses espeak-ng if installed (free, any OS), else the pyttsx3 package. If neither exists the story still renders:
# the mouth moves on a synthetic rhythm and subtitles are shown, there is just no spoken audio.
# ################################################################################################
VOICE_PRESETS = {'cat': dict(pitch=72, speed=190), 'dog': dict(pitch=12, speed=150), 'mouse': dict(pitch=99, speed=225)}
SUB_COLORS = {'cat': '#ffd9a0', 'dog': '#d6ecff', 'mouse': '#ece6ff'}

def tts_backend():
    for exe in ('espeak-ng', 'espeak'):
        if shutil.which(exe): return exe
    try:
        import pyttsx3   # noqa
        return 'pyttsx3'
    except Exception: return None

def _read_wav(path):
    with wave.open(path, 'rb') as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth(); raw = w.readframes(n)
    if sw != 2: raise ValueError('only 16-bit wav supported')
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768
    if ch > 1: x = x.reshape(-1, ch).mean(1)
    if sr != SR: x = np.interp(np.arange(int(len(x) * SR / sr)) / SR * sr, np.arange(len(x)), x)
    return x

def _synth(text, base, cue, cache):
    be = tts_backend()
    if be is None: return None
    pre = VOICE_PRESETS[base]; voice = cue.get('voice', 'en-us'); pitch = int(cue.get('pitch', pre['pitch'])); speed = int(cue.get('speed', pre['speed']))
    key = hashlib.sha1(f'{be}|{text}|{voice}|{pitch}|{speed}'.encode()).hexdigest()[:14]
    os.makedirs(cache, exist_ok=True); path = os.path.join(cache, f'voice_{key}.wav')
    try:
        if not os.path.exists(path):
            if be == 'pyttsx3':
                import pyttsx3; e = pyttsx3.init(); e.setProperty('rate', speed); e.save_to_file(text, path); e.runAndWait()
            else: subprocess.run([be, '-v', voice, '-p', str(pitch), '-s', str(speed), '-w', path, text], check=True, stderr=subprocess.DEVNULL)
        x = _read_wav(path)
    except Exception as ex:
        print(f'  (voice skipped for "{text[:30]}": {ex})'); return None
    pk = np.abs(x).max()
    return x / pk * .9 if pk > 0 else None

def _wav_env(x, hz=100):
    win = SR // hz; n = len(x) // win
    if n < 1: return np.zeros(1)
    rms = np.sqrt((x[:n * win].reshape(n, win) ** 2).mean(1)); ref = np.percentile(rms, 95) + 1e-9
    return np.clip(rms / ref, 0, 1)

def _fake_env(text, speed=170, hz=100):
    import re
    syl = max(1, len(re.findall(r'[aeiouyAEIOUY]+', text))); d = max(.5, syl * .19 * 170 / speed); n = int(d * hz); env = np.zeros(n)
    rnd = random.Random(text)
    for k in range(syl):
        c0 = int((k + .5) / syl * n); w_ = max(2, int(n / syl * .4)); amp = rnd.uniform(.55, 1.0)
        for j in range(-w_, w_ + 1):
            if 0 <= c0 + j < n: env[c0 + j] = max(env[c0 + j], amp * (1 - abs(j) / (w_ + 1)))
    return d, env

def prepare_voices(story, cache, synth=True):
    """returns, per scene, a list of talk clips: dict(actor,t,dur,env,text,sub,color,samples,gain)"""
    out = []; warned = False
    for sc in story['scenes']:
        lst = []
        for cue in sc.get('say', []):
            a = next(x for x in sc.get('actors', []) if x['id'] == cue['actor']); base = resolve_char(story, a['type'])[0]
            x = _synth(cue['text'], base, cue, cache) if synth else None
            if synth and x is None and not warned:
                print('  note: no text-to-speech engine found (install espeak-ng) - using silent lip-sync + subtitles'); warned = True
            if x is not None: dur, env = len(x) / SR, _wav_env(x)
            else: dur, env = _fake_env(cue['text'], int(cue.get('speed', VOICE_PRESETS[base]['speed'])))
            lst.append(dict(actor=cue['actor'], t=cue['t'], dur=dur, env=[round(float(v), 3) for v in env], text=cue['text'], sub=cue.get('subtitle', True),
                            color=SUB_COLORS[base], samples=x, gain=cue.get('gain', 1.0)))
        out.append(lst)
    return out

def build_audio(story, starts, total, path, voices):
    tr = Track(total + 1.0)
    for sc, t0, vcs in zip(story['scenes'], starts, voices):
        m = sc.get('music')
        if m:
            if isinstance(m, str): m = {'style': m}
            duck = .55 if vcs else 1.0
            R.MUSIC[m['style']](tr, t0 + m.get('t', 0), (m.get('dur') or sc['duration']) - m.get('t', 0), m.get('bpm') or {'chase': 176, 'sneaky': 100, 'happy': 140, 'sad': 70}.get(m['style'], 120), m.get('gain', 1.0) * duck)
        for cue in sc.get('sfx', []):
            fn, gain = R.SFX[cue['name']]; tr.put(t0 + cue['t'], fn(cue.get('dur'), cue.get('pitch', 1.0)), cue.get('gain', gain))
        for vc in vcs:
            if vc['samples'] is not None: tr.put(t0 + vc['t'], vc['samples'], 1.0 * vc['gain'])
    buf = tr.buf[:int(SR * total)]
    if np.abs(buf).max() > 0: buf = np.tanh(buf * 1.6); buf = buf / np.abs(buf).max() * .92
    fi, fo = int(.25 * SR), int(.5 * SR)
    if len(buf) > fi + fo: buf[:fi] *= np.linspace(0, 1, fi); buf[-fo:] *= np.linspace(1, 0, fo)
    with wave.open(path, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(buf, -1, 1) * 32767).astype(np.int16).tobytes())

# ################################################################################################
# RENDER PIPELINE
# ################################################################################################
VERSION = '2.0'
_loaded = set()
def _ensure_plugins(dirs):
    new = [d for d in dirs if d not in _loaded]
    if new: load_plugins(new); _loaded.update(new)

def _seg_job(job):
    global _STORY_DIR
    i, scene, story, t0, nframes, path, fps, crf, size, plugins, talk, sdir = job
    _STORY_DIR = sdir
    if os.path.exists(path): return i, 0.0
    _ensure_plugins(plugins)
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgra', '-s', f'{W}x{H}', '-r', str(fps), '-i', '-']
    if tuple(size) != (W, H): cmd += ['-vf', f'scale={size[0]}:{size[1]}:flags=lanczos']
    cmd += ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', str(crf), '-pix_fmt', 'yuv420p', '-an', path + '.tmp.mp4']
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE); s = skia.Surface(W, H); c = s.getCanvas(); a = time.time()
    for f in range(nframes):
        render_frame(c, scene, f / fps, t0 + f / fps, story, talk)
        pr.stdin.write(s.makeImageSnapshot().toarray(colorType=skia.kBGRA_8888_ColorType).tobytes())
    pr.stdin.close(); pr.wait(); os.replace(path + '.tmp.mp4', path)
    return i, time.time() - a

def render_story(story, out, workdir='toonvid_build', workers=1, crf=20, plugins=(), log=print, story_dir='.', voice=True):
    global _STORY_DIR
    _STORY_DIR = story_dir
    errs = validate(story)
    if errs: raise SystemExit('Story problems:\n  - ' + '\n  - '.join(errs))
    fps = int(story.get('fps', 30)); size = story.get('size', [W, H]); crf = story.get('crf', crf)
    os.makedirs(workdir, exist_ok=True)
    scenes = story['scenes']; frames = [max(1, round(s['duration'] * fps)) for s in scenes]
    starts, t = [], 0.0
    for n in frames: starts.append(t); t += n / fps
    total = t
    log(f'{len(scenes)} scenes, {total:.1f}s, {sum(frames)} frames @ {fps}fps -> {out}')
    voices = prepare_voices(story, workdir, synth=voice)
    wav = os.path.join(workdir, 'audio.wav'); build_audio(story, starts, total, wav, voices)
    talks = [[{k: v for k, v in c.items() if k != 'samples'} for c in vs] for vs in voices]
    chars = json.dumps(story.get('characters', {}), sort_keys=True); jobs = []; paths = []
    for i, (sc, t0, n) in enumerate(zip(scenes, starts, frames)):
        h = hashlib.sha1((json.dumps(sc, sort_keys=True) + chars + f'{t0:.4f}{n}{fps}{crf}{size}{VERSION}{len(talks[i])}').encode()).hexdigest()[:12]
        path = os.path.join(workdir, f'seg_{i:04d}_{h}.mp4'); paths.append(path)
        jobs.append((i, sc, story, t0, n, path, fps, crf, size, tuple(plugins), talks[i], story_dir))
    todo = [j for j in jobs if not os.path.exists(j[5])]
    log(f'{len(jobs) - len(todo)} cached, {len(todo)} to render with {workers} worker(s)')
    t_start = time.time(); done = 0
    if workers > 1 and len(todo) > 1:
        with Pool(workers) as pool:
            for i, dt in pool.imap_unordered(_seg_job, todo):
                done += 1; log(f'  scene {i + 1} done ({done}/{len(todo)}, {time.time() - t_start:.0f}s elapsed)')
    else:
        for j in todo:
            i, dt = _seg_job(j); done += 1; log(f'  scene {i + 1} done ({done}/{len(todo)}, {time.time() - t_start:.0f}s elapsed)')
    lst = os.path.join(workdir, 'list.txt')
    with open(lst, 'w') as f:
        for p in paths: f.write("file '" + os.path.abspath(p).replace("'", "'\\''") + "'\n")
    vid = os.path.join(workdir, 'video_all.mp4')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', vid], check=True)
    extra = story.get('audio', {}).get('mix_file')
    cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-i', vid, '-i', wav]
    if extra:
        g = story['audio'].get('mix_gain', 1.0)
        cmd += ['-i', extra, '-filter_complex', f'[1:a]volume=1[a1];[2:a]volume={g}[a2];[a1][a2]amix=inputs=2:duration=first:normalize=0[a]', '-map', '0:v', '-map', '[a]']
    cmd += ['-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', out]
    subprocess.run(cmd, check=True)
    log(f'done: {out} ({os.path.getsize(out) / 1e6:.1f} MB, {time.time() - t_start:.0f}s render)')
    return out

def contact_sheet(story, out, times=None, cols=4, tw=480, story_dir='.'):
    global _STORY_DIR
    _STORY_DIR = story_dir
    from PIL import Image
    errs = validate(story)
    if errs: raise SystemExit('Story problems:\n  - ' + '\n  - '.join(errs))
    scenes = story['scenes']; starts, t = [], 0.0
    for s in scenes: starts.append(t); t += s['duration']
    talks = prepare_voices(story, None, synth=False)
    if times is None: times = [st + s['duration'] * .5 for st, s in zip(starts, scenes)]
    th = int(tw * H / W); rows = (len(times) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * tw, rows * th)); sf = skia.Surface(W, H); c = sf.getCanvas()
    for n, tt in enumerate(times):
        i = max(k for k, st in enumerate(starts) if st <= tt + 1e-9)
        tk = [{k: v for k, v in x.items() if k != 'samples'} for x in talks[i]]
        render_frame(c, scenes[i], tt - starts[i], tt, story, tk)
        im = Image.fromarray(sf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)[:, :, :3]).resize((tw, th), Image.LANCZOS)
        sheet.paste(im, ((n % cols) * tw, (n // cols) * th))
    sheet.save(out); return out

# ################################################################################################
# RANDOM EPISODE GENERATOR   (python toonvid.py random --minutes 10 --seed 7 -o ep.json --render)
# ################################################################################################
_CAT_PAL = [{}, {'fur': '#9aa3b2', 'dark': '#5b6475', 'light': '#e8ebf2'}, {'fur': '#3a3a46', 'dark': '#1b1b22', 'light': '#9a9aa8'}, {'fur': '#f2e6d0', 'dark': '#c9a46a', 'light': '#fff8ea'}]
_DOG_PAL = [{}, {'fur': '#ffffff', 'dark': '#8a8f9c', 'light': '#ffffff'}, {'fur': '#e8c48a', 'dark': '#8a5a2a', 'light': '#fff1d8'}, {'fur': '#d8d8d8', 'dark': '#303038', 'light': '#ffffff'}]
_MOUSE_PAL = [{}, {'fur': '#d9b38c', 'light': '#fff1dc'}, {'fur': '#7a7f94', 'light': '#c8ccd8'}]
_WORDS = ['WHAT?!', 'OH NO!', 'UH OH...', 'WAIT!', 'HEY!', 'GOTCHA?', 'OOPS!', 'YIKES!']
_CHATS = [("Is that my cheese?", "No, it is mine!"), ("Did you hear that noise?", "It was only the wind."), ("I am so sleepy today.", "Me too. Let us take a nap."),
          ("Who ate the cake?", "Not me! I was asleep."), ("Race you to the end of the street!", "You are on!"), ("I found a big bone!", "Share it with me!"),
          ("Stop chasing me!", "Then stop running!"), ("What a beautiful day.", "It sure is.")]

def _rbg(r, kind=None): return {'kind': kind or r.choice(['porch', 'porch', 'park', 'park', 'wall', 'room', 'kitchen', 'beach', 'night']), 'seed': r.randint(1, 60), 'tone': r.choice([0, 0, 1])}
def _ra(id_, t, r, **kw):
    d = {'id': id_, 'type': t, 'palette': r.choice({'cat': _CAT_PAL, 'dog': _DOG_PAL, 'mouse': _MOUSE_PAL}[t])}; d.update(kw); return d
def _outdoor(r): return _rbg(r, r.choice(['porch', 'park', 'beach', 'night']))

def _g_chase(r):
    chaser, prey = r.choice([('cat', 'mouse'), ('dog', 'cat'), ('dog', 'mouse')]); b = _outdoor(r); b['off'] = [0, r.choice([2200, 2800])]
    pa = _ra('prey', prey, r, x=820, y=650 if prey == 'mouse' else 640, states=[{'t': 0, 'pose': 'hold' if prey == 'mouse' else 'stand', 'expr': 'grin' if prey == 'mouse' else 'scared', 'behavior': 'run' if prey == 'mouse' else 'gallop'}])
    if prey == 'mouse': pa['set'] = {'hold': .85}
    return {'duration': 4, 'bg': b, 'camera': {'zoom': 1.3, 'x': 640, 'y': 470, 'roll': {'add': [{'sin': 1, 'freq': .3}]}}, 'music': 'chase', 'actors': [pa, _ra('chaser', chaser, r, x=[330, 480], y=650 if chaser == 'dog' else 640, states=[{'t': 0, 'expr': 'shout', 'behavior': 'gallop'}])],
            'fx': [{'type': 'speedlines', 'n': 9, 'alpha': 90}, {'type': 'dust', 'follow': 'chaser', 'dy': 20}], 'sfx': [{'t': 0, 'name': 'footsteps', 'dur': 4}]}
def _g_sneak(r):
    sl, th = r.choice([('dog', 'cat'), ('cat', 'mouse'), ('dog', 'mouse')]); thing = 'bone' if sl == 'dog' and th == 'cat' else 'cheese'
    return {'duration': 4.2, 'bg': _outdoor(r), 'camera': {'zoom': [1.25, 1.35], 'x': 600, 'y': 470}, 'music': 'sneaky', 'props': [{'type': thing, 'x': 760, 'y': 650, 'scale': 1.0 if thing == 'bone' else .8, 'rot': -4}],
            'actors': [_ra('sleeper', sl, r, x=520 if sl == 'dog' else 480, y=660, states=[{'t': 0, 'pose': 'prone', 'expr': 'sleepy', 'behavior': 'snore'}, {'t': 3.6, 'expr': 'shock', 'blend': .2}]),
                       _ra('thief', th, r, x=[-100, 520], y=630 if th != 'mouse' else 650, states=[{'t': 0, 'pose': 'sneak' if th != 'mouse' else 'stand', 'expr': 'sneaky', 'behavior': 'sneak'}, {'t': 3.2, 'expr': 'grin', 'behavior': 'breathe'}])],
            'fx': [{'type': 'zzz', 'follow': 'sleeper', 'dx': 60, 'dy': -130, 'to': 3.6}, {'type': 'excl', 'follow': 'sleeper', 'dx': 80, 'dy': -230, 'from': 3.6}], 'sfx': [{'t': 3.6, 'name': 'gasp'}, {'t': 3.65, 'name': 'squeak'}]}
def _g_slip(r):
    who = r.choice(['cat', 'dog'])
    return {'duration': 3, 'bg': _outdoor(r), 'camera': {'zoom': 1.3, 'x': 640, 'y': 470}, 'music': 'chase', 'props': [{'type': 'peel', 'x': 700, 'y': 672, 'scale': 1.2, 'to': 1.1}],
            'actors': [_ra('runner', who, r, x=[-100, 590], y={'base': 650, 'add': [{'arc': -190, 't0': 1.0, 't1': 2.0}]}, states=[{'t': 0, 'expr': 'shout', 'behavior': 'gallop'}, {'t': 1.0, 'pose': 'air', 'expr': 'shock', 'behavior': 'none'}])],
            'fx': [{'type': 'caption', 'text': 'WHOA!', 'from': 1.0, 'to': 2.8, 'dur': 1.6, 'y': 90, 'size': 90}, {'type': 'stars', 'follow': 'runner', 'dy': -140, 'from': 2.0}], 'sfx': [{'t': 0, 'name': 'footsteps', 'dur': 1.0}, {'t': 1.0, 'name': 'slide_up'}, {'t': 2.0, 'name': 'thud'}]}
def _g_react(r):
    a, b = r.sample(['cat', 'dog', 'mouse'], 2); w = r.choice(_WORDS)
    return {'duration': 3, 'bg': _rbg(r), 'camera': {'zoom': [1.25, 1.35], 'x': 640, 'y': 470}, 'music': 'tension', 'intro': 'flash',
            'actors': [_ra('a', a, r, x=340, y=650, states=[{'t': 0, 'pose': 'stand', 'expr': 'neutral'}, {'t': .6, 'pose': 'shock' if a != 'mouse' else 'scared', 'expr': 'shock'}]),
                       _ra('b', b, r, x=940, y=650, flip=-1, states=[{'t': 0, 'pose': 'stand', 'expr': 'neutral'}, {'t': .8, 'pose': 'shock' if b != 'mouse' else 'scared', 'expr': 'shock'}])],
            'fx': [{'type': 'excl', 'follow': 'a', 'dy': -230, 'from': .6}, {'type': 'excl', 'follow': 'b', 'dy': -230, 'from': .8}, {'type': 'caption', 'text': w, 'from': .8, 'to': 2.9, 'dur': 2, 'y': 90, 'size': 80}], 'sfx': [{'t': .6, 'name': 'gasp'}]}
def _g_celebrate(r):
    a, b = r.sample(['cat', 'dog', 'mouse'], 2)
    return {'duration': 3.2, 'bg': _rbg(r), 'camera': {'zoom': 1.3, 'x': 640, 'y': 470}, 'music': r.choice(['happy', 'party']),
            'actors': [_ra('a', a, r, x=420, y=650, states=[{'t': 0, 'pose': 'cheer', 'expr': 'happy', 'behavior': 'bounce', 'bparams': {'amp': 40, 'speed': 5}}]),
                       _ra('b', b, r, x=860, y=650, flip=-1, states=[{'t': 0, 'pose': 'cheer', 'expr': 'happy', 'behavior': 'bounce', 'bparams': {'amp': 40, 'speed': 5.5}}])],
            'fx': [{'type': 'hearts', 'follow': 'a', 'dy': -220}, {'type': 'sparkle', 'follow': 'b', 'dy': -240}], 'sfx': [{'t': 0, 'name': 'fanfare'}]}
def _g_nap(r):
    a, b = r.sample(['cat', 'dog'], 2)
    return {'duration': 3.2, 'bg': _outdoor(r), 'camera': {'zoom': [1.3, 1.35], 'x': 620, 'y': 470}, 'music': 'lounge',
            'actors': [_ra('a', a, r, x=330, y=640, states=[{'t': 0, 'pose': 'prone', 'expr': 'sleepy', 'behavior': 'snore'}]), _ra('b', b, r, x=680, y=670, states=[{'t': 0, 'pose': 'prone', 'expr': 'sleepy', 'behavior': 'snore'}])],
            'fx': [{'type': 'zzz', 'follow': 'a', 'dx': 100, 'dy': -90}, {'type': 'zzz', 'follow': 'b', 'dx': 100, 'dy': -90}]}
def _g_dizzy(r):
    a = r.choice(['cat', 'dog'])
    return {'duration': 3, 'bg': _rbg(r), 'camera': {'zoom': 1.3, 'x': 640, 'y': 470, 'roll': {'add': [{'shake': 3, 't0': 0, 'dur': .5}]}}, 'music': 'dizzy', 'intro': 'flash',
            'actors': [_ra('a', a, r, x=640, y=650, states=[{'t': 0, 'pose': 'sit', 'expr': 'dizzy', 'behavior': 'dizzy'}])],
            'fx': [{'type': 'stars', 'follow': 'a', 'dy': -230, 'rx': 100}, {'type': 'puff', 'x': 640, 'y': 640, 'dur': .6}], 'sfx': [{'t': 0, 'name': 'crash'}, {'t': .3, 'name': 'sparkle'}]}
def _g_chat(r):
    a, b = r.sample(['cat', 'dog', 'mouse'], 2); l1, l2 = r.choice(_CHATS)
    return {'duration': 5.2, 'bg': _rbg(r), 'camera': {'zoom': [1.25, 1.32], 'x': 640, 'y': 470}, 'music': 'lounge',
            'actors': [_ra('a', a, r, x=340, y=650, states=[{'t': 0, 'pose': 'sit' if a != 'mouse' else 'stand', 'expr': 'neutral'}]),
                       _ra('b', b, r, x=940, y=650, flip=-1, states=[{'t': 0, 'pose': 'sit' if b != 'mouse' else 'stand', 'expr': 'neutral'}, {'t': 2.6, 'expr': 'smug'}])],
            'say': [{'t': .5, 'actor': 'a', 'text': l1}, {'t': 2.7, 'actor': 'b', 'text': l2}]}
_GAGS = [_g_chase, _g_chase, _g_sneak, _g_slip, _g_react, _g_celebrate, _g_nap, _g_dizzy, _g_chat, _g_chat]

def random_episode(minutes=1.0, seed=1, title=None):
    r = random.Random(seed); total = minutes * 60; scenes = []; t = 2.5; title = title or f'Episode {seed}'
    scenes.append({'duration': 2.5, 'bg': _rbg(r, 'porch'), 'camera': {'zoom': 1.2, 'x': 640, 'y': 470}, 'music': 'happy', 'intro': 'fade', 'fx': [{'type': 'caption', 'text': title.upper(), 'y': 330, 'size': 84, 'dur': 2.3, 'to': 2.5}]})
    last = None
    while t < total - 6:
        g = r.choice([x for x in _GAGS if x is not last]); sc = g(r); last = g; scenes.append(sc); t += sc['duration']
    scenes.append({'duration': 3, 'bg': _rbg(r, 'porch'), 'camera': {'zoom': 1.2, 'x': 640, 'y': 470}, 'music': 'smug', 'outro': 'fade',
                   'actors': [_ra('a', 'cat', r, x=520, y=650, states=[{'t': 0, 'pose': 'sit', 'expr': 'happy'}]), _ra('b', 'dog', r, x=860, y=650, flip=-1, states=[{'t': 0, 'pose': 'sit', 'expr': 'happy'}])],
                   'fx': [{'type': 'caption', 'text': 'THE END', 'y': 120, 'size': 96, 'dur': 2.8, 'to': 3}]})
    return {'title': title, 'fps': 30, 'scenes': scenes}

# ################################################################################################
# EMBEDDED DOCS, EXAMPLES, TEMPLATES
# ################################################################################################
DOCS = r'''
TOONVID STORY FORMAT  (python toonvid.py list   shows every name you can use)

{ "title": "...", "fps": 30, "size": [1280,720], "crf": 20,
  "characters": { "blackcat": {"base":"cat", "palette": {"fur":"#2b2b33","dark":"#14141a","light":"#9a9aa8"}} },
  "audio": { "mix_file": "my_music.wav", "mix_gain": 1.0 },
  "scenes": [ ... ] }

  size  : output size only (engine draws 1280x720 and ffmpeg scales, e.g. [1920,1080])
  crf   : 18 = high quality, 20 default, 24-26 = small files

SCENE
  duration  seconds (required)
  bg        {kind, seed, tone:0|1, hy:520, off:<value>}
              kind: porch, wall, room, park, night, beach, kitchen, image (+ plugin kinds)
              image: {"kind":"image","file":"my_background.png"}  use any picture (e.g. made with an AI image tool)
              off = horizontal scroll in pixels (animate it for chase shots)
  camera    {zoom, x, y, roll}  each a <value>. zoom >= 1; x/y are clamped so you never see past the background
  actors    [ ... ]   props [ ... ]   fx [ ... ]
  say       [{"t":1.0, "actor":"cat", "text":"Hello!", "voice":"en-us", "pitch":72, "speed":190, "subtitle":true}]
              spoken lines: offline text-to-speech (espeak-ng) + lip-sync + subtitles. No TTS installed -> silent lip-sync + subtitles.
  sfx       [{"t":1.2, "name":"snap", "gain":0.5, "dur":..., "pitch":1.0}]
  music     "chase"  or  {style, bpm, gain, t, dur}
  intro / outro   "fade" | "flash" | {type, dur}
  flashes   [{"t":0, "dur":0.12, "color":"#ffffff", "alpha":1}]

VALUES (anything numeric can be animated)
  5                                   constant
  [a, b]                              smooth move from a to b over the scene
  [[0,100],[1.5,300,"out"],[3,100]]   keyframes [time, value, ease]  ease: linear smooth out in back
  {"from":0,"to":1,"t0":1,"t1":2,"ease":"smooth"}
  {"base": <value>, "add":[ {"sin":20,"freq":3}, {"arc":-190,"t0":2,"t1":3}, {"shake":8,"t0":1,"dur":0.4} ]}
      sin = wobble, arc = jump (negative = up), shake = decaying camera/actor shake

ACTORS
  {"id":"cat","type":"cat|dog|mouse|<custom>","x":..,"y":..,"scale":1,"flip":1|-1,"rot":0,"z":<draw order, default y>,
   "from":0,"to":3,"shadow":true,"headonly":false,"palette":{...},
   "states":[{"t":0,"pose":"prone","expr":"sneaky","behavior":"snore","bparams":{...},"blend":0.15,"params":{...}}, {"t":2,"expr":"shock"}],
   "set":{"eo":[[0,1],[2,1.5]], "hold":0.85}}
  y = ground line (620-690; lower on screen = closer = drawn in front).  x = middle of the body.
  Each state starts at time t; pose/expression blend over "blend" seconds; behavior carries forward until changed.
  "set" overrides any pose parameter every frame: eo (eye open), lid, lx/ly (look -1..1), bro (brow), mo (mouth), tg (tongue),
  smile, ear, blush, hs (head scale), hr (head rotation); mouse: hold (size of carried cheese), crown (0..1).
  Palette keys  cat/dog: fur dark light paw ear_in iris nose    mouse: fur light pink
  Behaviors: breathe(default) none gallop/run(speed,phase,bounce) sneak laugh shiver dizzy wag bounce(amp,speed) spin snore joy_jump

PROPS   {"type":"cheese","x":..,"y":..,"scale":..,"rot":..,"from":..,"to":..,"z":..,"attach":"actorId","dx":..,"dy":..}
  extras: trap(snapped,lift) chair(crack,tremble) ball(color,r) box(w,h,color) text(text,size,color) cake(candles)
  attach glues a prop to an actor (e.g. a bone in the cat's mouth).

FX  all take from/to (seconds in the scene); position with x,y or follow:"actorId" + dx,dy
  dust speedlines stars excl sweat zzz burst puff pieces sparkle hearts caption(text,size,y,dur)

TIPS
  * python toonvid.py sheet story.json     PNG of stills in seconds - use it before every render
  * Scenes are cached by content: edit one scene, re-run render, only that scene re-renders.
  * Long videos: python toonvid.py random --minutes 10 --seed 7 --render -w 8
'''

_EX01 = r'''{
 "title": "My Story",
 "fps": 30,
 "size": [
  1280,
  720
 ],
 "characters": {
  "blackcat": {
   "base": "cat",
   "palette": {
    "fur": "#2b2b33",
    "dark": "#14141a",
    "light": "#9a9aa8",
    "ear_in": "#c77a9a"
   }
  }
 },
 "scenes": [
  {
   "duration": 4,
   "bg": {
    "kind": "porch",
    "seed": 3
   },
   "camera": {
    "zoom": [
     1.3,
     1.4
    ],
    "x": 600,
    "y": 470
   },
   "music": "sneaky",
   "actors": [
    {
     "id": "cat",
     "type": "cat",
     "x": [
      150,
      330
     ],
     "y": 640,
     "states": [
      {
       "t": 0,
       "pose": "sneak",
       "expr": "sneaky",
       "behavior": "sneak"
      }
     ]
    },
    {
     "id": "mouse",
     "type": "mouse",
     "x": 820,
     "y": 650,
     "flip": -1,
     "states": [
      {
       "t": 0,
       "pose": "stand",
       "expr": "happy"
      },
      {
       "t": 2.4,
       "expr": "shock"
      }
     ]
    }
   ],
   "props": [
    {
     "type": "cheese",
     "x": 940,
     "y": 655,
     "scale": 0.85
    }
   ],
   "fx": [
    {
     "type": "excl",
     "follow": "mouse",
     "dy": -190,
     "from": 2.4,
     "to": 4
    }
   ],
   "sfx": [
    {
     "t": 2.4,
     "name": "gasp"
    },
    {
     "t": 2.45,
     "name": "squeak"
    }
   ],
   "intro": "fade"
  },
  {
   "duration": 3,
   "bg": {
    "kind": "porch",
    "seed": 3,
    "off": [
     0,
     2500
    ]
   },
   "camera": {
    "zoom": 1.3,
    "x": 640,
    "y": 470
   },
   "music": "chase",
   "actors": [
    {
     "id": "mouse",
     "type": "mouse",
     "x": 850,
     "y": 650,
     "states": [
      {
       "t": 0,
       "pose": "hold",
       "expr": "grin",
       "behavior": "run"
      }
     ]
    },
    {
     "id": "cat",
     "type": "cat",
     "x": 430,
     "y": 640,
     "states": [
      {
       "t": 0,
       "expr": "shout",
       "behavior": "gallop"
      }
     ]
    }
   ],
   "fx": [
    {
     "type": "speedlines"
    },
    {
     "type": "dust",
     "follow": "cat",
     "dy": 14
    },
    {
     "type": "caption",
     "text": "THE CHASE!",
     "from": 0.3,
     "to": 2.8,
     "dur": 2.5,
     "y": 80
    }
   ],
   "sfx": [
    {
     "t": 0,
     "name": "footsteps",
     "dur": 3
    }
   ],
   "outro": "fade"
  }
 ]
}'''
_EX02 = r'''{
 "title": "Cheese heist (mini version of the first video, written as a story file)",
 "fps": 30,
 "scenes": [
  {"duration": 3, "music": "sneaky", "intro": "fade",
   "bg": {"kind": "porch", "seed": 3},
   "camera": {"zoom": [1.3, 1.4], "x": [560, 680], "y": 470},
   "props": [{"type": "cheese", "x": 905, "y": 655, "scale": 0.85, "to": 2.62}],
   "actors": [
    {"id": "cat", "type": "cat", "x": [235, 300], "y": 622, "states": [
       {"t": 0, "pose": "prone", "expr": "sneaky", "behavior": "snore"},
       {"t": 1.9, "expr": "shock", "blend": 0.3}]},
    {"id": "dog", "type": "dog", "x": [565, 620], "y": 660, "states": [
       {"t": 0, "pose": "prone", "expr": "grin", "behavior": "snore"},
       {"t": 1.9, "expr": "shock", "blend": 0.3}]},
    {"id": "mouse", "type": "mouse", "from": 2.0, "z": 600,
     "x": [[2.0, 930], [2.6, 950], [3.0, 1300]],
     "y": {"base": [[2.0, 790], [2.25, 706], [2.6, 700], [2.7, 655]], "add": [{"arc": -120, "t0": 2.6, "t1": 2.7}]},
     "states": [{"t": 2.0, "expr": "grin"}, {"t": 2.7, "pose": "hold", "behavior": "run"}]}],
   "fx": [{"type": "burst", "x": 925, "y": 620, "from": 2.68, "dur": 0.2},
          {"type": "excl", "follow": "cat", "dx": 140, "dy": -110, "from": 2.6},
          {"type": "excl", "follow": "dog", "dx": 150, "dy": -120, "from": 2.6}],
   "sfx": [{"t": 2.0, "name": "slide_up", "gain": 0.2}, {"t": 2.6, "name": "pop"}, {"t": 2.72, "name": "whoosh"}]},

  {"duration": 3, "music": "chase",
   "bg": {"kind": "porch", "seed": 3, "off": [0, 2400]},
   "camera": {"zoom": 1.3, "x": 640, "y": 470, "roll": {"add": [{"sin": 1.0, "freq": 0.3}]}},
   "actors": [
    {"id": "dog", "type": "dog", "x": [200, 260], "y": 668, "states": [{"t": 0, "expr": "shout", "behavior": "gallop", "bparams": {"phase": 3.2}}]},
    {"id": "cat", "type": "cat", "x": [430, 500], "y": 640, "states": [{"t": 0, "expr": "shout", "behavior": "gallop"}]},
    {"id": "mouse", "type": "mouse", "x": 820, "y": 650, "states": [{"t": 0, "pose": "hold", "expr": "grin", "behavior": "run"}],
     "set": {"hold": 0.85}}],
   "fx": [{"type": "speedlines", "n": 9, "alpha": 90}, {"type": "dust", "follow": "cat", "dy": 20}, {"type": "dust", "follow": "dog", "dy": 14}],
   "sfx": [{"t": 0, "name": "footsteps", "dur": 3}]},

  {"duration": 3, "music": "chase",
   "bg": {"kind": "wall", "seed": 5, "off": 2500},
   "camera": {"zoom": 1.25, "x": 740, "y": 500, "roll": {"add": [{"shake": 3, "t0": 2.86, "dur": 0.14}]}},
   "props": [{"type": "hole", "x": 1130, "y": 538, "scale": 1.25}, {"type": "trap", "x": 760, "y": 690, "scale": 1.25}],
   "actors": [
    {"id": "cat", "type": "cat", "x": [500, 780], "y": {"base": [640, 612], "add": [{"arc": -190, "t0": 0, "t1": 3}]},
     "states": [{"t": 0, "pose": "leap", "expr": "shock", "behavior": "none"}], "rot": [0, 6]}],
   "fx": [{"type": "burst", "x": 770, "y": 600, "from": 2.8, "dur": 0.2, "color": "#ffffff"}],
   "sfx": [{"t": 0.1, "name": "whoosh"}], "outro": "flash"},

  {"duration": 3, "music": "dizzy",
   "bg": {"kind": "wall", "seed": 5, "off": 2500},
   "camera": {"zoom": [1.2, 1.3], "x": 760, "y": 500},
   "props": [{"type": "hole", "x": 1130, "y": 538, "scale": 1.25}, {"type": "trap", "x": 760, "y": 690, "scale": 1.25, "snapped": true}],
   "actors": [
    {"id": "cat", "type": "cat", "x": 830, "y": 640, "states": [{"t": 0, "pose": "sit", "expr": "dizzy", "behavior": "dizzy"}]},
    {"id": "mouse", "type": "mouse", "x": 1120, "y": 640, "flip": -1, "states": [{"t": 0, "expr": "laugh", "behavior": "laugh"}]}],
   "fx": [{"type": "stars", "follow": "cat", "dy": -240, "rx": 100},
          {"type": "caption", "text": "SNAP!", "y": 90, "size": 90, "from": 0.1, "dur": 1.5, "to": 1.6}],
   "sfx": [{"t": 0, "name": "snap"}, {"t": 0.3, "name": "sparkle"}, {"t": 1.0, "name": "giggle"}], "outro": "fade"}
 ]
}'''
_EX03 = r'''{
 "title": "Birthday party (room background, cake, party music, custom dog)",
 "characters": {"patch": {"base": "white_dog", "palette": {"iris": "#3a6ea5"}}},
 "scenes": [
  {"duration": 4, "music": "party", "intro": "fade",
   "bg": {"kind": "room", "seed": 1}, "camera": {"zoom": [1.25, 1.35], "x": 640, "y": 470},
   "props": [{"type": "cake", "x": 640, "y": 640, "scale": 1.3, "candles": 3}],
   "actors": [
    {"id": "dog", "type": "patch", "x": 330, "y": 650, "states": [{"t": 0, "pose": "beg", "expr": "love", "behavior": "wag"}]},
    {"id": "cat", "type": "cat", "x": 960, "y": 650, "flip": -1, "states": [{"t": 0, "pose": "sit", "expr": "happy"}, {"t": 2.5, "pose": "cheer", "expr": "grin", "behavior": "joy_jump"}]}],
   "fx": [{"type": "hearts", "follow": "dog", "dy": -230}, {"type": "caption", "text": "HAPPY BIRTHDAY!", "y": 80, "size": 76, "dur": 3.4, "from": 0.4, "to": 4}],
   "sfx": [{"t": 0.3, "name": "party_horn"}, {"t": 2.5, "name": "applause", "dur": 1.5}]},
  {"duration": 3, "music": "happy", "outro": "fade",
   "bg": {"kind": "room", "seed": 2}, "camera": {"zoom": 1.3, "x": 640, "y": 470},
   "props": [{"type": "cake", "x": 640, "y": 640, "scale": 1.3, "candles": 2}],
   "actors": [
    {"id": "mouse", "type": "mouse", "x": 640, "y": [200, 640], "z": 700, "states": [{"t": 0, "pose": "cheer", "expr": "grin", "behavior": "joy_jump", "bparams": {"height": 40}}], "palette": {"fur": "#d9b38c", "light": "#fff1dc"}},
    {"id": "cat", "type": "cat", "x": 960, "y": 650, "flip": -1, "states": [{"t": 0, "pose": "cheer", "expr": "shock", "behavior": "joy_jump"}]}],
   "fx": [{"type": "sparkle", "x": 640, "y": 330}], "sfx": [{"t": 0, "name": "sparkle"}, {"t": 1.2, "name": "fanfare"}]}
 ]
}'''
_EX04 = r'''{
 "title": "Night talk (voices + lip-sync + new backgrounds)",
 "fps": 30,
 "scenes": [
  {"duration": 6.5, "bg": {"kind": "night", "seed": 2}, "music": "sneaky", "intro": "fade",
   "camera": {"zoom": [1.25, 1.35], "x": 640, "y": 470},
   "actors": [
    {"id": "cat", "type": "cat", "x": 330, "y": 650, "states": [{"t": 0, "pose": "sit", "expr": "worried"}]},
    {"id": "dog", "type": "dog", "x": 950, "y": 655, "flip": -1, "states": [{"t": 0, "pose": "sit", "expr": "neutral"}, {"t": 3.4, "expr": "smug"}]}],
   "say": [{"t": 0.6, "actor": "cat", "text": "Did you hear that noise?"},
           {"t": 3.4, "actor": "dog", "text": "It was probably just the mouse."}],
   "fx": [{"type": "sweat", "follow": "cat", "dx": 40, "dy": -230, "to": 3.3}]},
  {"duration": 5, "bg": {"kind": "park", "seed": 4}, "music": "happy", "outro": "fade",
   "camera": {"zoom": 1.3, "x": 640, "y": 470},
   "props": [{"type": "cheese", "x": 930, "y": 655, "scale": 0.85}],
   "actors": [
    {"id": "mouse", "type": "mouse", "x": 600, "y": 650, "states": [{"t": 0, "pose": "cheer", "expr": "grin", "behavior": "bounce", "bparams": {"amp": 30, "speed": 5}}]}],
   "say": [{"t": 0.4, "actor": "mouse", "text": "I heard that! And this cheese is mine!"}]}
 ]
}'''
EXAMPLES = {'01_quickstart': _EX01, '02_cheese_heist_mini': _EX02, '03_birthday': _EX03, '04_voices_and_backgrounds': _EX04}
TEMPLATE = _EX01

PLUGIN_TEMPLATE = r'''"""Save as plugins/my_plugin.py (next to toonvid.py) - it loads automatically.  Everything in toonvid.py is available by name."""
import math, skia

@R.prop('balloon')                                   # {"type":"balloon","x":..,"y":..,"color":"#ff5a5a"}
def balloon(c, v, u, t):
    x, y = v['x'], v['y'] - 8 * math.sin(t * 2)
    line(c, (x, y), (x + 6, y + 120), 3, rgb('#444444'))
    ell(c, x, y, 34, 42, rgb(v.get('color', '#ff5a5a')), ow=4)
    ell(c, x - 10, y - 14, 8, 12, rgb('#ffffff', 170), -20, out=None)

@R.behavior('float')                                 # "behavior": "float"
def float_(p, u, t, is_mouse, bp): return -30 - 12 * math.sin(u * 2), 0

R.pose('quad', 'proud', by=-70, hx=100, hy=-130, f1=(60, -6), f2=(88, -6))      # "pose": "proud"
R.expr('silly', mo=.7, tg=1, eo=1.3, lid=0)                                       # "expr": "silly"
R.character('ginger', 'cat', {'fur': '#e8742a'})                                  # "type": "ginger"

@R.sfx('blip', gain=.3)                              # {"name": "blip"}
def blip(dur=None, pitch=1.0): return pluck(880 * pitch, .15, sqr, 20)
'''

GITHUB_WORKFLOW = r'''name: Render cartoons
# Renders every story in stories/*.json on GitHub's servers and attaches the MP4s to the run (Actions tab -> the run -> Artifacts).
on:
  push:
    paths: ['stories/**', 'toonvid.py']
  workflow_dispatch: {}
jobs:
  render:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - name: Install tools
        run: |
          sudo apt-get update
          sudo apt-get install -y ffmpeg espeak-ng fonts-dejavu-core
          pip install skia-python numpy pillow
      - name: Render stories
        run: |
          mkdir -p out
          for f in stories/*.json; do
            python toonvid.py render "$f" -o "out/$(basename "${f%.json}").mp4" -w "$(nproc)"
          done
      - uses: actions/upload-artifact@v4
        with:
          name: cartoons
          path: out/*.mp4
'''

# ################################################################################################
# CLI
# ################################################################################################
def _plugin_dirs(args, story_path=None):
    ds = list(args.plugins or [])
    cands = ['plugins', os.path.join(os.path.dirname(os.path.abspath(story_path)), 'plugins') if story_path else None, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plugins')]
    for d in cands:
        if d and os.path.isdir(d) and os.path.abspath(d) not in [os.path.abspath(x) for x in ds]: ds.append(d)
    for d in os.environ.get('TOONVID_PLUGINS', '').split(os.pathsep):
        if d and os.path.isdir(d): ds.append(d)
    return [os.path.abspath(d) for d in ds]

def _write_new(path, text):
    if os.path.exists(path): sys.exit(f'{path} already exists - not overwriting')
    d = os.path.dirname(path)
    if d: os.makedirs(d, exist_ok=True)
    open(path, 'w').write(text); print('wrote', path)

def doctor():
    ok = lambda b: 'OK     ' if b else 'MISSING'
    print(f'python        {sys.version.split()[0]}'); print(f'skia-python   {ok(True)}  {getattr(skia, "__version__", "")}'); print(f'numpy         {ok(True)}  {np.__version__}')
    try: import PIL; print(f'Pillow        {ok(True)}  {PIL.__version__}  (needed for the "sheet" preview command)')
    except Exception: print(f'Pillow        {ok(False)}  pip install pillow   (only needed for the "sheet" preview command)')
    ff = shutil.which('ffmpeg'); print(f'ffmpeg        {ok(bool(ff))}  {ff or "REQUIRED: Windows: winget install ffmpeg | macOS: brew install ffmpeg | Ubuntu: sudo apt install ffmpeg"}')
    be = tts_backend(); print(f'voices (TTS)  {ok(bool(be))}  {be or "optional: Windows: winget install eSpeak-NG | macOS: brew install espeak-ng | Ubuntu: sudo apt install espeak-ng"}')
    print(f'CPU cores     {os.cpu_count()}  -> use  -w {os.cpu_count()}  for faster renders')

def main(argv=None):
    ap = argparse.ArgumentParser(prog='toonvid.py', description='toonvid - code-based cartoon video engine in one file. Start with:  python toonvid.py doctor',
                                 epilog='docs: python toonvid.py docs   |   ideas: python toonvid.py examples')
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('render', help='render a story JSON to MP4'); r.add_argument('story'); r.add_argument('-o', '--out')
    r.add_argument('-w', '--workers', type=int, default=1, help='parallel scenes (use your CPU core count)'); r.add_argument('--crf', type=int, default=20)
    r.add_argument('--workdir'); r.add_argument('--plugins', action='append'); r.add_argument('--clean', action='store_true', help='delete cached scene segments first'); r.add_argument('--no-voice', action='store_true', help='skip text-to-speech')
    s = sub.add_parser('sheet', help='contact-sheet PNG of stills (fast preview, no video)'); s.add_argument('story'); s.add_argument('-o', '--out', default='sheet.png')
    s.add_argument('--every', type=float); s.add_argument('--cols', type=int, default=4); s.add_argument('--plugins', action='append')
    v = sub.add_parser('validate', help='check a story file'); v.add_argument('story'); v.add_argument('--plugins', action='append')
    l = sub.add_parser('list', help='list every pose, expression, behavior, prop, fx, sfx, music, background'); l.add_argument('--plugins', action='append')
    n = sub.add_parser('new', help='write a starter story file'); n.add_argument('name', nargs='?', default='my_story.json')
    sub.add_parser('docs', help='print the story format reference'); sub.add_parser('examples', help='list built-in example stories')
    e = sub.add_parser('example', help='write a built-in example story to a file'); e.add_argument('name'); e.add_argument('-o', '--out')
    g = sub.add_parser('random', help='generate a random episode of any length'); g.add_argument('--minutes', type=float, default=1.0); g.add_argument('--seed', type=int, default=1)
    g.add_argument('--title'); g.add_argument('-o', '--out'); g.add_argument('--render', action='store_true', help='also render it'); g.add_argument('-w', '--workers', type=int, default=1); g.add_argument('--plugins', action='append')
    sub.add_parser('doctor', help='check that everything needed is installed')
    gh = sub.add_parser('github-setup', help='write a GitHub Actions workflow so GitHub renders your videos in the cloud'); gh.add_argument('dir', nargs='?', default='.')
    sub.add_parser('plugin-template', help='write plugins/my_plugin.py (add props, poses, sounds, characters)')
    a = ap.parse_args(argv)
    global _STORY_DIR

    if a.cmd == 'doctor': return doctor()
    if a.cmd == 'docs': print(DOCS); return
    if a.cmd == 'examples':
        for k in EXAMPLES: print(k)
        print('\nwrite one with:  python toonvid.py example 04 -o night_talk.json'); return
    if a.cmd == 'example':
        key = next((k for k in EXAMPLES if k.startswith(a.name) or a.name in k), None)
        if not key: sys.exit('unknown example. choices: ' + ', '.join(EXAMPLES))
        _write_new(a.out or key + '.json', EXAMPLES[key]); return
    if a.cmd == 'new': _write_new(a.name, TEMPLATE); print('next: python toonvid.py sheet', a.name, '   then   python toonvid.py render', a.name); return
    if a.cmd == 'plugin-template': _write_new(os.path.join('plugins', 'my_plugin.py'), PLUGIN_TEMPLATE); return
    if a.cmd == 'github-setup':
        d = a.dir; _write_new(os.path.join(d, '.github', 'workflows', 'render.yml'), GITHUB_WORKFLOW)
        if not os.path.exists(os.path.join(d, 'stories', 'hello.json')): _write_new(os.path.join(d, 'stories', 'hello.json'), EXAMPLES['04_voices_and_backgrounds'])
        if not os.path.exists(os.path.join(d, '.gitignore')): _write_new(os.path.join(d, '.gitignore'), '*_build/\nout/\n__pycache__/\n')
        print('\nNext: put toonvid.py in this folder, then  git init && git add . && git commit -m "cartoons" && git push  to a GitHub repository.'
              '\nOpen the repo\'s Actions tab, run "Render cartoons" (or just push), and download the MP4s from the run\'s Artifacts.'
              '\nPut any new story files in stories/. (GitHub\'s free minutes and runner size depend on your plan.)'); return
    if a.cmd == 'random':
        st = random_episode(a.minutes, a.seed, a.title); out = a.out or f'episode_{a.seed}.json'; json.dump(st, open(out, 'w'), indent=1)
        print(f"wrote {out}: {len(st['scenes'])} scenes, {sum(x['duration'] for x in st['scenes']):.0f}s")
        if a.render:
            load_plugins(_plugin_dirs(a)); render_story(st, os.path.splitext(out)[0] + '.mp4', os.path.splitext(out)[0] + '_build', a.workers, 20, _plugin_dirs(a), story_dir=os.path.dirname(os.path.abspath(out)))
        return
    sp = getattr(a, 'story', None); pd = _plugin_dirs(a, sp); load_plugins(pd)
    if a.cmd == 'list':
        print('characters : cat, dog, mouse (+ custom via "characters" in a story, or plugins):', ', '.join(R.CHARS) or '-')
        print('quad poses :', ', '.join(R.POSES['quad'])); print('mouse poses:', ', '.join(R.POSES['mouse'])); print('expressions:', ', '.join(R.EXPRS))
        print('behaviors  :', ', '.join(R.BEHAVIORS)); print('props      :', ', '.join(R.PROPS)); print('fx         :', ', '.join(R.FX))
        print('sfx        :', ', '.join(R.SFX)); print('music      :', ', '.join(R.MUSIC)); print('backgrounds:', ', '.join(R.BGS), '+ image'); print('voices     :', tts_backend() or 'none installed (install espeak-ng)'); return
    story = json.load(open(sp)); _STORY_DIR = os.path.dirname(os.path.abspath(sp))
    if a.cmd == 'validate':
        errs = validate(story); print('OK - no problems found' if not errs else 'Problems:\n  - ' + '\n  - '.join(errs)); sys.exit(1 if errs else 0)
    if a.cmd == 'sheet':
        times = None
        if a.every: tot = sum(x['duration'] for x in story['scenes']); times = [i * a.every for i in range(int(tot / a.every))]
        print('wrote', contact_sheet(story, a.out, times, a.cols, story_dir=_STORY_DIR)); return
    if a.cmd == 'render':
        out = a.out or os.path.splitext(sp)[0] + '.mp4'; wd = a.workdir or os.path.splitext(sp)[0] + '_build'
        if a.clean: shutil.rmtree(wd, ignore_errors=True)
        render_story(story, out, wd, a.workers, a.crf, pd, story_dir=_STORY_DIR, voice=not a.no_voice)

if __name__ == '__main__':
    main()
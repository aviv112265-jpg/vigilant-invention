#!/usr/bin/env python3
"""Animated background for "Falling For You": a man falling through the sky, in a loop.

He drops through clouds at night; the choruses speed the fall up and fill the air with hearts;
in the bridge time almost stops and she drifts down to him; in the last chorus they fall
together, hand in hand, into a sunrise. Everything is drawn here (no footage).

    python3 Tools/MusicVideo/falling_video.py SONG.wav OUT.mp4 [--story story.json]
    python3 Tools/MusicVideo/falling_video.py SONG.wav --still 75 frame.png      # one frame

story.json: {"choruses": [[from, to], ...], "bridge": [from, to], "final": from} in seconds.
The lyrics go on top afterwards (make_trailer.py's lyric pass).
"""
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_video as mv  # audio analysis

W, H, FPS = 1920, 1080, 30
CX, CY = W // 2, H // 2

# sky colours (top, middle, bottom) for the moods of the song
SKY = {
    "night": ((8, 10, 38), (38, 26, 92), (118, 52, 122)),
    "rush": ((30, 14, 72), (150, 44, 124), (255, 128, 112)),
    "deep": ((6, 9, 34), (28, 30, 98), (92, 62, 142)),
    "still": ((18, 28, 80), (70, 92, 164), (196, 156, 196)),
    "dawn": ((62, 84, 176), (250, 146, 122), (255, 218, 152)),
}


def smooth(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a))) if b > a else float(x >= b)
    return t * t * (3 - 2 * t)


def lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(len(a)))


# ------------------------------------------------------------------ story
class Story:
    def __init__(self, f, story):
        n = f["n"]
        t = np.arange(n) / FPS
        self.n, self.dur = n, n / FPS
        ch = story.get("choruses", [])
        b0, b1 = story.get("bridge", [self.dur * 0.62, self.dur * 0.75])
        fin = story.get("final", self.dur * 0.76)
        self.bridge, self.final = (b0, b1), fin
        self.space = story.get("space", [self.dur * 0.12, self.dur * 0.22])  # leaving space: from, to
        rush = np.zeros(n)
        for a, b in ch:
            rush = np.maximum(rush, [smooth(a - 1.0, a + 0.4, x) * (1 - smooth(b - 0.3, b + 1.5, x)) for x in t])
        self.rush = rush
        self.still = np.array([smooth(b0 - 1.5, b0 + 1.5, x) * (1 - smooth(fin - 2.0, fin + 0.3, x)) for x in t])
        self.dawn = np.array([smooth(fin - 2.5, fin + 4.0, x) for x in t])
        self.together = np.array([smooth(b0 + (b1 - b0) * 0.35, b1 - 0.5, x) for x in t])  # she arrives
        self.hold = np.array([smooth(b1 - 2.5, b1 + 0.5, x) for x in t])  # hands meet
        kick = f["kick"]
        speed = (0.55 + 1.7 * rush + 0.9 * self.dawn + 0.35 * kick * (rush + self.dawn)) * (1 - 0.9 * self.still)
        self.fall = np.cumsum(speed) / FPS  # how far he has fallen
        self.kick = kick
        self.t = t

    def sky(self, i):
        r, s, d = self.rush[i], self.still[i], self.dawn[i]
        late = smooth(self.dur * 0.38, self.dur * 0.5, self.t[i])
        base = [lerp(a, b, late) for a, b in zip(SKY["night"], SKY["deep"])]
        for key, k in (("rush", r), ("still", s), ("dawn", d)):
            base = [lerp(a, b, k) for a, b in zip(base, SKY[key])]
        return base


# ------------------------------------------------------------------ assets
class Assets:
    def __init__(self):
        rng = np.random.default_rng(11)
        self.cloud = []
        for k in range(7):  # soft cloud shapes
            w, h = 900, 380
            m = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(m)
            for _ in range(22):
                cx, cy = rng.uniform(170, w - 170), rng.uniform(150, h - 120)
                rx = rng.uniform(70, 170)
                ry = rx * rng.uniform(0.45, 0.75)
                d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=255)
            self.cloud.append(m.filter(ImageFilter.GaussianBlur(17)))
        # layers: (count, scale, opacity, speed px per unit of fall, in front of the figures?)
        self.layers = []
        for count, scale, op, speed, front in ((12, 0.5, 0.26, 110, 0), (8, 0.95, 0.42, 290, 0), (5, 1.7, 0.38, 720, 1)):
            items = []
            for _ in range(count):
                sp = self.cloud[int(rng.integers(0, 7))]
                sp = sp.resize((int(sp.width * scale), int(sp.height * scale)), Image.BILINEAR)
                if rng.random() < 0.5:
                    sp = sp.transpose(Image.FLIP_LEFT_RIGHT)
                sp = sp.point([int(v * op) for v in range(256)])
                x0 = rng.uniform(-0.15, 1.0)
                if front:  # the nearest clouds pass at the sides, not over the two of them
                    x0 = rng.choice([rng.uniform(-0.35, -0.05), rng.uniform(0.82, 1.1)])
                items.append((sp, x0, rng.uniform(0, 1), rng.uniform(0.3, 1.0)))
            self.layers.append((items, speed, front))
        self.stars = rng.random((230, 4))
        self.wind = rng.random((46, 4))
        self.hearts = rng.random((34, 5))
        hm = Image.new("L", (160, 160), 0)  # a heart
        d = ImageDraw.Draw(hm)
        d.ellipse([18, 22, 86, 90], fill=255)
        d.ellipse([74, 22, 142, 90], fill=255)
        d.polygon([(23, 72), (137, 72), (80, 146)], fill=255)
        self.heart = [hm.resize((s, s), Image.LANCZOS) for s in (26, 38, 54, 76)]
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.hypot((xx - CX) / (W * 0.66), (yy - CY) / (H * 0.66))
        self.vig = np.clip(1.16 - 0.55 * r ** 2.6, 0.5, 1.0)[..., None].astype(np.float32)


# ------------------------------------------------------------------ the figures
# astronaut designs: suit colour, how bulky the limbs are, helmet size, pack colour
LOOKS = {
    "classic": dict(suit=(238, 240, 248), bulk=1.0, helmet=62, pack=(176, 184, 206)),
    "slim": dict(suit=(232, 234, 242), bulk=0.84, helmet=54, pack=(160, 168, 192)),
    "orange": dict(suit=(244, 138, 44), bulk=0.95, helmet=58, pack=(96, 100, 124)),
    "silver": dict(suit=(176, 196, 222), bulk=1.0, helmet=60, pack=(96, 112, 150)),
}


def figure(t, lean, arm, legs, flip=False, seed=0.0, size=1.0, accent=(235, 70, 60),
           visor=((30, 40, 90), (250, 190, 90)), look="classic"):
    """A drawn astronaut in side view, about 470 px tall at size 1. lean: 0 upright, -90 on the
    back (limbs up). arm: angle of the reaching arm from hanging down (90 = straight ahead).
    Returns an RGBA sprite whose centre is the hip."""
    SS = 2  # supersample
    box = int(800 * size)
    full = (box * SS, box * SS)
    L = LOOKS[look]
    B = L["bulk"]
    layer = {k: Image.new("L", full, 0) for k in ("pack", "body", "grey", "dark", "acc", "visor", "glint", "fold", "sole",
                                                   "helmet", "blue", "earth", "metal")}
    pen = {k: ImageDraw.Draw(v) for k, v in layer.items()}
    sw = lambda a, f, p=0.0: a * math.sin(t * f + p + seed)
    hip, sh, head = (0.0, 0.0), (8.0, -156.0), (17.0, -236.0)
    ang = math.radians(lean)
    ca, sa = math.cos(ang), math.sin(ang)
    c = box * SS / 2

    def polar(o, a, ln):  # angle from straight down, turning towards the front (+x)
        r = math.radians(a)
        return (o[0] + ln * math.sin(r), o[1] + ln * math.cos(r))

    def P(p):
        x, y = (-p[0] if flip else p[0]), p[1]
        xr, yr = (x * ca + y * sa, -x * sa + y * ca) if flip else (x * ca - y * sa, x * sa + y * ca)
        return (c + xr * size * SS, c + yr * size * SS)

    def limb(k, p0, p1, w0, w1):  # a tapered, round-ended segment
        d = pen[k]
        (x0, y0), (x1, y1) = P(p0), P(p1)
        r0, r1 = w0 * B * size * SS / 2, w1 * B * size * SS / 2
        ln = math.hypot(x1 - x0, y1 - y0) or 1
        nx, ny = -(y1 - y0) / ln, (x1 - x0) / ln
        d.polygon([(x0 + nx * r0, y0 + ny * r0), (x1 + nx * r1, y1 + ny * r1),
                   (x1 - nx * r1, y1 - ny * r1), (x0 - nx * r0, y0 - ny * r0)], fill=255)
        d.ellipse([x0 - r0, y0 - r0, x0 + r0, y0 + r0], fill=255)
        d.ellipse([x1 - r1, y1 - r1, x1 + r1, y1 + r1], fill=255)

    def band(k, p0, p1, u0, u1, w):  # a flat ring around a limb, between fractions u0 and u1 of it
        a_, b_ = P(mid(p0, p1, u0)), P(mid(p0, p1, u1))
        ln = math.hypot(b_[0] - a_[0], b_[1] - a_[1]) or 1
        nx, ny = -(b_[1] - a_[1]) / ln * w * B * size * SS / 2, (b_[0] - a_[0]) / ln * w * B * size * SS / 2
        pen[k].polygon([(a_[0] + nx, a_[1] + ny), (b_[0] + nx, b_[1] + ny), (b_[0] - nx, b_[1] - ny), (a_[0] - nx, a_[1] - ny)], fill=255)

    def blob(k, p, rx, ry=None):
        x, y = P(p)
        rx, ry = rx * size * SS, (ry or rx) * size * SS
        pen[k].ellipse([x - rx, y - ry, x + rx, y + ry], fill=255)

    def mid(p0, p1, u):
        return (p0[0] + (p1[0] - p0[0]) * u, p0[1] + (p1[1] - p0[1]) * u)

    limb("pack", (-52, -168), (-52, -58), 60, 60)  # life-support pack on the back
    for a, far in ((arm + 24 + sw(10, 1.1, 1.7), 1), (arm + sw(7, 1.3), 0)):  # far arm, near arm
        el = polar(sh, a, 86)
        wr = polar(el, a + 16 + sw(7, 1.7, far), 70)
        limb("body", sh, el, 50, 44)
        limb("body", el, wr, 44, 38)
        band("grey", sh, el, 0.90, 1.0, 46)  # elbow ring
        band("grey", el, wr, 0.86, 1.0, 40)  # cuff
        for u in (0.18, 0.3, 0.72):  # creases in the fabric
            band("fold", sh, el, u, u + 0.035, 47 - 4 * u)
        for u in (0.25, 0.45, 0.62):
            band("fold", el, wr, u, u + 0.04, 41)
        blob("dark", polar(polar(wr, a + 16, 22), a + 80, 16), 9)  # thumb
        for fa in (-16, 0, 16):  # fingers
            limb("dark", polar(wr, a + 16, 30), polar(polar(wr, a + 16, 30), a + 16 + fa + sw(5, 2.2, fa), 22), 13, 10)
        if not far:  # a flag patch on the shoulder
            band("blue", sh, el, 0.12, 0.26, 30)
        blob("dark", polar(wr, a + 16, 26), 22)  # glove
        if not far:
            band("acc", sh, el, 0.34, 0.46, 49)  # stripes on the sleeve
            band("acc", sh, el, 0.54, 0.62, 48)
    for th, far in ((legs + 30 + sw(9, 1.25, 2.2), 1), (legs + sw(8, 1.0, 0.6), 0)):
        kn = polar(hip, th, 112)
        an = polar(kn, th - 64 + sw(8, 1.4, 1.0 + far), 100)
        limb("body", hip, kn, 62, 52)
        limb("body", kn, an, 52, 44)
        band("grey", hip, kn, 0.90, 1.0, 54)  # knee ring
        for u in (0.2, 0.36, 0.55, 0.74):
            band("fold", hip, kn, u, u + 0.03, 58 - 6 * u)
        for u in (0.2, 0.42, 0.66):
            band("fold", kn, an, u, u + 0.035, 49)
        toe0 = polar(an, th - 64, 16)
        band("sole", polar(toe0, th - 64, 22), polar(polar(toe0, th - 64, 22), th + 20, 40), 0.0, 1.0, 12)
        band("metal", kn, an, 0.80, 0.86, 47)  # a metal ring above the boot
        limb("dark", an, polar(an, th - 64, 16), 48, 48)  # boot
        limb("dark", polar(an, th - 64, 16), polar(polar(an, th - 64, 16), th + 20, 34), 44, 36)
    limb("body", hip, (5, -80), 96, 100)  # torso
    limb("body", (5, -80), sh, 100, 104)
    limb("grey", (-24, -8), (30, -8), 26, 26)  # belt
    limb("grey", sh, (13, -188), 60, 60)  # neck ring
    blob("body", head, L["helmet"])  # helmet
    blob("helmet", head, L["helmet"])
    band("metal", sh, (13, -188), 0.55, 0.8, 62 / B)  # the bright neck ring
    for kx in (22, 30, 38):  # knobs on the chest panel
        blob("dark", (kx, -104), 3.2)
    limb("pack", (-52, -182), (-52, -176), 34, 34)  # a box on top of the pack
    blob("earth", (head[0] + 14, head[1] + 44), 46, 30)  # the Earth, mirrored low in the visor
    for yy in (-64, -44, -24):  # creases across the torso
        band("fold", (-40, yy), (44, yy + 4), 0.0, 1.0, 5)
    band("fold", (-74, -150), (-30, -150), 0.0, 1.0, 5)  # seams on the pack
    band("fold", (-74, -100), (-30, -100), 0.0, 1.0, 5)
    pts = [P((30, -100)), P((48, -60)), P((20, -30)), P((-30, -40))]  # a hose from the chest panel to the pack
    pen["grey"].line(pts, fill=255, width=int(9 * size * SS), joint="curve")
    blob("visor", (head[0] + 20 * L["helmet"] / 62, head[1] + 2), 41 * L["helmet"] / 62, 36 * L["helmet"] / 62)
    blob("glint", (head[0] + 38, head[1] - 14), 11, 5)
    blob("glint", (head[0] + 46, head[1] - 2), 4, 3)
    band("grey", (30, -138), (30, -92), 0.0, 1.0, 34)  # chest panel, with a coloured light
    band("acc", (30, -132), (30, -118), 0.0, 1.0, 22)

    # the shapes were drawn large for smooth edges; shade them at final size (much faster)
    layer = {k: v.resize((box, box), Image.LANCZOS) for k, v in layer.items()}
    union = layer["pack"]
    for k in ("body", "grey", "dark"):
        union = ImageChops.lighter(union, layer[k])
    g = lambda r: ImageFilter.GaussianBlur(r * size)
    off = lambda m, dx, dy: ImageChops.offset(m, int(round(dx * size)), int(round(dy * size)))
    sp = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    sp.paste((30, 30, 62, 255), (0, 0), union.filter(ImageFilter.MaxFilter(3)))  # a thin outline
    suit = L["suit"]
    mul = lambda c_, k_, add=(0, 0, 0): tuple(int(min(255, c_[i] * k_ + add[i])) for i in range(3)) + (255,)
    sp.paste(L["pack"] + (255,), (0, 0), layer["pack"])
    sp.paste(suit + (255,), (0, 0), layer["body"])
    body = layer["body"]
    # volume: light from the upper left, so a broad soft shadow and a tighter one on the far side
    broad = ImageChops.subtract(body, off(body, -20, -24)).filter(g(9))
    sp.paste(mul(suit, 0.62, (4, 10, 30)), (0, 0), ImageChops.multiply(broad, body).point(lambda v: int(v * 0.85)))
    tight = ImageChops.subtract(body, off(body, -7, -8)).filter(g(2.5))
    sp.paste(mul(suit, 0.45, (4, 12, 36)), (0, 0), ImageChops.multiply(tight, body).point(lambda v: int(v * 0.8)))
    lit = ImageChops.subtract(body, off(body, 9, 10)).filter(g(3))
    sp.paste(mul(suit, 0.55, (116, 116, 116)), (0, 0), ImageChops.multiply(lit, body).point(lambda v: int(v * 0.9)))
    sp.paste(mul(suit, 0.6, (6, 10, 24)), (0, 0), ImageChops.multiply(layer["fold"].filter(g(1.2)), union).point(lambda v: int(v * 0.6)))
    if look != "classic" or True:  # the helmet stays white whatever the suit
        hm = layer["helmet"]
        sp.paste((240, 242, 250, 255), (0, 0), hm)
        sp.paste((150, 162, 204, 255), (0, 0), ImageChops.multiply(ImageChops.subtract(hm, off(hm, -18, -20)).filter(g(8)), hm).point(lambda v: int(v * 0.85)))
        sp.paste((255, 255, 255, 255), (0, 0), ImageChops.multiply(ImageChops.subtract(hm, off(hm, 9, 10)).filter(g(3)), hm))
    sp.paste((128, 136, 162, 255), (0, 0), layer["grey"])
    gs = ImageChops.subtract(layer["grey"], off(layer["grey"], -5, -6)).filter(g(2))
    sp.paste((84, 92, 122, 255), (0, 0), ImageChops.multiply(gs, layer["grey"]))
    sp.paste((74, 80, 108, 255), (0, 0), layer["dark"])
    dl = ImageChops.subtract(layer["dark"], off(layer["dark"], 6, 7)).filter(g(2.5))
    sp.paste((132, 140, 172, 255), (0, 0), ImageChops.multiply(dl, layer["dark"]).point(lambda v: int(v * 0.8)))
    sp.paste((40, 42, 66, 255), (0, 0), layer["sole"])
    sp.paste((206, 212, 228, 255), (0, 0), layer["metal"])
    sp.paste(tuple(accent) + (255,), (0, 0), layer["acc"])
    sp.paste((40, 70, 170, 255), (0, 0), layer["blue"])
    # the visor: dark glass, the bright horizon reflected low in it, a soft sheen and two glints
    vis = layer["visor"]
    sp.paste(tuple(visor[0]) + (255,), (0, 0), vis)
    low = ImageChops.multiply(vis, off(vis, 0, 30).filter(g(8)))
    sp.paste(tuple(visor[1]) + (255,), (0, 0), ImageChops.multiply(low, ImageChops.invert(off(vis, 0, -34)).filter(g(6))))
    sp.paste((70, 130, 230, 255), (0, 0), ImageChops.multiply(vis, layer["earth"]).filter(g(1.5)).point(lambda v: int(v * 0.75)))
    sheen = ImageChops.subtract(vis, off(vis, -14, 12)).filter(g(4))
    sp.paste(tuple(int(v * 0.6 + 100) for v in visor[1]) + (255,), (0, 0), ImageChops.multiply(sheen, vis).point(lambda v: int(v * 0.7)))
    rim = ImageChops.subtract(vis.filter(ImageFilter.MaxFilter(5)), vis)
    sp.paste((96, 104, 132, 255), (0, 0), rim)  # the visor's frame
    sp.paste((255, 255, 255, 255), (0, 0), layer["glint"])
    return sp


def put_figure(img, sprite, x, y, tint, k):
    """Paste an astronaut, tinted a little by the light of the scene."""
    rgb = Image.blend(sprite.convert("RGB"), Image.new("RGB", sprite.size, tint), k)
    img.paste(rgb, (int(x - sprite.width / 2), int(y - sprite.height / 2)), sprite.getchannel("A"))


# ------------------------------------------------------------------ frame
def frame(i, st, A):
    t = i / FPS
    fall = float(st.fall[i])
    rush, still, dawn, kick = float(st.rush[i]), float(st.still[i]), float(st.dawn[i]), float(st.kick[i])
    top, mid, bot = st.sky(i)
    g = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    col = np.where(g < 0.55, np.array(top, np.float32) + (np.array(mid, np.float32) - np.array(top, np.float32)) * (g / 0.55),
                   np.array(mid, np.float32) + (np.array(bot, np.float32) - np.array(mid, np.float32)) * ((g - 0.55) / 0.45))
    img = Image.fromarray(np.broadcast_to(col[:, None, :], (H, W, 3)).astype(np.uint8))
    d = ImageDraw.Draw(img)
    light = lerp(lerp(bot, (255, 255, 255), 0.45), (255, 240, 220), dawn)
    night = max(0.0, 1 - 1.3 * dawn) * (1 - 0.45 * rush)
    space0 = 1 - smooth(st.space[0], st.space[1], t)
    top, mid, bot = (lerp(c_, k_, space0 * 0.8) for c_, k_ in zip((top, mid, bot), ((2, 3, 12), (6, 8, 30), (14, 16, 52))))

    for sx, sy, sz, ph in A.stars:  # stars drift up slowly
        y = (sy * (H + 40) - fall * 22) % (H + 40) - 20
        a = night * (0.35 + 0.65 * sz) * (0.7 + 0.3 * math.sin(t * (1 + 3 * ph) + ph * 30))
        if a > 0.03:
            r = 1.0 + 1.8 * sz
            c0 = top if y < H * 0.5 else mid
            d.ellipse([sx * W - r, y - r, sx * W + r, y + r], fill=tuple(int(v) for v in lerp(c0, (255, 250, 235), a)))

    space = 1 - smooth(st.space[0], st.space[1], t)

    def clouds(front):
        for items, speed, fr in A.layers:
            if fr != front:
                continue
            for sp, x0, y0, tint in items:
                span = H + sp.height + 80
                y = H + 40 - (y0 * span + fall * speed) % span
                x = x0 * W - sp.width * 0.3 + math.sin(t * 0.12 + y0 * 9) * 40
                c0 = lerp(mid, light, 0.35 + 0.5 * tint)
                if space > 0.01:
                    sp = sp.point([int(v * (1 - space)) for v in range(256)])
                img.paste(tuple(int(v) for v in c0), (int(x), int(y)), sp)

    if space > 0.01:  # the opening: still above the Earth
        R = 2600
        ey = H * 0.80 + 260 * (1 - space) - 30 * smooth(0, st.space[1], t)
        for k, cc in enumerate(((70, 130, 235), (52, 104, 214), (36, 84, 188), (26, 66, 160))):  # atmosphere, then sea
            rr = R + 26 - k * 14
            c1 = lerp(top if ey < H * 0.5 else mid, cc, space * (0.55 + 0.15 * k))
            d.ellipse([CX - rr, ey + k * 9, CX + rr, ey + k * 9 + 2 * rr], fill=tuple(int(v) for v in c1))
        for q in range(26):  # cloud bands on the globe
            a = -1.1 + q * 0.085 + 0.004 * t
            x, y = CX + R * math.sin(a) * 0.98, ey + 60 + R - R * math.cos(a) * 0.985 + 26 * math.sin(q * 2.3)
            wq = 90 + 70 * math.sin(q * 1.7) ** 2
            d.ellipse([x - wq, y - 9, x + wq, y + 9], fill=tuple(int(v) for v in lerp((52, 104, 214), (235, 240, 255), 0.75 * space)))

    clouds(0)

    for wx, wy, wl, ws in A.wind:  # wind streaks rushing up past him
        a = (0.10 + 0.22 * ws) * (0.35 + 0.9 * rush + 0.6 * dawn + 0.3 * kick) * (1 - 0.9 * still)
        if a < 0.03:
            continue
        y = H + 300 - (wy * (H + 600) + fall * (1500 + 900 * ws)) % (H + 600)
        ln = 60 + 190 * wl
        x = wx * W
        d.line([(x, y), (x, y + ln)], fill=tuple(int(v) for v in lerp(mid, (255, 255, 255), a)), width=2)

    # the two of them
    tog, hold = float(st.together[i]), float(st.hold[i])
    enter = smooth(1.0, 6.0, t)
    lean = -88 + 9 * math.sin(t * 0.45) + 5 * math.sin(t * 1.07 + 1) + 82 * hold  # on his back -> upright
    arm = 96 - 14 * hold
    legs = 78 - 46 * hold
    sway = (1 - 0.7 * hold)
    hx = CX + sway * (46 * math.sin(t * 0.31) + 18 * math.sin(t * 0.83)) - 205 * hold
    hy = -420 + (CY + 20 + 420) * enter + sway * 24 * math.sin(t * 0.52 + 2) + 10 * kick * rush
    spin = 7 * math.sin(t * 0.38) * hold
    tint = tuple(int(v) for v in lerp(mid, bot, 0.5))
    tk = 0.30 - 0.14 * dawn  # how much of the sky's colour falls on the suits
    gold = lerp((250, 190, 90), (255, 225, 170), dawn)
    him = figure(t, lean + spin, arm, legs, seed=0.0, size=1.2,
                 visor=((30, 40, 90), tuple(int(v) for v in gold)))
    if tog > 0.01:
        gx = CX + 205 + 520 * (1 - tog) ** 1.5 + 150 * (1 - hold) * tog
        gy = CY + 20 - 760 * (1 - tog) ** 1.3 + 22 * math.sin(t * 0.47)
        her = figure(t, -30 * (1 - hold) - spin, 96 - 14 * hold, 40 - 12 * hold, flip=True, seed=2.3, size=1.08,
                     accent=(255, 96, 160), visor=((70, 30, 80), (255, 170, 200)))
        put_figure(img, her, gx, gy, tint, tk)
    put_figure(img, him, hx, hy, tint, tk)

    for hxr, hyr, hs, hph, hsp in A.hearts:  # hearts, in the choruses and at the end
        a = max(rush, dawn) * (0.45 + 0.55 * hs)
        if a < 0.04:
            continue
        sp = A.heart[int(hs * 3.99)]
        y = H + 120 - (hyr * (H + 240) + fall * (380 + 420 * hsp)) % (H + 240)
        x = hxr * W + math.sin(t * (0.6 + hph) + hph * 20) * 46
        img.paste(tuple(int(v) for v in lerp((255, 96, 128), (255, 190, 170), dawn * 0.5)),
                  (int(x), int(y)), sp.point([int(v * a) for v in range(256)]))

    clouds(1)

    out = np.asarray(img).astype(np.float32) * A.vig
    out *= 1 + 0.06 * kick * (rush + dawn)
    fade = min(1.0, t / 2.5, (st.dur - t) / 3.0)
    white = smooth(st.dur - 6.0, st.dur - 2.5, t) * 0.0
    out = out * max(0.0, fade) + white
    return np.clip(out, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ driver
_ST = None


def _job(args):
    i0, i1, path = args
    A = Assets()
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
                            "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for i in range(i0, i1):
        enc.stdin.write(frame(i, _ST, A).tobytes())
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError("ffmpeg failed on " + path)
    return path


def main():
    global _ST
    ap = argparse.ArgumentParser()
    ap.add_argument("song")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--story")
    ap.add_argument("--still", nargs=2, action="append", metavar=("SECONDS", "PNG"))
    a = ap.parse_args()
    f = mv.analyze(a.song)
    _ST = st = Story(f, json.load(open(a.story)) if a.story else {})
    for sec, png in a.still or []:
        Image.fromarray(frame(min(st.n - 1, int(float(sec) * FPS)), st, Assets())).save(png)
    if not a.out:
        return
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(a.out))) as tmp:
        step = math.ceil(st.n / (os.cpu_count() * 4))
        jobs = [(s, min(st.n, s + step), os.path.join(tmp, f"{k:04d}.mp4")) for k, s in enumerate(range(0, st.n, step))]
        with Pool(os.cpu_count()) as pool:
            parts = pool.map(_job, jobs)
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as fh:
            fh.writelines(f"file '{p}'\n" for p in parts)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-i", a.song,
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                        "-movflags", "+faststart", "-shortest", a.out], check=True)
    print("wrote", a.out)


if __name__ == "__main__":
    sys.exit(main())

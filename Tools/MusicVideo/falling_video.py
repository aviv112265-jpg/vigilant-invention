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
def figure(t, lean, arm, legs, flip=False, seed=0.0, size=1.0, accent=(235, 70, 60), visor=((30, 40, 90), (250, 190, 90))):
    """A drawn astronaut in side view, about 470 px tall at size 1. lean: 0 upright, -90 on the
    back (limbs up). arm: angle of the reaching arm from hanging down (90 = straight ahead).
    Returns an RGBA sprite whose centre is the hip."""
    SS = 2  # supersample
    box = int(900 * size)
    full = (box * SS, box * SS)
    layer = {k: Image.new("L", full, 0) for k in ("pack", "body", "grey", "dark", "acc", "visor", "glint")}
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
        r0, r1 = w0 * size * SS / 2, w1 * size * SS / 2
        ln = math.hypot(x1 - x0, y1 - y0) or 1
        nx, ny = -(y1 - y0) / ln, (x1 - x0) / ln
        d.polygon([(x0 + nx * r0, y0 + ny * r0), (x1 + nx * r1, y1 + ny * r1),
                   (x1 - nx * r1, y1 - ny * r1), (x0 - nx * r0, y0 - ny * r0)], fill=255)
        d.ellipse([x0 - r0, y0 - r0, x0 + r0, y0 + r0], fill=255)
        d.ellipse([x1 - r1, y1 - r1, x1 + r1, y1 + r1], fill=255)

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
        blob("grey", el, 19)
        limb("grey", wr, polar(wr, a + 16, 8), 40, 40)  # cuff
        blob("dark", polar(wr, a + 16, 26), 22)  # glove
        if not far:
            limb("acc", mid(sh, el, 0.45), mid(sh, el, 0.6), 50, 49)  # stripe on the sleeve
    for th, far in ((legs + 30 + sw(9, 1.25, 2.2), 1), (legs + sw(8, 1.0, 0.6), 0)):
        kn = polar(hip, th, 112)
        an = polar(kn, th - 64 + sw(8, 1.4, 1.0 + far), 100)
        limb("body", hip, kn, 62, 52)
        limb("body", kn, an, 52, 44)
        blob("grey", kn, 22)
        limb("dark", an, polar(an, th - 64, 16), 48, 48)  # boot
        limb("dark", polar(an, th - 64, 16), polar(polar(an, th - 64, 16), th + 20, 34), 44, 36)
    limb("body", hip, (5, -80), 96, 100)  # torso
    limb("body", (5, -80), sh, 100, 104)
    limb("grey", (-24, -8), (30, -8), 26, 26)  # belt
    limb("grey", sh, (13, -188), 60, 60)  # neck ring
    blob("body", head, 62)  # helmet
    blob("visor", (head[0] + 20, head[1] + 2), 41, 36)
    blob("glint", (head[0] + 36, head[1] - 12), 10, 6)
    limb("acc", (34, -128), (46, -128), 22, 22)  # chest panel
    limb("grey", (34, -98), (46, -98), 16, 16)

    union = layer["pack"]
    for k in ("body", "grey", "dark"):
        union = ImageChops.lighter(union, layer[k])
    sp = Image.new("RGBA", full, (0, 0, 0, 0))
    sp.paste((22, 20, 52, 255), (0, 0), union.filter(ImageFilter.MaxFilter(4 * SS + 1)))  # outline
    sp.paste((196, 202, 222, 255), (0, 0), layer["pack"])
    sp.paste((240, 242, 250, 255), (0, 0), layer["body"])
    o = int(9 * size * SS)
    shade = ImageChops.subtract(layer["body"], ImageChops.offset(layer["body"], -o, -o)).filter(ImageFilter.GaussianBlur(3))
    sp.paste((168, 178, 214, 255), (0, 0), shade.point(lambda v: int(v * 0.9)))  # shadow on the far side
    sp.paste((126, 134, 160, 255), (0, 0), layer["grey"])
    sp.paste((70, 76, 104, 255), (0, 0), layer["dark"])
    sp.paste(tuple(accent) + (255,), (0, 0), layer["acc"])
    sp.paste(tuple(visor[0]) + (255,), (0, 0), layer["visor"])
    sheen = ImageChops.subtract(layer["visor"], ImageChops.offset(layer["visor"], int(-16 * size * SS), int(14 * size * SS)))
    sp.paste(tuple(visor[1]) + (255,), (0, 0), sheen.filter(ImageFilter.GaussianBlur(4)))  # the sky in the visor
    sp.paste((255, 255, 255, 255), (0, 0), layer["glint"])
    return sp.resize((box, box), Image.LANCZOS)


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
    hx = CX + sway * (46 * math.sin(t * 0.31) + 18 * math.sin(t * 0.83)) - 185 * hold
    hy = -420 + (CY + 20 + 420) * enter + sway * 24 * math.sin(t * 0.52 + 2) + 10 * kick * rush
    spin = 7 * math.sin(t * 0.38) * hold
    tint = tuple(int(v) for v in lerp(mid, bot, 0.5))
    tk = 0.30 - 0.14 * dawn  # how much of the sky's colour falls on the suits
    gold = lerp((250, 190, 90), (255, 225, 170), dawn)
    him = figure(t, lean + spin, arm, legs, seed=0.0, size=1.08,
                 visor=((30, 40, 90), tuple(int(v) for v in gold)))
    if tog > 0.01:
        gx = CX + 185 + 520 * (1 - tog) ** 1.5 + 150 * (1 - hold) * tog
        gy = CY + 20 - 760 * (1 - tog) ** 1.3 + 22 * math.sin(t * 0.47)
        her = figure(t, -30 * (1 - hold) - spin, 96 - 14 * hold, 40 - 12 * hold, flip=True, seed=2.3, size=0.98,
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

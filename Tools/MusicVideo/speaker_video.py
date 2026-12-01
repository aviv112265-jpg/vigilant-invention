#!/usr/bin/env python3
"""Lyric video as a pounding speaker: a ring of spectrum bars driven by the song itself, the
sung word in the middle. Built for "Falling For You" (slap house, 125 BPM).

    python3 Tools/MusicVideo/speaker_video.py SONG.wav STORY.json WORDS.json OUT.mp4
    python3 Tools/MusicVideo/speaker_video.py SONG.wav STORY.json WORDS.json --still 35.6 frame.png
    python3 Tools/MusicVideo/speaker_video.py SONG.wav STORY.json WORDS.json STORY_CLIP.mp4 --vertical --start 25 --dur 15

STORY.json is the same file falling_video.py uses (beat grid, builds, drops, bridge...);
WORDS.json comes from lyrics_timing.py. Sections: quiet verses (small, one colour), build-ups
(tightening, shaking), drops (full size, shock waves, light beams, palette flips every bar),
second verse (bars along the edges too), bridge (almost still), last drop (sparks).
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
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import falling_video as fv  # Story: the per-frame curves of the song
import make_video as mv  # audio analysis

W, H, FPS = 1920, 1080, 30
CX, CY = W // 2, H // 2
SC = 1.0  # size of the speaker; smaller in a vertical frame, which is narrow
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Fonts", "Anton-Regular.ttf")
YELLOW, PINK, CYAN, MAGENTA, WHITE = (250, 240, 30), (255, 40, 130), (40, 235, 255), (255, 50, 220), (255, 255, 255)
WARM, GREY, INK = (255, 190, 120), (62, 62, 74), (10, 10, 13)
_fonts = {}


def font(size):
    size = int(size)
    if size not in _fonts:
        _fonts[size] = ImageFont.truetype(FONT, size)
    return _fonts[size]


def C(c, k=1.0):
    return tuple(int(max(0, min(255, v * k))) for v in c)


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def glow(im, k=0.9, k2=0.5):
    s = im.resize((W // 4, H // 4), Image.BILINEAR)
    a = s.filter(ImageFilter.GaussianBlur(3)).point(lambda v: min(255, int(v * k)))
    b = s.filter(ImageFilter.GaussianBlur(12)).point(lambda v: min(255, int(v * k2)))
    return ImageChops.screen(im, ImageChops.screen(a, b).resize((W, H), Image.BILINEAR))


class Show:
    def __init__(self, song, story, words):
        f = mv.analyze(song)
        self.st = st = fv.Story(f, story)
        self.bars = f["bars"]
        self.words = json.load(open(words, encoding="utf-8"))
        for w, nxt in zip(self.words, self.words[1:] + [None]):
            w["out"] = min(w["t"] + 0.9, nxt["t"] if nxt else 1e9)
        self.spin = np.cumsum(0.10 + 0.5 * st.warp + 1.4 * st.build) / FPS  # the ring turns, faster when it is loud
        dots = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(dots)
        for x in range(0, W, 30):
            for y in range(0, H, 30):
                r = 7 * max(0.0, 1 - math.hypot(x - CX, y - CY) / 1150)
                if r > 0.8:
                    d.ellipse([x - r, y - r, x + r, y + r], fill=255)
        self.dots = dots
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.hypot((xx - CX) / (W * 0.66), (yy - CY) / (H * 0.66))
        self.vig = np.clip(1.14 - 0.5 * r ** 2.6, 0.45, 1.0)[..., None].astype(np.float32)

    def word(self, t):
        cur = None
        for w in self.words:
            if w["t"] - 0.03 <= t:
                cur = w
            else:
                break
        return cur if cur and t < cur["out"] else None


def frame(i, S):
    st = S.st
    t = i / FPS
    warp, build, grid, still, dawn = (float(a[i]) for a in (st.warp, st.build, st.grid, st.still, st.dawn))
    pulse, bp, nb = float(st.pulse[i]), float(st.bp[i]), int(st.nb[i])
    beat = math.exp(-bp * 4.5)  # every beat, even in the quiet parts
    final = t >= st.final
    energy = max(warp, 0.45 * grid, 0.5 * build)
    # colours of the section
    if warp > 0.3:
        c1, c2 = ((YELLOW, PINK), (CYAN, MAGENTA))[(nb // 4) % 2]
    elif grid > 0.3:
        c1, c2 = CYAN, MAGENTA
    else:
        c1, c2 = YELLOW, PINK
    c1, c2 = mix(c1, WARM, still), mix(c2, WHITE, max(still * 0.6, build * 0.7))
    bg = mix(INK, mix((26, 6, 34), (6, 20, 40), (nb // 4) % 2), 0.9 * warp)
    im = Image.new("RGB", (W, H), C(bg))
    d = ImageDraw.Draw(im)
    im.paste(C(mix((30, 30, 38), c1, 0.10 + 0.25 * pulse)), (0, 0), S.dots)

    size = 0.72 + 0.28 * max(warp, 0.6 * grid) - 0.10 * build * (1 - warp) - 0.06 * still  # the build-up tightens it
    R = 300 * SC * size * (1 + 0.07 * pulse + 0.02 * beat)
    spin = float(S.spin[i])

    if warp > 0.05:  # light beams turning behind the speaker
        for k in range(12):
            a = spin * 0.6 + k / 12 * 6.2832
            w0 = 0.06 + 0.05 * pulse
            pts = [(CX, CY)] + [(CX + math.cos(a + s) * 1500, CY + math.sin(a + s) * 1500) for s in (-w0, w0)]
            d.polygon(pts, fill=C(mix(bg, c2 if k % 2 else c1, 0.16 * warp * (0.5 + 0.5 * pulse))))
        for k in range(3):  # shock waves off every beat
            q = bp + k
            rr = R + 40 + q * 560
            a = warp * max(0.0, 1 - q / 2.6)
            d.ellipse([CX - rr, CY - rr, CX + rr, CY + rr], outline=C(mix(bg, c2 if (nb - k) % 2 else c1, a * 0.8)), width=max(1, int(9 * (1 - q / 3))))

    bars = S.bars[i]
    N = 96
    reach = (60 + 250 * (0.35 + 0.65 * max(energy, 0.25))) * SC
    for k in range(N):
        v = float(min(1.0, bars[k if k < 48 else 95 - k]))
        a = -math.pi / 2 + k / N * 6.2832 + spin
        ca, sa = math.cos(a), math.sin(a)
        ln = 22 * SC + v * reach
        col = c1 if v < 0.72 else c2
        d.line([(CX + ca * (R + 8), CY + sa * (R + 8)), (CX + ca * (R + 8 + ln), CY + sa * (R + 8 + ln))],
               fill=C(col, 0.45 + 0.55 * max(energy, 0.35)), width=max(5, int(13 * size * SC)))
    if grid > 0.05 or (final and warp > 0.05):  # more of it: bars along the top and bottom edges
        k_ = max(grid, warp if final else 0)
        bw = W / 64
        for k in range(64):
            v = float(min(1.0, bars[int(abs(k - 31.5) / 32 * 47)]))
            hh = (10 + v * 150) * k_
            col = C(c1 if v < 0.72 else c2, 0.8)
            d.rectangle([k * bw + 4, H - hh, (k + 1) * bw - 4, H], fill=col)
            d.rectangle([k * bw + 4, 0, (k + 1) * bw - 4, hh * 0.7], fill=col)
    if final and warp > 0.3:  # the last drop throws sparks
        for b in range(2):
            rng = np.random.default_rng(700 + nb - b)
            q = bp + b
            for _ in range(46):
                a, sp_, sz = rng.uniform(0, 6.2832), rng.uniform(0.5, 1.0), rng.uniform(3, 8)
                rr = R + 60 + 760 * sp_ * (1 - (1 - min(1, q / 1.7)) ** 2)
                sz *= max(0.0, 1 - q / 1.8)
                if sz > 0.8:
                    d.ellipse([CX + math.cos(a) * rr - sz, CY + math.sin(a) * rr - sz, CX + math.cos(a) * rr + sz, CY + math.sin(a) * rr + sz],
                              fill=C(mix(c1, WHITE, 0.4)))
    for r, col, w in ((R - 4, c1, 9), (R - 52 * SC, GREY, 4), (R - (86 + 16 * pulse) * SC, c2, 6), (R - 122 * SC, GREY, 3)):
        d.ellipse([CX - r, CY - r, CX + r, CY + r], outline=C(col), width=w)
    rr = R - (142 - 30 * pulse - 8 * beat) * SC  # the cone
    d.ellipse([CX - rr, CY - rr, CX + rr, CY + rr], fill=(18, 18, 23), outline=C(GREY), width=3)
    d.ellipse([CX - rr * 0.34, CY - rr * 0.34, CX + rr * 0.34, CY + rr * 0.34], fill=(26, 26, 33))
    im = glow(im, 0.8 + 0.3 * energy, 0.4 + 0.3 * energy)

    w = S.word(t)
    if w:  # the sung word, in the middle of the speaker
        d = ImageDraw.Draw(im)
        text = w["w"].upper()
        age = t - w["t"] + 0.03
        q = min(1.0, age / 0.16) - 1
        pop = 0.6 + 0.4 * (1 + 3.2 * q ** 3 + 2.2 * q ** 2)
        fade = max(0.0, min(1.0, (w["out"] - t) / 0.10))
        sz = 250 if w.get("hook") else 215
        sz = int(sz * SC)
        while font(sz).getlength(text) > min(700, W - 150) and sz > 60:
            sz -= 8
        f = font(sz * pop * (1 + 0.05 * pulse))
        col = mix(WHITE, c1, 1.0 if w.get("hook") else 0.0)
        if warp > 0.3:
            off = int(4 + 12 * pulse)
            d.text((CX - off, CY - 8), text, font=f, fill=C(c2, fade), anchor="mm")
            d.text((CX + off, CY - 8), text, font=f, fill=C(CYAN if c1 == YELLOW else YELLOW, fade), anchor="mm")
        d.text((CX, CY - 8), text, font=f, fill=C(col, fade), anchor="mm", stroke_width=7, stroke_fill=(8, 8, 12))

    amp = pulse + 0.5 * build * (0.5 + 0.5 * math.sin(t * 50))
    if amp > 0.02:  # the picture punches in and shakes on the beat
        rng = np.random.default_rng(i)
        z = 1 + 0.05 * pulse + 0.02 * build
        ox, oy = rng.uniform(-1, 1) * 12 * amp, rng.uniform(-1, 1) * 12 * amp
        im = im.transform((W, H), Image.AFFINE, (1 / z, 0, CX - CX / z + ox, 0, 1 / z, CY - CY / z + oy), Image.BILINEAR)
    out = np.asarray(im)
    k = int(8 * pulse * warp + 5 * build)
    if k:
        out = np.stack([np.roll(out[:, :, 0], k, axis=1), out[:, :, 1], np.roll(out[:, :, 2], -k, axis=1)], axis=2)
    out = out.astype(np.float32) * S.vig
    out *= 1 + 0.14 * pulse
    out += float(st.flash[i]) * np.array([150, 150, 160], np.float32)  # the drop lands
    dark = 1.0
    for a_, b_ in st.drops:  # a breath of black just before it
        if b_ > a_ and a_ - 0.22 <= t < a_:
            dark = 0.12
    out *= dark * max(0.0, min(1.0, t / 2.0, (st.dur - t) / 3.0, (t - CLIP[0]) / 0.4 + 0.02, (CLIP[1] - t) / 0.6))
    return np.clip(out, 0, 255).astype(np.uint8)


_S = None
CLIP = [-1e9, 1e9]  # when rendering an excerpt: its start and end in the song, for the fades


def _job(args):
    i0, i1, path = args
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                            "-maxrate", "12M", "-bufsize", "24M", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for i in range(i0, i1):
        enc.stdin.write(frame(i, _S).tobytes())
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError("ffmpeg failed on " + path)
    return path


def main():
    global _S
    ap = argparse.ArgumentParser()
    ap.add_argument("song")
    ap.add_argument("story")
    ap.add_argument("words")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--still", nargs=2, action="append", metavar=("SECONDS", "PNG"))
    ap.add_argument("--vertical", action="store_true", help="1080x1920, for stories and reels")
    ap.add_argument("--start", type=float, default=0, help="excerpt: where it starts in the song")
    ap.add_argument("--dur", type=float, default=0, help="excerpt: its length")
    a = ap.parse_args()
    global W, H, CX, CY, SC
    if a.vertical:
        W, H, SC = 1080, 1920, 0.86
        CX, CY = W // 2, H // 2
    _S = S = Show(a.song, json.load(open(a.story)), a.words)
    n = S.st.n
    i0 = int(a.start * FPS)
    i1 = min(n, i0 + int(a.dur * FPS)) if a.dur else n
    if a.start or a.dur:
        CLIP[:] = [i0 / FPS, i1 / FPS]
    for sec, png in a.still or []:
        Image.fromarray(frame(min(n - 1, int(float(sec) * FPS)), S)).save(png)
    if not a.out:
        return
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(a.out))) as tmp:
        step = math.ceil((i1 - i0) / (os.cpu_count() * 4))
        jobs = [(s, min(i1, s + step), os.path.join(tmp, f"{k:04d}.mp4")) for k, s in enumerate(range(i0, i1, step))]
        with Pool(os.cpu_count()) as pool:
            parts = pool.map(_job, jobs)
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as fh:
            fh.writelines(f"file '{p}'\n" for p in parts)
        dur = (i1 - i0) / FPS
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                        "-ss", f"{i0 / FPS:.3f}", "-t", f"{dur:.3f}", "-i", a.song,
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                        "-af", f"afade=t=in:d=0.4,afade=t=out:st={max(0, dur - 0.6):.3f}:d=0.6" if (a.start or a.dur) else "anull",
                        "-movflags", "+faststart", "-shortest", a.out], check=True)
    print("wrote", a.out)


if __name__ == "__main__":
    sys.exit(main())

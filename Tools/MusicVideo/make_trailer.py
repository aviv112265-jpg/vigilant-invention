#!/usr/bin/env python3
"""Beat-cut trailer-style music video from stock clips ("Toma Toma", Rio de Janeiro).

Every shot starts on the song's beat grid; cuts get faster through the drops. Each shot is
cropped to fill the frame, slowly pushed in, graded, letterboxed, then all are joined and the
titles and the song are laid on top.

    python3 Tools/MusicVideo/make_trailer.py EDIT.json SONG.wav CLIPS_DIR OUT.mp4 [--sheet qa.jpg] [--lyrics words.json]

CLIPS_DIR holds the source clips by name (see SHOTS): c01.webm ... for the Rio footage from
Wikimedia Commons, m<ID>.mp4 for Mixkit clips. Credits are in rio_trailer_credits.txt.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1920, 1080, 30
BAR = 138  # letterbox bars, 2.39:1
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Fonts", "Anton-Regular.ttf")
# set from the edit file (see toma_edit.json): beat length, time of beat 0, colour grade, shot list
BEAT, T0, GRADE, SHOTS, EDIT = 0.5, 0.0, "null", [], {}


def load_edit(path):
    """Edit file: {"beat": s, "t0": s, "grade": ffmpeg filters, "title", "subtitle", "caption",
    "intro_title": [from s, to s], "shots": [[source, in-point s, beats, options], ...]}.
    Optional: "size": [w, h] (default 1920x1080; [1080, 1920] for a vertical cut), "bar" (letterbox
    bar height), "lyric_style", "stamp": {"text", "size", "y"} (a small line kept on screen).
    Shot options: speed, zoom (base crop zoom), ay (0 keeps the top of the frame, 1 the bottom),
    ax (0 keeps the left, 1 the right: where the subject is, for a vertical crop),
    slow (gentle shot, no cut punch), flash (strength of the flash on the cut), out (fade to black
    at the end: she is gone)."""
    global BEAT, T0, GRADE, SHOTS, EDIT, W, H, BAR
    EDIT = json.load(open(path, encoding="utf-8"))
    W, H = EDIT.get("size", [W, H])
    BAR = EDIT.get("bar", BAR)
    BEAT, T0, GRADE, SHOTS = EDIT["beat"], EDIT["t0"], EDIT["grade"], [tuple(x) for x in EDIT["shots"]]


def frame_of(beat):
    return round((T0 + beat * BEAT) * FPS)


def find(clips, name):
    for ext in (".mp4", ".webm", ".ogv", ".mov"):
        p = os.path.join(clips, name + ext)
        if os.path.exists(p):
            return p
    raise SystemExit("missing clip: " + name)


def render_shot(job):
    k, src, tin, nframes, o, out = job
    speed, zoom, ay, slow = o.get("speed", 1), o.get("zoom", 1.0), o.get("ay", 0.5), o.get("slow", 0)
    ax = o.get("ax", 0.5)
    dur = nframes / FPS
    bw, bh = int(W * zoom) // 2 * 2, int(H * zoom) // 2 * 2
    push = 0.05 if slow else 0.04
    punch = "" if slow else "+0.07*max(0,1-t/0.13)"
    z = f"(1+{push}*t/{dur:.3f}{punch})"
    vf = (f"setpts=(PTS-STARTPTS)/{speed},fps={FPS},"
          f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh}:(iw-{bw})*{ax}:(ih-{bh})/2,"
          f"crop={W}:{H}:(iw-{W})/2:(ih-{H})*{ay},"
          f"scale=eval=frame:w='2*trunc({W // 2}*{z})':h='2*trunc({H // 2}*{z})',crop={W}:{H},setsar=1,{GRADE}")
    if not slow or o.get("flash"):
        vf += f",eq=eval=frame:brightness='{o.get('flash', 0.22)}*max(0,1-t/0.10)'"
    if o.get("out"):
        vf += f",fade=t=out:st={max(0, dur - 0.14):.3f}:d=0.14"
    if BAR:
        vf += f",drawbox=0:0:{W}:{BAR}:black:fill,drawbox=0:{H - BAR}:{W}:{BAR}:black:fill"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{tin:.3f}", "-t", f"{dur * speed + 1:.3f}", "-i", src,
                    "-an", "-vf", vf, "-frames:v", str(nframes), "-r", str(FPS),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p", out], check=True)
    got = int(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries",
                              "stream=nb_read_frames", "-of", "csv=p=0", out], capture_output=True, text=True).stdout or 0)
    return k, got == nframes, got


def title_png(path, big, small):
    """End title: original lettering, sunset gradient (or the neon look, if the edit uses it)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if EDIT.get("lyric_style", {}).get("look") == "neon":
        sp = word_sprite(big.lower(), True)
        if sp.width > W - 40:  # keep the title inside a narrow (vertical) frame
            k = (W - 40) / sp.width
            sp = sp.resize((int(sp.width * k), int(sp.height * k)), Image.LANCZOS)
        im.paste(sp, ((W - sp.width) // 2, (H - sp.height) // 2), sp)
        im.save(path)
        return
    f1 = ImageFont.truetype(FONT, 190)
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    x = (W - sum(f1.getlength(c) + 14 for c in big)) / 2
    for c in big:
        d.text((x, 400), c, font=f1, fill=255)
        x += f1.getlength(c) + 14
    grad = Image.new("RGBA", (W, H))
    gd = ImageDraw.Draw(grad)
    for y in range(H):
        t = min(1, max(0, (y - 400) / 220))
        gd.line([(0, y), (W, y)], fill=(255, int(210 - 130 * t), int(90 + 110 * t), 255))
    im.paste(grad, (0, 0), mask)
    f2 = ImageFont.truetype(FONT, 40)
    d2 = ImageDraw.Draw(im)
    x = (W - sum(f2.getlength(c) + 16 for c in small)) / 2
    for c in small:
        d2.text((x, 650), c, font=f2, fill=(255, 255, 255, 230))
        x += f2.getlength(c) + 16
    im.save(path)


def caption_png(path, text):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    f = ImageFont.truetype(FONT, 44)
    d = ImageDraw.Draw(im)
    x = 150
    for c in text:
        d.text((x + 2, H - BAR - 92), c, font=f, fill=(0, 0, 0, 160))
        d.text((x, H - BAR - 94), c, font=f, fill=(255, 255, 255, 240))
        x += f.getlength(c) + 12
    im.save(path)


def word_sprite(text, hook):
    """One lyric word. Default look: white (sunset gradient for the hook) with a soft dark shadow.
    With "lyric_style": {"look": "neon", ...} in the edit file: a lit neon tube, a bright core
    with a coloured glow around it (font, size, hook_size, color, hook_color as RGB)."""
    st = EDIT.get("lyric_style", {})
    font = os.path.join(os.path.dirname(FONT), st["font"]) if st.get("font") else FONT
    f = ImageFont.truetype(font, st.get("hook_size", 230) if hook else st.get("size", 170))
    box = f.getbbox(text)
    pad = 90 if st.get("look") == "neon" else 40
    w, h = box[2] - box[0] + pad * 2, box[3] - box[1] + pad * 2
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((pad - box[0], pad - box[1]), text, font=f, fill=255)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if st.get("look") == "neon":
        col = tuple(st.get("hook_color" if hook else "color", [80, 220, 255]))
        dark = mask.filter(ImageFilter.GaussianBlur(26)).point(lambda v: min(255, int(v * 1.5)))
        im.paste((0, 0, 0, 255), (0, 0), dark)  # a pool of dark so the glow reads on bright shots
        for radius, gain in ((34, 1.1), (14, 1.5), (5, 2.0)):  # wide haze, glow, hot edge
            glow = mask.filter(ImageFilter.GaussianBlur(radius)).point(lambda v, g=gain: min(255, int(v * g)))
            layer = Image.new("RGBA", (w, h), col + (0,))
            layer.putalpha(glow)
            im = Image.alpha_composite(im, layer)
        core = Image.new("RGBA", (w, h), tuple(int(255 - (255 - c) * 0.18) for c in col) + (0,))
        core.putalpha(mask)
        return Image.alpha_composite(im, core)
    fill = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    if hook:
        d = ImageDraw.Draw(fill)
        for y in range(h):
            t = min(1, max(0, (y - pad) / max(1, h - 2 * pad)))
            d.line([(0, y), (w, y)], fill=(255, int(215 - 135 * t), int(80 + 120 * t), 255))
    shadow = mask.filter(ImageFilter.GaussianBlur(14)).point(lambda v: min(255, int(v * 1.6)))
    im.paste((0, 0, 0, 255), (0, 6), shadow)
    im.paste(fill, (0, 0), mask)
    return im


def burn_lyrics(master, words_path, out):
    """Each sung word alone in the centre, popping in the moment it starts. It leaves when the next
    one starts, or after a short hold. Entries with "end" (the hook) stay up for their whole stretch,
    breathing with the beat."""
    words = json.load(open(words_path, encoding="utf-8"))
    for w, nxt in zip(words, words[1:] + [None]):
        w["out"] = w["end"] if "end" in w else min(w["t"] + 0.9, nxt["t"] if nxt else 1e9)
        case = EDIT.get("lyric_style", {}).get("case", "upper")
        text = w["w"].upper() if case == "upper" else w["w"]
        if case == "lower":  # all lower case, except the word I
            text = text.lower()
            text = "I" + text[1:] if text == "i" or text.startswith("i'") else text
        w["im"] = word_sprite(text, w.get("hook"))
    stamp = None
    if EDIT.get("stamp"):  # a small line that stays on screen: artist and song
        st = EDIT["stamp"]
        f = ImageFont.truetype(os.path.join(os.path.dirname(FONT), st["font"]) if st.get("font") else FONT, st.get("size", 48))
        box = f.getbbox(st["text"])
        pad = 30
        mask = Image.new("L", (box[2] - box[0] + pad * 2, box[3] - box[1] + pad * 2), 0)
        ImageDraw.Draw(mask).text((pad - box[0], pad - box[1]), st["text"], font=f, fill=255)
        stamp = Image.new("RGBA", mask.size, (0, 0, 0, 0))
        stamp.paste((0, 0, 0, 255), (0, 0), mask.filter(ImageFilter.GaussianBlur(10)).point(lambda v: min(255, int(v * 1.8))))
        glow = Image.new("RGBA", mask.size, tuple(st.get("glow", [255, 70, 170])) + (0,))
        glow.putalpha(mask.filter(ImageFilter.GaussianBlur(5)).point(lambda v: min(255, int(v * 1.3))))
        stamp = Image.alpha_composite(stamp, glow)
        core = Image.new("RGBA", mask.size, (255, 255, 255, 0))
        core.putalpha(mask.point(lambda v: int(v * 0.95)))
        stamp = Image.alpha_composite(stamp, core)
        stamp_at = ((W - stamp.width) // 2, st.get("y", H - 300) - stamp.height // 2)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", master, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-i", master, "-map", "0:v", "-map", "1:a",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "10M", "-bufsize", "20M",
                            "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    n, k0 = 0, 0
    while True:
        buf = dec.stdout.read(W * H * 3)
        if len(buf) < W * H * 3:
            break
        t = n / FPS
        n += 1
        while k0 < len(words) and words[k0]["out"] + 0.1 < t:
            k0 += 1
        live = [w for w in words[k0:k0 + 4] if w["t"] - 0.05 <= t < w["out"] + 0.02]
        if live or stamp:
            frame = Image.frombuffer("RGB", (W, H), buf).copy()
            if stamp:
                frame.paste(stamp, stamp_at, stamp)
            for w in live:
                fast = bool(w.get("hook"))  # the hook comes every half beat: quicker in and out
                p = (t - w["t"] + 0.04) / (0.14 if fast else 0.22)
                e = max(0.0, (t - w["out"] + (0.09 if fast else 0.16)) / (0.07 if fast else 0.13))  # exit: shrink and fade
                if p <= 0 or e >= 1:
                    continue
                q = min(1.0, p) - 1
                scale = (0.5 + 0.5 * (1 + 3.2 * q ** 3 + 2.2 * q ** 2)) * (1 - 0.2 * e)  # overshoot, settle
                if EDIT.get("lyric_style", {}).get("anim") == "drop":
                    scale = 0.88 + 0.12 * min(1.0, p)
                if "end" in w:
                    ph = ((t - T0) / BEAT) % 1
                    scale *= 1 + 0.05 * max(0.0, 1 - ph / 0.35)
                alpha = min(1.0, p * 2.5) * (1 - e)
                im = w["im"]
                im = im.resize((max(2, int(im.width * scale)), max(2, int(im.height * scale))), Image.BILINEAR)
                if alpha < 1:
                    im.putalpha(im.getchannel("A").point(lambda v: int(v * alpha)))
                dy = 0
                if EDIT.get("lyric_style", {}).get("anim") == "drop":  # the word falls into place, then on down
                    ease = 1 - (1 - min(1.0, p)) ** 3
                    dy = int(-120 * (1 - ease) + 90 * e ** 1.5)
                frame.paste(im, ((W - im.width) // 2, (H - im.height) // 2 + dy), im)
            buf = frame.tobytes()
        enc.stdin.write(buf)
    enc.stdin.close()
    if enc.wait() or dec.wait():
        raise SystemExit("lyrics pass failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("edit")
    ap.add_argument("song")
    ap.add_argument("clips")
    ap.add_argument("out")
    ap.add_argument("--sheet")
    ap.add_argument("--lyrics", help="per-word timings json (see lyrics_timing.py)")
    ap.add_argument("--master", help="keep the cut without lyrics here; if it exists already, reuse it "
                                     "and only burn the lyrics (restyling text needs no re-render)")
    a = ap.parse_args()
    load_edit(a.edit)
    if a.master and a.lyrics and os.path.exists(a.master):
        burn_lyrics(a.master, a.lyrics, a.out)
        print("wrote", a.out, "(lyrics over the existing master)")
        return
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(a.out))) as tmp:
        jobs, beat = [], 0.0
        for k, (name, tin, beats, o) in enumerate(SHOTS):
            n = frame_of(beat + beats) - frame_of(beat)
            jobs.append((k, find(a.clips, name), tin, n, o, os.path.join(tmp, f"s{k:03d}.mp4")))
            beat += beats
        end = frame_of(beat)
        with Pool(os.cpu_count()) as pool:
            for k, ok, got in pool.imap_unordered(render_shot, jobs):
                if not ok:
                    raise SystemExit(f"shot {k} ({SHOTS[k][0]} @ {SHOTS[k][1]}) rendered {got} of {jobs[k][3]} frames")
        if a.sheet:
            tw, th, cols = (384, 216, 8) if W > H else (162, 288, 20)
            lst = []
            for j in jobs:
                p = j[5][:-4] + ".jpg"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", j[5], "-vf",
                                f"select=eq(n\\,{j[3] // 2}),scale={tw}:{th},drawtext=text='{j[0]} {SHOTS[j[0]][0]}':"
                                "fontcolor=yellow:fontsize=20:x=4:y=4:box=1:boxcolor=black@0.6",
                                "-frames:v", "1", p], check=True)
                lst.append(Image.open(p))
            sheet = Image.new("RGB", (tw * cols, th * -(-len(lst) // cols)))
            for i, im in enumerate(lst):
                sheet.paste(im, (tw * (i % cols), th * (i // cols)))
            sheet.save(a.sheet, quality=85)
        cat = os.path.join(tmp, "list.txt")
        with open(cat, "w") as fh:
            fh.writelines(f"file '{j[5]}'\n" for j in jobs)
        title, cap = os.path.join(tmp, "title.png"), os.path.join(tmp, "cap.png")
        title_png(title, EDIT.get("title", ""), EDIT.get("subtitle", ""))
        caption_png(cap, EDIT.get("caption", ""))
        ia, ib = EDIT.get("intro_title", [0, 0])
        te = end / FPS
        master = a.master or os.path.join(tmp, "master.mp4")
        total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                      a.song], capture_output=True, text=True).stdout)
        TAIL = total - te  # black under the end title, to the end of the song
        fc = (f"[0:v]tpad=stop_mode=add:stop_duration={TAIL}:color=black,fade=t=in:st=0:d=1.2[v0];"
              f"[2:v]format=rgba,fade=t=in:st=1.5:d=0.6:alpha=1,fade=t=out:st=4.6:d=0.6:alpha=1[cap];"
              f"[3:v]format=rgba,fade=t=in:st={te + 0.1:.3f}:d=0.3:alpha=1,fade=t=out:st={total - 0.6:.3f}:d=0.5:alpha=1[ttl];"
              f"[4:v]format=rgba,fade=t=in:st={ia:.3f}:d=0.8:alpha=1,fade=t=out:st={max(0, ib - 0.8):.3f}:d=0.8:alpha=1[itl];"
              f"[v0][cap]overlay=enable='between(t,1.5,5.3)'[v1];[v1][ttl]overlay=enable='gte(t,{te + 0.1:.3f})'[v2];"
              f"[v2][itl]overlay=enable='between(t,{ia:.3f},{ib:.3f})'[v];"
              f"[1:a]atrim=0:{total:.3f},afade=t=out:st={total - 0.4:.3f}:d=0.4[a]")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", cat, "-i", a.song,
                        "-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", cap,
                        "-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", title,
                        "-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", title,
                        "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
                        "-c:v", "libx264", "-preset", "medium", "-crf", "16" if a.lyrics else "19", "-maxrate", "16M" if a.lyrics else "10M", "-bufsize", "20M",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart",
                        master if a.lyrics else a.out], check=True)
        if a.lyrics:
            burn_lyrics(master, a.lyrics, a.out)
    print(f"wrote {a.out}: {len(SHOTS)} shots, {total:.1f}s")


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Per-word lyric timings from a lyric sheet, a vocal track and a Whisper transcript.

    lyrics_timing.py LYRICS.txt VOCAL.wav MODEL_DIR OUT.json ASR.json [--lines windows.json]

LYRICS.txt has one sung line per row, in the order sung (repeat a line as often as it is sung).
1. The sheet is matched word by word to the transcript (transcribe.py) to learn roughly when
   each line is sung; that gives every line its own short window.
2. Inside its window each line is force-aligned to the vocal (force_align.py, MODEL_DIR is a
   wav2vec2 CTC model for the language): this finds where each word STARTS.
3. A word the aligner is unsure of takes the transcript's time instead, pushed forward out of
   any silence to where the voice comes in; anything still missing is spread between neighbours.
"""
import argparse, difflib, json, os, re, subprocess, sys, tempfile, unicodedata, wave
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("lyrics"); ap.add_argument("vocal"); ap.add_argument("model"); ap.add_argument("out")
ap.add_argument("asr", nargs="+")
ap.add_argument("--lines", help="also write the per-line windows here")
ap.add_argument("--hook", action="append", default=[], help="a line to show in the highlight style (repeatable)")
a = ap.parse_args()


def norm(w):
    w = unicodedata.normalize("NFD", w.lower())
    return re.sub("[^a-z]", "", "".join(c for c in w if unicodedata.category(c) != "Mn"))


lines = [l.split() for l in open(a.lyrics, encoding="utf-8") if l.strip()]
LYR = [w for l in lines for w in l]
line_of = [i for i, l in enumerate(lines) for _ in l]
n = len(LYR)
heard = [(norm(w["w"]), w["s"]) for p in a.asr[:1] for s in json.load(open(p)) for w in s["words"]]
heard = [h for h in heard if h[0]]
m = len(heard)
sim = lambda x, y: 1.0 if x == y else difflib.SequenceMatcher(None, x, y).ratio()
sc = np.zeros((n + 1, m + 1)); bt = np.zeros((n + 1, m + 1), int)
for i in range(1, n + 1):
    for j in range(1, m + 1):
        r = sim(norm(LYR[i - 1]), heard[j - 1][0])
        best, how = sc[i - 1, j - 1] + (r * 2 if r >= 0.6 else -0.6), 0
        if sc[i - 1, j] - 0.25 > best: best, how = sc[i - 1, j] - 0.25, 1
        if sc[i, j - 1] - 0.25 > best: best, how = sc[i, j - 1] - 0.25, 2
        sc[i, j], bt[i, j] = best, how
anchor = [None] * n
i, j = n, m
while i and j:
    how = bt[i, j]
    if how == 0:
        if sim(norm(LYR[i - 1]), heard[j - 1][0]) >= 0.6: anchor[i - 1] = heard[j - 1][1]
        i, j = i - 1, j - 1
    elif how == 1: i -= 1
    else: j -= 1

# a window per line
first, last = {}, {}
for k in range(n):
    if anchor[k] is not None:
        first.setdefault(line_of[k], anchor[k]); last[line_of[k]] = anchor[k]
L = len(lines)
wins = []
for li in range(L):
    prev = max([last[x] for x in last if x < li], default=0.0)
    nxt = min([first[x] for x in first if x > li], default=1e9)
    if li in first:
        s, e = max(prev + 0.05, first[li] - 0.7), min(nxt + 0.25, last[li] + 1.6)
    else:
        s, e = prev, min(nxt + 0.25, prev + 8)
    wins.append(dict(start=round(s, 2), end=round(max(e, s + 0.8), 2), text=" ".join(lines[li])))
with tempfile.TemporaryDirectory() as tmp:
    sj, fj = os.path.join(tmp, "s.json"), os.path.join(tmp, "f.json")
    json.dump(wins, open(sj, "w"))
    if a.lines:
        json.dump(wins, open(a.lines, "w"), indent=0)
    subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "force_align.py"),
                    a.model, a.vocal, sj, fj], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    fa = json.load(open(fj))

w = wave.open(a.vocal); sr = w.getframerate()
x = np.frombuffer(w.readframes(w.getnframes()), np.int16).reshape(-1, w.getnchannels()).mean(1) / 32768
hop = sr // 200
env = np.sqrt((x[:len(x) // hop * hop].reshape(-1, hop) ** 2).mean(1))
env = np.convolve(env, np.hanning(9) / np.hanning(9).sum(), mode="same")
peak = np.percentile(env, 95)


def voiced(t):  # not in silence: wait for the voice
    i = int(t * 200)
    if i < len(env) and env[i] < 0.10 * peak:
        up = np.nonzero(env[i:i + 300] >= 0.12 * peak)[0]
        if len(up):
            return (i + int(up[0])) / 200
    return t


t, src = [None] * n, ["-"] * n
for k in range(n):
    if fa[k]["score"] >= 0.4:
        t[k], src[k] = fa[k]["t"], "forced"
for k in range(n):
    if t[k] is None:
        lo = max([t[j] for j in range(k) if t[j] is not None], default=0)
        hi = min([t[j] for j in range(k + 1, n) if t[j] is not None and src[j] == "forced"], default=1e9)
        if anchor[k] is not None and lo < voiced(anchor[k]) < hi:
            t[k], src[k] = voiced(anchor[k]), "heard"
        elif lo < fa[k]["t"] < hi:
            t[k], src[k] = fa[k]["t"], "weak"
known = [k for k in range(n) if t[k] is not None]
for ka, kb in zip(known, known[1:]):
    for j in range(ka + 1, kb):
        t[j] = t[ka] + (t[kb] - t[ka]) * (j - ka) / (kb - ka); src[j] = "fill"
# an unsure word must not hang far ahead of the sure word it leads into (same line): Whisper
# tends to start a word right after the previous one ends, even across a pause
for k in range(n - 2, -1, -1):
    if src[k] != "forced" and src[k + 1] == "forced" and line_of[k] == line_of[k + 1] and t[k + 1] - t[k] > 0.75:
        f = fa[k]["t"]
        t[k] = f if 0 < t[k + 1] - f <= 0.75 and f > (t[k - 1] if k else 0) else t[k + 1] - 0.45
        src[k] = "weak"
# unsure words bunched together between two sure ones: spread them evenly
k = 0
while k < n:
    if src[k] != "forced":
        j = k
        while j < n and src[j] != "forced" and line_of[j] == line_of[k]:
            j += 1
        lo = t[k - 1] if k and line_of[k - 1] == line_of[k] else None
        hi = t[j] if j < n and line_of[j] == line_of[k] else None
        run = t[k:j]
        tight = any(b - a_ < 0.1 for a_, b in zip(([lo] if lo is not None else []) + run, run + ([hi] if hi is not None else [])))
        if tight and lo is not None and hi is not None:
            for q in range(k, j):
                t[q] = lo + (hi - lo) * (q - k + 1) / (j - k + 1)
        k = j
    else:
        k += 1
for k in range(1, n):
    if t[k] is not None and t[k - 1] is not None and t[k] < t[k - 1] + (0.16 if line_of[k] == line_of[k - 1] else 0.06):
        t[k] = t[k - 1] + (0.16 if line_of[k] == line_of[k - 1] else 0.06)
hooks = {" ".join(norm(w) for w in h.split()) for h in a.hook}
is_hook = [" ".join(norm(w) for w in l) in hooks for l in lines]
words = [dict(w=LYR[k], t=round(t[k], 3), line=line_of[k], **({"hook": 1} if is_hook[line_of[k]] else {}))
         for k in range(n) if t[k] is not None]
json.dump(words, open(a.out, "w"), ensure_ascii=False, indent=0)
print(len(words), "of", n, "words timed;", {s: src.count(s) for s in set(src)})
cur = -1
for k in range(n):
    if line_of[k] != cur:
        cur = line_of[k]; print(f"\n[{wins[cur]['start']:.1f}-{wins[cur]['end']:.1f}]", end=" ")
    print(f"{LYR[k]}@{t[k]:.2f}{'' if src[k] == 'forced' else '(' + src[k][0] + ')'}" if t[k] is not None else f"{LYR[k]}@?", end=" ")
print()

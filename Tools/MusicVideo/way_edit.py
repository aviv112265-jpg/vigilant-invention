#!/usr/bin/env python3
"""Shot list for "Where Are You": a night in a club, seen through the eyes of a man looking for a
woman. She shows for a beat and is gone, again and again, until "There you are" (beat 314).

    python3 Tools/MusicVideo/way_edit.py > Tools/MusicVideo/way_edit.json
    python3 Tools/MusicVideo/way_edit.py --vertical > Tools/MusicVideo/way_edit_vertical.json   # 9:16

Clips are Mixkit videos (m<ID> = mixkit.co/free-stock-video/...-<ID>/, Mixkit Free License). The
woman and the man are the same two people throughout: clips 302-350 are one shoot in one club.
"""
import json
import sys

BEAT, T0 = 0.47615, 0.0233  # 126 BPM, fitted to the kick drum
HER = dict(flash=0.55, out=1)  # a glimpse of her: flash in, black out
S = dict(slow=1)
sections = []


def sec(name, beats, shots):
    got = sum(s[2] for s in shots)
    assert abs(got - beats) < 1e-6, f"{name}: {got} beats, wanted {beats}"
    sections.append((name, shots))


sec("intro: walking in", 40, [
    ("m1357", 0, 8, S), ("m351", 1, 8, S), ("m834", 5, 8, S), ("m4344", 0, 8, S), ("m333", 0.5, 8, dict(S, out=1))])
sec("verse 1: searching the floor", 32, [
    ("m14105", 0, 2, {}), ("m832", 0, 2, {}), ("m4384", 0, 2, {}), ("m33895", 4, 2, {}), ("m351", 4, 2, {}),
    ("m835", 0, 2, {}), ("m46893", 6, 2, {}), ("m9647", 1, 2, {}), ("m332", 0, 2, HER), ("m341", 0, 2, {}),
    ("m833", 0, 2, {}), ("m28942", 9, 2, {}), ("m4344", 8, 2, {}), ("m33896", 4, 2, {}), ("m834", 8, 2, {}),
    ("m14088", 4, 2, {})])
sec("pre-chorus: she keeps slipping away", 32, [
    ("m350", 2, 4, HER), ("m831", 6.5, 4, {}), ("m333", 4, 4, HER), ("m9586", 10, 4, {}),
    ("m332", 4, 4, dict(S, out=1)), ("m1352", 4, 4, S), ("m302", 4.5, 4, dict(S, out=1)), ("m339", 1, 4, S)])
sec("chorus 1", 48, [
    ("m4344", 10, 2, {}), ("m14105", 6, 2, {}), ("m339", 7.2, 1, HER), ("m35314", 0, 1, {}), ("m832", 5.5, 2, {}),
    ("m9647", 7, 2, {}), ("m33906", 4, 2, {}), ("m350", 6, 1, HER), ("m4187", 0, 1, {}), ("m831", 4, 2, {}),
    ("m14088", 9, 2, {}), ("m46888", 8, 2, {}), ("m332", 6, 1, HER), ("m341", 2, 1, {}), ("m4384", 2, 2, {}),
    ("m351", 12, 2, {}), ("m33899", 6, 2, {}), ("m302", 9, 1, HER), ("m35643", 0, 1, {}), ("m834", 0, 2, {}),
    ("m48506", 2, 1, {}), ("m333", 6, 1, HER), ("m23208", 5, 1, {}), ("m9586", 16, 1, {}), ("m33896", 12, 1, {}),
    ("m836", 3, 1, {}), ("m350", 3, 1, HER), ("m14105", 12, 1, {}), ("m42292", 3, 1, {}), ("m4344", 2, 1, {}),
    ("m332", 10, 1, HER), ("m835", 4, 1, {}),
    ("m350", 8, .5, {}), ("m4187", 5, .5, {}), ("m339", 7.5, .5, {}), ("m35314", 1, .5, {}),
    ("m302", 11, .5, {}), ("m341", 4, .5, {}), ("m333", 8, .5, {}), ("m1352", 4.5, .5, {})])
sec("break", 16, [("m1357", 5, 4, S), ("m834", 11, 4, S), ("m33895", 11, 4, S), ("m351", 15, 4, S)])
sec("verse 2", 40, [
    ("m9647", 13, 2, {}), ("m833", 3, 2, {}), ("m46874", 2, 2, {}), ("m14088", 0, 2, {}), ("m332", 2, 2, HER),
    ("m4384", 4, 2, {}), ("m832", 3, 2, {}), ("m46893", 12, 2, {}), ("m48504", 5, 2, {}), ("m33906", 12, 2, {}),
    ("m350", 4, 2, HER), ("m831", 9, 2, {}), ("m9586", 24, 2, {}), ("m46881", 1, 2, {}), ("m341", 3.5, 2, {}),
    ("m14105", 3, 2, {}), ("m333", 2, 2, HER), ("m23208", 10, 2, {}), ("m33899", 12, 2, {}), ("m4344", 6, 2, {})])
sec("where are you?", 8, [("m302", 6.5, 4, dict(S, out=1)), ("m1357", 8, 4, S)])
sec("chorus 2", 32, [
    ("m48504", 2, 2, {}), ("m14105", 9, 2, {}), ("m339", 7.3, 1, HER), ("m35314", 0.5, 1, {}), ("m4187", 7, 2, {}),
    ("m9647", 20, 2, {}), ("m33896", 16, 2, {}), ("m350", 1, 1, HER), ("m35643", 1, 1, {}), ("m832", 7.5, 2, {}),
    ("m4344", 4, 2, {}), ("m28942", 15, 2, {}), ("m332", 8, 1, HER), ("m4187", 2, 1, {}), ("m14088", 12, 2, {}),
    ("m351", 9, 2, {}), ("m33895", 15, 2, {}), ("m302", 10, 1, HER), ("m341", 1, 1, {}), ("m836", 4, 2, {})])
sec("echo: still looking", 28, [
    ("m834", 6.5, 4, S), ("m333", 8.5, 4, dict(S, out=1)), ("m33899", 0, 4, S), ("m1357", 2, 4, S),
    ("m302", 8, 4, dict(S, out=1)), ("m351", 3, 4, S), ("m350", 9, 4, dict(S, out=1))])
sec("bridge", 28, [
    ("m9586", 2, 2, {}), ("m831", 4.5, 2, {}), ("m46888", 16, 2, {}), ("m14105", 13, 2, {}), ("m33906", 8, 2, {}),
    ("m835", 2, 2, {}), ("m4384", 1, 2, {}), ("m33895", 8, 2, {}), ("m48506", 8, 2, {}), ("m833", 6, 2, {}),
    ("m46893", 3, 2, {}), ("m9647", 26, 2, {}), ("m33896", 8, 2, {}), ("m47202", 8, 2, {})])
sec("where are you? (last time)", 10, [("m4344", 8.5, 4, S), ("m834", 5.5, 4, S), ("m339", 2, 2, dict(S, out=1))])
sec("there you are", 30, [
    ("m335", 1.2, 8, dict(S, flash=0.7)), ("m343", 0, 6, S), ("m303", 0, 8, S), ("m344", 4.6, 8, S)])
sec("final chorus: together", 32, [
    ("m303", 4, 2, {}), ("m337", 2.2, 2, {}), ("m343", 3, 2, {}), ("m344", 9.0, 2, {}), ("m303", 8, 2, {}),
    ("m341", 7.2, 2, {}), ("m337", 4.2, 2, {}), ("m303", 11, 2, {}),
    ("m344", 8.6, 1, {}), ("m303", 13, 1, {}), ("m343", 1.5, 1, {}), ("m4344", 10.5, 1, {}), ("m303", 6, 1, {}),
    ("m337", 3.2, 1, {}), ("m14105", 1, 1, {}), ("m344", 9.8, 1, {}), ("m303", 2, 1, {}), ("m341", 7.8, 1, {}),
    ("m343", 4.4, 1, {}), ("m303", 14.5, 1, {}),
    ("m334", 0.3, 4, S)])

edit = dict(
    beat=BEAT, t0=T0,
    grade=("eq=saturation=1.22:contrast=1.12:gamma=0.97,colorbalance=bs=0.05:rh=0.03:bh=0.02,"
           "unsharp=5:5:0.5,vignette=PI/4.5,noise=alls=6:allf=t"),
    # lyrics as a lit neon sign: cyan tube, hot pink for "where are you" / "there you are"
    lyric_style=dict(look="neon", font="TiltNeon-Regular.ttf", size=190, hook_size=235, case="lower",
                     color=[70, 225, 255], hook_color=[255, 70, 170]),
    title="WHERE ARE YOU", subtitle="", caption="",
    intro_title=[0, 0],  # the sung "Where are you" appears there as lyrics instead
    shots=[list(s) for _, shots in sections for s in shots])

if "--vertical" in sys.argv:  # 9:16 for TikTok / Reels: crop each shot around its subject
    AX = {"m335": 0.72, "m334": 0.42, "m302": 0.62, "m350": 0.38, "m332": 0.45, "m333": 0.55, "m339": 0.47,
          "m344": 0.55, "m834": 0.40, "m28942": 0.30, "m46881": 0.35, "m42292": 0.55}
    edit.update(size=[1080, 1920], bar=0,
                stamp=dict(text="HAVIV - where are you", font="TiltNeon-Regular.ttf", size=52, y=1920 - 300),
                shots=[[n, t, b, dict(o, ax=AX[n]) if n in AX else o] for n, t, b, o in edit["shots"]])
    edit["lyric_style"].update(size=150, hook_size=172)
print(json.dumps(edit, indent=0))

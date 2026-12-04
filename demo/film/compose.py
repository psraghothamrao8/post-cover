"""Edit the demo film: title cards with narration, the recorded live run (cut, cropped, captioned), proof, close.

Inputs: demo/run (record.py output), demo/voices (TTS lines, narration), demo/film/cards.html
Output: demo/film/out/PostCover_demo.mp4 (+ _silent version without voice for reference)
"""
from __future__ import annotations

import array, json, subprocess, sys, wave
from pathlib import Path

HERE = Path(__file__).parent
DEMO = HERE.parent
RUN, V = DEMO / "run_take5", DEMO / "voices"
OUT = HERE / "out"; OUT.mkdir(exist_ok=True)
TMP = OUT / "tmp"; TMP.mkdir(exist_ok=True)
FPS = 30
import os
NO_NARR = bool(os.environ.get("NO_NARRATION"))   # captions-only cut: title cards carry no voice
OUTNAME = "PostCover_demo_captions.mp4" if NO_NARR else "PostCover_demo.mp4"
tl = json.loads((RUN / "timeline.json").read_text(encoding="utf-8"))
OFF = tl["t_video_offset"]
SAYS = {e["line"]: e["t"] for e in tl["log"] if e["type"] == "say"}


def sh(*args):
    subprocess.run([str(a) for a in args], check=True, capture_output=True)


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return float(r.stdout.strip())


# ---------- 1. officer soundtrack: raw lines + street traffic (what the officer's phone mic hears) ----------
def officer_track():
    total = tl["total"] + 2
    sh("ffmpeg", "-y", "-loglevel", "error", "-i", V / "traffic_bed.wav", "-af", f"volume=0.10,atrim=0:{total}", "-ar", 48000, TMP / "traffic.wav")
    inputs, filt = ["-i", TMP / "traffic.wav"], []
    for i, (k, t) in enumerate(sorted(SAYS.items(), key=lambda x: x[1]), 1):
        inputs += ["-i", V / f"{k}.wav"]
        filt.append(f"[{i}]aresample=48000,adelay={int((t + 0.3) * 1000)}|{int((t + 0.3) * 1000)}[l{i}]")
    n = len(SAYS)
    horn = len(SAYS) + 1
    inputs += ["-i", V / "horn.wav"]
    filt.append(f"[{horn}]aresample=48000,volume=0.6,adelay=21500|21500[h]")
    mix = "[0]" + "".join(f"[l{i}]" for i in range(1, n + 1)) + "[h]"
    filt.append(f"{mix}amix=inputs={n + 2}:normalize=0:duration=first[o]")
    sh("ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[o]", "-ar", 48000, "-ac", 1, TMP / "officer.wav")


# ---------- 2. segments of the run ----------
# (start, end) in run time, crop box (x, y, w, h) on the 1920x1080 recording, stems on, gains
FULL = (0, 0, 1920, 1080)
BOARD = (380, 40, 1280, 720)
RIGHT = (640, 40, 1280, 720)
CALLS = (960, 380, 960, 540)
TALK = (0, 300, 1280, 720)
LEFT = (0, 30, 1440, 810)
SEGS = [
    (2.6, 17.4, LEFT, {"officer": 1.0, "agent": 1.0}),
    (17.4, 28.4, BOARD, {"officer": 1.0, "agent": 1.0}),
    (28.4, 35.2, RIGHT, {"officer": 1.0, "agent": 1.0}),
    (35.7, 43.0, CALLS, {"calls": 1.0}),
    (51.8, 56.0, CALLS, {"guards": 1.0, "calls": 1.0}),
    (57.4, 61.0, TALK, {"agent": 1.0, "officer": 0.6}),
    (67.2, 69.1, CALLS, {"guards": 1.0, "calls": 1.0}),
    (70.6, 74.6, TALK, {"agent": 1.0, "officer": 0.6}),
    (76.9, 87.6, LEFT, {"officer": 1.0, "agent": 1.0}),
]
from take5 import SEGS, CAPS_RUN  # noqa: E402  (cut list for the take used in the film)
STEMS = {"officer": TMP / "officer.wav", "agent": RUN / "agent.wav", "calls": RUN / "calls.wav", "guards": RUN / "guards_in.wav"}


def cut_run():
    parts = []
    for i, (a, b, (x, y, w, h), gains) in enumerate(SEGS):
        d = round(b - a, 3)
        v = TMP / f"run_{i:02d}.mp4"
        vf = f"crop={w}:{h}:{x}:{y},scale=1920:1080:flags=lanczos,fps={FPS},format=yuv420p"
        inputs, filt = [], []
        for j, (k, g) in enumerate(gains.items()):
            inputs += ["-i", STEMS[k]]
            filt.append(f"[{j + 1}]atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=48000,volume={g}[s{j}]")
        mix = "".join(f"[s{j}]" for j in range(len(gains)))
        filt.append(f"{mix}amix=inputs={len(gains)}:normalize=0:duration=longest,afade=t=in:d=0.08,afade=t=out:st={max(0, d - 0.12)}:d=0.12,apad=whole_dur={d}[aout]")
        sh("ffmpeg", "-y", "-loglevel", "error", "-ss", a + OFF, "-t", d, "-i", RUN / "ui.webm", *inputs,
           "-filter_complex", ";".join([f"[0:v]{vf}[vout]"] + filt), "-map", "[vout]", "-map", "[aout]",
           "-t", d, "-c:v", "libx264", "-preset", "medium", "-crf", 18, "-c:a", "pcm_s16le", "-ar", 48000, v)
        parts.append((v, d))
    return parts


# ---------- 3. cards ----------
CARDS = [("s1", 8.0, "n1"), ("s2", 9.5, "n2"), ("s3", 10.5, "n3"), ("s4", 10.0, "n4")]


TEMPO = 1.24


def prep_narration():
    """Trim silences, speed up slightly; return card durations fitted to the narration."""
    global CARDS
    fitted = []
    for scene, d, nar in CARDS:
        src, dst = V / f"{nar}.wav", TMP / f"{nar}_fast.wav"
        sh("ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af",
           f"silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse,atempo={TEMPO}",
           "-ar", 48000, dst)
        fitted.append((scene, round(max(d, dur(dst) + 0.9), 2), nar))
    CARDS = fitted


def record_cards(cost_label):
    from playwright.sync_api import sync_playwright
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        for scene, d, _ in CARDS:
            ctx = b.new_context(viewport={"width": 1920, "height": 1080}, record_video_dir=str(TMP / "cards"),
                                record_video_size={"width": 1920, "height": 1080})
            pg = ctx.new_page()
            pg.goto((HERE / "cards.html").as_uri() + f"?s={scene}&cost={cost_label}")
            pg.wait_for_timeout(int(d * 1000) + 600)
            vid = pg.video.path()
            ctx.close()
            out[scene] = Path(vid)
        b.close()
    parts = []
    for scene, d, nar in CARDS:
        v = TMP / f"card_{scene}.mp4"
        narr = TMP / f"{nar}_fast.wav" if not NO_NARR else TMP / "__no_narration__.wav"
        if narr.exists():
            nd = dur(narr)
            sh("ffmpeg", "-y", "-loglevel", "error", "-ss", 0.35, "-t", d, "-i", out[scene], "-i", narr,
               "-filter_complex", f"[0:v]fps={FPS},format=yuv420p[v];[1]aresample=48000,adelay=500|500,apad=whole_dur={d}[a]",
               "-map", "[v]", "-map", "[a]", "-t", d, "-c:v", "libx264", "-crf", 18, "-c:a", "pcm_s16le", "-ar", 48000, v)
            if nd + 0.6 > d:
                print(f"warning: narration {nar} is {nd:.1f}s, card {scene} is {d}s", flush=True)
        else:
            sh("ffmpeg", "-y", "-loglevel", "error", "-ss", 0.35, "-t", d, "-i", out[scene], "-f", "lavfi", "-t", d,
               "-i", "anullsrc=r=48000:cl=mono", "-vf", f"fps={FPS},format=yuv420p", "-t", d, "-c:v", "libx264",
               "-crf", 18, "-c:a", "pcm_s16le", v)
        parts.append((v, d))
    return parts


# ---------- 4. captions (English, burned in) ----------
CAPS_RUN = [  # run-time start, end, speaker, text
    (3.1, 11.2, "Field officer", "Hello. Ramesh and Sunita aren't coming today. Ramesh from Tech Park, Sunita from the Mall."),
    (13.0, 14.3, "Post Cover", "Ramesh and Sunita are both absent, right?"),
    (14.0, 15.9, "Field officer, cutting in", "Yes, right. Fix the roster."),
    (18.0, 21.6, "Post Cover", "No woman guard can legally take the Mall post right now."),
    (21.6, 24.5, "Post Cover", "We'd have to call Farah or Pooja, or leave the Mall post empty."),
    (24.5, 26.9, "Field officer, cutting in", "Wait, wait. Go with Farah."),
    (27.6, 31.0, "", "Ops head approves 4 h over the weekly cap, Rs 4,748"),
    (31.5, 34.8, "Post Cover", "Approved. Calling Dinesh and Farah now."),
    (35.9, 40.2, "Post Cover, calling Dinesh in Kannada", "Hello Dinesh, calling for Nandi Security. Fire control room, Whitefield Tech Park,"),
    (40.2, 43.0, "Post Cover, calling Dinesh in Kannada", "8 AM to 8 PM. Overtime, at double wages. Can you take it?"),
    (52.0, 55.6, "Dinesh", "Yes sir, I'll come. I'll be there by 9:30."),
    (57.5, 61.0, "Post Cover, to the officer", "Dinesh accepted. He'll reach by nine thirty."),
    (67.3, 69.1, "Farah, in Hindi", "Yes, okay. I'll reach by 9."),
    (70.6, 74.5, "Post Cover, to the officer", "Farah accepted too. She'll be there by nine."),
    (77.3, 80.4, "Field officer", "Commit it. Thank you."),
    (81.8, 86.8, "Post Cover", "Done. Site leads got an SMS. Say undo within a minute if you need to."),
]


from take5 import CAPS_RUN  # noqa: E402,F811


def ass_time(t):
    h, m = int(t // 3600), int(t % 3600 // 60)
    return f"{h}:{m:02d}:{t % 60:05.2f}"


def captions(run_start):
    lines = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             "Style: Cap,IBM Plex Sans,44,&H00FFFFFF,&H00FFFFFF,&H00000000,&HC0161718,0,0,0,0,100,100,0,0,3,18,0,2,160,160,70,1",
             "Style: Who,IBM Plex Mono Medium,26,&H00B8BBC0,&H00FFFFFF,&H00000000,&HC0161718,0,0,0,0,100,100,1,0,3,14,0,2,160,160,150,1",
             "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    # map run time -> output time
    t_out = run_start
    mapping = []
    for a, b, *_ in SEGS:
        mapping.append((a, b, t_out)); t_out += b - a
    for s, e, who, text in CAPS_RUN:
        for a, b, o in mapping:
            if s < b and e > a:
                cs, ce = max(s, a) - a + o, min(e, b) - a + o
                if ce - cs < 0.6:
                    continue
                lines.append(f"Dialogue: 0,{ass_time(cs)},{ass_time(ce)},Cap,,0,0,0,,{text}")
                if who:
                    lines.append(f"Dialogue: 0,{ass_time(cs)},{ass_time(ce)},Who,,0,0,0,,{who.upper()}")
    p = OUT / "captions.ass"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def main():
    cost = sys.argv[1] if len(sys.argv) > 1 else "Rs 15"
    officer_track()
    if not NO_NARR:
        prep_narration()
    print("cards", CARDS, flush=True)
    run_parts = cut_run()
    card_parts = record_cards(cost)
    order = [card_parts[0], card_parts[1], *run_parts, card_parts[2], card_parts[3]]
    run_start = card_parts[0][1] + card_parts[1][1]
    lst = TMP / "list.txt"
    lst.write_text("\n".join(f"file '{p.as_posix()}'" for p, _ in order), encoding="utf-8")
    sh("ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", 0, "-i", lst, "-c:v", "copy", "-c:a", "pcm_s16le", TMP / "joined.mkv")
    cap = captions(run_start)
    fontdir = (HERE / "fonts").as_posix().replace(":", "\\:")
    capf = cap.as_posix().replace(":", "\\:")
    sh("ffmpeg", "-y", "-loglevel", "error", "-i", TMP / "joined.mkv",
       "-vf", f"subtitles='{capf}':fontsdir='{fontdir}'",
       "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:v", "libx264", "-preset", "slow", "-crf", 19, "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-b:a", "160k", "-ar", 48000, "-movflags", "+faststart", OUT / OUTNAME)
    print("video", OUT / OUTNAME, round(dur(OUT / OUTNAME), 2), "s")


if __name__ == "__main__":
    main()

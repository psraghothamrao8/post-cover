"""Print speech intervals of each stem of the recorded run (energy-based), to place cuts and captions."""
import array, json, math, wave
from pathlib import Path

RUN = Path(__file__).resolve().parents[1] / "run"


def intervals(path, thr, min_gap=0.45):
    with wave.open(str(path)) as w:
        sr = w.getframerate(); a = array.array("h", w.readframes(w.getnframes()))
    hop = sr // 20
    on, out, start, last = False, [], 0, 0
    for i in range(0, len(a) - hop, hop):
        seg = a[i:i + hop]
        r = math.sqrt(sum(x * x for x in seg[::4]) / (len(seg) / 4))
        t = i / sr
        if r > thr:
            if not on:
                start, on = t, True
            last = t
        elif on and t - last > min_gap:
            out.append((round(start, 2), round(last + 0.05, 2))); on = False
    if on:
        out.append((round(start, 2), round(last, 2)))
    return out


for name, thr in (("agent.wav", 300), ("calls.wav", 300), ("guards_in.wav", 600)):
    print(name, intervals(RUN / name, thr))
tl = json.loads((RUN / "timeline.json").read_text(encoding="utf-8"))
print("says", [(e["line"], e["t"]) for e in tl["log"] if e["type"] == "say"], "offset", tl["t_video_offset"])

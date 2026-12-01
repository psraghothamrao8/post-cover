import json, sys
from pathlib import Path
d = json.loads((Path(__file__).parent / "run" / "timeline.json").read_text(encoding="utf-8"))
cur, buf, t = None, "", 0
def flush():
    if cur:
        print(f"{t:6.1f} {cur[0]}:{cur[1]}: {buf}")
for e in d["log"]:
    if e["type"] == "transcript":
        k = (e["who"], e["role"])
        if k != cur:
            flush(); cur, buf, t = k, "", e["t"]
        buf += e["text"]
    elif e["type"] in ("say", "tool_call", "interrupted", "approve_click", "ring"):
        flush(); cur, buf = None, ""
        print(f"{e['t']:6.1f} >> {e['type']} {e.get('line', '')}{e.get('name', '')} {json.dumps(e.get('args', ''), ensure_ascii=False)[:140]}")
flush()

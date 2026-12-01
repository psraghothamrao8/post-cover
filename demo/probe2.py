"""Probe: does the model hear a short line spoken while it is talking, and a line after silence?"""
import asyncio, json, sys, time, array
import websockets
sys.path.insert(0, __file__.rsplit("\\", 1)[0])
from record import load16, BED, FRAME

GAIN = float(sys.argv[1]) if len(sys.argv) > 1 else 0.0
PLAN = [(1.0, "officer_1"), (17.0, "officer_2"), (24.0, "officer_3"), (45.0, "officer_4")]


async def main():
    lines = {k: load16(f"{k}.wav") for _, k in PLAN}
    t0 = time.time()

    async def ui():
        async with websockets.connect("ws://127.0.0.1:8765/ws/ui", max_size=None) as ws:
            async for raw in ws:
                e = json.loads(raw)
                if e.get("who") == "officer" and e["type"] in ("transcript", "tool_call", "interrupted", "turn_complete"):
                    print(f"{time.time()-t0:6.1f} {e['type']} {e.get('role','')} {e.get('text', e.get('name',''))}", flush=True)

    async with websockets.connect("ws://127.0.0.1:8765/ws/officer", max_size=None) as ws:
        ut = asyncio.create_task(ui())
        rt = asyncio.create_task(drain(ws))
        pos = 0
        active = []
        while time.time() - t0 < 60:
            now = time.time() - t0
            for st, k in PLAN:
                if st <= now < st + 0.04:
                    active.append([lines[k], 0]); print(f"{now:6.1f} SAY {k}", flush=True)
            out = array.array("h", [int(BED[(pos + j) % len(BED)] * GAIN) for j in range(FRAME)])
            for a in active:
                seg = a[0][a[1]:a[1] + FRAME]
                for j, s in enumerate(seg):
                    out[j] = max(-32768, min(32767, out[j] + s))
                a[1] += FRAME
            active = [a for a in active if a[1] < len(a[0])]
            pos += FRAME
            await ws.send(out.tobytes())
            await asyncio.sleep(max(0, (pos / 16000) - (time.time() - t0)))
        ut.cancel(); rt.cancel()


async def drain(ws):
    async for m in ws:
        pass

asyncio.run(main())

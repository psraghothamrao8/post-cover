"""Smoke test of the live officer session using typed turns (no microphone needed)."""
import asyncio, json, sys, time
import websockets

BASE = "ws://127.0.0.1:8765"
TURNS = sys.argv[1:] or ["Ramesh aur Sunita aaj nahi aa rahe.", "Haan sahi hai.", "Farah wala option karo.", "Commit kar do."]


approved = set()
GUARD_REPLY = {"Farah": "Haan theek hai, main nau baje tak pahunch jaungi.", "Pooja": "Nahi, aaj nahi ho payega, beta bimaar hai."}


async def approve_later(aid):
    await asyncio.sleep(3)
    import urllib.request
    urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:8765/api/approve/{aid}?approve=true", method="POST"))
    print(f"  (ops head approved #{aid})", flush=True)


async def guard_answers(call):
    """Plays the guard on the phone with typed lines."""
    reply = GUARD_REPLY.get(call["name"], "Haan, aa jaunga, saade nau tak.")
    async with websockets.connect(f"{BASE}/ws/call/{call['id']}", max_size=None) as ws:
        async def drain(s):
            end = time.time() + s
            while time.time() < end:
                try:
                    await asyncio.wait_for(ws.recv(), 0.5)
                except asyncio.TimeoutError:
                    pass
        await drain(7)
        await ws.send(json.dumps({"type": "text", "text": reply}))
        await drain(9)
        await ws.send(json.dumps({"type": "text", "text": "Theek hai, bye."}))
        await drain(5)


async def ui_listener(stop):
    async with websockets.connect(BASE + "/ws/ui", max_size=None) as ws:
        while not stop.is_set():
            try:
                e = json.loads(await asyncio.wait_for(ws.recv(), 1))
            except asyncio.TimeoutError:
                continue
            t = e.get("type")
            if t == "state":
                for a in e["state"]["approvals"]:
                    if a["status"] == "pending" and a["id"] not in approved:
                        approved.add(a["id"])
                        asyncio.create_task(approve_later(a["id"]))
                continue
            if t == "ring":
                asyncio.create_task(guard_answers(e["call"]))
            if t == "transcript":
                print(f"  [{e['who']}:{e['role']}] {e['text']}", flush=True)
            elif t in ("tool_call", "tool_result"):
                r = e.get("result")
                print(f"  <{t} {e['name']} {e.get('ms', '')} {e.get('scheduling', '')}> {json.dumps(r)[:300] if r else json.dumps(e.get('args'))}", flush=True)
            elif t in ("latency", "session", "interrupted", "error", "go_away"):
                print(f"  ({t}) {json.dumps(e)[:200]}", flush=True)


async def main():
    stop = asyncio.Event()
    lt = asyncio.create_task(ui_listener(stop))
    async with websockets.connect(BASE + "/ws/officer", max_size=None) as ws:
        audio = 0

        async def drain(seconds):
            nonlocal audio
            end = time.time() + seconds
            while time.time() < end:
                try:
                    m = await asyncio.wait_for(ws.recv(), 0.5)
                    if isinstance(m, bytes):
                        audio += len(m)
                    else:
                        print("  officer-ws:", m[:200])
                except asyncio.TimeoutError:
                    pass
        await drain(2)
        for t in TURNS:
            print(f">>> {t}", flush=True)
            await ws.send(json.dumps({"type": "text", "text": t}))
            await drain(14)
        print("audio bytes received:", audio)
    stop.set()
    await lt


asyncio.run(main())

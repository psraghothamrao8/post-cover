"""Record a real, unscripted-agent demo run.

The officer and the two relief guards are played from pre-synthesized voice files (demo/voices) mixed
with traffic noise and streamed in real time to the same WebSockets a phone would use. Everything the
agent says, every tool call and every solver result is produced live by Gemini Live and the engine.

Outputs (demo/run/): ui.webm (screen), tracks.json (timed audio), officer_in.wav, agent.wav, calls.wav
"""
from __future__ import annotations

import array, asyncio, json, math, time, urllib.request, wave
from pathlib import Path

import websockets
from playwright.async_api import async_playwright

BASE = "127.0.0.1:8765"
D = Path(__file__).parent
V = D / "voices"
RUN = D / "run"
RUN.mkdir(exist_ok=True)
FRAME = 640  # 40 ms at 16 kHz


def load16(name):
    with wave.open(str(V / name)) as w:
        sr, data = w.getframerate(), w.readframes(w.getnframes())
    a = array.array("h", data)
    if sr != 16000:  # naive resample (TTS gives 24 kHz)
        ratio = sr / 16000
        a = array.array("h", (a[int(i * ratio)] for i in range(int(len(a) / ratio))))
    return a


BED = load16("bed_ns.wav")   # traffic after phone-style noise suppression (see demo/README)
HORN = load16("horn.wav")


class Source:
    """Real-time 16 kHz stream: noise bed plus queued speech lines."""

    def __init__(self, bed_gain):
        self.bed_gain, self.pos, self.queue, self.cur, self.cur_pos = bed_gain, 0, [], None, 0
        self.done_evt = asyncio.Event()
        self.recorded = array.array("h")

    def say(self, samples):
        self.queue.append(samples)
        self.done_evt.clear()

    def frame(self):
        out = array.array("h", [0] * FRAME)
        for i in range(FRAME):
            out[i] = int(BED[(self.pos + i) % len(BED)] * self.bed_gain)
        self.pos += FRAME
        if self.cur is None and self.queue:
            self.cur, self.cur_pos = self.queue.pop(0), 0
        if self.cur is not None:
            seg = self.cur[self.cur_pos:self.cur_pos + FRAME]
            for i, s in enumerate(seg):
                out[i] = max(-32768, min(32767, out[i] + s))
            self.cur_pos += FRAME
            if self.cur_pos >= len(self.cur):
                self.cur = None
                if not self.queue:
                    self.done_evt.set()
        self.recorded.extend(out)
        return out.tobytes()

    @property
    def speaking(self):
        return self.cur is not None or bool(self.queue)


class Track:
    """Agent audio placed on a real-time timeline (24 kHz) the way a phone would play it."""

    def __init__(self, t0):
        self.t0, self.segments, self.playhead = t0, [], 0.0

    def add(self, pcm):
        now = time.perf_counter() - self.t0
        start = max(now, self.playhead)
        self.segments.append([start, pcm])
        self.playhead = start + len(pcm) / 48000

    def cut(self):
        now = time.perf_counter() - self.t0
        kept = []
        for st, pcm in self.segments:
            if st >= now:
                continue
            end = st + len(pcm) / 48000
            if end > now:
                pcm = pcm[: int((now - st) * 48000) // 2 * 2]
            kept.append([st, pcm])
        self.segments, self.playhead = kept, now

    def busy(self):
        return self.playhead > time.perf_counter() - self.t0


def write_wav(path, sr, segments, total):
    n = int(total * sr) + sr
    buf = array.array("h", [0] * n)
    for st, pcm in segments:
        a = array.array("h", pcm)
        o = int(st * sr)
        for i, s in enumerate(a):
            if o + i < n:
                buf[o + i] = max(-32768, min(32767, buf[o + i] + s))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(buf.tobytes())


async def main():
    urllib.request.urlopen(urllib.request.Request(f"http://{BASE}/api/reset", method="POST"))
    log = []
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        ctx = await browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1,
                                        record_video_dir=str(RUN), record_video_size={"width": 1920, "height": 1080})
        tv = time.perf_counter()
        page = await ctx.new_page()
        await page.goto(f"http://{BASE}/")
        await page.wait_for_timeout(1500)
        t0 = time.perf_counter()
        T = lambda: round(time.perf_counter() - t0, 2)
        agent = Track(t0)
        calls_track = Track(t0)
        officer_src = Source(bed_gain=1.0)
        ev = {"turns": 0, "tools": [], "interrupted": 0, "calls_done": 0, "commit": False, "rings": 0}
        turn_evt = asyncio.Event()
        rings = asyncio.Queue()
        guard_in = []

        async def ui():
            async with websockets.connect(f"ws://{BASE}/ws/ui", max_size=None) as ws:
                async for raw in ws:
                    e = json.loads(raw)
                    t = e.get("type")
                    if t == "state":
                        continue
                    if t in ("tool_call", "tool_result", "turn_complete", "interrupted", "ring"):
                        print(f"{T():7.2f} {e.get('who')} {t} {e.get('name', '')} {e.get('scheduling') or ''}", flush=True)
                    if t in ("tool_call", "tool_result", "transcript", "turn_complete", "interrupted", "latency", "ring"):
                        log.append({"t": T(), **{k: v for k, v in e.items() if k not in ("state",)}})
                    if e.get("who") == "officer":
                        if t == "turn_complete":
                            ev["turns"] += 1
                            turn_evt.set()
                        if t == "interrupted":
                            agent.cut(); ev["interrupted"] += 1
                        if t == "tool_result":
                            ev["tools"].append(e["name"])
                            if e["name"] == "commit_roster":
                                ev["commit"] = True
                    if t == "ring":
                        ev["rings"] += 1
                        await rings.put(e["call"])

        async def officer():
            async with websockets.connect(f"ws://{BASE}/ws/officer", max_size=None) as ws:
                async def pump():
                    nxt = time.perf_counter()
                    while True:
                        await ws.send(officer_src.frame())
                        nxt += 0.04
                        await asyncio.sleep(max(0, nxt - time.perf_counter()))

                async def recv():
                    async for m in ws:
                        if isinstance(m, bytes):
                            agent.add(m)
                await asyncio.gather(pump(), recv())

        async def wait_turn_after(pred, extra=0.6, timeout=60):
            end = time.perf_counter() + timeout
            n0 = len(agent.segments)
            while time.perf_counter() < end:
                if pred() and len(agent.segments) > n0 and not agent.busy():
                    await asyncio.sleep(extra)
                    return True
                await asyncio.sleep(0.1)
            return False

        async def guard_calls():
            voices = {"Farah": ("farah_1.wav", "farah_2.wav"), "Dinesh": ("dinesh_1.wav", "dinesh_2.wav")}
            while True:
                call = await rings.get()
                lines = voices.get(call["name"], ("farah_1.wav", "farah_2.wav"))
                await asyncio.sleep(2.5)  # it rings
                src = Source(bed_gain=0.0)
                track_turns = {"n": 0}
                g_start = time.perf_counter() - t0
                ctrack = Track(t0)
                async with websockets.connect(f"ws://{BASE}/ws/call/{call['id']}", max_size=None) as ws:
                    async def pump():
                        nxt = time.perf_counter()
                        while True:
                            await ws.send(src.frame())
                            nxt += 0.04
                            await asyncio.sleep(max(0, nxt - time.perf_counter()))

                    async def recv():
                        async for m in ws:
                            if isinstance(m, bytes):
                                calls_track.add(m)
                                ctrack.add(m)
                            else:
                                e = json.loads(m)
                                if e.get("type") == "turn_complete":
                                    track_turns["n"] += 1

                    pt, rt = asyncio.create_task(pump()), asyncio.create_task(recv())
                    seen = 0
                    for i, ln in enumerate(lines):
                        end = time.perf_counter() + 25
                        while time.perf_counter() < end and not (len(ctrack.segments) > seen and not ctrack.busy() and time.perf_counter() - t0 > ctrack.playhead + 0.5):
                            await asyncio.sleep(0.1)
                        src.say(load16(ln))
                        await src.done_evt.wait()
                        seen = len(ctrack.segments)
                        await asyncio.sleep(1.5)
                    end = time.perf_counter() + 8
                    while time.perf_counter() < end and calls_track.busy():
                        await asyncio.sleep(0.2)
                    await asyncio.sleep(1.0)
                    pt.cancel(); rt.cancel()
                guard_in.append([g_start, src.recorded.tobytes()])
                ev["calls_done"] += 1
                log.append({"t": T(), "type": "call_audio", "name": call["name"], "in": src.recorded.tobytes().hex()[:0]})

        async def approver():
            while True:
                btn = page.locator("button.yes")
                if await btn.count():
                    await page.wait_for_timeout(1800)
                    await btn.first.hover()
                    await page.wait_for_timeout(400)
                    await btn.first.click()
                    log.append({"t": T(), "type": "approve_click"})
                    await page.wait_for_timeout(1500)
                await asyncio.sleep(0.3)

        async def script():
            await asyncio.sleep(2.0)
            officer_src.say(load16("officer_1_ns.wav")); log.append({"t": T(), "type": "say", "line": "officer_1"})
            await wait_turn_after(lambda: "report_absence" in ev["tools"] and ev["turns"] >= 1, extra=0.7)
            officer_src.say(load16("officer_2_ns.wav")); log.append({"t": T(), "type": "say", "line": "officer_2"})
            # wait for the options to be spoken, then cut in
            end = time.perf_counter() + 40
            while time.perf_counter() < end and not ("repair_roster" in ev["tools"] and agent.busy()):
                await asyncio.sleep(0.1)
            await asyncio.sleep(6.0)
            officer_src.say(load16("officer_3_ns.wav")); log.append({"t": T(), "type": "say", "line": "officer_3"})
            await wait_turn_after(lambda: ev["calls_done"] >= 1 and ev["calls_done"] >= ev["rings"] and rings.empty(), extra=1.0, timeout=150)
            officer_src.say(load16("officer_4_ns.wav")); log.append({"t": T(), "type": "say", "line": "officer_4"})
            end = time.perf_counter() + 40
            while time.perf_counter() < end and not ev["commit"]:
                await asyncio.sleep(0.2)
            await wait_turn_after(lambda: True, extra=3.0)

        tasks = [asyncio.create_task(c()) for c in (ui, officer, guard_calls, approver)]
        await asyncio.sleep(0.8)
        try:
            await asyncio.wait_for(script(), timeout=300)
        except asyncio.TimeoutError:
            print("script timed out; saving what we have", ev, flush=True)
        finally:
            total = T()
            for t in tasks:
                t.cancel()
            await page.wait_for_timeout(500)
            await ctx.close()
            await browser.close()
    vid = sorted(RUN.glob("*.webm"), key=lambda p: p.stat().st_mtime)[-1]
    vid.replace(RUN / "ui.webm")
    write_wav(RUN / "agent.wav", 24000, agent.segments, total)
    write_wav(RUN / "calls.wav", 24000, calls_track.segments, total)
    with wave.open(str(RUN / "officer_in.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(officer_src.recorded.tobytes())
    write_wav(RUN / "guards_in.wav", 16000, guard_in, total)
    (RUN / "timeline.json").write_text(json.dumps({"t_video_offset": round(t0 - tv, 3), "total": total, "log": log}, indent=1, ensure_ascii=False), encoding="utf-8")
    print("done", total, "s", "interruptions", ev["interrupted"], "calls", ev["calls_done"], "commit", ev["commit"])


if __name__ == "__main__":
    asyncio.run(main())





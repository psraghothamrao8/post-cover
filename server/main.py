"""Post Cover server: relief desk state, Gemini Live relays for the officer and for outbound guard calls."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from engine.desk import Desk, LANG_NAME
from engine.scenario import hourly_wage
from .live import LiveSession, fn, MODEL
from . import prompts

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
app = FastAPI(title="Post Cover")
app.mount("/static", StaticFiles(directory=WEB), name="static")


class Hub:
    def __init__(self):
        self.desk = Desk()
        self.ui: set[WebSocket] = set()
        self.call_waiters: dict[int, asyncio.Future] = {}
        self.approval_waiters: dict[int, asyncio.Future] = {}
        self.call_pages: dict[int, asyncio.Event] = {}
        self.metrics = {"latency": [], "solve_ms": [], "started": time.time()}
        self.sessions = []

    async def cost(self):
        i = sum(s.usage["in_audio_s"] for s in self.sessions)
        o = sum(s.usage["out_audio_s"] for s in self.sessions)
        await self.broadcast({"type": "cost", "in_s": round(i, 1), "out_s": round(o, 1)})

    async def broadcast(self, msg: dict):
        data = json.dumps(msg, default=str)
        for ws in list(self.ui):
            try:
                await ws.send_text(data)
            except Exception:
                self.ui.discard(ws)

    async def push_state(self):
        await self.broadcast({"type": "state", "state": self.desk.snapshot(), "metrics": self.metrics})


hub = Hub()

OFFICER_TOOLS = [
    fn("report_absence", "Record guards who will not come today, as named by the officer. Returns a read-back to confirm.",
       {"names": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "first names as heard"}}),
    fn("clear_absence", "Undo an absence report for one guard (the officer says the guard is coming after all).",
       {"name": {"type": "STRING"}}),
    fn("repair_roster", "Run the roster solver for today with the current absences. Returns either the changes or, if no legal roster exists, why and priced options."),
    fn("choose_option", "Apply the option the officer chose after a no-legal-roster explanation.",
       {"option_id": {"type": "INTEGER"}}),
    fn("request_approval", "Ask the ops head to approve an exception (overtime beyond cap, travel). Returns when they decide.",
       {"reason": {"type": "STRING"}, "amount_inr": {"type": "INTEGER"}}),
    fn("call_guard", "Phone a guard in their own language and ask them to take the post assigned in the current plan. Returns when the call ends.",
       {"name": {"type": "STRING"}}),
    fn("commit_roster", "Commit the repaired roster and notify site leads by SMS. Only after the officer confirms."),
    fn("undo", "Reverse the last commit."),
]

GUARD_TOOLS = [
    fn("record_answer", "Record the guard's answer. Call exactly once before ending the call.",
       {"accept": {"type": "BOOLEAN"}, "earliest_time": {"type": "STRING", "description": "e.g. 09:10, empty if declined"},
        "reason": {"type": "STRING", "description": "short reason if declined, else empty"}},
       required=["accept"], blocking=True),
]


async def officer_tool(name: str, args: dict):
    d = hub.desk
    sched = "WHEN_IDLE"
    if name == "report_absence":
        res = d.report_absence(args.get("names", []))
    elif name == "clear_absence":
        res = d.clear_absence(args.get("name", ""))
    elif name == "repair_roster":
        res = await asyncio.to_thread(d.repair_roster)
        hub.metrics["solve_ms"].append(d.last_solve_ms)
    elif name == "choose_option":
        res = d.choose_option(args.get("option_id", 0))
    elif name == "request_approval":
        aid = d.request_approval(args.get("reason", ""), int(args.get("amount_inr", 0)))
        fut = asyncio.get_running_loop().create_future()
        hub.approval_waiters[aid] = fut
        await hub.push_state()
        try:
            a = await asyncio.wait_for(fut, timeout=240)
            res = {"approval": a["status"], "by": a.get("by")}
            sched = "WHEN_IDLE" if a["status"] == "approved" else "INTERRUPT"
        except asyncio.TimeoutError:
            res, sched = {"approval": "no response yet"}, "INTERRUPT"
    elif name == "call_guard":
        call = d.start_call(args.get("name", ""))
        if not call:
            res = {"error": "guard not found"}
        elif not call["slot"]:
            res = {"error": f"{call['name']} has no post in the current plan; repair or choose an option first"}
        else:
            fut = asyncio.get_running_loop().create_future()
            hub.call_waiters[call["id"]] = fut
            await hub.push_state()
            await hub.broadcast({"type": "ring", "call": call})
            try:
                c = await asyncio.wait_for(fut, timeout=180)
                res = {"guard": c["name"], "status": c["status"], "earliest_time": c.get("earliest"), "reason": c.get("reason")}
                sched = "WHEN_IDLE" if c["status"] == "accepted" else "INTERRUPT"
            except asyncio.TimeoutError:
                d.call_result(call["id"], False, reason="no answer")
                res, sched = {"guard": call["name"], "status": "no answer"}, "INTERRUPT"
    elif name == "commit_roster":
        res = d.commit()
    elif name == "undo":
        res = d.undo()
    else:
        res = {"error": f"unknown tool {name}"}
    await hub.push_state()
    return res, sched


@app.get("/")
async def index():
    return FileResponse(WEB / "index.html")


@app.get("/call")
async def call_page():
    return FileResponse(WEB / "call.html")


@app.get("/api/state")
async def state():
    return JSONResponse(json.loads(json.dumps({"state": hub.desk.snapshot(), "metrics": hub.metrics,
                                               "model": MODEL, "live": bool(os.environ.get("GEMINI_API_KEY"))}, default=str)))


@app.post("/api/reset")
async def reset():
    hub.desk = Desk()
    hub.metrics = {"latency": [], "solve_ms": [], "started": time.time()}
    hub.sessions = []
    await hub.push_state()
    return {"ok": True}


@app.post("/api/approve/{aid}")
async def approve(aid: int, approve: bool = True):
    a = hub.desk.resolve_approval(aid, approve)
    fut = hub.approval_waiters.pop(aid, None)
    if a and fut and not fut.done():
        fut.set_result(a)
    await hub.push_state()
    return {"ok": bool(a)}


@app.post("/api/tool/{name}")
async def run_tool(name: str, args: dict | None = None):
    """Drive the same tools without voice (tests, keyboard fallback, benchmark scripts)."""
    res, sched = await officer_tool(name, args or {})
    return {"result": res, "scheduling": sched}


@app.websocket("/ws/ui")
async def ws_ui(ws: WebSocket):
    await ws.accept()
    hub.ui.add(ws)
    await ws.send_text(json.dumps({"type": "state", "state": hub.desk.snapshot(), "metrics": hub.metrics,
                                   "model": MODEL, "live": bool(os.environ.get("GEMINI_API_KEY"))}, default=str))
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        hub.ui.discard(ws)


import array, math


def _rms(pcm: bytes) -> float:
    a = array.array("h", pcm[: len(pcm) // 2 * 2])
    return math.sqrt(sum(x * x for x in a[::4]) / max(1, len(a) // 4)) / 32768 if a else 0.0


_last_level: dict[str, float] = {}


async def level(who: str, role: str, pcm: bytes):
    k = who + role
    now = time.time()
    if now - _last_level.get(k, 0) >= 0.08:
        _last_level[k] = now
        await hub.broadcast({"type": "level", "who": who, "role": role, "rms": round(_rms(pcm), 4)})


async def _relay(ws: WebSocket, session: LiveSession):
    """Browser mic (binary PCM16 16 kHz) -> Gemini; Gemini audio -> browser (binary PCM16 24 kHz)."""
    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("bytes"):
                await session.send_audio(msg["bytes"])
                await level(session.label, "user", msg["bytes"])
            elif msg.get("text"):
                data = json.loads(msg["text"])
                if data.get("type") == "text":
                    await session.send_text(data["text"])
    except WebSocketDisconnect:
        pass
    finally:
        await session.close()


@app.websocket("/ws/officer")
async def ws_officer(ws: WebSocket):
    await ws.accept()
    d = hub.desk

    async def on_event(e):
        if e["type"] == "latency":
            hub.metrics["latency"].append(e["ms"])
        await hub.broadcast(e)
        if e["type"] == "turn_complete":
            await hub.cost()

    async def on_audio(pcm):
        await ws.send_bytes(pcm)
        await level("officer", "agent", pcm)

    vocab = [g.name for g in d.scn.guards] + [s.name for s in d.scn.sites] + ["Post Cover", "frisking", "overtime"]
    system = prompts.OFFICER_SYSTEM.format(agency=d.scn.agency, weekday=d.scn.weekday, date=d.scn.date)
    session = LiveSession(system, OFFICER_TOOLS, on_event, on_audio, officer_tool, voice="Kore", vocabulary=vocab)
    hub.sessions.append(session)
    try:
        await session.connect()
    except Exception as e:
        await ws.send_text(json.dumps({"type": "error", "error": str(e)}))
        await ws.close()
        return
    await _relay(ws, session)


@app.websocket("/ws/call/{cid}")
async def ws_call(ws: WebSocket, cid: int):
    await ws.accept()
    d = hub.desk
    call = d.calls.get(cid)
    if not call:
        await ws.send_text(json.dumps({"type": "error", "error": "no such call"}))
        await ws.close()
        return
    g = d.gby[call["guard"]]
    r = d.scn.rules
    over = g.hours_week + r["shift_hours"] - r["regular_week_hours"]
    pay_note = (f"This shift is overtime for {g.name} this week, paid at double wages."
                if over > 0 else "This is a regular shift at the normal wage.")

    async def on_event(e):
        await hub.broadcast(dict(e, call=cid))
        if e["type"] == "turn_complete":
            await hub.cost()
        if e["type"] in ("transcript",):
            await ws.send_text(json.dumps(e))

    async def on_audio(pcm):
        await ws.send_bytes(pcm)

    async def guard_tool(name, args):
        if name == "record_answer":
            c = d.call_result(cid, bool(args.get("accept")), args.get("earliest_time") or None, args.get("reason") or None)
            fut = hub.call_waiters.pop(cid, None)
            if fut and not fut.done():
                fut.set_result(c)
            await hub.push_state()
            return {"recorded": True}, None
        return {"error": "unknown tool"}, None

    system = prompts.GUARD_SYSTEM.format(agency=d.scn.agency, name=g.name, lang_name=LANG_NAME[g.lang],
                                         slot_text=call["slot_text"], pay_note=pay_note)
    voice = "Puck"
    session = LiveSession(system, GUARD_TOOLS, on_event, on_audio, guard_tool, voice=voice,
                          vocabulary=[g.name, "Post Cover"], label=f"call:{g.name}")
    hub.sessions.append(session)
    try:
        await session.connect()
    except Exception as e:
        await ws.send_text(json.dumps({"type": "error", "error": str(e)}))
        await ws.close()
        return
    call["status"] = "connected"
    await hub.push_state()
    await session.send_text(prompts.GUARD_OPEN.format(name=g.name))
    await _relay(ws, session)


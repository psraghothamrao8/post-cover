"""Thin raw-WebSocket client for the Gemini Live API (server to server, key never reaches the browser)."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from typing import Awaitable, Callable

import websockets

MODEL = os.environ.get("POSTCOVER_MODEL", "gemini-3.8-live")
URL = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={key}"

ToolHandler = Callable[[str, dict], Awaitable[tuple[dict, str]]]   # -> (result, scheduling)


def fn(name, description, props=None, required=None, blocking=False):
    d = {"name": name, "description": description}
    if props:
        d["parameters"] = {"type": "OBJECT", "properties": props, "required": required or list(props)}
    if not blocking:
        d["behavior"] = "NON_BLOCKING"
    return d


class LiveSession:
    def __init__(self, system: str, tools: list[dict], on_event: Callable[[dict], Awaitable[None]],
                 on_audio: Callable[[bytes], Awaitable[None]], handler: ToolHandler, voice: str = "Kore",
                 vocabulary: list[str] | None = None, label: str = "officer"):
        self.system, self.tools, self.on_event, self.on_audio, self.handler = system, tools, on_event, on_audio, handler
        self.voice, self.vocab, self.label = voice, vocabulary or [], label
        self.ws = None
        self.closed = asyncio.Event()
        self._activity_end = None
        self._first_audio_sent = False
        self.usage = {"in_audio_s": 0.0, "out_audio_s": 0.0}
        self._tasks: set[asyncio.Task] = set()

    async def connect(self):
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        self.ws = await websockets.connect(URL.format(key=key), max_size=None, ping_interval=20)
        transcription = {"customVocabulary": self.vocab} if self.vocab else {}
        setup = {"setup": {
            "model": f"models/{MODEL}",
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": self.voice}}},
            },
            "systemInstruction": {"parts": [{"text": self.system}]},
            "tools": [{"functionDeclarations": self.tools}] if self.tools else [],
            "inputAudioTranscription": transcription,
            "outputAudioTranscription": {},
            "sessionResumption": {},
            "contextWindowCompression": {"slidingWindow": {}},
        }}
        await self.ws.send(json.dumps(setup))
        raw = await self.ws.recv()
        msg = json.loads(raw)
        if "setupComplete" not in msg:
            raise RuntimeError(f"unexpected setup reply: {str(msg)[:300]}")
        t = asyncio.create_task(self._recv_loop())
        self._tasks.add(t)
        await self.on_event({"type": "session", "who": self.label, "status": "connected", "model": MODEL})

    async def send_audio(self, pcm16: bytes):
        if self.ws:
            self.usage["in_audio_s"] += len(pcm16) / 32000
            await self.ws.send(json.dumps({"realtimeInput": {"audio": {
                "data": base64.b64encode(pcm16).decode(), "mimeType": "audio/pcm;rate=16000"}}}))

    async def send_text(self, text: str, turn_complete=True):
        await self.ws.send(json.dumps({"clientContent": {
            "turns": [{"role": "user", "parts": [{"text": text}]}], "turnComplete": turn_complete}}))

    async def _respond(self, fc):
        name, args, cid = fc["name"], fc.get("args", {}), fc["id"]
        await self.on_event({"type": "tool_call", "who": self.label, "name": name, "args": args, "id": cid})
        t0 = time.perf_counter()
        try:
            result, scheduling = await self.handler(name, args)
        except Exception as e:  # never kill the call because a tool failed
            result, scheduling = {"error": str(e)}, "WHEN_IDLE"
        ms = round((time.perf_counter() - t0) * 1000, 1)
        payload = {"result": result}
        if scheduling:
            payload["scheduling"] = scheduling
        if self.ws:
            await self.ws.send(json.dumps({"toolResponse": {"functionResponses": [
                {"id": cid, "name": name, "response": payload}]}}))
        await self.on_event({"type": "tool_result", "who": self.label, "name": name, "id": cid,
                             "ms": ms, "scheduling": scheduling, "result": result})

    async def _recv_loop(self):
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                va = msg.get("voiceActivity")
                if va and va.get("type") == "ACTIVITY_END":
                    self._activity_end = time.perf_counter()
                    self._first_audio_sent = False
                sc = msg.get("serverContent")
                if sc:
                    for part in (sc.get("modelTurn") or {}).get("parts", []):
                        inline = part.get("inlineData")
                        if inline and inline.get("data"):
                            pcm = base64.b64decode(inline["data"])
                            self.usage["out_audio_s"] += len(pcm) / 48000
                            if not self._first_audio_sent and self._activity_end:
                                lat = round((time.perf_counter() - self._activity_end) * 1000)
                                self._first_audio_sent = True
                                await self.on_event({"type": "latency", "who": self.label, "ms": lat})
                            await self.on_audio(pcm)
                    for k in ("inputTranscription", "outputTranscription"):
                        if sc.get(k, {}).get("text"):
                            await self.on_event({"type": "transcript", "who": self.label,
                                                 "role": "user" if k.startswith("input") else "agent",
                                                 "text": sc[k]["text"]})
                    if sc.get("interimInputTranscription", {}).get("text"):
                        await self.on_event({"type": "interim", "who": self.label, "text": sc["interimInputTranscription"]["text"]})
                    if sc.get("interrupted"):
                        await self.on_event({"type": "interrupted", "who": self.label})
                    if sc.get("turnComplete"):
                        await self.on_event({"type": "turn_complete", "who": self.label})
                if "toolCall" in msg:
                    for fc in msg["toolCall"].get("functionCalls", []):
                        t = asyncio.create_task(self._respond(fc))
                        self._tasks.add(t)
                        t.add_done_callback(self._tasks.discard)
                if "toolCallCancellation" in msg:
                    await self.on_event({"type": "tool_cancel", "who": self.label, "ids": msg["toolCallCancellation"].get("ids")})
                if "goAway" in msg:
                    await self.on_event({"type": "go_away", "who": self.label, "detail": msg["goAway"]})
                if "usageMetadata" in msg:
                    await self.on_event({"type": "usage", "who": self.label, "usage": msg["usageMetadata"]})
        except websockets.ConnectionClosed as e:
            await self.on_event({"type": "session", "who": self.label, "status": "closed", "detail": str(e)[:200]})
        finally:
            self.closed.set()

    async def close(self):
        if self.ws:
            await self.ws.close()
        for t in list(self._tasks):
            t.cancel()

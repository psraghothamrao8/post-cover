"""Narration for the title cards of the demo video (Gemini TTS, generateContent API)."""
import base64, json, os, time, urllib.request, urllib.error, wave
from pathlib import Path

OUT = Path(__file__).parent / "voices"
MODEL = os.environ.get("NARRATION_MODEL", "gemini-3.1-flash-tts-preview")
STYLE = "Read this like a calm, warm Indian English narrator of a short documentary, unhurried, with natural pauses: "
LINES = {
    "n1": "Six in the morning, Bengaluru. Two security guards haven't turned up. And a guard can't leave a post until relief arrives.",
    "n2": "So every no-show quietly becomes someone's twenty-four hour shift. The field officer fixes it by phone, holding hour caps, rest rules and women-only posts in his head.",
    "n3": "Across thirty simulated mornings, the phone tree put someone on an illegal shift on twenty-two of them. Post Cover, on none. Every exception was priced, and approved by a person.",
    "n4": "Gemini Live does the talking, in Hinglish, Kannada and Hindi. A solver decides what is legal. This is Post Cover.",
}


def synth(text, path, voice="Sadaltager"):
    body = {"contents": [{"parts": [{"text": STYLE + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"], "Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(req, timeout=180).read())
    pcm = base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)


for k, text in LINES.items():
    p = OUT / f"{k}.wav"
    if p.exists():
        continue
    synth(text, p)
    print(k, p.stat().st_size, flush=True)
    time.sleep(22)

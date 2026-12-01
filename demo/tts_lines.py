"""Synthesize the scripted voices for the recorded demo (officer and two relief guards) with Gemini TTS.

These are the human sides of the conversation. Everything the agent says is generated live by
Gemini Live during the recording. The video credits the synthesized voices.
"""
import base64, json, os, sys, urllib.request, urllib.error
from pathlib import Path

OUT = Path(__file__).parent / "voices"
OUT.mkdir(exist_ok=True)
KEY = os.environ["GEMINI_API_KEY"]
MODEL = "gemini-3.8-flash-tts"

LINES = {
    "officer_1": ("Charon", "a tired male security field officer in Bengaluru speaking Hinglish on his phone while riding a scooter, slightly rushed",
                  "Haan hello. Suno, aaj Ramesh aur Sunita nahi aa rahe hain. Ramesh Tech Park wala, aur Sunita Mall wali."),
    "officer_2": ("Charon", "same officer, quick and practical", "Haan, sahi hai. Roster theek karo."),
    "officer_3": ("Charon", "same officer, cutting in firmly", "Ruko ruko, Farah wala option karo."),
    "officer_4": ("Charon", "same officer, relieved", "Haan, commit kar do. Thank you."),
    "farah_1": ("Aoede", "a female security guard in Bengaluru answering her phone in Hindi, polite", "Haan ji, theek hai. Main nau baje tak pahunch jaungi."),
    "farah_2": ("Aoede", "same guard, warm", "Theek hai, bye."),
    "dinesh_1": ("Orus", "a male security guard in Bengaluru answering his phone in Kannada, friendly", "Houdu sir, bartini. Ombattu-moovattakke alli irtini."),
    "dinesh_2": ("Orus", "same guard", "Sari sir, bye."),
}


def tts(voice, style, text, path):
    body = {
        "model": MODEL,
        "input": [{"type": "user_input", "content": [{"type": "text", "text": text,
                    "annotations": [{"type": "speech_metadata", "style": style}]}]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/interactions",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"x-goog-api-key": KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read()[:500])
    audio = None
    for st in d.get("steps", []):
        if st.get("type") == "model_output":
            for c in st.get("content", []):
                if c.get("type") == "audio":
                    audio = c["data"]
    if not audio:
        raise RuntimeError(json.dumps(d)[:400])
    path.write_bytes(base64.b64decode(audio))


if __name__ == "__main__":
    only = set(sys.argv[1:])
    for k, (voice, style, text) in LINES.items():
        if only and k not in only:
            continue
        p = OUT / f"{k}.wav"
        if p.exists() and not only:
            continue
        tts(voice, style, text, p)
        print(k, p.stat().st_size, flush=True)
        __import__("time").sleep(22)   # free tier: 3 requests per minute



"""Run the ops agent locally against the running desk (uses the Gemini API key)."""
import asyncio, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("GOOGLE_API_KEY", os.environ.get("GEMINI_API_KEY", ""))
os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")
from google.adk.runners import InMemoryRunner
from google.genai import types
from post_cover_ops.agent import root_agent


async def main(q):
    runner = InMemoryRunner(agent=root_agent, app_name="post_cover_ops")
    session = await runner.session_service.create_session(app_name="post_cover_ops", user_id="ops")
    msg = types.Content(role="user", parts=[types.Part(text=q)])
    async for ev in runner.run_async(user_id="ops", session_id=session.id, new_message=msg):
        for p in (ev.content.parts if ev.content else []):
            if p.function_call:
                print("tool ->", p.function_call.name, dict(p.function_call.args or {}))
            if p.text:
                print("agent:", p.text)


asyncio.run(main(" ".join(sys.argv[1:]) or "Why is the Mall on overtime today?"))

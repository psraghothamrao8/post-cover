# Post Cover

[![Post Cover: the voice agent that fixes a guard roster by talking. Watch the demo](docs/keyart.png)](https://youtu.be/2XR4X-atCdc)

A guard cannot leave the post until relief arrives, so every no-show at a security agency quietly becomes someone's 24-hour shift. Post Cover is a real-time voice agent for the field officer who fixes that at 6 AM: he says who is absent, in Hinglish or Kannada, and the agent repairs the day's roster within the labour rules, says which rule blocks a legal roster and what bending it costs, then phones the relief guards in their own language.

![Post Cover relief desk during a live call](docs/screenshot.png)

**Demo video (1:42):** https://youtu.be/2XR4X-atCdc (a 1:52 cut with a narrated intro is at https://youtu.be/yQfxOGyNiTc) · **Built for:** Build with Google Gemini (Hack2skill, YourStory, Google Cloud), problem statement 02, voice-driven agentic workflow automation.

## What happens in the demo

1. The officer, on a scooter in traffic, says "Ramesh aur Sunita aaj nahi aa rahe". Gemini Live reads it back and he confirms.
2. The solver finds there is no legal roster: the Mall's women-only frisking post needs a woman, seven are resting after night duty, and the two free ones would cross the 60-hour weekly cap. The agent says this in one sentence and offers the two cheapest ways out with their rupee cost. The officer cuts in: "Farah wala option karo".
3. The ops head approves the overtime from an approval card (in production, inside Gemini Enterprise).
4. The agent calls Dinesh in Kannada and Farah in Hindi, in parallel, while the officer's call continues. Both accept; each answer arrives back on the officer's line as an async tool result.
5. The officer says "commit kar do". Site leads are notified; he can undo within a minute.

The officer and guard voices in the recorded run are synthesized (Gemini TTS) and streamed into the same WebSockets a phone would use; everything the agent says, every tool call and every number is produced live. Agency, sites and guards are fictional.

## How it works

```mermaid
flowchart LR
  O[Field officer<br/>phone mic, 16 kHz] -- audio --> S[FastAPI relay]
  S -- Live API WebSocket --> G[Gemini Live<br/>gemini-3.8-live]
  G -- NON_BLOCKING tool calls --> T[Desk tools]
  T --> E[Engine<br/>CP-SAT conflict core<br/>HiGHS optimiser]
  T -- call_guard --> C[Outbound Live session<br/>guard's language]
  C -- record_answer --> T
  T -- WHEN_IDLE / INTERRUPT --> G
  T --> L[(Roster + event ledger<br/>with undo)]
  A[Ops head in Gemini Enterprise<br/>ADK agent] -- why? approve --> L
```

- **Voice:** one Gemini Live session per call (officer, each guard). Barge-in, code-switching and transcription come from the model; the server holds the API key, so it never reaches a browser.
- **Async tools:** the solver and the guard calls are `NON_BLOCKING`. A call returns only when the guard answers, minutes later, and its result is scheduled `WHEN_IDLE` if accepted and `INTERRUPT` if declined, so bad news reaches the officer at once.
- **Engine:** every labour rule is a named group behind a CP-SAT assumption literal. When the roster is infeasible, the unsat core plus a deletion filter (exact feasibility checks with HiGHS) gives the minimal set of rules in conflict. Each bendable rule in that set is then priced by re-optimising with only that rule relaxed. The model turns the set into one sentence; it never produces a number itself.
- **Gemini Enterprise:** `agent/post_cover_ops` is an ADK agent for the office: "why is the Mall on overtime today?", pending approvals, approve or reject. It reads the same desk through the API and is ready to deploy to Agent Runtime and register in a Gemini Enterprise app (see `docs/ARCHITECTURE.md`).

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/METHOD.md](docs/METHOD.md) · [docs/EVALUATION.md](docs/EVALUATION.md)

## Results

30 simulated mornings (3 sites, 18 posts, 26 guards, 5 to 15% of on-duty guards absent), seeded and reproducible with `python bench/benchmark.py`:

| Method | Posts filled | Mornings fully covered | Illegal assignments | Mornings with an illegal shift |
| :--- | ---: | ---: | ---: | ---: |
| Phone tree, hours not tracked | 100.0% | 30/30 | 33 | 22/30 |
| Phone tree, hours tracked | 98.3% | 24/30 | 0 | 0/30 |
| Post Cover | 99.1% | 28/30 | 0 | 0/30 |

On the 3 mornings with no legal roster, Post Cover named the conflicting rules and took the cheapest priced exception (counted as approved, not illegal). Solve plus explanation: median 31 ms, p95 1.6 s on a laptop CPU.

Measured in the recorded run: Gemini Live audio for the whole morning (officer call plus two guard calls, about 160 s in and 65 s out) cost about Rs 2.91 at list price.

## Run it

```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows path; use .venv/bin on Linux/macOS
set GEMINI_API_KEY=...            # a Gemini API key (AI Studio)
.venv/Scripts/python -m uvicorn server.main:app --port 8765
```

Open http://127.0.0.1:8765, press **Load live demo scenario**, then **Start call** and speak, or type to the desk. Open `/call` in a second window (or phone on the same network) to answer the relief-guard calls. `python tests/live_smoke.py` runs a typed end-to-end check; `python demo/record.py` re-records the demo run.

## What was hard

The first recordings failed in a way that looked like a model problem: the agent ignored the officer whenever he spoke while it was talking, and lost the first words of every turn. The cause was the synthetic traffic bed. A constant noise floor around -40 dBFS kept the Live API's voice activity detection from seeing the start of speech. Feeding the model audio after phone-style noise suppression (a high-pass, FFT denoise and gate, which is what a phone's own noise suppression does) fixed interruptions completely. Real deployments need client-side noise suppression; the browser client turns it on.

## Known limitations

- Relief calls go to a web "phone" page, not PSTN; production needs Exotel or SIP telephony.
- One day, one agency, 26 guards. Multi-day planning, leave balances and payroll are out of scope.
- The rule pack encodes a Karnataka-style reading of the OSH Code (48 h week, overtime at double wages, a 60 h agency cap); it is configuration, not legal advice, and must be checked per state and client contract.
- Wage, SLA penalty and travel numbers in the scenario are assumptions, labelled as such in `engine/scenario.py`.
- The ops agent runs locally against the desk; deployment to Agent Runtime and registration in Gemini Enterprise need a Google Cloud project (steps in `docs/ARCHITECTURE.md`).

## License

Apache-2.0. Fonts: IBM Plex (SIL Open Font License).

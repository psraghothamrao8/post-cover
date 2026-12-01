# Architecture

```
web/                 officer console (index.html) and guard phone (call.html); mic capture at 16 kHz, playback at 24 kHz
server/main.py       FastAPI: UI socket, officer relay, guard-call relay, tool handlers, approval endpoint
server/live.py       raw WebSocket client for the Gemini Live API (key stays on the server)
server/prompts.py    officer and guard system instructions
engine/scenario.py   fictional agency, sites, posts, guards and the state rule pack
engine/solver.py     CP-SAT rule cores, HiGHS feasibility and optimisation, pricing, greedy baseline
engine/desk.py       the relief desk: state, tools, event ledger with undo
agent/post_cover_ops ADK agent for the office (Gemini Enterprise)
bench/benchmark.py   30-morning benchmark
demo/                recorder for the demo run, voice lines, film edit
```

## One morning, step by step

| Step | Who | Mechanism |
| :--- | :--- | :--- |
| Officer speaks | browser or phone | PCM16 at 16 kHz over `/ws/officer`; the server relays it to a Gemini Live session (`gemini-3.8-live`, audio out, input and output transcription, custom vocabulary of guard and site names) |
| Read-back | Gemini Live | `report_absence` fuzzy-matches spoken names to guards and returns a read-back the model speaks |
| Repair | engine | `repair_roster`: HiGHS feasibility over all rules; if feasible, HiGHS optimises fewest changes, overtime and travel |
| Explain | engine | if infeasible, a CP-SAT unsat core over rule assumption literals, shrunk by a deletion filter of exact HiGHS feasibility checks to a minimal conflict; each bendable rule in it is priced by re-optimising with only that rule relaxed |
| Choose | officer and model | the model says why in one sentence and offers the cheapest options; the officer interrupts and picks; `choose_option` |
| Approve | ops head | `request_approval` is a NON_BLOCKING tool that returns when the ops head decides (approval card; in production in Gemini Enterprise through the ADK agent) |
| Call | outbound Live sessions | `call_guard` opens a new Live session in the guard's language with one tool, `record_answer`; the officer's tool call stays open until the guard answers, then returns with scheduling `WHEN_IDLE` (accepted) or `INTERRUPT` (declined or no answer) |
| Commit | desk | `commit_roster` writes the roster, notifies site leads (mock), logs an event that `undo` can reverse |

## Gemini Enterprise deployment (needs a Google Cloud project)

1. Deploy the desk API (`server/`) to Cloud Run with `GEMINI_API_KEY` from Secret Manager.
2. Deploy the ADK agent to Agent Runtime (Gemini Enterprise Agent Platform), with `POSTCOVER_API` pointing at the Cloud Run URL:
   `adk deploy agent_engine --project <project> --region <region> agent/post_cover_ops`
3. In the Gemini Enterprise console: Agents, Add agent, Custom agent via Agent Engine; give it a display name ("Post Cover ops"), a description, and the reasoning engine resource path from step 2.
4. Grant the Discovery Engine service account the Vertex AI User role so Gemini Enterprise can invoke it.

Reference: Google Cloud documentation, "Register and manage ADK agents hosted on Vertex AI Agent Engine".

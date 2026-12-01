"""Post Cover ops agent (Google ADK).

The same relief desk, seen from the office. This agent is deployed to Gemini Enterprise Agent Platform
(Agent Runtime) and registered in the agency's Gemini Enterprise app, so the operations head can ask
why a post is on overtime, see what the field officer changed this morning, and approve exceptions
without opening another tool. It reads and writes the same desk the voice agent uses, through the
Post Cover API. Numbers always come from the API, never from the model.
"""
import json
import os
import urllib.request

from google.adk.agents import Agent

API = os.environ.get("POSTCOVER_API", "http://127.0.0.1:8765")
MODEL = os.environ.get("POSTCOVER_OPS_MODEL", "gemini-3.8-flash")


def _get(path):
    with urllib.request.urlopen(API + path, timeout=20) as r:
        return json.loads(r.read())


def _post(path, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def todays_roster() -> dict:
    """Today's roster by site and post, with absences and anything changed this morning."""
    s = _get("/api/state")["state"]
    name = {g["id"]: g["name"] for g in s["guards"]}
    posts = []
    for sl in s["slots"]:
        gid = (s.get("proposal") or {}).get(sl["id"]) or s["roster"].get(sl["id"])
        posts.append({"site": sl["site"], "post": sl["post"], "shift": "day" if sl["shift"] == "D" else "night",
                      "guard": name.get(gid, "uncovered"), "changed": s["plan"].get(sl["id"]) != gid})
    return {"date": s["date"], "absent": [name[a] for a in s["absent"]], "posts": posts}


def why_today() -> dict:
    """Why the roster changed today: conflicts found, options offered, choices, approvals and calls, in order."""
    s = _get("/api/state")["state"]
    return {"conflict": s.get("conflict_text"), "events": [e["text"] for e in s["events"]],
            "options_offered": [{"what": o["label"], "extra_cost_inr": o["cost_inr"]} for o in s.get("options", [])],
            "approvals": [{"reason": a["reason"], "amount_inr": a["amount_inr"], "status": a["status"]} for a in s["approvals"]]}


def pending_approvals() -> dict:
    """Exceptions waiting for the operations head, with the rupee amount."""
    s = _get("/api/state")["state"]
    return {"pending": [a for a in s["approvals"] if a["status"] == "pending"]}


def decide_approval(approval_id: int, approve: bool) -> dict:
    """Approve or reject one pending exception. Only call after the user clearly says approve or reject."""
    return _post(f"/api/approve/{approval_id}?approve={'true' if approve else 'false'}")


root_agent = Agent(
    name="post_cover_ops",
    model=MODEL,
    description="Answers questions about today's guard roster at a security agency and approves overtime or "
                "cross-site exceptions raised by the Post Cover voice desk.",
    instruction=(
        "You are the office side of Post Cover, a relief desk for a security agency. Use the tools for every fact. "
        "Answer in two or three plain sentences, in the user's language. When asked why something changed, cite the "
        "rule that forced it (weekly hour cap, rest after night duty, women-only post) and the rupee cost from the tools. "
        "Before approving or rejecting, restate the exception and the amount and wait for an explicit yes."
    ),
    tools=[todays_roster, why_today, pending_approvals, decide_approval],
)

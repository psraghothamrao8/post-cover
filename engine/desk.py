"""The relief desk: today's roster state and every action the voice agent can take.

Each public method is a tool the agent calls. Numbers in results come from the solver only.
Every state change is an event in the ledger, so it can be audited and undone.
"""
from __future__ import annotations

import copy
import itertools
import time
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from .scenario import Scenario, build, hourly_wage
from .solver import repair, explain, price_fixes, plan_for, breakdown

LANG_NAME = {"kn": "Kannada", "hi": "Hindi", "ta": "Tamil", "te": "Telugu", "or": "Odia"}
KIND_SAY = {
    "rest": "is resting after last night's shift",
    "week": "would cross the {cap}-hour weekly cap",
    "single": "is already on another post today",
    "travel": "lives more than {km} km away",
}


@dataclass
class Event:
    id: int
    t: float
    kind: str
    text: str
    data: dict = field(default_factory=dict)
    undone: bool = False


def demo_scenario() -> tuple[Scenario, dict]:
    scn = build()
    by = {g.name: g.id for g in scn.guards}
    for g in scn.guards:
        if g.name in ("Farah", "Pooja"):
            g.hours_week = 52
        if g.name == "Deepa":
            g.last_shift = "N"
    plan = plan_for(scn, pins={"MALL-D-FRISK1": by["Sunita"], "MALL-D-FRISK2": by["Kavya"], "TP-D-CTRL": by["Ramesh"]})
    return scn, plan


class Desk:
    def __init__(self, scn: Scenario | None = None, plan: dict | None = None):
        if scn is None:
            scn, plan = demo_scenario()
        self.scn = scn
        self.plan = dict(plan)
        self.roster = dict(plan)            # committed roster
        self.proposal: dict | None = None   # repaired roster awaiting commit
        self.absent: set[str] = set()
        self.locked: dict[str, str] = {}    # slot -> guard confirmed by phone
        self.banned: set[tuple[str, str]] = set()
        self.options: list[dict] = []
        self.conflict: list[str] = []
        self.approvals: dict[int, dict] = {}
        self.calls: dict[int, dict] = {}
        self.events: list[Event] = []
        self._ids = itertools.count(1)
        self.gby = {g.id: g for g in scn.guards}
        self.sby = {s.id: s for s in scn.slots}
        self.last_solve_ms = 0.0
        self.listeners = []

    # ---------- helpers ----------
    def _log(self, kind, text, **data):
        e = Event(next(self._ids), time.time(), kind, text, data)
        self.events.append(e)
        return e

    def name(self, gid):
        return self.gby[gid].name

    def slot_text(self, sid):
        s = self.sby[sid]
        site = next(x.name for x in self.scn.sites if x.id == s.site)
        return f"{site}, {s.post}, {'day 8 AM to 8 PM' if s.shift == 'D' else 'night 8 PM to 8 AM'}"

    def find_guard(self, spoken: str):
        names = {g.name: g.id for g in self.scn.guards}
        hit = process.extractOne(spoken, list(names), scorer=fuzz.WRatio)
        if hit and hit[1] >= 75:
            return names[hit[0]], hit[1]
        return None, hit[1] if hit else 0

    def snapshot(self):
        r = self.scn.rules
        return {
            "agency": self.scn.agency, "date": self.scn.date, "weekday": self.scn.weekday,
            "sites": [vars(s) for s in self.scn.sites],
            "slots": [vars(s) for s in self.scn.slots],
            "guards": [dict(vars(g), lang_name=LANG_NAME[g.lang]) for g in self.scn.guards],
            "plan": self.plan, "roster": self.roster, "proposal": self.proposal,
            "absent": sorted(self.absent), "locked": self.locked,
            "options": [{k: v for k, v in o.items() if k != "assign"} | {"changes": self._diff(o["assign"])} for o in self.options],
            "conflict": self.conflict, "conflict_text": self._conflict_text(self.conflict) if self.conflict else None,
            "approvals": list(self.approvals.values()), "calls": list(self.calls.values()),
            "events": [vars(e) for e in self.events[-40:]], "rules": r,
            "last_solve_ms": self.last_solve_ms, "chosen_rule": getattr(self, "chosen_rule", None),
        }

    def _diff(self, assign):
        out = []
        for s in self.scn.slots:
            before, after = self.roster.get(s.id), assign.get(s.id)
            if before != after:
                out.append({"slot": s.id, "before": before, "after": after})
        return out

    def _conflict_text(self, conflict):
        r = self.scn.rules
        slots = [c.split(":")[1] for c in conflict if c.startswith("cover:")]
        needs = sorted({c.split(":")[0] for c in conflict if c.split(":")[0] in ("female", "fire", "armed")})
        who = {}
        for c in conflict:
            k, v = c.split(":")
            if k in KIND_SAY and v in self.gby:
                who.setdefault(k, []).append(self.name(v))
        need_word = {"female": "a woman guard", "fire": "a fire-trained guard", "armed": "a licensed armed guard"}
        parts = []
        if slots:
            short = [f"{self.sby[s].post} at {next(x.name for x in self.scn.sites if x.id == self.sby[s].site)}" for s in slots]
            parts.append(f"{' and '.join(short)} "
                         f"{'needs' if len(slots) == 1 else 'need'} {', '.join(need_word[n] for n in needs) or 'cover'}")
        for k, names in who.items():
            verb = KIND_SAY[k].format(cap=r["weekly_cap_hours"], km=r["max_travel_km"])
            if len(names) > 1:
                verb = verb.replace("is resting", "are resting").replace("is already", "are already").replace("lives", "live")
                joined = ", ".join(names[:-1]) + " and " + names[-1]
            else:
                joined = names[0]
            parts.append(f"{joined} {verb}")
        return "; ".join(parts) + "."

    # ---------- tools ----------
    def report_absence(self, names: list[str]):
        matched, unknown = [], []
        for n in names:
            gid, score = self.find_guard(n)
            if gid is None:
                unknown.append(n)
                continue
            self.absent.add(gid)
            slot = next((sid for sid, g in self.roster.items() if g == gid), None)
            matched.append({"guard": self.name(gid), "id": gid, "post": self.slot_text(slot) if slot else "off duty today",
                            "match": round(score)})
        self.proposal, self.options, self.conflict = None, [], []
        self._log("absence", "Absent: " + ", ".join(m["guard"] for m in matched), matched=matched, unknown=unknown)
        return {"matched": matched, "unknown": unknown,
                "read_back": "Absent today: " + "; ".join(f"{m['guard']} ({m['post']})" for m in matched),
                "note": "Read this back to the officer and confirm before repairing." if matched else "Ask the officer to repeat the names."}

    def clear_absence(self, name: str):
        gid, _ = self.find_guard(name)
        if gid and gid in self.absent:
            self.absent.discard(gid)
            self._log("absence", f"{self.name(gid)} is present after all")
            return {"ok": True, "guard": self.name(gid)}
        return {"ok": False}

    def repair_roster(self):
        res, core, mdl = repair(self.scn, self.absent, self.roster, self.locked, self.banned)
        self.last_solve_ms = res.ms
        if res.status == "ok":
            self.proposal, self.conflict, self.options = res.assign, [], []
            changes = self._diff(res.assign)
            bd = breakdown(self.scn, res.assign, self.roster)
            self._log("solve", f"Legal roster found in {res.ms} ms with {len(changes)} change(s)", changes=changes, cost=bd)
            return {"status": "legal_roster_found", "solve_ms": res.ms,
                    "changes": [self._say_change(c) for c in changes], "extra_cost_inr": bd["total"],
                    "call_these_guards_now": [self.name(c["after"]) for c in changes if c["after"] and c["after"] not in self.roster.values()],
                    "next": "Tell the officer the changes in one or two sentences, then offer to call the new guards."}
        conflict, ems = explain(mdl, core)
        opts = price_fixes(mdl, conflict)
        self.conflict, self.options, self.proposal = conflict, [], None
        for i, o in enumerate(opts, 1):
            o["id"] = i
            o["label"] = self._option_label(o)
            self.options.append(o)
        self._log("conflict", f"No legal roster. Minimal conflict: {len(conflict)} rules (found in {ems} ms)",
                  conflict=conflict, options=[o["label"] for o in self.options])
        return {"status": "no_legal_roster", "why": self._conflict_text(conflict), "explain_ms": ems,
                "options": [{"option_id": o["id"], "what": o["label"], "extra_cost_inr": o["cost_inr"],
                             "needs_approval": o["rule"].split(":")[0] in ("week", "travel")} for o in self.options],
                "next": "Explain why in one sentence in the officer's language, then offer the cheapest options with rupee costs and let the officer choose."}

    def _say_change(self, c):
        before = self.name(c["before"]) if c["before"] else "nobody"
        after = self.name(c["after"]) if c["after"] else "nobody (left uncovered)"
        return f"{self.slot_text(c['slot'])}: {before} -> {after}"

    def _option_label(self, o):
        kind, target = o["rule"].split(":")
        if kind == "week":
            g = self.gby[target]
            over = g.hours_week + self.scn.rules["shift_hours"] - self.scn.rules["weekly_cap_hours"]
            slot = next((sid for sid, gid in o["assign"].items() if gid == target), None)
            return f"{g.name} takes {self.sby[slot].post if slot else 'the post'}, {over} h over the weekly cap at double wages (needs approval)"
        if kind == "cover":
            return f"Leave {self.slot_text(target)} uncovered (client SLA penalty)"
        if kind == "travel":
            return f"Send {self.name(target)} beyond the travel limit"
        return o["rule"]

    def choose_option(self, option_id: int):
        o = next((x for x in self.options if x["id"] == int(option_id)), None)
        if not o:
            return {"ok": False, "error": "no such option"}
        self.proposal = o["assign"]
        self.chosen_rule = o["rule"]
        self.conflict = []          # the officer chose how to bend: the conflict is resolved
        needs = o["rule"].split(":")[0] in ("week", "travel")
        self._log("choice", f"Officer chose: {o['label']}", option=o["id"])
        diff = self._diff(o["assign"])
        out = {"ok": True, "chosen": o["label"], "changes": [self._say_change(c) for c in diff],
               "needs_approval": needs,
               "call_these_guards_now": [self.name(c["after"]) for c in diff if c["after"] and c["after"] not in self.roster.values()]}
        if needs:
            out["next"] = "Call request_approval for this option, and in the same turn call call_guard once for EVERY name in call_these_guards_now."
        else:
            out["next"] = "Call call_guard once for EVERY name in call_these_guards_now, in the same turn."
        return out

    def request_approval(self, reason: str, amount_inr: int):
        aid = next(self._ids)
        self.approvals[aid] = {"id": aid, "reason": reason, "amount_inr": amount_inr, "status": "pending", "t": time.time()}
        self._log("approval", f"Approval requested: {reason} (Rs {amount_inr})", approval=aid)
        return aid

    def resolve_approval(self, aid: int, approve: bool, by: str = "Ops head"):
        a = self.approvals.get(aid)
        if not a or a["status"] != "pending":
            return None
        a["status"] = "approved" if approve else "rejected"
        a["by"] = by
        self._log("approval", f"{by} {a['status']}: {a['reason']}", approval=aid)
        return a

    def start_call(self, name: str):
        gid, _ = self.find_guard(name)
        if not gid:
            return None
        slot = next((sid for sid, g in (self.proposal or {}).items() if g == gid), None)
        cid = next(self._ids)
        self.calls[cid] = {"id": cid, "guard": gid, "name": self.name(gid), "lang": self.gby[gid].lang,
                           "lang_name": LANG_NAME[self.gby[gid].lang], "slot": slot,
                           "slot_text": self.slot_text(slot) if slot else None, "status": "ringing", "t": time.time()}
        self._log("call", f"Calling {self.name(gid)} in {LANG_NAME[self.gby[gid].lang]}", call=cid)
        return self.calls[cid]

    def call_result(self, cid: int, accept: bool, earliest: str | None = None, reason: str | None = None):
        c = self.calls[cid]
        c["status"] = "accepted" if accept else "declined"
        c["earliest"], c["reason"] = earliest, reason
        if accept and c["slot"]:
            self.locked[c["slot"]] = c["guard"]
        elif not accept and c["slot"]:
            self.banned.add((c["guard"], c["slot"]))
            self.proposal = None
        self._log("call", f"{c['name']} {c['status']}" + (f", can reach by {earliest}" if earliest else "") +
                  (f" ({reason})" if reason else ""), call=cid)
        return c

    def commit(self):
        if not self.proposal:
            return {"ok": False, "error": "nothing to commit; repair first"}
        pending = [a for a in self.approvals.values() if a["status"] == "pending"]
        if pending:
            return {"ok": False, "error": "waiting for approval", "pending": [a["reason"] for a in pending]}
        before = dict(self.roster)
        changes = self._diff(self.proposal)
        self.roster = dict(self.proposal)
        self.proposal, self.options, self.conflict = None, [], []
        e = self._log("commit", f"Roster committed with {len(changes)} change(s); SMS sent to site leads",
                      before=before, changes=changes)
        return {"ok": True, "changes": [self._say_change(c) for c in changes], "event": e.id,
                "undo": "Say 'undo' within a minute to reverse this."}

    def undo(self):
        for e in reversed(self.events):
            if e.kind == "commit" and not e.undone:
                self.roster = dict(e.data["before"])
                e.undone = True
                self._log("undo", f"Undid commit #{e.id}")
                return {"ok": True}
        return {"ok": False, "error": "nothing to undo"}

    def why(self, question: str = ""):
        """Gemini Enterprise question path: explain today's exceptions from the ledger."""
        lines = [e.text for e in self.events if e.kind in ("conflict", "choice", "approval", "commit", "call")]
        return {"answer_facts": lines[-12:]}

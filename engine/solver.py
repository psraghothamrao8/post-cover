"""Roster repair engine.

repair()    -> fewest-change legal roster for today, or None if no legal roster exists
explain()   -> minimal set of rules that together make a legal roster impossible
price_fix() -> for each bendable rule in that set, the cost of bending it (Rs) and the plan
greedy()    -> baseline: what a field officer does by hand (nearest free qualified guard)

Every rule is a named group switched on by a CP-SAT assumption literal, so an infeasible model
returns an unsat core over rule names; a deletion filter shrinks it to a minimal conflict.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from ortools.sat.python import cp_model

from .scenario import Scenario, hourly_wage

# rules that the agent may offer to bend (with approval) vs rules it never bends
BENDABLE = ("cover", "week", "travel")
NEVER = ("female", "fire", "armed", "rest", "single")


@dataclass
class Result:
    status: str                      # "ok" | "infeasible"
    assign: dict[str, str] = field(default_factory=dict)        # slot -> guard id
    uncovered: list[str] = field(default_factory=list)
    cost_inr: float = 0.0
    breakdown: dict = field(default_factory=dict)
    bent: list[str] = field(default_factory=list)               # rule names bent
    ms: float = 0.0


def _ot_hours(rules, hours_week):
    return max(0, min(rules["shift_hours"], hours_week + rules["shift_hours"] - rules["regular_week_hours"]))


def assignment_cost(scn: Scenario, g, slot, plan: dict[str, str]) -> dict:
    r = scn.rules
    km = scn.km[g.home_area][slot.site]
    travel = 2 * km * r["travel_inr_per_km"]
    ot = _ot_hours(r, g.hours_week) * 2 * hourly_wage(r)
    change = 0 if plan.get(slot.id) == g.id else r["change_cost_inr"]
    return {"travel": round(travel), "overtime": round(ot), "change": change}


class Model:
    def __init__(self, scn: Scenario, absent: set[str], plan: dict[str, str],
                 locked: dict[str, str] | None = None, banned: set[tuple[str, str]] | None = None):
        self.scn, self.absent, self.plan = scn, set(absent), dict(plan)
        self.locked = dict(locked or {})
        self.banned = set(banned or set())
        self.guards = [g for g in scn.guards if g.id not in self.absent]
        self.gby = {g.id: g for g in scn.guards}
        self.sby = {s.id: s for s in scn.slots}

    def build(self, keep: set[str] | None, bend: set[str], optimize: bool = True):
        """keep: rule names enforced via assumptions (None = all). bend: rule names relaxed with a priced slack."""
        r = self.scn.rules
        m = cp_model.CpModel()
        x = {}
        for g in self.guards:
            for s in self.scn.slots:
                if (g.id, s.id) in self.banned:
                    continue
                x[g.id, s.id] = m.NewBoolVar(f"x_{g.id}_{s.id}")
        lits: dict[str, cp_model.IntVar] = {}

        def lit(name):
            if name not in lits:
                lits[name] = m.NewBoolVar(name)
            return lits[name]

        cost_terms = []
        gap = {}
        # coverage: each slot exactly one guard (or a priced gap when bent)
        for s in self.scn.slots:
            vs = [x[g.id, s.id] for g in self.guards if (g.id, s.id) in x]
            m.Add(sum(vs) <= 1)
            name = f"cover:{s.id}"
            if name in bend:
                gap[s.id] = m.NewBoolVar(f"gap_{s.id}")
                m.Add(sum(vs) + gap[s.id] == 1)
                cost_terms.append(r["sla_penalty_inr"] * gap[s.id])
            else:
                m.Add(sum(vs) == 1).OnlyEnforceIf(lit(name))
            for need, attr in (("female", "female"), ("fire", "fire"), ("armed", "armed")):
                if getattr(s, f"needs_{need}"):
                    bad = [x[g.id, s.id] for g in self.guards if (g.id, s.id) in x and not getattr(g, attr)]
                    if bad:
                        m.Add(sum(bad) == 0).OnlyEnforceIf(lit(f"{need}:{s.id}"))
        for g in self.guards:
            gx = [x[g.id, s.id] for s in self.scn.slots if (g.id, s.id) in x]
            # no 24-hour doubles: at most one shift today
            m.Add(sum(gx) <= 1).OnlyEnforceIf(lit(f"single:{g.id}"))
            # rest: worked last night -> cannot start the 08:00 day shift
            if g.last_shift == "N":
                dx = [x[g.id, s.id] for s in self.scn.slots if s.shift == "D" and (g.id, s.id) in x]
                if dx:
                    m.Add(sum(dx) == 0).OnlyEnforceIf(lit(f"rest:{g.id}"))
            # weekly cap
            if g.hours_week + r["shift_hours"] > r["weekly_cap_hours"]:
                name = f"week:{g.id}"
                if name in bend:
                    over = g.hours_week + r["shift_hours"] - r["weekly_cap_hours"]
                    cost_terms.append(int(over * 2 * hourly_wage(r)) * sum(gx))
                else:
                    m.Add(sum(gx) == 0).OnlyEnforceIf(lit(name))
            # travel radius
            far = [x[g.id, s.id] for s in self.scn.slots if (g.id, s.id) in x
                   and self.scn.km[g.home_area][s.site] > r["max_travel_km"]]
            if far:
                name = f"travel:{g.id}"
                if name not in bend:
                    m.Add(sum(far) == 0).OnlyEnforceIf(lit(name))
        # locked (already accepted by phone) assignments
        for sid, gid in self.locked.items():
            if (gid, sid) in x:
                m.Add(x[gid, sid] == 1)
        # objective: fewest changes, then cheapest
        for (gid, sid), v in x.items():
            c = assignment_cost(self.scn, self.gby[gid], self.sby[sid], self.plan)
            cost_terms.append(int(c["travel"] + c["overtime"] + c["change"]) * v)
        if optimize:
            m.Minimize(sum(cost_terms))
        names = [n for n in lits if keep is None or n in keep]
        m.AddAssumptions([lits[n] for n in names])
        # rules outside `keep` are free (solver may switch them off)
        return m, x, lits, gap

    def solve(self, keep=None, bend=frozenset(), time_limit=2.0, workers=8, optimize=True):
        m, x, lits, gap = self.build(keep, set(bend), optimize)
        if not optimize or keep is not None or not bend:
            pass
        sv = cp_model.CpSolver()
        sv.parameters.max_time_in_seconds = time_limit
        sv.parameters.num_workers = workers
        t = time.perf_counter()
        st = sv.Solve(m)
        ms = (time.perf_counter() - t) * 1000
        if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            assign = {sid: gid for (gid, sid), v in x.items() if sv.Value(v)}
            unc = [sid for sid, v in gap.items() if sv.Value(v)]
            obj = sv.ObjectiveValue() if optimize else 0.0
            return Result("ok", assign, unc, obj, ms=round(ms, 1)), None
        core = None
        if st == cp_model.INFEASIBLE:
            inv = {v.Index(): n for n, v in lits.items()}
            core = [inv[i] for i in sv.SufficientAssumptionsForInfeasibility() if i in inv]
        return Result("infeasible", ms=round(ms, 1)), core


def optimize(mdl: "Model", bend=frozenset()) -> Result:
    """Exact cheapest assignment with HiGHS (MILP). Hard rules become allowed-pair filters; bent rules
    become priced slack. The assignment structure makes the LP relaxation tight, so this takes milliseconds."""
    import highspy
    scn, r = mdl.scn, mdl.scn.rules
    t = time.perf_counter()
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    cols, cost = [], []
    for g in mdl.guards:
        over_cap = g.hours_week + r["shift_hours"] > r["weekly_cap_hours"]
        for s in scn.slots:
            if (g.id, s.id) in mdl.banned:
                continue
            if (s.needs_female and not g.female) or (s.needs_fire and not g.fire) or (s.needs_armed and not g.armed):
                continue
            if g.last_shift == "N" and s.shift == "D":
                continue
            extra = 0
            if over_cap:
                if f"week:{g.id}" not in bend:
                    continue
                extra += int((g.hours_week + r["shift_hours"] - r["weekly_cap_hours"]) * 2 * hourly_wage(r))
            if scn.km[g.home_area][s.site] > r["max_travel_km"] and f"travel:{g.id}" not in bend:
                continue
            c = assignment_cost(scn, g, s, mdl.plan)
            cols.append((g.id, s.id))
            cost.append(c["travel"] + c["overtime"] + c["change"] + extra)
    gaps = [s.id for s in scn.slots if f"cover:{s.id}" in bend]
    n = len(cols)
    lb = [0.0] * (n + len(gaps))
    ub = [1.0] * (n + len(gaps))
    for i, (gid, sid) in enumerate(cols):
        if mdl.locked.get(sid) == gid:
            lb[i] = 1.0
    allc = cost + [float(r["sla_penalty_inr"])] * len(gaps)
    h.addVars(len(allc), lb, ub)
    h.changeColsCost(len(allc), list(range(len(allc))), allc)
    h.changeColsIntegrality(len(allc), list(range(len(allc))), [highspy.HighsVarType.kInteger] * len(allc))
    by_slot, by_guard = {}, {}
    for i, (gid, sid) in enumerate(cols):
        by_slot.setdefault(sid, []).append(i)
        by_guard.setdefault(gid, []).append(i)
    for k, sid in enumerate(gaps):
        by_slot.setdefault(sid, []).append(n + k)
    for s in scn.slots:
        idx = by_slot.get(s.id, [])
        if not idx:
            return Result("infeasible", ms=round((time.perf_counter() - t) * 1000, 1))
        h.addRow(1.0, 1.0, len(idx), idx, [1.0] * len(idx))
    for gid, idx in by_guard.items():
        h.addRow(0.0, 1.0, len(idx), idx, [1.0] * len(idx))
    h.run()
    ms = round((time.perf_counter() - t) * 1000, 1)
    if h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
        return Result("infeasible", ms=ms)
    vals = h.getSolution().col_value
    assign = {sid: gid for i, (gid, sid) in enumerate(cols) if vals[i] > 0.5}
    unc = [sid for k, sid in enumerate(gaps) if vals[n + k] > 0.5]
    return Result("ok", assign, unc, h.getInfo().objective_function_value, ms=ms)


def all_rules(mdl: "Model") -> list[str]:
    r = mdl.scn.rules
    out = []
    for s in mdl.scn.slots:
        out.append(f"cover:{s.id}")
        for need in ("female", "fire", "armed"):
            if getattr(s, f"needs_{need}"):
                out.append(f"{need}:{s.id}")
    for g in mdl.guards:
        out.append(f"single:{g.id}")
        if g.last_shift == "N":
            out.append(f"rest:{g.id}")
        if g.hours_week + r["shift_hours"] > r["weekly_cap_hours"]:
            out.append(f"week:{g.id}")
        if any(mdl.scn.km[g.home_area][s.site] > r["max_travel_km"] for s in mdl.scn.slots):
            out.append(f"travel:{g.id}")
    return out


def feasible(mdl: "Model", keep: set[str]) -> bool:
    """Exact feasibility of the rule subset `keep` (rules not in keep are dropped), via HiGHS."""
    import highspy
    scn, r = mdl.scn, mdl.scn.rules
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    cols = []
    for g in mdl.guards:
        for s in scn.slots:
            if (g.id, s.id) in mdl.banned:
                continue
            bad = False
            for need, attr in (("female", "female"), ("fire", "fire"), ("armed", "armed")):
                if getattr(s, f"needs_{need}") and not getattr(g, attr) and f"{need}:{s.id}" in keep:
                    bad = True
            if g.last_shift == "N" and s.shift == "D" and f"rest:{g.id}" in keep:
                bad = True
            if g.hours_week + r["shift_hours"] > r["weekly_cap_hours"] and f"week:{g.id}" in keep:
                bad = True
            if scn.km[g.home_area][s.site] > r["max_travel_km"] and f"travel:{g.id}" in keep:
                bad = True
            if not bad:
                cols.append((g.id, s.id))
    n = len(cols)
    if n == 0:
        return not any(k.startswith("cover:") for k in keep)
    h.addVars(n, [0.0] * n, [1.0] * n)
    h.changeColsIntegrality(n, list(range(n)), [highspy.HighsVarType.kInteger] * n)
    by_slot, by_guard = {}, {}
    for i, (gid, sid) in enumerate(cols):
        by_slot.setdefault(sid, []).append(i)
        by_guard.setdefault(gid, []).append(i)
        if mdl.locked.get(sid) == gid:
            h.changeColBounds(i, 1.0, 1.0)
    for s in scn.slots:
        idx = by_slot.get(s.id, [])
        if f"cover:{s.id}" in keep:
            if not idx:
                return False
            h.addRow(1.0, 1.0, len(idx), idx, [1.0] * len(idx))
        elif idx:
            h.addRow(0.0, 1.0, len(idx), idx, [1.0] * len(idx))
    for gid, idx in by_guard.items():
        cap = 1.0 if f"single:{gid}" in keep else 2.0
        h.addRow(0.0, cap, len(idx), idx, [1.0] * len(idx))
    h.run()
    return h.getModelStatus() == highspy.HighsModelStatus.kOptimal


def repair(scn, absent, plan, locked=None, banned=None):
    mdl = Model(scn, absent, plan, locked, banned)
    t = time.perf_counter()
    if not feasible(mdl, set(all_rules(mdl))):
        # a quick CP-SAT unsat core gives a small starting set; otherwise start from every rule
        _, core = mdl.solve(optimize=False, workers=1, time_limit=0.3)
        return Result("infeasible", ms=round((time.perf_counter() - t) * 1000, 1)), (core or all_rules(mdl)), mdl
    res, core = optimize(mdl), None
    res.ms = round((time.perf_counter() - t) * 1000, 1)
    if res.status == "ok":
        res.breakdown = breakdown(scn, res.assign, plan)
    return res, core, mdl


def explain(mdl: Model, core: list[str]):
    """Deletion filter: smallest set of rules that still cannot all hold together."""
    t = time.perf_counter()
    core = list(core or all_rules(mdl))
    i = 0
    while i < len(core):
        trial = core[:i] + core[i + 1:]
        if not feasible(mdl, set(trial)):
            core = trial
        else:
            i += 1
    return core, round((time.perf_counter() - t) * 1000, 1)


def price_fixes(mdl: Model, conflict: list[str], max_options=3):
    """For each bendable rule in the conflict, re-solve with only that rule bent and price it."""
    opts = []
    for rule in conflict:
        kind = rule.split(":")[0]
        if kind not in BENDABLE:
            continue
        r = optimize(mdl, {rule})
        if r.status != "ok":
            continue
        bd = breakdown(mdl.scn, r.assign, mdl.plan, bent=[rule], uncovered=r.uncovered)
        opts.append({"rule": rule, "assign": r.assign, "uncovered": r.uncovered,
                     "cost_inr": bd["total"], "breakdown": bd, "ms": r.ms})
    # always offer leaving the hardest slot uncovered as a priced fallback
    covers = [c for c in conflict if c.startswith("cover:")]
    for c in covers:
        if not any(o["rule"] == c for o in opts):
            r = optimize(mdl, {c})
            if r.status == "ok":
                bd = breakdown(mdl.scn, r.assign, mdl.plan, bent=[c], uncovered=r.uncovered)
                opts.append({"rule": c, "assign": r.assign, "uncovered": r.uncovered,
                             "cost_inr": bd["total"], "breakdown": bd, "ms": r.ms})
    if not opts:  # several rules must bend at once: price the cheapest combined exception
        allb = {f"cover:{s.id}" for s in mdl.scn.slots} | {f"week:{g.id}" for g in mdl.guards} | {f"travel:{g.id}" for g in mdl.guards}
        r = optimize(mdl, allb)
        if r.status == "ok":
            bent = [f"cover:{s}" for s in r.uncovered] + [f"week:{g}" for g in set(r.assign.values())
                    if mdl.gby[g].hours_week + mdl.scn.rules["shift_hours"] > mdl.scn.rules["weekly_cap_hours"]]
            bd = breakdown(mdl.scn, r.assign, mdl.plan, bent=bent, uncovered=r.uncovered)
            opts.append({"rule": bent[0] if bent else "combined", "assign": r.assign, "uncovered": r.uncovered,
                         "cost_inr": bd["total"], "breakdown": bd, "ms": r.ms, "combined": bent})
    opts.sort(key=lambda o: o["cost_inr"])
    return opts[:max_options]


def breakdown(scn: Scenario, assign: dict, plan: dict, bent=(), uncovered=()):
    r = scn.rules
    gby = {g.id: g for g in scn.guards}
    sby = {s.id: s for s in scn.slots}
    travel = ot = change = 0
    extra_ot = 0
    for sid, gid in assign.items():
        if plan.get(sid) == gid:
            continue  # unchanged assignments cost nothing extra today
        c = assignment_cost(scn, gby[gid], sby[sid], plan)
        travel += c["travel"]; ot += c["overtime"]; change += c["change"]
    for b in bent:
        if b.startswith("week:"):
            g = gby[b.split(":")[1]]
            if g.id in assign.values():
                over = g.hours_week + r["shift_hours"] - r["weekly_cap_hours"]
                extra_ot += over
    sla = r["sla_penalty_inr"] * len(uncovered)
    changes = sum(1 for sid, gid in assign.items() if plan.get(sid) != gid)
    return {"travel": travel, "overtime": ot, "sla": sla, "changes": changes,
            "hours_over_cap": extra_ot, "total": travel + ot + sla}


def plan_for(scn: Scenario, pins: dict[str, str] | None = None) -> dict[str, str]:
    """The planned roster for the day before any absence (planner's own solve)."""
    mdl = Model(scn, set(), {}, locked=pins or {})
    res = optimize(mdl)
    if res.status != "ok":
        raise RuntimeError("base plan infeasible")
    return res.assign


def violations(scn: Scenario, assign: dict[str, str]) -> list[str]:
    """Rules broken by a given assignment (used to audit the greedy baseline)."""
    r = scn.rules
    gby = {g.id: g for g in scn.guards}
    sby = {s.id: s for s in scn.slots}
    out = []
    count = {}
    for sid, gid in assign.items():
        g, s = gby[gid], sby[sid]
        count[gid] = count.get(gid, 0) + 1
        if s.needs_female and not g.female: out.append(f"female:{sid}")
        if s.needs_fire and not g.fire: out.append(f"fire:{sid}")
        if s.needs_armed and not g.armed: out.append(f"armed:{sid}")
        if g.last_shift == "N" and s.shift == "D": out.append(f"rest:{gid}")
        if scn.km[g.home_area][s.site] > r["max_travel_km"]: out.append(f"travel:{gid}")
    for gid, n in count.items():
        g = gby[gid]
        if n > 1: out.append(f"single:{gid}")
        if g.hours_week + n * r["shift_hours"] > r["weekly_cap_hours"]: out.append(f"week:{gid}")
    return out


def greedy(scn: Scenario, absent: set[str], plan: dict[str, str], respect_hours: bool):
    """Baseline: the officer's phone-tree rule. Keep everyone else where planned; for each open
    slot call the nearest free guard who is qualified (gender, fire, licence). Officers check
    qualifications reliably but cannot track weekly hours and rest in their head, so the naive
    variant ignores them (respect_hours=False); the careful variant respects them but never
    reshuffles other guards to make room."""
    r = scn.rules
    gby = {g.id: g for g in scn.guards}
    assign = {sid: gid for sid, gid in plan.items() if gid not in absent}
    busy = set(assign.values())
    open_slots = [s for s in scn.slots if s.id not in assign]
    for s in open_slots:
        cands = []
        for g in scn.guards:
            if g.id in absent or g.id in busy:
                continue
            if (s.needs_female and not g.female) or (s.needs_fire and not g.fire) or (s.needs_armed and not g.armed):
                continue
            if respect_hours:
                if g.last_shift == "N" and s.shift == "D":
                    continue
                if g.hours_week + r["shift_hours"] > r["weekly_cap_hours"]:
                    continue
            cands.append((scn.km[g.home_area][s.site], g.id))
        if cands:
            cands.sort()
            assign[s.id] = cands[0][1]
            busy.add(cands[0][1])
    return assign





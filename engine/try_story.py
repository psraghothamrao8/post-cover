"""Quick check of the demo story: build scenario, plan, remove Ramesh and Sunita, repair or explain."""
from engine.scenario import build
from engine.solver import repair, explain, price_fixes, plan_for, greedy, violations

scn = build()
by = {g.name: g.id for g in scn.guards}
# story overrides
for g in scn.guards:
    if g.name in ("Farah", "Pooja"): g.hours_week = 52
    if g.name == "Deepa": g.last_shift = "N"
plan = plan_for(scn, pins={"MALL-D-FRISK1": by["Sunita"], "MALL-D-FRISK2": by["Kavya"], "TP-D-CTRL": by["Ramesh"]})
gn = {g.id: g.name for g in scn.guards}
print("plan:", {k: gn[v] for k, v in plan.items()})
absent = {by["Ramesh"], by["Sunita"]}
res, core, mdl = repair(scn, absent, plan)
print(res.status, res.ms, "ms")
if res.status == "ok":
    print({k: gn[v] for k, v in res.assign.items() if plan.get(k) != v}, res.breakdown)
else:
    conflict, ms = explain(mdl, core)
    print("conflict", conflict, ms, "ms")
    for o in price_fixes(mdl, conflict):
        print(" option", o["rule"], o["cost_inr"], o["breakdown"], {k: gn[v] for k, v in o["assign"].items() if plan.get(k) != v}, o["uncovered"])
for rh in (False, True):
    ga = greedy(scn, absent, plan, rh)
    print("greedy respect_hours=", rh, "filled", len(ga), "/", len(scn.slots), "violations", violations(scn, ga))

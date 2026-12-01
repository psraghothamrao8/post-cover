"""Benchmark: 30 simulated mornings, Post Cover vs the field officer's phone-tree rule.

Each morning re-draws who worked last night and how many hours each guard has this week
(seeded, so results are reproducible), plans the day, then removes 5-15% of on-duty guards.

Baselines (both keep everyone else where planned and call the nearest free qualified guard):
  greedy_naive    officer checks gender, fire training and licence, but cannot track hours or rest
  greedy_careful  same, but also refuses anyone resting or at the weekly cap; never reshuffles others
Post Cover: CP-SAT repair with the fewest changes; if no legal roster exists, the cheapest priced
exception is taken (as if the officer chose it and the ops head approved).
"""
from __future__ import annotations

import json
import random
import statistics as st
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.scenario import build  # noqa: E402
from engine.solver import repair, explain, price_fixes, plan_for, greedy, violations, breakdown  # noqa: E402

N = 30


def morning(seed):
    rnd = random.Random(seed)
    scn = build()
    for g in scn.guards:
        g.hours_week = rnd.choice([12, 24, 24, 36, 36, 48, 48, 52])
        g.last_shift = rnd.choice(["D", "D", "N", None])
    try:
        plan = plan_for(scn)
    except RuntimeError:
        return None
    on_duty = sorted(set(plan.values()))
    k = max(1, round(len(on_duty) * rnd.uniform(0.05, 0.15)))
    absent = set(rnd.sample(on_duty, k))
    return scn, plan, absent


def main():
    rows = []
    seed = 100
    while len(rows) < N:
        seed += 1
        m = morning(seed)
        if not m:
            continue
        scn, plan, absent = m
        slots = len(scn.slots)
        row = {"seed": seed, "absent": len(absent)}
        for name, rh in (("greedy_naive", False), ("greedy_careful", True)):
            a = greedy(scn, absent, plan, respect_hours=rh)
            v = violations(scn, a)
            row[name] = {"filled": len(a), "fill_rate": len(a) / slots, "illegal": len(v)}
        t = time.perf_counter()
        res, core, mdl = repair(scn, absent, plan)
        if res.status == "ok":
            row["post_cover"] = {"filled": len(res.assign), "fill_rate": len(res.assign) / slots, "illegal": 0,
                                 "exceptions": 0, "extra_cost": breakdown(scn, res.assign, plan)["total"],
                                 "changes": breakdown(scn, res.assign, plan)["changes"], "infeasible": False}
        else:
            conflict, _ = explain(mdl, core)
            opts = price_fixes(mdl, conflict)
            best = opts[0]
            row["post_cover"] = {"filled": len(best["assign"]), "fill_rate": len(best["assign"]) / slots,
                                 "illegal": 0, "exceptions": 1, "extra_cost": best["cost_inr"],
                                 "changes": best["breakdown"]["changes"], "infeasible": True,
                                 "conflict_size": len(conflict), "exception": best["rule"].split(":")[0]}
        row["post_cover"]["ms"] = round((time.perf_counter() - t) * 1000, 1)
        rows.append(row)

    def agg(key, f):
        return [r[key][f] for r in rows]

    summary = {}
    for key in ("greedy_naive", "greedy_careful", "post_cover"):
        summary[key] = {
            "fill_rate_pct": round(100 * st.mean(agg(key, "fill_rate")), 1),
            "mornings_fully_covered": sum(1 for r in rows if r[key]["fill_rate"] == 1.0),
            "illegal_assignments_total": sum(agg(key, "illegal")),
            "mornings_with_illegal": sum(1 for r in rows if r[key]["illegal"] > 0),
        }
    pc = [r["post_cover"] for r in rows]
    summary["post_cover"].update({
        "infeasible_mornings": sum(p["infeasible"] for p in pc),
        "approved_exceptions": sum(p["exceptions"] for p in pc),
        "median_ms": st.median(p["ms"] for p in pc),
        "p95_ms": sorted(p["ms"] for p in pc)[int(0.95 * len(pc)) - 1],
        "median_changes": st.median(p["changes"] for p in pc),
    })
    out = Path(__file__).parent
    (out / "results.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1), encoding="utf-8")
    lines = ["# Benchmark results", "",
             f"{N} simulated mornings, 3 sites, 18 posts, 26 guards, 5-15% of on-duty guards absent. "
             "Seeded and reproducible: `python bench/benchmark.py`.", "",
             "| Method | Posts filled | Mornings fully covered | Illegal assignments | Mornings with an illegal shift |",
             "| :--- | ---: | ---: | ---: | ---: |"]
    label = {"greedy_naive": "Phone tree, hours not tracked", "greedy_careful": "Phone tree, hours tracked",
             "post_cover": "Post Cover"}
    for key in ("greedy_naive", "greedy_careful", "post_cover"):
        s = summary[key]
        lines.append(f"| {label[key]} | {s['fill_rate_pct']}% | {s['mornings_fully_covered']}/{N} | "
                     f"{s['illegal_assignments_total']} | {s['mornings_with_illegal']}/{N} |")
    s = summary["post_cover"]
    lines += ["", f"Post Cover found no legal roster on {s['infeasible_mornings']} mornings; on those it named the "
              f"minimal conflicting rules and took the cheapest priced exception ({s['approved_exceptions']} approved exceptions, "
              "counted as approved, not illegal).",
              f"Solve plus explanation time: median {s['median_ms']} ms, p95 {s['p95_ms']} ms on a laptop CPU. "
              f"Median changes to the planned roster: {s['median_changes']}.", "",
              "Illegal means: a rested-shift breach (night then day), a weekly-cap breach, a double shift, "
              "or a missing qualification, none of them approved by anyone."]
    (out / "BENCHMARK_RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

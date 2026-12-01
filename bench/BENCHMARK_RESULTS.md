# Benchmark results

30 simulated mornings, 3 sites, 18 posts, 26 guards, 5-15% of on-duty guards absent. Seeded and reproducible: `python bench/benchmark.py`.

| Method | Posts filled | Mornings fully covered | Illegal assignments | Mornings with an illegal shift |
| :--- | ---: | ---: | ---: | ---: |
| Phone tree, hours not tracked | 100.0% | 30/30 | 33 | 22/30 |
| Phone tree, hours tracked | 98.3% | 24/30 | 0 | 0/30 |
| Post Cover | 99.1% | 28/30 | 0 | 0/30 |

Post Cover found no legal roster on 3 mornings; on those it named the minimal conflicting rules and took the cheapest priced exception (3 approved exceptions, counted as approved, not illegal).
Solve plus explanation time: median 38.65 ms, p95 2238.2 ms on a laptop CPU. Median changes to the planned roster: 2.0.

Illegal means: a rested-shift breach (night then day), a weekly-cap breach, a double shift, or a missing qualification, none of them approved by anyone.

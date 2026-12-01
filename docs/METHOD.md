# Method: from "infeasible" to a sentence a supervisor can act on

## Model

Binary variable x[g, s] = guard g takes slot s today. Each slot needs exactly one guard; each guard takes at most one slot.

Rules are named groups, each switched by a literal:

| Rule | Meaning | Bendable |
| :--- | :--- | :--- |
| `cover:<slot>` | the post must be covered | yes, at the client SLA penalty |
| `female:<slot>`, `fire:<slot>`, `armed:<slot>` | qualification of the post | never |
| `rest:<guard>` | worked last night, cannot start at 8 AM | never |
| `single:<guard>` | no double shift | never |
| `week:<guard>` | weekly cap (60 h with consent) | yes, with approval, at double wages |
| `travel:<guard>` | home within 35 km | yes, with approval, at the fare |

## Repair

If all rules can hold (an exact HiGHS feasibility check), HiGHS minimises: changes to the planned roster (Rs 150 each as a soft cost), travel fare, and overtime at double wages for hours beyond the 48 h regular week.

## Explanation

If not, CP-SAT is solved with every rule literal as an assumption. Its sufficient-assumptions core is a set of rules that cannot all hold. A deletion filter then drops each rule in turn and keeps the drop if the rest is still infeasible (each check is an exact HiGHS MILP, a few milliseconds). The result is a minimal conflicting set: removing any one rule makes a legal roster possible.

In the demo the minimal set is 14 rules: both women-only frisking posts, seven women resting after night duty, Kavya already on the other frisking post, and Farah and Pooja at the weekly cap. Only `cover` and `week` are bendable, so the options are: Farah over the cap, Pooja over the cap, or leave one frisking post uncovered. Each is priced by re-optimising with only that rule relaxed (Rs 4,748, Rs 4,916, Rs 5,380).

## Why the model never does arithmetic

The model receives the conflict as a sentence-ready summary and the options with their rupee amounts, and is instructed to read numbers only from tool results. It chooses words and language; the engine chooses guards and computes money.

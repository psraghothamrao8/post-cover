# Evaluation

## Benchmark design

- 30 mornings. Each re-draws who worked last night and each guard's hours so far this week (seeded), plans the day, then removes 5 to 15% of the on-duty guards.
- Baselines model the officer's phone tree: keep everyone else where planned and call the nearest free qualified guard (gender, fire training, licence checked). The naive variant cannot track hours or rest in his head; the careful variant refuses anyone resting or at the cap but never reshuffles other guards.
- Illegal means an unapproved breach: night-then-day without rest, weekly cap, double shift, or a missing qualification.

## Results

See [../bench/BENCHMARK_RESULTS.md](../bench/BENCHMARK_RESULTS.md). The phone tree that does not track hours covers every post but puts someone on an illegal shift on 22 of 30 mornings. Tracking hours removes the breaches but leaves a post open on 6 mornings, because it never moves a guard to make room. Post Cover covers 28 of 30 mornings fully with no breaches; on the other mornings it explains the conflict and takes a priced, approved exception.

## Live run (recorded demo)

- 2 interruptions handled, 3 languages (Hinglish officer, Kannada and Hindi guard calls), 2 parallel outbound calls, 1 approval, 1 commit.
- Solver and explanation inside the call: 384 ms for the full repair call including the conflict search.
- Voice cost for the whole morning at Gemini Live list price: about Rs 2.91.

## Limits of this evaluation

The scenario and absences are synthetic. Time saved for a real field officer was not measured; the next step is a pilot with one agency to measure time to fill and breaches against their current registers.

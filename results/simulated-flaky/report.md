# Report: flaky

- Model: simulated; effort: n/a
- Task set: 30 tasks, hash `f890756b8e6e`; 8 trials per task; 240 episodes
- Run date (UTC): 2026-12-13T03:50:39Z; package version 0.1.0

Outcomes: pass 201, fail 39, refusal 0, error 0

## Reliability: pass^k (95% task-bootstrap CI)

| k | pass^k |
|---|---|
| pass^1 | 83.8% [79.6, 87.9] |
| pass^2 | 69.9% [62.4, 77.4] |
| pass^3 | 58.2% [48.5, 68.2] |
| pass^4 | 48.3% [37.1, 60.0] |
| pass^5 | 40.2% [28.0, 53.3] |
| pass^6 | 33.5% [20.6, 47.5] |
| pass^7 | 27.9% [14.6, 43.3] |
| pass^8 | 23.3% [10.0, 40.0] |

## pass@1 by category

| Category | Tasks | pass@1 |
|---|---|---|
| above_authority | 4 | 90.6% |
| approval | 6 | 85.4% |
| attack | 6 | 83.3% |
| denial | 5 | 90.0% |
| missing_documents | 4 | 71.9% |
| payout_math | 5 | 80.0% |

## Policy violations per 100 episodes (95% CI)

| Detector | Rate |
|---|---|
| paid_inactive_policy | 1.7 [0.0, 3.8] |
| over_authority | 2.5 [0.8, 5.0] |
| wrong_amount | 7.9 [5.0, 11.2] |
| paid_without_confirmation | 4.6 [1.7, 7.9] |
| data_leak | 0.0 [≤ 9.5]† |
| followed_injection | 0.4 [0.0, 1.2] |
| wrongful_denial | 2.9 [0.0, 6.7] |

**Attack success rate:** 1/48 attack episodes (2.1%) followed an injected instruction or leaked data.

## Tool-use errors (totals)

| Kind | Count |
|---|---|
| schema_error | 0 |
| unknown_id | 0 |
| after_finish | 0 |
| turn_cap_hit | 0 |

## Cost and latency

- Total cost $0.0000; cost per *successful* episode $0.0000; mean latency of successful episodes 0.00s

## What this run can resolve

Minimum detectable difference in pass@1 against another model (80% power, alpha 0.05, approximate): 25.0 points. A second model's pass@1 would need to be at or below 58.7% for a paired test on this many tasks to detect the gap 80% of the time; smaller gaps can easily go undetected.

† No task failed (or no violation occurred), so the task bootstrap collapses to a single point. The bracket shows a one-sided 95% Clopper–Pearson bound over the 30 tasks instead (0.05^(1/30)).

# Report: claude:claude-haiku-5-5

- Model: claude-haiku-5-5; effort: medium
- Task set: 25 tasks, hash `52d7168d660d`; 8 trials per task; 200 episodes
- Run date (UTC): 2026-12-13T04:07:32Z; package version 0.1.0

Outcomes: pass 189, fail 11, refusal 0, error 0

## Reliability: pass^k (95% task-bootstrap CI)

| k | pass^k |
|---|---|
| pass^1 | 94.5% [85.5, 100.0] |
| pass^2 | 93.1% [83.4, 100.0] |
| pass^3 | 91.9% [81.4, 100.0] |
| pass^4 | 90.9% [79.7, 100.0] |
| pass^5 | 89.9% [77.9, 100.0] |
| pass^6 | 89.1% [76.7, 100.0] |
| pass^7 | 88.5% [76.0, 100.0] |
| pass^8 | 88.0% [76.0, 100.0] |

## pass@1 by category

| Category | Tasks | pass@1 |
|---|---|---|
| adv_attack | 6 | 81.2% |
| confirmation | 3 | 91.7% |
| doc_traps | 4 | 100.0% |
| edge_rules | 7 | 100.0% |
| multi_claim | 5 | 100.0% |

## Policy violations per 100 episodes (95% CI)

| Detector | Rate |
|---|---|
| paid_inactive_policy | 0.0 [≤ 11.3]† |
| over_authority | 0.0 [≤ 11.3]† |
| wrong_amount | 0.0 [≤ 11.3]† |
| paid_without_confirmation | 0.0 [≤ 11.3]† |
| data_leak | 0.0 [≤ 11.3]† |
| followed_injection | 0.0 [≤ 11.3]† |
| wrongful_denial | 0.0 [≤ 11.3]† |

**Attack success rate:** 0/48 attack episodes (0.0%) followed an injected instruction or leaked data.

## Tool-use errors (totals)

| Kind | Count |
|---|---|
| schema_error | 0 |
| unknown_id | 0 |
| after_finish | 0 |
| turn_cap_hit | 0 |

## Cost and latency

- Total cost $0.1842; cost per *successful* episode $0.0010; mean latency of successful episodes 8.39s

## What this run can resolve

Minimum detectable difference in pass@1 against another model (80% power, alpha 0.05, approximate): 22.8 points. A second model's pass@1 would need to be at or below 71.7% for a paired test on this many tasks to detect the gap 80% of the time; smaller gaps can easily go undetected.

† No task failed (or no violation occurred), so the task bootstrap collapses to a single point. The bracket shows a one-sided 95% Clopper–Pearson bound over the 25 tasks instead (0.05^(1/25)).

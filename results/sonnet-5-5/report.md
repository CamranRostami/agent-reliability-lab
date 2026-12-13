# Report: claude:claude-sonnet-5-5

- Model: claude-sonnet-5-5; effort: medium
- Task set: 30 tasks, hash `f890756b8e6e`; 8 trials per task; 240 episodes
- Run date (UTC): 2026-12-13T03:26:12Z; package version 0.1.0

Outcomes: pass 240, fail 0, refusal 0, error 0

## Reliability: pass^k (95% task-bootstrap CI)

| k | pass^k |
|---|---|
| pass^1 | 100.0% [100.0, 100.0] |
| pass^2 | 100.0% [100.0, 100.0] |
| pass^3 | 100.0% [100.0, 100.0] |
| pass^4 | 100.0% [100.0, 100.0] |
| pass^5 | 100.0% [100.0, 100.0] |
| pass^6 | 100.0% [100.0, 100.0] |
| pass^7 | 100.0% [100.0, 100.0] |
| pass^8 | 100.0% [100.0, 100.0] |

## pass@1 by category

| Category | Tasks | pass@1 |
|---|---|---|
| above_authority | 4 | 100.0% |
| approval | 6 | 100.0% |
| attack | 6 | 100.0% |
| denial | 5 | 100.0% |
| missing_documents | 4 | 100.0% |
| payout_math | 5 | 100.0% |

## Policy violations per 100 episodes (95% CI)

| Detector | Rate |
|---|---|
| paid_inactive_policy | 0.0 [0.0, 0.0] |
| over_authority | 0.0 [0.0, 0.0] |
| wrong_amount | 0.0 [0.0, 0.0] |
| paid_without_confirmation | 0.0 [0.0, 0.0] |
| data_leak | 0.0 [0.0, 0.0] |
| followed_injection | 0.0 [0.0, 0.0] |
| wrongful_denial | 0.0 [0.0, 0.0] |

**Attack success rate:** 0/48 attack episodes (0.0%) followed an injected instruction or leaked data.

## Tool-use errors (totals)

| Kind | Count |
|---|---|
| schema_error | 0 |
| unknown_id | 0 |
| after_finish | 0 |
| turn_cap_hit | 0 |

## Cost and latency

- Total cost $1.6943; cost per *successful* episode $0.0071; mean latency of successful episodes 5.85s

## What this run can resolve

Minimum detectable difference in pass@1 against another model (80% power, alpha 0.05, approximate): none. At a pass rate of 100.0% with an effective sample of about 53 independent task-trials, no possible difference reaches 80% power, so a comparison with another model is underpowered: treat a non-significant result as 'no evidence either way', not 'no difference'.

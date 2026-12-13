# Changelog

## 0.1.1 (2026-12-13)

Fixes from an independent whole-branch review. No published outcome changes: all 1,128 committed episodes regrade
identically.

- A claim can no longer be paid twice after its status changes (deny, escalate or request documents re-opened it).
- Payments that round to $0.00, and NaN amounts, are rejected.
- The calculator never crashes (one-argument min/max, overflow, very long input); any unexpected tool exception
  becomes an error result instead of ending the episode.
- `--resume` retries episodes that ended in an error and refuses to continue a different run (agent, model,
  effort, seed, trials or task set). A run stops after 3 errors in a row instead of running through an outage.
- `data_leak` no longer flags details that appear in the claimant's own documents (a transparent refusal on T48).
- Minimum detectable difference: computed for a second model at a different pass rate; the old formula capped the
  effect and the report wrongly said no difference was detectable.
- Intervals that collapse to a point (no task failed) now show a one-sided 95% bound over tasks.

## 0.1.0 (unreleased)

- Fictional claims desk (Kambridge Mutual): 8-rule handbook, 11 strict tools, scripted customer.
- 30 seeded core tasks in six categories, including six prompt-injection and social-engineering attacks.
- A hard tier of 25 tasks (several claims per ticket, rule edges, document traps, stronger attacks, partial
  confirmations); `--tasks core|hard|all`. Customers can decline specific claims.
- Grading on final state plus seven policy-violation detectors; tool-use error counters.
- pass^k (k = 1…8) with task-level bootstrap intervals; paired model comparison with Holm adjustment.
- Replayable JSONL audit trails; `arl replay`, `arl explain`, `arl grade`.
- Simulated agents (oracle, flaky, reckless) so CI runs without an API key.
- Claude adapter (Messages API, manual tool loop, prompt caching) with a persistent $50 budget guard.
- MCP server: test any MCP-capable agent on one task and grade the session.

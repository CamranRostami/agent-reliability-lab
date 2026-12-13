# Changelog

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

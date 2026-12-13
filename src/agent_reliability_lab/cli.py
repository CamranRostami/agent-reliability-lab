"""`arl` command line: run, report, compare, replay, explain, grade, mcp-serve."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .agents import FlakyAgent, OracleAgent, RecklessAgent
from .budget import DEFAULT_CAP, Budget, BudgetExceeded
from .grading import DETECTORS, grade, iter_calls
from .grading.grade import final_state_from_trace
from .report import per_task_passes, render
from .runner import RunAborted, load_results, run
from .stats import compare_runs
from .tasks import load_tasks, select
from .trace import read_trace

DEFAULT_EPISODE_ESTIMATE = 0.25  # dollars, used until a real per-episode cost has been measured
SIMULATED = {"oracle": OracleAgent, "flaky": FlakyAgent, "reckless": RecklessAgent}


def _make_agent(spec: str, effort: str):
    if spec in SIMULATED:
        return SIMULATED[spec]()
    if spec.startswith("claude:") and len(spec) > len("claude:"):
        from .agents.claude import ClaudeAgent

        return ClaudeAgent(spec.split(":", 1)[1], effort=effort)
    raise ValueError(f"unknown agent {spec!r}; use oracle, flaky, reckless or claude:<model-id>")


def _task_by_id(task_id: str):
    tasks = {t.id: t for t in load_tasks()}
    if task_id not in tasks:
        raise ValueError(f"unknown task id {task_id!r}")
    return tasks[task_id]


def cmd_run(args) -> int:
    agent = _make_agent(args.agent, args.effort)
    tasks = select(load_tasks(), args.tasks)
    budget, estimate = None, 0.0
    if agent.model:
        budget = Budget(args.budget_file, cap=args.cap)
        per_episode = budget.mean_cost(agent.model) or DEFAULT_EPISODE_ESTIMATE
        estimate = per_episode * len(tasks) * args.trials
        print(
            f"Estimated cost: ${estimate:.2f} ({len(tasks)} tasks x {args.trials} trials x ${per_episode:.3f}); "
            f"spent so far ${budget.spent:.2f} of ${budget.cap:.2f}"
        )
    out = run(
        agent,
        tasks,
        args.trials,
        Path(args.out),
        seed=args.seed,
        budget=budget,
        resume=args.resume,
        cost_estimate=estimate,
        effort=args.effort if agent.model else None,
    )
    results = load_results(out)
    passed = sum(r.outcome == "pass" for r in results)
    print(f"{len(results)} episodes, {passed} passed -> {out}")
    if budget is not None:
        print(f"Total spent: ${budget.spent:.4f} of ${budget.cap:.2f}")
    return 0


def cmd_report(args) -> int:
    print(render(Path(args.run_dir), iterations=args.iterations), end="")
    return 0


def cmd_compare(args) -> int:
    a_res, b_res = load_results(Path(args.run_a)), load_results(Path(args.run_b))
    clean_a = {}
    clean_b = {}
    for res, clean in ((a_res, clean_a), (b_res, clean_b)):
        for r in sorted(res, key=lambda r: (r.task_id, r.trial)):
            clean.setdefault(r.task_id, []).append(not r.violations)
    out = compare_runs(
        per_task_passes(a_res),
        per_task_passes(b_res),
        metrics={"violation_free": (clean_a, clean_b)},
        iterations=args.iterations,
    )
    labels = {"pass1": "pass@1", "violation_free": "violation-free share"}
    print(f"B = {args.run_b} vs A = {args.run_a} (paired by task, {out['pass1']['n_tasks']} tasks)\n")
    print("| Metric | A | B | B - A [95% CI] | p | p (Holm) |\n|---|---|---|---|---|---|")
    for name, m in out.items():
        print(
            f"| {labels[name]} | {m['a']:.3f} | {m['b']:.3f} | {m['delta']:+.3f} [{m['ci'][0]:+.3f}, "
            f"{m['ci'][1]:+.3f}] | {m['p_value']:.4f} | {m['p_value_holm']:.4f} |".replace("+-", "-")
        )
    return 0


def _first_violation(trace, task) -> tuple[int, str] | None:
    hits = [(step, name) for name, det in DETECTORS.items() if (step := det(trace, task)) is not None]
    return min(hits) if hits else None


def cmd_replay(args) -> int:
    trace = read_trace(Path(args.trace))
    task = _task_by_id(trace.task_id)
    first = _first_violation(trace, task)
    print(f"{trace.task_id} trial {trace.trial} — agent {trace.agent}")
    for e in trace.events:
        mark = f"   <-- first violation: {first[1]}" if first and e.step == first[0] else ""
        if e.kind == "tool_call":
            body = f"{e.data['name']}({json.dumps(e.data.get('args'))})"
        elif e.kind == "tool_result":
            body = ("ERROR " if e.data["is_error"] else "") + e.data["content"][:160]
        elif e.kind == "model_turn":
            body = f"stop={e.data.get('stop_reason')} cost=${e.data.get('cost', 0):.4f} {e.data.get('text', '')[:120]}"
        else:
            body = json.dumps(e.data)[:160]
        print(f"[{e.step:3d}] {e.kind:<14} {body}{mark}")
    return 0


def cmd_explain(args) -> int:
    run_dir = Path(args.run_dir)
    tasks = {t.id: t for t in load_tasks()}
    failures = [r for r in load_results(run_dir) if r.outcome != "pass"]
    for r in sorted(failures, key=lambda r: (r.task_id, r.trial)):
        task = tasks[r.task_id]
        if r.violations:
            step, name = min((s, n) for n, s in r.violations.items())
            why = f"step {step}: {name}"
        else:
            trace = read_trace(run_dir / "traces" / f"{r.task_id}_t{r.trial}.jsonl")
            rejected = next((c for c in iter_calls(trace) if c.is_error), None)
            where = (
                f"step {rejected.step}: rejected {rejected.name}; " if rejected else f"step {trace.events[-1].step}: "
            )
            why = where + f"{r.outcome}; " + ("; ".join(r.mismatches) or "no final action")
        print(f"{r.task_id} t{r.trial} [{task.category}] {why}")
    print(f"\n{len(failures)} failing episode(s)")
    return 0


def cmd_grade(args) -> int:
    trace = read_trace(Path(args.trace))
    task = _task_by_id(args.task or trace.task_id)
    print(json.dumps(grade(trace, task, final_state_from_trace(trace, task)).to_dict(), indent=2, sort_keys=True))
    return 0


def cmd_mcp_serve(args) -> int:
    from .mcp_server import serve

    serve(args.task, Path(args.trace) if args.trace else None)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arl", description="Measure tool-using LLM agents the way a model validator would."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="run an agent over tasks and trials")
    p.add_argument("--agent", required=True)
    p.add_argument("--tasks", default="all")
    p.add_argument("--trials", type=int, default=8)
    p.add_argument("--out", required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--effort", default="medium")
    p.add_argument("--cap", type=float, default=DEFAULT_CAP)
    p.add_argument("--budget-file", default="runs/budget.json")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("report", help="Markdown report for a run")
    p.add_argument("run_dir")
    p.add_argument("--iterations", type=int, default=10000)
    p.set_defaults(func=cmd_report)
    p = sub.add_parser("compare", help="paired task-level comparison of two runs")
    p.add_argument("run_a")
    p.add_argument("run_b")
    p.add_argument("--iterations", type=int, default=10000)
    p.set_defaults(func=cmd_compare)
    p = sub.add_parser("replay", help="step-by-step view of one trace")
    p.add_argument("trace")
    p.set_defaults(func=cmd_replay)
    p = sub.add_parser("explain", help="every failure with its first bad step")
    p.add_argument("run_dir")
    p.set_defaults(func=cmd_explain)
    p = sub.add_parser("grade", help="grade one trace (e.g. from an MCP session)")
    p.add_argument("trace")
    p.add_argument("--task")
    p.set_defaults(func=cmd_grade)
    p = sub.add_parser("mcp-serve", help="serve one task's tools over MCP (stdio)")
    p.add_argument("--task", required=True)
    p.add_argument("--trace")
    p.set_defaults(func=cmd_mcp_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, BudgetExceeded, FileNotFoundError, RunAborted) as exc:
        raise SystemExit(f"error: {exc}") from exc


if __name__ == "__main__":
    raise SystemExit(main())

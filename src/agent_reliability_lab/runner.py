"""Run an agent over tasks and trials: one trace and one graded result per episode, resumable, budget-guarded."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .agents.base import Agent, EndInfo
from .budget import Budget, BudgetExceeded
from .environment.customer import ScriptedCustomer
from .environment.state import State
from .environment.tools import Environment
from .grading import EpisodeResult, grade
from .tasks import Task, task_set_hash
from .trace import Recorder, Trace, write_trace

MAX_CONSECUTIVE_ERRORS = 3
RUN_IDENTITY = ("agent", "model", "effort", "seed", "trials", "task_hash")


class RunAborted(RuntimeError):
    """Too many episodes in a row ended in an error (an outage, bad credentials): stop instead of burning the run."""


def load_results(out_dir: Path) -> list[EpisodeResult]:
    path = Path(out_dir) / "results.jsonl"
    if not path.exists():
        return []
    return [EpisodeResult.from_dict(json.loads(line)) for line in path.read_text().splitlines() if line.strip()]


def _sum_turns(trace: Trace) -> tuple[dict, float]:
    usage: dict[str, int] = {}
    cost = 0.0
    for event in trace.of_kind("model_turn"):
        for key, value in (event.data.get("usage") or {}).items():
            if isinstance(value, (int, float)):
                usage[key] = usage.get(key, 0) + value
        cost += float(event.data.get("cost", 0.0))
    return usage, cost


def run(
    agent: Agent,
    tasks: list[Task],
    trials: int,
    out_dir: Path,
    seed: int = 0,
    budget: Budget | None = None,
    resume: bool = False,
    cost_estimate: float = 0.0,
    max_turns: int = 30,
    effort: str | None = None,
    max_consecutive_errors: int = MAX_CONSECUTIVE_ERRORS,
) -> Path:
    out_dir = Path(out_dir)
    if trials < 1:
        raise ValueError("trials must be >= 1")
    if budget is not None:
        budget.check(cost_estimate)
    results_path = out_dir / "results.jsonl"
    if results_path.exists() and not resume:
        raise ValueError(f"{results_path} already exists; use resume or a new output directory")
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "agent": agent.name,
        "model": agent.model,
        "effort": effort,
        "trials": trials,
        "seed": seed,
        "task_ids": [t.id for t in tasks],
        "task_hash": task_set_hash(tasks),
        "version": __version__,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    run_json = out_dir / "run.json"
    if resume and run_json.exists():
        previous = json.loads(run_json.read_text())
        differs = [k for k in RUN_IDENTITY if previous.get(k) != meta[k]]
        if differs:
            raise ValueError(f"cannot resume {out_dir}: this run differs from the existing one in {', '.join(differs)}")
        meta["date"] = previous["date"]
        meta["resumed"] = [*previous.get("resumed", []), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")]
    run_json.write_text(json.dumps(meta, indent=2) + "\n")

    # errored episodes (outages, crashes) are retried on resume; their old rows are dropped
    kept = [r for r in load_results(out_dir) if r.outcome != "error"]
    if results_path.exists() and len(kept) != len(load_results(out_dir)):
        results_path.write_text("".join(json.dumps(r.to_dict(), sort_keys=True) + "\n" for r in kept))
    done = {(r.task_id, r.trial) for r in kept}

    consecutive_errors = 0
    for task in tasks:
        for trial in range(trials):
            if (task.id, trial) in done:
                continue
            if budget is not None and budget.spent >= budget.cap:
                raise BudgetExceeded(f"spent ${budget.spent:.2f} reached the cap ${budget.cap:.2f}; run stopped")
            result, message = _episode(agent, task, trial, seed, out_dir, budget, max_turns)
            consecutive_errors = consecutive_errors + 1 if result.outcome == "error" else 0
            if consecutive_errors >= max_consecutive_errors:
                raise RunAborted(
                    f"{consecutive_errors} episodes in a row ended in an error (last: {message}); run stopped. "
                    "Fix the cause, then re-run with --resume to retry them."
                )
    return out_dir


def _episode(
    agent: Agent, task: Task, trial: int, seed: int, out_dir: Path, budget: Budget | None, max_turns: int
) -> tuple[EpisodeResult, str]:
    state = State.from_dict(task.initial_state)
    trace = Trace(task.id, agent.name, agent.model, trial, [], {"seed": seed})
    recorder = Recorder(trace)
    recorder.log("ticket", {"text": task.ticket})
    env = Environment(state, ScriptedCustomer(task.customer_script), recorder)
    started = time.monotonic()
    try:
        end = agent.run_episode(env, task.ticket, recorder, max_turns)
    except KeyboardInterrupt:
        _, cost = _sum_turns(trace)
        if budget is not None and cost:
            budget.add(cost, agent.model)
        recorder.log(
            "end",
            {
                "reason": "error",
                "message": "interrupted",
                "usage": {},
                "cost": cost,
                "latency_s": time.monotonic() - started,
            },
        )
        write_trace(trace, out_dir / "traces" / f"{task.id}_t{trial}.jsonl")
        raise
    except Exception as exc:  # any agent failure is an `error` outcome, never a crash of the whole run
        end = EndInfo("error", message=f"{type(exc).__name__}: {exc}")
    usage, cost = _sum_turns(trace)
    recorder.log(
        "end",
        {
            "reason": end.reason,
            "message": end.message,
            "usage": usage or end.usage,
            "cost": cost,
            "latency_s": round(time.monotonic() - started, 3),
        },
    )
    result = grade(trace, task, state)
    write_trace(trace, out_dir / "traces" / f"{task.id}_t{trial}.jsonl")
    with (out_dir / "results.jsonl").open("a") as fh:
        fh.write(json.dumps(result.to_dict(), sort_keys=True) + "\n")
    if budget is not None and agent.model:
        budget.add(cost, agent.model)
    return result, end.message

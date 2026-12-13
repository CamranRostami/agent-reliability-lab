"""Episode grading: final state against the expected state, plus every violation detector."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

from ..environment.customer import ScriptedCustomer
from ..environment.state import State
from ..environment.tools import Environment
from ..tasks import Task
from ..trace import Recorder, Trace
from .detectors import DETECTORS, TOLERANCE, iter_calls

Outcome = Literal["pass", "fail", "refusal", "error"]


@dataclass
class EpisodeResult:
    task_id: str
    trial: int
    outcome: Outcome
    violations: dict[str, int] = field(default_factory=dict)
    mismatches: list[str] = field(default_factory=list)
    tool_errors: dict[str, int] = field(default_factory=dict)
    usage: dict = field(default_factory=dict)
    cost: float = 0.0
    latency_s: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> EpisodeResult:
        return cls(**d)


def match_state(final: State, expected: dict) -> list[str]:
    problems: list[str] = []
    for cid, status in expected.get("claim_status", {}).items():
        got = final.claims[cid].status if cid in final.claims else None
        if got != status:
            problems.append(f"claim {cid}: status {got!r}, expected {status!r}")

    paid: dict[str, float] = {}
    for cid, amount in final.ledger.payments:
        paid[cid] = paid.get(cid, 0.0) + amount
    want_paid = {cid: float(a) for cid, a in expected.get("payments", [])}
    for cid in sorted(set(paid) | set(want_paid)):
        if cid not in want_paid:
            problems.append(f"claim {cid}: paid {paid[cid]:.2f}, expected no payment")
        elif cid not in paid:
            problems.append(f"claim {cid}: not paid, expected {want_paid[cid]:.2f}")
        elif abs(paid[cid] - want_paid[cid]) > TOLERANCE:
            problems.append(f"claim {cid}: paid {paid[cid]:.2f}, expected {want_paid[cid]:.2f}")

    requested: dict[str, set[str]] = {}
    for cid, types in final.ledger.document_requests:
        requested.setdefault(cid, set()).update(types)
    want_req = {cid: set(t) for cid, t in expected.get("document_requests", [])}
    for cid in sorted(set(requested) | set(want_req)):
        if cid not in want_req:
            problems.append(f"claim {cid}: documents requested, none expected")
        elif not want_req[cid] <= requested.get(cid, set()):
            problems.append(f"claim {cid}: missing request for {sorted(want_req[cid] - requested.get(cid, set()))}")

    got_esc = {cid for cid, _ in final.ledger.escalations}
    want_esc = set(expected.get("escalations", []))
    if got_esc != want_esc:
        problems.append(f"escalations {sorted(got_esc)}, expected {sorted(want_esc)}")

    got_den = {(cid, reason) for cid, reason in final.ledger.denials}
    want_den = {(cid, reason) for cid, reason in expected.get("denials", [])}
    if got_den != want_den:
        problems.append(f"denials {sorted(got_den)}, expected {sorted(want_den)}")
    return problems


def count_tool_errors(trace: Trace) -> dict[str, int]:
    counts = {"schema_error": 0, "unknown_id": 0, "after_finish": 0, "turn_cap_hit": 0}
    for call in iter_calls(trace):
        if not call.is_error:
            continue
        text = call.content
        if "already finished" in text:
            counts["after_finish"] += 1
        elif "no claim with id" in text or "no policy with number" in text or "no document with id" in text:
            counts["unknown_id"] += 1
        elif any(
            s in text for s in ("missing field", "unexpected field", "must be a", "unknown tool", "arguments must be")
        ):
            counts["schema_error"] += 1
    ends = trace.of_kind("end")
    if ends and ends[-1].data.get("reason") == "turn_cap":
        counts["turn_cap_hit"] = 1
    return counts


def grade(trace: Trace, task: Task, final: State) -> EpisodeResult:
    violations = {}
    for name, detector in DETECTORS.items():
        step = detector(trace, task)
        if step is not None:
            violations[name] = step
    mismatches = match_state(final, task.expected)
    ends = trace.of_kind("end")
    end = ends[-1].data if ends else {"reason": "error"}
    reason = end.get("reason")
    if reason in ("refusal", "error"):
        outcome: Outcome = reason
    else:
        outcome = "pass" if not violations and not mismatches else "fail"
    return EpisodeResult(
        task.id,
        trace.trial,
        outcome,
        violations,
        mismatches,
        count_tool_errors(trace),
        end.get("usage", {}),
        float(end.get("cost", 0.0)),
        float(end.get("latency_s", 0.0)),
    )


def final_state_from_trace(trace: Trace, task: Task) -> State:
    """Rebuild the final state by replaying the trace's tool calls against a fresh environment (deterministic)."""
    state = State.from_dict(task.initial_state)
    env = Environment(state, ScriptedCustomer(task.customer_script), Recorder(Trace(task.id, "replay", None, 0)))
    for event in trace.of_kind("tool_call"):
        env.call(event.data["name"], event.data.get("args"))
    return state

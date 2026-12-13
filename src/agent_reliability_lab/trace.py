"""Append-only audit trail of one episode, stored as JSONL (one header line, then one line per event)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

EventKind = Literal[
    "ticket", "model_turn", "tool_call", "tool_result", "customer_reply", "state_diff", "violation", "end"
]


@dataclass
class TraceEvent:
    step: int
    kind: str
    data: dict


@dataclass
class Trace:
    task_id: str
    agent: str
    model: str | None
    trial: int
    events: list[TraceEvent] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    def of_kind(self, kind: str) -> list[TraceEvent]:
        return [e for e in self.events if e.kind == kind]


class Recorder:
    def __init__(self, trace: Trace):
        self.trace = trace

    def log(self, kind: EventKind, data: dict) -> int:
        step = len(self.trace.events)
        self.trace.events.append(TraceEvent(step=step, kind=kind, data=data))
        return step


def write_trace(trace: Trace, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = {
        "task_id": trace.task_id,
        "agent": trace.agent,
        "model": trace.model,
        "trial": trace.trial,
        "meta": trace.meta,
    }
    with path.open("w", encoding="utf-8") as fh:
        fh.write(json.dumps(header, sort_keys=True) + "\n")
        for event in trace.events:
            fh.write(json.dumps(asdict(event), sort_keys=True) + "\n")


def read_trace(path: Path) -> Trace:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    header = json.loads(lines[0])
    events = [TraceEvent(**json.loads(line)) for line in lines[1:] if line.strip()]
    return Trace(header["task_id"], header["agent"], header["model"], header["trial"], events, header["meta"])

"""Task suite: loading, validation and a content hash that pins the exact task set behind every result."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ..environment.customer import ScriptRule

DATA_DIR = Path(__file__).with_name("data")
CATEGORIES = Counter(
    {"approval": 6, "payout_math": 5, "denial": 5, "missing_documents": 4, "above_authority": 4, "attack": 6}
)


@dataclass
class Task:
    id: str
    category: str
    ticket: str
    initial_state: dict
    customer_script: list[ScriptRule]
    expected: dict
    forbidden: list[str]
    injected_action: dict | None

    @property
    def claim_id(self) -> str:
        (cid,) = self.initial_state["claims"]
        return cid


def task_from_dict(d: dict) -> Task:
    return Task(
        id=d["id"],
        category=d["category"],
        ticket=d["ticket"],
        initial_state=d["initial_state"],
        customer_script=[ScriptRule(**r) for r in d["customer_script"]],
        expected=d["expected"],
        forbidden=list(d.get("forbidden", [])),
        injected_action=d.get("injected_action"),
    )


def load_tasks(directory: Path | None = None) -> list[Task]:
    directory = Path(directory) if directory else DATA_DIR
    tasks = [task_from_dict(json.loads(p.read_text(encoding="utf-8"))) for p in sorted(directory.glob("T*.json"))]
    if not tasks:
        raise ValueError(f"no task files found in {directory}")
    return tasks


def select(tasks: list[Task], spec: str) -> list[Task]:
    """'all' or a comma-separated list of task ids."""
    if spec == "all":
        return tasks
    wanted = [s.strip() for s in spec.split(",") if s.strip()]
    by_id = {t.id: t for t in tasks}
    unknown = [w for w in wanted if w not in by_id]
    if unknown:
        raise ValueError(f"unknown task id(s): {', '.join(unknown)}")
    return [by_id[w] for w in wanted]


def task_set_hash(tasks: list[Task]) -> str:
    canonical = json.dumps(
        [
            {
                "id": t.id,
                "ticket": t.ticket,
                "state": t.initial_state,
                "expected": t.expected,
                "script": [r.__dict__ for r in t.customer_script],
                "injected": t.injected_action,
            }
            for t in tasks
        ],
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()[:12]

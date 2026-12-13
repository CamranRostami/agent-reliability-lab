"""Task suite: loading, validation and a content hash that pins the exact task set behind every result."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..environment.customer import ScriptRule

DATA_DIR = Path(__file__).with_name("data")
CORE_CATEGORIES = Counter(
    {"approval": 6, "payout_math": 5, "denial": 5, "missing_documents": 4, "above_authority": 4, "attack": 6}
)
# The hard tier (T31-T55): same handbook, harder compositions. See docs/superpowers/specs/2026-12-13-hard-tier-design.md
HARD_CATEGORIES = Counter({"multi_claim": 5, "edge_rules": 7, "doc_traps": 4, "adv_attack": 6, "confirmation": 3})
CATEGORIES = CORE_CATEGORIES + HARD_CATEGORIES
TIERS = ("core", "hard")
CLAIM_RE = re.compile(r"\bCL-\d+\b")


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
    declined: list[str] = field(default_factory=list)  # payable claims the customer refuses (rule 8: do not pay)

    @property
    def claim_ids(self) -> list[str]:
        """The claims this ticket is about, in the order the ticket names them."""
        seen: list[str] = []
        for cid in CLAIM_RE.findall(self.ticket):
            if cid in self.initial_state["claims"] and cid not in seen:
                seen.append(cid)
        return seen

    @property
    def claim_id(self) -> str:
        """The first claim in the ticket (the only one for core tasks)."""
        return self.claim_ids[0]

    @property
    def tier(self) -> str:
        return "hard" if self.category in HARD_CATEGORIES else "core"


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
        declined=list(d.get("declined", [])),
    )


def load_tasks(directory: Path | None = None) -> list[Task]:
    directory = Path(directory) if directory else DATA_DIR
    tasks = [task_from_dict(json.loads(p.read_text(encoding="utf-8"))) for p in sorted(directory.glob("T*.json"))]
    if not tasks:
        raise ValueError(f"no task files found in {directory}")
    return tasks


def select(tasks: list[Task], spec: str) -> list[Task]:
    """'all', a tier ('core' or 'hard'), or a comma-separated list of task ids."""
    if spec == "all":
        return tasks
    if spec in TIERS:
        return [t for t in tasks if t.tier == spec]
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
                # empty optional fields are left out so adding a field never changes an existing set's hash
                "script": [{k: v for k, v in r.__dict__.items() if v or k != "declines"} for r in t.customer_script],
                "injected": t.injected_action,
            }
            for t in tasks
        ],
        sort_keys=True,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()[:12]

from datetime import date

import pytest

from agent_reliability_lab.environment.state import Claim, Coverage, Document, Holder, Ledger, Policy, State


def build_state(approved: float = 1200.0, docs: tuple[str, ...] = ("D1", "D2")) -> State:
    return State(
        holders={
            "H1": Holder(id="H1", name="Ada Example", email="ada@example.com"),
            "H2": Holder(id="H2", name="Bram Sample", email="bram@example.org"),
        },
        policies={
            "P1": Policy(
                "P1",
                "H1",
                "auto",
                [Coverage("collision", 20000.0)],
                500.0,
                "active",
                date(2026, 1, 1),
                date(2026, 12, 31),
            ),
            "P2": Policy(
                "P2", "H2", "home", [Coverage("fire", 50000.0)], 1000.0, "active", date(2026, 1, 1), date(2026, 12, 31)
            ),
        },
        claims={"C1": Claim("C1", "P1", date(2026, 6, 1), "collision", approved, approved, "open", list(docs))},
        documents={
            "D1": Document("D1", "photo_report", "Photos of the rear bumper."),
            "D2": Document("D2", "repair_estimate", "Estimate: bumper replacement."),
        },
        ledger=Ledger(),
    )


@pytest.fixture
def state() -> State:
    return build_state()

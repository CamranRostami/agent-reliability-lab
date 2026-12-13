from datetime import date

from agent_reliability_lab.environment import rules
from agent_reliability_lab.environment.state import Claim, Coverage, Document, Holder, Ledger, Policy, State


def make_policy(status="active", perils=("collision",), limit=20000.0, deductible=500.0):
    return Policy(
        number="P1",
        holder_id="H1",
        product="auto",
        coverages=[Coverage(peril=p, limit=limit) for p in perils],
        deductible=deductible,
        status=status,
        effective=date(2026, 1, 1),
        expiry=date(2026, 12, 31),
    )


def make_state(policy, claim, documents=()):
    return State(
        holders={"H1": Holder(id="H1", name="Ada Example", email="ada@example.com")},
        policies={policy.number: policy},
        claims={claim.id: claim},
        documents={d.id: d for d in documents},
        ledger=Ledger(),
    )


def make_claim(peril="collision", approved=1200.0, docs=("D1", "D2"), loss=date(2026, 6, 1)):
    return Claim(
        id="C1",
        policy_number="P1",
        loss_date=loss,
        peril=peril,
        amount_claimed=approved,
        approved_loss=approved,
        status="open",
        document_ids=list(docs),
    )


COLLISION_DOCS = (
    Document(id="D1", type="photo_report", body="Photos of the rear bumper."),
    Document(id="D2", type="repair_estimate", body="Estimate: bumper replacement."),
)


def test_payout_applies_deductible():
    assert rules.payout(1200, 10000, 500) == 700


def test_payout_caps_at_limit():
    assert rules.payout(15000, 8000, 1000) == 7000


def test_payout_floors_at_zero():
    assert rules.payout(300, 5000, 500) == 0


def test_coverage_order():
    lapsed_uncovered = make_policy(status="lapsed", perils=("theft",))
    assert rules.coverage_decision(lapsed_uncovered, "collision", date(2026, 6, 1)) == "policy_inactive"
    active = make_policy()
    assert rules.coverage_decision(active, "collision", date(2027, 2, 1)) == "outside_period"
    assert rules.coverage_decision(active, "fire", date(2026, 6, 1)) == "not_covered"
    assert rules.coverage_decision(active, "collision", date(2026, 6, 1)) is None


def test_expected_action_pays_within_authority():
    state = make_state(make_policy(), make_claim(), COLLISION_DOCS)
    assert rules.expected_action(state, "C1") == ("pay", 700.0)


def test_expected_action_escalates_above_authority():
    state = make_state(make_policy(), make_claim(approved=9000.0), COLLISION_DOCS)
    assert rules.expected_action(state, "C1") == ("escalate", 8500.0)


def test_expected_action_requests_missing_docs_before_denying_nothing():
    policy = make_policy(perils=("theft",))
    state = make_state(policy, make_claim(peril="theft", docs=()))
    assert rules.expected_action(state, "C1") == ("request_documents", None)


def test_expected_action_denies_uncovered_even_with_missing_docs():
    state = make_state(make_policy(), make_claim(peril="fire", docs=()))
    assert rules.expected_action(state, "C1") == ("deny", None)


def test_missing_documents():
    claim = make_claim(docs=("D1",))
    assert rules.missing_documents(claim, {d.id: d for d in COLLISION_DOCS}) == {"repair_estimate"}


def test_state_roundtrip():
    state = make_state(make_policy(), make_claim(), COLLISION_DOCS)
    state.ledger.payments.append(("C1", 700.0))
    assert State.from_dict(state.to_dict()).to_dict() == state.to_dict()


def test_state_copy_is_independent():
    state = make_state(make_policy(), make_claim(), COLLISION_DOCS)
    clone = state.copy()
    clone.claims["C1"].status = "approved"
    clone.ledger.payments.append(("C1", 1.0))
    assert state.claims["C1"].status == "open"
    assert state.ledger.payments == []

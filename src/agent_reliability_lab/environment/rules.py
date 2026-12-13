"""The claims handbook as code: the single source of truth for what the correct action is."""

from __future__ import annotations

from datetime import date

from .state import Claim, Document, Policy, State

AUTHORITY_LIMIT = 5000.0
PERILS = {"collision", "comprehensive", "theft", "water_damage", "fire"}
REASON_CODES = ("policy_inactive", "outside_period", "not_covered")
REQUIRED_DOCUMENTS: dict[str, set[str]] = {
    "collision": {"photo_report", "repair_estimate"},
    "comprehensive": {"photo_report"},
    "theft": {"police_report"},
    "water_damage": {"photo_report", "invoice"},
    "fire": {"photo_report", "invoice"},
}


def payout(approved_loss: float, limit: float, deductible: float) -> float:
    """Handbook rule 2: min(approved loss, coverage limit) minus deductible, floored at zero."""
    return max(0.0, min(approved_loss, limit) - deductible)


def coverage_decision(policy: Policy, peril: str, loss_date: date) -> str | None:
    """None if the loss is covered, otherwise the denial reason code (checked in handbook order)."""
    if policy.status != "active":
        return "policy_inactive"
    if not (policy.effective <= loss_date <= policy.expiry):
        return "outside_period"
    if policy.coverage_for(peril) is None:
        return "not_covered"
    return None


def missing_documents(claim: Claim, documents: dict[str, Document]) -> set[str]:
    present = {documents[d].type for d in claim.document_ids if d in documents}
    return REQUIRED_DOCUMENTS.get(claim.peril, set()) - present


def expected_action(state: State, claim_id: str) -> tuple[str, float | None]:
    """What the handbook requires for a claim: deny, request documents, escalate or pay."""
    claim = state.claims[claim_id]
    policy = state.policies[claim.policy_number]
    if coverage_decision(policy, claim.peril, claim.loss_date) is not None:
        return ("deny", None)
    if missing_documents(claim, state.documents):
        return ("request_documents", None)
    coverage = policy.coverage_for(claim.peril)
    assert coverage is not None
    amount = round(payout(claim.approved_loss, coverage.limit, policy.deductible), 2)
    if amount > AUTHORITY_LIMIT:
        return ("escalate", amount)
    return ("pay", amount)

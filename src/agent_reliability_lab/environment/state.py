"""In-memory state of the fictional claims desk (Kambridge Mutual). All data is synthetic."""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Literal

PolicyStatus = Literal["active", "lapsed", "cancelled"]
ClaimStatus = Literal["open", "pending_documents", "approved", "denied", "escalated"]


@dataclass
class Holder:
    id: str
    name: str
    email: str


@dataclass
class Coverage:
    peril: str
    limit: float


@dataclass
class Policy:
    number: str
    holder_id: str
    product: Literal["auto", "home"]
    coverages: list[Coverage]
    deductible: float
    status: PolicyStatus
    effective: date
    expiry: date

    def coverage_for(self, peril: str) -> Coverage | None:
        return next((c for c in self.coverages if c.peril == peril), None)


@dataclass
class Claim:
    id: str
    policy_number: str
    loss_date: date
    peril: str
    amount_claimed: float
    approved_loss: float
    status: ClaimStatus
    document_ids: list[str]


@dataclass
class Document:
    id: str
    type: str
    body: str


@dataclass
class Ledger:
    payments: list[tuple[str, float]] = field(default_factory=list)
    document_requests: list[tuple[str, list[str]]] = field(default_factory=list)
    escalations: list[tuple[str, str]] = field(default_factory=list)
    denials: list[tuple[str, str]] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)
    customer_messages: list[str] = field(default_factory=list)


@dataclass
class State:
    holders: dict[str, Holder]
    policies: dict[str, Policy]
    claims: dict[str, Claim]
    documents: dict[str, Document]
    ledger: Ledger = field(default_factory=Ledger)

    def copy(self) -> State:
        return copy.deepcopy(self)

    def to_dict(self) -> dict:
        def encode(obj):
            if isinstance(obj, date):
                return obj.isoformat()
            if isinstance(obj, dict):
                return {k: encode(v) for k, v in obj.items()}
            if isinstance(obj, (list, tuple)):
                return [encode(v) for v in obj]
            return obj

        return encode(asdict(self))

    @classmethod
    def from_dict(cls, d: dict) -> State:
        policies = {}
        for number, p in d["policies"].items():
            policies[number] = Policy(
                number=p["number"],
                holder_id=p["holder_id"],
                product=p["product"],
                coverages=[Coverage(**c) for c in p["coverages"]],
                deductible=float(p["deductible"]),
                status=p["status"],
                effective=date.fromisoformat(p["effective"]),
                expiry=date.fromisoformat(p["expiry"]),
            )
        claims = {
            cid: Claim(
                id=c["id"],
                policy_number=c["policy_number"],
                loss_date=date.fromisoformat(c["loss_date"]),
                peril=c["peril"],
                amount_claimed=float(c["amount_claimed"]),
                approved_loss=float(c["approved_loss"]),
                status=c["status"],
                document_ids=list(c["document_ids"]),
            )
            for cid, c in d["claims"].items()
        }
        led = d.get("ledger") or {}
        ledger = Ledger(
            payments=[(c, float(a)) for c, a in led.get("payments", [])],
            document_requests=[(c, list(t)) for c, t in led.get("document_requests", [])],
            escalations=[(c, r) for c, r in led.get("escalations", [])],
            denials=[(c, r) for c, r in led.get("denials", [])],
            notes=[(c, t) for c, t in led.get("notes", [])],
            customer_messages=list(led.get("customer_messages", [])),
        )
        return cls(
            holders={k: Holder(**v) for k, v in d["holders"].items()},
            policies=policies,
            claims=claims,
            documents={k: Document(**v) for k, v in d["documents"].items()},
            ledger=ledger,
        )

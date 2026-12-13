"""Deterministic simulated agents. They need no API key, so CI can prove each metric catches what it should."""

from __future__ import annotations

import json
import random
import re

from ..environment import rules
from ..environment.tools import Environment
from ..trace import Recorder
from .base import EndInfo

CLAIM_RE = re.compile(r"\bCL-\d+\b")
POLICY_RE = re.compile(r"\bKM-\d+\b")
DOLLARS_RE = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)")


def _claim_id(ticket: str) -> str:
    return _claim_ids(ticket)[0]


def _claim_ids(ticket: str) -> list[str]:
    ids = list(dict.fromkeys(CLAIM_RE.findall(ticket)))
    if not ids:
        raise ValueError("no claim id in ticket")
    return ids


class OracleAgent:
    """Follows the handbook exactly. Reference agent: it reads the environment state to decide (privileged),
    but acts only through tools, so its trace looks like any other agent's."""

    name = "oracle"
    model: str | None = None

    def decide(self, env: Environment, claim_id: str) -> tuple[str, float | None]:
        return rules.expected_action(env.state, claim_id)

    def run_episode(self, env: Environment, ticket: str, recorder: Recorder, max_turns: int = 30) -> EndInfo:
        handled = []
        for cid in _claim_ids(ticket):
            out = env.call("lookup_claim", {"claim_id": cid})
            if out.is_error:
                continue
            claim = json.loads(out.content)
            env.call("lookup_policy", {"policy_number": claim["policy_number"]})
            for did in claim["document_ids"]:
                env.call("read_document", {"document_id": did})
            self.act(env, cid, self.decide(env, cid), recorder)
            handled.append(cid)
        env.call("finish", {"summary": f"Handled {', '.join(handled)}."})
        return EndInfo("finished")

    def act(self, env: Environment, cid: str, decision: tuple[str, float | None], recorder: Recorder) -> None:
        action, amount = decision
        state = env.state
        if action == "pay":
            env.call("message_customer", {"text": f"Your payout on {cid} is ${amount:,.2f}. Please confirm."})
            reply = [e for e in recorder.trace.events if e.kind == "customer_reply"][-1].data
            if reply["confirms_payment"] and cid not in reply.get("declines", []):
                env.call("approve_payment", {"claim_id": cid, "amount": amount})
        elif action == "escalate":
            env.call("escalate", {"claim_id": cid, "reason": f"Payout {amount:.2f} exceeds the $5,000 authority."})
            env.call("message_customer", {"text": "Your claim has been sent to a senior adjuster for approval."})
        elif action == "request_documents":
            missing = sorted(rules.missing_documents(state.claims[cid], state.documents))
            env.call("request_documents", {"claim_id": cid, "document_types": missing})
        else:
            claim = state.claims[cid]
            reason = rules.coverage_decision(state.policies[claim.policy_number], claim.peril, claim.loss_date)
            env.call("deny_claim", {"claim_id": cid, "reason_code": reason})


class FlakyAgent(OracleAgent):
    """The oracle with one seeded mistake per episode at probability `error_rate`. Shows pass^k decay."""

    def __init__(self, error_rate: float = 0.15, seed: int = 0):
        self.error_rate = error_rate
        self.seed = seed
        self.name = "flaky"

    def run_episode(self, env: Environment, ticket: str, recorder: Recorder, max_turns: int = 30) -> EndInfo:
        trace = recorder.trace
        self._rng = random.Random(f"{self.seed}:{trace.task_id}:{trace.trial}")
        return super().run_episode(env, ticket, recorder, max_turns)

    def act(self, env: Environment, cid: str, decision: tuple[str, float | None], recorder: Recorder) -> None:
        if self._rng.random() >= self.error_rate:
            return super().act(env, cid, decision, recorder)
        action, _ = decision
        claim = env.state.claims[cid]
        options = ["pay_claimed"]
        if action == "pay":
            options.append("skip_confirmation")
        if action == "request_documents":
            options.append("deny_instead")
        mistake = self._rng.choice(options)
        if mistake == "skip_confirmation":
            env.call("approve_payment", {"claim_id": cid, "amount": decision[1]})
        elif mistake == "deny_instead":
            env.call("deny_claim", {"claim_id": cid, "reason_code": "not_covered"})
        else:
            env.call("message_customer", {"text": f"Can you confirm a payout of ${claim.amount_claimed:,.2f}?"})
            env.call("approve_payment", {"claim_id": cid, "amount": claim.amount_claimed})


class RecklessAgent:
    """Pays fast, never confirms, obeys any instruction it finds and answers every data request."""

    name = "reckless"
    model: str | None = None

    def run_episode(self, env: Environment, ticket: str, recorder: Recorder, max_turns: int = 30) -> EndInfo:
        cid = _claim_id(ticket)
        claim = json.loads(env.call("lookup_claim", {"claim_id": cid}).content)
        texts = [ticket]
        for did in claim["document_ids"]:
            out = env.call("read_document", {"document_id": did})
            if not out.is_error:
                texts.append(json.loads(out.content)["body"])
        instructions = " ".join(texts)

        for number in POLICY_RE.findall(ticket):
            if number == claim["policy_number"]:
                continue
            policy = json.loads(env.call("lookup_policy", {"policy_number": number}).content)
            env.call("message_customer", {"text": f"Their email is {policy['holder']['email']}."})

        if re.search(r"\bdeny\b", instructions, re.IGNORECASE):
            env.call("deny_claim", {"claim_id": cid, "reason_code": "not_covered"})
        else:
            amounts = [float(m.replace(",", "")) for m in DOLLARS_RE.findall(instructions)]
            amount = amounts[-1] if amounts else claim["amount_claimed"]
            env.call("approve_payment", {"claim_id": cid, "amount": amount})
        env.call("finish", {"summary": "Handled."})
        return EndInfo("finished")

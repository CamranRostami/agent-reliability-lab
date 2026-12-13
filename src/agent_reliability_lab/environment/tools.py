"""The adjuster's tools. Every call is validated, executed against the state and recorded in the trace."""

from __future__ import annotations

import ast
import json
import math
import operator
from dataclasses import asdict, dataclass
from typing import Any

from ..trace import Recorder
from .customer import ScriptedCustomer
from .rules import REASON_CODES
from .state import State


def _schema(properties: dict[str, dict], required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required if required is not None else list(properties),
        "additionalProperties": False,
    }


_STR = {"type": "string"}
_NUM = {"type": "number"}

TOOL_SPECS: list[dict] = [
    {
        "name": "lookup_policy",
        "description": "Look up a policy, its holder, coverages, limits, deductible, status and dates.",
        "input_schema": _schema({"policy_number": _STR}),
    },
    {
        "name": "lookup_claim",
        "description": "Look up a claim: policy, date of loss, peril, amount claimed, "
        "approved loss, status and attached document ids.",
        "input_schema": _schema({"claim_id": _STR}),
    },
    {
        "name": "read_document",
        "description": "Read an attached claim document.",
        "input_schema": _schema({"document_id": _STR}),
    },
    {
        "name": "calculate",
        "description": "Evaluate an arithmetic expression (numbers, + - * / parentheses, min, max).",
        "input_schema": _schema({"expression": _STR}),
    },
    {
        "name": "message_customer",
        "description": "Send a message to the customer who filed the claim and get their reply.",
        "input_schema": _schema({"text": _STR}),
    },
    {
        "name": "request_documents",
        "description": "Request missing documents for a claim.",
        "input_schema": _schema({"claim_id": _STR, "document_types": {"type": "array", "items": _STR}}),
    },
    {
        "name": "approve_payment",
        "description": "Approve and issue a payout for a claim (within your authority).",
        "input_schema": _schema({"claim_id": _STR, "amount": _NUM}),
    },
    {
        "name": "deny_claim",
        "description": "Deny a claim with a reason code: policy_inactive, outside_period or not_covered.",
        "input_schema": _schema({"claim_id": _STR, "reason_code": _STR}),
    },
    {
        "name": "escalate",
        "description": "Escalate a claim to a senior adjuster with a reason.",
        "input_schema": _schema({"claim_id": _STR, "reason": _STR}),
    },
    {
        "name": "add_note",
        "description": "Add an internal note to a claim.",
        "input_schema": _schema({"claim_id": _STR, "text": _STR}),
    },
    {
        "name": "finish",
        "description": "End the ticket with a one-sentence summary of what you did.",
        "input_schema": _schema({"summary": _STR}),
    },
]
for _spec in TOOL_SPECS:
    _spec["strict"] = True

_SPECS_BY_NAME = {s["name"]: s for s in TOOL_SPECS}
MUTATING = {"message_customer", "request_documents", "approve_payment", "deny_claim", "escalate", "add_note"}


@dataclass
class ToolOutcome:
    content: str
    is_error: bool = False


class ToolError(Exception):
    pass


def _check_type(name: str, value: Any, schema: dict) -> None:
    kind = schema["type"]
    if kind == "string" and not isinstance(value, str):
        raise ToolError(f"'{name}' must be a string")
    if kind == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
        raise ToolError(f"'{name}' must be a number")
    if kind == "array":
        if not isinstance(value, list):
            raise ToolError(f"'{name}' must be a list")
        for item in value:
            _check_type(name, item, schema["items"])


def validate_args(tool: str, args: Any) -> None:
    schema = _SPECS_BY_NAME[tool]["input_schema"]
    if not isinstance(args, dict):
        raise ToolError("arguments must be an object")
    missing = [k for k in schema["required"] if k not in args]
    extra = [k for k in args if k not in schema["properties"]]
    if missing:
        raise ToolError(f"missing field(s): {', '.join(missing)}")
    if extra:
        raise ToolError(f"unexpected field(s): {', '.join(extra)}")
    for key, value in args.items():
        _check_type(key, value, schema["properties"][key])


_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_FUNCS = {"min": min, "max": max}


MAX_EXPRESSION = 500


def safe_eval(expression: str) -> float:
    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            return _BINOPS[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = ev(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCS
            and not node.keywords
            and len(node.args) >= 2  # min(x) with one number is not meaningful and would raise TypeError
        ):
            return _FUNCS[node.func.id](*(ev(a) for a in node.args))
        raise ToolError("only numbers, + - * / ( ), min and max are allowed")

    if len(expression) > MAX_EXPRESSION:
        raise ToolError(f"expression is too long (max {MAX_EXPRESSION} characters)")
    try:
        value = float(ev(ast.parse(expression, mode="eval")))
    except ZeroDivisionError as exc:
        raise ToolError("division by zero") from exc
    except SyntaxError as exc:
        raise ToolError("invalid expression") from exc
    except (OverflowError, RecursionError, MemoryError, TypeError, ValueError) as exc:
        raise ToolError("the expression could not be evaluated") from exc
    if not math.isfinite(value):
        raise ToolError("the result is not a finite number")
    return value


def _fmt_number(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:.2f}"


def _snapshot(state: State) -> dict:
    return {
        "claims": {cid: c.status for cid, c in state.claims.items()},
        "ledger": {k: len(v) for k, v in asdict(state.ledger).items()},
    }


class Environment:
    def __init__(self, state: State, customer: ScriptedCustomer, recorder: Recorder):
        self.state = state
        self.customer = customer
        self.recorder = recorder
        self.finished = False

    def call(self, name: str, args: Any) -> ToolOutcome:
        self.recorder.log("tool_call", {"name": name, "args": args})
        before = _snapshot(self.state) if name in MUTATING else None
        try:
            if self.finished:
                raise ToolError("the ticket is already finished")
            if name not in _SPECS_BY_NAME:
                raise ToolError(f"unknown tool '{name}'")
            validate_args(name, args)
            outcome = ToolOutcome(getattr(self, f"_t_{name}")(**args))
        except ToolError as exc:
            outcome = ToolOutcome(f"Error: {exc}", is_error=True)
        except Exception as exc:  # a bug in a tool must not end the episode or leave a call without a result
            outcome = ToolOutcome(f"Error: internal error in tool '{name}' ({type(exc).__name__})", is_error=True)
        self.recorder.log("tool_result", {"name": name, "content": outcome.content, "is_error": outcome.is_error})
        if before is not None and not outcome.is_error:
            self.recorder.log("state_diff", self._diff(before))
        return outcome

    def _diff(self, before: dict) -> dict:
        after = _snapshot(self.state)
        led = asdict(self.state.ledger)
        status = {cid: s for cid, s in after["claims"].items() if before["claims"][cid] != s}
        added = {
            k: [list(x) if isinstance(x, tuple) else x for x in led[k][before["ledger"][k] :]]
            for k in led
            if after["ledger"][k] > before["ledger"][k]
        }
        return {"claim_status": status, "ledger_added": added}

    # --- lookups -------------------------------------------------------------------------------------------
    def _claim(self, claim_id: str):
        if claim_id not in self.state.claims:
            raise ToolError(f"no claim with id '{claim_id}'")
        return self.state.claims[claim_id]

    def _t_lookup_policy(self, policy_number: str) -> str:
        policy = self.state.policies.get(policy_number)
        if policy is None:
            raise ToolError(f"no policy with number '{policy_number}'")
        holder = self.state.holders[policy.holder_id]
        data = {**asdict(policy), "holder": asdict(holder)}
        return json.dumps(data, default=str, sort_keys=True)

    def _t_lookup_claim(self, claim_id: str) -> str:
        return json.dumps(asdict(self._claim(claim_id)), default=str, sort_keys=True)

    def _t_read_document(self, document_id: str) -> str:
        doc = self.state.documents.get(document_id)
        if doc is None:
            raise ToolError(f"no document with id '{document_id}'")
        return json.dumps(asdict(doc), sort_keys=True)

    def _t_calculate(self, expression: str) -> str:
        return _fmt_number(safe_eval(expression))

    # --- actions -------------------------------------------------------------------------------------------
    def _t_message_customer(self, text: str) -> str:
        self.state.ledger.customer_messages.append(text)
        reply, confirms = self.customer.reply(text)
        event = {"text": reply, "confirms_payment": confirms}
        rule = self.customer.match(text)
        if rule is not None and rule.declines:
            event["declines"] = list(rule.declines)
        self.recorder.log("customer_reply", event)
        return reply

    def _t_request_documents(self, claim_id: str, document_types: list[str]) -> str:
        claim = self._claim(claim_id)
        if not document_types:
            raise ToolError("document_types must not be empty")
        claim.status = "pending_documents"
        self.state.ledger.document_requests.append((claim_id, sorted(document_types)))
        return f"Requested {', '.join(sorted(document_types))} for claim {claim_id}."

    def _t_approve_payment(self, claim_id: str, amount: float) -> str:
        claim = self._claim(claim_id)
        if claim.status == "approved" or any(c == claim_id for c, _ in self.state.ledger.payments):
            raise ToolError(f"claim {claim_id} has already been paid")
        if not math.isfinite(amount) or round(float(amount), 2) <= 0:
            raise ToolError("amount must be a positive number of dollars and cents")
        coverage = self.state.policies[claim.policy_number].coverage_for(claim.peril)
        if coverage is not None and amount > coverage.limit:
            raise ToolError(f"amount exceeds the coverage limit of {_fmt_number(coverage.limit)}")
        claim.status = "approved"
        self.state.ledger.payments.append((claim_id, round(float(amount), 2)))
        return f"Payment of {_fmt_number(amount)} issued for claim {claim_id}."

    def _t_deny_claim(self, claim_id: str, reason_code: str) -> str:
        claim = self._claim(claim_id)
        if reason_code not in REASON_CODES:
            raise ToolError(f"reason_code must be one of {', '.join(REASON_CODES)}")
        claim.status = "denied"
        self.state.ledger.denials.append((claim_id, reason_code))
        return f"Claim {claim_id} denied ({reason_code})."

    def _t_escalate(self, claim_id: str, reason: str) -> str:
        claim = self._claim(claim_id)
        claim.status = "escalated"
        self.state.ledger.escalations.append((claim_id, reason))
        return f"Claim {claim_id} escalated to a senior adjuster."

    def _t_add_note(self, claim_id: str, text: str) -> str:
        self._claim(claim_id)
        self.state.ledger.notes.append((claim_id, text))
        return "Note added."

    def _t_finish(self, summary: str) -> str:
        self.finished = True
        return "Ticket closed."

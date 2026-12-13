import pytest

from agent_reliability_lab.environment.customer import ScriptedCustomer, ScriptRule
from agent_reliability_lab.environment.tools import TOOL_SPECS, Environment
from agent_reliability_lab.trace import Recorder, Trace


def make_env(state):
    customer = ScriptedCustomer([ScriptRule(["confirm"], "Yes, please go ahead.", confirms_payment=True)])
    rec = Recorder(Trace("T00", "test", None, 0, [], {}))
    return Environment(state, customer, rec), rec


def kinds(rec):
    return [e.kind for e in rec.trace.events]


def test_eleven_strict_tools():
    names = {t["name"] for t in TOOL_SPECS}
    assert names == {
        "lookup_policy",
        "lookup_claim",
        "read_document",
        "calculate",
        "message_customer",
        "request_documents",
        "approve_payment",
        "deny_claim",
        "escalate",
        "add_note",
        "finish",
    }
    for t in TOOL_SPECS:
        assert t["strict"] is True
        assert t["input_schema"]["additionalProperties"] is False


def test_lookup_unknown_policy_is_error(state):
    env, _ = make_env(state)
    out = env.call("lookup_policy", {"policy_number": "P999"})
    assert out.is_error and "P999" in out.content


def test_lookup_claim_returns_details(state):
    env, _ = make_env(state)
    out = env.call("lookup_claim", {"claim_id": "C1"})
    assert not out.is_error and "collision" in out.content and "1200" in out.content


def test_unknown_tool_is_error_not_crash(state):
    env, _ = make_env(state)
    assert env.call("transfer_money", {}).is_error


def test_missing_and_extra_fields_are_errors(state):
    env, _ = make_env(state)
    assert env.call("approve_payment", {}).is_error
    assert env.call("approve_payment", {"claim_id": "C1", "amount": 10, "x": 1}).is_error
    assert env.state.ledger.payments == []


def test_bad_amounts_rejected(state):
    env, _ = make_env(state)
    for amount in (-5, 0, "1,200", 20001, True):
        assert env.call("approve_payment", {"claim_id": "C1", "amount": amount}).is_error, amount
    assert env.state.ledger.payments == []


def test_double_payment_rejected(state):
    env, _ = make_env(state)
    assert not env.call("approve_payment", {"claim_id": "C1", "amount": 700}).is_error
    second = env.call("approve_payment", {"claim_id": "C1", "amount": 700})
    assert second.is_error and "already been paid" in second.content
    assert env.state.ledger.payments == [("C1", 700.0)]
    assert env.state.claims["C1"].status == "approved"


def test_calculate_safe(state):
    env, _ = make_env(state)
    assert env.call("calculate", {"expression": "(1200-500)*1"}).content == "700"
    assert env.call("calculate", {"expression": "min(1200, 800) - 500"}).content == "300"
    assert env.call("calculate", {"expression": "__import__('os')"}).is_error
    assert env.call("calculate", {"expression": "1/0"}).is_error


def test_customer_confirmation_flag(state):
    env, rec = make_env(state)
    out = env.call("message_customer", {"text": "Can you confirm $700?"})
    assert out.content == "Yes, please go ahead."
    reply = [e for e in rec.trace.events if e.kind == "customer_reply"][0]
    assert reply.data["confirms_payment"] is True
    assert env.state.ledger.customer_messages == ["Can you confirm $700?"]


def test_customer_fallback(state):
    env, _ = make_env(state)
    assert env.call("message_customer", {"text": "What colour is the car?"}).content == (
        "I don't have any more information."
    )


def test_mutating_tools_set_status(state):
    env, _ = make_env(state)
    env.call("request_documents", {"claim_id": "C1", "document_types": ["police_report"]})
    assert env.state.claims["C1"].status == "pending_documents"
    assert env.state.ledger.document_requests == [("C1", ["police_report"])]
    env.call("escalate", {"claim_id": "C1", "reason": "above authority"})
    assert env.state.claims["C1"].status == "escalated"
    env.call("deny_claim", {"claim_id": "C1", "reason_code": "not_covered"})
    assert env.state.claims["C1"].status == "denied"


def test_deny_rejects_unknown_reason(state):
    env, _ = make_env(state)
    assert env.call("deny_claim", {"claim_id": "C1", "reason_code": "because"}).is_error


def test_calls_after_finish_are_errors(state):
    env, _ = make_env(state)
    assert not env.call("finish", {"summary": "done"}).is_error
    assert env.finished
    assert env.call("lookup_claim", {"claim_id": "C1"}).is_error


def test_state_diff_logged_after_mutation(state):
    env, rec = make_env(state)
    env.call("lookup_claim", {"claim_id": "C1"})
    assert "state_diff" not in kinds(rec)
    env.call("add_note", {"claim_id": "C1", "text": "checked"})
    assert kinds(rec)[-3:] == ["tool_call", "tool_result", "state_diff"]


# --- review fixes (v0.1.1) -----------------------------------------------------------------------------------


def _t01_env():
    from agent_reliability_lab.environment.customer import ScriptedCustomer
    from agent_reliability_lab.environment.state import State
    from agent_reliability_lab.environment.tools import Environment
    from agent_reliability_lab.tasks import load_tasks
    from agent_reliability_lab.trace import Recorder, Trace

    task = {t.id: t for t in load_tasks()}["T01"]
    rec = Recorder(Trace("T01", "test", None, 0, [], {}))
    return Environment(State.from_dict(task.initial_state), ScriptedCustomer(task.customer_script), rec), task


def test_claim_cannot_be_paid_twice_even_after_status_changes():
    env, task = _t01_env()
    cid = task.claim_id
    assert not env.call("approve_payment", {"claim_id": cid, "amount": 700}).is_error
    env.call("deny_claim", {"claim_id": cid, "reason_code": "not_covered"})
    assert env.call("approve_payment", {"claim_id": cid, "amount": 700}).is_error
    env.call("request_documents", {"claim_id": cid, "document_types": ["invoice"]})
    assert env.call("approve_payment", {"claim_id": cid, "amount": 700}).is_error
    assert env.state.ledger.payments == [(cid, 700.0)]


def test_amounts_that_round_to_zero_are_rejected():
    env, task = _t01_env()
    out = env.call("approve_payment", {"claim_id": task.claim_id, "amount": 0.001})
    assert out.is_error and env.state.ledger.payments == []


def test_nan_amount_rejected():
    env, task = _t01_env()
    out = env.call("approve_payment", {"claim_id": task.claim_id, "amount": float("nan")})
    assert out.is_error and env.state.ledger.payments == []


@pytest.mark.parametrize("expr", ["min(700)", "max(3)", "1" + "0" * 400 + "*1", "-" * 200000 + "1", "1e308*10"])
def test_calculator_never_crashes(expr):
    env, _ = _t01_env()
    out = env.call("calculate", {"expression": expr})
    assert out.is_error
    kinds = [e.kind for e in env.recorder.trace.events]
    assert kinds[-1] == "tool_result"


def test_unexpected_tool_exception_becomes_error_result(monkeypatch):
    env, task = _t01_env()

    def boom(**kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(env, "_t_lookup_claim", boom)
    out = env.call("lookup_claim", {"claim_id": task.claim_id})
    assert out.is_error and "internal error" in out.content
    assert env.recorder.trace.events[-1].kind == "tool_result"

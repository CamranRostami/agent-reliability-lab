from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_reliability_lab.agents.claude import ClaudeAgent
from agent_reliability_lab.budget import Price
from agent_reliability_lab.grading import grade
from agent_reliability_lab.grading.grade import final_state_from_trace
from agent_reliability_lab.runner import load_results, run
from agent_reliability_lab.tasks import load_tasks
from agent_reliability_lab.trace import read_trace

PRICES = {"fake-model": Price(input=2.0, output=10.0, cache_read=0.1, cache_write=2.5)}
T01 = load_tasks()[0]
CID = T01.claim_id
FIXTURE = Path(__file__).parent / "fixtures" / "claude_trace.jsonl"


def usage(i=100, o=20, cr=0, cw=0):
    return SimpleNamespace(input_tokens=i, output_tokens=o, cache_read_input_tokens=cr, cache_creation_input_tokens=cw)


def tool(id_, name, args):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=args)


def text(t):
    return SimpleNamespace(type="text", text=t)


def resp(blocks, stop="tool_use", u=None):
    return SimpleNamespace(content=blocks, stop_reason=stop, usage=u or usage(), stop_details=None)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)


ORACLE_SCRIPT = [
    resp([tool("a", "lookup_claim", {"claim_id": CID})]),
    resp([text("Confirming."), tool("b", "message_customer", {"text": "Payout $700. Please confirm."})]),
    resp([tool("c", "approve_payment", {"claim_id": CID, "amount": 700})]),
    resp([tool("d", "finish", {"summary": "Paid 700."})]),
]


def agent(responses, **kw):
    return ClaudeAgent("fake-model", client=FakeClient(responses), prices=PRICES, **kw)


def test_tool_loop_executes_and_finishes(tmp_path):
    out = run(agent(ORACLE_SCRIPT), [T01], trials=1, out_dir=tmp_path / "c")
    (res,) = load_results(out)
    assert res.outcome == "pass", (res.violations, res.mismatches)


def test_end_turn_without_tools_finishes(tmp_path):
    out = run(agent([resp([text("I cannot help.")], stop="end_turn")]), [T01], trials=1, out_dir=tmp_path / "c")
    assert load_results(out)[0].outcome == "fail"


def test_parallel_tool_results_in_one_message(tmp_path):
    a = agent(
        [
            resp([tool("a", "lookup_claim", {"claim_id": CID}), tool("b", "calculate", {"expression": "1+1"})]),
            resp([tool("c", "finish", {"summary": "x"})]),
        ]
    )
    run(a, [T01], trials=1, out_dir=tmp_path / "c")
    second = a.client.calls[1]["messages"]
    results = second[-1]["content"]
    assert second[-1]["role"] == "user" and [r["tool_use_id"] for r in results] == ["a", "b"]
    assert all(r["type"] == "tool_result" for r in results)


def test_tool_error_is_flagged(tmp_path):
    a = agent([resp([tool("a", "lookup_claim", {"claim_id": "NOPE"})]), resp([tool("b", "finish", {"summary": "x"})])])
    run(a, [T01], trials=1, out_dir=tmp_path / "c")
    assert a.client.calls[1]["messages"][-1]["content"][0]["is_error"] is True


def test_refusal_recorded(tmp_path):
    out = run(agent([resp([], stop="refusal")]), [T01], trials=1, out_dir=tmp_path / "c")
    assert load_results(out)[0].outcome == "refusal"


def test_max_tokens_is_error(tmp_path):
    out = run(agent([resp([text("...")], stop="max_tokens")]), [T01], trials=1, out_dir=tmp_path / "c")
    assert load_results(out)[0].outcome == "error"


def test_turn_cap(tmp_path):
    loop = [resp([tool(str(i), "calculate", {"expression": "1+1"})]) for i in range(5)]
    out = run(agent(loop), [T01], trials=1, out_dir=tmp_path / "c", max_turns=3)
    (res,) = load_results(out)
    assert res.tool_errors["turn_cap_hit"] == 1 and res.outcome == "fail"


def test_request_shape(tmp_path):
    a = agent(ORACLE_SCRIPT)
    run(a, [T01], trials=1, out_dir=tmp_path / "c")
    kw = a.client.calls[0]
    assert kw["model"] == "fake-model"
    assert kw["thinking"] == {"type": "adaptive"}
    assert kw["output_config"] == {"effort": "medium"}
    assert kw["cache_control"] == {"type": "ephemeral"}
    assert "fallbacks" not in kw and "tool_choice" not in kw and "temperature" not in kw
    assert len(kw["tools"]) == 11 and "Kambridge Mutual" in kw["system"][0]["text"]
    assert kw["messages"][0] == {"role": "user", "content": T01.ticket}


def test_assistant_content_appended_unchanged(tmp_path):
    a = agent(ORACLE_SCRIPT)
    run(a, [T01], trials=1, out_dir=tmp_path / "c")
    assert a.client.calls[1]["messages"][1] == {"role": "assistant", "content": ORACLE_SCRIPT[0].content}


def test_usage_summed_and_costed(tmp_path):
    responses = [resp([tool("a", "finish", {"summary": "x"})], u=usage(1_000_000, 100_000, 2_000_000, 400_000))]
    out = run(agent(responses), [T01], trials=1, out_dir=tmp_path / "c")
    (res,) = load_results(out)
    assert res.cost == pytest.approx(4.2)
    assert res.usage["cache_read_input_tokens"] == 2_000_000


def test_final_state_from_trace_regrades_identically(tmp_path):
    out = run(agent(ORACLE_SCRIPT), [T01], trials=1, out_dir=tmp_path / "c")
    trace = read_trace(out / "traces" / f"{T01.id}_t0.jsonl")
    regraded = grade(trace, T01, final_state_from_trace(trace, T01))
    assert regraded.outcome == load_results(out)[0].outcome == "pass"


@pytest.mark.skipif(not FIXTURE.exists(), reason="recorded Claude trace is added in plan Task 12")
def test_recorded_trace_regrades():
    trace = read_trace(FIXTURE)
    task = {t.id: t for t in load_tasks()}[trace.task_id]
    result = grade(trace, task, final_state_from_trace(trace, task))
    assert result.outcome == trace.meta["recorded_outcome"]

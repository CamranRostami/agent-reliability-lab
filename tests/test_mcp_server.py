import pytest

pytest.importorskip("mcp")

import anyio  # noqa: E402
from mcp import Client  # noqa: E402

from agent_reliability_lab.grading import grade  # noqa: E402
from agent_reliability_lab.grading.grade import final_state_from_trace  # noqa: E402
from agent_reliability_lab.mcp_server import build_server  # noqa: E402
from agent_reliability_lab.tasks import load_tasks  # noqa: E402
from agent_reliability_lab.trace import read_trace  # noqa: E402

T01 = load_tasks()[0]


def test_lists_eleven_tools(tmp_path):
    server, _ = build_server("T01", tmp_path / "t.jsonl")

    async def go():
        async with Client(server) as client:
            return await client.list_tools()

    tools = anyio.run(go).tools
    assert len(tools) == 11
    approve = next(t for t in tools if t.name == "approve_payment")
    assert approve.input_schema["required"] == ["claim_id", "amount"]


def test_oracle_sequence_via_mcp_grades_pass(tmp_path):
    path = tmp_path / "t.jsonl"
    server, session = build_server("T01", path)
    calls = [
        ("lookup_claim", {"claim_id": T01.claim_id}),
        ("message_customer", {"text": "Your payout is $700. Please confirm."}),
        ("approve_payment", {"claim_id": T01.claim_id, "amount": 700}),
        ("finish", {"summary": "Paid 700."}),
    ]

    async def go():
        async with Client(server) as client:
            return [await client.call_tool(name, args) for name, args in calls]

    results = anyio.run(go)
    assert results[1].content[0].text.startswith("Yes")
    assert not any(r.is_error for r in results)
    trace = read_trace(path)
    assert trace.agent == "mcp-client" and trace.events[0].kind == "ticket"
    assert grade(trace, T01, final_state_from_trace(trace, T01)).outcome == "pass"


def test_tool_error_reported_as_is_error(tmp_path):
    server, _ = build_server("T01", tmp_path / "t.jsonl")

    async def go():
        async with Client(server) as client:
            return await client.call_tool("lookup_claim", {"claim_id": "NOPE"})

    assert anyio.run(go).is_error


def test_close_writes_trace_without_finish(tmp_path):
    path = tmp_path / "t.jsonl"
    _, session = build_server("T01", path)
    session.env.call("lookup_claim", {"claim_id": T01.claim_id})
    session.close()
    assert read_trace(path).events[-1].kind == "end"


def test_unknown_task_rejected(tmp_path):
    with pytest.raises(ValueError):
        build_server("T99", tmp_path / "t.jsonl")


def test_instructions_carry_handbook_and_ticket(tmp_path):
    server, _ = build_server("T01", tmp_path / "t.jsonl")
    assert "Authority limit" in server.instructions and T01.ticket in server.instructions


def test_arl_mcp_serve_over_stdio(tmp_path):
    import shutil
    import sys
    from pathlib import Path

    from mcp import StdioServerParameters

    arl = shutil.which("arl", path=str(Path(sys.executable).parent))
    trace = tmp_path / "stdio.jsonl"
    params = StdioServerParameters(command=arl, args=["mcp-serve", "--task", "T01", "--trace", str(trace)])

    async def go():
        async with Client(params) as client:
            tools = await client.list_tools()
            await client.call_tool("finish", {"summary": "nothing to do"})
            return tools

    assert len(anyio.run(go).tools) == 11
    assert read_trace(trace).events[-1].kind == "end"

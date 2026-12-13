from agent_reliability_lab.trace import Recorder, Trace, read_trace, write_trace


def test_trace_roundtrip(tmp_path):
    trace = Trace(task_id="T01", agent="oracle", model=None, trial=0, events=[], meta={"seed": 1})
    rec = Recorder(trace)
    rec.log("ticket", {"text": "Please handle claim C1"})
    rec.log("tool_call", {"name": "lookup_claim", "args": {"claim_id": "C1"}})
    path = tmp_path / "t.jsonl"
    write_trace(trace, path)
    assert read_trace(path) == trace


def test_steps_monotonic():
    rec = Recorder(Trace("T01", "oracle", None, 0, [], {}))
    steps = [rec.log("tool_call", {}) for _ in range(5)]
    assert steps == [0, 1, 2, 3, 4]

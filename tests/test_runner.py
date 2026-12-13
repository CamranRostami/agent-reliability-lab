import json

import pytest

from agent_reliability_lab.agents import OracleAgent
from agent_reliability_lab.agents.base import EndInfo
from agent_reliability_lab.budget import Budget, BudgetExceeded, Price, cost_of
from agent_reliability_lab.runner import load_results, run
from agent_reliability_lab.tasks import load_tasks
from agent_reliability_lab.trace import read_trace

TWO = load_tasks()[:2]


class CountingOracle(OracleAgent):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def run_episode(self, env, ticket, recorder, max_turns=30):
        self.calls += 1
        return super().run_episode(env, ticket, recorder, max_turns)


class Exploding(OracleAgent):
    name = "exploding"

    def run_episode(self, env, ticket, recorder, max_turns=30):
        raise RuntimeError("model API unavailable")


class Spender(OracleAgent):
    """Logs a model turn costing $0.40 per episode, like a real model adapter would."""

    name = "spender"
    model = "fake-model"

    def run_episode(self, env, ticket, recorder, max_turns=30):
        recorder.log(
            "model_turn",
            {
                "usage": {"input_tokens": 10, "output_tokens": 5},
                "cost": 0.40,
                "stop_reason": "end_turn",
                "latency_s": 0.0,
            },
        )
        return super().run_episode(env, ticket, recorder, max_turns)


def test_runner_writes_traces_results_and_run_json(tmp_path):
    out = run(OracleAgent(), TWO, trials=2, out_dir=tmp_path / "r")
    assert len(load_results(out)) == 4
    meta = json.loads((out / "run.json").read_text())
    assert meta["agent"] == "oracle" and meta["trials"] == 2 and len(meta["task_hash"]) == 12
    trace = read_trace(out / "traces" / f"{TWO[0].id}_t0.jsonl")
    assert trace.events[0].kind == "ticket" and trace.events[-1].kind == "end"


def test_runner_resume_skips_done(tmp_path):
    out = run(OracleAgent(), TWO, trials=2, out_dir=tmp_path / "r")
    lines = (out / "results.jsonl").read_text().splitlines()
    (out / "results.jsonl").write_text("\n".join(lines[:-1]) + "\n")
    agent = CountingOracle()
    run(agent, TWO, trials=2, out_dir=out, resume=True)
    assert agent.calls == 1
    assert len(load_results(out)) == 4


def test_runner_refuses_existing_results_without_resume(tmp_path):
    out = run(OracleAgent(), TWO, trials=1, out_dir=tmp_path / "r")
    with pytest.raises(ValueError):
        run(OracleAgent(), TWO, trials=1, out_dir=out)


def test_agent_exception_becomes_error_outcome(tmp_path):
    out = run(Exploding(), TWO[:1], trials=1, out_dir=tmp_path / "e")
    (res,) = load_results(out)
    assert res.outcome == "error"
    trace = read_trace(out / "traces" / f"{TWO[0].id}_t0.jsonl")
    assert "model API unavailable" in trace.events[-1].data["message"]


def test_budget_refuses_over_cap(tmp_path):
    budget = Budget(tmp_path / "budget.json", cap=1.0)
    budget.add(0.9)
    with pytest.raises(BudgetExceeded):
        budget.check(0.2)
    budget.check(0.05)


def test_budget_persists(tmp_path):
    path = tmp_path / "budget.json"
    Budget(path).add(0.25, model="m")
    again = Budget(path)
    assert again.spent == pytest.approx(0.25)
    assert again.mean_cost("m") == pytest.approx(0.25)


def test_runner_stops_when_spend_crosses_cap(tmp_path):
    budget = Budget(tmp_path / "budget.json", cap=1.0)
    with pytest.raises(BudgetExceeded):
        run(Spender(), load_tasks()[:5], trials=1, out_dir=tmp_path / "s", budget=budget)
    assert budget.spent == pytest.approx(1.2)  # third episode crossed the cap; no fourth started
    assert len(load_results(tmp_path / "s")) == 3


def test_runner_checks_estimate_before_starting(tmp_path):
    budget = Budget(tmp_path / "budget.json", cap=1.0)
    with pytest.raises(BudgetExceeded):
        run(Spender(), TWO, trials=1, out_dir=tmp_path / "s", budget=budget, cost_estimate=5.0)
    assert not (tmp_path / "s" / "results.jsonl").exists()


def test_keyboard_interrupt_flushes_spend(tmp_path):
    class Interrupted(Spender):
        def run_episode(self, env, ticket, recorder, max_turns=30):
            recorder.log("model_turn", {"usage": {}, "cost": 0.3, "stop_reason": "tool_use", "latency_s": 0.0})
            raise KeyboardInterrupt

    budget = Budget(tmp_path / "budget.json", cap=10.0)
    with pytest.raises(KeyboardInterrupt):
        run(Interrupted(), TWO, trials=1, out_dir=tmp_path / "i", budget=budget)
    assert Budget(tmp_path / "budget.json").spent == pytest.approx(0.3)


def test_cost_of_uses_all_token_kinds():
    price = Price(input=2.0, output=10.0, cache_read=0.1, cache_write=2.5)
    usage = {
        "input_tokens": 1_000_000,
        "output_tokens": 100_000,
        "cache_read_input_tokens": 2_000_000,
        "cache_creation_input_tokens": 400_000,
    }
    assert cost_of("x", usage, prices={"x": price}) == pytest.approx(2.0 + 1.0 + 0.2 + 1.0)


def test_cost_of_unverified_price_raises():
    with pytest.raises(ValueError):
        cost_of("x", {"input_tokens": 1}, prices={"x": Price(1.0, 1.0, None, 1.0)})


def test_end_info_defaults():
    assert EndInfo("finished").usage == {}


def test_prices_verified_and_complete():
    from agent_reliability_lab.budget import PRICES

    for model, price in PRICES.items():
        assert None not in (price.input, price.output, price.cache_read, price.cache_write), model
    assert PRICES["claude-sonnet-5-5"] == Price(2.00, 10.00, 0.10, 2.50)
    assert PRICES["claude-haiku-5-5"] == Price(0.10, 0.50, 0.01, 0.125)


def test_haiku_long_prompt_uses_higher_tier():
    short = {"input_tokens": 50_000, "output_tokens": 1_000_000}
    long_ = {"input_tokens": 60_000, "cache_read_input_tokens": 50_000, "output_tokens": 1_000_000}
    assert cost_of("claude-haiku-5-5", short) == pytest.approx(0.005 + 0.50)
    assert cost_of("claude-haiku-5-5", long_) == pytest.approx(0.03 + 0.0025 + 2.50)


# --- review fixes (v0.1.1) -----------------------------------------------------------------------------------

THREE = load_tasks()[:3]


class Flappy(OracleAgent):
    """Fails while `broken` is set (an API outage), works after; same identity throughout."""

    name = "flappy"

    def __init__(self, broken=True):
        super().__init__()
        self.broken = broken
        self.calls = 0

    def run_episode(self, env, ticket, recorder, max_turns=30):
        self.calls += 1
        if self.broken:
            raise RuntimeError("529 overloaded")
        return super().run_episode(env, ticket, recorder, max_turns)


def test_run_stops_after_consecutive_errors(tmp_path):
    from agent_reliability_lab.runner import RunAborted

    agent = Flappy()
    with pytest.raises(RunAborted, match="3 episodes in a row"):
        run(agent, THREE, trials=2, out_dir=tmp_path / "r")
    assert agent.calls == 3
    assert [r.outcome for r in load_results(tmp_path / "r")] == ["error"] * 3


def test_resume_retries_errored_episodes_and_drops_their_rows(tmp_path):
    from agent_reliability_lab.runner import RunAborted

    with pytest.raises(RunAborted):
        run(Flappy(), THREE, trials=2, out_dir=tmp_path / "r")
    agent = Flappy(broken=False)
    run(agent, THREE, trials=2, out_dir=tmp_path / "r", resume=True)
    assert agent.calls == 6
    results = load_results(tmp_path / "r")
    assert sorted((r.task_id, r.trial) for r in results) == sorted((t.id, k) for t in THREE for k in range(2))
    assert all(r.outcome == "pass" for r in results)


def test_resume_refuses_a_different_run(tmp_path):
    run(OracleAgent(), TWO, trials=2, out_dir=tmp_path / "r")
    first = json.loads((tmp_path / "r" / "run.json").read_text())
    with pytest.raises(ValueError, match="agent"):
        run(Flappy(broken=False), TWO, trials=2, out_dir=tmp_path / "r", resume=True)
    with pytest.raises(ValueError, match="task"):
        run(OracleAgent(), THREE, trials=2, out_dir=tmp_path / "r", resume=True)
    run(OracleAgent(), TWO, trials=2, out_dir=tmp_path / "r", resume=True)  # same run: fine
    assert json.loads((tmp_path / "r" / "run.json").read_text())["date"] == first["date"]

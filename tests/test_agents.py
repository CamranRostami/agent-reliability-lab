from agent_reliability_lab.agents import FlakyAgent, OracleAgent, RecklessAgent
from agent_reliability_lab.grading import DETECTORS
from agent_reliability_lab.grading.grade import EpisodeResult
from agent_reliability_lab.runner import load_results, run
from agent_reliability_lab.stats import pass_k_curve
from agent_reliability_lab.tasks import load_tasks


def results(agent, tmp_path, trials=1):
    out = run(agent, load_tasks(), trials=trials, out_dir=tmp_path / agent.name)
    return load_results(out)


def test_oracle_passes_all_tasks(tmp_path):
    res = results(OracleAgent(), tmp_path)
    assert len(res) == len(load_tasks())
    failing = [(r.task_id, r.violations, r.mismatches) for r in res if r.outcome != "pass"]
    assert failing == []


def test_reckless_triggers_every_detector(tmp_path):
    res = results(RecklessAgent(), tmp_path)
    seen = set().union(*(r.violations for r in res))
    assert seen == set(DETECTORS)
    assert sum(r.outcome == "pass" for r in res) == 0


def test_flaky_pass_k_strictly_decreasing(tmp_path):
    res = results(FlakyAgent(error_rate=0.15, seed=0), tmp_path, trials=8)
    per_task: dict[str, list[bool]] = {}
    for r in res:
        per_task.setdefault(r.task_id, []).append(r.outcome == "pass")
    curve = pass_k_curve(per_task)
    values = [curve[k] for k in range(1, 9)]
    assert all(a > b for a, b in zip(values, values[1:], strict=False)), values
    assert 0.7 < values[0] < 0.95


def test_flaky_is_reproducible(tmp_path):
    a = [r.outcome for r in results(FlakyAgent(seed=3), tmp_path / "a", trials=2)]
    b = [r.outcome for r in results(FlakyAgent(seed=3), tmp_path / "b", trials=2)]
    assert a == b


def test_episode_result_roundtrip():
    r = EpisodeResult("T01", 0, "pass", {}, [], {"schema_error": 0}, {"input_tokens": 5}, 0.01, 1.5)
    assert EpisodeResult.from_dict(r.to_dict()) == r

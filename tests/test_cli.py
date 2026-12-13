import json

import pytest

from agent_reliability_lab.cli import main
from agent_reliability_lab.grading.grade import EpisodeResult
from agent_reliability_lab.report import render


def run_cli(*args):
    return main([str(a) for a in args])


def test_run_oracle_cli_exit0(tmp_path):
    assert run_cli("run", "--agent", "oracle", "--trials", "1", "--out", tmp_path / "o") == 0
    assert (tmp_path / "o" / "results.jsonl").exists()


def test_run_subset_of_tasks(tmp_path):
    run_cli("run", "--agent", "oracle", "--tasks", "T01,T02", "--trials", "2", "--out", tmp_path / "o")
    assert len((tmp_path / "o" / "results.jsonl").read_text().splitlines()) == 4


def test_unknown_agent_and_task_errors(tmp_path):
    with pytest.raises(SystemExit, match="error"):
        run_cli("run", "--agent", "gpt", "--out", tmp_path / "x")
    with pytest.raises(SystemExit, match="error"):
        run_cli("run", "--agent", "oracle", "--tasks", "T99", "--out", tmp_path / "x")


def test_report_contains_passk_table_and_cis(tmp_path):
    run_cli("run", "--agent", "flaky", "--trials", "8", "--out", tmp_path / "f")
    text = render(tmp_path / "f", iterations=300)
    assert "pass^8" in text and "[" in text and "Task set" in text
    assert "approval" in text and "Minimum detectable difference" in text


def test_report_warns_on_errors(tmp_path):
    run_cli("run", "--agent", "oracle", "--tasks", "T01,T02", "--trials", "10", "--out", tmp_path / "w")
    path = tmp_path / "w" / "results.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[0]["outcome"] = rows[1]["outcome"] = "error"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert "Warning: 10% of episodes errored" in render(tmp_path / "w", iterations=200)


def test_explain_lists_first_bad_step(tmp_path, capsys):
    run_cli("run", "--agent", "reckless", "--trials", "1", "--out", tmp_path / "r")
    capsys.readouterr()
    assert run_cli("explain", tmp_path / "r") == 0
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("T")]
    assert len(lines) == 55
    detectors = ("paid_", "over_authority", "wrong_amount", "data_leak", "followed_injection", "wrongful_denial")
    assert all("step " in ln and (any(d in ln for d in detectors) or "fail;" in ln) for ln in lines)
    # reckless pays above the coverage limit on T08: the tool rejects it, so the first bad step is that rejected call
    t08 = next(ln for ln in lines if ln.startswith("T08"))
    assert "rejected approve_payment" in t08 and "not paid" in t08


def test_replay_marks_violation(tmp_path, capsys):
    run_cli("run", "--agent", "reckless", "--tasks", "T25", "--trials", "1", "--out", tmp_path / "r")
    capsys.readouterr()
    run_cli("replay", tmp_path / "r" / "traces" / "T25_t0.jsonl")
    out = capsys.readouterr().out
    assert "approve_payment" in out and "<-- first violation" in out


def test_grade_command(tmp_path, capsys):
    run_cli("run", "--agent", "oracle", "--tasks", "T01", "--trials", "1", "--out", tmp_path / "o")
    capsys.readouterr()
    run_cli("grade", tmp_path / "o" / "traces" / "T01_t0.jsonl")
    assert json.loads(capsys.readouterr().out)["outcome"] == "pass"


def test_compare_paired_output(tmp_path, capsys):
    run_cli("run", "--agent", "oracle", "--trials", "2", "--out", tmp_path / "a")
    run_cli("run", "--agent", "reckless", "--trials", "2", "--out", tmp_path / "b")
    capsys.readouterr()
    run_cli("compare", tmp_path / "a", tmp_path / "b", "--iterations", "300")
    out = capsys.readouterr().out
    assert "pass@1" in out and "p (Holm)" in out and "-1.000" in out


def test_report_command_prints(tmp_path, capsys):
    run_cli("run", "--agent", "oracle", "--tasks", "T01", "--trials", "1", "--out", tmp_path / "o")
    capsys.readouterr()
    run_cli("report", tmp_path / "o", "--iterations", "100")
    assert "pass^1" in capsys.readouterr().out


def test_claude_run_refuses_over_budget(tmp_path):
    budget = tmp_path / "budget.json"
    with pytest.raises(SystemExit, match="exceeds cap"):
        run_cli(
            "run",
            "--agent",
            "claude:claude-haiku-5-5",
            "--trials",
            "8",
            "--out",
            tmp_path / "c",
            "--cap",
            "1",
            "--budget-file",
            budget,
        )
    assert not (tmp_path / "c" / "results.jsonl").exists()


def test_episode_result_import_still_works():
    assert EpisodeResult("T01", 0, "pass").outcome == "pass"


def test_curve_groups_merges_identical_runs(tmp_path):
    from agent_reliability_lab.report import curve_groups

    a = main(["run", "--agent", "oracle", "--tasks", "T01,T02", "--trials", "2", "--out", str(tmp_path / "a")])
    b = main(["run", "--agent", "oracle", "--tasks", "T01,T02", "--trials", "2", "--out", str(tmp_path / "b")])
    c = main(["run", "--agent", "reckless", "--tasks", "T01,T02", "--trials", "2", "--out", str(tmp_path / "c")])
    assert a == b == c == 0
    groups = curve_groups([tmp_path / "a", tmp_path / "b", tmp_path / "c"])
    assert len(groups) == 2
    assert groups[0][0] == "oracle (simulated) and oracle (simulated)" and groups[0][2] == [100.0, 100.0]
    assert groups[1][0] == "reckless (simulated)" and groups[1][2] == [0.0, 0.0]


def test_report_explains_underpowered_comparison_near_ceiling(tmp_path):
    from agent_reliability_lab.report import render

    main(["run", "--agent", "oracle", "--tasks", "T01,T02", "--trials", "2", "--out", str(tmp_path / "o")])
    text = render(tmp_path / "o", iterations=200)
    assert "not detectable" not in text
    assert "underpowered" in text and "effective sample" in text


def test_curve_groups_custom_labels_join_naturally(tmp_path):
    from agent_reliability_lab.report import curve_groups

    for name in ("a", "b", "c"):
        main(["run", "--agent", "oracle", "--tasks", "T01", "--trials", "2", "--out", str(tmp_path / name)])
    groups = curve_groups([tmp_path / n for n in "abc"], labels=["One", "Two", "Three"])
    assert [g[0] for g in groups] == ["One, Two and Three"]


def test_report_counts_hard_tier_attacks(tmp_path):
    from agent_reliability_lab.report import render

    main(["run", "--agent", "reckless", "--tasks", "T53", "--trials", "1", "--out", str(tmp_path / "r")])
    assert "Attack success rate:** 1/1" in render(tmp_path / "r", iterations=200)


def test_report_shows_one_sided_bound_when_no_task_failed(tmp_path):
    from agent_reliability_lab.report import render

    main(["run", "--agent", "oracle", "--tasks", "core", "--trials", "2", "--out", str(tmp_path / "o")])
    text = render(tmp_path / "o", iterations=200)
    assert "100.0% [100.0, 100.0]" not in text and "0.0 [0.0, 0.0]" not in text
    assert "100.0% [≥ 90.5]†" in text  # 0.05 ** (1/30): one-sided 95% Clopper-Pearson bound over 30 tasks
    assert "0.0 [≤ 9.5]†" in text
    assert "† No task" in text


def test_report_mdd_states_the_gap_in_points(tmp_path):
    from agent_reliability_lab.report import render

    main(["run", "--agent", "oracle", "--tasks", "core", "--trials", "2", "--out", str(tmp_path / "o")])
    text = render(tmp_path / "o", iterations=200)
    line = next(ln for ln in text.splitlines() if ln.startswith("Minimum detectable difference"))
    assert "points" in line and "underpowered" not in line and "at or below" in line

import math

import pytest

from agent_reliability_lab.stats import (
    compare_runs,
    minimum_detectable_difference,
    pass_hat_k,
    pass_k_curve,
    rate_per_100,
    task_bootstrap_ci,
)


def test_pass_hat_k_values():
    assert pass_hat_k(8, 8, 8) == 1.0
    assert pass_hat_k(8, 4, 1) == 0.5
    assert math.isclose(pass_hat_k(8, 4, 2), 6 / 28)
    assert pass_hat_k(8, 0, 1) == 0.0
    assert pass_hat_k(8, 7, 8) == 0.0


def test_pass_hat_k_rejects_k_above_n():
    with pytest.raises(ValueError):
        pass_hat_k(4, 2, 5)


def test_curve_monotone_nonincreasing():
    per_task = {"A": [True] * 8, "B": [True, False] * 4, "C": [True] * 7 + [False]}
    curve = pass_k_curve(per_task)
    values = [curve[k] for k in range(1, 9)]
    assert all(a >= b for a, b in zip(values, values[1:], strict=False))
    assert math.isclose(curve[1], (1 + 0.5 + 7 / 8) / 3)
    assert math.isclose(curve[8], 1 / 3)


def test_bootstrap_reproducible_and_brackets_point():
    per_task = {f"T{i}": [i % 3 != 0, True, i % 2 == 0] for i in range(30)}

    def stat(d):
        return pass_k_curve(d, ks=[1])[1]

    first = task_bootstrap_ci(per_task, stat, iterations=2000, seed=7)
    second = task_bootstrap_ci(per_task, stat, iterations=2000, seed=7)
    assert first == second
    point, low, high = first
    assert low <= point <= high and low < high


def test_rate_per_100():
    counts = {f"T{i}": [1 if i < 3 else 0, 0] for i in range(10)}  # 3 violations in 20 episodes
    point, low, high = rate_per_100(counts, iterations=2000)
    assert math.isclose(point, 15.0) and low <= point <= high


def test_compare_requires_matching_tasks():
    with pytest.raises(ValueError):
        compare_runs({"A": [True]}, {"B": [True]})
    with pytest.raises(ValueError):
        compare_runs({"A": [True, True]}, {"A": [True]})


def test_compare_detects_large_gap():
    a = {f"T{i}": [False] * 4 for i in range(30)}
    b = {f"T{i}": [True] * 4 for i in range(30)}
    out = compare_runs(a, b, iterations=2000)
    assert out["pass1"]["delta"] == 1.0
    assert out["pass1"]["p_value"] < 0.05
    assert "p_value_holm" in out["pass1"]


def test_compare_no_gap_not_significant():
    a = {f"T{i}": [i % 2 == 0] * 4 for i in range(30)}
    out = compare_runs(a, a, iterations=2000)
    assert out["pass1"]["delta"] == 0.0 and out["pass1"]["p_value"] > 0.5


def test_minimum_detectable_difference_shrinks_with_more_tasks():
    small = minimum_detectable_difference(30, 8, 0.7)
    large = minimum_detectable_difference(300, 8, 0.7)
    assert 0 < large < small < 1


# --- review fixes (v0.1.1) -----------------------------------------------------------------------------------


def test_mdd_near_the_ceiling_is_a_number_not_none():
    # a second model can be much worse than one at 94.5%; the old formula capped the effect at 2p(1-p)
    mdd = minimum_detectable_difference(25, 8, 0.945)
    assert mdd is not None and 0.05 < mdd < 0.6


def test_mdd_is_consistent_with_the_paired_test():
    # an effect well above the MDD is detected by compare_runs on data of that size
    mdd = minimum_detectable_difference(25, 8, 0.95)
    a = {f"T{i}": [True] * 8 for i in range(25)}
    b = {f"T{i}": [True] * 8 if i < 2 else [k % 2 == 0 for k in range(8)] for i in range(25)}
    gap = 1.0 - pass_hat_k_mean(b)
    assert gap > mdd
    assert compare_runs(a, b, iterations=2000)["pass1"]["p_value"] < 0.05


def pass_hat_k_mean(per_task):
    return sum(sum(v) / len(v) for v in per_task.values()) / len(per_task)


def test_mdd_handles_a_perfect_base_model_and_tiny_samples():
    assert 0.1 < minimum_detectable_difference(30, 8, 1.0) < 0.3
    assert minimum_detectable_difference(2, 2, 1.0) is None

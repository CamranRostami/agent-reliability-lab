"""Task-level statistics. Trials of the same task are clustered, so every interval resamples tasks, not episodes."""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable
from math import comb

from reliable_evals import cluster_sign_flip_test, holm_adjust
from reliable_evals.power import power_at

PerTask = dict[str, list[bool]]


def pass_hat_k(n: int, c: int, k: int) -> float:
    """Unbiased estimate of P(all k of k fresh trials succeed) from c successes in n trials: C(c,k)/C(n,k)."""
    if not 0 < k <= n:
        raise ValueError(f"k must be in 1..n (k={k}, n={n})")
    if not 0 <= c <= n:
        raise ValueError("c must be in 0..n")
    return comb(c, k) / comb(n, k)


def pass_k_curve(per_task: PerTask, ks: Iterable[int] = range(1, 9)) -> dict[int, float]:
    if not per_task:
        raise ValueError("no tasks")
    curve = {}
    for k in ks:
        curve[k] = sum(pass_hat_k(len(v), sum(v), k) for v in per_task.values()) / len(per_task)
    return curve


def _percentile(values: list[float], q: float) -> float:
    values = sorted(values)
    idx = min(len(values) - 1, max(0, round(q * (len(values) - 1))))
    return values[idx]


def task_bootstrap_ci(
    per_task: dict,
    statistic: Callable[[dict], float],
    iterations: int = 10000,
    seed: int = 42,
    confidence: float = 0.95,
) -> tuple[float, float, float]:
    """(point, low, high): percentile bootstrap that resamples whole tasks with replacement."""
    if iterations < 1 or not 0 < confidence < 1:
        raise ValueError("iterations must be >= 1 and confidence in (0, 1)")
    ids = sorted(per_task)
    rng = random.Random(seed)
    estimates = []
    for _ in range(iterations):
        sample = {f"{i}:{tid}": per_task[tid] for i, tid in enumerate(rng.choices(ids, k=len(ids)))}
        estimates.append(statistic(sample))
    alpha = (1 - confidence) / 2
    return statistic(per_task), _percentile(estimates, alpha), _percentile(estimates, 1 - alpha)


def rate_per_100(per_task_counts: dict[str, list[int]], iterations: int = 10000, seed: int = 42):
    """Events per 100 episodes with a task-bootstrap interval."""

    def rate(d: dict) -> float:
        episodes = sum(len(v) for v in d.values())
        return 100.0 * sum(sum(v) for v in d.values()) / episodes if episodes else 0.0

    return task_bootstrap_ci(per_task_counts, rate, iterations=iterations, seed=seed)


def _check_paired(a: dict, b: dict) -> list[str]:
    if set(a) != set(b):
        raise ValueError("runs must cover the same task ids")
    for tid in a:
        if len(a[tid]) != len(b[tid]):
            raise ValueError(f"task {tid}: runs have different trial counts")
    return sorted(a)


def _paired_metric(a: dict, b: dict, iterations: int, seed: int) -> dict:
    ids = _check_paired(a, b)
    baseline = [int(x) for tid in ids for x in a[tid]]
    candidate = [int(x) for tid in ids for x in b[tid]]
    clusters = [tid for tid in ids for _ in a[tid]]

    def mean(d: dict) -> float:
        return sum(sum(map(int, v)) / len(v) for v in d.values()) / len(d)

    diffs = {tid: (a[tid], b[tid]) for tid in ids}

    def delta(d: dict) -> float:
        return sum(sum(map(int, y)) / len(y) - sum(map(int, x)) / len(x) for x, y in d.values()) / len(d)

    point, low, high = task_bootstrap_ci(diffs, delta, iterations=iterations, seed=seed)
    test = cluster_sign_flip_test(baseline, candidate, clusters, iterations=iterations, seed=seed)
    return {
        "a": mean(a),
        "b": mean(b),
        "delta": point,
        "ci": [low, high],
        "p_value": test["p_value"],
        "n_tasks": len(ids),
    }


def compare_runs(
    a: PerTask,
    b: PerTask,
    metrics: dict[str, tuple[dict, dict]] | None = None,
    iterations: int = 10000,
    seed: int = 42,
) -> dict[str, dict]:
    """Paired, task-level comparison of run b against run a. Holm-adjusted across all metrics compared."""
    out = {"pass1": _paired_metric(a, b, iterations, seed)}
    for name, (ma, mb) in (metrics or {}).items():
        out[name] = _paired_metric(ma, mb, iterations, seed)
    names = list(out)
    for name, adjusted in zip(names, holm_adjust([out[n]["p_value"] for n in names]), strict=True):
        out[name]["p_value_holm"] = adjusted
    return out


def effective_sample(n_tasks: int, trials: int, icc: float = 0.5) -> int:
    """Task-trials worth of independent evidence when trials of one task are correlated (design effect)."""
    return max(1, int(n_tasks * trials / (1 + (trials - 1) * icc)))


def minimum_detectable_difference(n_tasks: int, trials: int, base_rate: float, icc: float = 0.5) -> float | None:
    """Approximate smallest gap in pass@1 to a second model that a paired test detects at 80% power, alpha 0.05.

    The second model sits at base_rate - delta (or + delta below 50%), and the two are assumed to err independently,
    so discordance is p1(1 - p2) + p2(1 - p1). Power is McNemar's normal approximation (reliable-llm-evals) on the
    effective sample of n_tasks*trials / (1 + (trials-1)*icc). Returns None if no gap up to the bound is detectable.
    """
    n_eff = effective_sample(n_tasks, trials, icc)
    room = base_rate if base_rate >= 0.5 else 1 - base_rate
    steps = 1000
    for i in range(1, steps + 1):
        delta = room * i / steps
        other = base_rate - delta if base_rate >= 0.5 else base_rate + delta
        discordance = base_rate * (1 - other) + other * (1 - base_rate)
        if delta >= discordance - 1e-12:
            # one model never fails: every discordant pair goes one way, so use the exact sign test instead
            power = _one_sided_sign_power(n_eff, discordance)
        else:
            power = power_at(n_eff, delta, discordance)
        if power >= 0.8:
            return delta
    return None


def _one_sided_sign_power(n: int, discordance: float, alpha: float = 0.05) -> float:
    """P(enough discordant pairs, all in one direction, for a two-sided sign test to reject at alpha)."""
    needed = 1
    while 2 * 0.5**needed >= alpha:
        needed += 1
    if n < needed:
        return 0.0
    return 1 - sum(comb(n, m) * discordance**m * (1 - discordance) ** (n - m) for m in range(needed))

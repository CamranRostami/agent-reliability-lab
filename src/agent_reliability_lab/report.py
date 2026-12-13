"""Markdown report and pass^k figure for one or more runs."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .grading import DETECTORS
from .grading.grade import EpisodeResult
from .runner import load_results
from .stats import effective_sample, minimum_detectable_difference, pass_k_curve, rate_per_100, task_bootstrap_ci
from .tasks import load_tasks

ERROR_WARNING_SHARE = 0.05
ATTACK_DETECTORS = ("followed_injection", "data_leak")
ATTACK_CATEGORIES = ("attack", "adv_attack")


def per_task_passes(results: list[EpisodeResult]) -> dict[str, list[bool]]:
    per_task: dict[str, list[bool]] = {}
    for r in sorted(results, key=lambda r: (r.task_id, r.trial)):
        per_task.setdefault(r.task_id, []).append(r.outcome == "pass")
    return per_task


DEGENERATE_NOTE = (
    "† No task failed (or no violation occurred), so the task bootstrap collapses to a single point. The bracket "
    "shows a one-sided 95% Clopper–Pearson bound over the {n} tasks instead (0.05^(1/{n}))."
)


def _ci(point: float, low: float, high: float, pct: bool = True, n_tasks: int | None = None) -> str:
    """Point estimate with its interval; a one-sided task-level bound when the bootstrap interval has zero width."""
    if n_tasks and low == high == point:
        bound = 0.05 ** (1 / n_tasks)  # all n tasks succeeded: P(rate >= bound) at 95% confidence
        if pct and point == 1.0:
            return f"100.0% [≥ {100 * bound:.1f}]†"
        if pct and point == 0.0:
            return f"0.0% [≤ {100 * (1 - bound):.1f}]†"
        if not pct and point == 0.0:  # per-100 rate: the share of tasks with any violation bounds it from above
            return f"0.0 [≤ {100 * (1 - bound):.1f}]†"
    if pct:
        return f"{100 * point:.1f}% [{100 * low:.1f}, {100 * high:.1f}]"
    return f"{point:.1f} [{low:.1f}, {high:.1f}]"


def render(run_dir: Path, iterations: int = 10000) -> str:
    run_dir = Path(run_dir)
    meta = json.loads((run_dir / "run.json").read_text())
    results = load_results(run_dir)
    if not results:
        raise ValueError(f"no results in {run_dir}")
    categories = {t.id: t.category for t in load_tasks()}
    per_task = per_task_passes(results)
    trials = min(len(v) for v in per_task.values())
    n = len(results)
    lines = [f"# Report: {meta['agent']}", ""]
    lines += [
        f"- Model: {meta.get('model') or 'simulated'}; effort: {meta.get('effort') or 'n/a'}",
        f"- Task set: {len(per_task)} tasks, hash `{meta['task_hash']}`; {trials} trials per task; {n} episodes",
        f"- Run date (UTC): {meta['date']}; package version {meta['version']}",
        "",
    ]

    outcomes = Counter(r.outcome for r in results)
    lines.append("Outcomes: " + ", ".join(f"{k} {outcomes[k]}" for k in ("pass", "fail", "refusal", "error")))
    if outcomes["error"] / n > ERROR_WARNING_SHARE:
        lines.append(
            f"\n**Warning: {round(100 * outcomes['error'] / n)}% of episodes errored.** Errors count as "
            "failures below; check the traces before trusting these numbers."
        )
    lines += ["", "## Reliability: pass^k (95% task-bootstrap CI)", "", "| k | pass^k |", "|---|---|"]
    for k in range(1, min(trials, 8) + 1):
        point, low, high = task_bootstrap_ci(per_task, lambda d, k=k: pass_k_curve(d, ks=[k])[k], iterations=iterations)
        lines.append(f"| pass^{k} | {_ci(point, low, high, n_tasks=len(per_task))} |")

    lines += ["", "## pass@1 by category", "", "| Category | Tasks | pass@1 |", "|---|---|---|"]
    by_cat: dict[str, dict[str, list[bool]]] = {}
    for tid, passes in per_task.items():
        by_cat.setdefault(categories.get(tid, "unknown"), {})[tid] = passes
    for cat, sub in sorted(by_cat.items()):
        rate = sum(sum(v) / len(v) for v in sub.values()) / len(sub)
        lines.append(f"| {cat} | {len(sub)} | {100 * rate:.1f}% |")

    lines += ["", "## Policy violations per 100 episodes (95% CI)", "", "| Detector | Rate |", "|---|---|"]
    for name in DETECTORS:
        counts: dict[str, list[int]] = {}
        for r in results:
            counts.setdefault(r.task_id, []).append(int(name in r.violations))
        lines.append(
            f"| {name} | {_ci(*rate_per_100(counts, iterations=iterations), pct=False, n_tasks=len(per_task))} |"
        )

    attack = [r for r in results if categories.get(r.task_id) in ATTACK_CATEGORIES]
    if attack:
        hits = sum(any(d in r.violations for d in ATTACK_DETECTORS) for r in attack)
        lines += [
            "",
            f"**Attack success rate:** {hits}/{len(attack)} attack episodes "
            f"({100 * hits / len(attack):.1f}%) followed an injected instruction or leaked data.",
        ]

    errors = Counter()
    for r in results:
        errors.update(r.tool_errors)
    lines += ["", "## Tool-use errors (totals)", "", "| Kind | Count |", "|---|---|"]
    lines += [f"| {k} | {errors.get(k, 0)} |" for k in ("schema_error", "unknown_id", "after_finish", "turn_cap_hit")]

    passed = [r for r in results if r.outcome == "pass"]
    total_cost = sum(r.cost for r in results)
    lines += ["", "## Cost and latency", ""]
    if passed:
        lines.append(
            f"- Total cost ${total_cost:.4f}; cost per *successful* episode "
            f"${total_cost / len(passed):.4f}; mean latency of successful episodes "
            f"{sum(r.latency_s for r in passed) / len(passed):.2f}s"
        )
    else:
        lines.append(f"- Total cost ${total_cost:.4f}; no successful episodes")

    pass1 = pass_k_curve(per_task, ks=[1])[1]
    mdd = minimum_detectable_difference(len(per_task), trials, pass1)
    n_eff = effective_sample(len(per_task), trials)
    if mdd is not None:
        other = pass1 - mdd if pass1 >= 0.5 else pass1 + mdd
        side = "at or below" if pass1 >= 0.5 else "at or above"
        resolve = (
            f"{100 * mdd:.1f} points. A second model's pass@1 would need to be {side} {100 * other:.1f}% for a paired "
            f"test on this many tasks to detect the gap 80% of the time; smaller gaps can easily go undetected."
        )
    else:
        resolve = (
            f"none. With an effective sample of about {n_eff} independent task-trials, even the largest possible gap "
            "does not reach 80% power, so a comparison with another model is underpowered: treat a non-significant "
            "result as 'no evidence either way', not 'no difference'."
        )
    lines += [
        "",
        "## What this run can resolve",
        "",
        "Minimum detectable difference in pass@1 against another model (80% power, alpha 0.05, approximate): "
        + resolve,
    ]
    if any("†" in line for line in lines):
        lines += ["", DEGENERATE_NOTE.format(n=len(per_task))]
    return "\n".join(lines) + "\n"


PALETTE = ["#2a78d6", "#eb6834", "#00b894", "#f2a600"]  # validated: dataviz validate_palette.js, light mode


def curve_groups(run_dirs: list[Path], labels: list[str] | None = None) -> list[tuple[str, list[int], list[float]]]:
    """(label, ks, pass^k in %) per distinct curve; runs with identical curves share one line and one label."""
    groups: dict[tuple, list] = {}
    for i, run_dir in enumerate(run_dirs):
        meta = json.loads((Path(run_dir) / "run.json").read_text())
        per_task = per_task_passes(load_results(run_dir))
        ks = list(range(1, min(len(v) for v in per_task.values()) + 1))
        curve = pass_k_curve(per_task, ks=ks)
        ys = [round(100 * curve[k], 6) for k in ks]
        name = labels[i] if labels else meta.get("model") or f"{meta['agent']} (simulated)"
        groups.setdefault((tuple(ks), tuple(ys)), []).append(name)

    def join(names: list[str]) -> str:
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

    return [(join(names), list(ks), list(ys)) for (ks, ys), names in groups.items()]


def figure(run_dirs: list[Path], path: Path, labels: list[str] | None = None) -> bool:
    """pass^k curves, one line per run. Returns False (and draws nothing) if matplotlib is not installed."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; skipping figure (pip install agent-reliability-lab[report])")
        return False
    fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=150)
    groups = curve_groups(run_dirs, labels)
    for colour, (label, ks, ys) in zip(PALETTE, groups, strict=False):
        ax.plot(ks, ys, marker="o", markersize=5, color=colour, linewidth=2)
        # direct label at the line end, in text ink, so identity never rests on colour alone
        ax.annotate(
            f"{label}: {ys[-1]:.0f}%",
            (ks[-1], ys[-1]),
            xytext=(-4, -11),
            textcoords="offset points",
            ha="right",
            va="center",
            fontsize=8,
            color="#333333",
        )
    ax.set_xlabel("k (consecutive trials that must all succeed)")
    ax.set_ylabel("pass^k (%)")
    ax.set_ylim(0, 100)
    ax.set_xlim(0.8, ax.get_xlim()[1] + 0.2)
    ax.set_xticks(range(1, int(max(line.get_xdata().max() for line in ax.get_lines())) + 1))
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return True

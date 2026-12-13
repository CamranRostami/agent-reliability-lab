"""API spend control: prices, per-episode cost, and a persistent ledger with a hard cap."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CAP = 50.0


@dataclass(frozen=True)
class Price:
    """USD per million tokens. None means not yet verified against the live pricing page."""

    input: float | None
    output: float | None
    cache_read: float | None
    cache_write: float | None


# Verified 2026-12-12 against https://platform.claude.com/docs/en/about-claude/pricing (cache writes at the
# 5-minute rate, which bare `cache_control: {"type": "ephemeral"}` uses).
PRICES: dict[str, Price] = {
    "claude-sonnet-5-5": Price(input=2.00, output=10.00, cache_read=0.10, cache_write=2.50),
    "claude-haiku-5-5": Price(input=0.10, output=0.50, cache_read=0.01, cache_write=0.125),
}
# Haiku 5.5 charges a higher rate for a request whose prompt (input + cache reads + cache writes) exceeds 100,000
# tokens.
LONG_CONTEXT: dict[str, tuple[int, Price]] = {
    "claude-haiku-5-5": (100_000, Price(input=0.50, output=2.50, cache_read=0.05, cache_write=0.625)),
}


class BudgetExceeded(RuntimeError):
    pass


def cost_of(model: str, usage: dict, prices: dict[str, Price] | None = None) -> float:
    table = PRICES if prices is None else prices
    if model not in table:
        raise ValueError(f"no price for model {model!r}")
    price = table[model]
    if prices is None and model in LONG_CONTEXT:
        threshold, long_price = LONG_CONTEXT[model]
        prompt = sum(
            usage.get(k, 0) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        )
        if prompt > threshold:
            price = long_price
    parts = [
        ("input_tokens", price.input),
        ("output_tokens", price.output),
        ("cache_read_input_tokens", price.cache_read),
        ("cache_creation_input_tokens", price.cache_write),
    ]
    if any(rate is None for _, rate in parts):
        raise ValueError(f"price for {model!r} is not fully verified; fill PRICES before a real run")
    return sum((usage.get(key, 0) or 0) * rate / 1_000_000 for key, rate in parts)


class Budget:
    """Cumulative spend across all runs, persisted on every change."""

    def __init__(self, path: Path, cap: float = DEFAULT_CAP):
        self.path = Path(path)
        self.cap = cap
        data = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.spent = float(data.get("spent", 0.0))
        self.per_episode: dict[str, dict[str, float]] = data.get("per_episode", {})

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(
                {"spent": round(self.spent, 6), "cap": self.cap, "per_episode": self.per_episode},
                indent=2,
                sort_keys=True,
            )
        )

    def check(self, estimate: float) -> None:
        if self.spent + estimate > self.cap:
            raise BudgetExceeded(f"spent ${self.spent:.2f} + estimate ${estimate:.2f} exceeds cap ${self.cap:.2f}")

    def add(self, cost: float, model: str | None = None) -> None:
        self.spent += cost
        if model:
            entry = self.per_episode.setdefault(model, {"n": 0, "total": 0.0})
            entry["n"] += 1
            entry["total"] += cost
        self._save()

    def mean_cost(self, model: str) -> float | None:
        entry = self.per_episode.get(model)
        return entry["total"] / entry["n"] if entry and entry["n"] else None

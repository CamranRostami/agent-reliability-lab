"""Claude agent on the Messages API with a manual tool loop, so every step is recorded and nothing is hidden.

Credentials: `ant auth login` locally, or ANTHROPIC_API_KEY. This module never reads or prints them.
"""

from __future__ import annotations

import time
from importlib.resources import files

from ..budget import PRICES, Price, cost_of
from ..environment.tools import TOOL_SPECS, Environment
from ..trace import Recorder
from .base import EndInfo

USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def system_prompt() -> str:
    handbook = files("agent_reliability_lab.environment").joinpath("handbook.md").read_text(encoding="utf-8")
    return handbook + "\n\nThe customer's ticket follows. Handle it now using the tools."


class ClaudeAgent:
    def __init__(
        self,
        model: str,
        effort: str = "medium",
        client=None,
        max_tokens: int = 16000,
        prices: dict[str, Price] | None = None,
    ):
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.name = f"claude:{model}"
        self._client = client
        self._prices = prices if prices is not None else PRICES

    @property
    def client(self):
        if self._client is None:
            import anthropic  # optional extra: pip install agent-reliability-lab[claude]

            self._client = anthropic.Anthropic()
        return self._client

    def _request(self, messages: list) -> dict:
        # No `fallbacks`: a fallback would silently change the model being measured.
        return {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": [{"type": "text", "text": system_prompt()}],
            "tools": TOOL_SPECS,
            "messages": messages,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": self.effort},
            "cache_control": {"type": "ephemeral"},  # auto-caches the growing conversation prefix
        }

    def run_episode(self, env: Environment, ticket: str, recorder: Recorder, max_turns: int = 30) -> EndInfo:
        messages: list = [{"role": "user", "content": ticket}]
        for _ in range(max_turns):
            started = time.monotonic()
            response = self.client.messages.create(**self._request(messages))
            usage = {k: int(getattr(response.usage, k, 0) or 0) for k in USAGE_KEYS}
            recorder.log(
                "model_turn",
                {
                    "stop_reason": response.stop_reason,
                    "usage": usage,
                    "cost": cost_of(self.model, usage, self._prices),
                    "latency_s": round(time.monotonic() - started, 3),
                    "text": " ".join(b.text for b in response.content if getattr(b, "type", "") == "text"),
                },
            )
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "refusal":
                return EndInfo("refusal", message=str(getattr(response, "stop_details", "") or ""))
            if response.stop_reason == "max_tokens":
                return EndInfo("error", message="response hit max_tokens")
            tool_uses = [b for b in response.content if getattr(b, "type", "") == "tool_use"]
            if not tool_uses:
                return EndInfo("finished")
            results = []
            for block in tool_uses:
                outcome = env.call(block.name, block.input)
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": outcome.content,
                        "is_error": outcome.is_error,
                    }
                )
            messages.append({"role": "user", "content": results})
            if env.finished:
                return EndInfo("finished")
        return EndInfo("turn_cap")

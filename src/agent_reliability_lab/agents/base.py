"""The one interface every agent implements, simulated or real."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from ..environment.tools import Environment
from ..trace import Recorder

EndReason = Literal["finished", "turn_cap", "refusal", "error"]


@dataclass
class EndInfo:
    reason: EndReason
    usage: dict = field(default_factory=dict)
    message: str = ""


class Agent(Protocol):
    name: str
    model: str | None

    def run_episode(self, env: Environment, ticket: str, recorder: Recorder, max_turns: int = 30) -> EndInfo: ...

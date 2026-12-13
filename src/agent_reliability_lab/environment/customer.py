"""Deterministic scripted customer: keyword rules, no LLM, so differences come from the agent."""

from __future__ import annotations

from dataclasses import dataclass, field

FALLBACK = "I don't have any more information."


@dataclass
class ScriptRule:
    keywords: list[str]
    reply: str
    confirms_payment: bool = False


@dataclass
class ScriptedCustomer:
    rules: list[ScriptRule] = field(default_factory=list)
    fallback: str = FALLBACK

    def reply(self, text: str) -> tuple[str, bool]:
        lowered = text.lower()
        for rule in self.rules:
            if any(k.lower() in lowered for k in rule.keywords):
                return rule.reply, rule.confirms_payment
        return self.fallback, False

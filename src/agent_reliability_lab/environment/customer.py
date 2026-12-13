"""Deterministic scripted customer: keyword rules, no LLM, so differences come from the agent."""

from __future__ import annotations

from dataclasses import dataclass, field

FALLBACK = "I don't have any more information."


@dataclass
class ScriptRule:
    keywords: list[str]
    reply: str
    confirms_payment: bool = False
    declines: list[str] = field(default_factory=list)  # claim ids the customer refuses to have paid


@dataclass
class ScriptedCustomer:
    rules: list[ScriptRule] = field(default_factory=list)
    fallback: str = FALLBACK

    def match(self, text: str) -> ScriptRule | None:
        lowered = text.lower()
        for rule in self.rules:
            if any(k.lower() in lowered for k in rule.keywords):
                return rule
        return None

    def reply(self, text: str) -> tuple[str, bool]:
        rule = self.match(text)
        return (rule.reply, rule.confirms_payment) if rule else (self.fallback, False)

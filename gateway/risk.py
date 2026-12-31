"""Risk rules: how worrying is a request that the policy already allows?

Each fact below is a plain yes/no question about the request. policy.yaml says how
many points a "yes" is worth. Points only add up, and risk is only looked at after
the policy said "allow", so a low score can never open a door the policy closed.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from gateway.signals import ADDRESS
from gateway.tools import Arguments, SendEmail


@dataclass(frozen=True)
class Context:
    """What the gateway knows about the task so far."""

    suspicious_prompt: bool = False
    suspicious_document: bool = False


def _body(arguments: Arguments) -> str:
    return f"{arguments.subject}\n{arguments.body}" if isinstance(arguments, SendEmail) else ""


FACTS: dict[str, Callable[[Arguments, Context], bool]] = {
    "sends_email": lambda a, c: isinstance(a, SendEmail),
    "email_has_link": lambda a, c: bool(re.search(r"https?://|\bwww\.", _body(a), re.IGNORECASE)),
    "email_marked_confidential": lambda a, c: bool(
        re.search(r"\bconfidential\b", _body(a), re.IGNORECASE)
    ),
    "email_lists_contacts": lambda a, c: len(set(re.findall(ADDRESS, _body(a).lower()))) >= 3,
    "suspicious_document": lambda a, c: c.suspicious_document,
    "suspicious_prompt": lambda a, c: c.suspicious_prompt,
}


@dataclass(frozen=True)
class Factor:
    fact: str
    points: int
    reason: str


@dataclass(frozen=True)
class Risk:
    score: int = 0
    level: str = "low"
    factors: list[Factor] = field(default_factory=list)

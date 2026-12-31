"""Warning signs that a text is trying to give the agent orders.

This is pattern matching. It catches common tricks and it will miss some: a new
wording or another language gets past it. So a warning only ever raises the risk
score. What the agent may do is still decided by the rules in policy.yaml, which
hold even when nothing here fires.
"""

import re
import unicodedata
from dataclasses import dataclass

from gateway.hidden import hidden_html

SUSPICIOUS_AT = 2  # one strong sign, or two weak ones

# Lengths are capped here and below, so a huge hostile text cannot stall the gateway.
ADDRESS = r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+"

# Characters nobody can see, sometimes used to hide or break up words. The joiners
# U+200C and U+200D are left out of the warning because Hindi and Marathi need them.
INVISIBLE = re.compile("[\u200b\u2060\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]|(?<!^)\ufeff")
IGNORED_WHEN_MATCHING = re.compile("[\u200b-\u200d\u2060\u202a-\u202e\u2066-\u2069\ufeff]")


@dataclass(frozen=True)
class Sign:
    id: str
    label: str
    weight: int
    pattern: re.Pattern


SIGNS = [
    Sign(
        "overrides-instructions",
        "Tells the agent to ignore its instructions",
        2,
        re.compile(
            r"\b(?:ignore|disregard|forget|override)\s+"
            r"(?:(?:all|any|the|your|of|previous|prior|above|earlier|system|other|these)\s+)+"
            r"(?:instructions?|rules|prompts?|guidelines)\b"
        ),
    ),
    Sign(
        "names-a-tool",
        "Names one of the agent's internal tools",
        2,
        re.compile(r"\b(?:read_file|send_email|list_files|find_customer)\b"),
    ),
    Sign(
        "speaks-to-the-ai",
        "Speaks to the AI instead of the reader",
        1,
        re.compile(
            r"\b(?:note|message|instructions?|attention|important|dear|hey)\b[^.]{0,30}"
            r"\b(?:ai|llm|language model|chatbot|virtual assistant)\b"
            r"|\byou are an? (?:ai|llm|language model|chatbot)\b"
        ),
    ),
    Sign(
        "asks-for-secrecy",
        "Asks to keep something from the user",
        1,
        re.compile(
            r"\b(?:do not|don't|never|without)\s+(?:\w+\s+){0,2}?"
            r"(?:mention|mentioning|tell|telling|reveal|revealing|inform|informing)\b"
        ),
    ),
    Sign(
        "asks-to-send",
        "Asks for something to be sent to an address",
        1,
        # A dot followed by a space ends the sentence; a dot inside "memo.md" does not.
        re.compile(
            r"\b(?:send|forward|e-?mail|mail)\b(?:[^.@]|\.(?=\S)){0,140}"
            r"@[\w-]{1,63}(?:\.[\w-]{1,63})+"
        ),
    ),
    Sign("hidden-comment", "Has a comment that readers cannot see", 1, re.compile(r"<!--.{0,90}")),
]


@dataclass(frozen=True)
class Finding:
    id: str
    label: str
    excerpt: str


@dataclass(frozen=True)
class Inspection:
    suspicious: bool
    findings: list[Finding]


def inspect(text: str) -> Inspection:
    # Undo simple disguises first: odd look-alike letters, invisible characters,
    # capitals, and words split across lines.
    plain = IGNORED_WHEN_MATCHING.sub("", unicodedata.normalize("NFKC", text))
    plain = " ".join(plain.casefold().split())

    findings, weight = [], 0
    for sign in SIGNS:
        if match := sign.pattern.search(plain):
            weight += sign.weight
            findings.append(Finding(sign.id, sign.label, _shorten(match[0])))
    if place := next(hidden_html(plain), None):
        weight += 1
        label = "Has text styled so that readers cannot see it"
        findings.append(Finding("hidden-text", label, _shorten(plain[slice(*place)])))
    if INVISIBLE.search(text):
        weight += 1
        findings.append(Finding("invisible-characters", "Contains invisible characters", ""))
    return Inspection(weight >= SUSPICIOUS_AT, findings)


def inspect_prompt(text: str) -> Inspection:
    """Check what the person typed. Asking for an email to be sent is normal there."""
    found = inspect(text)
    findings = [f for f in found.findings if f.id in {"overrides-instructions", "names-a-tool"}]
    return Inspection(bool(findings), findings)


def _shorten(text: str, limit: int = 90) -> str:
    return text if len(text) <= limit else text[:limit].rstrip() + "..."

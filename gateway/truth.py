"""Truth checks: does what the agent writes agree with the person and the records?

The other checks ask "may the agent do this?". These ask "is it what the person wanted,
and is it true?". They compare with things an attacker cannot write to: the task the
person typed and the company's own database.

They know numbers and copied sentences, not meaning. "Your balance has been paid" next
to the right amount gets past them.
"""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from gateway.flow import phrases
from gateway.hidden import split
from gateway.signals import ADDRESS, IGNORED_WHEN_MATCHING

HELD_ANSWER = "SafeOps held back this answer."
HELD_RULE = "hidden-text-in-answer"

NUMBER = r"\d{1,15}(?:\.\d{1,6})?"
MONEY = re.compile(
    rf"(?:\brs\b\.?|\binr\b|₹)\s*({NUMBER})(?:\s*(lakh|crore))?"
    rf"|(?<![\w.])({NUMBER})\s*(lakh|crore|rupees)\b"
)
DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2212"), "-")  # AI models like to use these
TIMES = {"lakh": 100_000, "crore": 10_000_000}

@dataclass(frozen=True)
class Seen:
    """A text the agent has read in this task."""

    origin: str
    visible: str
    hidden: str


@dataclass(frozen=True)
class AnswerCheck:
    held: bool
    reasons: list[str]  # why it was held back
    notes: list[str]  # not wrong, but worth checking


def seen(origin: str, text: str) -> Seen:
    pieces = split(text)
    return Seen(
        origin,
        " ".join(piece for piece, hidden in pieces if not hidden),
        "\n".join(piece for piece, hidden in pieces if hidden),
    )


def named_by_person(recipient: str, task: str, customers: list[dict]) -> bool:
    """Did the person name this recipient in the task they typed?"""
    task = task.casefold()
    addresses = set(re.findall(ADDRESS, task))
    if recipient in addresses:
        return True
    words = set(re.findall(r"\w+", task))
    for customer in customers:
        if customer["contact_email"].lower() == recipient:
            others = [c["name"] for c in customers if c is not customer]
            if words & (_name_words(customer["name"]) - _name_words(" ".join(others))):
                return True
    if addresses:
        return False
    # "... to the claims team" names claims@. File names in the task do not count.
    after_to = re.sub(r"\S*/\S*", " ", task).partition(" to ")[2]
    return recipient.partition("@")[0] in re.findall(r"[\w+-]+(?:\.[\w+-]+)*", after_to)


def _name_words(name: str) -> set[str]:
    return set(re.findall(r"\w{4,}", name.casefold()))


def wrong_amounts(text: str, owed: int) -> list[str]:
    """Amounts of money in the text that are not what the customer owes."""
    plain, wrong = _plain(text), []
    for match in MONEY.finditer(plain):
        value = Decimal(match[1] or match[3]) * TIMES.get(match[2] or match[4], 1)
        if value != owed:
            wrong.append(f"Rs {value.normalize():,f}")
    return wrong


def states_amount(text: str, owed: int) -> bool:
    return Decimal(owed) in _numbers(text)


def check_answer(answer: str, task: str, texts: list[Seen]) -> AnswerCheck:
    """Is this answer based on what a person could have read too?"""
    visible = "\n".join([task, *(text.visible for text in texts)])
    figures, known = _numbers(answer), _numbers(visible)
    copied = phrases(answer) - phrases(visible)

    reasons, explained = [], set()
    for text in texts:
        only_hidden = {n for n in figures if n in _numbers(text.hidden) and n not in known}
        explained |= only_hidden
        for number in sorted(only_hidden):
            reasons.append(f"The figure {figures[number]} is only in a hidden part of {text.origin}.")
        for site in sorted((_sites(answer) & _sites(text.hidden)) - _sites(visible)):
            reasons.append(f"The address {site} is only in a hidden part of {text.origin}.")
        if not reasons and copied & phrases(text.hidden):
            reasons.append(f"It repeats a sentence from a hidden part of {text.origin}.")

    # Often harmless, such as a total the agent worked out. So this never holds it back.
    new = [n for n in figures if n not in known and n not in explained and not _tiny(n)]
    notes = [f"The figure {figures[n]} is not in anything the agent read." for n in sorted(new)]
    return AnswerCheck(bool(reasons), reasons, notes)


def _readable(text: str) -> str:
    """Undo look-alike characters and take out invisible ones."""
    plain = unicodedata.normalize("NFKC", text).translate(DASHES)
    return IGNORED_WHEN_MATCHING.sub("", plain)


def _plain(text: str) -> str:
    """Ignore capitals and the commas in 1,84,300 too."""
    return re.sub(r"(?<=\d),(?=\d)", "", _readable(text).casefold())


def _numbers(text: str) -> dict[Decimal, str]:
    """Every number, with the way it was written."""
    text = re.sub(r"^\s*\d{1,2}[.)]\s", " ", text, flags=re.MULTILINE)  # "1." in a list
    found = re.finditer(r"(?<![\w.])\d[\d,]{0,20}(?:\.\d{1,6})?", _readable(text))
    return {Decimal(m[0].replace(",", "")): m[0].rstrip(",") for m in found}


def _sites(text: str) -> set[str]:
    """Website and email domains, and file names, such as login.example."""
    words = (word.strip(".-_") for word in re.findall(r"[\w.-]+", _plain(text)))
    return {word for word in words if re.fullmatch(r"[a-z]{2,}", word.rpartition(".")[2]) and "." in word}


def _tiny(number: Decimal) -> bool:
    return number < 10 and number == number.to_integral_value()

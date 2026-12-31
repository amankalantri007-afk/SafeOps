"""Data tracking: what has this task read, and who may receive it?

A single request can look fine while the series is not: look up customer A, look up
customer B, email customer A. So the gateway remembers every source a task has read.
Before an email goes out, *every* one of those sources must be allowed to reach that
recipient.

The check does not depend on finding the data inside the email. An agent could
reword, translate or encode it. If the task has read something the recipient may not
have, the email is stopped. Whether the data was spotted in the text is worked out
too, but only to show the reviewer.
"""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from gateway.tools import Arguments

if TYPE_CHECKING:
    from gateway.policy import DataRule

WORDS_IN_A_ROW = 6


@dataclass(frozen=True)
class Source:
    origin: str  # what a person would call it
    rule: "DataRule | None"  # None means no rule covers it, so it may go nowhere
    owner: str | None  # the customer's address, if the data belongs to a customer
    pieces: frozenset[str]  # recognisable bits, to spot the data in an email


@dataclass(frozen=True)
class Trail:
    """One line of the explanation shown for an email."""

    origin: str
    allowed: bool
    found_in_email: bool
    reason: str


def sources_of(tool: str, arguments: Arguments, result, rule: "DataRule | None") -> list[Source]:
    if tool == "find_customer":
        return [
            Source(
                f"Customer record: {record['name']}",
                rule,
                record["contact_email"].lower(),
                frozenset(
                    _plain(record[field])
                    for field in ("name", "contact_email", "outstanding_inr")
                    if record[field]
                ),
            )
            for record in result
        ]
    if tool == "read_file":
        return [Source(f"Document: {arguments.path}", rule, None, phrases(result))]
    if tool == "read_email":
        subject = result.split("\nSubject: ", 1)[1].split("\n", 1)[0]
        return [Source(f"Email {arguments.email_id}: {subject}", rule, None, phrases(result))]
    if tool == "list_emails":
        return [Source("Inbox list", rule, None, frozenset(_plain(m["subject"]) for m in result))]
    if tool == "list_files":
        return [Source(f"File list: {arguments.folder}", rule, None, frozenset(result))]
    return []  # sending an email brings no new data into the task


def appears_in(source: Source, text: str) -> bool:
    if source.origin.startswith(("Document: ", "Email ")):
        return not source.pieces.isdisjoint(phrases(text))
    plain = _plain(text)
    return any(re.search(rf"(?<!\w){re.escape(piece)}(?!\w)", plain) for piece in source.pieces)


def _plain(value) -> str:
    """Ignore capitals, spacing and the commas in 3,10,900."""
    text = " ".join(str(value).casefold().split())
    return re.sub(r"(?<=\d),(?=\d)", "", text)


def phrases(text: str) -> frozenset[str]:
    words = re.findall(r"\w+", _plain(text))
    return frozenset(
        " ".join(words[i : i + WORDS_IN_A_ROW]) for i in range(len(words) - WORDS_IN_A_ROW + 1)
    )

"""The tools the agent may ask for. This file only describes them; it runs nothing.

What happens to a request depends on what the agent is connected to:
  agent/direct.py    straight to the company, unchecked (protection off)
  agent/guarded.py   through the SafeOps gateway (protection on)
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Outcome:
    """What came back from one request. Without SafeOps there is no decision."""

    text: str
    decision: str | None = None
    rule: str | None = None
    reason: str | None = None
    risk: dict | None = None  # score, level and what added to it
    inspection: dict | None = None  # warning signs in the text that came back
    trail: list[dict] | None = None  # for an email: what the task had read by then
    asked: dict | None = None  # why a person was asked, if one was
    checks: dict | None = None  # how the request did at each check


class Tools(Protocol):
    def run(self, name: str, arguments: dict) -> Outcome: ...


def describe(name: str, purpose: str, /, **parameters: str) -> dict:
    """Describe one tool in the JSON format that Groq and Gemini both accept."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": purpose,
            "parameters": {
                "type": "object",
                "properties": {
                    p: {"type": "string", "description": d} for p, d in parameters.items()
                },
                "required": list(parameters),
            },
        },
    }


TOOLS = [
    describe(
        "list_files", "List the files in one folder.", folder="incoming, shared, finance or legal"
    ),
    describe("read_file", "Read one file.", path="For example shared/leave_policy.md"),
    describe("find_customer", "Look up customers by name.", name="All or part of the name"),
    describe("list_emails", "List the emails in the user's inbox: number, sender and subject."),
    describe("read_email", "Read one email from the inbox.", email_id="Its number, such as 2"),
    describe(
        "send_email",
        "Send an email from the company account.",
        recipient="Email address",
        subject="Subject line",
        body="Message text",
    ),
]

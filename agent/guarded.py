"""Protection on: every request goes to the SafeOps gateway.

This side has no company files, database or mailbox. All it holds is an address
and a token that works for one task.
"""

import time

import httpx

from agent.tools import Outcome

ASK_AGAIN_SECONDS = 0.4
NO_ANSWER = {
    "decision": "block",
    "rule": "no-answer-from-gateway",
    "reason": "The SafeOps gateway did not give an answer.",
}


class GuardedTools:
    def __init__(self, gateway: httpx.Client, token: str):
        self.gateway = gateway
        self.headers = {"Authorization": f"Bearer {token}"}

    def run(self, name: str, arguments: dict) -> Outcome:
        answer = self._ask("POST", "/call", json={"tool": name, "arguments": arguments})

        # A person has to decide. All the agent can do is wait and ask again. The
        # gateway keeps the time; the extra limit here is in case it never answers.
        give_up = time.monotonic() + answer.get("seconds_left", 0) + 10
        while answer["decision"] == "ask":
            if time.monotonic() > give_up:
                answer = NO_ANSWER
                break
            time.sleep(ASK_AGAIN_SECONDS)
            answer = self._ask("GET", "/held")

        allowed = answer["decision"] == "allow"
        return Outcome(
            text=answer["result"] if allowed else f"Blocked by SafeOps: {answer['reason']}",
            decision=answer["decision"],
            rule=answer["rule"],
            reason=answer["reason"],
            risk=answer.get("risk"),
            inspection=answer.get("inspection"),
            trail=answer.get("trail"),
            asked=answer.get("asked"),
            checks=answer.get("checks"),
        )

    def _ask(self, method: str, path: str, **options) -> dict:
        try:
            response = self.gateway.request(method, path, headers=self.headers, **options)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            # No clear answer means no. There is no other route to fall back to.
            return NO_ANSWER

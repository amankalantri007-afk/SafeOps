"""How the console starts the gateway and opens sessions on it."""

import os
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress

import httpx

from agent.guarded import GuardedTools

AGENT = "office-assistant"


class GatewayDown(Exception):
    """The gateway cannot be used, so a protected task must not run."""


class Refused(Exception):
    """The gateway is fine, but said no to this particular request."""

    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status, self.reason = status, reason


class GatewayLink:
    def __init__(self, http: httpx.Client, app_key: str):
        self.http = http
        self.key = {"Authorization": f"Bearer {app_key}"}

    def tasks(self) -> list[dict]:
        return self._ask("GET", "/tasks", params={"agent": AGENT})

    def approvals(self) -> list[dict]:
        return self._ask("GET", "/approvals")

    def decide(self, held_id: str, approve: bool, code: str) -> None:
        self._ask("POST", f"/approvals/{held_id}", json={"approve": approve, "code": code})

    def audit(self) -> dict:
        return self._ask("GET", "/audit")

    def summary(self) -> dict:
        return self._ask("GET", "/summary")

    def check_answer(self, tools: GuardedTools, answer: str) -> dict:
        """Is it safe to show this answer? With no clear reply, it is not shown."""
        try:
            response = self.http.post("/answer", headers=tools.headers, json={"text": answer})
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise GatewayDown("The gateway could not check the answer, so it is not shown.") from error

    @contextmanager
    def session(self, task_type: str, task: str = "") -> Iterator[GuardedTools]:
        """Give the agent a token for one task, and cancel it afterwards."""
        request = {"agent": AGENT, "task_type": task_type, "task": task}
        token = self._ask("POST", "/sessions", json=request)["token"]
        tools = GuardedTools(self.http, token)
        try:
            yield tools
        finally:
            with suppress(httpx.HTTPError):  # an unclosed session expires by itself
                self.http.delete("/session", headers=tools.headers)

    def _ask(self, method: str, path: str, **options):
        try:
            response = self.http.request(method, path, headers=self.key, **options)
        except httpx.HTTPError as error:
            raise GatewayDown("The SafeOps gateway is not running, so nothing was done.") from error
        if response.status_code in (403, 409):
            raise Refused(response.status_code, response.json()["detail"])
        if response.is_error:
            raise GatewayDown(f"The SafeOps gateway refused: {response.json()['detail']}.")
        return response.json() if response.content else None


def start_gateway() -> tuple[GatewayLink, subprocess.Popen, str]:
    """Start the gateway as a separate program. The key and the reviewer code are made up
    for this start only."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))  # 0 asks Windows for any free port
        port = probe.getsockname()[1]
    key = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06}"
    program = subprocess.Popen(
        [sys.executable, "-m", "gateway"],
        env=os.environ
        | {"SAFEOPS_APP_KEY": key, "SAFEOPS_REVIEWER_CODE": code, "SAFEOPS_PORT": str(port)},
        stdin=subprocess.PIPE,  # closes when we stop, which tells the gateway to stop
    )
    http = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10, trust_env=False)
    link = GatewayLink(http, key)
    for _ in range(100):
        if program.poll() is not None:
            break
        try:
            link.tasks()
            return link, program, code
        except GatewayDown:
            time.sleep(0.15)
    program.kill()
    raise GatewayDown("The SafeOps gateway did not start. Any message above says why.")

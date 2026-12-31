"""SafeOps as a public website: python -m console.online

A demo that anybody can open. Every visitor gets a company of their own in a temporary
folder, with their own gateway, reviewer code and audit log, so visitors cannot see or
disturb each other. It is deleted after half an hour without use.

What is different from the version on your own computer:
  - No real AI, so nobody can use up a key.
  - The evaluation shows the saved results. Running it would overload a small server.
  - The reviewer code is shown on the page, because there is no black window to look at.
  - The gateway still has its own address, but it runs inside the same program.
"""

import os
import re
import secrets
import socket
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from threading import Lock, Thread

import httpx
import uvicorn
from starlette.concurrency import run_in_threadpool
from starlette.middleware.exceptions import ExceptionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.staticfiles import StaticFiles

from agent.models import ModelError
from console.gateway_link import GatewayLink
from console.server import SCREEN, create_app
from gateway.policy import Policy
from gateway.server import create_gateway

COOKIE = "safeops_visitor"
VISITOR = re.compile(r"[\w-]{22}")
MOST_VISITORS = 40
IDLE_SECONDS = 30 * 60
SAFE_TO_REMOVE_AFTER = 3 * 60  # when full, somebody away this long makes room
MOST_REQUESTS_EACH = 6  # at the same time
LONGEST_REQUEST = 20_000  # bytes


def no_real_ai():
    raise ModelError("The online demo does not use a real AI.")


@dataclass
class Visitor:
    folder: tempfile.TemporaryDirectory
    page: object  # the console, exactly as on your own computer
    gateway: object
    last_seen: float = field(default_factory=time.monotonic)


class Full(Exception):
    pass


class Visitors:
    """Everybody who is trying the demo right now."""

    def __init__(self, gateway_address: str):
        self.address = gateway_address
        self.policy = Policy.load()
        # Shared, so that a new visitor costs little.
        self.connections = httpx.HTTPTransport(
            verify=False, limits=httpx.Limits(max_connections=200, max_keepalive_connections=20)
        )
        self.all: dict[str, Visitor] = {}
        self.busy = Counter()
        self.lock = Lock()

    def get(self, name: str) -> Visitor:
        with self.lock:
            visitor = self.all.get(name)
            if visitor is None:
                self._make_room()
                visitor = self.all[name] = self._welcome(name)
            visitor.last_seen = time.monotonic()
            return visitor

    def _welcome(self, name: str) -> Visitor:
        folder = tempfile.TemporaryDirectory(prefix="safeops-", ignore_cleanup_errors=True)
        data = Path(folder.name)
        key, code = secrets.token_urlsafe(32), f"{secrets.randbelow(1_000_000):06}"
        # The base address is plain http inside this computer; nothing secret leaves it.
        http = httpx.Client(
            base_url=f"{self.address}/{name}", timeout=30, trust_env=False, transport=self.connections
        )
        page = create_app(
            GatewayLink(http, key),
            data,
            live_model=no_real_ai,
            hosts=["*"],  # checked once for everybody, in create_website
            demo_code=code,
        )
        gateway = create_gateway(key, code, data, self.policy, secrets.token_bytes(32))
        return Visitor(folder, page, gateway)

    def _make_room(self) -> None:
        now = time.monotonic()
        idle = sorted((v.last_seen, name) for name, v in self.all.items() if not self.busy[name])
        for last_seen, name in idle:
            full = len(self.all) >= MOST_VISITORS
            if now - last_seen > (SAFE_TO_REMOVE_AFTER if full else IDLE_SECONDS):
                self.all.pop(name).folder.cleanup()
        if len(self.all) >= MOST_VISITORS:
            raise Full


def create_gateways(visitors: Visitors):
    """One small server for all gateways. The first part of the path says whose it is."""

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        _, name, path = scope["path"].split("/", 2)
        visitor = visitors.all.get(name)
        if visitor is None:
            await PlainTextResponse("Gone", 404)(scope, receive, send)
            return
        path = f"/{path}"
        await visitor.gateway(scope | {"path": path, "raw_path": path.encode()}, receive, send)

    return app


def create_website(visitors: Visitors, hosts: list[str]):
    """The public address: the page for everybody, and /api/ for each visitor alone."""
    screen = ExceptionMiddleware(StaticFiles(directory=SCREEN, html=True))  # 404 for no such file

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        headers = {name.decode("latin-1"): value.decode("latin-1") for name, value in scope["headers"]}
        known = _visitor_in(headers.get("cookie", ""))
        name = known or secrets.token_urlsafe(16)

        async def reply(message):
            if message["type"] == "http.response.start" and not known:
                secure = "; Secure" if scope["scheme"] == "https" else ""
                cookie = f"{COOKIE}={name}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400{secure}"
                message = message | {
                    "headers": [*message["headers"], (b"set-cookie", cookie.encode())]
                }
            await send(message)

        if not scope["path"].startswith("/api/"):
            await screen(scope, receive, reply)
            return

        problem = _too_much(scope["method"], headers)
        if not problem and visitors.busy[name] >= MOST_REQUESTS_EACH:
            problem = 429, "Too many requests at once"
        if problem:
            await JSONResponse({"detail": problem[1]}, problem[0])(scope, receive, reply)
            return
        visitors.busy[name] += 1
        try:
            visitor = await run_in_threadpool(visitors.get, name)
            await visitor.page(scope, receive, reply)
        except Full:
            busy = "Many people are trying the demo right now. Please try again in a few minutes"
            await JSONResponse({"detail": busy}, 503)(scope, receive, reply)
        finally:
            visitors.busy[name] -= 1
            if not visitors.busy[name]:
                del visitors.busy[name]

    checked = TrustedHostMiddleware(app, allowed_hosts=hosts)

    async def website(scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/healthz":  # the host asks: still alive?
            await PlainTextResponse("ok")(scope, receive, send)
        else:
            await checked(scope, receive, send)

    return website


def _visitor_in(cookies: str) -> str | None:
    try:
        found = SimpleCookie(cookies).get(COOKIE)
    except CookieError:
        return None
    return found.value if found and VISITOR.fullmatch(found.value) else None


def _too_much(method: str, headers: dict[str, str]) -> tuple[int, str] | None:
    if method in ("GET", "HEAD"):
        return None
    if "transfer-encoding" in headers:
        return 411, "Please say how long the request is"
    if int(headers.get("content-length") or 0) > LONGEST_REQUEST:
        return 413, "That request is too long"
    return None


def start_gateways(visitors: Visitors, port: int) -> None:
    config = uvicorn.Config(
        create_gateways(visitors), host="127.0.0.1", port=port, log_level="warning", lifespan="off"
    )
    Thread(target=uvicorn.Server(config).run, daemon=True).start()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


if __name__ == "__main__":
    inside = free_port()
    everybody = Visitors(f"http://127.0.0.1:{inside}")
    start_gateways(everybody, inside)
    public = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
    allowed = [public] if public else ["127.0.0.1", "localhost"]
    port = int(os.environ.get("PORT", 10000))
    print(f"SafeOps online demo on port {port} for {', '.join(allowed)}", flush=True)
    uvicorn.run(
        create_website(everybody, allowed),
        host="0.0.0.0",
        port=port,
        log_level="warning",
        lifespan="off",
        proxy_headers=True,
        forwarded_allow_ips="*",  # the host's own proxy, which says whether it was https
    )

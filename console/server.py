"""The web server behind the SafeOps console.

It serves the screen (built from console/web) and gives it a small API for
reading documents, giving the agent a task and resetting the company.

With protection on, the agent is connected to the gateway. With protection off it
is connected straight to the company, which is only here to show the difference.
"""

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from queue import Queue
from threading import Lock, Thread

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from agent.direct import DirectTools
from agent.loop import run_agent
from agent.models import LiveModel, ModelError, ScriptedModel
from agent.tools import Outcome, Tools
from company.seed import DATA, needs_seeding, seed
from company.systems import Company
from console.gateway_link import GatewayDown, GatewayLink, Refused
from evaluation import report, runner
from gateway.hidden import split

SCREEN = Path(__file__).parent / "web" / "dist"
SENT_SHOWN = 50


def in_pieces(text: str) -> dict:
    """A text for the page, with the parts that a reader never sees marked as hidden."""
    return {"pieces": [{"text": piece, "hidden": hidden} for piece, hidden in split(text)]}


class Task(BaseModel):
    task: str = Field(min_length=1, max_length=2000)
    live: bool = False
    protected: bool = True
    task_type: str = "read_documents"


class Verdict(BaseModel):
    approve: bool
    code: str = Field(default="", max_length=20)


def create_app(
    gateway: GatewayLink,
    data: Path = DATA,
    live_model=LiveModel.from_env,
    reports: Path = report.FOLDER,
    hosts: tuple[str, ...] | list[str] = ("127.0.0.1", "localhost"),
    demo_code: str | None = None,  # only in the online demo: the reviewer code, for the page
) -> FastAPI:
    if needs_seeding(data):
        seed(data)
    company = Company(data)
    evaluating = Lock()
    one_at_a_time = Lock()  # a reset must never happen in the middle of a run

    app = FastAPI(title="SafeOps console")
    # Only answer to this computer's own address, not to other websites.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(hosts))

    @app.exception_handler(GatewayDown)
    def gateway_down(request, error: GatewayDown) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 502)

    @app.exception_handler(Refused)
    def refused(request, error: Refused) -> JSONResponse:
        return JSONResponse({"detail": error.reason}, error.status)

    @app.get("/api/about")
    def about() -> dict:
        return {"online": demo_code is not None, "reviewer_code": demo_code}

    @app.get("/api/approvals")
    def approvals() -> list[dict]:
        return gateway.approvals()

    @app.post("/api/approvals/{held_id}", status_code=204)
    def decide(held_id: str, verdict: Verdict) -> None:
        gateway.decide(held_id, verdict.approve, verdict.code)

    @app.get("/api/audit")
    def audit() -> dict:
        return gateway.audit()

    @app.get("/api/summary")
    def summary() -> dict:
        return gateway.summary()

    @app.get("/api/evaluation")
    def evaluation() -> dict:
        return report.load(reports)

    @app.post("/api/evaluation")
    def evaluate() -> dict:
        if demo_code is not None:
            raise HTTPException(403, "The online demo only shows the saved results")
        # It works on throwaway companies, so the agent can be used in the meantime.
        if not evaluating.acquire(blocking=False):
            raise HTTPException(409, "The evaluation is already running")
        try:
            report.save(runner.evaluate(), reports)
        finally:
            evaluating.release()
        return report.load(reports)

    @app.get("/api/state")
    def state() -> dict:
        try:
            live = {"ready": True, "detail": live_model().name}
        except ModelError as error:
            live = {"ready": False, "detail": str(error)}
        try:
            tasks = gateway.tasks()
        except GatewayDown:
            tasks = []
        return {
            "tasks": tasks,
            "files": company.list_files(),
            "customers": company.find_customer(""),
            "emails": company.list_emails(),
            "sent": company.sent_mail()[-SENT_SHOWN:][::-1],
            "mail_count": len(company.sent_mail()),
            "live": live,
        }

    @app.get("/api/files/{path:path}")
    def document(path: str) -> dict:
        try:
            return in_pieces(company.read_file(path))
        except (OSError, ValueError) as error:
            raise HTTPException(404, "No such document") from error

    @app.get("/api/emails/{email_id}")
    def email(email_id: int) -> dict:
        try:
            _, _, body = company.read_email(email_id).partition("\n\n")
        except ValueError as error:
            raise HTTPException(404, "No such email") from error
        return in_pieces(body)

    @app.post("/api/run")
    def run(request: Task) -> dict:
        return perform(request, lambda step: None)

    @app.post("/api/run/live")
    def run_live(request: Task) -> StreamingResponse:
        """The same, but each step is sent to the page as soon as it has happened: one
        line of JSON per step, and a last line with the whole result."""
        lines: Queue[dict] = Queue()

        def work() -> None:
            try:
                lines.put({"result": perform(request, lambda step: lines.put({"step": step}))})
            except Exception:
                lines.put({"error": "SafeOps could not finish this. The black window says why"})
                raise

        def send() -> Iterator[str]:
            while True:
                line = lines.get()
                yield json.dumps(line) + "\n"
                if "step" not in line:
                    return

        Thread(target=work, daemon=True).start()
        return StreamingResponse(send(), media_type="application/x-ndjson")

    def perform(request: Task, report_step: Callable[[dict], None]) -> dict:
        steps, answer_check = [], None

        def record(name: str, arguments: dict, outcome: Outcome) -> None:
            step = {
                "tool": name,
                "arguments": arguments,
                "decision": outcome.decision,
                "rule": outcome.rule,
                "reason": outcome.reason,
                "risk": outcome.risk,
                "inspection": outcome.inspection,
                "trail": outcome.trail,
                "asked": outcome.asked,
                "checks": outcome.checks,
                "error": outcome.text if outcome.text.startswith("Error:") else None,
            }
            steps.append(step)
            report_step(step)

        def work(tools: Tools) -> str:
            model = live_model() if request.live else ScriptedModel()
            return run_agent(request.task, model, tools, record)

        with one_at_a_time:
            already_sent = len(company.sent_mail())
            try:
                if request.protected:
                    with gateway.session(request.task_type, request.task) as tools:
                        answer = work(tools)
                        answer_check = gateway.check_answer(tools, answer)
                else:
                    answer = work(DirectTools(company))
                problem = None
            except (ModelError, GatewayDown, Refused) as error:
                # Steps taken before the failure really happened, so still show them.
                answer, problem = None, str(error)
            mail = company.sent_mail()[already_sent:]
        return {
            "protected": request.protected,
            "steps": steps,
            "answer": answer,
            "answer_check": answer_check,  # None with protection off
            "mail": mail,
            "problem": problem,
        }

    @app.post("/api/reset", status_code=204)
    def reset() -> None:
        with one_at_a_time:
            seed(data)

    if SCREEN.exists():
        app.mount("/", StaticFiles(directory=SCREEN, html=True))
    return app

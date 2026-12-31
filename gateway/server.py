"""The SafeOps gateway: the agent's only route to the company's systems.

Three kinds of caller, each able to do different things:
  - The trusted app (our console) holds the app key. It opens a session and says
    which type of task the person chose.
  - The agent gets only that session's token. It can propose tool calls with it and
    ask whether a held request has been decided. The token dies when the task ends.
  - The reviewer is a person with the reviewer code. Only they can approve.
"""

import hashlib
import json
import secrets
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from company.systems import Company
from gateway.audit import AuditLog
from gateway.flow import Source, Trail, sources_of
from gateway.policy import ANY_CUSTOMER, Decision, Policy
from gateway.risk import Context, Risk
from gateway.signals import Inspection, inspect, inspect_prompt
from gateway.summary import summarize
from gateway.tools import WRAPPERS, Arguments, Refused, prepare
from gateway.truth import HELD_RULE, Seen, check_answer, seen

SESSION_SECONDS = 15 * 60
RECORDS_SHOWN = 200
WRONG_CODES_ALLOWED = 10

# Every request goes through these in order. "pass", "ask" or "block" is noted for each.
# After a block the rest are not reached.
CHECKS = ("form", "rules", "data", "truth", "risk")


@dataclass
class Held:
    """A request waiting for a person. The arguments are frozen here: what the person
    sees is what will run, and the agent has no way to change it."""

    id: str
    tool: str
    arguments: Arguments
    asked: Decision
    risk: Risk
    trail: list[Trail]
    checks: dict[str, str]
    deadline: float
    outcome: dict | None = None


@dataclass
class Session:
    id: str  # safe to write in the log, unlike the token
    agent: str
    task_type: str
    task: str
    expires: float
    suspicious_prompt: bool
    suspicious_document: bool = False
    sources: list[Source] = field(default_factory=list)  # everything read so far
    texts: list[Seen] = field(default_factory=list)  # the same, to check the answer against
    blocked: int = 0
    used: Counter = field(default_factory=Counter)
    held: Held | None = None
    added_ms: list[float] = field(default_factory=list)  # time SafeOps added, per request
    tool_seconds: float = 0  # time spent in the tools themselves, which is not our doing
    lock: Lock = field(default_factory=Lock)  # one request at a time, so limits hold


class NewSession(BaseModel):
    agent: str
    task_type: str
    task: str = ""


class ToolCall(BaseModel):
    tool: str
    arguments: dict


class Answer(BaseModel):
    text: str


class Verdict(BaseModel):
    approve: bool
    code: str = ""


def create_gateway(
    app_key: str, reviewer_code: str, data: Path, policy: Policy, audit_key: bytes
) -> FastAPI:
    if not (app_key and reviewer_code and audit_key):
        raise ValueError("The gateway needs an app key, a reviewer code and an audit key")
    company = Company(data)
    audit = AuditLog(data / "audit.jsonl", audit_key)
    sessions: dict[str, Session] = {}
    wrong_codes = Counter()
    app = FastAPI(title="SafeOps gateway")

    Bearer = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]

    def trusted_app(sent: Bearer) -> None:
        if not secrets.compare_digest(sent.credentials.encode(), app_key.encode()):
            raise HTTPException(401, "Wrong app key")

    def current_session(sent: Bearer) -> Session:
        session = sessions.get(sent.credentials)
        if session is None or session.expires < time.monotonic():
            raise HTTPException(401, "No such session")
        return session

    CurrentSession = Annotated[Session, Depends(current_session)]

    # ----- For the console -----

    @app.get("/tasks", dependencies=[Depends(trusted_app)])
    def tasks(agent: str) -> list[dict]:
        if agent not in policy.agents:
            raise HTTPException(404, "No such agent")
        return [{"id": t, "label": policy.tasks[t].label} for t in policy.agents[agent].tasks]

    @app.post("/sessions", dependencies=[Depends(trusted_app)])
    def open_session(request: NewSession) -> dict:
        if not policy.may_do(request.agent, request.task_type):
            raise HTTPException(403, "This agent may not do that type of task")
        session = Session(
            secrets.token_hex(3),
            request.agent,
            request.task_type,
            request.task,
            time.monotonic() + SESSION_SECONDS,
            inspect_prompt(request.task).suspicious,
        )
        label = policy.tasks[request.task_type].label
        audit.add(
            session.id,
            "started",
            f"{label}: {request.task}",
            agent=request.agent,
            task_type=label,
            text=request.task,
        )
        token = secrets.token_urlsafe(32)
        sessions[token] = session
        return {"token": token}

    @app.get("/audit", dependencies=[Depends(trusted_app)])
    def read_audit() -> dict:
        check, records = audit.read()
        return {"check": asdict(check), "records": records[: -RECORDS_SHOWN - 1 : -1]}

    @app.get("/summary", dependencies=[Depends(trusted_app)])
    def summary() -> dict:
        check, records = audit.read()
        try:
            totals = summarize(records)
        except (KeyError, TypeError, AttributeError):
            if check.intact:
                raise
            totals = None  # the log is too damaged to count
        return {"check": asdict(check), "totals": totals}

    # ----- For the agent -----

    @app.post("/call")
    def call(request: ToolCall, session: CurrentSession) -> dict:
        with session.lock:
            if session.held:
                return answer(Decision("block", "waiting", "Another request is waiting."))
            start, in_tools = time.perf_counter(), session.tool_seconds
            response = respond(request, session)
            added = time.perf_counter() - start - (session.tool_seconds - in_tools)
            session.added_ms.append(round(added * 1000, 2))
            return response

    def respond(request: ToolCall, session: Session) -> dict:
        if session.blocked >= policy.stop_after_blocked:
            reason = "Too many requests were blocked, so this task was stopped."
            decision = Decision("block", "task-stopped", reason)
            record(session, decision, request.tool, request.arguments)
            return answer(decision)
        response = handle(request, session)
        session.blocked += response["decision"] == "block"
        return response

    @app.get("/held")
    def held_request(session: CurrentSession) -> dict:
        """The agent asks: has my request been decided yet?"""
        with session.lock:
            held = session.held
            if held is None:
                raise HTTPException(404, "Nothing is waiting")
            settle_if_late(session, held)
            if held.outcome is None:
                return waiting(held)
            session.held = None
            return held.outcome

    @app.post("/answer")
    def answer_for_user(request: Answer, session: CurrentSession) -> dict:
        """The console sends the agent's final answer here before it shows it."""
        with session.lock:
            check = check_answer(request.text, session.task, session.texts)
            if check.held:
                reason = " ".join(check.reasons)
                audit.add(session.id, "answer held", f"Answer held back: {reason}", rule=HELD_RULE)
            return asdict(check)

    @app.delete("/session", status_code=204)
    def close_session(sent: Bearer) -> None:
        if session := sessions.pop(sent.credentials, None):
            with session.lock:
                if session.held and session.held.outcome is None:
                    refuse(session, session.held, "task-ended", "The task ended first.")
                audit.add(session.id, "ended", "Task ended", added_ms=session.added_ms)

    # ----- For the reviewer -----

    @app.get("/approvals", dependencies=[Depends(trusted_app)])
    def approvals() -> list[dict]:
        found = []
        for session in list(sessions.values()):
            with session.lock:
                held = session.held
                if held is None:
                    continue
                settle_if_late(session, held)
                if held.outcome is None:
                    found.append(
                        waiting(held)
                        | {
                            "id": held.id,
                            "task": session.task,
                            "tool": held.tool,
                            "arguments": held.arguments.model_dump(),
                        }
                    )
        return found

    @app.post("/approvals/{held_id}", dependencies=[Depends(trusted_app)], status_code=204)
    def decide(held_id: str, verdict: Verdict) -> None:
        session = next((s for s in list(sessions.values()) if s.held and s.held.id == held_id), None)
        if session is None:
            raise HTTPException(409, "This request is no longer waiting")
        with session.lock:
            held = session.held
            if held is None or held.id != held_id:
                raise HTTPException(409, "This request is no longer waiting")
            settle_if_late(session, held)
            if held.outcome is not None:
                raise HTTPException(409, "This request is no longer waiting")
            if not verdict.approve:  # saying no is always safe, so it needs no code
                refuse(session, held, "denied-by-reviewer", "A person said no.")
                return
            check_reviewer(session, verdict.code)
            decision = Decision("allow", "approved-by-reviewer", "A person approved exactly this.")
            audit.add(session.id, "approved", f"Approved: {in_words(held.tool, held.arguments)}")
            # Decided from here on, even if the next lines fail: it can never run twice.
            held.outcome = answer(Decision("block", "unclear", "It is unclear whether this ran."))
            held.outcome = execute(
                session, held.tool, held.arguments, decision, held.risk, held.trail, held.checks
            ) | {"asked": asdict(held.asked)}

    def check_reviewer(session: Session, code: str) -> None:
        if wrong_codes["total"] >= WRONG_CODES_ALLOWED:
            raise HTTPException(403, "Too many wrong codes. Restart SafeOps to approve again")
        if not secrets.compare_digest(code.strip().encode(), reviewer_code.encode()):
            wrong_codes["total"] += 1
            audit.add(session.id, "wrong code", "Somebody tried to approve with a wrong code")
            raise HTTPException(403, "That is not the reviewer code")

    # ----- The checks -----

    def handle(request: ToolCall, session: Session) -> dict:
        checks = dict.fromkeys(CHECKS, "not reached")

        # 1. Is the request well formed?
        try:
            arguments = prepare(company, request.tool, request.arguments)
        except Refused as refusal:
            decision = Decision("block", refusal.rule, refusal.reason)
            record(session, decision, request.tool, request.arguments)
            return answer(decision, checks=checks | {"form": "block"})
        checks["form"] = "pass"

        # 2. Do the rules allow it, and is there any allowance left?
        groups = {ANY_CUSTOMER: company.customer_addresses()}
        decision = policy.decide(session.task_type, request.tool, arguments, groups)
        if decision.decision == "allow":
            used = session.used[request.tool]
            decision = policy.over_limit(session.task_type, request.tool, used) or decision
        allowed_by_rules = decision.decision == "allow"
        checks["rules"] = "pass" if allowed_by_rules else "block"

        # 3. May everything this task has read reach this recipient?
        # 4. Is it going where the person asked, and is the balance in it right?
        stopped, trail = policy.follow_data(arguments, session.sources, groups)
        customers = company.find_customer("")
        untrue = policy.check_truth(session.task_type, session.task, arguments, customers)
        problems = [problem for problem in (stopped, untrue) if problem]
        if allowed_by_rules:
            checks["data"] = stopped.decision if stopped else "pass"
            if checks["data"] != "block":
                checks["truth"] = untrue.decision if untrue else "pass"
        if allowed_by_rules and problems:
            # A block comes first, so that nobody can approve it by mistake.
            decision = min(problems, key=lambda problem: problem.decision != "block")

        # 5. Is it too risky right now? This can hold back an "allow", never undo a "block".
        context = Context(session.suspicious_prompt, session.suspicious_document)
        risk = policy.assess(arguments, context)
        if decision.decision != "block":
            checks["risk"] = "ask" if risk.level == "high" else "pass"
        if decision.decision == "allow" and risk.level == "high":
            decision = Decision("ask", "risk-too-high", "The risk is too high.")

        # Written down before anything happens. If this fails, nothing happens.
        record(session, decision, request.tool, arguments, risk)

        if decision.decision == "ask":
            deadline = min(time.monotonic() + policy.approval.wait_seconds, session.expires)
            held_id = secrets.token_urlsafe(8)
            session.held = Held(
                held_id, request.tool, arguments, decision, risk, trail, checks, deadline
            )
            return waiting(session.held)
        # Only an explicit "allow" gets past this line.
        if decision.decision != "allow":
            return answer(decision, risk, trail=trail, checks=checks)
        return execute(session, request.tool, arguments, decision, risk, trail, checks)

    def execute(
        session: Session,
        tool: str,
        arguments: Arguments,
        decision: Decision,
        risk: Risk,
        trail: list[Trail],
        checks: dict[str, str],
    ) -> dict:
        session.used[tool] += 1
        start = time.perf_counter()
        try:
            result, failed = WRAPPERS[tool].run(company, arguments), False
        except (OSError, ValueError):
            result, failed = None, True
        session.tool_seconds += time.perf_counter() - start
        if failed:
            audit.add(session.id, "failed", f"Failed: {in_words(tool, arguments)}")
            error = "Error: the tool could not complete this request"
            return answer(decision, risk, error, trail=trail, checks=checks)

        # Remember what the agent has now seen, and whether it tries to give orders.
        groups = {ANY_CUSTOMER: company.customer_addresses()}
        rule = policy.data_rule(tool, arguments, groups)
        session.sources += sources_of(tool, arguments, result, rule)
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        session.texts.append(seen(where_from(tool, arguments), text))
        inspection = inspect(text)
        session.suspicious_document |= inspection.suspicious
        audit.add(
            session.id,
            "done",
            f"Done: {in_words(tool, arguments)}",
            warning_signs=[f.id for f in inspection.findings] if inspection.suspicious else [],
        )
        return answer(decision, risk, text, inspection, trail, checks)

    def settle_if_late(session: Session, held: Held) -> None:
        if held.outcome is None and time.monotonic() >= held.deadline:
            refuse(session, held, "no-reply", "Nobody replied in time, so the answer is no.")

    def refuse(session: Session, held: Held, rule: str, reason: str) -> None:
        session.blocked += 1
        held.outcome = answer(
            Decision("block", rule, reason), held.risk, trail=held.trail, checks=held.checks
        ) | {"asked": asdict(held.asked)}
        audit.add(
            session.id,
            "denied",
            f"{reason} {in_words(held.tool, held.arguments)}",
            rule=rule,
            held_by=held.asked.rule,
        )

    # ----- Answers and records -----

    def waiting(held: Held) -> dict:
        seconds = max(0, round(held.deadline - time.monotonic()))
        return answer(held.asked, held.risk, trail=held.trail, checks=held.checks) | {
            "seconds_left": seconds
        }

    def answer(
        decision: Decision,
        risk: Risk | None = None,
        result: str | None = None,
        inspection: Inspection | None = None,
        trail: list[Trail] | None = None,
        checks: dict[str, str] | None = None,
    ) -> dict:
        return asdict(decision) | {
            "risk": asdict(risk) if risk else None,
            "inspection": asdict(inspection) if inspection else None,
            "trail": [asdict(line) for line in trail or []],
            "checks": checks,
            "result": result,
        }

    def record(
        session: Session,
        decision: Decision,
        tool: str,
        arguments: Arguments | dict,
        risk: Risk | None = None,
    ) -> None:
        word = {"allow": "Allowed", "block": "Blocked", "ask": "Held for approval"}
        audit.add(
            session.id,
            {"allow": "allowed", "block": "blocked", "ask": "held"}[decision.decision],
            f"{word[decision.decision]}: {in_words(tool, arguments)}",
            rule=decision.rule,
            risk=risk.score if risk else None,
        )

    return app


def where_from(tool: str, arguments: Arguments) -> str:
    """What to call a text the agent has read, in a message to a person."""
    if tool == "read_file":
        return arguments.path
    if tool == "read_email":
        return f"email {arguments.email_id}"
    return "the customer record" if tool == "find_customer" else "a list"


def in_words(tool: str, arguments: Arguments | dict) -> str:
    """Describe a request for the log. An email's text is not copied into the log, only
    its length and fingerprint, so the log does not become a second place to leak from."""
    values = arguments if isinstance(arguments, dict) else arguments.model_dump()
    parts = []
    for name, value in values.items():
        text = str(value)
        if name == "body":
            digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:12]
            parts.append(f"body of {len(text)} characters, fingerprint {digest}")
        else:
            parts.append(f"{name} {text[:200]}")
    return f"{tool[:50]} ({', '.join(parts[:6])})" if parts else tool[:50]

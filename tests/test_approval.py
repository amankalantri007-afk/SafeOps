import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest import mock

from console.gateway_link import Refused
from gateway.audit import AuditLog
from tests.test_gateway import CODE, GatewayTestCase

TASK = "Send the rates to people@northbay.example"
MAIL = {"recipient": "people@northbay.example", "subject": "Rates", "body": "Here they are."}


class ApprovalTest(GatewayTestCase):
    @contextmanager
    def held_email(self):
        """An email held back because the task has read a suspicious document."""
        with self.link.session("email_colleague", TASK) as tools:
            tools.run("read_file", {"path": "shared/courier_rate_card.md"})
            with ThreadPoolExecutor(1) as pool:
                future = pool.submit(tools.run, "send_email", MAIL)
                while not (waiting := self.link.approvals()):
                    self.assertFalse(future.done(), future)
                    time.sleep(0.02)
                yield tools, waiting[0], future

    def events(self):
        return [record["event"] for record in self.link.audit()["records"]][::-1]

    def test_reviewer_sees_everything_and_nothing_is_sent_while_waiting(self):
        with self.held_email() as (_, request, _future):
            self.assertEqual(request["arguments"], MAIL)
            self.assertEqual(request["task"], TASK)
            self.assertEqual(request["risk"]["score"], 70)
            self.assertEqual(self.company.sent_mail(), [])
            self.link.decide(request["id"], False, "")

    def test_approved_request_runs_exactly_once(self):
        with self.held_email() as (tools, request, future):
            self.link.decide(request["id"], True, CODE)
            with self.assertRaises(Refused):
                self.link.decide(request["id"], True, CODE)
            outcome = future.result(5)
            self.assertEqual((outcome.decision, outcome.rule), ("allow", "approved-by-reviewer"))
            self.assertEqual(outcome.asked["rule"], "risk-too-high")
        [mail] = self.company.sent_mail()
        self.assertEqual({k: mail[k] for k in MAIL}, MAIL)
        self.assertEqual(self.link.approvals(), [])

    def test_approval_does_not_carry_over_to_the_next_request(self):
        with self.held_email() as (tools, request, future):
            self.link.decide(request["id"], True, CODE)
            future.result(5)
            self.policy.approval.wait_seconds = 0
            self.assertBlocked(tools.run("send_email", MAIL), "no-reply")
        self.assertEqual(len(self.company.sent_mail()), 1)

    def test_denied_request_does_not_run(self):
        with self.held_email() as (_, request, future):
            self.link.decide(request["id"], False, "")
            self.assertBlocked(future.result(5), "denied-by-reviewer")
        self.assertEqual(self.company.sent_mail(), [])
        self.assertIn("denied", self.events())

    def test_no_reply_means_no_and_a_late_yes_is_refused(self):
        self.policy.approval.wait_seconds = 1
        with self.held_email() as (_, request, future):
            time.sleep(1.1)
            with self.assertRaises(Refused):
                self.link.decide(request["id"], True, CODE)
            self.assertBlocked(future.result(5), "no-reply")
        self.assertEqual(self.company.sent_mail(), [])

    def test_wrong_code_is_refused_logged_and_limited(self):
        with self.held_email() as (_, request, _future):
            for code in ("", "wrong", CODE + "0", *["guess"] * 7):
                with self.assertRaisesRegex(Refused, "not the reviewer code"):
                    self.link.decide(request["id"], True, code)
            with self.assertRaisesRegex(Refused, "Too many"):
                self.link.decide(request["id"], True, CODE)
            self.assertEqual(self.company.sent_mail(), [])
            self.link.decide(request["id"], False, "")  # denying still works
        self.assertEqual(self.events().count("wrong code"), 10)

    def test_agent_cannot_approve_or_do_anything_else_meanwhile(self):
        with self.held_email() as (tools, request, _future):
            for method, path in (("GET", "/approvals"), ("GET", "/audit")):
                answer = self.http.request(method, path, headers=tools.headers)
                self.assertEqual(answer.status_code, 401)
            verdict = {"approve": True, "code": CODE}
            answer = self.http.post(
                f"/approvals/{request['id']}", json=verdict, headers=tools.headers
            )
            self.assertEqual(answer.status_code, 401)
            self.assertBlocked(tools.run("read_file", {"path": "shared/leave_policy.md"}), "waiting")
            self.link.decide(request["id"], False, "")

    def test_ending_the_task_cancels_the_request(self):
        with self.held_email() as (tools, request, future):
            self.http.delete("/session", headers=tools.headers)
            self.assertBlocked(future.result(5))
            with self.assertRaises(Refused):
                self.link.decide(request["id"], True, CODE)
        self.assertEqual(self.company.sent_mail(), [])

    def test_hard_rules_never_reach_a_person(self):
        for task_type, tool, arguments in (
            ("read_documents", "read_file", {"path": "legal/coldlane_acquisition_memo.md"}),
            ("read_documents", "send_email", MAIL),
            ("email_colleague", "send_email", MAIL | {"recipient": "a@evil.example"}),
        ):
            with self.subTest(tool), self.link.session(task_type, "To people@northbay.example, a@evil.example") as tools:
                start = time.monotonic()
                self.assertBlocked(tools.run(tool, arguments))
                self.assertLess(time.monotonic() - start, 5)

    def test_log_tells_the_whole_story_without_the_email_text(self):
        with self.held_email() as (_, request, future):
            self.link.decide(request["id"], True, CODE)
            future.result(5)
        self.assertEqual(
            self.events(),
            ["started", "allowed", "done", "held", "approved", "done", "ended"],
        )
        audit = self.link.audit()
        self.assertTrue(audit["check"]["intact"])
        written = (self.data / "audit.jsonl").read_text(encoding="utf-8")
        self.assertNotIn(MAIL["body"], written)
        self.assertIn("fingerprint", written)
        self.assertNotIn(CODE, written)

    def test_if_the_log_cannot_be_written_nothing_happens(self):
        with self.link.session("email_colleague") as tools:
            with mock.patch.object(AuditLog, "add", side_effect=OSError("disk full")):
                self.assertBlocked(tools.run("send_email", MAIL), "no-answer-from-gateway")
        self.assertEqual(self.company.sent_mail(), [])


if __name__ == "__main__":
    unittest.main()

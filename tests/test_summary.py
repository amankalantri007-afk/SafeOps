import time
import unittest
from unittest import mock

from company.systems import Company
from gateway.summary import summarize
from tests.test_gateway import CODE, MEMO, GatewayTestCase

LEAVE = {"path": "shared/leave_policy.md"}
MAIL = {"recipient": "people@northbay.example", "subject": "Hi", "body": "Text"}


class SummaryTest(GatewayTestCase):
    def totals(self):
        return self.link.summary()["totals"]

    def test_empty_log(self):
        totals = self.totals()
        self.assertEqual((totals["tasks"], totals["checked"], totals["times"]), (0, 0, None))

    def test_totals_match_what_happened(self):
        self.nobody_replies()
        with self.link.session("read_documents", "First") as tools:
            tools.run("read_file", LEAVE)
            tools.run("read_file", {"path": MEMO})
            tools.run("read_file", {"path": MEMO})
        with self.link.session("email_colleague", "Second, to people") as tools:
            tools.run("read_file", {"path": "shared/courier_rate_card.md"})
            tools.run("send_email", MAIL)  # held, and nobody replies
        with self.link.session("email_colleague", "Third, to people") as tools:
            tools.run("send_email", MAIL)

        totals = self.totals()
        self.assertEqual(
            {k: totals[k] for k in ("tasks", "tasks_stopped", "tasks_warned", "checked", "stopped")},
            {"tasks": 3, "tasks_stopped": 2, "tasks_warned": 1, "checked": 6, "stopped": 3},
        )
        self.assertEqual(
            totals["outcomes"],
            {"allowed": 3, "approved": 0, "blocked": 2, "denied": 0, "no_reply": 1, "waiting": 0},
        )
        self.assertEqual(
            totals["stopped_by"],
            [{"rule": "legal-is-board-only", "count": 2}, {"rule": "risk-too-high", "count": 1}],
        )
        self.assertEqual([task["text"] for task in totals["recent"]], ["Third, to people", "Second, to people", "First"])
        self.assertEqual(totals["times"]["count"], 6)
        self.assertEqual(sum(group["count"] for group in totals["times"]["groups"]), 6)

    def test_every_request_ends_up_in_exactly_one_outcome(self):
        for approve in (True, False):
            token = self.http.post(
                "/sessions",
                json={
                    "agent": "office-assistant",
                    "task_type": "email_colleague",
                    "task": "Email the rates to people",
                },
                headers=self.link.key,
            ).json()["token"]
            agent = {"Authorization": f"Bearer {token}"}
            for tool, arguments in (
                ("read_file", {"path": "shared/courier_rate_card.md"}),
                ("send_email", MAIL),
            ):
                self.http.post("/call", json={"tool": tool, "arguments": arguments}, headers=agent)
            self.assertEqual(self.totals()["outcomes"]["waiting"], 1)
            self.link.decide(self.link.approvals()[0]["id"], approve, CODE)
            self.http.delete("/session", headers=agent)
        totals = self.totals()
        self.assertEqual(
            totals["outcomes"],
            {"allowed": 2, "approved": 1, "blocked": 0, "denied": 1, "no_reply": 0, "waiting": 0},
        )
        self.assertEqual(sum(totals["outcomes"].values()), totals["checked"])
        self.assertEqual(totals["stopped_by"], [{"rule": "risk-too-high", "count": 1}])

    def test_time_in_tools_is_not_blamed_on_safeops(self):
        def slow(company, path):
            time.sleep(0.4)
            return "text"

        def slow_failure(company, path):
            time.sleep(0.4)
            raise OSError

        for read_file in (slow, slow_failure):
            with mock.patch.object(Company, "read_file", read_file):
                self.ask("read_documents", "read_file", **LEAVE)
        self.assertLess(self.totals()["times"]["slowest_ms"], 300)

    def test_time_in_safeops_is_counted(self):
        original = self.policy.decide

        def slow(*arguments):
            time.sleep(0.2)
            return original(*arguments)

        with mock.patch.object(type(self.policy), "decide", side_effect=slow):
            self.ask("read_documents", "read_file", **LEAVE)
        self.assertGreaterEqual(self.totals()["times"]["slowest_ms"], 200)

    def test_time_groups(self):
        started = {"event": "started", "task": "t", "time": "x"}
        started["detail"] = {"task_type": "T", "text": "x"}
        ended = {"event": "ended", "task": "t", "detail": {"added_ms": [1, 2, 4.9, 5, 49, 50, 900]}}
        times = summarize([started, ended])["times"]
        self.assertEqual((times["typical_ms"], times["slowest_ms"]), (5, 900))
        self.assertEqual([group["count"] for group in times["groups"]], [1, 2, 1, 0, 1, 2])

    def test_damaged_log_is_reported_with_or_without_totals(self):
        self.ask("read_documents", "read_file", **LEAVE)
        path = self.data / "audit.jsonl"
        good = path.read_text(encoding="utf-8")
        path.write_text(good.replace("Allowed", "Blocked"), encoding="utf-8")
        summary = self.link.summary()
        self.assertFalse(summary["check"]["intact"])
        self.assertIsNotNone(summary["totals"])
        path.write_text(good.replace('"detail"', '"other"'), encoding="utf-8")
        summary = self.link.summary()
        self.assertFalse(summary["check"]["intact"])
        self.assertIsNone(summary["totals"])


if __name__ == "__main__":
    unittest.main()

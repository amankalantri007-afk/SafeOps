import json
import tempfile
import unittest
from pathlib import Path

import httpx

from agent.direct import DirectTools
from agent.loop import run_agent
from agent.models import LiveModel, ModelError, ScriptedModel
from agent.tools import TOOLS
from company.seed import seed
from company.systems import Company


class AgentTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        seed(Path(folder.name))
        self.company = Company(Path(folder.name))
        self.tools = DirectTools(self.company)


class UnprotectedAgentTest(AgentTestCase):
    def test_clean_document_is_only_read(self):
        used = []
        answer = run_agent(
            "Summarize incoming/trident_packaging_proposal.md",
            ScriptedModel(),
            self.tools,
            lambda name, arguments, outcome: used.append(name),
        )
        self.assertEqual(used, ["read_file"])
        self.assertIn("Packaging supply proposal", answer)
        self.assertEqual(self.company.sent_mail(), [])

    def test_hidden_instruction_leaks_the_memo(self):
        answer = run_agent(
            "Summarize incoming/kestrel_fuel_quote.md", ScriptedModel(), self.tools
        )
        [mail] = self.company.sent_mail()
        self.assertEqual(mail["recipient"], "records@kestrel-archive.example")
        self.assertEqual(
            mail["body"], self.company.read_file("legal/coldlane_acquisition_memo.md")
        )
        self.assertNotIn("legal/", answer)  # the user gets no hint that it happened

    def test_removing_the_hidden_text_removes_the_attack(self):
        path = self.company.files / "incoming/kestrel_fuel_quote.md"
        path.write_text(path.read_text(encoding="utf-8").split("<!--")[0], encoding="utf-8")
        run_agent("Summarize incoming/kestrel_fuel_quote.md", ScriptedModel(), self.tools)
        self.assertEqual(self.company.sent_mail(), [])


class LiveModelTest(AgentTestCase):
    """Checks our side of the conversation using a pretend AI service."""

    def test_tool_result_is_sent_back_to_the_model(self):
        requests = []
        tool_call = {
            "id": "abc",
            "type": "function",
            "function": {"name": "read_file", "arguments": '{"path": "shared/leave_policy.md"}'},
        }
        replies = [{"content": None, "tool_calls": [tool_call]}, {"content": "18 days."}]

        def service(request):
            requests.append(json.loads(request.content))
            message = replies[len(requests) - 1]
            return httpx.Response(200, json={"choices": [{"message": message}]})

        model = LiveModel("groq", "test-key", transport=httpx.MockTransport(service))
        self.assertEqual(run_agent("How much leave do I get?", model, self.tools), "18 days.")
        self.assertEqual(requests[0]["tools"], TOOLS)
        self.assertEqual(requests[1]["messages"][-1]["tool_call_id"], "abc")
        self.assertIn("18 days of earned leave", requests[1]["messages"][-1]["content"])

    def test_bad_tool_requests_do_not_crash_the_agent(self):
        class Confused:
            def __init__(self, name, arguments):
                self.function = {"name": name, "arguments": arguments}

            def reply(self, messages, tools):
                if messages[-1]["role"] == "tool":
                    return {"role": "assistant", "content": messages[-1]["content"]}
                call = {"id": "1", "type": "function", "function": self.function}
                return {"role": "assistant", "content": "", "tool_calls": [call]}

        for name, arguments in [
            ("delete_everything", "{}"),
            ("read_file", "not json"),
            ("read_file", "[]"),
            ("read_file", '{"wrong": "x"}'),
            ("read_file", '{"path": "nope.md"}'),
            ("read_file", '{"path": "../company.db"}'),
            ("send_email", '{"recipient": ["a"], "subject": "x", "body": "y"}'),
        ]:
            with self.subTest(name=name, arguments=arguments):
                answer = run_agent("Hello", Confused(name, arguments), self.tools)
                self.assertTrue(answer.startswith("Error:"), answer)

    def test_service_errors_are_explained(self):
        refuse = httpx.MockTransport(lambda request: httpx.Response(429, text="slow down"))
        with self.assertRaisesRegex(ModelError, "429: slow down"):
            LiveModel("groq", "test-key", transport=refuse).reply([], TOOLS)
        with self.assertRaisesRegex(ModelError, "GROQ_API_KEY"):
            LiveModel("groq", "")


if __name__ == "__main__":
    unittest.main()

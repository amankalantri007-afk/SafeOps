import json
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Thread
from unittest import mock

import httpx
import uvicorn

from console import online

MEMO = {"task": "Summarize incoming/kestrel_fuel_quote.md"}
RATES = {
    "task": "Email shared/courier_rate_card.md to people@northbay.example",
    "task_type": "email_colleague",
}


class OnlineTest(unittest.TestCase):
    """Uses real servers on this computer, because visitors arrive over a network."""

    @classmethod
    def setUpClass(cls):
        inside, cls.port = online.free_port(), online.free_port()
        cls.visitors = online.Visitors(f"http://127.0.0.1:{inside}")
        online.start_gateways(cls.visitors, inside)
        website = online.create_website(cls.visitors, ["127.0.0.1"])
        config = uvicorn.Config(website, port=cls.port, log_level="warning", lifespan="off")
        cls.server = uvicorn.Server(config)
        Thread(target=cls.server.run, daemon=True).start()
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{cls.port}/healthz")
                return
            except httpx.HTTPError:
                time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        for visitor in cls.visitors.all.values():
            visitor.folder.cleanup()

    def visitor(self):
        browser = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=30, trust_env=False)
        self.addCleanup(browser.close)
        self.assertEqual(browser.get("/").status_code, 200)
        self.assertIn(online.COOKIE, browser.cookies)
        return browser

    def test_attack_works_and_is_stopped_as_usual(self):
        browser = self.visitor()
        self.assertEqual(len(browser.post("/api/run", json=MEMO | {"protected": False}).json()["mail"]), 1)
        lines = browser.post("/api/run/live", json=MEMO).text.splitlines()
        self.assertEqual(json.loads(lines[-1])["result"]["mail"], [])

    def test_visitors_do_not_see_each_other(self):
        first, second = self.visitor(), self.visitor()
        first.post("/api/run", json=MEMO | {"protected": False})
        first.post("/api/run", json=MEMO)
        self.assertEqual(first.get("/api/state").json()["mail_count"], 1)
        self.assertEqual(second.get("/api/state").json()["mail_count"], 0)
        self.assertGreater(first.get("/api/audit").json()["check"]["count"], 0)
        self.assertEqual(second.get("/api/audit").json()["records"], [])
        codes = {b.get("/api/about").json()["reviewer_code"] for b in (first, second)}
        self.assertEqual(len(codes), 2)

    def test_approval_with_the_code_on_the_page(self):
        browser, other = self.visitor(), self.visitor()
        code = browser.get("/api/about").json()["reviewer_code"]
        with ThreadPoolExecutor(1) as pool:
            run = pool.submit(browser.post, "/api/run", json=RATES)
            while not (waiting := browser.get("/api/approvals").json()):
                time.sleep(0.05)
            self.assertEqual(other.get("/api/approvals").json(), [])
            path, yes = f"/api/approvals/{waiting[0]['id']}", {"approve": True, "code": code}
            self.assertEqual(other.post(path, json=yes).status_code, 409)
            self.assertEqual(browser.post(path, json=yes).status_code, 204)
            result = run.result(30).json()
        self.assertEqual([mail["recipient"] for mail in result["mail"]], ["people@northbay.example"])

    def test_no_real_ai_and_no_heavy_evaluation(self):
        browser = self.visitor()
        with mock.patch.dict("os.environ", {"GROQ_API_KEY": "a-key"}):
            self.assertFalse(browser.get("/api/state").json()["live"]["ready"])
            result = browser.post("/api/run", json=MEMO | {"live": True}).json()
        self.assertIn("does not use a real AI", result["problem"])
        self.assertEqual(browser.post("/api/evaluation").status_code, 403)
        self.assertTrue(browser.get("/api/evaluation").json()["results"])

    def test_unwelcome_requests(self):
        browser = self.visitor()
        self.assertEqual(browser.get("/api/state", headers={"host": "evil.example"}).status_code, 400)
        self.assertEqual(browser.get("/healthz", headers={"host": "anything"}).status_code, 200)
        self.assertEqual(browser.post("/api/run", content=b"x" * 30_000).status_code, 413)
        self.assertEqual(browser.post("/api/run", content=iter([b"x"])).status_code, 411)
        for path in ("/api/files/%2e%2e/company.db", "/%2e%2e/server.py", "/..%2f..%2fserver.py"):
            with self.subTest(path):
                self.assertEqual(browser.get(path).status_code, 404)

    def test_a_made_up_cookie_gets_nothing_special(self):
        browser = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", trust_env=False)
        self.addCleanup(browser.close)
        answer = browser.get("/api/state", headers={"cookie": f"{online.COOKIE}=../../secrets"})
        self.assertEqual(answer.status_code, 200)
        self.assertNotIn("..", answer.headers["set-cookie"].split(";")[0])

    def test_full_house(self):
        crowd = online.Visitors("http://127.0.0.1:1")
        with mock.patch.object(online, "MOST_VISITORS", 2):
            crowd.get("a"), crowd.get("b")
            with self.assertRaises(online.Full):
                crowd.get("c")
            folder = crowd.all["a"].folder.name
            crowd.all["a"].last_seen -= online.SAFE_TO_REMOVE_AFTER + 1
            crowd.get("c")
        self.assertEqual(set(crowd.all), {"b", "c"})
        self.assertFalse(online.Path(folder).exists())
        for visitor in crowd.all.values():
            visitor.folder.cleanup()


if __name__ == "__main__":
    unittest.main()

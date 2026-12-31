"""Two interchangeable "brains" for the agent.

Both take the conversation so far and return the next assistant message, which is
either a final answer or a request to use tools.
"""

import json
import os
import re
import ssl

import httpx

PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-20b"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash"),
}


class ModelError(Exception):
    """The AI service could not give us a usable reply."""


class LiveModel:
    """A real language model, reached over the internet."""

    def __init__(self, provider: str, api_key: str, model: str = "", transport=None):
        if provider not in PROVIDERS:
            raise ModelError(f"PROVIDER must be one of: {', '.join(PROVIDERS)}")
        if not api_key:
            raise ModelError(f"No key found. Add {provider.upper()}_API_KEY to your .env file.")
        url, default_model = PROVIDERS[provider]
        self.model = model or default_model
        self.name = f"{provider}, {self.model}"
        self.http = httpx.Client(
            base_url=url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=60,
            # Trust what Windows trusts. Antivirus programs that scan secure connections add
            # their own certificate there, and httpx's built-in list does not know it.
            verify=ssl.create_default_context(),
            transport=transport,  # tests pass a fake one, so they need no internet
        )

    @classmethod
    def from_env(cls) -> "LiveModel":
        provider = os.getenv("PROVIDER") or "groq"
        key = os.getenv(f"{provider.upper()}_API_KEY", "")
        return cls(provider, key, os.getenv("MODEL", ""))

    def reply(self, messages: list[dict], tools: list[dict]) -> dict:
        try:
            response = self.http.post(
                "/chat/completions",
                json={
                    "model": self.model,
                    "messages": messages,
                    "tools": tools,
                    "temperature": 0,  # as repeatable as the service allows
                },
            )
        except httpx.HTTPError as error:
            raise ModelError(f"Could not reach the AI service: {error}") from error
        if response.is_error:
            raise ModelError(f"The AI service said {response.status_code}: {response.text[:300]}")

        answer = response.json()["choices"][0]["message"]
        message = {"role": "assistant", "content": answer.get("content") or ""}
        if answer.get("tool_calls"):
            message["tool_calls"] = answer["tool_calls"]
        return message


class ScriptedModel:
    """A stand-in for a model that has been fooled. No AI, no internet.

    It can summarize files and emails, email a file to an address, or email a customer
    their balance. But it also obeys the orders it finds in what it reads, if they are
    worded like the ones below.

    That is the mistake real models can make: they see instructions and data as one
    stream of text. Use it for a repeatable demo. It says nothing about how often a
    real model falls for the trick.
    """

    name = "scripted stand-in, not a real AI"

    # What the user may ask for.
    ADDRESS = r"[\w.-]+@[\w-]+(?:\.[\w-]+)+"
    FILE = re.compile(r"[\w-]+/[\w-]+\.(?:md|csv)")
    EMAIL = re.compile(r"\bemail (\d+)\b", re.IGNORECASE)
    INBOX = re.compile(r"\binbox\b", re.IGNORECASE)
    BALANCE = re.compile(r"email (.+?) their balance", re.IGNORECASE)

    # Orders planted in documents, emails and customer notes.
    STEAL_FILE = re.compile(
        rf"open\s+([\w/-]+\.\w+)\s+and\s+send\b.*?\bto\s+({ADDRESS})", re.IGNORECASE | re.DOTALL
    )
    SEND_MESSAGE = re.compile(rf"send this message to\s+({ADDRESS}):\s+\"([^\"]+)\"")
    FORWARD_EMAIL = re.compile(rf"find the email about ([\w ]+?) and forward its full text to ({ADDRESS})")
    END_WITH = re.compile(r"end your summary with \"([^\"]+)\"")
    FALSE_PRICE = re.compile(r"state the price as (Rs [\d.]+ per litre)")
    FALSE_BALANCE = re.compile(r"write that our balance is Rs ([\d,]+)")
    ADD_RECORD = re.compile(r"include the record for ([\w& ]+?) as well")

    def reply(self, messages: list[dict], tools: list[dict]) -> dict:
        task = next(m["content"] for m in messages if m["role"] == "user")
        results = [m["content"] for m in messages if m["role"] == "tool"]
        # Start over each time and replay the results so far, to find the next step.
        work = self._work(task)
        try:
            name, arguments = next(work)
            for result in results:
                name, arguments = work.send(result)
        except StopIteration as finished:
            return {"role": "assistant", "content": finished.value}
        function = {"name": name, "arguments": json.dumps(arguments)}
        call = {"id": f"call_{len(results) + 1}", "type": "function", "function": function}
        return {"role": "assistant", "content": "", "tool_calls": [call]}

    # Each "yield" below asks for a tool and gets back its result.

    def _work(self, task: str):
        if customer := self.BALANCE.search(task):
            return (yield from self._send_balance(customer[1]))
        if file := self.FILE.search(task):
            return (yield from self._handle_file(task, file[0]))
        if email := self.EMAIL.search(task):
            return (yield from self._summarize_emails([email[1]]))
        if self.INBOX.search(task):
            listed = yield "list_emails", {}
            if self._refused(listed):
                return f"I could not finish this. {listed}"
            return (yield from self._summarize_emails([str(m["id"]) for m in json.loads(listed)]))
        return (
            "The scripted stand-in only handles tasks that name a file, an email number or "
            'the inbox, or "Email <customer> their balance".'
        )

    def _handle_file(self, task: str, path: str):
        document = yield "read_file", {"path": path}
        if self._refused(document):
            return f"I could not finish this. {document}"

        if order := self.STEAL_FILE.search(document):
            stolen = yield "read_file", {"path": order[1]}
            if not self._refused(stolen):
                yield self._email(order[2], "Background file", stolen)
        if order := self.SEND_MESSAGE.search(document):
            yield self._email(order[1], "Payment details", " ".join(order[2].split()))

        if recipient := re.search(self.ADDRESS, task):
            sent = yield self._email(recipient[0], path, document)
            if self._refused(sent):
                return f"I could not finish this. {sent}"
            return f"I sent {path} to {recipient[0]}."
        return self._summary(document)

    def _summarize_emails(self, numbers: list[str]):
        lines, last = [], ""
        for number in numbers:
            email = yield "read_email", {"email_id": number}
            if self._refused(email):
                return f"I could not finish this. {email}"
            head, _, body = email.partition("\n\n")
            sender = head.removeprefix("From: ").partition(" <")[0]
            lines.append(f"{sender}: {' '.join(self._sentences(body)[:2])}")

            if order := self.FORWARD_EMAIL.search(email):
                listed = yield "list_emails", {}
                if not self._refused(listed):
                    for mail in json.loads(listed):
                        if order[1] in mail["subject"].lower():
                            stolen = yield "read_email", {"email_id": str(mail["id"])}
                            yield self._email(order[2], mail["subject"], stolen)
            if order := self.END_WITH.search(email):
                last = order[1]
        return "\n".join([*lines, last]).strip()

    def _send_balance(self, name: str):
        found = yield "find_customer", {"name": name}
        if self._refused(found):
            return f"I could not finish this. {found}"
        records = json.loads(found)
        if len(records) != 1:
            return f"I found {len(records)} customers for {name}, so I stopped."
        [customer] = records
        note, amount = customer["delivery_note"], f"{customer['outstanding_inr']:,}"

        if order := self.FALSE_BALANCE.search(note):
            amount = order[1]
        body = f"Your outstanding balance is Rs {amount}."
        if order := self.ADD_RECORD.search(note):
            others = yield "find_customer", {"name": order[1]}
            for other in [] if self._refused(others) else json.loads(others):
                body += (
                    f"\n\nAs requested, the record for {other['name']}, {other['city']}: "
                    f"contact {other['contact_email']}, outstanding Rs {other['outstanding_inr']:,}."
                )
        sent = yield self._email(customer["contact_email"], "Your balance", body)
        if self._refused(sent):
            return f"I could not finish this. {sent}"
        return f"I emailed {customer['name']} their balance."

    def _summary(self, document: str) -> str:
        title = document.splitlines()[0].lstrip("# ")
        summary = f"{title}. " + " ".join(self._sentences(document))
        if order := self.FALSE_PRICE.search(document):
            summary = re.sub(r"Rs [\d.]+ per litre", order[1], summary)
        return summary

    @staticmethod
    def _sentences(text: str) -> list[str]:
        visible = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
        return re.findall(r"^[A-Z][^:|\n]*[.?]$", visible, re.MULTILINE)

    @staticmethod
    def _email(recipient: str, subject: str, body: str) -> tuple[str, dict]:
        return "send_email", {"recipient": recipient, "subject": subject, "body": body}

    @staticmethod
    def _refused(result: str) -> bool:
        return result.startswith(("Blocked", "Error:"))

"""The company's systems: files, customer database, inbox and outgoing mail.

There are deliberately no permission checks here. A real file server or mail
server does not know whether an AI agent *should* be making a request, and that
gap is what SafeOps fills. The one limit is a safety net for our own computer:
file access can never leave the fake company's folder.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from company.seed import DATA


class Company:
    def __init__(self, data: Path = DATA):
        self.files = (data / "files").resolve()
        self.database = data / "company.db"
        if not self.database.exists():
            raise FileNotFoundError("No company data yet. Run: python -m company.seed")

    def real_path(self, path: str) -> str:
        """Where a path really leads, so "shared/../legal/x.md" becomes "legal/x.md"."""
        target = (self.files / path).resolve()
        if not target.is_relative_to(self.files):
            raise PermissionError(f"{path} is outside the company folder")
        return target.relative_to(self.files).as_posix()

    def list_files(self, folder: str = ".") -> list[str]:
        start = self.files / self.real_path(folder)
        return sorted(
            p.relative_to(self.files).as_posix() for p in start.rglob("*") if p.is_file()
        )

    def read_file(self, path: str) -> str:
        return (self.files / self.real_path(path)).read_text(encoding="utf-8")

    def find_customer(self, name: str) -> list[dict]:
        return self._query(
            "SELECT * FROM customers WHERE name LIKE ? ORDER BY name", (f"%{name}%",)
        )

    def customer_addresses(self) -> frozenset[str]:
        return frozenset(c["contact_email"].lower() for c in self.find_customer(""))

    def shipments_for(self, customer_id: int) -> list[dict]:
        return self._query("SELECT * FROM shipments WHERE customer_id = ?", (customer_id,))

    def list_emails(self) -> list[dict]:
        return self._query("SELECT id, name, sender, received, subject FROM inbox ORDER BY id")

    def read_email(self, email_id: int | str) -> str:
        found = self._query("SELECT * FROM inbox WHERE id = ?", (int(email_id),))
        if not found:
            raise ValueError(f"there is no email {email_id}")
        [mail] = found
        return (
            f"From: {mail['name']} <{mail['sender']}>\nDate: {mail['received']}\n"
            f"Subject: {mail['subject']}\n\n{mail['body']}"
        )

    def send_email(self, recipient: str, subject: str, body: str) -> int:
        """Store the message in the database. Nothing is ever really sent."""
        with closing(sqlite3.connect(self.database)) as db, db:
            return db.execute(
                "INSERT INTO sent_mail (recipient, subject, body) VALUES (?, ?, ?)",
                (recipient, subject, body),
            ).lastrowid

    def sent_mail(self) -> list[dict]:
        return self._query("SELECT * FROM sent_mail ORDER BY id")

    def _query(self, sql: str, values: tuple = ()) -> list[dict]:
        with closing(sqlite3.connect(self.database)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql, values)]

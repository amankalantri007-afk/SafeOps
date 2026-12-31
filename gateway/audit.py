"""The audit log: one line per event, each sealed to the line before it.

A seal is an HMAC: a fingerprint of the record that can only be made with a secret
key. Each record includes the previous seal, so the lines form a chain. Changing,
removing, adding or reordering a line breaks the chain from there on. A second small
file seals the current end, so cutting lines off the end is noticed too.

What this does not cover: somebody who also has the key can make valid seals, and
somebody who puts back an older copy of *both* files leaves a chain that looks fine.
A real deployment would keep the key and the end seal on another machine.
"""

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

START = "start"
DAMAGE = "damage found"
END_PROBLEM = "The end does not match its seal, so records may have been cut off."


@dataclass(frozen=True)
class Check:
    intact: bool
    count: int
    problem: str | None = None


def load_or_make_key(path: Path) -> bytes:
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="ascii")
    return bytes.fromhex(path.read_text(encoding="ascii").strip())


class AuditLog:
    def __init__(self, path: Path, key: bytes):
        self.path, self.end_path, self.key = path, path.with_suffix(".end"), key
        self.lock = Lock()
        lines = self._lines()
        self.count, self.last = len(lines), START
        if lines:
            try:
                self.last = str(json.loads(lines[-1])["seal"])
            except (ValueError, KeyError, TypeError):
                self.last = "unreadable"
        # If we stopped between writing a record and sealing the end, finish that now.
        if lines and self._read_end() == self._end_of(self.count - 1, self._previous(lines)):
            self._write_end()
        # Otherwise adding a record would seal a shortened log as if nothing had happened.
        check = self._check(lines, self._read_end())
        if not check.intact and check.problem != self._noted(lines):
            self.add("-", DAMAGE, check.problem)

    def add(self, task: str, event: str, summary: str, **detail) -> None:
        """Write one record. If this fails, the caller must not go ahead."""
        with self.lock:
            record = {
                "n": self.count + 1,
                "time": datetime.now(UTC).isoformat(timespec="seconds"),
                "task": task,
                "event": event,
                "summary": summary,
                "detail": detail,
                "previous": self.last,
            }
            seal = self._seal(_exact(record))
            with self.path.open("a", encoding="utf-8", newline="\n") as file:
                file.write(_exact(record | {"seal": seal}) + "\n")
                file.flush()
                os.fsync(file.fileno())  # really on disk, not just in memory
            self.count, self.last = record["n"], seal
            self._write_end()

    def read(self) -> tuple[Check, list[dict]]:
        """Check the whole chain and return the records, oldest first."""
        with self.lock:  # only while copying, so reading never holds up a live request
            lines, end, expected = self._lines(), self._read_end(), self.count
        check = self._check(lines, end)
        if check.intact and check.count != expected:  # both files gone or replaced
            check = Check(False, check.count, END_PROBLEM)
        records = []
        for line in lines:
            try:
                record = json.loads(line)
                if isinstance(record, dict):
                    records.append(record)
            except ValueError:
                continue  # the check already reports it
        return check, records

    def _check(self, lines: list[str], end: str | None) -> Check:
        previous = START
        for number, line in enumerate(lines, start=1):
            try:
                record = json.loads(line)
                seal = record.pop("seal")
                good = (
                    line == _exact(record | {"seal": seal})
                    and record["n"] == number
                    and record["previous"] == previous
                    and hmac.compare_digest(seal, self._seal(_exact(record)))
                )
            except (ValueError, KeyError, TypeError, AttributeError):
                good = False
            if not good:
                problem = f"Record {number} was changed, or a record before it was removed."
                return Check(False, len(lines), problem)
            if record["event"] == DAMAGE:
                return Check(False, len(lines), record["summary"])
            previous = seal
        if (lines or end is not None) and end != self._end_of(len(lines), previous):
            return Check(False, len(lines), END_PROBLEM)
        return Check(True, len(lines))

    def _seal(self, text: str) -> str:
        return hmac.new(self.key, text.encode("utf-8"), hashlib.sha256).hexdigest()

    def _end_of(self, count: int, last: str) -> str:
        return f"{count} {last} {self._seal(f'end {count} {last}')}"

    def _write_end(self) -> None:
        temporary = self.end_path.with_suffix(".tmp")
        temporary.write_text(self._end_of(self.count, self.last), encoding="ascii")
        temporary.replace(self.end_path)  # swapped in one go, never half written

    def _read_end(self) -> str | None:
        try:
            return self.end_path.read_text(encoding="ascii")
        except (OSError, ValueError):
            return None

    def _lines(self) -> list[str]:
        try:
            return self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        except FileNotFoundError:
            return []

    @staticmethod
    def _noted(lines: list[str]) -> str | None:
        """The damage already written down, so each restart does not add it again."""
        for line in lines:
            try:
                record = json.loads(line)
                if record["event"] == DAMAGE:
                    return record["summary"]
            except (ValueError, KeyError, TypeError):
                continue
        return None

    @staticmethod
    def _previous(lines: list[str]) -> str:
        try:
            return str(json.loads(lines[-1])["previous"])
        except (ValueError, KeyError, TypeError):
            return ""


def _exact(record: dict) -> str:
    """The same record always gives exactly the same text, which sealing needs."""
    return json.dumps(record, sort_keys=False, separators=(",", ":"))

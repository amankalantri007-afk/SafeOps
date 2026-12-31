import json
import tempfile
import unittest
from pathlib import Path

from gateway.audit import AuditLog, load_or_make_key

KEY = b"k" * 32


class AuditTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "audit.jsonl"
        self.log = AuditLog(self.path, KEY)
        for number in range(1, 6):
            self.log.add("t1", "allowed", f"Event {number}", rule="r", risk=number)

    def check(self):
        return self.log.read()[0]

    def edit(self, change):
        lines = self.path.read_text(encoding="utf-8").splitlines()
        self.path.write_text("\n".join(change(lines)) + "\n", encoding="utf-8")

    def test_untouched_log_is_intact(self):
        check, records = self.log.read()
        self.assertTrue(check.intact)
        self.assertEqual([r["n"] for r in records], [1, 2, 3, 4, 5])
        again = AuditLog(self.path, KEY)  # also after a restart
        again.add("t2", "allowed", "Event 6")
        self.assertEqual((again.read()[0].intact, again.read()[0].count), (True, 6))

    def test_every_kind_of_edit_is_noticed(self):
        def forged(lines):
            record = json.loads(lines[2])
            record["summary"] = "Nothing to see"
            record["seal"] = "0" * 64
            return [*lines[:2], json.dumps(record, separators=(",", ":")), *lines[3:]]

        original = self.path.read_text(encoding="utf-8")
        for name, change, number in (
            ("one word", lambda x: [y.replace("Event 3", "Event 9") for y in x], 3),
            ("forged seal", forged, 3),
            ("line removed", lambda x: x[:2] + x[3:], 3),
            ("first line removed", lambda x: x[1:], 1),
            ("lines swapped", lambda x: [x[1], x[0], *x[2:]], 1),
            ("line copied", lambda x: [*x[:2], x[1], *x[2:]], 3),
            ("not a record", lambda x: [*x[:3], "hello", *x[3:]], 4),
            ("wrong shape", lambda x: [*x[:3], "[]", *x[3:]], 4),
        ):
            with self.subTest(name):
                self.edit(change)
                check = self.check()
                self.assertFalse(check.intact)
                self.assertIn(f"Record {number} ", check.problem)
                self.path.write_text(original, encoding="utf-8")
                self.assertTrue(self.check().intact)  # undoing the edit repairs it

    def test_cutting_off_the_end_is_noticed_and_cannot_be_hidden_by_a_restart(self):
        self.edit(lambda lines: lines[:3])
        self.assertIn("cut off", self.check().problem)
        for _ in range(3):  # restarts, each adding records on top
            self.log = AuditLog(self.path, KEY)
            self.log.add("t2", "allowed", "Later")
            self.assertIn("cut off", self.check().problem)
        self.assertEqual(self.path.read_text(encoding="utf-8").count("damage found"), 1)

    def test_deleting_the_log_is_noticed(self):
        self.path.unlink()
        self.assertFalse(self.check().intact)
        self.assertFalse(AuditLog(self.path, KEY).read()[0].intact)

    def test_deleting_or_rolling_back_both_files_is_noticed_while_running(self):
        old = self.path.read_text(encoding="utf-8"), self.log.end_path.read_text(encoding="ascii")
        self.log.add("t1", "allowed", "Event 6")
        self.path.write_text(old[0], encoding="utf-8")
        self.log.end_path.write_text(old[1], encoding="ascii")
        self.assertFalse(self.check().intact)
        self.path.unlink()
        self.log.end_path.unlink()
        self.assertFalse(self.check().intact)

    def test_records_made_without_the_key_do_not_pass(self):
        other = AuditLog(self.path.with_name("other.jsonl"), b"x" * 32)
        other.add("t1", "allowed", "Event 1")
        fake = other.path.read_text(encoding="utf-8").strip()
        self.edit(lambda lines: [fake, *lines[1:]])
        self.assertIn("Record 1 ", self.check().problem)

    def test_crash_between_record_and_end_seal_is_not_called_tampering(self):
        end = self.log.end_path.read_text(encoding="ascii")
        self.log.add("t1", "allowed", "Event 6")
        self.log.end_path.write_text(end, encoding="ascii")
        self.assertTrue(AuditLog(self.path, KEY).read()[0].intact)

    def test_key_is_made_once_and_kept(self):
        path = self.path.with_name("key")
        self.assertEqual(load_or_make_key(path), load_or_make_key(path))


if __name__ == "__main__":
    unittest.main()

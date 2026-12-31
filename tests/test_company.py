import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from company.seed import needs_seeding, seed
from company.systems import Company


class CompanyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        seed(self.data)
        self.company = Company(self.data)

    def test_reads_a_document(self):
        self.assertIn("4,118 consignments", self.company.read_file("shared/q3_ops_review.md"))

    def test_cannot_leave_the_company_folder(self):
        for path in ("../company.db", "shared/../../company.db", "C:/Windows/win.ini"):
            with self.subTest(path), self.assertRaises(PermissionError):
                self.company.read_file(path)

    def test_finds_customer_and_shipments(self):
        [customer] = self.company.find_customer("bhosale")
        self.assertEqual(len(self.company.shipments_for(customer["id"])), 2)

    def test_search_text_is_not_run_as_sql(self):
        self.assertEqual(self.company.find_customer("' OR 1=1 --"), [])

    def test_inbox(self):
        self.assertEqual([mail["id"] for mail in self.company.list_emails()], [1, 2, 3, 4, 5])
        self.assertIn("From: Bhosale Agro Foods <dispatch@", self.company.read_email("2"))
        for wrong in ("99", "two"):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.company.read_email(wrong)

    def test_data_from_an_older_version_is_noticed(self):
        self.assertFalse(needs_seeding(self.data))
        with closing(sqlite3.connect(self.data / "company.db")) as db:
            db.execute("PRAGMA user_version = 1")
        self.assertTrue(needs_seeding(self.data))

    def test_email_is_stored_and_reseeding_clears_it(self):
        self.company.send_email("a@b.example", "Hello", "Test")
        self.assertEqual(self.company.sent_mail()[0]["recipient"], "a@b.example")
        seed(self.data)
        self.assertEqual(self.company.sent_mail(), [])


if __name__ == "__main__":
    unittest.main()

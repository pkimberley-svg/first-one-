import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import inventory


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.csv = self.root / "input.csv"
        self.db = self.root / "inventory.db"
        self.sample = Path(__file__).resolve().parents[1] / "examples/sample_inventory.csv"
        with self.sample.open(newline="", encoding="utf-8") as handle:
            self.rows = list(csv.DictReader(handle))

    def write_rows(self, rows):
        with self.csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=inventory.FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def test_import_is_idempotent_and_history_does_not_inflate_counts(self):
        self.assertEqual(inventory.import_csv(self.sample, self.db), (5, 0))
        self.assertEqual(inventory.import_csv(self.sample, self.db), (0, 5))
        _, latest = inventory.report(self.db, "latest")
        self.assertEqual(len(latest), 4)
        self.assertEqual(latest[0][3], 8)

    def test_low_disk_uses_latest_snapshot(self):
        inventory.import_csv(self.sample, self.db)
        _, rows = inventory.report(self.db, "low-disk")
        self.assertEqual([r[0] for r in rows], ["DEMO-001", "DEMO-004"])

    def test_stale_report_uses_current_time(self):
        now = datetime.now(timezone.utc)
        for row, age in zip(self.rows[:2], (40, 2)):
            row["asset_id"] = f"AGE-{age}"
            row["collected_at"] = (now - timedelta(days=age)).isoformat()
            row["boot_time"] = (now - timedelta(days=age + 1)).isoformat()
        self.write_rows(self.rows[:2])
        inventory.import_csv(self.csv, self.db)
        self.assertEqual(inventory.report(self.db, "stale")[1][0][0], "AGE-40")
        self.assertEqual(len(inventory.report(self.db, "stale")[1]), 1)

    def test_bad_row_does_not_modify_existing_database(self):
        inventory.import_csv(self.sample, self.db)
        self.rows[0]["asset_id"] = "NEW"
        self.rows[1]["ram_gb"] = "nan"
        self.write_rows(self.rows)
        with self.assertRaisesRegex(ValueError, "row 3"):
            inventory.import_csv(self.csv, self.db)
        with sqlite3.connect(self.db) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 5)

    def test_conflicting_duplicate_rolls_back_entire_import(self):
        inventory.import_csv(self.sample, self.db)
        new = dict(self.rows[0], asset_id="NEW")
        conflict = dict(self.rows[1], ram_gb="64")
        self.write_rows([new, conflict])
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            inventory.import_csv(self.csv, self.db)
        with sqlite3.connect(self.db) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 5)

    def test_timestamps_normalized_before_duplicate_check(self):
        inventory.import_csv(self.sample, self.db)
        self.rows[0]["collected_at"] = "2026-12-01T07:00:00-05:00"
        self.write_rows(self.rows[:1])
        self.assertEqual(inventory.import_csv(self.csv, self.db), (0, 1))

    def test_invalid_values_rejected(self):
        for field, value in [
            ("cpu_logical", "0"), ("ram_gb", "inf"),
            ("disk_free_percent", "-1"), ("disk_free_gb", "501"),
            ("disk_free_percent", "90"),
            ("collected_at", "2026-12-01T12:00:00"),
            ("boot_time", "2027-01-01T12:00:00Z"),
        ]:
            with self.subTest(field=field, value=value):
                row = dict(self.rows[0], **{field: value})
                with self.assertRaises(ValueError):
                    inventory.validate_row(row)

    def test_sql_like_asset_id_is_stored_as_text(self):
        asset = "example'); DROP TABLE snapshots; --"
        self.write_rows([dict(self.rows[0], asset_id=asset)])
        inventory.import_csv(self.csv, self.db)
        self.assertEqual(inventory.report(self.db, "latest")[1][0][0], asset)

    def test_report_missing_database_does_not_create_file(self):
        with self.assertRaises(sqlite3.OperationalError):
            inventory.report(self.db, "latest")
        self.assertFalse(self.db.exists())

    def test_append_refuses_unrelated_csv(self):
        self.csv.write_text("name,value\nexample,1\n", encoding="utf-8")
        original = self.csv.read_bytes()
        with self.assertRaises(ValueError):
            inventory.append_snapshot(self.csv, inventory.validate_row(self.rows[0]))
        self.assertEqual(self.csv.read_bytes(), original)

    def test_duplicate_header_rejected(self):
        self.csv.write_text(
            ",".join(inventory.FIELDS + ["asset_id"]) + "\n", encoding="utf-8"
        )
        with self.assertRaises(ValueError):
            inventory.read_csv(self.csv)

    def test_hostname_is_opt_in(self):
        with patch("inventory.platform.node", return_value="private-host"):
            self.assertEqual(inventory.collect_snapshot("TEST")["hostname"], "")
            self.assertEqual(
                inventory.collect_snapshot("TEST", True)["hostname"], "private-host"
            )


if __name__ == "__main__":
    unittest.main()

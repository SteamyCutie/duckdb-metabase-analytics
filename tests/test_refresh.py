import tempfile
import unittest
from pathlib import Path

import duckdb

from scripts.refresh import refresh


class RefreshTest(unittest.TestCase):
    def test_duration_quality_backup_and_rejected_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, db = root / "input.csv", root / "analytics.duckdb"
            header = "unique_key,created_date,closed_date,borough,complaint_type\n"
            rows = (
                "1,2025-01-01 11:00,2025-01-01 12:30, queens ,Pothole\n"
                "2,2025-01-02,,BRONX,Street Light\n"
                "3,2025-01-02,2025-01-01,BRONX,Street Light\n"
            )
            src.write_text(header + rows)
            refresh(db, src)
            refresh(db, src)
            self.assertTrue(db.with_suffix(".duckdb.bak").is_file())
            src.write_text(header + rows + rows)
            with self.assertRaises(ValueError):
                refresh(db, src)
            with duckdb.connect(str(db), read_only=True) as conn:
                self.assertEqual(
                    conn.execute(
                        "select count(*), count(resolution_hours), avg(resolution_hours) from fct_requests"
                    ).fetchone(),
                    (3, 1, 1.5),
                )
                self.assertEqual(
                    conn.execute(
                        "select borough from fct_requests where request_id='1'"
                    ).fetchone(),
                    ("QUEENS",),
                )

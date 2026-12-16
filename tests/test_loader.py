"""Tests for CSV snapshot loading, validation, deduplication, and JSON rules parsing."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from datetime import date
from pathlib import Path

from monitor.loader import load_rules, load_snapshots


class TestLoader(unittest.TestCase):
    """Verify loader behavior on valid, out-of-order, and dirty real-world inputs."""

    def _write_temp(self, content: str, suffix: str) -> Path:
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=suffix, delete=False, encoding="utf-8", newline=""
        )
        tmp.write(content)
        tmp.close()
        self.addCleanup(lambda p=Path(tmp.name): p.unlink(missing_ok=True))
        return Path(tmp.name)

    def test_sorts_out_of_order_dates_per_host(self) -> None:
        csv_path = self._write_temp(
            "\n".join(
                [
                    "date,host,used_gb,total_gb,inode_pct",
                    "2026-09-03,db-01,800,1000,50",
                    "2026-09-01,db-01,700,1000,40",
                    "2026-09-02,app-01,200,500,30",
                    "2026-09-02,db-01,750,1000,45",
                ]
            ),
            ".csv",
        )
        result = load_snapshots(csv_path)
        self.assertEqual(
            [s.date for s in result["db-01"]],
            [date(2026, 9, 1), date(2026, 9, 2), date(2026, 9, 3)],
        )
        self.assertEqual([s.date for s in result["app-01"]], [date(2026, 9, 2)])

    def test_skips_dirty_rows_with_stderr_warnings(self) -> None:
        csv_path = self._write_temp(
            "\n".join(
                [
                    "date,host,used_gb,total_gb,inode_pct",
                    "2026-09-01,db-01,100,0,50",        # total_gb == 0
                    "2026-09-02,db-01,-10,1000,50",     # negative used_gb
                    "2026-09-03,db-01,NaN,1000,50",     # NaN
                    "bad-date,db-01,100,1000,50",       # malformed date
                    "2026-09-04,db-01,100,1000,105",    # inode_pct > 100
                    "2026-09-05,db-01,500,1000,60",     # valid row
                ]
            ),
            ".csv",
        )
        stderr_buf = io.StringIO()
        with contextlib.redirect_stderr(stderr_buf):
            result = load_snapshots(csv_path)

        self.assertEqual(len(result["db-01"]), 1)
        self.assertEqual(result["db-01"][0].date, date(2026, 9, 5))
        warnings = stderr_buf.getvalue()
        self.assertEqual(warnings.count("Warning: skipping invalid CSV row"), 5)

    def test_deduplicates_same_date_and_host_keeping_latest(self) -> None:
        csv_path = self._write_temp(
            "\n".join(
                [
                    "date,host,used_gb,total_gb,inode_pct",
                    "2026-09-01,db-01,500,1000,40",
                    "2026-09-01,db-01,750,1000,55",
                ]
            ),
            ".csv",
        )
        stderr_buf = io.StringIO()
        with contextlib.redirect_stderr(stderr_buf):
            result = load_snapshots(csv_path)

        self.assertEqual(len(result["db-01"]), 1)
        self.assertEqual(result["db-01"][0].used_gb, 750.0)
        self.assertIn("duplicate snapshot", stderr_buf.getvalue())

    def test_missing_csv_column_raises_value_error(self) -> None:
        csv_path = self._write_temp(
            "date,host,used_gb,total_gb\n2026-09-01,db-01,100,1000\n",
            ".csv",
        )
        with self.assertRaises(ValueError):
            load_snapshots(csv_path)

    def test_invalid_rules_skipped_with_warning_and_non_array_raises(self) -> None:
        non_array = self._write_temp('{"id": "1"}', ".json")
        with self.assertRaises(ValueError):
            load_rules(non_array)

        mixed_rules = self._write_temp(
            "["
            '{"id": "bad-1", "host": "db-01", "type": "unknown_rule"},'
            '{"id": "bad-2", "host": "db-01", "type": "utilization_pct", '
            '"threshold_pct": 85, "hysteresis_pct": -1},'
            '{"id": "ok-1", "host": "db-01", "type": "utilization_pct", "threshold_pct": 85}'
            "]",
            ".json",
        )
        stderr_buf = io.StringIO()
        with contextlib.redirect_stderr(stderr_buf):
            rules = load_rules(mixed_rules)

        self.assertEqual(len(rules), 1)
        self.assertEqual(rules[0].id, "ok-1")
        self.assertEqual(stderr_buf.getvalue().count("Warning: skipping invalid rule"), 2)


if __name__ == "__main__":
    unittest.main()

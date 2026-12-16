"""End-to-end CLI tests running alerts.py as a subprocess."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ALERTS_SCRIPT = REPO_ROOT / "alerts.py"


class TestCLI(unittest.TestCase):
    """Verify end-to-end execution of `python alerts.py <csv> <json>`."""

    def _write_temp(self, content: str, suffix: str) -> Path:
        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=suffix, delete=False, encoding="utf-8", newline=""
        )
        tmp.write(content)
        tmp.close()
        self.addCleanup(lambda p=Path(tmp.name): p.unlink(missing_ok=True))
        return Path(tmp.name)

    def _run_cli(self, csv_path: Path | str, json_path: Path | str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ALERTS_SCRIPT), str(csv_path), str(json_path)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_end_to_end_matches_brief_output_and_natural_rule_sort(self) -> None:
        csv_path = self._write_temp(
            "\n".join(
                [
                    "date,host,used_gb,total_gb,inode_pct",
                    "2026-09-03,db-prod-01,850,1000,66.5",
                    "2026-09-01,db-prod-01,820,1000,62.0",
                    "2026-09-02,db-prod-01,830,1000,64.0",
                    "2026-09-01,app-node-02,310,500,78.5",
                    "2026-09-02,app-node-02,320,500,80.0",
                    "2026-09-03,app-node-02,330,500,82.0",
                    "2026-09-04,app-node-02,370,500,85.0",
                    "2026-09-05,app-node-02,410,500,88.0",
                    "2026-09-06,db-prod-01,920,1000,70.0",
                    "2026-09-04,db-prod-01,865,1000,67.0",
                    "2026-09-05,db-prod-01,885,1000,68.0",
                    "2026-09-07,app-node-02,300,500,80.0",
                    "2026-09-08,app-node-02,300,500,86.0",
                ]
            ),
            ".csv",
        )
        rules_path = self._write_temp(
            json.dumps(
                [
                    {
                        "id": "10",
                        "host": "db-prod-01",
                        "type": "utilization_pct",
                        "threshold_pct": 90,
                        "hysteresis_pct": 3,
                    },
                    {
                        "id": "1",
                        "host": "db-prod-01",
                        "type": "utilization_pct",
                        "threshold_pct": 85,
                        "hysteresis_pct": 3,
                    },
                    {
                        "id": "2",
                        "host": "app-node-02",
                        "type": "daily_growth_gb",
                        "min_delta_gb": 40,
                        "streak_days": 2,
                    },
                    {
                        "id": "3",
                        "host": "db-prod-01",
                        "type": "days_to_full",
                        "lookback_days": 4,
                        "max_days_left": 5,
                    },
                    {
                        "id": "4",
                        "host": "app-node-02",
                        "type": "inode_divergence",
                        "min_gap_pct": 25,
                    },
                ]
            ),
            ".json",
        )

        proc = self._run_cli(csv_path, rules_path)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertEqual(
            proc.stdout.strip().splitlines(),
            [
                "2026-09-03 1 db-prod-01 utilization_pct >= 85%",
                "2026-09-05 2 app-node-02 daily_growth_gb >= 40GB (2d)",
                "2026-09-06 3 db-prod-01 days_to_full <= 5d (4d)",
                "2026-09-06 10 db-prod-01 utilization_pct >= 90%",
                "2026-09-08 4 app-node-02 inode_divergence >= 25%",
            ],
        )

    def test_prints_nothing_when_no_alerts_fire(self) -> None:
        csv_path = self._write_temp(
            "date,host,used_gb,total_gb,inode_pct\n2026-09-01,db-01,100,1000,10\n",
            ".csv",
        )
        rules_path = self._write_temp(
            '[{"id": "1", "host": "db-01", "type": "utilization_pct", "threshold_pct": 85}]',
            ".json",
        )
        proc = self._run_cli(csv_path, rules_path)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")

    def test_missing_file_returns_nonzero_exit_code(self) -> None:
        proc = self._run_cli("does_not_exist.csv", "does_not_exist.json")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Error:", proc.stderr)


if __name__ == "__main__":
    unittest.main()

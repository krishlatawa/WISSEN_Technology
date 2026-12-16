"""CLI entrypoint for the Server Disk Capacity Monitor."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from monitor.engine import evaluate_all_rules
from monitor.loader import load_rules, load_snapshots


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(
        description="Evaluate disk and inode capacity rules against daily host snapshots."
    )
    parser.add_argument(
        "disk_usage_csv",
        type=Path,
        help="Path to the CSV file containing daily host snapshots.",
    )
    parser.add_argument(
        "rules_json",
        type=Path,
        help="Path to the JSON file containing alert rules.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return an exit status code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        snapshots_by_host = load_snapshots(args.disk_usage_csv)
        rules = load_rules(args.rules_json)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    alerts = evaluate_all_rules(snapshots_by_host, rules)
    for alert in alerts:
        print(alert.format_line())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

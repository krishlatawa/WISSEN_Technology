"""CSV snapshot and JSON rule loaders with validation and deduplication."""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from monitor.models import Rule, Snapshot

REQUIRED_CSV_COLUMNS = ("date", "host", "used_gb", "total_gb", "inode_pct")

RULE_REQUIRED_PARAMS: dict[str, tuple[str, ...]] = {
    "utilization_pct": ("threshold_pct",),
    "daily_growth_gb": ("min_delta_gb", "streak_days"),
    "days_to_full": ("lookback_days", "max_days_left"),
    "inode_divergence": ("min_gap_pct",),
}


def _parse_finite_float(raw: Any, field_name: str) -> float:
    """Parse a value as a finite float or raise ValueError."""
    if isinstance(raw, bool):
        raise ValueError(f"{field_name} must be a number, got bool")
    val = float(raw)
    if not math.isfinite(val):
        raise ValueError(f"{field_name} must be finite, got {raw!r}")
    return val


def _parse_positive_int(raw: Any, field_name: str) -> int:
    """Parse a value as a positive integer (>= 1) or raise ValueError."""
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"{field_name} must be an integer, got {raw!r}")
    if raw < 1:
        raise ValueError(f"{field_name} must be >= 1, got {raw}")
    return raw


def load_snapshots(csv_path: str | Path) -> dict[str, list[Snapshot]]:
    """Load, validate, deduplicate, and chronologically sort snapshots per host.

    Invalid rows are skipped with a warning to stderr.
    Duplicate (date, host) rows keep the last seen row with a warning to stderr.
    """
    path = Path(csv_path)
    deduped: dict[tuple[date, str], Snapshot] = {}

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"CSV file '{path}' is empty or missing a header row.")

        reader.fieldnames = [name.strip() for name in reader.fieldnames]
        missing = [col for col in REQUIRED_CSV_COLUMNS if col not in reader.fieldnames]
        if missing:
            raise ValueError(
                f"CSV file '{path}' is missing required columns: {', '.join(missing)}"
            )

        for line_num, raw_row in enumerate(reader, start=2):
            row = {k: (v.strip() if v is not None else "") for k, v in raw_row.items()}
            try:
                snap_date = date.fromisoformat(row["date"])
                host = row["host"]
                if not host:
                    raise ValueError("host cannot be empty")
                used_gb = _parse_finite_float(row["used_gb"], "used_gb")
                total_gb = _parse_finite_float(row["total_gb"], "total_gb")
                inode_pct = _parse_finite_float(row["inode_pct"], "inode_pct")

                if used_gb < 0:
                    raise ValueError(f"used_gb must be >= 0, got {used_gb}")
                if total_gb <= 0:
                    raise ValueError(f"total_gb must be > 0, got {total_gb}")
                if not (0.0 <= inode_pct <= 100.0):
                    raise ValueError(
                        f"inode_pct must be between 0 and 100, got {inode_pct}"
                    )
            except (ValueError, KeyError, TypeError) as exc:
                print(
                    f"Warning: skipping invalid CSV row at line {line_num}: {exc}",
                    file=sys.stderr,
                )
                continue

            key = (snap_date, host)
            if key in deduped:
                print(
                    f"Warning: duplicate snapshot for ({snap_date.isoformat()}, {host}) "
                    f"at line {line_num}; keeping latest row",
                    file=sys.stderr,
                )
            deduped[key] = Snapshot(
                date=snap_date,
                host=host,
                used_gb=used_gb,
                total_gb=total_gb,
                inode_pct=inode_pct,
            )

    by_host: dict[str, list[Snapshot]] = defaultdict(list)
    for snap in deduped.values():
        by_host[snap.host].append(snap)

    for snaps in by_host.values():
        snaps.sort(key=lambda s: s.date)

    return dict(by_host)


def load_rules(json_path: str | Path) -> list[Rule]:
    """Load and validate alert rules from a JSON configuration file."""
    path = Path(json_path)
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)

    if not isinstance(data, list):
        raise ValueError(f"Rules file '{path}' must contain a JSON array.")

    rules: list[Rule] = []
    for idx, item in enumerate(data):
        try:
            if not isinstance(item, dict):
                raise ValueError(f"Rule at index {idx} must be a JSON object.")

            rule_id = str(item.get("id", "")).strip()
            host = str(item.get("host", "")).strip()
            rule_type = str(item.get("type", "")).strip()

            if not rule_id:
                raise ValueError(f"Rule at index {idx} is missing a non-empty 'id'.")
            if not host:
                raise ValueError(f"Rule '{rule_id}' is missing a non-empty 'host'.")
            if rule_type not in RULE_REQUIRED_PARAMS:
                raise ValueError(
                    f"Rule '{rule_id}' has unsupported type '{rule_type}'."
                )

            for req_param in RULE_REQUIRED_PARAMS[rule_type]:
                if req_param not in item:
                    raise ValueError(
                        f"Rule '{rule_id}' ({rule_type}) is missing '{req_param}'."
                    )

            params = _validate_rule_params(rule_id, rule_type, item)
            rules.append(Rule(id=rule_id, host=host, type=rule_type, params=params))
        except (ValueError, TypeError, KeyError) as exc:
            print(
                f"Warning: skipping invalid rule at index {idx}: {exc}",
                file=sys.stderr,
            )

    return rules


def _validate_rule_params(
    rule_id: str, rule_type: str, item: dict[str, Any]
) -> dict[str, Any]:
    """Validate and normalize type-specific rule parameters."""
    if rule_type == "utilization_pct":
        threshold = _parse_finite_float(item["threshold_pct"], "threshold_pct")
        hysteresis = _parse_finite_float(
            item.get("hysteresis_pct", 0), "hysteresis_pct"
        )
        if hysteresis < 0:
            raise ValueError(
                f"Rule '{rule_id}': hysteresis_pct must be >= 0, got {hysteresis}"
            )
        return {"threshold_pct": threshold, "hysteresis_pct": hysteresis}

    if rule_type == "daily_growth_gb":
        min_delta = _parse_finite_float(item["min_delta_gb"], "min_delta_gb")
        streak_days = _parse_positive_int(item["streak_days"], "streak_days")
        return {"min_delta_gb": min_delta, "streak_days": streak_days}

    if rule_type == "days_to_full":
        lookback_days = _parse_positive_int(item["lookback_days"], "lookback_days")
        max_days_left = _parse_finite_float(item["max_days_left"], "max_days_left")
        if max_days_left < 0:
            raise ValueError(
                f"Rule '{rule_id}': max_days_left must be >= 0, got {max_days_left}"
            )
        return {"lookback_days": lookback_days, "max_days_left": max_days_left}

    if rule_type == "inode_divergence":
        min_gap = _parse_finite_float(item["min_gap_pct"], "min_gap_pct")
        return {"min_gap_pct": min_gap}

    raise ValueError(f"Unsupported rule type: {rule_type}")

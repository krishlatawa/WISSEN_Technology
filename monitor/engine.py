"""Rule evaluation coordinator and deterministic alert ordering."""

from __future__ import annotations

import re

from monitor.models import Alert, Rule, Snapshot
from monitor.rules import RULE_EVALUATORS


def natural_rule_id_key(rule_id: str) -> list[tuple[int, int | str]]:
    """Return a sort key that orders numeric segments numerically and text lexicographically."""
    parts = re.split(r"(\d+)", rule_id)
    key: list[tuple[int, int | str]] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part))
    return key


def evaluate_all_rules(
    snapshots_by_host: dict[str, list[Snapshot]],
    rules: list[Rule],
) -> list[Alert]:
    """Evaluate all rules against their target hosts and sort alerts by date then rule_id."""
    alerts: list[Alert] = []

    for rule in rules:
        evaluator = RULE_EVALUATORS[rule.type]
        host_snapshots = snapshots_by_host.get(rule.host, [])
        if not host_snapshots:
            continue
        alerts.extend(evaluator(host_snapshots, rule))

    alerts.sort(key=lambda alert: (alert.date, natural_rule_id_key(alert.rule_id)))
    return alerts

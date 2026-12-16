"""Rule evaluators for disk and inode capacity monitoring."""

from __future__ import annotations

from collections import deque
from typing import Callable

from monitor.models import Alert, Rule, Snapshot


def _fmt_num(value: float | int) -> str:
    """Format whole numbers without '.0' and decimals compactly."""
    as_float = float(value)
    if as_float.is_integer():
        return str(int(as_float))
    return f"{as_float:g}"


def eval_utilization_pct(snapshots: list[Snapshot], rule: Rule) -> list[Alert]:
    """Fire when disk utilization >= threshold_pct; re-arm strictly below (threshold - hysteresis)."""
    threshold = rule.params["threshold_pct"]
    hysteresis = rule.params["hysteresis_pct"]
    rearm_below = threshold - hysteresis

    alerts: list[Alert] = []
    active = False

    for snap in snapshots:
        util = snap.disk_util_pct
        if not active and util >= threshold:
            alerts.append(
                Alert(
                    date=snap.date,
                    rule_id=rule.id,
                    host=rule.host,
                    message=f"utilization_pct >= {_fmt_num(threshold)}%",
                )
            )
            active = True
        elif active and util < rearm_below:
            active = False

    return alerts


def eval_daily_growth_gb(snapshots: list[Snapshot], rule: Rule) -> list[Alert]:
    """Fire on the day daily used_gb growth >= min_delta_gb for streak_days consecutive days."""
    min_delta = rule.params["min_delta_gb"]
    streak_days = rule.params["streak_days"]

    alerts: list[Alert] = []
    streak = 0
    streak_active = False
    prev_snap: Snapshot | None = None

    for snap in snapshots:
        if prev_snap is not None and (snap.date - prev_snap.date).days == 1:
            delta = snap.used_gb - prev_snap.used_gb
            if delta >= min_delta:
                streak += 1
                if streak >= streak_days and not streak_active:
                    alerts.append(
                        Alert(
                            date=snap.date,
                            rule_id=rule.id,
                            host=rule.host,
                            message=(
                                f"daily_growth_gb >= {_fmt_num(min_delta)}GB ({streak_days}d)"
                            ),
                        )
                    )
                    streak_active = True
            else:
                streak = 0
                streak_active = False
        else:
            streak = 0
            streak_active = False

        prev_snap = snap

    return alerts


def eval_days_to_full(snapshots: list[Snapshot], rule: Rule) -> list[Alert]:
    """Fire on the first day remaining_gb / avg_daily_growth <= max_days_left (when growth > 0)."""
    lookback_days = rule.params["lookback_days"]
    max_days_left = rule.params["max_days_left"]

    alerts: list[Alert] = []
    window: deque[float] = deque(maxlen=lookback_days)
    active = False
    prev_snap: Snapshot | None = None

    for snap in snapshots:
        if prev_snap is not None:
            elapsed_days = (snap.date - prev_snap.date).days
            daily_rate = (snap.used_gb - prev_snap.used_gb) / elapsed_days
            window.append(daily_rate)

            avg_growth = sum(window) / len(window)
            if avg_growth > 0:
                days_left = snap.remaining_gb / avg_growth
                if days_left <= max_days_left:
                    if not active:
                        alerts.append(
                            Alert(
                                date=snap.date,
                                rule_id=rule.id,
                                host=rule.host,
                                message=(
                                    f"days_to_full <= {_fmt_num(max_days_left)}d "
                                    f"({round(days_left)}d)"
                                ),
                            )
                        )
                        active = True
                else:
                    active = False
            else:
                active = False

        prev_snap = snap

    return alerts


def eval_inode_divergence(snapshots: list[Snapshot], rule: Rule) -> list[Alert]:
    """Fire on the first day (inode_pct - disk_util_pct) >= min_gap_pct after being below it."""
    min_gap = rule.params["min_gap_pct"]

    alerts: list[Alert] = []
    prev_snap: Snapshot | None = None

    for snap in snapshots:
        if prev_snap is not None and (snap.date - prev_snap.date).days == 1:
            prev_gap = prev_snap.inode_pct - prev_snap.disk_util_pct
            curr_gap = snap.inode_pct - snap.disk_util_pct
            if prev_gap < min_gap and curr_gap >= min_gap:
                alerts.append(
                    Alert(
                        date=snap.date,
                        rule_id=rule.id,
                        host=rule.host,
                        message=f"inode_divergence >= {_fmt_num(min_gap)}%",
                    )
                )

        prev_snap = snap

    return alerts


RULE_EVALUATORS: dict[str, Callable[[list[Snapshot], Rule], list[Alert]]] = {
    "utilization_pct": eval_utilization_pct,
    "daily_growth_gb": eval_daily_growth_gb,
    "days_to_full": eval_days_to_full,
    "inode_divergence": eval_inode_divergence,
}

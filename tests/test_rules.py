"""Unit tests for all four capacity rule evaluators and their edge cases."""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from monitor.models import Rule, Snapshot
from monitor.rules import (
    eval_daily_growth_gb,
    eval_days_to_full,
    eval_inode_divergence,
    eval_utilization_pct,
)


def make_snaps(
    host: str,
    rows: list[tuple[int, float, float, float]],
    start: date = date(2026, 9, 1),
) -> list[Snapshot]:
    """Build sorted Snapshot objects from (day_offset, used_gb, total_gb, inode_pct)."""
    return [
        Snapshot(
            date=start + timedelta(days=offset),
            host=host,
            used_gb=used,
            total_gb=total,
            inode_pct=inode,
        )
        for offset, used, total, inode in rows
    ]


class TestUtilizationPct(unittest.TestCase):
    """Tests for utilization_pct threshold and hysteresis behavior."""

    def test_threshold_boundary_and_hysteresis_rearming(self) -> None:
        rule = Rule(
            id="1",
            host="db-01",
            type="utilization_pct",
            params={"threshold_pct": 85, "hysteresis_pct": 3},
        )
        snaps = make_snaps(
            "db-01",
            [
                (0, 849, 1000, 50),  # 84.9% -> below
                (1, 850, 1000, 50),  # 85.0% -> fires (== threshold)
                (2, 860, 1000, 50),  # 86.0% -> suppressed
                (3, 820, 1000, 50),  # 82.0% == (85 - 3) -> still suppressed!
                (4, 855, 1000, 50),  # 85.5% -> still suppressed (never dropped < 82)
                (5, 819, 1000, 50),  # 81.9% < 82.0% -> re-arms
                (6, 850, 1000, 50),  # 85.0% -> fires again
            ],
        )
        alerts = eval_utilization_pct(snaps, rule)
        self.assertEqual(
            [(a.date, a.message) for a in alerts],
            [
                (date(2026, 9, 2), "utilization_pct >= 85%"),
                (date(2026, 9, 7), "utilization_pct >= 85%"),
            ],
        )


class TestDailyGrowthGb(unittest.TestCase):
    """Tests for daily_growth_gb streaks, suppression, and date-gap resets."""

    def test_exact_streak_no_refire_and_reset_on_drop_or_gap(self) -> None:
        rule = Rule(
            id="2",
            host="app-02",
            type="daily_growth_gb",
            params={"min_delta_gb": 40, "streak_days": 2},
        )
        snaps = make_snaps(
            "app-02",
            [
                (0, 100, 1000, 20),  # day 0
                (1, 140, 1000, 20),  # +40 (streak 1)
                (2, 185, 1000, 20),  # +45 (streak 2 -> fires!)
                (3, 230, 1000, 20),  # +45 (streak 3 -> already active, no re-fire)
                (4, 240, 1000, 20),  # +10 (streak broken)
                (5, 290, 1000, 20),  # +50 (streak 1)
                # day 6 is missing! (calendar gap)
                (7, 340, 1000, 20),  # +50 across 2-day gap -> resets streak
                (8, 380, 1000, 20),  # +40 (streak 1)
                (9, 420, 1000, 20),  # +40 (streak 2 -> fires again!)
            ],
        )
        alerts = eval_daily_growth_gb(snaps, rule)
        self.assertEqual(
            [(a.date, a.message) for a in alerts],
            [
                (date(2026, 9, 3), "daily_growth_gb >= 40GB (2d)"),
                (date(2026, 9, 10), "daily_growth_gb >= 40GB (2d)"),
            ],
        )


class TestDaysToFull(unittest.TestCase):
    """Tests for days_to_full lookback window, zero/negative growth, and re-arming."""

    def test_negative_growth_ignored_partial_window_and_rearm(self) -> None:
        rule = Rule(
            id="3",
            host="db-01",
            type="days_to_full",
            params={"lookback_days": 3, "max_days_left": 5},
        )
        snaps = make_snaps(
            "db-01",
            [
                (0, 900, 1000, 50),  # remaining = 100
                (1, 880, 1000, 50),  # -20/d -> avg <= 0, ignored
                (2, 920, 1000, 50),  # +40/d; window=[-20, +40], avg=10, rem=80 -> 8d > 5
                (3, 960, 1000, 50),  # +40/d; window=[-20, +40, +40], avg=20, rem=40 -> 2d <= 5 (fires!)
                (4, 980, 1000, 50),  # +20/d; window=[40, 40, 20], avg=33.3, rem=20 -> 1d <= 5 (suppressed)
                (5, 500, 1000, 50),  # -480/d; space freed, avg <= 0 -> resets active
                (6, 700, 1000, 50),  # +200/d; window=[20, -480, 200], avg <= 0 -> still reset
                (7, 940, 1000, 50),  # +240/d; window=[-480, 200, 240], avg <= 0 -> still reset
                (8, 960, 1000, 50),  # +20/d; window=[200, 240, 20], avg=153.3, rem=40 -> round(0.26)=0d (fires!)
            ],
        )
        alerts = eval_days_to_full(snaps, rule)
        self.assertEqual(
            [(a.date, a.message) for a in alerts],
            [
                (date(2026, 9, 4), "days_to_full <= 5d (2d)"),
                (date(2026, 9, 9), "days_to_full <= 5d (0d)"),
            ],
        )


class TestInodeDivergence(unittest.TestCase):
    """Tests for inode_divergence crossing, first-day silence, and gap handling."""

    def test_no_fire_on_first_day_or_after_gap_and_rearms(self) -> None:
        rule = Rule(
            id="4",
            host="app-02",
            type="inode_divergence",
            params={"min_gap_pct": 25},
        )
        snaps = make_snaps(
            "app-02",
            [
                (0, 500, 1000, 80),  # gap = 30 >= 25 on day 0 -> no prior day, no fire
                (1, 500, 1000, 70),  # gap = 20 < 25 -> drops below
                (2, 500, 1000, 75),  # gap = 25 >= 25 -> fires!
                (3, 500, 1000, 85),  # gap = 35 >= 25 -> prev was >= 25, no fire
                # day 4 missing!
                (5, 500, 1000, 80),  # gap = 30 >= 25 after gap -> no fire
                (6, 500, 1000, 74),  # gap = 24 < 25 -> drops below
                (7, 500, 1000, 76),  # gap = 26 >= 25 -> fires again!
            ],
        )
        alerts = eval_inode_divergence(snaps, rule)
        self.assertEqual(
            [(a.date, a.message) for a in alerts],
            [
                (date(2026, 9, 3), "inode_divergence >= 25%"),
                (date(2026, 9, 8), "inode_divergence >= 25%"),
            ],
        )


if __name__ == "__main__":
    unittest.main()

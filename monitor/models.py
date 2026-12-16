"""Core data models for the Server Disk Capacity Monitor."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class Snapshot:
    """A single daily disk and inode usage snapshot for one host."""

    date: date
    host: str
    used_gb: float
    total_gb: float
    inode_pct: float

    @property
    def disk_util_pct(self) -> float:
        """Return disk utilization percentage."""
        return (self.used_gb / self.total_gb) * 100.0

    @property
    def remaining_gb(self) -> float:
        """Return remaining disk capacity in GB."""
        return self.total_gb - self.used_gb


@dataclass(frozen=True)
class Rule:
    """A capacity exhaustion alert rule for a specific host."""

    id: str
    host: str
    type: str
    params: dict[str, Any]


@dataclass(frozen=True)
class Alert:
    """An alert emitted when a rule fires on a given date."""

    date: date
    rule_id: str
    host: str
    message: str

    def format_line(self) -> str:
        """Format the alert as a single output line."""
        return f"{self.date.isoformat()} {self.rule_id} {self.host} {self.message}"

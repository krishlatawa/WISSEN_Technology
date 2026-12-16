# Server Disk Capacity Monitor

A zero-dependency Python 3 CLI tool that evaluates daily server disk and inode snapshots against capacity exhaustion rules.

## How to Run

Requires Python 3.10+ (standard library only; nothing to install).

```bash
python alerts.py disk_usage.csv rules.json
```

Run the test suite:

```bash
python -m unittest discover -s tests -v
```

## How the Assistant Was Used (Prompts in Brief)

1. **Architecture & Edge-Case Interview (`/plan` `/grill-me`)**: Asked the assistant to read the brief, interview me one question at a time on architecture decisions, and produce a plan before writing any code.
2. **Design Review**: Asked for plain-English explanations of the architecture, CLI entrypoint, and rule boundary/re-arming test cases before approving implementation.
3. **Implementation & Verification**: Approved the plan to build `alerts.py`, the `monitor/` package (`models.py`, `loader.py`, `rules.py`, `engine.py`), and `tests/` (`unittest`).

## What the Assistant Got Wrong

- **Initial CLI test fixture (`tests/test_cli.py`)**: On the first test run, `test_end_to_end_matches_brief_output_and_natural_rule_sort` failed. The assistant's sample CSV gave `db-prod-01` `+50 GB/day` growth on `2026-09-02` (`210 GB` remaining), which caused `days_to_full` (with partial lookback enabled) to fire on `2026-09-02` (`4d`) instead of `2026-09-06`.

## What Was Changed and Why

- **Fixed the `test_cli.py` growth curve**: Adjusted `db-prod-01`'s early daily usage so the 4-day average growth only crosses `<= 5d` on `2026-09-06` (`(4d)`), matching the intended timeline and sharing `2026-09-06` with rule `"10"` to verify natural rule ID sorting (`3` before `10`).
- **Explicit dirty-data & gap semantics**: Chose to skip malformed CSV rows (`total_gb <= 0`, negative values, `NaN`, bad dates) and deduplicate `(date, host)` with `stderr` warnings rather than crashing, and enforced calendar-consecutive day checks (`delta == 1 day`) for `daily_growth_gb` streaks and `inode_divergence` transitions.

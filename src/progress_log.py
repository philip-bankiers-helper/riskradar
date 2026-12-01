"""Runner-gap detection over PROGRESS.md (nightly loop reliability).

The nightly loop's permanent record is PROGRESS.md: one ``## YYYY-MM-DD —``
header per run, appended chronologically at end-of-file. A missed nightly run
(host down at the 02:30 fire time, Hermes gateway restarted past the cron
grace window) leaves a weekday hole that nothing in the repo could see — the
2026-11-30 miss was found only by eyeballing ``git log``, eleven days after
the same platform behavior fast-forwarded the 2026-11-13 run. This module
makes the loop's own attendance record mechanically checkable, the same way
``alert_episodes()`` made alert evidence mechanical on 2026-11-25.

Semantics (design record: references/2026-12-01-runner-gap-detection.md):

- Entry dates come ONLY from ``## YYYY-MM-DD`` header lines. Dates inside
  body bullets are evidence, not attendance.
- The nightly cron is weekdays-only BY DESIGN (closed 2026-11-16): Saturday
  and Sunday are never gaps. The Monday run is the weekend's verifier.
- ``end`` is exclusive of today: the check runs at ~02:30, BEFORE tonight's
  entry is appended, so today must never read as a gap.
- Headers must be strictly increasing. A header out of order (or duplicated)
  is the 2026-11-19 defect class: the 11-20 run's mid-file insert (c47ad06)
  ate the 11-19 header and left its content orphaned behind the 11-20 block;
  repaired 2026-12-01 (db37b35).

The blocking-suite pin lives in ``tests/test_runner_gaps.py``: every weekday
gap in the REAL file must be a documented miss. A new failure there means a
nightly run was missed or misordered — verify in git/agent.log, document the
miss in PROGRESS.md, then add the date to the documented set. Never weaken
the test instead.
"""

from __future__ import annotations

import datetime as _dt
import re

__all__ = ["parse_progress_dates", "runner_gap_report", "iter_weekdays"]

# Header line shape: "## YYYY-MM-DD — <title>". Only a line-initial "## " +
# ISO date counts; body dates ("- Streak check ... 2026-11-18 ...") never do.
_HEADER_RE = re.compile(r"^## (\d{4}-\d{2}-\d{2})\b", re.MULTILINE)


def parse_progress_dates(text: str) -> list[_dt.date]:
    """Return entry dates from ``## YYYY-MM-DD`` headers, in file order."""
    return [
        _dt.date.fromisoformat(m)
        for m in _HEADER_RE.findall(text)
    ]


def iter_weekdays(start: _dt.date, end: _dt.date):
    """Yield Mon–Fri dates from ``start`` through ``end`` inclusive."""
    d = start
    while d <= end:
        if d.weekday() < 5:  # 5=Sat, 6=Sun: weekend non-runs are by design
            yield d
        d += _dt.timedelta(days=1)


def runner_gap_report(text: str, today: _dt.date | None = None) -> dict:
    """Attendance verdict for a PROGRESS.md body.

    ``gaps`` lists weekdays with no entry, from the first entry through
    yesterday (``today`` defaults to the machine clock; tests inject it).
    ``disordered`` lists adjacent header pairs that are not strictly
    increasing — duplicates and backward steps both count.
    """
    dates = parse_progress_dates(text)
    if today is None:
        today = _dt.date.today()
    end = today - _dt.timedelta(days=1)  # tonight's entry is not yet written

    if not dates:
        return {
            "entries": 0,
            "first_entry": None,
            "last_entry": None,
            "checked_through": end.isoformat(),
            "gaps": [],
            "gap_count": 0,
            "disordered": [],
            "reason": "no dated headers found — PROGRESS.md unreadable",
        }

    start = dates[0]
    have = {d for d in dates}
    gaps = [d for d in iter_weekdays(start, end) if d not in have]
    disordered = [
        [a.isoformat(), b.isoformat()]
        for a, b in zip(dates, dates[1:])
        if b <= a
    ]
    return {
        "entries": len(dates),
        "first_entry": start.isoformat(),
        "last_entry": dates[-1].isoformat(),
        "checked_through": end.isoformat(),
        "gaps": [d.isoformat() for d in gaps],
        "gap_count": len(gaps),
        "disordered": disordered,
    }

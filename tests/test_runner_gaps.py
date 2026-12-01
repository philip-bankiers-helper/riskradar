"""Guard: the nightly loop's attendance record (PROGRESS.md) is mechanically checkable.

A missed nightly run leaves a weekday hole that nothing in the repo could see.
The 2026-11-30 miss (host down at 02:30; the Hermes gateway restarted 10:50 CT
and fast-forwarded the cron job past its grace window to 12-01) was found only
by eyeballing ``git log``. The 2026-11-19 header was EATEN by the 11-20 run's
mid-file insert (c47ad06) — its block shipped headerless and mispositioned
until repaired 2026-12-01 (db37b35).

These tests pin two things:

1. Unit semantics of ``src/progress_log.py`` on synthetic content: only ``##``
   headers count as attendance; weekends are never gaps (weekdays-only cron,
   by design since 2026-11-16); today is never a gap (the check runs before
   tonight's entry exists); out-of-order or duplicate headers are flagged.
2. The REAL PROGRESS.md: every weekday gap must be a DOCUMENTED miss. If this
   fails, a nightly run was missed or misordered — verify in git log and
   ~/.hermes/logs/agent.log (cron.jobs lines), document the miss in
   PROGRESS.md, then add the date to ``DOCUMENTED_GAPS``. Never weaken the
   test instead; never delete entries to make it pass.
"""

from datetime import date
from pathlib import Path

from src.progress_log import parse_progress_dates, runner_gap_report, iter_weekdays

REPO_ROOT = Path(__file__).resolve().parents[1]

# Missed nightly runs, verified in git log + agent.log and documented in
# PROGRESS.md. 2026-11-13: host reboot + gateway fast-forward (references/
# 2026-11-13-reboot-slot-miss.md). 2026-11-30: host down at 02:30, gateway
# restarted 10:50 CT, job fast-forwarded to 2026-12-01 (references/
# 2026-12-01-runner-gap-detection.md).
DOCUMENTED_GAPS = {"2026-11-13", "2026-11-30"}


def _synthetic(entries: str, extra: str = "") -> str:
    return entries + extra


def test_parse_reads_only_header_lines() -> None:
    text = (
        "# RiskRadar — progress log\n\n"
        "## 2026-11-17 — night one\n\n- body\n\n"
        "## 2026-11-18 — night two\n\n- body\n"
    )
    assert parse_progress_dates(text) == [date(2026, 11, 17), date(2026, 11, 18)]


def test_parse_ignores_body_dates() -> None:
    # The 11-19 defect class: a block's body carries dates ("Streak check ...
    # 2026-11-18 ...") but its header is missing — body dates must NOT count
    # as attendance or the hole becomes invisible.
    text = (
        "## 2026-11-18 — night\n\n"
        "- Streak check: 16:30 ET summary for 2026-11-17 delivered\n"
        "- Gates due 2026-11-20\n"
    )
    assert parse_progress_dates(text) == [date(2026, 11, 18)]


def test_missing_weekday_is_a_gap() -> None:
    # Mon 11-16, Tue 11-17 present; Wed 11-18 missing; Thu 11-19, Fri 11-20 present.
    text = (
        "## 2026-11-16 — mon\n\n## 2026-11-17 — tue\n\n"
        "## 2026-11-19 — thu\n\n## 2026-11-20 — fri\n"
    )
    report = runner_gap_report(text, today=date(2026, 11, 21))
    assert report["gaps"] == ["2026-11-18"]
    assert report["gap_count"] == 1
    assert report["checked_through"] == "2026-11-20"


def test_weekend_never_a_gap() -> None:
    # Saturday 11-21 and Sunday 11-22 have no entries BY DESIGN (weekdays-only
    # cron since 2026-11-16; the Monday run is the weekend's verifier).
    text = "## 2026-11-20 — fri\n\n## 2026-11-23 — mon\n"
    report = runner_gap_report(text, today=date(2026, 11, 24))
    assert report["gaps"] == []


def test_today_is_never_a_gap() -> None:
    # The check runs ~02:30, BEFORE tonight's entry is appended.
    text = "## 2026-11-24 — tue\n"
    report = runner_gap_report(text, today=date(2026, 11, 25))
    assert report["gaps"] == []
    assert report["checked_through"] == "2026-11-24"


def test_no_gaps_when_complete() -> None:
    text = "\n".join(f"## 2026-11-{d:02d} — day" for d in range(16, 21))
    report = runner_gap_report(text, today=date(2026, 11, 21))
    assert report["gaps"] == [] and report["gap_count"] == 0
    assert report["disordered"] == []


def test_gaps_start_at_first_entry() -> None:
    # Nothing before the loop's first entry is a gap (the loop didn't exist).
    text = "## 2026-11-18 — wed\n\n## 2026-11-19 — thu\n"
    report = runner_gap_report(text, today=date(2026, 11, 20))
    assert report["gaps"] == []
    assert report["first_entry"] == "2026-11-18"


def test_disordered_headers_flagged() -> None:
    # The c47ad06 class: the 11-20 block landed BEFORE the 11-19 block.
    text = "## 2026-11-18 — wed\n\n## 2026-11-20 — fri\n\n## 2026-11-19 — thu\n"
    report = runner_gap_report(text, today=date(2026, 11, 21))
    assert report["disordered"] == [["2026-11-20", "2026-11-19"]]


def test_duplicate_headers_flagged() -> None:
    text = "## 2026-11-18 — wed\n\n## 2026-11-18 — wed again\n\n## 2026-11-19 — thu\n"
    report = runner_gap_report(text, today=date(2026, 11, 20))
    assert report["disordered"] == [["2026-11-18", "2026-11-18"]]


def test_empty_progress_reported_not_crashed() -> None:
    report = runner_gap_report("no headers here\n", today=date(2026, 11, 25))
    assert report["entries"] == 0 and report["gaps"] == []
    assert report["reason"].startswith("no dated headers")


def test_iter_weekdays_skips_weekend() -> None:
    days = list(iter_weekdays(date(2026, 11, 20), date(2026, 11, 24)))
    assert days == [date(2026, 11, 20), date(2026, 11, 23), date(2026, 11, 24)]


def test_real_progress_gaps_all_documented() -> None:
    text = (REPO_ROOT / "PROGRESS.md").read_text(encoding="utf-8")
    report = runner_gap_report(text, today=date.today())
    undocumented = set(report["gaps"]) - DOCUMENTED_GAPS
    assert not undocumented, (
        f"Nightly runs missed and not yet documented: {sorted(undocumented)}. "
        "Verify in git log + ~/.hermes/logs/agent.log (cron.jobs lines), write "
        "the miss into PROGRESS.md, then add the date to DOCUMENTED_GAPS."
    )
    assert not report["disordered"], (
        f"PROGRESS.md headers out of order: {report['disordered']} — repair the "
        "block position (see db37b35 for the 11-19 precedent), never delete it."
    )
    assert report["entries"] >= 59  # 59 after the 11-19 header repair


def test_real_progress_parses_monotonically() -> None:
    dates = parse_progress_dates(
        (REPO_ROOT / "PROGRESS.md").read_text(encoding="utf-8")
    )
    assert dates == sorted(dates) and len(set(dates)) == len(dates)
    assert dates[0].isoformat() == "2026-09-07"  # the loop's first entry anchors

# 2026-12-01 — Mechanical runner-gap detection over PROGRESS.md

## The incident that exposed the detection hole

The Monday 2026-11-30 nightly run did not happen. Evidence chain:

- `~/.hermes/logs/agent.log`, 2026-11-30 10:50:04: `cron.jobs: Job 'RiskRadar
  Nightly Increment' missed its scheduled time (2026-11-30T02:30:00-06:00,
  grace=7200s). Fast-forwarding to next run: 2026-12-01T02:30:00-06:00` — the
  gateway (and host) was DOWN across the 02:30 CT fire time and came back at
  10:50; the job was forwarded to its next weekday occurrence. Identical
  platform behavior to 2026-11-13 (`references/2026-11-13-reboot-slot-miss.md`).
- No commit, no PROGRESS entry for 11-30. The Tuesday 02:30 run (this one) is
  the fast-forwarded Monday fire.

Nothing in the repo could catch this class. The 11-13 miss was caught by a
human-adjacent accident; the 11-30 miss was caught tonight only because the
state-read step eyeballed `git log -3` and the last commit was Friday. Same
lesson as 2026-11-25 (false heat readings): **a verification that cannot fail
is not a verification, and a record nobody checks mechanically is not
evidence.** PROGRESS.md is the loop's attendance record; it now gets the same
mechanical treatment as the delivery log and the alert episodes.

## The second defect found on the way in: the eaten 11-19 header

While building the weekday-gap math, 2026-11-19 surfaced as a THIRD gap —
false. Git forensics:

- `96a82e6` (the 11-19 run) appended a correct block at end-of-file WITH its
  header: `+## 2026-11-19 — W2 night 41 (Thursday): day-63 verified single
  (streak 5); boot-catchup second full day clean; wait holds`.
- `c47ad06` (the 11-20 run) inserted its block MID-FILE (hunk `@@ -489,7
  +489,16 @@`, between the 11-18 block and the 11-19 block) and the edit ate
  the 11-19 header line. The 11-19 content shipped orphaned AFTER the 11-20
  block, headerless — invisible to header-based tooling for eleven days.

That is the same night STATE.answers.md went heading-less (ELEVENTH HIT),
so the 11-20 run's PROGRESS write was already suspect; this pins the exact
damage. Repair (commit db37b35, 2026-12-01): the header restored verbatim
from 96a82e6 and the 8-line block moved back between 11-18 and 11-20 —
content byte-identical, position chronological, assertions that headers are
strictly increasing and the block appears exactly once.

## The shipped tool

- `src/progress_log.py` — `parse_progress_dates()` (only `## YYYY-MM-DD`
  header lines count; body dates are evidence, not attendance),
  `iter_weekdays()` (Mon–Fri only: weekend non-runs are BY DESIGN, closed
  2026-11-16), and `runner_gap_report(text, today=None)`:
  - `gaps`: weekdays from the first entry through **yesterday** with no
    entry. Yesterday-bounded because the check runs ~02:30, BEFORE tonight's
    entry is appended — today must never read as a gap.
  - `disordered`: adjacent header pairs not strictly increasing — duplicates
    and backward steps both count (the c47ad06 class and its hypothetical
    double-append sibling).
- `scripts/runner_gaps.py` — JSON verdict, optional path argument, exit 0
  always. Nightly rule from tonight: run it alongside
  `scripts/delivery_streak.py` and `scripts/alert_episodes.py` and quote the
  verdict in the PROGRESS entry.
- `tests/test_runner_gaps.py` (13 tests): unit semantics on synthetic
  content plus the REAL-file pin — every weekday gap must be in
  `DOCUMENTED_GAPS = {"2026-11-13", "2026-11-30"}` and headers strictly
  increasing. **If the pin ever fails: a nightly run was missed or
  misordered. Verify in git log + agent.log `cron.jobs` lines, write the
  miss into PROGRESS.md, then add the date to DOCUMENTED_GAPS — never weaken
  the test, never delete entries to make it pass.** This is the same
  honest-update move as the 11-23 pinned-expectation change, and the same
  forcing-function design as the STATE format guard (4a7e5eb): a future
  gateway fast-forward gap reds the next run's FIRST pytest, which is the
  point — the miss becomes blocking-visible instead of eyeball-dependent.

## Live verdict, first production run (2026-12-01 02:30 CT)

`entries=59 first=2026-09-07 last=2026-11-27 checked_through=2026-11-30
gaps=[2026-11-13, 2026-11-30] disordered=[]` — both gaps real, both
documented (11-13: reboot + fast-forward; 11-30: this incident). After
tonight's entry lands, the next run's verdict should read `last=2026-12-01`
with the same two gaps.

## The Monday 2026-11-30 production timeline (verified, for the record)

- ~02:30 CT: nightly fire time — host/gateway down (no agent.log run line
  before 10:50). Boot #1 inferred at ~10:48–10:50 (gateway ticker start
  10:50:04 + riskradar re-arm line 10:50:39; kern.boottime was overwritten
  by boot #2 so 10:50 is inferred, not measured).
- 10:50:04: gateway fast-forwards the nightly job to 12-01 02:30.
- 15:30:02 CT: the 16:30 ET slot fired ON TIME (service up since ~10:50) —
  daily summary msg 7381 + weekly scorecard #10 msg 7382, both corroborated.
- 16:18:08 CT: host boot #2 (kern.boottime).
- 16:26:37 CT: launchd restored the service (pid 1589, +8m29s — normal for
  this box).
- 16:27:06 CT: **boot-time catch-up (2400f2a) fired its predicate for the
  first time in production — and `has_scheduled_summary` (a799d1f)
  suppressed the duplicate** (`Boot-time catch-up: ... firing once` followed
  by `Daily summary for 2026-11-30 already delivered — duplicate slot fire
  suppressed`). Invariants #9 and #8 proving their designed interaction on
  real data: catch-up-after-delivered cannot double-send.
- Tue 00:04:41 CT (01:04:41 ET): daily data refresh → heat 0.5514 warm vs
  the in-memory alert level reset by the restarts → `alert_level_change`
  broadcast msg 7383 — a same-level re-broadcast of the still-open warm
  episode #4 (open since 11-21, msg 7355). First production instance of the
  reboot re-broadcast signature: benign (one broadcast per reboot, the level
  is genuinely warm, alert_episodes verdict `consistent`, the record stays
  inside episode #4), but it inflates the alert_ census by one per reboot.
  Documented, not "fixed": changing broadcast semantics (e.g. seeding the
  in-memory level from the delivery log at boot) is outside any ROADMAP
  increment and forbidden without an explicit ask. If reboot re-broadcasts
  ever become noisy, that is the design to propose.

## No service restart needed

The change is a fresh-process library + CLI + tests. The long-running
service (pid 1589, launchd-restored 11-30 16:26:37 CT, /health 200, version
0.2.0, /positions live and matching the repo book) never imports
`src/progress_log`. Same carve-out as 92a8054 and 7a18e54.

## Test inventory (13)

parse-only-headers, parse-ignores-body-dates (the 11-19 lesson),
missing-weekday-gap, weekend-never-gap, today-never-gap, no-gaps-complete,
gaps-start-at-first-entry, disordered-headers (the c47ad06 class),
duplicate-headers, empty-progress, iter-weekdays, real-file-gaps-documented
(the pin), real-file-monotonic. Suite 469 → 482 passed, 1 deselected.

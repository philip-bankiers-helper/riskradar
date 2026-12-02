#!/usr/bin/env python
"""Backstop capture for Philip's YES/NO tap (W2).

Primary path: the RiskRadar-topic Hermes session sees Philip's one-word
reply and records it via ``scripts/record_feedback.py``. That path has a
single point of failure — if the session misses the relay rule, the tap
is lost and W2 stalls on evidence that exists but was never written.

This script is the nightly backstop. It scans the LOCAL Hermes gateway
transcript store (JSON files under ``~/.hermes/sessions``) for telegram
sessions carrying a bare ``[philip Bankier] yes|no`` (or bare thumbs
up/down) user message, and
attributes the session to the RiskRadar topic (thread 4799) by joining
against the gateway log, which records the full session key
``agent:main:telegram:group:-1003820528092:4799`` whenever the topic is
active.

It NEVER talks to Telegram (the bot token is shared with the gateway —
no getUpdates, no API reads). It reads local files only. Without
``--apply`` it is a pure detector: it prints a JSON report and exits 0.

Detection rules (deliberately strict):
- platform must be "telegram"
- session_start must be on/after --since (default FIRST_W2_EVIDENCE)
- the user message must be BARE: ``[philip Bankier] yes`` (case/punct
  tolerant) or a bare polarity emoji ``[philip Bankier] 👍`` — thumbs
  up/down, check ✅/✔, cross ❌/✖, the set living in
  src.feedback.EMOJI_VOTES (variation selector / skin tone / trailing
  punctuation tolerated). Natural
  one-token synonyms (y, yep, yup, yeah / n, nah, nope) are taps too —
  the token set lives in src.feedback.WORD_VOTES. Anything with extra
  words is a near-miss, reported but never recorded.
- a Telegram QUOTED REPLY (the natural way to answer the summary) renders
  as ``[philip Bankier] [Replying to: "..."]\\n\\n<actual reply>`` — the
  quote envelope is stripped before matching, so a reply-to-summary tap
  is matched on the reply text alone with the same bare strictness.
- a candidate is only "topic_verified" when the gateway log shows
  thread-4799 activity within +/- 1 day of the transcript's mtime.
- a bare yes/no from any OTHER sender is a "sender_mismatch": reported
  (never recorded, never a candidate) so a Telegram display-name change
  cannot make a real tap silently invisible — rerun with --sender.
- with --apply, only the NEWEST topic_verified candidate is recorded,
  and only if the feedback log has no record on/after its date. The
  record carries the TAP's moment (et_date + tapped_at from the
  transcript's mtime — the most precise moment the offline store has),
  never the apply-run moment: this runner is weekday-only, so a weekend
  tap applied Monday must not be stamped Monday.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from src.delivery_log import ET, FIRST_W2_EVIDENCE  # noqa: E402
from src.feedback import (  # noqa: E402
    EMOJI_VOTES,
    WORD_VOTES,
    append_feedback,
    normalize_vote,
    read_feedback,
)

logger = logging.getLogger(__name__)

# Tap tokens come from ONE source of truth (src.feedback.WORD_VOTES) so
# the backstop and the recorder can never disagree on what a tap is.
# Longest-first: in an alternation a prefix token ("no") listed before
# a longer one ("nope") could steal the match inside leading/near-miss
# regexes even though Python backtracking recovers on the anchored ones.
VOTE_ALT = "|".join(sorted(WORD_VOTES, key=len, reverse=True))
# Same single-source rule for the emoji set (found 2026-12-02: the
# emoji alternations were hand-copied 👍/👎 here, so a form added to
# src.feedback.EMOJI_VOTES would stay invisible to this scanner —
# exactly what happened to a bare ✅/❌). Derived, never hand-written.
EMOJI_ALT = "|".join(
    re.escape(emoji) for emoji in sorted(EMOJI_VOTES, key=len, reverse=True)
)

DEFAULT_SESSIONS_DIR = Path.home() / ".hermes" / "sessions"
DEFAULT_GATEWAY_LOG = Path.home() / ".hermes" / "logs" / "agent.log"
DEFAULT_FEEDBACK_LOG = REPO_ROOT / "data" / "feedback_log.jsonl"

DEFAULT_SENDER = "philip Bankier"
TOPIC_LOG_KEY = "group:-1003820528092:4799"
TOPIC_LOG_SLACK = timedelta(days=1)

BARE_VOTE_RE = re.compile(rf"^\[(?P<sender>[^\]]+)\]\s*(?P<vote>{VOTE_ALT})[\s.!]*$", re.IGNORECASE)
LEADING_VOTE_RE = re.compile(rf"^\[[^]]+\]\s*(?:{VOTE_ALT})\b", re.IGNORECASE)
# Bare polarity emoji (thumbs 👍/👎, check ✅/✔, cross ❌/✖ — the set
# lives in src.feedback.EMOJI_VOTES; optional variation selector / skin
# tone / trailing punct) counts as a first-class tap; wordy emoji
# replies are near-misses.
BARE_EMOJI_RE = re.compile(
    rf"^\[(?P<sender>[^\]]+)\]\s*(?P<vote>{EMOJI_ALT})"
    r"[\ufe0f\U0001f3fb-\U0001f3ff\s.!]*$"
)
LEADING_EMOJI_RE = re.compile(
    rf"^\[[^]]+\]\s*(?:{EMOJI_ALT})(?:\ufe0f|[\U0001f3fb-\U0001f3ff])?"
)
# Telegram quoted replies render as:
#   [philip Bankier] [Replying to: "...quoted message..."]\n\n<actual reply>
# Without stripping the envelope, a bare reply-to-summary tap would not
# even register as a near-miss. Greedy quote match binds the envelope's
# closing ']' to the LAST ']' that still leaves reply text, so quotes
# containing ']' or newlines cannot swallow the reply.
QUOTE_ENVELOPE_RE = re.compile(
    r"^\[(?P<sender>[^\]]+)\]\s*\[Replying to:(?P<quote>.*)\](?P<rest>.+)$",
    re.DOTALL,
)
BARE_BODY_VOTE_RE = re.compile(rf"^(?P<vote>{VOTE_ALT})[\s.!]*$", re.IGNORECASE)
BARE_BODY_EMOJI_RE = re.compile(
    rf"^(?P<vote>{EMOJI_ALT})[\ufe0f\U0001f3fb-\U0001f3ff\s.!]*$"
)
LEADING_BODY_VOTE_RE = re.compile(rf"^(?:{VOTE_ALT})\b", re.IGNORECASE)
LEADING_BODY_EMOJI_RE = re.compile(
    rf"^(?:{EMOJI_ALT})(?:\ufe0f|[\U0001f3fb-\U0001f3ff])?"
)
LOG_TS_RE = re.compile(r"^(?P<ts>\d{4}-\d{2}-\d{2}) \d{2}:\d{2}:\d{2}")


def _parse_session_dt(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _record_day(record: dict | None) -> date | None:
    """The ET tap day a stored feedback record claims.

    Prefers the record's ``et_date`` (canonical, ET) and falls back to
    the UTC date prefix of ``tapped_at`` — the pre-2026-11-24 shape —
    so the latest-tap-wins guard never crashes on a hand-written log.
    """
    if record is None:
        return None
    et_date = record.get("et_date")
    if isinstance(et_date, str):
        try:
            return date.fromisoformat(et_date)
        except ValueError:
            pass
    tapped_at = record.get("tapped_at")
    if isinstance(tapped_at, str) and len(tapped_at) >= 10:
        try:
            return date.fromisoformat(tapped_at[:10])
        except ValueError:
            pass
    return None


def scan_sessions(
    sessions_dir: str | Path,
    *,
    since: date,
    sender: str = DEFAULT_SENDER,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Return (candidates, near_misses, sender_mismatches).

    A candidate is a bare yes/no from ``sender``; a near-miss is any
    user message from ``sender`` that starts with yes/no but carries
    extra words; a sender-mismatch is a bare yes/no from ANY other
    sender — report-only, so a display-name change can never make a
    real tap silently invisible.
    """
    sessions_dir = Path(sessions_dir)
    candidates: list[dict] = []
    near_misses: list[dict] = []
    sender_mismatches: list[dict] = []
    if not sessions_dir.is_dir():
        return candidates, near_misses, sender_mismatches

    for path in sorted(sessions_dir.glob("session_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Skipping unreadable session file %s: %s", path, exc)
            continue
        if data.get("platform") != "telegram":
            continue
        started = _parse_session_dt(data.get("session_start"))
        if started is None or started.date() < since:
            continue
        for index, message in enumerate(data.get("messages", [])):
            if not isinstance(message, dict) or message.get("role") != "user":
                continue
            content = message.get("content")
            if not isinstance(content, str):
                continue
            text = content.strip()
            envelope = QUOTE_ENVELOPE_RE.match(text)
            if envelope is not None:
                # Quoted reply: match on the reply text alone.
                sender_ok = (
                    envelope.group("sender").strip().lower() == sender.lower()
                )
                body = envelope.group("rest").strip()
                bare = BARE_BODY_VOTE_RE.match(body) or BARE_BODY_EMOJI_RE.match(body)
                vote = bare.group("vote") if bare is not None else None
                leading = bool(
                    LEADING_BODY_VOTE_RE.match(body) or LEADING_BODY_EMOJI_RE.match(body)
                )
            else:
                bare = BARE_VOTE_RE.match(text) or BARE_EMOJI_RE.match(text)
                sender_ok = (
                    bare is not None and bare.group("sender").strip().lower() == sender.lower()
                ) or text.lower().startswith(f"[{sender.lower()}]")
                vote = bare.group("vote") if bare is not None else None
                leading = bool(LEADING_VOTE_RE.match(text) or LEADING_EMOJI_RE.match(text))
            observed_sender = (
                envelope.group("sender").strip() if envelope is not None
                else (bare.group("sender").strip() if bare is not None else "")
            )
            if bare is not None and sender_ok:
                candidates.append(
                    {
                        "session_id": str(data.get("session_id", path.stem)),
                        "file": path.name,
                        "mtime": datetime.fromtimestamp(path.stat().st_mtime),
                        "vote": normalize_vote(vote),
                        "message_index": index,
                        "text": text,
                    }
                )
            elif bare is not None and not sender_ok:
                # Bare tap shape from a different sender: never recorded,
                # but reported so a display-name change cannot hide it.
                sender_mismatches.append(
                    {
                        "session_id": str(data.get("session_id", path.stem)),
                        "file": path.name,
                        "sender": observed_sender,
                        "vote": normalize_vote(vote),
                        "message_index": index,
                        "text": text[:120],
                    }
                )
            elif sender_ok and leading:
                near_misses.append(
                    {
                        "session_id": str(data.get("session_id", path.stem)),
                        "file": path.name,
                        "text": text[:120],
                    }
                )
    candidates.sort(key=lambda c: (c["mtime"], c["session_id"], c["message_index"]))
    return candidates, near_misses, sender_mismatches


def topic_active_dates(gateway_log: str | Path) -> set[date]:
    """Dates (local) on which the gateway log shows thread-4799 activity."""
    gateway_log = Path(gateway_log)
    dates: set[date] = set()
    if not gateway_log.is_file():
        return dates
    try:
        lines = gateway_log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        logger.warning("Cannot read gateway log %s: %s", gateway_log, exc)
        return dates
    for line in lines:
        if TOPIC_LOG_KEY not in line:
            continue
        match = LOG_TS_RE.match(line)
        if match:
            try:
                dates.add(date.fromisoformat(match.group("ts")))
            except ValueError:
                continue
    return dates


def _topic_verified(candidate: dict, active_dates: set[date]) -> bool:
    """True when the gateway log shows 4799 activity near the transcript."""
    day = candidate["mtime"].date()
    return any(
        (day - TOPIC_LOG_SLACK) <= active_day <= (day + TOPIC_LOG_SLACK)
        for active_day in active_dates
    )


def run_check(
    *,
    sessions_dir: str | Path = DEFAULT_SESSIONS_DIR,
    gateway_log: str | Path = DEFAULT_GATEWAY_LOG,
    feedback_log: str | Path = DEFAULT_FEEDBACK_LOG,
    since: date | None = None,
    sender: str = DEFAULT_SENDER,
    apply: bool = False,
) -> dict:
    """Full check; returns the report dict (and records when apply=True)."""
    since = since or FIRST_W2_EVIDENCE
    candidates, near_misses, sender_mismatches = scan_sessions(
        sessions_dir, since=since, sender=sender
    )
    active_dates = topic_active_dates(gateway_log)
    verified = [dict(c, topic_verified=True) for c in candidates if _topic_verified(c, active_dates)]
    feedback = read_feedback(feedback_log)
    last = feedback[-1] if feedback else None
    last_day = _record_day(last)

    report: dict = {
        "since": since.isoformat(),
        "candidates": [
            {**c, "mtime": c["mtime"].isoformat()} for c in candidates
        ],
        "near_misses": near_misses,
        "sender_mismatches": sender_mismatches,
        "topic_verified": len(verified),
        "feedback_last": last,
        "recorded": None,
        "reason": "",
    }

    if not candidates:
        report["reason"] = "no bare yes/no from sender in telegram transcripts since " + since.isoformat()
        if sender_mismatches:
            others = sorted({m["sender"] for m in sender_mismatches if m["sender"]})
            report["reason"] += (
                f"; but {len(sender_mismatches)} bare yes/no from other sender(s) "
                f"{others} — display-name change? inspect sender_mismatches, "
                "rerun with --sender if Philip renamed"
            )
        return report
    if not verified:
        report["reason"] = (
            "candidates found but none topic-verified against gateway log; "
            "inspect manually before recording"
        )
        return report

    newest = verified[-1]
    # The tap's moment, not the apply-run moment: mtime is naive local
    # (transcript convention); et_date is its ET calendar day because
    # w2_status and the summary ack both speak ET days.
    newest_day = newest["mtime"].astimezone(ET).date()
    if last_day is not None and last_day >= newest_day:
        report["reason"] = (
            f"feedback log already has a record on/after {newest_day}; latest tap wins, nothing to do"
        )
        return report
    if not apply:
        report["reason"] = (
            f"would record vote={newest['vote']} from session {newest['session_id']} "
            f"({newest_day}); rerun with --apply"
        )
        return report

    record = append_feedback(
        feedback_log,
        vote=newest["vote"],
        et_date=newest_day.isoformat(),
        tapped_at=newest["mtime"],
        source=f"transcript-relay:{newest['session_id']}",
    )
    report["recorded"] = record
    report["reason"] = f"recorded vote={record['vote']} via transcript backstop"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions-dir", default=str(DEFAULT_SESSIONS_DIR))
    parser.add_argument("--gateway-log", default=str(DEFAULT_GATEWAY_LOG))
    parser.add_argument("--feedback-log", default=str(DEFAULT_FEEDBACK_LOG))
    parser.add_argument("--since", default=FIRST_W2_EVIDENCE.isoformat())
    parser.add_argument("--sender", default=DEFAULT_SENDER)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="record the newest topic-verified tap (default: report only)",
    )
    args = parser.parse_args(argv)
    try:
        since = date.fromisoformat(args.since)
    except ValueError:
        parser.error(f"--since must be YYYY-MM-DD, got {args.since!r}")
    report = run_check(
        sessions_dir=args.sessions_dir,
        gateway_log=args.gateway_log,
        feedback_log=args.feedback_log,
        since=since,
        sender=args.sender,
        apply=args.apply,
    )
    print(json.dumps(report, indent=2))
    # The backstop never fails the nightly run: a quiet report (no tap
    # found) is a successful check, and a refused --apply is reported in
    # the JSON reason field for the operator to read.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

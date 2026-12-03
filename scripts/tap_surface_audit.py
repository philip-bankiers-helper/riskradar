#!/usr/bin/env python
"""Mechanical invisibility probe for the W2 tap surface (quiet nights).

The 2026-10-13 audit note says the tap-matching surface is complete and
adding more forms adds false-positive risk. The 2026-12-02 refinement:
that stance is only honest if every PLAUSIBLE bare form at least
REGISTERS — a form invisible even as a near-miss (bare ✅/❌ on 12-02;
bare ✓/✗/☑/☒ found by this probe on 12-03) is a detection hole, not
restraint.

This script probes every form of the documented tap surface — every
WORD_VOTES token and every EMOJI_VOTES glyph, each wrapped in the
variant shapes a real tap arrives in (case, trailing punctuation,
variation selector, skin tone) — in BOTH shapes the backstop matches:
the plain sender-prefixed message and the quoted-reply body. It runs
them through the REAL backstop regexes imported from
scripts.check_topic_tap, never a copy: the 12-02 hole existed precisely
because a hand-copied alternation drifted from the token set.

The probe has two halves and both are load-bearing. The DERIVED half
(every token in WORD_VOTES/EMOJI_VOTES) catches regressions — drift
between the token sets and the regexes, or a tolerance class silently
narrowed. The CURATED half (EXTRA_PLAUSIBLE_FORMS) catches invisibility
holes — plausible bare forms nobody has accepted yet. A probe that only
derives from the accepted sets is circular and structurally CANNOT find
a hole: the first draft of this script did exactly that and reported
"clean 54/54" while the whole ✓/✗/☑/☒ family was invisible (found
while building it, 2026-12-03). When a curated form fails the audit the
choice is binary: it is an unambiguous polarity tap — add it to the
token sets — or it is deliberately ambiguous ("ok", "sure" — see the
WORD_VOTES comment) — move it out of the curated list with a note.

Every probed form must classify as a bare candidate whose captured vote
canonicalizes to the expected polarity. Prints a JSON report; exit 0
when clean, exit 1 naming the invisible / near-miss-only / wrong-vote
forms. Run nightly next to delivery_streak / runner_gaps /
alert_episodes and quote the verdict in PROGRESS.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from scripts.check_topic_tap import (  # noqa: E402
    BARE_BODY_EMOJI_RE,
    BARE_BODY_VOTE_RE,
    BARE_EMOJI_RE,
    BARE_VOTE_RE,
    LEADING_BODY_EMOJI_RE,
    LEADING_BODY_VOTE_RE,
    LEADING_EMOJI_RE,
    LEADING_VOTE_RE,
    QUOTE_ENVELOPE_RE,
)
from src.feedback import EMOJI_VOTES, WORD_VOTES, normalize_vote  # noqa: E402

SENDER = "philip Bankier"
QUOTE = "RiskRadar daily summary — was this useful?"

# Variant wrappers: the shapes a real lazy tap arrives in beyond the
# canonical bare form.
WORD_SUFFIXES = ("", "!", ".")
EMOJI_SUFFIXES = ("", "\ufe0f", "\U0001f3fd")  # bare, VS16, skin tone

# The curated half of the probe: plausible bare polarity forms NOT yet
# in the token sets (2026-12-03 finding: the plain ✓/✗ and ballot-box
# ☑/☒ members of the check/cross family were invisible even as
# near-misses). Each entry must either graduate into
# src.feedback.EMOJI_VOTES (unambiguous polarity) or be moved out with
# a documented reason. Deliberately ambiguous acknowledgments ("ok",
# "sure") do NOT belong here — the 2026-11-23 WORD_VOTES exclusion.
EXTRA_PLAUSIBLE_FORMS: tuple[tuple[str, str], ...] = (
    ("\u2713", "yes"),  # ✓ plain check mark
    ("\u2717", "no"),  # ✗ plain ballot-style cross
    ("\u2611", "yes"),  # ☑ ballot box with check
    ("\u2612", "no"),  # ☒ ballot box with cross
)


def probe_forms() -> list[tuple[str, str]]:
    """(form, expected_vote) for the whole plausible tap surface.

    Curated extras are registered FIRST so the derived entries (the
    accepted token sets) never mask a disagreement; duplicates across
    the halves collapse to one probe.
    """
    seen: dict[str, str] = {}
    for glyph, vote in EXTRA_PLAUSIBLE_FORMS:
        for suffix in EMOJI_SUFFIXES:
            seen.setdefault(glyph + suffix, vote)
    for token, vote in sorted(WORD_VOTES.items()):
        for suffix in WORD_SUFFIXES:
            seen.setdefault(token + suffix, vote)
        seen.setdefault(token.upper(), vote)
    for glyph, vote in sorted(EMOJI_VOTES.items()):
        for suffix in EMOJI_SUFFIXES:
            seen.setdefault(glyph + suffix, vote)
    return sorted(seen.items())


def classify_form(form: str) -> dict:
    """Probe ONE form through the real backstop regexes.

    Returns {"status": "candidate"|"near_miss"|"invisible", "vote": ...}.
    "candidate" requires BOTH shapes (plain and quoted-reply body) to
    bare-match; "near_miss" means at least one leading regex sees it;
    "invisible" is the 12-02/12-03 failure class — nothing matches.
    """
    plain = f"[{SENDER}] {form}"
    quoted = f'[{SENDER}] [Replying to: "{QUOTE}"]\n\n{form}'
    envelope = QUOTE_ENVELOPE_RE.match(quoted)
    body = envelope.group("rest").strip() if envelope is not None else ""
    plain_bare = BARE_VOTE_RE.match(plain) or BARE_EMOJI_RE.match(plain)
    body_bare = BARE_BODY_VOTE_RE.match(body) or BARE_BODY_EMOJI_RE.match(body)
    if plain_bare is not None and body_bare is not None:
        return {"status": "candidate", "vote": normalize_vote(plain_bare.group("vote"))}
    leading = bool(
        LEADING_VOTE_RE.match(plain)
        or LEADING_EMOJI_RE.match(plain)
        or LEADING_BODY_VOTE_RE.match(body)
        or LEADING_BODY_EMOJI_RE.match(body)
    )
    return {"status": "near_miss" if leading else "invisible", "vote": None}


def run_audit() -> dict:
    report = {
        "probed": 0,
        "forms_ok": 0,
        "invisible": [],
        "near_miss_only": [],
        "wrong_vote": [],
        "verdict": "",
    }
    for form, expected in probe_forms():
        result = classify_form(form)
        report["probed"] += 1
        if result["status"] == "invisible":
            report["invisible"].append(form)
        elif result["status"] == "near_miss":
            report["near_miss_only"].append(form)
        elif result["vote"] != expected:
            report["wrong_vote"].append(f"{form!r} -> {result['vote']} (want {expected})")
        else:
            report["forms_ok"] += 1
    holed = report["invisible"] or report["near_miss_only"] or report["wrong_vote"]
    report["verdict"] = "clean" if not holed else "TAP-SURFACE HOLE"
    return report


def main(argv: list[str] | None = None) -> int:
    report = run_audit()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["verdict"] == "clean" else 1


if __name__ == "__main__":
    raise SystemExit(main())

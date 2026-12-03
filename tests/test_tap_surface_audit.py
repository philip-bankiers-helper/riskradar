"""Offline tests for the tap-surface invisibility probe
(scripts/tap_surface_audit.py).

The probe runs the REAL backstop regexes (imported, never copied) over
the whole plausible tap surface — the derived half (every accepted
token) plus the curated half (plausible forms not yet accepted). No
network, no Telegram, no real ~/.hermes paths are touched.
"""

from __future__ import annotations

from scripts.tap_surface_audit import (
    EXTRA_PLAUSIBLE_FORMS,
    classify_form,
    probe_forms,
    run_audit,
)
from src.feedback import EMOJI_VOTES


class TestTapSurfaceAudit:
    def test_run_audit_clean(self):
        """The whole plausible surface is candidate-visible in both shapes."""
        report = run_audit()
        assert report["verdict"] == "clean", report
        assert report["invisible"] == []
        assert report["near_miss_only"] == []
        assert report["wrong_vote"] == []
        assert report["forms_ok"] == report["probed"]
        assert report["probed"] >= 60

    def test_curated_forms_graduated_into_emoji_votes(self):
        """Every curated plausible glyph must be accepted, not merely visible.

        This pins the 2026-12-03 finding: before the fix the four
        plain/ballot glyphs were invisible even as near-misses; the
        audit stays red until they graduate into EMOJI_VOTES.
        """
        for form, expected in EXTRA_PLAUSIBLE_FORMS:
            assert EMOJI_VOTES.get(form) == expected, form

    def test_invisible_form_detected(self):
        """The probe detects the failure class it exists for.

        A polarity-shaped glyph nobody accepted (🅰 is not a vote) must
        report invisible — a derived-only probe is circular and would
        report clean forever.
        """
        result = classify_form("\U0001f170")
        assert result["status"] == "invisible"

    def test_probe_forms_cover_both_halves(self):
        """Derived tokens AND curated forms ride the variant wrappers."""
        forms = {form for form, _ in probe_forms()}
        for glyph in EMOJI_VOTES:
            assert glyph in forms, glyph
        for glyph, _ in EXTRA_PLAUSIBLE_FORMS:
            assert glyph + "\ufe0f" in forms, glyph

# 2026-12-02 — check/cross emoji taps (✅/❌/✔/✖) + derived emoji alternation (e48b2cc)

> RECONSTRUCTED 2026-12-03: the 12-02 run exhausted its tool-call budget
> after push+deploy but before this design record, its PROGRESS block, or
> STATE.answers.md were written. The facts below are reconstructed from
> the pushed FRONTIER report (carried in the runner skill's Current
> frontier) and from the committed diff itself (`git show e48b2cc`).
> The original probe matrix was lost; the facts it established are the
> ones quoted here.

## The hole

A bare ✅/❌/✔/✖ from Philip was INVISIBLE to the tap backstop
(`scripts/check_topic_tap.py`): not a candidate, not even a near-miss, in
BOTH the plain `[philip Bankier] ✅` form and the quoted-reply body form.
`EMOJI_VOTES` in `src/feedback.py` held only 👍/👎 at the time, and the
backstop's four emoji regexes hand-copied a `👍|👎` alternation — so an
emoji added to `EMOJI_VOTES` would never reach the scanner. Same
single-source-of-truth failure class as `WORD_VOTES` (2026-11-23).

## The fix (e48b2cc)

- `EMOJI_VOTES` extended: ✅ (U+2705) → yes, ❌ (U+274C) → no,
  ✔ (U+2714) → yes, ✖ (U+2716) → no (the heavy forms usually trail a
  variation selector, which `normalize_vote` strips).
- `EMOJI_ALT = "|".join(re.escape(e) for e in sorted(EMOJI_VOTES, key=len, reverse=True))`
  — DERIVED, feeding all four emoji regexes (bare plain, leading plain,
  bare body, leading body). Never hand-copied again.
- `test_emoji_alt_derived_from_emoji_votes` pins the derivation by
  iterating the FULL set (bare-match + canonicalize per emoji), so a
  hand-copied alternation can never silently return.
- The summary ask line (`src/alerts/alert_manager.py` — imported by the
  LIVE service) now advertises "YES / NO (or 👍 / 👎 / ✅ / ❌)" → shipping
  it required the kickstart deploy (pid 10968, 02:39 CT; /health 200;
  first-cycle heat 0.44 COOL; day-77 slot armed "scheduled in 46222
  seconds (at 16:30 ET)"; no re-broadcast; no duplicate-suppression
  lines; /positions 6/6 book matching repo).
- +7 tests (`tests/test_feedback.py`, `tests/test_check_topic_tap.py`);
  suite 482→489 passed, 1 deselected.

## Refinement of the 2026-10-13 "no more tap surface" audit note

Near-miss-visible-but-unmatched forms are future-feature surface (hands
off). But a form INVISIBLE even as a near-miss is a DETECTION HOLE:
every plausible bare form should at least register. The audit question
for quiet nights is invisibility, not matching — probe every plausible
bare form and confirm it at least registers as a near-miss.

## Deploy / re-broadcast data point

A restart while the live level is COOL produced ZERO alert re-broadcasts
(contrast 12-01's warm restart → msg 7383): re-broadcasts occur when the
post-restart refresh reads a level above the reset in-memory state.

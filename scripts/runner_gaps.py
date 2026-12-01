#!/usr/bin/env python3
"""Print the nightly-runner attendance verdict for PROGRESS.md as JSON.

Optional single argument: path to the progress file (default: PROGRESS.md,
resolved from the current working directory — run from the repo root).
No other flags; exit code is 0 always. The verdict is data, not a gate here:
the blocking-suite pin over the real file lives in tests/test_runner_gaps.py.

Nightly rule (from 2026-12-01): run this alongside delivery_streak.py and
alert_episodes.py, and quote the verdict in the PROGRESS entry. A NEW gap
(one not in the documented set) means a nightly run was missed or misordered
— investigate ~/.hermes/logs/agent.log cron.jobs lines, document the miss in
PROGRESS.md, then add the date to tests/test_runner_gaps.py's documented set.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.progress_log import runner_gap_report  # noqa: E402


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("PROGRESS.md")
    report = runner_gap_report(path.read_text(encoding="utf-8"))
    report["progress_path"] = str(path)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

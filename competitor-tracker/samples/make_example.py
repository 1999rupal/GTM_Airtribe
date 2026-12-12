"""Rebuild example_report.json by running the free check on the live sites."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import tracker

report = tracker.run(tracker.MADE_UP, ["calendly.com", "cal.com"], tell=print)
if report.problems or not report.to_check():
    sys.exit(f"Not saved. Problems: {report.problems}")
report.raw = []
(Path(__file__).parent / "example_report.json").write_text(
    report.model_dump_json(indent=2), encoding="utf-8"
)
print("Saved.")

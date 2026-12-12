"""Saved page copies, the last watch list, run logs and feedback, as plain files."""

import hashlib
import json
import os
import re
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from fetch import Page, site_name

ROOT = Path(os.getenv("TRACKER_DATA", Path(__file__).parent / "data"))

MAX_OLD_COPIES = 400  # so the disk can't fill up on a public website


def _folder(url: str) -> Path:
    name = re.sub(r"[^a-z0-9.-]", "_", site_name(url).lower())
    return ROOT / "pages" / f"{name}-{hashlib.sha256(url.encode()).hexdigest()[:10]}"


def _write(path: Path, data: object) -> None:
    """Write through a temporary file, so a crash can't leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(path)


def _append(name: str, data: dict) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    data = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **data}
    with (ROOT / name).open("a", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False) + "\n")


def save_page(page: Page) -> None:
    _write(_folder(page.url) / f"{page.day}.json", {"url": page.url, "lines": page.lines})


def save_old_copy(page: Page) -> None:
    """Archive copies never change, so one read is enough."""
    folder = ROOT / "archive" / _folder(page.url).name
    _write(folder / f"{page.day}.json", {"url": page.url, "lines": page.lines})
    files = sorted((ROOT / "archive").glob("*/*.json"), key=_age)
    for extra in files[:-MAX_OLD_COPIES]:
        extra.unlink(missing_ok=True)


def _age(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except FileNotFoundError:  # Another check removed it first.
        return 0


def old_copy(url: str, target: date, spread: int) -> Page | None:
    folder = ROOT / "archive" / _folder(url).name
    pages = [_read(path, url, "archive") for path in folder.glob("*.json")]
    near = [p for p in pages if p and abs((p.day - target).days) <= spread]
    return min(near, key=lambda p: abs((p.day - target).days), default=None)


def _read(path: Path, url: str, source: str) -> Page | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return Page(url, date.fromisoformat(path.stem), tuple(data["lines"]), source)
    except (ValueError, KeyError):
        return None  # A damaged copy is no use; another one may be fine.


def last_copy(url: str, before: date) -> Page | None:
    """The newest saved copy from an earlier day."""
    for path in sorted(_folder(url).glob("*.json"), reverse=True):
        if path.stem < str(before) and (page := _read(path, url, "saved")):
            return page
    return None


def save_watchlist(my_site: str, competitors: list[str]) -> None:
    _write(ROOT / "watchlist.json", {"my_site": my_site, "competitors": competitors})


def load_watchlist() -> dict | None:
    try:
        return json.loads((ROOT / "watchlist.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def log_run(**details) -> None:
    _append("runs.jsonl", details)


def log_decision(line: str, choice: str) -> None:
    _append("feedback.jsonl", {"line": line, "choice": choice})


def log_feedback(finding: str, useful: bool) -> None:
    _append("feedback.jsonl", {"finding": finding, "useful": useful})


def save_report(day: str, text: str) -> Path:
    path = ROOT / "reports" / f"{day}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    return path

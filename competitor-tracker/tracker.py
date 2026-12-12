"""One full check: read the pages, compare them, ask the AI, verify, report."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import agent
import store
from claims import find_claims
from compare import Diff, compare, shows_price
from fetch import HISTORY_SPREAD, Page, PageError, Reader, clean_url, site_name
from schema import RawDiff, Report, nice_date
from verify import check_change, check_fix

MAX_COMPETITORS = 3
HISTORY_MONTHS = 6
MADE_UP = "Tidyslot (made-up company)"
MADE_UP_PAGE = Path(__file__).parent / "samples" / "tidyslot.txt"

Pair = tuple[Page, Page, Diff]


def made_up_page() -> Page:
    lines = MADE_UP_PAGE.read_text(encoding="utf-8").splitlines()
    return Page("Tidyslot home page", date.today(), tuple(x for x in lines if x), "example")


def check_names(my_site: str, competitors: list[str]) -> tuple[str, list[str]]:
    """Tidy up what the user typed. Raises PageError with advice if it can't be used."""
    if not my_site.strip():
        raise PageError("Add your website, or use the made-up company.")
    mine = MADE_UP if my_site.strip() == MADE_UP else clean_url(my_site)
    rivals = list(dict.fromkeys(clean_url(c) for c in competitors if c.strip()))
    if not rivals:
        raise PageError("Add at least one competitor's website.")
    if len(rivals) > MAX_COMPETITORS:
        raise PageError(f"Please add no more than {MAX_COMPETITORS} competitors.")
    if mine != MADE_UP and site_name(mine) in [site_name(r) for r in rivals]:
        raise PageError("Your own website is also in the competitor list.")
    return mine, rivals


def _older_copy(reader: Reader, page: Page, since_last: bool) -> Page:
    saved = store.last_copy(page.url, before=page.day) if since_last else None
    if saved:
        return saved
    target = date.today() - timedelta(days=30 * HISTORY_MONTHS)
    old = store.old_copy(page.url, target, HISTORY_SPREAD)
    if old is None:
        old = reader.archived(page.url, HISTORY_MONTHS)
        store.save_old_copy(old)
    return old


def run(
    my_site: str,
    competitors: list[str],
    client=None,
    since_last: bool = False,
    tell: Callable[[str], None] = lambda _: None,
    reader: Reader | None = None,
    keep: bool = True,
) -> Report:
    """Do the check. Without a client it is free and uses plain rules, not AI.

    On a public website, keep is False: we save nothing about who checked what. Old copies
    from the Internet Archive are still saved, because they are the same for everyone.
    """
    mine, rivals = check_names(my_site, competitors)
    reader = reader or Reader()
    report = Report(
        day=str(date.today()),
        my_site=mine if mine == MADE_UP else site_name(mine),
        competitors=[site_name(r) for r in rivals],
    )

    my_pages: list[Page] = []
    tell("Reading your website")
    if mine == MADE_UP:
        my_pages = [made_up_page()]
    else:
        try:
            my_pages, problems = reader.site(mine, want_claims=True)
            report.problems += problems
        except PageError as e:
            report.problems.append(f"Your site: {e}")
    report.my_site_read = bool(my_pages)
    report.read += [f"{p.url} (today)" for p in my_pages if p.source != "example"]

    their_pages: list[Page] = []
    changed: dict[str, list[Pair]] = {}
    for rival in rivals:
        name = site_name(rival)
        tell(f"Reading {name}")
        try:
            pages, problems = reader.site(rival)
        except PageError as e:
            report.problems.append(str(e))
            continue
        report.problems += problems
        their_pages += pages
        tell(f"Finding older copies of {name}")
        for page in pages:
            if "pricing" in page.url and not shows_price(page):
                report.problems.append(f"Prices on {page.url} weren't visible to us.")
            try:
                old = _older_copy(reader, page, since_last)
            except PageError as e:
                report.read.append(f"{page.url} (today)")
                saved = " We saved today's copy to compare next time." if keep else ""
                report.problems.append(f"{e}{saved}")
            else:
                report.read.append(f"{page.url} (today and {nice_date(old.day)})")
                report.compared += 1
                diff = compare(old, page)
                if diff:
                    changed.setdefault(name, []).append((old, page, diff))
                    report.raw.append(
                        RawDiff(
                            competitor=name,
                            url=page.url,
                            old_date=str(old.day),
                            new_date=str(page.day),
                            removed=list(diff.removed),
                            added=list(diff.added),
                            partial=diff.partial,
                        )
                    )
            if keep:
                store.save_page(page)

    report.rivals_read = bool(their_pages)
    if my_pages and their_pages:
        diffs = {new.url: diff for pairs in changed.values() for _, new, diff in pairs}
        report.claims = find_claims(my_pages, their_pages, diffs)
    if client is not None and their_pages:
        tell("Working out what matters")
        _explain(client, report, my_pages, their_pages, changed)
    names = {
        "my_site": report.my_site,
        "competitors": report.competitors,
        "problems": report.problems,
    }
    store.log_run(
        **(names if keep else {"problem_count": len(report.problems)}),
        pages_read=len(report.read),
        pages_changed=len(report.raw),
        claims=len(report.claims),
        changes=len(report.changes),
        fixes=len(report.fixes),
        rejected=report.rejected,
        ai_problem=report.ai_problem,
    )
    return report


def _explain(
    client,
    report: Report,
    mine: list[Page],
    theirs: list[Page],
    changed: dict[str, list[Pair]],
) -> None:
    with ThreadPoolExecutor(max_workers=MAX_COMPETITORS + 1) as pool:
        jobs = {
            name: pool.submit(agent.find_changes, client, name, pairs)
            for name, pairs in changed.items()
        }
        fixes_job = pool.submit(agent.find_fixes, client, mine, theirs) if mine else None
        try:
            for name, job in jobs.items():
                pairs = [(old, new, diff.partial) for old, new, diff in changed[name]]
                for found in job.result().changes:
                    change = check_change(found, name, pairs)
                    if change:
                        report.changes.append(change)
                    else:
                        report.rejected += 1
            if fixes_job:
                seen = set()
                for found in fixes_job.result().fixes:
                    fix = check_fix(found, mine, theirs)
                    if fix is None:
                        report.rejected += 1
                    elif fix.my_quote not in seen:
                        seen.add(fix.my_quote)
                        report.fixes.append(fix)
        except agent.AgentError as e:
            # Never show half an answer as if it were complete.
            report.ai_problem = str(e)
            report.fixes, report.changes, report.rejected = [], [], 0
            return
    report.changes.sort(key=lambda c: c.importance != "high")
    report.explained = True

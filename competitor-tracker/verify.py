"""Plain-code checks. A finding that fails one is dropped, whatever the AI says."""

import re

from compare import normal
from fetch import Page, site_name
from schema import Change, Fix, FoundChange, FoundFix

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def has_quote(quote: str, page: Page) -> bool:
    words = normal(quote)
    if len(words.split()) < 2 and not re.search(r"[$€£₹]\d", quote):
        return False
    return words in normal(page.text)


def check_change(
    found: FoundChange, name: str, pairs: list[tuple[Page, Page, bool]]
) -> Change | None:
    """Keep a change only if each quote is in one copy and missing from the other."""
    old_quote, new_quote = found.old_quote.strip(), found.new_quote.strip()
    if not old_quote and not new_quote:
        return None
    if found.kind == "Price" and not (
        _NUMBER.search(old_quote) and _NUMBER.search(new_quote)
    ):
        return None
    for old, new, partial in pairs:
        old_ok = not old_quote or (has_quote(old_quote, old) and not has_quote(old_quote, new))
        new_ok = not new_quote or (has_quote(new_quote, new) and not has_quote(new_quote, old))
        if old_ok and new_ok:
            # With half a page missing, "new" or "gone" may only mean "didn't load".
            one_sided = not old_quote or not new_quote
            return Change(
                **found.model_dump(),
                competitor=name,
                url=new.url,
                old_date=str(old.day),
                new_date=str(new.day),
                unsure=partial and one_sided,
            )
    return None


def new_numbers(suggestion: str, *sources: str) -> list[str]:
    """Numbers in a suggestion that are in none of the source texts."""
    known = {n.replace(",", "") for s in sources for n in _NUMBER.findall(s)}
    found = [n for n in _NUMBER.findall(suggestion) if n.replace(",", "") not in known]
    return list(dict.fromkeys(found))


def check_fix(found: FoundFix, mine: list[Page], theirs: list[Page]) -> Fix | None:
    """Keep a fix only if both quotes are really on the pages."""
    my_page = next((p for p in mine if has_quote(found.my_quote, p)), None)
    their_page = next((p for p in theirs if has_quote(found.their_quote, p)), None)
    if my_page is None or their_page is None or not found.suggestion.strip():
        return None
    return Fix(
        **found.model_dump(),
        my_url=my_page.url,
        competitor=site_name(their_page.url),
        their_url=their_page.url,
        check_numbers=new_numbers(found.suggestion, my_page.text, found.their_quote),
    )

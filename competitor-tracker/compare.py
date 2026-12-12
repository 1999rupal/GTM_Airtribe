"""Find text that really changed between two copies of a page."""

import re
from dataclasses import dataclass

from fetch import Page

_TOKEN = re.compile(r"[$€£₹]?[^\W_]+(?:[.,'’][^\W_]+)*%?")
_PRICE = re.compile(r"[$€£₹]\s?\d")
MIN_WORDS = 4
# Below this share of the other copy's length, a page is probably only part loaded.
PARTIAL = 0.35


@dataclass(frozen=True)
class Diff:
    removed: tuple[str, ...]
    added: tuple[str, ...]
    partial: bool = False

    def __bool__(self) -> bool:
        return bool(self.removed or self.added)


def shows_price(page: Page) -> bool:
    return bool(_PRICE.search(page.text))


def normal(text: str) -> str:
    return " " + " ".join(_TOKEN.findall(text.casefold().replace("’", "'"))) + " "


def _units(lines: tuple[str, ...]) -> list[tuple[str, str]]:
    """Return (text to compare, text to show) for each line.

    A bare price is compared together with the line before it, so a price that moves to
    another plan is noticed. It is shown as "near" that line, because the line before a
    price can be a button rather than the plan's name.
    """
    units, label = [], ""
    for line in lines:
        if _PRICE.search(line) and len(line.split()) < MIN_WORDS and label:
            units.append((f"{label} {line}", f"{line} (near “{label}”)"))
        else:
            label = line
            units.append((line, line))
    return units


def price_lines(page: Page) -> list[str]:
    """Each line that shows a price, as it should be shown to the user."""
    return list(dict.fromkeys(shown for text, shown in _units(page.lines)
                              if _PRICE.search(text) and len(text.split()) < 25))


def _only_in(page: Page, other: Page) -> tuple[str, ...]:
    joined = normal(" ".join(text for text, _ in _units(other.lines)))
    plain = normal(" ".join(other.lines))
    found = []
    for text, shown in _units(page.lines):
        words = normal(text)
        if len(words.split()) < MIN_WORDS and not _PRICE.search(text):
            continue
        if words not in joined and words not in plain and shown not in found:
            found.append(shown)
    return tuple(found)


def compare(old: Page, new: Page) -> Diff:
    sizes = sorted((len(old.text), len(new.text)))
    return Diff(
        removed=_only_in(old, new),
        added=_only_in(new, old),
        partial=sizes[0] < PARTIAL * sizes[1],
    )

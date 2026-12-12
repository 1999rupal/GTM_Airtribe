"""Checks done in plain code, so they do not depend on the model being right."""

import re
from dataclasses import dataclass

from schema import STAGES, Gap

_WORD = re.compile(r"[^\W_]+(?:['.,][^\W_]+)*")
_ELLIPSIS = re.compile(r"\.{3,}|…|\[\.*\]")
MIN_QUOTE_WORDS = 2


def _words(text: str) -> list[tuple[str, int]]:
    text = text.replace("’", "'").replace("‘", "'")
    return [(m.group().casefold(), m.start()) for m in _WORD.finditer(text)]


@dataclass(frozen=True)
class QuoteMatch:
    found: bool
    line: int = 0


class Transcript:
    """Looks up quotes, ignoring case, punctuation and line wrapping."""

    def __init__(self, text: str):
        self.text = text
        tokens = _words(text)
        self._words = [w for w, _ in tokens]
        self._offsets = [o for _, o in tokens]

    def _find(self, needle: list[str], start: int) -> int:
        size = len(needle)
        for i in range(start, len(self._words) - size + 1):
            if self._words[i] == needle[0] and self._words[i : i + size] == needle:
                return i
        return -1

    def locate(self, quote: str) -> QuoteMatch:
        """Find a quote. Parts joined by an ellipsis must appear in order."""
        parts = [[w for w, _ in _words(p)] for p in _ELLIPSIS.split(quote)]
        parts = [p for p in parts if p]
        if sum(map(len, parts)) < MIN_QUOTE_WORDS:
            return QuoteMatch(False)
        position, first = 0, None
        for part in parts:
            hit = self._find(part, position)
            if hit < 0:
                return QuoteMatch(False)
            first = hit if first is None else first
            position = hit + len(part)
        return QuoteMatch(True, self.text.count("\n", 0, self._offsets[first]) + 1)


def evidence_label(basis: str, quote: str, transcript: Transcript) -> str:
    """Turn the model's claim into the label the rep sees."""
    if basis == "not_mentioned":
        return "Not mentioned"
    if not transcript.locate(quote).found:
        return "No proof found"
    return "Said on call" if basis == "stated" else "AI's guess"


def checked_status(gap: Gap, transcript: Transcript) -> str:
    """A gap cannot count as covered unless its quote is really in the call."""
    if gap.status == "covered" and not transcript.locate(gap.quote).found:
        return "partial"
    return gap.status


def compare_stage(chosen: str | None, evidence: str) -> str:
    """Return 'ahead', 'behind', 'match', 'conflict' or 'unset'."""
    if not chosen:
        return "unset"
    if chosen == evidence:
        return "match"
    if "Closed Lost" in (chosen, evidence):
        return "conflict"
    return "ahead" if STAGES.index(chosen) > STAGES.index(evidence) else "behind"


_FIGURE = re.compile(
    r"[$€£₹]?\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|thousand|million)\b|%)?", re.IGNORECASE
)
_SCALE = {"k": 1_000, "thousand": 1_000, "m": 1_000_000, "million": 1_000_000}


def _amount(figure: str) -> float:
    number = re.search(r"\d[\d,]*(?:\.\d+)?", figure).group().replace(",", "")
    unit = re.search(r"[a-z]+$", figure.lower())
    return float(number) * (_SCALE[unit.group()] if unit else 1)


def unsupported_figures(email: str, transcript: str) -> list[str]:
    """Figures in the email that are not in the transcript. "40k" matches "40,000"."""
    known = {_amount(m) for m in _FIGURE.findall(transcript)}
    flagged = []
    for figure in _FIGURE.findall(email):
        figure = figure.rstrip(",")
        if _amount(figure) not in known and figure not in flagged:
            flagged.append(figure)
    return flagged

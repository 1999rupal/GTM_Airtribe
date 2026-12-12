"""Data shapes for the AI's answers and for the finished report."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["Price", "New feature", "Removed feature", "Message", "Other"]
Status = Literal["No longer true", "Weaker now", "Check by hand"]

COPY = "Copied word for word from one line. 4 to 25 words if possible."


class FoundChange(BaseModel):
    kind: Kind
    title: str = Field(description="What changed, in under 12 plain words.")
    old_quote: str = Field(description=f"From the OLD copy. {COPY} Empty if brand new.")
    new_quote: str = Field(description=f"From the NEW copy. {COPY} Empty if removed.")
    why: str = Field(description="Why it may matter to the user's company. One sentence.")
    importance: Literal["high", "medium"]


class FoundChanges(BaseModel):
    changes: list[FoundChange]


class FoundFix(BaseModel):
    status: Status
    my_quote: str = Field(description=f"From MY SITE. {COPY}")
    their_quote: str = Field(description=f"From a competitor's page. {COPY}")
    why: str = Field(description="Why my line is now a problem. One or two sentences.")
    suggestion: str = Field(description="A replacement for my line, ready to paste.")


class FoundFixes(BaseModel):
    fixes: list[FoundFix]


class Change(FoundChange):
    competitor: str
    url: str
    old_date: str
    new_date: str
    unsure: bool = False


class Fix(FoundFix):
    my_url: str
    competitor: str
    their_url: str
    check_numbers: list[str] = []


class RawDiff(BaseModel):
    competitor: str
    url: str
    old_date: str
    new_date: str
    removed: list[str]
    added: list[str]
    partial: bool = False


class Evidence(BaseModel):
    competitor: str
    url: str
    quote: str
    new: bool = False


class Claim(BaseModel):
    """A risky line found by plain rules. A person decides whether it is still true."""

    reason: Literal["price", "only", "rival"]
    my_quote: str
    my_url: str
    evidence: list[Evidence] = []


class Report(BaseModel):
    day: str
    my_site: str
    competitors: list[str]
    read: list[str] = []
    problems: list[str] = []
    fixes: list[Fix] = []
    changes: list[Change] = []
    raw: list[RawDiff] = []
    claims: list[Claim] = []
    compared: int = 0
    rejected: int = 0
    my_site_read: bool = False
    rivals_read: bool = False
    explained: bool = False
    ai_problem: str = ""

    def to_check(self) -> list[Claim]:
        """Risky lines where a competitor says something about the same thing."""
        return [c for c in self.claims if c.evidence]

    def headline(self) -> str:
        if not self.explained:
            if self.claims:
                found = len(self.to_check()) or len(self.claims)
                return f"{count(found, 'claim')} on your website to check"
            if self.my_site_read and self.rivals_read:
                return "We found no risky claims on your website"
            if self.raw:
                return f"The words changed on {count(len(self.raw), 'competitor page')}"
            if self.compared:
                return "Nothing important changed"
            return "We couldn't compare any pages"
        if self.fixes:
            verb = "needs" if len(self.fixes) == 1 else "need"
            return f"{count(len(self.fixes), 'claim')} on your website {verb} a look"
        if not self.my_site_read:
            return "We couldn't check your site"
        return "Your site looks fine next to the pages we read"


def nice_date(day: str | date) -> str:
    day = date.fromisoformat(day) if isinstance(day, str) else day
    return f"{day.day} {day:%B %Y}"


def count(n: int, thing: str) -> str:
    return f"{n} {thing}" if n == 1 else f"{n} {thing}s"

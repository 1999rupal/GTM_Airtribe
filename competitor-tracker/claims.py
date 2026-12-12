"""The free check: find risky lines on your site and what competitors say about the same thing.

Plain rules, no AI. It can point at a line but can't decide whether the line is wrong.
"""

import re
from collections import Counter

from compare import Diff, normal, price_lines
from fetch import Page, site_name
from schema import Claim, Evidence

MAX_CLAIMS = 12
MAX_EVIDENCE = 3
MIN_MATCH = 0.4  # share of the line's topics that a competitor sentence must cover
RARE = 12

_PRICE_CLAIM = re.compile(
    r"\b(cheap(?:er|est)|lowest[- ](?:price|cost)\w*|(?:lower|best) price\w*|most affordable"
    r"|more affordable|less expensive|costs? less|half the (?:price|cost))\b",
    re.I,
)
_ONLY = re.compile(
    r"\b(the only|only \w+ (?:that|with|to)|the first|no other|nobody else|no one else"
    r"|unlike|the world['’]s (?:first|only))\b",
    re.I,
)
_NOT = re.compile(
    r"\b(does(?:n['’]t| not)|do(?:n['’]t| not)|can(?:['’]t|not)|lacks?|missing"
    r"|add-on|charges?)\b",
    re.I,
)
# "The only thing you need", "the first time" and similar say nothing about rivals.
_HARMLESS = re.compile(
    r"\bthe (?:only|first) (?:thing|time|step|day|month|week|year|meeting|call|place to start)\b",
    re.I,
)

# Different words for the same thing, so "notes" also finds "recap".
_SAME = {
    word: group[0]
    for group in (
        ("note", "notetaker", "recap", "summary", "summaries", "transcript", "transcription"),
        ("sso", "saml"),
        ("ai", "copilot"),
        ("book", "schedule", "scheduling", "booking"),
        ("integration", "integrate", "connect"),
        ("team", "teammate"),
        ("email", "inbox"),
        ("payment", "pay", "stripe", "paypal"),
        ("brand", "branding", "white-label"),
    )
    for word in group
}
_DULL = set(
    """a an and any are as at be best but by can do does doesn't don't every first for from get
    has have how in into is isn't it it's its just lets like more most need no not of off on
    only or other our out over so than that the their them then there these they this to tool
    tools too up us use via we what when which who why will with without world's you your
    you're unlike app product software platform company plan plans included include write writes
    make makes help helps new one all also add lacks missing charge cost""".split()
)


def topics(text: str) -> set[str]:
    text = re.sub(r"single sign[- ]on", "sso", text, flags=re.I)
    found = set()
    for word in normal(text).split():
        word = word.replace("'s", "")
        if word in _DULL or re.fullmatch(r"[$€£₹]?[\d.,]+%?", word):
            continue
        base = word[:-1] if len(word) > 3 and word.endswith("s") and word[-2] != "s" else word
        found.add(_SAME.get(word) or _SAME.get(base) or base)
    return found


def _brand(page: Page) -> str:
    """'calendly.com' becomes 'calendly'; 'cal.com' stays whole, as 'cal' is too common."""
    name = site_name(page.url)
    first = name.split(".")[0]
    return first if len(first) > 4 else name


def _sentences(page: Page, shortest: int = 3) -> list[str]:
    """Split lines into sentences, so a long paragraph isn't matched as one topic."""
    found = []
    for line in page.lines:
        found += re.split(r"(?<=[.!?])\s+(?=[A-Z])", line)
    return [s for s in dict.fromkeys(found) if shortest <= len(s.split()) <= 60]


def _reason(line: str, named: bool) -> str:
    if line.endswith("?"):
        return ""
    if _PRICE_CLAIM.search(line) or (named and re.search(r"[$€£₹]\s?\d", line)):
        return "price"
    if _ONLY.search(line) and not _HARMLESS.search(line):
        return "only"
    if named and _NOT.search(line):
        return "rival"
    return ""


def find_claims(
    mine: list[Page], theirs: list[Page], diffs: dict[str, Diff]
) -> list[Claim]:
    """List risky lines, those with something new to check first."""
    lines = [(page, s, topics(s)) for page in theirs for s in _sentences(page)]
    common = Counter(topic for _, _, topics in lines for topic in topics)
    brands = {t for p in theirs for t in topics(_brand(p))}
    # If one copy only half loaded, we can't tell what is new on that page.
    new_text = {
        url: normal(" ".join(diff.added)) for url, diff in diffs.items() if not diff.partial
    }

    claims: dict[str, Claim] = {}
    for my_page in mine:
        ignore = brands | topics(site_name(my_page.url).split(".")[0].split(" ")[0])
        sentences = _sentences(my_page, shortest=1)
        for n, line in enumerate(sentences):
            # "We have X. Calendly doesn't." only makes sense with the sentence before it.
            if n and len(line.split()) < 6 and f"{sentences[n - 1]} {line}" in my_page.text:
                line = f"{sentences[n - 1]} {line}"
            named = [p for p in theirs if _brand(p) in line.casefold()]
            reason = _reason(line, bool(named))
            if not reason or line in claims:
                continue
            if reason == "price":
                evidence = _prices(named or theirs)
            else:
                urls = {p.url for p in named or theirs}
                pool = [item for item in lines if item[0].url in urls]
                evidence = _matches(topics(line) - ignore, pool, common, new_text)
            claims[line] = Claim(
                reason=reason, my_quote=line, my_url=my_page.url, evidence=evidence
            )
    ranked = sorted(
        claims.values(),
        key=lambda c: (not any(e.new for e in c.evidence), not c.evidence),
    )
    return ranked[:MAX_CLAIMS]


def _matches(wanted, pool, common, new_text) -> list[Evidence]:
    """Competitor sentences about the same thing. Sharing a rare word counts for more."""
    weight = {t: 1 / max(common[t], 1) ** 0.5 for t in wanted}
    total = sum(weight.values())
    best: dict[str, tuple[float, Evidence]] = {}
    for page, line, topics in pool:
        shared = wanted & topics
        if not shared or sum(weight[t] for t in shared) < MIN_MATCH * total:
            continue
        if len(shared) == 1 and common[next(iter(shared))] > RARE:
            continue
        is_new = normal(line) in new_text.get(page.url, "")
        # Prefer new sentences, and short ones that are mostly about this topic.
        score = sum(weight[t] for t in shared) * (1.3 if is_new else 1) / len(topics) ** 0.3
        item = Evidence(competitor=site_name(page.url), url=page.url, quote=line, new=is_new)
        if line not in best or score > best[line][0]:
            best[line] = (score, item)
    ranked = sorted(best.values(), key=lambda item: -item[0])
    return [evidence for _, evidence in ranked[:MAX_EVIDENCE]]


def _prices(pages: list[Page]) -> list[Evidence]:
    """The prices each competitor shows, taken from its pricing page if we read one."""
    by_site: dict[str, list[Page]] = {}
    for page in pages:
        by_site.setdefault(site_name(page.url), []).append(page)
    found = []
    for name, group in by_site.items():
        group.sort(key=lambda p: "pricing" not in p.url)
        for page in group:
            if prices := price_lines(page):
                found += [Evidence(competitor=name, url=page.url, quote=q) for q in prices[:3]]
                break
    return found

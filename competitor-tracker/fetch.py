"""Read public web pages, now or from the Internet Archive, as plain text lines."""

import ipaddress
import json
import re
import socket
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

AGENT = "page-change-check"
HEADERS = {
    "User-Agent": f"Mozilla/5.0 (compatible; {AGENT}/1.0)",
    "Accept-Encoding": "gzip, deflate",
    "Accept-Language": "en-US,en;q=0.8",
}
ARCHIVE_HOST = "web.archive.org"
TIMEOUT = 30
MAX_BYTES = 5_000_000
MAX_SECONDS = 45  # for one whole page, so a very slow site can't hold us up
MAX_REDIRECTS = 5
MIN_TEXT = 400
MAX_PAGES = 3
HISTORY_SPREAD = 75  # days either side of the date we want

# Link words that lead to pages worth reading, best first.
PAGE_WORDS = ("pricing", "plans", "features", "product")
CLAIM_WORDS = ("alternative", "compare", "-vs-", "/vs")


class PageError(Exception):
    """The page could not be read. The message is safe to show the user."""


class TemporaryError(PageError):
    """A connection problem that may go away on a second try."""


@dataclass(frozen=True)
class Page:
    url: str
    day: date
    lines: tuple[str, ...]
    source: str = "live"  # live, archive or example

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def clean_url(address: str) -> str:
    """Turn 'calendly.com' into 'https://calendly.com/'."""
    address = address.strip()
    if "://" not in address:
        address = "https://" + address
    parts = urlsplit(address)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PageError(f"'{address}' isn't a web address.")
    if "." not in parts.hostname:
        raise PageError(f"'{parts.hostname}' isn't a public website.")
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", parts.query, ""))


def site_name(url: str) -> str:
    return (urlsplit(url).hostname or url).removeprefix("www.")


class PrivateAddress(PageError):
    """The site's name leads to a computer inside a private network."""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96"):
            return False  # These can hide a private address inside a public one.
    return ip.is_global and not ip.is_multicast


class _PublicOnly:
    """Check the address we really connected to, before sending anything.

    A name can point somewhere public when we look it up and somewhere private a moment
    later, so checking the name alone isn't enough.
    """

    def _new_conn(self):
        sock = super()._new_conn()
        if not _is_public(sock.getpeername()[0]):
            sock.close()
            raise PrivateAddress(f"{self.host} isn't a public website.")
        return sock


class _Http(_PublicOnly, HTTPConnection):
    pass


class _Https(_PublicOnly, HTTPSConnection):
    pass


class _HttpPool(HTTPConnectionPool):
    ConnectionCls = _Http


class _HttpsPool(HTTPSConnectionPool):
    ConnectionCls = _Https


class _Adapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _HttpPool, "https": _HttpsPool}


def _request(url: str) -> requests.Response:
    """Open one address. Nothing, such as cookies, carries over to the next request."""
    session = requests.Session()
    session.trust_env = False
    session.mount("http://", _Adapter())
    session.mount("https://", _Adapter())
    return session.get(
        url, headers=HEADERS, timeout=TIMEOUT, allow_redirects=False, stream=True
    )


def _check_public(url: str) -> None:
    """Refuse addresses inside a private network, so the app can't be used to reach them."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PageError("That link isn't a normal web address.")
    try:
        port = parts.port
    except ValueError as e:
        raise PageError("That link isn't a normal web address.") from e
    if parts.username or port not in (None, 80, 443):
        raise PageError(f"{parts.hostname} isn't a normal public website.")
    try:
        found = socket.getaddrinfo(parts.hostname, port or 443, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise PageError(f"We can't find a website at {parts.hostname}.") from e
    if not all(_is_public(item[4][0]) for item in found):
        raise PageError(f"{parts.hostname} isn't a public website.")


def _download(url: str) -> tuple[int, str, str]:
    """Return status, final address and body. Every redirect is checked too."""
    name = site_name(url)
    start = time.monotonic()
    for _ in range(MAX_REDIRECTS + 1):
        _check_public(url)
        try:
            with _request(url) as reply:
                if reply.is_redirect:
                    url = urljoin(url, reply.headers["Location"])
                    continue
                body = b""
                for chunk in reply.iter_content(65536):
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise PageError(f"The page on {name} is too big to read.")
                    if time.monotonic() - start > MAX_SECONDS:
                        raise PageError(f"{name} was too slow to read.")
                declared = re.search(
                    r"charset=([\w-]+)", reply.headers.get("Content-Type", "")
                )
                try:
                    text = body.decode(declared[1] if declared else "utf-8", "replace")
                except LookupError:
                    text = body.decode("utf-8", "replace")
                return reply.status_code, url, text
        except requests.Timeout as e:
            raise TemporaryError(f"{name} didn't respond in time.") from e
        except requests.RequestException as e:
            raise TemporaryError(f"We couldn't connect to {name}.") from e
    raise PageError(f"{name} kept redirecting us.")


def _get(url: str, tries: int = 3) -> tuple[str, str]:
    """Download with retries for temporary problems only."""
    name = site_name(url)
    for attempt in range(1, tries + 1):
        try:
            status, final, body = _download(url)
        except TemporaryError:
            if attempt == tries:
                raise
            time.sleep(2 * attempt)
            continue
        if status < 400:
            return final, body
        if status != 429 and status < 500:
            break
        if attempt < tries:
            time.sleep(2 * attempt)
    if status in (401, 403):
        raise PageError(f"{name} doesn't let us read this page.")
    if status in (404, 410):
        raise PageError(f"There's no page at {url}.")
    raise PageError(f"{name} is having problems right now (error {status}).")


def _allowed(url: str, cache: dict[str, RobotFileParser | None]) -> bool:
    """Follow the site's robots.txt."""
    parts = urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    if root not in cache:
        status, _, body = _download(root + "/robots.txt")
        if status >= 500:
            raise PageError(f"{site_name(url)} is having problems right now.")
        rules = None
        if status < 400:
            rules = RobotFileParser()
            rules.parse(body.splitlines())
        cache[root] = rules
    rules = cache[root]
    return rules is None or rules.can_fetch(AGENT, url)


def to_lines(html: str) -> tuple[str, ...]:
    """Visible text, one block per line, without menus and footers."""
    html = re.sub(
        r"(?s)<!-- BEGIN WAYBACK TOOLBAR INSERT -->.*?<!-- END WAYBACK TOOLBAR INSERT -->",
        "",
        html,
    )
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(
        ["script", "style", "noscript", "svg", "template", "head", "nav", "footer"]
    ):
        tag.decompose()
    for tag in soup.select('[role="navigation"], [role="contentinfo"], [role="dialog"]'):
        tag.decompose()
    for tag in soup.find_all(
        ["p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
         "td", "th", "tr", "br", "button", "a", "ul", "ol", "dt", "dd", "label", "summary"]
    ):
        tag.insert_before("\n")
        tag.insert_after("\n")
    for tag in soup.find_all(["span", "strong", "b", "em", "sup", "small"]):
        tag.insert_before(" ")
        tag.insert_after(" ")
    lines = (re.sub(r"\s+", " ", raw).strip() for raw in soup.get_text().split("\n"))
    return tuple(line for line in lines if re.search(r"\w", line))


def _check_readable(lines: tuple[str, ...], name: str) -> None:
    text = "\n".join(lines)
    strange = sum(c == "�" or (ord(c) < 32 and c != "\n") for c in text)
    if strange > max(5, len(text) * 0.005):
        raise PageError(f"The copy of {name} came back scrambled, so we skipped it.")
    if len(text) < MIN_TEXT:
        raise PageError(f"We could open {name}, but almost no text was visible to us.")


class Reader:
    """Reads pages one at a time and remembers each site's robots.txt."""

    def __init__(self, seconds: float | None = None) -> None:
        self._robots: dict[str, RobotFileParser | None] = {}
        self._stop = time.monotonic() + seconds if seconds else None

    def _check_time(self) -> None:
        if self._stop and time.monotonic() > self._stop:
            raise PageError("This check was taking too long, so we skipped some pages.")

    def _html(self, url: str) -> tuple[str, str]:
        self._check_time()
        if not _allowed(url, self._robots):
            raise PageError(f"{site_name(url)} asks tools like this not to read the page.")
        return _get(url)

    def live(self, url: str) -> Page:
        final, html = self._html(url)
        lines = to_lines(html)
        _check_readable(lines, site_name(url))
        return Page(clean_url(final), date.today(), lines)

    def site(self, address: str, want_claims: bool = False) -> tuple[list[Page], list[str]]:
        """Read the page given or, for a bare site name, its most useful pages."""
        url = clean_url(address)
        if urlsplit(url).path != "/":
            return [self.live(url)], []

        final, html = self._html(url)
        home = clean_url(final)
        pages, problems = [], []
        lines = to_lines(html)
        try:
            _check_readable(lines, site_name(home))
            pages.append(Page(home, date.today(), lines))
        except PageError as e:
            problems.append(str(e))
        for link in useful_links(home, html, want_claims):
            if len(pages) == MAX_PAGES:
                break
            try:
                page = self.live(link)
            except PageError as e:
                problems.append(str(e))
                continue
            if page.url not in [p.url for p in pages]:
                pages.append(page)
        if not pages:
            raise PageError(problems[0])
        return pages, problems

    def archived(self, url: str, months_ago: int) -> Page:
        """The Internet Archive's readable copy closest to that date."""
        self._check_time()
        target = datetime.now() - timedelta(days=30 * months_ago)
        spread = timedelta(days=HISTORY_SPREAD)
        query = urlencode(
            {
                "url": url,
                "output": "json",
                "fl": "timestamp",
                "filter": "statuscode:200",
                "collapse": "timestamp:8",
                "from": f"{target - spread:%Y%m%d}",
                "to": f"{target + spread:%Y%m%d}",
            }
        )
        _, body = _get(f"https://{ARCHIVE_HOST}/cdx/search/cdx?{query}")
        try:
            rows = json.loads(body or "[]")[1:]
        except ValueError as e:
            raise PageError("The Internet Archive gave an unusual answer.") from e
        stamps = [datetime.strptime(row[0], "%Y%m%d%H%M%S") for row in rows]
        stamps.sort(key=lambda s: abs(s - target))
        if not stamps:
            raise PageError(f"There's no old copy of {url}.")
        reason = ""
        for stamp in stamps[:3]:
            self._check_time()
            try:
                _, html = _get(
                    f"https://{ARCHIVE_HOST}/web/{stamp:%Y%m%d%H%M%S}/{url}"
                )
                lines = to_lines(html)
                _check_readable(lines, f"{site_name(url)} from {stamp:%B %Y}")
                return Page(url, stamp.date(), lines, "archive")
            except PageError as e:
                reason = str(e)
        raise PageError(f"We couldn't get an old copy of {url}. {reason}")


def useful_links(home: str, html: str, want_claims: bool) -> list[str]:
    """Links on the same site that look like pricing, features or comparison pages."""
    words = (("pricing", *CLAIM_WORDS, "features") if want_claims else PAGE_WORDS)
    host = site_name(home)
    best: dict[str, str] = {}
    for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        try:
            url = clean_url(urljoin(home, a["href"]))
        except (PageError, ValueError):
            continue
        path = urlsplit(url).path.lower().rstrip("/")
        if site_name(url) != host or path.count("/") > 3 or "/blog" in path:
            continue
        for word in words:
            # "/features" is an overview; "/features/one-small-thing" is not.
            broad = word in ("features", "product", "plans")
            if path == f"/{word}" if broad else word in path:
                # Keep the shortest match, which is usually the main page.
                if word not in best or len(url) < len(best[word]):
                    best[word] = url
                break
    if "pricing" not in best and "plans" not in best:
        best["pricing"] = urljoin(home, "/pricing")
    return list(dict.fromkeys(best[w] for w in words if w in best))

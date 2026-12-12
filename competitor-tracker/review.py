"""The review screen: judge one risky line at a time and end with a fix list."""

import re
from html import escape

import streamlit as st

import store
from claims import topics
from fetch import site_name
from hosting import is_private
from report_text import PRICE_NOTE, ai_prompt, fix_list
from schema import Claim, Evidence, Report

state = st.session_state

QUESTION = {
    "price": "Is what you say about price still right?",
    "only": "Are you still the only one?",
    "rival": "Is this still true about them?",
}
# choice: (button label, icon, how it reads in the summary)
CHOICES = {
    "ok": ("Still true", ":material/check:", "still true"),
    "fix": ("Needs fixing", ":material/edit:", "to fix"),
    "unsure": ("Not sure", ":material/help:", "not sure"),
}
_WORD = re.compile(r"single sign[- ]on|[$€£₹]\s?\d[\d.,]*k?|[\w'’-]+", re.I)

STYLE = """
<style>
.stMainBlockContainer { max-width: 1040px; padding-top: 3.5rem; }
.windows { display: flex; flex-direction: column; gap: 14px; }
.window { border: 1px solid #cfdad5; border-radius: 12px; overflow: hidden; background: #fff;
  box-shadow: 0 6px 18px rgba(27, 60, 50, .08); animation: rise .28s ease-out; }
.window .bar { display: flex; align-items: center; gap: 10px; padding: 9px 14px;
  background: #e8efec; font-size: 14px; color: #3d4f49; }
.window .dots { width: 34px; height: 8px; flex: none; background:
  radial-gradient(circle at 4px 4px, #a9bbb4 4px, transparent 4.5px) 0 0 / 13px 8px; }
.window .who { margin-left: auto; font-weight: 600; white-space: nowrap; }
.window .address { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.window .address a { color: inherit; }
.window .body { padding: 20px 22px; }
.window.mine { border-color: #1f5c4d; }
.window.mine .bar { background: #1f5c4d; color: #fff; }
.window.mine .dots { background: radial-gradient(circle at 4px 4px, #8fb8ab 4px,
  transparent 4.5px) 0 0 / 13px 8px; }
.window.mine .body { font-size: 27px; line-height: 1.3; font-weight: 650;
  letter-spacing: -.01em; padding: 26px 24px 30px; text-wrap: balance; }
.window.mine .body.long { font-size: 20px; }
.window p { margin: 0; font-size: 17px; line-height: 1.5; }
.window p + p { margin-top: 12px; padding-top: 12px; border-top: 1px solid #e3eae7; }
.window mark { background: #ffe27a; color: inherit; border-radius: 3px; padding: 0 3px;
  box-decoration-break: clone; -webkit-box-decoration-break: clone; }
.new { display: inline-block; margin-left: 6px; padding: 0 8px; border-radius: 99px;
  background: #b8401f; color: #fff; font-size: 13px; font-weight: 600; }
.track { height: 8px; border-radius: 99px; background: #e1e9e6; overflow: hidden; }
.track div { height: 100%; border-radius: 99px; background: #1f5c4d; transition: width .3s; }
.tally { display: flex; flex-wrap: wrap; gap: 12px; }
.tally div { flex: 1 1 130px; padding: 14px 18px; border-radius: 12px; background: #f0f5f2; }
.tally div.fix { background: #fbe9e3; }
.tally b { display: block; font-size: 32px; line-height: 1.1; }
.swap { border-left: 4px solid #b8401f; padding: 2px 0 2px 16px; font-size: 17px; }
.swap s { color: #5d6b66; }
.swap strong { display: block; margin-top: 4px; font-size: 19px; }
.st-key-choose { gap: 10px; }
.st-key-choose button { min-height: 50px; }
.st-key-choose button p { font-size: 17px; font-weight: 600; }
.st-key-hero { padding: 12px 0 20px; }
.st-key-hero h1 { font-size: 40px; line-height: 1.12; letter-spacing: -.02em;
  text-wrap: balance; }
.st-key-hero [data-testid="stMarkdownContainer"] p { font-size: 18px; line-height: 1.55; }
.st-key-hero .stButton button p { font-size: 16px; font-weight: 600; }
.picture .window + .window { margin: -14px 0 0 36px; position: relative;
  animation-delay: .12s; animation-fill-mode: backwards; }
.picture .window.mine .body { font-size: 22px; padding: 18px 20px 30px; }
.picture .window .body { padding: 16px 20px 18px; }
.st-key-form { background: #f0f5f2; border-radius: 16px; padding: 24px 28px 28px; }
.st-key-form button[kind="tertiary"] p { text-decoration: underline;
  text-underline-offset: 3px; color: #1f5c4d; font-weight: 600; }
.st-key-form input, .st-key-form textarea, .st-key-form [data-testid="stExpander"] details
  { background: #fff; }
.st-key-form [data-baseweb="input"], .st-key-form [data-baseweb="textarea"],
  .st-key-form [data-baseweb="base-input"] { background: #fff; }
@keyframes rise { from { opacity: 0; transform: translateY(8px); } }
@media (prefers-reduced-motion: reduce) {
  .window { animation: none; } .track div { transition: none; } }
/* On a phone, show their words first so the buttons come after everything to read. */
@media (max-width: 640px) { .window.mine .body { font-size: 22px; }
  .st-key-hero h1 { font-size: 32px; } .st-key-form { padding: 18px 16px 20px; }
  .picture .window + .window { margin-left: 16px; }
  .st-key-pair [data-testid="stColumn"]:has(.windows) { order: -1; } }
</style>
"""


# ---------- What the user has decided ----------


def reset() -> None:
    state.review = {"at": 0, "choices": {}, "wording": {}}


def _go(n: int) -> None:
    state.review["at"] = n


def _next(total: int) -> None:
    """Go to the next line without an answer, or to the fix list when all are answered."""
    at, choices = state.review["at"], state.review["choices"]
    order = [*range(at + 1, total), *range(at)]
    _go(next((n for n in order if n not in choices), total))


def _choose(n: int, choice: str, total: int, quote: str) -> None:
    state.review["choices"][n] = choice
    if is_private() and not state.get("example"):
        store.log_decision(quote, choice)
    if choice != "fix":  # A line to fix stays open, so new wording can be typed.
        _next(total)


def _keep_wording(n: int) -> None:
    state.review["wording"][n] = state[f"wording{n}"].strip()


# ---------- Drawing ----------


def _mark(text: str, shared: set[str], prices: bool = False) -> str:
    """Escape the text and highlight the words both sides have in common."""
    out, end = [], 0
    for m in _WORD.finditer(text):
        hit = topics(m[0]) & shared or (prices and m[0][0] in "$€£₹")
        out.append(escape(text[end:m.start()]))
        out.append(f"<mark>{escape(m[0])}</mark>" if hit else escape(m[0]))
        end = m.end()
    return "".join(out) + escape(text[end:])


def _window(who: str, url: str, body: str, kind: str = "", long: bool = False) -> str:
    label = escape(re.sub(r"^https?://(www\.)?", "", url).rstrip("/"))
    if url.startswith("http"):
        label = f'<a href="{escape(url)}" target="_blank" rel="noopener">{label}</a>'
    return (
        f'<div class="window {kind}"><div class="bar"><span class="dots"></span>'
        f'<span class="address">{label}</span><span class="who">{who}</span></div>'
        f'<div class="body{" long" if long else ""}">{body}</div></div>'
    )


def picture() -> str:
    """A small example for the start page, using lines from the finished example."""
    shared = {"note", "meeting"}
    mine = _mark("The only booking tool that writes your meeting notes for you", shared)
    theirs = _mark("Actionable recaps for every meeting", shared)
    return (
        '<div class="picture">'
        + _window("You", "Tidyslot (made up)", mine, "mine")
        + _window("Them, now", "https://calendly.com", f"<p>{theirs}</p>")
        + "</div>"
    )


def _show_line(claim: Claim, n: int, total: int) -> None:
    """Your line and the question on the left, what competitors say on the right."""
    prices = claim.reason == "price"
    sites = {t for e in claim.evidence for t in topics(site_name(e.url).split(".")[0])}
    mine = topics(claim.my_quote) - sites
    theirs = {t for e in claim.evidence for t in topics(e.quote)}
    shared = set() if prices else mine & theirs

    by_page: dict[str, list[Evidence]] = {}
    for e in claim.evidence:
        by_page.setdefault(e.url, []).append(e)
    windows = []
    for url, group in by_page.items():
        body = "".join(
            f"<p>{_mark(e.quote, shared, prices)}"
            f"{'<span class=new>New</span>' if e.new else ''}</p>"
            for e in group
        )
        windows.append(_window("Them, now", url, body))

    with st.container(key="pair"):
        left, right = st.columns(2, gap="medium")
    left.html(
        _window("You", claim.my_url, _mark(claim.my_quote, shared, prices), "mine",
                long=len(claim.my_quote) > 110)
    )
    right.html(f'<div class="windows">{"".join(windows)}</div>')
    if prices:
        right.caption(PRICE_NOTE)
    with left:
        _ask(claim, n, total)


def _show_steps(total: int) -> None:
    review = state.review
    done = len(review["choices"])
    st.html(
        f'<div class="track" role="progressbar" aria-label="Claims checked" aria-valuemin="0" '
        f'aria-valuemax="{total}" aria-valuenow="{done}">'
        f'<div style="width:{100 * done / total:.0f}%"></div></div>'
    )
    with st.container(horizontal=True, key="steps"):
        for n in range(total):
            choice = review["choices"].get(n)
            st.button(
                f"Claim {n + 1}",
                key=f"step{n}",
                icon=CHOICES[choice][1] if choice else None,
                type="primary" if review["at"] == n else "secondary",
                on_click=_go,
                args=(n,),
            )
        st.button(
            "Fix list",
            key="step_end",
            type="primary" if review["at"] == total else "secondary",
            on_click=_go,
            args=(total,),
        )


def _ask(claim: Claim, n: int, total: int) -> None:
    choice = state.review["choices"].get(n)
    st.subheader(QUESTION[claim.reason], anchor=False)
    with st.container(key="choose"):
        for name, (label, icon, _) in CHOICES.items():
            st.button(
                label,
                key=f"{name}{n}",
                icon=icon,
                type="primary" if choice == name else "secondary",
                width="stretch",
                on_click=_choose,
                args=(n, name, total, claim.my_quote),
            )
    if choice == "fix":
        st.text_area(
            "What should it say instead? You can leave this empty for now.",
            key=f"wording{n}",
            value=state.review["wording"].get(n, ""),
            placeholder=claim.my_quote,
            height=80,
            on_change=_keep_wording,
            args=(n,),
        )
        st.button(
            "Save and go on", type="primary", width="stretch", on_click=_next, args=(total,)
        )


def _show_fix_list(claims: list[Claim]) -> None:
    review = state.review
    choices = review["choices"]
    left = len(claims) - len(choices)
    if left:
        st.subheader(f"{left} still to check", anchor=False)
    else:
        st.subheader("All checked", anchor=False)
    counts = {c: list(choices.values()).count(c) for c in CHOICES}
    st.html(
        '<div class="tally">'
        + "".join(
            f'<div class="{c if n else ""}"><b>{n}</b>{CHOICES[c][2]}</div>'
            for c, n in counts.items()
        )
        + "</div>"
    )

    fixes = [(claims[n], review["wording"].get(n, "")) for n in sorted(choices)
             if choices[n] == "fix"]
    if fixes:
        for claim, wording in fixes:
            new = escape(wording) if wording else "No new wording yet"
            st.html(f'<div class="swap"><s>{escape(claim.my_quote)}</s>'
                    f"<strong>{new}</strong></div>")
        with st.expander("Copy the fix list"):
            st.code(fix_list(fixes), language=None, wrap_lines=True)
        st.caption("Copy it before you leave. Your answers aren't saved.")
    elif choices:
        st.markdown("Nothing to fix so far.")

    # Help with lines that have no wording yet, and with the ones the user wasn't sure of.
    need_help = [
        claims[n] for n in sorted(choices)
        if choices[n] == "unsure" or (choices[n] == "fix" and not review["wording"].get(n))
    ]
    if need_help:
        with st.expander("Get help with the wording, for free", expanded=not left):
            st.markdown(
                "Copy this into any free AI chat, such as claude.ai. Check its answer before "
                "you use it."
            )
            st.code(ai_prompt(need_help), language=None, wrap_lines=True)


def show(report: Report) -> None:
    claims = report.to_check()
    if "review" not in state:
        reset()
    total = len(claims)
    _show_steps(total)
    at = min(state.review["at"], total)
    if at == total:
        _show_fix_list(claims)
    else:
        _show_line(claims[at], at, total)

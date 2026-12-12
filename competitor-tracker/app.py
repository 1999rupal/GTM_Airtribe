"""The Streamlit page."""

import re
from contextlib import nullcontext
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv
from pydantic import ValidationError

load_dotenv()

import agent  # noqa: E402  (reads CLAUDE_MODEL from the environment)
import hosting  # noqa: E402
import review  # noqa: E402
import store  # noqa: E402
import tracker  # noqa: E402
from fetch import PageError, Reader, site_name  # noqa: E402
from report_text import to_text  # noqa: E402
from schema import Change, Fix, RawDiff, Report, nice_date  # noqa: E402

EXAMPLE = Path(__file__).parent / "samples" / "example_report.json"
SIX_MONTHS = "6 months ago"
LAST_CHECK = "My last check"
RAW_LINES = 25

st.set_page_config(page_title="Catch outdated claims", layout="centered")
state = st.session_state


def md(text: str) -> str:
    """Show text as written, so '$40' or '*' is not treated as formatting."""
    return re.sub(r"([\\`*_\[\]<>$~#|:])", r"\\\1", text).replace("\n", " ")


def link(url: str) -> str:
    return f"[{md(site_name(url))}]({url})" if url.startswith("http") else md(url)


# ---------- Actions ----------


def show_example() -> None:
    state.report = EXAMPLE.read_text(encoding="utf-8")
    state.example = True
    review.reset()


def use_made_up() -> None:
    state.my_site = tracker.MADE_UP
    state.rivals = "calendly.com\ncal.com"


def start_over() -> None:
    state.pop("report", None)
    state.example = False


def vote(key: str, finding: str) -> None:
    if state.get(key) is not None:
        store.log_feedback(finding, bool(state[key]))


# ---------- Start screen ----------


def ask_about_ai() -> bool:
    """Only on your own computer: a public site must not spend its owner's credit."""
    with st.expander("Optional: use paid AI"):
        use_ai = st.checkbox("Have Claude judge each claim and write new wording")
        st.caption(
            "Not needed. The normal check is free. This uses the Claude API, and we "
            "guess it costs $0.30 to $0.60 a check."
        )
        if use_ai and not agent.has_credentials():
            state.api_key = st.text_input(
                "Claude API key",
                type="password",
                value=state.get("api_key", ""),
                help="Kept only while this tab is open.",
            ).strip()
    return use_ai


def show_start() -> None:
    private = hosting.is_private()
    st.html(review.STYLE)
    with st.container(key="hero"):
        words, picture = st.columns([1, 1], gap="large", vertical_alignment="center")
    with words:
        st.title(
            "Catch outdated claims on your website before your customers do", anchor=False
        )
        st.markdown(
            "You say you're the cheapest, or the only one. Then a competitor changes their "
            "price or adds a feature. We compare your website with theirs and show you which "
            "claims to check. It's free."
        )
        st.button(
            "Show me an example",
            icon=":material/play_arrow:",
            on_click=show_example,
        )
    picture.html(review.picture())

    saved = (store.load_watchlist() if private else None) or {}
    if "my_site" not in state:
        state.my_site = saved.get("my_site", "")
    if "rivals" not in state:
        state.rivals = "\n".join(saved.get("competitors", []))

    with st.container(key="form"):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader("Check a website", anchor=False)
            st.button("Fill in a made-up company", on_click=use_made_up, type="tertiary")
        left, right = st.columns(2, gap="large")
        my_site = left.text_input("Your website", key="my_site", placeholder="yourcompany.com")
        since = SIX_MONTHS
        if private:
            since = left.radio(
                "Compare their pages with",
                [SIX_MONTHS, LAST_CHECK],
                horizontal=True,
                help="Use 6 months ago for a first look. Use your last check each week. If "
                "there is no last check, we use 6 months ago.",
            )
        else:
            left.caption("We compare their pages today with a copy from about 6 months ago.")
        rivals = right.text_area(
            f"Competitors' websites (one per line, up to {tracker.MAX_COMPETITORS})",
            key="rivals",
            height=124,
            placeholder="competitor.com\nanother.com",
        )
        use_ai = private and ask_about_ai()
        if not private:
            st.caption("We only read public pages. We don't save your website or your answers.")

        if st.button("Check now", type="primary", width="stretch"):
            key = state.get("api_key")
            try:
                mine, names = tracker.check_names(my_site, rivals.splitlines())
                mine_so_far = state.setdefault("checks", [])
                limit = nullcontext() if private else hosting.limits().check(mine_so_far)
                with limit, st.status("Starting. This can take a minute or two.") as status:
                    client = None
                    if use_ai:
                        if not key and not agent.has_credentials():
                            raise agent.AgentError("Add a Claude API key, or untick paid AI.")
                        client = agent.make_client(key)
                    report = tracker.run(
                        mine,
                        names,
                        client,
                        since_last=since == LAST_CHECK,
                        tell=lambda text: status.update(label=text),
                        reader=None if private else Reader(hosting.SECONDS),
                        keep=private,
                    )
                state.report = report.model_dump_json()
                if private:
                    store.save_watchlist(mine, names)
                state.example = False
                review.reset()
            except (PageError, agent.AgentError) as e:
                st.error(str(e))
            else:
                st.rerun()


# ---------- Report ----------


def useful(finding: str, key: str) -> None:
    if hosting.is_private() and not state.get("example"):
        st.feedback("thumbs", key=key, on_change=vote, args=(key, finding))


def show_fix(fix: Fix, n: int) -> None:
    colour = {"No longer true": "red", "Weaker now": "orange"}.get(fix.status, "gray")
    with st.container(border=True):
        st.markdown(f":{colour}-badge[{fix.status}]")
        st.markdown(f"**Your site says:** “{md(fix.my_quote)}”")
        st.markdown(f"**But {link(fix.their_url)} says:** “{md(fix.their_quote)}”")
        st.markdown(md(fix.why))
        st.markdown("**Try this instead:**")
        st.code(fix.suggestion, language=None, wrap_lines=True)
        if fix.check_numbers:
            st.caption(
                "Check these numbers. They aren't on your page or in the quote: "
                + md(", ".join(fix.check_numbers))
            )
        useful(f"fix: {fix.my_quote}", f"fix{n}")


def show_claims(report: Report) -> None:
    found = report.to_check()
    if found:
        review.show(report)
    elif report.my_site_read and report.rivals_read and not report.claims:
        st.markdown(
            "We looked for claims like “the cheapest”, “the only one” or “unlike Calendly”. "
            "A risky claim worded another way could be missed."
        )
    st.divider()
    rest = [c for c in report.claims if not c.evidence]
    if rest:
        with st.expander(f"Also check by hand ({len(rest)})", expanded=not found):
            st.caption("Competitors' pages say nothing we could match to these.")
            st.markdown("\n".join(f"- “{md(c.my_quote)}”" for c in rest))


def show_change(change: Change, n: int) -> None:
    with st.container(border=True):
        st.markdown(f"**{md(change.title)}**")
        before = f"“{md(change.old_quote)}”" if change.old_quote else "Not on this page"
        after = f"“{md(change.new_quote)}”" if change.new_quote else "No longer on this page"
        left, right = st.columns(2)
        left.caption(f"Before ({nice_date(change.old_date)})")
        left.markdown(before)
        right.caption(f"Now ({nice_date(change.new_date)})")
        right.markdown(after)
        st.markdown(f"{md(change.why)} See {link(change.url)}.")
        if change.unsure:
            st.caption("Check this by hand. One copy of the page was incomplete.")
        useful(f"change: {change.title}", f"change{n}")


def show_lines(lines: list[str]) -> None:
    st.markdown("\n".join(f"- {md(line)}" for line in lines[:RAW_LINES]) or "Nothing.")
    if len(lines) > RAW_LINES:
        st.caption(f"And {len(lines) - RAW_LINES} more.")


def show_raw(diff: RawDiff) -> None:
    title = f"{diff.url}: {len(diff.added)} new pieces of text, {len(diff.removed)} gone"
    if diff.partial:
        title += " (one copy looks incomplete)"
    with st.expander(md(title)):
        if diff.partial:
            st.caption(
                "One copy is much shorter than the other. Text may look new or gone only "
                "because part of the page was missing."
            )
        st.markdown(f"**New since {nice_date(diff.old_date)}**")
        show_lines(diff.added)
        st.markdown(f"**No longer there on {nice_date(diff.new_date)}**")
        show_lines(diff.removed)


def show_report(report: Report) -> None:
    st.html(review.STYLE)
    st.button("New check", icon=":material/arrow_back:", on_click=start_over)
    if state.get("example"):
        st.caption(
            "Example. Tidyslot is made up. Calendly and Cal.com are real, and these are their "
            f"words on {nice_date(report.day)}."
        )
    st.header(report.headline(), anchor=False)

    if report.ai_problem:
        st.error(f"The paid AI didn't work, so this is the free check. {report.ai_problem}")
    if not report.explained:
        show_claims(report)

    if report.explained and report.my_site_read:
        if report.fixes:
            st.markdown("Check each one before you change your site.")
            for n, fix in enumerate(report.fixes):
                show_fix(fix, n)
        else:
            st.markdown("We found no claims that your competitors' pages contradict.")

    if report.explained:
        st.header("What your competitors changed", anchor=False)
        if report.changes:
            for n, change in enumerate(report.changes):
                show_change(change, n)
        elif report.compared:
            st.markdown("Nothing important.")
        else:
            st.markdown("We had no older copies to compare with this time.")

    if report.problems:
        st.subheader("What we couldn't read", anchor=False)
        st.markdown("\n".join(f"- {md(p)}" for p in report.problems))

    if report.raw:
        st.subheader("Everything that changed", anchor=False)
        st.caption("Many of these are small rewording. Menus and footers are left out.")
        for diff in report.raw:
            show_raw(diff)

    with st.expander("Which pages we read"):
        st.markdown("\n".join(f"- {md(line)}" for line in report.read) or "None.")
        if report.rejected:
            st.caption(
                f"We dropped {report.rejected} AI findings because their quotes didn't "
                "match the pages."
            )
    with st.expander("Copy the report"):
        st.code(to_text(report), language=None, wrap_lines=True)


def open_report() -> Report | None:
    """The report is kept as text, so one made before an app update can't break the page."""
    try:
        return Report.model_validate_json(state.get("report") or "")
    except ValidationError:
        start_over()
        return None


if report := open_report():
    show_report(report)
else:
    show_start()

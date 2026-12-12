"""Call Notes to CRM and follow-up: the Streamlit page."""

import json
import re
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

import agent  # noqa: E402  (reads CLAUDE_MODEL from the environment)
from checks import (  # noqa: E402
    Transcript,
    checked_status,
    compare_stage,
    unsupported_figures,
)
from export import apply_edits, crm_rows, to_json, to_text  # noqa: E402
from schema import STAGES, CallAnalysis, EmailDraft, EmailReview  # noqa: E402

SAMPLES = Path(__file__).parent / "samples"
NOT_SURE = "Not sure"
QUESTIONS_SHOWN = 3
STAGE_MEANING = {
    "Prospecting": "They haven't confirmed they have a problem worth solving.",
    "Discovery": "You're still finding out who decides, what they can spend and how they buy.",
    "Evaluation": "They're comparing options against clear requirements.",
    "Proposal": "The person with the budget is involved and looking at your price.",
    "Negotiation": "They've picked you and you're agreeing terms.",
    "Closed Won": "They've said yes.",
    "Closed Lost": "They've said no.",
}

st.set_page_config(page_title="Call to CRM", page_icon=":material/call:", layout="centered")
state = st.session_state


def md(text: str) -> str:
    """Show text as written, so '$40' or '*' is not treated as formatting."""
    return re.sub(r"([\\`*_\[\]<>$~#|])", r"\\\1", text).replace("\n", " ")


def quote_line(quote: str, transcript: Transcript) -> str:
    if not quote:
        return ""
    match = transcript.locate(quote)
    where = f"line {match.line}" if match.found else "not found in the notes"
    return f"“{md(quote)}” ({where})"


# ---------- Actions ----------


def load_sample() -> None:
    state.notes = (SAMPLES / "transcript.txt").read_text(encoding="utf-8")
    state.company = "Harlow Freight"
    state.contact = "Dan Okafor"
    state.stage = "Negotiation"


def store_result(notes: str, analysis: CallAnalysis, stage: str, saved: bool) -> None:
    state.result = {
        "notes": notes,
        "analysis": analysis,
        "stage": None if stage == NOT_SURE else stage,
        "saved": saved,
        "id": state.get("result", {}).get("id", 0) + 1,
    }
    for key in ("draft", "review", "reviewed_text", "approved_text", "email_error"):
        state.pop(key, None)
    state.ignored = set()


def store_draft(draft: EmailDraft) -> None:
    state.draft = draft
    state.email_subject = draft.subject
    state.email_body = draft.body


def store_review(review: EmailReview) -> None:
    state.review = review
    state.reviewed_text = (state.email_subject, state.email_body)
    state.ignored = set()
    # Issues whose excerpt is not in the email stay open until the rep dismisses them.
    text = "\n".join(state.reviewed_text)
    state.unplaced = {
        i
        for i, issue in enumerate(review.issues)
        if not issue.excerpt or issue.excerpt not in text
    }


def load_example() -> None:
    load_sample()
    data = json.loads((SAMPLES / "example_result.json").read_text(encoding="utf-8"))
    analysis = CallAnalysis.model_validate(data["analysis"])
    store_result(state.notes, analysis, state.stage, saved=True)
    store_draft(EmailDraft.model_validate(data["email"]))
    store_review(EmailReview.model_validate(data["review"]))


def write_email(client, status) -> None:
    """Draft and check the email. A failure here keeps the analysis."""
    result = state.result
    state.pop("email_error", None)
    try:
        status.update(label="Drafting the follow-up email")
        store_draft(agent.draft_email(client, result["notes"], result["analysis"]))
        status.update(label="Checking the email for risky claims")
        store_review(
            agent.review_email(
                client, result["notes"], state.email_subject, state.email_body
            )
        )
    except agent.AgentError as e:
        state.email_error = str(e)


def apply_fix(excerpt: str, replacement: str) -> None:
    state.email_subject = state.email_subject.replace(excerpt, replacement)
    state.email_body = state.email_body.replace(excerpt, replacement)


def ignore_issue(index: int) -> None:
    state.ignored = state.ignored | {index}


def start_over() -> None:
    for key in ("result", "draft", "review", "approved_text", "email_error",
                "notes", "company", "contact", "stage"):
        state.pop(key, None)


def approve() -> None:
    state.approved_text = (state.email_subject, state.email_body)


# ---------- Start screen ----------


def show_start() -> None:
    st.title("Just finished a sales call?", anchor=False)
    st.markdown(
        "Paste your notes. You'll get an honest view of the deal, your to-do list, "
        "a follow-up email and the fields for your CRM."
    )
    with st.container(border=True):
        st.markdown("**First time?** Look at a finished example. It takes one click.")
        left, right = st.columns(2)
        left.button("Show me an example", on_click=load_example, width="stretch")
        right.button("Fill in a sample call", on_click=load_sample, width="stretch")

    notes = st.text_area(
        "Your call notes or transcript",
        key="notes",
        height=260,
        placeholder="Messy is fine. Paste rough notes or the whole transcript.",
    )
    stage = st.selectbox(
        "What stage do you think this deal is at?",
        [NOT_SURE, *STAGES],
        key="stage",
        help="We compare this with what was actually said on the call.",
    )
    with st.expander("Add company and contact (optional)"):
        company = st.text_input("Company", key="company")
        contact = st.text_input("Main contact", key="contact")

    # Ask for a key only once there is something to read.
    if notes.strip() and not agent.has_credentials():
        state.api_key = st.text_input(
            "Claude API key",
            type="password",
            value=state.get("api_key", ""),
            help="Needed to read your own calls. Kept only while this tab is open.",
        ).strip()
        st.caption(
            "The AI needs this to read your call. Get one at "
            "[platform.claude.com](https://platform.claude.com/keys/api-keys)."
        )

    if st.button("Read my call", type="primary", width="stretch"):
        try:
            agent.check_input(notes)
            with st.status("Reading your call. This can take a minute.") as status:
                client = agent.make_client(state.get("api_key"))
                analysis = agent.analyze_call(client, notes, company, contact)
                store_result(notes, analysis, stage, saved=False)
                write_email(client, status)
        except agent.AgentError as e:
            st.error(str(e))
        else:
            st.rerun()



# ---------- Results ----------


def show_verdict(result: dict, transcript: Transcript) -> None:
    analysis: CallAnalysis = result["analysis"]
    chosen, evidence = result["stage"], analysis.stage.evidence_stage
    title, compare = {
        "ahead": (
            "This deal isn't as far along as you think",
            f"You said **{chosen}**. What was said on the call only supports "
            f"**{evidence}**.",
        ),
        "behind": (
            "This deal is further along than you think",
            f"You said **{chosen}**. What was said on the call supports **{evidence}**.",
        ),
        "conflict": (
            "This deal may not be where you think",
            f"You said **{chosen}**. The call points to **{evidence}**.",
        ),
        "match": (
            "You've read this deal right",
            f"You said **{chosen}**, and the call supports it.",
        ),
        "unset": (f"This deal is at {evidence}", ""),
    }[compare_stage(chosen, evidence)]

    st.header(title, anchor=False)
    st.markdown(f"{compare} {STAGE_MEANING[evidence]}".strip())
    st.info(md(analysis.stage.headline))

    with st.expander("Why do you say that?"):
        st.markdown("\n".join(f"- {md(r)}" for r in analysis.stage.reasons))
        if analysis.stage.false_positives:
            st.markdown("**These sounded good, but be careful**")
            for fp in analysis.stage.false_positives:
                st.markdown(
                    f"- {quote_line(fp.quote, transcript)}  \n"
                    f"  It probably means: {md(fp.likely_means)}"
                )


def promise_line(c) -> str:
    due = f"**(due: {md(c.due)})**" if c.due else ":orange-badge[No date]"
    return f"- {md(c.task)} {due}"


def show_next(analysis: CallAnalysis, transcript: Transcript) -> None:
    st.header("1. What to do next", anchor=False)
    ours = [c for c in analysis.commitments if c.owner_side == "us"]
    theirs = [c for c in analysis.commitments if c.owner_side == "them"]

    st.markdown("**You promised to**")
    st.markdown("\n".join(map(promise_line, ours)) or "Nothing this time.")
    if theirs:
        st.markdown("**They promised to**")
        st.markdown("\n".join(map(promise_line, theirs)))

    order = {"missing": 0, "partial": 1, "covered": 2}
    gaps = [(checked_status(g, transcript), g) for g in analysis.gaps]
    gaps = sorted((p for p in gaps if p[1].question), key=lambda p: order[p[0]])
    if gaps:
        st.markdown("**Ask these on your next call**")

    def ask(gap) -> None:
        with st.container(border=True):
            st.markdown(f"“{md(gap.question)}”")
            st.caption(f"Why: {md(gap.finding)}")

    for _, gap in gaps[:QUESTIONS_SHOWN]:
        ask(gap)
    if len(gaps) > QUESTIONS_SHOWN:
        with st.expander(f"{len(gaps) - QUESTIONS_SHOWN} more questions"):
            for _, gap in gaps[QUESTIONS_SHOWN:]:
                ask(gap)

    if analysis.suggested_actions or analysis.commitments:
        with st.expander("More ideas, and proof of each promise"):
            if analysis.suggested_actions:
                st.markdown("**Nobody promised these, but they would help**")
                st.markdown("\n".join(f"- {md(a)}" for a in analysis.suggested_actions))
            if analysis.commitments:
                st.markdown("**Who promised what**")
            for c in analysis.commitments:
                st.markdown(f"- {md(c.owner)}: {quote_line(c.quote, transcript)}")
                if c.is_vague:
                    st.caption(f"Make it clearer: {md(c.clarify)}")


def show_email(result: dict) -> None:
    st.header("2. Send your follow-up", anchor=False)
    api_key = state.get("api_key")
    if state.get("email_error"):
        st.error(state.email_error)
    if "draft" not in state:
        if st.button("Write the email again"):
            try:
                with st.status("Writing the follow-up email") as status:
                    write_email(agent.make_client(api_key), status)
            except agent.AgentError as e:
                state.email_error = str(e)
            st.rerun()
        return

    current = (state.email_subject, state.email_body)
    text = "\n".join(current)
    review: EmailReview | None = state.get("review")
    open_issues = [
        (i, issue)
        for i, issue in enumerate(review.issues if review else [])
        if i not in state.ignored and (i in state.unplaced or issue.excerpt in text)
    ]

    if open_issues:
        count = len(open_issues)
        st.markdown(
            "**Fix this before you send it**"
            if count == 1
            else f"**Fix these {count} things before you send it**"
        )
    for i, issue in open_issues:
        with st.container(border=True):
            st.markdown(f":red-badge[Risky] “{md(issue.excerpt)}”")
            st.markdown(md(issue.why))
            swap = md(issue.replacement) or "Remove this line."
            st.markdown(f"**Say this instead:** {swap}")
            fix, skip = st.columns(2)
            fix.button(
                "Fix it for me",
                key=f"fix{i}",
                type="primary",
                on_click=apply_fix,
                args=(issue.excerpt, issue.replacement),
                disabled=i in state.unplaced,
                help="Edit this one by hand." if i in state.unplaced else None,
                width="stretch",
            )
            skip.button(
                "Keep it",
                key=f"skip{i}",
                on_click=ignore_issue,
                args=(i,),
                width="stretch",
            )

    st.text_input("Subject", key="email_subject")
    st.text_area("Email (you can edit this)", key="email_body", height=400)

    figures = unsupported_figures(text, result["notes"])
    if figures:
        st.caption(
            "These numbers aren't in your notes, so check them: "
            + ", ".join(md(f) for f in figures)
        )
    if review is None or (not open_issues and current != state.reviewed_text):
        st.caption(
            "This email hasn't been checked for risky lines."
            if review is None
            else "You changed the email since it was last checked."
        )
        if st.button("Check it again"):
            try:
                with st.spinner("Checking the email"):
                    store_review(
                        agent.review_email(
                            agent.make_client(api_key), result["notes"], *current
                        )
                    )
            except agent.AgentError as e:
                st.error(str(e))
            else:
                state.pop("email_error", None)
                st.rerun()

    if state.get("approved_text") == current:
        st.success("Ready. Copy it into your email app. Nothing is sent from here.")
        st.code(f"Subject: {current[0]}\n\n{current[1]}", language=None, wrap_lines=True)
    else:
        st.button(
            "Looks good, let me copy it",
            type="primary",
            on_click=approve,
            disabled=bool(open_issues),
            width="stretch",
        )
        if open_issues:
            st.caption("Fix or keep each risky line first.")

    if state.draft.held_back:
        with st.expander("What we left out of the email, and why"):
            for h in state.draft.held_back:
                st.markdown(f"- **{md(h.item)}**: {md(h.reason)}")


def show_crm(result: dict, transcript: Transcript) -> None:
    analysis: CallAnalysis = result["analysis"]
    st.header("3. Update your CRM", anchor=False)
    st.markdown("Check each box and fix anything that's wrong. Empty a box to leave it out.")
    stage = st.selectbox(
        "Deal stage",
        STAGES,
        index=STAGES.index(analysis.stage.evidence_stage),
        key=f"final_stage{result['id']}",
    )
    rows = crm_rows(analysis, transcript)
    edited = []
    for field in dict.fromkeys(r["Field"] for r in rows):
        group = [r for r in rows if r["Field"] == field]
        value = "\n".join(r["Value"] for r in group if r["Include"])
        key = f"crm{result['id']}{field}"
        empty = "Not mentioned on the call"
        if field in ("Company", "Contact", "Budget", "Timeline"):
            text = st.text_input(field, value, key=key, placeholder=empty)
        else:
            text = st.text_area(
                field, value, key=key, placeholder=empty, height="content"
            )
        edited += apply_edits(field, text, group)
        for r in group:
            if r["Evidence"] == "No proof found":
                st.markdown(
                    f":red-badge[Left out] {md(r['Value'])}. "
                    "We couldn't find this in your notes."
                )
        guesses = [r["Value"] for r in group if r["Evidence"] == "AI's guess"]
        if guesses and len(group) == 1:
            st.caption("This is the AI's guess, so please check it.")
        elif guesses:
            st.caption("AI's guess, please check: " + md("; ".join(guesses)))
    with st.expander("Show what was said for each value"):
        for r in rows:
            if r["Quote"]:
                st.markdown(f"**{r['Field']}**: {md(r['Value'])}")
                st.caption(quote_line(r["Quote"], transcript))
    with st.expander("Copy everything as text", expanded=True):
        st.code(to_text(edited, stage, analysis), language=None, wrap_lines=True)
    st.download_button(
        "Download as JSON",
        to_json(edited, stage, analysis),
        file_name="crm_fields.json",
        mime="application/json",
    )


def main() -> None:
    if "result" not in state:
        show_start()
        return

    result = state.result
    transcript = Transcript(result["notes"])
    st.button("← New call", on_click=start_over)
    if result["saved"]:
        st.caption(
            "Example, written by hand. Maya sells route-planning software and has just "
            "had a call with Dan and Priya at a trucking company. Maya thinks the deal "
            "is nearly won. You're seeing what Maya would see."
        )
    with st.expander("See the call notes"):
        st.text(result["notes"])
    show_verdict(result, transcript)
    st.divider()
    show_next(result["analysis"], transcript)
    st.divider()
    show_email(result)
    st.divider()
    show_crm(result, transcript)


main()

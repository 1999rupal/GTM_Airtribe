import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import agent
from checks import Transcript, checked_status, compare_stage, unsupported_figures
from export import apply_edits, crm_rows, to_json, to_text
from schema import CallAnalysis, EmailDraft, EmailReview

NOTES = (ROOT / "samples/transcript.txt").read_text()
EXAMPLE = json.loads((ROOT / "samples/example_result.json").read_text())
FAKE_CLIENT = SimpleNamespace(api_key="test")
ANALYSIS = CallAnalysis.model_validate(EXAMPLE["analysis"])


def test_quote_matching():
    t = Transcript("Dan: We've got\nsomething like 40 thousand.\nMaya: Okay, great.")
    assert t.locate("we’ve got something like 40 thousand").found
    assert t.locate("something like 40 thousand").line == 2
    assert t.locate("We've got ... 40 thousand").found
    assert not t.locate("40 thousand ... We've got").found
    assert not t.locate("We have a 40 thousand budget").found
    assert not t.locate("okay").found
    assert not t.locate("").found


def test_every_example_quote_is_real():
    t = Transcript(NOTES)

    def walk(node):
        if isinstance(node, dict):
            if node.get("quote"):
                assert t.locate(node["quote"]).found, node["quote"]
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(EXAMPLE["analysis"])
    for issue in EXAMPLE["review"]["issues"]:
        assert issue["excerpt"] in EXAMPLE["email"]["body"]


def test_invented_value_is_flagged_and_not_exported():
    bad = ANALYSIS.model_copy(deep=True)
    bad.fields.budget.value = "90k approved"
    bad.fields.budget.quote = "We have 90k approved and ready"
    rows = crm_rows(bad, Transcript(NOTES))
    row = next(r for r in rows if r["Field"] == "Budget")
    assert row["Evidence"] == "No proof found" and not row["Include"]
    assert "90k" not in to_json(rows, "Discovery", bad)
    assert "90k" not in to_text(rows, "Discovery", bad)


def test_coverage_needs_a_real_quote():
    t = Transcript(NOTES)
    assert [checked_status(g, t) for g in ANALYSIS.gaps].count("covered") == 1
    bad = ANALYSIS.model_copy(deep=True)
    for gap in bad.gaps:
        gap.status, gap.quote = "covered", "words nobody said here"
    assert {checked_status(g, t) for g in bad.gaps} == {"partial"}


def test_stage_comparison():
    assert compare_stage("Negotiation", "Discovery") == "ahead"
    assert compare_stage("Discovery", "Proposal") == "behind"
    assert compare_stage("Discovery", "Discovery") == "match"
    assert compare_stage("Proposal", "Closed Lost") == "conflict"
    assert compare_stage(None, "Discovery") == "unset"


def test_unsupported_figures():
    notes = "about 40 thousand, 61 late, 20 percent"
    assert unsupported_figures("$40,000 and 40k, 61 and 20%", notes) == []
    assert unsupported_figures("we offer 35% off", notes) == ["35%"]


@pytest.mark.parametrize("text", ["", "too short", "x" * 1_000_001])
def test_bad_input(text):
    with pytest.raises(agent.AgentError):
        agent.check_input(text)


def click(at, label):
    next(b for b in at.button if b.label == label).click()
    return at.run()


def open_app():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception
    return at


def test_example_email_flow():
    at = click(open_app(), "Show me an example")
    assert not at.exception
    assert "isn't as far along" in at.header[0].value
    approve = next(b for b in at.button if b.label == "Looks good, let me copy it")
    assert approve.disabled
    click(at, "Fix it for me")
    assert "I'll confirm by Friday" in at.session_state.email_body
    click(at, "Looks good, let me copy it")
    assert not at.exception
    assert any("Ready" in s.value for s in at.success)


def test_process_call_with_fake_model(monkeypatch):
    monkeypatch.setattr(agent, "make_client", lambda key=None: FAKE_CLIENT)
    monkeypatch.setattr(agent, "analyze_call", lambda *a: ANALYSIS)
    monkeypatch.setattr(
        agent, "draft_email", lambda *a: EmailDraft.model_validate(EXAMPLE["email"])
    )
    monkeypatch.setattr(
        agent, "review_email", lambda *a: EmailReview.model_validate(EXAMPLE["review"])
    )
    at = click(click(open_app(), "Fill in a sample call"), "Read my call")
    assert not at.exception and not at.error
    assert len(at.header) == 4


def test_issue_that_cannot_be_placed_still_blocks_approval(monkeypatch):
    review = EmailReview.model_validate(EXAMPLE["review"])
    review.issues[0].excerpt = "words that are not in the email"
    monkeypatch.setattr(agent, "make_client", lambda key=None: FAKE_CLIENT)
    monkeypatch.setattr(agent, "analyze_call", lambda *a: ANALYSIS)
    monkeypatch.setattr(
        agent, "draft_email", lambda *a: EmailDraft.model_validate(EXAMPLE["email"])
    )
    monkeypatch.setattr(agent, "review_email", lambda *a: review)
    at = click(click(open_app(), "Fill in a sample call"), "Read my call")
    assert next(b for b in at.button if b.label == "Looks good, let me copy it").disabled
    click(at, "Keep it")
    assert not next(b for b in at.button if b.label == "Looks good, let me copy it").disabled


def test_email_failure_keeps_the_analysis(monkeypatch):
    def fail(*a):
        raise agent.AgentError("Rate limit reached.")

    monkeypatch.setattr(agent, "make_client", lambda key=None: FAKE_CLIENT)
    monkeypatch.setattr(agent, "analyze_call", lambda *a: ANALYSIS)
    monkeypatch.setattr(agent, "draft_email", fail)
    at = click(click(open_app(), "Fill in a sample call"), "Read my call")
    assert not at.exception
    assert at.error[0].value == "Rate limit reached."
    assert len(at.header) == 4


def test_missing_key_shows_a_message(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)
    at = click(click(open_app(), "Fill in a sample call"), "Read my call")
    assert not at.exception
    assert "No API key found" in at.error[0].value


def test_new_call_returns_to_an_empty_start_screen():
    at = click(click(open_app(), "Show me an example"), "← New call")
    assert not at.exception
    assert at.title[0].value == "Just finished a sales call?"
    assert at.text_area(key="notes").value == ""


def test_edited_values_lose_their_old_proof():
    rows = [r for r in crm_rows(ANALYSIS, Transcript(NOTES)) if r["Field"] == "Pain points"]
    out = apply_edits("Pain points", rows[0]["Value"] + "\n\nMy own words", rows)
    assert [r["Evidence"] for r in out] == ["Said on call", "Edited by rep"]
    assert out[1]["Quote"] == ""
    assert apply_edits("Pain points", "", rows) == []


def test_crm_edits_reach_the_copy_text():
    at = click(open_app(), "Show me an example")
    next(b for b in at.text_input if b.label == "Budget").set_value("55k approved").run()
    assert not at.exception
    assert "Budget: 55k approved" in at.code[-1].value

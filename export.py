"""Turns the analysis into rows the rep can edit, then into JSON or plain text."""

import json

from checks import Transcript, evidence_label
from schema import CallAnalysis


def crm_rows(analysis: CallAnalysis, transcript: Transcript) -> list[dict]:
    rows = []

    def add(field: str, value: str, basis: str, quote: str) -> None:
        label = evidence_label(basis, quote, transcript)
        rows.append(
            {
                "Include": label in ("Said on call", "AI's guess"),
                "Field": field,
                "Value": " ".join(value.split()) or "Not mentioned",
                "Evidence": label,
                "Quote": quote,
            }
        )

    f = analysis.fields
    for name, fact in (
        ("Company", f.company),
        ("Contact", f.contact),
        ("Budget", f.budget),
        ("Timeline", f.timeline),
    ):
        add(name, fact.value, fact.basis, fact.quote)
    add("Urgency", f"{f.urgency.level}: {f.urgency.reason}", "inferred", f.urgency.quote)
    for name, items in (
        ("Pain points", f.pain_points),
        ("Current tools", f.current_tools),
        ("Competitors", f.competitors),
    ):
        for item in items:
            add(name, item.value, item.basis, item.quote)
        if not items:
            add(name, "", "not_mentioned", "")
    for s in f.stakeholders:
        who = f"{s.name}, {s.title}" if s.title else s.name
        place = "" if s.on_call else ", not on the call"
        add("Stakeholders", f"{who} ({s.deal_role}{place})", s.basis, s.quote)
    if not f.stakeholders:
        add("Stakeholders", "", "not_mentioned", "")
    for o in f.objections:
        add("Objections", f"{o.value} ({o.handling.lower()})", o.basis, o.quote)
    if not f.objections:
        add("Objections", "", "not_mentioned", "")
    return rows


def apply_edits(field: str, text: str, original: list[dict]) -> list[dict]:
    """One row per line. Lines the rep changed lose their quote, as it may not fit."""
    known = {r["Value"]: r for r in original if r["Include"]}
    edited = []
    for line in filter(None, (part.strip() for part in text.splitlines())):
        new = {"Field": field, "Value": line, "Evidence": "Edited by rep", "Quote": ""}
        edited.append({**known.get(line, new), "Include": True})
    return edited


def commitment_text(c) -> str:
    return f"{c.owner}: {c.task}" + (f" (due: {c.due})" if c.due else " (no date)")


def to_json(rows: list[dict], stage: str, analysis: CallAnalysis) -> str:
    fields: dict[str, list[dict]] = {}
    for row in rows:
        if row["Include"]:
            key = row["Field"].lower().replace(" ", "_")
            fields.setdefault(key, []).append(
                {
                    "value": row["Value"],
                    "evidence": row["Evidence"],
                    "quote": row["Quote"],
                }
            )
    record = {
        "deal_stage": stage,
        "summary": analysis.summary,
        "fields": fields,
        "next_steps": [
            c.model_dump(include={"owner_side", "owner", "task", "due", "quote"})
            for c in analysis.commitments
        ],
    }
    return json.dumps(record, indent=2, ensure_ascii=False)


def to_text(rows: list[dict], stage: str, analysis: CallAnalysis) -> str:
    lines = [f"Deal stage: {stage}", f"Summary: {analysis.summary}"]
    grouped: dict[str, list[str]] = {}
    for row in rows:
        if row["Include"]:
            grouped.setdefault(row["Field"], []).append(row["Value"])
    for field, values in grouped.items():
        if len(values) == 1:
            lines.append(f"{field}: {values[0]}")
        else:
            lines += [f"{field}:"] + [f"- {v}" for v in values]
    if analysis.commitments:
        lines.append("Next steps:")
        lines += [f"- {commitment_text(c)}" for c in analysis.commitments]
    return "\n".join(lines)

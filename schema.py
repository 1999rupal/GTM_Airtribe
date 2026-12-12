"""Data shapes shared by the agent, the checks and the UI."""

from typing import Literal

from pydantic import BaseModel, Field

STAGES = [
    "Prospecting",
    "Discovery",
    "Evaluation",
    "Proposal",
    "Negotiation",
    "Closed Won",
    "Closed Lost",
]
Stage = Literal[
    "Prospecting",
    "Discovery",
    "Evaluation",
    "Proposal",
    "Negotiation",
    "Closed Won",
    "Closed Lost",
]

QUOTE = "Words copied exactly from one speaker's turn. Empty only if not mentioned."


class Fact(BaseModel):
    """A single CRM value that may or may not have come up."""

    value: str = Field(description="Short CRM-ready value. Empty if not mentioned.")
    basis: Literal["stated", "inferred", "not_mentioned"]
    quote: str = Field(description=QUOTE)


class Item(BaseModel):
    """One entry in a list field."""

    value: str
    basis: Literal["stated", "inferred"]
    quote: str = Field(description=QUOTE)


class Stakeholder(BaseModel):
    name: str
    title: str = Field(description="Job title, or empty if not said.")
    deal_role: Literal[
        "Economic buyer", "Champion", "Influencer", "End user", "Blocker", "Unknown"
    ]
    on_call: bool
    basis: Literal["stated", "inferred"]
    quote: str = Field(description=QUOTE)


class Objection(BaseModel):
    value: str
    handling: Literal["Resolved", "Partly answered", "Not answered"]
    basis: Literal["stated", "inferred"]
    quote: str = Field(description=QUOTE)


class Urgency(BaseModel):
    level: Literal["High", "Medium", "Low"]
    reason: str
    quote: str = Field(description=QUOTE)


class CRMFields(BaseModel):
    company: Fact
    contact: Fact
    budget: Fact
    timeline: Fact
    urgency: Urgency
    pain_points: list[Item]
    current_tools: list[Item]
    competitors: list[Item]
    stakeholders: list[Stakeholder]
    objections: list[Objection]


class Gap(BaseModel):
    element: Literal[
        "Metrics",
        "Economic buyer",
        "Decision criteria",
        "Decision process",
        "Identified pain",
        "Champion",
        "Agreed next meeting",
    ]
    status: Literal["covered", "partial", "missing"]
    finding: str = Field(description="One sentence on what is known or not known.")
    quote: str = Field(description="Exact supporting words, or empty if missing.")
    question: str = Field(
        description="The exact question to ask next. Empty if covered."
    )


class Commitment(BaseModel):
    owner_side: Literal["us", "them"]
    owner: str
    task: str = Field(description="Starts with a verb.")
    due: str = Field(description="When it was promised for. Empty if no date was given.")
    is_vague: bool = Field(description="True if the owner, output or date is unclear.")
    clarify: str = Field(description="How to firm it up. Empty if not vague.")
    quote: str = Field(description=QUOTE)


class FalsePositive(BaseModel):
    """Something that sounds like progress but may not be."""

    quote: str = Field(description=QUOTE)
    sounds_like: str
    likely_means: str


class StageRead(BaseModel):
    evidence_stage: Stage
    headline: str = Field(
        description="One plain sentence on the real state of the deal, under 25 words."
    )
    reasons: list[str] = Field(description="Two to four short reasons.")
    false_positives: list[FalsePositive]


class CallAnalysis(BaseModel):
    summary: str = Field(description="Two or three sentences.")
    stage: StageRead
    fields: CRMFields
    gaps: list[Gap] = Field(description="One entry for each of the seven elements.")
    commitments: list[Commitment]
    suggested_actions: list[str] = Field(
        description="Up to four things the rep should do that nobody agreed on the call."
    )


class HeldBack(BaseModel):
    item: str
    reason: str


class EmailDraft(BaseModel):
    subject: str
    body: str
    held_back: list[HeldBack] = Field(
        description="Things from the call deliberately left out of the email."
    )


class EmailIssue(BaseModel):
    excerpt: str = Field(description="The risky words, copied exactly from the email.")
    kind: Literal[
        "Not supported by the call", "Unapproved commitment", "Internal information"
    ]
    severity: Literal["high", "medium"]
    why: str
    replacement: str = Field(
        description="Text to swap in for the excerpt. Empty to delete it."
    )


class EmailReview(BaseModel):
    issues: list[EmailIssue]

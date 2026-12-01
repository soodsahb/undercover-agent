"""The shapes of the backend's requests and responses.

Each class below is a "model": a named list of fields with types. FastAPI uses
them in two ways:
  - For a response, it turns the Python object into JSON with exactly these fields.
  - For a request, it checks that the incoming JSON has exactly these fields, and
    answers 422 ("unprocessable") if something is missing or has the wrong type.

The dashboard has matching TypeScript types in dashboard/src/api.ts. If you
change a model here, change that file too.

The classes that end in "Request" describe what a caller SENDS. The others
describe what the backend SENDS BACK.
"""

from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

# A Literal type allows only the listed words. Anything else is rejected.

# Where a claim stands.
Status = Literal[
    "waiting",
    "in_progress",
    "waiting_for_sign_off",
    "decided",
    "left_for_handler",
]
# The state of one item on the queue agent's to-do list.
TodoStatus = Literal["todo", "in_progress", "done", "left_for_handler"]
# The two documents the agent looks things up in.
DocumentName = Literal["wording", "manual"]
# What the agent decides about a claim.
DecisionKind = Literal["approve", "decline", "refer"]
# The kinds of line shown in the "Agent at work" list on a claim page.
StepKind = Literal["tool_call", "tool_result", "message", "failure"]


# --- Parts of a claim --------------------------------------------------------


class Item(BaseModel):
    """One thing the customer is claiming for, such as a hotel night."""

    description: str
    category: str
    amount: float


class Document(BaseModel):
    """One supporting document, held as text (a receipt, a police report ...)."""

    name: str
    type: str
    content: str


class Decision(BaseModel):
    """The agent's decision on a claim, with the reasons."""

    decision: DecisionKind
    payout: float
    section: str
    reason: str
    decided_at: str


class Payment(BaseModel):
    """A payment made on an approved claim."""

    amount: float
    paid_at: str
    # The handler's name when a large payment was signed off, otherwise empty.
    signed_off_by: str | None


# --- Claims as the dashboard and agent see them ------------------------------


class ClaimSummary(BaseModel):
    """One line of the queue: enough to list a claim, not the whole story."""

    claim_id: str
    customer_name: str
    claim_type: str
    summary: str
    amount_claimed: float
    submitted_on: str
    status: Status
    decision: DecisionKind | None
    payout: float | None


class SectionHeading(BaseModel):
    """A section's number and title, for the table of contents of a document."""

    number: int
    title: str


class Section(SectionHeading):
    """One full section of the policy wording or the claims manual."""

    document: DocumentName
    text: str


class SectionRead(BaseModel):
    """A record that the agent read a section while working a claim."""

    document: DocumentName
    number: int
    title: str


class Claim(BaseModel):
    """A claim in full: everything the agent and the handlers need to see."""

    claim_id: str
    policy_id: str
    customer_id: str
    customer_name: str
    claim_type: str
    submitted_on: str
    incident_date: str
    incident_location: str
    summary: str
    story: str
    items: list[Item]
    amount_claimed: float
    documents: list[Document]
    status: Status
    thread_id: str | None
    # How many times work on this claim has failed before a decision.
    attempts: int
    decision: Decision | None
    payment: Payment | None
    sections_read: list[SectionRead]


class Trip(BaseModel):
    destination: str
    departs_on: str
    returns_on: str
    trip_cost: float


class Policy(BaseModel):
    """The customer's policy: plan, add-ons and the trip it covers."""

    policy_id: str
    customer_id: str
    plan: str
    add_ons: list[str]
    purchased_on: str
    sold_through: str
    trip: Trip
    travelers: list[str]
    status: str


class PreviousClaim(BaseModel):
    """One earlier claim from a customer's history."""

    claim_id: str
    filed_on: str
    incident_date: str
    claim_type: str
    summary: str
    outcome: str
    amount_paid: float


class Handler(BaseModel):
    """A human claims handler."""

    handler_id: str
    name: str
    role: str
    # Only some handlers may sign off payouts over the limit.
    can_approve_over_limit: bool


class Step(BaseModel):
    """One line of the "Agent at work" list on a claim page."""

    step_id: int
    thread_id: str
    kind: StepKind
    content: str
    created_at: str


# --- Runs and the to-do list -------------------------------------------------


class TodoItem(BaseModel):
    """One item on the queue agent's to-do list. It is both sent and returned."""

    claim_id: str
    text: str = Field(min_length=1)
    status: TodoStatus


class Run(BaseModel):
    """One run of the queue agent, with its to-do list."""

    run_id: int
    # The most claims this run may work.
    cap: int
    # How many claims were waiting when the run started.
    waiting_at_start: int
    started_at: str
    finished_at: str | None
    summary: str | None
    todos: list[TodoItem]


class Instructions(BaseModel):
    """The agent's two sets of instructions, as plain text."""

    queue: str
    claim: str


# --- Requests: what a caller sends -------------------------------------------
# Every field is required. The project rule is "no optional inputs" so there is
# never any doubt about what a call means. The `Field(...)` parts add validation
# (minimum length, minimum value) and a description for the API docs.


class RunRequest(BaseModel):
    cap: int = Field(ge=1, description="The most claims this run may work")


class TodosRequest(BaseModel):
    items: list[TodoItem]


class FinishRequest(BaseModel):
    summary: str = Field(min_length=1, description="A short summary for the handlers")


class FailureRequest(BaseModel):
    reason: str = Field(min_length=1, description="What went wrong")


class StartRequest(BaseModel):
    thread_id: str = Field(min_length=1)


class StepRequest(BaseModel):
    kind: StepKind
    content: str = Field(min_length=1)


class DecisionRequest(BaseModel):
    decision: DecisionKind
    payout: float = Field(
        ge=0, description="In US dollars, 0 for a decline or referral"
    )
    section: str = Field(
        min_length=1, description="The section of the policy wording relied on"
    )
    reason: str = Field(
        min_length=1, description="Two or three sentences explaining the decision"
    )

    # A validator is a check that runs after the fields are read. This one links
    # two fields: an approval must pay something, and nothing else may.
    @model_validator(mode="after")
    def check_payout(self) -> Self:
        """An approval pays something, and a decline or referral pays nothing."""
        if self.decision == "approve" and self.payout == 0:
            raise ValueError("An approval needs a payout above zero")
        if self.decision != "approve" and self.payout != 0:
            raise ValueError("A decline or a referral has a payout of zero")
        return self


class PaymentRequest(BaseModel):
    amount: float = Field(gt=0, description="The approved payout in US dollars")


class SignOffRequest(BaseModel):
    handler_id: str

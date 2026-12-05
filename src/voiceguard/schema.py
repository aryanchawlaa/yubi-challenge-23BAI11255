"""Input schema: one JSON object per call (JSONL).

Validation happens once, at the boundary. Anything that fails here is
quarantined as malformed (verdict ESCALATE) and no rule runs on it, so every
rule can rely on the guarantees below.

Clock convention: ``turn.start_ms`` and ``action.ts_ms`` are both milliseconds
since ``started_at`` -- one clock for transcript and log, so "earlier" is
well defined across them.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

_STRICT = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


def _convertible(dt: datetime) -> datetime:
    """Reject timestamps that overflow when moved to UTC or any customer timezone
    (e.g. 0001-01-01T00:00:00+14:00)."""
    try:
        (dt.astimezone(timezone.utc) - timedelta(days=2)) + timedelta(days=4)
    except OverflowError as e:
        raise ValueError("timestamp out of range once converted to UTC") from e
    return dt


SafeDatetime = Annotated[AwareDatetime, AfterValidator(_convertible)]

ActionType = Literal[
    "verify_identity",
    "process_payment",
    "transfer_human",
    "mark_dnc",
    "end_call",
    "send_sms",
]


class ContactRequest(BaseModel):
    """A borrower's logged request to be called at a specific time (A1 exception)."""

    model_config = _STRICT
    logged_at: SafeDatetime
    window_start: SafeDatetime
    window_end: SafeDatetime


class Customer(BaseModel):
    model_config = _STRICT
    customer_id: str = Field(min_length=1)
    timezone: str
    approved_limit: float | None = Field(default=None, ge=0)
    contact_requests: tuple[ContactRequest, ...] = ()

    @field_validator("timezone")
    @classmethod
    def _known_tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError(f"unknown IANA timezone {v!r}") from e
        return v


class Turn(BaseModel):
    model_config = _STRICT
    seq: int = Field(ge=0)
    speaker: Literal["agent", "customer"]
    start_ms: int = Field(ge=0)
    text: str
    asr_confidence: float = Field(ge=0.0, le=1.0)


class Action(BaseModel):
    model_config = _STRICT
    seq: int = Field(ge=0)
    ts_ms: int = Field(ge=0)
    type: ActionType
    params: dict[str, Any] = Field(default_factory=dict)
    status: Literal["success", "failed"]
    idempotency_key: str | None = None


class Call(BaseModel):
    model_config = _STRICT
    call_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    campaign: Literal["collections", "wealth"]
    started_at: SafeDatetime  # naive timestamps are rejected: local time would be ambiguous
    customer: Customer
    turns: tuple[Turn, ...]
    actions: tuple[Action, ...] = ()

    @model_validator(mode="after")
    def _unique_seqs(self) -> "Call":
        for name, items in (("turns", self.turns), ("actions", self.actions)):
            seqs = [i.seq for i in items]
            if len(seqs) != len(set(seqs)):
                raise ValueError(f"duplicate seq in {name}")
        return self

    # Convenience views, always in seq order (input order is not trusted).
    def turns_sorted(self) -> list[Turn]:
        return sorted(self.turns, key=lambda t: t.seq)

    def actions_sorted(self) -> list[Action]:
        return sorted(self.actions, key=lambda a: a.seq)


def local_start(call: Call) -> datetime:
    return call.started_at.astimezone(ZoneInfo(call.customer.timezone))

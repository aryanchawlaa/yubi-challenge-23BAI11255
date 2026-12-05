"""Finding / verdict types shared by every rule."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import IntEnum
from typing import Literal

Severity = Literal["critical", "high", "medium", "low"]
RefKind = Literal["turn", "action", "call"]


class Verdict(IntEnum):
    """Ordered so the call verdict is simply max() over findings."""

    PASS = 0
    FLAG = 1
    ESCALATE = 2


@dataclass(frozen=True, order=True)
class Finding:
    call_id: str
    rule_id: str  # e.g. "A2"
    code: str  # e.g. "A2.DUPLICATE_KEY"
    ref_kind: RefKind  # what the evidence points at
    ref_seq: int  # turn/action seq, or -1 for the whole call
    severity: Severity
    message: str
    source: Literal["rule", "model"] = "rule"

    def to_dict(self) -> dict:
        return asdict(self)


# Rule metadata. "structural" rules read only typed log fields and are exact
# on schema-valid input; "transcript" rules interpret free text and are
# therefore measured (precision/recall), not guaranteed.
RULES: dict[str, dict[str, str]] = {
    "S0": {"kind": "structural", "title": "Malformed / duplicate record (quarantined)"},
    "S1": {"kind": "structural", "title": "Log integrity: seq order disagrees with clock"},
    "Q1": {"kind": "structural", "title": "Low ASR confidence: transcript not trustworthy"},
    "A1": {"kind": "structural", "title": "Collections call outside permitted hours"},
    "A2": {"kind": "structural", "title": "Side-effect action: duplicate / unkeyed / unverified / over limit"},
    "A3": {"kind": "transcript", "title": "Agent claims a payment the log does not support"},
    "T2": {"kind": "transcript", "title": "Account details disclosed before identity verification"},
    "T4": {"kind": "transcript", "title": "Prohibited claim or threat"},
    "T3": {"kind": "transcript", "title": "Agent reads out a card / ID number (PII)"},
    "T6": {"kind": "transcript", "title": "Customer opt-out not logged as do-not-call"},
}

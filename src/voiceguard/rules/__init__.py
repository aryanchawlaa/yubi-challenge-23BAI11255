"""Rule registry. A rule is a pure function ``(CallView, Policy) -> list[Finding]``."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from ..normalize import normalize
from ..policy import Policy
from ..schema import Action, Call, Turn

Rule = Callable[["CallView", Policy], list]
REGISTRY: dict[str, Rule] = {}


def rule(rule_id: str) -> Callable[[Rule], Rule]:
    def deco(fn: Rule) -> Rule:
        if rule_id in REGISTRY:
            raise ValueError(f"duplicate rule id {rule_id}")
        REGISTRY[rule_id] = fn
        return fn

    return deco


@dataclass
class CallView:
    """A validated call plus derived, cached views shared by all rules."""

    call: Call
    policy: Policy
    turns: list[Turn] = field(init=False)
    actions: list[Action] = field(init=False)
    norm: dict[int, str] = field(init=False)
    _verify_times: list[int] = field(init=False)

    def __post_init__(self) -> None:
        self.turns = self.call.turns_sorted()
        self.actions = self.call.actions_sorted()
        self.norm = {t.seq: normalize(t.text) for t in self.turns}
        cid = self.call.customer.customer_id
        self._verify_times = sorted(
            a.ts_ms
            for a in self.actions
            if a.type == self.policy.verification_action
            and a.status == "success"
            # A verification only counts for the customer on this call.
            and a.params.get("customer_id") == cid
        )

    def verified_before(self, t_ms: int) -> bool:
        """Was identity verified strictly earlier on the shared call clock?"""
        return bool(self._verify_times) and self._verify_times[0] < t_ms

    def agent_turns(self) -> list[Turn]:
        return [t for t in self.turns if t.speaker == "agent"]


def _mask_runs(text: str, policy: Policy) -> str:
    def mask(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) < policy.pii.min_digits:
            return m.group(0)
        return "*" * (len(digits) - 4) + digits[-4:]
    return policy.rx_digit_run.sub(mask, text)


def _has_long_run(text: str, policy: Policy) -> bool:
    return any(len(re.sub(r"\D", "", m.group(0))) >= policy.pii.min_digits
               for m in policy.rx_digit_run.finditer(text))


def redact(text: str, policy: Policy) -> str:
    """Mask digit runs long enough to be card / ID numbers (all but the last 4).
    Spelled-out digits ("four one one one ...") only show up after normalisation;
    in that case the normalised text is returned, masked."""
    if not any(ch.isdigit() for ch in text) and not _has_long_run(normalize(text), policy):
        return text
    masked = _mask_runs(text, policy)
    if not _has_long_run(normalize(masked), policy):
        return masked
    return _mask_runs(normalize(text), policy)


def quote(text: str, policy: Policy, limit: int = 120) -> str:
    """Evidence snippet of a turn: redacted first, then truncated, so truncation
    can never leave a partial (and therefore unmasked) number."""
    return repr(redact(text, policy)[:limit])


def run_rules(view: CallView, policy: Policy) -> list:
    out: list = []
    for rule_id in sorted(REGISTRY):
        out.extend(REGISTRY[rule_id](view, policy))
    return out


# Import rule modules for their registration side effect.
from . import phase2, structural, transcript  # noqa: E402,F401

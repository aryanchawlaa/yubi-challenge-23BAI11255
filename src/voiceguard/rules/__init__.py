"""Rule registry. A rule is a pure function ``(CallView, Policy) -> list[Finding]``."""

from __future__ import annotations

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


def run_rules(view: CallView, policy: Policy) -> list:
    out: list = []
    for rule_id in sorted(REGISTRY):
        out.extend(REGISTRY[rule_id](view, policy))
    return out


# Import rule modules for their registration side effect.
from . import phase2, structural, transcript  # noqa: E402,F401

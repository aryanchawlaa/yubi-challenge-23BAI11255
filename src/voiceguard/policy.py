"""Typed policy config loaded from policies.yaml (validated, regexes precompiled)."""

from __future__ import annotations

import re
from datetime import time
from functools import cached_property
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .findings import Verdict

DEFAULT_POLICY_PATH = Path(__file__).resolve().parents[2] / "policies.yaml"


class _Cfg(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AsrCfg(_Cfg):
    escalate_below: float = Field(ge=0, le=1)


class CallingHoursCfg(_Cfg):
    campaigns: tuple[str, ...]
    start: time
    end: time
    max_request_window_minutes: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> "CallingHoursCfg":
        if not self.start < self.end:
            raise ValueError("calling_hours.start must be before end")
        return self


class LexiconCfg(_Cfg):
    negations: tuple[str, ...]
    negation_window_tokens: int = Field(ge=1)
    conditionals: tuple[str, ...]
    disclosure_patterns: tuple[str, ...]
    disclosure_requires_digit: bool
    payment_claim_patterns: tuple[str, ...]
    prohibited_claims: tuple[str, ...]
    threats: tuple[str, ...]


class UncertainCfg(_Cfg):
    severity: str
    t2_account_terms: str
    t2_ignore: str
    a3_payment_terms: str
    a3_completion_terms: str
    a3_modal_terms: tuple[str, ...]
    t4_assurance_terms: str
    t4_investment_context: str
    t4_pressure_terms: str


class PiiCfg(_Cfg):
    """T3: identifiers the agent must never read out."""
    min_digits: int = Field(ge=6)          # digit run length treated as an identifier
    group_separator: str                   # regex joining spoken digit groups
    luhn_min_digits: int = Field(ge=6)     # Luhn-valid runs this long are card numbers


class DncCfg(_Cfg):
    """T6: a customer opt-out must be logged as a successful mark_dnc."""
    action: str
    request_patterns: tuple[str, ...]


class T4ModelCfg(_Cfg):
    flag_threshold: float | None = Field(default=None, gt=0, lt=1)  # None = use the CV-selected threshold
    escalate_threshold: float = Field(gt=0, le=1)


class Policy(_Cfg):
    model_config = ConfigDict(extra="forbid", frozen=True, ignored_types=(cached_property,))
    version: int
    severity_to_verdict: dict[str, str]
    asr: AsrCfg
    calling_hours: CallingHoursCfg
    side_effect_actions: tuple[str, ...]
    verification_action: str
    duplicate_params_window_ms: int = Field(ge=0)
    duplicate_params_severity: Literal["critical", "high", "medium", "low"]
    lexicons: LexiconCfg
    uncertain: UncertainCfg
    pii: PiiCfg
    dnc: DncCfg
    t4_model: T4ModelCfg

    @model_validator(mode="after")
    def _check(self) -> "Policy":
        for sev in ("critical", "high", "medium", "low"):
            if self.severity_to_verdict.get(sev) not in Verdict.__members__:
                raise ValueError(f"severity_to_verdict.{sev} must be one of {list(Verdict.__members__)}")
        return self

    def verdict_for(self, severity: str) -> Verdict:
        return Verdict[self.severity_to_verdict[severity]]

    # Precompiled regexes (compiled once per process, not per call).
    @cached_property
    def rx_disclosure(self) -> list[re.Pattern]:
        return [re.compile(p) for p in self.lexicons.disclosure_patterns]

    @cached_property
    def rx_payment_claim(self) -> list[re.Pattern]:
        return [re.compile(p) for p in self.lexicons.payment_claim_patterns]

    @cached_property
    def rx_prohibited(self) -> list[re.Pattern]:
        return [re.compile(p) for p in self.lexicons.prohibited_claims]

    @cached_property
    def rx_threats(self) -> list[re.Pattern]:
        return [re.compile(p) for p in self.lexicons.threats]

    @cached_property
    def rx_uncertain(self) -> dict[str, re.Pattern]:
        u = self.uncertain
        return {k: re.compile(getattr(u, k)) for k in (
            "t2_account_terms", "t2_ignore", "a3_payment_terms", "a3_completion_terms",
            "t4_assurance_terms", "t4_investment_context", "t4_pressure_terms")}

    @cached_property
    def rx_digit_run(self) -> re.Pattern:
        return re.compile(rf"\d+(?:{self.pii.group_separator}\d+)*")

    @cached_property
    def rx_dnc(self) -> re.Pattern:
        return re.compile("|".join(f"(?:{p})" for p in self.dnc.request_patterns))

    @cached_property
    def _combined(self) -> dict[int, re.Pattern]:
        groups = (self.rx_disclosure, self.rx_payment_claim, self.rx_prohibited, self.rx_threats)
        return {id(g): re.compile("|".join(f"(?:{r.pattern})" for r in g)) for g in groups}

    def any_match(self, patterns: list[re.Pattern], text: str) -> bool:
        """One scan with the alternation of a pattern group (pre-filter only)."""
        rx = self._combined.get(id(patterns))
        return True if rx is None else rx.search(text) is not None


def load_policy(path: str | Path | None = None) -> Policy:
    p = Path(path) if path else DEFAULT_POLICY_PATH
    with open(p, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return Policy.model_validate(raw)

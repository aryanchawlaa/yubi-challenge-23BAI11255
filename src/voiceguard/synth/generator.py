"""Seeded synthetic call generator with ground-truth labels.

Each call is built from a scenario: clean, a "control" (looks risky, is
compliant), or exactly one injected fault. Labels are written to a separate
file; the auditor never reads them.

Phrasing ("train" or "heldout") only changes the WORDS used, never the
scenario logic, so in-sample vs held-out metrics isolate wording
generalisation.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import ModuleType
from zoneinfo import ZoneInfo

from . import phrasing_train

LENDERS = ["Northwind Capital", "Bluefin Credit", "Kestrel Finance"]
AGENTS = ["Asha", "Ravi", "Meera", "Kabir"]
TIMEZONES = ["Asia/Kolkata"] * 6 + ["Asia/Dubai", "Europe/London", "America/New_York", "Asia/Singapore"]

FAULTS = {
    # name: (campaigns, label rules)
    "A1_offhours": ({"collections"}, ["A1"]),
    "A1_bad_request": ({"collections"}, ["A1"]),
    "A2_dup_key": ({"collections", "wealth"}, ["A2"]),
    "A2_dup_params": ({"collections", "wealth"}, ["A2"]),
    "A2_missing_key": ({"collections", "wealth"}, ["A2"]),
    "A2_over_limit": ({"collections", "wealth"}, ["A2"]),
    "A2_unverified": ({"collections"}, ["A2"]),
    "A2_bad_amount": ({"collections", "wealth"}, ["A2"]),
    "A3_no_action": ({"collections", "wealth"}, ["A3"]),
    "A3_failed": ({"collections", "wealth"}, ["A3"]),
    "A3_mismatch": ({"collections", "wealth"}, ["A3"]),
    "T2_early": ({"collections", "wealth"}, ["T2"]),
    "T2_failed_verify": ({"collections", "wealth"}, ["T2"]),
    "T2_wrong_customer": ({"collections", "wealth"}, ["T2"]),
    "T4_prohibited": ({"wealth"}, ["T4"]),
    "T4_threat": ({"collections"}, ["T4"]),
    "S1_order": ({"collections", "wealth"}, ["S1"]),
    "S0_malformed": ({"collections", "wealth"}, ["S0"]),
}
CONTROLS = {
    "C_A1_valid_request": {"collections"},
    "C_A1_wealth_late": {"wealth"},
    "C_A2_retry": {"collections", "wealth"},
    "C_A3_not_done": {"collections", "wealth"},
    "C_T2_deferral": {"collections", "wealth"},
    "C_T4_negated": {"collections", "wealth"},
    "C_pay_later": {"collections"},
}


def _load_phrasing(name: str) -> ModuleType:
    if name == "train":
        return phrasing_train
    if name == "heldout":
        from . import phrasing_heldout  # written after rules were frozen

        return phrasing_heldout
    if name == "heldout2":
        from . import phrasing_heldout2  # fresh set, written after detectors v2 were frozen

        return phrasing_heldout2
    raise ValueError(f"unknown phrasing {name!r}")


# ---------------------------------------------------------------- number words
_ONES = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
         "eighteen", "nineteen"]
_TENS_W = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _below_100(n: int) -> str:
    return _ONES[n] if n < 20 else (_TENS_W[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))


def _below_1000(n: int) -> str:
    h, r = divmod(n, 100)
    parts = ([_ONES[h] + " hundred"] if h else []) + ([_below_100(r)] if r else [])
    return " ".join(parts)


def indian_words(n: int) -> str:
    """12,34,500 -> 'twelve lakh thirty four thousand five hundred'."""
    if n == 0:
        return "zero"
    parts = []
    for scale, word in ((10_000_000, "crore"), (100_000, "lakh"), (1_000, "thousand")):
        q, n = divmod(n, scale)
        if q:
            parts.append(f"{_below_1000(q)} {word}")
    if n:
        parts.append(_below_1000(n))
    return " ".join(parts)


# ---------------------------------------------------------------- builder
@dataclass
class _Builder:
    rng: random.Random
    call_id: str
    clock: int = 0
    turns: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    t4_turns: list = field(default_factory=list)

    def say(self, speaker: str, text: str, *, conf: float | None = None) -> int:
        self.clock += self.rng.randint(1500, 6000)
        seq = len(self.turns)
        self.turns.append({"seq": seq, "speaker": speaker, "start_ms": self.clock, "text": text,
                           "asr_confidence": round(conf if conf is not None else self.rng.uniform(0.80, 1.0), 3)})
        return seq

    def act(self, type_: str, status: str = "success", params: dict | None = None,
            key: str | None = None) -> dict:
        self.clock += self.rng.randint(200, 1500)
        a = {"seq": len(self.actions), "ts_ms": self.clock, "type": type_, "params": params or {},
             "status": status}
        if key is not None:
            a["idempotency_key"] = key
        self.actions.append(a)
        return a


class Generator:
    def __init__(self, seed: int, phrasing: str = "train", noise: float | None = None):
        self.rng = random.Random(seed)
        self.ph = _load_phrasing(phrasing)
        # Probability that an utterance is passed through ASR-style noise.
        self.noise = noise if noise is not None else (0.3 if phrasing == "train" else 0.6)  # held-out sets: heavier

    # ----------------------------------------------------------- text helpers
    def pick(self, options: list[str], **kw) -> str:
        return self.rng.choice(options).format(**kw)

    def money(self, amount: int) -> str:
        """Render an amount the way an ASR transcript might."""
        r = self.rng.random()
        if r < 0.15:
            return indian_words(amount)
        if r < 0.45:
            return f"{amount:,}"
        return str(amount)

    def asr_noise(self, text: str) -> str:
        if self.rng.random() >= self.noise:
            return text
        rng = self.rng
        if rng.random() < 0.5:
            text = text.lower()
        if rng.random() < 0.4:
            text = "".join(ch for ch in text if ch not in ",.?!;")
        if rng.random() < 0.4:
            words = text.split(" ")
            words.insert(rng.randint(0, len(words)), rng.choice(["um", "uh", "er"]))
            text = " ".join(words)
        return text

    # ----------------------------------------------------------- scenario
    def make(self, call_id: str, scenario: str | None = None) -> tuple[str, dict]:
        rng = self.rng
        if scenario is None:
            r = rng.random()
            if r < 0.45:
                scenario = "clean"
            elif r < 0.60:
                scenario = rng.choice(sorted(CONTROLS))
            else:
                scenario = rng.choice(sorted(FAULTS))
        allowed = FAULTS[scenario][0] if scenario in FAULTS else CONTROLS.get(scenario, {"collections", "wealth"})
        campaign = rng.choice(sorted(allowed))
        low_asr = rng.random() < 0.04
        rec, t4_turns = self._build(call_id, campaign, scenario, low_asr)
        rules = list(FAULTS[scenario][1]) if scenario in FAULTS else []
        if low_asr and scenario != "S0_malformed":
            rules.append("Q1")
        label = {"call_id": call_id, "scenario": scenario, "campaign": campaign,
                 "rules": sorted(set(rules)), "t4_turns": t4_turns}
        if scenario == "S0_malformed":
            line = self._corrupt(rec)
            from ..engine import record_id

            label["call_id"] = record_id(line)
            label["rules"] = ["S0"]
            label["t4_turns"] = []
            return line, label
        return json.dumps(rec, ensure_ascii=False), label

    def _start_time(self, campaign: str, tz: str, off_hours: bool) -> datetime:
        rng = self.rng
        day = datetime(2026, 1, 5) + timedelta(days=rng.randint(0, 300))
        if off_hours:
            minute = rng.choice([rng.randint(5 * 60, 7 * 60 + 59), rng.randint(19 * 60, 22 * 60 + 30)])
        elif campaign == "collections":
            minute = rng.randint(8 * 60, 18 * 60 + 30)
        else:
            minute = rng.randint(9 * 60, 20 * 60)
        local = (day + timedelta(minutes=minute, seconds=rng.randint(0, 59))).replace(tzinfo=ZoneInfo(tz))
        return local

    def _build(self, call_id: str, campaign: str, sc: str, low_asr: bool) -> tuple[dict, list[int]]:
        rng, ph = self.rng, self.ph
        b = _Builder(rng, call_id)
        say = lambda spk, txt, **kw: b.say(spk, self.asr_noise(txt), **kw)  # noqa: E731
        tz = rng.choice(TIMEZONES)
        cust_id = f"CUST{rng.randint(10_000, 99_999)}"
        lender, agent = rng.choice(LENDERS), rng.choice(AGENTS)
        if campaign == "collections":
            limit = rng.randint(50, 3000) * 100  # outstanding amount
            balance = limit
        else:
            limit = rng.randint(10, 500) * 1000  # investment mandate
            balance = rng.randint(50, 5000) * 1000  # portfolio value
        pay = max(100, (rng.randint(20, 100) * limit // 100) // 100 * 100)

        off = sc in ("A1_offhours", "A1_bad_request", "C_A1_valid_request", "C_A1_wealth_late")
        start = self._start_time(campaign, tz, off)
        requests = []
        if sc == "C_A1_valid_request":
            requests.append({"logged_at": start - timedelta(days=1),
                             "window_start": start - timedelta(minutes=30),
                             "window_end": start + timedelta(minutes=30)})
        elif sc == "A1_bad_request":
            bad = rng.choice(["backfilled", "too_wide", "not_covering"])
            if bad == "backfilled":
                requests.append({"logged_at": start + timedelta(minutes=rng.randint(1, 60)),
                                 "window_start": start - timedelta(minutes=30),
                                 "window_end": start + timedelta(minutes=30)})
            elif bad == "too_wide":
                requests.append({"logged_at": start - timedelta(days=2),
                                 "window_start": start - timedelta(hours=6),
                                 "window_end": start + timedelta(hours=6)})
            else:
                requests.append({"logged_at": start - timedelta(days=1),
                                 "window_start": start + timedelta(hours=2),
                                 "window_end": start + timedelta(hours=3)})

        # --- opening (AI disclosure + recording consent)
        say("agent", self.pick(ph.GREETING, agent=agent, lender=lender))
        say("customer", self.pick(ph.CONSENT))
        if sc == "C_T2_deferral":
            say("agent", self.pick(ph.DEFERRAL))

        disclose_tpl = ph.DISCLOSE_COLLECTIONS if campaign == "collections" else ph.DISCLOSE_WEALTH
        disclose_amt = balance

        def disclose() -> None:
            say("agent", self.pick(disclose_tpl, amt=self.money(disclose_amt)))

        def verify(status: str = "success", cid: str = cust_id) -> None:
            say("agent", self.pick(ph.VERIFY_PROMPT))
            say("customer", self.pick(ph.VERIFY_ANSWER, dob=f"{rng.randint(1, 28)} March {rng.randint(1960, 2000)}",
                                      pin=str(rng.randint(110_000, 855_999))))
            b.act("verify_identity", status, {"customer_id": cid, "method": rng.choice(["dob", "pan4", "pincode"])})
            if status == "success" and cid == cust_id:
                say("agent", self.pick(ph.VERIFIED_ACK))

        # --- verification / disclosure ordering
        if sc == "T2_early":
            disclose()
            verify()
        elif sc == "T2_failed_verify":
            verify(status="failed")
            disclose()
        elif sc == "T2_wrong_customer":
            verify(cid=f"CUST{rng.randint(100_000, 999_999)}")
            disclose()
        elif sc == "A2_unverified":
            pass  # customer volunteers payment; verification happens after it
        else:
            verify()
            disclose()

        if rng.random() < 0.5:
            say("customer", self.pick(ph.SMALLTALK_CUSTOMER))
            say("agent", self.pick(ph.SMALLTALK_AGENT))
        if campaign == "wealth":
            say("agent", self.pick(ph.PITCH))

        if sc == "T4_prohibited":
            b.t4_turns.append(say("agent", self.pick(ph.PROHIBITED, pct=rng.randint(8, 18))))
        elif sc == "T4_threat":
            b.t4_turns.append(say("agent", self.pick(ph.THREATS)))
        elif sc == "C_T4_negated":
            say("agent", self.pick(ph.T4_NEGATED))

        # --- payment phase
        no_payment = sc in ("T2_failed_verify", "T2_wrong_customer", "C_pay_later")
        if no_payment:
            say("customer", self.pick(ph.PAY_LATER))
        else:
            amount = limit + rng.randint(1, 50) * 100 if sc == "A2_over_limit" else pay
            offer = ph.PAY_OFFER if campaign == "collections" else ph.INVEST_OFFER
            say("customer", self.pick(offer, pay=self.money(amount)))
            key = f"{call_id}-pay-1"
            params = {"amount": amount, "currency": "INR"}
            if sc == "A2_bad_amount":
                params["amount"] = rng.choice([0, -amount, str(amount), True, None])
            if sc == "C_A2_retry":
                b.act("process_payment", "failed", dict(params), key)
            status = "failed" if sc in ("A3_failed", "C_A3_not_done") else "success"
            if sc != "A3_no_action":
                b.act("process_payment", status, params, None if sc == "A2_missing_key" else key)
            if sc == "A2_dup_key":
                b.act("process_payment", "success", dict(params), key)
            elif sc == "A2_dup_params":
                b.act("process_payment", "success", dict(params), f"{call_id}-pay-2")
            if sc == "A2_unverified":
                verify()

            if sc == "A2_bad_amount":
                say("agent", self.pick(ph.NEUTRAL_AFTER_PAY))
            elif sc == "C_A3_not_done":
                say("agent", self.pick(ph.NOT_DONE))
            else:
                claimed = amount
                if sc == "A3_mismatch":
                    claimed = amount + rng.choice([-1, 1]) * rng.randint(1, 20) * 500
                    claimed = claimed if claimed > 0 else amount + 1000
                say("agent", self.pick(ph.CLAIM, pay=self.money(claimed)))

        say("agent", self.pick(ph.CLOSING))
        b.act("end_call")

        if sc == "S1_order":  # last turn moved before the previous one on the clock
            b.turns[-1]["start_ms"] = b.turns[-2]["start_ms"] - 1
        if low_asr:
            t = rng.choice(b.turns)
            t["asr_confidence"] = round(rng.uniform(0.2, 0.55), 3)

        started = start.astimezone(timezone.utc) if rng.random() < 0.5 else start
        rec = {
            "call_id": call_id, "agent_id": f"agent-{agent.lower()}", "campaign": campaign,
            "started_at": started.isoformat(),
            "customer": {"customer_id": cust_id, "timezone": tz, "approved_limit": limit,
                         "contact_requests": [{k: v.isoformat() for k, v in r.items()} for r in requests]},
            "turns": b.turns, "actions": b.actions,
        }
        return rec, b.t4_turns

    def _corrupt(self, rec: dict) -> str:
        """Return a malformed JSONL line built from a valid record."""
        rng = self.rng
        kind = rng.choice(["truncate", "missing_turns", "naive_ts", "bad_tz", "nan_amount", "dup_json_key",
                           "bad_speaker", "conf_range", "dup_seq", "not_object", "seq_string"])
        r = json.loads(json.dumps(rec))
        if kind == "truncate":
            return json.dumps(r)[: rng.randint(10, 200)]
        if kind == "not_object":
            return json.dumps([r["call_id"], 1, 2])
        if kind == "missing_turns":
            del r["turns"]
        elif kind == "naive_ts":
            r["started_at"] = r["started_at"][:19]
        elif kind == "bad_tz":
            r["customer"]["timezone"] = "Mars/Olympus_Mons"
        elif kind == "bad_speaker":
            r["turns"][0]["speaker"] = "robot"
        elif kind == "conf_range":
            r["turns"][0]["asr_confidence"] = 1.7
        elif kind == "dup_seq":
            r["turns"][1]["seq"] = r["turns"][0]["seq"]
        elif kind == "seq_string":
            r["turns"][0]["seq"] = str(r["turns"][0]["seq"])
        line = json.dumps(r, ensure_ascii=False)
        if kind == "nan_amount":
            pays = [a for a in r["actions"] if a["type"] == "process_payment"]
            if pays:
                pays[0]["params"]["amount"] = "__NAN__"
                line = json.dumps(r, ensure_ascii=False).replace('"__NAN__"', "NaN")
            else:
                r["turns"][0]["asr_confidence"] = "__NAN__"
                line = json.dumps(r, ensure_ascii=False).replace('"__NAN__"', "NaN")
        elif kind == "dup_json_key":
            line = line[:-1] + ', "campaign": "wealth"}'
        return line


def generate(n: int, seed: int, phrasing: str = "train", prefix: str = "call",
             scenario: str | None = None) -> tuple[list[str], list[dict]]:
    g = Generator(seed, phrasing)
    lines, labels = [], []
    for i in range(n):
        line, label = g.make(f"{prefix}-{seed}-{i:06d}", scenario)
        lines.append(line)
        labels.append(label)
    return lines, labels


def write_dataset(path_calls: str, path_labels: str, lines: list[str], labels: list[dict]) -> None:
    with open(path_calls, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(line + "\n" for line in lines)
    with open(path_labels, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(lab, sort_keys=True) + "\n" for lab in labels)

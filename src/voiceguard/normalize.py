"""Text normalisation for ASR transcripts.

Speech-to-text output is noisy in predictable ways: casing and punctuation
drift, fillers ("um"), currency spoken as words, and numbers spoken as words
("five thousand", "two lakh", "nine eight seven six", "double five").
All transcript rules run on the output of :func:`normalize`, so they see one
canonical form: lower-case tokens, digits for numbers, "rs" for currency.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {
    "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000,
    "lacs": 100_000, "million": 1_000_000, "crore": 10_000_000, "crores": 10_000_000,
}
_DIGIT_WORDS = {k: v for k, v in _UNITS.items() if v <= 9}
_DIGIT_WORDS_OH = {**_DIGIT_WORDS, "oh": 0}  # "oh" is zero only inside a digit run
_REPEAT = {"double": 2, "triple": 3}
_FILLERS = {"um", "umm", "uh", "uhh", "er", "erm", "hmm", "mm", "ah"}

_TOKEN_RX = re.compile(r"[a-z]+(?:'[a-z]+)?|\d+(?:\.\d+)?|%|[.,;:!?]")
_NUM_RX = re.compile(r"\d+(?:\.\d+)?")
_FILLER_RX = re.compile(r",?\s*\b(?:" + "|".join(sorted(_FILLERS)) + r")\b\s*,?")
_CURRENCY_RX = re.compile(r"₹|\brs\b\.?|\binr\b|\brupees?\b")


def _is_numword(tok: str) -> bool:
    return tok in _UNITS or tok in _TENS or tok in _SCALES or tok == "hundred"


def _parse_compound(words: list[str]) -> int:
    total, current = 0, 0
    for w in words:
        if w in _UNITS:
            current += _UNITS[w]
        elif w in _TENS:
            current += _TENS[w]
        elif w == "hundred":
            current = (current or 1) * 100
        elif w in _SCALES:
            total += (current or 1) * _SCALES[w]
            current = 0
    return total + current


def _collapse_numbers(tokens: list[str]) -> list[str]:
    out: list[str] = []
    i, n = 0, len(tokens)
    while i < n:
        tok = tokens[i]
        # "5 thousand", "2.5 lakh"
        if i + 1 < n and tokens[i + 1] in _SCALES and _NUM_RX.fullmatch(tok):
            out.append(_fmt(float(tok) * _SCALES[tokens[i + 1]]))
            i += 2
            continue
        if not (_is_numword(tok) or (tok in _REPEAT and i + 1 < n and tokens[i + 1] in _DIGIT_WORDS)):
            out.append(tok)
            i += 1
            continue
        # Collect a run of number words (allowing "double five" and "and" inside).
        run: list[str] = []
        j = i
        while j < n:
            t = tokens[j]
            if _is_numword(t):
                run.append(t)
            elif t in _REPEAT and j + 1 < n and tokens[j + 1] in _DIGIT_WORDS_OH:
                run.extend([tokens[j + 1]] * (_REPEAT[t] - 1))
            elif t == "oh" and run and run[-1] in _DIGIT_WORDS_OH and j + 1 < n and tokens[j + 1] in _DIGIT_WORDS_OH:
                run.append("oh")
            elif t == "and" and run and j + 1 < n and _is_numword(tokens[j + 1]) and run[-1] in ("hundred", *_SCALES):
                pass  # "two hundred and fifty"
            else:
                break
            j += 1
        if all(w in _DIGIT_WORDS_OH for w in run):
            out.append("".join(str(_DIGIT_WORDS_OH[w]) for w in run))  # spelled digits
        else:
            out.append(str(_parse_compound(run)))
        i = j
    return out


def _fmt(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


@lru_cache(maxsize=65536)
def normalize(text: str) -> str:
    s = unicodedata.normalize("NFKC", text).lower()
    s = s.replace("’", "'").replace("‘", "'")
    s = _CURRENCY_RX.sub(" rs ", s)
    s = re.sub(r"(?<=\d),(?=\d)", "", s)  # 1,20,000 -> 120000
    s = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", s)  # risk-free -> risk free
    # Drop fillers together with the commas ASR puts around them, otherwise
    # "not, um, guaranteed" would gain a clause break and lose its negation.
    s = _FILLER_RX.sub(" ", s)
    tokens = _collapse_numbers(_TOKEN_RX.findall(s))
    return " ".join(tokens)


def tokens(norm_text: str) -> list[str]:
    return norm_text.split(" ") if norm_text else []


LOOKBACK_CHARS_PER_TOKEN = 32


def tokens_before(norm_text: str, end: int, window: int) -> list[str]:
    """Tokens before position ``end``, reading back at most a bounded number of
    characters. Callers only look at the last ``window`` tokens, so tokenising
    the whole prefix made each match O(len(text)) and long turns quadratic."""
    start = max(0, end - LOOKBACK_CHARS_PER_TOKEN * (window + 1))
    toks = tokens(norm_text[start:end].strip())
    if start > 0 and toks:
        toks = toks[1:]  # the first token may have been cut in half
    return toks


_CLAUSE_BREAKS = {".", ",", ";", ":", "!", "?", "but", "however", "although"}


def is_contracted_negation(tok: str) -> bool:
    """Any "n't" contraction (hasn't, wasn't, couldn't, ...), incl. ASR forms without the apostrophe."""
    return tok.endswith("n't") or tok in _BARE_NT


_BARE_NT = {"hasnt", "havent", "hadnt", "wasnt", "werent", "couldnt", "wouldnt", "shouldnt", "mustnt",
            "neednt", "aint", "isnt", "arent", "dont", "doesnt", "didnt", "wont", "cant"}


def preceded_by(tokens_before: list[str], cues: set[str], multiword: tuple[str, ...], window: int,
                also=None) -> bool:
    """True if any cue (or token satisfying ``also``) appears within ``window``
    tokens before a match, without crossing a clause boundary."""
    scope: list[str] = []
    for t in reversed(tokens_before):
        if t in _CLAUSE_BREAKS or len(scope) >= window:
            break
        scope.append(t)
    if any(t in cues or (also is not None and also(t)) for t in scope):
        return True
    joined = " " + " ".join(reversed(scope)) + " "
    return any(f" {m} " in joined for m in multiword)


def first_amount(norm_text: str) -> float | None:
    """Money amount in a normalised utterance: 'rs N' / 'N rs', else 'of N'.
    Bare numbers (reference ids, dates) are deliberately ignored."""
    m = re.search(r"\brs (\d+(?:\.\d+)?)\b|\b(\d+(?:\.\d+)?) rs\b", norm_text)
    if m:
        return float(m.group(1) or m.group(2))
    m = re.search(r"\bof (\d+(?:\.\d+)?)\b", norm_text)
    return float(m.group(1)) if m else None

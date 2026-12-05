"""T4 statistical detector: TF-IDF (word 1-2 grams) + L2 logistic regression.

Pure Python, no numeric stack. Why: scikit-learn pulls ~60 MB of wheels
(scipy, numpy) only to fit a few-thousand-row sparse model; on a slow link
that alone breaks the 3-minute clean-build budget. The model is small, so a
deterministic AdaGrad fit is fast enough and fully inspectable.

Design constraints:
* It can only ADD findings (flag/escalate). It never clears a rule finding.
* Weights are exported to plain JSON (no pickle: no code runs on load).
* Hyper-parameters (C, flag threshold) are chosen by leave-templates-out CV
  on TRAIN data only, which estimates generalisation to unseen wording.
"""

from __future__ import annotations

import json
import math
import random
import re
from dataclasses import dataclass
from pathlib import Path

_TOKEN = re.compile(r"(?u)\b\w\w+\b")
C_GRID = (0.5, 4.0, 32.0)
THRESHOLD_GRID = (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5)
EPOCHS = 6
MIN_DF = 2


def analyze(text: str) -> list[str]:
    """Word unigrams + bigrams, plus 4-character prefixes of longer words so
    inflections share weight ("calling"/"call", "frauds"/"fraud")."""
    toks = _TOKEN.findall(text.lower())
    return (toks + [f"{a} {b}" for a, b in zip(toks, toks[1:])]
            + [f"~{t[:4]}" for t in toks if len(t) > 4 and t.isalpha()])


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def fit_idf(docs: list[list[str]], min_df: int = MIN_DF) -> dict[str, float]:
    """Smoothed idf, ln((1+n)/(1+df)) + 1, over terms seen in >= min_df documents."""
    df: dict[str, int] = {}
    for d in docs:
        for g in set(d):
            df[g] = df.get(g, 0) + 1
    n = len(docs)
    return {g: math.log((1 + n) / (1 + c)) + 1.0 for g, c in df.items() if c >= min_df}


def vectorize(grams: list[str], idf: dict[str, float]) -> dict[str, float]:
    """Sublinear tf * idf, L2-normalised. Unknown terms are ignored."""
    counts: dict[str, int] = {}
    for g in grams:
        if g in idf:
            counts[g] = counts.get(g, 0) + 1
    vec = {g: (1.0 + math.log(c)) * idf[g] for g, c in counts.items()}
    norm = math.sqrt(sum(x * x for x in vec.values()))
    return {g: x / norm for g, x in vec.items()} if norm else {}


def objective(X, y, w, coef: dict[str, float], b: float, C: float) -> float:
    """Weighted log-loss + ||coef||^2 / (2C) -- what fit_logreg minimises."""
    loss = 0.0
    for x, yi, wi in zip(X, y, w):
        z = b + sum(v * coef.get(g, 0.0) for g, v in x.items())
        loss += wi * (math.log1p(math.exp(-abs(z))) + max(z, 0.0) - yi * z)
    return loss + sum(c * c for c in coef.values()) / (2 * C)


def fit_logreg(X: list[dict[str, float]], y: list[int], w: list[int], C: float,
               seed: int, epochs: int = EPOCHS, lr: float = 0.5) -> tuple[dict[str, float], float]:
    """Minimise objective() with AdaGrad SGD. The L2 term is spread over samples
    in proportion to their weight. Deterministic for a given seed."""
    rng = random.Random(seed)
    total_w = float(sum(w))
    coef: dict[str, float] = {}
    g2: dict[str, float] = {}
    b, b_g2 = 0.0, 0.0
    order = list(range(len(X)))
    for _ in range(epochs):
        rng.shuffle(order)
        for i in order:
            x, yi, wi = X[i], y[i], w[i]
            z = b + sum(v * coef.get(g, 0.0) for g, v in x.items())
            err = wi * (_sigmoid(z) - yi)
            reg = wi / (total_w * C)
            for g, v in x.items():
                c = coef.get(g, 0.0)
                grad = err * v + reg * c
                acc = g2.get(g, 0.0) + grad * grad
                g2[g] = acc
                coef[g] = c - lr * grad / (math.sqrt(acc) + 1e-12)
            b_g2 += err * err
            b -= lr * err / (math.sqrt(b_g2) + 1e-12)
    return coef, b


@dataclass(frozen=True)
class T4Model:
    idf: dict[str, float]
    weight: dict[str, float]
    intercept: float
    meta: dict

    def predict(self, text: str) -> float:
        x = vectorize(analyze(text), self.idf)
        return _sigmoid(self.intercept + sum(v * self.weight.get(g, 0.0) for g, v in x.items()))

    def flag_threshold(self, override: float | None = None) -> float:
        return override if override is not None else float(self.meta.get("threshold", 0.5))

    def to_json(self) -> dict:
        return {"intercept": self.intercept, "meta": self.meta,
                "terms": {g: [self.idf[g], self.weight.get(g, 0.0)] for g in sorted(self.idf)}}

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_json(), indent=0, sort_keys=True), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "T4Model":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(idf={g: float(v[0]) for g, v in d["terms"].items()},
                   weight={g: float(v[1]) for g, v in d["terms"].items()},
                   intercept=float(d["intercept"]), meta=d.get("meta", {}))


def template_group(norm_text: str) -> str:
    """Approximate template identity: alphabetic tokens only (drops amounts,
    numbers, punctuation). Used to hold out whole phrasings in CV."""
    return " ".join(t for t in norm_text.split() if t.isalpha() and t != "rs")


def _dedup(texts: list[str], labels: list[int]) -> tuple[list[str], list[int], list[int]]:
    """Collapse repeated (text, label) pairs into one weighted row: same
    objective, far fewer rows (synthetic data repeats templates)."""
    counts: dict[tuple[str, int], int] = {}
    for t, y in zip(texts, labels):
        counts[(t, y)] = counts.get((t, y), 0) + 1
    keys = sorted(counts)
    return [k[0] for k in keys], [k[1] for k in keys], [counts[k] for k in keys]


def _fit(texts, labels, weights, C, seed) -> T4Model:
    grams = [analyze(t) for t in texts]
    idf = fit_idf(grams)
    X = [vectorize(g, idf) for g in grams]
    coef, b = fit_logreg(X, labels, weights, C, seed)
    return T4Model(idf=idf, weight=coef, intercept=b, meta={})


def stratified_group_folds(labels: list[int], groups: list[str], k: int, seed: int) -> list[set[int]]:
    """Assign whole groups to k folds, dealing positive-containing groups and
    negative-only groups round-robin separately, so every training split keeps
    both classes (plain group k-fold can put all positives in one fold)."""
    members: dict[str, list[int]] = {}
    for i, g in enumerate(groups):
        members.setdefault(g, []).append(i)
    pos = sorted(g for g, idx in members.items() if any(labels[i] for i in idx))
    pos_set = set(pos)
    neg = sorted(g for g in members if g not in pos_set)
    rng = random.Random(seed)
    rng.shuffle(pos)
    rng.shuffle(neg)
    folds: list[set[int]] = [set() for _ in range(k)]
    for j, g in enumerate(pos):
        folds[j % k].update(members[g])
    for j, g in enumerate(neg):
        folds[j % k].update(members[g])
    return folds


def select_hyperparams(texts, labels, weights, seed: int, k: int = 5) -> tuple[float, float, dict]:
    """Leave-templates-out CV on TRAIN data only. Picks (C, flag threshold) by
    count-weighted out-of-fold F1."""
    folds = stratified_group_folds(labels, [template_group(t) for t in texts], k, seed)
    cv: dict = {}
    for C in C_GRID:
        oof = [0.0] * len(texts)
        for te in folds:
            tr = [i for i in range(len(texts)) if i not in te]
            m = _fit([texts[i] for i in tr], [labels[i] for i in tr], [weights[i] for i in tr], C, seed)
            for i in te:
                oof[i] = m.predict(texts[i])
        for thr in THRESHOLD_GRID:
            tp = sum(w for p, y, w in zip(oof, labels, weights) if p >= thr and y == 1)
            fp = sum(w for p, y, w in zip(oof, labels, weights) if p >= thr and y == 0)
            fn = sum(w for p, y, w in zip(oof, labels, weights) if p < thr and y == 1)
            prec = tp / (tp + fp) if tp + fp else 0.0
            rec = tp / (tp + fn) if tp + fn else 0.0
            cv[f"C={C},t={thr}"] = {"C": C, "threshold": thr, "precision": prec, "recall": rec,
                                    "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0}
    best = max(cv.values(), key=lambda r: (r["f1"], -r["C"], r["threshold"]))
    return best["C"], best["threshold"], cv


def train(texts: list[str], labels: list[int], seed: int = 0) -> T4Model:
    """Fit on normalised agent utterances (deduplicated, count-weighted)."""
    if len(set(labels)) < 2:
        raise ValueError("T4 training data needs both classes")
    u_texts, u_labels, weights = _dedup(texts, labels)
    C, thr, cv = select_hyperparams(u_texts, u_labels, weights, seed)
    m = _fit(u_texts, u_labels, weights, C, seed)
    best = cv[f"C={C},t={thr}"]
    return T4Model(idf=m.idf, weight=m.weight, intercept=m.intercept, meta={
        "n_train": len(texts), "n_unique": len(u_texts), "n_pos": int(sum(labels)), "seed": seed,
        "C": C, "threshold": thr,
        "cv_leave_templates_out_best": {k: round(best[k], 4) for k in ("precision", "recall", "f1")},
        "features": f"tfidf word 1-2gram + 4-char prefixes, sublinear tf, smooth idf, min_df={MIN_DF}, l2 norm",
        "clf": f"L2 logistic regression, AdaGrad SGD, {EPOCHS} epochs, count-weighted, no class re-weighting"})

"""T4 statistical detector: TF-IDF (word 1-2 grams) + logistic regression.

Design constraints:
* It can only ADD findings (flag/escalate). It never clears a rule finding.
* Training uses scikit-learn; the fitted weights are exported to plain JSON
  (no pickle: inspectable, diff-able, no code execution on load).
* Inference re-implements the TF-IDF transform in pure Python. A parity test
  checks it against scikit-learn's own predict_proba.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

_TOKEN = re.compile(r"(?u)\b\w\w+\b")  # scikit-learn's default token_pattern


def _analyze(text: str) -> list[str]:
    toks = _TOKEN.findall(text.lower())
    return toks + [f"{a} {b}" for a, b in zip(toks, toks[1:])]


@dataclass(frozen=True)
class T4Model:
    idf: dict[str, float]
    weight: dict[str, float]
    intercept: float
    meta: dict

    def predict(self, text: str) -> float:
        counts: dict[str, int] = {}
        for g in _analyze(text):
            if g in self.idf:
                counts[g] = counts.get(g, 0) + 1
        if not counts:
            return _sigmoid(self.intercept)
        vec = {g: (1.0 + math.log(c)) * self.idf[g] for g, c in counts.items()}  # sublinear tf
        norm = math.sqrt(sum(x * x for x in vec.values()))
        score = sum(x * self.weight[g] for g, x in vec.items()) / norm + self.intercept
        return _sigmoid(score)

    def flag_threshold(self, override: float | None = None) -> float:
        return override if override is not None else float(self.meta.get("threshold", 0.5))

    def to_json(self) -> dict:
        return {"intercept": self.intercept, "meta": self.meta,
                "terms": {g: [self.idf[g], self.weight[g]] for g in sorted(self.idf)}}

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_json(), indent=0, sort_keys=True), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "T4Model":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(idf={g: v[0] for g, v in d["terms"].items()},
                   weight={g: v[1] for g, v in d["terms"].items()},
                   intercept=float(d["intercept"]), meta=d.get("meta", {}))


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


C_GRID = (0.5, 2.0, 8.0, 32.0)


def make_sklearn_pipeline(C: float, seed: int = 0):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression

    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, lowercase=True)
    # No class re-weighting: probabilities must stay calibrated because the
    # policy thresholds (flag/escalate) are expressed as probabilities.
    clf = LogisticRegression(C=C, solver="liblinear", max_iter=1000, random_state=seed)
    return vec, clf


def template_group(norm_text: str) -> str:
    """Approximate template identity: alphabetic tokens only (drops amounts,
    numbers, punctuation). Used to hold out whole phrasings in CV."""
    return " ".join(t for t in norm_text.split() if t.isalpha() and t != "rs")


THRESHOLD_GRID = (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5)


def _dedup(texts: list[str], labels: list[int]) -> tuple[list[str], list[int], list[int]]:
    """Collapse repeated (text, label) pairs into one weighted row: same fit,
    far fewer rows (synthetic data repeats templates thousands of times)."""
    counts: dict[tuple[str, int], int] = {}
    for t, y in zip(texts, labels):
        counts[(t, y)] = counts.get((t, y), 0) + 1
    keys = sorted(counts)
    return [k[0] for k in keys], [k[1] for k in keys], [counts[k] for k in keys]


def _fit(texts, labels, weights, C, seed):
    vec, clf = make_sklearn_pipeline(C, seed)
    clf.fit(vec.fit_transform(texts), labels, sample_weight=weights)
    return vec, clf


def select_hyperparams(texts, labels, weights, seed: int) -> tuple[float, float, dict]:
    """Leave-templates-out CV on TRAIN data only. Whole phrasings are held out
    per fold, which estimates generalisation to unseen wording (the failure
    mode that matters). Picks (C, flag threshold) by weighted out-of-fold F1."""
    from sklearn.model_selection import StratifiedGroupKFold

    groups = [template_group(t) for t in texts]
    cv: dict = {}
    for C in C_GRID:
        oof = [0.0] * len(texts)
        # Stratified: plain GroupKFold assigns groups by size only and can put every
        # positive template in one fold, leaving a single-class training split.
        folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
        for tr, te in folds.split(texts, labels, groups):
            vec, clf = _fit([texts[i] for i in tr], [labels[i] for i in tr], [weights[i] for i in tr], C, seed)
            for i, p in zip(te, clf.predict_proba(vec.transform([texts[i] for i in te]))[:, 1]):
                oof[i] = float(p)
        for thr in THRESHOLD_GRID:
            tp = fp = fn = 0
            for p, y, w in zip(oof, labels, weights):
                tp += w * (p >= thr and y == 1)
                fp += w * (p >= thr and y == 0)
                fn += w * (p < thr and y == 1)
            prec = tp / (tp + fp) if tp + fp else 0.0
            rec = tp / (tp + fn) if tp + fn else 0.0
            cv[f"C={C},t={thr}"] = {"C": C, "threshold": thr, "precision": prec, "recall": rec,
                                    "f1": 2 * prec * rec / (prec + rec) if prec + rec else 0.0}
    best = max(cv.values(), key=lambda r: (r["f1"], -r["C"], r["threshold"]))
    return best["C"], best["threshold"], cv


def train(texts: list[str], labels: list[int], seed: int = 0) -> tuple[T4Model, tuple]:
    """Fit on normalised agent utterances. Returns the exported model and the
    sklearn objects (kept only for the parity test)."""
    if len(set(labels)) < 2:
        raise ValueError("T4 training data needs both classes")
    u_texts, u_labels, weights = _dedup(texts, labels)
    C, thr, cv = select_hyperparams(u_texts, u_labels, weights, seed)
    vec, clf = _fit(u_texts, u_labels, weights, C, seed)
    coef = clf.coef_[0]
    vocab = vec.vocabulary_
    best = cv[f"C={C},t={thr}"]
    model = T4Model(
        idf={g: float(vec.idf_[i]) for g, i in vocab.items()},
        weight={g: float(coef[i]) for g, i in vocab.items()},
        intercept=float(clf.intercept_[0]),
        meta={"n_train": len(texts), "n_unique": len(u_texts), "n_pos": int(sum(labels)), "seed": seed,
              "C": C, "threshold": thr,
              "cv_leave_templates_out_best": {k: best[k] for k in ("precision", "recall", "f1")},
              "features": "tfidf word 1-2gram sublinear min_df=2 (fit on unique utterances)",
              "clf": "logreg liblinear, count-weighted, no class re-weighting"},
    )
    return model, (vec, clf)

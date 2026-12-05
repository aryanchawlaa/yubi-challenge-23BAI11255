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


def make_sklearn_pipeline(seed: int = 0):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression

    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, lowercase=True)
    clf = LogisticRegression(C=4.0, class_weight="balanced", solver="liblinear",
                             max_iter=1000, random_state=seed)
    return vec, clf


def train(texts: list[str], labels: list[int], seed: int = 0) -> tuple[T4Model, tuple]:
    """Fit on normalised agent utterances. Returns the exported model and the
    sklearn objects (kept only for the parity test)."""
    if len(set(labels)) < 2:
        raise ValueError("T4 training data needs both classes")
    vec, clf = make_sklearn_pipeline(seed)
    X = vec.fit_transform(texts)
    clf.fit(X, labels)
    coef = clf.coef_[0]
    vocab = vec.vocabulary_
    model = T4Model(
        idf={g: float(vec.idf_[i]) for g, i in vocab.items()},
        weight={g: float(coef[i]) for g, i in vocab.items()},
        intercept=float(clf.intercept_[0]),
        meta={"n_train": len(texts), "n_pos": int(sum(labels)), "seed": seed,
              "features": "tfidf word 1-2gram sublinear min_df=2", "clf": "logreg C=4 balanced liblinear"},
    )
    return model, (vec, clf)

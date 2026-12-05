"""T4 model: optimiser correctness, determinism, serialisation, CV folds."""

import math
import random

import pytest

from voiceguard import ml


def _toy(seed=0, n=200):
    rng = random.Random(seed)
    pos = ["guaranteed returns", "risk free bond", "assured returns sir", "we will call the police"]
    neg = ["returns are not guaranteed", "thank you for your time", "please confirm your date of birth",
           "the bond carries credit risk"]
    texts, ys = [], []
    for _ in range(n):
        y = int(rng.random() < 0.2)
        texts.append(rng.choice(pos if y else neg) + rng.choice(["", " today", " now"]))
        ys.append(y)
    return texts, ys


def test_tfidf_vector_is_unit_norm_and_ignores_unknown_terms():
    idf = ml.fit_idf([ml.analyze("aa bb cc"), ml.analyze("aa bb"), ml.analyze("aa dd")])
    v = ml.vectorize(ml.analyze("aa bb zz"), idf)
    assert "zz" not in v
    assert math.isclose(sum(x * x for x in v.values()), 1.0)
    assert ml.vectorize(ml.analyze("zz yy"), idf) == {}


def test_sgd_reduces_objective_and_separates_toy_data():
    texts, ys = _toy()
    u, y, w = ml._dedup(texts, ys)
    grams = [ml.analyze(t) for t in u]
    idf = ml.fit_idf(grams)
    X = [ml.vectorize(g, idf) for g in grams]
    start = ml.objective(X, y, w, {}, 0.0, C=4.0)
    coef, b = ml.fit_logreg(X, y, w, C=4.0, seed=1)
    end = ml.objective(X, y, w, coef, b, C=4.0)
    assert end < 0.25 * start
    m = ml.T4Model(idf, coef, b, {})
    assert m.predict("guaranteed returns") > 0.8
    assert m.predict("returns are not guaranteed") < 0.5


def test_fit_is_deterministic():
    texts, ys = _toy()
    u, y, w = ml._dedup(texts, ys)
    a = ml._fit(u, y, w, 4.0, seed=3)
    b = ml._fit(u, y, w, 4.0, seed=3)
    assert a.weight == b.weight and a.intercept == b.intercept


def test_json_roundtrip_preserves_predictions(tmp_path):
    texts, ys = _toy()
    m = ml.train(texts, ys, seed=5)
    p = tmp_path / "m.json"
    m.save(p)
    m2 = ml.T4Model.load(p)
    for t in texts[:50] + ["unseen words entirely"]:
        assert m2.predict(t) == pytest.approx(m.predict(t), abs=1e-12)
    assert m2.flag_threshold() == m.meta["threshold"]
    assert m2.flag_threshold(0.9) == 0.9  # policy override wins


def test_cv_folds_keep_templates_whole_and_both_classes():
    texts, ys = _toy(n=400)
    groups = [ml.template_group(t) for t in texts]
    folds = ml.stratified_group_folds(ys, groups, k=3, seed=0)
    assert set().union(*folds) == set(range(len(texts)))
    assert sum(len(f) for f in folds) == len(texts)  # disjoint
    for f in folds:
        train = [i for i in range(len(texts)) if i not in f]
        assert {ys[i] for i in train} == {0, 1}
        assert not ({groups[i] for i in f} & {groups[i] for i in train})


def test_train_requires_both_classes():
    with pytest.raises(ValueError):
        ml.train(["a b", "c d"], [0, 0])

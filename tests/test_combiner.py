import numpy as np
import pytest

from ml.thresholds import find_thresholds, total_cost
from services.common.models import DecisionType
from services.scoring.combiner import Combiner


def test_weighted_score_and_renormalisation():
    c = Combiner(weights={"gbm": 0.5, "anomaly": 0.5})
    assert c.score({"gbm": 1.0, "anomaly": 0.0}) == 0.5
    assert c.score({"gbm": 0.8}) == 0.8          # anomaly layer missing -> renormalised
    assert c.score({}) == 0.0


def test_decisions():
    c = Combiner(review_threshold=0.3, decline_threshold=0.8, weights={"gbm": 1.0})
    assert c.decide({"gbm": 0.1})[0] == DecisionType.APPROVE
    assert c.decide({"gbm": 0.5})[0] == DecisionType.REVIEW
    assert c.decide({"gbm": 0.9})[0] == DecisionType.DECLINE
    assert c.decide({"gbm": 0.0}, "DECLINE")[0] == DecisionType.DECLINE
    assert c.decide({"gbm": 0.0}, "REVIEW")[0] == DecisionType.REVIEW
    assert c.decide({"gbm": 0.9}, "REVIEW")[0] == DecisionType.DECLINE


def test_invalid_config():
    with pytest.raises(ValueError):
        Combiner(review_threshold=0.9, decline_threshold=0.5)
    with pytest.raises(ValueError):
        Combiner(weights={"gbm": 0.0})


def test_total_cost():
    y = np.array([1, 1, 0, 0])
    amt = np.array([1000.0, 500.0, 100.0, 100.0])
    s = np.array([0.9, 0.5, 0.5, 0.1])
    # decline >=0.8: fraud0 caught; review [0.4,0.8): fraud1 + legit2 -> 2*20; approved: legit3 no cost
    assert total_cost(y, amt, s, 0.4, 0.8) == 40.0
    assert total_cost(y, amt, s, 1.0, 1.0) == 1500.0      # approve everything
    assert total_cost(y, amt, s, 0.0, 0.0) == 100.0       # decline everything: 2 false declines


def test_find_thresholds_beats_naive_and_scales_with_amount():
    rng = np.random.default_rng(0)
    n = 4000
    y = rng.random(n) < 0.03
    score = np.where(y, rng.beta(6, 2, n), rng.beta(1, 8, n))
    amt = rng.lognormal(6, 1, n)
    t = find_thresholds(y, amt, score)
    assert t.review <= t.decline
    assert t.cost < total_cost(y, amt, score, 2.0, 2.0)               # beats approve-all
    assert t.cost <= total_cost(y, amt, score, 0.5, 0.5) + 1e-9      # no worse than a naive cut
    # tiny frauds are not worth the 20/50 rupee friction -> fewer flagged than for huge frauds
    small = find_thresholds(y, np.full(n, 5.0), score)
    big = find_thresholds(y, np.full(n, 1e5), score)
    assert (score >= small.review).sum() <= (score >= big.review).sum()
